# Test boards

The FRIDA single-chip card (SCC): the board the FRIDA-1 die is bonded to, driven by a BDAQ53.

| Version | Files | What it is |
| --- | --- | --- |
| 1.0 | `frida-scc-1.0.kicad_{pro,sch,pcb}` | The board as fabricated (2026-03) |
| 1.1 | `frida-scc-1.1.kicad_{pro,sch,pcb}` | 1.0 corrected; not fabricated |
| 2.0 | `frida-scc-2.0/` | The rework, written in Zener (see its README) |

What 1.1 changes against 1.0:

- Q1 (BSS84, SOT-23) turned and rewired to its pins (gate AMP_PD_EXT, source VDD_BDAQ, drain AMP_PD_N); on
  1.0 its footprint followed a drain-gate-source symbol. R31 and R32 moved and the tracks around Q1 rerouted.
- The VIN tracks reach JP1 and JP2 (on 1.0 KiCad finds both short of the jumper pads).
- Silkscreen: J13's VS_N pin labelled VS- (was VS+), J11's AMP_PD_N row labelled AMP_PD_N (was OCM), and the
  board label SCC v1.1.
- C6 100 nF (was 51 pF).

1.0 is in KiCad 9's file format, 1.1 in KiCad 10's. Both share `frida.pretty` and `frida.kicad_sym` (the parts
they drew themselves, with 3-D models) through the library tables beside them. 2.0's components take their 3-D models from `frida.pretty` too.

Other files:

- `freeroute.py`: autorouting with FreeRouting, for 2.0.
- `kicad-python`: KiCad's Python for the pcb tool, for 2.0.
- `input_structure.txt`: the resistor divider on perfboard that makes an input voltage from the supply rails.
