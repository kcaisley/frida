"""An instance's report (the CLI's report step, ``python -m flow --block comp --run frida1 --to
report``), in the one format every flow writes (``frida_core.report``): a summary of its steps, then
each step as a row, what it found in tables at the left and what it made at the right: the
netlist's schematic, the simulations' figures (the record's specs, ``frida_core.plot``), the layout
from above and as solids, DRC's markers on it. Written into ``<instance>/report/`` as Markdown
with its figures' files and as one HTML page that needs nothing else.

It tells what the viewer's story tells (``flow.web.export.steps_view``: each step's state, time,
log counts, outputs, DRC's rules and LVS's devices), from the same records (each step's
``step.json``, the instance's ``instance.json``).
"""

from __future__ import annotations

import html
import json
import logging
import re
from importlib import import_module
from pathlib import Path
from typing import Any

from flow import steps
from flow.steps import Step
from flow.web import export
from frida_core import layout as drawing
from frida_core import pick
from frida_core import report as page
from frida_core.code import Language
from frida_core.plot import Figure, Plot, read
from frida_core.report import Status
from frida_core.table import Table

log = logging.getLogger(__name__)


def _status(view: dict[str, Any]) -> Status:
    """A step's state as the summary colours it: one that ended with warnings or errors in its log
    says so."""
    state = {
        "ok": Status.OK,
        "failed": Status.FAILED,
        "rejected": Status.REJECTED,
        "skipped": Status.SKIPPED,
        "not run": Status.NOT_RUN,
    }[view["state"]]
    if state is Status.OK:
        levels = {level for found in (view.get("counts") or {}).values() for level in found}
        if levels & {"ERROR", "CRITICAL"}:
            return Status.ERRORS
        if "WARNING" in levels:
            return Status.WARNINGS
    return state


def _result(step: Step, view: dict[str, Any]) -> str:
    """A step's result in a few words: what it found (``flow.steps.brief``), its error's first
    line, or why it did not run."""
    if view["state"] == "failed":
        return str(view.get("error") or "").strip().splitlines()[0][:120] if view.get("error") else ""
    if view["state"] in ("not run", "skipped"):
        return view.get("why") or ""
    try:
        return steps.brief(step, view["outputs"])
    except (KeyError, TypeError):  # a step from before its outputs took this form
        return ""


def _scalar(value: Any) -> bool:
    """Whether an output is a fact a table states: a number, a flag or a short text that is no path."""
    if isinstance(value, bool) or value is None:
        return value is not None
    if isinstance(value, (int, float)):
        return True
    return isinstance(value, str) and "/" not in value and len(value) <= 80


def _facts(step: Step, view: dict[str, Any]) -> list[Table]:
    """A step's own tables: its outputs that are single facts, its numbers by section (a layout's
    parts, an extraction's solve), what it established for the bounds, and its log's counts by tool."""
    tables: list[Table] = []
    outputs = view.get("outputs") or {}
    rows = [
        {str(step): name.replace("_", " "), "value": value}
        for name, value in outputs.items()
        if _scalar(value) and name not in ("violations",)
    ]
    if outputs.get("runs"):
        rows.insert(0, {str(step): "runs", "value": ", ".join(outputs["runs"])})
    if "cell_um" in outputs:
        rows.insert(0, {str(step): "size", "value": " x ".join(f"{side:g}" for side in outputs["cell_um"]) + " µm"})
    if view.get("gds_bytes"):
        rows.append({str(step): "GDS", "value": f"{view['gds_bytes'] / 1000:.0f} kB"})
    if isinstance(outputs.get("tool"), dict) and outputs["tool"].get("name"):
        rows.append(
            {str(step): "tool", "value": f"{outputs['tool']['name']} {outputs['tool'].get('version') or ''}".strip()}
        )
    if rows:
        tables.append(Table([str(step), "value"], rows))
    sections: dict[str, list[dict[str, Any]]] = {}
    for stat in outputs.get("stats") or []:
        if not _scalar(stat.get("value")):
            continue
        unit = "" if stat.get("unit") in ("", "#", None) else f" {stat['unit']}"
        value = stat["value"]
        shown = f"{value:.4g}{unit}" if isinstance(value, float) else f"{value}{unit}"
        sections.setdefault(stat["section"], []).append({stat["section"].lower(): stat["label"], "value": shown})
    tables += [Table([section.lower(), "value"], found) for section, found in sections.items()]
    # what a step established for the bounds, where it is a few numbers (a simulation's are all the
    # record's metrics, which the results step states)
    if view.get("metrics") and len(view["metrics"]) <= 12:
        tables.append(
            Table(
                ["established", "value"],
                [{"established": name, "value": value} for name, value in view["metrics"].items()],
            )
        )
    counted = view.get("counts") or {}
    if counted:
        tables.append(
            Table(
                ["log", "errors", "warnings", "waived"],
                [
                    {
                        "log": tool,
                        "errors": found.get("ERROR", 0) + found.get("CRITICAL", 0),
                        "warnings": found.get("WARNING", 0),
                        "waived": found.get("WAIVED", 0),
                    }
                    for tool, found in counted.items()
                ],
            )
        )
    if view["state"] == "failed" and view.get("error"):
        tables.append(Table(["error"], [{"error": line} for line in str(view["error"]).strip().splitlines()[-12:]]))
    return tables


def _netlist(view: dict[str, Any]) -> list[Table]:
    """The netlist's statistics: its top cell, its ports, nets and instances, and every leaf it
    holds when flattened, by kind."""
    stats = view.get("netlist") or {}
    if not stats.get("top"):
        return []
    rows = [
        {"netlist": name, "value": stats[name]}
        for name in ("top", "ports", "nets", "subcircuits", "instances")
        if name in stats
    ]
    rows += [{"netlist": kind, "value": count} for kind, count in (stats.get("leaves") or {}).items()]
    return [Table(["netlist", "value"], rows)]


def _drc(view: dict[str, Any]) -> list[Table]:
    """DRC's rules as a table: each violated rule and its count (not passed), each waived one, then
    the rules checked without a violation as one row."""
    violated, waived = view.get("rules") or {}, view.get("waived") or {}
    rows: list[dict[str, Any]] = [
        {"rule": rule, "violations": count, "pass": False} for rule, count in violated.items()
    ]
    rows += [{"rule": rule, "violations": count, "pass": "waived"} for rule, count in waived.items()]
    others = len(set(view.get("checked") or {}) - set(violated) - set(waived))
    if others:
        rows.append({"rule": f"other {others} rules" if rows else f"{others} rules", "violations": 0, "pass": True})
    # a rule's row picks its markers on the layout beside the table
    return [Table(["rule", "violations", "pass"], rows, link="rule")] if rows else []


def _lvs(view: dict[str, Any]) -> list[Table]:
    """LVS's verdict as a table: each device class's count in the layout against the schematic's,
    then what it found where they did not match."""
    devices = view.get("devices") or {}
    laid = {name.lower(): count for name, count in (devices.get("layout") or {}).items()}
    drawn = {name.lower(): count for name, count in (devices.get("schematic") or {}).items()}
    rows: list[dict[str, Any]] = [
        {
            "check": name,
            "count": f"{laid.get(name, 0)} of {drawn.get(name, 0)}",
            "pass": laid.get(name, 0) == drawn.get(name, 0),
        }
        for name in sorted(laid | drawn)
    ]
    correct = (view.get("outputs") or {}).get("lvs_correct")
    if correct is not None:
        rows.append({"check": "netlists", "count": "match" if correct else "no match", "pass": bool(correct)})
    tables = [Table(["check", "count", "pass"], rows)] if rows else []
    if view.get("mismatches"):
        tables.append(Table(["mismatch"], [{"mismatch": str(found)} for found in view["mismatches"][:40]]))
    return tables


def _nets(view: dict[str, Any], device: dict[str, float]) -> list[Table]:
    """The extraction's largest nets: each one's wiring capacitance beside its devices' (the
    pre-layout simulation's operating points), the twelve largest."""
    wiring = (view.get("outputs") or {}).get("schematic_nets") or {}
    largest = sorted(wiring.items(), key=lambda item: -item[1])[:12]
    rows = [
        {
            "net": net,
            "wiring (fF)": round(farad * 1e15, 3),
            "devices (fF)": round(device[net] * 1e15, 3) if net in device else None,
        }
        for net, farad in largest
    ]
    return [Table(["net", "wiring (fF)", "devices (fF)"], rows)] if rows else []


def _metrics(record: dict[str, Any]) -> list[Table]:
    """The record's metrics: post-layout beside pre-layout where the extraction was simulated."""
    metrics = record.get("metrics") or {}
    before = record.get("prelayout") if record.get("evidence") == "postlayout" else None
    if before:
        rows = [
            {"metric": name, "pre-layout": before.get(name), "post-layout": value} for name, value in metrics.items()
        ]
        return [Table(["metric", "pre-layout", "post-layout"], rows)]
    return (
        [Table(["metric", "value"], [{"metric": name, "value": value} for name, value in metrics.items()])]
        if metrics
        else []
    )


def _figures(details: list[dict[str, Any]]) -> list[Plot | Figure]:
    """A record's figures as specs: each of its details that is one (not a drawn file's name)."""
    return [read(detail) for detail in details if not detail.get("figure")]


def _on_page(schematic: str) -> tuple[str, tuple[str, ...]]:
    """A schematic's SVG as a page holds it, and the keys of its parts (its devices and nets, which
    a netlist's lines pick: ``frida_core.pick``): its own style sheet scoped to it and in the
    page's colours (its ink the page's, no white behind it, no font named), a part under the
    pointer or picked in the listing's red while the others fade."""
    keys = tuple(dict.fromkeys(html.unescape(key) for key in re.findall(r'data-key="([^"]*)"', schematic)))
    rules = []
    for selector, body in re.findall(
        r"([^{}]+)\{([^{}]*)\}", "".join(re.findall(r"<style[^>]*>(.*?)</style>", schematic, re.DOTALL))
    ):
        selector = selector.strip()
        body = (
            body.replace("#000", "currentColor")
            .replace("white", "Canvas")
            .replace("font: 10px serif", "font-size: 10px")
        )
        rules.append(f"{'.schematic' if selector == 'svg' else '.schematic ' + selector} {{{body}}}")
    rules += [
        ".schematic { color: var(--ink); }",
        ".schematic .sch { transition: opacity .15s; } .schematic .sch:hover { color: var(--s2); }",
        # a picked part in the marks' red at a width the page's scale keeps, a device's cell tinted
        pick.rules(
            (pick.name(key) for key in keys),
            "sch",
            " { color: var(--s2); }\n path { stroke-width: 2.2; vector-effect: non-scaling-stroke; }\n"
            " > rect { fill: color-mix(in srgb, var(--s2) 14%, transparent); stroke: var(--s2); stroke-width: 1.2; vector-effect: non-scaling-stroke; }",
            faded=0.3,
        ),
    ]
    body = re.sub(r"<style[^>]*>.*?</style>", "", schematic, flags=re.DOTALL)
    body = re.sub(r'<rect width="100%" height="100%" fill="white" stroke="none"/>', "", body, count=1)
    body = body.replace('fill="#000"', 'fill="currentColor"').replace('stroke="#000"', 'stroke="currentColor"')
    body = re.sub(r'\sfont-family="[^"]*"', "", body)  # the page's own font
    body = body.replace("<svg ", '<svg class="schematic" role="img" aria-label="transistor schematic" ', 1)
    opening = body.index(">") + 1
    return body[:opening] + "<style>" + "\n".join(rules) + "</style>" + body[opening:], keys


def _schematic(netlist: Path, out: Path) -> page.Drawing | None:
    """The netlist's transistor schematic (``flow.util.netlist2image``): on a page drawn in place in
    the page's colours, its devices and nets named for the netlist's lines to pick, and its SVG
    file as it is for Markdown; none where it does not draw."""
    from flow.util.netlist2image import render

    try:
        render(netlist, out)
    except Exception as error:  # noqa: BLE001 - a netlist the schematic's placement does not take: no drawing
        log.warning("no schematic of %s: %s", netlist.name, error)
        return None
    text = out.read_text()
    shown, keys = _on_page(text)
    return page.Drawing("schematic", "transistor schematic", shown, text, keys)


def _geometry(gds: Path, pdk: str) -> drawing.Geometry | None:
    """The layout's shapes on its kit's generic layers; none where the kit is not installed (the
    public repository's CI) or the layout is too large to draw shape by shape."""
    try:
        tech = import_module(f"pdk.{pdk}.layout.tech")
    except ImportError:
        return None
    layers = {key: (number[0], number[1]) for key, number in tech.LAYERS.items() if number}
    geometry = drawing.read_gds(gds, layers)
    if geometry.points() > 150_000:  # about 2 MB of page
        log.warning("%s: %d corners, not drawn", gds.name, geometry.points())
        return None
    if len(geometry.labels) > 60:  # every net's label: too many to read
        geometry.labels = []
    return geometry


def _shown_keys(geometry: drawing.Geometry) -> list[str]:
    return [key for key in geometry.ordered() if drawing.palette.layer(key).visible]


def _layout(geometry: drawing.Geometry, name: str) -> page.Drawing:
    """The layout's views in one place: from above, and as solids from four sides where it is small
    enough for them (each side draws every wall); a legend of its layers over them."""
    keys = _shown_keys(geometry)
    views = [("top", drawing.top(geometry, standalone=False))]
    if geometry.points() <= 8_000:
        heights = drawing.nominal_heights(keys, geometry.micron)
        views += [
            (f"{side}°", drawing.solid(geometry, heights, azimuth=side, standalone=False))
            for side in (-35, 55, 145, 235)
        ]
    shown = drawing.views(name, views) if len(views) > 1 else views[0][1]
    return page.Drawing(name, "layout, top view", drawing.legend(keys) + shown, drawing.top(geometry))


def _marks(
    geometry: drawing.Geometry, markers: dict[str, dict[str, Any]], waived: dict[str, Any]
) -> page.Drawing | None:
    """DRC's markers on the faded layout: each rule's boxes (µm), the rule named at its first (the
    table beside names them all, and its row picks them), a waived rule's said so."""
    marks = [
        drawing.Mark(
            rule if index == 0 else "",
            [
                (x * geometry.micron, y * geometry.micron)
                for x, y in ((box[0], box[1]), (box[0], box[3]), (box[2], box[3]), (box[2], box[1]))
            ],
            "waived" if rule in waived and index == 0 else "",
            (rule,),
        )
        for rule, found in markers.items()
        for index, box in enumerate(found.get("boxes", [])[:200])
    ]
    if not marks:
        return None
    return page.Drawing(
        "drc",
        "DRC markers on the layout",
        drawing.top(geometry, marks=marks, faded=True, standalone=False),
        drawing.top(geometry, marks=marks, faded=True),
        tuple(markers),
    )


def report(folder: Path, record: dict[str, Any], out: Path, *, root: Path = export.ROOT) -> page.Report:
    """The instance's report from its records in ``folder`` (``root``: the repository its paths are
    from): a step to each the instance has a record of or did not run; ``out`` takes the files it
    draws on the way (the schematic's)."""
    views = export.steps_view(folder, record, root=root) or []
    by_step = {view["step"]: view for view in views}
    post = record.get("evidence") == "postlayout"
    laid = (by_step.get("layout") or {}).get("outputs") or {}
    gds = root / laid["gds"] if laid.get("gds") else None
    geometry = _geometry(gds, record["pdk"]) if gds is not None and gds.is_file() else None
    device = ((by_step.get("presim") or {}).get("outputs") or {}).get("device_f") or {}
    out.mkdir(parents=True, exist_ok=True)
    rows: list[page.Step] = []
    for view in views:
        step = Step[view["step"].upper()]
        tables, made, wide = _facts(step, view), [], []
        match step:
            case Step.NETLIST:
                tables = _netlist(view) + tables
                netlist = next(iter(sorted((folder / "netlist").glob("*.cdl"))), None)
                leaves = sum(((view.get("netlist") or {}).get("leaves") or {}).values())
                # the netlist's text beside its tables, its schematic under both across the page
                if netlist is not None and len(netlist.read_text().splitlines()) <= 60:
                    made.append(page.Code(netlist.read_text(), Language.SPICE))
                if netlist is not None and 0 < leaves <= 80:
                    wide += [found for found in [_schematic(netlist, out / "schematic.svg")] if found]
            case Step.PRESIM:
                made += _figures(record.get("prelayout_details" if post else "details") or [])
            case Step.POSTSIM:
                made += _figures(record.get("details") or []) if post else []
            case Step.LAYOUT:
                if geometry is not None:
                    made.append(_layout(geometry, "layout"))
            case Step.DRC:
                tables = _drc(view) + tables
                if geometry is not None:
                    made += [
                        found
                        for found in [_marks(geometry, view.get("markers") or {}, view.get("waived") or {})]
                        if found
                    ]
            case Step.LVS:
                tables = _lvs(view) + tables
            case Step.PEX:
                tables = tables + _nets(view, device)
            case Step.RESULTS:
                tables = _metrics(record) + tables
        rows.append(page.Step(str(step), _status(view), _result(step, view), view.get("seconds"), tables, made, wide))
    conditions = [record["pdk"], record.get("label") or record["name"], "post-layout" if post else "pre-layout"]
    layers = tuple(_shown_keys(geometry)) if geometry is not None else ()
    return page.Report(f"{record['block']} {record['name']}", " · ".join(conditions), rows, layers)


def write(folder: Path, *, root: Path = export.ROOT) -> tuple[Path, Path]:
    """The instance's report written into ``<folder>/report/``: ``report.md`` with its figures'
    files, and ``report.html``."""
    record = json.loads((folder / "instance.json").read_text())
    out = folder / "report"
    return page.write(report(folder, record, out, root=root), out)
