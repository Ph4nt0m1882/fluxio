"""Tests for `fx.Hist2D` / `fig.hist2d` (`Field2D` family with 2D-by-default & 3D prism desynchronization)."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image
import pytest

import fluxio as fx


def _sample_bimodal(n: int = 240) -> tuple[list[float], list[float]]:
    xs: list[float] = []
    ys: list[float] = []
    for i in range(n):
        a = i * 2.399963229728653  # Golden angle deterministic quasi-Gaussian
        r = math.sqrt((i + 0.5) / n) * 1.8
        if i % 3 == 0:
            xs.append(round(-1.5 + r * math.cos(a), 4))
            ys.append(round(-1.0 + r * math.sin(a) * 0.8, 4))
        else:
            xs.append(round(1.8 + r * math.cos(a) * 1.1, 4))
            ys.append(round(1.4 + r * math.sin(a), 4))
    return xs, ys


def test_hist2d_hierarchy_and_binning_modes():
    xs, ys = _sample_bimodal(180)
    h = fx.Hist2D(xs, ys, bins=(12, 10), cmap="plasma", title="Bimodal Density")
    assert isinstance(h, fx.Hist2D)
    assert isinstance(h, fx.Field2D)
    assert isinstance(h, fx.Visual)

    spec = h.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "hist2d"
    assert cell["cmap"] == "plasma"
    assert cell["colorbar"] is True
    assert cell["allow_3d"] is True
    assert cell["view"] == "2d"
    assert len(cell["x_edges"]) == 13
    assert len(cell["y_edges"]) == 11
    # grid is ny rows (y bins) x nx cols (x bins), or nx x ny: verify dimensions & total count!
    grid = cell["grid_values"]
    assert len(grid) == 10  # ny rows
    assert all(len(row) == 12 for row in grid)  # nx cols
    total = sum(sum(v for v in row if v is not None) for row in grid)
    assert total == pytest.approx(180.0)
    assert cell["total_samples"] == 180


def test_hist2d_explicit_edges_weights_stats_and_cmin():
    xs = [0.2, 0.8, 1.2, 1.5, 2.5]
    ys = [0.5, 0.6, 1.4, 1.8, 0.4]
    ws = [2.0, 3.0, 1.0, 4.0, 5.0]

    # Explicit edges: x in [0, 1, 2, 3] (3 bins), y in [0, 1, 2] (2 bins)
    h_w = fx.hist2d(xs, ys, bins=([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 2.0]), weights=ws)
    grid_w = h_w.to_spec()["cells"][0]["grid_values"]
    # y bin 0 ([0, 1)): x bin 0 has 2+3=5.0, x bin 2 has 5.0
    # y bin 1 ([1, 2]): x bin 1 has 1+4=5.0
    assert grid_w[0][0] == pytest.approx(5.0)
    assert grid_w[0][1] == pytest.approx(0.0)
    assert grid_w[0][2] == pytest.approx(5.0)
    assert grid_w[1][1] == pytest.approx(5.0)

    # Percent normalization sums to 100%
    h_pct = fx.Hist2D(xs, ys, bins=(3, 2), range=((0, 3), (0, 2)), stat="percent")
    g_pct = h_pct.to_spec()["cells"][0]["grid_values"]
    assert sum(sum(row) for row in g_pct) == pytest.approx(100.0)

    # Density normalization: sum(density * dx * dy) == 1.0
    h_den = fx.Hist2D(xs, ys, bins=([0.0, 1.0, 3.0], [0.0, 0.5, 2.0]), density=True)
    c_den = h_den.to_spec()["cells"][0]
    xe, ye, gd = c_den["x_edges"], c_den["y_edges"], c_den["grid_values"]
    integral = 0.0
    for iy in range(len(ye) - 1):
        for ix in range(len(xe) - 1):
            integral += gd[iy][ix] * (xe[ix + 1] - xe[ix]) * (ye[iy + 1] - ye[iy])
    assert integral == pytest.approx(1.0)

    # cmin masks low-count bins (sets masked bins to 0 / masked flag, cmin preserved in spec)
    h_cmin = fx.Hist2D(xs, ys, bins=([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 2.0]), cmin=2)
    c_cm = h_cmin.to_spec()["cells"][0]
    assert c_cm["cmin"] == pytest.approx(2.0)


def test_hist2d_dual_2d_3d_view_and_lock_controls():
    xs, ys = _sample_bimodal(120)

    # Start desynchronized directly in 3D prism mode
    h_3d = fx.Hist2D(xs, ys, bins=10, view="3d", elev=42.0, azim=-48.0, zscale=1.25)
    c3 = h_3d.to_spec()["cells"][0]
    assert c3["view"] == "3d"
    assert c3["allow_3d"] is True
    assert c3["elev"] == pytest.approx(42.0)
    assert c3["azim"] == pytest.approx(-48.0)
    assert c3["zscale"] == pytest.approx(1.25)

    # Explicitly lock to 2D (`allow_3d=False` forces `view="2d"` and disables 3D UI/orbit)
    h_locked = fx.Hist2D(xs, ys, bins=10, allow_3d=False, view="3d")
    cl = h_locked.to_spec()["cells"][0]
    assert cl["allow_3d"] is False
    assert cl["view"] == "2d"

    with pytest.raises(ValueError, match="view"):
        fx.Hist2D(xs, ys, view="4d")


def test_hist2d_figure_grid_exports_2d_and_3d_and_tui(tmp_path: Path):
    xs, ys = _sample_bimodal(220)
    fig = fx.Figure(rows=1, cols=2, title="Hist2D — 2D Top-Down vs 3D Extruded Prisms", size=(880, 400))
    fig[0, 0].hist2d(
        xs,
        ys,
        bins=(14, 12),
        cmap="viridis",
        card_title="2D Default (Orthographic Top)",
        xlabel="Latent X",
        ylabel="Latent Y",
    )
    fig[0, 1].hist2d(
        xs,
        ys,
        bins=(14, 12),
        cmap="plasma",
        view="3d",
        elev=36,
        azim=-52,
        card_title="3D Desynchronized Prisms",
        xlabel="Latent X",
        ylabel="Latent Y",
        zlabel="Count",
    )

    p_png = tmp_path / "hist2d.png"
    p_svg = tmp_path / "hist2d.svg"
    p_html = tmp_path / "hist2d.html"
    p_txt = tmp_path / "hist2d.txt"

    fig.save(p_png)
    fig.save(p_svg)
    fig.save(p_html)
    fig.save(p_txt)

    im = Image.open(p_png)
    assert im.size == (1760, 800)
    # Left half and right half render distinct pixels (2D grid vs 3D extruded prisms)
    left_crop = im.crop((40, 120, 820, 740)).tobytes()
    right_crop = im.crop((920, 120, 1700, 740)).tobytes()
    assert left_crop != right_crop

    svg_txt = p_svg.read_text(encoding="utf-8")
    assert "<polygon" in svg_txt or "<path" in svg_txt
    assert "3D Desynchronized Prisms" in svg_txt

    html_txt = p_html.read_text(encoding="utf-8")
    assert '"kind": "hist2d"' in html_txt or '"kind":"hist2d"' in html_txt

    term_txt = fig.to_text(ansi=False, width=84)
    assert "2D Default" in term_txt
    assert "3D Desynchronized" in term_txt


def test_hist2d_live_callable_and_generator():
    def stream_xy(t: float) -> tuple[list[float], list[float]]:
        cx = math.cos(t * 2.0)
        cy = math.sin(t * 2.0)
        xs = [cx + 0.3 * math.cos(i) for i in range(40)]
        ys = [cy + 0.3 * math.sin(i) for i in range(40)]
        return xs, ys

    h_dyn = fx.Hist2D(stream_xy, bins=(8, 8), range=((-2, 2), (-2, 2)), cmap="turbo")
    spec0 = h_dyn.to_spec(bake_duration=1.0)
    c0 = spec0["cells"][0]
    assert c0["dynamic"] is True
    assert len(c0["frames"]) > 5

    # Generator input
    def gen_xy():
        for step in range(4):
            yield ([step * 0.2 + i * 0.1 for i in range(15)], [i * 0.15 for i in range(15)])

    h_gen = fx.Hist2D(gen_xy(), bins=6)
    assert h_gen.to_spec()["cells"][0]["dynamic"] is True
