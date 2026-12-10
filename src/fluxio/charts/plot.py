"""Level-3 `Plot` Cartesian 2D line chart (`Visual` -> `Axis2D` -> `Plot`) and its 3 renderers."""

from __future__ import annotations
import html
import math
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from PIL import Image, ImageDraw
from ..theme import MONOSPACE_STACK, resolve_cell_style
from ._scales import (
    compile_axis_scale,
    compute_scale_ticks,
    format_scale_tick,
    scale_fraction,
)
from ..threshold import (
    render_thresholds_pillow_fills,
    render_thresholds_pillow_overlays,
    render_thresholds_svg_fills,
    render_thresholds_svg_overlays,
)
from .base import register_chart_renderers
from .braille import BrailleCanvas, _ansi_fg
from .families import (
    Axis2D,
    compute_axis2d_bounds,
    compute_axis_ticks,
    format_tick_number,
    normalize_axis_limits,
    normalize_legend_pos,
    pick_series_color,
)

VALID_LINESTYLES = ("solid", "dashed", "dotted")
VALID_MARKERS = (None, "circle", "dot")
VALID_PLOT_STACKS = (None, "normal", "percent", "sym")


def normalize_plot_stack(raw: bool | str | None) -> str | None:
    """Normalize Grafana/Matplotlib stack / baseline flags into `None | 'normal' | 'percent' | 'sym'`."""
    if raw is None or raw is False:
        return None
    if raw is True:
        return "normal"
    key = str(raw).strip().lower()
    if key in ("", "off", "none", "false"):
        return None
    if key in ("normal", "zero", "stack", "stacked", "true"):
        return "normal"
    if key in ("percent", "100%", "100"):
        return "percent"
    if key in ("sym", "stream", "wiggle", "symmetric"):
        return "sym"
    raise ValueError(
        f"Invalid plot stack={raw!r}. Expected False/None, True/'normal'/'zero', 'percent', or 'sym'."
    )


def _interp_linear_1d(xs: Sequence[float], ys: Sequence[float], grid_x: Sequence[float]) -> list[float]:
    n = min(len(xs), len(ys))
    if n == 0:
        return [0.0 for _ in grid_x]
    pairs = sorted(
        (
            (float(xs[i]), float(ys[i]))
            for i in range(n)
            if math.isfinite(float(xs[i])) and math.isfinite(float(ys[i]))
        ),
        key=lambda p: p[0],
    )
    if not pairs:
        return [0.0 for _ in grid_x]
    if len(pairs) == 1:
        return [pairs[0][1] for _ in grid_x]

    out: list[float] = []
    idx = 0
    m = len(pairs)
    for gx in grid_x:
        if gx <= pairs[0][0]:
            out.append(pairs[0][1])
            continue
        if gx >= pairs[-1][0]:
            out.append(pairs[-1][1])
            continue
        while idx + 1 < m and pairs[idx + 1][0] < gx:
            idx += 1
        x0, y0 = pairs[idx]
        x1, y1 = pairs[min(m - 1, idx + 1)]
        span = x1 - x0
        if abs(span) < 1e-12:
            out.append(y1)
        else:
            out.append(y0 + ((gx - x0) / span) * (y1 - y0))
    return out


def compute_stacked_bands(
    series_specs: Sequence[Mapping[str, Any]],
    stack_mode: str | None,
) -> list[dict[str, list[float]]]:
    """Compute cumulative `[lower, upper]` bands across series for `'normal'`, `'percent'`, or `'sym'`."""
    if stack_mode is None or not series_specs:
        return []

    k_count = len(series_specs)
    non_empty = [
        (
            [float(v) for v in sr.get("x", [])],
            [float(v) for v in sr.get("y", [])],
        )
        for sr in series_specs
    ]
    if not any(xs and ys for xs, ys in non_empty):
        return [{"x": [], "lower": [], "upper": [], "raw": [], "total": []} for _ in range(k_count)]

    first_valid_x = next((xs for xs, ys in non_empty if xs and ys), [])
    same_grid = all(len(xs) == len(first_valid_x) and xs == first_valid_x for xs, _ in non_empty)

    if same_grid:
        grid_x = [float(v) for v in first_valid_x if math.isfinite(float(v))]
        m = len(grid_x)
        interp_ys = [[float(ys[j]) for j in range(min(m, len(ys)))] + [0.0] * max(0, m - len(ys)) for _, ys in non_empty]
    else:
        uniq_x = sorted(
            {
                float(xv)
                for xs, _ in non_empty
                for xv in xs
                if math.isfinite(float(xv))
            }
        )
        grid_x = uniq_x
        m = len(grid_x)
        interp_ys = [_interp_linear_1d(xs, ys, grid_x) for xs, ys in non_empty]

    lowers: list[list[float]] = [[0.0] * m for _ in range(k_count)]
    uppers: list[list[float]] = [[0.0] * m for _ in range(k_count)]
    totals: list[float] = [0.0] * m

    for j in range(m):
        raw_j = [interp_ys[k][j] for k in range(k_count)]
        tot_j = sum(raw_j)
        totals[j] = tot_j

        if stack_mode == "percent":
            denom = sum(max(0.0, v) for v in raw_j)
            if denom <= 1e-12:
                denom = sum(abs(v) for v in raw_j)
            acc = 0.0
            for k in range(k_count):
                h = (100.0 * max(0.0, raw_j[k]) / denom) if denom > 1e-12 else 0.0
                lowers[k][j] = acc
                acc += h
                uppers[k][j] = acc
        elif stack_mode == "sym":
            acc = -0.5 * tot_j
            for k in range(k_count):
                lowers[k][j] = acc
                acc += raw_j[k]
                uppers[k][j] = acc
        else:
            pos_acc = 0.0
            neg_acc = 0.0
            for k in range(k_count):
                v = raw_j[k]
                if v >= 0.0:
                    lowers[k][j] = pos_acc
                    pos_acc += v
                    uppers[k][j] = pos_acc
                else:
                    lowers[k][j] = neg_acc
                    neg_acc += v
                    uppers[k][j] = neg_acc

    return [
        {
            "x": list(grid_x),
            "lower": lowers[k],
            "upper": uppers[k],
            "raw": interp_ys[k],
            "total": list(totals),
        }
        for k in range(k_count)
    ]


class _SharedDictCallableMux:
    """Evaluates a dict-returning `fn(t)` at most once per `t` across all stacked/multi-series channels."""

    def __init__(self, fn: Callable[[float], Mapping[str, Any]], static_x: list[float] | None) -> None:
        self._fn = fn
        self._static_x = static_x
        self._cached_t: float | None = None
        self._cached_map: Mapping[str, Any] | None = None

    def eval_key(self, key: str, t: float) -> Any:
        if self._cached_t != t or self._cached_map is None:
            res = self._fn(t)
            if not isinstance(res, Mapping):
                raise TypeError("Dynamic multi-series dict callable must return a Mapping on every frame.")
            self._cached_t = t
            self._cached_map = res
        val = self._cached_map[key]
        if self._static_x is not None and not isinstance(val, tuple) and not _is_scalar_number(val):
            return (list(self._static_x), _to_float_list(val))
        return val

    def make_series_fn(self, key: str) -> Callable[[float], Any]:
        return lambda t: self.eval_key(key, t)


def _expand_band_bound(raw: Any, n: int) -> list[float]:
    if _is_scalar_number(raw):
        v = float(raw)
        return [v] * n
    vals = _to_float_list(raw)
    if len(vals) != n:
        raise ValueError(
            f"fill_between boundary must be a scalar or have length {n} (got {len(vals)})."
        )
    return vals


def _resolve_where_mask(
    where_raw: Any,
    cs: Sequence[float],
    v1s: Sequence[float],
    v2s: Sequence[float],
) -> list[bool] | None:
    if where_raw is None:
        return None
    n = len(cs)
    if isinstance(where_raw, str):
        expr = "".join(where_raw.split()).lower()
        if expr in ("y1>y2", "x1>x2", ">"):
            return [v1s[i] > v2s[i] for i in range(n)]
        if expr in ("y1>=y2", "x1>=x2", ">="):
            return [v1s[i] >= v2s[i] for i in range(n)]
        if expr in ("y1<y2", "x1<x2", "<"):
            return [v1s[i] < v2s[i] for i in range(n)]
        if expr in ("y1<=y2", "x1<=x2", "<="):
            return [v1s[i] <= v2s[i] for i in range(n)]
        raise ValueError(
            f"Invalid where={where_raw!r}. Expected None, bool sequence, callable, or 'y1 > y2' / 'y1 < y2' / 'x1 > x2' / 'x1 < x2'."
        )
    if callable(where_raw):
        return [bool(where_raw(cs[i], v1s[i], v2s[i])) for i in range(n)]
    if hasattr(where_raw, "tolist"):
        where_raw = where_raw.tolist()
    if isinstance(where_raw, Iterable):
        mask = [bool(b) for b in where_raw]
        if len(mask) != n:
            raise ValueError(f"where mask length ({len(mask)}) must match coordinate length ({n}).")
        return mask
    raise ValueError(f"Invalid where={where_raw!r}.")


def build_fill_between_polygons(
    axis: str,
    cs: Sequence[float],
    v1s: Sequence[float],
    v2s: Sequence[float],
    where: Sequence[bool] | None = None,
    interpolate: bool = True,
) -> list[list[tuple[float, float]]]:
    """Build closed `(x, y)` polygon loops for contiguous active runs of `fill_between` (`axis='x'`) or `fill_betweenx` (`axis='y'`)."""
    n = min(len(cs), len(v1s), len(v2s))
    if n < 2:
        return []

    def to_xy(c: float, v: float) -> tuple[float, float]:
        return (v, c) if axis == "y" else (c, v)

    clean: list[tuple[float, float, float, bool]] = []
    for i in range(n):
        c_i, a_i, b_i = float(cs[i]), float(v1s[i]), float(v2s[i])
        if math.isfinite(c_i) and math.isfinite(a_i) and math.isfinite(b_i):
            m_i = True if (where is None or i >= len(where)) else bool(where[i])
            clean.append((c_i, a_i, b_i, m_i))

    if len(clean) < 2:
        return []

    polys: list[list[tuple[float, float]]] = []
    run_c: list[float] = []
    run_a: list[float] = []
    run_b: list[float] = []

    def flush_run() -> None:
        if len(run_c) >= 2:
            loop = [to_xy(run_c[k], run_a[k]) for k in range(len(run_c))] + [
                to_xy(run_c[k], run_b[k]) for k in range(len(run_c) - 1, -1, -1)
            ]
            polys.append(loop)
        run_c.clear()
        run_a.clear()
        run_b.clear()

    for i, (c_i, a_i, b_i, m_i) in enumerate(clean):
        if i > 0:
            c_p, a_p, b_p, m_p = clean[i - 1]
            if m_p != m_i:
                if interpolate:
                    d0 = a_p - b_p
                    d1 = a_i - b_i
                    if d0 * d1 <= 0.0 and abs(d0 - d1) > 1e-12:
                        t_frac = max(0.0, min(1.0, d0 / (d0 - d1)))
                    else:
                        t_frac = 0.5
                    cx = c_p + t_frac * (c_i - c_p)
                    ax = a_p + t_frac * (a_i - a_p)
                    bx = b_p + t_frac * (b_i - b_p)
                    if m_p and not m_i:
                        run_c.append(cx)
                        run_a.append(ax)
                        run_b.append(bx)
                        flush_run()
                    elif (not m_p) and m_i:
                        run_c.append(cx)
                        run_a.append(ax)
                        run_b.append(bx)
                elif m_p and not m_i:
                    flush_run()

        if m_i:
            run_c.append(c_i)
            run_a.append(a_i)
            run_b.append(b_i)

    flush_run()
    return polys


@dataclass
class _PlotBand:
    """Internal representation of a `fill_between` (`axis='x'`) or `fill_betweenx` (`axis='y'`) region on a `Plot`."""

    axis: str  # "x" | "y"
    c_or_source: Any
    v1_raw: Any = None
    v2_raw: Any = 0.0
    where_raw: Any = None
    interpolate: bool = True
    label: str = ""
    color: str | None = None
    alpha: float = 0.22
    linewidth: float = 0.0
    linestyle: str = "solid"

    _static_c: list[float] = field(default_factory=list, init=False, repr=False)
    _static_v1: list[float] = field(default_factory=list, init=False, repr=False)
    _static_v2: list[float] = field(default_factory=list, init=False, repr=False)
    _static_where: list[bool] | None = field(default=None, init=False, repr=False)
    _is_callable: bool = field(default=False, init=False, repr=False)
    _is_iterator: bool = field(default=False, init=False, repr=False)
    _iter_items: list[Any] = field(default_factory=list, init=False, repr=False)
    _iter_exhausted: bool = field(default=False, init=False, repr=False)
    _step_cursor: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        if self.axis not in ("x", "y"):
            raise ValueError(f"Invalid band axis {self.axis!r}.")
        if self.linestyle not in VALID_LINESTYLES:
            raise ValueError(f"Invalid linestyle {self.linestyle!r}.")
        self.alpha = max(0.0, min(1.0, float(self.alpha)))
        self.linewidth = max(0.0, float(self.linewidth))

        if callable(self.c_or_source) and self.v1_raw is None:
            self._is_callable = True
        elif isinstance(self.c_or_source, Iterator) and self.v1_raw is None:
            self._is_iterator = True
        else:
            if self.v1_raw is None:
                # Single sequence passed -> auto c = 0..N-1, v1 = sequence, v2 = v2_raw
                v1s = _to_float_list(self.c_or_source)
                cs = [float(i) for i in range(len(v1s))]
            else:
                cs = _to_float_list(self.c_or_source)
                v1s = _expand_band_bound(self.v1_raw, len(cs))
            v2s = _expand_band_bound(self.v2_raw, len(cs))
            self._static_c = cs
            self._static_v1 = v1s
            self._static_v2 = v2s
            self._static_where = _resolve_where_mask(self.where_raw, cs, v1s, v2s)

    @property
    def is_dynamic(self) -> bool:
        return self._is_callable or self._is_iterator

    def reset_cursor(self) -> None:
        self._step_cursor = 0

    def _unpack_dynamic(self, raw: Any) -> dict[str, Any]:
        if isinstance(raw, tuple) and len(raw) == 3:
            cs = _to_float_list(raw[0])
            v1s = _expand_band_bound(raw[1], len(cs))
            v2s = _expand_band_bound(raw[2], len(cs))
        elif isinstance(raw, tuple) and len(raw) == 2:
            cs = _to_float_list(raw[0])
            v1s = _expand_band_bound(raw[1], len(cs))
            v2s = _expand_band_bound(self.v2_raw, len(cs))
        else:
            v1s = _to_float_list(raw)
            cs = [float(i) for i in range(len(v1s))]
            v2s = _expand_band_bound(self.v2_raw, len(cs))
        w = _resolve_where_mask(self.where_raw, cs, v1s, v2s)
        return {"c": cs, "v1": v1s, "v2": v2s, "where": w}

    def evaluate_band(self, t: float, step_index: int | None = None) -> dict[str, Any]:
        if not self.is_dynamic:
            return {
                "c": list(self._static_c),
                "v1": list(self._static_v1),
                "v2": list(self._static_v2),
                "where": list(self._static_where) if self._static_where is not None else None,
            }
        if self._is_callable:
            return self._unpack_dynamic(self.c_or_source(t))

        idx = self._step_cursor if step_index is None else max(0, int(step_index))
        if step_index is None:
            self._step_cursor += 1
        while not self._iter_exhausted and len(self._iter_items) <= idx:
            try:
                self._iter_items.append(next(self.c_or_source))
            except StopIteration:
                self._iter_exhausted = True
                break
        if not self._iter_items:
            return {"c": [], "v1": [], "v2": [], "where": None}
        eff = min(idx, len(self._iter_items) - 1)
        return self._unpack_dynamic(self._iter_items[eff])


def _is_scalar_number(obj: Any) -> bool:
    return isinstance(obj, (int, float)) and not isinstance(obj, bool)


def _to_float_list(seq: Any) -> list[float]:
    if hasattr(seq, "tolist"):
        seq = seq.tolist()
    return [float(v) for v in seq]


@dataclass
class _PlotSeries:
    """Internal representation of one curve series inside a `Plot` cell."""

    x_or_source: Any
    y_opt: Any = None
    label: str = ""
    color: str | None = None
    linewidth: float = 2.4
    linestyle: str = "solid"
    marker: str | None = None
    fill_alpha: float = 0.12
    max_points: int = 120
    source_tex_id: str | None = None
    source_fn_name: str | None = None
    tex_expr: str | None = None
    tex_var: str | None = None
    source_table_id: str | None = None
    source_x_col: str | None = None
    source_y_col: str | None = None
    table_fit: str | None = None
    show_equation: bool = False
    table_equation: str | None = None

    _static_x: list[float] = field(default_factory=list, init=False, repr=False)
    _static_y: list[float] = field(default_factory=list, init=False, repr=False)
    _is_callable: bool = field(default=False, init=False, repr=False)
    _is_iterator: bool = field(default=False, init=False, repr=False)

    # History caches for deterministic frame sampling & rolling windows
    _iter_items: list[Any] = field(default_factory=list, init=False, repr=False)
    _iter_exhausted: bool = field(default=False, init=False, repr=False)
    _step_cursor: int = field(default=0, init=False, repr=False)
    _callable_rolling_pts: list[tuple[float, float]] = field(
        default_factory=list, init=False, repr=False
    )

    def __post_init__(self) -> None:
        if self.linestyle not in VALID_LINESTYLES:
            raise ValueError(
                f"Invalid linestyle '{self.linestyle}'. Expected one of: {', '.join(VALID_LINESTYLES)}"
            )
        if self.marker not in VALID_MARKERS:
            raise ValueError("Invalid marker. Expected None, 'circle', or 'dot'.")
        self.max_points = max(2, int(self.max_points))

        if self.y_opt is not None:
            # Explicit (x, y) static sequences
            self._static_x = _to_float_list(self.x_or_source)
            self._static_y = _to_float_list(self.y_opt)
            if len(self._static_x) != len(self._static_y):
                raise ValueError(
                    f"Plot x and y must have identical lengths (got {len(self._static_x)} vs {len(self._static_y)})."
                )
        elif callable(self.x_or_source):
            self._is_callable = True
        elif isinstance(self.x_or_source, Iterator):
            self._is_iterator = True
        elif isinstance(self.x_or_source, Iterable):
            self._static_y = _to_float_list(self.x_or_source)
            self._static_x = [float(i) for i in range(len(self._static_y))]
        else:
            raise TypeError(
                "Plot expects (x, y) sequences, a single y sequence, a callable f(t), or a Python generator."
            )

    @property
    def is_dynamic(self) -> bool:
        return self._is_callable or self._is_iterator

    def reset_cursor(self) -> None:
        self._step_cursor = 0
        self._callable_rolling_pts.clear()

    @staticmethod
    def _unpack_curve_value(
        val: Any,
        default_x_val: float,
    ) -> tuple[str, Any]:
        """Classify dynamic return into ('point', (x, y)) or ('curve', (xs, ys))."""
        if _is_scalar_number(val):
            return ("point", (float(default_x_val), float(val)))
        if isinstance(val, tuple) and len(val) == 2:
            a, b = val
            if _is_scalar_number(a) and _is_scalar_number(b):
                return ("point", (float(a), float(b)))
            return ("curve", (_to_float_list(a), _to_float_list(b)))
        ys = _to_float_list(val)
        xs = [float(i) for i in range(len(ys))]
        return ("curve", (xs, ys))

    def _pull_iter_up_to(self, index: int) -> None:
        assert isinstance(self.x_or_source, Iterator)
        while len(self._iter_items) <= index and not self._iter_exhausted:
            try:
                self._iter_items.append(next(self.x_or_source))
            except StopIteration:
                self._iter_exhausted = True
                break

    def evaluate_xy(
        self,
        t: float,
        step_index: int | None = None,
    ) -> tuple[list[float], list[float]]:
        if not self.is_dynamic:
            return (list(self._static_x), list(self._static_y))

        if self._is_callable:
            fn = self.x_or_source
            assert callable(fn)
            raw = fn(float(t))
            mode, payload = self._unpack_curve_value(raw, float(t))
            if mode == "curve":
                return payload
            pt_x, pt_y = payload
            if (
                not self._callable_rolling_pts
                or pt_x >= self._callable_rolling_pts[-1][0]
            ):
                if (
                    not self._callable_rolling_pts
                    or self._callable_rolling_pts[-1][0] != pt_x
                ):
                    self._callable_rolling_pts.append((pt_x, pt_y))
                else:
                    self._callable_rolling_pts[-1] = (pt_x, pt_y)
            else:
                # Time reset / non-monotonic sample -> restart rolling window cleanly
                self._callable_rolling_pts = [(pt_x, pt_y)]

            window = self._callable_rolling_pts[-self.max_points :]
            return ([p[0] for p in window], [p[1] for p in window])

        # Iterator / Python generator
        if step_index is None:
            idx = self._step_cursor
            self._step_cursor += 1
        else:
            idx = max(0, int(step_index))

        self._pull_iter_up_to(idx)
        if not self._iter_items:
            return ([], [])

        upto = min(idx, len(self._iter_items) - 1)
        last_item = self._iter_items[upto]
        mode, payload = self._unpack_curve_value(last_item, float(upto))
        if mode == "curve":
            return payload

        start_i = max(0, upto + 1 - self.max_points)
        xs_out: list[float] = []
        ys_out: list[float] = []
        for k in range(start_i, upto + 1):
            _, pt = self._unpack_curve_value(self._iter_items[k], float(k))
            xs_out.append(pt[0])
            ys_out.append(pt[1])
        return (xs_out, ys_out)


class Plot(Axis2D):
    """2D Cartesian line & stacked-area chart (`Visual` -> `Axis2D` -> `Plot`) supporting multi-series superposition
    and Grafana-style `stack` modes (`False`, `True`/`'normal'`, `'percent'`, `'sym'`)."""

    kind = "plot"

    def __init__(
        self,
        x_or_y: Any = None,
        y: Any = None,
        *,
        x: Sequence[float] | None = None,
        stack: bool | str | None = None,
        fit: str | bool | None = None,
        show_equation: bool = False,
        unit: str = "",
        precision: int | None = None,
        label: str = "",
        color: str | Sequence[str] | None = None,
        linewidth: float = 2.4,
        linestyle: str = "solid",
        marker: str | None = None,
        fill: bool | None = None,
        fill_alpha: float | None = None,
        max_points: int = 120,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xscale: str = "linear",
        yscale: str = "linear",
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
        description: str = "",
        title: str = "",
        subtitle: str = "",
        theme: str = "dark",
        style: Mapping[str, Any] | None = None,
        size: tuple[int, int] = (840, 460),
        fps: int = 60,
        toolbar: bool | dict[str, bool] = True,
        row: int = 0,
        col: int = 0,
        row_span: int = 1,
        col_span: int = 1,
    ) -> None:
        super().__init__(
            xlabel=xlabel,
            ylabel=ylabel,
            xscale=xscale,
            yscale=yscale,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            legend=legend,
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
        self.stack = normalize_plot_stack(stack)
        self.unit = str(unit)
        self.precision = precision
        self._series: list[_PlotSeries] = []
        self._bands: list[_PlotBand] = []

        if x_or_y is not None:
            self._ingest_initial_or_dict(
                x_or_y,
                y,
                explicit_x=x,
                label=label,
                color=color,
                linewidth=linewidth,
                linestyle=linestyle,
                marker=marker,
                fill=fill,
                fill_alpha=fill_alpha,
                max_points=max_points,
                fit=fit,
                show_equation=show_equation,
            )

    def _ingest_initial_or_dict(
        self,
        x_or_y: Any,
        y: Any,
        *,
        explicit_x: Sequence[float] | None,
        label: str,
        color: str | Sequence[str] | None,
        linewidth: float,
        linestyle: str,
        marker: str | None,
        fill: bool | None,
        fill_alpha: float | None,
        max_points: int,
        fit: str | bool | None = None,
        show_equation: bool = False,
    ) -> None:
        static_x = _to_float_list(explicit_x) if explicit_x is not None else None
        palette = (
            list(color)
            if isinstance(color, Sequence) and not isinstance(color, str)
            else None
        )
        def_alpha = (
            float(fill_alpha)
            if fill_alpha is not None
            else (0.52 if self.stack is not None else 0.12)
        )

        if isinstance(x_or_y, Mapping) and y is None:
            for idx_m, (k_lbl, v_src) in enumerate(x_or_y.items()):
                c_i = palette[idx_m % len(palette)] if palette else None
                if isinstance(v_src, tuple) and len(v_src) == 2 and not callable(v_src):
                    self.plot(
                        v_src[0],
                        v_src[1],
                        label=str(k_lbl),
                        color=c_i,
                        linewidth=linewidth,
                        linestyle=linestyle,
                        marker=marker,
                        fill=fill,
                        fill_alpha=def_alpha,
                        max_points=max_points,
                    )
                elif static_x is not None and not callable(v_src) and not isinstance(v_src, Iterator):
                    self.plot(
                        static_x,
                        v_src,
                        label=str(k_lbl),
                        color=c_i,
                        linewidth=linewidth,
                        linestyle=linestyle,
                        marker=marker,
                        fill=fill,
                        fill_alpha=def_alpha,
                        max_points=max_points,
                    )
                else:
                    self.plot(
                        v_src,
                        label=str(k_lbl),
                        color=c_i,
                        linewidth=linewidth,
                        linestyle=linestyle,
                        marker=marker,
                        fill=fill,
                        fill_alpha=def_alpha,
                        max_points=max_points,
                    )
            return

        if callable(x_or_y) and y is None:
            sample0 = x_or_y(0.0)
            if isinstance(sample0, Mapping):
                mux = _SharedDictCallableMux(x_or_y, static_x)
                for idx_m, k_lbl in enumerate(sample0.keys()):
                    c_i = palette[idx_m % len(palette)] if palette else None
                    self.plot(
                        mux.make_series_fn(str(k_lbl)),
                        label=str(k_lbl),
                        color=c_i,
                        linewidth=linewidth,
                        linestyle=linestyle,
                        marker=marker,
                        fill=fill,
                        fill_alpha=def_alpha,
                        max_points=max_points,
                    )
                return

        self.plot(
            static_x if (static_x is not None and y is None) else x_or_y,
            x_or_y if (static_x is not None and y is None) else y,
            label=label,
            color=color if isinstance(color, str) else None,
            linewidth=linewidth,
            linestyle=linestyle,
            marker=marker,
            fill=fill,
            fill_alpha=def_alpha,
            max_points=max_points,
            fit=fit,
            show_equation=show_equation,
        )

    def plot(
        self,
        x_or_y: Any,
        y: Any = None,
        *,
        stack: bool | str | None = None,
        fit: str | bool | None = None,
        show_equation: bool = False,
        unit: str | None = None,
        precision: int | None = None,
        label: str = "",
        color: str | None = None,
        linewidth: float = 2.4,
        linestyle: str = "solid",
        marker: str | None = None,
        fill: bool | None = None,
        fill_alpha: float | None = None,
        max_points: int = 120,
        xlabel: str | None = None,
        ylabel: str | None = None,
        card_title: str | None = None,
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        legend: bool | str | None = None,
    ) -> Plot:
        """Superpose an additional curve series onto this `Plot` (chainable)."""
        if stack is not None:
            self.stack = normalize_plot_stack(stack)
        if unit is not None:
            self.unit = str(unit)
        if precision is not None:
            self.precision = precision
        if xlabel is not None:
            self.xlabel = xlabel
        if ylabel is not None:
            self.ylabel = ylabel
        if card_title is not None:
            self.label = card_title
        if any(v is not None for v in (xlim, xmin, xmax, xstep)):
            nx0, nx1, nxs = normalize_axis_limits(xlim, xmin, xmax, xstep)
            if nx0 is not None:
                self.xmin = nx0
            if nx1 is not None:
                self.xmax = nx1
            if nxs is not None:
                self.xstep = nxs
        if any(v is not None for v in (ylim, ymin, ymax, ystep)):
            ny0, ny1, nys = normalize_axis_limits(ylim, ymin, ymax, ystep)
            if ny0 is not None:
                self.ymin = ny0
            if ny1 is not None:
                self.ymax = ny1
            if nys is not None:
                self.ystep = nys
        if legend is not None:
            self.legend = normalize_legend_pos(legend)

        # Declarative `TableColumnRef` linking: `fig.plot(tbl["x"], tbl["y"], fit="auto")` or `fig.plot(tbl["y"])`
        from .table import TableColumnRef, fit_table_curve, normalize_table_fit

        if isinstance(x_or_y, TableColumnRef) or isinstance(y, TableColumnRef):
            eff_fit = normalize_table_fit(fit)
            if isinstance(x_or_y, TableColumnRef) and isinstance(y, TableColumnRef):
                tbl_id = str(x_or_y.table.id)
                x_col_name: str | None = x_or_y.column
                y_col_name = y.column
                raw_xs = x_or_y.values()
                raw_ys = y.values()
            elif isinstance(x_or_y, TableColumnRef) and y is None:
                tbl_id = str(x_or_y.table.id)
                x_col_name = None
                y_col_name = x_or_y.column
                raw_ys = x_or_y.values()
                raw_xs = [float(i) for i in range(len(raw_ys))]
            elif isinstance(y, TableColumnRef):
                tbl_id = str(y.table.id)
                x_col_name = None
                y_col_name = y.column
                raw_xs = list(x_or_y)
                raw_ys = y.values()
            else:
                tbl_id = str(x_or_y.table.id)
                x_col_name = x_or_y.column
                y_col_name = ""
                raw_xs = x_or_y.values()
                raw_ys = list(y)

            eq_str: str | None = None
            if eff_fit is not None:
                xr_arg = (
                    (float(self.xmin), float(self.xmax))
                    if (self.xmin is not None and self.xmax is not None and self.xmax > self.xmin)
                    else None
                )
                xs_fit, ys_fit, eq_str = fit_table_curve(raw_xs, raw_ys, mode=eff_fit, x_range=xr_arg)
            else:
                xs_fit = []
                ys_fit = []
                for xv, yv in zip(raw_xs, raw_ys):
                    try:
                        fx_v, fy_v = float(xv), float(yv)
                        if math.isfinite(fx_v) and math.isfinite(fy_v):
                            xs_fit.append(fx_v)
                            ys_fit.append(fy_v)
                    except (TypeError, ValueError):
                        continue

            raw_alpha = float(fill_alpha) if fill_alpha is not None else 0.12
            eff_fill = 0.0 if fill is False else max(0.0, min(0.85, raw_alpha))
            self._series.append(
                _PlotSeries(
                    x_or_source=xs_fit,
                    y_opt=ys_fit,
                    label=label or y_col_name,
                    color=color,
                    linewidth=float(linewidth),
                    linestyle=linestyle,
                    marker=marker,
                    fill_alpha=eff_fill,
                    max_points=max_points,
                    source_table_id=tbl_id,
                    source_x_col=x_col_name,
                    source_y_col=y_col_name,
                    table_fit=eff_fit,
                    show_equation=bool(show_equation),
                    table_equation=eq_str,
                )
            )
            return self

        if (
            y is None
            and getattr(x_or_y, "kind", None) in ("tex", "tex_calculator")
            and hasattr(x_or_y, "fn_definitions")
        ):
            fn_defs = x_or_y.fn_definitions
            seq_defs = getattr(x_or_y, "sequences", {})
            poly_defs = getattr(x_or_y, "polygons", {})
            pt_defs = getattr(x_or_y, "points", {})
            if not fn_defs and not seq_defs and not poly_defs and not pt_defs:
                raise ValueError(
                    "Cannot plot a Tex visual with no function, sequence, or geometry definitions."
                )
            palette = [color] if isinstance(color, str) else []
            added_idx = 0

            # 1. Continuous functions f(x) = ...
            if fn_defs:
                sx0 = float(self.xmin) if self.xmin is not None else -5.0
                sx1 = float(self.xmax) if self.xmax is not None else 5.0
                if sx1 <= sx0:
                    sx0, sx1 = -5.0, 5.0
                n_samples = 200
                raw_alpha = float(fill_alpha) if fill_alpha is not None else 0.10
                eff_fill = 0.0 if fill is False else max(0.0, min(0.85, raw_alpha))
                for fn_name, (var_name, expr_str, fn_cb) in fn_defs.items():
                    if label and label in fn_defs and fn_name != label:
                        continue
                    xs_fn: list[float] = []
                    ys_fn: list[float] = []
                    for si in range(n_samples):
                        xv = sx0 + (sx1 - sx0) * (si / (n_samples - 1))
                        try:
                            yv = float(fn_cb(xv))
                        except Exception:
                            continue
                        if math.isfinite(yv):
                            xs_fn.append(round(xv, 6))
                            ys_fn.append(round(yv, 6))
                    c_pick = palette[added_idx % len(palette)] if palette else None
                    added_idx += 1
                    self._series.append(
                        _PlotSeries(
                            x_or_source=xs_fn,
                            y_opt=ys_fn,
                            label=(label if (label and len(fn_defs) == 1) else f"{fn_name}({var_name})"),
                            color=c_pick,
                            linewidth=float(linewidth),
                            linestyle=linestyle,
                            marker=marker,
                            fill_alpha=eff_fill,
                            max_points=max_points,
                            source_tex_id=str(x_or_y.id),
                            source_fn_name=str(fn_name),
                            tex_expr=str(expr_str),
                            tex_var=str(var_name),
                        )
                    )

            # 2. Discrete sequences u_n / u_{n+1}
            if seq_defs:
                n_lo = max(0, int(math.floor(self.xmin))) if self.xmin is not None else 0
                n_hi = max(n_lo + 1, int(math.ceil(self.xmax))) if self.xmax is not None else 12
                # Extend far enough to cover any sampled terms like u_{15}
                for _, sx, _ in getattr(x_or_y, "sample_points", lambda: [])():
                    n_hi = max(n_hi, int(round(sx)))
                n_hi = min(n_lo + 80, n_hi)
                for seq_name, (_expr_str, seq_cb) in seq_defs.items():
                    xs_sq: list[float] = []
                    ys_sq: list[float] = []
                    for k in range(n_lo, n_hi + 1):
                        try:
                            yv = float(seq_cb(k))
                        except Exception:
                            continue
                        if math.isfinite(yv):
                            xs_sq.append(float(k))
                            ys_sq.append(round(yv, 6))
                    c_pick = palette[added_idx % len(palette)] if palette else None
                    added_idx += 1
                    self._series.append(
                        _PlotSeries(
                            x_or_source=xs_sq,
                            y_opt=ys_sq,
                            label=label or f"{seq_name}_n",
                            color=c_pick,
                            linewidth=max(1.8, float(linewidth) * 0.85),
                            linestyle="dashed" if linestyle == "solid" else linestyle,
                            marker=marker or "circle",
                            fill_alpha=0.0,
                            max_points=max_points,
                            source_tex_id=str(x_or_y.id),
                            source_fn_name=str(seq_name),
                        )
                    )

            # 3. 2D Polygons / Triangles (\triangle ABC) or standalone points (A=(x,y))
            if poly_defs:
                for poly_name, verts in poly_defs.items():
                    xs_p = [float(v[1]) for v in verts] + [float(verts[0][1])]
                    ys_p = [float(v[2]) for v in verts] + [float(verts[0][2])]
                    c_pick = palette[added_idx % len(palette)] if palette else None
                    added_idx += 1
                    self._series.append(
                        _PlotSeries(
                            x_or_source=xs_p,
                            y_opt=ys_p,
                            label=label or f"△{poly_name}",
                            color=c_pick,
                            linewidth=max(2.4, float(linewidth)),
                            linestyle="solid",
                            marker=marker or "circle",
                            fill_alpha=0.0,
                            max_points=max_points,
                            source_tex_id=str(x_or_y.id),
                            source_fn_name=str(poly_name),
                        )
                    )
                    # Add translucent polygon fill via Threshold!
                    self.threshold(
                        polygon=[(float(v[1]), float(v[2])) for v in verts],
                        color=c_pick or "#38bdf8",
                        fill=True,
                        fill_alpha=0.14,
                        linestyle="none",
                        show_label=False,
                    )
            elif pt_defs and not fn_defs and not seq_defs:
                xs_pt = [float(p[0]) for p in pt_defs.values()]
                ys_pt = [float(p[1]) for p in pt_defs.values()]
                c_pick = palette[added_idx % len(palette)] if palette else None
                self._series.append(
                    _PlotSeries(
                        x_or_source=xs_pt,
                        y_opt=ys_pt,
                        label=label or "Points",
                        color=c_pick,
                        linewidth=0.0,
                        linestyle="solid",
                        marker="circle",
                        fill_alpha=0.0,
                        max_points=max_points,
                        source_tex_id=str(x_or_y.id),
                        source_fn_name="Points",
                    )
                )
            return self

        raw_alpha = (
            float(fill_alpha)
            if fill_alpha is not None
            else (0.52 if self.stack is not None else 0.12)
        )
        eff_fill = (
            0.0
            if fill is False
            else (
                max(0.16, raw_alpha)
                if fill is True
                else raw_alpha
            )
        )
        self._series.append(
            _PlotSeries(
                x_or_source=x_or_y,
                y_opt=y,
                label=label,
                color=color,
                linewidth=float(linewidth),
                linestyle=linestyle,
                marker=marker,
                fill_alpha=eff_fill,
                max_points=max_points,
            )
        )
        return self

    def stackplot(
        self,
        x_or_data: Any,
        *ys: Any,
        x: Sequence[float] | None = None,
        labels: Sequence[str] | None = None,
        colors: Sequence[str] | None = None,
        color: str | Sequence[str] | None = None,
        baseline: str = "zero",
        stack: bool | str | None = None,
        linewidth: float = 2.0,
        linestyle: str = "solid",
        fill_alpha: float = 0.52,
        max_points: int = 120,
        unit: str | None = None,
        precision: int | None = None,
        xlabel: str | None = None,
        ylabel: str | None = None,
        card_title: str | None = None,
    ) -> Plot:
        """Append one or more stacked area series to this `Plot` (`stack='normal' | 'percent' | 'sym'`)."""
        eff_stack = normalize_plot_stack(stack if stack is not None else baseline)
        self.stack = eff_stack or "normal"
        if unit is not None:
            self.unit = str(unit)
        if precision is not None:
            self.precision = precision
        if xlabel is not None:
            self.xlabel = xlabel
        if ylabel is not None:
            self.ylabel = ylabel
        if card_title is not None:
            self.label = card_title

        pal = (
            list(colors)
            if colors is not None
            else (
                list(color)
                if isinstance(color, Sequence) and not isinstance(color, str)
                else None
            )
        )
        single_col = color if isinstance(color, str) else None

        if isinstance(x_or_data, Mapping) and not ys:
            self._ingest_initial_or_dict(
                x_or_data,
                None,
                explicit_x=x,
                label="",
                color=pal if pal is not None else single_col,
                linewidth=linewidth,
                linestyle=linestyle,
                marker=None,
                fill=True,
                fill_alpha=fill_alpha,
                max_points=max_points,
            )
            return self

        if callable(x_or_data) and not ys:
            self._ingest_initial_or_dict(
                x_or_data,
                None,
                explicit_x=x,
                label=labels[0] if labels else "",
                color=pal if pal is not None else single_col,
                linewidth=linewidth,
                linestyle=linestyle,
                marker=None,
                fill=True,
                fill_alpha=fill_alpha,
                max_points=max_points,
            )
            return self

        def _is_2d_seq(obj: Any) -> bool:
            if isinstance(obj, (str, bytes, Mapping)) or callable(obj) or isinstance(obj, Iterator):
                return False
            if hasattr(obj, "tolist"):
                obj = obj.tolist()
            if not isinstance(obj, Sequence) or len(obj) == 0:
                return False
            first = obj[0]
            return isinstance(first, Iterable) and not isinstance(first, (str, bytes)) and not _is_scalar_number(first)

        if not ys:
            if _is_2d_seq(x_or_data):
                raw_mat = x_or_data.tolist() if hasattr(x_or_data, "tolist") else list(x_or_data)
                xs_shared = _to_float_list(x) if x is not None else None
                ys_list = list(raw_mat)
            else:
                xs_shared = _to_float_list(x) if x is not None else None
                ys_list = [x_or_data]
        elif len(ys) == 1 and _is_2d_seq(ys[0]):
            xs_shared = _to_float_list(x_or_data)
            raw_mat = ys[0].tolist() if hasattr(ys[0], "tolist") else list(ys[0])
            ys_list = list(raw_mat)
        else:
            xs_shared = _to_float_list(x_or_data)
            ys_list = list(ys)

        for idx_s, y_seq in enumerate(ys_list):
            lbl_i = labels[idx_s] if (labels is not None and idx_s < len(labels)) else ""
            col_i = pal[idx_s % len(pal)] if pal is not None else single_col
            if xs_shared is not None:
                self.plot(
                    xs_shared,
                    y_seq,
                    label=lbl_i,
                    color=col_i,
                    linewidth=linewidth,
                    linestyle=linestyle,
                    fill=True,
                    fill_alpha=fill_alpha,
                    max_points=max_points,
                )
            else:
                self.plot(
                    y_seq,
                    label=lbl_i,
                    color=col_i,
                    linewidth=linewidth,
                    linestyle=linestyle,
                    fill=True,
                    fill_alpha=fill_alpha,
                    max_points=max_points,
                )
        return self

    def fill_between(
        self,
        x_or_source: Any,
        y1: Any = None,
        y2: Any = 0.0,
        *,
        where: Any = None,
        interpolate: bool = True,
        label: str = "",
        color: str | None = None,
        alpha: float = 0.22,
        linewidth: float = 0.0,
        linestyle: str = "solid",
        xlabel: str | None = None,
        ylabel: str | None = None,
        card_title: str | None = None,
    ) -> Plot:
        """Shade a vertical region between `y1(x)` and `y2(x)` (default `0.0`) on this `Plot` (chainable)."""
        if xlabel is not None:
            self.xlabel = xlabel
        if ylabel is not None:
            self.ylabel = ylabel
        if card_title is not None:
            self.label = card_title
        eff_col = color
        if eff_col is None and self._series and self._series[-1].color:
            eff_col = self._series[-1].color
        self._bands.append(
            _PlotBand(
                axis="x",
                c_or_source=x_or_source,
                v1_raw=y1,
                v2_raw=y2,
                where_raw=where,
                interpolate=bool(interpolate),
                label=label,
                color=eff_col,
                alpha=alpha,
                linewidth=linewidth,
                linestyle=linestyle,
            )
        )
        return self

    def fill_betweenx(
        self,
        y_or_source: Any,
        x1: Any = None,
        x2: Any = 0.0,
        *,
        where: Any = None,
        interpolate: bool = True,
        label: str = "",
        color: str | None = None,
        alpha: float = 0.22,
        linewidth: float = 0.0,
        linestyle: str = "solid",
        xlabel: str | None = None,
        ylabel: str | None = None,
        card_title: str | None = None,
    ) -> Plot:
        """Shade a horizontal region between `x1(y)` and `x2(y)` (default `0.0`) on this `Plot` (chainable)."""
        if xlabel is not None:
            self.xlabel = xlabel
        if ylabel is not None:
            self.ylabel = ylabel
        if card_title is not None:
            self.label = card_title
        eff_col = color
        if eff_col is None and self._series and self._series[-1].color:
            eff_col = self._series[-1].color
        self._bands.append(
            _PlotBand(
                axis="y",
                c_or_source=y_or_source,
                v1_raw=x1,
                v2_raw=x2,
                where_raw=where,
                interpolate=bool(interpolate),
                label=label,
                color=eff_col,
                alpha=alpha,
                linewidth=linewidth,
                linestyle=linestyle,
            )
        )
        return self

    @property
    def is_dynamic(self) -> bool:
        return any(s.is_dynamic for s in self._series) or any(b.is_dynamic for b in self._bands)

    def reset_cursor(self) -> None:
        for s in self._series:
            s.reset_cursor()
        for b in self._bands:
            b.reset_cursor()

    def evaluate_tick_update(
        self,
        t: float,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        series_data: list[dict[str, list[float]]] = []
        for s in self._series:
            xs, ys = s.evaluate_xy(t, step_index=step_index)
            series_data.append({"x": xs, "y": ys})
        out: dict[str, Any] = {"id": self.id, "series_data": series_data}
        if self._bands:
            out["bands_data"] = [b.evaluate_band(t, step_index=step_index) for b in self._bands]
        return out

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any],
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        resolved = resolve_cell_style(theme_dict, self._style_overrides, self.color)
        series_specs: list[dict[str, Any]] = []
        band_specs: list[dict[str, Any]] = []

        for s in self._series:
            frames: list[dict[str, list[float]]] | None = None
            if bake_duration is not None and s.is_dynamic:
                s.reset_cursor()
                n_frames = max(1, int(round(bake_duration * fps)))
                frames = []
                for i in range(n_frames):
                    fx_s, fy_s = s.evaluate_xy(i / fps, step_index=i)
                    frames.append({"x": fx_s, "y": fy_s})
                xs, ys = frames[0]["x"], frames[0]["y"]
            else:
                xs, ys = s.evaluate_xy(t, step_index=step_index)

            sr_dict: dict[str, Any] = {
                "label": s.label,
                "x": xs,
                "y": ys,
                "color": s.color,
                "linewidth": s.linewidth,
                "linestyle": s.linestyle,
                "marker": s.marker,
                "fill_alpha": s.fill_alpha,
                "frames": frames,
            }
            if s.source_tex_id is not None:
                sr_dict["source_tex_id"] = s.source_tex_id
                sr_dict["source_fn_name"] = s.source_fn_name
                sr_dict["tex_expr"] = s.tex_expr
                sr_dict["tex_var"] = s.tex_var
            if s.source_table_id is not None:
                sr_dict["source_table_id"] = s.source_table_id
                sr_dict["source_x_col"] = s.source_x_col
                sr_dict["source_y_col"] = s.source_y_col
                sr_dict["table_fit"] = s.table_fit
                sr_dict["show_equation"] = s.show_equation
                if s.table_equation:
                    sr_dict["table_equation"] = s.table_equation
            series_specs.append(sr_dict)

        for b in self._bands:
            b_frames: list[dict[str, Any]] | None = None
            if bake_duration is not None and b.is_dynamic:
                b.reset_cursor()
                n_frames = max(1, int(round(bake_duration * fps)))
                b_frames = [b.evaluate_band(i / fps, step_index=i) for i in range(n_frames)]
                cur_b = b_frames[0]
            else:
                cur_b = b.evaluate_band(t, step_index=step_index)

            band_specs.append(
                {
                    "axis": b.axis,
                    "label": b.label,
                    "c": cur_b["c"],
                    "v1": cur_b["v1"],
                    "v2": cur_b["v2"],
                    "where": cur_b["where"],
                    "interpolate": b.interpolate,
                    "color": b.color,
                    "alpha": b.alpha,
                    "linewidth": b.linewidth,
                    "linestyle": b.linestyle,
                    "frames": b_frames,
                }
            )

        band_equiv = []
        for bs in band_specs:
            if bs["c"]:
                if bs["axis"] == "y":
                    band_equiv.append({"x": bs["v1"], "y": bs["c"]})
                    band_equiv.append({"x": bs["v2"], "y": bs["c"]})
                else:
                    band_equiv.append({"x": bs["c"], "y": bs["v1"]})
                    band_equiv.append({"x": bs["c"], "y": bs["v2"]})

        if self.stack is not None:
            bands_st = compute_stacked_bands(series_specs, self.stack)
            equiv_for_th = (
                [{"x": b["x"], "y": b["lower"]} for b in bands_st]
                + [{"x": b["x"], "y": b["upper"]} for b in bands_st]
                + band_equiv
            )
            compiled_th = self.compile_thresholds_for_series(equiv_for_th or series_specs)
        else:
            compiled_th = self.compile_thresholds_for_series(list(series_specs) + band_equiv)

        bx0_s, bx1_s, by0_s, by1_s = compute_axis2d_bounds(
            list(series_specs) + band_equiv,
            self.xlim,
            self.ylim,
            xmin=self.xmin,
            xmax=self.xmax,
            ymin=self.ymin,
            ymax=self.ymax,
            xscale_spec=self._xscale_spec,
            yscale_spec=self._yscale_spec,
        )
        compiled_xs = compile_axis_scale(self._xscale_spec, bx0_s, bx1_s)
        compiled_ys = compile_axis_scale(self._yscale_spec, by0_s, by1_s)

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "stack": self.stack,
            "unit": self.unit,
            "precision": self.precision,
            "label": self.label,
            "xlabel": self.xlabel,
            "ylabel": self.ylabel,
            "xscale": self.xscale,
            "yscale": self.yscale,
            "xscale_spec": compiled_xs,
            "yscale_spec": compiled_ys,
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "xstep": self.xstep,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "ystep": self.ystep,
            "grid": self.grid,
            "legend": self.legend,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": resolved,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "thresholds": compiled_th,
            "bands": band_specs,
            "series": series_specs,
        }


def plot(
    x_or_y: Any = None,
    y: Any = None,
    z: Any = None,
    **kwargs: Any,
) -> Any:
    """Top-level convenience constructor: returns `Plot` (2D) or auto-detects `Plot3D` when `z` is provided."""
    from .plot3d import Plot3D, is_3d_series_dict

    if z is not None or is_3d_series_dict(x_or_y):
        return Plot3D(x_or_y, y, z, **kwargs)
    return Plot(x_or_y, y, **kwargs)


def semilogx(
    x_or_y: Any = None,
    y: Any = None,
    *,
    base: float = 10.0,
    **kwargs: Any,
) -> Plot:
    """Create a `Plot` with a logarithmic X axis (`base=10` or e.g. `base=2` for doubling steps)."""
    kwargs["xscale"] = ("log", float(base))
    return Plot(x_or_y, y, **kwargs)


def semilogy(
    x_or_y: Any = None,
    y: Any = None,
    *,
    base: float = 10.0,
    **kwargs: Any,
) -> Plot:
    """Create a `Plot` with a logarithmic Y axis (`base=10` or e.g. `base=2` for doubling steps)."""
    kwargs["yscale"] = ("log", float(base))
    return Plot(x_or_y, y, **kwargs)


def loglog(
    x_or_y: Any = None,
    y: Any = None,
    *,
    basex: float = 10.0,
    basey: float = 10.0,
    base: float | None = None,
    **kwargs: Any,
) -> Plot:
    """Create a `Plot` with logarithmic X and Y axes (`basex`, `basey`, or shared `base`)."""
    bx = float(base if base is not None else basex)
    by = float(base if base is not None else basey)
    kwargs["xscale"] = ("log", bx)
    kwargs["yscale"] = ("log", by)
    return Plot(x_or_y, y, **kwargs)


def axhline(y: float = 0.0, xmin: Any = None, xmax: Any = None, *, label: str = "", show_label: bool = True, in_legend: bool = False, color: str = "#94a3b8", linestyle: str = "dashed", linewidth: float = 1.6, alpha: float = 0.90, **plot_kwargs: Any) -> Plot:
    """Create a standalone `Plot` with an infinite horizontal reference line at `y`."""
    return Plot(**plot_kwargs).axhline(y, xmin, xmax, label=label, show_label=show_label, in_legend=in_legend, color=color, linestyle=linestyle, linewidth=linewidth, alpha=alpha)


def axvline(x: float = 0.0, ymin: Any = None, ymax: Any = None, *, label: str = "", show_label: bool = True, in_legend: bool = False, color: str = "#94a3b8", linestyle: str = "dashed", linewidth: float = 1.6, alpha: float = 0.90, **plot_kwargs: Any) -> Plot:
    """Create a standalone `Plot` with an infinite vertical reference line at `x`."""
    return Plot(**plot_kwargs).axvline(x, ymin, ymax, label=label, show_label=show_label, in_legend=in_legend, color=color, linestyle=linestyle, linewidth=linewidth, alpha=alpha)


def axline(xy1: tuple[float, float] | Sequence[float], xy2: tuple[float, float] | Sequence[float] | None = None, *, slope: float | None = None, label: str = "", show_label: bool = True, in_legend: bool = False, color: str = "#10b981", linestyle: str = "dashed", linewidth: float = 1.8, alpha: float = 0.92, **plot_kwargs: Any) -> Plot:
    """Create a standalone `Plot` with an infinite line through `xy1` & `xy2`, or `xy1` + `slope`."""
    return Plot(**plot_kwargs).axline(xy1, xy2, slope=slope, label=label, show_label=show_label, in_legend=in_legend, color=color, linestyle=linestyle, linewidth=linewidth, alpha=alpha)


def hlines(y: float | Sequence[float], xmin: Any, xmax: Any, *, label: str = "", show_label: bool = True, in_legend: bool = False, color: str = "#f59e0b", linestyle: str = "solid", linewidth: float = 2.0, alpha: float = 0.92, **plot_kwargs: Any) -> Plot:
    """Create a standalone `Plot` with horizontal segments / rays `(y, xmin, xmax)`."""
    return Plot(**plot_kwargs).hlines(y, xmin, xmax, label=label, show_label=show_label, in_legend=in_legend, color=color, linestyle=linestyle, linewidth=linewidth, alpha=alpha)


def vlines(x: float | Sequence[float], ymin: Any, ymax: Any, *, label: str = "", show_label: bool = True, in_legend: bool = False, color: str = "#10b981", linestyle: str = "solid", linewidth: float = 2.0, alpha: float = 0.92, **plot_kwargs: Any) -> Plot:
    """Create a standalone `Plot` with vertical segments / rays `(x, ymin, ymax)`."""
    return Plot(**plot_kwargs).vlines(x, ymin, ymax, label=label, show_label=show_label, in_legend=in_legend, color=color, linestyle=linestyle, linewidth=linewidth, alpha=alpha)


def axhspan(ymin: Any, ymax: Any, *, label: str = "", show_label: bool = True, in_legend: bool = False, color: str = "#38bdf8", alpha: float = 0.16, linestyle: str = "dashed", linewidth: float = 1.2, **plot_kwargs: Any) -> Plot:
    """Create a standalone `Plot` with a shaded horizontal band `[ymin, ymax]`."""
    return Plot(**plot_kwargs).axhspan(ymin, ymax, label=label, show_label=show_label, in_legend=in_legend, color=color, alpha=alpha, linestyle=linestyle, linewidth=linewidth)


def axvspan(xmin: Any, xmax: Any, *, label: str = "", show_label: bool = True, in_legend: bool = False, color: str = "#a855f7", alpha: float = 0.16, linestyle: str = "dashed", linewidth: float = 1.2, **plot_kwargs: Any) -> Plot:
    """Create a standalone `Plot` with a shaded vertical band `[xmin, xmax]`."""
    return Plot(**plot_kwargs).axvspan(xmin, xmax, label=label, show_label=show_label, in_legend=in_legend, color=color, alpha=alpha, linestyle=linestyle, linewidth=linewidth)


def stackplot(
    x_or_data: Any = None,
    *ys: Any,
    x: Sequence[float] | None = None,
    labels: Sequence[str] | None = None,
    colors: Sequence[str] | None = None,
    color: str | Sequence[str] | None = None,
    baseline: str = "zero",
    stack: bool | str | None = None,
    linewidth: float = 2.0,
    linestyle: str = "solid",
    fill_alpha: float = 0.52,
    max_points: int = 120,
    unit: str = "",
    precision: int | None = None,
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xscale: str = "linear",
    yscale: str = "linear",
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
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    style: Mapping[str, Any] | None = None,
    size: tuple[int, int] = (840, 460),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
) -> Plot:
    """Create a Grafana-style stacked area `Plot` (`stack='normal' | 'percent' | 'sym'`)."""
    eff_stack = normalize_plot_stack(stack if stack is not None else baseline) or "normal"
    p = Plot(
        stack=eff_stack,
        unit=unit,
        precision=precision,
        card_title=card_title,
        xlabel=xlabel,
        ylabel=ylabel,
        xscale=xscale,
        yscale=yscale,
        xlim=xlim,
        ylim=ylim,
        xmin=xmin,
        xmax=xmax,
        xstep=xstep,
        ymin=ymin,
        ymax=ymax,
        ystep=ystep,
        grid=grid,
        legend=legend,
        description=description,
        title=title,
        subtitle=subtitle,
        theme=theme,
        style=style,
        size=size,
        fps=fps,
        toolbar=toolbar,
    )
    if x_or_data is not None or ys:
        p.stackplot(
            x_or_data,
            *ys,
            x=x,
            labels=labels,
            colors=colors,
            color=color,
            baseline=baseline,
            stack=eff_stack,
            linewidth=linewidth,
            linestyle=linestyle,
            fill_alpha=fill_alpha,
            max_points=max_points,
        )
    return p


def fill_between(
    x_or_source: Any = None,
    y1: Any = None,
    y2: Any = 0.0,
    *,
    where: Any = None,
    interpolate: bool = True,
    label: str = "",
    color: str | None = None,
    alpha: float = 0.22,
    linewidth: float = 0.0,
    linestyle: str = "solid",
    unit: str = "",
    precision: int | None = None,
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xscale: str = "linear",
    yscale: str = "linear",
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
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    style: Mapping[str, Any] | None = None,
    size: tuple[int, int] = (840, 460),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
) -> Plot:
    """Create a standalone `Plot` shading a vertical band between `y1(x)` and `y2(x)` (`fill_between`)."""
    p = Plot(
        unit=unit,
        precision=precision,
        card_title=card_title,
        xlabel=xlabel,
        ylabel=ylabel,
        xscale=xscale,
        yscale=yscale,
        xlim=xlim,
        ylim=ylim,
        xmin=xmin,
        xmax=xmax,
        xstep=xstep,
        ymin=ymin,
        ymax=ymax,
        ystep=ystep,
        grid=grid,
        legend=legend,
        description=description,
        title=title,
        subtitle=subtitle,
        theme=theme,
        style=style,
        size=size,
        fps=fps,
        toolbar=toolbar,
    )
    if x_or_source is not None:
        p.fill_between(
            x_or_source,
            y1,
            y2,
            where=where,
            interpolate=interpolate,
            label=label,
            color=color,
            alpha=alpha,
            linewidth=linewidth,
            linestyle=linestyle,
        )
    return p


def fill_betweenx(
    y_or_source: Any = None,
    x1: Any = None,
    x2: Any = 0.0,
    *,
    where: Any = None,
    interpolate: bool = True,
    label: str = "",
    color: str | None = None,
    alpha: float = 0.22,
    linewidth: float = 0.0,
    linestyle: str = "solid",
    unit: str = "",
    precision: int | None = None,
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xscale: str = "linear",
    yscale: str = "linear",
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
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    style: Mapping[str, Any] | None = None,
    size: tuple[int, int] = (840, 460),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
) -> Plot:
    """Create a standalone `Plot` shading a horizontal band between `x1(y)` and `x2(y)` (`fill_betweenx`)."""
    p = Plot(
        unit=unit,
        precision=precision,
        card_title=card_title,
        xlabel=xlabel,
        ylabel=ylabel,
        xscale=xscale,
        yscale=yscale,
        xlim=xlim,
        ylim=ylim,
        xmin=xmin,
        xmax=xmax,
        xstep=xstep,
        ymin=ymin,
        ymax=ymax,
        ystep=ystep,
        grid=grid,
        legend=legend,
        description=description,
        title=title,
        subtitle=subtitle,
        theme=theme,
        style=style,
        size=size,
        fps=fps,
        toolbar=toolbar,
    )
    if y_or_source is not None:
        p.fill_betweenx(
            y_or_source,
            x1,
            x2,
            where=where,
            interpolate=interpolate,
            label=label,
            color=color,
            alpha=alpha,
            linewidth=linewidth,
            linestyle=linestyle,
        )
    return p


def fill(
    x_or_poly: Any = None,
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
    card_title: str = "",
    xlabel: str = "",
    ylabel: str = "",
    xscale: str = "linear",
    yscale: str = "linear",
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
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    style: Mapping[str, Any] | None = None,
    size: tuple[int, int] = (840, 460),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
) -> Plot:
    """Create a standalone `Plot` containing one or more filled 2D polygons (`smooth`, `marker`, `icon` at centroid/vertex)."""
    p = Plot(
        card_title=card_title,
        xlabel=xlabel,
        ylabel=ylabel,
        xscale=xscale,
        yscale=yscale,
        xlim=xlim,
        ylim=ylim,
        xmin=xmin,
        xmax=xmax,
        xstep=xstep,
        ymin=ymin,
        ymax=ymax,
        ystep=ystep,
        grid=grid,
        legend=legend,
        description=description,
        title=title,
        subtitle=subtitle,
        theme=theme,
        style=style,
        size=size,
        fps=fps,
        toolbar=toolbar,
    )
    if x_or_poly is not None:
        p.fill(
            x_or_poly,
            y,
            color=color,
            alpha=alpha,
            linestyle=linestyle,
            linewidth=linewidth,
            edge_alpha=edge_alpha,
            smooth=smooth,
            label=label,
            show_label=show_label,
            in_legend=in_legend,
            icon=icon,
            icon_pos=icon_pos,
            icon_size=icon_size,
            marker=marker,
        )
    return p


def _compute_plot_bounds(cell: Mapping[str, Any]) -> tuple[float, float, float, float]:
    series_list = list(cell.get("series") or [])
    bands_list = cell.get("bands") or ()
    thresholds = cell.get("thresholds") or ()
    stack_mode = normalize_plot_stack(cell.get("stack"))

    band_equiv: list[dict[str, Any]] = []
    has_horiz_band = False
    for bs in bands_list:
        cs_b = bs.get("c") or []
        v1_b = bs.get("v1") or []
        v2_b = bs.get("v2") or []
        if cs_b and v1_b and v2_b:
            if bs.get("axis") == "y":
                has_horiz_band = True
                band_equiv.append({"x": v1_b, "y": cs_b})
                band_equiv.append({"x": v2_b, "y": cs_b})
            else:
                band_equiv.append({"x": cs_b, "y": v1_b})
                band_equiv.append({"x": cs_b, "y": v2_b})

    if stack_mode is None:
        bx0, bx1, by0, by1 = compute_axis2d_bounds(
            series_list + band_equiv,
            cell.get("xlim"),
            cell.get("ylim"),
            xmin=cell.get("xmin"),
            xmax=cell.get("xmax"),
            ymin=cell.get("ymin"),
            ymax=cell.get("ymax"),
            thresholds=thresholds,
            xscale_spec=cell.get("xscale_spec"),
            yscale_spec=cell.get("yscale_spec"),
        )
        if has_horiz_band and cell.get("xlim") is None:
            span_x = max(1e-9, bx1 - bx0)
            if cell.get("xmin") is None:
                bx0 -= span_x * 0.05
            if cell.get("xmax") is None:
                bx1 += span_x * 0.05
        elif not series_list and not band_equiv and thresholds and cell.get("xlim") is None:
            span_x = max(1e-9, bx1 - bx0)
            if cell.get("xmin") is None:
                bx0 -= span_x * 0.08
            if cell.get("xmax") is None:
                bx1 += span_x * 0.08
            if cell.get("ylim") is None:
                span_y = max(1e-9, by1 - by0)
                if cell.get("ymin") is None:
                    by0 -= span_y * 0.06
                if cell.get("ymax") is None:
                    by1 += span_y * 0.06
        return (bx0, bx1, by0, by1)

    bands = compute_stacked_bands(series_list, stack_mode)
    equiv = (
        [{"x": b["x"], "y": b["lower"]} for b in bands if b["x"]]
        + [{"x": b["x"], "y": b["upper"]} for b in bands if b["x"]]
        + band_equiv
    )
    bx0, bx1, by0, by1 = compute_axis2d_bounds(
        equiv or series_list,
        cell.get("xlim"),
        cell.get("ylim"),
        xmin=cell.get("xmin"),
        xmax=cell.get("xmax"),
        ymin=cell.get("ymin"),
        ymax=cell.get("ymax"),
        thresholds=thresholds,
    )
    if (
        stack_mode == "percent"
        and cell.get("ylim") is None
        and cell.get("ymin") is None
        and cell.get("ymax") is None
        and not thresholds
    ):
        return (bx0, bx1, 0.0, 100.0)
    return (bx0, bx1, by0, by1)


# --- Modular Renderers for `kind == "plot"` ---


def _draw_dashed_polyline_pillow(
    draw: ImageDraw.ImageDraw,
    pts: list[tuple[float, float]],
    color: tuple[int, int, int, int],
    width: int,
    linestyle: str,
    s: float,
) -> None:
    if len(pts) < 2:
        return
    if linestyle == "solid":
        draw.line(pts, fill=color, width=width, joint="curve")
        return

    dash_len = (7.0 if linestyle == "dashed" else 2.2) * s
    gap_len = (5.0 if linestyle == "dashed" else 4.0) * s
    cycle = dash_len + gap_len
    dist_acc = 0.0

    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if seg_len < 1e-6:
            continue
        ux, uy = (x1 - x0) / seg_len, (y1 - y0) / seg_len
        pos = 0.0
        while pos < seg_len - 1e-6:
            phase = (dist_acc + pos) % cycle
            if phase < dash_len - 1e-6:
                step = min(dash_len - phase, seg_len - pos)
                if step > 1e-4:
                    sx0, sy0 = x0 + ux * pos, y0 + uy * pos
                    sx1, sy1 = x0 + ux * (pos + step), y0 + uy * (pos + step)
                    draw.line([(sx0, sy0), (sx1, sy1)], fill=color, width=width)
                pos += max(step, 1e-4)
            else:
                rem_gap = cycle - phase if (cycle - phase) > 1e-6 else gap_len
                pos += max(min(rem_gap, seg_len - pos), 1e-4)
        dist_acc += seg_len


def _pack_legend_rows(
    series_list: list[dict[str, Any]],
    cs: dict[str, Any],
    is_rev: bool,
    avail_w: float,
    measure_label: Callable[[str], float],
    swatch_plus_gap: float,
    item_gap: float,
) -> list[list[tuple[str, str, str, float]]]:
    """Wrap `(label, color_hex, linestyle, item_w)` items across rows without overflowing `avail_w`."""
    rows: list[list[tuple[str, str, str, float]]] = []
    cur_row: list[tuple[str, str, str, float]] = []
    cur_w = 0.0
    max_w = max(60.0, avail_w)

    for idx, sr in enumerate(series_list):
        s_lbl = str(sr.get("label", "")).strip()
        if not s_lbl:
            continue
        s_col = (
            str(cs["reverse_ink"])
            if (is_rev and idx == 0 and not sr.get("color"))
            else pick_series_color(sr.get("color"), idx, str(cs["accent"]))
        )
        ls = str(sr.get("linestyle", "solid"))
        item_w = swatch_plus_gap + measure_label(s_lbl)
        needed = item_w if not cur_row else (item_gap + item_w)
        if cur_row and (cur_w + needed) > max_w:
            rows.append(cur_row)
            cur_row = [(s_lbl, s_col, ls, item_w)]
            cur_w = item_w
        else:
            cur_row.append((s_lbl, s_col, ls, item_w))
            cur_w += needed

    if cur_row:
        rows.append(cur_row)
    return rows


def _truncate_text_pillow(
    tdraw: ImageDraw.ImageDraw,
    text: str,
    font: Any,
    max_w: float,
) -> str:
    if max_w <= 12 or tdraw.textlength(text, font=font) <= max_w:
        return text
    ell = "…"
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if tdraw.textlength(text[:mid] + ell, font=font) <= max_w:
            lo = mid
        else:
            hi = mid - 1
    return (text[:lo] + ell) if lo > 0 else ell


def _render_plot_pillow(
    tdraw: ImageDraw.ImageDraw,
    cell: dict[str, Any],
    cs: dict[str, Any],
    cw_i: int,
    ch_i: int,
    rw: float,
    rh: float,
    fscale: float,
    s: float,
    helpers: dict[str, Any],
) -> None:
    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    is_mono = cs["variant"] == "text"
    is_rev = cs["variant"] == "reverse"

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    series_list = cell.get("series", [])
    bands_list = cell.get("bands") or []
    leg_mode = normalize_legend_pos(cell.get("legend", True))
    thresholds = cell.get("thresholds") or []
    leg_items_all = (
        list(series_list)
        + [
            {
                "label": bs.get("label", ""),
                "color": bs.get("color"),
                "linestyle": bs.get("linestyle", "solid"),
            }
            for bs in bands_list
            if str(bs.get("label", "")).strip()
        ]
        + [
            {"label": th.get("label", ""), "color": th.get("color"), "linestyle": th.get("linestyle", "dashed")}
            for th in thresholds
            if th.get("in_legend") and str(th.get("label", "")).strip()
        ]
    )
    has_any_lbl = any(str(sr.get("label", "")).strip() for sr in leg_items_all)
    eff_leg = leg_mode if has_any_lbl else "none"

    label = str(cell.get("label", "")).strip()
    is_dyn = bool(cell.get("dynamic"))
    has_header = bool(label) or is_dyn
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()

    ink_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = cs["reverse_ink"] if is_rev else cs["text"]
    txt_op = float(cs["text_opacity"])

    f_hdr = load_font(int(round(14.0 * fscale * s)), bold=True, mono=is_mono)
    f_leg = load_font(int(round(11.5 * fscale * s)), bold=True, mono=is_mono)
    f_tick = load_font(int(round(11.0 * fscale * s)), bold=False, mono=is_mono)
    f_axis = load_font(int(round(12.0 * fscale * s)), bold=True, mono=is_mono)

    pad_x = 20.0 * s
    badge_reserve = (72.0 if is_mono else 28.0) * s if is_dyn else 0.0

    # 1. Bold top card title (clipped before live indicator so it never collides)
    if label:
        hdr_raw = f"┤ {label} ├" if is_mono else label
        hdr_fit = _truncate_text_pillow(
            tdraw, hdr_raw, f_hdr, cw_i - pad_x * 2.0 - badge_reserve
        )
        tdraw.text(
            (pad_x, 13.0 * fscale * s),
            hdr_fit,
            fill=rgba(txt_hex, txt_op),
            font=f_hdr,
        )

    # 2. Wrap legend rows cleanly in dedicated top (under title) or bottom (under xlabel) band
    leg_avail_w = cw_i - pad_x * 2.0 - (
        badge_reserve if (eff_leg == "top" and not label) else 0.0
    )
    leg_rows = (
        _pack_legend_rows(
            leg_items_all,
            cs,
            is_rev,
            leg_avail_w,
            lambda lbl: tdraw.textlength(lbl, font=f_leg),
            19.0 * fscale * s,
            16.0 * fscale * s,
        )
        if eff_leg != "none"
        else []
    )
    leg_row_h = 18.0 * fscale * s

    if eff_leg == "top" and leg_rows:
        top_leg_y0 = (35.0 if label else 13.0) * fscale * s
        top_pad = top_leg_y0 + len(leg_rows) * leg_row_h + 8.0 * fscale * s
    else:
        top_leg_y0 = 0.0
        top_pad = (38.0 if has_header else 18.0) * fscale * s

    axes_bot_h = (44.0 if xlabel else 26.0) * fscale * s
    if eff_leg == "bottom" and leg_rows:
        bot_pad = axes_bot_h + len(leg_rows) * leg_row_h + 10.0 * fscale * s
    else:
        bot_pad = (46.0 if xlabel else 30.0) * fscale * s

    # 3. Dynamic collision-free left & right margins based on actual tick widths
    xs_spec = cell.get("xscale_spec")
    ys_spec = cell.get("yscale_spec")
    x_min, x_max, y_min, y_max = _compute_plot_bounds(cell)
    est_ax_h = max(32.0 * s, ch_i - top_pad - bot_pad)
    if ys_spec and ys_spec.get("type", "linear") != "linear":
        vis_y_ticks, minor_y_ticks = compute_scale_ticks(
            y_min, y_max, max(3, int(est_ax_h / (52.0 * s))), spec=ys_spec, step=cell.get("ystep")
        )
    else:
        y_ticks = compute_axis_ticks(
            y_min,
            y_max,
            max(3, int(est_ax_h / (52.0 * s))),
            step=cell.get("ystep"),
            explicit_min=cell.get("ymin"),
        )
        vis_y_ticks = [yt for yt in y_ticks if y_min - 1e-9 <= yt <= y_max + 1e-9]
        minor_y_ticks = []
    max_ytick_w = max(
        (tdraw.textlength(format_scale_tick(yt, ys_spec), font=f_tick) for yt in vis_y_ticks),
        default=20.0 * s,
    )

    left_pad = (
        max(58.0 * fscale * s, 38.0 * fscale * s + max_ytick_w)
        if ylabel
        else max(44.0 * fscale * s, 22.0 * fscale * s + max_ytick_w)
    )
    est_ax_w = max(40.0 * s, cw_i - left_pad - 22.0 * fscale * s)
    if xs_spec and xs_spec.get("type", "linear") != "linear":
        vis_x_ticks, minor_x_ticks = compute_scale_ticks(
            x_min, x_max, max(3, int(est_ax_w / (85.0 * s))), spec=xs_spec, step=cell.get("xstep")
        )
    else:
        x_ticks = compute_axis_ticks(
            x_min,
            x_max,
            max(3, int(est_ax_w / (85.0 * s))),
            step=cell.get("xstep"),
            explicit_min=cell.get("xmin"),
        )
        vis_x_ticks = [xt for xt in x_ticks if x_min - 1e-9 <= xt <= x_max + 1e-9]
        minor_x_ticks = []
    half_last_xw = (
        0.5 * tdraw.textlength(format_scale_tick(vis_x_ticks[-1], xs_spec), font=f_tick)
        if vis_x_ticks
        else 0.0
    )
    right_pad = max(22.0 * fscale * s, half_last_xw + 14.0 * s)

    ax_x = left_pad
    ax_y = top_pad
    ax_w = max(40.0 * s, cw_i - left_pad - right_pad)
    ax_h = max(32.0 * s, ch_i - top_pad - bot_pad)

    def to_px_x(xv: float) -> float:
        fr = scale_fraction(xv, x_min, x_max, xs_spec)
        return ax_x + (fr if fr is not None else 0.0) * ax_w

    def to_px_y(yv: float) -> float:
        fr = scale_fraction(yv, y_min, y_max, ys_spec)
        return ax_y + ax_h - (fr if fr is not None else 0.0) * ax_h

    grid_rgba = rgba(ink_hex, 0.16)
    minor_grid_rgba = rgba(ink_hex, 0.07)
    spine_rgba = rgba(ink_hex, 0.36)
    show_grid = bool(cell.get("grid", True))

    if show_grid:
        for myt in minor_y_ticks:
            py = to_px_y(myt)
            tdraw.line([(ax_x, py), (ax_x + ax_w, py)], fill=minor_grid_rgba, width=max(1, int(round(s))))
        for mxt in minor_x_ticks:
            px = to_px_x(mxt)
            tdraw.line([(px, ax_y), (px, ax_y + ax_h)], fill=minor_grid_rgba, width=max(1, int(round(s))))

    y_lbl_stride = max(1, math.ceil(len(vis_y_ticks) / max(2, int(ax_h / (18.0 * s)))))
    for y_i, yt in enumerate(vis_y_ticks):
        py = to_px_y(yt)
        if show_grid:
            tdraw.line(
                [(ax_x, py), (ax_x + ax_w, py)],
                fill=grid_rgba,
                width=max(1, int(round(s))),
            )
        if y_i % y_lbl_stride == 0:
            tdraw.text(
                (ax_x - 8 * s, py),
                format_scale_tick(yt, ys_spec),
                fill=rgba(ink_hex, ink_op),
                font=f_tick,
                anchor="rm",
            )

    x_lbl_stride = max(1, math.ceil(len(vis_x_ticks) / max(2, int(ax_w / (38.0 * s)))))
    for x_i, xt in enumerate(vis_x_ticks):
        px = to_px_x(xt)
        if show_grid:
            tdraw.line(
                [(px, ax_y), (px, ax_y + ax_h)],
                fill=grid_rgba,
                width=max(1, int(round(s))),
            )
        if x_i % x_lbl_stride == 0:
            tdraw.text(
                (px, ax_y + ax_h + 7 * s),
                format_scale_tick(xt, xs_spec),
                fill=rgba(ink_hex, ink_op),
                font=f_tick,
                anchor="mt",
            )

    # L-spine
    tdraw.line(
        [(ax_x, ax_y), (ax_x, ax_y + ax_h), (ax_x + ax_w, ax_y + ax_h)],
        fill=spine_rgba,
        width=max(1, int(round(1.2 * s))),
    )

    if xlabel:
        tdraw.text(
            (ax_x + ax_w / 2.0, ax_y + ax_h + 25 * fscale * s),
            xlabel,
            fill=rgba(ink_hex, min(1.0, ink_op + 0.12)),
            font=f_axis,
            anchor="mt",
        )
    if ylabel:
        lbl_im = Image.new("RGBA", (int(round(ax_h)), int(round(24 * fscale * s))), (0, 0, 0, 0))
        ImageDraw.Draw(lbl_im).text(
            (lbl_im.width / 2.0, lbl_im.height / 2.0),
            ylabel,
            fill=rgba(ink_hex, min(1.0, ink_op + 0.12)),
            font=f_axis,
            anchor="mm",
        )
        rot = lbl_im.rotate(90, expand=True)
        dest_x = max(
            int(round(4 * s)),
            int(round(ax_x - 14.0 * fscale * s - max_ytick_w - rot.width)),
        )
        dest_y = int(round(ax_y + (ax_h - rot.height) / 2.0))
        tdraw._image.alpha_composite(rot, dest=(dest_x, dest_y))  # type: ignore[attr-defined]

    # Plot area sub-canvas so curves & vertical area fills clip cleanly to `[ax_x..ax_x+ax_w, ax_y..ax_y+ax_h]`
    pw_i = max(4, int(round(ax_w)))
    ph_i = max(4, int(round(ax_h)))
    plot_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))

    def to_local_x(xv: float) -> float:
        fr = scale_fraction(xv, x_min, x_max, xs_spec)
        return (fr if fr is not None else 0.0) * pw_i

    def to_local_y(yv: float) -> float:
        fr = scale_fraction(yv, y_min, y_max, ys_spec)
        return ph_i - (fr if fr is not None else 0.0) * ph_i

    if thresholds:
        plot_layer = render_thresholds_pillow_fills(
            plot_layer, thresholds, to_local_x, to_local_y, rgba
        )

    base_data_y = max(y_min, min(y_max, 0.0))
    base_local_y = to_local_y(base_data_y)
    stack_mode = normalize_plot_stack(cell.get("stack"))

    # Render fill_between & fill_betweenx bands underneath curves
    for b_idx, bs in enumerate(bands_list):
        b_col = pick_series_color(bs.get("color"), len(series_list) + b_idx, cs["accent"])
        b_alpha = float(bs.get("alpha", 0.22))
        polys_b = build_fill_between_polygons(
            str(bs.get("axis", "x")),
            bs.get("c") or (),
            bs.get("v1") or (),
            bs.get("v2") or (),
            bs.get("where"),
            bool(bs.get("interpolate", True)),
        )
        if polys_b and b_alpha > 0:
            band_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
            bdraw = ImageDraw.Draw(band_layer)
            for poly_xy in polys_b:
                pts_px = [(to_local_x(px), to_local_y(py)) for px, py in poly_xy]
                if len(pts_px) >= 3:
                    bdraw.polygon(pts_px, fill=rgba(b_col, b_alpha))
            plot_layer = Image.alpha_composite(plot_layer, band_layer)
        b_lw = float(bs.get("linewidth", 0.0))
        if b_lw > 0.0:
            pdraw_b = ImageDraw.Draw(plot_layer)
            lw_b_px = max(1, int(round(b_lw * s)))
            ls_b = str(bs.get("linestyle", "solid"))
            axis_b = str(bs.get("axis", "x"))
            cs_b = bs.get("c") or ()
            for bound_v in (bs.get("v1") or (), bs.get("v2") or ()):
                pts_edge = [
                    (to_local_x(float(bound_v[i])), to_local_y(float(cs_b[i])))
                    if axis_b == "y"
                    else (to_local_x(float(cs_b[i])), to_local_y(float(bound_v[i])))
                    for i in range(min(len(cs_b), len(bound_v)))
                ]
                if len(pts_edge) >= 2:
                    _draw_dashed_polyline_pillow(pdraw_b, pts_edge, rgba(b_col, 0.9), lw_b_px, ls_b, s)

    if stack_mode is not None:
        bands = compute_stacked_bands(series_list, stack_mode)
        for idx, (sr, band) in enumerate(zip(series_list, bands)):
            bx_arr = band["x"]
            bl_arr = band["lower"]
            bu_arr = band["upper"]
            if len(bx_arr) == 0:
                continue
            s_col = (
                cs["reverse_ink"]
                if (is_rev and idx == 0 and not sr.get("color"))
                else pick_series_color(sr.get("color"), idx, cs["accent"])
            )
            upper_pts = [(to_local_x(bx_arr[i]), to_local_y(bu_arr[i])) for i in range(len(bx_arr))]
            lower_pts = [(to_local_x(bx_arr[i]), to_local_y(bl_arr[i])) for i in range(len(bx_arr))]
            f_alpha = float(sr.get("fill_alpha", 0.52))
            if f_alpha > 0 and len(upper_pts) >= 2:
                area_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
                poly_pts = [*upper_pts, *reversed(lower_pts)]
                ImageDraw.Draw(area_layer).polygon(poly_pts, fill=rgba(s_col, f_alpha))
                plot_layer = Image.alpha_composite(plot_layer, area_layer)
            pdraw = ImageDraw.Draw(plot_layer)
            lw_px = max(1, int(round(float(sr.get("linewidth", 2.0)) * s)))
            _draw_dashed_polyline_pillow(
                pdraw,
                upper_pts,
                rgba(s_col, 1.0),
                lw_px,
                str(sr.get("linestyle", "solid")),
                s,
            )
    else:
        for idx, sr in enumerate(series_list):
            xs = sr.get("x", [])
            ys = sr.get("y", [])
            n = min(len(xs), len(ys))
            if n == 0:
                continue

            s_col = (
                cs["reverse_ink"]
                if (is_rev and idx == 0 and not sr.get("color"))
                else pick_series_color(sr.get("color"), idx, cs["accent"])
            )
            local_pts = []
            for i in range(n):
                xv_f, yv_f = float(xs[i]), float(ys[i])
                if not (math.isfinite(xv_f) and math.isfinite(yv_f)):
                    continue
                fx_r = scale_fraction(xv_f, x_min, x_max, xs_spec)
                fy_r = scale_fraction(yv_f, y_min, y_max, ys_spec)
                if fx_r is None or fy_r is None:
                    continue
                local_pts.append((fx_r * pw_i, ph_i - fy_r * ph_i))
            if not local_pts:
                continue

            fill_alpha = float(sr.get("fill_alpha", 0.12))
            if fill_alpha > 0 and len(local_pts) >= 2:
                min_py = min(p[1] for p in local_pts)
                poly_mask = Image.new("L", (pw_i, ph_i), 0)
                poly_pts = [
                    (local_pts[0][0], base_local_y),
                    *local_pts,
                    (local_pts[-1][0], base_local_y),
                ]
                ImageDraw.Draw(poly_mask).polygon(poly_pts, fill=255)

                # Build vertical gradient strip of height ph_i and resize
                grad_1d = Image.new("RGBA", (1, max(2, ph_i)), (0, 0, 0, 0))
                span_h = max(1.0, base_local_y - min_py)
                for gy in range(ph_i):
                    t_fade = 1.0 - max(0.0, min(1.0, (gy - min_py) / span_h))
                    grad_1d.putpixel((0, gy), rgba(s_col, fill_alpha * t_fade))
                grad_full = grad_1d.resize((pw_i, ph_i), resample=Image.Resampling.BILINEAR)

                area_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
                area_layer.paste(grad_full, (0, 0), mask=poly_mask)
                plot_layer = Image.alpha_composite(plot_layer, area_layer)

            pdraw = ImageDraw.Draw(plot_layer)
            lw_px = max(1, int(round(float(sr.get("linewidth", 2.4)) * s)))
            _draw_dashed_polyline_pillow(
                pdraw,
                local_pts,
                rgba(s_col, 1.0),
                lw_px,
                str(sr.get("linestyle", "solid")),
                s,
            )

            marker = sr.get("marker")
            if marker in ("circle", "dot"):
                mr = (3.5 if marker == "circle" else 2.8) * s
                center_fill = rgba(cs["accent"] if is_rev else "#0f172a", 1.0)
                for px, py in local_pts:
                    if marker == "circle":
                        pdraw.ellipse(
                            [px - mr, py - mr, px + mr, py + mr],
                            fill=center_fill,
                            outline=rgba(s_col, 1.0),
                            width=max(1, int(round(1.8 * s))),
                        )
                    else:
                        pdraw.ellipse(
                            [px - mr, py - mr, px + mr, py + mr], fill=rgba(s_col, 1.0)
                        )

    if thresholds:
        render_thresholds_pillow_overlays(
            plot_layer,
            thresholds,
            to_local_x,
            to_local_y,
            rgba,
            load_font,
            fscale,
            s,
            is_mono,
            _draw_dashed_polyline_pillow,
        )

    tdraw._image.alpha_composite(plot_layer, dest=(int(round(ax_x)), int(round(ax_y))))  # type: ignore[attr-defined]

    # Dedicated wrapped legend band (top under title, or bottom under xlabel)
    if leg_rows:
        base_leg_y = (
            top_leg_y0
            if eff_leg == "top"
            else (ax_y + ax_h + axes_bot_h)
        )
        sw_len = 14.0 * fscale * s
        sw_gap = 5.0 * fscale * s
        it_gap = 16.0 * fscale * s
        for r_i, row_items in enumerate(leg_rows):
            leg_cy = base_leg_y + (r_i + 0.5) * leg_row_h
            cur_x = pad_x
            for s_lbl, s_col, ls, item_w in row_items:
                _draw_dashed_polyline_pillow(
                    tdraw,
                    [(cur_x, leg_cy), (cur_x + sw_len, leg_cy)],
                    rgba(s_col, 1.0),
                    max(1, int(round(2.4 * s))),
                    ls,
                    s,
                )
                tdraw.text(
                    (cur_x + sw_len + sw_gap, leg_cy),
                    s_lbl,
                    fill=rgba(txt_hex, min(1.0, txt_op * 0.92)),
                    font=f_leg,
                    anchor="lm",
                )
                cur_x += item_w + it_gap


def _render_plot_svg(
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
    cell_font = html.escape(MONOSPACE_STACK if is_mono else cs["font"], quote=True)
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    series_list = cell.get("series", [])
    bands_list = cell.get("bands") or []
    leg_mode = normalize_legend_pos(cell.get("legend", True))
    thresholds = cell.get("thresholds") or []
    leg_items_all = (
        list(series_list)
        + [
            {
                "label": bs.get("label", ""),
                "color": bs.get("color"),
                "linestyle": bs.get("linestyle", "solid"),
            }
            for bs in bands_list
            if str(bs.get("label", "")).strip()
        ]
        + [
            {"label": th.get("label", ""), "color": th.get("color"), "linestyle": th.get("linestyle", "dashed")}
            for th in thresholds
            if th.get("in_legend") and str(th.get("label", "")).strip()
        ]
    )
    has_any_lbl = any(str(sr.get("label", "")).strip() for sr in leg_items_all)
    eff_leg = leg_mode if has_any_lbl else "none"

    label = str(cell.get("label", "")).strip()
    is_dyn = bool(cell.get("dynamic"))
    has_header = bool(label) or is_dyn
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()

    pad_x = 20.0
    badge_reserve = (72.0 if is_mono else 28.0) if is_dyn else 0.0
    leg_avail_w = rw - pad_x * 2.0 - (
        badge_reserve if (eff_leg == "top" and not label) else 0.0
    )
    leg_rows = (
        _pack_legend_rows(
            leg_items_all,
            cs,
            is_rev,
            leg_avail_w,
            lambda lbl: len(lbl) * 6.8 * fscale,
            19.0 * fscale,
            16.0 * fscale,
        )
        if eff_leg != "none"
        else []
    )
    leg_row_h = 18.0 * fscale

    if eff_leg == "top" and leg_rows:
        top_leg_y0 = (35.0 if label else 13.0) * fscale
        top_pad = top_leg_y0 + len(leg_rows) * leg_row_h + 8.0 * fscale
    else:
        top_leg_y0 = 0.0
        top_pad = (38.0 if has_header else 18.0) * fscale

    axes_bot_h = (44.0 if xlabel else 26.0) * fscale
    if eff_leg == "bottom" and leg_rows:
        bot_pad = axes_bot_h + len(leg_rows) * leg_row_h + 10.0 * fscale
    else:
        bot_pad = (46.0 if xlabel else 30.0) * fscale

    xs_spec = cell.get("xscale_spec")
    ys_spec = cell.get("yscale_spec")
    x_min, x_max, y_min, y_max = _compute_plot_bounds(cell)
    est_ax_h = max(32.0, rh - top_pad - bot_pad)
    if ys_spec and ys_spec.get("type", "linear") != "linear":
        vis_y_ticks, minor_y_ticks = compute_scale_ticks(
            y_min, y_max, max(3, int(est_ax_h / 52.0)), spec=ys_spec, step=cell.get("ystep")
        )
    else:
        y_ticks = compute_axis_ticks(
            y_min,
            y_max,
            max(3, int(est_ax_h / 52.0)),
            step=cell.get("ystep"),
            explicit_min=cell.get("ymin"),
        )
        vis_y_ticks = [yt for yt in y_ticks if y_min - 1e-9 <= yt <= y_max + 1e-9]
        minor_y_ticks = []
    max_ytick_w = max(
        (len(format_scale_tick(yt, ys_spec)) * 6.6 * fscale for yt in vis_y_ticks),
        default=20.0,
    )
    left_pad = (
        max(58.0 * fscale, 38.0 * fscale + max_ytick_w)
        if ylabel
        else max(44.0 * fscale, 22.0 * fscale + max_ytick_w)
    )

    est_ax_w = max(40.0, rw - left_pad - 22.0 * fscale)
    if xs_spec and xs_spec.get("type", "linear") != "linear":
        vis_x_ticks, minor_x_ticks = compute_scale_ticks(
            x_min, x_max, max(3, int(est_ax_w / 85.0)), spec=xs_spec, step=cell.get("xstep")
        )
    else:
        x_ticks = compute_axis_ticks(
            x_min,
            x_max,
            max(3, int(est_ax_w / 85.0)),
            step=cell.get("xstep"),
            explicit_min=cell.get("xmin"),
        )
        vis_x_ticks = [xt for xt in x_ticks if x_min - 1e-9 <= xt <= x_max + 1e-9]
        minor_x_ticks = []
    half_last_xw = (
        0.5 * len(format_scale_tick(vis_x_ticks[-1], xs_spec)) * 6.6 * fscale
        if vis_x_ticks
        else 0.0
    )
    right_pad = max(22.0 * fscale, half_last_xw + 14.0)

    ax_x = rx + left_pad
    ax_y = ry + top_pad
    ax_w = max(40.0, rw - left_pad - right_pad)
    ax_h = max(32.0, rh - top_pad - bot_pad)

    ink_hex = html.escape(cs["reverse_ink"] if is_rev else cs["muted"])
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = html.escape(cs["reverse_ink"] if is_rev else cs["text"])
    txt_op = float(cs["text_opacity"])

    parts: list[str] = []
    if label:
        hdr_txt = f"┤ {label} ├" if is_mono else label
        parts.append(
            f'  <text x="{rx + pad_x:.1f}" y="{ry + 25 * fscale:.1f}" fill="{txt_hex}" '
            f'fill-opacity="{txt_op:.2f}" font-family="{cell_font}" font-size="{14 * fscale:.1f}" '
            f'font-weight="700">{html.escape(hdr_txt)}</text>'
        )

    def to_svg_x(xv: float) -> float:
        fr = scale_fraction(xv, x_min, x_max, xs_spec)
        return ax_x + (fr if fr is not None else 0.0) * ax_w

    def to_svg_y(yv: float) -> float:
        fr = scale_fraction(yv, y_min, y_max, ys_spec)
        return ax_y + ax_h - (fr if fr is not None else 0.0) * ax_h

    show_grid = bool(cell.get("grid", True))
    if show_grid:
        for myt in minor_y_ticks:
            py = to_svg_y(myt)
            parts.append(
                f'  <line x1="{ax_x:.1f}" y1="{py:.1f}" x2="{ax_x + ax_w:.1f}" y2="{py:.1f}" '
                f'stroke="{ink_hex}" stroke-opacity="0.07" stroke-width="1" />'
            )
        for mxt in minor_x_ticks:
            px = to_svg_x(mxt)
            parts.append(
                f'  <line x1="{px:.1f}" y1="{ax_y:.1f}" x2="{px:.1f}" y2="{ax_y + ax_h:.1f}" '
                f'stroke="{ink_hex}" stroke-opacity="0.07" stroke-width="1" />'
            )
    tick_fs = 11.0 * fscale
    y_lbl_stride = max(1, math.ceil(len(vis_y_ticks) / max(2, int(ax_h / 18.0))))
    for y_i, yt in enumerate(vis_y_ticks):
        py = to_svg_y(yt)
        if show_grid:
            parts.append(
                f'  <line x1="{ax_x:.1f}" y1="{py:.1f}" x2="{ax_x + ax_w:.1f}" y2="{py:.1f}" '
                f'stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />'
            )
        if y_i % y_lbl_stride == 0:
            parts.append(
                f'  <text x="{ax_x - 8:.1f}" y="{py:.1f}" text-anchor="end" dominant-baseline="middle" '
                f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" '
                f'font-size="{tick_fs:.1f}">{html.escape(format_scale_tick(yt, ys_spec))}</text>'
            )

    x_lbl_stride = max(1, math.ceil(len(vis_x_ticks) / max(2, int(ax_w / 38.0))))
    for x_i, xt in enumerate(vis_x_ticks):
        px = to_svg_x(xt)
        if show_grid:
            parts.append(
                f'  <line x1="{px:.1f}" y1="{ax_y:.1f}" x2="{px:.1f}" y2="{ax_y + ax_h:.1f}" '
                f'stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />'
            )
        if x_i % x_lbl_stride == 0:
            parts.append(
                f'  <text x="{px:.1f}" y="{ax_y + ax_h + 16:.1f}" text-anchor="middle" '
                f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" '
                f'font-size="{tick_fs:.1f}">{html.escape(format_scale_tick(xt, xs_spec))}</text>'
            )

    parts.append(
        f'  <path d="M {ax_x:.1f} {ax_y:.1f} L {ax_x:.1f} {ax_y + ax_h:.1f} L {ax_x + ax_w:.1f} {ax_y + ax_h:.1f}" '
        f'fill="none" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1.2" />'
    )

    if xlabel:
        parts.append(
            f'  <text x="{ax_x + ax_w / 2:.1f}" y="{ax_y + ax_h + 36 * fscale:.1f}" text-anchor="middle" '
            f'fill="{ink_hex}" font-family="{cell_font}" font-size="{12 * fscale:.1f}" '
            f'font-weight="600">{html.escape(xlabel)}</text>'
        )
    if ylabel:
        ly_x = max(rx + 12.0, ax_x - 18.0 * fscale - max_ytick_w)
        ly_y = ax_y + ax_h / 2
        parts.append(
            f'  <text x="{ly_x:.1f}" y="{ly_y:.1f}" text-anchor="middle" '
            f'transform="rotate(-90 {ly_x:.1f} {ly_y:.1f})" fill="{ink_hex}" '
            f'font-family="{cell_font}" font-size="{12 * fscale:.1f}" font-weight="600">'
            f"{html.escape(ylabel)}</text>"
        )

    clip_plot_id = f"fx_plot_area_{html.escape(str(cell['id']))}"
    parts.append(
        f'  <defs><clipPath id="{clip_plot_id}">'
        f'<rect x="{ax_x:.1f}" y="{ax_y:.1f}" width="{ax_w:.1f}" height="{ax_h:.1f}" />'
        f"</clipPath></defs>"
    )
    parts.append(f'  <g clip-path="url(#{clip_plot_id})">')
    if thresholds:
        parts.extend(render_thresholds_svg_fills(thresholds, to_svg_x, to_svg_y))

    base_data_y = max(y_min, min(y_max, 0.0))
    base_svg_y = to_svg_y(base_data_y)
    stack_mode = normalize_plot_stack(cell.get("stack"))

    for b_idx, bs in enumerate(bands_list):
        b_col = html.escape(pick_series_color(bs.get("color"), len(series_list) + b_idx, cs["accent"]))
        b_alpha = float(bs.get("alpha", 0.22))
        polys_b = build_fill_between_polygons(
            str(bs.get("axis", "x")),
            bs.get("c") or (),
            bs.get("v1") or (),
            bs.get("v2") or (),
            bs.get("where"),
            bool(bs.get("interpolate", True)),
        )
        for poly_xy in polys_b:
            if len(poly_xy) >= 3 and b_alpha > 0:
                pts_s = " ".join(f"{to_svg_x(px):.2f},{to_svg_y(py):.2f}" for px, py in poly_xy)
                parts.append(
                    f'    <polygon points="{pts_s}" fill="{b_col}" fill-opacity="{b_alpha:.3f}" />'
                )
        b_lw = float(bs.get("linewidth", 0.0))
        if b_lw > 0.0:
            ls_b = str(bs.get("linestyle", "solid"))
            dash_b = (
                ' stroke-dasharray="7 5"'
                if ls_b == "dashed"
                else (' stroke-dasharray="2.2 4"' if ls_b == "dotted" else "")
            )
            axis_b = str(bs.get("axis", "x"))
            cs_b = bs.get("c") or ()
            for bound_v in (bs.get("v1") or (), bs.get("v2") or ()):
                pts_e = [
                    (to_svg_x(float(bound_v[i])), to_svg_y(float(cs_b[i])))
                    if axis_b == "y"
                    else (to_svg_x(float(cs_b[i])), to_svg_y(float(bound_v[i])))
                    for i in range(min(len(cs_b), len(bound_v)))
                ]
                if len(pts_e) >= 2:
                    cmds_e = [f"M {pts_e[0][0]:.2f} {pts_e[0][1]:.2f}"]
                    cmds_e.extend(f"L {px:.2f} {py:.2f}" for px, py in pts_e[1:])
                    parts.append(
                        f'    <path d="{" ".join(cmds_e)}" fill="none" stroke="{b_col}" '
                        f'stroke-opacity="0.9" stroke-width="{b_lw:.2f}" stroke-linecap="round"{dash_b} />'
                    )

    if stack_mode is not None:
        bands = compute_stacked_bands(series_list, stack_mode)
        for idx, (sr, band) in enumerate(zip(series_list, bands)):
            bx_arr = band["x"]
            bl_arr = band["lower"]
            bu_arr = band["upper"]
            if len(bx_arr) == 0:
                continue
            s_col = html.escape(
                cs["reverse_ink"]
                if (is_rev and idx == 0 and not sr.get("color"))
                else pick_series_color(sr.get("color"), idx, cs["accent"])
            )
            upper_pts = [(to_svg_x(bx_arr[i]), to_svg_y(bu_arr[i])) for i in range(len(bx_arr))]
            lower_pts = [(to_svg_x(bx_arr[i]), to_svg_y(bl_arr[i])) for i in range(len(bx_arr))]
            f_alpha = float(sr.get("fill_alpha", 0.52))
            if f_alpha > 0 and len(upper_pts) >= 2:
                poly_s = " ".join(
                    f"{px:.2f},{py:.2f}" for px, py in [*upper_pts, *reversed(lower_pts)]
                )
                parts.append(
                    f'    <polygon points="{poly_s}" fill="{s_col}" fill-opacity="{f_alpha:.3f}" />'
                )
            if len(upper_pts) >= 2:
                line_cmds = [f"M {upper_pts[0][0]:.2f} {upper_pts[0][1]:.2f}"]
                line_cmds.extend(f"L {px:.2f} {py:.2f}" for px, py in upper_pts[1:])
                ls = sr.get("linestyle", "solid")
                dash_attr = (
                    ' stroke-dasharray="7 5"'
                    if ls == "dashed"
                    else (' stroke-dasharray="2.2 4"' if ls == "dotted" else "")
                )
                parts.append(
                    f'    <path d="{" ".join(line_cmds)}" fill="none" stroke="{s_col}" '
                    f'stroke-width="{float(sr.get("linewidth", 2.0)):.2f}" stroke-linecap="round" '
                    f'stroke-linejoin="round"{dash_attr} />'
                )
    else:
        for idx, sr in enumerate(series_list):
            xs = sr.get("x", [])
            ys = sr.get("y", [])
            n = min(len(xs), len(ys))
            if n == 0:
                continue
            s_col = html.escape(
                cs["reverse_ink"]
                if (is_rev and idx == 0 and not sr.get("color"))
                else pick_series_color(sr.get("color"), idx, cs["accent"])
            )
            pts = [
                (to_svg_x(float(xs[i])), to_svg_y(float(ys[i])))
                for i in range(n)
                if math.isfinite(float(xs[i])) and math.isfinite(float(ys[i]))
            ]
            if not pts:
                continue

            fill_alpha = float(sr.get("fill_alpha", 0.12))
            if fill_alpha > 0 and len(pts) >= 2:
                grad_id = f"fx_sgrad_{html.escape(str(cell['id']))}_{idx}"
                parts.append(
                    f'    <defs><linearGradient id="{grad_id}" x1="0%" y1="0%" x2="0%" y2="100%">'
                    f'<stop offset="0%" stop-color="{s_col}" stop-opacity="{fill_alpha:.3f}" />'
                    f'<stop offset="100%" stop-color="{s_col}" stop-opacity="0" />'
                    f"</linearGradient></defs>"
                )
                area_cmds = [f"M {pts[0][0]:.2f} {base_svg_y:.2f}"]
                area_cmds.extend(f"L {px:.2f} {py:.2f}" for px, py in pts)
                area_cmds.append(f"L {pts[-1][0]:.2f} {base_svg_y:.2f} Z")
                parts.append(
                    f'    <path d="{" ".join(area_cmds)}" fill="url(#{grad_id})" />'
                )

            line_cmds = [f"M {pts[0][0]:.2f} {pts[0][1]:.2f}"]
            line_cmds.extend(f"L {px:.2f} {py:.2f}" for px, py in pts[1:])
            ls = sr.get("linestyle", "solid")
            dash_attr = (
                ' stroke-dasharray="7 5"'
                if ls == "dashed"
                else (' stroke-dasharray="2.2 4"' if ls == "dotted" else "")
            )
            parts.append(
                f'    <path d="{" ".join(line_cmds)}" fill="none" stroke="{s_col}" '
                f'stroke-width="{float(sr.get("linewidth", 2.4)):.2f}" stroke-linecap="round" '
                f'stroke-linejoin="round"{dash_attr} />'
            )

            mk = sr.get("marker")
            if mk in ("circle", "dot"):
                r_mk = 3.5 if mk == "circle" else 2.8
                for px, py in pts:
                    if mk == "circle":
                        parts.append(
                            f'    <circle cx="{px:.2f}" cy="{py:.2f}" r="{r_mk}" '
                            f'fill="#0f172a" stroke="{s_col}" stroke-width="1.8" />'
                        )
                    else:
                        parts.append(
                            f'    <circle cx="{px:.2f}" cy="{py:.2f}" r="{r_mk}" fill="{s_col}" />'
                        )

    if thresholds:
        parts.extend(
            render_thresholds_svg_overlays(
                thresholds, to_svg_x, to_svg_y, ax_x, ax_y, ax_w, ax_h, cell_font, fscale
            )
        )
    parts.append("  </g>")

    if leg_rows:
        base_leg_y = (
            (ry + top_leg_y0)
            if eff_leg == "top"
            else (ax_y + ax_h + axes_bot_h)
        )
        sw_len = 14.0 * fscale
        sw_gap = 5.0 * fscale
        it_gap = 16.0 * fscale
        for r_i, row_items in enumerate(leg_rows):
            leg_cy = base_leg_y + (r_i + 0.5) * leg_row_h
            cur_x = rx + pad_x
            for s_lbl, s_col_raw, ls, item_w in row_items:
                s_col = html.escape(s_col_raw)
                dash_attr = (
                    ' stroke-dasharray="4 3"'
                    if ls == "dashed"
                    else (' stroke-dasharray="1.5 2.5"' if ls == "dotted" else "")
                )
                parts.append(
                    f'  <line x1="{cur_x:.1f}" y1="{leg_cy:.1f}" x2="{cur_x + sw_len:.1f}" y2="{leg_cy:.1f}" '
                    f'stroke="{s_col}" stroke-width="2.4"{dash_attr} />'
                )
                parts.append(
                    f'  <text x="{cur_x + sw_len + sw_gap:.1f}" y="{leg_cy:.1f}" dominant-baseline="middle" '
                    f'fill="{txt_hex}" fill-opacity="{min(1.0, txt_op * 0.92):.2f}" font-family="{cell_font}" '
                    f'font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(s_lbl)}</text>'
                )
                cur_x += item_w + it_gap
    return parts


def _render_plot_tui(
    cell: dict[str, Any],
    inner_w: int,
    interior_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(helpers.get("ansi", True))
    bg_seq = str(helpers.get("bg_seq", ""))
    c_lbl = colors["lbl"]
    c_border = colors["border"]
    primary_accent = str(helpers.get("accent_hex", "#38bdf8"))

    series_list = cell.get("series", [])
    thresholds_tui = cell.get("thresholds") or []
    x_min, x_max, y_min, y_max = _compute_plot_bounds(cell)
    stack_mode = normalize_plot_stack(cell.get("stack"))

    leg_mode = normalize_legend_pos(cell.get("legend", True))
    has_legend = (leg_mode != "none") and any(
        str(sr.get("label", "")).strip() for sr in series_list
    )
    legend_h = 1 if (has_legend and interior_h >= 6) else 0
    bottom_h = 2 if interior_h >= 7 else 1
    canvas_h = max(2, interior_h - legend_h - bottom_h)

    y_mid_raw = (y_min + y_max) / 2.0
    if abs(y_mid_raw) < 0.01 * max(1e-9, y_max - y_min):
        y_mid_raw = 0.0
    y_lbl_top = format_tick_number(y_max)
    y_lbl_mid = format_tick_number(y_mid_raw)
    y_lbl_bot = format_tick_number(y_min)
    y_col_w = min(
        max(len(y_lbl_top), len(y_lbl_mid), len(y_lbl_bot)) + 2, max(6, inner_w // 3)
    )
    canvas_w = max(4, inner_w - y_col_w - 1)
    right_pad = max(0, inner_w - y_col_w - canvas_w)

    braille = BrailleCanvas(canvas_w, canvas_h)

    for th in thresholds_tui:
        th_col = str(th.get("color", "#ef4444"))
        th_ls = str(th.get("linestyle", "dashed"))
        if th_ls == "none":
            continue
        for c_line in th.get("contour_lines") or ():
            for k_i in range(len(c_line) - 1):
                px0 = max(0, min(braille.px_w - 1, int(round(((float(c_line[k_i][0]) - x_min) / (x_max - x_min or 1.0)) * (braille.px_w - 1)))))
                py0 = max(0, min(braille.px_h - 1, int(round((braille.px_h - 1) - ((float(c_line[k_i][1]) - y_min) / (y_max - y_min or 1.0)) * (braille.px_h - 1)))))
                px1 = max(0, min(braille.px_w - 1, int(round(((float(c_line[k_i + 1][0]) - x_min) / (x_max - x_min or 1.0)) * (braille.px_w - 1)))))
                py1 = max(0, min(braille.px_h - 1, int(round((braille.px_h - 1) - ((float(c_line[k_i + 1][1]) - y_min) / (y_max - y_min or 1.0)) * (braille.px_h - 1)))))
                braille.draw_line(px0, py0, px1, py1, th_col, linestyle=th_ls)

    tui_draw_series = list(series_list)
    for b_idx, bs in enumerate(cell.get("bands") or ()):
        cs_b = bs.get("c") or []
        v1_b = bs.get("v1") or []
        v2_b = bs.get("v2") or []
        if cs_b and v1_b and v2_b:
            b_col = pick_series_color(bs.get("color"), len(series_list) + b_idx, primary_accent)
            if bs.get("axis") == "y":
                tui_draw_series.append({"x": v1_b, "y": cs_b, "color": b_col, "linestyle": "dotted"})
                tui_draw_series.append({"x": v2_b, "y": cs_b, "color": b_col, "linestyle": "dotted"})
            else:
                tui_draw_series.append({"x": cs_b, "y": v1_b, "color": b_col, "linestyle": "dotted"})
                tui_draw_series.append({"x": cs_b, "y": v2_b, "color": b_col, "linestyle": "dotted"})
    if stack_mode is not None:
        bands = compute_stacked_bands(series_list, stack_mode)
        tui_draw_series = [
            {
                "x": b["x"],
                "y": b["upper"],
                "color": sr.get("color"),
                "linestyle": sr.get("linestyle", "solid"),
            }
            for sr, b in zip(series_list, bands)
        ]
        if stack_mode == "sym" and bands and bands[0]["x"]:
            tui_draw_series.insert(
                0,
                {
                    "x": bands[0]["x"],
                    "y": bands[0]["lower"],
                    "color": series_list[0].get("color"),
                    "linestyle": series_list[0].get("linestyle", "solid"),
                },
            )

    for idx, sr in enumerate(tui_draw_series):
        xs = sr.get("x", [])
        ys = sr.get("y", [])
        n = min(len(xs), len(ys))
        if n == 0:
            continue
        s_col = pick_series_color(sr.get("color"), idx, primary_accent)
        ls = str(sr.get("linestyle", "solid"))

        xs_spec_t = cell.get("xscale_spec")
        ys_spec_t = cell.get("yscale_spec")
        sub_pts: list[tuple[int, int]] = []
        for i in range(n):
            xv, yv = float(xs[i]), float(ys[i])
            if not (math.isfinite(xv) and math.isfinite(yv)):
                continue
            fx_r = scale_fraction(xv, x_min, x_max, xs_spec_t)
            fy_r = scale_fraction(yv, y_min, y_max, ys_spec_t)
            if fx_r is None or fy_r is None:
                continue
            px = int(round(fx_r * (braille.px_w - 1)))
            py = int(round((braille.px_h - 1) - fy_r * (braille.px_h - 1)))
            px = max(0, min(braille.px_w - 1, px))
            py = max(0, min(braille.px_h - 1, py))
            sub_pts.append((px, py))

        if len(sub_pts) == 1:
            braille.set_pixel(sub_pts[0][0], sub_pts[0][1], s_col)
        else:
            for i in range(len(sub_pts) - 1):
                braille.draw_line(
                    sub_pts[i][0],
                    sub_pts[i][1],
                    sub_pts[i + 1][0],
                    sub_pts[i + 1][1],
                    s_col,
                    linestyle=ls,
                )

    rows_out: list[str] = []
    legend_line = ""
    if legend_h == 1:
        vis_len = 0
        pieces: list[str] = []
        for idx, sr in enumerate(series_list):
            s_lbl = str(sr.get("label", "")).strip()
            if not s_lbl:
                continue
            s_col = pick_series_color(sr.get("color"), idx, primary_accent)
            swatch = (
                "╌"
                if sr.get("linestyle") == "dashed"
                else ("┈" if sr.get("linestyle") == "dotted" else "━")
            )
            entry_vis = f" {swatch} {s_lbl} "
            if vis_len + len(entry_vis) > inner_w:
                break
            col_seq = bg_seq + _ansi_fg(s_col, ansi, bold=True)
            pieces.append(f"{col_seq} {swatch} {c_lbl}{s_lbl} ")
            vis_len += len(entry_vis)
        pad_rem = inner_w - vis_len
        legend_line = "".join(pieces) + (" " * pad_rem)

    if legend_h == 1 and leg_mode == "top":
        rows_out.append(legend_line)

    # Braille rows with Y-axis spine & tick labels
    b_rows = braille.render_rows(ansi=ansi, restore_seq=bg_seq)
    mid_r = canvas_h // 2
    for r_idx, b_line in enumerate(b_rows):
        if r_idx == 0:
            y_txt = y_lbl_top[: y_col_w - 1].rjust(y_col_w - 1)
            spine_ch = "┤"
        elif r_idx == canvas_h - 1:
            y_txt = y_lbl_bot[: y_col_w - 1].rjust(y_col_w - 1)
            spine_ch = "┤"
        elif r_idx == mid_r and canvas_h >= 5:
            y_txt = y_lbl_mid[: y_col_w - 1].rjust(y_col_w - 1)
            spine_ch = "┤"
        else:
            y_txt = " " * (y_col_w - 1)
            spine_ch = "│"
        rows_out.append(
            f"{c_lbl}{y_txt}{c_border}{spine_ch}{bg_seq}{b_line}{' ' * right_pad}"
        )

    # X-axis baseline
    x_axis_line = f"{' ' * (y_col_w - 1)}{c_border}└{'─' * canvas_w}{' ' * right_pad}"
    rows_out.append(x_axis_line)

    # X-tick min / xlabel / max footer line
    if bottom_h >= 2:
        xl_s = format_tick_number(x_min)
        xr_s = format_tick_number(x_max)
        xlabel = str(cell.get("xlabel", "")).strip()
        avail_x = canvas_w
        if len(xl_s) + len(xr_s) + 2 <= avail_x:
            mid_space = avail_x - len(xl_s) - len(xr_s)
            if xlabel and len(xlabel) + 2 <= mid_space:
                lp = (mid_space - len(xlabel)) // 2
                rp = mid_space - len(xlabel) - lp
                mid_str = f"{' ' * lp}{xlabel}{' ' * rp}"
            else:
                mid_str = " " * mid_space
            x_lbl_row = f"{' ' * y_col_w}{c_lbl}{xl_s}{mid_str}{xr_s}{' ' * right_pad}"
        else:
            x_lbl_row = " " * inner_w
        rows_out.append(x_lbl_row)

    if legend_h == 1 and leg_mode == "bottom":
        rows_out.append(legend_line)

    while len(rows_out) < interior_h:
        rows_out.append(" " * inner_w)
    return rows_out[:interior_h]


register_chart_renderers(
    "plot",
    pillow=_render_plot_pillow,
    svg=_render_plot_svg,
    tui=_render_plot_tui,
)
