"""The notation drawn for print, with matplotlib: a ``Plot`` or a ``Figure`` of panels as a PDF (a
PNG too where asked) in the one look (``frida_core.style``), on the axes ``frida_core.axes`` resolves,
the same a page's SVG shows (``frida_core.svg``).

    paths = render(plot, Path("build/figures/noise_cm"))      # a suffixless stem: writes .pdf
"""

from __future__ import annotations

import math
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Literal

os.environ.setdefault("MPLBACKEND", "Agg")

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.axes import Axes
from matplotlib.colors import LinearSegmentedColormap, LogNorm, Normalize
from matplotlib.figure import Figure as Drawn
from matplotlib.path import Path as MplPath
from matplotlib.ticker import FixedFormatter, FixedLocator, NullFormatter

from frida_core import axes, palette, style
from frida_core.axes import Axis, Corner, Scale
from frida_core.palette import Scheme
from frida_core.plot import Figure, Heatmap, Plot


def density_map() -> LinearSegmentedColormap:
    """A map's colours, least to greatest (``palette.density``)."""
    return LinearSegmentedColormap.from_list("adwaita_density", palette.density())


def _math(label: str) -> str:
    """A tick's label for matplotlib: a power of ten (``2×10^{5}``) as mathtext."""
    return "$" + label.replace("×", r"{\times}") + "$" if "^{" in label else label


def _ticked(axis, resolved: Axis) -> None:
    """An axis's ticks set as resolved: the labelled ones, and the unlabelled ones between."""
    axis.set_major_locator(FixedLocator(list(resolved.ticks)))
    axis.set_major_formatter(FixedFormatter([_math(label) for label in resolved.labels]))
    axis.set_minor_locator(FixedLocator(list(resolved.minor)))
    axis.set_minor_formatter(NullFormatter())


def _norm(scale: Scale) -> Normalize:
    return LogNorm(scale.low, scale.high) if scale.log else Normalize(scale.low, scale.high)


def _bar(fig: Drawn, ax: Axes, mapped, scale: Scale) -> None:
    """A colour bar beside the plot, titled and ticked as resolved."""
    bar = fig.colorbar(mapped, ax=ax, label=scale.label)
    bar.set_ticks(list(scale.ticks), labels=[_math(label) for label in scale.labels])
    bar.outline.set_linewidth(0.5)


def _wound(rings: Sequence[Sequence[tuple[float, float]]]) -> list[list[tuple[float, float]]]:
    """Outlines wound so that a path of them all fills as a page's even-odd rule does (a ring inside
    an odd number of the others is a hole): each ring counter-clockwise, a hole clockwise."""

    def area(ring: Sequence[tuple[float, float]]) -> float:
        return sum(x0 * y1 - x1 * y0 for (x0, y0), (x1, y1) in zip(ring, [*ring[1:], ring[0]], strict=True)) / 2

    out = []
    for index, ring in enumerate(rings):
        inside = sum(
            MplPath([*other, other[0]]).contains_point(ring[0]) for at, other in enumerate(rings) if at != index
        )
        forward = area(ring) > 0
        out.append(list(ring) if forward != bool(inside % 2) else list(reversed(ring)))
    return out


def _heatmap(fig: Drawn, ax: Axes, heatmap: Heatmap, x: Axis, y: Axis, scheme: Scheme) -> None:
    """``heatmap`` on its cells' edges in the density colours, its colour bar beside the plot (by
    decade on a log scale), an empty cell (NaN or None, on a log scale one at or under 0 as well)
    the paper; each cell's value written in it where the map asks."""
    scale = axes.heatmap_scale(heatmap)
    z = np.asarray([[math.nan if value is None else value for value in row] for row in heatmap.z], dtype=np.float64)
    z = z * scale.factor
    if heatmap.log:
        with np.errstate(invalid="ignore"):
            z[~(z > 0)] = math.nan
    xs, ys = np.asarray(heatmap.x, dtype=np.float64) * x.factor, np.asarray(heatmap.y, dtype=np.float64) * y.factor
    rings = [ring for ring in heatmap.outline if len(ring) >= 3]
    even = np.allclose(np.diff(xs), np.diff(xs)[0]) and np.allclose(np.diff(ys), np.diff(ys)[0])
    if rings and even:  # inside its outlines alone, its cells' values run into each other
        mesh = ax.imshow(
            np.ma.masked_invalid(z),
            extent=(xs[0], xs[-1], ys[0], ys[-1]),
            origin="lower",
            aspect="auto",
            interpolation="bilinear",
            cmap=density_map(),
            norm=_norm(scale),
        )
    else:
        mesh = ax.pcolormesh(
            xs, ys, np.ma.masked_invalid(z), cmap=density_map(), norm=_norm(scale), shading="flat", rasterized=True
        )
    if rings:
        rings = _wound(rings)
        corners = [(px * x.factor, py * y.factor) for ring in rings for px, py in [*ring, ring[0]]]
        codes = [
            code for ring in rings for code in (MplPath.MOVETO, *[MplPath.LINETO] * (len(ring) - 1), MplPath.CLOSEPOLY)
        ]
        mesh.set_clip_path(MplPath(corners, codes), transform=ax.transData)
    _bar(fig, ax, mesh, scale)
    if heatmap.annotate:
        for j, row in enumerate(z):
            for i, value in enumerate(row):
                if math.isfinite(value):
                    light = scale.at(float(value) / scale.factor) < 0.5
                    ax.text(
                        (xs[i] + xs[i + 1]) / 2,
                        (ys[j] + ys[j + 1]) / 2,
                        f"{value:.3g}",
                        ha="center",
                        va="center",
                        size="x-small",
                        color="white" if light else palette.ink(Scheme.LIGHT),
                    )


def band_side(low: float, high: float, x: Axis) -> str:
    """Where a band's label sits along it: at its outer edge and inside it ("left", "right") where
    the band's middle lies in the first or last fifth of the axis (a centred label there would run
    off the plot), "center" otherwise."""
    share = (x.at(low) + x.at(high)) / 2
    return "right" if share >= 0.8 else "left" if share <= 0.2 else "center"


def _guides(ax: Axes, plot: Plot, x: Axis, y: Axis, scheme: Scheme) -> None:
    """``plot``'s bands shaded behind its curves and its markers dashed over them, in the guides'
    grey, each labelled at the plot's edge: a band's at its top (at its outer edge where it lies at
    an end of the axis), an x marker's along it at the top, a y marker's over it at the right. One
    with no place on its axis (not a number, or not positive on a log axis) is left out."""
    grey = palette.guide(scheme)
    along_x, along_y = ax.get_xaxis_transform(), ax.get_yaxis_transform()
    for band in plot.x_bands:
        low, high = x.of(band.low), x.of(band.high)
        if math.isnan(x.at(low)) or math.isnan(x.at(high)):
            continue
        ax.axvspan(low, high, color=grey, alpha=0.15, linewidth=0, zorder=0.8)
        if band.label:
            side = band_side(low, high, x)
            at = {"left": low, "right": high}.get(side, math.sqrt(low * high) if x.log else (low + high) / 2)
            ax.text(at, 0.98, band.label, transform=along_x, ha=side, va="top", color=grey, size="small")
    for marker in plot.x_markers:
        at = x.of(marker.at)
        if math.isnan(x.at(at)):
            continue
        ax.axvline(at, color=grey, linestyle="--", linewidth=0.8, zorder=2.5)
        if marker.label:
            ax.text(
                at, 0.98, marker.label, transform=along_x, rotation=90, ha="right", va="top", color=grey, size="small"
            )
    for marker in plot.y_markers:
        at = y.of(marker.at)
        if math.isnan(y.at(at)):
            continue
        ax.axhline(at, color=grey, linestyle="--", linewidth=0.8, zorder=2.5)
        if marker.label:
            ax.text(0.99, at, marker.label, transform=along_y, ha="right", va="bottom", color=grey, size="small")


def _corner(corner: Corner) -> Literal["upper left", "upper right", "lower left", "lower right"]:
    """A frame's corner as matplotlib names it."""
    match corner:
        case Corner.UPPER_LEFT:
            return "upper left"
        case Corner.UPPER_RIGHT:
            return "upper right"
        case Corner.LOWER_LEFT:
            return "lower left"
        case Corner.LOWER_RIGHT:
            return "lower right"


def _scaled(values: Sequence[float | None], factor: float) -> np.ndarray:
    return np.asarray([math.nan if value is None else value for value in values], dtype=np.float64) * factor


def _panel(
    fig: Drawn, ax: Axes, plot: Plot, scheme: Scheme, *, x: Axis | None = None, y: Axis | None = None, edge: bool = True
) -> None:
    """One plot on one pair of axes: its map under everything; each series over x (NaN or None
    where a point failed: a gap), a few points marked and a long series (over 100 points: a
    spectrum, a code axis, a waveform) a plain line, a histogram's as step outlines, the decision
    paths as step lines weighted by how many records took each; its points, outlines and notes; its
    bands behind the curves and its markers over them. ``x`` and ``y`` the axes it shares with its
    figure's other panels (else its own); ``edge`` False for a panel whose x axis another carries."""
    x, y = x or axes.x_axis(plot), y or axes.y_axis(plot)
    if plot.figure is not None:
        raise ValueError(f"{plot.name} is a drawn figure ({plot.figure}), not a spec to render")
    xs = _scaled(plot.x, x.factor)
    if plot.heatmap is not None:
        _heatmap(fig, ax, plot.heatmap, x, y, scheme)
    heaviest = max((path["count"] for path in plot.paths), default=1)
    for path in plot.paths:
        ys = _scaled(path["y"], y.factor)
        ax.step(
            xs[: len(ys)],
            ys,
            where="post",
            color=palette.guide(scheme),
            alpha=0.15 + 0.85 * path["count"] / heaviest,
            linewidth=0.5 + 1.5 * path["count"] / heaviest,
        )
    dense = len(xs) > 100
    for index, (label, values) in enumerate(plot.series.items()):
        color, dash = palette.series(index, scheme), "--" if label in plot.dashed else "-"
        if plot.histogram:
            ax.step(xs, _scaled(values, y.factor), where="mid", color=color, label=label, linestyle=dash)
        else:
            marker = None if dense else "o"
            ax.plot(xs, _scaled(values, y.factor), marker=marker, color=color, label=label, linestyle=dash)
    for index, points in enumerate(plot.points):
        px, py = _scaled(points.x, x.factor), _scaled(points.y, y.factor)
        if points.values is None:
            color = palette.series(len(plot.series) + index, scheme)
            ax.scatter(px, py, s=5, color=color, label=points.label or None, linewidths=0, zorder=3)
        else:
            scale = axes.points_scale(points)
            values = _scaled(points.values, scale.factor)
            mapped = ax.scatter(px, py, s=5, c=values, cmap=density_map(), norm=_norm(scale), linewidths=0, zorder=3)
            _bar(fig, ax, mapped, scale)
    for shape in plot.shapes:
        ax.fill(
            _scaled(shape.x, x.factor),
            _scaled(shape.y, y.factor),
            facecolor=palette.paper(scheme) if shape.filled else "none",
            edgecolor=palette.ink(scheme),
            linestyle="-" if shape.filled else "--",
            linewidth=0.6,
            zorder=2.6,
        )
        if shape.label:
            top = int(np.nanargmax(_scaled(shape.y, y.factor)))
            ax.annotate(
                shape.label,
                (x.of(shape.x[top]), y.of(shape.y[top])),
                textcoords="offset points",
                xytext=(0, 2),
                ha="center",
                va="bottom",
                size="small",
            )
    for note in plot.notes:
        ax.text(x.of(note.x), y.of(note.y), note.text, size="small", ha="left", va="bottom")
    _guides(ax, plot, x, y, scheme)
    ax.set_xscale("log" if x.log else "linear")
    ax.set_yscale("log" if y.log else "linear")
    ax.set_xlim(x.low, x.high)
    ax.set_ylim(y.low, y.high)
    _ticked(ax.xaxis, x)
    _ticked(ax.yaxis, y)
    if x.angled:  # names that would collide: each ending at its tick
        plt.setp(ax.get_xticklabels(), rotation=45, ha="right", rotation_mode="anchor")
    if plot.x2 is not None:
        top = axes.second_axis(x, plot.x2)
        slope = plot.x2.scale * top.factor / x.factor
        offset = plot.x2.offset * top.factor
        second = ax.secondary_xaxis(
            "top",
            functions=(
                lambda v: np.asarray(v, dtype=np.float64) * slope + offset,
                lambda v: (np.asarray(v, dtype=np.float64) - offset) / slope,
            ),
        )
        second.set_xlabel(top.label)
        _ticked(second.xaxis, top)
        ax.tick_params(axis="x", which="both", top=False)
    if plot.equal:
        ax.set_aspect("equal", adjustable="box")
    if edge:
        ax.set_xlabel(x.label)
    ax.set_ylabel("\n".join(axes.wrapped(y.label, upright=True)))
    ax.set_title("\n".join(axes.wrapped(plot.title)))
    if axes.legend_entries(plot):
        ax.legend(title=plot.legend_title, loc=_corner(axes.legend_corner(plot, x, y)))


def draw(spec: Plot | Figure, scheme: Scheme = Scheme.LIGHT) -> Drawn:
    """``spec`` drawn, the figure open (``save`` writes and closes it): a plot on axes of its own, a
    figure's panels in its grid, those that share an axis over one range and labelled once."""
    with mpl.rc_context(style.rc(scheme)):
        if isinstance(spec, Plot):
            fig, ax = plt.subplots()
            _panel(fig, ax, spec, scheme)
            return fig
        columns = max(1, spec.columns)
        rows = math.ceil(len(spec.panels) / columns)
        width, height = style.figure_inches()
        x = axes.shared_x_axis(spec.panels) if spec.share_x else None
        y = axes.shared_y_axis(spec.panels) if spec.share_y else None
        size = (width * (1 if columns == 1 else 0.75 * columns), height * (1 if rows == 1 else 0.6 * rows))
        ratios = None
        if all(panel.equal for panel in spec.panels):
            # rows of plots at one scale for x and y (a flat board's layers): each as high as its
            # frame needs across about 0.7 of a panel's width, not a row's share of the figure
            across = 0.7 * size[0] / columns
            needs = []
            for row in range(rows):
                members = spec.panels[row * columns : (row + 1) * columns]
                spans = [
                    ((y or axes.y_axis(p)).high - (y or axes.y_axis(p)).low)
                    / ((x or axes.x_axis(p)).high - (x or axes.x_axis(p)).low)
                    for p in members
                ]
                needs.append(min(0.6 * height, max(spans) * across) + 0.45)
            size, ratios = (size[0], sum(needs) + (0.3 if spec.title else 0.0)), needs
        fig, grid = plt.subplots(
            rows,
            columns,
            squeeze=False,
            sharex=spec.share_x,
            sharey=spec.share_y,
            figsize=size,
            gridspec_kw={"height_ratios": ratios} if ratios else None,
        )
        for index, ax in enumerate(grid.flat):
            if index >= len(spec.panels):
                ax.set_visible(False)
                continue
            last = index + columns >= len(spec.panels)
            _panel(fig, ax, spec.panels[index], scheme, x=x, y=y, edge=last or not spec.share_x)
            if spec.share_y and index % columns:
                ax.set_ylabel("")
        if spec.title:
            fig.suptitle("\n".join(axes.wrapped(spec.title)))
        return fig


def save(fig: Drawn, stem: Path, formats: Sequence[str] = ("pdf",)) -> tuple[Path, ...]:
    """A drawn figure written beside ``stem`` (suffixless) in each of ``formats`` and closed, in the
    style's own settings whatever the caller's are (its fonts embedded whole, its page the
    figure's: a bare save wrote Type 3 fonts and cropped the page)."""
    stem = Path(stem)
    if stem.suffix:
        raise ValueError("a figure is written to a suffixless stem")
    stem.parent.mkdir(parents=True, exist_ok=True)
    paths = []
    with mpl.rc_context(style.rc()):
        for suffix in formats:
            path = stem.with_suffix(f".{suffix}")
            fig.savefig(path)
            paths.append(path)
    plt.close(fig)
    return tuple(paths)


def render(spec: Plot | Figure, stem: Path, formats: Sequence[str] = ("pdf",)) -> tuple[Path, ...]:
    """``spec`` drawn into ``stem`` (suffixless) in each of ``formats``."""
    return save(draw(spec), stem, formats)
