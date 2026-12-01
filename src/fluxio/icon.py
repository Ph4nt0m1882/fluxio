"""Reusable `fx.Icon` primitive for custom `.svg` (and `.png`/`.webp`) icons across all Fluxio charts."""

from __future__ import annotations

import base64
from collections.abc import Sequence
from functools import lru_cache
import hashlib
import html
import io
import math
import os
from pathlib import Path
import re
import sys
import threading
from typing import Any, Mapping
import unicodedata
from urllib.error import HTTPError, URLError
import urllib.request
import xml.etree.ElementTree as ET

from PIL import Image, ImageChops, ImageDraw

from .theme import hex_to_rgb

VALID_ICON_ANCHORS = ("center", "bottom", "top")

_SIMPLE_ICONS_ALIASES: dict[str, str] = {
    "gemini": "googlegemini",
    "googlegemini": "googlegemini",
    "claudeai": "claude",
    "gpt": "openai",
    "chatgpt": "openai",
    "mistral": "mistralai",
    "hf": "huggingface",
    "llama": "meta",
    "metaai": "meta",
    "aws": "amazonaws",
    "vscode": "visualstudiocode",
    "c++": "cplusplus",
    "cpp": "cplusplus",
    "c#": "csharp",
    "nodejs": "nodedotjs",
    "node": "nodedotjs",
    "nextjs": "nextdotjs",
    "vuejs": "vuedotjs",
    "vue": "vuedotjs",
    "nuxt": "nuxtdotjs",
    "threejs": "threedotjs",
    "golang": "go",
    "postgres": "postgresql",
    "k8s": "kubernetes",
    "xtwitter": "x",
}

_BRAND_FALLBACK_COLORS: dict[str, str] = {
    "openai": "#10a37f",
    "amazonaws": "#ff9900",
    "microsoft": "#00a4ef",
    "microsoftazure": "#0078d4",
    "azure": "#0078d4",
    "linkedin": "#0a66c2",
    "java": "#ed8b00",
}

_SVG_PRESENTATION_ATTRS = (
    "fill",
    "stroke",
    "stroke-width",
    "stroke-linecap",
    "stroke-linejoin",
    "fill-rule",
    "fill-opacity",
    "stroke-opacity",
    "opacity",
    "color",
    "style",
)

_NAMED_SVG_COLORS: dict[str, str] = {
    "black": "#000000",
    "white": "#ffffff",
    "red": "#ef4444",
    "green": "#22c55e",
    "blue": "#3b82f6",
    "yellow": "#eab308",
    "orange": "#f97316",
    "purple": "#a855f7",
    "cyan": "#06b6d4",
    "magenta": "#d946ef",
    "gray": "#6b7280",
    "grey": "#6b7280",
    "currentcolor": "#0f172a",
}


def char_display_width(ch: str) -> int:
    """Return terminal cell width (0, 1, or 2) of a single Unicode character."""
    if not ch:
        return 0
    cp = ord(ch)
    if cp == 0 or cp == 0xFE0F or cp == 0xFE0E or unicodedata.combining(ch):
        return 0
    if unicodedata.east_asian_width(ch) in ("W", "F"):
        return 2
    if 0x1F300 <= cp <= 0x1FAFF:
        return 2
    return 1


def terminal_display_width(text: str) -> int:
    """Return visible terminal column count of `text` (accounting for 2-cell emojis)."""
    clean = re.sub(r"\x1b\[[0-9;]*m", "", text)
    return sum(char_display_width(c) for c in clean)


def _parse_svg_number(raw: str | None, default: float = 0.0) -> float:
    if not raw:
        return default
    m = re.search(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", str(raw))
    return float(m.group(0)) if m else default


def _extract_svg_viewbox(svg_xml: str) -> tuple[float, float, float, float]:
    try:
        root = ET.fromstring(svg_xml)
    except ET.ParseError as exc:
        raise ValueError(f"Invalid SVG XML passed to fx.Icon: {exc}") from exc
    vb = root.attrib.get("viewBox") or root.attrib.get("viewbox")
    if vb:
        nums = [float(x) for x in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", vb)]
        if len(nums) >= 4 and nums[2] > 0 and nums[3] > 0:
            return (nums[0], nums[1], nums[2], nums[3])
    w = _parse_svg_number(root.attrib.get("width"), 24.0)
    h = _parse_svg_number(root.attrib.get("height"), 24.0)
    return (0.0, 0.0, max(1.0, w), max(1.0, h))


def _resolve_svg_paint(
    raw: str | None,
    current_color: str,
) -> tuple[int, int, int, float] | None:
    if raw is None:
        return None
    s = raw.strip()
    if not s or s.lower() in ("none", "transparent"):
        return None
    low = s.lower()
    if low == "currentcolor":
        r, g, b = hex_to_rgb(current_color)
        return (r, g, b, 1.0)
    if low in _NAMED_SVG_COLORS:
        r, g, b = hex_to_rgb(_NAMED_SVG_COLORS[low])
        return (r, g, b, 1.0)
    if low.startswith("#"):
        if len(low) == 9:
            r, g, b = hex_to_rgb(low[:7])
            a = int(low[7:9], 16) / 255.0
            return (r, g, b, a)
        r, g, b = hex_to_rgb(low)
        return (r, g, b, 1.0)
    m_rgb = re.match(r"rgba?\(([^)]+)\)", low)
    if m_rgb:
        parts = [p.strip() for p in m_rgb.group(1).split(",")]
        if len(parts) >= 3:
            rv = int(round(_parse_svg_number(parts[0], 0)))
            gv = int(round(_parse_svg_number(parts[1], 0)))
            bv = int(round(_parse_svg_number(parts[2], 0)))
            av = _parse_svg_number(parts[3], 1.0) if len(parts) >= 4 else 1.0
            return (max(0, min(255, rv)), max(0, min(255, gv)), max(0, min(255, bv)), max(0.0, min(1.0, av)))
    return (15, 23, 42, 1.0)


# --- Affine 2D Transform `[a, b, c, d, e, f]` (`x' = a*x + c*y + e`, `y' = b*x + d*y + f`) ---

Affine2D = tuple[float, float, float, float, float, float]
_IDENTITY_2D: Affine2D = (1.0, 0.0, 0.0, 1.0, 0.0, 0.0)


def _mul_affine(m1: Affine2D, m2: Affine2D) -> Affine2D:
    a1, b1, c1, d1, e1, f1 = m1
    a2, b2, c2, d2, e2, f2 = m2
    return (
        a1 * a2 + c1 * b2,
        b1 * a2 + d1 * b2,
        a1 * c2 + c1 * d2,
        b1 * c2 + d1 * d2,
        a1 * e2 + c1 * f2 + e1,
        b1 * e2 + d1 * f2 + f1,
    )


def _apply_affine(m: Affine2D, x: float, y: float) -> tuple[float, float]:
    a, b, c, d, e, f = m
    return (a * x + c * y + e, b * x + d * y + f)


def _parse_svg_transform(raw: str | None) -> Affine2D:
    if not raw:
        return _IDENTITY_2D
    mat = _IDENTITY_2D
    for fn_name, args_s in re.findall(r"([a-zA-Z]+)\s*\(([^)]*)\)", raw):
        nums = [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", args_s)]
        fn = fn_name.lower()
        sub = _IDENTITY_2D
        if fn == "translate" and nums:
            tx = nums[0]
            ty = nums[1] if len(nums) > 1 else 0.0
            sub = (1.0, 0.0, 0.0, 1.0, tx, ty)
        elif fn == "scale" and nums:
            sx = nums[0]
            sy = nums[1] if len(nums) > 1 else sx
            sub = (sx, 0.0, 0.0, sy, 0.0, 0.0)
        elif fn == "rotate" and nums:
            rad = math.radians(nums[0])
            cs_v, sn_v = math.cos(rad), math.sin(rad)
            if len(nums) >= 3:
                cx, cy = nums[1], nums[2]
                sub = _mul_affine(
                    (1.0, 0.0, 0.0, 1.0, cx, cy),
                    _mul_affine((cs_v, sn_v, -sn_v, cs_v, 0.0, 0.0), (1.0, 0.0, 0.0, 1.0, -cx, -cy)),
                )
            else:
                sub = (cs_v, sn_v, -sn_v, cs_v, 0.0, 0.0)
        elif fn == "matrix" and len(nums) >= 6:
            sub = (nums[0], nums[1], nums[2], nums[3], nums[4], nums[5])
        mat = _mul_affine(mat, sub)
    return mat


# --- Complete SVG `<path d="...">` Tessellator (`M L H V C S Q T A Z`) ---

_PATH_TOKEN_RE = re.compile(r"[MmLlHhVvCcSsQqTtAaZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _arc_to_points(
    x1: float,
    y1: float,
    rx: float,
    ry: float,
    phi_deg: float,
    large_arc: int,
    sweep: int,
    x2: float,
    y2: float,
    steps: int = 20,
) -> list[tuple[float, float]]:
    rx = abs(rx)
    ry = abs(ry)
    if rx < 1e-7 or ry < 1e-7 or (abs(x1 - x2) < 1e-9 and abs(y1 - y2) < 1e-9):
        return [(x2, y2)]

    phi = math.radians(phi_deg % 360.0)
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    dx2 = (x1 - x2) / 2.0
    dy2 = (y1 - y2) / 2.0
    x1p = cos_p * dx2 + sin_p * dy2
    y1p = -sin_p * dx2 + cos_p * dy2

    lam = (x1p * x1p) / (rx * rx) + (y1p * y1p) / (ry * ry)
    if lam > 1.0:
        sq_l = math.sqrt(lam)
        rx *= sq_l
        ry *= sq_l

    rx2, ry2 = rx * rx, ry * ry
    x1p2, y1p2 = x1p * x1p, y1p * y1p
    denom = rx2 * y1p2 + ry2 * x1p2
    num = max(0.0, rx2 * ry2 - denom)
    coef = math.sqrt(num / denom) if denom > 1e-12 else 0.0
    if bool(large_arc) == bool(sweep):
        coef = -coef

    cxp = coef * (rx * y1p / ry)
    cyp = coef * (-ry * x1p / rx)
    cx = cos_p * cxp - sin_p * cyp + (x1 + x2) / 2.0
    cy = sin_p * cxp + cos_p * cyp + (y1 + y2) / 2.0

    def _vec_angle(ux: float, uy: float, vx: float, vy: float) -> float:
        dot = ux * vx + uy * vy
        n = math.hypot(ux, uy) * math.hypot(vx, vy)
        ang = math.acos(max(-1.0, min(1.0, dot / (n or 1.0))))
        return -ang if (ux * vy - uy * vx) < 0 else ang

    vx1 = (x1p - cxp) / rx
    vy1 = (y1p - cyp) / ry
    vx2 = (-x1p - cxp) / rx
    vy2 = (-y1p - cyp) / ry
    theta1 = _vec_angle(1.0, 0.0, vx1, vy1)
    dtheta = _vec_angle(vx1, vy1, vx2, vy2)
    if not sweep and dtheta > 0:
        dtheta -= 2.0 * math.pi
    elif sweep and dtheta < 0:
        dtheta += 2.0 * math.pi

    n_seg = max(6, int(math.ceil(abs(dtheta) / (math.pi / 12.0))), steps // 2)
    pts: list[tuple[float, float]] = []
    for i in range(1, n_seg + 1):
        ang = theta1 + dtheta * (i / n_seg)
        ex = rx * math.cos(ang)
        ey = ry * math.sin(ang)
        pts.append((cos_p * ex - sin_p * ey + cx, sin_p * ex + cos_p * ey + cy))
    return pts


def _parse_svg_path_subpaths(d_str: str) -> list[tuple[list[tuple[float, float]], bool]]:
    """Return a list of `(vertices, is_closed)` subpaths in SVG user coordinates."""
    tokens = _PATH_TOKEN_RE.findall(d_str)
    subpaths: list[tuple[list[tuple[float, float]], bool]] = []
    cur: list[tuple[float, float]] = []
    cx, cy = 0.0, 0.0
    sx, sy = 0.0, 0.0
    last_ctrl: tuple[float, float] | None = None
    last_cmd = ""
    idx = 0
    n = len(tokens)

    def _next_f() -> float:
        nonlocal idx
        v = float(tokens[idx])
        idx += 1
        return v

    def _has_num() -> bool:
        return idx < n and not tokens[idx][0].isalpha()

    cmd = ""
    while idx < n:
        if tokens[idx][0].isalpha():
            cmd = tokens[idx]
            idx += 1
        elif not cmd:
            break

        if cmd in ("M", "m"):
            first = True
            while _has_num():
                x = _next_f()
                y = _next_f()
                if cmd == "m":
                    x += cx
                    y += cy
                if first:
                    if len(cur) >= 2:
                        subpaths.append((cur, False))
                    cur = [(x, y)]
                    sx, sy = x, y
                    first = False
                else:
                    cur.append((x, y))
                cx, cy = x, y
            last_ctrl = None
            last_cmd = cmd
        elif cmd in ("Z", "z"):
            if len(cur) >= 2:
                if cur[-1] != (sx, sy):
                    cur.append((sx, sy))
                subpaths.append((cur, True))
            cur = []
            cx, cy = sx, sy
            last_ctrl = None
            last_cmd = cmd
            cmd = ""
        elif cmd in ("L", "l"):
            while _has_num():
                x = _next_f()
                y = _next_f()
                if cmd == "l":
                    x += cx
                    y += cy
                if not cur:
                    cur = [(cx, cy)]
                cur.append((x, y))
                cx, cy = x, y
            last_ctrl = None
            last_cmd = cmd
        elif cmd in ("H", "h"):
            while _has_num():
                x = _next_f()
                if cmd == "h":
                    x += cx
                if not cur:
                    cur = [(cx, cy)]
                cur.append((x, cy))
                cx = x
            last_ctrl = None
            last_cmd = cmd
        elif cmd in ("V", "v"):
            while _has_num():
                y = _next_f()
                if cmd == "v":
                    y += cy
                if not cur:
                    cur = [(cx, cy)]
                cur.append((cx, y))
                cy = y
            last_ctrl = None
            last_cmd = cmd
        elif cmd in ("C", "c"):
            while _has_num():
                x1, y1 = _next_f(), _next_f()
                x2, y2 = _next_f(), _next_f()
                x, y = _next_f(), _next_f()
                if cmd == "c":
                    x1, y1 = x1 + cx, y1 + cy
                    x2, y2 = x2 + cx, y2 + cy
                    x, y = x + cx, y + cy
                if not cur:
                    cur = [(cx, cy)]
                for s_i in range(1, 17):
                    t = s_i / 16.0
                    mt = 1.0 - t
                    px = mt**3 * cx + 3 * mt**2 * t * x1 + 3 * mt * t**2 * x2 + t**3 * x
                    py = mt**3 * cy + 3 * mt**2 * t * y1 + 3 * mt * t**2 * y2 + t**3 * y
                    cur.append((px, py))
                cx, cy = x, y
                last_ctrl = (x2, y2)
                last_cmd = cmd
        elif cmd in ("S", "s"):
            while _has_num():
                x2, y2 = _next_f(), _next_f()
                x, y = _next_f(), _next_f()
                if cmd == "s":
                    x2, y2 = x2 + cx, y2 + cy
                    x, y = x + cx, y + cy
                if last_cmd in ("C", "c", "S", "s") and last_ctrl is not None:
                    x1, y1 = 2 * cx - last_ctrl[0], 2 * cy - last_ctrl[1]
                else:
                    x1, y1 = cx, cy
                if not cur:
                    cur = [(cx, cy)]
                for s_i in range(1, 17):
                    t = s_i / 16.0
                    mt = 1.0 - t
                    px = mt**3 * cx + 3 * mt**2 * t * x1 + 3 * mt * t**2 * x2 + t**3 * x
                    py = mt**3 * cy + 3 * mt**2 * t * y1 + 3 * mt * t**2 * y2 + t**3 * y
                    cur.append((px, py))
                cx, cy = x, y
                last_ctrl = (x2, y2)
                last_cmd = cmd
        elif cmd in ("Q", "q"):
            while _has_num():
                x1, y1 = _next_f(), _next_f()
                x, y = _next_f(), _next_f()
                if cmd == "q":
                    x1, y1 = x1 + cx, y1 + cy
                    x, y = x + cx, y + cy
                if not cur:
                    cur = [(cx, cy)]
                for s_i in range(1, 15):
                    t = s_i / 14.0
                    mt = 1.0 - t
                    px = mt * mt * cx + 2 * mt * t * x1 + t * t * x
                    py = mt * mt * cy + 2 * mt * t * y1 + t * t * y
                    cur.append((px, py))
                cx, cy = x, y
                last_ctrl = (x1, y1)
                last_cmd = cmd
        elif cmd in ("T", "t"):
            while _has_num():
                x, y = _next_f(), _next_f()
                if cmd == "t":
                    x, y = x + cx, y + cy
                if last_cmd in ("Q", "q", "T", "t") and last_ctrl is not None:
                    x1, y1 = 2 * cx - last_ctrl[0], 2 * cy - last_ctrl[1]
                else:
                    x1, y1 = cx, cy
                if not cur:
                    cur = [(cx, cy)]
                for s_i in range(1, 15):
                    t = s_i / 14.0
                    mt = 1.0 - t
                    px = mt * mt * cx + 2 * mt * t * x1 + t * t * x
                    py = mt * mt * cy + 2 * mt * t * y1 + t * t * y
                    cur.append((px, py))
                cx, cy = x, y
                last_ctrl = (x1, y1)
                last_cmd = cmd
        elif cmd in ("A", "a"):
            while _has_num():
                rx = _next_f()
                ry = _next_f()
                rot = _next_f()
                laf = int(round(_next_f()))
                swf = int(round(_next_f()))
                x, y = _next_f(), _next_f()
                if cmd == "a":
                    x, y = x + cx, y + cy
                if not cur:
                    cur = [(cx, cy)]
                cur.extend(_arc_to_points(cx, cy, rx, ry, rot, laf, swf, x, y))
                cx, cy = x, y
            last_ctrl = None
            last_cmd = cmd
        else:
            idx += 1

    if len(cur) >= 2:
        subpaths.append((cur, False))
    return subpaths


def _parse_inline_style(style_str: str | None) -> dict[str, str]:
    if not style_str:
        return {}
    out: dict[str, str] = {}
    for pair in style_str.split(";"):
        if ":" in pair:
            k, v = pair.split(":", 1)
            out[k.strip().lower()] = v.strip()
    return out


def _local_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1].lower() if "}" in tag else tag.lower()


def _rounded_rect_subpath(
    x: float, y: float, w: float, h: float, rx: float, ry: float
) -> list[tuple[float, float]]:
    rx = max(0.0, min(rx, w / 2.0))
    ry = max(0.0, min(ry, h / 2.0))
    if rx < 1e-4 or ry < 1e-4:
        return [(x, y), (x + w, y), (x + w, y + h), (x, y + h), (x, y)]
    pts: list[tuple[float, float]] = []
    corners = [
        (x + w - rx, y + ry, -math.pi / 2, 0.0),
        (x + w - rx, y + h - ry, 0.0, math.pi / 2),
        (x + rx, y + h - ry, math.pi / 2, math.pi),
        (x + rx, y + ry, math.pi, 1.5 * math.pi),
    ]
    for cx_c, cy_c, a0, a1 in corners:
        for i in range(7):
            ang = a0 + (a1 - a0) * (i / 6.0)
            pts.append((cx_c + rx * math.cos(ang), cy_c + ry * math.sin(ang)))
    pts.append(pts[0])
    return pts


def _draw_thick_polyline(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    closed: bool,
    stroke_rgba: tuple[int, int, int, int],
    width_px: float,
    round_caps: bool = True,
) -> None:
    if len(pts) < 2:
        return
    w_i = max(1, int(round(width_px)))
    seq = pts + ([pts[0]] if closed and pts[-1] != pts[0] else [])
    draw.line(seq, fill=stroke_rgba, width=w_i, joint="curve")
    if round_caps and w_i >= 3:
        r_cap = width_px * 0.48
        endpoints = pts if closed else [pts[0], pts[-1]]
        for px, py in endpoints:
            draw.ellipse([px - r_cap, py - r_cap, px + r_cap, py + r_cap], fill=stroke_rgba)


@lru_cache(maxsize=256)
def _rasterize_svg_base(svg_xml: str, px_size: int) -> Image.Image:
    """Rasterize `svg_xml` into a crisp `px_size x px_size` RGBA Pillow Image via 4x supersampling."""
    ss = 4
    big = max(8, px_size * ss)
    vb_x, vb_y, vb_w, vb_h = _extract_svg_viewbox(svg_xml)
    scale = min(big / vb_w, big / vb_h)
    off_x = (big - vb_w * scale) * 0.5 - vb_x * scale
    off_y = (big - vb_h * scale) * 0.5 - vb_y * scale
    root_xform: Affine2D = (scale, 0.0, 0.0, scale, off_x, off_y)

    canvas = Image.new("RGBA", (big, big), (0, 0, 0, 0))
    root = ET.fromstring(svg_xml)

    def _walk(el: ET.Element, parent_state: dict[str, Any], parent_mat: Affine2D) -> None:
        tag = _local_tag(el.tag)
        if tag in ("defs", "clippath", "mask", "title", "desc", "metadata", "style"):
            return

        inl = _parse_inline_style(el.attrib.get("style"))
        state = dict(parent_state)
        for attr_k in (
            "fill",
            "stroke",
            "stroke-width",
            "stroke-linecap",
            "fill-rule",
            "fill-opacity",
            "stroke-opacity",
            "color",
        ):
            val = inl.get(attr_k) if attr_k in inl else el.attrib.get(attr_k)
            if val is not None:
                state[attr_k] = val
        op_raw = inl.get("opacity") if "opacity" in inl else el.attrib.get("opacity")
        if op_raw is not None:
            state["opacity"] = float(state["opacity"]) * max(0.0, min(1.0, _parse_svg_number(op_raw, 1.0)))

        mat = _mul_affine(parent_mat, _parse_svg_transform(el.attrib.get("transform")))

        if tag in ("svg", "g"):
            for child in el:
                _walk(child, state, mat)
            return

        subpaths: list[tuple[list[tuple[float, float]], bool]] = []
        if tag == "path":
            subpaths = _parse_svg_path_subpaths(el.attrib.get("d", ""))
        elif tag == "rect":
            rx_v = _parse_svg_number(el.attrib.get("rx"), 0.0)
            ry_v = _parse_svg_number(el.attrib.get("ry"), rx_v)
            if rx_v > 0 and ry_v == 0:
                ry_v = rx_v
            x_v = _parse_svg_number(el.attrib.get("x"), 0.0)
            y_v = _parse_svg_number(el.attrib.get("y"), 0.0)
            w_v = _parse_svg_number(el.attrib.get("width"), 0.0)
            h_v = _parse_svg_number(el.attrib.get("height"), 0.0)
            if w_v > 0 and h_v > 0:
                subpaths = [(_rounded_rect_subpath(x_v, y_v, w_v, h_v, rx_v, ry_v), True)]
        elif tag in ("circle", "ellipse"):
            cx_v = _parse_svg_number(el.attrib.get("cx"), 0.0)
            cy_v = _parse_svg_number(el.attrib.get("cy"), 0.0)
            if tag == "circle":
                rx_v = ry_v = _parse_svg_number(el.attrib.get("r"), 0.0)
            else:
                rx_v = _parse_svg_number(el.attrib.get("rx"), 0.0)
                ry_v = _parse_svg_number(el.attrib.get("ry"), 0.0)
            if rx_v > 0 and ry_v > 0:
                pts = [
                    (cx_v + rx_v * math.cos(2.0 * math.pi * i / 48.0), cy_v + ry_v * math.sin(2.0 * math.pi * i / 48.0))
                    for i in range(49)
                ]
                subpaths = [(pts, True)]
        elif tag in ("polygon", "polyline"):
            nums = [float(v) for v in re.findall(r"[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?", el.attrib.get("points", ""))]
            pts = [(nums[i], nums[i + 1]) for i in range(0, len(nums) - 1, 2)]
            if len(pts) >= 2:
                subpaths = [(pts, tag == "polygon")]
        elif tag == "line":
            x1 = _parse_svg_number(el.attrib.get("x1"), 0.0)
            y1 = _parse_svg_number(el.attrib.get("y1"), 0.0)
            x2 = _parse_svg_number(el.attrib.get("x2"), 0.0)
            y2 = _parse_svg_number(el.attrib.get("y2"), 0.0)
            subpaths = [([(x1, y1), (x2, y2)], False)]

        if not subpaths:
            return

        xformed = [([_apply_affine(mat, px, py) for px, py in sp], closed) for sp, closed in subpaths]
        cur_col = str(state.get("color", "#0f172a"))
        op_mul = float(state.get("opacity", 1.0))

        # 1. Fill (supports compound paths & even-odd / cutout holes cleanly!)
        if tag != "line":
            fill_paint = _resolve_svg_paint(state.get("fill", "#000000"), cur_col)
            if fill_paint is not None:
                fr, fg_c, fb, fa = fill_paint
                f_op = max(0.0, min(1.0, _parse_svg_number(state.get("fill-opacity"), 1.0)))
                eff_a = int(round(255 * fa * f_op * op_mul))
                if eff_a > 0:
                    if len(xformed) == 1:
                        pts_only = xformed[0][0]
                        if len(pts_only) >= 3:
                            layer = Image.new("RGBA", (big, big), (0, 0, 0, 0))
                            ImageDraw.Draw(layer).polygon(pts_only, fill=(fr, fg_c, fb, eff_a))
                            canvas.alpha_composite(layer)
                    else:
                        # XOR sub-masks (`ImageChops.difference` on 0/255 L masks) carves holes cleanly
                        acc_mask = Image.new("L", (big, big), 0)
                        for pts_sp, _ in xformed:
                            if len(pts_sp) >= 3:
                                sm = Image.new("L", (big, big), 0)
                                ImageDraw.Draw(sm).polygon(pts_sp, fill=255)
                                acc_mask = ImageChops.difference(acc_mask, sm)
                        color_layer = Image.new("RGBA", (big, big), (fr, fg_c, fb, eff_a))
                        comp = Image.new("RGBA", (big, big), (0, 0, 0, 0))
                        comp.paste(color_layer, (0, 0), mask=acc_mask)
                        canvas.alpha_composite(comp)

        # 2. Stroke
        stroke_paint = _resolve_svg_paint(state.get("stroke", "none"), cur_col)
        if stroke_paint is not None:
            sr, sg, sb, sa = stroke_paint
            s_op = max(0.0, min(1.0, _parse_svg_number(state.get("stroke-opacity"), 1.0)))
            eff_sa = int(round(255 * sa * s_op * op_mul))
            if eff_sa > 0:
                sw_user = _parse_svg_number(state.get("stroke-width"), 1.5)
                mat_scale = math.hypot(mat[0], mat[1])
                sw_px = max(1.0, sw_user * mat_scale)
                round_cap = str(state.get("stroke-linecap", "round")).lower() != "butt"
                s_layer = Image.new("RGBA", (big, big), (0, 0, 0, 0))
                s_draw = ImageDraw.Draw(s_layer)
                for pts_sp, closed in xformed:
                    _draw_thick_polyline(s_draw, pts_sp, closed, (sr, sg, sb, eff_sa), sw_px, round_cap)
                canvas.alpha_composite(s_layer)

    init_state = {
        "fill": "#000000",
        "stroke": "none",
        "stroke-width": "1.5",
        "stroke-linecap": "round",
        "fill-rule": "nonzero",
        "fill-opacity": "1",
        "stroke-opacity": "1",
        "opacity": 1.0,
        "color": "#0f172a",
    }
    _walk(root, init_state, root_xform)
    return canvas.resize((px_size, px_size), resample=Image.Resampling.LANCZOS)


def _apply_tint_and_opacity(
    base_rgba: Image.Image,
    tint_hex: str | None,
    opacity: float,
) -> Image.Image:
    im = base_rgba.convert("RGBA")
    r_ch, g_ch, b_ch, a_ch = im.split()
    if opacity < 0.999:
        a_ch = a_ch.point(lambda v: int(round(v * opacity)))
    if tint_hex is not None:
        tr, tg, tb = hex_to_rgb(tint_hex)
        solid = Image.new("RGBA", im.size, (tr, tg, tb, 255))
        solid.putalpha(a_ch)
        return solid
    if opacity < 0.999:
        return Image.merge("RGBA", (r_ch, g_ch, b_ch, a_ch))
    return im.copy()


def _recolor_svg_inner_xml(inner_xml: str, tint_hex: str) -> str:
    """Replace non-'none' fill and stroke color values inside an SVG inner fragment."""

    def _repl_attr(m: re.Match[str]) -> str:
        attr_name = m.group(1)
        quote = m.group(2)
        val = m.group(3).strip()
        if val.lower() in ("none", "transparent") or val.lower().startswith("url("):
            return m.group(0)
        return f"{attr_name}={quote}{tint_hex}{quote}"

    res = re.sub(r'\b(fill|stroke)\s*=\s*(["\'])([^"\']*)\2', _repl_attr, inner_xml)
    res = re.sub(
        r"(fill|stroke)\s*:\s*(?!none\b|transparent\b|url\()([^;\"']+)",
        rf"\1:{tint_hex}",
        res,
    )
    return res


def get_icon_cache_dir() -> Path:
    """Return the persistent local icon cache directory (`$FLUXIO_CACHE_DIR/icons` or `~/.cache/fluxio/icons`)."""
    env_override = os.environ.get("FLUXIO_CACHE_DIR", "").strip()
    if env_override:
        return Path(env_override).expanduser() / "icons"
    xdg_cache = os.environ.get("XDG_CACHE_HOME", "").strip()
    if xdg_cache:
        return Path(xdg_cache).expanduser() / "fluxio" / "icons"
    if sys.platform == "win32":
        local_app = os.environ.get("LOCALAPPDATA", "").strip()
        if local_app:
            return Path(local_app) / "fluxio" / "Cache" / "icons"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Caches" / "fluxio" / "icons"
    return Path.home() / ".cache" / "fluxio" / "icons"


def _http_get_bytes(url: str, timeout: float = 6.0) -> tuple[bytes, str]:
    """Fetch raw icon bytes and Content-Type header over HTTP/HTTPS."""
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "Fluxio/0.1 (+https://github.com/fluxio)",
            "Accept": "image/svg+xml,image/*,*/*;q=0.8",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read()
        ctype = str(resp.headers.get("Content-Type", ""))
        return (data, ctype)


def _normalize_simple_icons_slug(raw_slug: str) -> str:
    s = raw_slug.strip().lower()
    if s in _SIMPLE_ICONS_ALIASES:
        return _SIMPLE_ICONS_ALIASES[s]
    compact = (
        s.replace("+", "plus")
        .replace("#", "sharp")
        .replace("&", "and")
        .replace(".", "dot")
    )
    compact = re.sub(r"[\s_-]+", "", compact)
    compact = re.sub(r"[^a-z0-9]", "", compact)
    return _SIMPLE_ICONS_ALIASES.get(compact, compact)


def _resolve_remote_icon_source(spec_str: str) -> tuple[str, list[str], str | None] | None:
    """Resolve URLs or catalog prefixes (`si:...`, `lucide:...`, `<prefix>:...`) into `(cache_key, urls, fallback_hex)`."""
    low = spec_str.lower()
    if low.startswith(("http://", "https://")):
        return (f"url:{spec_str}", [spec_str], None)

    m = re.match(r"^([a-zA-Z][a-zA-Z0-9-]{1,30}):(.+)$", spec_str)
    if not m:
        return None

    prefix = m.group(1).lower()
    rest = m.group(2).strip()
    if prefix in ("http", "https", "data", "file") or not rest:
        return None

    if prefix in ("si", "simple-icons", "simpleicons"):
        if "/" in rest:
            slug_part, color_part = rest.split("/", 1)
        else:
            slug_part, color_part = rest, ""
        norm_slug = _normalize_simple_icons_slug(slug_part)
        if not norm_slug:
            raise ValueError(f"Invalid Simple Icons slug in {spec_str!r}.")
        c_hex = color_part.strip().lstrip("#")
        if c_hex:
            urls = [
                f"https://cdn.simpleicons.org/{norm_slug}/{c_hex}",
                f"https://api.iconify.design/simple-icons/{norm_slug}.svg",
            ]
            fb_col = f"#{c_hex}" if len(c_hex) in (3, 6) else _BRAND_FALLBACK_COLORS.get(norm_slug)
            return (f"si:{norm_slug}:{c_hex.lower()}", urls, fb_col)
        urls = [
            f"https://cdn.simpleicons.org/{norm_slug}",
            f"https://api.iconify.design/simple-icons/{norm_slug}.svg",
        ]
        return (f"si:{norm_slug}", urls, _BRAND_FALLBACK_COLORS.get(norm_slug))

    icon_name = rest.lstrip("/")
    return (
        f"iconify:{prefix}:{icon_name}",
        [f"https://api.iconify.design/{prefix}/{icon_name}.svg"],
        None,
    )


def _clean_xml_namespaces(elem: ET.Element) -> None:
    if "}" in elem.tag:
        elem.tag = elem.tag.split("}", 1)[1]
    for k in list(elem.attrib.keys()):
        if "}" in k:
            v = elem.attrib.pop(k)
            elem.attrib[k.split("}", 1)[1]] = v
    for ch in elem:
        _clean_xml_namespaces(ch)


def _normalize_svg_xml(svg_xml: str, fallback_color: str | None = None) -> str:
    """Normalize SVG XML with explicit `xmlns`, `viewBox`, pixel `width`/`height`, and resolved `currentColor`."""
    vb_x, vb_y, vb_w, vb_h = _extract_svg_viewbox(svg_xml)
    root = ET.fromstring(svg_xml)
    _clean_xml_namespaces(root)
    root.attrib["xmlns"] = "http://www.w3.org/2000/svg"
    if "viewBox" not in root.attrib and "viewbox" not in root.attrib:
        root.attrib["viewBox"] = f"{vb_x:g} {vb_y:g} {vb_w:g} {vb_h:g}"

    w_raw = root.attrib.get("width", "").strip().lower()
    h_raw = root.attrib.get("height", "").strip().lower()
    needs_px_dims = (
        not w_raw
        or not h_raw
        or any(u in w_raw or u in h_raw for u in ("em", "rem", "%", "pt", "vh", "vw"))
    )
    if needs_px_dims:
        max_side = max(vb_w, vb_h, 1.0)
        px_w = max(16, int(round(96.0 * vb_w / max_side)))
        px_h = max(16, int(round(96.0 * vb_h / max_side)))
        root.attrib["width"] = str(px_w)
        root.attrib["height"] = str(px_h)

    serialized = ET.tostring(root, encoding="unicode")
    repl_col = fallback_color or "#0f172a"
    serialized = re.sub(r"\bcurrentColor\b", repl_col, serialized, flags=re.IGNORECASE)
    return serialized


def _atomic_write_bytes(target: Path, payload: bytes) -> None:
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.parent / f".tmp_{os.getpid()}_{threading.get_ident()}_{target.name}"
        tmp.write_bytes(payload)
        tmp.replace(target)
    except OSError:
        pass


def _load_or_fetch_remote(
    cache_key: str,
    urls: Sequence[str],
    fallback_color: str | None,
) -> tuple[str, str | bytes]:
    """Load remote/catalog icon from persistent disk cache, or download once and cache on disk."""
    cache_dir = get_icon_cache_dir()
    safe_stem = re.sub(r"[^a-zA-Z0-9_-]+", "_", cache_key)[:40].strip("_") or "icon"
    digest = hashlib.sha1(cache_key.encode("utf-8")).hexdigest()[:12]
    svg_cache_path = cache_dir / f"{safe_stem}_{digest}.svg"
    bin_cache_path = cache_dir / f"{safe_stem}_{digest}.bin"

    if svg_cache_path.is_file():
        return ("svg", svg_cache_path.read_text(encoding="utf-8"))
    if bin_cache_path.is_file():
        return ("raster", bin_cache_path.read_bytes())

    last_err: Exception | None = None
    for url in urls:
        try:
            raw_bytes, ctype = _http_get_bytes(url)
            head = raw_bytes[:512].lstrip()
            is_svg = (
                "svg" in ctype.lower()
                or head.startswith(b"<svg")
                or (head.startswith(b"<?xml") and b"<svg" in head)
                or b"<svg" in head[:320]
            )
            if is_svg:
                svg_text = raw_bytes.decode("utf-8")
                norm_svg = _normalize_svg_xml(svg_text, fallback_color=fallback_color)
                _atomic_write_bytes(svg_cache_path, norm_svg.encode("utf-8"))
                return ("svg", norm_svg)
            _atomic_write_bytes(bin_cache_path, raw_bytes)
            return ("raster", raw_bytes)
        except (HTTPError, URLError, TimeoutError, OSError, ValueError) as exc:
            last_err = exc
            continue

    raise RuntimeError(
        f"Failed to download icon {cache_key!r} from {list(urls)}: {last_err}"
    ) from last_err


def _strip_svg_outer_tag(svg_xml: str) -> str:
    """Extract inner visual elements of `<svg ...>...</svg>`, preserving root presentation attributes."""
    root = ET.fromstring(svg_xml)
    _clean_xml_namespaces(root)

    pres_attrs: list[str] = []
    for attr_name in _SVG_PRESENTATION_ATTRS:
        val = root.attrib.get(attr_name)
        if val is not None and str(val).strip():
            pres_attrs.append(f'{attr_name}="{html.escape(str(val).strip())}"')

    children_xml = "".join(
        ET.tostring(ch, encoding="unicode")
        for ch in root
        if _local_tag(ch.tag) not in ("title", "desc", "metadata")
    )
    if pres_attrs:
        return f"<g {' '.join(pres_attrs)}>{children_xml}</g>"
    return children_xml


class Icon:
    """Reusable `.svg`/`.png` icon primitive supporting files, URLs, Simple Icons (`si:...`), and Lucide/Iconify (`lucide:...`)."""

    def __init__(
        self,
        source: str | Path,
        *,
        force_color: bool | str = False,
        scale: float = 1.0,
        rotate: float = 0.0,
        opacity: float = 1.0,
        anchor: str = "center",
        badge: str | bool | None = None,
        symbol: str = "◈",
    ) -> None:
        anc = str(anchor).strip().lower()
        if anc not in VALID_ICON_ANCHORS:
            raise ValueError(
                f"Invalid Icon anchor {anchor!r}. Expected one of {VALID_ICON_ANCHORS}."
            )
        self.anchor: str = anc
        self.scale: float = max(0.1, float(scale))
        self.rotate: float = float(rotate)
        self.opacity: float = max(0.05, min(1.0, float(opacity)))
        self.symbol: str = str(symbol).strip() or "◈"

        if isinstance(force_color, bool):
            self.force_color: bool | str = force_color
        elif isinstance(force_color, str) and force_color.strip():
            fc_s = force_color.strip()
            hex_to_rgb(fc_s)  # Validate `#hex` early
            self.force_color = fc_s
        else:
            raise ValueError("Icon force_color must be False, True, or a '#hex' color string.")

        if badge is True:
            self.badge: str | None = "#ffffff"
        elif badge is False or badge is None:
            self.badge = None
        else:
            b_s = str(badge).strip()
            hex_to_rgb(b_s)
            self.badge = b_s

        self.kind: str
        self.svg: str | None = None
        self.data_uri: str
        self.view_box: tuple[float, float, float, float] = (0.0, 0.0, 24.0, 24.0)

        if isinstance(source, Path):
            self._load_from_path(source)
        elif isinstance(source, str):
            s_trim = source.strip()
            if s_trim.startswith("<svg") or (s_trim.startswith("<?xml") and "<svg" in s_trim):
                self._init_from_svg_text(s_trim)
            elif s_trim.startswith("data:image/svg+xml"):
                if ";base64," in s_trim:
                    b64 = s_trim.split(";base64,", 1)[1]
                    self._init_from_svg_text(base64.b64decode(b64).decode("utf-8"))
                else:
                    raise ValueError("SVG data URI must be base64 encoded or raw '<svg>...</svg>'.")
            elif s_trim.startswith("data:image/"):
                self.kind = "raster"
                self.svg = None
                self.data_uri = s_trim
            else:
                remote = _resolve_remote_icon_source(s_trim)
                if remote is not None:
                    c_key, c_urls, fb_col = remote
                    r_kind, r_payload = _load_or_fetch_remote(c_key, c_urls, fb_col)
                    if r_kind == "svg":
                        assert isinstance(r_payload, str)
                        self._init_from_svg_text(r_payload)
                    else:
                        assert isinstance(r_payload, bytes)
                        self._init_from_raster_bytes(r_payload)
                else:
                    p = Path(s_trim)
                    if not p.is_file():
                        raise FileNotFoundError(
                            f"Icon source {source!r} is neither inline '<svg>...</svg>', a catalog/URL, nor an existing file."
                        )
                    self._load_from_path(p)
        else:
            raise TypeError(
                "fx.Icon expects a Path, '.svg'/'.png' path, HTTP(S) URL, catalog spec ('si:github', 'lucide:pizza'), or inline '<svg>'."
            )

        sig_payload = (
            f"{self.kind}|{self.svg or self.data_uri}|{self.force_color!r}|"
            f"{self.scale:.4f}|{self.rotate:.2f}|{self.opacity:.4f}|{self.anchor}|{self.badge}|{self.symbol}"
        )
        digest = hashlib.sha1(sig_payload.encode("utf-8")).hexdigest()[:10]
        self.id: str = f"icon_{digest}"

    @classmethod
    def brand(cls, slug: str, **kwargs: Any) -> Icon:
        """Load an official app, dev-tool, or AI brand logo from Simple Icons (e.g. `'github'`, `'claude'`, `'gemini'`, `'openai'`)."""
        clean = slug.strip()
        if clean.lower().startswith(("si:", "simple-icons:")):
            return cls(clean, **kwargs)
        return cls(f"si:{clean}", **kwargs)

    @classmethod
    def lucide(cls, name: str, **kwargs: Any) -> Icon:
        """Load a clean vector UI/object icon from Lucide (e.g. `'pizza'`, `'sandwich'`, `'cpu'`, `'rocket'`)."""
        clean = name.strip()
        if clean.lower().startswith("lucide:"):
            return cls(clean, **kwargs)
        return cls(f"lucide:{clean}", **kwargs)

    @classmethod
    def iconify(cls, spec: str, **kwargs: Any) -> Icon:
        """Load any icon from Iconify's 200k+ open-source catalog (e.g. `'mdi:hamburger'`, `'tabler:rocket'`, `'logos:python'`)."""
        clean = spec.strip()
        if ":" not in clean and "/" in clean:
            prefix, rest = clean.split("/", 1)
            clean = f"{prefix}:{rest}"
        return cls(clean, **kwargs)

    def _init_from_svg_text(self, svg_xml: str) -> None:
        norm = _normalize_svg_xml(svg_xml)
        self.kind = "svg"
        self.view_box = _extract_svg_viewbox(norm)
        self.svg = norm
        b64 = base64.b64encode(norm.encode("utf-8")).decode("ascii")
        self.data_uri = f"data:image/svg+xml;base64,{b64}"

    def _init_from_raster_bytes(self, raw_bytes: bytes) -> None:
        self.kind = "raster"
        self.svg = None
        with Image.open(io.BytesIO(raw_bytes)) as im:
            rgba_im = im.convert("RGBA")
            self.view_box = (0.0, 0.0, float(rgba_im.width), float(rgba_im.height))
            buf = io.BytesIO()
            rgba_im.save(buf, format="PNG")
            b64 = base64.b64encode(buf.getvalue()).decode("ascii")
            self.data_uri = f"data:image/png;base64,{b64}"

    def _load_from_path(self, path: Path) -> None:
        if not path.is_file():
            raise FileNotFoundError(f"Icon file not found: {path}")
        ext = path.suffix.lower()
        if ext == ".svg":
            self._init_from_svg_text(path.read_text(encoding="utf-8"))
        else:
            self._init_from_raster_bytes(path.read_bytes())

    def resolve_tint_color(self, target_color: str | None) -> str | None:
        if isinstance(self.force_color, str):
            return self.force_color
        if self.force_color is True:
            return target_color or "#38bdf8"
        return None

    def anchor_center_offset(self, half_size: float) -> tuple[float, float]:
        """Return `(dx, dy)` offset from anchor point `(x, y)` to the icon's geometric center."""
        if self.anchor == "bottom":
            return (0.0, -half_size)
        if self.anchor == "top":
            return (0.0, half_size)
        return (0.0, 0.0)

    def render_pillow(
        self,
        px_size: int,
        *,
        target_color: str | None = None,
        extra_alpha: float = 1.0,
    ) -> Image.Image:
        """Render this `Icon` into a `px_size x px_size` RGBA `Pillow` image (headless, 0 browser deps)."""
        sz = max(4, int(round(px_size)))
        if self.kind == "svg" and self.svg is not None:
            base_im = _rasterize_svg_base(self.svg, sz)
        else:
            b64 = self.data_uri.split(";base64,", 1)[1]
            with Image.open(io.BytesIO(base64.b64decode(b64))) as rim:
                base_im = rim.convert("RGBA").resize((sz, sz), resample=Image.Resampling.LANCZOS)

        tint = self.resolve_tint_color(target_color)
        out = _apply_tint_and_opacity(base_im, tint, self.opacity * max(0.0, min(1.0, extra_alpha)))
        if abs(self.rotate) > 1e-3:
            out = out.rotate(-self.rotate, resample=Image.Resampling.BICUBIC, expand=False)
        return out

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "kind": self.kind,
            "svg": self.svg,
            "data_uri": self.data_uri,
            "view_box": list(self.view_box),
            "force_color": self.force_color,
            "scale": self.scale,
            "rotate": self.rotate,
            "opacity": self.opacity,
            "anchor": self.anchor,
            "badge": self.badge,
            "symbol": self.symbol,
        }

    @classmethod
    def from_dict(cls, spec: Mapping[str, Any]) -> Icon:
        kind = str(spec.get("kind", "svg"))
        src = str(spec["svg"]) if (kind == "svg" and spec.get("svg")) else str(spec["data_uri"])
        inst = cls(
            src,
            force_color=spec.get("force_color", False),
            scale=float(spec.get("scale", 1.0)),
            rotate=float(spec.get("rotate", 0.0)),
            opacity=float(spec.get("opacity", 1.0)),
            anchor=str(spec.get("anchor", "center")),
            badge=spec.get("badge"),
            symbol=str(spec.get("symbol", "◈")),
        )
        if "id" in spec:
            inst.id = str(spec["id"])
        return inst

    def __repr__(self) -> str:
        ic_id = getattr(self, "id", "uninitialized")
        kind = getattr(self, "kind", "?")
        fc = getattr(self, "force_color", False)
        return f"<fluxio.Icon id={ic_id!r} kind={kind!r} force_color={fc!r}>"


def draw_icon_on_pillow(
    target_img: Image.Image,
    icon_spec: Mapping[str, Any],
    cx: float,
    cy: float,
    base_radius: float,
    target_color: str,
    alpha: float = 1.0,
    ignore_anchor: bool = False,
) -> None:
    """Composite `icon_spec` (with optional `badge`, `anchor`, `scale`, `rotate`) onto `target_img`."""
    icon = Icon.from_dict(icon_spec)
    half_sz = max(3.0, base_radius * icon.scale * 1.25)
    dx, dy = (0.0, 0.0) if ignore_anchor else icon.anchor_center_offset(half_sz)
    ic_cx = cx + dx
    ic_cy = cy + dy

    if icon.badge:
        b_r = half_sz * 1.18
        b_sz = max(6, int(math.ceil(b_r * 2 + 4)))
        b_im = Image.new("RGBA", (b_sz, b_sz), (0, 0, 0, 0))
        br, bg_c, bb = hex_to_rgb(icon.badge)
        eff_ba = int(round(255 * min(1.0, alpha)))
        is_dark_badge = (0.299 * br + 0.587 * bg_c + 0.114 * bb) < 72.0
        if is_dark_badge:
            tr, tg, tb = hex_to_rgb(target_color)
            b_outline = (tr, tg, tb, int(round(210 * min(1.0, alpha))))
            b_lw = max(1, int(round(1.5 * (base_radius / 11.0))))
        else:
            b_outline = (9, 13, 22, int(round(120 * min(1.0, alpha))))
            b_lw = 1
        c_mid = b_sz * 0.5
        ImageDraw.Draw(b_im).ellipse(
            [c_mid - b_r, c_mid - b_r, c_mid + b_r, c_mid + b_r],
            fill=(br, bg_c, bb, eff_ba),
            outline=b_outline,
            width=b_lw,
        )
        bx0 = int(round(ic_cx - c_mid))
        by0 = int(round(ic_cy - c_mid))
        _safe_alpha_composite(target_img, b_im, bx0, by0)

    px_half = half_sz * 0.76 if icon.badge else half_sz
    px_sz = max(6, int(round(px_half * 2.0)))
    ic_im = icon.render_pillow(px_sz, target_color=target_color, extra_alpha=alpha)
    ix0 = int(round(ic_cx - px_sz * 0.5))
    iy0 = int(round(ic_cy - px_sz * 0.5))
    _safe_alpha_composite(target_img, ic_im, ix0, iy0)


def _safe_alpha_composite(dst: Image.Image, src: Image.Image, x: int, y: int) -> None:
    sx0 = max(0, -x)
    sy0 = max(0, -y)
    dx0 = max(0, x)
    dy0 = max(0, y)
    if dx0 >= dst.width or dy0 >= dst.height or sx0 >= src.width or sy0 >= src.height:
        return
    w = min(src.width - sx0, dst.width - dx0)
    h = min(src.height - sy0, dst.height - dy0)
    if w <= 0 or h <= 0:
        return
    cropped = src.crop((sx0, sy0, sx0 + w, sy0 + h))
    dst.alpha_composite(cropped, dest=(dx0, dy0))


def render_icon_svg_markup(
    icon_spec: Mapping[str, Any],
    cx: float,
    cy: float,
    base_radius: float,
    target_color: str,
    alpha: float = 1.0,
    clip_attr: str = "",
    ignore_anchor: bool = False,
) -> str:
    """Return vector `<g>` SVG markup rendering `icon_spec` at `(cx, cy)`."""
    icon = Icon.from_dict(icon_spec)
    half_sz = max(2.5, base_radius * icon.scale * 1.25)
    dx, dy = (0.0, 0.0) if ignore_anchor else icon.anchor_center_offset(half_sz)
    ic_cx = cx + dx
    ic_cy = cy + dy
    eff_op = max(0.0, min(1.0, icon.opacity * alpha))
    tint = icon.resolve_tint_color(target_color)

    pieces: list[str] = [f'<g{clip_attr} opacity="{eff_op:.3f}">']
    if icon.badge:
        b_r = half_sz * 1.18
        br, bg_c, bb = hex_to_rgb(icon.badge)
        is_dark_badge = (0.299 * br + 0.587 * bg_c + 0.114 * bb) < 72.0
        b_stroke = html.escape(target_color) if is_dark_badge else "#090d16"
        b_sop = "0.82" if is_dark_badge else "0.45"
        b_sw = "1.4" if is_dark_badge else "1"
        pieces.append(
            f'<circle cx="{ic_cx:.2f}" cy="{ic_cy:.2f}" r="{b_r:.2f}" '
            f'fill="{html.escape(icon.badge)}" stroke="{b_stroke}" stroke-opacity="{b_sop}" stroke-width="{b_sw}" />'
        )

    glyph_half = half_sz * 0.76 if icon.badge else half_sz
    rot_tf = f" rotate({icon.rotate:.2f})" if abs(icon.rotate) > 1e-3 else ""
    if icon.kind == "svg" and icon.svg is not None:
        vb_x, vb_y, vb_w, vb_h = icon.view_box
        box_sz = glyph_half * 2.0
        sc = min(box_sz / vb_w, box_sz / vb_h)
        inner = _strip_svg_outer_tag(icon.svg)
        if tint is not None:
            inner = _recolor_svg_inner_xml(inner, html.escape(tint))
        col_attr = f' color="{html.escape(tint)}" fill="{html.escape(tint)}"' if tint else ""
        pieces.append(
            f'<g transform="translate({ic_cx:.2f} {ic_cy:.2f}){rot_tf} '
            f'scale({sc:.4f}) translate({-(vb_x + vb_w * 0.5):.2f} {-(vb_y + vb_h * 0.5):.2f})"{col_attr}>'
            f"{inner}</g>"
        )
    else:
        box_sz = glyph_half * 2.0
        pieces.append(
            f'<g transform="translate({ic_cx:.2f} {ic_cy:.2f}){rot_tf}">'
            f'<image href="{html.escape(icon.data_uri)}" x="{-glyph_half:.2f}" y="{-glyph_half:.2f}" '
            f'width="{box_sz:.2f}" height="{box_sz:.2f}" preserveAspectRatio="xMidYMid meet" /></g>'
        )
    pieces.append("</g>")
    return "".join(pieces)
