"""Fluxio `BrokenBarh` (`Axis2D` family) — horizontal broken bars, Gantt schedules, icons & milestones."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
import html
import math
from typing import Any

from PIL import ImageDraw

from ..icon import Icon, draw_icon_on_pillow, render_icon_svg_markup
from ..theme import resolve_cell_style
from ..threshold import (
    render_thresholds_pillow_fills,
    render_thresholds_pillow_overlays,
    render_thresholds_svg_fills,
    render_thresholds_svg_overlays,
)
from ._common import lighten_hex
from .base import register_chart_renderers
from .braille import _ansi_fg
from .families import (
    Axis2D,
    compute_axis_ticks,
    format_tick_number,
    normalize_axis_limits,
    normalize_legend_pos,
    pick_series_color,
)
from .plot import _draw_dashed_polyline_pillow as _draw_dashed_polyline, _truncate_text_pillow

VALID_MILESTONE_SYMBOLS = ("diamond", "star", "flag", "triangle", "circle")


def _normalize_symbol(raw: str | None) -> str:
    s = str(raw or "diamond").strip().lower()
    if s in ("d", "rhombus", "diamond"):
        return "diamond"
    if s in ("*", "star"):
        return "star"
    if s in ("flag", "pennant"):
        return "flag"
    if s in ("^", "triangle"):
        return "triangle"
    if s in ("o", "dot", "circle"):
        return "circle"
    return "diamond"


def _register_icon(
    icon_obj: Any,
    icons_registry: dict[str, dict[str, Any]],
) -> str | None:
    if isinstance(icon_obj, Icon):
        icons_registry[icon_obj.id] = icon_obj.to_dict()
        return icon_obj.id
    return None


def _parse_segment_item(
    raw: Any,
    *,
    default_color: str | None,
    default_label: str,
    default_progress: float | None,
    default_icon: Icon | None,
    default_group: str,
    icons_registry: dict[str, dict[str, Any]],
) -> dict[str, Any]:
    if isinstance(raw, Mapping):
        start = float(raw.get("start", raw.get("x", 0.0)))
        if "duration" in raw:
            dur = float(raw["duration"])
        elif "end" in raw:
            dur = float(raw["end"]) - start
        elif "width" in raw:
            dur = float(raw["width"])
        else:
            dur = 1.0
        col = str(raw["color"]) if raw.get("color") is not None else default_color
        lbl = str(raw.get("label", default_label))
        prog_raw = raw.get("progress", default_progress)
        prog = max(0.0, min(1.0, float(prog_raw))) if prog_raw is not None else None
        ic_id = _register_icon(raw.get("icon", default_icon), icons_registry)
        grp = str(raw.get("group", default_group or lbl))
        return {
            "start": start,
            "duration": max(0.0, dur),
            "label": lbl,
            "color": col,
            "progress": prog,
            "icon_id": ic_id,
            "group": grp,
        }
    if isinstance(raw, Sequence) and not isinstance(raw, (str, bytes)) and len(raw) >= 2:
        start = float(raw[0])
        dur = float(raw[1])
        lbl = str(raw[2]) if len(raw) >= 3 and raw[2] is not None else default_label
        ic_id = _register_icon(default_icon, icons_registry)
        return {
            "start": start,
            "duration": max(0.0, dur),
            "label": lbl,
            "color": default_color,
            "progress": max(0.0, min(1.0, float(default_progress))) if default_progress is not None else None,
            "icon_id": ic_id,
            "group": default_group or lbl,
        }
    raise TypeError(f"BrokenBarh segment must be (start, duration) or dict, got {type(raw).__name__}.")


class BrokenBarh(Axis2D):
    """Horizontal broken-bar / Gantt schedule chart (`Axis2D` family) with `fx.Icon` and milestone symbols.

    Supports both Matplotlib-style calls:
      `fig.broken_barh([(0, 3), (5, 4)], (0, 0.7), label="Backend", color="#38bdf8")`
    and declarative multi-lane Gantt dictionaries:
      `fig.broken_barh({"Design": [...], "Backend": [...]}, milestones=[...])`
    """

    kind = "broken_barh"

    def __init__(
        self,
        xranges: Mapping[str, Sequence[Any]] | Sequence[Any] = (),
        yrange: tuple[float, float] | None = None,
        *,
        milestones: Sequence[Mapping[str, Any]] | None = None,
        label: str = "",
        color: str | Sequence[str] | None = None,
        progress: float | Sequence[float | None] | None = None,
        icon: Icon | Mapping[str, Icon] | None = None,
        group: str = "",
        track: bool = True,
        show_labels: bool = True,
        bar_radius: float = 6.0,
        alpha: float = 0.90,
        unit: str = "",
        precision: int | None = None,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float | str | None] | None = None,
        ylim: Sequence[float | str | None] | None = None,
        xmin: float | str | None = None,
        xmax: float | str | None = None,
        xstep: float | None = None,
        ymin: float | str | None = None,
        ymax: float | str | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str = True,
        style: Mapping[str, Any] | None = None,
        description: str = "",
        title: str = "",
        subtitle: str = "",
        size: tuple[int, int] = (780, 400),
        theme: str = "dark",
        row_span: int = 1,
        col_span: int = 1,
    ) -> None:
        super().__init__(
            label=card_title or title or "",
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
            grid=grid,
            legend=normalize_legend_pos(legend),
            color=color if isinstance(color, str) else None,
            style=style,
            description=description,
            title=title,
            subtitle=subtitle,
            size=size,
            theme=theme,
            row_span=row_span,
            col_span=col_span,
        )
        self.track: bool = bool(track)
        self.show_labels: bool = bool(show_labels)
        self.bar_radius: float = max(0.0, min(16.0, float(bar_radius)))
        self.alpha: float = max(0.1, min(1.0, float(alpha)))
        self.unit: str = str(unit)
        self.precision: int | None = precision

        self._lanes: list[dict[str, Any]] = []
        self._milestones: list[dict[str, Any]] = []
        self._icons_registry: dict[str, dict[str, Any]] = {}

        if isinstance(xranges, Mapping):
            palette = list(color) if isinstance(color, Sequence) and not isinstance(color, str) else []
            for idx, (lane_name, segs) in enumerate(xranges.items()):
                lane_col = (
                    palette[idx % len(palette)]
                    if palette
                    else (color if isinstance(color, str) else pick_series_color(None, idx, "#38bdf8"))
                )
                lane_ic = icon.get(lane_name) if isinstance(icon, Mapping) else None
                self.broken_barh(
                    segs,
                    (float(idx), 0.68),
                    label=str(lane_name),
                    color=lane_col,
                    icon=lane_ic,
                    group=group or str(lane_name),
                )
        elif xranges:
            self.broken_barh(
                xranges,
                yrange if yrange is not None else (0.0, 0.68),
                label=label or "Task 1",
                color=color if isinstance(color, str) else None,
                progress=progress,
                icon=icon if isinstance(icon, Icon) else None,
                group=group or label or "Task 1",
            )

        if milestones:
            for ms in milestones:
                self.milestone(
                    float(ms.get("x", 0.0)),
                    lane=ms.get("lane"),
                    label=str(ms.get("label", "")),
                    symbol=str(ms.get("symbol", "diamond")),
                    color=ms.get("color"),
                    icon=ms.get("icon"),
                    vline=bool(ms.get("vline", False)),
                )

    @property
    def is_dynamic(self) -> bool:
        return False

    def broken_barh(
        self,
        xranges: Sequence[Any],
        yrange: tuple[float, float] | None = None,
        *,
        label: str = "",
        color: str | None = None,
        progress: float | Sequence[float | None] | None = None,
        icon: Icon | None = None,
        group: str = "",
    ) -> BrokenBarh:
        """Append a horizontal task lane with one or more `(start, duration)` segments (chainable)."""
        idx = len(self._lanes)
        if yrange is not None and len(yrange) >= 2:
            y_pos = float(yrange[0])
            height = max(0.12, float(yrange[1]))
        else:
            y_pos = float(idx)
            height = 0.68

        lane_label = label or f"Task {idx + 1}"
        lane_color = color or pick_series_color(None, idx, "#38bdf8")
        lane_icon_id = _register_icon(icon, self._icons_registry)
        lane_group = group or lane_label

        prog_list: list[float | None] = []
        if isinstance(progress, Sequence) and not isinstance(progress, (str, bytes)):
            prog_list = [float(p) if p is not None else None for p in progress]
        elif progress is not None:
            prog_list = [float(progress)] * max(1, len(xranges))

        segs: list[dict[str, Any]] = []
        for s_idx, raw_seg in enumerate(xranges):
            seg_prog = prog_list[s_idx] if s_idx < len(prog_list) else None
            seg = _parse_segment_item(
                raw_seg,
                default_color=lane_color,
                default_label="",
                default_progress=seg_prog,
                default_icon=None,
                default_group=lane_group,
                icons_registry=self._icons_registry,
            )
            segs.append(seg)

        self._lanes.append(
            {
                "id": f"lane_{idx}",
                "index": idx,
                "label": lane_label,
                "y": y_pos,
                "height": height,
                "color": lane_color,
                "icon_id": lane_icon_id,
                "group": lane_group,
                "segments": segs,
            }
        )
        return self

    def milestone(
        self,
        x: float,
        *,
        lane: int | str | None = None,
        label: str = "",
        symbol: str = "diamond",
        color: str | None = None,
        icon: Icon | None = None,
        vline: bool = False,
    ) -> BrokenBarh:
        """Add a symbolic milestone marker (`diamond`, `star`, `flag`, `triangle`, `circle`, or `fx.Icon`) at `x`."""
        lane_idx: int | None = None
        y_center: float | None = None
        if isinstance(lane, int) and not isinstance(lane, bool):
            if 0 <= lane < len(self._lanes):
                lane_idx = lane
                ln = self._lanes[lane]
                y_center = float(ln["y"]) + float(ln["height"]) * 0.5
        elif isinstance(lane, str):
            for ln in self._lanes:
                if ln["label"] == lane:
                    lane_idx = int(ln["index"])
                    y_center = float(ln["y"]) + float(ln["height"]) * 0.5
                    break
        if y_center is None:
            if self._lanes:
                ln = self._lanes[-1]
                lane_idx = int(ln["index"])
                y_center = float(ln["y"]) + float(ln["height"]) * 0.5
            else:
                y_center = 0.34

        ic_id = _register_icon(icon, self._icons_registry)
        self._milestones.append(
            {
                "id": f"ms_{len(self._milestones)}",
                "x": float(x),
                "y": y_center,
                "lane_index": lane_idx,
                "label": str(label),
                "symbol": _normalize_symbol(symbol),
                "color": str(color) if color is not None else "#f59e0b",
                "icon_id": ic_id,
                "vline": bool(vline),
            }
        )
        return self

    def _compute_bounds(self) -> tuple[float, float, float, float]:
        xs: list[float] = []
        ys: list[float] = []
        for ln in self._lanes:
            y0 = float(ln["y"])
            y1 = y0 + float(ln["height"])
            ys.extend([y0, y1])
            for seg in ln["segments"]:
                xs.extend([float(seg["start"]), float(seg["start"]) + float(seg["duration"])])
        for ms in self._milestones:
            xs.append(float(ms["x"]))
            ys.append(float(ms["y"]))

        bx0 = min(xs) if xs else 0.0
        bx1 = max(xs) if xs else 10.0
        if bx1 <= bx0:
            bx1 = bx0 + 1.0
        pad_x = (bx1 - bx0) * 0.06
        bx0 -= pad_x
        bx1 += pad_x

        by0 = (min(ys) - 0.35) if ys else -0.35
        by1 = (max(ys) + 0.35) if ys else 1.35

        if self.xmin is not None:
            bx0 = float(self.xmin)
        if self.xmax is not None:
            bx1 = float(self.xmax)
        if self.ymin is not None:
            by0 = float(self.ymin)
        if self.ymax is not None:
            by1 = float(self.ymax)
        return (bx0, bx1, by0, by1)

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any],
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        del t, step_index, bake_duration, fps
        bx0, bx1, by0, by1 = self._compute_bounds()
        compiled_thresholds = [th.compile_spec(bx0, bx1, by0, by1) for th in self._thresholds]
        return {
            **self.to_axis2d_base_dict(
                theme_dict=theme_dict,
                icons=dict(self._icons_registry),
                thresholds=compiled_thresholds,
            ),
            "track": self.track,
            "show_labels": self.show_labels,
            "bar_radius": self.bar_radius,
            "alpha": self.alpha,
            "unit": self.unit,
            "precision": self.precision,
            "lanes": list(self._lanes),
            "milestones": list(self._milestones),
        }


def broken_barh(
    xranges: Mapping[str, Sequence[Any]] | Sequence[Any] = (),
    yrange: tuple[float, float] | None = None,
    *,
    milestones: Sequence[Mapping[str, Any]] | None = None,
    label: str = "",
    color: str | Sequence[str] | None = None,
    progress: float | Sequence[float | None] | None = None,
    icon: Icon | Mapping[str, Icon] | None = None,
    group: str = "",
    track: bool = True,
    show_labels: bool = True,
    bar_radius: float = 6.0,
    alpha: float = 0.90,
    unit: str = "",
    precision: int | None = None,
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xlim: Sequence[float | str | None] | None = None,
    ylim: Sequence[float | str | None] | None = None,
    xmin: float | str | None = None,
    xmax: float | str | None = None,
    xstep: float | None = None,
    ymin: float | str | None = None,
    ymax: float | str | None = None,
    ystep: float | None = None,
    grid: bool = True,
    legend: bool | str = True,
    style: Mapping[str, Any] | None = None,
    description: str = "",
    title: str = "",
    subtitle: str = "",
    size: tuple[int, int] = (780, 400),
    theme: str = "dark",
) -> BrokenBarh:
    """Create a standalone `BrokenBarh` (Gantt / timeline schedule) visual."""
    return BrokenBarh(
        xranges,
        yrange,
        milestones=milestones,
        label=label,
        color=color,
        progress=progress,
        icon=icon,
        group=group,
        track=track,
        show_labels=show_labels,
        bar_radius=bar_radius,
        alpha=alpha,
        unit=unit,
        precision=precision,
        card_title=card_title,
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
        grid=grid,
        legend=legend,
        style=style,
        description=description,
        title=title,
        subtitle=subtitle,
        size=size,
        theme=theme,
    )


# ---------------------------------------------------------------------------
# Headless Pillow, Vector SVG & Terminal ANSI Renderers for BrokenBarh
# ---------------------------------------------------------------------------


def _broken_barh_bounds_from_cell(cell: dict[str, Any]) -> tuple[float, float, float, float]:
    xs: list[float] = []
    ys: list[float] = []
    for ln in cell.get("lanes") or []:
        y0 = float(ln.get("y", 0.0))
        y1 = y0 + float(ln.get("height", 0.68))
        ys.extend([y0, y1])
        for seg in ln.get("segments") or []:
            xs.extend([float(seg["start"]), float(seg["start"]) + float(seg["duration"])])
    for ms in cell.get("milestones") or []:
        xs.append(float(ms["x"]))
        ys.append(float(ms["y"]))
    x0 = min(xs) if xs else 0.0
    x1 = max(xs) if xs else 10.0
    if x1 <= x0:
        x1 = x0 + 1.0
    px = (x1 - x0) * 0.06
    x0, x1 = x0 - px, x1 + px
    y0 = (min(ys) - 0.35) if ys else -0.35
    y1 = (max(ys) + 0.35) if ys else 1.35
    if cell.get("xmin") is not None:
        x0 = float(cell["xmin"])
    elif cell.get("xlim"):
        x0 = float(cell["xlim"][0])
    if cell.get("xmax") is not None:
        x1 = float(cell["xmax"])
    elif cell.get("xlim"):
        x1 = float(cell["xlim"][1])
    if cell.get("ymin") is not None:
        y0 = float(cell["ymin"])
    elif cell.get("ylim"):
        y0 = float(cell["ylim"][0])
    if cell.get("ymax") is not None:
        y1 = float(cell["ymax"])
    elif cell.get("ylim"):
        y1 = float(cell["ylim"][1])
    return (x0, x1, y0, y1)


def _draw_milestone_symbol_pillow(
    draw: ImageDraw.ImageDraw,
    sym: str,
    cx: float,
    cy: float,
    r: float,
    fill_rgba: tuple[int, int, int, int],
    outline_rgba: tuple[int, int, int, int],
    lw: int,
) -> None:
    if sym == "diamond":
        pts = [(cx, cy - r * 1.15), (cx + r * 1.05, cy), (cx, cy + r * 1.15), (cx - r * 1.05, cy)]
        draw.polygon(pts, fill=fill_rgba, outline=outline_rgba)
    elif sym == "star":
        pts = []
        for i in range(10):
            ang = -math.pi / 2 + i * math.pi / 5
            rad = r * 1.25 if i % 2 == 0 else r * 0.52
            pts.append((cx + rad * math.cos(ang), cy + rad * math.sin(ang)))
        draw.polygon(pts, fill=fill_rgba, outline=outline_rgba)
    elif sym == "flag":
        draw.line([(cx - r * 0.45, cy + r * 1.1), (cx - r * 0.45, cy - r * 1.15)], fill=outline_rgba, width=max(2, lw))
        pts = [
            (cx - r * 0.45, cy - r * 1.15),
            (cx + r * 1.15, cy - r * 0.6),
            (cx - r * 0.45, cy - r * 0.05),
        ]
        draw.polygon(pts, fill=fill_rgba, outline=outline_rgba)
    elif sym == "triangle":
        pts = [(cx, cy - r * 1.15), (cx + r * 1.05, cy + r * 0.85), (cx - r * 1.05, cy + r * 0.85)]
        draw.polygon(pts, fill=fill_rgba, outline=outline_rgba)
    else:
        draw.ellipse([cx - r, cy - r, cx + r, cy + r], fill=fill_rgba, outline=outline_rgba, width=lw)


def _render_broken_barh_pillow(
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
    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    ink_hex = cs["reverse_ink"] if is_rev else cs["text"]
    muted_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    accent_hex = cs["reverse_ink"] if is_rev else cs["accent"]

    lanes = cell.get("lanes") or []
    milestones = cell.get("milestones") or []
    icons_map = cell.get("icons") or {}
    thresholds = cell.get("thresholds") or []
    x0, x1, y0, y1 = _broken_barh_bounds_from_cell(cell)

    f_title = load_font(max(11, int(round(13.0 * fscale * s))), bold=True, mono=is_mono)
    f_tick = load_font(max(9, int(round(10.5 * fscale * s))), bold=False, mono=is_mono)
    f_lane = load_font(max(10, int(round(11.0 * fscale * s))), bold=True, mono=is_mono)
    f_seg = load_font(max(9, int(round(10.0 * fscale * s))), bold=True, mono=is_mono)
    f_lbl = load_font(max(10, int(round(11.5 * fscale * s))), bold=True, mono=is_mono)

    pad_t = 16.0 * s
    title = str(cell.get("label", "")).strip()
    if title:
        tdraw.text((18.0 * s, pad_t), title, fill=rgba(accent_hex, 0.96), font=f_title)
        pad_t += 26.0 * fscale * s

    # Compute left margin from lane labels (+ optional lane icon)
    has_lane_ic = any(ln.get("icon_id") for ln in lanes)
    max_lbl_w = max((float(tdraw.textlength(str(ln.get("label", "")), font=f_lane)) for ln in lanes), default=44.0 * s)
    ax_x = min(cw * 0.34, max(64.0 * s, 22.0 * s + max_lbl_w + (26.0 * s if has_lane_ic else 8.0 * s)))
    ax_r = float(cw) - 20.0 * s
    ax_y = pad_t + 6.0 * s
    ax_b = float(ch) - (42.0 * s if cell.get("xlabel") else 28.0 * s)
    ax_w = max(40.0, ax_r - ax_x)
    ax_h = max(30.0, ax_b - ax_y)

    def to_px(xv: float) -> float:
        return ax_x + ((xv - x0) / max(1e-12, x1 - x0)) * ax_w

    def to_py(yv: float) -> float:
        # Top-down Gantt: lane 0 at top!
        return ax_y + ((yv - y0) / max(1e-12, y1 - y0)) * ax_h

    # Gridlines & X ticks
    x_ticks = compute_axis_ticks(x0, x1, 6, step=cell.get("xstep"))
    if cell.get("grid", True):
        gcol = rgba(muted_hex, 0.16)
        for xt in x_ticks:
            px = to_px(xt)
            tdraw.line([(px, ax_y), (px, ax_b)], fill=gcol, width=max(1, int(round(1.0 * s))))

    # Threshold fills behind bars
    if thresholds:
        render_thresholds_pillow_fills(
            base_img,
            thresholds,
            to_px,
            to_py,
            rgba,
        )
        tdraw = ImageDraw.Draw(base_img)

    # Subtle lane tracks + labels
    bar_rad = max(2, int(round(float(cell.get("bar_radius", 6.0)) * s)))
    alpha_val = float(cell.get("alpha", 0.90))
    show_labels = bool(cell.get("show_labels", True))

    for ln in lanes:
        ly0 = to_py(float(ln["y"]))
        ly1 = to_py(float(ln["y"]) + float(ln["height"]))
        top_r, bot_r = min(ly0, ly1), max(ly0, ly1)
        cy = 0.5 * (top_r + bot_r)
        if cell.get("track", True):
            tdraw.rounded_rectangle(
                [ax_x, top_r, ax_r, bot_r],
                radius=bar_rad,
                fill=rgba(muted_hex, 0.08),
            )
        # Lane label (+ optional icon)
        lbl_txt = _truncate_text_pillow(tdraw, str(ln.get("label", "")), f_lane, ax_x - 24.0 * s)
        tdraw.text((ax_x - 10.0 * s, cy), lbl_txt, fill=rgba(ink_hex, 0.90), font=f_lane, anchor="rm")
        lic_id = ln.get("icon_id")
        if lic_id and lic_id in icons_map:
            draw_icon_on_pillow(base_img, icons_map[lic_id], 18.0 * s, cy, 8.0 * fscale * s, str(ln.get("color", accent_hex)), 1.0)
            tdraw = ImageDraw.Draw(base_img)

        # Segments
        for seg in ln.get("segments") or []:
            sx0 = max(ax_x, to_px(float(seg["start"])))
            sx1 = min(ax_r, to_px(float(seg["start"]) + float(seg["duration"])))
            if sx1 - sx0 < 2.0:
                continue
            scol = str(seg.get("color") or ln.get("color") or accent_hex)
            prog = seg.get("progress")
            base_op = alpha_val * (0.42 if prog is not None else 1.0)
            tdraw.rounded_rectangle(
                [sx0, top_r, sx1, bot_r],
                radius=bar_rad,
                fill=rgba(scol, base_op),
                outline=rgba(lighten_hex(scol, 0.25), 0.78),
                width=max(1, int(round(1.1 * s))),
            )
            if prog is not None and prog > 0.0:
                pw_seg = max(bar_rad * 2.0, (sx1 - sx0) * float(prog))
                tdraw.rounded_rectangle(
                    [sx0, top_r, min(sx1, sx0 + pw_seg), bot_r],
                    radius=bar_rad,
                    fill=rgba(scol, min(1.0, alpha_val)),
                )
            # Segment icon
            sic_id = seg.get("icon_id")
            text_left = sx0 + 8.0 * s
            if sic_id and sic_id in icons_map and (sx1 - sx0) > 22.0 * s:
                ir = min(8.5 * fscale * s, (bot_r - top_r) * 0.34)
                draw_icon_on_pillow(base_img, icons_map[sic_id], sx0 + ir * 1.7 + 4.0 * s, cy, ir, scol, 1.0)
                tdraw = ImageDraw.Draw(base_img)
                text_left = sx0 + ir * 3.2 + 8.0 * s
            # Segment label inside bar
            slbl = str(seg.get("label", "")).strip()
            if show_labels and slbl and (sx1 - text_left) > 28.0 * s:
                clipped = _truncate_text_pillow(tdraw, slbl, f_seg, sx1 - text_left - 6.0 * s)
                tdraw.text((text_left, cy), clipped, fill=rgba("#ffffff", 0.96), font=f_seg, anchor="lm")

    # Milestones (symbols + optional vline + optional icon)
    for ms in milestones:
        mx = to_px(float(ms["x"]))
        my = to_py(float(ms["y"]))
        mcol = str(ms.get("color") or "#f59e0b")
        if ms.get("vline"):
            _draw_dashed_polyline(tdraw, [(mx, ax_y), (mx, ax_b)], rgba(mcol, 0.55), max(1, int(round(1.4 * s))), "dashed", s)
        mic_id = ms.get("icon_id")
        if mic_id and mic_id in icons_map:
            draw_icon_on_pillow(base_img, icons_map[mic_id], mx, my, 8.5 * fscale * s, mcol, 1.0)
            tdraw = ImageDraw.Draw(base_img)
        else:
            _draw_milestone_symbol_pillow(
                tdraw,
                str(ms.get("symbol", "diamond")),
                mx,
                my,
                7.0 * fscale * s,
                rgba(mcol, 0.96),
                rgba("#ffffff", 0.92),
                max(1, int(round(1.5 * s))),
            )
        mlbl = str(ms.get("label", "")).strip()
        if mlbl:
            tw = float(tdraw.textlength(mlbl, font=f_seg))
            bx = max(ax_x + 2.0 * s, min(ax_r - tw - 10.0 * s, mx - tw * 0.5 - 5.0 * s))
            by = max(ax_y + 2.0 * s, my - 21.0 * fscale * s)
            tdraw.rounded_rectangle(
                [bx, by, bx + tw + 10.0 * s, by + 15.0 * fscale * s],
                radius=max(3, int(round(4.0 * s))),
                fill=(15, 23, 42, 226),
                outline=rgba(mcol, 0.82),
                width=max(1, int(round(1.0 * s))),
            )
            tdraw.text((bx + (tw + 10.0 * s) * 0.5, by + 7.5 * fscale * s), mlbl, fill=rgba(mcol, 1.0), font=f_seg, anchor="mm")

    # Threshold overlays above bars
    if thresholds:
        render_thresholds_pillow_overlays(
            base_img,
            thresholds,
            to_px,
            to_py,
            rgba,
            load_font,
            fscale,
            s,
            is_mono,
            _draw_dashed_polyline,
        )
        tdraw = ImageDraw.Draw(base_img)

    # Axis spine & X tick labels
    spine_col = rgba(muted_hex, 0.35)
    tdraw.line([(ax_x, ax_y), (ax_x, ax_b), (ax_r, ax_b)], fill=spine_col, width=max(1, int(round(1.2 * s))))
    for xt in x_ticks:
        px = to_px(xt)
        tdraw.text((px, ax_b + 6.0 * s), format_tick_number(xt), fill=rgba(muted_hex, 0.85), font=f_tick, anchor="ma")
    if cell.get("xlabel"):
        tdraw.text((ax_x + ax_w * 0.5, ax_b + 24.0 * s), str(cell["xlabel"]), fill=rgba(muted_hex, 0.92), font=f_lbl, anchor="ma")


def _render_broken_barh_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    out: list[str] = []
    fscale = float(cs.get("font_scale", 1.0))
    font = html.escape(str(cs.get("font", "Inter, sans-serif")), quote=True)
    is_rev = cs["variant"] == "reverse"
    ink_hex = cs["reverse_ink"] if is_rev else cs["text"]
    muted_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    accent_hex = cs["reverse_ink"] if is_rev else cs["accent"]

    lanes = cell.get("lanes") or []
    milestones = cell.get("milestones") or []
    icons_map = cell.get("icons") or {}
    thresholds = cell.get("thresholds") or []
    x0, x1, y0, y1 = _broken_barh_bounds_from_cell(cell)

    pad_t = ry + 18.0
    title = str(cell.get("label", "")).strip()
    if title:
        out.append(f'    <text x="{rx + 18:.1f}" y="{pad_t + 10:.1f}" fill="{html.escape(accent_hex)}" font-family="{font}" font-size="{13 * fscale:.1f}" font-weight="700">{html.escape(title)}</text>')
        pad_t += 26.0 * fscale

    max_lbl_w = max((len(str(ln.get("label", ""))) * 6.8 * fscale for ln in lanes), default=48.0)
    ax_x = rx + min(rw * 0.34, max(64.0, 24.0 + max_lbl_w))
    ax_r = rx + rw - 20.0
    ax_y = pad_t + 6.0
    ax_b = ry + rh - (40.0 if cell.get("xlabel") else 28.0)
    ax_w = max(40.0, ax_r - ax_x)
    ax_h = max(30.0, ax_b - ax_y)

    def to_px(xv: float) -> float:
        return ax_x + ((xv - x0) / max(1e-12, x1 - x0)) * ax_w

    def to_py(yv: float) -> float:
        return ax_y + ((yv - y0) / max(1e-12, y1 - y0)) * ax_h

    x_ticks = compute_axis_ticks(x0, x1, 6, step=cell.get("xstep"))
    if cell.get("grid", True):
        for xt in x_ticks:
            px = to_px(xt)
            out.append(f'    <line x1="{px:.1f}" y1="{ax_y:.1f}" x2="{px:.1f}" y2="{ax_b:.1f}" stroke="{html.escape(muted_hex)}" stroke-opacity="0.16" stroke-width="1" />')

    if thresholds:
        out.extend(render_thresholds_svg_fills(thresholds, to_px, to_py))

    rad = float(cell.get("bar_radius", 6.0))
    alpha_val = float(cell.get("alpha", 0.90))
    for ln in lanes:
        ly0 = to_py(float(ln["y"]))
        ly1 = to_py(float(ln["y"]) + float(ln["height"]))
        top_r, bot_r = min(ly0, ly1), max(ly0, ly1)
        cy = 0.5 * (top_r + bot_r)
        if cell.get("track", True):
            out.append(f'    <rect x="{ax_x:.1f}" y="{top_r:.1f}" width="{ax_w:.1f}" height="{bot_r - top_r:.1f}" rx="{rad:.1f}" fill="{html.escape(muted_hex)}" fill-opacity="0.08" />')
        out.append(f'    <text x="{ax_x - 10:.1f}" y="{cy:.1f}" text-anchor="end" dominant-baseline="middle" fill="{html.escape(ink_hex)}" font-family="{font}" font-size="{11 * fscale:.1f}" font-weight="600">{html.escape(str(ln.get("label", "")))}</text>')
        for seg in ln.get("segments") or []:
            sx0 = max(ax_x, to_px(float(seg["start"])))
            sx1 = min(ax_r, to_px(float(seg["start"]) + float(seg["duration"])))
            if sx1 - sx0 < 2.0:
                continue
            scol = str(seg.get("color") or ln.get("color") or accent_hex)
            prog = seg.get("progress")
            op = alpha_val * (0.42 if prog is not None else 1.0)
            out.append(f'    <rect x="{sx0:.1f}" y="{top_r:.1f}" width="{sx1 - sx0:.1f}" height="{bot_r - top_r:.1f}" rx="{rad:.1f}" fill="{html.escape(scol)}" fill-opacity="{op:.2f}" />')
            if prog is not None and prog > 0.0:
                out.append(f'    <rect x="{sx0:.1f}" y="{top_r:.1f}" width="{(sx1 - sx0) * float(prog):.1f}" height="{bot_r - top_r:.1f}" rx="{rad:.1f}" fill="{html.escape(scol)}" fill-opacity="{alpha_val:.2f}" />')
            sic_id = seg.get("icon_id")
            if sic_id and sic_id in icons_map and (sx1 - sx0) > 22.0:
                out.append(render_icon_svg_markup(icons_map[sic_id], sx0 + 16.0, cy, 8.0 * fscale, scol, 1.0))
            slbl = str(seg.get("label", "")).strip()
            if cell.get("show_labels", True) and slbl and (sx1 - sx0) > 36.0:
                out.append(f'    <text x="{sx0 + (28.0 if sic_id else 8.0):.1f}" y="{cy:.1f}" dominant-baseline="middle" fill="#ffffff" font-family="{font}" font-size="{10 * fscale:.1f}" font-weight="700">{html.escape(slbl)}</text>')

    for ms in milestones:
        mx, my = to_px(float(ms["x"])), to_py(float(ms["y"]))
        mcol = html.escape(str(ms.get("color") or "#f59e0b"))
        if ms.get("vline"):
            out.append(f'    <line x1="{mx:.1f}" y1="{ax_y:.1f}" x2="{mx:.1f}" y2="{ax_b:.1f}" stroke="{mcol}" stroke-opacity="0.55" stroke-width="1.4" stroke-dasharray="5 4" />')
        r = 7.0 * fscale
        out.append(f'    <polygon points="{mx:.1f},{my - r:.1f} {mx + r:.1f},{my:.1f} {mx:.1f},{my + r:.1f} {mx - r:.1f},{my:.1f}" fill="{mcol}" stroke="#ffffff" stroke-width="1.4" />')

    if thresholds:
        out.extend(render_thresholds_svg_overlays(thresholds, to_px, to_py, ax_x, ax_y, ax_w, ax_h, font, fscale))

    out.append(f'    <polyline points="{ax_x:.1f},{ax_y:.1f} {ax_x:.1f},{ax_b:.1f} {ax_r:.1f},{ax_b:.1f}" fill="none" stroke="{html.escape(muted_hex)}" stroke-opacity="0.35" stroke-width="1.2" />')
    for xt in x_ticks:
        px = to_px(xt)
        out.append(f'    <text x="{px:.1f}" y="{ax_b + 14:.1f}" text-anchor="middle" fill="{html.escape(muted_hex)}" font-family="{font}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(xt))}</text>')
    return out


def _render_broken_barh_tui(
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
    x0, x1, _, _ = _broken_barh_bounds_from_cell(cell)
    lbl_w = min(14, max((len(str(ln.get("label", ""))) for ln in lanes), default=6))
    bar_w = max(10, inner_w - lbl_w - 3)
    for ln in lanes[: max(1, inner_h - len(out) - 1)]:
        row_chars = ["·"] * bar_w
        for seg in ln.get("segments") or []:
            c0 = max(0, min(bar_w - 1, int(round(((float(seg["start"]) - x0) / max(1e-9, x1 - x0)) * (bar_w - 1)))))
            c1 = max(c0, min(bar_w - 1, int(round(((float(seg["start"]) + float(seg["duration"]) - x0) / max(1e-9, x1 - x0)) * (bar_w - 1)))))
            for ci in range(c0, c1 + 1):
                row_chars[ci] = "█"
        col = str(ln.get("color") or "#38bdf8")
        lbl = str(ln.get("label", ""))[:lbl_w].rjust(lbl_w)
        out.append(f"{lbl} │ " + _ansi_fg(col, ansi) + "".join(row_chars) + rst)
    while len(out) < inner_h:
        out.append("")
    return out[:inner_h]


register_chart_renderers(
    "broken_barh",
    pillow=_render_broken_barh_pillow,
    svg=_render_broken_barh_svg,
    tui=_render_broken_barh_tui,
)
