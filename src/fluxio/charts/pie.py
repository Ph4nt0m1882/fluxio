"""Level-3 Modern Grafana-Style Pie & Donut Chart (`Visual` -> `Polar2D` -> `Pie`).

Features:
- Full Pie (`donut=False`) and Grafana Donut (`donut=True` / `inner_radius` / `wedge_width`) with live center KPI total.
- Crisp angular gap (`pad_angle`), rounded wedge corners (`corner_radius`), outer rim highlight (`gradient=True`), `explode` pop-outs, spider `callout=True` leader lines, and `fx.Icon` slice badges.
- **Zero-Teleportation Fluid Transitions**: modifying one or more values via `.update(...)`, `.switch(...)`, discontinuous `f(t)` callables, or generators smoothly shrinks/grows wedges so shrinking slices progressively expand remaining slices while preserving an exact 360° partition at every frame."""

from __future__ import annotations

import html
import math
from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from PIL import Image, ImageDraw

from ..icon import (
    Icon,
    draw_icon_on_pillow,
    render_icon_svg_markup,
)
from ..morph import MorphItem, MorphTimeline, _smoothstep01, resolve_switch_state
from ..theme import MONOSPACE_STACK, resolve_cell_style
from .bar import _expand_bar_icons, _mix_hex, _normalize_bar_icon, normalize_bar_sort
from .base import register_chart_renderers
from .braille import BrailleCanvas, _ansi_fg
from .families import (
    FIELD_COLORMAPS,
    Polar2D,
    format_number_value,
    pick_series_color,
    sample_field_colormap_hex,
)
from .plot import _truncate_text_pillow
from .scatter import _is_scalar_number

VALID_PIE_LABEL_MODES = ("percent", "value", "label", "label_percent", "none")
VALID_PIE_LEGEND_POS = ("right", "bottom", "top", "none")


def normalize_pie_label_mode(raw: str | bool | None) -> str:
    if raw is False or raw is None:
        return "none"
    if raw is True:
        return "percent"
    s = str(raw).strip().lower()
    if s in ("off", "false", ""):
        return "none"
    if s in ("pct", "%", "percent", "percentage"):
        return "percent"
    if s in ("val", "value", "values"):
        return "value"
    if s in ("lbl", "label", "labels", "name"):
        return "label"
    if s in ("all", "both", "label_percent", "label+percent"):
        return "label_percent"
    raise ValueError(
        f"Invalid Pie show_labels={raw!r}. Expected True, False, 'percent', 'value', 'label', 'label_percent', or 'none'."
    )


def normalize_pie_legend(raw: str | bool | None) -> str:
    if raw is False or raw is None:
        return "none"
    if raw is True:
        return "right"
    s = str(raw).strip().lower()
    if s in VALID_PIE_LEGEND_POS:
        return s
    if s == "false":
        return "none"
    raise ValueError(
        f"Invalid Pie legend={raw!r}. Expected True, False, 'right', 'bottom', 'top', or 'none'."
    )


def resolve_pie_inner_radius(
    donut: bool | float,
    inner_radius: float | None,
    wedge_width: float | None,
) -> float:
    if inner_radius is not None:
        return max(0.0, min(0.88, float(inner_radius)))
    if wedge_width is not None:
        w = max(0.12, min(1.0, float(wedge_width)))
        return round(max(0.0, min(0.88, 1.0 - w)), 4)
    if isinstance(donut, bool):
        return 0.58 if donut else 0.0
    if _is_scalar_number(donut):
        val = float(donut)
        return max(0.0, min(0.88, val)) if val > 0 else 0.0
    return 0.0


def _unpack_pie_inputs(
    data: Any,
    labels: Sequence[str] | None,
) -> list[tuple[str, float]]:
    """Unpack `{label: val}`, `[val, ...]`, or `[(label, val), ...]` into non-negative `(label, value)` pairs."""
    if data is None:
        return []
    if isinstance(data, Mapping):
        out_m: list[tuple[str, float]] = []
        for k, v in data.items():
            fv = float(v) if (_is_scalar_number(v) and math.isfinite(float(v))) else 0.0
            out_m.append((str(k), max(0.0, fv)))
        return out_m

    seq = data.tolist() if hasattr(data, "tolist") else list(data)
    if not seq:
        return []

    first = seq[0]
    if (
        isinstance(first, Sequence)
        and not isinstance(first, (str, bytes))
        and len(first) >= 2
        and isinstance(first[0], str)
    ):
        out_pairs: list[tuple[str, float]] = []
        for pair in seq:
            fv = float(pair[1]) if (_is_scalar_number(pair[1]) and math.isfinite(float(pair[1]))) else 0.0
            out_pairs.append((str(pair[0]), max(0.0, fv)))
        return out_pairs

    out_vals: list[tuple[str, float]] = []
    for idx, v in enumerate(seq):
        lbl = str(labels[idx]) if (labels is not None and idx < len(labels)) else f"Slice {idx + 1}"
        fv = float(v) if (_is_scalar_number(v) and math.isfinite(float(v))) else 0.0
        out_vals.append((lbl, max(0.0, fv)))
    return out_vals


def _expand_explode(
    raw_explode: Any,
    slice_labels: Sequence[str],
) -> list[float]:
    n = len(slice_labels)
    if n == 0 or raw_explode is None or raw_explode is False:
        return [0.0] * n
    if _is_scalar_number(raw_explode) and not isinstance(raw_explode, bool):
        v = max(0.0, min(0.35, float(raw_explode)))
        return [v] * n
    if isinstance(raw_explode, Mapping):
        return [
            max(0.0, min(0.35, float(raw_explode[lbl])))
            if (lbl in raw_explode and _is_scalar_number(raw_explode[lbl]))
            else 0.0
            for lbl in slice_labels
        ]
    if isinstance(raw_explode, Sequence) and not isinstance(raw_explode, (str, bytes)):
        seq = list(raw_explode)
        if not seq:
            return [0.0] * n
        return [
            max(0.0, min(0.35, float(seq[i % len(seq)])))
            if _is_scalar_number(seq[i % len(seq)])
            else 0.0
            for i in range(n)
        ]
    return [0.0] * n


def _format_slice_badge_text(
    label: str,
    val: float,
    share: float,
    mode: str,
    precision: int | None,
    unit: str,
) -> str:
    pct_val = share * 100.0
    if precision is not None and precision >= 0:
        pct_prec = precision
    elif 0.0 < pct_val < 10.0 and abs(pct_val - round(pct_val)) >= 0.05:
        pct_prec = 1
    else:
        pct_prec = 0
    pct_str = f"{pct_val:.{pct_prec}f}%"
    if mode == "percent":
        return pct_str
    if mode == "value":
        return f"{format_number_value(val, precision, '')}{unit}"
    if mode == "label":
        return label
    if mode == "label_percent":
        return f"{label} · {pct_str}"
    return ""


@dataclass
class _PieSliceEntry:
    uid: str
    label: str
    value: float
    explode: float = 0.0
    color: str | None = None
    icon_id: str | None = None


class Pie(Polar2D):
    """Grafana-style modern Pie & Donut chart with fluid value/angle morphing (`Visual` -> `Polar2D` -> `Pie`)."""

    kind: str = "pie"

    def __init__(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        donut: bool | float = False,
        inner_radius: float | None = None,
        wedge_width: float | None = None,
        start_angle: float = 90.0,
        clockwise: bool = True,
        pad_angle: float = 1.8,
        corner_radius: float = 5.0,
        explode: float | Sequence[float] | Mapping[str, float] | None = None,
        gradient: bool = True,
        linewidth: float = 1.8,
        show_labels: str | bool = "percent",
        callout: bool = False,
        center_label: str | None = None,
        center_value: str | bool | None = None,
        legend: str | bool = "right",
        sort: str | bool | None = None,
        transition_duration: float = 0.45,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float = 0.88,
        unit: str = "",
        precision: int | None = None,
        card_title: str = "",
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
            start_angle=start_angle,
            clockwise=clockwise,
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
        self.inner_radius = resolve_pie_inner_radius(donut, inner_radius, wedge_width)
        self.pad_angle = max(0.0, min(12.0, float(pad_angle)))
        self.corner_radius = max(0.0, min(18.0, float(corner_radius)))
        self.gradient = bool(gradient)
        self.linewidth = max(0.5, float(linewidth))
        self.show_labels = normalize_pie_label_mode(show_labels)
        self.callout = bool(callout)
        self.center_label = str(center_label) if center_label is not None else None
        self.center_value = center_value
        self.legend = normalize_pie_legend(legend)
        self.sort = normalize_bar_sort(sort)
        self.transition_duration = max(0.05, float(transition_duration))
        self.alpha = max(0.10, min(1.0, float(alpha)))
        self.cmap = str(cmap).strip().lower() if cmap is not None else None
        if self.cmap is not None and self.cmap not in FIELD_COLORMAPS:
            raise ValueError(
                f"Invalid Pie cmap={cmap!r}. Expected one of {sorted(FIELD_COLORMAPS)}."
            )
        self.unit = str(unit)
        self.precision = precision

        self._slices: list[_PieSliceEntry] = []
        self._icons: dict[str, Icon] = {}
        self._explode_raw: Any = explode
        self._fn_source: Callable[[float], Any] | None = None
        self._iter_source: Iterator[Any] | None = None
        self._iter_cache: list[Any] = []
        self._iter_exhausted: bool = False
        self._step_cursor: int = 0
        self._dyn_labels: list[str] | None = list(labels) if labels is not None else None
        self._dyn_color_raw: Any = color
        self._dyn_icon_raw: Any = icon

        # Jump-smoothing tracker for discontinuous callables / generators
        self._jump_prev_t: float | None = None
        self._jump_prev_raw: dict[str, float] | None = None
        self._jump_displayed: dict[str, float] = {}
        self._jump_from: dict[str, float] | None = None
        self._jump_to: dict[str, float] | None = None
        self._jump_t0: float = 0.0

        self._morph = MorphTimeline(step_duration=max(0.18, self.transition_duration))
        self._mutation_version: int = 0

        if data is not None:
            self.pie(
                data,
                labels=labels,
                explode=explode,
                color=color,
                cmap=cmap,
                icon=icon,
            )

    def _reset_jump_filter(self) -> None:
        self._jump_prev_t = None
        self._jump_prev_raw = None
        self._jump_displayed.clear()
        self._jump_from = None
        self._jump_to = None
        self._jump_t0 = 0.0

    def pie(
        self,
        data: Any,
        *,
        labels: Sequence[str] | None = None,
        donut: bool | float | None = None,
        inner_radius: float | None = None,
        wedge_width: float | None = None,
        explode: float | Sequence[float] | Mapping[str, float] | None = None,
        show_labels: str | bool | None = None,
        callout: bool | None = None,
        center_label: str | None = None,
        center_value: str | bool | None = None,
        legend: str | bool | None = None,
        sort: str | bool | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float | None = None,
        card_title: str | None = None,
    ) -> Pie:
        """Set or replace slices on this `Pie` chart."""
        if donut is not None or inner_radius is not None or wedge_width is not None:
            self.inner_radius = resolve_pie_inner_radius(
                donut if donut is not None else False,
                inner_radius,
                wedge_width,
            )
        if explode is not None:
            self._explode_raw = explode
        if show_labels is not None:
            self.show_labels = normalize_pie_label_mode(show_labels)
        if callout is not None:
            self.callout = bool(callout)
        if center_label is not None:
            self.center_label = str(center_label)
        if center_value is not None:
            self.center_value = center_value
        if legend is not None:
            self.legend = normalize_pie_legend(legend)
        if sort is not None:
            self.sort = normalize_bar_sort(sort)
        if alpha is not None:
            self.alpha = max(0.10, min(1.0, float(alpha)))
        if cmap is not None:
            ck = str(cmap).strip().lower()
            if ck not in FIELD_COLORMAPS:
                raise ValueError(
                    f"Invalid Pie cmap={cmap!r}. Expected one of {sorted(FIELD_COLORMAPS)}."
                )
            self.cmap = ck
        if card_title:
            self.label = card_title

        if callable(data):
            self._fn_source = data
            self._iter_source = None
            self._dyn_color_raw = color if color is not None else self._dyn_color_raw
            self._dyn_icon_raw = icon if icon is not None else self._dyn_icon_raw
            if labels is not None:
                self._dyn_labels = list(labels)
            self._reset_jump_filter()
            self._mutation_version += 1
            return self

        if isinstance(data, Iterator):
            self._iter_source = data
            self._fn_source = None
            self._iter_cache.clear()
            self._iter_exhausted = False
            self._step_cursor = 0
            self._dyn_color_raw = color if color is not None else self._dyn_color_raw
            self._dyn_icon_raw = icon if icon is not None else self._dyn_icon_raw
            if labels is not None:
                self._dyn_labels = list(labels)
            self._reset_jump_filter()
            self._mutation_version += 1
            return self

        if not isinstance(data, (Mapping, Iterable)) or isinstance(data, (str, bytes)):
            raise TypeError(
                "Pie expects a {label: value} dict, a sequence of values, a callable f(t), or a generator."
            )

        unpacked = _unpack_pie_inputs(data, labels)
        k = len(unpacked)
        slice_names = [u[0] for u in unpacked]
        expl_list = _expand_explode(self._explode_raw, slice_names)

        pal = (
            [str(c) for c in color]
            if (isinstance(color, Sequence) and not isinstance(color, str) and color)
            else None
        )
        single_c = str(color) if isinstance(color, str) else None
        def_ic = _normalize_bar_icon(icon, self._icons) if isinstance(icon, (Icon, str)) else None
        ic_list = _expand_bar_icons(icon, k, def_ic, self._icons)

        self._slices = []
        for i, (s_lbl, s_val) in enumerate(unpacked):
            if pal is not None:
                c_i: str | None = pal[i % len(pal)]
            elif single_c is not None:
                c_i = single_c
            elif self.cmap is not None:
                c_i = sample_field_colormap_hex(i / max(1, k - 1), self.cmap)
            else:
                c_i = None
            self._slices.append(
                _PieSliceEntry(
                    uid=f"pie_{i}_{s_lbl}",
                    label=s_lbl,
                    value=s_val,
                    explode=expl_list[i],
                    color=c_i,
                    icon_id=ic_list[i],
                )
            )

        self._morph.clear()
        self._mutation_version += 1
        return self

    @property
    def is_dynamic(self) -> bool:
        return self._fn_source is not None or self._iter_source is not None or self._morph.active

    @property
    def morph_duration(self) -> float:
        return self._morph.recommended_duration()

    def reset_cursor(self) -> None:
        self._step_cursor = 0
        self._reset_jump_filter()

    def get_data(self) -> list[MorphItem]:
        """Extract one value-sortable `MorphItem` per slice."""
        return [
            MorphItem(
                uid=s.uid,
                label=s.label,
                value=float(s.value),
                color=s.color,
                icon=s.icon_id,
            )
            for s in self._slices
        ]

    def update(
        self,
        new_data: Mapping[str, float] | Sequence[float],
        *,
        step_duration: float | None = None,
    ) -> Pie:
        """Fluidly update one or more slice values without angular teleportation.

        Shrinking a slice progressively expands all other slices at every intermediate frame
        so the total circle always equals an exact 360°.
        """
        if self._fn_source is not None or self._iter_source is not None:
            raise RuntimeError("Cannot call .update() on a dynamic callable/generator Pie.")
        if not self._slices:
            return self.pie(new_data)

        cur_items = self.get_data()
        nxt_items = [it.clone() for it in cur_items]
        eff_dur = step_duration if step_duration is not None else self.transition_duration

        if isinstance(new_data, Mapping):
            by_lbl = {it.label: idx for idx, it in enumerate(nxt_items)}
            for k_lbl, v_num in new_data.items():
                s_lbl = str(k_lbl)
                fv = max(0.0, float(v_num))
                if s_lbl in by_lbl:
                    nxt_items[by_lbl[s_lbl]].value = fv
                else:
                    uid_new = f"pie_{len(nxt_items)}_{s_lbl}"
                    # Start new slices at value 0.0 in the origin keyframe so they bloom open smoothly
                    cur_items.append(MorphItem(uid=uid_new, label=s_lbl, value=0.0))
                    nxt_items.append(MorphItem(uid=uid_new, label=s_lbl, value=fv))
                    self._slices.append(_PieSliceEntry(uid=uid_new, label=s_lbl, value=0.0))
        elif isinstance(new_data, Sequence) and not isinstance(new_data, (str, bytes)):
            vals = list(new_data)
            for idx, it in enumerate(nxt_items):
                if idx < len(vals) and _is_scalar_number(vals[idx]):
                    it.value = max(0.0, float(vals[idx]))
        else:
            raise TypeError("Pie.update(...) expects a `{label: value}` dict or a sequence of numeric values.")

        self._morph.record(cur_items, nxt_items, step_duration=eff_dur)
        by_uid = {s.uid: s for s in self._slices}
        for it in nxt_items:
            if it.uid in by_uid:
                by_uid[it.uid].value = float(it.value)
        self._mutation_version += 1
        return self

    def switch(
        self,
        swaps_or_items: Any,
        second_idx: int | None = None,
        *,
        step_duration: float | None = None,
    ) -> Pie:
        """Swap, sort, or update slices smoothly (`(i, j)`, `sorted(p.get_data(), reverse=True)`, or `{label: val}`)."""
        if self._fn_source is not None or self._iter_source is not None:
            raise RuntimeError("Cannot call .switch() on a dynamic callable/generator Pie.")
        cur = self.get_data()
        if not cur:
            return self
        eff_dur = step_duration if step_duration is not None else self.transition_duration
        nxt = resolve_switch_state(cur, swaps_or_items, second_idx)
        self._morph.record(cur, nxt, step_duration=eff_dur)

        by_uid = {s.uid: s for s in self._slices}
        rebuilt: list[_PieSliceEntry] = []
        for it in nxt:
            orig = by_uid.get(it.uid)
            rebuilt.append(
                _PieSliceEntry(
                    uid=it.uid,
                    label=it.label,
                    value=max(0.0, float(it.value)),
                    explode=orig.explode if orig is not None else 0.0,
                    color=it.color if it.color is not None else (orig.color if orig is not None else None),
                    icon_id=it.icon if it.icon is not None else (orig.icon_id if orig is not None else None),
                )
            )
        self._slices = rebuilt
        self._mutation_version += 1
        return self

    def _apply_jump_smoothing(
        self,
        entries: list[_PieSliceEntry],
        t: float,
        animated: bool,
    ) -> list[_PieSliceEntry]:
        """Detect sudden step discontinuities in `f(t)` / generators and glide values with `smoothstep`."""
        if not animated or not entries:
            return entries

        raw_map = {e.uid: max(0.0, float(e.value)) for e in entries}
        raw_sum = sum(raw_map.values()) or 1.0

        if self._jump_prev_t is None or t <= 1e-8 or t < self._jump_prev_t:
            self._jump_prev_t = float(t)
            self._jump_prev_raw = dict(raw_map)
            self._jump_displayed = dict(raw_map)
            self._jump_from = None
            self._jump_to = None
            return entries

        prev_raw = self._jump_prev_raw or raw_map
        prev_sum = sum(prev_raw.values()) or 1.0
        all_keys = set(raw_map) | set(prev_raw)
        max_share_jump = max(
            (abs(raw_map.get(k, 0.0) / raw_sum - prev_raw.get(k, 0.0) / prev_sum) for k in all_keys),
            default=0.0,
        )

        # Trigger a smoothstep tween whenever a single tick jumps by > 7% of the circle!
        if max_share_jump > 0.07:
            origin_t = self._jump_prev_t
            start_map = {
                k: self._jump_displayed.get(k, prev_raw.get(k, 0.0))
                for k in all_keys
            }
            self._jump_from = start_map
            self._jump_to = dict(raw_map)
            self._jump_t0 = origin_t

        self._jump_prev_t = float(t)
        self._jump_prev_raw = dict(raw_map)

        if self._jump_from is not None and self._jump_to is not None:
            elapsed = max(0.0, float(t) - self._jump_t0)
            if elapsed >= self.transition_duration:
                self._jump_from = None
                self._jump_to = None
                self._jump_displayed = dict(raw_map)
                return entries
            u = _smoothstep01(elapsed / self.transition_duration)
            smoothed: list[_PieSliceEntry] = []
            for e in entries:
                v0 = self._jump_from.get(e.uid, e.value)
                v1 = raw_map.get(e.uid, e.value)
                vt = max(0.0, v0 + (v1 - v0) * u)
                self._jump_displayed[e.uid] = vt
                smoothed.append(
                    _PieSliceEntry(
                        uid=e.uid,
                        label=e.label,
                        value=vt,
                        explode=e.explode,
                        color=e.color,
                        icon_id=e.icon_id,
                    )
                )
            return smoothed

        self._jump_displayed = dict(raw_map)
        return entries

    def _compile_slices_at(
        self,
        t: float = 0.0,
        step_index: int | None = None,
        *,
        total_budget: float | None = None,
        animated: bool = False,
    ) -> tuple[list[dict[str, Any]], float]:
        if self._fn_source is not None or self._iter_source is not None:
            if self._fn_source is not None:
                raw_d = self._fn_source(float(t))
            else:
                assert self._iter_source is not None
                idx_s = self._step_cursor if step_index is None else max(0, int(step_index))
                if step_index is None:
                    self._step_cursor += 1
                while len(self._iter_cache) <= idx_s and not self._iter_exhausted:
                    try:
                        self._iter_cache.append(next(self._iter_source))
                    except StopIteration:
                        self._iter_exhausted = True
                        break
                raw_d = self._iter_cache[min(idx_s, len(self._iter_cache) - 1)] if self._iter_cache else []

            unpacked = _unpack_pie_inputs(raw_d, self._dyn_labels)
            k = len(unpacked)
            s_names = [u[0] for u in unpacked]
            expl_l = _expand_explode(self._explode_raw, s_names)
            pal = (
                [str(c) for c in self._dyn_color_raw]
                if (isinstance(self._dyn_color_raw, Sequence) and not isinstance(self._dyn_color_raw, str) and self._dyn_color_raw)
                else None
            )
            single_c = str(self._dyn_color_raw) if isinstance(self._dyn_color_raw, str) else None
            def_ic = _normalize_bar_icon(self._dyn_icon_raw, self._icons) if isinstance(self._dyn_icon_raw, (Icon, str)) else None
            ic_l = _expand_bar_icons(self._dyn_icon_raw, k, def_ic, self._icons)

            entries: list[_PieSliceEntry] = []
            for i, (s_lbl, s_val) in enumerate(unpacked):
                c_i = (
                    pal[i % len(pal)]
                    if pal
                    else (single_c or (sample_field_colormap_hex(i / max(1, k - 1), self.cmap) if self.cmap else None))
                )
                entries.append(
                    _PieSliceEntry(
                        uid=f"pie_{i}_{s_lbl}",
                        label=s_lbl,
                        value=s_val,
                        explode=expl_l[i],
                        color=c_i,
                        icon_id=ic_l[i],
                    )
                )
            entries = self._apply_jump_smoothing(entries, t=float(t), animated=animated)
            slots_f = [float(i) for i in range(len(entries))]
        elif self._morph.active and self._slices:
            by_uid = {s.uid: s for s in self._slices}
            if animated or float(t) > 0.0:
                items_t, slots_f = self._morph.interpolate_at(t, total_budget=total_budget)
            else:
                items_t = [it.clone() for it in self._morph.keyframes[-1]]
                slots_f = [float(i) for i in range(len(items_t))]
            entries = []
            for it_m in items_t:
                orig = by_uid.get(it_m.uid)
                entries.append(
                    _PieSliceEntry(
                        uid=it_m.uid,
                        label=it_m.label,
                        value=max(0.0, float(it_m.value)),
                        explode=orig.explode if orig is not None else 0.0,
                        color=it_m.color if it_m.color is not None else (orig.color if orig is not None else None),
                        icon_id=it_m.icon if it_m.icon is not None else (orig.icon_id if orig is not None else None),
                    )
                )
        else:
            entries = list(self._slices)
            slots_f = [float(i) for i in range(len(entries))]

        if not self._morph.active and self.sort is not None and len(entries) > 1:
            desc = self.sort == "desc"
            entries = sorted(entries, key=lambda e: e.value, reverse=desc)
            slots_f = [float(i) for i in range(len(entries))]

        total_val = sum(max(0.0, e.value) for e in entries)
        n = len(entries)
        direction = -1.0 if self.clockwise else 1.0
        cur_deg = float(self.start_angle)

        slices_out: list[dict[str, Any]] = []
        for idx, e in enumerate(entries):
            v_pos = max(0.0, float(e.value))
            share = (v_pos / total_val) if total_val > 1e-12 else (1.0 / max(1, n))
            span_deg = 360.0 * share * direction
            end_deg = cur_deg + span_deg
            slices_out.append(
                {
                    "uid": e.uid,
                    "label": e.label,
                    "slot": round(float(slots_f[idx]), 5),
                    "value": round(v_pos, 6),
                    "share": round(share, 6),
                    "start_deg": round(cur_deg, 4),
                    "end_deg": round(end_deg, 4),
                    "explode": round(float(e.explode), 4),
                    "color": e.color,
                    "icon_id": e.icon_id,
                }
            )
            cur_deg = end_deg

        return (slices_out, round(total_val, 6))

    def evaluate_tick_update(self, t: float, step_index: int | None = None) -> dict[str, Any]:
        slices, total_val = self._compile_slices_at(t=t, step_index=step_index, animated=True)
        return {
            "id": self.id,
            "total": total_val,
            "slices": slices,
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
        resolved = resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
        frames: list[dict[str, Any]] | None = None

        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            self.reset_cursor()
            n_frames = max(2, round(bake_duration * fps))
            frames = []
            for f_i in range(n_frames):
                f_slices, f_tot = self._compile_slices_at(
                    t=f_i / fps,
                    step_index=f_i,
                    total_budget=bake_duration,
                    animated=True,
                )
                frames.append({"total": f_tot, "slices": f_slices})
            slices = frames[0]["slices"]
            total_val = frames[0]["total"]
        else:
            is_anim = float(t) > 0.0
            slices, total_val = self._compile_slices_at(
                t=t,
                step_index=step_index,
                animated=is_anim,
            )

        used_icons: set[str] = set()
        for sl in slices:
            if sl.get("icon_id"):
                used_icons.add(str(sl["icon_id"]))
        if frames:
            for fr in frames:
                for sl in fr["slices"]:
                    if sl.get("icon_id"):
                        used_icons.add(str(sl["icon_id"]))

        icons_dict = {
            iid: self._icons[iid].to_dict()
            for iid in sorted(used_icons)
            if iid in self._icons
        }

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": "pie",
            "inner_radius": self.inner_radius,
            "start_angle": self.start_angle,
            "clockwise": self.clockwise,
            "pad_angle": self.pad_angle,
            "corner_radius": self.corner_radius,
            "gradient": self.gradient,
            "linewidth": self.linewidth,
            "show_labels": self.show_labels,
            "callout": self.callout,
            "center_label": self.center_label,
            "center_value": self.center_value,
            "legend": self.legend,
            "sort": self.sort,
            "transition_duration": self.transition_duration,
            "alpha": self.alpha,
            "unit": self.unit,
            "precision": self.precision,
            "label": self.label,
            "color": None,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": resolved,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "icons": icons_dict,
            "total": total_val,
            "slices": slices,
            "frames": frames,
        }


def pie(
    data: Any = None,
    *,
    labels: Sequence[str] | None = None,
    donut: bool | float = False,
    inner_radius: float | None = None,
    wedge_width: float | None = None,
    start_angle: float = 90.0,
    clockwise: bool = True,
    pad_angle: float = 1.8,
    corner_radius: float = 5.0,
    explode: float | Sequence[float] | Mapping[str, float] | None = None,
    gradient: bool = True,
    linewidth: float = 1.8,
    show_labels: str | bool = "percent",
    callout: bool = False,
    center_label: str | None = None,
    center_value: str | bool | None = None,
    legend: str | bool = "right",
    sort: str | bool | None = None,
    transition_duration: float = 0.45,
    color: str | Sequence[str] | None = None,
    cmap: str | None = None,
    icon: Any = None,
    alpha: float = 0.88,
    unit: str = "",
    precision: int | None = None,
    card_title: str = "",
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    style: Mapping[str, Any] | None = None,
    size: tuple[int, int] = (840, 460),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
) -> Pie:
    """Functional alias creating a standalone Grafana-style `Pie` / Donut chart."""
    return Pie(
        data,
        labels=labels,
        donut=donut,
        inner_radius=inner_radius,
        wedge_width=wedge_width,
        start_angle=start_angle,
        clockwise=clockwise,
        pad_angle=pad_angle,
        corner_radius=corner_radius,
        explode=explode,
        gradient=gradient,
        linewidth=linewidth,
        show_labels=show_labels,
        callout=callout,
        center_label=center_label,
        center_value=center_value,
        legend=legend,
        sort=sort,
        transition_duration=transition_duration,
        color=color,
        cmap=cmap,
        icon=icon,
        alpha=alpha,
        unit=unit,
        precision=precision,
        card_title=card_title,
        description=description,
        title=title,
        subtitle=subtitle,
        theme=theme,
        style=style,
        size=size,
        fps=fps,
        toolbar=toolbar,
    )


# --- Geometry & Synchronized Headless Pillow / SVG / Terminal Renderers ---


def _polar_xy(cx: float, cy: float, r: float, deg: float) -> tuple[float, float]:
    rad = math.radians(deg)
    return (cx + r * math.cos(rad), cy - r * math.sin(rad))


def _sector_polygon_points(
    cx: float,
    cy: float,
    r_in: float,
    r_out: float,
    a0_deg: float,
    a1_deg: float,
    pad_deg: float,
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Compute `(full_polygon_pts, outer_arc_pts)` with symmetric angular gap `pad_deg`."""
    span = a1_deg - a0_deg
    abs_span = abs(span)
    if abs_span < 0.05:
        return ([], [])

    sign = 1.0 if span >= 0 else -1.0
    eff_pad = min(abs_span * 0.28, pad_deg) if abs_span < 359.5 else 0.0
    s_deg = a0_deg + sign * eff_pad * 0.5
    e_deg = a1_deg - sign * eff_pad * 0.5
    n_steps = max(14, int(abs(e_deg - s_deg) * 0.75))

    outer_pts = [
        _polar_xy(cx, cy, r_out, s_deg + (e_deg - s_deg) * (k / n_steps))
        for k in range(n_steps + 1)
    ]

    if r_in <= 1.0:
        # Push apex slightly outward along bisector when pad_deg > 0 so sharp tips don't pinch awkwardly
        mid_deg = 0.5 * (s_deg + e_deg)
        apex_off = (r_out * math.radians(eff_pad) * 0.42) if eff_pad > 0.1 else 0.0
        apex = _polar_xy(cx, cy, apex_off, mid_deg)
        return ([apex, *outer_pts], outer_pts)

    inner_pad_scale = min(2.4, r_out / max(8.0, r_in))
    eff_in_pad = min(abs_span * 0.34, eff_pad * inner_pad_scale)
    si_deg = a0_deg + sign * eff_in_pad * 0.5
    ei_deg = a1_deg - sign * eff_in_pad * 0.5
    inner_pts = [
        _polar_xy(cx, cy, r_in, ei_deg + (si_deg - ei_deg) * (k / n_steps))
        for k in range(n_steps + 1)
    ]
    return ([*outer_pts, *inner_pts], outer_pts)


def _relax_callout_ys(
    items: list[dict[str, Any]],
    y_min: float,
    y_max: float,
    min_gap: float,
) -> None:
    if len(items) <= 1:
        if items:
            items[0]["y"] = max(y_min, min(y_max, items[0]["y"]))
        return
    items.sort(key=lambda d: d["y"])
    items[0]["y"] = max(y_min, items[0]["y"])
    for i in range(1, len(items)):
        items[i]["y"] = max(items[i]["y"], items[i - 1]["y"] + min_gap)
    if items[-1]["y"] > y_max:
        items[-1]["y"] = y_max
        for i in range(len(items) - 2, -1, -1):
            if items[i]["y"] > items[i + 1]["y"] - min_gap:
                items[i]["y"] = max(y_min, items[i + 1]["y"] - min_gap)


def _resolve_center_kpi_texts(
    cell: Mapping[str, Any],
) -> tuple[str, str] | None:
    inner_r = float(cell.get("inner_radius", 0.0))
    c_val_cfg = cell.get("center_value")
    if inner_r < 0.32 or c_val_cfg is False:
        return None

    c_lbl_raw = cell.get("center_label")
    top_txt = str(c_lbl_raw).strip() if c_lbl_raw is not None else "TOTAL"
    if isinstance(c_val_cfg, str) and c_val_cfg.strip():
        main_txt = c_val_cfg.strip()
    else:
        tot = float(cell.get("total", 0.0))
        prec = cell.get("precision")
        unit = str(cell.get("unit", ""))
        main_txt = f"{format_number_value(tot, prec if isinstance(prec, int) else None, '')}{unit}"
    return (top_txt, main_txt)


def _render_pie_pillow(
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
    icons_map: dict[str, Any] = helpers.get("icons") or cell.get("icons") or {}
    is_mono = cs["variant"] == "text"
    is_rev = cs["variant"] == "reverse"

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    slices = list(cell.get("slices") or ())
    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    leg_pos = normalize_pie_legend(cell.get("legend", "right"))
    if not slices:
        leg_pos = "none"
    callout = bool(cell.get("callout", False))
    show_lbl_mode = normalize_pie_label_mode(cell.get("show_labels", "percent"))
    inner_ratio = float(cell.get("inner_radius", 0.0))
    pad_deg = float(cell.get("pad_angle", 1.8))
    alpha = float(cell.get("alpha", 0.88))
    gradient = bool(cell.get("gradient", True))
    lw = max(1, round(float(cell.get("linewidth", 1.8)) * s))
    unit = str(cell.get("unit", ""))
    prec = cell.get("precision") if isinstance(cell.get("precision"), int) else None
    has_icons = any(sl.get("icon_id") and str(sl["icon_id"]) in icons_map for sl in slices)

    txt_hex = cs["reverse_ink"] if is_rev else cs["text"]
    ink_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    txt_op = float(cs["text_opacity"])

    f_hdr = load_font(round(14.0 * fscale * s), bold=True, mono=is_mono)
    f_leg = load_font(round(11.5 * fscale * s), bold=True, mono=is_mono)
    f_leg_val = load_font(round(11.0 * fscale * s), bold=False, mono=True)
    f_pct = load_font(round(11.5 * fscale * s), bold=True, mono=is_mono)
    f_c_lbl = load_font(round(10.0 * fscale * s), bold=True, mono=is_mono)

    pad_x = 20.0 * s
    if label:
        fit_hdr = _truncate_text_pillow(tdraw, label, f_hdr, cw - pad_x * 2.0)
        tdraw.text((pad_x, 13.0 * fscale * s), fit_hdr, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    top_y = (38.0 if has_header else 14.0) * fscale * s
    bot_y = float(ch) - 14.0 * s
    left_x = pad_x
    right_x = float(cw) - pad_x

    # Reserve space for legend ('right', 'top', or 'bottom')
    eff_leg = leg_pos
    if eff_leg == "right" and (right_x - left_x) < 310.0 * s:
        eff_leg = "bottom"

    leg_box: tuple[float, float, float, float] | None = None
    if eff_leg == "right":
        leg_w = min((right_x - left_x) * 0.38, 195.0 * fscale * s)
        leg_box = (right_x - leg_w, top_y, leg_w, bot_y - top_y)
        right_x -= leg_w + 10.0 * s
    elif eff_leg == "bottom":
        cols_est = 2 if (right_x - left_x) < 420.0 * s else 3
        n_rows = max(1, math.ceil(len(slices) / cols_est))
        leg_h = n_rows * 20.0 * fscale * s + 6.0 * s
        leg_box = (left_x, bot_y - leg_h, right_x - left_x, leg_h)
        bot_y -= leg_h + 6.0 * s
    elif eff_leg == "top":
        cols_est = 2 if (right_x - left_x) < 420.0 * s else 3
        n_rows = max(1, math.ceil(len(slices) / cols_est))
        leg_h = n_rows * 20.0 * fscale * s + 6.0 * s
        leg_box = (left_x, top_y, right_x - left_x, leg_h)
        top_y += leg_h + 6.0 * s

    avail_w = max(48.0 * s, right_x - left_x)
    avail_h = max(48.0 * s, bot_y - top_y)
    cx = left_x + avail_w * 0.5
    cy = top_y + avail_h * 0.5

    max_expl = max((float(sl.get("explode", 0.0)) for sl in slices), default=0.0)
    margin_factor = 0.66 if callout else (0.78 if has_icons else 0.88)
    r_out = max(22.0 * s, min(avail_w * (0.40 if callout else 0.46), avail_h * 0.46) * margin_factor / (1.0 + max_expl))
    r_in = r_out * inner_ratio

    pie_layer = Image.new("RGBA", (cw, ch), (0, 0, 0, 0))
    pdraw = ImageDraw.Draw(pie_layer)

    callouts_left: list[dict[str, Any]] = []
    callouts_right: list[dict[str, Any]] = []
    slice_colors: list[str] = []

    for idx, sl in enumerate(slices):
        col = pick_series_color(sl.get("color"), idx, cs["accent"])
        slice_colors.append(col)
        a0 = float(sl.get("start_deg", 0.0))
        a1 = float(sl.get("end_deg", 0.0))
        mid_deg = 0.5 * (a0 + a1)
        expl_px = float(sl.get("explode", 0.0)) * r_out
        scx, scy = _polar_xy(cx, cy, expl_px, mid_deg)

        poly_pts, outer_arc = _sector_polygon_points(
            scx, scy, r_in, r_out, a0, a1, pad_deg if len(slices) > 1 else 0.0
        )
        if len(poly_pts) < 3:
            continue

        # Rich translucent Grafana body + smooth outer rim highlight (same opacity so Pillow never hollows alpha!)
        body_alpha = alpha * (0.86 if gradient else 0.94)
        pdraw.polygon(poly_pts, fill=rgba(col, body_alpha))

        if gradient and len(outer_arc) >= 2:
            band_in = max(r_in + 2.0 * s, r_out * 0.85)
            hi_poly, _ = _sector_polygon_points(
                scx, scy, band_in, r_out, a0, a1, pad_deg if len(slices) > 1 else 0.0
            )
            if len(hi_poly) >= 3:
                pdraw.polygon(hi_poly, fill=rgba(_mix_hex(col, "#ffffff", 0.14), min(1.0, body_alpha + 0.06)))
            rim_col = rgba(_mix_hex(col, "#ffffff", 0.28), min(1.0, alpha + 0.10))
            pdraw.line(outer_arc, fill=rim_col, width=lw, joint="curve")
        else:
            pdraw.line([*poly_pts, poly_pts[0]], fill=rgba(col, 1.0), width=max(1, lw - 1))

    # Draw icons & slice labels / callouts on top of wedges
    for idx, sl in enumerate(slices):
        col = slice_colors[idx]
        share = float(sl.get("share", 0.0))
        val = float(sl.get("value", 0.0))
        s_lbl = str(sl.get("label", ""))
        a0 = float(sl.get("start_deg", 0.0))
        a1 = float(sl.get("end_deg", 0.0))
        mid_deg = 0.5 * (a0 + a1)
        expl_px = float(sl.get("explode", 0.0)) * r_out
        scx, scy = _polar_xy(cx, cy, expl_px, mid_deg)

        ic_id = sl.get("icon_id")
        if ic_id and str(ic_id) in icons_map and share >= 0.03:
            ic_r_pos = r_out + (14.5 * fscale * s if not callout else -r_out * 0.24)
            ix, iy = _polar_xy(scx, scy, ic_r_pos, mid_deg)
            draw_icon_on_pillow(pie_layer, icons_map[str(ic_id)], ix, iy, 8.2 * fscale * s, col)
            pdraw = ImageDraw.Draw(pie_layer)

        if callout and share >= 0.035:
            p0 = _polar_xy(scx, scy, r_out + 3.0 * s, mid_deg)
            p1 = _polar_xy(scx, scy, r_out * 1.15, mid_deg)
            is_right = math.cos(math.radians(mid_deg)) >= 0.0
            txt_c = _format_slice_badge_text(
                s_lbl,
                val,
                share,
                "label_percent" if show_lbl_mode == "percent" else show_lbl_mode,
                prec,
                unit,
            )
            if txt_c:
                entry_c = {"p0": p0, "p1": p1, "y": p1[1], "text": txt_c, "color": col}
                if is_right:
                    callouts_right.append(entry_c)
                else:
                    callouts_left.append(entry_c)
        elif not callout and show_lbl_mode != "none" and share >= 0.065:
            badge_txt = _format_slice_badge_text(s_lbl, val, share, show_lbl_mode, prec, unit)
            if badge_txt:
                r_lbl = (r_in + r_out) * 0.50 if r_in > 2.0 else r_out * 0.63
                lx, ly = _polar_xy(scx, scy, r_lbl, mid_deg)
                tw = pdraw.textlength(badge_txt, font=f_pct)
                pw_b, ph_b = tw + 10.0 * s, 17.0 * fscale * s
                pdraw.rounded_rectangle(
                    [lx - pw_b * 0.5, ly - ph_b * 0.5, lx + pw_b * 0.5, ly + ph_b * 0.5],
                    radius=5.0 * s,
                    fill=rgba("#090d16", 0.72),
                    outline=rgba(col, 0.55),
                    width=max(1, round(0.9 * s)),
                )
                pdraw.text((lx, ly), badge_txt, fill=rgba("#f8fafc", 0.98), font=f_pct, anchor="mm")

    if callouts_right or callouts_left:
        min_gap_c = 17.0 * fscale * s
        _relax_callout_ys(callouts_right, top_y + 10.0 * s, bot_y - 10.0 * s, min_gap_c)
        _relax_callout_ys(callouts_left, top_y + 10.0 * s, bot_y - 10.0 * s, min_gap_c)
        for side_sign, group in ((1.0, callouts_right), (-1.0, callouts_left)):
            for c_it in group:
                x_end = cx + side_sign * (r_out * 1.24)
                y_end = float(c_it["y"])
                c_col = str(c_it["color"])
                pdraw.line(
                    [c_it["p0"], (c_it["p1"][0], y_end), (x_end, y_end)],
                    fill=rgba(c_col, 0.78),
                    width=max(1, round(1.3 * s)),
                )
                max_tw = max(36.0 * s, (right_x - x_end - 6.0 * s) if side_sign > 0 else (x_end - left_x - 6.0 * s))
                fit_t = _truncate_text_pillow(pdraw, str(c_it["text"]), f_leg, max_tw)
                pdraw.text(
                    (x_end + side_sign * 5.0 * s, y_end),
                    fit_t,
                    fill=rgba(txt_hex, 0.94),
                    font=f_leg,
                    anchor="lm" if side_sign > 0 else "rm",
                )

    # Donut Center KPI Total
    center_kpi = _resolve_center_kpi_texts(cell)
    if center_kpi is not None and r_in >= 18.0 * s:
        c_top, c_main = center_kpi
        max_hole_w = r_in * 1.56
        val_px = round(min(20.0 * fscale * s, r_in * 0.46))
        f_c_val = load_font(max(10, val_px), bold=True, mono=is_mono)
        while val_px > 11 and pdraw.textlength(c_main, font=f_c_val) > max_hole_w:
            val_px -= 2
            f_c_val = load_font(max(10, val_px), bold=True, mono=is_mono)
        if c_top:
            pdraw.text((cx, cy - val_px * 0.56), c_top, fill=rgba(ink_hex, 0.85), font=f_c_lbl, anchor="mm")
            pdraw.text((cx, cy + val_px * 0.28), c_main, fill=rgba(txt_hex, 0.98), font=f_c_val, anchor="mm")
        else:
            pdraw.text((cx, cy), c_main, fill=rgba(txt_hex, 0.98), font=f_c_val, anchor="mm")

    # Grafana Legend Table
    if leg_box is not None and slices:
        lx0, ly0, lw_b, lh_b = leg_box
        if eff_leg == "right":
            row_h = min(24.0 * fscale * s, max(16.0 * s, lh_b / max(1, len(slices))))
            start_ly = ly0 + max(0.0, (lh_b - row_h * len(slices)) * 0.5)
            for idx, sl in enumerate(slices):
                if idx * row_h > lh_b - 8.0 * s:
                    break
                ry_c = start_ly + (idx + 0.5) * row_h
                col = slice_colors[idx]
                ic_id = sl.get("icon_id")
                if ic_id and str(ic_id) in icons_map:
                    draw_icon_on_pillow(pie_layer, icons_map[str(ic_id)], lx0 + 7.0 * s, ry_c, 6.2 * fscale * s, col)
                    pdraw = ImageDraw.Draw(pie_layer)
                else:
                    r_dot = 4.6 * fscale * s
                    pdraw.ellipse([lx0 + 2.0 * s, ry_c - r_dot, lx0 + 2.0 * s + r_dot * 2, ry_c + r_dot], fill=rgba(col, 1.0))

                pct_s = f"{float(sl.get('share', 0.0)) * 100.0:.0f}%"
                pct_w = pdraw.textlength(pct_s, font=f_leg_val)
                lbl_max = max(28.0 * s, lw_b - 22.0 * s - pct_w)
                fit_l = _truncate_text_pillow(pdraw, str(sl.get("label", "")), f_leg, lbl_max)
                pdraw.text((lx0 + 16.0 * s, ry_c), fit_l, fill=rgba(txt_hex, 0.92), font=f_leg, anchor="lm")
                pdraw.text((lx0 + lw_b, ry_c), pct_s, fill=rgba(ink_hex, 0.92), font=f_leg_val, anchor="rm")
        else:
            cols_max = 2 if lw_b < 420.0 * s else 3
            cols_n = min(cols_max, max(1, len(slices)))
            col_w = lw_b / cols_n
            row_h = 19.0 * fscale * s
            for idx, sl in enumerate(slices):
                r_i, c_i = divmod(idx, cols_n)
                ix = lx0 + c_i * col_w + 4.0 * s
                iy = ly0 + (r_i + 0.5) * row_h
                col = slice_colors[idx]
                r_dot = 4.2 * fscale * s
                pdraw.ellipse([ix, iy - r_dot, ix + r_dot * 2, iy + r_dot], fill=rgba(col, 1.0))
                txt_item = f"{sl.get('label', '')} ({float(sl.get('share', 0.0)) * 100.0:.0f}%)"
                fit_i = _truncate_text_pillow(pdraw, txt_item, f_leg, col_w - 18.0 * s)
                pdraw.text((ix + 13.0 * s, iy), fit_i, fill=rgba(txt_hex, 0.92), font=f_leg, anchor="lm")

    tdraw._image.alpha_composite(pie_layer, dest=(0, 0))  # type: ignore[attr-defined]


def _render_pie_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    is_mono = cs["variant"] == "text"
    is_rev = cs["variant"] == "reverse"
    fam_esc = html.escape(MONOSPACE_STACK if is_mono else cs["font"], quote=True)
    mono_esc = html.escape(MONOSPACE_STACK, quote=True)
    icons_map: dict[str, Any] = cell.get("icons") or {}

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    slices = list(cell.get("slices") or ())
    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    leg_pos = normalize_pie_legend(cell.get("legend", "right")) if slices else "none"
    show_lbl_mode = normalize_pie_label_mode(cell.get("show_labels", "percent"))
    callout = bool(cell.get("callout", False))
    inner_ratio = float(cell.get("inner_radius", 0.0))
    pad_deg = float(cell.get("pad_angle", 1.8))
    alpha = float(cell.get("alpha", 0.88))
    lw = float(cell.get("linewidth", 1.8))
    unit = str(cell.get("unit", ""))
    prec = cell.get("precision") if isinstance(cell.get("precision"), int) else None

    txt_hex = html.escape(cs["reverse_ink"] if is_rev else cs["text"])
    ink_hex = html.escape(cs["reverse_ink"] if is_rev else cs["muted"])

    out: list[str] = []
    if label:
        out.append(
            f'  <text x="{rx + 20.0:.1f}" y="{ry + 24.0 * fscale:.1f}" fill="{txt_hex}" font-family="{fam_esc}" font-size="{14.0 * fscale:.1f}" font-weight="700">{html.escape(label)}</text>'
        )

    top_y = ry + (38.0 if has_header else 14.0) * fscale
    bot_y = ry + rh - 14.0
    left_x = rx + 20.0
    right_x = rx + rw - 20.0

    eff_leg = "bottom" if (leg_pos == "right" and (right_x - left_x) < 300.0) else leg_pos
    leg_x0 = right_x
    if eff_leg == "right":
        leg_w = min((right_x - left_x) * 0.36, 185.0 * fscale)
        leg_x0 = right_x - leg_w
        right_x -= leg_w + 10.0
    elif eff_leg == "bottom":
        bot_y -= 28.0 * fscale

    cx = 0.5 * (left_x + right_x)
    cy = 0.5 * (top_y + bot_y)
    max_expl = max((float(sl.get("explode", 0.0)) for sl in slices), default=0.0)
    r_out = max(20.0, min((right_x - left_x) * 0.42, (bot_y - top_y) * 0.42) * (0.76 if callout else 0.90) / (1.0 + max_expl))
    r_in = r_out * inner_ratio

    for idx, sl in enumerate(slices):
        col = pick_series_color(sl.get("color"), idx, cs["accent"])
        col_esc = html.escape(col)
        rim_esc = html.escape(_mix_hex(col, "#ffffff", 0.24))
        a0 = float(sl.get("start_deg", 0.0))
        a1 = float(sl.get("end_deg", 0.0))
        mid_deg = 0.5 * (a0 + a1)
        scx, scy = _polar_xy(cx, cy, float(sl.get("explode", 0.0)) * r_out, mid_deg)

        poly_pts, outer_arc = _sector_polygon_points(
            scx, scy, r_in, r_out, a0, a1, pad_deg if len(slices) > 1 else 0.0
        )
        if len(poly_pts) < 3:
            continue
        cmds = [f"M {poly_pts[0][0]:.2f} {poly_pts[0][1]:.2f}"] + [f"L {p[0]:.2f} {p[1]:.2f}" for p in poly_pts[1:]]
        out.append(
            f'  <path d="{" ".join(cmds)} Z" fill="{col_esc}" fill-opacity="{alpha * 0.86:.2f}" stroke="{rim_esc}" stroke-width="{lw:.2f}" stroke-linejoin="round" />'
        )
        if outer_arc:
            ic_id = sl.get("icon_id")
            if ic_id and str(ic_id) in icons_map and float(sl.get("share", 0.0)) >= 0.03:
                ix, iy = _polar_xy(scx, scy, r_out + 14.0 * fscale, mid_deg)
                out.append(render_icon_svg_markup(icons_map[str(ic_id)], ix, iy, 8.2 * fscale, col))

        share = float(sl.get("share", 0.0))
        if show_lbl_mode != "none" and share >= 0.065:
            b_txt = _format_slice_badge_text(str(sl.get("label", "")), float(sl.get("value", 0.0)), share, show_lbl_mode, prec, unit)
            if b_txt:
                r_lbl = (r_in + r_out) * 0.50 if r_in > 2.0 else r_out * 0.63
                lx, ly = _polar_xy(scx, scy, r_lbl, mid_deg)
                out.append(
                    f'  <text x="{lx:.1f}" y="{ly + 4.0 * fscale:.1f}" text-anchor="middle" fill="#f8fafc" font-family="{fam_esc}" font-size="{11.0 * fscale:.1f}" font-weight="700">{html.escape(b_txt)}</text>'
                )

    center_kpi = _resolve_center_kpi_texts(cell)
    if center_kpi is not None and r_in >= 18.0:
        c_top, c_main = center_kpi
        if c_top:
            out.append(
                f'  <text x="{cx:.1f}" y="{cy - 6.0 * fscale:.1f}" text-anchor="middle" fill="{ink_hex}" font-family="{fam_esc}" font-size="{9.5 * fscale:.1f}" font-weight="700">{html.escape(c_top)}</text>'
            )
        out.append(
            f'  <text x="{cx:.1f}" y="{cy + 10.0 * fscale:.1f}" text-anchor="middle" fill="{txt_hex}" font-family="{fam_esc}" font-size="{15.0 * fscale:.1f}" font-weight="700">{html.escape(c_main)}</text>'
        )

    if eff_leg == "right" and slices:
        row_h = min(22.0 * fscale, max(15.0, (bot_y - top_y) / max(1, len(slices))))
        start_ly = top_y + max(0.0, ((bot_y - top_y) - row_h * len(slices)) * 0.5)
        for idx, sl in enumerate(slices):
            col_esc = html.escape(pick_series_color(sl.get("color"), idx, cs["accent"]))
            ry_c = start_ly + (idx + 0.5) * row_h
            pct_s = f"{float(sl.get('share', 0.0)) * 100.0:.0f}%"
            out.append(f'  <circle cx="{leg_x0 + 6.0:.1f}" cy="{ry_c:.1f}" r="{4.2 * fscale:.1f}" fill="{col_esc}" />')
            out.append(
                f'  <text x="{leg_x0 + 16.0:.1f}" y="{ry_c + 4.0:.1f}" fill="{txt_hex}" font-family="{fam_esc}" font-size="{11.0 * fscale:.1f}" font-weight="600">{html.escape(str(sl.get("label", "")))}</text>'
            )
            out.append(
                f'  <text x="{rx + rw - 20.0:.1f}" y="{ry_c + 4.0:.1f}" text-anchor="end" fill="{ink_hex}" font-family="{mono_esc}" font-size="{10.5 * fscale:.1f}">{pct_s}</text>'
            )

    return out


def _angle_in_sweep(deg_pt: float, start_deg: float, end_deg: float) -> bool:
    span = end_deg - start_deg
    if abs(span) >= 359.99:
        return True
    if abs(span) <= 1e-6:
        return False
    if span < 0:
        # Clockwise: angles decrease from start_deg down to end_deg
        d = (start_deg - deg_pt) % 360.0
        return d <= abs(span) + 1e-6
    d = (deg_pt - start_deg) % 360.0
    return d <= span + 1e-6


def _render_pie_tui(
    cell: dict[str, Any],
    inner_w: int,
    interior_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(helpers.get("ansi", True))
    primary_accent = str(helpers.get("accent_hex", "#38bdf8"))
    cs = cell.get("resolved_style") or {"text": "#f8fafc", "muted": "#94a3b8"}
    rst = "\x1b[0m" if ansi else ""

    slices = list(cell.get("slices") or ())
    inner_ratio = float(cell.get("inner_radius", 0.0))
    pie_cw = max(8, min(inner_w // 2, (interior_h * 2) + 2))
    leg_cw = max(6, inner_w - pie_cw - 2)

    braille = BrailleCanvas(pie_cw, interior_h)
    dw, dh = pie_cw * 2, interior_h * 4
    cx, cy = (dw - 1) * 0.5, (dh - 1) * 0.5
    rx_d = max(2.0, dw * 0.46)
    ry_d = max(2.0, dh * 0.46)

    slice_cols = [pick_series_color(sl.get("color"), idx, primary_accent) for idx, sl in enumerate(slices)]

    for py in range(dh):
        ny = (cy - py) / ry_d
        for px in range(dw):
            nx = (px - cx) / rx_d
            dist = math.hypot(nx, ny)
            if dist > 1.0 or dist < inner_ratio:
                continue
            deg = math.degrees(math.atan2(ny, nx))
            for idx, sl in enumerate(slices):
                if _angle_in_sweep(deg, float(sl.get("start_deg", 0.0)), float(sl.get("end_deg", 0.0))):
                    braille.set_pixel(px, py, slice_cols[idx])
                    break

    b_rows = braille.render_rows(ansi=ansi)
    lines: list[str] = []
    for r_i in range(interior_h):
        left_part = b_rows[r_i] if r_i < len(b_rows) else (" " * pie_cw)
        if r_i < len(slices) and leg_cw >= 8:
            sl = slices[r_i]
            col_s = slice_cols[r_i]
            pct_txt = f"{float(sl.get('share', 0.0)) * 100.0:4.0f}%"
            lbl_avail = max(2, leg_cw - len(pct_txt) - 3)
            lbl_s = str(sl.get("label", ""))[:lbl_avail]
            pad_l = " " * max(1, leg_cw - 2 - len(lbl_s) - len(pct_txt))
            if ansi:
                right_part = (
                    f"{_ansi_fg(col_s, True, bold=True)}● {rst}"
                    f"{_ansi_fg(cs['text'], True)}{lbl_s}{rst}"
                    f"{pad_l}{_ansi_fg(cs['muted'], True)}{pct_txt}{rst}"
                )
            else:
                raw_r = f"● {lbl_s}{pad_l}{pct_txt}"
                right_part = f"{raw_r:<{leg_cw}}"
        else:
            right_part = " " * leg_cw
        lines.append(f"{left_part}  {right_part}")

    return lines[:interior_h]


register_chart_renderers(
    "pie",
    pillow=_render_pie_pillow,
    svg=_render_pie_svg,
    tui=_render_pie_tui,
)
