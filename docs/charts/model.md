# `Model3D` — 3D Meshes, Procedural Primitives & File Loaders (`fx.Model3D` / `fx.model` / `fig.model()`)

**OOP Hierarchy**: `Visual` → `Space3D` → **`Model3D`**

Zero-dependency 3D mesh and procedural model viewer supporting **`.obj`, `.stl` (ASCII & binary), and `.ply` files**, **Python / NumPy `(vertices, faces)` arrays**, and **built-in 3D primitives**:

- **Exposition & Motion Modes (`exposition=`)**
  - `"static"` — locked camera, zero motion, manual drag disabled.
  - `"fix"` *(default)* — stationary by default, interactive pointer drag-orbit enabled.
  - `"rotate"` — smooth continuous 60 FPS auto-rotation (`rotate_speed=36.0` deg/s) with Play/Pause/Replay and manual orbit.
- **Render Modes & Isometric Projection**
  - `mode="solid" | "wireframe" | "both" | "xray"`
  - `projection="persp" | "ortho" | "isometric"` (`"isometric"` sets true orthographic `elev=35.264°`, `azim=45°`).
- **Colors & Procedural Textures (`texture=`, `colors=`)**
  - `texture="rainbow" | "normal" | "checker" | "height"`, or custom per-face / per-vertex RGB arrays or hex colors.

![Model3D Preview](../assets/charts/model.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Model3D
fx.Model3D(
    source: str | Path | tuple[Any, Any] | Mapping[str, Any] = "cube",
    *,
    mode: str = "solid",            # "solid" | "wireframe" | "both" | "xray"
    exposition: str = "fix",        # "static" | "fix" | "rotate"
    rotate_speed: float = 36.0,     # Degrees/sec when exposition="rotate"
    texture: str | None = None,     # "rainbow" | "normal" | "checker" | "height"
    colors: Any = None,             # Per-face or per-vertex hex / RGB array
    edge_color: str | None = None,
    linewidth: float = 1.4,
    alpha: float = 0.94,
    projection: str = "persp",      # "persp" | "ortho" | "isometric"
    elev: float | None = None,
    azim: float | None = None,
    cmap: str = "viridis",
    card_title: str = "",
    label: str = "",
    color: str | None = None,
    description: str = "",
    size: tuple[int, int] = (860, 480),
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
)

# Functional alias & Figure / SubplotSlot methods:
fx.model(source="cube", *, mode="solid", exposition="fix", ...) -> Model3D
fig.model(source="cube", *, mode="solid", exposition="fix", row=None, col=None, ...) -> Model3D
```

## Example — Classic 3-Step 3D Cube Exercise

```python
import fluxio as fx

fig = fx.Figure(rows=1, cols=3, title="3D Cube — Wireframe → Rotate → Rainbow", size=(1080, 400))
fig[0, 0].model("cube", mode="wireframe", exposition="static", card_title="1. Wireframe (Static)")
fig[0, 1].model("cube", mode="wireframe", exposition="rotate", card_title="2. Rotating Wireframe")
fig[0, 2].model("cube", mode="solid", texture="rainbow", exposition="rotate", card_title="3. Rainbow Rotating")
fig.show()
```
