"""A figure spec drawn with matplotlib (``flow.plot.render``) on the axes the viewer draws it on: its
curves, its map (``Heatmap``), markers and bands (``Marker``, ``Band``), in the colours the viewer
draws them in, and the spec read back from its JSON."""

from __future__ import annotations

import json
import math
import re
from dataclasses import fields
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib.colors import LogNorm, to_rgb
from matplotlib.figure import Figure

import flow.analysis.plots as analysis_plots
import flow.plot
from flow.plot import figures, render
from flow.sweep.runner import write_results
from frida_core import palette
from frida_core.axes import scaled
from frida_core.mpl import density_map
from frida_core.palette import Scheme
from frida_core.plot import Band, Heatmap, Marker, Plot


def drawn(plot: Plot, monkeypatch: pytest.MonkeyPatch) -> Figure:
    """``plot`` as ``render`` draws it, the figure kept (closed to pyplot) instead of saved."""
    kept: list[Figure] = []
    monkeypatch.setattr(flow.plot, "save_figure", lambda fig, _path: kept.append(fig) or ())
    render(plot, Path("unsaved"))
    plt.close(kept[0])
    return kept[0]


def core_sized(png: Path) -> bool:
    """Whether a rendered spec's PNG is the core's figure (``frida_core.style``: a column's 3.3 in
    by 2.5 in at 600 dpi, cropped to what it draws, a colour bar or a second axis a little more)."""
    height, width = plt.imread(png).shape[:2]
    return 1200 < width <= 3.5 * 600 and 900 < height <= 2.8 * 600


def a_map(**overlays) -> Plot:
    """Counts over time (s) and an output code, by decade: a cell empty and a cell 0."""
    return Plot(
        name="map",
        title="Conversions through each code",
        x_label="Time (s)",
        y_label="Output code",
        x=[],
        series={},
        heatmap=Heatmap(
            x=[0.0, 1e-9, 2e-9, 3e-9],
            y=[9.5, 10.5, 11.5],
            z=[[1.0, 10.0, math.nan], [100.0, 0.0, 1000.0]],
            label="Conversions",
            log=True,
        ),
        y_ticks="code",
        **overlays,
    )


def test_an_axis_takes_the_viewers_si_prefix() -> None:
    assert scaled("Input common mode (V)", [0.45, 0.75]) == ("Input common mode (mV)", 1e3)
    assert scaled("Clock-to-decision delay (s)", [5e-10, math.nan, None]) == ("Clock-to-decision delay (ps)", 1e12)
    assert scaled("Supply over nominal", [0.9, 1.2]) == ("Supply over nominal", 1.0)
    assert scaled("Energy (J)", [math.nan]) == ("Energy (J)", 1.0)
    # a log axis over more than three decades stays in its base unit; over fewer it is scaled
    assert scaled("Frequency (Hz)", [1e3, 1e7, 1e11], log=True) == ("Frequency (Hz)", 1.0)
    assert scaled("-3 dB bandwidth (Hz)", [6e8, 4e9], log=True) == ("-3 dB bandwidth (GHz)", 1e-9)
    # the notation's quotients and ASCII units take a prefix on their first unit
    assert scaled("VCO gain (Hz/V)", [2e9, 5e9]) == ("VCO gain (GHz/V)", 1e-9)
    assert scaled("Delay-line gain (s/V)", [-2.7e-10]) == ("Delay-line gain (ps/V)", 1e12)
    assert scaled("Output resistance (ohm)", [4.7e3]) == ("Output resistance (kohm)", 1e-3)
    assert scaled("Input-referred noise (V/sqrt(Hz))", [3e-9]) == ("Input-referred noise (nV/sqrt(Hz))", 1e9)


def test_a_spec_renders_with_gaps_where_a_point_failed(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analysis_plots, "PLOT_PNGS", True)
    monkeypatch.setattr(analysis_plots, "PLOT_PDFS", False)
    plot = Plot(
        name="noise_cm",
        title="Input-referred noise over the common mode",
        x_label="Input common mode (V)",
        y_label="Input-referred noise (V)",
        x=[0.45, 0.55, 0.65],
        series={"noise": [1.4e-4, None, 1.6e-4], "other": [1e-4, 1.1e-4, math.nan]},
        legend_title="Instance",
    )
    (path,) = render(plot, tmp_path / "noise_cm")
    assert path.suffix == ".png" and path.stat().st_size > 0
    with pytest.raises(ValueError, match="drawn figure"):
        render(Plot(name="f", title="", x_label="", y_label="", x=[], series={}, figure="build/x.svg"), tmp_path / "f")


def test_a_map_under_its_markers_and_bands(monkeypatch: pytest.MonkeyPatch) -> None:
    plot = a_map(
        x_markers=[Marker(1.5e-9, "Sampling"), Marker(math.nan, "Nowhere")],
        y_markers=[Marker(10.0, "Input")],
        x_bands=[Band(2e-9, 2.5e-9, "Settling")],
    )
    ax, bar = drawn(plot, monkeypatch).axes
    # the map on its cells' edges, the x axis prefixed from them (ns), by decade: the empty cell and
    # the one at 0 left out
    (mesh,) = ax.collections
    assert isinstance(mesh.norm, LogNorm) and mesh.cmap.name == density_map().name
    assert np.ma.getmaskarray(mesh.get_array()).tolist() == [[False, False, True], [False, True, False]]
    assert ax.get_xlabel() == "Time (ns)" and bar.get_ylabel() == "Conversions"
    assert ax.get_xlim() == pytest.approx((0.0, 3.0)) and ax.get_ylim() == pytest.approx((9.5, 11.5))
    # the markers dashed in the spine's grey at their places in the axes' units, one not a number left
    # out; the band shaded behind the curves; each labelled
    lines = [([float(x) for x in line.get_xdata()], [float(y) for y in line.get_ydata()]) for line in ax.lines]
    assert lines == [(pytest.approx([1.5, 1.5]), [0, 1]), ([0, 1], pytest.approx([10.0, 10.0]))]
    assert all(line.get_color() == palette.guide(Scheme.LIGHT) and line.get_linestyle() == "--" for line in ax.lines)
    (band,) = ax.patches
    assert (band.get_x(), band.get_width()) == pytest.approx((2.0, 0.5)) and band.get_zorder() < mesh.get_zorder()
    assert sorted(text.get_text() for text in ax.texts) == ["Input", "Sampling", "Settling"]


def test_markers_and_bands_on_a_log_axis(monkeypatch: pytest.MonkeyPatch) -> None:
    plot = Plot(
        name="spectrum",
        title="Noise density",
        x_label="Frequency (Hz)",
        y_label="Noise density (V/√Hz)",
        x=[1e3, 1e4, 1e5],
        series={"Total": [3e-7, 1e-7, 5e-8]},
        x_log=True,
        y_log=True,
        x_markers=[Marker(0.0, "DC"), Marker(2e4, "Corner")],
        y_markers=[Marker(4e-8, "Floor")],
        x_bands=[Band(1e3, 1e5, "Two decades")],
    )
    ax = drawn(plot, monkeypatch).axes[0]
    # in kHz and nV/√Hz; 0 has no place on a log axis; the band's label at its middle on the axis
    assert (ax.get_xlabel(), ax.get_ylabel()) == ("Frequency (kHz)", "Noise density (nV/√Hz)")
    assert [line.get_xdata()[0] for line in ax.lines[1:]] == pytest.approx([20.0, 0.0])
    assert ax.lines[-1].get_ydata()[0] == pytest.approx(40.0)
    labels = {text.get_text(): text.get_position()[0] for text in ax.texts}
    assert labels == {"Two decades": pytest.approx(10.0), "Corner": pytest.approx(20.0), "Floor": pytest.approx(0.99)}


def test_a_log_axis_ticks_as_the_viewer_and_a_band_at_the_end_labels_inside(monkeypatch: pytest.MonkeyPatch) -> None:
    """Log ticks by paper.js fitAxis's rules: within a decade linear steps labelled in full, to 2.5
    decades 1, 2 and 5 of each, beyond them the decades, plainly from 0.001 to 10000 and as powers of
    ten past it (every second past 7); a log axis over more than three decades in its base unit
    (``scaled``); a band in the last fifth of the data's x labelled at its outer edge, inside the
    plot (detail.js bandSide)."""

    def ticks(axis) -> list[str]:
        return [label.get_text() for label in axis.get_ticklabels()]

    def spec(x: list[float], y: list[float], **overlays) -> Plot:
        return Plot(
            name="s", title="", x_label="Frequency (Hz)", y_label="Noise (V/√Hz)", x=x, series={"n": y}, **overlays
        )

    narrow = spec(
        [1e3, 1e4, 1e5, 1e6, 5e6],
        [1.0e-7, 1.2e-7, 1.6e-7, 1.3e-7, 1.25e-7],
        x_log=True,
        y_log=True,
        x_bands=[Band(4e6, 5e6, "Last")],
    )
    ax = drawn(narrow, monkeypatch).axes[0]
    # 1 kHz to 5 MHz, 3.7 decades: in Hz, ticked as powers of ten (past 10000)
    decades = [f"$10^{{{e}}}$" for e in (3, 4, 5, 6)]
    assert (ticks(ax.xaxis), ticks(ax.yaxis)) == (decades, ["100", "120", "140", "160"])
    (label,) = ax.texts
    assert (label.get_position()[0], label.get_horizontalalignment()) == (pytest.approx(5e6), "right")
    two = drawn(spec([1, 2, 3], [1e-9, 1e-8, 1e-7], y_log=True), monkeypatch).axes[0]
    assert ticks(two.yaxis) == ["1", "2", "5", "10", "20", "50", "100"]
    wide = drawn(spec([1, 2, 3], [1e-21, 1e-15, 1e-10], y_log=True), monkeypatch).axes[0]
    # 1e-21 to 1e-10 V/√Hz, eleven decades: in its base unit, every second power of ten
    assert ticks(wide.yaxis) == [f"$10^{{{e}}}$" for e in (-20, -18, -16, -14, -12, -10)]


def test_a_heatmap_holds_a_row_of_values_for_each_row_of_cells() -> None:
    with pytest.raises(ValueError, match="holds 2 rows of 3 values"):
        Heatmap(x=[0.0, 1.0, 2.0, 3.0], y=[0.0, 1.0, 2.0], z=[[1.0, 2.0, 3.0]], label="Conversions")


def test_a_spec_reads_back_from_its_json() -> None:
    # without y categories, markers, bands or a map: its JSON is its fields as they were, none of theirs
    bare = Plot("noise", "Noise", "Input (V)", "Noise (V)", [0.1, 0.2], {"Noise": [1e-4, 2e-4]})
    overlays = {"y_range", "y_labels", "x_markers", "y_markers", "x_bands", "heatmap"}
    overlays |= {"dashed", "points", "shapes", "notes", "x2", "equal"}
    assert set(bare.to_json()) == {field.name for field in fields(Plot)} - overlays
    assert Plot.from_json(json.loads(json.dumps(bare.to_json()))) == bare
    full = Plot(
        "map",
        "Map",
        "Time (s)",
        "Output code",
        [],
        {},
        heatmap=Heatmap(x=[0.0, 1.0], y=[0.0, 1.0, 2.0], z=[[3.0], [4.0]], label="Conversions", log=True),
        x_markers=[Marker(0.5, "Centre")],
        y_markers=[Marker(1.0)],
        x_bands=[Band(0.2, 0.4, "Window")],
    )
    spec = json.loads(json.dumps(full.to_json()))
    assert spec["heatmap"]["z"] == [[3.0], [4.0]] and spec["y_markers"] == [{"at": 1.0, "label": ""}]
    assert Plot.from_json(spec) == full
    # a y range reads back a pair of numbers, as the spec held it
    share = Plot("share", "Share", "Offset (s)", "Fraction captured", [0.0, 1e-11], {"c": [0.5, 1.0]}, y_range=(0, 1))
    spec = json.loads(json.dumps(share.to_json()))
    assert spec["y_range"] == [0, 1] and Plot.from_json(spec) == share


def test_a_y_range_widens_the_axis_to_it_padded_as_the_data(monkeypatch: pytest.MonkeyPatch) -> None:
    """Shares between 0.5 and 1 over (0, 1): the axis spans 0 to 1 with the data's margin either side
    (matplotlib's 5 %: -0.05 to 1.05); without the range it spans 0.475 to 1.025, the data's
    alone; data past the range widen it further (1.5: -0.075 to 1.575)."""

    def share(y: list[float], **overlays) -> Plot:
        return Plot("s", "", "Data offset (s)", "Fraction captured", [0.0, 1e-11, 2e-11], {"c": y}, **overlays)

    assert drawn(share([0.5, 0.75, 1.0], y_range=(0, 1)), monkeypatch).axes[0].get_ylim() == pytest.approx(
        (-0.05, 1.05)
    )
    assert drawn(share([0.5, 0.75, 1.0]), monkeypatch).axes[0].get_ylim() == pytest.approx((0.475, 1.025))
    wide = drawn(share([0.5, 1.0, 1.5], y_range=(0, 1)), monkeypatch).axes[0].get_ylim()
    assert wide == pytest.approx((-0.075, 1.575))


def test_categories_on_both_axes_tick_a_maps_cells_by_name(monkeypatch: pytest.MonkeyPatch) -> None:
    """A map over categories on x and y (sequences, rates; signals over time): each column and row a
    category, ticked by its name at its index with nothing between, the axis not scaled; the y
    categories in the spec's JSON where it has them."""
    plot = Plot(
        name="rows",
        title="ENOB by sequence and rate",
        x_label="Sequence",
        y_label="Symbol rate",
        x=[],
        series={},
        x_labels=["11110000/00001111", "11111000/10000111"],
        y_labels=["320 MBd", "960 MBd", "1600 MBd"],
        heatmap=Heatmap(
            x=[-0.5, 0.5, 1.5],
            y=[-0.5, 0.5, 1.5, 2.5],
            z=[[9.1, 9.0], [8.8, 8.1], [7.5, 2.0]],
            label="ENOB (bits)",
        ),
    )
    ax = drawn(plot, monkeypatch).axes[0]
    assert list(ax.get_yticks()) == [0, 1, 2] and [label.get_text() for label in ax.get_yticklabels()] == [
        "320 MBd",
        "960 MBd",
        "1600 MBd",
    ]
    assert list(ax.get_xticks()) == [0, 1] and ax.get_xticklabels()[1].get_text() == "11111000/10000111"
    assert len(ax.get_xticks(minor=True)) == len(ax.get_yticks(minor=True)) == 0
    assert ax.get_ylim() == pytest.approx((-0.5, 2.5)) and ax.get_ylabel() == "Symbol rate"
    spec = json.loads(json.dumps(plot.to_json()))
    assert spec["y_labels"] == ["320 MBd", "960 MBd", "1600 MBd"] and Plot.from_json(spec) == plot


def test_a_long_series_is_a_line_and_a_short_one_marked(monkeypatch: pytest.MonkeyPatch) -> None:
    """As the viewer draws them: a condition sweep's few points marked, a series of more than 100
    (a spectrum, a code axis, a waveform) a plain line."""
    x = [float(value) for value in range(101)]
    (line,) = drawn(Plot("long", "Long", "Time (s)", "Power (W)", x, {"Power": x}), monkeypatch).axes[0].lines
    assert line.get_marker() == "None"
    (line,) = (
        drawn(Plot("short", "Short", "Time (s)", "Power (W)", x[:100], {"Power": x[:100]}), monkeypatch).axes[0].lines
    )
    assert line.get_marker() == "o"


def test_a_records_map_draws_from_its_json(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(analysis_plots, "PLOT_PNGS", True)
    monkeypatch.setattr(analysis_plots, "PLOT_PDFS", False)
    # a sweep run's record as the runner writes it: NaN, the empty cell, as null
    plot = a_map(x_markers=[Marker(1.5e-9, "Sampling")], x_bands=[Band(2e-9, 2.5e-9)])
    record = tmp_path / "run/tsmc65/abc/instance.json"
    record.parent.mkdir(parents=True)
    write_results(record, {"pdk": "tsmc65", "label": None, "details": [plot.to_json()]})
    (png,) = figures("sample", [tmp_path / "run"], out_dir=tmp_path / "png")
    assert png.name == "map.png" and png.stat().st_size > 0
    (spec,) = figures("sample", [tmp_path / "run"], backend="web", out_dir=tmp_path / "web")
    written = json.loads(spec.read_text())
    assert written["heatmap"]["z"][0][2] is None and written["x_bands"] == [{"low": 2e-9, "high": 2.5e-9, "label": ""}]


def test_the_viewer_maps_in_the_renderers_colours() -> None:
    """paper.js's DENSITY (the viewer's colorscale) is the renderer's density_map(): each stop
    its colour, and the colour map linear between them (within two levels of 255)."""
    paper = Path(__file__).parent / "web/static/js/paper.js"
    found = re.search(r"export const DENSITY = (\[.*?\]);", paper.read_text(), re.DOTALL)
    assert found
    stops = json.loads(re.sub(r",(\s*\])", r"\1", found.group(1)))
    positions = np.array([position for position, _ in stops])
    colours = np.array([to_rgb(colour) for _, colour in stops])
    assert positions[0] == 0 and positions[-1] == 1
    for position in np.linspace(0, 1, 101):
        between = [np.interp(position, positions, colours[:, channel]) for channel in range(3)]
        assert np.abs(np.array(density_map()(position)[:3]) - between).max() < 2 / 255


def test_an_axis_spans_every_listed_x_a_failed_points_among_them(monkeypatch: pytest.MonkeyPatch) -> None:
    """A series failed (NaN) at both ends of x, 0 V and 1.2 V: the x axis still spans 0 to 1.2 V
    (matplotlib's own autoscale reaches only the finite points, 0.3 to 0.9 V), so plots over one
    condition share their x range."""
    plot = Plot(
        name="gaps",
        title="gaps",
        x_label="Input level (V)",
        y_label="PSRR (dB)",
        x=[0.0, 0.3, 0.6, 0.9, 1.2],
        series={"PSRR": [math.nan, 18.0, 19.0, 20.0, math.nan]},
    )
    low, high = drawn(plot, monkeypatch).axes[0].get_xlim()
    assert low <= 0.0 and high >= 1.2
