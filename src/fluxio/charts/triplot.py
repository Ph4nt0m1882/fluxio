"""Level-3 `Triplot(Field2D)` visualization: unstructured Delaunay meshes, Sierpinski recursion & math zoom."""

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
    render_field2d_halfblock_tui,
    render_field2d_pillow_scaffold,
    render_field2d_svg_scaffold,
)
from .base import register_chart_renderers
from .families import Field2D, sample_field_colormap_hex

_VALID_SUBDIVIDES = frozenset({"sierpinski", "midpoint"})


def _to_float_list(seq: Any, name: str) -> list[float]:
    if hasattr(seq, "tolist") and callable(seq.tolist):
        seq = seq.tolist()
    if not isinstance(seq, Sequence) or isinstance(seq, (str, bytes)):
        raise ValueError(f"Triplot `{name}` must be a 1D sequence of numbers.")
    out: list[float] = []
    for v in seq:
        f = float(v)
        if not math.isfinite(f):
            raise ValueError(f"Triplot `{name}` contains non-finite value {v!r}.")
        out.append(f)
    return out


def _circumcircle_contains(
    ax: float,
    ay: float,
    bx: float,
    by: float,
    cx: float,
    cy: float,
    px: float,
    py: float,
) -> bool:
    """Return True if `(px, py)` lies strictly inside the circumcircle of triangle `(A, B, C)`."""
    d = 2.0 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-12:
        return False
    a2 = ax * ax + ay * ay
    b2 = bx * bx + by * by
    c2 = cx * cx + cy * cy
    ux = (a2 * (by - cy) + b2 * (cy - ay) + c2 * (ay - by)) / d
    uy = (a2 * (cx - bx) + b2 * (ax - cx) + c2 * (bx - ax)) / d
    r2 = (ax - ux) ** 2 + (ay - uy) ** 2
    dist2 = (px - ux) ** 2 + (py - uy) ** 2
    return dist2 <= r2 + 1e-10


def _delaunay_triangulate(xs: list[float], ys: list[float]) -> list[list[int]]:
    """Pure-Python Bowyer-Watson 2D Delaunay triangulation."""
    n = len(xs)
    if n < 3:
        raise ValueError(f"Delaunay triangulation requires at least 3 points, got {n}.")

    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    dx = max(1e-6, max_x - min_x)
    dy = max(1e-6, max_y - min_y)
    dmax = max(dx, dy)
    mid_x = 0.5 * (min_x + max_x)
    mid_y = 0.5 * (min_y + max_y)

    # Super-triangle vertices appended at indices n, n+1, n+2
    px = xs + [mid_x - 20.0 * dmax, mid_x, mid_x + 20.0 * dmax]
    py = ys + [mid_y - dmax, mid_y + 20.0 * dmax, mid_y - dmax]

    triangles: list[tuple[int, int, int]] = [(n, n + 1, n + 2)]

    for i in range(n):
        ix, iy = px[i], py[i]
        bad: list[tuple[int, int, int]] = []
        for tri in triangles:
            a, b, c = tri
            if _circumcircle_contains(px[a], py[a], px[b], py[b], px[c], py[c], ix, iy):
                bad.append(tri)

        edge_counts: dict[tuple[int, int], int] = {}
        for a, b, c in bad:
            for e0, e1 in ((a, b), (b, c), (c, a)):
                key = (e0, e1) if e0 < e1 else (e1, e0)
                edge_counts[key] = edge_counts.get(key, 0) + 1

        bad_set = set(bad)
        triangles = [t for t in triangles if t not in bad_set]

        for (e0, e1), cnt in edge_counts.items():
            if cnt == 1:
                triangles.append((e0, e1, i))

    # Strip super-triangle vertices and degenerate zero-area triangles
    out: list[list[int]] = []
    for a, b, c in triangles:
        if a >= n or b >= n or c >= n:
            continue
        area2 = abs((xs[b] - xs[a]) * (ys[c] - ys[a]) - (xs[c] - xs[a]) * (ys[b] - ys[a]))
        if area2 > 1e-12:
            out.append([a, b, c])
    return out


def _subdivide_polygon_triangles(
    base_tris: list[list[float]],
    mode: str,
    depth: int,
) -> list[list[float]]:
    """Recursively subdivide `[[x0,y0, x1,y1, x2,y2, val], ...]` via `'sierpinski'` (1->3) or `'midpoint'` (1->4)."""
    cur = base_tris
    eff_depth = max(0, min(7 if mode == "sierpinski" else 5, int(depth)))
    for _lvl in range(eff_depth):
        nxt: list[list[float]] = []
        for t in cur:
            x0, y0, x1, y1, x2, y2, val = t[0], t[1], t[2], t[3], t[4], t[5], t[6]
            m01x, m01y = 0.5 * (x0 + x1), 0.5 * (y0 + y1)
            m12x, m12y = 0.5 * (x1 + x2), 0.5 * (y1 + y2)
            m20x, m20y = 0.5 * (x2 + x0), 0.5 * (y2 + y0)
            if mode == "sierpinski":
                nxt.append([x0, y0, m01x, m01y, m20x, m20y, val * 0.65 + 0.05])
                nxt.append([m01x, m01y, x1, y1, m12x, m12y, val * 0.65 + 0.22])
                nxt.append([m20x, m20y, m12x, m12y, x2, y2, val * 0.65 + 0.35])
            else:
                nxt.append([x0, y0, m01x, m01y, m20x, m20y, val * 0.72 + 0.05])
                nxt.append([m01x, m01y, x1, y1, m12x, m12y, val * 0.72 + 0.16])
                nxt.append([m20x, m20y, m12x, m12y, x2, y2, val * 0.72 + 0.28])
                nxt.append([m01x, m01y, m12x, m12y, m20x, m20y, val * 0.72 + 0.20])
        cur = nxt
    return [[round(v, 6) for v in tri] for tri in cur]


def _point_in_tri(px: float, py: float, x0: float, y0: float, x1: float, y1: float, x2: float, y2: float) -> bool:
    d1 = (px - x1) * (y0 - y1) - (x0 - x1) * (py - y1)
    d2 = (px - x2) * (y1 - y2) - (x1 - x2) * (py - y2)
    d3 = (px - x0) * (y2 - y0) - (x2 - x0) * (py - y0)
    has_neg = (d1 < 0.0) or (d2 < 0.0) or (d3 < 0.0)
    has_pos = (d1 > 0.0) or (d2 > 0.0) or (d3 > 0.0)
    return not (has_neg and has_pos)


class Triplot(Field2D):
    """Unstructured 2D triangular mesh (`fx.Triplot` / `fx.triplot()`) with Delaunay,
    Sierpinski / Midpoint recursive subdivision, and interactive mathematical LOD zoom.
    """

    def __init__(
        self,
        x: Any,
        y: Any = None,
        triangles: Sequence[Sequence[int]] | None = None,
        *,
        c: Sequence[float] | None = None,
        subdivide: str | None = None,
        depth: int = 4,
        math_zoom: bool | None = None,
        fill: bool | None = None,
        cmap: str = "viridis",
        color: str | None = None,
        edgecolor: str | None = None,
        linewidth: float = 1.2,
        alpha: float = 0.88,
        show_nodes: bool = False,
        node_size: float = 3.2,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool | None = None,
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
        sub_norm: str | None = None
        if subdivide is not None:
            s_clean = str(subdivide).strip().lower()
            if s_clean not in _VALID_SUBDIVIDES:
                raise ValueError(
                    f"Triplot `subdivide` must be None or one of {sorted(_VALID_SUBDIVIDES)}, got {subdivide!r}."
                )
            sub_norm = s_clean

        eff_fill = (c is not None or sub_norm is not None) if fill is None else bool(fill)
        use_cmap = eff_fill and color is None
        eff_cbar = (c is not None) if colorbar is None else bool(colorbar)
        eff_math_zoom = (sub_norm is not None) if math_zoom is None else bool(math_zoom)

        super().__init__(
            title=title or card_title,
            theme=theme,
            size=size,
            fps=fps,
            allow_3d=False,
            view="2d",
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

        self._triangles_arg = triangles
        self._c_arg = c
        self.subdivide = sub_norm
        self.depth = max(0, min(8, int(depth)))
        self.math_zoom = eff_math_zoom
        self.fill = eff_fill
        self.use_cmap = use_cmap
        self.fill_color = color
        self.edgecolor = edgecolor
        self.linewidth = max(0.3, float(linewidth))
        self.alpha = max(0.1, min(1.0, float(alpha)))
        self.show_nodes = bool(show_nodes)
        self.node_size = max(1.5, float(node_size))
        self.vmin = float(vmin) if vmin is not None else None
        self.vmax = float(vmax) if vmax is not None else None

        self._source = DynamicSourceBuffer()
        self._static_xy: tuple[Any, Any] | None = None
        if callable(x):
            self._source.bind_callable(x)
        elif isinstance(x, Iterator):
            self._source.bind_iterator(x)
        else:
            if y is None:
                raise ValueError("Triplot requires `(x, y)` sequences or a dynamic callable/generator.")
            self._static_xy = (x, y)
            self._compile_frame(0.0, 0)

    @classmethod
    def sierpinski(
        cls,
        depth: int = 5,
        *,
        cmap: str = "viridis",
        color: str | None = None,
        edgecolor: str | None = None,
        linewidth: float = 0.8,
        fill: bool = True,
        card_title: str = "Sierpinski Triangle",
        **kwargs: Any,
    ) -> Triplot:
        """Create a recursive Sierpinski triangle with interactive mathematical LOD zoom."""
        h = math.sqrt(3.0) * 0.5
        return cls(
            [0.0, 1.0, 0.5],
            [0.0, 0.0, h],
            triangles=[[0, 1, 2]],
            subdivide="sierpinski",
            depth=depth,
            math_zoom=True,
            fill=fill,
            cmap=cmap,
            color=color,
            edgecolor=edgecolor,
            linewidth=linewidth,
            card_title=card_title,
            **kwargs,
        )

    @property
    def is_dynamic(self) -> bool:
        return self._source.is_active

    def reset_cursor(self) -> None:
        self._source.reset()

    def _compile_frame(self, t: float = 0.0, step_index: int | None = 0) -> dict[str, Any]:
        if self._source.is_active:
            raw = self._source.evaluate(t, step_index)
            if isinstance(raw, tuple) and len(raw) == 2:
                x_raw, y_raw = raw
                tris_raw, c_raw = self._triangles_arg, self._c_arg
            elif isinstance(raw, tuple) and len(raw) == 3:
                x_raw, y_raw, tris_raw = raw
                c_raw = self._c_arg
            else:
                raise ValueError("Dynamic Triplot source must return `(x, y)` or `(x, y, triangles)`.")
        else:
            assert self._static_xy is not None
            x_raw, y_raw = self._static_xy
            tris_raw, c_raw = self._triangles_arg, self._c_arg

        xs = _to_float_list(x_raw, "x")
        ys = _to_float_list(y_raw, "y")
        if len(xs) != len(ys) or len(xs) < 3:
            raise ValueError(
                f"Triplot requires matching `x` ({len(xs)}) and `y` ({len(ys)}) with at least 3 points."
            )

        n_pts = len(xs)
        if tris_raw is not None:
            tris: list[list[int]] = []
            for idx_t, t_item in enumerate(tris_raw):
                if len(t_item) != 3:
                    raise ValueError(f"Triangle {idx_t} must have 3 vertex indices.")
                a, b, c_idx = int(t_item[0]), int(t_item[1]), int(t_item[2])
                if not (0 <= a < n_pts and 0 <= b < n_pts and 0 <= c_idx < n_pts):
                    raise ValueError(f"Triangle {idx_t} vertex index out of bounds for {n_pts} points.")
                tris.append([a, b, c_idx])
        else:
            tris = _delaunay_triangulate(xs, ys)

        if not tris:
            raise ValueError("Triplot produced 0 valid non-degenerate triangles.")

        # Compute per-triangle scalar values
        tri_vals: list[float] = []
        if c_raw is not None:
            c_list = _to_float_list(c_raw, "c")
            if len(c_list) == len(tris):
                tri_vals = c_list
            elif len(c_list) == n_pts:
                tri_vals = [(c_list[a] + c_list[b] + c_list[c_i]) / 3.0 for a, b, c_i in tris]
            else:
                raise ValueError(
                    f"Triplot `c` length ({len(c_list)}) must match either n_points ({n_pts}) or n_triangles ({len(tris)})."
                )
        else:
            # Default: normalized centroid y for smooth gradient aesthetics
            y_lo, y_hi = min(ys), max(ys)
            y_sp = max(1e-9, y_hi - y_lo)
            tri_vals = [((ys[a] + ys[b] + ys[c_i]) / 3.0 - y_lo) / y_sp for a, b, c_i in tris]

        base_triangles = [
            [
                round(xs[a], 6),
                round(ys[a], 6),
                round(xs[b], 6),
                round(ys[b], 6),
                round(xs[c_i], 6),
                round(ys[c_i], 6),
                round(tri_vals[idx], 6),
            ]
            for idx, (a, b, c_i) in enumerate(tris)
        ]

        if self.subdivide is not None and self.depth > 0:
            render_triangles = _subdivide_polygon_triangles(base_triangles, self.subdivide, self.depth)
            r_vals = [t[6] for t in render_triangles]
            v_min_auto = min(r_vals) if r_vals else 0.0
            v_max_auto = max(r_vals) if r_vals else 1.0
        else:
            render_triangles = base_triangles
            v_min_auto = min(tri_vals) if tri_vals else 0.0
            v_max_auto = max(tri_vals) if tri_vals else 1.0

        z_min = self.vmin if self.vmin is not None else v_min_auto
        z_max = self.vmax if self.vmax is not None else v_max_auto
        if z_max <= z_min:
            z_max = z_min + 1.0

        x_lo, x_hi = min(xs), max(xs)
        y_lo, y_hi = min(ys), max(ys)
        px_pad = max(1e-6, (x_hi - x_lo) * 0.06)
        py_pad = max(1e-6, (y_hi - y_lo) * 0.06)

        return {
            "x": xs,
            "y": ys,
            "triangles": tris,
            "tri_values": [round(v, 6) for v in tri_vals],
            "base_triangles": base_triangles,
            "render_triangles": render_triangles,
            "x_domain": [round(x_lo - px_pad, 6), round(x_hi + px_pad, 6)],
            "y_domain": [round(y_lo - py_pad, 6), round(y_hi + py_pad, 6)],
            "vmin": round(z_min, 6),
            "vmax": round(z_max, 6),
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
                "kind": "triplot",
                "resolved_style": resolved,
                "view": "2d",
                "subdivide": self.subdivide,
                "depth": self.depth,
                "math_zoom": self.math_zoom,
                "fill": self.fill,
                "use_cmap": self.use_cmap,
                "fill_color": self.fill_color,
                "edgecolor": self.edgecolor,
                "linewidth": self.linewidth,
                "alpha": self.alpha,
                "show_nodes": self.show_nodes,
                "node_size": self.node_size,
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
        return {"id": self.id, "kind": "triplot", **fr}


def triplot(
    x: Any,
    y: Any = None,
    triangles: Sequence[Sequence[int]] | None = None,
    *,
    c: Sequence[float] | None = None,
    subdivide: str | None = None,
    depth: int = 4,
    math_zoom: bool | None = None,
    fill: bool | None = None,
    cmap: str = "viridis",
    color: str | None = None,
    edgecolor: str | None = None,
    linewidth: float = 1.2,
    alpha: float = 0.88,
    show_nodes: bool = False,
    node_size: float = 3.2,
    vmin: float | None = None,
    vmax: float | None = None,
    colorbar: bool | None = None,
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
) -> Triplot:
    """Create a standalone 2D `Triplot` unstructured triangular mesh (Delaunay / Sierpinski + math zoom)."""
    return Triplot(
        x,
        y,
        triangles,
        c=c,
        subdivide=subdivide,
        depth=depth,
        math_zoom=math_zoom,
        fill=fill,
        cmap=cmap,
        color=color,
        edgecolor=edgecolor,
        linewidth=linewidth,
        alpha=alpha,
        show_nodes=show_nodes,
        node_size=node_size,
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


def _render_triplot_pillow(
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
    r_tris = cell.get("render_triangles") or cell.get("base_triangles") or []
    fill_on = bool(cell.get("fill", False))
    use_cmap = bool(cell.get("use_cmap", False))
    fill_col = str(cell.get("fill_color") or cs.get("accent", "#38bdf8"))
    edge_hex = str(cell.get("edgecolor") or (cs.get("accent", "#38bdf8") if not fill_on else "#0f172a"))
    lw = max(1, int(round(float(cell.get("linewidth", 1.2)) * s)))
    alpha = max(0.1, min(1.0, float(cell.get("alpha", 0.88))))
    show_nodes = bool(cell.get("show_nodes", False))
    node_r = max(2.0, float(cell.get("node_size", 3.2))) * s
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))

    def _draw_2d(fr: Field2DPillowFrame) -> None:
        if fr.pdraw is None:
            return
        edge_alpha = 0.52 if fill_on else 0.92
        edge_rgba = fr.rgba(edge_hex, edge_alpha)
        for t in r_tris:
            pts = [
                (fr.to_local_x(float(t[0])), fr.to_local_y(float(t[1]))),
                (fr.to_local_x(float(t[2])), fr.to_local_y(float(t[3]))),
                (fr.to_local_x(float(t[4])), fr.to_local_y(float(t[5]))),
            ]
            if fill_on:
                col_hex = (
                    sample_field_colormap_hex(max(0.0, min(1.0, (float(t[6]) - vmin) / v_span)), fr.cmap_name)
                    if use_cmap
                    else fill_col
                )
                fr.pdraw.polygon(pts, fill=fr.rgba(col_hex, alpha), outline=edge_rgba)
            else:
                fr.pdraw.line([pts[0], pts[1], pts[2], pts[0]], fill=edge_rgba, width=lw)

        if show_nodes:
            xs = cell.get("x") or []
            ys = cell.get("y") or []
            n_col = fr.rgba("#f8fafc" if cs.get("variant") != "reverse" else str(cs.get("reverse_ink", "#0f172a")), 0.95)
            n_out = fr.rgba(str(cs.get("accent", "#38bdf8")), 0.95)
            for xv, yv in zip(xs, ys):
                px = fr.to_local_x(float(xv))
                py = fr.to_local_y(float(yv))
                fr.pdraw.ellipse([px - node_r, py - node_r, px + node_r, py + node_r], fill=n_col, outline=n_out)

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


def _render_triplot_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    r_tris = cell.get("render_triangles") or cell.get("base_triangles") or []
    fill_on = bool(cell.get("fill", False))
    use_cmap = bool(cell.get("use_cmap", False))
    fill_col = str(cell.get("fill_color") or cs.get("accent", "#38bdf8"))
    edge_hex = html.escape(str(cell.get("edgecolor") or (cs.get("accent", "#38bdf8") if not fill_on else "#0f172a")))
    lw = float(cell.get("linewidth", 1.2))
    alpha = max(0.1, min(1.0, float(cell.get("alpha", 0.88))))
    show_nodes = bool(cell.get("show_nodes", False))
    node_r = max(2.0, float(cell.get("node_size", 3.2)))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))

    def _draw_2d(fr: Field2DSvgFrame) -> list[str]:
        parts: list[str] = []
        edge_op = 0.52 if fill_on else 0.92
        for t in r_tris:
            p0 = (fr.to_svg_x(float(t[0])), fr.to_svg_y(float(t[1])))
            p1 = (fr.to_svg_x(float(t[2])), fr.to_svg_y(float(t[3])))
            p2 = (fr.to_svg_x(float(t[4])), fr.to_svg_y(float(t[5])))
            pts_s = f"{p0[0]:.1f},{p0[1]:.1f} {p1[0]:.1f},{p1[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
            if fill_on:
                col_hex = (
                    sample_field_colormap_hex(max(0.0, min(1.0, (float(t[6]) - vmin) / v_span)), fr.cmap_name)
                    if use_cmap
                    else html.escape(fill_col)
                )
                parts.append(
                    f'<polygon points="{pts_s}" fill="{col_hex}" fill-opacity="{alpha:.2f}" '
                    f'stroke="{edge_hex}" stroke-opacity="{edge_op:.2f}" stroke-width="{lw:.2f}" stroke-linejoin="round"/>'
                )
            else:
                parts.append(
                    f'<polygon points="{pts_s}" fill="none" stroke="{edge_hex}" '
                    f'stroke-opacity="{edge_op:.2f}" stroke-width="{lw:.2f}" stroke-linejoin="round"/>'
                )

        if show_nodes:
            xs = cell.get("x") or []
            ys = cell.get("y") or []
            acc = html.escape(str(cs.get("accent", "#38bdf8")))
            for xv, yv in zip(xs, ys):
                parts.append(
                    f'<circle cx="{fr.to_svg_x(float(xv)):.1f}" cy="{fr.to_svg_y(float(yv)):.1f}" '
                    f'r="{node_r:.1f}" fill="#f8fafc" stroke="{acc}" stroke-width="1.2"/>'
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
        cbar_prefix="tri",
        draw_2d=_draw_2d,
        draw_3d=lambda _fr: [],
    )


def _render_triplot_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    r_tris = cell.get("render_triangles") or cell.get("base_triangles") or []
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_min, x_max = float(xd[0]), float(xd[1])
    y_min, y_max = float(yd[0]), float(yd[1])

    bboxes = [
        (
            min(float(t[0]), float(t[2]), float(t[4])),
            max(float(t[0]), float(t[2]), float(t[4])),
            min(float(t[1]), float(t[3]), float(t[5])),
            max(float(t[1]), float(t[3]), float(t[5])),
            t,
        )
        for t in r_tris
    ]

    def sample_uv(xv: float, yv: float) -> float | None:
        for bx0, bx1, by0, by1, t in bboxes:
            if bx0 <= xv <= bx1 and by0 <= yv <= by1:
                if _point_in_tri(xv, yv, float(t[0]), float(t[1]), float(t[2]), float(t[3]), float(t[4]), float(t[5])):
                    return float(t[6])
        return None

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
        footer_prefix=f"triplot ({len(r_tris)} tris) ",
    )


register_chart_renderers(
    "triplot",
    pillow=_render_triplot_pillow,
    svg=_render_triplot_svg,
    tui=_render_triplot_tui,
)
