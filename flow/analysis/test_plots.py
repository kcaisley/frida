"""Software-only tests for typed measurement and analysis plots."""

from __future__ import annotations

from pathlib import Path

import matplotlib as mpl
import matplotlib.pyplot as plt
import numpy as np
import pytest
from matplotlib import colors as mcolors
from matplotlib.ticker import AutoMinorLocator, FixedLocator

import flow.analysis.plots as analysis_plots
from flow import adc
from flow.adc.plots import plot_power_rate
from flow.adc.test_analysis import adc_measurement
from flow.analysis.plots import PLOT_STYLE, plot_waveforms, style_ticks
from flow.plot import render
from frida_core import palette
from frida_core.mpl import density_map
from frida_core.palette import Hue, Scheme, printed


def assert_plot_formats(paths: tuple[Path, ...], *, lab: bool = True) -> None:
    """Every format written; a lab figure on its page (9.6 in by 5.4 in at 500 dpi), a spec's in
    the core's size, cropped to what it draws."""
    assert tuple(path.suffix for path in paths) == (".png", ".svg", ".pdf")
    for path in paths:
        assert path.is_file()
        assert path.stat().st_size > 0
    if lab:
        assert plt.imread(paths[0]).shape[:2] == (2700, 4800)
    else:
        height, width = plt.imread(paths[0]).shape[:2]
        assert 1500 < width <= 3.5 * 600 and 1000 < height <= 2.7 * 600


def read_svg(paths: tuple[Path, ...]) -> str:
    return next(path for path in paths if path.suffix == ".svg").read_text()


@pytest.fixture(autouse=True)
def enable_all_plot_formats(monkeypatch: pytest.MonkeyPatch) -> None:
    """Exercise every shared output switch without changing production defaults."""

    monkeypatch.setattr(analysis_plots, "PLOT_PNGS", True)
    monkeypatch.setattr(analysis_plots, "PLOT_PDFS", True)
    monkeypatch.setattr(analysis_plots, "PLOT_SVGS", True)


def test_the_lab_figures_take_the_cores_look_on_their_own_page() -> None:
    """The core's frame, ticks, palette and frameless legend, at the lab figures' size and 10 pt."""

    with mpl.rc_context(PLOT_STYLE):
        assert plt.rcParams["font.family"][0] == "Latin Modern Roman"  # the document's serif, registered
        assert "DejaVu Serif" in plt.rcParams["font.family"]  # a later face for a glyph it lacks
        assert plt.rcParams["font.size"] == 10.0
        assert plt.rcParams["axes.prop_cycle"].by_key()["color"] == list(palette.curves(Scheme.LIGHT))
        assert palette.curves(Scheme.LIGHT)[0] == printed(Hue.BLUE) == palette.series(0, Scheme.LIGHT)
        assert plt.rcParams["figure.figsize"] == [9.6, 5.4]
        assert plt.rcParams["figure.constrained_layout.use"] is True
        assert plt.rcParams["savefig.dpi"] == 500
        assert plt.rcParams["axes.titlesize"] == 12.0
        assert plt.rcParams["axes.labelsize"] == 10.0
        assert plt.rcParams["xtick.labelsize"] == plt.rcParams["ytick.labelsize"] == 10.0
        assert plt.rcParams["xtick.major.size"] == plt.rcParams["ytick.major.size"] == 3.0
        assert plt.rcParams["xtick.minor.size"] == plt.rcParams["ytick.minor.size"] == 1.5
        assert plt.rcParams["xtick.direction"] == plt.rcParams["ytick.direction"] == "in"
        assert plt.rcParams["xtick.top"] is True and plt.rcParams["ytick.right"] is True
        assert plt.rcParams["legend.fontsize"] == 10.0
        assert plt.rcParams["legend.frameon"] is False
        assert plt.rcParams["lines.linewidth"] == 1.0
        assert plt.rcParams["lines.markersize"] == 4.0
        assert plt.rcParams["axes.linewidth"] == 0.5
        assert plt.rcParams["axes.grid"] is False
        ink = palette.ink(Scheme.LIGHT)
        assert plt.rcParams["text.color"] == plt.rcParams["axes.labelcolor"] == plt.rcParams["axes.edgecolor"] == ink
        assert plt.rcParams["xtick.color"] == plt.rcParams["ytick.color"] == ink
        assert mcolors.to_hex(density_map()(0.0)) == palette.density()[0].lower()
        assert mcolors.to_hex(density_map()(1.0)) == palette.density()[-1].lower()

        fig, ax = plt.subplots()
        ax.plot((0, 1), (0, 1), label="trace")
        quarter_ticks = np.arange(0.0, 1.01, 0.25)
        ax.set_xticks(quarter_ticks, minor=True)
        style_ticks(ax)
        ax.legend()
        fig.canvas.draw()
        assert ax.spines["left"].get_edgecolor() == mcolors.to_rgba(ink)
        assert ax.xaxis.label.get_color() == ink
        assert not ax.get_xgridlines()[0].get_visible()  # no grid
        assert isinstance(ax.xaxis.get_minor_locator(), FixedLocator)  # a set minor spacing is kept
        assert np.array_equal(ax.get_xticks(minor=True), quarter_ticks[1:-1])
        assert isinstance(ax.yaxis.get_minor_locator(), AutoMinorLocator)  # none set: ticks between
        legend = ax.get_legend()
        assert legend is not None and legend.get_frame_on() is False
        plt.close(fig)


def test_save_figure_preserves_explicit_layout_across_formats(tmp_path: Path) -> None:
    """Do not let later output backends replace a manually positioned layout."""

    with mpl.rc_context(PLOT_STYLE):
        figure, axis = plt.subplots(layout="none")
        figure.subplots_adjust(left=0.2, right=0.7, bottom=0.25, top=0.8)
        expected_position = axis.get_position().bounds
        paths = analysis_plots.save_figure(figure, tmp_path / "explicit_layout")

    assert_plot_formats(paths)
    np.testing.assert_allclose(axis.get_position().bounds, expected_position)


def test_waveform_plot_uses_typed_signal_names_and_scaled_time(tmp_path: Path) -> None:
    msmt = adc_measurement([1, 2, 3], internal=True)
    assert msmt.wave is not None
    paths = plot_waveforms(
        msmt.wave,
        signals={"vin_p": "vin_p", "dac_botplate_p[0]": "dac_botplate_p[0]", "i(vdd_a)": "VDD_A current"},
        title="ADC waveforms",
        setup_lines=("Source: SPICE",),
        output_path=tmp_path / "wave",
    )
    assert_plot_formats(paths)
    svg = read_svg(paths)
    assert "vin_p" in svg
    assert "dac_botplate_p[0]" in svg
    assert "VDD_A current (A)" in svg
    assert "Time (" in svg
    # the setup lines a caller gives, in the information box
    assert "Source: SPICE" in svg


def test_power_rate_of_each_adc(tmp_path: Path) -> None:
    """Each ADC's supply power over its rate, the ADC's spec, from its captures' supply readbacks (its
    noise over the rate is the noise spec's: flow/adc/test_plots.py)."""
    measurements = []
    for adc_index, sample_rate_hz in ((0, 100_000.0), (1, 200_000.0)):
        time_s = np.arange(4_096) / sample_rate_hz
        samples = np.rint(2_048.0 + 1_200.0 * np.sin(2.0 * np.pi * 1_000.0 * time_s))
        readbacks = {}
        for rail, current_a in (("vdd_a", 2e-6), ("vdd_d", 40e-6), ("vdd_dac", 20e-6)):
            readbacks[f"{rail}_measured_voltage_v"] = 1.2
            readbacks[f"{rail}_measured_current_a"] = 0.5 * current_a
            readbacks[f"{rail}_active_average_current_a"] = current_a
            readbacks[f"{rail}_active_average_power_w"] = 1.2 * current_a
        measurements.append(
            adc_measurement(
                samples,
                sample_rate_hz=sample_rate_hz,
                input_frequency_hz=1_000.0,
                observed_adc=adc_index,
                readbacks=readbacks,
            )
        )

    # each ADC's supply power over its rate, the ADC's spec: every rail's active power together
    for measurement in measurements:
        figure = plot_power_rate([adc.analyze_power(measurement)])
        assert figure.x == [measurement.sample_rate_hz] and figure.series == {"Total": [74.4e-6]}
        power_paths = render(figure, tmp_path / f"power_adc{measurement.param.observed_adc:02d}")
        assert_plot_formats(power_paths, lab=False)
        assert "Supply power over the conversion rate" in read_svg(power_paths)
