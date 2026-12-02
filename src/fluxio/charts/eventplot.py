"""Level-3 Parallel Event Raster & Burst-Rate Chart (`Visual` -> `Axis2D` -> `Eventplot`).

Designed for neuroscience spike rasters, SRE microservice incident timelines, logic analyzers,
and token/packet arrival streams:
- Named parallel lanes from 1D sequences, lists of sequences, `{label: timestamps}` dicts,
  live `f(t)` callables, or Python generators (`yield`).
- Subtle rounded lane rails (`track=True`) so silent gaps and active bursts read effortlessly.
- Optional pooled Gaussian KDE burst-rate envelope (`rate=True`, 64-point normalized PSTH header)
  highlighting global synchronization/burst peaks without overlapping individual ticks.
- Optional per-event `weights` + `cmap` severity coloring, `fx.Icon` lane badges, `fx.Threshold`
  markers/windows, and native `.get_data()` + `.switch(...)` lane-gliding choreography."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass
import html
import math
from typing import Any

from PIL import Image, ImageDraw

from ..icon import (
    Icon,
    draw_icon_on_pillow,
    render_icon_svg_markup,
    terminal_display_width,
)
from ..morph import MorphItem, MorphTimeline, resolve_switch_state
from ..theme import MONOSPACE_STACK, resolve_cell_style
from ..threshold import (
    render_thresholds_pillow_fills,
    render_thresholds_pillow_overlays,
    render_thresholds_svg_fills,
    render_thresholds_svg_overlays,
)
from .bar import (
    _expand_bar_icons,
    _mix_hex,
    _normalize_bar_icon,
    normalize_bar_orientation,
    normalize_bar_sort,
)
from .base import register_chart_renderers
from .braille import _ansi_fg
from .families import (
    FIELD_COLORMAPS,
    Axis2D,
    compute_axis_ticks,
    format_tick_number,
    normalize_legend_pos,
    pick_series_color,
    sample_field_colormap_hex,
)
from .plot import _draw_dashed_polyline_pillow, _truncate_text_pillow
from .scatter import _is_scalar_number


def _unpack_event_lanes(
    data: Any,
    labels: Sequence[str] | None,
    single_label: str,
) -> list[tuple[str, list[float]]]:
    """Normalize input `data` into `[(lane_label, raw_positions), ...]`."""
    if data is None:
        return []
    if isinstance(data, Mapping):
        out_map: list[tuple[str, list[float]]] = []
        for k, v in data.items():
            seq_v = v.tolist() if hasattr(v, "tolist") else (list(v) if isinstance(v, Iterable) and not isinstance(v, (str, bytes)) else [v])
            out_map.append((str(k), [float(x) for x in seq_v if _is_scalar_number(x) and math.isfinite(float(x))]))
        return out_map

    seq = data.tolist() if hasattr(data, "tolist") else list(data)
    if not seq:
        return []
    first = seq[0]
    if isinstance(first, Iterable) and not isinstance(first, (str, bytes)):
        out_multi: list[tuple[str, list[float]]] = []
        for idx, sub in enumerate(seq):
            sub_l = sub.tolist() if hasattr(sub, "tolist") else list(sub)
            lbl_i = (
                str(labels[idx])
                if (labels and idx < len(labels))
                else (single_label if (len(seq) == 1 and single_label) else f"Lane {idx + 1}")
            )
            out_multi.append((lbl_i, [float(x) for x in sub_l if _is_scalar_number(x) and math.isfinite(float(x))]))
        return out_multi

    lbl_one = str(labels[0]) if (labels and len(labels) >= 1) else (single_label or "Events")
    return [(lbl_one, [float(x) for x in seq if _is_scalar_number(x) and math.isfinite(float(x))])]


def _unpack_event_weights(
    weights: Any,
    lane_labels: Sequence[str],
) -> list[list[float] | None]:
    """Normalize optional `weights` to align per lane."""
    k = len(lane_labels)
    if weights is None or k == 0:
        return [None] * k
    if isinstance(weights, Mapping):
        out_m: list[list[float] | None] = []
        for lbl in lane_labels:
            wv = weights.get(lbl)
            if wv is None:
                out_m.append(None)
            else:
                seq_w = wv.tolist() if hasattr(wv, "tolist") else list(wv)
                out_m.append([float(x) if (_is_scalar_number(x) and math.isfinite(float(x))) else 0.0 for x in seq_w])
        return out_m

    seq = weights.tolist() if hasattr(weights, "tolist") else list(weights)
    if not seq:
        return [None] * k
    first = seq[0]
    if isinstance(first, Iterable) and not isinstance(first, (str, bytes)):
        out_seq: list[list[float] | None] = []
        for idx in range(k):
            if idx < len(seq) and seq[idx] is not None:
                sub_w = seq[idx].tolist() if hasattr(seq[idx], "tolist") else list(seq[idx])
                out_seq.append([float(x) if (_is_scalar_number(x) and math.isfinite(float(x))) else 0.0 for x in sub_w])
            else:
                out_seq.append(None)
        return out_seq

    flat = [float(x) if (_is_scalar_number(x) and math.isfinite(float(x))) else 0.0 for x in seq]
    if k == 1:
        return [flat]
    return [flat if idx == 0 else None for idx in range(k)]


def _expand_linelengths(raw_ll: Any, count: int, fallback: float = 0.68) -> list[float]:
    if count <= 0:
        return []
    if _is_scalar_number(raw_ll):
        v = max(0.12, min(0.96, float(raw_ll)))
        return [v] * count
    if isinstance(raw_ll, Sequence) and not isinstance(raw_ll, (str, bytes)) and raw_ll:
        return [
            max(0.12, min(0.96, float(raw_ll[i % len(raw_ll)])))
            if _is_scalar_number(raw_ll[i % len(raw_ll)])
            else fallback
            for i in range(count)
        ]
    return [fallback] * count


def _compute_burst_rate(
    lanes: Sequence[Mapping[str, Any]],
    dom_hint: tuple[float | None, float | None] = (None, None),
    n_grid: int = 64,
) -> tuple[list[float], list[float]]:
    """Compute a 64-point pooled Gaussian KDE burst-rate curve normalized to `[0.0 .. 1.0]`."""
    pooled: list[float] = []
    for ln in lanes:
        for p in ln.get("positions") or ():
            if isinstance(p, (int, float)) and math.isfinite(float(p)):
                pooled.append(float(p))
    if not pooled:
        return ([], [])
    pooled.sort()
    n = len(pooled)
    p_min, p_max = pooled[0], pooled[-1]
    raw_span = p_max - p_min if p_max > p_min else 1.0

    g_lo = float(dom_hint[0]) if dom_hint[0] is not None else (p_min - raw_span * 0.06)
    g_hi = float(dom_hint[1]) if dom_hint[1] is not None else (p_max + raw_span * 0.06)
    if g_hi <= g_lo:
        g_hi = g_lo + 1.0
    eff_span = g_hi - g_lo

    if n >= 2:
        mean_v = sum(pooled) / n
        std_v = math.sqrt(sum((v - mean_v) ** 2 for v in pooled) / max(1, n - 1))
        bw = 1.06 * std_v * (n ** -0.2) if std_v > 1e-9 else eff_span * 0.07
        bw = max(eff_span * 0.032, min(eff_span * 0.20, bw))
    else:
        bw = eff_span * 0.07

    inv_2bw2 = 0.5 / max(1e-12, bw * bw)
    gx = [g_lo + (g_hi - g_lo) * (i / max(1, n_grid - 1)) for i in range(n_grid)]
    gy: list[float] = []
    for xv in gx:
        acc = 0.0
        for pv in pooled:
            dz = xv - pv
            q = dz * dz * inv_2bw2
            if q < 18.0:
                acc += math.exp(-q)
        gy.append(acc)

    peak = max(gy, default=0.0)
    if peak <= 1e-12:
        return ([round(x, 6) for x in gx], [0.0] * n_grid)
    return ([round(x, 6) for x in gx], [round(v / peak, 6) for v in gy])


@dataclass
class _EventLaneEntry:
    uid: str
    label: str
    positions: list[float]
    weights: list[float] | None = None
    linelength: float = 0.68
    color: str | None = None
    icon_id: str | None = None


class Eventplot(Axis2D):
    """Parallel Event Raster & Burst-Rate chart (`Visual` -> `Axis2D` -> `Eventplot`)."""

    kind: str = "eventplot"

    def __init__(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        weights: Any = None,
        orientation: str = "h",
        linelength: float | Sequence[float] = 0.68,
        linewidth: float = 2.2,
        track: bool = True,
        rate: bool = False,
        sort: str | bool | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float = 0.90,
        label: str = "",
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
        legend: bool | str = False,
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
        self.default_linelength = (
            max(0.12, min(0.96, float(linelength))) if _is_scalar_number(linelength) else 0.68
        )
        self.linewidth = max(0.8, float(linewidth))
        self.track = bool(track)
        self.rate = bool(rate)
        self.sort = normalize_bar_sort(sort)
        self.alpha = max(0.10, min(1.0, float(alpha)))
        self.cmap = str(cmap).strip().lower() if cmap is not None else None
        if self.cmap is not None and self.cmap not in FIELD_COLORMAPS:
            raise ValueError(f"Invalid Eventplot cmap={cmap!r}. Expected one of {sorted(FIELD_COLORMAPS)}.")
        self.unit = str(unit)
        self.precision = precision

        self._lanes: list[_EventLaneEntry] = []
        self._icons: dict[str, Icon] = {}
        self._fn_source: Callable[[float], Any] | None = None
        self._iter_source: Iterator[Any] | None = None
        self._iter_cache: list[Any] = []
        self._iter_exhausted: bool = False
        self._step_cursor: int = 0
        self._dyn_color_raw: Any = color
        self._dyn_icon_raw: Any = icon
        self._dyn_linelength_raw: Any = linelength
        self._dyn_weights_raw: Any = weights
        self._dyn_labels: list[str] | None = list(labels) if labels is not None else None
        self._morph = MorphTimeline()
        self._mutation_version: int = 0

        if data is not None:
            self.eventplot(
                data,
                labels=labels,
                weights=weights,
                linelength=linelength,
                color=color,
                cmap=cmap,
                icon=icon,
                label=label,
            )

    def eventplot(
        self,
        data: Any,
        *,
        labels: Sequence[str] | None = None,
        weights: Any = None,
        orientation: str | None = None,
        linelength: float | Sequence[float] | None = None,
        linewidth: float | None = None,
        track: bool | None = None,
        rate: bool | None = None,
        sort: str | bool | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float | None = None,
        label: str = "",
        card_title: str | None = None,
        xlabel: str | None = None,
        ylabel: str | None = None,
    ) -> Eventplot:
        """Append one or more parallel event lanes to this `Eventplot` chart."""
        if orientation is not None:
            self.orientation = normalize_bar_orientation(orientation)
        if linewidth is not None:
            self.linewidth = max(0.8, float(linewidth))
        if track is not None:
            self.track = bool(track)
        if rate is not None:
            self.rate = bool(rate)
        if sort is not None:
            self.sort = normalize_bar_sort(sort)
        if alpha is not None:
            self.alpha = max(0.10, min(1.0, float(alpha)))
        if cmap is not None:
            ck = str(cmap).strip().lower()
            if ck not in FIELD_COLORMAPS:
                raise ValueError(f"Invalid Eventplot cmap={cmap!r}. Expected one of {sorted(FIELD_COLORMAPS)}.")
            self.cmap = ck
        if card_title:
            self.label = card_title
        if xlabel:
            self.xlabel = xlabel
        if ylabel:
            self.ylabel = ylabel

        if callable(data):
            self._fn_source = data
            self._dyn_color_raw = color if color is not None else self._dyn_color_raw
            self._dyn_icon_raw = icon if icon is not None else self._dyn_icon_raw
            if linelength is not None:
                self._dyn_linelength_raw = linelength
            if weights is not None:
                self._dyn_weights_raw = weights
            if labels is not None:
                self._dyn_labels = list(labels)
            return self

        if isinstance(data, Iterator):
            self._iter_source = data
            self._dyn_color_raw = color if color is not None else self._dyn_color_raw
            self._dyn_icon_raw = icon if icon is not None else self._dyn_icon_raw
            if linelength is not None:
                self._dyn_linelength_raw = linelength
            if weights is not None:
                self._dyn_weights_raw = weights
            if labels is not None:
                self._dyn_labels = list(labels)
            return self

        unpacked = _unpack_event_lanes(data, labels, label)
        k = len(unpacked)
        if k == 0:
            return self

        lane_names = [u[0] for u in unpacked]
        unpacked_w = _unpack_event_weights(weights, lane_names)
        ll_list = _expand_linelengths(
            linelength if linelength is not None else self.default_linelength,
            k,
            self.default_linelength,
        )

        base_idx = len(self._lanes)
        pal = (
            [str(c) for c in color]
            if (isinstance(color, Sequence) and not isinstance(color, str) and color)
            else None
        )
        single_c = str(color) if isinstance(color, str) else None
        def_ic = _normalize_bar_icon(icon, self._icons) if isinstance(icon, (Icon, str)) else None
        ic_list = _expand_bar_icons(icon, k, def_ic, self._icons)
        has_any_weights = any(w is not None for w in unpacked_w)

        for i, (ln_lbl, raw_pos) in enumerate(unpacked):
            w_raw = unpacked_w[i]
            if w_raw is not None and len(w_raw) >= len(raw_pos) and raw_pos:
                paired = sorted(zip(raw_pos, w_raw[: len(raw_pos)]), key=lambda pw: pw[0])
                pos_sorted = [round(pw[0], 6) for pw in paired]
                w_sorted: list[float] | None = [float(pw[1]) for pw in paired]
            else:
                pos_sorted = [round(p, 6) for p in sorted(raw_pos)]
                w_sorted = None

            if pal is not None:
                c_i: str | None = pal[i % len(pal)]
            elif single_c is not None:
                c_i = single_c
            elif self.cmap is not None and not has_any_weights:
                c_i = sample_field_colormap_hex(i / max(1, k - 1), self.cmap)
            else:
                c_i = None

            self._lanes.append(
                _EventLaneEntry(
                    uid=f"ev_{base_idx + i}_{ln_lbl}",
                    label=ln_lbl,
                    positions=pos_sorted,
                    weights=w_sorted,
                    linelength=ll_list[i],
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

    def _continuous_domain_hint(self) -> tuple[float | None, float | None]:
        if self.orientation == "h":
            lo = self.xmin if self.xmin is not None else (float(self.xlim[0]) if self.xlim and self.xlim[0] is not None else None)
            hi = self.xmax if self.xmax is not None else (float(self.xlim[1]) if self.xlim and self.xlim[1] is not None else None)
            return (lo, hi)
        lo = self.ymin if self.ymin is not None else (float(self.ylim[0]) if self.ylim and self.ylim[0] is not None else None)
        hi = self.ymax if self.ymax is not None else (float(self.ylim[1]) if self.ylim and self.ylim[1] is not None else None)
        return (lo, hi)

    def _compile_lanes_at(
        self,
        t: float = 0.0,
        step_index: int | None = None,
        *,
        total_budget: float | None = None,
        animated: bool = False,
    ) -> tuple[list[str], list[dict[str, Any]], list[float], list[float]]:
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

            unpacked = _unpack_event_lanes(raw_d, self._dyn_labels, "")
            k = len(unpacked)
            lane_names = [u[0] for u in unpacked]
            unpacked_w = _unpack_event_weights(self._dyn_weights_raw, lane_names)
            ll_list = _expand_linelengths(self._dyn_linelength_raw, k, self.default_linelength)
            pal = (
                [str(c) for c in self._dyn_color_raw]
                if (isinstance(self._dyn_color_raw, Sequence) and not isinstance(self._dyn_color_raw, str) and self._dyn_color_raw)
                else None
            )
            single_c = str(self._dyn_color_raw) if isinstance(self._dyn_color_raw, str) else None
            def_ic = _normalize_bar_icon(self._dyn_icon_raw, self._icons) if isinstance(self._dyn_icon_raw, (Icon, str)) else None
            ic_list = _expand_bar_icons(self._dyn_icon_raw, k, def_ic, self._icons)
            has_any_w = any(w is not None for w in unpacked_w)

            entries: list[_EventLaneEntry] = []
            for i, (ln_lbl, raw_pos) in enumerate(unpacked):
                w_raw = unpacked_w[i]
                if w_raw is not None and len(w_raw) >= len(raw_pos) and raw_pos:
                    paired = sorted(zip(raw_pos, w_raw[: len(raw_pos)]), key=lambda pw: pw[0])
                    pos_s = [round(pw[0], 6) for pw in paired]
                    w_s: list[float] | None = [float(pw[1]) for pw in paired]
                else:
                    pos_s = [round(p, 6) for p in sorted(raw_pos)]
                    w_s = None
                c_i = (
                    pal[i % len(pal)]
                    if pal
                    else (single_c or (sample_field_colormap_hex(i / max(1, k - 1), self.cmap) if (self.cmap and not has_any_w) else None))
                )
                entries.append(
                    _EventLaneEntry(
                        uid=f"ev_{i}_{ln_lbl}",
                        label=ln_lbl,
                        positions=pos_s,
                        weights=w_s,
                        linelength=ll_list[i],
                        color=c_i,
                        icon_id=ic_list[i],
                    )
                )
        else:
            entries = list(self._lanes)

        # Resolve global [w_lo, w_hi] across weighted lanes for consistent severity colormapping
        all_w = [wv for e in entries if e.weights for wv in e.weights]
        w_lo = min(all_w) if all_w else 0.0
        w_hi = max(all_w) if all_w else 1.0
        w_span = (w_hi - w_lo) if w_hi > w_lo else 1.0
        eff_cmap = self.cmap or "viridis"

        lanes_out: list[dict[str, Any]] = []
        for idx, e in enumerate(entries):
            ev_cols: list[str | None] | None = None
            if e.weights is not None and len(e.weights) == len(e.positions):
                ev_cols = [
                    sample_field_colormap_hex((wv - w_lo) / w_span if w_hi > w_lo else 0.5, eff_cmap)
                    for wv in e.weights
                ]
            lanes_out.append(
                {
                    "uid": e.uid,
                    "label": e.label,
                    "slot": float(idx),
                    "positions": list(e.positions),
                    "event_colors": ev_cols,
                    "linelength": round(float(e.linelength), 4),
                    "color": e.color,
                    "icon_id": e.icon_id,
                }
            )

        if self._morph.active and lanes_out:
            by_uid = {ln["uid"]: ln for ln in lanes_out}
            if animated or float(t) > 0.0:
                items_t, slots_t = self._morph.interpolate_at(t, total_budget=total_budget)
            else:
                items_t = [it.clone() for it in self._morph.keyframes[-1]]
                slots_t = [float(i) for i in range(len(items_t))]
            reordered: list[dict[str, Any]] = []
            for idx_m, (it_m, sl_m) in enumerate(zip(items_t, slots_t)):
                src_ln = dict(by_uid.get(it_m.uid, lanes_out[idx_m % len(lanes_out)]))
                src_ln["label"] = it_m.label
                src_ln["slot"] = float(sl_m)
                if it_m.color is not None:
                    src_ln["color"] = it_m.color
                if it_m.icon is not None:
                    src_ln["icon_id"] = it_m.icon
                reordered.append(src_ln)
            lanes_out = reordered
        elif self.sort is not None and len(lanes_out) > 1:
            desc = self.sort == "desc"
            lanes_out = sorted(lanes_out, key=lambda ln: len(ln["positions"]), reverse=desc)
            for idx_s, ln in enumerate(lanes_out):
                ln["slot"] = float(idx_s)

        cats = [str(ln["label"]) for ln in lanes_out]
        if self.rate:
            rx, ry = _compute_burst_rate(lanes_out, dom_hint=self._continuous_domain_hint(), n_grid=64)
        else:
            rx, ry = ([], [])
        return (cats, lanes_out, rx, ry)

    def get_data(self) -> list[MorphItem]:
        """Extract one event-count-sortable `MorphItem` per lane (`value = float(len(positions))`)."""
        _, lanes, _, _ = self._compile_lanes_at(t=0.0, step_index=0)
        return [
            MorphItem(
                uid=str(ln["uid"]),
                label=str(ln["label"]),
                value=float(len(ln["positions"])),
                color=ln.get("color"),
                icon=ln.get("icon_id"),
            )
            for ln in lanes
        ]

    def switch(
        self,
        swaps_or_items: Any,
        second_idx: int | None = None,
        *,
        step_duration: float | None = None,
    ) -> Eventplot:
        """Swap or reorder event lanes smoothly across slots (`(i, j)` or `sorted(ep.get_data(), reverse=True)`)."""
        if self._fn_source is not None or self._iter_source is not None:
            raise RuntimeError("Cannot call .switch() on a dynamic callable/generator Eventplot.")
        cur = self.get_data()
        if not cur:
            return self
        nxt = resolve_switch_state(cur, swaps_or_items, second_idx)
        self._morph.record(cur, nxt, step_duration=step_duration)
        by_uid = {e.uid: e for e in self._lanes}
        rebuilt: list[_EventLaneEntry] = []
        for it in nxt:
            if it.uid in by_uid:
                orig = by_uid[it.uid]
                rebuilt.append(
                    _EventLaneEntry(
                        uid=orig.uid,
                        label=it.label,
                        positions=orig.positions,
                        weights=orig.weights,
                        linelength=orig.linelength,
                        color=it.color if it.color is not None else orig.color,
                        icon_id=it.icon if it.icon is not None else orig.icon_id,
                    )
                )
        if rebuilt:
            self._lanes = rebuilt
        self._mutation_version += 1
        return self

    def evaluate_tick_update(self, t: float, step_index: int | None = None) -> dict[str, Any]:
        cats, lanes, rx, ry = self._compile_lanes_at(t=t, step_index=step_index, animated=True)
        return {
            "id": self.id,
            "categories": cats,
            "lanes": lanes,
            "rate_x": rx,
            "rate_y": ry,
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
            n_frames = max(2, int(round(bake_duration * fps)))
            frames = []
            for f_i in range(n_frames):
                f_cats, f_lanes, f_rx, f_ry = self._compile_lanes_at(
                    t=f_i / fps,
                    step_index=f_i,
                    total_budget=bake_duration,
                    animated=True,
                )
                frames.append(
                    {
                        "categories": f_cats,
                        "lanes": f_lanes,
                        "rate_x": f_rx,
                        "rate_y": f_ry,
                    }
                )
            cats = frames[0]["categories"]
            lanes = frames[0]["lanes"]
            rate_x = frames[0]["rate_x"]
            rate_y = frames[0]["rate_y"]
        else:
            cats, lanes, rate_x, rate_y = self._compile_lanes_at(t=t, step_index=step_index)

        used_icons: set[str] = set()
        for ln in lanes:
            if ln.get("icon_id"):
                used_icons.add(str(ln["icon_id"]))
        if frames:
            for fr in frames:
                for ln in fr["lanes"]:
                    if ln.get("icon_id"):
                        used_icons.add(str(ln["icon_id"]))

        icons_dict = {
            iid: self._icons[iid].to_dict()
            for iid in sorted(used_icons)
            if iid in self._icons
        }

        cell_tmp = {
            "orientation": self.orientation,
            "rate": self.rate,
            "categories": cats,
            "lanes": lanes,
            "rate_x": rate_x,
            "rate_y": rate_y,
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "thresholds": [],
        }
        bx0, bx1, by0, by1 = compute_eventplot_bounds(cell_tmp, self._thresholds)
        compiled_th = [th.compile_spec(bx0, bx1, by0, by1) for th in self._thresholds]

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": "eventplot",
            "orientation": self.orientation,
            "track": self.track,
            "rate": self.rate,
            "sort": self.sort,
            "linewidth": self.linewidth,
            "alpha": self.alpha,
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
            "icons": icons_dict,
            "thresholds": compiled_th,
            "categories": cats,
            "lanes": lanes,
            "rate_x": rate_x,
            "rate_y": rate_y,
            "frames": frames,
        }


def eventplot(
    data: Any = None,
    *,
    labels: Sequence[str] | None = None,
    weights: Any = None,
    orientation: str = "h",
    linelength: float | Sequence[float] = 0.68,
    linewidth: float = 2.2,
    track: bool = True,
    rate: bool = False,
    sort: str | bool | None = None,
    color: str | Sequence[str] | None = None,
    cmap: str | None = None,
    icon: Any = None,
    alpha: float = 0.90,
    label: str = "",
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
    legend: bool | str = False,
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    style: Mapping[str, Any] | None = None,
    size: tuple[int, int] = (840, 460),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
) -> Eventplot:
    """Functional alias creating a standalone `Eventplot` chart."""
    return Eventplot(
        data,
        labels=labels,
        weights=weights,
        orientation=orientation,
        linelength=linelength,
        linewidth=linewidth,
        track=track,
        rate=rate,
        sort=sort,
        color=color,
        cmap=cmap,
        icon=icon,
        alpha=alpha,
        label=label,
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


# --- Shared Bounds + Pillow, SVG & Terminal Renderers ---


def compute_eventplot_bounds(
    cell: Mapping[str, Any],
    raw_thresholds: Sequence[Any] = (),
) -> tuple[float, float, float, float]:
    orient = str(cell.get("orientation", "h"))
    lanes = list(cell.get("lanes") or ())
    n_lanes = max(1, len(lanes))
    show_rate = bool(cell.get("rate", False)) and bool(cell.get("rate_x"))
    has_icons = any(bool(ln.get("icon_id")) for ln in lanes)

    v_lo = float("inf")
    v_hi = float("-inf")
    for ln in lanes:
        for pv in ln.get("positions") or ():
            if isinstance(pv, (int, float)) and math.isfinite(float(pv)):
                v_lo = min(v_lo, float(pv))
                v_hi = max(v_hi, float(pv))
    if show_rate:
        for rxv in cell.get("rate_x") or ():
            if isinstance(rxv, (int, float)) and math.isfinite(float(rxv)):
                v_lo = min(v_lo, float(rxv))
                v_hi = max(v_hi, float(rxv))

    if not math.isfinite(v_lo) or not math.isfinite(v_hi):
        v_lo, v_hi = 0.0, 1.0
    elif v_hi <= v_lo:
        v_lo -= 1.0
        v_hi += 1.0

    span_v = v_hi - v_lo
    pad_lo = span_v * (0.16 if (has_icons and orient == "h") else 0.05)
    pad_hi = span_v * (0.16 if (has_icons and orient == "v") else 0.05)
    auto_v0 = v_lo - pad_lo
    auto_v1 = v_hi + pad_hi

    cat_lo = -0.58
    cat_hi = (n_lanes - 1) + (1.35 if show_rate else 0.58)

    x0 = auto_v0 if orient == "h" else cat_lo
    x1 = auto_v1 if orient == "h" else cat_hi
    y0 = cat_lo if orient == "h" else auto_v0
    y1 = cat_hi if orient == "h" else auto_v1

    for th in raw_thresholds:
        for hx, hy in th.bound_hints():
            if hx is not None and math.isfinite(hx):
                x0, x1 = min(x0, hx), max(x1, hx)
            if hy is not None and math.isfinite(hy):
                y0, y1 = min(y0, hy), max(y1, hy)
    for th_d in cell.get("thresholds") or ():
        for hx, hy in th_d.get("bound_hints") or ():
            if isinstance(hx, (int, float)) and math.isfinite(hx):
                x0, x1 = min(x0, float(hx)), max(x1, float(hx))
            if isinstance(hy, (int, float)) and math.isfinite(hy):
                y0, y1 = min(y0, float(hy)), max(y1, float(hy))

    xlim = cell.get("xlim")
    ylim = cell.get("ylim")
    if cell.get("xmin") is not None:
        x0 = float(cell["xmin"])
    elif xlim and xlim[0] is not None:
        x0 = float(xlim[0])
    if cell.get("xmax") is not None:
        x1 = float(cell["xmax"])
    elif xlim and xlim[1] is not None:
        x1 = float(xlim[1])

    if cell.get("ymin") is not None:
        y0 = float(cell["ymin"])
    elif ylim and ylim[0] is not None:
        y0 = float(ylim[0])
    if cell.get("ymax") is not None:
        y1 = float(cell["ymax"])
    elif ylim and ylim[1] is not None:
        y1 = float(ylim[1])

    if x1 <= x0:
        x1 = x0 + 1.0
    if y1 <= y0:
        y1 = y0 + 1.0
    return (x0, x1, y0, y1)


def _render_eventplot_pillow(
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
    orient = str(cell.get("orientation", "h"))
    show_track = bool(cell.get("track", True))
    show_rate = bool(cell.get("rate", False))
    lw = max(1, int(round(float(cell.get("linewidth", 2.2)) * s)))
    alpha = float(cell.get("alpha", 0.90))
    unit = str(cell.get("unit", ""))

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    lanes = list(cell.get("lanes") or ())
    n_lanes = len(lanes)
    rate_x = list(cell.get("rate_x") or ())
    rate_y = list(cell.get("rate_y") or ())
    thresholds = cell.get("thresholds") or []
    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()

    ink_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = cs["reverse_ink"] if is_rev else cs["text"]
    txt_op = float(cs["text_opacity"])

    f_hdr = load_font(int(round(14.0 * fscale * s)), bold=True, mono=is_mono)
    f_tick = load_font(int(round(11.0 * fscale * s)), bold=False, mono=is_mono)
    f_cat = load_font(int(round(11.5 * fscale * s)), bold=True, mono=is_mono)
    f_rate = load_font(int(round(9.5 * fscale * s)), bold=True, mono=True)
    f_axis = load_font(int(round(12.0 * fscale * s)), bold=True, mono=is_mono)

    pad_x = 20.0 * s
    if label:
        fit_hdr = _truncate_text_pillow(tdraw, label, f_hdr, cw - pad_x * 2.0)
        tdraw.text((pad_x, 13.0 * fscale * s), fit_hdr, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    x0, x1, y0, y1 = compute_eventplot_bounds(cell)
    eps_x = (x1 - x0) * 1e-6
    eps_y = (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 6, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 6, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]

    if orient == "h":
        max_left_w = min(
            118.0 * fscale * s,
            max((tdraw.textlength(str(ln["label"]), font=f_cat) for ln in lanes), default=32.0 * s),
        )
    else:
        max_left_w = max(
            (tdraw.textlength(f"{format_tick_number(t)}{unit}", font=f_tick) for t in y_ticks),
            default=26.0 * s,
        )

    top_pad = (36.0 if has_header else 14.0) * fscale * s
    bot_pad = (42.0 if xlabel else 26.0) * fscale * s
    ax_x = max_left_w + (36.0 if ylabel else 18.0) * fscale * s
    ax_y = top_pad
    ax_w = max(40.0 * s, cw - ax_x - 18.0 * s)
    ax_h = max(40.0 * s, ch - top_pad - bot_pad)

    def to_lx(xv: float) -> float:
        return ((xv - x0) / (x1 - x0)) * ax_w

    def to_ly(yv: float) -> float:
        return ax_h - ((yv - y0) / (y1 - y0)) * ax_h

    if cell.get("grid", True):
        g_col = rgba(ink_hex, 0.14)
        if orient == "h":
            for xt in x_ticks:
                px = ax_x + to_lx(xt)
                tdraw.line([(px, ax_y), (px, ax_y + ax_h)], fill=g_col, width=max(1, int(round(s))))
        else:
            for yt in y_ticks:
                py = ax_y + to_ly(yt)
                tdraw.line([(ax_x, py), (ax_x + ax_w, py)], fill=g_col, width=max(1, int(round(s))))

    pw_i = max(4, int(round(ax_w)))
    ph_i = max(4, int(round(ax_h)))
    plot_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
    if thresholds:
        plot_layer = render_thresholds_pillow_fills(plot_layer, thresholds, to_lx, to_ly, rgba)
    pdraw = ImageDraw.Draw(plot_layer)

    # 1. Optional pooled Burst-Rate Envelope in dedicated header/side strip
    if show_rate and len(rate_x) >= 2 and len(rate_x) == len(rate_y) and n_lanes >= 1:
        r_base = float(n_lanes - 1) + 0.44
        r_amp = 0.78
        rate_hex = cs["accent"]
        if orient == "h":
            base_py = to_ly(r_base)
            pdraw.line([(0.0, base_py), (ax_w, base_py)], fill=rgba(ink_hex, 0.22), width=max(1, int(round(s))))
            curve_pts = [(to_lx(float(rxv)), to_ly(r_base + float(ryv) * r_amp)) for rxv, ryv in zip(rate_x, rate_y)]
            poly_pts = [(curve_pts[0][0], base_py), *curve_pts, (curve_pts[-1][0], base_py)]
            pdraw.polygon(poly_pts, fill=rgba(rate_hex, 0.22))
            pdraw.line(curve_pts, fill=rgba(_mix_hex(rate_hex, "#ffffff", 0.18), 0.92), width=max(2, int(round(1.8 * s))))
        else:
            base_px = to_lx(r_base)
            pdraw.line([(base_px, 0.0), (base_px, ax_h)], fill=rgba(ink_hex, 0.22), width=max(1, int(round(s))))
            curve_pts = [(to_lx(r_base + float(ryv) * r_amp), to_ly(float(rxv))) for rxv, ryv in zip(rate_x, rate_y)]
            poly_pts = [(base_px, curve_pts[0][1]), *curve_pts, (base_px, curve_pts[-1][1])]
            pdraw.polygon(poly_pts, fill=rgba(rate_hex, 0.22))
            pdraw.line(curve_pts, fill=rgba(_mix_hex(rate_hex, "#ffffff", 0.18), 0.92), width=max(2, int(round(1.8 * s))))

    has_any_icons = any(bool(ln.get("icon_id") and ln.get("icon_id") in icons_map) for ln in lanes)
    ic_pad_px = 29.0 * fscale * s if has_any_icons else 6.0 * s

    # 2. Parallel Lanes (subtle track rails + raster event ticks + optional lane Icon)
    for idx, ln in enumerate(lanes):
        ln_col = str(ln.get("color") or "") or pick_series_color(None, idx, cs["accent"])
        raw_slot = float(ln.get("slot", idx))
        sc = float(n_lanes - 1) - raw_slot if orient == "h" else raw_slot
        hw = float(ln.get("linelength", 0.68)) * 0.5
        ev_cols = ln.get("event_colors")

        if show_track:
            rail_hw = hw * 0.78
            if orient == "h":
                ry0, ry1 = sorted((to_ly(sc + rail_hw), to_ly(sc - rail_hw)))
                rx0_r, rx1_r = ic_pad_px, max(ic_pad_px + 4.0, ax_w - 6.0 * s)
                rad_r = int(min(6.0 * s, max(1.0, (ry1 - ry0) * 0.45)))
                pdraw.rounded_rectangle(
                    [rx0_r, ry0, rx1_r, max(ry0 + 1.0, ry1)],
                    radius=rad_r,
                    fill=rgba(ink_hex, 0.06),
                    outline=rgba(ink_hex, 0.13),
                    width=max(1, int(round(0.9 * s))),
                )
            else:
                rx0_r, rx1_r = sorted((to_lx(sc - rail_hw), to_lx(sc + rail_hw)))
                ry0, ry1 = ic_pad_px, max(ic_pad_px + 4.0, ax_h - 6.0 * s)
                rad_r = int(min(6.0 * s, max(1.0, (rx1_r - rx0_r) * 0.45)))
                pdraw.rounded_rectangle(
                    [rx0_r, ry0, max(rx0_r + 1.0, rx1_r), ry1],
                    radius=rad_r,
                    fill=rgba(ink_hex, 0.06),
                    outline=rgba(ink_hex, 0.13),
                    width=max(1, int(round(0.9 * s))),
                )

        for ev_i, pv in enumerate(ln.get("positions") or ()):
            c_ev = (
                str(ev_cols[ev_i])
                if (isinstance(ev_cols, list) and ev_i < len(ev_cols) and ev_cols[ev_i])
                else ln_col
            )
            t_col = rgba(c_ev, alpha)
            if orient == "h":
                px = to_lx(float(pv))
                py0 = to_ly(sc + hw)
                py1 = to_ly(sc - hw)
                pdraw.line([(px, py0), (px, py1)], fill=t_col, width=lw)
            else:
                py = to_ly(float(pv))
                px0 = to_lx(sc - hw)
                px1 = to_lx(sc + hw)
                pdraw.line([(px0, py), (px1, py)], fill=t_col, width=lw)

        ic_id = ln.get("icon_id")
        if ic_id and ic_id in icons_map:
            ic_rad = 8.2 * fscale * s
            if orient == "h":
                draw_icon_on_pillow(plot_layer, icons_map[ic_id], 15.0 * fscale * s, to_ly(sc), ic_rad, ln_col)
            else:
                draw_icon_on_pillow(plot_layer, icons_map[ic_id], to_lx(sc), 15.0 * fscale * s, ic_rad, ln_col)

    if thresholds:
        render_thresholds_pillow_overlays(
            plot_layer, thresholds, to_lx, to_ly, rgba, load_font, fscale, s, is_mono, _draw_dashed_polyline_pillow
        )

    tdraw._image.alpha_composite(plot_layer, dest=(int(round(ax_x)), int(round(ax_y))))  # type: ignore[attr-defined]

    sp_col = rgba(ink_hex, 0.36)
    tdraw.line([(ax_x, ax_y), (ax_x, ax_y + ax_h), (ax_x + ax_w, ax_y + ax_h)], fill=sp_col, width=max(1, int(round(1.2 * s))))

    if orient == "h":
        for xt in x_ticks:
            tdraw.text(
                (ax_x + to_lx(xt), ax_y + ax_h + 7.0 * s),
                f"{format_tick_number(xt)}{unit}",
                fill=rgba(ink_hex, ink_op),
                font=f_tick,
                anchor="mt",
            )
        for idx, ln in enumerate(lanes):
            sc = float(n_lanes - 1) - float(ln.get("slot", idx))
            fit_c = _truncate_text_pillow(tdraw, str(ln["label"]), f_cat, max_left_w + 4.0 * s)
            tdraw.text((ax_x - 8.0 * s, ax_y + to_ly(sc)), fit_c, fill=rgba(txt_hex, 0.92), font=f_cat, anchor="rm")
        if show_rate and rate_x and n_lanes >= 1:
            r_mid = float(n_lanes - 1) + 0.80
            tdraw.text((ax_x - 8.0 * s, ax_y + to_ly(r_mid)), "RATE", fill=rgba(cs["accent"], 0.85), font=f_rate, anchor="rm")
    else:
        for yt in y_ticks:
            tdraw.text(
                (ax_x - 8.0 * s, ax_y + to_ly(yt)),
                f"{format_tick_number(yt)}{unit}",
                fill=rgba(ink_hex, ink_op),
                font=f_tick,
                anchor="rm",
            )
        slot_px_w = ax_w / max(1, n_lanes + (1 if show_rate else 0))
        for idx, ln in enumerate(lanes):
            sc = float(ln.get("slot", idx))
            fit_c = _truncate_text_pillow(tdraw, str(ln["label"]), f_cat, max(28.0 * s, slot_px_w - 6.0 * s))
            tdraw.text((ax_x + to_lx(sc), ax_y + ax_h + 7.0 * s), fit_c, fill=rgba(txt_hex, 0.92), font=f_cat, anchor="mt")
        if show_rate and rate_x and n_lanes >= 1:
            r_mid = float(n_lanes - 1) + 0.80
            tdraw.text((ax_x + to_lx(r_mid), ax_y + ax_h + 7.0 * s), "RATE", fill=rgba(cs["accent"], 0.85), font=f_rate, anchor="mt")

    if xlabel:
        tdraw.text((ax_x + ax_w * 0.5, ax_y + ax_h + 24.0 * fscale * s), xlabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.1)), font=f_axis, anchor="mt")


def _render_eventplot_svg(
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
    orient = str(cell.get("orientation", "h"))
    show_track = bool(cell.get("track", True))
    show_rate = bool(cell.get("rate", False))
    lw = float(cell.get("linewidth", 2.2))
    alpha = float(cell.get("alpha", 0.90))
    unit = str(cell.get("unit", ""))
    icons_map: dict[str, Any] = cell.get("icons") or {}

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    lanes = list(cell.get("lanes") or ())
    n_lanes = len(lanes)
    rate_x = list(cell.get("rate_x") or ())
    rate_y = list(cell.get("rate_y") or ())
    thresholds = cell.get("thresholds") or []
    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()
    ink_hex = html.escape(cs["reverse_ink"] if is_rev else cs["muted"])
    txt_hex = html.escape(cs["reverse_ink"] if is_rev else cs["text"])
    acc_hex = html.escape(cs["accent"])

    x0, x1, y0, y1 = compute_eventplot_bounds(cell)
    eps_x = (x1 - x0) * 1e-6
    eps_y = (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 6, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 6, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]

    left_pad = (82.0 if orient == "h" else (58.0 if ylabel else 46.0)) * fscale
    top_pad = (36.0 if has_header else 14.0) * fscale
    bot_pad = (42.0 if xlabel else 26.0) * fscale
    ax_x = rx + left_pad
    ax_y = ry + top_pad
    ax_w = max(40.0, rw - left_pad - 18.0)
    ax_h = max(40.0, rh - top_pad - bot_pad)

    def to_sx(xv: float) -> float:
        return ax_x + ((xv - x0) / (x1 - x0)) * ax_w

    def to_sy(yv: float) -> float:
        return ax_y + ax_h - ((yv - y0) / (y1 - y0)) * ax_h

    out: list[str] = []
    if label:
        out.append(
            f'  <text x="{rx + 20.0:.1f}" y="{ry + 24.0 * fscale:.1f}" fill="{txt_hex}" '
            f'font-family="{fam_esc}" font-size="{14.0 * fscale:.1f}" font-weight="700">{html.escape(label)}</text>'
        )

    if cell.get("grid", True):
        if orient == "h":
            for xt in x_ticks:
                px = to_sx(xt)
                out.append(f'  <line x1="{px:.2f}" y1="{ax_y:.2f}" x2="{px:.2f}" y2="{ax_y + ax_h:.2f}" stroke="{ink_hex}" stroke-opacity="0.14" stroke-width="1" />')
        else:
            for yt in y_ticks:
                py = to_sy(yt)
                out.append(f'  <line x1="{ax_x:.2f}" y1="{py:.2f}" x2="{ax_x + ax_w:.2f}" y2="{py:.2f}" stroke="{ink_hex}" stroke-opacity="0.14" stroke-width="1" />')

    if thresholds:
        out.extend(render_thresholds_svg_fills(thresholds, to_sx, to_sy))

    if show_rate and len(rate_x) >= 2 and len(rate_x) == len(rate_y) and n_lanes >= 1:
        r_base = float(n_lanes - 1) + 0.44
        r_amp = 0.78
        if orient == "h":
            base_sy = to_sy(r_base)
            pts = [(to_sx(float(rxv)), to_sy(r_base + float(ryv) * r_amp)) for rxv, ryv in zip(rate_x, rate_y)]
            area_d = f"M {pts[0][0]:.2f} {base_sy:.2f} " + " ".join(f"L {p[0]:.2f} {p[1]:.2f}" for p in pts) + f" L {pts[-1][0]:.2f} {base_sy:.2f} Z"
            line_d = f"M {pts[0][0]:.2f} {pts[0][1]:.2f} " + " ".join(f"L {p[0]:.2f} {p[1]:.2f}" for p in pts[1:])
            out.append(f'  <line x1="{ax_x:.2f}" y1="{base_sy:.2f}" x2="{ax_x + ax_w:.2f}" y2="{base_sy:.2f}" stroke="{ink_hex}" stroke-opacity="0.22" stroke-width="1" />')
            out.append(f'  <path d="{area_d}" fill="{acc_hex}" fill-opacity="0.22" />')
            out.append(f'  <path d="{line_d}" fill="none" stroke="{acc_hex}" stroke-width="1.8" stroke-linecap="round" />')
        else:
            base_sx = to_sx(r_base)
            pts = [(to_sx(r_base + float(ryv) * r_amp), to_sy(float(rxv))) for rxv, ryv in zip(rate_x, rate_y)]
            area_d = f"M {base_sx:.2f} {pts[0][1]:.2f} " + " ".join(f"L {p[0]:.2f} {p[1]:.2f}" for p in pts) + f" L {base_sx:.2f} {pts[-1][1]:.2f} Z"
            line_d = f"M {pts[0][0]:.2f} {pts[0][1]:.2f} " + " ".join(f"L {p[0]:.2f} {p[1]:.2f}" for p in pts[1:])
            out.append(f'  <line x1="{base_sx:.2f}" y1="{ax_y:.2f}" x2="{base_sx:.2f}" y2="{ax_y + ax_h:.2f}" stroke="{ink_hex}" stroke-opacity="0.22" stroke-width="1" />')
            out.append(f'  <path d="{area_d}" fill="{acc_hex}" fill-opacity="0.22" />')
            out.append(f'  <path d="{line_d}" fill="none" stroke="{acc_hex}" stroke-width="1.8" stroke-linecap="round" />')

    has_any_icons = any(bool(ln.get("icon_id") and ln.get("icon_id") in icons_map) for ln in lanes)
    ic_pad = 29.0 * fscale if has_any_icons else 6.0

    for idx, ln in enumerate(lanes):
        ln_col = str(ln.get("color") or "") or pick_series_color(None, idx, cs["accent"])
        raw_slot = float(ln.get("slot", idx))
        sc = float(n_lanes - 1) - raw_slot if orient == "h" else raw_slot
        hw = float(ln.get("linelength", 0.68)) * 0.5
        ev_cols = ln.get("event_colors")

        if show_track:
            rail_hw = hw * 0.78
            if orient == "h":
                ry0, ry1 = sorted((to_sy(sc + rail_hw), to_sy(sc - rail_hw)))
                rx0_r, rx1_r = ax_x + ic_pad, max(ax_x + ic_pad + 4.0, ax_x + ax_w - 6.0)
                out.append(
                    f'  <rect x="{rx0_r:.2f}" y="{ry0:.2f}" width="{rx1_r - rx0_r:.2f}" height="{max(1.0, ry1 - ry0):.2f}" '
                    f'rx="{min(6.0, (ry1 - ry0) * 0.45):.1f}" fill="{ink_hex}" fill-opacity="0.06" stroke="{ink_hex}" stroke-opacity="0.13" stroke-width="0.9" />'
                )
            else:
                rx0_r, rx1_r = sorted((to_sx(sc - rail_hw), to_sx(sc + rail_hw)))
                ry0, ry1 = ax_y + ic_pad, max(ax_y + ic_pad + 4.0, ax_y + ax_h - 6.0)
                out.append(
                    f'  <rect x="{rx0_r:.2f}" y="{ry0:.2f}" width="{max(1.0, rx1_r - rx0_r):.2f}" height="{ry1 - ry0:.2f}" '
                    f'rx="{min(6.0, (rx1_r - rx0_r) * 0.45):.1f}" fill="{ink_hex}" fill-opacity="0.06" stroke="{ink_hex}" stroke-opacity="0.13" stroke-width="0.9" />'
                )

        for ev_i, pv in enumerate(ln.get("positions") or ()):
            c_ev = (
                str(ev_cols[ev_i])
                if (isinstance(ev_cols, list) and ev_i < len(ev_cols) and ev_cols[ev_i])
                else ln_col
            )
            c_esc = html.escape(c_ev)
            if orient == "h":
                px = to_sx(float(pv))
                out.append(
                    f'  <line x1="{px:.2f}" y1="{to_sy(sc + hw):.2f}" x2="{px:.2f}" y2="{to_sy(sc - hw):.2f}" '
                    f'stroke="{c_esc}" stroke-opacity="{alpha:.2f}" stroke-width="{lw:.2f}" stroke-linecap="round" />'
                )
            else:
                py = to_sy(float(pv))
                out.append(
                    f'  <line x1="{to_sx(sc - hw):.2f}" y1="{py:.2f}" x2="{to_sx(sc + hw):.2f}" y2="{py:.2f}" '
                    f'stroke="{c_esc}" stroke-opacity="{alpha:.2f}" stroke-width="{lw:.2f}" stroke-linecap="round" />'
                )

        ic_id = ln.get("icon_id")
        if ic_id and ic_id in icons_map:
            ic_rad = 8.2 * fscale
            if orient == "h":
                out.append(render_icon_svg_markup(icons_map[ic_id], ax_x + 15.0 * fscale, to_sy(sc), ic_rad, ln_col))
            else:
                out.append(render_icon_svg_markup(icons_map[ic_id], to_sx(sc), ax_y + 15.0 * fscale, ic_rad, ln_col))

    if thresholds:
        out.extend(render_thresholds_svg_overlays(thresholds, to_sx, to_sy, ax_x, ax_y, ax_w, ax_h, fam_esc, fscale))

    out.append(f'  <path d="M {ax_x:.1f} {ax_y:.1f} L {ax_x:.1f} {ax_y + ax_h:.1f} L {ax_x + ax_w:.1f} {ax_y + ax_h:.1f}" fill="none" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1.2" />')
    if orient == "h":
        for xt in x_ticks:
            out.append(f'  <text x="{to_sx(xt):.1f}" y="{ax_y + ax_h + 15.0 * fscale:.1f}" text-anchor="middle" fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(xt) + unit)}</text>')
        for idx, ln in enumerate(lanes):
            sc = float(n_lanes - 1) - float(ln.get("slot", idx))
            out.append(f'  <text x="{ax_x - 7.0:.1f}" y="{to_sy(sc):.1f}" text-anchor="end" dominant-baseline="middle" fill="{txt_hex}" font-family="{fam_esc}" font-size="{11.0 * fscale:.1f}" font-weight="600">{html.escape(str(ln["label"]))}</text>')
        if show_rate and rate_x and n_lanes >= 1:
            r_mid = float(n_lanes - 1) + 0.80
            out.append(f'  <text x="{ax_x - 7.0:.1f}" y="{to_sy(r_mid):.1f}" text-anchor="end" dominant-baseline="middle" fill="{acc_hex}" font-family="{fam_esc}" font-size="{9.5 * fscale:.1f}" font-weight="700">RATE</text>')
    else:
        for yt in y_ticks:
            out.append(f'  <text x="{ax_x - 7.0:.1f}" y="{to_sy(yt):.1f}" text-anchor="end" dominant-baseline="middle" fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(yt) + unit)}</text>')
        for idx, ln in enumerate(lanes):
            sc = float(ln.get("slot", idx))
            out.append(f'  <text x="{to_sx(sc):.1f}" y="{ax_y + ax_h + 15.0 * fscale:.1f}" text-anchor="middle" fill="{txt_hex}" font-family="{fam_esc}" font-size="{11.0 * fscale:.1f}" font-weight="600">{html.escape(str(ln["label"]))}</text>')
    return out


_SPARK_BLOCKS = " ▁▂▃▄▅▆▇█"


def _render_eventplot_tui(
    cell: dict[str, Any],
    inner_w: int,
    interior_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(helpers.get("ansi", True))
    primary_accent = str(helpers.get("accent_hex", "#38bdf8"))
    cs = cell.get("resolved_style") or {"text": "#f8fafc", "muted": "#94a3b8", "accent": primary_accent}
    rst = "\x1b[0m" if ansi else ""
    unit = str(cell.get("unit", ""))
    show_track = bool(cell.get("track", True))
    show_rate = bool(cell.get("rate", False))

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    if label:
        hdr = f" {label}"[:inner_w]
        lines.append(f"{_ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}" if ansi else f"{hdr:<{inner_w}}")

    lanes = list(cell.get("lanes") or ())
    if not lanes:
        while len(lines) < interior_h:
            lines.append(" " * inner_w)
        return lines[:interior_h]

    x0, x1, y0, y1 = compute_eventplot_bounds(cell)
    v_lo, v_hi = (x0, x1) if cell.get("orientation", "h") == "h" else (y0, y1)
    span = max(1e-9, v_hi - v_lo)

    lbl_w = min(14, max((terminal_display_width(str(ln["label"])) for ln in lanes), default=6) + 1)
    cnt_strs = [str(len(ln.get("positions") or ())) for ln in lanes]
    cnt_w = max(3, max((len(s_c) for s_c in cnt_strs), default=2) + 1)
    track_w = max(10, inner_w - lbl_w - cnt_w - 3)

    def to_col(v: float) -> int:
        return max(0, min(track_w - 1, int(round(((v - v_lo) / span) * (track_w - 1)))))

    m_seq = _ansi_fg(cs["muted"], ansi)
    rate_x = list(cell.get("rate_x") or ())
    rate_y = list(cell.get("rate_y") or ())
    if show_rate and rate_x and len(rate_x) == len(rate_y) and len(lines) < interior_h - 2:
        spark_cols = [0.0] * track_w
        for rxv, ryv in zip(rate_x, rate_y):
            ci = to_col(float(rxv))
            spark_cols[ci] = max(spark_cols[ci], float(ryv))
        spark_s = "".join(_SPARK_BLOCKS[min(8, max(0, int(round(v * 8))))] for v in spark_cols)
        r_lbl = "RATE"[:lbl_w]
        pad_r = max(0, lbl_w - len(r_lbl))
        acc_seq = _ansi_fg(cs.get("accent", primary_accent), ansi, bold=True)
        if ansi:
            lines.append(f" {acc_seq}{r_lbl}{' ' * pad_r}{rst}│{acc_seq}{spark_s}{rst} {m_seq}{'pk':>{cnt_w}}{rst}")
        else:
            lines.append(f" {r_lbl}{' ' * pad_r}│{spark_s} {'pk':>{cnt_w}}"[:inner_w].ljust(inner_w))

    bg_ch = "─" if show_track else " "
    for idx, (ln, c_txt) in enumerate(zip(lanes, cnt_strs)):
        if len(lines) >= interior_h - 1:
            break
        ln_col = str(ln.get("color") or "") or pick_series_color(None, idx, primary_accent)
        c_seq = _ansi_fg(ln_col, ansi, bold=True)
        counts = [0] * track_w
        for pv in ln.get("positions") or ():
            counts[to_col(float(pv))] += 1
        chars = [("┃" if c >= 2 else ("│" if c == 1 else bg_ch)) for c in counts]

        raw_lbl = str(ln["label"])[:lbl_w]
        pad_l = max(0, lbl_w - terminal_display_width(raw_lbl))
        if ansi:
            row_s = f" {raw_lbl}{' ' * pad_l}│{c_seq}{''.join(chars)}{rst} {m_seq}{c_txt:>{cnt_w}}{rst}"
        else:
            row_s = f" {raw_lbl}{' ' * pad_l}│{''.join(chars)} {c_txt:>{cnt_w}}"[:inner_w].ljust(inner_w)
        lines.append(row_s)

    s_lo, s_hi = f"{format_tick_number(v_lo)}{unit}", f"{format_tick_number(v_hi)}{unit}"
    gap_sp = max(1, track_w - len(s_lo) - len(s_hi))
    foot = f"{'':>{lbl_w + 2}}{s_lo}{' ' * gap_sp}{s_hi}"[:inner_w]
    lines.append(f"{m_seq}{foot:<{inner_w}}{rst}" if ansi else f"{foot:<{inner_w}}")

    while len(lines) < interior_h:
        lines.append(" " * inner_w)
    return lines[:interior_h]


register_chart_renderers(
    "eventplot",
    pillow=_render_eventplot_pillow,
    svg=_render_eventplot_svg,
    tui=_render_eventplot_tui,
)
