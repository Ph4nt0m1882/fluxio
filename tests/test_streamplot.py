from __future__ import annotations

import math
from pathlib import Path

from PIL import Image
import pytest

import fluxio as fx


def _make_flow_grid(n: int = 16) -> tuple[list[float], list[float], list[list[float]], list[list[float]]]:
    xs = [-2.5 + 5.0 * j / (n - 1) for j in range(n)]
    ys = [-2.5 + 5.0 * i / (n - 1) for i in range(n)]
    u = [[-1.0 - x * x + y for x in xs] for y in ys]
    v = [[1.0 + x - y * y for x in xs] for y in ys]
    return xs, ys, u, v


def test_streamplot_hierarchy_matrix_and_list_inputs():
    assert issubclass(fx.Streamplot, fx.Field2D)
    assert issubclass(fx.Streamplot, fx.Visual)

    xs, ys, u, v = _make_flow_grid(14)

    # 1. Native fx.Matrix input
    u_mat, v_mat = fx.Matrix(u), fx.Matrix(v)
    sp = fx.streamplot(u_mat, v_mat, x=xs, y=ys, density=1.0, cmap="viridis", card_title="Flow")
    assert isinstance(sp, fx.Streamplot)
    spec = sp.to_dict()
    assert spec["kind"] == "streamplot"
    assert len(spec["streamlines"]) >= 6
    assert any(len(sl["points"]) >= 4 for sl in spec["streamlines"])
    assert any(len(sl["arrows"]) >= 1 for sl in spec["streamlines"])
    assert spec["x_domain"] == [pytest.approx(-2.5), pytest.approx(2.5)]
    assert spec["y_domain"] == [pytest.approx(-2.5), pytest.approx(2.5)]

    # 2. Higher density yields more streamlines
    sp_lo = fx.streamplot(u, v, x=xs, y=ys, density=0.5)
    sp_hi = fx.streamplot(u, v, x=xs, y=ys, density=1.4)
    assert len(sp_hi.to_dict()["streamlines"]) > len(sp_lo.to_dict()["streamlines"])

    # 3. NaN holes handled gracefully
    u_nan = [row[:] for row in u]
    u_nan[6][6] = float("nan")
    spec_nan = fx.streamplot(u_nan, v, x=xs, y=ys, density=0.8).to_dict()
    assert len(spec_nan["streamlines"]) >= 4


def test_streamplot_linewidth_speed_custom_c_monochrome_and_validation():
    xs, ys, u, v = _make_flow_grid(12)

    sp_lw = fx.streamplot(u, v, x=xs, y=ys, linewidth="speed", cmap="plasma")
    spec = sp_lw.to_dict()
    assert spec["vary_linewidth"] is True
    assert spec["use_cmap"] is True

    sp_mono = fx.streamplot(u, v, x=xs, y=ys, color="#38bdf8")
    spec_m = sp_mono.to_dict()
    assert spec_m["use_cmap"] is False
    assert spec_m["stream_color"] == "#38bdf8"

    c_grid = [[x * x + y * y for x in xs] for y in ys]
    sp_c = fx.streamplot(u, v, x=xs, y=ys, c=c_grid, cmap="inferno")
    assert sp_c.to_dict()["vmax"] > 10.0

    # Validation errors
    with pytest.raises(ValueError):
        fx.streamplot([[1.0]], [[1.0]])  # < 2x2
    with pytest.raises(ValueError):
        fx.streamplot(u, v[:-1])  # shape mismatch
    with pytest.raises(ValueError):
        fx.streamplot(u, v, x=[0.0, 1.0])  # x mismatch
    with pytest.raises(ValueError):
        fx.streamplot(u, v, y=[0.0, 1.0])  # y mismatch


def test_streamplot_subplots_no_bg_and_all_exports(tmp_path: Path):
    xs, ys, u, v = _make_flow_grid(14)
    u_mat, v_mat = fx.Matrix(u), fx.Matrix(v)

    fig = fx.Figure(rows=1, cols=2, title="Streamplot Dashboard", size=(640, 320))
    s1 = fig[0, 0].streamplot(u_mat, v_mat, x=xs, y=ys, cmap="viridis", card_title="Phase Flow")
    s2 = fig[0, 1].streamplot(u, v, x=xs, y=ys, linewidth="speed", cmap="plasma", card_title="Speed Width")
    assert isinstance(s1, fx.Streamplot)
    assert isinstance(s2, fx.Streamplot)

    png_path = tmp_path / "streamplot.png"
    svg_path = tmp_path / "streamplot.svg"
    html_path = tmp_path / "streamplot.html"
    fig.save(png_path)
    fig.save(svg_path)
    fig.save(html_path)

    assert png_path.exists() and png_path.stat().st_size > 2000
    svg_txt = svg_path.read_text(encoding="utf-8")
    assert "<svg" in svg_txt and "<line" in svg_txt and "<polygon" in svg_txt
    html_txt = html_path.read_text(encoding="utf-8")
    assert '"kind": "streamplot"' in html_txt or '"kind":"streamplot"' in html_txt

    # TUI export
    tui = s1.to_text(ansi=False, width=60)
    assert "Phase Flow" in tui
    assert any(ch in tui for ch in ("→", "↗", "↑", "↖", "←", "↙", "↓", "↘"))

    # Transparent no_bg export
    nobg_png = tmp_path / "streamplot_nobg.png"
    fx.streamplot(u_mat, v_mat, x=xs, y=ys, no_bg=True, size=(320, 240)).save(nobg_png)
    im = Image.open(nobg_png).convert("RGBA")
    assert im.getpixel((2, 2))[3] == 0


def test_streamplot_dynamic_callable_and_gif(tmp_path: Path):
    xs = [-2.0 + 4.0 * j / 9.0 for j in range(10)]
    ys = [-2.0 + 4.0 * i / 9.0 for i in range(10)]

    def evolving_flow(t: float) -> tuple[fx.Matrix, fx.Matrix]:
        ca, sa = math.cos(2.0 * t), math.sin(2.0 * t)
        u = fx.Matrix([[ca * (-y) - sa * x for x in xs] for y in ys])
        v = fx.Matrix([[sa * (-y) + ca * x for x in xs] for y in ys])
        return u, v

    s = fx.streamplot(evolving_flow, x=xs, y=ys, density=0.7, cmap="viridis", fps=5, size=(320, 240))
    assert s.is_dynamic
    gif_path = tmp_path / "streamplot_anim.gif"
    s.save(gif_path, duration=0.4, fps=5)
    assert gif_path.exists() and gif_path.stat().st_size > 500
    im = Image.open(gif_path)
    assert getattr(im, "n_frames", 1) >= 2
