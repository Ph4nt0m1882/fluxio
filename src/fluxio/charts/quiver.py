"""Level-3 `Quiver(Field2D)` visualization: 2D vector fields with magnitude coloring & Unicode TUI."""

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
    ansi_rgb_fg,
    project_sphere_point,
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

_VALID_PIVOTS = frozenset({"tail", "mid", "tip"})
_TUI_ARROWS = ("→", "↗", "↑", "↖", "←", "↙", "↓", "↘")


def _to_finite_float(v: Any) -> float | None:
    if v is None or isinstance(v, bool):
        return None
    if isinstance(v, complex):
        return float(v.real) if math.isfinite(v.real) else None
    try:
        f = float(v)
        return f if math.isfinite(f) else None
    except (TypeError, ValueError):
        return None


def _extract_2d_or_1d(arr: Any) -> tuple[bool, list[Any]]:
    """Return `(is_2d, data)` from `fx.Matrix`, NumPy ndarray, or Python sequence."""
    if hasattr(arr, "_flat") and hasattr(arr, "nrows") and hasattr(arr, "ncols"):
        nr = int(arr.nrows)
        nc = int(arr.ncols)
        flat = arr._flat
        return True, [list(flat[r * nc : (r + 1) * nc]) for r in range(nr)]
    if hasattr(arr, "tolist") and callable(arr.tolist):
        arr = arr.tolist()
    if isinstance(arr, Sequence) and not isinstance(arr, (str, bytes)):
        if len(arr) == 0:
            return False, []
        first = arr[0]
        if isinstance(first, Sequence) and not isinstance(first, (str, bytes)):
            return True, [list(r) for r in arr]
        return False, list(arr)
    raise ValueError(f"Expected a 1D/2D sequence, NumPy array, or fx.Matrix, got {type(arr).__name__}.")


def _normalize_quiver_input(
    u_raw: Any,
    v_raw: Any,
    x_raw: Any = None,
    y_raw: Any = None,
    c_raw: Any = None,
    stride: int = 1,
) -> dict[str, Any]:
    """Normalize 2D grid `(u, v [, x, y, c])` or 1D scattered `(x, y, u, v [, c])` into arrow tuples."""
    u_is2d, u_data = _extract_2d_or_1d(u_raw)
    v_is2d, v_data = _extract_2d_or_1d(v_raw)
    if u_is2d != v_is2d:
        raise ValueError("Quiver `u` and `v` must have the same dimensionality (both 1D or both 2D).")

    step = max(1, int(stride))
    arrows: list[list[float]] = []
    xs_all: list[float] = []
    ys_all: list[float] = []
    c_vals: list[float] = []
    max_mag = 0.0

    if u_is2d:
        nrows = len(u_data)
        ncols = len(u_data[0]) if nrows > 0 else 0
        if nrows == 0 or ncols == 0:
            raise ValueError("Quiver 2D fields `u` and `v` cannot be empty.")
        if len(v_data) != nrows or any(len(r) != ncols for r in u_data) or any(len(r) != ncols for r in v_data):
            raise ValueError("Quiver 2D fields `u` and `v` must have identical rectangular shapes.")

        if x_raw is not None:
            x_is2d, x_data = _extract_2d_or_1d(x_raw)
            if x_is2d:
                if len(x_data) != nrows or len(x_data[0]) != ncols:
                    raise ValueError("2D `x` grid must match `u`/`v` shape.")
                x_grid = [[float(val) for val in row] for row in x_data]
            else:
                if len(x_data) != ncols:
                    raise ValueError(f"1D `x` length ({len(x_data)}) must match `u` ncols ({ncols}).")
                x_row = [float(val) for val in x_data]
                x_grid = [x_row for _ in range(nrows)]
        else:
            x_row = [float(j) for j in range(ncols)]
            x_grid = [x_row for _ in range(nrows)]

        if y_raw is not None:
            y_is2d, y_data = _extract_2d_or_1d(y_raw)
            if y_is2d:
                if len(y_data) != nrows or len(y_data[0]) != ncols:
                    raise ValueError("2D `y` grid must match `u`/`v` shape.")
                y_grid = [[float(val) for val in row] for row in y_data]
            else:
                if len(y_data) != nrows:
                    raise ValueError(f"1D `y` length ({len(y_data)}) must match `u` nrows ({nrows}).")
                y_grid = [[float(y_data[i])] * ncols for i in range(nrows)]
        else:
            y_grid = [[float(i)] * ncols for i in range(nrows)]

        c_grid: list[list[Any]] | None = None
        if c_raw is not None:
            c_is2d, c_data = _extract_2d_or_1d(c_raw)
            if not c_is2d or len(c_data) != nrows or len(c_data[0]) != ncols:
                raise ValueError("Quiver scalar field `c` must match `u`/`v` 2D shape.")
            c_grid = c_data

        for i in range(0, nrows, step):
            for j in range(0, ncols, step):
                uv = _to_finite_float(u_data[i][j])
                vv = _to_finite_float(v_data[i][j])
                if uv is None or vv is None:
                    continue
                xv = x_grid[i][j]
                yv = y_grid[i][j]
                mag = math.hypot(uv, vv)
                cv = _to_finite_float(c_grid[i][j]) if c_grid is not None else mag
                if cv is None:
                    cv = mag
                if mag > max_mag:
                    max_mag = mag
                arrows.append([round(xv, 5), round(yv, 5), round(uv, 5), round(vv, 5), round(mag, 5), round(cv, 5)])
                xs_all.append(xv)
                ys_all.append(yv)
                c_vals.append(cv)

        # Characteristic grid spacing
        eff_cols = max(1, (ncols + step - 1) // step)
        eff_rows = max(1, (nrows + step - 1) // step)
        x_min_raw = min(xs_all) if xs_all else 0.0
        x_max_raw = max(xs_all) if xs_all else 1.0
        y_min_raw = min(ys_all) if ys_all else 0.0
        y_max_raw = max(ys_all) if ys_all else 1.0
        dx = (x_max_raw - x_min_raw) / max(1, eff_cols - 1) if eff_cols > 1 else 1.0
        dy = (y_max_raw - y_min_raw) / max(1, eff_rows - 1) if eff_rows > 1 else 1.0
    else:
        n = len(u_data)
        if n == 0 or len(v_data) != n:
            raise ValueError("Quiver 1D `u` and `v` must be non-empty and have the same length.")
        if x_raw is None or y_raw is None:
            raise ValueError("1D scattered Quiver requires `x` and `y` coordinates.")
        _, x_data = _extract_2d_or_1d(x_raw)
        _, y_data = _extract_2d_or_1d(y_raw)
        if len(x_data) != n or len(y_data) != n:
            raise ValueError("Quiver 1D `x`, `y`, `u`, `v` must all have the same length.")
        c_list: list[Any] | None = None
        if c_raw is not None:
            _, c_list = _extract_2d_or_1d(c_raw)
            if len(c_list) != n:
                raise ValueError("Quiver 1D `c` must match `u`/`v` length.")

        for idx in range(0, n, step):
            xv = _to_finite_float(x_data[idx])
            yv = _to_finite_float(y_data[idx])
            uv = _to_finite_float(u_data[idx])
            vv = _to_finite_float(v_data[idx])
            if xv is None or yv is None or uv is None or vv is None:
                continue
            mag = math.hypot(uv, vv)
            cv = _to_finite_float(c_list[idx]) if c_list is not None else mag
            if cv is None:
                cv = mag
            if mag > max_mag:
                max_mag = mag
            arrows.append([round(xv, 5), round(yv, 5), round(uv, 5), round(vv, 5), round(mag, 5), round(cv, 5)])
            xs_all.append(xv)
            ys_all.append(yv)
            c_vals.append(cv)

        x_min_raw = min(xs_all) if xs_all else 0.0
        x_max_raw = max(xs_all) if xs_all else 1.0
        y_min_raw = min(ys_all) if ys_all else 0.0
        y_max_raw = max(ys_all) if ys_all else 1.0
        k_est = max(2.0, math.sqrt(max(1, len(arrows))))
        dx = max(1e-6, (x_max_raw - x_min_raw) / k_est) if x_max_raw > x_min_raw else 1.0
        dy = max(1e-6, (y_max_raw - y_min_raw) / k_est) if y_max_raw > y_min_raw else 1.0

    if not arrows:
        raise ValueError("Quiver contains no finite vectors to render.")

    # Pad domain slightly so edge arrowheads never clip against the axis spine
    pad_x = 0.55 * dx
    pad_y = 0.55 * dy
    x_dom = [round(x_min_raw - pad_x, 5), round(x_max_raw + pad_x, 5)]
    y_dom = [round(y_min_raw - pad_y, 5), round(y_max_raw + pad_y, 5)]
    c_min = min(c_vals) if c_vals else 0.0
    c_max = max(c_vals) if c_vals else 1.0
    if c_max <= c_min:
        c_max = c_min + 1.0

    return {
        "arrows": arrows,
        "x_domain": x_dom,
        "y_domain": y_dom,
        "cell_dx": round(max(1e-6, dx), 6),
        "cell_dy": round(max(1e-6, dy), 6),
        "max_mag": round(max(1e-9, max_mag), 6),
        "vmin": round(c_min, 6),
        "vmax": round(c_max, 6),
    }


def _compute_arrow_geometry_px(
    px: float,
    py: float,
    u: float,
    v: float,
    mag: float,
    max_mag: float,
    spacing_px: float,
    scale: float,
    normalize: bool,
    pivot: str,
) -> tuple[float, float, float, float, tuple[float, float], tuple[float, float]] | None:
    """Compute `(x0, y0, x1, y1, head_left, head_right)` in pixel coordinates (y downward)."""
    if mag < 1e-12:
        return None
    ux = u / mag
    uy = -v / mag  # screen y increases downward
    if normalize:
        length = max(4.0, 0.72 * spacing_px * scale)
    else:
        ratio = min(1.0, mag / max(1e-9, max_mag))
        length = max(1.8, 0.86 * spacing_px * scale * ratio)

    if pivot == "tail":
        x0, y0 = px, py
        x1, y1 = px + ux * length, py + uy * length
    elif pivot == "tip":
        x1, y1 = px, py
        x0, y0 = px - ux * length, py - uy * length
    else:  # "mid"
        half = 0.5 * length
        x0, y0 = px - ux * half, py - uy * half
        x1, y1 = px + ux * half, py + uy * half

    head_len = max(1.8, min(length * 0.34, 0.26 * spacing_px * scale))
    head_w = head_len * 0.38
    bx = x1 - ux * head_len
    by = y1 - uy * head_len
    # Perpendicular vector (-uy, ux)
    hl = (bx - uy * head_w, by + ux * head_w)
    hr = (bx + uy * head_w, by - ux * head_w)
    return (x0, y0, x1, y1, hl, hr)


class Quiver(Field2D):
    """2D vector field visualization (`fx.Quiver` / `fx.quiver()`).

    Accepts `(u, v)` 2D `fx.Matrix` / lists / NumPy arrays with optional 1D `x`, `y`,
    or 1D scattered `(x, y, u, v)`, plus dynamic `lambda t:` / generator sources.
    """

    def __init__(
        self,
        u_or_x: Any,
        v_or_y: Any = None,
        u: Any = None,
        v: Any = None,
        *,
        x: Any = None,
        y: Any = None,
        c: Any = None,
        cmap: str = "viridis",
        color: str | None = None,
        normalize: bool = False,
        pivot: str = "mid",
        scale: float = 1.0,
        stride: int = 1,
        linewidth: float = 1.6,
        alpha: float = 0.94,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool | None = None,
        colorbar_label: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: tuple[float, float] | None = None,
        ylim: tuple[float, float] | None = None,
        geometry: str = "planar",
        elev: float = 22.0,
        azim: float = -20.0,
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
        if v_or_y is None and u is None and v is None and getattr(u_or_x, "kind", None) == "tex":
            vfs = getattr(u_or_x, "vector_fields", {})
            mats = getattr(u_or_x, "matrices", {})
            x0, x1 = (float(xlim[0]), float(xlim[1])) if (xlim and len(xlim) >= 2) else (-3.0, 3.0)
            y0, y1 = (float(ylim[0]), float(ylim[1])) if (ylim and len(ylim) >= 2) else (-3.0, 3.0)
            ng = 13
            xs_g = [x0 + (x1 - x0) * i / (ng - 1) for i in range(ng)]
            ys_g = [y0 + (y1 - y0) * j / (ng - 1) for j in range(ng)]
            if vfs:
                _, (_, _, _, _, vf_cb) = next(iter(vfs.items()))
                ug = [[float(vf_cb(xv, yv)[0]) for xv in xs_g] for yv in ys_g]
                vg = [[float(vf_cb(xv, yv)[1]) for xv in xs_g] for yv in ys_g]
            elif mats:
                _, m = next(iter(mats.items()))
                a, b = (m[0][0], m[0][1]) if len(m) >= 2 and len(m[0]) >= 2 else (1.0, 0.0)
                c_m, d_m = (m[1][0], m[1][1]) if len(m) >= 2 and len(m[1]) >= 2 else (0.0, 1.0)
                ug = [[a * xv + b * yv for xv in xs_g] for yv in ys_g]
                vg = [[c_m * xv + d_m * yv for xv in xs_g] for yv in ys_g]
            else:
                raise ValueError("Cannot build a Quiver from a Tex visual without a vector field or 2x2 matrix definition.")
            u_or_x = ug
            v_or_y = vg
            x = xs_g
            y = ys_g
        piv = str(pivot).strip().lower()
        if piv not in _VALID_PIVOTS:
            raise ValueError(f"Quiver `pivot` must be one of {sorted(_VALID_PIVOTS)}, got {pivot!r}.")

        use_cmap = color is None
        eff_cbar = use_cmap if colorbar is None else bool(colorbar)

        super().__init__(
            title=title or card_title,
            theme=theme,
            size=size,
            fps=fps,
            allow_3d=(str(geometry).strip().lower() == "spherical"),
            view="3d" if str(geometry).strip().lower() == "spherical" else "2d",
            geometry=geometry,
            elev=elev,
            azim=azim,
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

        self.use_cmap = use_cmap
        self.arrow_color = color
        self.normalize = bool(normalize)
        self.pivot = piv
        self.scale = max(0.2, float(scale))
        self.stride = max(1, int(stride))
        self.linewidth = max(0.6, float(linewidth))
        self.alpha = max(0.1, min(1.0, float(alpha)))
        self.vmin = float(vmin) if vmin is not None else None
        self.vmax = float(vmax) if vmax is not None else None
        self._x_arg = x
        self._y_arg = y
        self._c_arg = c

        self._source = DynamicSourceBuffer()
        self._static_args: tuple[Any, Any, Any, Any, Any] | None = None

        if callable(u_or_x):
            self._source.bind_callable(u_or_x)
        elif isinstance(u_or_x, Iterator):
            self._source.bind_iterator(u_or_x)
        else:
            if u is not None and v is not None:
                # 4-arg form: quiver(x, y, u, v)
                self._static_args = (u, v, u_or_x, v_or_y, c)
            elif v_or_y is not None:
                # 2-arg form: quiver(u, v, x=..., y=...)
                self._static_args = (u_or_x, v_or_y, x, y, c)
            else:
                raise ValueError("Quiver requires `(u, v)` or `(x, y, u, v)` or a dynamic callable/generator.")
            _normalize_quiver_input(
                self._static_args[0],
                self._static_args[1],
                x_raw=self._static_args[2],
                y_raw=self._static_args[3],
                c_raw=self._static_args[4],
                stride=self.stride,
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
                u_in, v_in = raw
                x_in, y_in, c_in = self._x_arg, self._y_arg, self._c_arg
            elif isinstance(raw, tuple) and len(raw) == 3:
                u_in, v_in, c_in = raw
                x_in, y_in = self._x_arg, self._y_arg
            elif isinstance(raw, tuple) and len(raw) == 4:
                x_in, y_in, u_in, v_in = raw
                c_in = self._c_arg
            else:
                raise ValueError(
                    "Dynamic Quiver source must return `(u, v)`, `(u, v, c)`, or `(x, y, u, v)`."
                )
        else:
            assert self._static_args is not None
            u_in, v_in, x_in, y_in, c_in = self._static_args

        fr = _normalize_quiver_input(u_in, v_in, x_raw=x_in, y_raw=y_in, c_raw=c_in, stride=self.stride)
        if self.vmin is not None:
            fr["vmin"] = self.vmin
        if self.vmax is not None:
            fr["vmax"] = self.vmax
        if fr["vmax"] <= fr["vmin"]:
            fr["vmax"] = fr["vmin"] + 1.0
        return fr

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
                "kind": "quiver",
                "resolved_style": resolved,
                "view": "3d" if self.geometry == "spherical" else "2d",
                "use_cmap": self.use_cmap,
                "arrow_color": self.arrow_color,
                "normalize": self.normalize,
                "pivot": self.pivot,
                "scale": self.scale,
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
        return {"id": self.id, "kind": "quiver", **fr}


def quiver(
    u_or_x: Any,
    v_or_y: Any = None,
    u: Any = None,
    v: Any = None,
    v_3d: Any = None,
    w_3d: Any = None,
    *,
    x: Any = None,
    y: Any = None,
    z: Any = None,
    w: Any = None,
    c: Any = None,
    cmap: str = "viridis",
    color: str | None = None,
    normalize: bool = False,
    pivot: str = "mid",
    scale: float = 1.0,
    stride: int = 1,
    linewidth: float = 1.6,
    alpha: float = 0.94,
    vmin: float | None = None,
    vmax: float | None = None,
    colorbar: bool | None = None,
    colorbar_label: str = "",
    xlabel: str = "",
    ylabel: str = "",
    zlabel: str = "Z",
    xlim: tuple[float, float] | None = None,
    ylim: tuple[float, float] | None = None,
    zlim: tuple[float, float] | None = None,
    geometry: str = "planar",
    elev: float = 22.0,
    azim: float = -20.0,
    projection: str = "persp",
    show_grid: bool = True,
    card_title: str = "",
    card_subtitle: str = "",
    title: str = "",
    theme: str = "dark",
    size: tuple[int, int] = (720, 440),
    fps: int = 20,
    no_bg: bool = False,
    frameless: bool = False,
) -> Any:
    """Create a 2D `Quiver` or auto-detect 3D `Quiver3D` when `(x, y, z, u, v, w)` or 3D `(U, V, W)` is passed."""
    is_3d_6arg = v_3d is not None and w_3d is not None
    is_3d_3arg = u is not None and v is None and v_3d is None and w_3d is None
    is_3d_kw = z is not None or w is not None
    if is_3d_6arg or is_3d_3arg or is_3d_kw:
        from .quiver3d import Quiver3D

        eff_piv = "tail" if pivot == "mid" else pivot
        eff_elev = 24.0 if elev == 22.0 else elev
        eff_azim = -56.0 if azim == -20.0 else azim
        if is_3d_6arg:
            return Quiver3D(
                u_or_x, v_or_y, u, v, v_3d, w_3d,
                c=c, cmap=cmap, color=color, normalize=normalize, pivot=eff_piv,
                scale=scale, linewidth=linewidth, alpha=alpha, vmin=vmin, vmax=vmax,
                colorbar=colorbar, colorbar_label=colorbar_label,
                xlabel=xlabel or "X", ylabel=ylabel or "Y", zlabel=zlabel,
                xlim=xlim, ylim=ylim, zlim=zlim, elev=eff_elev, azim=eff_azim,
                projection=projection, show_grid=show_grid, card_title=card_title,
                description=card_subtitle, title=title, size=size, theme=theme,
            )
        if is_3d_kw and x is not None and y is not None and z is not None and w is not None:
            return Quiver3D(
                x, y, z, u_or_x, v_or_y, w,
                c=c, cmap=cmap, color=color, normalize=normalize, pivot=eff_piv,
                scale=scale, linewidth=linewidth, alpha=alpha, vmin=vmin, vmax=vmax,
                colorbar=colorbar, colorbar_label=colorbar_label,
                xlabel=xlabel or "X", ylabel=ylabel or "Y", zlabel=zlabel,
                xlim=xlim, ylim=ylim, zlim=zlim, elev=eff_elev, azim=eff_azim,
                projection=projection, show_grid=show_grid, card_title=card_title,
                description=card_subtitle, title=title, size=size, theme=theme,
            )
        return Quiver3D(
            u_or_x, v_or_y, u,
            c=c, cmap=cmap, color=color, normalize=normalize, pivot=eff_piv,
            scale=scale, linewidth=linewidth, alpha=alpha, vmin=vmin, vmax=vmax,
            colorbar=colorbar, colorbar_label=colorbar_label,
            xlabel=xlabel or "X", ylabel=ylabel or "Y", zlabel=zlabel,
            xlim=xlim, ylim=ylim, zlim=zlim, elev=eff_elev, azim=eff_azim,
            projection=projection, show_grid=show_grid, card_title=card_title,
            description=card_subtitle, title=title, size=size, theme=theme,
        )

    return Quiver(
        u_or_x,
        v_or_y,
        u,
        v,
        x=x,
        y=y,
        c=c,
        cmap=cmap,
        color=color,
        normalize=normalize,
        pivot=pivot,
        scale=scale,
        stride=stride,
        linewidth=linewidth,
        alpha=alpha,
        vmin=vmin,
        vmax=vmax,
        colorbar=colorbar,
        colorbar_label=colorbar_label,
        xlabel=xlabel,
        ylabel=ylabel,
        xlim=xlim,
        ylim=ylim,
        geometry=geometry,
        elev=elev,
        azim=azim,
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


def _render_quiver_pillow(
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
    arrows = cell.get("arrows") or []
    use_cmap = bool(cell.get("use_cmap", True))
    arrow_col = str(cell.get("arrow_color") or cs.get("accent", "#38bdf8"))
    normalize = bool(cell.get("normalize", False))
    pivot = str(cell.get("pivot", "mid"))
    scale = float(cell.get("scale", 1.0))
    lw = max(1, int(round(float(cell.get("linewidth", 1.6)) * s)))
    alpha = max(0.1, min(1.0, float(cell.get("alpha", 0.94))))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    max_mag = float(cell.get("max_mag", 1.0))
    cell_dx = float(cell.get("cell_dx", 1.0))
    cell_dy = float(cell.get("cell_dy", 1.0))
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))

    def _draw_2d(fr: Field2DPillowFrame) -> None:
        if fr.pdraw is None:
            return
        x_span = max(1e-12, fr.x_max - fr.x_min)
        y_span = max(1e-12, fr.y_max - fr.y_min)
        dx_px = (cell_dx / x_span) * (fr.ax_w * s)
        dy_px = (cell_dy / y_span) * (fr.ax_h * s)
        spacing_px = max(8.0 * s, min(dx_px, dy_px))

        for arr in arrows:
            ax, ay, u, v, mag, cv = (
                float(arr[0]),
                float(arr[1]),
                float(arr[2]),
                float(arr[3]),
                float(arr[4]),
                float(arr[5]),
            )
            px = fr.to_local_x(ax)
            py = fr.to_local_y(ay)
            geom = _compute_arrow_geometry_px(
                px, py, u, v, mag, max_mag, spacing_px, scale, normalize, pivot
            )
            if geom is None:
                continue
            x0, y0, x1, y1, hl, hr = geom
            if use_cmap:
                norm = max(0.0, min(1.0, (cv - vmin) / v_span))
                col_hex = sample_field_colormap_hex(norm, fr.cmap_name)
            else:
                col_hex = arrow_col
            col = fr.rgba(col_hex, alpha)
            # Shorten shaft slightly so it meets the base of the arrowhead cleanly
            bx = 0.5 * (hl[0] + hr[0])
            by = 0.5 * (hl[1] + hr[1])
            fr.pdraw.line([(x0, y0), (bx, by)], fill=col, width=lw)
            fr.pdraw.polygon([(x1, y1), hl, hr], fill=col)

    def _draw_spherical(fr: Field2DPillowFrame, cx: float, cy: float, rad: float) -> None:
        if fr.pdraw is None:
            return
        x_span = max(1e-12, fr.x_max - fr.x_min)
        y_span = max(1e-12, fr.y_max - fr.y_min)
        spacing_px = max(20.0 * s, min((cell_dx / x_span) * 1.45 * math.pi * rad, (cell_dy / y_span) * 1.45 * math.pi * rad))
        eps = 0.012

        for arr in arrows:
            ax, ay, u, v, mag, cv = (
                float(arr[0]),
                float(arr[1]),
                float(arr[2]),
                float(arr[3]),
                float(arr[4]),
                float(arr[5]),
            )
            if mag < 1e-12:
                continue
            un = (ax - fr.x_min) / x_span
            vn = (ay - fr.y_min) / y_span
            if vn < 0.03 or vn > 0.97:
                continue
            px, py, zc = project_sphere_point(un, vn, cx, cy, rad, fr.elev, fr.azim)
            if zc <= 0.08:
                continue
            px2, py2, _ = project_sphere_point(
                un + eps * (u / mag),
                vn + eps * (v / mag),
                cx,
                cy,
                rad,
                fr.elev,
                fr.azim,
            )
            su = px2 - px
            sv = -(py2 - py)
            sm = math.hypot(su, sv)
            if sm < 1e-9:
                continue
            geom = _compute_arrow_geometry_px(
                px,
                py,
                (su / sm) * mag,
                (sv / sm) * mag,
                mag,
                max_mag,
                spacing_px * (0.55 + 0.45 * zc),
                scale,
                normalize,
                pivot,
            )
            if geom is None:
                continue
            x0, y0, x1, y1, hl, hr = geom
            col_hex = sample_field_colormap_hex(max(0.0, min(1.0, (cv - vmin) / v_span)), fr.cmap_name) if use_cmap else arrow_col
            col = fr.rgba(col_hex, alpha)
            bx, by = 0.5 * (hl[0] + hr[0]), 0.5 * (hl[1] + hr[1])
            fr.pdraw.line([(x0, y0), (bx, by)], fill=col, width=lw)
            fr.pdraw.polygon([(x1, y1), hl, hr], fill=col)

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
        draw_spherical=_draw_spherical,
    )


def _render_quiver_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    arrows = cell.get("arrows") or []
    use_cmap = bool(cell.get("use_cmap", True))
    arrow_col = str(cell.get("arrow_color") or cs.get("accent", "#38bdf8"))
    normalize = bool(cell.get("normalize", False))
    pivot = str(cell.get("pivot", "mid"))
    scale = float(cell.get("scale", 1.0))
    lw = float(cell.get("linewidth", 1.6))
    alpha = max(0.1, min(1.0, float(cell.get("alpha", 0.94))))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    max_mag = float(cell.get("max_mag", 1.0))
    cell_dx = float(cell.get("cell_dx", 1.0))
    cell_dy = float(cell.get("cell_dy", 1.0))
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_dom = (float(xd[0]), float(xd[1]))
    y_dom = (float(yd[0]), float(yd[1]))

    def _draw_2d(fr: Field2DSvgFrame) -> list[str]:
        parts: list[str] = []
        x_span = max(1e-12, fr.x_max - fr.x_min)
        y_span = max(1e-12, fr.y_max - fr.y_min)
        dx_px = (cell_dx / x_span) * fr.ax_w
        dy_px = (cell_dy / y_span) * fr.ax_h
        spacing_px = max(8.0, min(dx_px, dy_px))

        for arr in arrows:
            ax, ay, u, v, mag, cv = (
                float(arr[0]),
                float(arr[1]),
                float(arr[2]),
                float(arr[3]),
                float(arr[4]),
                float(arr[5]),
            )
            px = fr.to_svg_x(ax)
            py = fr.to_svg_y(ay)
            geom = _compute_arrow_geometry_px(
                px, py, u, v, mag, max_mag, spacing_px, scale, normalize, pivot
            )
            if geom is None:
                continue
            x0, y0, x1, y1, hl, hr = geom
            if use_cmap:
                norm = max(0.0, min(1.0, (cv - vmin) / v_span))
                col_hex = sample_field_colormap_hex(norm, fr.cmap_name)
            else:
                col_hex = html.escape(arrow_col)
            bx = 0.5 * (hl[0] + hr[0])
            by = 0.5 * (hl[1] + hr[1])
            parts.append(
                f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{bx:.1f}" y2="{by:.1f}" '
                f'stroke="{col_hex}" stroke-width="{lw:.2f}" stroke-opacity="{alpha:.2f}" stroke-linecap="round"/>'
            )
            pts = f"{x1:.1f},{y1:.1f} {hl[0]:.1f},{hl[1]:.1f} {hr[0]:.1f},{hr[1]:.1f}"
            parts.append(
                f'<polygon points="{pts}" fill="{col_hex}" fill-opacity="{alpha:.2f}"/>'
            )
        return parts

    def _draw_spherical(fr: Field2DSvgFrame, cx: float, cy: float, rad: float) -> list[str]:
        parts: list[str] = []
        x_span = max(1e-12, fr.x_max - fr.x_min)
        y_span = max(1e-12, fr.y_max - fr.y_min)
        spacing_px = max(20.0, min((cell_dx / x_span) * 1.45 * math.pi * rad, (cell_dy / y_span) * 1.45 * math.pi * rad))
        eps = 0.012

        for arr in arrows:
            ax, ay, u, v, mag, cv = (
                float(arr[0]),
                float(arr[1]),
                float(arr[2]),
                float(arr[3]),
                float(arr[4]),
                float(arr[5]),
            )
            if mag < 1e-12:
                continue
            un = (ax - fr.x_min) / x_span
            vn = (ay - fr.y_min) / y_span
            if vn < 0.03 or vn > 0.97:
                continue
            px, py, zc = project_sphere_point(un, vn, cx, cy, rad, fr.elev, fr.azim)
            if zc <= 0.08:
                continue
            px2, py2, _ = project_sphere_point(
                un + eps * (u / mag),
                vn + eps * (v / mag),
                cx,
                cy,
                rad,
                fr.elev,
                fr.azim,
            )
            su = px2 - px
            sv = -(py2 - py)
            sm = math.hypot(su, sv)
            if sm < 1e-9:
                continue
            geom = _compute_arrow_geometry_px(
                px,
                py,
                (su / sm) * mag,
                (sv / sm) * mag,
                mag,
                max_mag,
                spacing_px * (0.55 + 0.45 * zc),
                scale,
                normalize,
                pivot,
            )
            if geom is None:
                continue
            x0, y0, x1, y1, hl, hr = geom
            col_hex = sample_field_colormap_hex(max(0.0, min(1.0, (cv - vmin) / v_span)), fr.cmap_name) if use_cmap else html.escape(arrow_col)
            bx, by = 0.5 * (hl[0] + hr[0]), 0.5 * (hl[1] + hr[1])
            parts.append(
                f'<line x1="{x0:.1f}" y1="{y0:.1f}" x2="{bx:.1f}" y2="{by:.1f}" '
                f'stroke="{col_hex}" stroke-width="{lw:.2f}" stroke-opacity="{alpha:.2f}" stroke-linecap="round"/>'
            )
            pts = f"{x1:.1f},{y1:.1f} {hl[0]:.1f},{hl[1]:.1f} {hr[0]:.1f},{hr[1]:.1f}"
            parts.append(f'<polygon points="{pts}" fill="{col_hex}" fill-opacity="{alpha:.2f}"/>')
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
        cbar_prefix="quiver",
        draw_2d=_draw_2d,
        draw_3d=lambda _fr: [],
        draw_spherical=_draw_spherical,
    )


def _render_quiver_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(helpers.get("ansi", False))
    reset = "\x1b[0m" if ansi else ""
    arrows = cell.get("arrows") or []
    use_cmap = bool(cell.get("use_cmap", True))
    cmap_name = str(cell.get("cmap", "viridis"))
    arrow_col = str(cell.get("arrow_color") or "#38bdf8")
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    v_span = max(1e-12, vmax - vmin)
    xd = cell.get("x_domain") or [0.0, 1.0]
    yd = cell.get("y_domain") or [0.0, 1.0]
    x_min, x_max = float(xd[0]), float(xd[1])
    y_min, y_max = float(yd[0]), float(yd[1])
    x_span = max(1e-12, x_max - x_min)
    y_span = max(1e-12, y_max - y_min)

    title = str(cell.get("label") or "Quiver")
    lines: list[str] = [title[:inner_w]]
    grid_h = max(4, min(inner_h - 2, 12))
    grid_w = max(8, inner_w)

    # Bin arrows into character cells (keep largest magnitude per cell)
    best: dict[tuple[int, int], tuple[float, float, float, float]] = {}
    for arr in arrows:
        ax, ay, u, v, mag, cv = (
            float(arr[0]),
            float(arr[1]),
            float(arr[2]),
            float(arr[3]),
            float(arr[4]),
            float(arr[5]),
        )
        if mag < 1e-12:
            continue
        col_i = max(0, min(grid_w - 1, int(round(((ax - x_min) / x_span) * (grid_w - 1)))))
        row_i = max(0, min(grid_h - 1, int(round((1.0 - (ay - y_min) / y_span) * (grid_h - 1)))))
        prev = best.get((row_i, col_i))
        if prev is None or mag > prev[2]:
            best[(row_i, col_i)] = (u, v, mag, cv)

    for r in range(grid_h):
        row_chars: list[str] = []
        for c_idx in range(grid_w):
            item = best.get((r, c_idx))
            if item is None:
                row_chars.append(" ")
            else:
                u, v, _mag, cv = item
                ang = math.atan2(v, u)  # [-pi, pi]
                octant = int(round(ang / (math.pi / 4.0))) % 8
                glyph = _TUI_ARROWS[octant]
                if ansi:
                    if use_cmap:
                        norm = max(0.0, min(1.0, (cv - vmin) / v_span))
                        rr, gg, bb = sample_field_colormap_rgb(norm, cmap_name)
                    else:
                        rr, gg, bb = hex_to_rgb(arrow_col)
                    row_chars.append(f"{ansi_rgb_fg(rr, gg, bb)}{glyph}{reset}")
                else:
                    row_chars.append(glyph)
        lines.append("".join(row_chars))

    footer = f"quiver {len(arrows)} vecs | [{format_tick_number(vmin)}..{format_tick_number(vmax)}]"
    lines.append(footer[:inner_w])
    return lines


register_chart_renderers(
    "quiver",
    pillow=_render_quiver_pillow,
    svg=_render_quiver_svg,
    tui=_render_quiver_tui,
)
