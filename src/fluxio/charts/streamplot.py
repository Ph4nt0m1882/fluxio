"""Level-3 `Streamplot(Field2D)` visualization: RK2 streamlines with segment coloring & arrowheads."""

from __future__ import annotations

import html
import math
from collections.abc import Iterator, Mapping, Sequence
from typing import Any

from PIL import ImageDraw

from ..theme import hex_to_rgb, resolve_cell_style, resolve_theme
from ._common import DynamicSourceBuffer
from ._field2d_render import (
    Field2DPillowFrame,
    Field2DSvgFrame,
    ansi_rgb_fg,
    project_sphere_point,
    render_field2d_pillow_scaffold,
    render_field2d_svg_scaffold,
)
from .base import register_chart_renderers
from .families import (
    Field2D,
    format_tick_number,
    sample_field_colormap_hex,
    sample_field_colormap_rgb,
)

_TUI_ARROWS = ("→", "↗", "↑", "↖", "←", "↙", "↓", "↘")


def _to_finite(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, complex):
        return float(v.real) if math.isfinite(v.real) else None
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _extract_2d_grid(arr: Any, name: str) -> list[list[float | None]]:
    if hasattr(arr, "_flat") and hasattr(arr, "nrows") and hasattr(arr, "ncols"):
        nr = int(arr.nrows)
        nc = int(arr.ncols)
        flat = arr._flat
        rows = [list(flat[r * nc : (r + 1) * nc]) for r in range(nr)]
    elif hasattr(arr, "tolist") and callable(arr.tolist):
        raw = arr.tolist()
        if not isinstance(raw, list) or not raw or not isinstance(raw[0], (list, tuple)):
            raise ValueError(f"Streamplot `{name}` must be a 2D array or fx.Matrix (>= 2x2).")
        rows = [list(r) for r in raw]
    elif isinstance(arr, Sequence) and not isinstance(arr, (str, bytes)):
        if not arr or not isinstance(arr[0], Sequence) or isinstance(arr[0], (str, bytes)):
            raise ValueError(f"Streamplot `{name}` must be a 2D sequence or fx.Matrix (>= 2x2).")
        rows = [list(r) for r in arr]
    else:
        raise ValueError(f"Streamplot `{name}` must be a 2D sequence, NumPy array, or fx.Matrix.")

    nrows = len(rows)
    ncols = len(rows[0]) if nrows > 0 else 0
    if nrows < 2 or ncols < 2:
        raise ValueError(f"Streamplot `{name}` requires at least a 2x2 grid, got {nrows}x{ncols}.")
    for r_i, row in enumerate(rows):
        if len(row) != ncols:
            raise ValueError(f"Streamplot `{name}` must be rectangular (row {r_i} has {len(row)} cols, expected {ncols}).")
    return [[_to_finite(val) for val in row] for row in rows]


def _spiral_seed_order(m: int) -> list[tuple[int, int]]:
    """Generate `(row, col)` mask indices spiralling inward from the domain perimeter."""
    out: list[tuple[int, int]] = []
    top, bottom, left, right = 0, m - 1, 0, m - 1
    while top <= bottom and left <= right:
        for c in range(left, right + 1):
            out.append((top, c))
        top += 1
        for r in range(top, bottom + 1):
            out.append((r, right))
        right -= 1
        if top <= bottom:
            for c in range(right, left - 1, -1):
                out.append((bottom, c))
            bottom -= 1
        if left <= right:
            for r in range(bottom, top - 1, -1):
                out.append((r, left))
            left += 1
    return out


def _sample_grid_norm(
    grid: list[list[float | None]],
    nx: int,
    ny: int,
    u_norm: float,
    v_norm: float,
) -> float | None:
    if u_norm < 0.0 or u_norm > 1.0 or v_norm < 0.0 or v_norm > 1.0:
        return None
    fx = u_norm * (nx - 1)
    fy = v_norm * (ny - 1)
    ix = min(nx - 2, max(0, int(math.floor(fx))))
    iy = min(ny - 2, max(0, int(math.floor(fy))))
    tx = fx - ix
    ty = fy - iy
    v00 = grid[iy][ix]
    v10 = grid[iy][ix + 1]
    v11 = grid[iy + 1][ix + 1]
    v01 = grid[iy + 1][ix]
    if v00 is None or v10 is None or v11 is None or v01 is None:
        return None
    return (
        (1.0 - tx) * (1.0 - ty) * v00
        + tx * (1.0 - ty) * v10
        + tx * ty * v11
        + (1.0 - tx) * ty * v01
    )


def _integrate_streamlines(
    u_raw: Any,
    v_raw: Any,
    x_raw: Sequence[float] | None,
    y_raw: Sequence[float] | None,
    c_raw: Any,
    density: float,
    minlength: float,
) -> dict[str, Any]:
    u_grid = _extract_2d_grid(u_raw, "u")
    v_grid = _extract_2d_grid(v_raw, "v")
    ny = len(u_grid)
    nx = len(u_grid[0])
    if len(v_grid) != ny or len(v_grid[0]) != nx:
        raise ValueError(
            f"Streamplot `u` ({ny}x{nx}) and `v` ({len(v_grid)}x{len(v_grid[0])}) must have identical shapes."
        )

    c_grid: list[list[float | None]] | None = None
    if c_raw is not None:
        c_grid = _extract_2d_grid(c_raw, "c")
        if len(c_grid) != ny or len(c_grid[0]) != nx:
            raise ValueError("Streamplot scalar field `c` must match `u`/`v` shape.")

    if x_raw is not None:
        xs = [float(val) for val in (x_raw.tolist() if hasattr(x_raw, "tolist") else x_raw)]
        if len(xs) != nx:
            raise ValueError(f"Streamplot `x` length ({len(xs)}) must match `u` ncols ({nx}).")
    else:
        xs = [float(j) for j in range(nx)]

    if y_raw is not None:
        ys = [float(val) for val in (y_raw.tolist() if hasattr(y_raw, "tolist") else y_raw)]
        if len(ys) != ny:
            raise ValueError(f"Streamplot `y` length ({len(ys)}) must match `u` nrows ({ny}).")
    else:
        ys = [float(i) for i in range(ny)]

    x_min, x_max = xs[0], xs[-1]
    y_min, y_max = ys[0], ys[-1]
    x_span = x_max - x_min if abs(x_max - x_min) > 1e-12 else 1.0
    y_span = y_max - y_min if abs(y_max - y_min) > 1e-12 else 1.0

    # Compute speed & color bounds across valid grid cells
    c_min = math.inf
    c_max = -math.inf
    max_speed = 0.0
    for i in range(ny):
        for j in range(nx):
            uv = u_grid[i][j]
            vv = v_grid[i][j]
            if uv is None or vv is None:
                continue
            spd = math.hypot(uv, vv)
            if spd > max_speed:
                max_speed = spd
            cv = c_grid[i][j] if c_grid is not None else spd
            if cv is not None:
                if cv < c_min:
                    c_min = cv
                if cv > c_max:
                    c_max = cv

    if not math.isfinite(c_min) or not math.isfinite(c_max):
        c_min, c_max = 0.0, 1.0
    elif c_max <= c_min:
        c_max = c_min + 1.0
    max_speed = max(1e-9, max_speed)

    # Masking grid resolution controlled by density
    m_res = max(10, min(54, int(round(24.0 * max(0.25, min(2.5, density))))))
    mask = [[False] * m_res for _ in range(m_res)]
    ds = 0.42 / m_res
    max_steps = int(m_res * 6.5)

    def _vel_at(px: float, py: float) -> tuple[float, float, float, float] | None:
        uv = _sample_grid_norm(u_grid, nx, ny, px, py)
        vv = _sample_grid_norm(v_grid, nx, ny, px, py)
        if uv is None or vv is None:
            return None
        spd = math.hypot(uv, vv)
        cv = _sample_grid_norm(c_grid, nx, ny, px, py) if c_grid is not None else spd
        if cv is None:
            cv = spd
        return uv, vv, spd, cv

    def _trace(sx: float, sy: float, direction: float) -> tuple[list[tuple[float, float, float, float]], set[tuple[int, int]]]:
        pts: list[tuple[float, float, float, float]] = []
        visited: set[tuple[int, int]] = set()
        px, py = sx, sy
        prev_cell = (min(m_res - 1, max(0, int(py * m_res))), min(m_res - 1, max(0, int(px * m_res))))
        visited.add(prev_cell)

        for _ in range(max_steps):
            v1 = _vel_at(px, py)
            if v1 is None:
                break
            u1, w1, spd1, _c1 = v1
            # Map physical velocity into normalized [0, 1]^2 space
            du1 = (u1 / x_span) * direction
            dv1 = (w1 / y_span) * direction
            n1 = math.hypot(du1, dv1)
            if n1 < 1e-10:
                break
            du1 /= n1
            dv1 /= n1

            # Midpoint RK2
            mx = px + 0.5 * ds * du1
            my = py + 0.5 * ds * dv1
            v2 = _vel_at(mx, my)
            if v2 is None:
                break
            u2, w2, _spd2, _c2 = v2
            du2 = (u2 / x_span) * direction
            dv2 = (w2 / y_span) * direction
            n2 = math.hypot(du2, dv2)
            if n2 < 1e-10:
                break
            du2 /= n2
            dv2 /= n2

            nx_p = px + ds * du2
            ny_p = py + ds * dv2
            if nx_p < 0.0 or nx_p > 1.0 or ny_p < 0.0 or ny_p > 1.0:
                break

            cell = (min(m_res - 1, max(0, int(ny_p * m_res))), min(m_res - 1, max(0, int(nx_p * m_res))))
            if cell != prev_cell:
                if mask[cell[0]][cell[1]] or cell in visited:
                    break
                visited.add(cell)
                prev_cell = cell

            v_end = _vel_at(nx_p, ny_p)
            if v_end is None:
                break
            pts.append((nx_p, ny_p, v_end[2], v_end[3]))
            px, py = nx_p, ny_p

        return pts, visited

    streamlines: list[dict[str, Any]] = []
    min_arc = max(0.03, float(minlength) * 0.28)
    arrow_spacing = max(0.16, 0.34 / max(0.5, min(2.0, density)))

    for mr, mc in _spiral_seed_order(m_res):
        if mask[mr][mc]:
            continue
        sx = (mc + 0.5) / m_res
        sy = (mr + 0.5) / m_res
        v0 = _vel_at(sx, sy)
        if v0 is None or v0[2] < 1e-10:
            mask[mr][mc] = True
            continue

        fwd_pts, fwd_vis = _trace(sx, sy, +1.0)
        bwd_pts, bwd_vis = _trace(sx, sy, -1.0)

        bwd_pts.reverse()
        full_norm = bwd_pts + [(sx, sy, v0[2], v0[3])] + fwd_pts
        arc_len = (len(full_norm) - 1) * ds
        if len(full_norm) < 3 or arc_len < min_arc:
            mask[mr][mc] = True
            continue

        for vr, vc in fwd_vis | bwd_vis:
            mask[vr][vc] = True

        # Convert to physical coordinates and place directional arrowheads along arc length
        phys_pts: list[list[float]] = []
        arrows: list[list[float]] = []
        dist_since_arrow = arrow_spacing * 0.5

        for idx, (nx_p, ny_p, spd, cv) in enumerate(full_norm):
            px_phys = x_min + nx_p * x_span
            py_phys = y_min + ny_p * y_span
            phys_pts.append([round(px_phys, 5), round(py_phys, 5), round(spd, 5), round(cv, 5)])
            if idx > 0:
                dist_since_arrow += ds
                if dist_since_arrow >= arrow_spacing and idx < len(full_norm) - 1:
                    prev_p = full_norm[idx - 1]
                    next_p = full_norm[idx + 1]
                    tx = (next_p[0] - prev_p[0]) * x_span
                    ty = (next_p[1] - prev_p[1]) * y_span
                    tn = math.hypot(tx, ty)
                    if tn > 1e-12:
                        arrows.append([round(px_phys, 5), round(py_phys, 5), round(tx / tn, 5), round(ty / tn, 5), round(cv, 5)])
                        dist_since_arrow = 0.0

        # Ensure every valid streamline has at least one midpoint arrowhead
        if not arrows and len(full_norm) >= 3:
            mid = len(full_norm) // 2
            prev_p = full_norm[mid - 1]
            cur_p = full_norm[mid]
            next_p = full_norm[mid + 1]
            tx = (next_p[0] - prev_p[0]) * x_span
            ty = (next_p[1] - prev_p[1]) * y_span
            tn = math.hypot(tx, ty)
            if tn > 1e-12:
                arrows.append(
                    [
                        round(x_min + cur_p[0] * x_span, 5),
                        round(y_min + cur_p[1] * y_span, 5),
                        round(tx / tn, 5),
                        round(ty / tn, 5),
                        round(cur_p[3], 5),
                    ]
                )

        streamlines.append({"points": phys_pts, "arrows": arrows})

    return {
        "nrows": ny,
        "ncols": nx,
        "x": xs,
        "y": ys,
        "u": u_grid,
        "v": v_grid,
        "x_domain": [x_min, x_max],
        "y_domain": [y_min, y_max],
        "max_speed": round(max_speed, 6),
        "vmin": round(c_min, 6),
        "vmax": round(c_max, 6),
        "streamlines": streamlines,
    }


class Streamplot(Field2D):
    """2D continuous flow streamline visualization (`fx.Streamplot` / `fx.streamplot()`).

    Integrates bidirectional RK2 streamlines with Jobard-Lefer spacing masks, segment-by-segment
    speed colormapping, directional arrowheads, and native `fx.Matrix` support.
    """

    def __init__(
        self,
        u: Any,
        v: Any = None,
        *,
        x: Sequence[float] | None = None,
        y: Sequence[float] | None = None,
        c: Any = None,
        density: float = 1.0,
        minlength: float = 0.1,
        cmap: str = "viridis",
        color: str | None = None,
        linewidth: float | str = 1.6,
        arrowsize: float = 1.0,
        alpha: float = 0.94,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool | None = None,
        colorbar_label: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: tuple[float, float] | None = None,
        ylim: tuple[float, float] | None = None,
        geometry: str = "planar",
        elev: float = 22.0,
        azim: float = -20.0,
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
        use_cmap = color is None
        eff_cbar = use_cmap if colorbar is None else bool(colorbar)

        super().__init__(
            title=title or card_title,
            theme=theme,
            size=size,
            fps=fps,
            allow_3d=(str(geometry).strip().lower() == "spherical"),
            view="3d" if str(geometry).strip().lower() == "spherical" else "2d",
            geometry=geometry,
            elev=elev,
            azim=azim,
            cmap=cmap,
            colorbar=eff_cbar,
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

        self._x_arg = x
        self._y_arg = y
        self._c_arg = c
        self.density = max(0.25, min(2.5, float(density)))
        self.minlength = max(0.02, float(minlength))
        self.use_cmap = use_cmap
        self.stream_color = color
        self.vary_linewidth = isinstance(linewidth, str) and linewidth.strip().lower() == "speed"
        self.linewidth = 1.8 if self.vary_linewidth else max(0.6, float(linewidth))
        self.arrowsize = max(0.4, float(arrowsize))
        self.alpha = max(0.1, min(1.0, float(alpha)))
        self.vmin = float(vmin) if vmin is not None else None
        self.vmax = float(vmax) if vmax is not None else None

        self._source = DynamicSourceBuffer()
        self._static_uv: tuple[Any, Any] | None = None
        if callable(u):
            self._source.bind_callable(u)
        elif isinstance(u, Iterator):
            self._source.bind_iterator(u)
        else:
            if v is None:
                raise ValueError("Streamplot requires `(u, v)` 2D fields or a dynamic callable/generator.")
            self._static_uv = (u, v)
            _integrate_streamlines(u, v, x, y, c, self.density, self.minlength)

    @property
    def is_dynamic(self) -> bool:
        return self._source.is_active

    def reset_cursor(self) -> None:
        self._source.reset()

    def _compile_frame(self, t: float = 0.0, step_index: int | None = 0) -> dict[str, Any]:
        if self._source.is_active:
            raw = self._source.evaluate(t, step_index)
            if isinstance(raw, tuple) and len(raw) == 2:
                u_in, v_in = raw
                c_in = self._c_arg
            elif isinstance(raw, tuple) and len(raw) == 3:
                u_in, v_in, c_in = raw
            else:
                raise ValueError("Dynamic Streamplot source must return `(u, v)` or `(u, v, c)`.")
        else:
            assert self._static_uv is not None
            u_in, v_in = self._static_uv
            c_in = self._c_arg

        fr = _integrate_streamlines(u_in, v_in, self._x_arg, self._y_arg, c_in, self.density, self.minlength)
        if self.vmin is not None:
            fr["vmin"] = self.vmin
        if self.vmax is not None:
            fr["vmax"] = self.vmax
        if fr["vmax"] <= fr["vmin"]:
            fr["vmax"] = fr["vmin"] + 1.0
        return fr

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
                "kind": "streamplot",
                "resolved_style": resolved,
                "view": "3d" if self.geometry == "spherical" else "2d",
                "use_cmap": self.use_cmap,
                "stream_color": self.stream_color,
                "vary_linewidth": self.vary_linewidth,
                "linewidth": self.linewidth,
                "arrowsize": self.arrowsize,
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
        return {"id": self.id, "kind": "streamplot", **fr}


def streamplot(
    u: Any,
    v: Any = None,
    *,
    x: Sequence[float] | None = None,
    y: Sequence[float] | None = None,
    c: Any = None,
    density: float = 1.0,
    minlength: float = 0.1,
    cmap: str = "viridis",
    color: str | None = None,
    linewidth: float | str = 1.6,
    arrowsize: float = 1.0,
    alpha: float = 0.94,
    vmin: float | None = None,
    vmax: float | None = None,
    colorbar: bool | None = None,
    colorbar_label: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xlim: tuple[float, float] | None = None,
    ylim: tuple[float, float] | None = None,
    geometry: str = "planar",
    elev: float = 22.0,
    azim: float = -20.0,
    show_grid: bool = True,
    card_title: str = "",
    card_subtitle: str = "",
    title: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (720, 440),
    fps: int = 20,
    no_bg: bool = False,
    frameless: bool = False,
) -> Streamplot:
    """Create a standalone 2D `Streamplot` flow visualization."""
    return Streamplot(
        u,
        v,
        x=x,
        y=y,
        c=c,
        density=density,
        minlength=minlength,
        cmap=cmap,
        color=color,
        linewidth=linewidth,
        arrowsize=arrowsize,
        alpha=alpha,
        vmin=vmin,
        vmax=vmax,
        colorbar=colorbar,
        colorbar_label=colorbar_label,
        xlabel=xlabel,
        ylabel=ylabel,
        xlim=xlim,
        ylim=ylim,
        geometry=geometry,
        elev=elev,
        azim=azim,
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


def _render_streamplot_pillow(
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
    streamlines = cell.get("streamlines") or []
    use_cmap = bool(cell.get("use_cmap", True))
    stream_col = str(cell.get("stream_color") or cs.get("accent", "#38bdf8"))
    vary_lw = bool(cell.get("vary_linewidth", False))
    base_lw = float(cell.get("linewidth", 1.6))
    arrowsize = float(cell.get("arrowsize", 1.0))
    alpha = max(0.1, min(1.0, float(cell.get("alpha", 0.94))))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    max_speed = max(1e-9, float(cell.get("max_speed", 1.0)))
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))

    def _draw_2d(fr: Field2DPillowFrame) -> None:
        if fr.pdraw is None:
            return
        x_span = max(1e-12, fr.x_max - fr.x_min)
        y_span = max(1e-12, fr.y_max - fr.y_min)
        head_len = max(5.0 * s, 7.2 * arrowsize * fr.fscale * s)
        head_w = head_len * 0.44

        for sl in streamlines:
            pts = sl.get("points") or []
            for k in range(len(pts) - 1):
                p0, p1 = pts[k], pts[k + 1]
                x0, y0 = fr.to_local_x(float(p0[0])), fr.to_local_y(float(p0[1]))
                x1, y1 = fr.to_local_x(float(p1[0])), fr.to_local_y(float(p1[1]))
                spd_m = 0.5 * (float(p0[2]) + float(p1[2]))
                cv_m = 0.5 * (float(p0[3]) + float(p1[3]))
                if use_cmap:
                    norm = max(0.0, min(1.0, (cv_m - vmin) / v_span))
                    col_hex = sample_field_colormap_hex(norm, fr.cmap_name)
                else:
                    col_hex = stream_col
                lw_px = (
                    max(1, int(round((0.75 + 2.6 * min(1.0, spd_m / max_speed)) * s)))
                    if vary_lw
                    else max(1, int(round(base_lw * s)))
                )
                fr.pdraw.line([(x0, y0), (x1, y1)], fill=fr.rgba(col_hex, alpha), width=lw_px)

            for arr in sl.get("arrows") or []:
                ax, ay, tx, ty, cv = float(arr[0]), float(arr[1]), float(arr[2]), float(arr[3]), float(arr[4])
                px = fr.to_local_x(ax)
                py = fr.to_local_y(ay)
                # Tangent in pixel space (y inverted)
                dx_px = (tx / x_span) * (fr.ax_w * s)
                dy_px = -(ty / y_span) * (fr.ax_h * s)
                dn = math.hypot(dx_px, dy_px)
                if dn < 1e-9:
                    continue
                ux, uy = dx_px / dn, dy_px / dn
                tip = (px + ux * head_len * 0.55, py + uy * head_len * 0.55)
                bx = tip[0] - ux * head_len
                by = tip[1] - uy * head_len
                hl = (bx - uy * head_w, by + ux * head_w)
                hr = (bx + uy * head_w, by - ux * head_w)
                if use_cmap:
                    norm = max(0.0, min(1.0, (cv - vmin) / v_span))
                    col_hex = sample_field_colormap_hex(norm, fr.cmap_name)
                else:
                    col_hex = stream_col
                fr.pdraw.polygon([tip, hl, hr], fill=fr.rgba(col_hex, min(1.0, alpha + 0.05)))

    def _draw_spherical(fr: Field2DPillowFrame, cx: float, cy: float, rad: float) -> None:
        if fr.pdraw is None:
            return
        x_span = max(1e-12, fr.x_max - fr.x_min)
        y_span = max(1e-12, fr.y_max - fr.y_min)
        head_len = max(4.5 * s, 6.8 * arrowsize * fr.fscale * s)
        head_w = head_len * 0.44
        eps = 0.014

        for sl in streamlines:
            pts = sl.get("points") or []
            for k in range(len(pts) - 1):
                p0, p1 = pts[k], pts[k + 1]
                x0, y0, z0 = project_sphere_point(
                    (float(p0[0]) - fr.x_min) / x_span, (float(p0[1]) - fr.y_min) / y_span, cx, cy, rad, fr.elev, fr.azim
                )
                x1, y1, z1 = project_sphere_point(
                    (float(p1[0]) - fr.x_min) / x_span, (float(p1[1]) - fr.y_min) / y_span, cx, cy, rad, fr.elev, fr.azim
                )
                if z0 < 0.0 or z1 < 0.0:
                    continue
                spd_m = 0.5 * (float(p0[2]) + float(p1[2]))
                cv_m = 0.5 * (float(p0[3]) + float(p1[3]))
                col_hex = sample_field_colormap_hex(max(0.0, min(1.0, (cv_m - vmin) / v_span)), fr.cmap_name) if use_cmap else stream_col
                lw_px = (
                    max(1, int(round((0.75 + 2.6 * min(1.0, spd_m / max_speed)) * s)))
                    if vary_lw
                    else max(1, int(round(base_lw * s)))
                )
                fr.pdraw.line([(x0, y0), (x1, y1)], fill=fr.rgba(col_hex, alpha), width=lw_px)

            for arr in sl.get("arrows") or []:
                ax, ay, tx, ty, cv = float(arr[0]), float(arr[1]), float(arr[2]), float(arr[3]), float(arr[4])
                un = (ax - fr.x_min) / x_span
                vn = (ay - fr.y_min) / y_span
                px, py, zc = project_sphere_point(un, vn, cx, cy, rad, fr.elev, fr.azim)
                if zc < 0.08:
                    continue
                px2, py2, _ = project_sphere_point(un + eps * tx, vn + eps * ty, cx, cy, rad, fr.elev, fr.azim)
                dx_px, dy_px = px2 - px, py2 - py
                dn = math.hypot(dx_px, dy_px)
                if dn < 1e-9:
                    continue
                ux, uy = dx_px / dn, dy_px / dn
                tip = (px + ux * head_len * 0.55, py + uy * head_len * 0.55)
                bx, by = tip[0] - ux * head_len, tip[1] - uy * head_len
                hl = (bx - uy * head_w, by + ux * head_w)
                hr = (bx + uy * head_w, by - ux * head_w)
                col_hex = sample_field_colormap_hex(max(0.0, min(1.0, (cv - vmin) / v_span)), fr.cmap_name) if use_cmap else stream_col
                fr.pdraw.polygon([tip, hl, hr], fill=fr.rgba(col_hex, min(1.0, alpha + 0.05)))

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
        draw_spherical=_draw_spherical,
    )


def _render_streamplot_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    streamlines = cell.get("streamlines") or []
    use_cmap = bool(cell.get("use_cmap", True))
    stream_col = str(cell.get("stream_color") or cs.get("accent", "#38bdf8"))
    vary_lw = bool(cell.get("vary_linewidth", False))
    base_lw = float(cell.get("linewidth", 1.6))
    arrowsize = float(cell.get("arrowsize", 1.0))
    alpha = max(0.1, min(1.0, float(cell.get("alpha", 0.94))))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    max_speed = max(1e-9, float(cell.get("max_speed", 1.0)))
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))

    def _draw_2d(fr: Field2DSvgFrame) -> list[str]:
        parts: list[str] = []
        x_span = max(1e-12, fr.x_max - fr.x_min)
        y_span = max(1e-12, fr.y_max - fr.y_min)
        head_len = max(5.0, 7.2 * arrowsize * fr.fscale)
        head_w = head_len * 0.44

        for sl in streamlines:
            pts = sl.get("points") or []
            for k in range(len(pts) - 1):
                p0, p1 = pts[k], pts[k + 1]
                x0, y0 = fr.to_svg_x(float(p0[0])), fr.to_svg_y(float(p0[1]))
                x1, y1 = fr.to_svg_x(float(p1[0])), fr.to_svg_y(float(p1[1]))
                spd_m = 0.5 * (float(p0[2]) + float(p1[2]))
                cv_m = 0.5 * (float(p0[3]) + float(p1[3]))
                if use_cmap:
                    norm = max(0.0, min(1.0, (cv_m - vmin) / v_span))
                    col_hex = sample_field_colormap_hex(norm, fr.cmap_name)
                else:
                    col_hex = html.escape(stream_col)
                lw_v = (0.75 + 2.6 * min(1.0, spd_m / max_speed)) if vary_lw else base_lw
                parts.append(
                    f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" '
                    f'stroke="{col_hex}" stroke-width="{lw_v:.2f}" stroke-opacity="{alpha:.2f}" stroke-linecap="round"/>'
                )

            for arr in sl.get("arrows") or []:
                ax, ay, tx, ty, cv = float(arr[0]), float(arr[1]), float(arr[2]), float(arr[3]), float(arr[4])
                px = fr.to_svg_x(ax)
                py = fr.to_svg_y(ay)
                dx_px = (tx / x_span) * fr.ax_w
                dy_px = -(ty / y_span) * fr.ax_h
                dn = math.hypot(dx_px, dy_px)
                if dn < 1e-9:
                    continue
                ux, uy = dx_px / dn, dy_px / dn
                tip_x = px + ux * head_len * 0.55
                tip_y = py + uy * head_len * 0.55
                bx = tip_x - ux * head_len
                by = tip_y - uy * head_len
                hl_x, hl_y = bx - uy * head_w, by + ux * head_w
                hr_x, hr_y = bx + uy * head_w, by - ux * head_w
                if use_cmap:
                    norm = max(0.0, min(1.0, (cv - vmin) / v_span))
                    col_hex = sample_field_colormap_hex(norm, fr.cmap_name)
                else:
                    col_hex = html.escape(stream_col)
                pts_s = f"{tip_x:.1f},{tip_y:.1f} {hl_x:.1f},{hl_y:.1f} {hr_x:.1f},{hr_y:.1f}"
                parts.append(f'<polygon points="{pts_s}" fill="{col_hex}" fill-opacity="{min(1.0, alpha + 0.05):.2f}"/>')
        return parts

    def _draw_spherical(fr: Field2DSvgFrame, cx: float, cy: float, rad: float) -> list[str]:
        parts: list[str] = []
        x_span = max(1e-12, fr.x_max - fr.x_min)
        y_span = max(1e-12, fr.y_max - fr.y_min)
        head_len = max(4.5, 6.8 * arrowsize * fr.fscale)
        head_w = head_len * 0.44
        eps = 0.014

        for sl in streamlines:
            pts = sl.get("points") or []
            for k in range(len(pts) - 1):
                p0, p1 = pts[k], pts[k + 1]
                x0, y0, z0 = project_sphere_point(
                    (float(p0[0]) - fr.x_min) / x_span, (float(p0[1]) - fr.y_min) / y_span, cx, cy, rad, fr.elev, fr.azim
                )
                x1, y1, z1 = project_sphere_point(
                    (float(p1[0]) - fr.x_min) / x_span, (float(p1[1]) - fr.y_min) / y_span, cx, cy, rad, fr.elev, fr.azim
                )
                if z0 < 0.0 or z1 < 0.0:
                    continue
                spd_m = 0.5 * (float(p0[2]) + float(p1[2]))
                cv_m = 0.5 * (float(p0[3]) + float(p1[3]))
                col_hex = sample_field_colormap_hex(max(0.0, min(1.0, (cv_m - vmin) / v_span)), fr.cmap_name) if use_cmap else html.escape(stream_col)
                lw_v = (0.75 + 2.6 * min(1.0, spd_m / max_speed)) if vary_lw else base_lw
                parts.append(
                    f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{x1:.1f}" y2="{y1:.1f}" '
                    f'stroke="{col_hex}" stroke-width="{lw_v:.2f}" stroke-opacity="{alpha:.2f}" stroke-linecap="round"/>'
                )

            for arr in sl.get("arrows") or []:
                ax, ay, tx, ty, cv = float(arr[0]), float(arr[1]), float(arr[2]), float(arr[3]), float(arr[4])
                un = (ax - fr.x_min) / x_span
                vn = (ay - fr.y_min) / y_span
                px, py, zc = project_sphere_point(un, vn, cx, cy, rad, fr.elev, fr.azim)
                if zc < 0.08:
                    continue
                px2, py2, _ = project_sphere_point(un + eps * tx, vn + eps * ty, cx, cy, rad, fr.elev, fr.azim)
                dx_px, dy_px = px2 - px, py2 - py
                dn = math.hypot(dx_px, dy_px)
                if dn < 1e-9:
                    continue
                ux, uy = dx_px / dn, dy_px / dn
                tip_x, tip_y = px + ux * head_len * 0.55, py + uy * head_len * 0.55
                bx, by = tip_x - ux * head_len, tip_y - uy * head_len
                hl_x, hl_y = bx - uy * head_w, by + ux * head_w
                hr_x, hr_y = bx + uy * head_w, by - ux * head_w
                col_hex = sample_field_colormap_hex(max(0.0, min(1.0, (cv - vmin) / v_span)), fr.cmap_name) if use_cmap else html.escape(stream_col)
                pts_s = f"{tip_x:.1f},{tip_y:.1f} {hl_x:.1f},{hl_y:.1f} {hr_x:.1f},{hr_y:.1f}"
                parts.append(f'<polygon points="{pts_s}" fill="{col_hex}" fill-opacity="{min(1.0, alpha + 0.05):.2f}"/>')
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
        cbar_prefix="stream",
        draw_2d=_draw_2d,
        draw_3d=lambda _fr: [],
        draw_spherical=_draw_spherical,
    )


def _render_streamplot_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(helpers.get("ansi", False))
    reset = "\x1b[0m" if ansi else ""
    streamlines = cell.get("streamlines") or []
    use_cmap = bool(cell.get("use_cmap", True))
    cmap_name = str(cell.get("cmap", "viridis"))
    stream_col = str(cell.get("stream_color") or "#38bdf8")
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_min, x_max = float(xd[0]), float(xd[1])
    y_min, y_max = float(yd[0]), float(yd[1])
    x_span = max(1e-12, x_max - x_min)
    y_span = max(1e-12, y_max - y_min)

    title = str(cell.get("label") or "Streamplot")
    lines: list[str] = [title[:inner_w]]
    grid_h = max(4, min(inner_h - 2, 12))
    grid_w = max(8, inner_w)

    canvas_grid: dict[tuple[int, int], tuple[str, float]] = {}
    for sl in streamlines:
        pts = sl.get("points") or []
        for k in range(len(pts) - 1):
            p0, p1 = pts[k], pts[k + 1]
            dx = float(p1[0]) - float(p0[0])
            dy = float(p1[1]) - float(p0[1])
            ang = math.atan2(dy, dx)
            octant = int(round(ang / (math.pi / 4.0))) % 8
            glyph = _TUI_ARROWS[octant]
            col_i = max(0, min(grid_w - 1, int(round(((float(p0[0]) - x_min) / x_span) * (grid_w - 1)))))
            row_i = max(0, min(grid_h - 1, int(round((1.0 - (float(p0[1]) - y_min) / y_span) * (grid_h - 1)))))
            canvas_grid[(row_i, col_i)] = (glyph, float(p0[3]))

    for r in range(grid_h):
        row_chars: list[str] = []
        for c_idx in range(grid_w):
            item = canvas_grid.get((r, c_idx))
            if item is None:
                row_chars.append(" ")
            else:
                glyph, cv = item
                if ansi:
                    if use_cmap:
                        norm = max(0.0, min(1.0, (cv - vmin) / v_span))
                        rr, gg, bb = sample_field_colormap_rgb(norm, cmap_name)
                    else:
                        rr, gg, bb = hex_to_rgb(stream_col)
                    row_chars.append(f"{ansi_rgb_fg(rr, gg, bb)}{glyph}{reset}")
                else:
                    row_chars.append(glyph)
        lines.append("".join(row_chars))

    footer = f"streamplot {len(streamlines)} lines | [{format_tick_number(vmin)}..{format_tick_number(vmax)}]"
    lines.append(footer[:inner_w])
    return lines


register_chart_renderers(
    "streamplot",
    pillow=_render_streamplot_pillow,
    svg=_render_streamplot_svg,
    tui=_render_streamplot_tui,
)
