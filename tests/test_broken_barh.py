from __future__ import annotations

from pathlib import Path

import fluxio as fx
from fluxio.charts.families import Axis2D


def test_broken_barh_hierarchy_matplotlib_and_chaining() -> None:
    g = fx.BrokenBarh(
        [(0, 3), (5, 4)],
        (0, 0.7),
        label="Backend API",
        color="#38bdf8",
        card_title="Sprint 12 Roadmap",
        xlabel="Day",
    )
    assert isinstance(g, Axis2D)
    assert g.kind == "broken_barh"

    g.broken_barh(
        [(2, 4), (7, 2.5)],
        (1, 0.7),
        label="Frontend UI",
        color="#10b981",
        progress=[1.0, 0.45],
    )
    g.milestone(3.0, lane=0, label="API Freeze", symbol="diamond", color="#f59e0b")
    g.milestone(9.5, lane=1, label="v1.0 Launch", symbol="flag", color="#f43f5e", vline=True)

    spec = g.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "broken_barh"
    assert len(cell["lanes"]) == 2
    assert len(cell["lanes"][0]["segments"]) == 2
    assert cell["lanes"][0]["segments"][0]["start"] == 0.0
    assert cell["lanes"][0]["segments"][0]["duration"] == 3.0
    assert cell["lanes"][1]["segments"][1]["progress"] == 0.45
    assert len(cell["milestones"]) == 2
    assert cell["milestones"][0]["symbol"] == "diamond"
    assert cell["milestones"][1]["symbol"] == "flag"
    assert cell["milestones"][1]["vline"] is True


def test_broken_barh_dict_gantt_icons_thresholds_and_exports(tmp_path: Path) -> None:
    ic_py = fx.Icon.brand("python", badge="#ffffff")
    ic_flag = fx.Icon.lucide("flag", force_color="#f43f5e")

    fig = fx.Figure(title="Release Schedule", size=(860, 420))
    g = fig.broken_barh(
        {
            "Design": [
                {"start": 0, "duration": 3, "label": "Specs", "color": "#a855f7", "progress": 1.0, "group": "Design"},
                {"start": 4, "duration": 2, "label": "Review", "color": "#a855f7", "progress": 0.8, "group": "Design"},
            ],
            "Backend": [
                {"start": 2, "duration": 5, "label": "Core Engine", "color": "#38bdf8", "progress": 0.75, "icon": ic_py, "group": "Engineering"},
            ],
            "QA & Release": [
                {"start": 6, "duration": 3.5, "label": "E2E Tests", "color": "#10b981", "progress": 0.4, "group": "QA"},
            ],
        },
        milestones=[
            {"x": 3.0, "lane": "Design", "label": "Design Sign-off", "symbol": "diamond", "color": "#f59e0b"},
            {"x": 9.5, "lane": "QA & Release", "label": "GA Release", "symbol": "star", "icon": ic_flag, "color": "#f43f5e", "vline": True},
        ],
        card_title="Q4 Launch Gantt",
        xlabel="Week",
    )
    g.axvline(5.5, label="Today", color="#f59e0b")

    spec = fig.to_spec()
    cell = spec["cells"][0]
    assert len(cell["lanes"]) == 3
    assert len(cell["milestones"]) == 2
    assert len(cell["icons"]) >= 2
    assert len(cell["thresholds"]) == 1

    # Verify all exports: PNG, SVG, HTML, Terminal ANSI
    png_p = tmp_path / "gantt.png"
    svg_p = tmp_path / "gantt.svg"
    html_p = tmp_path / "gantt.html"
    fig.save(png_p)
    fig.save(svg_p)
    fig.save(html_p)
    assert png_p.exists() and png_p.stat().st_size > 2000
    assert "<svg" in svg_p.read_text(encoding="utf-8")
    assert "Q4 Launch Gantt" in html_p.read_text(encoding="utf-8")
    tui = fig.to_text(width=76)
    assert "Backend" in tui or "Design" in tui
