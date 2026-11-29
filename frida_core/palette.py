"""The colours of every figure, layout drawing, report page and KLayout layer file: GNOME's palette
(Adwaita), in its lighter shades. A colour is a hue's shade for the page it is drawn on (``Scheme``):
on a light page (and in print) a hue's middle shade fills and draws, the next darker one edges; on a
dark page its second shade fills and draws and its lightest edges, so that a translucent fill stays
visible on black. Curves take the hues in ``series``'s order; a layout's layers take them by their
generic key (``layer``: ``OD``, ``PO``, ``CO``, ``M1``, ``V1``, ``NW``, ...), the metals in a cycle.

Ref: GNOME Human Interface Guidelines, "UI styling: colour palette" (the 45 named colours),
https://developer.gnome.org/hig/reference/palette.html.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import Enum, auto


class Scheme(Enum):
    """The page a colour is drawn on: light (print as well) or dark."""

    LIGHT = auto()
    DARK = auto()


class Hue(Enum):
    """A hue of the palette, each in five shades from its lightest (1) to its darkest (5)."""

    BLUE = auto()
    GREEN = auto()
    YELLOW = auto()
    ORANGE = auto()
    RED = auto()
    PURPLE = auto()
    BROWN = auto()
    LIGHT = auto()
    DARK = auto()

    @property
    def shades(self) -> tuple[str, str, str, str, str]:
        """The hue's five shades, lightest first."""
        match self:
            case Hue.BLUE:
                return ("#99C1F1", "#62A0EA", "#3584E4", "#1C71D8", "#1A5FB4")
            case Hue.GREEN:
                return ("#8FF0A4", "#57E389", "#33D17A", "#2EC27E", "#26A269")
            case Hue.YELLOW:
                return ("#F9F06B", "#F8E45C", "#F6D32D", "#F5C211", "#E5A50A")
            case Hue.ORANGE:
                return ("#FFBE6F", "#FFA348", "#FF7800", "#E66100", "#C64600")
            case Hue.RED:
                return ("#F66151", "#ED333B", "#E01B24", "#C01C28", "#A51D2D")
            case Hue.PURPLE:
                return ("#DC8ADD", "#C061CB", "#9141AC", "#813D9C", "#613583")
            case Hue.BROWN:
                return ("#CDAB8F", "#B5835A", "#986A44", "#865E3C", "#63452C")
            case Hue.LIGHT:
                return ("#FFFFFF", "#F6F5F4", "#DEDDDA", "#C0BFBC", "#9A9996")
            case Hue.DARK:
                return ("#77767B", "#5E5C64", "#3D3846", "#241F31", "#000000")

    def shade(self, level: int) -> str:
        """The hue's shade ``level``, 1 (lightest) to 5 (darkest)."""
        return self.shades[level - 1]


def ink(scheme: Scheme) -> str:
    """Text, axes and outlines that carry no hue."""
    return Hue.DARK.shade(4) if scheme is Scheme.LIGHT else Hue.LIGHT.shade(2)


def paper(scheme: Scheme) -> str:
    """The page behind a figure that brings its own (a file opened alone; a report takes the browser's)."""
    return Hue.LIGHT.shade(1) if scheme is Scheme.LIGHT else Hue.DARK.shade(4)


def quiet(scheme: Scheme) -> str:
    """What should recede: guide lines, the layers no role names."""
    return Hue.LIGHT.shade(5) if scheme is Scheme.LIGHT else Hue.DARK.shade(1)


def fill(hue: Hue, scheme: Scheme) -> str:
    """A hue's filling shade: its middle one on a light page, its second on a dark one; the greys the
    other way round (a dark grey on a light page)."""
    if hue is Hue.DARK:
        return Hue.DARK.shade(2) if scheme is Scheme.LIGHT else Hue.LIGHT.shade(3)
    if hue is Hue.LIGHT:
        return Hue.LIGHT.shade(4) if scheme is Scheme.LIGHT else Hue.DARK.shade(1)
    return hue.shade(3 if scheme is Scheme.LIGHT else 2)


def edge(hue: Hue, scheme: Scheme) -> str:
    """A hue's outlining shade: one darker than its fill on a light page, its lightest on a dark one."""
    if hue is Hue.DARK:
        return Hue.DARK.shade(3) if scheme is Scheme.LIGHT else Hue.LIGHT.shade(2)
    if hue is Hue.LIGHT:
        return Hue.LIGHT.shade(5) if scheme is Scheme.LIGHT else Hue.DARK.shade(1)
    return hue.shade(4 if scheme is Scheme.LIGHT else 1)


def line(hue: Hue, scheme: Scheme) -> str:
    """A hue's shade for a thin curve: its fill's, but for the two hues whose middle shade is too
    pale for a line on white (green one darker, yellow its darkest)."""
    if scheme is Scheme.LIGHT and hue is Hue.GREEN:
        return hue.shade(4)
    if scheme is Scheme.LIGHT and hue is Hue.YELLOW:
        return hue.shade(5)
    return fill(hue, scheme)


def printed(hue: Hue) -> str:
    """A hue's shade for a curve in print (a light page's)."""
    return line(hue, Scheme.LIGHT)


def series_hues() -> tuple[Hue, ...]:
    """The hues curves and bars take, in order (a ninth series takes the first again)."""
    return (Hue.BLUE, Hue.RED, Hue.GREEN, Hue.ORANGE, Hue.PURPLE, Hue.BROWN, Hue.YELLOW, Hue.DARK)


def series(index: int, scheme: Scheme) -> str:
    """The colour of the ``index``-th curve (from 0)."""
    hues = series_hues()
    return line(hues[index % len(hues)], scheme)


def guide(scheme: Scheme) -> str:
    """The grey of what guides the eye over the curves: markers, bands, decision paths."""
    return fill(Hue.DARK, scheme)


def curves(scheme: Scheme) -> tuple[str, ...]:
    """The curves' colours in order, one to each of ``series_hues``."""
    return tuple(series(index, scheme) for index in range(len(series_hues())))


def density() -> tuple[str, ...]:
    """A map's colours from its least value to its greatest (an eye's density, a capacitance, a
    current): blue through purple, red and orange to yellow, the same on a light and a dark page (a
    map is an image; an empty cell shows the page)."""
    return (Hue.BLUE.shade(4), Hue.PURPLE.shade(3), Hue.RED.shade(2), Hue.ORANGE.shade(2), Hue.YELLOW.shade(1))


class LayerGroup(Enum):
    """What a layout layer is, which decides how it is drawn: a well outlined, an implant outlined
    and hidden, the front end and the metals filled, the cuts filled densely, a pin outlined."""

    WELL = auto()
    IMPLANT = auto()
    FRONT = auto()
    CUT = auto()
    METAL = auto()
    PIN = auto()
    BOUNDARY = auto()
    OTHER = auto()


@dataclass(frozen=True)
class LayerStyle:
    """How one layer is drawn: its hue (None: the page's ink), its group, its fill's opacity over
    the page (0: outlined alone), its outline's dashes (None: solid), whether it shows at first,
    and its place in the drawing order (the wells first, each metal over the cut below it)."""

    hue: Hue | None
    group: LayerGroup
    opacity: float
    dash: tuple[float, float] | None
    visible: bool
    order: float

    def fill(self, scheme: Scheme) -> str:
        return ink(scheme) if self.hue is None else fill(self.hue, scheme)

    def edge(self, scheme: Scheme) -> str:
        return ink(scheme) if self.hue is None else edge(self.hue, scheme)


def metal_hue(level: int) -> Hue:
    """The hue of metal ``level`` (from 1): seven hues in a cycle, blue first."""
    cycle = (Hue.BLUE, Hue.PURPLE, Hue.ORANGE, Hue.YELLOW, Hue.BROWN, Hue.GREEN, Hue.RED)
    return cycle[(level - 1) % len(cycle)]


def layer(key: str) -> LayerStyle:
    """The style of a layer by its generic key (a kit's ``layout.tech.LAYERS``): ``NW`` and ``DNW``
    the wells, ``PP`` and ``NP`` the implants, ``OD`` the active area, ``PO`` the gate, ``CO`` the
    contact, ``M<n>`` a metal and ``V<n>`` the cut above it (in the hue of the metal it rises to),
    ``BND`` the boundary, ``<key>.PIN`` a layer's pin shapes; any other key a quiet outline."""
    if key.endswith(".PIN"):
        base = layer(key[: -len(".PIN")])
        return LayerStyle(base.hue, LayerGroup.PIN, 0.0, None, False, base.order + 0.5)
    metal = re.fullmatch(r"M(\d+)", key)
    if metal:
        level = int(metal[1])
        return LayerStyle(metal_hue(level), LayerGroup.METAL, 0.5, None, True, 10 + 2 * level)
    cut = re.fullmatch(r"V(\d+)", key)
    if cut:
        level = int(cut[1])
        return LayerStyle(metal_hue(level + 1), LayerGroup.CUT, 0.9, None, True, 11 + 2 * level)
    match key:
        case "DNW":
            return LayerStyle(Hue.BROWN, LayerGroup.WELL, 0.0, (6, 4), False, 0)
        case "NW":
            return LayerStyle(Hue.BROWN, LayerGroup.WELL, 0.0, (6, 4), True, 1)
        case "PP":
            return LayerStyle(Hue.ORANGE, LayerGroup.IMPLANT, 0.0, (3, 3), False, 2)
        case "NP":
            return LayerStyle(Hue.BLUE, LayerGroup.IMPLANT, 0.0, (3, 3), False, 2.1)
        case "OD":
            return LayerStyle(Hue.GREEN, LayerGroup.FRONT, 0.5, None, True, 4)
        case "PO":
            return LayerStyle(Hue.RED, LayerGroup.FRONT, 0.5, None, True, 5)
        case "CO":
            return LayerStyle(Hue.DARK, LayerGroup.CUT, 0.9, None, True, 6)
        case "BND":
            return LayerStyle(None, LayerGroup.BOUNDARY, 0.0, (5, 4), True, 99)
    return LayerStyle(Hue.LIGHT, LayerGroup.OTHER, 0.0, (2, 3), False, 3)


def css_name(key: str) -> str:
    """A layer key as a CSS identifier (``M1.PIN``: ``M1-PIN``; a board's ``P1+M1``: ``P1-M1``)."""
    return re.sub(r"[^A-Za-z0-9_-]", "-", key)


def _pair(light: str, dark: str) -> str:
    return f"light-dark({light}, {dark})"


def css(layers: tuple[str, ...] = ()) -> str:
    """The palette as CSS custom properties on ``:root``, each a ``light-dark()`` pair that follows
    the page's colour scheme: ``--ink``, ``--quiet`` and ``--guide``, ``--s1`` ... for the curves, and
    for each of ``layers`` its fill ``--<key>-f`` and edge ``--<key>-e``."""
    rows = [
        f"--ink: {_pair(ink(Scheme.LIGHT), ink(Scheme.DARK))};",
        f"--quiet: {_pair(quiet(Scheme.LIGHT), quiet(Scheme.DARK))};",
        f"--guide: {_pair(guide(Scheme.LIGHT), guide(Scheme.DARK))};",
    ]
    rows += [
        f"--s{index + 1}: {_pair(series(index, Scheme.LIGHT), series(index, Scheme.DARK))};"
        for index in range(len(series_hues()))
    ]
    for key in layers:
        style, name = layer(key), css_name(key)
        rows.append(f"--{name}-f: {_pair(style.fill(Scheme.LIGHT), style.fill(Scheme.DARK))};")
        rows.append(f"--{name}-e: {_pair(style.edge(Scheme.LIGHT), style.edge(Scheme.DARK))};")
    return ":root { color-scheme: light dark; " + " ".join(rows) + " }"
