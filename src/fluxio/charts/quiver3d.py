"""Level-3 `Quiver3D(Space3D)` — 3D spatial vector fields (magnetic dipoles, vortices, gradients)."""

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
from .families import (
    Space3D,
    sample_field_colormap_hex,
)
from .triplot import _to_float_list


def _flatten_3d_grid_uvw(u_arr: Any, v_arr: Any, w_arr: Any) -> tuple[list[float], list[float], list[float], list[float], list[float], list[float]]:
    if hasattr(u_arr, "tolist"):
        u_arr = u_arr.tolist()
    if hasattr(v_arr, "tolist"):
        v_arr = v_arr.tolist()
    if hasattr(w_arr, "tolist"):
        w_arr = w_arr.tolist()
    nx = len(u_arr)
    ny = len(u_arr[0]) if nx else 0
    nz = len(u_arr[0][0]) if (nx and ny) else 0
    if nx < 1 or ny < 1 or nz < 1:
        raise ValueError("Quiver3D 3D grid requires non-empty `[nx][ny][nz]` arrays.")
    xs: list[float] = []
    ys: list[float] = []
    zs: list[float] = []
    us: list[float] = []
    vs: list[float] = []
    ws: list[float] = []
    for i in range(nx):
        for j in range(ny):
            for k in range(nz):
                u_val = float(u_arr[i][j][k])
                v_val = float(v_arr[i][j][k])
                w_val = float(w_arr[i][j][k])
                if not (math.isfinite(u_val) and math.isfinite(v_val) and math.isfinite(w_val)):
                    continue
                xs.append(float(i))
                ys.append(float(j))
                zs.append(float(k))
                us.append(u_val)
                vs.append(v_val)
                ws.append(w_val)
    return xs, ys, zs, us, vs, ws


class Quiver3D(Space3D):
    """3D vector field chart (`Visual -> Space3D -> Quiver3D`)."""

    kind = "quiver3d"

    def __init__(
        self,
        x_or_u: Any,
        y_or_v: Any = None,
        z_or_w: Any = None,
        u: Any = None,
        v: Any = None,
        w: Any = None,
        *,
        c: Sequence[float] | None = None,
        cmap: str = "viridis",
        color: str | None = None,
        normalize: bool = False,
        pivot: str = "tail",
        scale: float = 1.0,
        linewidth: float = 1.7,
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
        elev: float = 24.0,
        azim: float = -56.0,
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
        piv = str(pivot).strip().lower()
        if piv not in ("tail", "mid", "middle", "tip"):
            raise ValueError(f"Unsupported Quiver3D pivot {pivot!r}; expected 'tail', 'mid', or 'tip'.")
        if piv == "middle":
            piv = "mid"
        use_cmap = color is None
        eff_cbar = use_cmap if colorbar is None else bool(colorbar)
        super().__init__(
            label=card_title,
            color=color,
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
        self.use_cmap = use_cmap
        self.arrow_color = color
        self.normalize = bool(normalize)
        self.pivot = piv
        self.scale = max(0.05, float(scale))
        self.linewidth = max(0.5, float(linewidth))
        self.alpha = max(0.1, min(1.0, float(alpha)))
        self._c_arg = c

        self._source = DynamicSourceBuffer()
        self._static_args: tuple[Any, Any, Any, Any, Any, Any] | None = None
        if callable(x_or_u):
            self._source.bind_callable(x_or_u)
        elif isinstance(x_or_u, Iterator):
            self._source.bind_iterator(x_or_u)
        else:
            self._static_args = (x_or_u, y_or_v, z_or_w, u, v, w)
            self._compile_frame(0.0, 0)

    @property
    def is_dynamic(self) -> bool:
        return self._source.is_active

    def reset_cursor(self) -> None:
        self._source.reset()

    def _compile_frame(self, t: float = 0.0, step_index: int | None = 0) -> dict[str, Any]:
        if self._source.is_active:
            raw = self._source.evaluate(t, step_index)
            if isinstance(raw, tuple) and len(raw) == 6:
                a0, a1, a2, a3, a4, a5 = raw
            elif isinstance(raw, tuple) and len(raw) == 3:
                a0, a1, a2, a3, a4, a5 = raw[0], raw[1], raw[2], None, None, None
            else:
                raise ValueError("Dynamic Quiver3D source must return `(x, y, z, u, v, w)` or 3D `(U, V, W)`.")
        else:
            assert self._static_args is not None
            a0, a1, a2, a3, a4, a5 = self._static_args

        if a3 is None and a4 is None and a5 is None:
            if a1 is None or a2 is None:
                raise ValueError("Quiver3D requires `(x, y, z, u, v, w)` or 3D `(U, V, W)` arrays.")
            xs, ys, zs, us, vs, ws = _flatten_3d_grid_uvw(a0, a1, a2)
        else:
            if a1 is None or a2 is None or a3 is None or a4 is None or a5 is None:
                raise ValueError("Quiver3D requires all 6 sequences `(x, y, z, u, v, w)`.")
            xs = _to_float_list(a0, "x")
            ys = _to_float_list(a1, "y")
            zs = _to_float_list(a2, "z")
            us = _to_float_list(a3, "u")
            vs = _to_float_list(a4, "v")
            ws = _to_float_list(a5, "w")

        n = len(xs)
        if n < 1 or not (len(ys) == len(zs) == len(us) == len(vs) == len(ws) == n):
            raise ValueError("Quiver3D requires matching `(x, y, z, u, v, w)` lengths >= 1.")

        c_custom = _to_float_list(self._c_arg, "c") if self._c_arg is not None else None
        if c_custom is not None and len(c_custom) != n:
            raise ValueError(f"Quiver3D `c` length ({len(c_custom)}) must match vector count ({n}).")

        mags = [math.sqrt(us[i] ** 2 + vs[i] ** 2 + ws[i] ** 2) for i in range(n)]
        max_mag = max(mags) if mags else 1.0
        if max_mag <= 1e-12:
            max_mag = 1.0

        x_lo, x_hi = min(xs), max(xs)
        y_lo, y_hi = min(ys), max(ys)
        z_lo, z_hi = min(zs), max(zs)
        x_sp = max(1.0, x_hi - x_lo) if x_hi > x_lo else 1.0
        y_sp = max(1.0, y_hi - y_lo) if y_hi > y_lo else 1.0
        z_sp = max(1.0, z_hi - z_lo) if z_hi > z_lo else 1.0
        diag_sp = (x_sp + y_sp + z_sp) / 3.0
        # Target arrow length relative to 3D cube cell spacing
        base_len = (diag_sp / max(2.2, n ** (1.0 / 3.0))) * 0.72 * self.scale

        arrows: list[list[float]] = []
        scalars: list[float] = []
        all_tx: list[float] = list(xs)
        all_ty: list[float] = list(ys)
        all_tz: list[float] = list(zs)

        for i in range(n):
            m = mags[i]
            sc = c_custom[i] if c_custom is not None else m
            scalars.append(sc)
            if m <= 1e-12:
                dx = dy = dz = 0.0
            elif self.normalize:
                dx = (us[i] / m) * base_len
                dy = (vs[i] / m) * base_len
                dz = (ws[i] / m) * base_len
            else:
                fac = (m / max_mag) * base_len / m
                dx = us[i] * fac
                dy = vs[i] * fac
                dz = ws[i] * fac

            if self.pivot == "tail":
                x0, y0, z0 = xs[i], ys[i], zs[i]
            elif self.pivot == "mid":
                x0, y0, z0 = xs[i] - 0.5 * dx, ys[i] - 0.5 * dy, zs[i] - 0.5 * dz
            else:
                x0, y0, z0 = xs[i] - dx, ys[i] - dy, zs[i] - dz
            x1, y1, z1 = x0 + dx, y0 + dy, z0 + dz
            all_tx.extend((x0, x1))
            all_ty.extend((y0, y1))
            all_tz.extend((z0, z1))
            arrows.append(
                [
                    round(x0, 5),
                    round(y0, 5),
                    round(z0, 5),
                    round(x1, 5),
                    round(y1, 5),
                    round(z1, 5),
                    round(m, 5),
                    round(sc, 5),
                ]
            )

        def _dom(vals: list[float], exp: tuple[float, float] | None) -> list[float]:
            if exp is not None:
                return [round(exp[0], 5), round(exp[1], 5)]
            lo, hi = min(vals), max(vals)
            pad = (hi - lo) * 0.05 if hi > lo else 0.5
            return [round(lo - pad, 5), round(hi + pad, 5)]

        vmin = self.vmin if self.vmin is not None else min(scalars)
        vmax = self.vmax if self.vmax is not None else max(scalars)
        if vmax <= vmin:
            vmax = vmin + 1.0

        return {
            "arrows": arrows,
            "x_domain": _dom(all_tx, self.xlim),
            "y_domain": _dom(all_ty, self.ylim),
            "z_domain": _dom(all_tz, self.zlim),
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
                "kind": "quiver3d",
                "use_cmap": self.use_cmap,
                "arrow_color": self.arrow_color,
                "normalize": self.normalize,
                "pivot": self.pivot,
                "scale": self.scale,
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
        return {"id": self.id, "kind": "quiver3d", **fr}


def quiver3d(
    x_or_u: Any,
    y_or_v: Any = None,
    z_or_w: Any = None,
    u: Any = None,
    v: Any = None,
    w: Any = None,
    *,
    c: Sequence[float] | None = None,
    cmap: str = "viridis",
    color: str | None = None,
    normalize: bool = False,
    pivot: str = "tail",
    scale: float = 1.0,
    linewidth: float = 1.7,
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
    elev: float = 24.0,
    azim: float = -56.0,
    projection: str = "persp",
    show_grid: bool = True,
    card_title: str = "",
    description: str = "",
    title: str = "",
    subtitle: str = "",
    size: tuple[int, int] = (740, 480),
    theme: str = "dark",
) -> Quiver3D:
    """Create a standalone `Quiver3D` 3D vector field chart."""
    return Quiver3D(
        x_or_u,
        y_or_v,
        z_or_w,
        u,
        v,
        w,
        c=c,
        cmap=cmap,
        color=color,
        normalize=normalize,
        pivot=pivot,
        scale=scale,
        linewidth=linewidth,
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


def _compute_arrow_head_2d(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    scale_s: float = 1.0,
) -> list[tuple[float, float]] | None:
    dx = x1 - x0
    dy = y1 - y0
    ln = math.hypot(dx, dy)
    if ln < 2.0 * scale_s:
        return None
    ux, uy = dx / ln, dy / ln
    px, py = -uy, ux
    hl = min(8.5 * scale_s, max(3.5 * scale_s, ln * 0.34))
    hw = hl * 0.42
    bx = x1 - ux * hl
    by = y1 - uy * hl
    return [(x1, y1), (bx + px * hw, by + py * hw), (bx - px * hw, by - py * hw)]


def _render_quiver3d_pillow(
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
    lw = max(1, int(round(float(cell.get("linewidth", 1.7)) * s)))
    use_cmap = bool(cell.get("use_cmap", True))
    fixed_col = str(cell.get("arrow_color") or cs.get("accent", "#38bdf8"))

    def _draw(fr: Space3DPillowFrame) -> None:
        v_span = max(1e-12, fr.vmax - fr.vmin)
        items: list[tuple[float, float, float, float, float, str]] = []
        for arr in cell.get("arrows") or []:
            p0 = fr.proj_data(float(arr[0]), float(arr[1]), float(arr[2]))
            p1 = fr.proj_data(float(arr[3]), float(arr[4]), float(arr[5]))
            depth = 0.5 * (p0[2] + p1[2])
            col = (
                sample_field_colormap_hex(max(0.0, min(1.0, (float(arr[7]) - fr.vmin) / v_span)), fr.cmap_name)
                if use_cmap
                else fixed_col
            )
            items.append((depth, p0[0], p0[1], p1[0], p1[1], col))
        items.sort(key=lambda it: it[0], reverse=True)
        for _d, x0, y0, x1, y1, col in items:
            c_rgba = fr.rgba(col, alpha)
            fr.tdraw.line([(x0, y0), (x1, y1)], fill=c_rgba, width=lw)
            hd = _compute_arrow_head_2d(x0, y0, x1, y1, fr.s)
            if hd:
                fr.tdraw.polygon(hd, fill=c_rgba)

    render_space3d_pillow_scaffold(tdraw, cell, cs, cw_i, ch_i, rw, rh, fscale, s, helpers, draw_scene=_draw)


def _render_quiver3d_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    alpha = float(cell.get("alpha", 0.94))
    lw = float(cell.get("linewidth", 1.7))
    use_cmap = bool(cell.get("use_cmap", True))
    fixed_col = str(cell.get("arrow_color") or cs.get("accent", "#38bdf8"))

    def _draw(fr: Space3DSvgFrame) -> list[str]:
        parts: list[str] = []
        v_span = max(1e-12, fr.vmax - fr.vmin)
        items: list[tuple[float, float, float, float, float, str]] = []
        for arr in cell.get("arrows") or []:
            p0 = fr.proj_data(float(arr[0]), float(arr[1]), float(arr[2]))
            p1 = fr.proj_data(float(arr[3]), float(arr[4]), float(arr[5]))
            depth = 0.5 * (p0[2] + p1[2])
            col = (
                sample_field_colormap_hex(max(0.0, min(1.0, (float(arr[7]) - fr.vmin) / v_span)), fr.cmap_name)
                if use_cmap
                else fixed_col
            )
            items.append((depth, p0[0], p0[1], p1[0], p1[1], col))
        items.sort(key=lambda it: it[0], reverse=True)
        for _d, x0, y0, x1, y1, col in items:
            parts.append(
                f'  <line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" '
                f'stroke="{col}" stroke-opacity="{alpha:.2f}" stroke-width="{lw:.2f}" stroke-linecap="round" />'
            )
            hd = _compute_arrow_head_2d(x0, y0, x1, y1, 1.0)
            if hd:
                pstr = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in hd)
                parts.append(f'  <polygon points="{pstr}" fill="{col}" fill-opacity="{alpha:.2f}" />')
        return parts

    return render_space3d_svg_scaffold(cell, cs, rx, ry, rw, rh, cbar_prefix="q3d", draw_scene=_draw)


def _render_quiver3d_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    arrows = cell.get("arrows") or []
    use_cmap = bool(cell.get("use_cmap", True))
    cmap_name = str(cell.get("cmap", "viridis"))
    fixed_col = str(cell.get("arrow_color") or "#38bdf8")
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    segs_3d: list[tuple[tuple[float, float, float], tuple[float, float, float], str]] = []
    for arr in arrows:
        col = (
            sample_field_colormap_hex(max(0.0, min(1.0, (float(arr[7]) - vmin) / v_span)), cmap_name)
            if use_cmap
            else fixed_col
        )
        segs_3d.append(
            (
                (float(arr[0]), float(arr[1]), float(arr[2])),
                (float(arr[3]), float(arr[4]), float(arr[5])),
                col,
            )
        )
    return render_space3d_braille_tui(
        cell,
        inner_w,
        inner_h,
        helpers,
        summary_tag=f"3D quiver · {len(arrows)} vecs",
        segments_3d=segs_3d,
    )


register_chart_renderers(
    "quiver3d",
    pillow=_render_quiver3d_pillow,
    svg=_render_quiver3d_svg,
    tui=_render_quiver3d_tui,
)
