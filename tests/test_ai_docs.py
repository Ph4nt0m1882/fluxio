import ast
import inspect
import subprocess
import sys
from pathlib import Path
import fluxio as fx
from fluxio.ai_docs import (
    _build_visual_assets,
    generate_llms_full_txt,
    generate_llms_txt,
    generate_stub_pyi,
)

REPO_ROOT = Path(__file__).resolve().parents[1]

# Documented convenience aliases mapping to their canonical unified chart slug
CHART_METHOD_ALIASES = {
    "barh": "bar",
    "bar_gauge": "gauge",
    "waterfall": "traces",
    "stairs": "step",
    "stackplot": "plot",
    "fill": "plot",
    "fill_between": "plot",
    "fill_betweenx": "plot",
    "contourf": "contour",
    "tricontourf": "tricontour",
    "wireframe": "surface",
    "trisurf": "surface",
    "cohere": "csd",
    "magnitude_spectrum": "spectrum",
    "phase_spectrum": "spectrum",
    "angle_spectrum": "spectrum",
    "acorr": "correlogram",
    "xcorr": "correlogram",
    "semilogx": "loglog",
    "semilogy": "loglog",
    "axhline": "axline",
    "axvline": "axline",
    "hlines": "axline",
    "vlines": "axline",
    "axhspan": "axline",
    "axvspan": "axline",
}
NON_CHART_FIGURE_METHODS = {
    "add",
    "evaluate_frame",
    "get_data",
    "is_dynamic",
    "morph_duration",
    "print",
    "reset_print",
    "resolved_theme",
    "save",
    "show",
    "style",
    "switch",
    "to_spec",
    "to_text",
}


def test_py_typed_and_agents_md_exist():
    py_typed = REPO_ROOT / "src" / "fluxio" / "py.typed"
    agents_md = REPO_ROOT / "AGENTS.md"
    assert py_typed.exists()
    assert agents_md.exists()
    content = agents_md.read_text(encoding="utf-8")
    assert "Fluxio" in content
    assert "TODO.md" in content


def test_generated_pyi_stub_is_valid_python_and_covers_public_api():
    stub_src = fx.llm_context("stub")
    assert stub_src == generate_stub_pyi()

    # Must parse cleanly as valid Python / .pyi AST
    tree = ast.parse(stub_src)
    defined_names = {
        node.name
        for node in tree.body
        if isinstance(node, (ast.ClassDef, ast.FunctionDef))
    }
    expected_names = {
        name
        for name in fx.__all__
        if name not in {"NumberCell", "render_spec_to_terminal", "resolve_cell_style", "resolve_theme"}
        and (isinstance(getattr(fx, name), type) or inspect.isfunction(getattr(fx, name)))
    }
    for expected in sorted(expected_names):
        assert expected in defined_names, f"Missing public export '{expected}' in fluxio.pyi"

    # Every public method of Figure must appear in the .pyi stub
    fig_cls_node = next(
        n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == "Figure"
    )
    stub_fig_methods = {
        n.name for n in fig_cls_node.body if isinstance(n, ast.FunctionDef)
    }
    real_public_methods = {
        name
        for name, member in inspect.getmembers(fx.Figure, predicate=inspect.isfunction)
        if not name.startswith("_")
    }
    assert real_public_methods.issubset(stub_fig_methods)


def test_every_chart_method_has_dedicated_mkdocs_page():
    chart_methods = [
        name
        for name, _ in inspect.getmembers(fx.Figure, predicate=inspect.isfunction)
        if not name.startswith("_") and name not in NON_CHART_FIGURE_METHODS
    ]
    assert "number" in chart_methods
    assert "plot" in chart_methods

    gallery_index = (REPO_ROOT / "docs" / "charts" / "index.md").read_text(encoding="utf-8")
    for chart in chart_methods:
        slug = CHART_METHOD_ALIASES.get(chart, chart)
        page = REPO_ROOT / "docs" / "charts" / f"{slug}.md"
        thumb = REPO_ROOT / "docs" / "assets" / "charts" / f"{slug}.png"
        notebook = REPO_ROOT / "examples" / "all_examples" / f"{slug}.ipynb"
        assert page.exists(), f"Missing MkDocs chart page: {page}"
        assert thumb.exists(), f"Missing generated gallery thumbnail: {thumb}"
        assert notebook.exists(), f"Missing per-chart showcase notebook: {notebook}"
        assert f'href="{slug}/"' in gallery_index, f"Chart '{slug}' missing from Gallery Overview!"
        chart_doc = fx.llm_context(chart=slug)
        assert f"fig.{chart}" in chart_doc


def test_llms_txt_and_llms_full_txt_are_in_sync():
    llms_path = REPO_ROOT / "llms.txt"
    llms_full_path = REPO_ROOT / "llms-full.txt"
    assert llms_path.exists()
    assert llms_full_path.exists()

    assert llms_path.read_text(encoding="utf-8") == generate_llms_txt()
    assert llms_full_path.read_text(encoding="utf-8") == generate_llms_full_txt()

    compact = fx.llm_context("compact")
    full = fx.llm_context("full")
    assert "# Fluxio" in compact
    assert "def number(" in compact
    assert len(full) > len(compact)


def test_mkdocs_strict_build_passes(tmp_path):
    res = subprocess.run(
        [
            sys.executable,
            "-m",
            "mkdocs",
            "build",
            "--strict",
            "--site-dir",
            str(tmp_path / "site"),
        ],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
    )
    assert res.returncode == 0, f"mkdocs --strict failed:\n{res.stderr}\n{res.stdout}"
    assert (tmp_path / "site" / "index.html").exists()
    assert (tmp_path / "site" / "tutorial" / "index.html").exists()
    assert (tmp_path / "site" / "developer" / "index.html").exists()
    assert (tmp_path / "site" / "charts" / "index.html").exists()
    assert (tmp_path / "site" / "charts" / "number" / "index.html").exists()
    assert (tmp_path / "site" / "charts" / "plot" / "index.html").exists()
    assert (tmp_path / "site" / "assets" / "charts" / "tutorial_live.gif").exists()
    assert (tmp_path / "site" / "assets" / "charts" / "plot_anim.gif").exists()
    assert (tmp_path / "site" / "llms.txt").exists()
    # Verify Prev/Next footer navigation is rendered on inner pages
    plot_html = (tmp_path / "site" / "charts" / "plot" / "index.html").read_text(encoding="utf-8")
    assert "md-footer__link" in plot_html


def test_incremental_ai_docs_only_mode():
    written = _build_visual_assets(only=["ecdf"])
    names = {p.name for p in written}
    assert "ecdf.png" in names
    assert "index.md" in names
    assert "number.png" not in names
    assert "number_anim.gif" not in names
