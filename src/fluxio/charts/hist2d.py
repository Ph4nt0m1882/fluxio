"""Level-3 2D Histogram (`Visual` -> `Field2D` -> `Hist2D`) with dual 2D-by-default orthographic heatmap
and interactive / declarative 3D extruded prism desynchronization (`allow_3d=True`, `view='2d' | '3d'`, `elev`, `azim`, `zscale`)."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Iterator, Mapping, Sequence
import math
from typing import Any

from PIL import ImageDraw

from ..theme import resolve_cell_style
from ._field2d_render import (
    Field2DPillowFrame,
    Field2DSvgFrame,
    ansi_rgb_bg as _ansi_bg,
    ansi_rgb_fg as _ansi_rgb_fg,
    render_field2d_halfblock_tui,
    render_field2d_pillow_scaffold,
    render_field2d_svg_scaffold,
)
from .base import register_chart_renderers
from .families import (
    Field2D,
    sample_field_colormap_hex,
    sample_field_colormap_rgb,
    shade_rgb_hex,
)


VALID_HIST2D_STATS = ("count", "density", "probability", "percent")


def _to_float_seq(raw: Any) -> list[float]:
    if raw is None:
        return []
    if hasattr(raw, "tolist"):
        raw = raw.tolist()
    return [float(v) for v in raw]


def _extract_xy_samples(
    x_or_pairs: Any,
    y: Any = None,
) -> tuple[list[float], list[float]]:
    if x_or_pairs is None:
        return ([], [])
    if y is None:
        if hasattr(x_or_pairs, "tolist"):
            x_or_pairs = x_or_pairs.tolist()
        if (
            isinstance(x_or_pairs, tuple)
            and len(x_or_pairs) == 2
            and isinstance(x_or_pairs[0], Sequence)
            and not isinstance(x_or_pairs[0], (str, bytes))
            and (len(x_or_pairs[0]) == 0 or isinstance(x_or_pairs[0][0], (int, float)))
        ):
            xs = _to_float_seq(x_or_pairs[0])
            ys = _to_float_seq(x_or_pairs[1])
        else:
            xs = []
            ys = []
            for item in x_or_pairs:
                xs.append(float(item[0]))
                ys.append(float(item[1]))
    else:
        xs = _to_float_seq(x_or_pairs)
        ys = _to_float_seq(y)

    if len(xs) != len(ys):
        raise ValueError(f"Hist2D requires equal-length x and y sequences (got {len(xs)} vs {len(ys)}).")
    return (xs, ys)


def _auto_bin_count(vals: Sequence[float], rule: str = "auto") -> int:
    n = len(vals)
    if n <= 1:
        return 10
    key = rule.strip().lower()
    if key == "sqrt":
        return max(4, min(48, int(math.ceil(math.sqrt(n)))))
    sturges = max(4, int(math.ceil(math.log2(n) + 1)))
    if key == "sturges":
        return min(48, sturges)
    s_vals = sorted(vals)
    lo, hi = s_vals[0], s_vals[-1]
    span = hi - lo
    if span <= 1e-12:
        return 10
    q25 = s_vals[int(0.25 * (n - 1))]
    q75 = s_vals[int(0.75 * (n - 1))]
    iqr = q75 - q25
    if iqr > 1e-12:
        h = 2.0 * iqr * (n ** (-1.0 / 3.0))
        fd = int(math.ceil(span / h)) if h > 1e-12 else sturges
    else:
        fd = sturges
    if key == "fd":
        return max(4, min(48, fd))
    return max(6, min(40, max(sturges, fd)))


def _resolve_1d_edges(
    spec: Any,
    vals: Sequence[float],
    explicit_range: tuple[float, float] | None,
) -> list[float]:
    if isinstance(spec, Sequence) and not isinstance(spec, (str, bytes)):
        edges = [float(v) for v in spec]
        if len(edges) < 2:
            raise ValueError("Explicit bin edges require at least 2 values.")
        for i in range(len(edges) - 1):
            if edges[i + 1] <= edges[i]:
                raise ValueError("Explicit bin edges must be strictly increasing.")
        return edges

    if isinstance(spec, str):
        nb = _auto_bin_count(vals, spec)
    elif isinstance(spec, (int, float)) and not isinstance(spec, bool):
        nb = max(1, int(spec))
    else:
        raise ValueError(f"Invalid bins specification: {spec!r}")

    if explicit_range is not None:
        lo, hi = float(explicit_range[0]), float(explicit_range[1])
        if lo > hi:
            lo, hi = hi, lo
    elif vals:
        lo, hi = min(vals), max(vals)
    else:
        lo, hi = 0.0, 1.0

    if abs(hi - lo) <= 1e-12:
        lo -= 0.5
        hi += 0.5

    step = (hi - lo) / nb
    return [round(lo + i * step, 9) for i in range(nb)] + [round(hi, 9)]


def compute_hist2d_grid(
    xs: Sequence[float],
    ys: Sequence[float],
    *,
    bins: Any = 20,
    range_xy: Sequence[Sequence[float]] | None = None,
    xlim: tuple[float, float] | None = None,
    ylim: tuple[float, float] | None = None,
    weights: Sequence[float] | None = None,
    stat: str = "count",
) -> tuple[list[float], list[float], list[list[float]], int]:
    """Bin `(xs, ys)` into `(x_edges, y_edges, grid_values[ny][nx], total_samples)`."""
    n_raw = min(len(xs), len(ys))
    ws_raw = _to_float_seq(weights) if weights is not None else None
    if ws_raw is not None and len(ws_raw) != n_raw:
        raise ValueError(f"weights length ({len(ws_raw)}) must match x/y length ({n_raw}).")

    fx_vals: list[float] = []
    fy_vals: list[float] = []
    fw_vals: list[float] = []
    for i in range(n_raw):
        xv, yv = xs[i], ys[i]
        wv = ws_raw[i] if ws_raw is not None else 1.0
        if math.isfinite(xv) and math.isfinite(yv) and math.isfinite(wv):
            fx_vals.append(xv)
            fy_vals.append(yv)
            fw_vals.append(wv)

    rx: tuple[float, float] | None = None
    ry: tuple[float, float] | None = None
    if range_xy is not None and len(range_xy) == 2:
        if range_xy[0] is not None:
            rx = (float(range_xy[0][0]), float(range_xy[0][1]))
        if range_xy[1] is not None:
            ry = (float(range_xy[1][0]), float(range_xy[1][1]))
    if rx is None and xlim is not None:
        rx = xlim
    if ry is None and ylim is not None:
        ry = ylim

    if (
        isinstance(bins, Sequence)
        and not isinstance(bins, (str, bytes))
        and len(bins) == 2
        and (
            isinstance(bins[0], (str, Sequence))
            or (
                isinstance(bins[0], (int, float))
                and isinstance(bins[1], (int, float, str, Sequence))
                and not isinstance(bins, list)
            )
            or (
                isinstance(bins, list)
                and len(bins) == 2
                and not all(isinstance(v, (int, float)) for v in bins)
            )
            or (
                isinstance(bins, list)
                and len(bins) == 2
                and all(isinstance(v, int) and not isinstance(v, bool) for v in bins)
            )
        )
    ):
        bx_spec, by_spec = bins[0], bins[1]
    else:
        bx_spec = by_spec = bins

    x_edges = _resolve_1d_edges(bx_spec, fx_vals, rx)
    y_edges = _resolve_1d_edges(by_spec, fy_vals, ry)
    nx = len(x_edges) - 1
    ny = len(y_edges) - 1

    grid: list[list[float]] = [[0.0] * nx for _ in range(ny)]
    x_lo, x_hi = x_edges[0], x_edges[-1]
    y_lo, y_hi = y_edges[0], y_edges[-1]
    total_w = 0.0
    in_bounds_n = 0

    for xv, yv, wv in zip(fx_vals, fy_vals, fw_vals):
        if xv < x_lo or xv > x_hi or yv < y_lo or yv > y_hi:
            continue
        ix = nx - 1 if xv == x_hi else bisect_right(x_edges, xv) - 1
        iy = ny - 1 if yv == y_hi else bisect_right(y_edges, yv) - 1
        if 0 <= ix < nx and 0 <= iy < ny:
            grid[iy][ix] += wv
            total_w += wv
            in_bounds_n += 1

    st = stat.strip().lower()
    if st != "count" and total_w > 0:
        for iy in range(ny):
            dy = max(1e-12, y_edges[iy + 1] - y_edges[iy])
            for ix in range(nx):
                dx = max(1e-12, x_edges[ix + 1] - x_edges[ix])
                raw_c = grid[iy][ix]
                if st == "density":
                    grid[iy][ix] = round(raw_c / (total_w * dx * dy), 8)
                elif st == "probability":
                    grid[iy][ix] = round(raw_c / total_w, 8)
                elif st == "percent":
                    grid[iy][ix] = round(100.0 * raw_c / total_w, 6)
    else:
        for iy in range(ny):
            for ix in range(nx):
                grid[iy][ix] = round(grid[iy][ix], 6)

    return (x_edges, y_edges, grid, in_bounds_n)


class Hist2D(Field2D):
    """2D rectangular density histogram (`Visual` -> `Field2D` -> `Hist2D`)
    with 2D top-down orthographic default and 3D extruded prism desynchronization."""

    def __init__(
        self,
        x: Any = None,
        y: Any = None,
        *,
        bins: Any = 20,
        range: Sequence[Sequence[float]] | None = None,
        weights: Sequence[float] | None = None,
        density: bool = False,
        stat: str = "count",
        cmin: float | None = None,
        cmax: float | None = None,
        show_empty: bool = False,
        gap: float = 0.0,
        cmap: str = "viridis",
        colorbar: bool = True,
        colorbar_label: str = "",
        vmin: float | None = None,
        vmax: float | None = None,
        allow_3d: bool = True,
        view: str = "2d",
        elev: float = 38.0,
        azim: float = -52.0,
        zscale: float = 1.0,
        unit: str = "",
        precision: int | None = None,
        alpha: float = 0.96,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = False,
        description: str = "",
        title: str = "",
        subtitle: str = "",
        theme: str = "dark",
        style: Mapping[str, Any] | None = None,
        size: tuple[int, int] = (840, 480),
        fps: int = 60,
        toolbar: bool | dict[str, bool] = True,
        row: int = 0,
        col: int = 0,
        row_span: int = 1,
        col_span: int = 1,
    ) -> None:
        eff_stat = "density" if density else str(stat).strip().lower()
        if eff_stat not in VALID_HIST2D_STATS:
            raise ValueError(f"Invalid Hist2D stat={stat!r}. Expected one of {VALID_HIST2D_STATS}.")

        super().__init__(
            cmap=cmap,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            vmin=vmin,
            vmax=vmax,
            allow_3d=allow_3d,
            view=view,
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
            label=card_title,
            description=description,
            color=None,
            title=title,
            subtitle=subtitle,
            theme=theme,
            style=style,
            size=size,
            fps=fps,
            toolbar=toolbar,
            row=row,
            col=col,
            row_span=row_span,
            col_span=col_span,
        )

        self.bins = bins
        self.range = range
        self.weights = _to_float_seq(weights) if weights is not None else None
        self.stat = eff_stat
        self.cmin = float(cmin) if cmin is not None else None
        self.cmax = float(cmax) if cmax is not None else None
        self.show_empty = bool(show_empty)
        self.gap = max(0.0, min(0.38, float(gap)))
        self.unit = str(unit)
        self.precision = precision
        self.alpha = max(0.05, min(1.0, float(alpha)))

        self._fn_source: Callable[[float], Any] | None = None
        self._iter_source: Iterator[Any] | None = None
        self._xs: list[float] = []
        self._ys: list[float] = []
        self._last_step_evaluated: int | None = None

        if callable(x) and y is None:
            self._fn_source = x
        elif isinstance(x, Iterator) and y is None:
            self._iter_source = x
        elif x is not None:
            self._xs, self._ys = _extract_xy_samples(x, y)

    @property
    def is_dynamic(self) -> bool:
        return self._fn_source is not None or self._iter_source is not None

    def set_data(self, x: Any, y: Any = None, *, weights: Sequence[float] | None = None) -> Hist2D:
        """Replace `(x, y)` samples in-place."""
        self._xs, self._ys = _extract_xy_samples(x, y)
        if weights is not None:
            self.weights = _to_float_seq(weights)
        self._fn_source = None
        self._iter_source = None
        return self

    def _evaluate_xy(self, t: float = 0.0, step_index: int | None = None) -> tuple[list[float], list[float]]:
        if self._fn_source is not None:
            raw = self._fn_source(t)
            return _extract_xy_samples(raw, None)
        if self._iter_source is not None:
            if step_index is None or step_index != self._last_step_evaluated:
                self._last_step_evaluated = step_index
                try:
                    nxt = next(self._iter_source)
                    self._xs, self._ys = _extract_xy_samples(nxt, None)
                except StopIteration:
                    pass
            return (self._xs, self._ys)
        return (self._xs, self._ys)

    def _compile_frame(self, t: float = 0.0, step_index: int | None = None) -> dict[str, Any]:
        xs, ys = self._evaluate_xy(t=t, step_index=step_index)
        xe, ye, grid, n_samp = compute_hist2d_grid(
            xs,
            ys,
            bins=self.bins,
            range_xy=self.range,
            xlim=self.xlim,
            ylim=self.ylim,
            weights=self.weights if not self.is_dynamic else None,
            stat=self.stat,
        )
        return {
            "x_edges": xe,
            "y_edges": ye,
            "grid_values": grid,
            "total_samples": n_samp,
        }

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        fr = self._compile_frame(t=t, step_index=step_index)
        return {
            "id": self.id,
            "kind": "hist2d",
            **fr,
        }

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any] | None = None,
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 60,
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

        default_z = (
            "Density"
            if self.stat == "density"
            else (
                "Percent (%)"
                if self.stat == "percent"
                else ("Probability" if self.stat == "probability" else "Count")
            )
        )
        return {
            **self.to_field2d_base_dict(theme_dict=theme_dict or {}, resolved_style=resolved),
            "kind": "hist2d",
            "color": None,
            "resolved_style": resolved,
            "cmin": self.cmin,
            "cmax": self.cmax,
            "show_empty": self.show_empty,
            "gap": self.gap,
            "stat": self.stat,
            "unit": self.unit,
            "precision": self.precision,
            "alpha": self.alpha,
            "zlabel": self.zlabel or default_z,
            **fr0,
            "frames": frames,
        }


def hist2d(
    x: Any = None,
    y: Any = None,
    *,
    bins: Any = 20,
    range: Sequence[Sequence[float]] | None = None,
    weights: Sequence[float] | None = None,
    density: bool = False,
    stat: str = "count",
    cmin: float | None = None,
    cmax: float | None = None,
    show_empty: bool = False,
    gap: float = 0.0,
    cmap: str = "viridis",
    colorbar: bool = True,
    colorbar_label: str = "",
    vmin: float | None = None,
    vmax: float | None = None,
    allow_3d: bool = True,
    view: str = "2d",
    elev: float = 38.0,
    azim: float = -52.0,
    zscale: float = 1.0,
    unit: str = "",
    precision: int | None = None,
    alpha: float = 0.96,
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    zlabel: str = "",
    xlim: Sequence[float | None] | None = None,
    ylim: Sequence[float | None] | None = None,
    xmin: float | None = None,
    xmax: float | None = None,
    xstep: float | None = None,
    ymin: float | None = None,
    ymax: float | None = None,
    ystep: float | None = None,
    grid: bool = False,
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    style: Mapping[str, Any] | None = None,
    size: tuple[int, int] = (840, 480),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
) -> Hist2D:
    """Functional alias creating a standalone `Hist2D` chart."""
    return Hist2D(
        x,
        y,
        bins=bins,
        range=range,
        weights=weights,
        density=density,
        stat=stat,
        cmin=cmin,
        cmax=cmax,
        show_empty=show_empty,
        gap=gap,
        cmap=cmap,
        colorbar=colorbar,
        colorbar_label=colorbar_label,
        vmin=vmin,
        vmax=vmax,
        allow_3d=allow_3d,
        view=view,
        elev=elev,
        azim=azim,
        zscale=zscale,
        unit=unit,
        precision=precision,
        alpha=alpha,
        card_title=card_title,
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
        description=description,
        title=title,
        subtitle=subtitle,
        theme=theme,
        style=style,
        size=size,
        fps=fps,
        toolbar=toolbar,
    )


# --- Headless 2D & 3D Renderers (Pillow, Vector SVG & ANSI TrueColor Terminal) ---


def _resolve_hist2d_vrange(cell: Mapping[str, Any]) -> tuple[float, float]:
    grid = cell.get("grid_values") or []
    cmin = cell.get("cmin")
    cmax = cell.get("cmax")
    vals: list[float] = []
    for row in grid:
        for v in row:
            fv = float(v)
            if cmin is not None and fv < float(cmin):
                continue
            if cmax is not None and fv > float(cmax):
                continue
            vals.append(fv)
    v0 = float(cell["vmin"]) if cell.get("vmin") is not None else 0.0
    v1 = float(cell["vmax"]) if cell.get("vmax") is not None else (max(vals) if vals else 1.0)
    if v1 <= v0:
        v1 = v0 + 1.0
    return (v0, v1)


def _bin_visible(
    val: float,
    cmin: float | None,
    cmax: float | None,
    show_empty: bool,
) -> bool:
    if cmin is not None and val < cmin:
        return False
    if cmax is not None and val > cmax:
        return False
    if not show_empty and val <= 0.0:
        return False
    return True


def _render_hist2d_pillow(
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
    x_edges = [float(v) for v in (cell.get("x_edges") or [0.0, 1.0])]
    y_edges = [float(v) for v in (cell.get("y_edges") or [0.0, 1.0])]
    grid_vals = cell.get("grid_values") or [[0.0]]
    vmin, vmax = _resolve_hist2d_vrange(cell)
    cmin = float(cell["cmin"]) if cell.get("cmin") is not None else None
    cmax = float(cell["cmax"]) if cell.get("cmax") is not None else None
    show_empty = bool(cell.get("show_empty", False))
    gap_f = float(cell.get("gap", 0.0))
    alpha = float(cell.get("alpha", 0.96))
    nx = max(1, len(x_edges) - 1)
    ny = max(1, len(y_edges) - 1)
    v_span = vmax - vmin if abs(vmax - vmin) > 1e-12 else 1.0

    def draw_2d(frame: Field2DPillowFrame) -> None:
        assert frame.pdraw is not None
        pdraw = frame.pdraw
        for iy in range(ny):
            if iy >= len(grid_vals):
                break
            py1 = frame.to_local_y(y_edges[iy])
            py0 = frame.to_local_y(y_edges[iy + 1])
            gh = (py1 - py0) * gap_f * 0.5
            for ix in range(nx):
                if ix >= len(grid_vals[iy]):
                    break
                val = float(grid_vals[iy][ix])
                if not _bin_visible(val, cmin, cmax, show_empty):
                    continue
                px0 = frame.to_local_x(x_edges[ix])
                px1 = frame.to_local_x(x_edges[ix + 1])
                gw = (px1 - px0) * gap_f * 0.5
                col_hex = sample_field_colormap_hex((val - vmin) / v_span, frame.cmap_name)
                pdraw.rectangle(
                    [px0 + gw, py0 + gh, max(px0 + gw + 0.8, px1 - gw), max(py0 + gh + 0.8, py1 - gh)],
                    fill=frame.rgba(col_hex, alpha),
                )
        if cell.get("grid"):
            g_col = frame.rgba(frame.ink_hex, 0.18)
            for xt in frame.x_ticks:
                px = frame.to_local_x(xt)
                pdraw.line([(px, 0.0), (px, frame.ax_h)], fill=g_col, width=max(1, int(round(s))))
            for yt in frame.y_ticks:
                py = frame.to_local_y(yt)
                pdraw.line([(0.0, py), (frame.ax_w, py)], fill=g_col, width=max(1, int(round(s))))

    def draw_3d(frame: Field2DPillowFrame) -> None:
        phi = math.radians(frame.azim + 90.0)
        sin_p, cos_p = math.sin(phi), math.cos(phi)
        ix_order = range(nx - 1, -1, -1) if sin_p >= 0 else range(nx)
        iy_order = range(ny - 1, -1, -1) if cos_p >= 0 else range(ny)
        x_span = frame.x_max - frame.x_min or 1.0
        y_span = frame.y_max - frame.y_min or 1.0
        eff_gap = max(gap_f, 0.06)
        rim_col = frame.rgba("#090d16", 0.55)
        for iy in iy_order:
            if iy >= len(grid_vals):
                continue
            v0_r = (y_edges[iy] - frame.y_min) / y_span - 0.5
            v1_r = (y_edges[iy + 1] - frame.y_min) / y_span - 0.5
            dv = (v1_r - v0_r) * eff_gap * 0.5
            v0, v1 = v0_r + dv, v1_r - dv
            for ix in ix_order:
                if ix >= len(grid_vals[iy]):
                    continue
                val = float(grid_vals[iy][ix])
                if not _bin_visible(val, cmin, cmax, show_empty):
                    continue
                u0_r = (x_edges[ix] - frame.x_min) / x_span - 0.5
                u1_r = (x_edges[ix + 1] - frame.x_min) / x_span - 0.5
                du = (u1_r - u0_r) * eff_gap * 0.5
                u0, u1 = u0_r + du, u1_r - du
                hn = max(0.0, min(1.0, (val - vmin) / v_span))
                rgb_top = sample_field_colormap_rgb((val - vmin) / v_span, frame.cmap_name)
                col_top = frame.rgba(shade_rgb_hex(rgb_top, 1.0), alpha)
                col_u = frame.rgba(shade_rgb_hex(rgb_top, 0.76), alpha)
                col_v = frame.rgba(shade_rgb_hex(rgb_top, 0.54), alpha)

                if hn > 1e-4:
                    uf = u0 if sin_p >= 0 else u1
                    wall_u = [frame.proj(uf, v0, 0.0), frame.proj(uf, v1, 0.0), frame.proj(uf, v1, hn), frame.proj(uf, v0, hn)]
                    tdraw.polygon(wall_u, fill=col_u, outline=rim_col)
                    vf = v0 if cos_p >= 0 else v1
                    wall_v = [frame.proj(u0, vf, 0.0), frame.proj(u1, vf, 0.0), frame.proj(u1, vf, hn), frame.proj(u0, vf, hn)]
                    tdraw.polygon(wall_v, fill=col_v, outline=rim_col)

                top_quad = [frame.proj(u0, v0, hn), frame.proj(u1, v0, hn), frame.proj(u1, v1, hn), frame.proj(u0, v1, hn)]
                tdraw.polygon(top_quad, fill=col_top, outline=rim_col)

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
        draw_2d=draw_2d,
        draw_3d=draw_3d,
        draw_3d_xy_grid=True,
    )


def _render_hist2d_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    x_edges = [float(v) for v in (cell.get("x_edges") or [0.0, 1.0])]
    y_edges = [float(v) for v in (cell.get("y_edges") or [0.0, 1.0])]
    grid_vals = cell.get("grid_values") or [[0.0]]
    vmin, vmax = _resolve_hist2d_vrange(cell)
    cmin = float(cell["cmin"]) if cell.get("cmin") is not None else None
    cmax = float(cell["cmax"]) if cell.get("cmax") is not None else None
    show_empty = bool(cell.get("show_empty", False))
    gap_f = float(cell.get("gap", 0.0))
    alpha = float(cell.get("alpha", 0.96))
    nx = max(1, len(x_edges) - 1)
    ny = max(1, len(y_edges) - 1)
    v_span = vmax - vmin if abs(vmax - vmin) > 1e-12 else 1.0

    def draw_2d(frame: Field2DSvgFrame) -> list[str]:
        out: list[str] = []
        for iy in range(ny):
            if iy >= len(grid_vals):
                break
            py1 = frame.to_svg_y(y_edges[iy])
            py0 = frame.to_svg_y(y_edges[iy + 1])
            gh = (py1 - py0) * gap_f * 0.5
            for ix in range(nx):
                if ix >= len(grid_vals[iy]):
                    break
                val = float(grid_vals[iy][ix])
                if not _bin_visible(val, cmin, cmax, show_empty):
                    continue
                px0 = frame.to_svg_x(x_edges[ix])
                px1 = frame.to_svg_x(x_edges[ix + 1])
                gw = (px1 - px0) * gap_f * 0.5
                col_hex = sample_field_colormap_hex((val - vmin) / v_span, frame.cmap_name)
                out.append(
                    f'  <rect x="{px0 + gw:.2f}" y="{py0 + gh:.2f}" '
                    f'width="{max(0.6, px1 - px0 - gw * 2):.2f}" height="{max(0.6, py1 - py0 - gh * 2):.2f}" '
                    f'fill="{col_hex}" fill-opacity="{alpha:.2f}" />'
                )
        return out

    def draw_3d(frame: Field2DSvgFrame) -> list[str]:
        out: list[str] = []
        phi = math.radians(frame.azim + 90.0)
        sin_p, cos_p = math.sin(phi), math.cos(phi)
        ix_order = range(nx - 1, -1, -1) if sin_p >= 0 else range(nx)
        iy_order = range(ny - 1, -1, -1) if cos_p >= 0 else range(ny)
        x_span = frame.x_max - frame.x_min or 1.0
        y_span = frame.y_max - frame.y_min or 1.0
        eff_gap = max(gap_f, 0.06)

        for iy in iy_order:
            if iy >= len(grid_vals):
                continue
            v0_r = (y_edges[iy] - frame.y_min) / y_span - 0.5
            v1_r = (y_edges[iy + 1] - frame.y_min) / y_span - 0.5
            dv = (v1_r - v0_r) * eff_gap * 0.5
            v0, v1 = v0_r + dv, v1_r - dv
            for ix in ix_order:
                if ix >= len(grid_vals[iy]):
                    continue
                val = float(grid_vals[iy][ix])
                if not _bin_visible(val, cmin, cmax, show_empty):
                    continue
                u0_r = (x_edges[ix] - frame.x_min) / x_span - 0.5
                u1_r = (x_edges[ix + 1] - frame.x_min) / x_span - 0.5
                du = (u1_r - u0_r) * eff_gap * 0.5
                u0, u1 = u0_r + du, u1_r - du
                hn = max(0.0, min(1.0, (val - vmin) / v_span))
                rgb_top = sample_field_colormap_rgb((val - vmin) / v_span, frame.cmap_name)
                c_top = shade_rgb_hex(rgb_top, 1.0)
                c_u = shade_rgb_hex(rgb_top, 0.76)
                c_v = shade_rgb_hex(rgb_top, 0.54)
                if hn > 1e-4:
                    uf = u0 if sin_p >= 0 else u1
                    wu = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in (frame.proj(uf, v0, 0.0), frame.proj(uf, v1, 0.0), frame.proj(uf, v1, hn), frame.proj(uf, v0, hn)))
                    out.append(f'  <polygon points="{wu}" fill="{c_u}" fill-opacity="{alpha:.2f}" stroke="#090d16" stroke-opacity="0.5" stroke-width="0.6" />')
                    vf = v0 if cos_p >= 0 else v1
                    wv = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in (frame.proj(u0, vf, 0.0), frame.proj(u1, vf, 0.0), frame.proj(u1, vf, hn), frame.proj(u0, vf, hn)))
                    out.append(f'  <polygon points="{wv}" fill="{c_v}" fill-opacity="{alpha:.2f}" stroke="#090d16" stroke-opacity="0.5" stroke-width="0.6" />')
                tq = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in (frame.proj(u0, v0, hn), frame.proj(u1, v0, hn), frame.proj(u1, v1, hn), frame.proj(u0, v1, hn)))
                out.append(f'  <polygon points="{tq}" fill="{c_top}" fill-opacity="{alpha:.2f}" stroke="#090d16" stroke-opacity="0.5" stroke-width="0.6" />')
        return out

    return render_field2d_svg_scaffold(
        cell,
        cs,
        rx,
        ry,
        rw,
        rh,
        vmin=vmin,
        vmax=vmax,
        cbar_prefix="cb",
        draw_2d=draw_2d,
        draw_3d=draw_3d,
        draw_3d_xy_grid=True,
    )


def _render_hist2d_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    x_edges = [float(v) for v in (cell.get("x_edges") or [0.0, 1.0])]
    y_edges = [float(v) for v in (cell.get("y_edges") or [0.0, 1.0])]
    grid_vals = cell.get("grid_values") or [[0.0]]
    vmin, vmax = _resolve_hist2d_vrange(cell)
    cmin = float(cell["cmin"]) if cell.get("cmin") is not None else None
    cmax = float(cell["cmax"]) if cell.get("cmax") is not None else None
    show_empty = bool(cell.get("show_empty", False))
    nx = max(1, len(x_edges) - 1)
    ny = max(1, len(y_edges) - 1)

    def sample_uv(xv: float, yv: float) -> float | None:
        ix = max(0, min(nx - 1, bisect_right(x_edges, xv) - 1))
        iy = max(0, min(ny - 1, bisect_right(y_edges, yv) - 1))
        if iy >= len(grid_vals) or ix >= len(grid_vals[iy]):
            return None
        val = float(grid_vals[iy][ix])
        return val if _bin_visible(val, cmin, cmax, show_empty) else None

    return render_field2d_halfblock_tui(
        cell,
        inner_w,
        inner_h,
        helpers,
        x_min=x_edges[0],
        x_max=x_edges[-1],
        y_min=y_edges[0],
        y_max=y_edges[-1],
        vmin=vmin,
        vmax=vmax,
        sample_uv=sample_uv,
    )


register_chart_renderers(
    "hist2d",
    pillow=_render_hist2d_pillow,
    svg=_render_hist2d_svg,
    tui=_render_hist2d_tui,
)
