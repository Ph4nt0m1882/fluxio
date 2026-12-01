# `Boxplot` — Box-and-Whisker & Raincloud-Lite (`fx.Boxplot` / `fx.boxplot` / `fig.boxplot()`)

**OOP Hierarchy**: `Visual` → `Axis2D` → **`Boxplot`**

Modern statistical box-and-whisker chart designed to fix Matplotlib's classic `boxplot` pitfalls out of the box:

- **Luminous Gradient Boxes & Crisp Median Bar** — rounded `[Q1, Q3]` boxes with a glowing median line, optional white-rimmed mean diamond (`showmeans=True`), and softened ring outliers that never collapse into a black blob on large datasets.
- **Reveal Hidden Multimodality & Sample Size Traps** — pass `points=True` (`jitter=True`) for a deterministic jittered sample strip (*raincloud-lite*) that exposes bimodal distributions instantly, and `varwidth=True` to scale box widths by $\sqrt{n}$ so tiny cohorts stand out visually.
- **Raw Samples OR Precomputed SQL / Prometheus Quantiles** — pass 1D sample lists, `{label: samples}` dicts, or pre-aggregated `{"label": ..., "q1": ..., "med": ..., "q3": ..., "whislo": ..., "whishi": ...}` dicts directly, with `fx.Icon` logos, `.threshold(...)`, and `.get_data()` + `.switch(...)` slot morphing.

![Boxplot Preview](../assets/charts/boxplot.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Boxplot
fx.Boxplot(
    data: Any = None,                          # 1D samples, [s1, s2], {label: samples}, bxp dicts, fn(t), or generator
    *,
    labels: Sequence[str] | None = None,
    whis: float | tuple[float, float] | str = 1.5,  # Tukey IQR multiplier (1.5), (5, 95) percentiles, or "minmax"
    notch: bool = False,                       # 95% median confidence interval waist
    showmeans: bool = False,                   # White-rimmed mean diamond marker
    showfliers: bool = True,                   # Outliers beyond [whislo, whishi]
    points: bool = False,                      # Deterministic jittered sample strip (raincloud-lite; alias jitter=)
    varwidth: bool = False,                    # Scale box width proportionally to sqrt(n)
    gradient: bool = True,                     # Luminous gradient fill inside [Q1, Q3]
    orientation: str = "v",                    # "v" (vertical) | "h" (horizontal)
    sort: str | bool | None = None,            # None | "desc" | "asc" (by median)
    width: float = 0.52,
    box_radius: float = 5.0,
    linewidth: float = 1.8,
    alpha: float = 0.86,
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
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (840, 460),
)

# Functional alias & Figure / SubplotSlot methods:
fx.boxplot(data=None, *, points=False, notch=False, showmeans=False, ...) -> Boxplot
fig.boxplot(data=None, *, points=False, notch=False, showmeans=False, row=None, col=None) -> Boxplot
```

## Parameters & Post-Creation Methods

| Parameter / Method | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `data` | `Sequence \| Mapping \| Callable \| Iterator` | `None` | Single sample list, list of sample arrays, `{label: samples}` dict, precomputed `{"q1", "med", "q3", "whislo", "whishi"}` dicts, `fn(t)`, or generator. |
| `whis` | `float \| (float, float) \| "minmax"` | `1.5` | Tukey IQR multiplier ($Q_1 - w\,\text{IQR}$, $Q_3 + w\,\text{IQR}$), explicit `(lo_pct, hi_pct)` percentiles such as `(5, 95)`, or `"minmax"`. |
| `points` / `jitter` | `bool` | `False` | Overlays a deterministic, non-flickering jittered sample cloud inside each box to expose multimodal clusters and sparse sample counts. |
| `varwidth` | `bool` | `False` | Scales each box's width proportionally to $\sqrt{n}$ so small-cohort groups are immediately distinguishable from large cohorts. |
| `notch`, `showmeans` | `bool`, `bool` | `False`, `False` | `notch=True` indents 95% confidence bounds ($\text{med} \pm 1.57\,\text{IQR}/\sqrt{n}$); `showmeans=True` draws the arithmetic mean diamond. |
| `bp.get_data()` / `bp.switch(...)` | methods | — | Extract `MorphItem`s valued by median (`sorted(bp.get_data())`) and smoothly glide entire box-and-whisker distributions across slots! |
| `bp.boxplot(...)` / `bp.threshold(...)` | methods | — | Append additional distribution groups or attach `fx.Threshold` target lines & zones. |

## Examples

=== "1. Minimal 1-Liner (`fx.Boxplot`)"

    ```python
    import random, fluxio as fx

    rng = random.Random(42)
    fx.Boxplot(
        {"Gemini Flash": [rng.gauss(18, 3.5) for _ in range(90)], "Baseline": [rng.gauss(34, 7.0) for _ in range(90)]},
        points=True, showmeans=True, unit=" ms", title="Inference Latency Distribution",
    ).show()
    ```

=== "2. Raincloud-Lite (`points=True`), $\sqrt{n}$ Cohort Width (`varwidth=True`) & Precomputed SQL Quantiles"

    ```python
    import random, fluxio as fx

    rng = random.Random(7)
    unimodal = [rng.gauss(50, 9) for _ in range(120)]
    bimodal  = [rng.gauss(34, 3.2) for _ in range(60)] + [rng.gauss(66, 3.2) for _ in range(60)]
    tiny     = [rng.gauss(46, 11) for _ in range(14)]

    fig = fx.Figure(rows=1, cols=2, title="Boxplot — Raincloud-Lite Strip & Precomputed SQL Quantiles", size=(940, 410))
    fig.style(background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135), radius=20)

    fig[0, 0].style(accent="#38bdf8", accent_side="left").boxplot(
        {"Gaussian (n=120)": unimodal, "Bimodal! (n=120)": bimodal, "Tiny (n=14)": tiny},
        points=True, varwidth=True, showmeans=True,
        color=["#38bdf8", "#f97316", "#a855f7"],
        card_title="points=True + varwidth=True", ylabel="Score",
    )

    fig[0, 1].style(accent="#22c55e", accent_side="right").boxplot(
        [
            {"label": "eu-west", "q1": 9, "med": 13, "q3": 19, "whislo": 5, "whishi": 28, "mean": 14.4, "n": 800},
            {"label": "us-east", "q1": 16, "med": 23, "q3": 33, "whislo": 9, "whishi": 49, "fliers": [62, 71], "n": 450},
        ],
        orientation="h", notch=True, showmeans=True, unit=" ms",
        color=["#22c55e", "#38bdf8"], card_title="Precomputed Quantiles (h)",
    ).threshold(x=45, label="SLO 45ms", color="#ef4444")
    fx.show(fig)
    ```
