"""Build the thesis from its Markdown chapters with pandoc: a web edition (one plain HTML page: no
script, its plots SVG, its equations MathML, the browser's own fonts and its light or dark scheme)
and a PDF (LuaLaTeX, the ubonn-thesis package), into docs/thesis/_build.

    uv run python docs/thesis/build.py              # figures, HTML and PDF
    uv run python docs/thesis/build.py html         # the web edition only
    uv run python docs/thesis/build.py html --embed # with the images inside the page, to share it

The chapters (CHAPTERS, in order) are pandoc Markdown with pandoc-crossref's labels ({#fig:x},
@eq:x, ...): the thesis.lua filter turns the thesis's own figure kinds into figures, pandoc-crossref
numbers sections, figures, tables and equations (thesis.yaml configures it), and citeproc the
citations. pandoc and pandoc-crossref are the versions pinned in pyproject.toml, fetched on first
use by tools/check.py. figures.py draws each plot for both editions first (an SVG and a PDF, from
one description in the plot folder's notation; ``FRIDA_DATA`` names the checkout whose run records it
reads), and each Inkscape drawing in drawings/ goes into the page as SVG and into the PDF through
rsvg-convert (or Inkscape).
"""

from __future__ import annotations

import argparse
import base64
import datetime
import math
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import figures

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "tools"))
import check  # the repo's one fetcher of pinned binaries: pandoc, pandoc-crossref

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
BUILD = HERE / "_build"
CHAPTERS = [
    "01_applications.md",
    "02_adcs.md",
    "03_design.md",
    "04_frida1.md",
    "05_frida1_measurements.md",
    "06_frida2.md",
    "07_conclusions.md",
]
COMMON = [
    "--from=markdown+fenced_divs+bracketed_spans+raw_attribute+superscript",
    "--metadata-file=thesis.yaml",
    f"--metadata=date:{datetime.date.today():%-d %B %Y}",
    "--lua-filter=thesis.lua",  # the thesis's figure kinds, before pandoc-crossref numbers them
    "--filter=pandoc-crossref",  # numbering and cross-references (thesis.yaml configures it)
    "--citeproc",
    "--lua-filter=section-refs.lua",
    "--bibliography=references.bib",
    "--csl=ieee.csl",
]


def pandoc(*args: str) -> None:
    """The pinned pandoc (pyproject.toml's [tool.pandoc.install]), with pandoc-crossref beside it on
    PATH, both installed on first use."""
    env = check.tool_path("pandoc", "pandoc-crossref")
    subprocess.run(["pandoc", *COMMON, *args, *CHAPTERS], cwd=HERE, check=True, env=env)


def drawing_pdfs() -> None:
    """Each Inkscape drawing as the PDF the LaTeX edition includes (figures/<name>.pdf)."""
    figures.OUT.mkdir(exist_ok=True)
    for svg in sorted((HERE / "drawings").glob("*.svg")):
        pdf = figures.OUT / f"{svg.stem}.pdf"
        if pdf.exists() and pdf.stat().st_mtime >= svg.stat().st_mtime:
            continue
        if shutil.which("rsvg-convert"):
            subprocess.run(["rsvg-convert", "--format=pdf", f"--output={pdf}", str(svg)], check=True)
        else:
            subprocess.run(["inkscape", str(svg), f"--export-filename={pdf}"], check=True)


FRIDA1_GDS = "build/adc/e2e_adc_fab/tsmc65/frida1_1layer_radix17/layout/frida1_1layer_radix17.gds"
FRIDA1_CHIP_GDS = "build/frida-1.gds"
FRIDA1_RENDERS = (
    "layout_frida1_channel=@4",
    "layout_frida1_comp=comp",
    "layout_frida1_samp=sampswitch",
    "layout_frida1_capdriver=capdriver",
    "layout_frida1_caparray=caparray_1layer_radix17",
    "layout_frida1_digital=adc_digital@3",
)
FRIDA1_RENDERS_3D = (
    "layout3d_frida1_channel=",
    "layout3d_frida1_comp=comp",
    "layout3d_frida1_samp=sampswitch",
    "layout3d_frida1_capdriver=capdriver",
    "layout3d_frida1_caparray=caparray_1layer_radix17",
)
FRIDA1_CHIP_RENDERS = ("layout_frida1_top=frida_top",)


def layout_sources() -> list[tuple[Path, tuple[str, ...], tuple[str, ...]]]:
    """Each GDS with its flat and isometric renders: FRIDA-1's channel and chip, and the generated
    layouts of FRIDA-1's instances in the grids (the record's own GDS, its top cell)."""
    root = figures.build_dir().parent
    sources = [
        (root / FRIDA1_GDS, FRIDA1_RENDERS, FRIDA1_RENDERS_3D),
        (root / FRIDA1_CHIP_GDS, FRIDA1_CHIP_RENDERS, ()),
    ]
    for block, run, pdk, label, *_ in (*figures.RECORD_FIGURES, figures.ADC_RECORD):
        folder = figures._record(block, run, pdk, label).parent / "layout"
        gds = sorted(g for g in folder.rglob("*.gds") if g.stem in (g.parent.name, "adc_blocks"))
        if gds:
            sources.append((gds[0], (f"layout_gen_{block}=",), (f"layout3d_gen_{block}=",)))
    return sources


def layout_renders() -> None:
    """The layouts in the viewer's style (drawings/render_layout.py, render_layout3d.py), where
    their GDS and the kit's layer map are present (a checkout whose pdk/ links reach the kits);
    kept once made."""
    root = figures.build_dir().parent
    for gds, flat, iso in layout_sources():
        if not gds.exists():
            continue
        for script, items in (("render_layout.py", flat), ("render_layout3d.py", iso)):
            if not items or (figures.OUT / f"{items[0].partition('=')[0]}.png").exists():
                continue
            command = [sys.executable, str(HERE / "drawings" / script), str(gds), "tsmc65", str(figures.OUT), *items]
            if subprocess.run(command, cwd=root, check=False).returncode:
                print(f"build: {gds.name}'s renders need the kit's layer map (and Chromium); left out")


def stackup_renders() -> None:
    """The 3-D scenes (drawings/render_stackup.py: chapter 1's arrangements, the test board),
    where their layout pieces and kits are present (the main checkout, build/stackups); kept once
    made."""
    root = figures.build_dir().parent
    sys.path.insert(0, str(HERE / "drawings"))
    import render_stackup

    for name in render_stackup.THESIS:
        if (figures.OUT / f"stack_{name}.png").exists():
            continue
        command = [sys.executable, str(HERE / "drawings" / "render_stackup.py"), name]
        if subprocess.run(command, cwd=root, check=False).returncode:
            print(f"build: the {name} scene needs its layout pieces and kits; left out")


def tex_env(*trees: Path) -> dict[str, str]:
    """The environment LuaLaTeX runs in: a TeX Live's bin directory first on PATH where
    TEXLIVE_BIN names one (a recent one, which ubonn-thesis needs, e.g. a user install under
    tools/), and on TEXINPUTS the given trees, then the pinned pgf and CircuiTikZ (pyproject.toml,
    fetched by tools/check.py), then the TeX Live's own."""
    texlive = Path(os.environ.get("TEXLIVE_BIN", "/usr/local/texlive/2026/bin/x86_64-linux"))
    path = f"{texlive}:{os.environ['PATH']}" if texlive.is_dir() else os.environ["PATH"]
    pinned = [check.install(tool) / "tex" for tool in ("pgf", "circuitikz")]
    inputs = ":".join(f"{tree}//" for tree in (*trees, *pinned))
    return dict(os.environ, PATH=path, TEXINPUTS=f".:{inputs}:")


def tikz_drawings() -> None:
    """Each TikZ drawing (drawings/*.tex, built from thesis-drawings.sty) as figures/<name>.pdf
    for the PDF and figures/<name>.svg for the page."""
    work = BUILD / "tikz"
    work.mkdir(parents=True, exist_ok=True)
    env = tex_env(HERE / "drawings")
    for tex in sorted((HERE / "drawings").glob("*.tex")):
        if tex.stem == "drawing-preamble":
            continue
        pdf, svg = figures.OUT / f"{tex.stem}.pdf", figures.OUT / f"{tex.stem}.svg"
        sources = [tex, HERE / "drawings" / "drawing-preamble.tex", HERE / "drawings" / "thesis-drawings.sty"]
        if svg.exists() and svg.stat().st_mtime >= max(s.stat().st_mtime for s in sources):
            continue
        subprocess.run(
            ["lualatex", "-interaction=nonstopmode", "-halt-on-error", f"-output-directory={work}", str(tex)],
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
        )
        shutil.copyfile(work / f"{tex.stem}.pdf", pdf)
        subprocess.run(["pdftocairo", "-svg", str(pdf), str(svg)], check=True)


def hidden_layers_dropped(svg: str) -> str:
    """An Inkscape drawing without its hidden layers (display:none), which a page need not carry."""
    while match := re.search(r'<g\b[^>]*inkscape:groupmode="layer"[^>]*display:none[^>]*>', svg):
        depth = 0
        for tag in re.finditer(r"<g\b|</g>", svg[match.start() :]):
            depth += 1 if tag.group(0) == "<g" else -1
            if depth == 0:
                svg = svg[: match.start()] + svg[match.start() + tag.end() :]
                break
    return svg


def inline_svg(name: str) -> str:
    """A drawing's SVG for inline use in the page: Inkscape's editor state dropped, its text left
    to the page's font (the face a drawing names is not the reader's), its ids prefixed so that
    drawings on one page cannot collide, and its size left to the page."""
    source = HERE / "drawings" / f"{name}.svg"
    svg = (source if source.exists() else figures.OUT / f"{name}.svg").read_text()
    svg = re.sub(r"<\?xml[^>]*\?>|<!--.*?-->", "", svg, flags=re.DOTALL)
    svg = re.sub(
        r"<sodipodi:namedview\b.*?(/>|</sodipodi:namedview>)|<metadata\b.*?</metadata>", "", svg, flags=re.DOTALL
    )
    svg = re.sub(r"(?:-inkscape-font-specification|font-family):[^;\"}<]*;?", "", svg)
    svg = hidden_layers_dropped(svg)
    svg = re.sub(r'\bid="([^"]+)"', rf'id="{name}-\1"', svg)
    svg = re.sub(r"url\(#([^)]+)\)", rf"url(#{name}-\1)", svg)
    svg = re.sub(r'((?:xlink:)?href)="#([^"]+)"', rf'\1="#{name}-\2"', svg)
    head_end = svg.index(">", svg.index("<svg")) + 1
    head = svg[svg.index("<svg") : head_end]
    # a TikZ drawing (figures/, its width in pt) at its own size, so that every drawing's lines are
    # equally thick, narrowed only to fit; an Inkscape drawing as wide as the page
    width = re.search(r'\swidth="([\d.]+)pt"', head)
    style = f' style="max-width:{width.group(1)}pt"' if width and not source.exists() else ""
    head = re.sub(r'\s(width|height)="[^"]*"', "", head)
    head = head.replace("<svg", f'<svg class="drawing-svg" role="img"{style}', 1)
    return head + svg[head_end:]


EMBED_MAX_BYTES = 300_000  # an image larger than this is downsampled for a shared page


def web_image(path: Path, embed: bool) -> str:
    """An existing image as the page shows it: a PDF rasterized (the PDF edition takes the PDF
    itself), linked from _build, or inside the page (downsampled when large) to share it."""
    raster = BUILD / "raster"
    raster.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        print(f"build: no {path} (a render the kit makes); left out of the page")
        return ""
    if path.suffix == ".pdf":
        png = raster / f"{path.stem}.png"
        if not png.exists() or png.stat().st_mtime < path.stat().st_mtime:
            subprocess.run(
                ["pdftocairo", "-png", "-r", "110", "-singlefile", str(path), str(png.with_suffix(""))], check=True
            )
        path = png
    if not embed:
        return os.path.relpath(path, BUILD)
    data = path.read_bytes()
    kind = "jpeg" if path.suffix.lower() in (".jpg", ".jpeg") else "png"
    if len(data) > EMBED_MAX_BYTES:
        import matplotlib.image as mpimg

        image = mpimg.imread(path)
        step = math.ceil(math.sqrt(len(data) / EMBED_MAX_BYTES))
        small = raster / f"{path.stem}.small.png"
        mpimg.imsave(small, image[::step, ::step])
        data, kind = small.read_bytes(), "png"
    return f"data:image/{kind};base64," + base64.b64encode(data).decode()


def plot_css() -> str:
    """The plots' colours and rules, which the page states once for all of them (thesis.lua puts
    each plot's SVG into it without its own): the plot folder's palette as CSS properties that follow the
    page's light or dark scheme, and its SVG renderer's rules."""
    from flow.visual import palette, svg

    return f"{palette.css()}\n{svg.css()}"


def html(embed: bool) -> Path:
    out = BUILD / "thesis.html"
    pandoc(
        "--to=html5",
        "--template=template.html",
        "--math-method=mathml",  # equations the browser sets itself: no script
        "--metadata=numberSections:true",  # pandoc-crossref numbers the headings in HTML
        "--toc",
        "--section-divs",
        f"--variable=plot-css={plot_css()}",
        f"--output={out}",
    )
    page = re.sub(
        r'<div class="drawing" data-src="drawings/([\w-]+)\.svg"></div>',
        lambda m: f'<div class="drawing">{inline_svg(m.group(1))}</div>',
        out.read_text(),
    )
    # existing images (src=): inside the page to share it, else linked from _build
    page = re.sub(
        r'<img class="photo" alt="" data-src="([^"]+)">',
        lambda m: f'<img class="photo" alt="" src="{web_image(HERE / m.group(1), embed)}">',
        page,
    )
    out.write_text(page)
    return out


def submodule(name: str) -> Path:
    """A submodule under libs/ (the thesis class): this checkout's where it is checked out, else
    the data checkout's (``figures.data_root``: a worktree's main checkout)."""
    own = ROOT / "libs" / name
    return own if own.is_dir() and any(own.iterdir()) else figures.data_root() / "libs" / name


def pdf() -> Path:
    tex = BUILD / "thesis.tex"
    pandoc(
        "--to=latex",
        "--standalone",
        "--top-level-division=chapter",
        "--number-sections",  # LaTeX numbers the headings (pandoc-crossref's labels need it)
        "--variable=secnumdepth:2",  # to subsections, as the web edition
        "--include-in-header=ubonn.tex",
        "--toc",
        f"--output={tex}",
    )
    # ubonn-thesis loads unicode-math itself, with its own options and fonts; pandoc's template
    # loading it first breaks the class (its font set-up then typesets in the preamble)
    template_line = "\\usepackage{unicode-math} % this also loads fontspec"
    text = tex.read_text()
    if template_line not in text:
        raise SystemExit("build: pandoc's LaTeX template changed; unicode-math is not where expected")
    tex.write_text(text.replace(template_line, "\\usepackage{fontspec} % unicode-math: ubonn-thesis loads it"))
    env = tex_env(HERE, submodule("ubonn-thesis"))
    for _ in range(2):  # the second pass resolves the references
        subprocess.run(
            ["lualatex", "-interaction=nonstopmode", "-halt-on-error", tex.name],
            cwd=BUILD,
            env=env,
            check=True,
            stdout=subprocess.DEVNULL,
        )
    return BUILD / "thesis.pdf"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    # no default list here: argparse checks a "*" positional's default against the choices as one value
    parser.add_argument("targets", nargs="*", choices=["html", "pdf"], help="the editions to build (both)")
    parser.add_argument("--embed", action="store_true", help="the images inside the HTML page")
    args = parser.parse_args()
    targets = args.targets or ["html", "pdf"]
    BUILD.mkdir(exist_ok=True)
    figures.main()
    layout_renders()
    stackup_renders()
    drawing_pdfs()
    tikz_drawings()
    if "html" in targets:
        print(html(args.embed))
    if "pdf" in targets:
        print(pdf())


if __name__ == "__main__":
    main()
