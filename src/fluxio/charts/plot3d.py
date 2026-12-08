"""Level-3 `Plot3D(Space3D)` — 3D spatial curves, trajectories, attractors & multi-series lines."""

from __future__ import annotations

import html
import math
from collections.abc import Iterator, Mapping, Sequence
from typing import Any, Self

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
from .families import (
    Space3D,
    pick_series_color,
    sample_field_colormap_hex,
    shade_hex_color,
)
from .triplot import _to_float_list


def is_3d_series_dict(obj: Any) -> bool:
    """Return True if `obj` is a non-empty dict mapping labels to `(x_seq, y_seq, z_seq)` 3-tuples."""
    if not isinstance(obj, Mapping) or not obj:
        return False
    first = next(iter(obj.values()))
    if not isinstance(first, (tuple, list)) or len(first) != 3:
        return False
    return all(
        isinstance(part, Sequence) and not isinstance(part, (str, bytes))
        for part in first
    )


class Plot3D(Space3D):
    """3D line / trajectory chart (`Visual -> Space3D -> Plot3D`)."""

    kind = "plot3d"

    def __init__(
        self,
        x: Any,
        y: Any = None,
        z: Any = None,
        *,
        c: Sequence[float] | None = None,
        label: str = "",
        color: str | Sequence[str] | None = None,
        cmap: str = "viridis",
        linewidth: float = 2.3,
        alpha: float = 0.95,
        marker: bool = False,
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
        eff_cbar = bool(c is not None) if colorbar is None else bool(colorbar)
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
        self.linewidth = max(0.5, float(linewidth))
        self.alpha = max(0.1, min(1.0, float(alpha)))
        self.marker = bool(marker)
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
                    label=str(s_lbl),
                    color=s_col,
                    linewidth=self.linewidth,
                )
        elif callable(x) or isinstance(x, Iterator):
            self._add_series_def(
                x,
                None,
                None,
                c=c,
                label=label,
                color=primary_col,
                linewidth=self.linewidth,
            )
        else:
            if y is None or z is None:
                raise ValueError("Plot3D requires `(x, y, z)` sequences, a dict of 3-tuples, or a callable/generator.")
            self._add_series_def(
                x,
                y,
                z,
                c=c,
                label=label,
                color=primary_col,
                linewidth=self.linewidth,
            )
            self._compile_frame(0.0, 0)

    def _add_series_def(
        self,
        x: Any,
        y: Any,
        z: Any,
        *,
        c: Sequence[float] | None,
        label: str,
        color: str | None,
        linewidth: float,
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
                "c": [float(v) for v in c] if c is not None else None,
                "label": str(label),
                "color": color,
                "linewidth": max(0.5, float(linewidth)),
            }
        )

    def plot3d(
        self,
        x: Any,
        y: Any = None,
        z: Any = None,
        *,
        c: Sequence[float] | None = None,
        label: str = "",
        color: str | None = None,
        linewidth: float | None = None,
    ) -> Self:
        """Superpose an additional 3D curve series onto this `Plot3D` (chainable)."""
        if c is not None and not self.colorbar:
            self.colorbar = True
        if not callable(x) and not isinstance(x, Iterator) and (y is None or z is None):
            raise ValueError("Plot3D.plot3d requires `(x, y, z)` sequences or a dynamic callable/generator.")
        self._add_series_def(
            x,
            y,
            z,
            c=c,
            label=label,
            color=color,
            linewidth=linewidth if linewidth is not None else self.linewidth,
        )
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
    ) -> dict[str, Any]:
        compiled_series: list[dict[str, Any]] = []
        all_x: list[float] = []
        all_y: list[float] = []
        all_z: list[float] = []
        all_c: list[float] = []

        for idx, sd in enumerate(self._series_defs):
            c_arr = sd["c"]
            if sd["source"].is_active:
                raw = sd["source"].evaluate(t, step_index)
                if isinstance(raw, tuple) and len(raw) == 3:
                    xr, yr, zr = raw
                elif isinstance(raw, tuple) and len(raw) == 4:
                    xr, yr, zr, cr = raw
                    c_arr = _to_float_list(cr, "c")
                else:
                    raise ValueError("Dynamic Plot3D source must return `(x, y, z)` or `(x, y, z, c)`.")
            else:
                xr, yr, zr = sd["static_xyz"]

            xs = _to_float_list(xr, "x")
            ys = _to_float_list(yr, "y")
            zs = _to_float_list(zr, "z")
            n = len(xs)
            if n < 2 or len(ys) != n or len(zs) != n:
                raise ValueError(
                    f"Plot3D series {idx} requires matching `x` ({len(xs)}), `y` ({len(ys)}), `z` ({len(zs)}) with >= 2 points."
                )
            if c_arr is not None and len(c_arr) != n:
                raise ValueError(f"Plot3D `c` length ({len(c_arr)}) must match point count ({n}).")

            all_x.extend(xs)
            all_y.extend(ys)
            all_z.extend(zs)
            if c_arr is not None:
                all_c.extend(c_arr)

            s_col = pick_series_color(sd["color"], idx, primary_accent)
            compiled_series.append(
                {
                    "label": sd["label"] or f"Series {idx + 1}",
                    "color": s_col,
                    "linewidth": sd["linewidth"],
                    "x": [round(v, 5) for v in xs],
                    "y": [round(v, 5) for v in ys],
                    "z": [round(v, 5) for v in zs],
                    "c": [round(v, 5) for v in c_arr] if c_arr is not None else None,
                }
            )

        def _pad_dom(vals: list[float], explicit: tuple[float, float] | None) -> list[float]:
            if explicit is not None:
                return [round(explicit[0], 5), round(explicit[1], 5)]
            lo, hi = min(vals), max(vals)
            sp = hi - lo
            pad = sp * 0.05 if sp > 1e-9 else 0.5
            return [round(lo - pad, 5), round(hi + pad, 5)]

        xd = _pad_dom(all_x, self.xlim)
        yd = _pad_dom(all_y, self.ylim)
        zd = _pad_dom(all_z, self.zlim)

        scalar_pool = all_c if all_c else all_z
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
        fr = self._compile_frame(t=t, step_index=step_index, primary_accent=accent)
        frames: list[dict[str, Any]] | None = None
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, int(round(bake_duration * fps)))
            frames = [
                self._compile_frame(t=i / fps, step_index=i, primary_accent=accent)
                for i in range(n_frames)
            ]

        base = self.to_space3d_base_dict(theme_dict=eff_theme, resolved_style=resolved)
        base.update(
            {
                "kind": "plot3d",
                "linewidth": self.linewidth,
                "alpha": self.alpha,
                "marker": self.marker,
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
        return {"id": self.id, "kind": "plot3d", **fr}


def plot3d(
    x: Any,
    y: Any = None,
    z: Any = None,
    *,
    c: Sequence[float] | None = None,
    label: str = "",
    color: str | Sequence[str] | None = None,
    cmap: str = "viridis",
    linewidth: float = 2.3,
    alpha: float = 0.95,
    marker: bool = False,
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
) -> Plot3D:
    """Create a standalone `Plot3D` 3D line/trajectory chart."""
    return Plot3D(
        x,
        y,
        z,
        c=c,
        label=label,
        color=color,
        cmap=cmap,
        linewidth=linewidth,
        alpha=alpha,
        marker=marker,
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


def _collect_plot3d_segments(
    cell: Mapping[str, Any],
    proj_data: Any,
) -> tuple[list[tuple[list[tuple[float, float]], str]], list[tuple[float, float, float, float, float, str, float, bool]]]:
    series_list = cell.get("series") or []
    cmap_name = str(cell.get("cmap", "viridis"))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    z_floor = float((cell.get("z_domain") or [0.0, 1.0])[0])
    want_shadow = bool(cell.get("shadow", True))
    want_marker = bool(cell.get("marker", False))

    shadows: list[tuple[list[tuple[float, float]], str]] = []
    segs: list[tuple[float, float, float, float, float, str, float, bool]] = []

    for s in series_list:
        xs = s.get("x") or []
        ys = s.get("y") or []
        zs = s.get("z") or []
        cs_arr = s.get("c")
        base_col = str(s.get("color", "#38bdf8"))
        lw = float(s.get("linewidth", cell.get("linewidth", 2.3)))
        n = min(len(xs), len(ys), len(zs))
        if n < 2:
            continue
        if want_shadow:
            sh_pts = [proj_data(float(xs[i]), float(ys[i]), z_floor)[:2] for i in range(n)]
            shadows.append((sh_pts, base_col))

        pts = [proj_data(float(xs[i]), float(ys[i]), float(zs[i])) for i in range(n)]
        for i in range(n - 1):
            p0 = pts[i]
            p1 = pts[i + 1]
            depth = 0.5 * (p0[2] + p1[2])
            if cs_arr is not None and i + 1 < len(cs_arr):
                cm = 0.5 * (float(cs_arr[i]) + float(cs_arr[i + 1]))
                col = sample_field_colormap_hex(max(0.0, min(1.0, (cm - vmin) / v_span)), cmap_name)
            else:
                # Subtle depth atmospheric cue so front strands pop over back strands
                shade = max(0.72, min(1.12, 1.0 - 0.22 * depth))
                col = shade_hex_color(base_col, shade)
            segs.append((depth, p0[0], p0[1], p1[0], p1[1], col, lw, want_marker))

    segs.sort(key=lambda it: it[0], reverse=True)
    return shadows, segs


def _render_plot3d_pillow(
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
    alpha = float(cell.get("alpha", 0.95))

    def _draw(fr: Space3DPillowFrame) -> None:
        shadows, segs = _collect_plot3d_segments(cell, fr.proj_data)
        t_f = max(0.0, min(1.0, (86.0 - abs(fr.elev)) / 14.0))
        sh_fade = t_f * t_f * (3.0 - 2.0 * t_f)
        if sh_fade > 0.01:
            for sh_pts, sh_col in shadows:
                fr.tdraw.line(sh_pts, fill=fr.rgba(sh_col, 0.20 * alpha * sh_fade), width=max(1, int(round(1.3 * fr.s))))
        for _d, x0, y0, x1, y1, col, lw, mark in segs:
            w_px = max(1, int(round(lw * fr.s)))
            fr.tdraw.line([(x0, y0), (x1, y1)], fill=fr.rgba(col, alpha), width=w_px)
            if mark:
                r = max(1.8, lw * 1.15 * fr.s)
                fr.tdraw.ellipse([x1 - r, y1 - r, x1 + r, y1 + r], fill=fr.rgba(col, alpha))

        series_list = cell.get("series") or []
        if len(series_list) > 1:
            lx = fr.ax_x + 8.0 * fr.s
            ly = fr.ax_y + 4.0 * fr.s
            for s_item in series_list[:5]:
                scol = str(s_item.get("color", "#38bdf8"))
                slbl = str(s_item.get("label", ""))
                fr.tdraw.line([(lx, ly + 6 * fr.s), (lx + 14 * fr.s, ly + 6 * fr.s)], fill=fr.rgba(scol, 0.95), width=max(2, int(round(2.2 * fr.s))))
                fr.tdraw.text((lx + 18 * fr.s, ly + 6 * fr.s), slbl, fill=fr.rgba(fr.txt_hex, 0.88), font=fr.f_tick, anchor="lm")
                ly += 15.0 * fr.fscale * fr.s

    render_space3d_pillow_scaffold(tdraw, cell, cs, cw_i, ch_i, rw, rh, fscale, s, helpers, draw_scene=_draw)


def _render_plot3d_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    alpha = float(cell.get("alpha", 0.95))

    def _draw(fr: Space3DSvgFrame) -> list[str]:
        parts: list[str] = []
        shadows, segs = _collect_plot3d_segments(cell, fr.proj_data)
        t_f = max(0.0, min(1.0, (86.0 - abs(fr.elev)) / 14.0))
        sh_fade = t_f * t_f * (3.0 - 2.0 * t_f)
        if sh_fade > 0.01:
            for sh_pts, sh_col in shadows:
                pstr = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in sh_pts)
                parts.append(
                    f'  <polyline points="{pstr}" fill="none" stroke="{sh_col}" '
                    f'stroke-opacity="{0.20 * alpha * sh_fade:.2f}" stroke-width="1.3" stroke-linecap="round" />'
                )
        for _d, x0, y0, x1, y1, col, lw, mark in segs:
            parts.append(
                f'  <line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" '
                f'stroke="{col}" stroke-opacity="{alpha:.2f}" stroke-width="{lw:.2f}" stroke-linecap="round" />'
            )
            if mark:
                parts.append(f'  <circle cx="{x1:.1f}" cy="{y1:.1f}" r="{max(1.8, lw * 1.1):.1f}" fill="{col}" fill-opacity="{alpha:.2f}" />')

        series_list = cell.get("series") or []
        if len(series_list) > 1:
            lx = fr.ax_x + 8.0
            ly = fr.ax_y + 10.0
            fs = 9.5 * fr.fscale
            for s_item in series_list[:5]:
                scol = str(s_item.get("color", "#38bdf8"))
                slbl = html.escape(str(s_item.get("label", "")))
                parts.append(f'  <line x1="{lx:.1f}" y1="{ly:.1f}" x2="{lx + 14:.1f}" y2="{ly:.1f}" stroke="{scol}" stroke-width="2.2" />')
                parts.append(f'  <text x="{lx + 18:.1f}" y="{ly + fs * 0.35:.1f}" fill="{fr.txt_hex}" fill-opacity="0.88" font-family="{fr.cell_font}" font-size="{fs:.1f}">{slbl}</text>')
                ly += 15.0 * fr.fscale
        return parts

    return render_space3d_svg_scaffold(cell, cs, rx, ry, rw, rh, cbar_prefix="p3d", draw_scene=_draw)


def _render_plot3d_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    segs_3d: list[tuple[tuple[float, float, float], tuple[float, float, float], str]] = []
    n_pts = 0
    for s in cell.get("series") or []:
        xs = s.get("x") or []
        ys = s.get("y") or []
        zs = s.get("z") or []
        col = str(s.get("color", "#38bdf8"))
        n = min(len(xs), len(ys), len(zs))
        n_pts += n
        for i in range(n - 1):
            segs_3d.append(
                (
                    (float(xs[i]), float(ys[i]), float(zs[i])),
                    (float(xs[i + 1]), float(ys[i + 1]), float(zs[i + 1])),
                    col,
                )
            )
    return render_space3d_braille_tui(
        cell,
        inner_w,
        inner_h,
        helpers,
        summary_tag=f"3D plot · {n_pts} pts",
        segments_3d=segs_3d,
    )


register_chart_renderers(
    "plot3d",
    pillow=_render_plot3d_pillow,
    svg=_render_plot3d_svg,
    tui=_render_plot3d_tui,
)
