"""Comprehensive TDD test suite for `Boxplot` (`Visual` -> `Axis2D` -> `Boxplot`)."""

from __future__ import annotations

import math
from pathlib import Path
import random
import pytest

import fluxio as fx


def test_boxplot_hierarchy_quantiles_tukey_whiskers_and_precomputed_bxp():
    assert issubclass(fx.Boxplot, fx.Axis2D)
    assert issubclass(fx.Boxplot, fx.Visual)

    # Symmetric sample with two clear Tukey outliers (-40 and +95)
    samples = [-40.0, 10.0, 12.0, 14.0, 15.0, 16.0, 18.0, 20.0, 22.0, 95.0]
    bp = fx.Boxplot(samples, label="API Latency", unit=" ms")
    spec = bp.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "boxplot"
    assert len(cell["boxes"]) == 1

    b0 = cell["boxes"][0]
    assert b0["label"] == "API Latency"
    assert b0["med"] == pytest.approx(15.5)
    assert b0["q1"] < b0["med"] < b0["q3"]
    assert -40.0 in b0["fliers"] and 95.0 in b0["fliers"]
    assert b0["whislo"] == pytest.approx(10.0)
    assert b0["whishi"] == pytest.approx(22.0)

    # Precomputed SQL / Prometheus quantiles dict (bxp-style)
    bp_pre = fx.boxplot(
        [
            {"label": "Edge EU", "q1": 8.0, "med": 12.5, "q3": 19.0, "whislo": 4.0, "whishi": 31.0, "mean": 14.2, "n": 500},
            {"label": "Edge US", "q1": 15.0, "med": 22.0, "q3": 34.0, "whislo": 9.0, "whishi": 52.0, "fliers": [68.0, 74.0], "n": 120},
        ],
        showmeans=True,
        varwidth=True,
        unit=" ms",
    )
    boxes_pre = bp_pre.to_spec()["cells"][0]["boxes"]
    assert [b["label"] for b in boxes_pre] == ["Edge EU", "Edge US"]
    assert boxes_pre[0]["med"] == pytest.approx(12.5)
    assert boxes_pre[1]["flier_count"] == 2


def test_boxplot_dict_multigroup_notch_points_icons_and_whis_percentiles():
    rng = random.Random(123)
    d_gem = [rng.gauss(18.0, 3.2) for _ in range(80)]
    d_cla = [rng.gauss(29.0, 5.0) for _ in range(80)]
    d_gpt = [rng.gauss(34.0, 6.5) for _ in range(80)]

    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")
    ic_gpt = fx.Icon.brand("openai", badge="#ffffff", symbol="◈")

    bp = fx.Boxplot(
        {"Gemini": d_gem, "Claude": d_cla, "GPT": d_gpt},
        whis=(5, 95),
        notch=True,
        points=True,
        showmeans=True,
        icon=[ic_gem, ic_cla, ic_gpt],
        color=["#38bdf8", "#d97757", "#10a37f"],
        orientation="h",
        unit=" ms",
        card_title="Horizontal Raincloud-Lite Boxplot",
    )
    spec = bp.to_spec()
    c = spec["cells"][0]
    assert c["orientation"] == "h"
    assert c["notch"] is True
    assert c["points"] is True
    assert len(c["boxes"]) == 3
    assert all(len(b["jitter_pts"]) == 80 for b in c["boxes"])
    assert ic_gem.id in spec["icons"]


def test_boxplot_get_data_switch_and_all_exports(tmp_path: Path):
    fig = fx.Figure(rows=1, cols=2, title="Boxplot Grid & Exports")
    bp = fig[0, 0].boxplot(
        {"Slow": [40, 45, 50, 55, 60], "Fast": [8, 10, 12, 14, 16], "Mid": [20, 24, 28, 32, 36]},
        color=["#ef4444", "#22c55e", "#38bdf8"],
        points=True,
        showmeans=True,
        unit=" ms",
        card_title="Model Latency",
    ).threshold(y=48.0, label="SLO", color="#f97316")

    fig[0, 1].boxplot(
        [[1, 2, 3, 4, 9], [2, 5, 6, 7, 8]],
        labels=["Batch A", "Batch B"],
        orientation="h",
        notch=True,
    )

    # .get_data() extracts MorphItems valued by median -> sort & .switch() glides boxes!
    items = bp.get_data()
    assert [it.label for it in items] == ["Slow", "Fast", "Mid"]
    assert [it.value for it in items] == pytest.approx([50.0, 12.0, 28.0])
    bp.switch(sorted(items))
    assert [it.label for it in bp.get_data()] == ["Fast", "Mid", "Slow"]

    for ext in ("png", "svg", "html", "txt"):
        out = tmp_path / f"box.{ext}"
        fig.save(out)
        assert out.exists() and out.stat().st_size > 150

    tui_str = fig.to_text(ansi=True, width=84)
    assert "Model Latency" in tui_str


def test_boxplot_dynamic_callable_and_generator_gif(tmp_path: Path):
    bp_dyn = fx.Boxplot(
        lambda t: {
            "Worker 0": [20.0 + 6.0 * math.sin(t + k * 0.4) for k in range(18)],
            "Worker 1": [32.0 + 8.0 * math.cos(t + k * 0.5) for k in range(18)],
        },
        points=True,
        fps=12,
    )
    assert bp_dyn.is_dynamic is True
    p_gif = tmp_path / "box_dyn.gif"
    bp_dyn.save(p_gif, duration=0.5, fps=8, scale=0.6)
    assert p_gif.exists() and p_gif.stat().st_size > 800
