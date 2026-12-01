"""Level-3 2D Histogram (`Visual` -> `Field2D` -> `Hist2D`) with dual 2D-by-default orthographic heatmap
and interactive / declarative 3D extruded prism desynchronization (`allow_3d=True`, `view='2d' | '3d'`, `elev`, `azim`, `zscale`)."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Iterator, Mapping, Sequence
import html
import math
from typing import Any

from PIL import Image, ImageDraw

from ..theme import MONOSPACE_STACK, hex_to_rgb, resolve_cell_style
from .base import register_chart_renderers
from .braille import _ansi_fg
from .families import (
    Field2D,
    compute_axis_ticks,
    format_tick_number,
    project_field_point_3d,
    sample_field_colormap_hex,
    sample_field_colormap_rgb,
    shade_rgb_hex,
)
from .plot import _truncate_text_pillow

VALID_HIST2D_STATS = ("count", "density", "probability", "percent")


def _ansi_rgb_fg(r: int, g: int, b: int) -> str:
    return f"\x1b[38;2;{r};{g};{b}m"


def _ansi_bg(r: int, g: int, b: int) -> str:
    return f"\x1b[48;2;{r};{g};{b}m"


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

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": "hist2d",
            "label": self.label,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "color": None,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": resolved,
            "cmap": self.cmap,
            "colorbar": self.colorbar,
            "colorbar_label": self.colorbar_label,
            "vmin": self.vmin,
            "vmax": self.vmax,
            "cmin": self.cmin,
            "cmax": self.cmax,
            "show_empty": self.show_empty,
            "gap": self.gap,
            "stat": self.stat,
            "unit": self.unit,
            "precision": self.precision,
            "alpha": self.alpha,
            "allow_3d": self.allow_3d,
            "view": self.view,
            "elev": self.elev,
            "azim": self.azim,
            "zscale": self.zscale,
            "xlabel": self.xlabel,
            "ylabel": self.ylabel,
            "zlabel": self.zlabel or (
                "Density" if self.stat == "density"
                else ("Percent (%)" if self.stat == "percent" else ("Probability" if self.stat == "probability" else "Count"))
            ),
            "xlim": [self.xmin, self.xmax] if (self.xmin is not None and self.xmax is not None) else None,
            "ylim": [self.ymin, self.ymax] if (self.ymin is not None and self.ymax is not None) else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "xstep": self.xstep,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "ystep": self.ystep,
            "grid": self.grid,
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
    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    variant = cs["variant"]
    is_rev = variant == "reverse"
    is_mono = variant == "text"
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    label = str(cell.get("label", "")).strip()
    is_dyn = bool(cell.get("dynamic"))
    has_header = bool(label) or is_dyn
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()
    zlabel = str(cell.get("zlabel", "")).strip()
    cmap_name = str(cell.get("cmap", "viridis"))
    show_cbar = bool(cell.get("colorbar", True))
    view_mode = str(cell.get("view", "2d")).lower()
    is_3d = bool(cell.get("allow_3d", True)) and view_mode == "3d"
    elev = float(cell.get("elev", 38.0)) if is_3d else 90.0
    azim = float(cell.get("azim", -52.0)) if is_3d else -90.0
    zscale = float(cell.get("zscale", 1.0))

    ink_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = cs["reverse_ink"] if is_rev else cs["text"]
    txt_op = float(cs["text_opacity"])

    f_hdr = load_font(int(round(14.0 * fscale * s)), bold=True, mono=is_mono)
    f_tick = load_font(int(round(10.5 * fscale * s)), bold=False, mono=is_mono)
    f_axis = load_font(int(round(11.5 * fscale * s)), bold=True, mono=is_mono)

    pad_x = 20.0 * s
    top_pad = (38.0 if has_header else 16.0) * fscale * s
    bot_pad = ((40.0 if xlabel else 26.0) if not is_3d else 24.0) * fscale * s

    if label:
        fit = _truncate_text_pillow(tdraw, label, f_hdr, cw - pad_x * 2.0)
        tdraw.text((pad_x, 13.0 * fscale * s), fit, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    x_edges = [float(v) for v in (cell.get("x_edges") or [0.0, 1.0])]
    y_edges = [float(v) for v in (cell.get("y_edges") or [0.0, 1.0])]
    grid_vals = cell.get("grid_values") or [[0.0]]
    vmin, vmax = _resolve_hist2d_vrange(cell)
    cmin = float(cell["cmin"]) if cell.get("cmin") is not None else None
    cmax = float(cell["cmax"]) if cell.get("cmax") is not None else None
    show_empty = bool(cell.get("show_empty", False))
    gap_f = float(cell.get("gap", 0.0))
    alpha = float(cell.get("alpha", 0.96))

    x_min = float(cell["xmin"]) if cell.get("xmin") is not None else x_edges[0]
    x_max = float(cell["xmax"]) if cell.get("xmax") is not None else x_edges[-1]
    y_min = float(cell["ymin"]) if cell.get("ymin") is not None else y_edges[0]
    y_max = float(cell["ymax"]) if cell.get("ymax") is not None else y_edges[-1]
    if x_max <= x_min:
        x_max = x_min + 1.0
    if y_max <= y_min:
        y_max = y_min + 1.0

    eps_x = (x_max - x_min) * 1e-6
    eps_y = (y_max - y_min) * 1e-6
    eps_z = (vmax - vmin) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x_min, x_max, 5, step=cell.get("xstep")) if x_min - eps_x <= t <= x_max + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y_min, y_max, 5, step=cell.get("ystep")) if y_min - eps_y <= t <= y_max + eps_y]
    z_ticks = [t for t in compute_axis_ticks(vmin, vmax, 4) if vmin - eps_z <= t <= vmax + eps_z]
    if not z_ticks or (vmax - z_ticks[-1]) > 0.22 * (vmax - vmin):
        z_ticks.append(round(vmax, 4))

    max_yt_w = max((tdraw.textlength(format_tick_number(t), font=f_tick) for t in y_ticks), default=18.0 * s)
    max_zt_w = max((tdraw.textlength(format_tick_number(t), font=f_tick) for t in z_ticks), default=18.0 * s)
    left_pad = (max_yt_w + (34.0 if ylabel else 18.0) * fscale * s) if not is_3d else 24.0 * fscale * s
    cbar_reserve = (22.0 * fscale * s + max_zt_w + 18.0 * s) if show_cbar else 16.0 * s

    ax_x = left_pad
    ax_y = top_pad
    ax_w = max(40.0 * s, cw - left_pad - cbar_reserve)
    ax_h = max(40.0 * s, ch - top_pad - bot_pad)

    nx = max(1, len(x_edges) - 1)
    ny = max(1, len(y_edges) - 1)

    if not is_3d:
        # Subtle 2D plot floor
        tdraw.rectangle(
            [ax_x, ax_y, ax_x + ax_w, ax_y + ax_h],
            fill=rgba("#090d16" if not is_rev else cs["reverse_ink"], 0.34 if not is_rev else 0.08),
        )
        for iy in range(ny):
            if iy >= len(grid_vals):
                break
            y0, y1 = y_edges[iy], y_edges[iy + 1]
            py1 = ax_y + ax_h - ((y0 - y_min) / (y_max - y_min)) * ax_h
            py0 = ax_y + ax_h - ((y1 - y_min) / (y_max - y_min)) * ax_h
            gh = (py1 - py0) * gap_f * 0.5
            for ix in range(nx):
                if ix >= len(grid_vals[iy]):
                    break
                val = float(grid_vals[iy][ix])
                if not _bin_visible(val, cmin, cmax, show_empty):
                    continue
                x0, x1 = x_edges[ix], x_edges[ix + 1]
                px0 = ax_x + ((x0 - x_min) / (x_max - x_min)) * ax_w
                px1 = ax_x + ((x1 - x_min) / (x_max - x_min)) * ax_w
                gw = (px1 - px0) * gap_f * 0.5
                t_col = (val - vmin) / (vmax - vmin)
                col_hex = sample_field_colormap_hex(t_col, cmap_name)
                tdraw.rectangle(
                    [px0 + gw, py0 + gh, max(px0 + gw + 0.8, px1 - gw), max(py0 + gh + 0.8, py1 - gh)],
                    fill=rgba(col_hex, alpha),
                )

        if cell.get("grid"):
            g_col = rgba(ink_hex, 0.18)
            for xt in x_ticks:
                px = ax_x + ((xt - x_min) / (x_max - x_min)) * ax_w
                tdraw.line([(px, ax_y), (px, ax_y + ax_h)], fill=g_col, width=max(1, int(round(s))))
            for yt in y_ticks:
                py = ax_y + ax_h - ((yt - y_min) / (y_max - y_min)) * ax_h
                tdraw.line([(ax_x, py), (ax_x + ax_w, py)], fill=g_col, width=max(1, int(round(s))))

        # 2D L-spine & ticks
        sp_col = rgba(ink_hex, 0.38)
        tdraw.line([(ax_x, ax_y), (ax_x, ax_y + ax_h), (ax_x + ax_w, ax_y + ax_h)], fill=sp_col, width=max(1, int(round(1.2 * s))))
        for xt in x_ticks:
            px = ax_x + ((xt - x_min) / (x_max - x_min)) * ax_w
            tdraw.text((px, ax_y + ax_h + 6.0 * s), format_tick_number(xt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")
        for yt in y_ticks:
            py = ax_y + ax_h - ((yt - y_min) / (y_max - y_min)) * ax_h
            tdraw.text((ax_x - 7.0 * s, py), format_tick_number(yt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")
        if xlabel:
            tdraw.text((ax_x + ax_w * 0.5, ax_y + ax_h + 23.0 * fscale * s), xlabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.1)), font=f_axis, anchor="mt")
        if ylabel:
            yl_im = Image.new("RGBA", (int(max(20, ax_h)), int(round(20 * fscale * s))), (0, 0, 0, 0))
            ImageDraw.Draw(yl_im).text((yl_im.width * 0.5, yl_im.height * 0.5), ylabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.1)), font=f_axis, anchor="mm")
            rot = yl_im.rotate(90, expand=True)
            tdraw._image.alpha_composite(rot, dest=(max(2, int(round(ax_x - max_yt_w - 24.0 * fscale * s))), int(round(ax_y + (ax_h - rot.height) * 0.5))))  # type: ignore[attr-defined]
    else:
        # --- 3D Extruded Prisms (Exact O(Nx * Ny) Back-to-Front Painter's Traversal) ---
        def proj(u: float, v: float, hn: float) -> tuple[float, float]:
            return project_field_point_3d(u, v, hn, ax_x, ax_y, ax_w, ax_h, elev, azim, zscale)

        # Base floor quad + subtle reference grid
        floor_pts = [proj(-0.5, -0.5, 0.0), proj(0.5, -0.5, 0.0), proj(0.5, 0.5, 0.0), proj(-0.5, 0.5, 0.0)]
        tdraw.polygon(floor_pts, fill=rgba("#090d16", 0.42), outline=rgba(ink_hex, 0.35))
        for g_u in (-0.25, 0.0, 0.25):
            tdraw.line([proj(g_u, -0.5, 0.0), proj(g_u, 0.5, 0.0)], fill=rgba(ink_hex, 0.15), width=max(1, int(round(s))))
            tdraw.line([proj(-0.5, g_u, 0.0), proj(0.5, g_u, 0.0)], fill=rgba(ink_hex, 0.15), width=max(1, int(round(s))))

        phi = math.radians(azim + 90.0)
        sin_p, cos_p = math.sin(phi), math.cos(phi)
        ix_order = range(nx - 1, -1, -1) if sin_p >= 0 else range(nx)
        iy_order = range(ny - 1, -1, -1) if cos_p >= 0 else range(ny)

        # Vertical Z reference post on back-left corner
        zx_u = -0.5 if cos_p >= 0 else 0.5
        zy_v = 0.5 if sin_p >= 0 else -0.5
        tdraw.line([proj(zx_u, zy_v, 0.0), proj(zx_u, zy_v, 1.0)], fill=rgba(ink_hex, 0.42), width=max(1, int(round(1.2 * s))))
        for zt in z_ticks:
            zn = max(0.0, min(1.0, (zt - vmin) / (vmax - vmin)))
            zp = proj(zx_u, zy_v, zn)
            tdraw.text((zp[0] - 6.0 * s, zp[1]), format_tick_number(zt), fill=rgba(ink_hex, ink_op * 0.9), font=f_tick, anchor="rm")

        eff_gap = max(gap_f, 0.06)
        rim_col = rgba("#090d16", 0.55)
        for iy in iy_order:
            if iy >= len(grid_vals):
                continue
            y0, y1 = y_edges[iy], y_edges[iy + 1]
            v0_r = (y0 - y_min) / (y_max - y_min) - 0.5
            v1_r = (y1 - y_min) / (y_max - y_min) - 0.5
            dv = (v1_r - v0_r) * eff_gap * 0.5
            v0, v1 = v0_r + dv, v1_r - dv
            for ix in ix_order:
                if ix >= len(grid_vals[iy]):
                    continue
                val = float(grid_vals[iy][ix])
                if not _bin_visible(val, cmin, cmax, show_empty):
                    continue
                x0, x1 = x_edges[ix], x_edges[ix + 1]
                u0_r = (x0 - x_min) / (x_max - x_min) - 0.5
                u1_r = (x1 - x_min) / (x_max - x_min) - 0.5
                du = (u1_r - u0_r) * eff_gap * 0.5
                u0, u1 = u0_r + du, u1_r - du

                hn = max(0.0, min(1.0, (val - vmin) / (vmax - vmin)))
                rgb_top = sample_field_colormap_rgb((val - vmin) / (vmax - vmin), cmap_name)
                col_top = rgba(shade_rgb_hex(rgb_top, 1.0), alpha)
                col_u = rgba(shade_rgb_hex(rgb_top, 0.76), alpha)
                col_v = rgba(shade_rgb_hex(rgb_top, 0.54), alpha)

                if hn > 1e-4:
                    uf = u0 if sin_p >= 0 else u1
                    wall_u = [proj(uf, v0, 0.0), proj(uf, v1, 0.0), proj(uf, v1, hn), proj(uf, v0, hn)]
                    tdraw.polygon(wall_u, fill=col_u, outline=rim_col)

                    vf = v0 if cos_p >= 0 else v1
                    wall_v = [proj(u0, vf, 0.0), proj(u1, vf, 0.0), proj(u1, vf, hn), proj(u0, vf, hn)]
                    tdraw.polygon(wall_v, fill=col_v, outline=rim_col)

                top_quad = [proj(u0, v0, hn), proj(u1, v0, hn), proj(u1, v1, hn), proj(u0, v1, hn)]
                tdraw.polygon(top_quad, fill=col_top, outline=rim_col)

        # Floor X / Y axis labels in 3D
        if xlabel:
            xp = proj(0.0, -0.58 if cos_p >= 0 else 0.58, 0.0)
            tdraw.text(xp, xlabel, fill=rgba(ink_hex, ink_op), font=f_axis, anchor="mt")
        if ylabel:
            yp = proj(0.58 if sin_p < 0 else -0.58, 0.0, 0.0)
            tdraw.text(yp, ylabel, fill=rgba(ink_hex, ink_op), font=f_axis, anchor="mt")
        if zlabel:
            ztop = proj(zx_u, zy_v, 1.08)
            tdraw.text(ztop, zlabel, fill=rgba(ink_hex, ink_op), font=f_axis, anchor="mb")

    # Vertical Colorbar
    if show_cbar:
        cb_x = ax_x + ax_w + 12.0 * fscale * s
        cb_w = 11.0 * fscale * s
        cb_y = ax_y + 4.0 * s
        cb_h = max(30.0 * s, ax_h - 8.0 * s)
        n_steps = 48
        for i in range(n_steps):
            t_c = 1.0 - (i + 0.5) / n_steps
            sy0 = cb_y + (i / n_steps) * cb_h
            sy1 = cb_y + ((i + 1) / n_steps) * cb_h + 0.8
            tdraw.rectangle([cb_x, sy0, cb_x + cb_w, sy1], fill=rgba(sample_field_colormap_hex(t_c, cmap_name), 1.0))
        tdraw.rectangle([cb_x, cb_y, cb_x + cb_w, cb_y + cb_h], outline=rgba(ink_hex, 0.38), width=max(1, int(round(s))))
        for zt in z_ticks:
            zn = (zt - vmin) / (vmax - vmin)
            zy = cb_y + cb_h - zn * cb_h
            tdraw.text((cb_x + cb_w + 5.0 * s, zy), format_tick_number(zt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="lm")


def _render_hist2d_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    variant = cs["variant"]
    is_rev = variant == "reverse"
    is_mono = variant == "text"
    fam_esc = html.escape(MONOSPACE_STACK if is_mono else cs["font"], quote=True)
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
    is_3d = bool(cell.get("allow_3d", True)) and str(cell.get("view", "2d")).lower() == "3d"
    elev = float(cell.get("elev", 38.0)) if is_3d else 90.0
    azim = float(cell.get("azim", -52.0)) if is_3d else -90.0
    zscale = float(cell.get("zscale", 1.0))

    ink_hex = html.escape(cs["reverse_ink"] if is_rev else cs["muted"])
    txt_hex = html.escape(cs["reverse_ink"] if is_rev else cs["text"])

    x_edges = [float(v) for v in (cell.get("x_edges") or [0.0, 1.0])]
    y_edges = [float(v) for v in (cell.get("y_edges") or [0.0, 1.0])]
    grid_vals = cell.get("grid_values") or [[0.0]]
    vmin, vmax = _resolve_hist2d_vrange(cell)
    cmin = float(cell["cmin"]) if cell.get("cmin") is not None else None
    cmax = float(cell["cmax"]) if cell.get("cmax") is not None else None
    show_empty = bool(cell.get("show_empty", False))
    gap_f = float(cell.get("gap", 0.0))
    alpha = float(cell.get("alpha", 0.96))

    x_min = float(cell["xmin"]) if cell.get("xmin") is not None else x_edges[0]
    x_max = float(cell["xmax"]) if cell.get("xmax") is not None else x_edges[-1]
    y_min = float(cell["ymin"]) if cell.get("ymin") is not None else y_edges[0]
    y_max = float(cell["ymax"]) if cell.get("ymax") is not None else y_edges[-1]
    if x_max <= x_min:
        x_max = x_min + 1.0
    if y_max <= y_min:
        y_max = y_min + 1.0

    eps_x = (x_max - x_min) * 1e-6
    eps_y = (y_max - y_min) * 1e-6
    eps_z = (vmax - vmin) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x_min, x_max, 5, step=cell.get("xstep")) if x_min - eps_x <= t <= x_max + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y_min, y_max, 5, step=cell.get("ystep")) if y_min - eps_y <= t <= y_max + eps_y]
    z_ticks = [t for t in compute_axis_ticks(vmin, vmax, 4) if vmin - eps_z <= t <= vmax + eps_z]
    if not z_ticks or (vmax - z_ticks[-1]) > 0.22 * (vmax - vmin):
        z_ticks.append(round(vmax, 4))

    left_pad = (56.0 if ylabel else 42.0) * fscale if not is_3d else 24.0 * fscale
    cbar_reserve = 58.0 * fscale if show_cbar else 16.0
    top_pad = (38.0 if has_header else 16.0) * fscale
    bot_pad = ((40.0 if xlabel else 26.0) if not is_3d else 24.0) * fscale

    ax_x = rx + left_pad
    ax_y = ry + top_pad
    ax_w = max(40.0, rw - left_pad - cbar_reserve)
    ax_h = max(40.0, rh - top_pad - bot_pad)

    out: list[str] = []
    if label:
        out.append(
            f'  <text x="{rx + 20.0:.1f}" y="{ry + 13.0 * fscale + 11.0 * fscale:.1f}" '
            f'fill="{txt_hex}" font-family="{fam_esc}" font-size="{14.0 * fscale:.1f}" font-weight="700">{html.escape(label)}</text>'
        )

    nx = max(1, len(x_edges) - 1)
    ny = max(1, len(y_edges) - 1)

    if not is_3d:
        out.append(f'  <rect x="{ax_x:.2f}" y="{ax_y:.2f}" width="{ax_w:.2f}" height="{ax_h:.2f}" fill="#090d16" fill-opacity="0.34" />')
        for iy in range(ny):
            if iy >= len(grid_vals):
                break
            y0, y1 = y_edges[iy], y_edges[iy + 1]
            py1 = ax_y + ax_h - ((y0 - y_min) / (y_max - y_min)) * ax_h
            py0 = ax_y + ax_h - ((y1 - y_min) / (y_max - y_min)) * ax_h
            gh = (py1 - py0) * gap_f * 0.5
            for ix in range(nx):
                if ix >= len(grid_vals[iy]):
                    break
                val = float(grid_vals[iy][ix])
                if not _bin_visible(val, cmin, cmax, show_empty):
                    continue
                x0, x1 = x_edges[ix], x_edges[ix + 1]
                px0 = ax_x + ((x0 - x_min) / (x_max - x_min)) * ax_w
                px1 = ax_x + ((x1 - x_min) / (x_max - x_min)) * ax_w
                gw = (px1 - px0) * gap_f * 0.5
                col_hex = sample_field_colormap_hex((val - vmin) / (vmax - vmin), cmap_name)
                out.append(
                    f'  <rect x="{px0 + gw:.2f}" y="{py0 + gh:.2f}" '
                    f'width="{max(0.6, px1 - px0 - gw * 2):.2f}" height="{max(0.6, py1 - py0 - gh * 2):.2f}" '
                    f'fill="{col_hex}" fill-opacity="{alpha:.2f}" />'
                )
        out.append(
            f'  <path d="M {ax_x:.1f} {ax_y:.1f} L {ax_x:.1f} {ax_y + ax_h:.1f} L {ax_x + ax_w:.1f} {ax_y + ax_h:.1f}" '
            f'fill="none" stroke="{ink_hex}" stroke-opacity="0.38" stroke-width="1.2" />'
        )
        for xt in x_ticks:
            px = ax_x + ((xt - x_min) / (x_max - x_min)) * ax_w
            out.append(
                f'  <text x="{px:.1f}" y="{ax_y + ax_h + 15.0 * fscale:.1f}" text-anchor="middle" '
                f'fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(xt))}</text>'
            )
        for yt in y_ticks:
            py = ax_y + ax_h - ((yt - y_min) / (y_max - y_min)) * ax_h
            out.append(
                f'  <text x="{ax_x - 7.0:.1f}" y="{py:.1f}" text-anchor="end" dominant-baseline="middle" '
                f'fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(yt))}</text>'
            )
        if xlabel:
            out.append(
                f'  <text x="{ax_x + ax_w * 0.5:.1f}" y="{ax_y + ax_h + 31.0 * fscale:.1f}" text-anchor="middle" '
                f'fill="{ink_hex}" font-family="{fam_esc}" font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(xlabel)}</text>'
            )
    else:
        def proj(u: float, v: float, hn: float) -> tuple[float, float]:
            return project_field_point_3d(u, v, hn, ax_x, ax_y, ax_w, ax_h, elev, azim, zscale)

        fl = [proj(-0.5, -0.5, 0.0), proj(0.5, -0.5, 0.0), proj(0.5, 0.5, 0.0), proj(-0.5, 0.5, 0.0)]
        fl_pts = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in fl)
        out.append(f'  <polygon points="{fl_pts}" fill="#090d16" fill-opacity="0.42" stroke="{ink_hex}" stroke-opacity="0.35" stroke-width="1" />')

        phi = math.radians(azim + 90.0)
        sin_p, cos_p = math.sin(phi), math.cos(phi)
        ix_order = range(nx - 1, -1, -1) if sin_p >= 0 else range(nx)
        iy_order = range(ny - 1, -1, -1) if cos_p >= 0 else range(ny)
        eff_gap = max(gap_f, 0.06)

        for iy in iy_order:
            if iy >= len(grid_vals):
                continue
            y0, y1 = y_edges[iy], y_edges[iy + 1]
            v0_r = (y0 - y_min) / (y_max - y_min) - 0.5
            v1_r = (y1 - y_min) / (y_max - y_min) - 0.5
            dv = (v1_r - v0_r) * eff_gap * 0.5
            v0, v1 = v0_r + dv, v1_r - dv
            for ix in ix_order:
                if ix >= len(grid_vals[iy]):
                    continue
                val = float(grid_vals[iy][ix])
                if not _bin_visible(val, cmin, cmax, show_empty):
                    continue
                x0, x1 = x_edges[ix], x_edges[ix + 1]
                u0_r = (x0 - x_min) / (x_max - x_min) - 0.5
                u1_r = (x1 - x_min) / (x_max - x_min) - 0.5
                du = (u1_r - u0_r) * eff_gap * 0.5
                u0, u1 = u0_r + du, u1_r - du

                hn = max(0.0, min(1.0, (val - vmin) / (vmax - vmin)))
                rgb_top = sample_field_colormap_rgb((val - vmin) / (vmax - vmin), cmap_name)
                c_top = shade_rgb_hex(rgb_top, 1.0)
                c_u = shade_rgb_hex(rgb_top, 0.76)
                c_v = shade_rgb_hex(rgb_top, 0.54)

                if hn > 1e-4:
                    uf = u0 if sin_p >= 0 else u1
                    wu = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in (proj(uf, v0, 0.0), proj(uf, v1, 0.0), proj(uf, v1, hn), proj(uf, v0, hn)))
                    out.append(f'  <polygon points="{wu}" fill="{c_u}" fill-opacity="{alpha:.2f}" stroke="#090d16" stroke-opacity="0.5" stroke-width="0.6" />')
                    vf = v0 if cos_p >= 0 else v1
                    wv = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in (proj(u0, vf, 0.0), proj(u1, vf, 0.0), proj(u1, vf, hn), proj(u0, vf, hn)))
                    out.append(f'  <polygon points="{wv}" fill="{c_v}" fill-opacity="{alpha:.2f}" stroke="#090d16" stroke-opacity="0.5" stroke-width="0.6" />')

                tq = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in (proj(u0, v0, hn), proj(u1, v0, hn), proj(u1, v1, hn), proj(u0, v1, hn)))
                out.append(f'  <polygon points="{tq}" fill="{c_top}" fill-opacity="{alpha:.2f}" stroke="#090d16" stroke-opacity="0.5" stroke-width="0.6" />')

        if zlabel:
            zx_u = -0.5 if cos_p >= 0 else 0.5
            zy_v = 0.5 if sin_p >= 0 else -0.5
            zp = proj(zx_u, zy_v, 1.08)
            out.append(
                f'  <text x="{zp[0]:.1f}" y="{zp[1]:.1f}" text-anchor="middle" '
                f'fill="{ink_hex}" font-family="{fam_esc}" font-size="{11.0 * fscale:.1f}" font-weight="600">{html.escape(zlabel)}</text>'
            )

    if show_cbar:
        cb_x = ax_x + ax_w + 12.0 * fscale
        cb_w = 10.0 * fscale
        cb_y = ax_y + 4.0
        cb_h = max(30.0, ax_h - 8.0)
        grad_id = f"cb_{html.escape(str(cell.get('id', 'h2d')))}"
        stops_svg = []
        for k in range(9):
            frac = k / 8.0
            col_s = sample_field_colormap_hex(1.0 - frac, cmap_name)
            stops_svg.append(f'<stop offset="{frac * 100:.1f}%" stop-color="{col_s}" />')
        out.append(f'  <defs><linearGradient id="{grad_id}" x1="0" y1="0" x2="0" y2="1">{"".join(stops_svg)}</linearGradient></defs>')
        out.append(f'  <rect x="{cb_x:.1f}" y="{cb_y:.1f}" width="{cb_w:.1f}" height="{cb_h:.1f}" rx="2" fill="url(#{grad_id})" stroke="{ink_hex}" stroke-opacity="0.35" />')
        for zt in z_ticks:
            zn = (zt - vmin) / (vmax - vmin)
            zy = cb_y + cb_h - zn * cb_h
            out.append(
                f'  <text x="{cb_x + cb_w + 5.0:.1f}" y="{zy:.1f}" dominant-baseline="middle" '
                f'fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.0 * fscale:.1f}">{html.escape(format_tick_number(zt))}</text>'
            )
    return out


def _render_hist2d_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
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
        if ansi:
            lines.append(f"{_ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}")
        else:
            lines.append(f"{hdr:<{inner_w}}")

    x_edges = [float(v) for v in (cell.get("x_edges") or [0.0, 1.0])]
    y_edges = [float(v) for v in (cell.get("y_edges") or [0.0, 1.0])]
    grid_vals = cell.get("grid_values") or [[0.0]]
    vmin, vmax = _resolve_hist2d_vrange(cell)
    cmin = float(cell["cmin"]) if cell.get("cmin") is not None else None
    cmax = float(cell["cmax"]) if cell.get("cmax") is not None else None
    show_empty = bool(cell.get("show_empty", False))

    nx = max(1, len(x_edges) - 1)
    ny = max(1, len(y_edges) - 1)
    yl_w = 7
    plot_w = max(8, inner_w - yl_w - 2)
    avail_rows = max(3, inner_h - len(lines) - 2)

    if ansi:
        # Half-block 2x vertical sub-pixel TrueColor heatmap (`▀` fg=top, bg=bottom)
        pix_h = avail_rows * 2
        m_seq = _ansi_fg(cs["muted"], True)
        bg_empty = (12, 17, 29)
        for r_char in range(avail_rows):
            py_top = r_char * 2
            py_bot = r_char * 2 + 1
            iy_top = max(0, min(ny - 1, ny - 1 - int(py_top * ny / pix_h)))
            iy_bot = max(0, min(ny - 1, ny - 1 - int(py_bot * ny / pix_h)))
            yv_lbl = y_edges[-1] - (r_char / max(1, avail_rows - 1)) * (y_edges[-1] - y_edges[0])
            y_str = f"{format_tick_number(yv_lbl):>{yl_w - 1}}│" if r_char in (0, avail_rows // 2, avail_rows - 1) else f"{'':>{yl_w - 1}}│"
            row_buf = [f"{m_seq}{y_str}{rst}"]
            for cx in range(plot_w):
                ix = max(0, min(nx - 1, int(cx * nx / plot_w)))
                vt = float(grid_vals[iy_top][ix])
                vb = float(grid_vals[iy_bot][ix])
                ct = sample_field_colormap_rgb((vt - vmin) / (vmax - vmin), cmap_name) if _bin_visible(vt, cmin, cmax, show_empty) else bg_empty
                cb = sample_field_colormap_rgb((vb - vmin) / (vmax - vmin), cmap_name) if _bin_visible(vb, cmin, cmax, show_empty) else bg_empty
                row_buf.append(f"{_ansi_rgb_fg(*ct)}{_ansi_bg(*cb)}▀")
            row_buf.append(rst)
            lines.append("".join(row_buf))
    else:
        shades = " ·░▒▓█"
        for r_char in range(avail_rows):
            iy = max(0, min(ny - 1, ny - 1 - int(r_char * ny / avail_rows)))
            yv_lbl = y_edges[-1] - (r_char / max(1, avail_rows - 1)) * (y_edges[-1] - y_edges[0])
            y_str = f"{format_tick_number(yv_lbl):>{yl_w - 1}}│" if r_char in (0, avail_rows // 2, avail_rows - 1) else f"{'':>{yl_w - 1}}│"
            chars = []
            for cx in range(plot_w):
                ix = max(0, min(nx - 1, int(cx * nx / plot_w)))
                v = float(grid_vals[iy][ix])
                if not _bin_visible(v, cmin, cmax, show_empty):
                    chars.append(" ")
                else:
                    si = max(1, min(len(shades) - 1, int(round(((v - vmin) / (vmax - vmin)) * (len(shades) - 1)))))
                    chars.append(shades[si])
            lines.append(f"{y_str}{''.join(chars)}"[:inner_w].ljust(inner_w))

    # X axis + compact colorbar footer
    x0_s = format_tick_number(x_edges[0])
    x1_s = format_tick_number(x_edges[-1])
    cb_s = f"[{format_tick_number(vmin)}..{format_tick_number(vmax)}]"
    foot_space = max(1, plot_w - len(x0_s) - len(x1_s) - len(cb_s))
    foot = f"{'':>{yl_w}}{x0_s}{' ' * (foot_space // 2)}{cb_s}{' ' * (foot_space - foot_space // 2)}{x1_s}"[:inner_w]
    if ansi:
        lines.append(f"{_ansi_fg(cs['muted'], True)}{foot:<{inner_w}}{rst}")
    else:
        lines.append(f"{foot:<{inner_w}}")

    while len(lines) < inner_h:
        lines.append(" " * inner_w)
    return lines[:inner_h]


register_chart_renderers(
    "hist2d",
    pillow=_render_hist2d_pillow,
    svg=_render_hist2d_svg,
    tui=_render_hist2d_tui,
)
