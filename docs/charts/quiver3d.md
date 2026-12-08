# Quiver3D — 3D Vector Fields

`fx.Quiver3D` (family **`Space3D`**) renders 3D vector fields `(x, y, z, u, v, w)` or 3D `[nx][ny][nz]` `(U, V, W)` grids with magnitude colormapping and depth-sorted 3D arrowheads. Calling `fx.quiver(x, y, z, u, v, w)` or `fig.quiver(x, y, z, u, v, w)` automatically detects 3D inputs and delegates to `Quiver3D`.

![Quiver3D preview](../assets/charts/quiver3d.png)

## Quick Start

```python
import math
import fluxio as fx

xs, ys, zs, us, vs, ws = [], [], [], [], [], []
for iz in (-1.0, 0.0, 1.0):
    for iy in (-1.0, 0.0, 1.0):
        for ix in (-1.0, 0.0, 1.0):
            if ix == 0 and iy == 0 and iz == 0:
                continue
            xs.append(ix); ys.append(iy); zs.append(iz)
            us.append(-iy - 0.25 * ix)
            vs.append(ix - 0.25 * iy)
            ws.append(0.55 * math.cos(0.8 * (ix * ix + iy * iy)) + 0.2 * iz)

fig = fx.Figure(rows=1, cols=2, title="3D Vector Fields", size=(960, 460))
fig[0, 0].quiver(xs, ys, zs, us, vs, ws, cmap="turbo", card_title="Auto fig.quiver(x, y, z, u, v, w)")
fig[0, 1].quiver3d(xs, ys, zs, us, vs, ws, normalize=True, cmap="viridis", card_title="Normalized fig.quiver3d()")
fig.show()
```

## Key Features

- **Automatic 2D → 3D Detection**: Passing 6 positional sequences `(x, y, z, u, v, w)` or 3 3D grids `(U, V, W)` to `fx.quiver` / `fig.quiver` automatically constructs a `Quiver3D` chart.
- **Magnitude vs. Unit-Direction Mode**: Toggle `normalize=True` to compare vector orientations uniformly while preserving true magnitude in the colormap and hover tooltip.
