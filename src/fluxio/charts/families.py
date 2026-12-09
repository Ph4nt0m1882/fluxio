"""Level-2 geometric family base classes (strictly 1 level below `Visual`, 1 level above concrete charts)."""

from __future__ import annotations
import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any, Self
from ..theme import resolve_cell_style
from ..threshold import Threshold
from .base import Visual

SERIES_PALETTE = (
    "#38bdf8",
    "#f97316",
    "#34d399",
    "#a78bfa",
    "#f43f5e",
    "#eab308",
    "#06b6d4",
)


def pick_series_color(
    explicit_color: str | None,
    index: int,
    primary_accent: str,
) -> str:
    if explicit_color:
        return explicit_color
    if index == 0:
        return primary_accent
    filtered = [c for c in SERIES_PALETTE if c.lower() != primary_accent.lower()]
    return filtered[(index - 1) % len(filtered)] if filtered else primary_accent


def _nice_num(val_range: float, round_step: bool) -> float:
    if val_range <= 0 or not math.isfinite(val_range):
        return 1.0
    exponent = math.floor(math.log10(val_range))
    fraction = val_range / (10.0**exponent)
    if round_step:
        if fraction < 1.5:
            nice_f = 1.0
        elif fraction < 3.0:
            nice_f = 2.0
        elif fraction < 7.0:
            nice_f = 5.0
        else:
            nice_f = 10.0
    else:
        if fraction <= 1.0:
            nice_f = 1.0
        elif fraction <= 2.0:
            nice_f = 2.0
        elif fraction <= 5.0:
            nice_f = 5.0
        else:
            nice_f = 10.0
    return nice_f * (10.0**exponent)


def compute_nice_ticks(
    min_val: float, max_val: float, max_ticks: int = 5
) -> list[float]:
    lo, hi = float(min_val), float(max_val)
    if not (math.isfinite(lo) and math.isfinite(hi)):
        return [0.0, 1.0]
    if lo == hi:
        pad = 1.0 if lo == 0 else abs(lo) * 0.1
        lo -= pad
        hi += pad
    if lo > hi:
        lo, hi = hi, lo

    n_ticks = max(2, int(max_ticks))
    rng = _nice_num(hi - lo, False)
    step = _nice_num(rng / (n_ticks - 1), True)
    g_min = math.floor(lo / step) * step
    g_max = math.ceil(hi / step) * step

    ticks: list[float] = []
    v = g_min
    while v <= g_max + step * 0.5 and len(ticks) <= 20:
        clean = round(v, 10)
        ticks.append(0.0 if clean == 0 else clean)
        v += step
    return ticks


def compute_axis_ticks(
    min_val: float,
    max_val: float,
    max_ticks: int = 5,
    *,
    step: float | None = None,
    explicit_min: float | None = None,
) -> list[float]:
    """Compute either Wilkinson nice ticks or exact `step`-spaced grid/tick positions."""
    if step is None or step <= 0 or not math.isfinite(step):
        return compute_nice_ticks(min_val, max_val, max_ticks)

    lo, hi = (
        (float(min_val), float(max_val))
        if min_val <= max_val
        else (float(max_val), float(min_val))
    )
    if not (math.isfinite(lo) and math.isfinite(hi)):
        return [0.0, 1.0]

    span = max(0.0, hi - lo)
    eff_step = float(step)
    if span / eff_step > 200.0:
        eff_step *= math.ceil((span / eff_step) / 100.0)

    eps = 1e-9 * eff_step
    if explicit_min is not None and math.isfinite(explicit_min):
        start = float(explicit_min)
        if start < lo - eps:
            start += math.ceil((lo - start - eps) / eff_step) * eff_step
    else:
        start = math.ceil((lo - eps) / eff_step) * eff_step

    ticks: list[float] = []
    k = 0
    while k <= 250:
        v = start + k * eff_step
        if v > hi + eps:
            break
        clean = round(v, 10)
        ticks.append(0.0 if clean == 0 else clean)
        k += 1
    return ticks if ticks else [round(lo, 10), round(hi, 10)]


def normalize_axis_limits(
    lim: Sequence[Any] | None,
    v_min: Any = None,
    v_max: Any = None,
    v_step: float | None = None,
) -> tuple[float | None, float | None, float | None]:
    """Normalize `(min, max[, step])` tuple + explicit `min`/`max`/`step` kwargs (accepts `fx.infty` / `'infinite'`)."""
    from ..threshold import normalize_inf_bound

    lo: float | None = None
    hi: float | None = None
    st: float | None = None
    if lim is not None:
        if len(lim) < 2:
            raise ValueError("Axis limit tuple (xlim/ylim) must have 2 or 3 elements.")
        lo_raw = normalize_inf_bound(lim[0])
        hi_raw = normalize_inf_bound(lim[1])
        if lo_raw is not None and math.isfinite(lo_raw):
            lo = lo_raw
        if hi_raw is not None and math.isfinite(hi_raw):
            hi = hi_raw
        if len(lim) >= 3 and lim[2] is not None:
            st = float(lim[2])

    if v_min is not None:
        v_lo = normalize_inf_bound(v_min)
        if v_lo is not None and math.isfinite(v_lo):
            lo = v_lo
    if v_max is not None:
        v_hi = normalize_inf_bound(v_max)
        if v_hi is not None and math.isfinite(v_hi):
            hi = v_hi
    if v_step is not None:
        st = float(v_step)

    if st is not None and (not math.isfinite(st) or st <= 0.0):
        raise ValueError(f"Axis step must be > 0 (got {st!r}).")
    if lo is not None and hi is not None and lo > hi:
        lo, hi = hi, lo
    return (lo, hi, st)


def format_tick_number(v: float) -> str:
    av = abs(v)
    if av == 0:
        return "0"
    if av >= 1e5 or av < 1e-3:
        return f"{v:.1e}"
    if float(v).is_integer():
        return str(int(round(v)))
    decimals = 3 if av < 1 else (2 if av < 10 else 1)
    return f"{v:.{decimals}f}".rstrip("0").rstrip(".")


def compute_axis2d_bounds(
    series_list: Sequence[Mapping[str, Any]],
    xlim: Sequence[float | None] | None = None,
    ylim: Sequence[float | None] | None = None,
    *,
    xmin: float | None = None,
    xmax: float | None = None,
    ymin: float | None = None,
    ymax: float | None = None,
    thresholds: Sequence[Mapping[str, Any]] | None = None,
    bound_hints: Sequence[tuple[float | None, float | None]] | None = None,
    xscale_spec: Mapping[str, Any] | None = None,
    yscale_spec: Mapping[str, Any] | None = None,
) -> tuple[float, float, float, float]:
    is_log_x = bool(xscale_spec and xscale_spec.get("type") == "log")
    is_log_y = bool(yscale_spec and yscale_spec.get("type") == "log")
    eff_xmin = (
        float(xmin)
        if xmin is not None
        else (float(xlim[0]) if xlim and len(xlim) >= 2 and xlim[0] is not None else None)
    )
    eff_xmax = (
        float(xmax)
        if xmax is not None
        else (float(xlim[1]) if xlim and len(xlim) >= 2 and xlim[1] is not None else None)
    )
    eff_ymin = (
        float(ymin)
        if ymin is not None
        else (float(ylim[0]) if ylim and len(ylim) >= 2 and ylim[0] is not None else None)
    )
    eff_ymax = (
        float(ymax)
        if ymax is not None
        else (float(ylim[1]) if ylim and len(ylim) >= 2 and ylim[1] is not None else None)
    )

    x_min, x_max = math.inf, -math.inf
    y_min, y_max = math.inf, -math.inf

    for s in series_list:
        xs = s.get("x", ())
        ys = s.get("y", ())
        for xv, yv in zip(xs, ys):
            fx_v, fy_v = float(xv), float(yv)
            if math.isfinite(fx_v) and math.isfinite(fy_v):
                if not is_log_x or fx_v > 0.0:
                    x_min = min(x_min, fx_v)
                    x_max = max(x_max, fx_v)
                if not is_log_y or fy_v > 0.0:
                    y_min = min(y_min, fy_v)
                    y_max = max(y_max, fy_v)

    extra_hints: list[tuple[float | None, float | None]] = list(bound_hints or ())
    if thresholds:
        for th in thresholds:
            for hp in th.get("bound_hints") or ():
                if isinstance(hp, Sequence) and len(hp) >= 2:
                    extra_hints.append(
                        (
                            float(hp[0]) if hp[0] is not None else None,
                            float(hp[1]) if hp[1] is not None else None,
                        )
                    )
    for hx, hy in extra_hints:
        if hx is not None and math.isfinite(hx):
            x_min = min(x_min, hx)
            x_max = max(x_max, hx)
        if hy is not None and math.isfinite(hy):
            y_min = min(y_min, hy)
            y_max = max(y_max, hy)

    if not (math.isfinite(x_min) and math.isfinite(x_max)):
        x_min, x_max = (1.0, 10.0) if is_log_x else (0.0, 1.0)
    if not (math.isfinite(y_min) and math.isfinite(y_max)):
        y_min, y_max = (1.0, 10.0) if is_log_y else (0.0, 1.0)

    # Resolve X bounds
    out_xmin = eff_xmin if eff_xmin is not None else x_min
    out_xmax = eff_xmax if eff_xmax is not None else x_max
    if is_log_x:
        out_xmin = max(1e-12, out_xmin)
        out_xmax = max(out_xmin * 1.1, out_xmax)
    if out_xmin > out_xmax:
        out_xmin, out_xmax = out_xmax, out_xmin
    if out_xmin == out_xmax:
        if eff_xmin is not None and eff_xmax is None:
            out_xmax = out_xmin * 10.0 if is_log_x else out_xmin + 1.0
        elif eff_xmax is not None and eff_xmin is None:
            out_xmin = out_xmax / 10.0 if is_log_x else out_xmax - 1.0
        else:
            if is_log_x:
                out_xmin, out_xmax = out_xmin / 2.0, out_xmax * 2.0
            else:
                out_xmin -= 0.5
                out_xmax += 0.5

    # Resolve Y bounds (adding 6% headroom ONLY on open auto-scaled side(s)!)
    if is_log_y:
        y_lo_p = max(1e-12, y_min)
        y_hi_p = max(y_lo_p * 1.1, y_max)
        log_lo, log_hi = math.log10(y_lo_p), math.log10(y_hi_p)
        pad_l = max(0.08, (log_hi - log_lo) * 0.06)
        auto_ymin, auto_ymax = 10.0 ** (log_lo - pad_l), 10.0 ** (log_hi + pad_l)
    elif y_min == y_max:
        d_y = 1.0 if y_min == 0 else abs(y_min) * 0.1
        auto_ymin, auto_ymax = y_min - d_y, y_max + d_y
    else:
        pad_y = (y_max - y_min) * 0.06
        auto_ymin, auto_ymax = y_min - pad_y, y_max + pad_y

    out_ymin = eff_ymin if eff_ymin is not None else auto_ymin
    out_ymax = eff_ymax if eff_ymax is not None else auto_ymax
    if is_log_y:
        out_ymin = max(1e-12, out_ymin)
        out_ymax = max(out_ymin * 1.1, out_ymax)
    if out_ymin > out_ymax:
        out_ymin, out_ymax = out_ymax, out_ymin
    if out_ymin == out_ymax:
        out_ymax = out_ymin + 1.0

    return (out_xmin, out_xmax, out_ymin, out_ymax)


def format_number_value(
    value: float,
    precision: int | None = None,
    prefix: str = "",
) -> str:
    """Format a numeric value consistently across Python and TypeScript."""
    if precision is not None and precision >= 0:
        num_str = f"{value:.{precision}f}"
    elif float(value).is_integer():
        num_str = str(int(value))
    else:
        num_str = f"{value:.3f}".rstrip("0").rstrip(".")
    return f"{prefix}{num_str}"


class Indicator(Visual):
    """Level-2 family for KPI indicators (`Number`, `Stat`, `Gauge`, `BarGauge`)."""

    def __init__(
        self,
        *,
        unit: str = "",
        prefix: str = "",
        precision: int | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.unit = unit
        self.prefix = prefix
        self.precision = precision

    def format_value(self, value: float) -> str:
        return format_number_value(value, self.precision, self.prefix)


def normalize_legend_pos(legend: bool | str | None) -> str:
    """Normalize `legend` (`True`, `False`, `'top'`, `'bottom'`, `'none'`) to `'top' | 'bottom' | 'none'`."""
    if legend is False or legend is None:
        return "none" if legend is False else "top"
    if legend is True:
        return "top"
    if isinstance(legend, str):
        low = legend.strip().lower()
        if low in ("top", "bottom", "none"):
            return low
    raise ValueError(
        f"Invalid legend={legend!r}. Expected True, False, 'top', 'bottom', or 'none'."
    )


class Axis2D(Visual):
    """Level-2 family for 1D/2D Cartesian axis charts (`Plot`, `Scatter`, `Bar`, `Hist`, `Boxplot`...)."""

    def __init__(
        self,
        *,
        xlabel: str = "",
        ylabel: str = "",
        xscale: Any = "linear",
        yscale: Any = "linear",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str = True,
        thresholds: Sequence[Threshold] | None = None,
        **kwargs: Any,
    ) -> None:
        from ._scales import normalize_axis_scale, scale_name_str

        super().__init__(**kwargs)
        self.xlabel = xlabel
        self.ylabel = ylabel
        self._xscale_spec = normalize_axis_scale(xscale)
        self._yscale_spec = normalize_axis_scale(yscale)
        self.xscale = scale_name_str(self._xscale_spec)
        self.yscale = scale_name_str(self._yscale_spec)
        self.xmin, self.xmax, self.xstep = normalize_axis_limits(
            xlim, xmin, xmax, xstep
        )
        self.ymin, self.ymax, self.ystep = normalize_axis_limits(
            ylim, ymin, ymax, ystep
        )
        self.grid = grid
        self.legend = normalize_legend_pos(legend)
        self._thresholds: list[Threshold] = list(thresholds) if thresholds else []

    def threshold(
        self,
        threshold_or_where: Threshold | str | Callable[[float, float], bool | float] | None = None,
        *,
        y: float | str | Sequence[float | None] | None = None,
        x: float | str | Sequence[float | None] | None = None,
        center: tuple[float, float] | Sequence[float] | None = None,
        radius: float | Sequence[float] | None = None,
        polygon: Sequence[Sequence[float]] | None = None,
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
        icon: Any = None,
        icon_pos: Any = "center",
        icon_size: float = 11.0,
        marker: str | None = None,
    ) -> Self:
        """Attach a `Threshold` (horizontal/vertical line or band, radial zone, polygon/blob, or `where` rule)."""
        if isinstance(threshold_or_where, Threshold):
            th_obj = threshold_or_where
        else:
            th_obj = Threshold(
                threshold_or_where,
                y=y,
                x=x,
                center=center,
                radius=radius,
                polygon=polygon,
                smooth=smooth,
                where=where,
                outside=outside,
                label=label,
                show_label=show_label,
                in_legend=in_legend,
                color=color,
                linestyle=linestyle,
                linewidth=linewidth,
                alpha=alpha,
                fill=fill,
                fill_alpha=fill_alpha,
                icon=icon,
                icon_pos=icon_pos,
                icon_size=icon_size,
                marker=marker,
            )
        self._thresholds.append(th_obj)
        self._mutation_version = getattr(self, "_mutation_version", 0) + 1
        return self

    def fill(
        self,
        x_or_poly: Any,
        y: Sequence[float] | None = None,
        *,
        color: str | Sequence[str] | None = None,
        alpha: float = 0.24,
        linestyle: str = "solid",
        linewidth: float = 2.0,
        edge_alpha: float = 0.90,
        smooth: bool = False,
        label: str = "",
        show_label: bool = True,
        in_legend: bool | None = None,
        icon: Any = None,
        icon_pos: Any = "center",
        icon_size: float = 11.0,
        marker: str | None = None,
    ) -> Self:
        """Draw one or more filled 2D polygons onto any `Axis2D` chart (with optional `smooth=True`, `marker`, and `icon` at centroid/vertex)."""
        def _to_verts(xp: Any, yp: Any) -> list[tuple[float, float]]:
            if yp is not None:
                xs_f = [float(v) for v in xp]
                ys_f = [float(v) for v in yp]
                if len(xs_f) != len(ys_f):
                    raise ValueError(f"fill(x, y) requires equal lengths (got {len(xs_f)} vs {len(ys_f)}).")
                return list(zip(xs_f, ys_f))
            if (
                isinstance(xp, tuple)
                and len(xp) == 2
                and isinstance(xp[0], Sequence)
                and not isinstance(xp[0], (str, bytes))
                and len(xp[0]) > 0
                and isinstance(xp[0][0], (int, float))
            ):
                xs_f = [float(v) for v in xp[0]]
                ys_f = [float(v) for v in xp[1]]
                if len(xs_f) != len(ys_f):
                    raise ValueError(f"fill((xs, ys)) requires equal lengths (got {len(xs_f)} vs {len(ys_f)}).")
                return list(zip(xs_f, ys_f))
            return [(float(p[0]), float(p[1])) for p in xp]

        if isinstance(x_or_poly, Mapping) and y is None:
            pal = list(color) if isinstance(color, Sequence) and not isinstance(color, str) else None
            ic_seq = (
                list(icon)
                if isinstance(icon, Sequence) and not isinstance(icon, (str, bytes))
                else None
            )
            for idx_p, (k_lbl, v_poly) in enumerate(x_or_poly.items()):
                c_i = (
                    pal[idx_p % len(pal)]
                    if pal
                    else (color if isinstance(color, str) else pick_series_color(None, len(self._thresholds), "#38bdf8"))
                )
                ic_i = ic_seq[idx_p % len(ic_seq)] if ic_seq is not None else icon
                self.fill(
                    v_poly,
                    color=c_i,
                    alpha=alpha,
                    linestyle=linestyle,
                    linewidth=linewidth,
                    edge_alpha=edge_alpha,
                    smooth=smooth,
                    label=str(k_lbl),
                    show_label=show_label,
                    in_legend=in_legend,
                    icon=ic_i,
                    icon_pos=icon_pos,
                    icon_size=icon_size,
                    marker=marker,
                )
            return self

        verts = _to_verts(x_or_poly, y)
        eff_col = (
            color
            if isinstance(color, str)
            else pick_series_color(None, len(self._thresholds), "#38bdf8")
        )
        eff_in_leg = bool(label) if in_legend is None else bool(in_legend)
        return self.threshold(
            polygon=verts,
            smooth=smooth,
            label=label,
            show_label=show_label,
            in_legend=eff_in_leg,
            color=eff_col,
            linestyle=linestyle,
            linewidth=linewidth,
            alpha=edge_alpha,
            fill=True,
            fill_alpha=alpha,
            icon=icon,
            icon_pos=icon_pos,
            icon_size=icon_size,
            marker=marker,
        )

    def clear_thresholds(self) -> Self:
        """Remove all thresholds attached to this `Axis2D` chart."""
        self._thresholds.clear()
        self._mutation_version = getattr(self, "_mutation_version", 0) + 1
        return self

    # --- Reference lines, segments & spans (Matplotlib-compatible + fx.infty support) ---

    def axhline(
        self,
        y: float = 0.0,
        xmin: Any = None,
        xmax: Any = None,
        *,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#94a3b8",
        linestyle: str = "dashed",
        linewidth: float = 1.6,
        alpha: float = 0.90,
    ) -> Self:
        """Add an infinite horizontal reference line at `y` (or ray/segment if `xmin`/`xmax` are finite)."""
        from ..threshold import normalize_inf_bound

        x0 = normalize_inf_bound(xmin)
        x1 = normalize_inf_bound(xmax)
        if x0 is None and x1 is None:
            return self.threshold(
                y=float(y),
                label=label,
                show_label=show_label,
                in_legend=in_legend,
                color=color,
                linestyle=linestyle,
                linewidth=linewidth,
                alpha=alpha,
            )
        sx0 = -math.inf if x0 is None else x0
        sx1 = math.inf if x1 is None else x1
        th = Threshold(
            segments=[(sx0, float(y), sx1, float(y))],
            label=label,
            show_label=show_label,
            in_legend=in_legend,
            color=color,
            linestyle=linestyle,
            linewidth=linewidth,
            alpha=alpha,
        )
        return self.threshold(th)

    def axvline(
        self,
        x: float = 0.0,
        ymin: Any = None,
        ymax: Any = None,
        *,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#94a3b8",
        linestyle: str = "dashed",
        linewidth: float = 1.6,
        alpha: float = 0.90,
    ) -> Self:
        """Add an infinite vertical reference line at `x` (or ray/segment if `ymin`/`ymax` are finite)."""
        from ..threshold import normalize_inf_bound

        y0 = normalize_inf_bound(ymin)
        y1 = normalize_inf_bound(ymax)
        if y0 is None and y1 is None:
            return self.threshold(
                x=float(x),
                label=label,
                show_label=show_label,
                in_legend=in_legend,
                color=color,
                linestyle=linestyle,
                linewidth=linewidth,
                alpha=alpha,
            )
        sy0 = -math.inf if y0 is None else y0
        sy1 = math.inf if y1 is None else y1
        th = Threshold(
            segments=[(float(x), sy0, float(x), sy1)],
            label=label,
            show_label=show_label,
            in_legend=in_legend,
            color=color,
            linestyle=linestyle,
            linewidth=linewidth,
            alpha=alpha,
        )
        return self.threshold(th)

    def axline(
        self,
        xy1: tuple[float, float] | Sequence[float],
        xy2: tuple[float, float] | Sequence[float] | None = None,
        *,
        slope: float | None = None,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#10b981",
        linestyle: str = "dashed",
        linewidth: float = 1.8,
        alpha: float = 0.92,
    ) -> Self:
        """Add an infinite straight line through `xy1` and `xy2`, or through `xy1` with `slope`."""
        if (xy2 is None) == (slope is None):
            raise ValueError("axline() requires exactly one of `xy2` or `slope`.")
        p1 = (float(xy1[0]), float(xy1[1]))
        p2 = (float(xy2[0]), float(xy2[1])) if xy2 is not None else None
        if p2 is not None and math.hypot(p2[0] - p1[0], p2[1] - p1[1]) < 1e-12:
            raise ValueError("axline() requires two distinct points `xy1` and `xy2`.")
        th = Threshold(
            line=(p1, p2, float(slope) if slope is not None else None),
            label=label,
            show_label=show_label,
            in_legend=in_legend,
            color=color,
            linestyle=linestyle,
            linewidth=linewidth,
            alpha=alpha,
        )
        return self.threshold(th)

    def hlines(
        self,
        y: float | Sequence[float],
        xmin: Any,
        xmax: Any,
        *,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#f59e0b",
        linestyle: str = "solid",
        linewidth: float = 2.0,
        alpha: float = 0.92,
    ) -> Self:
        """Add one or more horizontal segments / rays `(y, xmin, xmax)` (supports `fx.infty` / `'infinite'`)."""
        from ..threshold import normalize_inf_bound

        def _as_list(v: Any) -> list[Any]:
            if hasattr(v, "tolist"):
                v = v.tolist()
            if isinstance(v, Sequence) and not isinstance(v, (str, bytes)):
                return list(v)
            return [v]

        ys = [float(v) for v in _as_list(y)]
        x0s = [normalize_inf_bound(v) for v in _as_list(xmin)]
        x1s = [normalize_inf_bound(v) for v in _as_list(xmax)]
        n = max(len(ys), len(x0s), len(x1s))
        segs: list[tuple[float, float, float, float]] = []
        for i in range(n):
            yi = ys[i % len(ys)]
            a = x0s[i % len(x0s)]
            b = x1s[i % len(x1s)]
            segs.append((-math.inf if a is None else a, yi, math.inf if b is None else b, yi))
        th = Threshold(
            segments=segs,
            label=label,
            show_label=show_label,
            in_legend=in_legend,
            color=color,
            linestyle=linestyle,
            linewidth=linewidth,
            alpha=alpha,
        )
        return self.threshold(th)

    def vlines(
        self,
        x: float | Sequence[float],
        ymin: Any,
        ymax: Any,
        *,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#10b981",
        linestyle: str = "solid",
        linewidth: float = 2.0,
        alpha: float = 0.92,
    ) -> Self:
        """Add one or more vertical segments / rays `(x, ymin, ymax)` (supports `fx.infty` / `'infinite'`)."""
        from ..threshold import normalize_inf_bound

        def _as_list(v: Any) -> list[Any]:
            if hasattr(v, "tolist"):
                v = v.tolist()
            if isinstance(v, Sequence) and not isinstance(v, (str, bytes)):
                return list(v)
            return [v]

        xs = [float(v) for v in _as_list(x)]
        y0s = [normalize_inf_bound(v) for v in _as_list(ymin)]
        y1s = [normalize_inf_bound(v) for v in _as_list(ymax)]
        n = max(len(xs), len(y0s), len(y1s))
        segs: list[tuple[float, float, float, float]] = []
        for i in range(n):
            xi = xs[i % len(xs)]
            a = y0s[i % len(y0s)]
            b = y1s[i % len(y1s)]
            segs.append((xi, -math.inf if a is None else a, xi, math.inf if b is None else b))
        th = Threshold(
            segments=segs,
            label=label,
            show_label=show_label,
            in_legend=in_legend,
            color=color,
            linestyle=linestyle,
            linewidth=linewidth,
            alpha=alpha,
        )
        return self.threshold(th)

    def axhspan(
        self,
        ymin: Any,
        ymax: Any,
        *,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#38bdf8",
        alpha: float = 0.16,
        linestyle: str = "dashed",
        linewidth: float = 1.2,
    ) -> Self:
        """Add a horizontal shaded band across `[ymin, ymax]` (supports `fx.infty` / `'-infty'` half-planes)."""
        from ..threshold import normalize_inf_bound

        y0 = normalize_inf_bound(ymin)
        y1 = normalize_inf_bound(ymax)
        lo = None if (y0 is None or (math.isinf(y0) and y0 < 0)) else y0
        hi = None if (y1 is None or (math.isinf(y1) and y1 > 0)) else y1
        if lo is not None and hi is not None:
            y_spec: Any = (min(lo, hi), max(lo, hi))
        elif lo is not None:
            y_spec = f">={lo}"
        elif hi is not None:
            y_spec = f"<={hi}"
        else:
            y_spec = None
        return self.threshold(
            y=y_spec,
            label=label,
            show_label=show_label,
            in_legend=in_legend,
            color=color,
            linestyle=linestyle,
            linewidth=linewidth,
            fill=True,
            fill_alpha=alpha,
        )

    def axvspan(
        self,
        xmin: Any,
        xmax: Any,
        *,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#a855f7",
        alpha: float = 0.16,
        linestyle: str = "dashed",
        linewidth: float = 1.2,
    ) -> Self:
        """Add a vertical shaded band across `[xmin, xmax]` (supports `fx.infty` / `'-infty'` half-planes)."""
        from ..threshold import normalize_inf_bound

        x0 = normalize_inf_bound(xmin)
        x1 = normalize_inf_bound(xmax)
        lo = None if (x0 is None or (math.isinf(x0) and x0 < 0)) else x0
        hi = None if (x1 is None or (math.isinf(x1) and x1 > 0)) else x1
        if lo is not None and hi is not None:
            x_spec: Any = (min(lo, hi), max(lo, hi))
        elif lo is not None:
            x_spec = f">={lo}"
        elif hi is not None:
            x_spec = f"<={hi}"
        else:
            x_spec = None
        return self.threshold(
            x=x_spec,
            label=label,
            show_label=show_label,
            in_legend=in_legend,
            color=color,
            linestyle=linestyle,
            linewidth=linewidth,
            fill=True,
            fill_alpha=alpha,
        )

    def compile_thresholds_for_series(
        self,
        series_specs: Sequence[Mapping[str, Any]],
        *,
        pad_x_auto: float = 0.0,
    ) -> list[dict[str, Any]]:
        """Compile attached `Threshold` objects over this chart's resolved `(x_min, x_max, y_min, y_max)`."""
        if not self._thresholds:
            return []
        hints: list[tuple[float | None, float | None]] = []
        for th in self._thresholds:
            hints.extend(th.bound_hints())
        x0, x1, y0, y1 = compute_axis2d_bounds(
            series_specs,
            self.xlim,
            self.ylim,
            xmin=self.xmin,
            xmax=self.xmax,
            ymin=self.ymin,
            ymax=self.ymax,
            bound_hints=hints,
        )
        if pad_x_auto > 0 and self.xlim is None and self.xmin is None and self.xmax is None:
            dx = (x1 - x0) * pad_x_auto
            x0 -= dx
            x1 += dx
        return [th.compile_spec(x0, x1, y0, y1) for th in self._thresholds]

    @property
    def xlim(self) -> tuple[float, float] | None:
        if self.xmin is not None and self.xmax is not None:
            return (self.xmin, self.xmax)
        return None

    @property
    def ylim(self) -> tuple[float, float] | None:
        if self.ymin is not None and self.ymax is not None:
            return (self.ymin, self.ymax)
        return None

    def to_axis2d_base_dict(
        self,
        *,
        theme_dict: Mapping[str, Any],
        icons: dict[str, Any] | None = None,
        thresholds: list[dict[str, Any]] | None = None,
        legend: str | bool | None = None,
        resolved_style: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Serialize shared `Axis2D` scene-protocol fields for composition inside concrete `to_dict()`."""
        res = (
            dict(resolved_style)
            if resolved_style is not None
            else resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
        )
        eff_legend = (
            normalize_legend_pos(legend)
            if legend is not None
            else normalize_legend_pos(self.legend)
        )
        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "label": self.label,
            "xlabel": self.xlabel,
            "ylabel": self.ylabel,
            "xscale": self.xscale,
            "yscale": self.yscale,
            "xscale_spec": {k: v for k, v in self._xscale_spec.items() if not str(k).startswith("_")},
            "yscale_spec": {k: v for k, v in self._yscale_spec.items() if not str(k).startswith("_")},
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "xstep": self.xstep,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "ystep": self.ystep,
            "grid": self.grid,
            "legend": eff_legend,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": res,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "icons": icons if icons is not None else {},
            "thresholds": thresholds if thresholds is not None else [],
        }


FIELD_COLORMAPS: dict[str, tuple[tuple[int, int, int], ...]] = {
    "viridis": ((68, 1, 84), (59, 82, 139), (33, 145, 140), (94, 201, 98), (253, 231, 37)),
    "plasma": ((13, 8, 135), (126, 3, 168), (204, 71, 120), (248, 149, 64), (240, 249, 33)),
    "inferno": ((0, 0, 4), (87, 16, 110), (188, 55, 84), (249, 142, 9), (252, 255, 164)),
    "magma": ((0, 0, 4), (81, 18, 124), (183, 55, 121), (252, 137, 97), (252, 253, 191)),
    "turbo": ((48, 18, 59), (40, 188, 235), (164, 252, 60), (251, 126, 33), (122, 4, 3)),
    "cividis": ((0, 32, 76), (66, 78, 108), (124, 123, 120), (187, 173, 107), (253, 234, 69)),
    "coolwarm": ((59, 76, 192), (141, 176, 254), (221, 221, 221), (244, 154, 123), (180, 4, 38)),
    "blues": ((8, 29, 88), (34, 94, 168), (29, 145, 192), (127, 205, 187), (237, 248, 251)),
    "ylgnbu": ((255, 255, 217), (199, 233, 180), (65, 182, 196), (34, 94, 168), (8, 29, 88)),
    "hot": ((12, 4, 5), (145, 14, 14), (235, 92, 12), (250, 204, 21), (255, 255, 240)),
    "gray": ((0, 0, 0), (128, 128, 128), (255, 255, 255)),
    "grey": ((0, 0, 0), (128, 128, 128), (255, 255, 255)),
}

VALID_FIELD_VIEWS = ("2d", "3d")
VALID_FIELD_GEOMETRIES = ("planar", "spherical")


def sample_field_colormap_rgb(t: float, cmap_name: str = "viridis") -> tuple[int, int, int]:
    stops = FIELD_COLORMAPS.get(str(cmap_name).strip().lower(), FIELD_COLORMAPS["viridis"])
    u = max(0.0, min(1.0, float(t))) * (len(stops) - 1)
    i0 = min(len(stops) - 2, int(math.floor(u)))
    f = u - i0
    r0, g0, b0 = stops[i0]
    r1, g1, b1 = stops[i0 + 1]
    return (
        int(round(r0 + (r1 - r0) * f)),
        int(round(g0 + (g1 - g0) * f)),
        int(round(b0 + (b1 - b0) * f)),
    )


def sample_field_colormap_hex(t: float, cmap_name: str = "viridis") -> str:
    r, g, b = sample_field_colormap_rgb(t, cmap_name)
    return f"#{r:02x}{g:02x}{b:02x}"


def shade_rgb_hex(rgb: tuple[int, int, int], factor: float) -> str:
    r = max(0, min(255, int(round(rgb[0] * factor))))
    g = max(0, min(255, int(round(rgb[1] * factor))))
    b = max(0, min(255, int(round(rgb[2] * factor))))
    return f"#{r:02x}{g:02x}{b:02x}"


def project_field_point_3d(
    u: float,
    v: float,
    h_norm: float,
    ax_x: float,
    ax_y: float,
    ax_w: float,
    ax_h: float,
    elev_deg: float = 90.0,
    azim_deg: float = -90.0,
    zscale: float = 1.0,
) -> tuple[float, float]:
    """Orthographic 2D <-> 3D projection: at `(elev=90, azim=-90)` maps `[-0.5, 0.5]^2` pixel-exact onto `(ax_x, ax_y, ax_w, ax_h)`."""
    phi = math.radians(float(azim_deg) + 90.0)
    theta = math.radians(max(5.0, min(90.0, float(elev_deg))))
    cos_p, sin_p = math.cos(phi), math.sin(phi)
    cos_t, sin_t = math.cos(theta), math.sin(theta)

    z_cap = 0.52 * max(0.05, float(zscale))
    z_w = max(0.0, float(h_norm)) * z_cap

    rx = u * cos_p - v * sin_p
    ry = (u * sin_p + v * cos_p) * sin_t + z_w * cos_t

    rx_half = max(1e-6, 0.5 * (abs(cos_p) + abs(sin_p)))
    ry_base_half = 0.5 * (abs(sin_p) + abs(cos_p)) * sin_t
    z_proj_max = z_cap * cos_t
    w_proj = 2.0 * rx_half
    h_proj = max(1e-6, 2.0 * ry_base_half + z_proj_max)
    cy_proj = 0.5 * z_proj_max

    tilt_t = max(0.0, min(1.0, (90.0 - float(elev_deg)) / 20.0))
    az_dev = abs(((float(azim_deg) + 90.0 + 180.0) % 360.0) - 180.0) / 45.0
    iso_t = max(tilt_t, min(1.0, az_dev))
    iso_t = iso_t * iso_t * (3.0 - 2.0 * iso_t)

    sx_2d = ax_w / w_proj
    sy_2d = ax_h / h_proj
    s_iso = 0.88 * min(sx_2d, sy_2d)
    sx = sx_2d + (s_iso - sx_2d) * iso_t
    sy = sy_2d + (s_iso - sy_2d) * iso_t

    px = ax_x + ax_w * 0.5 + rx * sx
    py = ax_y + ax_h * 0.5 - (ry - cy_proj) * sy
    return (px, py)


class Field2D(Visual):
    """Level-2 family for 2D matrices, density grids, meshes & contours (`Hist2D`, `Hexbin`, `Imshow`, `Pcolormesh`, `Contour`...)
    with optional 2D-by-default -> 3D extruded orthographic desynchronization (`allow_3d`, `view='2d'|'3d'`, `elev`, `azim`)."""

    def __init__(
        self,
        *,
        cmap: str = "viridis",
        colorbar: bool = True,
        colorbar_label: str = "",
        vmin: float | None = None,
        vmax: float | None = None,
        allow_3d: bool = True,
        view: str = "2d",
        geometry: str = "planar",
        elev: float = 38.0,
        azim: float = -52.0,
        zscale: float = 1.0,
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
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        v_norm = str(view).strip().lower()
        if v_norm not in VALID_FIELD_VIEWS:
            raise ValueError(f"Invalid Field2D view={view!r}. Expected '2d' or '3d'.")
        g_norm = str(geometry or "planar").strip().lower()
        if g_norm not in VALID_FIELD_GEOMETRIES:
            raise ValueError(
                f"Invalid Field2D geometry={geometry!r}. Expected 'planar' or 'spherical'."
            )
        self.geometry = g_norm
        self.cmap = str(cmap).strip().lower() or "viridis"
        self.colorbar = bool(colorbar)
        self.colorbar_label = str(colorbar_label)
        self.vmin = float(vmin) if vmin is not None else None
        self.vmax = float(vmax) if vmax is not None else None
        if self.geometry == "spherical":
            self.allow_3d = True
            self.view = "3d"
            self.elev = max(-89.5, min(89.5, float(elev)))
        else:
            self.allow_3d = bool(allow_3d)
            self.view = v_norm if self.allow_3d else "2d"
            self.elev = max(8.0, min(89.5, float(elev)))
        self.azim = float(azim)
        self.zscale = max(0.1, float(zscale))
        self.xlabel = str(xlabel)
        self.ylabel = str(ylabel)
        self.zlabel = str(zlabel)
        self.grid = bool(grid)

        self.xmin, self.xmax, self.xstep = normalize_axis_limits(
            xlim, xmin, xmax, xstep
        )
        self.ymin, self.ymax, self.ystep = normalize_axis_limits(
            ylim, ymin, ymax, ystep
        )

    @property
    def xlim(self) -> tuple[float, float] | None:
        if self.xmin is not None and self.xmax is not None:
            return (self.xmin, self.xmax)
        return None

    @property
    def ylim(self) -> tuple[float, float] | None:
        if self.ymin is not None and self.ymax is not None:
            return (self.ymin, self.ymax)
        return None

    def to_field2d_base_dict(
        self,
        *,
        theme_dict: Mapping[str, Any],
        icons: dict[str, Any] | None = None,
        resolved_style: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Serialize shared `Field2D` scene-protocol fields (colormap, 2D/3D camera, bounds)."""
        res = (
            dict(resolved_style)
            if resolved_style is not None
            else resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
        )
        out: dict[str, Any] = {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "label": self.label,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": res,
            "cmap": self.cmap,
            "colorbar": self.colorbar,
            "colorbar_label": self.colorbar_label,
            "vmin": self.vmin,
            "vmax": self.vmax,
            "allow_3d": self.allow_3d,
            "view": self.view,
            "geometry": self.geometry,
            "elev": self.elev,
            "azim": self.azim,
            "zscale": self.zscale,
            "xlabel": self.xlabel,
            "ylabel": self.ylabel,
            "zlabel": self.zlabel,
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "xstep": self.xstep,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "ystep": self.ystep,
            "grid": self.grid,
        }
        if icons is not None:
            out["icons"] = icons
        return out


class Polar2D(Visual):
    """Level-2 family for angular / radial / circular charts (`Polar`, `Pie`...)."""

    def __init__(
        self,
        *,
        start_angle: float = 90.0,
        clockwise: bool = False,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.start_angle = float(start_angle)
        self.clockwise = bool(clockwise)

    def to_polar2d_base_dict(
        self,
        *,
        theme_dict: Mapping[str, Any],
        icons: dict[str, Any] | None = None,
        resolved_style: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Serialize shared `Polar2D` scene-protocol fields."""
        res = (
            dict(resolved_style)
            if resolved_style is not None
            else resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
        )
        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "start_angle": float(self.start_angle),
            "clockwise": bool(self.clockwise),
            "label": self.label,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": res,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "icons": icons if icons is not None else {},
        }


def project_space3d_point(
    nx: float,
    ny: float,
    nz: float,
    cx: float,
    cy: float,
    scale: float,
    elev_deg: float = 28.0,
    azim_deg: float = -55.0,
    persp: float = 0.18,
) -> tuple[float, float, float]:
    """Project normalized 3D coordinates `(nx, ny, nz) in [-0.5, 0.5]^3` to `(px, py, cam_z)`.

    `cam_z` increases away from the camera so back-to-front painter's sorting sorts by
    `cam_z` descending (`reverse=True`).
    """
    phi = math.radians(azim_deg + 90.0)
    theta = math.radians(max(-89.5, min(89.5, elev_deg)))
    cos_p = math.cos(phi)
    sin_p = math.sin(phi)
    cos_t = math.cos(theta)
    sin_t = math.sin(theta)

    rx = nx * cos_p - ny * sin_p
    ry = nx * sin_p + ny * cos_p
    cam_x = rx
    cam_y = nz * cos_t + ry * sin_t
    cam_z = ry * cos_t - nz * sin_t

    w = 1.0 / max(0.35, 1.0 + persp * cam_z) if persp > 0.0 else 1.0
    return (cx + scale * cam_x * w, cy - scale * cam_y * w, cam_z)


def shade_hex_color(hex_color: str, factor: float) -> str:
    """Multiply an `#rrggbb` color by a directional lighting `factor` clamped to `[0, 255]`."""
    s = hex_color.strip().lstrip("#")
    if len(s) == 3:
        s = "".join(ch * 2 for ch in s)
    if len(s) < 6:
        return "#38bdf8"
    r = max(0, min(255, int(round(int(s[0:2], 16) * factor))))
    g = max(0, min(255, int(round(int(s[2:4], 16) * factor))))
    b = max(0, min(255, int(round(int(s[4:6], 16) * factor))))
    return f"#{r:02x}{g:02x}{b:02x}"


class Space3D(Visual):
    """Level-2 family for 3D projected visualizations (`Plot3D`, `Scatter3D`, `Surface3D`, `Voxels`...)."""

    def __init__(
        self,
        *,
        xlabel: str = "X",
        ylabel: str = "Y",
        zlabel: str = "Z",
        elev: float = 26.0,
        azim: float = -58.0,
        projection: str = "persp",
        cmap: str = "viridis",
        colorbar: bool = False,
        colorbar_label: str = "",
        vmin: float | None = None,
        vmax: float | None = None,
        xlim: Sequence[float] | None = None,
        ylim: Sequence[float] | None = None,
        zlim: Sequence[float] | None = None,
        grid: bool = True,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        proj_norm = str(projection).strip().lower()
        if proj_norm not in ("persp", "ortho"):
            raise ValueError(f"Unsupported 3D projection {projection!r}; expected 'persp' or 'ortho'.")
        self.xlabel = str(xlabel)
        self.ylabel = str(ylabel)
        self.zlabel = str(zlabel)
        self.elev = float(elev)
        self.azim = float(azim)
        self.projection = proj_norm
        self.cmap = str(cmap)
        self.colorbar = bool(colorbar)
        self.colorbar_label = str(colorbar_label)
        self.vmin = float(vmin) if vmin is not None else None
        self.vmax = float(vmax) if vmax is not None else None
        self.xlim = (float(xlim[0]), float(xlim[1])) if xlim is not None and len(xlim) >= 2 else None
        self.ylim = (float(ylim[0]), float(ylim[1])) if ylim is not None and len(ylim) >= 2 else None
        self.zlim = (float(zlim[0]), float(zlim[1])) if zlim is not None and len(zlim) >= 2 else None
        self.grid = bool(grid)
        self.allow_3d = True

    def to_space3d_base_dict(
        self,
        *,
        theme_dict: Mapping[str, Any],
        icons: dict[str, Any] | None = None,
        resolved_style: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Serialize shared `Space3D` scene-protocol fields."""
        res = (
            dict(resolved_style)
            if resolved_style is not None
            else resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
        )
        out: dict[str, Any] = {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "label": self.label,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": res,
            "allow_3d": True,
            "view": "3d",
            "elev": self.elev,
            "azim": self.azim,
            "projection": self.projection,
            "cmap": self.cmap,
            "colorbar": self.colorbar,
            "colorbar_label": self.colorbar_label,
            "vmin": self.vmin,
            "vmax": self.vmax,
            "xlabel": self.xlabel,
            "ylabel": self.ylabel,
            "zlabel": self.zlabel,
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "zlim": list(self.zlim) if self.zlim else None,
            "grid": self.grid,
        }
        if icons is not None:
            out["icons"] = icons
        return out


class Scene(Visual):
    """Level-2 family for topologies, profiling, interactive explainers, and 2D/3D simulations."""

    def __init__(
        self,
        *,
        interactive_controls: Mapping[str, Any] | None = None,
        **kwargs: Any,
    ) -> None:
        super().__init__(**kwargs)
        self.interactive_controls = (
            dict(interactive_controls) if interactive_controls else {}
        )
