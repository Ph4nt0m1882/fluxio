# CrossSpectrum — CSD & Coherence (`fig.csd()` / `fig.cohere()`)

`CrossSpectrum` (`Visual -> Axis2D -> CrossSpectrum`) compares **two signals `(x, y)`** in the frequency domain using Welch's averaged periodogram:

- **`fig.csd(x, y)` / `fx.csd(x, y)`**: **Cross Spectral Density** $|P_{xy}(f)|$ in `dB/Hz` or `linear` — highlights frequencies where both signals carry strong shared power.
- **`fig.cohere(x, y)` / `fx.cohere(x, y)`**: **Magnitude-Squared Coherence** $C_{xy}(f) = \frac{|P_{xy}(f)|^2}{P_{xx}(f)\,P_{yy}(f)} \in [0, 1]$ — measures linear frequency-by-frequency correlation (`1.0` = perfectly coherent, `0.0` = independent noise).

Hovering any frequency in the interactive Canvas viewer also reports the exact **Cross-Phase shift (`°`)** between `x` and `y`.

![CrossSpectrum Preview](../assets/charts/csd.png)

## Quick Start

```python
import math, random
import fluxio as fx

rng = random.Random(19)
fs = 2048.0
x, y = [], []
for i in range(4096):
    t = i / fs
    x.append(math.sin(2.0 * math.pi * 240.0 * t) + rng.gauss(0.0, 0.25))
    y.append(0.85 * math.sin(2.0 * math.pi * 240.0 * t + 0.6) + rng.gauss(0.0, 0.25))

fig = fx.Figure(rows=1, cols=2, title="Cross Spectral Analysis")
fig[0, 0].csd(x, y, fs=fs, nfft=256, fmax=950.0, card_title="Welch CSD (dB/Hz)")
c = fig[0, 1].cohere(x, y, fs=fs, nfft=256, fmax=950.0, card_title="Coherence Cxy(f)")
c.threshold(y=0.75, label="Coherent > 0.75", color="#10b981", linestyle="dashed")
fig.show()
```

## Key Parameters

| Parameter | Default | Description |
| --- | --- | --- |
| `x`, `y` | *required* | Two 1D sequences, `dict[label, (x, y)]`, or callable `f(t) -> (x, y)`. |
| `fs` | `2.0` | Sampling frequency in Hz. |
| `nfft`, `noverlap` | `256`, `nfft // 2` | Welch segment length & overlap. |
| `window`, `detrend` | `"hann"`, `"mean"` | Window (`hann`, `hamming`, `blackman`, `rect`) & detrending (`mean`, `linear`, `none`). |
| `scale` | `"dB"` (`csd`) | `"dB"` or `"linear"` (ignored for `cohere`, which is always in `[0, 1]`). |
| `fmin`, `fmax` | `None` | Frequency crop range in Hz. |
| `peaks` | `3` | Annotate up to `N` prominent peaks (`0` or `False` to disable). |
