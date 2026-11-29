"""Level-3 unified `Step` & `stairs` chart (`Visual` -> `Axis2D` -> `Step`) supporting:
- `mode='step'` (`where='post' | 'pre' | 'mid'`) and `mode='stairs'` (`N` bin values over `N + 1` interval `edges`),
- vertical (`orientation='v'`) and horizontal (`orientation='h'`) step traces,
- independent riser styling (`riser_style='solid' | 'dashed' | 'dotted' | 'none'`), including closed/open piecewise-constant jump rings (`●───○`),
- translucent gradient area fills (`fill=True`, `fill_alpha`, `baseline`),
- 6 vector marker shapes + `fx.Icon` knots, multi-series dicts, `fx.Threshold`, live `f(t)` / rolling generators, and all 3 renderers."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
import html
import math
from typing import Any

from PIL import Image, ImageDraw

from ..icon import (
    Icon,
    draw_icon_on_pillow,
    render_icon_svg_markup,
)
from ..theme import MONOSPACE_STACK, resolve_cell_style
from ..threshold import (
    render_thresholds_pillow_fills,
    render_thresholds_pillow_overlays,
    render_thresholds_svg_fills,
    render_thresholds_svg_overlays,
)
from .bar import normalize_bar_orientation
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
from .plot import (
    VALID_LINESTYLES,
    _draw_dashed_polyline_pillow,
    _pack_legend_rows,
    _truncate_text_pillow,
)
from .scatter import (
    _is_scalar_number,
    _marker_polygon,
    _to_float_list,
    normalize_scatter_marker,
)

VALID_STEP_WHERE = ("post", "pre", "mid")
VALID_RISER_STYLES = (None, "solid", "dashed", "dotted", "none")


def _svg_dash_attr(linestyle: str, lw: float) -> str:
    if linestyle == "dashed":
        return f' stroke-dasharray="{lw * 3.2:.1f} {lw * 2.2:.1f}"'
    if linestyle == "dotted":
        return f' stroke-dasharray="{lw * 0.9:.1f} {lw * 2.1:.1f}"'
    return ""


def normalize_step_where(raw: str | None) -> str:
    if raw is None:
        return "post"
    key = str(raw).strip().lower()
    if key in VALID_STEP_WHERE:
        return key
    raise ValueError(f"Invalid step where={raw!r}. Expected 'post', 'pre', or 'mid'.")


def normalize_step_linestyle(raw: str | None) -> str:
    if raw is None:
        return "solid"
    key = str(raw).strip().lower()
    aliases = {"-": "solid", "--": "dashed", ":": "dotted"}
    key = aliases.get(key, key)
    if key in VALID_LINESTYLES:
        return key
    raise ValueError(f"Invalid linestyle={raw!r}. Expected 'solid', 'dashed', or 'dotted'.")


def normalize_riser_style(raw: str | bool | None) -> str | None:
    if raw is None or raw is True:
        return None
    if raw is False:
        return "none"
    key = str(raw).strip().lower()
    aliases = {"-": "solid", "--": "dashed", ":": "dotted", "off": "none", "hidden": "none"}
    key = aliases.get(key, key)
    if key in ("solid", "dashed", "dotted", "none"):
        return key
    raise ValueError(
        f"Invalid riser_style={raw!r}. Expected None, 'solid', 'dashed', 'dotted', or 'none'."
    )


def normalize_step_marker(raw: Any, icons_out: dict[str, Icon]) -> str | None:
    if raw is None or raw is False or raw == "" or raw == "none":
        return None
    if raw == "dot":
        return "dot"
    return normalize_scatter_marker(raw, icons_out)


@dataclass(frozen=True)
class StepPlateau:
    """Single constant-value plateau `[c0, c1]` at height `val`."""

    c0: float
    c1: float
    val: float
    index: int
    closed_start: bool = True
    closed_end: bool = True


@dataclass(frozen=True)
class StepGeometry:
    """Exact decomposed geometry of a `step` or `stairs` series along `(c, val)`."""

    plateaus: list[StepPlateau]
    risers: list[tuple[float, float, float]]  # (c_jump, val_from, val_to)
    polyline: list[tuple[float, float]]       # continuous connected (c, val) vertices
    knots: list[tuple[float, float, bool]]    # (c, val, is_closed) for marker rendering


def build_step_geometry(
    mode: str,
    where: str,
    cs: Sequence[float],
    vals: Sequence[float],
    baseline: float | None = None,
) -> StepGeometry:
    """Decompose `(mode, where, cs, vals, baseline)` into plateaus, risers, connected polyline, and knots."""
    c_clean = [float(c) for c in cs]
    v_clean = [float(v) for v in vals]

    if mode == "stairs":
        n = len(v_clean)
        if n == 0 or len(c_clean) < n + 1:
            return StepGeometry([], [], [], [])
        edges = c_clean[: n + 1]
        plateaus: list[StepPlateau] = []
        risers: list[tuple[float, float, float]] = []
        poly: list[tuple[float, float]] = []
        knots: list[tuple[float, float, bool]] = []

        if baseline is not None and math.isfinite(baseline):
            b = float(baseline)
            risers.append((edges[0], b, v_clean[0]))
            poly.append((edges[0], b))

        for i in range(n):
            e0, e1 = edges[i], edges[i + 1]
            yv = v_clean[i]
            plateaus.append(StepPlateau(e0, e1, yv, i, True, False))
            poly.append((e0, yv))
            poly.append((e1, yv))
            knots.append((0.5 * (e0 + e1), yv, True))
            if i < n - 1:
                risers.append((e1, yv, v_clean[i + 1]))

        if baseline is not None and math.isfinite(baseline):
            b = float(baseline)
            risers.append((edges[n], v_clean[-1], b))
            poly.append((edges[n], b))

        return StepGeometry(plateaus, risers, poly, knots)

    # mode == "step"
    n = min(len(c_clean), len(v_clean))
    if n == 0:
        return StepGeometry([], [], [], [])
    xs = c_clean[:n]
    ys = v_clean[:n]
    if n == 1:
        return StepGeometry(
            [StepPlateau(xs[0], xs[0], ys[0], 0, True, True)],
            [],
            [(xs[0], ys[0])],
            [(xs[0], ys[0], True)],
        )

    plateaus = []
    risers = []
    poly = []
    knots = [(xs[i], ys[i], True) for i in range(n)]

    if where == "pre":
        poly.append((xs[0], ys[0]))
        for i in range(n - 1):
            x0, x1 = xs[i], xs[i + 1]
            y0, y1 = ys[i], ys[i + 1]
            jumped = abs(y1 - y0) > 1e-12
            if jumped:
                risers.append((x0, y0, y1))
            plateaus.append(StepPlateau(x0, x1, y1, i + 1, not jumped, True))
            poly.append((x0, y1))
            poly.append((x1, y1))
    elif where == "mid":
        mids = [0.5 * (xs[i] + xs[i + 1]) for i in range(n - 1)]
        for i in range(n):
            c0 = xs[0] if i == 0 else mids[i - 1]
            c1 = xs[-1] if i == n - 1 else mids[i]
            yv = ys[i]
            plateaus.append(StepPlateau(c0, c1, yv, i, True, True))
            poly.append((c0, yv))
            poly.append((c1, yv))
            if i < n - 1 and abs(ys[i + 1] - yv) > 1e-12:
                risers.append((mids[i], yv, ys[i + 1]))
    else:  # "post" (default)
        for i in range(n - 1):
            x0, x1 = xs[i], xs[i + 1]
            y0, y1 = ys[i], ys[i + 1]
            jumped = abs(y1 - y0) > 1e-12
            plateaus.append(StepPlateau(x0, x1, y0, i, True, not jumped))
            if jumped:
                risers.append((x1, y0, y1))
            poly.append((x0, y0))
            poly.append((x1, y0))
        poly.append((xs[-1], ys[-1]))

    return StepGeometry(plateaus, risers, poly, knots)


@dataclass
class _StepSeries:
    """Internal representation of one `step` or `stairs` series inside a `Step` chart."""

    mode: str  # "step" | "stairs"
    source_a: Any
    source_b: Any = None
    where: str = "post"
    label: str = ""
    color: str | None = None
    linestyle: str = "solid"
    riser_style: str | None = None
    linewidth: float = 2.4
    marker: str | None = None
    marker_size: float = 7.0
    fill: bool = False
    fill_alpha: float = 0.18
    baseline: float | None = None
    alpha: float = 0.95
    max_points: int = 120

    _static_x: list[float] = field(default_factory=list, init=False, repr=False)
    _static_y: list[float] = field(default_factory=list, init=False, repr=False)
    _static_edges: list[float] | None = field(default=None, init=False, repr=False)
    _is_callable: bool = field(default=False, init=False, repr=False)
    _is_iterator: bool = field(default=False, init=False, repr=False)
    _iter_items: list[Any] = field(default_factory=list, init=False, repr=False)
    _iter_exhausted: bool = field(default=False, init=False, repr=False)
    _step_cursor: int = field(default=0, init=False, repr=False)
    _callable_rolling_pts: list[tuple[float, float]] = field(
        default_factory=list, init=False, repr=False
    )

    def __post_init__(self) -> None:
        self.where = normalize_step_where(self.where)
        self.linestyle = normalize_step_linestyle(self.linestyle)
        self.riser_style = normalize_riser_style(self.riser_style)
        self.linewidth = max(0.5, float(self.linewidth))
        self.marker_size = max(1.5, float(self.marker_size))
        self.fill_alpha = max(0.0, min(1.0, float(self.fill_alpha)))
        self.alpha = max(0.05, min(1.0, float(self.alpha)))
        self.max_points = max(2, int(self.max_points))
        if self.baseline is not None:
            self.baseline = float(self.baseline)

        if self.mode == "stairs":
            # source_a = values (or callable/generator), source_b = edges (optional)
            if self.source_b is not None:
                self._static_edges = _to_float_list(self.source_b)
            if callable(self.source_a):
                self._is_callable = True
            elif isinstance(self.source_a, Iterator):
                self._is_iterator = True
            elif isinstance(self.source_a, Iterable):
                vals = _to_float_list(self.source_a)
                if self._static_edges is not None:
                    if len(self._static_edges) != len(vals) + 1:
                        raise ValueError(
                            f"stairs edges must have length len(values) + 1 "
                            f"(got {len(self._static_edges)} edges for {len(vals)} values)."
                        )
                    self._static_x = list(self._static_edges)
                else:
                    self._static_x = [float(i) for i in range(len(vals) + 1)]
                self._static_y = vals
            else:
                raise TypeError(
                    "stairs expects values sequence, callable f(t), or Python generator."
                )
        else:
            # mode == "step": source_a = x_or_source, source_b = y_opt
            if self.source_b is not None:
                xs = _to_float_list(self.source_a)
                ys = _to_float_list(self.source_b)
                if len(xs) == len(ys) + 1 and len(ys) > 0:
                    # Automatic promotion when N+1 edges & N values are passed to Step(edges, values)!
                    self.mode = "stairs"
                    self._static_x = xs
                    self._static_y = ys
                elif len(xs) != len(ys):
                    raise ValueError(
                        f"Step x and y must have equal length (or len(x) == len(y) + 1 for stairs); "
                        f"got {len(xs)} vs {len(ys)}."
                    )
                else:
                    self._static_x = xs
                    self._static_y = ys
            elif callable(self.source_a):
                self._is_callable = True
            elif isinstance(self.source_a, Iterator):
                self._is_iterator = True
            elif isinstance(self.source_a, Iterable):
                self._static_y = _to_float_list(self.source_a)
                self._static_x = [float(i) for i in range(len(self._static_y))]
            else:
                raise TypeError(
                    "Step expects (x, y) sequences, a single y sequence, a dict of series, "
                    "a callable f(t), or a Python generator."
                )

    @property
    def is_dynamic(self) -> bool:
        return self._is_callable or self._is_iterator

    def reset_cursor(self) -> None:
        self._step_cursor = 0
        self._callable_rolling_pts.clear()

    def _resolve_stairs_pair(self, raw: Any) -> tuple[list[float], list[float]]:
        if isinstance(raw, tuple) and len(raw) == 2:
            vals = _to_float_list(raw[0])
            edges = _to_float_list(raw[1])
            if len(edges) != len(vals) + 1:
                raise ValueError(
                    f"Dynamic stairs tuple (values, edges) requires len(edges) == len(values) + 1 "
                    f"(got {len(edges)} vs {len(vals)})."
                )
            return (edges, vals)
        vals = _to_float_list(raw)
        if self._static_edges is not None and len(self._static_edges) == len(vals) + 1:
            return (list(self._static_edges), vals)
        return ([float(i) for i in range(len(vals) + 1)], vals)

    def _unpack_step_value(self, val: Any, default_x: float) -> tuple[str, Any]:
        if _is_scalar_number(val):
            return ("point", (float(default_x), float(val)))
        if isinstance(val, tuple) and len(val) == 2:
            a, b = val
            if _is_scalar_number(a) and _is_scalar_number(b):
                return ("point", (float(a), float(b)))
            xs = _to_float_list(a)
            ys = _to_float_list(b)
            return ("curve", (xs, ys))
        ys = _to_float_list(val)
        return ("curve", ([float(i) for i in range(len(ys))], ys))

    def _ensure_iter_upto(self, idx: int) -> None:
        while not self._iter_exhausted and len(self._iter_items) <= idx:
            try:
                self._iter_items.append(next(self.source_a))
            except StopIteration:
                self._iter_exhausted = True
                break

    def sample_at_index(self, frame_idx: int, t: float) -> tuple[list[float], list[float]]:
        if not self.is_dynamic:
            return (list(self._static_x), list(self._static_y))

        if self.mode == "stairs":
            if self._is_callable:
                return self._resolve_stairs_pair(self.source_a(t))
            self._ensure_iter_upto(frame_idx)
            if not self._iter_items:
                return ([0.0, 1.0], [0.0])
            eff = min(frame_idx, len(self._iter_items) - 1)
            return self._resolve_stairs_pair(self._iter_items[eff])

        if self._is_callable:
            kind, payload = self._unpack_step_value(self.source_a(t), t)
            if kind == "curve":
                return payload
            if frame_idx == 0:
                self._callable_rolling_pts.clear()
            self._callable_rolling_pts.append(payload)
            if len(self._callable_rolling_pts) > self.max_points:
                self._callable_rolling_pts = self._callable_rolling_pts[-self.max_points :]
            return (
                [p[0] for p in self._callable_rolling_pts],
                [p[1] for p in self._callable_rolling_pts],
            )

        self._ensure_iter_upto(frame_idx)
        if not self._iter_items:
            return ([], [])
        eff = min(frame_idx, len(self._iter_items) - 1)
        kind0, _ = self._unpack_step_value(self._iter_items[0], 0.0)
        if kind0 == "curve":
            _, payload = self._unpack_step_value(self._iter_items[eff], float(eff))
            return payload

        start_i = max(0, eff + 1 - self.max_points)
        xs: list[float] = []
        ys: list[float] = []
        for j in range(start_i, eff + 1):
            _, pt = self._unpack_step_value(self._iter_items[j], float(j))
            xs.append(pt[0])
            ys.append(pt[1])
        return (xs, ys)

    def advance_live(self, t: float) -> tuple[list[float], list[float]]:
        idx = self._step_cursor
        self._step_cursor += 1
        return self.sample_at_index(idx, t)


class Step(Axis2D):
    """Unified 2D staircase & interval histogram step chart (`Visual` -> `Axis2D` -> `Step`).

    Supports both `fx.step(x, y, where='post'|'pre'|'mid')` and `fx.stairs(values, edges=None, baseline=0.0, fill=False)`."""

    kind = "step"

    def __init__(
        self,
        x_or_source: Any = None,
        y: Any = None,
        *,
        mode: str = "step",
        where: str = "post",
        orientation: str = "v",
        linestyle: str = "solid",
        riser_style: str | bool | None = None,
        linewidth: float = 2.4,
        marker: Any = None,
        s: float = 7.0,
        fill: bool = False,
        fill_alpha: float = 0.18,
        baseline: float | None = None,
        alpha: float = 0.95,
        color: str | Sequence[str] | None = None,
        label: str = "",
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
            color=color if isinstance(color, str) else None,
            description=description,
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
        if mode not in ("step", "stairs"):
            raise ValueError(f"Invalid Step mode={mode!r}. Expected 'step' or 'stairs'.")
        self.orientation = normalize_bar_orientation(orientation)
        self.unit = str(unit)
        self.precision = precision
        self._icons_registry: dict[str, Icon] = {}
        self._series: list[_StepSeries] = []
        self._current_data: list[tuple[list[float], list[float]]] = []

        if x_or_source is not None:
            if isinstance(x_or_source, Mapping) and y is None:
                palette = (
                    list(color)
                    if isinstance(color, Sequence) and not isinstance(color, str)
                    else None
                )
                for idx_m, (k_lbl, v_src) in enumerate(x_or_source.items()):
                    c_i = palette[idx_m % len(palette)] if palette else None
                    if isinstance(v_src, tuple) and len(v_src) == 2 and not callable(v_src):
                        if mode == "stairs":
                            self.stairs(
                                v_src[0],
                                v_src[1],
                                label=str(k_lbl),
                                color=c_i,
                                linestyle=linestyle,
                                riser_style=riser_style,
                                linewidth=linewidth,
                                marker=marker,
                                s=s,
                                fill=fill,
                                fill_alpha=fill_alpha,
                                baseline=0.0 if baseline is None else baseline,
                                alpha=alpha,
                                max_points=max_points,
                            )
                        else:
                            self.step(
                                v_src[0],
                                v_src[1],
                                where=where,
                                label=str(k_lbl),
                                color=c_i,
                                linestyle=linestyle,
                                riser_style=riser_style,
                                linewidth=linewidth,
                                marker=marker,
                                s=s,
                                fill=fill,
                                fill_alpha=fill_alpha,
                                baseline=baseline,
                                alpha=alpha,
                                max_points=max_points,
                            )
                    elif mode == "stairs":
                        self.stairs(
                            v_src,
                            None,
                            label=str(k_lbl),
                            color=c_i,
                            linestyle=linestyle,
                            riser_style=riser_style,
                            linewidth=linewidth,
                            marker=marker,
                            s=s,
                            fill=fill,
                            fill_alpha=fill_alpha,
                            baseline=0.0 if baseline is None else baseline,
                            alpha=alpha,
                            max_points=max_points,
                        )
                    else:
                        self.step(
                            v_src,
                            where=where,
                            label=str(k_lbl),
                            color=c_i,
                            linestyle=linestyle,
                            riser_style=riser_style,
                            linewidth=linewidth,
                            marker=marker,
                            s=s,
                            fill=fill,
                            fill_alpha=fill_alpha,
                            baseline=baseline,
                            alpha=alpha,
                            max_points=max_points,
                        )
            elif mode == "stairs":
                self.stairs(
                    x_or_source,
                    y,
                    label=label,
                    color=color if isinstance(color, str) else None,
                    linestyle=linestyle,
                    riser_style=riser_style,
                    linewidth=linewidth,
                    marker=marker,
                    s=s,
                    fill=fill,
                    fill_alpha=fill_alpha,
                    baseline=baseline,
                    alpha=alpha,
                    max_points=max_points,
                )
            else:
                self.step(
                    x_or_source,
                    y,
                    where=where,
                    label=label,
                    color=color if isinstance(color, str) else None,
                    linestyle=linestyle,
                    riser_style=riser_style,
                    linewidth=linewidth,
                    marker=marker,
                    s=s,
                    fill=fill,
                    fill_alpha=fill_alpha,
                    baseline=baseline,
                    alpha=alpha,
                    max_points=max_points,
                )

    def step(
        self,
        x_or_source: Any,
        y: Any = None,
        *,
        where: str = "post",
        label: str = "",
        color: str | None = None,
        linestyle: str = "solid",
        riser_style: str | bool | None = None,
        linewidth: float = 2.4,
        marker: Any = None,
        s: float = 7.0,
        fill: bool = False,
        fill_alpha: float = 0.18,
        baseline: float | None = None,
        alpha: float = 0.95,
        max_points: int = 120,
    ) -> Step:
        """Append a discrete step series (`where='post' | 'pre' | 'mid'`) to this `Step` visual."""
        mk_id = normalize_step_marker(marker, self._icons_registry)
        sr = _StepSeries(
            mode="step",
            source_a=x_or_source,
            source_b=y,
            where=where,
            label=label,
            color=color,
            linestyle=linestyle,
            riser_style=riser_style,
            linewidth=linewidth,
            marker=mk_id,
            marker_size=s,
            fill=fill,
            fill_alpha=fill_alpha,
            baseline=baseline,
            alpha=alpha,
            max_points=max_points,
        )
        self._series.append(sr)
        self._current_data.append(sr.sample_at_index(0, 0.0))
        return self

    def stairs(
        self,
        values: Any,
        edges: Any = None,
        *,
        baseline: float | None = 0.0,
        fill: bool = False,
        fill_alpha: float = 0.22,
        label: str = "",
        color: str | None = None,
        linestyle: str = "solid",
        riser_style: str | bool | None = None,
        linewidth: float = 2.4,
        marker: Any = None,
        s: float = 7.0,
        alpha: float = 0.95,
        max_points: int = 120,
    ) -> Step:
        """Append a binned interval stairs series (`N` `values` over `N + 1` `edges`) to this `Step` visual."""
        mk_id = normalize_step_marker(marker, self._icons_registry)
        sr = _StepSeries(
            mode="stairs",
            source_a=values,
            source_b=edges,
            where="post",
            label=label,
            color=color,
            linestyle=linestyle,
            riser_style=riser_style,
            linewidth=linewidth,
            marker=mk_id,
            marker_size=s,
            fill=fill,
            fill_alpha=fill_alpha,
            baseline=baseline,
            alpha=alpha,
            max_points=max_points,
        )
        self._series.append(sr)
        self._current_data.append(sr.sample_at_index(0, 0.0))
        return self

    def set_data(
        self,
        x_or_y: Sequence[float],
        y: Sequence[float] | None = None,
        *,
        series: int = 0,
    ) -> Step:
        """Replace `(x, y)` (or `(edges, values)` for `stairs`) of an existing series in-place."""
        if not (0 <= series < len(self._series)):
            raise IndexError(f"Step series index {series} out of range (0..{len(self._series) - 1}).")
        sr = self._series[series]
        if sr.mode == "stairs":
            if y is not None:
                edges = _to_float_list(x_or_y)
                vals = _to_float_list(y)
                if len(edges) != len(vals) + 1:
                    raise ValueError("For stairs, set_data(edges, values) requires len(edges) == len(values) + 1.")
            else:
                vals = _to_float_list(x_or_y)
                edges = (
                    list(sr._static_edges)
                    if sr._static_edges is not None and len(sr._static_edges) == len(vals) + 1
                    else [float(i) for i in range(len(vals) + 1)]
                )
            sr._static_x = edges
            sr._static_y = vals
            sr._is_callable = False
            sr._is_iterator = False
            self._current_data[series] = (list(edges), list(vals))
            return self

        if y is not None:
            xs = _to_float_list(x_or_y)
            ys = _to_float_list(y)
            if len(xs) != len(ys):
                raise ValueError("set_data(x, y) requires equal lengths.")
        else:
            ys = _to_float_list(x_or_y)
            xs = [float(i) for i in range(len(ys))]
        sr._static_x = xs
        sr._static_y = ys
        sr._is_callable = False
        sr._is_iterator = False
        self._current_data[series] = (list(xs), list(ys))
        return self

    def add_points(
        self,
        x_or_y: float | Sequence[float],
        y: float | Sequence[float] | None = None,
        *,
        series: int = 0,
    ) -> Step:
        """Append one or more step points to an existing `mode='step'` series."""
        if not (0 <= series < len(self._series)):
            raise IndexError(f"Step series index {series} out of range.")
        sr = self._series[series]
        cur_x, cur_y = self._current_data[series]
        if _is_scalar_number(x_or_y):
            if y is not None and _is_scalar_number(y):
                add_x = [float(x_or_y)]
                add_y = [float(y)]
            else:
                next_x = (cur_x[-1] + 1.0) if cur_x else 0.0
                add_x = [next_x]
                add_y = [float(x_or_y)]
        else:
            if y is not None:
                add_x = _to_float_list(x_or_y)
                add_y = _to_float_list(y)
                if len(add_x) != len(add_y):
                    raise ValueError("add_points(x, y) requires equal lengths.")
            else:
                add_y = _to_float_list(x_or_y)
                base_x = (cur_x[-1] + 1.0) if cur_x else 0.0
                add_x = [base_x + float(i) for i in range(len(add_y))]

        new_x = (cur_x + add_x)[-sr.max_points :]
        new_y = (cur_y + add_y)[-sr.max_points :]
        sr._static_x = list(new_x)
        sr._static_y = list(new_y)
        self._current_data[series] = (new_x, new_y)
        return self

    @property
    def is_dynamic(self) -> bool:
        return any(s.is_dynamic for s in self._series)

    def reset_cursor(self) -> None:
        for s in self._series:
            s.reset_cursor()

    def evaluate_tick_update(
        self,
        t: float,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        updates: list[dict[str, Any]] = []
        for i, s in enumerate(self._series):
            if step_index is None:
                xs, ys = s.advance_live(t)
            else:
                xs, ys = s.sample_at_index(step_index, t)
            self._current_data[i] = (xs, ys)
            updates.append({"x": xs, "y": ys})
        return {"id": self.id, "series_data": updates}

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any],
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 60,
    ) -> dict[str, Any]:
        resolved = resolve_cell_style(theme_dict, self._style_overrides, self.color)
        series_specs: list[dict[str, Any]] = []
        used_icons: dict[str, dict[str, Any]] = {}

        for idx, s in enumerate(self._series):
            frames: list[dict[str, list[float]]] | None = None
            if bake_duration is not None and s.is_dynamic:
                s.reset_cursor()
                n_frames = max(1, int(round(bake_duration * fps)))
                frames = []
                for f_i in range(n_frames):
                    fx_s, fy_s = s.sample_at_index(f_i, f_i / max(1, fps))
                    frames.append({"x": fx_s, "y": fy_s})
                xs, ys = frames[0]["x"], frames[0]["y"]
                s.reset_cursor()
            elif s.is_dynamic:
                eff_idx = 0 if step_index is None else max(0, int(step_index))
                xs, ys = s.sample_at_index(eff_idx, t)
            else:
                xs, ys = self._current_data[idx]

            if s.marker and s.marker.startswith("icon_") and s.marker in self._icons_registry:
                used_icons[s.marker] = self._icons_registry[s.marker].to_dict()

            series_specs.append(
                {
                    "mode": s.mode,
                    "where": s.where,
                    "label": s.label,
                    "x": xs,
                    "y": ys,
                    "color": s.color,
                    "linestyle": s.linestyle,
                    "riser_style": s.riser_style,
                    "linewidth": s.linewidth,
                    "marker": s.marker,
                    "marker_size": s.marker_size,
                    "fill": s.fill,
                    "fill_alpha": s.fill_alpha,
                    "baseline": s.baseline,
                    "alpha": s.alpha,
                    "frames": frames,
                }
            )

        cell_tmp = {
            "orientation": self.orientation,
            "series": series_specs,
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "ymin": self.ymin,
            "ymax": self.ymax,
        }
        bx0, bx1, by0, by1 = _compute_step_bounds(cell_tmp)
        compiled_th = [th.compile_spec(bx0, bx1, by0, by1) for th in self._thresholds]

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "orientation": self.orientation,
            "unit": self.unit,
            "precision": self.precision,
            "label": self.label,
            "xlabel": self.xlabel,
            "ylabel": self.ylabel,
            "xscale": self.xscale,
            "yscale": self.yscale,
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "xstep": self.xstep,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "ystep": self.ystep,
            "grid": self.grid,
            "legend": normalize_legend_pos(self.legend),
            "color": None,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": resolved,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "icons": used_icons if used_icons else None,
            "thresholds": compiled_th,
            "series": series_specs,
        }


def step(
    x_or_source: Any = None,
    y: Any = None,
    *,
    where: str = "post",
    orientation: str = "v",
    linestyle: str = "solid",
    riser_style: str | bool | None = None,
    linewidth: float = 2.4,
    marker: Any = None,
    s: float = 7.0,
    fill: bool = False,
    fill_alpha: float = 0.18,
    baseline: float | None = None,
    alpha: float = 0.95,
    color: str | Sequence[str] | None = None,
    label: str = "",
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
) -> Step:
    """Create a standalone 2D staircase `Step` visual (`where='post' | 'pre' | 'mid'`)."""
    return Step(
        x_or_source,
        y,
        mode="step",
        where=where,
        orientation=orientation,
        linestyle=linestyle,
        riser_style=riser_style,
        linewidth=linewidth,
        marker=marker,
        s=s,
        fill=fill,
        fill_alpha=fill_alpha,
        baseline=baseline,
        alpha=alpha,
        color=color,
        label=label,
        max_points=max_points,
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


def stairs(
    values: Any = None,
    edges: Any = None,
    *,
    orientation: str = "v",
    baseline: float | None = 0.0,
    fill: bool = False,
    fill_alpha: float = 0.22,
    linestyle: str = "solid",
    riser_style: str | bool | None = None,
    linewidth: float = 2.4,
    marker: Any = None,
    s: float = 7.0,
    alpha: float = 0.95,
    color: str | Sequence[str] | None = None,
    label: str = "",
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
) -> Step:
    """Create a binned interval `Step` visual (`N` `values` over `N + 1` `edges`, `mode='stairs'`)."""
    return Step(
        values,
        edges,
        mode="stairs",
        where="post",
        orientation=orientation,
        linestyle=linestyle,
        riser_style=riser_style,
        linewidth=linewidth,
        marker=marker,
        s=s,
        fill=fill,
        fill_alpha=fill_alpha,
        baseline=baseline,
        alpha=alpha,
        color=color,
        label=label,
        max_points=max_points,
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


# ---------------------------------------------------------------------------
# Shared Bounds & Renderer Helpers (Pillow, SVG, Terminal ANSI)
# ---------------------------------------------------------------------------


def _compute_step_bounds(cell: dict[str, Any]) -> tuple[float, float, float, float]:
    orient = str(cell.get("orientation", "v"))
    equiv_series: list[dict[str, Any]] = []
    for sr in cell.get("series", []):
        cs_list = [float(v) for v in sr.get("x", []) if math.isfinite(float(v))]
        vs_list = [float(v) for v in sr.get("y", []) if math.isfinite(float(v))]
        b_raw = sr.get("baseline")
        if isinstance(b_raw, (int, float)) and math.isfinite(float(b_raw)):
            vs_list.append(float(b_raw))
        elif sr.get("fill"):
            vs_list.append(0.0)

        if orient == "h":
            n_m = max(len(vs_list), len(cs_list))
            if n_m > 0 and vs_list and cs_list:
                # Pad shorter list with its last finite element so compute_axis2d_bounds inspects all extremes
                pad_v = vs_list + [vs_list[-1]] * max(0, n_m - len(vs_list))
                pad_c = cs_list + [cs_list[-1]] * max(0, n_m - len(cs_list))
                equiv_series.append({"x": pad_v, "y": pad_c})
        else:
            n_m = max(len(cs_list), len(vs_list))
            if n_m > 0 and cs_list and vs_list:
                pad_c = cs_list + [cs_list[-1]] * max(0, n_m - len(cs_list))
                pad_v = vs_list + [vs_list[-1]] * max(0, n_m - len(vs_list))
                equiv_series.append({"x": pad_c, "y": pad_v})

    bx0, bx1, by0, by1 = compute_axis2d_bounds(
        equiv_series,
        cell.get("xlim"),
        cell.get("ylim"),
        xmin=cell.get("xmin"),
        xmax=cell.get("xmax"),
        ymin=cell.get("ymin"),
        ymax=cell.get("ymax"),
        thresholds=cell.get("thresholds") or (),
    )
    if orient == "h":
        x_span = max(1e-9, bx1 - bx0)
        pad = x_span * 0.08
        if cell.get("xlim") is None and cell.get("xmin") is None and bx0 < 0:
            bx0 -= pad
        if cell.get("xlim") is None and cell.get("xmax") is None and bx1 > 0:
            bx1 += pad
    return (bx0, bx1, by0, by1)


def _cv_to_xy(orient: str, c: float, v: float) -> tuple[float, float]:
    return (v, c) if orient == "h" else (c, v)


def _build_fill_polygon_cv(geom: StepGeometry, base_v: float) -> list[tuple[float, float]]:
    if not geom.plateaus:
        return []
    pts: list[tuple[float, float]] = [(geom.plateaus[0].c0, base_v)]
    for pl in geom.plateaus:
        pts.append((pl.c0, pl.val))
        pts.append((pl.c1, pl.val))
    pts.append((geom.plateaus[-1].c1, base_v))
    return pts


def _draw_step_marker_pillow(
    pdraw: ImageDraw.ImageDraw,
    plot_layer: Image.Image,
    px: float,
    py: float,
    mk: str,
    msize: float,
    is_closed: bool,
    s_col: str,
    center_bg: tuple[int, int, int, int],
    icons_map: dict[str, Any],
    rgba: Callable[[str, float], tuple[int, int, int, int]],
    s: float,
) -> None:
    if mk.startswith("icon_") and is_closed:
        ic_spec = icons_map.get(mk)
        if ic_spec is not None:
            draw_icon_on_pillow(
                plot_layer,
                ic_spec,
                px,
                py,
                msize * 1.15 * s,
                s_col,
                1.0,
            )
            return

    r = (msize * 0.52) * s
    lw_o = max(1, int(round(1.8 * s)))
    if not is_closed:
        pdraw.ellipse(
            [px - r, py - r, px + r, py + r],
            fill=center_bg,
            outline=rgba(s_col, 1.0),
            width=lw_o,
        )
        return

    if mk in ("circle", "dot"):
        pdraw.ellipse(
            [px - r, py - r, px + r, py + r],
            fill=rgba(s_col, 1.0),
            outline=rgba(s_col, 1.0),
            width=lw_o,
        )
        return

    poly = _marker_polygon(px, py, r * 1.15, mk)
    if poly:
        pdraw.polygon(poly, fill=rgba(s_col, 1.0), outline=rgba(s_col, 1.0))


def _render_step_pillow(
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
    orient = str(cell.get("orientation", "v"))
    icons_map = cell.get("icons") or helpers.get("icons") or {}

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    series_list = cell.get("series", [])
    leg_mode = normalize_legend_pos(cell.get("legend", True))
    thresholds = cell.get("thresholds") or []
    leg_items_all = list(series_list) + [
        {"label": th.get("label", ""), "color": th.get("color"), "linestyle": th.get("linestyle", "dashed")}
        for th in thresholds
        if th.get("in_legend") and str(th.get("label", "")).strip()
    ]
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

    if label:
        hdr_raw = f"┤ {label} ├" if is_mono else label
        hdr_fit = _truncate_text_pillow(
            tdraw, hdr_raw, f_hdr, cw_i - pad_x * 2.0 - badge_reserve
        )
        tdraw.text((pad_x, 13.0 * fscale * s), hdr_fit, fill=rgba(txt_hex, txt_op), font=f_hdr)

    leg_avail_w = cw_i - pad_x * 2.0 - (badge_reserve if (eff_leg == "top" and not label) else 0.0)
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

    x_min, x_max, y_min, y_max = _compute_step_bounds(cell)
    est_ax_h = max(32.0 * s, ch_i - top_pad - bot_pad)
    y_ticks = compute_axis_ticks(
        y_min,
        y_max,
        max(3, int(est_ax_h / (52.0 * s))),
        step=cell.get("ystep"),
        explicit_min=cell.get("ymin"),
    )
    vis_y_ticks = [yt for yt in y_ticks if y_min - 1e-9 <= yt <= y_max + 1e-9]
    max_ytick_w = max(
        (tdraw.textlength(format_tick_number(yt), font=f_tick) for yt in vis_y_ticks),
        default=20.0 * s,
    )

    left_pad = (
        max(58.0 * fscale * s, 38.0 * fscale * s + max_ytick_w)
        if ylabel
        else max(44.0 * fscale * s, 22.0 * fscale * s + max_ytick_w)
    )
    est_ax_w = max(40.0 * s, cw_i - left_pad - 22.0 * fscale * s)
    x_ticks = compute_axis_ticks(
        x_min,
        x_max,
        max(3, int(est_ax_w / (85.0 * s))),
        step=cell.get("xstep"),
        explicit_min=cell.get("xmin"),
    )
    vis_x_ticks = [xt for xt in x_ticks if x_min - 1e-9 <= xt <= x_max + 1e-9]
    half_last_xw = (
        0.5 * tdraw.textlength(format_tick_number(vis_x_ticks[-1]), font=f_tick)
        if vis_x_ticks
        else 0.0
    )
    right_pad = max(22.0 * fscale * s, half_last_xw + 14.0 * s)

    ax_x = left_pad
    ax_y = top_pad
    ax_w = max(40.0 * s, cw_i - left_pad - right_pad)
    ax_h = max(32.0 * s, ch_i - top_pad - bot_pad)

    def to_px_x(xv: float) -> float:
        return ax_x + ((xv - x_min) / (x_max - x_min or 1.0)) * ax_w

    def to_px_y(yv: float) -> float:
        return ax_y + ax_h - ((yv - y_min) / (y_max - y_min or 1.0)) * ax_h

    grid_rgba = rgba(ink_hex, 0.16)
    spine_rgba = rgba(ink_hex, 0.36)
    show_grid = bool(cell.get("grid", True))

    y_lbl_stride = max(1, math.ceil(len(vis_y_ticks) / max(2, int(ax_h / (18.0 * s)))))
    for y_i, yt in enumerate(vis_y_ticks):
        py = to_px_y(yt)
        if show_grid:
            tdraw.line([(ax_x, py), (ax_x + ax_w, py)], fill=grid_rgba, width=max(1, int(round(s))))
        if y_i % y_lbl_stride == 0:
            tdraw.text((ax_x - 8 * s, py), format_tick_number(yt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")

    x_lbl_stride = max(1, math.ceil(len(vis_x_ticks) / max(2, int(ax_w / (38.0 * s)))))
    for x_i, xt in enumerate(vis_x_ticks):
        px = to_px_x(xt)
        if show_grid:
            tdraw.line([(px, ax_y), (px, ax_y + ax_h)], fill=grid_rgba, width=max(1, int(round(s))))
        if x_i % x_lbl_stride == 0:
            tdraw.text((px, ax_y + ax_h + 7 * s), format_tick_number(xt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")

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

    pw_i = max(4, int(round(ax_w)))
    ph_i = max(4, int(round(ax_h)))
    plot_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))

    def to_local_x(xv: float) -> float:
        return ((xv - x_min) / (x_max - x_min or 1.0)) * pw_i

    def to_local_y(yv: float) -> float:
        return ph_i - ((yv - y_min) / (y_max - y_min or 1.0)) * ph_i

    def to_local_cv(cv: float, vv: float) -> tuple[float, float]:
        dx, dy = _cv_to_xy(orient, cv, vv)
        return (to_local_x(dx), to_local_y(dy))

    if thresholds:
        plot_layer = render_thresholds_pillow_fills(
            plot_layer, thresholds, to_local_x, to_local_y, rgba
        )

    center_bg = rgba(cs["accent"] if is_rev else "#0f172a", 1.0)

    for idx, sr in enumerate(series_list):
        cs_arr = sr.get("x", [])
        vs_arr = sr.get("y", [])
        mode = str(sr.get("mode", "step"))
        where = str(sr.get("where", "post"))
        b_raw = sr.get("baseline")
        baseline = float(b_raw) if isinstance(b_raw, (int, float)) else None
        geom = build_step_geometry(mode, where, cs_arr, vs_arr, baseline)
        if not geom.plateaus and not geom.polyline:
            continue

        s_col = (
            cs["reverse_ink"]
            if (is_rev and idx == 0 and not sr.get("color"))
            else pick_series_color(sr.get("color"), idx, cs["accent"])
        )
        s_alpha = float(sr.get("alpha", 0.95))

        # 1. Optional shaded polygon fill to baseline (or 0.0)
        if sr.get("fill") and geom.plateaus:
            fill_alpha = float(sr.get("fill_alpha", 0.18))
            base_v = baseline if baseline is not None else 0.0
            poly_cv = _build_fill_polygon_cv(geom, base_v)
            poly_px = [to_local_cv(c, v) for c, v in poly_cv]
            if fill_alpha > 0 and len(poly_px) >= 3:
                area_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
                ImageDraw.Draw(area_layer).polygon(poly_px, fill=rgba(s_col, fill_alpha * s_alpha))
                plot_layer = Image.alpha_composite(plot_layer, area_layer)

        pdraw = ImageDraw.Draw(plot_layer)
        lw_px = max(1, int(round(float(sr.get("linewidth", 2.4)) * s)))
        ls = str(sr.get("linestyle", "solid"))
        rs_raw = sr.get("riser_style")
        eff_riser = ls if rs_raw is None else str(rs_raw)

        # 2. Stroke: single continuous polyline when riser_style matches linestyle, else split plateaus + risers
        if eff_riser == ls and len(geom.polyline) >= 2:
            pts_px = [to_local_cv(c, v) for c, v in geom.polyline]
            _draw_dashed_polyline_pillow(pdraw, pts_px, rgba(s_col, s_alpha), lw_px, ls, s)
        else:
            for pl in geom.plateaus:
                p0 = to_local_cv(pl.c0, pl.val)
                p1 = to_local_cv(pl.c1, pl.val)
                _draw_dashed_polyline_pillow(pdraw, [p0, p1], rgba(s_col, s_alpha), lw_px, ls, s)
            if eff_riser != "none":
                r_lw = max(1, int(round(lw_px * 0.85)))
                for rc, rv0, rv1 in geom.risers:
                    p0 = to_local_cv(rc, rv0)
                    p1 = to_local_cv(rc, rv1)
                    _draw_dashed_polyline_pillow(
                        pdraw, [p0, p1], rgba(s_col, s_alpha * 0.78), r_lw, eff_riser, s
                    )

        # 3. Optional markers (including closed/open discontinuity rings when riser_style == 'none')
        mk = sr.get("marker")
        if mk:
            msize = float(sr.get("marker_size", 7.0))
            if eff_riser == "none" and mode == "step" and where in ("post", "pre") and len(geom.plateaus) >= 1:
                for pl in geom.plateaus:
                    p_s = to_local_cv(pl.c0, pl.val)
                    p_e = to_local_cv(pl.c1, pl.val)
                    _draw_step_marker_pillow(
                        pdraw, plot_layer, p_s[0], p_s[1], str(mk), msize, pl.closed_start, s_col, center_bg, icons_map, rgba, s
                    )
                    _draw_step_marker_pillow(
                        pdraw, plot_layer, p_e[0], p_e[1], str(mk), msize, pl.closed_end, s_col, center_bg, icons_map, rgba, s
                    )
                # Isolated endpoint knot (first point for 'pre', last point for 'post')
                extra_knot = geom.knots[0] if where == "pre" else geom.knots[-1]
                pk = to_local_cv(extra_knot[0], extra_knot[1])
                _draw_step_marker_pillow(
                    pdraw, plot_layer, pk[0], pk[1], str(mk), msize, True, s_col, center_bg, icons_map, rgba, s
                )
            else:
                for kc, kv, k_closed in geom.knots:
                    pk = to_local_cv(kc, kv)
                    _draw_step_marker_pillow(
                        pdraw, plot_layer, pk[0], pk[1], str(mk), msize, k_closed, s_col, center_bg, icons_map, rgba, s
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

    if leg_rows:
        base_leg_y = top_leg_y0 if eff_leg == "top" else (ax_y + ax_h + axes_bot_h)
        sw_len = 14.0 * fscale * s
        sw_gap = 5.0 * fscale * s
        it_gap = 16.0 * fscale * s
        for r_idx, row_items in enumerate(leg_rows):
            cur_x = pad_x
            ly_mid = base_leg_y + r_idx * leg_row_h + 7.0 * fscale * s
            for s_lbl, s_col_l, ls_l, item_w in row_items:
                _draw_dashed_polyline_pillow(
                    tdraw,
                    [(cur_x, ly_mid), (cur_x + sw_len, ly_mid)],
                    rgba(s_col_l, 1.0),
                    max(2, int(round(2.4 * s))),
                    ls_l,
                    s,
                )
                tdraw.text(
                    (cur_x + sw_len + sw_gap, ly_mid),
                    s_lbl,
                    fill=rgba(txt_hex, 0.92),
                    font=f_leg,
                    anchor="lm",
                )
                cur_x += item_w + it_gap


def _render_step_marker_svg(
    px: float,
    py: float,
    mk: str,
    msize: float,
    is_closed: bool,
    s_col: str,
    center_bg_hex: str,
    icons_map: dict[str, Any],
) -> str:
    if mk.startswith("icon_") and is_closed:
        ic_spec = icons_map.get(mk)
        if ic_spec is not None:
            return render_icon_svg_markup(ic_spec, px, py, msize * 1.15, s_col, 1.0)

    r = msize * 0.52
    if not is_closed:
        return (
            f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{r:.1f}" '
            f'fill="{center_bg_hex}" stroke="{s_col}" stroke-width="1.8" />'
        )
    if mk in ("circle", "dot"):
        return f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{r:.1f}" fill="{s_col}" />'
    poly = _marker_polygon(px, py, r * 1.15, mk)
    if poly:
        pts_s = " ".join(f"{x:.1f},{y:.1f}" for x, y in poly)
        return f'<polygon points="{pts_s}" fill="{s_col}" />'
    return f'<circle cx="{px:.1f}" cy="{py:.1f}" r="{r:.1f}" fill="{s_col}" />'


def _render_step_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    out: list[str] = []
    orient = str(cell.get("orientation", "v"))
    icons_map = cell.get("icons") or {}

    is_mono = cs["variant"] == "text"
    is_rev = cs["variant"] == "reverse"
    fam_esc = html.escape(MONOSPACE_STACK if is_mono else cs["font"], quote=True)

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    series_list = cell.get("series", [])
    leg_mode = normalize_legend_pos(cell.get("legend", True))
    thresholds = cell.get("thresholds") or []
    leg_items_all = list(series_list) + [
        {"label": th.get("label", ""), "color": th.get("color"), "linestyle": th.get("linestyle", "dashed")}
        for th in thresholds
        if th.get("in_legend") and str(th.get("label", "")).strip()
    ]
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

    pad_x = 20.0
    badge_reserve = (72.0 if is_mono else 28.0) if is_dyn else 0.0

    if label:
        hdr_raw = f"┤ {label} ├" if is_mono else label
        max_chars = max(4, int((rw - pad_x * 2.0 - badge_reserve) / (8.4 * fscale)))
        hdr_fit = (hdr_raw[: max_chars - 1] + "…") if len(hdr_raw) > max_chars else hdr_raw
        out.append(
            f'<text x="{rx + pad_x:.1f}" y="{ry + 25.0 * fscale:.1f}" fill="{txt_hex}" '
            f'fill-opacity="{txt_op:.2f}" font-family="{fam_esc}" '
            f'font-size="{14.0 * fscale:.1f}" font-weight="700">{html.escape(hdr_fit)}</text>'
        )

    leg_avail_w = rw - pad_x * 2.0 - (badge_reserve if (eff_leg == "top" and not label) else 0.0)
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

    x_min, x_max, y_min, y_max = _compute_step_bounds(cell)
    est_ax_h = max(32.0, rh - top_pad - bot_pad)
    y_ticks = compute_axis_ticks(
        y_min, y_max, max(3, int(est_ax_h / 52.0)), step=cell.get("ystep"), explicit_min=cell.get("ymin")
    )
    vis_y_ticks = [yt for yt in y_ticks if y_min - 1e-9 <= yt <= y_max + 1e-9]
    max_ytick_w = max((len(format_tick_number(yt)) * 6.8 * fscale for yt in vis_y_ticks), default=20.0)

    left_pad = (
        max(58.0 * fscale, 38.0 * fscale + max_ytick_w)
        if ylabel
        else max(44.0 * fscale, 22.0 * fscale + max_ytick_w)
    )
    est_ax_w = max(40.0, rw - left_pad - 22.0 * fscale)
    x_ticks = compute_axis_ticks(
        x_min, x_max, max(3, int(est_ax_w / 85.0)), step=cell.get("xstep"), explicit_min=cell.get("xmin")
    )
    vis_x_ticks = [xt for xt in x_ticks if x_min - 1e-9 <= xt <= x_max + 1e-9]
    half_last_xw = 0.5 * len(format_tick_number(vis_x_ticks[-1])) * 6.8 * fscale if vis_x_ticks else 0.0
    right_pad = max(22.0 * fscale, half_last_xw + 14.0)

    ax_x = rx + left_pad
    ax_y = ry + top_pad
    ax_w = max(40.0, rw - left_pad - right_pad)
    ax_h = max(32.0, rh - top_pad - bot_pad)

    def to_svg_x(xv: float) -> float:
        return ax_x + ((xv - x_min) / (x_max - x_min or 1.0)) * ax_w

    def to_svg_y(yv: float) -> float:
        return ax_y + ax_h - ((yv - y_min) / (y_max - y_min or 1.0)) * ax_h

    def to_svg_cv(cv: float, vv: float) -> tuple[float, float]:
        dx, dy = _cv_to_xy(orient, cv, vv)
        return (to_svg_x(dx), to_svg_y(dy))

    show_grid = bool(cell.get("grid", True))
    y_lbl_stride = max(1, math.ceil(len(vis_y_ticks) / max(2, int(ax_h / 18.0))))
    for y_i, yt in enumerate(vis_y_ticks):
        py = to_svg_y(yt)
        if show_grid:
            out.append(
                f'<line x1="{ax_x:.1f}" y1="{py:.1f}" x2="{ax_x + ax_w:.1f}" y2="{py:.1f}" '
                f'stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />'
            )
        if y_i % y_lbl_stride == 0:
            out.append(
                f'<text x="{ax_x - 8:.1f}" y="{py:.1f}" text-anchor="end" dominant-baseline="central" '
                f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{fam_esc}" '
                f'font-size="{11.0 * fscale:.1f}">{html.escape(format_tick_number(yt))}</text>'
            )

    x_lbl_stride = max(1, math.ceil(len(vis_x_ticks) / max(2, int(ax_w / 38.0))))
    for x_i, xt in enumerate(vis_x_ticks):
        px = to_svg_x(xt)
        if show_grid:
            out.append(
                f'<line x1="{px:.1f}" y1="{ax_y:.1f}" x2="{px:.1f}" y2="{ax_y + ax_h:.1f}" '
                f'stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />'
            )
        if x_i % x_lbl_stride == 0:
            out.append(
                f'<text x="{px:.1f}" y="{ax_y + ax_h + 15.0 * fscale:.1f}" text-anchor="middle" '
                f'fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{fam_esc}" '
                f'font-size="{11.0 * fscale:.1f}">{html.escape(format_tick_number(xt))}</text>'
            )

    out.append(
        f'<path d="M {ax_x:.1f} {ax_y:.1f} L {ax_x:.1f} {ax_y + ax_h:.1f} L {ax_x + ax_w:.1f} {ax_y + ax_h:.1f}" '
        f'fill="none" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1.2" />'
    )

    if xlabel:
        out.append(
            f'<text x="{ax_x + ax_w / 2.0:.1f}" y="{ax_y + ax_h + 33.0 * fscale:.1f}" text-anchor="middle" '
            f'fill="{ink_hex}" fill-opacity="{min(1.0, ink_op + 0.12):.2f}" font-family="{fam_esc}" '
            f'font-size="{12.0 * fscale:.1f}" font-weight="600">{html.escape(xlabel)}</text>'
        )
    if ylabel:
        yl_x = max(rx + 12.0 * fscale, ax_x - 16.0 * fscale - max_ytick_w)
        yl_y = ax_y + ax_h / 2.0
        out.append(
            f'<text x="{yl_x:.1f}" y="{yl_y:.1f}" text-anchor="middle" '
            f'transform="rotate(-90 {yl_x:.1f} {yl_y:.1f})" '
            f'fill="{ink_hex}" fill-opacity="{min(1.0, ink_op + 0.12):.2f}" font-family="{fam_esc}" '
            f'font-size="{12.0 * fscale:.1f}" font-weight="600">{html.escape(ylabel)}</text>'
        )

    clip_id = f"fx_step_clip_{html.escape(str(cell.get('id', '0')))}"
    out.append(
        f'<defs><clipPath id="{clip_id}"><rect x="{ax_x:.1f}" y="{ax_y:.1f}" width="{ax_w:.1f}" height="{ax_h:.1f}" /></clipPath></defs>'
    )
    out.append(f'<g clip-path="url(#{clip_id})">')

    if thresholds:
        out.extend(render_thresholds_svg_fills(thresholds, to_svg_x, to_svg_y))

    center_bg_hex = str(cs["accent"] if is_rev else "#0f172a")

    for idx, sr in enumerate(series_list):
        cs_arr = sr.get("x", [])
        vs_arr = sr.get("y", [])
        mode = str(sr.get("mode", "step"))
        where = str(sr.get("where", "post"))
        b_raw = sr.get("baseline")
        baseline = float(b_raw) if isinstance(b_raw, (int, float)) else None
        geom = build_step_geometry(mode, where, cs_arr, vs_arr, baseline)
        if not geom.plateaus and not geom.polyline:
            continue

        s_col = (
            str(cs["reverse_ink"])
            if (is_rev and idx == 0 and not sr.get("color"))
            else pick_series_color(sr.get("color"), idx, str(cs["accent"]))
        )
        s_alpha = float(sr.get("alpha", 0.95))

        if sr.get("fill") and geom.plateaus:
            fill_alpha = float(sr.get("fill_alpha", 0.18))
            base_v = baseline if baseline is not None else 0.0
            poly_cv = _build_fill_polygon_cv(geom, base_v)
            poly_pts = " ".join(f"{to_svg_cv(c, v)[0]:.1f},{to_svg_cv(c, v)[1]:.1f}" for c, v in poly_cv)
            out.append(
                f'<polygon points="{poly_pts}" fill="{s_col}" fill-opacity="{fill_alpha * s_alpha:.3f}" />'
            )

        lw = float(sr.get("linewidth", 2.4))
        ls = str(sr.get("linestyle", "solid"))
        rs_raw = sr.get("riser_style")
        eff_riser = ls if rs_raw is None else str(rs_raw)

        if eff_riser == ls and len(geom.polyline) >= 2:
            pts_s = " ".join(f"{to_svg_cv(c, v)[0]:.1f},{to_svg_cv(c, v)[1]:.1f}" for c, v in geom.polyline)
            out.append(
                f'<polyline points="{pts_s}" fill="none" stroke="{s_col}" stroke-opacity="{s_alpha:.2f}" '
                f'stroke-width="{lw:.1f}" stroke-linejoin="round" stroke-linecap="round"{_svg_dash_attr(ls, lw)} />'
            )
        else:
            for pl in geom.plateaus:
                p0 = to_svg_cv(pl.c0, pl.val)
                p1 = to_svg_cv(pl.c1, pl.val)
                out.append(
                    f'<line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
                    f'stroke="{s_col}" stroke-opacity="{s_alpha:.2f}" stroke-width="{lw:.1f}" '
                    f'stroke-linecap="round"{_svg_dash_attr(ls, lw)} />'
                )
            if eff_riser != "none":
                r_lw = max(1.0, lw * 0.82)
                for rc, rv0, rv1 in geom.risers:
                    p0 = to_svg_cv(rc, rv0)
                    p1 = to_svg_cv(rc, rv1)
                    out.append(
                        f'<line x1="{p0[0]:.1f}" y1="{p0[1]:.1f}" x2="{p1[0]:.1f}" y2="{p1[1]:.1f}" '
                        f'stroke="{s_col}" stroke-opacity="{s_alpha * 0.78:.2f}" stroke-width="{r_lw:.1f}" '
                        f'stroke-linecap="round"{_svg_dash_attr(eff_riser, r_lw)} />'
                    )

        mk = sr.get("marker")
        if mk:
            msize = float(sr.get("marker_size", 7.0))
            if eff_riser == "none" and mode == "step" and where in ("post", "pre") and len(geom.plateaus) >= 1:
                for pl in geom.plateaus:
                    p_s = to_svg_cv(pl.c0, pl.val)
                    p_e = to_svg_cv(pl.c1, pl.val)
                    out.append(_render_step_marker_svg(p_s[0], p_s[1], str(mk), msize, pl.closed_start, s_col, center_bg_hex, icons_map))
                    out.append(_render_step_marker_svg(p_e[0], p_e[1], str(mk), msize, pl.closed_end, s_col, center_bg_hex, icons_map))
                extra_knot = geom.knots[0] if where == "pre" else geom.knots[-1]
                pk = to_svg_cv(extra_knot[0], extra_knot[1])
                out.append(_render_step_marker_svg(pk[0], pk[1], str(mk), msize, True, s_col, center_bg_hex, icons_map))
            else:
                for kc, kv, k_closed in geom.knots:
                    pk = to_svg_cv(kc, kv)
                    out.append(_render_step_marker_svg(pk[0], pk[1], str(mk), msize, k_closed, s_col, center_bg_hex, icons_map))

    if thresholds:
        out.extend(
            render_thresholds_svg_overlays(
                thresholds, to_svg_x, to_svg_y, ax_x, ax_y, ax_w, ax_h, fam_esc, fscale
            )
        )

    out.append("</g>")

    if leg_rows:
        base_leg_y = (ry + top_leg_y0) if eff_leg == "top" else (ax_y + ax_h + axes_bot_h)
        sw_len = 14.0 * fscale
        sw_gap = 5.0 * fscale
        it_gap = 16.0 * fscale
        for r_idx, row_items in enumerate(leg_rows):
            cur_x = rx + pad_x
            ly_mid = base_leg_y + r_idx * leg_row_h + 7.0 * fscale
            for s_lbl, s_col_l, ls_l, item_w in row_items:
                out.append(
                    f'<line x1="{cur_x:.1f}" y1="{ly_mid:.1f}" x2="{cur_x + sw_len:.1f}" y2="{ly_mid:.1f}" '
                    f'stroke="{s_col_l}" stroke-width="2.4" stroke-linecap="round"{_svg_dash_attr(ls_l, 2.4)} />'
                )
                out.append(
                    f'<text x="{cur_x + sw_len + sw_gap:.1f}" y="{ly_mid:.1f}" dominant-baseline="central" '
                    f'fill="{txt_hex}" fill-opacity="0.92" font-family="{fam_esc}" '
                    f'font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(s_lbl)}</text>'
                )
                cur_x += item_w + it_gap

    return out


def _render_step_tui(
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
    orient = str(cell.get("orientation", "v"))

    series_list = cell.get("series", [])
    thresholds_tui = cell.get("thresholds") or []
    x_min, x_max, y_min, y_max = _compute_step_bounds(cell)

    leg_mode = normalize_legend_pos(cell.get("legend", True))
    has_labels = leg_mode != "none" and any(str(sr.get("label", "")).strip() for sr in series_list)
    legend_h = 1 if (has_labels and interior_h >= 6) else 0
    bottom_h = 2 if interior_h >= 5 else 1
    canvas_h = max(2, interior_h - legend_h - bottom_h)

    y_mid_raw = (y_min + y_max) / 2.0
    if abs(y_mid_raw) < 0.01 * max(1e-9, y_max - y_min):
        y_mid_raw = 0.0
    y_lbl_top = format_tick_number(y_max)
    y_lbl_mid = format_tick_number(y_mid_raw)
    y_lbl_bot = format_tick_number(y_min)
    y_col_w = min(max(len(y_lbl_top), len(y_lbl_mid), len(y_lbl_bot)) + 2, max(6, inner_w // 3))
    canvas_w = max(4, inner_w - y_col_w - 1)
    right_pad = max(0, inner_w - y_col_w - canvas_w)

    braille = BrailleCanvas(canvas_w, canvas_h)

    def to_b_xy(xv: float, yv: float) -> tuple[int, int]:
        px = int(round(((xv - x_min) / (x_max - x_min or 1.0)) * (braille.px_w - 1)))
        py = int(round((braille.px_h - 1) - ((yv - y_min) / (y_max - y_min or 1.0)) * (braille.px_h - 1)))
        return (max(0, min(braille.px_w - 1, px)), max(0, min(braille.px_h - 1, py)))

    for th in thresholds_tui:
        th_col = str(th.get("color", "#ef4444"))
        th_ls = str(th.get("linestyle", "dashed"))
        if th_ls == "none":
            continue
        for c_line in th.get("contour_lines") or ():
            for k_i in range(len(c_line) - 1):
                p0 = to_b_xy(float(c_line[k_i][0]), float(c_line[k_i][1]))
                p1 = to_b_xy(float(c_line[k_i + 1][0]), float(c_line[k_i + 1][1]))
                braille.draw_line(p0[0], p0[1], p1[0], p1[1], th_col, linestyle=th_ls)

    for idx, sr in enumerate(series_list):
        cs_arr = sr.get("x", [])
        vs_arr = sr.get("y", [])
        mode = str(sr.get("mode", "step"))
        where = str(sr.get("where", "post"))
        b_raw = sr.get("baseline")
        baseline = float(b_raw) if isinstance(b_raw, (int, float)) else None
        geom = build_step_geometry(mode, where, cs_arr, vs_arr, baseline)
        if not geom.plateaus and not geom.polyline:
            continue

        s_col = pick_series_color(sr.get("color"), idx, primary_accent)
        ls = str(sr.get("linestyle", "solid"))
        rs_raw = sr.get("riser_style")
        eff_riser = ls if rs_raw is None else str(rs_raw)

        for pl in geom.plateaus:
            dx0, dy0 = _cv_to_xy(orient, pl.c0, pl.val)
            dx1, dy1 = _cv_to_xy(orient, pl.c1, pl.val)
            p0 = to_b_xy(dx0, dy0)
            p1 = to_b_xy(dx1, dy1)
            braille.draw_line(p0[0], p0[1], p1[0], p1[1], s_col, linestyle=ls)

        if eff_riser != "none":
            for rc, rv0, rv1 in geom.risers:
                dx0, dy0 = _cv_to_xy(orient, rc, rv0)
                dx1, dy1 = _cv_to_xy(orient, rc, rv1)
                p0 = to_b_xy(dx0, dy0)
                p1 = to_b_xy(dx1, dy1)
                braille.draw_line(p0[0], p0[1], p1[0], p1[1], s_col, linestyle=eff_riser)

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
            swatch = "┏┛" if sr.get("linestyle") == "solid" else "╌"
            entry_vis = f" {swatch} {s_lbl} "
            if vis_len + len(entry_vis) > inner_w:
                break
            col_seq = bg_seq + _ansi_fg(s_col, ansi, bold=True)
            pieces.append(f"{col_seq} {swatch} {c_lbl}{s_lbl} ")
            vis_len += len(entry_vis)
        legend_line = "".join(pieces) + (" " * (inner_w - vis_len))

    if legend_h == 1 and leg_mode == "top":
        rows_out.append(legend_line)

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
        rows_out.append(f"{c_lbl}{y_txt}{c_border}{spine_ch}{bg_seq}{b_line}{' ' * right_pad}")

    rows_out.append(f"{' ' * (y_col_w - 1)}{c_border}└{'─' * canvas_w}{' ' * right_pad}")

    if bottom_h >= 2:
        xl_s = format_tick_number(x_min)
        xr_s = format_tick_number(x_max)
        xlabel = str(cell.get("xlabel", "")).strip()
        if len(xl_s) + len(xr_s) + 2 <= canvas_w:
            mid_space = canvas_w - len(xl_s) - len(xr_s)
            if xlabel and len(xlabel) + 2 <= mid_space:
                lp = (mid_space - len(xlabel)) // 2
                rp = mid_space - len(xlabel) - lp
                mid_str = f"{' ' * lp}{xlabel}{' ' * rp}"
            else:
                mid_str = " " * mid_space
            rows_out.append(f"{' ' * y_col_w}{c_lbl}{xl_s}{mid_str}{xr_s}{' ' * right_pad}")
        else:
            rows_out.append(" " * inner_w)

    if legend_h == 1 and leg_mode == "bottom":
        rows_out.append(legend_line)

    while len(rows_out) < interior_h:
        rows_out.append(" " * inner_w)
    return rows_out[:interior_h]


register_chart_renderers(
    "step",
    pillow=_render_step_pillow,
    svg=_render_step_svg,
    tui=_render_step_tui,
)
