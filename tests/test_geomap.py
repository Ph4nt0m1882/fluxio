"""Tests for Geomap (`fx.Geomap` / `fx.geomap` / `fig.geomap`): global & local styles, pins, A* routing, enrichment, and exports."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import patch

import pytest

import fluxio as fx


def _sample_local_osm_data() -> dict:
    """Small deterministic urban road + 2.5D building dataset around central Paris."""
    # Nodes:
    # A (0.00, 0.00) -> B (0.005, 0.00) -> C (0.010, 0.00)  [direct avenue, ~730 m]
    # A (0.00, 0.00) -> D (0.005, 0.006) -> C (0.010, 0.00) [northern detour, ~1.5 km]
    # Note: B -> A is blocked if A->B is oneway="yes" in driving mode!
    base_lat, base_lon = 48.8530, 2.3499
    n_a = (base_lat, base_lon)
    n_b = (base_lat, base_lon + 0.005)
    n_c = (base_lat, base_lon + 0.010)
    n_d = (base_lat + 0.006, base_lon + 0.005)
    return {
        "roads": [
            {
                "name": "Rue de Rivoli",
                "highway": "primary",
                "oneway": True,
                "coords": [n_a, n_b, n_c],
            },
            {
                "name": "Boulevard Nord",
                "highway": "secondary",
                "oneway": False,
                "coords": [n_a, n_d, n_c],
            },
        ],
        "buildings": [
            {
                "name": "Pavillon Central",
                "levels": 6,
                "height": 22.0,
                "coords": [
                    (base_lat + 0.0008, base_lon + 0.0015),
                    (base_lat + 0.0008, base_lon + 0.0032),
                    (base_lat + 0.0020, base_lon + 0.0032),
                    (base_lat + 0.0020, base_lon + 0.0015),
                    (base_lat + 0.0008, base_lon + 0.0015),
                ],
            },
            {
                "name": "Tour Est",
                "levels": 11,
                "height": 38.0,
                "coords": [
                    (base_lat - 0.0020, base_lon + 0.0060),
                    (base_lat - 0.0020, base_lon + 0.0078),
                    (base_lat - 0.0007, base_lon + 0.0078),
                    (base_lat - 0.0007, base_lon + 0.0060),
                    (base_lat - 0.0020, base_lon + 0.0060),
                ],
            },
        ],
        "parks": [
            [
                (base_lat + 0.0025, base_lon + 0.0040),
                (base_lat + 0.0025, base_lon + 0.0065),
                (base_lat + 0.0042, base_lon + 0.0065),
                (base_lat + 0.0042, base_lon + 0.0040),
                (base_lat + 0.0025, base_lon + 0.0040),
            ]
        ],
        "water": [
            [
                (base_lat - 0.0032, base_lon - 0.0010),
                (base_lat - 0.0028, base_lon + 0.0110),
            ]
        ],
    }


def test_geomap_hierarchy_global_lowpoly_realistic_and_choropleth() -> None:
    assert issubclass(fx.Geomap, fx.Scene)
    assert issubclass(fx.Geomap, fx.Visual)
    assert not issubclass(fx.Geomap, fx.Axis2D)

    m = fx.geomap(
        {"FR": 92.4, "DEU": 86.0, "United Kingdom": 79.5, "Italie": 71.2},
        scope="global",
        map_style="lowpoly",
        region="europe",
        cmap="viridis",
        unit="%",
        offline=True,
        title="European Coverage",
    )
    m.pin("Paris, France", label="Paris HQ", icon=fx.Icon.lucide("building-2"), color="#38bdf8")
    m.arc("Paris, France", "Berlin, Germany", label="Backbone 400G", color="#f59e0b")

    # Routes are strictly forbidden on non-road 'lowpoly' maps
    with pytest.raises(ValueError, match="lowpoly"):
        m.route(["Paris, France", "Berlin, Germany"])

    spec = m.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "geomap"
    assert cell["scope"] == "global"
    assert cell["map_style"] == "lowpoly"
    assert cell["value_mode"] == "heatmap"
    iso_colored = {c["iso2"]: c for c in cell["countries"] if c["fill"] is not None}
    assert {"FR", "DE", "GB", "IT"}.issubset(iso_colored.keys())
    assert len(cell["pins"]) == 1
    assert cell["pins"][0]["icon_id"] is not None
    assert len(cell["arcs"]) == 1

    # Hardcoded country colors + realistic global road route
    m_real = fx.Geomap(
        {"FR": "#38bdf8", "ES": "#10b981", "DE": "#f59e0b"},
        scope="global",
        map_style="realistic",
        region="europe",
        offline=True,
    )
    m_real.route(["Madrid, Spain", "Paris, France", "Berlin, Germany"], color="#ef4444")
    real_cell = m_real.to_spec()["cells"][0]
    assert real_cell["map_style"] == "realistic"
    assert real_cell["value_mode"] == "categorical"
    assert len(real_cell["routes"]) == 1
    assert real_cell["routes"][0]["distance_km"] > 1200.0


def test_geomap_local_streets_25d_buildings_astar_oneway_and_enrichment(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FLUXIO_CACHE_DIR", str(tmp_path / "cache"))
    osm = _sample_local_osm_data()
    start = (48.8530, 2.3499)
    end = (48.8530, 2.3599)

    city = fx.geomap(
        scope="local",
        map_style="buildings",
        osm_data=osm,
        offline=True,
        card_title="2.5D Delivery Map",
    )
    city.pin(
        start,
        label="Warehouse",
        description="Automated dispatch hub",
        icon=fx.Icon.lucide("package"),
        color="#10b981",
        radius_m=180,
        bubble="always",
    )
    city.pin(end, label="Customer", icon=fx.Icon.lucide("flag"), color="#ef4444")

    # Forward A -> C in driving mode uses direct primary one-way street (~0.73 km)
    city.route([start, end], mode="driving", weight="shortest", label="Forward")
    # Reverse C -> A in driving mode must respect one-way and take Boulevard Nord (~1.5 km)!
    city.route([end, start], mode="driving", weight="shortest", label="Return Driving")
    # Reverse C -> A in walking mode ignores vehicle one-way and takes the short direct path!
    city.route([end, start], mode="walking", weight="shortest", label="Return Walking")

    spec = city.to_spec()
    cell = spec["cells"][0]
    assert cell["scope"] == "local"
    assert cell["map_style"] == "buildings"
    assert len(cell["buildings"]) == 2
    assert len(cell["routes"]) == 3
    d_fwd = cell["routes"][0]["distance_km"]
    d_rev_drive = cell["routes"][1]["distance_km"]
    d_rev_walk = cell["routes"][2]["distance_km"]
    assert d_fwd < 0.9
    assert d_rev_drive > d_fwd * 1.4
    assert abs(d_rev_walk - d_fwd) < 0.05

    # Test opt-in Google Places enrichment when enrich=True + GOOGLE_MAPS_API_KEY
    fake_google_resp = {
        "places": [
            {
                "displayName": {"text": "Tour Eiffel"},
                "formattedAddress": "Av. Gustave Eiffel, 75007 Paris, France",
                "rating": 4.7,
                "userRatingCount": 392000,
                "primaryTypeDisplayName": {"text": "Monument"},
                "websiteUri": "https://www.toureiffel.paris",
                "regularOpeningHours": {"openNow": True, "weekdayDescriptions": ["Monday: 9:00 AM – 11:45 PM"]},
                "editorialSummary": {"text": "Iconic 1889 wrought-iron lattice tower on the Champ de Mars."},
            }
        ]
    }
    with patch("fluxio.charts._geo_engine._http_json_request", return_value=fake_google_resp):
        m_enr = fx.geomap(scope="local", map_style="streets", osm_data=osm, enrich=True, google_api_key="test-key")
        m_enr.pin("Eiffel Tower, Paris", bubble="always")
        enr_pin = m_enr.to_spec()["cells"][0]["pins"][0]
        assert enr_pin["label"] == "Tour Eiffel"
        assert enr_pin["rating"] == 4.7
        assert enr_pin["review_count"] == 392000
        assert "1889" in enr_pin["description"]
        assert enr_pin["category"] == "Monument"


def test_geomap_figure_grid_animated_route_and_all_exports(tmp_path: Path) -> None:
    fig = fx.Figure(rows=1, cols=2, size=(1100, 480), title="Global & Local Geo Intelligence")
    fig[0, 0].geomap(
        {"FR": 95, "DE": 88, "GB": 82, "IT": 74, "ES": 79},
        scope="global",
        map_style="lowpoly",
        region="europe",
        unit="%",
        offline=True,
        card_title="EU Edge Nodes",
    ).pin("Paris, France", label="Paris", icon=fx.Icon.lucide("server"), color="#38bdf8")

    local_map = fig[0, 1].geomap(
        scope="local",
        map_style="buildings",
        osm_data=_sample_local_osm_data(),
        offline=True,
        card_title="Last-Mile Autonomous Route",
    )
    local_map.pin((48.8530, 2.3499), label="Hub", icon=fx.Icon.lucide("warehouse"), color="#10b981", bubble="always")
    local_map.pin((48.8530, 2.3599), label="Dropoff", icon=fx.Icon.lucide("map-pin"), color="#f43f5e")
    local_map.route([(48.8530, 2.3499), (48.8530, 2.3599)], animate=True, color="#38bdf8")

    p_png = fig.save(tmp_path / "geomap.png")
    p_svg = fig.save(tmp_path / "geomap.svg")
    p_html = fig.save(tmp_path / "geomap.html", duration=1.0, fps=10)
    p_json = fig.save(tmp_path / "geomap.json", duration=1.0, fps=10)
    p_gif = fig.save(tmp_path / "geomap.gif", duration=0.8, fps=8, scale=0.75)
    tui = fig.to_text(ansi=False, width=96)

    assert p_png.stat().st_size > 15_000
    svg_txt = p_svg.read_text(encoding="utf-8")
    assert "<svg" in svg_txt and "Last-Mile Autonomous Route" in svg_txt
    assert p_html.stat().st_size > 50_000
    spec_json = json.loads(p_json.read_text(encoding="utf-8"))
    assert spec_json["dynamic"] is True
    assert spec_json["cells"][1]["routes"][0]["frames"] is not None
    assert p_gif.stat().st_size > 5_000
    assert "EU Edge Nodes" in tui and "Last-Mile" in tui
