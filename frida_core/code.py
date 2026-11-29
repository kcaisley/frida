"""A listing on a page with its parts told apart: a SPICE or CDL netlist's comments, statements,
instance names, models and parameters each in a colour of the palette (as an editor's syntax
highlighting, made here: a page holds no script), and each instance's line and each net a pick
(``frida_core.pick``) where the drawing beside it names it (a schematic's devices and wires).
"""

from __future__ import annotations

import re
from collections.abc import Collection
from enum import Enum, auto
from html import escape

from frida_core import pick


class Language(Enum):
    """What a listing is written in, which decides how its text is told apart."""

    PLAIN = auto()
    SPICE = auto()


def css() -> str:
    """A page's rules for a listing's parts: comments quiet and slanted, statements, instances,
    models, parameter names and values each in a curve's colour."""
    return (
        "pre code .c { color: var(--quiet); font-style: italic; } pre code .k { color: var(--s5); } "
        "pre code .i { color: var(--s1); } pre code .m { color: var(--s3); } "
        "pre code .p { color: var(--s4); } pre code .v { color: var(--s6); }\n"
    )


def device_key(name: str) -> str:
    """An instance's key among a drawing's parts: its name, whatever its case (SPICE tells none)."""
    return name.lower()


def net_key(net: str) -> str:
    """A net's key among a drawing's parts (apart from the devices': a net may share a name)."""
    return f"net:{net.lower()}"


_NUMBER = re.compile(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:e[-+]?\d+)?[a-z]*$", re.IGNORECASE)
_TWO_PINS = "rcl"  # a resistor, capacitor or inductor: two nets, then its value or model


def _span(kind: str, text: str) -> str:
    return f'<span class="{kind}">{escape(text)}</span>'


def _net(text: str, picks: Collection[str]) -> str:
    key = net_key(text)
    return f'<span class="pick pick-{pick.name(key)}">{escape(text)}</span>' if key in picks else escape(text)


def _words(line: str) -> list[str]:
    """A line as its words and the blanks between them, in order (joined: the line again)."""
    return re.findall(r"\s+|\S+", line)


def _parameter(word: str) -> str:
    name, _, value = word.partition("=")
    return f"{_span('p', name)}={_span('v', value)}"


def _statement(words: list[str], picks: Collection[str]) -> str:
    """A dot statement: its keyword; a subcircuit's name as a cell and its ports as nets."""
    out, seen = [], 0
    subckt = words[0].lower() == ".subckt"
    for word in words:
        if word.isspace():
            out.append(word)
            continue
        seen += 1
        if seen == 1:
            out.append(_span("k", word))
        elif "=" in word:
            out.append(_parameter(word))
        elif subckt and seen == 2:
            out.append(_span("m", word))
        elif subckt:
            out.append(_net(word, picks))
        else:
            out.append(escape(word))
    return "".join(out)


def _instance(words: list[str], picks: Collection[str]) -> str:
    """An instance's line: its name, its nets (each a pick where the drawing has the net), its model
    or cell (the last word that is no parameter; a two-pin element's third), its parameters. The
    whole line a pick where the drawing has the instance."""
    named = [index for index, word in enumerate(words) if not word.isspace()]
    name = words[named[0]]
    plain = [index for index in named[1:] if "=" not in words[index] and words[index] != "/"]
    two = name[0].lower() in _TWO_PINS
    nets = set(plain[:2] if two else plain[:-1])
    out = []
    for index, word in enumerate(words):
        if word.isspace():
            out.append(word)
        elif index == named[0]:
            out.append(_span("i", word))
        elif "=" in word:
            out.append(_parameter(word))
        elif index in nets:
            out.append(_net(word, picks))
        elif index in plain:
            out.append(_span("v" if _NUMBER.match(word) else "m", word))
        else:
            out.append(escape(word))
    text = "".join(out)
    key = device_key(name)
    return f'<span class="pick pick-{pick.name(key)}" tabindex="0">{text}</span>' if key in picks else text


def spice(text: str, picks: Collection[str] = ()) -> str:
    """A SPICE or CDL netlist as the inside of a ``<pre><code>``: a comment line (``*``) and a
    comment after ``$`` or ``;`` quiet, a dot statement's keyword, an instance's name, model and
    parameters coloured, a continuation line (``+``) its parameters. ``picks``: the keys the drawing
    beside it has (a device by ``device_key``, a net by ``net_key``)."""
    lines = []
    for line in text.splitlines():
        body, mark, comment = line, "", ""
        found = re.search(r"(?<=\s)[$;]", line)
        if found and not line.lstrip().startswith("*"):
            body, mark, comment = line[: found.start()], line[found.start()], line[found.start() + 1 :]
        words = _words(body)
        first = next((word for word in words if not word.isspace()), "")
        if not first:
            shown = escape(body)
        elif first.startswith("*"):
            shown = _span("c", body)
        elif first.startswith("."):
            shown = _statement(words, picks)
        elif first.startswith("+"):
            shown = "".join(
                word if word.isspace() else _parameter(word) if "=" in word and word != "+" else escape(word)
                for word in words
            )
        else:
            shown = _instance(words, picks)
        lines.append(shown + (_span("c", mark + comment) if mark else ""))
    return "\n".join(lines) + ("\n" if text.endswith("\n") else "")


def listing(text: str, language: Language = Language.PLAIN, picks: Collection[str] = ()) -> str:
    """A listing as a page's ``<pre><code>``."""
    body = spice(text, picks) if language is Language.SPICE else escape(text)
    return f"<pre><code>{body}</code></pre>"
