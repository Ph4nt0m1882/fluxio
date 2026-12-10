"""TDD tests for unified `fx.Gauge` (`Indicator` family) — radial arc & linear bar/LCD gauge."""

from __future__ import annotations

import math
from pathlib import Path

import fluxio as fx
from fluxio.charts.base import Visual
from fluxio.charts.families import Indicator
from fluxio.charts.gauge import Gauge, resolve_gauge_threshold_color


def test_gauge_hierarchy_and_modes() -> None:
    assert issubclass(Gauge, Indicator)
    assert issubclass(Gauge, Visual)

    g_rad = fx.gauge(
        78.4,
        min=0,
        max=100,
        unit="%",
        thresholds={0: "#22c55e", 70: "#f59e0b", 85: "#ef4444"},
        needle=True,
        label="GPU Load",
    )
    spec_r = g_rad.to_spec()["cells"][0]
    assert spec_r["kind"] == "gauge"
    assert spec_r["mode"] == "radial"
    assert spec_r["needle"] is True
    assert spec_r["min"] == 0.0
    assert spec_r["max"] == 100.0
    assert len(spec_r["items"]) == 1
    assert math.isclose(spec_r["items"][0]["value"], 78.4)
    assert spec_r["items"][0]["color"] == "#f59e0b"

    # Linear bar gauge via `bar_gauge()` alias
    g_bar = fx.bar_gauge(
        {"CPU": 42, "RAM": 74, "GPU": 92},
        min=0,
        max=100,
        unit="%",
        bar_style="lcd",
        orientation="h",
        thresholds=[(0, "#22c55e"), (70, "#f59e0b"), (85, "#ef4444")],
        label="Cluster",
    )
    spec_b = g_bar.to_spec()["cells"][0]
    assert spec_b["kind"] == "gauge"
    assert spec_b["mode"] == "bar"
    assert spec_b["bar_style"] == "lcd"
    assert spec_b["orientation"] == "h"
    assert [it["label"] for it in spec_b["items"]] == ["CPU", "RAM", "GPU"]
    assert [it["color"] for it in spec_b["items"]] == ["#22c55e", "#f59e0b", "#ef4444"]


def test_threshold_color_resolution() -> None:
    ths = [{"value": 0.0, "color": "#22c55e"}, {"value": 60.0, "color": "#f59e0b"}, {"value": 85.0, "color": "#ef4444"}]
    assert resolve_gauge_threshold_color(10.0, ths, "#38bdf8") == "#22c55e"
    assert resolve_gauge_threshold_color(60.0, ths, "#38bdf8") == "#f59e0b"
    assert resolve_gauge_threshold_color(95.0, ths, "#38bdf8") == "#ef4444"
    assert resolve_gauge_threshold_color(-5.0, ths, "#38bdf8") == "#38bdf8"


def test_gauge_dynamic_callable_and_generator() -> None:
    fig = fx.Figure(1, 2)
    g1 = fig[0, 0].gauge(lambda t: 50.0 + 40.0 * math.sin(t), min=0, max=100, unit="%", label="Live Sine")
    gen = ({"A": 20 + i * 10, "B": 80 - i * 5} for i in range(5))
    g2 = fig[0, 1].bar_gauge(gen, min=0, max=100, bar_style="gradient", label="Gen")

    assert g1.is_dynamic
    assert g2.is_dynamic

    spec = fig.to_spec(bake_duration=0.2)
    c1, c2 = spec["cells"][0], spec["cells"][1]
    assert c1["dynamic"] is True
    assert isinstance(c1["frames"], list) and len(c1["frames"]) >= 2
    assert c2["dynamic"] is True
    assert isinstance(c2["frames"], list) and len(c2["frames"]) >= 2


def test_gauge_exports_and_tui(tmp_path: Path) -> None:
    fig = fx.Figure(1, 2, title="Gauge Exports", size=(920, 440))
    fig[0, 0].gauge(
        76.5,
        min=0,
        max=100,
        unit="%",
        thresholds={0: "#22c55e", 70: "#f59e0b", 85: "#ef4444"},
        needle=True,
        label="GPU Utilization",
    )
    fig[0, 1].bar_gauge(
        {"CPU": 48, "RAM": 72, "GPU": 91},
        min=0,
        max=100,
        unit="%",
        bar_style="lcd",
        thresholds={0: "#22c55e", 70: "#f59e0b", 85: "#ef4444"},
        icons=[fx.Icon.lucide("cpu"), fx.Icon.lucide("database"), fx.Icon.lucide("zap")],
        label="Cluster Nodes",
    )

    png = tmp_path / "gauge.png"
    svg = tmp_path / "gauge.svg"
    html_file = tmp_path / "gauge.html"
    fig.save(png)
    fig.save(svg)
    fig.save(html_file)

    assert png.exists() and png.stat().st_size > 2000
    assert svg.exists() and "GPU Utilization" in svg.read_text(encoding="utf-8")
    assert html_file.exists() and "gauge" in html_file.read_text(encoding="utf-8")

    ansi = fig.to_text(width=100)
    assert "GPU Utilization" in ansi
    assert "Cluster Nodes" in ansi


def test_concentric_multi_ring_reference_gauge(tmp_path: Path) -> None:
    g = fx.gauge(
        {"Target": 78, "Node A": 64, "Node B": 91},
        min=0,
        max=100,
        unit="%",
        reference="Target",
        label="Concentric Comparator",
    )
    spec = g.to_spec()["cells"][0]
    assert spec["mode"] == "radial"
    assert spec["concentric"] is True
    assert spec["reference"] == "Target"
    assert len(spec["items"]) == 3
    png = tmp_path / "concentric.png"
    g.save(png)
    assert png.exists() and png.stat().st_size > 1500
