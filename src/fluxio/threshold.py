"""Reusable `fx.Threshold` primitive for `Axis2D` charts: horizontal/vertical lines & bands,
radial distance zones, sharp or smooth Catmull-Rom organic polygons, and declarative `where=...`
Marching Squares regions with Grafana/TradingView-style inline badges."""

from __future__ import annotations

import ast
from collections.abc import Callable, Mapping, Sequence
import html
import math
import re
from typing import Any

from PIL import Image, ImageDraw

from .icon import Icon, draw_icon_on_pillow, render_icon_svg_markup
from .theme import MONOSPACE_STACK, hex_to_rgb

VALID_THRESHOLD_LINESTYLES = ("solid", "dashed", "dotted", "none")

_POS_INF_STRS = frozenset({"inf", "+inf", "infinite", "+infinite", "infinity", "+infinity", "infty", "+infty", "∞", "+∞"})
_NEG_INF_STRS = frozenset({"-inf", "-infinite", "-infinity", "-infty", "-∞"})


def normalize_inf_bound(val: Any) -> float | None:
    """Parse a numeric bound accepting `None`, `math.inf`/`-math.inf`, `fx.infty`, and strings like `'infinite'`/`'-infty'`."""
    if val is None:
        return None
    if isinstance(val, bool):
        raise ValueError(f"Expected numeric bound or infinity string, got bool {val!r}.")
    if isinstance(val, str):
        key = val.strip().lower()
        if key in _POS_INF_STRS:
            return math.inf
        if key in _NEG_INF_STRS:
            return -math.inf
        return float(key)
    return float(val)


def _clip_infinite_line_to_box(
    x0: float,
    y0: float,
    dx: float,
    dy: float,
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
) -> list[list[float]]:
    """Clip infinite line `(x0 + t*dx, y0 + t*dy)` to `[x_min, x_max] x [y_min, y_max]`."""
    eps = 1e-12
    pts: list[tuple[float, float]] = []
    if abs(dx) > eps:
        for xb in (x_min, x_max):
            t = (xb - x0) / dx
            yv = y0 + t * dy
            if y_min - 1e-7 * max(1.0, abs(y_max - y_min)) <= yv <= y_max + 1e-7 * max(1.0, abs(y_max - y_min)):
                pts.append((xb, max(y_min, min(y_max, yv))))
    if abs(dy) > eps:
        for yb in (y_min, y_max):
            t = (yb - y0) / dy
            xv = x0 + t * dx
            if x_min - 1e-7 * max(1.0, abs(x_max - x_min)) <= xv <= x_max + 1e-7 * max(1.0, abs(x_max - x_min)):
                pts.append((max(x_min, min(x_max, xv)), yb))
    # Deduplicate corner hits
    uniq: list[tuple[float, float]] = []
    tol = 1e-6 * max(1.0, abs(x_max - x_min), abs(y_max - y_min))
    for p in pts:
        if not any(math.hypot(p[0] - q[0], p[1] - q[1]) <= tol for q in uniq):
            uniq.append(p)
    if len(uniq) < 2:
        return []
    uniq.sort(key=lambda p: (p[0], p[1]))
    return [[round(uniq[0][0], 6), round(uniq[0][1], 6)], [round(uniq[-1][0], 6), round(uniq[-1][1], 6)]]

_SAFE_MATH_FUNCS: dict[str, Callable[..., float]] = {
    "abs": abs,
    "min": min,
    "max": max,
    "sqrt": lambda v: math.sqrt(max(0.0, float(v))),
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": lambda v: math.asin(max(-1.0, min(1.0, float(v)))),
    "acos": lambda v: math.acos(max(-1.0, min(1.0, float(v)))),
    "atan": math.atan,
    "atan2": math.atan2,
    "hypot": math.hypot,
    "exp": lambda v: math.exp(min(60.0, float(v))),
    "log": lambda v: math.log(max(1e-12, float(v))),
    "log10": lambda v: math.log10(max(1e-12, float(v))),
}

_SAFE_CONSTANTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
    "tau": math.tau,
}


def _validate_and_compile_where_expr(expr: str) -> Callable[[float, float], float]:
    """Compile a safe declarative rule expression `f(x, y) -> signed_float` (`>= 0` means inside)."""
    try:
        tree = ast.parse(expr.strip(), mode="eval")
    except SyntaxError as exc:
        raise ValueError(f"Invalid Threshold `where` expression {expr!r}: {exc}") from exc

    allowed_nodes = (
        ast.Expression,
        ast.BoolOp,
        ast.And,
        ast.Or,
        ast.UnaryOp,
        ast.UAdd,
        ast.USub,
        ast.Not,
        ast.BinOp,
        ast.Add,
        ast.Sub,
        ast.Mult,
        ast.Div,
        ast.Pow,
        ast.Mod,
        ast.Compare,
        ast.Lt,
        ast.LtE,
        ast.Gt,
        ast.GtE,
        ast.Eq,
        ast.NotEq,
        ast.Call,
        ast.Name,
        ast.Load,
        ast.Constant,
    )
    for node in ast.walk(tree):
        if not isinstance(node, allowed_nodes):
            raise ValueError(
                f"Disallowed syntax `{type(node).__name__}` in Threshold `where` expression {expr!r}."
            )
        if isinstance(node, ast.Name):
            if node.id not in ("x", "y") and node.id not in _SAFE_MATH_FUNCS and node.id not in _SAFE_CONSTANTS:
                raise ValueError(
                    f"Unknown identifier `{node.id}` in Threshold `where` expression {expr!r}."
                )
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name) or node.func.id not in _SAFE_MATH_FUNCS:
                raise ValueError(
                    f"Disallowed function call in Threshold `where` expression {expr!r}."
                )

    def _eval_num(n: ast.AST, xv: float, yv: float) -> float:
        if isinstance(n, ast.Constant) and isinstance(n.value, (int, float)):
            return float(n.value)
        if isinstance(n, ast.Name):
            if n.id == "x":
                return xv
            if n.id == "y":
                return yv
            return _SAFE_CONSTANTS[n.id]
        if isinstance(n, ast.UnaryOp):
            v = _eval_num(n.operand, xv, yv)
            if isinstance(n.op, ast.USub):
                return -v
            if isinstance(n.op, ast.UAdd):
                return v
            if isinstance(n.op, ast.Not):
                return -_eval_signed(n.operand, xv, yv)
        if isinstance(n, ast.BinOp):
            l_v = _eval_num(n.left, xv, yv)
            r_v = _eval_num(n.right, xv, yv)
            if isinstance(n.op, ast.Add):
                return l_v + r_v
            if isinstance(n.op, ast.Sub):
                return l_v - r_v
            if isinstance(n.op, ast.Mult):
                return l_v * r_v
            if isinstance(n.op, ast.Div):
                return l_v / (r_v if abs(r_v) > 1e-12 else 1e-12)
            if isinstance(n.op, ast.Mod):
                return l_v % (r_v if abs(r_v) > 1e-12 else 1.0)
            if isinstance(n.op, ast.Pow):
                return float(l_v ** max(-12.0, min(12.0, r_v)))
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Name):
            fn = _SAFE_MATH_FUNCS[n.func.id]
            args = [_eval_num(a, xv, yv) for a in n.args]
            return float(fn(*args))
        return _eval_signed(n, xv, yv)

    def _eval_signed(n: ast.AST, xv: float, yv: float) -> float:
        """Return continuous signed distance proxy (`>= 0` inside, `< 0` outside) for sub-pixel Marching Squares!"""
        if isinstance(n, ast.BoolOp):
            vals = [_eval_signed(v, xv, yv) for v in n.values]
            return min(vals) if isinstance(n.op, ast.And) else max(vals)
        if isinstance(n, ast.UnaryOp) and isinstance(n.op, ast.Not):
            return -_eval_signed(n.operand, xv, yv)
        if isinstance(n, ast.Compare):
            parts_phi: list[float] = []
            left_v = _eval_num(n.left, xv, yv)
            for op, comp in zip(n.ops, n.comparators):
                right_v = _eval_num(comp, xv, yv)
                if isinstance(op, (ast.Gt, ast.GtE)):
                    parts_phi.append(left_v - right_v)
                elif isinstance(op, (ast.Lt, ast.LtE)):
                    parts_phi.append(right_v - left_v)
                elif isinstance(op, ast.Eq):
                    parts_phi.append(1e-6 - abs(left_v - right_v))
                elif isinstance(op, ast.NotEq):
                    parts_phi.append(abs(left_v - right_v) - 1e-6)
                left_v = right_v
            return min(parts_phi) if parts_phi else -1.0
        v_raw = _eval_num(n, xv, yv)
        return v_raw

    body = tree.body
    return lambda xv, yv: _eval_signed(body, xv, yv)


def _parse_axis_spec(
    raw: Any,
) -> tuple[str, float | None, float | None]:
    """Parse `10`, `'> 10'`, `'< 10'`, `'>= 10'`, `'10..20'`, or `(10, 20)` into `(mode, v0, v1)`.
    Modes: `'line'`, `'gt'`, `'lt'`, `'band'`."""
    if isinstance(raw, (int, float)) and not isinstance(raw, bool):
        return ("line", float(raw), None)
    if isinstance(raw, Sequence) and not isinstance(raw, str):
        if len(raw) != 2:
            raise ValueError(f"Threshold axis tuple must have 2 elements (got {raw!r}).")
        a, b = raw[0], raw[1]
        if a is not None and b is None:
            return ("gt", float(a), None)
        if a is None and b is not None:
            return ("lt", None, float(b))
        if a is not None and b is not None:
            fa, fb = float(a), float(b)
            return ("band", min(fa, fb), max(fa, fb))
        raise ValueError("Threshold axis tuple cannot be (None, None).")
    if isinstance(raw, str):
        s = raw.strip()
        m_gt = re.match(r"^>=?\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)$", s)
        if m_gt:
            return ("gt", float(m_gt.group(1)), None)
        m_lt = re.match(r"^<=?\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)$", s)
        if m_lt:
            return ("lt", None, float(m_lt.group(1)))
        m_rng = re.match(
            r"^([-+]?(?:\d+\.?\d*|\.\d+))\s*(?:\.\.|to|,)\s*([-+]?(?:\d+\.?\d*|\.\d+))$",
            s,
        )
        if m_rng:
            fa, fb = float(m_rng.group(1)), float(m_rng.group(2))
            return ("band", min(fa, fb), max(fa, fb))
        m_eq = re.match(r"^=*\s*([-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?)$", s)
        if m_eq:
            return ("line", float(m_eq.group(1)), None)
    raise ValueError(
        f"Invalid Threshold axis specification {raw!r}. Use a number (10), comparison ('> 10', '< 10'), or band (10, 25)."
    )


def _catmull_rom_closed(
    pts: Sequence[tuple[float, float]],
    subdiv: int = 12,
) -> list[tuple[float, float]]:
    """Compute a smooth closed centripetal Catmull-Rom spline passing through `pts`."""
    n = len(pts)
    if n < 3:
        return list(pts)
    out: list[tuple[float, float]] = []
    for i in range(n):
        p0 = pts[(i - 1) % n]
        p1 = pts[i]
        p2 = pts[(i + 1) % n]
        p3 = pts[(i + 2) % n]

        def _tj(ti: float, pa: tuple[float, float], pb: tuple[float, float]) -> float:
            d = math.hypot(pb[0] - pa[0], pb[1] - pa[1])
            return ti + max(1e-4, math.sqrt(d))

        t0 = 0.0
        t1 = _tj(t0, p0, p1)
        t2 = _tj(t1, p1, p2)
        t3 = _tj(t2, p2, p3)

        for s_i in range(subdiv):
            t = t1 + (t2 - t1) * (s_i / subdiv)
            a1x = (t1 - t) / (t1 - t0) * p0[0] + (t - t0) / (t1 - t0) * p1[0]
            a1y = (t1 - t) / (t1 - t0) * p0[1] + (t - t0) / (t1 - t0) * p1[1]
            a2x = (t2 - t) / (t2 - t1) * p1[0] + (t - t1) / (t2 - t1) * p2[0]
            a2y = (t2 - t) / (t2 - t1) * p1[1] + (t - t1) / (t2 - t1) * p2[1]
            a3x = (t3 - t) / (t3 - t2) * p2[0] + (t - t2) / (t3 - t2) * p3[0]
            a3y = (t3 - t) / (t3 - t2) * p2[1] + (t - t2) / (t3 - t2) * p3[1]

            b1x = (t2 - t) / (t2 - t0) * a1x + (t - t0) / (t2 - t0) * a2x
            b1y = (t2 - t) / (t2 - t0) * a1y + (t - t0) / (t2 - t0) * a2y
            b2x = (t3 - t) / (t3 - t1) * a2x + (t - t1) / (t3 - t1) * a3x
            b2y = (t3 - t) / (t3 - t1) * a2y + (t - t1) / (t3 - t1) * a3y

            cx = (t2 - t) / (t2 - t1) * b1x + (t - t1) / (t2 - t1) * b2x
            cy = (t2 - t) / (t2 - t1) * b1y + (t - t1) / (t2 - t1) * b2y
            out.append((cx, cy))
    return out


def _marching_squares_region(
    phi_fn: Callable[[float, float], float],
    x_min: float,
    x_max: float,
    y_min: float,
    y_max: float,
    nx: int = 68,
    ny: int = 52,
) -> tuple[list[list[list[float]]], list[list[list[float]]]]:
    """Extract sub-pixel `(fill_polygons, contour_lines)` where `phi_fn(x, y) >= 0`."""
    dx = (x_max - x_min) / nx
    dy = (y_max - y_min) / ny
    xs = [x_min + i * dx for i in range(nx + 1)]
    ys = [y_min + j * dy for j in range(ny + 1)]

    grid: list[list[float]] = []
    is_pure_bool = True
    for yv in ys:
        row_v: list[float] = []
        for xv in xs:
            try:
                raw = phi_fn(xv, yv)
            except Exception:
                raw = -1.0
            if isinstance(raw, bool):
                row_v.append(1.0 if raw else -1.0)
            else:
                fv = float(raw)
                if not math.isfinite(fv):
                    fv = -1.0
                if fv not in (-1.0, 1.0):
                    is_pure_bool = False
                row_v.append(fv)
        grid.append(row_v)

    # Light 3x3 smoothing when a Python lambda returns discrete booleans so curved contours stay smooth
    if is_pure_bool:
        smoothed = [[0.0] * (nx + 1) for _ in range(ny + 1)]
        for j in range(ny + 1):
            j0, j1 = max(0, j - 1), min(ny, j + 1)
            for i in range(nx + 1):
                i0, i1 = max(0, i - 1), min(nx, i + 1)
                acc = 0.0
                cnt = 0
                for jj in range(j0, j1 + 1):
                    for ii in range(i0, i1 + 1):
                        w = 4.0 if (jj == j and ii == i) else 1.0
                        acc += grid[jj][ii] * w
                        cnt += int(w)
                smoothed[j][i] = acc / cnt
        grid = smoothed

    def _lerp_pt(
        xa: float, ya: float, va: float, xb: float, yb: float, vb: float
    ) -> list[float]:
        denom = va - vb
        t = 0.5 if abs(denom) < 1e-12 else max(0.0, min(1.0, va / denom))
        return [round(xa + (xb - xa) * t, 6), round(ya + (yb - ya) * t, 6)]

    fill_polys: list[list[list[float]]] = []
    raw_segments: list[tuple[list[float], list[float]]] = []

    for j in range(ny):
        y0, y1 = ys[j], ys[j + 1]
        run_start: int | None = None
        for i in range(nx):
            v00 = grid[j][i]
            v10 = grid[j][i + 1]
            v11 = grid[j + 1][i + 1]
            v01 = grid[j + 1][i]

            b0 = v00 >= 0.0
            b1 = v10 >= 0.0
            b2 = v11 >= 0.0
            b3 = v01 >= 0.0

            if b0 and b1 and b2 and b3:
                if run_start is None:
                    run_start = i
                continue

            if run_start is not None:
                rx0, rx1 = round(xs[run_start], 6), round(xs[i], 6)
                ry0, ry1 = round(y0, 6), round(y1, 6)
                fill_polys.append([[rx0, ry0], [rx1, ry0], [rx1, ry1], [rx0, ry1]])
                run_start = None

            if not (b0 or b1 or b2 or b3):
                continue

            x0, x1 = xs[i], xs[i + 1]
            corners = [
                (x0, y0, v00, b0),
                (x1, y0, v10, b1),
                (x1, y1, v11, b2),
                (x0, y1, v01, b3),
            ]
            # Clip cell polygon to `phi >= 0` half-space + collect boundary zero-crossings
            poly_c: list[list[float]] = []
            crossings: list[list[float]] = []
            for k in range(4):
                xa, ya, va, in_a = corners[k]
                xb, yb, vb, in_b = corners[(k + 1) % 4]
                if in_a:
                    poly_c.append([round(xa, 6), round(ya, 6)])
                if in_a != in_b:
                    cp = _lerp_pt(xa, ya, va, xb, yb, vb)
                    poly_c.append(cp)
                    crossings.append(cp)

            if len(poly_c) >= 3:
                fill_polys.append(poly_c)
            if len(crossings) == 2:
                raw_segments.append((crossings[0], crossings[1]))
            elif len(crossings) == 4:
                raw_segments.append((crossings[0], crossings[1]))
                raw_segments.append((crossings[2], crossings[3]))

        if run_start is not None:
            rx0, rx1 = round(xs[run_start], 6), round(xs[nx], 6)
            ry0, ry1 = round(y0, 6), round(y1, 6)
            fill_polys.append([[rx0, ry0], [rx1, ry0], [rx1, ry1], [rx0, ry1]])

    # Stitch contiguous Marching Squares segments into clean polylines
    contour_lines = _stitch_segments(raw_segments)
    return (fill_polys, contour_lines)


def _stitch_segments(
    segments: list[tuple[list[float], list[float]]],
) -> list[list[list[float]]]:
    if not segments:
        return []

    def _key(pt: list[float]) -> tuple[int, int]:
        return (int(round(pt[0] * 1e4)), int(round(pt[1] * 1e4)))

    adj: dict[tuple[int, int], list[int]] = {}
    for idx, (pa, pb) in enumerate(segments):
        adj.setdefault(_key(pa), []).append(idx)
        adj.setdefault(_key(pb), []).append(idx)

    used = [False] * len(segments)
    polylines: list[list[list[float]]] = []

    for start_idx in range(len(segments)):
        if used[start_idx]:
            continue
        used[start_idx] = True
        pa, pb = segments[start_idx]
        chain: list[list[float]] = [pa, pb]

        # Extend forward from `chain[-1]`
        while True:
            cur_k = _key(chain[-1])
            nxt_idx = next(( cand for cand in adj.get(cur_k, ()) if not used[cand] ), None)
            if nxt_idx is None:
                break
            used[nxt_idx] = True
            sa, sb = segments[nxt_idx]
            chain.append(sb if _key(sa) == cur_k else sa)

        # Extend backward from `chain[0]`
        while True:
            cur_k = _key(chain[0])
            prv_idx = next(( cand for cand in adj.get(cur_k, ()) if not used[cand] ), None)
            if prv_idx is None:
                break
            used[prv_idx] = True
            sa, sb = segments[prv_idx]
            chain.insert(0, sb if _key(sa) == cur_k else sa)

        polylines.append(chain)
    return polylines


VALID_ICON_POS_NAMES = ("center", "centroid", "middle", "top", "bottom", "left", "right", "vertices", "all")


def _polygon_area_centroid(pts: Sequence[tuple[float, float]]) -> list[float]:
    n = len(pts)
    if n == 0:
        return [0.0, 0.0]
    area2 = 0.0
    cx = 0.0
    cy = 0.0
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        cross = x0 * y1 - x1 * y0
        area2 += cross
        cx += (x0 + x1) * cross
        cy += (y0 + y1) * cross
    if abs(area2) > 1e-12:
        inv = 1.0 / (3.0 * area2)
        return [round(cx * inv, 6), round(cy * inv, 6)]
    return [
        round(sum(p[0] for p in pts) / n, 6),
        round(sum(p[1] for p in pts) / n, 6),
    ]


def _validate_icon_pos(icon_pos: Any) -> None:
    if isinstance(icon_pos, bool):
        raise ValueError(f"Invalid icon_pos={icon_pos!r}.")
    if isinstance(icon_pos, int):
        return
    if isinstance(icon_pos, str):
        if icon_pos.strip().lower() in VALID_ICON_POS_NAMES:
            return
        raise ValueError(
            f"Invalid icon_pos={icon_pos!r}. Expected 'center', 'top', 'bottom', 'left', 'right', 'vertices', an int vertex index, or (x, y)."
        )
    if isinstance(icon_pos, tuple) and len(icon_pos) == 2:
        if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in icon_pos):
            return
    if isinstance(icon_pos, Sequence) and not isinstance(icon_pos, (str, bytes)):
        if all(isinstance(v, int) and not isinstance(v, bool) for v in icon_pos):
            return
    raise ValueError(
        f"Invalid icon_pos={icon_pos!r}. Expected 'center', 'top', 'bottom', 'left', 'right', 'vertices', an int vertex index, or (x, y)."
    )


class Threshold:
    """Reusable `Axis2D` threshold / zone primitive (`y=...`, `x=...`, `center`/`radius`, `polygon`, or `where=...`)."""

    def __init__(
        self,
        where_pos: str | Callable[[float, float], bool | float] | None = None,
        *,
        y: float | str | Sequence[float | None] | None = None,
        x: float | str | Sequence[float | None] | None = None,
        center: tuple[float, float] | Sequence[float] | None = None,
        radius: float | Sequence[float] | None = None,
        polygon: Sequence[Sequence[float]] | None = None,
        line: tuple[tuple[float, float], tuple[float, float] | None, float | None] | None = None,
        segments: Sequence[tuple[float, float, float, float]] | None = None,
        smooth: bool = False,
        where: str | Callable[[float, float], bool | float] | None = None,
        outside: bool = False,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#ef4444",
        linestyle: str = "dashed",
        linewidth: float = 1.8,
        alpha: float = 0.90,
        fill: bool | None = None,
        fill_alpha: float = 0.14,
        icon: Icon | str | None = None,
        icon_pos: Any = "center",
        icon_size: float = 11.0,
        marker: str | None = None,
    ) -> None:
        eff_where = where if where is not None else where_pos
        ls = str(linestyle).strip().lower()
        if ls not in VALID_THRESHOLD_LINESTYLES:
            raise ValueError(
                f"Invalid Threshold linestyle {linestyle!r}. Expected one of {VALID_THRESHOLD_LINESTYLES}."
            )
        hex_to_rgb(color)

        self.y_raw = y
        self.x_raw = x
        self.center = (float(center[0]), float(center[1])) if center is not None else None
        if radius is None:
            self.radius: tuple[float, float] | None = None
        elif isinstance(radius, (int, float)) and not isinstance(radius, bool):
            rv = max(1e-6, float(radius))
            self.radius = (rv, rv)
        else:
            seq_r = list(radius)
            self.radius = (max(1e-6, float(seq_r[0])), max(1e-6, float(seq_r[1])))

        self.polygon = (
            [(float(p[0]), float(p[1])) for p in polygon] if polygon is not None else None
        )
        self.line = line
        self.segments = (
            [(float(s[0]), float(s[1]), float(s[2]), float(s[3])) for s in segments]
            if segments is not None
            else None
        )
        self.smooth = bool(smooth)
        self.where = eff_where
        self.outside = bool(outside)
        self.label = str(label)
        self.show_label = bool(show_label)
        self.in_legend = bool(in_legend)
        self.color = str(color)
        self.linestyle = ls
        self.linewidth = max(0.5, float(linewidth))
        self.alpha = max(0.0, min(1.0, float(alpha)))
        self.fill = fill
        self.fill_alpha = max(0.0, min(1.0, float(fill_alpha)))

        _validate_icon_pos(icon_pos)
        if icon is None:
            self._icon_obj: Icon | None = None
        elif isinstance(icon, Icon):
            self._icon_obj = icon
        elif isinstance(icon, str):
            self._icon_obj = Icon(icon, badge="#0f172a")
        else:
            raise TypeError(f"Expected fx.Icon or icon string for `icon`, got {type(icon).__name__}.")
        self.icon_pos = icon_pos
        self.icon_size = max(4.0, float(icon_size))
        self.marker = str(marker).strip().lower() if marker else None

        self._y_parsed = _parse_axis_spec(y) if y is not None else None
        self._x_parsed = _parse_axis_spec(x) if x is not None else None
        self._where_fn: Callable[[float, float], float] | None = None

        if eff_where is not None:
            if isinstance(eff_where, str):
                self._where_fn = _validate_and_compile_where_expr(eff_where)
            elif callable(eff_where):
                self._where_fn = lambda xv, yv: (
                    (1.0 if eff_where(xv, yv) else -1.0)
                    if isinstance(eff_where(xv, yv), bool)
                    else float(eff_where(xv, yv))
                )
            else:
                raise TypeError("Threshold `where` must be a string expression or callable `f(x, y)`.")

        if (
            self._y_parsed is None
            and self._x_parsed is None
            and self.center is None
            and self.polygon is None
            and self.line is None
            and self.segments is None
            and self._where_fn is None
        ):
            raise ValueError(
                "Threshold requires at least one geometry definition: `y`, `x`, `center`+`radius`, `polygon`, `line`, `segments`, or `where`."
            )
        if self.center is not None and self.radius is None:
            raise ValueError("Threshold with `center=(x0, y0)` also requires `radius=r` (or `radius=(rx, ry)`).")
        if self.polygon is not None and len(self.polygon) < 3:
            raise ValueError("Threshold `polygon` requires at least 3 `(x, y)` vertices.")

    def bound_hints(self) -> list[tuple[float | None, float | None]]:
        """Return finite `(x_opt, y_opt)` reference coordinates so auto-scaled axes keep thresholds in view."""
        hints: list[tuple[float | None, float | None]] = []
        if self._y_parsed is not None:
            _, y0, y1 = self._y_parsed
            if y0 is not None:
                hints.append((None, y0))
            if y1 is not None:
                hints.append((None, y1))
        if self._x_parsed is not None:
            _, x0, x1 = self._x_parsed
            if x0 is not None:
                hints.append((x0, None))
            if x1 is not None:
                hints.append((x1, None))
        if self.center is not None and self.radius is not None:
            cx, cy = self.center
            rx, ry = self.radius
            hints.extend([(cx - rx, cy - ry), (cx + rx, cy + ry)])
        if self.polygon is not None:
            hints.extend((px, py) for px, py in self.polygon)
        if self.line is not None:
            xy1, xy2, _slope = self.line
            if math.isfinite(xy1[0]) and math.isfinite(xy1[1]):
                hints.append((xy1[0], xy1[1]))
            if xy2 is not None and math.isfinite(xy2[0]) and math.isfinite(xy2[1]):
                hints.append((xy2[0], xy2[1]))
        if self.segments is not None:
            for sx0, sy0, sx1, sy1 in self.segments:
                hints.append((sx0 if math.isfinite(sx0) else None, sy0 if math.isfinite(sy0) else None))
                hints.append((sx1 if math.isfinite(sx1) else None, sy1 if math.isfinite(sy1) else None))
        return hints

    def compile_spec(
        self,
        x_min: float,
        x_max: float,
        y_min: float,
        y_max: float,
    ) -> dict[str, Any]:
        """Compile this `Threshold` into a renderer-agnostic declarative spec over `[x_min, x_max] x [y_min, y_max]`."""
        fill_polys: list[list[list[float]]] = []
        contours: list[list[list[float]]] = []
        anchor_pt: list[float] | None = None
        analytic: dict[str, Any] | None = None

        # 1. Declarative rule (`where=...`) via sub-pixel Marching Squares
        if self._where_fn is not None:
            fn = (lambda xv, yv: -self._where_fn(xv, yv)) if self.outside else self._where_fn  # type: ignore[misc]
            fill_polys, contours = _marching_squares_region(fn, x_min, x_max, y_min, y_max)
            if self.fill is False:
                fill_polys = []
            if contours:
                longest = max(contours, key=len)
                idx_lbl = min(len(longest) - 1, int(len(longest) * 0.82))
                mid = longest[idx_lbl]
                anchor_pt = [mid[0], mid[1]]

        # 2. Polygon or smooth closed Catmull-Rom organic blob
        elif self.polygon is not None:
            verts = (
                _catmull_rom_closed(self.polygon, subdiv=12)
                if self.smooth
                else list(self.polygon)
            )
            ring = [[round(px, 6), round(py, 6)] for px, py in verts]
            closed_line = ring + [ring[0]]
            contours.append(closed_line)
            if self.fill is not False:
                fill_polys.append(ring)
            top_v = max(verts, key=lambda p: p[1])
            anchor_pt = [round(top_v[0], 6), round(top_v[1], 6)]

        # 3. Radial distance zone around `center`
        elif self.center is not None and self.radius is not None:
            cx, cy = self.center
            rx, ry = self.radius
            ring = [
                [
                    round(cx + rx * math.cos(2.0 * math.pi * i / 64.0), 6),
                    round(cy + ry * math.sin(2.0 * math.pi * i / 64.0), 6),
                ]
                for i in range(64)
            ]
            contours.append(ring + [ring[0]])
            if self.fill is not False:
                fill_polys.append(ring)
            anchor_pt = [round(cx, 6), round(cy + ry, 6)]

        # 3b. Infinite straight line through two points or point + slope (`axline`)
        elif self.line is not None:
            xy1, xy2, slope = self.line
            if xy2 is not None:
                dx = xy2[0] - xy1[0]
                dy = xy2[1] - xy1[1]
            elif slope is not None:
                if math.isinf(slope):
                    dx, dy = 0.0, 1.0
                else:
                    dx, dy = 1.0, float(slope)
            else:
                dx, dy = 1.0, 0.0
            clipped = _clip_infinite_line_to_box(xy1[0], xy1[1], dx, dy, x_min, x_max, y_min, y_max)
            analytic = {
                "kind": "line",
                "x1": round(xy1[0], 6),
                "y1": round(xy1[1], 6),
                "dx": round(dx, 6),
                "dy": round(dy, 6),
            }
            if len(clipped) == 2:
                contours.append(clipped)
                anchor_pt = [
                    round(clipped[0][0] + 0.82 * (clipped[1][0] - clipped[0][0]), 6),
                    round(clipped[0][1] + 0.82 * (clipped[1][1] - clipped[0][1]), 6),
                ]

        # 3c. Bounded segments or half-infinite rays (`hlines` / `vlines`)
        elif self.segments is not None:
            def _enc_coord(v: float) -> float | str:
                if math.isinf(v):
                    return "-inf" if v < 0 else "+inf"
                return round(v, 6)

            enc_segs: list[list[float | str]] = []
            for sx0, sy0, sx1, sy1 in self.segments:
                enc_segs.append([_enc_coord(sx0), _enc_coord(sy0), _enc_coord(sx1), _enc_coord(sy1)])
                cx0 = x_min if (math.isinf(sx0) and sx0 < 0) else (x_max if (math.isinf(sx0) and sx0 > 0) else sx0)
                cx1 = x_min if (math.isinf(sx1) and sx1 < 0) else (x_max if (math.isinf(sx1) and sx1 > 0) else sx1)
                cy0 = y_min if (math.isinf(sy0) and sy0 < 0) else (y_max if (math.isinf(sy0) and sy0 > 0) else sy0)
                cy1 = y_min if (math.isinf(sy1) and sy1 < 0) else (y_max if (math.isinf(sy1) and sy1 > 0) else sy1)
                contours.append([[round(cx0, 6), round(cy0, 6)], [round(cx1, 6), round(cy1, 6)]])
            analytic = {"kind": "segments", "segments": enc_segs}
            if contours:
                last_seg = contours[-1]
                anchor_pt = [
                    round(0.5 * (last_seg[0][0] + last_seg[1][0]), 6),
                    round(0.5 * (last_seg[0][1] + last_seg[1][1]), 6),
                ]

        # 4. Analytic horizontal / vertical lines, half-planes & bands
        else:
            bx0, bx1 = x_min, x_max
            by0, by1 = y_min, y_max
            has_zone = False

            if self._y_parsed is not None:
                ymode, y0, y1 = self._y_parsed
                if ymode == "line" and y0 is not None:
                    contours.append([[x_min, y0], [x_max, y0]])
                    anchor_pt = [x_max - (x_max - x_min) * 0.03, y0]
                elif ymode == "gt" and y0 is not None:
                    has_zone = True
                    by0 = max(by0, y0)
                    contours.append([[x_min, y0], [x_max, y0]])
                    anchor_pt = [x_max - (x_max - x_min) * 0.03, y0]
                elif ymode == "lt" and y1 is not None:
                    has_zone = True
                    by1 = min(by1, y1)
                    contours.append([[x_min, y1], [x_max, y1]])
                    anchor_pt = [x_max - (x_max - x_min) * 0.03, y1]
                elif ymode == "band" and y0 is not None and y1 is not None:
                    has_zone = True
                    by0, by1 = max(by0, y0), min(by1, y1)
                    contours.append([[x_min, y0], [x_max, y0]])
                    contours.append([[x_min, y1], [x_max, y1]])
                    anchor_pt = [x_max - (x_max - x_min) * 0.03, y1]

            if self._x_parsed is not None:
                xmode, x0, x1 = self._x_parsed
                if xmode == "line" and x0 is not None:
                    contours.append([[x0, y_min], [x0, y_max]])
                    anchor_pt = [x0, y_max - (y_max - y_min) * 0.06]
                elif xmode == "gt" and x0 is not None:
                    has_zone = True
                    bx0 = max(bx0, x0)
                    contours.append([[x0, y_min], [x0, y_max]])
                    anchor_pt = [x0, y_max - (y_max - y_min) * 0.06]
                elif xmode == "lt" and x1 is not None:
                    has_zone = True
                    bx1 = min(bx1, x1)
                    contours.append([[x1, y_min], [x1, y_max]])
                    anchor_pt = [x1, y_max - (y_max - y_min) * 0.06]
                elif xmode == "band" and x0 is not None and x1 is not None:
                    has_zone = True
                    bx0, bx1 = max(bx0, x0), min(bx1, x1)
                    contours.append([[x0, y_min], [x0, y_max]])
                    contours.append([[x1, y_min], [x1, y_max]])
                    anchor_pt = [x1, y_max - (y_max - y_min) * 0.06]

            want_fill = self.fill if self.fill is not None else has_zone
            if want_fill and bx1 > bx0 and by1 > by0:
                fill_polys.append([[bx0, by0], [bx1, by0], [bx1, by1], [bx0, by1]])
            analytic = {
                "kind": "axis",
                "y_mode": self._y_parsed[0] if self._y_parsed is not None else None,
                "y0": self._y_parsed[1] if self._y_parsed is not None else None,
                "y1": self._y_parsed[2] if self._y_parsed is not None else None,
                "x_mode": self._x_parsed[0] if self._x_parsed is not None else None,
                "x0": self._x_parsed[1] if self._x_parsed is not None else None,
                "x1": self._x_parsed[2] if self._x_parsed is not None else None,
                "fill": bool(want_fill),
            }

        icon_anchors: list[list[float]] = []
        if self._icon_obj is not None:
            pos = self.icon_pos
            if isinstance(pos, tuple) and len(pos) == 2:
                icon_anchors = [[round(float(pos[0]), 6), round(float(pos[1]), 6)]]
            elif self.polygon is not None and len(self.polygon) > 0:
                pts_p = self.polygon
                if isinstance(pos, int) and not isinstance(pos, bool):
                    vp = pts_p[pos % len(pts_p)]
                    icon_anchors = [[round(vp[0], 6), round(vp[1], 6)]]
                elif isinstance(pos, Sequence) and not isinstance(pos, (str, bytes)):
                    icon_anchors = [
                        [round(pts_p[int(idx) % len(pts_p)][0], 6), round(pts_p[int(idx) % len(pts_p)][1], 6)]
                        for idx in pos
                    ]
                else:
                    key_p = str(pos).strip().lower()
                    if key_p in ("center", "centroid", "middle"):
                        icon_anchors = [_polygon_area_centroid(pts_p)]
                    elif key_p in ("vertices", "all"):
                        icon_anchors = [[round(px, 6), round(py, 6)] for px, py in pts_p]
                    elif key_p == "top":
                        vp = max(pts_p, key=lambda p: p[1])
                        icon_anchors = [[round(vp[0], 6), round(vp[1], 6)]]
                    elif key_p == "bottom":
                        vp = min(pts_p, key=lambda p: p[1])
                        icon_anchors = [[round(vp[0], 6), round(vp[1], 6)]]
                    elif key_p == "left":
                        vp = min(pts_p, key=lambda p: p[0])
                        icon_anchors = [[round(vp[0], 6), round(vp[1], 6)]]
                    elif key_p == "right":
                        vp = max(pts_p, key=lambda p: p[0])
                        icon_anchors = [[round(vp[0], 6), round(vp[1], 6)]]
            elif self.center is not None:
                icon_anchors = [[round(self.center[0], 6), round(self.center[1], 6)]]
            elif anchor_pt is not None:
                icon_anchors = [[round(anchor_pt[0], 6), round(anchor_pt[1], 6)]]

        if not self.show_label:
            anchor_pt = None
        elif self.polygon is not None and anchor_pt is not None and icon_anchors:
            x_span = max(1e-9, abs(x_max - x_min))
            y_span = max(1e-9, abs(y_max - y_min))

            def _min_icon_dist(pt: Sequence[float]) -> float:
                return min(
                    math.hypot((pt[0] - ia[0]) / x_span, (pt[1] - ia[1]) / y_span)
                    for ia in icon_anchors
                )

            if _min_icon_dist(anchor_pt) < 0.16:
                c_pt = _polygon_area_centroid(self.polygon)
                if _min_icon_dist(c_pt) >= 0.14:
                    anchor_pt = c_pt
                else:
                    cands = [c_pt] + [[round(px, 6), round(py, 6)] for px, py in self.polygon]
                    anchor_pt = max(cands, key=_min_icon_dist)

        vertex_pts = (
            [[round(px, 6), round(py, 6)] for px, py in self.polygon]
            if (self.marker and self.polygon is not None)
            else []
        )

        return {
            "label": self.label,
            "in_legend": self.in_legend,
            "color": self.color,
            "linestyle": self.linestyle,
            "linewidth": self.linewidth,
            "alpha": self.alpha,
            "fill_alpha": self.fill_alpha if fill_polys else 0.0,
            "fill_polygons": fill_polys,
            "contour_lines": contours,
            "label_anchor": anchor_pt,
            "icon_id": self._icon_obj.id if self._icon_obj is not None else None,
            "icon_spec": self._icon_obj.to_dict() if self._icon_obj is not None else None,
            "icon_size": self.icon_size,
            "icon_anchors": icon_anchors,
            "vertex_marker": self.marker,
            "vertex_points": vertex_pts,
            "bound_hints": [[hx, hy] for hx, hy in self.bound_hints()],
            "analytic": analytic,
            "show_label": bool(self.show_label),
        }


# --- Shared Headless Renderers (Pillow, SVG & TUI) for ALL `Axis2D` Charts ---


def render_thresholds_pillow_fills(
    plot_layer: Image.Image,
    thresholds: Sequence[Mapping[str, Any]],
    to_local_x: Callable[[float], float],
    to_local_y: Callable[[float], float],
    rgba_fn: Callable[[str, float], tuple[int, int, int, int]],
) -> Image.Image:
    """Render translucent threshold zone fills onto `plot_layer` (single mask per threshold = zero seams)."""
    pw_i, ph_i = plot_layer.size
    for th in thresholds:
        polys = th.get("fill_polygons") or []
        f_alpha = float(th.get("fill_alpha", 0.0))
        if not polys or f_alpha <= 1e-4:
            continue
        mask = Image.new("L", (pw_i, ph_i), 0)
        mdraw = ImageDraw.Draw(mask)
        for poly in polys:
            pts = [(to_local_x(float(p[0])), to_local_y(float(p[1]))) for p in poly]
            if len(pts) >= 3:
                mdraw.polygon(pts, fill=255)
        col_rgba = rgba_fn(str(th.get("color", "#ef4444")), f_alpha)
        color_im = Image.new("RGBA", (pw_i, ph_i), col_rgba)
        zone_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
        zone_layer.paste(color_im, (0, 0), mask=mask)
        plot_layer = Image.alpha_composite(plot_layer, zone_layer)
    return plot_layer


def _icon_obstacle_rect(
    ic_spec: Mapping[str, Any],
    cx: float,
    cy: float,
    base_rad: float,
) -> tuple[float, float, float, float]:
    scale = float(ic_spec.get("scale", 1.0))
    half_sz = max(2.5, base_rad * scale * 1.25)
    anchor = str(ic_spec.get("anchor", "center"))
    dy = -half_sz if anchor == "bottom" else (half_sz if anchor == "top" else 0.0)
    ext_r = half_sz * 1.20 if ic_spec.get("badge") else half_sz * 1.02
    return (cx - ext_r, cy + dy - ext_r, ext_r * 2.0, ext_r * 2.0)


def _nudge_badge_rect(
    bx: float,
    by: float,
    bw: float,
    bh: float,
    min_y: float,
    max_y: float,
    placed: list[tuple[float, float, float, float]],
    gap: float = 3.5,
    min_x: float | None = None,
    max_x: float | None = None,
) -> tuple[float, float]:
    for _ in range(10):
        hit = next(
            (
                (px, py, pw, ph)
                for (px, py, pw, ph) in placed
                if bx < px + pw + gap and bx + bw + gap > px and by < py + ph + gap and by + bh + gap > py
            ),
            None,
        )
        if hit is None:
            break
        px, py, pw, ph = hit
        down_y = py + ph + gap
        up_y = py - bh - gap
        if down_y + bh <= max_y:
            by = down_y
        elif up_y >= min_y:
            by = up_y
        elif max_x is not None and px + pw + gap + bw <= max_x:
            bx = px + pw + gap
        elif min_x is not None and px - bw - gap >= min_x:
            bx = px - bw - gap
        else:
            break
    placed.append((bx, by, bw, bh))
    return (bx, by)


def render_thresholds_pillow_overlays(
    plot_layer: Image.Image,
    thresholds: Sequence[Mapping[str, Any]],
    to_local_x: Callable[[float], float],
    to_local_y: Callable[[float], float],
    rgba_fn: Callable[[str, float], tuple[int, int, int, int]],
    load_font: Callable[..., Any],
    fscale: float,
    s: float,
    is_mono: bool,
    draw_dashed_fn: Callable[..., None],
) -> None:
    """Render crisp threshold contour lines, vertex markers, icons, and non-overlapping pill badges."""
    pw_i, ph_i = plot_layer.size
    pdraw = ImageDraw.Draw(plot_layer)
    f_badge = load_font(max(9, int(round(10.5 * fscale * s))), bold=True, mono=is_mono)
    placed_badges: list[tuple[float, float, float, float]] = []

    # Pass 1: contours, vertex markers, and icons (registering icon obstacles in `placed_badges`)
    for th in thresholds:
        col_hex = str(th.get("color", "#ef4444"))
        ls = str(th.get("linestyle", "dashed"))
        lw = max(1, int(round(float(th.get("linewidth", 1.8)) * s)))
        op = float(th.get("alpha", 0.90))
        if ls != "none" and op > 1e-4:
            for line in th.get("contour_lines") or []:
                pts = [(to_local_x(float(p[0])), to_local_y(float(p[1]))) for p in line]
                if len(pts) >= 2:
                    draw_dashed_fn(pdraw, pts, rgba_fn(col_hex, op), lw, ls, s)

        v_mk = th.get("vertex_marker")
        v_pts = th.get("vertex_points") or ()
        if v_mk and v_pts:
            mr = 3.8 * s
            for vp in v_pts:
                vx, vy = to_local_x(float(vp[0])), to_local_y(float(vp[1]))
                pdraw.ellipse(
                    [vx - mr, vy - mr, vx + mr, vy + mr],
                    fill=(15, 23, 42, 255),
                    outline=rgba_fn(col_hex, 1.0),
                    width=max(1, int(round(1.8 * s))),
                )

        ic_spec = th.get("icon_spec")
        ic_anchors = th.get("icon_anchors") or ()
        if ic_spec and ic_anchors:
            ic_rad = float(th.get("icon_size", 11.0)) * s
            for ia in ic_anchors:
                ix = to_local_x(float(ia[0]))
                iy = to_local_y(float(ia[1]))
                draw_icon_on_pillow(plot_layer, ic_spec, ix, iy, ic_rad, col_hex, 1.0)
                placed_badges.append(_icon_obstacle_rect(ic_spec, ix, iy, ic_rad))
            pdraw = ImageDraw.Draw(plot_layer)

    # Pass 2: inline label pills (guaranteed zero overlap with icons & sibling pills)
    for th in thresholds:
        col_hex = str(th.get("color", "#ef4444"))
        lbl = str(th.get("label", "")).strip()
        anc = th.get("label_anchor")
        if lbl and isinstance(anc, Sequence) and len(anc) >= 2:
            ax = to_local_x(float(anc[0]))
            ay = to_local_y(float(anc[1]))
            tw = pdraw.textlength(lbl, font=f_badge)
            bw = tw + 12.0 * s
            bh = 17.0 * fscale * s
            bx = max(3.0 * s, min(pw_i - bw - 3.0 * s, ax - bw * 0.5))
            by = max(3.0 * s, min(ph_i - bh - 3.0 * s, ay - bh * 0.5))
            bx, by = _nudge_badge_rect(
                bx,
                by,
                bw,
                bh,
                3.0 * s,
                ph_i - 3.0 * s,
                placed_badges,
                4.0 * s,
                3.0 * s,
                pw_i - 3.0 * s,
            )
            pdraw.rounded_rectangle(
                [bx, by, bx + bw, by + bh],
                radius=max(3, int(round(5.0 * s))),
                fill=(15, 23, 42, 224),
                outline=rgba_fn(col_hex, 0.85),
                width=max(1, int(round(1.0 * s))),
            )
            pdraw.text(
                (bx + bw * 0.5, by + bh * 0.5),
                lbl,
                fill=rgba_fn(col_hex, 1.0),
                font=f_badge,
                anchor="mm",
            )


def render_thresholds_svg_fills(
    thresholds: Sequence[Mapping[str, Any]],
    to_svg_x: Callable[[float], float],
    to_svg_y: Callable[[float], float],
) -> list[str]:
    out: list[str] = []
    for th in thresholds:
        polys = th.get("fill_polygons") or []
        f_alpha = float(th.get("fill_alpha", 0.0))
        if not polys or f_alpha <= 1e-4:
            continue
        cmds: list[str] = []
        for poly in polys:
            if len(poly) < 3:
                continue
            cmds.append(f"M {to_svg_x(float(poly[0][0])):.2f} {to_svg_y(float(poly[0][1])):.2f}")
            cmds.extend(f"L {to_svg_x(float(p[0])):.2f} {to_svg_y(float(p[1])):.2f}" for p in poly[1:])
            cmds.append("Z")
        if cmds:
            col = html.escape(str(th.get("color", "#ef4444")))
            out.append(
                f'    <path d="{" ".join(cmds)}" fill="{col}" fill-opacity="{f_alpha:.3f}" />'
            )
    return out


def render_thresholds_svg_overlays(
    thresholds: Sequence[Mapping[str, Any]],
    to_svg_x: Callable[[float], float],
    to_svg_y: Callable[[float], float],
    ax_x: float,
    ax_y: float,
    ax_w: float,
    ax_h: float,
    cell_font: str,
    fscale: float,
) -> list[str]:
    out: list[str] = []
    placed_svg_badges: list[tuple[float, float, float, float]] = []

    # Pass 1: contours, vertex markers, and icons
    for th in thresholds:
        col = html.escape(str(th.get("color", "#ef4444")))
        ls = str(th.get("linestyle", "dashed"))
        lw = float(th.get("linewidth", 1.8))
        op = float(th.get("alpha", 0.90))
        dash_attr = (
            ' stroke-dasharray="6 4"'
            if ls == "dashed"
            else (' stroke-dasharray="2 3.5"' if ls == "dotted" else "")
        )
        if ls != "none" and op > 1e-4:
            cmds: list[str] = []
            for line in th.get("contour_lines") or []:
                if len(line) < 2:
                    continue
                cmds.append(f"M {to_svg_x(float(line[0][0])):.2f} {to_svg_y(float(line[0][1])):.2f}")
                cmds.extend(f"L {to_svg_x(float(p[0])):.2f} {to_svg_y(float(p[1])):.2f}" for p in line[1:])
            if cmds:
                out.append(
                    f'    <path d="{" ".join(cmds)}" fill="none" stroke="{col}" '
                    f'stroke-opacity="{op:.2f}" stroke-width="{lw:.2f}" '
                    f'stroke-linecap="round" stroke-linejoin="round"{dash_attr} />'
                )

        v_mk = th.get("vertex_marker")
        v_pts = th.get("vertex_points") or ()
        if v_mk and v_pts:
            for vp in v_pts:
                vx, vy = to_svg_x(float(vp[0])), to_svg_y(float(vp[1]))
                out.append(
                    f'    <circle cx="{vx:.2f}" cy="{vy:.2f}" r="3.8" fill="#0f172a" stroke="{col}" stroke-width="1.8" />'
                )

        ic_spec = th.get("icon_spec")
        ic_anchors = th.get("icon_anchors") or ()
        if ic_spec and ic_anchors:
            ic_rad = float(th.get("icon_size", 11.0))
            for ia in ic_anchors:
                ix = to_svg_x(float(ia[0]))
                iy = to_svg_y(float(ia[1]))
                out.append(
                    render_icon_svg_markup(
                        ic_spec,
                        ix,
                        iy,
                        ic_rad,
                        str(th.get("color", "#ef4444")),
                        1.0,
                    )
                )
                placed_svg_badges.append(_icon_obstacle_rect(ic_spec, ix, iy, ic_rad))

    # Pass 2: inline label pills
    for th in thresholds:
        col = html.escape(str(th.get("color", "#ef4444")))
        lbl = str(th.get("label", "")).strip()
        anc = th.get("label_anchor")
        if lbl and isinstance(anc, Sequence) and len(anc) >= 2:
            px = to_svg_x(float(anc[0]))
            py = to_svg_y(float(anc[1]))
            bw = len(lbl) * 6.3 * fscale + 12.0 * fscale
            bh = 17.0 * fscale
            bx = max(ax_x + 3.0, min(ax_x + ax_w - bw - 3.0, px - bw * 0.5))
            by = max(ax_y + 3.0, min(ax_y + ax_h - bh - 3.0, py - bh * 0.5))
            bx, by = _nudge_badge_rect(
                bx,
                by,
                bw,
                bh,
                ax_y + 3.0,
                ax_y + ax_h - 3.0,
                placed_svg_badges,
                4.0,
                ax_x + 3.0,
                ax_x + ax_w - 3.0,
            )
            out.append(
                f'    <rect x="{bx:.1f}" y="{by:.1f}" width="{bw:.1f}" height="{bh:.1f}" rx="5" '
                f'fill="#0f172a" fill-opacity="0.88" stroke="{col}" stroke-opacity="0.85" stroke-width="1" />'
            )
            out.append(
                f'    <text x="{bx + bw * 0.5:.1f}" y="{by + bh * 0.5:.1f}" text-anchor="middle" '
                f'dominant-baseline="middle" fill="{col}" font-family="{cell_font}" '
                f'font-size="{10.5 * fscale:.1f}" font-weight="700">{html.escape(lbl)}</text>'
            )
    return out
