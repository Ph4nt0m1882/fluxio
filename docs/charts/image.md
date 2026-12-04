# `Image` — Light File & Hard 2D/3D Array Viewer with Optical Loupe (`fx.Image` / `fx.image` / `fig.image()`)

**OOP Hierarchy**: `Visual` → `Field2D` → **`Image`**

Unified developer-grade image and 2D/3D matrix inspector supporting both direct raster files and scientific arrays, equipped with a **3-mode circular optical magnifier (`loupe`)**, crisp pixel-grid inspection, and an interactive **A/B split wipe slider (`compare`)**:

- **Dual Input Modes (Zero Mandatory NumPy Dependency)**
  - **Light Mode**: pass a file path (`str | Path`), raw `bytes`, `PIL.Image.Image`, or `data:image/...` URI — embedded losslessly with `axes=False` and `colorbar=False` by default.
  - **Hard Mode**: pass any 2D scalar matrix `(H, W)` (mapped via `cmap` such as `"viridis"`, `"magma"`, or `"gray"`, with `vmin`/`vmax`, `colorbar=True`, `axes=True`, exact hover scalar readout, and optional `allow_3d=True` heightfield tilt) or any 3D RGB/RGBA array `(H, W, 3|4)` (`uint8` `[0..255]` or `float` `[0.0..1.0]`), plus automatic `(3|4, H, W)` PyTorch tensor transpose.
- **Circular Optical Magnifier (`.loupe(...)` / `loupe=...`)** — captures a circular source neighborhood of diameter `size` (in image pixels) centered at `(x, y)` and magnifies it by `zoom` (`rendered_diameter = size * zoom`, e.g. `20 px * 5 = 100 px`) with optional crisp square pixel grid (`interpolation="nearest"`):
  1. **`"fixed"`**: hardcoded `(x, y, size, zoom)` (in image pixels **or** normalized `0.0..1.0` fractions!) rendered identically in `<canvas>`, `.png`, and `.svg` — either centered in-place or offset to a corner (`inset="top-right" | "bottom-right" | ...`) with exact external tangent callout lines and automatic in-bounds clamping.
  2. **`"dynamic"`**: mounts a compact bottom bar with **4 live editable inputs** (`X`, `Y`, `Size`, `×Zoom`) — click any pixel or type exact numbers (keyboard events are isolated so typing inside Slidev never triggers slide navigation).
  3. **`"follow"`**: the circular lens smoothly follows the cursor on hover with a live `(x, y)` + pixel value/#hex HUD.
- **Interactive A/B Split Comparator (`compare=...`) & Non-Compressing Source Credit (`credit=...` / `caption=...`)** — drag the vertical `< >` divider to wipe between raw and processed images, and optionally display a subtle source attribution line beneath the image without compressing its aspect ratio.

![Image Preview](../assets/charts/image.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Image
fx.Image(
    source: str | Path | bytes | PIL.Image.Image | Sequence | Callable | Iterator | None = None,
    *,
    cmap: str = "viridis",                   # "viridis" | "magma" | "plasma" | "gray" | "coolwarm" | ...
    colorbar: bool | None = None,            # Auto: False for RGB/files, True for 2D scalar matrices
    colorbar_label: str = "",
    vmin: float | None = None,
    vmax: float | None = None,
    interpolation: str = "nearest",          # "nearest" (crisp pixel grid in loupe) | "bilinear" (smooth)
    aspect: str = "equal",                   # "equal" (preserve W:H) | "auto" (fill frame)
    axes: bool | None = None,                # Auto: False for RGB/files, True for 2D scalar matrices
    loupe: str | tuple | Mapping | None = None,  # "follow" | "dynamic" | (x, y, size, zoom) | dict
    compare: Any = None,                     # Optional second image/array for A/B split wipe
    compare_pos: float = 0.5,
    compare_labels: Sequence[str] | None = None,
    caption: str = "",                       # Subtle source/attribution line beneath the image
    credit: str = "",                        # Alias for `caption` (e.g. "Source : Danfoss")
    allow_3d: bool = False,                  # Enable 2D <-> 3D relief toggle on 2D scalar matrices
    view: str = "2d",
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    grid: bool = False,
    size: tuple[int, int] = (900, 520),
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
)

# Functional alias & Figure / SubplotSlot methods:
fx.image(source=None, *, cmap="viridis", interpolation="nearest", loupe=None, compare=None, ...) -> Image
fig.image(source=None, *, cmap="viridis", interpolation="nearest", loupe=None, compare=None, row=None, col=None, ...) -> Image
```

## Chainable Inspection Methods

| Method | Description |
| :--- | :--- |
| `.loupe(mode="fixed", *, x=None, y=None, size=None, zoom=4.0, multiplier=None, inset=None, color=None, pixel_grid=True)` | Attach a `'fixed'` (in-place or tangent `inset`), `'dynamic'` (4-input bottom bar), or `'follow'` (cursor hover) circular magnifier (`size * zoom`). |
| `.compare(other, *, pos=0.5, labels=("Before", "After"))` | Attach a second image or 2D/3D array with a draggable vertical `◄►` split-wipe handle. |

## Examples

### 1. Light Mode (File Path) with Follow or Dynamic 4-Input Loupe

```python
import fluxio as fx

# Cursor-following 4x pixel magnifier
fx.image("capture.png", title="Sensor Frame").loupe("follow", size=24, zoom=4).show()

# Editable 4-input bottom bar (X, Y, Size, ×Zoom) — Slidev-safe!
fx.image("capture.png", title="Interactive ROI").loupe("dynamic", x=120, y=80, size=20, zoom=5).show()
```

### 2. Hard Mode (NumPy / 2D Matrix & A/B Split + Tangent Callout Loupe)

```python
import math
import fluxio as fx

mat = [
    [math.sin(x * 0.25) * math.cos(y * 0.25) for x in range(48)]
    for y in range(36)
]

fig = fx.Figure(rows=1, cols=2, title="Computer Vision & Matrix Inspection")
fig[0, 0].image(mat, cmap="magma", card_title="2D Matrix + Callout Loupe").loupe(
    "fixed", x=24, y=18, size=10, zoom=3.5, inset="top-right"
)
fig[0, 1].image(mat, cmap="gray", colorbar=False, card_title="Live 4-Input Loupe").loupe(
    "dynamic", x=24, y=18, size=10, zoom=4
)
fig.show()
```
