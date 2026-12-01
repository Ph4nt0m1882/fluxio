"""Level-3 2D Hexagonal Density & Aggregation Chart (`Visual` -> `Field2D` -> `Hexbin`) featuring:
- exact pointy-top axial/cube-rounded hexagonal binning (`gridsize=int | (nx, ny)`),
- Sutherland-Hodgman border clipping (`clip_border=True`) so honeycombs sit 100% flush with all 4 plot borders (zero jagged saw-tooth gaps!),
- `stat='count' | 'density' | 'probability' | 'percent'` AND 3rd-variable reductions (`C=..., reduce='mean' | 'sum' | 'median' | 'max' | 'min'`),
- `fx.Icon` badges inside hexagons (`icons={(x, y): icon}`, `icon=..., icon_pos='peak' | (x, y)`, `.add_icon(...)`) that smoothly magnify on hover (`hover_zoom=1.48`),
- dual 2D top-down default & interactive 3D hexagonal basalt column desynchronization (`allow_3d=True`, `view='2d' | '3d'`)."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
import html
import math
import statistics
from typing import Any

from PIL import Image, ImageDraw

from ..icon import Icon, draw_icon_on_pillow, render_icon_svg_markup
from ..theme import MONOSPACE_STACK, resolve_cell_style
from .base import register_chart_renderers
from .braille import _ansi_fg
from .families import (
    Field2D,
    compute_axis_ticks,
    format_tick_number,
    project_field_point_3d,
    sample_field_colormap_hex,
    sample_field_colormap_rgb,
    shade_rgb_hex,
)
from .hist2d import _ansi_bg, _ansi_rgb_fg, _extract_xy_samples, _to_float_seq
from .plot import _truncate_text_pillow

VALID_HEXBIN_STATS = ("count", "density", "probability", "percent")
VALID_HEXBIN_REDUCE = ("mean", "sum", "median", "max", "min")
_SQRT3 = math.sqrt(3.0)


# --- Sutherland-Hodgman Axis-Aligned Rectangle Clipping (Zero Border Gaps!) ---


def _clip_polygon_rect(
    poly: Sequence[tuple[float, float]],
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
) -> list[tuple[float, float]]:
    pts = list(poly)
    if not pts:
        return []

    # 1. Left: x >= x_min
    out: list[tuple[float, float]] = []
    for i in range(len(pts)):
        a, b = pts[i - 1], pts[i]
        in_a, in_b = a[0] >= x_min - 1e-12, b[0] >= x_min - 1e-12
        if in_a and in_b:
            out.append(b)
        elif in_a and not in_b:
            t = (x_min - a[0]) / (b[0] - a[0]) if abs(b[0] - a[0]) > 1e-15 else 0.0
            out.append((x_min, a[1] + t * (b[1] - a[1])))
        elif not in_a and in_b:
            t = (x_min - a[0]) / (b[0] - a[0]) if abs(b[0] - a[0]) > 1e-15 else 0.0
            out.append((x_min, a[1] + t * (b[1] - a[1])))
            out.append(b)
    pts = out
    if not pts:
        return []

    # 2. Right: x <= x_max
    out = []
    for i in range(len(pts)):
        a, b = pts[i - 1], pts[i]
        in_a, in_b = a[0] <= x_max + 1e-12, b[0] <= x_max + 1e-12
        if in_a and in_b:
            out.append(b)
        elif in_a and not in_b:
            t = (x_max - a[0]) / (b[0] - a[0]) if abs(b[0] - a[0]) > 1e-15 else 0.0
            out.append((x_max, a[1] + t * (b[1] - a[1])))
        elif not in_a and in_b:
            t = (x_max - a[0]) / (b[0] - a[0]) if abs(b[0] - a[0]) > 1e-15 else 0.0
            out.append((x_max, a[1] + t * (b[1] - a[1])))
            out.append(b)
    pts = out
    if not pts:
        return []

    # 3. Bottom: y >= y_min
    out = []
    for i in range(len(pts)):
        a, b = pts[i - 1], pts[i]
        in_a, in_b = a[1] >= y_min - 1e-12, b[1] >= y_min - 1e-12
        if in_a and in_b:
            out.append(b)
        elif in_a and not in_b:
            t = (y_min - a[1]) / (b[1] - a[1]) if abs(b[1] - a[1]) > 1e-15 else 0.0
            out.append((a[0] + t * (b[0] - a[0]), y_min))
        elif not in_a and in_b:
            t = (y_min - a[1]) / (b[1] - a[1]) if abs(b[1] - a[1]) > 1e-15 else 0.0
            out.append((a[0] + t * (b[0] - a[0]), y_min))
            out.append(b)
    pts = out
    if not pts:
        return []

    # 4. Top: y <= y_max
    out = []
    for i in range(len(pts)):
        a, b = pts[i - 1], pts[i]
        in_a, in_b = a[1] <= y_max + 1e-12, b[1] <= y_max + 1e-12
        if in_a and in_b:
            out.append(b)
        elif in_a and not in_b:
            t = (y_max - a[1]) / (b[1] - a[1]) if abs(b[1] - a[1]) > 1e-15 else 0.0
            out.append((a[0] + t * (b[0] - a[0]), y_max))
        elif not in_a and in_b:
            t = (y_max - a[1]) / (b[1] - a[1]) if abs(b[1] - a[1]) > 1e-15 else 0.0
            out.append((a[0] + t * (b[0] - a[0]), y_max))
            out.append(b)

    # Deduplicate near-coincident consecutive vertices
    cleaned: list[tuple[float, float]] = []
    for p in out:
        if not cleaned or math.hypot(p[0] - cleaned[-1][0], p[1] - cleaned[-1][1]) > 1e-9:
            cleaned.append(p)
    if len(cleaned) >= 2 and math.hypot(cleaned[0][0] - cleaned[-1][0], cleaned[0][1] - cleaned[-1][1]) <= 1e-9:
        cleaned.pop()
    return cleaned if len(cleaned) >= 3 else []


def _poly_area_and_centroid(pts: Sequence[tuple[float, float]]) -> tuple[float, float, float]:
    n = len(pts)
    if n < 3:
        return (0.0, 0.0, 0.0)
    a2 = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cr = x0 * y1 - x1 * y0
        a2 += cr
        cx += (x0 + x1) * cr
        cy += (y0 + y1) * cr
    if abs(a2) <= 1e-12:
        return (0.0, sum(p[0] for p in pts) / n, sum(p[1] for p in pts) / n)
    return (0.5 * abs(a2), cx / (3.0 * a2), cy / (3.0 * a2))


def _point_to_axial(
    x: float,
    y: float,
    x_min: float,
    y_min: float,
    rx: float,
    ry: float,
) -> tuple[int, int]:
    px = (x - x_min) / rx
    py = (y - y_min) / ry
    qf = (_SQRT3 / 3.0) * px - (1.0 / 3.0) * py
    rf = (2.0 / 3.0) * py
    sf = -qf - rf

    rq = round(qf)
    rr = round(rf)
    rs = round(sf)
    dq = abs(rq - qf)
    dr = abs(rr - rf)
    ds = abs(rs - sf)
    if dq > dr and dq > ds:
        rq = -rr - rs
    elif dr > ds:
        rr = -rq - rs
    return (int(rq), int(rr))


def _axial_center_and_verts(
    q: int,
    r: int,
    x_min: float,
    y_min: float,
    rx: float,
    ry: float,
    shrink: float = 1.0,
) -> tuple[float, float, list[tuple[float, float]]]:
    cx = x_min + rx * _SQRT3 * (q + 0.5 * r)
    cy = y_min + ry * 1.5 * r
    # CCW pointy-top angles: 90°, 150°, 210°, 270°, 330°, 30°
    verts = [
        (
            cx + rx * shrink * math.cos(math.radians(90.0 + 60.0 * k)),
            cy + ry * shrink * math.sin(math.radians(90.0 + 60.0 * k)),
        )
        for k in range(6)
    ]
    return (cx, cy, verts)


def _reduce_values(vals: Sequence[float], mode: str) -> float:
    if not vals:
        return 0.0
    if mode == "sum":
        return sum(vals)
    if mode == "max":
        return max(vals)
    if mode == "min":
        return min(vals)
    if mode == "median":
        return float(statistics.median(vals))
    return sum(vals) / len(vals)


class Hexbin(Field2D):
    """2D hexagonal honeycomb histogram & spatial aggregator (`Visual` -> `Field2D` -> `Hexbin`)
    with flush Sutherland-Hodgman borders, `fx.Icon` hover magnification, and 3D basalt column extrusion."""

    def __init__(
        self,
        x: Any = None,
        y: Any = None,
        *,
        C: Sequence[float] | None = None,
        reduce: str = "mean",
        gridsize: int | tuple[int, int] | Sequence[int] = 16,
        extent: Sequence[float] | None = None,
        density: bool = False,
        stat: str = "count",
        mincnt: int = 1,
        show_empty: bool = False,
        clip_border: bool = True,
        gap: float = 0.03,
        icon: Icon | str | None = None,
        icon_pos: Any = "peak",
        icons: Mapping[tuple[float, float], Icon | str] | Sequence[tuple[Sequence[float], Icon | str]] | None = None,
        icon_size: float | None = None,
        hover_zoom: float = 1.85,
        cmap: str = "viridis",
        colorbar: bool = True,
        colorbar_label: str = "",
        vmin: float | None = None,
        vmax: float | None = None,
        allow_3d: bool = True,
        view: str = "2d",
        elev: float = 38.0,
        azim: float = -52.0,
        zscale: float = 1.0,
        unit: str = "",
        precision: int | None = None,
        alpha: float = 0.96,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = False,
        description: str = "",
        title: str = "",
        subtitle: str = "",
        theme: str = "dark",
        style: Mapping[str, Any] | None = None,
        size: tuple[int, int] = (840, 480),
        fps: int = 60,
        toolbar: bool | dict[str, bool] = True,
        row: int = 0,
        col: int = 0,
        row_span: int = 1,
        col_span: int = 1,
    ) -> None:
        eff_stat = "density" if density else str(stat).strip().lower()
        if eff_stat not in VALID_HEXBIN_STATS:
            raise ValueError(f"Invalid Hexbin stat={stat!r}. Expected one of {VALID_HEXBIN_STATS}.")
        eff_red = str(reduce).strip().lower()
        if eff_red not in VALID_HEXBIN_REDUCE:
            raise ValueError(f"Invalid Hexbin reduce={reduce!r}. Expected one of {VALID_HEXBIN_REDUCE}.")

        if extent is not None and len(extent) == 4:
            xlim = xlim or (float(extent[0]), float(extent[1]))
            ylim = ylim or (float(extent[2]), float(extent[3]))

        super().__init__(
            cmap=cmap,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            vmin=vmin,
            vmax=vmax,
            allow_3d=allow_3d,
            view=view,
            elev=elev,
            azim=azim,
            zscale=zscale,
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel=zlabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            label=card_title,
            description=description,
            color=None,
            title=title,
            subtitle=subtitle,
            theme=theme,
            style=style,
            size=size,
            fps=fps,
            toolbar=toolbar,
            row=row,
            col=col,
            row_span=row_span,
            col_span=col_span,
        )

        if isinstance(gridsize, (int, float)) and not isinstance(gridsize, bool):
            nx = max(2, int(gridsize))
            ny = max(2, int(round(nx * 0.866)))
            self.gridsize: tuple[int, int] = (nx, ny)
        else:
            gs_list = list(gridsize)
            self.gridsize = (max(2, int(gs_list[0])), max(2, int(gs_list[1])))

        self.c_values: list[float] | None = _to_float_seq(C) if C is not None else None
        self.reduce = eff_red
        self.stat = eff_stat
        self.mincnt = 0 if show_empty else max(0, int(mincnt))
        self.show_empty = bool(show_empty) or self.mincnt == 0
        self.clip_border = bool(clip_border)
        self.gap = max(0.0, min(0.32, float(gap)))
        self.icon_size: float | None = max(3.0, float(icon_size)) if icon_size is not None else None
        self.hover_zoom = max(1.0, min(2.8, float(hover_zoom)))
        self.unit = str(unit)
        self.precision = precision
        self.alpha = max(0.05, min(1.0, float(alpha)))

        self._icons_registry: dict[str, Icon] = {}
        self._coord_icons: list[tuple[float, float, Icon, str]] = []
        self._peak_icon: Icon | None = None
        self._peak_mode: str | None = None

        if icon is not None:
            ic_obj = self._coerce_icon(icon)
            if isinstance(icon_pos, str) and icon_pos.strip().lower() in ("peak", "max", "top"):
                self._peak_icon = ic_obj
                self._peak_mode = "peak"
            elif isinstance(icon_pos, Sequence) and len(icon_pos) == 2 and isinstance(icon_pos[0], (int, float)):
                self._coord_icons.append((float(icon_pos[0]), float(icon_pos[1]), ic_obj, ""))

        if icons is not None:
            if isinstance(icons, Mapping):
                for (ix_c, iy_c), ic_v in icons.items():
                    self.add_icon(float(ix_c), float(iy_c), ic_v)
            else:
                for pt_xy, ic_v in icons:
                    self.add_icon(float(pt_xy[0]), float(pt_xy[1]), ic_v)

        self._fn_source: Callable[[float], Any] | None = None
        self._iter_source: Iterator[Any] | None = None
        self._xs: list[float] = []
        self._ys: list[float] = []
        self._last_step_evaluated: int | None = None

        if callable(x) and y is None:
            self._fn_source = x
        elif isinstance(x, Iterator) and y is None:
            self._iter_source = x
        elif x is not None:
            self._xs, self._ys = _extract_xy_samples(x, y)

    def _coerce_icon(self, raw: Icon | str) -> Icon:
        ic = raw if isinstance(raw, Icon) else Icon(str(raw), badge="#ffffff")
        self._icons_registry[ic.id] = ic
        return ic

    def add_icon(self, x: float, y: float, icon: Icon | str, *, label: str = "") -> Hexbin:
        """Pin an `fx.Icon` onto the hexagon containing `(x, y)` (smoothly magnifies on hover!)."""
        ic_obj = self._coerce_icon(icon)
        self._coord_icons.append((float(x), float(y), ic_obj, str(label)))
        return self

    @property
    def is_dynamic(self) -> bool:
        return self._fn_source is not None or self._iter_source is not None

    def set_data(self, x: Any, y: Any = None, *, C: Sequence[float] | None = None) -> Hexbin:
        self._xs, self._ys = _extract_xy_samples(x, y)
        if C is not None:
            self.c_values = _to_float_seq(C)
        self._fn_source = None
        self._iter_source = None
        return self

    def _evaluate_xy(self, t: float = 0.0, step_index: int | None = None) -> tuple[list[float], list[float]]:
        if self._fn_source is not None:
            return _extract_xy_samples(self._fn_source(t), None)
        if self._iter_source is not None:
            if step_index is None or step_index != self._last_step_evaluated:
                self._last_step_evaluated = step_index
                try:
                    self._xs, self._ys = _extract_xy_samples(next(self._iter_source), None)
                except StopIteration:
                    pass
            return (self._xs, self._ys)
        return (self._xs, self._ys)

    def _compile_frame(self, t: float = 0.0, step_index: int | None = None) -> dict[str, Any]:
        xs, ys = self._evaluate_xy(t=t, step_index=step_index)
        c_arr = self.c_values if not self.is_dynamic else None

        f_pts: list[tuple[float, float, float | None]] = []
        for idx in range(min(len(xs), len(ys))):
            xv, yv = xs[idx], ys[idx]
            cv = c_arr[idx] if (c_arr is not None and idx < len(c_arr)) else None
            if math.isfinite(xv) and math.isfinite(yv) and (cv is None or math.isfinite(cv)):
                f_pts.append((xv, yv, cv))

        if f_pts:
            data_x0 = min(p[0] for p in f_pts)
            data_x1 = max(p[0] for p in f_pts)
            data_y0 = min(p[1] for p in f_pts)
            data_y1 = max(p[1] for p in f_pts)
            pad_x = max(1e-6, (data_x1 - data_x0) * 0.04) if data_x1 > data_x0 else 0.5
            pad_y = max(1e-6, (data_y1 - data_y0) * 0.04) if data_y1 > data_y0 else 0.5
        else:
            data_x0, data_x1, pad_x = 0.0, 1.0, 0.0
            data_y0, data_y1, pad_y = 0.0, 1.0, 0.0

        x_min = self.xmin if self.xmin is not None else (data_x0 - pad_x)
        x_max = self.xmax if self.xmax is not None else (data_x1 + pad_x)
        y_min = self.ymin if self.ymin is not None else (data_y0 - pad_y)
        y_max = self.ymax if self.ymax is not None else (data_y1 + pad_y)
        if x_max <= x_min:
            x_max = x_min + 1.0
        if y_max <= y_min:
            y_max = y_min + 1.0

        nx, ny = self.gridsize
        dx = (x_max - x_min) / nx
        rx = dx / _SQRT3
        ry = ((y_max - y_min) / ny) / 1.5
        hex_full_area = 1.5 * _SQRT3 * rx * ry

        buckets_cnt: dict[tuple[int, int], int] = {}
        buckets_c: dict[tuple[int, int], list[float]] = {}
        total_in = 0

        for xv, yv, cv in f_pts:
            if xv < x_min or xv > x_max or yv < y_min or yv > y_max:
                continue
            qr = _point_to_axial(xv, yv, x_min, y_min, rx, ry)
            buckets_cnt[qr] = buckets_cnt.get(qr, 0) + 1
            total_in += 1
            if cv is not None:
                buckets_c.setdefault(qr, []).append(cv)

        # When mincnt == 0 (full-bleed honeycomb), generate +1 ring past all 4 walls so clipping fills 100% of the frame!
        candidate_qrs: set[tuple[int, int]] = set(buckets_cnt.keys())
        if self.mincnt == 0:
            r_lo = -2
            r_hi = int(math.ceil((y_max - y_min) / (1.5 * ry))) + 2
            for rr in range(r_lo, r_hi + 1):
                q_shift = int(math.floor(0.5 * rr))
                for qq in range(-2 - q_shift, nx + 3 - q_shift):
                    candidate_qrs.add((qq, rr))

        # Map pinned icons to their exact `(q, r)` hex cell
        qr_icons: dict[tuple[int, int], tuple[str, str]] = {}
        for ix_c, iy_c, ic_obj, ic_lbl in self._coord_icons:
            qr_ic = _point_to_axial(ix_c, iy_c, x_min, y_min, rx, ry)
            qr_icons[qr_ic] = (ic_obj.id, ic_lbl)
            candidate_qrs.add(qr_ic)

        # In full-bleed mode (mincnt == 0), small gaps > 0 still tile cleanly while border stays flush
        eff_shrink = 1.0 - (self.gap * 0.5 if self.mincnt == 0 else self.gap)
        bins_out: list[dict[str, Any]] = []

        for qr in sorted(candidate_qrs):
            cnt = buckets_cnt.get(qr, 0)
            has_pinned_ic = qr in qr_icons
            if cnt < self.mincnt and not has_pinned_ic:
                continue

            cx, cy, raw_verts = _axial_center_and_verts(qr[0], qr[1], x_min, y_min, rx, ry, eff_shrink)
            if self.clip_border:
                verts = _clip_polygon_rect(raw_verts, x_min, x_max, y_min, y_max)
            else:
                verts = raw_verts
            if len(verts) < 3:
                continue

            vis_area, vcx, vcy = _poly_area_and_centroid(verts)
            if vis_area <= hex_full_area * 0.015:
                continue

            if c_arr is not None:
                c_list = buckets_c.get(qr, [])
                val = _reduce_values(c_list, self.reduce) if c_list else 0.0
            else:
                if self.stat == "density":
                    val = (cnt / (total_in * hex_full_area)) if total_in > 0 else 0.0
                elif self.stat == "probability":
                    val = (cnt / total_in) if total_in > 0 else 0.0
                elif self.stat == "percent":
                    val = (100.0 * cnt / total_in) if total_in > 0 else 0.0
                else:
                    val = float(cnt)

            ic_id, ic_lbl = qr_icons.get(qr, (None, ""))
            bins_out.append(
                {
                    "key": f"{qr[0]}_{qr[1]}",
                    "cx": round(vcx, 6),
                    "cy": round(vcy, 6),
                    "val": round(val, 6),
                    "count": cnt,
                    "verts": [[round(px, 6), round(py, 6)] for px, py in verts],
                    "icon_id": ic_id,
                    "icon_label": ic_lbl,
                }
            )

        if self._peak_icon is not None and bins_out:
            peak_b = max(bins_out, key=lambda b: float(b["val"]))
            if not peak_b.get("icon_id"):
                peak_b["icon_id"] = self._peak_icon.id

        return {
            "x_domain": [round(x_min, 6), round(x_max, 6)],
            "y_domain": [round(y_min, 6), round(y_max, 6)],
            "hex_rx": round(rx, 6),
            "hex_ry": round(ry, 6),
            "total_samples": total_in,
            "hex_bins": bins_out,
        }

    def evaluate_tick_update(self, t: float, *, step_index: int | None = None) -> dict[str, Any]:
        fr = self._compile_frame(t=t, step_index=step_index)
        return {
            "id": self.id,
            "kind": "hexbin",
            **fr,
        }

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any] | None = None,
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 60,
    ) -> dict[str, Any]:
        fr0 = self._compile_frame(t=t, step_index=step_index)
        frames: list[dict[str, Any]] | None = None
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, int(round(bake_duration * fps)))
            frames = [self._compile_frame(t=i / fps, step_index=i) for i in range(n_frames)]

        resolved = (
            resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
            if theme_dict is not None
            else None
        )
        icons_dict = {k: v.to_dict() for k, v in self._icons_registry.items()} if self._icons_registry else None
        def_z = (
            f"{self.reduce.capitalize()}" if self.c_values is not None
            else ("Density" if self.stat == "density" else ("Percent (%)" if self.stat == "percent" else "Count"))
        )

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": "hexbin",
            "label": self.label,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "color": None,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": resolved,
            "cmap": self.cmap,
            "colorbar": self.colorbar,
            "colorbar_label": self.colorbar_label,
            "vmin": self.vmin,
            "vmax": self.vmax,
            "mincnt": self.mincnt,
            "show_empty": self.show_empty,
            "gap": self.gap,
            "stat": self.stat,
            "has_c": self.c_values is not None,
            "reduce": self.reduce,
            "icon_size": self.icon_size,
            "hover_zoom": self.hover_zoom,
            "unit": self.unit,
            "precision": self.precision,
            "alpha": self.alpha,
            "allow_3d": self.allow_3d,
            "view": self.view,
            "elev": self.elev,
            "azim": self.azim,
            "zscale": self.zscale,
            "xlabel": self.xlabel,
            "ylabel": self.ylabel,
            "zlabel": self.zlabel or def_z,
            "xlim": [self.xmin, self.xmax] if (self.xmin is not None and self.xmax is not None) else None,
            "ylim": [self.ymin, self.ymax] if (self.ymin is not None and self.ymax is not None) else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "xstep": self.xstep,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "ystep": self.ystep,
            "grid": self.grid,
            "icons": icons_dict,
            **fr0,
            "frames": frames,
        }


def hexbin(
    x: Any = None,
    y: Any = None,
    *,
    C: Sequence[float] | None = None,
    reduce: str = "mean",
    gridsize: int | tuple[int, int] | Sequence[int] = 16,
    extent: Sequence[float] | None = None,
    density: bool = False,
    stat: str = "count",
    mincnt: int = 1,
    show_empty: bool = False,
    clip_border: bool = True,
    gap: float = 0.03,
    icon: Icon | str | None = None,
    icon_pos: Any = "peak",
    icons: Mapping[tuple[float, float], Icon | str] | Sequence[tuple[Sequence[float], Icon | str]] | None = None,
    icon_size: float | None = None,
    hover_zoom: float = 1.85,
    cmap: str = "viridis",
    colorbar: bool = True,
    colorbar_label: str = "",
    vmin: float | None = None,
    vmax: float | None = None,
    allow_3d: bool = True,
    view: str = "2d",
    elev: float = 38.0,
    azim: float = -52.0,
    zscale: float = 1.0,
    unit: str = "",
    precision: int | None = None,
    alpha: float = 0.96,
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    zlabel: str = "",
    xlim: Sequence[float | None] | None = None,
    ylim: Sequence[float | None] | None = None,
    xmin: float | None = None,
    xmax: float | None = None,
    xstep: float | None = None,
    ymin: float | None = None,
    ymax: float | None = None,
    ystep: float | None = None,
    grid: bool = False,
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    style: Mapping[str, Any] | None = None,
    size: tuple[int, int] = (840, 480),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
) -> Hexbin:
    """Functional alias creating a standalone `Hexbin` chart."""
    return Hexbin(
        x,
        y,
        C=C,
        reduce=reduce,
        gridsize=gridsize,
        extent=extent,
        density=density,
        stat=stat,
        mincnt=mincnt,
        show_empty=show_empty,
        clip_border=clip_border,
        gap=gap,
        icon=icon,
        icon_pos=icon_pos,
        icons=icons,
        icon_size=icon_size,
        hover_zoom=hover_zoom,
        cmap=cmap,
        colorbar=colorbar,
        colorbar_label=colorbar_label,
        vmin=vmin,
        vmax=vmax,
        allow_3d=allow_3d,
        view=view,
        elev=elev,
        azim=azim,
        zscale=zscale,
        unit=unit,
        precision=precision,
        alpha=alpha,
        card_title=card_title,
        xlabel=xlabel,
        ylabel=ylabel,
        zlabel=zlabel,
        xlim=xlim,
        ylim=ylim,
        xmin=xmin,
        xmax=xmax,
        xstep=xstep,
        ymin=ymin,
        ymax=ymax,
        ystep=ystep,
        grid=grid,
        description=description,
        title=title,
        subtitle=subtitle,
        theme=theme,
        style=style,
        size=size,
        fps=fps,
        toolbar=toolbar,
    )


# --- Headless 2D Honeycomb & 3D Basalt Column Renderers (Pillow, SVG & TUI) ---


def _resolve_hexbin_vrange(cell: Mapping[str, Any]) -> tuple[float, float]:
    bins = cell.get("hex_bins") or []
    vals = [float(b.get("val", 0.0)) for b in bins]
    has_c = bool(cell.get("has_c", False))
    v0 = float(cell["vmin"]) if cell.get("vmin") is not None else (min(vals) if (has_c and vals) else 0.0)
    v1 = float(cell["vmax"]) if cell.get("vmax") is not None else (max(vals) if vals else 1.0)
    if v1 <= v0:
        v1 = v0 + 1.0
    return (v0, v1)


def _render_hexbin_pillow(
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
    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()
    zlabel = str(cell.get("zlabel", "")).strip()
    cmap_name = str(cell.get("cmap", "viridis"))
    show_cbar = bool(cell.get("colorbar", True))
    is_3d = bool(cell.get("allow_3d", True)) and str(cell.get("view", "2d")).lower() == "3d"
    elev = float(cell.get("elev", 38.0)) if is_3d else 90.0
    azim = float(cell.get("azim", -52.0)) if is_3d else -90.0
    zscale = float(cell.get("zscale", 1.0))
    alpha = float(cell.get("alpha", 0.96))
    raw_ic_sz = cell.get("icon_size")
    icons_map = cell.get("icons") or {}

    ink_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = cs["reverse_ink"] if is_rev else cs["text"]
    txt_op = float(cs["text_opacity"])

    f_hdr = load_font(int(round(14.0 * fscale * s)), bold=True, mono=is_mono)
    f_tick = load_font(int(round(10.5 * fscale * s)), bold=False, mono=is_mono)
    f_axis = load_font(int(round(11.5 * fscale * s)), bold=True, mono=is_mono)

    pad_x = 20.0 * s
    top_pad = (38.0 if has_header else 16.0) * fscale * s
    bot_pad = ((40.0 if xlabel else 26.0) if not is_3d else 24.0) * fscale * s

    if label:
        fit = _truncate_text_pillow(tdraw, label, f_hdr, cw - pad_x * 2.0)
        tdraw.text((pad_x, 13.0 * fscale * s), fit, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    x_dom = cell.get("x_domain") or [0.0, 1.0]
    y_dom = cell.get("y_domain") or [0.0, 1.0]
    x_min, x_max = float(x_dom[0]), float(x_dom[1])
    y_min, y_max = float(y_dom[0]), float(y_dom[1])
    vmin, vmax = _resolve_hexbin_vrange(cell)
    eps_x, eps_y, eps_z = (x_max - x_min) * 1e-6, (y_max - y_min) * 1e-6, (vmax - vmin) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x_min, x_max, 5, step=cell.get("xstep")) if x_min - eps_x <= t <= x_max + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y_min, y_max, 5, step=cell.get("ystep")) if y_min - eps_y <= t <= y_max + eps_y]
    z_ticks = [t for t in compute_axis_ticks(vmin, vmax, 4) if vmin - eps_z <= t <= vmax + eps_z]
    if not z_ticks or (vmax - z_ticks[-1]) > 0.22 * (vmax - vmin):
        z_ticks.append(round(vmax, 4))

    max_yt_w = max((tdraw.textlength(format_tick_number(t), font=f_tick) for t in y_ticks), default=18.0 * s)
    max_zt_w = max((tdraw.textlength(format_tick_number(t), font=f_tick) for t in z_ticks), default=18.0 * s)
    left_pad = (max_yt_w + (34.0 if ylabel else 18.0) * fscale * s) if not is_3d else 24.0 * fscale * s
    cbar_reserve = (22.0 * fscale * s + max_zt_w + 18.0 * s) if show_cbar else 16.0 * s

    ax_x = left_pad
    ax_y = top_pad
    ax_w = max(40.0 * s, cw - left_pad - cbar_reserve)
    ax_h = max(40.0 * s, ch - top_pad - bot_pad)
    bins = cell.get("hex_bins") or []

    hex_rx_px = (float(cell.get("hex_rx", (x_max - x_min) / 20.0)) / (x_max - x_min)) * ax_w
    hex_ry_px = (float(cell.get("hex_ry", (y_max - y_min) / 20.0)) / (y_max - y_min)) * ax_h
    hex_in_r = min(hex_rx_px, hex_ry_px) * 0.866
    ic_base_sz = (float(raw_ic_sz) * s) if raw_ic_sz is not None else max(3.5 * s, hex_in_r * 0.56)

    if not is_3d:
        pw_i, ph_i = max(4, int(round(ax_w))), max(4, int(round(ax_h)))
        plot_layer = Image.new("RGBA", (pw_i, ph_i), rgba("#090d16" if not is_rev else cs["reverse_ink"], 0.34 if not is_rev else 0.08))
        pdraw = ImageDraw.Draw(plot_layer)

        def to_lx(xv: float) -> float:
            return ((xv - x_min) / (x_max - x_min)) * ax_w

        def to_ly(yv: float) -> float:
            return ax_h - ((yv - y_min) / (y_max - y_min)) * ax_h

        for b in bins:
            val = float(b.get("val", 0.0))
            col_hex = sample_field_colormap_hex((val - vmin) / (vmax - vmin), cmap_name)
            pts = [(to_lx(float(p[0])), to_ly(float(p[1]))) for p in (b.get("verts") or [])]
            if len(pts) >= 3:
                pdraw.polygon(pts, fill=rgba(col_hex, alpha), outline=rgba("#090d16", 0.38))

        for b in bins:
            ic_id = b.get("icon_id")
            if ic_id and ic_id in icons_map:
                val = float(b.get("val", 0.0))
                col_hex = sample_field_colormap_hex((val - vmin) / (vmax - vmin), cmap_name)
                draw_icon_on_pillow(
                    plot_layer,
                    icons_map[ic_id],
                    to_lx(float(b["cx"])),
                    to_ly(float(b["cy"])),
                    ic_base_sz,
                    col_hex,
                    1.0,
                )

        tdraw._image.alpha_composite(plot_layer, dest=(int(round(ax_x)), int(round(ax_y))))  # type: ignore[attr-defined]
        sp_col = rgba(ink_hex, 0.40)
        tdraw.rectangle([ax_x, ax_y, ax_x + ax_w, ax_y + ax_h], outline=sp_col, width=max(1, int(round(1.2 * s))))
        for xt in x_ticks:
            px = ax_x + ((xt - x_min) / (x_max - x_min)) * ax_w
            tdraw.text((px, ax_y + ax_h + 6.0 * s), format_tick_number(xt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")
        for yt in y_ticks:
            py = ax_y + ax_h - ((yt - y_min) / (y_max - y_min)) * ax_h
            tdraw.text((ax_x - 7.0 * s, py), format_tick_number(yt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")
        if xlabel:
            tdraw.text((ax_x + ax_w * 0.5, ax_y + ax_h + 23.0 * fscale * s), xlabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.1)), font=f_axis, anchor="mt")
        if ylabel:
            yl_im = Image.new("RGBA", (int(max(20, ax_h)), int(round(20 * fscale * s))), (0, 0, 0, 0))
            ImageDraw.Draw(yl_im).text((yl_im.width * 0.5, yl_im.height * 0.5), ylabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.1)), font=f_axis, anchor="mm")
            rot = yl_im.rotate(90, expand=True)
            tdraw._image.alpha_composite(rot, dest=(max(2, int(round(ax_x - max_yt_w - 24.0 * fscale * s))), int(round(ax_y + (ax_h - rot.height) * 0.5))))  # type: ignore[attr-defined]
    else:
        def proj(u: float, v: float, hn: float) -> tuple[float, float]:
            return project_field_point_3d(u, v, hn, ax_x, ax_y, ax_w, ax_h, elev, azim, zscale)

        floor_pts = [proj(-0.5, -0.5, 0.0), proj(0.5, -0.5, 0.0), proj(0.5, 0.5, 0.0), proj(-0.5, 0.5, 0.0)]
        tdraw.polygon(floor_pts, fill=rgba("#090d16", 0.44), outline=rgba(ink_hex, 0.36))

        phi = math.radians(azim + 90.0)
        sin_p, cos_p = math.sin(phi), math.cos(phi)
        zx_u = -0.5 if cos_p >= 0 else 0.5
        zy_v = 0.5 if sin_p >= 0 else -0.5
        tdraw.line([proj(zx_u, zy_v, 0.0), proj(zx_u, zy_v, 1.0)], fill=rgba(ink_hex, 0.42), width=max(1, int(round(1.2 * s))))
        for zt in z_ticks:
            zn = max(0.0, min(1.0, (zt - vmin) / (vmax - vmin)))
            zp = proj(zx_u, zy_v, zn)
            tdraw.text((zp[0] - 6.0 * s, zp[1]), format_tick_number(zt), fill=rgba(ink_hex, ink_op * 0.9), font=f_tick, anchor="rm")

        def _depth_key(b_item: Mapping[str, Any]) -> float:
            uc = (float(b_item["cx"]) - x_min) / (x_max - x_min) - 0.5
            vc = (float(b_item["cy"]) - y_min) / (y_max - y_min) - 0.5
            return -(uc * sin_p + vc * cos_p)

        ordered_bins = sorted(bins, key=_depth_key)
        rim_col = rgba("#090d16", 0.52)

        for b in ordered_bins:
            val = float(b.get("val", 0.0))
            norm_t = (val - vmin) / (vmax - vmin)
            hn = max(0.0, min(1.0, norm_t))
            rgb_top = sample_field_colormap_rgb(norm_t, cmap_name)
            uv_verts = [
                ((float(p[0]) - x_min) / (x_max - x_min) - 0.5, (float(p[1]) - y_min) / (y_max - y_min) - 0.5)
                for p in (b.get("verts") or [])
            ]
            m = len(uv_verts)
            if m < 3:
                continue

            if hn > 1e-4:
                for k in range(m):
                    ua, va = uv_verts[k]
                    ub, vb = uv_verts[(k + 1) % m]
                    nu = vb - va
                    nv = -(ub - ua)
                    if nu * sin_p + nv * cos_p < 0.0:
                        n_len = max(1e-9, math.hypot(nu, nv))
                        shade = 0.50 + 0.34 * max(0.0, (-nu * cos_p + nv * sin_p) / n_len)
                        wall_q = [proj(ua, va, 0.0), proj(ub, vb, 0.0), proj(ub, vb, hn), proj(ua, va, hn)]
                        tdraw.polygon(wall_q, fill=rgba(shade_rgb_hex(rgb_top, shade), alpha), outline=rim_col)

            top_q = [proj(u, v, hn) for u, v in uv_verts]
            tdraw.polygon(top_q, fill=rgba(shade_rgb_hex(rgb_top, 1.0), alpha), outline=rim_col)

            ic_id = b.get("icon_id")
            if ic_id and ic_id in icons_map:
                uc = (float(b["cx"]) - x_min) / (x_max - x_min) - 0.5
                vc = (float(b["cy"]) - y_min) / (y_max - y_min) - 0.5
                tc = proj(uc, vc, hn)
                draw_icon_on_pillow(
                    tdraw._image,  # type: ignore[attr-defined]
                    icons_map[ic_id],
                    tc[0],
                    tc[1],
                    ic_base_sz * 0.78,
                    shade_rgb_hex(rgb_top, 1.0),
                    1.0,
                )

        if xlabel:
            tdraw.text(proj(0.0, -0.58 if cos_p >= 0 else 0.58, 0.0), xlabel, fill=rgba(ink_hex, ink_op), font=f_axis, anchor="mt")
        if ylabel:
            tdraw.text(proj(-0.58 if sin_p >= 0 else 0.58, 0.0, 0.0), ylabel, fill=rgba(ink_hex, ink_op), font=f_axis, anchor="mt")
        if zlabel:
            tdraw.text(proj(zx_u, zy_v, 1.08), zlabel, fill=rgba(ink_hex, ink_op), font=f_axis, anchor="mb")

    if show_cbar:
        cb_x = ax_x + ax_w + 12.0 * fscale * s
        cb_w = 11.0 * fscale * s
        cb_y = ax_y + 4.0 * s
        cb_h = max(30.0 * s, ax_h - 8.0 * s)
        n_steps = 48
        for i in range(n_steps):
            t_c = 1.0 - (i + 0.5) / n_steps
            sy0 = cb_y + (i / n_steps) * cb_h
            sy1 = cb_y + ((i + 1) / n_steps) * cb_h + 0.8
            tdraw.rectangle([cb_x, sy0, cb_x + cb_w, sy1], fill=rgba(sample_field_colormap_hex(t_c, cmap_name), 1.0))
        tdraw.rectangle([cb_x, cb_y, cb_x + cb_w, cb_y + cb_h], outline=rgba(ink_hex, 0.38), width=max(1, int(round(s))))
        for zt in z_ticks:
            zn = (zt - vmin) / (vmax - vmin)
            zy = cb_y + cb_h - zn * cb_h
            tdraw.text((cb_x + cb_w + 5.0 * s, zy), format_tick_number(zt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="lm")


def _render_hexbin_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    fam_esc = html.escape(MONOSPACE_STACK if is_mono else cs["font"], quote=True)
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()
    zlabel = str(cell.get("zlabel", "")).strip()
    cmap_name = str(cell.get("cmap", "viridis"))
    show_cbar = bool(cell.get("colorbar", True))
    is_3d = bool(cell.get("allow_3d", True)) and str(cell.get("view", "2d")).lower() == "3d"
    elev = float(cell.get("elev", 38.0)) if is_3d else 90.0
    azim = float(cell.get("azim", -52.0)) if is_3d else -90.0
    zscale = float(cell.get("zscale", 1.0))
    alpha = float(cell.get("alpha", 0.96))
    raw_ic_sz_svg = cell.get("icon_size")
    icons_map = cell.get("icons") or {}

    ink_hex = html.escape(cs["reverse_ink"] if is_rev else cs["muted"])
    txt_hex = html.escape(cs["reverse_ink"] if is_rev else cs["text"])

    x_dom = cell.get("x_domain") or [0.0, 1.0]
    y_dom = cell.get("y_domain") or [0.0, 1.0]
    x_min, x_max = float(x_dom[0]), float(x_dom[1])
    y_min, y_max = float(y_dom[0]), float(y_dom[1])
    vmin, vmax = _resolve_hexbin_vrange(cell)
    eps_x, eps_y, eps_z = (x_max - x_min) * 1e-6, (y_max - y_min) * 1e-6, (vmax - vmin) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x_min, x_max, 5, step=cell.get("xstep")) if x_min - eps_x <= t <= x_max + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y_min, y_max, 5, step=cell.get("ystep")) if y_min - eps_y <= t <= y_max + eps_y]
    z_ticks = [t for t in compute_axis_ticks(vmin, vmax, 4) if vmin - eps_z <= t <= vmax + eps_z]
    if not z_ticks or (vmax - z_ticks[-1]) > 0.22 * (vmax - vmin):
        z_ticks.append(round(vmax, 4))

    left_pad = (56.0 if ylabel else 42.0) * fscale if not is_3d else 24.0 * fscale
    cbar_reserve = 58.0 * fscale if show_cbar else 16.0
    top_pad = (38.0 if has_header else 16.0) * fscale
    bot_pad = ((40.0 if xlabel else 26.0) if not is_3d else 24.0) * fscale

    ax_x = rx + left_pad
    ax_y = ry + top_pad
    ax_w = max(40.0, rw - left_pad - cbar_reserve)
    ax_h = max(40.0, rh - top_pad - bot_pad)
    bins = cell.get("hex_bins") or []

    hex_rx_svg = (float(cell.get("hex_rx", (x_max - x_min) / 20.0)) / (x_max - x_min)) * ax_w
    hex_ry_svg = (float(cell.get("hex_ry", (y_max - y_min) / 20.0)) / (y_max - y_min)) * ax_h
    ic_base_sz = float(raw_ic_sz_svg) if raw_ic_sz_svg is not None else max(3.5, min(hex_rx_svg, hex_ry_svg) * 0.866 * 0.56)

    out: list[str] = []
    if label:
        out.append(
            f'  <text x="{rx + 20.0:.1f}" y="{ry + 13.0 * fscale + 11.0 * fscale:.1f}" '
            f'fill="{txt_hex}" font-family="{fam_esc}" font-size="{14.0 * fscale:.1f}" font-weight="700">{html.escape(label)}</text>'
        )

    if not is_3d:
        out.append(f'  <rect x="{ax_x:.2f}" y="{ax_y:.2f}" width="{ax_w:.2f}" height="{ax_h:.2f}" fill="#090d16" fill-opacity="0.34" />')

        def to_sx(xv: float) -> float:
            return ax_x + ((xv - x_min) / (x_max - x_min)) * ax_w

        def to_sy(yv: float) -> float:
            return ax_y + ax_h - ((yv - y_min) / (y_max - y_min)) * ax_h

        for b in bins:
            val = float(b.get("val", 0.0))
            col_hex = sample_field_colormap_hex((val - vmin) / (vmax - vmin), cmap_name)
            pts_s = " ".join(f"{to_sx(float(p[0])):.2f},{to_sy(float(p[1])):.2f}" for p in (b.get("verts") or []))
            if pts_s:
                out.append(f'  <polygon points="{pts_s}" fill="{col_hex}" fill-opacity="{alpha:.2f}" stroke="#090d16" stroke-opacity="0.38" stroke-width="0.6" />')

        for b in bins:
            ic_id = b.get("icon_id")
            if ic_id and ic_id in icons_map:
                val = float(b.get("val", 0.0))
                col_hex = sample_field_colormap_hex((val - vmin) / (vmax - vmin), cmap_name)
                out.append(render_icon_svg_markup(icons_map[ic_id], to_sx(float(b["cx"])), to_sy(float(b["cy"])), ic_base_sz, col_hex, 1.0))

        out.append(f'  <rect x="{ax_x:.1f}" y="{ax_y:.1f}" width="{ax_w:.1f}" height="{ax_h:.1f}" fill="none" stroke="{ink_hex}" stroke-opacity="0.4" stroke-width="1.2" />')
        for xt in x_ticks:
            out.append(f'  <text x="{to_sx(xt):.1f}" y="{ax_y + ax_h + 15.0 * fscale:.1f}" text-anchor="middle" fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(xt))}</text>')
        for yt in y_ticks:
            out.append(f'  <text x="{ax_x - 7.0:.1f}" y="{to_sy(yt):.1f}" text-anchor="end" dominant-baseline="middle" fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(yt))}</text>')
        if xlabel:
            out.append(f'  <text x="{ax_x + ax_w * 0.5:.1f}" y="{ax_y + ax_h + 31.0 * fscale:.1f}" text-anchor="middle" fill="{ink_hex}" font-family="{fam_esc}" font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(xlabel)}</text>')
    else:
        def proj(u: float, v: float, hn: float) -> tuple[float, float]:
            return project_field_point_3d(u, v, hn, ax_x, ax_y, ax_w, ax_h, elev, azim, zscale)

        fl_pts = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in (proj(-0.5, -0.5, 0.0), proj(0.5, -0.5, 0.0), proj(0.5, 0.5, 0.0), proj(-0.5, 0.5, 0.0)))
        out.append(f'  <polygon points="{fl_pts}" fill="#090d16" fill-opacity="0.44" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1" />')

        phi = math.radians(azim + 90.0)
        sin_p, cos_p = math.sin(phi), math.cos(phi)

        def _depth_key(b_item: Mapping[str, Any]) -> float:
            uc = (float(b_item["cx"]) - x_min) / (x_max - x_min) - 0.5
            vc = (float(b_item["cy"]) - y_min) / (y_max - y_min) - 0.5
            return -(uc * sin_p + vc * cos_p)

        for b in sorted(bins, key=_depth_key):
            val = float(b.get("val", 0.0))
            norm_t = (val - vmin) / (vmax - vmin)
            hn = max(0.0, min(1.0, norm_t))
            rgb_top = sample_field_colormap_rgb(norm_t, cmap_name)
            uv_verts = [
                ((float(p[0]) - x_min) / (x_max - x_min) - 0.5, (float(p[1]) - y_min) / (y_max - y_min) - 0.5)
                for p in (b.get("verts") or [])
            ]
            m = len(uv_verts)
            if m < 3:
                continue

            if hn > 1e-4:
                for k in range(m):
                    ua, va = uv_verts[k]
                    ub, vb = uv_verts[(k + 1) % m]
                    nu, nv = vb - va, -(ub - ua)
                    if nu * sin_p + nv * cos_p < 0.0:
                        n_len = max(1e-9, math.hypot(nu, nv))
                        shade = 0.50 + 0.34 * max(0.0, (-nu * cos_p + nv * sin_p) / n_len)
                        wq = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in (proj(ua, va, 0.0), proj(ub, vb, 0.0), proj(ub, vb, hn), proj(ua, va, hn)))
                        out.append(f'  <polygon points="{wq}" fill="{shade_rgb_hex(rgb_top, shade)}" fill-opacity="{alpha:.2f}" stroke="#090d16" stroke-opacity="0.5" stroke-width="0.55" />')

            tq = " ".join(f"{proj(u, v, hn)[0]:.2f},{proj(u, v, hn)[1]:.2f}" for u, v in uv_verts)
            out.append(f'  <polygon points="{tq}" fill="{shade_rgb_hex(rgb_top, 1.0)}" fill-opacity="{alpha:.2f}" stroke="#090d16" stroke-opacity="0.5" stroke-width="0.55" />')

            ic_id = b.get("icon_id")
            if ic_id and ic_id in icons_map:
                uc = (float(b["cx"]) - x_min) / (x_max - x_min) - 0.5
                vc = (float(b["cy"]) - y_min) / (y_max - y_min) - 0.5
                tc = proj(uc, vc, hn)
                out.append(render_icon_svg_markup(icons_map[ic_id], tc[0], tc[1], ic_base_sz * 0.78, shade_rgb_hex(rgb_top, 1.0), 1.0))

        if zlabel:
            zx_u = -0.5 if cos_p >= 0 else 0.5
            zy_v = 0.5 if sin_p >= 0 else -0.5
            zp = proj(zx_u, zy_v, 1.08)
            out.append(f'  <text x="{zp[0]:.1f}" y="{zp[1]:.1f}" text-anchor="middle" fill="{ink_hex}" font-family="{fam_esc}" font-size="{11.0 * fscale:.1f}" font-weight="600">{html.escape(zlabel)}</text>')

    if show_cbar:
        cb_x = ax_x + ax_w + 12.0 * fscale
        cb_w = 10.0 * fscale
        cb_y = ax_y + 4.0
        cb_h = max(30.0, ax_h - 8.0)
        grad_id = f"cbh_{html.escape(str(cell.get('id', 'hex')))}"
        stops_svg = [f'<stop offset="{(k / 8.0) * 100:.1f}%" stop-color="{sample_field_colormap_hex(1.0 - k / 8.0, cmap_name)}" />' for k in range(9)]
        out.append(f'  <defs><linearGradient id="{grad_id}" x1="0" y1="0" x2="0" y2="1">{"".join(stops_svg)}</linearGradient></defs>')
        out.append(f'  <rect x="{cb_x:.1f}" y="{cb_y:.1f}" width="{cb_w:.1f}" height="{cb_h:.1f}" rx="2" fill="url(#{grad_id})" stroke="{ink_hex}" stroke-opacity="0.35" />')
        for zt in z_ticks:
            zn = (zt - vmin) / (vmax - vmin)
            zy = cb_y + cb_h - zn * cb_h
            out.append(f'  <text x="{cb_x + cb_w + 5.0:.1f}" y="{zy:.1f}" dominant-baseline="middle" fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.0 * fscale:.1f}">{html.escape(format_tick_number(zt))}</text>')
    return out


def _render_hexbin_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(helpers.get("ansi", True))
    cs = cell.get("resolved_style") or {"text": "#f8fafc", "muted": "#94a3b8"}
    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    view_mode = str(cell.get("view", "2d")).upper()
    cmap_name = str(cell.get("cmap", "viridis"))
    rst = "\x1b[0m" if ansi else ""

    if label:
        badge = f" [{view_mode}]" if cell.get("allow_3d", True) else ""
        hdr = f" {label}{badge}"[:inner_w]
        lines.append(f"{_ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}" if ansi else f"{hdr:<{inner_w}}")

    x_dom = cell.get("x_domain") or [0.0, 1.0]
    y_dom = cell.get("y_domain") or [0.0, 1.0]
    x_min, x_max = float(x_dom[0]), float(x_dom[1])
    y_min, y_max = float(y_dom[0]), float(y_dom[1])
    rx_h = max(1e-6, float(cell.get("hex_rx", (x_max - x_min) / 20.0)))
    ry_h = max(1e-6, float(cell.get("hex_ry", (y_max - y_min) / 20.0)))
    vmin, vmax = _resolve_hexbin_vrange(cell)

    val_by_key = {str(b["key"]): float(b["val"]) for b in (cell.get("hex_bins") or [])}
    yl_w = 7
    plot_w = max(8, inner_w - yl_w - 2)
    avail_rows = max(3, inner_h - len(lines) - 2)
    m_seq = _ansi_fg(cs["muted"], ansi)

    if ansi:
        pix_h = avail_rows * 2
        bg_empty = (12, 17, 29)
        for r_char in range(avail_rows):
            yv_lbl = y_max - (r_char / max(1, avail_rows - 1)) * (y_max - y_min)
            y_str = f"{format_tick_number(yv_lbl):>{yl_w - 1}}│" if r_char in (0, avail_rows // 2, avail_rows - 1) else f"{'':>{yl_w - 1}}│"
            row_buf = [f"{m_seq}{y_str}{rst}"]
            yt = y_max - ((r_char * 2 + 0.5) / pix_h) * (y_max - y_min)
            yb = y_max - ((r_char * 2 + 1.5) / pix_h) * (y_max - y_min)
            for cx in range(plot_w):
                xv = x_min + ((cx + 0.5) / plot_w) * (x_max - x_min)
                qt, rt = _point_to_axial(xv, yt, x_min, y_min, rx_h, ry_h)
                qb, rb = _point_to_axial(xv, yb, x_min, y_min, rx_h, ry_h)
                vt = val_by_key.get(f"{qt}_{rt}")
                vb = val_by_key.get(f"{qb}_{rb}")
                ct = sample_field_colormap_rgb((vt - vmin) / (vmax - vmin), cmap_name) if vt is not None else bg_empty
                cb = sample_field_colormap_rgb((vb - vmin) / (vmax - vmin), cmap_name) if vb is not None else bg_empty
                row_buf.append(f"{_ansi_rgb_fg(*ct)}{_ansi_bg(*cb)}▀")
            row_buf.append(rst)
            lines.append("".join(row_buf))
    else:
        shades = " ·░▒▓█"
        for r_char in range(avail_rows):
            yv = y_max - ((r_char + 0.5) / avail_rows) * (y_max - y_min)
            y_str = f"{format_tick_number(yv):>{yl_w - 1}}│" if r_char in (0, avail_rows // 2, avail_rows - 1) else f"{'':>{yl_w - 1}}│"
            chars = []
            for cx in range(plot_w):
                xv = x_min + ((cx + 0.5) / plot_w) * (x_max - x_min)
                qq, rr = _point_to_axial(xv, yv, x_min, y_min, rx_h, ry_h)
                v = val_by_key.get(f"{qq}_{rr}")
                if v is None:
                    chars.append(" ")
                else:
                    si = max(1, min(len(shades) - 1, int(round(((v - vmin) / (vmax - vmin)) * (len(shades) - 1)))))
                    chars.append(shades[si])
            lines.append(f"{y_str}{''.join(chars)}"[:inner_w].ljust(inner_w))

    x0_s, x1_s = format_tick_number(x_min), format_tick_number(x_max)
    cb_s = f"⬡[{format_tick_number(vmin)}..{format_tick_number(vmax)}]"
    foot_sp = max(1, plot_w - len(x0_s) - len(x1_s) - len(cb_s))
    foot = f"{'':>{yl_w}}{x0_s}{' ' * (foot_sp // 2)}{cb_s}{' ' * (foot_sp - foot_sp // 2)}{x1_s}"[:inner_w]
    lines.append(f"{m_seq}{foot:<{inner_w}}{rst}" if ansi else f"{foot:<{inner_w}}")

    while len(lines) < inner_h:
        lines.append(" " * inner_w)
    return lines[:inner_h]


register_chart_renderers(
    "hexbin",
    pillow=_render_hexbin_pillow,
    svg=_render_hexbin_svg,
    tui=_render_hexbin_tui,
)
