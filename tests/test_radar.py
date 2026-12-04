"""Tests for `fx.Radar` / `fx.radar` / `fig.radar` (`Polar2D` family: multi-series spider/radar chart,
polygon/circle web, linear/smooth closed curves, heterogeneous per-axis ranges, `fx.Icon` axis badges,
target `.threshold(...)` rings, `.get_data()` / `.switch(...)` angular morphing, and all exports)."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image as PILImage
import pytest

import fluxio as fx


def test_radar_hierarchy_single_and_multiseries_inputs():
    r1 = fx.Radar(
        {"Auth": 40, "Network": 82, "Crypto": 91, "Firmware": 55, "Audit": 68},
        rlim=(0, 100),
        unit="%",
        title="OT Security Posture",
    )
    assert isinstance(r1, fx.Radar)
    assert isinstance(r1, fx.Polar2D)
    assert isinstance(r1, fx.Visual)
    assert not isinstance(r1, fx.Axis2D)

    spec1 = r1.to_spec()
    c1 = spec1["cells"][0]
    assert c1["kind"] == "radar"
    assert c1["grid_shape"] == "polygon"
    assert c1["curve"] == "linear"
    assert len(c1["axes"]) == 5
    assert [ax["label"] for ax in c1["axes"]] == ["Auth", "Network", "Crypto", "Firmware", "Audit"]
    assert len(c1["series"]) == 1
    assert c1["series"][0]["values"] == [40.0, 82.0, 91.0, 55.0, 68.0]
    assert c1["series"][0]["norms"] == pytest.approx([0.40, 0.82, 0.91, 0.55, 0.68])

    # Multi-series dict + chained `.radar(...)`
    axes = ["Auth", "Network", "Crypto", "Firmware", "Monitoring"]
    r2 = fx.radar(
        axes,
        {
            "Legacy OT": [25, 40, 20, 30, 15],
            "Hardened": [92, 88, 95, 85, 90],
        },
        color=["#f43f5e", "#10b981"],
        rlim=(0, 100),
        grid_shape="circle",
        curve="smooth",
    )
    r2.radar([70, 75, 80, 72, 68], label="Baseline", color="#38bdf8", linestyle="dashed", fill=False)
    c2 = r2.to_spec()["cells"][0]
    assert c2["grid_shape"] == "circle"
    assert c2["curve"] == "smooth"
    assert len(c2["series"]) == 3
    assert [s["label"] for s in c2["series"]] == ["Legacy OT", "Hardened", "Baseline"]
    assert c2["series"][2]["fill"] is False
    assert c2["series"][2]["linestyle"] == "dashed"


def test_radar_heterogeneous_and_inverted_axis_ranges():
    # Latency: lower is better (200 -> 0 ms), Uptime: (95 -> 100 %), Score: (0 -> 10)
    r = fx.radar(
        ["Latency", "Uptime", "Throughput", "Score"],
        {"Edge v2": [20.0, 99.5, 850.0, 9.0]},
        ranges={
            "Latency": (200.0, 0.0, " ms"),
            "Uptime": (95.0, 100.0, "%"),
            "Throughput": (0.0, 1000.0, " MB/s"),
            "Score": (0.0, 10.0, "/10"),
        },
    )
    cell = r.to_spec()["cells"][0]
    assert cell["heterogeneous_ranges"] is True
    norms = cell["series"][0]["norms"]
    # Latency 20 on (200 -> 0) => (20 - 200) / (0 - 200) = 0.90!
    assert norms[0] == pytest.approx(0.90)
    # Uptime 99.5 on (95 -> 100) => 4.5 / 5.0 = 0.90!
    assert norms[1] == pytest.approx(0.90)
    assert norms[2] == pytest.approx(0.85)
    assert norms[3] == pytest.approx(0.90)
    assert cell["axes"][0]["unit"] == " ms"


def test_radar_icons_thresholds_switch_morph_and_validation(tmp_path: Path):
    with pytest.raises(ValueError, match="at least 3"):
        fx.radar({"OnlyA": 10, "OnlyB": 20})

    icons = [
        fx.Icon.lucide("lock", badge="#1e293b", force_color="#38bdf8"),
        fx.Icon.lucide("wifi", badge="#1e293b", force_color="#10b981"),
        fx.Icon.lucide("shield", badge="#1e293b", force_color="#a855f7"),
        fx.Icon.lucide("cpu", badge="#1e293b", force_color="#f97316"),
    ]
    r = fx.radar(
        {"Auth": 62, "Net": 91, "Crypto": 78, "CPU": 49},
        icon=icons,
        rlim=(0, 100),
        show_values=True,
        unit="%",
    ).threshold(80, label="Min SLA", color="#f59e0b")

    # Slot-gliding morphose: sort axes descending by score
    items = r.get_data()
    assert len(items) == 4
    r.switch(sorted(items, reverse=True))

    # Static spec shows settled sorted slots
    c_static = r.to_spec()["cells"][0]
    assert len(c_static["thresholds"]) == 1
    assert c_static["thresholds"][0]["label"] == "Min SLA"
    assert len(c_static["icons"]) == 4
    # Net (91) moved from index 1 to slot 0.0!
    net_ax = next(ax for ax in c_static["axes"] if ax["label"] == "Net")
    assert net_ax["slot"] == pytest.approx(0.0)

    # Mid-morph frame interpolates fractional angular slots
    c_mid = r.to_spec(t=0.2)["cells"][0]
    net_mid = next(ax for ax in c_mid["axes"] if ax["label"] == "Net")
    assert 0.0 < net_mid["slot"] < 1.0

    gif_p = r.save(tmp_path / "radar_morph.gif", duration=0.6, fps=10, scale=0.8)
    assert gif_p.exists() and gif_p.stat().st_size > 1000


def test_radar_subplot_variants_and_all_exports(tmp_path: Path):
    fig = fx.Figure(rows=1, cols=2, title="Radar Suite — Classic & Reverse", size=(820, 430))
    fig[0, 0].style(accent="#38bdf8", accent_side="left").radar(
        ["Auth", "Network", "Crypto", "Firmware", "Logs"],
        {"Before": [30, 45, 25, 35, 20], "After": [90, 86, 94, 82, 88]},
        color=["#f43f5e", "#10b981"],
        rlim=(0, 100),
        card_title="Polygon Web",
    ).threshold(75, label="Target", color="#eab308")

    fig[0, 1].style(variant="reverse", accent="#0f766e", accent_side="right").radar(
        {"Speed": 88, "Memory": 76, "Energy": 92, "Safety": 95, "DX": 84},
        grid_shape="circle",
        curve="smooth",
        rlim=(0, 100),
        show_values=True,
        card_title="Circular Smooth Radar",
    )

    p_png = fig.save(tmp_path / "radar.png", scale=1.5)
    p_svg = fig.save(tmp_path / "radar.svg")
    p_html = fig.save(tmp_path / "radar.html")
    p_json = fig.save(tmp_path / "radar.json")
    txt = fig.to_text(ansi=True, width=76)

    assert p_png.stat().st_size > 2000
    with PILImage.open(p_png) as im:
        assert im.size == (int(820 * 1.5), int(430 * 1.5))
    svg_src = p_svg.read_text(encoding="utf-8")
    assert "<svg" in svg_src and "<polygon" in svg_src or "<path" in svg_src
    assert p_html.stat().st_size > 4000
    assert p_json.stat().st_size > 1000
    assert "Radar Suite" in txt


def test_radar_dynamic_callable_and_generator(tmp_path: Path):
    dyn = fx.radar(
        lambda t: {
            "N": 60 + 30 * math.sin(t * math.pi),
            "E": 60 + 30 * math.cos(t * math.pi),
            "S": 55 + 25 * math.sin(t * math.pi + 1.0),
            "W": 65 + 20 * math.cos(t * math.pi + 1.0),
        },
        rlim=(0, 100),
        size=(440, 340),
        fps=10,
    )
    assert dyn.is_dynamic is True
    spec = dyn.to_spec(bake_duration=0.5)
    assert spec["cells"][0]["frames"] is not None
    assert len(spec["cells"][0]["frames"]) >= 2
