"""Comprehensive TDD test suite for `Ecdf` (`Visual` -> `Axis2D` -> `Ecdf`)."""

from __future__ import annotations

from pathlib import Path
import pytest

import fluxio as fx


def test_ecdf_hierarchy_step_and_segments_modes_ties_complementary_and_dkw_ci():
    assert issubclass(fx.Ecdf, fx.Axis2D)
    assert issubclass(fx.Ecdf, fx.Visual)

    # 1. Exact empirical sorting & tied-value merging in default staircase mode ("step") + DKW 95% band
    ec = fx.Ecdf([8.0, 2.0, 5.0, 5.0], ci=0.95, card_title="Step ECDF + DKW Band")
    cell = ec.to_spec()["cells"][0]
    assert cell["kind"] == "ecdf"
    assert cell["mode"] == "step"
    assert cell["complementary"] is False
    s0 = cell["series"][0]
    assert s0["n"] == 4
    assert s0["x"] == pytest.approx([2.0, 5.0, 8.0])
    assert s0["y"] == pytest.approx([0.25, 0.75, 1.0])
    assert s0["base_val"] == pytest.approx(0.0)
    assert s0["ci_lo"] is not None and s0["ci_hi"] is not None
    assert len(s0["ci_lo"]) == 3 and all(0.0 <= lo <= hi <= 1.0 for lo, hi in zip(s0["ci_lo"], s0["ci_hi"]))

    # 2. Second core mode: points followed by horizontal segments ("segments" / risers=False) + survival CCDF in %
    ec_seg = fx.ecdf(
        {"Flash": [10.0, 20.0, 30.0, 40.0], "Pro": [15.0, 35.0, 55.0, 80.0]},
        mode="segments",
        complementary=True,
        stat="percent",
    )
    c_seg = ec_seg.to_spec()["cells"][0]
    assert c_seg["mode"] == "segments"
    assert c_seg["complementary"] is True
    assert c_seg["stat"] == "percent"
    assert c_seg["series"][0]["base_val"] == pytest.approx(100.0)
    assert c_seg["series"][0]["y"] == pytest.approx([75.0, 50.0, 25.0, 0.0])

    # risers=False shorthand also selects "segments"
    ec_rf = fx.Ecdf([1.0, 2.0, 3.0], risers=False, weights=[1.0, 2.0, 1.0])
    c_rf = ec_rf.to_spec()["cells"][0]
    assert c_rf["mode"] == "segments"
    assert c_rf["series"][0]["y"] == pytest.approx([0.25, 0.75, 1.0])


def test_ecdf_icons_thresholds_orientations_and_all_exports(tmp_path: Path):
    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")

    fig = fx.Figure(rows=1, cols=2, title="ECDF — Staircase vs Points + Horizontal Segments")
    fig[0, 0].ecdf(
        {
            "Gemini Flash": [11, 14, 15, 17, 18, 20, 22, 26],
            "Claude Sonnet": [19, 23, 25, 28, 31, 35, 41, 48],
        },
        mode="step",
        ci=0.95,
        icon=[ic_gem, ic_cla],
        color=["#38bdf8", "#f97316"],
        card_title="Staircase ECDF + 95% DKW",
        xlabel="Latency (ms)",
    ).threshold(y=0.95, label="p95 SLA", color="#ef4444")

    fig[0, 1].ecdf(
        {
            "Seed A": [12, 16, 19, 24, 30, 38],
            "Seed B": [18, 22, 29, 36, 44, 55],
        },
        mode="segments",
        orientation="h",
        card_title="Points + Horizontals (Inverted)",
    )

    for ext in ("png", "svg", "html", "txt"):
        out = tmp_path / f"ecdf.{ext}"
        fig.save(out)
        assert out.exists() and out.stat().st_size > 150

    tui = fig.to_text(ansi=True, width=84)
    assert "Staircase ECDF" in tui


def test_ecdf_dynamic_callable_gif(tmp_path: Path):
    ec_dyn = fx.Ecdf(
        lambda t: {
            "Edge": [10.0 + k * 3.2 + 2.0 * (t % 1.0) for k in range(12)],
            "Cloud": [18.0 + k * 4.5 - 2.5 * (t % 1.0) for k in range(12)],
        },
        mode="segments",
        ci=0.90,
        fps=12,
    )
    assert ec_dyn.is_dynamic is True
    p_gif = tmp_path / "ecdf_dyn.gif"
    ec_dyn.save(p_gif, duration=0.5, fps=8, scale=0.6)
    assert p_gif.exists() and p_gif.stat().st_size > 800
