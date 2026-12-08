"""Level-3 `Voxels(Space3D)` — 3D volumetric voxel grids with interior face culling & directional shading."""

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
    shade_hex_color,
)


def _normalize_voxel_volume(
    filled: Any,
    facecolors: Any = None,
) -> tuple[int, int, int, dict[tuple[int, int, int], tuple[float, str | None]]]:
    """Normalize a 3D occupancy array `[nx][ny][nz]` or `(xs, ys, zs)` tuple into active `(i, j, k) -> (val, color)`."""
    if hasattr(filled, "tolist"):
        filled = filled.tolist()
    if hasattr(facecolors, "tolist"):
        facecolors = facecolors.tolist()

    occupied: dict[tuple[int, int, int], tuple[float, str | None]] = {}
    fixed_col = facecolors if isinstance(facecolors, str) else None

    # Coordinate tuple `(xs, ys, zs)`
    if (
        isinstance(filled, tuple)
        and len(filled) == 3
        and all(isinstance(part, Sequence) and not isinstance(part, (str, bytes)) for part in filled)
    ):
        xs_c, ys_c, zs_c = filled
        n = min(len(xs_c), len(ys_c), len(zs_c))
        if n < 1:
            raise ValueError("Voxels coordinate tuple requires at least 1 `(x, y, z)` voxel.")
        ixs = [int(round(float(v))) for v in xs_c[:n]]
        iys = [int(round(float(v))) for v in ys_c[:n]]
        izs = [int(round(float(v))) for v in zs_c[:n]]
        min_x, min_y, min_z = min(ixs), min(iys), min(izs)
        nx = max(ixs) - min_x + 1
        ny = max(iys) - min_y + 1
        nz = max(izs) - min_z + 1
        for idx in range(n):
            ii, jj, kk = ixs[idx] - min_x, iys[idx] - min_y, izs[idx] - min_z
            occupied[(ii, jj, kk)] = (float(kk), fixed_col)
        return nx, ny, nz, occupied

    if not isinstance(filled, Sequence) or len(filled) == 0:
        raise ValueError("Voxels requires a non-empty 3D `[nx][ny][nz]` array or `(xs, ys, zs)` tuple.")
    nx = len(filled)
    if not isinstance(filled[0], Sequence) or len(filled[0]) == 0:
        raise ValueError("Voxels requires a 3D `[nx][ny][nz]` array.")
    ny = len(filled[0])
    if not isinstance(filled[0][0], Sequence) or len(filled[0][0]) == 0:
        raise ValueError("Voxels requires a 3D `[nx][ny][nz]` array.")
    nz = len(filled[0][0])

    fc_grid = facecolors if (isinstance(facecolors, Sequence) and not isinstance(facecolors, str)) else None

    for i in range(nx):
        plane = filled[i]
        for j in range(min(ny, len(plane))):
            col_arr = plane[j]
            for k in range(min(nz, len(col_arr))):
                cell_v = col_arr[k]
                if cell_v is None or cell_v is False:
                    continue
                c_ov = fixed_col
                if fc_grid is not None:
                    try:
                        fc_cell = fc_grid[i][j][k]
                        if isinstance(fc_cell, str) and fc_cell.strip():
                            c_ov = fc_cell.strip()
                    except (IndexError, TypeError):
                        pass

                if isinstance(cell_v, str):
                    s_trim = cell_v.strip()
                    if not s_trim:
                        continue
                    occupied[(i, j, k)] = (float(k), s_trim)
                elif isinstance(cell_v, bool):
                    if cell_v:
                        occupied[(i, j, k)] = (float(i + j + k), c_ov)
                else:
                    fv = float(cell_v)
                    if not math.isfinite(fv) or fv == 0.0:
                        continue
                    occupied[(i, j, k)] = (fv, c_ov)

    if not occupied:
        raise ValueError("Voxels volume contains 0 active voxels.")
    return nx, ny, nz, occupied


class Voxels(Space3D):
    """3D volumetric voxel chart with hidden interior face culling (`Visual -> Space3D -> Voxels`)."""

    kind = "voxels"

    def __init__(
        self,
        filled: Any,
        *,
        facecolors: Any = None,
        edgecolor: str | None = None,
        cmap: str = "viridis",
        color: str | None = None,
        alpha: float = 0.95,
        gap: float = 0.0,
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
        azim: float = -52.0,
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
        eff_fc = facecolors if facecolors is not None else color
        eff_cbar = False if colorbar is None else bool(colorbar)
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
        self._facecolors_arg = eff_fc
        self.edgecolor = edgecolor
        self.alpha = max(0.1, min(1.0, float(alpha)))
        self.gap = max(0.0, min(0.38, float(gap)))

        self._source = DynamicSourceBuffer()
        self._static_filled: Any = None
        if callable(filled):
            self._source.bind_callable(filled)
        elif isinstance(filled, Iterator):
            self._source.bind_iterator(filled)
        else:
            self._static_filled = filled
            self._compile_frame(0.0, 0)

    @property
    def is_dynamic(self) -> bool:
        return self._source.is_active

    def reset_cursor(self) -> None:
        self._source.reset()

    def _compile_frame(self, t: float = 0.0, step_index: int | None = 0) -> dict[str, Any]:
        raw = self._source.evaluate(t, step_index) if self._source.is_active else self._static_filled
        nx, ny, nz, occupied = _normalize_voxel_volume(raw, self._facecolors_arg)
        cull_neighbors = self.gap <= 1e-4

        # Compact per-voxel tuple: `[ix, iy, iz, mask_6bits, val, hex_or_null]`
        # Bits: 1=-X, 2=+X, 4=-Y, 8=+Y, 16=-Z, 32=+Z
        voxels_out: list[list[Any]] = []
        vals: list[float] = []
        for (i, j, k), (val, c_ov) in occupied.items():
            if cull_neighbors:
                mask = 0
                if (i - 1, j, k) not in occupied:
                    mask |= 1
                if (i + 1, j, k) not in occupied:
                    mask |= 2
                if (i, j - 1, k) not in occupied:
                    mask |= 4
                if (i, j + 1, k) not in occupied:
                    mask |= 8
                if (i, j, k - 1) not in occupied:
                    mask |= 16
                if (i, j, k + 1) not in occupied:
                    mask |= 32
                if mask == 0:
                    continue
            else:
                mask = 63
            voxels_out.append([i, j, k, mask, round(val, 5), c_ov])
            vals.append(val)

        vmin = self.vmin if self.vmin is not None else min(vals)
        vmax = self.vmax if self.vmax is not None else max(vals)
        if vmax <= vmin:
            vmax = vmin + 1.0

        xd = [round(self.xlim[0], 5), round(self.xlim[1], 5)] if self.xlim else [0.0, float(nx)]
        yd = [round(self.ylim[0], 5), round(self.ylim[1], 5)] if self.ylim else [0.0, float(ny)]
        zd = [round(self.zlim[0], 5), round(self.zlim[1], 5)] if self.zlim else [0.0, float(nz)]

        return {
            "shape": [nx, ny, nz],
            "active_count": len(occupied),
            "voxels": voxels_out,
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
                "kind": "voxels",
                "edgecolor": self.edgecolor,
                "alpha": self.alpha,
                "gap": self.gap,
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
        return {"id": self.id, "kind": "voxels", **fr}


def voxels(
    filled: Any,
    *,
    facecolors: Any = None,
    edgecolor: str | None = None,
    cmap: str = "viridis",
    color: str | None = None,
    alpha: float = 0.95,
    gap: float = 0.0,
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
    azim: float = -52.0,
    projection: str = "persp",
    show_grid: bool = True,
    card_title: str = "",
    description: str = "",
    title: str = "",
    subtitle: str = "",
    size: tuple[int, int] = (740, 480),
    theme: str = "dark",
) -> Voxels:
    """Create a standalone `Voxels` 3D volumetric chart."""
    return Voxels(
        filled,
        facecolors=facecolors,
        edgecolor=edgecolor,
        cmap=cmap,
        color=color,
        alpha=alpha,
        gap=gap,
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


def _collect_voxel_faces(
    cell: Mapping[str, Any],
    proj_data: Any,
    bx: float,
    by: float,
    bz: float,
) -> list[tuple[float, list[tuple[float, float]], str, str]]:
    vox_list = cell.get("voxels") or []
    cmap_name = str(cell.get("cmap", "viridis"))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    edge_ov = cell.get("edgecolor")
    half_g = 0.5 * float(cell.get("gap", 0.0))

    sorted_vox: list[tuple[float, list[Any]]] = []
    for vx in vox_list:
        _, _, depth = proj_data(float(vx[0]) + 0.5, float(vx[1]) + 0.5, float(vx[2]) + 0.5)
        sorted_vox.append((depth, vx))
    sorted_vox.sort(key=lambda it: it[0], reverse=True)

    faces_out: list[tuple[float, list[tuple[float, float]], str, str]] = []
    for depth, vx in sorted_vox:
        ix, iy, iz = float(vx[0]), float(vx[1]), float(vx[2])
        mask = int(vx[3])
        val = float(vx[4])
        c_ov = vx[5]
        x0, x1 = ix + half_g, ix + 1.0 - half_g
        y0, y1 = iy + half_g, iy + 1.0 - half_g
        z0, z1 = iz + half_g, iz + 1.0 - half_g

        base_hex = str(c_ov) if c_ov else sample_field_colormap_hex(max(0.0, min(1.0, (val - vmin) / v_span)), cmap_name)
        edge_hex = str(edge_ov) if edge_ov else shade_hex_color(base_hex, 0.48)

        # Perspective-exact outward-CCW 6-face test combined with 6-bit neighbor occlusion mask
        six_faces = (
            (1, [(x0, y1, z0), (x0, y0, z0), (x0, y0, z1), (x0, y1, z1)], 0.88),   # -X
            (2, [(x1, y0, z0), (x1, y1, z0), (x1, y1, z1), (x1, y0, z1)], 0.84),   # +X
            (4, [(x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1)], 0.74),   # -Y
            (8, [(x1, y1, z0), (x0, y1, z0), (x0, y1, z1), (x1, y1, z1)], 0.68),   # +Y
            (16, [(x0, y0, z0), (x0, y1, z0), (x1, y1, z0), (x1, y0, z0)], 0.62),  # -Z
            (32, [(x0, y0, z1), (x1, y0, z1), (x1, y1, z1), (x0, y1, z1)], 1.08),  # +Z
        )
        for bit, corners, shade in six_faces:
            if not (mask & bit):
                continue
            q = [proj_data(c[0], c[1], c[2])[:2] for c in corners]
            cross = (q[1][0] - q[0][0]) * (q[2][1] - q[0][1]) - (q[1][1] - q[0][1]) * (q[2][0] - q[0][0])
            if cross < -1e-4:
                faces_out.append((depth, q, shade_hex_color(base_hex, shade), edge_hex))

    return faces_out


def _render_voxels_pillow(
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
        faces = _collect_voxel_faces(cell, fr.proj_data, fr.bx, fr.by, fr.bz)
        for _d, pts, fcol, ecol in faces:
            fr.tdraw.polygon(pts, fill=fr.rgba(fcol, alpha), outline=fr.rgba(ecol, min(1.0, alpha * 0.82)))

    render_space3d_pillow_scaffold(tdraw, cell, cs, cw_i, ch_i, rw, rh, fscale, s, helpers, draw_scene=_draw)


def _render_voxels_svg(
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
        faces = _collect_voxel_faces(cell, fr.proj_data, fr.bx, fr.by, fr.bz)
        for _d, pts, fcol, ecol in faces:
            pstr = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in pts)
            parts.append(
                f'  <polygon points="{pstr}" fill="{fcol}" fill-opacity="{alpha:.2f}" '
                f'stroke="{ecol}" stroke-opacity="{min(1.0, alpha * 0.82):.2f}" stroke-width="0.7" stroke-linejoin="round" />'
            )
        return parts

    return render_space3d_svg_scaffold(cell, cs, rx, ry, rw, rh, cbar_prefix="vox", draw_scene=_draw)


def _render_voxels_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    vox_list = cell.get("voxels") or []
    cmap_name = str(cell.get("cmap", "viridis"))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    pts_3d: list[tuple[float, float, float, str]] = []
    for vx in vox_list:
        col = str(vx[5]) if vx[5] else sample_field_colormap_hex(max(0.0, min(1.0, (float(vx[4]) - vmin) / v_span)), cmap_name)
        pts_3d.append((float(vx[0]) + 0.5, float(vx[1]) + 0.5, float(vx[2]) + 0.5, col))
    shp = cell.get("shape") or [0, 0, 0]
    return render_space3d_braille_tui(
        cell,
        inner_w,
        inner_h,
        helpers,
        summary_tag=f"voxels {shp[0]}x{shp[1]}x{shp[2]} · {cell.get('active_count', len(vox_list))}",
        points_3d=pts_3d,
    )


register_chart_renderers(
    "voxels",
    pillow=_render_voxels_pillow,
    svg=_render_voxels_svg,
    tui=_render_voxels_tui,
)
