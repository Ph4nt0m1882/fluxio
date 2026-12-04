# `Colormesh` — 2D/3D Pseudocolor Quad & Curvilinear Meshes (`fx.Colormesh` / `fx.colormesh` / `fig.colormesh()`)

**OOP Hierarchy**: `Visual` → `Field2D` → **`Colormesh`**

Modern pseudocolor quadrilateral mesh engine covering **uniform 2D matrices, non-uniform 1D grids, and arbitrary 2D curvilinear meshes** with interactive 2D ↔ 3D orthographic elevation:

- **Three Input Geometries**:
  - `fx.colormesh(C)` — uniform `(M, N)` scalar matrix on `[0..N] × [0..M]`.
  - `fx.colormesh(x_1d, y_1d, C)` — **non-uniform 1D coordinates** (e.g. log-spaced learning rates, irregular timestamps, or frequency bins), accepting either `(N+1, M+1)` cell boundaries or `(N, M)` cell centers (automatically expanded via midpoint interpolation).
  - `fx.colormesh(X_2d, Y_2d, C)` — **2D curvilinear meshes** where every cell is an arbitrary quadrilateral (polar wedges, warped grids, transformed coordinate fields).
- **Open / Masked Cells, Shading & Annotations**:
  - `NaN` and `None` entries render as **transparent holes** (leaving the slide/card background visible, especially with `no_bg=True`).
  - `shading="auto" | "flat" | "nearest" | "gouraud"` — flat per-cell fills or smooth bilinear Gouraud interpolation across vertex quads.
  - `edgecolors="#0f172a"` / `"auto"` + `linewidth` for crisp cell borders, `annotate=True` (or format string like `".2f"`) for auto-contrasting in-cell values, and `xticklabels` / `yticklabels` for categorical hyperparameter or attention grids.
- **Interactive 2D ↔ 3D Field2D Engine**:
  - Click the canvas **`2D / 3D`** pill (or drag with right-click / `Shift+drag`) to smoothly elevate rectilinear prisms or curvilinear facets in 3D with zero visual jump, plus sticky hover tooltips and live `lambda t:` / generator animations.

![Colormesh Preview](../assets/charts/colormesh.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Colormesh
fx.Colormesh(
    c_or_x: Sequence[Sequence[float | None]] | Any,
    y: Sequence[float] | Sequence[Sequence[float]] | None = None,
    c: Sequence[Sequence[float | None]] | Callable | Iterator | None = None,
    *,
    cmap: str = "viridis",
    vmin: float | None = None,
    vmax: float | None = None,
    shading: str = "auto",           # "auto" | "flat" | "nearest" | "gouraud"
    edgecolors: str | None = None,   # Optional mesh border hex color or "auto"
    linewidth: float = 0.8,
    alpha: float = 1.0,
    annotate: bool | str = False,    # True or format specifier like ".2f"
    xticklabels: Sequence[str] | None = None,
    yticklabels: Sequence[str] | None = None,
    colorbar: bool = True,
    colorbar_label: str = "",
    unit: str = "",
    precision: int | None = None,
    view: str = "2d",                # "2d" | "3d"
    allow_3d: bool = True,
    elev: float = 38.0,
    azim: float = -52.0,
    zscale: float = 1.0,
    xlabel: str = "",
    ylabel: str = "",
    zlabel: str = "Value",
    card_title: str = "",
    title: str = "",
    size: tuple[int, int] = (780, 420),
    theme: str = "dark",
)

# Functional alias & Figure / SubplotSlot methods:
fx.colormesh(c_or_x, y=None, c=None, *, cmap="viridis", ...) -> Colormesh
fig.colormesh(c_or_x, y=None, c=None, *, cmap="viridis", row=None, col=None, ...) -> Colormesh
```

## Examples

### 1. Annotated Hyperparameter Grid with Masked `NaN` Cell

```python
import fluxio as fx

val_acc = [
    [0.72, 0.81, 0.86, 0.79],
    [0.78, float("nan"), 0.93, 0.88],
    [0.84, 0.91, 0.96, 0.90],
]
fx.colormesh(
    val_acc,
    cmap="viridis",
    xticklabels=["1e-4", "3e-4", "1e-3", "3e-3"],
    yticklabels=["BS=16", "BS=32", "BS=64"],
    edgecolors="#0f172a",
    annotate=".2f",
    xlabel="Learning Rate",
    ylabel="Batch Size",
    zlabel="Val Acc",
    title="Hyperparameter Sweep (OOM Masked)",
).show()
```

### 2. Polar Curvilinear Quad Mesh & 3D Field Comparison (`fig.colormesh()`)

```python
import math
import fluxio as fx

radii = [1.0 + 0.5 * i for i in range(9)]
angles = [math.pi * j / 16.0 for j in range(17)]
X = [[r * math.cos(th) for th in angles] for r in radii]
Y = [[r * math.sin(th) for th in angles] for r in radii]
C = [[math.sin(r * 0.9) * math.cos(2.0 * th) for th in angles[:-1]] for r in radii[:-1]]

fig = fx.Figure(rows=1, cols=2, title="Curvilinear & 3D Colormesh", size=(960, 420))
fig[0, 0].colormesh(X, Y, C, cmap="plasma", edgecolors="#0f172a", card_title="Polar Quad Mesh")
fig[0, 1].colormesh(C, cmap="magma", view="3d", card_title="3D Extruded Field")
fig.save("colormesh_demo.png")
```
