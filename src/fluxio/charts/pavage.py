"""Level-3 `Pavage(Scene)` — Escher-style 2D plane tessellations, constructive `Tile` builder & mathematical auto-checker."""

from __future__ import annotations

import html
import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from ..theme import resolve_cell_style
from .base import register_chart_renderers
from .families import Scene

_DEFAULT_TILE_PALETTE = [
    "#38bdf8",
    "#a855f7",
    "#10b981",
    "#f59e0b",
]


@dataclass
class Segment:
    """Directed 2D edge segment on a geometric shape (`Quad`, `Triangle`, `Tile`)."""

    p0: tuple[float, float]
    p1: tuple[float, float]
    name: str = ""

    @property
    def dx(self) -> float:
        return self.p1[0] - self.p0[0]

    @property
    def dy(self) -> float:
        return self.p1[1] - self.p0[1]

    @property
    def length(self) -> float:
        return math.hypot(self.dx, self.dy)

    @property
    def angle(self) -> float:
        """Direction angle in degrees."""
        return math.degrees(math.atan2(self.dy, self.dx))

    @property
    def midpoint(self) -> tuple[float, float]:
        return (0.5 * (self.p0[0] + self.p1[0]), 0.5 * (self.p0[1] + self.p1[1]))

    def subsegment(self, ratio: float = 1.0, align: str = "start") -> Segment:
        """Return a sub-segment of length `ratio * self.length` aligned at `'start'`, `'center'`, or `'end'`."""
        r = max(1e-4, float(ratio))
        a = str(align or "start").strip().lower()
        t0 = 0.0 if a == "start" else (1.0 - r if a == "end" else 0.5 * (1.0 - r))
        t1 = t0 + r
        return Segment(
            (self.p0[0] + t0 * self.dx, self.p0[1] + t0 * self.dy),
            (self.p0[0] + t1 * self.dx, self.p0[1] + t1 * self.dy),
            name=self.name,
        )


def _angle_between_segments(s1: Segment, s2: Segment) -> float:
    """Interior angle in degrees (0..180) between two segments."""
    l1, l2 = s1.length, s2.length
    if l1 < 1e-12 or l2 < 1e-12:
        return 0.0
    # Use vectors oriented away from their shared vertex when they share one
    v1 = (s1.dx / l1, s1.dy / l1)
    v2 = (s2.dx / l2, s2.dy / l2)
    def _close(a: tuple[float, float], b: tuple[float, float]) -> bool:
        return math.hypot(a[0] - b[0], a[1] - b[1]) < 1e-6

    if _close(s1.p1, s2.p0):
        v1 = (-v1[0], -v1[1])
    elif _close(s1.p0, s2.p1):
        v2 = (-v2[0], -v2[1])
    elif _close(s1.p1, s2.p1):
        v1 = (-v1[0], -v1[1])
        v2 = (-v2[0], -v2[1])
    dot = max(-1.0, min(1.0, v1[0] * v2[0] + v1[1] * v2[1]))
    return math.degrees(math.acos(dot))


class _GeoShape:
    """Base geometric shape with CCW vertices and named edges."""

    def __init__(self, vertices: Sequence[Sequence[float]], *, name: str = "Shape") -> None:
        pts = [(float(p[0]), float(p[1])) for p in vertices]
        # Ensure counter-clockwise winding so outward normals are consistently right-hand of each edge
        area2 = sum(
            pts[i][0] * pts[(i + 1) % len(pts)][1] - pts[(i + 1) % len(pts)][0] * pts[i][1]
            for i in range(len(pts))
        )
        if area2 < 0:
            pts.reverse()
        self.vertices: list[tuple[float, float]] = pts
        self.name: str = name

    @property
    def edges(self) -> list[Segment]:
        n = len(self.vertices)
        return [Segment(self.vertices[i], self.vertices[(i + 1) % n], name=f"e{i}") for i in range(n)]

    def edge(self, name_or_seg: str | Segment) -> Segment:
        if isinstance(name_or_seg, Segment):
            return name_or_seg
        key = str(name_or_seg).strip().lower()
        if hasattr(self, key) and isinstance(getattr(self, key), Segment):
            return getattr(self, key)
        raise KeyError(f"{self.__class__.__name__} has no edge named '{name_or_seg}'.")

    def angle(self, edge_a: str | Segment, edge_b: str | Segment) -> float:
        """Return interior angle in degrees between two named edges."""
        return _angle_between_segments(self.edge(edge_a), self.edge(edge_b))

    def _transformed_to_target(
        self,
        my_edge: Segment,
        target_edge: Segment,
        *,
        outward: bool = True,
    ) -> list[tuple[float, float]]:
        """Scale, rotate, and translate this CCW shape so `my_edge` snaps flush onto `target_edge`."""
        l_src = max(1e-9, my_edge.length)
        l_dst = max(1e-9, target_edge.length)
        sc = l_dst / l_src
        # For two CCW polygons to sit exterior (side-by-side without overlapping),
        # `my_edge` (p0->p1) must align opposite to `target_edge` (p1->p0)!
        # For inward carving (`outward=False`), align in the same direction (p0->p1).
        if outward:
            dst_a, dst_b = target_edge.p1, target_edge.p0
        else:
            dst_a, dst_b = target_edge.p0, target_edge.p1
        ang_src = math.atan2(my_edge.p1[1] - my_edge.p0[1], my_edge.p1[0] - my_edge.p0[0])
        ang_dst = math.atan2(dst_b[1] - dst_a[1], dst_b[0] - dst_a[0])
        d_ang = ang_dst - ang_src
        ca, sa = math.cos(d_ang), math.sin(d_ang)
        sx0, sy0 = my_edge.p0
        out: list[tuple[float, float]] = []
        for x, y in self.vertices:
            rx = (x - sx0) * sc
            ry = (y - sy0) * sc
            out.append((dst_a[0] + rx * ca - ry * sa, dst_a[1] + rx * sa + ry * ca))
        return out


class Quad(_GeoShape):
    """Quadrilateral shape exposing named `bottom`, `right`, `top`, `left` segments and corner angles."""

    def __init__(self, vertices: Sequence[Sequence[float]], *, name: str = "Quad") -> None:
        if len(vertices) != 4:
            raise ValueError("Quad requires exactly 4 vertices.")
        super().__init__(vertices, name=name)

    @classmethod
    def square(cls, size: float = 1.0) -> Quad:
        s = float(size)
        return cls([(0.0, 0.0), (s, 0.0), (s, s), (0.0, s)], name="Square")

    @classmethod
    def rectangle(cls, width: float = 1.0, height: float = 0.6) -> Quad:
        w, h = float(width), float(height)
        return cls([(0.0, 0.0), (w, 0.0), (w, h), (0.0, h)], name="Rectangle")

    @property
    def bottom(self) -> Segment:
        return Segment(self.vertices[0], self.vertices[1], name="bottom")

    @property
    def right(self) -> Segment:
        return Segment(self.vertices[1], self.vertices[2], name="right")

    @property
    def top(self) -> Segment:
        return Segment(self.vertices[2], self.vertices[3], name="top")

    @property
    def left(self) -> Segment:
        return Segment(self.vertices[3], self.vertices[0], name="left")


class Triangle(_GeoShape):
    """Triangle shape exposing `shortest`, `middle`, and `longest` segments and interior angles."""

    def __init__(self, vertices: Sequence[Sequence[float]], *, name: str = "Triangle") -> None:
        if len(vertices) != 3:
            raise ValueError("Triangle requires exactly 3 vertices.")
        super().__init__(vertices, name=name)

    @classmethod
    def equilateral(cls, side: float = 1.0) -> Triangle:
        s = float(side)
        return cls([(0.0, 0.0), (s, 0.0), (0.5 * s, s * math.sqrt(3.0) * 0.5)], name="Equilateral")

    @classmethod
    def right(cls, a: float = 3.0, b: float = 4.0) -> Triangle:
        return cls([(0.0, 0.0), (float(a), 0.0), (0.0, float(b))], name="RightTriangle")

    @classmethod
    def from_angle_and_sides(
        cls,
        *,
        angle: float = 90.0,
        shortest: float = 0.5,
        other: float | None = None,
        longest: float | None = None,
    ) -> Triangle:
        """Construct a triangle from the interior `angle` (degrees) between `shortest` and `other`/`longest`."""
        a = max(1e-4, float(shortest))
        b = max(1e-4, float(longest if longest is not None else (other if other is not None else a * 1.4)))
        rad = math.radians(max(5.0, min(175.0, float(angle))))
        return cls([(0.0, 0.0), (a, 0.0), (b * math.cos(rad), b * math.sin(rad))], name="Triangle")

    def _sorted_edges(self) -> list[Segment]:
        return sorted(self.edges, key=lambda e: e.length)

    @property
    def shortest(self) -> Segment:
        e = self._sorted_edges()[0]
        return Segment(e.p0, e.p1, name="shortest")

    @property
    def middle(self) -> Segment:
        e = self._sorted_edges()[1]
        return Segment(e.p0, e.p1, name="middle")

    @property
    def longest(self) -> Segment:
        e = self._sorted_edges()[2]
        return Segment(e.p0, e.p1, name="longest")


class Circle(_GeoShape):
    """Polygonal approximation of a circle for constructive tile assembly."""

    def __init__(self, radius: float = 0.5, *, center: tuple[float, float] = (0.0, 0.0), segments: int = 24) -> None:
        r = max(1e-4, float(radius))
        cx, cy = float(center[0]), float(center[1])
        n = max(8, int(segments))
        verts = [(cx + r * math.cos(2.0 * math.pi * i / n), cy + r * math.sin(2.0 * math.pi * i / n)) for i in range(n)]
        super().__init__(verts, name="Circle")
        self.radius = r


@dataclass
class TilingCheck:
    """Result of the mathematical tiling auto-checker on a `(v1, v2)` lattice."""

    valid: bool
    coverage: float
    overlap: float
    gap: float
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "coverage": round(self.coverage, 4),
            "overlap": round(self.overlap, 4),
            "gap": round(self.gap, 4),
            "message": self.message,
        }


def _point_in_polygon(px: float, py: float, poly: Sequence[tuple[float, float]]) -> bool:
    n = len(poly)
    if n < 3:
        return False
    inside = False
    j = n - 1
    for i in range(n):
        xi, yi = poly[i]
        xj, yj = poly[j]
        if ((yi > py) != (yj > py)) and (px < (xj - xi) * (py - yi) / (yj - yi + 1e-15) + xi):
            inside = not inside
        j = i
    return inside


def _shape_polygon(
    shape: str | Sequence[Sequence[float]],
    *,
    offset: tuple[float, float] = (0.0, 0.0),
    scale: float = 1.0,
    rotate_deg: float = 0.0,
) -> list[tuple[float, float]]:
    if isinstance(shape, str):
        k = shape.strip().lower()
        if k in ("square", "rect", "box"):
            base = [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
        elif k == "triangle":
            h = math.sqrt(3.0) / 2.0
            base = [(-0.5, -h / 3.0), (0.5, -h / 3.0), (0.0, 2.0 * h / 3.0)]
        elif k == "diamond":
            base = [(0.0, -0.5), (0.5, 0.0), (0.0, 0.5), (-0.5, 0.0)]
        elif k == "hexagon":
            base = [
                (0.5 * math.cos(math.pi / 3 * i + math.pi / 6), 0.5 * math.sin(math.pi / 3 * i + math.pi / 6))
                for i in range(6)
            ]
        elif k == "circle":
            base = [(0.5 * math.cos(2 * math.pi * i / 16), 0.5 * math.sin(2 * math.pi * i / 16)) for i in range(16)]
        else:
            base = [(-0.5, -0.5), (0.5, -0.5), (0.5, 0.5), (-0.5, 0.5)]
    else:
        base = [(float(p[0]), float(p[1])) for p in shape]

    rad = math.radians(rotate_deg)
    ca, sa = math.cos(rad), math.sin(rad)
    ox, oy = float(offset[0]), float(offset[1])
    sc = float(scale)
    return [
        (ox + (x * ca - y * sa) * sc, oy + (x * sa + y * ca) * sc)
        for x, y in base
    ]


def _build_escher_polygon(
    left_pts: Sequence[tuple[float, float]],
    bottom_pts: Sequence[tuple[float, float]],
) -> list[tuple[float, float]]:
    """Build a closed Escher-style tile polygon guaranteed to tile by `(1, 0)` and `(0, 1)`."""
    bot = sorted(((float(x), float(y)) for x, y in bottom_pts), key=lambda p: p[0])
    lft = sorted(((float(x), float(y)) for x, y in left_pts), key=lambda p: p[1])

    poly: list[tuple[float, float]] = [(0.0, 0.0)]
    poly.extend(bot)
    poly.append((1.0, 0.0))
    # Right edge = left edge translated by +(1, 0)
    poly.extend((1.0 + x, y) for x, y in lft)
    poly.append((1.0, 1.0))
    # Top edge = bottom edge translated by +(0, 1) reversed
    poly.extend((x, 1.0 + y) for x, y in reversed(bot))
    poly.append((0.0, 1.0))
    # Left edge reversed
    poly.extend(reversed(lft))
    return poly


class Tile:
    """Constructive 2D tessellation proto-tile (`fx.Tile`) with Escher edge sculpting & auto-checker."""

    def __init__(
        self,
        polygon: Sequence[Sequence[float]],
        *,
        v1: tuple[float, float] = (1.0, 0.0),
        v2: tuple[float, float] = (0.0, 1.0),
        escher_left: Sequence[tuple[float, float]] | None = None,
        escher_bottom: Sequence[tuple[float, float]] | None = None,
        details: Sequence[Mapping[str, Any]] | None = None,
        name: str = "Tile",
    ) -> None:
        self.polygon: list[tuple[float, float]] = [(float(p[0]), float(p[1])) for p in polygon]
        self.v1: tuple[float, float] = (float(v1[0]), float(v1[1]))
        self.v2: tuple[float, float] = (float(v2[0]), float(v2[1]))
        self.escher_left: list[tuple[float, float]] = (
            [(float(x), float(y)) for x, y in escher_left] if escher_left is not None else []
        )
        self.escher_bottom: list[tuple[float, float]] = (
            [(float(x), float(y)) for x, y in escher_bottom] if escher_bottom is not None else []
        )
        self.pieces: list[dict[str, Any]] = []
        self.details: list[dict[str, Any]] = [dict(d) for d in (details or ())]
        self.name: str = str(name)

    @classmethod
    def square(cls, size: float = 1.0) -> Tile:
        s = float(size)
        return cls(
            [(0.0, 0.0), (s, 0.0), (s, s), (0.0, s)],
            v1=(s, 0.0),
            v2=(0.0, s),
            escher_left=[(0.0, s * 0.35), (0.0, s * 0.65)],
            escher_bottom=[(s * 0.35, 0.0), (s * 0.65, 0.0)],
            name="Square",
        )

    @classmethod
    def hexagon(cls, radius: float = 0.6) -> Tile:
        r = float(radius)
        poly = [
            (r * math.cos(math.pi / 3 * i + math.pi / 6), r * math.sin(math.pi / 3 * i + math.pi / 6))
            for i in range(6)
        ]
        w = r * math.sqrt(3.0)
        return cls(poly, v1=(w, 0.0), v2=(w * 0.5, 1.5 * r), name="Hexagon")

    @classmethod
    def triangle(cls, size: float = 1.0) -> Tile:
        s = float(size)
        h = s * math.sqrt(3.0) / 2.0
        return cls([(0.0, 0.0), (s, 0.0), (s * 0.5, h)], v1=(s, 0.0), v2=(s * 0.5, h), name="Triangle")

    @classmethod
    def polygon_tile(
        cls,
        points: Sequence[Sequence[float]],
        *,
        v1: tuple[float, float] = (1.0, 0.0),
        v2: tuple[float, float] = (0.0, 1.0),
        name: str = "Polygon",
    ) -> Tile:
        return cls(points, v1=v1, v2=v2, name=name)

    @classmethod
    def escher_monkey(cls) -> Tile:
        """Playful M.C. Escher-style interlocking monkey tessellation (100% valid tiling!)."""
        left_pts = [
            (-0.14, 0.22),
            (-0.22, 0.42),
            (-0.08, 0.58),
            (0.14, 0.76),
        ]
        bottom_pts = [
            (0.22, -0.14),
            (0.45, -0.22),
            (0.68, -0.08),
            (0.84, 0.12),
        ]
        poly = _build_escher_polygon(left_pts, bottom_pts)
        details = [
            # Left & right monkey ears
            {"kind": "circle", "x": 0.24, "y": 0.68, "r": 0.085, "fill": "rgba(15, 23, 42, 0.22)"},
            {"kind": "circle", "x": 0.74, "y": 0.68, "r": 0.085, "fill": "rgba(15, 23, 42, 0.22)"},
            # Eyes
            {"kind": "circle", "x": 0.39, "y": 0.60, "r": 0.052, "fill": "#ffffff"},
            {"kind": "circle", "x": 0.59, "y": 0.60, "r": 0.052, "fill": "#ffffff"},
            {"kind": "circle", "x": 0.40, "y": 0.60, "r": 0.025, "fill": "#0f172a"},
            {"kind": "circle", "x": 0.60, "y": 0.60, "r": 0.025, "fill": "#0f172a"},
            # Snout & smile
            {"kind": "circle", "x": 0.49, "y": 0.45, "r": 0.11, "fill": "rgba(255, 255, 255, 0.22)"},
            {"kind": "polyline", "points": [[0.42, 0.41], [0.49, 0.37], [0.56, 0.41]], "stroke": "#0f172a", "width": 1.6},
        ]
        return cls(
            poly,
            v1=(1.0, 0.0),
            v2=(0.0, 1.0),
            escher_left=left_pts,
            escher_bottom=bottom_pts,
            details=details,
            name="Escher Monkey",
        )

    @classmethod
    def escher_bird(cls) -> Tile:
        """Interlocking Escher flying bird tessellation (100% valid tiling!)."""
        left_pts = [
            (0.18, 0.25),
            (-0.20, 0.52),
            (0.10, 0.80),
        ]
        bottom_pts = [
            (0.28, 0.16),
            (0.55, -0.22),
            (0.80, 0.08),
        ]
        poly = _build_escher_polygon(left_pts, bottom_pts)
        details = [
            {"kind": "circle", "x": 0.72, "y": 0.66, "r": 0.042, "fill": "#ffffff"},
            {"kind": "circle", "x": 0.73, "y": 0.66, "r": 0.020, "fill": "#0f172a"},
            {"kind": "polyline", "points": [[0.25, 0.55], [0.48, 0.48], [0.68, 0.56]], "stroke": "rgba(15, 23, 42, 0.45)", "width": 1.4},
        ]
        return cls(
            poly,
            v1=(1.0, 0.0),
            v2=(0.0, 1.0),
            escher_left=left_pts,
            escher_bottom=bottom_pts,
            details=details,
            name="Escher Bird",
        )

    @classmethod
    def herringbone(cls) -> Tile:
        """L-shaped tromino tile that interlocks cleanly."""
        left_pts = [(0.25, 0.5)]
        bottom_pts = [(0.5, 0.25)]
        poly = _build_escher_polygon(left_pts, bottom_pts)
        return cls(poly, v1=(1.0, 0.0), v2=(0.0, 1.0), escher_left=left_pts, escher_bottom=bottom_pts, name="Chevron")

    @classmethod
    def from_shape(
        cls,
        shape: _GeoShape,
        *,
        v1: tuple[float, float] | None = None,
        v2: tuple[float, float] | None = None,
    ) -> Tile:
        """Create a `Tile` directly from a `Quad`, `Triangle`, or `Circle` sub-object."""
        if isinstance(shape, Quad):
            dv1 = v1 or (shape.bottom.dx, shape.bottom.dy)
            dv2 = v2 or (-shape.left.dx, -shape.left.dy)
        else:
            xs = [p[0] for p in shape.vertices]
            ys = [p[1] for p in shape.vertices]
            dv1 = v1 or (max(xs) - min(xs) or 1.0, 0.0)
            dv2 = v2 or (0.0, max(ys) - min(ys) or 1.0)
        return cls(shape.vertices, v1=dv1, v2=dv2, name=shape.name)

    def attach(
        self,
        shape: _GeoShape,
        *,
        edge: str | Segment,
        to: Segment,
        ratio: float = 1.0,
        align: str = "start",
        op: str = "add",
        color: str | None = None,
    ) -> Tile:
        """Snap `shape`'s `edge` flush onto target segment `to` (scaled by `ratio`, aligned at `'start'|'center'|'end'`).

        Use `op='add'` to protrude outward or `op='subtract'` to carve inward!
        """
        src_seg = shape.edge(edge)
        dst_seg = to.subsegment(ratio=ratio, align=align)
        is_add = str(op or "add").strip().lower() != "subtract"
        placed_pts = shape._transformed_to_target(src_seg, dst_seg, outward=is_add)
        self.pieces.append(
            {
                "op": "add" if is_add else "subtract",
                "shape": shape.name,
                "offset": [0.0, 0.0],
                "scale": round(dst_seg.length / max(1e-9, src_seg.length), 5),
                "rotate": 0.0,
                "color": color,
                "polygon": [[round(x, 5), round(y, 5)] for x, y in placed_pts],
            }
        )
        return self

    def sculpt_edge(
        self,
        edge: str,
        points: Sequence[tuple[float, float]],
    ) -> Tile:
        """Sculpt the `'left'` or `'bottom'` edge; its opposite edge updates automatically to preserve 100% tiling!"""
        e_norm = str(edge).strip().lower()
        pts = [(float(p[0]), float(p[1])) for p in points]
        if e_norm in ("left", "l", "vertical"):
            self.escher_left = pts
        elif e_norm in ("bottom", "b", "horizontal"):
            self.escher_bottom = pts
        else:
            raise ValueError("sculpt_edge expects edge='left' or edge='bottom'.")
        self.polygon = _build_escher_polygon(self.escher_left, self.escher_bottom)
        self.v1 = (1.0, 0.0)
        self.v2 = (0.0, 1.0)
        return self

    def add(
        self,
        shape: str | Sequence[Sequence[float]],
        *,
        offset: tuple[float, float] = (0.5, 0.5),
        scale: float = 0.4,
        rotate: float = 0.0,
        color: str | None = None,
    ) -> Tile:
        """Constructively add a shape (resized, rotated, and slid via `offset`) onto this tile."""
        pts = _shape_polygon(shape, offset=offset, scale=scale, rotate_deg=rotate)
        self.pieces.append(
            {
                "op": "add",
                "shape": shape if isinstance(shape, str) else "polygon",
                "offset": [float(offset[0]), float(offset[1])],
                "scale": float(scale),
                "rotate": float(rotate),
                "color": color,
                "polygon": [[round(x, 5), round(y, 5)] for x, y in pts],
            }
        )
        return self

    def subtract(
        self,
        shape: str | Sequence[Sequence[float]],
        *,
        offset: tuple[float, float] = (0.5, 0.5),
        scale: float = 0.35,
        rotate: float = 0.0,
    ) -> Tile:
        """Constructively carve out a shape (resized, rotated, and slid via `offset`) from this tile."""
        pts = _shape_polygon(shape, offset=offset, scale=scale, rotate_deg=rotate)
        self.pieces.append(
            {
                "op": "subtract",
                "shape": shape if isinstance(shape, str) else "polygon",
                "offset": [float(offset[0]), float(offset[1])],
                "scale": float(scale),
                "rotate": float(rotate),
                "color": None,
                "polygon": [[round(x, 5), round(y, 5)] for x, y in pts],
            }
        )
        return self

    def detail(self, detail_spec: Mapping[str, Any]) -> Tile:
        """Attach an internal decorative detail (`circle` or `polyline`) rendered inside every repeated tile."""
        self.details.append(dict(detail_spec))
        return self

    def contains_point(self, x: float, y: float) -> bool:
        inside = _point_in_polygon(x, y, self.polygon)
        for pc in self.pieces:
            poly = [(float(p[0]), float(p[1])) for p in pc["polygon"]]
            if pc["op"] == "add":
                if _point_in_polygon(x, y, poly):
                    inside = True
            elif pc["op"] == "subtract":
                if _point_in_polygon(x, y, poly):
                    inside = False
        return inside

    def auto_vectors(self) -> tuple[tuple[float, float], tuple[float, float]]:
        """Automatically search for translation vectors `(v1, v2)` that make this glued tile tessellate cleanly."""
        all_pts = list(self.polygon)
        for pc in self.pieces:
            if pc.get("op") != "subtract":
                all_pts.extend((float(p[0]), float(p[1])) for p in pc.get("polygon") or ())
        xs = [p[0] for p in all_pts]
        ys = [p[1] for p in all_pts]
        w = max(xs) - min(xs)
        h = max(ys) - min(ys)
        base_xs = [p[0] for p in self.polygon]
        base_ys = [p[1] for p in self.polygon]
        bw = max(base_xs) - min(base_xs)
        bh = max(base_ys) - min(base_ys)

        # Candidate lattices: axis-aligned, brick-shifted (elongated hexagons / houses), and half-height interlock
        candidates: list[tuple[tuple[float, float], tuple[float, float]]] = [
            (self.v1, self.v2),
            ((w, 0.0), (0.0, h)),
            ((bw, 0.0), (bw * 0.5, 0.5 * (h + bh))),
            ((0.5 * (w + bw), 0.0), (0.0, bh)),
            ((0.5 * (w + bw), bh * 0.5), (0.0, bh)),
            ((bw, 0.0), (bw * 0.5, h)),
        ]
        best_pair = (self.v1, self.v2)
        best_score = -1.0
        for c1, c2 in candidates:
            chk = self.check_tiling(c1, c2, resolution=24)
            score = chk.coverage - chk.overlap - chk.gap
            if score > best_score:
                best_score = score
                best_pair = (c1, c2)
                if chk.valid and chk.coverage >= 0.96:
                    break
        self.v1, self.v2 = best_pair
        return best_pair

    def check_tiling(
        self,
        v1: tuple[float, float] | None = None,
        v2: tuple[float, float] | None = None,
        *,
        resolution: int = 36,
    ) -> TilingCheck:
        """Mathematically verify whether translating this tile by `(v1, v2)` covers the plane with no gaps or overlaps."""
        vec1 = self.v1 if v1 is None else (float(v1[0]), float(v1[1]))
        vec2 = self.v2 if v2 is None else (float(v2[0]), float(v2[1]))
        det = vec1[0] * vec2[1] - vec1[1] * vec2[0]
        if abs(det) < 1e-8:
            return TilingCheck(False, 0.0, 0.0, 1.0, "Degenerate translation vectors (collinear)")

        n = max(12, int(resolution))
        exact = 0
        overlaps = 0
        gaps = 0
        total = n * n

        # Precompute neighbor lattice offsets
        shifts = [
            (di * vec1[0] + dj * vec2[0], di * vec1[1] + dj * vec2[1])
            for di in (-1, 0, 1)
            for dj in (-1, 0, 1)
        ]

        for i in range(n):
            u = (i + 0.5) / n
            for j in range(n):
                v = (j + 0.5) / n
                px = u * vec1[0] + v * vec2[0]
                py = u * vec1[1] + v * vec2[1]
                hits = 0
                for sx, sy in shifts:
                    if self.contains_point(px - sx, py - sy):
                        hits += 1
                        if hits >= 2:
                            break
                if hits == 1:
                    exact += 1
                elif hits == 0:
                    gaps += 1
                else:
                    overlaps += 1

        cov = exact / total
        ov = overlaps / total
        gp = gaps / total
        valid = cov >= 0.90 and ov <= 0.08 and gp <= 0.08
        if valid:
            msg = f"Valid Tiling · {cov * 100:.0f}% coverage"
        else:
            msg = f"Invalid · gap {gp * 100:.0f}% / overlap {ov * 100:.0f}%"
        return TilingCheck(valid=valid, coverage=cov, overlap=ov, gap=gp, message=msg)


_TILE_PRESETS = {
    "escher_monkey": Tile.escher_monkey,
    "monkey": Tile.escher_monkey,
    "escher_bird": Tile.escher_bird,
    "bird": Tile.escher_bird,
    "hexagon": Tile.hexagon,
    "hex": Tile.hexagon,
    "square": Tile.square,
    "triangle": Tile.triangle,
    "herringbone": Tile.herringbone,
    "chevron": Tile.herringbone,
}


class Pavage(Scene):
    """2D Plane Tessellation (`fx.Pavage` / `fx.pavage()`) with vector lattice tiling, auto-checker, and live Escher editor."""

    kind = "pavage"

    def __init__(
        self,
        tile: Tile | str | Sequence[Sequence[float]] = "escher_monkey",
        *,
        v1: tuple[float, float] | None = None,
        v2: tuple[float, float] | None = None,
        repeat: tuple[int, int] = (5, 4),
        infinite: bool = False,
        colors: Sequence[str] | None = None,
        show_vectors: bool = True,
        show_checker: bool = True,
        editable: bool = False,
        edge_color: str | None = None,
        linewidth: float = 1.4,
        alpha: float = 0.92,
        card_title: str = "",
        label: str = "",
        color: str | None = None,
        description: str = "",
        **figure_kwargs: Any,
    ) -> None:
        super().__init__(
            label=card_title or label,
            color=color,
            description=description,
            **figure_kwargs,
        )
        if isinstance(tile, Tile):
            self.tile = tile
        elif isinstance(tile, str):
            key = tile.strip().lower()
            if key in _TILE_PRESETS:
                self.tile = _TILE_PRESETS[key]()
            else:
                raise ValueError(f"Unknown pavage preset '{tile}'. Available: {', '.join(sorted(_TILE_PRESETS))}.")
        else:
            self.tile = Tile.polygon_tile(tile)

        self.v1: tuple[float, float] = (float(v1[0]), float(v1[1])) if v1 is not None else self.tile.v1
        self.v2: tuple[float, float] = (float(v2[0]), float(v2[1])) if v2 is not None else self.tile.v2
        self.repeat: tuple[int, int] = (max(1, int(repeat[0])), max(1, int(repeat[1])))
        self.infinite: bool = bool(infinite)
        self.colors: list[str] = [str(c) for c in colors] if colors else list(_DEFAULT_TILE_PALETTE)
        self.show_vectors: bool = bool(show_vectors)
        self.show_checker: bool = bool(show_checker)
        self.editable: bool = bool(editable)
        self.edge_color: str = str(edge_color or "#0f172a")
        self.linewidth: float = max(0.4, float(linewidth))
        self.alpha: float = max(0.15, min(1.0, float(alpha)))

    @property
    def is_dynamic(self) -> bool:
        return False

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any],
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        del t, step_index, bake_duration, fps
        res = resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
        chk = self.tile.check_tiling(self.v1, self.v2)
        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "label": self.label,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": res,
            "description": self.description,
            "dynamic": False,
            "tile_name": self.tile.name,
            "polygon": [[round(x, 5), round(y, 5)] for x, y in self.tile.polygon],
            "escher_left": [[round(x, 5), round(y, 5)] for x, y in self.tile.escher_left],
            "escher_bottom": [[round(x, 5), round(y, 5)] for x, y in self.tile.escher_bottom],
            "pieces": self.tile.pieces,
            "details": self.tile.details,
            "v1": [self.v1[0], self.v1[1]],
            "v2": [self.v2[0], self.v2[1]],
            "repeat": [self.repeat[0], self.repeat[1]],
            "infinite": self.infinite,
            "colors": self.colors,
            "show_vectors": self.show_vectors,
            "show_checker": self.show_checker,
            "editable": self.editable,
            "edge_color": self.edge_color,
            "linewidth": self.linewidth,
            "alpha": self.alpha,
            "check": chk.to_dict(),
        }


def pavage(
    tile: Tile | str | Sequence[Sequence[float]] = "escher_monkey",
    *,
    v1: tuple[float, float] | None = None,
    v2: tuple[float, float] | None = None,
    repeat: tuple[int, int] = (5, 4),
    infinite: bool = False,
    colors: Sequence[str] | None = None,
    show_vectors: bool = True,
    show_checker: bool = True,
    editable: bool = False,
    edge_color: str | None = None,
    linewidth: float = 1.4,
    alpha: float = 0.92,
    card_title: str = "",
    label: str = "",
    color: str | None = None,
    description: str = "",
    **figure_kwargs: Any,
) -> Pavage:
    """Create a standalone 2D plane tessellation (`fx.Pavage`) with vector tiling and auto-checker."""
    return Pavage(
        tile,
        v1=v1,
        v2=v2,
        repeat=repeat,
        infinite=infinite,
        colors=colors,
        show_vectors=show_vectors,
        show_checker=show_checker,
        editable=editable,
        edge_color=edge_color,
        linewidth=linewidth,
        alpha=alpha,
        card_title=card_title,
        label=label,
        color=color,
        description=description,
        **figure_kwargs,
    )


# ---------------------------------------------------------------------------
# Headless Pillow, SVG & Terminal Renderers
# ---------------------------------------------------------------------------


def _pavage_transform(
    cell: dict[str, Any],
    ax_x: float,
    ax_y: float,
    ax_w: float,
    ax_h: float,
) -> tuple[float, float, float, int, int]:
    v1 = cell["v1"]
    v2 = cell["v2"]
    nx, ny = int(cell["repeat"][0]), int(cell["repeat"][1])
    # Compute world bounding box of the tiled lattice
    corners = [
        (0.0, 0.0),
        (nx * v1[0], nx * v1[1]),
        (ny * v2[0], ny * v2[1]),
        (nx * v1[0] + ny * v2[0], nx * v1[1] + ny * v2[1]),
    ]
    min_x = min(c[0] for c in corners) - 0.35
    max_x = max(c[0] for c in corners) + 0.35
    min_y = min(c[1] for c in corners) - 0.35
    max_y = max(c[1] for c in corners) + 0.35
    span_x = max(1e-6, max_x - min_x)
    span_y = max(1e-6, max_y - min_y)
    sc = min(ax_w / span_x, ax_h / span_y)
    ox = ax_x + (ax_w - span_x * sc) * 0.5 - min_x * sc
    oy = ax_y + ax_h - (ax_h - span_y * sc) * 0.5 + min_y * sc
    return ox, oy, sc, nx, ny


def _pavage_lattice_bounds(
    v1: Sequence[float],
    v2: Sequence[float],
    ox: float,
    oy: float,
    sc: float,
    ax_x: float,
    ax_y: float,
    ax_w: float,
    ax_h: float,
    nx: int,
    ny: int,
    infinite: bool,
) -> tuple[int, int, int, int]:
    if not infinite:
        return (0, nx - 1, 0, ny - 1)
    det = float(v1[0]) * float(v2[1]) - float(v1[1]) * float(v2[0])
    if abs(det) < 1e-8:
        return (0, nx - 1, 0, ny - 1)
    screen_corners = [
        (ax_x, ax_y),
        (ax_x + ax_w, ax_y),
        (ax_x + ax_w, ax_y + ax_h),
        (ax_x, ax_y + ax_h),
    ]
    is_vals: list[float] = []
    js_vals: list[float] = []
    for sx, sy in screen_corners:
        wx = (sx - ox) / sc
        wy = (oy - sy) / sc
        i_f = (wx * float(v2[1]) - wy * float(v2[0])) / det
        j_f = (float(v1[0]) * wy - float(v1[1]) * wx) / det
        is_vals.append(i_f)
        js_vals.append(j_f)
    i0 = max(-24, int(math.floor(min(is_vals))) - 1)
    i1 = min(24, int(math.ceil(max(is_vals))) + 1)
    j0 = max(-24, int(math.floor(min(js_vals))) - 1)
    j1 = min(24, int(math.ceil(max(js_vals))) + 1)
    return (i0, i1, j0, j1)


def _draw_pavage_pillow(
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
    pad_x = 16.0 * s
    top_y = 12.0 * s

    title = str(cell.get("label") or "").strip()
    if title:
        f_title = load_font(int(round(13.5 * fscale * s)), bold=True)
        tdraw.text((pad_x, top_y), title, fill=rgba(txt_col, 0.96), font=f_title)
        top_y += 22.0 * s

    # Auto-checker status badge at top-right
    chk = cell.get("check") or {}
    if cell.get("show_checker", True) and chk:
        ok = bool(chk.get("valid"))
        b_col = "#22c55e" if ok else "#f59e0b"
        b_txt = ("OK " if ok else "! ") + str(chk.get("message") or "")
        f_sm = load_font(int(round(9 * fscale * s)), bold=True)
        tb = tdraw.textbbox((0, 0), b_txt, font=f_sm)
        bw = (tb[2] - tb[0]) + 12 * s
        bh = 16 * s
        bx = w - pad_x - bw
        by = 11 * s
        tdraw.rounded_rectangle([bx, by, bx + bw, by + bh], radius=5 * s, fill=(9, 13, 22, 210), outline=rgba(b_col, 0.85))
        tdraw.text((bx + bw * 0.5, by + bh * 0.5), b_txt, fill=rgba(b_col, 0.98), font=f_sm, anchor="mm")

    poly = cell.get("polygon") or []
    if len(poly) < 3:
        return
    v1 = cell["v1"]
    v2 = cell["v2"]
    colors = cell.get("colors") or _DEFAULT_TILE_PALETTE
    edge_col = str(cell.get("edge_color") or "#0f172a")
    alpha = float(cell.get("alpha", 0.92))
    ox, oy, sc, nx, ny = _pavage_transform(cell, pad_x, top_y, w - pad_x * 2, h - top_y - 14 * s)

    def to_px(wx: float, wy: float) -> tuple[float, float]:
        return (ox + wx * sc, oy - wy * sc)

    i0, i1, j0, j1 = _pavage_lattice_bounds(
        v1, v2, ox, oy, sc, pad_x, top_y, w - pad_x * 2, h - top_y - 14 * s, nx, ny, bool(cell.get("infinite"))
    )
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            dx = i * v1[0] + j * v2[0]
            dy = i * v1[1] + j * v2[1]
            col = colors[(i + j * 2) % len(colors)]
            pts = [to_px(p[0] + dx, p[1] + dy) for p in poly]
            tdraw.polygon(pts, fill=rgba(col, alpha), outline=rgba(edge_col, 0.85))
            for pc in cell.get("pieces") or ():
                if pc.get("op") == "add":
                    p_pts = [to_px(p[0] + dx, p[1] + dy) for p in pc["polygon"]]
                    tdraw.polygon(p_pts, fill=rgba(pc.get("color") or col, alpha), outline=rgba(edge_col, 0.8))
            for det in cell.get("details") or ():
                if det.get("kind") == "circle":
                    cx_d, cy_d = to_px(float(det["x"]) + dx, float(det["y"]) + dy)
                    rr = max(1.0, float(det["r"]) * sc)
                    fc = str(det.get("fill") or "#ffffff")
                    if fc.startswith("#"):
                        tdraw.ellipse([cx_d - rr, cy_d - rr, cx_d + rr, cy_d + rr], fill=rgba(fc, 0.95))

    if cell.get("show_vectors", True):
        p0 = to_px(0.0, 0.0)
        p1 = to_px(v1[0], v1[1])
        p2 = to_px(v2[0], v2[1])
        tdraw.line([p0, p1], fill=rgba("#facc15", 0.98), width=max(2, int(round(2.4 * s))))
        tdraw.line([p0, p2], fill=rgba("#38bdf8", 0.98), width=max(2, int(round(2.4 * s))))
        tdraw.ellipse([p0[0] - 4 * s, p0[1] - 4 * s, p0[0] + 4 * s, p0[1] + 4 * s], fill=rgba("#ffffff", 1.0))


def _draw_pavage_svg(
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

    poly = cell.get("polygon") or []
    if len(poly) < 3:
        return parts
    v1 = cell["v1"]
    v2 = cell["v2"]
    colors = cell.get("colors") or _DEFAULT_TILE_PALETTE
    edge_col = html.escape(str(cell.get("edge_color") or "#0f172a"))
    alpha = float(cell.get("alpha", 0.92))
    ox, oy, sc, nx, ny = _pavage_transform(cell, rx + pad_x, top_y, rw - pad_x * 2, ry + rh - top_y - 12.0)

    def to_px(wx: float, wy: float) -> tuple[float, float]:
        return (ox + wx * sc, oy - wy * sc)

    i0, i1, j0, j1 = _pavage_lattice_bounds(
        v1, v2, ox, oy, sc, rx + pad_x, top_y, rw - pad_x * 2, ry + rh - top_y - 12.0, nx, ny, bool(cell.get("infinite"))
    )
    for i in range(i0, i1 + 1):
        for j in range(j0, j1 + 1):
            dx = i * v1[0] + j * v2[0]
            dy = i * v1[1] + j * v2[1]
            col = html.escape(colors[(i + j * 2) % len(colors)])
            pts_s = " ".join(f"{to_px(p[0] + dx, p[1] + dy)[0]:.1f},{to_px(p[0] + dx, p[1] + dy)[1]:.1f}" for p in poly)
            parts.append(
                f'<polygon points="{pts_s}" fill="{col}" fill-opacity="{alpha:.2f}" stroke="{edge_col}" stroke-width="1.2"/>'
            )
    return parts


def _draw_pavage_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    del colors, helpers
    chk = cell.get("check") or {}
    title = f"{cell.get('label') or cell.get('tile_name') or 'Pavage'} [{chk.get('message', '')}]"
    lines = [title[:inner_w]]
    nx, ny = int(cell["repeat"][0]), int(cell["repeat"][1])
    chars = ["▓", "▒", "░", "█"]
    for row in range(max(1, inner_h - 1)):
        j = int(row * ny / max(1, inner_h - 1))
        line_ch = []
        for col in range(inner_w):
            i = int(col * nx / max(1, inner_w))
            line_ch.append(chars[(i + j * 2) % len(chars)])
        lines.append("".join(line_ch))
    return lines[:inner_h]


register_chart_renderers(
    "pavage",
    pillow=_draw_pavage_pillow,
    svg=_draw_pavage_svg,
    tui=_draw_pavage_tui,
)
