from __future__ import annotations

from pathlib import Path

import fluxio as fx
from fluxio.charts.families import Scene


def test_tex_hierarchy_and_basic_spec() -> None:
    eq = fx.Tex(
        r"\int_0^\infty e^{-x^2}\,dx = \frac{\sqrt{\pi}}{2}",
        label="Gaussian Integral",
    )
    assert isinstance(eq, Scene)
    assert eq.kind == "tex"

    spec = eq.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "tex"
    assert cell["label"] == "Gaussian Integral"
    assert len(cell["lines"]) == 1
    assert cell["lines"][0]["raw"] == r"\int_0^\infty e^{-x^2}\,dx = \frac{\sqrt{\pi}}{2}"
    assert cell["lines"][0]["ast"]["type"] == "row"
    assert cell["align"] == "center"


def test_tex_multiline_list_proof_notes_and_highlight() -> None:
    fig = fx.Figure(rows=1, cols=2, title="TeX Proof & Values")
    proof = fig[0, 0].tex(
        [
            r"a^2 + b^2 = c^2",
            r"c = \sqrt{a^2 + b^2}",
            r"\forall\, x \in \mathbb{R},\; \cos^2(x) + \sin^2(x) = 1",
        ],
        label="Pythagorean & Trig",
        align="left",
        numbered=True,
        notes=["Hypotenuse", "Positive root", "Unit circle"],
        colors=["#38bdf8", "#10b981", "#f59e0b"],
        highlight=1,
    )
    fn_vals = fig[0, 1].tex(
        [
            r"$$f(x) = 5x + 2$$",
            r"$f(0) = 2$",
            r"$f(5) = 27$",
        ],
        label="Function & Samples",
    )
    assert isinstance(proof, fx.Tex)
    assert isinstance(fn_vals, fx.Tex)

    spec = fig.to_spec()
    c0, c1 = spec["cells"]
    assert c0["numbered"] is True
    assert len(c0["lines"]) == 3
    assert c0["lines"][0]["note"] == "Hypotenuse"
    assert c0["lines"][1]["highlighted"] is True
    assert c0["lines"][2]["color"] == "#f59e0b"

    # Outer $ / $$ delimiters are cleanly stripped
    assert c1["lines"][0]["raw"] == "f(x) = 5x + 2"
    assert c1["lines"][1]["raw"] == "f(0) = 2"
    assert c1["lines"][2]["raw"] == "f(5) = 27"


def test_tex_dynamic_proof_and_all_exports(tmp_path: Path) -> None:
    steps = [
        [r"x^2 - 5x + 6 = 0"],
        [r"x^2 - 5x + 6 = 0", r"(x - 2)(x - 3) = 0"],
        [r"x^2 - 5x + 6 = 0", r"(x - 2)(x - 3) = 0", r"x \in \{2, 3\}"],
    ]
    v = fx.tex(
        lambda t: steps[min(len(steps) - 1, int(t))],
        label="Quadratic Proof",
        numbered=True,
    )
    assert v.is_dynamic
    spec0 = v.to_spec(t=0.0)
    spec2 = v.to_spec(t=2.0)
    assert len(spec0["cells"][0]["lines"]) == 1
    assert len(spec2["cells"][0]["lines"]) == 3

    # Test static export across PNG, SVG, HTML, and Terminal ANSI/TXT
    eq = fx.tex(
        [
            r"\sum_{k=1}^{n} k = \frac{n(n+1)}{2}",
            r"\begin{pmatrix} 1 & 0 \\ 0 & 1 \end{pmatrix} \vec{v} = \vec{v}",
            r"e^{i\pi} + 1 = 0",
        ],
        label="Classic Identities",
        numbered=True,
        notes=["Gauss", "Identity", "Euler"],
    )
    png_path = tmp_path / "tex.png"
    svg_path = tmp_path / "tex.svg"
    html_path = tmp_path / "tex.html"
    eq.save(png_path)
    eq.save(svg_path)
    eq.save(html_path)
    assert png_path.exists() and png_path.stat().st_size > 1500
    svg_txt = svg_path.read_text(encoding="utf-8")
    assert "<svg" in svg_txt and "Classic Identities" in svg_txt
    assert html_path.exists() and "Classic Identities" in html_path.read_text(encoding="utf-8")

    # Terminal ANSI Unicode rendering
    tui = eq.to_text(width=64)
    assert "Classic Identities" in tui
    assert "∑" in tui or "π" in tui


def test_tex_function_definition_autocomplete_and_plot_link(tmp_path: Path) -> None:
    fig = fx.Figure(rows=1, cols=2, title="Linked TeX & Plot")
    t_cell = fig[0, 0].tex(
        [
            r"f(x) = 5x + 2",
            r"$f(0) =$",
            r"$f(2) =$",
            r"$f(5) =$",
            r"$f(10) =$",
        ],
        label="Linear Function & Auto-Completed Values",
        align="left",
    )
    assert "f" in t_cell.functions
    assert abs(t_cell.fn("f")(5.0) - 27.0) < 1e-9

    p_cell = fig[0, 1].plot(t_cell, xlim=(-2.0, 6.0), card_title="Live Linked Curve")
    spec = fig.to_spec()
    tex_spec, plot_spec = spec["cells"]

    # Check auto-completion metadata & rendered values
    assert tex_spec["lines"][0]["semantic"]["kind"] == "fn_def"
    assert tex_spec["lines"][0]["semantic"]["fn_name"] == "f"
    assert tex_spec["lines"][1]["semantic"] == {
        "kind": "fn_eval",
        "fn_name": "f",
        "x": 0.0,
        "y": 2.0,
        "auto_completed": True,
    }
    assert tex_spec["lines"][3]["semantic"]["y"] == 27.0
    assert tex_spec["lines"][4]["semantic"]["x"] == 10.0
    assert tex_spec["lines"][4]["semantic"]["y"] == 52.0
    # Auto-completed text appears in the rendered AST & Unicode TUI
    tui = fig.to_text(width=80)
    assert "27" in tui and "52" in tui

    # Plot series is linked to the Tex cell & function
    assert len(plot_spec["series"]) == 1
    sr = plot_spec["series"][0]
    assert sr["source_tex_id"] == t_cell.id
    assert sr["source_fn_name"] == "f"
    assert sr["tex_expr"] == "5x + 2"
    assert sr["tex_var"] == "x"
    assert len(sr["x"]) >= 64
    # Export PNG cleanly
    out_png = tmp_path / "tex_linked.png"
    fig.save(out_png)
    assert out_png.exists() and out_png.stat().st_size > 2000


def test_tex_sequence_and_triangle_geometry_linking() -> None:
    # 1. Recurrent sequence u_{n+1} = 0.5 u_n + 2 (converges to 4)
    fig_seq = fx.Figure(rows=1, cols=2)
    eq_seq = fig_seq[0, 0].tex(
        [
            r"u_0 = 1",
            r"u_{n+1} = 0.5 u_n + 2",
            r"$u_1 =$",
            r"$u_3 =$",
            r"$u_8 =$",
        ],
        label="Recurrent Sequence",
    )
    assert "u" in eq_seq.sequences
    assert abs(eq_seq.sequences["u"][1](1) - 2.5) < 1e-9
    fig_seq[0, 1].plot(eq_seq, xlim=(0, 6), card_title="Sequence Terms")
    s_spec = fig_seq.to_spec()
    assert s_spec["cells"][0]["lines"][2]["semantic"]["y"] == 2.5
    assert s_spec["cells"][1]["series"][0]["source_fn_name"] == "u"
    assert len(s_spec["cells"][1]["series"][0]["x"]) >= 9

    # 2. Triangle ABC with auto-computed side lengths & linked polygon plot
    fig_tri = fx.Figure(rows=1, cols=2)
    eq_tri = fig_tri[0, 0].tex(
        [
            r"A = (0, 0)",
            r"B = (4, 0)",
            r"C = (0, 3)",
            r"\triangle ABC",
            r"AB =",
            r"BC =",
            r"S =",
        ],
        label="Right Triangle 3-4-5",
    )
    assert "ABC" in eq_tri.polygons
    assert eq_tri.points["B"] == (4.0, 0.0)
    fig_tri[0, 1].plot(eq_tri, card_title="Triangle Geometry")
    t_spec = fig_tri.to_spec()
    assert t_spec["cells"][0]["lines"][4]["semantic"]["value"] == 4.0
    assert t_spec["cells"][0]["lines"][5]["semantic"]["value"] == 5.0
    assert t_spec["cells"][0]["lines"][6]["semantic"]["value"] == 6.0
    assert t_spec["cells"][1]["series"][0]["source_fn_name"] == "ABC"
    assert len(t_spec["cells"][1]["series"][0]["x"]) == 4  # closed loop A->B->C->A


def test_tex_integrals_polar_surface_contour_matrix_and_quiver() -> None:
    # 1. Definite integral auto-completion
    eq_int = fx.tex([r"f(x) = 0.5x^2", r"\int_0^3 f(x)\,dx ="])
    ispec = eq_int.to_spec()["cells"][0]
    assert ispec["lines"][1]["semantic"]["kind"] == "integral_eval"
    assert abs(ispec["lines"][1]["semantic"]["value"] - 4.5) < 1e-4

    # 2. Polar curve from Tex
    eq_pol = fx.tex([r"r(\theta) = 1 + \cos(\theta)", r"$r(\pi/2) =$"])
    p_fig = fx.Figure(rows=1, cols=2)
    p_fig[0, 0] = eq_pol
    p_fig[0, 1].polar(eq_pol, fill=True)
    assert len(p_fig.to_spec()["cells"][1]["layers"][0]["r"]) == 241

    # 3. Surface3D & Contour from 2D Tex function
    eq_2d = fx.tex([r"f(x, y) = \sin(x)\cos(y)", r"$f(0, 0) =$"])
    assert "f" in eq_2d.fn2d_definitions
    f3 = fx.Figure(rows=1, cols=2)
    f3[0, 0].surface(eq_2d)
    f3[0, 1].contourf(eq_2d)
    assert f3.to_spec()["cells"][0]["kind"] == "surface"
    assert f3.to_spec()["cells"][1]["kind"] == "contour"

    # 4. Matrix & Quiver from Tex
    eq_mat = fx.tex([r"M = \begin{pmatrix} 2 & 1 \\ -1 & 2 \end{pmatrix}", r"\det(M) =", r"\operatorname{tr}(M) ="])
    ms = eq_mat.to_spec()["cells"][0]
    assert ms["lines"][1]["semantic"]["value"] == 5.0
    assert ms["lines"][2]["semantic"]["value"] == 4.0
    fm = fx.Figure(rows=1, cols=2)
    fm[0, 0].matrix(eq_mat)
    fm[0, 1].quiver(eq_mat)
    assert fm.to_spec()["cells"][0]["kind"] == "matrix"
    assert fm.to_spec()["cells"][1]["kind"] == "quiver"

    # 5. Vector field Quiver from Tex
    eq_vf = fx.tex([r"\vec{F}(x, y) = (-y, x)"])
    assert "F" in eq_vf.vector_fields
    fv = fx.Figure(rows=1, cols=1)
    fv[0, 0].quiver(eq_vf)
    assert fv.to_spec()["cells"][0]["kind"] == "quiver"



