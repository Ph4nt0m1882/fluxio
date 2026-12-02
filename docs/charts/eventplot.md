# `Eventplot` — Parallel Event Raster & Burst-Rate Header (`fx.Eventplot` / `fx.eventplot` / `fig.eventplot()`)

**OOP Hierarchy**: `Visual` → `Axis2D` → **`Eventplot`**

Modern parallel event raster visualization designed for **neuroscience spike trains (PSTH), SRE microservice incident timelines, logic analyzers, and packet/token arrival streams**:

- **Named Parallel Lanes & Rounded Track Rails (`track=True`)** — pass a `{label: timestamps}` dict, a list of timestamp sequences + `labels=[...]`, a single 1D sequence, `f(t)`, or a generator; subtle rounded rails make silent intervals as legible as active bursts.
- **Pooled Burst-Rate Envelope (`rate=True`)** — adds a clean, non-overlapping 64-point Gaussian KDE intensity header above/alongside the lanes to spotlight synchronized bursts instantly.
- **Severity Colormaps, `fx.Icon` Logos & `.switch()` Lane Gliding** — color individual events via `weights=...` + `cmap=...`, attach `fx.Icon` badges per lane, and sort/glide lanes by event count via `.get_data()` + `.switch(...)`.

![Eventplot Preview](../assets/charts/eventplot.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Eventplot
fx.Eventplot(
    data: Any = None,                          # {label: positions}, [pos_0, pos_1, ...], 1D seq, fn(t), or generator
    *,
    labels: Sequence[str] | None = None,
    weights: Any = None,                       # Per-event severity weights mapped through cmap
    orientation: str = "h",                    # "h" (time on X, lanes on Y) | "v" (time on Y, lanes on X)
    linelength: float | Sequence[float] = 0.68,
    linewidth: float = 2.2,
    track: bool = True,                        # Subtle rounded pill rail behind each lane
    rate: bool = False,                        # Non-overlapping pooled Gaussian KDE burst-rate header
    sort: str | bool | None = None,            # None | "desc" (True) | "asc" by lane event count
    color: str | Sequence[str] | None = None,
    cmap: str | None = None,                   # "viridis", "plasma", "inferno", "magma", "coolwarm", "turbo"
    icon: fx.Icon | Sequence | None = None,
    alpha: float = 0.90,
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
fx.eventplot(data=None, *, labels=None, weights=None, rate=False, track=True, ...) -> Eventplot
fig.eventplot(data=None, *, labels=None, weights=None, rate=False, track=True, row=None, col=None) -> Eventplot
```

## Parameters & Post-Creation Methods

| Parameter / Method | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `data` | `Mapping \| Sequence \| Callable \| Iterator` | `None` | `{lane: timestamps}` dict, list of timestamp sequences, 1D timestamp list, `fn(t)`, or generator. |
| `track`, `rate` | `bool`, `bool` | `True`, `False` | `track=True` draws subtle lane rails; `rate=True` adds a 64-point normalized burst-intensity curve in a dedicated header strip. |
| `weights`, `cmap` | `Sequence \| Mapping`, `str` | `None`, `None` | Color individual event ticks by severity/amplitude across a continuous colormap (`"plasma"`, `"viridis"`, ...). |
| `orientation` | `"h" \| "v"` | `"h"` | `"h"` stacks horizontal timelines along Y; `"v"` arranges vertical timelines side-by-side along X. |
| `linelength`, `linewidth` | `float \| Sequence`, `float` | `0.68`, `2.2` | Raster tick span (`0.12 .. 0.96` of lane spacing) and stroke width in pixels. |
| `ep.get_data()` / `ep.switch(...)` | methods | — | Extract `MorphItem`s valued by lane event count and smoothly glide lanes across slots (`ep.switch(sorted(ep.get_data(), reverse=True))`). |
| `ep.eventplot(...)` / `ep.threshold(...)` | methods | — | Append additional event lanes or attach `fx.Threshold` markers & incident windows. |

## Examples

=== "1. Minimal 1-Liner (`fx.Eventplot`)"

    ```python
    import fluxio as fx

    fx.Eventplot(
        {"API 500": [1.2, 4.5, 4.7, 4.9, 8.1], "DB Lock": [4.4, 4.6, 4.8], "GC Pause": [2.0, 6.5]},
        rate=True, unit=" s", title="Microservice Incident Burst Timeline",
    ).show()
    ```

=== "2. Burst-Rate Header + `fx.Icon` Logos & Per-Event Severity `weights`"

    ```python
    import fluxio as fx

    ic_py = fx.Icon.brand("python", badge="#ffffff", symbol="P")
    ic_pg = fx.Icon.brand("postgresql", badge="#ffffff", symbol="D")
    ic_rd = fx.Icon.brand("redis", badge="#ffffff", symbol="R")

    fig = fx.Figure(rows=1, cols=2, title="Eventplot — Burst-Rate Header & Severity Raster", size=(940, 410))
    fig.style(background=fx.Gradient(["#090d16", "#0f172a", "#1e1b4b"], angle=135), radius=20)

    fig[0, 0].style(accent="#38bdf8", accent_side="left").eventplot(
        {
            "Worker": [0.8, 2.2, 4.5, 4.65, 4.8, 4.95, 7.4, 8.9],
            "Postgres": [1.9, 4.45, 4.6, 4.75, 4.9, 6.8],
            "Redis": [3.1, 4.55, 4.7, 8.2],
        },
        icon=[ic_py, ic_pg, ic_rd], color=["#38bdf8", "#22c55e", "#ef4444"],
        rate=True, unit=" s", card_title="Synchronized Burst + RATE Header",
    ).threshold(x=4.4, label="Deploy", color="#f97316")

    fig[0, 1].style(accent="#a855f7", accent_side="right").eventplot(
        {"Ch 0": [0.6, 1.8, 3.2, 5.1, 6.4, 8.0], "Ch 1": [1.1, 2.9, 5.0, 5.3, 7.6], "Ch 2": [0.9, 3.4, 5.2, 8.5]},
        weights={"Ch 0": [15, 35, 60, 98, 45, 25], "Ch 1": [20, 40, 95, 88, 30], "Ch 2": [18, 50, 92, 22]},
        cmap="plasma", unit=" ms", card_title="Amplitude-Weighted Spike Raster",
    )
    fx.show(fig)
    ```
