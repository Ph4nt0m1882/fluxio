from __future__ import annotations

import math
from pathlib import Path

from PIL import Image
import pytest

import fluxio as fx


def _make_vortex_grid(n: int = 10) -> tuple[list[float], list[float], list[list[float]], list[list[float]]]:
    xs = [-2.0 + 4.0 * j / (n - 1) for j in range(n)]
    ys = [-2.0 + 4.0 * i / (n - 1) for i in range(n)]
    u = [[-y for x in xs] for y in ys]
    v = [[x for x in xs] for y in ys]
    return xs, ys, u, v


def test_quiver_hierarchy_matrix_grid_and_sparse_1d_inputs():
    assert issubclass(fx.Quiver, fx.Field2D)
    assert issubclass(fx.Quiver, fx.Visual)

    xs, ys, u, v = _make_vortex_grid(8)

    # 1. Native fx.Matrix 2D grid
    u_mat = fx.Matrix(u)
    v_mat = fx.Matrix(v)
    q = fx.quiver(u_mat, v_mat, x=xs, y=ys, cmap="viridis", card_title="Vortex")
    assert isinstance(q, fx.Quiver)
    spec = q.to_dict()
    assert spec["kind"] == "quiver"
    assert len(spec["arrows"]) == 64
    assert spec["vmax"] > 0.0
    assert spec["x_domain"][0] <= -2.0 and spec["x_domain"][1] >= 2.0

    # 2. Stride subsampling
    q_stride = fx.quiver(u, v, x=xs, y=ys, stride=2)
    assert len(q_stride.to_dict()["arrows"]) == 16

    # 3. 1D scattered vectors (x, y, u, v)
    q1d = fx.quiver([0.0, 1.0, 2.0], [0.0, 1.0, 0.0], [1.0, 0.0, -1.0], [0.0, 1.0, 0.5])
    spec1d = q1d.to_dict()
    assert len(spec1d["arrows"]) == 3
    assert spec1d["arrows"][0][2] == pytest.approx(1.0)

    # 4. NaN vectors skipped cleanly
    u_nan = [row[:] for row in u]
    u_nan[0][0] = float("nan")
    assert len(fx.quiver(u_nan, v, x=xs, y=ys).to_dict()["arrows"]) == 63


def test_quiver_normalize_pivot_custom_c_and_validation():
    xs, ys, u, v = _make_vortex_grid(6)

    qn = fx.quiver(u, v, x=xs, y=ys, normalize=True, pivot="tail", cmap="plasma")
    spec = qn.to_dict()
    assert spec["normalize"] is True
    assert spec["pivot"] == "tail"
    assert spec["use_cmap"] is True

    # Fixed monochrome color disables colormap
    qm = fx.quiver(u, v, x=xs, y=ys, color="#38bdf8")
    spec_m = qm.to_dict()
    assert spec_m["use_cmap"] is False
    assert spec_m["arrow_color"] == "#38bdf8"

    # Custom scalar c field
    c_grid = [[x * x + y * y for x in xs] for y in ys]
    qc = fx.quiver(u, v, x=xs, y=ys, c=c_grid, cmap="inferno")
    assert qc.to_dict()["vmax"] == pytest.approx(8.0)

    # Validation errors
    with pytest.raises(ValueError):
        fx.quiver(u, v, pivot="invalid")
    with pytest.raises(ValueError):
        fx.quiver([[1.0, 2.0]], [[1.0]])  # shape mismatch
    with pytest.raises(ValueError):
        fx.quiver([], [], [], [])  # empty


def test_quiver_subplots_no_bg_and_all_exports(tmp_path: Path):
    xs, ys, u, v = _make_vortex_grid(8)
    u_mat, v_mat = fx.Matrix(u), fx.Matrix(v)

    fig = fx.Figure(rows=1, cols=2, title="Vector Fields", size=(640, 320))
    q1 = fig[0, 0].quiver(u_mat, v_mat, x=xs, y=ys, cmap="viridis", card_title="Vortex")
    q2 = fig[0, 1].quiver(u, v, x=xs, y=ys, normalize=True, cmap="plasma", card_title="Unit Field")
    assert isinstance(q1, fx.Quiver)
    assert isinstance(q2, fx.Quiver)

    png_path = tmp_path / "quiver.png"
    svg_path = tmp_path / "quiver.svg"
    html_path = tmp_path / "quiver.html"
    fig.save(png_path)
    fig.save(svg_path)
    fig.save(html_path)

    assert png_path.exists() and png_path.stat().st_size > 2000
    svg_txt = svg_path.read_text(encoding="utf-8")
    assert "<svg" in svg_txt and "<line" in svg_txt and "<polygon" in svg_txt
    html_txt = html_path.read_text(encoding="utf-8")
    assert '"kind": "quiver"' in html_txt or '"kind":"quiver"' in html_txt

    # TUI export with Unicode directional arrows
    tui = q1.to_text(ansi=False, width=60)
    assert "Vortex" in tui
    assert any(ch in tui for ch in ("→", "↗", "↑", "↖", "←", "↙", "↓", "↘"))

    # Transparent no_bg export
    nobg_png = tmp_path / "quiver_nobg.png"
    fx.quiver(u_mat, v_mat, x=xs, y=ys, no_bg=True, size=(320, 240)).save(nobg_png)
    im = Image.open(nobg_png).convert("RGBA")
    assert im.getpixel((2, 2))[3] == 0


def test_quiver_dynamic_callable_and_gif(tmp_path: Path):
    xs = [-2.0 + 4.0 * j / 5.0 for j in range(6)]
    ys = [-2.0 + 4.0 * i / 5.0 for i in range(6)]

    def rotating_field(t: float) -> tuple[fx.Matrix, fx.Matrix]:
        ca, sa = math.cos(2.0 * t), math.sin(2.0 * t)
        u = fx.Matrix([[ca * (-y) - sa * x for x in xs] for y in ys])
        v = fx.Matrix([[sa * (-y) + ca * x for x in xs] for y in ys])
        return u, v

    q = fx.quiver(rotating_field, x=xs, y=ys, cmap="viridis", fps=5, size=(320, 240))
    assert q.is_dynamic
    gif_path = tmp_path / "quiver_anim.gif"
    q.save(gif_path, duration=0.4, fps=5)
    assert gif_path.exists() and gif_path.stat().st_size > 500
    im = Image.open(gif_path)
    assert getattr(im, "n_frames", 1) >= 2
