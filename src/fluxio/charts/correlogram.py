"""Level-3 Auto- & Cross-Correlation Correlogram Chart (`Visual` -> `Axis2D` -> `Correlogram`).

Unifies lag-domain correlation analysis:
- `acorr(x, ...)` (`mode="acorr"`): autocorrelation `R_xx(lag)` revealing periodicity, decay & echoes.
- `xcorr(x, y, ...)` (`mode="xcorr"`): cross-correlation `R_xy(lag)` pinning down the exact time delay
  between two signals (`R_xy[lag] = sum_n x[n + lag] * y[n]`).

Features lollipop stems (`style="stem"`) or thin bars (`style="bar"`), a `y = 0` baseline,
translucent Bartlett significance confidence band (`±z / sqrt(N)`), automatic peak lag callout badge,
thresholds, dynamic callables/generators, and synchronized Canvas, Pillow, SVG & Terminal renderers.
"""

from __future__ import annotations

import html
import math
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from PIL import ImageDraw

from ..theme import resolve_cell_style, resolve_theme
from ._axis2d_render import (
    Axis2DPillowFrame,
    Axis2DSvgFrame,
    render_axis2d_pillow_scaffold,
    render_axis2d_svg_scaffold,
)
from ._common import DynamicSourceBuffer
from ._signal import (
    VALID_DETREND_MODES,
    compute_correlation,
    to_float_signal,
)
from .base import register_chart_renderers
from .braille import BrailleCanvas, _ansi_fg
from .families import (
    Axis2D,
    compute_axis_ticks,
    format_tick_number,
    pick_series_color,
)
from .plot import _draw_dashed_polyline_pillow

_VALID_CORR_MODES = ("acorr", "xcorr")
_VALID_CORR_STYLES = ("stem", "bar")


def _format_lag_badge(lag: int, fs: float | None) -> str:
    sign = "+" if lag > 0 else ""
    if fs is None or fs <= 0:
        return f"lag {sign}{lag}"
    sec = lag / fs
    if abs(sec) < 1.0:
        return f"{sign}{sec * 1000.0:.1f} ms"
    return f"{sign}{sec:.2f} s"


class Correlogram(Axis2D):
    """Auto-correlation (`acorr`) & cross-correlation (`xcorr`) correlogram (`Visual -> Axis2D -> Correlogram`)."""

    kind = "correlogram"

    def __init__(
        self,
        x: Any,
        y: Any = None,
        *,
        mode: str | None = None,
        maxlags: int | None = None,
        normed: bool = True,
        detrend: str = "mean",
        one_sided: bool = False,
        fs: float | None = None,
        ci: float | bool | None = 0.95,
        show_peak: bool = True,
        bar_style: str = "stem",
        linewidth: float = 2.0,
        marker_size: float = 4.2,
        color: str | None = None,
        xlabel: str = "",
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
        inferred_mode = "xcorr" if y is not None else "acorr"
        mode_norm = str(mode or inferred_mode).strip().lower()
        if mode_norm not in _VALID_CORR_MODES:
            raise ValueError(f"Unsupported mode {mode!r}; expected 'acorr' or 'xcorr'.")
        dt_norm = str(detrend).strip().lower()
        if dt_norm not in VALID_DETREND_MODES:
            raise ValueError(f"Unsupported detrend {detrend!r}; expected one of {list(VALID_DETREND_MODES)}.")
        st_norm = str(bar_style).strip().lower()
        if st_norm not in _VALID_CORR_STYLES:
            raise ValueError(f"Unsupported bar_style {bar_style!r}; expected 'stem' or 'bar'.")

        eff_ci: float | None
        if ci is False or ci is None:
            eff_ci = None
        elif ci is True:
            eff_ci = 0.95
        else:
            cv = float(ci)
            if cv > 1.0 and cv < 100.0:
                cv /= 100.0
            if not (0.0 < cv < 1.0):
                raise ValueError(f"Invalid ci={ci!r}; expected float in (0, 1), e.g. 0.95.")
            eff_ci = cv

        eff_fs = None if fs is None else max(1e-6, float(fs))
        eff_xlabel = xlabel or ("Lag (s)" if eff_fs is not None else "Lag (samples)")
        if ylabel:
            eff_ylabel = ylabel
        elif mode_norm == "acorr":
            eff_ylabel = "Autocorrelation" if normed else "Autocovariance"
        else:
            eff_ylabel = "Cross-Correlation" if normed else "Cross-Covariance"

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
            color=color,
            xlabel=eff_xlabel,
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
            legend="none",
        )
        if no_bg or frameless:
            self.style(no_bg=no_bg, frameless=frameless)

        self.mode = mode_norm
        self.maxlags = None if maxlags is None else max(1, int(maxlags))
        self.normed = bool(normed)
        self.detrend = dt_norm
        self.one_sided = bool(one_sided)
        self.fs = eff_fs
        self.ci = eff_ci
        self.show_peak = bool(show_peak)
        self.bar_style = st_norm
        self.linewidth = max(0.8, float(linewidth))
        self.marker_size = max(1.5, float(marker_size))

        self._source = DynamicSourceBuffer()
        self._static_x: Any = None
        self._static_y: Any = None
        self._last_frame: dict[str, Any] | None = None

        if callable(x) and y is None:
            self._source.bind_callable(x)
        elif isinstance(x, Iterator) and y is None:
            self._source.bind_iterator(x)
        else:
            self._static_x = x
            self._static_y = y
            self._compile_frame(0.0, 0)

    @property
    def is_dynamic(self) -> bool:
        return self._source.is_active

    def reset_cursor(self) -> None:
        self._source.reset()

    def _compile_frame(self, t: float = 0.0, step_index: int | None = 0) -> dict[str, Any]:
        if self._source.is_active:
            raw = self._source.evaluate(t, step_index)
            if self.mode == "xcorr" and isinstance(raw, tuple) and len(raw) == 2:
                sx = to_float_signal(raw[0], "x")
                sy: list[float] | None = to_float_signal(raw[1], "y")
            else:
                sx = to_float_signal(raw, "x")
                sy = None
        else:
            sx = to_float_signal(self._static_x, "x")
            sy = None if self._static_y is None else to_float_signal(self._static_y, "y")

        if self.mode == "xcorr" and sy is None:
            raise ValueError("xcorr() requires two signals (x, y).")

        lags_int, vals, conf_bound, peak_lag, peak_val = compute_correlation(
            sx,
            sy if self.mode == "xcorr" else None,
            maxlags=self.maxlags,
            normed=self.normed,
            detrend=self.detrend,
            one_sided=self.one_sided,
            ci=self.ci,
        )
        x_coords = [round(lg / self.fs, 6) for lg in lags_int] if self.fs is not None else [float(lg) for lg in lags_int]
        peak_x = (
            (round(peak_lag / self.fs, 6) if self.fs is not None else float(peak_lag))
            if peak_lag is not None
            else None
        )
        fr: dict[str, Any] = {
            "lags": lags_int,
            "x": x_coords,
            "values": vals,
            "conf_bound": conf_bound,
            "peak_lag": peak_lag,
            "peak_x": peak_x,
            "peak_val": peak_val,
        }
        self._last_frame = fr
        return fr

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        if not self.is_dynamic:
            return {}
        return {"id": self.id, "kind": "correlogram", **self._compile_frame(t, step_index)}

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any] | None = None,
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        fr = self._compile_frame(t, step_index) if (self.is_dynamic or self._last_frame is None) else self._last_frame
        thresholds = self.compile_thresholds_for_series([{"x": fr["x"], "y": fr["values"]}])

        eff_theme = (
            dict(theme_dict)
            if theme_dict is not None
            else resolve_theme(str(getattr(self, "theme", "dark")))
        )
        resolved = resolve_cell_style(eff_theme, self._style_overrides, self.color)
        spec = self.to_axis2d_base_dict(theme_dict=eff_theme, resolved_style=resolved)
        spec.update(
            {
                "kind": "correlogram",
                "mode": self.mode,
                "normed": self.normed,
                "fs": self.fs,
                "ci": self.ci,
                "show_peak": self.show_peak,
                "bar_style": self.bar_style,
                "linewidth": round(self.linewidth, 2),
                "marker_size": round(self.marker_size, 2),
                "thresholds": thresholds,
                **fr,
            }
        )
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, int(round(bake_duration * fps)))
            spec["frames"] = [
                {"t": round(fi / float(fps), 4), **self._compile_frame(fi / float(fps), fi)}
                for fi in range(n_frames)
            ]
        return spec


def compute_correlogram_bounds(cell: Mapping[str, Any]) -> tuple[float, float, float, float]:
    xs = [float(v) for v in (cell.get("x") or ())]
    ys = [float(v) for v in (cell.get("values") or ())]
    x_min = min(xs) if xs else -10.0
    x_max = max(xs) if xs else 10.0
    if x_max <= x_min:
        x_min -= 1.0
        x_max += 1.0
    dx = (x_max - x_min) * 0.04
    auto_x0, auto_x1 = x_min - dx, x_max + dx

    y_lo = min(ys) if ys else -1.0
    y_hi = max(ys) if ys else 1.0
    cb = cell.get("conf_bound")
    if isinstance(cb, (int, float)) and math.isfinite(cb):
        y_lo = min(y_lo, -float(cb))
        y_hi = max(y_hi, float(cb))
    y_lo = min(y_lo, 0.0)
    y_hi = max(y_hi, 0.0)

    if cell.get("normed", True):
        auto_y0 = min(-0.15, y_lo - 0.12)
        auto_y1 = max(1.08, y_hi + 0.16)
        if y_lo < -0.15:
            auto_y0 = max(-1.16, y_lo - 0.14)
    else:
        dy = max(1e-6, y_hi - y_lo)
        auto_y0 = y_lo - dy * 0.12
        auto_y1 = y_hi + dy * 0.16

    xlim, ylim = cell.get("xlim"), cell.get("ylim")
    out_x0 = float(cell["xmin"]) if cell.get("xmin") is not None else (float(xlim[0]) if xlim else auto_x0)
    out_x1 = float(cell["xmax"]) if cell.get("xmax") is not None else (float(xlim[1]) if xlim else auto_x1)
    out_y0 = float(cell["ymin"]) if cell.get("ymin") is not None else (float(ylim[0]) if ylim else auto_y0)
    out_y1 = float(cell["ymax"]) if cell.get("ymax") is not None else (float(ylim[1]) if ylim else auto_y1)
    if out_x1 <= out_x0:
        out_x1 = out_x0 + 1.0
    if out_y1 <= out_y0:
        out_y1 = out_y0 + 1.0
    return (out_x0, out_x1, out_y0, out_y1)


def _render_correlogram_pillow(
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
    xs = [float(v) for v in (cell.get("x") or ())]
    ys = [float(v) for v in (cell.get("values") or ())]
    lags = [int(v) for v in (cell.get("lags") or ())]
    cb = cell.get("conf_bound")
    cb_f = float(cb) if isinstance(cb, (int, float)) and math.isfinite(cb) else None
    accent = str(cell.get("color") or "") or str(cs["accent"])
    bar_style = str(cell.get("bar_style", "stem")).lower()
    lw = max(1, int(round(float(cell.get("linewidth", 2.0)) * s)))
    mk_r = float(cell.get("marker_size", 4.2)) * s
    show_peak = bool(cell.get("show_peak", True))
    peak_lag = cell.get("peak_lag")
    peak_x = cell.get("peak_x")
    peak_val = cell.get("peak_val")
    fs_val = cell.get("fs")

    x0, x1, y0, y1 = compute_correlogram_bounds(cell)
    eps_x, eps_y = (x1 - x0) * 1e-6, (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 6, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 5, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]
    f_peak = load_font(max(8, int(round(9.5 * fscale * s))), bold=True, mono=False)

    def draw_data(frame: Axis2DPillowFrame) -> None:
        pdraw = frame.pdraw
        to_lx, to_ly = frame.to_local_x, frame.to_local_y
        zy = to_ly(0.0)

        # Translucent 95% confidence band around y=0
        if cb_f is not None and cb_f > 0.0:
            y_hi_px = to_ly(cb_f)
            y_lo_px = to_ly(-cb_f)
            pdraw.rectangle([0.0, y_hi_px, float(frame.pw_i), y_lo_px], fill=rgba(accent, 0.13))
            _draw_dashed_polyline_pillow(pdraw, [(0.0, y_hi_px), (float(frame.pw_i), y_hi_px)], rgba(accent, 0.45), max(1, int(round(1.0 * s))), "dashed", s)
            _draw_dashed_polyline_pillow(pdraw, [(0.0, y_lo_px), (float(frame.pw_i), y_lo_px)], rgba(accent, 0.45), max(1, int(round(1.0 * s))), "dashed", s)

        # Baseline y = 0
        pdraw.line([(0.0, zy), (float(frame.pw_i), zy)], fill=rgba(frame.ink_hex, 0.35), width=max(1, int(round(1.2 * s))))

        # Subtle lag=0 vertical guide for symmetric correlograms
        if x0 < 0.0 < x1:
            zx = to_lx(0.0)
            _draw_dashed_polyline_pillow(pdraw, [(zx, 0.0), (zx, float(frame.ph_i))], rgba(frame.ink_hex, 0.18), max(1, int(round(1.0 * s))), "dotted", s)

        n_pts = len(xs)
        bar_w = max(2.0 * s, min(12.0 * s, (frame.pw_i / max(1, n_pts)) * 0.58))
        eff_r = mk_r if n_pts <= 45 else max(1.8 * s, mk_r * math.sqrt(45.0 / n_pts))

        for xv, yv, lg in zip(xs, ys, lags):
            px = to_lx(xv)
            py = to_ly(yv)
            is_sig = (cb_f is None) or (abs(yv) > cb_f)
            alpha = 0.96 if is_sig else 0.40
            is_peak = show_peak and peak_lag is not None and lg == int(peak_lag)
            col = "#f59e0b" if is_peak else accent

            if bar_style == "bar":
                top_y, bot_y = (py, zy) if py <= zy else (zy, py)
                pdraw.rectangle([px - bar_w * 0.5, top_y, px + bar_w * 0.5, bot_y], fill=rgba(col, alpha))
            else:
                pdraw.line([(px, zy), (px, py)], fill=rgba(col, alpha), width=max(1, int(round((lw + (0.8 * s if is_peak else 0.0))))))
                r = eff_r * (1.28 if is_peak else 1.0)
                pdraw.ellipse(
                    [px - r, py - r, px + r, py + r],
                    fill=rgba(col, alpha),
                    outline=rgba("#ffffff", 0.95 if is_peak else (0.55 if is_sig else 0.0)),
                    width=max(1, int(round(1.3 * s))) if (is_peak or is_sig) else 0,
                )

        # Peak lag badge
        if show_peak and peak_lag is not None and peak_x is not None and peak_val is not None:
            px = to_lx(float(peak_x))
            py = to_ly(float(peak_val))
            tag = _format_lag_badge(int(peak_lag), float(fs_val) if fs_val is not None else None)
            tb = pdraw.textbbox((0, 0), tag, font=f_peak)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            lx = max(4.0 * s, min(frame.pw_i - tw - 8.0 * s, px - tw * 0.5))
            ly = max(3.0 * s, py - th - 10.0 * s) if float(peak_val) >= 0 else min(frame.ph_i - th - 5.0 * s, py + 8.0 * s)
            pdraw.rounded_rectangle(
                [lx - 4.0 * s, ly - 1.5 * s, lx + tw + 4.0 * s, ly + th + 2.5 * s],
                radius=3.5 * s,
                fill=rgba("#0f172a", 0.85),
                outline=rgba("#f59e0b", 0.85),
                width=max(1, int(round(1.1 * s))),
            )
            pdraw.text((lx, ly), tag, fill=rgba("#fef3c7", 0.98), font=f_peak)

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
        legend_items=[],
        grid_axes="both",
        draw_data=draw_data,
    )


def _render_correlogram_svg(
    cell: Mapping[str, Any],
    cs: Mapping[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    xs = [float(v) for v in (cell.get("x") or ())]
    ys = [float(v) for v in (cell.get("values") or ())]
    lags = [int(v) for v in (cell.get("lags") or ())]
    cb = cell.get("conf_bound")
    cb_f = float(cb) if isinstance(cb, (int, float)) and math.isfinite(cb) else None
    accent = str(cell.get("color") or "") or str(cs["accent"])
    bar_style = str(cell.get("bar_style", "stem")).lower()
    lw = float(cell.get("linewidth", 2.0))
    mk_r = float(cell.get("marker_size", 4.2))
    show_peak = bool(cell.get("show_peak", True))
    peak_lag = cell.get("peak_lag")
    peak_x = cell.get("peak_x")
    peak_val = cell.get("peak_val")
    fs_val = cell.get("fs")

    x0, x1, y0, y1 = compute_correlogram_bounds(cell)
    eps_x, eps_y = (x1 - x0) * 1e-6, (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 6, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 5, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]

    def draw_data(frame: Axis2DSvgFrame) -> list[str]:
        out: list[str] = []
        to_sx, to_sy = frame.to_svg_x, frame.to_svg_y
        zy = to_sy(0.0)

        if cb_f is not None and cb_f > 0.0:
            yh, yl = to_sy(cb_f), to_sy(-cb_f)
            out.append(f'<rect x="{frame.ax_x:.2f}" y="{yh:.2f}" width="{frame.ax_w:.2f}" height="{max(0.0, yl - yh):.2f}" fill="{accent}" fill-opacity="0.13"/>')
            out.append(f'<line x1="{frame.ax_x:.2f}" y1="{yh:.2f}" x2="{frame.ax_x + frame.ax_w:.2f}" y2="{yh:.2f}" stroke="{accent}" stroke-opacity="0.45" stroke-width="1" stroke-dasharray="4,3"/>')
            out.append(f'<line x1="{frame.ax_x:.2f}" y1="{yl:.2f}" x2="{frame.ax_x + frame.ax_w:.2f}" y2="{yl:.2f}" stroke="{accent}" stroke-opacity="0.45" stroke-width="1" stroke-dasharray="4,3"/>')

        out.append(f'<line x1="{frame.ax_x:.2f}" y1="{zy:.2f}" x2="{frame.ax_x + frame.ax_w:.2f}" y2="{zy:.2f}" stroke="{frame.ink_hex}" stroke-opacity="0.35" stroke-width="1.2"/>')

        n_pts = len(xs)
        bar_w = max(2.0, min(12.0, (frame.ax_w / max(1, n_pts)) * 0.58))
        eff_r = mk_r if n_pts <= 45 else max(1.8, mk_r * math.sqrt(45.0 / n_pts))

        for xv, yv, lg in zip(xs, ys, lags):
            px, py = to_sx(xv), to_sy(yv)
            is_sig = (cb_f is None) or (abs(yv) > cb_f)
            alpha = 0.96 if is_sig else 0.40
            is_peak = show_peak and peak_lag is not None and lg == int(peak_lag)
            col = "#f59e0b" if is_peak else accent
            if bar_style == "bar":
                ty, h_b = (py, zy - py) if py <= zy else (zy, py - zy)
                out.append(f'<rect x="{px - bar_w * 0.5:.2f}" y="{ty:.2f}" width="{bar_w:.2f}" height="{max(0.5, h_b):.2f}" fill="{col}" fill-opacity="{alpha:.2f}"/>')
            else:
                out.append(f'<line x1="{px:.2f}" y1="{zy:.2f}" x2="{px:.2f}" y2="{py:.2f}" stroke="{col}" stroke-opacity="{alpha:.2f}" stroke-width="{lw + (0.8 if is_peak else 0.0):.2f}"/>')
                r = eff_r * (1.28 if is_peak else 1.0)
                st_attr = ' stroke="#ffffff" stroke-width="1.2"' if is_peak else ""
                out.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="{r:.2f}" fill="{col}" fill-opacity="{alpha:.2f}"{st_attr}/>')

        if show_peak and peak_lag is not None and peak_x is not None and peak_val is not None:
            px, py = to_sx(float(peak_x)), to_sy(float(peak_val))
            tag = html.escape(_format_lag_badge(int(peak_lag), float(fs_val) if fs_val is not None else None))
            ty = max(frame.ax_y + 11.0, py - 9.0) if float(peak_val) >= 0 else min(frame.ax_y + frame.ax_h - 4.0, py + 15.0)
            out.append(f'<text x="{px:.2f}" y="{ty:.2f}" text-anchor="middle" font-family="{html.escape(frame.cell_font)}" font-size="{9.5 * frame.fscale:.1f}" font-weight="700" fill="#f59e0b">{tag}</text>')
        return out

    return render_axis2d_svg_scaffold(
        cell,
        cs,
        rx,
        ry,
        rw,
        rh,
        clip_prefix="fx_corr_area",
        x_min=x0,
        x_max=x1,
        y_min=y0,
        y_max=y1,
        orient="v",
        x_ticks=x_ticks,
        y_ticks=y_ticks,
        legend_items=[],
        grid_axes="both",
        draw_data=draw_data,
    )


def _render_correlogram_tui(
    cell: Mapping[str, Any],
    inner_w: int,
    interior_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(helpers.get("ansi", True))
    primary_accent = str(cell.get("color") or "") or str(helpers.get("accent_hex", "#38bdf8"))
    cs = cell.get("resolved_style") or {"text": "#f8fafc", "muted": "#94a3b8"}
    rst = "\x1b[0m" if ansi else ""

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    if label:
        hdr = f" {label}"[:inner_w]
        lines.append(f"{_ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}" if ansi else f"{hdr:<{inner_w}}")

    xs = [float(v) for v in (cell.get("x") or ())]
    ys = [float(v) for v in (cell.get("values") or ())]
    if not xs or interior_h - len(lines) < 3:
        while len(lines) < interior_h:
            lines.append(" " * inner_w)
        return lines[:interior_h]

    x0, x1, y0, y1 = compute_correlogram_bounds(cell)
    y_top_s, y_bot_s = format_tick_number(y1), format_tick_number(y0)
    gutter_w = max(5, len(y_top_s) + 1, len(y_bot_s) + 1)
    plot_cols = max(8, inner_w - gutter_w - 2)
    plot_rows = max(2, interior_h - len(lines) - 1)
    canvas = BrailleCanvas(plot_cols, plot_rows)
    pw_sub, ph_sub = plot_cols * 2 - 1, plot_rows * 4 - 1

    def to_bx(xv: float) -> int:
        return max(0, min(pw_sub, int(round(((xv - x0) / max(1e-9, x1 - x0)) * pw_sub))))

    def to_by(yv: float) -> int:
        return max(0, min(ph_sub, int(round((1.0 - (yv - y0) / max(1e-9, y1 - y0)) * ph_sub))))

    zy = to_by(0.0)
    canvas.draw_line(0, zy, pw_sub, zy, cs["muted"])
    for xv, yv in zip(xs, ys):
        bx = to_bx(xv)
        canvas.draw_line(bx, zy, bx, to_by(yv), primary_accent)

    m_seq = _ansi_fg(cs["muted"], ansi)
    b_rows = canvas.render_rows(ansi=ansi)
    for r_idx, br in enumerate(b_rows):
        yl = y_top_s if r_idx == 0 else (y_bot_s if r_idx == len(b_rows) - 1 else "")
        if ansi:
            lines.append(f"{m_seq}{yl:>{gutter_w}} │{rst}{br} ")
        else:
            lines.append(f"{yl:>{gutter_w}} │{br} "[:inner_w].ljust(inner_w))

    x_lo_s, x_hi_s = format_tick_number(x0), format_tick_number(x1)
    gap_sp = max(1, plot_cols - len(x_lo_s) - len(x_hi_s))
    foot = f"{'':>{gutter_w + 2}}{x_lo_s}{' ' * gap_sp}{x_hi_s}"[:inner_w]
    lines.append(f"{m_seq}{foot:<{inner_w}}{rst}" if ansi else f"{foot:<{inner_w}}")
    while len(lines) < interior_h:
        lines.append(" " * inner_w)
    return lines[:interior_h]


def acorr(
    x: Any,
    *,
    maxlags: int | None = None,
    normed: bool = True,
    detrend: str = "mean",
    one_sided: bool = False,
    fs: float | None = None,
    ci: float | bool | None = 0.95,
    show_peak: bool = True,
    bar_style: str = "stem",
    linewidth: float = 2.0,
    marker_size: float = 4.2,
    color: str | None = None,
    xlabel: str = "",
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
) -> Correlogram:
    """Create a standalone Autocorrelation (`acorr`) correlogram chart."""
    return Correlogram(
        x,
        None,
        mode="acorr",
        maxlags=maxlags,
        normed=normed,
        detrend=detrend,
        one_sided=one_sided,
        fs=fs,
        ci=ci,
        show_peak=show_peak,
        bar_style=bar_style,
        linewidth=linewidth,
        marker_size=marker_size,
        color=color,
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


def xcorr(
    x: Any,
    y: Any = None,
    *,
    maxlags: int | None = None,
    normed: bool = True,
    detrend: str = "mean",
    one_sided: bool = False,
    fs: float | None = None,
    ci: float | bool | None = 0.95,
    show_peak: bool = True,
    bar_style: str = "stem",
    linewidth: float = 2.0,
    marker_size: float = 4.2,
    color: str | None = None,
    xlabel: str = "",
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
) -> Correlogram:
    """Create a standalone Cross-Correlation (`xcorr`) correlogram chart between two signals."""
    return Correlogram(
        x,
        y,
        mode="xcorr",
        maxlags=maxlags,
        normed=normed,
        detrend=detrend,
        one_sided=one_sided,
        fs=fs,
        ci=ci,
        show_peak=show_peak,
        bar_style=bar_style,
        linewidth=linewidth,
        marker_size=marker_size,
        color=color,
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


register_chart_renderers("correlogram", pillow=_render_correlogram_pillow, svg=_render_correlogram_svg, tui=_render_correlogram_tui)
