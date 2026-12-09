# Polar — Continuous Polar Coordinates (`fx.polar()` / `fig.polar()` / `projection="polar"`)

`Polar` (`Visual -> Polar2D -> Polar`) renders continuous $(\theta, r)$ polar visualizations and lets you **superpose curves, trapezoidal sector bars (wind roses), scatter clouds, and radial threshold rings** in the same circular coordinate system.

![Polar Preview](../assets/charts/polar.png)

## Quick Start

```python
import math
import fluxio as fx

fig = fx.Figure(rows=1, cols=3, title="Polar Coordinates")

# 1. Stacked Wind Rose (compass, North-clockwise)
ang_deg = [i * 30.0 for i in range(12)]
w_base = [2.4, 3.8, 4.6, 3.1, 1.9, 1.4, 1.8, 2.6, 3.4, 4.2, 3.0, 2.2]
w_gust = [1.0, 1.8, 2.2, 1.2, 0.7, 0.5, 0.8, 1.1, 1.5, 1.9, 1.2, 0.9]
rose = fig[0, 0].bar(
    ang_deg, w_base,
    projection="polar", theta_unit="deg", theta_zero="N", clockwise=True, compass=True,
    inner_radius=0.14, color="#38bdf8", label="5-15 kt", card_title="Wind Rose",
)
rose.bar(ang_deg, w_gust, bottom=w_base, color="#f59e0b", label="15+ kt")

# 2. Polar Scatter (size & color growing outward with radius)
sc_th = [i * 0.42 for i in range(36)]
sc_r = [0.6 + 0.12 * i for i in range(36)]
fig[0, 1].scatter(sc_th, sc_r, s=[2.8 + 0.24 * i for i in range(36)], c=sc_r, cmap="plasma", projection="polar", card_title="Polar Scatter")

# 3. Polar Curves + radial threshold
th = [2.0 * math.pi * i / 120 for i in range(121)]
p = fig[0, 2].plot(th, [1.0 + 0.65 * math.cos(3 * t) for t in th], projection="polar", fill=True, color="#10b981", label="Main", card_title="Antenna Lobes")
p.plot(th, [0.75 + 0.40 * math.sin(2 * t) for t in th], fill=True, color="#a855f7", label="Side")
p.threshold(r=1.35, label="Gain", color="#f43f5e")

fig.show()
```

## Key Parameters

| Parameter | Default | Description |
| --- | --- | --- |
| `theta`, `r` | *required* | Angle and radius sequences, `dict[label, (theta, r)]`, or dynamic callable `f(t) -> (theta, r)`. |
| `mode` | `"line"` | `"line"` (curves/envelopes), `"bar"` (trapezoidal sectors / wind rose), or `"scatter"` (polar points). |
| `theta_unit` | `"rad"` | Input angle unit: `"rad"` or `"deg"`. |
| `theta_zero` | `"E"` | Zero-angle origin: `"E"` (East/math), `"N"` (North/compass), `"W"`, or `"S"`. |
| `clockwise` | `False` | Angle direction (`True` for compass/clock, `False` for math counter-clockwise). |
| `compass` | `False` | Display cardinal labels `N, NE, E, SE, S, SW, W, NW`. |
| `inner_radius` | `0.0` | Optional central donut hole fraction (`0.0` to `0.72`). |
| `width`, `bottom` | `None` | Angular bar width & radial baseline for stacked polar bars. |
| `s`, `c`, `cmap` | `None`, `None`, `"viridis"` | Marker sizes & colormap values for polar scatter / bars. |
