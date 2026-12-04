# Quiver — `fx.quiver()` & `fig.quiver()`

`Quiver` (`Field2D`) visualizes **2D vector fields** $(u, v)$ as crisp directional arrows across Canvas, Pillow PNG, SVG, and TrueColor Unicode terminals (`→ ↗ ↑ ↖ ← ↙ ↓ ↘`).

- **Flexible inputs**: pass two 2D `fx.Matrix` instances, 2D Python lists, NumPy arrays (`fx.quiver(u, v, x=..., y=...)`), or 1D scattered vectors (`fx.quiver(x, y, u, v)`).
- **Magnitude Coloring & Normalization**: automatically colors arrows by $|v| = \sqrt{u^2 + v^2}$ (or a custom scalar field `c=...`) via `cmap="viridis"`, with `normalize=True` for unit-length arrows whose color encodes intensity (ideal for electric dipoles or steep gradients).
- **Interactive Hover**: hovering over any arrow highlights it and displays `(x, y)`, `(u, v)`, magnitude `|v|`, and angle `θ°`.

![Quiver Gallery Preview](../assets/charts/quiver.png)

---

## Quick Start — Vortex & Electric Dipole (`fig.quiver`)

```python
import math
import fluxio as fx

n = 13
xs = [-2.2 + 4.4 * j / (n - 1) for j in range(n)]
ys = [-2.2 + 4.4 * i / (n - 1) for i in range(n)]

# Build a 2D swirling vortex directly with fx.Matrix
U = fx.Matrix([[-y * math.exp(-0.22 * (x * x + y * y)) for x in xs] for y in ys])
V = fx.Matrix([[x * math.exp(-0.22 * (x * x + y * y)) for x in xs] for y in ys])

fig = fx.Figure(rows=1, cols=2, title="2D Vector Fields")
fig[0, 0].quiver(U, V, x=xs, y=ys, cmap="viridis", card_title="Vortex (Proportional)")
fig[0, 1].quiver(U, V, x=xs, y=ys, normalize=True, cmap="plasma", card_title="Unit Direction")
fig.show()
```

---

## Scattered 1D Vectors & Subsampling (`stride`)

```python
import fluxio as fx

# 1D scattered vectors (x, y, u, v)
fx.quiver(
    [0.0, 1.0, 2.0, 1.0],
    [0.0, 0.5, 0.0, 1.5],
    [0.8, 0.2, -0.7, 0.0],
    [0.4, 0.9, 0.3, -1.0],
    pivot="tail",
    color="#38bdf8",
    card_title="Force Vectors",
).show()
```

---

## Dynamic & Animated Vector Fields

Pass a callable `lambda t: (U, V)` or a generator (`yield (U, V)`) to animate rotating flows or oscillating fields:

```python
import math
import fluxio as fx

xs = [-2.0 + 4.0 * j / 9.0 for j in range(10)]
ys = [-2.0 + 4.0 * i / 9.0 for i in range(10)]

def rotating_flow(t: float):
    ca, sa = math.cos(2.0 * t), math.sin(2.0 * t)
    u = fx.Matrix([[ca * (-y) - sa * x for x in xs] for y in ys])
    v = fx.Matrix([[sa * (-y) + ca * x for x in xs] for y in ys])
    return u, v

fx.quiver(rotating_flow, x=xs, y=ys, cmap="viridis", card_title="Rotating Field").show()
```

---

## Key Parameters

| Parameter | Default | Description |
| :--- | :--- | :--- |
| `u_or_x, v_or_y` | *(required)* | `(u, v)` 2D `fx.Matrix`/lists/arrays, `(x, y, u, v)` 1D vectors, or dynamic callable/generator. |
| `x`, `y` | `None` | Optional 1D or 2D grid coordinates matching `u`/`v`. |
| `c` | `None` | Optional custom scalar field for colormap coloring (defaults to vector magnitude `|v|`). |
| `cmap` | `"viridis"` | Fluxio perceptual colormap (used when `color` is `None`). |
| `color` | `None` | Fixed monochrome arrow color (disables colormap & colorbar by default). |
| `normalize` | `False` | Render all non-zero arrows with equal length while keeping color mapped to `|v|` / `c`. |
| `pivot` | `"mid"` | Arrow anchor point: `"mid"`, `"tail"`, or `"tip"`. |
| `scale` | `1.0` | Arrow length scale multiplier. |
| `stride` | `1` | Subsampling step (`stride=2` renders every 2nd row/column). |
| `no_bg` | `False` | Transparent background for Slidev decks and overlays. |
