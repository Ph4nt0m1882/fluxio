"""Level-3 1D Histogram (`Visual` -> `Axis2D` -> `Hist`) supporting:
- automatic pure-Python binning (`'auto'`, `'fd'`, `'sturges'`, `'sqrt'`, `int`, or explicit `edges`),
- synchronized multi-distribution binning (via `{label: samples}` dict or chained `.hist(...)`),
- `stat='count' | 'density' | 'probability' | 'percent'` (`density=True`) and `cumulative=False | True | -1`,
- `histtype='bar' | 'stepfilled' | 'step' | 'stack' | 'dodge'`,
- smooth Silverman Gaussian `kde=True` curve auto-scaled to match `stat`,
- `orientation='v' | 'h'`, `fx.Threshold`, live `f(t)` / generators, and all 3 renderers."""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass
import html
import math
from typing import Any

from PIL import Image, ImageDraw

from ..morph import MorphItem, MorphTimeline, resolve_switch_state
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
    FIELD_COLORMAPS,
    Axis2D,
    compute_axis_ticks,
    format_tick_number,
    normalize_legend_pos,
    pick_series_color,
    sample_field_colormap_hex,
)


def _normalize_hist_cmap(raw: str | None) -> str | None:
    if raw is None:
        return None
    key = str(raw).strip().lower()
    if key in FIELD_COLORMAPS:
        return key
    raise ValueError(f"Invalid Hist cmap={raw!r}. Expected one of {sorted(FIELD_COLORMAPS)}.")
from .hist2d import _resolve_1d_edges, _to_float_seq
from .plot import (
    _draw_dashed_polyline_pillow,
    _pack_legend_rows,
    _truncate_text_pillow,
)
from ..theme import hex_to_rgb

VALID_HIST_STATS = ("count", "density", "probability", "percent")
HISTTYPE_ALIASES: dict[str, str] = {
    "bar": "bar",
    "bars": "bar",
    "overlay": "bar",
    "stepfilled": "stepfilled",
    "step_filled": "stepfilled",
    "step": "step",
    "outline": "step",
    "stack": "stack",
    "stacked": "stack",
    "barstacked": "stack",
    "dodge": "dodge",
    "side": "dodge",
    "grouped": "dodge",
}


def normalize_histtype(raw: str | None) -> str:
    if raw is None:
        return "bar"
    key = str(raw).strip().lower()
    if key in HISTTYPE_ALIASES:
        return HISTTYPE_ALIASES[key]
    raise ValueError(
        f"Invalid histtype={raw!r}. Expected 'bar', 'stepfilled', 'step', 'stack', or 'dodge'."
    )


def _compute_silverman_kde(
    vals: Sequence[float],
    weights: Sequence[float] | None,
    edges: Sequence[float],
    stat: str,
    cumulative: bool | int,
    n_pts: int = 64,
) -> tuple[list[float], list[float]]:
    n = len(vals)
    if n < 2 or len(edges) < 2:
        return ([], [])
    lo, hi = float(edges[0]), float(edges[-1])
    if hi <= lo:
        return ([], [])

    ws = list(weights) if weights is not None else [1.0] * n
    tot_w = sum(ws)
    if tot_w <= 0:
        return ([], [])

    mean = sum(v * w for v, w in zip(vals, ws)) / tot_w
    var = sum(w * (v - mean) ** 2 for v, w in zip(vals, ws)) / tot_w
    std = math.sqrt(max(1e-12, var))
    s_vals = sorted(vals)
    iqr = s_vals[int(0.75 * (n - 1))] - s_vals[int(0.25 * (n - 1))]
    scale_s = min(std, iqr / 1.34) if iqr > 1e-9 else std
    bw = max((hi - lo) / 45.0, 0.9 * max(scale_s, (hi - lo) * 0.02) * (n ** (-0.2)))

    xs = [round(lo + (hi - lo) * i / (n_pts - 1), 6) for i in range(n_pts)]
    inv_norm = 1.0 / (tot_w * bw * math.sqrt(2.0 * math.pi))
    dens: list[float] = []
    for xq in xs:
        acc = 0.0
        for xv, wv in zip(vals, ws):
            u = (xq - xv) / bw
            if abs(u) < 4.5:
                acc += wv * math.exp(-0.5 * u * u)
        dens.append(acc * inv_norm)

    mean_bw = (hi - lo) / max(1, len(edges) - 1)
    if cumulative is True or (isinstance(cumulative, int) and not isinstance(cumulative, bool) and cumulative != 0):
        dx_q = (hi - lo) / max(1, n_pts - 1)
        cdf: list[float] = []
        run = 0.0
        for d in dens:
            run += d * dx_q
            cdf.append(min(1.0, run))
        if cumulative == -1:
            cdf = [max(0.0, 1.0 - c) for c in cdf]
        mult = (
            tot_w if stat == "count"
            else (100.0 if stat == "percent" else 1.0)
        )
        return (xs, [round(c * mult, 6) for c in cdf])

    mult = (
        tot_w * mean_bw if stat == "count"
        else (mean_bw if stat == "probability" else (100.0 * mean_bw if stat == "percent" else 1.0))
    )
    return (xs, [round(d * mult, 6) for d in dens])


def _bin_1d_series(
    raw_vals: Sequence[float],
    raw_weights: Sequence[float] | None,
    edges: Sequence[float],
    stat: str,
    cumulative: bool | int,
    want_kde: bool,
) -> tuple[list[float], list[float], list[float]]:
    nb = len(edges) - 1
    counts = [0.0] * nb
    lo, hi = edges[0], edges[-1]

    f_vals: list[float] = []
    f_ws: list[float] = []
    for idx, v in enumerate(raw_vals):
        wv = raw_weights[idx] if raw_weights is not None and idx < len(raw_weights) else 1.0
        if not (math.isfinite(v) and math.isfinite(wv)):
            continue
        if v < lo or v > hi:
            continue
        ib = nb - 1 if v == hi else bisect_right(edges, v) - 1
        if 0 <= ib < nb:
            counts[ib] += wv
            f_vals.append(v)
            f_ws.append(wv)

    tot_w = sum(counts)
    out = [0.0] * nb
    if tot_w > 0:
        for i in range(nb):
            dx = max(1e-12, edges[i + 1] - edges[i])
            c = counts[i]
            if stat == "density":
                out[i] = c / (tot_w * dx)
            elif stat == "probability":
                out[i] = c / tot_w
            elif stat == "percent":
                out[i] = 100.0 * c / tot_w
            else:
                out[i] = c

    is_cum = cumulative is True or (isinstance(cumulative, int) and not isinstance(cumulative, bool) and cumulative != 0)
    if is_cum and nb > 0:
        if cumulative == -1:
            run = 0.0
            rev = [0.0] * nb
            for i in range(nb - 1, -1, -1):
                step_v = out[i] * (edges[i + 1] - edges[i]) if stat == "density" else out[i]
                run += step_v
                rev[i] = run
            out = rev
        else:
            run = 0.0
            fwd = [0.0] * nb
            for i in range(nb):
                step_v = out[i] * (edges[i + 1] - edges[i]) if stat == "density" else out[i]
                run += step_v
                fwd[i] = run
            out = fwd

    out_rounded = [round(v, 8) for v in out]
    if want_kde:
        kx, ky = _compute_silverman_kde(f_vals, f_ws, edges, stat, cumulative)
    else:
        kx, ky = [], []
    return (out_rounded, kx, ky)


@dataclass
class _HistSeriesEntry:
    label: str
    samples: list[float]
    weights: list[float] | None = None
    color: str | None = None
    bin_colors: list[str] | None = None
    cmap: str | None = None
    alpha: float | None = None
    kde: bool | None = None
    fn_source: Callable[[float], Sequence[float]] | None = None
    iter_source: Iterator[Sequence[float]] | None = None
    last_step: int | None = None


class Hist(Axis2D):
    """1D statistical histogram (`Visual` -> `Axis2D` -> `Hist`), strictly 2D with shared multi-series binning & optional KDE."""

    kind: str = "hist"

    def __init__(
        self,
        data: Any = None,
        *,
        bins: Any = "auto",
        range: tuple[float, float] | Sequence[float] | None = None,
        weights: Sequence[float] | None = None,
        density: bool = False,
        stat: str = "count",
        cumulative: bool | int = False,
        histtype: str = "bar",
        kde: bool = False,
        orientation: str = "v",
        gap: float = 0.06,
        bar_radius: float = 3.0,
        linewidth: float = 2.0,
        alpha: float | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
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
        eff_stat = "density" if density else str(stat).strip().lower()
        if eff_stat not in VALID_HIST_STATS:
            raise ValueError(f"Invalid Hist stat={stat!r}. Expected one of {VALID_HIST_STATS}.")
        eff_htype = normalize_histtype(histtype)
        eff_orient = normalize_bar_orientation(orientation)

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

        self.bins = bins
        self.range = (float(range[0]), float(range[1])) if range is not None else None
        self.stat = eff_stat
        self.cumulative = cumulative
        self.histtype = eff_htype
        self.kde = bool(kde)
        self.orientation = eff_orient
        self.gap = max(0.0, min(0.45, float(gap)))
        self.bar_radius = max(0.0, float(bar_radius))
        self.linewidth = max(0.8, float(linewidth))
        self.cmap = _normalize_hist_cmap(cmap)
        self.unit = str(unit)
        self.precision = precision
        self._series: list[_HistSeriesEntry] = []
        self._morph = MorphTimeline()

        if data is not None:
            self.hist(
                data,
                weights=weights,
                color=color,
                cmap=cmap,
                alpha=alpha,
                kde=kde,
                label=label,
            )

    @property
    def is_dynamic(self) -> bool:
        return any(s.fn_source is not None or s.iter_source is not None for s in self._series) or self._morph.active

    @property
    def morph_duration(self) -> float:
        return self._morph.recommended_duration()

    def get_data(self, series: int = 0) -> list[MorphItem]:
        """Extract one self-sufficient, value-sortable `MorphItem` per histogram bin (`series`, default 0)."""
        if series == 0 and self._morph.keyframes:
            return [it.clone() for it in self._morph.keyframes[-1]]
        compiled = self._compile_all_series_at(t=0.0, step_index=0)
        if not compiled or series < 0 or series >= len(compiled):
            return []
        sr = compiled[series]
        edges = sr["edges"]
        vals = sr["values"]
        cols = sr.get("colors") or []
        u_col = sr.get("color")
        nb = min(len(vals), max(0, len(edges) - 1))
        return [
            MorphItem(
                uid=f"hbin_{ib}",
                label=f"[{edges[ib]:g}, {edges[ib + 1]:g})",
                value=float(vals[ib]),
                x=0.5 * (float(edges[ib]) + float(edges[ib + 1])),
                color=(cols[ib] if ib < len(cols) and cols[ib] else u_col),
            )
            for ib in range(nb)
        ]

    def switch(
        self,
        swaps_or_items: Any,
        second_idx: int | None = None,
        *,
        step_duration: float | None = None,
        series: int = 0,
    ) -> Hist:
        """Swap or reorder histogram columns across bin slots without shrinking/growing heights during swaps."""
        if series != 0:
            raise ValueError("Hist.switch(...) currently targets primary series 0.")
        cur = self.get_data(series=0)
        if not cur:
            return self
        nxt = resolve_switch_state(cur, swaps_or_items, second_idx)
        self._morph.record(cur, nxt, step_duration=step_duration)
        self._mutation_version = getattr(self, "_mutation_version", 0) + 1
        return self

    def hist(
        self,
        data: Any,
        *,
        weights: Sequence[float] | None = None,
        bins: Any = None,
        range: tuple[float, float] | Sequence[float] | None = None,
        density: bool | None = None,
        stat: str | None = None,
        cumulative: bool | int | None = None,
        histtype: str | None = None,
        kde: bool | None = None,
        orientation: str | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        alpha: float | None = None,
        label: str = "",
        card_title: str | None = None,
        xlabel: str | None = None,
        ylabel: str | None = None,
    ) -> Hist:
        """Add one or more sample distributions to this `Hist` chart."""
        if bins is not None:
            self.bins = bins
        if range is not None:
            self.range = (float(range[0]), float(range[1]))
        if density is True:
            self.stat = "density"
        elif stat is not None:
            st_norm = str(stat).strip().lower()
            if st_norm not in VALID_HIST_STATS:
                raise ValueError(f"Invalid Hist stat={stat!r}. Expected one of {VALID_HIST_STATS}.")
            self.stat = st_norm
        if cumulative is not None:
            self.cumulative = cumulative
        if histtype is not None:
            self.histtype = normalize_histtype(histtype)
        if orientation is not None:
            self.orientation = normalize_bar_orientation(orientation)
        if card_title:
            self.label = card_title
        if xlabel:
            self.xlabel = xlabel
        if ylabel:
            self.ylabel = ylabel

        if isinstance(data, Mapping):
            pal = list(color) if isinstance(color, Sequence) and not isinstance(color, str) else None
            for idx, (k_lbl, v_seq) in enumerate(data.items()):
                c_i = pal[idx % len(pal)] if pal else (color if isinstance(color, str) else None)
                self.hist(
                    v_seq,
                    color=c_i,
                    alpha=alpha,
                    kde=kde,
                    label=str(k_lbl),
                )
            return self

        ws_list = _to_float_seq(weights) if weights is not None else None
        col_str = color if isinstance(color, str) else None
        bin_cols = (
            [str(c) for c in color]
            if (isinstance(color, Sequence) and not isinstance(color, str) and color)
            else None
        )
        eff_cmap = _normalize_hist_cmap(cmap) if cmap is not None else self.cmap

        if callable(data):
            self._series.append(
                _HistSeriesEntry(
                    label=str(label),
                    samples=[],
                    weights=ws_list,
                    color=col_str,
                    bin_colors=bin_cols,
                    cmap=eff_cmap,
                    alpha=alpha,
                    kde=kde,
                    fn_source=data,
                )
            )
        elif isinstance(data, Iterator):
            self._series.append(
                _HistSeriesEntry(
                    label=str(label),
                    samples=[],
                    weights=ws_list,
                    color=col_str,
                    bin_colors=bin_cols,
                    cmap=eff_cmap,
                    alpha=alpha,
                    kde=kde,
                    iter_source=data,
                )
            )
        else:
            vals = _to_float_seq(data)
            if ws_list is not None and len(ws_list) != len(vals):
                raise ValueError(f"weights length ({len(ws_list)}) must match data length ({len(vals)}).")
            self._series.append(
                _HistSeriesEntry(
                    label=str(label),
                    samples=vals,
                    weights=ws_list,
                    color=col_str,
                    bin_colors=bin_cols,
                    cmap=eff_cmap,
                    alpha=alpha,
                    kde=kde,
                )
            )
        self._morph.clear()
        self._mutation_version = getattr(self, "_mutation_version", 0) + 1
        return self

    def set_data(self, data: Sequence[float], *, index: int = 0, weights: Sequence[float] | None = None) -> Hist:
        """Replace raw samples of series `index` in-place."""
        vals = _to_float_seq(data)
        ws = _to_float_seq(weights) if weights is not None else None
        if index < len(self._series):
            s = self._series[index]
            s.samples = vals
            s.weights = ws
            s.fn_source = None
            s.iter_source = None
        else:
            self.hist(vals, weights=ws)
        return self

    def _evaluate_raw_samples(self, s: _HistSeriesEntry, t: float, step_index: int | None) -> list[float]:
        if s.fn_source is not None:
            return _to_float_seq(s.fn_source(t))
        if s.iter_source is not None:
            if step_index is None or step_index != s.last_step:
                s.last_step = step_index
                try:
                    s.samples = _to_float_seq(next(s.iter_source))
                except StopIteration:
                    pass
            return s.samples
        return s.samples

    def _compile_all_series_at(
        self,
        t: float = 0.0,
        step_index: int | None = None,
        *,
        total_budget: float | None = None,
        animated: bool = False,
    ) -> list[dict[str, Any]]:
        raw_per_series = [self._evaluate_raw_samples(s, t, step_index) for s in self._series]
        pooled = [v for arr in raw_per_series for v in arr if math.isfinite(v)]
        dom_lim = self.xlim if self.orientation == "v" else self.ylim
        eff_range = self.range if self.range is not None else dom_lim
        shared_edges = _resolve_1d_edges(self.bins, pooled, eff_range)

        n_ser = len(self._series)
        default_alpha = (
            0.26 if self.histtype == "stepfilled"
            else (0.92 if self.histtype in ("step", "stack", "dodge") else (0.50 if n_ser > 1 else 0.78))
        )

        out_specs: list[dict[str, Any]] = []
        for idx, (s, vals) in enumerate(zip(self._series, raw_per_series)):
            want_kde = self.kde if s.kde is None else bool(s.kde)
            b_vals, kx, ky = _bin_1d_series(
                vals,
                s.weights if (s.fn_source is None and s.iter_source is None) else None,
                shared_edges,
                self.stat,
                self.cumulative,
                want_kde,
            )
            eff_alpha = s.alpha if s.alpha is not None else default_alpha
            nb = len(b_vals)
            per_bin_cols: list[str | None] | None = None
            if s.bin_colors:
                per_bin_cols = [s.bin_colors[i % len(s.bin_colors)] for i in range(nb)]
            elif s.cmap and s.color is None and nb > 0:
                per_bin_cols = [
                    sample_field_colormap_hex(i / max(1, nb - 1), s.cmap)
                    for i in range(nb)
                ]
            sr_entry: dict[str, Any] = {
                "label": s.label,
                "edges": shared_edges,
                "values": b_vals,
                "kde_x": kx,
                "kde_y": ky,
                "color": s.color,
                "alpha": max(0.05, min(1.0, float(eff_alpha))),
            }
            if per_bin_cols is not None:
                sr_entry["colors"] = per_bin_cols
            out_specs.append(sr_entry)

        if self._morph.active and out_specs:
            if animated or float(t) > 0.0:
                items_t, slots_t = self._morph.interpolate_at(t, total_budget=total_budget)
            else:
                items_t = [it.clone() for it in self._morph.keyframes[-1]]
                slots_t = [float(i) for i in range(len(items_t))]
            out_specs[0]["values"] = [float(it.value) for it in items_t]
            out_specs[0]["colors"] = [it.color for it in items_t]
            out_specs[0]["slots"] = slots_t
            out_specs[0]["uids"] = [it.uid for it in items_t]

        return out_specs

    def evaluate_tick_update(self, t: float, *, step_index: int | None = None) -> dict[str, Any]:
        compiled = self._compile_all_series_at(t=t, step_index=step_index, animated=True)
        updates: list[dict[str, Any]] = []
        for c in compiled:
            u_item: dict[str, Any] = {
                "edges": c["edges"],
                "values": c["values"],
                "kde_x": c["kde_x"],
                "kde_y": c["kde_y"],
            }
            if c.get("colors") is not None:
                u_item["colors"] = c["colors"]
            if c.get("slots") is not None:
                u_item["slots"] = c["slots"]
            if c.get("uids") is not None:
                u_item["uids"] = c["uids"]
            updates.append(u_item)
        return {"id": self.id, "series_data": updates}

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any] | None = None,
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 60,
    ) -> dict[str, Any]:
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, int(round(bake_duration * fps)))
            per_frame = [
                self._compile_all_series_at(
                    t=i / fps,
                    step_index=i,
                    total_budget=bake_duration,
                    animated=True,
                )
                for i in range(n_frames)
            ]
            series_t0 = [dict(sr0) for sr0 in per_frame[0]]
            for s_idx, sr in enumerate(series_t0):
                frs_out: list[dict[str, Any]] = []
                for f_i in range(n_frames):
                    pf = per_frame[f_i][s_idx]
                    fr_d: dict[str, Any] = {
                        "edges": pf["edges"],
                        "values": pf["values"],
                        "kde_x": pf["kde_x"],
                        "kde_y": pf["kde_y"],
                    }
                    if pf.get("colors") is not None:
                        fr_d["colors"] = pf["colors"]
                    if pf.get("slots") is not None:
                        fr_d["slots"] = pf["slots"]
                    if pf.get("uids") is not None:
                        fr_d["uids"] = pf["uids"]
                    frs_out.append(fr_d)
                sr["frames"] = frs_out
        else:
            series_t0 = self._compile_all_series_at(t=t, step_index=step_index)
            for sr in series_t0:
                sr["frames"] = None

        resolved = (
            resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
            if theme_dict is not None
            else None
        )
        default_v_lbl = (
            "Density" if self.stat == "density"
            else ("Percent (%)" if self.stat == "percent" else ("Probability" if self.stat == "probability" else "Count"))
        )
        eff_xlbl = self.xlabel or (default_v_lbl if self.orientation == "h" else "")
        eff_ylbl = self.ylabel or (default_v_lbl if self.orientation == "v" else "")

        cell_tmp = {
            "orientation": self.orientation,
            "histtype": self.histtype,
            "series": series_t0,
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "thresholds": [],
        }
        bx0, bx1, by0, by1 = _compute_hist_bounds(cell_tmp, self._thresholds)
        compiled_th = [th.compile_spec(bx0, bx1, by0, by1) for th in self._thresholds]

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": "hist",
            "histtype": self.histtype,
            "orientation": self.orientation,
            "stat": self.stat,
            "cumulative": self.cumulative,
            "kde": self.kde,
            "gap": self.gap,
            "bar_radius": self.bar_radius,
            "linewidth": self.linewidth,
            "unit": self.unit,
            "precision": self.precision,
            "label": self.label,
            "xlabel": eff_xlbl,
            "ylabel": eff_ylbl,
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
            "thresholds": compiled_th,
            "series": series_t0,
        }


def hist(
    data: Any = None,
    *,
    bins: Any = "auto",
    range: tuple[float, float] | Sequence[float] | None = None,
    weights: Sequence[float] | None = None,
    density: bool = False,
    stat: str = "count",
    cumulative: bool | int = False,
    histtype: str = "bar",
    kde: bool = False,
    orientation: str = "v",
    gap: float = 0.06,
    bar_radius: float = 3.0,
    linewidth: float = 2.0,
    alpha: float | None = None,
    color: str | Sequence[str] | None = None,
    cmap: str | None = None,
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
    legend: bool | str = True,
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    style: Mapping[str, Any] | None = None,
    size: tuple[int, int] = (840, 460),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
) -> Hist:
    """Functional alias creating a standalone 1D `Hist` chart."""
    return Hist(
        data,
        bins=bins,
        range=range,
        weights=weights,
        density=density,
        stat=stat,
        cumulative=cumulative,
        histtype=histtype,
        kde=kde,
        orientation=orientation,
        gap=gap,
        bar_radius=bar_radius,
        linewidth=linewidth,
        alpha=alpha,
        color=color,
        cmap=cmap,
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


# --- Bounds & Geometry Helpers + Headless Renderers (Pillow, SVG & TUI) ---


def _compute_hist_bounds(
    cell: Mapping[str, Any],
    raw_thresholds: Sequence[Any] = (),
) -> tuple[float, float, float, float]:
    orient = str(cell.get("orientation", "v"))
    htype = str(cell.get("histtype", "bar"))
    series_list = cell.get("series") or []

    dom_min = float("inf")
    dom_max = float("-inf")
    val_max = 0.0

    if htype == "stack" and series_list:
        first_edges = series_list[0].get("edges") or [0.0, 1.0]
        dom_min = float(first_edges[0])
        dom_max = float(first_edges[-1])
        nb = max(0, len(first_edges) - 1)
        for ib in range(nb):
            col_sum = sum(float((sr.get("values") or [])[ib]) for sr in series_list if ib < len(sr.get("values") or []))
            val_max = max(val_max, col_sum)
    else:
        for sr in series_list:
            edges = sr.get("edges") or []
            if len(edges) >= 2:
                dom_min = min(dom_min, float(edges[0]))
                dom_max = max(dom_max, float(edges[-1]))
            for v in sr.get("values") or ():
                val_max = max(val_max, float(v))
            for ky in sr.get("kde_y") or ():
                val_max = max(val_max, float(ky))

    if not math.isfinite(dom_min) or not math.isfinite(dom_max) or dom_max <= dom_min:
        dom_min, dom_max = 0.0, 1.0
    if val_max <= 0.0:
        val_max = 1.0
    else:
        val_max *= 1.10

    x0 = dom_min if orient == "v" else 0.0
    x1 = dom_max if orient == "v" else val_max
    y0 = 0.0 if orient == "v" else dom_min
    y1 = val_max if orient == "v" else dom_max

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


def _step_silhouette_points(
    edges: Sequence[float],
    values: Sequence[float],
    orient: str,
) -> list[tuple[float, float]]:
    """Build closed/open stairs silhouette `[(x, y), ...]` across `edges` and `values`."""
    nb = min(len(values), len(edges) - 1)
    if nb <= 0:
        return []
    pts: list[tuple[float, float]] = []
    if orient == "v":
        pts.append((float(edges[0]), 0.0))
        for i in range(nb):
            v = float(values[i])
            pts.append((float(edges[i]), v))
            pts.append((float(edges[i + 1]), v))
        pts.append((float(edges[nb]), 0.0))
    else:
        pts.append((0.0, float(edges[0])))
        for i in range(nb):
            v = float(values[i])
            pts.append((v, float(edges[i])))
            pts.append((v, float(edges[i + 1])))
        pts.append((0.0, float(edges[nb])))
    return pts


def _render_hist_pillow(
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
    is_mono = cs["variant"] == "text"
    is_rev = cs["variant"] == "reverse"
    orient = str(cell.get("orientation", "v"))
    htype = str(cell.get("histtype", "bar"))
    gap_f = float(cell.get("gap", 0.06))
    lw = max(1, int(round(float(cell.get("linewidth", 2.0)) * s)))
    rad_px = max(0, int(round(float(cell.get("bar_radius", 3.0)) * s)))

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    series_list = cell.get("series") or []
    thresholds = cell.get("thresholds") or []
    leg_mode = normalize_legend_pos(cell.get("legend", True))
    leg_items_all = [
        {"label": sr.get("label", ""), "color": sr.get("color"), "linestyle": "solid"}
        for sr in series_list
        if str(sr.get("label", "")).strip()
    ] + [
        {"label": th.get("label", ""), "color": th.get("color"), "linestyle": th.get("linestyle", "dashed")}
        for th in thresholds
        if th.get("in_legend") and str(th.get("label", "")).strip()
    ]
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
    f_axis = load_font(int(round(12.0 * fscale * s)), bold=True, mono=is_mono)

    pad_x = 20.0 * s
    leg_row_h = 18.0 * fscale * s
    leg_rows = (
        _pack_legend_rows(
            leg_items_all,
            cs,
            is_rev,
            cw - pad_x * 2.0,
            lambda lbl: tdraw.textlength(lbl, font=f_leg),
            19.0 * fscale * s,
            16.0 * fscale * s,
        )
        if eff_leg != "none"
        else []
    )
    leg_h = len(leg_rows) * leg_row_h + (6.0 * s if leg_rows else 0.0)
    top_leg_y0 = (34.0 if has_header else 12.0) * fscale * s
    top_pad = top_leg_y0 + (leg_h if eff_leg == "top" else 4.0 * s)
    axes_bot_h = (42.0 if xlabel else 26.0) * fscale * s
    bot_pad = axes_bot_h + (leg_h if eff_leg == "bottom" else 0.0)

    if label:
        fit = _truncate_text_pillow(tdraw, label, f_hdr, cw - pad_x * 2.0)
        tdraw.text((pad_x, 13.0 * fscale * s), fit, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    x0, x1, y0, y1 = _compute_hist_bounds(cell)
    eps_x = (x1 - x0) * 1e-6
    eps_y = (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 5, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 5, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]
    max_yt_w = max((tdraw.textlength(format_tick_number(t), font=f_tick) for t in y_ticks), default=18.0 * s)

    ax_x = max_yt_w + (36.0 if ylabel else 18.0) * fscale * s
    ax_y = top_pad
    ax_w = max(40.0 * s, cw - ax_x - 18.0 * s)
    ax_h = max(40.0 * s, ch - top_pad - bot_pad)

    def to_lx(xv: float) -> float:
        return ((xv - x0) / (x1 - x0)) * ax_w

    def to_ly(yv: float) -> float:
        return ax_h - ((yv - y0) / (y1 - y0)) * ax_h

    if cell.get("grid", True):
        g_col = rgba(ink_hex, 0.16)
        for xt in x_ticks:
            px = ax_x + to_lx(xt)
            tdraw.line([(px, ax_y), (px, ax_y + ax_h)], fill=g_col, width=max(1, int(round(s))))
        for yt in y_ticks:
            py = ax_y + to_ly(yt)
            tdraw.line([(ax_x, py), (ax_x + ax_w, py)], fill=g_col, width=max(1, int(round(s))))

    pw_i = max(4, int(round(ax_w)))
    ph_i = max(4, int(round(ax_h)))
    plot_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
    if thresholds:
        plot_layer = render_thresholds_pillow_fills(plot_layer, thresholds, to_lx, to_ly, rgba)

    n_ser = max(1, len(series_list))
    cum_stack: dict[int, float] = {}

    for s_idx, sr in enumerate(series_list):
        s_col = pick_series_color(sr.get("color"), s_idx, cs["accent"])
        s_alpha = float(sr.get("alpha", 0.75))
        edges = [float(e) for e in (sr.get("edges") or [])]
        vals = [float(v) for v in (sr.get("values") or [])]
        nb = min(len(vals), max(0, len(edges) - 1))

        ser_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
        sdraw = ImageDraw.Draw(ser_layer)

        if htype in ("step", "stepfilled"):
            pts_d = _step_silhouette_points(edges, vals, orient)
            pts_px = [(to_lx(p[0]), to_ly(p[1])) for p in pts_d]
            if len(pts_px) >= 4:
                if htype == "stepfilled":
                    sdraw.polygon(pts_px, fill=rgba(s_col, s_alpha))
                sdraw.line(pts_px, fill=rgba(s_col, 0.96), width=lw)
        else:
            b_cols = sr.get("colors") or []
            sr_slots = sr.get("slots")
            mean_span = (edges[-1] - edges[0]) / max(1, len(edges) - 1) if len(edges) >= 2 else 1.0
            for ib in range(nb):
                v = vals[ib]
                if abs(v) <= 1e-12:
                    continue
                b_col = str(b_cols[ib]) if (ib < len(b_cols) and b_cols[ib]) else s_col
                if sr_slots is not None and ib < len(sr_slots) and len(edges) >= 2:
                    e0 = edges[0] + float(sr_slots[ib]) * mean_span
                    e1 = e0 + mean_span
                else:
                    e0, e1 = edges[ib], edges[ib + 1]
                span_e = e1 - e0
                pad_e = span_e * gap_f * 0.5
                if htype == "dodge":
                    usable = span_e - pad_e * 2.0
                    sub_w = usable / n_ser
                    d0 = e0 + pad_e + s_idx * sub_w
                    d1 = d0 + sub_w * 0.92
                    b_lo, b_hi = 0.0, v
                elif htype == "stack":
                    d0, d1 = e0 + pad_e, e1 - pad_e
                    b_lo = cum_stack.get(ib, 0.0)
                    b_hi = b_lo + v
                    cum_stack[ib] = b_hi
                else:
                    d0, d1 = e0 + pad_e, e1 - pad_e
                    b_lo, b_hi = 0.0, v

                if orient == "v":
                    rx0, rx1 = sorted((to_lx(d0), to_lx(d1)))
                    ry0, ry1 = sorted((to_ly(b_hi), to_ly(b_lo)))
                else:
                    rx0, rx1 = sorted((to_lx(b_lo), to_lx(b_hi)))
                    ry0, ry1 = sorted((to_ly(d1), to_ly(d0)))

                if rx1 - rx0 >= 0.8 and ry1 - ry0 >= 0.8:
                    r_eff = min(rad_px, int((rx1 - rx0) * 0.45), int((ry1 - ry0) * 0.45))
                    sdraw.rounded_rectangle(
                        [rx0, ry0, rx1, ry1],
                        radius=r_eff,
                        fill=rgba(b_col, s_alpha),
                        outline=rgba(b_col, min(1.0, s_alpha + 0.25)),
                        width=max(1, int(round(1.1 * s))),
                    )

        plot_layer = Image.alpha_composite(plot_layer, ser_layer)

    # KDE smooth overlays on top of bars
    pdraw = ImageDraw.Draw(plot_layer)
    for s_idx, sr in enumerate(series_list):
        kx = sr.get("kde_x") or []
        ky = sr.get("kde_y") or []
        if len(kx) >= 2 and len(kx) == len(ky):
            s_col = pick_series_color(sr.get("color"), s_idx, cs["accent"])
            k_pts = [
                (to_lx(float(dx)), to_ly(float(dy)))
                if orient == "v"
                else (to_lx(float(dy)), to_ly(float(dx)))
                for dx, dy in zip(kx, ky)
            ]
            pdraw.line(k_pts, fill=rgba(s_col, 1.0), width=max(2, int(round(2.4 * s))))

    if thresholds:
        render_thresholds_pillow_overlays(
            plot_layer, thresholds, to_lx, to_ly, rgba, load_font, fscale, s, is_mono, _draw_dashed_polyline_pillow
        )

    tdraw._image.alpha_composite(plot_layer, dest=(int(round(ax_x)), int(round(ax_y))))  # type: ignore[attr-defined]

    # Spine & ticks
    sp_col = rgba(ink_hex, 0.36)
    tdraw.line([(ax_x, ax_y), (ax_x, ax_y + ax_h), (ax_x + ax_w, ax_y + ax_h)], fill=sp_col, width=max(1, int(round(1.2 * s))))
    for xt in x_ticks:
        tdraw.text((ax_x + to_lx(xt), ax_y + ax_h + 7.0 * s), format_tick_number(xt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")
    for yt in y_ticks:
        tdraw.text((ax_x - 8.0 * s, ax_y + to_ly(yt)), format_tick_number(yt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")
    if xlabel:
        tdraw.text((ax_x + ax_w * 0.5, ax_y + ax_h + 24.0 * fscale * s), xlabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.1)), font=f_axis, anchor="mt")
    if ylabel:
        yl_im = Image.new("RGBA", (int(max(20, ax_h)), int(round(20 * fscale * s))), (0, 0, 0, 0))
        ImageDraw.Draw(yl_im).text((yl_im.width * 0.5, yl_im.height * 0.5), ylabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.1)), font=f_axis, anchor="mm")
        rot = yl_im.rotate(90, expand=True)
        tdraw._image.alpha_composite(rot, dest=(max(2, int(round(ax_x - max_yt_w - 24.0 * fscale * s))), int(round(ax_y + (ax_h - rot.height) * 0.5))))  # type: ignore[attr-defined]

    if leg_rows:
        base_leg_y = top_leg_y0 if eff_leg == "top" else (ax_y + ax_h + axes_bot_h)
        sw_len = 14.0 * fscale * s
        sw_gap = 5.0 * fscale * s
        it_gap = 16.0 * fscale * s
        for r_i, row_items in enumerate(leg_rows):
            leg_cy = base_leg_y + (r_i + 0.5) * leg_row_h
            cur_x = pad_x
            for s_lbl, s_col, ls, item_w in row_items:
                _draw_dashed_polyline_pillow(tdraw, [(cur_x, leg_cy), (cur_x + sw_len, leg_cy)], rgba(s_col, 1.0), max(1, int(round(2.4 * s))), ls, s)
                tdraw.text((cur_x + sw_len + sw_gap, leg_cy), s_lbl, fill=rgba(txt_hex, min(1.0, txt_op * 0.92)), font=f_leg, anchor="lm")
                cur_x += item_w + it_gap


def _render_hist_svg(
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
    htype = str(cell.get("histtype", "bar"))
    gap_f = float(cell.get("gap", 0.06))
    lw = float(cell.get("linewidth", 2.0))
    rad_px = float(cell.get("bar_radius", 3.0))

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    series_list = cell.get("series") or []
    thresholds = cell.get("thresholds") or []
    leg_mode = normalize_legend_pos(cell.get("legend", True))
    leg_items_all = [
        {"label": sr.get("label", ""), "color": sr.get("color"), "linestyle": "solid"}
        for sr in series_list
        if str(sr.get("label", "")).strip()
    ] + [
        {"label": th.get("label", ""), "color": th.get("color"), "linestyle": th.get("linestyle", "dashed")}
        for th in thresholds
        if th.get("in_legend") and str(th.get("label", "")).strip()
    ]
    eff_leg = leg_mode if leg_items_all else "none"

    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()
    ink_hex = html.escape(cs["reverse_ink"] if is_rev else cs["muted"])
    txt_hex = html.escape(cs["reverse_ink"] if is_rev else cs["text"])

    pad_x = 20.0
    leg_row_h = 18.0 * fscale
    leg_rows = (
        _pack_legend_rows(leg_items_all, cs, is_rev, rw - pad_x * 2.0, lambda lbl: len(lbl) * 6.8 * fscale, 19.0 * fscale, 16.0 * fscale)
        if eff_leg != "none"
        else []
    )
    leg_h = len(leg_rows) * leg_row_h + (6.0 if leg_rows else 0.0)
    top_leg_y0 = (34.0 if has_header else 12.0) * fscale
    top_pad = top_leg_y0 + (leg_h if eff_leg == "top" else 4.0)
    axes_bot_h = (42.0 if xlabel else 26.0) * fscale
    bot_pad = axes_bot_h + (leg_h if eff_leg == "bottom" else 0.0)

    x0, x1, y0, y1 = _compute_hist_bounds(cell)
    eps_x = (x1 - x0) * 1e-6
    eps_y = (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 5, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 5, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]

    ax_x = rx + (56.0 if ylabel else 42.0) * fscale
    ax_y = ry + top_pad
    ax_w = max(40.0, rw - (ax_x - rx) - 18.0)
    ax_h = max(40.0, rh - top_pad - bot_pad)

    def to_sx(xv: float) -> float:
        return ax_x + ((xv - x0) / (x1 - x0)) * ax_w

    def to_sy(yv: float) -> float:
        return ax_y + ax_h - ((yv - y0) / (y1 - y0)) * ax_h

    out: list[str] = []
    if label:
        out.append(
            f'  <text x="{rx + pad_x:.1f}" y="{ry + 13.0 * fscale + 11.0 * fscale:.1f}" '
            f'fill="{txt_hex}" font-family="{fam_esc}" font-size="{14.0 * fscale:.1f}" font-weight="700">{html.escape(label)}</text>'
        )

    if thresholds:
        out.extend(render_thresholds_svg_fills(thresholds, to_sx, to_sy))

    n_ser = max(1, len(series_list))
    cum_stack: dict[int, float] = {}

    for s_idx, sr in enumerate(series_list):
        s_col = html.escape(pick_series_color(sr.get("color"), s_idx, cs["accent"]))
        s_alpha = float(sr.get("alpha", 0.75))
        edges = [float(e) for e in (sr.get("edges") or [])]
        vals = [float(v) for v in (sr.get("values") or [])]
        nb = min(len(vals), max(0, len(edges) - 1))

        if htype in ("step", "stepfilled"):
            pts_d = _step_silhouette_points(edges, vals, orient)
            if len(pts_d) >= 4:
                cmds = [f"M {to_sx(pts_d[0][0]):.2f} {to_sy(pts_d[0][1]):.2f}"] + [
                    f"L {to_sx(p[0]):.2f} {to_sy(p[1]):.2f}" for p in pts_d[1:]
                ]
                if htype == "stepfilled":
                    out.append(f'  <path d="{" ".join(cmds)} Z" fill="{s_col}" fill-opacity="{s_alpha:.2f}" />')
                out.append(f'  <path d="{" ".join(cmds)}" fill="none" stroke="{s_col}" stroke-width="{lw:.2f}" stroke-linejoin="round" />')
        else:
            b_cols = sr.get("colors") or []
            sr_slots = sr.get("slots")
            mean_span = (edges[-1] - edges[0]) / max(1, len(edges) - 1) if len(edges) >= 2 else 1.0
            for ib in range(nb):
                v = vals[ib]
                if abs(v) <= 1e-12:
                    continue
                b_col_esc = html.escape(str(b_cols[ib])) if (ib < len(b_cols) and b_cols[ib]) else s_col
                if sr_slots is not None and ib < len(sr_slots) and len(edges) >= 2:
                    e0 = edges[0] + float(sr_slots[ib]) * mean_span
                    e1 = e0 + mean_span
                else:
                    e0, e1 = edges[ib], edges[ib + 1]
                span_e = e1 - e0
                pad_e = span_e * gap_f * 0.5
                if htype == "dodge":
                    usable = span_e - pad_e * 2.0
                    sub_w = usable / n_ser
                    d0 = e0 + pad_e + s_idx * sub_w
                    d1 = d0 + sub_w * 0.92
                    b_lo, b_hi = 0.0, v
                elif htype == "stack":
                    d0, d1 = e0 + pad_e, e1 - pad_e
                    b_lo = cum_stack.get(ib, 0.0)
                    b_hi = b_lo + v
                    cum_stack[ib] = b_hi
                else:
                    d0, d1 = e0 + pad_e, e1 - pad_e
                    b_lo, b_hi = 0.0, v

                if orient == "v":
                    rx0, rx1 = sorted((to_sx(d0), to_sx(d1)))
                    ry0, ry1 = sorted((to_sy(b_hi), to_sy(b_lo)))
                else:
                    rx0, rx1 = sorted((to_sx(b_lo), to_sx(b_hi)))
                    ry0, ry1 = sorted((to_sy(d1), to_sy(d0)))

                r_eff = min(rad_px, (rx1 - rx0) * 0.45, (ry1 - ry0) * 0.45)
                out.append(
                    f'  <rect x="{rx0:.2f}" y="{ry0:.2f}" width="{max(0.6, rx1 - rx0):.2f}" height="{max(0.6, ry1 - ry0):.2f}" '
                    f'rx="{max(0.0, r_eff):.1f}" fill="{b_col_esc}" fill-opacity="{s_alpha:.2f}" stroke="{b_col_esc}" stroke-opacity="0.9" stroke-width="1" />'
                )

    for s_idx, sr in enumerate(series_list):
        kx = sr.get("kde_x") or []
        ky = sr.get("kde_y") or []
        if len(kx) >= 2 and len(kx) == len(ky):
            s_col = html.escape(pick_series_color(sr.get("color"), s_idx, cs["accent"]))
            pts = [
                (to_sx(float(dx)), to_sy(float(dy))) if orient == "v" else (to_sx(float(dy)), to_sy(float(dx)))
                for dx, dy in zip(kx, ky)
            ]
            cmds = [f"M {pts[0][0]:.2f} {pts[0][1]:.2f}"] + [f"L {p[0]:.2f} {p[1]:.2f}" for p in pts[1:]]
            out.append(f'  <path d="{" ".join(cmds)}" fill="none" stroke="{s_col}" stroke-width="2.3" stroke-linecap="round" />')

    if thresholds:
        out.extend(render_thresholds_svg_overlays(thresholds, to_sx, to_sy, ax_x, ax_y, ax_w, ax_h, fam_esc, fscale))

    out.append(
        f'  <path d="M {ax_x:.1f} {ax_y:.1f} L {ax_x:.1f} {ax_y + ax_h:.1f} L {ax_x + ax_w:.1f} {ax_y + ax_h:.1f}" '
        f'fill="none" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1.2" />'
    )
    for xt in x_ticks:
        out.append(
            f'  <text x="{to_sx(xt):.1f}" y="{ax_y + ax_h + 15.0 * fscale:.1f}" text-anchor="middle" '
            f'fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(xt))}</text>'
        )
    for yt in y_ticks:
        out.append(
            f'  <text x="{ax_x - 7.0:.1f}" y="{to_sy(yt):.1f}" text-anchor="end" dominant-baseline="middle" '
            f'fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(yt))}</text>'
        )
    if xlabel:
        out.append(
            f'  <text x="{ax_x + ax_w * 0.5:.1f}" y="{ax_y + ax_h + 31.0 * fscale:.1f}" text-anchor="middle" '
            f'fill="{ink_hex}" font-family="{fam_esc}" font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(xlabel)}</text>'
        )
    if leg_rows:
        base_leg_y = ry + (top_leg_y0 if eff_leg == "top" else (top_pad + ax_h + axes_bot_h))
        sw_len = 14.0 * fscale
        sw_gap = 5.0 * fscale
        it_gap = 16.0 * fscale
        for r_i, row_items in enumerate(leg_rows):
            ly_mid = base_leg_y + (r_i + 0.5) * leg_row_h
            cur_x = rx + pad_x
            for s_lbl, s_col_l, _, item_w in row_items:
                out.append(f'  <line x1="{cur_x:.1f}" y1="{ly_mid:.1f}" x2="{cur_x + sw_len:.1f}" y2="{ly_mid:.1f}" stroke="{html.escape(s_col_l)}" stroke-width="2.6" stroke-linecap="round" />')
                out.append(f'  <text x="{cur_x + sw_len + sw_gap:.1f}" y="{ly_mid:.1f}" dominant-baseline="central" fill="{txt_hex}" font-family="{fam_esc}" font-size="{11.5 * fscale:.1f}" font-weight="600">{html.escape(s_lbl)}</text>')
                cur_x += item_w + it_gap
    return out


def _render_hist_tui(
    cell: dict[str, Any],
    inner_w: int,
    interior_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(helpers.get("ansi", True))
    primary_accent = str(helpers.get("accent_hex", "#38bdf8"))
    orient = str(cell.get("orientation", "v"))
    cs = cell.get("resolved_style") or {"text": "#f8fafc", "muted": "#94a3b8"}
    rst = "\x1b[0m" if ansi else ""

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    if label:
        hdr = f" {label}"[:inner_w]
        if ansi:
            lines.append(f"{_ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}")
        else:
            lines.append(f"{hdr:<{inner_w}}")

    x0, x1, y0, y1 = _compute_hist_bounds(cell)
    yl_w = 7
    plot_cw = max(8, inner_w - yl_w - 1)
    plot_ch = max(3, interior_h - len(lines) - 1)
    braille = BrailleCanvas(plot_cw, plot_ch)
    pw_dots = plot_cw * 2
    ph_dots = plot_ch * 4

    def to_bx(xv: float) -> int:
        return max(0, min(pw_dots - 1, int(round(((xv - x0) / (x1 - x0)) * (pw_dots - 1)))))

    def to_by(yv: float) -> int:
        return max(0, min(ph_dots - 1, int(round((1.0 - (yv - y0) / (y1 - y0)) * (ph_dots - 1)))))

    series_list = cell.get("series") or []
    for s_idx, sr in enumerate(series_list):
        s_col = pick_series_color(sr.get("color"), s_idx, primary_accent)
        edges = [float(e) for e in (sr.get("edges") or [])]
        vals = [float(v) for v in (sr.get("values") or [])]
        pts = _step_silhouette_points(edges, vals, orient)
        for i in range(len(pts) - 1):
            braille.draw_line(to_bx(pts[i][0]), to_by(pts[i][1]), to_bx(pts[i + 1][0]), to_by(pts[i + 1][1]), s_col)
        kx = sr.get("kde_x") or []
        ky = sr.get("kde_y") or []
        for i in range(min(len(kx), len(ky)) - 1):
            p0 = (float(kx[i]), float(ky[i])) if orient == "v" else (float(ky[i]), float(kx[i]))
            p1 = (float(kx[i + 1]), float(ky[i + 1])) if orient == "v" else (float(ky[i + 1]), float(kx[i + 1]))
            braille.draw_line(to_bx(p0[0]), to_by(p0[1]), to_bx(p1[0]), to_by(p1[1]), s_col)

    b_rows = braille.render_rows(ansi=ansi)
    m_seq = _ansi_fg(cs["muted"], ansi)
    for r_i, brow in enumerate(b_rows):
        yv = y1 - (r_i / max(1, plot_ch - 1)) * (y1 - y0)
        yl_txt = f"{format_tick_number(yv):>{yl_w - 1}}│" if r_i in (0, plot_ch // 2, plot_ch - 1) else f"{'':>{yl_w - 1}}│"
        lines.append(f"{m_seq}{yl_txt}{rst}{brow}")

    x0_s, x1_s = format_tick_number(x0), format_tick_number(x1)
    gap_sp = max(1, plot_cw - len(x0_s) - len(x1_s))
    foot = f"{'':>{yl_w}}{x0_s}{' ' * gap_sp}{x1_s}"[:inner_w]
    lines.append(f"{m_seq}{foot:<{inner_w}}{rst}" if ansi else f"{foot:<{inner_w}}")

    while len(lines) < interior_h:
        lines.append(" " * inner_w)
    return lines[:interior_h]


register_chart_renderers(
    "hist",
    pillow=_render_hist_pillow,
    svg=_render_hist_svg,
    tui=_render_hist_tui,
)
