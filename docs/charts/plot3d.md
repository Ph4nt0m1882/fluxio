# Plot3D — 3D Curves, Helices & Attractors

`fx.Plot3D` (family **`Space3D`**) renders 3D spatial trajectories, Lorenz attractors, and multi-series curves. You can invoke it explicitly via `fx.plot3d(...)` / `fig.plot3d(...)` or rely on **automatic 3D detection** whenever `z` is passed to `fx.plot(x, y, z)` / `fig.plot(x, y, z)`.

![Plot3D preview](../assets/charts/plot3d.png)

## Quick Start

```python
import math
import fluxio as fx

ts = [i * 0.12 for i in range(120)]
xs = [math.cos(t) * (1.0 + 0.25 * math.cos(3 * t)) for t in ts]
ys = [math.sin(t) * (1.0 + 0.25 * math.cos(3 * t)) for t in ts]
zs = [0.45 * math.sin(3 * t) + 0.04 * t for t in ts]

fig = fx.Figure(rows=1, cols=2, title="3D Curves & Auto-Detection", size=(960, 460))
# Auto-detected 3D via fig.plot(x, y, z)
fig[0, 0].plot(xs, ys, zs, c=ts, cmap="turbo", card_title="Auto-Detected fig.plot(x, y, z)")
# Explicit multi-series fig.plot3d(...)
fig[0, 1].plot3d(xs, ys, zs, label="Strand A", color="#38bdf8", card_title="Multi-Series fig.plot3d()")
fig[0, 1].plot3d([-x for x in xs], [-y for y in ys], zs, label="Strand B", color="#f97316")
fig.show()
```

## Key Features

- **Seamless 2D → 3D Auto-Detection**: Passing `z` (or a dictionary of `(x, y, z)` 3-tuples) to `fx.plot(...)` or `fig.plot(...)` automatically constructs a `Plot3D` cell.
- **Per-Segment Colormapping & Depth Shading**: Pass a 1D `c` sequence to colormap velocity/time along the curve, or use solid series colors with subtle atmospheric depth shading.
- **Ground Shadow Projection**: `shadow=True` projects a translucent floor trace onto `z_min` so 3D elevation is immediately legible.
- **Interactive 360° Orbit**: Left-drag or right-drag anywhere on the 3D card to orbit smoothly across all angles.
