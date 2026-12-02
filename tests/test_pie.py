"""Comprehensive TDD test suite for Grafana-style `Pie` / Donut chart (`Visual` -> `Polar2D` -> `Pie`)."""

from __future__ import annotations

from pathlib import Path

import pytest

import fluxio as fx


def test_pie_hierarchy_inputs_donut_geometry_and_explode():
    assert issubclass(fx.Pie, fx.Polar2D)
    assert issubclass(fx.Pie, fx.Visual)
    ancestors = [cls for cls in fx.Pie.__mro__ if cls is not object]
    assert ancestors == [fx.Pie, fx.Polar2D, fx.Visual]

    # 1. Dict shorthand + Grafana donut=True + explode dict
    p = fx.Pie(
        {"Compute": 50.0, "Storage": 30.0, "Network": 20.0},
        donut=True,
        explode={"Compute": 0.08},
        center_label="Cluster",
        unit=" GB",
        precision=1,
    )
    spec = p.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "pie"
    assert cell["inner_radius"] == pytest.approx(0.58)
    assert cell["center_label"] == "Cluster"
    assert len(cell["slices"]) == 3
    shares = [s["share"] for s in cell["slices"]]
    assert shares == pytest.approx([0.50, 0.30, 0.20])
    assert sum(s["end_deg"] - s["start_deg"] for s in cell["slices"]) == pytest.approx(-360.0)
    assert cell["slices"][0]["explode"] == pytest.approx(0.08)
    assert cell["slices"][1]["explode"] == pytest.approx(0.0)

    # 2. Functional alias + wedge_width + counter-clockwise
    p2 = fx.pie([40, 60], labels=["Hit", "Miss"], wedge_width=0.35, clockwise=False)
    c2 = p2.to_spec()["cells"][0]
    assert c2["inner_radius"] == pytest.approx(0.65)
    assert c2["clockwise"] is False
    assert sum(s["end_deg"] - s["start_deg"] for s in c2["slices"]) == pytest.approx(360.0)


def test_pie_fluid_value_update_progressively_expands_other_slices():
    """Modifying a single slice's value must smoothly shrink it while progressively expanding others (zero teleportation)."""
    p = fx.Pie({"API": 60.0, "DB": 20.0, "Cache": 20.0})
    # Shrink ONLY 'API' from 60 -> 10; 'DB' and 'Cache' stay at 20 raw, so their shares must grow 20% -> 40% progressively!
    p.update({"API": 10.0}, step_duration=1.0)

    assert p.is_dynamic is True
    # Static settled snapshot (t=0, bake_duration=None) shows final settled proportions
    settled = p.to_spec()["cells"][0]["slices"]
    assert [s["share"] for s in settled] == pytest.approx([0.20, 0.40, 0.40])

    # Baked animation across 25 frames: check continuous monotonic progression & zero teleportation
    baked = p.to_spec(bake_duration=1.2)["cells"][0]
    frames = baked["frames"]
    assert frames is not None and len(frames) >= 20

    api_shares = [fr["slices"][0]["share"] for fr in frames]
    db_shares = [fr["slices"][1]["share"] for fr in frames]
    cache_shares = [fr["slices"][2]["share"] for fr in frames]

    # Frame 0 starts at initial state [0.60, 0.20, 0.20]; final frames settle at [0.20, 0.40, 0.40]
    assert api_shares[0] == pytest.approx(0.60, abs=1e-3)
    assert db_shares[0] == pytest.approx(0.20, abs=1e-3)
    assert api_shares[-1] == pytest.approx(0.20, abs=1e-3)
    assert db_shares[-1] == pytest.approx(0.40, abs=1e-3)
    assert cache_shares[-1] == pytest.approx(0.40, abs=1e-3)

    # Mid-transition frames MUST sit strictly in-between (no jump!) and sum to 100% at every single frame
    assert any(0.32 < sh < 0.48 for sh in api_shares)
    assert any(0.26 < sh < 0.34 for sh in db_shares)
    for i in range(len(frames)):
        total_sh = api_shares[i] + db_shares[i] + cache_shares[i]
        assert total_sh == pytest.approx(1.0, abs=1e-5)
        if i > 0:
            # Monotonic shrink on API, monotonic progressive growth on DB & Cache, small per-frame delta!
            assert api_shares[i] <= api_shares[i - 1] + 1e-6
            assert db_shares[i] >= db_shares[i - 1] - 1e-6
            assert cache_shares[i] >= cache_shares[i - 1] - 1e-6
            assert abs(api_shares[i] - api_shares[i - 1]) < 0.08


def test_pie_discontinuous_callable_and_generator_smooth_out_step_jumps(tmp_path: Path):
    """Even when a user's callable `f(t)` or generator yields an abrupt jump, baked frames smoothly glide without teleporting."""
    p_jump = fx.Pie(
        lambda t: {"Primary": 80.0, "Replica A": 10.0, "Replica B": 10.0}
        if t < 0.4
        else {"Primary": 20.0, "Replica A": 40.0, "Replica B": 40.0},
        donut=True,
        fps=24,
    )
    spec = p_jump.to_spec(bake_duration=1.4)
    frames = spec["cells"][0]["frames"]
    assert frames is not None and len(frames) >= 24

    prim_shares = [fr["slices"][0]["share"] for fr in frames]
    # No single frame jump may exceed 0.15 despite the raw 0.80 -> 0.20 (0.60) step discontinuity!
    max_step_delta = max(abs(prim_shares[i] - prim_shares[i - 1]) for i in range(1, len(prim_shares)))
    assert max_step_delta < 0.15
    assert prim_shares[-1] == pytest.approx(0.20, abs=0.02)

    p_gif = tmp_path / "pie_smooth.gif"
    p_jump.save(p_gif, duration=1.0, fps=12, scale=0.6)
    assert p_gif.exists() and p_gif.stat().st_size > 800


def test_pie_icons_get_data_switch_variants_and_exports(tmp_path: Path):
    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")
    ic_gpt = fx.Icon.brand("openai", badge="#ffffff", symbol="◈")

    fig = fx.Figure(rows=1, cols=2, title="Pie & Donut — Token Share & Cost Breakdown")
    p_left = fig[0, 0].pie(
        {"GPT": 22.0, "Gemini": 51.0, "Claude": 27.0},
        icon=[ic_gpt, ic_gem, ic_cla],
        color=["#10a37f", "#38bdf8", "#f97316"],
        callout=True,
        card_title="Model Share",
    )
    fig[0, 1].style(variant="reverse", accent="#059669").pie(
        [45, 35, 20],
        labels=["GPU", "CPU", "RAM"],
        donut=True,
        legend="bottom",
        card_title="Infra Donut",
    )

    items = p_left.get_data()
    assert [it.label for it in items] == ["GPT", "Gemini", "Claude"]
    p_left.switch(sorted(items, reverse=True))
    assert [it.label for it in p_left.get_data()] == ["Gemini", "Claude", "GPT"]

    for ext in ("png", "svg", "html", "txt"):
        out = tmp_path / f"pie_export.{ext}"
        fig.save(out)
        assert out.exists() and out.stat().st_size > 150

    tui_str = fig.to_text(ansi=True, width=88)
    assert "Model Share" in tui_str
    assert "Gemini" in tui_str
