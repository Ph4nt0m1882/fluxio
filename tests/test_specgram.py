import math
import struct
import wave
from PIL import Image
import pytest
import fluxio as fx


def _make_sine(freq_hz: float, fs: float, duration_s: float) -> list[float]:
    n = int(round(fs * duration_s))
    return [math.sin(2.0 * math.pi * freq_hz * i / fs) for i in range(n)]


def _write_test_wav(path, samples: list[float], fs: int = 8000) -> None:
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(fs)
        raw = struct.pack(
            f"<{len(samples)}h",
            *(max(-32767, min(32767, int(round(v * 32767)))) for v in samples),
        )
        wf.writeframes(raw)


def test_specgram_hierarchy_stft_peak_frequency_and_modes():
    assert issubclass(fx.Specgram, fx.Field2D)
    assert issubclass(fx.Specgram, fx.Visual)
    assert [c for c in fx.Specgram.__mro__ if c is not object] == [
        fx.Specgram,
        fx.Field2D,
        fx.Visual,
    ]

    fs = 4096.0
    sig = _make_sine(512.0, fs=fs, duration_s=0.5)
    sp = fx.specgram(sig, fs=fs, nfft=256, noverlap=128, window="hann", scale="dB")
    cell = sp.to_spec()["cells"][0]
    assert cell["kind"] == "specgram"
    assert cell["allow_3d"] is True
    assert cell["nrows"] == 129  # nfft // 2 + 1
    assert cell["ncols"] >= 10

    # Verify peak energy is concentrated right at 512 Hz (bin 32 for fs=4096, nfft=256)
    freqs = cell["y"]
    vals = cell["values"]
    mid_col = cell["ncols"] // 2
    col_vals = [vals[r][mid_col] for r in range(cell["nrows"])]
    peak_row = max(range(len(col_vals)), key=lambda r: col_vals[r])
    assert abs(freqs[peak_row] - 512.0) <= fs / 256.0

    # Mel spectrogram mode & frequency cropping
    sp_mel = fx.specgram(sig, fs=fs, nfft=256, mode="mel", n_mels=32, fmin=100.0, fmax=1800.0)
    mel_cell = sp_mel.to_spec()["cells"][0]
    assert mel_cell["mode"] == "mel"
    assert mel_cell["nrows"] == 32
    assert mel_cell["y_domain"][0] >= 99.0
    assert mel_cell["y_domain"][1] <= 1801.0

    # Magnitude linear mode & validation
    sp_lin = fx.specgram(sig, fs=fs, nfft=128, mode="magnitude", scale="linear", window="blackman")
    assert sp_lin.to_spec()["cells"][0]["scale"] == "linear"
    with pytest.raises(ValueError):
        fx.specgram(sig, window="invalid_win")


def test_audiostream_wav_file_and_specgram_integration(tmp_path):
    wav_path = tmp_path / "tone_440.wav"
    sig = _make_sine(440.0, fs=8000.0, duration_s=0.4)
    _write_test_wav(wav_path, sig, fs=8000)

    # 1. Direct WAV path in fx.specgram
    sp_wav = fx.specgram(wav_path, nfft=256)
    cell = sp_wav.to_spec()["cells"][0]
    assert cell["fs"] == 8000.0
    assert cell["ncols"] >= 10

    # 2. Reusable AudioStream wrapping the WAV file (callable/iterable ring buffer)
    with fx.AudioStream(wav_path, window_sec=0.15, step_sec=0.05) as stream:
        assert stream.fs == 8000
        frame0 = stream(0.0)
        frame1 = stream(0.05)
        assert len(frame0) == int(round(8000 * 0.15))
        assert len(frame1) == len(frame0)
        sp_stream = fx.specgram(stream, nfft=128)
        assert sp_stream.is_dynamic is True
        c_st = sp_stream.to_spec()["cells"][0]
        assert c_st["fs"] == 8000.0

    # 3. Device discovery helper returns a list of dicts without crashing
    devs = fx.AudioStream.list_devices()
    assert isinstance(devs, list)

    # 4. Leading/trailing silence trimming on WAV recording
    padded_wav = tmp_path / "padded.wav"
    padded_sig = [0.0] * 1600 + _make_sine(440.0, fs=8000.0, duration_s=0.1) + [0.0] * 1600
    _write_test_wav(padded_wav, padded_sig, fs=8000)
    trimmed, t_fs = fx.AudioStream.record(padded_wav, trim_silence=True, pad_sec=0.01)
    assert t_fs == 8000
    assert len(trimmed) < len(padded_sig) - 2400
    assert len(trimmed) >= 800


def test_specgram_subplots_2d_3d_and_all_exports(tmp_path):
    fs = 2048.0
    n = 1024
    # Linear chirp from 80 Hz -> 700 Hz
    chirp = [
        math.sin(2.0 * math.pi * (80.0 + 310.0 * (i / fs)) * (i / fs))
        for i in range(n)
    ]

    fig = fx.Figure(rows=1, cols=2, title="Specgram 2D & 3D", size=(840, 420))
    fig[0, 0].specgram(chirp, fs=fs, nfft=128, noverlap=96, cmap="magma", card_title="Chirp STFT (2D)")
    fig[0, 1].specgram(chirp, fs=fs, nfft=128, noverlap=96, mode="mel", n_mels=32, view="3d", cmap="inferno", card_title="Mel Waterfall (3D)")

    png_p = fig.save(tmp_path / "specgram.png", scale=1.0)
    svg_p = fig.save(tmp_path / "specgram.svg")
    html_p = fig.save(tmp_path / "specgram.html")
    txt_p = fig.save(tmp_path / "specgram.txt")

    with Image.open(png_p) as im:
        assert im.size == (840, 420)
    assert "Chirp STFT" in svg_p.read_text(encoding="utf-8")
    assert "specgram" in html_p.read_text(encoding="utf-8")
    assert "Chirp STFT" in txt_p.read_text(encoding="utf-8")


def test_specgram_dynamic_callable_gif(tmp_path):
    fs = 1024.0

    def live_tone(t: float) -> list[float]:
        f_hz = 120.0 + 180.0 * (0.5 + 0.5 * math.sin(2.0 * math.pi * t))
        return [math.sin(2.0 * math.pi * f_hz * i / fs) for i in range(512)]

    sp = fx.specgram(live_tone, fs=fs, nfft=128, noverlap=64, size=(420, 280), card_title="Live Tone")
    gif_p = sp.save(tmp_path / "live_spec.gif", duration=0.4, fps=5)
    assert gif_p.exists() and gif_p.stat().st_size > 1000


def test_audio_stream_cumulative_auto_trim_and_stop(tmp_path):
    fs = 4000
    out_wav = tmp_path / "recorded.wav"
    stream = fx.AudioStream(
        source="system",
        fs=fs,
        accumulate=True,
        trim_silence=True,
        silence_threshold=0.01,
        pad_sec=0.02,
        auto_stop_silence=0.25,
        save_wav=out_wav,
    )
    sp = fx.specgram(stream, nfft=128, window_sec=2.0, card_title="Live Cumulative")
    assert sp.is_dynamic is True
    assert sp.recording_finished is False

    # 1. Leading silence is ignored (not appended to recording)
    stream._ingest_chunk([0.0] * 1000)
    stream._ingest_chunk([0.0] * 1000)
    assert not stream.finished
    assert len(stream._accum) == 0

    # 2. Loud tone starts recording (includes small pre-roll pad)
    tone = _make_sine(440.0, fs=float(fs), duration_s=0.3)
    stream._ingest_chunk(tone)
    assert not stream.finished
    assert len(stream._accum) >= len(tone)

    # 3. Trailing silence >= auto_stop_silence auto-stops, trims end, and writes WAV
    stream._ingest_chunk([0.0] * 1200)
    assert stream.finished is True
    assert sp.recording_finished is True
    assert out_wav.exists() and out_wav.stat().st_size > 44
    # Trimmed length should be much closer to tone+pad than tone+1200 silence samples
    assert len(stream._accum) < len(tone) + 400

    # 4. Resetting cursor restarts cleanly
    sp.reset_cursor()
    assert sp.recording_finished is False
    assert len(stream._accum) == 0
