# The core

`frida_core` is what every figure, layout drawing, table and report in FRIDA is made with: one notation for a figure, two renderers of it that agree, one palette, one report format. It knows no PDK and none of the flow (an import contract holds it to that), so another project depends on it alone.

| Module | Holds |
|---|---|
| `palette` | The colours: the GNOME palette's hues in five shades, the shade a light page, a dark page and print take, the curves' order, a layout's layers by generic key, the density map's stops, and the same as CSS variables. |
| `plot` | The figure notation: `Plot` (curves, a map, points, shapes, markers, bands, notes, a second axis) and `Figure` (panels of plots), as plain data with a JSON form. |
| `axes` | What both renderers resolve the same way: SI-scaled labels, ranges, ticks, the legend's corner, a long title's lines. |
| `svg` | A spec as SVG for a page: its colours follow the page's light or dark scheme, a point's value shows under the pointer, a hovered curve dims the others. No script. |
| `mpl`, `style` | A spec as a matplotlib figure for print (PDF, or PNG and SVG), a column wide at 8 pt, in the same frame as the SVG. |
| `table` | A table once, written as Markdown, HTML or CSV; a `pass` column coloured, or left out and the failed rows coloured. |
| `layout` | A layout's shapes (from a GDS by a layer map, or the flow's exported JSON) drawn from above and as solids, with its layers' switches and check markers. |
| `report` | A flow's report: a summary of its steps, then each step a row, tables at the left and figures at the right, a wide part under both; written as Markdown with its figures' files and as one HTML page that also prints. |
| `pick` | A list tied to the drawing beside it without script: a table's row or a netlist's line lights the part that carries its name, and a part its rows. |
| `code` | A listing told apart on a page: a SPICE netlist's statements, instances, models and parameters in the palette's colours. |
| `lyp` | A KLayout layer file restyled in the palette. |

## One figure, two renderers

A figure is a spec, data alone:

```python
from frida_core import mpl, svg
from frida_core.plot import Marker, Plot

spec = Plot("gain", "Loop gain", "Frequency (Hz)", "Gain (dB)", frequency, {"typical": gain},
            log_x=True, x_markers=[Marker(unity, "unity gain")])
page = svg.svg(spec)                 # a page's figure
mpl.render(spec, "build/gain")       # build/gain.pdf, for print
```

`axes` decides a spec's ranges, ticks, unit prefixes and legend corner once, and both renderers draw from it, so a figure reads the same on a page and in print. The frame is the scientific one: ticks inward on four sides, no grid, a frameless legend. On a page the text is the page's own; in print it is the document's serif.

## Colours

A hue is drawn in its third shade on a light page and in print, and in its second on a dark page; edges take the next shade toward the text. Curves take blue, red, green, orange, purple, brown, yellow and grey in turn. A layout's layers are coloured by their generic key (`OD`, `PO`, `M1`, `V1`, ...), a via in the hue of the metal above it, so every kit's layout looks alike; a kit's KLayout layer file is the same palette (`python tools/lyp.py`, which keeps the foundry's own colours beside it as `<kit>_foundry.lyp`).

A page follows the browser's light or dark scheme (`color-scheme: light dark`, each colour a `light-dark()` pair); it sets no font and holds no script.

## Reports

```python
from frida_core.report import Report, Status, Step, write
from frida_core.table import Table

rules = Table(["rule", "violations", "pass"], [{"rule": "M1.a", "violations": 0, "pass": True}])
report = Report("comp frida1", "ihp130 · post-layout", [Step("drc", Status.OK, "0 violations", 1.2, [rules], [])])
write(report, "build/report")        # report.md with its figures' files, report.html
```

A step's row holds its tables at the left and what it made at the right (figure specs, layout drawings, code), in the share 44 to 52 of a page at most 99rem wide; a narrow page stacks them, tables first. Every plot and layout is drawn in one box (640 wide), so all figures stand at one width from one left edge; what is too wide for a column (a schematic) goes in the step's wide part, under both across the page. A report's tables hold no `pass` column: the summary says how each step ended, and a row that did not pass is coloured.

Lists pick drawings (`pick`): a table with a `link` column (DRC's rules) and a drawing whose marks carry the same keys light each other, and a SPICE listing's instance lines and nets light the schematic's devices and wires. It works under the pointer, on a click and by the Tab key, through one generated style rule to each key (`:has()`).

The page prints from the browser (to a printer or a PDF) as an A4 sheet on its side with the same two columns.

The flow's own report of an instance is `flow.report` (`python -m flow --block B --run R --to report`, [pipeline](pipeline.md)).

## From another project

The core has its own `pyproject.toml` (`frida_core/pyproject.toml`, the distribution `frida-core`: numpy and matplotlib, KLayout only to read a GDS). A project installs it from the repository's archive at a commit:

```text
frida-core @ https://github.com/kcaisley/frida/archive/<commit>.zip#subdirectory=frida_core
```

The repository holds no kit (`pdk/<kit>` are links to repositories beside it), so none is fetched.
