# Surface3D — Unified `surface`, `wireframe` & `trisurf`

`fx.Surface3D` (family **`Space3D`**) unifies **3D shaded surfaces** (`fig.surface`), **3D wireframes** (`fig.wireframe`), and **unstructured Delaunay triangulated surfaces** (`fig.trisurf`) into one cohesive visualization class.

![Surface3D preview](../assets/charts/surface.png)

## Quick Start

```python
import math
import fluxio as fx

xs_1d = [-2.0 + 4.0 * j / 22 for j in range(23)]
ys_1d = [-2.0 + 4.0 * i / 22 for i in range(23)]
z_grid = [
    [math.sin(math.hypot(x, y) * 2.1) / (1.0 + 0.45 * (x * x + y * y)) for x in xs_1d]
    for y in ys_1d
]

fig = fx.Figure(rows=1, cols=3, title="Unified Surface3D", size=(1260, 440))
fig[0, 0].surface(z_grid, x=xs_1d, y=ys_1d, cmap="viridis", contours=True, card_title="Shaded Surface + Floor Contours")
fig[0, 1].wireframe(z_grid, x=xs_1d, y=ys_1d, cmap="turbo", stride=2, card_title="3D Wireframe")

# Unstructured 1D (x, y, z) -> automatic Delaunay trisurf!
tx = [math.cos(k * 0.5) * (0.3 + 0.05 * k) for k in range(36)]
ty = [math.sin(k * 0.5) * (0.3 + 0.05 * k) for k in range(36)]
tz = [math.cos(x * 1.5) * math.cos(y * 1.5) for x, y in zip(tx, ty)]
fig[0, 2].trisurf(tx, ty, tz, cmap="plasma", card_title="Unstructured Delaunay Trisurf")
fig.show()
```

## Key Features

- **Three Modes, One Class**:
  - `fx.surface(Z)` / `fig.surface(Z)` renders Lambert-shaded colormapped facets (`fill=True, wireframe=True`).
  - `fx.wireframe(Z)` / `fig.wireframe(Z)` renders crisp 3D wireframe meshes (`fill=False, wireframe=True`).
  - `fx.trisurf(x, y, z)` / `fig.trisurf(x, y, z)` (or passing 1D `(x, y, z)` vectors directly to `fx.surface(x, y, z)`) automatically triangulates scattered samples via pure-Python Bowyer-Watson Delaunay triangulation.
- **Floor Contour Projection**: Set `contours=True` to project marching-triangles isolines onto the `z_min` floor beneath the 3D surface.
