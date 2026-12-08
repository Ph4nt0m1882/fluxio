"""Shared composition scaffolds for 3D (`Space3D`) Pillow, SVG, and Braille TUI renderers."""

from __future__ import annotations

import html
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from PIL import ImageDraw

from ..theme import MONOSPACE_STACK, hex_to_rgb
from ._field2d_render import ansi_fg
from .families import (
    compute_axis_ticks,
    format_tick_number,
    project_space3d_point,
    sample_field_colormap_hex,
)
from .plot import _truncate_text_pillow


def compute_space3d_viewport(
    ax_x: float,
    ax_y: float,
    ax_w: float,
    ax_h: float,
) -> tuple[float, float, float]:
    """Return `(cx, cy, scale)` fitting `[-0.5, 0.5]^3` and outer labels inside `(ax_x, ax_y, ax_w, ax_h)`."""
    cx = ax_x + ax_w * 0.52
    cy = ax_y + ax_h * 0.50
    scale = max(24.0, 0.58 * min(ax_w, ax_h))
    return cx, cy, scale


def resolve_space3d_bounds(
    cell: Mapping[str, Any],
) -> tuple[float, float, float, float, float, float]:
    xd = cell.get("x_domain") or cell.get("xlim") or [0.0, 1.0]
    yd = cell.get("y_domain") or cell.get("ylim") or [0.0, 1.0]
    zd = cell.get("z_domain") or cell.get("zlim") or [0.0, 1.0]
    x0, x1 = float(xd[0]), float(xd[1])
    y0, y1 = float(yd[0]), float(yd[1])
    z0, z1 = float(zd[0]), float(zd[1])
    if x1 <= x0:
        x1 = x0 + 1.0
    if y1 <= y0:
        y1 = y0 + 1.0
    if z1 <= z0:
        z1 = z0 + 1.0
    return x0, x1, y0, y1, z0, z1


def compute_back_corner(elev_deg: float, azim_deg: float) -> tuple[float, float, float]:
    """Return `(bx, by, bz)` in `{-0.5, +0.5}^3` representing the farthest cube corner from camera."""
    _, _, cz_xlo = project_space3d_point(-0.5, 0.0, 0.0, 0.0, 0.0, 1.0, elev_deg, azim_deg, 0.0)
    _, _, cz_xhi = project_space3d_point(0.5, 0.0, 0.0, 0.0, 0.0, 1.0, elev_deg, azim_deg, 0.0)
    _, _, cz_ylo = project_space3d_point(0.0, -0.5, 0.0, 0.0, 0.0, 1.0, elev_deg, azim_deg, 0.0)
    _, _, cz_yhi = project_space3d_point(0.0, 0.5, 0.0, 0.0, 0.0, 1.0, elev_deg, azim_deg, 0.0)
    _, _, cz_zlo = project_space3d_point(0.0, 0.0, -0.5, 0.0, 0.0, 1.0, elev_deg, azim_deg, 0.0)
    _, _, cz_zhi = project_space3d_point(0.0, 0.0, 0.5, 0.0, 0.0, 1.0, elev_deg, azim_deg, 0.0)
    bx = -0.5 if cz_xlo >= cz_xhi else 0.5
    by = -0.5 if cz_ylo >= cz_yhi else 0.5
    bz = -0.5 if cz_zlo >= cz_zhi else 0.5
    return bx, by, bz


def lambert_shade_factor(
    p0: tuple[float, float, float],
    p1: tuple[float, float, float],
    p2: tuple[float, float, float],
    ambient: float = 0.66,
    diffuse: float = 0.44,
) -> float:
    """Compute directional Lambert brightness factor for a 3D triangle in normalized cube space."""
    ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
    vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
    nx = uy * vz - uz * vy
    ny = uz * vx - ux * vz
    nz = ux * vy - uy * vx
    norm = math.sqrt(nx * nx + ny * ny + nz * nz)
    if norm < 1e-12:
        return 1.0
    nx /= norm
    ny /= norm
    nz /= norm
    if nz < 0:
        nx, ny, nz = -nx, -ny, -nz
    # Warm top-front-left directional key light
    lx, ly, lz = -0.42, -0.52, 0.74
    dot = max(0.0, nx * lx + ny * ly + nz * lz)
    return ambient + diffuse * dot


@dataclass
class Space3DPillowFrame:
    tdraw: ImageDraw.ImageDraw
    cell: Mapping[str, Any]
    cs: Mapping[str, Any]
    rgba: Callable[[str, float], tuple[int, int, int, int]]
    cw_i: int
    ch_i: int
    ax_x: float
    ax_y: float
    ax_w: float
    ax_h: float
    cx: float
    cy: float
    scale: float
    fscale: float
    s: float
    elev: float
    azim: float
    persp: float
    is_rev: bool
    is_mono: bool
    cmap_name: str
    ink_hex: str
    ink_op: float
    txt_hex: str
    txt_op: float
    f_hdr: Any
    f_tick: Any
    f_axis: Any
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float
    z_max: float
    vmin: float
    vmax: float
    bx: float
    by: float
    bz: float
    norm_x: Callable[[float], float]
    norm_y: Callable[[float], float]
    norm_z: Callable[[float], float]
    proj_norm: Callable[[float, float, float], tuple[float, float, float]]
    proj_data: Callable[[float, float, float], tuple[float, float, float]]


@dataclass
class Space3DSvgFrame:
    cell: Mapping[str, Any]
    cs: Mapping[str, Any]
    rx: float
    ry: float
    rw: float
    rh: float
    ax_x: float
    ax_y: float
    ax_w: float
    ax_h: float
    cx: float
    cy: float
    scale: float
    fscale: float
    elev: float
    azim: float
    persp: float
    is_rev: bool
    is_mono: bool
    cell_font: str
    cmap_name: str
    ink_hex: str
    ink_op: float
    txt_hex: str
    txt_op: float
    x_min: float
    x_max: float
    y_min: float
    y_max: float
    z_min: float
    z_max: float
    vmin: float
    vmax: float
    bx: float
    by: float
    bz: float
    norm_x: Callable[[float], float]
    norm_y: Callable[[float], float]
    norm_z: Callable[[float], float]
    proj_norm: Callable[[float, float, float], tuple[float, float, float]]
    proj_data: Callable[[float, float, float], tuple[float, float, float]]


def _outward_offset(
    px: float,
    py: float,
    cx: float,
    cy: float,
    dist: float,
) -> tuple[float, float]:
    dx = px - cx
    dy = py - cy
    mag = math.hypot(dx, dy)
    if mag < 1e-6:
        return (px, py + dist)
    return (px + (dx / mag) * dist, py + (dy / mag) * dist)


def render_space3d_pillow_scaffold(
    tdraw: ImageDraw.ImageDraw,
    cell: Mapping[str, Any],
    cs: Mapping[str, Any],
    cw_i: int,
    ch_i: int,
    rw: float,
    rh: float,
    fscale: float,
    s: float,
    helpers: Mapping[str, Any],
    *,
    draw_scene: Callable[[Space3DPillowFrame], None],
) -> None:
    """Render shared `Space3D` chrome (header, 3 back cube walls, ticks, scene, colorbar) onto Pillow."""
    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    xlabel = str(cell.get("xlabel", "X")).strip()
    ylabel = str(cell.get("ylabel", "Y")).strip()
    zlabel = str(cell.get("zlabel", "Z")).strip()
    cmap_name = str(cell.get("cmap", "viridis"))
    show_cbar = bool(cell.get("colorbar", False))
    elev = float(cell.get("elev", 26.0))
    azim = float(cell.get("azim", -58.0))
    persp = 0.18 if str(cell.get("projection", "persp")) == "persp" else 0.0

    ink_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    txt_op = float(cs["text_opacity"])

    f_hdr = load_font(int(round(14.0 * fscale * s)), bold=True, mono=is_mono)
    f_tick = load_font(int(round(9.5 * fscale * s)), bold=False, mono=is_mono)
    f_axis = load_font(int(round(11.0 * fscale * s)), bold=True, mono=is_mono)

    pad_x = 20.0 * s
    top_pad = (36.0 if has_header else 14.0) * fscale * s
    bot_pad = 18.0 * fscale * s

    if label:
        fit = _truncate_text_pillow(tdraw, label, f_hdr, cw_i - pad_x * 2.0)
        tdraw.text((pad_x, 13.0 * fscale * s), fit, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    x_min, x_max, y_min, y_max, z_min, z_max = resolve_space3d_bounds(cell)
    vmin = float(cell["vmin"]) if cell.get("vmin") is not None else z_min
    vmax = float(cell["vmax"]) if cell.get("vmax") is not None else z_max
    if vmax <= vmin:
        vmax = vmin + 1.0

    x_ticks = [t for t in compute_axis_ticks(x_min, x_max, 4) if x_min - 1e-6 <= t <= x_max + 1e-6]
    y_ticks = [t for t in compute_axis_ticks(y_min, y_max, 4) if y_min - 1e-6 <= t <= y_max + 1e-6]
    z_ticks = [t for t in compute_axis_ticks(z_min, z_max, 4) if z_min - 1e-6 <= t <= z_max + 1e-6]
    cb_ticks = [t for t in compute_axis_ticks(vmin, vmax, 4) if vmin - 1e-6 <= t <= vmax + 1e-6]

    max_cb_w = max((tdraw.textlength(format_tick_number(t), font=f_tick) for t in cb_ticks), default=18.0 * s)
    left_pad = 22.0 * fscale * s
    cbar_reserve = (24.0 * fscale * s + max_cb_w + 16.0 * s) if show_cbar else 16.0 * s

    ax_x = left_pad
    ax_y = top_pad
    ax_w = max(40.0 * s, cw_i - left_pad - cbar_reserve)
    ax_h = max(40.0 * s, ch_i - top_pad - bot_pad)
    cx, cy, scale = compute_space3d_viewport(ax_x, ax_y, ax_w, ax_h)

    x_span = max(1e-12, x_max - x_min)
    y_span = max(1e-12, y_max - y_min)
    z_span = max(1e-12, z_max - z_min)

    def norm_x(xv: float) -> float:
        return (xv - x_min) / x_span - 0.5

    def norm_y(yv: float) -> float:
        return (yv - y_min) / y_span - 0.5

    def norm_z(zv: float) -> float:
        return (zv - z_min) / z_span - 0.5

    def proj_norm(nx: float, ny: float, nz: float) -> tuple[float, float, float]:
        return project_space3d_point(nx, ny, nz, cx, cy, scale, elev, azim, persp)

    def proj_data(xv: float, yv: float, zv: float) -> tuple[float, float, float]:
        return proj_norm(norm_x(xv), norm_y(yv), norm_z(zv))

    bx, by, bz = compute_back_corner(elev, azim)

    # 1. Back-facing cube walls & grid
    if not cs.get("no_bg"):
        wall_hex = str(cs["reverse_ink"]) if is_rev else "#94a3b8"
        walls = [
            ([(-0.5, -0.5, bz), (0.5, -0.5, bz), (0.5, 0.5, bz), (-0.5, 0.5, bz)], 0.06),
            ([(-0.5, by, -0.5), (0.5, by, -0.5), (0.5, by, 0.5), (-0.5, by, 0.5)], 0.045),
            ([(bx, -0.5, -0.5), (bx, 0.5, -0.5), (bx, 0.5, 0.5), (bx, -0.5, 0.5)], 0.035),
        ]
        lw_wall = max(1, int(round(1.0 * s)))
        for corners, fill_op in walls:
            pts = [(proj_norm(c[0], c[1], c[2])[0], proj_norm(c[0], c[1], c[2])[1]) for c in corners]
            tdraw.polygon(pts, fill=rgba(wall_hex, fill_op), outline=rgba(ink_hex, 0.24))

        if cell.get("grid", True):
            g_col = rgba(ink_hex, 0.14)
            lw_g = max(1, int(round(0.8 * s)))
            for xt in x_ticks:
                nx = norm_x(xt)
                p0 = proj_norm(nx, -0.5, bz)
                p1 = proj_norm(nx, by, bz)
                p2 = proj_norm(nx, by, -bz)
                tdraw.line([(p0[0], p0[1]), (p1[0], p1[1]), (p2[0], p2[1])], fill=g_col, width=lw_g)
            for yt in y_ticks:
                ny = norm_y(yt)
                p0 = proj_norm(-0.5, ny, bz)
                p1 = proj_norm(bx, ny, bz)
                p2 = proj_norm(bx, ny, -bz)
                tdraw.line([(p0[0], p0[1]), (p1[0], p1[1]), (p2[0], p2[1])], fill=g_col, width=lw_g)
            for zt in z_ticks:
                nz = norm_z(zt)
                p0 = proj_norm(-bx, by, nz)
                p1 = proj_norm(bx, by, nz)
                p2 = proj_norm(bx, -by, nz)
                tdraw.line([(p0[0], p0[1]), (p1[0], p1[1]), (p2[0], p2[1])], fill=g_col, width=lw_g)

    # 2. Outer silhouette axis spines + ticks + labels
    lw_ax = max(1, int(round(1.2 * s)))
    ax_col = rgba(ink_hex, 0.45)
    # X front-floor edge
    tdraw.line(
        [proj_norm(-0.5, -by, bz)[:2], proj_norm(0.5, -by, bz)[:2]],
        fill=ax_col,
        width=lw_ax,
    )
    x_cat = cell.get("xticklabels")
    if x_cat:
        n_xc = len(x_cat)
        for i_c, lbl in enumerate(x_cat):
            nx = -0.5 + (i_c + 0.5) / max(1, n_xc)
            px, py, _ = proj_norm(nx, -by, bz)
            tx, ty = _outward_offset(px, py, cx, cy, 11.0 * fscale * s)
            tdraw.text((tx, ty), str(lbl), fill=rgba(ink_hex, ink_op * 0.92), font=f_tick, anchor="mm")
    else:
        for xt in x_ticks:
            nx = norm_x(xt)
            px, py, _ = proj_norm(nx, -by, bz)
            rx_i, ry_i, _ = proj_norm(nx, 0.0, bz)
            tx, ty = _outward_offset(px, py, rx_i, ry_i, 12.0 * fscale * s)
            tdraw.text((tx, ty), format_tick_number(xt), fill=rgba(ink_hex, ink_op * 0.92), font=f_tick, anchor="mm")
    if xlabel:
        px, py, _ = proj_norm(0.0, -by, bz)
        rx_i, ry_i, _ = proj_norm(0.0, 0.0, bz)
        tx, ty = _outward_offset(px, py, rx_i, ry_i, 25.0 * fscale * s)
        tdraw.text((tx, ty), xlabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.08)), font=f_axis, anchor="mm")

    # Y front-floor edge
    tdraw.line(
        [proj_norm(-bx, -0.5, bz)[:2], proj_norm(-bx, 0.5, bz)[:2]],
        fill=ax_col,
        width=lw_ax,
    )
    y_cat = cell.get("yticklabels")
    if y_cat:
        n_yc = len(y_cat)
        for i_c, lbl in enumerate(y_cat):
            ny = -0.5 + (i_c + 0.5) / max(1, n_yc)
            px, py, _ = proj_norm(-bx, ny, bz)
            rx_i, ry_i, _ = proj_norm(0.0, ny, bz)
            tx, ty = _outward_offset(px, py, rx_i, ry_i, 12.0 * fscale * s)
            tdraw.text((tx, ty), str(lbl), fill=rgba(ink_hex, ink_op * 0.92), font=f_tick, anchor="mm")
    else:
        for yt in y_ticks:
            ny = norm_y(yt)
            px, py, _ = proj_norm(-bx, ny, bz)
            rx_i, ry_i, _ = proj_norm(0.0, ny, bz)
            tx, ty = _outward_offset(px, py, rx_i, ry_i, 12.0 * fscale * s)
            tdraw.text((tx, ty), format_tick_number(yt), fill=rgba(ink_hex, ink_op * 0.92), font=f_tick, anchor="mm")
    if ylabel:
        px, py, _ = proj_norm(-bx, 0.0, bz)
        rx_i, ry_i, _ = proj_norm(0.0, 0.0, bz)
        tx, ty = _outward_offset(px, py, rx_i, ry_i, 25.0 * fscale * s)
        tdraw.text((tx, ty), ylabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.08)), font=f_axis, anchor="mm")

    # Z leftmost outer vertical silhouette edge
    cand_a = (-bx, by)
    cand_b = (bx, -by)
    pa_x = proj_norm(cand_a[0], cand_a[1], 0.0)[0]
    pb_x = proj_norm(cand_b[0], cand_b[1], 0.0)[0]
    zx_n, zy_n = cand_a if pa_x <= pb_x else cand_b
    tdraw.line(
        [proj_norm(zx_n, zy_n, -0.5)[:2], proj_norm(zx_n, zy_n, 0.5)[:2]],
        fill=ax_col,
        width=lw_ax,
    )
    for zt in z_ticks:
        px, py, _ = proj_norm(zx_n, zy_n, norm_z(zt))
        tdraw.text((px - 6.0 * s, py), format_tick_number(zt), fill=rgba(ink_hex, ink_op * 0.92), font=f_tick, anchor="rm")
    if zlabel:
        px, py, _ = proj_norm(zx_n, zy_n, 0.56)
        tdraw.text((px, py - 2.0 * s), zlabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.08)), font=f_axis, anchor="mb")

    # 3. Concrete 3D scene
    frame = Space3DPillowFrame(
        tdraw=tdraw,
        cell=cell,
        cs=cs,
        rgba=rgba,
        cw_i=cw_i,
        ch_i=ch_i,
        ax_x=ax_x,
        ax_y=ax_y,
        ax_w=ax_w,
        ax_h=ax_h,
        cx=cx,
        cy=cy,
        scale=scale,
        fscale=fscale,
        s=s,
        elev=elev,
        azim=azim,
        persp=persp,
        is_rev=is_rev,
        is_mono=is_mono,
        cmap_name=cmap_name,
        ink_hex=ink_hex,
        ink_op=ink_op,
        txt_hex=txt_hex,
        txt_op=txt_op,
        f_hdr=f_hdr,
        f_tick=f_tick,
        f_axis=f_axis,
        x_min=x_min,
        x_max=x_max,
        y_min=y_min,
        y_max=y_max,
        z_min=z_min,
        z_max=z_max,
        vmin=vmin,
        vmax=vmax,
        bx=bx,
        by=by,
        bz=bz,
        norm_x=norm_x,
        norm_y=norm_y,
        norm_z=norm_z,
        proj_norm=proj_norm,
        proj_data=proj_data,
    )
    draw_scene(frame)

    # 4. Optional colorbar
    if show_cbar:
        v_span = max(1e-12, vmax - vmin)
        cb_x = ax_x + ax_w + 10.0 * fscale * s
        cb_w = max(8.0 * s, 10.0 * fscale * s)
        cb_y = ax_y + 10.0 * s
        cb_h = max(30.0 * s, ax_h - 20.0 * s)
        steps_cb = max(24, int(round(cb_h)))
        for row_i in range(steps_cb):
            frac = 1.0 - (row_i + 0.5) / steps_cb
            y_top = cb_y + (row_i / steps_cb) * cb_h
            y_bot = cb_y + ((row_i + 1) / steps_cb) * cb_h
            col_cb = sample_field_colormap_hex(frac, cmap_name)
            tdraw.rectangle([cb_x, y_top, cb_x + cb_w, y_bot], fill=rgba(col_cb, 1.0))
        tdraw.rectangle([cb_x, cb_y, cb_x + cb_w, cb_y + cb_h], outline=rgba(ink_hex, 0.36), width=max(1, int(round(s))))
        for ct in cb_ticks:
            cn = max(0.0, min(1.0, (ct - vmin) / v_span))
            zy = cb_y + cb_h - cn * cb_h
            tdraw.text((cb_x + cb_w + 5.0 * s, zy), format_tick_number(ct), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="lm")
        cb_lbl = str(cell.get("colorbar_label", "")).strip()
        if cb_lbl:
            tdraw.text((cb_x + cb_w * 0.5, cb_y - 5.0 * s), cb_lbl, fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mb")


def render_space3d_svg_scaffold(
    cell: Mapping[str, Any],
    cs: Mapping[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
    *,
    cbar_prefix: str,
    draw_scene: Callable[[Space3DSvgFrame], list[str]],
) -> list[str]:
    """Render shared `Space3D` chrome (header, 3 back walls, ticks, scene, SVG colorbar) into vector markup."""
    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    cell_font = html.escape(MONOSPACE_STACK if is_mono else cs["font"], quote=True)
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    xlabel = str(cell.get("xlabel", "X")).strip()
    ylabel = str(cell.get("ylabel", "Y")).strip()
    zlabel = str(cell.get("zlabel", "Z")).strip()
    cmap_name = str(cell.get("cmap", "viridis"))
    show_cbar = bool(cell.get("colorbar", False))
    elev = float(cell.get("elev", 26.0))
    azim = float(cell.get("azim", -58.0))
    persp = 0.18 if str(cell.get("projection", "persp")) == "persp" else 0.0

    ink_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    txt_op = float(cs["text_opacity"])

    out: list[str] = []
    if label:
        out.append(
            f'  <text x="{rx + 20.0:.1f}" y="{ry + 25.0 * fscale:.1f}" '
            f'fill="{txt_hex}" fill-opacity="{txt_op:.2f}" font-family="{cell_font}" '
            f'font-size="{14.0 * fscale:.1f}" font-weight="700">{html.escape(label)}</text>'
        )

    top_pad = (36.0 if has_header else 14.0) * fscale
    bot_pad = 18.0 * fscale
    left_pad = 22.0 * fscale
    cbar_reserve = 58.0 * fscale if show_cbar else 16.0

    ax_x = rx + left_pad
    ax_y = ry + top_pad
    ax_w = max(40.0, rw - left_pad - cbar_reserve)
    ax_h = max(40.0, rh - top_pad - bot_pad)
    cx, cy, scale = compute_space3d_viewport(ax_x, ax_y, ax_w, ax_h)

    x_min, x_max, y_min, y_max, z_min, z_max = resolve_space3d_bounds(cell)
    vmin = float(cell["vmin"]) if cell.get("vmin") is not None else z_min
    vmax = float(cell["vmax"]) if cell.get("vmax") is not None else z_max
    if vmax <= vmin:
        vmax = vmin + 1.0

    x_ticks = [t for t in compute_axis_ticks(x_min, x_max, 4) if x_min - 1e-6 <= t <= x_max + 1e-6]
    y_ticks = [t for t in compute_axis_ticks(y_min, y_max, 4) if y_min - 1e-6 <= t <= y_max + 1e-6]
    z_ticks = [t for t in compute_axis_ticks(z_min, z_max, 4) if z_min - 1e-6 <= t <= z_max + 1e-6]
    cb_ticks = [t for t in compute_axis_ticks(vmin, vmax, 4) if vmin - 1e-6 <= t <= vmax + 1e-6]

    x_span = max(1e-12, x_max - x_min)
    y_span = max(1e-12, y_max - y_min)
    z_span = max(1e-12, z_max - z_min)

    def norm_x(xv: float) -> float:
        return (xv - x_min) / x_span - 0.5

    def norm_y(yv: float) -> float:
        return (yv - y_min) / y_span - 0.5

    def norm_z(zv: float) -> float:
        return (zv - z_min) / z_span - 0.5

    def proj_norm(nx: float, ny: float, nz: float) -> tuple[float, float, float]:
        return project_space3d_point(nx, ny, nz, cx, cy, scale, elev, azim, persp)

    def proj_data(xv: float, yv: float, zv: float) -> tuple[float, float, float]:
        return proj_norm(norm_x(xv), norm_y(yv), norm_z(zv))

    bx, by, bz = compute_back_corner(elev, azim)

    if not cs.get("no_bg"):
        wall_hex = str(cs["reverse_ink"]) if is_rev else "#94a3b8"
        walls = [
            ([(-0.5, -0.5, bz), (0.5, -0.5, bz), (0.5, 0.5, bz), (-0.5, 0.5, bz)], 0.06),
            ([(-0.5, by, -0.5), (0.5, by, -0.5), (0.5, by, 0.5), (-0.5, by, 0.5)], 0.045),
            ([(bx, -0.5, -0.5), (bx, 0.5, -0.5), (bx, 0.5, 0.5), (bx, -0.5, 0.5)], 0.035),
        ]
        for corners, fill_op in walls:
            pts_str = " ".join(f"{proj_norm(c[0], c[1], c[2])[0]:.1f},{proj_norm(c[0], c[1], c[2])[1]:.1f}" for c in corners)
            out.append(
                f'  <polygon points="{pts_str}" fill="{wall_hex}" fill-opacity="{fill_op:.3f}" '
                f'stroke="{ink_hex}" stroke-opacity="0.24" stroke-width="1" />'
            )

        if cell.get("grid", True):
            for xt in x_ticks:
                nx = norm_x(xt)
                pts = [proj_norm(nx, -0.5, bz), proj_norm(nx, by, bz), proj_norm(nx, by, -bz)]
                pstr = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in pts)
                out.append(f'  <polyline points="{pstr}" fill="none" stroke="{ink_hex}" stroke-opacity="0.14" stroke-width="0.8" />')
            for yt in y_ticks:
                ny = norm_y(yt)
                pts = [proj_norm(-0.5, ny, bz), proj_norm(bx, ny, bz), proj_norm(bx, ny, -bz)]
                pstr = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in pts)
                out.append(f'  <polyline points="{pstr}" fill="none" stroke="{ink_hex}" stroke-opacity="0.14" stroke-width="0.8" />')
            for zt in z_ticks:
                nz = norm_z(zt)
                pts = [proj_norm(-bx, by, nz), proj_norm(bx, by, nz), proj_norm(bx, -by, nz)]
                pstr = " ".join(f"{p[0]:.1f},{p[1]:.1f}" for p in pts)
                out.append(f'  <polyline points="{pstr}" fill="none" stroke="{ink_hex}" stroke-opacity="0.14" stroke-width="0.8" />')

    tick_fs = 9.5 * fscale
    axis_fs = 11.0 * fscale
    for xt in x_ticks:
        nx = norm_x(xt)
        px, py, _ = proj_norm(nx, -by, bz)
        rx_i, ry_i, _ = proj_norm(nx, 0.0, bz)
        tx, ty = _outward_offset(px, py, rx_i, ry_i, 12.0 * fscale)
        out.append(
            f'  <text x="{tx:.1f}" y="{ty + tick_fs * 0.35:.1f}" text-anchor="middle" '
            f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" font-size="{tick_fs:.1f}">'
            f'{html.escape(format_tick_number(xt))}</text>'
        )
    if xlabel:
        px, py, _ = proj_norm(0.0, -by, bz)
        rx_i, ry_i, _ = proj_norm(0.0, 0.0, bz)
        tx, ty = _outward_offset(px, py, rx_i, ry_i, 25.0 * fscale)
        out.append(
            f'  <text x="{tx:.1f}" y="{ty + axis_fs * 0.35:.1f}" text-anchor="middle" '
            f'fill="{ink_hex}" fill-opacity="{min(1.0, ink_op + 0.08):.2f}" font-family="{cell_font}" '
            f'font-size="{axis_fs:.1f}" font-weight="700">{html.escape(xlabel)}</text>'
        )

    for yt in y_ticks:
        ny = norm_y(yt)
        px, py, _ = proj_norm(-bx, ny, bz)
        rx_i, ry_i, _ = proj_norm(0.0, ny, bz)
        tx, ty = _outward_offset(px, py, rx_i, ry_i, 12.0 * fscale)
        out.append(
            f'  <text x="{tx:.1f}" y="{ty + tick_fs * 0.35:.1f}" text-anchor="middle" '
            f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" font-size="{tick_fs:.1f}">'
            f'{html.escape(format_tick_number(yt))}</text>'
        )
    if ylabel:
        px, py, _ = proj_norm(-bx, 0.0, bz)
        rx_i, ry_i, _ = proj_norm(0.0, 0.0, bz)
        tx, ty = _outward_offset(px, py, rx_i, ry_i, 25.0 * fscale)
        out.append(
            f'  <text x="{tx:.1f}" y="{ty + axis_fs * 0.35:.1f}" text-anchor="middle" '
            f'fill="{ink_hex}" fill-opacity="{min(1.0, ink_op + 0.08):.2f}" font-family="{cell_font}" '
            f'font-size="{axis_fs:.1f}" font-weight="700">{html.escape(ylabel)}</text>'
        )

    cand_a = (-bx, by)
    cand_b = (bx, -by)
    zx_n, zy_n = cand_a if proj_norm(cand_a[0], cand_a[1], 0.0)[0] <= proj_norm(cand_b[0], cand_b[1], 0.0)[0] else cand_b
    for zt in z_ticks:
        px, py, _ = proj_norm(zx_n, zy_n, norm_z(zt))
        out.append(
            f'  <text x="{px - 6.0:.1f}" y="{py + tick_fs * 0.35:.1f}" text-anchor="end" '
            f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" font-size="{tick_fs:.1f}">'
            f'{html.escape(format_tick_number(zt))}</text>'
        )
    if zlabel:
        px, py, _ = proj_norm(zx_n, zy_n, 0.56)
        out.append(
            f'  <text x="{px:.1f}" y="{py:.1f}" text-anchor="middle" '
            f'fill="{ink_hex}" fill-opacity="{min(1.0, ink_op + 0.08):.2f}" font-family="{cell_font}" '
            f'font-size="{axis_fs:.1f}" font-weight="700">{html.escape(zlabel)}</text>'
        )

    frame = Space3DSvgFrame(
        cell=cell,
        cs=cs,
        rx=rx,
        ry=ry,
        rw=rw,
        rh=rh,
        ax_x=ax_x,
        ax_y=ax_y,
        ax_w=ax_w,
        ax_h=ax_h,
        cx=cx,
        cy=cy,
        scale=scale,
        fscale=fscale,
        elev=elev,
        azim=azim,
        persp=persp,
        is_rev=is_rev,
        is_mono=is_mono,
        cell_font=cell_font,
        cmap_name=cmap_name,
        ink_hex=ink_hex,
        ink_op=ink_op,
        txt_hex=txt_hex,
        txt_op=txt_op,
        x_min=x_min,
        x_max=x_max,
        y_min=y_min,
        y_max=y_max,
        z_min=z_min,
        z_max=z_max,
        vmin=vmin,
        vmax=vmax,
        bx=bx,
        by=by,
        bz=bz,
        norm_x=norm_x,
        norm_y=norm_y,
        norm_z=norm_z,
        proj_norm=proj_norm,
        proj_data=proj_data,
    )
    out.extend(draw_scene(frame))

    if show_cbar:
        grad_id = f"{cbar_prefix}_{html.escape(str(cell.get('id', 'c')), quote=True)}"
        stops = []
        for idx_s in range(9):
            frac = idx_s / 8.0
            s_hex = sample_field_colormap_hex(1.0 - frac, cmap_name)
            stops.append(f'<stop offset="{frac * 100:.1f}%" stop-color="{s_hex}" />')
        out.append(
            f'  <defs><linearGradient id="{grad_id}" x1="0" y1="0" x2="0" y2="1">'
            + "".join(stops)
            + "</linearGradient></defs>"
        )
        cb_x = ax_x + ax_w + 10.0 * fscale
        cb_w = 10.0 * fscale
        cb_y = ax_y + 10.0
        cb_h = max(30.0, ax_h - 20.0)
        out.append(
            f'  <rect x="{cb_x:.1f}" y="{cb_y:.1f}" width="{cb_w:.1f}" height="{cb_h:.1f}" '
            f'fill="url(#{grad_id})" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1" />'
        )
        v_span = max(1e-12, vmax - vmin)
        for ct in cb_ticks:
            cn = max(0.0, min(1.0, (ct - vmin) / v_span))
            zy = cb_y + cb_h - cn * cb_h
            out.append(
                f'  <text x="{cb_x + cb_w + 5.0:.1f}" y="{zy + tick_fs * 0.35:.1f}" '
                f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" font-size="{tick_fs:.1f}">'
                f'{html.escape(format_tick_number(ct))}</text>'
            )
    return out


_BRAILLE_BITS = (
    (0x01, 0x08),
    (0x02, 0x10),
    (0x04, 0x20),
    (0x40, 0x80),
)


def render_space3d_braille_tui(
    cell: Mapping[str, Any],
    inner_w: int,
    inner_h: int,
    helpers: Mapping[str, Any],
    *,
    summary_tag: str,
    segments_3d: Sequence[tuple[tuple[float, float, float], tuple[float, float, float], str]] = (),
    points_3d: Sequence[tuple[float, float, float, str]] = (),
) -> list[str]:
    """Render any `Space3D` scene into a Z-buffered 2x4 Unicode Braille TrueColor terminal card."""
    ansi = bool(helpers.get("ansi", True))
    cs = cell.get("resolved_style") or {"text": "#f8fafc", "muted": "#94a3b8", "accent": "#38bdf8"}
    rst = "\x1b[0m" if ansi else ""
    muted_c = ansi_fg(str(cs.get("muted", "#94a3b8")), ansi)
    title_c = ansi_fg(str(cs.get("text", "#f8fafc")), ansi, bold=True)

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    raw_hdr = f" {label} [{summary_tag}]"[:inner_w] if label else f" [{summary_tag}]"[:inner_w]
    lines.append(f"{title_c}{raw_hdr:<{inner_w}}{rst}" if ansi else f"{raw_hdr:<{inner_w}}")

    plot_h = max(2, inner_h - len(lines) - 1)
    plot_w = max(6, inner_w - 2)
    bw = plot_w * 2
    bh = plot_h * 4

    masks = [[0] * plot_w for _ in range(plot_h)]
    zbuf = [[1e9] * plot_w for _ in range(plot_h)]
    colors = [[str(cs.get("accent", "#38bdf8"))] * plot_w for _ in range(plot_h)]

    x_min, x_max, y_min, y_max, z_min, z_max = resolve_space3d_bounds(cell)
    x_span = max(1e-12, x_max - x_min)
    y_span = max(1e-12, y_max - y_min)
    z_span = max(1e-12, z_max - z_min)
    elev = float(cell.get("elev", 26.0))
    azim = float(cell.get("azim", -58.0))
    persp = 0.18 if str(cell.get("projection", "persp")) == "persp" else 0.0

    cx = bw * 0.5
    cy = bh * 0.5
    scale = 0.62 * min(bw, bh)

    def proj_pt(xv: float, yv: float, zv: float) -> tuple[float, float, float]:
        nx = (xv - x_min) / x_span - 0.5
        ny = (yv - y_min) / y_span - 0.5
        nz = (zv - z_min) / z_span - 0.5
        return project_space3d_point(nx, ny, nz, cx, cy, scale, elev, azim, persp)

    def plot_subpx(px: float, py: float, depth: float, col: str, is_data: bool = True) -> None:
        ix = int(round(px))
        iy = int(round(py))
        if 0 <= ix < bw and 0 <= iy < bh:
            cx_i = ix // 2
            cy_i = iy // 4
            masks[cy_i][cx_i] |= _BRAILLE_BITS[iy % 4][ix % 2]
            eff_d = depth if is_data else depth + 10.0
            if eff_d < zbuf[cy_i][cx_i]:
                zbuf[cy_i][cx_i] = eff_d
                colors[cy_i][cx_i] = col

    def draw_line_2d(p0: tuple[float, float, float], p1: tuple[float, float, float], col: str, is_data: bool = True) -> None:
        steps = max(2, int(max(abs(p1[0] - p0[0]), abs(p1[1] - p0[1]))))
        for k in range(steps + 1):
            t = k / steps
            plot_subpx(
                p0[0] + t * (p1[0] - p0[0]),
                p0[1] + t * (p1[1] - p0[1]),
                p0[2] + t * (p1[2] - p0[2]),
                col,
                is_data=is_data,
            )

    bx, by, bz = compute_back_corner(elev, azim)
    box_edges = [
        ((-0.5, -0.5, bz), (0.5, -0.5, bz)),
        ((0.5, -0.5, bz), (0.5, 0.5, bz)),
        ((0.5, 0.5, bz), (-0.5, 0.5, bz)),
        ((-0.5, 0.5, bz), (-0.5, -0.5, bz)),
        ((-bx, by, -0.5), (-bx, by, 0.5)),
        ((bx, by, -0.5), (bx, by, 0.5)),
        ((bx, -by, -0.5), (bx, -by, 0.5)),
    ]
    muted_hex = str(cs.get("muted", "#94a3b8"))
    for c0, c1 in box_edges:
        q0 = project_space3d_point(c0[0], c0[1], c0[2], cx, cy, scale, elev, azim, persp)
        q1 = project_space3d_point(c1[0], c1[1], c1[2], cx, cy, scale, elev, azim, persp)
        draw_line_2d(q0, q1, muted_hex, is_data=False)

    for a3, b3, col in segments_3d:
        draw_line_2d(proj_pt(*a3), proj_pt(*b3), col, is_data=True)
    for x3, y3, z3, col in points_3d:
        q = proj_pt(x3, y3, z3)
        plot_subpx(q[0], q[1], q[2], col, is_data=True)

    pad_r = max(0, inner_w - 1 - plot_w)
    for r_i in range(plot_h):
        row_chars = [" "]
        for c_i in range(plot_w):
            m = masks[r_i][c_i]
            if m == 0:
                row_chars.append(" ")
            else:
                ch = chr(0x2800 + m)
                if ansi:
                    rr, gg, bb = hex_to_rgb(colors[r_i][c_i])
                    row_chars.append(f"\x1b[38;2;{rr};{gg};{bb}m{ch}{rst}")
                else:
                    row_chars.append(ch)
        if pad_r > 0:
            row_chars.append(" " * pad_r)
        lines.append("".join(row_chars))

    raw_foot = (
        f" {cell.get('xlabel', 'X')}:[{format_tick_number(x_min)},{format_tick_number(x_max)}] "
        f"{cell.get('ylabel', 'Y')}:[{format_tick_number(y_min)},{format_tick_number(y_max)}] "
        f"{cell.get('zlabel', 'Z')}:[{format_tick_number(z_min)},{format_tick_number(z_max)}]"
    )[:inner_w]
    lines.append(f"{muted_c}{raw_foot:<{inner_w}}{rst}" if ansi else f"{raw_foot:<{inner_w}}")
    while len(lines) < inner_h:
        lines.append(" " * inner_w)
    return lines[:inner_h]
