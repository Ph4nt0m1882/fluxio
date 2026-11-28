# `Scatter` — 2D Point Cloud & Radial Overlap Fusion (`fx.Scatter` / `fig.scatter`)

**OOP Hierarchy**: `Visual` → `Axis2D` → **`Scatter`**

Renders 2D point clouds with **per-point variable size, color (hex or numeric colormap), shape (`circle`, `square`, `diamond`, `triangle`, `plus`, `cross`), and reusable custom `.svg`/`.png` icons (`fx.Icon`)**, **live post-creation mutation** (`add_points`, `set_point`, `set_data`), and **automatic radial N-sector overlap fusion** (`merge_overlaps=True`) so co-located points split into crisp pie wedges (`1/2, 1/3, 1/4... 1/8`) instead of hiding each other.

![Scatter Preview](../assets/charts/scatter.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Visual object
fx.Scatter(
    x_or_y: Any = None,
    y: Any = None,
    *,
    s: float | Sequence[float] = 8.0,
    sizes: float | Sequence[float] | None = None,
    color: str | Sequence[str | float] | None = None,
    cmap: str = "viridis",
    marker: str | fx.Icon | Sequence[str | fx.Icon] = "circle",
    alpha: float = 0.90,
    merge_overlaps: bool = True,
    label: str = "",
    max_points: int = 120,
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xmin: float | None = None,
    xmax: float | None = None,
    xstep: float | None = None,
    ymin: float | None = None,
    ymax: float | None = None,
    ystep: float | None = None,
    xlim: tuple | None = None,
    ylim: tuple | None = None,
    grid: bool = True,
    legend: bool | str = True,
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (840, 460),
)

# 2. Directly on a Figure or SubplotSlot (superposes if called multiple times on the same cell!)
fig.scatter(x_or_y, y=None, *, s=8.0, color=None, marker="circle", merge_overlaps=True, label="", row=None, col=None) -> Scatter
```

## Parameters & Post-Creation Mutation

| Parameter / Method | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `x_or_y`, `y` | `Sequence \| Callable \| Iterator` | `None` | Pass `(x, y)` sequences, a single `y` sequence (`x = 0..n-1`), a `fn(t)` callable, or a Python generator (`yield`). |
| `s` / `sizes` | `float \| Sequence[float]` | `8.0` | Marker radius in pixels (scalar or per-point sequence). |
| `color` | `str \| Sequence[str \| float] \| None` | `None` | Single `#hex`, per-point `#hex` list, or numeric values mapped via `cmap` (`"viridis"`, `"plasma"`, `"turbo"`, `"coolwarm"`, `"magma"`). |
| `marker` | `str \| fx.Icon \| Sequence[str \| fx.Icon]` | `"circle"` | `"circle"` (`"o"`), `"square"` (`"s"`), `"diamond"` (`"d"`), `"triangle"` (`"^"`), `"plus"` (`"+"`), `"cross"` (`"x"`), or any custom `fx.Icon("logo.svg", ...)` — scalar or per-point list! |
| `fx.Icon(source, ...)` | reusable icon object | — | Accepts local `.svg`/`.png`, inline `<svg>`, `"https://..."` URLs, Simple Icons brands (`"si:github"` / `fx.Icon.brand("claude")`), or Lucide/Iconify (`"lucide:pizza"`, `"mdi:hamburger"`, `fx.Icon.lucide("pizza")`), cached offline in `~/.cache/fluxio/icons/`. Options: `force_color=False \| True \| "#hex"`, `scale=1.0`, `rotate=0.0`, `opacity=1.0`, `anchor="center" \| "bottom" \| "top"`, `badge=None \| "#hex"`, `symbol="◈"`. |
| `merge_overlaps` | `bool` | `True` | Automatically fuses `2..8` overlapping points at the same `(x, y)` into radial `360° / N` wedges so no shape hides another! |
| `sc.add_points(x, y, ...)` | method | — | Appends one `(x, y)` point or sequences `(xs, ys)` after creation (refreshes open live windows automatically). |
| `sc.set_point(i, ...)` | method | — | Updates `x`, `y`, `s`, `color`, or `marker` of point `i` in-place. |
| `sc.set_data(x, y, ...)` | method | — | Replaces all points in a series. |
| `sc.threshold(...)` | `Axis2D` method | — | Add reusable `fx.Threshold` lines, half-planes (`y="> 10"`), radial distance zones (`center=(x,y), radius=r`), polygons / organic blobs (`polygon=[...], smooth=True`), or declarative Marching Squares rules (`where="y > 0.5*x + 2"`). |

## Examples

=== "1. Minimal (2 lines)"

    ```python
    import fluxio as fx

    fx.Scatter([1, 2, 3, 4, 5], [14, 29, 22, 41, 35]).show()
    ```

=== "2. Variable Size, Color & 6 Shapes + Radial Fusion"

    ```python
    import fluxio as fx

    sc = fx.Scatter(
        [1, 2, 3, 4, 5, 6,   3.5, 3.5, 3.5, 3.5, 3.5, 3.5],
        [4, 5, 4, 5, 4, 5,   2.0, 2.0, 2.0, 2.0, 2.0, 2.0],
        s=[12, 13, 14, 14, 13, 12,  22, 22, 22, 22, 22, 22],
        color=[
            "#38bdf8", "#ef4444", "#06b6d4", "#22c55e", "#d946ef", "#eab308",
            "#38bdf8", "#06b6d4", "#d946ef", "#eab308", "#22c55e", "#ef4444",
        ],
        marker=[
            "circle", "square", "diamond", "triangle", "plus", "cross",
            "circle", "diamond", "plus", "cross", "triangle", "square",
        ],
        label="6 Shapes & Fused Cluster",
        xlabel="X",
        ylabel="Y",
        title="Scatter — Variable Markers & 6-Slice Radial Fusion",
        xmin=0, xmax=7, xstep=1, ymin=0, ymax=6.5,
    )
    sc.show()
    ```

    ![Scatter Fusion Preview](../assets/charts/scatter.png){ .fx-chart-preview }

=== "3. Custom & Catalog Icons (`fx.Icon` — `mdi:hamburger`, `lucide:pizza`, `fx.Icon.brand`)"

    ```python
    import fluxio as fx

    burger = fx.Icon("mdi:hamburger", force_color=True, scale=1.2, symbol="🍔")
    pizza  = fx.Icon.lucide("pizza",  force_color=True, scale=1.2, symbol="🍕")
    github = fx.Icon.brand("github",  force_color=False, badge="#ffffff", anchor="bottom")

    sc = fx.Scatter(
        [1, 3, 2, 2, 5],
        [4, 4, 2, 2, 4],  # Burger & Pizza at (2, 2) fuse half-and-half!
        s=15,
        color=["#f97316", "#ef4444", "#f97316", "#ef4444", "#38bdf8"],
        marker=[burger, pizza, burger, pizza, github],
        label="Restaurants & HQ",
    )
    sc.show()
    ```

=== "4. Post-Creation Mutation (`add_points` & `set_point`)"

    ```python
    import fluxio as fx

    sc = fx.Scatter([1, 2, 3], [10, 20, 15], s=10, label="Live Clusters")
    sc.add_points(4, 32, s=16, color="#f97316", marker="diamond")
    sc.set_point(0, y=25, color="#22c55e", marker="plus")
    sc.show()
    ```

=== "5. Animated `.gif` & Terminal (`print`)"

    ```python
    import math
    import fluxio as fx

    sc = fx.Scatter(
        lambda t: (
            [math.cos(2 * math.pi * (t / 2.0 + k / 6)) * (1.2 + 0.4 * math.sin(2 * math.pi * t / 2.0)) for k in range(6)],
            [math.sin(2 * math.pi * (t / 2.0 + k / 6)) * (1.2 + 0.4 * math.sin(2 * math.pi * t / 2.0)) for k in range(6)],
        ),
        s=[10, 13, 15, 11, 14, 12],
        color=["#38bdf8", "#06b6d4", "#d946ef", "#eab308", "#22c55e", "#ef4444"],
        marker=["circle", "diamond", "plus", "cross", "triangle", "square"],
        xlim=(-2, 2, 1),
        ylim=(-2, 2, 1),
        title="Orbiting Multi-Shape Particles",
    )
    sc.save("scatter_anim.gif", duration=2.0, fps=15)
    print(sc)
    ```

    ![Animated Scatter GIF](../assets/charts/scatter_anim.gif){ .fx-chart-preview }

    ![Terminal Scatter Output](../assets/charts/scatter_terminal.svg){ .fx-chart-preview }
