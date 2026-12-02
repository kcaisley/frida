"""The thesis's 3-D scenes: chapter 1's sensor and readout arrangements, each a section through
the middle of two pixels of a real layout (seen nearly square on, with a little depth), with what
the layouts do not draw (silicon, oxide, passivation, bumps, redistribution, through-silicon vias),
and the FRIDA-1 test board; built with the drawing folder's sections (flow/visual/section.py) and
rendered by Blender (flow/visual/section_blender.py) into docs/thesis/figures/stack_<scene>.png,
and the sections also as .glb for the web page.

    uv run python docs/thesis/drawings/render_stackup.py [SCENE ...]

The layout pieces are small clips of other chips' layouts (clip_layout.py), kept with their layer
roles outside the repository, in ``FRIDA_STACKUPS`` (default the main checkout's build/stackups):
``<piece>.gds`` and ``layers.toml``, a table per piece mapping our generic roles to that piece's
GDS layer and datatype (a piece from one of our kits takes most from the kit's own map). This
file holds the thesis's own part: the scenes, where their pieces are and the layers of their
roles, the board, and Blender and KiCad as tools/check.py installs them. Nothing of any foundry's
process is written here: the silicon's depths and the metal stack's height are round sizes after
published cross-sections (wells some 1.5 µm, a 30 µm epitaxial layer, some 10 µm of metal and 8 µm
of passivation, 30 µm bumps), the metals spread evenly over that height.
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
import sys
import tomllib
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[2]
sys.path.insert(0, str(ROOT / "tools"))
sys.path.append(str(ROOT))  # the kits (pdk/) and the flow of the checkout, unless PYTHONPATH names others
import check

from flow.visual import section
from flow.visual.section import (
    ALUMINIUM,
    BEOL,
    BUMP,
    DRAWN,
    LOW_P,
    METAL_LOOK,
    OXIDE,
    P_SUBSTRATE,
    PASSIVATION,
    PASSIVATION_THICKNESS,
    SECTION_CAMERA,
    SOLDER,
    UBM,
    VIA_LOOK,
    busiest_cut,
    centre,
    etch_stops,
    nominal_stack,
    section_part,
    section_stack,
    shapes,
    slabs,
)

STACKUPS = Path(os.environ.get("FRIDA_STACKUPS") or Path(check.TOOLS).parent / "stackups")
FIGURES = HERE.parent / "figures"
SITE = ("klayout==0.30.13", "pyyaml==6.0.3")  # Blender's own Python lacks them
LF150_TOP = 2.4  # LFoundry LF150's top metal against its others (the ratio of their published pitches)


def piece(name: str, roles: tuple[str, ...], kit: str | None = None) -> tuple[str, dict[str, list[int]]]:
    """A clipped piece's GDS and the layers of the roles named: from the kit's own map where the
    piece is in one of ours (``kit``), else or besides from the piece's table in layers.toml."""

    import importlib

    table = dict(importlib.import_module(f"pdk.{kit}.layout.tech").LAYERS) if kit else {}
    table.update(tomllib.loads((STACKUPS / "layers.toml").read_text()).get(name, {}))
    layers = {role: list(table[role]) for role in roles if table.get(role)}
    return str(STACKUPS / f"{name}.gds"), layers


def role_piece(
    name: str,
    kit: str | None,
    sources: tuple[str, ...],
    derived: dict[str, str],
    box: list[float],
    keep: tuple[str, ...],
) -> tuple[str, dict[str, list[int]]]:
    """A section's area of a clipped piece with only the roles it draws (section.role_piece), its
    roles' layers from the kit's map and layers.toml (``piece``), written beside the pieces in
    roles/."""

    gds, numbers = piece(name, sources, kit=kit)
    return section.role_piece(name, gds, numbers, sources, derived, box, keep, STACKUPS / "roles")


def mono_pixel() -> dict:
    """Monolithic, readout in each pixel: two of TJ-Monopix2's 33 µm pixels cut through their
    collection electrodes: the p-wells and n-wells of the electronics over the deep p-well, the
    low-dose n-layer with its gaps at the pixel edges, inside the 30 µm epitaxial layer, on the
    substrate (the chip thinned to 50 µm)."""

    sources = (
        "NW",
        "DPW",
        "NLAYER",
        "OD",
        "NP",
        "PP",
        "PO",
        "CO",
        *(f"M{n}" for n in range(1, 7)),
        *(f"V{n}" for n in range(1, 6)),
    )
    gds, numbers = piece("tjmonopix2_2x2", sources, kit="tower180")
    pixels = sorted((centre(box) for box in shapes(gds, numbers["NLAYER"])), key=lambda c: (round(c[1]), c[0]))
    middle = pixels[len(pixels) // 2]
    row = sorted((c for c in pixels if abs(c[1] - middle[1]) < 1), key=lambda c: abs(c[0] - middle[0]))
    a, b = sorted(row[:2])
    pitch, depth = b[0] - a[0], 12.0  # the slab behind the cut
    crop = [a[0] - pitch / 2, a[1] - depth, b[0] + pitch / 2, a[1]]
    keep = (
        "NPLUS",
        "PPLUS",
        "NW",
        "PW",
        "DPW",
        "NLAYER",
        "PO",
        "CO",
        *(f"M{n}" for n in range(1, 7)),
        *(f"V{n}" for n in range(1, 6)),
    )
    derived = {"NPLUS": "OD & NP", "PPLUS": "OD & PP", "PW": "DPW - NW"}
    roles_gds, layers = role_piece(
        "tjmonopix2_2x2", "tower180", sources, derived, [crop[0] - 1, crop[1] - 1, crop[2] + 1, crop[3] + 1], keep
    )
    depths = {
        "NPLUS": (0, -0.3),
        "PPLUS": (0, -0.3),
        "NW": (0, -1.5),
        "PW": (0, -1.5),
        "DPW": (-1.5, -3.0),
        "NLAYER": (-3.0, -8.0),
    }
    stack = section_stack(list(keep), depths)
    beol = max(layer["z"] + layer["height"] for layer in stack)
    x, y = (crop[0] - a[0], crop[2] - a[0]), (crop[1] - a[1], 0.0)
    spans = [
        (-50.0, -30.0, P_SUBSTRATE),
        (-30.0, 0.0, LOW_P),
        (0.0, beol, OXIDE),
        (beol, beol + PASSIVATION_THICKNESS, PASSIVATION),
    ]
    return {
        "camera": {"azimuth": 78, **SECTION_CAMERA},
        **DRAWN,
        "parts": [
            section_part("chip", roles_gds, layers, stack, crop, [a[0], a[1]], ("y1", "x1"), z=0.0),
            *slabs(x, y, spans),
            *etch_stops(stack, x, y),
        ],
    }


def mono_edge() -> dict:
    """Monolithic, readout at the matrix edge: a 3T test matrix's first column cut along its
    length, its last pixel and the column readout at the matrix's edge: each pixel's electronics in
    p-wells and n-wells over a deep p-well, inside the very deep n-well that collects the charge,
    in the high-resistivity substrate (the chip thinned to 50 µm)."""

    sources = ("NW", "PW", "DNW", "OD", "NP", "PP", "PO", "CO", "M1", "V1", "M2", "V2", "M3", "V3", "M4", "MIM")
    pitch, x0, row = 76.04, 848.18, 1774.9  # the matrix's pitch, first column and bottom row
    depth = 12.0
    keep = ("NPLUS", "PPLUS", "NW", "PW", "DPW", "DNW", "PO", "CO", "M1", "V1", "M2", "V2", "M3", "V3", "M4", "MIM")
    derived = {"NPLUS": "OD & NP", "PPLUS": "OD & PP", "DPW": "PW & DNW"}
    column = [x0 - depth - 1, 1679.0, x0 + pitch + 1, row + pitch + 1]
    roles_gds, layers = role_piece("lf3t_edge", None, sources, derived, column, keep)
    # the cut down the column where it crosses the most metal, still through both pixels'
    # collection wells (the very deep n-well, most of each pixel's width)
    wells = [box for box in shapes(roles_gds, layers["DNW"]) if box[1] >= row - 1 and box[2] - box[0] > pitch / 2]
    left, right = max(box[0] for box in wells) + 2.0, min(box[2] for box in wells) - 2.0
    candidates = [left + 0.5 * k for k in range(int((right - left) / 0.5) + 1)]
    busy = ("M1", "V1", "M2", "V2", "M3", "V3", "M4", "CO", "PO", "MIM")
    cut = busiest_cut(roles_gds, layers, busy, "x", candidates, (1680.0, row + pitch))
    crop = [cut - depth, 1680.0, cut, row + pitch]
    depths = {
        "NPLUS": (0, -0.3),
        "PPLUS": (0, -0.3),
        "NW": (0, -1.5),
        "PW": (0, -1.5),
        "DPW": (-1.5, -3.0),
        "DNW": (-1.5, -7.0),
    }
    stack = section_stack(list(keep), depths, top_ratio=LF150_TOP)
    beol = max(layer["z"] + layer["height"] for layer in stack)
    x, y = (-depth, 0.0), (0.0, crop[3] - crop[1])
    return {
        "camera": {"azimuth": 12, **SECTION_CAMERA},
        **DRAWN,
        "parts": [
            section_part("chip", roles_gds, layers, stack, crop, [cut, crop[1]], ("x1", "y1"), z=0.0),
            *slabs(x, y, [(-50.0, 0.0, LOW_P), (0.0, beol, OXIDE), (beol, beol + PASSIVATION_THICKNESS, PASSIVATION)]),
            *etch_stops(stack, x, y, proud=("x1", "y1")),
        ],
    }


def hybrid_pixel() -> dict:
    """Hybrid, readout in each pixel: two of ITkPix-V1's 50 µm pixels cut through their bump
    pads, a passive CMOS sensor's pixels flipped onto them through 30 µm solder bumps, each in
    tapered openings of the two passivations lined with the metal under the bump (the chip
    and the sensor thinned to 50 µm)."""

    chip_sources = (
        "NW",
        "DNW",
        "OD",
        "NP",
        "PP",
        "PO",
        "CO",
        *(f"M{n}" for n in range(1, 10)),
        *(f"V{n}" for n in range(1, 9)),
        "AP",
        "BUMP",
    )
    gds, numbers = piece("itkpix_core", chip_sources, kit="tsmc65")
    bumps = sorted((centre(box) for box in shapes(gds, numbers["BUMP"])), key=lambda c: (round(c[1]), c[0]))
    middle = bumps[len(bumps) // 2]
    row = sorted((c for c in bumps if abs(c[1] - middle[1]) < 1), key=lambda c: abs(c[0] - middle[0]))
    a, b = sorted(row[:2])
    pitch, depth = b[0] - a[0], 16.0
    crop = [a[0] - pitch / 2, a[1] - depth, b[0] + pitch / 2, a[1]]
    keep = (
        "NPLUS",
        "PPLUS",
        "NW",
        "DNW",
        "PO",
        "CO",
        *(f"M{n}" for n in range(1, 10)),
        *(f"V{n}" for n in range(1, 9)),
        "PAD",
    )
    derived = {"NPLUS": "OD & NP", "PPLUS": "OD & PP", "PAD": "AP | AP"}
    chip_gds, chip_layers = role_piece(
        "itkpix_core", "tsmc65", chip_sources, derived, [crop[0] - 1, crop[1] - 1, crop[2] + 1, crop[3] + 1], keep
    )
    chip_stack = section_stack(
        list(keep), {"NPLUS": (0, -0.25), "PPLUS": (0, -0.25), "NW": (0, -1.2), "DNW": (-1.2, -2.2)}
    )
    beol = max(layer["z"] + layer["height"] for layer in chip_stack if layer["name"] != "PAD")
    pad_top = beol + 1.5
    chip_face = beol + PASSIVATION_THICKNESS
    gap = 12.0  # between the two passivations
    sensor_face = chip_face + gap + PASSIVATION_THICKNESS  # the sensor's top metal, face down

    sensor_sources = ("NW", "PW", "OD", "NP", "PP", "PO", "CO", "M1", "V1", "M2", "V2", "M3")
    s_centre = (1600.0, 1600.0)  # a sensor pixel's centre (its bump pad), over the first bump
    s_crop = [
        s_centre[0] - pitch / 2,
        s_centre[1],
        s_centre[0] + 1.5 * pitch,
        s_centre[1] + depth,
    ]  # flipped: y turns over
    s_keep = ("NPLUS", "PPLUS", "NW", "PW", "PO", "CO", "M1", "V1", "M2", "V2", "M3")
    s_derived = {"NPLUS": "OD & NP", "PPLUS": "OD & PP"}
    sensor_gds, sensor_layers = role_piece(
        "lf_sensor_array",
        None,
        sensor_sources,
        s_derived,
        [s_crop[0] - 1, s_crop[1] - 1, s_crop[2] + 1, s_crop[3] + 1],
        s_keep,
    )
    sensor_stack = section_stack(
        list(s_keep), {"NPLUS": (0, -0.3), "PPLUS": (0, -0.3), "NW": (0, -2.5), "PW": (0, -1.5)}, top_ratio=LF150_TOP
    )
    s_beol = max(layer["z"] + layer["height"] for layer in sensor_stack)
    surface = sensor_face + s_beol  # the sensor's silicon surface, its bulk above
    x, y = (crop[0] - a[0], crop[2] - a[0]), (-depth, 0.0)
    narrow, wide = 9.0, 13.0  # the openings' radii at the pad and at the passivation's face
    chip_openings = [{"centre": [p[0] - a[0], 0.0], "radius": narrow, "top_radius": wide} for p in (a, b)]
    sensor_openings = [{"centre": [p[0] - a[0], 0.0], "radius": wide, "top_radius": narrow} for p in (a, b)]
    parts = [
        section_part("chip", chip_gds, chip_layers, chip_stack, crop, [a[0], a[1]], ("y1", "x1"), z=0.0),
        *slabs(x, y, [(-50.0, 0.0, P_SUBSTRATE), (0.0, beol, OXIDE)], "chip"),
        {
            "kind": "box",
            "name": "chip_passivation",
            "min": [x[0], y[0], beol],
            "max": [x[1], y[1], chip_face],
            "material": PASSIVATION,
            "holes": chip_openings,
        },
        *etch_stops(chip_stack, x, y),
        section_part(
            "sensor",
            sensor_gds,
            sensor_layers,
            sensor_stack,
            s_crop,
            list(s_centre),
            ("y0", "x1"),
            z=surface,
            flip=True,
        ),
        *slabs(x, y, [(sensor_face, surface, OXIDE), (surface, surface + 50.0, LOW_P)], "sensor"),
        {
            "kind": "box",
            "name": "sensor_passivation",
            "min": [x[0], y[0], sensor_face - PASSIVATION_THICKNESS],
            "max": [x[1], y[1], sensor_face],
            "material": PASSIVATION,
            "holes": sensor_openings,
        },
        *etch_stops(sensor_stack, x, y, z=surface, flip=True),
    ]
    section = {"axis": "y", "at": 0.08}  # proud of the slabs at the cut, so the sections show
    neck = {"axis": "y", "at": 0.07}  # the solder in the openings, just behind the bump's section
    liner = {"axis": "y", "at": 0.09}  # the liners in front of both
    for n, p in enumerate((a, b)):
        cx = p[0] - a[0]
        parts += [
            # each opening lined with the metal under the bump, the solder filling it and swelling between
            {
                "kind": "frustum",
                "name": f"liner_chip{n}",
                "centre": [cx, 0.0],
                "z": [pad_top - 0.6, chip_face],
                "radius": [narrow, wide],
                "shell": 0.7,
                "material": UBM,
                "cut": liner,
            },
            {
                "kind": "frustum",
                "name": f"liner_sensor{n}",
                "centre": [cx, 0.0],
                "z": [sensor_face - PASSIVATION_THICKNESS, sensor_face + 0.6],
                "radius": [wide, narrow],
                "shell": 0.7,
                "material": UBM,
                "cut": liner,
            },
            {
                "kind": "frustum",
                "name": f"neck_chip{n}",
                "centre": [cx, 0.0],
                "z": [pad_top, chip_face + 0.5],
                "radius": [narrow - 0.7, wide - 0.6],
                "material": SOLDER,
                "cut": neck,
            },
            {
                "kind": "frustum",
                "name": f"neck_sensor{n}",
                "centre": [cx, 0.0],
                "z": [sensor_face - PASSIVATION_THICKNESS - 0.5, sensor_face],
                "radius": [wide - 0.6, narrow - 0.7],
                "material": SOLDER,
                "cut": neck,
            },
            {
                "kind": "bump",
                "name": f"bump{n}",
                "centre": [cx, 0.0, (chip_face + sensor_face - PASSIVATION_THICKNESS) / 2],
                "radius": BUMP / 2,
                "height": gap + 6.0,
                "material": SOLDER,
                "cut": section,
            },
        ]
    return {"camera": {"azimuth": 78, **SECTION_CAMERA}, **DRAWN, "parts": parts}


def hybrid_super() -> dict:
    """Hybrid, readout grouped (a sketch after CoRDIA's superpixel, Marras et al. 2024): a section
    along one row of four sensor pixels (the passive sensor's, flipped) and their bumps, each
    bump's signal carried sideways in the readout chip's metal stack, on a level of its own, to
    the row's front ends packed beside one shared ADC (FRIDA-1's, from its layout, cut through
    its middle) and a through-silicon via (both chips thinned to 50 µm)."""

    pitch, depth, width = 50.0, 16.0, 200.0
    bumps = [25.0 + pitch * k for k in range(4)]
    x, y = (0.0, width), (-depth, 0.0)
    adc_box = [419.91, 443.53, 480.41, 478.0]  # half of an ADC of FRIDA-1's, cut through its middle
    adc_sources = ("OD", "NP", "PP", "NW", "PO", "CO", *(f"M{n}" for n in range(1, 8)), *(f"V{n}" for n in range(1, 7)))
    adc_keep = ("NPLUS", "PPLUS", "NW", "PO", "CO", *(f"M{n}" for n in range(1, 8)), *(f"V{n}" for n in range(1, 7)))
    adc_crop = [adc_box[0], adc_box[3] - depth, adc_box[2], adc_box[3]]
    adc_gds, adc_layers = role_piece_die(
        adc_sources,
        {"NPLUS": "OD & NP", "PPLUS": "OD & PP"},
        [adc_box[0] - 1, adc_box[1] - 1, adc_box[2] + 1, adc_box[3] + 1],
        adc_keep,
    )
    adc_stack = section_stack(list(adc_keep), {"NPLUS": (0, -0.25), "PPLUS": (0, -0.25), "NW": (0, -1.2)})
    adc_top = max(layer["z"] + layer["height"] for layer in adc_stack)
    beol = BEOL
    chip_face = beol + PASSIVATION_THICKNESS
    pad_top = beol + 1.5
    gap = 12.0
    sensor_face = chip_face + gap + PASSIVATION_THICKNESS
    proud = 0.06  # the drawn blocks' sections a hair in front of the oxide's

    def block(name: str, x0: float, x1: float, z0: float, z1: float, look: dict, ahead: float = 0.0) -> dict:
        return {
            "kind": "box",
            "name": name,
            "min": [x0, -depth + 0.5, z0],
            "max": [x1, proud + ahead, z1],
            "material": look,
        }

    fe_top = 0.45 * adc_top
    front_ends = [(110.0 + 21.0 * k, 110.0 + 21.0 * k + 18.0) for k in range(4)]  # the row's four, packed
    narrow, wide = 9.0, 13.0
    parts = [
        {
            "kind": "box",
            "name": "substrate",
            "min": [x[0], y[0], -50.0],
            "max": [x[1], y[1], 0.0],
            "material": P_SUBSTRATE,
        },
        {"kind": "box", "name": "oxide", "min": [x[0], y[0], 0.0], "max": [x[1], y[1], beol], "material": OXIDE},
        {
            "kind": "box",
            "name": "chip_passivation",
            "min": [x[0], y[0], beol],
            "max": [x[1], y[1], chip_face],
            "material": PASSIVATION,
            "holes": [{"centre": [bx, 0.0], "radius": narrow, "top_radius": wide} for bx in bumps],
        },
        section_part(
            "adc", adc_gds, adc_layers, adc_stack, adc_crop, [adc_box[0], adc_box[3]], ("y1",), z=0.0, at=[12.0, 0.0]
        ),
        block("cds", 80.0, 100.0, 0.0, fe_top, {"color": "#EBCB8B", "roughness": 0.8}),
        *(
            block(f"fe{k}", x0, x1, 0.0, fe_top, {"color": "#5E81AC", "roughness": 0.8})
            for k, (x0, x1) in enumerate(front_ends)
        ),
        {
            "kind": "cylinder",
            "name": "tsv",
            "centre": [195.5, 0.0],
            "z": [-50.0, fe_top],
            "radius": 3.0,
            "material": METAL_LOOK,
            "cut": {"axis": "y", "at": 0.07},
        },
        *etch_stops(section_stack([f"M{n}" for n in range(1, 8)], {}), x, y),
    ]
    # each bump's line: down from its pad to a level of its own, sideways, down to its front end
    # the farthest bump's line the lowest, so no line's drop or rise crosses another's run
    levels = [beol - 1.2 - 1.9 * (3 - k) for k in range(4)]
    for k, (bx, (f0, f1)) in enumerate(zip(bumps, front_ends)):
        fx, z = (f0 + f1) / 2, levels[k]
        x0, x1 = min(bx, fx) - 1.0, max(bx, fx) + 1.0
        parts += [
            block(f"pad{k}", bx - narrow, bx + narrow, beol - 0.6, pad_top, METAL_LOOK, 0.02),
            block(f"drop{k}", bx - 1.0, bx + 1.0, z, beol - 0.6, VIA_LOOK, 0.01),
            block(f"run{k}", x0, x1, z, z + 1.0, METAL_LOOK),
            block(f"rise{k}", fx - 1.0, fx + 1.0, fe_top, z, VIA_LOOK, 0.01),
        ]
    sensor_sources = ("NW", "PW", "OD", "NP", "PP", "PO", "CO", "M1", "V1", "M2", "V2", "M3")
    s_keep = ("NPLUS", "PPLUS", "NW", "PW", "PO", "CO", "M1", "V1", "M2", "V2", "M3")
    s_centre = (1600.0, 1600.0)  # a sensor pixel's centre over the first bump
    s_crop = [s_centre[0] - 25.0, s_centre[1], s_centre[0] + 175.0, s_centre[1] + depth]  # flipped: y turns over
    sensor_gds, sensor_layers = role_piece(
        "lf_sensor_array",
        None,
        sensor_sources,
        {"NPLUS": "OD & NP", "PPLUS": "OD & PP"},
        [s_crop[0] - 1, s_crop[1] - 1, s_crop[2] + 1, s_crop[3] + 1],
        s_keep,
    )
    sensor_stack = section_stack(
        list(s_keep), {"NPLUS": (0, -0.3), "PPLUS": (0, -0.3), "NW": (0, -2.5), "PW": (0, -1.5)}, top_ratio=LF150_TOP
    )
    s_beol = max(layer["z"] + layer["height"] for layer in sensor_stack)
    surface = sensor_face + s_beol
    parts += [
        section_part(
            "sensor",
            sensor_gds,
            sensor_layers,
            sensor_stack,
            s_crop,
            list(s_centre),
            ("y0", "x1"),
            z=surface,
            flip=True,
            at=[25.0, 0.0],
        ),
        *slabs(x, y, [(sensor_face, surface, OXIDE), (surface, surface + 50.0, LOW_P)], "sensor"),
        {
            "kind": "box",
            "name": "sensor_passivation",
            "min": [x[0], y[0], sensor_face - PASSIVATION_THICKNESS],
            "max": [x[1], y[1], sensor_face],
            "material": PASSIVATION,
            "holes": [{"centre": [bx, 0.0], "radius": wide, "top_radius": narrow} for bx in bumps],
        },
        *etch_stops(sensor_stack, x, y, z=surface, flip=True),
    ]
    section = {"axis": "y", "at": 0.08}
    neck = {"axis": "y", "at": 0.07}
    liner = {"axis": "y", "at": 0.09}
    for n, bx in enumerate(bumps):
        parts += [
            {
                "kind": "frustum",
                "name": f"liner_chip{n}",
                "centre": [bx, 0.0],
                "z": [pad_top - 0.6, chip_face],
                "radius": [narrow, wide],
                "shell": 0.7,
                "material": UBM,
                "cut": liner,
            },
            {
                "kind": "frustum",
                "name": f"liner_sensor{n}",
                "centre": [bx, 0.0],
                "z": [sensor_face - PASSIVATION_THICKNESS, sensor_face + 0.6],
                "radius": [wide, narrow],
                "shell": 0.7,
                "material": UBM,
                "cut": liner,
            },
            {
                "kind": "frustum",
                "name": f"neck_chip{n}",
                "centre": [bx, 0.0],
                "z": [pad_top, chip_face + 0.5],
                "radius": [narrow - 0.7, wide - 0.6],
                "material": SOLDER,
                "cut": neck,
            },
            {
                "kind": "frustum",
                "name": f"neck_sensor{n}",
                "centre": [bx, 0.0],
                "z": [sensor_face - PASSIVATION_THICKNESS - 0.5, sensor_face],
                "radius": [wide - 0.6, narrow - 0.7],
                "material": SOLDER,
                "cut": neck,
            },
            {
                "kind": "bump",
                "name": f"bump{n}",
                "centre": [bx, 0.0, (chip_face + sensor_face - PASSIVATION_THICKNESS) / 2],
                "radius": BUMP / 2,
                "height": gap + 6.0,
                "material": SOLDER,
                "cut": section,
            },
        ]
    return {"camera": {"azimuth": 78, **SECTION_CAMERA}, **DRAWN, "parts": parts}


def role_piece_die(
    sources: tuple[str, ...], derived: dict[str, str], box: list[float], keep: tuple[str, ...]
) -> tuple[str, dict[str, list[int]]]:
    """role_piece for FRIDA-1's own layout (the chip GDS beside the stack-up pieces)."""

    target = STACKUPS / "frida-1.gds"
    if not target.exists() or target.stat().st_mtime < DIE.stat().st_mtime:
        shutil.copy(DIE, target)
    return role_piece("frida-1", "tsmc65", sources, derived, box, keep)


# ------------------------------------------------------------------------------ the test board

PCB = ROOT / "design" / "pcb" / "frida-scc-1.1.kicad_pcb"
DIE = Path(check.TOOLS).parent / "frida-1.gds"  # the chip's layout, built in the main checkout
BOARD_STYLES = {  # the mask a little translucent, so the copper under it shows as lighter lines
    "mask": {"color": "#1E4A2C", "roughness": 0.5, "coat": 0.0, "alpha": 0.8},
    "laminate": {"color": "#2F3524", "roughness": 0.75},
    "copper": {"color": "#B98A52", "metallic": 0.5, "roughness": 0.45},
    "pads": {"color": "#E6B85C", "metallic": 1.0, "roughness": 0.25},
    "silkscreen": {"color": "#ECEFF4", "roughness": 0.6},
}
COPPER_TOP = 1.55  # mm: the bare pads' surface in kicad-cli's export (its mask sheet at 1.56)
EPOXY = 0.02  # the die attach under the die
DIE_TOP = COPPER_TOP + EPOXY + 0.25  # the die a nominal 0.25 mm thick


def kicad_cli() -> str:
    """kicad-cli from the pinned KiCad AppImage, unpacked on first use (no FUSE needed)."""

    root = check.install("kicad")
    if not (root / "AppDir").exists():
        image = next(root.glob("kicad-*.AppImage"))
        subprocess.run([str(image), "--appimage-extract"], cwd=root, check=True, capture_output=True)
    return str(root / "AppDir" / "bin" / "kicad-cli")


def board_glb() -> Path:
    """The board with its parts as GLB (kicad-cli), exported again when the board changes."""

    out = STACKUPS / "frida-scc-1.1.glb"
    sources = [PCB, *(PCB.parent / "frida.pretty").iterdir()]  # the board and its parts' models
    if not out.exists() or out.stat().st_mtime < max(path.stat().st_mtime for path in sources):
        # a copy whose zones are filled afresh (a saved board keeps its last fill, maybe stale),
        # beside the project's libraries so the footprints find their 3-D models
        work = STACKUPS / "board"
        work.mkdir(parents=True, exist_ok=True)
        for name in (PCB.name, PCB.with_suffix(".kicad_pro").name, "fp-lib-table", "sym-lib-table"):
            shutil.copy(PCB.parent / name, work / name)
        library = work / "frida.pretty"
        if not library.exists():
            library.symlink_to(PCB.parent / "frida.pretty")
        board = work / PCB.name
        subprocess.run(
            [kicad_cli(), "pcb", "drc", "--refill-zones", "--save-board", "-o", str(work / "drc.rpt"), str(board)],
            check=True,
            capture_output=True,
        )
        subprocess.run(
            [
                kicad_cli(),
                "pcb",
                "export",
                "glb",
                "--force",
                "--subst-models",
                "--include-tracks",
                "--include-pads",
                "--include-zones",
                "--include-silkscreen",
                "--include-soldermask",
                "-o",
                str(out),
                str(board),
            ],
            check=True,
            capture_output=True,
        )
    return out


def footprint_pads(reference: str) -> dict[str, tuple[float, float]]:
    """A footprint's pads on the board (mm, KiCad's axes: y down), from the .kicad_pcb."""

    import re

    text = PCB.read_text()
    start = text.index(f'(property "Reference" "{reference}"')
    start = text.rindex("(footprint", 0, start)
    depth, end = 0, start
    for end in range(start, len(text)):
        depth += {"(": 1, ")": -1}.get(text[end], 0)
        if depth == 0:
            break
    block = text[start : end + 1]
    at = re.search(r"\n\t\t\(at ([-\d.]+) ([-\d.]+)(?: ([-\d.]+))?\)", block)
    x0, y0, rotation = float(at.group(1)), float(at.group(2)), float(at.group(3) or 0)
    if rotation:
        raise SystemExit(f"{reference} is rotated: not handled")
    pads = {}
    for match in re.finditer(r'\(pad "(\w+)" smd \w+\s*\(at ([-\d.]+) ([-\d.]+)', block):
        pads[match.group(1)] = (x0 + float(match.group(2)), y0 + float(match.group(3)))
    return pads


def die_pads() -> list[tuple[float, float]]:
    """FRIDA-1's bond pads (µm from the die's centre, the layout's axes), in the order the board
    numbers its pads: down the left side, along the bottom, up the right side, back along the top."""

    import importlib

    import klayout.db as kdb

    tech = importlib.import_module("pdk.tsmc65.layout.tech")
    layout = kdb.Layout()
    layout.read(str(DIE))
    top = layout.cell("frida_top")
    region = kdb.Region(top.begin_shapes_rec(layout.find_layer(*tech.LAYERS["AP"]))).merged()
    pads = []
    for polygon in region.each():
        box = polygon.bbox().to_dtype(layout.dbu)
        if 80 < max(box.width(), box.height()) < 100 and 50 < min(box.width(), box.height()) < 70:
            pads.append((box.center().x, box.center().y))
    size = top.dbbox()
    inner = (size.left + 150, size.right - 150)
    left = sorted((p for p in pads if p[0] < inner[0]), key=lambda p: -p[1])
    bottom = sorted((p for p in pads if p[1] < size.bottom + 150 and inner[0] <= p[0] <= inner[1]), key=lambda p: p[0])
    right = sorted((p for p in pads if p[0] > inner[1]), key=lambda p: p[1])
    top_row = sorted((p for p in pads if p[1] > size.top - 150 and inner[0] <= p[0] <= inner[1]), key=lambda p: -p[0])
    ordered = left + bottom + right + top_row
    if len(ordered) != 28:
        raise SystemExit(f"expected 28 bond pads, found {len(ordered)}")
    centre = size.center()
    return [(x - centre.x, y - centre.y) for x, y in ordered]


def board_parts() -> list[dict]:
    """The board (kicad-cli), the FRIDA-1 die on U3's paddle (its top metals and pad openings
    from its layout) and its 28 aluminium wedge bonds, die pad n to board pad n (scene in mm)."""

    import importlib

    tech = importlib.import_module("pdk.tsmc65.layout.tech")
    pads = footprint_pads("U3")
    cx, cy = pads["29"][0], -pads["29"][1]  # the paddle, in Blender's axes (y up)
    roles = {role: list(tech.LAYERS[role]) for role in ("M8", "V8", "M9")}
    roles["PAD"] = list(tech.LAYERS["AP"])
    layers = nominal_stack(roles, 1e-3 * 4)  # µm to mm, the thin stack thickened four times
    surface = max(layer["z"] + layer["height"] for layer in layers)
    for layer in layers:
        layer["z"] -= surface  # the stack's top at the die's surface
    parts = [
        {"kind": "glb", "path": str(board_glb()), "scale": 1000.0, "styles": BOARD_STYLES},
        {
            "kind": "box",
            "name": "epoxy",
            "min": [cx - 0.54, cy - 0.54, COPPER_TOP],
            "max": [cx + 0.54, cy + 0.54, COPPER_TOP + EPOXY],
            "material": {"color": "#C8CCD2", "metallic": 0.4, "roughness": 0.6},
        },
        {
            "kind": "box",
            "name": "die",
            "min": [cx - 0.5, cy - 0.5, COPPER_TOP + EPOXY],
            "max": [cx + 0.5, cy + 0.5, DIE_TOP - 0.004],
            "material": {"color": "#3B4252", "roughness": 0.45},
        },
        {
            "kind": "layout",
            "name": "die",
            "gds": str(DIE),
            "cell": "frida_top",
            "unit": 1e-3,
            "crop": [0, 0, 1.0, 1.0],
            "origin": [0.5, 0.5],
            "at": [cx, cy],
            "z": DIE_TOP,
            "layers": layers,
        },
    ]
    radius = 0.0125  # 25 µm aluminium wire, wedge bonded at both ends
    for n, (dx, dy) in enumerate(die_pads(), start=1):
        bx, by = pads[str(n)][0], -pads[str(n)][1]
        sx, sy = cx + dx / 1000, cy + dy / 1000
        length = math.hypot(bx - sx, by - sy)
        ux, uy = (bx - sx) / length, (by - sy) / length
        top, pad = DIE_TOP + radius, COPPER_TOP + radius

        def along(d: float, z: float, sx: float = sx, sy: float = sy, ux: float = ux, uy: float = uy) -> list[float]:
            return [sx + ux * d, sy + uy * d, z]

        points = [
            along(-0.03, top),
            along(0.02, top),
            along(0.07, top + 0.16),  # off the die's wedge, up
            along(0.35 * length, top + 0.30),  # the loop
            along(length - 0.24, pad + 0.07),
            along(length - 0.09, pad + 0.004),  # down, shallow
            along(length - 0.03, pad - 0.002),
            along(length + 0.01, pad - 0.004),  # along the foot
        ]
        parts.append({"kind": "wire", "name": f"bond{n}", "points": points, "radius": radius, "material": ALUMINIUM})
        angle = math.degrees(math.atan2(uy, ux))
        parts.append(
            {
                "kind": "wedge",
                "name": f"foot{n}",
                "centre": along(length - 0.02, COPPER_TOP + 0.007),
                "angle": angle,
                "size": [0.09, 0.038, 0.014],
                "material": ALUMINIUM,
            }
        )
        parts.append(
            {
                "kind": "wedge",
                "name": f"heel{n}",
                "centre": along(-0.005, DIE_TOP + 0.006),
                "angle": angle,
                "size": [0.065, 0.034, 0.012],
                "material": ALUMINIUM,
            }
        )
    return parts


def board() -> dict:
    """The FRIDA-1 test board."""

    return {"camera": {"azimuth": -62, "elevation": 40}, "parts": board_parts(), "glb": None}


def board_die() -> dict:
    """FRIDA-1 bonded on the test board, close up."""

    pads = footprint_pads("U3")
    cx, cy = pads["29"][0], -pads["29"][1]
    return {
        "camera": {"azimuth": -62, "elevation": 42, "target": [cx, cy, DIE_TOP], "span": 6.0},
        "parts": board_parts(),
        "glb": None,
    }


def board_top() -> dict:
    """The board from above, around FRIDA-1 and the clock pairs feeding it."""

    pads = footprint_pads("U3")
    cx, cy = pads["29"][0], -pads["29"][1]
    return {
        "camera": {"azimuth": -90, "elevation": 89.5, "target": [cx, cy - 10, DIE_TOP], "span": 34.0},
        "parts": board_parts(),
        "glb": None,
    }


SCENES = {
    "mono_pixel": mono_pixel,
    "mono_edge": mono_edge,
    "hybrid_pixel": hybrid_pixel,
    "hybrid_super": hybrid_super,
    "board": board,
    "board_die": board_die,
    "board_top": board_top,
}


# ------------------------------------------------------------------------------------- render


def blender() -> tuple[str, list[str]]:
    """Blender's binary and the paths its Python needs: the BlenderGDS add-on and, installed on
    first use beside the tools, klayout and PyYAML for Blender's Python."""

    root = check.install("blender")
    addon = check.install("blendergds")
    version = (
        subprocess.run(
            [
                str(root / "blender"),
                "-b",
                "--factory-startup",
                "--python-expr",
                "import sys; print('PY', sys.version_info[0], sys.version_info[1])",
            ],
            capture_output=True,
            text=True,
            check=True,
        )
        .stdout.split("PY ")[1]
        .split()[:2]
    )
    site = Path(check.TOOLS) / f"blender-site-py{''.join(version)}"
    if not site.exists():
        subprocess.run(
            [
                "uv",
                "pip",
                "install",
                "-q",
                "--target",
                str(site),
                "--python-version",
                ".".join(version),
                "--python-platform",
                "x86_64-manylinux_2_28",
                *SITE,
            ],
            check=True,
        )
    return str(root / "blender"), [str(site), str(addon)]


def render(name: str, size: tuple[int, int] = (1600, 1200), samples: int = 96) -> Path:
    """A scene rendered by Blender (section.render) into docs/thesis/figures/stack_<name>.png."""

    exe, sys_path = blender()
    spec = SCENES[name]()
    FIGURES.mkdir(exist_ok=True)
    try:
        return section.render(spec, FIGURES / f"stack_{name}.png", exe, sys_path, size, samples)
    except RuntimeError as error:
        raise SystemExit(f"{name}: Blender failed") from error


THESIS = ("mono_pixel", "mono_edge", "hybrid_pixel", "hybrid_super", "board", "board_die")


def main() -> None:
    for name in sys.argv[1:] or THESIS:
        print(render(name))


if __name__ == "__main__":
    main()
