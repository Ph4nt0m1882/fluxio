"""Shared zero-dependency 1D signal processing helpers for Section 6 spectral charts.

Provides:
- Window generators (`hann`, `hamming`, `blackman`, `rect`)
- Detrending (`none`, `mean`, `linear`)
- Pure-Python radix-2 Cooley-Tukey FFT (with automatic NumPy `rfft` fast-path when available)
- Welch one-sided Power Spectral Density (`compute_welch_psd`)
- Prominent spectral peak detection (`detect_spectral_peaks`)
"""

from __future__ import annotations

import cmath
import math
from typing import Any

VALID_SIGNAL_WINDOWS = ("hann", "hamming", "blackman", "rect")
VALID_DETREND_MODES = ("none", "mean", "linear")
VALID_SPECTRAL_SCALES = ("db", "linear")


def to_float_signal(raw: Any, name: str = "signal") -> list[float]:
    if hasattr(raw, "tolist"):
        raw = raw.tolist()
    if isinstance(raw, (str, bytes)):
        raise ValueError(f"{name} must be a 1D numeric sequence, not {type(raw).__name__}.")
    try:
        seq = list(raw)
    except TypeError as exc:
        raise ValueError(f"{name} must be a 1D numeric sequence.") from exc
    out: list[float] = []
    for v in seq:
        fv = float(v)
        out.append(fv if math.isfinite(fv) else 0.0)
    return out


def window_weights(n: int, kind: str = "hann") -> list[float]:
    k = str(kind).strip().lower()
    if k not in VALID_SIGNAL_WINDOWS:
        raise ValueError(f"Unsupported window {kind!r}; expected one of {list(VALID_SIGNAL_WINDOWS)}.")
    if n <= 1 or k == "rect":
        return [1.0] * max(1, n)
    denom = float(n - 1)
    if k == "hann":
        return [0.5 * (1.0 - math.cos(2.0 * math.pi * i / denom)) for i in range(n)]
    if k == "hamming":
        return [0.54 - 0.46 * math.cos(2.0 * math.pi * i / denom) for i in range(n)]
    return [
        0.42 - 0.5 * math.cos(2.0 * math.pi * i / denom) + 0.08 * math.cos(4.0 * math.pi * i / denom)
        for i in range(n)
    ]


def detrend_segment(seg: list[float], mode: str = "mean") -> list[float]:
    m = str(mode).strip().lower()
    if m == "none" or not seg:
        return seg
    n = len(seg)
    mean_y = sum(seg) / n
    if m == "mean":
        return [v - mean_y for v in seg]
    if m == "linear":
        if n <= 1:
            return [0.0] * n
        mean_x = 0.5 * (n - 1)
        num = 0.0
        den = 0.0
        for i, y in enumerate(seg):
            dx = i - mean_x
            num += dx * (y - mean_y)
            den += dx * dx
        slope = (num / den) if den > 1e-18 else 0.0
        intercept = mean_y - slope * mean_x
        return [y - (intercept + slope * i) for i, y in enumerate(seg)]
    raise ValueError(f"Unsupported detrend {mode!r}; expected one of {list(VALID_DETREND_MODES)}.")


def next_pow2(n: int) -> int:
    p = 1
    while p < n:
        p <<= 1
    return p


def fft_rad2(buf: list[complex]) -> list[complex]:
    n = len(buf)
    if n <= 1:
        return buf
    j = 0
    a = list(buf)
    for i in range(1, n):
        bit = n >> 1
        while j & bit:
            j ^= bit
            bit >>= 1
        j ^= bit
        if i < j:
            a[i], a[j] = a[j], a[i]
    length = 2
    while length <= n:
        half = length >> 1
        ang = -2.0 * math.pi / length
        wlen = complex(math.cos(ang), math.sin(ang))
        for i in range(0, n, length):
            w = 1.0 + 0.0j
            for k in range(half):
                u = a[i + k]
                v = a[i + k + half] * w
                a[i + k] = u + v
                a[i + k + half] = u - v
                w *= wlen
        length <<= 1
    return a


def compute_welch_psd(
    samples: list[float],
    *,
    fs: float = 2.0,
    nfft: int = 256,
    noverlap: int | None = None,
    window: str = "hann",
    detrend: str = "mean",
    scale: str = "db",
    fmin: float | None = None,
    fmax: float | None = None,
) -> tuple[list[float], list[float]]:
    """Compute one-sided Welch Power Spectral Density `(freqs_hz, psd_values)`."""
    fs_v = max(1e-6, float(fs))
    nfft_v = max(16, int(nfft))
    fft_n = next_pow2(nfft_v)
    ov = (nfft_v // 2) if noverlap is None else max(0, min(nfft_v - 1, int(noverlap)))
    hop = max(1, nfft_v - ov)

    win = window_weights(nfft_v, window)
    win_pow = sum(w * w for w in win) or 1.0
    n_bins = fft_n // 2 + 1
    freqs_all = [k * fs_v / fft_n for k in range(n_bins)]

    if not samples:
        samples = [0.0] * nfft_v

    n_sig = len(samples)
    if n_sig < nfft_v:
        starts = [0]
    else:
        starts = list(range(0, n_sig - nfft_v + 1, hop))
        if not starts:
            starts = [0]

    # Cap segments for huge signals so live rendering stays snappy
    if len(starts) > 512:
        step = max(1, len(starts) // 512)
        starts = starts[::step]

    acc = [0.0] * n_bins
    try:
        import numpy as np  # type: ignore[import-not-found]

        arr = np.asarray(samples, dtype=np.float64)
        w_np = np.asarray(win, dtype=np.float64)
        idx_x = np.arange(nfft_v, dtype=np.float64)
        idx_xc = idx_x - 0.5 * (nfft_v - 1)
        idx_den = float(np.dot(idx_xc, idx_xc)) or 1.0
        dt_mode = str(detrend).strip().lower()
        for s0 in starts:
            seg = arr[s0 : s0 + nfft_v]
            if len(seg) < nfft_v:
                seg = np.pad(seg, (0, nfft_v - len(seg)))
            if dt_mode == "mean":
                seg = seg - np.mean(seg)
            elif dt_mode == "linear":
                m_y = float(np.mean(seg))
                slope = float(np.dot(idx_xc, seg - m_y)) / idx_den
                seg = seg - (m_y + slope * idx_xc)
            spec = np.fft.rfft(seg * w_np, n=fft_n)
            mag2 = (spec.real * spec.real + spec.imag * spec.imag) / (fs_v * win_pow)
            if n_bins > 2:
                mag2[1:-1] *= 2.0
            for k in range(n_bins):
                acc[k] += float(mag2[k])
    except Exception:
        for s0 in starts:
            seg = samples[s0 : s0 + nfft_v]
            if len(seg) < nfft_v:
                seg = seg + [0.0] * (nfft_v - len(seg))
            seg = detrend_segment(seg, detrend)
            buf = [complex(seg[i] * win[i], 0.0) for i in range(nfft_v)]
            if fft_n > nfft_v:
                buf.extend([0.0j] * (fft_n - nfft_v))
            spec = fft_rad2(buf)
            norm = fs_v * win_pow
            for k in range(n_bins):
                c = spec[k]
                p = (c.real * c.real + c.imag * c.imag) / norm
                if 0 < k < n_bins - 1:
                    p *= 2.0
                acc[k] += p

    n_seg = float(max(1, len(starts)))
    psd_lin = [v / n_seg for v in acc]

    lo_f = 0.0 if fmin is None else max(0.0, float(fmin))
    hi_f = (fs_v * 0.5) if fmax is None else min(fs_v * 0.5, float(fmax))
    if hi_f <= lo_f:
        hi_f = fs_v * 0.5

    freqs_out: list[float] = []
    vals_out: list[float] = []
    is_db = str(scale).strip().lower() == "db"
    for f, p in zip(freqs_all, psd_lin):
        if lo_f - 1e-9 <= f <= hi_f + 1e-9:
            freqs_out.append(round(f, 5))
            if is_db:
                vals_out.append(round(10.0 * math.log10(max(p, 1e-12)), 4))
            else:
                vals_out.append(round(p, 8))

    if not freqs_out:
        freqs_out = [round(f, 5) for f in freqs_all]
        vals_out = [
            round(10.0 * math.log10(max(p, 1e-12)), 4) if is_db else round(p, 8)
            for p in psd_lin
        ]
    return freqs_out, vals_out


def detect_spectral_peaks(
    freqs: list[float],
    values: list[float],
    *,
    max_peaks: int = 3,
    min_sep_bins: int = 3,
) -> list[dict[str, float]]:
    """Find up to `max_peaks` prominent local spectral peaks sorted by descending power."""
    if max_peaks <= 0 or len(values) < 3:
        return []
    v_min = min(values)
    v_max = max(values)
    v_span = v_max - v_min
    if v_span <= 1e-9:
        return []

    candidates: list[tuple[float, int]] = []
    for i in range(1, len(values) - 1):
        vi = values[i]
        if vi >= values[i - 1] and vi >= values[i + 1] and (vi > values[i - 1] or vi > values[i + 1]):
            # Require peak to sit meaningfully above the local floor
            if vi >= v_min + 0.03 * v_span:
                candidates.append((vi, i))
    candidates.sort(key=lambda item: item[0], reverse=True)

    chosen: list[int] = []
    for _val, idx in candidates:
        if all(abs(idx - prev) >= min_sep_bins for prev in chosen):
            chosen.append(idx)
            if len(chosen) >= max_peaks:
                break

    return [
        {"freq": round(freqs[idx], 4), "value": round(values[idx], 4)}
        for idx in chosen
    ]
