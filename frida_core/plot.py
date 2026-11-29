"""A figure's notation, backend-neutral: what a plot shows (``Plot``: its curves over a shared x, a
map under them, scattered points, outlines, notes, labelled lines and ranges, a second x axis) and
how several share a figure (``Figure``: panels in a grid). Two renderers draw the notation alike, in
one style (``frida_core.style``): ``frida_core.svg`` for a page (HTML and SVG, no script) and
``frida_core.mpl`` for print (PDF). A spec is data alone and reads back from its JSON.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class Marker:
    """A labelled line across a plot at one value of an axis, in the axis's unit: in
    ``Plot.x_markers`` at an x (the bandwidth, Nyquist, a tone), in ``Plot.y_markers`` at a y (a
    noise floor, a detection limit). Drawn dashed over the curves, its label along it at the top (an
    x's) or over it at the right (a y's)."""

    at: float
    label: str = ""  # none drawn where empty


@dataclass(frozen=True)
class Band:
    """A labelled range of x shaded behind the curves (``Plot.x_bands``: a line's bins, a decade),
    in x's unit, its label at the top."""

    low: float
    high: float
    label: str = ""


@dataclass(frozen=True)
class Heatmap:
    """A map over a plot's x and y (``Plot.heatmap``): a value in each cell of a grid (an eye's
    samples, the conversions through each code estimate at each decision, the codes at each input),
    drawn under the curves in the density colours beside its colour bar. ``x`` and ``y`` are the
    cells' edges in the axes' units, one more than the cells (as ``calc.histogram2D`` gives them);
    ``z`` a row of values for each row of cells (``z[j][i]`` the cell from ``y[j]`` to ``y[j + 1]``
    and from ``x[i]`` to ``x[i + 1]``: a 2-D histogram's counts transposed), NaN where a cell holds
    nothing (the paper shows)."""

    x: list[float]
    y: list[float]
    z: list[list[float]]
    label: str  # the colour bar's title, with its unit where it has one: "Conversions"
    log: bool = False  # the colours by decade (counts over decades): a cell at or under 0 holds nothing
    annotate: bool = False  # each cell's value written in it (a small matrix: a capacitance between each pair)
    # outlines in the axes' units, each a ring of corners (a hole a ring inside another): the map shows
    # inside them alone and its cells' values run smoothly into each other, so that it takes the
    # form of what it is a map of (a board's copper, a layout's metal) and not of its grid
    outline: list[list[tuple[float, float]]] = field(default_factory=list)

    def __post_init__(self) -> None:
        columns, rows = len(self.x) - 1, len(self.y) - 1
        if columns < 1 or rows < 1 or len(self.z) != rows or any(len(row) != columns for row in self.z):
            raise ValueError(
                f"a heatmap on {len(self.x)} x and {len(self.y)} y edges holds {rows} rows of {columns} values, "
                f"not {len(self.z)} rows of {sorted({len(row) for row in self.z})}"
            )


@dataclass(frozen=True)
class Points:
    """Points scattered over a plot's axes (``Plot.points``: a board's pins, its vias), in the axes'
    units: all in one colour (the next curve's), or each by its value in the density colours beside
    a colour bar titled ``value_label`` (a pin's voltage, a via's current)."""

    x: list[float]
    y: list[float]
    label: str = ""  # its legend entry, none where empty
    values: list[float] | None = None
    value_label: str = ""
    log: bool = False  # the values' colours by decade


@dataclass(frozen=True)
class Shape:
    """An outline over a plot (``Plot.shapes``: an eye's mask, a conductor's section), its corners in
    the axes' units, closed; dashed, or filled with the paper where it hides what lies under it."""

    x: list[float]
    y: list[float]
    label: str = ""
    filled: bool = False


@dataclass(frozen=True)
class Note:
    """A short text at a point of a plot (``Plot.notes``), in the axes' units."""

    x: float
    y: float
    text: str


@dataclass(frozen=True)
class SecondAxis:
    """A second x axis along a plot's top, linear in the first (``Plot.x2``): its value at x is
    ``scale * x + offset`` in its own unit (a reflection's distance over its time)."""

    label: str
    scale: float
    offset: float = 0.0


@dataclass
class Plot:
    """One plot, backend-neutral: each series' y over the shared x, drawn for a page
    (``frida_core.svg``) or for print (``frida_core.mpl``), each with what it marks, shades or maps
    alike. A record's plots are its condition sweeps."""

    name: str  # stable key, the same for every instance of a block
    title: str
    x_label: str  # with its unit: "Common mode (V)"
    y_label: str
    x: list[float]
    series: dict[str, list[float]]  # label -> y at each x (NaN where the point failed)
    x_log: bool = False
    y_log: bool = False
    # an extent the y axis spans at least, low and high in the series' own unit, padded as the data
    # are (a share: 0 to 1, though every point lies near 1); None: the data's alone
    y_range: tuple[float, float] | None = None
    figure: str | None = None  # an SVG under build/ shown in place of the plot (x, series empty)
    # step lines over x, each {"y": [...], "count": n}: how many records took it (the ADC's decision
    # paths), drawn weighted by their counts beside or instead of the series
    paths: list[dict[str, Any]] = field(default_factory=list)
    # each axis's ticks where its values alone do not say: "integer" (whole-number ticks, never an
    # exponent), "code" (an output code or a code estimate: as "integer", whatever the values),
    # "step" (a decision or stage index: 0 and at least every even step labelled, every step
    # ticked) or "real" (continuous, though the values are whole)
    x_ticks: str | None = None
    y_ticks: str | None = None
    # x is categories, not a quantity: x the indices 0, 1, 2, ... and these their names, the ticks
    # (each category ticked by its name, angled where they would collide; x_ticks unused)
    x_labels: list[str] | None = None
    # y is categories (a map's rows: a rate, a signal): y the indices 0, 1, 2, ..., bottom first, and
    # these their names, the ticks (a map's row j between the edges j - 0.5 and j + 0.5; y_ticks unused)
    y_labels: list[str] | None = None
    # the series are a histogram: each y the count (or share) in its bin, centred on its x and as
    # wide as x's even step (an output code; a voltage's 25 µV), drawn as a step outline without
    # markers or fill, so compared instances overlay
    histogram: bool = False
    # the legend's title, where the series are values of one quantity (the common modes)
    legend_title: str | None = None
    # labelled lines across the plot (``Marker``: at an x, a bandwidth or a tone; at a y, a floor)
    # and labelled ranges of x shaded behind the curves (``Band``: a line's bins)
    x_markers: list[Marker] = field(default_factory=list)
    y_markers: list[Marker] = field(default_factory=list)
    x_bands: list[Band] = field(default_factory=list)
    # a map over x and y (``Heatmap``: an eye, a decision-path density), x and series empty or
    # curves over it
    heatmap: Heatmap | None = None
    # the series drawn dashed (a reference beside what is measured), by their labels
    dashed: list[str] = field(default_factory=list)
    # points scattered over the axes, outlines and short texts on them
    points: list[Points] = field(default_factory=list)
    shapes: list[Shape] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)
    # a second x axis along the top, linear in the first
    x2: SecondAxis | None = None
    # x and y to one scale (a board's map in mm: a square stays square)
    equal: bool = False

    def to_json(self) -> dict[str, Any]:
        """The spec as a record keeps it (``dataclasses.asdict``, NaN as it is: the writers make it
        null), each of its optional parts only where it has any."""
        spec = asdict(self)
        for name in (
            "y_range",
            "y_labels",
            "x_markers",
            "y_markers",
            "x_bands",
            "heatmap",
            "dashed",
            "points",
            "shapes",
            "notes",
            "x2",
            "equal",
        ):
            if not spec[name]:
                del spec[name]
        if spec.get("heatmap") and not spec["heatmap"]["annotate"]:
            del spec["heatmap"]["annotate"]
        return spec

    @classmethod
    def from_json(cls, spec: Mapping[str, Any]) -> Plot:
        """A spec from its JSON (``to_json``: a record's detail), its y range, markers, bands, map,
        points, outlines, notes and second axis their types again (a null, where a point failed or
        a cell is empty, stays None; a missing key its default)."""
        given = dict(spec)
        heatmap = given.pop("heatmap", None)
        y_range = given.pop("y_range", None)
        x2 = given.pop("x2", None)
        typed = ("x_markers", "y_markers", "x_bands", "points", "shapes", "notes")
        return cls(
            **{name: value for name, value in given.items() if name not in typed},
            y_range=(float(y_range[0]), float(y_range[1])) if y_range else None,
            x_markers=[Marker(**marker) for marker in given.get("x_markers", ())],
            y_markers=[Marker(**marker) for marker in given.get("y_markers", ())],
            x_bands=[Band(**band) for band in given.get("x_bands", ())],
            heatmap=Heatmap(**heatmap) if heatmap else None,
            points=[Points(**points) for points in given.get("points", ())],
            shapes=[Shape(**shape) for shape in given.get("shapes", ())],
            notes=[Note(**note) for note in given.get("notes", ())],
            x2=SecondAxis(**x2) if x2 else None,
        )


@dataclass
class Figure:
    """Several plots as one figure's panels, in a grid ``columns`` wide, row by row (one column: one
    above another, as a waveform's aggressors over its victim): sharing x (one x axis under the last
    row, every panel over one range) or y (one y axis at the first column) where they are the same
    quantity. Its title stands over the panels, each panel's own over it."""

    name: str
    title: str
    panels: list[Plot]
    columns: int = 1
    share_x: bool = False
    share_y: bool = False

    def to_json(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "panels": [panel.to_json() for panel in self.panels],
            "columns": self.columns,
            "share_x": self.share_x,
            "share_y": self.share_y,
        }

    @classmethod
    def from_json(cls, spec: Mapping[str, Any]) -> Figure:
        return cls(
            name=spec["name"],
            title=spec["title"],
            panels=[Plot.from_json(panel) for panel in spec["panels"]],
            columns=spec.get("columns", 1),
            share_x=spec.get("share_x", False),
            share_y=spec.get("share_y", False),
        )


def read(spec: Mapping[str, Any]) -> Plot | Figure:
    """A plot or a figure of panels from its JSON, whichever it is."""
    return Figure.from_json(spec) if "panels" in spec else Plot.from_json(spec)
