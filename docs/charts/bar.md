# `Bar` & `barh` — Unified Vertical & Horizontal Bar Chart (`fx.Bar` / `fig.bar` / `fig.barh`)

**OOP Hierarchy**: `Visual` → `Axis2D` → **`Bar`**

Unified 2D bar chart supporting **vertical columns (`orientation="v"`)** and **horizontal bars (`orientation="h"` or `fx.barh` / `fig.barh`)** in a single class, with **`grouped`, `stacked`, `percent` (100%), and `waterfall` bridge** modes, **auto-sorting & smooth real-time *Bar Chart Race* (`sort="desc" | "asc"`)**, **floating intervals (`base=...`)**, **background rails (`track=True | float`)**, **luminous bar gradients (`gradient=True`)**, **custom `.svg`/`.png` & brand logos (`fx.Icon`)**, and **inherited `fx.Threshold` lines & zones**.

![Bar Preview](../assets/charts/bar.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Visual object (or `fx.barh(...)` shorthand for `orientation="h"`)
fx.Bar(
    cats_or_vals: Any = None,
    values: Any = None,
    *,
    orientation: str = "v",              # "v" ("vertical") | "h" ("horizontal")
    mode: str = "grouped",               # "grouped" | "stacked" | "percent" | "waterfall"
    base: float | Sequence[float] | None = None,
    sort: str | bool | None = None,      # None | "desc" (or True) | "asc" (live Bar Chart Race!)
    track: bool | float | None = None,   # None | True | numeric ceiling (e.g. 100)
    gradient: bool = False,              # Sleek linear gradient from bar base to tip
    width: float = 0.72,
    bar_radius: float = 6.0,
    color: str | Sequence[str | float] | None = None,
    cmap: str = "viridis",
    icon: fx.Icon | Sequence[fx.Icon | None] | None = None,
    show_values: bool = False,
    unit: str = "",
    precision: int | None = None,
    alpha: float = 0.92,
    label: str = "",
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xmin: float | None = None,
    xmax: float | None = None,
    xstep: float | None = None,
    ymin: float | None = None,
    ymax: float | None = None,
    ystep: float | None = None,
    xlim: tuple | None = None,
    ylim: tuple | None = None,
    grid: bool = True,
    legend: bool | str = True,
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (840, 460),
)

fx.barh(cats_or_vals=None, values=None, **kwargs) -> Bar

# 2. Directly on a Figure or SubplotSlot (superposes series when called multiple times on the same cell!)
fig.bar(cats_or_vals=None, values=None, *, orientation="v", mode="grouped", icon=None, show_values=False, label="", row=None, col=None) -> Bar
fig.barh(cats_or_vals=None, values=None, **kwargs) -> Bar
```

## Parameters & Post-Creation Mutation

| Parameter / Method | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `cats_or_vals`, `values` | `Sequence \| Mapping \| Callable \| Iterator` | `None` | Pass `(categories, values)`, a single `values` sequence, a `{cat: val}` dict, a `fn(t)` callable, or a Python generator (`yield`). |
| `orientation` | `"v" \| "h"` | `"v"` | `"v"` / `"vertical"` for vertical columns, `"h"` / `"horizontal"` (or `fx.barh` / `fig.barh`) for horizontal leaderboards. |
| `mode` | `"grouped" \| "stacked" \| "percent" \| "waterfall"` | `"grouped"` | Side-by-side grouped, cumulative stacked, 100%-normalized composition, or cumulative `waterfall` bridge (pass `None` as a value to auto-anchor a cumulative summary bar from `0`!). |
| `base` | `float \| Sequence[float] \| None` | `None` | Starting offset(s) for floating range bars (replaces both Matplotlib `bottom` and `left`). |
| `sort` | `None \| "desc" \| "asc" \| bool` | `None` | Sorts categories, values, colors, and icons automatically; on live `f(t)` / generator streams, animates smooth *Bar Chart Race* rank swaps at 60 FPS! |
| `track` | `None \| True \| float` | `None` | Draws a subtle rounded background rail behind each bar (`True` = full axis span, `float` = explicit ceiling such as `track=100`). |
| `gradient` | `bool` | `False` | Fills each bar with a smooth linear gradient from dark base to highlighted tip across `<canvas>`, PNG/GIF/MP4, and SVG. |
| `icon` | `fx.Icon \| Sequence[fx.Icon \| None] \| None` | `None` | Places a custom logo at each bar tip: local `.svg`/`.png`, `"https://..."` URL, Simple Icons brand (`"si:github"` / `fx.Icon.brand("claude")`), or Lucide/Iconify (`"lucide:pizza"`, `"mdi:hamburger"`), cached offline in `~/.cache/fluxio/icons/`. |
| `show_values`, `unit`, `precision` | `bool`, `str`, `int \| None` | `False`, `""`, `None` | Displays formatted numeric scores (e.g. `"92.6%"`) at each bar tip. |
| `bar_radius` | `float` | `6.0` | Corner rounding in pixels on the outer tip of each bar (`0.0` for sharp rectangular bars). |
| `b.add_bars(cat, val, ...)` | method | — | Appends one `(category, value)` or sequences `(cats, vals)` after creation. |
| `b.set_bar(idx_or_cat, val, ...)` | method | — | Updates a bar by integer index or category name (e.g. `b.set_bar("Gemini", 94.2)`). |
| `b.get_data(series=0)` | method | — | Returns a naturally value-sortable `list[fx.MorphItem]` (`sorted(b.get_data())`) preserving `label`, `value`, `color`, `icon`, `base`, and `total`. |
| `b.switch(swaps_or_items, ...)` | method | — | Smoothly glides bars across category slots without height deformation: accepts `(i, j)`, `[(i, j), ...]`, or a reordered/updated `list[MorphItem]` from `b.get_data()`. |
| `b.threshold(...)` | `Axis2D` method | — | Adds horizontal (`y=...`) or vertical (`x=...` on `barh`) `fx.Threshold` target lines & zones. |

## Examples

=== "1. Minimal (`Bar` & `barh`)"

    ```python
    import fluxio as fx

    fx.Bar({"Burger": 64, "Pizza": 48, "Tacos": 31}, show_values=True, unit=" k€").show()
    ```

=== "2. AI Benchmark with Brand Logos (`fx.Icon.brand(...)`) & `fx.barh`"

    ```python
    import fluxio as fx

    logos = [
        fx.Icon.brand("gemini",  badge="#ffffff"),  # or fx.Icon("si:gemini", badge="#ffffff")
        fx.Icon.brand("claude",  badge="#ffffff"),
        fx.Icon.brand("openai",  badge="#ffffff"),
        fx.Icon.brand("mistral", badge="#ffffff"),
    ]
    models = ["Gemini", "Claude", "GPT", "Mistral"]
    cols   = ["#38bdf8", "#f97316", "#10a37f", "#a855f7"]

    fig = fx.Figure(rows=1, cols=2, title="AI Model Benchmark — Vertical & Horizontal")
    fig[0, 0].bar(
        models,
        [92.6, 89.4, 88.1, 84.5],
        color=cols,
        icon=logos,
        show_values=True,
        unit="%",
        precision=1,
        card_title="MMLU Score (%)",
        ylim=(0, 120, 25),
    ).threshold(y=90, label="SOTA (90%)", color="#ef4444")

    fig[0, 1].barh(
        models,
        [168, 122, 108, 146],
        color=cols,
        icon=logos,
        show_values=True,
        unit=" tok/s",
        card_title="Throughput (barh)",
    ).threshold(x="> 140", label="Fast", color="#22c55e")
    fig.show()
    ```

    ![Bar & Barh Preview](../assets/charts/bar.png){ .fx-chart-preview }

=== "3. Waterfall Bridge (`mode='waterfall'`) & Floating Intervals (`base=...`)"

    ```python
    import fluxio as fx

    fig = fx.Figure(rows=1, cols=2, title="Financial Waterfall & Floating Temperature Ranges")
    fig[0, 0].bar(
        {"Initial": 100, "Cloud": 45, "Enterprise": 25, "Infra": -32, "R&D": -18, "Net Total": None},
        mode="waterfall",
        gradient=True,
        show_values=True,
        unit=" k€",
        card_title="Revenue Bridge (None = auto total)",
    )
    fig[0, 1].barh(
        ["Jan", "Apr", "Jul", "Oct"],
        [8, 12, 14, 10],
        base=[2, 8, 17, 9],
        track=35,
        gradient=True,
        show_values=True,
        unit=" °C",
        card_title="Min–Max Temperature Span",
    )
    fig.show()
    ```

=== "4. Grouped, Stacked & 100% Percent Modes"

    ```python
    import fluxio as fx

    cities = ["Paris", "Lyon", "Bordeaux"]
    b = fx.Bar(cities, [62, 48, 55], label="Burger", mode="percent", show_values=True, precision=0)
    b.bar(cities, [38, 52, 45], label="Pizza", color="#ef4444")
    b.show()
    ```

=== "5. Live *Bar Chart Race* (`sort='desc'`) & Terminal (`print`)"

    ```python
    import math
    import fluxio as fx

    b = fx.barh(
        lambda t: (
            ["Core 0", "Core 1", "Core 2", "Core 3"],
            [50 + 40 * math.sin(2 * math.pi * t / 2.0 + k * 0.9) for k in range(4)],
        ),
        color=["#38bdf8", "#34d399", "#f97316", "#a855f7"],
        sort="desc",
        track=100,
        gradient=True,
        show_values=True,
        unit="%",
        precision=0,
        xlim=(0, 105),
        title="Live Sorted Per-Core CPU Race",
    )
    b.save("bar_anim.gif", duration=2.0, fps=14)
    print(b)
    ```

    ![Animated Bar GIF](../assets/charts/bar_anim.gif){ .fx-chart-preview }

    ![Terminal Bar Output](../assets/charts/bar_terminal.svg){ .fx-chart-preview }

=== "6. State Extraction & Slot Morphing (`.get_data()` + `.switch(...)`)"

    ```python
    import fluxio as fx

    b = fx.Bar(
        ["Claude", "GPT", "Gemini"],
        [3.00, 2.50, 0.35],
        color=["#d97757", "#10a37f", "#38bdf8"],
        icon=[fx.Icon.brand("claude", badge="#fff"), fx.Icon.brand("openai", badge="#fff"), fx.Icon.brand("gemini", badge="#fff")],
        show_values=True,
        unit=" $/M",
        card_title="LLM Token Price — Extract, Mutate & Glide",
    )
    items = b.get_data()       # Self-sufficient, naturally value-sortable MorphItems
    items[1].value = 1.80      # Update live token price
    b.switch(sorted(items))    # Smoothly glides bars, colors & brand icons to sorted slots!
    b.show()
    ```
