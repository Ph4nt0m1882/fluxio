"""Level-3 `Surface3D(Space3D)` — Unified 3D shaded surfaces, wireframes & Delaunay triangulated surfaces (`trisurf`)."""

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
    lambert_shade_factor,
    render_space3d_braille_tui,
    render_space3d_pillow_scaffold,
    render_space3d_svg_scaffold,
)
from .contour import _compute_contour_levels, _normalize_contour_input
from .families import (
    Space3D,
    sample_field_colormap_hex,
    shade_hex_color,
)
from .tricontour import _marching_triangles_level
from .triplot import _delaunay_triangulate, _to_float_list


def _is_1d_sequence(obj: Any) -> bool:
    if obj is None or isinstance(obj, (str, bytes, Mapping)):
        return False
    if hasattr(obj, "ndim"):
        return int(obj.ndim) == 1
    if not isinstance(obj, Sequence) or len(obj) == 0:
        return False
    first = obj[0]
    return not isinstance(first, Sequence) or isinstance(first, (str, bytes))


class Surface3D(Space3D):
    """Unified 3D surface, wireframe, and triangulated surface chart (`Visual -> Space3D -> Surface3D`)."""

    kind = "surface"

    def __init__(
        self,
        z_or_x: Any,
        y: Any = None,
        z: Any = None,
        *,
        x: Sequence[float] | None = None,
        triangles: Sequence[Sequence[int]] | None = None,
        fill: bool = True,
        wireframe: bool = True,
        lighting: bool = True,
        contours: bool = False,
        cmap: str = "viridis",
        color: str | None = None,
        edgecolor: str | None = None,
        linewidth: float = 0.85,
        alpha: float = 0.94,
        stride: int = 1,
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
        if y is None and z is None and getattr(z_or_x, "kind", None) == "tex" and hasattr(z_or_x, "fn2d_definitions"):
            f2s = z_or_x.fn2d_definitions
            if not f2s:
                raise ValueError("Cannot build a Surface3D from a Tex visual without a 2D function definition (e.g. 'f(x, y) = \\sin(x)\\cos(y)').")
            _, (_, _, _, f2_cb) = next(iter(f2s.items()))
            x0, x1 = (float(xlim[0]), float(xlim[1])) if (xlim and len(xlim) >= 2) else (-math.pi, math.pi)
            y0, y1 = (float(ylim[0]), float(ylim[1])) if (ylim and len(ylim) >= 2) else (-math.pi, math.pi)
            ng = 32
            xs_g = [x0 + (x1 - x0) * i / (ng - 1) for i in range(ng)]
            ys_g = [y0 + (y1 - y0) * j / (ng - 1) for j in range(ng)]
            z_or_x = [[float(f2_cb(xv, yv)) for xv in xs_g] for yv in ys_g]
            x = xs_g
            y = ys_g

        if not fill and not wireframe:
            wireframe = True
        eff_cbar = (color is None and fill) if colorbar is None else bool(colorbar)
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
        self.fill = bool(fill)
        self.wireframe = bool(wireframe)
        self.lighting = bool(lighting)
        self.contours = bool(contours)
        self.edgecolor = edgecolor
        self.linewidth = max(0.3, float(linewidth))
        self.alpha = max(0.1, min(1.0, float(alpha)))
        self.stride = max(1, int(stride))
        self._x_kw = x
        self._triangles_arg = triangles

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

    def _compile_frame(
        self,
        t: float = 0.0,
        step_index: int | None = 0,
    ) -> dict[str, Any]:
        if self._source.is_active:
            raw = self._source.evaluate(t, step_index)
            if isinstance(raw, tuple) and len(raw) == 3:
                a0, a1, a2 = raw
            else:
                a0, a1, a2 = raw, self._static_args[1] if self._static_args else None, None
        else:
            assert self._static_args is not None
            a0, a1, a2 = self._static_args

        # Case A: Unstructured 1D `(x, y, z)` (`trisurf` or auto-detected 1D vectors)
        is_unstructured = (
            self._triangles_arg is not None
            or (a1 is not None and a2 is not None and _is_1d_sequence(a0) and _is_1d_sequence(a1) and _is_1d_sequence(a2))
        )

        verts_x: list[float] = []
        verts_y: list[float] = []
        verts_z: list[float] = []
        faces: list[list[int]] = []
        wire_lines: list[list[int]] = []

        if is_unstructured:
            if a1 is None or a2 is None:
                raise ValueError("Unstructured Surface3D (`trisurf`) requires 1D `(x, y, z)` sequences.")
            verts_x = _to_float_list(a0, "x")
            verts_y = _to_float_list(a1, "y")
            verts_z = _to_float_list(a2, "z")
            n_v = len(verts_x)
            if n_v < 3 or len(verts_y) != n_v or len(verts_z) != n_v:
                raise ValueError(
                    f"Surface3D trisurf requires matching `x` ({len(verts_x)}), `y` ({len(verts_y)}), `z` ({len(verts_z)}) with >= 3 points."
                )
            if self._triangles_arg is not None:
                for idx_t, tri in enumerate(self._triangles_arg):
                    if len(tri) != 3:
                        raise ValueError(f"Triangle {idx_t} must have 3 indices.")
                    i0, i1, i2 = int(tri[0]), int(tri[1]), int(tri[2])
                    if not (0 <= i0 < n_v and 0 <= i1 < n_v and 0 <= i2 < n_v):
                        raise ValueError(f"Triangle {idx_t} vertex index out of bounds for {n_v} points.")
                    faces.append([i0, i1, i2])
            else:
                faces = _delaunay_triangulate(verts_x, verts_y)
            if not faces:
                raise ValueError("Surface3D produced 0 valid triangles.")
            mesh_mode = "trisurf"
        else:
            # Case B: Structured 2D grid `Surface3D(Z)` or `Surface3D(x, y, Z)`
            if a2 is not None:
                x_in, y_in, z_in = a0, a1, a2
            else:
                x_in, y_in, z_in = self._x_kw, a1, a0
            xs_g, ys_g, vals_2d, _amin, _amax = _normalize_contour_input(z_in, x=x_in, y=y_in)
            st = self.stride
            r_indices = list(range(0, len(ys_g), st))
            if r_indices[-1] != len(ys_g) - 1:
                r_indices.append(len(ys_g) - 1)
            c_indices = list(range(0, len(xs_g), st))
            if c_indices[-1] != len(xs_g) - 1:
                c_indices.append(len(xs_g) - 1)

            nr = len(r_indices)
            nc = len(c_indices)
            v_idx_grid: list[list[int]] = [[-1] * nc for _ in range(nr)]
            for ri, r_orig in enumerate(r_indices):
                yv = ys_g[r_orig]
                for ci, c_orig in enumerate(c_indices):
                    zv = vals_2d[r_orig][c_orig]
                    if zv is None or not math.isfinite(zv):
                        continue
                    v_idx_grid[ri][ci] = len(verts_x)
                    verts_x.append(xs_g[c_orig])
                    verts_y.append(yv)
                    verts_z.append(float(zv))

            if len(verts_z) < 3:
                raise ValueError("Surface3D grid requires at least 3 finite scalar cells.")

            for ri in range(nr - 1):
                for ci in range(nc - 1):
                    i00 = v_idx_grid[ri][ci]
                    i10 = v_idx_grid[ri][ci + 1]
                    i11 = v_idx_grid[ri + 1][ci + 1]
                    i01 = v_idx_grid[ri + 1][ci]
                    if i00 >= 0 and i10 >= 0 and i11 >= 0 and i01 >= 0:
                        faces.append([i00, i10, i11, i01])
                    elif i00 >= 0 and i10 >= 0 and i11 >= 0:
                        faces.append([i00, i10, i11])
                    elif i00 >= 0 and i11 >= 0 and i01 >= 0:
                        faces.append([i00, i11, i01])

            if self.wireframe:
                for ri in range(nr):
                    chain: list[int] = []
                    for ci in range(nc):
                        vi = v_idx_grid[ri][ci]
                        if vi >= 0:
                            chain.append(vi)
                        else:
                            if len(chain) >= 2:
                                wire_lines.append(chain)
                            chain = []
                    if len(chain) >= 2:
                        wire_lines.append(chain)
                for ci in range(nc):
                    chain = []
                    for ri in range(nr):
                        vi = v_idx_grid[ri][ci]
                        if vi >= 0:
                            chain.append(vi)
                        else:
                            if len(chain) >= 2:
                                wire_lines.append(chain)
                            chain = []
                    if len(chain) >= 2:
                        wire_lines.append(chain)
            mesh_mode = "grid"

        x_lo, x_hi = min(verts_x), max(verts_x)
        y_lo, y_hi = min(verts_y), max(verts_y)
        z_lo, z_hi = min(verts_z), max(verts_z)
        z_pad = (z_hi - z_lo) * 0.06 if z_hi > z_lo else 0.5

        xd = [round(self.xlim[0], 5), round(self.xlim[1], 5)] if self.xlim else [round(x_lo, 5), round(x_hi, 5)]
        yd = [round(self.ylim[0], 5), round(self.ylim[1], 5)] if self.ylim else [round(y_lo, 5), round(y_hi, 5)]
        zd = [round(self.zlim[0], 5), round(self.zlim[1], 5)] if self.zlim else [round(z_lo - z_pad, 5), round(z_hi + z_pad, 5)]

        vmin = self.vmin if self.vmin is not None else z_lo
        vmax = self.vmax if self.vmax is not None else z_hi
        if vmax <= vmin:
            vmax = vmin + 1.0

        floor_isolines: list[dict[str, Any]] = []
        if self.contours:
            # Decompose quad/tri faces into triangles for floor contour projection
            tris_for_iso: list[list[int]] = []
            for fc in faces:
                if len(fc) == 4:
                    tris_for_iso.append([fc[0], fc[1], fc[2]])
                    tris_for_iso.append([fc[0], fc[2], fc[3]])
                elif len(fc) == 3:
                    tris_for_iso.append(fc)
            lvls = _compute_contour_levels(vmin, vmax, 7, fill=False)
            span = max(1e-12, vmax - vmin)
            for lv in lvls:
                paths = _marching_triangles_level(verts_x, verts_y, verts_z, tris_for_iso, lv)
                if paths:
                    norm = max(0.0, min(1.0, (lv - vmin) / span))
                    floor_isolines.append(
                        {
                            "level": lv,
                            "color": sample_field_colormap_hex(norm, self.cmap),
                            "paths": paths,
                        }
                    )

        return {
            "mesh_mode": mesh_mode,
            "x": [round(v, 5) for v in verts_x],
            "y": [round(v, 5) for v in verts_y],
            "z": [round(v, 5) for v in verts_z],
            "faces": faces,
            "wire_lines": wire_lines,
            "floor_isolines": floor_isolines,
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
                "kind": "surface",
                "fill": self.fill,
                "wireframe": self.wireframe,
                "lighting": self.lighting,
                "contours": self.contours,
                "surface_color": self.color,
                "edgecolor": self.edgecolor,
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
        return {"id": self.id, "kind": "surface", **fr}


def surface(
    z_or_x: Any,
    y: Any = None,
    z: Any = None,
    *,
    x: Sequence[float] | None = None,
    triangles: Sequence[Sequence[int]] | None = None,
    fill: bool = True,
    wireframe: bool = True,
    lighting: bool = True,
    contours: bool = False,
    cmap: str = "viridis",
    color: str | None = None,
    edgecolor: str | None = None,
    linewidth: float = 0.85,
    alpha: float = 0.94,
    stride: int = 1,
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
    azim: float = -56.0,
    projection: str = "persp",
    show_grid: bool = True,
    card_title: str = "",
    description: str = "",
    title: str = "",
    subtitle: str = "",
    size: tuple[int, int] = (740, 480),
    theme: str = "dark",
) -> Surface3D:
    """Create a standalone 3D shaded surface (`Surface3D`) from a 2D grid or 1D `(x, y, z)` cloud."""
    return Surface3D(
        z_or_x,
        y,
        z,
        x=x,
        triangles=triangles,
        fill=fill,
        wireframe=wireframe,
        lighting=lighting,
        contours=contours,
        cmap=cmap,
        color=color,
        edgecolor=edgecolor,
        linewidth=linewidth,
        alpha=alpha,
        stride=stride,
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


def wireframe(
    z_or_x: Any,
    y: Any = None,
    z: Any = None,
    *,
    x: Sequence[float] | None = None,
    triangles: Sequence[Sequence[int]] | None = None,
    contours: bool = False,
    cmap: str = "viridis",
    color: str | None = None,
    linewidth: float = 1.25,
    alpha: float = 0.94,
    stride: int = 1,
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
    azim: float = -56.0,
    projection: str = "persp",
    show_grid: bool = True,
    card_title: str = "",
    description: str = "",
    title: str = "",
    subtitle: str = "",
    size: tuple[int, int] = (740, 480),
    theme: str = "dark",
) -> Surface3D:
    """Create a standalone 3D wireframe surface (`Surface3D(..., fill=False, wireframe=True)`)."""
    return Surface3D(
        z_or_x,
        y,
        z,
        x=x,
        triangles=triangles,
        fill=False,
        wireframe=True,
        lighting=False,
        contours=contours,
        cmap=cmap,
        color=color,
        linewidth=linewidth,
        alpha=alpha,
        stride=stride,
        vmin=vmin,
        vmax=vmax,
        colorbar=False if colorbar is None else colorbar,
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


def trisurf(
    x: Any,
    y: Any = None,
    z: Any = None,
    triangles: Sequence[Sequence[int]] | None = None,
    *,
    fill: bool = True,
    wireframe: bool = True,
    lighting: bool = True,
    contours: bool = False,
    cmap: str = "viridis",
    color: str | None = None,
    edgecolor: str | None = None,
    linewidth: float = 0.85,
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
    azim: float = -56.0,
    projection: str = "persp",
    show_grid: bool = True,
    card_title: str = "",
    description: str = "",
    title: str = "",
    subtitle: str = "",
    size: tuple[int, int] = (740, 480),
    theme: str = "dark",
) -> Surface3D:
    """Create a standalone triangulated 3D surface (`Surface3D`) with automatic Delaunay triangulation."""
    return Surface3D(
        x,
        y,
        z,
        triangles=triangles,
        fill=fill,
        wireframe=wireframe,
        lighting=lighting,
        contours=contours,
        cmap=cmap,
        color=color,
        edgecolor=edgecolor,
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


def _prepare_surface_primitives(
    cell: Mapping[str, Any],
    norm_x: Any,
    norm_y: Any,
    norm_z: Any,
    proj_norm: Any,
) -> list[tuple[float, list[tuple[float, float]], str, str | None]]:
    xs = cell.get("x") or []
    ys = cell.get("y") or []
    zs = cell.get("z") or []
    faces = cell.get("faces") or []
    fill_on = bool(cell.get("fill", True))
    wire_on = bool(cell.get("wireframe", True))
    light_on = bool(cell.get("lighting", True))
    cmap_name = str(cell.get("cmap", "viridis"))
    surf_col = cell.get("surface_color")
    edge_col = cell.get("edgecolor")
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)

    n_v = min(len(xs), len(ys), len(zs))
    n_coords = [(norm_x(float(xs[i])), norm_y(float(ys[i])), norm_z(float(zs[i]))) for i in range(n_v)]
    p_coords = [proj_norm(*nc) for nc in n_coords]

    facets: list[tuple[float, list[tuple[float, float]], str, str | None]] = []
    for fc in faces:
        if any(idx >= n_v for idx in fc):
            continue
        pts_2d = [(p_coords[idx][0], p_coords[idx][1]) for idx in fc]
        depth = sum(p_coords[idx][2] for idx in fc) / len(fc)
        z_avg = sum(float(zs[idx]) for idx in fc) / len(fc)
        norm_v = max(0.0, min(1.0, (z_avg - vmin) / v_span))
        base_hex = str(surf_col) if surf_col else sample_field_colormap_hex(norm_v, cmap_name)
        if fill_on and light_on and len(fc) >= 3:
            lf = lambert_shade_factor(n_coords[fc[0]], n_coords[fc[1]], n_coords[fc[2]])
            fill_hex = shade_hex_color(base_hex, lf)
        else:
            fill_hex = base_hex

        stroke_hex: str | None = None
        if wire_on:
            if edge_col:
                stroke_hex = str(edge_col)
            elif fill_on:
                stroke_hex = shade_hex_color(fill_hex, 0.62)
            else:
                stroke_hex = base_hex
        facets.append((depth, pts_2d, fill_hex, stroke_hex))

    facets.sort(key=lambda it: it[0], reverse=True)
    return facets


def _render_surface3d_pillow(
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
    fill_on = bool(cell.get("fill", True))
    lw = max(1, int(round(float(cell.get("linewidth", 0.85)) * s)))
    alpha = float(cell.get("alpha", 0.94))

    def _draw(fr: Space3DPillowFrame) -> None:
        if cell.get("contours") and cell.get("floor_isolines"):
            z_floor = fr.z_min
            for iso in cell.get("floor_isolines") or []:
                icol = str(iso.get("color", "#38bdf8"))
                for path in iso.get("paths") or []:
                    if len(path) >= 2:
                        pts = [fr.proj_data(float(pt[0]), float(pt[1]), z_floor)[:2] for pt in path]
                        fr.tdraw.line(pts, fill=fr.rgba(icol, 0.72), width=max(1, int(round(1.2 * fr.s))))

        facets = _prepare_surface_primitives(cell, fr.norm_x, fr.norm_y, fr.norm_z, fr.proj_norm)
        for _d, pts_2d, fill_hex, stroke_hex in facets:
            if fill_on:
                out_col = fr.rgba(stroke_hex, min(1.0, alpha * 0.75)) if stroke_hex else fr.rgba(fill_hex, alpha)
                fr.tdraw.polygon(pts_2d, fill=fr.rgba(fill_hex, alpha), outline=out_col)
            elif stroke_hex:
                closed = [*pts_2d, pts_2d[0]]
                fr.tdraw.line(closed, fill=fr.rgba(stroke_hex, alpha), width=lw)

    render_space3d_pillow_scaffold(tdraw, cell, cs, cw_i, ch_i, rw, rh, fscale, s, helpers, draw_scene=_draw)


def _render_surface3d_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    fill_on = bool(cell.get("fill", True))
    lw = float(cell.get("linewidth", 0.85))
    alpha = float(cell.get("alpha", 0.94))

    def _draw(fr: Space3DSvgFrame) -> list[str]:
        parts: list[str] = []
        if cell.get("contours") and cell.get("floor_isolines"):
            z_floor = fr.z_min
            for iso in cell.get("floor_isolines") or []:
                icol = str(iso.get("color", "#38bdf8"))
                for path in iso.get("paths") or []:
                    if len(path) >= 2:
                        pstr = " ".join(f"{fr.proj_data(float(pt[0]), float(pt[1]), z_floor)[0]:.1f},{fr.proj_data(float(pt[0]), float(pt[1]), z_floor)[1]:.1f}" for pt in path)
                        parts.append(f'  <polyline points="{pstr}" fill="none" stroke="{icol}" stroke-opacity="0.72" stroke-width="1.2" />')

        facets = _prepare_surface_primitives(cell, fr.norm_x, fr.norm_y, fr.norm_z, fr.proj_norm)
        for _d, pts_2d, fill_hex, stroke_hex in facets:
            pstr = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in pts_2d)
            if fill_on:
                st_col = stroke_hex if stroke_hex else fill_hex
                st_w = lw if stroke_hex else 0.5
                parts.append(
                    f'  <polygon points="{pstr}" fill="{fill_hex}" fill-opacity="{alpha:.2f}" '
                    f'stroke="{st_col}" stroke-opacity="{alpha:.2f}" stroke-width="{st_w:.2f}" stroke-linejoin="round" />'
                )
            elif stroke_hex:
                parts.append(
                    f'  <polygon points="{pstr}" fill="none" stroke="{stroke_hex}" '
                    f'stroke-opacity="{alpha:.2f}" stroke-width="{lw:.2f}" stroke-linejoin="round" />'
                )
        return parts

    return render_space3d_svg_scaffold(cell, cs, rx, ry, rw, rh, cbar_prefix="surf3d", draw_scene=_draw)


def _render_surface3d_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    xs = cell.get("x") or []
    ys = cell.get("y") or []
    zs = cell.get("z") or []
    faces = cell.get("faces") or []
    cmap_name = str(cell.get("cmap", "viridis"))
    surf_col = cell.get("surface_color")
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)

    segs_3d: list[tuple[tuple[float, float, float], tuple[float, float, float], str]] = []
    seen_edges: set[tuple[int, int]] = set()
    step = max(1, len(faces) // 240)
    for fc in faces[::step]:
        m = len(fc)
        for k in range(m):
            a, b = int(fc[k]), int(fc[(k + 1) % m])
            ek = (a, b) if a < b else (b, a)
            if ek in seen_edges:
                continue
            seen_edges.add(ek)
            zm = 0.5 * (float(zs[a]) + float(zs[b]))
            col = str(surf_col) if surf_col else sample_field_colormap_hex(max(0.0, min(1.0, (zm - vmin) / v_span)), cmap_name)
            segs_3d.append(
                (
                    (float(xs[a]), float(ys[a]), float(zs[a])),
                    (float(xs[b]), float(ys[b]), float(zs[b])),
                    col,
                )
            )
    tag = "wireframe" if not cell.get("fill", True) else ("trisurf" if cell.get("mesh_mode") == "trisurf" else "3D surface")
    return render_space3d_braille_tui(
        cell,
        inner_w,
        inner_h,
        helpers,
        summary_tag=f"{tag} · {len(faces)} faces",
        segments_3d=segs_3d,
    )


register_chart_renderers(
    "surface",
    pillow=_render_surface3d_pillow,
    svg=_render_surface3d_svg,
    tui=_render_surface3d_tui,
)
