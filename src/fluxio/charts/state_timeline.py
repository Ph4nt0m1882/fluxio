"""Level-3 `StateTimeline` (`Visual` -> `Axis2D` -> `StateTimeline`) — continuous state transitions with translucent `prediction=` forecast."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import html
import math
from typing import Any

from PIL import ImageDraw

from ..icon import Icon, draw_icon_on_pillow, render_icon_svg_markup
from ..theme import MONOSPACE_STACK, resolve_cell_style
from ._common import lighten_hex
from .base import register_chart_renderers
from .braille import _ansi_fg
from .families import Axis2D, compute_axis_ticks, format_tick_number, pick_series_color

_SEMANTIC_STATE_COLORS: dict[str, str] = {
    "ok": "#22c55e",
    "up": "#22c55e",
    "online": "#22c55e",
    "healthy": "#22c55e",
    "running": "#22c55e",
    "active": "#22c55e",
    "pass": "#22c55e",
    "warn": "#f59e0b",
    "warning": "#f59e0b",
    "degraded": "#f59e0b",
    "slow": "#f59e0b",
    "idle": "#38bdf8",
    "wait": "#38bdf8",
    "standby": "#38bdf8",
    "err": "#ef4444",
    "error": "#ef4444",
    "down": "#ef4444",
    "fail": "#ef4444",
    "failed": "#ef4444",
    "critical": "#ef4444",
    "offline": "#ef4444",
    "maint": "#a855f7",
    "maintenance": "#a855f7",
    "unknown": "#64748b",
    "off": "#64748b",
}


def resolve_state_color(
    state: str,
    custom_colors: Mapping[str, str] | None,
    seen_states: dict[str, str],
) -> str:
    if custom_colors and state in custom_colors:
        return str(custom_colors[state])
    if state in seen_states:
        return seen_states[state]
    low = state.strip().lower()
    if low in _SEMANTIC_STATE_COLORS:
        col = _SEMANTIC_STATE_COLORS[low]
    else:
        col = pick_series_color(None, len(seen_states), "#38bdf8")
    seen_states[state] = col
    return col


def _parse_state_segments(
    raw_segs: Any,
    *,
    predicted: bool,
    custom_colors: Mapping[str, str] | None,
    seen_states: dict[str, str],
    default_start: float = 0.0,
) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not isinstance(raw_segs, Sequence) or isinstance(raw_segs, (str, bytes)):
        return out
    cursor = default_start
    for item in raw_segs:
        if isinstance(item, Mapping):
            t0 = float(item.get("start", cursor))
            if "end" in item:
                t1 = float(item["end"])
            elif "duration" in item:
                t1 = t0 + float(item["duration"])
            else:
                t1 = t0 + 1.0
            state = str(item.get("state", item.get("label", "OK")))
            col = str(item["color"]) if item.get("color") else resolve_state_color(state, custom_colors, seen_states)
        elif isinstance(item, (tuple, list)) and len(item) >= 3:
            t0, t1 = float(item[0]), float(item[1])
            state = str(item[2])
            col = str(item[3]) if len(item) >= 4 and item[3] else resolve_state_color(state, custom_colors, seen_states)
        elif isinstance(item, (tuple, list)) and len(item) == 2:
            t0 = cursor
            t1 = cursor + float(item[0])
            state = str(item[1])
            col = resolve_state_color(state, custom_colors, seen_states)
        else:
            continue
        if t1 < t0:
            t0, t1 = t1, t0
        if t1 - t0 <= 1e-12:
            continue
        cursor = t1
        out.append(
            {
                "start": t0,
                "end": t1,
                "state": state,
                "color": col,
                "predicted": predicted,
            }
        )
    return out


class StateTimeline(Axis2D):
    """Continuous state-transition timeline (`Visual` -> `Axis2D` -> `StateTimeline`) with translucent `prediction=` forecast."""

    kind = "state_timeline"

    def __init__(
        self,
        data: Mapping[str, Sequence[Any]] | Sequence[Any],
        *,
        prediction: Mapping[str, Sequence[Any]] | Sequence[Any] | None = None,
        colors: Mapping[str, str] | None = None,
        icons: Sequence[Icon | str | None] | Mapping[str, Icon | str | None] | None = None,
        show_labels: bool = True,
        row_height: float = 0.72,
        bar_radius: float = 5.0,
        prediction_alpha: float = 0.38,
        prediction_label: str = "Forecast",
        unit: str = "",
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
        size: tuple[int, int] = (880, 420),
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
        self.custom_colors: dict[str, str] = {str(k): str(v) for k, v in (colors or {}).items()}
        self.show_labels: bool = bool(show_labels)
        self.row_height: float = max(0.3, min(0.95, float(row_height)))
        self.bar_radius: float = max(0.0, float(bar_radius))
        self.prediction_alpha: float = max(0.15, min(0.8, float(prediction_alpha)))
        self.prediction_label: str = str(prediction_label)
        self.unit: str = str(unit)

        self._icon_specs: dict[str, dict[str, Any]] = {}
        icon_by_lane: dict[str, str] = {}
        icon_list: list[str | None] = []
        if isinstance(icons, Mapping):
            for k, ic in icons.items():
                if isinstance(ic, Icon):
                    d = ic.to_dict()
                    self._icon_specs[str(d["id"])] = d
                    icon_by_lane[str(k)] = str(d["id"])
        elif icons is not None:
            for ic in icons:
                if isinstance(ic, Icon):
                    d = ic.to_dict()
                    self._icon_specs[str(d["id"])] = d
                    icon_list.append(str(d["id"]))
                else:
                    icon_list.append(None)

        # Normalize data + optional prediction
        seen_states: dict[str, str] = dict(self.custom_colors)
        data_map: dict[str, Sequence[Any]] = (
            {str(k): v for k, v in data.items()}
            if isinstance(data, Mapping)
            else {"State": data}
        )
        pred_map: dict[str, Sequence[Any]] = {}
        if prediction is not None:
            pred_map = (
                {str(k): v for k, v in prediction.items()}
                if isinstance(prediction, Mapping)
                else {next(iter(data_map.keys()), "State"): prediction}
            )

        all_lane_names = list(data_map.keys())
        for pk in pred_map.keys():
            if pk not in all_lane_names:
                all_lane_names.append(pk)

        self.lanes: list[dict[str, Any]] = []
        hist_max_t: float | None = None
        pred_min_t: float | None = None

        for idx, lname in enumerate(all_lane_names):
            h_segs = _parse_state_segments(
                data_map.get(lname, []),
                predicted=False,
                custom_colors=self.custom_colors,
                seen_states=seen_states,
            )
            lane_end = max((s["end"] for s in h_segs), default=0.0)
            if h_segs:
                hist_max_t = lane_end if hist_max_t is None else max(hist_max_t, lane_end)
            p_segs = _parse_state_segments(
                pred_map.get(lname, []),
                predicted=True,
                custom_colors=self.custom_colors,
                seen_states=seen_states,
                default_start=lane_end,
            )
            if p_segs:
                p0 = min(s["start"] for s in p_segs)
                pred_min_t = p0 if pred_min_t is None else min(pred_min_t, p0)

            ic_id = icon_by_lane.get(lname)
            if ic_id is None and idx < len(icon_list):
                ic_id = icon_list[idx]

            self.lanes.append(
                {
                    "id": f"lane_{idx}",
                    "label": lname,
                    "icon_id": ic_id,
                    "segments": h_segs + p_segs,
                }
            )

        self.prediction_start: float | None = (
            pred_min_t if pred_min_t is not None else (hist_max_t if pred_map else None)
        )
        # Preserve legend order of states actually present
        state_legend: list[dict[str, str]] = []
        seen_leg: set[str] = set()
        for ln in self.lanes:
            for seg in ln["segments"]:
                st = seg["state"]
                if st not in seen_leg:
                    seen_leg.add(st)
                    state_legend.append({"label": st, "color": seg["color"]})
        self.state_legend = state_legend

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
            "lanes": self.lanes,
            "state_legend": self.state_legend,
            "prediction_start": self.prediction_start,
            "prediction_alpha": self.prediction_alpha,
            "prediction_label": self.prediction_label,
            "show_labels": self.show_labels,
            "row_height": self.row_height,
            "bar_radius": self.bar_radius,
            "unit": self.unit,
            "icons": dict(self._icon_specs),
        }


def state_timeline(
    data: Mapping[str, Sequence[Any]] | Sequence[Any],
    *,
    prediction: Mapping[str, Sequence[Any]] | Sequence[Any] | None = None,
    colors: Mapping[str, str] | None = None,
    icons: Sequence[Icon | str | None] | Mapping[str, Icon | str | None] | None = None,
    show_labels: bool = True,
    row_height: float = 0.72,
    bar_radius: float = 5.0,
    prediction_alpha: float = 0.38,
    prediction_label: str = "Forecast",
    unit: str = "",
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
    size: tuple[int, int] = (880, 420),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
    row: int = 0,
    col: int = 0,
    row_span: int = 1,
    col_span: int = 1,
) -> StateTimeline:
    """Create a standalone Fluxio `StateTimeline` visual."""
    return StateTimeline(
        data,
        prediction=prediction,
        colors=colors,
        icons=icons,
        show_labels=show_labels,
        row_height=row_height,
        bar_radius=bar_radius,
        prediction_alpha=prediction_alpha,
        prediction_label=prediction_label,
        unit=unit,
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


def _timeline_x_bounds(cell: Mapping[str, Any]) -> tuple[float, float]:
    lo, hi = math.inf, -math.inf
    for ln in cell.get("lanes") or []:
        for seg in ln.get("segments") or []:
            lo = min(lo, float(seg["start"]))
            hi = max(hi, float(seg["end"]))
    if not math.isfinite(lo) or not math.isfinite(hi) or hi <= lo:
        return 0.0, 10.0
    return lo, hi


def _render_state_timeline_pillow(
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
    base_img = tdraw._image  # type: ignore[attr-defined]
    w, h = float(cw), float(ch)
    is_rev = cs["variant"] == "reverse"
    ink_hex = cs["reverse_ink"] if is_rev else cs["text"]
    muted_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    accent_hex = cs["accent"]

    lanes = cell.get("lanes") or []
    leg = cell.get("state_legend") or []
    icons_map = cell.get("icons") or {}
    pred_start = cell.get("prediction_start")
    pred_alpha = float(cell.get("prediction_alpha", 0.38))
    pred_lbl = str(cell.get("prediction_label", "Forecast"))
    show_lbl = bool(cell.get("show_labels", True))
    row_hf = float(cell.get("row_height", 0.72))
    rad = float(cell.get("bar_radius", 5.0)) * s

    pad_x = 16.0 * s
    cur_y = 14.0 * s
    title = str(cell.get("label", "")).strip()
    if title:
        f_t = load_font(max(11, int(round(13.5 * fscale * s))), bold=True)
        tdraw.text((pad_x, cur_y), title, fill=rgba(ink_hex if is_rev else accent_hex, 0.96), font=f_t)
        cur_y += 22.0 * fscale * s

    if leg and cell.get("legend") != "none":
        f_leg = load_font(max(8, int(round(10.0 * fscale * s))), bold=True)
        lx = pad_x
        for item in leg:
            col = str(item["color"])
            lbl = str(item["label"])
            tdraw.rounded_rectangle([lx, cur_y + 2 * s, lx + 10 * s, cur_y + 11 * s], radius=2.5 * s, fill=rgba(col, 0.95))
            tdraw.text((lx + 14 * s, cur_y + 6.5 * s), lbl, fill=rgba(ink_hex, 0.88), font=f_leg, anchor="lm")
            tb = tdraw.textbbox((0, 0), lbl, font=f_leg)
            lx += (tb[2] - tb[0]) + 26 * s
        cur_y += 20.0 * fscale * s

    if not lanes:
        return

    x0, x1 = _timeline_x_bounds(cell)
    has_ic = any(bool(ln.get("icon_id") and icons_map.get(ln["icon_id"])) for ln in lanes)
    f_lane = load_font(max(9, int(round(11.0 * fscale * s))), bold=True)
    f_seg = load_font(max(8, int(round(9.8 * fscale * s))), bold=True)
    f_tick = load_font(max(8, int(round(10.0 * fscale * s))))

    max_lbl = max((tdraw.textbbox((0, 0), str(ln["label"]), font=f_lane)[2] for ln in lanes), default=40)
    left_m = min(w * 0.30, max(54.0 * s, max_lbl + (32.0 if has_ic else 18.0) * s))
    ax_x = pad_x + left_m
    ax_r = w - pad_x
    ax_w = max(40.0 * s, ax_r - ax_x)
    ax_y = cur_y + 6.0 * s
    ax_b = h - (36.0 if cell.get("xlabel") else 24.0) * s
    ax_h = max(30.0 * s, ax_b - ax_y)

    def to_px(xv: float) -> float:
        return ax_x + ((xv - x0) / max(1e-12, x1 - x0)) * ax_w

    # Subtle forecast backdrop tint
    if pred_start is not None and x0 < float(pred_start) < x1:
        px_f = to_px(float(pred_start))
        tdraw.rectangle([px_f, ax_y, ax_r, ax_b], fill=rgba(accent_hex, 0.05))

    x_ticks = compute_axis_ticks(x0, x1, 6)
    if cell.get("grid", True):
        for xt in x_ticks:
            px = to_px(xt)
            tdraw.line([(px, ax_y), (px, ax_b)], fill=rgba(muted_hex, 0.14), width=max(1, int(round(1 * s))))

    n_lanes = len(lanes)
    slot_h = ax_h / max(1, n_lanes)
    bar_h = max(10.0 * s, slot_h * row_hf)

    for idx, ln in enumerate(lanes):
        cy = ax_y + (idx + 0.5) * slot_h
        by0 = cy - bar_h * 0.5
        by1 = cy + bar_h * 0.5
        if ln.get("icon_id") and icons_map.get(ln["icon_id"]) and base_img is not None:
            draw_icon_on_pillow(base_img, icons_map[ln["icon_id"]], pad_x + 9 * s, cy, 7.2 * fscale * s, accent_hex)
        tdraw.text((ax_x - 8 * s, cy), str(ln["label"]), fill=rgba(ink_hex, 0.92), font=f_lane, anchor="rm")

        for seg in ln.get("segments") or []:
            sx0 = to_px(float(seg["start"]))
            sx1 = to_px(float(seg["end"]))
            sw = sx1 - sx0
            if sw < 1.5 * s:
                continue
            col = str(seg["color"])
            is_pred = bool(seg.get("predicted", False))
            op = pred_alpha if is_pred else 0.90
            tdraw.rounded_rectangle(
                [sx0 + 0.5 * s, by0, sx1 - 0.5 * s, by1],
                radius=min(rad, sw * 0.35, bar_h * 0.35),
                fill=rgba(col, op),
                outline=rgba(lighten_hex(col, 0.25), 0.72 if is_pred else 0.45),
                width=max(1, int(round(1.1 * s))),
            )
            if show_lbl and sw > 28 * s:
                tdraw.text(
                    (sx0 + sw * 0.5, cy),
                    str(seg["state"]),
                    fill=rgba("#ffffff", 0.85 if is_pred else 0.96),
                    font=f_seg,
                    anchor="mm",
                )

    # Vertical Forecast divider line
    if pred_start is not None and x0 <= float(pred_start) <= x1:
        px_f = to_px(float(pred_start))
        dash_y = ax_y
        while dash_y < ax_b:
            tdraw.line([(px_f, dash_y), (px_f, min(ax_b, dash_y + 5 * s))], fill=rgba(accent_hex, 0.85), width=max(1, int(round(1.5 * s))))
            dash_y += 9 * s
        tb = tdraw.textbbox((0, 0), pred_lbl, font=f_seg)
        bw = (tb[2] - tb[0]) + 10 * s
        bh = (tb[3] - tb[1]) + 6 * s
        bx = min(ax_r - bw - 2 * s, px_f + 4 * s)
        tdraw.rounded_rectangle([bx, ax_y + 2 * s, bx + bw, ax_y + 2 * s + bh], radius=4 * s, fill=rgba("#0f172a", 0.85), outline=rgba(accent_hex, 0.75))
        tdraw.text((bx + bw * 0.5, ax_y + 2 * s + bh * 0.5), pred_lbl, fill=rgba(accent_hex, 0.98), font=f_seg, anchor="mm")

    tdraw.line([(ax_x, ax_b), (ax_r, ax_b)], fill=rgba(muted_hex, 0.32), width=max(1, int(round(1 * s))))
    for xt in x_ticks:
        tdraw.text((to_px(xt), ax_b + 6 * s), format_tick_number(xt), fill=rgba(muted_hex, 0.85), font=f_tick, anchor="ma")


def _render_state_timeline_svg(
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
    lanes = cell.get("lanes") or []
    icons_map = cell.get("icons") or {}
    pred_start = cell.get("prediction_start")
    pred_alpha = float(cell.get("prediction_alpha", 0.38))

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

    if not lanes:
        return parts

    x0, x1 = _timeline_x_bounds(cell)
    ax_x = rx + pad_x + 74.0
    ax_r = rx + rw - pad_x
    ax_w = max(40.0, ax_r - ax_x)
    ax_y = cur_y + 8.0
    ax_b = ry + rh - 26.0
    ax_h = max(30.0, ax_b - ax_y)
    to_px = lambda xv: ax_x + ((xv - x0) / max(1e-12, x1 - x0)) * ax_w

    slot_h = ax_h / max(1, len(lanes))
    bar_h = max(10.0, slot_h * float(cell.get("row_height", 0.72)))
    for idx, ln in enumerate(lanes):
        cy = ax_y + (idx + 0.5) * slot_h
        if ln.get("icon_id") and icons_map.get(ln["icon_id"]):
            parts.append(render_icon_svg_markup(icons_map[ln["icon_id"]], rx + pad_x + 9.0, cy, 7.2 * fscale, accent))
        parts.append(
            f'<text x="{ax_x - 8:.1f}" y="{cy + 4:.1f}" text-anchor="end" fill="{ink}" '
            f'font-family="{html.escape(font_fam)}" font-size="{11 * fscale:.1f}" font-weight="700">{html.escape(str(ln["label"]))}</text>'
        )
        for seg in ln.get("segments") or []:
            sx0, sx1 = to_px(float(seg["start"])), to_px(float(seg["end"]))
            sw = max(1.0, sx1 - sx0)
            col = str(seg["color"])
            is_pred = bool(seg.get("predicted", False))
            op = pred_alpha if is_pred else 0.90
            dash = ' stroke-dasharray="4 3"' if is_pred else ""
            parts.append(
                f'<rect x="{sx0:.1f}" y="{cy - bar_h * 0.5:.1f}" width="{sw:.1f}" height="{bar_h:.1f}" rx="4" '
                f'fill="{col}" fill-opacity="{op:.2f}" stroke="{col}" stroke-opacity="0.7"{dash}/>'
            )

    if pred_start is not None and x0 <= float(pred_start) <= x1:
        px_f = to_px(float(pred_start))
        parts.append(f'<line x1="{px_f:.1f}" y1="{ax_y:.1f}" x2="{px_f:.1f}" y2="{ax_b:.1f}" stroke="{accent}" stroke-width="1.5" stroke-dasharray="5 4"/>')
    parts.append(f'<line x1="{ax_x:.1f}" y1="{ax_b:.1f}" x2="{ax_r:.1f}" y2="{ax_b:.1f}" stroke="{muted}" stroke-opacity="0.32"/>')
    return parts


def _render_state_timeline_tui(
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
    lanes = cell.get("lanes") or []
    x0, x1 = _timeline_x_bounds(cell)
    lbl_w = min(12, max((len(str(ln["label"])) for ln in lanes), default=5))
    bar_w = max(10, inner_w - lbl_w - 3)
    for ln in lanes[: max(1, inner_h - len(out))]:
        chars = [" "] * bar_w
        cols = ["#475569"] * bar_w
        for seg in ln.get("segments") or []:
            c0 = max(0, min(bar_w - 1, int(round(((float(seg["start"]) - x0) / max(1e-9, x1 - x0)) * (bar_w - 1)))))
            c1 = max(c0, min(bar_w - 1, int(round(((float(seg["end"]) - x0) / max(1e-9, x1 - x0)) * (bar_w - 1)))))
            ch = "▒" if seg.get("predicted") else "█"
            for ci in range(c0, c1 + 1):
                chars[ci] = ch
                cols[ci] = str(seg["color"])
        row_s = "".join(_ansi_fg(cols[i], ansi) + chars[i] for i in range(bar_w)) + rst
        out.append(f"{str(ln['label'])[:lbl_w].rjust(lbl_w)} │ {row_s}")
    while len(out) < inner_h:
        out.append("")
    return out[:inner_h]


register_chart_renderers(
    "state_timeline",
    pillow=_render_state_timeline_pillow,
    svg=_render_state_timeline_svg,
    tui=_render_state_timeline_tui,
)
