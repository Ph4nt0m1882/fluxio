# `Hist2D` — 2D Density Histogram & 3D Prism Desynchronization (`fx.Hist2D` / `fx.hist2d` / `fig.hist2d()`)

**OOP Hierarchy**: `Visual` → `Field2D` → **`Hist2D`**

2D rectangular density histogram engineered on Fluxio's **dual-view `Field2D` orthographic engine**:

- **2D Top-Down Orthographic Default (`view="2d"`, `elev=90°`, `azim=-90°`)** — crisp rectilinear heatmap with nice X/Y ticks, vertical colorbar, and sticky bin tooltips (`[x0, x1) × [y0, y1): count`).
- **Interactive 2D ↔ 3D Prism Desynchronization (`allow_3d=True`)** — click the **`3D`** pill on the card header (or **`Right-click + drag`** / **`Shift + drag`**) to smoothly tilt out of the 2D plane and reveal **extruded 3D columns** (`z = count | density | percent`) with directional wall shading and $O(N_x \cdot N_y)$ painter's order; click **`2D`** to glide smoothly back to exact top-down 2D. Set `allow_3d=False` to lock a chart strictly to 2D, or `view="3d"` to open directly in 3D (including headless `.png` and `.svg` exports!).

![Hist2D 2D & 3D Preview](../assets/charts/hist2d.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone 2D histogram (with optional 3D prism desynchronization)
fx.Hist2D(
    x: Any = None,                             # 1D x samples, [(x, y), ...] pairs, fn(t), or generator
    y: Any = None,                             # 1D y samples (None when x is pairs / fn(t) / generator)
    *,
    bins: Any = 20,                            # int | "auto" | "fd" | "sturges" | "sqrt" | (bx, by) | (x_edges, y_edges)
    range: Sequence[Sequence[float]] | None = None,  # ((xmin, xmax), (ymin, ymax))
    weights: Sequence[float] | None = None,
    density: bool = False,                     # Shorthand for stat="density"
    stat: str = "count",                       # "count" | "density" | "probability" | "percent"
    cmin: float | None = None,                 # Mask bins strictly below cmin
    cmax: float | None = None,                 # Mask bins strictly above cmax
    show_empty: bool = False,                  # Color 0-count bins with cmap(0) instead of transparent floor
    gap: float = 0.0,                          # Fractional inter-bin / inter-prism gap [0.0 .. 0.38]
    cmap: str = "viridis",                     # "viridis" | "plasma" | "inferno" | "magma" | "turbo" | "cividis" | "coolwarm" | "blues" | "ylgnbu" | "hot"
    colorbar: bool = True,
    colorbar_label: str = "",
    vmin: float | None = None,
    vmax: float | None = None,
    allow_3d: bool = True,                     # Enable interactive 2D <-> 3D button & orbit (False locks to 2D)
    view: str = "2d",                          # Initial camera mode: "2d" (default) | "3d"
    elev: float = 38.0,                        # Target 3D elevation angle in degrees [8 .. 89.5]
    azim: float = -52.0,                       # Target 3D azimuth angle in degrees
    zscale: float = 1.0,                       # 3D prism height multiplier
    unit: str = "",
    precision: int | None = None,
    alpha: float = 0.96,
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    zlabel: str = "",
    xlim: tuple | None = None,
    ylim: tuple | None = None,
    grid: bool = False,
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (840, 480),
)

# Functional alias & Figure / SubplotSlot methods:
fx.hist2d(x=None, y=None, *, bins=20, cmap="viridis", allow_3d=True, view="2d", ...) -> Hist2D
fig.hist2d(x=None, y=None, *, bins=20, cmap="viridis", allow_3d=True, view="2d", row=None, col=None) -> Hist2D
```

## Parameters & Interactive Controls

| Parameter / Action | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `x`, `y` | `Sequence \| Callable \| Iterator` | `None` | Pass `(xs, ys)`, `[(x, y), ...]`, `lambda t: (xs, ys)`, or a Python generator (`yield`). |
| `bins` | `int \| str \| tuple` | `20` | Uniform count `20`, asymmetric `(24, 16)`, automatic rule `"auto" \| "fd" \| "sturges" \| "sqrt"`, or explicit `([x_edges], [y_edges])`. |
| `stat` / `density` | `str` / `bool` | `"count"` / `False` | `"count"`, `"density"` ($\sum p_{ij}\,\Delta x_i\,\Delta y_j = 1$), `"probability"`, or `"percent"` ($\sum = 100\%$). |
| `cmin`, `cmax` | `float \| None` | `None` | Hide sparse background noise (`cmin=1` or `cmin=2`) or saturate outliers. |
| `allow_3d`, `view` | `bool`, `"2d" \| "3d"` | `True`, `"2d"` | Starts flat in `"2d"` while letting the user click **`3D`** or `Right-drag` / `Shift+drag` into 3D prisms. Set `allow_3d=False` to lock strictly to 2D, or `view="3d"` to start extruded. |
| `elev`, `azim`, `zscale` | `float` | `38.0`, `-52.0`, `1.0` | Initial / target 3D turntable camera angles and vertical column height multiplier. |
| `h.set_data(x, y)` | method | — | Replace `(x, y)` samples (and optional `weights`) in-place. |

## Examples

=== "1. Minimal 1-Liner (Click `3D` or `Shift+Drag` to Extrude!)"

    ```python
    import math, fluxio as fx

    xs = [math.cos(i * 2.4) * math.sqrt(i / 300) for i in range(300)]
    ys = [math.sin(i * 2.4) * math.sqrt(i / 300) for i in range(300)]
    fx.Hist2D(xs, ys, bins=18, cmap="plasma", xlabel="X", ylabel="Y").show()
    ```

=== "2. Side-by-Side 2D Default vs 3D Desynchronized Prisms (`fig.hist2d`)"

    ```python
    import math, fluxio as fx

    xs = [(-1.4 if i % 3 == 0 else 1.6) + math.cos(i * 2.4) * math.sqrt((i % 90 + 1) / 90) * 1.4 for i in range(360)]
    ys = [(-1.0 if i % 3 == 0 else 1.2) + math.sin(i * 2.4) * math.sqrt((i % 90 + 1) / 90) * 1.2 for i in range(360)]

    fig = fx.Figure(rows=1, cols=2, title="Hist2D — 2D Top-Down vs 3D Extruded Prisms", size=(940, 420))
    fig.style(background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135), radius=20)

    fig[0, 0].style(accent="#38bdf8", accent_side="left").hist2d(
        xs, ys, bins=(16, 14), cmap="viridis",
        card_title="2D Orthographic (Default)", xlabel="Latent z₁", ylabel="Latent z₂",
    )
    fig[0, 1].style(accent="#f97316", accent_side="right").hist2d(
        xs, ys, bins=(16, 14), cmap="plasma", view="3d", elev=36, azim=-52,
        card_title="3D Desynchronized Prisms", xlabel="Latent z₁", ylabel="Latent z₂", zlabel="Samples",
    )
    fx.show(fig)
    ```

=== "3. Live Streaming 2D Distribution (`f(t)`) & Terminal Output"

    ```python
    import math, fluxio as fx

    def orbiting_cloud(t: float):
        cx, cy = 1.2 * math.cos(t * 1.6), 1.0 * math.sin(t * 1.6)
        xs = [cx + 0.65 * math.cos(i * 2.4) * math.sqrt((i + 1) / 180) for i in range(180)]
        ys = [cy + 0.65 * math.sin(i * 2.4) * math.sqrt((i + 1) / 180) for i in range(180)]
        return xs, ys

    h = fx.Hist2D(orbiting_cloud, bins=(16, 14), range=((-2.4, 2.4), (-2.2, 2.2)), cmap="turbo", title="Live Particle Beam")
    print(h)  # Sub-character 2x vertical TrueColor half-block heatmap in terminal!
    ```
