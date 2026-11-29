"""The viewer's colours are the palette's (``frida_core.palette``): its curves on a light page and
on a dark one, its layout layers by their generic key."""

import json
import re
from pathlib import Path

from frida_core import palette
from frida_core.palette import Scheme

SCRIPTS = Path(__file__).parent / "static/js"


def _constant(script: str, name: str, opening: str) -> str:
    """The text of ``const <name> = ...;`` in ``script``, from its opening bracket to its closing one."""
    closing = {"[": "]", "{": "}"}[opening]
    found = re.search(rf"const {name} = (\{opening}.*?\{closing});", (SCRIPTS / script).read_text(), re.DOTALL)
    assert found, f"{script}: {name}"
    return re.sub(r",(\s*[\]}])", r"\1", found.group(1))


def _same(found: list[str], expected: tuple[str, ...]) -> bool:
    return [colour.upper() for colour in found] == [colour.upper() for colour in expected]


def test_the_viewers_curves_are_the_palettes_on_each_page() -> None:
    """store.js's COLORS are the palette's curves on a light page, in its order; paper.js's tone()
    turns each into the same curve's colour on a dark page."""
    colours = json.loads(_constant("store.js", "COLORS", "["))
    tones = json.loads(_constant("paper.js", "DARK_TONES", "{"))
    assert _same(colours, palette.curves(Scheme.LIGHT))
    assert _same([tones[colour] for colour in colours], palette.curves(Scheme.DARK))


def test_the_viewers_layers_are_the_palettes_by_key() -> None:
    """layers.js names each layer's hue, a hue its filling shade on a light page and on a dark one:
    the palette's for the wells, the implants, the front end and the contact, and for the metals
    its cycle (a via's hue the metal's above it: ``METALS[n % METALS.length]``); the boundary the
    page's ink."""
    script = (SCRIPTS / "layers.js").read_text()
    hues = {
        name: (light, dark)
        for name, light, dark in re.findall(r'^\s+(\w+): \["(#\w{6})", "(#\w{6})"\],$', script, re.MULTILINE)
    }
    named = dict(re.findall(r'^\s+(\w+): \{ color: "(\w+)",', script, re.MULTILINE))
    metals = json.loads(_constant("layers.js", "METALS", "["))

    def shades(key: str) -> tuple[str, ...]:
        style = palette.layer(key)
        return (style.fill(Scheme.LIGHT), style.fill(Scheme.DARK))

    for key in ("DNW", "NW", "PP", "NP", "OD", "PO", "CO"):
        assert _same(list(hues[named[key]]), shades(key)), key
    assert named["BND"] == "ink" and palette.layer("BND").hue is None
    for level in range(1, 2 * len(metals) + 1):
        assert _same(list(hues[metals[(level - 1) % len(metals)]]), shades(f"M{level}")), level
        assert _same(list(hues[metals[level % len(metals)]]), shades(f"V{level}")), level
    assert "METALS[n % METALS.length]" in script
    # a layer no role names: the palette's quiet outline
    assert _same(list(hues["quiet"]), shades("no_such_layer"))
