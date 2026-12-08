"""Reusable real-time audio capture & WAV reader (`fx.AudioStream`) for signal charts (`Specgram`, `Plot`, `PSD`...)."""

from __future__ import annotations

import atexit
from collections import deque
from pathlib import Path
import shutil
import struct
import subprocess
import threading
import time
from typing import Any
import wave


def trim_audio_silence(
    samples: list[float],
    *,
    threshold: float = 0.004,
    trim_start: bool = True,
    trim_end: bool = True,
    pad_samples: int = 0,
) -> list[float]:
    """Strip leading and/or trailing silence below `threshold` while keeping `pad_samples` margin."""
    if not samples:
        return []
    n = len(samples)
    thr = max(0.0, float(threshold))
    start = 0
    end = n
    if trim_start:
        found = -1
        for i, v in enumerate(samples):
            if abs(v) >= thr:
                found = i
                break
        if found < 0:
            return []
        start = max(0, found - pad_samples)
    if trim_end:
        found_end = -1
        for i in range(n - 1, start - 1, -1):
            if abs(samples[i]) >= thr:
                found_end = i + 1
                break
        if found_end < 0:
            return []
        end = min(n, found_end + pad_samples)
    return samples[start:end]


def write_wav_mono(path: str | Path, samples: list[float], fs: int = 16000) -> Path:
    """Save a normalized mono `[-1.0, 1.0]` float list as a 16-bit PCM `.wav` file."""
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(p), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(int(fs))
        raw = struct.pack(
            f"<{len(samples)}h",
            *(max(-32767, min(32767, int(round(v * 32767)))) for v in samples),
        )
        wf.writeframes(raw)
    return p


def read_wav_mono(path: str | Path) -> tuple[list[float], int]:
    """Read an uncompressed PCM `.wav` file into a normalized mono `[-1.0, 1.0]` list and sample rate `fs`."""
    p = Path(path)
    with wave.open(str(p), "rb") as wf:
        n_channels = wf.getnchannels()
        sampwidth = wf.getsampwidth()
        fs = wf.getframerate()
        n_frames = wf.getnframes()
        raw = wf.readframes(n_frames)

    if n_frames == 0:
        return [], int(fs)

    total_samples = n_frames * n_channels
    if sampwidth == 1:
        vals = [(b - 128) / 128.0 for b in raw]
    elif sampwidth == 2:
        ints = struct.unpack(f"<{total_samples}h", raw)
        vals = [v / 32768.0 for v in ints]
    elif sampwidth == 3:
        vals = []
        for idx in range(0, len(raw), 3):
            b0, b1, b2 = raw[idx], raw[idx + 1], raw[idx + 2]
            v = b0 | (b1 << 8) | (b2 << 16)
            if v & 0x800000:
                v -= 0x1000000
            vals.append(v / 8388608.0)
    elif sampwidth == 4:
        ints = struct.unpack(f"<{total_samples}i", raw)
        vals = [v / 2147483648.0 for v in ints]
    else:
        raise ValueError(f"Unsupported WAV sample width: {sampwidth} bytes.")

    if n_channels == 1:
        return vals, int(fs)

    mono: list[float] = []
    inv_ch = 1.0 / n_channels
    for i in range(0, len(vals), n_channels):
        mono.append(sum(vals[i : i + n_channels]) * inv_ch)
    return mono, int(fs)


def _resolve_pulse_system_monitor() -> str | None:
    """Resolve the default PipeWire/PulseAudio sink monitor name for PC system audio loopback."""
    pactl = shutil.which("pactl")
    if not pactl:
        return None
    try:
        res = subprocess.run(
            [pactl, "get-default-sink"],
            capture_output=True,
            text=True,
            timeout=2.0,
            check=False,
        )
        sink = res.stdout.strip()
        if sink:
            return f"{sink}.monitor"
    except Exception:
        return None
    return None


class AudioStream:
    """Reusable rolling audio source (`'mic'`, `'system'` PC loopback, or `.wav` file).

    Callable as `stream(t)` so it plugs directly into `fx.specgram(stream)`, `fx.plot(stream)`,
    or any dynamic Fluxio chart. Supports `with fx.AudioStream("mic") as audio:` cleanup.
    """

    def __init__(
        self,
        source: str | Path = "mic",
        *,
        fs: int = 16000,
        window_sec: float = 3.0,
        step_sec: float = 0.05,
        chunk_size: int = 1024,
        device: str | None = None,
        accumulate: bool = False,
        trim_silence: bool = True,
        silence_threshold: float = 0.004,
        pad_sec: float = 0.05,
        auto_stop_silence: float | None = None,
        save_wav: str | Path | None = None,
    ) -> None:
        self.source = source
        self.window_sec = max(0.05, float(window_sec))
        self.step_sec = max(0.005, float(step_sec))
        self.chunk_size = max(128, int(chunk_size))
        self.device = device
        self.accumulate = bool(accumulate)
        self.trim_silence = bool(trim_silence)
        self.silence_threshold = max(0.0, float(silence_threshold))
        self.pad_sec = max(0.0, float(pad_sec))
        self.auto_stop_silence = (
            max(0.2, float(auto_stop_silence)) if auto_stop_silence is not None else None
        )
        self.save_wav = Path(save_wav) if save_wav is not None else None

        self._lock = threading.Lock()
        self._stop_evt = threading.Event()
        self._thread: threading.Thread | None = None
        self._proc: subprocess.Popen[bytes] | None = None
        self._sd_stream: Any = None
        self._started = False
        self._closed = False
        self._finished = False
        self._saved = False
        self._sound_detected = False
        self._trailing_silent_samples = 0

        src_str = str(source).strip()
        src_low = src_str.lower()
        self._mode: str
        self._wav_samples: list[float] | None = None

        if src_low in ("mic", "microphone", "input"):
            self._mode = "mic"
            self.fs = int(fs)
        elif src_low in ("system", "loopback", "desktop", "pc", "speaker", "monitor"):
            self._mode = "system"
            self.fs = int(fs)
        else:
            p = Path(source)
            if not p.exists():
                raise FileNotFoundError(
                    f"AudioStream source {source!r} not found (expected 'mic', 'system', or an existing .wav path)."
                )
            self._mode = "wav"
            samples, wav_fs = read_wav_mono(p)
            self._wav_samples = samples
            self.fs = int(wav_fs)

        self._win_samples = max(64, int(round(self.fs * self.window_sec)))
        self._pad_samples = max(0, int(round(self.fs * self.pad_sec)))
        self._preroll: deque[float] = deque(maxlen=max(1, self._pad_samples))
        self._accum: list[float] = []
        self._ring: deque[float] = deque([0.0] * self._win_samples, maxlen=self._win_samples)
        atexit.register(self.close)

    @property
    def mode(self) -> str:
        return self._mode

    @property
    def finished(self) -> bool:
        return self._finished

    def _ingest_chunk(self, floats: list[float]) -> None:
        if not floats:
            return
        should_finalize = False
        with self._lock:
            if not self.accumulate:
                self._ring.extend(floats)
                return

            if self._finished:
                return

            peak = max(abs(v) for v in floats)
            is_loud = peak >= self.silence_threshold

            if self.trim_silence and not self._sound_detected:
                if is_loud:
                    self._sound_detected = True
                    # Include tiny pre-roll so the attack of the first note is preserved
                    if self._preroll:
                        self._accum.extend(self._preroll)
                        self._preroll.clear()
                    # Trim any leading zeros inside the triggering chunk itself
                    first_idx = next((i for i, v in enumerate(floats) if abs(v) >= self.silence_threshold), 0)
                    start_i = max(0, first_idx - self._pad_samples)
                    self._accum.extend(floats[start_i:])
                    self._trailing_silent_samples = 0
                else:
                    self._preroll.extend(floats)
                return

            self._accum.extend(floats)
            if is_loud:
                self._trailing_silent_samples = 0
            else:
                self._trailing_silent_samples += len(floats)
                if (
                    self.auto_stop_silence is not None
                    and self._sound_detected
                    and self._trailing_silent_samples >= int(round(self.auto_stop_silence * self.fs))
                ):
                    should_finalize = True

        if should_finalize:
            self.stop_recording()

    def stop_recording(self) -> list[float]:
        """Finalize live cumulative recording: trim trailing silence, save WAV if configured, and stop OS capture."""
        with self._lock:
            self._finished = True
            if self.accumulate and self.trim_silence and self._accum:
                trimmed = trim_audio_silence(
                    self._accum,
                    threshold=self.silence_threshold,
                    trim_start=True,
                    trim_end=True,
                    pad_samples=self._pad_samples,
                )
                if trimmed:
                    self._accum = trimmed
            snapshot = list(self._accum) if self.accumulate else list(self._ring)
            do_save = self.save_wav is not None and not self._saved and len(snapshot) > 0
            if do_save:
                self._saved = True

        if do_save and self.save_wav is not None:
            write_wav_mono(self.save_wav, snapshot, fs=self.fs)
        self.close()
        return snapshot

    def reset_recording(self) -> None:
        """Clear accumulated samples and resume listening (used when clicking Reset in the viewer)."""
        self.close()
        with self._lock:
            self._closed = False
            self._started = False
            self._finished = False
            self._saved = False
            self._sound_detected = False
            self._trailing_silent_samples = 0
            self._accum.clear()
            self._preroll.clear()
            self._ring = deque([0.0] * self._win_samples, maxlen=self._win_samples)

    def read_all(self) -> tuple[list[float], int]:
        """Return the full mono buffer and sample rate (for `.wav` files) or the current rolling window."""
        if self._mode == "wav" and self._wav_samples is not None:
            return list(self._wav_samples), self.fs
        if not self._finished:
            self.start()
        with self._lock:
            if self.accumulate:
                if len(self._accum) >= 64:
                    return list(self._accum)
                return [0.0] * max(256, self.chunk_size)
            return list(self._ring), self.fs

    def start(self) -> None:
        """Start background live audio capture (no-op for `.wav` sources or if already started)."""
        if self._started or self._closed or self._mode == "wav":
            return
        self._started = True
        self._stop_evt.clear()

        # 1. Prefer native PipeWire/PulseAudio `parec` on Linux (zero Python deps, supports mic & system monitor!)
        parec = shutil.which("parec")
        if parec is not None:
            cmd = [
                parec,
                "--format=s16le",
                "--channels=1",
                f"--rate={self.fs}",
                "--latency-msec=40",
            ]
            target_dev = self.device
            if target_dev is None and self._mode == "system":
                target_dev = _resolve_pulse_system_monitor()
                if target_dev is None:
                    self._started = False
                    raise RuntimeError(
                        "Could not resolve default PulseAudio/PipeWire monitor sink for `source='system'`. "
                        "Pass `device='<sink>.monitor'` explicitly (see `fx.AudioStream.list_devices()`)."
                    )
            if target_dev:
                cmd.extend(["-d", target_dev])
            self._start_pcm_subprocess(cmd)
            return

        # 2. Try optional `sounddevice` (cross-platform Windows / macOS / Linux)
        try:
            import sounddevice as sd  # type: ignore[import-not-found]

            def _sd_cb(indata: Any, _frames: int, _time_info: Any, _status: Any) -> None:
                if self._stop_evt.is_set():
                    return
                col = indata[:, 0] if getattr(indata, "ndim", 1) > 1 else indata
                vals = col.tolist() if hasattr(col, "tolist") else [float(v) for v in col]
                self._ingest_chunk(vals)

            self._sd_stream = sd.InputStream(
                samplerate=self.fs,
                channels=1,
                blocksize=self.chunk_size,
                device=self.device,
                callback=_sd_cb,
            )
            self._sd_stream.start()
            return
        except ImportError:
            pass

        # 3. ALSA `arecord` fallback on Linux for microphone
        arecord = shutil.which("arecord")
        if arecord is not None and self._mode == "mic":
            cmd = [arecord, "-q", "-t", "raw", "-f", "S16_LE", "-c", "1", "-r", str(self.fs)]
            if self.device:
                cmd.extend(["-D", self.device])
            self._start_pcm_subprocess(cmd)
            return

        self._started = False
        raise RuntimeError(
            f"No live audio capture backend available for `AudioStream({self._mode!r})`. "
            "Install `sounddevice` (`pip install sounddevice`) or ensure `parec` / `arecord` is on PATH."
        )

    def _start_pcm_subprocess(self, cmd: list[str]) -> None:
        self._proc = subprocess.Popen(
            cmd,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=self.chunk_size * 2,
        )
        n_bytes = self.chunk_size * 2

        def _reader() -> None:
            proc = self._proc
            if proc is None or proc.stdout is None:
                return
            while not self._stop_evt.is_set():
                chunk = proc.stdout.read(n_bytes)
                if not chunk:
                    break
                n_s = len(chunk) // 2
                if n_s <= 0:
                    continue
                ints = struct.unpack(f"<{n_s}h", chunk[: n_s * 2])
                floats = [v / 32768.0 for v in ints]
                self._ingest_chunk(floats)

        self._thread = threading.Thread(target=_reader, daemon=True, name="fluxio-audio-stream")
        self._thread.start()

    def __call__(self, t: float = 0.0) -> list[float]:
        """Return the current rolling `window_sec` audio buffer at time `t`."""
        if self._mode == "wav" and self._wav_samples is not None:
            n_tot = len(self._wav_samples)
            if n_tot == 0:
                return [0.0] * self._win_samples
            start_i = int(round(max(0.0, float(t)) * self.fs)) % n_tot
            out: list[float] = []
            rem = self._win_samples
            pos = start_i
            while rem > 0:
                take = min(rem, n_tot - pos)
                out.extend(self._wav_samples[pos : pos + take])
                rem -= take
                pos = 0
            return out

        if not self._finished:
            self.start()
        with self._lock:
            if self.accumulate:
                if len(self._accum) >= 64:
                    return list(self._accum)
                return [0.0] * max(256, self.chunk_size)
            return list(self._ring)

    def close(self) -> None:
        """Stop background capture and release OS audio resources."""
        if getattr(self, "_closed", True):
            return
        self._closed = True
        self._stop_evt.set()
        if self._sd_stream is not None:
            try:
                self._sd_stream.stop()
                self._sd_stream.close()
            except Exception:
                pass
            self._sd_stream = None
        if self._proc is not None:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=1.0)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
            self._proc = None

    def __enter__(self) -> AudioStream:
        self.start()
        return self

    def __exit__(self, *_exc: Any) -> None:
        self.close()

    def __del__(self) -> None:
        self.close()

    @staticmethod
    def record(
        source: str | Path = "system",
        duration: float | None = None,
        *,
        fs: int = 22050,
        chunk_size: int = 1024,
        device: str | None = None,
        save_wav: str | Path | None = None,
        trim_silence: bool = True,
        silence_threshold: float = 0.004,
        pad_sec: float = 0.05,
    ) -> tuple[list[float], int]:
        """Record audio from `'system'` (PC output) or `'mic'` for `duration` seconds (or until Ctrl+C).

        Automatically trims leading and trailing silence when `trim_silence=True` (default),
        preserving `pad_sec` margin around the audio. Returns `(samples, fs)` normalized to
        `[-1.0, 1.0]`, and optionally writes a 16-bit `.wav` file when `save_wav` is set.
        """
        src_low = str(source).strip().lower()
        if src_low not in ("mic", "microphone", "input", "system", "loopback", "desktop", "pc", "speaker", "monitor"):
            out, wav_fs = read_wav_mono(source)
            if trim_silence:
                out = trim_audio_silence(
                    out,
                    threshold=silence_threshold,
                    pad_samples=int(round(max(0.0, pad_sec) * wav_fs)),
                )
            return out, wav_fs

        collected: list[float] = []
        stream = AudioStream(
            source,
            fs=fs,
            window_sec=max(1.0, float(duration) + 1.0) if duration is not None else 600.0,
            chunk_size=chunk_size,
            device=device,
        )
        # Replace bounded ring with an unbounded list for lossless full-song capture
        stream._ring = collected  # type: ignore[assignment]
        target_samples = int(round(float(duration) * stream.fs)) if duration is not None else None
        try:
            stream.start()
            while True:
                if target_samples is not None:
                    with stream._lock:
                        if len(collected) >= target_samples:
                            break
                time.sleep(0.03)
        except KeyboardInterrupt:
            pass
        finally:
            stream.close()

        with stream._lock:
            out = collected[:target_samples] if target_samples is not None else list(collected)
        if trim_silence and out:
            trimmed = trim_audio_silence(
                out,
                threshold=silence_threshold,
                pad_samples=int(round(max(0.0, pad_sec) * stream.fs)),
            )
            if trimmed:
                out = trimmed
        if save_wav is not None and out:
            write_wav_mono(save_wav, out, fs=stream.fs)
        return out, stream.fs

    @staticmethod
    def list_devices() -> list[dict[str, Any]]:
        """Discover available microphone (`'mic'`) and PC loopback (`'system'`) capture devices."""
        devices: list[dict[str, Any]] = []
        pactl = shutil.which("pactl")
        if pactl:
            try:
                res = subprocess.run(
                    [pactl, "list", "short", "sources"],
                    capture_output=True,
                    text=True,
                    timeout=2.0,
                    check=False,
                )
                for line in res.stdout.splitlines():
                    parts = line.split("\t")
                    if len(parts) >= 2:
                        name = parts[1].strip()
                        devices.append(
                            {
                                "name": name,
                                "kind": "system" if ".monitor" in name else "mic",
                                "backend": "pulseaudio",
                            }
                        )
                if devices:
                    return devices
            except Exception:
                pass

        try:
            import sounddevice as sd  # type: ignore[import-not-found]

            for idx, info in enumerate(sd.query_devices()):
                if int(info.get("max_input_channels", 0)) > 0:
                    name = str(info.get("name", f"device_{idx}"))
                    low = name.lower()
                    devices.append(
                        {
                            "name": name,
                            "index": idx,
                            "kind": "system" if ("monitor" in low or "loopback" in low or "stereo mix" in low) else "mic",
                            "backend": "sounddevice",
                        }
                    )
        except Exception:
            pass
        return devices
