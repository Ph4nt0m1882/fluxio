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


def format_freq_label(hz: float) -> str:
    if abs(hz) >= 1000.0:
        return f"{hz / 1000.0:.2f}".rstrip("0").rstrip(".") + " kHz"
    if abs(hz - round(hz)) < 0.05:
        return f"{int(round(hz))} Hz"
    return f"{hz:.1f} Hz"


def unwrap_phase(angles_rad: list[float]) -> list[float]:
    """Unwrap phase angles (in radians) by removing 2*pi discontinuities."""
    if not angles_rad:
        return []
    out = [angles_rad[0]]
    offset = 0.0
    prev = angles_rad[0]
    two_pi = 2.0 * math.pi
    for a in angles_rad[1:]:
        diff = a - prev
        if diff > math.pi:
            offset -= two_pi * math.floor((diff + math.pi) / two_pi)
        elif diff < -math.pi:
            offset += two_pi * math.floor((-diff + math.pi) / two_pi)
        out.append(a + offset)
        prev = a
    return out


def compute_welch_cross(
    x: list[float],
    y: list[float],
    *,
    fs: float = 2.0,
    nfft: int = 256,
    noverlap: int | None = None,
    window: str = "hann",
    detrend: str = "mean",
    scale: str = "db",
    fmin: float | None = None,
    fmax: float | None = None,
) -> tuple[list[float], list[float], list[float], list[float]]:
    """Compute Welch cross-spectral quantities `(freqs, csd_vals, cohere_vals, phase_deg)`.

    - `csd_vals`: `10 * log10(|P_xy|)` (when `scale='db'`) or `|P_xy|` (when `scale='linear'`)
    - `cohere_vals`: magnitude-squared coherence `|P_xy|^2 / (P_xx * P_yy)` in `[0, 1]`
    - `phase_deg`: cross-phase `atan2(Im(P_xy), Re(P_xy))` in degrees `[-180, 180]`
    """
    fs_v = max(1e-6, float(fs))
    nfft_v = max(16, int(nfft))
    fft_n = next_pow2(nfft_v)
    ov = (nfft_v // 2) if noverlap is None else max(0, min(nfft_v - 1, int(noverlap)))
    hop = max(1, nfft_v - ov)

    win = window_weights(nfft_v, window)
    win_pow = sum(w * w for w in win) or 1.0
    n_bins = fft_n // 2 + 1
    freqs_all = [k * fs_v / fft_n for k in range(n_bins)]

    n_sig = min(len(x), len(y))
    if n_sig <= 0:
        x_use = [0.0] * nfft_v
        y_use = [0.0] * nfft_v
        n_sig = nfft_v
    else:
        x_use = x[:n_sig]
        y_use = y[:n_sig]

    if n_sig < nfft_v:
        starts = [0]
    else:
        starts = list(range(0, n_sig - nfft_v + 1, hop)) or [0]
    if len(starts) > 512:
        step = max(1, len(starts) // 512)
        starts = starts[::step]

    pxx = [0.0] * n_bins
    pyy = [0.0] * n_bins
    pxy_re = [0.0] * n_bins
    pxy_im = [0.0] * n_bins

    try:
        import numpy as np  # type: ignore[import-not-found]

        ax = np.asarray(x_use, dtype=np.float64)
        ay = np.asarray(y_use, dtype=np.float64)
        w_np = np.asarray(win, dtype=np.float64)
        idx_x = np.arange(nfft_v, dtype=np.float64)
        idx_xc = idx_x - 0.5 * (nfft_v - 1)
        idx_den = float(np.dot(idx_xc, idx_xc)) or 1.0
        dt_mode = str(detrend).strip().lower()
        norm = fs_v * win_pow
        for s0 in starts:
            sx = ax[s0 : s0 + nfft_v]
            sy = ay[s0 : s0 + nfft_v]
            if len(sx) < nfft_v:
                sx = np.pad(sx, (0, nfft_v - len(sx)))
                sy = np.pad(sy, (0, nfft_v - len(sy)))
            if dt_mode == "mean":
                sx = sx - np.mean(sx)
                sy = sy - np.mean(sy)
            elif dt_mode == "linear":
                mx = float(np.mean(sx))
                my = float(np.mean(sy))
                sx = sx - (mx + (float(np.dot(idx_xc, sx - mx)) / idx_den) * idx_xc)
                sy = sy - (my + (float(np.dot(idx_xc, sy - my)) / idx_den) * idx_xc)
            fx_c = np.fft.rfft(sx * w_np, n=fft_n)
            fy_c = np.fft.rfft(sy * w_np, n=fft_n)
            c_xx = (fx_c.real * fx_c.real + fx_c.imag * fx_c.imag) / norm
            c_yy = (fy_c.real * fy_c.real + fy_c.imag * fy_c.imag) / norm
            # P_xy = conj(X) * Y
            c_xy = np.conj(fx_c) * fy_c / norm
            if n_bins > 2:
                c_xx[1:-1] *= 2.0
                c_yy[1:-1] *= 2.0
                c_xy[1:-1] *= 2.0
            for k in range(n_bins):
                pxx[k] += float(c_xx[k])
                pyy[k] += float(c_yy[k])
                pxy_re[k] += float(c_xy[k].real)
                pxy_im[k] += float(c_xy[k].imag)
    except Exception:
        norm = fs_v * win_pow
        for s0 in starts:
            sx = x_use[s0 : s0 + nfft_v]
            sy = y_use[s0 : s0 + nfft_v]
            if len(sx) < nfft_v:
                sx = sx + [0.0] * (nfft_v - len(sx))
                sy = sy + [0.0] * (nfft_v - len(sy))
            sx = detrend_segment(sx, detrend)
            sy = detrend_segment(sy, detrend)
            bx = [complex(sx[i] * win[i], 0.0) for i in range(nfft_v)]
            by = [complex(sy[i] * win[i], 0.0) for i in range(nfft_v)]
            if fft_n > nfft_v:
                pad_z = [0.0j] * (fft_n - nfft_v)
                bx.extend(pad_z)
                by.extend(pad_z)
            fx_c = fft_rad2(bx)
            fy_c = fft_rad2(by)
            for k in range(n_bins):
                cx = fx_c[k]
                cy = fy_c[k]
                mult = 2.0 if 0 < k < n_bins - 1 else 1.0
                pxx[k] += mult * (cx.real * cx.real + cx.imag * cx.imag) / norm
                pyy[k] += mult * (cy.real * cy.real + cy.imag * cy.imag) / norm
                cxy = cx.conjugate() * cy
                pxy_re[k] += mult * cxy.real / norm
                pxy_im[k] += mult * cxy.imag / norm

    n_seg = float(max(1, len(starts)))
    is_db = str(scale).strip().lower() == "db"
    lo_f = 0.0 if fmin is None else max(0.0, float(fmin))
    hi_f = (fs_v * 0.5) if fmax is None else min(fs_v * 0.5, float(fmax))
    if hi_f <= lo_f:
        hi_f = fs_v * 0.5

    freqs_out: list[float] = []
    csd_out: list[float] = []
    coh_out: list[float] = []
    phase_out: list[float] = []

    for k, f in enumerate(freqs_all):
        if not (lo_f - 1e-9 <= f <= hi_f + 1e-9):
            continue
        p_xx = pxx[k] / n_seg
        p_yy = pyy[k] / n_seg
        re = pxy_re[k] / n_seg
        im = pxy_im[k] / n_seg
        mag2 = re * re + im * im
        mag = math.sqrt(mag2)
        denom = p_xx * p_yy
        coh = max(0.0, min(1.0, mag2 / denom)) if denom > 1e-24 else 0.0
        ph_deg = math.degrees(math.atan2(im, re))

        freqs_out.append(round(f, 5))
        csd_out.append(round(10.0 * math.log10(max(mag, 1e-12)), 4) if is_db else round(mag, 8))
        coh_out.append(round(coh, 5))
        phase_out.append(round(ph_deg, 2))

    return freqs_out, csd_out, coh_out, phase_out


def compute_fft_spectrum(
    samples: list[float],
    *,
    fs: float = 2.0,
    window: str = "hann",
    detrend: str = "none",
    pad_to: int | None = None,
    scale: str = "linear",
    units: str = "rad",
    fmin: float | None = None,
    fmax: float | None = None,
) -> tuple[list[float], list[float], list[float], list[float]]:
    """Compute one-sided FFT `(freqs, magnitude, phase_unwrapped, angle_wrapped)`."""
    fs_v = max(1e-6, float(fs))
    if not samples:
        samples = [0.0] * 64
    n = len(samples)
    seg = detrend_segment(list(samples), detrend)
    win = window_weights(n, window)
    win_sum = sum(win) or 1.0

    target_n = max(n, int(pad_to)) if pad_to is not None else n
    # Cap enormous FFT sizes cleanly while keeping exact power-of-2 padding
    fft_n = next_pow2(max(16, target_n))
    n_bins = fft_n // 2 + 1
    freqs_all = [k * fs_v / fft_n for k in range(n_bins)]

    re_list: list[float] = []
    im_list: list[float] = []
    try:
        import numpy as np  # type: ignore[import-not-found]

        arr = np.asarray(seg, dtype=np.float64) * np.asarray(win, dtype=np.float64)
        spec = np.fft.rfft(arr, n=fft_n)
        re_list = [float(v) for v in spec.real]
        im_list = [float(v) for v in spec.imag]
    except Exception:
        buf = [complex(seg[i] * win[i], 0.0) for i in range(n)]
        if fft_n > n:
            buf.extend([0.0j] * (fft_n - n))
        spec = fft_rad2(buf)
        re_list = [spec[k].real for k in range(n_bins)]
        im_list = [spec[k].imag for k in range(n_bins)]

    mags_all: list[float] = []
    ang_rad_all: list[float] = []
    for k in range(n_bins):
        re, im = re_list[k], im_list[k]
        mult = 2.0 if 0 < k < n_bins - 1 else 1.0
        amp = (mult * math.hypot(re, im)) / win_sum
        mags_all.append(amp)
        ang_rad_all.append(math.atan2(im, re))

    unwrapped_rad = unwrap_phase(ang_rad_all)
    use_deg = str(units).strip().lower() in ("deg", "degree", "degrees")
    is_db = str(scale).strip().lower() == "db"

    lo_f = 0.0 if fmin is None else max(0.0, float(fmin))
    hi_f = (fs_v * 0.5) if fmax is None else min(fs_v * 0.5, float(fmax))
    if hi_f <= lo_f:
        hi_f = fs_v * 0.5

    freqs_out: list[float] = []
    mag_out: list[float] = []
    phase_out: list[float] = []
    angle_out: list[float] = []

    for f, m, pu, aw in zip(freqs_all, mags_all, unwrapped_rad, ang_rad_all):
        if not (lo_f - 1e-9 <= f <= hi_f + 1e-9):
            continue
        freqs_out.append(round(f, 5))
        mag_out.append(round(20.0 * math.log10(max(m, 1e-12)), 4) if is_db else round(m, 6))
        phase_out.append(round(math.degrees(pu) if use_deg else pu, 4))
        angle_out.append(round(math.degrees(aw) if use_deg else aw, 4))

    return freqs_out, mag_out, phase_out, angle_out


def compute_correlation(
    x: list[float],
    y: list[float] | None = None,
    *,
    maxlags: int | None = None,
    normed: bool = True,
    detrend: str = "mean",
    one_sided: bool = False,
    ci: float | None = 0.95,
) -> tuple[list[int], list[float], float | None, int | None, float | None]:
    """Compute auto-correlation (`y=None`) or cross-correlation (`y` provided).

    Convention (matching Matplotlib `xcorr(x, y)`):
    `R_xy[lag] = sum_n x[n + lag] * y[n]` (so if `x` is a delayed copy of `y` by `+d`, peak is at `lag = +d`).
    Returns `(lags, values, conf_bound, peak_lag, peak_val)`.
    """
    is_auto = y is None
    if not x:
        return [0], [1.0 if normed else 0.0], None, None, None

    if is_auto:
        ax = detrend_segment(list(x), detrend)
        ay = ax
    else:
        n_common = min(len(x), len(y or []))
        if n_common <= 0:
            return [0], [0.0], None, None, None
        ax = detrend_segment(list(x[:n_common]), detrend)
        ay = detrend_segment(list(y[:n_common]), detrend)

    n = len(ax)
    eff_maxlags = min(n - 1, max(1, int(maxlags))) if maxlags is not None else min(n - 1, min(40, max(10, n // 3)))
    if n <= 1:
        return [0], [1.0 if normed else 0.0], None, None, None

    denom = 1.0
    if normed:
        ex = sum(v * v for v in ax)
        ey = ex if is_auto else sum(v * v for v in ay)
        denom = math.sqrt(ex * ey)
        if denom <= 1e-18:
            denom = 1.0

    start_lag = 0 if one_sided else -eff_maxlags
    lags = list(range(start_lag, eff_maxlags + 1))
    vals: list[float] = []

    try:
        import numpy as np  # type: ignore[import-not-found]

        nx = np.asarray(ax, dtype=np.float64)
        ny = np.asarray(ay, dtype=np.float64)
        for lag in lags:
            if lag >= 0:
                c = float(np.dot(nx[lag:], ny[: n - lag]))
            else:
                c = float(np.dot(nx[: n + lag], ny[-lag:]))
            vals.append(round(c / denom, 5))
    except Exception:
        for lag in lags:
            s = 0.0
            if lag >= 0:
                for i in range(n - lag):
                    s += ax[i + lag] * ay[i]
            else:
                k = -lag
                for i in range(n - k):
                    s += ax[i] * ay[i + k]
            vals.append(round(s / denom, 5))

    # Bartlett / white-noise approximate confidence band +/- z / sqrt(N)
    conf_bound: float | None = None
    if normed and ci is not None and 0.0 < float(ci) < 1.0 and n > 2:
        ci_v = float(ci)
        if abs(ci_v - 0.99) < 0.005:
            z = 2.5758
        elif abs(ci_v - 0.90) < 0.005:
            z = 1.6449
        else:
            # Approximate inverse normal quantile via Beasley-Springer / Abramowitz-Stegun
            p = 0.5 + 0.5 * ci_v
            t = math.sqrt(-2.0 * math.log(max(1e-12, 1.0 - p)))
            z = t - (2.515517 + 0.802853 * t + 0.010328 * t * t) / (
                1.0 + 1.432788 * t + 0.189269 * t * t + 0.001308 * t * t * t
            )
        conf_bound = round(z / math.sqrt(float(n)), 5)

    # Peak lag detection:
    # - For xcorr: strongest lag overall (by |r|).
    # - For acorr: strongest non-zero positive lag (detects periodicity / echo!), skipping lag=0 (always 1.0).
    peak_lag: int | None = None
    peak_val: float | None = None
    if is_auto:
        # Prefer positive local maxima at lag > 1 (fundamental period / echo repeat)
        best_pos = 0.0
        for idx, (lg, rv) in enumerate(zip(lags, vals)):
            if lg <= 1 or rv <= 0.0:
                continue
            prev_v = vals[idx - 1] if idx > 0 else rv
            next_v = vals[idx + 1] if idx + 1 < len(vals) else rv
            if rv >= prev_v and rv >= next_v and rv > best_pos and (conf_bound is None or rv > conf_bound):
                best_pos = rv
                peak_lag = lg
                peak_val = rv
        if peak_lag is None:
            best_abs = 0.0
            for idx, (lg, rv) in enumerate(zip(lags, vals)):
                if lg <= 1:
                    continue
                prev_v = vals[idx - 1] if idx > 0 else rv
                next_v = vals[idx + 1] if idx + 1 < len(vals) else rv
                is_loc_ext = (rv <= prev_v and rv <= next_v and rv < 0.0)
                if is_loc_ext and abs(rv) > best_abs and (conf_bound is None or abs(rv) > conf_bound):
                    best_abs = abs(rv)
                    peak_lag = lg
                    peak_val = rv
    else:
        best_idx = max(range(len(vals)), key=lambda i: abs(vals[i]))
        if conf_bound is None or abs(vals[best_idx]) > conf_bound:
            peak_lag = lags[best_idx]
            peak_val = vals[best_idx]

    return lags, vals, conf_bound, peak_lag, peak_val

