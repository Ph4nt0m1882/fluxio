"""TDD tests for Section 9 temporal & financial charts: `StateTimeline`, `StatusHistory`, and `Candlestick` with `prediction=` support."""

from __future__ import annotations

from pathlib import Path

import fluxio as fx
from fluxio.charts.base import Visual
from fluxio.charts.families import Axis2D
from fluxio.charts.state_timeline import StateTimeline
from fluxio.charts.status_history import StatusHistory
from fluxio.charts.candlestick import Candlestick


def test_section9_hierarchy_and_prediction_concatenation() -> None:
    assert issubclass(StateTimeline, Axis2D)
    assert issubclass(StatusHistory, Axis2D)
    assert issubclass(Candlestick, Axis2D)
    assert issubclass(StateTimeline, Visual)

    # 1. StateTimeline with prediction
    st = fx.state_timeline(
        {
            "API": [(0, 4, "OK"), (4, 6, "WARN"), (6, 10, "OK")],
            "DB": [(0, 8, "OK"), (8, 10, "ERR")],
        },
        prediction={
            "API": [(10, 13, "OK"), (13, 15, "WARN")],
            "DB": [(10, 12, "WARN"), (12, 15, "OK")],
        },
        colors={"OK": "#22c55e", "WARN": "#f59e0b", "ERR": "#ef4444"},
        label="Cluster States",
    )
    sp = st.to_spec()["cells"][0]
    assert sp["kind"] == "state_timeline"
    assert sp["prediction_start"] == 10.0
    assert len(sp["lanes"]) == 2
    api_segs = sp["lanes"][0]["segments"]
    assert len(api_segs) == 5
    assert api_segs[2]["predicted"] is False
    assert api_segs[3]["predicted"] is True
    assert api_segs[3]["start"] == 10.0

    # 2. StatusHistory with prediction
    sh = fx.status_history(
        {
            "Auth": ["OK", "OK", "WARN", "OK"],
            "Queue": ["OK", "ERR", "WARN", "OK"],
        },
        prediction={
            "Auth": ["OK", "OK"],
            "Queue": ["OK", "WARN"],
        },
        x=["T1", "T2", "T3", "T4"],
        prediction_x=["T5", "T6"],
        colors={"OK": "#22c55e", "WARN": "#f59e0b", "ERR": "#ef4444"},
        label="Health Checks",
    )
    shp = sh.to_spec()["cells"][0]
    assert shp["kind"] == "status_history"
    assert shp["prediction_start_col"] == 4
    assert shp["columns"] == ["T1", "T2", "T3", "T4", "T5", "T6"]
    assert len(shp["rows"]) == 2
    assert shp["rows"][0]["cells"][3]["predicted"] is False
    assert shp["rows"][0]["cells"][4]["predicted"] is True

    # 3. Candlestick with prediction & moving average
    hist_ohlc = [
        (0, 100, 105, 98, 103, 1200),
        (1, 103, 108, 101, 107, 1500),
        (2, 107, 109, 102, 104, 1100),
        (3, 104, 111, 103, 110, 1800),
    ]
    pred_ohlc = [
        (4, 110, 115, 108, 114, 1400),
        (5, 114, 118, 111, 116, 1300),
    ]
    cs = fx.candlestick(
        hist_ohlc,
        prediction=pred_ohlc,
        ma=[3],
        show_volume=True,
        label="NVDA Forecast",
    )
    csp = cs.to_spec()["cells"][0]
    assert csp["kind"] == "candlestick"
    assert csp["prediction_start_idx"] == 4
    assert len(csp["candles"]) == 6
    assert csp["candles"][3]["predicted"] is False
    assert csp["candles"][4]["predicted"] is True
    assert len(csp["ma_lines"]) == 1


def test_section9_exports_and_tui(tmp_path: Path) -> None:
    fig = fx.Figure(1, 3, title="Section 9 Exports", size=(1200, 420))
    fig[0, 0].state_timeline(
        {"Web": [(0, 5, "UP"), (5, 7, "DOWN"), (7, 10, "UP")]},
        prediction={"Web": [(10, 14, "UP")]},
        icons=[fx.Icon.lucide("globe", force_color="#38bdf8")],
        label="State Timeline",
    )
    fig[0, 1].status_history(
        {"API": ["OK", "OK", "WARN"], "DB": ["OK", "ERR", "OK"]},
        prediction={"API": ["OK", "OK"], "DB": ["OK", "WARN"]},
        label="Status History",
    )
    fig[0, 2].candlestick(
        [(0, 100, 106, 98, 104, 500), (1, 104, 108, 101, 102, 620), (2, 102, 110, 100, 109, 810)],
        prediction=[(3, 109, 114, 107, 113, 700)],
        label="Candlestick",
    )

    png = tmp_path / "sec9.png"
    svg = tmp_path / "sec9.svg"
    html_file = tmp_path / "sec9.html"
    fig.save(png)
    fig.save(svg)
    fig.save(html_file)

    assert png.exists() and png.stat().st_size > 3000
    svg_txt = svg.read_text(encoding="utf-8")
    assert "State Timeline" in svg_txt
    assert "Status History" in svg_txt
    assert "Candlestick" in svg_txt
    assert html_file.exists()

    ansi = fig.to_text(width=120)
    assert "State Timeline" in ansi
    assert "Status History" in ansi
    assert "Candlestick" in ansi
