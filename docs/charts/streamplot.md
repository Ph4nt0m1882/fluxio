# Streamplot — `fx.streamplot()` & `fig.streamplot()`

`Streamplot` (`Field2D`) renders **continuous 2D flow streamlines** integrated with a pure-Python **bidirectional midpoint RK2** integrator and Jobard-Lefer spacing masks, producing identical vector curves across Canvas, Pillow PNG, SVG, and TrueColor Unicode terminals.

- **Segment-by-segment speed coloring**: each streamline segment is colored smoothly by local flow speed $|v| = \sqrt{u^2 + v^2}$ (or a custom scalar field `c=...`) via `cmap="viridis"`, with directional arrowheads spaced along every trajectory.
- **Speed-weighted thickness (`linewidth="speed"`)**: dynamically scales line thickness by local flow speed to highlight high-velocity jets and stagnation zones.
- **Native `fx.Matrix` support**: pass two `fx.Matrix` instances, 2D Python lists, NumPy arrays, or dynamic `lambda t: (U, V)` callables.
- **Interactive Bilinear Hover**: hovering over the Canvas displays a crosshair and the interpolated `(x, y)`, `(u, v)`, speed `|v|`, and angle `θ°`.

![Streamplot Gallery Preview](../assets/charts/streamplot.png)

---

## Quick Start — Phase Portrait & Cylinder Flow (`fig.streamplot`)

```python
import fluxio as fx

n = 24
xs = [-3.0 + 6.0 * j / (n - 1) for j in range(n)]
ys = [-3.0 + 6.0 * i / (n - 1) for i in range(n)]

U = fx.Matrix([[-1.0 - x * x + y for x in xs] for y in ys])
V = fx.Matrix([[1.0 + x - y * y for x in xs] for y in ys])

fig = fx.Figure(rows=1, cols=2, title="2D Flow Streamlines")
fig[0, 0].streamplot(U, V, x=xs, y=ys, density=1.0, cmap="viridis", card_title="Phase Portrait")
fig[0, 1].streamplot(U, V, x=xs, y=ys, linewidth="speed", cmap="plasma", card_title="Speed Width")
fig.show()
```

---

## Dynamic & Animated Flows

Pass a callable `lambda t: (U, V)` or generator (`yield (U, V)`) to animate evolving fluid flows or phase transitions:

```python
import math
import fluxio as fx

xs = [-2.5 + 5.0 * j / 15.0 for j in range(16)]
ys = [-2.5 + 5.0 * i / 15.0 for i in range(16)]

def swirling_flow(t: float):
    ca, sa = math.cos(1.5 * t), math.sin(1.5 * t)
    u = fx.Matrix([[ca * (-y) - sa * x for x in xs] for y in ys])
    v = fx.Matrix([[sa * (-y) + ca * x for x in xs] for y in ys])
    return u, v

fx.streamplot(swirling_flow, x=xs, y=ys, density=0.8, cmap="viridis", card_title="Live Flow").show()
```

---

## Key Parameters

| Parameter | Default | Description |
| :--- | :--- | :--- |
| `u, v` | *(required)* | Two 2D velocity fields (`fx.Matrix`, 2D list, NumPy `ndarray`) or dynamic callable/generator. |
| `x`, `y` | `None` | Optional 1D coordinate vectors matching `ncols` and `nrows`. |
| `c` | `None` | Optional custom 2D scalar field for segment colormapping (defaults to speed `|v|`). |
| `density` | `1.0` | Controls spacing between streamlines (`0.25` to `2.5`). |
| `minlength` | `0.1` | Minimum normalized streamline length to retain. |
| `cmap` | `"viridis"` | Fluxio perceptual colormap (used when `color` is `None`). |
| `color` | `None` | Fixed monochrome streamline color (disables colormap & colorbar by default). |
| `linewidth` | `1.6` | Numeric stroke width in logical pixels, or `"speed"` for speed-proportional thickness. |
| `arrowsize` | `1.0` | Directional arrowhead scale factor along streamlines. |
| `geometry` | `"planar"` | `"planar"` (default) or `"spherical"` (projects streamlines onto an interactive 3D orthographic globe). |
| `no_bg` | `False` | Transparent background for Slidev decks and overlays. |
