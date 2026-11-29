"""Deploy a block's circuit simulator runs with SSH/rsync/tmux (``launch``); check a worker
(``status``) and collect (``collect``).

FTD infrastructure (examples, not defaults): launch from /local/frida on
asiclab003 to SSH aliases juno or jupiter, using work_root="/local/kcaisley" and
setup="/eda/local/scripts/cadence_2024-25.sh". Both workers have 28 physical
cores / 56 hardware threads; existing runners budget about 24 compute threads.
Before launch, review uptime, free -h, running Spectre processes, and lmutil
lmstat for Virtuoso_Multi_mode_Simulation and Spectre_XPS after sourcing setup.
Account for other users and multicore license tiers; this is not a scheduler.

Use only trusted private workers: snapshots include the selected private kit's
code, but not the foundry installation. Models and any absolute site inputs
must already be accessible there. SSH authentication, uv, rsync and tmux must
be configured on the worker; rsync, SSH and tmux are also needed locally.

Each launch gets a fresh revision-pinned snapshot under the supplied work root
and a local build/remote/<session>/ record. ``inputs`` adds explicit build inputs
(e.g. signed-off PEX directories), never an old simulation campaign or a venv.
The detached worker runs focused tests, the block's Spectre diagnostic (skips
are failures), then the instances' circuit runs (``python -m flow --block <block> --run <name>
--to circuit``, each a @single of its runs.py, into the snapshot's ``build/<block>/<name>/``). A
detached *local* tmux collector checks every 30 minutes and copies the runs' records, results and
logs when the whole campaign exits, including failures; its figures are then
``python -m flow.plot <block> <run>``.
Neither host may power off; SSH outages are retried by the collector. Resume
collection with ``collect(campaign, watch=True)`` if the local session was lost.
No simulation is automatically restarted and no remote files are deleted.
"""

import fcntl
import json
import re
import shlex
import shutil
import subprocess
import sys
import time
from collections.abc import Sequence
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BLOCKS = ("adc", "comp", "samp")
# the snapshot's copy: a kit's files lie behind a link to its directory (pdk/<pdk>), which is copied
# as the directory it names
SNAPSHOT_RSYNC = ("rsync", "-a", "--copy-dirlinks", "--protect-args", "--timeout=120")


def _ssh(host: str, script: str) -> str:
    return subprocess.run(
        ["ssh", "-o", "BatchMode=yes", "-o", "ConnectTimeout=10", host, shlex.join(["bash", "-lc", script])],
        check=True,
        stdout=subprocess.PIPE,
        timeout=60,
        text=True,
    ).stdout.strip()


def _snapshot_files(root: Path, inputs: list[str], pdk: str) -> list[str]:
    """Use Git's tracked-file list; only explicitly selected build inputs join it. A kit that is a
    repository of its own behind a link (``pdk/<pdk>``) is listed by its own tracked files, under
    the link's path: the snapshot holds it as a directory."""
    status = ["git", "status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none"]
    kit = root / "pdk" / pdk
    dirty = subprocess.check_output(status, cwd=root, text=True)
    if kit.is_symlink() and kit.is_dir():
        dirty += subprocess.check_output(status, cwd=kit, text=True)
    if dirty:
        raise ValueError("Commit or set aside local changes before deploying a revision-pinned snapshot")
    for dependency in (
        "libs/Hdl21/pyproject.toml",
        "libs/Vlsir/VlsirTools/setup.py",
        "libs/basil/pyproject.toml",
        f"pdk/{pdk}/__init__.py",
    ):
        if not (root / dependency).is_file():
            raise FileNotFoundError(f"Required dependency is not initialized: {dependency}")
    files = (
        subprocess.check_output(
            [
                "git",
                "ls-files",
                "--recurse-submodules",
                "-z",
                "--",
                "flow",
                "design",
                "test",
                "pyproject.toml",
                "uv.lock",
                "libs/Hdl21",
                "libs/Vlsir",
                "libs/basil",
                "pdk/__init__.py",
                f"pdk/{pdk}",
            ],
            cwd=root,
        )
        .decode()
        .split("\0")[:-1]
    )
    if kit.is_symlink():  # its own repository's files in place of the link
        own = subprocess.check_output(["git", "ls-files", "-z"], cwd=kit).decode().split("\0")[:-1]
        files = [name for name in files if name != f"pdk/{pdk}"] + [f"pdk/{pdk}/{name}" for name in own]
    if "uv.lock" not in files:
        raise ValueError("A tracked uv.lock is required")
    for name in inputs:
        if (root / name).is_symlink():
            raise ValueError(f"Build inputs must be real files, not symlinks: {name}")
        path = (root / name).resolve()
        relative = path.relative_to(root)
        if len(relative.parts) < 3 or relative.parts[0] != "build" or relative.parts[1] in ("remote", "sim"):
            raise ValueError(f"Select a specific build input, not a campaign or source tree: {name}")
        if not path.exists():
            raise FileNotFoundError(path)
        selected = [path] if path.is_file() else list(path.rglob("*"))
        for item in selected:
            if item.is_symlink():
                raise ValueError(f"Build inputs must be real files, not symlinks: {item}")
            if item.is_file():
                files.append(str(item.relative_to(root)))
    return sorted(set(files))


def _worker_script(remote_dir: str, block: str, instances: Sequence[str], pdk: str, setup: str | None) -> str:
    """Only shell plumbing: the focused tests of ``block`` (its sim's and sweep's), its Spectre
    diagnostic (the ADC's: each top's checks), then its circuit simulator's runs of ``instances``
    (``python -m flow --block <block> --run <name> --to circuit``, each a @single of its runs.py,
    in the PDKs it names) into the snapshot's runs."""
    node = (
        "flow/adc/test_sim.py::test_each_top_passes_spectres_checks"
        if block == "adc"
        else f"flow/circuit/test_spectre.py::test_{block}_pipeline_diagnostic"
    )
    focused = f"flow/{block}/test_sim.py flow/{block}/test_runs.py"
    # pytest succeeds on skipped tests; require a real passing diagnostic before a campaign.
    gate = (
        "import xml.etree.ElementTree as E; "
        "s=list(E.parse('build/remote/preflight.xml').iter('testsuite')); "
        "assert sum(int(x.get('tests',0)) for x in s)>0, 'no diagnostic tests ran'; "
        "assert not any(int(x.get(k,0)) for x in s for k in ('skipped','failures','errors')), "
        "'diagnostic must pass without skips'"
    )
    # each single design a run of its own (``python -m flow --block B --run R --to circuit``)
    runs = [
        ["uv", "run", "--frozen", "python", "-m", "flow", "--block", block, "--run", name, "--to", "circuit"]
        for name in instances
    ]
    return "\n".join(
        [
            "#!/bin/bash",
            "set -e",
            f"cd {shlex.quote(remote_dir)}",
            "exec > build/remote/run.log 2>&1",
            (
                'trap \'code=$?; printf "%s\\n" "$code" > build/remote/exit-code.tmp; '
                "mv build/remote/exit-code.tmp build/remote/exit-code' EXIT"
            ),
            # Vendor setup scripts contain nonfatal probes; don't inherit errexit into them.
            f"source {shlex.quote(setup)} || exit $?" if setup else ":",
            "command -v uv spectre rsync tmux",
            "uptime",
            "free -h",
            'if pgrep -u "$(id -u)" -x spectre; then echo "Existing user Spectre jobs: review resources first"; exit 1; fi',
            "uv sync --frozen --dev",
            f"uv run --frozen pytest {focused}",
            f"uv run --frozen pytest -m spectre {shlex.quote(node)} --junitxml=build/remote/preflight.xml",
            f"uv run --frozen python -c {shlex.quote(gate)}",
            *(shlex.join(run) for run in runs),
            "",
        ]
    )


def _check_worker(host: str, *paths: str | None) -> None:
    """A plain SSH alias or user@hostname; absolute, non-root worker paths without '..'."""
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.@-]*", host):
        raise ValueError("host must be a plain SSH alias or user@hostname")
    for path in paths:
        if path is not None and (not Path(path).is_absolute() or ".." in Path(path).parts or path == "/"):
            raise ValueError("worker paths must be absolute, non-root paths without '..'")


def launch(
    instances: Sequence[str],
    *,
    host: str,
    work_root: str,
    block: str = "adc",
    setup: str | None = None,
    pdk: str = "tsmc65",
    inputs: list[str] | tuple[str, ...] = (),
    root: Path = ROOT,
) -> Path:
    """Snapshot, diagnose, run detached and collect automatically: the circuit simulator's runs of
    ``instances`` of ``block`` (its runs.py's @single designs, by name, ``python -m flow --block
    <block> --run <name> --to circuit``) on the trusted SSH ``host`` in a fresh snapshot under ``work_root`` (an existing
    absolute worker directory), after sourcing ``setup`` (an absolute shell environment script on
    the worker); ``pdk`` names
    the kit to include (not a foundry model installation), ``inputs`` repository-relative
    build inputs. The local campaign directory."""

    _check_worker(host, work_root, setup)
    if block not in BLOCKS:
        raise ValueError(f"block must be one of {BLOCKS}")
    instances = list(instances)
    if not instances or not all(re.fullmatch(r"[A-Za-z0-9_]+", value) for value in (*instances, pdk)):
        raise ValueError("instances (@single names) and PDK must be identifiers")
    inputs = list(inputs)
    for tool in ("ssh", "rsync", "tmux"):
        if shutil.which(tool) is None:
            raise FileNotFoundError(f"Required local tool is missing: {tool}")
    files = _snapshot_files(root, inputs, pdk)
    stamp = datetime.now().astimezone().strftime("%Y%m%d_%H%M%S_%f")
    session = f"frida-{stamp}"
    campaign = root / "build/remote" / session
    remote_dir = f"{work_root.rstrip('/')}/{session}"
    campaign.mkdir(parents=True)
    record = {
        "host": host,
        "remote_dir": remote_dir,
        "session": session,
        "block": block,
        "instances": instances,
        "setup": setup,
        "inputs": inputs,
        "revision": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip(),
        "submodules": subprocess.check_output(["git", "submodule", "status", "--recursive"], cwd=root, text=True),
        # the kit's own commit (a repository of its own behind pdk/<pdk>)
        "kit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root / "pdk" / pdk, text=True).strip(),
    }
    (campaign / "manifest.json").write_text(json.dumps(record, indent=2) + "\n")
    (campaign / "source-files.txt").write_bytes("\0".join(files).encode() + b"\0")
    (campaign / "run.sh").write_text(_worker_script(remote_dir, block, instances, pdk, setup))
    # No mkdir -p for the snapshot itself: an existing destination must never be overwritten.
    _ssh(
        host,
        f"set -e; command -v rsync tmux; mkdir -- {shlex.quote(remote_dir)}; "
        f"mkdir -p -- {shlex.quote(remote_dir + '/build/remote')}",
    )
    subprocess.run(
        [
            *SNAPSHOT_RSYNC,
            "--rsh=ssh -o BatchMode=yes -o ConnectTimeout=10",
            "--from0",
            f"--files-from={campaign / 'source-files.txt'}",
            f"{root}/",
            f"{host}:{remote_dir}/",
        ],
        check=True,
    )
    subprocess.run(
        [
            "rsync",
            "-a",
            "--protect-args",
            "--timeout=120",
            "--rsh=ssh -o BatchMode=yes -o ConnectTimeout=10",
            f"{campaign}/",
            f"{host}:{remote_dir}/build/remote/",
        ],
        check=True,
    )
    command = shlex.join(["bash", f"{remote_dir}/build/remote/run.sh"])
    _ssh(host, shlex.join(["tmux", "new-session", "-d", "-s", session, command]))
    print(f"Campaign: {campaign}\nWorker: {host}:{remote_dir}\nSession: {session}", flush=True)
    collect_call = "import sys; from pathlib import Path; from flow.circuit.remote import collect; "
    collect_call += "sys.exit(collect(Path(sys.argv[1]), watch=True))"
    collector = shlex.join([sys.executable, "-c", collect_call, str(campaign)])
    collector = f"cd {shlex.quote(str(root))} && {collector} > {shlex.quote(str(campaign / 'collector.log'))} 2>&1"
    subprocess.run(["tmux", "new-session", "-d", "-s", f"{session}-collect", collector], check=True)
    return campaign


def _status(record: dict[str, str]) -> str:
    path = shlex.quote(f"{record['remote_dir']}/build/remote/exit-code")
    session = shlex.quote("=" + record["session"])
    return _ssh(
        record["host"],
        f"if test -f {path}; then cat {path}; "
        f"elif tmux has-session -t {session} 2>/dev/null; then echo running; else echo missing; fi",
    )


def collect(campaign: Path, *, watch: bool = False) -> int:
    """Copy only after exit; flock excludes competing collectors, rsync makes retries safe."""
    record = json.loads((campaign / "manifest.json").read_text())
    with (campaign / "collect.lock").open("w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finished = campaign / "collected.json"
        if finished.exists():
            return json.loads(finished.read_text())["exit_code"]
        while True:
            try:
                state = _status(record)
                print(f"{datetime.now().astimezone().isoformat()} {record['host']}: {state}", flush=True)
                if state == "missing":
                    raise RuntimeError(
                        "Worker session disappeared without an exit record; inspect the worker, do not restart blindly"
                    )
                if state != "running":
                    code = int(state)
                    results = campaign / "results"
                    results.mkdir(exist_ok=True)
                    subprocess.run(
                        [
                            "rsync",
                            "-a",
                            "--protect-args",
                            "--timeout=120",
                            "--rsh=ssh -o BatchMode=yes -o ConnectTimeout=10",
                            f"--include=/{record['block']}/***",
                            "--include=/sim/***",
                            "--include=/diagnostics/***",
                            "--include=/remote/***",
                            "--exclude=*",
                            f"{record['host']}:{record['remote_dir']}/build/",
                            f"{results}/",
                        ],
                        check=True,
                    )
                    finished.write_text(json.dumps({"worker_exit_code": int(state), "exit_code": code}) + "\n")
                    return code
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
                if not watch:
                    raise
                print(f"Transport/copy failed; retry in 30 minutes: {error}", flush=True)
            if not watch:
                return 0
            time.sleep(1800)


def status(
    host: str,
    *,
    setup: str | None = None,
    license_server: str | None = None,
    license_features: tuple[str, ...] = ("Virtuoso_Multi_mode_Simulation", "Spectre_XPS"),
) -> str:
    """The worker's CPU and memory use and the available Spectre licenses (read only, also before a
    launch): ``setup`` an absolute shell environment script on the worker, ``license_server`` the
    FlexNet server (default: the worker's CDS_LIC_FILE, then LM_LICENSE_FILE)."""

    _check_worker(host, setup)
    script = [
        "set -e",
        f"source {shlex.quote(setup)} || exit $?" if setup else ":",
        "hostname",
        "uptime",
        "LC_ALL=C lscpu | grep -E '^(CPU\\(s\\)|On-line|Thread|Core|Socket)'",
        "free -h",
        "ps -eo user,pid,comm,nlwp,pcpu,etime --sort=-pcpu | head -n 12",
    ]
    server = shlex.quote(license_server) if license_server else '"${CDS_LIC_FILE:-${LM_LICENSE_FILE:-}}"'
    for feature in license_features:
        script.append(shlex.join(["lmutil", "lmstat", "-f", feature]) + f" -c {server}")
    return _ssh(host, "\n".join(script))
