"""Comprehensive TDD test suite for `Errorbar` (`Visual` -> `Axis2D` -> `Errorbar`)."""

from __future__ import annotations

import math
from pathlib import Path
import pytest

import fluxio as fx


def test_errorbar_hierarchy_symmetric_asymmetric_xy_and_dict_shorthand():
    assert issubclass(fx.Errorbar, fx.Axis2D)
    assert issubclass(fx.Errorbar, fx.Visual)

    # 1. Numeric X + asymmetric yerr=(lo, hi) + symmetric scalar xerr + band=True
    eb = fx.Errorbar(
        [1.0, 2.0, 3.0],
        [10.0, 20.0, 15.0],
        yerr=([1.5, 2.0, 1.0], [3.0, 4.0, 2.5]),
        xerr=0.2,
        band=True,
        capsize=5.0,
        label="p50 (p10–p90)",
        unit=" ms",
    )
    spec = eb.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "errorbar"
    sr0 = cell["series"][0]
    assert sr0["yerr_lo"] == pytest.approx([1.5, 2.0, 1.0])
    assert sr0["yerr_hi"] == pytest.approx([3.0, 4.0, 2.5])
    assert sr0["xerr_lo"] == pytest.approx([0.2, 0.2, 0.2])
    assert sr0["xerr_hi"] == pytest.approx([0.2, 0.2, 0.2])
    assert sr0["band"] is True

    # 2. Dict shorthand {category: (mean, std)} + line=False forest plot
    eb_cat = fx.errorbar(
        {"Gemini": (92.6, 0.8), "Claude": (89.4, 1.2), "GPT": (88.1, 1.5)},
        line=False,
        unit="%",
    )
    c_cat = eb_cat.to_spec()["cells"][0]
    assert c_cat["categories"] == ["Gemini", "Claude", "GPT"]
    assert c_cat["series"][0]["linestyle"] == "none"
    assert c_cat["series"][0]["yerr_hi"] == pytest.approx([0.8, 1.2, 1.5])


def test_errorbar_icons_pareto_2d_crosses_get_data_switch_and_exports(tmp_path: Path):
    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")
    ic_gpt = fx.Icon.brand("openai", badge="#ffffff", symbol="◈")

    fig = fx.Figure(rows=1, cols=2, title="Errorbar — 2D Pareto Crosses & Multi-Series")
    # Left: 2D Pareto frontier (Latency ± std vs Score ± std) with brand logos!
    fig[0, 0].errorbar(
        [18.0, 29.0, 35.0],
        [92.6, 89.4, 88.1],
        xerr=[2.2, 3.5, 4.1],
        yerr=[0.8, 1.1, 1.3],
        line=False,
        marker=[ic_gem, ic_cla, ic_gpt],
        color=["#38bdf8", "#d97757", "#10a37f"],
        s=10.0,
        card_title="Pareto Frontier (±σ)",
        xlabel="Latency (ms)",
        ylabel="Accuracy (%)",
    ).threshold(y=90.0, label="SOTA", color="#ef4444")

    # Right: Categorical forest plot with .get_data() + .switch(sorted(...))
    eb_right = fig[0, 1].errorbar(
        ["Run C", "Run A", "Run B"],
        [42.0, 18.0, 27.0],
        yerr=[4.0, 2.0, 3.0],
        line=False,
        color=["#ef4444", "#22c55e", "#38bdf8"],
        card_title="Seed Runs",
    )
    items = eb_right.get_data()
    assert [it.value for it in items] == pytest.approx([42.0, 18.0, 27.0])
    eb_right.switch(sorted(items))
    assert [it.label for it in eb_right.get_data()] == ["Run A", "Run B", "Run C"]
    # Error bars traveled with their respective runs!
    sr_sorted = eb_right.to_spec()["cells"][0]["series"][0]
    assert sr_sorted["yerr_hi"] == pytest.approx([2.0, 3.0, 4.0])

    for ext in ("png", "svg", "html", "txt"):
        out = tmp_path / f"err.{ext}"
        fig.save(out)
        assert out.exists() and out.stat().st_size > 150

    tui_str = fig.to_text(ansi=True, width=84)
    assert "Pareto Frontier" in tui_str


def test_errorbar_dynamic_callable_gif(tmp_path: Path):
    eb_dyn = fx.Errorbar(
        lambda t: (
            [0.0, 1.0, 2.0, 3.0],
            [20.0 + 6.0 * math.sin(t + k * 0.6) for k in range(4)],
            [2.0 + 0.8 * abs(math.cos(t + k)) for k in range(4)],
        ),
        band=True,
        fps=12,
    )
    assert eb_dyn.is_dynamic is True
    p_gif = tmp_path / "err_dyn.gif"
    eb_dyn.save(p_gif, duration=0.5, fps=8, scale=0.6)
    assert p_gif.exists() and p_gif.stat().st_size > 800
