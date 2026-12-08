from __future__ import annotations

import math
from pathlib import Path

from PIL import Image
import pytest

import fluxio as fx


def _make_scattered_peaks() -> tuple[list[float], list[float], list[float]]:
    xs: list[float] = [0.0]
    ys: list[float] = [0.0]
    for count, rad, phase in ((8, 0.55, 0.0), (14, 1.15, 0.2), (20, 1.85, 0.1)):
        for k in range(count):
            ang = 2.0 * math.pi * k / count + phase
            xs.append(rad * math.cos(ang))
            ys.append(rad * math.sin(ang))
    zs = [
        math.exp(-((x - 0.55) ** 2 + (y - 0.35) ** 2) / 0.8)
        - 0.85 * math.exp(-((x + 0.65) ** 2 + (y + 0.45) ** 2) / 0.9)
        for x, y in zip(xs, ys)
    ]
    return xs, ys, zs


def test_tricontour_hierarchy_delaunay_and_explicit_triangles():
    assert issubclass(fx.Tricontour, fx.Field2D)
    assert issubclass(fx.Tricontour, fx.Visual)

    xs, ys, zs = _make_scattered_peaks()

    # 1. Automatic Delaunay triangulation + isolines
    tc = fx.tricontour(xs, ys, zs, levels=8, clabel=True, cmap="viridis", card_title="Scattered Peaks")
    assert isinstance(tc, fx.Tricontour)
    spec = tc.to_dict()
    assert spec["kind"] == "tricontour"
    assert spec["fill"] is False
    assert spec["lines"] is True
    assert len(spec["triangles"]) >= 40
    assert len(spec["isolines"]) == len(spec["levels"])
    assert any(len(iso["paths"]) > 0 for iso in spec["isolines"])
    assert any(iso.get("label_pos") is not None for iso in spec["isolines"])

    # 2. Filled tricontourf + explicit triangles
    tx = [0.0, 2.0, 2.0, 0.0]
    ty = [0.0, 0.0, 2.0, 2.0]
    tz = [0.0, 1.0, 2.0, 1.0]
    tris = [[0, 1, 2], [0, 2, 3]]
    tcf = fx.tricontourf(tx, ty, tz, triangles=tris, levels=[0.0, 0.5, 1.0, 1.5, 2.0], lines=True, show_mesh=True)
    spec_f = tcf.to_dict()
    assert spec_f["fill"] is True
    assert spec_f["lines"] is True
    assert spec_f["show_mesh"] is True
    assert spec_f["triangles"] == tris
    assert len(spec_f["band_colors"]) == 4

    # 3. Validation errors
    with pytest.raises(ValueError):
        fx.tricontour([0.0, 1.0], [0.0, 1.0], [1.0, 2.0])  # < 3 points
    with pytest.raises(ValueError):
        fx.tricontour(tx, ty, [0.0, 1.0])  # z mismatch


def test_tricontour_subplots_no_bg_and_all_exports(tmp_path: Path):
    xs, ys, zs = _make_scattered_peaks()

    fig = fx.Figure(rows=1, cols=2, title="Unstructured Contours", size=(640, 320))
    c1 = fig[0, 0].tricontour(xs, ys, zs, levels=7, clabel=True, show_mesh=True, cmap="viridis", card_title="Isolines + Mesh")
    c2 = fig[0, 1].tricontourf(xs, ys, zs, levels=8, lines=True, show_points=True, cmap="inferno", card_title="Filled + Samples")
    assert isinstance(c1, fx.Tricontour)
    assert isinstance(c2, fx.Tricontour)

    png_path = tmp_path / "tricontour.png"
    svg_path = tmp_path / "tricontour.svg"
    html_path = tmp_path / "tricontour.html"
    fig.save(png_path)
    fig.save(svg_path)
    fig.save(html_path)

    assert png_path.exists() and png_path.stat().st_size > 2000
    svg_txt = svg_path.read_text(encoding="utf-8")
    assert "<svg" in svg_txt and "<polygon" in svg_txt and "<polyline" in svg_txt
    html_txt = html_path.read_text(encoding="utf-8")
    assert '"kind": "tricontour"' in html_txt or '"kind":"tricontour"' in html_txt

    # TUI export
    tui = c2.to_text(ansi=False, width=60)
    assert "Filled + Samples" in tui and len(tui.splitlines()) >= 6

    # Transparent no_bg export
    nobg_png = tmp_path / "tricontour_nobg.png"
    fx.tricontourf(xs, ys, zs, levels=6, no_bg=True, size=(320, 240)).save(nobg_png)
    im = Image.open(nobg_png).convert("RGBA")
    assert im.getpixel((2, 2))[3] == 0


def test_tricontour_dynamic_callable_and_gif(tmp_path: Path):
    xs, ys, _ = _make_scattered_peaks()

    def pulsing_field(t: float):
        zs = [math.sin(x + 2.0 * math.pi * t) * math.cos(y) for x, y in zip(xs, ys)]
        return xs, ys, zs

    tc = fx.tricontourf(pulsing_field, levels=6, cmap="plasma", fps=5, size=(320, 240))
    assert tc.is_dynamic
    gif_path = tmp_path / "tricontour_anim.gif"
    tc.save(gif_path, duration=0.4, fps=5)
    assert gif_path.exists() and gif_path.stat().st_size > 500
    im = Image.open(gif_path)
    assert getattr(im, "n_frames", 1) >= 2
