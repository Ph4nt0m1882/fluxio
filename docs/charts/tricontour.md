# Tricontour & tricontourf — Unstructured Contours

`fx.Tricontour` (family **`Field2D`**) unifies **`tricontour()`** (isolines) and **`tricontourf()`** (filled contour bands) over irregular 2D `(x, y, z)` point clouds or explicit triangle meshes.

![Tricontour & tricontourf preview](../assets/charts/tricontour.png)

## Quick Start

```python
import math
import fluxio as fx

# Irregular scattered samples (no regular grid required!)
xs, ys, zs = [], [], []
for ring, (count, radius, phase) in enumerate(((1, 0.0, 0.0), (10, 0.45, 0.1), (18, 0.95, 0.25), (26, 1.5, 0.05), (32, 2.0, 0.15))):
    for k in range(count):
        ang = 2.0 * math.pi * k / max(1, count) + phase
        x = radius * math.cos(ang)
        y = radius * math.sin(ang)
        z = math.exp(-0.55 * (x * x + y * y)) * math.cos(1.6 * x) + 0.35 * math.sin(1.4 * y)
        xs.append(x)
        ys.append(y)
        zs.append(z)

fig = fx.Figure(rows=1, cols=2, title="Unstructured Scalar Field", size=(960, 460))
fig[0, 0].tricontour(
    xs, ys, zs,
    levels=9,
    cmap="turbo",
    clabel=True,
    show_mesh=True,
    card_title="Isolines + clabel + Delaunay Mesh",
)
fig[0, 1].tricontourf(
    xs, ys, zs,
    levels=10,
    cmap="viridis",
    lines=True,
    show_points=True,
    colorbar=True,
    colorbar_label="z",
    card_title="Filled Bands + Sample Points",
)
fig.show()
```

## Key Features

- **Unified Class (`Tricontour(Field2D)`)**:
  - `fx.tricontour(x, y, z, ...)` / `fig.tricontour(...)` renders isolines (`fill=False`).
  - `fx.tricontourf(x, y, z, ...)` / `fig.tricontourf(...)` renders filled contour bands (`fill=True`, exact per-triangle Sutherland-Hodgman polygon clipping).
  - You can toggle `fill=True/False` and `lines=True/False` freely on the same class.
- **Automatic Delaunay Triangulation**:
  - When `triangles=None`, Fluxio computes a pure-Python Bowyer-Watson Delaunay triangulation automatically (zero SciPy or C extension required).
  - Pass explicit `triangles=[(i0, i1, i2), ...]` for custom finite-element meshes or non-convex domains with holes.
- **Mesh & Sample Overlays**:
  - `show_mesh=True` overlays the underlying triangulation wireframe.
  - `show_points=True` renders the irregular sample locations directly on top of the contours.
  - `clabel=True` places inline level badges along stitched marching-triangles polylines.
- **Interactive Canvas Hover**:
  - Hovering any triangle in the interactive viewer performs exact barycentric interpolation of `z(x, y)` inside that triangle and displays `(z, x, y)` in a sticky tooltip.
- **Dynamic Sources & All Exports**:
  - Supports `lambda t: (x, y, z)` callables and Python generators for animated `.gif` / `.mp4` / live WebSocket streaming, plus crisp `.png`, vector `.svg`, and TrueColor ANSI terminal output.

## Interactive Notebook

Explore the full set of examples in [`examples/all_examples/tricontour.ipynb`](https://github.com/fluxio-dev/fluxio/blob/main/examples/all_examples/tricontour.ipynb).
