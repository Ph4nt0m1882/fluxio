"""Level-3 Kernel Density Violin & Raincloud Chart (`Visual` -> `Axis2D` -> `Violinplot`).

Features:
- Pure-Python Silverman / Scott Gaussian KDE with `cut=0.0` default (never invents impossible negative values beyond observed `[min, max]`).
- Built-in inner anatomy (`inner='box' | 'quartiles' | 'stick' | 'points' | None`) so violins carry crisp quantile landmarks instead of empty blobs.
- Comparative half-violins (`split=True` for A/B left-vs-right comparisons on a shared axis) and true Raincloud mode (`side='right', points=True`).
- Native `.get_data()` & `.switch(...)` slot-gliding choreography, `fx.Icon` badges, and `fx.Threshold` lines/zones."""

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
from .boxplot import _quantile_sorted
from .braille import BrailleCanvas, _ansi_fg
from .families import (
    FIELD_COLORMAPS,
    Axis2D,
    compute_axis_ticks,
    format_number_value,
    format_tick_number,
    normalize_legend_pos,
    pick_series_color,
    sample_field_colormap_hex,
)
from .plot import _draw_dashed_polyline_pillow, _pack_legend_rows, _truncate_text_pillow
from .scatter import _is_scalar_number

VALID_VIOLIN_INNER: dict[str | None, str] = {
    None: "none",
    "none": "none",
    "": "none",
    "box": "box",
    "boxplot": "box",
    "quartiles": "quartiles",
    "quartile": "quartiles",
    "quantiles": "quartiles",
    "stick": "stick",
    "sticks": "stick",
    "rug": "stick",
    "points": "points",
    "point": "points",
}

VALID_VIOLIN_SIDES = ("both", "left", "right")
VALID_VIOLIN_SCALES = ("width", "area", "count")


def _normalize_violin_inner(raw: str | None) -> str:
    if raw is None or raw is False:
        return "none"
    key = str(raw).strip().lower()
    if key in VALID_VIOLIN_INNER:
        return VALID_VIOLIN_INNER[key]
    raise ValueError(
        f"Invalid Violinplot inner={raw!r}. Expected 'box', 'quartiles', 'stick', 'points', or None."
    )


def _normalize_violin_side(raw: str | None) -> str:
    if raw is None:
        return "both"
    key = str(raw).strip().lower()
    if key in VALID_VIOLIN_SIDES:
        return key
    raise ValueError(f"Invalid Violinplot side={raw!r}. Expected 'both', 'left', or 'right'.")


def _normalize_violin_scale(raw: str | None) -> str:
    if raw is None:
        return "width"
    key = str(raw).strip().lower()
    if key in VALID_VIOLIN_SCALES:
        return key
    raise ValueError(f"Invalid Violinplot scale={raw!r}. Expected 'width', 'area', or 'count'.")


def _interp_1d_profile(grid_v: Sequence[float], dens: Sequence[float], qv: float) -> float:
    m = min(len(grid_v), len(dens))
    if m == 0:
        return 0.0
    if m == 1 or qv <= grid_v[0]:
        return float(dens[0])
    if qv >= grid_v[m - 1]:
        return float(dens[m - 1])
    lo, hi = 0, m - 1
    while lo + 1 < hi:
        mid = (lo + hi) // 2
        if grid_v[mid] <= qv:
            lo = mid
        else:
            hi = mid
    span = grid_v[hi] - grid_v[lo]
    if span <= 1e-12:
        return float(dens[lo])
    u = (qv - grid_v[lo]) / span
    return float(dens[lo]) + (float(dens[hi]) - float(dens[lo])) * u


def _compile_raw_violin_stats(
    raw_seq: Iterable[Any],
    bw_method: str | float,
    cut: float,
    want_jitter: bool,
    seed_idx: int,
    n_grid: int = 56,
) -> dict[str, Any]:
    arr = sorted(float(v) for v in raw_seq if _is_scalar_number(v) and math.isfinite(float(v)))
    n = len(arr)
    if n == 0:
        return {
            "n": 0,
            "grid_v": [0.0, 1.0],
            "raw_dens": [0.0, 0.0],
            "q1": 0.0,
            "med": 0.0,
            "q3": 0.0,
            "mean": 0.0,
            "whislo": 0.0,
            "whishi": 0.0,
            "vmin": 0.0,
            "vmax": 0.0,
            "jitter_pts": [],
        }

    vmin, vmax = arr[0], arr[-1]
    q1 = _quantile_sorted(arr, 0.25)
    med = _quantile_sorted(arr, 0.50)
    q3 = _quantile_sorted(arr, 0.75)
    iqr = max(0.0, q3 - q1)
    mean_v = sum(arr) / n

    lo_f, hi_f = q1 - 1.5 * iqr, q3 + 1.5 * iqr
    in_lo = [v for v in arr if v >= lo_f - 1e-12]
    in_hi = [v for v in arr if v <= hi_f + 1e-12]
    whislo = in_lo[0] if in_lo else vmin
    whishi = in_hi[-1] if in_hi else vmax

    if n == 1 or vmax <= vmin:
        c0 = vmin
        grid_v = [round(c0 - 0.5 + i / (n_grid - 1), 6) for i in range(n_grid)]
        raw_dens = [math.exp(-0.5 * ((g - c0) / 0.18) ** 2) for g in grid_v]
    else:
        var = sum((v - mean_v) ** 2 for v in arr) / n
        std = math.sqrt(max(1e-12, var))
        if isinstance(bw_method, (int, float)) and not isinstance(bw_method, bool):
            h_bw = max((vmax - vmin) * 0.025, float(bw_method) * std)
        elif str(bw_method).strip().lower() == "scott":
            h_bw = max((vmax - vmin) * 0.03, std * (n ** (-0.2)))
        else:
            scale_s = min(std, iqr / 1.34) if iqr > 1e-9 else std
            h_bw = max((vmax - vmin) * 0.03, 0.9 * max(scale_s, (vmax - vmin) * 0.02) * (n ** (-0.2)))

        dom_lo = vmin - max(0.0, float(cut)) * h_bw
        dom_hi = vmax + max(0.0, float(cut)) * h_bw
        grid_v = [round(dom_lo + (dom_hi - dom_lo) * i / (n_grid - 1), 6) for i in range(n_grid)]
        inv_norm = 1.0 / (n * h_bw * math.sqrt(2.0 * math.pi))
        raw_dens = []
        for g in grid_v:
            acc = 0.0
            for xv in arr:
                u = (g - xv) / h_bw
                if abs(u) < 4.5:
                    acc += math.exp(-0.5 * u * u)
            raw_dens.append(acc * inv_norm)

    jitter_pts: list[list[float]] = []
    if want_jitter:
        chosen = arr if n <= 160 else [arr[int(round(i * (n - 1) / 159.0))] for i in range(160)]
        for j_i, yv in enumerate(chosen):
            u_off = ((j_i * 0.618033988749895 + seed_idx * 0.37 + 0.17) % 1.0) * 2.0 - 1.0
            jitter_pts.append([round(u_off, 4), round(yv, 6)])

    return {
        "n": n,
        "grid_v": grid_v,
        "raw_dens": raw_dens,
        "q1": round(q1, 6),
        "med": round(med, 6),
        "q3": round(q3, 6),
        "mean": round(mean_v, 6),
        "whislo": round(whislo, 6),
        "whishi": round(whishi, 6),
        "vmin": round(vmin, 6),
        "vmax": round(vmax, 6),
        "jitter_pts": jitter_pts,
    }


def _is_pair_of_distributions(val: Any) -> bool:
    if not isinstance(val, (tuple, list)) or len(val) != 2:
        return False
    a, b = val[0], val[1]
    return (
        isinstance(a, Iterable)
        and not isinstance(a, (str, bytes, Mapping))
        and isinstance(b, Iterable)
        and not isinstance(b, (str, bytes, Mapping))
    )


@dataclass
class _ViolinEntry:
    uid: str
    label: str
    cat_label: str
    slot_idx: int
    side: str
    samples: list[float]
    color: str | None = None
    icon_id: str | None = None


class Violinplot(Axis2D):
    """Kernel density violin & comparative split/raincloud chart (`Visual` -> `Axis2D` -> `Violinplot`)."""

    kind: str = "violinplot"

    def __init__(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        split: bool = False,
        split_labels: tuple[str, str] | Sequence[str] | None = None,
        side: str = "both",
        inner: str | None = "box",
        points: bool = False,
        jitter: bool | None = None,
        showmeans: bool = False,
        bw: str | float = "silverman",
        cut: float = 0.0,
        scale: str = "width",
        gradient: bool = True,
        orientation: str = "v",
        sort: str | bool | None = None,
        width: float = 0.76,
        linewidth: float = 1.8,
        alpha: float = 0.78,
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
        legend: bool | str | None = None,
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
        eff_leg = (True if split else False) if legend is None else legend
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
            legend=eff_leg,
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
        self.split = bool(split)
        self.split_labels = (
            (str(split_labels[0]), str(split_labels[1]))
            if (split_labels is not None and len(split_labels) >= 2)
            else None
        )
        self.side = _normalize_violin_side(side)
        self.inner = _normalize_violin_inner(inner)
        self.points = bool(jitter) if jitter is not None else bool(points)
        self.showmeans = bool(showmeans)
        self.bw = bw
        self.cut = max(0.0, float(cut))
        self.scale = _normalize_violin_scale(scale)
        self.gradient = bool(gradient)
        self.orientation = normalize_bar_orientation(orientation)
        self.sort = normalize_bar_sort(sort)
        self.violin_width = max(0.18, min(0.95, float(width)))
        self.linewidth = max(0.8, float(linewidth))
        self.alpha = max(0.10, min(1.0, float(alpha)))
        self.cmap = str(cmap).strip().lower() if cmap is not None else None
        if self.cmap is not None and self.cmap not in FIELD_COLORMAPS:
            raise ValueError(f"Invalid Violinplot cmap={cmap!r}. Expected one of {sorted(FIELD_COLORMAPS)}.")
        self.unit = str(unit)
        self.precision = precision

        self._entries: list[_ViolinEntry] = []
        self._categories: list[str] = []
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
            self.violinplot(
                data,
                labels=labels,
                split=split,
                split_labels=split_labels,
                side=side,
                color=color,
                cmap=cmap,
                icon=icon,
                label=label,
            )

    def _build_entries_from_raw(
        self,
        data: Any,
        labels: Sequence[str] | None,
        single_label: str,
        split_flag: bool,
        side_val: str,
        color_raw: Any,
        icon_raw: Any,
        base_slot: int = 0,
    ) -> tuple[list[str], list[_ViolinEntry]]:
        pal = (
            [str(c) for c in color_raw]
            if (isinstance(color_raw, Sequence) and not isinstance(color_raw, str) and color_raw)
            else None
        )
        single_c = str(color_raw) if isinstance(color_raw, str) else None
        def_ic = _normalize_bar_icon(icon_raw, self._icons) if isinstance(icon_raw, (Icon, str)) else None

        # Case A: split=True with dict of (left_samples, right_samples) per category
        if split_flag and isinstance(data, Mapping) and data and all(_is_pair_of_distributions(v) for v in data.values()):
            cats_out: list[str] = []
            entries_out: list[_ViolinEntry] = []
            sl_a, sl_b = self.split_labels or ("Left", "Right")
            c_left = pal[0] if pal else (single_c or "#f97316")
            c_right = pal[1 % len(pal)] if pal else "#22c55e"
            ic_list = _expand_bar_icons(icon_raw, len(data), def_ic, self._icons)
            for idx, (cat_k, (seq_l, seq_r)) in enumerate(data.items()):
                c_str = str(cat_k)
                cats_out.append(c_str)
                slot_i = base_slot + idx
                entries_out.append(
                    _ViolinEntry(
                        uid=f"vp_{slot_i}_L_{c_str}",
                        label=sl_a,
                        cat_label=c_str,
                        slot_idx=slot_i,
                        side="left",
                        samples=[float(x) for x in seq_l if _is_scalar_number(x)],
                        color=c_left,
                        icon_id=ic_list[idx],
                    )
                )
                entries_out.append(
                    _ViolinEntry(
                        uid=f"vp_{slot_i}_R_{c_str}",
                        label=sl_b,
                        cat_label=c_str,
                        slot_idx=slot_i,
                        side="right",
                        samples=[float(x) for x in seq_r if _is_scalar_number(x)],
                        color=c_right,
                        icon_id=None,
                    )
                )
            return (cats_out, entries_out)

        # Normalize standard groups
        groups: list[tuple[str, list[float]]] = []
        if isinstance(data, Mapping):
            for k_lbl, v_seq in data.items():
                groups.append((str(k_lbl), [float(x) for x in v_seq if _is_scalar_number(x)]))
        else:
            seq = data.tolist() if hasattr(data, "tolist") else list(data)
            if seq and isinstance(seq[0], Iterable) and not isinstance(seq[0], (str, bytes)):
                for i, sub in enumerate(seq):
                    lbl_i = str(labels[i]) if (labels and i < len(labels)) else (single_label if len(seq) == 1 and single_label else f"Group {i + 1}")
                    groups.append((lbl_i, [float(x) for x in sub if _is_scalar_number(x)]))
            else:
                lbl_0 = str(labels[0]) if (labels and len(labels) >= 1) else (single_label or "Distribution")
                groups.append((lbl_0, [float(x) for x in seq if _is_scalar_number(x)]))

        k = len(groups)
        if k == 0:
            return ([], [])

        # Case B: split=True with 2 groups (or even number of groups paired on shared slots!)
        if split_flag and k >= 2 and k % 2 == 0:
            cats_pair: list[str] = []
            entries_pair: list[_ViolinEntry] = []
            ic_list = _expand_bar_icons(icon_raw, k, def_ic, self._icons)
            for p_idx in range(k // 2):
                lbl_l, s_l = groups[2 * p_idx]
                lbl_r, s_r = groups[2 * p_idx + 1]
                cat_lbl = f"{lbl_l} vs {lbl_r}" if k == 2 else f"Pair {p_idx + 1}"
                cats_pair.append(cat_lbl)
                slot_i = base_slot + p_idx
                col_l = pal[(2 * p_idx) % len(pal)] if pal else (single_c or "#f97316")
                col_r = pal[(2 * p_idx + 1) % len(pal)] if pal else "#22c55e"
                entries_pair.append(
                    _ViolinEntry(
                        uid=f"vp_{slot_i}_L_{lbl_l}",
                        label=lbl_l,
                        cat_label=cat_lbl,
                        slot_idx=slot_i,
                        side="left",
                        samples=s_l,
                        color=col_l,
                        icon_id=ic_list[2 * p_idx],
                    )
                )
                entries_pair.append(
                    _ViolinEntry(
                        uid=f"vp_{slot_i}_R_{lbl_r}",
                        label=lbl_r,
                        cat_label=cat_lbl,
                        slot_idx=slot_i,
                        side="right",
                        samples=s_r,
                        color=col_r,
                        icon_id=ic_list[2 * p_idx + 1],
                    )
                )
            return (cats_pair, entries_pair)

        # Case C: Standard 1 violin (or half-violin) per slot
        ic_list = _expand_bar_icons(icon_raw, k, def_ic, self._icons)
        cats_std: list[str] = []
        entries_std: list[_ViolinEntry] = []
        for i, (g_lbl, g_samp) in enumerate(groups):
            slot_i = base_slot + i
            cats_std.append(g_lbl)
            c_i = (
                pal[i % len(pal)]
                if pal
                else (single_c or (sample_field_colormap_hex(i / max(1, k - 1), self.cmap) if self.cmap else None))
            )
            entries_std.append(
                _ViolinEntry(
                    uid=f"vp_{slot_i}_{g_lbl}",
                    label=g_lbl,
                    cat_label=g_lbl,
                    slot_idx=slot_i,
                    side=side_val,
                    samples=g_samp,
                    color=c_i,
                    icon_id=ic_list[i],
                )
            )
        return (cats_std, entries_std)

    def violinplot(
        self,
        data: Any,
        *,
        labels: Sequence[str] | None = None,
        split: bool | None = None,
        split_labels: tuple[str, str] | Sequence[str] | None = None,
        side: str | None = None,
        inner: str | None = None,
        points: bool | None = None,
        jitter: bool | None = None,
        showmeans: bool | None = None,
        orientation: str | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        label: str = "",
        card_title: str | None = None,
        xlabel: str | None = None,
        ylabel: str | None = None,
    ) -> Violinplot:
        """Add one or more sample distributions to this `Violinplot` chart."""
        if split is not None:
            self.split = bool(split)
            if self.split and self.legend == "none":
                self.legend = "top"
        if split_labels is not None and len(split_labels) >= 2:
            self.split_labels = (str(split_labels[0]), str(split_labels[1]))
        if side is not None:
            self.side = _normalize_violin_side(side)
        if inner is not None:
            self.inner = _normalize_violin_inner(inner)
        if jitter is not None:
            self.points = bool(jitter)
        elif points is not None:
            self.points = bool(points)
        if showmeans is not None:
            self.showmeans = bool(showmeans)
        if orientation is not None:
            self.orientation = normalize_bar_orientation(orientation)
        if cmap is not None:
            ck = str(cmap).strip().lower()
            if ck not in FIELD_COLORMAPS:
                raise ValueError(f"Invalid Violinplot cmap={cmap!r}. Expected one of {sorted(FIELD_COLORMAPS)}.")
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

        eff_side = _normalize_violin_side(side) if side is not None else self.side
        new_cats, new_entries = self._build_entries_from_raw(
            data,
            labels,
            label,
            self.split,
            eff_side,
            color,
            icon,
            base_slot=len(self._categories),
        )
        self._categories.extend(new_cats)
        self._entries.extend(new_entries)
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

    def _compile_violins_at(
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
            cats_cur, entries_cur = self._build_entries_from_raw(
                raw_d,
                self._dyn_labels,
                "",
                self.split,
                self.side,
                self._dyn_color_raw,
                self._dyn_icon_raw,
                base_slot=0,
            )
        else:
            cats_cur = list(self._categories)
            entries_cur = list(self._entries)

        want_jitter = self.points or self.inner in ("points", "stick")
        raw_stats = [
            _compile_raw_violin_stats(e.samples, self.bw, self.cut, want_jitter, idx)
            for idx, e in enumerate(entries_cur)
        ]

        if self.scale == "area":
            g_max = max((max(st["raw_dens"], default=1.0) for st in raw_stats), default=1.0) or 1.0
            norm_profiles = [[round(d / g_max, 5) for d in st["raw_dens"]] for st in raw_stats]
        elif self.scale == "count":
            g_max_c = max((max(st["raw_dens"], default=0.0) * max(1, st["n"]) for st in raw_stats), default=1.0) or 1.0
            norm_profiles = [[round((d * max(1, st["n"])) / g_max_c, 5) for d in st["raw_dens"]] for st in raw_stats]
        else:
            norm_profiles = []
            for st in raw_stats:
                l_max = max(st["raw_dens"], default=1.0) or 1.0
                norm_profiles.append([round(d / l_max, 5) for d in st["raw_dens"]])

        violins_out: list[dict[str, Any]] = []
        for idx, (e, st, prof) in enumerate(zip(entries_cur, raw_stats, norm_profiles)):
            violins_out.append(
                {
                    "uid": e.uid,
                    "label": e.label,
                    "slot": float(e.slot_idx),
                    "side": e.side,
                    "n": st["n"],
                    "grid_v": st["grid_v"],
                    "dens": prof,
                    "q1": st["q1"],
                    "med": st["med"],
                    "q3": st["q3"],
                    "mean": st["mean"],
                    "whislo": st["whislo"],
                    "whishi": st["whishi"],
                    "vmin": st["vmin"],
                    "vmax": st["vmax"],
                    "jitter_pts": st["jitter_pts"],
                    "color": e.color,
                    "icon_id": e.icon_id,
                }
            )

        if self._morph.active and violins_out and not self.split:
            by_uid = {v["uid"]: v for v in violins_out}
            if animated or float(t) > 0.0:
                items_t, slots_t = self._morph.interpolate_at(t, total_budget=total_budget)
            else:
                items_t = [it.clone() for it in self._morph.keyframes[-1]]
                slots_t = [float(i) for i in range(len(items_t))]
            reordered_v: list[dict[str, Any]] = []
            for idx_m, (it_m, sl_m) in enumerate(zip(items_t, slots_t)):
                src_v = dict(by_uid.get(it_m.uid, violins_out[idx_m % len(violins_out)]))
                src_v["label"] = it_m.label
                src_v["slot"] = float(sl_m)
                if it_m.color is not None:
                    src_v["color"] = it_m.color
                if it_m.icon is not None:
                    src_v["icon_id"] = it_m.icon
                reordered_v.append(src_v)
            violins_out = reordered_v
            cats_cur = [str(v["label"]) for v in violins_out]
        elif self.sort is not None and not self.split and len(violins_out) > 1:
            desc = self.sort == "desc"
            violins_out = sorted(violins_out, key=lambda v: float(v["med"]), reverse=desc)
            for idx_s, v in enumerate(violins_out):
                v["slot"] = float(idx_s)
            cats_cur = [str(v["label"]) for v in violins_out]

        return (cats_cur, violins_out)

    def get_data(self) -> list[MorphItem]:
        """Extract one self-sufficient, median-sortable `MorphItem` per violin."""
        _, violins = self._compile_violins_at(t=0.0, step_index=0)
        return [
            MorphItem(
                uid=str(v["uid"]),
                label=str(v["label"]),
                value=float(v["med"]),
                color=v.get("color"),
                icon=v.get("icon_id"),
            )
            for v in violins
        ]

    def switch(
        self,
        swaps_or_items: Any,
        second_idx: int | None = None,
        *,
        step_duration: float | None = None,
    ) -> Violinplot:
        """Swap or reorder violins smoothly across slots (`(i, j)` or `sorted(vp.get_data())`)."""
        if self.split:
            raise ValueError("Violinplot.switch(...) applies to standard unsplit violins (`split=False`).")
        if self._fn_source is not None or self._iter_source is not None:
            raise RuntimeError("Cannot call .switch() on a dynamic callable/generator Violinplot.")
        cur = self.get_data()
        if not cur:
            return self
        nxt = resolve_switch_state(cur, swaps_or_items, second_idx)
        self._morph.record(cur, nxt, step_duration=step_duration)
        by_uid = {e.uid: e for e in self._entries}
        rebuilt: list[_ViolinEntry] = []
        for idx, it in enumerate(nxt):
            if it.uid in by_uid:
                orig = by_uid[it.uid]
                rebuilt.append(
                    _ViolinEntry(
                        uid=orig.uid,
                        label=it.label,
                        cat_label=it.label,
                        slot_idx=idx,
                        side=orig.side,
                        samples=orig.samples,
                        color=it.color if it.color is not None else orig.color,
                        icon_id=it.icon if it.icon is not None else orig.icon_id,
                    )
                )
        if rebuilt:
            self._entries = rebuilt
            self._categories = [e.cat_label for e in rebuilt]
        self._mutation_version += 1
        return self

    def evaluate_tick_update(self, t: float, step_index: int | None = None) -> dict[str, Any]:
        cats, violins = self._compile_violins_at(t=t, step_index=step_index, animated=True)
        return {
            "id": self.id,
            "categories": cats,
            "violins": violins,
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
                f_cats, f_vios = self._compile_violins_at(
                    t=f_i / fps,
                    step_index=f_i,
                    total_budget=bake_duration,
                    animated=True,
                )
                frames.append({"categories": f_cats, "violins": f_vios})
            cats = frames[0]["categories"]
            violins = frames[0]["violins"]
        else:
            cats, violins = self._compile_violins_at(t=t, step_index=step_index)

        used_icons: set[str] = set()
        for v in violins:
            if v.get("icon_id"):
                used_icons.add(str(v["icon_id"]))
        if frames:
            for fr in frames:
                for v in fr["violins"]:
                    if v.get("icon_id"):
                        used_icons.add(str(v["icon_id"]))

        icons_dict = {
            iid: self._icons[iid].to_dict()
            for iid in sorted(used_icons)
            if iid in self._icons
        }

        cell_tmp = {
            "orientation": self.orientation,
            "categories": cats,
            "violins": violins,
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "thresholds": [],
        }
        bx0, bx1, by0, by1 = compute_violinplot_bounds(cell_tmp, self._thresholds)
        compiled_th = [th.compile_spec(bx0, bx1, by0, by1) for th in self._thresholds]

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": "violinplot",
            "orientation": self.orientation,
            "inner": self.inner,
            "points": self.points,
            "split": self.split,
            "scale": self.scale,
            "gradient": self.gradient,
            "showmeans": self.showmeans,
            "sort": self.sort,
            "violin_width": self.violin_width,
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
            "violins": violins,
            "frames": frames,
        }


def violinplot(
    data: Any = None,
    *,
    labels: Sequence[str] | None = None,
    split: bool = False,
    split_labels: tuple[str, str] | Sequence[str] | None = None,
    side: str = "both",
    inner: str | None = "box",
    points: bool = False,
    jitter: bool | None = None,
    showmeans: bool = False,
    bw: str | float = "silverman",
    cut: float = 0.0,
    scale: str = "width",
    gradient: bool = True,
    orientation: str = "v",
    sort: str | bool | None = None,
    width: float = 0.76,
    linewidth: float = 1.8,
    alpha: float = 0.78,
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
    legend: bool | str | None = None,
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    style: Mapping[str, Any] | None = None,
    size: tuple[int, int] = (840, 460),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
) -> Violinplot:
    """Functional alias creating a standalone `Violinplot` chart."""
    return Violinplot(
        data,
        labels=labels,
        split=split,
        split_labels=split_labels,
        side=side,
        inner=inner,
        points=points,
        jitter=jitter,
        showmeans=showmeans,
        bw=bw,
        cut=cut,
        scale=scale,
        gradient=gradient,
        orientation=orientation,
        sort=sort,
        width=width,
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


# --- Shared Bounds & Silhouette Helpers + Pillow, SVG & Terminal Renderers ---


def compute_violinplot_bounds(
    cell: Mapping[str, Any],
    raw_thresholds: Sequence[Any] = (),
) -> tuple[float, float, float, float]:
    orient = str(cell.get("orientation", "v"))
    cats = list(cell.get("categories") or ())
    violins = list(cell.get("violins") or ())
    n_slots = max(1, len(cats))
    has_icons = any(bool(v.get("icon_id")) for v in violins)

    v_lo = float("inf")
    v_hi = float("-inf")
    for v in violins:
        gv = v.get("grid_v") or ()
        if gv:
            v_lo = min(v_lo, float(gv[0]))
            v_hi = max(v_hi, float(gv[-1]))
        v_lo = min(v_lo, float(v.get("vmin", v_lo)))
        v_hi = max(v_hi, float(v.get("vmax", v_hi)))

    if not math.isfinite(v_lo) or not math.isfinite(v_hi):
        v_lo, v_hi = 0.0, 1.0
    elif v_hi <= v_lo:
        v_lo -= 1.0
        v_hi += 1.0

    span_v = v_hi - v_lo
    auto_v0 = v_lo - span_v * 0.08
    auto_v1 = v_hi + span_v * (0.20 if has_icons else 0.09)
    cat_lo = -0.6
    cat_hi = n_slots - 0.4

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


def _violin_polygon_data(
    sc: float,
    hw: float,
    side: str,
    is_split: bool,
    grid_v: Sequence[float],
    dens: Sequence[float],
    orient: str,
) -> list[tuple[float, float]]:
    m = min(len(grid_v), len(dens))
    if m < 2:
        return []
    seam = hw * 0.03 if is_split else 0.0
    pts: list[tuple[float, float]] = []

    if side == "left":
        for i in range(m):
            c_l = sc - seam - max(0.0, float(dens[i])) * (hw - seam)
            pts.append((c_l, float(grid_v[i])) if orient == "v" else (float(grid_v[i]), c_l))
        for i in range(m - 1, -1, -1):
            c_0 = sc - seam
            pts.append((c_0, float(grid_v[i])) if orient == "v" else (float(grid_v[i]), c_0))
    elif side == "right":
        for i in range(m):
            c_0 = sc + seam
            pts.append((c_0, float(grid_v[i])) if orient == "v" else (float(grid_v[i]), c_0))
        for i in range(m - 1, -1, -1):
            c_r = sc + seam + max(0.0, float(dens[i])) * (hw - seam)
            pts.append((c_r, float(grid_v[i])) if orient == "v" else (float(grid_v[i]), c_r))
    else:
        for i in range(m):
            c_l = sc - max(0.0, float(dens[i])) * hw
            pts.append((c_l, float(grid_v[i])) if orient == "v" else (float(grid_v[i]), c_l))
        for i in range(m - 1, -1, -1):
            c_r = sc + max(0.0, float(dens[i])) * hw
            pts.append((c_r, float(grid_v[i])) if orient == "v" else (float(grid_v[i]), c_r))
    return pts


def _render_violinplot_pillow(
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
    inner = str(cell.get("inner", "box"))
    showpoints = bool(cell.get("points", False))
    showmeans = bool(cell.get("showmeans", False))
    is_split = bool(cell.get("split", False))
    vw_base = float(cell.get("violin_width", 0.76))
    lw = max(1, int(round(float(cell.get("linewidth", 1.8)) * s)))
    alpha = float(cell.get("alpha", 0.78))

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    cats = list(cell.get("categories") or ())
    violins = list(cell.get("violins") or ())
    n_slots = max(1, len(cats))
    thresholds = cell.get("thresholds") or []

    seen_leg: set[str] = set()
    leg_items_all: list[dict[str, Any]] = []
    if is_split:
        for idx_v, v in enumerate(violins):
            vl = str(v.get("label", "")).strip()
            if vl and vl not in seen_leg:
                seen_leg.add(vl)
                leg_items_all.append({"label": vl, "color": v.get("color") or pick_series_color(None, idx_v, cs["accent"]), "linestyle": "solid"})
    for th in thresholds:
        if th.get("in_legend") and str(th.get("label", "")).strip():
            leg_items_all.append({"label": th["label"], "color": th.get("color"), "linestyle": th.get("linestyle", "dashed")})

    leg_mode = normalize_legend_pos(cell.get("legend", False))
    eff_leg = leg_mode if leg_items_all else "none"

    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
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

    pad_x = 20.0 * s
    leg_row_h = 18.0 * fscale * s
    leg_rows = (
        _pack_legend_rows(leg_items_all, cs, is_rev, cw - pad_x * 2.0, lambda lbl: tdraw.textlength(lbl, font=f_leg), 19.0 * fscale * s, 16.0 * fscale * s)
        if eff_leg != "none"
        else []
    )
    leg_h = len(leg_rows) * leg_row_h + (6.0 * s if leg_rows else 0.0)
    top_leg_y0 = (34.0 if has_header else 12.0) * fscale * s
    top_pad = top_leg_y0 + (leg_h if eff_leg == "top" else 4.0 * s)
    axes_bot_h = (42.0 if xlabel else 26.0) * fscale * s
    bot_pad = axes_bot_h + (leg_h if eff_leg == "bottom" else 0.0)

    if label:
        fit_hdr = _truncate_text_pillow(tdraw, label, f_hdr, cw - pad_x * 2.0)
        tdraw.text((pad_x, 13.0 * fscale * s), fit_hdr, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    x0, x1, y0, y1 = compute_violinplot_bounds(cell)
    eps_x, eps_y = (x1 - x0) * 1e-6, (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 5, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 5, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]

    if orient == "v":
        max_left_w = max((tdraw.textlength(format_tick_number(t), font=f_tick) for t in y_ticks), default=22.0 * s)
    else:
        max_left_w = min(115.0 * fscale * s, max((tdraw.textlength(c, font=f_cat) for c in cats), default=28.0 * s))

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

    pw_i, ph_i = max(4, int(round(ax_w))), max(4, int(round(ax_h)))
    plot_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
    if thresholds:
        plot_layer = render_thresholds_pillow_fills(plot_layer, thresholds, to_lx, to_ly, rgba)
    pdraw = ImageDraw.Draw(plot_layer)

    hw = vw_base * 0.5
    for idx, v in enumerate(violins):
        v_col = str(v.get("color") or "") or pick_series_color(None, idx, cs["accent"])
        raw_slot = float(v.get("slot", idx))
        sc = float(n_slots - 1) - raw_slot if orient == "h" else raw_slot
        side = str(v.get("side", "both"))
        gv = [float(x) for x in (v.get("grid_v") or ())]
        dens = [float(x) for x in (v.get("dens") or ())]

        # 1. Violin KDE body
        poly_d = _violin_polygon_data(sc, hw, side, is_split, gv, dens, orient)
        if len(poly_d) >= 4:
            poly_px = [(to_lx(p[0]), to_ly(p[1])) for p in poly_d]
            pdraw.polygon(poly_px, fill=rgba(v_col, alpha * 0.42))
            pdraw.line([*poly_px, poly_px[0]], fill=rgba(v_col, min(1.0, alpha + 0.18)), width=lw)

        # 2. Optional raincloud / inner jittered points
        if showpoints or inner == "points":
            pt_r = 2.3 * s
            for u_off, yv in v.get("jitter_pts") or ():
                if side == "right" and showpoints:
                    c_pos = sc - (0.10 + 0.62 * abs(float(u_off))) * hw
                elif side == "left" and showpoints:
                    c_pos = sc + (0.10 + 0.62 * abs(float(u_off))) * hw
                else:
                    loc_d = _interp_1d_profile(gv, dens, float(yv))
                    c_pos = sc + float(u_off) * hw * max(0.12, loc_d * 0.65)
                jx = to_lx(c_pos if orient == "v" else float(yv))
                jy = to_ly(float(yv) if orient == "v" else c_pos)
                pdraw.ellipse([jx - pt_r, jy - pt_r, jx + pt_r, jy + pt_r], fill=rgba(v_col, 0.55))

        # 3. Inner anatomy ('box', 'quartiles', 'stick')
        q1, med, q3 = float(v["q1"]), float(v["med"]), float(v["q3"])
        wlo, whi = float(v["whislo"]), float(v["whishi"])
        if inner == "box":
            off_c = (-hw * 0.14 if side == "left" else (hw * 0.14 if side == "right" else 0.0))
            bc = sc + off_c
            ibw = hw * (0.10 if side != "both" else 0.13)
            if orient == "v":
                pdraw.line([(to_lx(bc), to_ly(wlo)), (to_lx(bc), to_ly(whi))], fill=rgba("#0f172a", 0.88), width=max(1, int(round(1.6 * s))))
                rx0, rx1 = sorted((to_lx(bc - ibw), to_lx(bc + ibw)))
                ry0, ry1 = sorted((to_ly(q3), to_ly(q1)))
                pdraw.rounded_rectangle([rx0, ry0, max(rx0 + 1, rx1), max(ry0 + 1, ry1)], radius=max(1, int(2 * s)), fill=rgba("#0f172a", 0.88), outline=rgba(_mix_hex(v_col, "#ffffff", 0.35), 0.9), width=max(1, int(round(s))))
                mx_p, my_p = to_lx(bc), to_ly(med)
            else:
                pdraw.line([(to_lx(wlo), to_ly(bc)), (to_lx(whi), to_ly(bc))], fill=rgba("#0f172a", 0.88), width=max(1, int(round(1.6 * s))))
                rx0, rx1 = sorted((to_lx(q1), to_lx(q3)))
                ry0, ry1 = sorted((to_ly(bc + ibw), to_ly(bc - ibw)))
                pdraw.rounded_rectangle([rx0, ry0, max(rx0 + 1, rx1), max(ry0 + 1, ry1)], radius=max(1, int(2 * s)), fill=rgba("#0f172a", 0.88), outline=rgba(_mix_hex(v_col, "#ffffff", 0.35), 0.9), width=max(1, int(round(s))))
                mx_p, my_p = to_lx(med), to_ly(bc)
            mr = 2.8 * s
            pdraw.ellipse([mx_p - mr, my_p - mr, mx_p + mr, my_p + mr], fill=rgba("#ffffff", 0.98))
        elif inner == "quartiles":
            seam = hw * 0.03 if is_split else 0.0
            for qv, is_med in ((q1, False), (med, True), (q3, False)):
                d_q = _interp_1d_profile(gv, dens, qv)
                c_a = (sc - seam - d_q * (hw - seam)) if side in ("both", "left") else (sc + seam)
                c_b = (sc + seam + d_q * (hw - seam)) if side in ("both", "right") else (sc - seam)
                pts_q = [(to_lx(c_a), to_ly(qv)), (to_lx(c_b), to_ly(qv))] if orient == "v" else [(to_lx(qv), to_ly(c_a)), (to_lx(qv), to_ly(c_b))]
                _draw_dashed_polyline_pillow(
                    pdraw,
                    pts_q,
                    rgba("#ffffff" if is_med else _mix_hex(v_col, "#ffffff", 0.5), 0.92 if is_med else 0.78),
                    max(2 if is_med else 1, int(round((2.2 if is_med else 1.4) * s))),
                    "solid" if is_med else "dashed",
                    s,
                )
        elif inner == "stick":
            for _, yv in (v.get("jitter_pts") or ())[:90]:
                d_s = _interp_1d_profile(gv, dens, float(yv)) * 0.75
                c_a = sc - d_s * hw if side != "right" else sc
                c_b = sc + d_s * hw if side != "left" else sc
                pts_s = [(to_lx(c_a), to_ly(float(yv))), (to_lx(c_b), to_ly(float(yv)))] if orient == "v" else [(to_lx(float(yv)), to_ly(c_a)), (to_lx(float(yv)), to_ly(c_b))]
                pdraw.line(pts_s, fill=rgba("#ffffff", 0.35), width=max(1, int(round(s))))

        if showmeans:
            mv = float(v["mean"])
            mx_m = to_lx(sc if orient == "v" else mv)
            my_m = to_ly(mv if orient == "v" else sc)
            dr = 3.8 * s
            pdraw.polygon([(mx_m, my_m - dr), (mx_m + dr, my_m), (mx_m, my_m + dr), (mx_m - dr, my_m)], fill=rgba("#ffffff", 0.95), outline=rgba(v_col, 1.0))

        ic_id = v.get("icon_id")
        if ic_id and ic_id in icons_map:
            ic_px = 18.0 * fscale * s
            top_v = float(gv[-1]) if gv else whi
            ix = to_lx(sc) if orient == "v" else (to_lx(top_v) + ic_px * 0.72)
            iy = (to_ly(top_v) - ic_px * 0.72) if orient == "v" else to_ly(sc)
            draw_icon_on_pillow(plot_layer, icons_map[ic_id], ix, iy, ic_px, v_col)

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
        slot_px_w = ax_w / max(1, n_slots)
        for idx_c, c_lbl in enumerate(cats):
            sc_c = float(violins[idx_c]["slot"]) if (not is_split and idx_c < len(violins)) else float(idx_c)
            fit_c = _truncate_text_pillow(tdraw, c_lbl, f_cat, max(28.0 * s, slot_px_w - 6.0 * s))
            tdraw.text((ax_x + to_lx(sc_c), ax_y + ax_h + 7.0 * s), fit_c, fill=rgba(txt_hex, 0.92), font=f_cat, anchor="mt")
    else:
        for xt in x_ticks:
            tdraw.text((ax_x + to_lx(xt), ax_y + ax_h + 7.0 * s), format_tick_number(xt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")
        for idx_c, c_lbl in enumerate(cats):
            raw_sc = float(violins[idx_c]["slot"]) if (not is_split and idx_c < len(violins)) else float(idx_c)
            sc_c = float(n_slots - 1) - raw_sc
            fit_c = _truncate_text_pillow(tdraw, c_lbl, f_cat, max_left_w + 4.0 * s)
            tdraw.text((ax_x - 8.0 * s, ax_y + to_ly(sc_c)), fit_c, fill=rgba(txt_hex, 0.92), font=f_cat, anchor="rm")

    if leg_rows:
        base_leg_y = top_leg_y0 if eff_leg == "top" else (ax_y + ax_h + axes_bot_h)
        sw_len, sw_gap, it_gap = 14.0 * fscale * s, 5.0 * fscale * s, 16.0 * fscale * s
        for r_i, row_items in enumerate(leg_rows):
            leg_cy = base_leg_y + (r_i + 0.5) * leg_row_h
            cur_x = pad_x
            for s_lbl, s_col, ls, item_w in row_items:
                _draw_dashed_polyline_pillow(tdraw, [(cur_x, leg_cy), (cur_x + sw_len, leg_cy)], rgba(s_col, 1.0), max(1, int(round(2.4 * s))), ls, s)
                tdraw.text((cur_x + sw_len + sw_gap, leg_cy), s_lbl, fill=rgba(txt_hex, min(1.0, txt_op * 0.92)), font=f_leg, anchor="lm")
                cur_x += item_w + it_gap


def _render_violinplot_svg(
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
    inner = str(cell.get("inner", "box"))
    showpoints = bool(cell.get("points", False))
    is_split = bool(cell.get("split", False))
    vw_base = float(cell.get("violin_width", 0.76))
    lw = float(cell.get("linewidth", 1.8))
    alpha = float(cell.get("alpha", 0.78))
    icons_map: dict[str, Any] = cell.get("icons") or {}

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    cats = list(cell.get("categories") or ())
    violins = list(cell.get("violins") or ())
    n_slots = max(1, len(cats))
    thresholds = cell.get("thresholds") or []
    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    ink_hex = html.escape(cs["reverse_ink"] if is_rev else cs["muted"])
    txt_hex = html.escape(cs["reverse_ink"] if is_rev else cs["text"])

    x0, x1, y0, y1 = compute_violinplot_bounds(cell)
    left_pad = (76.0 if orient == "h" else 46.0) * fscale
    top_pad = (38.0 if has_header else 14.0) * fscale
    bot_pad = 30.0 * fscale
    ax_x, ax_y = rx + left_pad, ry + top_pad
    ax_w, ax_h = max(40.0, rw - left_pad - 18.0), max(40.0, rh - top_pad - bot_pad)

    def to_sx(xv: float) -> float:
        return ax_x + ((xv - x0) / (x1 - x0)) * ax_w

    def to_sy(yv: float) -> float:
        return ax_y + ax_h - ((yv - y0) / (y1 - y0)) * ax_h

    out: list[str] = []
    if label:
        out.append(f'  <text x="{rx + 20.0:.1f}" y="{ry + 24.0 * fscale:.1f}" fill="{txt_hex}" font-family="{fam_esc}" font-size="{14.0 * fscale:.1f}" font-weight="700">{html.escape(label)}</text>')

    if thresholds:
        out.extend(render_thresholds_svg_fills(thresholds, to_sx, to_sy))

    hw = vw_base * 0.5
    for idx, v in enumerate(violins):
        v_col = str(v.get("color") or "") or pick_series_color(None, idx, cs["accent"])
        v_esc = html.escape(v_col)
        raw_slot = float(v.get("slot", idx))
        sc = float(n_slots - 1) - raw_slot if orient == "h" else raw_slot
        side = str(v.get("side", "both"))
        gv = [float(x) for x in (v.get("grid_v") or ())]
        dens = [float(x) for x in (v.get("dens") or ())]

        poly_d = _violin_polygon_data(sc, hw, side, is_split, gv, dens, orient)
        if len(poly_d) >= 4:
            cmds = [f"M {to_sx(poly_d[0][0]):.2f} {to_sy(poly_d[0][1]):.2f}"] + [f"L {to_sx(p[0]):.2f} {to_sy(p[1]):.2f}" for p in poly_d[1:]]
            out.append(f'  <path d="{" ".join(cmds)} Z" fill="{v_esc}" fill-opacity="{alpha * 0.42:.2f}" stroke="{v_esc}" stroke-width="{lw:.2f}" stroke-linejoin="round" />')

        if showpoints or inner == "points":
            for u_off, yv in v.get("jitter_pts") or ():
                c_pos = (sc - (0.10 + 0.62 * abs(float(u_off))) * hw) if (side == "right" and showpoints) else ((sc + (0.10 + 0.62 * abs(float(u_off))) * hw) if (side == "left" and showpoints) else sc + float(u_off) * hw * 0.35)
                jx = to_sx(c_pos if orient == "v" else float(yv))
                jy = to_sy(float(yv) if orient == "v" else c_pos)
                out.append(f'  <circle cx="{jx:.2f}" cy="{jy:.2f}" r="2.2" fill="{v_esc}" fill-opacity="0.55" />')

        q1, med, q3 = float(v["q1"]), float(v["med"]), float(v["q3"])
        wlo, whi = float(v["whislo"]), float(v["whishi"])
        if inner == "box":
            off_c = (-hw * 0.14 if side == "left" else (hw * 0.14 if side == "right" else 0.0))
            bc = sc + off_c
            ibw = hw * 0.12
            if orient == "v":
                out.append(f'  <line x1="{to_sx(bc):.2f}" y1="{to_sy(wlo):.2f}" x2="{to_sx(bc):.2f}" y2="{to_sy(whi):.2f}" stroke="#0f172a" stroke-width="1.6" />')
                rx0, rx1 = sorted((to_sx(bc - ibw), to_sx(bc + ibw)))
                ry0, ry1 = sorted((to_sy(q3), to_sy(q1)))
                out.append(f'  <rect x="{rx0:.2f}" y="{ry0:.2f}" width="{max(1.0, rx1 - rx0):.2f}" height="{max(1.0, ry1 - ry0):.2f}" rx="2" fill="#0f172a" />')
                out.append(f'  <circle cx="{to_sx(bc):.2f}" cy="{to_sy(med):.2f}" r="2.8" fill="#ffffff" />')
            else:
                out.append(f'  <line x1="{to_sx(wlo):.2f}" y1="{to_sy(bc):.2f}" x2="{to_sx(whi):.2f}" y2="{to_sy(bc):.2f}" stroke="#0f172a" stroke-width="1.6" />')
                rx0, rx1 = sorted((to_sx(q1), to_sx(q3)))
                ry0, ry1 = sorted((to_sy(bc + ibw), to_sy(bc - ibw)))
                out.append(f'  <rect x="{rx0:.2f}" y="{ry0:.2f}" width="{max(1.0, rx1 - rx0):.2f}" height="{max(1.0, ry1 - ry0):.2f}" rx="2" fill="#0f172a" />')
                out.append(f'  <circle cx="{to_sx(med):.2f}" cy="{to_sy(bc):.2f}" r="2.8" fill="#ffffff" />')
        elif inner == "quartiles":
            seam = hw * 0.03 if is_split else 0.0
            for qv, is_med in ((q1, False), (med, True), (q3, False)):
                d_q = _interp_1d_profile(gv, dens, qv)
                c_a = (sc - seam - d_q * (hw - seam)) if side in ("both", "left") else (sc + seam)
                c_b = (sc + seam + d_q * (hw - seam)) if side in ("both", "right") else (sc - seam)
                dash = "" if is_med else ' stroke-dasharray="3.5 2.5"'
                if orient == "v":
                    out.append(f'  <line x1="{to_sx(c_a):.2f}" y1="{to_sy(qv):.2f}" x2="{to_sx(c_b):.2f}" y2="{to_sy(qv):.2f}" stroke="#ffffff" stroke-width="{2.1 if is_med else 1.3:.1f}"{dash} />')
                else:
                    out.append(f'  <line x1="{to_sx(qv):.2f}" y1="{to_sy(c_a):.2f}" x2="{to_sx(qv):.2f}" y2="{to_sy(c_b):.2f}" stroke="#ffffff" stroke-width="{2.1 if is_med else 1.3:.1f}"{dash} />')

        ic_id = v.get("icon_id")
        if ic_id and ic_id in icons_map:
            ic_px = 18.0 * fscale
            top_v = float(gv[-1]) if gv else whi
            ix = to_sx(sc) if orient == "v" else (to_sx(top_v) + ic_px * 0.72)
            iy = (to_sy(top_v) - ic_px * 0.72) if orient == "v" else to_sy(sc)
            out.append(render_icon_svg_markup(icons_map[ic_id], ix, iy, ic_px, v_col))

    if thresholds:
        out.extend(render_thresholds_svg_overlays(thresholds, to_sx, to_sy, ax_x, ax_y, ax_w, ax_h, fam_esc, fscale))

    out.append(f'  <path d="M {ax_x:.1f} {ax_y:.1f} L {ax_x:.1f} {ax_y + ax_h:.1f} L {ax_x + ax_w:.1f} {ax_y + ax_h:.1f}" fill="none" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1.2" />')
    return out


def _render_violinplot_tui(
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
    orient = str(cell.get("orientation", "v"))

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    if label:
        hdr = f" {label}"[:inner_w]
        lines.append(f"{_ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}" if ansi else f"{hdr:<{inner_w}}")

    x0, x1, y0, y1 = compute_violinplot_bounds(cell)
    yl_w = 7
    plot_cw = max(8, inner_w - yl_w - 1)
    plot_ch = max(3, interior_h - len(lines) - 1)
    braille = BrailleCanvas(plot_cw, plot_ch)
    pw_dots, ph_dots = plot_cw * 2, plot_ch * 4

    def to_bx(xv: float) -> int:
        return max(0, min(pw_dots - 1, int(round(((xv - x0) / (x1 - x0)) * (pw_dots - 1)))))

    def to_by(yv: float) -> int:
        return max(0, min(ph_dots - 1, int(round((1.0 - (yv - y0) / (y1 - y0)) * (ph_dots - 1)))))

    cats = list(cell.get("categories") or ())
    violins = list(cell.get("violins") or ())
    n_slots = max(1, len(cats))
    hw = float(cell.get("violin_width", 0.76)) * 0.5
    is_split = bool(cell.get("split", False))

    for idx, v in enumerate(violins):
        v_col = str(v.get("color") or "") or pick_series_color(None, idx, primary_accent)
        raw_slot = float(v.get("slot", idx))
        sc = float(n_slots - 1) - raw_slot if orient == "h" else raw_slot
        poly_d = _violin_polygon_data(sc, hw, str(v.get("side", "both")), is_split, v.get("grid_v") or (), v.get("dens") or (), orient)
        for i in range(len(poly_d)):
            p0, p1 = poly_d[i], poly_d[(i + 1) % len(poly_d)]
            braille.draw_line(to_bx(p0[0]), to_by(p0[1]), to_bx(p1[0]), to_by(p1[1]), v_col)

    b_rows = braille.render_rows(ansi=ansi)
    m_seq = _ansi_fg(cs["muted"], ansi)
    for r_i, brow in enumerate(b_rows):
        yv = y1 - (r_i / max(1, plot_ch - 1)) * (y1 - y0)
        yl_txt = f"{format_tick_number(yv):>{yl_w - 1}}│" if r_i in (0, plot_ch // 2, plot_ch - 1) else f"{'':>{yl_w - 1}}│"
        lines.append(f"{m_seq}{yl_txt}{rst}{brow}")

    foot = f"{'':>{yl_w}}{'  '.join(cats[:4])}"[:inner_w]
    lines.append(f"{m_seq}{foot:<{inner_w}}{rst}" if ansi else f"{foot:<{inner_w}}")
    while len(lines) < interior_h:
        lines.append(" " * inner_w)
    return lines[:interior_h]


register_chart_renderers(
    "violinplot",
    pillow=_render_violinplot_pillow,
    svg=_render_violinplot_svg,
    tui=_render_violinplot_tui,
)
