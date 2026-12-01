# `Hist` — 1D Statistical Histogram & KDE (`fx.Hist` / `fx.hist` / `fig.hist()`)

**OOP Hierarchy**: `Visual` → `Axis2D` → **`Hist`** *(strictly 2D)*

1D statistical distribution histogram with zero external dependencies:

- **Automatic & Explicit Binning** — pass `bins="auto"` (Freedman–Diaconis / Sturges), `"fd"`, `"sturges"`, `"sqrt"`, an `int`, or explicit interval boundaries `[e0, e1, ...]`, with synchronized shared edges across multi-series distributions.
- **5 Display Geometries (`histtype`)** — `"bar"` (translucent overlaid bars), `"dodge"` (side-by-side grouped bins), `"stack"` (cumulative stacked bins), `"stepfilled"` (continuous filled silhouette), and `"step"` (clean outer contour).
- **Auto-Scaled Silverman Gaussian KDE (`kde=True`)** — smooth kernel density curve automatically scaled to match `stat` (`"count"`, `"density"`, `"probability"`, or `"percent"`) and `cumulative` (`False`, `True`, or `-1` survival).

![Hist 1D Preview](../assets/charts/hist.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone 1D histogram
fx.Hist(
    data: Any = None,                          # 1D samples, {label: samples} dict, fn(t), or generator
    *,
    bins: Any = "auto",                        # "auto" | "fd" | "sturges" | "sqrt" | int | Sequence[float]
    range: tuple[float, float] | None = None,  # (lo, hi) binning domain
    weights: Sequence[float] | None = None,
    density: bool = False,                     # Shorthand for stat="density"
    stat: str = "count",                       # "count" | "density" | "probability" | "percent"
    cumulative: bool | int = False,            # False | True (CDF) | -1 (reverse survival)
    histtype: str = "bar",                     # "bar" | "stepfilled" | "step" | "stack" | "dodge"
    kde: bool = False,                         # Overlay Silverman Gaussian KDE curve matched to stat!
    orientation: str = "v",                    # "v" (vertical bars) | "h" (horizontal marginal bars)
    gap: float = 0.06,
    bar_radius: float = 3.0,
    linewidth: float = 2.0,
    alpha: float | None = None,
    color: str | Sequence[str] | None = None,
    label: str = "",
    unit: str = "",
    precision: int | None = None,
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xlim: tuple | None = None,
    ylim: tuple | None = None,
    grid: bool = True,
    legend: bool | str = True,
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (840, 460),
)

# Functional alias & Figure / SubplotSlot methods (superposes series when called repeatedly on a slot!):
fx.hist(data=None, *, bins="auto", kde=False, histtype="bar", ...) -> Hist
fig.hist(data=None, *, bins="auto", kde=False, histtype="bar", row=None, col=None) -> Hist
```

## Parameters & Post-Creation Methods

| Parameter / Method | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `data` | `Sequence \| Mapping \| Callable \| Iterator` | `None` | Raw 1D sample array, multi-series `{label: samples}` dict, `fn(t)`, or generator (`yield`). |
| `bins` | `str \| int \| Sequence[float]` | `"auto"` | `"auto"`, `"fd"`, `"sturges"`, `"sqrt"`, uniform bin count, or monotone `edges`. |
| `stat` / `density` | `str` / `bool` | `"count"` / `False` | `"count"`, `"density"` ($\sum p_i\,\Delta x_i = 1$), `"probability"`, or `"percent"` ($\sum = 100\%$). |
| `cumulative` | `bool \| int` | `False` | `True` for cumulative distribution; `-1` for reverse complementary survival ($1 - F(x)$). |
| `histtype` | `str` | `"bar"` | `"bar"`, `"stepfilled"`, `"step"`, `"stack"` (`"barstacked"`), or `"dodge"`. |
| `kde` | `bool` | `False` | Smooth Gaussian KDE overlay scaled to the active `stat` & `cumulative` mode. |
| `orientation` | `"v" \| "h"` | `"v"` | `"v"` (bins along X) or `"h"` (bins along Y, ideal for marginal distributions). |
| `cmap` | `str \| None` | `None` | Optional colormap (`"turbo"`, `"viridis"`, `"plasma"`, ...) coloring each histogram column distinctly. |
| `h.get_data()` / `h.switch(...)` | methods | — | Extract sortable per-bin `MorphItem`s (`h.get_data()`) and record smooth horizontal column-swap choreographies (`h.switch((i, j))` or `h.switch(sorted(items))`) without shrinking/growing column heights! |
| `h.hist(...)` / `h.threshold(...)` | methods | — | Superpose another distribution or attach `fx.Threshold` reference lines / zones (e.g. `p95` / `p99` SLOs). |

## Examples

=== "1. Minimal 1-Liner with KDE (`fx.Hist`)"

    ```python
    import math, fluxio as fx

    samples = [50 + 12 * math.sqrt(-2 * math.log(((i * 0.618 + 0.13) % 1) * 0.99 + 0.005)) * math.cos(i * 2.4) for i in range(300)]
    fx.Hist(samples, bins="auto", kde=True, label="Latency", xlabel="ms").show()
    ```

=== "2. Multi-Distribution `stepfilled` + KDE & Stacked / Cumulative Modes"

    ```python
    import math, fluxio as fx

    d_v1 = [62 + 11 * math.cos(i * 1.7) * math.sqrt((i % 80 + 1) / 40) for i in range(280)]
    d_v2 = [38 + 8 * math.cos(i * 2.1) * math.sqrt((i % 80 + 1) / 40) for i in range(280)]

    fig = fx.Figure(rows=1, cols=2, title="Hist — Multi-Model Latency & Cumulative Tail", size=(940, 410))
    fig.style(background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135), radius=20)

    fig[0, 0].style(accent="#38bdf8", accent_side="left").hist(
        {"v1 Baseline": d_v1, "v2 Flash": d_v2},
        bins=18, histtype="stepfilled", kde=True, color=["#f97316", "#38bdf8"],
        card_title="Overlaid stepfilled + KDE", xlabel="Latency (ms)",
    ).threshold(x=75, label="SLO 75ms", color="#ef4444")

    fig[0, 1].style(accent="#22c55e", accent_side="right").hist(
        {"v1 Baseline": d_v1, "v2 Flash": d_v2},
        bins=18, stat="percent", cumulative=True, histtype="step", kde=True,
        color=["#f97316", "#22c55e"], card_title="Cumulative Percent (CDF)", xlabel="Latency (ms)",
    )
    fx.show(fig)
    ```

=== "3. Sorting Algorithm Visualizer (`h.get_data()` + `h.switch((i, j))`)"

    ```python
    import random, fluxio as fx

    rng = random.Random(7)
    samples = [b + 0.5 for b, cnt in enumerate([9, 3, 12, 5, 1, 10, 7, 4]) for _ in range(cnt)]
    h = fx.Hist(samples, bins=list(range(9)), cmap="turbo", card_title="BubbleSort Column Swaps (.switch)")

    arr = h.get_data()
    for i in range(len(arr)):
        for j in range(len(arr) - i - 1):
            if arr[j] > arr[j + 1]:
                arr[j], arr[j + 1] = arr[j + 1], arr[j]
                h.switch((j, j + 1))  # Columns glide across bin slots at constant height!

    h.show()
    ```
