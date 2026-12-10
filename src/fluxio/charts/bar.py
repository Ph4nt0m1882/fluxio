"""Level-3 unified `Bar` chart (`Visual` -> `Axis2D` -> `Bar`) supporting vertical (`orientation='v'`)
and horizontal (`orientation='h'` / `fx.barh`) bars, `grouped` / `stacked` / `percent` multi-series modes,
custom `fx.Icon` logos at bar tips, `show_values`, post-creation mutation, and `Axis2D` thresholds."""

from __future__ import annotations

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
from ..morph import MorphItem, MorphTimeline, resolve_switch_state
from ..theme import MONOSPACE_STACK, hex_to_rgb, resolve_cell_style
from ..threshold import (
    render_thresholds_pillow_fills,
    render_thresholds_pillow_overlays,
    render_thresholds_svg_fills,
    render_thresholds_svg_overlays,
)
from .base import register_chart_renderers, sanitize_link_url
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
from .plot import _draw_dashed_polyline_pillow, _truncate_text_pillow
from .scatter import _expand_colors, _is_scalar_number, _to_float_list

VALID_BAR_ORIENTATIONS: dict[str, str] = {
    "v": "v",
    "vert": "v",
    "vertical": "v",
    "h": "h",
    "horiz": "h",
    "horizontal": "h",
}

VALID_BAR_MODES: dict[str, str] = {
    "grouped": "grouped",
    "group": "grouped",
    "stacked": "stacked",
    "stack": "stacked",
    "percent": "percent",
    "100%": "percent",
    "waterfall": "waterfall",
    "bridge": "waterfall",
    "cascade": "waterfall",
}

VALID_BAR_SORTS: dict[str, str | None] = {
    "none": None,
    "": None,
    "desc": "desc",
    "descending": "desc",
    "reverse": "desc",
    "asc": "asc",
    "ascending": "asc",
}

_H_BLOCKS = (" ", "▏", "▎", "▍", "▌", "▋", "▊", "▉", "█")
_V_BLOCKS = (" ", "▁", "▂", "▃", "▄", "▅", "▆", "▇", "█")


def normalize_bar_orientation(raw: str | None) -> str:
    if raw is None:
        return "v"
    key = str(raw).strip().lower()
    if key in VALID_BAR_ORIENTATIONS:
        return VALID_BAR_ORIENTATIONS[key]
    raise ValueError(
        f"Invalid bar orientation {raw!r}. Expected 'v' ('vertical') or 'h' ('horizontal')."
    )


def normalize_bar_mode(raw: str | None) -> str:
    if raw is None:
        return "grouped"
    key = str(raw).strip().lower()
    if key in VALID_BAR_MODES:
        return VALID_BAR_MODES[key]
    raise ValueError(
        f"Invalid bar mode {raw!r}. Expected 'grouped', 'stacked', 'percent', or 'waterfall'."
    )


def normalize_bar_sort(raw: str | bool | None) -> str | None:
    if raw is None or raw is False:
        return None
    if raw is True:
        return "desc"
    key = str(raw).strip().lower()
    if key in VALID_BAR_SORTS:
        return VALID_BAR_SORTS[key]
    raise ValueError(
        f"Invalid bar sort {raw!r}. Expected None, 'desc', or 'asc'."
    )


def normalize_bar_track(raw: bool | int | float | None) -> bool | float | None:
    if raw is None or raw is False:
        return None
    if raw is True:
        return True
    if _is_scalar_number(raw):
        return float(raw)
    raise ValueError(f"Invalid bar track {raw!r}. Expected None, False, True, or a numeric ceiling.")


def _mix_hex(c1: str, c2: str, t: float) -> str:
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    u = max(0.0, min(1.0, float(t)))
    r = int(round(r1 + (r2 - r1) * u))
    g = int(round(g1 + (g2 - g1) * u))
    b = int(round(b1 + (b2 - b1) * u))
    return f"#{r:02x}{g:02x}{b:02x}"


def _normalize_bar_icon(
    ic: Icon | str | None,
    icons_out: dict[str, Icon] | None = None,
) -> str | None:
    if ic is None:
        return None
    if isinstance(ic, Icon):
        if icons_out is not None:
            icons_out[ic.id] = ic
        return ic.id
    s = str(ic).strip()
    if s.startswith("icon_"):
        return s
    raise TypeError(f"Expected an fx.Icon instance or None for bar `icon`, got {ic!r}.")


def _expand_bar_icons(
    raw_ic: Any,
    n: int,
    default_ic: str | None,
    icons_out: dict[str, Icon] | None = None,
) -> list[str | None]:
    if n <= 0:
        return []
    if raw_ic is None:
        return [default_ic] * n
    if isinstance(raw_ic, (Icon, str)):
        norm = _normalize_bar_icon(raw_ic, icons_out)
        return [norm] * n
    seq = list(raw_ic)
    if not seq:
        return [default_ic] * n
    return [_normalize_bar_icon(seq[i % len(seq)], icons_out) for i in range(n)]


def _parse_val_and_total(v: Any) -> tuple[float, bool]:
    if v is None:
        return (0.0, True)
    if isinstance(v, str) and v.strip().lower() in ("total", "sum", "="):
        return (0.0, True)
    return (float(v), False)


def _unpack_cats_and_vals(
    x_or_vals: Any,
    vals_opt: Any = None,
) -> tuple[list[str], list[float], list[bool]]:
    if isinstance(x_or_vals, Mapping):
        cats = [str(k) for k in x_or_vals.keys()]
        parsed = [_parse_val_and_total(v) for v in x_or_vals.values()]
        return (cats, [p[0] for p in parsed], [p[1] for p in parsed])
    if vals_opt is not None:
        raw_cats = x_or_vals.tolist() if hasattr(x_or_vals, "tolist") else list(x_or_vals)
        cats = [str(c) for c in raw_cats]
        raw_vals = vals_opt.tolist() if hasattr(vals_opt, "tolist") else list(vals_opt)
        parsed = [_parse_val_and_total(v) for v in raw_vals]
        if len(cats) != len(parsed):
            raise ValueError(
                f"Bar categories and values must have identical lengths (got {len(cats)} vs {len(parsed)})."
            )
        return (cats, [p[0] for p in parsed], [p[1] for p in parsed])
    raw_seq = x_or_vals.tolist() if hasattr(x_or_vals, "tolist") else list(x_or_vals)
    parsed = [_parse_val_and_total(v) for v in raw_seq]
    cats = [str(i) for i in range(len(parsed))]
    return (cats, [p[0] for p in parsed], [p[1] for p in parsed])


def _expand_bases(raw_base: Any, n: int) -> list[float]:
    if n <= 0:
        return []
    if raw_base is None:
        return [0.0] * n
    if _is_scalar_number(raw_base):
        return [float(raw_base)] * n
    seq = _to_float_list(raw_base)
    if not seq:
        return [0.0] * n
    return [float(seq[i % len(seq)]) for i in range(n)]


def _expand_bar_links(links_raw: Any, cats: list[str]) -> list[str | None]:
    n = len(cats)
    if links_raw is None:
        return [None] * n
    if isinstance(links_raw, Mapping):
        return [sanitize_link_url(links_raw.get(c)) for c in cats]
    if isinstance(links_raw, str):
        u = sanitize_link_url(links_raw)
        return [u] * n
    seq = list(links_raw)
    return [sanitize_link_url(seq[i]) if i < len(seq) else None for i in range(n)]


@dataclass
class _BarSeries:
    """Internal representation of one static or dynamic bar series inside `Bar`."""

    cats_or_source: Any = None
    vals_opt: Any = None
    base_raw: Any = None
    color_raw: Any = None
    icon_raw: Any = None
    links_raw: Any = None
    cmap: str = "viridis"
    alpha: float = 0.92
    label: str = ""

    _static_cats: list[str] = field(default_factory=list, init=False, repr=False)
    _static_vals: list[float] = field(default_factory=list, init=False, repr=False)
    _static_bases: list[float] = field(default_factory=list, init=False, repr=False)
    _static_totals: list[bool] = field(default_factory=list, init=False, repr=False)
    _static_colors: list[str | None] = field(default_factory=list, init=False, repr=False)
    _static_icons: list[str | None] = field(default_factory=list, init=False, repr=False)
    _static_links: list[str | None] = field(default_factory=list, init=False, repr=False)
    _static_uids: list[str] = field(default_factory=list, init=False, repr=False)
    _uniform_color: str | None = field(default=None, init=False, repr=False)
    _default_icon: str | None = field(default=None, init=False, repr=False)
    _icons: dict[str, Icon] = field(default_factory=dict, init=False, repr=False)
    _morph: MorphTimeline = field(default_factory=MorphTimeline, init=False, repr=False)

    _is_callable: bool = field(default=False, init=False, repr=False)
    _is_iterator: bool = field(default=False, init=False, repr=False)
    _iter_items: list[Any] = field(default_factory=list, init=False, repr=False)
    _iter_exhausted: bool = field(default=False, init=False, repr=False)
    _step_cursor: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        self.alpha = max(0.05, min(1.0, float(self.alpha)))
        if isinstance(self.icon_raw, (Icon, str)):
            self._default_icon = _normalize_bar_icon(self.icon_raw, self._icons)
        elif self.icon_raw is not None:
            normed = [_normalize_bar_icon(ic, self._icons) for ic in self.icon_raw]
            self._default_icon = next((x for x in normed if x is not None), None)

        if self.cats_or_source is None and self.vals_opt is None:
            self._uniform_color = self.color_raw if isinstance(self.color_raw, str) else None
            return

        if self.vals_opt is not None or isinstance(self.cats_or_source, Mapping):
            cats, vals, tots = _unpack_cats_and_vals(self.cats_or_source, self.vals_opt)
            self._init_static(cats, vals, tots, self.base_raw, self.color_raw, self.icon_raw)
        elif callable(self.cats_or_source):
            self._is_callable = True
            if isinstance(self.color_raw, str):
                self._uniform_color = self.color_raw
        elif isinstance(self.cats_or_source, Iterator):
            self._is_iterator = True
            if isinstance(self.color_raw, str):
                self._uniform_color = self.color_raw
        elif isinstance(self.cats_or_source, Iterable):
            cats, vals, tots = _unpack_cats_and_vals(self.cats_or_source, None)
            self._init_static(cats, vals, tots, self.base_raw, self.color_raw, self.icon_raw)
        else:
            raise TypeError(
                "Bar expects (categories, values), a values sequence, a dict, a callable f(t), or a generator."
            )

    def _init_static(
        self,
        cats: list[str],
        vals: list[float],
        tots: list[bool],
        b_val: Any,
        c_val: Any,
        ic_val: Any,
    ) -> None:
        n = len(vals)
        self._static_cats = cats
        self._static_vals = vals
        self._static_totals = tots
        self._static_bases = _expand_bases(b_val, n)
        u_col, pt_cols = _expand_colors(c_val, n, self.cmap)
        self._uniform_color = u_col
        self._static_colors = pt_cols
        self._static_icons = _expand_bar_icons(ic_val, n, self._default_icon, self._icons)
        self._static_links = _expand_bar_links(self.links_raw, cats)
        self._static_uids = [f"b_{i}_{cats[i]}" for i in range(n)]
        self._morph.clear()

    @property
    def is_dynamic(self) -> bool:
        return self._is_callable or self._is_iterator or self._morph.active

    @property
    def morph_duration(self) -> float:
        return self._morph.recommended_duration()

    def get_morph_items(self) -> list[MorphItem]:
        if self._is_callable or self._is_iterator:
            ev = self.evaluate_bars(0.0, step_index=0)
            n_ev = len(ev["values"])
            return [
                MorphItem(
                    uid=f"b_{i}_{ev['categories'][i]}",
                    label=ev["categories"][i],
                    value=float(ev["values"][i]),
                    color=ev["colors"][i] or self._uniform_color,
                    icon=ev["icons"][i],
                    base=float(ev["bases"][i]),
                    total=bool(ev["totals"][i]),
                )
                for i in range(n_ev)
            ]
        n = len(self._static_vals)
        return [
            MorphItem(
                uid=self._static_uids[i] if i < len(self._static_uids) else f"b_{i}_{self._static_cats[i]}",
                label=self._static_cats[i],
                value=float(self._static_vals[i]),
                color=self._static_colors[i] or self._uniform_color,
                icon=self._static_icons[i],
                base=float(self._static_bases[i]),
                total=bool(self._static_totals[i]),
            )
            for i in range(n)
        ]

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
        self._morph.record(cur, nxt, step_duration=step_duration)
        self._static_uids = [it.uid for it in nxt]
        self._static_cats = [it.label for it in nxt]
        self._static_vals = [float(it.value) for it in nxt]
        self._static_bases = [float(it.base) for it in nxt]
        self._static_totals = [bool(it.total) for it in nxt]
        self._static_colors = [it.color for it in nxt]
        self._static_icons = [it.icon for it in nxt]

    def reset_cursor(self) -> None:
        self._step_cursor = 0

    def add_bars(
        self,
        cat_or_cats: Any,
        val_or_vals: Any,
        *,
        base: Any = None,
        color: Any = None,
        icon: Any = None,
    ) -> None:
        if self.is_dynamic:
            raise RuntimeError("Cannot call add_bars() on a dynamic callable/generator series.")
        if isinstance(cat_or_cats, (str, int, float)) and (
            val_or_vals is None or _is_scalar_number(val_or_vals) or (isinstance(val_or_vals, str) and val_or_vals.strip().lower() in ("total", "sum", "="))
        ):
            pv, pt = _parse_val_and_total(val_or_vals)
            nc = [str(cat_or_cats)]
            nv = [pv]
            nt = [pt]
        else:
            nc, nv, nt = _unpack_cats_and_vals(cat_or_cats, val_or_vals)
        k = len(nv)
        if k == 0:
            return
        self._static_cats.extend(nc)
        self._static_vals.extend(nv)
        self._static_totals.extend(nt)
        self._static_bases.extend(_expand_bases(base, k))
        _, pt_cols = _expand_colors(
            color if color is not None else self._uniform_color, k, self.cmap
        )
        self._static_colors.extend(pt_cols)
        self._static_icons.extend(_expand_bar_icons(icon, k, self._default_icon, self._icons))
        base_uid = len(self._static_uids)
        self._static_uids.extend(f"b_{base_uid + i}_{nc[i]}" for i in range(k))

    def set_bar(
        self,
        index_or_cat: int | str,
        value: float | None = None,
        *,
        base: float | None = None,
        color: str | None = None,
        icon: Icon | str | None = None,
        category: str | None = None,
    ) -> None:
        if self.is_dynamic:
            raise RuntimeError("Cannot call set_bar() on a dynamic callable/generator series.")
        n = len(self._static_vals)
        if isinstance(index_or_cat, int) and not isinstance(index_or_cat, bool):
            idx = index_or_cat if index_or_cat >= 0 else n + index_or_cat
            if idx < 0 or idx >= n:
                raise IndexError(f"Bar index {index_or_cat} out of range for series of length {n}.")
        else:
            target = str(index_or_cat)
            if target not in self._static_cats:
                raise KeyError(f"Category {target!r} not found in Bar series {self._static_cats!r}.")
            idx = self._static_cats.index(target)

        if value is not None:
            self._static_vals[idx] = float(value)
            self._static_totals[idx] = False
        if base is not None:
            self._static_bases[idx] = float(base)
        if color is not None:
            self._static_colors[idx] = str(color)
        if icon is not None:
            self._static_icons[idx] = _normalize_bar_icon(icon, self._icons)
        if category is not None:
            self._static_cats[idx] = str(category)

    def set_data(
        self,
        cats_or_vals: Any,
        vals_opt: Any = None,
        *,
        base: Any = None,
        color: Any = None,
        icon: Any = None,
    ) -> None:
        if self.is_dynamic:
            raise RuntimeError("Cannot call set_data() on a dynamic callable/generator series.")
        cats, vals, tots = _unpack_cats_and_vals(cats_or_vals, vals_opt)
        self._init_static(
            cats,
            vals,
            tots,
            base if base is not None else self.base_raw,
            color if color is not None else self.color_raw,
            icon if icon is not None else self.icon_raw,
        )

    @staticmethod
    def _unpack_dynamic_bar(raw: Any) -> tuple[list[str], list[float], list[bool]]:
        if isinstance(raw, Mapping):
            cats = [str(k) for k in raw.keys()]
            parsed = [_parse_val_and_total(v) for v in raw.values()]
            return (cats, [p[0] for p in parsed], [p[1] for p in parsed])
        if isinstance(raw, tuple) and len(raw) == 2:
            a, b = raw
            if isinstance(a, Iterable) and not isinstance(a, (str, bytes)) and isinstance(b, Iterable):
                a_list = list(a)
                parsed = [_parse_val_and_total(v) for v in b]
                if len(a_list) == len(parsed):
                    return ([str(c) for c in a_list], [p[0] for p in parsed], [p[1] for p in parsed])
        parsed = [_parse_val_and_total(v) for v in raw]
        return ([str(i) for i in range(len(parsed))], [p[0] for p in parsed], [p[1] for p in parsed])

    def _pull_iter_up_to(self, index: int) -> None:
        assert isinstance(self.cats_or_source, Iterator)
        while len(self._iter_items) <= index and not self._iter_exhausted:
            try:
                self._iter_items.append(next(self.cats_or_source))
            except StopIteration:
                self._iter_exhausted = True
                break

    def evaluate_bars(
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
                    "categories": [it.label for it in items_t],
                    "values": [float(it.value) for it in items_t],
                    "bases": [float(it.base) for it in items_t],
                    "totals": [bool(it.total) for it in items_t],
                    "colors": [it.color for it in items_t],
                    "icons": [it.icon for it in items_t],
                    "slots": slots_t,
                    "uids": [it.uid for it in items_t],
                }
            return {
                "categories": list(self._static_cats),
                "values": list(self._static_vals),
                "bases": list(self._static_bases),
                "totals": list(self._static_totals),
                "colors": list(self._static_colors),
                "icons": list(self._static_icons),
                "links": list(self._static_links),
                "slots": [float(i) for i in range(len(self._static_vals))] if self._morph.active else None,
                "uids": list(self._static_uids),
            }

        if self._is_callable:
            fn = self.cats_or_source
            assert callable(fn)
            cats, vals, tots = self._unpack_dynamic_bar(fn(float(t)))
        else:
            idx = self._step_cursor if step_index is None else max(0, int(step_index))
            if step_index is None:
                self._step_cursor += 1
            self._pull_iter_up_to(idx)
            if not self._iter_items:
                cats, vals, tots = [], [], []
            else:
                upto = min(idx, len(self._iter_items) - 1)
                cats, vals, tots = self._unpack_dynamic_bar(self._iter_items[upto])

        n = len(vals)
        _, cols = _expand_colors(self.color_raw, n, self.cmap)
        return {
            "categories": cats,
            "values": vals,
            "bases": _expand_bases(self.base_raw, n),
            "totals": tots,
            "colors": cols,
            "icons": _expand_bar_icons(self.icon_raw, n, self._default_icon, self._icons),
            "links": _expand_bar_links(self.links_raw, cats),
        }


class Bar(Axis2D):
    """Unified 2D vertical & horizontal bar chart (`Visual` -> `Axis2D` -> `Bar`) supporting `grouped`,
    `stacked`, `percent`, and `waterfall` modes, `sort` ('desc'/'asc' + live Bar Chart Race), `base` floating bars,
    `track` background rails, `gradient` fills, custom `fx.Icon` logos at bar tips, and `fx.Threshold`."""

    kind = "bar"

    def __init__(
        self,
        cats_or_vals: Any = None,
        values: Any = None,
        *,
        orientation: str = "v",
        mode: str = "grouped",
        base: Any = None,
        sort: str | bool | None = None,
        track: bool | float | None = None,
        gradient: bool = False,
        width: float = 0.72,
        bar_radius: float = 6.0,
        color: Any = None,
        cmap: str = "viridis",
        icon: Any = None,
        links: Any = None,
        show_values: bool = False,
        unit: str = "",
        precision: int | None = None,
        alpha: float = 0.92,
        label: str = "",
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
        self.mode = normalize_bar_mode(mode)
        self.sort = normalize_bar_sort(sort)
        self.track = normalize_bar_track(track)
        self.gradient = bool(gradient)
        self.bar_width = max(0.10, min(0.96, float(width)))
        self.bar_radius = max(0.0, float(bar_radius))
        self.show_values = bool(show_values)
        self.unit = str(unit)
        self.precision = precision
        self._series: list[_BarSeries] = []
        self._mutation_version: int = 0
        self._source_table_id: str | None = None
        self._source_x_col: str | None = None
        self._source_y_col: str | None = None

        if cats_or_vals is not None or values is not None:
            self.bar(
                cats_or_vals,
                values,
                base=base,
                color=color,
                cmap=cmap,
                icon=icon,
                links=links,
                alpha=alpha,
                label=label,
            )

    def bar(
        self,
        cats_or_vals: Any,
        values: Any = None,
        *,
        orientation: str | None = None,
        mode: str | None = None,
        base: Any = None,
        sort: str | bool | None = None,
        track: bool | float | None = None,
        gradient: bool | None = None,
        width: float | None = None,
        bar_radius: float | None = None,
        color: Any = None,
        cmap: str = "viridis",
        icon: Any = None,
        links: Any = None,
        show_values: bool | None = None,
        unit: str | None = None,
        precision: int | None = None,
        alpha: float = 0.92,
        label: str = "",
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
    ) -> Bar:
        """Superpose an additional bar series (`grouped`, `stacked`, `percent`, or `waterfall`) onto this `Bar`."""
        if orientation is not None:
            self.orientation = normalize_bar_orientation(orientation)
        if mode is not None:
            self.mode = normalize_bar_mode(mode)
        if sort is not None:
            self.sort = normalize_bar_sort(sort)
        if track is not None:
            self.track = normalize_bar_track(track)
        if gradient is not None:
            self.gradient = bool(gradient)
        if width is not None:
            self.bar_width = max(0.10, min(0.96, float(width)))
        if bar_radius is not None:
            self.bar_radius = max(0.0, float(bar_radius))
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

        from .table import TableColumnRef

        if isinstance(cats_or_vals, TableColumnRef) or isinstance(values, TableColumnRef):
            if isinstance(cats_or_vals, TableColumnRef) and isinstance(values, TableColumnRef):
                self._source_table_id = str(cats_or_vals.table.id)
                self._source_x_col = cats_or_vals.column
                self._source_y_col = values.column
                cats_or_vals = [str(v) for v in cats_or_vals.values()]
                values = values.values()
            elif isinstance(cats_or_vals, TableColumnRef) and values is None:
                self._source_table_id = str(cats_or_vals.table.id)
                self._source_x_col = None
                self._source_y_col = cats_or_vals.column
                values = cats_or_vals.values()
                cats_or_vals = [f"#{i + 1}" for i in range(len(values))]
            elif isinstance(values, TableColumnRef):
                self._source_table_id = str(values.table.id)
                self._source_y_col = values.column
                values = values.values()
            elif isinstance(cats_or_vals, TableColumnRef):
                self._source_table_id = str(cats_or_vals.table.id)
                self._source_x_col = cats_or_vals.column
                cats_or_vals = [str(v) for v in cats_or_vals.values()]

        self._series.append(
            _BarSeries(
                cats_or_source=cats_or_vals,
                vals_opt=values,
                base_raw=base,
                color_raw=color,
                icon_raw=icon,
                links_raw=links,
                cmap=cmap,
                alpha=alpha,
                label=label,
            )
        )
        self._mutation_version += 1
        return self

    def barh(
        self,
        cats_or_vals: Any,
        values: Any = None,
        **kwargs: Any,
    ) -> Bar:
        """Convenience alias for `self.bar(..., orientation='h')`."""
        kwargs.setdefault("orientation", "h")
        return self.bar(cats_or_vals, values, **kwargs)

    def add_bars(
        self,
        categories: Any,
        values: Any,
        *,
        base: Any = None,
        color: Any = None,
        icon: Any = None,
        series: int = 0,
    ) -> Bar:
        """Append one `(category, value)` or sequences `(cats, vals)` to `series` (default 0)."""
        if not self._series and series == 0:
            self._series.append(_BarSeries())
        if series < 0 or series >= len(self._series):
            raise IndexError(f"Series index {series} out of range (count={len(self._series)}).")
        self._series[series].add_bars(categories, values, base=base, color=color, icon=icon)
        self._mutation_version += 1
        return self

    def set_bar(
        self,
        index_or_category: int | str,
        value: float | None = None,
        *,
        base: float | None = None,
        color: str | None = None,
        icon: Icon | str | None = None,
        category: str | None = None,
        series: int = 0,
    ) -> Bar:
        """Update an existing bar by integer index or category name in-place (chainable)."""
        if series < 0 or series >= len(self._series):
            raise IndexError(f"Series index {series} out of range (count={len(self._series)}).")
        self._series[series].set_bar(
            index_or_category,
            value,
            base=base,
            color=color,
            icon=icon,
            category=category,
        )
        self._mutation_version += 1
        return self

    def set_data(
        self,
        cats_or_vals: Any,
        values: Any = None,
        *,
        base: Any = None,
        color: Any = None,
        icon: Any = None,
        series: int = 0,
    ) -> Bar:
        """Replace all bars in `series` (default 0)."""
        if not self._series and series == 0:
            self._series.append(_BarSeries())
        if series < 0 or series >= len(self._series):
            raise IndexError(f"Series index {series} out of range (count={len(self._series)}).")
        self._series[series].set_data(cats_or_vals, values, base=base, color=color, icon=icon)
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
    ) -> Bar:
        """Swap or reorder bars smoothly across category slots (`(i, j)`, `[(i, j), ...]`, or `sorted(bar.get_data())`)."""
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
        evals = [sr.evaluate_bars(t, step_index=step_index) for sr in self._series]
        cats = _merge_category_order([ev["categories"] for ev in evals])
        aligned_updates: list[dict[str, Any]] = []
        for ev in evals:
            aligned_updates.append(_align_series_to_categories(ev, cats))
        cats, aligned_updates = _apply_bar_sort(cats, aligned_updates, self.sort, self.mode)
        return {
            "id": self.id,
            "categories": cats,
            "series_data": aligned_updates,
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
                    sr.evaluate_bars(i / fps, step_index=i, total_budget=bake_duration, animated=True)
                    for i in range(n_baked)
                ]
                raw_frames_per_sr.append(frs)
                raw_cur_evals.append(frs[0])
            else:
                raw_frames_per_sr.append(None)
                raw_cur_evals.append(sr.evaluate_bars(t, step_index=step_index))

        categories = _merge_category_order([ev["categories"] for ev in raw_cur_evals])
        cur_aligned = [_align_series_to_categories(ev, categories) for ev in raw_cur_evals]
        categories, cur_aligned = _apply_bar_sort(categories, cur_aligned, self.sort, self.mode)

        # Pre-align and sort baked frames across all series in lockstep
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
                f_cats = _merge_category_order([fe["categories"] for fe in f_evals]) or list(categories)
                f_aligned = [_align_series_to_categories(fe, f_cats) for fe in f_evals]
                f_cats, f_aligned = _apply_bar_sort(f_cats, f_aligned, self.sort, self.mode)
                for idx_s, fr_list in enumerate(baked_frames_by_sr):
                    if fr_list is not None:
                        fa = f_aligned[idx_s]
                        for iid in fa["icons"]:
                            if iid:
                                used_icon_ids.add(iid)
                        fr_list.append(fa)

        series_specs: list[dict[str, Any]] = []
        for idx, sr in enumerate(self._series):
            ca = cur_aligned[idx]
            for iid in ca["icons"]:
                if iid:
                    used_icon_ids.add(iid)
            if sr._default_icon:
                used_icon_ids.add(sr._default_icon)

            rep_ic = next((x for x in ca["icons"] if x is not None), sr._default_icon)
            sr_spec: dict[str, Any] = {
                "label": sr.label,
                "values": ca["values"],
                "bases": ca["bases"],
                "totals": ca["totals"],
                "colors": ca["colors"],
                "icons": ca["icons"],
                "links": ca.get("links") or [None] * len(ca["values"]),
                "color": sr._uniform_color,
                "icon": rep_ic,
                "alpha": sr.alpha,
                "frames": baked_frames_by_sr[idx],
            }
            if ca.get("slots") is not None:
                sr_spec["slots"] = ca["slots"]
            if ca.get("uids") is not None:
                sr_spec["uids"] = ca["uids"]
            series_specs.append(sr_spec)

        icons_dict = {
            iid: all_known_icons[iid].to_dict()
            for iid in sorted(used_icon_ids)
            if iid in all_known_icons
        }
        eff_unit = "%" if (self.mode == "percent" and not self.unit) else self.unit

        cell_tmp = {
            "orientation": self.orientation,
            "mode": self.mode,
            "track": self.track,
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
        bx0, bx1, by0, by1 = compute_bar_axis_bounds(cell_tmp, extra_hints=th_hints)
        compiled_th = [th.compile_spec(bx0, bx1, by0, by1) for th in self._thresholds]

        out_dict: dict[str, Any] = {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "orientation": self.orientation,
            "mode": self.mode,
            "sort": self.sort,
            "track": self.track,
            "gradient": self.gradient,
            "categories": categories,
            "bar_width": self.bar_width,
            "bar_radius": self.bar_radius,
            "show_values": self.show_values,
            "unit": eff_unit,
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
        if self._source_table_id is not None:
            out_dict["source_table_id"] = self._source_table_id
            out_dict["source_x_col"] = self._source_x_col
            out_dict["source_y_col"] = self._source_y_col
        return out_dict


def barh(
    cats_or_vals: Any = None,
    values: Any = None,
    **kwargs: Any,
) -> Bar:
    """Top-level convenience constructor equivalent to `fx.Bar(..., orientation='h')`."""
    kwargs.setdefault("orientation", "h")
    return Bar(cats_or_vals, values, **kwargs)


# --- Geometry & Layout Helpers Shared Across Pillow, SVG & Terminal ---


def _merge_category_order(cat_lists: Sequence[Sequence[str]]) -> list[str]:
    seen: set[str] = set()
    ordered: list[str] = []
    for cl in cat_lists:
        for c in cl:
            if c not in seen:
                seen.add(c)
                ordered.append(c)
    return ordered


def _align_series_to_categories(
    ev: Mapping[str, Any],
    categories: Sequence[str],
) -> dict[str, Any]:
    src_cats = list(ev.get("categories") or ())
    src_vals = list(ev.get("values") or ())
    src_bases = list(ev.get("bases") or ())
    src_tots = list(ev.get("totals") or ())
    src_cols = list(ev.get("colors") or ())
    src_ics = list(ev.get("icons") or ())
    src_links = list(ev.get("links") or ())
    src_slots = ev.get("slots")
    src_uids = ev.get("uids")
    cats_list = list(categories)
    if cats_list == src_cats:
        n = len(src_vals)
        aligned_res: dict[str, Any] = {
            "categories": cats_list,
            "values": [float(v) for v in src_vals],
            "bases": [float(src_bases[i]) if i < len(src_bases) else 0.0 for i in range(n)],
            "totals": [bool(src_tots[i]) if i < len(src_tots) else False for i in range(n)],
            "colors": [src_cols[i] if i < len(src_cols) else None for i in range(n)],
            "icons": [src_ics[i] if i < len(src_ics) else None for i in range(n)],
            "links": [src_links[i] if i < len(src_links) else None for i in range(n)],
        }
        if src_slots is not None:
            aligned_res["slots"] = [float(s) for s in src_slots]
        if src_uids is not None:
            aligned_res["uids"] = [str(u) for u in src_uids]
        return aligned_res
    idx_map = {c: i for i, c in enumerate(src_cats)}
    out_v: list[float] = []
    out_b: list[float] = []
    out_t: list[bool] = []
    out_c: list[str | None] = []
    out_ic: list[str | None] = []
    out_lnk: list[str | None] = []
    out_uids: list[str] = []
    for k_idx, cat in enumerate(cats_list):
        j = idx_map.get(cat)
        if j is None or j >= len(src_vals):
            out_v.append(0.0)
            out_b.append(0.0)
            out_t.append(False)
            out_c.append(None)
            out_ic.append(None)
            out_lnk.append(None)
            out_uids.append(f"b_pad_{k_idx}_{cat}")
        else:
            out_v.append(float(src_vals[j]))
            out_b.append(float(src_bases[j]) if j < len(src_bases) else 0.0)
            out_t.append(bool(src_tots[j]) if j < len(src_tots) else False)
            out_c.append(src_cols[j] if j < len(src_cols) else None)
            out_ic.append(src_ics[j] if j < len(src_ics) else None)
            out_lnk.append(src_links[j] if j < len(src_links) else None)
            out_uids.append(str(src_uids[j]) if (src_uids is not None and j < len(src_uids)) else f"b_{j}_{cat}")
    res_dict: dict[str, Any] = {
        "categories": cats_list,
        "values": out_v,
        "bases": out_b,
        "totals": out_t,
        "colors": out_c,
        "icons": out_ic,
        "links": out_lnk,
    }
    if src_uids is not None:
        res_dict["uids"] = out_uids
    return res_dict


def _apply_bar_sort(
    categories: list[str],
    aligned_series: list[dict[str, Any]],
    sort_dir: str | None,
    mode: str,
) -> tuple[list[str], list[dict[str, Any]]]:
    n = len(categories)
    if sort_dir is None or n <= 1 or not aligned_series:
        return (categories, aligned_series)

    desc = sort_dir == "desc"

    def _score(c_i: int) -> float:
        if mode == "percent":
            tot = sum(abs(float(sr["values"][c_i])) for sr in aligned_series) or 1.0
            return (float(aligned_series[0]["values"][c_i]) / tot) * 100.0
        return sum(
            float(sr["bases"][c_i]) + float(sr["values"][c_i])
            for sr in aligned_series
        )

    if mode == "waterfall":
        # Keep summary/total bars pinned at their sequential end while sorting delta steps
        non_tot = [i for i in range(n) if not aligned_series[0]["totals"][i]]
        tot_idx = [i for i in range(n) if aligned_series[0]["totals"][i]]
        order = sorted(non_tot, key=_score, reverse=desc) + tot_idx
    else:
        order = sorted(range(n), key=_score, reverse=desc)

    new_cats = [categories[i] for i in order]
    new_series: list[dict[str, Any]] = []
    for sr in aligned_series:
        new_series.append(
            {
                "categories": new_cats,
                "values": [sr["values"][i] for i in order],
                "bases": [sr["bases"][i] for i in order],
                "totals": [sr["totals"][i] for i in order],
                "colors": [sr["colors"][i] for i in order],
                "icons": [sr["icons"][i] for i in order],
                "links": [(sr.get("links") or [None] * n)[i] for i in order],
            }
        )
    return (new_cats, new_series)


@dataclass
class _PlacedBarRect:
    cat_index: int
    series_index: int
    category: str
    series_label: str
    raw_value: float
    display_value: float
    cat_c0: float
    cat_c1: float
    val_v0: float
    val_v1: float
    color: str
    alpha: float
    icon_id: str | None
    is_outer_tip: bool
    is_waterfall_delta: bool = False


def compute_placed_bars(
    cell: Mapping[str, Any],
    cs: Mapping[str, Any],
    is_rev: bool,
) -> list[_PlacedBarRect]:
    cats = list(cell.get("categories") or ())
    series_list = list(cell.get("series") or ())
    n_cats = len(cats)
    k_ser = len(series_list)
    if n_cats == 0 or k_ser == 0:
        return []

    orient = str(cell.get("orientation", "v"))
    mode = str(cell.get("mode", "grouped"))
    bw = max(0.10, min(0.96, float(cell.get("bar_width", 0.72))))
    out: list[_PlacedBarRect] = []

    def _slot_center(i: int, sr_slots: Sequence[float] | None = None) -> float:
        raw_s = float(sr_slots[i]) if (sr_slots is not None and i < len(sr_slots)) else float(i)
        return float(n_cats - 1) - raw_s if orient == "h" else raw_s

    if mode == "waterfall":
        sr0 = series_list[0]
        vals0 = sr0.get("values") or []
        tots0 = sr0.get("totals") or []
        cols0 = sr0.get("colors") or []
        ics0 = sr0.get("icons") or []
        slots0 = sr0.get("slots")
        sw_wf = bw * 0.78
        running = 0.0
        for c_i, cat_name in enumerate(cats):
            sc = _slot_center(c_i, slots0)
            c0, c1 = sc - sw_wf * 0.5, sc + sw_wf * 0.5
            is_tot = bool(tots0[c_i]) if c_i < len(tots0) else False
            raw_v = float(vals0[c_i]) if c_i < len(vals0) else 0.0
            if not math.isfinite(raw_v):
                raw_v = 0.0
            if is_tot:
                v0, v1 = 0.0, running
                disp_v = running
                sem_col = "#38bdf8"
            else:
                v0, v1 = running, running + raw_v
                disp_v = raw_v
                running = v1
                sem_col = "#22c55e" if raw_v >= 0 else "#ef4444"

            explicit_u = sr0.get("color")
            c_hex = (
                str(cols0[c_i])
                if (c_i < len(cols0) and cols0[c_i])
                else (str(explicit_u) if explicit_u else sem_col)
            )
            ic_id = ics0[c_i] if c_i < len(ics0) else sr0.get("icon")
            out.append(
                _PlacedBarRect(
                    cat_index=c_i,
                    series_index=0,
                    category=str(cat_name),
                    series_label=str(sr0.get("label", "")),
                    raw_value=raw_v,
                    display_value=disp_v,
                    cat_c0=c0,
                    cat_c1=c1,
                    val_v0=v0,
                    val_v1=v1,
                    color=c_hex,
                    alpha=float(sr0.get("alpha", 0.92)),
                    icon_id=ic_id,
                    is_outer_tip=True,
                    is_waterfall_delta=(not is_tot) and (c_i > 0),
                )
            )
        return out

    if mode == "grouped":
        gap = (0.06 * bw) if k_ser > 1 else 0.0
        sw = (bw - gap * (k_ser - 1)) / k_ser
        for c_i, cat_name in enumerate(cats):
            for s_i, sr in enumerate(series_list):
                sc = _slot_center(c_i, sr.get("slots"))
                start_c = sc - bw * 0.5
                vals = sr.get("values") or []
                bases = sr.get("bases") or []
                cols = sr.get("colors") or []
                ics = sr.get("icons") or []
                raw_v = float(vals[c_i]) if c_i < len(vals) else 0.0
                base_v = float(bases[c_i]) if c_i < len(bases) else 0.0
                if not math.isfinite(raw_v):
                    raw_v = 0.0
                if not math.isfinite(base_v):
                    base_v = 0.0
                v0 = base_v
                v1 = base_v + raw_v
                disp_v = v1 if abs(base_v) > 1e-9 else raw_v
                fallback_col = (
                    str(cs["reverse_ink"])
                    if (is_rev and s_i == 0 and not sr.get("color"))
                    else pick_series_color(sr.get("color"), s_i, str(cs["accent"]))
                )
                c_hex = str(cols[c_i]) if (c_i < len(cols) and cols[c_i]) else fallback_col
                ic_id = ics[c_i] if c_i < len(ics) else sr.get("icon")
                c0 = start_c + s_i * (sw + gap)
                c1 = c0 + sw
                out.append(
                    _PlacedBarRect(
                        cat_index=c_i,
                        series_index=s_i,
                        category=str(cat_name),
                        series_label=str(sr.get("label", "")),
                        raw_value=raw_v,
                        display_value=disp_v,
                        cat_c0=c0,
                        cat_c1=c1,
                        val_v0=v0,
                        val_v1=v1,
                        color=c_hex,
                        alpha=float(sr.get("alpha", 0.92)),
                        icon_id=ic_id,
                        is_outer_tip=True,
                    )
                )
        return out

    # `stacked` or `percent`
    sw_stack = bw * 0.80
    slots_primary = series_list[0].get("slots") if series_list else None
    for c_i, cat_name in enumerate(cats):
        sc = _slot_center(c_i, slots_primary)
        c0, c1 = sc - sw_stack * 0.5, sc + sw_stack * 0.5
        col_raw = [
            float((sr.get("values") or [0.0])[c_i])
            if c_i < len(sr.get("values") or ())
            else 0.0
            for sr in series_list
        ]
        tot_abs = sum(abs(v) for v in col_raw if math.isfinite(v)) or 1.0
        pos_acc = 0.0
        neg_acc = 0.0

        last_pos_s = max((idx_s for idx_s, v in enumerate(col_raw) if v >= 0), default=-1)
        last_neg_s = max((idx_s for idx_s, v in enumerate(col_raw) if v < 0), default=-1)

        for s_i, sr in enumerate(series_list):
            cols = sr.get("colors") or []
            ics = sr.get("icons") or []
            raw_v = col_raw[s_i] if math.isfinite(col_raw[s_i]) else 0.0
            disp_v = (raw_v / tot_abs) * 100.0 if mode == "percent" else raw_v
            if disp_v >= 0:
                v0, v1 = pos_acc, pos_acc + disp_v
                pos_acc = v1
                is_tip = s_i == last_pos_s
            else:
                v0, v1 = neg_acc, neg_acc + disp_v
                neg_acc = v1
                is_tip = s_i == last_neg_s

            fallback_col = (
                str(cs["reverse_ink"])
                if (is_rev and s_i == 0 and not sr.get("color"))
                else pick_series_color(sr.get("color"), s_i, str(cs["accent"]))
            )
            c_hex = str(cols[c_i]) if (c_i < len(cols) and cols[c_i]) else fallback_col
            ic_id = (ics[c_i] if c_i < len(ics) else sr.get("icon")) if is_tip else None
            out.append(
                _PlacedBarRect(
                    cat_index=c_i,
                    series_index=s_i,
                    category=str(cat_name),
                    series_label=str(sr.get("label", "")),
                    raw_value=raw_v,
                    display_value=disp_v,
                    cat_c0=c0,
                    cat_c1=c1,
                    val_v0=v0,
                    val_v1=v1,
                    color=c_hex,
                    alpha=float(sr.get("alpha", 0.92)),
                    icon_id=ic_id,
                    is_outer_tip=is_tip,
                )
            )
    return out


def compute_bar_axis_bounds(
    cell: Mapping[str, Any],
    *,
    extra_hints: Sequence[tuple[float | None, float | None]] | None = None,
) -> tuple[float, float, float, float]:
    """Compute `(x_min, x_max, y_min, y_max)` for both vertical and horizontal `Bar` charts."""
    orient = str(cell.get("orientation", "v"))
    mode = str(cell.get("mode", "grouped"))
    cats = list(cell.get("categories") or ())
    n_cats = max(1, len(cats))
    series_list = list(cell.get("series") or ())

    has_icons = any(
        bool(sr.get("icon")) or any(bool(ic) for ic in (sr.get("icons") or ()))
        for sr in series_list
    )
    show_vals = bool(cell.get("show_values", False))
    headroom_frac = (
        0.28
        if (has_icons and show_vals)
        else (0.20 if (has_icons or show_vals) else 0.10)
    )

    val_min = 0.0
    val_max = 0.0
    if mode == "percent":
        val_min, val_max = 0.0, 100.0
    elif mode == "waterfall" and series_list:
        sr0 = series_list[0]
        vals0 = sr0.get("values") or []
        tots0 = sr0.get("totals") or []
        running = 0.0
        for c_i in range(n_cats):
            is_tot = bool(tots0[c_i]) if c_i < len(tots0) else False
            rv = float(vals0[c_i]) if c_i < len(vals0) else 0.0
            if not math.isfinite(rv):
                rv = 0.0
            if is_tot:
                val_max = max(val_max, running)
                val_min = min(val_min, running)
            else:
                running += rv
                val_max = max(val_max, running)
                val_min = min(val_min, running)
    elif mode == "stacked":
        for c_i in range(n_cats):
            pos_s = 0.0
            neg_s = 0.0
            for sr in series_list:
                vals = sr.get("values") or []
                v = float(vals[c_i]) if c_i < len(vals) else 0.0
                if math.isfinite(v):
                    if v >= 0:
                        pos_s += v
                    else:
                        neg_s += v
            val_max = max(val_max, pos_s)
            val_min = min(val_min, neg_s)
    else:
        for sr in series_list:
            vals = sr.get("values") or ()
            bases = sr.get("bases") or ()
            for idx_v, v in enumerate(vals):
                fv = float(v)
                fb = float(bases[idx_v]) if idx_v < len(bases) else 0.0
                if math.isfinite(fv) and math.isfinite(fb):
                    val_max = max(val_max, fb, fb + fv)
                    val_min = min(val_min, fb, fb + fv)

    track_opt = cell.get("track")
    if _is_scalar_number(track_opt):
        tv = float(track_opt)
        val_max = max(val_max, tv)
        val_min = min(val_min, tv)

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
            val_max = max(val_max, hv)
            val_min = min(val_min, hv)

    span_v = (val_max - val_min) or 1.0
    if mode == "percent" and not has_icons and not show_vals:
        auto_v_lo, auto_v_hi = 0.0, 100.0
    else:
        auto_v_hi = val_max + span_v * headroom_frac if val_max > 0 else (1.0 if val_min == 0 else 0.0)
        auto_v_lo = val_min - span_v * headroom_frac if val_min < 0 else 0.0

    cat_lo, cat_hi = -0.60, float(n_cats) - 0.40

    xlim = cell.get("xlim")
    ylim = cell.get("ylim")
    eff_xmin = float(cell["xmin"]) if cell.get("xmin") is not None else (float(xlim[0]) if xlim and xlim[0] is not None else None)
    eff_xmax = float(cell["xmax"]) if cell.get("xmax") is not None else (float(xlim[1]) if xlim and xlim[1] is not None else None)
    eff_ymin = float(cell["ymin"]) if cell.get("ymin") is not None else (float(ylim[0]) if ylim and ylim[0] is not None else None)
    eff_ymax = float(cell["ymax"]) if cell.get("ymax") is not None else (float(ylim[1]) if ylim and ylim[1] is not None else None)

    if orient == "v":
        x0 = eff_xmin if eff_xmin is not None else cat_lo
        x1 = eff_xmax if eff_xmax is not None else cat_hi
        y0 = eff_ymin if eff_ymin is not None else auto_v_lo
        y1 = eff_ymax if eff_ymax is not None else auto_v_hi
    else:
        x0 = eff_xmin if eff_xmin is not None else auto_v_lo
        x1 = eff_xmax if eff_xmax is not None else auto_v_hi
        y0 = eff_ymin if eff_ymin is not None else cat_lo
        y1 = eff_ymax if eff_ymax is not None else cat_hi

    if x0 >= x1:
        x1 = x0 + 1.0
    if y0 >= y1:
        y1 = y0 + 1.0
    return (x0, x1, y0, y1)


def _tip_rounded_poly(
    x0: float,
    y0: float,
    x1: float,
    y1: float,
    radius: float,
    round_side: str,  # "top" | "bottom" | "right" | "left" | "both" | "none"
) -> list[tuple[float, float]]:
    w = max(0.0, x1 - x0)
    h = max(0.0, y1 - y0)
    r = min(radius, w * 0.5, h * 0.5)
    if r < 0.8 or round_side == "none":
        return [(x0, y0), (x1, y0), (x1, y1), (x0, y1)]

    def _arc(cx: float, cy: float, a0: float, a1: float) -> list[tuple[float, float]]:
        return [
            (cx + r * math.cos(a0 + (a1 - a0) * k / 6.0), cy + r * math.sin(a0 + (a1 - a0) * k / 6.0))
            for k in range(7)
        ]

    if round_side == "both":
        return [
            *_arc(x0 + r, y0 + r, math.pi, 1.5 * math.pi),
            *_arc(x1 - r, y0 + r, -0.5 * math.pi, 0.0),
            *_arc(x1 - r, y1 - r, 0.0, 0.5 * math.pi),
            *_arc(x0 + r, y1 - r, 0.5 * math.pi, math.pi),
        ]
    if round_side == "top":
        return [
            (x0, y1),
            *_arc(x0 + r, y0 + r, math.pi, 1.5 * math.pi),
            *_arc(x1 - r, y0 + r, -0.5 * math.pi, 0.0),
            (x1, y1),
        ]
    if round_side == "bottom":
        return [
            (x0, y0),
            (x1, y0),
            *_arc(x1 - r, y1 - r, 0.0, 0.5 * math.pi),
            *_arc(x0 + r, y1 - r, 0.5 * math.pi, math.pi),
        ]
    if round_side == "right":
        return [
            (x0, y0),
            *_arc(x1 - r, y0 + r, -0.5 * math.pi, 0.0),
            *_arc(x1 - r, y1 - r, 0.0, 0.5 * math.pi),
            (x0, y1),
        ]
    # "left"
    return [
        (x1, y0),
        (x1, y1),
        *_arc(x0 + r, y1 - r, 0.5 * math.pi, math.pi),
        *_arc(x0 + r, y0 + r, math.pi, 1.5 * math.pi),
    ]


def _pack_bar_legend_rows(
    series_list: Sequence[Mapping[str, Any]],
    thresholds: Sequence[Mapping[str, Any]],
    cs: Mapping[str, Any],
    is_rev: bool,
    avail_w: float,
    measure_label: Callable[[str], float],
    swatch_plus_gap: float,
    item_gap: float,
) -> list[list[tuple[str, str, str | None, float]]]:
    rows: list[list[tuple[str, str, str | None, float]]] = []
    cur_row: list[tuple[str, str, str | None, float]] = []
    cur_w = 0.0
    max_w = max(60.0, avail_w)

    entries: list[tuple[str, str, str | None]] = []
    for idx, sr in enumerate(series_list):
        lbl = str(sr.get("label", "")).strip()
        if not lbl:
            continue
        col = (
            str(cs["reverse_ink"])
            if (is_rev and idx == 0 and not sr.get("color"))
            else pick_series_color(sr.get("color"), idx, str(cs["accent"]))
        )
        entries.append((lbl, col, sr.get("icon")))

    for th in thresholds:
        if th.get("in_legend") and str(th.get("label", "")).strip():
            entries.append((str(th["label"]).strip(), str(th.get("color", "#ef4444")), None))

    for lbl, col, ic_id in entries:
        iw = swatch_plus_gap + measure_label(lbl)
        needed = iw if not cur_row else (item_gap + iw)
        if cur_row and (cur_w + needed) > max_w:
            rows.append(cur_row)
            cur_row = [(lbl, col, ic_id, iw)]
            cur_w = iw
        else:
            cur_row.append((lbl, col, ic_id, iw))
            cur_w += needed
    if cur_row:
        rows.append(cur_row)
    return rows


def _resolve_track_ceiling(
    cell: Mapping[str, Any],
    orient: str,
    mode: str,
    x_max: float,
    y_max: float,
) -> float | None:
    tr = cell.get("track")
    if tr is None or tr is False:
        return None
    if tr is True:
        return 100.0 if mode == "percent" else (y_max if orient == "v" else x_max)
    if _is_scalar_number(tr):
        return float(tr)
    return None


def _format_bar_tip_value(br: _PlacedBarRect, prec_opt: int | None, unit_s: str) -> str:
    num_s = format_number_value(br.display_value, prec_opt)
    if br.is_waterfall_delta and br.display_value > 0 and not num_s.startswith("+"):
        num_s = f"+{num_s}"
    return f"{num_s}{unit_s}"


def _track_slot_spans(
    placed_bars: Sequence[_PlacedBarRect],
    mode: str,
    k_ser: int,
) -> list[tuple[float, float]]:
    if mode == "grouped" and k_ser > 1:
        return [(b.cat_c0, b.cat_c1) for b in placed_bars]
    seen_c: set[int] = set()
    spans: list[tuple[float, float]] = []
    for b in placed_bars:
        if b.cat_index not in seen_c:
            seen_c.add(b.cat_index)
            spans.append((b.cat_c0, b.cat_c1))
    return spans


def _fill_bar_gradient_pillow(
    plot_layer: Image.Image,
    poly: list[tuple[float, float]],
    rx0: float,
    ry0: float,
    rx1: float,
    ry1: float,
    orient: str,
    tip_positive: bool,
    color_hex: str,
    alpha: float,
) -> None:
    ix0 = max(0, int(math.floor(rx0)))
    iy0 = max(0, int(math.floor(ry0)))
    ix1 = min(plot_layer.width, int(math.ceil(rx1)))
    iy1 = min(plot_layer.height, int(math.ceil(ry1)))
    bw = ix1 - ix0
    bh = iy1 - iy0
    if bw < 1 or bh < 1:
        return

    c_base = hex_to_rgb(_mix_hex(color_hex, "#090d16", 0.36))
    c_mid = hex_to_rgb(color_hex)
    c_tip = hex_to_rgb(_mix_hex(color_hex, "#ffffff", 0.25))
    a_base = int(round(255 * max(0.05, min(1.0, alpha * 0.88))))
    a_tip = int(round(255 * max(0.05, min(1.0, min(1.0, alpha + 0.05)))))

    steps = 48
    ramp_px: list[tuple[int, int, int, int]] = []
    for k in range(steps):
        u = k / (steps - 1)
        # u=0 is base, u=1 is tip
        if (orient == "v" and tip_positive) or (orient == "h" and not tip_positive):
            # Top/left is tip (u=1 at index 0)
            u = 1.0 - u
        if u < 0.62:
            w = u / 0.62
            rc = int(round(c_base[0] + (c_mid[0] - c_base[0]) * w))
            gc = int(round(c_base[1] + (c_mid[1] - c_base[1]) * w))
            bc = int(round(c_base[2] + (c_mid[2] - c_base[2]) * w))
        else:
            w = (u - 0.62) / 0.38
            rc = int(round(c_mid[0] + (c_tip[0] - c_mid[0]) * w))
            gc = int(round(c_mid[1] + (c_tip[1] - c_mid[1]) * w))
            bc = int(round(c_mid[2] + (c_tip[2] - c_mid[2]) * w))
        ac = int(round(a_base + (a_tip - a_base) * u))
        ramp_px.append((rc, gc, bc, ac))

    if orient == "v":
        strip = Image.new("RGBA", (1, steps))
        strip.putdata(ramp_px)
    else:
        strip = Image.new("RGBA", (steps, 1))
        strip.putdata(ramp_px)
    grad_box = strip.resize((bw, bh), resample=Image.Resampling.BILINEAR)

    mask = Image.new("L", (bw, bh), 0)
    local_poly = [(px - ix0, py - iy0) for px, py in poly]
    ImageDraw.Draw(mask).polygon(local_poly, fill=255)
    cropped_grad = Image.new("RGBA", (bw, bh), (0, 0, 0, 0))
    cropped_grad.paste(grad_box, (0, 0), mask=mask)
    plot_layer.alpha_composite(cropped_grad, dest=(ix0, iy0))


# --- Pillow, SVG & Terminal Renderers ---


def _render_bar_pillow(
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
    cats = [str(c) for c in (cell.get("categories") or ())]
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
        _pack_bar_legend_rows(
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
    if eff_leg == "bottom" and leg_rows:
        bot_pad = axes_bot_h + len(leg_rows) * leg_row_h + 10.0 * fscale * s
    else:
        bot_pad = (46.0 if xlabel else 30.0) * fscale * s

    x_min, x_max, y_min, y_max = compute_bar_axis_bounds(cell)
    est_ax_h = max(32.0 * s, ch_i - top_pad - bot_pad)

    if orient == "v":
        y_ticks = compute_axis_ticks(
            y_min, y_max, max(3, int(est_ax_h / (50.0 * s))), step=cell.get("ystep"), explicit_min=cell.get("ymin")
        )
        vis_y_ticks = [yt for yt in y_ticks if y_min - 1e-9 <= yt <= y_max + 1e-9]
        max_left_lbl_w = max(
            (tdraw.textlength(format_tick_number(yt), font=f_tick) for yt in vis_y_ticks),
            default=20.0 * s,
        )
    else:
        vis_y_ticks = []
        max_left_lbl_w = min(
            cw_i * 0.34,
            max((tdraw.textlength(c, font=f_cat) for c in cats), default=28.0 * s),
        )

    left_pad = (
        max(58.0 * fscale * s, 38.0 * fscale * s + max_left_lbl_w)
        if ylabel
        else max(44.0 * fscale * s, 20.0 * fscale * s + max_left_lbl_w)
    )
    est_ax_w = max(40.0 * s, cw_i - left_pad - 22.0 * fscale * s)

    if orient == "h":
        x_ticks = compute_axis_ticks(
            x_min, x_max, max(3, int(est_ax_w / (80.0 * s))), step=cell.get("xstep"), explicit_min=cell.get("xmin")
        )
        vis_x_ticks = [xt for xt in x_ticks if x_min - 1e-9 <= xt <= x_max + 1e-9]
        half_last_xw = (
            0.5 * tdraw.textlength(format_tick_number(vis_x_ticks[-1]), font=f_tick)
            if vis_x_ticks
            else 0.0
        )
    else:
        vis_x_ticks = []
        half_last_xw = 0.0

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
    n_cats = len(cats)

    if orient == "v":
        y_lbl_stride = max(1, math.ceil(len(vis_y_ticks) / max(2, int(ax_h / (18.0 * s)))))
        for y_i, yt in enumerate(vis_y_ticks):
            py = ax_y + to_px_y(yt)
            if show_grid:
                tdraw.line([(ax_x, py), (ax_x + ax_w, py)], fill=grid_rgba, width=max(1, int(round(s))))
            if y_i % y_lbl_stride == 0:
                tdraw.text((ax_x - 8 * s, py), format_tick_number(yt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")

        cat_stride = max(1, math.ceil(n_cats / max(2, int(ax_w / (56.0 * s)))))
        slot_px_w = ax_w / max(1, n_cats)
        for c_i, c_lbl in enumerate(cats):
            if c_i % cat_stride != 0:
                continue
            px = ax_x + to_px_x(float(c_i))
            c_fit = _truncate_text_pillow(tdraw, c_lbl, f_cat, max(28.0 * s, slot_px_w * cat_stride - 6 * s))
            tdraw.text((px, ax_y + ax_h + 7 * s), c_fit, fill=rgba(txt_hex, 0.90), font=f_cat, anchor="mt")
    else:
        x_lbl_stride = max(1, math.ceil(len(vis_x_ticks) / max(2, int(ax_w / (38.0 * s)))))
        for x_i, xt in enumerate(vis_x_ticks):
            px = ax_x + to_px_x(xt)
            if show_grid:
                tdraw.line([(px, ax_y), (px, ax_y + ax_h)], fill=grid_rgba, width=max(1, int(round(s))))
            if x_i % x_lbl_stride == 0:
                tdraw.text((px, ax_y + ax_h + 7 * s), format_tick_number(xt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")

        cat_stride = max(1, math.ceil(n_cats / max(2, int(ax_h / (18.0 * s)))))
        for c_i, c_lbl in enumerate(cats):
            if c_i % cat_stride != 0:
                continue
            py = ax_y + to_px_y(float(n_cats - 1 - c_i))
            c_fit = _truncate_text_pillow(tdraw, c_lbl, f_cat, max_left_lbl_w + 4 * s)
            tdraw.text((ax_x - 8 * s, py), c_fit, fill=rgba(txt_hex, 0.92), font=f_cat, anchor="rm")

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
        dest_x = max(int(round(4 * s)), int(round(ax_x - 14.0 * fscale * s - max_left_lbl_w - rot.width)))
        dest_y = int(round(ax_y + (ax_h - rot.height) / 2.0))
        tdraw._image.alpha_composite(rot, dest=(dest_x, dest_y))  # type: ignore[attr-defined]

    pw_i = max(4, int(round(ax_w)))
    ph_i = max(4, int(round(ax_h)))
    plot_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
    if thresholds:
        plot_layer = render_thresholds_pillow_fills(plot_layer, thresholds, to_px_x, to_px_y, rgba)
    pdraw = ImageDraw.Draw(plot_layer)

    placed_bars = compute_placed_bars(cell, cs, is_rev)
    mode = str(cell.get("mode", "grouped"))
    use_grad = bool(cell.get("gradient", False))
    track_val = _resolve_track_ceiling(cell, orient, mode, x_max, y_max)
    b_rad = float(cell.get("bar_radius", 6.0)) * s
    show_vals = bool(cell.get("show_values", False))
    unit_s = str(cell.get("unit", ""))
    prec_opt = cell.get("precision")
    rim_rgba = rgba("#090d16" if not is_rev else cs["accent"], 0.35)

    if track_val is not None and placed_bars:
        tr_fill = rgba(ink_hex, 0.08)
        tr_rim = rgba(ink_hex, 0.17)
        for tc0, tc1 in _track_slot_spans(placed_bars, mode, len(series_list)):
            if orient == "v":
                tx0, tx1 = min(to_px_x(tc0), to_px_x(tc1)), max(to_px_x(tc0), to_px_x(tc1))
                ty0, ty1 = min(to_px_y(0.0), to_px_y(track_val)), max(to_px_y(0.0), to_px_y(track_val))
                tside = "top" if track_val >= 0 else "bottom"
            else:
                tx0, tx1 = min(to_px_x(0.0), to_px_x(track_val)), max(to_px_x(0.0), to_px_x(track_val))
                ty0, ty1 = min(to_px_y(tc0), to_px_y(tc1)), max(to_px_y(tc0), to_px_y(tc1))
                tside = "right" if track_val >= 0 else "left"
            if tx1 - tx0 >= 0.8 and ty1 - ty0 >= 0.8:
                tpoly = _tip_rounded_poly(tx0, ty0, tx1, ty1, b_rad, tside)
                pdraw.polygon(tpoly, fill=tr_fill, outline=tr_rim, width=max(1, int(round(s))))

    if mode == "waterfall" and len(placed_bars) >= 2:
        wf_conn_rgba = rgba(ink_hex, 0.52)
        for wf_i in range(len(placed_bars) - 1):
            ba = placed_bars[wf_i]
            bb = placed_bars[wf_i + 1]
            lvl = ba.val_v1
            if orient == "v":
                pts_wf = [(to_px_x(ba.cat_c1), to_px_y(lvl)), (to_px_x(bb.cat_c0), to_px_y(lvl))]
            else:
                pts_wf = [(to_px_x(lvl), to_px_y(ba.cat_c0)), (to_px_x(lvl), to_px_y(bb.cat_c1))]
            _draw_dashed_polyline_pillow(pdraw, pts_wf, wf_conn_rgba, max(1, int(round(1.2 * s))), "dashed", s)

    for br in placed_bars:
        tip_pos = br.val_v1 >= br.val_v0
        floating_pill = mode == "grouped" and abs(br.val_v0) > 1e-9
        if orient == "v":
            px0 = to_px_x(br.cat_c0)
            px1 = to_px_x(br.cat_c1)
            py_a = to_px_y(br.val_v0)
            py_b = to_px_y(br.val_v1)
            rx0, rx1 = min(px0, px1), max(px0, px1)
            ry0, ry1 = min(py_a, py_b), max(py_a, py_b)
            rside = "both" if floating_pill else (("top" if tip_pos else "bottom") if br.is_outer_tip else "none")
        else:
            px_a = to_px_x(br.val_v0)
            px_b = to_px_x(br.val_v1)
            py0 = to_px_y(br.cat_c0)
            py1 = to_px_y(br.cat_c1)
            rx0, rx1 = min(px_a, px_b), max(px_a, px_b)
            ry0, ry1 = min(py0, py1), max(py0, py1)
            rside = "both" if floating_pill else (("right" if tip_pos else "left") if br.is_outer_tip else "none")

        if rx1 - rx0 >= 0.8 and ry1 - ry0 >= 0.8:
            poly = _tip_rounded_poly(rx0, ry0, rx1, ry1, b_rad, rside)
            if use_grad:
                _fill_bar_gradient_pillow(
                    plot_layer, poly, rx0, ry0, rx1, ry1, orient, tip_pos, br.color, br.alpha
                )
                pdraw = ImageDraw.Draw(plot_layer)
                pdraw.polygon(poly, outline=rim_rgba, width=max(1, int(round(1.0 * s))))
            else:
                pdraw.polygon(
                    poly,
                    fill=rgba(br.color, br.alpha),
                    outline=rim_rgba,
                    width=max(1, int(round(1.0 * s))),
                )

        if br.is_outer_tip and (br.icon_id or show_vals):
            has_ic = bool(br.icon_id and br.icon_id in icons_map)
            if orient == "v":
                cx_t = 0.5 * (rx0 + rx1)
                tip_y = ry0 if tip_pos else ry1
                dir_y = -1.0 if tip_pos else 1.0
                ic_r = min(13.0 * r_scale, max(7.0 * r_scale, (rx1 - rx0) * 0.34))
                cur_off = 5.0 * s
                if has_ic and br.icon_id:
                    draw_icon_on_pillow(
                        plot_layer,
                        icons_map[br.icon_id],
                        cx_t,
                        tip_y + dir_y * (cur_off + ic_r * 1.15),
                        ic_r,
                        br.color,
                        1.0,
                        ignore_anchor=True,
                    )
                    pdraw = ImageDraw.Draw(plot_layer)
                    cur_off += ic_r * 2.35 + 4.0 * s
                if show_vals:
                    v_str = _format_bar_tip_value(br, prec_opt, unit_s)
                    vy = max(7.0 * s, min(ph_i - 7.0 * s, tip_y + dir_y * (cur_off + 6.0 * s)))
                    pdraw.text((cx_t, vy), v_str, fill=rgba(txt_hex, 0.96), font=f_val, anchor="mm")
            else:
                cy_t = 0.5 * (ry0 + ry1)
                tip_x = rx1 if tip_pos else rx0
                dir_x = 1.0 if tip_pos else -1.0
                ic_r = min(11.5 * r_scale, max(6.5 * r_scale, (ry1 - ry0) * 0.38))
                cur_off = 5.0 * s
                if has_ic and br.icon_id:
                    draw_icon_on_pillow(
                        plot_layer,
                        icons_map[br.icon_id],
                        tip_x + dir_x * (cur_off + ic_r * 1.15),
                        cy_t,
                        ic_r,
                        br.color,
                        1.0,
                        ignore_anchor=True,
                    )
                    pdraw = ImageDraw.Draw(plot_layer)
                    cur_off += ic_r * 2.35 + 5.0 * s
                if show_vals:
                    v_str = _format_bar_tip_value(br, prec_opt, unit_s)
                    tw_v = pdraw.textlength(v_str, font=f_val)
                    vx = tip_x + dir_x * cur_off
                    if dir_x > 0 and vx + tw_v > pw_i - 3.0 * s:
                        vx = max(3.0 * s, pw_i - tw_v - 3.0 * s)
                    pdraw.text(
                        (vx, cy_t),
                        v_str,
                        fill=rgba(txt_hex, 0.96),
                        font=f_val,
                        anchor="lm" if dir_x > 0 else "rm",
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
            for s_lbl, s_col, ic_id, item_w in row_items:
                if ic_id and ic_id in icons_map:
                    draw_icon_on_pillow(
                        tdraw._image,  # type: ignore[attr-defined]
                        icons_map[ic_id],
                        cur_x + 6.0 * fscale * s,
                        leg_cy,
                        sw_r,
                        s_col,
                        1.0,
                        ignore_anchor=True,
                    )
                else:
                    tdraw.rounded_rectangle(
                        [cur_x + 1 * s, leg_cy - sw_r, cur_x + 1 * s + sw_r * 2, leg_cy + sw_r],
                        radius=max(1, int(round(2.5 * s))),
                        fill=rgba(s_col, 1.0),
                    )
                tdraw.text(
                    (cur_x + 16.0 * fscale * s, leg_cy),
                    s_lbl,
                    fill=rgba(txt_hex, min(1.0, txt_op * 0.92)),
                    font=f_leg,
                    anchor="lm",
                )
                cur_x += item_w + it_gap


def _render_bar_svg(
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
    cats = [str(c) for c in (cell.get("categories") or ())]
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
        _pack_bar_legend_rows(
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

    if eff_leg == "top" and leg_rows:
        top_leg_y0 = (35.0 if label else 13.0) * fscale
        top_pad = top_leg_y0 + len(leg_rows) * leg_row_h + 8.0 * fscale
    else:
        top_leg_y0 = 0.0
        top_pad = (38.0 if has_header else 18.0) * fscale

    axes_bot_h = (44.0 if xlabel else 26.0) * fscale
    bot_pad = (axes_bot_h + len(leg_rows) * leg_row_h + 10.0 * fscale) if (eff_leg == "bottom" and leg_rows) else ((46.0 if xlabel else 30.0) * fscale)

    x_min, x_max, y_min, y_max = compute_bar_axis_bounds(cell)
    est_ax_h = max(32.0, rh - top_pad - bot_pad)

    if orient == "v":
        y_ticks = compute_axis_ticks(y_min, y_max, max(3, int(est_ax_h / 50.0)), step=cell.get("ystep"), explicit_min=cell.get("ymin"))
        vis_y_ticks = [yt for yt in y_ticks if y_min - 1e-9 <= yt <= y_max + 1e-9]
        max_left_w = max((len(format_tick_number(yt)) * 6.6 * fscale for yt in vis_y_ticks), default=20.0)
    else:
        vis_y_ticks = []
        max_left_w = min(rw * 0.34, max((len(c) * 6.8 * fscale for c in cats), default=28.0))

    left_pad = max(58.0 * fscale, 38.0 * fscale + max_left_w) if ylabel else max(44.0 * fscale, 20.0 * fscale + max_left_w)
    est_ax_w = max(40.0, rw - left_pad - 22.0 * fscale)

    if orient == "h":
        x_ticks = compute_axis_ticks(x_min, x_max, max(3, int(est_ax_w / 80.0)), step=cell.get("xstep"), explicit_min=cell.get("xmin"))
        vis_x_ticks = [xt for xt in x_ticks if x_min - 1e-9 <= xt <= x_max + 1e-9]
        half_last_xw = 0.5 * len(format_tick_number(vis_x_ticks[-1])) * 6.6 * fscale if vis_x_ticks else 0.0
    else:
        vis_x_ticks = []
        half_last_xw = 0.0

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
    n_cats = len(cats)

    if orient == "v":
        y_lbl_stride = max(1, math.ceil(len(vis_y_ticks) / max(2, int(ax_h / 18.0))))
        for y_i, yt in enumerate(vis_y_ticks):
            py = to_svg_y(yt)
            if show_grid:
                parts.append(f'  <line x1="{ax_x:.1f}" y1="{py:.1f}" x2="{ax_x + ax_w:.1f}" y2="{py:.1f}" stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />')
            if y_i % y_lbl_stride == 0:
                parts.append(f'  <text x="{ax_x - 8:.1f}" y="{py:.1f}" text-anchor="end" dominant-baseline="middle" fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" font-size="{tick_fs:.1f}">{html.escape(format_tick_number(yt))}</text>')

        cat_stride = max(1, math.ceil(n_cats / max(2, int(ax_w / 56.0))))
        for c_i, c_lbl in enumerate(cats):
            if c_i % cat_stride != 0:
                continue
            px = to_svg_x(float(c_i))
            parts.append(
                f'  <text x="{px:.1f}" y="{ax_y + ax_h + 16:.1f}" text-anchor="middle" fill="{txt_hex}" '
                f'fill-opacity="0.90" font-family="{cell_font}" font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(c_lbl)}</text>'
            )
    else:
        x_lbl_stride = max(1, math.ceil(len(vis_x_ticks) / max(2, int(ax_w / 38.0))))
        for x_i, xt in enumerate(vis_x_ticks):
            px = to_svg_x(xt)
            if show_grid:
                parts.append(f'  <line x1="{px:.1f}" y1="{ax_y:.1f}" x2="{px:.1f}" y2="{ax_y + ax_h:.1f}" stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1" />')
            if x_i % x_lbl_stride == 0:
                parts.append(f'  <text x="{px:.1f}" y="{ax_y + ax_h + 16:.1f}" text-anchor="middle" fill="{ink_hex}" fill-opacity="{ink_op:.2f}" font-family="{cell_font}" font-size="{tick_fs:.1f}">{html.escape(format_tick_number(xt))}</text>')

        cat_stride = max(1, math.ceil(n_cats / max(2, int(ax_h / 18.0))))
        for c_i, c_lbl in enumerate(cats):
            if c_i % cat_stride != 0:
                continue
            py = to_svg_y(float(n_cats - 1 - c_i))
            parts.append(
                f'  <text x="{ax_x - 8:.1f}" y="{py:.1f}" text-anchor="end" dominant-baseline="middle" fill="{txt_hex}" '
                f'fill-opacity="0.92" font-family="{cell_font}" font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(c_lbl)}</text>'
            )

    parts.append(
        f'  <path d="M {ax_x:.1f} {ax_y:.1f} L {ax_x:.1f} {ax_y + ax_h:.1f} L {ax_x + ax_w:.1f} {ax_y + ax_h:.1f}" '
        f'fill="none" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1.2" />'
    )

    if xlabel:
        parts.append(
            f'  <text x="{ax_x + ax_w / 2:.1f}" y="{ax_y + ax_h + 36 * fscale:.1f}" text-anchor="middle" '
            f'fill="{ink_hex}" font-family="{cell_font}" font-size="{12 * fscale:.1f}" font-weight="600">{html.escape(xlabel)}</text>'
        )
    if ylabel:
        ly_x = max(rx + 12.0, ax_x - 18.0 * fscale - max_left_w)
        ly_y = ax_y + ax_h / 2
        parts.append(
            f'  <text x="{ly_x:.1f}" y="{ly_y:.1f}" text-anchor="middle" transform="rotate(-90 {ly_x:.1f} {ly_y:.1f})" '
            f'fill="{ink_hex}" font-family="{cell_font}" font-size="{12 * fscale:.1f}" font-weight="600">{html.escape(ylabel)}</text>'
        )

    cell_id_esc = html.escape(str(cell["id"]))
    clip_id = f"fx_bar_area_{cell_id_esc}"
    parts.append(
        f'  <defs><clipPath id="{clip_id}"><rect x="{ax_x:.1f}" y="{ax_y:.1f}" width="{ax_w:.1f}" height="{ax_h:.1f}" /></clipPath></defs>'
    )
    parts.append(f'  <g clip-path="url(#{clip_id})">')
    if thresholds:
        parts.extend(render_thresholds_svg_fills(thresholds, to_svg_x, to_svg_y))

    placed_bars = compute_placed_bars(cell, cs, is_rev)
    mode = str(cell.get("mode", "grouped"))
    use_grad = bool(cell.get("gradient", False))
    track_val = _resolve_track_ceiling(cell, orient, mode, x_max, y_max)
    b_rad = float(cell.get("bar_radius", 6.0))
    show_vals = bool(cell.get("show_values", False))
    unit_s = str(cell.get("unit", ""))
    prec_opt = cell.get("precision")

    if track_val is not None and placed_bars:
        for tc0, tc1 in _track_slot_spans(placed_bars, mode, len(series_list)):
            if orient == "v":
                tx0, tx1 = min(to_svg_x(tc0), to_svg_x(tc1)), max(to_svg_x(tc0), to_svg_x(tc1))
                ty0, ty1 = min(to_svg_y(0.0), to_svg_y(track_val)), max(to_svg_y(0.0), to_svg_y(track_val))
                tside = "top" if track_val >= 0 else "bottom"
            else:
                tx0, tx1 = min(to_svg_x(0.0), to_svg_x(track_val)), max(to_svg_x(0.0), to_svg_x(track_val))
                ty0, ty1 = min(to_svg_y(tc0), to_svg_y(tc1)), max(to_svg_y(tc0), to_svg_y(tc1))
                tside = "right" if track_val >= 0 else "left"
            if tx1 - tx0 >= 0.5 and ty1 - ty0 >= 0.5:
                tpoly = _tip_rounded_poly(tx0, ty0, tx1, ty1, b_rad, tside)
                tpts = " ".join(f"{px:.2f},{py:.2f}" for px, py in tpoly)
                parts.append(
                    f'    <polygon points="{tpts}" fill="{ink_hex}" fill-opacity="0.08" '
                    f'stroke="{ink_hex}" stroke-opacity="0.17" stroke-width="1" />'
                )

    if mode == "waterfall" and len(placed_bars) >= 2:
        for wf_i in range(len(placed_bars) - 1):
            ba = placed_bars[wf_i]
            bb = placed_bars[wf_i + 1]
            lvl = ba.val_v1
            if orient == "v":
                wx1, wy1 = to_svg_x(ba.cat_c1), to_svg_y(lvl)
                wx2, wy2 = to_svg_x(bb.cat_c0), to_svg_y(lvl)
            else:
                wx1, wy1 = to_svg_x(lvl), to_svg_y(ba.cat_c0)
                wx2, wy2 = to_svg_x(lvl), to_svg_y(bb.cat_c1)
            parts.append(
                f'    <line x1="{wx1:.2f}" y1="{wy1:.2f}" x2="{wx2:.2f}" y2="{wy2:.2f}" '
                f'stroke="{ink_hex}" stroke-opacity="0.52" stroke-width="1.2" stroke-dasharray="4 3" />'
            )

    for b_idx, br in enumerate(placed_bars):
        tip_pos = br.val_v1 >= br.val_v0
        floating_pill = mode == "grouped" and abs(br.val_v0) > 1e-9
        if orient == "v":
            px0, px1 = to_svg_x(br.cat_c0), to_svg_x(br.cat_c1)
            py_a, py_b = to_svg_y(br.val_v0), to_svg_y(br.val_v1)
            rx0, rx1 = min(px0, px1), max(px0, px1)
            ry0, ry1 = min(py_a, py_b), max(py_a, py_b)
            rside = "both" if floating_pill else (("top" if tip_pos else "bottom") if br.is_outer_tip else "none")
        else:
            px_a, px_b = to_svg_x(br.val_v0), to_svg_x(br.val_v1)
            py0, py1 = to_svg_y(br.cat_c0), to_svg_y(br.cat_c1)
            rx0, rx1 = min(px_a, px_b), max(px_a, px_b)
            ry0, ry1 = min(py0, py1), max(py0, py1)
            rside = "both" if floating_pill else (("right" if tip_pos else "left") if br.is_outer_tip else "none")

        if rx1 - rx0 >= 0.5 and ry1 - ry0 >= 0.5:
            poly = _tip_rounded_poly(rx0, ry0, rx1, ry1, b_rad, rside)
            pts_s = " ".join(f"{px:.2f},{py:.2f}" for px, py in poly)
            if use_grad:
                gid = f"fx_bgrad_{cell_id_esc}_{b_idx}"
                c_base = html.escape(_mix_hex(br.color, "#090d16", 0.36))
                c_mid = html.escape(br.color)
                c_tip = html.escape(_mix_hex(br.color, "#ffffff", 0.25))
                if orient == "v":
                    gx1, gy1, gx2, gy2 = ("0%", "100%", "0%", "0%") if tip_pos else ("0%", "0%", "0%", "100%")
                else:
                    gx1, gy1, gx2, gy2 = ("0%", "0%", "100%", "0%") if tip_pos else ("100%", "0%", "0%", "0%")
                parts.append(
                    f'    <defs><linearGradient id="{gid}" x1="{gx1}" y1="{gy1}" x2="{gx2}" y2="{gy2}">'
                    f'<stop offset="0%" stop-color="{c_base}" stop-opacity="{max(0.05, br.alpha * 0.88):.2f}" />'
                    f'<stop offset="62%" stop-color="{c_mid}" stop-opacity="{br.alpha:.2f}" />'
                    f'<stop offset="100%" stop-color="{c_tip}" stop-opacity="{min(1.0, br.alpha + 0.05):.2f}" />'
                    f"</linearGradient></defs>"
                )
                parts.append(
                    f'    <polygon points="{pts_s}" fill="url(#{gid})" '
                    f'stroke="#090d16" stroke-opacity="0.35" stroke-width="1" />'
                )
            else:
                parts.append(
                    f'    <polygon points="{pts_s}" fill="{html.escape(br.color)}" fill-opacity="{br.alpha:.2f}" '
                    f'stroke="#090d16" stroke-opacity="0.35" stroke-width="1" />'
                )

        if br.is_outer_tip and (br.icon_id or show_vals):
            has_ic = bool(br.icon_id and br.icon_id in icons_map)
            if orient == "v":
                cx_t = 0.5 * (rx0 + rx1)
                tip_y = ry0 if tip_pos else ry1
                dir_y = -1.0 if tip_pos else 1.0
                ic_r = min(13.0 * r_scale, max(7.0 * r_scale, (rx1 - rx0) * 0.34))
                cur_off = 5.0
                if has_ic and br.icon_id:
                    parts.append(
                        "    "
                        + render_icon_svg_markup(
                            icons_map[br.icon_id],
                            cx_t,
                            tip_y + dir_y * (cur_off + ic_r * 1.15),
                            ic_r,
                            br.color,
                            1.0,
                            ignore_anchor=True,
                        )
                    )
                    cur_off += ic_r * 2.35 + 4.0
                if show_vals:
                    v_str = _format_bar_tip_value(br, prec_opt, unit_s)
                    vy = max(ax_y + 7.0, min(ax_y + ax_h - 7.0, tip_y + dir_y * (cur_off + 6.0)))
                    parts.append(
                        f'    <text x="{cx_t:.1f}" y="{vy:.1f}" text-anchor="middle" dominant-baseline="middle" '
                        f'fill="{txt_hex}" font-family="{cell_font}" font-size="{10.5 * fscale:.1f}" font-weight="700">{html.escape(v_str)}</text>'
                    )
            else:
                cy_t = 0.5 * (ry0 + ry1)
                tip_x = rx1 if tip_pos else rx0
                dir_x = 1.0 if tip_pos else -1.0
                ic_r = min(11.5 * r_scale, max(6.5 * r_scale, (ry1 - ry0) * 0.38))
                cur_off = 5.0
                if has_ic and br.icon_id:
                    parts.append(
                        "    "
                        + render_icon_svg_markup(
                            icons_map[br.icon_id],
                            tip_x + dir_x * (cur_off + ic_r * 1.15),
                            cy_t,
                            ic_r,
                            br.color,
                            1.0,
                            ignore_anchor=True,
                        )
                    )
                    cur_off += ic_r * 2.35 + 5.0
                if show_vals:
                    v_str = _format_bar_tip_value(br, prec_opt, unit_s)
                    vx = tip_x + dir_x * cur_off
                    anc_s = "start" if dir_x > 0 else "end"
                    parts.append(
                        f'    <text x="{vx:.1f}" y="{cy_t:.1f}" text-anchor="{anc_s}" dominant-baseline="middle" '
                        f'fill="{txt_hex}" font-family="{cell_font}" font-size="{10.5 * fscale:.1f}" font-weight="700">{html.escape(v_str)}</text>'
                    )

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
            for s_lbl, s_col_raw, ic_id, item_w in row_items:
                if ic_id and ic_id in icons_map:
                    parts.append(
                        "  "
                        + render_icon_svg_markup(
                            icons_map[ic_id],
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
                        f'  <rect x="{cur_x + 1:.1f}" y="{leg_cy - sw_r:.1f}" width="{sw_r * 2:.1f}" height="{sw_r * 2:.1f}" '
                        f'rx="2.5" fill="{html.escape(s_col_raw)}" />'
                    )
                parts.append(
                    f'  <text x="{cur_x + 16.0 * fscale:.1f}" y="{leg_cy:.1f}" dominant-baseline="middle" '
                    f'fill="{txt_hex}" fill-opacity="{min(1.0, txt_op * 0.92):.2f}" font-family="{cell_font}" '
                    f'font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(s_lbl)}</text>'
                )
                cur_x += item_w + it_gap

    return parts


def _render_bar_tui(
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
    mode = str(cell.get("mode", "grouped"))
    cats = [str(c) for c in (cell.get("categories") or ())]
    series_list = cell.get("series", [])
    icons_map: Mapping[str, Any] = cell.get("icons") or {}
    unit_s = str(cell.get("unit", ""))
    prec_opt = cell.get("precision")
    cs_stub = {"reverse_ink": "#ffffff", "accent": primary_accent}
    placed = compute_placed_bars(cell, cs_stub, False)

    if not cats or not series_list:
        return [" " * inner_w for _ in range(interior_h)]

    # Horizontal `btop`-style sub-block bars (`█▉▊▋▌▍▎▏`) + optional `base` & `track` (`░`)
    if orient == "h":
        x_min, x_max, y_min, y_max = compute_bar_axis_bounds(cell)
        max_v = max(1e-9, x_max)
        track_val = _resolve_track_ceiling(cell, orient, mode, x_max, y_max)
        cat_col_w = min(max((terminal_display_width(c) for c in cats), default=4) + 1, max(5, inner_w // 3))

        rows_out: list[str] = []
        for c_i, cat_name in enumerate(cats[:interior_h]):
            cat_bars = [b for b in placed if b.cat_index == c_i]
            tip_b = cat_bars[-1] if cat_bars else None
            lo_v = min(tip_b.val_v0, tip_b.val_v1) if tip_b else 0.0
            hi_v = max(tip_b.val_v0, tip_b.val_v1) if tip_b else 0.0
            col_hex = tip_b.color if tip_b else primary_accent

            sym_str = ""
            if tip_b and tip_b.icon_id and tip_b.icon_id in icons_map:
                raw_sym = str(icons_map[tip_b.icon_id].get("symbol", "")).strip()
                for ch_s in raw_sym:
                    if char_display_width(ch_s) > 0:
                        sym_str = f" {ch_s}"
                        break

            val_disp_s = _format_bar_tip_value(tip_b, prec_opt, unit_s) if tip_b else f"0{unit_s}"
            val_txt = f"{sym_str} {val_disp_s}"
            val_vis_w = terminal_display_width(val_txt)
            bar_avail = max(4, inner_w - cat_col_w - 2 - val_vis_w)

            start_c = max(0, min(bar_avail, int(round(max(0.0, min(1.0, lo_v / max_v)) * bar_avail))))
            end_ratio = max(0.0, min(1.0, hi_v / max_v))
            span_eighths = max(0, int(round(end_ratio * bar_avail * 8)) - start_c * 8)
            full_n, rem_8 = divmod(span_eighths, 8)
            bar_chars = ("█" * full_n) + (_H_BLOCKS[rem_8] if (start_c + full_n) < bar_avail and rem_8 > 0 else "")
            end_c = start_c + len(bar_chars)

            tr_end = (
                max(0, min(bar_avail, int(round(max(0.0, min(1.0, track_val / max_v)) * bar_avail))))
                if track_val is not None
                else 0
            )
            pre_tr = ("░" * start_c) if tr_end > 0 else (" " * start_c)
            post_tr_n = max(0, tr_end - end_c)
            post_tr = "░" * post_tr_n
            pad_after_bar = max(0, bar_avail - end_c - post_tr_n)

            # Fit category label to exact `cat_col_w` terminal columns
            cat_fit = ""
            used_cw = 0
            for ch_c in cat_name:
                w_c = char_display_width(ch_c)
                if used_cw + w_c > cat_col_w - 1:
                    break
                cat_fit += ch_c
                used_cw += w_c
            cat_padded = (" " * max(0, cat_col_w - 1 - used_cw)) + cat_fit + " "

            col_seq = _ansi_fg(col_hex, ansi, bold=True)
            tr_seq = _ansi_fg("#64748b", ansi, bold=False) if tr_end > 0 else ""
            line_s = (
                f"{c_lbl}{cat_padded}{c_border}│{bg_seq}"
                f"{tr_seq}{pre_tr}{col_seq}{bar_chars}{tr_seq}{post_tr}{bg_seq}{' ' * pad_after_bar}{c_lbl}{val_txt}"
            )
            rem_total = max(0, inner_w - terminal_display_width(line_s))
            rows_out.append(line_s + (" " * rem_total))

        while len(rows_out) < interior_h:
            rows_out.append(" " * inner_w)
        return rows_out[:interior_h]

    # Vertical Unicode eighth-block columns (`▁▂▃▄▅▆▇█`)
    _, _, y_min, y_max = compute_bar_axis_bounds(cell)
    top_v = max(1e-9, y_max)
    y_lbl_top = format_tick_number(y_max)
    y_lbl_bot = format_tick_number(max(0.0, y_min))
    y_col_w = min(max(len(y_lbl_top), len(y_lbl_bot)) + 2, max(6, inner_w // 4))
    canvas_w = max(4, inner_w - y_col_w - 1)
    right_pad = max(0, inner_w - y_col_w - canvas_w)
    canvas_h = max(2, interior_h - 2)

    grid_ch: list[list[tuple[str, str | None]]] = [
        [(" ", None) for _ in range(canvas_w)] for _ in range(canvas_h)
    ]
    n_cats = len(cats)
    slot_w = canvas_w / max(1, n_cats)

    for c_i in range(n_cats):
        cat_bars = [b for b in placed if b.cat_index == c_i]
        if not cat_bars:
            continue
        if mode == "grouped":
            sub_w = max(1.0, (slot_w * 0.76) / len(cat_bars))
            x_base = c_i * slot_w + slot_w * 0.12
            for s_idx, b in enumerate(cat_bars):
                c0_i = max(0, min(canvas_w - 1, int(round(x_base + s_idx * sub_w))))
                c1_i = max(c0_i + 1, min(canvas_w, int(round(x_base + (s_idx + 1) * sub_w))))
                ratio = max(0.0, min(1.0, b.display_value / top_v))
                eighths = int(round(ratio * canvas_h * 8))
                full_r, rem_r = divmod(eighths, 8)
                for rr in range(full_r):
                    ry = canvas_h - 1 - rr
                    if 0 <= ry < canvas_h:
                        for cc in range(c0_i, c1_i):
                            grid_ch[ry][cc] = ("█", b.color)
                if rem_r > 0 and full_r < canvas_h:
                    ry = canvas_h - 1 - full_r
                    if 0 <= ry < canvas_h:
                        for cc in range(c0_i, c1_i):
                            grid_ch[ry][cc] = (_V_BLOCKS[rem_r], b.color)
        else:
            c0_i = max(0, min(canvas_w - 1, int(round(c_i * slot_w + slot_w * 0.15))))
            c1_i = max(c0_i + 1, min(canvas_w, int(round((c_i + 1) * slot_w - slot_w * 0.15))))
            for b in cat_bars:
                r0 = int(round(max(0.0, min(1.0, b.val_v0 / top_v)) * canvas_h))
                r1 = int(round(max(0.0, min(1.0, b.val_v1 / top_v)) * canvas_h))
                for rr in range(r0, r1):
                    ry = canvas_h - 1 - rr
                    if 0 <= ry < canvas_h:
                        for cc in range(c0_i, c1_i):
                            grid_ch[ry][cc] = ("█", b.color)

    rows_out = []
    for r_idx in range(canvas_h):
        parts_r: list[str] = []
        last_c: str | None = None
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
            y_txt = y_lbl_top[: y_col_w - 1].rjust(y_col_w - 1)
            sp = "┤"
        elif r_idx == canvas_h - 1:
            y_txt = y_lbl_bot[: y_col_w - 1].rjust(y_col_w - 1)
            sp = "┤"
        else:
            y_txt = " " * (y_col_w - 1)
            sp = "│"
        rows_out.append(f"{c_lbl}{y_txt}{c_border}{sp}{bg_seq}{''.join(parts_r)}{' ' * right_pad}")

    rows_out.append(f"{' ' * (y_col_w - 1)}{c_border}└{'─' * canvas_w}{' ' * right_pad}")

    # Category labels row beneath X spine
    cat_row_chars = [" "] * canvas_w
    for c_i, cat_name in enumerate(cats):
        center_x = int(round((c_i + 0.5) * slot_w))
        lbl_trim = "".join(ch_c for ch_c in cat_name if char_display_width(ch_c) == 1)[: max(1, int(slot_w) - 1)]
        start_x = max(0, min(canvas_w - len(lbl_trim), center_x - len(lbl_trim) // 2))
        for k_ch, ch_c in enumerate(lbl_trim):
            if start_x + k_ch < canvas_w:
                cat_row_chars[start_x + k_ch] = ch_c
    rows_out.append(f"{' ' * y_col_w}{c_lbl}{''.join(cat_row_chars)}{' ' * right_pad}")

    while len(rows_out) < interior_h:
        rows_out.append(" " * inner_w)
    return rows_out[:interior_h]


register_chart_renderers(
    "bar",
    pillow=_render_bar_pillow,
    svg=_render_bar_svg,
    tui=_render_bar_tui,
)
