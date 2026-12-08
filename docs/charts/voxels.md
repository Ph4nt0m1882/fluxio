# Voxels — 3D Volumetric Grids with Interior Face Culling

`fx.Voxels` (family **`Space3D`**) renders 3D volumetric occupancy and scalar/color voxel grids `[nx][ny][nz]` (or `(xs, ys, zs)` voxel coordinate lists) via `fx.voxels(...)` or `fig.voxels(...)`, with automatic **hidden interior face culling** and 3-tone directional shading.

![Voxels preview](../assets/charts/voxels.png)

## Quick Start

```python
import fluxio as fx

# 7x7x7 hollow carved cube (Menger-style cross)
n = 7
vol = [
    [
        [
            (abs(i - 3) >= 2 and abs(j - 3) >= 2)
            or (abs(j - 3) >= 2 and abs(k - 3) >= 2)
            or (abs(i - 3) >= 2 and abs(k - 3) >= 2)
            for k in range(n)
        ]
        for j in range(n)
    ]
    for i in range(n)
]

fig = fx.Figure(rows=1, cols=2, title="3D Volumetric Voxels", size=(960, 460))
fig[0, 0].voxels(vol, cmap="viridis", card_title="Culled Solid Voxels (gap=0)")
fig[0, 1].voxels(vol, cmap="plasma", gap=0.18, card_title="Exploded Voxels (gap=0.18)")
fig.show()
```

## Key Features

- **Automatic Interior Face Culling**: Shared faces between adjacent occupied voxels are culled in Python (`6-bit` exterior face mask) and combined with camera back-face culling in Canvas/Pillow/SVG for crisp visuals and fast 60 FPS orbiting.
- **Boolean, Numeric, or Per-Voxel Hex Arrays**: Pass a boolean `[nx][ny][nz]` mask, numeric scalar values (colormapped via `cmap`), `#rrggbb` strings, or explicit `facecolors=...`.
- **Exploded View (`gap`)**: Set `gap=0.15` to separate individual voxel cubes and inspect internal structure.
