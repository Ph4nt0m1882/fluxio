# BrokenBarh (Gantt & Schedules) — `fx.broken_barh()` & `fig.broken_barh()`

Horizontal broken-bar timelines and Gantt schedules with **per-lane & per-segment `fx.Icon`**, **milestone symbols** (`diamond`, `star`, `flag`, `triangle`, `circle`), progress bars, vertical guides (`axvline` / `vline=True`), and sticky hover tooltips.

![BrokenBarh Preview](../assets/charts/broken_barh.png)

## Quick Start

```python
import fluxio as fx

ic_py = fx.Icon.brand("python", badge="#ffffff")
ic_flag = fx.Icon.lucide("flag", force_color="#f43f5e")

fig = fx.Figure(title="Q4 Product Launch Roadmap", size=(860, 420))
g = fig.broken_barh(
    {
        "Design": [
            {"start": 0, "duration": 2.5, "label": "Wireframes", "color": "#a855f7", "progress": 1.0, "group": "Design"},
            {"start": 3.5, "duration": 2.0, "label": "Design QA", "color": "#a855f7", "progress": 0.85, "group": "Design"},
        ],
        "Backend": [
            {"start": 1.5, "duration": 4.5, "label": "API & Engine", "color": "#38bdf8", "progress": 0.75, "icon": ic_py, "group": "Engineering"},
            {"start": 6.8, "duration": 2.0, "label": "Hardening", "color": "#38bdf8", "progress": 0.3, "group": "Engineering"},
        ],
        "Frontend": [
            {"start": 2.5, "duration": 5.0, "label": "Canvas UI", "color": "#10b981", "progress": 0.65, "group": "Engineering"},
        ],
        "QA & Release": [
            {"start": 6.0, "duration": 3.5, "label": "E2E & Rollout", "color": "#f59e0b", "progress": 0.35, "group": "QA"},
        ],
    },
    milestones=[
        {"x": 2.5, "lane": "Design", "label": "Spec Freeze", "symbol": "diamond", "color": "#f59e0b"},
        {"x": 6.0, "lane": "Backend", "label": "Beta Cut", "symbol": "star", "color": "#38bdf8"},
        {"x": 9.5, "lane": "QA & Release", "label": "GA Launch", "symbol": "flag", "icon": ic_flag, "color": "#f43f5e", "vline": True},
    ],
    card_title="Sprint 12–16 Gantt",
    xlabel="Week",
    unit="wk",
)
g.axvline(5.5, label="Today", color="#f59e0b")
fig.show()
```

## Matplotlib-Style Chaining

```python
g = fx.broken_barh([(0, 3), (5, 4)], (0, 0.7), label="Server A", color="#38bdf8")
g.broken_barh([(2, 5)], (1, 0.7), label="Server B", color="#10b981")
g.milestone(3.0, lane=0, label="Patch", symbol="diamond", color="#f59e0b")
g.show()
```
