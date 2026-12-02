# `Errorbar` — Error Bars, Confidence Bands & 2D Uncertainty Crosses (`fx.Errorbar` / `fx.errorbar` / `fig.errorbar()`)

**OOP Hierarchy**: `Visual` → `Axis2D` → **`Errorbar`**

Versatile 2D uncertainty visualization supporting both **connected curves with confidence intervals** and **discrete forest / Pareto uncertainty crosses**:

- **Symmetric & Asymmetric X / Y Uncertainties** — pass scalar `yerr=1.5`, 1D `±err_i` sequences, or asymmetric `(err_lo, err_hi)` 2-tuples (e.g. `p50` with `p10–p90` intervals) on `yerr` and/or `xerr`.
- **Clean Caps by Default (`capsize=4.5`) & Translucent Ribbon (`band=True`)** — crisp perpendicular end-caps out of the box (unlike Matplotlib's capless default), plus optional translucent confidence ribbons.
- **2D Pareto Crosses with `fx.Icon` Logos & Slot Morphing** — set `line=False` with `xerr` + `yerr` and `marker=[fx.Icon.brand(...)]` for benchmark Pareto frontiers, or use `.get_data()` + `.switch(...)` to reorder discrete seed/model runs smoothly!

![Errorbar Preview](../assets/charts/errorbar.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Errorbar
fx.Errorbar(
    x_or_y: Any = None,                        # Numeric x, category strings, y sequence, {cat: (val, err)}, fn(t), or generator
    y: Any = None,
    *,
    yerr: float | Sequence | tuple[Sequence, Sequence] | None = None,
    xerr: float | Sequence | tuple[Sequence, Sequence] | None = None,
    line: bool = True,                         # False -> discrete forest / 2D Pareto crosses (linestyle="none")
    linestyle: str | bool | None = None,       # "solid" | "dashed" | "dotted" | "none"
    linewidth: float = 2.0,
    elinewidth: float = 1.6,
    capsize: float = 4.5,                      # Perpendicular end-cap half-width in pixels
    band: bool = False,                        # Soft translucent [y - yerr_lo, y + yerr_hi] ribbon
    marker: Any = "circle",                    # 6 vector shapes ("circle", "diamond", ...) or fx.Icon(s)
    s: float | Sequence[float] = 6.5,
    color: str | Sequence[str] | None = None,
    cmap: str = "viridis",
    alpha: float = 0.92,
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

# Functional alias & Figure / SubplotSlot methods (superposes series on the same slot!):
fx.errorbar(x_or_y=None, y=None, *, yerr=None, xerr=None, line=True, band=False, ...) -> Errorbar
fig.errorbar(x_or_y=None, y=None, *, yerr=None, xerr=None, line=True, band=False, row=None, col=None) -> Errorbar
```

## Parameters & Post-Creation Methods

| Parameter / Method | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `x_or_y`, `y` | `Sequence \| Mapping \| Callable \| Iterator` | `None` | `(x, y)` sequences (numeric or categorical `x`), single `y`, `{label: (val, err)}` / `{label: (val, err_lo, err_hi)}` dict, `fn(t)`, or generator. |
| `yerr`, `xerr` | `float \| Sequence \| (Sequence, Sequence)` | `None` | Constant `±e`, per-point `±e_i`, or asymmetric `(err_lo, err_hi)` sequences. |
| `line` / `linestyle` | `bool` / `str` | `True` / `"solid"` | `line=False` disables connecting segments for discrete forest plots and 2D Pareto crosses. |
| `capsize`, `band` | `float`, `bool` | `4.5`, `False` | `capsize` sets end-cap width (`0` for capless stems); `band=True` fills a soft `[y - yerr_lo, y + yerr_hi]` ribbon. |
| `marker` | `str \| fx.Icon \| Sequence` | `"circle"` | `"circle"`, `"square"`, `"diamond"`, `"triangle"`, `"plus"`, `"cross"`, `"none"`, or `fx.Icon` logos. |
| `eb.get_data()` / `eb.switch(...)` | methods | — | Extract sortable `MorphItem`s and smoothly glide points + their error bars across X/category slots! |
| `eb.errorbar(...)` / `eb.threshold(...)` | methods | — | Superpose another uncertainty series or attach `fx.Threshold` target lines & zones. |

## Examples

=== "1. Minimal 1-Liner (`fx.Errorbar`)"

    ```python
    import fluxio as fx

    fx.Errorbar(
        {"Gemini": (92.6, 0.8), "Claude": (89.4, 1.1), "GPT": (88.1, 1.4)},
        line=False, unit="%", title="MMLU Score Across 5 Seeds (Mean ± SD)",
    ).show()
    ```

=== "2. Curves with Confidence Band (`band=True`) & 2D Pareto Crosses with `fx.Icon` Logos"

    ```python
    import fluxio as fx

    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")
    ic_gpt = fx.Icon.brand("openai", badge="#ffffff", symbol="◈")

    fig = fx.Figure(rows=1, cols=2, title="Errorbar — Multi-Seed Curves & 2D Pareto Crosses", size=(940, 410))
    fig.style(background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135), radius=20)

    epochs = [1, 2, 3, 4, 5, 6]
    fig[0, 0].style(accent="#38bdf8", accent_side="left").errorbar(
        epochs, [64, 75, 82, 87, 90, 92], yerr=([2.5, 2.2, 1.8, 1.5, 1.2, 0.9], [3.2, 2.8, 2.1, 1.7, 1.3, 1.0]),
        band=True, color="#38bdf8", label="Flash v2", unit="%", card_title="Asymmetric Band (p10–p90)", xlabel="Epoch",
    ).errorbar(
        epochs, [58, 67, 74, 79, 82, 84], yerr=2.2, linestyle="dashed", color="#f97316", label="Baseline",
    )

    fig[0, 1].style(accent="#22c55e", accent_side="right").errorbar(
        [17.5, 28.0, 34.5], [92.6, 89.4, 88.1],
        xerr=[2.1, 3.2, 4.0], yerr=[0.9, 1.2, 1.5],
        line=False, marker=[ic_gem, ic_cla, ic_gpt], color=["#38bdf8", "#d97757", "#10a37f"], s=9.5,
        unit="%", card_title="2D Pareto Frontier (xerr + yerr)", xlabel="Latency (ms)", ylabel="Accuracy (%)",
    ).threshold(y=90.0, label="SOTA", color="#ef4444")
    fx.show(fig)
    ```
