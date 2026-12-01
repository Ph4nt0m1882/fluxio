"""Level-3 Statistical Box-and-Whisker & Raincloud-Lite Chart (`Visual` -> `Axis2D` -> `Boxplot`).

Designed to fix Matplotlib's classic `boxplot` pain points out of the box:
- Luminous rounded `[Q1, Q3]` boxes with a high-contrast median bar & optional mean diamond (`showmeans=True`).
- Optional deterministic jittered sample strip (`points=True` / `jitter=True`) + $\\sqrt{N}$ proportional widths (`varwidth=True`) so bimodal or tiny-cohort distributions never masquerade as clean Gaussians.
- Accepts 1D samples, list of sample arrays, `{label: samples}` dicts, precomputed SQL/Prometheus quantile dicts (`q1`, `med`, `q3`, `whislo`, `whishi`), `f(t)` callables, and generators.
- Native `.get_data()` & `.switch(...)` slot-gliding choreography, `fx.Icon` logos, and `fx.Threshold` lines/zones."""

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
from ..theme import MONOSPACE_STACK, hex_to_rgb, resolve_cell_style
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
    format_number_value,
    format_tick_number,
    normalize_axis_limits,
    normalize_legend_pos,
    pick_series_color,
    sample_field_colormap_hex,
)
from .plot import _draw_dashed_polyline_pillow, _pack_legend_rows, _truncate_text_pillow
from .scatter import _is_scalar_number


def _quantile_sorted(sorted_vals: Sequence[float], q: float) -> float:
    n = len(sorted_vals)
    if n == 0:
        return 0.0
    if n == 1:
        return float(sorted_vals[0])
    pos = max(0.0, min(1.0, float(q))) * (n - 1)
    lo = int(math.floor(pos))
    hi = min(n - 1, lo + 1)
    frac = pos - lo
    return float(sorted_vals[lo]) + (float(sorted_vals[hi]) - float(sorted_vals[lo])) * frac


def _normalize_whis(whis: Any) -> tuple[str, float, float]:
    if whis is None:
        return ("iqr", 1.5, 1.5)
    if isinstance(whis, str):
        key = whis.strip().lower()
        if key in ("minmax", "range", "full", "all"):
            return ("pct", 0.0, 100.0)
        raise ValueError(f"Invalid whis={whis!r}. Expected float (e.g. 1.5), (lo_pct, hi_pct), or 'minmax'.")
    if _is_scalar_number(whis):
        w = max(0.0, float(whis))
        return ("iqr", w, w)
    if isinstance(whis, Sequence) and len(whis) == 2:
        p0, p1 = float(whis[0]), float(whis[1])
        if p0 > p1:
            p0, p1 = p1, p0
        return ("pct", max(0.0, p0), min(100.0, p1))
    raise ValueError(f"Invalid whis={whis!r}. Expected float, (lo_pct, hi_pct), or 'minmax'.")


def _is_precomputed_bxp_dict(obj: Any) -> bool:
    if not isinstance(obj, Mapping):
        return False
    keys = {str(k).lower() for k in obj.keys()}
    return bool(keys & {"med", "median", "p50", "q2"}) and bool(keys & {"q1", "p25", "q3", "p75"})


def _compile_box_from_precomputed(
    d: Mapping[str, Any],
    idx: int,
    fallback_label: str,
    uid_override: str | None = None,
) -> dict[str, Any]:
    norm = {str(k).lower(): v for k, v in d.items()}
    lbl = str(d.get("label", fallback_label or f"Group {idx + 1}"))
    med = float(norm.get("med", norm.get("median", norm.get("p50", norm.get("q2", 0.0)))))
    q1 = float(norm.get("q1", norm.get("p25", med)))
    q3 = float(norm.get("q3", norm.get("p75", med)))
    if q1 > q3:
        q1, q3 = q3, q1
    iqr = max(0.0, q3 - q1)
    whislo = float(norm.get("whislo", norm.get("min", norm.get("p5", q1))))
    whishi = float(norm.get("whishi", norm.get("max", norm.get("p95", q3))))
    mean_v = float(norm.get("mean", med))
    n_cnt = max(1, int(norm.get("n", norm.get("count", 30))))
    ci_half = 1.57 * iqr / math.sqrt(max(1, n_cnt))
    cilo = float(norm.get("cilo", med - ci_half))
    cihi = float(norm.get("cihi", med + ci_half))
    raw_fliers = [float(v) for v in (norm.get("fliers") or ()) if _is_scalar_number(v) and math.isfinite(float(v))]
    flier_cnt = int(norm.get("flier_count", len(raw_fliers)))
    if len(raw_fliers) > 160:
        s_fl = sorted(raw_fliers)
        stride = max(1, len(s_fl) // 158)
        raw_fliers = [s_fl[0], *s_fl[1:-1:stride][:158], s_fl[-1]]

    return {
        "uid": uid_override or str(d.get("uid", f"bx_{idx}_{lbl}")),
        "label": lbl,
        "slot": float(idx),
        "n": n_cnt,
        "q1": round(q1, 6),
        "med": round(med, 6),
        "q3": round(q3, 6),
        "mean": round(mean_v, 6),
        "whislo": round(min(q1, whislo), 6),
        "whishi": round(max(q3, whishi), 6),
        "cilo": round(cilo, 6),
        "cihi": round(cihi, 6),
        "fliers": [round(f, 6) for f in raw_fliers],
        "flier_count": flier_cnt,
        "jitter_pts": [],
    }


def _compile_box_from_samples(
    raw_seq: Iterable[Any],
    idx: int,
    label: str,
    whis_spec: tuple[str, float, float],
    want_points: bool,
    uid_override: str | None = None,
) -> dict[str, Any]:
    arr = sorted(float(v) for v in raw_seq if _is_scalar_number(v) and math.isfinite(float(v)))
    n = len(arr)
    eff_lbl = label or f"Group {idx + 1}"
    uid = uid_override or f"bx_{idx}_{eff_lbl}"
    if n == 0:
        return {
            "uid": uid,
            "label": eff_lbl,
            "slot": float(idx),
            "n": 0,
            "q1": 0.0,
            "med": 0.0,
            "q3": 0.0,
            "mean": 0.0,
            "whislo": 0.0,
            "whishi": 0.0,
            "cilo": 0.0,
            "cihi": 0.0,
            "fliers": [],
            "flier_count": 0,
            "jitter_pts": [],
        }

    q1 = _quantile_sorted(arr, 0.25)
    med = _quantile_sorted(arr, 0.50)
    q3 = _quantile_sorted(arr, 0.75)
    iqr = max(0.0, q3 - q1)
    mean_v = sum(arr) / n

    w_mode, w_a, w_b = whis_spec
    if w_mode == "iqr":
        lo_fence = q1 - w_a * iqr
        hi_fence = q3 + w_b * iqr
        inside_lo = [v for v in arr if v >= lo_fence - 1e-12]
        inside_hi = [v for v in arr if v <= hi_fence + 1e-12]
        whislo = inside_lo[0] if inside_lo else q1
        whishi = inside_hi[-1] if inside_hi else q3
    else:
        whislo = min(q1, _quantile_sorted(arr, w_a / 100.0))
        whishi = max(q3, _quantile_sorted(arr, w_b / 100.0))

    fliers_all = [v for v in arr if v < whislo - 1e-12 or v > whishi + 1e-12]
    flier_cnt = len(fliers_all)
    if flier_cnt > 160:
        stride = max(1, flier_cnt // 158)
        fliers_keep = [fliers_all[0], *fliers_all[1:-1:stride][:158], fliers_all[-1]]
    else:
        fliers_keep = fliers_all

    ci_half = 1.57 * iqr / math.sqrt(n)
    cilo = med - ci_half
    cihi = med + ci_half

    jitter_pts: list[list[float]] = []
    if want_points:
        if n <= 180:
            chosen = arr
        else:
            chosen = [arr[int(round(i * (n - 1) / 179.0))] for i in range(180)]
        for j_i, yv in enumerate(chosen):
            u_off = ((j_i * 0.618033988749895 + idx * 0.31 + 0.19) % 1.0) * 2.0 - 1.0
            jitter_pts.append([round(u_off, 4), round(yv, 6)])

    return {
        "uid": uid,
        "label": eff_lbl,
        "slot": float(idx),
        "n": n,
        "q1": round(q1, 6),
        "med": round(med, 6),
        "q3": round(q3, 6),
        "mean": round(mean_v, 6),
        "whislo": round(whislo, 6),
        "whishi": round(whishi, 6),
        "cilo": round(cilo, 6),
        "cihi": round(cihi, 6),
        "fliers": [round(f, 6) for f in fliers_keep],
        "flier_count": flier_cnt,
        "jitter_pts": jitter_pts,
    }


def _unpack_boxplot_groups(
    data: Any,
    labels: Sequence[str] | None,
    single_label: str,
) -> list[tuple[str, Any]]:
    """Normalize input `data` into `[(group_label, samples_or_bxp_dict), ...]`."""
    if data is None:
        return []
    if _is_precomputed_bxp_dict(data):
        lbl0 = str(data.get("label", single_label or (labels[0] if labels else "Dist 1")))
        return [(lbl0, data)]
    if isinstance(data, Mapping):
        return [(str(k), v) for k, v in data.items()]
    seq = data.tolist() if hasattr(data, "tolist") else list(data)
    if not seq:
        return []
    first = seq[0]
    if _is_precomputed_bxp_dict(first):
        out_bxp: list[tuple[str, Any]] = []
        for idx, item in enumerate(seq):
            fb = labels[idx] if (labels and idx < len(labels)) else (single_label if len(seq) == 1 else f"Group {idx + 1}")
            lbl_i = str(item.get("label", fb)) if isinstance(item, Mapping) else fb
            out_bxp.append((lbl_i, item))
        return out_bxp
    if isinstance(first, Iterable) and not isinstance(first, (str, bytes)):
        out_multi: list[tuple[str, Any]] = []
        for idx, sub in enumerate(seq):
            lbl_i = str(labels[idx]) if (labels and idx < len(labels)) else (single_label if (len(seq) == 1 and single_label) else f"Group {idx + 1}")
            out_multi.append((lbl_i, list(sub)))
        return out_multi
    lbl_one = str(labels[0]) if (labels and len(labels) >= 1) else (single_label or "Distribution")
    return [(lbl_one, [float(v) for v in seq if _is_scalar_number(v)])]


@dataclass
class _BoxGroupEntry:
    uid: str
    label: str
    raw_source: Any  # list[float] | bxp Mapping
    color: str | None = None
    icon_id: str | None = None


class Boxplot(Axis2D):
    """Statistical Box-and-Whisker & Raincloud-Lite chart (`Visual` -> `Axis2D` -> `Boxplot`)."""

    kind: str = "boxplot"

    def __init__(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        whis: float | tuple[float, float] | str = 1.5,
        notch: bool = False,
        showmeans: bool = False,
        showfliers: bool = True,
        points: bool = False,
        jitter: bool | None = None,
        varwidth: bool = False,
        gradient: bool = True,
        orientation: str = "v",
        sort: str | bool | None = None,
        width: float = 0.52,
        box_radius: float = 5.0,
        linewidth: float = 1.8,
        alpha: float = 0.86,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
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
        self.whis = whis
        self._whis_spec = _normalize_whis(whis)
        self.notch = bool(notch)
        self.showmeans = bool(showmeans)
        self.showfliers = bool(showfliers)
        self.points = bool(jitter) if jitter is not None else bool(points)
        self.varwidth = bool(varwidth)
        self.gradient = bool(gradient)
        self.orientation = normalize_bar_orientation(orientation)
        self.sort = normalize_bar_sort(sort)
        self.box_width = max(0.14, min(0.90, float(width)))
        self.box_radius = max(0.0, float(box_radius))
        self.linewidth = max(0.8, float(linewidth))
        self.alpha = max(0.10, min(1.0, float(alpha)))
        self.cmap = str(cmap).strip().lower() if cmap is not None else None
        if self.cmap is not None and self.cmap not in FIELD_COLORMAPS:
            raise ValueError(f"Invalid Boxplot cmap={cmap!r}. Expected one of {sorted(FIELD_COLORMAPS)}.")
        self.unit = str(unit)
        self.precision = precision

        self._groups: list[_BoxGroupEntry] = []
        self._icons: dict[str, Icon] = {}
        self._fn_source: Callable[[float], Any] | None = None
        self._iter_source: Iterator[Any] | None = None
        self._iter_cache: list[Any] = []
        self._iter_exhausted: bool = False
        self._step_cursor: int = 0
        self._dyn_color_raw: Any = color
        self._dyn_icon_raw: Any = icon
        self._dyn_labels: list[str] | None = list(labels) if labels is not None else None
        self._morph = MorphTimeline()
        self._mutation_version: int = 0

        if data is not None:
            self.boxplot(
                data,
                labels=labels,
                color=color,
                cmap=cmap,
                icon=icon,
                label=label,
            )

    def boxplot(
        self,
        data: Any,
        *,
        labels: Sequence[str] | None = None,
        whis: float | tuple[float, float] | str | None = None,
        notch: bool | None = None,
        showmeans: bool | None = None,
        showfliers: bool | None = None,
        points: bool | None = None,
        jitter: bool | None = None,
        varwidth: bool | None = None,
        gradient: bool | None = None,
        orientation: str | None = None,
        sort: str | bool | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        label: str = "",
        card_title: str | None = None,
        xlabel: str | None = None,
        ylabel: str | None = None,
    ) -> Boxplot:
        """Append one or more statistical groups to this `Boxplot` chart."""
        if whis is not None:
            self.whis = whis
            self._whis_spec = _normalize_whis(whis)
        if notch is not None:
            self.notch = bool(notch)
        if showmeans is not None:
            self.showmeans = bool(showmeans)
        if showfliers is not None:
            self.showfliers = bool(showfliers)
        if jitter is not None:
            self.points = bool(jitter)
        elif points is not None:
            self.points = bool(points)
        if varwidth is not None:
            self.varwidth = bool(varwidth)
        if gradient is not None:
            self.gradient = bool(gradient)
        if orientation is not None:
            self.orientation = normalize_bar_orientation(orientation)
        if sort is not None:
            self.sort = normalize_bar_sort(sort)
        if cmap is not None:
            ck = str(cmap).strip().lower()
            if ck not in FIELD_COLORMAPS:
                raise ValueError(f"Invalid Boxplot cmap={cmap!r}. Expected one of {sorted(FIELD_COLORMAPS)}.")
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
            if labels is not None:
                self._dyn_labels = list(labels)
            return self

        if isinstance(data, Iterator):
            self._iter_source = data
            self._dyn_color_raw = color if color is not None else self._dyn_color_raw
            self._dyn_icon_raw = icon if icon is not None else self._dyn_icon_raw
            if labels is not None:
                self._dyn_labels = list(labels)
            return self

        unpacked = _unpack_boxplot_groups(data, labels, label)
        k = len(unpacked)
        if k == 0:
            return self

        base_idx = len(self._groups)
        pal = (
            [str(c) for c in color]
            if (isinstance(color, Sequence) and not isinstance(color, str) and color)
            else None
        )
        single_c = str(color) if isinstance(color, str) else None
        def_ic = _normalize_bar_icon(icon, self._icons) if isinstance(icon, (Icon, str)) else None
        ic_list = _expand_bar_icons(icon, k, def_ic, self._icons)

        for i, (g_lbl, g_src) in enumerate(unpacked):
            c_i: str | None
            if pal is not None:
                c_i = pal[i % len(pal)]
            elif single_c is not None:
                c_i = single_c
            elif self.cmap is not None:
                c_i = sample_field_colormap_hex(i / max(1, k - 1), self.cmap)
            else:
                c_i = None

            self._groups.append(
                _BoxGroupEntry(
                    uid=f"bx_{base_idx + i}_{g_lbl}",
                    label=g_lbl,
                    raw_source=g_src,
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

    def _compile_boxes_at(
        self,
        t: float = 0.0,
        step_index: int | None = None,
        *,
        total_budget: float | None = None,
        animated: bool = False,
    ) -> tuple[list[str], list[dict[str, Any]]]:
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

            unpacked = _unpack_boxplot_groups(raw_d, self._dyn_labels, "")
            k = len(unpacked)
            pal = (
                [str(c) for c in self._dyn_color_raw]
                if (isinstance(self._dyn_color_raw, Sequence) and not isinstance(self._dyn_color_raw, str) and self._dyn_color_raw)
                else None
            )
            single_c = str(self._dyn_color_raw) if isinstance(self._dyn_color_raw, str) else None
            def_ic = _normalize_bar_icon(self._dyn_icon_raw, self._icons) if isinstance(self._dyn_icon_raw, (Icon, str)) else None
            ic_list = _expand_bar_icons(self._dyn_icon_raw, k, def_ic, self._icons)
            boxes_dyn: list[dict[str, Any]] = []
            for i, (g_lbl, g_src) in enumerate(unpacked):
                if _is_precomputed_bxp_dict(g_src):
                    bd = _compile_box_from_precomputed(g_src, i, g_lbl)
                else:
                    bd = _compile_box_from_samples(g_src, i, g_lbl, self._whis_spec, self.points)
                bd["color"] = pal[i % len(pal)] if pal else (single_c or (sample_field_colormap_hex(i / max(1, k - 1), self.cmap) if self.cmap else None))
                bd["icon_id"] = ic_list[i]
                boxes_dyn.append(bd)
        else:
            boxes_dyn = []
            for i, g in enumerate(self._groups):
                if _is_precomputed_bxp_dict(g.raw_source):
                    bd = _compile_box_from_precomputed(g.raw_source, i, g.label, uid_override=g.uid)
                else:
                    bd = _compile_box_from_samples(g.raw_source, i, g.label, self._whis_spec, self.points, uid_override=g.uid)
                bd["color"] = g.color
                bd["icon_id"] = g.icon_id
                boxes_dyn.append(bd)

        if self._morph.active and boxes_dyn:
            by_uid = {b["uid"]: b for b in boxes_dyn}
            if animated or float(t) > 0.0:
                items_t, slots_t = self._morph.interpolate_at(t, total_budget=total_budget)
            else:
                items_t = [it.clone() for it in self._morph.keyframes[-1]]
                slots_t = [float(i) for i in range(len(items_t))]
            reordered_b: list[dict[str, Any]] = []
            for idx_m, (it_m, sl_m) in enumerate(zip(items_t, slots_t)):
                src_b = dict(by_uid.get(it_m.uid, boxes_dyn[idx_m % len(boxes_dyn)]))
                src_b["label"] = it_m.label
                src_b["slot"] = float(sl_m)
                if it_m.color is not None:
                    src_b["color"] = it_m.color
                if it_m.icon is not None:
                    src_b["icon_id"] = it_m.icon
                reordered_b.append(src_b)
            boxes_dyn = reordered_b
        elif self.sort is not None and len(boxes_dyn) > 1:
            desc = self.sort == "desc"
            boxes_dyn = sorted(boxes_dyn, key=lambda b: float(b["med"]), reverse=desc)
            for idx_s, b in enumerate(boxes_dyn):
                b["slot"] = float(idx_s)

        cats = [str(b["label"]) for b in boxes_dyn]
        return (cats, boxes_dyn)

    def get_data(self) -> list[MorphItem]:
        """Extract one self-sufficient, median-sortable `MorphItem` per box distribution."""
        _, boxes = self._compile_boxes_at(t=0.0, step_index=0)
        return [
            MorphItem(
                uid=str(b["uid"]),
                label=str(b["label"]),
                value=float(b["med"]),
                color=b.get("color"),
                icon=b.get("icon_id"),
            )
            for b in boxes
        ]

    def switch(
        self,
        swaps_or_items: Any,
        second_idx: int | None = None,
        *,
        step_duration: float | None = None,
    ) -> Boxplot:
        """Swap or reorder box distributions smoothly across category slots (`(i, j)` or `sorted(bp.get_data())`)."""
        if self._fn_source is not None or self._iter_source is not None:
            raise RuntimeError("Cannot call .switch() on a dynamic callable/generator Boxplot.")
        cur = self.get_data()
        if not cur:
            return self
        nxt = resolve_switch_state(cur, swaps_or_items, second_idx)
        self._morph.record(cur, nxt, step_duration=step_duration)
        by_uid = {g.uid: g for g in self._groups}
        rebuilt: list[_BoxGroupEntry] = []
        for it in nxt:
            if it.uid in by_uid:
                orig = by_uid[it.uid]
                rebuilt.append(
                    _BoxGroupEntry(
                        uid=orig.uid,
                        label=it.label,
                        raw_source=orig.raw_source,
                        color=it.color if it.color is not None else orig.color,
                        icon_id=it.icon if it.icon is not None else orig.icon_id,
                    )
                )
        if rebuilt:
            self._groups = rebuilt
        self._mutation_version += 1
        return self

    def evaluate_tick_update(self, t: float, step_index: int | None = None) -> dict[str, Any]:
        cats, boxes = self._compile_boxes_at(t=t, step_index=step_index, animated=True)
        return {
            "id": self.id,
            "categories": cats,
            "boxes": boxes,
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
                f_cats, f_boxes = self._compile_boxes_at(
                    t=f_i / fps,
                    step_index=f_i,
                    total_budget=bake_duration,
                    animated=True,
                )
                frames.append({"categories": f_cats, "boxes": f_boxes})
            cats = frames[0]["categories"]
            boxes = frames[0]["boxes"]
        else:
            cats, boxes = self._compile_boxes_at(t=t, step_index=step_index)

        used_icons: set[str] = set()
        for b in boxes:
            if b.get("icon_id"):
                used_icons.add(str(b["icon_id"]))
        if frames:
            for fr in frames:
                for b in fr["boxes"]:
                    if b.get("icon_id"):
                        used_icons.add(str(b["icon_id"]))

        icons_dict = {
            iid: self._icons[iid].to_dict()
            for iid in sorted(used_icons)
            if iid in self._icons
        }

        cell_tmp = {
            "orientation": self.orientation,
            "showfliers": self.showfliers,
            "points": self.points,
            "categories": cats,
            "boxes": boxes,
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "thresholds": [],
        }
        bx0, bx1, by0, by1 = compute_boxplot_bounds(cell_tmp, self._thresholds)
        compiled_th = [th.compile_spec(bx0, bx1, by0, by1) for th in self._thresholds]

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": "boxplot",
            "orientation": self.orientation,
            "notch": self.notch,
            "showmeans": self.showmeans,
            "showfliers": self.showfliers,
            "points": self.points,
            "varwidth": self.varwidth,
            "gradient": self.gradient,
            "sort": self.sort,
            "box_width": self.box_width,
            "box_radius": self.box_radius,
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
            "boxes": boxes,
            "frames": frames,
        }


def boxplot(
    data: Any = None,
    *,
    labels: Sequence[str] | None = None,
    whis: float | tuple[float, float] | str = 1.5,
    notch: bool = False,
    showmeans: bool = False,
    showfliers: bool = True,
    points: bool = False,
    jitter: bool | None = None,
    varwidth: bool = False,
    gradient: bool = True,
    orientation: str = "v",
    sort: str | bool | None = None,
    width: float = 0.52,
    box_radius: float = 5.0,
    linewidth: float = 1.8,
    alpha: float = 0.86,
    color: str | Sequence[str] | None = None,
    cmap: str | None = None,
    icon: Any = None,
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
) -> Boxplot:
    """Functional alias creating a standalone `Boxplot` chart."""
    return Boxplot(
        data,
        labels=labels,
        whis=whis,
        notch=notch,
        showmeans=showmeans,
        showfliers=showfliers,
        points=points,
        jitter=jitter,
        varwidth=varwidth,
        gradient=gradient,
        orientation=orientation,
        sort=sort,
        width=width,
        box_radius=box_radius,
        linewidth=linewidth,
        alpha=alpha,
        color=color,
        cmap=cmap,
        icon=icon,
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


# --- Shared Bounds & Geometry Helpers + Pillow, SVG & Terminal Renderers ---


def compute_boxplot_bounds(
    cell: Mapping[str, Any],
    raw_thresholds: Sequence[Any] = (),
) -> tuple[float, float, float, float]:
    orient = str(cell.get("orientation", "v"))
    boxes = list(cell.get("boxes") or ())
    n_cats = max(1, len(boxes))
    show_fl = bool(cell.get("showfliers", True))
    show_pts = bool(cell.get("points", False))
    has_icons = any(bool(b.get("icon_id")) for b in boxes)

    v_lo = float("inf")
    v_hi = float("-inf")
    for b in boxes:
        candidates = [float(b.get("whislo", 0.0)), float(b.get("whishi", 0.0)), float(b.get("q1", 0.0)), float(b.get("q3", 0.0))]
        if show_fl:
            candidates.extend(float(f) for f in (b.get("fliers") or ()))
        if show_pts:
            candidates.extend(float(pt[1]) for pt in (b.get("jitter_pts") or ()))
        for cv in candidates:
            if math.isfinite(cv):
                v_lo = min(v_lo, cv)
                v_hi = max(v_hi, cv)

    if not math.isfinite(v_lo) or not math.isfinite(v_hi):
        v_lo, v_hi = 0.0, 1.0
    elif v_hi <= v_lo:
        v_lo -= 1.0
        v_hi += 1.0

    span_v = v_hi - v_lo
    pad_lo = span_v * 0.09
    pad_hi = span_v * (0.20 if has_icons else 0.10)
    auto_v0 = v_lo - pad_lo
    auto_v1 = v_hi + pad_hi

    cat_lo = -0.6
    cat_hi = n_cats - 0.4

    x0 = cat_lo if orient == "v" else auto_v0
    x1 = cat_hi if orient == "v" else auto_v1
    y0 = auto_v0 if orient == "v" else cat_lo
    y1 = auto_v1 if orient == "v" else cat_hi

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
    elif xlim:
        x0 = float(xlim[0])
    if cell.get("xmax") is not None:
        x1 = float(cell["xmax"])
    elif xlim:
        x1 = float(xlim[1])

    if cell.get("ymin") is not None:
        y0 = float(cell["ymin"])
    elif ylim:
        y0 = float(ylim[0])
    if cell.get("ymax") is not None:
        y1 = float(cell["ymax"])
    elif ylim:
        y1 = float(ylim[1])

    if x1 <= x0:
        x1 = x0 + 1.0
    if y1 <= y0:
        y1 = y0 + 1.0
    return (x0, x1, y0, y1)


def _notched_box_polygon_data(
    sc: float,
    hw: float,
    q1: float,
    med: float,
    q3: float,
    cilo: float,
    cihi: float,
    orient: str,
) -> list[tuple[float, float]]:
    n_lo = max(q1, min(med, cilo))
    n_hi = min(q3, max(med, cihi))
    waist = hw * 0.54
    if orient == "v":
        return [
            (sc - hw, q1),
            (sc - hw, n_lo),
            (sc - waist, med),
            (sc - hw, n_hi),
            (sc - hw, q3),
            (sc + hw, q3),
            (sc + hw, n_hi),
            (sc + waist, med),
            (sc + hw, n_lo),
            (sc + hw, q1),
        ]
    return [
        (q1, sc - hw),
        (n_lo, sc - hw),
        (med, sc - waist),
        (n_hi, sc - hw),
        (q3, sc - hw),
        (q3, sc + hw),
        (n_hi, sc + hw),
        (med, sc + waist),
        (n_lo, sc + hw),
        (q1, sc + hw),
    ]


def _render_boxplot_pillow(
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
    orient = str(cell.get("orientation", "v"))
    notch = bool(cell.get("notch", False))
    showmeans = bool(cell.get("showmeans", False))
    showfliers = bool(cell.get("showfliers", True))
    showpoints = bool(cell.get("points", False))
    varwidth = bool(cell.get("varwidth", False))
    bw_base = float(cell.get("box_width", 0.52))
    rad_px = max(0, int(round(float(cell.get("box_radius", 5.0)) * s)))
    lw = max(1, int(round(float(cell.get("linewidth", 1.8)) * s)))
    alpha = float(cell.get("alpha", 0.86))

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    boxes = list(cell.get("boxes") or ())
    n_cats = len(boxes)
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
    f_axis = load_font(int(round(12.0 * fscale * s)), bold=True, mono=is_mono)

    pad_x = 20.0 * s
    if label:
        fit_hdr = _truncate_text_pillow(tdraw, label, f_hdr, cw - pad_x * 2.0)
        tdraw.text((pad_x, 13.0 * fscale * s), fit_hdr, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    x0, x1, y0, y1 = compute_boxplot_bounds(cell)
    eps_x = (x1 - x0) * 1e-6
    eps_y = (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 5, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 5, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]

    if orient == "v":
        max_left_w = max((tdraw.textlength(format_tick_number(t), font=f_tick) for t in y_ticks), default=22.0 * s)
    else:
        max_left_w = min(
            115.0 * fscale * s,
            max((tdraw.textlength(str(b["label"]), font=f_cat) for b in boxes), default=28.0 * s),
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
        g_col = rgba(ink_hex, 0.16)
        if orient == "v":
            for yt in y_ticks:
                py = ax_y + to_ly(yt)
                tdraw.line([(ax_x, py), (ax_x + ax_w, py)], fill=g_col, width=max(1, int(round(s))))
        else:
            for xt in x_ticks:
                px = ax_x + to_lx(xt)
                tdraw.line([(px, ax_y), (px, ax_y + ax_h)], fill=g_col, width=max(1, int(round(s))))

    pw_i = max(4, int(round(ax_w)))
    ph_i = max(4, int(round(ax_h)))
    plot_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
    if thresholds:
        plot_layer = render_thresholds_pillow_fills(plot_layer, thresholds, to_lx, to_ly, rgba)
    pdraw = ImageDraw.Draw(plot_layer)

    max_sqrt_n = max((math.sqrt(max(1, int(b.get("n", 1)))) for b in boxes), default=1.0)

    for idx, b in enumerate(boxes):
        b_col = str(b.get("color") or "") or pick_series_color(None, idx, cs["accent"])
        raw_slot = float(b.get("slot", idx))
        sc = float(n_cats - 1) - raw_slot if orient == "h" else raw_slot
        w_scale = (0.42 + 0.58 * (math.sqrt(max(1, int(b.get("n", 1)))) / max_sqrt_n)) if varwidth else 1.0
        hw = bw_base * w_scale * 0.5
        cap_hw = hw * 0.52

        q1 = float(b["q1"])
        med = float(b["med"])
        q3 = float(b["q3"])
        mean_v = float(b["mean"])
        wlo = float(b["whislo"])
        whi = float(b["whishi"])

        # 1. Optional jittered sample cloud behind/inside box
        if showpoints:
            pt_r = max(1.8 * s, 2.5 * s)
            for u_off, yv in b.get("jitter_pts") or ():
                c_pos = sc + float(u_off) * hw * 0.62
                jx = to_lx(c_pos if orient == "v" else float(yv))
                jy = to_ly(float(yv) if orient == "v" else c_pos)
                pdraw.ellipse([jx - pt_r, jy - pt_r, jx + pt_r, jy + pt_r], fill=rgba(b_col, 0.44))

        # 2. Whisker stems + perpendicular end-caps
        stem_col = rgba(b_col, 0.85)
        if orient == "v":
            cx = to_lx(sc)
            pdraw.line([(cx, to_ly(wlo)), (cx, to_ly(q1))], fill=stem_col, width=lw)
            pdraw.line([(cx, to_ly(q3)), (cx, to_ly(whi))], fill=stem_col, width=lw)
            pdraw.line([(to_lx(sc - cap_hw), to_ly(wlo)), (to_lx(sc + cap_hw), to_ly(wlo))], fill=stem_col, width=lw)
            pdraw.line([(to_lx(sc - cap_hw), to_ly(whi)), (to_lx(sc + cap_hw), to_ly(whi))], fill=stem_col, width=lw)
        else:
            cy = to_ly(sc)
            pdraw.line([(to_lx(wlo), cy), (to_lx(q1), cy)], fill=stem_col, width=lw)
            pdraw.line([(to_lx(q3), cy), (to_lx(whi), cy)], fill=stem_col, width=lw)
            pdraw.line([(to_lx(wlo), to_ly(sc - cap_hw)), (to_lx(wlo), to_ly(sc + cap_hw))], fill=stem_col, width=lw)
            pdraw.line([(to_lx(whi), to_ly(sc - cap_hw)), (to_lx(whi), to_ly(sc + cap_hw))], fill=stem_col, width=lw)

        # 3. [Q1, Q3] Box (notched polygon or rounded luminous rectangle)
        fill_col = rgba(b_col, alpha * 0.36)
        edge_col = rgba(b_col, min(1.0, alpha + 0.12))
        if notch:
            pts_d = _notched_box_polygon_data(sc, hw, q1, med, q3, float(b["cilo"]), float(b["cihi"]), orient)
            pts_px = [(to_lx(p[0]), to_ly(p[1])) for p in pts_d]
            pdraw.polygon(pts_px, fill=fill_col)
            pdraw.line([*pts_px, pts_px[0]], fill=edge_col, width=lw)
            med_hw = hw * 0.54
        else:
            if orient == "v":
                rx0, rx1 = sorted((to_lx(sc - hw), to_lx(sc + hw)))
                ry0, ry1 = sorted((to_ly(q3), to_ly(q1)))
            else:
                rx0, rx1 = sorted((to_lx(q1), to_lx(q3)))
                ry0, ry1 = sorted((to_ly(sc + hw), to_ly(sc - hw)))
            r_eff = min(rad_px, int(max(0.0, (rx1 - rx0) * 0.42)), int(max(0.0, (ry1 - ry0) * 0.42)))
            pdraw.rounded_rectangle([rx0, ry0, max(rx0 + 1.0, rx1), max(ry0 + 1.0, ry1)], radius=r_eff, fill=fill_col, outline=edge_col, width=lw)
            med_hw = hw

        # 4. Crisp high-contrast Median bar
        med_col = rgba(_mix_hex(b_col, "#ffffff", 0.42), 1.0)
        med_w = max(2, int(round(lw * 1.45)))
        if orient == "v":
            pdraw.line([(to_lx(sc - med_hw), to_ly(med)), (to_lx(sc + med_hw), to_ly(med))], fill=med_col, width=med_w)
        else:
            pdraw.line([(to_lx(med), to_ly(sc - med_hw)), (to_lx(med), to_ly(sc + med_hw))], fill=med_col, width=med_w)

        # 5. Optional Mean diamond
        if showmeans:
            mx = to_lx(sc if orient == "v" else mean_v)
            my = to_ly(mean_v if orient == "v" else sc)
            dr = 4.2 * s
            pdraw.polygon([(mx, my - dr), (mx + dr, my), (mx, my + dr), (mx - dr, my)], fill=rgba("#ffffff", 0.95), outline=rgba(b_col, 1.0))

        # 6. Outliers (when points strip is not already showing all samples)
        if showfliers and not showpoints:
            fl_r = 3.2 * s
            for f_i, fv in enumerate(b.get("fliers") or ()):
                j_sm = (((f_i * 0.618) % 1.0) - 0.5) * hw * 0.28 if len(b.get("fliers") or ()) > 3 else 0.0
                fx_p = to_lx((sc + j_sm) if orient == "v" else float(fv))
                fy_p = to_ly(float(fv) if orient == "v" else (sc + j_sm))
                pdraw.ellipse([fx_p - fl_r, fy_p - fl_r, fx_p + fl_r, fy_p + fl_r], fill=rgba(b_col, 0.25), outline=rgba(b_col, 0.92), width=max(1, int(round(1.2 * s))))

        # 7. Optional fx.Icon badge above/right of whishi
        ic_id = b.get("icon_id")
        if ic_id and ic_id in icons_map:
            ic_px = 18.0 * fscale * s
            ix = to_lx(sc) if orient == "v" else (to_lx(whi) + ic_px * 0.72)
            iy = (to_ly(whi) - ic_px * 0.72) if orient == "v" else to_ly(sc)
            draw_icon_on_pillow(plot_layer, icons_map[ic_id], ix, iy, ic_px, b_col)

    if thresholds:
        render_thresholds_pillow_overlays(
            plot_layer, thresholds, to_lx, to_ly, rgba, load_font, fscale, s, is_mono, _draw_dashed_polyline_pillow
        )

    tdraw._image.alpha_composite(plot_layer, dest=(int(round(ax_x)), int(round(ax_y))))  # type: ignore[attr-defined]

    sp_col = rgba(ink_hex, 0.36)
    tdraw.line([(ax_x, ax_y), (ax_x, ax_y + ax_h), (ax_x + ax_w, ax_y + ax_h)], fill=sp_col, width=max(1, int(round(1.2 * s))))

    if orient == "v":
        for yt in y_ticks:
            tdraw.text((ax_x - 8.0 * s, ax_y + to_ly(yt)), format_tick_number(yt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")
        slot_px_w = ax_w / max(1, n_cats)
        for idx, b in enumerate(boxes):
            sc = float(b.get("slot", idx))
            fit_c = _truncate_text_pillow(tdraw, str(b["label"]), f_cat, max(28.0 * s, slot_px_w - 6.0 * s))
            tdraw.text((ax_x + to_lx(sc), ax_y + ax_h + 7.0 * s), fit_c, fill=rgba(txt_hex, 0.92), font=f_cat, anchor="mt")
    else:
        for xt in x_ticks:
            tdraw.text((ax_x + to_lx(xt), ax_y + ax_h + 7.0 * s), format_tick_number(xt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")
        for idx, b in enumerate(boxes):
            sc = float(n_cats - 1) - float(b.get("slot", idx))
            fit_c = _truncate_text_pillow(tdraw, str(b["label"]), f_cat, max_left_w + 4.0 * s)
            tdraw.text((ax_x - 8.0 * s, ax_y + to_ly(sc)), fit_c, fill=rgba(txt_hex, 0.92), font=f_cat, anchor="rm")

    if xlabel:
        tdraw.text((ax_x + ax_w * 0.5, ax_y + ax_h + 24.0 * fscale * s), xlabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.1)), font=f_axis, anchor="mt")


def _render_boxplot_svg(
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
    orient = str(cell.get("orientation", "v"))
    notch = bool(cell.get("notch", False))
    showmeans = bool(cell.get("showmeans", False))
    showfliers = bool(cell.get("showfliers", True))
    showpoints = bool(cell.get("points", False))
    varwidth = bool(cell.get("varwidth", False))
    bw_base = float(cell.get("box_width", 0.52))
    rad_px = float(cell.get("box_radius", 5.0))
    lw = float(cell.get("linewidth", 1.8))
    alpha = float(cell.get("alpha", 0.86))
    icons_map: dict[str, Any] = cell.get("icons") or {}

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    boxes = list(cell.get("boxes") or ())
    n_cats = len(boxes)
    thresholds = cell.get("thresholds") or []
    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()
    ink_hex = html.escape(cs["reverse_ink"] if is_rev else cs["muted"])
    txt_hex = html.escape(cs["reverse_ink"] if is_rev else cs["text"])

    x0, x1, y0, y1 = compute_boxplot_bounds(cell)
    eps_x = (x1 - x0) * 1e-6
    eps_y = (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 5, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 5, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]

    left_pad = (76.0 if orient == "h" else (56.0 if ylabel else 44.0)) * fscale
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

    if thresholds:
        out.extend(render_thresholds_svg_fills(thresholds, to_sx, to_sy))

    max_sqrt_n = max((math.sqrt(max(1, int(b.get("n", 1)))) for b in boxes), default=1.0)

    for idx, b in enumerate(boxes):
        b_col = str(b.get("color") or "") or pick_series_color(None, idx, cs["accent"])
        b_esc = html.escape(b_col)
        raw_slot = float(b.get("slot", idx))
        sc = float(n_cats - 1) - raw_slot if orient == "h" else raw_slot
        w_scale = (0.42 + 0.58 * (math.sqrt(max(1, int(b.get("n", 1)))) / max_sqrt_n)) if varwidth else 1.0
        hw = bw_base * w_scale * 0.5
        cap_hw = hw * 0.52

        q1, med, q3 = float(b["q1"]), float(b["med"]), float(b["q3"])
        mean_v, wlo, whi = float(b["mean"]), float(b["whislo"]), float(b["whishi"])

        if showpoints:
            for u_off, yv in b.get("jitter_pts") or ():
                c_pos = sc + float(u_off) * hw * 0.62
                jx = to_sx(c_pos if orient == "v" else float(yv))
                jy = to_sy(float(yv) if orient == "v" else c_pos)
                out.append(f'  <circle cx="{jx:.2f}" cy="{jy:.2f}" r="2.3" fill="{b_esc}" fill-opacity="0.44" />')

        if orient == "v":
            cx = to_sx(sc)
            out.append(f'  <line x1="{cx:.2f}" y1="{to_sy(wlo):.2f}" x2="{cx:.2f}" y2="{to_sy(q1):.2f}" stroke="{b_esc}" stroke-opacity="0.85" stroke-width="{lw:.2f}" />')
            out.append(f'  <line x1="{cx:.2f}" y1="{to_sy(q3):.2f}" x2="{cx:.2f}" y2="{to_sy(whi):.2f}" stroke="{b_esc}" stroke-opacity="0.85" stroke-width="{lw:.2f}" />')
            out.append(f'  <line x1="{to_sx(sc - cap_hw):.2f}" y1="{to_sy(wlo):.2f}" x2="{to_sx(sc + cap_hw):.2f}" y2="{to_sy(wlo):.2f}" stroke="{b_esc}" stroke-opacity="0.85" stroke-width="{lw:.2f}" />')
            out.append(f'  <line x1="{to_sx(sc - cap_hw):.2f}" y1="{to_sy(whi):.2f}" x2="{to_sx(sc + cap_hw):.2f}" y2="{to_sy(whi):.2f}" stroke="{b_esc}" stroke-opacity="0.85" stroke-width="{lw:.2f}" />')
        else:
            cy = to_sy(sc)
            out.append(f'  <line x1="{to_sx(wlo):.2f}" y1="{cy:.2f}" x2="{to_sx(q1):.2f}" y2="{cy:.2f}" stroke="{b_esc}" stroke-opacity="0.85" stroke-width="{lw:.2f}" />')
            out.append(f'  <line x1="{to_sx(q3):.2f}" y1="{cy:.2f}" x2="{to_sx(whi):.2f}" y2="{cy:.2f}" stroke="{b_esc}" stroke-opacity="0.85" stroke-width="{lw:.2f}" />')
            out.append(f'  <line x1="{to_sx(wlo):.2f}" y1="{to_sy(sc - cap_hw):.2f}" x2="{to_sx(wlo):.2f}" y2="{to_sy(sc + cap_hw):.2f}" stroke="{b_esc}" stroke-opacity="0.85" stroke-width="{lw:.2f}" />')
            out.append(f'  <line x1="{to_sx(whi):.2f}" y1="{to_sy(sc - cap_hw):.2f}" x2="{to_sx(whi):.2f}" y2="{to_sy(sc + cap_hw):.2f}" stroke="{b_esc}" stroke-opacity="0.85" stroke-width="{lw:.2f}" />')

        if notch:
            pts_d = _notched_box_polygon_data(sc, hw, q1, med, q3, float(b["cilo"]), float(b["cihi"]), orient)
            cmds = [f"M {to_sx(pts_d[0][0]):.2f} {to_sy(pts_d[0][1]):.2f}"] + [f"L {to_sx(p[0]):.2f} {to_sy(p[1]):.2f}" for p in pts_d[1:]]
            out.append(f'  <path d="{" ".join(cmds)} Z" fill="{b_esc}" fill-opacity="{alpha * 0.36:.2f}" stroke="{b_esc}" stroke-width="{lw:.2f}" stroke-linejoin="round" />')
            med_hw = hw * 0.54
        else:
            if orient == "v":
                rx0, rx1 = sorted((to_sx(sc - hw), to_sx(sc + hw)))
                ry0, ry1 = sorted((to_sy(q3), to_sy(q1)))
            else:
                rx0, rx1 = sorted((to_sx(q1), to_sx(q3)))
                ry0, ry1 = sorted((to_sy(sc + hw), to_sy(sc - hw)))
            r_eff = min(rad_px, (rx1 - rx0) * 0.42, (ry1 - ry0) * 0.42)
            out.append(
                f'  <rect x="{rx0:.2f}" y="{ry0:.2f}" width="{max(1.0, rx1 - rx0):.2f}" height="{max(1.0, ry1 - ry0):.2f}" '
                f'rx="{max(0.0, r_eff):.1f}" fill="{b_esc}" fill-opacity="{alpha * 0.36:.2f}" stroke="{b_esc}" stroke-width="{lw:.2f}" />'
            )
            med_hw = hw

        med_hex = html.escape(_mix_hex(b_col, "#ffffff", 0.42))
        if orient == "v":
            out.append(f'  <line x1="{to_sx(sc - med_hw):.2f}" y1="{to_sy(med):.2f}" x2="{to_sx(sc + med_hw):.2f}" y2="{to_sy(med):.2f}" stroke="{med_hex}" stroke-width="{lw * 1.45:.2f}" stroke-linecap="round" />')
        else:
            out.append(f'  <line x1="{to_sx(med):.2f}" y1="{to_sy(sc - med_hw):.2f}" x2="{to_sx(med):.2f}" y2="{to_sy(sc + med_hw):.2f}" stroke="{med_hex}" stroke-width="{lw * 1.45:.2f}" stroke-linecap="round" />')

        if showmeans:
            mx = to_sx(sc if orient == "v" else mean_v)
            my = to_sy(mean_v if orient == "v" else sc)
            out.append(f'  <polygon points="{mx:.2f},{my - 4.2:.2f} {mx + 4.2:.2f},{my:.2f} {mx:.2f},{my + 4.2:.2f} {mx - 4.2:.2f},{my:.2f}" fill="#ffffff" stroke="{b_esc}" stroke-width="1.3" />')

        if showfliers and not showpoints:
            for fv in b.get("fliers") or ():
                fx_p = to_sx(sc if orient == "v" else float(fv))
                fy_p = to_sy(float(fv) if orient == "v" else sc)
                out.append(f'  <circle cx="{fx_p:.2f}" cy="{fy_p:.2f}" r="3.1" fill="{b_esc}" fill-opacity="0.25" stroke="{b_esc}" stroke-width="1.2" />')

        ic_id = b.get("icon_id")
        if ic_id and ic_id in icons_map:
            ic_px = 18.0 * fscale
            ix = to_sx(sc) if orient == "v" else (to_sx(whi) + ic_px * 0.72)
            iy = (to_sy(whi) - ic_px * 0.72) if orient == "v" else to_sy(sc)
            out.append(render_icon_svg_markup(icons_map[ic_id], ix, iy, ic_px, b_col))

    if thresholds:
        out.extend(render_thresholds_svg_overlays(thresholds, to_sx, to_sy, ax_x, ax_y, ax_w, ax_h, fam_esc, fscale))

    out.append(f'  <path d="M {ax_x:.1f} {ax_y:.1f} L {ax_x:.1f} {ax_y + ax_h:.1f} L {ax_x + ax_w:.1f} {ax_y + ax_h:.1f}" fill="none" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1.2" />')
    if orient == "v":
        for yt in y_ticks:
            out.append(f'  <text x="{ax_x - 7.0:.1f}" y="{to_sy(yt):.1f}" text-anchor="end" dominant-baseline="middle" fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(yt))}</text>')
        for idx, b in enumerate(boxes):
            sc = float(b.get("slot", idx))
            out.append(f'  <text x="{to_sx(sc):.1f}" y="{ax_y + ax_h + 15.0 * fscale:.1f}" text-anchor="middle" fill="{txt_hex}" font-family="{fam_esc}" font-size="{11.0 * fscale:.1f}" font-weight="600">{html.escape(str(b["label"]))}</text>')
    else:
        for xt in x_ticks:
            out.append(f'  <text x="{to_sx(xt):.1f}" y="{ax_y + ax_h + 15.0 * fscale:.1f}" text-anchor="middle" fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(xt))}</text>')
        for idx, b in enumerate(boxes):
            sc = float(n_cats - 1) - float(b.get("slot", idx))
            out.append(f'  <text x="{ax_x - 7.0:.1f}" y="{to_sy(sc):.1f}" text-anchor="end" dominant-baseline="middle" fill="{txt_hex}" font-family="{fam_esc}" font-size="{11.0 * fscale:.1f}" font-weight="600">{html.escape(str(b["label"]))}</text>')
    return out


def _render_boxplot_tui(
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
    unit = str(cell.get("unit", ""))
    prec = cell.get("precision")

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    if label:
        hdr = f" {label}"[:inner_w]
        lines.append(f"{_ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}" if ansi else f"{hdr:<{inner_w}}")

    boxes = list(cell.get("boxes") or ())
    if not boxes:
        while len(lines) < interior_h:
            lines.append(" " * inner_w)
        return lines[:interior_h]

    x0, x1, y0, y1 = compute_boxplot_bounds(cell)
    v_lo, v_hi = (y0, y1) if cell.get("orientation", "v") == "v" else (x0, x1)
    span = max(1e-9, v_hi - v_lo)

    lbl_w = min(14, max((terminal_display_width(str(b["label"])) for b in boxes), default=6) + 1)
    val_strs = [f"{format_number_value(float(b['med']), prec)}{unit}" for b in boxes]
    val_w = min(13, max((len(vs) for vs in val_strs), default=5) + 1)
    track_w = max(10, inner_w - lbl_w - val_w - 3)

    def to_col(v: float) -> int:
        return max(0, min(track_w - 1, int(round(((v - v_lo) / span) * (track_w - 1)))))

    m_seq = _ansi_fg(cs["muted"], ansi)
    for idx, (b, v_txt) in enumerate(zip(boxes, val_strs)):
        if len(lines) >= interior_h - 1:
            break
        b_col = str(b.get("color") or "") or pick_series_color(None, idx, primary_accent)
        c_seq = _ansi_fg(b_col, ansi, bold=True)
        chars = [" "] * track_w
        c_wlo, c_q1, c_med, c_q3, c_whi = (
            to_col(float(b["whislo"])),
            to_col(float(b["q1"])),
            to_col(float(b["med"])),
            to_col(float(b["q3"])),
            to_col(float(b["whishi"])),
        )
        for f_val in b.get("fliers") or ():
            chars[to_col(float(f_val))] = "•"
        for k in range(c_wlo, c_whi + 1):
            chars[k] = "─"
        chars[c_wlo] = "├"
        chars[c_whi] = "┤"
        for k in range(c_q1, c_q3 + 1):
            chars[k] = "━"
        chars[c_med] = "╋"

        raw_lbl = str(b["label"])[:lbl_w]
        pad_l = max(0, lbl_w - terminal_display_width(raw_lbl))
        row_s = f" {raw_lbl}{' ' * pad_l}│{c_seq}{''.join(chars)}{rst} {m_seq}{v_txt:>{val_w}}{rst}"
        if not ansi:
            row_s = f" {raw_lbl}{' ' * pad_l}│{''.join(chars)} {v_txt:>{val_w}}"[:inner_w].ljust(inner_w)
        lines.append(row_s)

    s_lo, s_hi = format_tick_number(v_lo), format_tick_number(v_hi)
    gap_sp = max(1, track_w - len(s_lo) - len(s_hi))
    foot = f"{'':>{lbl_w + 2}}{s_lo}{' ' * gap_sp}{s_hi}"[:inner_w]
    lines.append(f"{m_seq}{foot:<{inner_w}}{rst}" if ansi else f"{foot:<{inner_w}}")

    while len(lines) < interior_h:
        lines.append(" " * inner_w)
    return lines[:interior_h]


register_chart_renderers(
    "boxplot",
    pillow=_render_boxplot_pillow,
    svg=_render_boxplot_svg,
    tui=_render_boxplot_tui,
)
