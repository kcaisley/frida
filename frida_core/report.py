"""The report every flow writes, in one format: a title, a line of its conditions, a summary of
its steps (each one's status, result and time), then each step as a row, its tables at the left
and what it made at the right (plots, a layout's views, a netlist). A narrow page shows one
column, a step's tables first.

A report is written twice from one description (``Report``): as Markdown (``markdown``: pipe
tables and images of the figures' SVG files, readable as it is and by pandoc, for LaTeX too), and
as one HTML page that needs nothing else (``html``: the figures inline, the palette and every rule
inside it, no script, the browser's own fonts, following its light or dark scheme).
"""

from __future__ import annotations

import re
from collections.abc import Collection
from dataclasses import dataclass, field
from enum import Enum, auto
from html import escape
from pathlib import Path

from frida_core import code, layout, palette, pick, svg
from frida_core.code import Language
from frida_core.plot import Figure, Plot
from frida_core.table import Table


class Status(Enum):
    """How a step ended."""

    OK = auto()
    WARNINGS = auto()
    ERRORS = auto()
    FAILED = auto()
    REJECTED = auto()
    SKIPPED = auto()
    NOT_RUN = auto()

    def __str__(self) -> str:
        return self.name.lower().replace("_", " ")


@dataclass
class Code:
    """A text shown as it is (a netlist), its parts told apart where its language is known
    (``frida_core.code``: a SPICE netlist's statements, instances and parameters; its instances'
    lines and nets then pick the parts of the step's drawings that carry their names)."""

    text: str
    language: Language = Language.PLAIN


@dataclass
class Drawing:
    """A figure drawn elsewhere (a layout's views, a schematic): ``page`` what an HTML page holds
    (a fragment: one SVG or several behind a switch), ``file`` the SVG a Markdown page shows, under
    ``name``; ``about`` what it is, for a reader who cannot see it; ``keys`` what it marks by name (a
    check's rules, ``frida_core.layout.Mark.keys``), which the step's tables' rows can then pick
    (``Table.link``)."""

    name: str
    about: str
    page: str
    file: str
    keys: tuple[str, ...] = ()


Shown = Plot | Figure | Drawing | Code


@dataclass
class Step:
    """One step of a flow: its name, how it ended, its result in a few words and its seconds (the
    summary's row), its tables and what it made: ``shown`` beside the tables, ``wide`` under both
    across the page's width (a schematic too wide for a column)."""

    name: str
    status: Status | None = None
    result: str = ""
    seconds: float | None = None
    tables: list[Table] = field(default_factory=list)
    shown: list[Shown] = field(default_factory=list)
    wide: list[Shown] = field(default_factory=list)

    def any(self) -> bool:
        """Whether it has anything to show under its own heading (one that did not run has not)."""
        return bool(self.tables or self.shown or self.wide)


@dataclass
class Report:
    """A flow's report: its title, the line under it (the kit, the corner, the conditions), its
    steps in order, and the layout layers its drawings use (their colours go into the page)."""

    title: str
    line: str = ""
    steps: list[Step] = field(default_factory=list)
    layers: tuple[str, ...] = ()


def slug(name: str) -> str:
    """A heading's anchor, as GitHub and pandoc make it: lower case, spaces to hyphens."""
    return re.sub(r"[^a-z0-9 -]", "", name.lower()).replace(" ", "-")


def seconds(value: float | None) -> str:
    """A run time as a summary states it."""
    if value is None:
        return ""
    return f"{value:.0f} s" if value >= 100 else f"{value:.1f} s"


def summary(report: Report) -> Table:
    """The steps' summary: each one's name, status, result and time."""
    rows = [
        {
            "step": step.name,
            "status": "" if step.status is None else str(step.status),
            "result": step.result,
            "time": seconds(step.seconds),
        }
        for step in report.steps
    ]
    return Table(["step", "status", "result", "time"], rows)


def page_css() -> str:
    """The page's own rules: a centred column at most 99rem wide of two parts, the tables' at the
    left and the figures' at the right in the share 44 to 52 (44rem and 52rem at the page's full
    width; both narrower alike in a narrower window); one column under 60em, tables first. Every
    table is its column's width (one too wide for it scrolls inside it); every plot and layout is
    the figures' column's width from one left edge (each drawn in one box, ``style.page_figure``).
    A step's wide part lies under both across the page."""
    return (
        "body { max-width: 99rem; margin: 0 auto; padding: 0 1rem 2rem; }\n"
        "img, svg { max-width: 100%; height: auto; }\n"
        # a line under each heading and none over it, as a Markdown viewer draws the report's Markdown
        "h1, h2 { border-bottom: 1px solid var(--guide); padding-bottom: .2em; } h2 { margin-top: 1.6em; }\n"
        "table { border-collapse: collapse; } th, td { border: 1px solid CanvasText; padding: .2em .5em; text-align: left; }\n"
        "th.n, td.n { text-align: right; white-space: nowrap; }\n"
        "td.pass { color: var(--s3); } td.fail, tr.fail td { color: var(--s2); } td.held, tr.held td { color: var(--s4); }\n"
        ".summary td:nth-child(2) { white-space: nowrap; }\n"
        "pre { overflow-x: auto; margin: 0; }\n"
        # an image drawn for a white page keeps one on a dark page
        "img.paper { background: #fff; }\n"
        ".row { display: grid; grid-template-columns: minmax(0, 44fr) minmax(0, 52fr); gap: 1em 3rem; align-items: start; }\n"
        "@media (max-width: 60em) { .row { grid-template-columns: minmax(0, 1fr); } }\n"
        ".row > :first-child { position: sticky; top: 1em; overflow-x: auto; }\n"
        ".row > :first-child table { width: 100%; } .row table + table { margin-top: 1em; }\n"
        ".row svg[viewBox] { display: block; }\n"
        ".row svg.plot { width: 100%; height: auto; }\n"
        ".row svg.layout { width: 100%; height: auto; }\n"
        ".row > div > * + * { margin-top: 1em; }\n"
        # a step's wide part: under its tables and figures across both columns, fitted to the page's
        # width, or at its own size behind a scroll bar while its box is ticked
        ".row > .wide { grid-column: 1 / -1; overflow-x: auto; position: static; }\n"
        ".row > .wide:has(.full:checked) :is(svg[viewBox], img) { max-width: none; width: auto; }\n"
        # what picks a part of a drawing (a table's row, a listing's line), a listing's colours, the page on paper
        + pick.css()
        + code.css()
        + print_css()
    )


def print_css() -> str:
    """The page on paper (a browser's Print, to a printer or a PDF): an A4 sheet on its side, the
    page's 99rem its width inside 10 mm margins (the root's text 10.5 px: 8 pt, a printed figure's
    own), so the two columns print as they stand on a screen; always the light scheme; a table, a
    figure and a listing kept whole on a sheet, a heading with what follows it; the boxes that
    switch layers and views left out."""
    return (
        "@page { size: A4 landscape; margin: 10mm; }\n"
        "@media print {\n"
        ":root { font-size: 10.5px; color-scheme: light; }\n"
        "body { max-width: none; padding: 0; }\n"
        # the two columns whatever width a browser first lays a sheet out at
        ".row { grid-template-columns: minmax(0, 44fr) minmax(0, 52fr); }\n"
        ".row > :first-child { position: static; overflow: visible; }\n"
        "h1, h2 { break-after: avoid; }\n"
        "table, svg, pre, img, picture { break-inside: avoid; }\n"
        "input, .wide > label, .views fieldset { display: none; }\n"
        # a table wider than its column breaks its words there: nothing scrolls on a sheet
        "th, td, th.n, td.n { white-space: normal; overflow-wrap: anywhere; }\n"
        "pre { overflow: visible; white-space: pre-wrap; }\n"
        "}\n"
    )


def _table_html(table: Table, picks: Collection[str] = ()) -> str:
    """A table as HTML, its numeric columns' headers to the right as their cells; its rows that
    name one of ``picks`` (what the step's drawings mark) can be picked."""
    text = table.html(picks, hide=("pass",))  # a check's verdict is the summary's to tell: a failed row is coloured
    for column in table.columns:
        if table.numeric(column):
            text = text.replace(f"<th>{escape(column)}</th>", f'<th class="n">{escape(column)}</th>', 1)
    return text


def _status_table(report: Report) -> str:
    """The summary as HTML: each step's name a link to its row, its status coloured."""
    rows = []
    for step in report.steps:
        state = "" if step.status is None else str(step.status)
        colour = {Status.OK: "pass", Status.FAILED: "fail", Status.ERRORS: "fail", Status.REJECTED: "fail"}.get(
            step.status, "held"
        )
        named = f'<a href="#{slug(step.name)}">{escape(step.name)}</a>' if step.any() else escape(step.name)
        rows.append(
            f"<tr><td>{named}</td>"
            f'<td class="{colour if state else ""}">{escape(state)}</td><td>{escape(step.result)}</td>'
            f'<td class="n">{seconds(step.seconds)}</td></tr>'
        )
    head = '<tr><th>step</th><th>status</th><th>result</th><th class="n">time</th></tr>'
    return f'<table class="summary"><thead>{head}</thead><tbody>{"".join(rows)}</tbody></table>'


def html(report: Report) -> str:
    """The report as one HTML page that needs nothing else."""
    parts = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<meta name="color-scheme" content="light dark">',
        f"<title>{escape(report.title)}</title>",
        f"<style>\n{palette.css(report.layers)}\n{page_css()}{svg.css()}{layout.css(report.layers)}\n</style>",
        "</head><body>",
        f"<h1>{escape(report.title)}</h1>",
    ]
    if report.line:
        parts.append(f"<p>{escape(report.line)}</p>")
    parts.append(f'<div class="row"><div>{_status_table(report)}</div></div>')
    for step in report.steps:
        if not step.any():
            continue
        picks = {key for item in (*step.shown, *step.wide) if isinstance(item, Drawing) for key in item.keys}
        tables = "".join(_table_html(table, picks) for table in step.tables)

        def drawn(items: list[Shown], start: int, picks: set[str] = picks, name: str = step.name) -> str:
            made = []
            for index, item in enumerate(items, start):
                if isinstance(item, (Plot, Figure)):
                    made.append(svg.svg(item, standalone=False, ident=f"{slug(name)}-{index}"))
                elif isinstance(item, Drawing):
                    made.append(item.page)
                else:
                    made.append(code.listing(item.text, item.language, picks))
            return "".join(made)

        right = f"<div>{drawn(step.shown, 0)}</div>" if step.shown or step.wide else ""
        wide = (
            f'<div class="wide"><label><input type="checkbox" class="full"> full size</label>'
            f"{drawn(step.wide, len(step.shown))}</div>"
            if step.wide
            else ""
        )
        parts.append(
            f'<h2 id="{slug(step.name)}">{escape(step.name)}</h2>'
            f'<div class="row"><div>{tables}</div>{right}{wide}</div>'
        )
    parts.append("</body></html>")
    return "\n".join(parts) + "\n"


def markdown(report: Report, folder: Path, *, pdf: bool = False) -> str:
    """The report as Markdown, its figures written into ``folder`` as SVG files of their own (a
    plot as PDF beside it where asked, for LaTeX) and shown as images. A step's row is a pair of
    plain ``<div>`` wrappers, which a Markdown viewer and LaTeX pass over: they read one column, a
    step's tables then its figures."""
    folder.mkdir(parents=True, exist_ok=True)
    lines = [f"# {report.title}", ""]
    if report.line:
        lines += [report.line, ""]
    links = summary(report)
    for row, step in zip(links.rows, report.steps, strict=True):
        row["step"] = f"[{step.name}](#{slug(step.name)})" if step.any() else step.name
    lines += [links.markdown(), ""]
    for step in report.steps:
        if not step.any():
            continue
        lines += [f"## {step.name}", "", '<div class="row">', "<div>", ""]
        for table in step.tables:
            lines += [table.markdown(hide=("pass",)), ""]
        lines += ["</div>"]
        if step.shown or step.wide:
            lines += ["<div>", ""]
            for index, item in enumerate([*step.shown, *step.wide]):
                if isinstance(item, Code):
                    fence = "```spice" if item.language is Language.SPICE else "```"
                    lines += [fence, item.text.rstrip("\n"), "```", ""]
                    continue
                stem = f"{slug(step.name)}-{item.name}" if not isinstance(item, Drawing) else item.name
                if isinstance(item, Drawing):
                    (folder / f"{stem}.svg").write_text(item.file)
                    about = item.about
                else:
                    (folder / f"{stem}.svg").write_text(svg.svg(item, ident=f"{slug(step.name)}-{index}"))
                    if pdf:
                        from frida_core import mpl  # print's renderer, loaded where a PDF is asked for

                        mpl.render(item, folder / stem)
                    about = item.title or item.name
                lines += [f"![{about}]({stem}.svg)", ""]
            lines += ["</div>"]
        lines += ["</div>", ""]
    return "\n".join(lines)


def write(report: Report, folder: Path, stem: str = "report", *, pdf: bool = False) -> tuple[Path, Path]:
    """The report written into ``folder``: ``<stem>.md`` with its figures' files, and ``<stem>.html``."""
    folder.mkdir(parents=True, exist_ok=True)
    text, page = folder / f"{stem}.md", folder / f"{stem}.html"
    text.write_text(markdown(report, folder, pdf=pdf))
    page.write_text(html(report))
    return text, page
