"""Shared composition scaffolds for 2D Cartesian (`Axis2D`) Pillow, SVG, and TUI renderers."""

from __future__ import annotations

import html
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageDraw

from ..theme import MONOSPACE_STACK
from ..threshold import (
    render_thresholds_pillow_fills,
    render_thresholds_pillow_overlays,
    render_thresholds_svg_fills,
    render_thresholds_svg_overlays,
)
from .families import format_tick_number, normalize_legend_pos
from .plot import _draw_dashed_polyline_pillow, _pack_legend_rows, _truncate_text_pillow


@dataclass
class Axis2DPillowFrame:
    """Computed Pillow coordinate space and styling context passed to an `Axis2D` draw callback."""

    tdraw: ImageDraw.ImageDraw
    plot_layer: Image.Image
    pdraw: ImageDraw.ImageDraw
    cell: Mapping[str, Any]
    cs: Mapping[str, Any]
    cw_i: int
    ch_i: int
    rw: float
    rh: float
    ax_x: float
    ax_y: float
    ax_w: float
    ax_h: float
    pw_i: int
    ph_i: int
    fscale: float
    r_scale: float
    s: float
    is_rev: bool
    is_mono: bool
    ink_hex: str
    ink_op: float
    txt_hex: str
    txt_op: float
    f_hdr: Any
    f_leg: Any
    f_tick: Any
    f_axis: Any
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    to_local_x: Callable[[float], float]
    to_local_y: Callable[[float], float]
    to_abs_x: Callable[[float], float]
    to_abs_y: Callable[[float], float]


@dataclass
class Axis2DSvgFrame:
    """Computed SVG coordinate space and styling context passed to an `Axis2D` SVG callback."""

    cell: Mapping[str, Any]
    cs: Mapping[str, Any]
    rx: float
    ry: float
    rw: float
    rh: float
    ax_x: float
    ax_y: float
    ax_w: float
    ax_h: float
    fscale: float
    r_scale: float
    is_rev: bool
    is_mono: bool
    cell_font: str
    ink_hex: str
    ink_op: float
    txt_hex: str
    txt_op: float
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    to_svg_x: Callable[[float], float]
    to_svg_y: Callable[[float], float]


def _draw_legend_rows_pillow(
    tdraw: ImageDraw.ImageDraw,
    leg_rows: Sequence[Sequence[tuple[str, str, str, float]]],
    cw_i: int,
    y0: float,
    leg_row_h: float,
    f_leg: Any,
    fscale: float,
    s: float,
    txt_hex: str,
    txt_op: float,
    rgba: Callable[[str, float], tuple[int, int, int, int]],
    draw_dashed_fn: Callable[..., None],
) -> None:
    if not leg_rows:
        return
    item_gap = 16.0 * fscale * s
    sw_w = 13.0 * fscale * s
    sw_gap = 5.0 * fscale * s
    for r_idx, row in enumerate(leg_rows):
        row_w = sum(it[3] for it in row) + max(0, len(row) - 1) * item_gap
        cur_x = (cw_i - row_w) * 0.5
        cy = y0 + r_idx * leg_row_h + leg_row_h * 0.45
        for lbl, col_hex, ls, it_w in row:
            ls_norm = str(ls or "solid")
            if ls_norm == "dot":
                r_dot = max(2.2 * s, 3.2 * fscale * s)
                tdraw.ellipse(
                    [cur_x + sw_w * 0.5 - r_dot, cy - r_dot, cur_x + sw_w * 0.5 + r_dot, cy + r_dot],
                    fill=rgba(col_hex, 0.95),
                )
            elif ls_norm in ("dashed", "dotted"):
                draw_dashed_fn(
                    tdraw,
                    [(cur_x, cy), (cur_x + sw_w, cy)],
                    rgba(col_hex, 0.95),
                    max(2, int(round(2.4 * s))),
                    ls_norm,
                    s,
                )
            else:
                tdraw.line(
                    [(cur_x, cy), (cur_x + sw_w, cy)],
                    fill=rgba(col_hex, 0.95),
                    width=max(2, int(round(2.6 * s))),
                )
            tdraw.text(
                (cur_x + sw_w + sw_gap, cy),
                lbl,
                fill=rgba(txt_hex, txt_op),
                font=f_leg,
                anchor="lm",
            )
            cur_x += it_w + item_gap


def _draw_legend_rows_svg(
    leg_rows: Sequence[Sequence[tuple[str, str, str, float]]],
    rx: float,
    rw: float,
    y0: float,
    leg_row_h: float,
    cell_font: str,
    fscale: float,
    txt_hex: str,
    txt_op: float,
) -> list[str]:
    out: list[str] = []
    if not leg_rows:
        return out
    item_gap = 16.0 * fscale
    sw_w = 13.0 * fscale
    sw_gap = 5.0 * fscale
    leg_fs = 11.5 * fscale
    for r_idx, row in enumerate(leg_rows):
        row_w = sum(it[3] for it in row) + max(0, len(row) - 1) * item_gap
        cur_x = rx + (rw - row_w) * 0.5
        cy = y0 + r_idx * leg_row_h + leg_row_h * 0.45
        for lbl, col_hex, ls, it_w in row:
            ls_norm = str(ls or "solid")
            c_esc = html.escape(col_hex)
            if ls_norm == "dot":
                out.append(
                    f'  <circle cx="{cur_x + sw_w * 0.5:.1f}" cy="{cy:.1f}" '
                    f'r="{3.2 * fscale:.1f}" fill="{c_esc}" />'
                )
            else:
                dash_attr = (
                    ' stroke-dasharray="5 3"'
                    if ls_norm == "dashed"
                    else (' stroke-dasharray="2 3"' if ls_norm == "dotted" else "")
                )
                out.append(
                    f'  <line x1="{cur_x:.1f}" y1="{cy:.1f}" x2="{cur_x + sw_w:.1f}" y2="{cy:.1f}" '
                    f'stroke="{c_esc}" stroke-width="{2.5 * fscale:.1f}"{dash_attr} />'
                )
            out.append(
                f'  <text x="{cur_x + sw_w + sw_gap:.1f}" y="{cy:.1f}" dominant-baseline="middle" '
                f'fill="{txt_hex}" fill-opacity="{txt_op:.2f}" font-family="{cell_font}" '
                f'font-size="{leg_fs:.1f}" font-weight="600">{html.escape(lbl)}</text>'
            )
            cur_x += it_w + item_gap
    return out


def render_axis2d_pillow_scaffold(
    tdraw: ImageDraw.ImageDraw,
    cell: Mapping[str, Any],
    cs: Mapping[str, Any],
    cw_i: int,
    ch_i: int,
    rw: float,
    rh: float,
    fscale: float,
    s: float,
    helpers: Mapping[str, Any],
    *,
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    orient: str = "v",
    x_ticks: Sequence[float] = (),
    y_ticks: Sequence[float] = (),
    cat_ticks: Sequence[tuple[float, str]] | None = None,
    legend_items: Sequence[Mapping[str, Any]] = (),
    x_suffix: str = "",
    y_suffix: str = "",
    grid_axes: str = "both",
    right_extra_pad: float = 0.0,
    left_extra_pad: float = 0.0,
    draw_data: Callable[[Axis2DPillowFrame], None],
    draw_after_composite: Callable[[Axis2DPillowFrame], None] | None = None,
) -> None:
    """Render shared `Axis2D` chrome (header, legend, grid, ticks, spines, thresholds) onto Pillow."""
    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    is_mono = cs["variant"] == "text"
    is_rev = cs["variant"] == "reverse"

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui
    r_scale = math.sqrt(card_ui) * s

    leg_mode = normalize_legend_pos(cell.get("legend", True))
    has_any_lbl = any(str(sr.get("label", "")).strip() for sr in legend_items)
    eff_leg = leg_mode if has_any_lbl else "none"

    label = str(cell.get("label", "")).strip()
    is_dyn = bool(cell.get("dynamic"))
    has_header = bool(label) or is_dyn
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()

    ink_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    txt_op = float(cs["text_opacity"])

    f_hdr = load_font(int(round(14.0 * fscale * s)), bold=True, mono=is_mono)
    f_leg = load_font(int(round(11.5 * fscale * s)), bold=True, mono=is_mono)
    f_tick = load_font(int(round(11.0 * fscale * s)), bold=False, mono=is_mono)
    f_axis = load_font(int(round(12.0 * fscale * s)), bold=True, mono=is_mono)

    pad_x = 20.0 * s
    badge_reserve = (72.0 if is_mono else 28.0) * s if is_dyn else 0.0

    if label:
        hdr_raw = f"┤ {label} ├" if is_mono else label
        hdr_fit = _truncate_text_pillow(
            tdraw, hdr_raw, f_hdr, cw_i - pad_x * 2.0 - badge_reserve
        )
        tdraw.text(
            (pad_x, 13.0 * fscale * s),
            hdr_fit,
            fill=rgba(txt_hex, txt_op),
            font=f_hdr,
        )

    leg_avail_w = cw_i - pad_x * 2.0 - (
        badge_reserve if (eff_leg == "top" and not label) else 0.0
    )
    leg_rows = (
        _pack_legend_rows(
            legend_items,
            cs,
            is_rev,
            leg_avail_w,
            lambda lbl: tdraw.textlength(lbl, font=f_leg),
            18.0 * fscale * s,
            16.0 * fscale * s,
        )
        if eff_leg != "none"
        else []
    )
    leg_row_h = 18.0 * fscale * s

    if eff_leg == "top" and leg_rows:
        top_leg_y0 = (35.0 if label else 13.0) * fscale * s
        top_pad = top_leg_y0 + len(leg_rows) * leg_row_h + 8.0 * fscale * s
    else:
        top_leg_y0 = 0.0
        top_pad = (38.0 if has_header else 18.0) * fscale * s

    axes_bot_h = (44.0 if xlabel else 26.0) * fscale * s
    if eff_leg == "bottom" and leg_rows:
        bot_pad = axes_bot_h + len(leg_rows) * leg_row_h + 10.0 * fscale * s
    else:
        bot_pad = (46.0 if xlabel else 30.0) * fscale * s

    is_horiz_cat = orient == "h" and cat_ticks is not None
    if is_horiz_cat:
        max_left_w = min(
            cw_i * 0.34,
            max((tdraw.textlength(lbl, font=f_tick) for _, lbl in cat_ticks), default=28.0 * s),
        )
    else:
        max_left_w = max(
            (tdraw.textlength(f"{format_tick_number(yt)}{y_suffix}", font=f_tick) for yt in y_ticks),
            default=20.0 * s,
        )

    left_pad = (
        max(58.0 * fscale * s, 38.0 * fscale * s + max_left_w)
        if ylabel
        else max(44.0 * fscale * s, 22.0 * fscale * s + max_left_w)
    ) + left_extra_pad * fscale * s

    if orient == "v" and cat_ticks is not None:
        half_last_xw = (
            0.5 * tdraw.textlength(cat_ticks[-1][1], font=f_tick)
            if cat_ticks
            else 0.0
        )
    else:
        half_last_xw = (
            0.5 * tdraw.textlength(f"{format_tick_number(x_ticks[-1])}{x_suffix}", font=f_tick)
            if x_ticks
            else 0.0
        )
    right_pad = max(22.0 * fscale * s, half_last_xw + 14.0 * s) + right_extra_pad * fscale * s

    ax_x = left_pad
    ax_y = top_pad
    ax_w = max(40.0 * s, cw_i - left_pad - right_pad)
    ax_h = max(32.0 * s, ch_i - top_pad - bot_pad)

    x_span = x_max - x_min if abs(x_max - x_min) > 1e-12 else 1.0
    y_span = y_max - y_min if abs(y_max - y_min) > 1e-12 else 1.0

    def to_local_x(xv: float) -> float:
        return ((xv - x_min) / x_span) * ax_w

    def to_local_y(yv: float) -> float:
        return ax_h - ((yv - y_min) / y_span) * ax_h

    def to_abs_x(xv: float) -> float:
        return ax_x + ((xv - x_min) / x_span) * ax_w

    def to_abs_y(yv: float) -> float:
        return ax_y + ax_h - ((yv - y_min) / y_span) * ax_h

    grid_rgba = rgba(ink_hex, 0.16)
    spine_rgba = rgba(ink_hex, 0.36)
    show_grid = bool(cell.get("grid", True))
    draw_x_grid = show_grid and grid_axes in ("both", "x")
    draw_y_grid = show_grid and grid_axes in ("both", "y")

    # Y ticks & horizontal gridlines
    if is_horiz_cat:
        for pos, lbl in cat_ticks or ():
            py = to_abs_y(pos)
            if draw_y_grid:
                tdraw.line([(ax_x, py), (ax_x + ax_w, py)], fill=grid_rgba, width=max(1, int(round(s))))
            fit_cat = _truncate_text_pillow(tdraw, lbl, f_tick, max(24.0 * s, left_pad - 14.0 * s))
            tdraw.text((ax_x - 8 * s, py), fit_cat, fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")
    else:
        y_lbl_stride = max(1, math.ceil(len(y_ticks) / max(2, int(ax_h / (18.0 * s)))))
        for y_i, yt in enumerate(y_ticks):
            py = to_abs_y(yt)
            if draw_y_grid:
                tdraw.line([(ax_x, py), (ax_x + ax_w, py)], fill=grid_rgba, width=max(1, int(round(s))))
            if y_i % y_lbl_stride == 0:
                tdraw.text(
                    (ax_x - 8 * s, py),
                    f"{format_tick_number(yt)}{y_suffix}",
                    fill=rgba(ink_hex, ink_op),
                    font=f_tick,
                    anchor="rm",
                )

    # X ticks & vertical gridlines
    if orient == "v" and cat_ticks is not None:
        n_cats = max(1, len(cat_ticks))
        per_cat_w = ax_w / n_cats
        x_stride = max(1, math.ceil(n_cats / max(2, int(ax_w / (52.0 * s)))))
        for c_i, (pos, lbl) in enumerate(cat_ticks):
            px = to_abs_x(pos)
            if draw_x_grid:
                tdraw.line([(px, ax_y), (px, ax_y + ax_h)], fill=grid_rgba, width=max(1, int(round(s))))
            if c_i % x_stride == 0:
                fit_cat = _truncate_text_pillow(tdraw, lbl, f_tick, max(28.0 * s, per_cat_w * x_stride * 0.92))
                tdraw.text((px, ax_y + ax_h + 7 * s), fit_cat, fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")
    else:
        x_lbl_stride = max(1, math.ceil(len(x_ticks) / max(2, int(ax_w / (38.0 * s)))))
        for x_i, xt in enumerate(x_ticks):
            px = to_abs_x(xt)
            if draw_x_grid:
                tdraw.line([(px, ax_y), (px, ax_y + ax_h)], fill=grid_rgba, width=max(1, int(round(s))))
            if x_i % x_lbl_stride == 0:
                tdraw.text(
                    (px, ax_y + ax_h + 7 * s),
                    f"{format_tick_number(xt)}{x_suffix}",
                    fill=rgba(ink_hex, ink_op),
                    font=f_tick,
                    anchor="mt",
                )

    # L-shaped axes spine
    tdraw.line(
        [(ax_x, ax_y), (ax_x, ax_y + ax_h), (ax_x + ax_w, ax_y + ax_h)],
        fill=spine_rgba,
        width=max(1, int(round(1.2 * s))),
    )

    if xlabel:
        tdraw.text(
            (ax_x + ax_w * 0.5, ax_y + ax_h + 25 * fscale * s),
            xlabel,
            fill=rgba(ink_hex, min(1.0, ink_op + 0.12)),
            font=f_axis,
            anchor="mt",
        )
    if ylabel:
        lbl_im = Image.new("RGBA", (int(max(16, round(ax_h))), int(max(12, round(24 * fscale * s)))), (0, 0, 0, 0))
        ImageDraw.Draw(lbl_im).text(
            (lbl_im.width * 0.5, lbl_im.height * 0.5),
            ylabel,
            fill=rgba(ink_hex, min(1.0, ink_op + 0.12)),
            font=f_axis,
            anchor="mm",
        )
        rot = lbl_im.rotate(90, expand=True)
        dest_x = max(int(round(4 * s)), int(round(ax_x - 14.0 * fscale * s - max_left_w - rot.width)))
        dest_y = int(round(ax_y + (ax_h - rot.height) * 0.5))
        tdraw._image.alpha_composite(rot, dest=(dest_x, dest_y))  # type: ignore[attr-defined]

    pw_i = max(4, int(round(ax_w)))
    ph_i = max(4, int(round(ax_h)))
    plot_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
    thresholds = cell.get("thresholds") or []
    if thresholds:
        plot_layer = render_thresholds_pillow_fills(plot_layer, thresholds, to_local_x, to_local_y, rgba)
    pdraw = ImageDraw.Draw(plot_layer)

    frame = Axis2DPillowFrame(
        tdraw=tdraw,
        plot_layer=plot_layer,
        pdraw=pdraw,
        cell=cell,
        cs=cs,
        cw_i=cw_i,
        ch_i=ch_i,
        rw=rw,
        rh=rh,
        ax_x=ax_x,
        ax_y=ax_y,
        ax_w=ax_w,
        ax_h=ax_h,
        pw_i=pw_i,
        ph_i=ph_i,
        fscale=fscale,
        r_scale=r_scale,
        s=s,
        is_rev=is_rev,
        is_mono=is_mono,
        ink_hex=ink_hex,
        ink_op=ink_op,
        txt_hex=txt_hex,
        txt_op=txt_op,
        f_hdr=f_hdr,
        f_leg=f_leg,
        f_tick=f_tick,
        f_axis=f_axis,
        x_min=x_min,
        x_max=x_max,
        y_min=y_min,
        y_max=y_max,
        to_local_x=to_local_x,
        to_local_y=to_local_y,
        to_abs_x=to_abs_x,
        to_abs_y=to_abs_y,
    )
    draw_data(frame)

    if thresholds:
        render_thresholds_pillow_overlays(
            frame.plot_layer,
            thresholds,
            to_local_x,
            to_local_y,
            rgba,
            load_font,
            fscale,
            s,
            is_mono,
            _draw_dashed_polyline_pillow,
        )

    tdraw._image.alpha_composite(frame.plot_layer, dest=(int(round(ax_x)), int(round(ax_y))))  # type: ignore[attr-defined]
    if draw_after_composite is not None:
        draw_after_composite(frame)

    if eff_leg == "top" and leg_rows:
        _draw_legend_rows_pillow(
            tdraw, leg_rows, cw_i, top_leg_y0, leg_row_h, f_leg, fscale, s, txt_hex, txt_op, rgba, _draw_dashed_polyline_pillow
        )
    elif eff_leg == "bottom" and leg_rows:
        bot_leg_y0 = ax_y + ax_h + axes_bot_h + 2.0 * fscale * s
        _draw_legend_rows_pillow(
            tdraw, leg_rows, cw_i, bot_leg_y0, leg_row_h, f_leg, fscale, s, txt_hex, txt_op, rgba, _draw_dashed_polyline_pillow
        )


def render_axis2d_svg_scaffold(
    cell: Mapping[str, Any],
    cs: Mapping[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
    *,
    clip_prefix: str,
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    orient: str = "v",
    x_ticks: Sequence[float] = (),
    y_ticks: Sequence[float] = (),
    cat_ticks: Sequence[tuple[float, str]] | None = None,
    legend_items: Sequence[Mapping[str, Any]] = (),
    x_suffix: str = "",
    y_suffix: str = "",
    grid_axes: str = "both",
    right_extra_pad: float = 0.0,
    left_extra_pad: float = 0.0,
    draw_data: Callable[[Axis2DSvgFrame], list[str]],
    draw_after_clip: Callable[[Axis2DSvgFrame], list[str]] | None = None,
) -> list[str]:
    """Render shared `Axis2D` chrome (header, legend, grid, ticks, spines, clip, thresholds) into SVG."""
    variant = cs["variant"]
    is_rev = variant == "reverse"
    is_mono = variant == "text"
    cell_font = html.escape(MONOSPACE_STACK if is_mono else cs["font"], quote=True)
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui
    r_scale = math.sqrt(card_ui)

    leg_mode = normalize_legend_pos(cell.get("legend", True))
    has_any_lbl = any(str(sr.get("label", "")).strip() for sr in legend_items)
    eff_leg = leg_mode if has_any_lbl else "none"

    label = str(cell.get("label", "")).strip()
    is_dyn = bool(cell.get("dynamic"))
    has_header = bool(label) or is_dyn
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()

    pad_x = 20.0
    badge_reserve = (72.0 if is_mono else 28.0) if is_dyn else 0.0
    leg_avail_w = rw - pad_x * 2.0 - (badge_reserve if (eff_leg == "top" and not label) else 0.0)
    leg_rows = (
        _pack_legend_rows(
            legend_items,
            cs,
            is_rev,
            leg_avail_w,
            lambda lbl: len(lbl) * 6.8 * fscale,
            18.0 * fscale,
            16.0 * fscale,
        )
        if eff_leg != "none"
        else []
    )
    leg_row_h = 18.0 * fscale

    if eff_leg == "top" and leg_rows:
        top_leg_y0 = (35.0 if label else 13.0) * fscale
        top_pad = top_leg_y0 + len(leg_rows) * leg_row_h + 8.0 * fscale
    else:
        top_leg_y0 = 0.0
        top_pad = (38.0 if has_header else 18.0) * fscale

    axes_bot_h = (44.0 if xlabel else 26.0) * fscale
    if eff_leg == "bottom" and leg_rows:
        bot_pad = axes_bot_h + len(leg_rows) * leg_row_h + 10.0 * fscale
    else:
        bot_pad = (46.0 if xlabel else 30.0) * fscale

    is_horiz_cat = orient == "h" and cat_ticks is not None
    if is_horiz_cat:
        max_left_w = min(rw * 0.34, max((len(lbl) * 6.6 * fscale for _, lbl in cat_ticks), default=28.0))
    else:
        max_left_w = max(
            (len(f"{format_tick_number(yt)}{y_suffix}") * 6.6 * fscale for yt in y_ticks),
            default=20.0,
        )
    left_pad = (
        max(58.0 * fscale, 38.0 * fscale + max_left_w)
        if ylabel
        else max(44.0 * fscale, 22.0 * fscale + max_left_w)
    ) + left_extra_pad * fscale

    if orient == "v" and cat_ticks is not None:
        half_last_xw = 0.5 * len(cat_ticks[-1][1]) * 6.6 * fscale if cat_ticks else 0.0
    else:
        half_last_xw = (
            0.5 * len(f"{format_tick_number(x_ticks[-1])}{x_suffix}") * 6.6 * fscale
            if x_ticks
            else 0.0
        )
    right_pad = max(22.0 * fscale, half_last_xw + 14.0) + right_extra_pad * fscale

    ax_x = rx + left_pad
    ax_y = ry + top_pad
    ax_w = max(40.0, rw - left_pad - right_pad)
    ax_h = max(32.0, rh - top_pad - bot_pad)

    ink_hex = html.escape(str(cs["reverse_ink"] if is_rev else cs["muted"]))
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = html.escape(str(cs["reverse_ink"] if is_rev else cs["text"]))
    txt_op = float(cs["text_opacity"])

    x_span = x_max - x_min if abs(x_max - x_min) > 1e-12 else 1.0
    y_span = y_max - y_min if abs(y_max - y_min) > 1e-12 else 1.0

    def to_svg_x(xv: float) -> float:
        return ax_x + ((xv - x_min) / x_span) * ax_w

    def to_svg_y(yv: float) -> float:
        return ax_y + ax_h - ((yv - y_min) / y_span) * ax_h

    parts: list[str] = []
    if label:
        hdr_txt = f"┤ {label} ├" if is_mono else label
        parts.append(
            f'  <text x="{rx + pad_x:.1f}" y="{ry + 25 * fscale:.1f}" fill="{txt_hex}" '
            f'fill-opacity="{txt_op:.2f}" font-family="{cell_font}" font-size="{14 * fscale:.1f}" '
            f'font-weight="700">{html.escape(hdr_txt)}</text>'
        )

    show_grid = bool(cell.get("grid", True))
    draw_x_grid = show_grid and grid_axes in ("both", "x")
    draw_y_grid = show_grid and grid_axes in ("both", "y")
    tick_fs = 11.0 * fscale

    if is_horiz_cat:
        for pos, lbl in cat_ticks or ():
            py = to_svg_y(pos)
            if draw_y_grid:
                parts.append(
                    f'  <line x1="{ax_x:.1f}" y1="{py:.1f}" x2="{ax_x + ax_w:.1f}" y2="{py:.1f}" '
                    f'stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />'
                )
            parts.append(
                f'  <text x="{ax_x - 8:.1f}" y="{py:.1f}" text-anchor="end" dominant-baseline="middle" '
                f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" '
                f'font-size="{tick_fs:.1f}">{html.escape(lbl)}</text>'
            )
    else:
        y_lbl_stride = max(1, math.ceil(len(y_ticks) / max(2, int(ax_h / 18.0))))
        for y_i, yt in enumerate(y_ticks):
            py = to_svg_y(yt)
            if draw_y_grid:
                parts.append(
                    f'  <line x1="{ax_x:.1f}" y1="{py:.1f}" x2="{ax_x + ax_w:.1f}" y2="{py:.1f}" '
                    f'stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />'
                )
            if y_i % y_lbl_stride == 0:
                parts.append(
                    f'  <text x="{ax_x - 8:.1f}" y="{py:.1f}" text-anchor="end" dominant-baseline="middle" '
                    f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" '
                    f'font-size="{tick_fs:.1f}">{html.escape(format_tick_number(yt) + y_suffix)}</text>'
                )

    if orient == "v" and cat_ticks is not None:
        n_cats = max(1, len(cat_ticks))
        x_stride = max(1, math.ceil(n_cats / max(2, int(ax_w / 52.0))))
        for c_i, (pos, lbl) in enumerate(cat_ticks):
            px = to_svg_x(pos)
            if draw_x_grid:
                parts.append(
                    f'  <line x1="{px:.1f}" y1="{ax_y:.1f}" x2="{px:.1f}" y2="{ax_y + ax_h:.1f}" '
                    f'stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />'
                )
            if c_i % x_stride == 0:
                parts.append(
                    f'  <text x="{px:.1f}" y="{ax_y + ax_h + 16:.1f}" text-anchor="middle" '
                    f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" '
                    f'font-size="{tick_fs:.1f}">{html.escape(lbl)}</text>'
                )
    else:
        x_lbl_stride = max(1, math.ceil(len(x_ticks) / max(2, int(ax_w / 38.0))))
        for x_i, xt in enumerate(x_ticks):
            px = to_svg_x(xt)
            if draw_x_grid:
                parts.append(
                    f'  <line x1="{px:.1f}" y1="{ax_y:.1f}" x2="{px:.1f}" y2="{ax_y + ax_h:.1f}" '
                    f'stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />'
                )
            if x_i % x_lbl_stride == 0:
                parts.append(
                    f'  <text x="{px:.1f}" y="{ax_y + ax_h + 16:.1f}" text-anchor="middle" '
                    f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" '
                    f'font-size="{tick_fs:.1f}">{html.escape(format_tick_number(xt) + x_suffix)}</text>'
                )

    parts.append(
        f'  <path d="M {ax_x:.1f} {ax_y:.1f} L {ax_x:.1f} {ax_y + ax_h:.1f} L {ax_x + ax_w:.1f} {ax_y + ax_h:.1f}" '
        f'fill="none" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1.2" />'
    )

    if xlabel:
        parts.append(
            f'  <text x="{ax_x + ax_w / 2:.1f}" y="{ax_y + ax_h + 36 * fscale:.1f}" text-anchor="middle" '
            f'fill="{ink_hex}" font-family="{cell_font}" font-size="{12 * fscale:.1f}" '
            f'font-weight="600">{html.escape(xlabel)}</text>'
        )
    if ylabel:
        ly_x = max(rx + 12.0, ax_x - 18.0 * fscale - max_left_w)
        ly_y = ax_y + ax_h / 2
        parts.append(
            f'  <text x="{ly_x:.1f}" y="{ly_y:.1f}" text-anchor="middle" '
            f'transform="rotate(-90 {ly_x:.1f} {ly_y:.1f})" fill="{ink_hex}" '
            f'font-family="{cell_font}" font-size="{12 * fscale:.1f}" font-weight="600">{html.escape(ylabel)}</text>'
        )

    cell_id_esc = html.escape(str(cell["id"]))
    clip_plot_id = f"{clip_prefix}_{cell_id_esc}"
    parts.append(
        f'  <defs><clipPath id="{clip_plot_id}">'
        f'<rect x="{ax_x:.1f}" y="{ax_y:.1f}" width="{ax_w:.1f}" height="{ax_h:.1f}" />'
        f"</clipPath></defs>"
    )
    parts.append(f'  <g clip-path="url(#{clip_plot_id})">')

    thresholds = cell.get("thresholds") or []
    if thresholds:
        parts.extend(render_thresholds_svg_fills(thresholds, to_svg_x, to_svg_y))

    frame = Axis2DSvgFrame(
        cell=cell,
        cs=cs,
        rx=rx,
        ry=ry,
        rw=rw,
        rh=rh,
        ax_x=ax_x,
        ax_y=ax_y,
        ax_w=ax_w,
        ax_h=ax_h,
        fscale=fscale,
        r_scale=r_scale,
        is_rev=is_rev,
        is_mono=is_mono,
        cell_font=cell_font,
        ink_hex=ink_hex,
        ink_op=ink_op,
        txt_hex=txt_hex,
        txt_op=txt_op,
        x_min=x_min,
        x_max=x_max,
        y_min=y_min,
        y_max=y_max,
        to_svg_x=to_svg_x,
        to_svg_y=to_svg_y,
    )
    parts.extend(draw_data(frame))

    if thresholds:
        parts.extend(
            render_thresholds_svg_overlays(
                thresholds, to_svg_x, to_svg_y, ax_x, ax_y, ax_w, ax_h, cell_font, fscale
            )
        )
    parts.append("  </g>")

    if draw_after_clip is not None:
        parts.extend(draw_after_clip(frame))

    if eff_leg == "top" and leg_rows:
        parts.extend(
            _draw_legend_rows_svg(
                leg_rows, rx, rw, ry + top_leg_y0, leg_row_h, cell_font, fscale, txt_hex, txt_op
            )
        )
    elif eff_leg == "bottom" and leg_rows:
        bot_leg_y0 = ax_y + ax_h + axes_bot_h + 2.0 * fscale
        parts.extend(
            _draw_legend_rows_svg(
                leg_rows, rx, rw, bot_leg_y0, leg_row_h, cell_font, fscale, txt_hex, txt_op
            )
        )
    return parts
