"""A plot's axes as every renderer draws them: each axis's unit prefix, its range and its ticks, from
the spec alone (``x_axis``, ``y_axis``, ``second_axis``, ``scale``), so that a page's SVG and a
PDF's figure show the same numbers at the same places.

Ref: matplotlib's defaults, which the ranges and the linear ticks follow: a margin of 5 % of the
data's extent on each side (in decades on a log axis; none past a map's own edge), tick steps of 1,
2, 2.5 or 5 times a power of ten (``ticker.MaxNLocator``), and four or five minor intervals to a
step (``ticker.AutoMinorLocator``).
"""

from __future__ import annotations

import math
import textwrap
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from enum import Enum, auto

from frida_core.plot import Heatmap, Plot, Points, SecondAxis


class Ticks(Enum):
    """What an axis counts, which decides its ticks: a continuous quantity, whole numbers (never an
    exponent), an index of steps (every step ticked, 0 and at least every second one labelled), or
    names (one tick to a name, nothing between)."""

    REAL = auto()
    WHOLE = auto()
    STEP = auto()
    NAMES = auto()


def ticks_of(hint: str | None, names: Sequence[str] | None) -> Ticks:
    """A spec's tick hint as its kind (``Plot.x_ticks``: "integer", "code", "step", "real")."""
    if names is not None:
        return Ticks.NAMES
    match hint:
        case "integer" | "code":
            return Ticks.WHOLE
        case "step":
            return Ticks.STEP
    return Ticks.REAL


def unit_of(label: str) -> tuple[int, str]:
    """Where a label's unit starts (the parenthesis ending it, one of its own included:
    ``V/sqrt(Hz)``) and the unit; (-1, "") where it has none."""
    depth, start = 0, -1
    for index in range(len(label) - 1, -1, -1) if label.endswith(")") else ():
        depth += {")": 1, "(": -1}.get(label[index], 0)
        if depth == 0:
            start = index
            break
    return start, (label[start + 1 : -1] if start >= 0 else "")


def scalable(unit: str) -> bool:
    """Whether a unit takes an SI prefix."""
    return unit in (
        "s",
        "V",
        "A",
        "J",
        "W",
        "F",
        "Hz",
        "Ω",
        "ohm",
        "C",
        "V/C",
        "V/√Hz",
        "V/sqrt(Hz)",
        "Hz/V",
        "s/V",
        "m",
    )


def prefix(exponent: int) -> str:
    """The SI prefix of a power of ten, a multiple of three from -18 to 12."""
    return {-18: "a", -15: "f", -12: "p", -9: "n", -6: "µ", -3: "m", 0: "", 3: "k", 6: "M", 9: "G", 12: "T"}[exponent]


def scaled(label: str, values: Iterable[float | None], *, log: bool = False) -> tuple[str, float]:
    """An axis's label with the SI prefix that brings its largest finite magnitude into [1, 1000),
    and the factor its values take; a log axis whose values span more than three decades stays in
    its base unit (1 kHz to 100 GHz ticked 10^3 to 10^11 Hz, not 10^-6 to 10^2 GHz)."""
    start, unit = unit_of(label)
    finite = [abs(value) for value in values if value is not None and math.isfinite(value) and value]
    if not scalable(unit) or not finite or log and max(finite) > 1e3 * min(finite):
        return label, 1.0
    exponent = max(-18, min(12, math.floor(math.log10(max(finite)) / 3) * 3))
    return f"{label[:start]}({prefix(exponent)}{unit})", 10.0**-exponent


@dataclass(frozen=True)
class Axis:
    """One axis, resolved: its label with its prefixed unit, the factor the spec's values take onto
    it, its range, whether it is logarithmic, its labelled ticks and the unlabelled ones between,
    and whether its labels are names set at an angle."""

    label: str
    factor: float
    low: float
    high: float
    log: bool
    ticks: tuple[float, ...]
    labels: tuple[str, ...]
    minor: tuple[float, ...]
    angled: bool = False

    def at(self, value: float) -> float:
        """Where a value on the axis (in its prefixed unit) lies along it, 0 at its low end and 1 at
        its high end; NaN where it has no place (not a number, or not positive on a log axis)."""
        if value is None or not math.isfinite(value) or (self.log and value <= 0):
            return math.nan
        if self.log:
            return (math.log10(value) - math.log10(self.low)) / (math.log10(self.high) - math.log10(self.low))
        return (value - self.low) / (self.high - self.low)

    def of(self, value: float | None) -> float:
        """A spec's value on this axis, in its prefixed unit (NaN for none)."""
        return math.nan if value is None else value * self.factor


def wrapped(text: str, upright: bool = False) -> list[str]:
    """A title's or a label's lines, broken at spaces to what a figure holds at the text's size (56
    characters across a column's width; 36 up its height, a y label's): the same on a page and in
    print; none for no text."""
    return textwrap.wrap(text, 36 if upright else 56)


def nice(rough: float) -> float:
    """The smallest 1, 2 or 5 times a power of ten at least ``rough``."""
    power = 10.0 ** math.floor(math.log10(rough))
    return next(m * power for m in (1, 2, 5, 10) if m * power >= rough * (1 - 1e-9))


def _decimals(step: float) -> int:
    """The decimals a tick at a multiple of ``step`` needs."""
    exponent = math.floor(math.log10(step) + 1e-9)
    mantissa = round(step / 10.0**exponent, 6)
    return max(0, -exponent + (1 if mantissa == 2.5 else 0))


def _plain(value: float, decimals: int) -> str:
    text = f"{value:.{decimals}f}"
    return "0" if float(text) == 0 else text.replace("-", "−")


def linear_ticks(
    low: float, high: float, kind: Ticks, most: int = 8
) -> tuple[tuple[float, ...], tuple[str, ...], tuple[float, ...]]:
    """A linear axis's labelled ticks, their labels and the ticks between over [low, high]: at most
    ``most`` steps of 1, 2, 2.5 or 5 times a power of ten (whole numbers: of 1, 2 or 5 and never
    under 1; steps: every step ticked, as many labelled as fit)."""
    span = high - low
    if kind is Ticks.REAL:
        power = 10.0 ** math.floor(math.log10(span / most))
        step = next(m * power for m in (1, 2, 2.5, 5, 10, 20) if span / (m * power) <= most)
    elif kind is Ticks.STEP and span <= 4 * most:  # an index of steps: every one or every second labelled
        step = 1.0 if span <= most else 2.0
    else:
        step = max(1.0, nice(span / most))
    first, last = math.ceil(low / step - 1e-9), math.floor(high / step + 1e-9)
    ticks = tuple(round(k * step, 12) for k in range(first, last + 1))
    labels = tuple(_plain(tick, _decimals(step)) for tick in ticks)
    if kind is Ticks.REAL:
        mantissa = round(step / 10.0 ** math.floor(math.log10(step) + 1e-9), 6)
        parts = 4 if mantissa == 2 else 5
        between = [round((k + j / parts) * step, 12) for k in range(first - 1, last + 1) for j in range(1, parts)]
    else:
        whole = range(math.ceil(low - 1e-9), math.floor(high + 1e-9) + 1)
        between = [float(k) for k in whole if step > 1 and k % step and (high - low) <= 200]
    return ticks, labels, tuple(tick for tick in between if low <= tick <= high)


def log_label(value: float) -> str:
    """A positive tick's label: plain from 0.001 to 99999, a mantissa times a power of ten beyond
    (``2×10^{5}``; a renderer sets the braces' digits raised)."""
    exponent = math.floor(math.log10(value) + 1e-9)
    if -3 <= exponent <= 4:
        return f"{value:.6g}"
    mantissa = float(f"{value / 10.0**exponent:.3g}")
    return f"10^{{{exponent}}}" if mantissa == 1 else f"{mantissa:g}×10^{{{exponent}}}"


def log_ticks(low: float, high: float) -> tuple[tuple[float, ...], tuple[str, ...], tuple[float, ...]]:
    """A log axis's labelled ticks, their labels and the ticks between over [low, high]: under 0.8
    decades linear steps of 1, 2 or 5 times a power of ten, each labelled in full; to 2.5 decades 1,
    2 and 5 of each decade; beyond, the decades (every second or more past 7), plainly where they
    all read so (0.001 to 10000) and as powers of ten otherwise; the digits between ticked,
    unlabelled."""
    decades = math.log10(high / low)
    if decades < 0.8:
        step = nice((high - low) / 5)
        ticks = [k * step for k in range(math.ceil(low / step - 1e-9), math.floor(high / step + 1e-9) + 1)]
        labels = [f"{tick:.6g}" for tick in ticks]
    elif decades <= 2.5:
        ticks = [
            float(f"{mantissa * 10.0**exponent:.6g}")
            for exponent in range(math.floor(math.log10(low)), math.ceil(math.log10(high)) + 1)
            for mantissa in (1, 2, 5)
        ]
        ticks = [tick for tick in ticks if low <= tick <= high]
        labels = [log_label(tick) for tick in ticks]
    else:
        every = 1 if decades <= 7 else math.ceil(decades / 7)
        first, last = math.ceil(math.log10(low) - 1e-9), math.floor(math.log10(high) + 1e-9)
        exponents = list(range(math.ceil(first / every) * every, last + 1, every))
        plain = first >= -3 and last <= 4
        ticks = [10.0**exponent for exponent in exponents]
        labels = [log_label(10.0**e) if plain or e in (0, 1) else f"10^{{{e}}}" for e in exponents]
    digits = [
        float(f"{digit * 10.0**exponent:.6g}")
        for exponent in range(math.floor(math.log10(low)), math.ceil(math.log10(high)) + 1)
        for digit in range(1, 10)
    ]
    shown = {round(math.log10(tick), 9) for tick in ticks}
    between = [digit for digit in digits if low <= digit <= high and round(math.log10(digit), 9) not in shown]
    return tuple(ticks), tuple(labels), tuple(between)


def _view(values: Sequence[float], log: bool, sticky: tuple[float, float] | None) -> tuple[float, float]:
    """The range an axis shows over its values: their extent with a margin of 5 % on each side (of
    its decades on a log axis), none past a map's own edge (``sticky``: the map's extent) where the
    values end at it; a single value its own surroundings."""
    low, high = min(values), max(values)
    if high == low:
        if log:
            return low / 10**0.5, high * 10**0.5
        pad = abs(low) * 0.05 or 0.5
        return low - pad, high + pad
    at_low = sticky is not None and low == sticky[0]
    at_high = sticky is not None and high == sticky[1]
    if log:
        margin = 0.05 * math.log10(high / low)
        return low / (1 if at_low else 10**margin), high * (1 if at_high else 10**margin)
    margin = 0.05 * (high - low)
    return low - (0 if at_low else margin), high + (0 if at_high else margin)


def _finite(values: Iterable[float | None], log: bool) -> list[float]:
    return [v for v in values if v is not None and math.isfinite(v) and (not log or v > 0)]


def crowded(names: Sequence[str]) -> bool:
    """Whether names along an axis would run into each other where they stand flat: more than six,
    or the longest wider than its share of the 44 characters a column's frame holds in print (the
    narrower of the two renderers, so that a page angles the names print does)."""
    return len(names) > 6 or (len(names) > 1 and (max(map(len, names)) + 1) * len(names) > 44)


def _resolved(
    label: str,
    shown: Sequence[float | None],
    more: Sequence[float | None],
    *,
    log: bool,
    kind: Ticks,
    names: Sequence[str] | None,
    edges: Sequence[float] | None,
    most: int,
) -> Axis:
    """An axis over the values it shows: ``shown`` decide its unit's prefix and, with ``more`` (its
    markers, bands and the range it spans at least), its range; ``edges`` a map's cell edges on it."""
    factor = 1.0
    if names is None:
        label, factor = scaled(label, [*shown, *(edges or ())], log=log)
    values = _finite([v * factor for v in [*shown, *more, *(edges or ())] if v is not None], log)
    if not values:
        values = [1.0, 10.0] if log else [0.0, 1.0]
    held = _finite([e * factor for e in edges], log) if edges else []
    sticky = (min(held), max(held)) if held else None
    low, high = _view(values, log, sticky)
    if names is not None:
        ticks = tuple(float(index) for index in range(len(names)) if low <= index <= high)
        return Axis(label, 1.0, low, high, False, ticks, tuple(names[int(t)] for t in ticks), (), crowded(names))
    if log:
        return Axis(label, factor, low, high, True, *log_ticks(low, high))
    return Axis(label, factor, low, high, False, *linear_ticks(low, high, kind, most))


def shared_x_axis(plots: Sequence[Plot]) -> Axis:
    """The x axis several plots share (a figure's panels): the first's label, scale and ticks, over
    every x any of them lists (a failed point's among them, so that curves with gaps at their ends
    share their range), their maps', points' and outlines' x, their markers and bands."""
    first = plots[0]
    shown = [
        v
        for plot in plots
        for v in (*plot.x, *(v for p in plot.points for v in p.x), *(v for s in plot.shapes for v in s.x))
    ]
    more = [
        v
        for plot in plots
        for v in (*(m.at for m in plot.x_markers), *(e for b in plot.x_bands for e in (b.low, b.high)))
    ]
    edges = [v for plot in plots if plot.heatmap for v in plot.heatmap.x]
    return _resolved(
        first.x_label,
        shown,
        more,
        log=first.x_log,
        kind=ticks_of(first.x_ticks, first.x_labels),
        names=first.x_labels,
        edges=edges or None,
        most=6,  # an x axis's labels stand side by side: fewer than a y axis's, which stack
    )


def shared_y_axis(plots: Sequence[Plot]) -> Axis:
    """The y axis several plots share: the first's label, scale and ticks, over every series,
    decision path, map, point and outline of any of them, their markers, and the ranges they span
    at least."""
    first = plots[0]
    shown = [
        v
        for plot in plots
        for v in (
            *(v for series in plot.series.values() for v in series),
            *(v for path in plot.paths for v in path["y"]),
            *(v for p in plot.points for v in p.y),
            *(v for s in plot.shapes for v in s.y),
        )
    ]
    more = [v for plot in plots for v in (*(m.at for m in plot.y_markers), *(plot.y_range or ()))]
    edges = [v for plot in plots if plot.heatmap for v in plot.heatmap.y]

    def resolved(most: int) -> Axis:
        return _resolved(
            first.y_label,
            shown,
            more,
            log=first.y_log,
            kind=ticks_of(first.y_ticks, first.y_labels),
            names=first.y_labels,
            edges=edges or None,
            most=most,
        )

    axis = resolved(8)
    if all(plot.equal for plot in plots) and not first.y_log and first.y_labels is None:
        # x and y at one scale (a board's map): y's ticks as far apart as x's, so a flat frame holds
        # the few it has room for, not eight in a strip
        x = shared_x_axis(plots)
        if not x.log and len(x.ticks) >= 2 and x.ticks[1] > x.ticks[0]:
            fitting = int((axis.high - axis.low) / (x.ticks[1] - x.ticks[0])) + 1
            if fitting < 8:
                axis = resolved(max(2, fitting))
    return axis


def x_axis(plot: Plot) -> Axis:
    """A plot's x axis (``shared_x_axis`` of it alone)."""
    return shared_x_axis([plot])


def y_axis(plot: Plot) -> Axis:
    """A plot's y axis (``shared_y_axis`` of it alone)."""
    return shared_y_axis([plot])


def second_axis(first: Axis, x2: SecondAxis) -> Axis:
    """The axis along a plot's top, linear in its x: the range ``first`` shows, in the second's unit
    (its prefix its own)."""
    base_low, base_high = (
        (first.low / first.factor) * x2.scale + x2.offset,
        (first.high / first.factor) * x2.scale + x2.offset,
    )
    label, factor = scaled(x2.label, [base_low, base_high])
    low, high = sorted((base_low * factor, base_high * factor))
    return Axis(label, factor, low, high, False, *linear_ticks(low, high, Ticks.REAL, most=6))


class Corner(Enum):
    """A corner of a plot's frame, where its legend stands."""

    UPPER_LEFT = auto()
    UPPER_RIGHT = auto()
    LOWER_LEFT = auto()
    LOWER_RIGHT = auto()


def legend_entries(plot: Plot) -> list[str]:
    """A plot's legend entries: its series, then its labelled sets of points in one colour; none
    where there is but one (a single curve needs no legend)."""
    entries = [*plot.series, *(points.label for points in plot.points if points.label and points.values is None)]
    return entries if len(entries) > 1 else []


def legend_corner(plot: Plot, x: Axis, y: Axis) -> Corner:
    """The corner a plot's legend stands in, the same on a page and in print: the one whose box
    covers the fewest of the curves' points, a labelled band or marker along the top counting
    against the upper corners; the upper left first among equals."""
    entries = legend_entries(plot)
    wide = min(0.6, 0.09 + 0.014 * max((len(entry) for entry in entries), default=0))
    high = min(0.9, 0.055 * (len(entries) + (1 if plot.legend_title else 0)) + 0.03)
    marks = [
        (x.at(x.of(px)), y.at(y.of(py)))
        for values in plot.series.values()
        for px, py in zip(plot.x, values, strict=False)
        if py is not None
    ]
    labelled = [
        x.at(x.of((band.low * band.high) ** 0.5 if x.log and band.low > 0 else (band.low + band.high) / 2))
        for band in plot.x_bands
        if band.label
    ]
    labelled += [x.at(x.of(marker.at)) for marker in plot.x_markers if marker.label]

    def covered(corner: Corner) -> float:
        left = corner in (Corner.UPPER_LEFT, Corner.LOWER_LEFT)
        upper = corner in (Corner.UPPER_LEFT, Corner.UPPER_RIGHT)
        x0, x1 = (0.0, wide) if left else (1 - wide, 1.0)
        y0, y1 = (1 - high, 1.0) if upper else (0.0, high)
        inside = sum(1 for px, py in marks if x0 <= px <= x1 and y0 <= py <= y1) / max(1, len(marks))
        return inside + (sum(0.2 for at in labelled if x0 - 0.05 <= at <= x1 + 0.05) if upper else 0.0)

    return min(Corner, key=lambda corner: (covered(corner), corner.value))


@dataclass(frozen=True)
class Scale:
    """A colour bar, resolved: its title with its prefixed unit, the factor the values take, the
    range the colours span, whether by decade, and its labelled ticks."""

    label: str
    factor: float
    low: float
    high: float
    log: bool
    ticks: tuple[float, ...]
    labels: tuple[str, ...]

    def at(self, value: float | None) -> float:
        """Where a value (in the spec's unit) lies between the colours' ends, 0 to 1; NaN where it
        holds nothing (not a number, or not positive by decade)."""
        if value is None or not math.isfinite(value):
            return math.nan
        value *= self.factor
        if self.log:
            if value <= 0:
                return math.nan
            return (math.log10(value) - math.log10(self.low)) / (math.log10(self.high) - math.log10(self.low))
        return (value - self.low) / (self.high - self.low)


def scale(label: str, values: Iterable[float | None], log: bool) -> Scale:
    """The colour bar over a map's or a set of points' values."""
    values = list(values)
    label, factor = scaled(label, values)
    finite = _finite([v * factor for v in values if v is not None], log)
    low, high = (min(finite), max(finite)) if finite else ((1.0, 10.0) if log else (0.0, 1.0))
    if high == low:
        low, high = (
            (low / 10**0.5, high * 10**0.5)
            if log
            else (low - (abs(low) * 0.05 or 0.5), high + (abs(low) * 0.05 or 0.5))
        )
    ticks, labels, _ = log_ticks(low, high) if log else linear_ticks(low, high, Ticks.REAL, most=6)
    return Scale(label, factor, low, high, log, ticks, labels)


def heatmap_scale(heatmap: Heatmap) -> Scale:
    return scale(heatmap.label, (value for row in heatmap.z for value in row), heatmap.log)


def points_scale(points: Points) -> Scale:
    return scale(points.value_label, points.values or (), points.log)
