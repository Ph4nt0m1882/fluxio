# `Step` & `stairs` — Staircase Curves & Binned Interval Steps (`fx.Step` / `fx.step` / `fx.stairs`)

**OOP Hierarchy**: `Visual` → `Axis2D` → **`Step`**

Unified 2D staircase and interval step renderer covering both:

- **`fx.step(x, y, where="post" | "pre" | "mid")`** (`fig.step(...)`) — connects $N$ discrete knots $(x_i, y_i)$ with horizontal plateaus and vertical risers (ideal for **ML learning-rate schedules** like `MultiStepLR`, digital clock/PWM logic traces, GPU worker counts, and empirical CDFs), including **piecewise-constant open/closed jump rings** (`riser_style="none", marker="circle"` → `●───○`).
- **`fx.stairs(values, edges=None, baseline=0.0, fill=False)`** (`fig.stairs(...)`) — renders $N$ constant bin values across $N + 1$ interval boundaries `edges` (ideal for **uncluttered histogram contours**, latency quantile buckets, tariff brackets, and horizontal marginal distributions via `orientation="h"`).

![Step & stairs Preview](../assets/charts/step.png){ .fx-chart-preview }

## Signatures

```python
# 1. Discrete knot staircase (N points)
fx.Step(
    x_or_source: Any = None,
    y: Any = None,
    *,
    mode: str = "step",                        # "step" | "stairs"
    where: str = "post",                       # "post" (default) | "pre" | "mid"
    orientation: str = "v",                    # "v" | "h"
    linestyle: str = "solid",                  # "solid" | "dashed" | "dotted"
    riser_style: str | bool | None = None,     # None (match linestyle) | "solid" | "dashed" | "dotted" | "none" (or False)
    linewidth: float = 2.4,
    marker: str | fx.Icon | None = None,       # None | "circle" | "dot" | "square" | "diamond" | "triangle" | "plus" | "cross" | fx.Icon
    s: float = 7.0,                            # Marker radius in pixels
    fill: bool = False,                        # Shade polygon toward baseline (or 0.0)
    fill_alpha: float = 0.18,
    baseline: float | None = None,             # Reference baseline (defaults to None on step, 0.0 on stairs)
    alpha: float = 0.95,
    color: str | Sequence[str] | None = None,
    label: str = "",
    max_points: int = 120,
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

# Convenience constructors (both return a unified Step visual):
fx.step(x_or_source=None, y=None, *, where="post", riser_style=None, fill=False, ...) -> Step
fx.stairs(values=None, edges=None, *, baseline=0.0, fill=False, orientation="v", ...) -> Step

# 2. Directly on a Figure or SubplotSlot (superposes series when called multiple times!)
fig.step(x_or_source=None, y=None, *, where="post", riser_style=None, fill=False, row=None, col=None) -> Step
fig.stairs(values=None, edges=None, *, baseline=0.0, fill=False, orientation="v", row=None, col=None) -> Step
```

## Parameters & Post-Creation Mutation

| Parameter / Method | Type | Default | Description |
| :--- | :--- | :--- | :--- |
| `x_or_source`, `y` | `Sequence \| Mapping \| Callable \| Iterator` | `None` | Pass `(x, y)` knots, a single `y` sequence, a `{label: y}` multi-series dict, `fn(t)`, or a generator (`yield`). |
| `values`, `edges` (`stairs`) | `Sequence \| Callable`, `Sequence \| None` | `None`, `None` | $N$ interval heights over $N + 1$ `edges` (if `edges` is `None`, defaults to `[0, 1, ..., N]`). |
| `where` | `"post" \| "pre" \| "mid"` | `"post"` | `"post"` holds $y_i$ on $[x_i, x_{i+1}[$ then jumps at $x_{i+1}$; `"pre"` jumps immediately at $x_i$; `"mid"` jumps at $\frac{x_i + x_{i+1}}{2}$. |
| `riser_style` | `None \| "solid" \| "dashed" \| "dotted" \| "none"` | `None` | Style vertical jumps independently of plateaus. Use `"none"` (with `marker="circle"`) to render mathematical closed/open jump rings (`●───○`). |
| `fill`, `fill_alpha`, `baseline` | `bool`, `float`, `float \| None` | `False`, `0.18`, `None`/`0.0` | Shade area between plateaus and `baseline`. On `stairs`, `baseline=0.0` closes outer vertical ends; `baseline=None` leaves outer ends open. |
| `orientation` | `"v" \| "h"` | `"v"` | `"v"` for horizontal plateaus along X; `"h"` for vertical intervals extending horizontally along X (marginal histograms). |
| `st.add_points(...)` / `st.set_data(...)` | methods | — | Append rolling step transitions or replace `(x, y)` / `(edges, values)` in-place. |
| `st.threshold(...)` | `Axis2D` method | — | Attach `fx.Threshold` reference lines, bands, or zones. |

## Examples

=== "1. Minimal Learning-Rate Schedule (`fx.step`)"

    ```python
    import fluxio as fx

    fx.step([0, 10, 25, 40, 50], [1e-3, 3e-4, 1e-4, 3e-5, 1e-5], where="post", fill=True, ylabel="LR").show()
    ```

=== "2. Step Schedules & Binned `stairs` Histogram (`fig.step` + `fig.stairs`)"

    ```python
    import fluxio as fx

    fig = fx.Figure(rows=1, cols=2, title="Step & stairs — Schedules & Binned Distributions", size=(920, 420))
    fig[0, 0].step(
        [0, 10, 20, 30, 40],
        [1.0, 0.5, 0.25, 0.1, 0.05],
        where="post",
        fill=True,
        riser_style="dashed",
        marker="circle",
        label="MultiStepLR",
        card_title="Step Schedule (where='post')",
        xlabel="Epoch",
    )
    fig[0, 1].stairs(
        [14, 38, 52, 29, 11],
        [0, 10, 25, 50, 80, 120],
        fill=True,
        color="#f97316",
        label="p99 Latency",
        card_title="Unequal-Width Stairs (edges)",
        xlabel="Latency (ms)",
    )
    fig.show()
    ```

    ![Step & stairs Preview](../assets/charts/step.png){ .fx-chart-preview }

=== "3. Piecewise-Constant Discontinuities (`riser_style='none'` → `●───○`)"

    ```python
    import fluxio as fx

    fx.step(
        [0, 1, 2, 3, 4],
        [0.2, 0.8, 0.5, 1.0, 0.4],
        where="post",
        riser_style="none",
        marker="circle",
        s=9,
        title="Piecewise-Constant Right-Continuous Function (●───○)",
    ).show()
    ```

=== "4. Live Animated `.gif` & Terminal (`print`)"

    ```python
    import math
    import fluxio as fx

    st = fx.stairs(
        lambda t: [22 + 16 * math.sin(2 * math.pi * t / 2.0 + k * 0.8) for k in range(6)],
        edges=[0, 10, 25, 45, 70, 100, 140],
        fill=True,
        ylim=(0, 45),
        title="Live Streaming Latency Histogram (stairs)",
    )
    st.save("step_anim.gif", duration=2.0, fps=14)
    print(st)
    ```

    ![Animated Step & stairs GIF](../assets/charts/step_anim.gif){ .fx-chart-preview }

    ![Terminal Step Output](../assets/charts/step_terminal.svg){ .fx-chart-preview }
