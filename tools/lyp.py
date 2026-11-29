"""Each kit's KLayout layer file in the palette.

    python tools/lyp.py                  # every kit checked out under pdk/
    python tools/lyp.py ihp130 gf180     # these kits

A kit keeps two layer files in ``pdk/<kit>/klayout/``: ``<kit>_foundry.lyp``, the foundry's own
colours and fill patterns as they came, and ``<kit>.lyp``, the one its technology file names and
KLayout opens: its layers in the palette's colours (``frida_core.lyp.restyled`` by the kit's
generic layers, ``pdk.<kit>.layout.tech.LAYERS``), so that every kit's layout shows a layer in the
colour a report's page draws it in and layouts of different kits compare at a glance. This
restyles the second where it is (its layers' order, names and which of them show are kept), and
writes it from the first where a kit has that alone; written again it does not change.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))  # the checkout's core, run as a script from anywhere

from frida_core import lyp


def layers_of(kit: Path) -> dict[str, tuple[int, int] | None]:
    """A kit's generic layers (its ``layout/tech.py``'s ``LAYERS``, the file read on its own)."""
    spec = importlib.util.spec_from_file_location(f"{kit.name}_tech", kit / "layout" / "tech.py")
    if spec is None or spec.loader is None:
        raise SystemExit(f"{kit.name}: no layout/tech.py")
    tech = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tech)
    return {key: (number[0], number[1]) if number else None for key, number in tech.LAYERS.items()}


def restyle(kit: Path) -> str:
    """One kit's layer file in the palette: its own file restyled where it has one, else written
    from its foundry's; what was done, in a line."""
    styled = kit / "klayout" / f"{kit.name}.lyp"
    foundry = styled.with_name(f"{kit.name}_foundry.lyp")
    source = styled if styled.is_file() else foundry
    if not source.is_file():
        return f"{kit.name}: no klayout/{styled.name}, and no {foundry.name} to write it from"
    text = lyp.restyled(source.read_text(), layers_of(kit))
    if styled.is_file() and styled.read_text() == text:
        return f"{kit.name}: {styled.name} as it was"
    styled.write_text(text)
    return f"{kit.name}: {styled.name} written" + (f" from {foundry.name}" if source is foundry else "")


def main(names: list[str], pdk: Path = ROOT / "pdk") -> int:
    kits = [pdk / name for name in names] or sorted(path.parent.parent for path in pdk.glob("*/layout/tech.py"))
    if not kits:
        print(f"no kit under {pdk}")
        return 1
    for kit in kits:
        print(restyle(kit))
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
