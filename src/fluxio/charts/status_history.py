"""Level-3 `StatusHistory` (`Visual` -> `Axis2D` -> `StatusHistory`) — periodic discrete status grid with translucent `prediction=` forecast."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import html
from typing import Any

from PIL import ImageDraw

from ..icon import Icon, draw_icon_on_pillow, render_icon_svg_markup
from ..theme import resolve_cell_style
from ._common import lighten_hex
from .base import register_chart_renderers
from .braille import _ansi_fg
from .families import Axis2D
from .state_timeline import resolve_state_color


class StatusHistory(Axis2D):
    """Periodic discrete status history grid (`Visual` -> `Axis2D` -> `StatusHistory`) with translucent `prediction=` forecast columns."""

    kind = "status_history"

    def __init__(
        self,
        data: Mapping[str, Sequence[Any]] | Sequence[Sequence[Any]],
        *,
        prediction: Mapping[str, Sequence[Any]] | Sequence[Sequence[Any]] | None = None,
        x: Sequence[str] | None = None,
        prediction_x: Sequence[str] | None = None,
        colors: Mapping[str, str] | None = None,
        icons: Sequence[Icon | str | None] | Mapping[str, Icon | str | None] | None = None,
        show_values: bool = False,
        cell_radius: float = 4.0,
        prediction_alpha: float = 0.36,
        prediction_label: str = "Forecast",
        xlabel: str = "",
        ylabel: str = "",
        grid: bool = False,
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
        self.show_values: bool = bool(show_values)
        self.cell_radius: float = max(0.0, float(cell_radius))
        self.prediction_alpha: float = max(0.15, min(0.8, float(prediction_alpha)))
        self.prediction_label: str = str(prediction_label)

        self._icon_specs: dict[str, dict[str, Any]] = {}
        icon_by_row: dict[str, str] = {}
        icon_list: list[str | None] = []
        if isinstance(icons, Mapping):
            for k, ic in icons.items():
                if isinstance(ic, Icon):
                    d = ic.to_dict()
                    self._icon_specs[str(d["id"])] = d
                    icon_by_row[str(k)] = str(d["id"])
        elif icons is not None:
            for ic in icons:
                if isinstance(ic, Icon):
                    d = ic.to_dict()
                    self._icon_specs[str(d["id"])] = d
                    icon_list.append(str(d["id"]))
                else:
                    icon_list.append(None)

        data_map: dict[str, list[Any]] = (
            {str(k): list(v) for k, v in data.items()}
            if isinstance(data, Mapping)
            else {f"Row {i + 1}": list(r) for i, r in enumerate(data)}
        )
        pred_map: dict[str, list[Any]] = {}
        if prediction is not None:
            if isinstance(prediction, Mapping):
                pred_map = {str(k): list(v) for k, v in prediction.items()}
            else:
                row_keys = list(data_map.keys())
                for i, r in enumerate(prediction):
                    rk = row_keys[i] if i < len(row_keys) else f"Row {i + 1}"
                    pred_map[rk] = list(r)

        n_hist = max((len(v) for v in data_map.values()), default=0)
        n_pred = max((len(v) for v in pred_map.values()), default=0)

        hist_cols = [str(c) for c in x] if x is not None else [f"T{i + 1}" for i in range(n_hist)]
        while len(hist_cols) < n_hist:
            hist_cols.append(f"T{len(hist_cols) + 1}")
        pred_cols = (
            [str(c) for c in prediction_x]
            if prediction_x is not None
            else [f"T+{i + 1}" for i in range(n_pred)]
        )
        while len(pred_cols) < n_pred:
            pred_cols.append(f"T+{len(pred_cols) + 1}")

        self.columns: list[str] = hist_cols[:n_hist] + pred_cols[:n_pred]
        self.prediction_start_col: int | None = n_hist if n_pred > 0 else None

        seen_states: dict[str, str] = dict(self.custom_colors)
        all_rows = list(data_map.keys())
        for pk in pred_map.keys():
            if pk not in all_rows:
                all_rows.append(pk)

        self.rows: list[dict[str, Any]] = []
        state_legend: list[dict[str, str]] = []
        seen_leg: set[str] = set()

        for r_idx, rname in enumerate(all_rows):
            h_vals = data_map.get(rname, [])
            p_vals = pred_map.get(rname, [])
            cells: list[dict[str, Any]] = []
            for ci in range(n_hist):
                st = str(h_vals[ci]) if ci < len(h_vals) else ""
                col = resolve_state_color(st, self.custom_colors, seen_states) if st else "#334155"
                if st and st not in seen_leg:
                    seen_leg.add(st)
                    state_legend.append({"label": st, "color": col})
                cells.append({"state": st, "color": col, "predicted": False})
            for pi in range(n_pred):
                st = str(p_vals[pi]) if pi < len(p_vals) else ""
                col = resolve_state_color(st, self.custom_colors, seen_states) if st else "#334155"
                if st and st not in seen_leg:
                    seen_leg.add(st)
                    state_legend.append({"label": st, "color": col})
                cells.append({"state": st, "color": col, "predicted": True})

            ic_id = icon_by_row.get(rname)
            if ic_id is None and r_idx < len(icon_list):
                ic_id = icon_list[r_idx]
            self.rows.append({"id": f"row_{r_idx}", "label": rname, "icon_id": ic_id, "cells": cells})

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
            "columns": self.columns,
            "rows": self.rows,
            "state_legend": self.state_legend,
            "prediction_start_col": self.prediction_start_col,
            "prediction_alpha": self.prediction_alpha,
            "prediction_label": self.prediction_label,
            "show_values": self.show_values,
            "cell_radius": self.cell_radius,
            "icons": dict(self._icon_specs),
        }


def status_history(
    data: Mapping[str, Sequence[Any]] | Sequence[Sequence[Any]],
    *,
    prediction: Mapping[str, Sequence[Any]] | Sequence[Sequence[Any]] | None = None,
    x: Sequence[str] | None = None,
    prediction_x: Sequence[str] | None = None,
    colors: Mapping[str, str] | None = None,
    icons: Sequence[Icon | str | None] | Mapping[str, Icon | str | None] | None = None,
    show_values: bool = False,
    cell_radius: float = 4.0,
    prediction_alpha: float = 0.36,
    prediction_label: str = "Forecast",
    xlabel: str = "",
    ylabel: str = "",
    grid: bool = False,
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
) -> StatusHistory:
    """Create a standalone Fluxio `StatusHistory` visual."""
    return StatusHistory(
        data,
        prediction=prediction,
        x=x,
        prediction_x=prediction_x,
        colors=colors,
        icons=icons,
        show_values=show_values,
        cell_radius=cell_radius,
        prediction_alpha=prediction_alpha,
        prediction_label=prediction_label,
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


def _render_status_history_pillow(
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

    cols = cell.get("columns") or []
    rows = cell.get("rows") or []
    leg = cell.get("state_legend") or []
    icons_map = cell.get("icons") or {}
    pred_col = cell.get("prediction_start_col")
    pred_alpha = float(cell.get("prediction_alpha", 0.36))
    pred_lbl = str(cell.get("prediction_label", "Forecast"))
    show_vals = bool(cell.get("show_values", False))
    rad = float(cell.get("cell_radius", 4.0)) * s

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

    if not rows or not cols:
        return

    has_ic = any(bool(r.get("icon_id") and icons_map.get(r["icon_id"])) for r in rows)
    f_row = load_font(max(9, int(round(11.0 * fscale * s))), bold=True)
    f_val = load_font(max(8, int(round(9.5 * fscale * s))), bold=True)
    f_col = load_font(max(8, int(round(9.5 * fscale * s))))

    max_lbl = max((tdraw.textbbox((0, 0), str(r["label"]), font=f_row)[2] for r in rows), default=40)
    left_m = min(w * 0.28, max(54.0 * s, max_lbl + (32.0 if has_ic else 18.0) * s))
    gx0 = pad_x + left_m
    gx1 = w - pad_x
    gw = max(40.0 * s, gx1 - gx0)
    gy0 = cur_y + 8.0 * s
    gy1 = h - 26.0 * s
    gh = max(30.0 * s, gy1 - gy0)

    n_cols = len(cols)
    n_rows = len(rows)
    cw_cell = gw / max(1, n_cols)
    ch_cell = gh / max(1, n_rows)
    gap_x = min(4.0 * s, cw_cell * 0.14)
    gap_y = min(5.0 * s, ch_cell * 0.18)

    if pred_col is not None and 0 < int(pred_col) < n_cols:
        px_f = gx0 + int(pred_col) * cw_cell
        tdraw.rectangle([px_f, gy0, gx1, gy1], fill=rgba(accent_hex, 0.05))

    for ri, r_obj in enumerate(rows):
        cy = gy0 + (ri + 0.5) * ch_cell
        if r_obj.get("icon_id") and icons_map.get(r_obj["icon_id"]) and base_img is not None:
            draw_icon_on_pillow(base_img, icons_map[r_obj["icon_id"]], pad_x + 9 * s, cy, 7.2 * fscale * s, accent_hex)
        tdraw.text((gx0 - 8 * s, cy), str(r_obj["label"]), fill=rgba(ink_hex, 0.92), font=f_row, anchor="rm")

        for ci, c_obj in enumerate(r_obj.get("cells") or []):
            cx0 = gx0 + ci * cw_cell + gap_x * 0.5
            cy0 = gy0 + ri * ch_cell + gap_y * 0.5
            bw = max(2.0 * s, cw_cell - gap_x)
            bh = max(2.0 * s, ch_cell - gap_y)
            col = str(c_obj["color"])
            is_pred = bool(c_obj.get("predicted", False))
            op = pred_alpha if is_pred else 0.90
            tdraw.rounded_rectangle(
                [cx0, cy0, cx0 + bw, cy0 + bh],
                radius=min(rad, bw * 0.3, bh * 0.3),
                fill=rgba(col, op),
                outline=rgba(lighten_hex(col, 0.25), 0.72 if is_pred else 0.35),
                width=max(1, int(round(1.0 * s))),
            )
            if show_vals and bw > 22 * s and bh > 14 * s and c_obj.get("state"):
                tdraw.text((cx0 + bw * 0.5, cy0 + bh * 0.5), str(c_obj["state"]), fill=rgba("#ffffff", 0.86 if is_pred else 0.96), font=f_val, anchor="mm")

    if pred_col is not None and 0 < int(pred_col) < n_cols:
        px_f = gx0 + int(pred_col) * cw_cell
        dy = gy0
        while dy < gy1:
            tdraw.line([(px_f, dy), (px_f, min(gy1, dy + 5 * s))], fill=rgba(accent_hex, 0.85), width=max(1, int(round(1.5 * s))))
            dy += 9 * s
        tb = tdraw.textbbox((0, 0), pred_lbl, font=f_val)
        bw = (tb[2] - tb[0]) + 10 * s
        bh = (tb[3] - tb[1]) + 6 * s
        bx = min(gx1 - bw - 2 * s, px_f + 4 * s)
        tdraw.rounded_rectangle([bx, gy0 - bh * 0.4, bx + bw, gy0 + bh * 0.6], radius=4 * s, fill=rgba("#0f172a", 0.88), outline=rgba(accent_hex, 0.75))
        tdraw.text((bx + bw * 0.5, gy0 + bh * 0.1), pred_lbl, fill=rgba(accent_hex, 0.98), font=f_val, anchor="mm")

    stride = max(1, int(n_cols / max(2, gw / (36 * s))))
    for ci in range(0, n_cols, stride):
        tdraw.text((gx0 + (ci + 0.5) * cw_cell, gy1 + 8 * s), str(cols[ci]), fill=rgba(muted_hex, 0.84), font=f_col, anchor="ma")


def _render_status_history_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    is_rev = cs["variant"] == "reverse"
    ink = cs["reverse_ink"] if is_rev else cs["text"]
    accent = cs["accent"]
    fscale = float(cs.get("font_scale", 1.0))
    font_fam = cs["font"]
    cols = cell.get("columns") or []
    rows = cell.get("rows") or []
    icons_map = cell.get("icons") or {}
    pred_col = cell.get("prediction_start_col")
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

    if not rows or not cols:
        return parts

    gx0 = rx + pad_x + 72.0
    gx1 = rx + rw - pad_x
    gw = max(40.0, gx1 - gx0)
    gy0 = cur_y + 8.0
    gy1 = ry + rh - 24.0
    gh = max(30.0, gy1 - gy0)
    cw_c = gw / max(1, len(cols))
    ch_c = gh / max(1, len(rows))

    for ri, r_obj in enumerate(rows):
        cy = gy0 + (ri + 0.5) * ch_c
        if r_obj.get("icon_id") and icons_map.get(r_obj["icon_id"]):
            parts.append(render_icon_svg_markup(icons_map[r_obj["icon_id"]], rx + pad_x + 9.0, cy, 7.2 * fscale, accent))
        parts.append(
            f'<text x="{gx0 - 8:.1f}" y="{cy + 4:.1f}" text-anchor="end" fill="{ink}" '
            f'font-family="{html.escape(font_fam)}" font-size="{11 * fscale:.1f}" font-weight="700">{html.escape(str(r_obj["label"]))}</text>'
        )
        for ci, c_obj in enumerate(r_obj.get("cells") or []):
            is_pred = bool(c_obj.get("predicted", False))
            op = pred_alpha if is_pred else 0.90
            dash = ' stroke-dasharray="3 2"' if is_pred else ""
            parts.append(
                f'<rect x="{gx0 + ci * cw_c + 1.5:.1f}" y="{gy0 + ri * ch_c + 2:.1f}" '
                f'width="{max(2.0, cw_c - 3):.1f}" height="{max(2.0, ch_c - 4):.1f}" rx="3.5" '
                f'fill="{c_obj["color"]}" fill-opacity="{op:.2f}" stroke="{c_obj["color"]}" stroke-opacity="0.7"{dash}/>'
            )

    if pred_col is not None and 0 < int(pred_col) < len(cols):
        px_f = gx0 + int(pred_col) * cw_c
        parts.append(f'<line x1="{px_f:.1f}" y1="{gy0:.1f}" x2="{px_f:.1f}" y2="{gy1:.1f}" stroke="{accent}" stroke-width="1.5" stroke-dasharray="5 4"/>')
    return parts


def _render_status_history_tui(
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
    rows = cell.get("rows") or []
    lbl_w = min(12, max((len(str(r["label"])) for r in rows), default=5))
    for r_obj in rows[: max(1, inner_h - len(out))]:
        cells_s = []
        for c_obj in r_obj.get("cells") or []:
            ch = "▣" if c_obj.get("predicted") else "■"
            cells_s.append(_ansi_fg(str(c_obj["color"]), ansi) + ch + rst)
        out.append(f"{str(r_obj['label'])[:lbl_w].rjust(lbl_w)} │ " + " ".join(cells_s))
    while len(out) < inner_h:
        out.append("")
    return out[:inner_h]


register_chart_renderers(
    "status_history",
    pillow=_render_status_history_pillow,
    svg=_render_status_history_svg,
    tui=_render_status_history_tui,
)
