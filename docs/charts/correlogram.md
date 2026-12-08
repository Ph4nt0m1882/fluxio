# Correlogram — Autocorrelation & Cross-Correlation (`fig.acorr()` / `fig.xcorr()`)

`Correlogram` (`Visual -> Axis2D -> Correlogram`) visualizes lag-domain correlation with lollipop stems (`bar_style="stem"`) or thin bars (`bar_style="bar"`), a **95% statistical significance confidence band** (`±1.96 / √N`), and automatic peak lag detection:

- **`fig.acorr(x)` / `fx.acorr(x)`**: **Autocorrelation** $R_{xx}(\tau)$ across lags `[-maxlags, +maxlags]` (or `[0, +maxlags]` with `one_sided=True`) — reveals hidden periodicity, echoes, and autocorrelation decay.
- **`fig.xcorr(x, y)` / `fx.xcorr(x, y)`**: **Cross-Correlation** $R_{xy}(\tau) = \sum_n x[n + \tau]\,y[n]$ — pins down the exact time lag / delay between two signals.

![Correlogram Preview](../assets/charts/correlogram.png)

## Quick Start

```python
import math, random
import fluxio as fx

rng = random.Random(23)
n = 260
sig_per = [math.sin(2.0 * math.pi * i / 18.0) + rng.gauss(0.0, 0.2) for i in range(n)]
base = [rng.gauss(0.0, 1.0) for _ in range(n + 20)]
y_ref = base[:n]
x_del = [0.0] * 12 + [v + rng.gauss(0.0, 0.35) for v in base[: n - 12]]

fig = fx.Figure(rows=1, cols=2, title="Auto- & Cross-Correlation")
fig[0, 0].acorr(sig_per, maxlags=36, card_title="Autocorrelation (Period = 18)")
fig[0, 1].xcorr(x_del, y_ref, maxlags=26, card_title="Cross-Correlation (Delay = +12)")
fig.show()
```

## Key Parameters

| Parameter | Default | Description |
| --- | --- | --- |
| `x`, `y` | *required* | Single sequence `x` for `acorr()`, or pair `(x, y)` for `xcorr()` (also supports dynamic callables/generators). |
| `maxlags` | `auto` | Maximum lag offset in samples (renders `[-maxlags, +maxlags]`). |
| `normed` | `True` | Normalize to correlation coefficient in `[-1, 1]` (otherwise raw covariance). |
| `detrend` | `"mean"` | Remove `"mean"`, `"linear"`, or `"none"` before correlating. |
| `one_sided` | `False` | If `True`, show only non-negative lags `[0, +maxlags]`. |
| `fs` | `None` | Optional sampling rate in Hz to label lags in seconds / milliseconds. |
| `ci` | `0.95` | Confidence level for shaded `±z / √N` significance band (`None` or `False` to hide). |
| `bar_style` | `"stem"` | `"stem"` (lollipop markers) or `"bar"` (thin vertical bars). |
| `show_peak` | `True` | Highlight & annotate the dominant period (`acorr`) or delay (`xcorr`) lag. |
