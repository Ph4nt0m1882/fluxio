# Log & Custom Axis Scales (`fig.semilogx()`, `fig.semilogy()`, `fig.loglog()`, `xscale` / `yscale`)

Fluxio supports **arbitrary nonlinear axis scales** across `Plot` and `Axis2D` charts — synchronized across interactive `<canvas>`, Pillow PNG/GIF, vector SVG, and Terminal ANSI:

- **`fig.semilogx(x, y, base=10)` / `fx.semilogx(...)`**: logarithmic X axis (use `base=2` for doubling steps `1, 2, 4, 8, 16…`).
- **`fig.semilogy(x, y, base=10)` / `fx.semilogy(...)`**: logarithmic Y axis (linear $f(x)=x$ bends like a log; exponentials $e^{ax}$ become straight lines).
- **`fig.loglog(x, y, basex=10, basey=10)` / `fx.loglog(...)`**: logarithmic X & Y axes (power laws $y = a x^k$ become straight lines with slope $k$).
- **Generalized `xscale` / `yscale`**:
  - `"log"` / `"log10"`, `"log2"`, `"ln"`, `("log", base)`
  - `"symlog"` / `("symlog", linthresh)` (handles `0` and negative values cleanly)
  - `"sqrt"` (square-root scale)
  - **Custom sequence** `[1, 2, 3, 5, 8, 13, 21]` (every term spaced uniformly along the axis)
  - **Arbitrary monotone Python callable** `lambda v: v ** (1 / 3)` (compiled to a JSON LUT for 60 FPS Canvas rendering!)

![Log & Custom Scales Preview](../assets/charts/loglog.png)

## Quick Start

```python
import math
import fluxio as fx

fig = fx.Figure(rows=1, cols=3, title="Log & Custom Scales")

# 1. semilogy (base 10)
xs = [float(i) for i in range(1, 31)]
p0 = fig[0, 0].semilogy(xs, [math.exp(0.18 * x) for x in xs], label="exp(0.18x)", card_title="semilogy()")
p0.plot(xs, xs, label="f(x) = x")

# 2. semilogx with base=2 (doubling steps)
fig[0, 1].semilogx([1, 2, 4, 8, 16, 32, 64], [12, 23, 42, 68, 84, 93, 97], base=2, marker="circle", card_title="semilogx(base=2)")

# 3. loglog power laws
xs3 = [10.0 ** (i / 12.0) for i in range(0, 37)]
p2 = fig[0, 2].loglog(xs3, [x * x for x in xs3], label="x²", card_title="loglog()")
p2.plot(xs3, xs3, label="x")
p2.plot(xs3, [math.sqrt(x) for x in xs3], label="√x")

fig.show()
```

## Custom Sequence & Callable Scales

```python
# Equal visual spacing on a custom sequence (e.g. Fibonacci or powers of 2)
fx.plot([1, 2, 3, 5, 8, 13, 21], [2, 4, 5, 7, 10, 14, 19], xscale=[1, 2, 3, 5, 8, 13, 21]).show()

# Any monotone Python function as an axis scale
fx.plot(range(1, 50), [x ** 2 for x in range(1, 50)], yscale=lambda v: v ** (1 / 3)).show()
```
