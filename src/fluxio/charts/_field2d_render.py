"""Shared composition scaffolds for 2D/3D scalar field (`Field2D`) Pillow, SVG, and TUI renderers."""

from __future__ import annotations

import html
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageDraw

from ..theme import MONOSPACE_STACK, hex_to_rgb
from .families import (
    compute_axis_ticks,
    format_tick_number,
    project_field_point_3d,
    sample_field_colormap_hex,
    sample_field_colormap_rgb,
)
from .plot import _truncate_text_pillow


def ansi_rgb_fg(r: int, g: int, b: int) -> str:
    return f"\x1b[38;2;{r};{g};{b}m"


def ansi_rgb_bg(r: int, g: int, b: int) -> str:
    return f"\x1b[48;2;{r};{g};{b}m"


def ansi_fg(hex_color: str, ansi: bool, bold: bool = False) -> str:
    if not ansi:
        return ""
    r, g, b = hex_to_rgb(hex_color)
    return f"\x1b[1;38;2;{r};{g};{b}m" if bold else f"\x1b[38;2;{r};{g};{b}m"


def _resolve_field_domain(
    cell: Mapping[str, Any],
    x_domain: tuple[float, float] | None = None,
    y_domain: tuple[float, float] | None = None,
) -> tuple[float, float, float, float]:
    if x_domain is not None:
        x_min, x_max = float(x_domain[0]), float(x_domain[1])
    elif cell.get("x_domain"):
        xd = cell["x_domain"]
        x_min, x_max = float(xd[0]), float(xd[1])
    elif cell.get("x_edges"):
        xe = cell["x_edges"]
        x_min = float(cell["xmin"]) if cell.get("xmin") is not None else float(xe[0])
        x_max = float(cell["xmax"]) if cell.get("xmax") is not None else float(xe[-1])
    else:
        x_min = float(cell["xmin"]) if cell.get("xmin") is not None else 0.0
        x_max = float(cell["xmax"]) if cell.get("xmax") is not None else 1.0

    if y_domain is not None:
        y_min, y_max = float(y_domain[0]), float(y_domain[1])
    elif cell.get("y_domain"):
        yd = cell["y_domain"]
        y_min, y_max = float(yd[0]), float(yd[1])
    elif cell.get("y_edges"):
        ye = cell["y_edges"]
        y_min = float(cell["ymin"]) if cell.get("ymin") is not None else float(ye[0])
        y_max = float(cell["ymax"]) if cell.get("ymax") is not None else float(ye[-1])
    else:
        y_min = float(cell["ymin"]) if cell.get("ymin") is not None else 0.0
        y_max = float(cell["ymax"]) if cell.get("ymax") is not None else 1.0

    if x_max <= x_min:
        x_max = x_min + 1.0
    if y_max <= y_min:
        y_max = y_min + 1.0
    return x_min, x_max, y_min, y_max


def _compute_field_ticks(
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    vmin: float,
    vmax: float,
    cell: Mapping[str, Any],
) -> tuple[list[float], list[float], list[float]]:
    eps_x = max(1e-9, abs(x_max - x_min) * 1e-6)
    eps_y = max(1e-9, abs(y_max - y_min) * 1e-6)
    eps_z = max(1e-9, abs(vmax - vmin) * 1e-6)
    x_ticks = [
        t
        for t in compute_axis_ticks(x_min, x_max, 5, step=cell.get("xstep"))
        if x_min - eps_x <= t <= x_max + eps_x
    ]
    y_ticks = [
        t
        for t in compute_axis_ticks(y_min, y_max, 5, step=cell.get("ystep"))
        if y_min - eps_y <= t <= y_max + eps_y
    ]
    z_ticks = [
        t
        for t in compute_axis_ticks(vmin, vmax, 4)
        if vmin - eps_z <= t <= vmax + eps_z
    ]
    z_span = max(1e-12, vmax - vmin)
    if not z_ticks or (vmax - z_ticks[-1]) > 0.22 * z_span:
        z_ticks.append(round(vmax, 4))
    return x_ticks, y_ticks, z_ticks


def compute_sphere_viewport(
    ax_x: float,
    ax_y: float,
    ax_w: float,
    ax_h: float,
) -> tuple[float, float, float]:
    """Return `(cx, cy, radius)` for a spherical globe centered inside `(ax_x, ax_y, ax_w, ax_h)`."""
    cx = ax_x + ax_w * 0.5
    cy = ax_y + ax_h * 0.5
    radius = max(16.0, 0.46 * min(ax_w, ax_h))
    return cx, cy, radius


def project_sphere_point(
    u_norm: float,
    v_norm: float,
    cx: float,
    cy: float,
    radius: float,
    elev_deg: float,
    azim_deg: float,
) -> tuple[float, float, float]:
    """Orthographic spherical projection of `(u_norm, v_norm) in [0, 1]^2` -> `(px, py, z_cam)`.

    `u_norm in [0, 1]` maps to longitude `[-pi, pi]`; `v_norm in [0, 1]` maps to latitude `[-pi/2, pi/2]`.
    `z_cam > 0` indicates the visible front hemisphere.
    """
    lon = (2.0 * u_norm - 1.0) * math.pi
    lat = (v_norm - 0.5) * math.pi
    phi0 = math.radians(elev_deg)
    lam0 = math.radians(azim_deg)
    dlam = lon - lam0

    cos_lat = math.cos(lat)
    sin_lat = math.sin(lat)
    cos_p0 = math.cos(phi0)
    sin_p0 = math.sin(phi0)
    cos_dl = math.cos(dlam)
    sin_dl = math.sin(dlam)

    x_cam = cos_lat * sin_dl
    y_cam = cos_p0 * sin_lat - sin_p0 * cos_lat * cos_dl
    z_cam = sin_p0 * sin_lat + cos_p0 * cos_lat * cos_dl
    return (cx + radius * x_cam, cy - radius * y_cam, z_cam)


def unproject_sphere_point(
    px: float,
    py: float,
    cx: float,
    cy: float,
    radius: float,
    elev_deg: float,
    azim_deg: float,
) -> tuple[float, float, float] | None:
    """Inverse orthographic globe ray-hit: `(px, py)` -> `(u_norm, v_norm, lambert_shade)` or `None`."""
    nx = (px - cx) / max(1e-9, radius)
    ny = -(py - cy) / max(1e-9, radius)
    r2 = nx * nx + ny * ny
    if r2 > 1.0:
        return None
    nz = math.sqrt(max(0.0, 1.0 - r2))

    phi0 = math.radians(elev_deg)
    lam0 = math.radians(azim_deg)
    cos_p0 = math.cos(phi0)
    sin_p0 = math.sin(phi0)

    sin_lat = max(-1.0, min(1.0, ny * cos_p0 + nz * sin_p0))
    lat = math.asin(sin_lat)
    lon = lam0 + math.atan2(nx, nz * cos_p0 - ny * sin_p0)
    # Wrap lon into [-pi, pi]
    lon = ((lon + math.pi) % (2.0 * math.pi)) - math.pi

    u_norm = max(0.0, min(1.0, (lon / math.pi + 1.0) * 0.5))
    v_norm = max(0.0, min(1.0, lat / math.pi + 0.5))
    # Soft directional light from top-left-front (-0.38, 0.42, 0.82)
    dot_l = max(0.0, -0.38 * nx + 0.42 * ny + 0.824 * nz)
    shade = 0.34 + 0.66 * dot_l
    return (u_norm, v_norm, shade)


def render_sphere_graticule_pillow(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    radius: float,
    elev_deg: float,
    azim_deg: float,
    col: tuple[int, int, int, int],
    lw: int = 1,
) -> None:
    """Draw front-hemisphere meridians (every 30 deg) & parallels (every 30 deg) onto `draw`."""
    # Parallels (-60, -30, 0, 30, 60)
    for lat_deg in (-60, -30, 0, 30, 60):
        v_n = (lat_deg + 90.0) / 180.0
        seg: list[tuple[float, float]] = []
        for k in range(73):
            u_n = k / 72.0
            px, py, zc = project_sphere_point(u_n, v_n, cx, cy, radius, elev_deg, azim_deg)
            if zc >= 0.0:
                seg.append((px, py))
            else:
                if len(seg) >= 2:
                    draw.line(seg, fill=col, width=lw)
                seg = []
        if len(seg) >= 2:
            draw.line(seg, fill=col, width=lw)

    # Meridians (-150..180 step 30)
    for lon_deg in range(-150, 181, 30):
        u_n = (lon_deg + 180.0) / 360.0
        seg = []
        for k in range(49):
            v_n = k / 48.0
            px, py, zc = project_sphere_point(u_n, v_n, cx, cy, radius, elev_deg, azim_deg)
            if zc >= 0.0:
                seg.append((px, py))
            else:
                if len(seg) >= 2:
                    draw.line(seg, fill=col, width=lw)
                seg = []
        if len(seg) >= 2:
            draw.line(seg, fill=col, width=lw)


def render_sphere_graticule_svg(
    cx: float,
    cy: float,
    radius: float,
    elev_deg: float,
    azim_deg: float,
    stroke_hex: str,
    opacity: float = 0.22,
) -> list[str]:
    parts: list[str] = []
    for lat_deg in (-60, -30, 0, 30, 60):
        v_n = (lat_deg + 90.0) / 180.0
        seg: list[str] = []
        for k in range(73):
            px, py, zc = project_sphere_point(k / 72.0, v_n, cx, cy, radius, elev_deg, azim_deg)
            if zc >= 0.0:
                seg.append(f"{px:.1f},{py:.1f}")
            else:
                if len(seg) >= 2:
                    parts.append(
                        f'  <polyline points="{" ".join(seg)}" fill="none" stroke="{stroke_hex}" '
                        f'stroke-opacity="{opacity:.2f}" stroke-width="0.9" />'
                    )
                seg = []
        if len(seg) >= 2:
            parts.append(
                f'  <polyline points="{" ".join(seg)}" fill="none" stroke="{stroke_hex}" '
                f'stroke-opacity="{opacity:.2f}" stroke-width="0.9" />'
            )

    for lon_deg in range(-150, 181, 30):
        u_n = (lon_deg + 180.0) / 360.0
        seg = []
        for k in range(49):
            px, py, zc = project_sphere_point(u_n, k / 48.0, cx, cy, radius, elev_deg, azim_deg)
            if zc >= 0.0:
                seg.append(f"{px:.1f},{py:.1f}")
            else:
                if len(seg) >= 2:
                    parts.append(
                        f'  <polyline points="{" ".join(seg)}" fill="none" stroke="{stroke_hex}" '
                        f'stroke-opacity="{opacity:.2f}" stroke-width="0.9" />'
                    )
                seg = []
        if len(seg) >= 2:
            parts.append(
                f'  <polyline points="{" ".join(seg)}" fill="none" stroke="{stroke_hex}" '
                f'stroke-opacity="{opacity:.2f}" stroke-width="0.9" />'
            )
    return parts


@dataclass
class Field2DPillowFrame:
    """Computed Pillow coordinate space & 2D/3D projection helpers for `Field2D` charts."""

    tdraw: ImageDraw.ImageDraw
    plot_layer: Image.Image | None
    pdraw: ImageDraw.ImageDraw | None
    cell: Mapping[str, Any]
    cs: Mapping[str, Any]
    rgba: Callable[[str, float], tuple[int, int, int, int]]
    cw_i: int
    ch_i: int
    ax_x: float
    ax_y: float
    ax_w: float
    ax_h: float
    fscale: float
    s: float
    is_3d: bool
    elev: float
    azim: float
    zscale: float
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
    vmin: float
    vmax: float
    x_ticks: Sequence[float]
    y_ticks: Sequence[float]
    z_ticks: Sequence[float]
    to_local_x: Callable[[float], float]
    to_local_y: Callable[[float], float]
    proj: Callable[[float, float, float], tuple[float, float]]


@dataclass
class Field2DSvgFrame:
    """Computed SVG coordinate space & 2D/3D projection helpers for `Field2D` charts."""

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
    fscale: float
    is_3d: bool
    elev: float
    azim: float
    zscale: float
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
    vmin: float
    vmax: float
    x_ticks: Sequence[float]
    y_ticks: Sequence[float]
    z_ticks: Sequence[float]
    to_svg_x: Callable[[float], float]
    to_svg_y: Callable[[float], float]
    proj: Callable[[float, float, float], tuple[float, float]]


def render_field2d_pillow_scaffold(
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
    vmin: float,
    vmax: float,
    x_domain: tuple[float, float] | None = None,
    y_domain: tuple[float, float] | None = None,
    draw_2d: Callable[[Field2DPillowFrame], None],
    draw_3d: Callable[[Field2DPillowFrame], None],
    draw_spherical: Callable[[Field2DPillowFrame, float, float, float], None] | None = None,
    draw_3d_xy_grid: bool = False,
) -> None:
    """Render shared `Field2D` chrome (header, 2D/3D axes frame, colorbar, ticks) onto Pillow."""
    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()
    zlabel = str(cell.get("zlabel", "")).strip()
    cmap_name = str(cell.get("cmap", "viridis"))
    show_cbar = bool(cell.get("colorbar", True))
    is_spherical = str(cell.get("geometry", "planar")).lower() == "spherical" and draw_spherical is not None
    is_3d = is_spherical or (bool(cell.get("allow_3d", True)) and str(cell.get("view", "2d")).lower() == "3d")
    elev = float(cell.get("elev", 22.0 if is_spherical else 38.0)) if is_3d else 90.0
    azim = float(cell.get("azim", -20.0 if is_spherical else -52.0)) if is_3d else -90.0
    zscale = float(cell.get("zscale", 1.0))

    ink_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    txt_op = float(cs["text_opacity"])

    f_hdr = load_font(int(round(14.0 * fscale * s)), bold=True, mono=is_mono)
    f_tick = load_font(int(round(10.5 * fscale * s)), bold=False, mono=is_mono)
    f_axis = load_font(int(round(11.5 * fscale * s)), bold=True, mono=is_mono)

    pad_x = 20.0 * s
    top_pad = (38.0 if has_header else 16.0) * fscale * s
    bot_pad = ((40.0 if xlabel else 26.0) if not is_3d else 24.0) * fscale * s

    if label:
        fit = _truncate_text_pillow(tdraw, label, f_hdr, cw_i - pad_x * 2.0)
        tdraw.text((pad_x, 13.0 * fscale * s), fit, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    x_min, x_max, y_min, y_max = _resolve_field_domain(cell, x_domain, y_domain)
    x_ticks, y_ticks, z_ticks = _compute_field_ticks(x_min, x_max, y_min, y_max, vmin, vmax, cell)

    x_cat_labels = cell.get("xticklabels")
    y_cat_labels = cell.get("yticklabels")
    y_lbl_texts = [str(lb) for lb in y_cat_labels] if y_cat_labels else [format_tick_number(t) for t in y_ticks]
    max_yt_w = max((tdraw.textlength(txt, font=f_tick) for txt in y_lbl_texts), default=18.0 * s)
    max_zt_w = max((tdraw.textlength(format_tick_number(t), font=f_tick) for t in z_ticks), default=18.0 * s)
    left_pad = (max_yt_w + (34.0 if ylabel else 18.0) * fscale * s) if not is_3d else 24.0 * fscale * s
    cbar_reserve = (22.0 * fscale * s + max_zt_w + 18.0 * s) if show_cbar else 16.0 * s

    ax_x = left_pad
    ax_y = top_pad
    ax_w = max(40.0 * s, cw_i - left_pad - cbar_reserve)
    ax_h = max(40.0 * s, ch_i - top_pad - bot_pad)

    x_span = x_max - x_min if abs(x_max - x_min) > 1e-12 else 1.0
    y_span = y_max - y_min if abs(y_max - y_min) > 1e-12 else 1.0
    v_span = vmax - vmin if abs(vmax - vmin) > 1e-12 else 1.0

    def to_local_x(xv: float) -> float:
        return ((xv - x_min) / x_span) * ax_w

    def to_local_y(yv: float) -> float:
        return ax_h - ((yv - y_min) / y_span) * ax_h

    def proj(u: float, v: float, hn: float) -> tuple[float, float]:
        return project_field_point_3d(u, v, hn, ax_x, ax_y, ax_w, ax_h, elev, azim, zscale)

    if not is_3d:
        pw_i, ph_i = max(4, int(round(ax_w))), max(4, int(round(ax_h)))
        plot_bg = (
            (0, 0, 0, 0)
            if cs.get("no_bg")
            else rgba("#090d16" if not is_rev else str(cs["reverse_ink"]), 0.34 if not is_rev else 0.08)
        )
        plot_layer = Image.new("RGBA", (pw_i, ph_i), plot_bg)
        pdraw = ImageDraw.Draw(plot_layer)
        frame = Field2DPillowFrame(
            tdraw=tdraw,
            plot_layer=plot_layer,
            pdraw=pdraw,
            cell=cell,
            cs=cs,
            rgba=rgba,
            cw_i=cw_i,
            ch_i=ch_i,
            ax_x=ax_x,
            ax_y=ax_y,
            ax_w=ax_w,
            ax_h=ax_h,
            fscale=fscale,
            s=s,
            is_3d=False,
            elev=elev,
            azim=azim,
            zscale=zscale,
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
            vmin=vmin,
            vmax=vmax,
            x_ticks=x_ticks,
            y_ticks=y_ticks,
            z_ticks=z_ticks,
            to_local_x=to_local_x,
            to_local_y=to_local_y,
            proj=proj,
        )
        draw_2d(frame)
        tdraw._image.alpha_composite(frame.plot_layer, dest=(int(round(ax_x)), int(round(ax_y))))  # type: ignore[attr-defined]
        tdraw.rectangle([ax_x, ax_y, ax_x + ax_w, ax_y + ax_h], outline=rgba(ink_hex, 0.40), width=max(1, int(round(1.2 * s))))

        if x_cat_labels:
            xe = cell.get("x_edges")
            n_xl = len(x_cat_labels)
            for idx_l, lbl in enumerate(x_cat_labels):
                if xe and idx_l + 1 < len(xe):
                    xc = 0.5 * (float(xe[idx_l]) + float(xe[idx_l + 1]))
                else:
                    xc = x_min + ((idx_l + 0.5) / max(1, n_xl)) * x_span
                px = ax_x + ((xc - x_min) / x_span) * ax_w
                tdraw.text((px, ax_y + ax_h + 6.0 * s), str(lbl), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")
        else:
            for xt in x_ticks:
                px = ax_x + ((xt - x_min) / x_span) * ax_w
                tdraw.text((px, ax_y + ax_h + 6.0 * s), format_tick_number(xt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")
        if y_cat_labels:
            ye = cell.get("y_edges")
            n_yl = len(y_cat_labels)
            for idx_l, lbl in enumerate(y_cat_labels):
                if ye and idx_l + 1 < len(ye):
                    yc = 0.5 * (float(ye[idx_l]) + float(ye[idx_l + 1]))
                else:
                    yc = y_min + ((idx_l + 0.5) / max(1, n_yl)) * y_span
                py = ax_y + ax_h - ((yc - y_min) / y_span) * ax_h
                tdraw.text((ax_x - 7.0 * s, py), str(lbl), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")
        else:
            for yt in y_ticks:
                py = ax_y + ax_h - ((yt - y_min) / y_span) * ax_h
                tdraw.text((ax_x - 7.0 * s, py), format_tick_number(yt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")
        if xlabel:
            tdraw.text((ax_x + ax_w * 0.5, ax_y + ax_h + 23.0 * fscale * s), xlabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.1)), font=f_axis, anchor="mt")
        if ylabel:
            yl_im = Image.new("RGBA", (int(max(20, ax_h)), int(round(20 * fscale * s))), (0, 0, 0, 0))
            ImageDraw.Draw(yl_im).text((yl_im.width * 0.5, yl_im.height * 0.5), ylabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.1)), font=f_axis, anchor="mm")
            rot = yl_im.rotate(90, expand=True)
            tdraw._image.alpha_composite(rot, dest=(max(2, int(round(ax_x - max_yt_w - 24.0 * fscale * s))), int(round(ax_y + (ax_h - rot.height) * 0.5))))  # type: ignore[attr-defined]
    elif is_spherical and draw_spherical is not None:
        pw_i, ph_i = max(4, int(round(ax_w))), max(4, int(round(ax_h)))
        plot_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
        pdraw = ImageDraw.Draw(plot_layer)
        loc_cx, loc_cy, radius = compute_sphere_viewport(0.0, 0.0, float(pw_i), float(ph_i))
        # Deep ocean / night-side sphere disc
        pdraw.ellipse(
            [loc_cx - radius, loc_cy - radius, loc_cx + radius, loc_cy + radius],
            fill=rgba("#0b1326" if not is_rev else str(cs["reverse_ink"]), 0.92 if not is_rev else 0.16),
        )
        frame = Field2DPillowFrame(
            tdraw=tdraw,
            plot_layer=plot_layer,
            pdraw=pdraw,
            cell=cell,
            cs=cs,
            rgba=rgba,
            cw_i=cw_i,
            ch_i=ch_i,
            ax_x=ax_x,
            ax_y=ax_y,
            ax_w=ax_w,
            ax_h=ax_h,
            fscale=fscale,
            s=s,
            is_3d=True,
            elev=elev,
            azim=azim,
            zscale=zscale,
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
            vmin=vmin,
            vmax=vmax,
            x_ticks=x_ticks,
            y_ticks=y_ticks,
            z_ticks=z_ticks,
            to_local_x=to_local_x,
            to_local_y=to_local_y,
            proj=proj,
        )
        draw_spherical(frame, loc_cx, loc_cy, radius)
        if cell.get("grid", True):
            render_sphere_graticule_pillow(
                pdraw,
                loc_cx,
                loc_cy,
                radius,
                elev,
                azim,
                rgba("#f8fafc" if not is_rev else str(cs["reverse_ink"]), 0.22),
                lw=max(1, int(round(0.9 * s))),
            )
        # Circular mask so polygons/lines never bleed outside the globe silhouette
        circle_mask = Image.new("L", (pw_i, ph_i), 0)
        ImageDraw.Draw(circle_mask).ellipse(
            [loc_cx - radius, loc_cy - radius, loc_cx + radius, loc_cy + radius],
            fill=255,
        )
        clipped = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
        clipped.paste(plot_layer, (0, 0), mask=circle_mask)
        # Atmospheric limb rim
        ImageDraw.Draw(clipped).ellipse(
            [loc_cx - radius, loc_cy - radius, loc_cx + radius, loc_cy + radius],
            outline=rgba(str(cs.get("accent", ink_hex)), 0.55),
            width=max(1, int(round(1.5 * s))),
        )
        tdraw._image.alpha_composite(clipped, dest=(int(round(ax_x)), int(round(ax_y))))  # type: ignore[attr-defined]
    else:
        floor_pts = [proj(-0.5, -0.5, 0.0), proj(0.5, -0.5, 0.0), proj(0.5, 0.5, 0.0), proj(-0.5, 0.5, 0.0)]
        tdraw.polygon(floor_pts, fill=rgba("#090d16", 0.44), outline=rgba(ink_hex, 0.36))
        if draw_3d_xy_grid:
            for k in range(5):
                t = -0.5 + k * 0.25
                tdraw.line([proj(t, -0.5, 0.0), proj(t, 0.5, 0.0)], fill=rgba(ink_hex, 0.14), width=1)
                tdraw.line([proj(-0.5, t, 0.0), proj(0.5, t, 0.0)], fill=rgba(ink_hex, 0.14), width=1)

        phi = math.radians(azim + 90.0)
        sin_p, cos_p = math.sin(phi), math.cos(phi)
        zx_u = -0.5 if cos_p >= 0 else 0.5
        zy_v = 0.5 if sin_p >= 0 else -0.5
        tdraw.line([proj(zx_u, zy_v, 0.0), proj(zx_u, zy_v, 1.0)], fill=rgba(ink_hex, 0.42), width=max(1, int(round(1.2 * s))))
        for zt in z_ticks:
            zn = max(0.0, min(1.0, (zt - vmin) / v_span))
            zp = proj(zx_u, zy_v, zn)
            tdraw.text((zp[0] - 6.0 * s, zp[1]), format_tick_number(zt), fill=rgba(ink_hex, ink_op * 0.9), font=f_tick, anchor="rm")

        frame = Field2DPillowFrame(
            tdraw=tdraw,
            plot_layer=None,
            pdraw=None,
            cell=cell,
            cs=cs,
            rgba=rgba,
            cw_i=cw_i,
            ch_i=ch_i,
            ax_x=ax_x,
            ax_y=ax_y,
            ax_w=ax_w,
            ax_h=ax_h,
            fscale=fscale,
            s=s,
            is_3d=True,
            elev=elev,
            azim=azim,
            zscale=zscale,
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
            vmin=vmin,
            vmax=vmax,
            x_ticks=x_ticks,
            y_ticks=y_ticks,
            z_ticks=z_ticks,
            to_local_x=to_local_x,
            to_local_y=to_local_y,
            proj=proj,
        )
        draw_3d(frame)

        if xlabel:
            ep = proj(0.0, -0.60, 0.0)
            tdraw.text((ep[0], ep[1] + 4.0 * s), xlabel, fill=rgba(ink_hex, ink_op), font=f_axis, anchor="mt")
        if ylabel:
            yp = proj(0.60, 0.0, 0.0)
            tdraw.text((yp[0] + 6.0 * s, yp[1]), ylabel, fill=rgba(ink_hex, ink_op), font=f_axis, anchor="lm")
        if zlabel:
            zp_top = proj(zx_u, zy_v, 1.08)
            tdraw.text((zp_top[0], zp_top[1] - 4.0 * s), zlabel, fill=rgba(ink_hex, ink_op), font=f_axis, anchor="mb")

    if show_cbar:
        cb_x = ax_x + ax_w + 12.0 * fscale * s
        cb_w = max(8.0 * s, 10.0 * fscale * s)
        cb_y = ax_y + 4.0 * s
        cb_h = max(30.0 * s, ax_h - 8.0 * s)
        steps_cb = max(24, int(round(cb_h)))
        for row_i in range(steps_cb):
            frac = 1.0 - (row_i + 0.5) / steps_cb
            y_top = cb_y + (row_i / steps_cb) * cb_h
            y_bot = cb_y + ((row_i + 1) / steps_cb) * cb_h
            col_cb = sample_field_colormap_hex(frac, cmap_name)
            tdraw.rectangle([cb_x, y_top, cb_x + cb_w, y_bot], fill=rgba(col_cb, 1.0))
        tdraw.rectangle([cb_x, cb_y, cb_x + cb_w, cb_y + cb_h], outline=rgba(ink_hex, 0.36), width=max(1, int(round(s))))
        for zt in z_ticks:
            zn = max(0.0, min(1.0, (zt - vmin) / v_span))
            zy = cb_y + cb_h - zn * cb_h
            tdraw.text((cb_x + cb_w + 5.0 * s, zy), format_tick_number(zt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="lm")
        if zlabel and not is_3d:
            tdraw.text((cb_x + cb_w * 0.5, cb_y - 6.0 * s), zlabel, fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mb")


def render_field2d_svg_scaffold(
    cell: Mapping[str, Any],
    cs: Mapping[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
    *,
    vmin: float,
    vmax: float,
    cbar_prefix: str,
    x_domain: tuple[float, float] | None = None,
    y_domain: tuple[float, float] | None = None,
    draw_2d: Callable[[Field2DSvgFrame], list[str]],
    draw_3d: Callable[[Field2DSvgFrame], list[str]],
    draw_spherical: Callable[[Field2DSvgFrame, float, float, float], list[str]] | None = None,
    draw_3d_xy_grid: bool = False,
) -> list[str]:
    """Render shared `Field2D` chrome (header, 2D/3D frame, SVG colorbar) into vector markup."""
    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    cell_font = html.escape(MONOSPACE_STACK if is_mono else cs["font"], quote=True)
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()
    zlabel = str(cell.get("zlabel", "")).strip()
    cmap_name = str(cell.get("cmap", "viridis"))
    show_cbar = bool(cell.get("colorbar", True))
    is_spherical = str(cell.get("geometry", "planar")).lower() == "spherical" and draw_spherical is not None
    is_3d = is_spherical or (bool(cell.get("allow_3d", True)) and str(cell.get("view", "2d")).lower() == "3d")
    elev = float(cell.get("elev", 22.0 if is_spherical else 38.0)) if is_3d else 90.0
    azim = float(cell.get("azim", -20.0 if is_spherical else -52.0)) if is_3d else -90.0
    zscale = float(cell.get("zscale", 1.0))

    ink_hex = html.escape(str(cs["reverse_ink"] if is_rev else cs["muted"]))
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = html.escape(str(cs["reverse_ink"] if is_rev else cs["text"]))
    txt_op = float(cs["text_opacity"])

    x_min, x_max, y_min, y_max = _resolve_field_domain(cell, x_domain, y_domain)
    x_ticks, y_ticks, z_ticks = _compute_field_ticks(x_min, x_max, y_min, y_max, vmin, vmax, cell)

    left_pad = (56.0 if ylabel else 42.0) * fscale if not is_3d else 24.0 * fscale
    cbar_reserve = 58.0 * fscale if show_cbar else 16.0
    top_pad = (38.0 if has_header else 16.0) * fscale
    bot_pad = ((40.0 if xlabel else 26.0) if not is_3d else 24.0) * fscale

    ax_x = rx + left_pad
    ax_y = ry + top_pad
    ax_w = max(40.0, rw - left_pad - cbar_reserve)
    ax_h = max(40.0, rh - top_pad - bot_pad)

    x_span = x_max - x_min if abs(x_max - x_min) > 1e-12 else 1.0
    y_span = y_max - y_min if abs(y_max - y_min) > 1e-12 else 1.0
    v_span = vmax - vmin if abs(vmax - vmin) > 1e-12 else 1.0

    def to_svg_x(xv: float) -> float:
        return ax_x + ((xv - x_min) / x_span) * ax_w

    def to_svg_y(yv: float) -> float:
        return ax_y + ax_h - ((yv - y_min) / y_span) * ax_h

    def proj(u: float, v: float, hn: float) -> tuple[float, float]:
        return project_field_point_3d(u, v, hn, ax_x, ax_y, ax_w, ax_h, elev, azim, zscale)

    frame = Field2DSvgFrame(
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
        fscale=fscale,
        is_3d=is_3d,
        elev=elev,
        azim=azim,
        zscale=zscale,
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
        vmin=vmin,
        vmax=vmax,
        x_ticks=x_ticks,
        y_ticks=y_ticks,
        z_ticks=z_ticks,
        to_svg_x=to_svg_x,
        to_svg_y=to_svg_y,
        proj=proj,
    )

    out: list[str] = []
    if label:
        out.append(
            f'  <text x="{rx + 20.0:.1f}" y="{ry + 13.0 * fscale + 11.0 * fscale:.1f}" '
            f'fill="{txt_hex}" fill-opacity="{txt_op:.2f}" font-family="{cell_font}" '
            f'font-size="{14.0 * fscale:.1f}" font-weight="700">{html.escape(label)}</text>'
        )

    if not is_3d:
        out.append(
            f'  <rect x="{ax_x:.2f}" y="{ax_y:.2f}" width="{ax_w:.2f}" height="{ax_h:.2f}" '
            f'fill="#090d16" fill-opacity="{"0.00" if cs.get("no_bg") else "0.34"}" />'
        )
        out.extend(draw_2d(frame))
        out.append(
            f'  <rect x="{ax_x:.1f}" y="{ax_y:.1f}" width="{ax_w:.1f}" height="{ax_h:.1f}" '
            f'fill="none" stroke="{ink_hex}" stroke-opacity="0.4" stroke-width="1.2" />'
        )
        x_cat_labels = cell.get("xticklabels")
        y_cat_labels = cell.get("yticklabels")
        if x_cat_labels:
            xe = cell.get("x_edges")
            n_xl = len(x_cat_labels)
            for idx_l, lbl in enumerate(x_cat_labels):
                xc = 0.5 * (float(xe[idx_l]) + float(xe[idx_l + 1])) if (xe and idx_l + 1 < len(xe)) else (x_min + ((idx_l + 0.5) / max(1, n_xl)) * x_span)
                out.append(
                    f'  <text x="{to_svg_x(xc):.1f}" y="{ax_y + ax_h + 15.0 * fscale:.1f}" '
                    f'text-anchor="middle" fill="{ink_hex}" fill-opacity="{ink_op:.2f}" '
                    f'font-family="{cell_font}" font-size="{10.5 * fscale:.1f}">{html.escape(str(lbl))}</text>'
                )
        else:
            for xt in x_ticks:
                out.append(
                    f'  <text x="{to_svg_x(xt):.1f}" y="{ax_y + ax_h + 15.0 * fscale:.1f}" '
                    f'text-anchor="middle" fill="{ink_hex}" fill-opacity="{ink_op:.2f}" '
                    f'font-family="{cell_font}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(xt))}</text>'
                )
        if y_cat_labels:
            ye = cell.get("y_edges")
            n_yl = len(y_cat_labels)
            for idx_l, lbl in enumerate(y_cat_labels):
                yc = 0.5 * (float(ye[idx_l]) + float(ye[idx_l + 1])) if (ye and idx_l + 1 < len(ye)) else (y_min + ((idx_l + 0.5) / max(1, n_yl)) * y_span)
                out.append(
                    f'  <text x="{ax_x - 7.0:.1f}" y="{to_svg_y(yc):.1f}" text-anchor="end" '
                    f'dominant-baseline="middle" fill="{ink_hex}" fill-opacity="{ink_op:.2f}" '
                    f'font-family="{cell_font}" font-size="{10.5 * fscale:.1f}">{html.escape(str(lbl))}</text>'
                )
        else:
            for yt in y_ticks:
                out.append(
                    f'  <text x="{ax_x - 7.0:.1f}" y="{to_svg_y(yt):.1f}" text-anchor="end" '
                    f'dominant-baseline="middle" fill="{ink_hex}" fill-opacity="{ink_op:.2f}" '
                    f'font-family="{cell_font}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(yt))}</text>'
                )
        if xlabel:
            out.append(
                f'  <text x="{ax_x + ax_w * 0.5:.1f}" y="{ax_y + ax_h + 31.0 * fscale:.1f}" '
                f'text-anchor="middle" fill="{ink_hex}" font-family="{cell_font}" '
                f'font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(xlabel)}</text>'
            )
        if ylabel:
            ly_x = rx + 15.0
            ly_y = ax_y + ax_h * 0.5
            out.append(
                f'  <text x="{ly_x:.1f}" y="{ly_y:.1f}" text-anchor="middle" '
                f'transform="rotate(-90 {ly_x:.1f} {ly_y:.1f})" fill="{ink_hex}" '
                f'font-family="{cell_font}" font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(ylabel)}</text>'
            )
    elif is_spherical and draw_spherical is not None:
        cx_s, cy_s, rad_s = compute_sphere_viewport(ax_x, ax_y, ax_w, ax_h)
        clip_id = f"sph_clip_{html.escape(str(cell.get('id', 'fld')))}"
        out.append(
            f'  <defs><clipPath id="{clip_id}"><circle cx="{cx_s:.1f}" cy="{cy_s:.1f}" r="{rad_s:.1f}" /></clipPath></defs>'
        )
        out.append(
            f'  <circle cx="{cx_s:.1f}" cy="{cy_s:.1f}" r="{rad_s:.1f}" fill="#0b1326" fill-opacity="0.92" />'
        )
        out.append(f'  <g clip-path="url(#{clip_id})">')
        out.extend(draw_spherical(frame, cx_s, cy_s, rad_s))
        if cell.get("grid", True):
            out.extend(render_sphere_graticule_svg(cx_s, cy_s, rad_s, elev, azim, "#f8fafc", 0.22))
        out.append("  </g>")
        acc_hex = html.escape(str(cs.get("accent", ink_hex)))
        out.append(
            f'  <circle cx="{cx_s:.1f}" cy="{cy_s:.1f}" r="{rad_s:.1f}" fill="none" '
            f'stroke="{acc_hex}" stroke-opacity="0.55" stroke-width="1.5" />'
        )
    else:
        fl_pts = " ".join(
            f"{p[0]:.2f},{p[1]:.2f}"
            for p in (proj(-0.5, -0.5, 0.0), proj(0.5, -0.5, 0.0), proj(0.5, 0.5, 0.0), proj(-0.5, 0.5, 0.0))
        )
        out.append(
            f'  <polygon points="{fl_pts}" fill="#090d16" fill-opacity="0.44" '
            f'stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1" />'
        )
        if draw_3d_xy_grid:
            for k in range(5):
                t = -0.5 + k * 0.25
                a1, a2 = proj(t, -0.5, 0.0), proj(t, 0.5, 0.0)
                b1, b2 = proj(-0.5, t, 0.0), proj(0.5, t, 0.0)
                out.append(f'  <line x1="{a1[0]:.1f}" y1="{a1[1]:.1f}" x2="{a2[0]:.1f}" y2="{a2[1]:.1f}" stroke="{ink_hex}" stroke-opacity="0.14" stroke-width="0.9" />')
                out.append(f'  <line x1="{b1[0]:.1f}" y1="{b1[1]:.1f}" x2="{b2[0]:.1f}" y2="{b2[1]:.1f}" stroke="{ink_hex}" stroke-opacity="0.14" stroke-width="0.9" />')
        phi = math.radians(azim + 90.0)
        sin_p, cos_p = math.sin(phi), math.cos(phi)
        zx_u = -0.5 if cos_p >= 0 else 0.5
        zy_v = 0.5 if sin_p >= 0 else -0.5
        zp0, zp1 = proj(zx_u, zy_v, 0.0), proj(zx_u, zy_v, 1.0)
        out.append(
            f'  <line x1="{zp0[0]:.1f}" y1="{zp0[1]:.1f}" x2="{zp1[0]:.1f}" y2="{zp1[1]:.1f}" '
            f'stroke="{ink_hex}" stroke-opacity="0.42" stroke-width="1.2" />'
        )
        out.extend(draw_3d(frame))
        if zlabel:
            zp = proj(zx_u, zy_v, 1.08)
            out.append(
                f'  <text x="{zp[0]:.1f}" y="{zp[1]:.1f}" text-anchor="middle" fill="{ink_hex}" '
                f'font-family="{cell_font}" font-size="{11.0 * fscale:.1f}" font-weight="600">{html.escape(zlabel)}</text>'
            )

    if show_cbar:
        cb_x = ax_x + ax_w + 12.0 * fscale
        cb_w = 10.0 * fscale
        cb_y = ax_y + 4.0
        cb_h = max(30.0, ax_h - 8.0)
        grad_id = f"{cbar_prefix}_{html.escape(str(cell.get('id', 'fld')))}"
        stops_svg = [
            f'<stop offset="{(k / 8.0) * 100:.1f}%" stop-color="{sample_field_colormap_hex(1.0 - k / 8.0, cmap_name)}" />'
            for k in range(9)
        ]
        out.append(
            f'  <defs><linearGradient id="{grad_id}" x1="0" y1="0" x2="0" y2="1">{"".join(stops_svg)}</linearGradient></defs>'
        )
        out.append(
            f'  <rect x="{cb_x:.1f}" y="{cb_y:.1f}" width="{cb_w:.1f}" height="{cb_h:.1f}" rx="2" '
            f'fill="url(#{grad_id})" stroke="{ink_hex}" stroke-opacity="0.35" />'
        )
        for zt in z_ticks:
            zn = max(0.0, min(1.0, (zt - vmin) / v_span))
            zy = cb_y + cb_h - zn * cb_h
            out.append(
                f'  <text x="{cb_x + cb_w + 5.0:.1f}" y="{zy:.1f}" dominant-baseline="middle" '
                f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" '
                f'font-size="{10.0 * fscale:.1f}">{html.escape(format_tick_number(zt))}</text>'
            )
    return out


def render_field2d_halfblock_tui(
    cell: Mapping[str, Any],
    inner_w: int,
    inner_h: int,
    helpers: Mapping[str, Any],
    *,
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    vmin: float,
    vmax: float,
    sample_uv: Callable[[float, float], float | None],
    footer_prefix: str = "",
) -> list[str]:
    """Render shared ANSI TrueColor half-block (`▀`) / ASCII heatmap terminal lines for `Field2D`."""
    ansi = bool(helpers.get("ansi", True))
    cs = cell.get("resolved_style") or {"text": "#f8fafc", "muted": "#94a3b8"}
    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    view_mode = str(cell.get("view", "2d")).upper()
    cmap_name = str(cell.get("cmap", "viridis"))
    rst = "\x1b[0m" if ansi else ""

    if label:
        badge = f" [{view_mode}]" if cell.get("allow_3d", True) else ""
        hdr = f" {label}{badge}"[:inner_w]
        lines.append(f"{ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}" if ansi else f"{hdr:<{inner_w}}")

    yl_w = 7
    plot_w = max(8, inner_w - yl_w - 2)
    avail_rows = max(3, inner_h - len(lines) - 2)
    m_seq = ansi_fg(cs["muted"], ansi)
    v_span = vmax - vmin if abs(vmax - vmin) > 1e-12 else 1.0

    if ansi:
        pix_h = avail_rows * 2
        bg_empty = (12, 17, 29)
        for r_char in range(avail_rows):
            yv_lbl = y_max - (r_char / max(1, avail_rows - 1)) * (y_max - y_min)
            y_str = (
                f"{format_tick_number(yv_lbl):>{yl_w - 1}}│"
                if r_char in (0, avail_rows // 2, avail_rows - 1)
                else f"{'':>{yl_w - 1}}│"
            )
            row_buf = [f"{m_seq}{y_str}{rst}"]
            yt = y_max - ((r_char * 2 + 0.5) / pix_h) * (y_max - y_min)
            yb = y_max - ((r_char * 2 + 1.5) / pix_h) * (y_max - y_min)
            for cx in range(plot_w):
                xv = x_min + ((cx + 0.5) / plot_w) * (x_max - x_min)
                vt = sample_uv(xv, yt)
                vb = sample_uv(xv, yb)
                ct = sample_field_colormap_rgb((vt - vmin) / v_span, cmap_name) if vt is not None else bg_empty
                cb = sample_field_colormap_rgb((vb - vmin) / v_span, cmap_name) if vb is not None else bg_empty
                row_buf.append(f"{ansi_rgb_fg(*ct)}{ansi_rgb_bg(*cb)}▀")
            row_buf.append(rst)
            lines.append("".join(row_buf))
    else:
        shades = " ·░▒▓█"
        for r_char in range(avail_rows):
            yv = y_max - ((r_char + 0.5) / avail_rows) * (y_max - y_min)
            y_str = (
                f"{format_tick_number(yv):>{yl_w - 1}}│"
                if r_char in (0, avail_rows // 2, avail_rows - 1)
                else f"{'':>{yl_w - 1}}│"
            )
            chars = []
            for cx in range(plot_w):
                xv = x_min + ((cx + 0.5) / plot_w) * (x_max - x_min)
                v = sample_uv(xv, yv)
                if v is None:
                    chars.append(" ")
                else:
                    si = max(1, min(len(shades) - 1, int(round(((v - vmin) / v_span) * (len(shades) - 1)))))
                    chars.append(shades[si])
            lines.append(f"{y_str}{''.join(chars)}"[:inner_w].ljust(inner_w))

    x0_s, x1_s = format_tick_number(x_min), format_tick_number(x_max)
    cb_s = f"{footer_prefix}[{format_tick_number(vmin)}..{format_tick_number(vmax)}]"
    foot_sp = max(1, plot_w - len(x0_s) - len(x1_s) - len(cb_s))
    foot = f"{'':>{yl_w}}{x0_s}{' ' * (foot_sp // 2)}{cb_s}{' ' * (foot_sp - foot_sp // 2)}{x1_s}"[:inner_w]
    lines.append(f"{m_seq}{foot:<{inner_w}}{rst}" if ansi else f"{foot:<{inner_w}}")

    while len(lines) < inner_h:
        lines.append(" " * inner_w)
    return lines[:inner_h]
