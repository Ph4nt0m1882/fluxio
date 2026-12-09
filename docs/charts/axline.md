# Reference Lines, Segments & Spans (`fig.axhline()`, `fig.axvline()`, `fig.axline()`, `fig.hlines()`, `fig.vlines()`, `fig.axhspan()`, `fig.axvspan()`)

Attach infinite reference lines, bounded segments, half-infinite rays, and shaded bands onto **any `Axis2D` chart** (via method chaining `p.axhline(...)` or Matplotlib-style `fig[r, c].axhline(...)`), with first-class infinity support (`fx.infty`, `math.inf`, `-fx.infty`, `"infinite"`, `"infinity"`, `"-infty"`).

![Reference Lines & Spans Preview](../assets/charts/axline.png)

## Quick Start

```python
import math
import fluxio as fx

xs = [float(i) for i in range(11)]
ys = [0.45 * x + 0.75 * math.sin(x * 0.9) for x in xs]

fig = fx.Figure(rows=1, cols=2, title="Reference Lines & Spans")

# 1. Chained on a Plot (with fx.infty half-plane!)
p = fig[0, 0].plot(xs, ys, label="Signal")
p.axhspan(3.6, fx.infty, label="Alert > 3.6", color="#f43f5e", alpha=0.14)
p.axvspan(4.0, 6.0, label="Window", color="#a855f7", alpha=0.12)
p.axhline(2.0, label="Target", color="#f59e0b")
p.axvline(5.0, label="Cutoff", color="#a855f7")
p.axline((0.0, 0.0), slope=0.45, label="Trend", color="#10b981")

# 2. Matplotlib-style on a SubplotSlot (with hlines/vlines rays!)
fig[0, 1].scatter(xs, ys)
fig[0, 1].hlines([1.0, 3.0], xmin=[1.0, 4.5], xmax=[4.0, "infinite"], color="#f59e0b", label="H-Rays")
fig[0, 1].vlines([2.0, 8.0], ymin="-infty", ymax=[1.8, 3.9], color="#10b981", label="V-Rays")
fig[0, 1].axline((1.0, 0.4), (9.0, 4.0), color="#f43f5e", linestyle="dotted", label="2-Point Line")

fig.show()
```

## Infinity Bounds (`fx.infty` & String Aliases)

Fluxio exports `fx.infty` (and `fx.inf` = `math.inf`), and accepts `"inf"`, `"infinite"`, `"infinity"`, `"infty"`, `"-infty"`, `"∞"` in `xmin`/`xmax`/`ymin`/`ymax`, `xlim`/`ylim`, `hlines`/`vlines`, and `axhspan`/`axvspan`:

```python
p.hlines(2.0, xmin=0.0, xmax=fx.infty)      # Ray from x=0 to right edge
p.vlines(5.0, ymin="-infty", ymax=3.0)      # Ray from bottom edge up to y=3
p.axhspan(3.5, "infinity", label="Upper")   # Shaded upper half-plane
fx.plot(xs, ys, xlim=(0, fx.infty))         # Fixed xmin=0, auto-scaled xmax
```
