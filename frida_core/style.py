"""The one look of every plot, on a page and in print: a box frame, ticks inward on all four sides
with unlabelled ones between, no grid, a frameless legend, thin solid curves in the palette's
colours, serif text. ``rc`` states it for matplotlib (print); ``frida_core.svg`` draws the same from
the lengths here (a page).

Ref: J. D. Garrett, "SciencePlots", Zenodo, doi:10.5281/zenodo.4106649: its ``science`` style (the
frame, the ticks' lengths and widths, the line widths, the frameless legend) with its ``ieee``
style's figure size and text size; not ``ieee``'s black, red, blue and green curves told apart by
dashes for greyscale print: the curves stay solid, in colour.
"""

from __future__ import annotations

from pathlib import Path
from typing import TYPE_CHECKING, Any

from frida_core import palette
from frida_core.palette import Scheme

if TYPE_CHECKING:
    from matplotlib import RcParams


def page_figure() -> tuple[float, float, float]:
    """A figure's box on a page, in CSS pixels: every plot, layout and drawing is this wide (640:
    40rem at a browser's 16 px, where a plot's text is the page's own size), one plot this high
    (440), a layout or a drawing no higher than the third (560: a tall one is drawn smaller inside
    the box, not taller than the page's other figures). A report's figures' column is this wide
    (``frida_core.report``); a step's wide part alone spans the page."""
    return (640.0, 440.0, 560.0)


def figure_inches() -> tuple[float, float]:
    """One plot's size in print: a column of a two-column paper."""
    return (3.3, 2.5)


def text_points() -> float:
    """The text's size in print."""
    return 8.0


def serif_faces() -> tuple[str, ...]:
    """The serif faces print takes, the first matplotlib knows: a LaTeX document's own (Latin Modern
    or Computer Modern, once registered: ``register_fonts``), so that a figure's text is the text
    around it; else a Times, as the ``science`` style's."""
    return (
        "Latin Modern Roman",
        "CMU Serif",
        "Computer Modern Roman",
        "Times New Roman",
        "STIX Two Text",
        "Nimbus Roman",
        "Liberation Serif",
        "DejaVu Serif",
    )


def register_fonts(folder: Path) -> None:
    """A folder's font files (``.ttf``, ``.otf``) made known to matplotlib (a document's own
    faces: the thesis's Latin Modern)."""
    from matplotlib import font_manager

    for path in sorted(folder.glob("*.[ot]tf")):
        font_manager.fontManager.addfont(str(path))


def known_faces() -> list[str]:
    """The serif faces matplotlib knows here, in order: the first sets the text, each later one a
    glyph the ones before it lack (a symbol a text face has not)."""
    from matplotlib import font_manager

    known = {font.name for font in font_manager.fontManager.ttflist}
    return [face for face in serif_faces() if face in known]


def _modern() -> bool:
    """Whether matplotlib knows a Latin Modern or Computer Modern serif (its math then Computer
    Modern's, else STIX's beside a Times)."""
    return any(face in known_faces() for face in serif_faces()[:3])


def rc(scheme: Scheme = Scheme.LIGHT) -> RcParams:
    """matplotlib's settings for the look (``matplotlib.rc_context(style.rc())``)."""
    from cycler import cycler
    from matplotlib import RcParams

    ink = palette.ink(scheme)
    size = text_points()
    settings: dict[str, Any] = {
        "figure.figsize": figure_inches(),
        "figure.constrained_layout.use": True,
        "figure.facecolor": "none" if scheme is Scheme.DARK else "white",
        "axes.facecolor": "none" if scheme is Scheme.DARK else "white",
        "savefig.facecolor": "none" if scheme is Scheme.DARK else "white",
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.05,
        "savefig.dpi": 600,
        "font.family": known_faces() or ["serif"],
        "mathtext.fontset": "cm" if _modern() else "stix",
        "text.usetex": False,
        "font.size": size,
        "axes.titlesize": size,
        "axes.labelsize": size,
        "xtick.labelsize": size,
        "ytick.labelsize": size,
        "legend.fontsize": size,
        "legend.title_fontsize": size,
        "figure.titlesize": size,
        "text.color": ink,
        "axes.labelcolor": ink,
        "axes.titlecolor": ink,
        "axes.edgecolor": ink,
        "xtick.color": ink,
        "ytick.color": ink,
        "axes.linewidth": 0.5,
        "axes.grid": False,
        "axes.prop_cycle": cycler(color=[palette.series(i, scheme) for i in range(len(palette.series_hues()))]),
        "xtick.direction": "in",
        "ytick.direction": "in",
        "xtick.top": True,
        "ytick.right": True,
        "xtick.major.size": 3.0,
        "ytick.major.size": 3.0,
        "xtick.minor.size": 1.5,
        "ytick.minor.size": 1.5,
        "xtick.major.width": 0.5,
        "ytick.major.width": 0.5,
        "xtick.minor.width": 0.5,
        "ytick.minor.width": 0.5,
        "xtick.minor.visible": True,
        "ytick.minor.visible": True,
        "lines.linewidth": 1.0,
        "lines.markersize": 2.5,
        "legend.frameon": False,
        "legend.loc": "best",
        "pdf.fonttype": 42,
        "ps.fonttype": 42,
    }
    return RcParams(settings)
