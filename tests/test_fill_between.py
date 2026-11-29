"""Tests for `Plot.fill_between`, `Plot.fill_betweenx`, `fx.fill_between`, `fx.fill_betweenx`,
`fig.fill_between`, and `fig.fill_betweenx` across all 3 renderers."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image
import pytest

import fluxio as fx
from fluxio.charts.base import Visual
from fluxio.charts.families import Axis2D


def test_fill_between_and_fill_betweenx_entrypoints_and_superposition():
    xs = [0.0, 1.0, 2.0, 3.0, 4.0]
    mean = [1.0, 2.2, 2.8, 3.5, 4.1]
    low = [m - 0.5 for m in mean]
    high = [m + 0.5 for m in mean]

    # 1. Chained onto Plot (confidence interval ± std under mean curve)
    p = fx.Plot(xs, mean, label="Mean Reward", color="#38bdf8").fill_between(
        xs, low, high, label="±1 std", alpha=0.24
    )
    assert isinstance(p, fx.Plot)
    assert isinstance(p, Axis2D)
    assert isinstance(p, Visual)
    spec = p.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "plot"
    assert len(cell["series"]) == 1
    assert len(cell["bands"]) == 1
    assert cell["bands"][0]["axis"] == "x"
    assert cell["bands"][0]["c"] == xs
    assert cell["bands"][0]["v1"] == low
    assert cell["bands"][0]["v2"] == high
    # Inherits color from preceding curve when color is omitted!
    assert cell["bands"][0]["color"] == "#38bdf8"

    # 2. Standalone fx.fill_between with scalar y2 broadcast (default y2=0.0)
    fb_scalar = fx.fill_between(xs, [2.0, 4.0, 3.0, 5.0, 4.5], 1.0, color="#22c55e", label="Above 1.0")
    assert isinstance(fb_scalar, fx.Plot)
    b0 = fb_scalar.to_spec()["cells"][0]["bands"][0]
    assert b0["axis"] == "x"
    assert b0["v2"] == [1.0, 1.0, 1.0, 1.0, 1.0]

    # 3. Standalone fx.fill_betweenx & Figure subplot chaining
    ys = [0.0, 10.0, 20.0, 30.0]
    fig = fx.Figure(rows=1, cols=2)
    s0 = fig[0, 0].fill_between(xs, low, high, color="#38bdf8").plot(xs, mean, color="#38bdf8", label="Mean")
    s1 = fig[0, 1].fill_betweenx(ys, [-2.0, -3.5, -1.5, -0.8], [1.8, 3.2, 2.4, 1.1], color="#a855f7", label="Depth Envelope")
    assert isinstance(s0, fx.Plot)
    assert isinstance(s1, fx.Plot)
    fspec = fig.to_spec()
    assert fspec["cells"][0]["bands"][0]["axis"] == "x"
    assert len(fspec["cells"][0]["series"]) == 1
    assert fspec["cells"][1]["bands"][0]["axis"] == "y"


def test_fill_between_where_mask_and_exact_crossing_interpolation():
    from fluxio.charts.plot import build_fill_between_polygons

    # y1 = [0, 4] and y2 = [4, 0] cross at x = 1.0, y = 2.0 on c = [0, 2]!
    cs = [0.0, 2.0]
    y1 = [0.0, 4.0]
    y2 = [4.0, 0.0]

    # where y1 >= y2 -> [False, True], with interpolate=True starts right at (1.0, 2.0)!
    polys_gt = build_fill_between_polygons("x", cs, y1, y2, [False, True], interpolate=True)
    assert len(polys_gt) == 1
    xs_poly = [pt[0] for pt in polys_gt[0]]
    ys_poly = [pt[1] for pt in polys_gt[0]]
    assert min(xs_poly) == pytest.approx(1.0)
    assert max(xs_poly) == pytest.approx(2.0)
    assert (1.0, 2.0) in [(round(x, 6), round(y, 6)) for x, y in polys_gt[0]]

    # String shorthand where="y1 > y2" and "y1 < y2" on Plot
    p = (
        fx.Plot(cs, y1, label="A", color="#22c55e")
        .plot(cs, y2, label="B", color="#ef4444")
        .fill_between(cs, y1, y2, where="y1 > y2", color="#22c55e", alpha=0.25)
        .fill_between(cs, y1, y2, where="y1 < y2", color="#ef4444", alpha=0.25)
    )
    bands = p.to_spec()["cells"][0]["bands"]
    assert bands[0]["where"] == [False, True]
    assert bands[1]["where"] == [True, False]

    # Horizontal fill_betweenx polygon swaps (c, v) -> (x=v, y=c)
    polys_hx = build_fill_between_polygons("y", [0.0, 10.0], [-3.0, -5.0], [2.0, 4.0], None, interpolate=True)
    assert len(polys_hx) == 1
    assert min(pt[0] for pt in polys_hx[0]) == pytest.approx(-5.0)
    assert max(pt[0] for pt in polys_hx[0]) == pytest.approx(4.0)
    assert min(pt[1] for pt in polys_hx[0]) == pytest.approx(0.0)
    assert max(pt[1] for pt in polys_hx[0]) == pytest.approx(10.0)


def test_fill_between_validation_errors():
    with pytest.raises(ValueError, match="length"):
        fx.fill_between([0, 1, 2], [10, 20])
    with pytest.raises(ValueError, match="where"):
        fx.fill_between([0, 1, 2], [1, 2, 3], [0, 0, 0], where="invalid expr")


def test_fill_between_and_fill_betweenx_exports_png_svg_html_tui(tmp_path: Path):
    xs = [i * 0.4 for i in range(16)]
    y_a = [math.sin(x) for x in xs]
    y_b = [0.5 * math.cos(x) for x in xs]

    p_vert = (
        fx.Plot(xs, y_a, label="Signal A", color="#22c55e", title="Crossing Fill Between", size=(520, 320))
        .plot(xs, y_b, label="Signal B", color="#ef4444")
        .fill_between(xs, y_a, y_b, where="y1 > y2", color="#22c55e", alpha=0.28, label="Surplus")
        .fill_between(xs, y_a, y_b, where="y1 < y2", color="#ef4444", alpha=0.28, label="Deficit")
    )

    ys = [i * 5.0 for i in range(12)]
    p_horiz = fx.fill_betweenx(
        ys,
        [-10.0 - 4.0 * math.sin(y * 0.1) for y in ys],
        [+12.0 + 5.0 * math.cos(y * 0.1) for y in ys],
        color="#a855f7",
        alpha=0.30,
        linewidth=2.0,
        label="Thermal Envelope",
        title="Horizontal Fill BetweenX",
        size=(520, 320),
    )

    f_v_png = tmp_path / "vert.png"
    f_h_png = tmp_path / "horiz.png"
    f_v_svg = tmp_path / "vert.svg"
    f_h_svg = tmp_path / "horiz.svg"
    f_html = tmp_path / "vert.html"
    f_txt = tmp_path / "vert.txt"

    p_vert.save(f_v_png)
    p_horiz.save(f_h_png)
    p_vert.save(f_v_svg)
    p_horiz.save(f_h_svg)
    p_vert.save(f_html)
    p_vert.save(f_txt)

    assert Image.open(f_v_png).tobytes() != Image.open(f_h_png).tobytes()
    assert "<polygon" in f_v_svg.read_text(encoding="utf-8")
    assert "<polygon" in f_h_svg.read_text(encoding="utf-8")
    assert '"bands"' in f_html.read_text(encoding="utf-8")
    assert "Crossing Fill Between" in p_vert.to_text(width=76)


def test_fill_between_dynamic_callable_and_gif(tmp_path: Path):
    xs = [i * 0.5 for i in range(12)]
    live_fb = (
        fx.Plot(
            lambda t: (xs, [math.sin(x - t * 3.0) for x in xs]),
            label="Mean",
            color="#38bdf8",
            fps=8,
            size=(480, 280),
        )
        .fill_between(
            lambda t: (
                xs,
                [math.sin(x - t * 3.0) - (0.25 + 0.15 * abs(math.cos(t * 2.0))) for x in xs],
                [math.sin(x - t * 3.0) + (0.25 + 0.15 * abs(math.cos(t * 2.0))) for x in xs],
            ),
            alpha=0.25,
            label="±σ(t)",
        )
    )
    assert live_fb.is_dynamic

    gif_path = tmp_path / "live_fb.gif"
    live_fb.save(gif_path, duration=0.8, fps=6)
    with Image.open(gif_path) as g:
        assert getattr(g, "is_animated", False) is True
        assert g.n_frames >= 3
