"""Comprehensive TDD test suite for `Violinplot` (`Visual` -> `Axis2D` -> `Violinplot`)."""

from __future__ import annotations

import math
from pathlib import Path
import random
import pytest

import fluxio as fx


def test_violinplot_hierarchy_kde_cut0_and_inner_modes():
    assert issubclass(fx.Violinplot, fx.Axis2D)
    assert issubclass(fx.Violinplot, fx.Visual)

    rng = random.Random(42)
    # Strictly positive latencies (>= 10.0 ms): default cut=0 must NEVER extrapolate below min(samples)!
    pos_latencies = [10.0 + abs(rng.gauss(12.0, 4.5)) for _ in range(90)]
    vp = fx.Violinplot(pos_latencies, label="API Latency", inner="box", unit=" ms")
    spec = vp.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "violinplot"
    assert cell["inner"] == "box"
    assert len(cell["violins"]) == 1

    v0 = cell["violins"][0]
    assert v0["grid_v"][0] >= min(pos_latencies) - 1e-5
    assert v0["grid_v"][-1] <= max(pos_latencies) + 1e-5
    assert max(v0["dens"]) == pytest.approx(1.0, rel=1e-3)
    assert v0["q1"] < v0["med"] < v0["q3"]


def test_violinplot_split_comparison_and_raincloud_half_violin():
    rng = random.Random(7)
    d_before = [rng.gauss(42.0, 6.0) for _ in range(80)]
    d_after = [rng.gauss(24.0, 3.8) for _ in range(80)]

    # 1. Split 2-group comparison on shared slot 0 (left vs right half-violins)
    vp_split = fx.violinplot(
        {"Before": d_before, "After": d_after},
        split=True,
        inner="quartiles",
        color=["#f97316", "#22c55e"],
        unit=" ms",
    )
    c_sp = vp_split.to_spec()["cells"][0]
    assert c_sp["split"] is True
    assert len(c_sp["violins"]) == 2
    assert c_sp["violins"][0]["side"] == "left"
    assert c_sp["violins"][1]["side"] == "right"
    assert c_sp["violins"][0]["slot"] == c_sp["violins"][1]["slot"] == 0.0

    # 2. Multi-category split pairs {"EU": (v1, v2), "US": (v1, v2)}
    vp_multi_sp = fx.Violinplot(
        {"EU": (d_before, d_after), "US": (d_before, d_after)},
        split=True,
        split_labels=("v1", "v2"),
    )
    c_msp = vp_multi_sp.to_spec()["cells"][0]
    assert c_msp["categories"] == ["EU", "US"]
    assert len(c_msp["violins"]) == 4

    # 3. Half-violin + opposite-side raincloud drops (side='right', points=True)
    vp_rain = fx.Violinplot(
        {"Bimodal": [rng.gauss(20, 2.5) for _ in range(45)] + [rng.gauss(38, 2.5) for _ in range(45)]},
        side="right",
        points=True,
        orientation="h",
    )
    c_rn = vp_rain.to_spec()["cells"][0]
    assert c_rn["orientation"] == "h"
    assert c_rn["violins"][0]["side"] == "right"
    assert len(c_rn["violins"][0]["jitter_pts"]) == 90


def test_violinplot_get_data_switch_icons_and_all_exports(tmp_path: Path):
    rng = random.Random(99)
    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")

    fig = fx.Figure(rows=1, cols=2, title="Violinplot Grid & Exports")
    vp = fig[0, 0].violinplot(
        {
            "Claude": [rng.gauss(31.0, 4.5) for _ in range(70)],
            "Gemini": [rng.gauss(17.0, 2.8) for _ in range(70)],
        },
        icon=[ic_cla, ic_gem],
        color=["#d97757", "#38bdf8"],
        inner="box",
        showmeans=True,
        unit=" ms",
        card_title="Model Violins",
    ).threshold(y=38.0, label="SLO", color="#ef4444")

    fig[0, 1].violinplot(
        {"Before": [rng.gauss(40, 6) for _ in range(60)], "After": [rng.gauss(22, 4) for _ in range(60)]},
        split=True,
        inner="quartiles",
        orientation="h",
    )

    items = vp.get_data()
    assert [it.label for it in items] == ["Claude", "Gemini"]
    vp.switch(sorted(items))
    assert [it.label for it in vp.get_data()] == ["Gemini", "Claude"]

    for ext in ("png", "svg", "html", "txt"):
        out = tmp_path / f"violin.{ext}"
        fig.save(out)
        assert out.exists() and out.stat().st_size > 150

    tui_str = fig.to_text(ansi=True, width=84)
    assert "Model Violins" in tui_str


def test_violinplot_dynamic_callable_gif(tmp_path: Path):
    vp_dyn = fx.Violinplot(
        lambda t: {
            "Node A": [25.0 + 7.0 * math.sin(t + k * 0.35) for k in range(28)],
            "Node B": [35.0 + 9.0 * math.cos(t + k * 0.45) for k in range(28)],
        },
        inner="box",
        fps=12,
    )
    assert vp_dyn.is_dynamic is True
    p_gif = tmp_path / "violin_dyn.gif"
    vp_dyn.save(p_gif, duration=0.5, fps=8, scale=0.6)
    assert p_gif.exists() and p_gif.stat().st_size > 800
