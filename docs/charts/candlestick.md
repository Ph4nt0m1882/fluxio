# Candlestick — `fx.Candlestick` / `fig.candlestick()`

![Candlestick preview](../assets/charts/candlestick.png)

`Candlestick` (`Axis2D` family) renders Japanese OHLC financial candlesticks with optional volume bars, moving average overlays (`ma=[5, 20]`), interactive OHLC crosshair tooltips, and translucent **`prediction=`** forecast candles.

## Quick Start

```python
import fluxio as fx

history = [
    ("D1", 100, 105, 98, 104, 1200),
    ("D2", 104, 109, 102, 107, 1450),
    ("D3", 107, 108, 101, 103, 1100),
    ("D4", 103, 111, 102, 110, 1800),
    ("D5", 110, 115, 108, 113, 1650),
]
forecast = [
    ("D6", 113, 118, 111, 117, 1500),
    ("D7", 117, 121, 114, 119, 1400),
]

fig = fx.Figure(1, 1, title="OHLC Price + Forecast", size=(900, 440))
fig.candlestick(history, prediction=forecast, ma=[3], show_volume=True, unit="$", label="ACME")
fig.show()
```
