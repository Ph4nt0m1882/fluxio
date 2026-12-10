# StateTimeline — `fx.StateTimeline` / `fig.state_timeline()`

![StateTimeline preview](../assets/charts/state_timeline.png)

`StateTimeline` (`Axis2D` family) renders continuous discrete state transitions across parallel lanes with semantic state colors, per-lane `fx.Icon`, Grafana-style legend filtering, and a first-class **`prediction=`** forecast continuation rendered in translucent dashed blocks.

## Quick Start

```python
import fluxio as fx

fig = fx.Figure(1, 1, title="Service State Timeline + Forecast", size=(880, 400))
fig.state_timeline(
    {
        "API": [(0, 6, "OK"), (6, 8, "WARN"), (8, 12, "OK")],
        "Worker": [(0, 4, "IDLE"), (4, 10, "OK"), (10, 12, "ERR")],
        "DB": [(0, 12, "OK")],
    },
    prediction={
        "API": [(12, 16, "OK")],
        "Worker": [(12, 14, "WARN"), (14, 16, "OK")],
        "DB": [(12, 16, "OK")],
    },
    icons=[
        fx.Icon.lucide("globe", force_color="#38bdf8"),
        fx.Icon.lucide("cpu", force_color="#a855f7"),
        fx.Icon.lucide("database", force_color="#22c55e"),
    ],
    unit="h",
    label="Cluster States",
)
fig.show()
```
