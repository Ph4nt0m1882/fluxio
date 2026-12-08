"""Level-3 Power Spectral Density Chart (`Visual` -> `Axis2D` -> `Psd`).

Computes one-sided Welch Power Spectral Density (`dB/Hz` or `linear` power/Hz)
with zero mandatory dependencies (pure-Python radix-2 FFT with automatic NumPy
fast-path), multi-series comparison, automatic spectral peak annotations,
`.threshold(...)` noise-floor/band support, live `fx.AudioStream` / `.wav` /
callable / generator streaming, and synchronized Canvas, Pillow, SVG & Terminal
renderers.
"""

from __future__ import annotations

import html
import math
from collections.abc import Iterator, Mapping, Sequence
from pathlib import Path
from typing import Any

from PIL import ImageDraw

from ..audio import AudioStream, read_wav_mono
from ..theme import resolve_cell_style, resolve_theme
from ._axis2d_render import (
    Axis2DPillowFrame,
    Axis2DSvgFrame,
    render_axis2d_pillow_scaffold,
    render_axis2d_svg_scaffold,
)
from ._common import DynamicSourceBuffer, expand_palette_colors
from ._signal import (
    VALID_DETREND_MODES,
    VALID_SIGNAL_WINDOWS,
    VALID_SPECTRAL_SCALES,
    compute_welch_psd,
    detect_spectral_peaks,
    to_float_signal,
)
from .base import register_chart_renderers
from .braille import BrailleCanvas, _ansi_fg
from .families import (
    Axis2D,
    compute_axis_ticks,
    format_tick_number,
    normalize_legend_pos,
    pick_series_color,
)
from .plot import VALID_LINESTYLES, _draw_dashed_polyline_pillow


def _format_freq_label(hz: float) -> str:
    if abs(hz) >= 1000.0:
        return f"{hz / 1000.0:.2f}".rstrip("0").rstrip(".") + " kHz"
    if abs(hz - round(hz)) < 0.05:
        return f"{int(round(hz))} Hz"
    return f"{hz:.1f} Hz"


def _unpack_psd_inputs(
    raw: Any,
    labels: Sequence[str] | str | None,
) -> list[tuple[str, list[float]]]:
    if isinstance(raw, Mapping):
        out_m: list[tuple[str, list[float]]] = []
        for k, v in raw.items():
            out_m.append((str(k), to_float_signal(v, f"signal[{k!r}]")))
        return out_m
    lbl = (
        labels
        if isinstance(labels, str)
        else (str(labels[0]) if isinstance(labels, Sequence) and len(labels) > 0 else "PSD")
    )
    return [(lbl, to_float_signal(raw, "signal"))]


class Psd(Axis2D):
    """Welch Power Spectral Density chart (`Visual -> Axis2D -> Psd`)."""

    kind = "psd"

    def __init__(
        self,
        signal: Any,
        *,
        fs: float | None = None,
        nfft: int = 256,
        noverlap: int | None = None,
        window: str = "hann",
        detrend: str = "mean",
        scale: str = "dB",
        fmin: float | None = None,
        fmax: float | None = None,
        fill: bool = True,
        fill_alpha: float = 0.22,
        peaks: int | bool = 3,
        linewidth: float = 2.2,
        linestyle: str = "solid",
        color: str | Sequence[str] | None = None,
        label: str | Sequence[str] | None = None,
        show_legend: bool | None = None,
        legend_pos: str = "top",
        xlabel: str = "Frequency (Hz)",
        ylabel: str = "",
        xlim: tuple[float, float] | None = None,
        ylim: tuple[float, float] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        show_grid: bool = True,
        card_title: str = "",
        description: str = "",
        title: str = "",
        subtitle: str = "",
        size: tuple[int, int] = (720, 420),
        theme: str = "dark",
        fps: int = 20,
        no_bg: bool = False,
        frameless: bool = False,
        row_span: int = 1,
        col_span: int = 1,
    ) -> None:
        win_norm = str(window).strip().lower()
        if win_norm not in VALID_SIGNAL_WINDOWS:
            raise ValueError(f"Unsupported window {window!r}; expected one of {list(VALID_SIGNAL_WINDOWS)}.")
        dt_norm = str(detrend).strip().lower()
        if dt_norm not in VALID_DETREND_MODES:
            raise ValueError(f"Unsupported detrend {detrend!r}; expected one of {list(VALID_DETREND_MODES)}.")
        scale_norm = str(scale).strip().lower()
        if scale_norm not in VALID_SPECTRAL_SCALES:
            raise ValueError(f"Unsupported scale {scale!r}; expected 'dB' or 'linear'.")
        ls_norm = str(linestyle).strip().lower()
        if ls_norm not in VALID_LINESTYLES:
            raise ValueError(f"Unsupported linestyle {linestyle!r}; expected one of {sorted(VALID_LINESTYLES)}.")

        eff_ylabel = ylabel or ("PSD (dB/Hz)" if scale_norm == "db" else "PSD (Power/Hz)")
        eff_peaks = 3 if peaks is True else (0 if peaks is False else max(0, int(peaks)))

        super().__init__(
            label=card_title or title,
            description=description,
            title=title or card_title,
            subtitle=subtitle,
            theme=theme,
            size=size,
            fps=fps,
            row_span=row_span,
            col_span=col_span,
            xlabel=xlabel,
            ylabel=eff_ylabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=show_grid,
            legend=legend_pos,
        )
        if no_bg or frameless:
            self.style(no_bg=no_bg, frameless=frameless)

        self.nfft = max(16, int(nfft))
        self.noverlap = None if noverlap is None else max(0, int(noverlap))
        self.window = win_norm
        self.detrend = dt_norm
        self.scale = scale_norm
        self.fmin = None if fmin is None else float(fmin)
        self.fmax = None if fmax is None else float(fmax)
        self.fill = bool(fill)
        self.fill_alpha = max(0.0, min(0.85, float(fill_alpha)))
        self.peaks = eff_peaks
        self.linewidth = max(0.8, float(linewidth))
        self.linestyle = ls_norm
        self._colors_raw = color
        self._labels_raw = label
        self.show_legend = show_legend
        self.legend_pos = normalize_legend_pos(legend_pos)

        self._source = DynamicSourceBuffer()
        self._static_raw: Any = None
        self._last_series: list[dict[str, Any]] = []
        self._audio_stream: AudioStream | None = None

        if isinstance(signal, AudioStream):
            self._audio_stream = signal
            self.fs = float(fs if fs is not None else signal.fs)
            if signal._mode == "wav":
                wav_s, wav_fs = signal.read_all()
                self.fs = float(fs if fs is not None else wav_fs)
                self._static_raw = wav_s
                self._compile_frame(0.0, 0)
            else:
                self._source.bind_callable(signal)
        elif isinstance(signal, (str, Path)):
            s_str = str(signal).strip()
            if s_str.lower() in ("mic", "microphone", "input", "system", "loopback", "desktop", "output"):
                stream = AudioStream(source=s_str, fs=int(fs or 16000))
                self._audio_stream = stream
                self.fs = float(stream.fs)
                self._source.bind_callable(stream)
            else:
                wav_samples, wav_fs = read_wav_mono(signal)
                self.fs = float(fs if fs is not None else wav_fs)
                self._static_raw = wav_samples
                self._compile_frame(0.0, 0)
        elif callable(signal):
            self.fs = float(fs if fs is not None else 2.0)
            self._source.bind_callable(signal)
        elif isinstance(signal, Iterator):
            self.fs = float(fs if fs is not None else 2.0)
            self._source.bind_iterator(signal)
        else:
            self.fs = float(fs if fs is not None else 2.0)
            self._static_raw = signal
            self._compile_frame(0.0, 0)

    @property
    def is_dynamic(self) -> bool:
        return self._source.is_active

    def reset_cursor(self) -> None:
        self._source.reset()

    def _compile_frame(self, t: float = 0.0, step_index: int | None = 0) -> list[dict[str, Any]]:
        raw = self._source.evaluate(t, step_index) if self._source.is_active else self._static_raw
        pairs = _unpack_psd_inputs(raw, self._labels_raw)
        n_ser = max(1, len(pairs))
        colors = expand_palette_colors(self._colors_raw, n_ser)

        out: list[dict[str, Any]] = []
        for idx, (lbl, samples) in enumerate(pairs):
            freqs, vals = compute_welch_psd(
                samples,
                fs=self.fs,
                nfft=self.nfft,
                noverlap=self.noverlap,
                window=self.window,
                detrend=self.detrend,
                scale=self.scale,
                fmin=self.fmin,
                fmax=self.fmax,
            )
            pks = detect_spectral_peaks(freqs, vals, max_peaks=self.peaks)
            col = colors[idx] if idx < len(colors) and colors[idx] else pick_series_color(None, idx, "#38bdf8")
            out.append(
                {
                    "label": lbl,
                    "color": col,
                    "freqs": freqs,
                    "values": vals,
                    "peaks": pks,
                }
            )
        self._last_series = out
        return out

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        if not self.is_dynamic:
            return {}
        series = self._compile_frame(t, step_index)
        return {"id": self.id, "kind": "psd", "series": series}

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any] | None = None,
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        series = self._compile_frame(t, step_index) if (self.is_dynamic or not self._last_series) else self._last_series

        # Compile Axis2D thresholds over resolved bounds
        th_series = [{"x": sr["freqs"], "y": sr["values"]} for sr in series]
        thresholds = self.compile_thresholds_for_series(th_series)

        eff_theme = (
            dict(theme_dict)
            if theme_dict is not None
            else resolve_theme(str(getattr(self, "theme", "dark")))
        )
        resolved = resolve_cell_style(eff_theme, self._style_overrides, self.color)
        spec = self.to_axis2d_base_dict(theme_dict=eff_theme, resolved_style=resolved)
        eff_show_leg = (len(series) > 1) if self.show_legend is None else bool(self.show_legend)
        spec.update(
            {
                "kind": "psd",
                "fs": round(self.fs, 4),
                "nfft": self.nfft,
                "window": self.window,
                "detrend": self.detrend,
                "scale": self.scale,
                "fill": self.fill,
                "fill_alpha": round(self.fill_alpha, 3),
                "linewidth": round(self.linewidth, 2),
                "linestyle": self.linestyle,
                "show_legend": eff_show_leg,
                "legend_pos": self.legend_pos,
                "series": series,
                "thresholds": thresholds,
            }
        )
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, int(round(bake_duration * fps)))
            frames: list[dict[str, Any]] = []
            for fi in range(n_frames):
                ft = fi / float(fps)
                frames.append({"t": round(ft, 4), "series": self._compile_frame(ft, fi)})
            spec["frames"] = frames
        return spec


def compute_psd_bounds(cell: Mapping[str, Any]) -> tuple[float, float, float, float]:
    x_min, x_max = math.inf, -math.inf
    y_min, y_max = math.inf, -math.inf

    for sr in cell.get("series") or ():
        for fv in sr.get("freqs") or ():
            fv_f = float(fv)
            if math.isfinite(fv_f):
                x_min = min(x_min, fv_f)
                x_max = max(x_max, fv_f)
        for yv in sr.get("values") or ():
            yv_f = float(yv)
            if math.isfinite(yv_f):
                y_min = min(y_min, yv_f)
                y_max = max(y_max, yv_f)

    for th in cell.get("thresholds") or ():
        for hx, hy in th.get("bound_hints") or ():
            if isinstance(hx, (int, float)) and math.isfinite(hx):
                x_min = min(x_min, float(hx))
                x_max = max(x_max, float(hx))
            if isinstance(hy, (int, float)) and math.isfinite(hy):
                y_min = min(y_min, float(hy))
                y_max = max(y_max, float(hy))

    if not math.isfinite(x_min) or not math.isfinite(x_max):
        x_min, x_max = 0.0, 1.0
    elif x_max <= x_min:
        x_max = x_min + 1.0

    if not math.isfinite(y_min) or not math.isfinite(y_max):
        y_min, y_max = -80.0, 0.0
    elif y_max <= y_min:
        y_min -= 1.0
        y_max += 1.0

    dy = y_max - y_min
    is_linear = str(cell.get("scale", "db")).lower() == "linear"
    auto_y0 = 0.0 if is_linear else (y_min - dy * 0.06)
    auto_y1 = y_max + dy * 0.14  # Extra headroom for peak frequency pills

    xlim = cell.get("xlim")
    ylim = cell.get("ylim")
    out_x0 = float(cell["xmin"]) if cell.get("xmin") is not None else (float(xlim[0]) if xlim else x_min)
    out_x1 = float(cell["xmax"]) if cell.get("xmax") is not None else (float(xlim[1]) if xlim else x_max)
    out_y0 = float(cell["ymin"]) if cell.get("ymin") is not None else (float(ylim[0]) if ylim else auto_y0)
    out_y1 = float(cell["ymax"]) if cell.get("ymax") is not None else (float(ylim[1]) if ylim else auto_y1)

    if out_x1 <= out_x0:
        out_x1 = out_x0 + 1.0
    if out_y1 <= out_y0:
        out_y1 = out_y0 + 1.0
    return (out_x0, out_x1, out_y0, out_y1)


def _psd_legend_items(cell: Mapping[str, Any], accent: str) -> list[dict[str, Any]]:
    if not cell.get("show_legend", False):
        return []
    out: list[dict[str, Any]] = []
    ls = str(cell.get("linestyle", "solid"))
    for idx, sr in enumerate(cell.get("series") or ()):
        lbl = str(sr.get("label") or "").strip()
        if not lbl:
            continue
        col = str(sr.get("color") or "") or pick_series_color(None, idx, accent)
        out.append({"label": lbl, "color": col, "linestyle": ls, "alpha": 0.95})
    return out


def _render_psd_pillow(
    tdraw: ImageDraw.ImageDraw,
    cell: Mapping[str, Any],
    cs: Mapping[str, Any],
    cw: float,
    ch: float,
    rw: float,
    rh: float,
    fscale: float,
    s: float,
    helpers: dict[str, Any],
) -> None:
    rgba = helpers["rgba"]
    load_font = helpers["load_font"]
    series_list = list(cell.get("series") or ())
    leg_items = _psd_legend_items(cell, str(cs["accent"]))
    x0, x1, y0, y1 = compute_psd_bounds(cell)
    eps_x, eps_y = (x1 - x0) * 1e-6, (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 5, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 5, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]

    fill_area = bool(cell.get("fill", True))
    fill_alpha = float(cell.get("fill_alpha", 0.22))
    lw = max(1, int(round(float(cell.get("linewidth", 2.2)) * s)))
    ls = str(cell.get("linestyle", "solid"))
    f_peak = load_font(max(8, int(round(9.5 * fscale * s))), bold=True, mono=False)

    def draw_data(frame: Axis2DPillowFrame) -> None:
        pdraw = frame.pdraw
        to_lx, to_ly = frame.to_local_x, frame.to_local_y
        base_y = float(frame.ph_i)
        placed_boxes: list[tuple[float, float]] = []

        for idx, sr in enumerate(series_list):
            freqs = [float(v) for v in (sr.get("freqs") or ())]
            vals = [float(v) for v in (sr.get("values") or ())]
            if len(freqs) < 2 or len(vals) != len(freqs):
                continue
            s_col = str(sr.get("color") or "") or pick_series_color(None, idx, str(cs["accent"]))
            pts = [(to_lx(f), to_ly(v)) for f, v in zip(freqs, vals)]

            if fill_area and fill_alpha > 0.0:
                poly = [(pts[0][0], base_y), *pts, (pts[-1][0], base_y)]
                eff_fa = fill_alpha * (0.72 if len(series_list) > 1 else 1.0)
                pdraw.polygon(poly, fill=rgba(s_col, eff_fa))

            if ls in ("dashed", "dotted"):
                _draw_dashed_polyline_pillow(pdraw, pts, rgba(s_col, 0.96), lw, ls, s)
            else:
                pdraw.line(pts, fill=rgba(s_col, 0.96), width=lw, joint="curve")

            # Spectral peak markers + frequency callout pills (placed cleanly without overlap)
            for pk in sr.get("peaks") or ():
                pf = float(pk.get("freq", 0.0))
                pv = float(pk.get("value", 0.0))
                if not (x0 <= pf <= x1):
                    continue
                px = to_lx(pf)
                py = to_ly(pv)
                # Subtle dashed drop-line to baseline
                _draw_dashed_polyline_pillow(
                    pdraw,
                    [(px, py + 4.0 * s), (px, base_y)],
                    rgba(s_col, 0.35),
                    max(1, int(round(1.0 * s))),
                    "dashed",
                    s,
                )
                r = 3.2 * s
                pdraw.ellipse(
                    [px - r, py - r, px + r, py + r],
                    fill=rgba(s_col, 1.0),
                    outline=rgba("#ffffff", 0.92),
                    width=max(1, int(round(1.2 * s))),
                )
                if any(abs(px - ox) < 42.0 * s and abs(py - oy) < 16.0 * s for ox, oy in placed_boxes):
                    continue
                placed_boxes.append((px, py))
                tag = _format_freq_label(pf)
                tb = pdraw.textbbox((0, 0), tag, font=f_peak)
                tw, th = tb[2] - tb[0], tb[3] - tb[1]
                lx = max(3.0 * s, min(frame.pw_i - tw - 7.0 * s, px - tw * 0.5))
                ly = max(2.0 * s, py - th - 9.0 * s)
                pdraw.rounded_rectangle(
                    [lx - 3.5 * s, ly - 1.5 * s, lx + tw + 3.5 * s, ly + th + 2.5 * s],
                    radius=3.5 * s,
                    fill=rgba("#0f172a", 0.78),
                    outline=rgba(s_col, 0.65),
                    width=max(1, int(round(1.0 * s))),
                )
                pdraw.text((lx, ly), tag, fill=rgba("#f8fafc", 0.96), font=f_peak)

    render_axis2d_pillow_scaffold(
        tdraw,
        cell,
        cs,
        cw,
        ch,
        rw,
        rh,
        fscale,
        s,
        helpers,
        x_min=x0,
        x_max=x1,
        y_min=y0,
        y_max=y1,
        orient="v",
        x_ticks=x_ticks,
        y_ticks=y_ticks,
        legend_items=leg_items,
        grid_axes="both",
        draw_data=draw_data,
    )


def _render_psd_svg(
    cell: Mapping[str, Any],
    cs: Mapping[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    series_list = list(cell.get("series") or ())
    leg_items = _psd_legend_items(cell, str(cs["accent"]))
    x0, x1, y0, y1 = compute_psd_bounds(cell)
    eps_x, eps_y = (x1 - x0) * 1e-6, (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 5, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 5, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]

    fill_area = bool(cell.get("fill", True))
    fill_alpha = float(cell.get("fill_alpha", 0.22))
    lw = float(cell.get("linewidth", 2.2))
    ls = str(cell.get("linestyle", "solid"))
    dash_attr = ' stroke-dasharray="6,4"' if ls == "dashed" else (' stroke-dasharray="2,3"' if ls == "dotted" else "")

    def draw_data(frame: Axis2DSvgFrame) -> list[str]:
        out: list[str] = []
        to_sx, to_sy = frame.to_svg_x, frame.to_svg_y
        base_y = frame.ax_y + frame.ax_h
        placed_boxes: list[tuple[float, float]] = []
        for idx, sr in enumerate(series_list):
            freqs = [float(v) for v in (sr.get("freqs") or ())]
            vals = [float(v) for v in (sr.get("values") or ())]
            if len(freqs) < 2 or len(vals) != len(freqs):
                continue
            s_col = str(sr.get("color") or "") or pick_series_color(None, idx, str(cs["accent"]))
            pts = [(to_sx(f), to_sy(v)) for f, v in zip(freqs, vals)]
            pts_str = " ".join(f"{px:.2f},{py:.2f}" for px, py in pts)

            if fill_area and fill_alpha > 0.0:
                eff_fa = fill_alpha * (0.72 if len(series_list) > 1 else 1.0)
                poly_str = f"{pts[0][0]:.2f},{base_y:.2f} {pts_str} {pts[-1][0]:.2f},{base_y:.2f}"
                out.append(f'<polygon points="{poly_str}" fill="{s_col}" fill-opacity="{eff_fa:.3f}"/>')

            out.append(
                f'<polyline points="{pts_str}" fill="none" stroke="{s_col}" '
                f'stroke-width="{lw:.2f}" stroke-linecap="round" stroke-linejoin="round"{dash_attr}/>'
            )

            for pk in sr.get("peaks") or ():
                pf = float(pk.get("freq", 0.0))
                pv = float(pk.get("value", 0.0))
                if not (x0 <= pf <= x1):
                    continue
                px = to_sx(pf)
                py = to_sy(pv)
                out.append(
                    f'<line x1="{px:.2f}" y1="{py + 3.5:.2f}" x2="{px:.2f}" y2="{base_y:.2f}" '
                    f'stroke="{s_col}" stroke-opacity="0.35" stroke-width="1" stroke-dasharray="3,3"/>'
                )
                out.append(
                    f'<circle cx="{px:.2f}" cy="{py:.2f}" r="3.2" fill="{s_col}" stroke="#ffffff" stroke-width="1.2"/>'
                )
                if any(abs(px - ox) < 42.0 and abs(py - oy) < 16.0 for ox, oy in placed_boxes):
                    continue
                placed_boxes.append((px, py))
                tag = html.escape(_format_freq_label(pf))
                ty = max(frame.ax_y + 11.0, py - 8.0)
                out.append(
                    f'<text x="{px:.2f}" y="{ty:.2f}" text-anchor="middle" '
                    f'font-family="{html.escape(frame.cell_font)}" font-size="{9.5 * frame.fscale:.1f}" '
                    f'font-weight="700" fill="{s_col}">{tag}</text>'
                )
        return out

    return render_axis2d_svg_scaffold(
        cell,
        cs,
        rx,
        ry,
        rw,
        rh,
        clip_prefix="fx_psd_area",
        x_min=x0,
        x_max=x1,
        y_min=y0,
        y_max=y1,
        orient="v",
        x_ticks=x_ticks,
        y_ticks=y_ticks,
        legend_items=leg_items,
        grid_axes="both",
        draw_data=draw_data,
    )


def _render_psd_tui(
    cell: Mapping[str, Any],
    inner_w: int,
    interior_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(helpers.get("ansi", True))
    primary_accent = str(helpers.get("accent_hex", "#38bdf8"))
    cs = cell.get("resolved_style") or {"text": "#f8fafc", "muted": "#94a3b8"}
    rst = "\x1b[0m" if ansi else ""

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    if label:
        hdr = f" {label}"[:inner_w]
        lines.append(f"{_ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}" if ansi else f"{hdr:<{inner_w}}")

    series_list = list(cell.get("series") or ())
    if not series_list or interior_h - len(lines) < 3:
        while len(lines) < interior_h:
            lines.append(" " * inner_w)
        return lines[:interior_h]

    x0, x1, y0, y1 = compute_psd_bounds(cell)
    y_top_s, y_bot_s = format_tick_number(y1), format_tick_number(y0)
    gutter_w = max(5, len(y_top_s) + 1, len(y_bot_s) + 1)
    plot_cols = max(8, inner_w - gutter_w - 2)
    plot_rows = max(2, interior_h - len(lines) - 1)

    canvas = BrailleCanvas(plot_cols, plot_rows)
    pw_sub = plot_cols * 2 - 1
    ph_sub = plot_rows * 4 - 1

    def to_bx(xv: float) -> int:
        return max(0, min(pw_sub, int(round(((xv - x0) / max(1e-9, x1 - x0)) * pw_sub))))

    def to_by(yv: float) -> int:
        return max(0, min(ph_sub, int(round((1.0 - (yv - y0) / max(1e-9, y1 - y0)) * ph_sub))))

    for idx, sr in enumerate(series_list):
        freqs = [float(v) for v in (sr.get("freqs") or ())]
        vals = [float(v) for v in (sr.get("values") or ())]
        if len(freqs) < 2 or len(vals) != len(freqs):
            continue
        s_hex = str(sr.get("color") or "") or pick_series_color(None, idx, primary_accent)
        for i in range(len(freqs) - 1):
            canvas.draw_line(
                to_bx(freqs[i]),
                to_by(vals[i]),
                to_bx(freqs[i + 1]),
                to_by(vals[i + 1]),
                s_hex,
            )

    m_seq = _ansi_fg(cs["muted"], ansi)
    b_rows = canvas.render_rows(ansi=ansi)
    for r_idx, br in enumerate(b_rows):
        yl = y_top_s if r_idx == 0 else (y_bot_s if r_idx == len(b_rows) - 1 else "")
        if ansi:
            lines.append(f"{m_seq}{yl:>{gutter_w}} │{rst}{br} ")
        else:
            lines.append(f"{yl:>{gutter_w}} │{br} "[:inner_w].ljust(inner_w))

    x_lo_s, x_hi_s = _format_freq_label(x0), _format_freq_label(x1)
    gap_sp = max(1, plot_cols - len(x_lo_s) - len(x_hi_s))
    foot = f"{'':>{gutter_w + 2}}{x_lo_s}{' ' * gap_sp}{x_hi_s}"[:inner_w]
    lines.append(f"{m_seq}{foot:<{inner_w}}{rst}" if ansi else f"{foot:<{inner_w}}")

    while len(lines) < interior_h:
        lines.append(" " * inner_w)
    return lines[:interior_h]


def psd(
    signal: Any,
    *,
    fs: float | None = None,
    nfft: int = 256,
    noverlap: int | None = None,
    window: str = "hann",
    detrend: str = "mean",
    scale: str = "dB",
    fmin: float | None = None,
    fmax: float | None = None,
    fill: bool = True,
    fill_alpha: float = 0.22,
    peaks: int | bool = 3,
    linewidth: float = 2.2,
    linestyle: str = "solid",
    color: str | Sequence[str] | None = None,
    label: str | Sequence[str] | None = None,
    show_legend: bool | None = None,
    legend_pos: str = "top",
    xlabel: str = "Frequency (Hz)",
    ylabel: str = "",
    xlim: tuple[float, float] | None = None,
    ylim: tuple[float, float] | None = None,
    xmin: float | None = None,
    xmax: float | None = None,
    xstep: float | None = None,
    ymin: float | None = None,
    ymax: float | None = None,
    ystep: float | None = None,
    show_grid: bool = True,
    card_title: str = "",
    description: str = "",
    title: str = "",
    subtitle: str = "",
    size: tuple[int, int] = (720, 420),
    theme: str = "dark",
    fps: int = 20,
    no_bg: bool = False,
    frameless: bool = False,
    row_span: int = 1,
    col_span: int = 1,
) -> Psd:
    """Create a standalone Welch Power Spectral Density chart (`Psd`)."""
    return Psd(
        signal,
        fs=fs,
        nfft=nfft,
        noverlap=noverlap,
        window=window,
        detrend=detrend,
        scale=scale,
        fmin=fmin,
        fmax=fmax,
        fill=fill,
        fill_alpha=fill_alpha,
        peaks=peaks,
        linewidth=linewidth,
        linestyle=linestyle,
        color=color,
        label=label,
        show_legend=show_legend,
        legend_pos=legend_pos,
        xlabel=xlabel,
        ylabel=ylabel,
        xlim=xlim,
        ylim=ylim,
        xmin=xmin,
        xmax=xmax,
        xstep=xstep,
        ymin=ymin,
        ymax=ymax,
        ystep=ystep,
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
        row_span=row_span,
        col_span=col_span,
    )


register_chart_renderers("psd", pillow=_render_psd_pillow, svg=_render_psd_svg, tui=_render_psd_tui)
