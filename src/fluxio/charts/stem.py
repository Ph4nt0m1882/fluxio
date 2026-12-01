"""Level-3 `Stem` / Lollipop chart (`Visual` -> `Axis2D` -> `Stem`) supporting numeric & categorical inputs,
vertical (`orientation='v'`) & horizontal (`orientation='h'`) stems, custom `baseline`, signed bicoloring,
`sort` ('desc'/'asc'), all 6 vector shapes + `fx.Icon` heads, `show_values`, and `Axis2D` thresholds."""

from __future__ import annotations

from collections import deque
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
import html
import math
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
from ..theme import MONOSPACE_STACK, resolve_cell_style
from ..threshold import (
    render_thresholds_pillow_fills,
    render_thresholds_pillow_overlays,
    render_thresholds_svg_fills,
    render_thresholds_svg_overlays,
)
from .bar import normalize_bar_orientation, normalize_bar_sort
from .base import register_chart_renderers
from .braille import _ansi_fg
from .families import (
    Axis2D,
    compute_axis_ticks,
    format_number_value,
    format_tick_number,
    normalize_axis_limits,
    normalize_legend_pos,
    pick_series_color,
)
from .plot import (
    VALID_LINESTYLES,
    _draw_dashed_polyline_pillow,
    _truncate_text_pillow,
)


def _svg_dash_attr(linestyle: str, lw: float) -> str:
    if linestyle == "dashed":
        return f' stroke-dasharray="{lw * 3.2:.1f} {lw * 2.2:.1f}"'
    if linestyle == "dotted":
        return f' stroke-dasharray="{lw * 0.9:.1f} {lw * 2.1:.1f}"'
    return ""
from .scatter import (
    TUI_MARKER_GLYPHS,
    _expand_colors,
    _expand_markers,
    _expand_sizes,
    _is_scalar_number,
    _marker_polygon,
    _to_float_list,
    normalize_scatter_marker,
)


def _normalize_stem_linestyle(raw: str | None) -> str:
    if raw is None:
        return "solid"
    key = str(raw).strip().lower()
    aliases = {"-": "solid", "--": "dashed", ":": "dotted"}
    key = aliases.get(key, key)
    if key in VALID_LINESTYLES:
        return key
    raise ValueError(f"Invalid stem linestyle {raw!r}. Expected 'solid', 'dashed', or 'dotted'.")


def _unpack_stem_inputs(
    x_or_y: Any,
    y_opt: Any = None,
) -> tuple[list[str] | None, list[float], list[float]]:
    """Return `(categories_or_None, xs, ys)` from Mapping, `(cats_or_xs, ys)`, or single `ys`."""
    if isinstance(x_or_y, Mapping):
        cats = [str(k) for k in x_or_y.keys()]
        ys = [float(v) for v in x_or_y.values()]
        xs = [float(i) for i in range(len(ys))]
        return (cats, xs, ys)
    if y_opt is not None:
        raw_x = x_or_y.tolist() if hasattr(x_or_y, "tolist") else list(x_or_y)
        ys = _to_float_list(y_opt)
        if len(raw_x) != len(ys):
            raise ValueError(
                f"Stem x/categories and y must have identical lengths (got {len(raw_x)} vs {len(ys)})."
            )
        if any(isinstance(el, str) for el in raw_x):
            cats = [str(el) for el in raw_x]
            xs = [float(i) for i in range(len(ys))]
            return (cats, xs, ys)
        return (None, [float(el) for el in raw_x], ys)
    ys = _to_float_list(x_or_y)
    xs = [float(i) for i in range(len(ys))]
    return (None, xs, ys)


def _extract_signed_pair(
    color_raw: Any,
    neg_color: str | None,
    n: int,
    ys: Sequence[float],
    baseline: float,
) -> tuple[str, str] | None:
    if isinstance(color_raw, str) and color_raw.strip().lower() == "signed":
        return ("#22c55e", "#ef4444")
    if neg_color is not None:
        pos_c = str(color_raw).strip() if isinstance(color_raw, str) and color_raw.strip() else "#22c55e"
        return (pos_c, str(neg_color).strip())
    if (
        isinstance(color_raw, tuple)
        and len(color_raw) == 2
        and all(isinstance(c, str) and c.strip().startswith("#") for c in color_raw)
    ):
        if n != 2 or any(v < baseline for v in ys):
            return (color_raw[0].strip(), color_raw[1].strip())
    return None


def _resolve_stem_colors(
    color_raw: Any,
    neg_color: str | None,
    ys: Sequence[float],
    baseline: float,
    cmap: str,
) -> tuple[str | None, list[str | None], tuple[str, str] | None]:
    n = len(ys)
    signed = _extract_signed_pair(color_raw, neg_color, n, ys, baseline)
    if signed is not None:
        pos_c, neg_c = signed
        return (pos_c, [pos_c if v >= baseline else neg_c for v in ys], signed)
    u_col, pt_cols = _expand_colors(color_raw, n, cmap)
    return (u_col, pt_cols, None)


@dataclass
class _StemSeries:
    """Internal static or dynamic stem series inside `Stem`."""

    x_or_source: Any = None
    y_opt: Any = None
    s_raw: Any = 7.0
    color_raw: Any = None
    neg_color: str | None = None
    cmap: str = "viridis"
    marker_raw: Any = "circle"
    linestyle: str = "solid"
    linewidth: float = 2.0
    alpha: float = 0.92
    label: str = ""
    max_points: int = 120
    baseline_ref: float = 0.0

    _static_cats: list[str] | None = field(default=None, init=False, repr=False)
    _static_x: list[float] = field(default_factory=list, init=False, repr=False)
    _static_y: list[float] = field(default_factory=list, init=False, repr=False)
    _static_sizes: list[float] = field(default_factory=list, init=False, repr=False)
    _static_colors: list[str | None] = field(default_factory=list, init=False, repr=False)
    _static_markers: list[str] = field(default_factory=list, init=False, repr=False)
    _static_uids: list[str] = field(default_factory=list, init=False, repr=False)
    _slot_xs: list[float] = field(default_factory=list, init=False, repr=False)
    _morph: MorphTimeline = field(default_factory=MorphTimeline, init=False, repr=False)
    _uniform_color: str | None = field(default=None, init=False, repr=False)
    _signed_pair: tuple[str, str] | None = field(default=None, init=False, repr=False)
    _default_marker: str = field(default="circle", init=False, repr=False)
    _icons: dict[str, Icon] = field(default_factory=dict, init=False, repr=False)

    _is_callable: bool = field(default=False, init=False, repr=False)
    _is_iterator: bool = field(default=False, init=False, repr=False)
    _rolling_y: deque[float] = field(default_factory=deque, init=False, repr=False)
    _rolling_x_next: int = field(default=0, init=False, repr=False)
    _iter_items: list[Any] = field(default_factory=list, init=False, repr=False)
    _iter_exhausted: bool = field(default=False, init=False, repr=False)
    _step_cursor: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        self.linestyle = _normalize_stem_linestyle(self.linestyle)
        self.linewidth = max(0.6, float(self.linewidth))
        self.alpha = max(0.05, min(1.0, float(self.alpha)))
        self.max_points = max(2, int(self.max_points))
        self._rolling_y = deque(maxlen=self.max_points)

        if isinstance(self.marker_raw, (str, Icon)) or self.marker_raw is None:
            self._default_marker = normalize_scatter_marker(self.marker_raw, self._icons)
        else:
            seq_m = [normalize_scatter_marker(m, self._icons) for m in self.marker_raw]
            self._default_marker = seq_m[0] if seq_m else "circle"

        if self.x_or_source is None and self.y_opt is None:
            return

        if self.y_opt is not None or isinstance(self.x_or_source, Mapping):
            cats, xs, ys = _unpack_stem_inputs(self.x_or_source, self.y_opt)
            self._init_static(cats, xs, ys, self.s_raw, self.color_raw, self.marker_raw)
        elif callable(self.x_or_source):
            self._is_callable = True
            sp = _extract_signed_pair(self.color_raw, self.neg_color, 0, (), self.baseline_ref)
            self._signed_pair = sp
            self._uniform_color = sp[0] if sp else (self.color_raw if isinstance(self.color_raw, str) else None)
        elif isinstance(self.x_or_source, Iterator):
            self._is_iterator = True
            sp = _extract_signed_pair(self.color_raw, self.neg_color, 0, (), self.baseline_ref)
            self._signed_pair = sp
            self._uniform_color = sp[0] if sp else (self.color_raw if isinstance(self.color_raw, str) else None)
        elif isinstance(self.x_or_source, Iterable):
            cats, xs, ys = _unpack_stem_inputs(self.x_or_source, None)
            self._init_static(cats, xs, ys, self.s_raw, self.color_raw, self.marker_raw)
        else:
            raise TypeError(
                "Stem expects (x_or_cats, y), a y sequence, a dict, a callable f(t), or a generator."
            )

    def _init_static(
        self,
        cats: list[str] | None,
        xs: list[float],
        ys: list[float],
        s_val: Any,
        c_val: Any,
        m_val: Any,
    ) -> None:
        n = len(ys)
        self._static_cats = cats
        self._static_x = xs
        self._static_y = ys
        self._static_sizes = _expand_sizes(s_val, n, 7.0)
        u_col, pt_cols, sp = _resolve_stem_colors(
            c_val, self.neg_color, ys, self.baseline_ref, self.cmap
        )
        self._uniform_color = u_col
        self._static_colors = pt_cols
        self._signed_pair = sp
        self._static_markers = _expand_markers(m_val, n, self._default_marker, self._icons)
        self._static_uids = [f"st_{i}_{cats[i] if cats else i}" for i in range(n)]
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
            lbl = (
                self._static_cats[i]
                if (self._static_cats is not None and i < len(self._static_cats))
                else format_tick_number(self._static_x[i])
            )
            mk = self._static_markers[i] if i < len(self._static_markers) else self._default_marker
            ic = mk if (isinstance(mk, str) and mk.startswith("icon_")) else None
            out.append(
                MorphItem(
                    uid=self._static_uids[i] if i < len(self._static_uids) else f"st_{i}_{lbl}",
                    label=lbl,
                    value=float(self._static_y[i]),
                    x=float(self._static_x[i]),
                    color=self._static_colors[i] or self._uniform_color,
                    icon=ic,
                    marker=mk,
                    size=float(self._static_sizes[i]) if i < len(self._static_sizes) else 7.0,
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
        if self._static_cats is not None:
            self._static_cats = [it.label for it in nxt]
        self._static_x = list(self._slot_xs)
        self._static_y = [float(it.value) for it in nxt]
        self._static_sizes = [float(it.size) if it.size is not None else 7.0 for it in nxt]
        self._static_colors = [it.color for it in nxt]
        self._static_markers = [it.icon or it.marker or self._default_marker for it in nxt]

    def reset_cursor(self) -> None:
        self._rolling_y.clear()
        self._rolling_x_next = 0
        self._step_cursor = 0

    def add_stems(
        self,
        x_or_cat: Any,
        y: Any,
        *,
        s: Any = None,
        color: Any = None,
        marker: Any = None,
    ) -> None:
        if self.is_dynamic:
            raise RuntimeError("Cannot call add_stems() on a dynamic callable/generator series.")
        if _is_scalar_number(x_or_cat) and _is_scalar_number(y):
            nc = None
            nx = [float(x_or_cat)]
            ny = [float(y)]
        elif isinstance(x_or_cat, str) and _is_scalar_number(y):
            nc = [x_or_cat]
            nx = [float(len(self._static_y))]
            ny = [float(y)]
        else:
            nc, nx, ny = _unpack_stem_inputs(x_or_cat, y)

        k = len(ny)
        if k == 0:
            return
        if nc is not None:
            if self._static_cats is None:
                self._static_cats = [str(int(v)) for v in self._static_x]
            base_idx = len(self._static_cats)
            self._static_cats.extend(nc)
            nx = [float(base_idx + i) for i in range(k)]
        elif self._static_cats is not None:
            self._static_cats.extend(str(v) for v in nx)

        self._static_x.extend(nx)
        self._static_y.extend(ny)
        def_s = self._static_sizes[-1] if self._static_sizes else 7.0
        self._static_sizes.extend(_expand_sizes(s, k, def_s))
        if color is not None:
            _, pt_c, _ = _resolve_stem_colors(color, None, ny, self.baseline_ref, self.cmap)
        elif self._signed_pair is not None:
            pos_c, neg_c = self._signed_pair
            pt_c = [pos_c if v >= self.baseline_ref else neg_c for v in ny]
        else:
            _, pt_c = _expand_colors(self._uniform_color, k, self.cmap)
        self._static_colors.extend(pt_c)
        self._static_markers.extend(_expand_markers(marker, k, self._default_marker, self._icons))

    def set_stem(
        self,
        index_or_cat: int | str,
        *,
        x: float | None = None,
        y: float | None = None,
        s: float | None = None,
        color: str | None = None,
        marker: str | Icon | None = None,
        category: str | None = None,
    ) -> None:
        if self.is_dynamic:
            raise RuntimeError("Cannot call set_stem() on a dynamic callable/generator series.")
        n = len(self._static_y)
        if isinstance(index_or_cat, int) and not isinstance(index_or_cat, bool):
            idx = index_or_cat if index_or_cat >= 0 else n + index_or_cat
            if idx < 0 or idx >= n:
                raise IndexError(f"Stem index {index_or_cat} out of range (length={n}).")
        else:
            target = str(index_or_cat)
            if not self._static_cats or target not in self._static_cats:
                raise KeyError(f"Category {target!r} not found in Stem series.")
            idx = self._static_cats.index(target)

        if x is not None:
            self._static_x[idx] = float(x)
        if y is not None:
            self._static_y[idx] = float(y)
            if color is None and self._signed_pair is not None:
                pos_c, neg_c = self._signed_pair
                self._static_colors[idx] = pos_c if float(y) >= self.baseline_ref else neg_c
        if s is not None:
            self._static_sizes[idx] = max(1.5, float(s))
        if color is not None:
            self._static_colors[idx] = str(color)
        if marker is not None:
            self._static_markers[idx] = normalize_scatter_marker(marker, self._icons)
        if category is not None and self._static_cats is not None:
            self._static_cats[idx] = str(category)

    def set_data(
        self,
        x_or_y: Any,
        y_opt: Any = None,
        *,
        s: Any = None,
        color: Any = None,
        marker: Any = None,
    ) -> None:
        if self.is_dynamic:
            raise RuntimeError("Cannot call set_data() on a dynamic callable/generator series.")
        cats, xs, ys = _unpack_stem_inputs(x_or_y, y_opt)
        self._init_static(
            cats,
            xs,
            ys,
            s if s is not None else self.s_raw,
            color if color is not None else self.color_raw,
            marker if marker is not None else self.marker_raw,
        )

    def _pull_iter_up_to(self, index: int) -> None:
        assert isinstance(self.x_or_source, Iterator)
        while len(self._iter_items) <= index and not self._iter_exhausted:
            try:
                self._iter_items.append(next(self.x_or_source))
            except StopIteration:
                self._iter_exhausted = True
                break

    def _pack_dynamic_frame(
        self,
        cats: list[str] | None,
        xs: list[float],
        ys: list[float],
    ) -> dict[str, Any]:
        n = len(ys)
        _, cols, _ = _resolve_stem_colors(
            self.color_raw, self.neg_color, ys, self.baseline_ref, self.cmap
        )
        return {
            "categories": cats,
            "x": xs,
            "y": ys,
            "sizes": _expand_sizes(self.s_raw, n, 7.0),
            "colors": cols,
            "markers": _expand_markers(self.marker_raw, n, self._default_marker, self._icons),
        }

    def evaluate_stems(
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
                xs_interp = interp_slot_coords(self._slot_xs, slots_t)
                return {
                    "categories": [it.label for it in items_t] if self._static_cats is not None else None,
                    "x": xs_interp,
                    "y": [float(it.value) for it in items_t],
                    "sizes": [float(it.size) if it.size is not None else 7.0 for it in items_t],
                    "colors": [it.color for it in items_t],
                    "markers": [it.icon or it.marker or self._default_marker for it in items_t],
                    "_morph_x": True,
                }
            return {
                "categories": list(self._static_cats) if self._static_cats is not None else None,
                "x": list(self._static_x),
                "y": list(self._static_y),
                "sizes": list(self._static_sizes),
                "colors": list(self._static_colors),
                "markers": list(self._static_markers),
            }

        if self._is_callable:
            fn = self.x_or_source
            assert callable(fn)
            raw = fn(float(t))
            if _is_scalar_number(raw):
                self._rolling_y.append(float(raw))
                self._rolling_x_next += 1
                ys = list(self._rolling_y)
                start_x = self._rolling_x_next - len(ys)
                xs = [float(start_x + i) for i in range(len(ys))]
                return self._pack_dynamic_frame(None, xs, ys)
            if isinstance(raw, tuple) and len(raw) == 2:
                cats, xs, ys = _unpack_stem_inputs(raw[0], raw[1])
            else:
                cats, xs, ys = _unpack_stem_inputs(raw, None)
            return self._pack_dynamic_frame(cats, xs, ys)

        idx = self._step_cursor if step_index is None else max(0, int(step_index))
        if step_index is None:
            self._step_cursor += 1
        self._pull_iter_up_to(idx)
        if not self._iter_items:
            return self._pack_dynamic_frame(None, [], [])
        upto = min(idx, len(self._iter_items) - 1)
        last_item = self._iter_items[upto]
        if _is_scalar_number(last_item):
            win = self._iter_items[max(0, upto + 1 - self.max_points) : upto + 1]
            ys = [float(v) for v in win]
            start_x = max(0, upto + 1 - len(ys))
            xs = [float(start_x + i) for i in range(len(ys))]
            return self._pack_dynamic_frame(None, xs, ys)
        if isinstance(last_item, tuple) and len(last_item) == 2:
            cats, xs, ys = _unpack_stem_inputs(last_item[0], last_item[1])
        else:
            cats, xs, ys = _unpack_stem_inputs(last_item, None)
        return self._pack_dynamic_frame(cats, xs, ys)


class Stem(Axis2D):
    """2D discrete stem / lollipop chart (`Visual` -> `Axis2D` -> `Stem`) supporting numeric & categorical inputs,
    `orientation='v'|'h'`, custom `baseline`, signed bicoloring, `sort`, 6 vector shapes + `fx.Icon` heads, and `fx.Threshold`."""

    kind = "stem"

    def __init__(
        self,
        x_or_y: Any = None,
        y: Any = None,
        *,
        orientation: str = "v",
        baseline: float = 0.0,
        linestyle: str = "solid",
        linewidth: float = 2.0,
        s: Any = 7.0,
        sizes: Any = None,
        color: Any = None,
        neg_color: str | None = None,
        cmap: str = "viridis",
        marker: Any = "circle",
        sort: str | bool | None = None,
        show_values: bool = False,
        unit: str = "",
        precision: int | None = None,
        alpha: float = 0.92,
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
        self.orientation = normalize_bar_orientation(orientation)
        self.baseline = float(baseline)
        self.sort = normalize_bar_sort(sort)
        self.show_values = bool(show_values)
        self.unit = str(unit)
        self.precision = precision
        self._series: list[_StemSeries] = []
        self._mutation_version: int = 0

        if x_or_y is not None or y is not None:
            self.stem(
                x_or_y,
                y,
                linestyle=linestyle,
                linewidth=linewidth,
                s=sizes if sizes is not None else s,
                color=color,
                neg_color=neg_color,
                cmap=cmap,
                marker=marker,
                alpha=alpha,
                label=label,
                max_points=max_points,
            )

    def stem(
        self,
        x_or_y: Any,
        y: Any = None,
        *,
        orientation: str | None = None,
        baseline: float | None = None,
        linestyle: str = "solid",
        linewidth: float = 2.0,
        s: Any = 7.0,
        sizes: Any = None,
        color: Any = None,
        neg_color: str | None = None,
        cmap: str = "viridis",
        marker: Any = "circle",
        sort: str | bool | None = None,
        show_values: bool | None = None,
        unit: str | None = None,
        precision: int | None = None,
        alpha: float = 0.92,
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
    ) -> Stem:
        """Superpose an additional discrete stem series onto this `Stem` chart."""
        if orientation is not None:
            self.orientation = normalize_bar_orientation(orientation)
        if baseline is not None:
            self.baseline = float(baseline)
        if sort is not None:
            self.sort = normalize_bar_sort(sort)
        if show_values is not None:
            self.show_values = bool(show_values)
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

        eff_s = sizes if sizes is not None else s
        self._series.append(
            _StemSeries(
                x_or_source=x_or_y,
                y_opt=y,
                s_raw=eff_s,
                color_raw=color,
                neg_color=neg_color,
                cmap=cmap,
                marker_raw=marker,
                linestyle=linestyle,
                linewidth=linewidth,
                alpha=alpha,
                label=label,
                max_points=max_points,
                baseline_ref=self.baseline,
            )
        )
        self._mutation_version += 1
        return self

    def add_stems(
        self,
        x_or_cat: Any,
        y: Any,
        *,
        s: Any = None,
        color: Any = None,
        marker: Any = None,
        series: int = 0,
    ) -> Stem:
        """Append one `(x, y)` stem or sequences `(xs, ys)` to `series` (default 0)."""
        if not self._series and series == 0:
            self._series.append(_StemSeries(baseline_ref=self.baseline))
        if series < 0 or series >= len(self._series):
            raise IndexError(f"Series index {series} out of range (count={len(self._series)}).")
        self._series[series].add_stems(x_or_cat, y, s=s, color=color, marker=marker)
        self._mutation_version += 1
        return self

    def set_stem(
        self,
        index_or_category: int | str,
        *,
        x: float | None = None,
        y: float | None = None,
        s: float | None = None,
        color: str | None = None,
        marker: str | Icon | None = None,
        category: str | None = None,
        series: int = 0,
    ) -> Stem:
        """Update an existing stem by integer index or category name in-place (chainable)."""
        if series < 0 or series >= len(self._series):
            raise IndexError(f"Series index {series} out of range (count={len(self._series)}).")
        self._series[series].set_stem(
            index_or_category,
            x=x,
            y=y,
            s=s,
            color=color,
            marker=marker,
            category=category,
        )
        self._mutation_version += 1
        return self

    def set_data(
        self,
        x_or_y: Any,
        y: Any = None,
        *,
        s: Any = None,
        color: Any = None,
        marker: Any = None,
        series: int = 0,
    ) -> Stem:
        """Replace all stems in `series` (default 0)."""
        if not self._series and series == 0:
            self._series.append(_StemSeries(baseline_ref=self.baseline))
        if series < 0 or series >= len(self._series):
            raise IndexError(f"Series index {series} out of range (count={len(self._series)}).")
        self._series[series].set_data(x_or_y, y, s=s, color=color, marker=marker)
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
    ) -> Stem:
        """Swap or reorder stems smoothly across X/category slots (`(i, j)`, `[(i, j), ...]`, or `sorted(stem.get_data())`)."""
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
        evals = [sr.evaluate_stems(t, step_index=step_index) for sr in self._series]
        cats, sorted_evals = _normalize_and_sort_stem_evals(evals, self.sort)
        return {
            "id": self.id,
            "categories": cats,
            "series_data": sorted_evals,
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
        all_known_icons: dict[str, Icon] = {}
        used_icon_ids: set[str] = set()

        raw_cur_evals: list[dict[str, Any]] = []
        raw_frames_per_sr: list[list[dict[str, Any]] | None] = []
        n_baked = 0

        for sr in self._series:
            all_known_icons.update(sr._icons)
            if bake_duration is not None and sr.is_dynamic:
                sr.reset_cursor()
                n_baked = max(1, int(round(bake_duration * fps)))
                frs = [
                    sr.evaluate_stems(i / fps, step_index=i, total_budget=bake_duration, animated=True)
                    for i in range(n_baked)
                ]
                raw_frames_per_sr.append(frs)
                raw_cur_evals.append(frs[0])
            else:
                raw_frames_per_sr.append(None)
                raw_cur_evals.append(sr.evaluate_stems(t, step_index=step_index))

        categories, cur_sorted = _normalize_and_sort_stem_evals(raw_cur_evals, self.sort)

        baked_frames_by_sr: list[list[dict[str, Any]] | None] = [None] * len(self._series)
        if n_baked > 0:
            for idx_s, frs_raw in enumerate(raw_frames_per_sr):
                if frs_raw is not None:
                    baked_frames_by_sr[idx_s] = []
            for f_i in range(n_baked):
                f_evals = [
                    frs_raw[f_i] if frs_raw is not None else raw_cur_evals[idx_s]
                    for idx_s, frs_raw in enumerate(raw_frames_per_sr)
                ]
                _, f_sorted = _normalize_and_sort_stem_evals(f_evals, self.sort)
                for idx_s, fr_list in enumerate(baked_frames_by_sr):
                    if fr_list is not None:
                        fs = f_sorted[idx_s]
                        for mid in fs["markers"]:
                            if isinstance(mid, str) and mid.startswith("icon_"):
                                used_icon_ids.add(mid)
                        fr_list.append(fs)

        series_specs: list[dict[str, Any]] = []
        for idx, sr in enumerate(self._series):
            cs_ev = cur_sorted[idx]
            for mid in cs_ev["markers"]:
                if isinstance(mid, str) and mid.startswith("icon_"):
                    used_icon_ids.add(mid)
            rep_m = cs_ev["markers"][0] if cs_ev["markers"] else sr._default_marker
            if isinstance(rep_m, str) and rep_m.startswith("icon_"):
                used_icon_ids.add(rep_m)

            series_specs.append(
                {
                    "label": sr.label,
                    "x": cs_ev["x"],
                    "y": cs_ev["y"],
                    "sizes": cs_ev["sizes"],
                    "colors": cs_ev["colors"],
                    "markers": cs_ev["markers"],
                    "color": sr._uniform_color,
                    "marker": rep_m,
                    "linestyle": sr.linestyle,
                    "linewidth": sr.linewidth,
                    "alpha": sr.alpha,
                    "frames": baked_frames_by_sr[idx],
                }
            )

        icons_dict = {
            iid: all_known_icons[iid].to_dict()
            for iid in sorted(used_icon_ids)
            if iid in all_known_icons
        }

        cell_tmp = {
            "orientation": self.orientation,
            "baseline": self.baseline,
            "categories": categories,
            "show_values": self.show_values,
            "series": series_specs,
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "ymin": self.ymin,
            "ymax": self.ymax,
        }
        th_hints: list[tuple[float | None, float | None]] = []
        for th in self._thresholds:
            th_hints.extend(th.bound_hints())
        bx0, bx1, by0, by1 = compute_stem_axis_bounds(cell_tmp, extra_hints=th_hints)
        compiled_th = [th.compile_spec(bx0, bx1, by0, by1) for th in self._thresholds]

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "orientation": self.orientation,
            "baseline": self.baseline,
            "sort": self.sort,
            "categories": categories,
            "show_values": self.show_values,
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
            "legend": self.legend,
            "color": None,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": resolved,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "icons": icons_dict,
            "thresholds": compiled_th,
            "series": series_specs,
        }


# --- Sorting, Bounds & Shared Geometry ---


def _normalize_and_sort_stem_evals(
    evals: list[dict[str, Any]],
    sort_dir: str | None,
) -> tuple[list[str] | None, list[dict[str, Any]]]:
    if not evals:
        return (None, [])

    has_cats = any(ev.get("categories") is not None for ev in evals)
    if not has_cats:
        if sort_dir is None:
            return (None, evals)
        desc = sort_dir == "desc"
        out_num: list[dict[str, Any]] = []
        for ev in evals:
            ys = ev["y"]
            order = sorted(range(len(ys)), key=lambda i: float(ys[i]), reverse=desc)
            out_num.append(
                {
                    "categories": None,
                    "x": [float(idx) for idx in range(len(order))],
                    "y": [ev["y"][i] for i in order],
                    "sizes": [ev["sizes"][i] for i in order],
                    "colors": [ev["colors"][i] for i in order],
                    "markers": [ev["markers"][i] for i in order],
                }
            )
        return (None, out_num)

    # Categorical mode: merge category order across series & optionally sort
    seen: set[str] = set()
    cats: list[str] = []
    for ev in evals:
        c_list = ev.get("categories") or [str(int(x)) for x in ev.get("x", ())]
        for c in c_list:
            if c not in seen:
                seen.add(c)
                cats.append(c)

    aligned: list[dict[str, Any]] = []
    for ev in evals:
        src_cats = ev.get("categories") or [str(int(x)) for x in ev.get("x", ())]
        idx_m = {c: i for i, c in enumerate(src_cats)}
        ay: list[float] = []
        asizes: list[float] = []
        acols: list[str | None] = []
        amarks: list[str] = []
        def_m = ev["markers"][0] if ev.get("markers") else "circle"
        for c in cats:
            j = idx_m.get(c)
            if j is None or j >= len(ev["y"]):
                ay.append(0.0)
                asizes.append(7.0)
                acols.append(None)
                amarks.append(def_m)
            else:
                ay.append(float(ev["y"][j]))
                asizes.append(float(ev["sizes"][j]))
                acols.append(ev["colors"][j])
                amarks.append(ev["markers"][j])
        if ev.get("_morph_x") and src_cats == cats and len(ev.get("x", ())) == len(cats):
            ax = [float(xv) for xv in ev["x"]]
        else:
            ax = [float(i) for i in range(len(cats))]
        aligned.append(
            {
                "categories": cats,
                "x": ax,
                "y": ay,
                "sizes": asizes,
                "colors": acols,
                "markers": amarks,
            }
        )

    if sort_dir is not None and len(cats) > 1:
        desc = sort_dir == "desc"
        order = sorted(
            range(len(cats)),
            key=lambda i: sum(float(sr["y"][i]) for sr in aligned),
            reverse=desc,
        )
        cats = [cats[i] for i in order]
        reordered: list[dict[str, Any]] = []
        for sr in aligned:
            reordered.append(
                {
                    "categories": cats,
                    "x": [float(k) for k in range(len(cats))],
                    "y": [sr["y"][i] for i in order],
                    "sizes": [sr["sizes"][i] for i in order],
                    "colors": [sr["colors"][i] for i in order],
                    "markers": [sr["markers"][i] for i in order],
                }
            )
        aligned = reordered

    return (cats, aligned)


def compute_stem_axis_bounds(
    cell: Mapping[str, Any],
    *,
    extra_hints: Sequence[tuple[float | None, float | None]] | None = None,
) -> tuple[float, float, float, float]:
    orient = str(cell.get("orientation", "v"))
    baseline = float(cell.get("baseline", 0.0))
    cats = cell.get("categories")
    series_list = list(cell.get("series") or ())
    show_vals = bool(cell.get("show_values", False))
    has_icons = any(
        isinstance(sr.get("marker"), str) and str(sr.get("marker")).startswith("icon_")
        or any(isinstance(m, str) and m.startswith("icon_") for m in (sr.get("markers") or ()))
        for sr in series_list
    )
    headroom = 0.22 if (has_icons or show_vals) else 0.13

    val_min = baseline
    val_max = baseline
    pos_vals: list[float] = []
    for sr in series_list:
        for v in sr.get("y") or ():
            fv = float(v)
            if math.isfinite(fv):
                val_min = min(val_min, fv)
                val_max = max(val_max, fv)
        for xv in sr.get("x") or ():
            fxv = float(xv)
            if math.isfinite(fxv):
                pos_vals.append(fxv)

    all_hints: list[tuple[float | None, float | None]] = list(extra_hints or ())
    for th in cell.get("thresholds") or ():
        for hp in th.get("bound_hints") or ():
            if isinstance(hp, Sequence) and len(hp) >= 2:
                all_hints.append(
                    (
                        float(hp[0]) if hp[0] is not None else None,
                        float(hp[1]) if hp[1] is not None else None,
                    )
                )

    for hx, hy in all_hints:
        hv = hx if orient == "h" else hy
        if hv is not None and math.isfinite(hv):
            val_min = min(val_min, hv)
            val_max = max(val_max, hv)

    span_v = (val_max - val_min) or 1.0
    auto_v_hi = val_max + span_v * headroom if val_max > baseline else (baseline + 1.0 if val_min == baseline else baseline + span_v * 0.06)
    auto_v_lo = val_min - span_v * headroom if val_min < baseline else (baseline - span_v * 0.04 if val_max > baseline else baseline)

    if cats is not None:
        n_cats = max(1, len(cats))
        auto_p_lo, auto_p_hi = -0.60, float(n_cats) - 0.40
    elif pos_vals:
        p_min, p_max = min(pos_vals), max(pos_vals)
        p_span = (p_max - p_min) or 1.0
        auto_p_lo = p_min - p_span * 0.07
        auto_p_hi = p_max + p_span * 0.07
    else:
        auto_p_lo, auto_p_hi = 0.0, 1.0

    xlim = cell.get("xlim")
    ylim = cell.get("ylim")
    eff_xmin = float(cell["xmin"]) if cell.get("xmin") is not None else (float(xlim[0]) if xlim and xlim[0] is not None else None)
    eff_xmax = float(cell["xmax"]) if cell.get("xmax") is not None else (float(xlim[1]) if xlim and xlim[1] is not None else None)
    eff_ymin = float(cell["ymin"]) if cell.get("ymin") is not None else (float(ylim[0]) if ylim and ylim[0] is not None else None)
    eff_ymax = float(cell["ymax"]) if cell.get("ymax") is not None else (float(ylim[1]) if ylim and ylim[1] is not None else None)

    if orient == "v":
        x0 = eff_xmin if eff_xmin is not None else auto_p_lo
        x1 = eff_xmax if eff_xmax is not None else auto_p_hi
        y0 = eff_ymin if eff_ymin is not None else auto_v_lo
        y1 = eff_ymax if eff_ymax is not None else auto_v_hi
    else:
        x0 = eff_xmin if eff_xmin is not None else auto_v_lo
        x1 = eff_xmax if eff_xmax is not None else auto_v_hi
        y0 = eff_ymin if eff_ymin is not None else auto_p_lo
        y1 = eff_ymax if eff_ymax is not None else auto_p_hi

    if x0 >= x1:
        x1 = x0 + 1.0
    if y0 >= y1:
        y1 = y0 + 1.0
    return (x0, x1, y0, y1)


def _pack_stem_legend_rows(
    series_list: Sequence[Mapping[str, Any]],
    thresholds: Sequence[Mapping[str, Any]],
    cs: Mapping[str, Any],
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

    entries: list[tuple[str, str, str]] = []
    for idx, sr in enumerate(series_list):
        lbl = str(sr.get("label", "")).strip()
        if not lbl:
            continue
        col = (
            str(cs["reverse_ink"])
            if (is_rev and idx == 0 and not sr.get("color"))
            else pick_series_color(sr.get("color"), idx, str(cs["accent"]))
        )
        entries.append((lbl, col, str(sr.get("marker", "circle"))))
    for th in thresholds:
        if th.get("in_legend") and str(th.get("label", "")).strip():
            entries.append((str(th["label"]).strip(), str(th.get("color", "#ef4444")), "__threshold__"))

    for lbl, col, mk in entries:
        iw = swatch_plus_gap + measure_label(lbl)
        needed = iw if not cur_row else (item_gap + iw)
        if cur_row and (cur_w + needed) > max_w:
            rows.append(cur_row)
            cur_row = [(lbl, col, mk, iw)]
            cur_w = iw
        else:
            cur_row.append((lbl, col, mk, iw))
            cur_w += needed
    if cur_row:
        rows.append(cur_row)
    return rows


# --- Pillow, SVG & Terminal Renderers ---


def _render_stem_pillow(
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

    orient = str(cell.get("orientation", "v"))
    baseline = float(cell.get("baseline", 0.0))
    raw_cats = cell.get("categories")
    cats = [str(c) for c in raw_cats] if raw_cats is not None else None
    series_list = cell.get("series", [])
    thresholds = cell.get("thresholds") or []
    icons_map: Mapping[str, Any] = cell.get("icons") or {}

    leg_mode = normalize_legend_pos(cell.get("legend", True))
    has_any_lbl = any(str(sr.get("label", "")).strip() for sr in series_list) or any(
        th.get("in_legend") and str(th.get("label", "")).strip() for th in thresholds
    )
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
    f_cat = load_font(int(round(11.5 * fscale * s)), bold=True, mono=is_mono)
    f_val = load_font(int(round(10.5 * fscale * s)), bold=True, mono=is_mono)
    f_axis = load_font(int(round(12.0 * fscale * s)), bold=True, mono=is_mono)

    pad_x = 20.0 * s
    badge_reserve = (72.0 if is_mono else 28.0) * s if is_dyn else 0.0
    if label:
        hdr_raw = f"┤ {label} ├" if is_mono else label
        hdr_fit = _truncate_text_pillow(tdraw, hdr_raw, f_hdr, cw_i - pad_x * 2.0 - badge_reserve)
        tdraw.text((pad_x, 13.0 * fscale * s), hdr_fit, fill=rgba(txt_hex, txt_op), font=f_hdr)

    leg_avail_w = cw_i - pad_x * 2.0 - (badge_reserve if (eff_leg == "top" and not label) else 0.0)
    leg_rows = (
        _pack_stem_legend_rows(
            series_list,
            thresholds,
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
    bot_pad = (axes_bot_h + len(leg_rows) * leg_row_h + 10.0 * fscale * s) if (eff_leg == "bottom" and leg_rows) else ((46.0 if xlabel else 30.0) * fscale * s)

    x_min, x_max, y_min, y_max = compute_stem_axis_bounds(cell)
    est_ax_h = max(32.0 * s, ch_i - top_pad - bot_pad)

    if orient == "h" and cats is not None:
        vis_y_ticks: list[float] = []
        max_left_lbl_w = min(cw_i * 0.34, max((tdraw.textlength(c, font=f_cat) for c in cats), default=28.0 * s))
    else:
        y_ticks = compute_axis_ticks(y_min, y_max, max(3, int(est_ax_h / (50.0 * s))), step=cell.get("ystep"), explicit_min=cell.get("ymin"))
        vis_y_ticks = [yt for yt in y_ticks if y_min - 1e-9 <= yt <= y_max + 1e-9]
        max_left_lbl_w = max((tdraw.textlength(format_tick_number(yt), font=f_tick) for yt in vis_y_ticks), default=20.0 * s)

    left_pad = max(58.0 * fscale * s, 38.0 * fscale * s + max_left_lbl_w) if ylabel else max(44.0 * fscale * s, 20.0 * fscale * s + max_left_lbl_w)
    est_ax_w = max(40.0 * s, cw_i - left_pad - 22.0 * fscale * s)

    if orient == "v" and cats is not None:
        vis_x_ticks: list[float] = []
        half_last_xw = 0.0
    else:
        x_ticks = compute_axis_ticks(x_min, x_max, max(3, int(est_ax_w / (80.0 * s))), step=cell.get("xstep"), explicit_min=cell.get("xmin"))
        vis_x_ticks = [xt for xt in x_ticks if x_min - 1e-9 <= xt <= x_max + 1e-9]
        half_last_xw = 0.5 * tdraw.textlength(format_tick_number(vis_x_ticks[-1]), font=f_tick) if vis_x_ticks else 0.0

    right_pad = max(22.0 * fscale * s, half_last_xw + 14.0 * s)
    ax_x, ax_y = left_pad, top_pad
    ax_w = max(40.0 * s, cw_i - left_pad - right_pad)
    ax_h = max(32.0 * s, ch_i - top_pad - bot_pad)

    def to_px_x(xv: float) -> float:
        return ((xv - x_min) / (x_max - x_min or 1.0)) * ax_w

    def to_px_y(yv: float) -> float:
        return ax_h - ((yv - y_min) / (y_max - y_min or 1.0)) * ax_h

    grid_rgba = rgba(ink_hex, 0.16)
    spine_rgba = rgba(ink_hex, 0.36)
    show_grid = bool(cell.get("grid", True))

    # Y ticks or horizontal categories
    if orient == "h" and cats is not None:
        n_cats = len(cats)
        cat_stride = max(1, math.ceil(n_cats / max(2, int(ax_h / (18.0 * s)))))
        for c_i, c_lbl in enumerate(cats):
            if c_i % cat_stride != 0:
                continue
            py = ax_y + to_px_y(float(n_cats - 1 - c_i))
            c_fit = _truncate_text_pillow(tdraw, c_lbl, f_cat, max_left_lbl_w + 4 * s)
            tdraw.text((ax_x - 8 * s, py), c_fit, fill=rgba(txt_hex, 0.92), font=f_cat, anchor="rm")
    else:
        y_stride = max(1, math.ceil(len(vis_y_ticks) / max(2, int(ax_h / (18.0 * s)))))
        for y_i, yt in enumerate(vis_y_ticks):
            py = ax_y + to_px_y(yt)
            if show_grid:
                tdraw.line([(ax_x, py), (ax_x + ax_w, py)], fill=grid_rgba, width=max(1, int(round(s))))
            if y_i % y_stride == 0:
                tdraw.text((ax_x - 8 * s, py), format_tick_number(yt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")

    # X ticks or vertical categories
    if orient == "v" and cats is not None:
        n_cats = len(cats)
        cat_stride = max(1, math.ceil(n_cats / max(2, int(ax_w / (56.0 * s)))))
        slot_px_w = ax_w / max(1, n_cats)
        for c_i, c_lbl in enumerate(cats):
            if c_i % cat_stride != 0:
                continue
            px = ax_x + to_px_x(float(c_i))
            c_fit = _truncate_text_pillow(tdraw, c_lbl, f_cat, max(28.0 * s, slot_px_w * cat_stride - 6 * s))
            tdraw.text((px, ax_y + ax_h + 7 * s), c_fit, fill=rgba(txt_hex, 0.90), font=f_cat, anchor="mt")
    else:
        x_stride = max(1, math.ceil(len(vis_x_ticks) / max(2, int(ax_w / (38.0 * s)))))
        for x_i, xt in enumerate(vis_x_ticks):
            px = ax_x + to_px_x(xt)
            if show_grid:
                tdraw.line([(px, ax_y), (px, ax_y + ax_h)], fill=grid_rgba, width=max(1, int(round(s))))
            if x_i % x_stride == 0:
                tdraw.text((px, ax_y + ax_h + 7 * s), format_tick_number(xt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")

    tdraw.line([(ax_x, ax_y), (ax_x, ax_y + ax_h), (ax_x + ax_w, ax_y + ax_h)], fill=spine_rgba, width=max(1, int(round(1.2 * s))))

    if xlabel:
        tdraw.text((ax_x + ax_w / 2.0, ax_y + ax_h + 25 * fscale * s), xlabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.12)), font=f_axis, anchor="mt")
    if ylabel:
        lbl_im = Image.new("RGBA", (int(round(ax_h)), int(round(24 * fscale * s))), (0, 0, 0, 0))
        ImageDraw.Draw(lbl_im).text((lbl_im.width / 2.0, lbl_im.height / 2.0), ylabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.12)), font=f_axis, anchor="mm")
        rot = lbl_im.rotate(90, expand=True)
        dest_x = max(int(round(4 * s)), int(round(ax_x - 14.0 * fscale * s - max_left_lbl_w - rot.width)))
        dest_y = int(round(ax_y + (ax_h - rot.height) / 2.0))
        tdraw._image.alpha_composite(rot, dest=(dest_x, dest_y))  # type: ignore[attr-defined]

    pw_i, ph_i = max(4, int(round(ax_w))), max(4, int(round(ax_h)))
    plot_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
    if thresholds:
        plot_layer = render_thresholds_pillow_fills(plot_layer, thresholds, to_px_x, to_px_y, rgba)
    pdraw = ImageDraw.Draw(plot_layer)

    # Prominent baseline bar
    base_rgba = rgba(ink_hex, 0.62)
    if orient == "v":
        by_px = to_px_y(baseline)
        pdraw.line([(0.0, by_px), (ax_w, by_px)], fill=base_rgba, width=max(1, int(round(1.8 * s))))
    else:
        bx_px = to_px_x(baseline)
        pdraw.line([(bx_px, 0.0), (bx_px, ax_h)], fill=base_rgba, width=max(1, int(round(1.8 * s))))

    show_vals = bool(cell.get("show_values", False))
    unit_s = str(cell.get("unit", ""))
    prec_opt = cell.get("precision")
    n_cats = len(cats) if cats is not None else 0
    rim_rgba = rgba("#090d16" if not is_rev else "#ffffff", 0.55)

    for s_idx, sr in enumerate(series_list):
        xs = sr.get("x") or []
        ys = sr.get("y") or []
        sizes = sr.get("sizes") or []
        cols = sr.get("colors") or []
        marks = sr.get("markers") or []
        ls = str(sr.get("linestyle", "solid"))
        lw = max(1, int(round(float(sr.get("linewidth", 2.0)) * s)))
        alpha_v = float(sr.get("alpha", 0.92))
        fallback_col = (
            str(cs["reverse_ink"])
            if (is_rev and s_idx == 0 and not sr.get("color"))
            else pick_series_color(sr.get("color"), s_idx, str(cs["accent"]))
        )

        # Pass 1: Stems
        for i, yv_raw in enumerate(ys):
            yv = float(yv_raw)
            xv = float(xs[i]) if i < len(xs) else float(i)
            c_hex = str(cols[i]) if (i < len(cols) and cols[i]) else fallback_col
            if orient == "v":
                px = to_px_x(xv)
                p0, p1 = (px, to_px_y(baseline)), (px, to_px_y(yv))
            else:
                pos_y = float(n_cats - 1 - int(round(xv))) if cats is not None else xv
                py = to_px_y(pos_y)
                p0, p1 = (to_px_x(baseline), py), (to_px_x(yv), py)
            _draw_dashed_polyline_pillow(pdraw, [p0, p1], rgba(c_hex, alpha_v * 0.90), lw, ls, s)

        # Pass 2: Marker / Icon heads + optional value labels
        for i, yv_raw in enumerate(ys):
            yv = float(yv_raw)
            xv = float(xs[i]) if i < len(xs) else float(i)
            c_hex = str(cols[i]) if (i < len(cols) and cols[i]) else fallback_col
            rad = float(sizes[i] if i < len(sizes) else 7.0) * r_scale
            mk = str(marks[i]) if i < len(marks) else str(sr.get("marker", "circle"))
            if orient == "v":
                cx_p, cy_p = to_px_x(xv), to_px_y(yv)
            else:
                pos_y = float(n_cats - 1 - int(round(xv))) if cats is not None else xv
                cx_p, cy_p = to_px_x(yv), to_px_y(pos_y)

            if mk.startswith("icon_") and mk in icons_map:
                draw_icon_on_pillow(plot_layer, icons_map[mk], cx_p, cy_p, rad, c_hex, alpha_v, ignore_anchor=True)
                pdraw = ImageDraw.Draw(plot_layer)
            else:
                mpoly = _marker_polygon(cx_p, cy_p, rad, mk)
                if mpoly is None:
                    pdraw.ellipse([cx_p - rad, cy_p - rad, cx_p + rad, cy_p + rad], fill=rgba(c_hex, alpha_v), outline=rim_rgba, width=max(1, int(round(1.1 * s))))
                else:
                    pdraw.polygon(mpoly, fill=rgba(c_hex, alpha_v), outline=rim_rgba, width=max(1, int(round(1.1 * s))))

            if show_vals:
                v_str = format_number_value(yv, prec_opt) + unit_s
                if orient == "v":
                    dir_y = -1.0 if yv >= baseline else 1.0
                    vy = max(7.0 * s, min(ph_i - 7.0 * s, cy_p + dir_y * (rad + 9.0 * s)))
                    pdraw.text((cx_p, vy), v_str, fill=rgba(txt_hex, 0.95), font=f_val, anchor="mm")
                else:
                    dir_x = 1.0 if yv >= baseline else -1.0
                    tw_v = pdraw.textlength(v_str, font=f_val)
                    vx = cx_p + dir_x * (rad + 5.0 * s)
                    if dir_x > 0 and vx + tw_v > pw_i - 3.0 * s:
                        vx = max(3.0 * s, pw_i - tw_v - 3.0 * s)
                    elif dir_x < 0 and vx - tw_v < 3.0 * s:
                        vx = min(pw_i - 3.0 * s, tw_v + 3.0 * s)
                    pdraw.text((vx, cy_p), v_str, fill=rgba(txt_hex, 0.95), font=f_val, anchor="lm" if dir_x > 0 else "rm")

    if thresholds:
        render_thresholds_pillow_overlays(plot_layer, thresholds, to_px_x, to_px_y, rgba, load_font, fscale, s, is_mono, _draw_dashed_polyline_pillow)

    tdraw._image.alpha_composite(plot_layer, dest=(int(round(ax_x)), int(round(ax_y))))  # type: ignore[attr-defined]

    if leg_rows:
        base_leg_y = top_leg_y0 if eff_leg == "top" else (ax_y + ax_h + axes_bot_h)
        sw_r = 5.0 * fscale * s
        it_gap = 16.0 * fscale * s
        for r_i, row_items in enumerate(leg_rows):
            leg_cy = base_leg_y + (r_i + 0.5) * leg_row_h
            cur_x = pad_x
            for s_lbl, s_col, mk, item_w in row_items:
                if mk.startswith("icon_") and mk in icons_map:
                    draw_icon_on_pillow(tdraw._image, icons_map[mk], cur_x + 6.0 * fscale * s, leg_cy, sw_r, s_col, 1.0, ignore_anchor=True)  # type: ignore[attr-defined]
                else:
                    tdraw.ellipse([cur_x + 1 * s, leg_cy - sw_r, cur_x + 1 * s + sw_r * 2, leg_cy + sw_r], fill=rgba(s_col, 1.0))
                tdraw.text((cur_x + 16.0 * fscale * s, leg_cy), s_lbl, fill=rgba(txt_hex, min(1.0, txt_op * 0.92)), font=f_leg, anchor="lm")
                cur_x += item_w + it_gap


def _render_stem_svg(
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

    orient = str(cell.get("orientation", "v"))
    baseline = float(cell.get("baseline", 0.0))
    raw_cats = cell.get("categories")
    cats = [str(c) for c in raw_cats] if raw_cats is not None else None
    series_list = cell.get("series", [])
    thresholds = cell.get("thresholds") or []
    icons_map: Mapping[str, Any] = cell.get("icons") or {}

    leg_mode = normalize_legend_pos(cell.get("legend", True))
    has_any_lbl = any(str(sr.get("label", "")).strip() for sr in series_list) or any(
        th.get("in_legend") and str(th.get("label", "")).strip() for th in thresholds
    )
    eff_leg = leg_mode if has_any_lbl else "none"

    label = str(cell.get("label", "")).strip()
    is_dyn = bool(cell.get("dynamic"))
    has_header = bool(label) or is_dyn
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()

    pad_x = 20.0
    badge_reserve = (72.0 if is_mono else 28.0) if is_dyn else 0.0
    leg_avail_w = rw - pad_x * 2.0 - (badge_reserve if (eff_leg == "top" and not label) else 0.0)
    leg_rows = (
        _pack_stem_legend_rows(
            series_list,
            thresholds,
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
    top_leg_y0 = (35.0 if label else 13.0) * fscale if (eff_leg == "top" and leg_rows) else 0.0
    top_pad = (top_leg_y0 + len(leg_rows) * leg_row_h + 8.0 * fscale) if (eff_leg == "top" and leg_rows) else ((38.0 if has_header else 18.0) * fscale)
    axes_bot_h = (44.0 if xlabel else 26.0) * fscale
    bot_pad = (axes_bot_h + len(leg_rows) * leg_row_h + 10.0 * fscale) if (eff_leg == "bottom" and leg_rows) else ((46.0 if xlabel else 30.0) * fscale)

    x_min, x_max, y_min, y_max = compute_stem_axis_bounds(cell)
    est_ax_h = max(32.0, rh - top_pad - bot_pad)

    if orient == "h" and cats is not None:
        vis_y_ticks: list[float] = []
        max_left_w = min(rw * 0.34, max((len(c) * 6.8 * fscale for c in cats), default=28.0))
    else:
        y_ticks = compute_axis_ticks(y_min, y_max, max(3, int(est_ax_h / 50.0)), step=cell.get("ystep"), explicit_min=cell.get("ymin"))
        vis_y_ticks = [yt for yt in y_ticks if y_min - 1e-9 <= yt <= y_max + 1e-9]
        max_left_w = max((len(format_tick_number(yt)) * 6.6 * fscale for yt in vis_y_ticks), default=20.0)

    left_pad = max(58.0 * fscale, 38.0 * fscale + max_left_w) if ylabel else max(44.0 * fscale, 20.0 * fscale + max_left_w)
    est_ax_w = max(40.0, rw - left_pad - 22.0 * fscale)

    if orient == "v" and cats is not None:
        vis_x_ticks: list[float] = []
        half_last_xw = 0.0
    else:
        x_ticks = compute_axis_ticks(x_min, x_max, max(3, int(est_ax_w / 80.0)), step=cell.get("xstep"), explicit_min=cell.get("xmin"))
        vis_x_ticks = [xt for xt in x_ticks if x_min - 1e-9 <= xt <= x_max + 1e-9]
        half_last_xw = 0.5 * len(format_tick_number(vis_x_ticks[-1])) * 6.6 * fscale if vis_x_ticks else 0.0

    right_pad = max(22.0 * fscale, half_last_xw + 14.0)
    ax_x, ax_y = rx + left_pad, ry + top_pad
    ax_w, ax_h = max(40.0, rw - left_pad - right_pad), max(32.0, rh - top_pad - bot_pad)

    ink_hex = html.escape(cs["reverse_ink"] if is_rev else cs["muted"])
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = html.escape(cs["reverse_ink"] if is_rev else cs["text"])
    txt_op = float(cs["text_opacity"])

    parts: list[str] = []
    if label:
        hdr_txt = f"┤ {label} ├" if is_mono else label
        parts.append(
            f'  <text x="{rx + pad_x:.1f}" y="{ry + 25 * fscale:.1f}" fill="{txt_hex}" fill-opacity="{txt_op:.2f}" '
            f'font-family="{cell_font}" font-size="{14 * fscale:.1f}" font-weight="700">{html.escape(hdr_txt)}</text>'
        )

    def to_svg_x(xv: float) -> float:
        return ax_x + ((xv - x_min) / (x_max - x_min or 1.0)) * ax_w

    def to_svg_y(yv: float) -> float:
        return ax_y + ax_h - ((yv - y_min) / (y_max - y_min or 1.0)) * ax_h

    show_grid = bool(cell.get("grid", True))
    tick_fs = 11.0 * fscale

    if orient == "h" and cats is not None:
        n_cats = len(cats)
        cat_stride = max(1, math.ceil(n_cats / max(2, int(ax_h / 18.0))))
        for c_i, c_lbl in enumerate(cats):
            if c_i % cat_stride == 0:
                py = to_svg_y(float(n_cats - 1 - c_i))
                parts.append(f'  <text x="{ax_x - 8:.1f}" y="{py:.1f}" text-anchor="end" dominant-baseline="middle" fill="{txt_hex}" fill-opacity="0.92" font-family="{cell_font}" font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(c_lbl)}</text>')
    else:
        y_stride = max(1, math.ceil(len(vis_y_ticks) / max(2, int(ax_h / 18.0))))
        for y_i, yt in enumerate(vis_y_ticks):
            py = to_svg_y(yt)
            if show_grid:
                parts.append(f'  <line x1="{ax_x:.1f}" y1="{py:.1f}" x2="{ax_x + ax_w:.1f}" y2="{py:.1f}" stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />')
            if y_i % y_stride == 0:
                parts.append(f'  <text x="{ax_x - 8:.1f}" y="{py:.1f}" text-anchor="end" dominant-baseline="middle" fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" font-size="{tick_fs:.1f}">{html.escape(format_tick_number(yt))}</text>')

    if orient == "v" and cats is not None:
        n_cats = len(cats)
        cat_stride = max(1, math.ceil(n_cats / max(2, int(ax_w / 56.0))))
        for c_i, c_lbl in enumerate(cats):
            if c_i % cat_stride == 0:
                px = to_svg_x(float(c_i))
                parts.append(f'  <text x="{px:.1f}" y="{ax_y + ax_h + 16:.1f}" text-anchor="middle" fill="{txt_hex}" fill-opacity="0.90" font-family="{cell_font}" font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(c_lbl)}</text>')
    else:
        x_stride = max(1, math.ceil(len(vis_x_ticks) / max(2, int(ax_w / 38.0))))
        for x_i, xt in enumerate(vis_x_ticks):
            px = to_svg_x(xt)
            if show_grid:
                parts.append(f'  <line x1="{px:.1f}" y1="{ax_y:.1f}" x2="{px:.1f}" y2="{ax_y + ax_h:.1f}" stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />')
            if x_i % x_stride == 0:
                parts.append(f'  <text x="{px:.1f}" y="{ax_y + ax_h + 16:.1f}" text-anchor="middle" fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" font-size="{tick_fs:.1f}">{html.escape(format_tick_number(xt))}</text>')

    parts.append(f'  <path d="M {ax_x:.1f} {ax_y:.1f} L {ax_x:.1f} {ax_y + ax_h:.1f} L {ax_x + ax_w:.1f} {ax_y + ax_h:.1f}" fill="none" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1.2" />')

    if xlabel:
        parts.append(f'  <text x="{ax_x + ax_w / 2:.1f}" y="{ax_y + ax_h + 36 * fscale:.1f}" text-anchor="middle" fill="{ink_hex}" font-family="{cell_font}" font-size="{12 * fscale:.1f}" font-weight="600">{html.escape(xlabel)}</text>')
    if ylabel:
        ly_x, ly_y = max(rx + 12.0, ax_x - 18.0 * fscale - max_left_w), ax_y + ax_h / 2
        parts.append(f'  <text x="{ly_x:.1f}" y="{ly_y:.1f}" text-anchor="middle" transform="rotate(-90 {ly_x:.1f} {ly_y:.1f})" fill="{ink_hex}" font-family="{cell_font}" font-size="{12 * fscale:.1f}" font-weight="600">{html.escape(ylabel)}</text>')

    cell_id_esc = html.escape(str(cell["id"]))
    clip_id = f"fx_stem_area_{cell_id_esc}"
    parts.append(f'  <defs><clipPath id="{clip_id}"><rect x="{ax_x:.1f}" y="{ax_y:.1f}" width="{ax_w:.1f}" height="{ax_h:.1f}" /></clipPath></defs>')
    parts.append(f'  <g clip-path="url(#{clip_id})">')
    if thresholds:
        parts.extend(render_thresholds_svg_fills(thresholds, to_svg_x, to_svg_y))

    if orient == "v":
        by_s = to_svg_y(baseline)
        parts.append(f'    <line x1="{ax_x:.1f}" y1="{by_s:.1f}" x2="{ax_x + ax_w:.1f}" y2="{by_s:.1f}" stroke="{ink_hex}" stroke-opacity="0.62" stroke-width="1.8" />')
    else:
        bx_s = to_svg_x(baseline)
        parts.append(f'    <line x1="{bx_s:.1f}" y1="{ax_y:.1f}" x2="{bx_s:.1f}" y2="{ax_y + ax_h:.1f}" stroke="{ink_hex}" stroke-opacity="0.62" stroke-width="1.8" />')

    show_vals = bool(cell.get("show_values", False))
    unit_s = str(cell.get("unit", ""))
    prec_opt = cell.get("precision")
    n_cats = len(cats) if cats is not None else 0

    for s_idx, sr in enumerate(series_list):
        xs = sr.get("x") or []
        ys = sr.get("y") or []
        sizes = sr.get("sizes") or []
        cols = sr.get("colors") or []
        marks = sr.get("markers") or []
        ls = str(sr.get("linestyle", "solid"))
        lw = float(sr.get("linewidth", 2.0))
        dash_attr = _svg_dash_attr(ls, lw)
        alpha_v = float(sr.get("alpha", 0.92))
        fallback_col = (
            str(cs["reverse_ink"])
            if (is_rev and s_idx == 0 and not sr.get("color"))
            else pick_series_color(sr.get("color"), s_idx, str(cs["accent"]))
        )

        for i, yv_raw in enumerate(ys):
            yv = float(yv_raw)
            xv = float(xs[i]) if i < len(xs) else float(i)
            c_hex = html.escape(str(cols[i]) if (i < len(cols) and cols[i]) else fallback_col)
            if orient == "v":
                px = to_svg_x(xv)
                x1s, y1s, x2s, y2s = px, to_svg_y(baseline), px, to_svg_y(yv)
            else:
                pos_y = float(n_cats - 1 - int(round(xv))) if cats is not None else xv
                py = to_svg_y(pos_y)
                x1s, y1s, x2s, y2s = to_svg_x(baseline), py, to_svg_x(yv), py
            parts.append(
                f'    <line x1="{x1s:.2f}" y1="{y1s:.2f}" x2="{x2s:.2f}" y2="{y2s:.2f}" '
                f'stroke="{c_hex}" stroke-opacity="{alpha_v * 0.90:.2f}" stroke-width="{lw:.2f}" stroke-linecap="round"{dash_attr} />'
            )

        for i, yv_raw in enumerate(ys):
            yv = float(yv_raw)
            xv = float(xs[i]) if i < len(xs) else float(i)
            raw_col = str(cols[i]) if (i < len(cols) and cols[i]) else fallback_col
            c_hex = html.escape(raw_col)
            rad = float(sizes[i] if i < len(sizes) else 7.0) * r_scale
            mk = str(marks[i]) if i < len(marks) else str(sr.get("marker", "circle"))
            if orient == "v":
                cx_s, cy_s = to_svg_x(xv), to_svg_y(yv)
            else:
                pos_y = float(n_cats - 1 - int(round(xv))) if cats is not None else xv
                cx_s, cy_s = to_svg_x(yv), to_svg_y(pos_y)

            if mk.startswith("icon_") and mk in icons_map:
                parts.append("    " + render_icon_svg_markup(icons_map[mk], cx_s, cy_s, rad, raw_col, alpha_v, ignore_anchor=True))
            else:
                mpoly = _marker_polygon(cx_s, cy_s, rad, mk)
                if mpoly is None:
                    parts.append(f'    <circle cx="{cx_s:.2f}" cy="{cy_s:.2f}" r="{rad:.2f}" fill="{c_hex}" fill-opacity="{alpha_v:.2f}" stroke="#090d16" stroke-opacity="0.55" stroke-width="1.1" />')
                else:
                    pts_str = " ".join(f"{px:.2f},{py:.2f}" for px, py in mpoly)
                    parts.append(f'    <polygon points="{pts_str}" fill="{c_hex}" fill-opacity="{alpha_v:.2f}" stroke="#090d16" stroke-opacity="0.55" stroke-width="1.1" />')

            if show_vals:
                v_str = format_number_value(yv, prec_opt) + unit_s
                if orient == "v":
                    dir_y = -1.0 if yv >= baseline else 1.0
                    vy = max(ax_y + 7.0, min(ax_y + ax_h - 7.0, cy_s + dir_y * (rad + 9.0)))
                    parts.append(f'    <text x="{cx_s:.1f}" y="{vy:.1f}" text-anchor="middle" dominant-baseline="middle" fill="{txt_hex}" font-family="{cell_font}" font-size="{10.5 * fscale:.1f}" font-weight="700">{html.escape(v_str)}</text>')
                else:
                    dir_x = 1.0 if yv >= baseline else -1.0
                    vx = cx_s + dir_x * (rad + 5.0)
                    anc = "start" if dir_x > 0 else "end"
                    parts.append(f'    <text x="{vx:.1f}" y="{cy_s:.1f}" text-anchor="{anc}" dominant-baseline="middle" fill="{txt_hex}" font-family="{cell_font}" font-size="{10.5 * fscale:.1f}" font-weight="700">{html.escape(v_str)}</text>')

    if thresholds:
        parts.extend(render_thresholds_svg_overlays(thresholds, to_svg_x, to_svg_y, ax_x, ax_y, ax_w, ax_h, cell_font, fscale))
    parts.append("  </g>")

    if leg_rows:
        base_leg_y = (ry + top_leg_y0) if eff_leg == "top" else (ax_y + ax_h + axes_bot_h)
        sw_r = 5.0 * fscale
        it_gap = 16.0 * fscale
        for r_i, row_items in enumerate(leg_rows):
            leg_cy = base_leg_y + (r_i + 0.5) * leg_row_h
            cur_x = rx + pad_x
            for s_lbl, s_col_raw, mk, item_w in row_items:
                if mk.startswith("icon_") and mk in icons_map:
                    parts.append("  " + render_icon_svg_markup(icons_map[mk], cur_x + 6.0 * fscale, leg_cy, sw_r, s_col_raw, 1.0, ignore_anchor=True))
                else:
                    parts.append(f'  <circle cx="{cur_x + 1 + sw_r:.1f}" cy="{leg_cy:.1f}" r="{sw_r:.1f}" fill="{html.escape(s_col_raw)}" />')
                parts.append(f'  <text x="{cur_x + 16.0 * fscale:.1f}" y="{leg_cy:.1f}" dominant-baseline="middle" fill="{txt_hex}" fill-opacity="{min(1.0, txt_op * 0.92):.2f}" font-family="{cell_font}" font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(s_lbl)}</text>')
                cur_x += item_w + it_gap

    return parts


def _marker_tui_glyph(mk: str, icons_map: Mapping[str, Any]) -> str:
    if mk.startswith("icon_") and mk in icons_map:
        raw_sym = str(icons_map[mk].get("symbol", "◈")).strip()
        for ch_s in raw_sym:
            if char_display_width(ch_s) == 1:
                return ch_s
        return "◈"
    return TUI_MARKER_GLYPHS.get(mk, "●")


def _render_stem_tui(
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
    baseline = float(cell.get("baseline", 0.0))
    raw_cats = cell.get("categories")
    cats = [str(c) for c in raw_cats] if raw_cats is not None else None
    series_list = cell.get("series", [])
    icons_map: Mapping[str, Any] = cell.get("icons") or {}
    unit_s = str(cell.get("unit", ""))
    prec_opt = cell.get("precision")

    if not series_list:
        return [" " * inner_w for _ in range(interior_h)]

    x_min, x_max, y_min, y_max = compute_stem_axis_bounds(cell)

    if orient == "h":
        sr0 = series_list[0]
        ys = sr0.get("y") or []
        xs = sr0.get("x") or []
        cols = sr0.get("colors") or []
        marks = sr0.get("markers") or []
        ls = str(sr0.get("linestyle", "solid"))
        stem_ch = "─" if ls == "solid" else "┈"
        row_labels = cats if cats is not None else [format_tick_number(float(x)) for x in xs]
        cat_col_w = min(max((terminal_display_width(c) for c in row_labels), default=4) + 1, max(5, inner_w // 3))
        fallback_col = pick_series_color(sr0.get("color"), 0, primary_accent)

        rows_out: list[str] = []
        for i, lbl_r in enumerate(row_labels[:interior_h]):
            yv = float(ys[i]) if i < len(ys) else baseline
            c_hex = str(cols[i]) if (i < len(cols) and cols[i]) else fallback_col
            mk = str(marks[i]) if i < len(marks) else str(sr0.get("marker", "circle"))
            head_g = _marker_tui_glyph(mk, icons_map)
            val_txt = f" {format_number_value(yv, prec_opt)}{unit_s}"
            bar_avail = max(5, inner_w - cat_col_w - 1 - terminal_display_width(val_txt))

            def _to_c(v: float) -> int:
                return max(0, min(bar_avail - 1, int(round(((v - x_min) / (x_max - x_min or 1.0)) * (bar_avail - 1)))))

            b_col = _to_c(baseline)
            t_col = _to_c(yv)
            row_cells: list[tuple[str, str | None]] = [(" ", None) for _ in range(bar_avail)]
            row_cells[b_col] = ("│", "#64748b")
            lo_c, hi_c = min(b_col, t_col), max(b_col, t_col)
            for cc in range(lo_c, hi_c + 1):
                row_cells[cc] = ("┼" if cc == b_col else stem_ch, c_hex)
            row_cells[t_col] = (head_g, c_hex)

            cat_fit = ""
            used_cw = 0
            for ch_c in lbl_r:
                w_c = char_display_width(ch_c)
                if used_cw + w_c > cat_col_w - 1:
                    break
                cat_fit += ch_c
                used_cw += w_c
            cat_padded = (" " * max(0, cat_col_w - 1 - used_cw)) + cat_fit + " "

            seg_s: list[str] = []
            last_c: str | None = None
            for ch_g, ch_col in row_cells:
                if ch_col is None:
                    if last_c is not None and ansi:
                        seg_s.append(bg_seq)
                        last_c = None
                    seg_s.append(" ")
                else:
                    if ansi and ch_col != last_c:
                        seg_s.append(_ansi_fg(ch_col, True, bold=(ch_g == head_g)))
                        last_c = ch_col
                    seg_s.append(ch_g)
            if last_c is not None and ansi:
                seg_s.append(bg_seq)

            line_s = f"{c_lbl}{cat_padded}{c_border}│{bg_seq}{''.join(seg_s)}{c_lbl}{val_txt}"
            rem_total = max(0, inner_w - terminal_display_width(line_s))
            rows_out.append(line_s + (" " * rem_total))

        while len(rows_out) < interior_h:
            rows_out.append(" " * inner_w)
        return rows_out[:interior_h]

    # Vertical stem plot (`orientation == "v"`)
    y_lbl_top = format_tick_number(y_max)
    y_lbl_bot = format_tick_number(y_min)
    y_col_w = min(max(len(y_lbl_top), len(y_lbl_bot)) + 2, max(6, inner_w // 4))
    canvas_w = max(4, inner_w - y_col_w - 1)
    right_pad = max(0, inner_w - y_col_w - canvas_w)
    canvas_h = max(3, interior_h - 2)

    grid_ch: list[list[tuple[str, str | None]]] = [
        [(" ", None) for _ in range(canvas_w)] for _ in range(canvas_h)
    ]

    def _to_ry(yv: float) -> int:
        u = (yv - y_min) / (y_max - y_min or 1.0)
        return max(0, min(canvas_h - 1, canvas_h - 1 - int(round(u * (canvas_h - 1)))))

    def _to_cx(xv: float) -> int:
        u = (xv - x_min) / (x_max - x_min or 1.0)
        return max(0, min(canvas_w - 1, int(round(u * (canvas_w - 1)))))

    base_ry = _to_ry(baseline)
    for cc in range(canvas_w):
        grid_ch[base_ry][cc] = ("─", "#64748b")

    for s_idx, sr in enumerate(series_list):
        xs = sr.get("x") or []
        ys = sr.get("y") or []
        cols = sr.get("colors") or []
        marks = sr.get("markers") or []
        ls = str(sr.get("linestyle", "solid"))
        stem_v_ch = "│" if ls == "solid" else "┆"
        fallback_col = pick_series_color(sr.get("color"), s_idx, primary_accent)

        for i, yv_raw in enumerate(ys):
            yv = float(yv_raw)
            xv = float(xs[i]) if i < len(xs) else float(i)
            c_hex = str(cols[i]) if (i < len(cols) and cols[i]) else fallback_col
            mk = str(marks[i]) if i < len(marks) else str(sr.get("marker", "circle"))
            cx_i = _to_cx(xv)
            ry_i = _to_ry(yv)
            r0, r1 = min(base_ry, ry_i), max(base_ry, ry_i)
            for rr in range(r0, r1 + 1):
                grid_ch[rr][cx_i] = ("┼" if rr == base_ry else stem_v_ch, c_hex)
            grid_ch[ry_i][cx_i] = (_marker_tui_glyph(mk, icons_map), c_hex)

    rows_out = []
    for r_idx in range(canvas_h):
        parts_r: list[str] = []
        last_c = None
        for c_idx in range(canvas_w):
            ch_g, col_h = grid_ch[r_idx][c_idx]
            if col_h is None:
                if last_c is not None and ansi:
                    parts_r.append(bg_seq)
                    last_c = None
                parts_r.append(" ")
            else:
                if ansi and col_h != last_c:
                    parts_r.append(_ansi_fg(col_h, True, bold=True))
                    last_c = col_h
                parts_r.append(ch_g)
        if last_c is not None and ansi:
            parts_r.append(bg_seq)

        if r_idx == 0:
            y_txt, sp = y_lbl_top[: y_col_w - 1].rjust(y_col_w - 1), "┤"
        elif r_idx == canvas_h - 1:
            y_txt, sp = y_lbl_bot[: y_col_w - 1].rjust(y_col_w - 1), "┤"
        else:
            y_txt, sp = " " * (y_col_w - 1), "│"
        rows_out.append(f"{c_lbl}{y_txt}{c_border}{sp}{bg_seq}{''.join(parts_r)}{' ' * right_pad}")

    rows_out.append(f"{' ' * (y_col_w - 1)}{c_border}└{'─' * canvas_w}{' ' * right_pad}")
    if cats is not None:
        cat_row = [" "] * canvas_w
        slot_w = canvas_w / max(1, len(cats))
        for c_i, cat_name in enumerate(cats):
            cx_i = _to_cx(float(c_i))
            lbl_trim = "".join(ch_c for ch_c in cat_name if char_display_width(ch_c) == 1)[: max(1, int(slot_w) - 1)]
            sx = max(0, min(canvas_w - len(lbl_trim), cx_i - len(lbl_trim) // 2))
            for k_ch, ch_c in enumerate(lbl_trim):
                if sx + k_ch < canvas_w:
                    cat_row[sx + k_ch] = ch_c
        rows_out.append(f"{' ' * y_col_w}{c_lbl}{''.join(cat_row)}{' ' * right_pad}")
    else:
        xl = format_tick_number(x_min)
        xr = format_tick_number(x_max)
        mid_sp = max(1, canvas_w - len(xl) - len(xr))
        x_row = (xl + (" " * mid_sp) + xr)[:canvas_w]
        rows_out.append(f"{' ' * y_col_w}{c_lbl}{x_row.ljust(canvas_w)}{' ' * right_pad}")

    while len(rows_out) < interior_h:
        rows_out.append(" " * inner_w)
    return rows_out[:interior_h]


register_chart_renderers(
    "stem",
    pillow=_render_stem_pillow,
    svg=_render_stem_svg,
    tui=_render_stem_tui,
)
