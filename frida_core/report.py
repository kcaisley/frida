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
from dataclasses import dataclass, field
from enum import Enum, auto
from html import escape
from pathlib import Path

from frida_core import layout, palette, svg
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
    """A text shown as it is (a netlist)."""

    text: str


@dataclass
class Drawing:
    """A figure drawn elsewhere (a layout's views, a schematic): ``page`` what an HTML page holds
    (a fragment: one SVG or several behind a switch), ``file`` the SVG a Markdown page shows, under
    ``name``; ``about`` what it is, for a reader who cannot see it."""

    name: str
    about: str
    page: str
    file: str


Shown = Plot | Figure | Drawing | Code


@dataclass
class Step:
    """One step of a flow: its name, how it ended, its result in a few words and its seconds (the
    summary's row), its tables and what it made."""

    name: str
    status: Status | None = None
    result: str = ""
    seconds: float | None = None
    tables: list[Table] = field(default_factory=list)
    shown: list[Shown] = field(default_factory=list)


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
    """The page's own rules: a centred column at most 90rem wide, plain bordered tables, a step's
    row (tables at the left and figures at the right, two parts to three; one column under 60em),
    every table of a row its column's width, a plot at most 26rem high."""
    return (
        "body { max-width: 90rem; margin: 0 auto; padding: 0 1rem 2rem; }\n"
        "img, svg { max-width: 100%; height: auto; }\n"
        "table { border-collapse: collapse; } th, td { border: 1px solid CanvasText; padding: .2em .5em; text-align: left; }\n"
        "th.n, td.n { text-align: right; white-space: nowrap; }\n"
        "td.pass { color: var(--s3); } td.fail { color: var(--s2); } td.held { color: var(--s4); }\n"
        "pre { overflow-x: auto; }\n"
        # an image drawn for a white page (a schematic) keeps one on a dark page
        "img.paper { background: #fff; }\n"
        ".row { display: grid; grid-template-columns: minmax(0, 2fr) minmax(0, 3fr); gap: 1em 3em; align-items: start; }\n"
        "@media (max-width: 60em) { .row { grid-template-columns: minmax(0, 1fr); } }\n"
        ".row > :first-child table { width: 100%; } .row table + table { margin-top: 1em; }\n"
        # a figure of several rows of panels as much higher (``--rows``, which its SVG states)
        ".row svg[viewBox] { display: block; width: auto; max-width: 100%; max-height: calc(26rem * (.3 + .7 * var(--rows, 1))); }\n"
        ".row > :first-child { position: sticky; top: 1em; }\n"
        ".row > div > svg + svg, .row > div > svg + div, .row > div > div + svg { margin-top: 1em; }\n"
    )


def _table_html(table: Table) -> str:
    """A table as HTML, its numeric columns' headers to the right as their cells."""
    text = table.html()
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
        rows.append(
            f'<tr><td><a href="#{slug(step.name)}">{escape(step.name)}</a></td>'
            f'<td class="{colour if state else ""}">{escape(state)}</td><td>{escape(step.result)}</td>'
            f'<td class="n">{seconds(step.seconds)}</td></tr>'
        )
    head = '<tr><th>step</th><th>status</th><th>result</th><th class="n">time</th></tr>'
    return f"<table><thead>{head}</thead><tbody>{''.join(rows)}</tbody></table>"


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
        tables = "".join(_table_html(table) for table in step.tables)
        made = []
        for index, item in enumerate(step.shown):
            if isinstance(item, (Plot, Figure)):
                made.append(svg.svg(item, standalone=False, ident=f"{slug(step.name)}-{index}"))
            elif isinstance(item, Drawing):
                made.append(item.page)
            else:
                made.append(f"<pre><code>{escape(item.text)}</code></pre>")
        right = f"<div>{''.join(made)}</div>" if made else ""
        parts.append(
            f'<hr><h2 id="{slug(step.name)}">{escape(step.name)}</h2><div class="row"><div>{tables}</div>{right}</div>'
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
        row["step"] = f"[{step.name}](#{slug(step.name)})"
    lines += [links.markdown(), ""]
    for step in report.steps:
        lines += ["---", "", f"## {step.name}", "", '<div class="row">', "<div>", ""]
        for table in step.tables:
            lines += [table.markdown(), ""]
        lines += ["</div>"]
        if step.shown:
            lines += ["<div>", ""]
            for index, item in enumerate(step.shown):
                if isinstance(item, Code):
                    lines += ["```", item.text.rstrip("\n"), "```", ""]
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
