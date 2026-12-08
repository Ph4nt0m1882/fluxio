"""Level-3 `Scatter3D(Space3D)` — 3D point clouds, embeddings, drop stems & brand icon badges."""

from __future__ import annotations

import html
import math
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, Self

from PIL import ImageDraw

from ..icon import Icon, draw_icon_on_pillow, render_icon_svg_markup
from .base import register_chart_renderers
from ..theme import resolve_cell_style, resolve_theme
from ._common import DynamicSourceBuffer, expand_icon_refs
from ._space3d_render import (
    Space3DPillowFrame,
    Space3DSvgFrame,
    render_space3d_braille_tui,
    render_space3d_pillow_scaffold,
    render_space3d_svg_scaffold,
)
from .families import (
    Space3D,
    pick_series_color,
    sample_field_colormap_hex,
    shade_hex_color,
)
from .plot3d import is_3d_series_dict
from .triplot import _to_float_list


class Scatter3D(Space3D):
    """3D point cloud visualization (`Visual -> Space3D -> Scatter3D`)."""

    kind = "scatter3d"

    def __init__(
        self,
        x: Any,
        y: Any = None,
        z: Any = None,
        *,
        c: Any = None,
        s: float | Sequence[float] = 6.5,
        icon: Icon | Sequence[Icon | None] | None = None,
        label: str = "",
        color: str | Sequence[str] | None = None,
        cmap: str = "viridis",
        alpha: float = 0.90,
        stems: bool = False,
        shadow: bool = True,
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
        elev: float = 26.0,
        azim: float = -58.0,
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
        has_numeric_c = (
            isinstance(c, Sequence)
            and not isinstance(c, (str, bytes))
            and len(c) > 0
            and isinstance(c[0], (int, float))
        )
        eff_cbar = has_numeric_c if colorbar is None else bool(colorbar)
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
        self.alpha = max(0.1, min(1.0, float(alpha)))
        self.stems = bool(stems)
        self.shadow = bool(shadow)

        self._series_defs: list[dict[str, Any]] = []
        if is_3d_series_dict(x):
            cols = list(color) if isinstance(color, Sequence) and not isinstance(color, str) else []
            for idx_s, (s_lbl, xyz_tup) in enumerate(x.items()):
                s_col = cols[idx_s % len(cols)] if cols else (color if isinstance(color, str) else None)
                self._add_series_def(
                    xyz_tup[0],
                    xyz_tup[1],
                    xyz_tup[2],
                    c=None,
                    s=s,
                    icon=None,
                    label=str(s_lbl),
                    color=s_col,
                )
        elif callable(x) or isinstance(x, Iterator):
            self._add_series_def(x, None, None, c=c, s=s, icon=icon, label=label, color=primary_col)
        else:
            if y is None or z is None:
                raise ValueError("Scatter3D requires `(x, y, z)` sequences, a dict of 3-tuples, or a callable/generator.")
            self._add_series_def(
                x,
                y,
                z,
                c=c if c is not None else (color if isinstance(color, Sequence) and not isinstance(color, str) else None),
                s=s,
                icon=icon,
                label=label,
                color=primary_col,
            )
            self._compile_frame(0.0, 0)

    def _add_series_def(
        self,
        x: Any,
        y: Any,
        z: Any,
        *,
        c: Any,
        s: float | Sequence[float],
        icon: Icon | Sequence[Icon | None] | None,
        label: str,
        color: str | None,
    ) -> None:
        buf = DynamicSourceBuffer()
        static_xyz: tuple[Any, Any, Any] | None = None
        if callable(x):
            buf.bind_callable(x)
        elif isinstance(x, Iterator):
            buf.bind_iterator(x)
        else:
            static_xyz = (x, y, z)
        self._series_defs.append(
            {
                "source": buf,
                "static_xyz": static_xyz,
                "c": c,
                "s": s,
                "icon": icon,
                "label": str(label),
                "color": color,
            }
        )

    def scatter3d(
        self,
        x: Any,
        y: Any = None,
        z: Any = None,
        *,
        c: Any = None,
        s: float | Sequence[float] = 6.5,
        icon: Icon | Sequence[Icon | None] | None = None,
        label: str = "",
        color: str | None = None,
    ) -> Self:
        """Superpose an additional 3D scatter series onto this `Scatter3D` (chainable)."""
        if not callable(x) and not isinstance(x, Iterator) and (y is None or z is None):
            raise ValueError("Scatter3D.scatter3d requires `(x, y, z)` sequences or a dynamic callable/generator.")
        self._add_series_def(x, y, z, c=c, s=s, icon=icon, label=label, color=color)
        return self

    @property
    def is_dynamic(self) -> bool:
        return any(sd["source"].is_active for sd in self._series_defs)

    def reset_cursor(self) -> None:
        for sd in self._series_defs:
            sd["source"].reset()

    def _compile_frame(
        self,
        t: float = 0.0,
        step_index: int | None = 0,
        primary_accent: str = "#38bdf8",
        icons_reg: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        compiled_series: list[dict[str, Any]] = []
        all_x: list[float] = []
        all_y: list[float] = []
        all_z: list[float] = []
        all_num_c: list[float] = []

        reg = icons_reg if icons_reg is not None else {}

        for idx, sd in enumerate(self._series_defs):
            c_arg = sd["c"]
            if sd["source"].is_active:
                raw = sd["source"].evaluate(t, step_index)
                if isinstance(raw, tuple) and len(raw) == 3:
                    xr, yr, zr = raw
                elif isinstance(raw, tuple) and len(raw) == 4:
                    xr, yr, zr, c_arg = raw
                else:
                    raise ValueError("Dynamic Scatter3D source must return `(x, y, z)` or `(x, y, z, c)`.")
            else:
                xr, yr, zr = sd["static_xyz"]

            xs = _to_float_list(xr, "x")
            ys = _to_float_list(yr, "y")
            zs = _to_float_list(zr, "z")
            n = len(xs)
            if n < 1 or len(ys) != n or len(zs) != n:
                raise ValueError(
                    f"Scatter3D series {idx} requires matching `x` ({len(xs)}), `y` ({len(ys)}), `z` ({len(zs)}) with >= 1 point."
                )

            all_x.extend(xs)
            all_y.extend(ys)
            all_z.extend(zs)

            s_arg = sd["s"]
            if isinstance(s_arg, Sequence) and not isinstance(s_arg, (str, bytes)):
                sizes = [max(1.5, float(v)) for v in s_arg]
                if len(sizes) != n:
                    raise ValueError(f"Scatter3D `s` length ({len(sizes)}) must match point count ({n}).")
            else:
                sizes = [max(1.5, float(s_arg))] * n

            num_c: list[float] | None = None
            pt_colors: list[str] | None = None
            if isinstance(c_arg, Sequence) and not isinstance(c_arg, (str, bytes)) and len(c_arg) > 0:
                if len(c_arg) != n:
                    raise ValueError(f"Scatter3D `c` length ({len(c_arg)}) must match point count ({n}).")
                if isinstance(c_arg[0], str):
                    pt_colors = [str(v) for v in c_arg]
                else:
                    num_c = [float(v) for v in c_arg]
                    all_num_c.extend(num_c)

            icon_ids = expand_icon_refs(sd["icon"], n, reg) if sd["icon"] is not None else None
            s_col = pick_series_color(sd["color"], idx, primary_accent)

            compiled_series.append(
                {
                    "label": sd["label"] or f"Cluster {idx + 1}",
                    "color": s_col,
                    "x": [round(v, 5) for v in xs],
                    "y": [round(v, 5) for v in ys],
                    "z": [round(v, 5) for v in zs],
                    "sizes": [round(v, 2) for v in sizes],
                    "c": [round(v, 5) for v in num_c] if num_c is not None else None,
                    "point_colors": pt_colors,
                    "icon_ids": icon_ids,
                }
            )

        def _pad_dom(vals: list[float], explicit: tuple[float, float] | None) -> list[float]:
            if explicit is not None:
                return [round(explicit[0], 5), round(explicit[1], 5)]
            lo, hi = min(vals), max(vals)
            sp = hi - lo
            pad = sp * 0.06 if sp > 1e-9 else 0.5
            return [round(lo - pad, 5), round(hi + pad, 5)]

        xd = _pad_dom(all_x, self.xlim)
        yd = _pad_dom(all_y, self.ylim)
        zd = _pad_dom(all_z, self.zlim)

        scalar_pool = all_num_c if all_num_c else all_z
        auto_min, auto_max = min(scalar_pool), max(scalar_pool)
        vmin = self.vmin if self.vmin is not None else auto_min
        vmax = self.vmax if self.vmax is not None else auto_max
        if vmax <= vmin:
            vmax = vmin + 1.0

        return {
            "series": compiled_series,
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
        eff_theme = (
            dict(theme_dict)
            if theme_dict is not None
            else resolve_theme(str(getattr(self, "theme", "dark")))
        )
        resolved = resolve_cell_style(eff_theme, self._style_overrides, self.color)
        accent = str(resolved.get("accent", "#38bdf8"))
        icons_reg: dict[str, Any] = {}
        fr = self._compile_frame(t=t, step_index=step_index, primary_accent=accent, icons_reg=icons_reg)
        frames: list[dict[str, Any]] | None = None
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, int(round(bake_duration * fps)))
            frames = [
                self._compile_frame(t=i / fps, step_index=i, primary_accent=accent, icons_reg=icons_reg)
                for i in range(n_frames)
            ]

        base = self.to_space3d_base_dict(
            theme_dict=eff_theme,
            icons=icons_reg if icons_reg else None,
            resolved_style=resolved,
        )
        base.update(
            {
                "kind": "scatter3d",
                "alpha": self.alpha,
                "stems": self.stems,
                "shadow": self.shadow,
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
        return {"id": self.id, "kind": "scatter3d", **fr}


def scatter3d(
    x: Any,
    y: Any = None,
    z: Any = None,
    *,
    c: Any = None,
    s: float | Sequence[float] = 6.5,
    icon: Icon | Sequence[Icon | None] | None = None,
    label: str = "",
    color: str | Sequence[str] | None = None,
    cmap: str = "viridis",
    alpha: float = 0.90,
    stems: bool = False,
    shadow: bool = True,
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
    elev: float = 26.0,
    azim: float = -58.0,
    projection: str = "persp",
    show_grid: bool = True,
    card_title: str = "",
    description: str = "",
    title: str = "",
    subtitle: str = "",
    size: tuple[int, int] = (740, 480),
    theme: str = "dark",
) -> Scatter3D:
    """Create a standalone `Scatter3D` 3D point cloud chart."""
    return Scatter3D(
        x,
        y,
        z,
        c=c,
        s=s,
        icon=icon,
        label=label,
        color=color,
        cmap=cmap,
        alpha=alpha,
        stems=stems,
        shadow=shadow,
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


def _collect_scatter3d_points(
    cell: Mapping[str, Any],
    proj_data: Any,
) -> tuple[
    list[tuple[float, float, str]],
    list[tuple[float, float, float, float, str]],
    list[tuple[float, float, float, float, str, str | None]],
]:
    series_list = cell.get("series") or []
    cmap_name = str(cell.get("cmap", "viridis"))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    z_floor = float((cell.get("z_domain") or [0.0, 1.0])[0])
    want_shadow = bool(cell.get("shadow", True))
    want_stems = bool(cell.get("stems", False))

    shadows: list[tuple[float, float, str]] = []
    stem_lines: list[tuple[float, float, float, float, str]] = []
    pts_out: list[tuple[float, float, float, float, str, str | None]] = []

    for s in series_list:
        xs = s.get("x") or []
        ys = s.get("y") or []
        zs = s.get("z") or []
        sizes = s.get("sizes") or []
        cs_arr = s.get("c")
        pt_cols = s.get("point_colors")
        icon_ids = s.get("icon_ids")
        base_col = str(s.get("color", "#38bdf8"))
        n = min(len(xs), len(ys), len(zs))
        for i in range(n):
            xv, yv, zv = float(xs[i]), float(ys[i]), float(zs[i])
            px, py, depth = proj_data(xv, yv, zv)
            if pt_cols and i < len(pt_cols):
                col = str(pt_cols[i])
            elif cs_arr is not None and i < len(cs_arr):
                norm = max(0.0, min(1.0, (float(cs_arr[i]) - vmin) / v_span))
                col = sample_field_colormap_hex(norm, cmap_name)
            else:
                col = base_col

            if want_shadow or want_stems:
                fx_p, fy_p, _ = proj_data(xv, yv, z_floor)
                if want_shadow:
                    shadows.append((fx_p, fy_p, col))
                if want_stems:
                    stem_lines.append((fx_p, fy_p, px, py, col))

            rad = float(sizes[i]) * 0.62 if i < len(sizes) else 4.2
            # Perspective depth scaling so front points look slightly larger
            persp_scale = max(0.72, min(1.30, 1.0 - 0.25 * depth))
            ic_id = icon_ids[i] if (icon_ids and i < len(icon_ids)) else None
            pts_out.append((depth, px, py, rad * persp_scale, col, ic_id))

    pts_out.sort(key=lambda it: it[0], reverse=True)
    return shadows, stem_lines, pts_out


def _render_scatter3d_pillow(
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
    alpha = float(cell.get("alpha", 0.90))
    icons_map = cell.get("icons") or {}

    def _draw(fr: Space3DPillowFrame) -> None:
        shadows, stem_lines, pts = _collect_scatter3d_points(cell, fr.proj_data)
        t_f = max(0.0, min(1.0, (86.0 - abs(fr.elev)) / 14.0))
        sh_fade = t_f * t_f * (3.0 - 2.0 * t_f)
        if sh_fade > 0.01:
            for sx_p, sy_p, scol in shadows:
                sr = 2.0 * fr.s
                fr.tdraw.ellipse([sx_p - sr, sy_p - sr, sx_p + sr, sy_p + sr], fill=fr.rgba(scol, 0.18 * alpha * sh_fade))
        for x0, y0, x1, y1, scol in stem_lines:
            fr.tdraw.line([(x0, y0), (x1, y1)], fill=fr.rgba(scol, 0.34 * alpha), width=max(1, int(round(1.0 * fr.s))))

        for _d, px, py, rad, col, ic_id in pts:
            if ic_id and ic_id in icons_map:
                draw_icon_on_pillow(
                    fr.tdraw._image,  # type: ignore[attr-defined]
                    icons_map[ic_id],
                    px,
                    py,
                    8.5 * fr.fscale * fr.s,
                    col,
                    opacity=alpha,
                )
            else:
                r = max(2.0 * fr.s, rad * fr.s)
                rim = shade_hex_color(col, 0.55)
                hi = shade_hex_color(col, 1.32)
                fr.tdraw.ellipse([px - r, py - r, px + r, py + r], fill=fr.rgba(col, alpha), outline=fr.rgba(rim, alpha), width=max(1, int(round(0.8 * fr.s))))
                hr = max(1.0, r * 0.34)
                fr.tdraw.ellipse(
                    [px - r * 0.32 - hr, py - r * 0.32 - hr, px - r * 0.32 + hr, py - r * 0.32 + hr],
                    fill=fr.rgba(hi, min(1.0, alpha * 0.85)),
                )

        series_list = cell.get("series") or []
        if len(series_list) > 1:
            lx = fr.ax_x + 8.0 * fr.s
            ly = fr.ax_y + 6.0 * fr.s
            for s_item in series_list[:5]:
                scol = str(s_item.get("color", "#38bdf8"))
                slbl = str(s_item.get("label", ""))
                dr = 3.6 * fr.s
                fr.tdraw.ellipse([lx, ly - dr, lx + 2 * dr, ly + dr], fill=fr.rgba(scol, 0.95))
                fr.tdraw.text((lx + 12 * fr.s, ly), slbl, fill=fr.rgba(fr.txt_hex, 0.88), font=fr.f_tick, anchor="lm")
                ly += 15.0 * fr.fscale * fr.s

    render_space3d_pillow_scaffold(tdraw, cell, cs, cw_i, ch_i, rw, rh, fscale, s, helpers, draw_scene=_draw)


def _render_scatter3d_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    alpha = float(cell.get("alpha", 0.90))
    icons_map = cell.get("icons") or {}

    def _draw(fr: Space3DSvgFrame) -> list[str]:
        parts: list[str] = []
        shadows, stem_lines, pts = _collect_scatter3d_points(cell, fr.proj_data)
        t_f = max(0.0, min(1.0, (86.0 - abs(fr.elev)) / 14.0))
        sh_fade = t_f * t_f * (3.0 - 2.0 * t_f)
        if sh_fade > 0.01:
            for sx_p, sy_p, scol in shadows:
                parts.append(f'  <circle cx="{sx_p:.1f}" cy="{sy_p:.1f}" r="2.0" fill="{scol}" fill-opacity="{0.18 * alpha * sh_fade:.2f}" />')
        for x0, y0, x1, y1, scol in stem_lines:
            parts.append(f'  <line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" stroke="{scol}" stroke-opacity="{0.34 * alpha:.2f}" stroke-width="1" />')
        for _d, px, py, rad, col, ic_id in pts:
            if ic_id and ic_id in icons_map:
                parts.append(render_icon_svg_markup(icons_map[ic_id], px, py, 8.5 * fr.fscale, col, opacity=alpha))
            else:
                r = max(2.0, rad)
                rim = shade_hex_color(col, 0.55)
                parts.append(
                    f'  <circle cx="{px:.1f}" cy="{py:.1f}" r="{r:.2f}" fill="{col}" fill-opacity="{alpha:.2f}" '
                    f'stroke="{rim}" stroke-opacity="{alpha:.2f}" stroke-width="0.8" />'
                )

        series_list = cell.get("series") or []
        if len(series_list) > 1:
            lx = fr.ax_x + 8.0
            ly = fr.ax_y + 10.0
            fs = 9.5 * fr.fscale
            for s_item in series_list[:5]:
                scol = str(s_item.get("color", "#38bdf8"))
                slbl = html.escape(str(s_item.get("label", "")))
                parts.append(f'  <circle cx="{lx + 4:.1f}" cy="{ly:.1f}" r="3.6" fill="{scol}" />')
                parts.append(f'  <text x="{lx + 12:.1f}" y="{ly + fs * 0.35:.1f}" fill="{fr.txt_hex}" fill-opacity="0.88" font-family="{fr.cell_font}" font-size="{fs:.1f}">{slbl}</text>')
                ly += 15.0 * fr.fscale
        return parts

    return render_space3d_svg_scaffold(cell, cs, rx, ry, rw, rh, cbar_prefix="sc3d", draw_scene=_draw)


def _render_scatter3d_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    pts_3d: list[tuple[float, float, float, str]] = []
    cmap_name = str(cell.get("cmap", "viridis"))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    for s in cell.get("series") or []:
        xs = s.get("x") or []
        ys = s.get("y") or []
        zs = s.get("z") or []
        cs_arr = s.get("c")
        base_col = str(s.get("color", "#38bdf8"))
        n = min(len(xs), len(ys), len(zs))
        for i in range(n):
            col = (
                sample_field_colormap_hex(max(0.0, min(1.0, (float(cs_arr[i]) - vmin) / v_span)), cmap_name)
                if (cs_arr is not None and i < len(cs_arr))
                else base_col
            )
            pts_3d.append((float(xs[i]), float(ys[i]), float(zs[i]), col))
    return render_space3d_braille_tui(
        cell,
        inner_w,
        inner_h,
        helpers,
        summary_tag=f"3D scatter · {len(pts_3d)} pts",
        points_3d=pts_3d,
    )


register_chart_renderers(
    "scatter3d",
    pillow=_render_scatter3d_pillow,
    svg=_render_scatter3d_svg,
    tui=_render_scatter3d_tui,
)
