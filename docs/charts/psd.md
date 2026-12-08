# Psd — Power Spectral Density (`fx.Psd` / `fig.psd()`)

`Psd` (`Visual -> Axis2D -> Psd`) estimates the **one-sided Welch Power Spectral Density** of a 1D signal (or multiple signals side by side) in **dB/Hz** or **linear power/Hz**, with **zero mandatory dependencies** (pure-Python radix-2 FFT with automatic NumPy fast-path).

![Psd Preview](../assets/charts/psd.png)

## Quick Start

```python
import math
import fluxio as fx

fs = 4096.0
sig = [
    math.sin(2.0 * math.pi * 440.0 * i / fs)
    + 0.4 * math.sin(2.0 * math.pi * 880.0 * i / fs)
    for i in range(4096)
]

fx.psd(sig, fs=fs, nfft=512, fmax=1600.0, peaks=3, card_title="A4 + 2nd Harmonic").show()
```

## Multi-Series Comparison & Noise-Floor Thresholds

Pass a `dict[str, sequence]` to compare two or more signals (e.g. raw vs. filtered) and attach `.threshold(...)` for noise-floor or compliance limits:

```python
fig = fx.Figure(rows=1, cols=2, title="Spectral Diagnostics")
p = fig[0, 0].psd(
    {"Filtered": clean_sig, "Raw + 60 Hz Hum": noisy_sig},
    fs=4096.0,
    nfft=512,
    fmax=1800.0,
    peaks=3,
    card_title="Welch PSD (dB/Hz)",
)
p.threshold(y=-42.0, label="Noise Floor", color="#f59e0b", linestyle="dashed")

fig[0, 1].psd(clean_sig, fs=4096.0, nfft=512, scale="linear", fmax=1600.0, card_title="Linear Scale")
fig.show()
```

## Live Real-Time Spectrum Analyzer (`AudioStream` & `.wav`)

Pass `"mic"`, `"system"`, an `fx.AudioStream`, or a `.wav` file directly to `fx.psd(...)`:

```python
# Analyze a recorded WAV file
fx.psd("my_song.wav", nfft=2048, fmax=8000.0, peaks=5).show()

# Live real-time PC audio spectrum analyzer
fx.psd(fx.AudioStream("system", fs=22050, window_sec=0.5), nfft=1024, fmax=6000.0, fps=20).show()
```

## Key Parameters

| Parameter | Default | Description |
| --- | --- | --- |
| `signal` | *required* | 1D sequence, `dict[str, sequence]`, `.wav` path, `fx.AudioStream`, `"mic"`/`"system"`, callable `f(t)`, or generator. |
| `fs` | `2.0` (auto for WAV/AudioStream) | Sampling frequency in Hz. |
| `nfft` | `256` | Welch segment / FFT window length (padded to next power of 2 if needed). |
| `noverlap` | `nfft // 2` | Overlap samples between consecutive Welch segments (50% by default). |
| `window` | `"hann"` | Window function: `"hann"`, `"hamming"`, `"blackman"`, or `"rect"`. |
| `detrend` | `"mean"` | Per-segment detrending: `"mean"` (removes DC offset), `"linear"`, or `"none"`. |
| `scale` | `"dB"` | `"dB"` ($10 \log_{10}(\text{PSD})$ in dB/Hz) or `"linear"` (Power/Hz). |
| `fmin`, `fmax` | `None` | Optional frequency crop range in Hz. |
| `peaks` | `3` | Automatically annotate up to `N` prominent local spectral peaks (`0` or `False` to disable). |
| `fill`, `fill_alpha` | `True`, `0.22` | Translucent area fill beneath each PSD curve. |
