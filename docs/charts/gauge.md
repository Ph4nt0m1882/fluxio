# Gauge — `fx.Gauge` / `fig.gauge()` & `fig.bar_gauge()`

![Gauge preview](../assets/charts/gauge.png)

`Gauge` (`Indicator` family) unifies **radial arc / needle gauges** (`mode="radial"`) and **linear bar / gradient / LCD gauges** (`mode="bar"`, or convenience alias `fig.bar_gauge(...)`) into a single declarative component with threshold coloring, `fx.Icon`, and 60 FPS dynamic `f(t)` / generator streaming.

## Quick Start

```python
import fluxio as fx

fig = fx.Figure(1, 2, title="Cluster Telemetry", size=(920, 420))
thresholds = {0: "#22c55e", 70: "#f59e0b", 85: "#ef4444"}

fig[0, 0].gauge(
    78.4,
    min=0,
    max=100,
    unit="%",
    thresholds=thresholds,
    needle=True,
    label="GPU Utilization",
)

fig[0, 1].bar_gauge(
    {"CPU": 48, "RAM": 74, "GPU": 91, "NVMe": 36},
    min=0,
    max=100,
    unit="%",
    bar_style="lcd",
    thresholds=thresholds,
    icons=[
        fx.Icon.lucide("cpu"),
        fx.Icon.lucide("database"),
        fx.Icon.lucide("zap"),
        fx.Icon.lucide("hard-drive"),
    ],
    label="Node Resources",
)
fig.show()
```

## Key Parameters

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `value` | `float \| dict \| list \| Callable \| Iterator` | required | Scalar value, multi-metric `dict`, or live `f(t)` / generator source. |
| `mode` | `"radial" \| "bar"` | `"radial"` | Switch between radial arc gauge and linear bar gauge (`bar_gauge()` sets `"bar"`). |
| `min`, `max` | `float` | `0.0`, `100.0` | Gauge scale bounds. |
| `orientation` | `"h" \| "v"` | `"h"` | Bar direction when `mode="bar"` (horizontal or vertical). |
| `bar_style` | `"gradient" \| "basic" \| "lcd"` | `"gradient"` | Linear bar style: smooth threshold gradient, solid basic fill, or segmented LCD cells. |
| `segments` | `int` | `24` | Number of LED/LCD segments when `bar_style="lcd"`. |
| `thresholds` | `dict \| list` | `None` | Threshold stops `{0: "#22c55e", 70: "#f59e0b", 85: "#ef4444"}` for auto-coloring & rim bands. |
| `show_thresholds` | `bool` | `True` | Draw the thin outer threshold band on radial gauges. |
| `needle` | `bool` | `False` | Overlay a classic analog pointer needle on single-ring radial gauges. |
| `reference` | `str \| int \| float \| None` | `None` | Reference ring (by label, index, or benchmark value) that attracts the comparator needle in concentric multi-ring radial mode; hovering any ring pulls the needle and shows the signed Δ vs reference. |
| `concentric` | `bool` | `True` | Render multi-metric radial gauges as concentric rings (`True`) or side-by-side dials (`False`). |
| `icons` | `Icon \| Sequence[Icon \| None]` | `None` | Optional `fx.Icon` per metric row. |
