"""Level-3 `Bar3D(Space3D)` — 3D shaded prism bar charts over 2D grids or `(x, y, z)` coordinates."""

from __future__ import annotations

import math
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from PIL import ImageDraw

from .base import register_chart_renderers
from ..theme import resolve_cell_style, resolve_theme
from ._common import DynamicSourceBuffer
from ._space3d_render import (
    Space3DPillowFrame,
    Space3DSvgFrame,
    render_space3d_braille_tui,
    render_space3d_pillow_scaffold,
    render_space3d_svg_scaffold,
)
from .contour import _normalize_contour_input
from .families import (
    Space3D,
    sample_field_colormap_hex,
    shade_hex_color,
)
from .surface3d import _is_1d_sequence
from .triplot import _to_float_list


class Bar3D(Space3D):
    """3D prism bar chart (`Visual -> Space3D -> Bar3D`)."""

    kind = "bar3d"

    def __init__(
        self,
        z_or_x: Any,
        y: Any = None,
        z: Any = None,
        *,
        dx: float | Sequence[float] = 0.72,
        dy: float | Sequence[float] = 0.72,
        bottom: float | Sequence[float] = 0.0,
        xlabels: Sequence[str] | None = None,
        ylabels: Sequence[str] | None = None,
        cmap: str = "viridis",
        color: str | Sequence[str] | None = None,
        edgecolor: str | None = None,
        alpha: float = 0.94,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool | None = None,
        colorbar_label: str = "",
        xlabel: str = "X",
        ylabel: str = "Y",
        zlabel: str = "Z",
        xlim: Sequence[float] | None = None,
        ylim: Sequence[float] | None = None,
        zlim: Sequence[float] | None = None,
        elev: float = 28.0,
        azim: float = -54.0,
        projection: str = "persp",
        show_grid: bool = True,
        card_title: str = "",
        description: str = "",
        title: str = "",
        subtitle: str = "",
        size: tuple[int, int] = (740, 480),
        theme: str = "dark",
        row_span: int = 1,
        col_span: int = 1,
    ) -> None:
        eff_cbar = (color is None) if colorbar is None else bool(colorbar)
        primary_col = color if isinstance(color, str) else None
        super().__init__(
            label=card_title,
            color=primary_col,
            description=description,
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel=zlabel,
            elev=elev,
            azim=azim,
            projection=projection,
            cmap=cmap,
            colorbar=eff_cbar,
            colorbar_label=colorbar_label,
            vmin=vmin,
            vmax=vmax,
            xlim=xlim,
            ylim=ylim,
            zlim=zlim,
            grid=show_grid,
            title=title,
            subtitle=subtitle,
            size=size,
            theme=theme,
            row_span=row_span,
            col_span=col_span,
        )
        self._dx_arg = dx
        self._dy_arg = dy
        self._bottom_arg = bottom
        self._color_arg = color
        self.xlabels = [str(v) for v in xlabels] if xlabels is not None else None
        self.ylabels = [str(v) for v in ylabels] if ylabels is not None else None
        self.edgecolor = edgecolor
        self.alpha = max(0.1, min(1.0, float(alpha)))

        self._source = DynamicSourceBuffer()
        self._static_args: tuple[Any, Any, Any] | None = None
        if callable(z_or_x):
            self._source.bind_callable(z_or_x)
        elif isinstance(z_or_x, Iterator):
            self._source.bind_iterator(z_or_x)
        else:
            self._static_args = (z_or_x, y, z)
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
                a0, a1, a2 = raw
            else:
                a0, a1, a2 = raw, None, None
        else:
            assert self._static_args is not None
            a0, a1, a2 = self._static_args

        bars: list[list[Any]] = []
        vals: list[float] = []

        if a1 is not None and a2 is not None and _is_1d_sequence(a0) and _is_1d_sequence(a1) and _is_1d_sequence(a2):
            xs = _to_float_list(a0, "x")
            ys = _to_float_list(a1, "y")
            zs = _to_float_list(a2, "z")
            n = len(xs)
            if n < 1 or len(ys) != n or len(zs) != n:
                raise ValueError("Bar3D 1D input requires matching `(x, y, z)` lengths >= 1.")
            dxs = [float(v) for v in self._dx_arg] if isinstance(self._dx_arg, Sequence) else [float(self._dx_arg)] * n
            dys = [float(v) for v in self._dy_arg] if isinstance(self._dy_arg, Sequence) else [float(self._dy_arg)] * n
            bots = [float(v) for v in self._bottom_arg] if isinstance(self._bottom_arg, Sequence) else [float(self._bottom_arg)] * n
            cols = (
                [str(c) for c in self._color_arg]
                if isinstance(self._color_arg, Sequence) and not isinstance(self._color_arg, str)
                else None
            )
            for i in range(n):
                w_x = max(1e-4, dxs[i % len(dxs)])
                w_y = max(1e-4, dys[i % len(dys)])
                b0 = bots[i % len(bots)]
                top = b0 + zs[i]
                z_lo, z_hi = (b0, top) if top >= b0 else (top, b0)
                c_ov = cols[i % len(cols)] if cols else (self._color_arg if isinstance(self._color_arg, str) else None)
                bars.append(
                    [
                        round(xs[i] - 0.5 * w_x, 5),
                        round(ys[i] - 0.5 * w_y, 5),
                        round(z_lo, 5),
                        round(w_x, 5),
                        round(w_y, 5),
                        round(max(1e-5, z_hi - z_lo), 5),
                        round(zs[i], 5),
                        c_ov,
                    ]
                )
                vals.append(zs[i])
        else:
            # 2D matrix / nested grid
            xs_g, ys_g, vals_2d, _amin, _amax = _normalize_contour_input(a0)
            nr = len(ys_g)
            nc = len(xs_g)
            step_x = abs(xs_g[1] - xs_g[0]) if nc > 1 else 1.0
            step_y = abs(ys_g[1] - ys_g[0]) if nr > 1 else 1.0
            fx_w = float(self._dx_arg) if not isinstance(self._dx_arg, Sequence) else 0.72
            fy_w = float(self._dy_arg) if not isinstance(self._dy_arg, Sequence) else 0.72
            w_x = max(1e-4, step_x * fx_w)
            w_y = max(1e-4, step_y * fy_w)
            b0 = float(self._bottom_arg) if not isinstance(self._bottom_arg, Sequence) else 0.0
            c_ov = self._color_arg if isinstance(self._color_arg, str) else None
            for ri in range(nr):
                for ci in range(nc):
                    zv = vals_2d[ri][ci]
                    if zv is None:
                        continue
                    top = b0 + float(zv)
                    z_lo, z_hi = (b0, top) if top >= b0 else (top, b0)
                    bars.append(
                        [
                            round(xs_g[ci] - 0.5 * w_x, 5),
                            round(ys_g[ri] - 0.5 * w_y, 5),
                            round(z_lo, 5),
                            round(w_x, 5),
                            round(w_y, 5),
                            round(max(1e-5, z_hi - z_lo), 5),
                            round(float(zv), 5),
                            c_ov,
                        ]
                    )
                    vals.append(float(zv))

        if not bars:
            raise ValueError("Bar3D requires at least 1 finite bar.")

        x_lo = min(float(b[0]) for b in bars)
        x_hi = max(float(b[0]) + float(b[3]) for b in bars)
        y_lo = min(float(b[1]) for b in bars)
        y_hi = max(float(b[1]) + float(b[4]) for b in bars)
        z_lo = min(0.0, min(float(b[2]) for b in bars))
        z_hi = max(float(b[2]) + float(b[5]) for b in bars)
        px = (x_hi - x_lo) * 0.04 or 0.5
        py = (y_hi - y_lo) * 0.04 or 0.5
        pz = (z_hi - z_lo) * 0.06 or 0.5

        xd = [round(self.xlim[0], 5), round(self.xlim[1], 5)] if self.xlim else [round(x_lo - px, 5), round(x_hi + px, 5)]
        yd = [round(self.ylim[0], 5), round(self.ylim[1], 5)] if self.ylim else [round(y_lo - py, 5), round(y_hi + py, 5)]
        zd = [round(self.zlim[0], 5), round(self.zlim[1], 5)] if self.zlim else [round(z_lo, 5), round(z_hi + pz, 5)]

        vmin = self.vmin if self.vmin is not None else min(vals)
        vmax = self.vmax if self.vmax is not None else max(vals)
        if vmax <= vmin:
            vmax = vmin + 1.0

        return {
            "bars": bars,
            "xticklabels": self.xlabels,
            "yticklabels": self.ylabels,
            "x_domain": xd,
            "y_domain": yd,
            "z_domain": zd,
            "vmin": round(vmin, 6),
            "vmax": round(vmax, 6),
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
        base = self.to_space3d_base_dict(theme_dict=eff_theme, resolved_style=resolved)
        base.update(
            {
                "kind": "bar3d",
                "edgecolor": self.edgecolor,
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
        return {"id": self.id, "kind": "bar3d", **fr}


def bar3d(
    z_or_x: Any,
    y: Any = None,
    z: Any = None,
    *,
    dx: float | Sequence[float] = 0.72,
    dy: float | Sequence[float] = 0.72,
    bottom: float | Sequence[float] = 0.0,
    xlabels: Sequence[str] | None = None,
    ylabels: Sequence[str] | None = None,
    cmap: str = "viridis",
    color: str | Sequence[str] | None = None,
    edgecolor: str | None = None,
    alpha: float = 0.94,
    vmin: float | None = None,
    vmax: float | None = None,
    colorbar: bool | None = None,
    colorbar_label: str = "",
    xlabel: str = "X",
    ylabel: str = "Y",
    zlabel: str = "Z",
    xlim: Sequence[float] | None = None,
    ylim: Sequence[float] | None = None,
    zlim: Sequence[float] | None = None,
    elev: float = 28.0,
    azim: float = -54.0,
    projection: str = "persp",
    show_grid: bool = True,
    card_title: str = "",
    description: str = "",
    title: str = "",
    subtitle: str = "",
    size: tuple[int, int] = (740, 480),
    theme: str = "dark",
) -> Bar3D:
    """Create a standalone `Bar3D` 3D prism bar chart."""
    return Bar3D(
        z_or_x,
        y,
        z,
        dx=dx,
        dy=dy,
        bottom=bottom,
        xlabels=xlabels,
        ylabels=ylabels,
        cmap=cmap,
        color=color,
        edgecolor=edgecolor,
        alpha=alpha,
        vmin=vmin,
        vmax=vmax,
        colorbar=colorbar,
        colorbar_label=colorbar_label,
        xlabel=xlabel,
        ylabel=ylabel,
        zlabel=zlabel,
        xlim=xlim,
        ylim=ylim,
        zlim=zlim,
        elev=elev,
        azim=azim,
        projection=projection,
        show_grid=show_grid,
        card_title=card_title,
        description=description,
        title=title,
        subtitle=subtitle,
        size=size,
        theme=theme,
    )


def _collect_bar3d_faces(
    cell: Mapping[str, Any],
    fr: Space3DPillowFrame | Space3DSvgFrame,
) -> list[tuple[float, list[tuple[float, float]], str, str]]:
    bars = cell.get("bars") or []
    cmap_name = str(cell.get("cmap", "viridis"))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    edge_ov = cell.get("edgecolor")

    # Exact painter's order for variable-height vertical prisms: sort back-to-front by
    # horizontal camera depth `ry = nx * sin(phi) + ny * cos(phi)` (NOT 3D centroid `cz`,
    # which would falsely pull taller back bars in front of shorter front bars at steep elev!).
    phi = math.radians(fr.azim + 90.0)
    sin_p = math.sin(phi)
    cos_p = math.cos(phi)
    z_dir = 1.0 if fr.bz < 0 else -1.0

    sorted_bars: list[tuple[float, float, list[Any]]] = []
    for b in bars:
        cx_b = float(b[0]) + 0.5 * float(b[3])
        cy_b = float(b[1]) + 0.5 * float(b[4])
        z0 = float(b[2])
        ry = fr.norm_x(cx_b) * sin_p + fr.norm_y(cy_b) * cos_p
        sorted_bars.append((ry, -z_dir * z0, b))
    sorted_bars.sort(key=lambda it: (it[0], it[1]), reverse=True)

    proj_data = fr.proj_data
    faces_out: list[tuple[float, list[tuple[float, float]], str, str]] = []
    for depth, _zt, b in sorted_bars:
        x0, y0, z0 = float(b[0]), float(b[1]), float(b[2])
        x1, y1, z1 = x0 + float(b[3]), y0 + float(b[4]), z0 + float(b[5])
        val = float(b[6])
        c_ov = b[7]
        base_hex = str(c_ov) if c_ov else sample_field_colormap_hex(max(0.0, min(1.0, (val - vmin) / v_span)), cmap_name)
        edge_hex = str(edge_ov) if edge_ov else shade_hex_color(base_hex, 0.50)

        # All 6 outward-CCW faces: draw every face that is front-facing in perspective (`cross < 0` in screen-Y-down)
        six_faces = (
            ([(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)], 0.86),  # -X
            ([(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], 0.82),  # +X
            ([(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], 0.74),  # -Y
            ([(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)], 0.68),  # +Y
            ([(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)], 0.62),  # -Z (bottom)
            ([(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], 1.08),  # +Z (top)
        )
        for corners, shade in six_faces:
            quad = [proj_data(c[0], c[1], c[2])[:2] for c in corners]
            cross = (quad[1][0] - quad[0][0]) * (quad[2][1] - quad[0][1]) - (quad[1][1] - quad[0][1]) * (quad[2][0] - quad[0][0])
            if cross < -1e-4:
                faces_out.append((depth, quad, shade_hex_color(base_hex, shade), edge_hex))

    return faces_out


def _render_bar3d_pillow(
    tdraw: ImageDraw.ImageDraw,
    cell: dict[str, Any],
    cs: dict[str, Any],
    cw_i: int,
    ch_i: int,
    rw: float,
    rh: float,
    fscale: float,
    s: float,
    helpers: dict[str, Any],
) -> None:
    alpha = float(cell.get("alpha", 0.94))

    def _draw(fr: Space3DPillowFrame) -> None:
        faces = _collect_bar3d_faces(cell, fr)
        for _d, pts, fcol, ecol in faces:
            fr.tdraw.polygon(pts, fill=fr.rgba(fcol, alpha), outline=fr.rgba(ecol, min(1.0, alpha * 0.85)))

    render_space3d_pillow_scaffold(tdraw, cell, cs, cw_i, ch_i, rw, rh, fscale, s, helpers, draw_scene=_draw)


def _render_bar3d_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    alpha = float(cell.get("alpha", 0.94))

    def _draw(fr: Space3DSvgFrame) -> list[str]:
        parts: list[str] = []
        faces = _collect_bar3d_faces(cell, fr)
        for _d, pts, fcol, ecol in faces:
            pstr = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in pts)
            parts.append(
                f'  <polygon points="{pstr}" fill="{fcol}" fill-opacity="{alpha:.2f}" '
                f'stroke="{ecol}" stroke-opacity="{min(1.0, alpha * 0.85):.2f}" stroke-width="0.8" stroke-linejoin="round" />'
            )
        return parts

    return render_space3d_svg_scaffold(cell, cs, rx, ry, rw, rh, cbar_prefix="b3d", draw_scene=_draw)


def _render_bar3d_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    bars = cell.get("bars") or []
    cmap_name = str(cell.get("cmap", "viridis"))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    segs_3d: list[tuple[tuple[float, float, float], tuple[float, float, float], str]] = []
    for b in bars:
        cx_b = float(b[0]) + 0.5 * float(b[3])
        cy_b = float(b[1]) + 0.5 * float(b[4])
        z0 = float(b[2])
        z1 = z0 + float(b[5])
        col = str(b[7]) if b[7] else sample_field_colormap_hex(max(0.0, min(1.0, (float(b[6]) - vmin) / v_span)), cmap_name)
        segs_3d.append(((cx_b, cy_b, z0), (cx_b, cy_b, z1), col))
    return render_space3d_braille_tui(
        cell,
        inner_w,
        inner_h,
        helpers,
        summary_tag=f"3D bars · {len(bars)} prisms",
        segments_3d=segs_3d,
    )


register_chart_renderers(
    "bar3d",
    pillow=_render_bar3d_pillow,
    svg=_render_bar3d_svg,
    tui=_render_bar3d_tui,
)
