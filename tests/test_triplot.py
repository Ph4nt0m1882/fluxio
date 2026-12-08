from __future__ import annotations

import math
from pathlib import Path

from PIL import Image
import pytest

import fluxio as fx


def _make_ring_points() -> tuple[list[float], list[float]]:
    xs = [0.0]
    ys = [0.0]
    for ring, r in ((8, 0.5), (12, 1.0)):
        for k in range(ring):
            ang = 2.0 * math.pi * k / ring + (0.15 if r > 0.6 else 0.0)
            xs.append(r * math.cos(ang))
            ys.append(r * math.sin(ang))
    return xs, ys


def test_triplot_hierarchy_delaunay_and_explicit_triangles():
    assert issubclass(fx.Triplot, fx.Field2D)
    assert issubclass(fx.Triplot, fx.Visual)

    xs, ys = _make_ring_points()

    # 1. Automatic Bowyer-Watson Delaunay triangulation
    tp = fx.triplot(xs, ys, show_nodes=True, card_title="Delaunay Ring")
    assert isinstance(tp, fx.Triplot)
    spec = tp.to_dict()
    assert spec["kind"] == "triplot"
    assert len(spec["x"]) == len(xs)
    assert len(spec["triangles"]) >= 16
    for a, b, c in spec["triangles"]:
        assert 0 <= a < len(xs) and 0 <= b < len(xs) and 0 <= c < len(xs)
        assert len({a, b, c}) == 3

    # 2. Explicit triangles + per-vertex scalar values
    tx = [0.0, 1.0, 1.0, 0.0]
    ty = [0.0, 0.0, 1.0, 1.0]
    tris = [[0, 1, 2], [0, 2, 3]]
    c_vert = [0.0, 0.5, 1.0, 0.5]
    tp_c = fx.triplot(tx, ty, triangles=tris, c=c_vert, cmap="plasma")
    spec_c = tp_c.to_dict()
    assert spec_c["triangles"] == tris
    assert spec_c["fill"] is True
    assert len(spec_c["tri_values"]) == 2
    assert spec_c["tri_values"][0] == pytest.approx(0.5)


def test_triplot_sierpinski_midpoint_subdivision_and_math_zoom():
    # 1. Built-in Sierpinski constructor
    sp = fx.Triplot.sierpinski(depth=4, cmap="viridis", card_title="Sierpinski")
    assert isinstance(sp, fx.Triplot)
    spec = sp.to_dict()
    assert spec["subdivide"] == "sierpinski"
    assert spec["math_zoom"] is True
    assert spec["depth"] == 4
    assert len(spec["base_triangles"]) == 1
    assert len(spec["render_triangles"]) == 3**4  # 81 sub-triangles

    # 2. Midpoint 1->4 adaptive subdivision
    mp = fx.triplot(
        [0.0, 1.0, 0.5],
        [0.0, 0.0, 0.866025],
        triangles=[[0, 1, 2]],
        subdivide="midpoint",
        depth=3,
        fill=True,
    )
    spec_m = mp.to_dict()
    assert spec_m["subdivide"] == "midpoint"
    assert spec_m["math_zoom"] is True
    assert len(spec_m["render_triangles"]) == 4**3  # 64 sub-triangles

    # 3. Validation errors
    with pytest.raises(ValueError):
        fx.triplot([0.0, 1.0], [0.0, 1.0])  # < 3 points
    with pytest.raises(ValueError):
        fx.triplot([0.0, 1.0, 0.5], [0.0, 0.0, 1.0], triangles=[[0, 1, 9]])  # out of bounds
    with pytest.raises(ValueError):
        fx.triplot([0.0, 1.0, 0.5], [0.0, 0.0, 1.0], subdivide="koch")


def test_triplot_subplots_no_bg_and_all_exports(tmp_path: Path):
    xs, ys = _make_ring_points()
    c_vals = [math.hypot(x, y) for x, y in zip(xs, ys)]

    fig = fx.Figure(rows=1, cols=2, title="Triplot & Sierpinski", size=(640, 320))
    t1 = fig[0, 0].triplot(xs, ys, c=c_vals, cmap="plasma", show_nodes=True, card_title="Delaunay Mesh")
    t2 = fig[0, 1].triplot(
        [0.0, 1.0, 0.5],
        [0.0, 0.0, math.sqrt(3) / 2],
        triangles=[[0, 1, 2]],
        subdivide="sierpinski",
        depth=4,
        fill=True,
        cmap="viridis",
        card_title="Sierpinski Zoom",
    )
    assert isinstance(t1, fx.Triplot)
    assert isinstance(t2, fx.Triplot)

    png_path = tmp_path / "triplot.png"
    svg_path = tmp_path / "triplot.svg"
    html_path = tmp_path / "triplot.html"
    fig.save(png_path)
    fig.save(svg_path)
    fig.save(html_path)

    assert png_path.exists() and png_path.stat().st_size > 2000
    svg_txt = svg_path.read_text(encoding="utf-8")
    assert "<svg" in svg_txt and "<polygon" in svg_txt
    html_txt = html_path.read_text(encoding="utf-8")
    assert '"kind": "triplot"' in html_txt or '"kind":"triplot"' in html_txt

    # TUI export
    tui = t2.to_text(ansi=False, width=60)
    assert "Sierpinski Zoom" in tui and len(tui.splitlines()) >= 6

    # Transparent no_bg export
    nobg_png = tmp_path / "triplot_nobg.png"
    fx.Triplot.sierpinski(depth=4, no_bg=True, size=(320, 240)).save(nobg_png)
    im = Image.open(nobg_png).convert("RGBA")
    assert im.getpixel((2, 2))[3] == 0


def test_triplot_dynamic_callable_and_gif(tmp_path: Path):
    base_x, base_y = _make_ring_points()

    def breathing_mesh(t: float):
        scale = 1.0 + 0.18 * math.sin(2.0 * math.pi * t)
        return [x * scale for x in base_x], [y * scale for y in base_y]

    tp = fx.triplot(breathing_mesh, color="#38bdf8", fps=5, size=(320, 240))
    assert tp.is_dynamic
    gif_path = tmp_path / "triplot_anim.gif"
    tp.save(gif_path, duration=0.4, fps=5)
    assert gif_path.exists() and gif_path.stat().st_size > 500
    im = Image.open(gif_path)
    assert getattr(im, "n_frames", 1) >= 2
