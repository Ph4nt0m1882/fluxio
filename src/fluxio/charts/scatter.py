"""Level-3 `Scatter` 2D point cloud (`Visual` -> `Axis2D` -> `Scatter`) with variable size/color/shape,
in-place post-creation mutation (`add_points`, `set_point`, `set_data`), and radial N-sector overlap fusion."""

from __future__ import annotations
import html
import math
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any
from PIL import Image, ImageDraw
from ..icon import (
    Icon,
    char_display_width,
    draw_icon_on_pillow,
    render_icon_svg_markup,
    terminal_display_width,
)
from ..morph import MorphItem, MorphTimeline, interp_slot_coords, resolve_switch_state
from ..theme import MONOSPACE_STACK, hex_to_rgb, resolve_cell_style
from ..threshold import (
    render_thresholds_pillow_fills,
    render_thresholds_pillow_overlays,
    render_thresholds_svg_fills,
    render_thresholds_svg_overlays,
)
from .base import register_chart_renderers
from .braille import _ansi_fg
from .families import (
    Axis2D,
    compute_axis2d_bounds,
    compute_axis_ticks,
    format_tick_number,
    normalize_axis_limits,
    normalize_legend_pos,
    pick_series_color,
)
from .plot import _draw_dashed_polyline_pillow, _truncate_text_pillow

MARKER_ALIASES: dict[str, str] = {
    "circle": "circle",
    "o": "circle",
    "dot": "circle",
    "square": "square",
    "s": "square",
    "diamond": "diamond",
    "d": "diamond",
    "triangle": "triangle",
    "^": "triangle",
    "plus": "plus",
    "+": "plus",
    "cross": "cross",
    "x": "cross",
}

TUI_MARKER_GLYPHS: dict[str, str] = {
    "circle": "●",
    "square": "■",
    "diamond": "◆",
    "triangle": "▲",
    "plus": "✚",
    "cross": "✖",
}

COLORMAPS: dict[str, tuple[tuple[int, int, int], ...]] = {
    "viridis": (
        (68, 1, 84),
        (59, 82, 139),
        (33, 145, 140),
        (94, 201, 98),
        (253, 231, 37),
    ),
    "plasma": (
        (13, 8, 135),
        (126, 3, 168),
        (204, 71, 120),
        (248, 149, 64),
        (240, 249, 33),
    ),
    "turbo": (
        (48, 18, 59),
        (40, 188, 235),
        (164, 252, 60),
        (251, 126, 33),
        (122, 4, 3),
    ),
    "coolwarm": (
        (59, 76, 192),
        (141, 176, 254),
        (221, 221, 221),
        (244, 154, 123),
        (180, 4, 38),
    ),
    "magma": (
        (0, 0, 4),
        (81, 18, 124),
        (183, 55, 121),
        (252, 137, 97),
        (252, 253, 191),
    ),
}


def normalize_scatter_marker(
    m: str | Icon | None,
    icons_out: dict[str, Icon] | None = None,
) -> str:
    if m is None:
        return "circle"
    if isinstance(m, Icon):
        if icons_out is not None:
            icons_out[m.id] = m
        return m.id
    raw_s = str(m).strip()
    if raw_s.startswith("icon_"):
        return raw_s
    key = raw_s.lower()
    if key in MARKER_ALIASES:
        return MARKER_ALIASES[key]
    raise ValueError(
        f"Invalid scatter marker {m!r}. Expected an fx.Icon or one of: circle ('o'), square ('s'), "
        f"diamond ('d'), triangle ('^'), plus ('+'), cross ('x')."
    )


def _is_scalar_number(obj: Any) -> bool:
    return isinstance(obj, (int, float)) and not isinstance(obj, bool)


def _to_float_list(seq: Any) -> list[float]:
    if hasattr(seq, "tolist"):
        seq = seq.tolist()
    return [float(v) for v in seq]


def _sample_colormap_hex(t: float, cmap_name: str = "viridis") -> str:
    stops = COLORMAPS.get(cmap_name.lower(), COLORMAPS["viridis"])
    u = max(0.0, min(1.0, float(t))) * (len(stops) - 1)
    i0 = min(len(stops) - 2, int(math.floor(u)))
    f = u - i0
    r0, g0, b0 = stops[i0]
    r1, g1, b1 = stops[i0 + 1]
    r = int(round(r0 + (r1 - r0) * f))
    g = int(round(g0 + (g1 - g0) * f))
    b = int(round(b0 + (b1 - b0) * f))
    return f"#{r:02x}{g:02x}{b:02x}"


def _expand_sizes(
    raw_s: Any,
    n: int,
    default_s: float = 8.0,
) -> list[float]:
    if n <= 0:
        return []
    if raw_s is None:
        return [max(1.5, float(default_s))] * n
    if _is_scalar_number(raw_s):
        return [max(1.5, float(raw_s))] * n
    vals = _to_float_list(raw_s)
    if not vals:
        return [max(1.5, float(default_s))] * n
    return [max(1.5, vals[i % len(vals)]) for i in range(n)]


def _expand_markers(
    raw_m: Any,
    n: int,
    default_m: str = "circle",
    icons_out: dict[str, Icon] | None = None,
) -> list[str]:
    if n <= 0:
        return []
    if raw_m is None or isinstance(raw_m, (str, Icon)):
        norm = normalize_scatter_marker(
            raw_m if isinstance(raw_m, (str, Icon)) else default_m,
            icons_out,
        )
        return [norm] * n
    seq = list(raw_m)
    if not seq:
        return [normalize_scatter_marker(default_m, icons_out)] * n
    return [normalize_scatter_marker(seq[i % len(seq)], icons_out) for i in range(n)]


def _expand_colors(
    raw_c: Any,
    n: int,
    cmap: str = "viridis",
) -> tuple[str | None, list[str | None]]:
    """Return `(series_uniform_color, per_point_colors)`."""
    if n <= 0:
        uniform = raw_c if isinstance(raw_c, str) else None
        return (uniform, [])
    if raw_c is None:
        return (None, [None] * n)
    if isinstance(raw_c, str):
        return (raw_c, [raw_c] * n)
    seq = list(raw_c.tolist() if hasattr(raw_c, "tolist") else raw_c)
    if not seq:
        return (None, [None] * n)
    if all(_is_scalar_number(v) for v in seq):
        nums = [float(v) for v in seq]
        lo, hi = min(nums), max(nums)
        span = (hi - lo) if hi > lo else 1.0
        mapped = [
            _sample_colormap_hex(0.5 if hi == lo else (nums[i % len(nums)] - lo) / span, cmap)
            for i in range(n)
        ]
        return (mapped[0], mapped)
    strs = [str(seq[i % len(seq)]) for i in range(n)]
    return (strs[0], strs)


@dataclass
class _ScatterSeries:
    """Internal representation of one mutable or dynamic point-cloud series inside `Scatter`."""

    x_or_source: Any = None
    y_opt: Any = None
    s_raw: Any = 8.0
    color_raw: Any = None
    marker_raw: Any = "circle"
    cmap: str = "viridis"
    alpha: float = 0.90
    label: str = ""
    max_points: int = 120
    source_table_id: str | None = None
    source_x_col: str | None = None
    source_y_col: str | None = None

    _static_x: list[float] = field(default_factory=list, init=False, repr=False)
    _static_y: list[float] = field(default_factory=list, init=False, repr=False)
    _static_sizes: list[float] = field(default_factory=list, init=False, repr=False)
    _static_colors: list[str | None] = field(default_factory=list, init=False, repr=False)
    _static_markers: list[str] = field(default_factory=list, init=False, repr=False)
    _static_uids: list[str] = field(default_factory=list, init=False, repr=False)
    _slot_xs: list[float] = field(default_factory=list, init=False, repr=False)
    _morph: MorphTimeline = field(default_factory=MorphTimeline, init=False, repr=False)
    _uniform_color: str | None = field(default=None, init=False, repr=False)
    _default_size: float = field(default=8.0, init=False, repr=False)
    _default_marker: str = field(default="circle", init=False, repr=False)
    _icons: dict[str, Icon] = field(default_factory=dict, init=False, repr=False)

    _is_callable: bool = field(default=False, init=False, repr=False)
    _is_iterator: bool = field(default=False, init=False, repr=False)
    _iter_items: list[Any] = field(default_factory=list, init=False, repr=False)
    _iter_exhausted: bool = field(default=False, init=False, repr=False)
    _step_cursor: int = field(default=0, init=False, repr=False)
    _callable_rolling: list[tuple[float, float]] = field(default_factory=list, init=False, repr=False)

    def __post_init__(self) -> None:
        self.max_points = max(2, int(self.max_points))
        self.alpha = max(0.05, min(1.0, float(self.alpha)))
        if _is_scalar_number(self.s_raw):
            self._default_size = max(1.5, float(self.s_raw))
        if isinstance(self.marker_raw, (str, Icon)):
            self._default_marker = normalize_scatter_marker(self.marker_raw, self._icons)
        else:
            # Validate sequence markers upfront
            if self.marker_raw is not None:
                normed = [normalize_scatter_marker(m, self._icons) for m in self.marker_raw]
                if normed:
                    self._default_marker = normed[0]

        if self.x_or_source is None and self.y_opt is None:
            self._uniform_color = self.color_raw if isinstance(self.color_raw, str) else None
            return

        if self.y_opt is not None:
            xs = _to_float_list(self.x_or_source)
            ys = _to_float_list(self.y_opt)
            if len(xs) != len(ys):
                raise ValueError(
                    f"Scatter x and y must have identical lengths (got {len(xs)} vs {len(ys)})."
                )
            self._init_static(xs, ys, self.s_raw, self.color_raw, self.marker_raw)
        elif callable(self.x_or_source):
            self._is_callable = True
            if isinstance(self.color_raw, str):
                self._uniform_color = self.color_raw
        elif isinstance(self.x_or_source, Iterator):
            self._is_iterator = True
            if isinstance(self.color_raw, str):
                self._uniform_color = self.color_raw
        elif isinstance(self.x_or_source, Iterable):
            ys = _to_float_list(self.x_or_source)
            xs = [float(i) for i in range(len(ys))]
            self._init_static(xs, ys, self.s_raw, self.color_raw, self.marker_raw)
        else:
            raise TypeError(
                "Scatter expects (x, y) sequences, a single y sequence, a callable f(t), or a Python generator."
            )

    def _init_static(
        self,
        xs: list[float],
        ys: list[float],
        s_val: Any,
        c_val: Any,
        m_val: Any,
    ) -> None:
        n = len(xs)
        self._static_x = xs
        self._static_y = ys
        self._static_sizes = _expand_sizes(s_val, n, self._default_size)
        u_col, pt_cols = _expand_colors(c_val, n, self.cmap)
        self._uniform_color = u_col
        self._static_colors = pt_cols
        self._static_markers = _expand_markers(m_val, n, self._default_marker, self._icons)
        self._static_uids = [f"sc_{i}" for i in range(n)]
        self._slot_xs = list(xs)
        self._morph.clear()

    @property
    def is_dynamic(self) -> bool:
        return self._is_callable or self._is_iterator or self._morph.active

    @property
    def morph_duration(self) -> float:
        return self._morph.recommended_duration()

    def get_morph_items(self) -> list[MorphItem]:
        n = len(self._static_y)
        out: list[MorphItem] = []
        for i in range(n):
            mk = self._static_markers[i] if i < len(self._static_markers) else self._default_marker
            ic = mk if (isinstance(mk, str) and mk.startswith("icon_")) else None
            lbl = format_tick_number(self._static_x[i])
            out.append(
                MorphItem(
                    uid=self._static_uids[i] if i < len(self._static_uids) else f"sc_{i}",
                    label=lbl,
                    value=float(self._static_y[i]),
                    x=float(self._static_x[i]),
                    color=self._static_colors[i] or self._uniform_color,
                    icon=ic,
                    marker=mk,
                    size=float(self._static_sizes[i]) if i < len(self._static_sizes) else self._default_size,
                )
            )
        return out

    def apply_switch(
        self,
        swaps_or_items: Any,
        second_idx: int | None = None,
        *,
        step_duration: float | None = None,
    ) -> None:
        if self._is_callable or self._is_iterator:
            raise RuntimeError("Cannot call .switch() on a dynamic callable/generator series.")
        cur = self.get_morph_items()
        nxt = resolve_switch_state(cur, swaps_or_items, second_idx)
        if len(self._slot_xs) != len(nxt):
            self._slot_xs = [float(i) for i in range(len(nxt))]
        for idx, it in enumerate(nxt):
            it.x = self._slot_xs[idx]
        self._morph.record(cur, nxt, step_duration=step_duration)
        self._static_uids = [it.uid for it in nxt]
        self._static_x = list(self._slot_xs)
        self._static_y = [float(it.value) for it in nxt]
        self._static_sizes = [float(it.size) if it.size is not None else self._default_size for it in nxt]
        self._static_colors = [it.color for it in nxt]
        self._static_markers = [it.icon or it.marker or self._default_marker for it in nxt]

    def reset_cursor(self) -> None:
        self._step_cursor = 0
        self._callable_rolling.clear()

    def add_points(
        self,
        x_or_xs: Any,
        y_or_ys: Any,
        *,
        s: Any = None,
        color: Any = None,
        marker: Any = None,
    ) -> None:
        if self.is_dynamic:
            raise RuntimeError("Cannot call add_points() on a dynamic callable/generator series.")
        if _is_scalar_number(x_or_xs) and _is_scalar_number(y_or_ys):
            nx = [float(x_or_xs)]
            ny = [float(y_or_ys)]
        else:
            nx = _to_float_list(x_or_xs)
            ny = _to_float_list(y_or_ys)
            if len(nx) != len(ny):
                raise ValueError("add_points x and y must have identical lengths.")
        k = len(nx)
        if k == 0:
            return
        self._static_x.extend(nx)
        self._static_y.extend(ny)
        self._static_sizes.extend(_expand_sizes(s, k, self._default_size))
        _, pt_cols = _expand_colors(
            color if color is not None else self._uniform_color, k, self.cmap
        )
        self._static_colors.extend(pt_cols)
        self._static_markers.extend(_expand_markers(marker, k, self._default_marker, self._icons))

    def set_point(
        self,
        index: int,
        *,
        x: float | None = None,
        y: float | None = None,
        s: float | None = None,
        color: str | None = None,
        marker: str | None = None,
    ) -> None:
        if self.is_dynamic:
            raise RuntimeError("Cannot call set_point() on a dynamic callable/generator series.")
        n = len(self._static_x)
        idx = index if index >= 0 else n + index
        if idx < 0 or idx >= n:
            raise IndexError(f"Point index {index} out of range for series of length {n}.")
        if x is not None:
            self._static_x[idx] = float(x)
        if y is not None:
            self._static_y[idx] = float(y)
        if s is not None:
            self._static_sizes[idx] = max(1.5, float(s))
        if color is not None:
            self._static_colors[idx] = str(color)
        if marker is not None:
            self._static_markers[idx] = normalize_scatter_marker(marker, self._icons)

    def set_data(
        self,
        x_or_y: Any,
        y: Any = None,
        *,
        s: Any = None,
        color: Any = None,
        marker: Any = None,
    ) -> None:
        if self.is_dynamic:
            raise RuntimeError("Cannot call set_data() on a dynamic callable/generator series.")
        if y is None:
            ys = _to_float_list(x_or_y)
            xs = [float(i) for i in range(len(ys))]
        else:
            xs = _to_float_list(x_or_y)
            ys = _to_float_list(y)
            if len(xs) != len(ys):
                raise ValueError("set_data x and y must have identical lengths.")
        self._init_static(
            xs,
            ys,
            s if s is not None else self.s_raw,
            color if color is not None else self.color_raw,
            marker if marker is not None else self.marker_raw,
        )

    @staticmethod
    def _unpack_dynamic(val: Any, default_x: float) -> tuple[str, Any]:
        if _is_scalar_number(val):
            return ("point", (float(default_x), float(val)))
        if isinstance(val, tuple) and len(val) >= 2:
            a, b = val[0], val[1]
            if _is_scalar_number(a) and _is_scalar_number(b):
                return ("point", (float(a), float(b)))
            return ("cloud", (_to_float_list(a), _to_float_list(b)))
        ys = _to_float_list(val)
        return ("cloud", ([float(i) for i in range(len(ys))], ys))

    def _pull_iter_up_to(self, index: int) -> None:
        assert isinstance(self.x_or_source, Iterator)
        while len(self._iter_items) <= index and not self._iter_exhausted:
            try:
                self._iter_items.append(next(self.x_or_source))
            except StopIteration:
                self._iter_exhausted = True
                break

    def evaluate_cloud(
        self,
        t: float,
        step_index: int | None = None,
        *,
        total_budget: float | None = None,
        animated: bool = False,
    ) -> dict[str, Any]:
        if not self._is_callable and not self._is_iterator:
            if self._morph.active and (animated or float(t) > 0.0):
                items_t, slots_t = self._morph.interpolate_at(t, total_budget=total_budget)
                return {
                    "x": interp_slot_coords(self._slot_xs, slots_t),
                    "y": [float(it.value) for it in items_t],
                    "sizes": [float(it.size) if it.size is not None else self._default_size for it in items_t],
                    "colors": [it.color for it in items_t],
                    "markers": [it.icon or it.marker or self._default_marker for it in items_t],
                }
            return {
                "x": list(self._static_x),
                "y": list(self._static_y),
                "sizes": list(self._static_sizes),
                "colors": list(self._static_colors),
                "markers": list(self._static_markers),
            }

        if self._is_callable:
            fn = self.x_or_source
            assert callable(fn)
            mode, payload = self._unpack_dynamic(fn(float(t)), float(t))
            if mode == "cloud":
                xs, ys = payload
            else:
                px, py = payload
                if not self._callable_rolling or px >= self._callable_rolling[-1][0]:
                    if not self._callable_rolling or self._callable_rolling[-1][0] != px:
                        self._callable_rolling.append((px, py))
                    else:
                        self._callable_rolling[-1] = (px, py)
                else:
                    self._callable_rolling = [(px, py)]
                win = self._callable_rolling[-self.max_points :]
                xs = [p[0] for p in win]
                ys = [p[1] for p in win]
        else:
            idx = self._step_cursor if step_index is None else max(0, int(step_index))
            if step_index is None:
                self._step_cursor += 1
            self._pull_iter_up_to(idx)
            if not self._iter_items:
                xs, ys = [], []
            else:
                upto = min(idx, len(self._iter_items) - 1)
                last_mode, last_pay = self._unpack_dynamic(self._iter_items[upto], float(upto))
                if last_mode == "cloud":
                    xs, ys = last_pay
                else:
                    start_i = max(0, upto + 1 - self.max_points)
                    pts = [
                        self._unpack_dynamic(self._iter_items[k], float(k))[1]
                        for k in range(start_i, upto + 1)
                    ]
                    xs = [p[0] for p in pts]
                    ys = [p[1] for p in pts]

        n = len(xs)
        _, cols = _expand_colors(self.color_raw, n, self.cmap)
        return {
            "x": xs,
            "y": ys,
            "sizes": _expand_sizes(self.s_raw, n, self._default_size),
            "colors": cols,
            "markers": _expand_markers(self.marker_raw, n, self._default_marker, self._icons),
        }


class Scatter(Axis2D):
    """2D Cartesian scatter chart (`Visual` -> `Axis2D` -> `Scatter`) with per-point size/color/shape,
    post-creation mutation (`add_points`, `set_point`, `set_data`), and radial N-sector overlap fusion."""

    kind = "scatter"

    def __init__(
        self,
        x_or_y: Any = None,
        y: Any = None,
        *,
        s: Any = 8.0,
        sizes: Any = None,
        color: Any = None,
        cmap: str = "viridis",
        marker: Any = "circle",
        alpha: float = 0.90,
        merge_overlaps: bool = True,
        label: str = "",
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
        primary_col = color if isinstance(color, str) else None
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
        self.merge_overlaps = bool(merge_overlaps)
        self._series: list[_ScatterSeries] = []
        self._mutation_version: int = 0

        if x_or_y is not None:
            self.scatter(
                x_or_y,
                y,
                s=sizes if sizes is not None else s,
                color=color,
                cmap=cmap,
                marker=marker,
                alpha=alpha,
                label=label,
                max_points=max_points,
            )

    def scatter(
        self,
        x_or_y: Any,
        y: Any = None,
        *,
        s: Any = 8.0,
        sizes: Any = None,
        color: Any = None,
        cmap: str = "viridis",
        marker: Any = "circle",
        alpha: float = 0.90,
        merge_overlaps: bool | None = None,
        label: str = "",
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
    ) -> Scatter:
        """Superpose an additional scatter series onto this `Scatter` (chainable)."""
        if xlabel is not None:
            self.xlabel = xlabel
        if ylabel is not None:
            self.ylabel = ylabel
        if card_title is not None:
            self.label = card_title
        if merge_overlaps is not None:
            self.merge_overlaps = bool(merge_overlaps)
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

        from .table import TableColumnRef

        src_tbl_id: str | None = None
        src_x_col: str | None = None
        src_y_col: str | None = None
        if isinstance(x_or_y, TableColumnRef) or isinstance(y, TableColumnRef):
            if isinstance(x_or_y, TableColumnRef) and isinstance(y, TableColumnRef):
                src_tbl_id = str(x_or_y.table.id)
                src_x_col = x_or_y.column
                src_y_col = y.column
                x_or_y = x_or_y.values()
                y = y.values()
            elif isinstance(x_or_y, TableColumnRef) and y is None:
                src_tbl_id = str(x_or_y.table.id)
                src_x_col = None
                src_y_col = x_or_y.column
                y = x_or_y.values()
                x_or_y = [float(i) for i in range(len(y))]
            elif isinstance(y, TableColumnRef):
                src_tbl_id = str(y.table.id)
                src_y_col = y.column
                y = y.values()
            elif isinstance(x_or_y, TableColumnRef):
                src_tbl_id = str(x_or_y.table.id)
                src_x_col = x_or_y.column
                x_or_y = x_or_y.values()

        self._series.append(
            _ScatterSeries(
                x_or_source=x_or_y,
                y_opt=y,
                s_raw=sizes if sizes is not None else s,
                color_raw=color,
                marker_raw=marker,
                cmap=cmap,
                alpha=alpha,
                label=label or (src_y_col or ""),
                max_points=max_points,
                source_table_id=src_tbl_id,
                source_x_col=src_x_col,
                source_y_col=src_y_col,
            )
        )
        self._mutation_version += 1
        return self

    def add_points(
        self,
        x: Any,
        y: Any,
        *,
        s: Any = None,
        sizes: Any = None,
        color: Any = None,
        marker: Any = None,
        series: int = 0,
    ) -> Scatter:
        """Append one `(x, y)` point or sequences `(xs, ys)` to `series` (default 0)."""
        eff_s = sizes if sizes is not None else s
        if not self._series and series == 0:
            self._series.append(_ScatterSeries())
        if series < 0 or series >= len(self._series):
            raise IndexError(f"Series index {series} out of range (count={len(self._series)}).")
        self._series[series].add_points(x, y, s=eff_s, color=color, marker=marker)
        self._mutation_version += 1
        return self

    def set_point(
        self,
        index: int,
        *,
        x: float | None = None,
        y: float | None = None,
        s: float | None = None,
        sizes: float | None = None,
        color: str | None = None,
        marker: str | None = None,
        series: int = 0,
    ) -> Scatter:
        """Modify an existing point at `index` in `series` (chainable)."""
        if series < 0 or series >= len(self._series):
            raise IndexError(f"Series index {series} out of range (count={len(self._series)}).")
        self._series[series].set_point(
            index,
            x=x,
            y=y,
            s=sizes if sizes is not None else s,
            color=color,
            marker=marker,
        )
        self._mutation_version += 1
        return self

    def set_data(
        self,
        x_or_y: Any,
        y: Any = None,
        *,
        s: Any = None,
        sizes: Any = None,
        color: Any = None,
        marker: Any = None,
        series: int = 0,
    ) -> Scatter:
        """Replace all points of `series` (default 0)."""
        eff_s = sizes if sizes is not None else s
        if not self._series and series == 0:
            self._series.append(_ScatterSeries())
        if series < 0 or series >= len(self._series):
            raise IndexError(f"Series index {series} out of range (count={len(self._series)}).")
        self._series[series].set_data(x_or_y, y, s=eff_s, color=color, marker=marker)
        self._mutation_version += 1
        return self

    @property
    def is_dynamic(self) -> bool:
        return any(sr.is_dynamic for sr in self._series)

    @property
    def morph_duration(self) -> float:
        return max((sr.morph_duration for sr in self._series), default=0.0)

    def get_data(self, series: int = 0) -> list[MorphItem]:
        """Extract a self-sufficient, value-sortable `list[MorphItem]` for `series` (default 0)."""
        if not self._series:
            return []
        if series < 0 or series >= len(self._series):
            raise IndexError(f"Series index {series} out of range (count={len(self._series)}).")
        return self._series[series].get_morph_items()

    def switch(
        self,
        swaps_or_items: Any,
        second_idx: int | None = None,
        *,
        step_duration: float | None = None,
        series: int = 0,
    ) -> Scatter:
        """Swap or reorder points smoothly across X slots (`(i, j)`, `[(i, j), ...]`, or `sorted(sc.get_data())`)."""
        if not self._series:
            return self
        if series < 0 or series >= len(self._series):
            raise IndexError(f"Series index {series} out of range (count={len(self._series)}).")
        self._series[series].apply_switch(swaps_or_items, second_idx, step_duration=step_duration)
        self._mutation_version += 1
        return self

    def reset_cursor(self) -> None:
        for sr in self._series:
            sr.reset_cursor()

    def evaluate_tick_update(
        self,
        t: float,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        return {
            "id": self.id,
            "series_data": [
                sr.evaluate_cloud(t, step_index=step_index) for sr in self._series
            ],
        }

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
        all_known_icons: dict[str, Icon] = {}
        used_icon_ids: set[str] = set()

        for sr in self._series:
            all_known_icons.update(sr._icons)
            frames: list[dict[str, Any]] | None = None
            if bake_duration is not None and sr.is_dynamic:
                sr.reset_cursor()
                n_frames = max(1, int(round(bake_duration * fps)))
                frames = [
                    sr.evaluate_cloud(i / fps, step_index=i, total_budget=bake_duration, animated=True)
                    for i in range(n_frames)
                ]
                cur = frames[0]
                for fr in frames:
                    for mid in fr.get("markers", ()):
                        if isinstance(mid, str) and mid.startswith("icon_"):
                            used_icon_ids.add(mid)
            else:
                cur = sr.evaluate_cloud(t, step_index=step_index)

            for mid in cur.get("markers", ()):
                if isinstance(mid, str) and mid.startswith("icon_"):
                    used_icon_ids.add(mid)

            rep_marker = (
                cur["markers"][0]
                if cur["markers"]
                else sr._default_marker
            )
            if isinstance(rep_marker, str) and rep_marker.startswith("icon_"):
                used_icon_ids.add(rep_marker)

            sr_out: dict[str, Any] = {
                "label": sr.label,
                "x": cur["x"],
                "y": cur["y"],
                "sizes": cur["sizes"],
                "colors": cur["colors"],
                "markers": cur["markers"],
                "color": sr._uniform_color,
                "marker": rep_marker,
                "alpha": sr.alpha,
                "frames": frames,
            }
            if sr.source_table_id is not None:
                sr_out["source_table_id"] = sr.source_table_id
                sr_out["source_x_col"] = sr.source_x_col
                sr_out["source_y_col"] = sr.source_y_col
            series_specs.append(sr_out)

        icons_dict = {
            iid: all_known_icons[iid].to_dict()
            for iid in sorted(used_icon_ids)
            if iid in all_known_icons
        }
        compiled_th = self.compile_thresholds_for_series(series_specs, pad_x_auto=0.06)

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
            "merge_overlaps": self.merge_overlaps,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": resolved,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "icons": icons_dict,
            "thresholds": compiled_th,
            "series": series_specs,
        }


# --- Geometry & Clustering Helpers for All 3 Renderers ---


def _marker_polygon(
    cx: float,
    cy: float,
    r: float,
    shape: str,
) -> list[tuple[float, float]] | None:
    """Return closed polygon vertices for `shape` around `(cx, cy)`, or `None` for `'circle'`."""
    if shape == "circle":
        return None
    if shape == "square":
        h = r * 0.88
        return [(cx - h, cy - h), (cx + h, cy - h), (cx + h, cy + h), (cx - h, cy + h)]
    if shape == "diamond":
        d = r * 1.14
        return [(cx, cy - d), (cx + d, cy), (cx, cy + d), (cx - d, cy)]
    if shape == "triangle":
        return [
            (cx, cy - r * 1.16),
            (cx + r * 1.06, cy + r * 0.82),
            (cx - r * 1.06, cy + r * 0.82),
        ]
    L = r * 1.08
    t = r * 0.38
    pts_plus = [
        (-t, -L),
        (t, -L),
        (t, -t),
        (L, -t),
        (L, t),
        (t, t),
        (t, L),
        (-t, L),
        (-t, t),
        (-L, t),
        (-L, -t),
        (-t, -t),
    ]
    if shape == "plus":
        return [(cx + dx, cy + dy) for dx, dy in pts_plus]
    # "cross" -> 45-degree rotated Greek cross
    c45 = math.sqrt(0.5)
    return [
        (cx + (dx - dy) * c45, cy + (dx + dy) * c45)
        for dx, dy in pts_plus
    ]


def _sector_start_angle(k: int) -> float:
    """Choose clean starting angle (radians) for `k` radial slices (`2..8`)."""
    if k == 2:
        return -math.pi / 2.0
    if k == 4:
        return -math.pi
    return -math.pi / 2.0 - (math.pi / k)


@dataclass
class _ResolvedPoint:
    px: float
    py: float
    dx: float
    dy: float
    radius: float
    color: str
    shape: str
    alpha: float
    icon_spec: Mapping[str, Any] | None = None


def _collect_and_cluster_points(
    series_list: list[dict[str, Any]],
    cs: dict[str, Any],
    is_rev: bool,
    to_px_x: Callable[[float], float],
    to_px_y: Callable[[float], float],
    r_scale: float,
    merge_overlaps: bool,
    tol_px: float,
    icons_map: Mapping[str, Any] | None = None,
) -> list[list[_ResolvedPoint]]:
    flat: list[_ResolvedPoint] = []
    ic_lookup = icons_map or {}
    for idx, sr in enumerate(series_list):
        xs = sr.get("x", [])
        ys = sr.get("y", [])
        n = min(len(xs), len(ys))
        if n == 0:
            continue
        sizes = sr.get("sizes", [])
        colors = sr.get("colors", [])
        markers = sr.get("markers", [])
        alpha = float(sr.get("alpha", 0.90))
        fallback_col = (
            str(cs["reverse_ink"])
            if (is_rev and idx == 0 and not sr.get("color"))
            else pick_series_color(sr.get("color"), idx, str(cs["accent"]))
        )
        fallback_m = normalize_scatter_marker(sr.get("marker", "circle"))

        for i in range(n):
            xv = float(xs[i])
            yv = float(ys[i])
            if not (math.isfinite(xv) and math.isfinite(yv)):
                continue
            r = (float(sizes[i]) if i < len(sizes) else 8.0) * r_scale
            c_i = colors[i] if (i < len(colors) and colors[i]) else fallback_col
            m_i = normalize_scatter_marker(markers[i]) if i < len(markers) else fallback_m
            ic_sp = ic_lookup.get(m_i) if m_i.startswith("icon_") else None
            eff_col = (
                str(ic_sp["force_color"])
                if (ic_sp is not None and isinstance(ic_sp.get("force_color"), str))
                else str(c_i)
            )
            flat.append(
                _ResolvedPoint(
                    px=to_px_x(xv),
                    py=to_px_y(yv),
                    dx=xv,
                    dy=yv,
                    radius=max(2.0 * r_scale, r),
                    color=eff_col,
                    shape=m_i,
                    alpha=alpha,
                    icon_spec=ic_sp,
                )
            )

    if not merge_overlaps or len(flat) <= 1:
        return [[p] for p in flat]

    clusters: list[list[_ResolvedPoint]] = []
    for pt in flat:
        placed = False
        for grp in clusters:
            head = grp[0]
            same_data = abs(pt.dx - head.dx) <= 1e-9 and abs(pt.dy - head.dy) <= 1e-9
            close_px = math.hypot(pt.px - head.px, pt.py - head.py) <= tol_px
            if same_data or close_px:
                grp.append(pt)
                placed = True
                break
        if not placed:
            clusters.append([pt])
    return clusters


def _pack_scatter_legend_rows(
    series_list: list[dict[str, Any]],
    cs: dict[str, Any],
    is_rev: bool,
    avail_w: float,
    measure_label: Callable[[str], float],
    swatch_plus_gap: float,
    item_gap: float,
) -> list[list[tuple[str, str, str, float]]]:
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
        m_shape = normalize_scatter_marker(sr.get("marker", "circle"))
        item_w = swatch_plus_gap + measure_label(s_lbl)
        needed = item_w if not cur_row else (item_gap + item_w)
        if cur_row and (cur_w + needed) > max_w:
            rows.append(cur_row)
            cur_row = [(s_lbl, s_col, m_shape, item_w)]
            cur_w = item_w
        else:
            cur_row.append((s_lbl, s_col, m_shape, item_w))
            cur_w += needed

    if cur_row:
        rows.append(cur_row)
    return rows


def _draw_pillow_shape(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    r: float,
    shape: str,
    fill_rgba: tuple[int, int, int, int],
    outline_rgba: tuple[int, int, int, int] | None = None,
    outline_w: int = 1,
) -> None:
    poly = _marker_polygon(cx, cy, r, shape)
    if poly is None:
        draw.ellipse(
            [cx - r, cy - r, cx + r, cy + r],
            fill=fill_rgba,
            outline=outline_rgba,
            width=outline_w if outline_rgba else 0,
        )
    else:
        draw.polygon(poly, fill=fill_rgba, outline=outline_rgba, width=outline_w if outline_rgba else 0)


def _render_scatter_pillow(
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
    r_scale = math.sqrt(card_ui) * s

    series_list = cell.get("series", [])
    leg_mode = normalize_legend_pos(cell.get("legend", True))
    has_any_lbl = any(str(sr.get("label", "")).strip() for sr in series_list)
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
        tdraw.text(
            (pad_x, 13.0 * fscale * s),
            hdr_fit,
            fill=rgba(txt_hex, txt_op),
            font=f_hdr,
        )

    leg_avail_w = cw_i - pad_x * 2.0 - (
        badge_reserve if (eff_leg == "top" and not label) else 0.0
    )
    leg_rows = (
        _pack_scatter_legend_rows(
            series_list,
            cs,
            is_rev,
            leg_avail_w,
            lambda lbl: tdraw.textlength(lbl, font=f_leg),
            18.0 * fscale * s,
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

    thresholds = cell.get("thresholds") or []
    x_min, x_max, y_min, y_max = compute_axis2d_bounds(
        series_list,
        cell.get("xlim"),
        cell.get("ylim"),
        xmin=cell.get("xmin"),
        xmax=cell.get("xmax"),
        ymin=cell.get("ymin"),
        ymax=cell.get("ymax"),
        thresholds=thresholds,
    )
    # Add slight X padding when auto-scaled so edge markers aren't cut in half by the Y-spine
    if cell.get("xlim") is None and cell.get("xmin") is None and cell.get("xmax") is None:
        pad_x_data = (x_max - x_min) * 0.06
        x_min -= pad_x_data
        x_max += pad_x_data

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
        return ((xv - x_min) / (x_max - x_min or 1.0)) * ax_w

    def to_px_y(yv: float) -> float:
        return ax_h - ((yv - y_min) / (y_max - y_min or 1.0)) * ax_h

    grid_rgba = rgba(ink_hex, 0.16)
    spine_rgba = rgba(ink_hex, 0.36)
    show_grid = bool(cell.get("grid", True))

    y_lbl_stride = max(1, math.ceil(len(vis_y_ticks) / max(2, int(ax_h / (18.0 * s)))))
    for y_i, yt in enumerate(vis_y_ticks):
        py = ax_y + to_px_y(yt)
        if show_grid:
            tdraw.line([(ax_x, py), (ax_x + ax_w, py)], fill=grid_rgba, width=max(1, int(round(s))))
        if y_i % y_lbl_stride == 0:
            tdraw.text((ax_x - 8 * s, py), format_tick_number(yt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")

    x_lbl_stride = max(1, math.ceil(len(vis_x_ticks) / max(2, int(ax_w / (38.0 * s)))))
    for x_i, xt in enumerate(vis_x_ticks):
        px = ax_x + to_px_x(xt)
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
        dest_x = max(int(round(4 * s)), int(round(ax_x - 14.0 * fscale * s - max_ytick_w - rot.width)))
        dest_y = int(round(ax_y + (ax_h - rot.height) / 2.0))
        tdraw._image.alpha_composite(rot, dest=(dest_x, dest_y))  # type: ignore[attr-defined]

    # Render markers & radial N-sector fused clusters inside clipped plot_layer
    pw_i = max(4, int(round(ax_w)))
    ph_i = max(4, int(round(ax_h)))
    plot_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
    if thresholds:
        plot_layer = render_thresholds_pillow_fills(
            plot_layer, thresholds, to_px_x, to_px_y, rgba
        )
    pdraw = ImageDraw.Draw(plot_layer)

    icons_map: Mapping[str, Any] = cell.get("icons") or {}
    clusters = _collect_and_cluster_points(
        series_list,
        cs,
        is_rev,
        to_px_x,
        to_px_y,
        r_scale,
        bool(cell.get("merge_overlaps", True)),
        1.6 * s,
        icons_map,
    )
    rim_col = rgba("#090d16" if not is_rev else cs["accent"], 0.45)

    for grp in clusters:
        if len(grp) == 1:
            pt = grp[0]
            if pt.icon_spec is not None:
                draw_icon_on_pillow(
                    plot_layer,
                    pt.icon_spec,
                    pt.px,
                    pt.py,
                    pt.radius,
                    pt.color,
                    pt.alpha,
                )
            else:
                _draw_pillow_shape(
                    pdraw,
                    pt.px,
                    pt.py,
                    pt.radius,
                    pt.shape,
                    rgba(pt.color, pt.alpha),
                    outline_rgba=rim_col,
                    outline_w=max(1, int(round(1.0 * s))),
                )
        else:
            slices = grp[:8]
            k = len(slices)
            cx_g = slices[0].px
            cy_g = slices[0].py
            max_r = max(
                p.radius * (float(p.icon_spec.get("scale", 1.0)) * 1.35 if p.icon_spec else 1.0)
                for p in slices
            )
            stamp_half = int(math.ceil(max_r * 1.45 + 4 * s))
            stamp_sz = stamp_half * 2
            stamp = Image.new("RGBA", (stamp_sz, stamp_sz), (0, 0, 0, 0))
            theta0 = _sector_start_angle(k)
            step_deg = 360.0 / k

            for s_i, pt in enumerate(slices):
                shape_im = Image.new("RGBA", (stamp_sz, stamp_sz), (0, 0, 0, 0))
                if pt.icon_spec is not None:
                    draw_icon_on_pillow(
                        shape_im,
                        pt.icon_spec,
                        stamp_half,
                        stamp_half,
                        pt.radius,
                        pt.color,
                        pt.alpha,
                        ignore_anchor=True,
                    )
                else:
                    _draw_pillow_shape(
                        ImageDraw.Draw(shape_im),
                        stamp_half,
                        stamp_half,
                        pt.radius,
                        pt.shape,
                        rgba(pt.color, pt.alpha),
                        outline_rgba=rim_col,
                        outline_w=max(1, int(round(1.0 * s))),
                    )
                mask = Image.new("L", (stamp_sz, stamp_sz), 0)
                deg0 = math.degrees(theta0) + s_i * step_deg
                deg1 = deg0 + step_deg
                ImageDraw.Draw(mask).pieslice(
                    [0, 0, stamp_sz - 1, stamp_sz - 1],
                    start=deg0,
                    end=deg1,
                    fill=255,
                )
                wedge_im = Image.new("RGBA", (stamp_sz, stamp_sz), (0, 0, 0, 0))
                wedge_im.paste(shape_im, (0, 0), mask=mask)
                stamp = Image.alpha_composite(stamp, wedge_im)

            # Crisp radial separator lines strictly clipped to the fused silhouette
            sep_raw = Image.new("RGBA", (stamp_sz, stamp_sz), (0, 0, 0, 0))
            sdraw = ImageDraw.Draw(sep_raw)
            sep_col = rgba("#090d16", 0.82)
            sep_w = max(1, int(round(1.15 * s)))
            for s_i in range(k):
                ang = theta0 + s_i * (2.0 * math.pi / k)
                ex = stamp_half + math.cos(ang) * (stamp_half - 1)
                ey = stamp_half + math.sin(ang) * (stamp_half - 1)
                sdraw.line([(stamp_half, stamp_half), (ex, ey)], fill=sep_col, width=sep_w)
            sep_clipped = Image.new("RGBA", (stamp_sz, stamp_sz), (0, 0, 0, 0))
            sep_clipped.paste(sep_raw, (0, 0), mask=stamp.getchannel("A"))
            stamp = Image.alpha_composite(stamp, sep_clipped)

            dx_p = int(round(cx_g)) - stamp_half
            dy_p = int(round(cy_g)) - stamp_half
            plot_layer.alpha_composite(
                stamp,
                dest=(max(0, dx_p), max(0, dy_p)),
                source=(max(0, -dx_p), max(0, -dy_p)),
            )

    if thresholds:
        render_thresholds_pillow_overlays(
            plot_layer,
            thresholds,
            to_px_x,
            to_px_y,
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
        sw_r = 5.0 * fscale * s
        it_gap = 16.0 * fscale * s
        for r_i, row_items in enumerate(leg_rows):
            leg_cy = base_leg_y + (r_i + 0.5) * leg_row_h
            cur_x = pad_x
            for s_lbl, s_col, m_shape, item_w in row_items:
                if m_shape in icons_map:
                    draw_icon_on_pillow(
                        tdraw._image,  # type: ignore[attr-defined]
                        icons_map[m_shape],
                        cur_x + 6.0 * fscale * s,
                        leg_cy,
                        sw_r,
                        s_col,
                        1.0,
                        ignore_anchor=True,
                    )
                else:
                    _draw_pillow_shape(
                        tdraw,
                        cur_x + 6.0 * fscale * s,
                        leg_cy,
                        sw_r,
                        m_shape,
                        rgba(s_col, 1.0),
                    )
                tdraw.text(
                    (cur_x + 16.0 * fscale * s, leg_cy),
                    s_lbl,
                    fill=rgba(txt_hex, min(1.0, txt_op * 0.92)),
                    font=f_leg,
                    anchor="lm",
                )
                cur_x += item_w + it_gap


def _svg_shape_markup(
    cx: float,
    cy: float,
    r: float,
    shape: str,
    fill_hex: str,
    alpha: float,
    clip_attr: str = "",
    stroke_attr: str = "",
) -> str:
    poly = _marker_polygon(cx, cy, r, shape)
    if poly is None:
        return (
            f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r:.2f}" '
            f'fill="{fill_hex}" fill-opacity="{alpha:.2f}"{stroke_attr}{clip_attr} />'
        )
    pts_str = " ".join(f"{px:.2f},{py:.2f}" for px, py in poly)
    return (
        f'<polygon points="{pts_str}" fill="{fill_hex}" '
        f'fill-opacity="{alpha:.2f}"{stroke_attr}{clip_attr} />'
    )


def _render_scatter_svg(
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
    r_scale = math.sqrt(card_ui)

    series_list = cell.get("series", [])
    leg_mode = normalize_legend_pos(cell.get("legend", True))
    has_any_lbl = any(str(sr.get("label", "")).strip() for sr in series_list)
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
        _pack_scatter_legend_rows(
            series_list,
            cs,
            is_rev,
            leg_avail_w,
            lambda lbl: len(lbl) * 6.8 * fscale,
            18.0 * fscale,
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

    thresholds = cell.get("thresholds") or []
    x_min, x_max, y_min, y_max = compute_axis2d_bounds(
        series_list,
        cell.get("xlim"),
        cell.get("ylim"),
        xmin=cell.get("xmin"),
        xmax=cell.get("xmax"),
        ymin=cell.get("ymin"),
        ymax=cell.get("ymax"),
        thresholds=thresholds,
    )
    if cell.get("xlim") is None and cell.get("xmin") is None and cell.get("xmax") is None:
        pad_x_data = (x_max - x_min) * 0.06
        x_min -= pad_x_data
        x_max += pad_x_data

    est_ax_h = max(32.0, rh - top_pad - bot_pad)
    y_ticks = compute_axis_ticks(
        y_min, y_max, max(3, int(est_ax_h / 52.0)), step=cell.get("ystep"), explicit_min=cell.get("ymin")
    )
    vis_y_ticks = [yt for yt in y_ticks if y_min - 1e-9 <= yt <= y_max + 1e-9]
    max_ytick_w = max((len(format_tick_number(yt)) * 6.6 * fscale for yt in vis_y_ticks), default=20.0)
    left_pad = max(58.0 * fscale, 38.0 * fscale + max_ytick_w) if ylabel else max(44.0 * fscale, 22.0 * fscale + max_ytick_w)

    est_ax_w = max(40.0, rw - left_pad - 22.0 * fscale)
    x_ticks = compute_axis_ticks(
        x_min, x_max, max(3, int(est_ax_w / 85.0)), step=cell.get("xstep"), explicit_min=cell.get("xmin")
    )
    vis_x_ticks = [xt for xt in x_ticks if x_min - 1e-9 <= xt <= x_max + 1e-9]
    half_last_xw = 0.5 * len(format_tick_number(vis_x_ticks[-1])) * 6.6 * fscale if vis_x_ticks else 0.0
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
        return ax_x + ((xv - x_min) / (x_max - x_min or 1.0)) * ax_w

    def to_svg_y(yv: float) -> float:
        return ax_y + ax_h - ((yv - y_min) / (y_max - y_min or 1.0)) * ax_h

    show_grid = bool(cell.get("grid", True))
    tick_fs = 11.0 * fscale
    y_lbl_stride = max(1, math.ceil(len(vis_y_ticks) / max(2, int(ax_h / 18.0))))
    for y_i, yt in enumerate(vis_y_ticks):
        py = to_svg_y(yt)
        if show_grid:
            parts.append(f'  <line x1="{ax_x:.1f}" y1="{py:.1f}" x2="{ax_x + ax_w:.1f}" y2="{py:.1f}" stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />')
        if y_i % y_lbl_stride == 0:
            parts.append(f'  <text x="{ax_x - 8:.1f}" y="{py:.1f}" text-anchor="end" dominant-baseline="middle" fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" font-size="{tick_fs:.1f}">{html.escape(format_tick_number(yt))}</text>')

    x_lbl_stride = max(1, math.ceil(len(vis_x_ticks) / max(2, int(ax_w / 38.0))))
    for x_i, xt in enumerate(vis_x_ticks):
        px = to_svg_x(xt)
        if show_grid:
            parts.append(f'  <line x1="{px:.1f}" y1="{ax_y:.1f}" x2="{px:.1f}" y2="{ax_y + ax_h:.1f}" stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />')
        if x_i % x_lbl_stride == 0:
            parts.append(f'  <text x="{px:.1f}" y="{ax_y + ax_h + 16:.1f}" text-anchor="middle" fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" font-size="{tick_fs:.1f}">{html.escape(format_tick_number(xt))}</text>')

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
            f'font-family="{cell_font}" font-size="{12 * fscale:.1f}" font-weight="600">{html.escape(ylabel)}</text>'
        )

    cell_id_esc = html.escape(str(cell["id"]))
    clip_plot_id = f"fx_scat_area_{cell_id_esc}"
    parts.append(
        f'  <defs><clipPath id="{clip_plot_id}">'
        f'<rect x="{ax_x:.1f}" y="{ax_y:.1f}" width="{ax_w:.1f}" height="{ax_h:.1f}" />'
        f"</clipPath></defs>"
    )
    parts.append(f'  <g clip-path="url(#{clip_plot_id})">')
    if thresholds:
        parts.extend(render_thresholds_svg_fills(thresholds, to_svg_x, to_svg_y))

    icons_map: Mapping[str, Any] = cell.get("icons") or {}
    clusters = _collect_and_cluster_points(
        series_list,
        cs,
        is_rev,
        to_svg_x,
        to_svg_y,
        r_scale,
        bool(cell.get("merge_overlaps", True)),
        1.6,
        icons_map,
    )

    for c_i, grp in enumerate(clusters):
        if len(grp) == 1:
            pt = grp[0]
            if pt.icon_spec is not None:
                parts.append(
                    "    "
                    + render_icon_svg_markup(
                        pt.icon_spec,
                        pt.px,
                        pt.py,
                        pt.radius,
                        pt.color,
                        pt.alpha,
                    )
                )
            else:
                parts.append(
                    "    "
                    + _svg_shape_markup(
                        pt.px,
                        pt.py,
                        pt.radius,
                        pt.shape,
                        html.escape(pt.color),
                        pt.alpha,
                        stroke_attr=' stroke="#090d16" stroke-opacity="0.45" stroke-width="1"',
                    )
                )
        else:
            slices = grp[:8]
            k = len(slices)
            cx_g = slices[0].px
            cy_g = slices[0].py
            max_r = max(
                p.radius * (float(p.icon_spec.get("scale", 1.0)) * 1.35 if p.icon_spec else 1.0)
                for p in slices
            )
            clip_r = max_r * 1.45 + 4.0
            theta0 = _sector_start_angle(k)
            d_theta = 2.0 * math.pi / k

            for s_i, pt in enumerate(slices):
                a0 = theta0 + s_i * d_theta
                a1 = a0 + d_theta
                x0 = cx_g + math.cos(a0) * clip_r
                y0 = cy_g + math.sin(a0) * clip_r
                x1 = cx_g + math.cos(a1) * clip_r
                y1 = cy_g + math.sin(a1) * clip_r
                w_id = f"fx_wedge_{cell_id_esc}_{c_i}_{s_i}"
                sh_id = f"fx_wsh_{cell_id_esc}_{c_i}_{s_i}"
                if pt.icon_spec is not None:
                    ic_clip_r = pt.radius * float(pt.icon_spec.get("scale", 1.0)) * 1.25
                    sh_clip_el = f'<circle cx="{cx_g:.2f}" cy="{cy_g:.2f}" r="{ic_clip_r:.2f}" />'
                else:
                    sh_clip_el = _svg_shape_markup(cx_g, cy_g, pt.radius, pt.shape, "#ffffff", 1.0)
                parts.append(
                    f'    <defs><clipPath id="{w_id}">'
                    f'<path d="M {cx_g:.2f} {cy_g:.2f} L {x0:.2f} {y0:.2f} '
                    f'A {clip_r:.2f} {clip_r:.2f} 0 0 1 {x1:.2f} {y1:.2f} Z" />'
                    f'</clipPath><clipPath id="{sh_id}">{sh_clip_el}</clipPath></defs>'
                )
                parts.append(f'    <g clip-path="url(#{w_id})">')
                if pt.icon_spec is not None:
                    parts.append(
                        "      "
                        + render_icon_svg_markup(
                            pt.icon_spec,
                            cx_g,
                            cy_g,
                            pt.radius,
                            pt.color,
                            pt.alpha,
                            ignore_anchor=True,
                        )
                    )
                else:
                    parts.append(
                        "      "
                        + _svg_shape_markup(
                            cx_g,
                            cy_g,
                            pt.radius,
                            pt.shape,
                            html.escape(pt.color),
                            pt.alpha,
                            stroke_attr=' stroke="#090d16" stroke-opacity="0.45" stroke-width="1"',
                        )
                    )
                parts.append(
                    f'      <path d="M {x0:.2f} {y0:.2f} L {cx_g:.2f} {cy_g:.2f} L {x1:.2f} {y1:.2f}" '
                    f'fill="none" stroke="#090d16" stroke-opacity="0.82" stroke-width="1.25" '
                    f'clip-path="url(#{sh_id})" />'
                )
                parts.append("    </g>")

    if thresholds:
        parts.extend(
            render_thresholds_svg_overlays(
                thresholds, to_svg_x, to_svg_y, ax_x, ax_y, ax_w, ax_h, cell_font, fscale
            )
        )
    parts.append("  </g>")

    if leg_rows:
        base_leg_y = (ry + top_leg_y0) if eff_leg == "top" else (ax_y + ax_h + axes_bot_h)
        sw_r = 5.0 * fscale
        it_gap = 16.0 * fscale
        for r_i, row_items in enumerate(leg_rows):
            leg_cy = base_leg_y + (r_i + 0.5) * leg_row_h
            cur_x = rx + pad_x
            for s_lbl, s_col_raw, m_shape, item_w in row_items:
                if m_shape in icons_map:
                    parts.append(
                        "  "
                        + render_icon_svg_markup(
                            icons_map[m_shape],
                            cur_x + 6.0 * fscale,
                            leg_cy,
                            sw_r,
                            s_col_raw,
                            1.0,
                            ignore_anchor=True,
                        )
                    )
                else:
                    parts.append(
                        "  "
                        + _svg_shape_markup(
                            cur_x + 6.0 * fscale,
                            leg_cy,
                            sw_r,
                            m_shape,
                            html.escape(s_col_raw),
                            1.0,
                        )
                    )
                parts.append(
                    f'  <text x="{cur_x + 16.0 * fscale:.1f}" y="{leg_cy:.1f}" dominant-baseline="middle" '
                    f'fill="{txt_hex}" fill-opacity="{min(1.0, txt_op * 0.92):.2f}" font-family="{cell_font}" '
                    f'font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(s_lbl)}</text>'
                )
                cur_x += item_w + it_gap

    return parts


def _render_scatter_tui(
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
    thresholds = cell.get("thresholds") or []
    x_min, x_max, y_min, y_max = compute_axis2d_bounds(
        series_list,
        cell.get("xlim"),
        cell.get("ylim"),
        xmin=cell.get("xmin"),
        xmax=cell.get("xmax"),
        ymin=cell.get("ymin"),
        ymax=cell.get("ymax"),
        thresholds=thresholds,
    )

    leg_mode = normalize_legend_pos(cell.get("legend", True))
    has_legend = (leg_mode != "none") and any(str(sr.get("label", "")).strip() for sr in series_list)
    legend_h = 1 if (has_legend and interior_h >= 6) else 0
    bottom_h = 2 if interior_h >= 7 else 1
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

    # Character grid storing (glyph, hex_color, hit_count); "" marks 2nd cell of a 2-column emoji
    char_grid: list[list[tuple[str, str | None, int]]] = [
        [(" ", None, 0) for _ in range(canvas_w)] for _ in range(canvas_h)
    ]
    merge_ov = bool(cell.get("merge_overlaps", True))
    icons_map: Mapping[str, Any] = cell.get("icons") or {}

    def _tui_glyph_for(m_id: str) -> str:
        if m_id in icons_map:
            sym = str(icons_map[m_id].get("symbol", "◈")).strip()
            for ch_s in sym:
                if char_display_width(ch_s) > 0:
                    return ch_s
            return "◈"
        return TUI_MARKER_GLYPHS.get(m_id, "●")

    def _place_tui_cell(r_y: int, c_x: int, gl: str, ch_col: str, hit_n: int) -> None:
        gw = max(1, char_display_width(gl))
        if gw == 2 and canvas_w >= 2 and c_x >= canvas_w - 1:
            c_x = canvas_w - 2
        # Clear any wide character whose right half occupies `c_x`
        if char_grid[r_y][c_x][0] == "" and c_x > 0:
            char_grid[r_y][c_x - 1] = (" ", None, 0)
        # Clear any wide character starting at `c_x` whose right half is at `c_x + 1`
        if c_x + 1 < canvas_w and char_grid[r_y][c_x + 1][0] == "":
            char_grid[r_y][c_x + 1] = (" ", None, 0)
        if gw == 2 and c_x + 1 < canvas_w:
            if c_x + 2 < canvas_w and char_grid[r_y][c_x + 2][0] == "":
                char_grid[r_y][c_x + 2] = (" ", None, 0)
            char_grid[r_y][c_x] = (gl, ch_col, hit_n)
            char_grid[r_y][c_x + 1] = ("", ch_col, 0)
        else:
            char_grid[r_y][c_x] = (gl if gw == 1 else "◈", ch_col, hit_n)

    for idx, sr in enumerate(series_list):
        xs = sr.get("x", [])
        ys = sr.get("y", [])
        n = min(len(xs), len(ys))
        colors_arr = sr.get("colors", [])
        markers_arr = sr.get("markers", [])
        fallback_col = pick_series_color(sr.get("color"), idx, primary_accent)
        fallback_m = normalize_scatter_marker(sr.get("marker", "circle"))

        for i in range(n):
            xv, yv = float(xs[i]), float(ys[i])
            if not (math.isfinite(xv) and math.isfinite(yv)):
                continue
            cx = int(round(((xv - x_min) / (x_max - x_min or 1.0)) * (canvas_w - 1)))
            cy = int(round((canvas_h - 1) - ((yv - y_min) / (y_max - y_min or 1.0)) * (canvas_h - 1)))
            if 0 <= cx < canvas_w and 0 <= cy < canvas_h:
                col_hex = str(colors_arr[i]) if (i < len(colors_arr) and colors_arr[i]) else fallback_col
                m_shape = normalize_scatter_marker(markers_arr[i]) if i < len(markers_arr) else fallback_m
                if m_shape in icons_map and isinstance(icons_map[m_shape].get("force_color"), str):
                    col_hex = str(icons_map[m_shape]["force_color"])
                glyph = _tui_glyph_for(m_shape)
                _, _, cnt = char_grid[cy][cx]
                if char_grid[cy][cx][0] == "" and cx > 0:
                    cnt = char_grid[cy][cx - 1][2]
                    cx = cx - 1
                if cnt >= 1 and merge_ov:
                    _place_tui_cell(cy, cx, "❖", col_hex, cnt + 1)
                else:
                    _place_tui_cell(cy, cx, glyph, col_hex, cnt + 1)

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
            swatch = _tui_glyph_for(normalize_scatter_marker(sr.get("marker", "circle")))
            entry_vis = f" {swatch} {s_lbl} "
            entry_w = terminal_display_width(entry_vis)
            if vis_len + entry_w > inner_w:
                break
            col_seq = bg_seq + _ansi_fg(s_col, ansi, bold=True)
            pieces.append(f"{col_seq} {swatch} {c_lbl}{s_lbl} ")
            vis_len += entry_w
        legend_line = "".join(pieces) + (" " * max(0, inner_w - vis_len))

    if legend_h == 1 and leg_mode == "top":
        rows_out.append(legend_line)

    mid_r = canvas_h // 2
    for r_idx in range(canvas_h):
        parts_r: list[str] = []
        last_col: str | None = None
        for c_idx in range(canvas_w):
            g_ch, col_h, _ = char_grid[r_idx][c_idx]
            if g_ch == "":
                continue
            if col_h is None:
                if last_col is not None and ansi:
                    parts_r.append(bg_seq)
                    last_col = None
                parts_r.append(" ")
            else:
                if ansi and col_h != last_col:
                    parts_r.append(_ansi_fg(col_h, True, bold=True))
                    last_col = col_h
                parts_r.append(g_ch)
        if last_col is not None and ansi:
            parts_r.append(bg_seq)
        b_line = "".join(parts_r)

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


def scatter(
    x_or_y: Any = None,
    y: Any = None,
    z: Any = None,
    **kwargs: Any,
) -> Any:
    """Top-level convenience constructor: returns `Scatter` (2D) or auto-detects `Scatter3D` when `z` is provided."""
    from .plot3d import is_3d_series_dict
    from .scatter3d import Scatter3D

    if z is not None or is_3d_series_dict(x_or_y):
        return Scatter3D(x_or_y, y, z, **kwargs)
    return Scatter(x_or_y, y, **kwargs)


register_chart_renderers(
    "scatter",
    pillow=_render_scatter_pillow,
    svg=_render_scatter_svg,
    tui=_render_scatter_tui,
)
