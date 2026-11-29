"""An instance's report (``flow.report``): from its steps' records alone, each step a row with its
tables and what it made, in the one format (``frida_core.report``): a page that needs nothing else
and Markdown beside it."""

from __future__ import annotations

import json
import os
from pathlib import Path
from types import SimpleNamespace

import pytest

from flow import report, steps
from flow.steps import Step
from flow.web import server
from flow.web.test_story import NETLIST, _mark
from frida_core.code import Language
from frida_core.plot import Plot
from frida_core.report import Status


def an_instance(folder: Path) -> dict:
    """A made-up instance that ran every step: its netlist, a simulation before and after layout
    (each with one figure), a layout with no kit to draw it by, DRC with a violated and a waived
    rule, LVS, an extraction; its record."""
    delay = Plot(
        "delay", "Delay over load", "Load (F)", "Delay (s)", [1e-15, 2e-15, 4e-15], {"rise": [1e-10, 1.4e-10, 2e-10]}
    )
    _mark(folder, "netlist", 1000.0, 0.5, metrics={"devices": 5.0})
    (folder / "netlist" / "toy.cdl").write_text(NETLIST)
    spectre = {"spectre": {"WARNING": 3, "WAIVED": 1}}
    _mark(
        folder,
        "presim",
        1010.0,
        9.0,
        runs=["a", "b"],
        device_f={"OUT": 2e-15},
        stats=[{"section": "Simulation", "label": "Runs", "value": 2, "unit": "#"}],
    )
    presim = json.loads((folder / "presim/step.json").read_text())
    (folder / "presim/step.json").write_text(json.dumps({**presim, "log": spectre}))
    _mark(folder, "layout", 1020.0, 30.0, gds="missing.gds", cell_um=[3.5, 2.0])
    _mark(folder, "drc", 1021.0, 1.2, violations=2, checker="gdscheck", top="TOP")
    (folder / "drc/drc_violations.json").write_text(json.dumps({"violations": {"M1.a": 2}, "waived": {"LU.b": 1}}))
    (folder / "drc/gdscheck.core.log").write_text("[M1.a] Checking width\n[M2.a] Checking width\n[LU.b] Checking tie\n")
    _mark(folder, "lvs", 1022.0, 3.0, lvs_correct=True, lvs_checker="KLayout")
    _mark(
        folder,
        "pex",
        1023.0,
        5.0,
        extractor="KLayout-PEX",
        nets={"OUT": 1e-15},
        schematic_nets={"OUT": 1e-15, "mid": 4e-16},
    )
    _mark(folder, "postsim", 1030.0, 9.0, runs=["a", "b"], unmapped_share=0.0)
    _mark(folder, "results", 1031.0, 0.5, evidence="postlayout", rejected=None)
    record = {
        "block": "toy",
        "name": "one",
        "pdk": "nokit",
        "label": "one",
        "evidence": "postlayout",
        "metrics": {"delay_s": 2.1e-10},
        "prelayout": {"delay_s": 1.9e-10},
        "details": [delay.to_json()],
        "prelayout_details": [delay.to_json()],
        "rejected": None,
    }
    (folder / "instance.json").write_text(json.dumps(record))
    return record


def test_a_report_tells_each_step_as_a_row(tmp_path: Path) -> None:
    record = an_instance(tmp_path)
    document = report.report(tmp_path, record, tmp_path / "report", root=tmp_path)
    rows = {row.name: row for row in document.steps}
    assert list(rows) == ["netlist", "presim", "layout", "drc", "lvs", "pex", "postsim", "results"]
    assert document.title == "toy one" and document.line == "nokit · one · post-layout"
    # a step's status from its state and its log; its result what it found
    assert rows["presim"].status is Status.WARNINGS and rows["netlist"].status is Status.OK
    assert rows["presim"].result == "2 runs" and rows["layout"].result == "3.5 x 2 um"
    assert rows["drc"].result.startswith("2 violations") and rows["lvs"].result == "match (KLayout)"
    # the netlist's statistics, then its facts; a small netlist's schematic and text beside them
    assert rows["netlist"].tables[0].columns == ["netlist", "value"]
    assert {"netlist": "MOS nmos_x", "value": 2} in rows["netlist"].tables[0].rows
    listing = next(made for made in rows["netlist"].shown if type(made).__name__ == "Code")
    assert listing.language is Language.SPICE and rows["drc"].tables[0].link == "rule"
    # its schematic under the row across the page, drawn in place in the page's colours
    assert [made.name for made in rows["netlist"].wide] == ["schematic"]
    assert 'class="schematic"' in rows["netlist"].wide[0].page and "font-family" not in rows["netlist"].wide[0].page
    # DRC's rules: the violated one, the waived one, the rest as one row
    assert rows["drc"].tables[0].rows == [
        {"rule": "M1.a", "violations": 2, "pass": False},
        {"rule": "LU.b", "violations": 1, "pass": "waived"},
        {"rule": "other 1 rules", "violations": 0, "pass": True},
    ]
    assert rows["lvs"].tables[0].rows == [{"check": "netlists", "count": "match", "pass": True}]
    # an extraction's largest nets, their devices' capacitance beside the wiring's
    assert rows["pex"].tables[-1].rows[0] == {"net": "OUT", "wiring (fF)": 1.0, "devices (fF)": 2.0}
    # each simulation's figures: the record's before layout, and after
    assert [made.name for made in rows["presim"].shown] == ["delay"] == [made.name for made in rows["postsim"].shown]
    assert rows["results"].tables[0].rows == [{"metric": "delay_s", "pre-layout": 1.9e-10, "post-layout": 2.1e-10}]
    # a layout no kit is installed for is not drawn
    assert rows["layout"].shown == [] and document.layers == ()


def test_the_report_step_writes_a_page_and_markdown(tmp_path: Path) -> None:
    an_instance(tmp_path)
    assert Step.REPORT.needs == (Step.RESULTS,) and Step.REPORT not in Step.TABLE.ancestors
    job = steps.Job("toy", "nokit", "one", "one", None, tmp_path, (Step.REPORT,), "one")
    made = steps._page(job)
    assert made == {"report": "report/report.md", "page": "report/report.html"}
    page = (tmp_path / "report/report.html").read_text()
    assert "<script" not in page and "font-family" not in page
    assert page.count('<div class="row">') == 9 and '<h2 id="drc">drc</h2>' in page
    # a report's tables hold no verdict column (its summary tells how a step ended): a violated
    # rule's row is coloured, a waived one's held
    assert "<th>pass</th>" not in page and '<tr class="fail">' in page and '<tr class="held">' in page
    text = (tmp_path / "report/report.md").read_text()
    assert "| [presim](#presim) | warnings | 2 runs | 9.0 s |" in text
    assert "![Delay over load](presim-delay.svg)" in text and (tmp_path / "report/presim-delay.svg").exists()
    # the story leaves the report's own step out, as it does the figures' and the table's
    assert "report" not in {
        row.name
        for row in report.report(
            tmp_path, json.loads((tmp_path / "instance.json").read_text()), tmp_path / "report", root=tmp_path
        ).steps
    }


def test_the_viewer_serves_an_instances_report(tmp_path: Path, monkeypatch) -> None:
    """The server's report of an instance: written on its first request, kept until a step runs
    again, and of nothing that is not an instance under ``build/``."""
    monkeypatch.setattr(server, "BUILD_DIR", tmp_path / "build")
    folder = tmp_path / "build/toy/one/20260101_000000/nokit/one"
    folder.mkdir(parents=True)
    an_instance(folder)
    body = server.report_body("build/toy/one/20260101_000000/nokit/one")
    assert b"<h1>toy one</h1>" in body and b"<script" not in body
    page = folder / "report/report.html"
    written = page.stat().st_mtime_ns
    assert server.report_body("build/toy/one/20260101_000000/nokit/one") == body and page.stat().st_mtime_ns == written
    later = page.stat().st_mtime + 60
    os.utime(folder / "drc/step.json", (later, later))  # DRC ran again
    server.report_body("build/toy/one/20260101_000000/nokit/one")
    assert page.stat().st_mtime_ns != written
    (tmp_path / "instance.json").write_text("{}")
    for path in ("build/toy/one", "build/../", "build/toy/one/20260101_000000/nokit/one/report"):
        with pytest.raises(ValueError):
            server.report_body(path)


def test_a_layout_is_drawn_by_its_kits_layers(tmp_path: Path, monkeypatch) -> None:
    """A layout's drawings from its GDS by its kit's generic layers: from above and, small, as
    solids from four sides; DRC's boxes (µm) marked on it; a layer the kit does not draw left out."""
    from klayout import db

    layout = db.Layout()
    layout.dbu = 0.001
    cell = layout.create_cell("TOP")
    cell.shapes(layout.layer(1, 0)).insert(db.Box(0, 0, 1000, 400))
    cell.shapes(layout.layer(8, 0)).insert(db.Box(200, -300, 600, 700))
    cell.shapes(layout.layer(77, 0)).insert(db.Box(0, 0, 50, 50))  # no generic layer of the kit's
    gds = tmp_path / "top.gds"
    layout.write(str(gds))
    kit = SimpleNamespace(LAYERS={"OD": (1, 0), "M1": (8, 0), "NP": None})
    monkeypatch.setattr(report, "import_module", lambda name: kit)
    geometry = report._geometry(gds, "toy")
    assert geometry is not None and set(geometry.layers) == {"OD", "M1"} and geometry.micron == 1000
    made = report._layout(geometry, "layout")
    assert made.page.count("<svg") >= 5 and 'type="radio"' in made.page  # the top view and four sides
    assert made.file.startswith("<svg") and "Metal 1" in made.page
    marks = report._marks(geometry, {"M1.a": {"count": 1, "boxes": [[0.2, -0.3, 0.6, 0.7]]}}, {"M1.a": 1})
    assert marks is not None and "M1.a" in marks.page and "waived" in marks.page
    # the rule's row of DRC's table picks its markers: both carry the rule's name
    assert marks.keys == ("M1.a",) and 'class="mark mark-M1-a"' in marks.page
    assert ".row:has(.pick-M1-a:is(:hover, :focus)) .mark-M1-a .halo" in marks.page
    assert report._marks(geometry, {}, {}) is None

    def no_kit(name: str):
        raise ImportError(name)

    monkeypatch.setattr(report, "import_module", no_kit)
    assert report._geometry(gds, "toy") is None  # a kit that is not installed: not drawn
