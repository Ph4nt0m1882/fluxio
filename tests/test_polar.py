from __future__ import annotations

import math

import pytest
from PIL import Image

import fluxio as fx


def test_polar_hierarchy_curves_and_theta_conventions():
    theta = [2.0 * math.pi * i / 72 for i in range(73)]
    r_rose = [1.0 + 0.5 * math.cos(3.0 * t) for t in theta]

    p = fx.polar(theta, r_rose, fill=True, card_title="3-Petal Rose")
    assert isinstance(p, fx.Polar)
    assert isinstance(p, fx.Polar2D)
    assert isinstance(p, fx.Visual)

    spec = p.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "polar"
    assert cell["theta_unit"] == "rad"
    assert cell["start_angle"] == 0.0  # East = 0 deg default
    assert cell["clockwise"] is False
    assert len(cell["layers"]) == 1
    assert cell["layers"][0]["type"] == "line"
    assert len(cell["layers"][0]["theta"]) == 73

    # Compass / North-clockwise degree convention
    p_comp = fx.polar(
        [0, 90, 180, 270],
        [4.0, 2.5, 3.0, 5.0],
        mode="bar",
        theta_unit="deg",
        theta_zero="N",
        clockwise=True,
        compass=True,
        inner_radius=0.18,
    )
    c_cell = p_comp.to_spec()["cells"][0]
    assert c_cell["start_angle"] == 90.0
    assert c_cell["clockwise"] is True
    assert c_cell["compass"] is True
    assert abs(c_cell["inner_radius"] - 0.18) < 1e-6
    assert c_cell["layers"][0]["type"] == "bar"

    with pytest.raises(ValueError):
        fx.polar(theta, r_rose, mode="invalid_mode")
    with pytest.raises(ValueError):
        fx.polar(theta, r_rose, theta_unit="grads")
    with pytest.raises(ValueError):
        fx.polar(theta, r_rose, theta_zero="NE")


def test_polar_superposition_bars_scatter_thresholds_and_projection(tmp_path):
    # 1. Multi-layer superposition: polar bars + curve + scatter + radial threshold
    angles_deg = [i * 30.0 for i in range(12)]
    wind_low = [3.0 + 1.5 * math.sin(math.radians(a)) for a in angles_deg]
    wind_high = [1.5 + 1.0 * math.cos(math.radians(2 * a)) for a in angles_deg]

    fig = fx.Figure(rows=1, cols=3, title="Polar Coordinates Suite", size=(960, 360))

    # Wind rose via fig.bar(..., projection="polar") + stacked bar superposition
    rose = fig[0, 0].bar(
        angles_deg,
        wind_low,
        projection="polar",
        theta_unit="deg",
        theta_zero="N",
        clockwise=True,
        compass=True,
        color="#38bdf8",
        label="5–15 kt",
        card_title="Wind Rose",
    )
    assert isinstance(rose, fx.Polar)
    rose.bar(angles_deg, wind_high, bottom=wind_low, color="#f59e0b", label="15+ kt")
    rose.threshold(r=5.5, label="Gale", color="#f43f5e")

    # Polar scatter with radius-scaled dots via fig.scatter(..., projection="polar")
    sc_th = [i * 0.35 for i in range(28)]
    sc_r = [1.0 + 0.14 * i for i in range(28)]
    sc_s = [4.0 + 0.45 * i for i in range(28)]
    sc = fig[0, 1].scatter(
        sc_th,
        sc_r,
        s=sc_s,
        c=sc_r,
        cmap="plasma",
        projection="polar",
        card_title="Polar Scatter",
    )
    assert isinstance(sc, fx.Polar)

    # Polar curve via fig.plot(..., projection="polar") + superposed envelope
    th = [2.0 * math.pi * i / 120 for i in range(121)]
    r1 = [1.0 + 0.65 * math.cos(4.0 * t) for t in th]
    r2 = [0.65 + 0.35 * math.sin(2.0 * t) for t in th]
    pl = fig[0, 2].plot(th, r1, projection="polar", fill=True, color="#10b981", label="Lobe A", card_title="Antenna Lobes")
    assert isinstance(pl, fx.Polar)
    pl.plot(th, r2, fill=True, color="#a855f7", label="Lobe B")

    spec = fig.to_spec()
    assert len(spec["cells"][0]["layers"]) == 2
    assert len(spec["cells"][0]["thresholds"]) == 1
    assert spec["cells"][1]["layers"][0]["type"] == "scatter"
    assert len(spec["cells"][2]["layers"]) == 2

    png_p = fig.save(tmp_path / "polar.png", scale=1.0)
    svg_p = fig.save(tmp_path / "polar.svg")
    html_p = fig.save(tmp_path / "polar.html")
    txt_p = fig.save(tmp_path / "polar.txt")
    with Image.open(png_p) as im:
        assert im.size == (960, 360)
    assert "Wind Rose" in svg_p.read_text(encoding="utf-8")
    assert '"polar"' in html_p.read_text(encoding="utf-8")
    assert "Wind Rose" in txt_p.read_text(encoding="utf-8")


def test_polar_dynamic_callable_gif(tmp_path):
    def rotating_lobe(t: float):
        th = [2.0 * math.pi * i / 60 for i in range(61)]
        r = [1.0 + 0.6 * math.cos(3.0 * (a - 2.0 * math.pi * t)) for a in th]
        return (th, r)

    p = fx.polar(rotating_lobe, fill=True, color="#38bdf8", size=(400, 360), card_title="Rotating Lobe")
    gif_p = p.save(tmp_path / "polar_live.gif", duration=0.4, fps=5)
    assert gif_p.exists() and gif_p.stat().st_size > 1000
