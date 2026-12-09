from __future__ import annotations

import math

import pytest
from PIL import Image

import fluxio as fx


def test_infty_constant_and_axis_limits():
    assert fx.infty == math.inf
    assert fx.inf == math.inf
    assert -fx.infty == -math.inf

    # Infinite strings / fx.infty in xlim / ylim act as open auto-scaled bounds
    p = fx.plot([1, 2, 3, 4], [2, 5, 3, 8], xlim=(0, fx.infty), ylim=("-infty", 10))
    spec = p.to_spec()["cells"][0]
    assert spec["xmin"] == 0.0
    assert spec["xmax"] is None
    assert spec["ymin"] is None
    assert spec["ymax"] == 10.0


def test_axhline_axvline_axline_hlines_vlines_spans_chaining_and_exports(tmp_path):
    xs = [float(i) for i in range(11)]
    ys = [0.4 * x + 0.8 * math.sin(x) for x in xs]

    fig = fx.Figure(rows=1, cols=2, title="Reference Lines & Spans", size=(860, 420))

    # Panel 1: plot + axhline + axvline + axline (point + slope) + axhspan + axvspan with infinity!
    p0 = fig[0, 0].plot(xs, ys, label="Signal", color="#38bdf8", card_title="Infinite Lines & Spans")
    p0.axhline(2.0, label="Target", color="#f59e0b")
    p0.axvline(5.0, label="Cutoff", color="#a855f7")
    p0.axline((0.0, 0.0), slope=0.4, label="Trend", color="#10b981")
    p0.axhspan(3.2, fx.infty, label="Danger > 3.2", color="#f43f5e", alpha=0.14)
    p0.axvspan(4.0, 6.0, label="Window", color="#38bdf8", alpha=0.10)

    # Panel 2: Figure/SubplotSlot style (Matplotlib-like) + hlines/vlines with finite & infinite rays
    fig[0, 1].scatter(xs, ys, color="#38bdf8", card_title="Segments & Rays (hlines / vlines)")
    fig[0, 1].hlines([1.0, 3.0], xmin=[1.0, 4.0], xmax=[4.5, "infinite"], color="#f59e0b", label="Horizontal Rays")
    fig[0, 1].vlines([2.0, 8.0], ymin="-infty", ymax=[2.2, 3.8], color="#10b981", label="Vertical Rays")
    fig[0, 1].axline((1.0, 0.5), (9.0, 3.7), color="#f43f5e", linestyle="dotted", label="Two-Point Line")

    spec = fig.to_spec()
    c0_ths = spec["cells"][0]["thresholds"]
    c1_ths = spec["cells"][1]["thresholds"]
    assert len(c0_ths) == 5
    assert len(c1_ths) == 3

    # Verify axline clipped cleanly to two endpoints inside plot bounds
    trend_th = c0_ths[2]
    assert len(trend_th["contour_lines"]) == 1
    assert len(trend_th["contour_lines"][0]) == 2

    # Verify hlines created 2 segments and extended the second ray to x_max
    hl_th = c1_ths[0]
    assert len(hl_th["contour_lines"]) == 2
    assert hl_th["contour_lines"][1][1][0] >= 10.0

    # Verify all exports succeed cleanly
    png_p = fig.save(tmp_path / "refs.png", scale=1.0)
    svg_p = fig.save(tmp_path / "refs.svg")
    html_p = fig.save(tmp_path / "refs.html")
    txt_p = fig.save(tmp_path / "refs.txt")
    with Image.open(png_p) as im:
        assert im.size == (860, 420)
    assert "Target" in svg_p.read_text(encoding="utf-8")
    assert "Trend" in html_p.read_text(encoding="utf-8")
    assert "Infinite Lines" in txt_p.read_text(encoding="utf-8")


def test_standalone_reference_helpers_and_validation():
    # Standalone calls create a valid Plot with the reference line attached
    p1 = fx.axline((0, 0), slope=1.0, xlim=(0, 10), ylim=(0, 10), card_title="Identity")
    assert isinstance(p1, fx.Plot)
    assert len(p1.to_spec()["cells"][0]["thresholds"]) == 1

    p2 = fx.axhline(5.0, card_title="HLine")
    assert isinstance(p2, fx.Plot)

    p3 = fx.axhspan(1.0, "infinity", card_title="Half-Plane")
    assert isinstance(p3, fx.Plot)

    # Validation: axline needs either xy2 or slope (not neither, not both)
    with pytest.raises(ValueError):
        p1.axline((0, 0))
    with pytest.raises(ValueError):
        p1.axline((0, 0), (1, 1), slope=1.0)
