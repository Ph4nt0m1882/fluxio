# `Pie` — Grafana-Style Pie & Donut Charts (`fx.Pie` / `fx.pie` / `fig.pie()`)

**OOP Hierarchy**: `Visual` → `Polar2D` → **`Pie`**

Modern Grafana-inspired circular & donut distribution chart engineered for **zero-teleportation fluid transitions**:

- **Full Pie & Grafana Donut (`donut=True` / `inner_radius` / `wedge_width`)** — crisp angular pad gaps (`pad_angle`), radial sheen & glowing outer rim highlight (`gradient=True`), `explode` pop-outs, and an automatic **Center KPI Total** inside the donut hole (which dynamically previews the hovered slice on Canvas hover!).
- **Zero-Teleportation Fluid Value & Share Morphing** — changing one or more slice values via `.update({"API": 10})`, `.switch(...)`, discontinuous `f(t)` callables, or generators smoothly shrinks the modified wedge while **progressively expanding all remaining slices** so the circle always sums to an exact `360°` without snapping.
- **Grafana Side Legend, Spider Callouts & `fx.Icon` Badges** — right/top/bottom tabular legend with live percentages, optional non-overlapping spider leader lines (`callout=True`), custom brand logos (`fx.Icon`), and Braille TrueColor terminal rendering (`print(fig)`).

![Pie Preview](../assets/charts/pie.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Pie / Donut
fx.Pie(
    data: Any = None,                          # {label: val}, [val, ...], [(label, val), ...], fn(t), or generator
    *,
    labels: Sequence[str] | None = None,
    donut: bool | float = False,               # True -> inner_radius=0.58; float -> custom inner_radius
    inner_radius: float | None = None,         # Hole ratio in [0.0 .. 0.88]
    wedge_width: float | None = None,          # Matplotlib-compatible ring thickness (inner_radius = 1 - wedge_width)
    start_angle: float = 90.0,                 # Starting angle in degrees (90° = 12 o'clock)
    clockwise: bool = True,                    # Grafana clockwise sweep by default
    pad_angle: float = 1.8,                    # Crisp angular gap (degrees) between adjacent wedges
    corner_radius: float = 5.0,
    explode: float | Sequence[float] | Mapping[str, float] | None = None,
    gradient: bool = True,                     # Translucent radial sheen + glowing outer rim stroke
    linewidth: float = 1.8,
    show_labels: str | bool = "percent",       # "percent" | "value" | "label" | "label_percent" | "none"
    callout: bool = False,                     # Outside spider leader lines with non-overlapping Y relaxation
    center_label: str | None = None,           # Center donut KPI subtitle (defaults to "TOTAL")
    center_value: str | bool | None = None,    # Custom KPI text or False to hide center readout
    legend: str | bool = "right",              # "right" | "bottom" | "top" | "none"
    sort: str | bool | None = None,            # "desc" | "asc" | None
    transition_duration: float = 0.45,         # Fluid transition duration (seconds) on value updates / step jumps
    color: str | Sequence[str] | None = None,
    cmap: str | None = None,
    icon: Any = None,                          # fx.Icon or list of fx.Icon badges per slice
    alpha: float = 0.88,
    unit: str = "",
    precision: int | None = None,
    card_title: str = "",
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (840, 460),
)

# Functional alias & Figure / SubplotSlot methods:
fx.pie(data=None, *, labels=None, donut=False, ...) -> Pie
fig.pie(data=None, *, labels=None, donut=False, row=None, col=None) -> Pie
```

## Parameters & Post-Creation Methods

| Parameter / Method | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `data`, `labels` | `Mapping \| Sequence \| Callable \| Iterator` | `None` | `{label: value}` dict, numeric sequence (+ optional `labels`), `(label, value)` pairs, `fn(t)`, or generator. |
| `donut` / `inner_radius` / `wedge_width` | `bool \| float` | `False` | `donut=True` sets `inner_radius=0.58` with an automatic live center KPI total; `wedge_width` maps to `1 - wedge_width`. |
| `pad_angle`, `explode` | `float`, `float \| Sequence \| Mapping` | `1.8`, `None` | Angular gap in degrees between slices and radial pop-out offset per slice (supports `{label: 0.08}`). |
| `show_labels`, `callout`, `legend` | `str \| bool` | `"percent"`, `False`, `"right"` | Control on-wedge badges, spider callout leader lines, and Grafana's right/bottom/top percentage table. |
| `p.update(new_data, step_duration=...)` | method | — | Fluidly update one or more slice values (supports partial dicts like `p.update({"API": 10})`) so shrinking slices progressively expand the others with zero teleportation! |
| `p.get_data()` / `p.switch(...)` | methods | — | Extract sortable `MorphItem`s and smoothly reorder or update slices (`sorted(p.get_data(), reverse=True)`). |

## Examples

=== "1. Minimal Grafana Donut (`fx.Pie`)"

    ```python
    import fluxio as fx

    fx.Pie(
        {"Compute": 48, "Storage": 27, "Network": 15, "Cache": 10},
        donut=True,
        center_label="VRAM",
        unit=" GB",
        title="Cluster Memory Breakdown",
    ).show()
    ```

=== "2. Zero-Teleportation Fluid Value Update (`.update()`)"

    ```python
    import fluxio as fx

    # Shrink ONLY 'API' from 60 -> 10: 'DB' & 'Cache' progressively expand from 20% -> 40% each!
    p = fx.Pie(
        {"API": 60, "DB": 20, "Cache": 20},
        donut=True,
        center_label="TRAFFIC",
        unit="k",
        title="Live Traffic Shift (Fluid Morph)",
    )
    p.update({"API": 10}, step_duration=0.9)
    p.update({"API": 35, "Cache": 45}, step_duration=0.9)
    p.show()  # or p.save("traffic_shift.gif", duration=2.4)
    ```

=== "3. Brand Icons + Grafana Donut Dashboard (`fig.pie()`)"

    ```python
    import fluxio as fx

    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_cla = fx.Icon.brand("claude", badge="#ffffff", symbol="☀")
    ic_gpt = fx.Icon.brand("openai", badge="#ffffff", symbol="◈")
    ic_mis = fx.Icon.brand("mistral", badge="#ffffff", symbol="▲")

    fig = fx.Figure(rows=1, cols=2, title="Pie & Donut — AI Routing & Infra Breakdown", size=(940, 420))
    fig.style(background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135), radius=20)

    fig[0, 0].style(accent="#38bdf8", accent_side="left").pie(
        {"Gemini": 44, "Claude": 28, "GPT": 18, "Mistral": 10},
        color=["#38bdf8", "#f97316", "#10a37f", "#a855f7"],
        icon=[ic_gem, ic_cla, ic_gpt, ic_mis],
        explode={"Gemini": 0.06},
        legend="bottom",
        card_title="Model Routing Share",
    )

    fig[0, 1].style(accent="#22c55e", accent_side="right").pie(
        {"Compute": 52.4, "KV Cache": 24.8, "Storage": 14.2, "Network": 8.6},
        donut=True,
        color=["#22c55e", "#38bdf8", "#a855f7", "#f59e0b"],
        center_label="CLUSTER",
        unit=" TB",
        precision=1,
        legend="right",
        card_title="Grafana Donut (Live Total)",
    )
    fx.show(fig)
    ```
