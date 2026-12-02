"""Comprehensive TDD test suite for `Eventplot` (`Visual` -> `Axis2D` -> `Eventplot`)."""

from __future__ import annotations

import math
from pathlib import Path
import pytest

import fluxio as fx


def test_eventplot_hierarchy_lanes_weights_cmap_and_rate_curve():
    assert issubclass(fx.Eventplot, fx.Axis2D)
    assert issubclass(fx.Eventplot, fx.Visual)

    ep = fx.Eventplot(
        {
            "API 500": [1.2, 4.5, 4.7, 4.9, 8.1],
            "DB Lock": [4.4, 4.6, 4.8],
            "GC Pause": [2.0, 6.5],
        },
        rate=True,
        track=True,
        unit=" s",
        card_title="Incident Burst Raster",
    )
    spec = ep.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "eventplot"
    assert cell["orientation"] == "h"
    assert cell["track"] is True
    assert cell["rate"] is True
    assert len(cell["lanes"]) == 3
    assert len(cell["rate_x"]) == 64 and max(cell["rate_y"]) == pytest.approx(1.0, rel=1e-3)

    # Single lane with per-event severity weights + cmap
    ep_w = fx.eventplot(
        [0.5, 1.5, 2.8, 4.0],
        weights=[10.0, 50.0, 95.0, 20.0],
        cmap="plasma",
        orientation="v",
        label="Spikes",
    )
    c_w = ep_w.to_spec()["cells"][0]
    assert c_w["orientation"] == "v"
    assert c_w["lanes"][0]["event_colors"] is not None
    assert len(c_w["lanes"][0]["event_colors"]) == 4


def test_eventplot_icons_get_data_switch_and_all_exports(tmp_path: Path):
    ic_py = fx.Icon.brand("python", badge="#ffffff", symbol="P")
    ic_pg = fx.Icon.brand("postgresql", badge="#ffffff", symbol="D")
    ic_rd = fx.Icon.brand("redis", badge="#ffffff", symbol="R")

    fig = fx.Figure(rows=1, cols=2, title="Eventplot Grid & Exports")
    ep = fig[0, 0].eventplot(
        {
            "Python": [0.8, 2.1, 3.4, 5.2, 6.8, 7.1],
            "Redis": [1.5, 4.9],
            "Postgres": [2.0, 3.3, 5.1, 7.0],
        },
        icon=[ic_py, ic_rd, ic_pg],
        color=["#38bdf8", "#ef4444", "#22c55e"],
        rate=True,
        unit=" s",
        card_title="Service Spikes",
    ).threshold(x=5.0, label="Deploy", color="#f97316")

    fig[0, 1].eventplot(
        [[1.0, 2.2, 4.5], [0.5, 3.1, 3.8, 4.9]],
        labels=["Ch 0", "Ch 1"],
        orientation="v",
    )

    # .get_data() extracts MorphItems valued by event count -> sort & .switch() glides lanes!
    items = ep.get_data()
    assert [it.value for it in items] == pytest.approx([6.0, 2.0, 4.0])
    ep.switch(sorted(items, reverse=True))
    assert [it.label for it in ep.get_data()] == ["Python", "Postgres", "Redis"]

    for ext in ("png", "svg", "html", "txt"):
        out = tmp_path / f"ev.{ext}"
        fig.save(out)
        assert out.exists() and out.stat().st_size > 150

    tui_str = fig.to_text(ansi=True, width=84)
    assert "Service Spikes" in tui_str


def test_eventplot_dynamic_callable_gif(tmp_path: Path):
    ep_dyn = fx.Eventplot(
        lambda t: {
            "Core 0": [(t + k * 0.7) % 5.0 for k in range(6)],
            "Core 1": [(t * 1.3 + k * 0.9) % 5.0 for k in range(5)],
        },
        rate=True,
        xlim=(0.0, 5.0),
        fps=12,
    )
    assert ep_dyn.is_dynamic is True
    p_gif = tmp_path / "ev_dyn.gif"
    ep_dyn.save(p_gif, duration=0.5, fps=8, scale=0.6)
    assert p_gif.exists() and p_gif.stat().st_size > 800
