# Scatter3D — 3D Point Clouds, Stems & Embeddings

`fx.Scatter3D` (family **`Space3D`**) renders 3D point clouds, latent embeddings, drop stems, and `fx.Icon` markers. Pass `z` to `fx.scatter(x, y, z)` / `fig.scatter(x, y, z)` for automatic 3D detection, or call `fx.scatter3d(...)` / `fig.scatter3d(...)` directly.

![Scatter3D preview](../assets/charts/scatter3d.png)

## Quick Start

```python
import math
import fluxio as fx

xs = [math.cos(i * 0.45) * (0.4 + 0.04 * i) for i in range(42)]
ys = [math.sin(i * 0.45) * (0.4 + 0.04 * i) for i in range(42)]
zs = [math.sin(i * 0.25) + 0.05 * i for i in range(42)]

fig = fx.Figure(rows=1, cols=2, title="3D Point Clouds", size=(960, 460))
fig[0, 0].scatter(xs, ys, zs, c=zs, cmap="plasma", s=8.0, card_title="Auto fig.scatter(x, y, z)")
fig[0, 1].scatter3d(xs[:18], ys[:18], zs[:18], stems=True, color="#10b981", card_title="Drop Stems fig.scatter3d()")
fig.show()
```

## Key Features

- **2D → 3D Auto-Detection**: `fx.scatter(x, y, z)` and `fig.scatter(x, y, z)` automatically return a `Scatter3D` visual.
- **Perspective Sizing & Specular Spheres**: Points are depth-sorted back-to-front with perspective foreshortening and 3D sphere highlights.
- **Drop Stems & Floor Shadows**: Enable `stems=True` for 3D lollipop drop-lines to the `z_min` floor and `shadow=True` for floor footprint dots.
- **Custom Vector & Brand Icons**: Supports `icon=fx.Icon.brand(...)` badges anchored in 3D space.
