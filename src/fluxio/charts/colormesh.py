"""Level-3 `Colormesh(Field2D)` — 2D/3D rectilinear, non-uniform & curvilinear pseudocolor quad mesh."""

from __future__ import annotations

import html
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

from PIL import ImageDraw

from ..theme import hex_luminance, resolve_cell_style
from ._common import DynamicSourceBuffer
from ._field2d_render import (
    Field2DPillowFrame,
    Field2DSvgFrame,
    project_sphere_point,
    render_field2d_halfblock_tui,
    render_field2d_pillow_scaffold,
    render_field2d_svg_scaffold,
)
from .base import register_chart_renderers
from .families import (
    Field2D,
    format_tick_number,
    sample_field_colormap_hex,
    sample_field_colormap_rgb,
)

VALID_SHADINGS = ("auto", "flat", "nearest", "gouraud")


def _is_2d_array(obj: Any) -> bool:
    if obj is None or isinstance(obj, (str, bytes, dict)):
        return False
    if hasattr(obj, "ndim"):
        return int(obj.ndim) == 2
    if isinstance(obj, Sequence) and len(obj) > 0:
        first = obj[0]
        return isinstance(first, Sequence) and not isinstance(first, (str, bytes))
    return False


def _to_1d_floats(arr: Any) -> list[float]:
    if hasattr(arr, "tolist"):
        arr = arr.tolist()
    return [float(v) for v in arr]


def _to_2d_optional_floats(arr: Any) -> list[list[float | None]]:
    if hasattr(arr, "tolist"):
        arr = arr.tolist()
    if not isinstance(arr, Sequence) or len(arr) == 0:
        raise ValueError("Colormesh `C` must be a non-empty 2D array.")
    rows: list[list[float | None]] = []
    width: int | None = None
    for row in arr:
        if not isinstance(row, Sequence) or isinstance(row, (str, bytes)):
            raise ValueError("Colormesh `C` must be a 2D array of rows.")
        if width is None:
            width = len(row)
            if width == 0:
                raise ValueError("Colormesh `C` rows cannot be empty.")
        elif len(row) != width:
            raise ValueError("Colormesh `C` rows must all have the same length.")
        parsed_row: list[float | None] = []
        for v in row:
            if v is None:
                parsed_row.append(None)
            else:
                fv = float(v)
                parsed_row.append(fv if math.isfinite(fv) else None)
        rows.append(parsed_row)
    return rows


def _to_2d_floats(arr: Any) -> list[list[float]]:
    if hasattr(arr, "tolist"):
        arr = arr.tolist()
    if not isinstance(arr, Sequence) or len(arr) == 0:
        raise ValueError("Colormesh coordinate grid must be a non-empty 2D array.")
    rows: list[list[float]] = []
    width: int | None = None
    for row in arr:
        if not isinstance(row, Sequence) or isinstance(row, (str, bytes)):
            raise ValueError("Colormesh 2D coordinate grid must be a sequence of rows.")
        if width is None:
            width = len(row)
        elif len(row) != width:
            raise ValueError("Colormesh 2D coordinate grid rows must have equal length.")
        rows.append([float(v) for v in row])
    return rows


def _expand_1d_centers_to_edges(centers: list[float]) -> list[float]:
    n = len(centers)
    if n == 0:
        return [0.0, 1.0]
    if n == 1:
        return [centers[0] - 0.5, centers[0] + 0.5]
    edges = [0.0] * (n + 1)
    edges[0] = centers[0] - 0.5 * (centers[1] - centers[0])
    for i in range(1, n):
        edges[i] = 0.5 * (centers[i - 1] + centers[i])
    edges[n] = centers[-1] + 0.5 * (centers[-1] - centers[-2])
    return edges


def _expand_2d_centers_to_corners(grid: list[list[float]]) -> list[list[float]]:
    m = len(grid)
    n = len(grid[0])
    # First expand along columns (M x N -> M x (N+1))
    col_exp = [_expand_1d_centers_to_edges(row) for row in grid]
    # Then expand along rows (M x (N+1) -> (M+1) x (N+1))
    out = [[0.0] * (n + 1) for _ in range(m + 1)]
    for j in range(n + 1):
        col_vals = [col_exp[i][j] for i in range(m)]
        exp_col = _expand_1d_centers_to_edges(col_vals)
        for i in range(m + 1):
            out[i][j] = exp_col[i]
    return out


def _normalize_shading(shading: str) -> str:
    sh = str(shading or "auto").strip().lower()
    if sh not in VALID_SHADINGS:
        raise ValueError(
            f"Invalid shading '{shading}'. Expected one of: {', '.join(VALID_SHADINGS)}"
        )
    return sh


def _format_cell_annotation(
    val: float,
    annotate: bool | str,
    precision: int | None,
) -> str:
    if isinstance(annotate, str):
        fmt = annotate.strip()
        try:
            return format(val, fmt)
        except Exception:
            return f"{val:.2f}"
    if precision is not None:
        return f"{val:.{max(0, int(precision))}f}"
    if abs(val) >= 100.0 or float(val).is_integer():
        return f"{val:.0f}"
    if abs(val) >= 10.0:
        return f"{val:.1f}"
    return f"{val:.2f}"


def _shade_rgb(rgb: tuple[int, int, int], factor: float) -> str:
    r = max(0, min(255, int(round(rgb[0] * factor))))
    g = max(0, min(255, int(round(rgb[1] * factor))))
    b = max(0, min(255, int(round(rgb[2] * factor))))
    return f"#{r:02x}{g:02x}{b:02x}"


def _compile_mesh_payload(
    raw_x: Any,
    raw_y: Any,
    raw_c: Any,
    shading_req: str,
    vmin_override: float | None,
    vmax_override: float | None,
) -> dict[str, Any]:
    c_grid = _to_2d_optional_floats(raw_c)
    m = len(c_grid)
    n = len(c_grid[0])

    flat_vals = [v for row in c_grid for v in row if v is not None]
    v_min = float(vmin_override) if vmin_override is not None else (min(flat_vals) if flat_vals else 0.0)
    v_max = float(vmax_override) if vmax_override is not None else (max(flat_vals) if flat_vals else 1.0)
    if v_max <= v_min:
        v_max = v_min + 1.0

    # Case 1: Uniform C only
    if raw_x is None and raw_y is None:
        if shading_req == "gouraud":
            x_edges = [float(j) for j in range(n)]
            y_edges = [float(i) for i in range(m)]
            return {
                "mesh_type": "rectilinear",
                "shading": "gouraud",
                "x_edges": x_edges,
                "y_edges": y_edges,
                "x_grid": None,
                "y_grid": None,
                "values": c_grid,
                "x_domain": [x_edges[0], x_edges[-1] if len(x_edges) > 1 else x_edges[0] + 1.0],
                "y_domain": [y_edges[0], y_edges[-1] if len(y_edges) > 1 else y_edges[0] + 1.0],
                "vmin": v_min,
                "vmax": v_max,
            }
        x_edges = [float(j) for j in range(n + 1)]
        y_edges = [float(i) for i in range(m + 1)]
        return {
            "mesh_type": "rectilinear",
            "shading": "flat",
            "x_edges": x_edges,
            "y_edges": y_edges,
            "x_grid": None,
            "y_grid": None,
            "values": c_grid,
            "x_domain": [x_edges[0], x_edges[-1]],
            "y_domain": [y_edges[0], y_edges[-1]],
            "vmin": v_min,
            "vmax": v_max,
        }

    if raw_x is None or raw_y is None:
        raise ValueError("Colormesh requires both `X` and `Y` when providing explicit coordinates.")

    # Case 2: 2D Curvilinear Quad Mesh
    if _is_2d_array(raw_x) or _is_2d_array(raw_y):
        xg = _to_2d_floats(raw_x)
        yg = _to_2d_floats(raw_y)
        xm, xn = len(xg), len(xg[0])
        if len(yg) != xm or len(yg[0]) != xn:
            raise ValueError(
                f"Colormesh 2D `X` ({xm}x{xn}) and `Y` ({len(yg)}x{len(yg[0])}) must have identical shapes."
            )

        if shading_req == "gouraud":
            if (xm, xn) != (m, n):
                raise ValueError(
                    f"Colormesh shading='gouraud' requires X/Y shape ({xm}x{xn}) to match C shape ({m}x{n})."
                )
            resolved_sh = "gouraud"
            x_out, y_out, v_out = xg, yg, c_grid
        elif (xm, xn) == (m + 1, n + 1):
            resolved_sh = "flat"
            x_out, y_out, v_out = xg, yg, c_grid
        elif (xm, xn) == (m, n):
            if shading_req == "flat" and m > 1 and n > 1:
                resolved_sh = "flat"
                x_out, y_out = xg, yg
                v_out = [row[:-1] for row in c_grid[:-1]]
            else:
                resolved_sh = "flat"
                x_out = _expand_2d_centers_to_corners(xg)
                y_out = _expand_2d_centers_to_corners(yg)
                v_out = c_grid
        else:
            raise ValueError(
                f"Incompatible 2D mesh shapes: X/Y=({xm}x{xn}) vs C=({m}x{n}). "
                f"Expected ({m + 1}x{n + 1}) or ({m}x{n})."
            )

        all_x = [v for row in x_out for v in row]
        all_y = [v for row in y_out for v in row]
        x0, x1 = min(all_x), max(all_x)
        y0, y1 = min(all_y), max(all_y)
        if x1 <= x0:
            x1 = x0 + 1.0
        if y1 <= y0:
            y1 = y0 + 1.0
        return {
            "mesh_type": "curvilinear",
            "shading": resolved_sh,
            "x_edges": None,
            "y_edges": None,
            "x_grid": x_out,
            "y_grid": y_out,
            "values": v_out,
            "x_domain": [x0, x1],
            "y_domain": [y0, y1],
            "vmin": v_min,
            "vmax": v_max,
        }

    # Case 3: 1D Rectilinear (Uniform or Non-Uniform)
    x1d = _to_1d_floats(raw_x)
    y1d = _to_1d_floats(raw_y)
    nx_in, ny_in = len(x1d), len(y1d)

    if shading_req == "gouraud":
        if (ny_in, nx_in) != (m, n):
            raise ValueError(
                f"Colormesh shading='gouraud' requires len(X)={nx_in}=={n} and len(Y)={ny_in}=={m}."
            )
        resolved_sh = "gouraud"
        xe, ye, v_out = x1d, y1d, c_grid
    elif nx_in == n + 1 and ny_in == m + 1:
        resolved_sh = "flat"
        xe, ye, v_out = x1d, y1d, c_grid
    elif nx_in == n and ny_in == m:
        if shading_req == "flat" and m > 1 and n > 1:
            resolved_sh = "flat"
            xe, ye = x1d, y1d
            v_out = [row[:-1] for row in c_grid[:-1]]
        else:
            resolved_sh = "flat"
            xe = _expand_1d_centers_to_edges(x1d)
            ye = _expand_1d_centers_to_edges(y1d)
            v_out = c_grid
    else:
        raise ValueError(
            f"Incompatible 1D coordinate lengths: len(X)={nx_in}, len(Y)={ny_in} for C shape ({m}x{n}). "
            f"Expected ({n + 1}, {m + 1}) or ({n}, {m})."
        )

    x0, x1 = min(xe), max(xe)
    y0, y1 = min(ye), max(ye)
    if x1 <= x0:
        x1 = x0 + 1.0
    if y1 <= y0:
        y1 = y0 + 1.0
    return {
        "mesh_type": "rectilinear",
        "shading": resolved_sh,
        "x_edges": xe,
        "y_edges": ye,
        "x_grid": None,
        "y_grid": None,
        "values": v_out,
        "x_domain": [x0, x1],
        "y_domain": [y0, y1],
        "vmin": v_min,
        "vmax": v_max,
    }


class Colormesh(Field2D):
    """2D/3D pseudocolor quad mesh supporting uniform, non-uniform 1D, and curvilinear 2D grids.

    Supports:
    - `fx.Colormesh(C)` (uniform 2D scalar matrix)
    - `fx.Colormesh(X, Y, C)` (1D non-uniform edges/centers OR 2D curvilinear quad coordinates)
    - `NaN` / `None` transparent masked holes, `edgecolors`, `shading="auto"|"flat"|"nearest"|"gouraud"`
    - Optional in-cell numeric annotations (`annotate=True` or format string like `".2f"`)
    - Interactive 2D ↔ 3D orthographic elevation & live `lambda t:` / generator animations.
    """

    kind: str = "colormesh"

    def __init__(
        self,
        c_or_x: Any,
        y: Any = None,
        c: Any = None,
        *,
        x: Any = None,
        cmap: str = "viridis",
        vmin: float | None = None,
        vmax: float | None = None,
        shading: str = "auto",
        edgecolors: str | None = None,
        linewidth: float = 0.8,
        alpha: float = 1.0,
        annotate: bool | str = False,
        xticklabels: Sequence[str] | None = None,
        yticklabels: Sequence[str] | None = None,
        colorbar: bool = True,
        colorbar_label: str = "",
        unit: str = "",
        precision: int | None = None,
        view: str = "2d",
        geometry: str = "planar",
        allow_3d: bool = True,
        elev: float = 38.0,
        azim: float = -52.0,
        zscale: float = 1.0,
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "Value",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = False,
        card_title: str = "",
        label: str = "",
        color: str | None = None,
        description: str = "",
        **figure_kwargs: Any,
    ) -> None:
        super().__init__(
            cmap=cmap,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            vmin=vmin,
            vmax=vmax,
            allow_3d=allow_3d,
            view=view,
            geometry=geometry,
            elev=22.0 if (str(geometry).strip().lower() == "spherical" and elev == 38.0) else elev,
            azim=-20.0 if (str(geometry).strip().lower() == "spherical" and azim == -52.0) else azim,
            zscale=zscale,
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel=zlabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            label=card_title or label,
            description=description,
            color=color,
            **figure_kwargs,
        )
        self.shading = _normalize_shading(shading)
        self.edgecolors = str(edgecolors) if edgecolors is not None else None
        self.linewidth = max(0.2, float(linewidth))
        self.alpha = max(0.05, min(1.0, float(alpha)))
        self.annotate: bool | str = annotate
        self.xticklabels = [str(lb) for lb in xticklabels] if xticklabels is not None else None
        self.yticklabels = [str(lb) for lb in yticklabels] if yticklabels is not None else None
        self.unit = str(unit)
        self.precision = int(precision) if precision is not None else None

        self._static_x: Any = None
        self._static_y: Any = None
        self._static_c: Any = None
        self._dyn_buf = DynamicSourceBuffer()
        if c is None and x is not None and y is not None:
            self._bind_inputs(x, y, c_or_x)
        else:
            self._bind_inputs(c_or_x, y, c)

    def _bind_inputs(self, c_or_x: Any, y: Any, c: Any) -> None:
        if callable(c_or_x):
            self._dyn_buf.bind_callable(c_or_x)
        elif isinstance(c_or_x, Iterator):
            self._dyn_buf.bind_iterator(c_or_x)
        elif c is not None:
            self._static_x = c_or_x
            self._static_y = y
            if callable(c):
                self._dyn_buf.bind_callable(c)
            elif isinstance(c, Iterator):
                self._dyn_buf.bind_iterator(c)
            else:
                self._static_c = c
        elif y is not None:
            raise ValueError(
                "Colormesh expects either `Colormesh(C)` or `Colormesh(X, Y, C)` (2 positional arguments are ambiguous)."
            )
        else:
            self._static_c = c_or_x

        # Validate eagerly at t=0
        self._compile_frame(t=0.0, step_index=0)

    @property
    def is_dynamic(self) -> bool:
        return self._dyn_buf.is_active

    def reset_cursor(self) -> None:
        self._dyn_buf.reset()

    def _resolve_raw_at(self, t: float, step_index: int | None) -> tuple[Any, Any, Any]:
        if not self._dyn_buf.is_active:
            return self._static_x, self._static_y, self._static_c
        raw = self._dyn_buf.evaluate(t, step_index)
        if (
            isinstance(raw, tuple)
            and len(raw) == 3
            and not isinstance(raw[0], (int, float))
        ):
            return raw[0], raw[1], raw[2]
        return self._static_x, self._static_y, raw

    def _compile_frame(self, t: float = 0.0, step_index: int | None = 0) -> dict[str, Any]:
        rx, ry, rc = self._resolve_raw_at(t, step_index)
        return _compile_mesh_payload(rx, ry, rc, self.shading, self.vmin, self.vmax)

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        fr = self._compile_frame(t=t, step_index=step_index)
        return {"id": self.id, "kind": "colormesh", **fr}

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any] | None = None,
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        fr0 = self._compile_frame(t=t, step_index=step_index)
        frames: list[dict[str, Any]] | None = None
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, int(round(bake_duration * fps)))
            frames = [
                self._compile_frame(t=i / fps, step_index=i)
                for i in range(n_frames)
            ]

        resolved = (
            resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
            if theme_dict is not None
            else None
        )
        return {
            **self.to_field2d_base_dict(theme_dict=theme_dict or {}, resolved_style=resolved),
            "kind": "colormesh",
            "color": None,
            "resolved_style": resolved,
            "edgecolors": self.edgecolors,
            "linewidth": self.linewidth,
            "alpha": self.alpha,
            "annotate": self.annotate,
            "xticklabels": self.xticklabels,
            "yticklabels": self.yticklabels,
            "unit": self.unit,
            "precision": self.precision,
            **fr0,
            "frames": frames,
        }


def colormesh(
    c_or_x: Any,
    y: Any = None,
    c: Any = None,
    *,
    x: Any = None,
    cmap: str = "viridis",
    vmin: float | None = None,
    vmax: float | None = None,
    shading: str = "auto",
    edgecolors: str | None = None,
    linewidth: float = 0.8,
    alpha: float = 1.0,
    annotate: bool | str = False,
    xticklabels: Sequence[str] | None = None,
    yticklabels: Sequence[str] | None = None,
    colorbar: bool = True,
    colorbar_label: str = "",
    unit: str = "",
    precision: int | None = None,
    view: str = "2d",
    geometry: str = "planar",
    allow_3d: bool = True,
    elev: float = 38.0,
    azim: float = -52.0,
    zscale: float = 1.0,
    xlabel: str = "",
    ylabel: str = "",
    zlabel: str = "Value",
    xlim: Sequence[float | None] | None = None,
    ylim: Sequence[float | None] | None = None,
    xmin: float | None = None,
    xmax: float | None = None,
    xstep: float | None = None,
    ymin: float | None = None,
    ymax: float | None = None,
    ystep: float | None = None,
    grid: bool = False,
    card_title: str = "",
    label: str = "",
    color: str | None = None,
    description: str = "",
    **figure_kwargs: Any,
) -> Colormesh:
    """Create a standalone 2D/3D `Colormesh` pseudocolor quad mesh."""
    return Colormesh(
        c_or_x,
        y,
        c,
        x=x,
        cmap=cmap,
        vmin=vmin,
        vmax=vmax,
        shading=shading,
        edgecolors=edgecolors,
        linewidth=linewidth,
        alpha=alpha,
        annotate=annotate,
        xticklabels=xticklabels,
        yticklabels=yticklabels,
        colorbar=colorbar,
        colorbar_label=colorbar_label,
        unit=unit,
        precision=precision,
        view=view,
        geometry=geometry,
        allow_3d=allow_3d,
        elev=elev,
        azim=azim,
        zscale=zscale,
        xlabel=xlabel,
        ylabel=ylabel,
        zlabel=zlabel,
        xlim=xlim,
        ylim=ylim,
        xmin=xmin,
        xmax=xmax,
        xstep=xstep,
        ymin=ymin,
        ymax=ymax,
        ystep=ystep,
        grid=grid,
        card_title=card_title,
        label=label,
        color=color,
        description=description,
        **figure_kwargs,
    )


# ---------------------------------------------------------------------------
# Headless Pillow, Vector SVG & Terminal TUI Renderers
# ---------------------------------------------------------------------------


def _iter_mesh_cells(
    cell: Mapping[str, Any],
) -> list[tuple[int, int, tuple[tuple[float, float], ...], float, tuple[float, float, float, float] | None]]:
    """Return list of `(row, col, quad_xy_4, avg_val, optional_4_corner_vals)` for visible cells."""
    mesh_type = str(cell.get("mesh_type", "rectilinear"))
    shading = str(cell.get("shading", "flat"))
    vals = cell.get("values") or []
    out: list[tuple[int, int, tuple[tuple[float, float], ...], float, tuple[float, float, float, float] | None]] = []

    if mesh_type == "rectilinear":
        xe = [float(v) for v in (cell.get("x_edges") or [])]
        ye = [float(v) for v in (cell.get("y_edges") or [])]
        ny = max(0, len(ye) - 1)
        nx = max(0, len(xe) - 1)
        for iy in range(ny):
            for ix in range(nx):
                quad = (
                    (xe[ix], ye[iy]),
                    (xe[ix + 1], ye[iy]),
                    (xe[ix + 1], ye[iy + 1]),
                    (xe[ix], ye[iy + 1]),
                )
                if shading == "gouraud":
                    if iy + 1 >= len(vals) or ix + 1 >= len(vals[iy]):
                        continue
                    c00, c10 = vals[iy][ix], vals[iy][ix + 1]
                    c11, c01 = vals[iy + 1][ix + 1], vals[iy + 1][ix]
                    if c00 is None or c10 is None or c11 is None or c01 is None:
                        continue
                    f4 = (float(c00), float(c10), float(c11), float(c01))
                    out.append((iy, ix, quad, 0.25 * sum(f4), f4))
                else:
                    if iy >= len(vals) or ix >= len(vals[iy]):
                        continue
                    v = vals[iy][ix]
                    if v is None:
                        continue
                    out.append((iy, ix, quad, float(v), None))
    else:
        xg = cell.get("x_grid") or []
        yg = cell.get("y_grid") or []
        ny = max(0, len(xg) - 1)
        nx = max(0, (len(xg[0]) - 1) if xg else 0)
        for iy in range(ny):
            for ix in range(nx):
                quad = (
                    (float(xg[iy][ix]), float(yg[iy][ix])),
                    (float(xg[iy][ix + 1]), float(yg[iy][ix + 1])),
                    (float(xg[iy + 1][ix + 1]), float(yg[iy + 1][ix + 1])),
                    (float(xg[iy + 1][ix]), float(yg[iy + 1][ix])),
                )
                if shading == "gouraud":
                    if iy + 1 >= len(vals) or ix + 1 >= len(vals[iy]):
                        continue
                    c00, c10 = vals[iy][ix], vals[iy][ix + 1]
                    c11, c01 = vals[iy + 1][ix + 1], vals[iy + 1][ix]
                    if c00 is None or c10 is None or c11 is None or c01 is None:
                        continue
                    f4 = (float(c00), float(c10), float(c11), float(c01))
                    out.append((iy, ix, quad, 0.25 * sum(f4), f4))
                else:
                    if iy >= len(vals) or ix >= len(vals[iy]):
                        continue
                    v = vals[iy][ix]
                    if v is None:
                        continue
                    out.append((iy, ix, quad, float(v), None))
    return out


def _bilinear_pt(
    q: Sequence[tuple[float, float]],
    u: float,
    v: float,
) -> tuple[float, float]:
    (x00, y00), (x10, y10), (x11, y11), (x01, y01) = q[0], q[1], q[2], q[3]
    mu, mv = 1.0 - u, 1.0 - v
    return (
        mu * mv * x00 + u * mv * x10 + u * v * x11 + mu * v * x01,
        mu * mv * y00 + u * mv * y10 + u * v * y11 + mu * v * y01,
    )


def _render_colormesh_pillow(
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
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = vmax - vmin if abs(vmax - vmin) > 1e-12 else 1.0
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))
    alpha = float(cell.get("alpha", 1.0))
    edge_col = cell.get("edgecolors")
    if edge_col == "auto":
        edge_col = "#0f172a" if cs["variant"] != "reverse" else str(cs["reverse_ink"])
    lw_px = max(1, int(round(float(cell.get("linewidth", 0.8)) * s)))
    annotate = cell.get("annotate", False)
    precision = cell.get("precision")
    mesh_cells = _iter_mesh_cells(cell)
    load_font = helpers["load_font"]

    def draw_2d(frame: Field2DPillowFrame) -> None:
        assert frame.pdraw is not None
        pdraw = frame.pdraw
        f_ann = load_font(max(8, int(round(9.5 * frame.fscale * frame.s))), bold=True, mono=True)
        for _iy, _ix, quad, avg_v, c4 in mesh_cells:
            pts = [(frame.to_local_x(qx), frame.to_local_y(qy)) for qx, qy in quad]
            if c4 is not None:
                # 3x3 bilinear sub-quad approximation for smooth Gouraud shading
                steps = 3
                for sj in range(steps):
                    v0, v1 = sj / steps, (sj + 1) / steps
                    vm = 0.5 * (v0 + v1)
                    for si in range(steps):
                        u0, u1 = si / steps, (si + 1) / steps
                        um = 0.5 * (u0 + u1)
                        val_m = (
                            (1.0 - um) * (1.0 - vm) * c4[0]
                            + um * (1.0 - vm) * c4[1]
                            + um * vm * c4[2]
                            + (1.0 - um) * vm * c4[3]
                        )
                        norm = max(0.0, min(1.0, (val_m - vmin) / v_span))
                        col_hex = sample_field_colormap_hex(norm, frame.cmap_name)
                        sub_q = [
                            _bilinear_pt(pts, u0, v0),
                            _bilinear_pt(pts, u1, v0),
                            _bilinear_pt(pts, u1, v1),
                            _bilinear_pt(pts, u0, v1),
                        ]
                        pdraw.polygon(sub_q, fill=frame.rgba(col_hex, alpha))
                if edge_col:
                    pdraw.line([*pts, pts[0]], fill=frame.rgba(str(edge_col), 0.78), width=lw_px)
            else:
                norm = max(0.0, min(1.0, (avg_v - vmin) / v_span))
                col_hex = sample_field_colormap_hex(norm, frame.cmap_name)
                pdraw.polygon(pts, fill=frame.rgba(col_hex, alpha))
                if edge_col:
                    pdraw.line([*pts, pts[0]], fill=frame.rgba(str(edge_col), 0.78), width=lw_px)

            if annotate:
                cx = sum(p[0] for p in pts) * 0.25
                cy = sum(p[1] for p in pts) * 0.25
                norm = max(0.0, min(1.0, (avg_v - vmin) / v_span))
                bg_hex = sample_field_colormap_hex(norm, frame.cmap_name)
                ink = "#090d16" if hex_luminance(bg_hex) > 0.52 else "#f8fafc"
                txt = _format_cell_annotation(avg_v, annotate, precision)
                pdraw.text((cx, cy), txt, fill=frame.rgba(ink, 0.95), font=f_ann, anchor="mm")

    def draw_3d(frame: Field2DPillowFrame) -> None:
        phi = math.radians(frame.azim + 90.0)
        sin_p, cos_p = math.sin(phi), math.cos(phi)
        x_span = max(1e-12, frame.x_max - frame.x_min)
        y_span = max(1e-12, frame.y_max - frame.y_min)
        ordered = []
        for _iy, _ix, quad, avg_v, _c4 in mesh_cells:
            us = [(qx - frame.x_min) / x_span - 0.5 for qx, _ in quad]
            vs = [(qy - frame.y_min) / y_span - 0.5 for _, qy in quad]
            cu, cv = sum(us) * 0.25, sum(vs) * 0.25
            depth = cu * sin_p + cv * cos_p
            ordered.append((depth, us, vs, avg_v))
        ordered.sort(key=lambda item: item[0], reverse=True)

        is_rect = str(cell.get("mesh_type", "rectilinear")) == "rectilinear"
        w_u = (3, 0) if sin_p >= 0.0 else (1, 2)
        w_v = (0, 1) if cos_p >= 0.0 else (2, 3)
        for _depth, us, vs, avg_v in ordered:
            norm = max(0.0, min(1.0, (avg_v - vmin) / v_span))
            rgb = sample_field_colormap_rgb(norm, frame.cmap_name)
            top_pts = [frame.proj(us[k], vs[k], norm) for k in range(4)]
            if is_rect:
                bot_pts = [frame.proj(us[k], vs[k], 0.0) for k in range(4)]
                for (a, b), shade_f in ((w_u, 0.72), (w_v, 0.56)):
                    wall = [bot_pts[a], bot_pts[b], top_pts[b], top_pts[a]]
                    frame.tdraw.polygon(
                        wall,
                        fill=frame.rgba(_shade_rgb(rgb, shade_f), alpha),
                        outline=frame.rgba("#090d16", 0.35),
                    )
            top_col = _shade_rgb(rgb, 1.04)
            out_col = frame.rgba(str(edge_col), 0.72) if edge_col else frame.rgba("#0f172a", 0.22)
            frame.tdraw.polygon(top_pts, fill=frame.rgba(top_col, alpha), outline=out_col)

    def draw_spherical(frame: Field2DPillowFrame, cx: float, cy: float, rad: float) -> None:
        if frame.pdraw is None:
            return
        x_span = max(1e-12, frame.x_max - frame.x_min)
        y_span = max(1e-12, frame.y_max - frame.y_min)
        facets: list[tuple[float, list[tuple[float, float]], float]] = []
        for _iy, _ix, quad, avg_v, _c4 in mesh_cells:
            p3 = [
                project_sphere_point((qx - frame.x_min) / x_span, (qy - frame.y_min) / y_span, cx, cy, rad, frame.elev, frame.azim)
                for qx, qy in quad
            ]
            zs = [pt[2] for pt in p3]
            if max(zs) <= 0.0 or min(zs) < -0.18:
                continue
            facets.append((sum(zs) * 0.25, [(pt[0], pt[1]) for pt in p3], avg_v))
        facets.sort(key=lambda it: it[0])
        for z_avg, pts, avg_v in facets:
            norm = max(0.0, min(1.0, (avg_v - vmin) / v_span))
            rgb = sample_field_colormap_rgb(norm, frame.cmap_name)
            shade = 0.52 + 0.48 * max(0.0, min(1.0, z_avg))
            col_hex = _shade_rgb(rgb, shade)
            col = frame.rgba(col_hex, alpha)
            out_col = frame.rgba(str(edge_col), 0.55) if edge_col else col
            frame.pdraw.polygon(pts, fill=col, outline=out_col)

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
        draw_2d=draw_2d,
        draw_3d=draw_3d,
        draw_spherical=draw_spherical,
    )


def _render_colormesh_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = vmax - vmin if abs(vmax - vmin) > 1e-12 else 1.0
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))
    alpha = float(cell.get("alpha", 1.0))
    edge_col = cell.get("edgecolors")
    if edge_col == "auto":
        edge_col = "#0f172a" if cs["variant"] != "reverse" else str(cs["reverse_ink"])
    lw = float(cell.get("linewidth", 0.8))
    annotate = cell.get("annotate", False)
    precision = cell.get("precision")
    mesh_cells = _iter_mesh_cells(cell)

    def draw_2d(frame: Field2DSvgFrame) -> list[str]:
        parts: list[str] = []
        for _iy, _ix, quad, avg_v, _c4 in mesh_cells:
            pts = [(frame.to_svg_x(qx), frame.to_svg_y(qy)) for qx, qy in quad]
            pts_s = " ".join(f"{px:.2f},{py:.2f}" for px, py in pts)
            norm = max(0.0, min(1.0, (avg_v - vmin) / v_span))
            col_hex = sample_field_colormap_hex(norm, frame.cmap_name)
            stroke_attr = (
                f'stroke="{html.escape(str(edge_col))}" stroke-opacity="0.78" stroke-width="{lw:.2f}"'
                if edge_col
                else f'stroke="{col_hex}" stroke-width="0.35"'
            )
            parts.append(
                f'  <polygon points="{pts_s}" fill="{col_hex}" fill-opacity="{alpha:.3f}" {stroke_attr} />'
            )
            if annotate:
                cx = sum(p[0] for p in pts) * 0.25
                cy = sum(p[1] for p in pts) * 0.25
                ink = "#090d16" if hex_luminance(col_hex) > 0.52 else "#f8fafc"
                txt = html.escape(_format_cell_annotation(avg_v, annotate, precision))
                parts.append(
                    f'  <text x="{cx:.1f}" y="{cy:.1f}" text-anchor="middle" dominant-baseline="central" '
                    f'fill="{ink}" font-family="ui-monospace, monospace" font-size="{9.2 * frame.fscale:.1f}" font-weight="700">{txt}</text>'
                )
        return parts

    def draw_3d(frame: Field2DSvgFrame) -> list[str]:
        parts: list[str] = []
        phi = math.radians(frame.azim + 90.0)
        sin_p, cos_p = math.sin(phi), math.cos(phi)
        x_span = max(1e-12, frame.x_max - frame.x_min)
        y_span = max(1e-12, frame.y_max - frame.y_min)
        ordered = []
        for _iy, _ix, quad, avg_v, _c4 in mesh_cells:
            us = [(qx - frame.x_min) / x_span - 0.5 for qx, _ in quad]
            vs = [(qy - frame.y_min) / y_span - 0.5 for _, qy in quad]
            depth = (sum(us) * 0.25) * sin_p + (sum(vs) * 0.25) * cos_p
            ordered.append((depth, us, vs, avg_v))
        ordered.sort(key=lambda item: item[0], reverse=True)

        is_rect = str(cell.get("mesh_type", "rectilinear")) == "rectilinear"
        w_u = (3, 0) if sin_p >= 0.0 else (1, 2)
        w_v = (0, 1) if cos_p >= 0.0 else (2, 3)
        for _depth, us, vs, avg_v in ordered:
            norm = max(0.0, min(1.0, (avg_v - vmin) / v_span))
            rgb = sample_field_colormap_rgb(norm, frame.cmap_name)
            top_pts = [frame.proj(us[k], vs[k], norm) for k in range(4)]
            if is_rect:
                bot_pts = [frame.proj(us[k], vs[k], 0.0) for k in range(4)]
                for (a, b), shade_f in ((w_u, 0.72), (w_v, 0.56)):
                    w_pts = " ".join(
                        f"{px:.2f},{py:.2f}"
                        for px, py in (bot_pts[a], bot_pts[b], top_pts[b], top_pts[a])
                    )
                    parts.append(
                        f'  <polygon points="{w_pts}" fill="{_shade_rgb(rgb, shade_f)}" '
                        f'fill-opacity="{alpha:.3f}" stroke="#090d16" stroke-opacity="0.35" stroke-width="0.6" />'
                    )
            pts_s = " ".join(f"{px:.2f},{py:.2f}" for px, py in top_pts)
            top_col = _shade_rgb(rgb, 1.04)
            parts.append(
                f'  <polygon points="{pts_s}" fill="{top_col}" fill-opacity="{alpha:.3f}" '
                f'stroke="{html.escape(str(edge_col or "#0f172a"))}" stroke-opacity="0.3" stroke-width="0.6" />'
            )
        return parts

    def draw_spherical(frame: Field2DSvgFrame, cx: float, cy: float, rad: float) -> list[str]:
        parts: list[str] = []
        x_span = max(1e-12, frame.x_max - frame.x_min)
        y_span = max(1e-12, frame.y_max - frame.y_min)
        facets: list[tuple[float, list[tuple[float, float]], float]] = []
        for _iy, _ix, quad, avg_v, _c4 in mesh_cells:
            p3 = [
                project_sphere_point((qx - frame.x_min) / x_span, (qy - frame.y_min) / y_span, cx, cy, rad, frame.elev, frame.azim)
                for qx, qy in quad
            ]
            zs = [pt[2] for pt in p3]
            if max(zs) <= 0.0 or min(zs) < -0.18:
                continue
            facets.append((sum(zs) * 0.25, [(pt[0], pt[1]) for pt in p3], avg_v))
        facets.sort(key=lambda it: it[0])
        for z_avg, pts, avg_v in facets:
            norm = max(0.0, min(1.0, (avg_v - vmin) / v_span))
            rgb = sample_field_colormap_rgb(norm, frame.cmap_name)
            shade = 0.52 + 0.48 * max(0.0, min(1.0, z_avg))
            col_hex = _shade_rgb(rgb, shade)
            pts_s = " ".join(f"{px:.1f},{py:.1f}" for px, py in pts)
            stroke_attr = (
                f'stroke="{html.escape(str(edge_col))}" stroke-opacity="0.55" stroke-width="{lw:.2f}"'
                if edge_col
                else f'stroke="{col_hex}" stroke-width="0.5"'
            )
            parts.append(f'  <polygon points="{pts_s}" fill="{col_hex}" fill-opacity="{alpha:.3f}" {stroke_attr} />')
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
        cbar_prefix="cm_cb",
        draw_2d=draw_2d,
        draw_3d=draw_3d,
        draw_spherical=draw_spherical,
    )


def _point_in_quad(px: float, py: float, q: Sequence[tuple[float, float]]) -> bool:
    pos = neg = 0
    for i in range(4):
        x1, y1 = q[i]
        x2, y2 = q[(i + 1) % 4]
        cross = (x2 - x1) * (py - y1) - (y2 - y1) * (px - x1)
        if cross > 1e-9:
            pos += 1
        elif cross < -1e-9:
            neg += 1
        if pos > 0 and neg > 0:
            return False
    return True


def _render_colormesh_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_min, x_max = float(xd[0]), float(xd[1])
    y_min, y_max = float(yd[0]), float(yd[1])
    mesh_type = str(cell.get("mesh_type", "rectilinear"))

    if mesh_type == "rectilinear":
        xe = [float(v) for v in (cell.get("x_edges") or [0.0, 1.0])]
        ye = [float(v) for v in (cell.get("y_edges") or [0.0, 1.0])]
        vals = cell.get("values") or []

        def sample_uv(xv: float, yv: float) -> float | None:
            ix = -1
            for j in range(len(xe) - 1):
                lo, hi = min(xe[j], xe[j + 1]), max(xe[j], xe[j + 1])
                if lo <= xv <= hi:
                    ix = j
                    break
            iy = -1
            for i in range(len(ye) - 1):
                lo, hi = min(ye[i], ye[i + 1]), max(ye[i], ye[i + 1])
                if lo <= yv <= hi:
                    iy = i
                    break
            if iy < 0 or ix < 0 or iy >= len(vals) or ix >= len(vals[iy]):
                return None
            v = vals[iy][ix]
            return float(v) if v is not None else None
    else:
        cells = _iter_mesh_cells(cell)
        bboxes = [
            (
                min(p[0] for p in q),
                max(p[0] for p in q),
                min(p[1] for p in q),
                max(p[1] for p in q),
                q,
                avg_v,
            )
            for _iy, _ix, q, avg_v, _c4 in cells
        ]

        def sample_uv(xv: float, yv: float) -> float | None:
            for bx0, bx1, by0, by1, q, avg_v in bboxes:
                if bx0 <= xv <= bx1 and by0 <= yv <= by1 and _point_in_quad(xv, yv, q):
                    return avg_v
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
        footer_prefix="colormesh ",
    )


register_chart_renderers(
    "colormesh",
    pillow=_render_colormesh_pillow,
    svg=_render_colormesh_svg,
    tui=_render_colormesh_tui,
)
