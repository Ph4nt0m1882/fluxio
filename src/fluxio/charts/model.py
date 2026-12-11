"""Level-3 `Model3D(Space3D)` — 3D mesh & procedural model viewer (.obj/.stl/.ply, NumPy, wireframe/solid/rainbow, isometric, exposition modes)."""

from __future__ import annotations

import colorsys
import html
import math
import struct
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from ..theme import resolve_cell_style
from ._space3d_render import (
    compute_space3d_viewport,
    lambert_shade_factor,
)
from .base import register_chart_renderers
from .families import (
    Space3D,
    project_space3d_point,
    sample_field_colormap_hex,
    shade_hex_color,
)


def _rgb_to_hex(r: float, g: float, b: float) -> str:
    if max(r, g, b) <= 1.0 + 1e-6 and min(r, g, b) >= 0.0:
        ri, gi, bi = int(round(r * 255)), int(round(g * 255)), int(round(b * 255))
    else:
        ri, gi, bi = int(round(r)), int(round(g)), int(round(b))
    ri = max(0, min(255, ri))
    gi = max(0, min(255, gi))
    bi = max(0, min(255, bi))
    return f"#{ri:02x}{gi:02x}{bi:02x}"


def _coerce_color_hex(c: Any, fallback: str = "#38bdf8") -> str:
    if c is None:
        return fallback
    if isinstance(c, str):
        s = c.strip()
        return s if s.startswith("#") else fallback
    if hasattr(c, "tolist"):
        c = c.tolist()
    if isinstance(c, Sequence) and len(c) >= 3:
        return _rgb_to_hex(float(c[0]), float(c[1]), float(c[2]))
    return fallback


# ---------------------------------------------------------------------------
# Procedural 3D Primitives
# ---------------------------------------------------------------------------


def _make_cube(size: float = 1.0, subdivisions: int = 1) -> tuple[list[list[float]], list[list[int]]]:
    h = size * 0.5
    n = max(1, int(subdivisions))
    if n == 1:
        verts = [
            [-h, -h, -h],
            [h, -h, -h],
            [h, h, -h],
            [-h, h, -h],
            [-h, -h, h],
            [h, -h, h],
            [h, h, h],
            [-h, h, h],
        ]
        quads = [
            (0, 3, 2, 1),  # bottom
            (4, 5, 6, 7),  # top
            (0, 1, 5, 4),  # front
            (2, 3, 7, 6),  # back
            (0, 4, 7, 3),  # left
            (1, 2, 6, 5),  # right
        ]
        faces: list[list[int]] = []
        for a, b, c, d in quads:
            faces.append([a, b, c])
            faces.append([a, c, d])
        return verts, faces

    # Subdivided cube for smooth procedural 3D textures (e.g. corner-to-corner rainbow gradient)
    verts_s: list[list[float]] = []
    faces_s: list[list[int]] = []
    face_specs = [
        # (origin, u_vec, v_vec)
        ((-h, -h, -h), (size, 0.0, 0.0), (0.0, size, 0.0)),  # bottom (-z)
        ((-h, -h, h), (size, 0.0, 0.0), (0.0, size, 0.0)),   # top (+z)
        ((-h, -h, -h), (size, 0.0, 0.0), (0.0, 0.0, size)),  # front (-y)
        ((-h, h, -h), (size, 0.0, 0.0), (0.0, 0.0, size)),   # back (+y)
        ((-h, -h, -h), (0.0, size, 0.0), (0.0, 0.0, size)),  # left (-x)
        ((h, -h, -h), (0.0, size, 0.0), (0.0, 0.0, size)),   # right (+x)
    ]
    for orig, uv, vv in face_specs:
        base_idx = len(verts_s)
        for i in range(n + 1):
            u = i / n
            for j in range(n + 1):
                v = j / n
                verts_s.append([
                    orig[0] + u * uv[0] + v * vv[0],
                    orig[1] + u * uv[1] + v * vv[1],
                    orig[2] + u * uv[2] + v * vv[2],
                ])
        for i in range(n):
            for j in range(n):
                a = base_idx + i * (n + 1) + j
                b = base_idx + (i + 1) * (n + 1) + j
                c = base_idx + (i + 1) * (n + 1) + (j + 1)
                d = base_idx + i * (n + 1) + (j + 1)
                faces_s.append([a, b, c])
                faces_s.append([a, c, d])
    return verts_s, faces_s


def _make_pyramid() -> tuple[list[list[float]], list[list[int]]]:
    verts = [
        [-0.5, -0.5, -0.4],
        [0.5, -0.5, -0.4],
        [0.5, 0.5, -0.4],
        [-0.5, 0.5, -0.4],
        [0.0, 0.0, 0.5],
    ]
    faces = [
        [0, 3, 2],
        [0, 2, 1],
        [0, 1, 4],
        [1, 2, 4],
        [2, 3, 4],
        [3, 0, 4],
    ]
    return verts, faces


def _make_octahedron() -> tuple[list[list[float]], list[list[int]]]:
    verts = [
        [0.0, 0.0, 0.6],
        [0.6, 0.0, 0.0],
        [0.0, 0.6, 0.0],
        [-0.6, 0.0, 0.0],
        [0.0, -0.6, 0.0],
        [0.0, 0.0, -0.6],
    ]
    faces = [
        [0, 1, 2],
        [0, 2, 3],
        [0, 3, 4],
        [0, 4, 1],
        [5, 2, 1],
        [5, 3, 2],
        [5, 4, 3],
        [5, 1, 4],
    ]
    return verts, faces


def _make_icosahedron() -> tuple[list[list[float]], list[list[int]]]:
    phi = (1.0 + math.sqrt(5.0)) * 0.5
    raw = [
        (-1, phi, 0), (1, phi, 0), (-1, -phi, 0), (1, -phi, 0),
        (0, -1, phi), (0, 1, phi), (0, -1, -phi), (0, 1, -phi),
        (phi, 0, -1), (phi, 0, 1), (-phi, 0, -1), (-phi, 0, 1),
    ]
    verts = [[float(x), float(y), float(z)] for x, y, z in raw]
    faces = [
        [0, 11, 5], [0, 5, 1], [0, 1, 7], [0, 7, 10], [0, 10, 11],
        [1, 5, 9], [5, 11, 4], [11, 10, 2], [10, 7, 6], [7, 1, 8],
        [3, 9, 4], [3, 4, 2], [3, 2, 6], [3, 6, 8], [3, 8, 9],
        [4, 9, 5], [2, 4, 11], [6, 2, 10], [8, 6, 7], [9, 8, 1],
    ]
    return verts, faces


def _make_sphere(lat_steps: int = 12, lon_steps: int = 20) -> tuple[list[list[float]], list[list[int]]]:
    verts: list[list[float]] = []
    for i in range(lat_steps + 1):
        theta = math.pi * i / lat_steps
        st, ct = math.sin(theta), math.cos(theta)
        for j in range(lon_steps):
            phi = 2.0 * math.pi * j / lon_steps
            verts.append([0.5 * st * math.cos(phi), 0.5 * st * math.sin(phi), 0.5 * ct])
    faces: list[list[int]] = []
    for i in range(lat_steps):
        for j in range(lon_steps):
            jn = (j + 1) % lon_steps
            a = i * lon_steps + j
            b = i * lon_steps + jn
            c = (i + 1) * lon_steps + jn
            d = (i + 1) * lon_steps + j
            if i > 0:
                faces.append([a, b, c])
            if i < lat_steps - 1:
                faces.append([a, c, d])
    return verts, faces


def _make_torus(major: float = 0.36, minor: float = 0.14, u_steps: int = 24, v_steps: int = 12) -> tuple[list[list[float]], list[list[int]]]:
    verts: list[list[float]] = []
    for i in range(u_steps):
        u = 2.0 * math.pi * i / u_steps
        cu, su = math.cos(u), math.sin(u)
        for j in range(v_steps):
            v = 2.0 * math.pi * j / v_steps
            cv, sv = math.cos(v), math.sin(v)
            r = major + minor * cv
            verts.append([r * cu, r * su, minor * sv])
    faces: list[list[int]] = []
    for i in range(u_steps):
        in_ = (i + 1) % u_steps
        for j in range(v_steps):
            jn = (j + 1) % v_steps
            a = i * v_steps + j
            b = in_ * v_steps + j
            c = in_ * v_steps + jn
            d = i * v_steps + jn
            faces.append([a, b, c])
            faces.append([a, c, d])
    return verts, faces


def _make_cylinder(segs: int = 20) -> tuple[list[list[float]], list[list[int]]]:
    verts: list[list[float]] = [[0.0, 0.0, -0.5], [0.0, 0.0, 0.5]]
    for j in range(segs):
        a = 2.0 * math.pi * j / segs
        verts.append([0.38 * math.cos(a), 0.38 * math.sin(a), -0.5])
        verts.append([0.38 * math.cos(a), 0.38 * math.sin(a), 0.5])
    faces: list[list[int]] = []
    for j in range(segs):
        jn = (j + 1) % segs
        b0, t0 = 2 + j * 2, 2 + j * 2 + 1
        b1, t1 = 2 + jn * 2, 2 + jn * 2 + 1
        faces.append([0, b1, b0])
        faces.append([1, t0, t1])
        faces.append([b0, b1, t1])
        faces.append([b0, t1, t0])
    return verts, faces


def _make_cone(segs: int = 20) -> tuple[list[list[float]], list[list[int]]]:
    verts: list[list[float]] = [[0.0, 0.0, -0.5], [0.0, 0.0, 0.5]]
    for j in range(segs):
        a = 2.0 * math.pi * j / segs
        verts.append([0.45 * math.cos(a), 0.45 * math.sin(a), -0.5])
    faces: list[list[int]] = []
    for j in range(segs):
        jn = (j + 1) % segs
        b0, b1 = 2 + j, 2 + jn
        faces.append([0, b1, b0])
        faces.append([b0, b1, 1])
    return verts, faces


_PRIMITIVE_BUILDERS = {
    "cube": _make_cube,
    "box": _make_cube,
    "pyramid": _make_pyramid,
    "octahedron": _make_octahedron,
    "icosahedron": _make_icosahedron,
    "sphere": _make_sphere,
    "torus": _make_torus,
    "cylinder": _make_cylinder,
    "cone": _make_cone,
}


# ---------------------------------------------------------------------------
# Pure-Python Mesh File Loaders (.obj, .stl, .ply)
# ---------------------------------------------------------------------------


def _load_obj(path: Path) -> tuple[list[list[float]], list[list[int]], list[str] | None]:
    verts: list[list[float]] = []
    v_cols: list[str] = []
    has_vcol = False
    faces: list[list[int]] = []
    for raw_line in path.read_text(encoding="utf-8", errors="ignore").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if parts[0] == "v" and len(parts) >= 4:
            verts.append([float(parts[1]), float(parts[2]), float(parts[3])])
            if len(parts) >= 7:
                has_vcol = True
                v_cols.append(_rgb_to_hex(float(parts[4]), float(parts[5]), float(parts[6])))
            else:
                v_cols.append("#38bdf8")
        elif parts[0] == "f" and len(parts) >= 4:
            idxs: list[int] = []
            for tok in parts[1:]:
                vi = int(tok.split("/")[0])
                idxs.append(vi - 1 if vi > 0 else len(verts) + vi)
            for k in range(1, len(idxs) - 1):
                faces.append([idxs[0], idxs[k], idxs[k + 1]])
    return verts, faces, (v_cols if has_vcol else None)


def _load_stl(path: Path) -> tuple[list[list[float]], list[list[int]], None]:
    raw = path.read_bytes()
    verts: list[list[float]] = []
    faces: list[list[int]] = []
    # Check binary STL size match
    if len(raw) >= 84:
        tri_count = struct.unpack_from("<I", raw, 80)[0]
        if 84 + tri_count * 50 == len(raw):
            v_map: dict[tuple[float, float, float], int] = {}
            off = 84
            for _ in range(tri_count):
                vals = struct.unpack_from("<12f", raw, off)
                off += 50
                f_idx: list[int] = []
                for k in range(3):
                    pt = (round(vals[3 + k * 3], 6), round(vals[4 + k * 3], 6), round(vals[5 + k * 3], 6))
                    vi = v_map.get(pt)
                    if vi is None:
                        vi = len(verts)
                        v_map[pt] = vi
                        verts.append([pt[0], pt[1], pt[2]])
                    f_idx.append(vi)
                faces.append(f_idx)
            return verts, faces, None
    # ASCII STL fallback
    txt = raw.decode("utf-8", errors="ignore")
    cur_tri: list[int] = []
    v_map_a: dict[tuple[float, float, float], int] = {}
    for line in txt.splitlines():
        s = line.strip()
        if s.lower().startswith("vertex "):
            parts = s.split()
            if len(parts) >= 4:
                pt = (round(float(parts[1]), 6), round(float(parts[2]), 6), round(float(parts[3]), 6))
                vi = v_map_a.get(pt)
                if vi is None:
                    vi = len(verts)
                    v_map_a[pt] = vi
                    verts.append([pt[0], pt[1], pt[2]])
                cur_tri.append(vi)
                if len(cur_tri) == 3:
                    faces.append(cur_tri)
                    cur_tri = []
    return verts, faces, None


def _load_ply(path: Path) -> tuple[list[list[float]], list[list[int]], list[str] | None]:
    lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    n_verts = 0
    n_faces = 0
    has_rgb = False
    header_end = 0
    for idx, line in enumerate(lines):
        s = line.strip()
        if s.startswith("element vertex "):
            n_verts = int(s.split()[-1])
        elif s.startswith("element face "):
            n_faces = int(s.split()[-1])
        elif s.endswith(" red") or s.endswith(" r"):
            has_rgb = True
        elif s == "end_header":
            header_end = idx + 1
            break
    verts: list[list[float]] = []
    v_cols: list[str] = []
    for line in lines[header_end : header_end + n_verts]:
        p = line.split()
        if len(p) >= 3:
            verts.append([float(p[0]), float(p[1]), float(p[2])])
            if has_rgb and len(p) >= 6:
                v_cols.append(_rgb_to_hex(float(p[3]), float(p[4]), float(p[5])))
            else:
                v_cols.append("#38bdf8")
    faces: list[list[int]] = []
    for line in lines[header_end + n_verts : header_end + n_verts + n_faces]:
        p = line.split()
        if len(p) >= 4:
            cnt = int(p[0])
            idxs = [int(p[1 + k]) for k in range(min(cnt, len(p) - 1))]
            for k in range(1, len(idxs) - 1):
                faces.append([idxs[0], idxs[k], idxs[k + 1]])
    return verts, faces, (v_cols if has_rgb else None)


def _normalize_mesh(
    verts: list[list[float]],
    faces: list[list[int]],
) -> tuple[list[list[float]], list[list[int]]]:
    if not verts:
        return [], []
    xs = [v[0] for v in verts]
    ys = [v[1] for v in verts]
    zs = [v[2] for v in verts]
    cx = 0.5 * (min(xs) + max(xs))
    cy = 0.5 * (min(ys) + max(ys))
    cz = 0.5 * (min(zs) + max(zs))
    span = max(max(xs) - min(xs), max(ys) - min(ys), max(zs) - min(zs), 1e-9)
    scale = 0.92 / span
    norm_v = [
        [round((v[0] - cx) * scale, 5), round((v[1] - cy) * scale, 5), round((v[2] - cz) * scale, 5)]
        for v in verts
    ]
    n_v = len(norm_v)
    valid_f = [
        [int(f[0]), int(f[1]), int(f[2])]
        for f in faces
        if len(f) >= 3 and 0 <= int(f[0]) < n_v and 0 <= int(f[1]) < n_v and 0 <= int(f[2]) < n_v
    ]
    return norm_v, valid_f


def _compute_face_colors(
    verts: list[list[float]],
    faces: list[list[int]],
    *,
    colors: Any = None,
    texture: str | None = None,
    cmap: str = "viridis",
    base_color: str = "#38bdf8",
) -> list[str]:
    n_f = len(faces)
    if n_f == 0:
        return []

    if colors is not None:
        if hasattr(colors, "tolist"):
            colors = colors.tolist()
        if isinstance(colors, Sequence) and not isinstance(colors, str):
            if len(colors) == n_f:
                return [_coerce_color_hex(c, base_color) for c in colors]
            if len(colors) == len(verts):
                v_hex = [_coerce_color_hex(c, base_color) for c in colors]
                return [v_hex[f[0]] for f in faces]

    if callable(texture):
        out_fn: list[str] = []
        for f in faces:
            p0, p1, p2 = verts[f[0]], verts[f[1]], verts[f[2]]
            cx = (p0[0] + p1[0] + p2[0]) / 3.0
            cy = (p0[1] + p1[1] + p2[1]) / 3.0
            cz = (p0[2] + p1[2] + p2[2]) / 3.0
            out_fn.append(_coerce_color_hex(texture(cx, cy, cz), base_color))
        return out_fn

    tex = str(texture or "").strip().lower()
    if tex == "rainbow":
        out: list[str] = []
        for f in faces:
            p0, p1, p2 = verts[f[0]], verts[f[1]], verts[f[2]]
            cx = (p0[0] + p1[0] + p2[0]) / 3.0
            cy = (p0[1] + p1[1] + p2[1]) / 3.0
            cz = (p0[2] + p1[2] + p2[2]) / 3.0
            # Continuous 3D diagonal spectrum: Red (0.0) -> Orange -> Yellow -> Green -> Cyan -> Blue -> Violet -> Pink (0.90)
            diag = (cx + cy + cz) / 1.38
            t = max(0.0, min(1.0, 0.5 * (diag + 1.0)))
            r, g, b = colorsys.hsv_to_rgb(t * 0.90, 0.88, 0.98)
            out.append(_rgb_to_hex(r, g, b))
        return out

    if tex == "normal":
        out = []
        for f in faces:
            p0, p1, p2 = verts[f[0]], verts[f[1]], verts[f[2]]
            ux, uy, uz = p1[0] - p0[0], p1[1] - p0[1], p1[2] - p0[2]
            vx, vy, vz = p2[0] - p0[0], p2[1] - p0[1], p2[2] - p0[2]
            nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
            nm = math.sqrt(nx * nx + ny * ny + nz * nz) or 1.0
            out.append(_rgb_to_hex(0.5 + 0.5 * (nx / nm), 0.5 + 0.5 * (ny / nm), 0.5 + 0.5 * (nz / nm)))
        return out

    if tex == "checker":
        out = []
        for f in faces:
            p0, p1, p2 = verts[f[0]], verts[f[1]], verts[f[2]]
            cx = int(math.floor(((p0[0] + p1[0] + p2[0]) / 3.0 + 0.5) * 4.0))
            cy = int(math.floor(((p0[1] + p1[1] + p2[1]) / 3.0 + 0.5) * 4.0))
            cz = int(math.floor(((p0[2] + p1[2] + p2[2]) / 3.0 + 0.5) * 4.0))
            out.append(base_color if (cx + cy + cz) % 2 == 0 else "#1e293b")
        return out

    if tex == "height":
        out = []
        for f in faces:
            cz = (verts[f[0]][2] + verts[f[1]][2] + verts[f[2]][2]) / 3.0
            t = max(0.0, min(1.0, cz + 0.5))
            out.append(sample_field_colormap_hex(t, cmap))
        return out

    return [base_color] * n_f


class Model3D(Space3D):
    """3D Mesh & Procedural Model visualization (`fx.Model3D` / `fx.model()`).

    Supports:
    - File loading (`.obj`, `.stl` ASCII/binary, `.ply`),
    - Procedural NumPy `(vertices, faces)` arrays & built-in primitives (`"cube"`, `"sphere"`, `"torus"`, `"icosahedron"`, ...),
    - Styles: `mode="solid" | "wireframe" | "both" | "xray"`, `projection="persp" | "ortho" | "isometric"`,
    - Exposition motion: `exposition="static" | "fix" | "rotate"`,
    - Color & procedural textures: `texture="rainbow" | "normal" | "checker" | "height"` or custom per-face/vertex `colors=`.
    """

    kind = "model"

    def __init__(
        self,
        source: Any = "cube",
        *,
        mode: str = "solid",
        exposition: str = "fix",
        rotate_speed: float = 36.0,
        texture: Any = None,
        subdivisions: int | None = None,
        colors: Any = None,
        edge_color: str | None = None,
        linewidth: float = 1.4,
        alpha: float = 0.94,
        show_axes: bool = False,
        projection: str = "persp",
        elev: float | None = None,
        azim: float | None = None,
        cmap: str = "viridis",
        card_title: str = "",
        label: str = "",
        color: str | None = None,
        description: str = "",
        **figure_kwargs: Any,
    ) -> None:
        proj_norm = str(projection or "persp").strip().lower()
        is_iso = proj_norm in ("iso", "isometric")
        eff_proj = "ortho" if (is_iso or proj_norm == "ortho") else "persp"
        eff_elev = 35.264 if (is_iso and elev is None) else (24.0 if elev is None else float(elev))
        eff_azim = 45.0 if (is_iso and azim is None) else (-48.0 if azim is None else float(azim))

        super().__init__(
            elev=eff_elev,
            azim=eff_azim,
            projection=eff_proj,
            cmap=cmap,
            colorbar=False,
            grid=show_axes,
            label=card_title or label,
            color=color,
            description=description,
            **figure_kwargs,
        )
        m_norm = str(mode or "solid").strip().lower()
        self.mode: str = m_norm if m_norm in ("solid", "wireframe", "both", "xray") else "solid"
        e_norm = str(exposition or "fix").strip().lower()
        self.exposition: str = e_norm if e_norm in ("static", "fix", "rotate") else "fix"
        self.rotate_speed: float = float(rotate_speed)
        self.texture: Any = texture if callable(texture) else (str(texture).strip().lower() if texture else None)
        self.edge_color: str | None = str(edge_color) if edge_color else None
        self.linewidth: float = max(0.5, float(linewidth))
        self.alpha: float = max(0.1, min(1.0, float(alpha)))
        self.show_axes: bool = bool(show_axes)

        auto_subdiv = (
            int(subdivisions)
            if subdivisions is not None
            else (8 if (self.texture is not None and self.mode != "wireframe") else 1)
        )
        raw_v, raw_f, loaded_cols = self._load_source(source, subdivisions=auto_subdiv)
        self._vertices, self._faces = _normalize_mesh(raw_v, raw_f)
        self._colors_raw = colors if colors is not None else loaded_cols

    @staticmethod
    def _load_source(source: Any, *, subdivisions: int = 1) -> tuple[list[list[float]], list[list[int]], Any]:
        if isinstance(source, Path) or (isinstance(source, str) and Path(source).exists()):
            p = Path(source)
            suf = p.suffix.lower()
            if suf == ".obj":
                return _load_obj(p)
            if suf == ".stl":
                return _load_stl(p)
            if suf == ".ply":
                return _load_ply(p)
            raise ValueError(f"Unsupported 3D model file format '{suf}'. Supported: .obj, .stl, .ply.")

        if isinstance(source, str):
            key = source.strip().lower()
            if key in ("cube", "box"):
                v, f = _make_cube(subdivisions=subdivisions)
                return v, f, None
            if key in _PRIMITIVE_BUILDERS:
                v, f = _PRIMITIVE_BUILDERS[key]()
                return v, f, None
            raise ValueError(
                f"Unknown 3D primitive or missing file '{source}'. "
                f"Available primitives: {', '.join(sorted(_PRIMITIVE_BUILDERS))}."
            )

        if isinstance(source, Mapping):
            v = source.get("vertices")
            f = source.get("faces")
            c = source.get("colors")
            return Model3D._coerce_vf(v, f), Model3D._coerce_faces(f), c

        if isinstance(source, (tuple, list)) and len(source) >= 2:
            v = Model3D._coerce_vf(source[0], source[1])
            f = Model3D._coerce_faces(source[1])
            c = source[2] if len(source) >= 3 else None
            return v, f, c

        raise TypeError("Model3D expects a primitive name, .obj/.stl/.ply path, (vertices, faces) tuple, or dict.")

    @staticmethod
    def _coerce_vf(verts: Any, _faces: Any = None) -> list[list[float]]:
        if hasattr(verts, "tolist"):
            verts = verts.tolist()
        return [[float(p[0]), float(p[1]), float(p[2])] for p in (verts or ())]

    @staticmethod
    def _coerce_faces(faces: Any) -> list[list[int]]:
        if hasattr(faces, "tolist"):
            faces = faces.tolist()
        out: list[list[int]] = []
        for f in (faces or ()):
            idxs = [int(i) for i in f]
            for k in range(1, len(idxs) - 1):
                out.append([idxs[0], idxs[k], idxs[k + 1]])
        return out

    @classmethod
    def cube(cls, **kwargs: Any) -> Model3D:
        return cls("cube", **kwargs)

    @classmethod
    def sphere(cls, **kwargs: Any) -> Model3D:
        return cls("sphere", **kwargs)

    @classmethod
    def torus(cls, **kwargs: Any) -> Model3D:
        return cls("torus", **kwargs)

    @classmethod
    def icosahedron(cls, **kwargs: Any) -> Model3D:
        return cls("icosahedron", **kwargs)

    @property
    def is_dynamic(self) -> bool:
        return self.exposition == "rotate"

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any],
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        del step_index, bake_duration, fps
        res = resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
        base_col = str(self.color or res.get("accent") or "#38bdf8")
        face_colors = _compute_face_colors(
            self._vertices,
            self._faces,
            colors=self._colors_raw,
            texture=self.texture,
            cmap=self.cmap,
            base_color=base_col,
        )
        cur_azim = self.azim + (float(t) * self.rotate_speed if self.exposition == "rotate" else 0.0)
        return {
            **self.to_space3d_base_dict(theme_dict=theme_dict),
            "kind": self.kind,
            "mode": self.mode,
            "exposition": self.exposition,
            "rotate_speed": self.rotate_speed,
            "texture": self.texture if isinstance(self.texture, str) else ("custom" if callable(self.texture) else None),
            "edge_color": self.edge_color,
            "linewidth": self.linewidth,
            "alpha": self.alpha,
            "show_axes": self.show_axes,
            "azim": cur_azim,
            "dynamic": self.is_dynamic,
            "vertices": self._vertices,
            "faces": self._faces,
            "face_colors": face_colors,
        }


def model(
    source: Any = "cube",
    *,
    mode: str = "solid",
    exposition: str = "fix",
    rotate_speed: float = 36.0,
    texture: Any = None,
    subdivisions: int | None = None,
    colors: Any = None,
    edge_color: str | None = None,
    linewidth: float = 1.4,
    alpha: float = 0.94,
    show_axes: bool = False,
    projection: str = "persp",
    elev: float | None = None,
    azim: float | None = None,
    cmap: str = "viridis",
    card_title: str = "",
    label: str = "",
    color: str | None = None,
    description: str = "",
    **figure_kwargs: Any,
) -> Model3D:
    """Create a standalone 3D mesh / procedural model visualization (`fx.Model3D`)."""
    return Model3D(
        source,
        mode=mode,
        exposition=exposition,
        rotate_speed=rotate_speed,
        texture=texture,
        subdivisions=subdivisions,
        colors=colors,
        edge_color=edge_color,
        linewidth=linewidth,
        alpha=alpha,
        show_axes=show_axes,
        projection=projection,
        elev=elev,
        azim=azim,
        cmap=cmap,
        card_title=card_title,
        label=label,
        color=color,
        description=description,
        **figure_kwargs,
    )


# ---------------------------------------------------------------------------
# Headless Pillow, SVG & Terminal Renderers
# ---------------------------------------------------------------------------


def _draw_model_pillow(
    tdraw: Any,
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
    del rw, rh
    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    w, h = float(cw), float(ch)
    is_rev = cs.get("variant") == "reverse"
    txt_col = cs["reverse_ink"] if is_rev else cs["text"]
    accent = cs["reverse_ink"] if is_rev else cs["accent"]

    pad_x = 16.0 * s
    top_y = 12.0 * s
    title = str(cell.get("label") or "").strip()
    if title:
        f_title = load_font(int(round(13.5 * fscale * s)), bold=True)
        tdraw.text((pad_x, top_y), title, fill=rgba(txt_col, 0.95), font=f_title)
        top_y += 22.0 * s

    verts = cell.get("vertices") or []
    faces = cell.get("faces") or []
    f_cols = cell.get("face_colors") or []
    if not verts or not faces:
        return

    elev = float(cell.get("elev", 24.0))
    azim = float(cell.get("azim", -48.0))
    persp = 0.0 if cell.get("projection") == "ortho" else 0.34
    cx, cy, scale = compute_space3d_viewport(pad_x, top_y, w - pad_x * 2, h - top_y - 14 * s)
    scale *= 1.15

    proj = [
        project_space3d_point(float(v[0]), float(v[1]), float(v[2]), cx, cy, scale, elev, azim, persp)
        for v in verts
    ]
    mode = str(cell.get("mode", "solid"))
    alpha = float(cell.get("alpha", 0.94))
    lw = max(1, int(round(float(cell.get("linewidth", 1.4)) * s)))
    edge_col = str(cell.get("edge_color") or accent)

    # Painter's sort back-to-front by average depth
    sorted_faces = []
    for idx, f in enumerate(faces):
        i0, i1, i2 = int(f[0]), int(f[1]), int(f[2])
        p0, p1, p2 = proj[i0], proj[i1], proj[i2]
        z_avg = (p0[2] + p1[2] + p2[2]) / 3.0
        sorted_faces.append((z_avg, idx, i0, i1, i2))
    sorted_faces.sort(key=lambda t: t[0], reverse=True)

    for _, idx, i0, i1, i2 in sorted_faces:
        p0, p1, p2 = proj[i0], proj[i1], proj[i2]
        pts = [(p0[0], p0[1]), (p1[0], p1[1]), (p2[0], p2[1])]
        base_c = str(f_cols[idx]) if idx < len(f_cols) else accent
        if mode == "wireframe":
            tdraw.line([pts[0], pts[1], pts[2], pts[0]], fill=rgba(base_c, 0.95), width=lw)
        else:
            shade = lambert_shade_factor(
                (verts[i0][0], verts[i0][1], verts[i0][2]),
                (verts[i1][0], verts[i1][1], verts[i1][2]),
                (verts[i2][0], verts[i2][1], verts[i2][2]),
            )
            shaded = shade_hex_color(base_c, shade)
            fill_a = 0.28 if mode == "xray" else alpha
            out_c = rgba(edge_col, 0.9) if mode in ("both", "xray") else rgba(shaded, 0.5)
            tdraw.polygon(pts, fill=rgba(shaded, fill_a), outline=out_c)
            if mode in ("both", "xray"):
                tdraw.line([pts[0], pts[1], pts[2], pts[0]], fill=rgba(edge_col, 0.85), width=lw)


def _draw_model_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    parts: list[str] = []
    is_rev = cs.get("variant") == "reverse"
    txt_col = cs["reverse_ink"] if is_rev else cs["text"]
    accent = cs["reverse_ink"] if is_rev else cs["accent"]
    font = html.escape(str(cs.get("font", "Inter, sans-serif")))

    pad_x = 16.0
    top_y = ry + 14.0
    title = str(cell.get("label") or "").strip()
    if title:
        parts.append(
            f'<text x="{rx + pad_x:.1f}" y="{top_y + 12:.1f}" fill="{txt_col}" '
            f'font-family="{font}" font-size="13.5" font-weight="700">{html.escape(title)}</text>'
        )
        top_y += 22.0

    verts = cell.get("vertices") or []
    faces = cell.get("faces") or []
    f_cols = cell.get("face_colors") or []
    if not verts or not faces:
        return parts

    elev = float(cell.get("elev", 24.0))
    azim = float(cell.get("azim", -48.0))
    persp = 0.0 if cell.get("projection") == "ortho" else 0.34
    cx, cy, scale = compute_space3d_viewport(rx + pad_x, top_y, rw - pad_x * 2, ry + rh - top_y - 12.0)
    scale *= 1.15

    proj = [
        project_space3d_point(float(v[0]), float(v[1]), float(v[2]), cx, cy, scale, elev, azim, persp)
        for v in verts
    ]
    mode = str(cell.get("mode", "solid"))
    alpha = float(cell.get("alpha", 0.94))
    lw = float(cell.get("linewidth", 1.4))
    edge_col = str(cell.get("edge_color") or accent)

    sorted_faces = sorted(
        ((proj[f[0]][2] + proj[f[1]][2] + proj[f[2]][2], idx, f[0], f[1], f[2]) for idx, f in enumerate(faces)),
        key=lambda t: t[0],
        reverse=True,
    )
    for _, idx, i0, i1, i2 in sorted_faces:
        p0, p1, p2 = proj[i0], proj[i1], proj[i2]
        pts_s = f"{p0[0]:.1f},{p0[1]:.1f} {p1[0]:.1f},{p1[1]:.1f} {p2[0]:.1f},{p2[1]:.1f}"
        base_c = str(f_cols[idx]) if idx < len(f_cols) else accent
        if mode == "wireframe":
            parts.append(
                f'<polygon points="{pts_s}" fill="none" stroke="{base_c}" stroke-width="{lw:.1f}" stroke-linejoin="round"/>'
            )
        else:
            shade = lambert_shade_factor(
                (verts[i0][0], verts[i0][1], verts[i0][2]),
                (verts[i1][0], verts[i1][1], verts[i1][2]),
                (verts[i2][0], verts[i2][1], verts[i2][2]),
            )
            shaded = shade_hex_color(base_c, shade)
            fill_op = 0.28 if mode == "xray" else alpha
            st_col = edge_col if mode in ("both", "xray") else shaded
            st_w = lw if mode in ("both", "xray") else 0.5
            parts.append(
                f'<polygon points="{pts_s}" fill="{shaded}" fill-opacity="{fill_op:.2f}" '
                f'stroke="{st_col}" stroke-width="{st_w:.1f}" stroke-linejoin="round"/>'
            )
    return parts


def _draw_model_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    del colors, helpers
    verts = cell.get("vertices") or []
    faces = cell.get("faces") or []
    title = str(cell.get("label") or "3D Model")
    lines = [f"{title} ({len(verts)}v / {len(faces)}f · {cell.get('mode')} · {cell.get('exposition')})"[:inner_w]]
    grid_h = max(4, inner_h - 1)
    grid = [[" " for _ in range(inner_w)] for _ in range(grid_h)]
    if verts:
        elev = float(cell.get("elev", 24.0))
        azim = float(cell.get("azim", -48.0))
        cx, cy = inner_w * 0.5, grid_h * 0.5
        sc = min(inner_w * 0.42, grid_h * 0.8)
        proj = [project_space3d_point(float(v[0]), float(v[1]), float(v[2]), cx, cy, sc, elev, azim, 0.25) for v in verts]
        for px, py, _ in proj:
            ix, iy = int(round(px)), int(round(py * 0.5 + cy * 0.5))
            if 0 <= ix < inner_w and 0 <= iy < grid_h:
                grid[iy][ix] = "●"
    for row in grid:
        lines.append("".join(row))
    return lines[:inner_h]


register_chart_renderers(
    "model",
    pillow=_draw_model_pillow,
    svg=_draw_model_svg,
    tui=_draw_model_tui,
)
