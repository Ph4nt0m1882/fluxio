"""Level-3 `Candlestick` (`Visual` -> `Axis2D` -> `Candlestick`) — Japanese OHLC financial chart with volume, moving averages & translucent `prediction=` forecast."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import html
import math
from typing import Any

from PIL import ImageDraw

from ..theme import MONOSPACE_STACK, resolve_cell_style
from ._common import lighten_hex
from .base import register_chart_renderers
from .braille import _ansi_fg
from .families import Axis2D, compute_axis_ticks, format_tick_number, pick_series_color


def _parse_ohlc_sequence(
    raw: Any,
    *,
    predicted: bool,
    start_idx: int = 0,
) -> list[dict[str, Any]]:
    """Parse list of tuples `(t, o, h, l, c[, v])`, dicts `{t/x, open, high, low, close, volume}`, or dict of arrays."""
    out: list[dict[str, Any]] = []
    if raw is None:
        return out
    if isinstance(raw, Mapping):
        opens = list(raw.get("open", raw.get("o", [])))
        highs = list(raw.get("high", raw.get("h", [])))
        lows = list(raw.get("low", raw.get("l", [])))
        closes = list(raw.get("close", raw.get("c", [])))
        vols = list(raw.get("volume", raw.get("v", [])))
        xs = list(raw.get("x", raw.get("t", raw.get("date", []))))
        n = min(len(opens), len(highs), len(lows), len(closes))
        for i in range(n):
            out.append(
                {
                    "x": str(xs[i]) if i < len(xs) else str(start_idx + i),
                    "o": float(opens[i]),
                    "h": float(highs[i]),
                    "l": float(lows[i]),
                    "c": float(closes[i]),
                    "v": float(vols[i]) if i < len(vols) else None,
                    "predicted": predicted,
                }
            )
        return out

    for i, item in enumerate(raw):
        if isinstance(item, Mapping):
            xv = item.get("x", item.get("t", item.get("date", start_idx + i)))
            o = float(item.get("open", item.get("o", 0.0)))
            h = float(item.get("high", item.get("h", o)))
            l = float(item.get("low", item.get("l", o)))
            c = float(item.get("close", item.get("c", o)))
            v = item.get("volume", item.get("v"))
            out.append(
                {
                    "x": str(xv),
                    "o": o,
                    "h": max(h, o, c),
                    "l": min(l, o, c),
                    "c": c,
                    "v": float(v) if v is not None else None,
                    "predicted": predicted,
                }
            )
        elif isinstance(item, (tuple, list)):
            if len(item) >= 6:
                xv, o, h, l, c, v = item[0], float(item[1]), float(item[2]), float(item[3]), float(item[4]), float(item[5])
            elif len(item) == 5:
                xv, o, h, l, c, v = item[0], float(item[1]), float(item[2]), float(item[3]), float(item[4]), None
            elif len(item) == 4:
                xv, o, h, l, c, v = start_idx + i, float(item[0]), float(item[1]), float(item[2]), float(item[3]), None
            else:
                continue
            out.append(
                {
                    "x": str(xv),
                    "o": o,
                    "h": max(h, o, c),
                    "l": min(l, o, c),
                    "c": c,
                    "v": v,
                    "predicted": predicted,
                }
            )
    return out


class Candlestick(Axis2D):
    """Japanese OHLC financial candlestick chart (`Visual` -> `Axis2D` -> `Candlestick`) with volume bars, moving averages & translucent `prediction=` forecast."""

    kind = "candlestick"

    def __init__(
        self,
        data: Any,
        *,
        prediction: Any = None,
        up_color: str = "#22c55e",
        down_color: str = "#ef4444",
        show_volume: bool = True,
        ma: Sequence[int] | None = None,
        prediction_alpha: float = 0.36,
        prediction_label: str = "Forecast",
        unit: str = "",
        precision: int = 2,
        xlabel: str = "",
        ylabel: str = "",
        grid: bool = True,
        legend: bool | str = True,
        label: str = "",
        color: str | None = None,
        style: Mapping[str, Any] | None = None,
        description: str = "",
        title: str = "",
        subtitle: str = "",
        theme: str = "dark",
        size: tuple[int, int] = (900, 460),
        fps: int = 60,
        toolbar: bool | dict[str, bool] = True,
        row: int = 0,
        col: int = 0,
        row_span: int = 1,
        col_span: int = 1,
    ) -> None:
        super().__init__(
            xlabel=xlabel,
            ylabel=ylabel,
            grid=grid,
            legend=legend,
            label=label,
            color=color,
            style=style,
            description=description,
            title=title,
            subtitle=subtitle,
            theme=theme,
            size=size,
            fps=fps,
            toolbar=toolbar,
            row=row,
            col=col,
            row_span=row_span,
            col_span=col_span,
        )
        self.up_color: str = str(up_color)
        self.down_color: str = str(down_color)
        self.prediction_alpha: float = max(0.15, min(0.8, float(prediction_alpha)))
        self.prediction_label: str = str(prediction_label)
        self.unit: str = str(unit)
        self.precision: int = max(0, min(6, int(precision)))

        hist = _parse_ohlc_sequence(data, predicted=False, start_idx=0)
        pred = _parse_ohlc_sequence(prediction, predicted=True, start_idx=len(hist)) if prediction is not None else []
        self.candles: list[dict[str, Any]] = hist + pred
        self.prediction_start_idx: int | None = len(hist) if pred else None
        has_vol = any(c.get("v") is not None for c in self.candles)
        self.show_volume: bool = bool(show_volume) and has_vol

        # Optional Simple Moving Averages (SMA)
        self.ma_lines: list[dict[str, Any]] = []
        if ma:
            closes = [c["c"] for c in self.candles]
            for m_idx, win_raw in enumerate(ma):
                win = max(2, int(win_raw))
                vals: list[float | None] = []
                for i in range(len(closes)):
                    if i + 1 < win:
                        vals.append(None)
                    else:
                        vals.append(sum(closes[i + 1 - win : i + 1]) / win)
                self.ma_lines.append(
                    {
                        "label": f"MA{win}",
                        "window": win,
                        "color": pick_series_color(None, m_idx, "#38bdf8"),
                        "values": vals,
                    }
                )

    def to_dict(
        self,
        theme_dict: dict[str, Any],
        *,
        t: float = 0.0,
        step_index: int | None = None,
        bake_duration: float | None = None,
        fps: int = 60,
    ) -> dict[str, Any]:
        del t, step_index, bake_duration, fps
        cell_stub = {
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
        }
        resolved = resolve_cell_style(cell_stub, theme_dict)
        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "label": self.label,
            "xlabel": self.xlabel,
            "ylabel": self.ylabel,
            "grid": self.grid,
            "legend": self.legend,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": resolved,
            "description": self.description,
            "dynamic": False,
            "candles": self.candles,
            "ma_lines": self.ma_lines,
            "up_color": self.up_color,
            "down_color": self.down_color,
            "show_volume": self.show_volume,
            "prediction_start_idx": self.prediction_start_idx,
            "prediction_alpha": self.prediction_alpha,
            "prediction_label": self.prediction_label,
            "unit": self.unit,
            "precision": self.precision,
        }


def candlestick(
    data: Any,
    *,
    prediction: Any = None,
    up_color: str = "#22c55e",
    down_color: str = "#ef4444",
    show_volume: bool = True,
    ma: Sequence[int] | None = None,
    prediction_alpha: float = 0.36,
    prediction_label: str = "Forecast",
    unit: str = "",
    precision: int = 2,
    xlabel: str = "",
    ylabel: str = "",
    grid: bool = True,
    legend: bool | str = True,
    label: str = "",
    color: str | None = None,
    style: Mapping[str, Any] | None = None,
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (900, 460),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
    row: int = 0,
    col: int = 0,
    row_span: int = 1,
    col_span: int = 1,
) -> Candlestick:
    """Create a standalone Fluxio `Candlestick` OHLC chart."""
    return Candlestick(
        data,
        prediction=prediction,
        up_color=up_color,
        down_color=down_color,
        show_volume=show_volume,
        ma=ma,
        prediction_alpha=prediction_alpha,
        prediction_label=prediction_label,
        unit=unit,
        precision=precision,
        xlabel=xlabel,
        ylabel=ylabel,
        grid=grid,
        legend=legend,
        label=label,
        color=color,
        style=style,
        description=description,
        title=title,
        subtitle=subtitle,
        theme=theme,
        size=size,
        fps=fps,
        toolbar=toolbar,
        row=row,
        col=col,
        row_span=row_span,
        col_span=col_span,
    )


# ---------------------------------------------------------------------------
# Headless Renderers (Pillow, SVG, Terminal ANSI)
# ---------------------------------------------------------------------------


def _candle_y_bounds(candles: Sequence[Mapping[str, Any]]) -> tuple[float, float]:
    lo = min((float(c["l"]) for c in candles), default=0.0)
    hi = max((float(c["h"]) for c in candles), default=100.0)
    span = max(1e-6, hi - lo)
    return lo - span * 0.08, hi + span * 0.08


def _render_candlestick_pillow(
    tdraw: ImageDraw.ImageDraw,
    cell: dict[str, Any],
    cs: dict[str, Any],
    cw: int,
    ch: int,
    rw: float,
    rh: float,
    fscale: float,
    s: float,
    helpers: dict[str, Any],
) -> None:
    del rw, rh
    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    w, h = float(cw), float(ch)
    is_rev = cs["variant"] == "reverse"
    ink_hex = cs["reverse_ink"] if is_rev else cs["text"]
    muted_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    accent_hex = cs["accent"]

    candles = cell.get("candles") or []
    ma_lines = cell.get("ma_lines") or []
    up_col = str(cell.get("up_color", "#22c55e"))
    dn_col = str(cell.get("down_color", "#ef4444"))
    show_vol = bool(cell.get("show_volume", False))
    pred_idx = cell.get("prediction_start_idx")
    pred_alpha = float(cell.get("prediction_alpha", 0.36))
    pred_lbl = str(cell.get("prediction_label", "Forecast"))

    pad_x = 16.0 * s
    cur_y = 14.0 * s
    title = str(cell.get("label", "")).strip()
    if title:
        f_t = load_font(max(11, int(round(13.5 * fscale * s))), bold=True)
        tdraw.text((pad_x, cur_y), title, fill=rgba(ink_hex if is_rev else accent_hex, 0.96), font=f_t)
        cur_y += 22.0 * fscale * s

    if not candles:
        return

    y0, y1 = _candle_y_bounds(candles)
    f_tick = load_font(max(8, int(round(10.0 * fscale * s))), mono=True)
    f_tag = load_font(max(8, int(round(9.5 * fscale * s))), bold=True)

    y_ticks = compute_axis_ticks(y0, y1, 5)
    max_yt = max((tdraw.textbbox((0, 0), format_tick_number(yt), font=f_tick)[2] for yt in y_ticks), default=34)
    ax_x = pad_x + max_yt + 12.0 * s
    ax_r = w - pad_x
    ax_w = max(40.0 * s, ax_r - ax_x)
    ax_y = cur_y + 8.0 * s
    ax_b = h - 26.0 * s
    vol_h = (ax_b - ax_y) * 0.22 if show_vol else 0.0
    price_b = ax_b - vol_h - (6.0 * s if show_vol else 0.0)
    price_h = max(30.0 * s, price_b - ax_y)

    n = len(candles)
    step_x = ax_w / max(1, n)
    body_w = max(2.5 * s, min(22.0 * s, step_x * 0.62))

    def cx_of(i: int) -> float:
        return ax_x + (i + 0.5) * step_x

    def py_of(v: float) -> float:
        return price_b - ((v - y0) / max(1e-12, y1 - y0)) * price_h

    if pred_idx is not None and 0 < int(pred_idx) < n:
        px_f = ax_x + int(pred_idx) * step_x
        tdraw.rectangle([px_f, ax_y, ax_r, ax_b], fill=rgba(accent_hex, 0.05))

    if cell.get("grid", True):
        for yt in y_ticks:
            py = py_of(yt)
            if ax_y <= py <= price_b:
                tdraw.line([(ax_x, py), (ax_r, py)], fill=rgba(muted_hex, 0.14), width=max(1, int(round(1 * s))))

    # Optional volume bars
    if show_vol:
        max_v = max((float(c["v"]) for c in candles if c.get("v") is not None), default=1.0) or 1.0
        for i, c in enumerate(candles):
            vv = c.get("v")
            if vv is None:
                continue
            col = up_col if float(c["c"]) >= float(c["o"]) else dn_col
            op = pred_alpha * 0.65 if c.get("predicted") else 0.34
            vh = (float(vv) / max_v) * vol_h
            cx = cx_of(i)
            tdraw.rectangle([cx - body_w * 0.45, ax_b - vh, cx + body_w * 0.45, ax_b], fill=rgba(col, op))

    # Candles
    for i, c in enumerate(candles):
        cx = cx_of(i)
        o, hi, lo, cl = float(c["o"]), float(c["h"]), float(c["l"]), float(c["c"])
        is_up = cl >= o
        col = up_col if is_up else dn_col
        is_pred = bool(c.get("predicted", False))
        op = pred_alpha if is_pred else 0.94

        tdraw.line([(cx, py_of(hi)), (cx, py_of(lo))], fill=rgba(col, op), width=max(1, int(round(1.5 * s))))
        by0 = min(py_of(o), py_of(cl))
        by1 = max(py_of(o), py_of(cl))
        if by1 - by0 < 1.5 * s:
            by1 = by0 + 1.5 * s
        tdraw.rounded_rectangle(
            [cx - body_w * 0.5, by0, cx + body_w * 0.5, by1],
            radius=min(2.5 * s, body_w * 0.2),
            fill=rgba(col, op),
            outline=rgba(lighten_hex(col, 0.25), 0.78 if is_pred else 0.96),
            width=max(1, int(round(1.0 * s))),
        )

    # Moving average overlays
    for ma_obj in ma_lines:
        pts: list[tuple[float, float]] = []
        for i, mv in enumerate(ma_obj.get("values") or []):
            if mv is not None:
                pts.append((cx_of(i), py_of(float(mv))))
        if len(pts) >= 2:
            tdraw.line(pts, fill=rgba(str(ma_obj["color"]), 0.9), width=max(1, int(round(1.8 * s))))

    if pred_idx is not None and 0 < int(pred_idx) < n:
        px_f = ax_x + int(pred_idx) * step_x
        dy = ax_y
        while dy < ax_b:
            tdraw.line([(px_f, dy), (px_f, min(ax_b, dy + 5 * s))], fill=rgba(accent_hex, 0.85), width=max(1, int(round(1.5 * s))))
            dy += 9 * s
        tb = tdraw.textbbox((0, 0), pred_lbl, font=f_tag)
        bw = (tb[2] - tb[0]) + 10 * s
        bh = (tb[3] - tb[1]) + 6 * s
        bx = min(ax_r - bw - 2 * s, px_f + 4 * s)
        tdraw.rounded_rectangle([bx, ax_y + 2 * s, bx + bw, ax_y + 2 * s + bh], radius=4 * s, fill=rgba("#0f172a", 0.88), outline=rgba(accent_hex, 0.75))
        tdraw.text((bx + bw * 0.5, ax_y + 2 * s + bh * 0.5), pred_lbl, fill=rgba(accent_hex, 0.98), font=f_tag, anchor="mm")

    tdraw.line([(ax_x, ax_y), (ax_x, ax_b), (ax_r, ax_b)], fill=rgba(muted_hex, 0.34), width=max(1, int(round(1 * s))))
    for yt in y_ticks:
        py = py_of(yt)
        if ax_y <= py <= price_b:
            tdraw.text((ax_x - 6 * s, py), format_tick_number(yt), fill=rgba(muted_hex, 0.85), font=f_tick, anchor="rm")
    stride = max(1, int(n / max(2, ax_w / (44 * s))))
    for i in range(0, n, stride):
        tdraw.text((cx_of(i), ax_b + 6 * s), str(candles[i]["x"]), fill=rgba(muted_hex, 0.84), font=f_tick, anchor="ma")


def _render_candlestick_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    is_rev = cs["variant"] == "reverse"
    ink = cs["reverse_ink"] if is_rev else cs["text"]
    muted = cs["reverse_ink"] if is_rev else cs["muted"]
    accent = cs["accent"]
    fscale = float(cs.get("font_scale", 1.0))
    font_fam = cs["font"]
    candles = cell.get("candles") or []
    up_col = str(cell.get("up_color", "#22c55e"))
    dn_col = str(cell.get("down_color", "#ef4444"))
    pred_idx = cell.get("prediction_start_idx")
    pred_alpha = float(cell.get("prediction_alpha", 0.36))

    parts: list[str] = []
    pad_x = 16.0
    cur_y = ry + 14.0
    title = str(cell.get("label", "")).strip()
    if title:
        parts.append(
            f'<text x="{rx + pad_x:.1f}" y="{cur_y + 12:.1f}" fill="{ink if is_rev else accent}" '
            f'font-family="{html.escape(font_fam)}" font-size="{13.5 * fscale:.1f}" font-weight="700">{html.escape(title)}</text>'
        )
        cur_y += 24.0 * fscale

    if not candles:
        return parts

    y0, y1 = _candle_y_bounds(candles)
    ax_x = rx + pad_x + 42.0
    ax_r = rx + rw - pad_x
    ax_w = max(40.0, ax_r - ax_x)
    ax_y = cur_y + 8.0
    ax_b = ry + rh - 24.0
    ax_h = max(30.0, ax_b - ax_y)
    step_x = ax_w / max(1, len(candles))
    bw = max(2.5, min(20.0, step_x * 0.62))
    py_of = lambda v: ax_b - ((v - y0) / max(1e-12, y1 - y0)) * ax_h

    for i, c in enumerate(candles):
        cx = ax_x + (i + 0.5) * step_x
        o, hi, lo, cl = float(c["o"]), float(c["h"]), float(c["l"]), float(c["c"])
        col = up_col if cl >= o else dn_col
        is_pred = bool(c.get("predicted", False))
        op = pred_alpha if is_pred else 0.94
        dash = ' stroke-dasharray="3 2"' if is_pred else ""
        parts.append(f'<line x1="{cx:.1f}" y1="{py_of(hi):.1f}" x2="{cx:.1f}" y2="{py_of(lo):.1f}" stroke="{col}" stroke-opacity="{op:.2f}" stroke-width="1.5"/>')
        by0, by1 = min(py_of(o), py_of(cl)), max(py_of(o), py_of(cl))
        parts.append(
            f'<rect x="{cx - bw * 0.5:.1f}" y="{by0:.1f}" width="{bw:.1f}" height="{max(1.5, by1 - by0):.1f}" rx="2" '
            f'fill="{col}" fill-opacity="{op:.2f}" stroke="{col}" stroke-opacity="0.85"{dash}/>'
        )

    if pred_idx is not None and 0 < int(pred_idx) < len(candles):
        px_f = ax_x + int(pred_idx) * step_x
        parts.append(f'<line x1="{px_f:.1f}" y1="{ax_y:.1f}" x2="{px_f:.1f}" y2="{ax_b:.1f}" stroke="{accent}" stroke-width="1.5" stroke-dasharray="5 4"/>')
    parts.append(f'<line x1="{ax_x:.1f}" y1="{ax_b:.1f}" x2="{ax_r:.1f}" y2="{ax_b:.1f}" stroke="{muted}" stroke-opacity="0.34"/>')
    return parts


def _render_candlestick_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    del helpers
    ansi = bool(colors.get("reset"))
    rst = colors.get("reset", "")
    out: list[str] = []
    title = str(cell.get("label", "")).strip()
    if title:
        out.append(_ansi_fg("#38bdf8", ansi, bold=True) + title[:inner_w] + rst)
    candles = cell.get("candles") or []
    if not candles:
        while len(out) < inner_h:
            out.append("")
        return out[:inner_h]
    up_col = str(cell.get("up_color", "#22c55e"))
    dn_col = str(cell.get("down_color", "#ef4444"))
    y0, y1 = _candle_y_bounds(candles)
    rows_h = max(3, inner_h - len(out))
    n = min(len(candles), max(4, (inner_w - 2) // 2))
    grid_ch = [[" "] * (n * 2) for _ in range(rows_h)]
    grid_col = [[""] * (n * 2) for _ in range(rows_h)]
    for i in range(n):
        c = candles[i]
        o, hi, lo, cl = float(c["o"]), float(c["h"]), float(c["l"]), float(c["c"])
        col = up_col if cl >= o else dn_col
        r_hi = max(0, min(rows_h - 1, int(round(((y1 - hi) / max(1e-9, y1 - y0)) * (rows_h - 1)))))
        r_lo = max(0, min(rows_h - 1, int(round(((y1 - lo) / max(1e-9, y1 - y0)) * (rows_h - 1)))))
        r_b0 = max(0, min(rows_h - 1, int(round(((y1 - max(o, cl)) / max(1e-9, y1 - y0)) * (rows_h - 1)))))
        r_b1 = max(0, min(rows_h - 1, int(round(((y1 - min(o, cl)) / max(1e-9, y1 - y0)) * (rows_h - 1)))))
        for rr in range(r_hi, r_lo + 1):
            grid_ch[rr][i * 2] = "│"
            grid_col[rr][i * 2] = col
        for rr in range(r_b0, r_b1 + 1):
            grid_ch[rr][i * 2] = "▒" if c.get("predicted") else "█"
            grid_col[rr][i * 2] = col
    for rr in range(rows_h):
        line = "".join((_ansi_fg(grid_col[rr][cc], ansi) + grid_ch[rr][cc] + rst) if grid_col[rr][cc] else " " for cc in range(n * 2))
        out.append(line)
    while len(out) < inner_h:
        out.append("")
    return out[:inner_h]


register_chart_renderers(
    "candlestick",
    pillow=_render_candlestick_pillow,
    svg=_render_candlestick_svg,
    tui=_render_candlestick_tui,
)
