# `Violinplot` — Kernel Density Violins, Split Comparisons & Raincloud (`fx.Violinplot` / `fx.violinplot` / `fig.violinplot()`)

**OOP Hierarchy**: `Visual` → `Axis2D` → **`Violinplot`**

Smooth kernel-density violin chart designed to fix Matplotlib's empty, unbounded violins out of the box:

- **Built-In Quantile Landmarks (`inner="box"` default)** — embeds a crisp mini-boxplot (`[Q1, Q3]` dark capsule + glowing white median dot) inside each violin, or switch to `inner="quartiles"` (dashed Q1/Q3 + solid median lines), `"stick"`, `"points"`, or `None`.
- **Comparative Split Half-Violins (`split=True`) & Raincloud Mode (`side="right", points=True`)** — place Before/After or v1/v2 distributions left-against-right on the exact same central axis for instant visual comparison, or pair a half-violin with opposite-side sample raindrops!
- **Exact Bounded Support (`cut=0.0` default)** — clips KDE tails cleanly at observed `[min, max]` so strictly positive metrics (latency, price) never invent impossible negative densities.

![Violinplot Preview](../assets/charts/violinplot.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Violinplot
fx.Violinplot(
    data: Any = None,                          # 1D samples, [s1, s2], {label: samples}, {cat: (left, right)}, fn(t), or generator
    *,
    labels: Sequence[str] | None = None,
    split: bool = False,                       # Pair distributions as left vs right half-violins on shared slots!
    split_labels: tuple[str, str] | None = None,
    side: str = "both",                        # "both" | "left" | "right" (combine with points=True for Raincloud!)
    inner: str | None = "box",                 # "box" | "quartiles" | "stick" | "points" | None
    points: bool = False,                      # Jittered sample raindrops (alias jitter=)
    showmeans: bool = False,
    bw: str | float = "silverman",             # "silverman" | "scott" | float bandwidth factor
    cut: float = 0.0,                          # Tail extension in bandwidth units beyond [min, max] (0 = exact support)
    scale: str = "width",                      # "width" (equal max width) | "area" | "count" (scaled by N)
    gradient: bool = True,
    orientation: str = "v",                    # "v" | "h"
    sort: str | bool | None = None,            # None | "desc" | "asc" (by median)
    width: float = 0.76,
    linewidth: float = 1.8,
    alpha: float = 0.78,
    color: str | Sequence[str] | None = None,
    cmap: str | None = None,
    icon: fx.Icon | Sequence[fx.Icon | None] | None = None,
    label: str = "",
    unit: str = "",
    precision: int | None = None,
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xlim: tuple | None = None,
    ylim: tuple | None = None,
    grid: bool = True,
    legend: bool | str | None = None,
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (840, 460),
)

# Functional alias & Figure / SubplotSlot methods:
fx.violinplot(data=None, *, split=False, inner="box", side="both", points=False, ...) -> Violinplot
fig.violinplot(data=None, *, split=False, inner="box", side="both", points=False, row=None, col=None) -> Violinplot
```

## Parameters & Post-Creation Methods

| Parameter / Method | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `data` | `Sequence \| Mapping \| Callable \| Iterator` | `None` | 1D sample array, multi-group list/dict, `{cat: (left_samples, right_samples)}` pairs with `split=True`, `fn(t)`, or generator. |
| `inner` | `"box" \| "quartiles" \| "stick" \| "points" \| None` | `"box"` | Embedded quantile summary inside each violin (`"box"` mini-boxplot + white median dot, `"quartiles"` 3 lines, `"stick"` rug lines). |
| `split` & `side` | `bool`, `"both" \| "left" \| "right"` | `False`, `"both"` | `split=True` glues left & right half-violins across a clean central seam; `side="right", points=True` renders a half-violin + raincloud drops. |
| `bw`, `cut`, `scale` | `str \| float`, `float`, `str` | `"silverman"`, `0.0`, `"width"` | Bandwidth rule (`"silverman"`, `"scott"`, or float factor), tail clipping (`0.0` = observed `[min, max]`), and cross-violin width normalization (`"width"`, `"area"`, `"count"`). |
| `vp.get_data()` / `vp.switch(...)` | methods | — | Extract `MorphItem`s valued by median and smoothly glide violins across category slots! |
| `vp.violinplot(...)` / `vp.threshold(...)` | methods | — | Superpose additional violins or attach `fx.Threshold` target lines & zones. |

## Examples

=== "1. Minimal 1-Liner (`fx.Violinplot`)"

    ```python
    import random, fluxio as fx

    rng = random.Random(42)
    fx.Violinplot(
        {"Unimodal": [rng.gauss(30, 6) for _ in range(120)], "Bimodal": [rng.gauss(20, 2.8) for _ in range(60)] + [rng.gauss(40, 2.8) for _ in range(60)]},
        inner="box", unit=" ms", title="Violinplot — Continuous Density & Mini-Boxplot",
    ).show()
    ```

=== "2. Comparative Split Half-Violins (`split=True`) & Raincloud Plot (`side='right', points=True`)"

    ```python
    import random, fluxio as fx

    rng = random.Random(7)
    fig = fx.Figure(rows=1, cols=2, title="Violinplot — Split A/B Half-Violins & Raincloud Mode", size=(940, 410))
    fig.style(background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135), radius=20)

    fig[0, 0].style(accent="#38bdf8", accent_side="left").violinplot(
        {
            "EU": ([rng.gauss(38, 6) for _ in range(90)], [rng.gauss(21, 3.5) for _ in range(90)]),
            "US": ([rng.gauss(46, 7) for _ in range(90)], [rng.gauss(26, 4.2) for _ in range(90)]),
        },
        split=True, split_labels=("v1 Baseline", "v2 Flash"), inner="quartiles",
        color=["#f97316", "#22c55e"], unit=" ms", card_title="Split Half-Violins (v1 vs v2)",
    )

    fig[0, 1].style(accent="#a855f7", accent_side="right").violinplot(
        {
            "Flash": [rng.gauss(18, 2.8) for _ in range(80)],
            "Bimodal": [rng.gauss(24, 2.4) for _ in range(45)] + [rng.gauss(39, 2.6) for _ in range(45)],
        },
        side="right", points=True, orientation="h", color=["#38bdf8", "#a855f7"],
        unit=" ms", card_title="Horizontal Raincloud (side='right' + points)",
    )
    fx.show(fig)
    ```
