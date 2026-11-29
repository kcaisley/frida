"""The thesis's figures, each written as ``figures/<name>.pdf`` for the printed thesis and as
``figures/<name>.svg`` for the web edition (no script: the ``thesis.lua`` filter puts it into the
page for a ``::: {#fig:... plot="<name>"}`` div), all in the one look (``frida_core.style``: a box
frame, ticks inward on four sides, no grid, frameless legends, the palette's colours, in print the
thesis's Latin Modern).

Most are described in the core's notation (``frida_core.plot``: a ``Plot``, or a ``Figure`` of
panels) and drawn by its two renderers (``frida_core.mpl``: a column's size; ``frida_core.svg``:
the page's colours and font). Eight say more than the notation states yet: kinds told apart by
marker and by colour at once, each in a legend of its own, axes held to limits and ticks of their
own, notes set off from their points. These keep the thesis's own model (``_Drawing``: panels of
traces and notes, below) and are drawn by matplotlib in the same look at the text block's width,
their SVG matplotlib's with its text left to the page's font and its ink and paper to the page's
colours.

    uv run python docs/thesis/figures.py      # build.py runs this first

In the notation, values are in base units where the renderers scale the unit (V, J, F, Ω:
"Largest pedestal (V)" is ticked in mV), and in the unit the text uses elsewhere (µm², LSB,
C·Vref²); a scatter over several kits has a panel to each kit on shared axes. The run records
(build/) and the survey (libs/ADC-survey) are this checkout's, a worktree's those of its main
checkout, or those of the checkout ``FRIDA_DATA`` names.

Ref: E. R. Tufte, Envisioning Information, Graphics Press, 1990, ch. 4 (small multiples: a panel to
each kind, on shared axes).
"""

from __future__ import annotations

import json
import math
import os
import re
import subprocess
import sys
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path

os.environ.setdefault("MPLBACKEND", "Agg")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # this checkout's flow, frida_core and phys

import matplotlib
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from matplotlib.lines import Line2D
from matplotlib.ticker import FixedLocator, NullFormatter

from flow import comp
from frida_core import mpl, palette, plot, style, svg
from frida_core.palette import Scheme
from frida_core.plot import Figure, Note, Plot, Points
from phys import adc_survey, model

HERE = Path(__file__).resolve().parent
OUT = HERE / "figures"
FONTS = HERE / "fonts"


# ---------------------------------------------------------------- the thesis's own figure model


@dataclass
class _Axis:
    label: str
    log: bool = False
    limits: tuple[float, float] | None = None
    ticks: Sequence[tuple[float, str]] | None = None  # major ticks and their text; None: automatic


@dataclass
class _Trace:
    name: str
    x: Sequence[float]
    y: Sequence[float]
    color: str | Sequence[str] = palette.curves(Scheme.LIGHT)[0]
    symbol: str | Sequence[str] = "o"  # matplotlib marker codes: one, or one to each point
    lines: bool = False
    dash: bool = False
    size: float = 5.0
    edge: str = palette.guide(Scheme.LIGHT)
    edge_width: float = 0.45
    legend: int = 1  # 1 or 2: which legend lists it; 0: none
    order: int = 3


@dataclass
class _Note:
    x: float
    y: float
    text: str
    offset: tuple[float, float] = (0.0, 10.0)  # points, right and up
    align: str = "center"
    rotation: float = 0.0
    color: str = palette.ink(Scheme.LIGHT)
    axes_y: bool = False  # y in axes fraction (0 bottom, 1 top), not data
    box: bool = False  # a backing in the paper's colour, over busy data


@dataclass
class _Panel:
    x: _Axis
    y: _Axis
    traces: list[_Trace]
    notes: list[_Note] = field(default_factory=list)
    title: str = ""
    legend: tuple[str, str] = ("", "upper left")  # title, corner
    legend2: tuple[str, str] | None = None


@dataclass
class _Drawing:
    """A figure in the thesis's own model: panels side by side, the text block wide."""

    name: str
    panels: list[_Panel]
    height_in: float = 3.7
    share_y: bool = False


def _si(value: float) -> str:
    for exponent, prefix in ((9, "G"), (6, "M"), (3, "k"), (0, "")):
        if abs(value) >= 10**exponent:
            return f"{value / 10**exponent:g}{prefix}"
    return f"{value:g}"


def _plain(value: float) -> str:
    return f"{value:g}"


def _power(value: float) -> str:
    return f"10^{round(math.log10(value))}"


def _decades(low: int, high: int, text: Callable[[float], str] = _si) -> list[tuple[float, str]]:
    """Ticks at each power of ten from 10^low to 10^high, labelled by ``text`` (SI by default)."""
    return [(10.0**n, text(10.0**n)) for n in range(low, high + 1)]


def _each(value: str | Sequence[str], count: int) -> list[str]:
    return [value] * count if isinstance(value, str) else list(value)


def _first(value: str | Sequence[str]) -> str:
    return value if isinstance(value, str) else value[0]


def _minor_ticks(ticks: Sequence[tuple[float, str]]) -> list[float]:
    """A log axis's minor ticks, 2–9 in each decade around its major ticks."""
    low, high = ticks[0][0], ticks[-1][0]
    decades = range(math.floor(math.log10(low)) - 1, math.ceil(math.log10(high)) + 1)
    return [m * 10.0**n for n in decades for m in range(2, 10)]


def _tick(text: str) -> str:
    """A tick's text for matplotlib: ``10^n`` as mathtext."""
    return f"$10^{{{text[3:]}}}$" if text.startswith("10^") else text


def _draw_panel(ax: Axes, panel: _Panel) -> None:
    """One panel on its axes: each trace a line or a scatter (a marker to each point where the
    trace names several), the notes set off from their points, the axes' limits and ticks, and one
    or two legends, each in its corner."""
    handles: dict[int, list[Line2D]] = {1: [], 2: []}
    for trace in panel.traces:
        colors = _each(trace.color, len(trace.x))
        symbols = _each(trace.symbol, len(trace.x))
        if trace.lines:
            ax.plot(trace.x, trace.y, "--" if trace.dash else "-", color=colors[0], linewidth=1.2, zorder=trace.order)
        elif len(trace.x):
            for symbol in dict.fromkeys(symbols):
                pick = [i for i, s in enumerate(symbols) if s == symbol]
                ax.scatter(
                    [trace.x[i] for i in pick],
                    [trace.y[i] for i in pick],
                    s=trace.size**2,
                    marker=symbol,
                    c=[colors[i] for i in pick],
                    edgecolors=trace.edge,
                    linewidths=trace.edge_width,
                    zorder=trace.order,
                    clip_on=False,
                )
        if trace.legend:
            handles[trace.legend].append(
                Line2D(
                    [0],
                    [0],
                    color=_first(trace.color) if trace.lines else "none",
                    linestyle=("--" if trace.dash else "-") if trace.lines else "none",
                    marker=None if trace.lines else (trace.symbol if isinstance(trace.symbol, str) else "o"),
                    markerfacecolor=_first(trace.color),
                    markeredgecolor=trace.edge,
                    markeredgewidth=0.6,
                    markersize=5,
                    linewidth=1.8,
                    label=trace.name,
                )
            )
    for note in panel.notes:
        ax.annotate(
            note.text,
            (note.x, note.y),
            xycoords=ax.get_xaxis_transform() if note.axes_y else "data",
            xytext=note.offset,
            textcoords="offset points",
            ha=note.align,
            va="bottom" if note.offset[1] >= 0 else "top",
            rotation=note.rotation,
            color=note.color,
            size=matplotlib.rcParams["font.size"] - 1,  # a point under the text, as these figures always set them
            bbox=(
                {"boxstyle": "round,pad=0.2", "fc": palette.paper(Scheme.LIGHT), "ec": "none", "alpha": 0.85}
                if note.box
                else None
            ),
            zorder=8,
        )
    for axis, spec in ((ax.xaxis, panel.x), (ax.yaxis, panel.y)):
        if spec.log:
            (ax.set_xscale if axis is ax.xaxis else ax.set_yscale)("log")
        if spec.limits:
            (ax.set_xlim if axis is ax.xaxis else ax.set_ylim)(*spec.limits)
        if spec.ticks:
            axis.set_major_locator(FixedLocator([value for value, _ in spec.ticks]))
            axis.set_ticklabels([_tick(text) for _, text in spec.ticks])
            if spec.log:
                axis.set_minor_locator(FixedLocator(_minor_ticks(spec.ticks)))
                axis.set_minor_formatter(NullFormatter())
    ax.set_xlabel(panel.x.label)
    if panel.y.label:
        ax.set_ylabel(panel.y.label)
    if panel.title:
        ax.set_title(panel.title)
    first = None
    for number, spec in ((1, panel.legend), (2, panel.legend2)):
        if spec is None or not handles[number]:
            continue
        title, corner = spec
        # no frame, as every figure's legend, but the paper behind it: a scatter's points do not cross its names
        legend = ax.legend(
            handles=handles[number],
            title=title or None,
            loc=corner,
            frameon=True,
            facecolor=palette.paper(Scheme.LIGHT),
            edgecolor="none",
            framealpha=0.85,
        )
        if number == 1:
            first = legend
    if first is not None and panel.legend2 is not None and handles[2]:
        ax.add_artist(first)


def _page_colours() -> dict[str, str]:
    """What each of the palette's light colours becomes in a drawing's SVG, by its hex as
    matplotlib writes it: the page's own property for it (``frida_core.palette.css``, which follows
    the page's light or dark scheme), with the colour itself where a page has none; the ink the
    text's colour there, the paper the page's canvas."""
    light = Scheme.LIGHT
    colours = {hue.lower(): f"var(--s{index + 1}, {hue.lower()})" for index, hue in enumerate(palette.curves(light))}
    colours[palette.guide(light).lower()] = f"var(--guide, {palette.guide(light).lower()})"
    colours[palette.ink(light).lower()] = "var(--ink, currentColor)"
    colours[palette.paper(light).lower()] = "Canvas"
    return colours


def _page_svg(text: str, name: str) -> str:
    """matplotlib's SVG of a drawing as a page holds it. Without its XML head, metadata, comments
    and style sheet (a rule for every element, which would reach the rest of the page). Its text
    in the page's font: the faces it names (print's) dropped, the sizes kept. Its colours the
    page's (``_page_colours``): the ink the page's text colour, the paper (a marker's white face or
    halo, a note's backing) the page's own, the curves' and the guides' colours the palette's for
    the page's scheme, so that it reads on a light and on a dark page with no background of its
    own. Its ids prefixed, so that the drawings of one page cannot collide, and its size left to
    the page."""
    text = re.sub(r"<\?xml[^>]*\?>|<!DOCTYPE[^>]*>|<!--.*?-->|<metadata>.*?</metadata>", "", text, flags=re.DOTALL)
    text = re.sub(r"<defs>\s*<style[^>]*>.*?</style>\s*</defs>", "", text, flags=re.DOTALL)
    text = re.sub(r"font-family:[^;\"]*;?\s*", "", text)
    if re.search(r"font(?:-family)?:|<style", text):
        raise ValueError(f"{name}: matplotlib's SVG names a font or brings a style sheet in a form not handled here")
    colours = _page_colours()
    text = re.sub(r"#[0-9a-f]{6}\b", lambda found: colours.get(found[0], found[0]), text)
    text = re.sub(r'\bid="([^"]+)"', rf'id="{name}-\1"', text)
    text = re.sub(r"url\(#([^)]+)\)", rf"url(#{name}-\1)", text)
    text = re.sub(r'(xlink:href)="#([^"]+)"', rf'\1="#{name}-\2"', text)
    start = text.index("<svg")
    end = text.index(">", start) + 1
    root = re.sub(r'\s(?:width|height)="[^"]*"', "", text[start:end])
    root = root.replace("<svg", f'<svg class="drawn" role="img" aria-label="{name}"', 1)
    return root + text[end:].strip() + "\n"


def _write(drawing: _Drawing) -> None:
    """A drawing written as ``figures/<name>.pdf`` and ``figures/<name>.svg``: drawn once by
    matplotlib in the core's look, the text block (5.9 in) wide and as high as it asks; the SVG
    with its text as text and no background of its own (``_page_svg``)."""
    with matplotlib.rc_context({**style.rc(), "svg.fonttype": "none", "svg.hashsalt": drawing.name}):
        fig, axes = plt.subplots(
            1, len(drawing.panels), sharey=drawing.share_y, squeeze=False, figsize=(5.9, drawing.height_in)
        )
        for panel, ax in zip(drawing.panels, axes[0], strict=True):
            _draw_panel(ax, panel)
        fig.savefig(OUT / f"{drawing.name}.pdf", metadata={"CreationDate": None, "Creator": "docs/thesis/figures.py"})
        page = OUT / f"{drawing.name}.svg"
        fig.savefig(page, transparent=True, metadata={"Date": None, "Creator": "docs/thesis/figures.py"})
        plt.close(fig)
    page.write_text(_page_svg(page.read_text(), drawing.name))


# ---------------------------------------------------------------- the notation's helpers


def _sampled(low: float, high: float, *, log: bool = False) -> np.ndarray:
    """An analytic curve's x from ``low`` to ``high``, evenly spaced or by decade: 201 samples
    (over 100, which the renderers draw as a plain line without points)."""
    return np.logspace(math.log10(low), math.log10(high), 201) if log else np.linspace(low, high, 201)


def _room(values: Iterable[float], above: float) -> tuple[float, float]:
    """A log axis's extent with room over its curves for their legend (``Plot.y_range``): the
    values' own, up to ``above`` times their greatest."""
    finite = [value for value in values if math.isfinite(value)]
    return min(finite), above * max(finite)


# ---------------------------------------------------------------- the applications and the survey


def hit_rate() -> _Drawing:
    """Per-pixel hit rate against incident fluence, for pixel pitches from 100 µm to 10 µm, with
    the beam sources' fluences marked along the axis (photon sources squares, electron sources
    circles)."""
    fluence = np.logspace(6, 11, 120)
    traces = [
        _Trace(
            f"{pitch} µm",
            fluence.tolist(),
            [model.hit_rate_per_pixel_per_second(f * 1e6, pitch * 1e-6) for f in fluence],
            color=palette.curves(Scheme.LIGHT)[i],
            lines=True,
        )
        for i, pitch in enumerate((100, 75, 50, 30, 15, 10))
    ]
    notes = []
    for sources, color, symbol, kind in (
        (model.photon_sources, palette.curves(Scheme.LIGHT)[3], "s", "Photon source"),
        (model.electron_sources, palette.curves(Scheme.LIGHT)[5], "o", "Electron source"),
    ):
        traces.append(
            _Trace(
                kind,
                [f for _, f, _ in sources],
                [1.35e4] * len(sources),
                color=color,
                symbol=symbol,
                edge=palette.paper(Scheme.LIGHT),
                size=6,
                order=5,
            )
        )
        notes += [_Note(f, 1.9e4, name, offset=(offset, 4), rotation=90, color=color) for name, f, offset in sources]
    return _Drawing(
        "hit_rate_vs_fluence",
        [
            _Panel(
                _Axis(
                    "Incident particle fluence (cps/mm²)",
                    log=True,
                    limits=(1e6, 2.5e11),
                    ticks=_decades(6, 11, _power),
                ),
                _Axis("Hit rate per pixel (cps)", log=True, limits=(1e4, 1e9), ticks=_decades(4, 9)),
                traces,
                notes,
                legend=("Pixel pitch / source", "upper left"),
            )
        ],
        height_in=3.6,
    )


def counting_rate() -> _Drawing:
    """The highest hit rate per pixel an integrating pixel can count (its ADC's levels per frame)
    and a counting pixel can count (10 % pile-up for its dead time), with reported chips."""
    frame_us = np.linspace(5, 100, 96)
    integrating = [
        _Trace(
            f"{bits}-bit",
            frame_us.tolist(),
            [model.max_counting_rate_per_pixel_per_second(bits, t * 1e-6) for t in frame_us],
            color=palette.curves(Scheme.LIGHT)[i],
            lines=True,
        )
        for i, bits in enumerate((12, 10, 8, 6, 4))
    ]
    dead_ns = np.linspace(5, 400, 120)
    counting = [
        _Trace(
            "10 % pile-up limit",
            dead_ns.tolist(),
            [float(model.max_rate(t * 1e-9)) for t in dead_ns],
            lines=True,
            dash=True,
        ),
        _Trace(
            "Reported chips",
            [t for _, t, _ in model.counting_chips],
            [r for _, _, r in model.counting_chips],
            color=palette.curves(Scheme.LIGHT)[1],
            edge=palette.paper(Scheme.LIGHT),
            size=6,
            legend=0,
        ),
    ]
    # each chip's label: offset in points and alignment (the cluster near 50 ns placed by hand)
    places = {
        "SPHIRD": ((6, -3), "left"),
        "MPX4": ((-4, -12), "right"),
        "IBEX": ((-4, -12), "right"),
        "MPX3": ((-4, 6), "right"),
    }
    notes = [
        _Note(t, r, name, offset=places.get(name, ((6, 3), "left"))[0], align=places.get(name, ((6, 3), "left"))[1])
        for name, t, r in model.counting_chips
    ]
    rate = _Axis("Max hit rate per pixel (cps)", log=True, limits=(1e4, 1e9), ticks=_decades(4, 9))
    return _Drawing(
        "counting_rate_limits",
        [
            _Panel(
                _Axis("Frame time (µs)"),
                rate,
                integrating,
                title="Integrating (frame-based)",
                legend=("ADC resolution", "upper right"),
            ),
            _Panel(
                _Axis("Front-end dead time (ns)"),
                _Axis("", log=True, limits=(1e4, 1e9), ticks=_decades(4, 9)),
                counting,
                notes,
                title="Discriminating (counting)",
                legend=("", "upper right"),
            ),
        ],
        height_in=3.4,
        share_y=True,
    )


def survey_workbook() -> Path:
    """The survey's workbook: this checkout's (the libs/ADC-survey submodule), else the data
    checkout's."""
    own = adc_survey.DEFAULT_WORKBOOK
    return own if own.exists() else data_root() / own.relative_to(adc_survey.ROOT)


Design = adc_survey.AdcSurveyPoint


def survey(
    name: str,
    x_axis: _Axis,
    y_axis: _Axis,
    x_of: Callable[[Design], float],
    y_of: Callable[[Design], float],
    target: tuple[float, float],
    legends: tuple[str, str] = ("upper left", "lower right"),
) -> _Drawing:
    """Survey designs (``phys.adc_survey``'s cuts) coloured by process node, marked by architecture,
    with the FRIDA design goal."""
    designs = adc_survey.load_filtered_points(survey_workbook())
    traces = []
    for category, color in adc_survey.TECHNOLOGY_COLORS.items():
        chosen = [p for p in designs if adc_survey.technology_category(p.technology_nm) == category]
        if not chosen:
            continue
        traces.append(
            _Trace(
                category,
                [x_of(p) for p in chosen],
                [y_of(p) for p in chosen],
                color=color,
                symbol=[adc_survey.ARCHITECTURE_MARKERS[p.architecture_family] for p in chosen],
            )
        )
    for family, marker in adc_survey.ARCHITECTURE_MARKERS.items():
        if any(p.architecture_family == family for p in designs):
            traces.append(_Trace(family, [], [], color=palette.paper(Scheme.LIGHT), symbol=marker, legend=2))
    goal_color = adc_survey.TECHNOLOGY_COLORS[adc_survey.technology_category(adc_survey.FRIDA_TARGET_TECHNOLOGY_NM)]
    traces.append(
        _Trace(
            "FRIDA design goal",
            [target[0]],
            [target[1]],
            color=goal_color,
            size=11,
            edge=palette.ink(Scheme.LIGHT),
            edge_width=1.2,
            legend=0,
            order=7,
        )
    )
    return _Drawing(
        name,
        [
            _Panel(
                x_axis,
                y_axis,
                traces,
                [_Note(*target, "Design goal", offset=(0, 9), box=True)],
                legend=("Process node", legends[1]),
                legend2=("Architecture", legends[0]),
            )
        ],
        height_in=4.0,
    )


# ---------------------------------------------------------------- the blocks, from the pipeline's records

PDK_LABELS = {
    "tsmc28": "TSMC 28",
    "tsmc65": "TSMC 65",
    "tpsc65": "TPSC 65",
    "ihp130": "IHP 130",
    "lf150": "LF 150",
    "tower180": "Tower 180",
    "sky130": "SKY130",
    "gf180": "GF180",
}
# the sweeps these figures read (build/<block>/<run>), newest characterizations
RUNS = {"samp": "20261101_015731", "comp": "20261101_015731", "capdac": "20261105_191300"}


def data_root() -> Path:
    """The checkout whose data the figures read (its build/ run records, its libs/ survey): the one
    ``FRIDA_DATA`` names; else this checkout where it holds the sweeps, else a worktree's main
    checkout (through git: a worktree has neither the records nor the submodules)."""
    given = os.environ.get("FRIDA_DATA")
    if given:
        return Path(given).resolve()
    root = HERE.parents[1]
    if any((root / "build" / block / run).is_dir() for block, run in RUNS.items()):
        return root
    common = subprocess.run(
        ["git", "rev-parse", "--git-common-dir"], check=False, cwd=root, capture_output=True, text=True
    )
    return (root / common.stdout.strip()).resolve().parent if common.returncode == 0 else root


def build_dir() -> Path:
    """The build/ the figures read (``data_root``'s)."""
    return data_root() / "build"


def records(block: str) -> list[dict]:
    run = build_dir() / block / RUNS[block]
    rows = []
    for path in sorted(run.glob("*/*/instance.json")):
        row = json.loads(path.read_text())
        if row.get("metrics") and not row.get("error"):
            rows.append(row)
    return rows


def _processes(rows: Iterable[dict]) -> dict[str, str]:
    """The kits ``rows`` hold, each with its name, in the thesis's order."""
    held = {row["pdk"] for row in rows}
    return {pdk: label for pdk, label in PDK_LABELS.items() if pdk in held}


def _pdk_color(pdk: str) -> str:
    """A kit's colour in the figures that tell the kits apart by colour, by its place in the thesis's order."""
    colors = palette.curves(Scheme.LIGHT)
    return colors[list(PDK_LABELS).index(pdk) % len(colors)]


def _marks(rows: Iterable[dict], parameter: str, kind: type[Enum]) -> dict[str, str]:
    """A marker to each value of one parameter: the Enum's members in their order (the flow's
    latches), then any other value a record names, so that none takes another's marker by default
    (one past the twelve markers has none, and fails where it is looked up)."""
    names = [member.name for member in kind]
    names += sorted({row["params"][parameter] for row in rows} - set(names))
    return dict(zip(names, "osv^DXPh<>dp", strict=False))


def _frida1(x: float, y: float) -> _Trace:
    """FRIDA-1's fabricated design in a design-space figure: a large outlined marker."""
    return _Trace(
        "FRIDA-1",
        [x],
        [y],
        color=palette.paper(Scheme.LIGHT),
        symbol="*",
        size=11,
        edge=palette.ink(Scheme.LIGHT),
        edge_width=1.0,
        order=8,
    )


def samp_ron_width(rows: list[dict]) -> Plot:
    """Transmission-gate on-resistance against width in every PDK, against the triode rule R ∝ 1/W."""
    gates = [
        r
        for r in rows
        if r["params"]["switch_type"] == "TGATE"
        and r["params"]["mos_l"] == 1
        and not r["params"]["dummy"]
        and r["metrics"].get("ron_ohm")
    ]
    widths = sorted({r["params"]["mos_w"] for r in gates})
    series: dict[str, list[float]] = {}
    for pdk, label in _processes(gates).items():
        by_width = {r["params"]["mos_w"]: r["metrics"]["ron_ohm"] for r in gates if r["pdk"] == pdk}
        series[label] = [by_width.get(width, math.nan) for width in widths]
    first = next(iter(series.values()))
    at = next(i for i, value in enumerate(first) if not math.isnan(value))
    k = first[at] * widths[at]  # the rule through the first kit's narrowest switch
    series["∝ 1/W"] = [k / width for width in widths]
    frida1 = [r for r in gates if r["pdk"] == "tsmc65" and r["params"]["mos_w"] == 32]
    return Plot(
        name="samp_ron_width",
        title="",
        x_label="Switch width (unit widths)",
        y_label="On-resistance at mid-supply (Ω)",
        x=[float(width) for width in widths],
        series=series,
        x_log=True,
        y_log=True,
        y_range=_room((ohms for values in series.values() for ohms in values), 6),
        dashed=["∝ 1/W"],
        notes=[Note(32, r["metrics"]["ron_ohm"], "FRIDA-1") for r in frida1],
    )


def samp_boost_pedestal(rows: list[dict]) -> Figure:
    """Bootstrapped switches: lower on-resistance bought with a larger pedestal (charge injection),
    a panel to each PDK."""
    boosted = [
        r
        for r in rows
        if r["params"]["switch_type"] == "BOOTSTRAP"
        and r["metrics"].get("ron_ohm")
        and r["metrics"].get("pedestal_max_v") is not None
    ]
    panels = []
    for pdk, label in _processes(boosted).items():
        pick = [r for r in boosted if r["pdk"] == pdk]
        panels.append(
            Plot(
                name=f"samp_boost_pedestal_{pdk}",
                title=label,
                x_label="On-resistance at mid-supply (Ω)",
                y_label="Largest pedestal (V)",
                x=[],
                series={},
                x_log=True,
                y_log=True,
                points=[
                    Points([r["metrics"]["ron_ohm"] for r in pick], [abs(r["metrics"]["pedestal_max_v"]) for r in pick])
                ],
            )
        )
    return Figure("samp_boost_pedestal", "", panels, columns=2, share_x=True, share_y=True)


def comp_energy_noise(rows: list[dict]) -> _Drawing:
    """Every comparator: energy per decision against input-referred noise, coloured by process and
    marked by latch, with lines of constant E·σ²."""
    marks = _marks(rows, "latch", comp.Latch)
    traces = []
    for pdk, label in PDK_LABELS.items():
        pick = [
            r
            for r in rows
            if r["pdk"] == pdk
            and r["metrics"].get("noise_v")
            and r["metrics"].get("energy_0p5mv_j")
            and r["metrics"].get("decides_in_time")
        ]
        if not pick:
            continue
        traces.append(
            _Trace(
                label,
                [r["metrics"]["noise_v"] * 1e6 for r in pick],
                [r["metrics"]["energy_0p5mv_j"] * 1e15 for r in pick],
                color=_pdk_color(pdk),
                symbol=[marks[r["params"]["latch"]] for r in pick],
            )
        )
    for latch, marker in marks.items():
        traces.append(
            _Trace(latch.replace("_", " ").title(), [], [], color=palette.paper(Scheme.LIGHT), symbol=marker, legend=2)
        )
    for r in rows:
        m = r["metrics"]
        if r["pdk"] == "tsmc65" and r["label"] == "frida1" and m.get("noise_v") and m.get("energy_0p5mv_j"):
            traces.append(_frida1(m["noise_v"] * 1e6, m["energy_0p5mv_j"] * 1e15))
    sigma = [20.0, 2000.0]
    for product in (3.0, 30.0):  # fJ·mV²: E = product / σ²
        traces.append(
            _Trace(
                f"E·σ² = {product:g} fJ·mV²",
                sigma,
                [product / (s * 1e-3) ** 2 for s in sigma],
                color=palette.guide(Scheme.LIGHT),
                lines=True,
                dash=True,
                legend=0,
            )
        )
    return _Drawing(
        "comp_energy_noise",
        [
            _Panel(
                _Axis("Input-referred noise (µV)", log=True, limits=(20, 2000), ticks=_decades(2, 3, _plain)),
                _Axis("Energy per decision (fJ)", log=True, limits=(5, 2e4), ticks=_decades(1, 4, _plain)),
                traces,
                legend=("Process", "upper right"),
                legend2=("Latch", "lower left"),
            )
        ],
        height_in=4.0,
    )


def capdac_area_bits(rows: list[dict]) -> Plot:
    """CDAC layout area against resolution, against the kT/C rule (area ∝ capacitance ∝ 4^N)."""
    drawn = [r for r in rows if r["metrics"].get("layout_area_um2")]
    points = []
    for impl, shift in (("DIFFERENCE_CAPS", -0.08), ("UNIT_CAPS", 0.08)):  # the two builds side by side
        for scale in (1, 2):
            pick = [r for r in drawn if r["params"]["weight_impl"] == impl and r["params"]["scale"] == scale]
            if pick:
                points.append(
                    Points(
                        [r["params"]["bits"] + shift for r in pick],
                        [r["metrics"]["layout_area_um2"] for r in pick],
                        f"{impl.replace('_', ' ').lower()}, {scale}× kT/C",
                    )
                )
    anchor = sorted(
        r["metrics"]["layout_area_um2"] for r in drawn if r["params"]["bits"] == 12 and r["params"]["scale"] == 2
    )
    middle = anchor[len(anchor) // 2]
    bits = _sampled(10, 14)
    frida1 = [r for r in drawn if r["label"] == "frida1"]
    return Plot(
        name="capdac_area_bits",
        title="",
        x_label="Resolution (bits)",
        y_label="Layout area per side (µm²)",
        x=bits.tolist(),
        series={"∝ 4^N": [middle * 4.0 ** (b - 12) for b in bits]},
        y_log=True,
        x_ticks="integer",
        legend_title="Weight build",
        dashed=["∝ 4^N"],
        points=points,
        notes=[Note(12, r["metrics"]["layout_area_um2"], "FRIDA-1") for r in frida1],
    )


def capdac_gap_redundancy(rows: list[dict]) -> _Drawing:
    """The 95th-percentile missing level no calibration recovers, at 1 % mismatch, against redundant
    cycles, coloured by resolution and marked by scheme."""
    traces = []
    schemes = (("BINARY", "o"), ("MSB_SPLIT", "s"), ("LSB_SPLIT", "v"), ("MSB_REDIST", "^"))
    for bits, color in (
        (10, palette.curves(Scheme.LIGHT)[0]),
        (12, palette.curves(Scheme.LIGHT)[1]),
        (14, palette.curves(Scheme.LIGHT)[2]),
    ):
        for scheme, symbol in schemes:
            pick = [
                r
                for r in rows
                if r["params"]["bits"] == bits
                and r["params"]["redundancy"] == scheme
                and r["metrics"].get("mc_a10_gap_p95_lsb") is not None
            ]
            if not pick:
                continue
            traces.append(
                _Trace(
                    f"{bits} bit",
                    [r["params"]["extra"] for r in pick],
                    [r["metrics"]["mc_a10_gap_p95_lsb"] for r in pick],
                    color=color,
                    symbol=symbol,
                    legend=1 if scheme == "BINARY" else 0,
                )
            )
    for r in rows:
        if r["label"] == "frida1" and r["metrics"].get("mc_a10_gap_p95_lsb") is not None:
            traces.append(_frida1(r["params"]["extra"], r["metrics"]["mc_a10_gap_p95_lsb"]))
    for scheme, symbol in schemes:
        traces.append(
            _Trace(scheme.replace("_", " ").title(), [], [], color=palette.paper(Scheme.LIGHT), symbol=symbol, legend=2)
        )
    traces.append(
        _Trace("1 LSB", [-0.5, 6.5], [1.0, 1.0], color=palette.guide(Scheme.LIGHT), lines=True, dash=True, legend=0)
    )
    return _Drawing(
        "capdac_gap_redundancy",
        [
            _Panel(
                _Axis("Redundant decisions", limits=(-0.5, 6.5), ticks=[(e, str(e)) for e in range(7)]),
                _Axis("Uncalibratable gap, 95th percentile (LSB)", limits=(0, 4)),
                traces,
                legend=("Resolution", "upper right"),
                legend2=("Scheme", "upper left"),
            )
        ],
        height_in=3.4,
    )


def enob_ctot() -> Plot:
    """ENOB with quantization and kT/C noise only, against the capacitance per side, for 10, 12 and
    14 bits on a 1.2 V differential full scale; each point is the kT/C minimum, 2kT/C = LSB²/12."""
    k_t = 1.380649e-23 * 300.0
    full_scale = 1.2
    cap = _sampled(1e-15, 1e-10, log=True)
    series, least = {}, []
    for bits in (10, 12, 14):
        lsb = full_scale / 2**bits
        q = lsb**2 / 12
        series[f"{bits} bit"] = [bits - 0.5 * math.log2(1 + (2 * k_t / c) / q) for c in cap]
        least.append((24 * k_t / lsb**2, bits - 0.5))
    return Plot(
        name="enob_ctot",
        title="",
        x_label="Capacitance per side (F)",
        y_label="ENOB (quantization and kT/C)",
        x=cap.tolist(),
        series=series,
        x_log=True,
        y_range=(6.0, 14.5),
        legend_title="Resolution",
        points=[Points([c for c, _ in least], [enob for _, enob in least], "2kT/C = LSB²/12")],
    )


SWITCH_SYMBOLS = {"TGATE": "o", "NMOS": "s", "PMOS": "v", "BOOTSTRAP": "^"}


def top_level(samp_rows: list[dict], comp_rows: list[dict]) -> _Drawing:
    """Each block's figure of merit against its layout area, coloured by process and marked by
    topology: the switch's on-resistance, the comparator's E·σ²."""
    marks = _marks(comp_rows, "latch", comp.Latch)
    samp_traces, comp_traces = [], []
    for pdk, label in PDK_LABELS.items():
        pick = [
            r
            for r in samp_rows
            if r["pdk"] == pdk and r["metrics"].get("ron_ohm") and r["metrics"].get("layout_area_um2")
        ]
        if pick:
            samp_traces.append(
                _Trace(
                    label,
                    [r["metrics"]["layout_area_um2"] for r in pick],
                    [r["metrics"]["ron_ohm"] for r in pick],
                    color=_pdk_color(pdk),
                    symbol=[SWITCH_SYMBOLS.get(r["params"]["switch_type"], "o") for r in pick],
                )
            )
        pick = [
            r
            for r in comp_rows
            if r["pdk"] == pdk
            and r["metrics"].get("noise_v")
            and r["metrics"].get("energy_0p5mv_j")
            and r["metrics"].get("layout_area_um2")
            and r["metrics"].get("decides_in_time")
        ]
        if pick:
            comp_traces.append(
                _Trace(
                    label,
                    [r["metrics"]["layout_area_um2"] for r in pick],
                    [r["metrics"]["energy_0p5mv_j"] * 1e15 * (r["metrics"]["noise_v"] * 1e3) ** 2 for r in pick],
                    color=_pdk_color(pdk),
                    symbol=[marks[r["params"]["latch"]] for r in pick],
                    legend=0,
                )
            )
    for kind, marker in SWITCH_SYMBOLS.items():
        samp_traces.append(
            _Trace(
                kind.title() if kind != "TGATE" else "Transmission gate",
                [],
                [],
                color=palette.paper(Scheme.LIGHT),
                symbol=marker,
                legend=2,
            )
        )
    return _Drawing(
        "top_level",
        [
            _Panel(
                _Axis("Layout area (µm²)", log=True, ticks=_decades(0, 3, _plain)),
                _Axis("On-resistance (Ω)", log=True, ticks=_decades(1, 4, _plain)),
                samp_traces,
                title="Sampling switch",
                legend=("Process", "upper right"),
                legend2=("Switch", "lower left"),
            ),
            _Panel(
                _Axis("Layout area (µm²)", log=True, ticks=_decades(1, 4, _plain)),
                _Axis("E·σ² (fJ·mV²)", log=True, ticks=_decades(0, 3, _plain)),
                comp_traces,
                title="Comparator",
                legend=("", "upper right"),
            ),
        ],
        height_in=3.6,
    )


# ---------------------------------------------------------------- switching energy (charge accounting)

SWITCHING_SCHEMES = (
    ("conventional", "Conventional"),
    ("monotonic", "Monotonic"),
    ("vcm", "Vcm-based"),
)


def _switch(cap: np.ndarray, vb: np.ndarray, vt: float, new: np.ndarray, rail: float) -> tuple[float, float]:
    """One switching event of an ideal array with a floating top plate: the top plate's new
    voltage (charge conservation, @eq:switching) and the charge the rail at `rail` delivers to the
    plates the event connects to it."""
    vt_new = vt + float(np.sum(cap * (new - vb)) / np.sum(cap))
    on = new == rail
    return vt_new, float(np.sum(cap[on] * ((rail - vt_new) - (vb[on] - vt))))


def switching_energy(scheme: str, bits: int, vin: float) -> float:
    """Reference energy of one conversion of a differential input `vin` (-1..1) by an ideal
    binary array, in C·Vref² (unit capacitor C, Vref = 1), by charge accounting at each switching
    event: conventional, with N-bit arrays and bottom-plate sampling, each bit tried at Vref and,
    when too high, returned in the same event that tries the next [@ginsburg2005]; monotonic, with
    (N-1)-bit arrays and top-plate sampling, the higher side's next capacitor from Vref to ground
    [@liu2010]; Vcm-based, from Vcm, the higher side's next capacitor to ground and the lower's to
    Vref, the Vcm rail's energy counted at its voltage [@zhu2010]."""
    vcm = 0.5
    tops = [vcm + vin / 2, vcm - vin / 2]
    total = 0.0
    if scheme == "conventional":
        cap = np.array([2.0 ** (bits - 1 - i) for i in range(bits)] + [1.0])
        plates = [np.full(cap.size, tops[0]), np.full(cap.size, tops[1])]
        tops = [vcm, vcm]  # the input on the bottom plates, the top plates at Vcm
        reset = [None, None]
        for k in range(bits):
            for side in (0, 1):
                new = plates[side].copy()
                if k == 0:
                    new[:] = 0.0
                if reset[side] is not None:
                    new[reset[side]] = 0.0
                new[k] = 1.0
                tops[side], charge = _switch(cap, plates[side], tops[side], new, 1.0)
                total += charge
                plates[side] = new
            high = tops[0] > tops[1]  # the trial overshoots where the top sits above the other side
            reset = [k if high else None, None if high else k]
        return total
    cap = np.array([2.0 ** (bits - 2 - i) for i in range(bits - 1)] + [1.0])
    plates = [np.full(cap.size, 1.0 if scheme == "monotonic" else vcm) for _ in (0, 1)]
    for k in range(bits - 1):
        high = 0 if tops[0] > tops[1] else 1
        for side in (0, 1):
            if scheme == "monotonic" and side != high:
                continue
            new = plates[side].copy()
            new[k] = 0.0 if side == high else 1.0
            vt_old = tops[side]
            tops[side], charge = _switch(cap, plates[side], vt_old, new, 1.0)
            total += charge
            if scheme == "vcm":
                total += vcm * _switch(cap, plates[side], vt_old, new, vcm)[1]
            plates[side] = new
    return total


def _codes(bits: int, points: int = 1024) -> np.ndarray:
    """Differential inputs at the centres of `points` evenly spaced codes of an N-bit converter."""
    codes = np.linspace(0, 2**bits - 1, min(points, 2**bits)).round()
    return -1 + (codes + 0.5) * 2 / 2**bits


def switching_energy_code() -> Plot:
    """Each scheme's reference energy over the output code of a 10-bit converter."""
    bits = 10
    vins = _codes(bits)
    series = {}
    for scheme, label in SWITCHING_SCHEMES:
        energy = [switching_energy(scheme, bits, v) for v in vins]
        series[f"{label} (mean {np.mean(energy):.1f})"] = energy
    return Plot(
        name="switching_energy_code",
        title="",
        x_label="Output code",
        y_label="Reference energy (C·Vref²)",
        x=((vins + 1) / 2 * 2**bits - 0.5).tolist(),
        series=series,
        y_range=(0.0, 2300.0),  # room over the curves for their legend
        x_ticks="code",
    )


def switching_energy_bits() -> Plot:
    """Each scheme's mean reference energy per conversion over the resolution."""
    resolutions = list(range(6, 15))
    return Plot(
        name="switching_energy_bits",
        title="",
        x_label="Resolution (bits)",
        y_label="Mean reference energy (C·Vref²)",
        x=[float(n) for n in resolutions],
        series={
            label: [float(np.mean([switching_energy(scheme, n, v) for v in _codes(n, 256)])) for n in resolutions]
            for scheme, label in SWITCHING_SCHEMES
        },
        y_log=True,
        x_ticks="integer",
    )


def cdac_limits() -> Plot:
    """The least capacitance per side for noise (2kT/C = LSB²/12, @eq:cmin-noise) and for matching
    (the mid-code transition at a quarter LSB, @eq:cmin-matching), over the resolution, for a
    top-plate-sampled array of N - 1 bits per side, at published single-capacitor coefficients."""
    k_t = 1.380649e-23 * 300.0
    full_scale = 1.2
    bits = list(range(8, 17))
    series = {"Noise, 2kT/C = LSB²/12": [24 * k_t / (full_scale / 2**n) ** 2 for n in bits]}
    for coefficient, source in ((0.0022, "0.22"), (0.0085, "0.85")):
        sigma = 0.25  # LSB at the mid-code transition
        dac = [n - 1 for n in bits]  # top-plate sampling: an (N-1)-bit array per side
        series[f"Matching, A_C = {source} %·√fF"] = [
            2**m * (2**m - 1) * (coefficient / sigma) ** 2 * 1e-15 for m in dac
        ]
    return Plot(
        name="cdac_limits",
        title="",
        x_label="Resolution (bits)",
        y_label="Least capacitance per side (F)",
        x=[float(n) for n in bits],
        series=series,
        y_log=True,
        y_range=_room((c for values in series.values() for c in values), 100),
        x_ticks="integer",
        dashed=[label for label in series if label.startswith("Matching")],
    )


# ---------------------------------------------------------------- a record's own figures (the pipeline's Plot specs)


def record_detail(record: Path, detail: str, name: str) -> Plot | Figure | None:
    """One of a record's figures (its stored spec, ``details``) as the thesis figure ``name``; None
    where the record or the figure is not there."""
    if not record.exists():
        return None
    spec = next((d for d in json.loads(record.read_text()).get("details", []) if d["name"] == detail), None)
    return None if spec is None else replace(plot.read(spec), name=name)


def _record(block: str, run: str, pdk: str, label: str) -> Path:
    for path in sorted((build_dir() / block / run / pdk).glob("*/instance.json")):
        if json.loads(path.read_text()).get("label") == label:
            return path
    return build_dir() / block / run / pdk / "missing" / "instance.json"


# FRIDA-1's instances in the grids, and the generated FRIDA converter
RECORD_FIGURES = (
    (
        "samp",
        RUNS["samp"],
        "tsmc65",
        "scaled(tgate, mos_w=32, dummy=False)",
        ("ron_vin", "track_error_vin", "pedestal_vin"),
    ),
    ("comp", RUNS["comp"], "tsmc65", "frida1", ("scurve", "noise_cm", "metastability", "energy_supply")),
    ("capdac", RUNS["capdac"], "tsmc65", "frida1", ("settling_stage", "mismatch_gap", "mismatch_inl", "dac_inl")),
)
ADC_RECORD = ("adc", "e2e_adc_gen", "tsmc65", "frida1")
ADC_FIGURES = (
    "redundancy",
    "mismatch_margin",
    "mismatch_dnl",
    "enob_rate",
    "power_rate",
    "spectrum_low",
    "inl",
    "inl_calibrated",
    "hsu_rate",
    "calibration_weights",
    "noise_spectrum",
    "trajectory",
    "reference_noise",
)


def adc_record() -> Path:
    block, run, pdk, label = ADC_RECORD
    return build_dir() / block / run / pdk / label / "instance.json"


def adc_ladder() -> Plot | Figure | None:
    """The generated FRIDA design's ENOB as impairments are added (its behavioral record's ladder),
    over at least 9.5 to 12.2 bits."""
    ladder = record_detail(adc_record(), "enob_ladder", "adc_ladder")
    return replace(ladder, title="", y_range=(9.5, 12.2)) if isinstance(ladder, Plot) else ladder


def record_figures() -> list[Plot | Figure]:
    out = []
    for block, run, pdk, label, details in RECORD_FIGURES:
        path = _record(block, run, pdk, label)
        out += [record_detail(path, detail, f"rec_{block}_{detail}") for detail in details]
    out += [record_detail(adc_record(), detail, f"rec_adc_{detail}") for detail in ADC_FIGURES]
    return [figure for figure in out if figure is not None]


def block_figures() -> list[Plot | Figure | _Drawing]:
    """The block chapters' figures, where the pipeline's records are present (skipped otherwise)."""
    out: list[Plot | Figure | _Drawing] = [enob_ctot(), cdac_limits(), switching_energy_code(), switching_energy_bits()]
    ladder = adc_ladder()
    if ladder is not None:
        out.append(ladder)
    samp_rows, comp_rows = records("samp"), records("comp")
    if samp_rows and comp_rows:
        out.append(top_level(samp_rows, comp_rows))
    makers: Sequence[tuple[str, Sequence[Callable[[list[dict]], Plot | Figure | _Drawing]]]] = (
        ("samp", (samp_ron_width, samp_boost_pedestal)),
        ("comp", (comp_energy_noise,)),
        ("capdac", (capdac_area_bits, capdac_gap_redundancy)),
    )
    for block, make in makers:
        rows = records(block)
        if not rows:
            print(f"figures: no {block} records under {build_dir()}; its figures are skipped")
            continue
        out += [maker(rows) for maker in make]
    return out + record_figures()


def figures() -> list[Plot | Figure | _Drawing]:
    s = adc_survey
    enob = _Axis("Effective number of bits (ENOB)", limits=(5.6, 16.4), ticks=[(v, f"{v}") for v in range(6, 17, 2)])
    area = _Axis("ADC area (µm²)", log=True, limits=(2e2, 3e5), ticks=_decades(3, 5, _plain))
    return [
        hit_rate(),
        counting_rate(),
        survey(
            "survey_enob_vs_rate",
            _Axis("Nyquist conversion rate (MS/s)", log=True, ticks=_decades(-1, 4, _plain)),
            enob,
            lambda p: p.nyquist_rate_hz / 1e6,
            lambda p: p.enob,
            (s.FRIDA_TARGET_SAMPLING_RATE_HZ / 1e6, s.FRIDA_TARGET_ENOB),
        ),
        survey(
            "survey_enob_vs_energy",
            _Axis("Energy per conversion (pJ)", log=True, ticks=_decades(-1, 3, _plain)),
            enob,
            lambda p: p.conversion_energy_pj,
            lambda p: p.enob,
            (s.FRIDA_TARGET_CONVERSION_ENERGY_PJ, s.FRIDA_TARGET_ENOB),
            legends=("upper left", "lower right"),
        ),
        survey(
            "survey_fomw_vs_area",
            area,
            _Axis("Walden FoM (fJ/conversion-step)", log=True, ticks=_decades(-1, 3, _plain)),
            lambda p: p.area_mm2 * 1e6,
            lambda p: p.walden_fom_fj,
            (s.FRIDA_TARGET_AREA_UM2, s.FRIDA_TARGET_WALDEN_FOM_FJ),
            legends=("upper left", "upper right"),
        ),
        *block_figures(),
    ]


def main() -> None:
    """Every figure written into figures/: ``<name>.pdf`` and ``<name>.svg``."""
    OUT.mkdir(exist_ok=True)
    style.register_fonts(FONTS)
    with matplotlib.rc_context(style.rc()):  # the look at saving too: the tight box, the embedded fonts
        for spec in figures():
            if isinstance(spec, _Drawing):
                _write(spec)
            else:
                mpl.render(spec, OUT / spec.name)
                (OUT / f"{spec.name}.svg").write_text(svg.svg(spec))
            print(OUT / spec.name)


if __name__ == "__main__":
    main()
