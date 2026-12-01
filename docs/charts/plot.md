# `Plot` & `stackplot` — 2D Line, Time-Series & Grafana Stacked Area (`fx.Plot` / `fig.plot` / `fig.stackplot`)

![Plot Preview](../assets/charts/plot.png){ .fx-chart-preview }

Draws one or more 1D/2D continuous, discrete, or **Grafana-style stacked area** curves (`stack=False | True | "normal" | "percent" | "sym"`) on a modern `Axis2D` coordinate system.

Inherits from **`Axis2D` -> `Visual`** (3-level hierarchy): works both **standalone** (`fx.Plot(...)`, `fx.plot(...)`, `fx.stackplot(...)`) and **inside a multi-cell `Figure`** (`fig.plot(...)`, `fig.stackplot(...)`, `fig[r, c].plot(...)`, `fig[r, c].stackplot(...)`).

---

## Signatures

```python
# 1. Standalone or assignable Plot object (supports dict multi-series & Grafana stack!)
p = fx.Plot(
    x_or_y: Any = None,
    y: Any = None,
    *,
    x: Sequence[float] | None = None,  # Shared X axis when passing a {label: y} dict or dict callable
    stack: bool | str | None = None,   # None/False | True/"normal" | "percent" (100%) | "sym" (streamgraph)
    unit: str = "",
    precision: int | None = None,
    label: str = "",
    color: str | Sequence[str] | None = None,
    linewidth: float = 2.4,
    linestyle: str = "solid",          # "solid" | "dashed" | "dotted"
    marker: str | None = None,         # None | "circle" | "dot"
    fill_alpha: float | None = None,   # Defaults to 0.12 (unstacked) or 0.52 (stacked)
    max_points: int = 120,             # Rolling window size for streaming scalar generators/callables
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xlim: tuple[float, float] | None = None,
    ylim: tuple[float, float] | None = None,
    grid: bool = True,
    legend: bool = True,
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (840, 460),
)

# 2. Stacked-area, confidence-band & filled-polygon convenience constructors
fx.stackplot(x_or_data=None, *ys, x=None, labels=None, colors=None, baseline="zero", stack=None, ...) -> Plot
fx.fill_between(x_or_source=None, y1=None, y2=0.0, *, where=None, interpolate=True, color=None, alpha=0.22, label="", ...) -> Plot
fx.fill_betweenx(y_or_source=None, x1=None, x2=0.0, *, where=None, interpolate=True, color=None, alpha=0.22, label="", ...) -> Plot
fx.fill(x_or_poly=None, y=None, *, color=None, alpha=0.24, smooth=False, icon=None, icon_pos="center", marker=None, label="", ...) -> Plot

# 3. Directly on a Figure, SubplotSlot, or any Axis2D chart (superposes curves, bands & polygons!)
fig.plot(x_or_y, y=None, *, stack=None, label="", color=None, linewidth=2.4, linestyle="solid", marker=None, fill_alpha=None, row=None, col=None) -> Plot
fig.stackplot(x_or_data=None, *ys, x=None, labels=None, colors=None, baseline="zero", stack=None, row=None, col=None) -> Plot
fig.fill_between(x_or_source=None, y1=None, y2=0.0, *, where=None, interpolate=True, color=None, alpha=0.22, label="", row=None, col=None) -> Plot
fig.fill_betweenx(y_or_source=None, x1=None, x2=0.0, *, where=None, interpolate=True, color=None, alpha=0.22, label="", row=None, col=None) -> Plot
fig.fill(x_or_poly=None, y=None, *, color=None, alpha=0.24, smooth=False, icon=None, icon_pos="center", marker=None, label="", row=None, col=None) -> Axis2D
```

## Parameters & Specificities

| Parameter | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `x_or_y`, `y` | `Sequence \| Mapping \| Callable \| Iterator` | — | Pass `(x, y)` sequences, a single `y` sequence (`x = 0..n-1`), a `{label: y}` dict, a `fn(t)` callable, or a Python generator (`yield`). |
| `stack` / `baseline` | `False \| True \| "normal" \| "percent" \| "sym"` | `None` | Grafana-style series stacking: `"normal"` (cumulative from `0`), `"percent"` (normalized `0–100%`), or `"sym"` (`"wiggle"` centered streamgraph). |
| `label` | `str` | `""` | Series name displayed in the top-right legend and magnetic hover tooltip. |
| `card_title` | `str` | `""` | Optional header title inside the top-left of the cell card (distinct from `label`, which names the curve). |
| `color` | `str \| None` | `None` | Hex color for this curve (cycles automatically through Fluxio's high-contrast palette if omitted). |
| `linewidth` | `float` | `2.4` | Stroke thickness in pixels. |
| `linestyle` | `str` | `"solid"` | `"solid"`, `"dashed"`, or `"dotted"`. |
| `marker` | `str \| None` | `None` | Optional point marker: `None` (clean line), `"circle"` (ring with dark center), or `"dot"` (filled circle). |
| `fill` | `bool \| None` | `None` | Shorthand toggle for the area glow (`fill=False` sets `fill_alpha=0.0`; `fill=True` enables area fill). |
| `fill_alpha` | `float` | `0.12` | Vertical gradient fill opacity from the curve down to the `0` baseline (`0.0` for plain Matplotlib-like stroke). |
| `max_points` | `int` | `120` | Sliding ring-buffer length when `x_or_y` yields or returns streaming scalar points. |
| `xlabel`, `ylabel` | `str` | `""` | Horizontal and rotated (`-90°`) vertical axis titles. |
| `xmin`, `xmax` | `float \| None` | `None` | Explicit horizontal lower and/or upper bound (supports partial locking, e.g. `xmin=0` with auto `xmax`). |
| `ymin`, `ymax` | `float \| None` | `None` | Explicit vertical lower and/or upper bound (e.g. `ymin=0` pins the floor at `0` while auto-scaling the ceiling). |
| `xstep`, `ystep` | `float \| None` | `None` | Exact gridline & tick spacing along X and Y (e.g. `xmin=0, xmax=10, xstep=2` draws grid columns at `0, 2, 4, 6, 8, 10`). |
| `xlim`, `ylim` | `tuple \| None` | `None` | Shorthand `(min, max)` or 3-tuple `(min, max, step)` (e.g. `xlim=(0, 10, 2)`). |
| `legend` | `bool \| str` | `True` | `"top"` / `True` (dedicated wrapped line right under the bold card title), `"bottom"` (below `xlabel`, Grafana-style), or `False` / `"none"`. |
| `p.fill(...)` | `Axis2D` method | — | Draw filled 2D polygons `(xs, ys)`, `[(x, y), ...]`, or `{label: poly}` dicts with optional `smooth=True`, `marker="circle"`, and `icon=fx.Icon(...)` at `icon_pos="center"` (centroid), an `int` vertex index, `"top"`/`"bottom"`/`"left"`/`"right"`, `"vertices"`, or `(x, y)`. |
| `p.fill_between(...)` / `p.fill_betweenx(...)` | `Plot` methods | — | Shade vertical (`y1..y2` over `x`) or horizontal (`x1..x2` over `y`) confidence bands, with optional `where="y1 > y2"` / boolean masks and exact crossing `interpolate=True`. |
| `p.fill(...)` | `Axis2D` method | — | Draw filled 2D polygon(s) (`(xs, ys)`, `[(x,y),...]`, or `{name: poly}` dict) on any `Axis2D` chart with `smooth=True`, `marker="circle"`, and `icon=...` at `icon_pos="center" \| int \| "top" \| "vertices" \| (x, y)`! |
| `p.threshold(...)` | `Axis2D` method | — | Add one or more `fx.Threshold` lines or shaded zones: `y=80`, `y="> 80"`, `y=(30, 60)`, `x=5`, `center=(cx,cy), radius=r`, `polygon=[...], smooth=True`, or declarative `where="y > 2*x + 5"`! |

!!! info "Two Automatic Real-Time Modes"
    `Plot` inspects what your `Callable[[float], ...]` or Python generator returns:

    1. **Scalar `y` or `(x, y)` point** → **Rolling Time-Series Mode** (like Grafana): appends each new sample and keeps the latest `max_points` points.
    2. **Sequence `ys` or `(xs, ys)`** → **Animated Waveform Mode**: replaces the entire curve on each frame (ideal for physics waves, FFT spectra, or moving profiles).

---

## Examples

=== "1. Minimal"

    ```python
    import fluxio as fx

    fx.Plot([12, 28, 19, 37, 31, 46]).show()
    ```

    ![Minimal Plot](../assets/charts/tutorial_minimal_plot.png){ .fx-chart-preview }

=== "2. Multi-Series & Markers"

    ```python
    import math
    import fluxio as fx

    xs = [round(i * 0.2, 2) for i in range(36)]
    p = fx.Plot(
        xs,
        [75.0 * math.exp(-0.22 * x) + 20.0 for x in xs],
        label="Model",
        xlabel="Time (s)",
        ylabel="Temp (°C)",
        title="Plot — Multi-Series & Area Glow",
    )
    p.plot(
        xs,
        [75.0 * math.exp(-0.22 * x) + 20.0 + 9.0 * math.sin(x * 2.4) for x in xs],
        label="Sensor",
        color="#f97316",
        linestyle="dashed",
        marker="circle",
        fill_alpha=0.05,
    )
    p.show()
    ```

    ![Multi-Series Plot](../assets/charts/plot.png){ .fx-chart-preview }

=== "2b. Grafana Stacked Area & 100% / Streamgraph (`stack=...` / `fx.stackplot`)"

    ```python
    import fluxio as fx

    steps = [0, 1, 2, 3, 4, 5]
    vram = {
        "Weights": [16, 16, 16, 16, 16, 16],
        "KV Cache": [4, 10, 18, 28, 36, 44],
        "Activations": [6, 8, 12, 11, 14, 13],
    }

    fig = fx.Figure(rows=1, cols=2, title="Grafana Stacked Area — Cumulative & 100% Share", size=(940, 400))
    fig[0, 0].stackplot(vram, x=steps, unit=" GB", card_title="VRAM Breakdown (stack='normal')").threshold(
        y=80, label="A100 80 GB", color="#ef4444"
    )
    fig[0, 1].plot(vram, x=steps, stack="percent", card_title="Relative Share (stack='percent')")
    fig.show()
    ```

=== "2c. Confidence Bands & Crossing `where` Masks (`fill_between` & `fill_betweenx`)"

    ```python
    import math
    import fluxio as fx

    xs = [i * 0.3 for i in range(24)]
    mean = [math.sin(x) for x in xs]
    ref = [0.45 * math.cos(x) for x in xs]

    fig = fx.Figure(rows=1, cols=2, title="Confidence Intervals & Crossing Regions", size=(940, 400))
    fig[0, 0].plot(xs, mean, label="Model A", color="#22c55e").plot(xs, ref, label="Baseline", color="#ef4444")
    fig[0, 0].fill_between(xs, mean, ref, where="y1 > y2", color="#22c55e", alpha=0.25, label="Gain")
    fig[0, 0].fill_between(xs, mean, ref, where="y1 < y2", color="#ef4444", alpha=0.25, label="Loss")

    ys = [i * 5.0 for i in range(15)]
    fig[0, 1].fill_betweenx(ys, [-4 - 2 * math.sin(y * 0.1) for y in ys], [4 + 2 * math.cos(y * 0.1) for y in ys], color="#a855f7", label="Envelope")
    fig.show()
    ```

=== "3. Animated `.gif` (Wave & Rolling Stream)"

    ```python
    import math
    import fluxio as fx

    xs = [i * 0.16 for i in range(42)]
    p = fx.Plot(
        lambda t: (
            xs,
            [math.sin(x - 2.0 * math.pi * t / 2.0) * math.cos(x * 0.28) for x in xs],
        ),
        label="Wave Mode",
        xlabel="Position (m)",
        ylabel="Displacement",
        ylim=(-1.15, 1.15),
        title="Travelling Wave Packet",
        size=(760, 380),
        fps=16,
    )
    p.plot(
        lambda t: (
            xs,
            [0.55 * math.cos(x * 1.3 + 2.0 * math.pi * t / 2.0) for x in xs],
        ),
        label="Counter-Wave",
        color="#f97316",
        linestyle="dashed",
        fill_alpha=0.04,
    )

    p.save("plot_anim.gif", duration=2.0, fps=16)
    ```

    ![Animated Plot GIF](../assets/charts/plot_anim.gif){ .fx-chart-preview }

=== "4. Terminal Braille (`print`)"

    ```python
    import math
    import fluxio as fx

    xs = [i * 0.25 for i in range(28)]
    p = fx.Plot(xs, [math.sin(x) for x in xs], label="sin(x)", xlabel="x")
    p.plot(xs, [math.cos(x) for x in xs], label="cos(x)", linestyle="dashed", color="#f97316")
    print(p)    # High-resolution 2x4 Unicode Braille + ANSI TrueColor!
    ```

    ![Terminal Braille Output](../assets/charts/plot_terminal.svg){ .fx-chart-preview }
