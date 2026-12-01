# `Hexbin` — 2D Honeycomb Density, `fx.Icon` Hover Zoom & 3D Basalt Columns (`fx.Hexbin` / `fx.hexbin` / `fig.hexbin()`)

**OOP Hierarchy**: `Visual` → `Field2D` → **`Hexbin`**

2D pointy-top hexagonal density and spatial aggregation chart built on Fluxio's **`Field2D` 2D ↔ 3D orthographic engine**:

- **Zero Border Gap (`clip_border=True`)** — Sutherland–Hodgman rectangle clipping slices boundary hexagons flush against all 4 walls of the plot frame (eliminating the jagged saw-tooth border gap of traditional `hexbin` plots in both sparse `mincnt=1` and full-bleed `mincnt=0` modes, in both 2D and 3D!).
- **Interactive `fx.Icon` Badges with Smooth Hover Magnification (`hover_zoom=1.48`)** — pin brand or Lucide icons inside specific hex cells (`icons={(x, y): icon}`, `icon=..., icon_pos="peak"`, or `.add_icon(x, y, icon, label=...)`). Hovering an icon-bearing hexagon **smoothly magnifies both the hexagon and its icon (`1.48×`)** in an elevated foreground layer for effortless legibility!
- **Dual 2D ↔ 3D Hexagonal Basalt Columns (`allow_3d=True`)** — click **`3D`** or `Right-click + drag` / `Shift + drag` to extrude the honeycomb into 3-tone shaded 3D hexagonal columns, or pass `view="3d"` to start extruded.

![Hexbin 2D & 3D Preview](../assets/charts/hexbin.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone 2D hexagonal density / spatial C-aggregator
fx.Hexbin(
    x: Any = None,                             # 1D x samples, [(x, y), ...] pairs, fn(t), or generator
    y: Any = None,                             # 1D y samples
    *,
    C: Sequence[float] | None = None,          # Optional 3rd variable aggregated per hex cell
    reduce: str = "mean",                      # "mean" | "sum" | "median" | "max" | "min" (when C is provided)
    gridsize: int | tuple[int, int] = 16,      # Hex columns across X, or (nx, ny)
    extent: Sequence[float] | None = None,     # (xmin, xmax, ymin, ymax) shorthand
    density: bool = False,                     # Shorthand for stat="density"
    stat: str = "count",                       # "count" | "density" | "probability" | "percent"
    mincnt: int = 1,                           # Minimum samples per hex (set mincnt=0 or show_empty=True for full-bleed tiling!)
    show_empty: bool = False,
    clip_border: bool = True,                  # Clip boundary hexes flush against all 4 plot borders!
    gap: float = 0.03,
    icon: fx.Icon | str | None = None,         # Single icon pinned at icon_pos ("peak" or (x, y))
    icon_pos: Any = "peak",
    icons: Mapping | Sequence | None = None,   # {(x, y): icon, ...} or [((x, y), icon), ...]
    icon_size: float = 10.5,
    hover_zoom: float = 1.48,                  # Smooth hover magnification factor for icon-bearing hexagons!
    cmap: str = "viridis",
    colorbar: bool = True,
    colorbar_label: str = "",
    vmin: float | None = None,
    vmax: float | None = None,
    allow_3d: bool = True,                     # Enable 2D <-> 3D basalt column toggle & orbit
    view: str = "2d",                          # "2d" (default) | "3d"
    elev: float = 38.0,
    azim: float = -52.0,
    zscale: float = 1.0,
    unit: str = "",
    precision: int | None = None,
    alpha: float = 0.96,
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    zlabel: str = "",
    xlim: tuple | None = None,
    ylim: tuple | None = None,
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (840, 480),
)

# Functional alias & Figure / SubplotSlot methods:
fx.hexbin(x=None, y=None, *, gridsize=16, mincnt=1, icons=None, allow_3d=True, view="2d", ...) -> Hexbin
fig.hexbin(x=None, y=None, *, gridsize=16, mincnt=1, icons=None, allow_3d=True, view="2d", row=None, col=None) -> Hexbin
```

## Parameters & Post-Creation Methods

| Parameter / Method | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `gridsize` | `int \| (int, int)` | `16` | Number of pointy-top hexagons across X (or explicit `(nx, ny)`). |
| `C`, `reduce` | `Sequence \| None`, `str` | `None`, `"mean"` | Aggregate a 3rd scalar variable per hex using `"mean"`, `"sum"`, `"median"`, `"max"`, or `"min"`. |
| `mincnt` / `show_empty` | `int` / `bool` | `1` / `False` | `mincnt=1` renders active honeycombs organically; `mincnt=0` (`show_empty=True`) tiles the entire frame edge-to-edge with flush clipped borders! |
| `icon`, `icons`, `hb.add_icon(...)` | `fx.Icon \| dict` | `None` | Attach `fx.Icon`s to hex centers (`icon_pos="peak"` or `(x, y)` coordinates). |
| `hover_zoom` | `float` | `1.48` | Magnification multiplier (`1.0` to `2.4`) applied smoothly when hovering an icon-bearing hexagon. |
| `allow_3d`, `view`, `elev`, `azim` | `Field2D` | `True`, `"2d"`, `38`, `-52` | Interactive 2D top-down ↔ 3D hexagonal basalt column extrusion. |

## Examples

=== "1. Full-Bleed Flush Honeycomb (`mincnt=0` — Zero Border Gap!)"

    ```python
    import random, fluxio as fx

    rng = random.Random(7)
    xs = [rng.gauss(0, 1.25) for _ in range(900)]
    ys = [rng.gauss(0, 1.25) for _ in range(900)]
    fx.Hexbin(xs, ys, gridsize=18, mincnt=0, cmap="turbo", xlim=(-3.5, 3.5), ylim=(-3.5, 3.5), xlabel="X", ylabel="Y").show()
    ```

=== "2. Cluster Icons with Hover Zoom & 3D Basalt Columns (`fig.hexbin`)"

    ```python
    import random, fluxio as fx

    rng = random.Random(42)
    xs = [rng.gauss(-1.4 if i % 3 == 0 else 1.4, 0.78) for i in range(450)]
    ys = [rng.gauss(-1.0 if i % 3 == 0 else 1.1, 0.75) for i in range(450)]

    ic_py = fx.Icon.brand("python", badge="#ffffff", symbol="P")
    ic_nv = fx.Icon.brand("nvidia", badge="#ffffff", symbol="N")

    fig = fx.Figure(rows=1, cols=2, title="Hexbin — Hover-Zoom Icons & 3D Basalt Columns", size=(940, 420))
    fig.style(background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135), radius=20)

    hb_left = fig[0, 0].style(accent="#38bdf8", accent_side="left").hexbin(
        xs, ys, gridsize=15, mincnt=0, cmap="viridis", hover_zoom=1.55,
        card_title="Flush 2D + Hover-Zoom Icons", xlabel="UMAP-1", ylabel="UMAP-2",
    )
    hb_left.add_icon(-1.4, -1.0, ic_py, label="Python Runtime")
    hb_left.add_icon(1.4, 1.1, ic_nv, label="CUDA Kernels")

    fig[0, 1].style(accent="#f97316", accent_side="right").hexbin(
        xs, ys, gridsize=15, mincnt=1, cmap="plasma", view="3d", elev=36, azim=-50,
        icons={(1.4, 1.1): ic_nv, (-1.4, -1.0): ic_py},
        card_title="3D Hexagonal Basalt Columns", xlabel="UMAP-1", ylabel="UMAP-2", zlabel="Hits",
    )
    fx.show(fig)
    ```
