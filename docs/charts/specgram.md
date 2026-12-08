# Specgram — Time-Frequency STFT, Mel Spectrogram & Live Audio

`fx.Specgram` (family **`Field2D`**) computes Short-Time Fourier Transform (STFT) and **Mel-scale spectrograms** (`mode="mel"`) from 1D signals, `.wav` files, or real-time microphone / PC system audio streams via **`fx.AudioStream`**, with interactive **2D heatmap ↔ 3D waterfall** switching.

![Specgram preview](../assets/charts/specgram.png)

## Quick Start

```python
import math
import fluxio as fx

fs = 4096.0
n = 4096
# Multi-component chirp + harmonic pulse
sig = [
    0.8 * math.sin(2.0 * math.pi * (180.0 + 750.0 * (i / fs)) * (i / fs))
    + 0.45 * math.sin(2.0 * math.pi * (950.0 + 180.0 * math.sin(4.0 * math.pi * i / fs)) * (i / fs))
    for i in range(n)
]

fig = fx.Figure(rows=1, cols=2, title="Time-Frequency Spectrogram", size=(960, 440))
fig[0, 0].specgram(sig, fs=fs, nfft=256, noverlap=192, cmap="magma", card_title="STFT Spectrogram (dB)")
fig[0, 1].specgram(sig, fs=fs, nfft=256, noverlap=192, mode="mel", n_mels=48, view="3d", cmap="inferno", card_title="Mel Waterfall (3D)")
fig.show()
```

## Real-Time Microphone & PC System Audio (`fx.AudioStream`)

`fx.AudioStream` is a reusable, zero-dependency (PipeWire/PulseAudio `parec`, ALSA `arecord`, optional `sounddevice`, and stdlib `.wav`) rolling audio source that plugs into `fx.specgram(...)`, `fig.specgram(...)`, or `fx.plot(...)`:

```python
import fluxio as fx

# List available microphones and PC loopback monitors
print(fx.AudioStream.list_devices())

# Live microphone spectrogram
fx.specgram(fx.AudioStream("mic", fs=16000, window_sec=4.0), mode="mel", cmap="magma").show()

# Live PC system audio (YouTube, Spotify, games...) via PipeWire/PulseAudio loopback
fx.specgram(fx.AudioStream("system", fs=16000, window_sec=4.0), cmap="inferno").show()

# Shorthand strings also work directly:
fx.specgram("mic", fs=16000).show()
fx.specgram("recording.wav").show()
```

## Key Features

- **Pure-Python Radix-2 FFT + NumPy Fast-Path**: Works out of the box with zero mandatory dependencies and automatically accelerates when NumPy is available.
- **STFT & AI-Ready Mel Filterbank**: Switch between `mode="psd"`, `mode="magnitude"`, and `mode="mel"` (`n_mels=64`), with `scale="dB"` or `"linear"` and `window="hann" | "hamming" | "blackman" | "rect"`.
- **Interactive 2D ↔ 3D Waterfall**: Click the `2D / 3D` canvas badge (or pass `view="3d"`) to orbit the time-frequency energy landscape in 3D.
