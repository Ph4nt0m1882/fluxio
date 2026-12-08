# Spectrum — Magnitude, Phase & Angle FFT (`fig.magnitude_spectrum()`, `fig.phase_spectrum()`, `fig.angle_spectrum()`)

`Spectrum` (`Visual -> Axis2D -> Spectrum`) computes single-shot windowed FFT spectra with **zero mandatory dependencies**:

- **`fig.magnitude_spectrum(signal)` / `fx.magnitude_spectrum(signal)`**: FFT amplitude spectrum $|X(f)|$ (linear or `scale="dB"`) with automatic spectral peak badges.
- **`fig.phase_spectrum(signal)` / `fx.phase_spectrum(signal)`**: Continuous **unwrapped** phase spectrum $\operatorname{unwrap}(\arg X(f))$ in radians (`units="rad"`) or degrees (`units="deg"`).
- **`fig.angle_spectrum(signal)` / `fx.angle_spectrum(signal)`**: **Wrapped** phase angle $\arg X(f) \in [-\pi, \pi]$ (or $[-180^\circ, 180^\circ]$), cleanly segmented across wrap discontinuities.

![Spectrum Preview](../assets/charts/spectrum.png)

## Quick Start

```python
import math
import fluxio as fx

fs = 1024.0
sig = [
    math.exp(-5.0 * (i / 256))
    * (math.cos(2.0 * math.pi * 110.0 * (i - 10) / fs) + 0.55 * math.cos(2.0 * math.pi * 260.0 * (i - 10) / fs))
    for i in range(256)
]

fig = fx.Figure(rows=1, cols=3, title="FFT Magnitude, Phase & Angle")
fig[0, 0].magnitude_spectrum(sig, fs=fs, fmax=480.0, peaks=3, card_title="Magnitude |X(f)|")
fig[0, 1].phase_spectrum(sig, fs=fs, fmax=480.0, card_title="Phase (Unwrapped)")
fig[0, 2].angle_spectrum(sig, fs=fs, fmax=480.0, units="deg", card_title="Angle (Wrapped °)")
fig.show()
```

## Key Parameters

| Parameter | Default | Description |
| --- | --- | --- |
| `signal` | *required* | 1D sequence, `dict[str, sequence]`, `.wav` path, `fx.AudioStream`, callable `f(t)`, or generator. |
| `fs` | `2.0` | Sampling frequency in Hz (auto-inferred for `.wav` and `AudioStream`). |
| `window`, `detrend` | `"hann"`, `"none"` | Window function (`hann`, `hamming`, `blackman`, `rect`) & detrending (`none`, `mean`, `linear`). |
| `pad_to` | `None` | Optional zero-padding FFT length for finer frequency interpolation. |
| `scale` | `"linear"` | For `magnitude_spectrum`: `"linear"` (`|X(f)|`) or `"dB"` (`20 log10 |X(f)|`). |
| `units` | `"rad"` | For `phase_spectrum` & `angle_spectrum`: `"rad"` or `"deg"`. |
| `fmin`, `fmax` | `None` | Frequency crop range in Hz. |
