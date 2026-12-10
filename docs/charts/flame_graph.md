# `FlameGraph` — Interactive CPU/Memory Call-Stack Profiling (`fx.FlameGraph` / `fx.flame_graph` / `fig.flame_graph()`)

**OOP Hierarchy**: `Visual` → `Scene` → **`FlameGraph`**

Modern, readable, interactive flame graph & icicle chart designed to make call-stack profiling actually clear and actionable:

- **Click-to-Zoom on Any Stack Frame** — click any thin or deep function bar to expand it to 100% width while dimming ancestor breadcrumbs above/below; click any ancestor or `↺ Reset Zoom` to zoom back out.
- **Readable Color Palettes (`palette="package" | "flame" | "diff"`)** — color frames by module/library (`"package"`, default) with interactive legend filtering, classic warm `"flame"`, or `"diff"` (red = regression / slower, green = speedup / faster).
- **Icicle (Top-Down) & Flame (Bottom-Up) Orientations** — `direction="icicle"` *(default, reads like code)* or `direction="flame"`.
- **Built-In Python `cProfile` Profiler (`with fg.profile():`)** — profile any Python code block in 2 lines with zero external dependencies, automatically attaching `vscode://file/<path>:<line>` links (Ctrl/Cmd+Click on a frame jumps straight to source!).

![FlameGraph Preview](../assets/charts/flame_graph.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone FlameGraph
fx.FlameGraph(
    stacks: Mapping[str, float] | Sequence[Any] | fx.Tree | None = None,
    *,
    direction: str = "icicle",      # "icicle" (top-down) | "flame" (bottom-up)
    palette: str = "package",       # "package" | "flame" | "diff"
    unit: str = "ms",
    min_pct: float = 0.0,           # Hide frames below this % of total
    card_title: str = "",
    label: str = "",
    color: str | None = None,
    description: str = "",
    size: tuple[int, int] = (920, 480),
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
)

# Functional alias & Figure / SubplotSlot methods:
fx.flame_graph(stacks=None, *, direction="icicle", palette="package", ...) -> FlameGraph
fig.flame_graph(stacks=None, *, direction="icicle", palette="package", row=None, col=None, ...) -> FlameGraph
```

## Examples

### 1. Module-Colored Icicle Chart with Click-to-Zoom

```python
import fluxio as fx

stacks = {
    "app.main;torch.train;torch.forward;cuda.matmul": 145,
    "app.main;torch.train;torch.forward;cuda.softmax": 35,
    "app.main;torch.train;torch.backward;cuda.grad_matmul": 190,
    "app.main;torch.train;optim.adamw_step": 55,
    "app.main;io.dataloader;io.decode_jpeg": 45,
    "app.main;io.dataloader;numpy.normalize": 20,
}
fx.flame_graph(stacks, palette="package", direction="icicle", unit="ms", title="PyTorch Training Step").show()
```

### 2. Live Python Profiling (`with fg.profile():`)

```python
import fluxio as fx

fg = fx.flame_graph(title="Live Python cProfile (Click to Zoom, Ctrl+Click for VS Code)", unit="ms")
with fg.profile():
    sum(i * i for i in range(100_000))
fg.show()
```
