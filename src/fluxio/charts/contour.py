"""Level-3 `Contour(Field2D)` visualization: isolines (`contour`) & filled contour bands (`contourf`)."""

from __future__ import annotations

import html
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

from PIL import Image, ImageDraw

from .base import register_chart_renderers
from ..theme import hex_to_rgb, resolve_cell_style, resolve_theme
from ._common import DynamicSourceBuffer, mix_hex
from ._field2d_render import (
    Field2DPillowFrame,
    Field2DSvgFrame,
    project_sphere_point,
    render_field2d_halfblock_tui,
    render_field2d_pillow_scaffold,
    render_field2d_svg_scaffold,
)
from .families import (
    Field2D,
    format_tick_number,
    sample_field_colormap_hex,
    sample_field_colormap_rgb,
)


def _is_finite_real(v: Any) -> bool:
    if isinstance(v, bool) or v is None:
        return False
    if isinstance(v, complex):
        return math.isfinite(v.real) and math.isfinite(v.imag)
    try:
        return math.isfinite(float(v))
    except (TypeError, ValueError):
        return False


def _to_real_scalar(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, complex):
        if not (math.isfinite(v.real) and math.isfinite(v.imag)):
            return None
        return abs(v)
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _normalize_contour_input(
    z: Any,
    x: Sequence[float] | None = None,
    y: Sequence[float] | None = None,
) -> tuple[list[float], list[float], list[list[float | None]], float, float]:
    """Normalize `fx.Matrix`, 2D list, or NumPy array into `(xs, ys, values, vmin, vmax)`."""
    raw_rows: list[list[Any]]
    # Native fx.Matrix support (zero-import duck-type check)
    if hasattr(z, "_flat") and hasattr(z, "nrows") and hasattr(z, "ncols"):
        nr = int(z.nrows)
        nc = int(z.ncols)
        flat = z._flat
        raw_rows = [list(flat[r * nc : (r + 1) * nc]) for r in range(nr)]
    elif hasattr(z, "tolist") and callable(z.tolist):
        lst = z.tolist()
        if not isinstance(lst, list) or not lst or not isinstance(lst[0], (list, tuple)):
            raise ValueError("Contour `z` must be a 2D array or fx.Matrix with at least 2x2 elements.")
        raw_rows = [list(r) for r in lst]
    elif isinstance(z, Sequence) and not isinstance(z, (str, bytes)):
        if not z or not isinstance(z[0], Sequence) or isinstance(z[0], (str, bytes)):
            raise ValueError("Contour `z` must be a 2D sequence or fx.Matrix with at least 2x2 elements.")
        raw_rows = [list(r) for r in z]
    else:
        raise ValueError(
            "Contour `z` must be a 2D sequence, NumPy ndarray, or fx.Matrix with at least 2x2 elements."
        )

    nrows = len(raw_rows)
    ncols = len(raw_rows[0]) if nrows > 0 else 0
    if nrows < 2 or ncols < 2:
        raise ValueError(f"Contour requires at least a 2x2 grid, got {nrows}x{ncols}.")
    for r_idx, row in enumerate(raw_rows):
        if len(row) != ncols:
            raise ValueError(
                f"Contour `z` must be rectangular: row 0 has {ncols} cols, row {r_idx} has {len(row)}."
            )

    values: list[list[float | None]] = []
    z_min = math.inf
    z_max = -math.inf
    for row in raw_rows:
        out_row: list[float | None] = []
        for item in row:
            val = _to_real_scalar(item)
            out_row.append(val)
            if val is not None:
                if val < z_min:
                    z_min = val
                if val > z_max:
                    z_max = val
        values.append(out_row)

    if not math.isfinite(z_min) or not math.isfinite(z_max):
        z_min, z_max = 0.0, 1.0
    elif z_max <= z_min:
        z_max = z_min + 1.0

    if x is not None:
        xs = [float(v) for v in (x.tolist() if hasattr(x, "tolist") else x)]
        if len(xs) != ncols:
            raise ValueError(f"Contour `x` length ({len(xs)}) must match `z` ncols ({ncols}).")
    else:
        xs = [float(j) for j in range(ncols)]

    if y is not None:
        ys = [float(v) for v in (y.tolist() if hasattr(y, "tolist") else y)]
        if len(ys) != nrows:
            raise ValueError(f"Contour `y` length ({len(ys)}) must match `z` nrows ({nrows}).")
    else:
        ys = [float(i) for i in range(nrows)]

    return xs, ys, values, z_min, z_max


def _compute_contour_levels(
    vmin: float,
    vmax: float,
    levels: int | Sequence[float],
    fill: bool,
) -> list[float]:
    if isinstance(levels, int) and not isinstance(levels, bool):
        n = max(2, min(40, int(levels)))
        span = max(1e-12, vmax - vmin)
        if fill:
            # n filled bands -> n + 1 boundary levels spanning [vmin, vmax]
            return [round(vmin + span * k / n, 6) for k in range(n + 1)]
        # n interior isolines inside (vmin, vmax)
        return [round(vmin + span * (k + 1) / (n + 1), 6) for k in range(n)]

    raw = sorted({float(v) for v in levels if _is_finite_real(v)})
    if len(raw) < 1:
        raise ValueError("Contour `levels` sequence must contain at least one finite value.")
    return raw


def _stitch_contour_segments(
    segments: list[tuple[tuple[float, float], tuple[float, float]]],
    eps: float = 1e-6,
) -> list[list[list[float]]]:
    """Stitch unordered 2D line segments into continuous polylines / closed loops."""
    if not segments:
        return []

    inv_eps = 1.0 / max(1e-12, eps)

    def _key(pt: tuple[float, float]) -> tuple[int, int]:
        return (int(round(pt[0] * inv_eps)), int(round(pt[1] * inv_eps)))

    adj: dict[tuple[int, int], list[int]] = {}
    for idx, (p0, p1) in enumerate(segments):
        k0 = _key(p0)
        k1 = _key(p1)
        if k0 == k1:
            continue
        adj.setdefault(k0, []).append(idx)
        adj.setdefault(k1, []).append(idx)

    used = [False] * len(segments)
    paths: list[list[list[float]]] = []

    def _pop_next(k: tuple[int, int]) -> int | None:
        lst = adj.get(k)
        if not lst:
            return None
        while lst:
            cand = lst.pop()
            if not used[cand]:
                return cand
        return None

    for idx, (p0, p1) in enumerate(segments):
        if used[idx]:
            continue
        k0 = _key(p0)
        k1 = _key(p1)
        if k0 == k1:
            used[idx] = True
            continue
        used[idx] = True
        chain: list[tuple[float, float]] = [p0, p1]

        # Extend forward
        while True:
            tail_k = _key(chain[-1])
            nxt = _pop_next(tail_k)
            if nxt is None:
                break
            used[nxt] = True
            a, b = segments[nxt]
            if _key(a) == tail_k:
                chain.append(b)
            else:
                chain.append(a)
            if _key(chain[-1]) == _key(chain[0]):
                break

        # Extend backward (for open chains)
        if _key(chain[-1]) != _key(chain[0]):
            rev_prefix: list[tuple[float, float]] = []
            head_k = _key(chain[0])
            while True:
                prv = _pop_next(head_k)
                if prv is None:
                    break
                used[prv] = True
                a, b = segments[prv]
                if _key(b) == head_k:
                    rev_prefix.append(a)
                    head_k = _key(a)
                else:
                    rev_prefix.append(b)
                    head_k = _key(b)
                if head_k == _key(chain[-1]):
                    break
            if rev_prefix:
                rev_prefix.reverse()
                chain = rev_prefix + chain

        paths.append([[round(pt[0], 5), round(pt[1], 5)] for pt in chain])

    return paths


def _marching_squares_level(
    xs: list[float],
    ys: list[float],
    values: list[list[float | None]],
    level: float,
) -> list[list[list[float]]]:
    """Extract stitched isoline polylines for a single scalar `level` via Marching Squares."""
    nrows = len(ys)
    ncols = len(xs)
    segments: list[tuple[tuple[float, float], tuple[float, float]]] = []

    def _interp(p0: tuple[float, float], v0: float, p1: tuple[float, float], v1: float) -> tuple[float, float]:
        dv = v1 - v0
        if abs(dv) < 1e-12:
            t = 0.5
        else:
            t = max(0.0, min(1.0, (level - v0) / dv))
        return (p0[0] + t * (p1[0] - p0[0]), p0[1] + t * (p1[1] - p0[1]))

    # Standard 16-case Marching Squares edge table (edges: 0=bottom, 1=right, 2=top, 3=left)
    _EDGE_PAIRS: dict[int, tuple[tuple[int, int], ...]] = {
        1: ((3, 0),),
        2: ((0, 1),),
        3: ((3, 1),),
        4: ((1, 2),),
        6: ((0, 2),),
        7: ((3, 2),),
        8: ((2, 3),),
        9: ((2, 0),),
        11: ((2, 1),),
        12: ((1, 3),),
        13: ((1, 0),),
        14: ((0, 3),),
    }

    for i in range(nrows - 1):
        y0, y1 = ys[i], ys[i + 1]
        row0 = values[i]
        row1 = values[i + 1]
        for j in range(ncols - 1):
            v00 = row0[j]
            v10 = row0[j + 1]
            v11 = row1[j + 1]
            v01 = row1[j]
            if v00 is None or v10 is None or v11 is None or v01 is None:
                continue
            code = (
                (1 if v00 >= level else 0)
                | (2 if v10 >= level else 0)
                | (4 if v11 >= level else 0)
                | (8 if v01 >= level else 0)
            )
            if code == 0 or code == 15:
                continue

            x0, x1 = xs[j], xs[j + 1]
            p00 = (x0, y0)
            p10 = (x1, y0)
            p11 = (x1, y1)
            p01 = (x0, y1)

            def _edge_pt(e: int) -> tuple[float, float]:
                if e == 0:
                    return _interp(p00, v00, p10, v10)
                if e == 1:
                    return _interp(p10, v10, p11, v11)
                if e == 2:
                    return _interp(p11, v11, p01, v01)
                return _interp(p01, v01, p00, v00)

            if code == 5:
                vc = 0.25 * (v00 + v10 + v11 + v01)
                pairs = ((3, 2), (0, 1)) if vc >= level else ((3, 0), (1, 2))
            elif code == 10:
                vc = 0.25 * (v00 + v10 + v11 + v01)
                pairs = ((0, 3), (2, 1)) if vc >= level else ((0, 1), (2, 3))
            else:
                pairs = _EDGE_PAIRS[code]

            for e_a, e_b in pairs:
                segments.append((_edge_pt(e_a), _edge_pt(e_b)))

    x_span = max(1e-9, abs(xs[-1] - xs[0]))
    y_span = max(1e-9, abs(ys[-1] - ys[0]))
    eps = 1e-4 * min(x_span / max(1, ncols - 1), y_span / max(1, nrows - 1))
    return _stitch_contour_segments(segments, eps=eps)


def _pick_label_anchor(
    paths: list[list[list[float]]],
    x_span: float,
    y_span: float,
    idx_bias: int,
) -> list[float] | None:
    """Pick a clean `[lx, ly, angle_deg]` anchor along the longest polyline for `clabel=True`."""
    if not paths:
        return None
    best_path = max(paths, key=len)
    if len(best_path) < 3:
        return None
    # Stagger anchor fraction slightly per level index to reduce label collisions
    frac = 0.32 + 0.36 * ((idx_bias * 0.37) % 1.0)
    mid = max(1, min(len(best_path) - 2, int(round(frac * (len(best_path) - 1)))))
    p_prev = best_path[mid - 1]
    p_mid = best_path[mid]
    p_next = best_path[mid + 1]
    dx = (p_next[0] - p_prev[0]) / max(1e-9, x_span)
    dy = (p_next[1] - p_prev[1]) / max(1e-9, y_span)
    angle = math.degrees(math.atan2(-dy, dx))
    if angle > 90.0:
        angle -= 180.0
    elif angle < -90.0:
        angle += 180.0
    return [round(p_mid[0], 5), round(p_mid[1], 5), round(angle, 2)]


def _clip_poly_halfspace(
    poly: list[tuple[float, float, float]],
    threshold: float,
    keep_gte: bool,
) -> list[tuple[float, float, float]]:
    """Sutherland-Hodgman clip of a 2D polygon with scalar vertex values `(x, y, v)`."""
    if not poly:
        return []
    out: list[tuple[float, float, float]] = []
    n = len(poly)
    for idx in range(n):
        a = poly[idx]
        b = poly[(idx + 1) % n]
        a_in = (a[2] >= threshold) if keep_gte else (a[2] <= threshold)
        b_in = (b[2] >= threshold) if keep_gte else (b[2] <= threshold)
        if a_in:
            out.append(a)
        if a_in != b_in:
            dv = b[2] - a[2]
            t = 0.5 if abs(dv) < 1e-12 else max(0.0, min(1.0, (threshold - a[2]) / dv))
            out.append((a[0] + t * (b[0] - a[0]), a[1] + t * (b[1] - a[1]), threshold))
    return out


def _iter_filled_band_polygons(
    xs: list[float],
    ys: list[float],
    values: list[list[float | None]],
    levels: list[float],
) -> Iterator[tuple[int, list[tuple[float, float]]]]:
    """Yield `(band_idx, [(x, y), ...])` convex polygons for all filled contour bands."""
    n_bands = len(levels) - 1
    if n_bands < 1:
        return
    nrows = len(ys)
    ncols = len(xs)
    for i in range(nrows - 1):
        y0, y1 = ys[i], ys[i + 1]
        yc = 0.5 * (y0 + y1)
        row0 = values[i]
        row1 = values[i + 1]
        for j in range(ncols - 1):
            v00 = row0[j]
            v10 = row0[j + 1]
            v11 = row1[j + 1]
            v01 = row1[j]
            if v00 is None or v10 is None or v11 is None or v01 is None:
                continue
            x0, x1 = xs[j], xs[j + 1]
            xc = 0.5 * (x0 + x1)
            vc = 0.25 * (v00 + v10 + v11 + v01)
            p00 = (x0, y0, v00)
            p10 = (x1, y0, v10)
            p11 = (x1, y1, v11)
            p01 = (x0, y1, v01)
            pc = (xc, yc, vc)
            tris = (
                (p00, p10, pc),
                (p10, p11, pc),
                (p11, p01, pc),
                (p01, p00, pc),
            )
            for tri in tris:
                t_min = min(tri[0][2], tri[1][2], tri[2][2])
                t_max = max(tri[0][2], tri[1][2], tri[2][2])
                for b_idx in range(n_bands):
                    lo = levels[b_idx]
                    hi = levels[b_idx + 1]
                    if t_max < lo or t_min > hi:
                        continue
                    poly = _clip_poly_halfspace(list(tri), lo, keep_gte=True)
                    if len(poly) >= 3:
                        poly = _clip_poly_halfspace(poly, hi, keep_gte=False)
                    if len(poly) >= 3:
                        yield b_idx, [(p[0], p[1]) for p in poly]


def _iter_filled_band_polygons_3d(
    xs: list[float],
    ys: list[float],
    values: list[list[float | None]],
    levels: list[float],
) -> Iterator[tuple[int, list[tuple[float, float, float]]]]:
    """Yield `(band_idx, [(x, y, z_val), ...])` 3D draped polygons for `view='3d'`."""
    n_bands = len(levels) - 1
    if n_bands < 1:
        return
    nrows = len(ys)
    ncols = len(xs)
    for i in range(nrows - 1):
        y0, y1 = ys[i], ys[i + 1]
        yc = 0.5 * (y0 + y1)
        row0 = values[i]
        row1 = values[i + 1]
        for j in range(ncols - 1):
            v00 = row0[j]
            v10 = row0[j + 1]
            v11 = row1[j + 1]
            v01 = row1[j]
            if v00 is None or v10 is None or v11 is None or v01 is None:
                continue
            x0, x1 = xs[j], xs[j + 1]
            xc = 0.5 * (x0 + x1)
            vc = 0.25 * (v00 + v10 + v11 + v01)
            p00 = (x0, y0, v00)
            p10 = (x1, y0, v10)
            p11 = (x1, y1, v11)
            p01 = (x0, y1, v01)
            pc = (xc, yc, vc)
            for tri in ((p00, p10, pc), (p10, p11, pc), (p11, p01, pc), (p01, p00, pc)):
                t_min = min(tri[0][2], tri[1][2], tri[2][2])
                t_max = max(tri[0][2], tri[1][2], tri[2][2])
                for b_idx in range(n_bands):
                    lo = levels[b_idx]
                    hi = levels[b_idx + 1]
                    if t_max < lo or t_min > hi:
                        continue
                    poly = _clip_poly_halfspace(list(tri), lo, keep_gte=True)
                    if len(poly) >= 3:
                        poly = _clip_poly_halfspace(poly, hi, keep_gte=False)
                    if len(poly) >= 3:
                        yield b_idx, poly


class Contour(Field2D):
    """2D scalar field isoline (`contour`) and filled contour band (`contourf`) visualization.

    Accepts `fx.Matrix` (real or complex magnitude), 2D Python lists, NumPy arrays, or
    dynamic `lambda t:` / generator sources.
    """

    def __init__(
        self,
        z: Any,
        *,
        x: Sequence[float] | None = None,
        y: Sequence[float] | None = None,
        levels: int | Sequence[float] = 10,
        fill: bool = False,
        lines: bool | None = None,
        clabel: bool = False,
        cmap: str = "viridis",
        line_color: str | None = None,
        linewidth: float = 1.6,
        alpha: float = 0.92,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool = True,
        colorbar_label: str = "",
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "",
        xlim: tuple[float, float] | None = None,
        ylim: tuple[float, float] | None = None,
        view: str = "2d",
        geometry: str = "planar",
        elev: float = 34.0,
        azim: float = -52.0,
        zscale: float = 1.0,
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
        if getattr(z, "kind", None) == "tex" and hasattr(z, "fn2d_definitions"):
            f2s = z.fn2d_definitions
            if not f2s:
                raise ValueError("Cannot build a Contour from a Tex visual without a 2D function definition (e.g. 'f(x, y) = \\sin(x)\\cos(y)').")
            _, (_, _, _, f2_cb) = next(iter(f2s.items()))
            x0, x1 = (float(xlim[0]), float(xlim[1])) if (xlim and len(xlim) >= 2) else (-math.pi, math.pi)
            y0, y1 = (float(ylim[0]), float(ylim[1])) if (ylim and len(ylim) >= 2) else (-math.pi, math.pi)
            ng = 40
            xs_g = [x0 + (x1 - x0) * i / (ng - 1) for i in range(ng)]
            ys_g = [y0 + (y1 - y0) * j / (ng - 1) for j in range(ng)]
            z = [[float(f2_cb(xv, yv)) for xv in xs_g] for yv in ys_g]
            x = xs_g
            y = ys_g
        is_sph = str(geometry).strip().lower() == "spherical"
        eff_view = "3d" if is_sph else str(view).strip().lower()
        super().__init__(
            title=title or card_title,
            theme=theme,
            size=size,
            fps=fps,
            allow_3d=True,
            view=eff_view,
            geometry=geometry,
            elev=22.0 if (is_sph and elev == 34.0) else elev,
            azim=-20.0 if (is_sph and azim == -52.0) else azim,
            zscale=zscale,
            cmap=cmap,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel=zlabel,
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
        self._levels_arg = levels
        self.fill = bool(fill)
        self.lines = (not self.fill) if lines is None else bool(lines)
        self.clabel = bool(clabel)
        self.line_color = line_color
        self.linewidth = max(0.5, float(linewidth))
        self.alpha = max(0.1, min(1.0, float(alpha)))
        self.vmin = float(vmin) if vmin is not None else None
        self.vmax = float(vmax) if vmax is not None else None
        self._source = DynamicSourceBuffer()
        self._static_data: Any = None
        if callable(z):
            self._source.bind_callable(z)
        elif isinstance(z, Iterator):
            self._source.bind_iterator(z)
        else:
            self._static_data = z
            _normalize_contour_input(z, x=x, y=y)

    @property
    def is_dynamic(self) -> bool:
        return self._source.is_active

    def reset_cursor(self) -> None:
        self._source.reset()

    def _evaluate_grid(
        self,
        t: float = 0.0,
        step_index: int | None = 0,
    ) -> dict[str, Any]:
        raw = self._source.evaluate(t, step_index) if self._source.is_active else self._static_data
        xs, ys, values, auto_min, auto_max = _normalize_contour_input(raw, x=self._x_arg, y=self._y_arg)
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

        x_span = max(1e-9, abs(xs[-1] - xs[0]))
        y_span = max(1e-9, abs(ys[-1] - ys[0]))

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
            paths = _marching_squares_level(xs, ys, values, lv) if need_isolines else []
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

        return {
            "nrows": len(ys),
            "ncols": len(xs),
            "x": xs,
            "y": ys,
            "values": values,
            "x_domain": [xs[0], xs[-1]],
            "y_domain": [ys[0], ys[-1]],
            "vmin": z_min,
            "vmax": z_max,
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
        ev = self._evaluate_grid(t, step_index)
        frames: list[dict[str, Any]] | None = None
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, int(round(bake_duration * fps)))
            frames = [
                self._evaluate_grid(t=i / fps, step_index=i)
                for i in range(n_frames)
            ]
        eff_theme = (
            dict(theme_dict)
            if theme_dict is not None
            else resolve_theme(str(getattr(self, "theme", "dark")))
        )
        resolved = resolve_cell_style(eff_theme, self._style_overrides, self.color)
        base = self.to_field2d_base_dict(theme_dict=eff_theme, resolved_style=resolved)
        base.update(
            {
                "kind": "contour",
                "resolved_style": resolved,
                "view": "3d" if self.geometry == "spherical" else self.view,
                "fill": self.fill,
                "lines": self.lines,
                "clabel": self.clabel,
                "linewidth": self.linewidth,
                "alpha": self.alpha,
                "nrows": ev["nrows"],
                "ncols": ev["ncols"],
                "x": ev["x"],
                "y": ev["y"],
                "values": ev["values"],
                "x_domain": ev["x_domain"],
                "y_domain": ev["y_domain"],
                "vmin": ev["vmin"],
                "vmax": ev["vmax"],
                "levels": ev["levels"],
                "band_colors": ev["band_colors"],
                "isolines": ev["isolines"],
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
        ev = self._evaluate_grid(t, step_index)
        return {
            "id": self.id,
            "kind": "contour",
            **ev,
        }


def contour(
    z: Any,
    *,
    x: Sequence[float] | None = None,
    y: Sequence[float] | None = None,
    levels: int | Sequence[float] = 10,
    fill: bool = False,
    lines: bool | None = None,
    clabel: bool = False,
    cmap: str = "viridis",
    line_color: str | None = None,
    linewidth: float = 1.6,
    alpha: float = 0.92,
    vmin: float | None = None,
    vmax: float | None = None,
    colorbar: bool = True,
    colorbar_label: str = "",
    xlabel: str = "",
    ylabel: str = "",
    zlabel: str = "",
    xlim: tuple[float, float] | None = None,
    ylim: tuple[float, float] | None = None,
    view: str = "2d",
    geometry: str = "planar",
    elev: float = 34.0,
    azim: float = -52.0,
    zscale: float = 1.0,
    show_grid: bool = True,
    card_title: str = "",
    card_subtitle: str = "",
    title: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (720, 440),
    fps: int = 20,
    no_bg: bool = False,
    frameless: bool = False,
) -> Contour:
    """Create a standalone 2D or 3D (`view='3d'`) `Contour` isoline chart."""
    return Contour(
        z,
        x=x,
        y=y,
        levels=levels,
        fill=fill,
        lines=lines,
        clabel=clabel,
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
        zlabel=zlabel,
        xlim=xlim,
        ylim=ylim,
        view=view,
        geometry=geometry,
        elev=elev,
        azim=azim,
        zscale=zscale,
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


def contourf(
    z: Any,
    *,
    x: Sequence[float] | None = None,
    y: Sequence[float] | None = None,
    levels: int | Sequence[float] = 10,
    lines: bool = False,
    clabel: bool = False,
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
    zlabel: str = "",
    xlim: tuple[float, float] | None = None,
    ylim: tuple[float, float] | None = None,
    view: str = "2d",
    geometry: str = "planar",
    elev: float = 34.0,
    azim: float = -52.0,
    zscale: float = 1.0,
    show_grid: bool = True,
    card_title: str = "",
    card_subtitle: str = "",
    title: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (720, 440),
    fps: int = 20,
    no_bg: bool = False,
    frameless: bool = False,
) -> Contour:
    """Create a standalone filled 2D or 3D (`view='3d'`) contour band chart (`Contour(..., fill=True)`)."""
    return Contour(
        z,
        x=x,
        y=y,
        levels=levels,
        fill=True,
        lines=lines,
        clabel=clabel,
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
        zlabel=zlabel,
        xlim=xlim,
        ylim=ylim,
        view=view,
        geometry=geometry,
        elev=elev,
        azim=azim,
        zscale=zscale,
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


def _draw_contour_spherical_pillow(
    fr: Field2DPillowFrame,
    cx: float,
    cy: float,
    rad: float,
    xs: list[float],
    ys: list[float],
    values: list[list[float | None]],
    levels: list[float],
    band_colors: list[str],
    isolines: list[dict[str, Any]],
    fill_on: bool,
    lines_on: bool,
    clabel_on: bool,
    lw: int,
    alpha: float,
    cs: Mapping[str, Any],
    s: float,
    load_font: Any,
) -> None:
    if fr.pdraw is None:
        return
    x_span = max(1e-12, fr.x_max - fr.x_min)
    y_span = max(1e-12, fr.y_max - fr.y_min)

    def _proj_xy(xv: float, yv: float) -> tuple[float, float, float]:
        un = (xv - fr.x_min) / x_span
        vn = (yv - fr.y_min) / y_span
        return project_sphere_point(un, vn, cx, cy, rad, fr.elev, fr.azim)

    if fill_on and len(levels) >= 2 and len(xs) >= 2 and len(ys) >= 2:
        for b_idx, poly in _iter_filled_band_polygons(xs, ys, values, levels):
            if b_idx >= len(band_colors):
                continue
            p3 = [_proj_xy(px, py) for px, py in poly]
            if max(pt[2] for pt in p3) <= 0.0 or min(pt[2] for pt in p3) < -0.12:
                continue
            pts = [(pt[0], pt[1]) for pt in p3]
            col = fr.rgba(band_colors[b_idx], alpha)
            fr.pdraw.polygon(pts, fill=col, outline=col)

    if lines_on or not fill_on:
        line_alpha = 0.72 if fill_on else 0.95
        for iso in isolines:
            col_hex = str(iso.get("color", "#38bdf8"))
            col = fr.rgba(col_hex, line_alpha)
            for path in iso.get("paths") or []:
                seg: list[tuple[float, float]] = []
                for pt in path:
                    px, py, zc = _proj_xy(float(pt[0]), float(pt[1]))
                    if zc >= 0.0:
                        seg.append((px, py))
                    else:
                        if len(seg) >= 2:
                            fr.pdraw.line(seg, fill=col, width=lw, joint="curve")
                        seg = []
                if len(seg) >= 2:
                    fr.pdraw.line(seg, fill=col, width=lw, joint="curve")

    if clabel_on:
        f_lbl = load_font(max(8, int(round(9.5 * fr.fscale * s))), bold=True, mono=fr.is_mono)
        bg_hex = "#0b1120" if cs.get("text", "#f8fafc") in ("#f8fafc", "#ffffff", "#e2e8f0") else "#f8fafc"
        if fr.is_rev:
            bg_hex = str(cs.get("accent", "#0f172a"))
        for iso in isolines:
            anchor = iso.get("label_pos")
            if not anchor or len(anchor) < 2:
                continue
            px, py, zc = _proj_xy(float(anchor[0]), float(anchor[1]))
            if zc < 0.22:
                continue
            txt = str(iso.get("label", ""))
            tb = fr.pdraw.textbbox((0, 0), txt, font=f_lbl)
            tw = tb[2] - tb[0]
            th = tb[3] - tb[1]
            pad_x, pad_y = 3.5 * s, 1.8 * s
            fr.pdraw.rounded_rectangle(
                [px - tw / 2 - pad_x, py - th / 2 - pad_y, px + tw / 2 + pad_x, py + th / 2 + pad_y],
                radius=3.0 * s,
                fill=fr.rgba(bg_hex, 0.86),
            )
            fr.pdraw.text((px, py), txt, fill=fr.rgba(str(iso.get("color", "#f8fafc")), 0.98), font=f_lbl, anchor="mm")


def _draw_contour_spherical_svg(
    fr: Field2DSvgFrame,
    cx: float,
    cy: float,
    rad: float,
    xs: list[float],
    ys: list[float],
    values: list[list[float | None]],
    levels: list[float],
    band_colors: list[str],
    isolines: list[dict[str, Any]],
    fill_on: bool,
    lines_on: bool,
    clabel_on: bool,
    lw: float,
    alpha: float,
    cs: Mapping[str, Any],
) -> list[str]:
    parts: list[str] = []
    x_span = max(1e-12, fr.x_max - fr.x_min)
    y_span = max(1e-12, fr.y_max - fr.y_min)

    def _proj_xy(xv: float, yv: float) -> tuple[float, float, float]:
        return project_sphere_point((xv - fr.x_min) / x_span, (yv - fr.y_min) / y_span, cx, cy, rad, fr.elev, fr.azim)

    if fill_on and len(levels) >= 2 and len(xs) >= 2 and len(ys) >= 2:
        for b_idx, poly in _iter_filled_band_polygons(xs, ys, values, levels):
            if b_idx >= len(band_colors):
                continue
            p3 = [_proj_xy(px, py) for px, py in poly]
            if max(pt[2] for pt in p3) <= 0.0 or min(pt[2] for pt in p3) < -0.12:
                continue
            pts_str = " ".join(f"{pt[0]:.1f},{pt[1]:.1f}" for pt in p3)
            col = band_colors[b_idx]
            parts.append(
                f'<polygon points="{pts_str}" fill="{col}" fill-opacity="{alpha:.2f}" '
                f'stroke="{col}" stroke-width="0.6" stroke-opacity="{alpha:.2f}"/>'
            )

    if lines_on or not fill_on:
        line_op = 0.72 if fill_on else 0.95
        for iso in isolines:
            col = html.escape(str(iso.get("color", "#38bdf8")))
            for path in iso.get("paths") or []:
                seg: list[str] = []
                for pt in path:
                    px, py, zc = _proj_xy(float(pt[0]), float(pt[1]))
                    if zc >= 0.0:
                        seg.append(f"{px:.1f},{py:.1f}")
                    else:
                        if len(seg) >= 2:
                            parts.append(
                                f'<polyline points="{" ".join(seg)}" fill="none" stroke="{col}" '
                                f'stroke-width="{lw:.2f}" stroke-opacity="{line_op:.2f}" stroke-linecap="round"/>'
                            )
                        seg = []
                if len(seg) >= 2:
                    parts.append(
                        f'<polyline points="{" ".join(seg)}" fill="none" stroke="{col}" '
                        f'stroke-width="{lw:.2f}" stroke-opacity="{line_op:.2f}" stroke-linecap="round"/>'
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
            px, py, zc = _proj_xy(float(anchor[0]), float(anchor[1]))
            if zc < 0.22:
                continue
            txt = html.escape(str(iso.get("label", "")))
            tw = max(14.0, len(txt) * fs * 0.62)
            th = fs + 4.0
            lcol = html.escape(str(iso.get("color", "#f8fafc")))
            parts.append(
                f'<rect x="{px - tw / 2 - 3:.1f}" y="{py - th / 2:.1f}" '
                f'width="{tw + 6:.1f}" height="{th:.1f}" rx="3" fill="{bg_hex}" fill-opacity="0.86"/>'
            )
            parts.append(
                f'<text x="{px:.1f}" y="{py + fs * 0.35:.1f}" fill="{lcol}" '
                f'font-size="{fs:.1f}" font-weight="700" text-anchor="middle">{txt}</text>'
            )
    return parts


def _render_contour_pillow(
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
    values = cell.get("values") or []
    levels = [float(v) for v in (cell.get("levels") or [])]
    band_colors = list(cell.get("band_colors") or [])
    isolines = list(cell.get("isolines") or [])
    fill_on = bool(cell.get("fill", False))
    lines_on = bool(cell.get("lines", not fill_on))
    clabel_on = bool(cell.get("clabel", False))
    lw = max(1, int(round(float(cell.get("linewidth", 1.6)) * s)))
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
        if fill_on and len(levels) >= 2 and len(xs) >= 2 and len(ys) >= 2:
            for b_idx, poly in _iter_filled_band_polygons(xs, ys, values, levels):
                if b_idx >= len(band_colors):
                    continue
                pts = [(fr.to_local_x(px), fr.to_local_y(py)) for px, py in poly]
                col = fr.rgba(band_colors[b_idx], alpha)
                fr.pdraw.polygon(pts, fill=col, outline=col)

        if lines_on or not fill_on:
            line_alpha = 0.72 if fill_on else 0.95
            for iso in isolines:
                col_hex = str(iso.get("color", "#38bdf8"))
                col = fr.rgba(col_hex, line_alpha)
                for path in iso.get("paths") or []:
                    if len(path) < 2:
                        continue
                    pts = [(fr.to_local_x(float(pt[0])), fr.to_local_y(float(pt[1]))) for pt in path]
                    fr.pdraw.line(pts, fill=col, width=lw, joint="curve")

        if clabel_on:
            f_lbl = load_font(max(8, int(round(9.5 * fr.fscale * s))), bold=True, mono=fr.is_mono)
            bg_hex = "#0b1120" if cs.get("text", "#f8fafc") in ("#f8fafc", "#ffffff", "#e2e8f0") else "#f8fafc"
            if fr.is_rev:
                bg_hex = str(cs.get("accent", "#0f172a"))
            for iso in isolines:
                anchor = iso.get("label_pos")
                if not anchor or len(anchor) < 2:
                    continue
                txt = str(iso.get("label", ""))
                px = fr.to_local_x(float(anchor[0]))
                py = fr.to_local_y(float(anchor[1]))
                if px < 14 * s or px > fr.ax_w * s - 14 * s:
                    continue
                if py < 10 * s or py > fr.ax_h * s - 10 * s:
                    continue
                tb = fr.pdraw.textbbox((0, 0), txt, font=f_lbl)
                tw = tb[2] - tb[0]
                th = tb[3] - tb[1]
                pad_x = 3.5 * s
                pad_y = 1.8 * s
                fr.pdraw.rounded_rectangle(
                    [px - tw / 2 - pad_x, py - th / 2 - pad_y, px + tw / 2 + pad_x, py + th / 2 + pad_y],
                    radius=3.0 * s,
                    fill=fr.rgba(bg_hex, 0.85),
                )
                lcol = str(iso.get("color", "#f8fafc"))
                fr.pdraw.text((px, py), txt, fill=fr.rgba(lcol, 0.98), font=f_lbl, anchor="mm")

    def _draw_3d_pillow(fr: Field2DPillowFrame) -> None:
        x_sp = max(1e-12, fr.x_max - fr.x_min)
        y_sp = max(1e-12, fr.y_max - fr.y_min)
        v_sp = max(1e-12, vmax - vmin)
        phi_r = math.radians(fr.azim + 90.0)
        cos_p, sin_p = math.cos(phi_r), math.sin(phi_r)

        def _depth(xv: float, yv: float, zv: float) -> float:
            u = (xv - fr.x_min) / x_sp - 0.5
            v = (yv - fr.y_min) / y_sp - 0.5
            hn = (zv - vmin) / v_sp
            return -(u * sin_p + v * cos_p) - 0.25 * hn

        if fill_on and len(levels) >= 2 and len(xs) >= 2 and len(ys) >= 2:
            polys_3d: list[tuple[float, list[tuple[float, float]], str]] = []
            for b_idx, poly3 in _iter_filled_band_polygons_3d(xs, ys, values, levels):
                if b_idx >= len(band_colors):
                    continue
                pts2 = [
                    fr.proj((px - fr.x_min) / x_sp - 0.5, (py - fr.y_min) / y_sp - 0.5, max(0.0, min(1.0, (pv - vmin) / v_sp)))
                    for px, py, pv in poly3
                ]
                cx3 = sum(p[0] for p in poly3) / len(poly3)
                cy3 = sum(p[1] for p in poly3) / len(poly3)
                cz3 = sum(p[2] for p in poly3) / len(poly3)
                polys_3d.append((_depth(cx3, cy3, cz3), pts2, band_colors[b_idx]))
            polys_3d.sort(key=lambda it: it[0])
            for _d, pts2, bcol in polys_3d:
                rgba_c = fr.rgba(bcol, alpha)
                fr.tdraw.polygon(pts2, fill=rgba_c, outline=rgba_c)

        if lines_on or not fill_on:
            line_alpha = 0.75 if fill_on else 0.96
            for iso in isolines:
                lv = float(iso.get("level", vmin))
                hn = max(0.0, min(1.0, (lv - vmin) / v_sp))
                col_hex = str(iso.get("color", "#38bdf8"))
                for path in iso.get("paths") or []:
                    if len(path) < 2:
                        continue
                    if not fill_on:
                        sh_pts = [fr.proj((float(pt[0]) - fr.x_min) / x_sp - 0.5, (float(pt[1]) - fr.y_min) / y_sp - 0.5, 0.0) for pt in path]
                        fr.tdraw.line(sh_pts, fill=fr.rgba(col_hex, 0.22), width=max(1, int(round(1.0 * s))))
                    pts3 = [fr.proj((float(pt[0]) - fr.x_min) / x_sp - 0.5, (float(pt[1]) - fr.y_min) / y_sp - 0.5, hn) for pt in path]
                    fr.tdraw.line(pts3, fill=fr.rgba(col_hex, line_alpha), width=lw, joint="curve")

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
        draw_3d=_draw_3d_pillow,
        draw_spherical=lambda fr, cx, cy, rad: _draw_contour_spherical_pillow(
            fr, cx, cy, rad, xs, ys, values, levels, band_colors, isolines, fill_on, lines_on, clabel_on, lw, alpha, cs, s, load_font
        ),
    )


def _render_contour_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    xs = [float(v) for v in (cell.get("x") or [])]
    ys = [float(v) for v in (cell.get("y") or [])]
    values = cell.get("values") or []
    levels = [float(v) for v in (cell.get("levels") or [])]
    band_colors = list(cell.get("band_colors") or [])
    isolines = list(cell.get("isolines") or [])
    fill_on = bool(cell.get("fill", False))
    lines_on = bool(cell.get("lines", not fill_on))
    clabel_on = bool(cell.get("clabel", False))
    lw = float(cell.get("linewidth", 1.6))
    alpha = max(0.1, min(1.0, float(cell.get("alpha", 0.92))))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))

    def _draw_2d(fr: Field2DSvgFrame) -> list[str]:
        parts: list[str] = []
        if fill_on and len(levels) >= 2 and len(xs) >= 2 and len(ys) >= 2:
            for b_idx, poly in _iter_filled_band_polygons(xs, ys, values, levels):
                if b_idx >= len(band_colors):
                    continue
                pts_str = " ".join(f"{fr.to_svg_x(px):.1f},{fr.to_svg_y(py):.1f}" for px, py in poly)
                col = band_colors[b_idx]
                parts.append(
                    f'<polygon points="{pts_str}" fill="{col}" fill-opacity="{alpha:.2f}" '
                    f'stroke="{col}" stroke-width="0.5" stroke-opacity="{alpha:.2f}"/>'
                )

        if lines_on or not fill_on:
            line_op = 0.72 if fill_on else 0.95
            for iso in isolines:
                col = html.escape(str(iso.get("color", "#38bdf8")))
                for path in iso.get("paths") or []:
                    if len(path) < 2:
                        continue
                    pts_str = " ".join(
                        f"{fr.to_svg_x(float(pt[0])):.1f},{fr.to_svg_y(float(pt[1])):.1f}"
                        for pt in path
                    )
                    parts.append(
                        f'<polyline points="{pts_str}" fill="none" stroke="{col}" '
                        f'stroke-width="{lw:.2f}" stroke-opacity="{line_op:.2f}" '
                        f'stroke-linecap="round" stroke-linejoin="round"/>'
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
                txt = html.escape(str(iso.get("label", "")))
                px = fr.to_svg_x(float(anchor[0]))
                py = fr.to_svg_y(float(anchor[1]))
                if px < fr.ax_x + 14 or px > fr.ax_x + fr.ax_w - 14:
                    continue
                if py < fr.ax_y + 10 or py > fr.ax_y + fr.ax_h - 10:
                    continue
                tw = max(14.0, len(txt) * fs * 0.62)
                th = fs + 4.0
                lcol = html.escape(str(iso.get("color", "#f8fafc")))
                parts.append(
                    f'<rect x="{px - tw / 2 - 3:.1f}" y="{py - th / 2:.1f}" '
                    f'width="{tw + 6:.1f}" height="{th:.1f}" rx="3" fill="{bg_hex}" fill-opacity="0.85"/>'
                )
                parts.append(
                    f'<text x="{px:.1f}" y="{py + fs * 0.35:.1f}" fill="{lcol}" '
                    f'font-size="{fs:.1f}" font-weight="700" text-anchor="middle">{txt}</text>'
                )
        return parts

    def _draw_3d_svg(fr: Field2DSvgFrame) -> list[str]:
        parts: list[str] = []
        x_sp = max(1e-12, fr.x_max - fr.x_min)
        y_sp = max(1e-12, fr.y_max - fr.y_min)
        v_sp = max(1e-12, vmax - vmin)
        phi_r = math.radians(fr.azim + 90.0)
        cos_p, sin_p = math.cos(phi_r), math.sin(phi_r)

        def _depth(xv: float, yv: float, zv: float) -> float:
            u = (xv - fr.x_min) / x_sp - 0.5
            v = (yv - fr.y_min) / y_sp - 0.5
            hn = (zv - vmin) / v_sp
            return -(u * sin_p + v * cos_p) - 0.25 * hn

        if fill_on and len(levels) >= 2 and len(xs) >= 2 and len(ys) >= 2:
            polys_3d: list[tuple[float, str, str]] = []
            for b_idx, poly3 in _iter_filled_band_polygons_3d(xs, ys, values, levels):
                if b_idx >= len(band_colors):
                    continue
                pts_str = " ".join(
                    f"{fr.proj((px - fr.x_min) / x_sp - 0.5, (py - fr.y_min) / y_sp - 0.5, max(0.0, min(1.0, (pv - vmin) / v_sp)))[0]:.1f},"
                    f"{fr.proj((px - fr.x_min) / x_sp - 0.5, (py - fr.y_min) / y_sp - 0.5, max(0.0, min(1.0, (pv - vmin) / v_sp)))[1]:.1f}"
                    for px, py, pv in poly3
                )
                cx3 = sum(p[0] for p in poly3) / len(poly3)
                cy3 = sum(p[1] for p in poly3) / len(poly3)
                cz3 = sum(p[2] for p in poly3) / len(poly3)
                polys_3d.append((_depth(cx3, cy3, cz3), pts_str, band_colors[b_idx]))
            polys_3d.sort(key=lambda it: it[0])
            for _d, pts_str, bcol in polys_3d:
                parts.append(
                    f'<polygon points="{pts_str}" fill="{bcol}" fill-opacity="{alpha:.2f}" '
                    f'stroke="{bcol}" stroke-width="0.5" stroke-opacity="{alpha:.2f}"/>'
                )

        if lines_on or not fill_on:
            line_op = 0.75 if fill_on else 0.96
            for iso in isolines:
                lv = float(iso.get("level", vmin))
                hn = max(0.0, min(1.0, (lv - vmin) / v_sp))
                col = html.escape(str(iso.get("color", "#38bdf8")))
                for path in iso.get("paths") or []:
                    if len(path) < 2:
                        continue
                    if not fill_on:
                        sh_str = " ".join(
                            f"{fr.proj((float(pt[0]) - fr.x_min) / x_sp - 0.5, (float(pt[1]) - fr.y_min) / y_sp - 0.5, 0.0)[0]:.1f},"
                            f"{fr.proj((float(pt[0]) - fr.x_min) / x_sp - 0.5, (float(pt[1]) - fr.y_min) / y_sp - 0.5, 0.0)[1]:.1f}"
                            for pt in path
                        )
                        parts.append(f'<polyline points="{sh_str}" fill="none" stroke="{col}" stroke-width="1" stroke-opacity="0.22"/>')
                    pts_str = " ".join(
                        f"{fr.proj((float(pt[0]) - fr.x_min) / x_sp - 0.5, (float(pt[1]) - fr.y_min) / y_sp - 0.5, hn)[0]:.1f},"
                        f"{fr.proj((float(pt[0]) - fr.x_min) / x_sp - 0.5, (float(pt[1]) - fr.y_min) / y_sp - 0.5, hn)[1]:.1f}"
                        for pt in path
                    )
                    parts.append(
                        f'<polyline points="{pts_str}" fill="none" stroke="{col}" '
                        f'stroke-width="{lw:.2f}" stroke-opacity="{line_op:.2f}" stroke-linecap="round"/>'
                    )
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
        cbar_prefix="contour",
        draw_2d=_draw_2d,
        draw_3d=_draw_3d_svg,
        draw_spherical=lambda fr, cx, cy, rad: _draw_contour_spherical_svg(
            fr, cx, cy, rad, xs, ys, values, levels, band_colors, isolines, fill_on, lines_on, clabel_on, lw, alpha, cs
        ),
    )


def _render_contour_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    xs = [float(v) for v in (cell.get("x") or [0.0, 1.0])]
    ys = [float(v) for v in (cell.get("y") or [0.0, 1.0])]
    values = cell.get("values") or []
    nrows = len(values)
    ncols = len(values[0]) if nrows else 0
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    span = max(1e-12, vmax - vmin)
    xd = cell.get("x_domain") or [xs[0], xs[-1]]
    yd = cell.get("y_domain") or [ys[0], ys[-1]]
    x_min, x_max = float(xd[0]), float(xd[1])
    y_min, y_max = float(yd[0]), float(yd[1])
    x_span = max(1e-12, x_max - x_min)
    y_span = max(1e-12, y_max - y_min)
    fill_on = bool(cell.get("fill", False))
    levels = [float(v) for v in (cell.get("levels") or [])]

    def sample_uv(xv: float, yv: float) -> float | None:
        if nrows < 2 or ncols < 2:
            return None
        u = max(0.0, min(1.0, (xv - x_min) / x_span))
        v = max(0.0, min(1.0, (yv - y_min) / y_span))
        ri = max(0, min(nrows - 1, int(round(v * (nrows - 1)))))
        cj = max(0, min(ncols - 1, int(round(u * (ncols - 1)))))
        val = values[ri][cj]
        if val is None:
            return None
        fv = float(val)
        if not fill_on and levels:
            tol = 0.055 * span
            if not any(abs(fv - lv) <= tol for lv in levels):
                return None
        return fv

    return render_field2d_halfblock_tui(
        cell,
        inner_w,
        inner_h,
        helpers,
        x_min=x_min,
        x_max=x_max,
        y_min=y_min,
        y_max=y_max,
        vmin=vmin,
        vmax=vmax,
        sample_uv=sample_uv,
        footer_prefix="contourf " if fill_on else "contour ",
    )


register_chart_renderers(
    "contour",
    pillow=_render_contour_pillow,
    svg=_render_contour_svg,
    tui=_render_contour_tui,
)
