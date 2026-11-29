"""The core's parts on their own: the palette, a plot's axes, the two renderers drawing one spec
alike, tables, layout drawings, a report's two forms, and a KLayout layer file restyled."""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from frida_core import axes, code, layout, lyp, mpl, palette, pick, report, svg
from frida_core.axes import Corner, Ticks
from frida_core.code import Language
from frida_core.palette import Hue, LayerGroup, Scheme
from frida_core.plot import Band, Figure, Heatmap, Marker, Note, Plot, Points, SecondAxis, Shape, read
from frida_core.report import Code, Drawing, Report, Status, Step
from frida_core.table import Table


def curves(**more) -> Plot:
    """Two delays over a load, the load in farads over a decade and a bit."""
    return Plot(
        name="delay",
        title="",
        x_label="Output load (F)",
        y_label="Propagation delay (s)",
        x=[1.6e-15, 3.2e-15, 6.4e-15, 12.8e-15, 25.6e-15],
        x_log=True,
        series={
            "I0 → Z": [118e-12, 132e-12, 155e-12, 196e-12, 273e-12],
            "S → Z": [136e-12, 149e-12, 171e-12, 212e-12, 289e-12],
        },
        **more,
    )


def a_map() -> Heatmap:
    return Heatmap(
        x=[0.0, 1e-9, 2e-9, 3e-9],
        y=[9.5, 10.5, 11.5],
        z=[[1.0, 10.0, math.nan], [100.0, 0.0, 1000.0]],
        label="Conversions",
        log=True,
    )


def parsed(text: str) -> ET.Element:
    """SVG or HTML-fragment text as XML (well formed, or the test fails here)."""
    return ET.fromstring(text)


# ---------------------------------------------------------------- palette


def test_a_hue_is_lighter_on_a_dark_page_and_edged_one_shade_apart() -> None:
    assert palette.fill(Hue.BLUE, Scheme.LIGHT) == Hue.BLUE.shade(3)
    assert palette.edge(Hue.BLUE, Scheme.LIGHT) == Hue.BLUE.shade(4)
    assert palette.fill(Hue.BLUE, Scheme.DARK) == Hue.BLUE.shade(2)
    assert palette.edge(Hue.BLUE, Scheme.DARK) == Hue.BLUE.shade(1)
    # the two hues too pale for a thin line on white draw one darker there
    assert palette.line(Hue.GREEN, Scheme.LIGHT) == Hue.GREEN.shade(4)
    assert palette.line(Hue.YELLOW, Scheme.LIGHT) == Hue.YELLOW.shade(5)
    assert palette.line(Hue.GREEN, Scheme.DARK) == Hue.GREEN.shade(2)


def test_every_shade_is_a_hex_colour_and_the_curves_cycle() -> None:
    for hue in Hue:
        assert all(re.fullmatch(r"#[0-9A-F]{6}", shade) for shade in hue.shades)
    count = len(palette.series_hues())
    assert palette.series(0, Scheme.LIGHT) == palette.series(count, Scheme.LIGHT)
    assert len({palette.series(index, Scheme.LIGHT) for index in range(count)}) == count


def test_layers_take_their_style_from_their_generic_key() -> None:
    assert palette.layer("M1").hue is Hue.BLUE and palette.layer("M1").group is LayerGroup.METAL
    assert palette.layer("V1").hue is palette.layer("M2").hue  # a cut in the hue of the metal it rises to
    assert palette.layer("M8").hue is palette.layer("M1").hue  # seven hues, then again
    assert palette.layer("NW").opacity == 0 and palette.layer("NW").dash is not None
    assert palette.layer("PP").visible is False
    assert palette.layer("M3.PIN").group is LayerGroup.PIN
    assert palette.layer("SOMETHING").group is LayerGroup.OTHER
    assert palette.layer("M2").order > palette.layer("V1").order > palette.layer("M1").order > palette.layer("PO").order


def test_the_palette_as_css_follows_the_pages_scheme() -> None:
    text = palette.css(("M1", "P1+M1"))
    assert "color-scheme: light dark" in text
    assert f"--s1: light-dark({Hue.BLUE.shade(3)}, {Hue.BLUE.shade(2)});" in text
    assert "--M1-f: light-dark(" in text and "--P1-M1-e: light-dark(" in text


# ---------------------------------------------------------------- axes


def test_an_axis_takes_an_si_prefix_and_ticks_at_round_values() -> None:
    plot = curves()
    x, y = axes.x_axis(plot), axes.y_axis(plot)
    assert (x.label, x.factor, x.log) == ("Output load (fF)", 1e15, True)
    assert x.ticks == (2.0, 5.0, 10.0, 20.0) and x.labels == ("2", "5", "10", "20")
    assert set(x.minor) >= {3.0, 4.0, 6.0, 7.0, 8.0, 9.0}
    assert y.label == "Propagation delay (ps)"
    assert y.ticks == (125.0, 150.0, 175.0, 200.0, 225.0, 250.0, 275.0)
    assert y.low < 118 and y.high > 289  # a margin about the data
    assert y.at(y.low) == 0 and y.at(y.high) == 1 and math.isnan(x.at(-1.0))


def test_a_log_axis_over_many_decades_ticks_its_decades_as_powers() -> None:
    plot = Plot(
        name="f",
        title="",
        x_label="Frequency (Hz)",
        y_label="Gain",
        x=[1e3, 1e11],
        x_log=True,
        series={"g": [1.0, 2.0]},
    )
    x = axes.x_axis(plot)
    assert x.label == "Frequency (Hz)"  # more than three decades: no prefix
    assert x.labels[0] == "10^{4}" and all(math.log10(tick) % 2 == 0 for tick in x.ticks)


def test_whole_numbers_steps_and_names_tick_as_what_they_count() -> None:
    codes = Plot(
        name="c", title="", x_label="Code", y_label="n", x=[0.0, 4095.0], series={"n": [1.0, 2.0]}, x_ticks="code"
    )
    assert all(tick == int(tick) for tick in axes.x_axis(codes).ticks)
    steps = Plot(
        name="s",
        title="",
        x_label="Decision",
        y_label="v",
        x=[float(k) for k in range(12)],
        series={"v": [1.0] * 12},
        x_ticks="step",
    )
    stepped = axes.x_axis(steps)
    assert stepped.ticks == (0.0, 2.0, 4.0, 6.0, 8.0, 10.0) and stepped.minor == (1.0, 3.0, 5.0, 7.0, 9.0, 11.0)
    named = Plot(
        name="n",
        title="",
        x_label="Corner",
        y_label="v",
        x=[0.0, 1.0, 2.0],
        series={"v": [1.0, 2.0, 3.0]},
        x_labels=["tt", "ss", "ff"],
    )
    assert axes.x_axis(named).labels == ("tt", "ss", "ff") and axes.ticks_of(None, ["a"]) is Ticks.NAMES
    # names stand flat while each has room in a column's frame, and are angled where they would collide
    assert not axes.x_axis(named).angled and not axes.crowded(["behavioral", "extracted"])
    rungs = ["behavioral", "ideal switches", "real switches", "extracted", "with noise", "measured"]
    assert axes.crowded(rungs) and axes.crowded([str(k) for k in range(7)])
    laddered = Plot(
        name="l",
        title="",
        x_label="",
        y_label="ENOB",
        x=[float(k) for k in range(6)],
        series={"e": [1.0] * 6},
        x_labels=rungs,
    )
    assert axes.x_axis(laddered).angled


def test_a_map_holds_its_axes_at_its_own_edges_and_a_range_widens_y() -> None:
    plot = Plot(
        name="m", title="", x_label="Time (s)", y_label="Output code", x=[], series={}, heatmap=a_map(), y_ticks="code"
    )
    x, y = axes.x_axis(plot), axes.y_axis(plot)
    assert (x.low, x.high) == (0.0, 3.0) and (y.low, y.high) == (9.5, 11.5)  # no margin past the map
    scale = axes.heatmap_scale(a_map())
    assert scale.log and (scale.low, scale.high) == (1.0, 1000.0) and math.isnan(scale.at(0.0))
    widened = axes.y_axis(curves(y_range=(0.0, 1e-9)))
    assert widened.low < 0 and widened.high > 1000 * widened.factor * 1e-12


def test_panels_share_one_axis_over_all_their_values() -> None:
    first = Plot(name="a", title="", x_label="Time (s)", y_label="V", x=[0.0, 1e-9], series={"v": [0.0, 1.0]})
    second = Plot(name="b", title="", x_label="Time (s)", y_label="V", x=[1e-9, 4e-9], series={"v": [0.0, 1.0]})
    shared = axes.shared_x_axis([first, second])
    assert shared.low < 0 and shared.high > 4 and shared.label == "Time (ns)"


def test_a_second_axis_is_linear_in_the_first_in_its_own_unit() -> None:
    plot = Plot(
        name="t",
        title="",
        x_label="Time (s)",
        y_label="Z",
        x=[0.0, 6e-9],
        series={"z": [1.0, 2.0]},
        x2=SecondAxis("Distance (m)", 1e8),
    )
    x = axes.x_axis(plot)
    assert plot.x2 is not None
    top = axes.second_axis(x, plot.x2)
    assert top.label == "Distance (mm)" and top.high == pytest.approx(x.high / x.factor * 1e8 * 1e3)


def test_the_legend_stands_where_it_covers_the_fewest_points() -> None:
    plot = curves()
    x, y = axes.x_axis(plot), axes.y_axis(plot)
    assert axes.legend_corner(plot, x, y) is Corner.UPPER_LEFT  # rising curves leave the upper left free
    assert (
        axes.legend_entries(Plot(name="one", title="", x_label="x", y_label="y", x=[0.0], series={"only": [1.0]})) == []
    )


# ---------------------------------------------------------------- the notation and its renderers


def test_a_spec_reads_back_from_its_json_with_its_new_parts() -> None:
    plot = curves(
        x_markers=[Marker(1e-14, "limit")],
        x_bands=[Band(2e-15, 4e-15, "small")],
        heatmap=None,
        dashed=["S → Z"],
        points=[Points(x=[2e-15], y=[1e-10], label="measured")],
        shapes=[Shape(x=[2e-15, 3e-15, 3e-15], y=[1e-10, 1e-10, 2e-10], label="mask")],
        notes=[Note(2e-15, 2e-10, "here")],
        x2=SecondAxis("Fanout", 1e15 / 1.6),
    )
    spec = plot.to_json()
    assert "equal" not in spec and "heatmap" not in spec  # an empty part is left out
    assert Plot.from_json(spec) == plot
    figure = Figure(name="both", title="Both", panels=[plot, curves()], share_x=True)
    assert read(figure.to_json()) == figure and read(spec) == plot


def test_a_page_and_print_draw_one_spec_on_the_same_axes() -> None:
    plot = curves(x_markers=[Marker(1e-14, "limit")], legend_title="Arc")
    x, y = axes.x_axis(plot), axes.y_axis(plot)
    page = parsed(svg.svg(plot))
    texts = ["".join(node.itertext()) for node in page.iter("{http://www.w3.org/2000/svg}text")]
    assert {*x.labels, *y.labels, x.label, y.label, "limit", "Arc", "I0 → Z"} <= set(texts)
    fig = mpl.draw(plot)
    drawn = fig.axes[0]
    assert tuple(drawn.get_xticks()) == x.ticks and tuple(drawn.get_yticks()) == y.ticks
    assert drawn.get_xlim() == pytest.approx((x.low, x.high)) and drawn.get_ylim() == pytest.approx((y.low, y.high))
    legend = drawn.get_legend()
    assert legend is not None and drawn.get_xlabel() == x.label and legend.get_title().get_text() == "Arc"
    assert legend.get_frame_on() is False  # the frameless legend
    assert not drawn.xaxis.get_gridlines()[0].get_visible()  # no grid
    colours = [line.get_color() for line in drawn.get_lines()[:2]]
    assert colours == [palette.series(0, Scheme.LIGHT), palette.series(1, Scheme.LIGHT)]
    import matplotlib.pyplot as plt

    plt.close(fig)


def test_a_page_marks_each_point_with_its_values_and_breaks_a_curve_at_a_failed_one() -> None:
    plot = curves()
    plot.series["I0 → Z"][2] = math.nan
    text = svg.svg(plot)
    assert "I0 → Z: 118 ps at 1.6 fF" in text
    curve = re.search(r'<path class="curve" d="([^"]+)"', text)
    assert curve is not None and curve[1].count("M") == 2  # the pen lifted over the gap
    assert "<script" not in text and "<title" not in text


def test_a_long_series_is_a_thinned_line_without_points() -> None:
    xs = [i * 1e-12 for i in range(20000)]
    plot = Plot(
        name="w",
        title="",
        x_label="Time (s)",
        y_label="V",
        x=xs,
        series={"v": [math.sin(i / 50) for i in range(20000)]},
    )
    text = svg.svg(plot)
    assert 'class="pt"' not in text
    curve = re.search(r'<path class="curve" d="([^"]+)"', text)
    assert curve is not None and len(curve[1].split("L")) < 4 * 640


def test_a_map_is_one_image_with_its_colour_bar_and_values_where_asked() -> None:
    plot = Plot(
        name="m",
        title="Map",
        x_label="Time (s)",
        y_label="Output code",
        x=[],
        series={},
        heatmap=a_map(),
        y_ticks="code",
    )
    text = svg.svg(plot)
    assert text.count("<image ") == 1 and "data:image/png;base64," in text and "linearGradient" in text
    parsed(text)
    cells = Heatmap(
        x=[-0.5, 0.5, 1.5],
        y=[-0.5, 0.5, 1.5],
        z=[[4e-14, 1e-15], [1e-15, 4e-14]],
        label="Capacitance (F)",
        annotate=True,
    )
    matrix = Plot(
        name="c",
        title="",
        x_label="Net",
        y_label="Net",
        x=[],
        series={},
        x_labels=["a", "b"],
        y_labels=["a", "b"],
        heatmap=cells,
    )
    assert svg.svg(matrix).count('class="cell') == 4
    fig = mpl.draw(matrix)
    assert sum(1 for text in fig.axes[0].texts if text.get_text() == "40") == 2
    import matplotlib.pyplot as plt

    plt.close(fig)


def test_a_map_takes_the_form_of_its_outlines_and_runs_smooth_inside_them(tmp_path: Path) -> None:
    """A map with outlines (a board's copper: a strip with a hole) shows inside them alone, its
    cells' values smoothed, on a page (a clip path named after the plot) and in print; and reads
    back from its JSON."""
    strip = [(0.0, 0.0), (4e-3, 0.0), (4e-3, 1e-3), (0.0, 1e-3)]
    hole = [(1e-3, 0.25e-3), (2e-3, 0.25e-3), (2e-3, 0.75e-3), (1e-3, 0.75e-3)]
    spec = Plot(
        name="drop",
        title="",
        x_label="x (m)",
        y_label="y (m)",
        x=[],
        series={},
        heatmap=Heatmap(
            [0.0, 1e-3, 2e-3, 3e-3, 4e-3],
            [0.0, 0.5e-3, 1e-3],
            [[1.0, 2.0, 3.0, 4.0], [2.0, 3.0, 4.0, 5.0]],
            "Drop (V)",
            outline=[strip, hole],
        ),
        equal=True,
    )
    text = svg.svg(spec)
    parsed(text)
    assert '<clipPath id="drop-clip"><path clip-rule="evenodd" d="M' in text and text.count("Z") >= 2
    assert 'style="image-rendering: auto" clip-path="url(#drop-clip)"' in text
    # a flat board at one scale for x and y: the figure no higher than its frame needs, not a plot's 440
    assert float(parsed(text).attrib["viewBox"].split()[3]) < 300
    assert "image-rendering: pixelated" in svg.svg(
        Plot("m", "", "x", "y", [], {}, heatmap=Heatmap([0.0, 1.0], [0.0, 1.0], [[1.0]], "n"))
    )
    (pdf,) = mpl.render(spec, tmp_path / "drop")
    assert pdf.stat().st_size > 1000
    again = read(spec.to_json())
    assert isinstance(again, Plot) and again.heatmap is not None and len(again.heatmap.outline) == 2
    # its layers as a figure's panels: each row as high as its flat frame needs, not a row's 300;
    # y ticked as far apart as x, a few on a strip, not eight
    layers = Figure(name="layers", title="", panels=[spec, spec], share_x=True)
    assert float(parsed(svg.svg(layers)).attrib["viewBox"].split()[3]) < 400
    assert (
        len(axes.y_axis(spec).ticks)
        <= 3
        < len(axes.y_axis(Plot("p", "", "x", "y", [0.0, 1.0], {"a": [0.0, 1.0]})).ticks)
    )
    assert mpl.render(layers, tmp_path / "layers")[0].stat().st_size > 1000


def test_a_figure_stacks_its_panels_and_labels_a_shared_axis_once(tmp_path: Path) -> None:
    upper = Plot(
        name="a", title="", x_label="Time (s)", y_label="In (V)", x=[0.0, 1e-9, 2e-9], series={"a": [0.0, 1.0, 1.0]}
    )
    lower = Plot(
        name="b", title="", x_label="Time (s)", y_label="Out (V)", x=[0.0, 1e-9, 2e-9], series={"b": [0.0, 0.0, 1.0]}
    )
    figure = Figure(name="waves", title="Waves", panels=[upper, lower], share_x=True)
    text = svg.svg(figure)
    assert text.count("Time (ns)") == 1 and 'style="--rows:2"' in text
    parsed(text)
    paths = mpl.render(figure, tmp_path / "waves", formats=("pdf", "png"))
    assert [path.suffix for path in paths] == [".pdf", ".png"] and all(path.stat().st_size > 1000 for path in paths)
    with pytest.raises(ValueError, match="suffixless"):
        mpl.render(figure, tmp_path / "waves.pdf")


def test_print_is_saved_in_the_styles_settings_whatever_the_callers(tmp_path: Path) -> None:
    """A figure rendered from a bare session is the one rendered inside the style: its fonts
    embedded whole (no Type 3 outlines) and its page the same."""
    import matplotlib

    from frida_core import style

    def page(path: Path) -> tuple[str, ...]:
        found = re.search(rb"/MediaBox \[ ?([\d. ]+)\]", path.read_bytes())
        assert found
        return tuple(found[1].decode().split())

    with matplotlib.rc_context(matplotlib.rcParamsDefault):
        (bare,) = mpl.render(curves(), tmp_path / "bare")
    with matplotlib.rc_context(style.rc()):
        (styled,) = mpl.render(curves(), tmp_path / "styled")
    assert b"/Subtype /Type3" not in bare.read_bytes() and page(bare) == page(styled)


def test_points_outlines_notes_and_a_second_axis_draw_on_both() -> None:
    plot = Plot(
        name="pins",
        title="",
        x_label="x (m)",
        y_label="y (m)",
        x=[],
        series={},
        equal=True,
        points=[
            Points(x=[1e-3, 2e-3, 3e-3], y=[1e-3, 2e-3, 1e-3], values=[1.19, 1.2, 1.18], value_label="Voltage (V)")
        ],
        shapes=[Shape(x=[1e-3, 3e-3, 3e-3, 1e-3], y=[1e-3, 1e-3, 2e-3, 2e-3], label="outline")],
        notes=[Note(1e-3, 2e-3, "corner")],
    )
    text = svg.svg(plot)
    assert text.count("<circle ") == 3 and "outline" in text and "corner" in text and "Voltage (V)" in text
    fig = mpl.draw(plot)
    assert fig.axes[0].get_aspect() == 1.0 and len(fig.axes) == 2  # the plot and its colour bar
    import matplotlib.pyplot as plt

    plt.close(fig)


# ---------------------------------------------------------------- tables


def test_a_table_is_the_same_rows_in_every_form() -> None:
    table = Table.of(
        [{"rule": "M1.a", "violations": 2, "pass": False}, {"rule": "a|b", "violations": 0, "pass": True}], title="DRC"
    )
    assert table.failed() == 1 and table.numeric("violations") and not table.numeric("rule")
    assert table.markdown().splitlines()[:2] == ["| rule | violations | pass |", "|---|---:|---|"]
    assert "a\\|b" in table.markdown()
    page = table.html()
    assert (
        '<td class="n">2</td>' in page
        and '<td class="fail">False</td>' in page
        and '<td class="pass">True</td>' in page
    )
    assert table.csv().splitlines() == ["rule,violations,pass", "M1.a,2,False", "a|b,0,True"]
    assert table.text().splitlines()[0] == "DRC"
    waived = Table.of([{"rule": "LU.b", "pass": "waived"}])
    assert '<td class="held">waived</td>' in waived.html() and waived.failed() == 0
    # without its verdict's column (a report's summary tells how a step ended): the row itself classed
    bare = table.html(hide=("pass",))
    assert "<th>pass</th>" not in bare and "False" not in bare and bare.count("<td") == 4
    assert bare.count('<tr class="fail">') == 1 and '<tr class="held">' in waived.html(hide=("pass",))
    assert table.markdown(hide=("pass",)).splitlines()[:2] == ["| rule | violations |", "|---|---:|"]


# ---------------------------------------------------------------- layout drawings


def a_cell() -> layout.Geometry:
    """A gate over an active area under a metal with a hole, in nm."""
    record = {
        "bbox": [0, 0, 1000, 800],
        "layers": [
            {"key": "OD", "rects": [100, 100, 900, 400], "polys": []},
            {"key": "PO", "rects": [450, 0, 550, 500], "polys": []},
            {
                "key": "M1",
                "rects": [],
                "polys": [[[0, 500, 0, 800, 1000, 800, 1000, 500], [400, 600, 600, 600, 600, 700, 400, 700]]],
            },
            {"key": "PP", "rects": [0, 0, 1000, 450], "polys": []},
        ],
        "labels": [{"text": "A", "layer": "M1.PIN", "x": 500, "y": 650}],
    }
    return layout.Geometry.from_json(record)


def test_a_layout_draws_from_above_layer_by_layer_with_its_marks() -> None:
    geometry = a_cell()
    assert geometry.ordered() == ["PP", "OD", "PO", "M1"]  # in drawing order
    geometry.labels[0].note = "input"
    text = layout.top(
        geometry, marks=[layout.Mark("M1.a", [(0, 500), (0, 800), (100, 800), (100, 500)], "waived")], faded=True
    )
    drawing = parsed(text)
    groups = [
        node.get("class")
        for node in drawing.iter("{http://www.w3.org/2000/svg}g")
        if (node.get("class") or "").startswith("ly ")
    ]
    assert groups == ["ly ly-OD", "ly ly-PO", "ly ly-M1"]  # the implant hidden
    assert "M1.a, waived" in text and "A · input" in text and 'class="layout faded"' in text
    assert "<script" not in text and "<title" not in text


def test_a_tables_rows_pick_their_marks_on_the_drawing_beside_them() -> None:
    """A mark carries its keys as classes, a clear disc under the pointer and a ring; the drawing
    states a rule to each key (other marks fade while a row of the key is under the pointer or
    holds the focus, its own are ringed; a mark under the pointer tints its rows); a table's row
    whose ``link`` value the drawing marks carries the key and takes the focus."""
    box = [(0.0, 500.0), (0.0, 800.0), (100.0, 800.0), (100.0, 500.0)]
    marks = [layout.Mark("M1.a", box), layout.Mark("", box, keys=("M1.a", "V1.b"))]
    assert marks[0].names() == ("M1-a",) and marks[1].names() == ("M1-a", "V1-b")
    text = layout.top(a_cell(), marks=marks, faded=True, standalone=False)
    parsed(text)
    assert 'class="mark mark-M1-a mark-V1-b"' in text and text.count('class="halo"') == 2
    assert ".row:has(.pick:is(:hover, :focus)) .mark { opacity: 0.15; }" in text
    assert ".row:has(.pick-V1-b:is(:hover, :focus)) .mark-V1-b .halo { visibility: visible; }" in text
    assert ".row:has(.mark-M1-a:hover) .pick-M1-a {" in text and "<script" not in text
    assert layout.top(a_cell(), standalone=False).count("<style>") == 0  # no marks: no rules
    table = Table(
        ["rule", "violations"],
        [{"rule": "M1.a", "violations": 2}, {"rule": "other 3 rules", "violations": 0}],
        link="rule",
    )
    rows = table.html({"M1.a", "V1.b"})
    assert '<tr class="pick pick-M1-a" tabindex="0">' in rows and rows.count("pick-") == 1
    assert "pick" not in table.html() and pick.rules([], "mark", "") == ""


def test_a_spice_listing_tells_its_parts_apart_and_picks_devices_and_nets() -> None:
    netlist = (
        "* a comment\n.SUBCKT amp in out vdd vss\n"
        "Mn out in vss vss nmos_x w=1.2u l=60n $ the driver\n"
        "Xload out VDD / res_cell\nC1 out vss 2f\n+ m=2\n.ENDS\n"
    )
    text = code.spice(netlist, {code.device_key("MN"), code.net_key("out"), code.net_key("vdd")})
    assert '<span class="c">* a comment</span>' in text and '<span class="c">$ the driver</span>' in text
    assert (
        '<span class="k">.SUBCKT</span> <span class="m">amp</span>' in text and '<span class="k">.ENDS</span>' in text
    )
    # an instance's line a pick where the drawing has the device; its nets picks, its model and parameters coloured
    assert '<span class="pick pick-mn" tabindex="0"><span class="i">Mn</span>' in text
    assert '<span class="pick pick-net-out">out</span> in vss vss <span class="m">nmos_x</span>' in text
    assert '<span class="p">w</span>=<span class="v">1.2u</span>' in text
    # whatever its case; a cell's instance and a two-pin element's value; a continuation's parameter
    assert '<span class="pick pick-net-vdd">VDD</span> / <span class="m">res_cell</span>' in text
    assert (
        '<span class="i">C1</span>' in text
        and '<span class="v">2f</span>' in text
        and '+ <span class="p">m</span>' in text
    )
    assert "pick-xload" not in text and text.count("\n") == netlist.count("\n")
    assert code.listing("a < b") == "<pre><code>a &lt; b</code></pre>"
    assert code.listing(netlist, Language.SPICE).startswith('<pre><code><span class="c">')


def test_a_layout_draws_as_solids_from_any_side() -> None:
    geometry = a_cell()
    heights = layout.nominal_heights(geometry.ordered())
    assert heights["PO"][0] == heights["OD"][1] and "PP" not in heights
    front, back = layout.solid(geometry, heights, azimuth=-35), layout.solid(geometry, heights, azimuth=145)
    assert front != back and parsed(front) is not None and parsed(back) is not None
    assert front.count('class="top"') == 3  # one top to each shape
    assert "--l:" in front  # each face's share of its layer's colour


def test_a_pages_legend_and_view_switch_need_no_script() -> None:
    keys = ["OD", "M1"]
    rules = layout.css(keys)
    assert ":root:has(.show-M1:not(:checked)) .ly-M1 { display: none; }" in rules
    switch = layout.views("cell", [("top", "<svg/>"), ("-35°", "<svg/>")])
    assert (
        switch.count('type="radio"') == 2 and ".views-cell:has(.pick-1:checked) .view-1 { display: block; }" in switch
    )
    assert layout.legend(keys).count('type="checkbox"') == 2


# ---------------------------------------------------------------- reports


def test_a_report_is_one_page_that_needs_nothing_else_and_markdown_beside_it(tmp_path: Path) -> None:
    geometry = a_cell()
    document = Report(
        title="cell: a gate",
        line="kit · typical",
        layers=("OD", "PO", "M1"),
        steps=[
            Step(
                "Netlist",
                Status.OK,
                "2 devices",
                None,
                [Table.of([{"pin": "A", "direction": "input"}])],
                [Code(".SUBCKT cell A\n.ENDS")],
            ),
            Step(
                "Layout",
                Status.OK,
                "1 µm wide",
                1.25,
                [],
                [
                    Drawing(
                        "layout", "the cell from above", layout.top(geometry, standalone=False), layout.top(geometry)
                    )
                ],
            ),
            Step(
                "DRC",
                Status.ERRORS,
                "2 violations",
                3.0,
                [Table.of([{"rule": "M1.a", "violations": 2, "pass": False}])],
            ),
            Step("Results", Status.OK, "", 120.0, [], [curves()]),
        ],
    )
    text, page = report.write(document, tmp_path)
    html = page.read_text()
    assert "<script" not in html and "http" not in html.replace("http://www.w3.org/2000/svg", "")  # nothing fetched
    assert "font-family" not in html  # the browser's own fonts
    assert (
        '<h2 id="drc">DRC</h2>' in html and '<a href="#drc">DRC</a>' in html and '<td class="fail">errors</td>' in html
    )
    assert html.count('<div class="row">') == 5 and "120 s" in html and "1.2 s" in html
    markdown = text.read_text()
    assert (
        markdown.startswith("# cell: a gate\n\nkit · typical\n")
        and "| [DRC](#drc) | errors | 2 violations | 3.0 s |" in markdown
    )
    assert "![the cell from above](layout.svg)" in markdown and "![delay](results-delay.svg)" in markdown
    assert "```\n.SUBCKT cell A\n.ENDS\n```" in markdown
    assert (tmp_path / "layout.svg").exists() and "font-family: serif" in (tmp_path / "results-delay.svg").read_text()
    assert report.slug("Against EZ130") == "against-ez130"


def test_a_step_lays_a_wide_part_under_its_row_and_one_with_nothing_has_no_section(tmp_path: Path) -> None:
    """A step's wide part spans both columns under its tables and figures (a box sets it to its own
    size); a listing in a known language is told apart and picks the step's drawings' parts; a step
    with nothing to show is a line of the summary alone. The columns stand 44 to 52, and the page
    prints on an A4 sheet on its side."""
    schematic = Drawing(
        "schematic", "the schematic", '<svg class="schematic" viewBox="0 0 9 9"></svg>', "<svg/>", ("mn",)
    )
    netlist = Step(
        "netlist",
        Status.OK,
        "",
        0.5,
        [Table(["netlist", "value"], [{"netlist": "top", "value": "amp"}])],
        [Code("Mn out in vss vss nmos_x\n", Language.SPICE)],
        [schematic],
    )
    idle = Step("presim", Status.NOT_RUN, "not run in this run")
    page = report.html(Report("amp", "", [netlist, idle]))
    assert "minmax(0, 44fr) minmax(0, 52fr)" in page and ".row svg.plot { width: 100%;" in page
    assert "@page { size: A4 landscape;" in page and "@media print" in page  # the page on paper
    assert (
        '<div class="wide"><label><input type="checkbox" class="full"> full size</label><svg class="schematic"' in page
    )
    assert '<span class="pick pick-mn" tabindex="0"><span class="i">Mn</span>' in page
    assert '<a href="#netlist">netlist</a>' in page and "<td>presim</td>" in page and 'id="presim"' not in page
    assert "<script" not in page and "font-family" not in page
    text = report.markdown(Report("amp", "", [netlist, idle]), tmp_path)
    assert "| presim | not run |" in text and "## presim" not in text
    assert "```spice\nMn out in vss vss nmos_x\n```" in text and "![the schematic](schematic.svg)" in text
    # a line under each heading and none over it, on the page as a Markdown viewer draws the Markdown
    assert "<hr" not in page and "h1, h2 { border-bottom: 1px solid var(--guide);" in page and "\n---\n" not in text


# ---------------------------------------------------------------- KLayout layer files


def test_a_layer_file_is_restyled_and_otherwise_kept() -> None:
    def block(name: str, source: str, colour: str = "#ffffff", fill: str = "I5") -> str:
        return (
            f"  <properties>\n    <frame-color>{colour}</frame-color>\n    <fill-color>{colour}</fill-color>\n"
            f"    <dither-pattern>{fill}</dither-pattern>\n    <visible>true</visible>\n    <name>{name}</name>\n"
            f"    <source>{source}</source>\n  </properties>\n"
        )

    head = "<?xml version='1.0'?>\n<!-- a kit's notice -->\n<layer-properties>\n"
    text = (
        head
        + block("Metal1.drawing", "8/0@1")
        + block("Metal1.pin", "8/2@1")
        + block("NWell", "31/0")
        + block("Other", "99/0")
        + block("Metal2.drawing", "10/0", fill="C21")
        + block("Via1.drawing", "19/0", fill="I9")
        + block("Cont.drawing", "6/0", fill="I9")
        + "</layer-properties>\n"
    )
    layers = {"M1": (8, 0), "NW": (31, 0), "M2": (10, 0), "V1": (19, 0), "CO": (6, 0)}
    styled = lyp.restyled(text, layers)
    assert styled.startswith(head) and styled.count("<properties>") == 7 and "<name>Metal1.pin</name>" in styled
    blue, brown, grey = (c.lower() for c in (Hue.BLUE.shade(3), Hue.BROWN.shade(3), palette.quiet(Scheme.LIGHT)))
    blocks = re.findall(r"<properties>.*?</properties>", styled, flags=re.DOTALL)
    # a metal in its colour and the file's own pattern: its hatch lets the metals under it show
    assert f"<fill-color>{blue}</fill-color>" in blocks[0] and "<dither-pattern>I5</dither-pattern>" in blocks[0]
    assert (
        f"<fill-color>{Hue.PURPLE.shade(3).lower()}</fill-color>" in blocks[4]
        and "<dither-pattern>C21</dither-pattern>" in blocks[4]
    )
    # a via solid in the darkest shade of the metal above it, which it shows on; a contact dark
    assert (
        f"<fill-color>{Hue.PURPLE.shade(5).lower()}</fill-color>" in blocks[5]
        and "<dither-pattern>I0</dither-pattern>" in blocks[5]
    )
    assert (
        f"<fill-color>{palette.fill(Hue.DARK, Scheme.LIGHT).lower()}</fill-color>" in blocks[6]
        and "<dither-pattern>I0</dither-pattern>" in blocks[6]
    )
    assert (
        f"<frame-color>{blue}</frame-color>" in blocks[1] and "<dither-pattern>I1</dither-pattern>" in blocks[1]
    )  # its pins outlined
    assert (
        f"<fill-color>{brown}</fill-color>" in blocks[2] and "<dither-pattern>I1</dither-pattern>" in blocks[2]
    )  # a well hollow
    assert f"<fill-color>{grey}</fill-color>" in blocks[3]
    assert lyp.restyled(styled, layers) == styled  # restyling again changes nothing
