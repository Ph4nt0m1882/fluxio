# `Stem` — Discrete Stem & Lollipop Chart (`fx.Stem` / `fig.stem`)

**OOP Hierarchy**: `Visual` → `Axis2D` → **`Stem`**

Renders discrete impulses and **lollipop charts** anchored to a reference **`baseline`** (`y = 0` vertically or `x = 0` horizontally), supporting **both continuous numeric coordinates and categorical/dict labels** (ideal for **ML SHAP feature attributions**, token logits, attention weights, and impulse responses), **signed `+/-` bicoloring (`color="signed"` or `(pos_hex, neg_hex)`)**, **auto-sorting (`sort="desc" | "asc"`)**, **all 6 vector shapes + `fx.Icon` heads**, and **`fx.Threshold`**.

![Stem Preview](../assets/charts/stem.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Visual object
fx.Stem(
    x_or_y: Any = None,
    y: Any = None,
    *,
    orientation: str = "v",                    # "v" ("vertical") | "h" ("horizontal" lollipop)
    baseline: float = 0.0,                     # Reference line from which stems originate
    linestyle: str = "solid",                  # "solid" | "dashed" | "dotted"
    linewidth: float = 2.0,
    s: float | Sequence[float] = 7.0,          # Head marker radius in pixels
    sizes: float | Sequence[float] | None = None,
    color: str | tuple[str, str] | Sequence[str | float] | None = None,  # "#hex", "signed", (pos, neg), or cmap values
    neg_color: str | None = None,
    cmap: str = "viridis",
    marker: str | fx.Icon | Sequence[str | fx.Icon] = "circle",
    sort: str | bool | None = None,            # None | "desc" (or True) | "asc"
    show_values: bool = False,
    unit: str = "",
    precision: int | None = None,
    alpha: float = 0.92,
    label: str = "",
    max_points: int = 120,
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

# 2. Directly on a Figure or SubplotSlot (superposes series when called multiple times!)
fig.stem(x_or_y=None, y=None, *, orientation="v", baseline=0.0, color=None, marker="circle", sort=None, row=None, col=None) -> Stem
```

## Parameters & Post-Creation Mutation

| Parameter / Method | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `x_or_y`, `y` | `Sequence \| Mapping \| Callable \| Iterator` | `None` | Pass numeric `(x, y)`, categorical `(names, y)`, a `{feature: val}` dict, a single `y` sequence, `fn(t)`, or a generator (`yield`). |
| `orientation` | `"v" \| "h"` | `"v"` | `"v"` for vertical stems on a horizontal baseline; `"h"` for horizontal lollipop charts on a vertical baseline. |
| `baseline` | `float` | `0.0` | Reference coordinate where every stem originates. |
| `color` / `neg_color` | `str \| (pos, neg) \| Sequence` | `None` | Pass `"signed"` (emerald `>= baseline`, coral `< baseline`), a `(pos_hex, neg_hex)` tuple, `neg_color="#..."`, or per-stem colors / `cmap`. |
| `marker`, `s` | `str \| fx.Icon \| Sequence`, `float \| Sequence` | `"circle"`, `7.0` | Any of the 6 vector shapes (`"circle"`, `"square"`, `"diamond"`, `"triangle"`, `"plus"`, `"cross"`) or any `fx.Icon` at stem tips. |
| `linestyle`, `linewidth` | `"solid" \| "dashed" \| "dotted"`, `float` | `"solid"`, `2.0` | Stroke style and thickness of the stems. |
| `sort` | `None \| "desc" \| "asc"` | `None` | Automatically sorts stems (and animates smooth rank swaps on live streams!). |
| `st.add_stems(...)` / `st.set_stem(...)` | methods | — | Append new stems or mutate existing stems by index or category name after creation. |
| `st.threshold(...)` | `Axis2D` method | — | Attach `fx.Threshold` reference lines, bands, or zones. |

## Examples

=== "1. Minimal (2 lines)"

    ```python
    import fluxio as fx

    fx.Stem([0.4, -0.25, 0.82, -0.45, 0.61, 0.18], color="signed").show()
    ```

=== "2. ML SHAP Feature Attribution (`orientation='h'`, `color='signed'`, `sort='desc'`)"

    ```python
    import fluxio as fx

    shap_values = {
        "context_len": +0.46,
        "temperature": -0.34,
        "top_k_entropy": +0.29,
        "repetition_pen": -0.21,
        "system_prompt": +0.17,
    }
    fx.Stem(
        shap_values,
        orientation="h",
        color="signed",
        sort="desc",
        show_values=True,
        precision=2,
        title="SHAP Feature Attribution (Signed Lollipop)",
        xlabel="Contribution to Logit",
    ).show()
    ```

    ![Stem Preview](../assets/charts/stem.png){ .fx-chart-preview }

=== "3. Discrete Signal Impulse Response & Custom `fx.Icon` Heads"

    ```python
    import math
    import fluxio as fx

    ns = list(range(14))
    ys = [math.exp(-0.22 * n) * math.cos(0.9 * n) for n in ns]

    st = fx.Stem(ns, ys, color=("#38bdf8", "#f97316"), marker="diamond", s=8, label="h[n]", xlabel="n")
    st.threshold(y=0.5, label="Gain Ceiling", color="#ef4444")
    st.show()
    ```

=== "4. Live Animated `.gif` & Terminal (`print`)"

    ```python
    import math
    import fluxio as fx

    st = fx.Stem(
        lambda t: (
            list(range(12)),
            [math.sin(k * 0.65 - 2 * math.pi * t / 2.0) * math.exp(-0.06 * k) for k in range(12)],
        ),
        color="signed",
        ylim=(-1.2, 1.2),
        title="Live Modulated Impulse Train",
    )
    st.save("stem_anim.gif", duration=2.0, fps=14)
    print(st)
    ```

    ![Animated Stem GIF](../assets/charts/stem_anim.gif){ .fx-chart-preview }

    ![Terminal Stem Output](../assets/charts/stem_terminal.svg){ .fx-chart-preview }
