"""Level-3 `Tricontour(Field2D)` visualization: unstructured marching-triangles isolines & filled bands."""

from __future__ import annotations

import html
import math
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from PIL import ImageDraw

from ..theme import resolve_cell_style, resolve_theme
from ._common import DynamicSourceBuffer
from ._field2d_render import (
    Field2DPillowFrame,
    Field2DSvgFrame,
    render_field2d_halfblock_tui,
    render_field2d_pillow_scaffold,
    render_field2d_svg_scaffold,
)
from .base import register_chart_renderers
from .contour import (
    _clip_poly_halfspace,
    _compute_contour_levels,
    _pick_label_anchor,
    _stitch_contour_segments,
)
from .families import Field2D, format_tick_number, sample_field_colormap_hex
from .triplot import _delaunay_triangulate, _to_float_list


def _marching_triangles_level(
    xs: list[float],
    ys: list[float],
    zs: list[float],
    triangles: list[list[int]],
    level: float,
) -> list[list[list[float]]]:
    """Extract stitched isoline polylines for scalar `level` across an unstructured triangle mesh."""
    segments: list[tuple[tuple[float, float], tuple[float, float]]] = []

    def _interp(ax: float, ay: float, az: float, bx: float, by: float, bz: float) -> tuple[float, float]:
        dv = bz - az
        t = 0.5 if abs(dv) < 1e-12 else max(0.0, min(1.0, (level - az) / dv))
        return (ax + t * (bx - ax), ay + t * (by - ay))

    for a, b, c in triangles:
        za, zb, zc = zs[a], zs[b], zs[c]
        above_a = za >= level
        above_b = zb >= level
        above_c = zc >= level
        n_above = int(above_a) + int(above_b) + int(above_c)
        if n_above == 0 or n_above == 3:
            continue
        pts: list[tuple[float, float]] = []
        if above_a != above_b:
            pts.append(_interp(xs[a], ys[a], za, xs[b], ys[b], zb))
        if above_b != above_c:
            pts.append(_interp(xs[b], ys[b], zb, xs[c], ys[c], zc))
        if above_c != above_a:
            pts.append(_interp(xs[c], ys[c], zc, xs[a], ys[a], za))
        if len(pts) == 2:
            segments.append((pts[0], pts[1]))

    x_span = max(1e-9, max(xs) - min(xs))
    y_span = max(1e-9, max(ys) - min(ys))
    eps = 1e-4 * min(x_span, y_span) / max(2.0, math.sqrt(len(triangles)))
    return _stitch_contour_segments(segments, eps=eps)


def _iter_tri_filled_bands(
    xs: list[float],
    ys: list[float],
    zs: list[float],
    triangles: list[list[int]],
    levels: list[float],
) -> Iterator[tuple[int, list[tuple[float, float]]]]:
    """Yield `(band_idx, [(x, y), ...])` convex polygons by clipping each mesh triangle to `[lo, hi]`."""
    n_bands = len(levels) - 1
    if n_bands < 1:
        return
    for a, b, c in triangles:
        tri = [
            (xs[a], ys[a], zs[a]),
            (xs[b], ys[b], zs[b]),
            (xs[c], ys[c], zs[c]),
        ]
        t_min = min(zs[a], zs[b], zs[c])
        t_max = max(zs[a], zs[b], zs[c])
        for b_idx in range(n_bands):
            lo = levels[b_idx]
            hi = levels[b_idx + 1]
            if t_max < lo or t_min > hi:
                continue
            poly = _clip_poly_halfspace(tri, lo, keep_gte=True)
            if len(poly) >= 3:
                poly = _clip_poly_halfspace(poly, hi, keep_gte=False)
            if len(poly) >= 3:
                yield b_idx, [(p[0], p[1]) for p in poly]


def _barycentric_sample(
    px: float,
    py: float,
    xs: list[float],
    ys: list[float],
    zs: list[float],
    triangles: list[list[int]],
) -> float | None:
    for a, b, c in triangles:
        x0, y0 = xs[a], ys[a]
        x1, y1 = xs[b], ys[b]
        x2, y2 = xs[c], ys[c]
        det = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
        if abs(det) < 1e-12:
            continue
        w0 = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / det
        w1 = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / det
        w2 = 1.0 - w0 - w1
        if w0 >= -1e-6 and w1 >= -1e-6 and w2 >= -1e-6:
            return w0 * zs[a] + w1 * zs[b] + w2 * zs[c]
    return None


class Tricontour(Field2D):
    """Unstructured 2D triangular contour isolines (`tricontour`) and filled bands (`tricontourf`).

    Automatically computes a Bowyer-Watson Delaunay triangulation when `triangles=None`.
    """

    def __init__(
        self,
        x: Any,
        y: Any = None,
        z: Any = None,
        triangles: Sequence[Sequence[int]] | None = None,
        *,
        levels: int | Sequence[float] = 10,
        fill: bool = False,
        lines: bool | None = None,
        clabel: bool = False,
        show_mesh: bool = False,
        show_points: bool = False,
        cmap: str = "viridis",
        line_color: str | None = None,
        linewidth: float = 1.5,
        alpha: float = 0.92,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool = True,
        colorbar_label: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: tuple[float, float] | None = None,
        ylim: tuple[float, float] | None = None,
        show_grid: bool = True,
        card_title: str = "",
        card_subtitle: str = "",
        title: str = "",
        theme: str = "dark",
        size: tuple[int, int] = (720, 440),
        fps: int = 20,
        no_bg: bool = False,
        frameless: bool = False,
        row_span: int = 1,
        col_span: int = 1,
    ) -> None:
        super().__init__(
            title=title or card_title,
            theme=theme,
            size=size,
            fps=fps,
            allow_3d=False,
            view="2d",
            cmap=cmap,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            xlabel=xlabel,
            ylabel=ylabel,
            xlim=xlim,
            ylim=ylim,
            grid=show_grid,
            label=card_title,
            description=card_subtitle,
            row_span=row_span,
            col_span=col_span,
        )
        if no_bg or frameless:
            self.style(no_bg=no_bg or None, frameless=frameless or None)

        self._triangles_arg = triangles
        self._levels_arg = levels
        self.fill = bool(fill)
        self.lines = (not self.fill) if lines is None else bool(lines)
        self.clabel = bool(clabel)
        self.show_mesh = bool(show_mesh)
        self.show_points = bool(show_points)
        self.line_color = line_color
        self.linewidth = max(0.5, float(linewidth))
        self.alpha = max(0.1, min(1.0, float(alpha)))
        self.vmin = float(vmin) if vmin is not None else None
        self.vmax = float(vmax) if vmax is not None else None

        self._source = DynamicSourceBuffer()
        self._static_xyz: tuple[Any, Any, Any] | None = None
        if callable(x):
            self._source.bind_callable(x)
        elif isinstance(x, Iterator):
            self._source.bind_iterator(x)
        else:
            if y is None or z is None:
                raise ValueError("Tricontour requires `(x, y, z)` sequences or a dynamic callable/generator.")
            self._static_xyz = (x, y, z)
            self._compile_frame(0.0, 0)

    @property
    def is_dynamic(self) -> bool:
        return self._source.is_active

    def reset_cursor(self) -> None:
        self._source.reset()

    def _compile_frame(self, t: float = 0.0, step_index: int | None = 0) -> dict[str, Any]:
        if self._source.is_active:
            raw = self._source.evaluate(t, step_index)
            if isinstance(raw, tuple) and len(raw) == 3:
                x_raw, y_raw, z_raw = raw
                tris_raw = self._triangles_arg
            elif isinstance(raw, tuple) and len(raw) == 4:
                x_raw, y_raw, z_raw, tris_raw = raw
            else:
                raise ValueError("Dynamic Tricontour source must return `(x, y, z)` or `(x, y, z, triangles)`.")
        else:
            assert self._static_xyz is not None
            x_raw, y_raw, z_raw = self._static_xyz
            tris_raw = self._triangles_arg

        xs = _to_float_list(x_raw, "x")
        ys = _to_float_list(y_raw, "y")
        zs = _to_float_list(z_raw, "z")
        n = len(xs)
        if n < 3 or len(ys) != n or len(zs) != n:
            raise ValueError(
                f"Tricontour requires matching `x` ({len(xs)}), `y` ({len(ys)}), `z` ({len(zs)}) with >= 3 points."
            )

        if tris_raw is not None:
            tris: list[list[int]] = []
            for idx_t, t_item in enumerate(tris_raw):
                if len(t_item) != 3:
                    raise ValueError(f"Triangle {idx_t} must have 3 vertex indices.")
                a, b, c = int(t_item[0]), int(t_item[1]), int(t_item[2])
                if not (0 <= a < n and 0 <= b < n and 0 <= c < n):
                    raise ValueError(f"Triangle {idx_t} index out of bounds for {n} points.")
                tris.append([a, b, c])
        else:
            tris = _delaunay_triangulate(xs, ys)

        if not tris:
            raise ValueError("Tricontour produced 0 valid non-degenerate triangles.")

        auto_min, auto_max = min(zs), max(zs)
        z_min = self.vmin if self.vmin is not None else auto_min
        z_max = self.vmax if self.vmax is not None else auto_max
        if z_max <= z_min:
            z_max = z_min + 1.0

        lvl_list = _compute_contour_levels(z_min, z_max, self._levels_arg, fill=self.fill)
        span = max(1e-12, z_max - z_min)

        band_colors: list[str] = []
        if self.fill and len(lvl_list) >= 2:
            for idx in range(len(lvl_list) - 1):
                mid = 0.5 * (lvl_list[idx] + lvl_list[idx + 1])
                norm = max(0.0, min(1.0, (mid - z_min) / span))
                band_colors.append(sample_field_colormap_hex(norm, self.cmap))

        x_lo, x_hi = min(xs), max(xs)
        y_lo, y_hi = min(ys), max(ys)
        x_span = max(1e-9, x_hi - x_lo)
        y_span = max(1e-9, y_hi - y_lo)

        isolines: list[dict[str, Any]] = []
        need_isolines = self.lines or self.clabel or not self.fill
        for idx, lv in enumerate(lvl_list):
            norm = max(0.0, min(1.0, (lv - z_min) / span))
            if self.line_color is not None:
                lcol = self.line_color
            elif self.fill:
                lcol = "#0f172a" if norm > 0.55 else "#f8fafc"
            else:
                lcol = sample_field_colormap_hex(norm, self.cmap)
            paths = _marching_triangles_level(xs, ys, zs, tris, lv) if need_isolines else []
            lbl_pos = _pick_label_anchor(paths, x_span, y_span, idx) if (self.clabel and paths) else None
            isolines.append(
                {
                    "level": lv,
                    "label": format_tick_number(lv),
                    "color": lcol,
                    "paths": paths,
                    "label_pos": lbl_pos,
                }
            )

        px_pad = x_span * 0.04
        py_pad = y_span * 0.04
        return {
            "x": [round(v, 5) for v in xs],
            "y": [round(v, 5) for v in ys],
            "z": [round(v, 5) for v in zs],
            "triangles": tris,
            "x_domain": [round(x_lo - px_pad, 5), round(x_hi + px_pad, 5)],
            "y_domain": [round(y_lo - py_pad, 5), round(y_hi + py_pad, 5)],
            "vmin": round(z_min, 6),
            "vmax": round(z_max, 6),
            "levels": lvl_list,
            "band_colors": band_colors,
            "isolines": isolines,
        }

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any] | None = None,
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        fr = self._compile_frame(t=t, step_index=step_index)
        frames: list[dict[str, Any]] | None = None
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, int(round(bake_duration * fps)))
            frames = [self._compile_frame(t=i / fps, step_index=i) for i in range(n_frames)]

        eff_theme = (
            dict(theme_dict)
            if theme_dict is not None
            else resolve_theme(str(getattr(self, "theme", "dark")))
        )
        resolved = resolve_cell_style(eff_theme, self._style_overrides, self.color)
        base = self.to_field2d_base_dict(theme_dict=eff_theme, resolved_style=resolved)
        base.update(
            {
                "kind": "tricontour",
                "resolved_style": resolved,
                "view": "2d",
                "fill": self.fill,
                "lines": self.lines,
                "clabel": self.clabel,
                "show_mesh": self.show_mesh,
                "show_points": self.show_points,
                "linewidth": self.linewidth,
                "alpha": self.alpha,
                **fr,
            }
        )
        if frames is not None:
            base["frames"] = frames
        return base

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        fr = self._compile_frame(t=t, step_index=step_index)
        return {"id": self.id, "kind": "tricontour", **fr}


def tricontour(
    x: Any,
    y: Any = None,
    z: Any = None,
    triangles: Sequence[Sequence[int]] | None = None,
    *,
    levels: int | Sequence[float] = 10,
    fill: bool = False,
    lines: bool | None = None,
    clabel: bool = False,
    show_mesh: bool = False,
    show_points: bool = False,
    cmap: str = "viridis",
    line_color: str | None = None,
    linewidth: float = 1.5,
    alpha: float = 0.92,
    vmin: float | None = None,
    vmax: float | None = None,
    colorbar: bool = True,
    colorbar_label: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xlim: tuple[float, float] | None = None,
    ylim: tuple[float, float] | None = None,
    show_grid: bool = True,
    card_title: str = "",
    card_subtitle: str = "",
    title: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (720, 440),
    fps: int = 20,
    no_bg: bool = False,
    frameless: bool = False,
) -> Tricontour:
    """Create a standalone 2D `Tricontour` isoline chart on unstructured triangular data."""
    return Tricontour(
        x,
        y,
        z,
        triangles,
        levels=levels,
        fill=fill,
        lines=lines,
        clabel=clabel,
        show_mesh=show_mesh,
        show_points=show_points,
        cmap=cmap,
        line_color=line_color,
        linewidth=linewidth,
        alpha=alpha,
        vmin=vmin,
        vmax=vmax,
        colorbar=colorbar,
        colorbar_label=colorbar_label,
        xlabel=xlabel,
        ylabel=ylabel,
        xlim=xlim,
        ylim=ylim,
        show_grid=show_grid,
        card_title=card_title,
        card_subtitle=card_subtitle,
        title=title,
        theme=theme,
        size=size,
        fps=fps,
        no_bg=no_bg,
        frameless=frameless,
    )


def tricontourf(
    x: Any,
    y: Any = None,
    z: Any = None,
    triangles: Sequence[Sequence[int]] | None = None,
    *,
    levels: int | Sequence[float] = 10,
    lines: bool = False,
    clabel: bool = False,
    show_mesh: bool = False,
    show_points: bool = False,
    cmap: str = "viridis",
    line_color: str | None = None,
    linewidth: float = 1.1,
    alpha: float = 0.92,
    vmin: float | None = None,
    vmax: float | None = None,
    colorbar: bool = True,
    colorbar_label: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xlim: tuple[float, float] | None = None,
    ylim: tuple[float, float] | None = None,
    show_grid: bool = True,
    card_title: str = "",
    card_subtitle: str = "",
    title: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (720, 440),
    fps: int = 20,
    no_bg: bool = False,
    frameless: bool = False,
) -> Tricontour:
    """Create a standalone filled 2D contour band chart on unstructured triangular data."""
    return Tricontour(
        x,
        y,
        z,
        triangles,
        levels=levels,
        fill=True,
        lines=lines,
        clabel=clabel,
        show_mesh=show_mesh,
        show_points=show_points,
        cmap=cmap,
        line_color=line_color,
        linewidth=linewidth,
        alpha=alpha,
        vmin=vmin,
        vmax=vmax,
        colorbar=colorbar,
        colorbar_label=colorbar_label,
        xlabel=xlabel,
        ylabel=ylabel,
        xlim=xlim,
        ylim=ylim,
        show_grid=show_grid,
        card_title=card_title,
        card_subtitle=card_subtitle,
        title=title,
        theme=theme,
        size=size,
        fps=fps,
        no_bg=no_bg,
        frameless=frameless,
    )


# ---------------------------------------------------------------------------
# Headless Pillow, SVG & Terminal Renderers
# ---------------------------------------------------------------------------


def _render_tricontour_pillow(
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
    xs = [float(v) for v in (cell.get("x") or [])]
    ys = [float(v) for v in (cell.get("y") or [])]
    zs = [float(v) for v in (cell.get("z") or [])]
    tris = [[int(t[0]), int(t[1]), int(t[2])] for t in (cell.get("triangles") or [])]
    levels = [float(v) for v in (cell.get("levels") or [])]
    band_colors = list(cell.get("band_colors") or [])
    isolines = list(cell.get("isolines") or [])
    fill_on = bool(cell.get("fill", False))
    lines_on = bool(cell.get("lines", not fill_on))
    clabel_on = bool(cell.get("clabel", False))
    show_mesh = bool(cell.get("show_mesh", False))
    show_points = bool(cell.get("show_points", False))
    lw = max(1, int(round(float(cell.get("linewidth", 1.5)) * s)))
    alpha = max(0.1, min(1.0, float(cell.get("alpha", 0.92))))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))
    load_font = helpers["load_font"]

    def _draw_2d(fr: Field2DPillowFrame) -> None:
        if fr.pdraw is None:
            return
        if fill_on and len(levels) >= 2 and tris:
            for b_idx, poly in _iter_tri_filled_bands(xs, ys, zs, tris, levels):
                if b_idx >= len(band_colors):
                    continue
                pts = [(fr.to_local_x(px), fr.to_local_y(py)) for px, py in poly]
                col = fr.rgba(band_colors[b_idx], alpha)
                fr.pdraw.polygon(pts, fill=col, outline=col)

        if show_mesh and tris:
            m_col = fr.rgba("#f8fafc" if not fr.is_rev else str(cs.get("reverse_ink", "#0f172a")), 0.18)
            for a, b, c in tris:
                p0 = (fr.to_local_x(xs[a]), fr.to_local_y(ys[a]))
                p1 = (fr.to_local_x(xs[b]), fr.to_local_y(ys[b]))
                p2 = (fr.to_local_x(xs[c]), fr.to_local_y(ys[c]))
                fr.pdraw.line([p0, p1, p2, p0], fill=m_col, width=max(1, int(round(0.7 * s))))

        if lines_on or not fill_on:
            line_alpha = 0.72 if fill_on else 0.95
            for iso in isolines:
                col = fr.rgba(str(iso.get("color", "#38bdf8")), line_alpha)
                for path in iso.get("paths") or []:
                    if len(path) < 2:
                        continue
                    pts = [(fr.to_local_x(float(pt[0])), fr.to_local_y(float(pt[1]))) for pt in path]
                    fr.pdraw.line(pts, fill=col, width=lw, joint="curve")

        if show_points:
            pr = max(2.0, 2.5 * s)
            p_fill = fr.rgba("#f8fafc", 0.9)
            p_out = fr.rgba("#0f172a", 0.75)
            for xv, yv in zip(xs, ys):
                px, py = fr.to_local_x(xv), fr.to_local_y(yv)
                fr.pdraw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=p_fill, outline=p_out)

        if clabel_on:
            f_lbl = load_font(max(8, int(round(9.5 * fr.fscale * s))), bold=True, mono=fr.is_mono)
            bg_hex = "#0b1120" if cs.get("text", "#f8fafc") in ("#f8fafc", "#ffffff", "#e2e8f0") else "#f8fafc"
            if fr.is_rev:
                bg_hex = str(cs.get("accent", "#0f172a"))
            for iso in isolines:
                anchor = iso.get("label_pos")
                if not anchor or len(anchor) < 2:
                    continue
                px = fr.to_local_x(float(anchor[0]))
                py = fr.to_local_y(float(anchor[1]))
                if px < 14 * s or px > fr.ax_w * s - 14 * s or py < 10 * s or py > fr.ax_h * s - 10 * s:
                    continue
                txt = str(iso.get("label", ""))
                tb = fr.pdraw.textbbox((0, 0), txt, font=f_lbl)
                tw, th = tb[2] - tb[0], tb[3] - tb[1]
                fr.pdraw.rounded_rectangle(
                    [px - tw / 2 - 3.5 * s, py - th / 2 - 1.8 * s, px + tw / 2 + 3.5 * s, py + th / 2 + 1.8 * s],
                    radius=3.0 * s,
                    fill=fr.rgba(bg_hex, 0.86),
                )
                fr.pdraw.text((px, py), txt, fill=fr.rgba(str(iso.get("color", "#f8fafc")), 0.98), font=f_lbl, anchor="mm")

    render_field2d_pillow_scaffold(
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
        vmin=vmin,
        vmax=vmax,
        x_domain=x_dom,
        y_domain=y_dom,
        draw_2d=_draw_2d,
        draw_3d=lambda _fr: None,
    )


def _render_tricontour_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    xs = [float(v) for v in (cell.get("x") or [])]
    ys = [float(v) for v in (cell.get("y") or [])]
    zs = [float(v) for v in (cell.get("z") or [])]
    tris = [[int(t[0]), int(t[1]), int(t[2])] for t in (cell.get("triangles") or [])]
    levels = [float(v) for v in (cell.get("levels") or [])]
    band_colors = list(cell.get("band_colors") or [])
    isolines = list(cell.get("isolines") or [])
    fill_on = bool(cell.get("fill", False))
    lines_on = bool(cell.get("lines", not fill_on))
    clabel_on = bool(cell.get("clabel", False))
    show_mesh = bool(cell.get("show_mesh", False))
    show_points = bool(cell.get("show_points", False))
    lw = float(cell.get("linewidth", 1.5))
    alpha = max(0.1, min(1.0, float(cell.get("alpha", 0.92))))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))

    def _draw_2d(fr: Field2DSvgFrame) -> list[str]:
        parts: list[str] = []
        if fill_on and len(levels) >= 2 and tris:
            for b_idx, poly in _iter_tri_filled_bands(xs, ys, zs, tris, levels):
                if b_idx >= len(band_colors):
                    continue
                pts_s = " ".join(f"{fr.to_svg_x(px):.1f},{fr.to_svg_y(py):.1f}" for px, py in poly)
                col = band_colors[b_idx]
                parts.append(
                    f'<polygon points="{pts_s}" fill="{col}" fill-opacity="{alpha:.2f}" '
                    f'stroke="{col}" stroke-width="0.5" stroke-opacity="{alpha:.2f}"/>'
                )

        if show_mesh and tris:
            for a, b, c in tris:
                pts_s = (
                    f"{fr.to_svg_x(xs[a]):.1f},{fr.to_svg_y(ys[a]):.1f} "
                    f"{fr.to_svg_x(xs[b]):.1f},{fr.to_svg_y(ys[b]):.1f} "
                    f"{fr.to_svg_x(xs[c]):.1f},{fr.to_svg_y(ys[c]):.1f}"
                )
                parts.append(f'<polygon points="{pts_s}" fill="none" stroke="#f8fafc" stroke-opacity="0.18" stroke-width="0.7"/>')

        if lines_on or not fill_on:
            line_op = 0.72 if fill_on else 0.95
            for iso in isolines:
                col = html.escape(str(iso.get("color", "#38bdf8")))
                for path in iso.get("paths") or []:
                    if len(path) < 2:
                        continue
                    pts_s = " ".join(f"{fr.to_svg_x(float(pt[0])):.1f},{fr.to_svg_y(float(pt[1])):.1f}" for pt in path)
                    parts.append(
                        f'<polyline points="{pts_s}" fill="none" stroke="{col}" '
                        f'stroke-width="{lw:.2f}" stroke-opacity="{line_op:.2f}" stroke-linecap="round" stroke-linejoin="round"/>'
                    )

        if show_points:
            for xv, yv in zip(xs, ys):
                parts.append(
                    f'<circle cx="{fr.to_svg_x(xv):.1f}" cy="{fr.to_svg_y(yv):.1f}" r="2.3" fill="#f8fafc" stroke="#0f172a" stroke-width="0.8"/>'
                )

        if clabel_on:
            bg_hex = "#0b1120" if cs.get("text", "#f8fafc") in ("#f8fafc", "#ffffff", "#e2e8f0") else "#f8fafc"
            if fr.is_rev:
                bg_hex = html.escape(str(cs.get("accent", "#0f172a")))
            fs = max(8.5, 9.5 * fr.fscale)
            for iso in isolines:
                anchor = iso.get("label_pos")
                if not anchor or len(anchor) < 2:
                    continue
                px, py = fr.to_svg_x(float(anchor[0])), fr.to_svg_y(float(anchor[1]))
                if px < fr.ax_x + 14 or px > fr.ax_x + fr.ax_w - 14 or py < fr.ax_y + 10 or py > fr.ax_y + fr.ax_h - 10:
                    continue
                txt = html.escape(str(iso.get("label", "")))
                tw = max(14.0, len(txt) * fs * 0.62)
                th = fs + 4.0
                lcol = html.escape(str(iso.get("color", "#f8fafc")))
                parts.append(f'<rect x="{px - tw / 2 - 3:.1f}" y="{py - th / 2:.1f}" width="{tw + 6:.1f}" height="{th:.1f}" rx="3" fill="{bg_hex}" fill-opacity="0.86"/>')
                parts.append(f'<text x="{px:.1f}" y="{py + fs * 0.35:.1f}" fill="{lcol}" font-size="{fs:.1f}" font-weight="700" text-anchor="middle">{txt}</text>')
        return parts

    return render_field2d_svg_scaffold(
        cell,
        cs,
        rx,
        ry,
        rw,
        rh,
        vmin=vmin,
        vmax=vmax,
        x_domain=x_dom,
        y_domain=y_dom,
        cbar_prefix="tric",
        draw_2d=_draw_2d,
        draw_3d=lambda _fr: [],
    )


def _render_tricontour_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    xs = [float(v) for v in (cell.get("x") or [])]
    ys = [float(v) for v in (cell.get("y") or [])]
    zs = [float(v) for v in (cell.get("z") or [])]
    tris = [[int(t[0]), int(t[1]), int(t[2])] for t in (cell.get("triangles") or [])]
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    span = max(1e-12, vmax - vmin)
    fill_on = bool(cell.get("fill", False))
    levels = [float(v) for v in (cell.get("levels") or [])]
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]

    def sample_uv(xv: float, yv: float) -> float | None:
        val = _barycentric_sample(xv, yv, xs, ys, zs, tris)
        if val is None:
            return None
        if not fill_on and levels:
            if not any(abs(val - lv) <= 0.055 * span for lv in levels):
                return None
        return val

    return render_field2d_halfblock_tui(
        cell,
        inner_w,
        inner_h,
        helpers,
        x_min=float(xd[0]),
        x_max=float(xd[1]),
        y_min=float(yd[0]),
        y_max=float(yd[1]),
        vmin=vmin,
        vmax=vmax,
        sample_uv=sample_uv,
        footer_prefix="tricontourf " if fill_on else "tricontour ",
    )


register_chart_renderers(
    "tricontour",
    pillow=_render_tricontour_pillow,
    svg=_render_tricontour_svg,
    tui=_render_tricontour_tui,
)
