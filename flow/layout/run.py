"""Run ALIGN (``schematic2layout.py``) on one design directory with an ALIGN PDK directory.

ALIGN cannot run in frida's environment (it needs ``pydantic<2`` and its compiled placer and
router): it runs from its own install, ``ALIGN_HOME`` (default
/local/kcaisley/tools/ALIGN-public), with that install's Python, as a subprocess. Its
``LD_LIBRARY_PATH`` starts with the directory of the install's ``libOsiCbc.so.3`` (under
``_skbuild``). A design with a Floorplan constraint runs with ``ROWS_STD_DENSE=1``: the
generators in the PDK directory (align/pdk) then draw standard cells for rows of their own.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from flow.logs import run_logged

ALIGN_HOME = Path(os.environ.get("ALIGN_HOME", "/local/kcaisley/tools/ALIGN-public"))
ROOT = Path(__file__).resolve().parents[2]
# the placer's annealing steps for a design with a floorplan (ALIGN's default 10000): it anneals only
# where the floorplan leaves it a choice, and found its first placement within one step on the capdac
FLOORPLAN_SA_ITERATIONS = 100


def align_env() -> dict[str, str]:
    """The environment ALIGN's Python runs in: this one, the install's placer library first on
    ``LD_LIBRARY_PATH``, and ``FRIDA_ROOT`` naming this checkout (ALIGN's Python knows no frida: a
    kit's layout package, which lies outside the checkout, loads frida's generators from there)."""
    lib = next((ALIGN_HOME / "_skbuild").rglob("libOsiCbc.so.3"), None)
    if lib is None:
        raise FileNotFoundError(f"no libOsiCbc.so.3 under {ALIGN_HOME / '_skbuild'}: is ALIGN built (ALIGN_HOME)?")
    env = dict(os.environ)
    env["LD_LIBRARY_PATH"] = os.pathsep.join(filter(None, (str(lib.parent), env.get("LD_LIBRARY_PATH"))))
    env["FRIDA_ROOT"] = str(ROOT)
    return env


def _schematic2layout(design_dir: Path, pdk_dir: Path, work: Path, args: list[str], env: dict[str, str]) -> None:
    """One ALIGN run in ``work`` (its working directory), its output in ``work/schematic2layout.log``
    and the flow's log (``flow.logs.run_logged``: the logger ``align``, its own loggers' lines as
    ``align.pnr.main`` ...)."""

    work.mkdir(parents=True, exist_ok=True)
    command = [
        str(ALIGN_HOME / "general/bin/python"),
        str(ALIGN_HOME / "general/bin/schematic2layout.py"),
        str(design_dir),
        "-p",
        str(pdk_dir),
        "-w",
        str(work),
        "-s",
        design_dir.name,
        "-l",
        "INFO",
        "-v",
        "INFO",
        *args,
    ]
    # ALIGN_TIMEOUT (seconds, unset: none): its placer can search for hours on a large design;
    # the run and the PnR processes it starts stop together
    limit = float(os.environ["ALIGN_TIMEOUT"]) if os.environ.get("ALIGN_TIMEOUT") else None
    run_logged(command, cwd=work, log=work / "schematic2layout.log", name="align", env=env, timeout=limit)


def run_align(
    design_dir: Path,
    pdk_dir: Path,
    work: Path,
    *,
    router: str | None = None,
    flow_stop: str | None = None,
    seed: int = 0,
) -> Path:
    """Run ALIGN on ``design_dir`` (``<name>.sp``, ``<name>.const.json``) with ``pdk_dir`` in
    ``work``; returns ``work``.

    ``router``: ALIGN's ``--router`` (None: ALIGN's default). ``flow_stop``: ALIGN's
    ``--flow_stop`` (e.g. ``"3_pnr:place"``).
    """

    design_dir, pdk_dir, work = design_dir.resolve(), pdk_dir.resolve(), work.resolve()
    name = design_dir.name
    floorplanned = '"Floorplan"' in (design_dir / f"{name}.const.json").read_text()
    env = align_env()
    env.pop("ROWS_STD_DENSE", None)
    if floorplanned:
        env["ROWS_STD_DENSE"] = "1"  # standard cells in rows of their own
    args = [
        *(["--router", router] if router else []),
        *(["--flow_stop", flow_stop] if flow_stop else []),
        *(["--seed", str(seed)] if seed else []),  # the placer's random seed (ALIGN's default 0)
        # a floorplan states the placement: where it leaves the placer a choice (blocks over others,
        # Stackup, in no order against them) a short anneal suffices, not ALIGN's 10000 steps
        *(["--placer_sa_iterations", str(FLOORPLAN_SA_ITERATIONS)] if floorplanned else []),
    ]
    _schematic2layout(design_dir, pdk_dir, work, args, env)
    return work


@dataclass(frozen=True)
class Drawing:
    """One cell for ALIGN to draw: ``<generator>().<method>(**arguments)`` of the PDK package,
    written to ``gds`` as the top cell ``top``."""

    generator: str
    method: str
    arguments: dict[str, Any]
    gds: Path
    top: str


def draw(pdk_dir: Path, drawings: list[Drawing]) -> list[Path]:
    """Draw generators of the ALIGN PDK ``pdk_dir`` (a PDK's layout directory, ``package.py``), each to its GDS,
    in one run of ALIGN's own Python (``draw.py``). ALIGN's abstract layers and pin purpose stay
    in the files, as ALIGN writes them (``post.py``'s rule, ``abstract``, says which they are)."""

    first = drawings[0].gds
    first.parent.mkdir(parents=True, exist_ok=True)
    spec = first.with_suffix(".draw.json")
    cells = [{**asdict(drawing), "gds": str(drawing.gds.resolve())} for drawing in drawings]
    spec.write_text(json.dumps({"pdk_dir": str(pdk_dir.resolve()), "cells": cells}))
    lib = next((ALIGN_HOME / "_skbuild").rglob("libOsiCbc.so.3"), None)
    env = dict(os.environ)
    env["FRIDA_ROOT"] = str(ROOT)  # as align_env: the kit's layout package finds frida's generators
    if lib is not None:
        env["LD_LIBRARY_PATH"] = os.pathsep.join(filter(None, (str(lib.parent), env.get("LD_LIBRARY_PATH"))))
    run_logged(
        [str(ALIGN_HOME / "general/bin/python"), str(Path(__file__).with_name("draw.py")), str(spec)],
        cwd=first.parent,  # ALIGN logs into ./LOG, rotating it: one directory a run
        log=spec.with_suffix(".log"),
        name="align.draw",
        env=env,
    )
    missing = [drawing for drawing in drawings if not drawing.gds.is_file()]
    if missing:
        raise RuntimeError(f"ALIGN drew no {missing[0].gds} ({spec.with_suffix('.log')})")
    return [drawing.gds for drawing in drawings]


def drawn_only(layout, drawn: set[tuple[int, int]]) -> None:
    """A layout ALIGN drew, without ALIGN's own layers: its abstract ones (255, where the PDK draws
    nothing) and its pin and blockage purposes (datatypes 251, 253), as ``post.py`` leaves them out."""
    for info in list(layout.layer_infos()):
        if (info.layer == 255 and (info.layer, info.datatype) not in drawn) or info.datatype in (251, 253):
            layout.delete_layer(layout.layer(info))
