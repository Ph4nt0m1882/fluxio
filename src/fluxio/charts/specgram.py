"""Level-3 `Specgram(Field2D)` — Time-frequency STFT & Mel spectrogram with 2D heatmap & 3D waterfall."""

from __future__ import annotations

import cmath
import math
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from PIL import ImageDraw

from ..audio import AudioStream, read_wav_mono
from ..theme import resolve_cell_style, resolve_theme
from ._common import DynamicSourceBuffer
from ._field2d_render import (
    Field2DPillowFrame,
    Field2DSvgFrame,
    render_field2d_halfblock_tui,
    render_field2d_pillow_scaffold,
    render_field2d_svg_scaffold,
)
from .base import register_chart_renderers
from .families import Field2D, sample_field_colormap_hex, shade_hex_color
from .triplot import _to_float_list

_VALID_WINDOWS = frozenset({"hann", "hamming", "blackman", "rect"})
_VALID_MODES = frozenset({"psd", "magnitude", "mel"})
_VALID_SCALES = frozenset({"db", "linear"})


def _window_coeffs(n: int, name: str) -> list[float]:
    if n <= 1:
        return [1.0] * max(1, n)
    if name == "rect":
        return [1.0] * n
    denom = float(n - 1)
    if name == "hann":
        return [0.5 * (1.0 - math.cos(2.0 * math.pi * k / denom)) for k in range(n)]
    if name == "hamming":
        return [0.54 - 0.46 * math.cos(2.0 * math.pi * k / denom) for k in range(n)]
    if name == "blackman":
        return [
            0.42 - 0.5 * math.cos(2.0 * math.pi * k / denom) + 0.08 * math.cos(4.0 * math.pi * k / denom)
            for k in range(n)
        ]
    raise ValueError(f"Unsupported window {name!r}; expected one of {sorted(_VALID_WINDOWS)}.")


def _fft_radix2(buf: list[complex]) -> list[complex]:
    """Iterative pure-Python Cooley-Tukey radix-2 FFT (zero external dependencies)."""
    n = len(buf)
    if n <= 1:
        return buf
    # Bit-reversal permutation
    out = list(buf)
    j = 0
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            out[i], out[j] = out[j], out[i]

    length = 2
    while length <= n:
        half = length >> 1
        ang = -2.0 * math.pi / length
        w_step = cmath.rect(1.0, ang)
        for start in range(0, n, length):
            w = 1.0 + 0.0j
            for k in range(half):
                u = out[start + k]
                v = out[start + k + half] * w
                out[start + k] = u + v
                out[start + k + half] = u - v
                w *= w_step
        length <<= 1
    return out


def _hz_to_mel(hz: float) -> float:
    return 2595.0 * math.log10(1.0 + max(0.0, hz) / 700.0)


def _mel_to_hz(mel: float) -> float:
    return 700.0 * (10.0 ** (mel / 2595.0) - 1.0)


def _build_mel_filterbank(
    nfft: int,
    fs: float,
    n_mels: int,
    fmin: float,
    fmax: float,
) -> tuple[list[float], list[list[tuple[int, float]]]]:
    """Build sparse triangular Mel filterbank weights and center frequencies in Hz."""
    n_bins = nfft // 2 + 1
    mel_lo = _hz_to_mel(fmin)
    mel_hi = _hz_to_mel(max(fmin + 1e-3, fmax))
    mel_pts = [mel_lo + (mel_hi - mel_lo) * i / (n_mels + 1) for i in range(n_mels + 2)]
    hz_pts = [_mel_to_hz(m) for m in mel_pts]
    bin_freqs = [k * fs / nfft for k in range(n_bins)]

    filters: list[list[tuple[int, float]]] = []
    centers: list[float] = []
    for m in range(1, n_mels + 1):
        f_left, f_center, f_right = hz_pts[m - 1], hz_pts[m], hz_pts[m + 1]
        centers.append(f_center)
        weights: list[tuple[int, float]] = []
        for k, bf in enumerate(bin_freqs):
            if f_left < bf < f_center and f_center > f_left:
                weights.append((k, (bf - f_left) / (f_center - f_left)))
            elif f_center <= bf < f_right and f_right > f_center:
                weights.append((k, (f_right - bf) / (f_right - f_center)))
        if not weights:
            nearest = min(range(n_bins), key=lambda k: abs(bin_freqs[k] - f_center))
            weights.append((nearest, 1.0))
        w_sum = sum(w for _, w in weights) or 1.0
        filters.append([(k, w / w_sum) for k, w in weights])
    return centers, filters


def compute_stft_grid(
    signal: Sequence[float],
    *,
    fs: float = 1.0,
    nfft: int = 256,
    noverlap: int | None = None,
    window: str = "hann",
    mode: str = "psd",
    scale: str = "db",
    n_mels: int = 64,
    fmin: float | None = None,
    fmax: float | None = None,
) -> tuple[list[float], list[float], list[list[float]], float, float]:
    """Compute STFT / Mel spectrogram returning `(times, freqs, values[nrows][ncols], vmin, vmax)`."""
    samples = _to_float_list(signal, "signal")
    if len(samples) < 4:
        raise ValueError("Specgram requires a 1D signal with at least 4 finite samples.")

    # Round nfft to power of 2 >= 8
    p2 = 8
    while p2 < nfft:
        p2 <<= 1
    eff_nfft = p2
    if noverlap is None:
        eff_ov = eff_nfft // 2
        hop = max(1, eff_nfft - eff_ov)
        # Keep long multi-minute recordings crisp & fast (~<= 2000 time columns) when noverlap is automatic
        max_auto_cols = 2000
        if len(samples) > eff_nfft and (len(samples) - eff_nfft) // hop > max_auto_cols:
            hop = max(hop, (len(samples) - eff_nfft) // max_auto_cols)
    else:
        eff_ov = max(0, min(eff_nfft - 1, int(noverlap)))
        hop = max(1, eff_nfft - eff_ov)

    if len(samples) < eff_nfft:
        samples = samples + [0.0] * (eff_nfft - len(samples))

    win = _window_coeffs(eff_nfft, window)
    win_norm = sum(w * w for w in win) or 1.0
    n_bins = eff_nfft // 2 + 1
    starts = list(range(0, len(samples) - eff_nfft + 1, hop))
    if not starts:
        starts = [0]

    times = [(st + 0.5 * eff_nfft) / fs for st in starts]
    bin_freqs = [k * fs / eff_nfft for k in range(n_bins)]

    # Fast-path with NumPy if installed, pure-Python radix-2 FFT otherwise
    mag_sq_cols: list[list[float]] = []
    try:
        import numpy as np  # type: ignore[import-not-found]

        sig_np = np.asarray(samples, dtype=np.float64)
        win_np = np.asarray(win, dtype=np.float64)
        frames_np = np.stack([sig_np[st : st + eff_nfft] * win_np for st in starts], axis=0)
        spec_np = np.fft.rfft(frames_np, n=eff_nfft, axis=1)
        pow_np = (spec_np.real ** 2 + spec_np.imag ** 2) / (win_norm * fs)
        mag_sq_cols = pow_np.tolist()
    except ImportError:
        inv_norm = 1.0 / (win_norm * fs)
        for st in starts:
            frame_c = [complex(samples[st + k] * win[k], 0.0) for k in range(eff_nfft)]
            fft_c = _fft_radix2(frame_c)
            mag_sq_cols.append(
                [(fft_c[k].real ** 2 + fft_c[k].imag ** 2) * inv_norm for k in range(n_bins)]
            )

    nyq = 0.5 * fs
    eff_fmin = max(0.0, float(fmin)) if fmin is not None else 0.0
    eff_fmax = min(nyq, float(fmax)) if fmax is not None else nyq
    if eff_fmax <= eff_fmin:
        eff_fmax = nyq

    if mode == "mel":
        freqs, mel_fb = _build_mel_filterbank(eff_nfft, fs, max(4, int(n_mels)), eff_fmin, eff_fmax)
        raw_rows: list[list[float]] = []
        for fb in mel_fb:
            row_vals = [sum(col[k] * w for k, w in fb) for col in mag_sq_cols]
            raw_rows.append(row_vals)
    else:
        keep_idx = [k for k, bf in enumerate(bin_freqs) if eff_fmin - 1e-9 <= bf <= eff_fmax + 1e-9]
        if len(keep_idx) < 2:
            keep_idx = list(range(n_bins))
        freqs = [bin_freqs[k] for k in keep_idx]
        raw_rows = []
        for k in keep_idx:
            if mode == "magnitude":
                raw_rows.append([math.sqrt(max(0.0, col[k] * fs)) for col in mag_sq_cols])
            else:
                raw_rows.append([col[k] for col in mag_sq_cols])

    values: list[list[float]] = []
    v_min = math.inf
    v_max = -math.inf
    eps = 1e-12
    for row in raw_rows:
        if scale == "db":
            mult = 20.0 if mode == "magnitude" else 10.0
            out_r = [round(mult * math.log10(max(eps, v)), 4) for v in row]
        else:
            out_r = [round(v, 6) for v in row]
        for v in out_r:
            if v < v_min:
                v_min = v
            if v > v_max:
                v_max = v
        values.append(out_r)

    if scale == "db" and math.isfinite(v_max):
        # Clamp floor to 80 dB dynamic range below peak so silence doesn't wash out the colormap
        v_min = max(v_min, v_max - 80.0)
    if not (math.isfinite(v_min) and math.isfinite(v_max)) or v_max <= v_min:
        v_min, v_max = 0.0, 1.0

    return (
        [round(t, 5) for t in times],
        [round(f, 3) for f in freqs],
        values,
        round(v_min, 4),
        round(v_max, 4),
    )


class Specgram(Field2D):
    """Time-frequency STFT / Mel spectrogram (`Visual -> Field2D -> Specgram`)."""

    kind = "specgram"

    def __init__(
        self,
        signal: Any,
        *,
        fs: float | None = None,
        nfft: int = 256,
        noverlap: int | None = None,
        window: str = "hann",
        mode: str = "psd",
        scale: str = "dB",
        n_mels: int = 64,
        fmin: float | None = None,
        fmax: float | None = None,
        window_sec: float | None = None,
        cmap: str = "magma",
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool = True,
        colorbar_label: str = "",
        xlabel: str = "Time (s)",
        ylabel: str = "",
        zlabel: str = "",
        view: str = "2d",
        elev: float = 34.0,
        azim: float = -52.0,
        zscale: float = 1.0,
        show_grid: bool = False,
        card_title: str = "",
        description: str = "",
        title: str = "",
        subtitle: str = "",
        size: tuple[int, int] = (760, 440),
        theme: str = "dark",
        fps: int = 20,
        no_bg: bool = False,
        frameless: bool = False,
        row_span: int = 1,
        col_span: int = 1,
    ) -> None:
        win_norm = str(window).strip().lower()
        if win_norm not in _VALID_WINDOWS:
            raise ValueError(f"Unsupported window {window!r}; expected one of {sorted(_VALID_WINDOWS)}.")
        mode_norm = str(mode).strip().lower()
        if mode_norm not in _VALID_MODES:
            raise ValueError(f"Unsupported mode {mode!r}; expected one of {sorted(_VALID_MODES)}.")
        scale_norm = str(scale).strip().lower()
        if scale_norm not in _VALID_SCALES:
            raise ValueError(f"Unsupported scale {scale!r}; expected 'dB' or 'linear'.")

        eff_ylabel = ylabel or ("Mel (Hz)" if mode_norm == "mel" else "Frequency (Hz)")
        eff_cbar_lbl = colorbar_label or ("dB" if scale_norm == "db" else ("|X|" if mode_norm == "magnitude" else "PSD"))

        super().__init__(
            title=title or card_title,
            subtitle=subtitle,
            theme=theme,
            size=size,
            fps=fps,
            allow_3d=True,
            view=view,
            elev=elev,
            azim=azim,
            zscale=zscale,
            cmap=cmap,
            colorbar=colorbar,
            colorbar_label=eff_cbar_lbl,
            xlabel=xlabel,
            ylabel=eff_ylabel,
            zlabel=zlabel or eff_cbar_lbl,
            grid=show_grid,
            label=card_title,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        if no_bg or frameless:
            self.style(no_bg=no_bg or None, frameless=frameless or None)

        self.nfft = max(8, int(nfft))
        self.noverlap = noverlap
        self.window = win_norm
        self.mode = mode_norm
        self.scale = scale_norm
        self.n_mels = max(4, int(n_mels))
        self.fmin = float(fmin) if fmin is not None else None
        self.fmax = float(fmax) if fmax is not None else None
        self.window_sec = max(0.05, float(window_sec)) if window_sec is not None else None
        self.vmin = float(vmin) if vmin is not None else None
        self.vmax = float(vmax) if vmax is not None else None

        self._source = DynamicSourceBuffer()
        self._static_signal: list[float] | None = None
        self._owned_stream: AudioStream | None = None
        self._audio_stream: AudioStream | None = None

        # Handle AudioStream, live shortcuts ("mic"/"system"), WAV paths, callables, generators, or 1D sequences
        if isinstance(signal, AudioStream):
            self._audio_stream = signal
            self.fs = float(fs if fs is not None else signal.fs)
            self._source.bind_callable(signal)
        elif isinstance(signal, (str, Path)):
            s_low = str(signal).strip().lower()
            if s_low in ("mic", "microphone", "input", "system", "loopback", "desktop", "pc", "speaker", "monitor"):
                stream = AudioStream(s_low, fs=int(fs) if fs is not None else 16000)
                self._owned_stream = stream
                self._audio_stream = stream
                self.fs = float(stream.fs)
                self._source.bind_callable(stream)
            else:
                wav_samples, wav_fs = read_wav_mono(signal)
                self.fs = float(fs if fs is not None else wav_fs)
                self._static_signal = wav_samples
                self._compile_frame(0.0, 0)
        elif callable(signal):
            self.fs = float(fs if fs is not None else 1.0)
            self._source.bind_callable(signal)
        elif isinstance(signal, Iterator):
            self.fs = float(fs if fs is not None else 1.0)
            self._source.bind_iterator(signal)
        else:
            self.fs = float(fs if fs is not None else 1.0)
            self._static_signal = _to_float_list(signal, "signal")
            self._compile_frame(0.0, 0)

    @property
    def is_dynamic(self) -> bool:
        return self._source.is_active

    def reset_cursor(self) -> None:
        self._source.reset()
        if self._audio_stream is not None and self._audio_stream.accumulate:
            self._audio_stream.reset_recording()

    def stop_recording(self) -> bool:
        """Finalize an attached cumulative `AudioStream` (trims silence, saves WAV, stops OS capture)."""
        if self._audio_stream is not None and self._audio_stream.accumulate:
            self._audio_stream.stop_recording()
            return True
        return False

    @property
    def recording_finished(self) -> bool:
        return bool(self._audio_stream is not None and self._audio_stream.accumulate and self._audio_stream.finished)

    def _compile_frame(self, t: float = 0.0, step_index: int | None = 0) -> dict[str, Any]:
        raw = self._source.evaluate(t, step_index) if self._source.is_active else self._static_signal
        assert raw is not None
        times, freqs, values, auto_min, auto_max = compute_stft_grid(
            raw,
            fs=self.fs,
            nfft=self.nfft,
            noverlap=self.noverlap,
            window=self.window,
            mode=self.mode,
            scale=self.scale,
            n_mels=self.n_mels,
            fmin=self.fmin,
            fmax=self.fmax,
        )
        z_min = self.vmin if self.vmin is not None else auto_min
        z_max = self.vmax if self.vmax is not None else auto_max
        if z_max <= z_min:
            z_max = z_min + 1.0

        dt = (times[1] - times[0]) if len(times) > 1 else (self.nfft / self.fs)
        x_lo = max(0.0, times[0] - 0.5 * dt) if times else 0.0
        x_hi = (times[-1] + 0.5 * dt) if times else 1.0
        y_lo = freqs[0] if freqs else 0.0
        y_hi = freqs[-1] if freqs else (0.5 * self.fs)
        if y_hi <= y_lo:
            y_hi = y_lo + 1.0

        return {
            "nrows": len(freqs),
            "ncols": len(times),
            "x": times,
            "y": freqs,
            "values": values,
            "x_domain": [round(x_lo, 5), round(x_hi, 5)],
            "y_domain": [round(y_lo, 3), round(y_hi, 3)],
            "vmin": round(z_min, 4),
            "vmax": round(z_max, 4),
        }

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any] | None = None,
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        fr = self._compile_frame(t=t, step_index=step_index)
        frames: list[dict[str, Any]] | None = None
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, int(round(bake_duration * fps)))
            frames = [self._compile_frame(t=i / fps, step_index=i) for i in range(n_frames)]

        eff_theme = (
            dict(theme_dict)
            if theme_dict is not None
            else resolve_theme(str(getattr(self, "theme", "dark")))
        )
        resolved = resolve_cell_style(eff_theme, self._style_overrides, self.color)
        base = self.to_field2d_base_dict(theme_dict=eff_theme, resolved_style=resolved)
        base.update(
            {
                "kind": "specgram",
                "fs": self.fs,
                "nfft": self.nfft,
                "window": self.window,
                "mode": self.mode,
                "scale": self.scale,
                "window_sec": self.window_sec,
                **fr,
            }
        )
        if frames is not None:
            base["frames"] = frames
        return base

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        fr = self._compile_frame(t=t, step_index=step_index)
        return {"id": self.id, "kind": "specgram", **fr}


def specgram(
    signal: Any,
    *,
    fs: float | None = None,
    nfft: int = 256,
    noverlap: int | None = None,
    window: str = "hann",
    mode: str = "psd",
    scale: str = "dB",
    n_mels: int = 64,
    fmin: float | None = None,
    fmax: float | None = None,
    window_sec: float | None = None,
    cmap: str = "magma",
    vmin: float | None = None,
    vmax: float | None = None,
    colorbar: bool = True,
    colorbar_label: str = "",
    xlabel: str = "Time (s)",
    ylabel: str = "",
    zlabel: str = "",
    view: str = "2d",
    elev: float = 34.0,
    azim: float = -52.0,
    zscale: float = 1.0,
    show_grid: bool = False,
    card_title: str = "",
    description: str = "",
    title: str = "",
    subtitle: str = "",
    size: tuple[int, int] = (760, 440),
    theme: str = "dark",
    fps: int = 20,
    no_bg: bool = False,
    frameless: bool = False,
) -> Specgram:
    """Create a standalone time-frequency `Specgram` (STFT or Mel, static or live `AudioStream`)."""
    return Specgram(
        signal,
        fs=fs,
        nfft=nfft,
        noverlap=noverlap,
        window=window,
        mode=mode,
        scale=scale,
        n_mels=n_mels,
        fmin=fmin,
        fmax=fmax,
        window_sec=window_sec,
        cmap=cmap,
        vmin=vmin,
        vmax=vmax,
        colorbar=colorbar,
        colorbar_label=colorbar_label,
        xlabel=xlabel,
        ylabel=ylabel,
        zlabel=zlabel,
        view=view,
        elev=elev,
        azim=azim,
        zscale=zscale,
        show_grid=show_grid,
        card_title=card_title,
        description=description,
        title=title,
        subtitle=subtitle,
        size=size,
        theme=theme,
        fps=fps,
        no_bg=no_bg,
        frameless=frameless,
    )


def _render_specgram_pillow(
    tdraw: ImageDraw.ImageDraw,
    cell: dict[str, Any],
    cs: dict[str, Any],
    cw_i: int,
    ch_i: int,
    rw: float,
    rh: float,
    fscale: float,
    s: float,
    helpers: dict[str, Any],
) -> None:
    vals = cell.get("values") or []
    nrows = len(vals)
    ncols = len(vals[0]) if nrows else 0
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))

    def _draw_2d(fr: Field2DPillowFrame) -> None:
        if fr.pdraw is None or nrows == 0 or ncols == 0:
            return
        pw = fr.ax_w
        ph = fr.ax_h
        for r in range(nrows):
            y1 = ph - (r / nrows) * ph
            y0 = ph - ((r + 1) / nrows) * ph
            row = vals[r]
            for c in range(ncols):
                x0 = (c / ncols) * pw
                x1 = ((c + 1) / ncols) * pw
                norm = max(0.0, min(1.0, (float(row[c]) - vmin) / v_span))
                col = fr.rgba(sample_field_colormap_hex(norm, fr.cmap_name), 1.0)
                fr.pdraw.rectangle([x0, y0, x1 + 0.5, y1 + 0.5], fill=col)

    def _draw_3d(fr: Field2DPillowFrame) -> None:
        if nrows < 2 or ncols < 2:
            return
        r_step = max(1, nrows // 26)
        c_step = max(1, ncols // 32)
        rs = list(range(0, nrows, r_step))
        if rs[-1] != nrows - 1:
            rs.append(nrows - 1)
        cs_i = list(range(0, ncols, c_step))
        if cs_i[-1] != ncols - 1:
            cs_i.append(ncols - 1)

        phi_r = math.radians(fr.azim + 90.0)
        cos_p, sin_p = math.cos(phi_r), math.sin(phi_r)
        quads: list[tuple[float, list[tuple[float, float]], str]] = []
        for ii in range(len(rs) - 1):
            r0, r1 = rs[ii], rs[ii + 1]
            v0 = r0 / (nrows - 1) - 0.5
            v1 = r1 / (nrows - 1) - 0.5
            for jj in range(len(cs_i) - 1):
                c0, c1 = cs_i[jj], cs_i[jj + 1]
                u0 = c0 / (ncols - 1) - 0.5
                u1 = c1 / (ncols - 1) - 0.5
                h00 = max(0.0, min(1.0, (float(vals[r0][c0]) - vmin) / v_span))
                h10 = max(0.0, min(1.0, (float(vals[r0][c1]) - vmin) / v_span))
                h11 = max(0.0, min(1.0, (float(vals[r1][c1]) - vmin) / v_span))
                h01 = max(0.0, min(1.0, (float(vals[r1][c0]) - vmin) / v_span))
                pts = [
                    fr.proj(u0, v0, h00),
                    fr.proj(u1, v0, h10),
                    fr.proj(u1, v1, h11),
                    fr.proj(u0, v1, h01),
                ]
                hm = 0.25 * (h00 + h10 + h11 + h01)
                um, vm = 0.5 * (u0 + u1), 0.5 * (v0 + v1)
                depth = -(um * sin_p + vm * cos_p)
                quads.append((depth, pts, sample_field_colormap_hex(hm, fr.cmap_name)))
        quads.sort(key=lambda it: it[0])
        for _d, pts, hex_c in quads:
            fr.tdraw.polygon(pts, fill=fr.rgba(hex_c, 0.94), outline=fr.rgba(shade_hex_color(hex_c, 0.72), 0.65))

    render_field2d_pillow_scaffold(
        tdraw,
        cell,
        cs,
        cw_i,
        ch_i,
        rw,
        rh,
        fscale,
        s,
        helpers,
        vmin=vmin,
        vmax=vmax,
        x_domain=x_dom,
        y_domain=y_dom,
        draw_2d=_draw_2d,
        draw_3d=_draw_3d,
    )


def _render_specgram_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    vals = cell.get("values") or []
    nrows = len(vals)
    ncols = len(vals[0]) if nrows else 0
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))

    def _draw_2d(fr: Field2DSvgFrame) -> list[str]:
        parts: list[str] = []
        if nrows == 0 or ncols == 0:
            return parts
        r_step = max(1, nrows // 64)
        c_step = max(1, ncols // 80)
        for r in range(0, nrows, r_step):
            r_end = min(nrows, r + r_step)
            y1 = fr.ax_y + fr.ax_h - (r / nrows) * fr.ax_h
            y0 = fr.ax_y + fr.ax_h - (r_end / nrows) * fr.ax_h
            for c in range(0, ncols, c_step):
                c_end = min(ncols, c + c_step)
                x0 = fr.ax_x + (c / ncols) * fr.ax_w
                x1 = fr.ax_x + (c_end / ncols) * fr.ax_w
                norm = max(0.0, min(1.0, (float(vals[r][c]) - vmin) / v_span))
                col = sample_field_colormap_hex(norm, fr.cmap_name)
                parts.append(
                    f'<rect x="{x0:.2f}" y="{y0:.2f}" width="{max(0.5, x1 - x0 + 0.3):.2f}" '
                    f'height="{max(0.5, y1 - y0 + 0.3):.2f}" fill="{col}" />'
                )
        return parts

    def _draw_3d(fr: Field2DSvgFrame) -> list[str]:
        parts: list[str] = []
        if nrows < 2 or ncols < 2:
            return parts
        r_step = max(1, nrows // 22)
        c_step = max(1, ncols // 28)
        rs = list(range(0, nrows, r_step))
        if rs[-1] != nrows - 1:
            rs.append(nrows - 1)
        cs_i = list(range(0, ncols, c_step))
        if cs_i[-1] != ncols - 1:
            cs_i.append(ncols - 1)
        phi_r = math.radians(fr.azim + 90.0)
        cos_p, sin_p = math.cos(phi_r), math.sin(phi_r)
        quads: list[tuple[float, str, str]] = []
        for ii in range(len(rs) - 1):
            r0, r1 = rs[ii], rs[ii + 1]
            v0, v1 = r0 / (nrows - 1) - 0.5, r1 / (nrows - 1) - 0.5
            for jj in range(len(cs_i) - 1):
                c0, c1 = cs_i[jj], cs_i[jj + 1]
                u0, u1 = c0 / (ncols - 1) - 0.5, c1 / (ncols - 1) - 0.5
                h00 = max(0.0, min(1.0, (float(vals[r0][c0]) - vmin) / v_span))
                h10 = max(0.0, min(1.0, (float(vals[r0][c1]) - vmin) / v_span))
                h11 = max(0.0, min(1.0, (float(vals[r1][c1]) - vmin) / v_span))
                h01 = max(0.0, min(1.0, (float(vals[r1][c0]) - vmin) / v_span))
                pts = [fr.proj(u0, v0, h00), fr.proj(u1, v0, h10), fr.proj(u1, v1, h11), fr.proj(u0, v1, h01)]
                pstr = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in pts)
                hm = 0.25 * (h00 + h10 + h11 + h01)
                depth = -((0.5 * (u0 + u1)) * sin_p + (0.5 * (v0 + v1)) * cos_p)
                quads.append((depth, pstr, sample_field_colormap_hex(hm, fr.cmap_name)))
        quads.sort(key=lambda it: it[0])
        for _d, pstr, hex_c in quads:
            parts.append(f'<polygon points="{pstr}" fill="{hex_c}" fill-opacity="0.94" stroke="{shade_hex_color(hex_c, 0.72)}" stroke-width="0.5" />')
        return parts

    return render_field2d_svg_scaffold(
        cell,
        cs,
        rx,
        ry,
        rw,
        rh,
        vmin=vmin,
        vmax=vmax,
        x_domain=x_dom,
        y_domain=y_dom,
        cbar_prefix="specgram",
        draw_2d=_draw_2d,
        draw_3d=_draw_3d,
    )


def _render_specgram_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    vals = cell.get("values") or []
    nrows = len(vals)
    ncols = len(vals[0]) if nrows else 0
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_min, x_max = float(xd[0]), float(xd[1])
    y_min, y_max = float(yd[0]), float(yd[1])
    x_span = max(1e-12, x_max - x_min)
    y_span = max(1e-12, y_max - y_min)

    def sample_uv(xv: float, yv: float) -> float | None:
        if nrows == 0 or ncols == 0:
            return None
        u = max(0.0, min(1.0, (xv - x_min) / x_span))
        v = max(0.0, min(1.0, (yv - y_min) / y_span))
        ri = max(0, min(nrows - 1, int(round(v * (nrows - 1)))))
        ci = max(0, min(ncols - 1, int(round(u * (ncols - 1)))))
        return float(vals[ri][ci])

    return render_field2d_halfblock_tui(
        cell,
        inner_w,
        inner_h,
        helpers,
        x_min=x_min,
        x_max=x_max,
        y_min=y_min,
        y_max=y_max,
        vmin=vmin,
        vmax=vmax,
        sample_uv=sample_uv,
        footer_prefix=f"specgram({cell.get('mode', 'psd')}) ",
    )


register_chart_renderers(
    "specgram",
    pillow=_render_specgram_pillow,
    svg=_render_specgram_svg,
    tui=_render_specgram_tui,
)
