# Bar3D — 3D Shaded Prism Bar Charts

`fx.Bar3D` (family **`Space3D`**) renders depth-sorted 3D rectangular prism bars from either a 2D matrix/grid or 1D `(x, y, z)` coordinates, with 3-face directional Lambert shading and optional categorical tick labels.

![Bar3D preview](../assets/charts/bar3d.png)

## Quick Start

```python
import fluxio as fx

perf_matrix = [
    [42, 58, 74, 65],
    [51, 79, 93, 84],
    [38, 64, 81, 72],
]

fig = fx.Figure(rows=1, cols=1, title="Throughput by Model & Batch Size", size=(760, 480))
fig.bar3d(
    perf_matrix,
    xlabels=["BS=1", "BS=4", "BS=16", "BS=32"],
    ylabels=["7B", "14B", "32B"],
    cmap="viridis",
    colorbar=True,
    zlabel="tok/s",
    card_title="3D Tensor Throughput",
)
fig.show()
```

## Key Features

- **2D Matrix or 1D `(x, y, z)` Inputs**: Pass a 2D list, `fx.Matrix`, or NumPy array directly to `fx.bar3d(Z)` / `fig.bar3d(Z)`, or pass explicit `(x, y, z, dx=..., dy=..., bottom=...)` coordinates.
- **Zero-Overdraw Camera Culling**: Only the 3 camera-facing faces of each prism are emitted and shaded (`top`, `front-X`, `front-Y`), sorted back-to-front by camera depth.
