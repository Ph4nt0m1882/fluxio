from __future__ import annotations

import math
import struct
import wave
from pathlib import Path

import pytest
from PIL import Image

import fluxio as fx


def _make_sine(freq_hz: float, fs: float = 2048.0, duration_s: float = 1.0, amp: float = 1.0) -> list[float]:
    n = int(round(fs * duration_s))
    return [amp * math.sin(2.0 * math.pi * freq_hz * i / fs) for i in range(n)]


def _write_test_wav(path: Path, samples: list[float], fs: int = 8000) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(fs)
        pcm = bytearray()
        for s in samples:
            v = max(-1.0, min(1.0, s))
            pcm.extend(struct.pack("<h", int(round(v * 32767.0))))
        wf.writeframes(bytes(pcm))


def test_psd_hierarchy_welch_peak_frequency_and_scales():
    fs = 2048.0
    sig = [
        math.sin(2.0 * math.pi * 256.0 * i / fs) + 0.35 * math.sin(2.0 * math.pi * 640.0 * i / fs)
        for i in range(2048)
    ]

    p = fx.psd(sig, fs=fs, nfft=256, noverlap=128, window="hann", peaks=2, card_title="Dual-Tone Welch PSD")
    assert isinstance(p, fx.Psd)
    assert isinstance(p, fx.Axis2D)
    assert isinstance(p, fx.Visual)

    spec = p.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "psd"
    assert cell["fs"] == fs
    assert cell["nfft"] == 256
    assert cell["scale"] == "db"
    assert len(cell["series"]) == 1

    sr = cell["series"][0]
    assert len(sr["freqs"]) == 129
    assert len(sr["values"]) == 129
    # Strongest spectral peak must be at 256 Hz
    best_idx = max(range(len(sr["values"])), key=lambda k: sr["values"][k])
    assert abs(sr["freqs"][best_idx] - 256.0) <= 8.0
    # Auto-detected peaks should include 256 Hz and 640 Hz
    peak_freqs = [pk["freq"] for pk in sr["peaks"]]
    assert any(abs(f - 256.0) <= 10.0 for f in peak_freqs)
    assert any(abs(f - 640.0) <= 10.0 for f in peak_freqs)

    # Linear scale + frequency crop + detrend="linear"
    p_lin = fx.psd(sig, fs=fs, nfft=256, scale="linear", detrend="linear", fmin=100.0, fmax=800.0)
    cell_lin = p_lin.to_spec()["cells"][0]
    assert cell_lin["scale"] == "linear"
    freqs_lin = cell_lin["series"][0]["freqs"]
    assert freqs_lin[0] >= 100.0 - 1e-6
    assert freqs_lin[-1] <= 800.0 + 1e-6
    assert all(v >= 0.0 for v in cell_lin["series"][0]["values"])

    # Invalid parameters raise ValueError
    with pytest.raises(ValueError):
        fx.psd(sig, fs=fs, window="invalid_win")
    with pytest.raises(ValueError):
        fx.psd(sig, fs=fs, scale="invalid_scale")
    with pytest.raises(ValueError):
        fx.psd(sig, fs=fs, detrend="invalid_detrend")


def test_psd_multiseries_dict_wav_and_thresholds(tmp_path):
    fs = 4000.0
    s_clean = _make_sine(500.0, fs=fs, duration_s=0.5, amp=1.0)
    s_harm = [
        math.sin(2.0 * math.pi * 500.0 * i / fs) + 0.5 * math.sin(2.0 * math.pi * 1200.0 * i / fs)
        for i in range(2000)
    ]

    fig = fx.Figure(rows=1, cols=2, title="PSD Comparison & WAV", size=(860, 420))
    p0 = fig[0, 0].psd(
        {"Clean 500 Hz": s_clean, "With 1200 Hz": s_harm},
        fs=fs,
        nfft=256,
        peaks=2,
        card_title="Multi-Series PSD",
    )
    p0.threshold(y=-40.0, label="Noise Floor", color="#f59e0b")

    wav_path = tmp_path / "tone.wav"
    _write_test_wav(wav_path, _make_sine(800.0, fs=8000.0, duration_s=0.3), fs=8000)
    fig[0, 1].psd(wav_path, nfft=256, peaks=1, card_title="WAV File PSD")

    spec = fig.to_spec()
    assert len(spec["cells"][0]["series"]) == 2
    assert len(spec["cells"][0]["thresholds"]) == 1
    assert spec["cells"][1]["fs"] == 8000.0
    wav_sr = spec["cells"][1]["series"][0]
    wav_peak = max(range(len(wav_sr["values"])), key=lambda k: wav_sr["values"][k])
    assert abs(wav_sr["freqs"][wav_peak] - 800.0) <= 35.0

    png_p = fig.save(tmp_path / "psd.png", scale=1.0)
    svg_p = fig.save(tmp_path / "psd.svg")
    html_p = fig.save(tmp_path / "psd.html")
    txt_p = fig.save(tmp_path / "psd.txt")

    with Image.open(png_p) as im:
        assert im.size == (860, 420)
    assert "Multi-Series PSD" in svg_p.read_text(encoding="utf-8")
    assert '"psd"' in html_p.read_text(encoding="utf-8")
    assert "Multi-Series PSD" in txt_p.read_text(encoding="utf-8")


def test_psd_dynamic_callable_gif(tmp_path):
    fs = 1024.0

    def sweep(t: float) -> list[float]:
        f_hz = 100.0 + 250.0 * (0.5 + 0.5 * math.sin(2.0 * math.pi * t))
        return [math.sin(2.0 * math.pi * f_hz * i / fs) for i in range(512)]

    p = fx.psd(sweep, fs=fs, nfft=128, peaks=1, size=(420, 280), card_title="Live Sweep PSD")
    gif_p = p.save(tmp_path / "live_psd.gif", duration=0.4, fps=5)
    assert gif_p.exists() and gif_p.stat().st_size > 1000
