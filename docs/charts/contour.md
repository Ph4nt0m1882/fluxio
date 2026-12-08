# Contour & `contourf` — `fx.contour()` & `fx.contourf()`

`Contour` (`Field2D`) renders **2D scalar field isolines** (`fill=False`, via `fx.contour()`) and **filled contour bands** (`fill=True`, via `fx.contourf()`). It uses a pure-Python **Marching Squares** engine with saddle disambiguation and symmetric 4-triangle band clipping, producing identical vector geometry across HTML5 Canvas, Pillow PNG, and SVG.

- **Native `fx.Matrix` support**: pass an `fx.Matrix` directly (real values, or complex magnitude $|Z|$), a 2D Python list, or a NumPy `ndarray` (with `NaN` holes safely skipped).
- **Topographic Inline Labels (`clabel=True`)**: automatically places tangent value badges along the longest isolines.
- **Filled Bands + Isoline Overlay (`contourf(..., lines=True)`)**: combine smooth perceptual colormap bands with crisp iso-level lines.
- **Interactive Bilinear Hover**: hovering over the Canvas displays a crosshair and the bilinear-interpolated `(x, y, z)` value.

![Contour Gallery Preview](../assets/charts/contour.png)

---

## Quick Start — Isolines vs. Filled Bands (`fig.contour` & `fig.contourf`)

```python
import math
import fluxio as fx

nx, ny = 32, 28
xs = [-3.0 + 6.0 * j / (nx - 1) for j in range(nx)]
ys = [-2.5 + 5.0 * i / (ny - 1) for i in range(ny)]

# Build a 2D potential landscape directly as an fx.Matrix
Z = fx.Matrix(
    [
        [
            math.exp(-((x - 1.0) ** 2 + (y - 0.6) ** 2))
            - 0.9 * math.exp(-((x + 1.0) ** 2 + (y + 0.5) ** 2))
            for x in xs
        ]
        for y in ys
    ]
)

fig = fx.Figure(rows=1, cols=2, title="Scalar Potential Field")
fig[0, 0].contour(Z, x=xs, y=ys, levels=8, clabel=True, cmap="viridis", card_title="Isolines")
fig[0, 1].contourf(Z, x=xs, y=ys, levels=9, lines=True, cmap="inferno", card_title="Filled Bands")
fig.show()
```

---

## Explicit Levels & Complex `fx.Matrix`

Pass a custom sorted sequence to `levels=[...]` to highlight exact thresholds (e.g. zero crossing, critical energy levels), or pass a complex `fx.Matrix` to contour its magnitude $|Z|$:

```python
import fluxio as fx

# Explicit thresholds
fx.contourf(
    Z,
    x=xs,
    y=ys,
    levels=[-0.8, -0.4, 0.0, 0.4, 0.8],
    lines=True,
    clabel=True,
    cmap="plasma",
    card_title="Custom Iso-Levels",
).show()

# Complex DFT magnitude contours
fx.contour(fx.Matrix.dft(16), levels=6, cmap="magma", card_title="DFT |Z| Contours").show()
```

---

## Dynamic & Animated Fields

Pass a callable `lambda t: ...` or a Python generator (`yield`) returning an `fx.Matrix` or 2D list:

```python
import math
import fluxio as fx

xs = [-3.0 + 6.0 * j / 23.0 for j in range(24)]
ys = [-3.0 + 6.0 * i / 23.0 for i in range(24)]

def traveling_wave(t: float) -> fx.Matrix:
    return fx.Matrix(
        [[math.sin(x + 2.0 * t) * math.cos(y - t) for x in xs] for y in ys]
    )

fx.contourf(traveling_wave, x=xs, y=ys, levels=8, cmap="viridis", card_title="Wave Field").show()
```

---

## Key Parameters

| Parameter | Default | Description |
| :--- | :--- | :--- |
| `z` | *(required)* | `fx.Matrix` (real or complex magnitude), 2D list, NumPy `ndarray`, or dynamic callable/generator. |
| `x`, `y` | `None` | Optional 1D coordinate vectors matching `ncols` and `nrows`. |
| `levels` | `10` | Integer count of auto-spaced levels or explicit sequence of threshold floats. |
| `fill` | `False` | Fill contour bands (`True` by default in `fx.contourf()` / `fig.contourf()`). |
| `lines` | `None` | Draw isolines (`True` when `fill=False`, `False` when `fill=True` unless set to `True`). |
| `clabel` | `False` | Place numeric value badges directly on isolines. |
| `cmap` | `"viridis"` | Fluxio perceptual colormap (`"viridis"`, `"plasma"`, `"magma"`, `"inferno"`, `"cividis"`, `"turbo"`). |
| `line_color` | `None` | Override isoline color (otherwise sampled from `cmap` or auto-contrasted over filled bands). |
| `linewidth` | `1.6` | Isoline stroke width in logical pixels (`1.1` default in `contourf`). |
| `colorbar` | `True` | Display the vertical value colorbar on the right. |
| `view` | `"2d"` | `"2d"` (top-down planar) or `"3d"` (3D elevated isolines / 3D draped contourf bands, with interactive `2D / 3D` badge on Canvas). |
| `geometry` | `"planar"` | `"planar"` (default 2D/3D grid) or `"spherical"` (interactive 3D orthographic globe with drag-to-orbit via `elev`, `azim`). |
| `no_bg` | `False` | Transparent background for Slidev decks and overlays. |

---

## Spherical Globe Projection (`geometry="spherical"`)

Pass `geometry="spherical"` (also supported on `fx.image`, `fx.colormesh`, `fx.quiver`, and `fx.streamplot`) to project your `[lon, lat]` field onto an interactive 3D orthographic globe with back-hemisphere culling, graticule meridians/parallels, and 60 FPS pointer drag rotation:

```python
import math
import fluxio as fx

lons = [-180.0 + 360.0 * j / 47.0 for j in range(48)]
lats = [-90.0 + 180.0 * i / 23.0 for i in range(24)]
Z = fx.Matrix(
    [
        [
            math.cos(math.radians(lat)) ** 2 * math.cos(2.0 * math.radians(lon))
            + 0.5 * math.sin(math.radians(lat))
            for lon in lons
        ]
        for lat in lats
    ]
)

fx.contourf(
    Z,
    x=lons,
    y=lats,
    levels=9,
    lines=True,
    geometry="spherical",
    elev=22,
    azim=-25,
    cmap="turbo",
    card_title="Planetary Harmonic Globe",
).show()
```
