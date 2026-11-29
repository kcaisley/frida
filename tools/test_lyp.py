"""A kit's palette layer file from its foundry's (``tools/lyp.py``), on a made-up kit."""

from __future__ import annotations

import importlib.util
from pathlib import Path

from frida_core.palette import Hue

_spec = importlib.util.spec_from_file_location("frida_lyp", Path(__file__).with_name("lyp.py"))
assert _spec is not None and _spec.loader is not None
frida_lyp = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(frida_lyp)


def a_kit(pdk: Path) -> Path:
    """A kit of two layers: a metal the generic map names, and one it does not."""
    kit = pdk / "toy"
    (kit / "layout").mkdir(parents=True)
    (kit / "klayout").mkdir()
    (kit / "layout" / "tech.py").write_text('LAYERS = {"M1": (8, 0), "NP": None}\n')
    block = "  <properties>\n    <frame-color>#ff0000</frame-color>\n    <fill-color>#ff0000</fill-color>\n"
    block += "    <dither-pattern>I9</dither-pattern>\n    <name>{name}</name>\n    <source>{source}</source>\n  </properties>\n"
    text = (
        "<layer-properties>\n"
        + block.format(name="Metal1", source="8/0@1")
        + block.format(name="Other", source="99/0@1")
    )
    (kit / "klayout" / "toy_foundry.lyp").write_text(text + "</layer-properties>\n")
    return kit


def test_a_kits_file_takes_the_palette_once_and_keeps_its_foundrys(tmp_path: Path, capsys) -> None:
    kit = a_kit(tmp_path)
    foundry = kit / "klayout" / "toy_foundry.lyp"
    assert frida_lyp.layers_of(kit) == {"M1": (8, 0), "NP": None}
    # a kit with its foundry's file alone: its own written from it
    assert frida_lyp.restyle(kit) == "toy: toy.lyp written from toy_foundry.lyp"
    styled = (kit / "klayout" / "toy.lyp").read_text()
    assert f"<fill-color>{Hue.BLUE.shade(3).lower()}</fill-color>" in styled and "<name>Other</name>" in styled
    assert "#ff0000" not in styled and "#ff0000" in foundry.read_text()
    assert frida_lyp.restyle(kit) == "toy: toy.lyp as it was"
    # a kit's own file is restyled where it is: what it names its layers is kept, not the foundry's
    (kit / "klayout" / "toy.lyp").write_text(foundry.read_text().replace("<name>Metal1</name>", "<name>M1 own</name>"))
    assert frida_lyp.restyle(kit) == "toy: toy.lyp written"
    assert "<name>M1 own</name>" in (kit / "klayout" / "toy.lyp").read_text()
    assert "#ff0000" not in (kit / "klayout" / "toy.lyp").read_text()
    # every kit under a folder by default; a kit with neither file says so
    (tmp_path / "bare" / "layout").mkdir(parents=True)
    (tmp_path / "bare" / "layout" / "tech.py").write_text("LAYERS = {}\n")
    assert frida_lyp.main([], tmp_path) == 0
    said = capsys.readouterr().out.splitlines()
    assert said == ["bare: no klayout/bare.lyp, and no bare_foundry.lyp to write it from", "toy: toy.lyp as it was"]
