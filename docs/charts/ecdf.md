# `Ecdf` — Empirical CDF: Staircase & Points + Horizontal Segments (`fx.Ecdf` / `fx.ecdf` / `fig.ecdf()`)

**OOP Hierarchy**: `Visual` → `Axis2D` → **`Ecdf`**

Zero-binning empirical cumulative distribution function ($F_n(x) = \frac{1}{n}\sum \mathbf{1}_{X_i \le x}$) supporting **both canonical statistical representations**:

- **Staircase (`mode="step"`, default)** — continuous connected empirical staircase across exact deduplicated jump points, ideal with **95% Dvoretzky–Kiefer–Wolfowitz (DKW) simultaneous confidence bands (`ci=0.95`)** or translucent fills (`fill=True`).
- **Points + Horizontal Segments (`mode="segments"` / `risers=False`)** — R-style right-continuous càdlàg representation (`●──────`) where each distinct jump starts with a crisp filled point followed by its horizontal plateau without vertical risers.
- **Complementary Survival (`complementary=True`), Scales & Median `fx.Icon` Logos** — switch to tail-latency CCDF ($1 - F_n(x)$), choose `stat="proportion" | "percent" | "count"`, attach `fx.Icon` badges at each distribution's p50 median, and add `fx.Threshold` SLA lines.

![Ecdf Preview](../assets/charts/ecdf.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Ecdf
fx.Ecdf(
    data: Any = None,                          # 1D samples, [s_0, s_1, ...], {label: samples}, fn(t), or generator
    *,
    labels: Sequence[str] | None = None,
    weights: Any = None,                       # Optional per-sample positive weights
    mode: str = "step",                        # "step" (staircase) | "segments" (points + horizontal traits ●──────)
    risers: bool | None = None,                # False is a shorthand for mode="segments"
    complementary: bool = False,               # True -> Survival / Tail CCDF (1 - F_n(x))
    stat: str = "proportion",                  # "proportion" ([0..1]) | "percent" ([0..100]%) | "count" ([0..N])
    ci: float | bool | None = None,            # Simultaneous DKW confidence band, e.g. 0.95 (or True)
    band: bool = False,                        # Shorthand for ci=0.95
    fill: bool = False,                        # Optional translucent area fill to 0
    open_rings: bool = False,                  # Optional hollow rings ○ at right end of "segments" plateaus
    orientation: str = "v",                    # "v" (x horizontal, F(x) vertical) | "h" (quantile view)
    linewidth: float = 2.3,
    linestyle: str = "solid",
    marker_size: float = 4.4,
    color: str | Sequence[str] | None = None,
    cmap: str | None = None,
    icon: fx.Icon | Sequence | None = None,    # Placed cleanly at each curve's empirical median (p50)
    alpha: float = 0.94,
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

# Functional alias & Figure / SubplotSlot methods (superposes series on the same slot!):
fx.ecdf(data=None, *, mode="step", risers=None, complementary=False, stat="proportion", ci=None, ...) -> Ecdf
fig.ecdf(data=None, *, mode="step", risers=None, complementary=False, stat="proportion", ci=None, row=None, col=None) -> Ecdf
```

## Parameters & Post-Creation Methods

| Parameter / Method | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `data` | `Sequence \| Mapping \| Callable \| Iterator` | `None` | 1D sample array, list of sample arrays, `{label: samples}` dict, `fn(t)`, or generator. |
| `mode` / `risers` | `"step" \| "segments"`, `bool` | `"step"`, `None` | `"step"` draws a connected staircase; `"segments"` (or `risers=False`) draws points followed by horizontal traits (`●──────`). |
| `complementary` | `bool` | `False` | Plots $1 - F_n(x)$ (survival / tail probability $P(X > x)$). |
| `stat` | `"proportion" \| "percent" \| "count"` | `"proportion"` | Scales the cumulative axis to `[0..1]`, `[0..100]%`, or `[0..N]`. |
| `ci` / `band` | `float \| bool \| None` | `None` | Exact simultaneous Dvoretzky–Kiefer–Wolfowitz confidence envelope (e.g. `ci=0.95`). |
| `ec.ecdf(...)` / `ec.threshold(...)` | methods | — | Superpose additional empirical distributions or attach `fx.Threshold` SLA lines (`y=0.95`, `x=50`). |

## Examples

=== "1. Minimal 1-Liner (`fx.Ecdf`)"

    ```python
    import fluxio as fx

    fx.Ecdf(
        {"v2 Edge": [11, 14, 15, 17, 19, 22, 26], "v1 Legacy": [19, 24, 28, 33, 39, 46, 58]},
        ci=0.95, unit=" ms", title="Empirical Latency CDF with 95% DKW Confidence Bands",
    ).show()
    ```

=== "2. Staircase (`mode='step'`) vs Points + Horizontal Traits (`mode='segments'`)"

    ```python
    import fluxio as fx

    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")

    fig = fx.Figure(rows=1, cols=2, title="ECDF — Staircase + DKW Band vs Points + Horizontal Segments", size=(940, 410))
    fig.style(background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135), radius=20)

    fig[0, 0].style(accent="#38bdf8", accent_side="left").ecdf(
        {
            "Flash": [10, 12, 14, 15, 16, 18, 20, 23, 27, 32],
            "Sonnet": [18, 21, 24, 27, 30, 34, 38, 43, 49, 57],
        },
        mode="step", ci=0.95, stat="percent", icon=[ic_gem, ic_cla],
        color=["#38bdf8", "#f97316"], unit=" ms", card_title="Staircase ECDF + 95% DKW", xlabel="Latency (ms)",
    ).threshold(y=95.0, label="p95 SLA", color="#ef4444")

    fig[0, 1].style(accent="#22c55e", accent_side="right").ecdf(
        {
            "Cluster A": [12, 16, 20, 25, 31, 39, 48, 60],
            "Cluster B": [19, 26, 34, 43, 52, 63, 75, 88],
        },
        mode="segments", color=["#22c55e", "#a855f7"],
        unit=" ms", card_title="Points + Horizontal Segments (mode='segments')", xlabel="Latency (ms)",
    )
    fx.show(fig)
    ```
