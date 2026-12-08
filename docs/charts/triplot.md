# Triplot — `fx.triplot()` & `fx.Triplot.sierpinski()`

`Triplot` (`Field2D`) renders **unstructured 2D triangular meshes**, combining scientific **Delaunay triangulation** with **recursive nested subdivision** (Sierpiński / midpoint) and an interactive **mathematical LOD zoom** directly on the HTML5 `<canvas>`.

- **Pure-Python Bowyer-Watson Delaunay**: pass `(x, y)` with `triangles=None` to automatically compute a valid 2D Delaunay mesh with zero external dependencies.
- **Recursive Nesting (`subdivide="sierpinski" | "midpoint"`)**: subdivide every triangle recursively into 3 corner triangles (Sierpiński gasket) or 4 midpoint sub-triangles, or use the `fx.Triplot.sierpinski(depth=5)` shorthand.
- **Interactive Mathematical Zoom (`math_zoom=True`)**: independent from the global figure camera zoom — scrolling with the mouse wheel inside the plot zooms into the **mathematical coordinate space** up to **$\times 262\,000$**, using frustum culling and on-the-fly LOD subdivision at 60 FPS (drag to pan, double-click to reset).

![Triplot Gallery Preview](../assets/charts/triplot.png)

---

## Quick Start — Delaunay Mesh & Sierpiński Fractal (`fig.triplot`)

```python
import math
import fluxio as fx

xs, ys = [0.0], [0.0]
for count, rad in ((8, 0.5), (16, 1.0)):
    for k in range(count):
        ang = 2.0 * math.pi * k / count
        xs.append(rad * math.cos(ang))
        ys.append(rad * math.sin(ang))
c_vals = [math.hypot(x, y) for x, y in zip(xs, ys)]

fig = fx.Figure(rows=1, cols=2, title="Triplot & Mathematical Zoom")
fig[0, 0].triplot(xs, ys, c=c_vals, cmap="plasma", show_nodes=True, card_title="Delaunay Mesh")
fig[0, 1].triplot(
    [0.0, 1.0, 0.5],
    [0.0, 0.0, math.sqrt(3) / 2],
    triangles=[[0, 1, 2]],
    subdivide="sierpinski",
    depth=5,
    cmap="viridis",
    card_title="Sierpinski (Scroll = Math Zoom)",
)
fig.show()
```

---

## One-Line Sierpiński Shortcut

```python
import fluxio as fx

# Scroll inside the canvas to dive virtually infinitely into nested triangles!
fx.Triplot.sierpinski(depth=5, cmap="viridis").show()
```

---

## Key Parameters

| Parameter | Default | Description |
| :--- | :--- | :--- |
| `x, y` | *(required)* | 1D vertex coordinate sequences (or a dynamic callable/generator returning `(x, y)`). |
| `triangles` | `None` | Optional list of `[i, j, k]` vertex indices; `None` runs Bowyer-Watson Delaunay automatically. |
| `c` | `None` | Optional scalar values per vertex (`len == len(x)`) or per triangle (`len == len(triangles)`). |
| `subdivide` | `None` | Recursive nesting mode: `None`, `"sierpinski"` (1→3), or `"midpoint"` (1→4). |
| `depth` | `4` | Initial static subdivision depth (dynamic math zoom refines further on the fly up to depth 20). |
| `math_zoom` | `None` | Enable interactive mathematical coordinate zoom & LOD (`True` by default when `subdivide` is set). |
| `fill` | `None` | Fill triangle faces (`True` automatically when `c` or `subdivide` is provided). |
| `show_nodes` | `False` | Render vertex markers on top of the mesh. |
| `cmap` | `"viridis"` | Fluxio perceptual colormap for filled facets. |
| `no_bg` | `False` | Transparent background for Slidev decks and overlays. |
