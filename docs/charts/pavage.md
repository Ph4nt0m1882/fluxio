# `Pavage` — Escher Tessellations, Constructive `fx.Tile` & Auto-Checker (`fx.Pavage` / `fx.pavage` / `fig.pavage()`)

**OOP Hierarchy**: `Visual` → `Scene` → **`Pavage`**

Interactive 2D plane tessellation engine with a constructive **`fx.Tile`** builder, vector lattice gluing ($\vec{v}_1, \vec{v}_2$), mathematical auto-checker, and live Escher edge sculpting:

- **Constructive `fx.Tile` Builder**:
  - Start from `fx.Tile.square()`, `.hexagon()`, `.triangle()`, `.escher_monkey()`, `.escher_bird()`, or `.polygon_tile(pts)`.
  - Combine, resize, rotate, and slide pieces via `.add(shape, offset=..., scale=..., rotate=...)` and `.subtract(...)`.
  - Sculpt paired opposite edges via `.sculpt_edge("left", pts)` / `.sculpt_edge("bottom", pts)` so the complementary edge updates automatically to guarantee 100% tiling!
- **Mathematical Auto-Checker (`tile.check_tiling(v1, v2)`)**:
  - Verifies coverage, overlap, and gaps across the fundamental parallelogram `(v1, v2)` and displays a live `✓ Valid Tiling` / `⚠ Invalid` status badge.
- **Interactive Live Escher Editor (`editable=True`)**:
  - Drag the glowing control handles on the fundamental tile `(0, 0)` directly on `<canvas>` to morph the entire tiled plane at 60 FPS!

![Pavage Preview](../assets/charts/pavage.png){ .fx-chart-preview }

## Signatures

```python
fx.pavage(
    tile: Tile | str | Sequence[Sequence[float]] = "escher_monkey",
    *,
    v1: tuple[float, float] | None = None,
    v2: tuple[float, float] | None = None,
    repeat: tuple[int, int] = (5, 4),
    colors: Sequence[str] | None = None,
    show_vectors: bool = True,
    show_checker: bool = True,
    editable: bool = False,
    edge_color: str | None = None,
    linewidth: float = 1.4,
    alpha: float = 0.92,
    card_title: str = "",
    label: str = "",
    size: tuple[int, int] = (860, 480),
    title: str = "",
    theme: str = "dark",
) -> Pavage
```

## Example

```python
import fluxio as fx

# 1. Escher Monkey tessellation with live interactive sculpting handles
fx.pavage("escher_monkey", show_vectors=True, editable=True, title="Escher Monkeys (Drag Handles)").show()

# 2. Constructive Tile + Auto-Checker
tile = fx.Tile.square().add("triangle", offset=(0.5, 0.0), scale=0.35).subtract("triangle", offset=(0.5, 1.0), scale=0.35)
print(tile.check_tiling())
fx.pavage(tile, show_vectors=True, title="Custom Constructive Tile").show()
```
