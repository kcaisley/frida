"""The notation drawn for a page: a ``Plot`` or a ``Figure`` of panels as SVG text in the one look
(``frida_core.style``: a box frame, ticks inward on four sides, no grid, a frameless legend), on the
axes ``frida_core.axes`` resolves, the same a print's PDF shows (``frida_core.mpl``). No script:
the colours are the page's CSS properties (``frida_core.palette.css``, following its light or dark
scheme), a curve's others fade while it or its legend entry is under the pointer, and a marked
point shows its values beside it.

    text = svg(plot)                      # a file of its own, its style inside
    text = svg(plot, standalone=False)    # for a page that carries ``palette.css()`` and ``css()``
"""

from __future__ import annotations

import base64
import bisect
import itertools
import math
import struct
import zlib
from collections.abc import Sequence
from html import escape

from frida_core import axes, palette
from frida_core.axes import Axis, Corner, Scale
from frida_core.plot import Figure, Heatmap, Plot, Points
from frida_core.style import page_figure


def css() -> str:
    """The rules every plot on a page shares (beside ``palette.css()``, which gives the colours)."""
    series = " ".join(
        f".plot .s{index + 1} {{ stroke: var(--s{index + 1}); fill: var(--s{index + 1}); }}"
        for index in range(len(palette.series_hues()))
    )
    return (
        ".plot text { fill: var(--ink); font-size: 14px; stroke: none; }\n"
        ".plot .small { font-size: 12px; } .plot .title { text-anchor: middle; }\n"
        ".plot .frame, .plot .ticks path { fill: none; stroke: var(--ink); stroke-width: 1; }\n"
        ".plot .band { fill: var(--guide); fill-opacity: .15; stroke: none; }\n"
        ".plot .marker { stroke: var(--guide); stroke-width: 1.2; stroke-dasharray: 5 4; fill: none; }\n"
        ".plot .guided { fill: var(--guide); font-size: 12px; }\n"
        ".plot .trail { fill: none; stroke: var(--guide); }\n"
        ".plot .curve { fill: none; stroke-width: 2; stroke-linejoin: round; }\n"
        ".plot .dashed .curve { stroke-dasharray: 6 4; }\n"
        ".plot .dot { r: 3; stroke: none; } .plot .key text { fill: var(--ink); }\n"
        f"{series}\n"
        ".plot .hit { fill: transparent; stroke: none; }\n"
        ".plot .tip, .plot .drop { visibility: hidden; pointer-events: none; }\n"
        ".plot .tip rect { fill: Canvas; stroke-width: 1; } .plot .tip text { font-size: 13px; }\n"
        ".plot .pt:hover .tip, .plot .pt:hover .drop { visibility: visible; } .plot .pt:hover .dot { r: 5; }\n"
        ".plot .drop { stroke-dasharray: 3 3; stroke-width: 1; fill: none; }\n"
        "svg.plot:has(.series:hover) .series:not(:hover) { opacity: .2; }\n"
        ".plot .shape { fill: none; stroke: var(--ink); stroke-width: 1.2; stroke-dasharray: 5 4; }\n"
        ".plot .shape.filled { fill: Canvas; stroke-dasharray: none; }\n"
        ".plot .cell { fill: #241F31; font-size: 11px; text-anchor: middle; }\n"
        ".plot .cell.light { fill: #fff; }\n"
    )


def _number(value: float) -> str:
    """A coordinate, to a tenth of a unit."""
    return f"{value:.1f}".rstrip("0").rstrip(".")


def _value(value: float) -> str:
    """A value as a tip states it: four significant digits."""
    return f"{value:.4g}".replace("-", "−")


def _label(text: str) -> str:
    """A tick's label as SVG text: a power of ten's exponent (``10^{5}``) raised."""
    if "^{" not in text:
        return escape(text)
    base, _, rest = text.partition("^{")
    exponent, _, after = rest.partition("}")
    return (
        f'{escape(base)}<tspan dy="-6" font-size="10">{escape(exponent)}</tspan><tspan dy="6">{escape(after)}</tspan>'
    )


def _unit(label: str) -> str:
    return axes.unit_of(label)[1]


def density_colour(share: float) -> tuple[int, int, int]:
    """A map's colour at ``share`` of the way from its least value to its greatest (0 to 1)."""
    stops = [tuple(int(stop[i : i + 2], 16) for i in (1, 3, 5)) for stop in palette.density()]
    at = min(max(share, 0.0), 1.0) * (len(stops) - 1)
    index = min(int(at), len(stops) - 2)
    low, high, part = stops[index], stops[index + 1], at - index
    return (
        round(low[0] + (high[0] - low[0]) * part),
        round(low[1] + (high[1] - low[1]) * part),
        round(low[2] + (high[2] - low[2]) * part),
    )


def _png(rows: Sequence[Sequence[tuple[int, int, int, int]]]) -> str:
    """Rows of RGBA pixels, top row first, as a PNG in a data URI."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    height, width = len(rows), len(rows[0])
    raw = b"".join(b"\x00" + bytes(channel for pixel in row for channel in pixel) for row in rows)
    data = (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", width, height, 8, 6, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )
    return "data:image/png;base64," + base64.b64encode(data).decode()


class _Box:
    """Where one plot's frame lies in the drawing, and its axes on it."""

    def __init__(self, left: float, top: float, right: float, bottom: float, x: Axis, y: Axis) -> None:
        self.left, self.top, self.right, self.bottom, self.x, self.y = left, top, right, bottom, x, y

    def px(self, value: float) -> float:
        """An x value's place (in the axis's prefixed unit), NaN where it has none."""
        return self.left + self.x.at(value) * (self.right - self.left)

    def py(self, value: float) -> float:
        return self.bottom - self.y.at(value) * (self.bottom - self.top)


def _frame(box: _Box, *, x_labels: bool, y_labels: bool, top: Axis | None) -> str:
    """The frame, the ticks inward on its four sides (the labelled ones 6 long, those between 3;
    its top side the second x axis's where the plot has one), the ticks' labels and the axes'."""
    left, top_y, right, bottom = box.left, box.top, box.right, box.bottom
    out = [
        f'<rect class="frame" x="{_number(left)}" y="{_number(top_y)}" width="{_number(right - left)}" height="{_number(bottom - top_y)}"/>'
    ]
    marks = []
    for ticks, length in ((box.x.ticks, 6), (box.x.minor, 3)):
        for tick in ticks:
            at = _number(box.px(tick))
            marks.append(f"M{at} {_number(bottom)}v-{length}" + ("" if top else f"M{at} {_number(top_y)}v{length}"))
    for ticks, length in ((box.y.ticks, 6), (box.y.minor, 3)):
        for tick in ticks:
            at = _number(box.py(tick))
            marks.append(f"M{_number(left)} {at}h{length}M{_number(right)} {at}h-{length}")
    if top is not None:
        for ticks, length in ((top.ticks, 6), (top.minor, 3)):
            for tick in ticks:
                marks.append(f"M{_number(left + top.at(tick) * (right - left))} {_number(top_y)}v{length}")
    out.append(f'<g class="ticks"><path d="{"".join(marks)}"/></g>')
    if x_labels:
        for tick, label in zip(box.x.ticks, box.x.labels, strict=True):
            at = box.px(tick)
            if box.x.angled:
                out.append(
                    f'<text transform="translate({_number(at)} {_number(bottom + 14)}) rotate(-45)" '
                    f'text-anchor="end">{_label(label)}</text>'
                )
            else:
                out.append(
                    f'<text x="{_number(at)}" y="{_number(bottom + 20)}" text-anchor="middle">{_label(label)}</text>'
                )
        drop = 44 + (max((len(name) for name in box.x.labels), default=0) * 5.5 if box.x.angled else 0)
        out.append(
            f'<text x="{_number((left + right) / 2)}" y="{_number(bottom + drop)}" text-anchor="middle">'
            f"{escape(box.x.label)}</text>"
        )
    if y_labels:
        for tick, label in zip(box.y.ticks, box.y.labels, strict=True):
            out.append(
                f'<text x="{_number(left - 8)}" y="{_number(box.py(tick) + 5)}" text-anchor="end">{_label(label)}</text>'
            )
        width = max((len(label.replace("^{", "").replace("}", "")) for label in box.y.labels), default=1) * 7.6
        lines = axes.wrapped(box.y.label, upright=True)
        for index, line in enumerate(lines):
            across = left - 18 - width - 17 * (len(lines) - 1 - index)
            out.append(
                f'<text transform="translate({_number(across)} {_number((top_y + bottom) / 2)}) rotate(-90)" '
                f'text-anchor="middle">{escape(line)}</text>'
            )
    if top is not None:
        for tick, label in zip(top.ticks, top.labels, strict=True):
            at = left + top.at(tick) * (right - left)
            out.append(f'<text x="{_number(at)}" y="{_number(top_y - 8)}" text-anchor="middle">{_label(label)}</text>')
        out.append(
            f'<text x="{_number((left + right) / 2)}" y="{_number(top_y - 28)}" text-anchor="middle">'
            f"{escape(top.label)}</text>"
        )
    return "".join(out)


def _bar(scale: Scale, left: float, top: float, bottom: float, name: str) -> str:
    """A colour bar 14 wide from ``left``: the density colours bottom to top, framed, ticked and
    titled as resolved."""
    stops = "".join(
        f'<stop offset="{index / (len(palette.density()) - 1):.3f}" stop-color="{colour}"/>'
        for index, colour in enumerate(palette.density())
    )
    out = [
        f'<defs><linearGradient id="{name}" x1="0" y1="1" x2="0" y2="0">{stops}</linearGradient></defs>',
        f'<rect x="{_number(left)}" y="{_number(top)}" width="14" height="{_number(bottom - top)}" fill="url(#{name})"/>',
        f'<rect class="frame" x="{_number(left)}" y="{_number(top)}" width="14" height="{_number(bottom - top)}"/>',
    ]
    marks, widest, last = [], 1, math.inf
    for tick, label in zip(scale.ticks, scale.labels, strict=True):
        share = scale.at(tick / scale.factor)
        if not 0 <= share <= 1:
            continue
        at = bottom - share * (bottom - top)
        marks.append(f"M{_number(left + 14)} {_number(at)}h-4")
        if last - at < 14:  # a short bar (a flat map's): every tick marked, a label only where it has room
            continue
        last = at
        out.append(f'<text x="{_number(left + 19)}" y="{_number(at + 5)}">{_label(label)}</text>')
        widest = max(widest, len(label.replace("^{", "").replace("}", "")))
    out.append(f'<g class="ticks"><path d="{"".join(marks)}"/></g>')
    out.append(
        f'<text transform="translate({_number(left + 34 + widest * 7.6)} {_number((top + bottom) / 2)}) rotate(-90)" '
        f'text-anchor="middle">{escape(scale.label)}</text>'
    )
    return "".join(out)


def _even(places: Sequence[float]) -> bool:
    """Whether places along an axis are evenly spaced (a map's cells all one size on the page)."""
    steps = [b - a for a, b in itertools.pairwise(places)]
    return all(abs(step - steps[0]) <= 1e-6 * max(1.0, abs(steps[0])) for step in steps)


def _map(heatmap: Heatmap, box: _Box, scale: Scale, name: str) -> str:
    """A map as one image over its cells (a pixel to a cell where they are all one size on the
    page, else sampled onto a grid of the frame's pixels), an empty cell clear; each cell's value
    written in it where the map asks. Where the map has outlines, the image shows inside them
    alone (a clip path named after ``name``) and is drawn smooth, not cell by cell."""
    xs = [box.px(box.x.of(edge)) for edge in heatmap.x]
    ys = [box.py(box.y.of(edge)) for edge in heatmap.y]

    def pixel(value: float | None) -> tuple[int, int, int, int]:
        share = scale.at(value)
        return (0, 0, 0, 0) if math.isnan(share) else (*density_colour(share), 255)

    if _even(xs) and _even(ys):
        rows = [[pixel(value) for value in row] for row in reversed(heatmap.z)]
    else:
        width, height = max(2, min(512, round(abs(xs[-1] - xs[0])))), max(2, min(512, round(abs(ys[0] - ys[-1]))))
        columns = [
            min(len(heatmap.x) - 2, max(0, bisect.bisect_right(xs, xs[0] + (i + 0.5) * (xs[-1] - xs[0]) / width) - 1))
            for i in range(width)
        ]
        up = list(reversed(ys))  # ascending on the page
        lines = [
            len(heatmap.y)
            - 2
            - min(
                len(heatmap.y) - 2, max(0, bisect.bisect_right(up, ys[-1] + (j + 0.5) * (ys[0] - ys[-1]) / height) - 1)
            )
            for j in range(height)
        ]
        rows = [[pixel(heatmap.z[line][column]) for column in columns] for line in lines]
    out, clip, look = [], "", "pixelated"
    rings = [ring for ring in heatmap.outline if len(ring) >= 3]
    if rings:
        path = "".join(
            "M" + "L".join(f"{_number(box.px(box.x.of(px)))} {_number(box.py(box.y.of(py)))}" for px, py in ring) + "Z"
            for ring in rings
        )
        out.append(f'<clipPath id="{name}-clip"><path clip-rule="evenodd" d="{path}"/></clipPath>')
        clip, look = f' clip-path="url(#{name}-clip)"', "auto"
    out.append(
        f'<image x="{_number(xs[0])}" y="{_number(ys[-1])}" width="{_number(xs[-1] - xs[0])}" '
        f'height="{_number(ys[0] - ys[-1])}" preserveAspectRatio="none" style="image-rendering: {look}"{clip} '
        f'href="{_png(rows)}"/>'
    )
    if heatmap.annotate:
        for j, row in enumerate(heatmap.z):
            for i, value in enumerate(row):
                share = scale.at(value)
                if not math.isnan(share):
                    out.append(
                        f'<text class="cell{" light" if share < 0.5 else ""}" x="{_number((xs[i] + xs[i + 1]) / 2)}" '
                        f'y="{_number((ys[j] + ys[j + 1]) / 2 + 4)}">{_value(value * scale.factor)}</text>'
                    )
    return "".join(out)


def _tip(x: float, y: float, text: str, box: _Box) -> str:
    """A label box over a point, kept inside the frame's width, hidden until its point is hovered."""
    width, height = len(text) * 7.0 + 12, 20
    left = min(max(x - width / 2, box.left + 2), box.right - width - 2)
    top = y - 12 - height if y - 12 - height > box.top else y + 12
    return (
        f'<g class="tip"><rect x="{_number(left)}" y="{_number(top)}" width="{_number(width)}" height="{height}" rx="3"/>'
        f'<text x="{_number(left + width / 2)}" y="{_number(top + 14.5)}" text-anchor="middle">{escape(text)}</text></g>'
    )


def _thinned(points: list[tuple[float, float]], width: float) -> list[tuple[float, float]]:
    """A long curve's points, at most four to a pixel of the frame's width: each pixel's first,
    lowest, highest and last (what a line through all of them would draw)."""
    if len(points) <= 4 * width:
        return points
    kept: list[tuple[float, float]] = []
    start = 0
    while start < len(points):
        column, end = math.floor(points[start][0]), start
        while end < len(points) and math.floor(points[end][0]) == column:
            end += 1
        run = points[start:end]
        picks = {
            0,
            len(run) - 1,
            min(range(len(run)), key=lambda i: run[i][1]),
            max(range(len(run)), key=lambda i: run[i][1]),
        }
        kept += [run[i] for i in sorted(picks)]
        start = end
    return kept


def _curve(points: Sequence[tuple[float, float]]) -> str:
    """A path through the points that have a place, broken where one has none (a failed point)."""
    out, pen = [], "M"
    for px, py in points:
        if math.isnan(px) or math.isnan(py):
            pen = "M"
            continue
        out.append(f"{pen}{_number(px)} {_number(py)}")
        pen = "L"
    return "".join(out)


def _steps(points: Sequence[tuple[float, float]], *, mid: bool) -> list[tuple[float, float]]:
    """Points as a step line's corners: each value held to the next x (decision paths), or about its
    own x to halfway to its neighbours (a histogram's bins)."""
    out: list[tuple[float, float]] = []
    for index, (px, py) in enumerate(points):
        if mid:
            before = points[index - 1][0] if index else px - (points[1][0] - px if len(points) > 1 else 0)
            after = (
                points[index + 1][0] if index + 1 < len(points) else px + (px - points[index - 1][0] if index else 0)
            )
            out += [((before + px) / 2, py), ((px + after) / 2, py)]
        else:
            out.append((px, py))
            if index + 1 < len(points):
                out.append((points[index + 1][0], py))
    return out


def _legend_corner(plot: Plot, box: _Box, width: float, height: float) -> tuple[float, float]:
    """The legend's top left corner on the page, in the frame's corner the axes choose
    (``axes.legend_corner``: the same in print)."""
    corner = axes.legend_corner(plot, box.x, box.y)
    left = corner in (Corner.UPPER_LEFT, Corner.LOWER_LEFT)
    upper = corner in (Corner.UPPER_LEFT, Corner.UPPER_RIGHT)
    return (box.left + 8 if left else box.right - width - 8, box.top + 6 if upper else box.bottom - height - 6)


def _panel(plot: Plot, box: _Box, name: str, *, x_labels: bool = True, y_labels: bool = True) -> str:
    """One plot within its frame: its map under everything, bands behind the curves, the decision
    paths, the series (a few points marked, each with its values to show; a long one a plain line
    thinned to the page; a histogram's as steps), points, outlines and notes, the markers over them,
    then the frame and the legend."""
    if plot.figure is not None:
        raise ValueError(f"{plot.name} is a drawn figure ({plot.figure}), not a spec to render")
    out: list[str] = []
    x, y = box.x, box.y
    top = axes.second_axis(x, plot.x2) if plot.x2 is not None else None
    if plot.heatmap is not None:
        out.append(_map(plot.heatmap, box, axes.heatmap_scale(plot.heatmap), name))
    for band in plot.x_bands:
        low, high = box.px(x.of(band.low)), box.px(x.of(band.high))
        if math.isnan(low) or math.isnan(high):
            continue
        out.append(
            f'<rect class="band" x="{_number(low)}" y="{_number(box.top)}" width="{_number(high - low)}" '
            f'height="{_number(box.bottom - box.top)}"/>'
        )
        if band.label:
            share = (x.at(x.of(band.low)) + x.at(x.of(band.high))) / 2
            anchor, at = (
                ("end", high - 3)
                if share >= 0.8
                else ("start", low + 3)
                if share <= 0.2
                else ("middle", (low + high) / 2)
            )
            out.append(
                f'<text class="guided" x="{_number(at)}" y="{_number(box.top + 15)}" text-anchor="{anchor}">'
                f"{escape(band.label)}</text>"
            )
    xs = [box.px(x.of(value)) for value in plot.x]
    heaviest = max((path["count"] for path in plot.paths), default=1)
    for path in plot.paths:
        corners = _steps([(px, box.py(y.of(value))) for px, value in zip(xs, path["y"], strict=False)], mid=False)
        share = path["count"] / heaviest
        out.append(
            f'<path class="trail" d="{_curve(corners)}" stroke-opacity="{0.15 + 0.85 * share:.2f}" '
            f'stroke-width="{1 + 3 * share:.2f}"/>'
        )
    dense = len(plot.x) > 100
    x_unit, y_unit = _unit(x.label), _unit(y.label)
    keys: list[tuple[str, str, bool]] = []  # each legend entry: its classes, its label, whether a line
    series_out: list[tuple[str, str, str]] = []
    for index, (label, values) in enumerate(plot.series.items()):
        cls = f"series s{index % len(palette.series_hues()) + 1}" + (" dashed" if label in plot.dashed else "")
        marks = [(px, box.py(y.of(value))) for px, value in zip(xs, values, strict=False)]
        if plot.histogram:
            body = f'<path class="curve" d="{_curve(_steps(marks, mid=True))}"/>'
        elif dense:
            body = f'<path class="curve" d="{_curve(_thinned(marks, box.right - box.left))}"/>'
        else:
            body = f'<path class="curve" d="{_curve(marks)}"/>'
            for (px, py), xv, yv in zip(marks, plot.x, values, strict=False):
                if math.isnan(px) or math.isnan(py):
                    continue
                at = plot.x_labels[int(xv)] if plot.x_labels is not None else f"{_value(x.of(xv))} {x_unit}".strip()
                text = f"{label}: {_value(y.of(yv))} {y_unit}".strip() + f" at {at}"
                body += (
                    f'<g class="pt"><path class="drop" d="M{_number(px)} {_number(py)}V{_number(box.bottom)}"/>'
                    f'<circle class="hit" cx="{_number(px)}" cy="{_number(py)}" r="10"/>'
                    f'<circle class="dot" cx="{_number(px)}" cy="{_number(py)}"/>{_tip(px, py, text, box)}</g>'
                )
        series_out.append((cls, label, body))
        keys.append((cls, label, True))
    points_out: list[str] = []
    for index, points in enumerate(plot.points):
        points_out.append(_points(points, box, len(plot.series) + index))
        if points.label and points.values is None:
            keys.append((f"series s{(len(plot.series) + index) % len(palette.series_hues()) + 1}", points.label, False))
    legend = bool(axes.legend_entries(plot))
    width = 44 + max((len(label) for _, label, _ in keys), default=0) * 7.4
    height = 20 * len(keys) + (20 if plot.legend_title else 0)
    corner = _legend_corner(plot, box, width, height) if legend else (0.0, 0.0)
    for row, (cls, label, body) in enumerate(series_out):
        key = _key(
            corner, row + (1 if plot.legend_title else 0), label, line=True, marked=not dense and not plot.histogram
        )
        out.append(f'<g class="{cls}">{body}{key if legend else ""}</g>')
    out += points_out
    for shape in plot.shapes:
        corners = [(box.px(x.of(sx)), box.py(y.of(sy))) for sx, sy in zip(shape.x, shape.y, strict=True)]
        out.append(f'<path class="shape{" filled" if shape.filled else ""}" d="{_curve(corners)}Z"/>')
        if shape.label:
            px, py = min(corners, key=lambda corner: corner[1])
            out.append(
                f'<text class="small" x="{_number(px)}" y="{_number(py - 5)}" text-anchor="middle">{escape(shape.label)}</text>'
            )
    for note in plot.notes:
        out.append(
            f'<text class="small" x="{_number(box.px(x.of(note.x)) + 3)}" y="{_number(box.py(y.of(note.y)) - 3)}">'
            f"{escape(note.text)}</text>"
        )
    for marker in plot.x_markers:
        at = box.px(x.of(marker.at))
        if math.isnan(at):
            continue
        out.append(f'<path class="marker" d="M{_number(at)} {_number(box.top)}V{_number(box.bottom)}"/>')
        if marker.label:
            out.append(
                f'<text class="guided" transform="translate({_number(at - 4)} {_number(box.top + 5)}) rotate(-90)" '
                f'text-anchor="end">{escape(marker.label)}</text>'
            )
    for marker in plot.y_markers:
        at = box.py(y.of(marker.at))
        if math.isnan(at):
            continue
        out.append(f'<path class="marker" d="M{_number(box.left)} {_number(at)}H{_number(box.right)}"/>')
        if marker.label:
            out.append(
                f'<text class="guided" x="{_number(box.right - 5)}" y="{_number(at - 4)}" text-anchor="end">'
                f"{escape(marker.label)}</text>"
            )
    out.append(_frame(box, x_labels=x_labels, y_labels=y_labels, top=top))
    lines = axes.wrapped(plot.title)
    for index, line in enumerate(lines):
        over = box.top - (46 if top is not None else 8) - 18 * (len(lines) - 1 - index)
        out.append(
            f'<text class="title" x="{_number((box.left + box.right) / 2)}" y="{_number(over)}">{escape(line)}</text>'
        )
    if legend and plot.legend_title:
        out.append(
            f'<text class="small" x="{_number(corner[0] + 4)}" y="{_number(corner[1] + 15)}">{escape(plot.legend_title)}</text>'
        )
    if legend:
        for row, (cls, label, line) in enumerate(keys[len(series_out) :], start=len(series_out)):
            out.append(
                f'<g class="{cls}">{_key(corner, row + (1 if plot.legend_title else 0), label, line=line, marked=True)}</g>'
            )
    if plot.heatmap is not None:
        out.append(_bar(axes.heatmap_scale(plot.heatmap), box.right + 12, box.top, box.bottom, f"{name}-map"))
    for index, points in enumerate(plot.points):
        if points.values is not None:
            out.append(_bar(axes.points_scale(points), box.right + 12, box.top, box.bottom, f"{name}-points{index}"))
            break
    return "".join(out)


def _key(corner: tuple[float, float], row: int, label: str, *, line: bool, marked: bool) -> str:
    """One legend entry: a stroke of its curve (a dot where its points are marked) and its label."""
    left, top = corner[0], corner[1] + 20 * row + 10
    stroke = f'<path class="curve" d="M{_number(left + 4)} {_number(top)}h26"/>' if line else ""
    dot = f'<circle class="dot" cx="{_number(left + 17)}" cy="{_number(top)}"/>' if marked else ""
    return (
        f'<g class="key">{stroke}{dot}<text x="{_number(left + 38)}" y="{_number(top + 5)}">{escape(label)}</text></g>'
    )


def _points(points: Points, box: _Box, index: int) -> str:
    """Scattered points: in the next curve's colour, or each in its value's."""
    marks = [(box.px(box.x.of(px)), box.py(box.y.of(py))) for px, py in zip(points.x, points.y, strict=True)]
    if points.values is None:
        dots = "".join(
            f'<circle cx="{_number(px)}" cy="{_number(py)}" r="2.5"/>'
            for px, py in marks
            if not (math.isnan(px) or math.isnan(py))
        )
        return f'<g class="series s{index % len(palette.series_hues()) + 1}" stroke="none">{dots}</g>'
    scale = axes.points_scale(points)
    dots = []
    for (px, py), value in zip(marks, points.values, strict=True):
        share = scale.at(value)
        if math.isnan(px) or math.isnan(py) or math.isnan(share):
            continue
        red, green, blue = density_colour(share)
        dots.append(f'<circle cx="{_number(px)}" cy="{_number(py)}" r="2.5" fill="#{red:02x}{green:02x}{blue:02x}"/>')
    return f"<g>{''.join(dots)}</g>"


def _margins(
    plot: Plot, x: Axis, y: Axis, *, x_labels: bool = True, y_labels: bool = True
) -> tuple[float, float, float, float]:
    """The room a plot's frame leaves around it: left for the y ticks' labels and the y label, top
    for its title and second axis, right for its colour bar, bottom for the x ticks' labels and
    the x label."""
    widest = max((len(label.replace("^{", "").replace("}", "")) for label in y.labels), default=1)
    left = (34 + widest * 7.6 + 17 * (len(axes.wrapped(y.label, upright=True)) - 1)) if y_labels else 14
    lines = len(axes.wrapped(plot.title))
    top = 12 + (4 + 18 * lines if lines else 0) + (40 if plot.x2 is not None else 0)
    barred = plot.heatmap is not None or any(points.values is not None for points in plot.points)
    right = 16.0
    if barred:
        scale = (
            axes.heatmap_scale(plot.heatmap)
            if plot.heatmap is not None
            else axes.points_scale(next(points for points in plot.points if points.values is not None))
        )
        right = 12 + 14 + 22 + max((len(label) for label in scale.labels), default=1) * 7.6 + 22
    bottom = 14.0
    if x_labels:
        bottom = 54 + (max((len(name) for name in x.labels), default=0) * 5.5 if x.angled else 0)
    return left, top, right, bottom


def _fitted(box: _Box, plot: Plot) -> _Box:
    """A frame narrowed or lowered about its middle so that x and y share one scale (``Plot.equal``)."""
    if not plot.equal:
        return box
    width, height = box.right - box.left, box.bottom - box.top
    per_x, per_y = width / (box.x.high - box.x.low), height / (box.y.high - box.y.low)
    per = min(per_x, per_y)
    new_width, new_height = per * (box.x.high - box.x.low), per * (box.y.high - box.y.low)
    left, top = box.left + (width - new_width) / 2, box.top + (height - new_height) / 2
    return _Box(left, top, left + new_width, top + new_height, box.x, box.y)


def svg(spec: Plot | Figure, *, standalone: bool = True, ident: str | None = None) -> str:
    """``spec`` as SVG text: a plot 640 wide and 440 high, a figure's panels in its grid (each row
    of panels 300 high where it holds several, those that share an axis over one range and labelled
    once). ``standalone``: with the palette and the plots' rules inside it, for a file opened alone
    or a Markdown viewer; without, for a page that carries them once. ``ident`` names its parts
    within a page where two plots there share a name (a step's before and after layout)."""
    width = page_figure()[0]
    ident = ident or spec.name
    if isinstance(spec, Plot):
        x, y = axes.x_axis(spec), axes.y_axis(spec)
        left, top, right, bottom = _margins(spec, x, y)
        height = 440.0
        box = _fitted(_Box(left, top, width - right, height - bottom, x, y), spec)
        if box.top > top:  # lowered for an equal scale (a flat board): the figure no higher than its frame needs
            spare = box.top - top
            box = _Box(box.left, top, box.right, box.bottom - spare, x, y)
            height -= 2 * spare
        body, title = _panel(spec, box, ident), spec.title or spec.name
    else:
        columns = max(1, spec.columns)
        rows = math.ceil(len(spec.panels) / columns)
        shared_x = axes.shared_x_axis(spec.panels) if spec.share_x else None
        shared_y = axes.shared_y_axis(spec.panels) if spec.share_y else None
        head = 8.0 + 18.0 * len(axes.wrapped(spec.title)) if spec.title else 0.0
        parts, tops = [], [head]
        resolved = [(shared_x or axes.x_axis(panel), shared_y or axes.y_axis(panel)) for panel in spec.panels]
        # every panel of a row as high as the row's tallest, every panel of a column as wide
        last_row = [index + columns >= len(spec.panels) for index in range(len(spec.panels))]
        first_column = [index % columns == 0 for index in range(len(spec.panels))]
        margins = [
            _margins(
                panel, x, y, x_labels=last_row[i] or not spec.share_x, y_labels=first_column[i] or not spec.share_y
            )
            for i, (panel, (x, y)) in enumerate(zip(spec.panels, resolved, strict=True))
        ]
        left = max(margin[0] for margin in margins)
        right = max(margin[2] for margin in margins)
        cell = width / columns
        for row in range(rows):
            members = range(row * columns, min((row + 1) * columns, len(spec.panels)))
            top, bottom = max(margins[i][1] for i in members), max(margins[i][3] for i in members)
            frame = 300.0 if rows > 1 or columns > 1 else 374.0

            def framed(i: int, frame: float, top: float = top) -> _Box:
                column = i % columns
                x, y = resolved[i]
                own_left = left if first_column[i] or not spec.share_y else 14.0
                box = _Box(
                    column * cell + own_left, tops[-1] + top, (column + 1) * cell - right, tops[-1] + top + frame, x, y
                )
                return _fitted(box, spec.panels[i])

            if all(spec.panels[i].equal for i in members):
                # a row of plots at one scale for x and y (a flat board's layers): as high as its
                # tallest frame needs, not a row's full height with empty bands over and under it
                frame = max(40.0, max(box.bottom - box.top for box in (framed(i, frame) for i in members)))
            for i in members:
                parts.append(
                    _panel(
                        spec.panels[i],
                        framed(i, frame),
                        f"{ident}-{i}",
                        x_labels=last_row[i] or not spec.share_x,
                        y_labels=first_column[i] or not spec.share_y,
                    )
                )
            tops.append(tops[-1] + top + frame + bottom)
        height = tops[-1]
        heading = "".join(
            f'<text class="title" x="{_number(width / 2)}" y="{18 + 18 * index}">{escape(line)}</text>'
            for index, line in enumerate(axes.wrapped(spec.title))
        )
        body, title = heading + "".join(parts), spec.title or spec.name
    style = f"<style>{palette.css()}\n{css()}.plot text {{ font-family: serif; }}</style>" if standalone else ""
    rows = 1 if isinstance(spec, Plot) else math.ceil(len(spec.panels) / max(1, spec.columns))
    return (
        f'<svg class="plot" xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_number(width)} {_number(height)}" '
        f'style="--rows:{rows}" role="img" aria-label="{escape(title, quote=True)}">{style}{body}</svg>'
    )
