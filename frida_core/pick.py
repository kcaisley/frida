"""Picking without script: something a page lists (a table's row, a netlist's line) tied to the part
of a drawing beside it that it names (a check's marks on a layout, a device in a schematic).

Both carry the name as a class: the listed thing ``pick pick-<name>``, the drawn part
``<part> <part>-<name>``. Inside one row of a report (``.row``), while a pick is under the pointer
or holds the focus (clicked, or reached by the Tab key) the drawing's other parts fade and its own
are lit; while a part is under the pointer, the picks that name it are tinted. A style sheet cannot
compare two elements' names, so there is a rule to each name (``rules``).
"""

from __future__ import annotations

from collections.abc import Iterable

from frida_core import palette


def name(key: str) -> str:
    """A key (a rule, a device, a net) as the class name both sides carry."""
    return palette.css_name(key)


def css() -> str:
    """A page's rules for the picks themselves: a pointer over them, a tint while one is under it
    or holds the focus."""
    return (
        ".pick { cursor: pointer; } "
        ".pick:is(:hover, :focus) { background: color-mix(in srgb, var(--s2) 22%, Canvas); outline: none; }\n"
    )


def rules(names: Iterable[str], part: str, lit: str, faded: float = 0.15) -> str:
    """The rules that tie picks to a drawing's parts of class ``part``: every part fades (to
    ``faded`` of itself) while any pick of the row is active, but the active pick's own, which take
    the declarations ``lit`` (a selector's tail and its declarations each:
    ``" path { stroke-width: 3; }"``; several split by a line); a part under the pointer tints its
    picks."""
    active = ":is(:hover, :focus)"
    found = list(dict.fromkeys(names))
    if not found:
        return ""
    out = [f".row:has(.pick{active}) .{part} {{ opacity: {faded:g}; }}"]
    for each in found:
        picked = f".row:has(.pick-{each}{active}) .{part}-{each}"
        out.append(f"{picked} {{ opacity: 1; }}")
        out += [f"{picked}{tail}" for tail in lit.splitlines() if tail.strip()]
        out.append(
            f".row:has(.{part}-{each}:hover) .pick-{each} {{ background: color-mix(in srgb, var(--s2) 22%, Canvas); }}"
        )
    return "\n".join(out)
