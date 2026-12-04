# `Radar` — Multi-Series Spider & Sonar Charts (`fx.Radar` / `fx.radar` / `fig.radar()`)

**OOP Hierarchy**: `Visual` → `Polar2D` → **`Radar`**

Zero-boilerplate multi-series radar / spiderweb chart supporting polygonal and circular grids, straight or $C^1$-smooth closed contours, heterogeneous or inverted per-axis scales, `fx.Icon` spoke badges, target threshold rings, and `.switch(...)` angular gliding:

- **Zero Angle Boilerplate** — pass a `dict`, `(axes, values)`, `(axes, {"Series A": [...], "Series B": [...]})`, or chain `.radar(values, label=..., color=..., linestyle=...)` — polygons close automatically around 360° starting at `start_angle=90°` (`12 o'clock`, clockwise by default).
- **Web & Curve Aesthetics** — choose `grid_shape="polygon"` (classic crisp spiderweb) or `grid_shape="circle"` (concentric sonar rings), and `curve="linear"` (straight polygon edges) or `curve="smooth"` (periodic closed Catmull-Rom Bezier loop).
- **Uniform or Heterogeneous / Inverted Per-Axis Scales (`ranges=...`)** — mix completely different units and directions on the same radar (e.g. `ranges={"Latency": (200, 0, " ms"), "Uptime": (95, 100, "%"), "Score": (0, 10, "/10")}`, where lower latency `20 ms` automatically maps outward to `90%`!).
- **Spoke `fx.Icon` Badges, Target `.threshold(...)` & Angular `.switch(...)` Morphing** — attach vector icons to each axis, overlay dashed SLA/target profiles, and smoothly reorder axes around the dial with `r.switch(sorted(r.get_data(), reverse=True))`.

![Radar Preview](../assets/charts/radar.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Radar
fx.Radar(
    axes_or_data: Mapping | Sequence | Callable | Iterator | None = None,
    values: Sequence | Mapping[str, Sequence[float]] | None = None,
    *,
    ranges: Mapping[str, Sequence[Any]] | Sequence[Sequence[Any]] | None = None,
    rlim: tuple[float, float] | Sequence[float] | None = None,
    rmin: float | None = None,
    rmax: float | None = None,
    levels: int = 4,
    grid_shape: str = "polygon",             # "polygon" | "circle"
    curve: str = "linear",                   # "linear" | "smooth"
    start_angle: float = 90.0,               # 90.0 = 12 o'clock top spoke
    clockwise: bool = True,
    fill: bool = True,
    fill_alpha: float = 0.22,
    linewidth: float = 2.3,
    linestyle: str = "solid",                # "solid" | "dashed" | "dotted"
    marker: str = "circle",                  # "circle" | "diamond" | "none"
    s: float = 4.6,
    show_values: bool = False,
    show_ticks: bool = True,
    legend: str | bool | None = None,        # "top" | "bottom" | "right" | "none"
    color: str | Sequence[str] | None = None,
    cmap: str | None = None,
    icon: Any = None,                        # Sequence[fx.Icon] or Mapping[str, fx.Icon]
    alpha: float = 0.94,
    unit: str = "",
    precision: int | None = None,
    label: str = "",
    card_title: str = "",
    size: tuple[int, int] = (900, 520),
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
)

# Functional alias & Figure / SubplotSlot methods:
fx.radar(axes_or_data=None, values=None, *, rlim=None, grid_shape="polygon", curve="linear", ...) -> Radar
fig.radar(axes_or_data=None, values=None, *, rlim=None, grid_shape="polygon", curve="linear", row=None, col=None, ...) -> Radar
```

## Chainable Methods

| Method | Description |
| :--- | :--- |
| `.radar(values, *, label="", color=None, fill=True, fill_alpha=0.22, linestyle="solid", marker="circle")` | Superpose another profile onto the existing radar axes. |
| `.threshold(value_or_map, *, label="", color="#f59e0b", linestyle="dashed", fill=False)` | Draw a target ring (scalar) or per-axis policy polygon (sequence/dict). |
| `.get_data(series=0)` / `.switch(swaps_or_items)` | Extract sortable `MorphItem` spokes and smoothly glide axes around 360°. |

## Examples

### 1. Security Posture Audit (Before vs After + SLA Threshold + Spoke Icons)

```python
import fluxio as fx

r = fx.radar(
    ["Auth", "Network", "Crypto", "Firmware", "Monitoring"],
    {
        "Legacy OT": [25, 42, 20, 35, 18],
        "Hardened": [92, 88, 95, 84, 90],
    },
    color=["#f43f5e", "#10b981"],
    icon=[
        fx.Icon.lucide("lock", badge="#1e293b", force_color="#38bdf8"),
        fx.Icon.lucide("wifi", badge="#1e293b", force_color="#10b981"),
        fx.Icon.lucide("shield", badge="#1e293b", force_color="#a855f7"),
        fx.Icon.lucide("cpu", badge="#1e293b", force_color="#f97316"),
        fx.Icon.lucide("eye", badge="#1e293b", force_color="#eab308"),
    ],
    rlim=(0, 100),
    unit="%",
    title="OT Security Posture — Before vs After Hardening",
)
r.threshold(80, label="NIS2 Target", color="#f59e0b")
r.show()
```

### 2. Smooth Sonar Radar with Heterogeneous & Inverted Axis Scales

```python
import fluxio as fx

fx.radar(
    ["Latency", "Uptime", "Throughput", "Energy", "Safety"],
    {
        "Engine v1": [130.0, 97.2, 460.0, 64.0, 7.0],
        "Engine v2": [18.0, 99.8, 920.0, 93.0, 9.6],
    },
    ranges={
        "Latency": (200.0, 0.0, " ms"),     # Inverted: lower latency pushes outward!
        "Uptime": (95.0, 100.0, "%"),
        "Throughput": (0.0, 1000.0, " MB/s"),
        "Energy": (0.0, 100.0, "%"),
        "Safety": (0.0, 10.0, "/10"),
    },
    grid_shape="circle",
    curve="smooth",
    color=["#38bdf8", "#a855f7"],
    title="Multi-Metric Engine Benchmark",
).show()
```
