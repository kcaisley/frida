"""A KLayout layer-properties file (``.lyp``) in the palette's colours, so that every kit's layout
opens in KLayout with the layers a page draws them in (``frida_core.palette.layer``) and layouts
of different kits compare at a glance. A kit keeps its foundry's file beside it; this restyles a
copy (``restyled``): the file's layers, names, order, visibility and everything else stay as they
are, only each layer's colours and fill pattern change.

    text = restyled(foundry_lyp_text, {"OD": (1, 0), "PO": (5, 0), "M1": (8, 0), ...})
"""

from __future__ import annotations

import re
from collections.abc import Mapping

from frida_core import palette
from frida_core.palette import LayerGroup, Scheme


def pattern(group: LayerGroup) -> str:
    """A layer group's KLayout fill pattern: the wells, pins and boundary hollow (``I1``), the
    implants dotted (``I3``), what conducts solid (``I0``)."""
    match group:
        case LayerGroup.FRONT | LayerGroup.METAL | LayerGroup.CUT:
            return "I0"
        case LayerGroup.IMPLANT:
            return "I3"
    return "I1"


def _set(block: str, tag: str, value: str) -> str:
    """A properties block with one of its tags set (added before its end where it has none)."""
    found = re.search(rf"<{tag}>[^<]*</{tag}>|<{tag}/>", block)
    if found:
        return block[: found.start()] + f"<{tag}>{value}</{tag}>" + block[found.end() :]
    return block.replace("</properties>", f" <{tag}>{value}</{tag}>\n  </properties>")


def restyled(text: str, layers: Mapping[str, tuple[int, int] | None]) -> str:
    """A ``.lyp`` file's text with each layer in the palette: a layer the map names (a generic key
    to its layer and datatype) in its key's colour and its group's pattern; another purpose of such
    a layer (the same layer number: its pins, its labels) in the key's colour, hollow; every other
    layer a quiet hollow outline. The colours are the light page's: its middle shades show on
    KLayout's black and on a white background alike."""
    exact = {tuple(number): key for key, number in layers.items() if number}
    by_layer: dict[int, str] = {}
    for key, number in layers.items():
        if number and not key.endswith(".PIN"):
            by_layer.setdefault(number[0], key)

    def styled(match: re.Match[str]) -> str:
        block = match.group(0)
        source = re.search(r"<source>[^<]*?(\d+)/(\d+)[^<]*</source>", block)
        if source is None:
            return block
        number = (int(source[1]), int(source[2]))
        key = exact.get(number)
        if key is not None:
            style = palette.layer(key)
            colour, fill = style.fill(Scheme.LIGHT), pattern(style.group)
        elif number[0] in by_layer:
            colour, fill = palette.layer(by_layer[number[0]]).fill(Scheme.LIGHT), "I1"
        else:
            colour, fill = palette.quiet(Scheme.LIGHT), "I1"
        for tag, value in (("frame-color", colour.lower()), ("fill-color", colour.lower()), ("dither-pattern", fill)):
            block = _set(block, tag, value)
        return block

    # a leaf block: one that holds no other (a group's members are styled, the group's own line left)
    return re.sub(r"<properties>(?:(?!<properties>).)*?</properties>", styled, text, flags=re.DOTALL)
