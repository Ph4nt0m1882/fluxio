"""Level-3 Empirical Cumulative Distribution Function Chart (`Visual` -> `Axis2D` -> `Ecdf`).

Supports the two canonical statistical ECDF representations out of the box:
1. `mode='step'` (`risers=True`, default) — continuous empirical staircase from `0` (or `1` when
   `complementary=True`) across exact deduplicated jump points up to `1` (`100%` / `N`).
2. `mode='segments'` (`risers=False`, also `'points'` / `'horizontals'` / `'cadlag'`) — R-style
   right-continuous points followed by horizontal traits (`●──────`) without vertical risers.

Also features:
- Exact Dvoretzky–Kiefer–Wolfowitz (DKW) simultaneous confidence bands (`ci=0.95` / `band=True`).
- `complementary=True` survival / tail-latency CCDF ($1 - F_n(x)$), `stat='proportion' | 'percent' | 'count'`,
  optional sample `weights`, vertical (`'v'`) or inverted quantile (`'h'`) orientation.
- Multi-series dicts/lists, `fx.Icon` p50 median badges, `fx.Threshold` SLA lines, live `f(t)` / generators."""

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
)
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
)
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
from .plot import (
    VALID_LINESTYLES,
    _draw_dashed_polyline_pillow,
    _pack_legend_rows,
    _truncate_text_pillow,
)
from .scatter import _is_scalar_number


def normalize_ecdf_mode(mode: str | None, risers: bool | None = None) -> str:
    if risers is False and (mode is None or str(mode).strip().lower() in ("step", "staircase", "stairs")):
        return "segments"
    if mode is None:
        return "step"
    key = str(mode).strip().lower()
    if key in ("step", "staircase", "stairs", "continuous"):
        return "step"
    if key in ("segments", "segment", "points", "point", "horizontals", "horizontal", "cadlag", "r"):
        return "segments"
    raise ValueError(
        f"Invalid Ecdf mode={mode!r}. Expected 'step' (staircase) or 'segments' (points + horizontal traits)."
    )


def normalize_ecdf_stat(stat: str | None) -> str:
    if stat is None:
        return "proportion"
    key = str(stat).strip().lower()
    if key in ("proportion", "probability", "prob", "density"):
        return "proportion"
    if key in ("percent", "percentage", "pct", "%"):
        return "percent"
    if key in ("count", "counts", "n"):
        return "count"
    raise ValueError(f"Invalid Ecdf stat={stat!r}. Expected 'proportion', 'percent', or 'count'.")


def normalize_ecdf_ci(ci: float | bool | None, band: bool = False) -> float | None:
    if ci is False or (ci is None and not band):
        return None
    if ci is True or (ci is None and band):
        return 0.95
    val = float(ci)
    if val > 1.0 and val < 100.0:
        val = val / 100.0
    if not (0.0 < val < 1.0):
        raise ValueError(f"Invalid Ecdf ci={ci!r}. Expected confidence level in (0, 1), e.g. 0.95.")
    return val


def _unpack_ecdf_series(
    data: Any,
    labels: Sequence[str] | None,
    single_label: str,
) -> list[tuple[str, list[float]]]:
    if data is None:
        return []
    if isinstance(data, Mapping):
        out_m: list[tuple[str, list[float]]] = []
        for k, v in data.items():
            seq_v = v.tolist() if hasattr(v, "tolist") else (list(v) if isinstance(v, Iterable) and not isinstance(v, (str, bytes)) else [v])
            out_m.append((str(k), [float(x) for x in seq_v if _is_scalar_number(x) and math.isfinite(float(x))]))
        return out_m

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
                else (single_label if (len(seq) == 1 and single_label) else f"Series {idx + 1}")
            )
            out_multi.append((lbl_i, [float(x) for x in sub_l if _is_scalar_number(x) and math.isfinite(float(x))]))
        return out_multi

    lbl_one = str(labels[0]) if (labels and len(labels) >= 1) else (single_label or "ECDF")
    return [(lbl_one, [float(x) for x in seq if _is_scalar_number(x) and math.isfinite(float(x))])]


def _unpack_ecdf_weights(
    weights: Any,
    series_labels: Sequence[str],
) -> list[list[float] | None]:
    k = len(series_labels)
    if weights is None or k == 0:
        return [None] * k
    if isinstance(weights, Mapping):
        out_m: list[list[float] | None] = []
        for lbl in series_labels:
            wv = weights.get(lbl)
            if wv is None:
                out_m.append(None)
            else:
                seq_w = wv.tolist() if hasattr(wv, "tolist") else list(wv)
                out_m.append([max(0.0, float(x)) if (_is_scalar_number(x) and math.isfinite(float(x))) else 0.0 for x in seq_w])
        return out_m

    seq = weights.tolist() if hasattr(weights, "tolist") else list(weights)
    if not seq:
        return [None] * k
    first = seq[0]
    if isinstance(first, Iterable) and not isinstance(first, (str, bytes)):
        out_s: list[list[float] | None] = []
        for idx in range(k):
            if idx < len(seq) and seq[idx] is not None:
                sub_w = seq[idx].tolist() if hasattr(seq[idx], "tolist") else list(seq[idx])
                out_s.append([max(0.0, float(x)) if (_is_scalar_number(x) and math.isfinite(float(x))) else 0.0 for x in sub_w])
            else:
                out_s.append(None)
        return out_s

    flat = [max(0.0, float(x)) if (_is_scalar_number(x) and math.isfinite(float(x))) else 0.0 for x in seq]
    return [flat if idx == 0 else None for idx in range(k)]


def _compile_single_ecdf(
    label: str,
    raw_samples: Sequence[float],
    raw_weights: Sequence[float] | None,
    *,
    stat: str,
    complementary: bool,
    ci_level: float | None,
    color: str | None,
    linestyle: str,
    icon_id: str | None,
) -> dict[str, Any]:
    n_raw = len(raw_samples)
    if n_raw == 0:
        return {
            "label": label,
            "n": 0,
            "x": [],
            "y": [],
            "counts": [],
            "base_val": 0.0,
            "base_ci_lo": None,
            "base_ci_hi": None,
            "ci_lo": None,
            "ci_hi": None,
            "med_x": 0.0,
            "color": color,
            "linestyle": linestyle,
            "icon_id": icon_id,
        }

    if raw_weights is not None and len(raw_weights) >= n_raw:
        pairs = sorted(
            ((float(v), max(0.0, float(w))) for v, w in zip(raw_samples, raw_weights[:n_raw])),
            key=lambda vw: vw[0],
        )
    else:
        pairs = sorted(((float(v), 1.0) for v in raw_samples), key=lambda vw: vw[0])

    total_w = sum(w for _, w in pairs)
    if total_w <= 1e-12:
        pairs = [(v, 1.0) for v, _ in pairs]
        total_w = float(len(pairs))
    sum_w2 = sum(w * w for _, w in pairs)
    n_eff = max(1.0, (total_w * total_w) / max(1e-12, sum_w2))

    # Merge exact / near-exact ties so jumps are crisp single steps
    xs_u: list[float] = []
    ws_u: list[float] = []
    cnts_u: list[int] = []
    for xv, wv in pairs:
        if xs_u and abs(xv - xs_u[-1]) <= 1e-12:
            ws_u[-1] += wv
            cnts_u[-1] += 1
        else:
            xs_u.append(xv)
            ws_u.append(wv)
            cnts_u.append(1)

    scale_y = 100.0 if stat == "percent" else (float(n_raw) if stat == "count" else 1.0)
    base_p = 1.0 if complementary else 0.0
    base_val = round(base_p * scale_y, 6)

    ys_out: list[float] = []
    cum_cnts: list[int] = []
    p_vals: list[float] = []
    acc_w = 0.0
    acc_c = 0
    med_x: float | None = None
    for xv, wv, cv in zip(xs_u, ws_u, cnts_u):
        acc_w += wv
        acc_c += cv
        cdf_p = min(1.0, max(0.0, acc_w / total_w))
        if med_x is None and cdf_p >= 0.5 - 1e-12:
            med_x = xv
        eff_p = (1.0 - cdf_p) if complementary else cdf_p
        p_vals.append(eff_p)
        ys_out.append(round(eff_p * scale_y, 6))
        cum_cnts.append(acc_c)

    if med_x is None:
        med_x = xs_u[len(xs_u) // 2]

    # Downsample gracefully only if > 600 distinct points to keep JSON compact
    if len(xs_u) > 600:
        idxs = sorted({0, len(xs_u) - 1, *(int(round(i * (len(xs_u) - 1) / 599.0)) for i in range(600))})
        xs_u = [xs_u[i] for i in idxs]
        ys_out = [ys_out[i] for i in idxs]
        p_vals = [p_vals[i] for i in idxs]
        cum_cnts = [cum_cnts[i] for i in idxs]

    ci_lo: list[float] | None = None
    ci_hi: list[float] | None = None
    base_ci_lo: float | None = None
    base_ci_hi: float | None = None
    if ci_level is not None:
        alpha_sig = max(1e-9, 1.0 - ci_level)
        eps_p = math.sqrt(math.log(2.0 / alpha_sig) / (2.0 * n_eff))
        base_ci_lo = round(max(0.0, base_p - eps_p) * scale_y, 6)
        base_ci_hi = round(min(1.0, base_p + eps_p) * scale_y, 6)
        ci_lo = [round(max(0.0, pv - eps_p) * scale_y, 6) for pv in p_vals]
        ci_hi = [round(min(1.0, pv + eps_p) * scale_y, 6) for pv in p_vals]

    return {
        "label": label,
        "n": n_raw,
        "x": [round(x, 6) for x in xs_u],
        "y": ys_out,
        "counts": cum_cnts,
        "base_val": base_val,
        "base_ci_lo": base_ci_lo,
        "base_ci_hi": base_ci_hi,
        "ci_lo": ci_lo,
        "ci_hi": ci_hi,
        "med_x": round(float(med_x), 6),
        "color": color,
        "linestyle": linestyle,
        "icon_id": icon_id,
    }


@dataclass
class _EcdfSeriesEntry:
    label: str
    samples: list[float]
    weights: list[float] | None = None
    color: str | None = None
    linestyle: str = "solid"
    icon_id: str | None = None


class Ecdf(Axis2D):
    """Empirical Cumulative Distribution Function chart (`Visual` -> `Axis2D` -> `Ecdf`)."""

    kind: str = "ecdf"

    def __init__(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        weights: Any = None,
        mode: str = "step",
        risers: bool | None = None,
        complementary: bool = False,
        stat: str = "proportion",
        ci: float | bool | None = None,
        band: bool = False,
        fill: bool = False,
        fill_alpha: float = 0.14,
        open_rings: bool = False,
        orientation: str = "v",
        linewidth: float = 2.3,
        linestyle: str = "solid",
        marker_size: float = 4.4,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float = 0.94,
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
            legend=True if legend is None else legend,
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
        self._explicit_legend = legend is not None
        self.mode = normalize_ecdf_mode(mode, risers=risers)
        self.complementary = bool(complementary)
        self.stat = normalize_ecdf_stat(stat)
        self.ci_level = normalize_ecdf_ci(ci, band=band)
        self.fill = bool(fill)
        self.fill_alpha = max(0.0, min(1.0, float(fill_alpha)))
        self.open_rings = bool(open_rings)
        self.orientation = normalize_bar_orientation(orientation)
        self.linewidth = max(0.8, float(linewidth))
        self.default_linestyle = str(linestyle).strip().lower() if str(linestyle).strip().lower() in VALID_LINESTYLES else "solid"
        self.marker_size = max(1.8, float(marker_size))
        self.alpha = max(0.10, min(1.0, float(alpha)))
        self.cmap = str(cmap).strip().lower() if cmap is not None else None
        if self.cmap is not None and self.cmap not in FIELD_COLORMAPS:
            raise ValueError(f"Invalid Ecdf cmap={cmap!r}. Expected one of {sorted(FIELD_COLORMAPS)}.")
        self.unit = str(unit)
        self.precision = precision

        self._entries: list[_EcdfSeriesEntry] = []
        self._icons: dict[str, Icon] = {}
        self._fn_source: Callable[[float], Any] | None = None
        self._iter_source: Iterator[Any] | None = None
        self._iter_cache: list[Any] = []
        self._iter_exhausted: bool = False
        self._step_cursor: int = 0
        self._dyn_color_raw: Any = color
        self._dyn_icon_raw: Any = icon
        self._dyn_weights_raw: Any = weights
        self._dyn_labels: list[str] | None = list(labels) if labels is not None else None
        self._mutation_version: int = 0

        if data is not None:
            self.ecdf(
                data,
                labels=labels,
                weights=weights,
                color=color,
                linestyle=linestyle,
                icon=icon,
                label=label,
            )

    def ecdf(
        self,
        data: Any,
        *,
        labels: Sequence[str] | None = None,
        weights: Any = None,
        mode: str | None = None,
        risers: bool | None = None,
        complementary: bool | None = None,
        stat: str | None = None,
        ci: float | bool | None = None,
        band: bool | None = None,
        fill: bool | None = None,
        open_rings: bool | None = None,
        orientation: str | None = None,
        linewidth: float | None = None,
        linestyle: str | None = None,
        marker_size: float | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float | None = None,
        label: str = "",
        card_title: str | None = None,
        xlabel: str | None = None,
        ylabel: str | None = None,
        legend: bool | str | None = None,
    ) -> Ecdf:
        """Append one or more empirical distribution series to this `Ecdf` chart."""
        if mode is not None or risers is not None:
            self.mode = normalize_ecdf_mode(mode if mode is not None else self.mode, risers=risers)
        if complementary is not None:
            self.complementary = bool(complementary)
        if stat is not None:
            self.stat = normalize_ecdf_stat(stat)
        if ci is not None or band is not None:
            self.ci_level = normalize_ecdf_ci(ci, band=bool(band))
        if fill is not None:
            self.fill = bool(fill)
        if open_rings is not None:
            self.open_rings = bool(open_rings)
        if orientation is not None:
            self.orientation = normalize_bar_orientation(orientation)
        if linewidth is not None:
            self.linewidth = max(0.8, float(linewidth))
        if marker_size is not None:
            self.marker_size = max(1.8, float(marker_size))
        if alpha is not None:
            self.alpha = max(0.10, min(1.0, float(alpha)))
        if cmap is not None:
            ck = str(cmap).strip().lower()
            if ck not in FIELD_COLORMAPS:
                raise ValueError(f"Invalid Ecdf cmap={cmap!r}. Expected one of {sorted(FIELD_COLORMAPS)}.")
            self.cmap = ck
        if card_title:
            self.label = card_title
        if xlabel:
            self.xlabel = xlabel
        if ylabel:
            self.ylabel = ylabel
        if legend is not None:
            self.legend = legend
            self._explicit_legend = True

        if callable(data):
            self._fn_source = data
            self._dyn_color_raw = color if color is not None else self._dyn_color_raw
            self._dyn_icon_raw = icon if icon is not None else self._dyn_icon_raw
            if weights is not None:
                self._dyn_weights_raw = weights
            if labels is not None:
                self._dyn_labels = list(labels)
            return self

        if isinstance(data, Iterator):
            self._iter_source = data
            self._dyn_color_raw = color if color is not None else self._dyn_color_raw
            self._dyn_icon_raw = icon if icon is not None else self._dyn_icon_raw
            if weights is not None:
                self._dyn_weights_raw = weights
            if labels is not None:
                self._dyn_labels = list(labels)
            return self

        unpacked = _unpack_ecdf_series(data, labels, label)
        k = len(unpacked)
        if k == 0:
            return self

        s_names = [u[0] for u in unpacked]
        unpacked_w = _unpack_ecdf_weights(weights, s_names)
        pal = (
            [str(c) for c in color]
            if (isinstance(color, Sequence) and not isinstance(color, str) and color)
            else None
        )
        single_c = str(color) if isinstance(color, str) else None
        def_ic = _normalize_bar_icon(icon, self._icons) if isinstance(icon, (Icon, str)) else None
        ic_list = _expand_bar_icons(icon, k, def_ic, self._icons)
        ls_clean = (
            str(linestyle).strip().lower()
            if (linestyle is not None and str(linestyle).strip().lower() in VALID_LINESTYLES)
            else self.default_linestyle
        )

        for i, (s_lbl, raw_s) in enumerate(unpacked):
            if pal is not None:
                c_i: str | None = pal[i % len(pal)]
            elif single_c is not None:
                c_i = single_c
            elif self.cmap is not None:
                c_i = sample_field_colormap_hex(i / max(1, k - 1), self.cmap)
            else:
                c_i = None

            self._entries.append(
                _EcdfSeriesEntry(
                    label=s_lbl,
                    samples=raw_s,
                    weights=unpacked_w[i],
                    color=c_i,
                    linestyle=ls_clean,
                    icon_id=ic_list[i],
                )
            )

        self._mutation_version += 1
        return self

    @property
    def is_dynamic(self) -> bool:
        return self._fn_source is not None or self._iter_source is not None

    def reset_cursor(self) -> None:
        self._step_cursor = 0

    def _compile_series_at(
        self,
        t: float = 0.0,
        step_index: int | None = None,
    ) -> list[dict[str, Any]]:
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

            unpacked = _unpack_ecdf_series(raw_d, self._dyn_labels, "")
            k = len(unpacked)
            s_names = [u[0] for u in unpacked]
            unpacked_w = _unpack_ecdf_weights(self._dyn_weights_raw, s_names)
            pal = (
                [str(c) for c in self._dyn_color_raw]
                if (isinstance(self._dyn_color_raw, Sequence) and not isinstance(self._dyn_color_raw, str) and self._dyn_color_raw)
                else None
            )
            single_c = str(self._dyn_color_raw) if isinstance(self._dyn_color_raw, str) else None
            def_ic = _normalize_bar_icon(self._dyn_icon_raw, self._icons) if isinstance(self._dyn_icon_raw, (Icon, str)) else None
            ic_list = _expand_bar_icons(self._dyn_icon_raw, k, def_ic, self._icons)

            out_dyn: list[dict[str, Any]] = []
            for i, (s_lbl, raw_s) in enumerate(unpacked):
                c_i = (
                    pal[i % len(pal)]
                    if pal
                    else (single_c or (sample_field_colormap_hex(i / max(1, k - 1), self.cmap) if self.cmap else None))
                )
                out_dyn.append(
                    _compile_single_ecdf(
                        s_lbl,
                        raw_s,
                        unpacked_w[i],
                        stat=self.stat,
                        complementary=self.complementary,
                        ci_level=self.ci_level,
                        color=c_i,
                        linestyle=self.default_linestyle,
                        icon_id=ic_list[i],
                    )
                )
            return out_dyn

        return [
            _compile_single_ecdf(
                e.label,
                e.samples,
                e.weights,
                stat=self.stat,
                complementary=self.complementary,
                ci_level=self.ci_level,
                color=e.color,
                linestyle=e.linestyle,
                icon_id=e.icon_id,
            )
            for e in self._entries
        ]

    def evaluate_tick_update(self, t: float, step_index: int | None = None) -> dict[str, Any]:
        return {
            "id": self.id,
            "ecdf_series": self._compile_series_at(t=t, step_index=step_index),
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
        frames: list[list[dict[str, Any]]] | None = None
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            self.reset_cursor()
            n_frames = max(2, int(round(bake_duration * fps)))
            frames = [self._compile_series_at(t=f_i / fps, step_index=f_i) for f_i in range(n_frames)]
            series_now = frames[0]
        else:
            series_now = self._compile_series_at(t=t, step_index=step_index)

        used_icons: set[str] = set()
        for sr in series_now:
            if sr.get("icon_id"):
                used_icons.add(str(sr["icon_id"]))
        if frames:
            for fr in frames:
                for sr in fr:
                    if sr.get("icon_id"):
                        used_icons.add(str(sr["icon_id"]))

        icons_dict = {
            iid: self._icons[iid].to_dict()
            for iid in sorted(used_icons)
            if iid in self._icons
        }

        eff_legend = (
            normalize_legend_pos(self.legend)
            if self._explicit_legend
            else ("top" if len(series_now) > 1 or any(th.in_legend for th in self._thresholds) else "none")
        )

        cell_tmp = {
            "orientation": self.orientation,
            "stat": self.stat,
            "series": series_now,
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "thresholds": [],
        }
        bx0, bx1, by0, by1 = compute_ecdf_bounds(cell_tmp, self._thresholds)
        compiled_th = [th.compile_spec(bx0, bx1, by0, by1) for th in self._thresholds]

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": "ecdf",
            "mode": self.mode,
            "complementary": self.complementary,
            "stat": self.stat,
            "ci": self.ci_level,
            "fill": self.fill,
            "fill_alpha": self.fill_alpha,
            "open_rings": self.open_rings,
            "orientation": self.orientation,
            "linewidth": self.linewidth,
            "marker_size": self.marker_size,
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
            "legend": eff_legend,
            "color": None,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": resolved,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "icons": icons_dict,
            "thresholds": compiled_th,
            "series": series_now,
            "frames": frames,
        }


def ecdf(
    data: Any = None,
    *,
    labels: Sequence[str] | None = None,
    weights: Any = None,
    mode: str = "step",
    risers: bool | None = None,
    complementary: bool = False,
    stat: str = "proportion",
    ci: float | bool | None = None,
    band: bool = False,
    fill: bool = False,
    fill_alpha: float = 0.14,
    open_rings: bool = False,
    orientation: str = "v",
    linewidth: float = 2.3,
    linestyle: str = "solid",
    marker_size: float = 4.4,
    color: str | Sequence[str] | None = None,
    cmap: str | None = None,
    icon: Any = None,
    alpha: float = 0.94,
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
) -> Ecdf:
    """Functional alias creating a standalone `Ecdf` chart."""
    return Ecdf(
        data,
        labels=labels,
        weights=weights,
        mode=mode,
        risers=risers,
        complementary=complementary,
        stat=stat,
        ci=ci,
        band=band,
        fill=fill,
        fill_alpha=fill_alpha,
        open_rings=open_rings,
        orientation=orientation,
        linewidth=linewidth,
        linestyle=linestyle,
        marker_size=marker_size,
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


# --- Shared Bounds + Stepped Band/Polyline Builders + Pillow, SVG & TUI Renderers ---


def compute_ecdf_bounds(
    cell: Mapping[str, Any],
    raw_thresholds: Sequence[Any] = (),
) -> tuple[float, float, float, float]:
    orient = str(cell.get("orientation", "v"))
    stat = str(cell.get("stat", "proportion"))
    series_list = list(cell.get("series") or ())

    d_lo = float("inf")
    d_hi = float("-inf")
    p_hi_max = 100.0 if stat == "percent" else 1.0
    for sr in series_list:
        for xv in sr.get("x") or ():
            if isinstance(xv, (int, float)) and math.isfinite(float(xv)):
                d_lo = min(d_lo, float(xv))
                d_hi = max(d_hi, float(xv))
        if stat == "count":
            p_hi_max = max(p_hi_max, float(sr.get("n", 1)))

    if not math.isfinite(d_lo) or not math.isfinite(d_hi):
        d_lo, d_hi = 0.0, 1.0
    elif d_hi <= d_lo:
        d_lo -= 1.0
        d_hi += 1.0

    span_d = d_hi - d_lo
    auto_d0 = d_lo - span_d * 0.07
    auto_d1 = d_hi + span_d * 0.07

    auto_p0 = -0.04 * p_hi_max
    auto_p1 = 1.05 * p_hi_max

    x0 = auto_d0 if orient == "v" else auto_p0
    x1 = auto_d1 if orient == "v" else auto_p1
    y0 = auto_p0 if orient == "v" else auto_d0
    y1 = auto_p1 if orient == "v" else auto_d1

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


def _ecdf_step_vertices(
    xs: Sequence[float],
    ys: Sequence[float],
    base_val: float,
    d_left: float,
    d_right: float,
    orient: str,
) -> list[tuple[float, float]]:
    if not xs:
        return []
    pts_dv: list[tuple[float, float]] = [(min(d_left, float(xs[0])), base_val)]
    cur_v = base_val
    for xv, yv in zip(xs, ys):
        xf = float(xv)
        yf = float(yv)
        pts_dv.append((xf, cur_v))
        pts_dv.append((xf, yf))
        cur_v = yf
    pts_dv.append((max(d_right, float(xs[-1])), cur_v))
    if orient == "v":
        return pts_dv
    return [(v, d) for d, v in pts_dv]


def _ecdf_band_polygon(
    xs: Sequence[float],
    lo: Sequence[float],
    hi: Sequence[float],
    base_lo: float,
    base_hi: float,
    d_left: float,
    d_right: float,
    orient: str,
) -> list[tuple[float, float]]:
    upper = _ecdf_step_vertices(xs, hi, base_hi, d_left, d_right, orient)
    lower = _ecdf_step_vertices(xs, lo, base_lo, d_left, d_right, orient)
    return [*upper, *reversed(lower)]


def _render_ecdf_pillow(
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
    mode = str(cell.get("mode", "step"))
    stat = str(cell.get("stat", "proportion"))
    fill_area = bool(cell.get("fill", False))
    fill_alpha = float(cell.get("fill_alpha", 0.14))
    open_rings = bool(cell.get("open_rings", False))
    lw = max(1, int(round(float(cell.get("linewidth", 2.3)) * s)))
    mk_base = float(cell.get("marker_size", 4.4))
    alpha = float(cell.get("alpha", 0.94))
    unit = str(cell.get("unit", ""))
    p_suffix = "%" if stat == "percent" else ""

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = fscale * card_ui

    series_list = list(cell.get("series") or ())
    thresholds = cell.get("thresholds") or []
    label = str(cell.get("label", "")).strip()
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()
    leg_mode = normalize_legend_pos(cell.get("legend", "none"))

    ink_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = cs["reverse_ink"] if is_rev else cs["text"]
    txt_op = float(cs["text_opacity"])

    f_hdr = load_font(int(round(14.0 * fscale * s)), bold=True, mono=is_mono)
    f_leg = load_font(int(round(11.0 * fscale * s)), bold=False, mono=is_mono)
    f_tick = load_font(int(round(11.0 * fscale * s)), bold=False, mono=is_mono)
    f_axis = load_font(int(round(12.0 * fscale * s)), bold=True, mono=is_mono)

    leg_items = [
        {"label": sr.get("label", ""), "color": sr.get("color"), "linestyle": sr.get("linestyle", "solid")}
        for sr in series_list
        if str(sr.get("label", "")).strip()
    ] + [
        {"label": th.get("label", ""), "color": th.get("color"), "linestyle": th.get("linestyle", "dashed")}
        for th in thresholds
        if th.get("in_legend") and str(th.get("label", "")).strip()
    ]
    show_leg = leg_mode != "none" and len(leg_items) > 0
    eff_leg = leg_mode if show_leg else "none"
    pad_x = 20.0 * s
    leg_row_h = 18.0 * fscale * s
    leg_rows = (
        _pack_legend_rows(
            leg_items,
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
    has_header = bool(label) or bool(cell.get("dynamic"))
    leg_h = len(leg_rows) * leg_row_h + (6.0 * s if leg_rows else 0.0)
    top_leg_y0 = (34.0 if has_header else 12.0) * fscale * s
    top_pad = top_leg_y0 + (leg_h if eff_leg == "top" else 4.0 * s)
    axes_bot_h = (42.0 if xlabel else 26.0) * fscale * s
    bot_pad = axes_bot_h + (leg_h if eff_leg == "bottom" else 0.0)

    if label:
        fit_hdr = _truncate_text_pillow(tdraw, label, f_hdr, cw - pad_x * 2.0)
        tdraw.text((pad_x, 13.0 * fscale * s), fit_hdr, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    x0, x1, y0, y1 = compute_ecdf_bounds(cell)
    eps_x = (x1 - x0) * 1e-6
    eps_y = (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 5, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 5, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]

    x_suf = unit if orient == "v" else p_suffix
    y_suf = p_suffix if orient == "v" else unit
    max_left_w = max((tdraw.textlength(f"{format_tick_number(yt)}{y_suf}", font=f_tick) for yt in y_ticks), default=28.0 * s)

    ax_x = max_left_w + (36.0 if ylabel else 18.0) * fscale * s
    ax_y = top_pad
    ax_w = max(40.0 * s, cw - ax_x - 18.0 * s)
    ax_h = max(40.0 * s, ch - top_pad - bot_pad)

    def to_lx(xv: float) -> float:
        return ((xv - x0) / (x1 - x0)) * ax_w

    def to_ly(yv: float) -> float:
        return ax_h - ((yv - y0) / (y1 - y0)) * ax_h

    if cell.get("grid", True):
        g_col = rgba(ink_hex, 0.15)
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
    pdraw = ImageDraw.Draw(plot_layer)

    d_left, d_right = (x0, x1) if orient == "v" else (y0, y1)
    scale_y = 100.0 if stat == "percent" else 1.0

    for idx, sr in enumerate(series_list):
        xs = [float(v) for v in (sr.get("x") or ())]
        ys = [float(v) for v in (sr.get("y") or ())]
        if not xs:
            continue
        s_col = str(sr.get("color") or "") or pick_series_color(None, idx, cs["accent"])
        base_val = float(sr.get("base_val", 0.0))
        ls = str(sr.get("linestyle", "solid"))

        # 1. Optional DKW Confidence Band
        ci_lo = sr.get("ci_lo")
        ci_hi = sr.get("ci_hi")
        if isinstance(ci_lo, list) and isinstance(ci_hi, list) and len(ci_lo) == len(xs):
            poly_dv = _ecdf_band_polygon(
                xs,
                [float(v) for v in ci_lo],
                [float(v) for v in ci_hi],
                float(sr.get("base_ci_lo", base_val)),
                float(sr.get("base_ci_hi", base_val)),
                d_left,
                d_right,
                orient,
            )
            if len(poly_dv) >= 3:
                poly_px = [(to_lx(p[0]), to_ly(p[1])) for p in poly_dv]
                pdraw.polygon(poly_px, fill=rgba(s_col, 0.16 * alpha))

        # 2. Optional area fill to 0
        if fill_area and fill_alpha > 0.0:
            step_pts = _ecdf_step_vertices(xs, ys, base_val, d_left, d_right, orient)
            if orient == "v":
                f_poly = [(to_lx(step_pts[0][0]), to_ly(0.0)), *[(to_lx(p[0]), to_ly(p[1])) for p in step_pts], (to_lx(step_pts[-1][0]), to_ly(0.0))]
            else:
                f_poly = [(to_lx(0.0), to_ly(step_pts[0][1])), *[(to_lx(p[0]), to_ly(p[1])) for p in step_pts], (to_lx(0.0), to_ly(step_pts[-1][1]))]
            pdraw.polygon(f_poly, fill=rgba(s_col, fill_alpha * alpha))

        # 3. Main ECDF Geometry: "step" (staircase) vs "segments" (points + horizontal traits)
        line_c = rgba(s_col, alpha)
        if mode == "step":
            pts_dv = _ecdf_step_vertices(xs, ys, base_val, d_left, d_right, orient)
            pts_px = [(to_lx(p[0]), to_ly(p[1])) for p in pts_dv]
            if ls in ("dashed", "dotted"):
                _draw_dashed_polyline_pillow(pdraw, pts_px, line_c, lw, ls, s)
            else:
                pdraw.line(pts_px, fill=line_c, width=lw, joint="curve")
        else:
            m_cnt = len(xs)
            dot_r = max(1.8 * s, mk_base * s * (1.0 if m_cnt <= 45 else max(0.45, math.sqrt(45.0 / m_cnt))))
            # Initial pre-sample baseline trait up to xs[0]
            if d_left < xs[0]:
                p0 = (to_lx(d_left), to_ly(base_val)) if orient == "v" else (to_lx(base_val), to_ly(d_left))
                p1 = (to_lx(xs[0]), to_ly(base_val)) if orient == "v" else (to_lx(base_val), to_ly(xs[0]))
                pdraw.line([p0, p1], fill=rgba(s_col, alpha * 0.52), width=max(1, int(round(lw * 0.85))))

            # Horizontal plateaus + right-continuous filled points ●──────
            for k_i, (xv, yv) in enumerate(zip(xs, ys)):
                d_end = xs[k_i + 1] if k_i + 1 < m_cnt else max(d_right, xv)
                if orient == "v":
                    sx0, sy0 = to_lx(xv), to_ly(yv)
                    sx1, sy1 = to_lx(d_end), sy0
                else:
                    sx0, sy0 = to_lx(yv), to_ly(xv)
                    sx1, sy1 = sx0, to_ly(d_end)
                pdraw.line([(sx0, sy0), (sx1, sy1)], fill=line_c, width=lw)
                if open_rings and k_i + 1 < m_cnt:
                    pdraw.ellipse(
                        [sx1 - dot_r * 0.82, sy1 - dot_r * 0.82, sx1 + dot_r * 0.82, sy1 + dot_r * 0.82],
                        fill=rgba("#0f172a", 0.9),
                        outline=line_c,
                        width=max(1, int(round(1.3 * s))),
                    )

            for xv, yv in zip(xs, ys):
                cx_d = to_lx(xv if orient == "v" else yv)
                cy_d = to_ly(yv if orient == "v" else xv)
                pdraw.ellipse(
                    [cx_d - dot_r, cy_d - dot_r, cx_d + dot_r, cy_d + dot_r],
                    fill=line_c,
                    outline=rgba("#0f172a", 0.88),
                    width=max(1, int(round(1.2 * s))),
                )

        # 4. Defer fx.Icon Badges to top pass so later series bands never cover earlier icons

    for idx, sr in enumerate(series_list):
        xs = [float(v) for v in (sr.get("x") or ())]
        if not xs:
            continue
        ic_id = sr.get("icon_id")
        if ic_id and ic_id in icons_map:
            s_col = str(sr.get("color") or "") or pick_series_color(None, idx, cs["accent"])
            med_d = float(sr.get("med_x", xs[len(xs) // 2]))
            med_p = (0.5 * float(sr.get("n", 1))) if stat == "count" else (0.5 * scale_y)
            ix = to_lx(med_d if orient == "v" else med_p)
            iy = to_ly(med_p if orient == "v" else med_d)
            draw_icon_on_pillow(plot_layer, icons_map[ic_id], ix, iy, 8.2 * fscale * s, s_col)

    if thresholds:
        render_thresholds_pillow_overlays(
            plot_layer, thresholds, to_lx, to_ly, rgba, load_font, fscale, s, is_mono, _draw_dashed_polyline_pillow
        )

    tdraw._image.alpha_composite(plot_layer, dest=(int(round(ax_x)), int(round(ax_y))))  # type: ignore[attr-defined]

    sp_col = rgba(ink_hex, 0.36)
    tdraw.line([(ax_x, ax_y), (ax_x, ax_y + ax_h), (ax_x + ax_w, ax_y + ax_h)], fill=sp_col, width=max(1, int(round(1.2 * s))))

    for xt in x_ticks:
        tdraw.text((ax_x + to_lx(xt), ax_y + ax_h + 7.0 * s), f"{format_tick_number(xt)}{x_suf}", fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")
    for yt in y_ticks:
        tdraw.text((ax_x - 8.0 * s, ax_y + to_ly(yt)), f"{format_tick_number(yt)}{y_suf}", fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")

    if xlabel:
        tdraw.text((ax_x + ax_w * 0.5, ax_y + ax_h + 24.0 * fscale * s), xlabel, fill=rgba(ink_hex, min(1.0, ink_op + 0.1)), font=f_axis, anchor="mt")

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


def _render_ecdf_svg(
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
    mode = str(cell.get("mode", "step"))
    stat = str(cell.get("stat", "proportion"))
    fill_area = bool(cell.get("fill", False))
    fill_alpha = float(cell.get("fill_alpha", 0.14))
    open_rings = bool(cell.get("open_rings", False))
    lw = float(cell.get("linewidth", 2.3))
    mk_base = float(cell.get("marker_size", 4.4))
    alpha = float(cell.get("alpha", 0.94))
    unit = str(cell.get("unit", ""))
    p_suffix = "%" if stat == "percent" else ""
    icons_map: dict[str, Any] = cell.get("icons") or {}

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    series_list = list(cell.get("series") or ())
    thresholds = cell.get("thresholds") or []
    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    xlabel = str(cell.get("xlabel", "")).strip()
    ylabel = str(cell.get("ylabel", "")).strip()
    ink_hex = html.escape(cs["reverse_ink"] if is_rev else cs["muted"])
    txt_hex = html.escape(cs["reverse_ink"] if is_rev else cs["text"])

    x0, x1, y0, y1 = compute_ecdf_bounds(cell)
    eps_x = (x1 - x0) * 1e-6
    eps_y = (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 5, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 5, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]

    left_pad = (58.0 if ylabel else 48.0) * fscale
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
        for xt in x_ticks:
            px = to_sx(xt)
            out.append(f'  <line x1="{px:.2f}" y1="{ax_y:.2f}" x2="{px:.2f}" y2="{ax_y + ax_h:.2f}" stroke="{ink_hex}" stroke-opacity="0.15" stroke-width="1" />')
        for yt in y_ticks:
            py = to_sy(yt)
            out.append(f'  <line x1="{ax_x:.2f}" y1="{py:.2f}" x2="{ax_x + ax_w:.2f}" y2="{py:.2f}" stroke="{ink_hex}" stroke-opacity="0.15" stroke-width="1" />')

    if thresholds:
        out.extend(render_thresholds_svg_fills(thresholds, to_sx, to_sy))

    d_left, d_right = (x0, x1) if orient == "v" else (y0, y1)
    scale_y = 100.0 if stat == "percent" else 1.0

    for idx, sr in enumerate(series_list):
        xs = [float(v) for v in (sr.get("x") or ())]
        ys = [float(v) for v in (sr.get("y") or ())]
        if not xs:
            continue
        s_col = str(sr.get("color") or "") or pick_series_color(None, idx, cs["accent"])
        s_esc = html.escape(s_col)
        base_val = float(sr.get("base_val", 0.0))

        ci_lo = sr.get("ci_lo")
        ci_hi = sr.get("ci_hi")
        if isinstance(ci_lo, list) and isinstance(ci_hi, list) and len(ci_lo) == len(xs):
            poly_dv = _ecdf_band_polygon(
                xs,
                [float(v) for v in ci_lo],
                [float(v) for v in ci_hi],
                float(sr.get("base_ci_lo", base_val)),
                float(sr.get("base_ci_hi", base_val)),
                d_left,
                d_right,
                orient,
            )
            if len(poly_dv) >= 3:
                d_cmd = f"M {to_sx(poly_dv[0][0]):.2f} {to_sy(poly_dv[0][1]):.2f} " + " ".join(
                    f"L {to_sx(p[0]):.2f} {to_sy(p[1]):.2f}" for p in poly_dv[1:]
                ) + " Z"
                out.append(f'  <path d="{d_cmd}" fill="{s_esc}" fill-opacity="{0.16 * alpha:.2f}" />')

        if fill_area and fill_alpha > 0.0:
            step_pts = _ecdf_step_vertices(xs, ys, base_val, d_left, d_right, orient)
            if orient == "v":
                f_pts = [(step_pts[0][0], 0.0), *step_pts, (step_pts[-1][0], 0.0)]
            else:
                f_pts = [(0.0, step_pts[0][1]), *step_pts, (0.0, step_pts[-1][1])]
            f_cmd = f"M {to_sx(f_pts[0][0]):.2f} {to_sy(f_pts[0][1]):.2f} " + " ".join(
                f"L {to_sx(p[0]):.2f} {to_sy(p[1]):.2f}" for p in f_pts[1:]
            ) + " Z"
            out.append(f'  <path d="{f_cmd}" fill="{s_esc}" fill-opacity="{fill_alpha * alpha:.2f}" />')

        if mode == "step":
            pts_dv = _ecdf_step_vertices(xs, ys, base_val, d_left, d_right, orient)
            p_cmd = f"M {to_sx(pts_dv[0][0]):.2f} {to_sy(pts_dv[0][1]):.2f} " + " ".join(
                f"L {to_sx(p[0]):.2f} {to_sy(p[1]):.2f}" for p in pts_dv[1:]
            )
            out.append(
                f'  <path d="{p_cmd}" fill="none" stroke="{s_esc}" stroke-opacity="{alpha:.2f}" stroke-width="{lw:.2f}" stroke-linejoin="round" />'
            )
        else:
            m_cnt = len(xs)
            dot_r = max(1.8, mk_base * (1.0 if m_cnt <= 45 else max(0.45, math.sqrt(45.0 / m_cnt))))
            if d_left < xs[0]:
                p0 = (to_sx(d_left), to_sy(base_val)) if orient == "v" else (to_sx(base_val), to_sy(d_left))
                p1 = (to_sx(xs[0]), to_sy(base_val)) if orient == "v" else (to_sx(base_val), to_sy(xs[0]))
                out.append(
                    f'  <line x1="{p0[0]:.2f}" y1="{p0[1]:.2f}" x2="{p1[0]:.2f}" y2="{p1[1]:.2f}" stroke="{s_esc}" stroke-opacity="{alpha * 0.52:.2f}" stroke-width="{lw * 0.85:.2f}" />'
                )
            for k_i, (xv, yv) in enumerate(zip(xs, ys)):
                d_end = xs[k_i + 1] if k_i + 1 < m_cnt else max(d_right, xv)
                sx0 = to_sx(xv if orient == "v" else yv)
                sy0 = to_sy(yv if orient == "v" else xv)
                sx1 = to_sx(d_end if orient == "v" else yv)
                sy1 = to_sy(yv if orient == "v" else d_end)
                out.append(
                    f'  <line x1="{sx0:.2f}" y1="{sy0:.2f}" x2="{sx1:.2f}" y2="{sy1:.2f}" stroke="{s_esc}" stroke-opacity="{alpha:.2f}" stroke-width="{lw:.2f}" stroke-linecap="round" />'
                )
                if open_rings and k_i + 1 < m_cnt:
                    out.append(
                        f'  <circle cx="{sx1:.2f}" cy="{sy1:.2f}" r="{dot_r * 0.82:.2f}" fill="#0f172a" stroke="{s_esc}" stroke-width="1.3" />'
                    )
            for xv, yv in zip(xs, ys):
                cx_d = to_sx(xv if orient == "v" else yv)
                cy_d = to_sy(yv if orient == "v" else xv)
                out.append(
                    f'  <circle cx="{cx_d:.2f}" cy="{cy_d:.2f}" r="{dot_r:.2f}" fill="{s_esc}" fill-opacity="{alpha:.2f}" stroke="#0f172a" stroke-width="1.2" />'
                )

    for idx, sr in enumerate(series_list):
        xs = [float(v) for v in (sr.get("x") or ())]
        if not xs:
            continue
        ic_id = sr.get("icon_id")
        if ic_id and ic_id in icons_map:
            s_col = str(sr.get("color") or "") or pick_series_color(None, idx, cs["accent"])
            med_d = float(sr.get("med_x", xs[len(xs) // 2]))
            med_p = (0.5 * float(sr.get("n", 1))) if stat == "count" else (0.5 * scale_y)
            ix = to_sx(med_d if orient == "v" else med_p)
            iy = to_sy(med_p if orient == "v" else med_d)
            out.append(render_icon_svg_markup(icons_map[ic_id], ix, iy, 8.2 * fscale, s_col))

    if thresholds:
        out.extend(render_thresholds_svg_overlays(thresholds, to_sx, to_sy, ax_x, ax_y, ax_w, ax_h, fam_esc, fscale))

    x_suf = unit if orient == "v" else p_suffix
    y_suf = p_suffix if orient == "v" else unit
    out.append(f'  <path d="M {ax_x:.1f} {ax_y:.1f} L {ax_x:.1f} {ax_y + ax_h:.1f} L {ax_x + ax_w:.1f} {ax_y + ax_h:.1f}" fill="none" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1.2" />')
    for xt in x_ticks:
        out.append(f'  <text x="{to_sx(xt):.1f}" y="{ax_y + ax_h + 15.0 * fscale:.1f}" text-anchor="middle" fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(xt) + x_suf)}</text>')
    for yt in y_ticks:
        out.append(f'  <text x="{ax_x - 7.0:.1f}" y="{to_sy(yt):.1f}" text-anchor="end" dominant-baseline="middle" fill="{ink_hex}" font-family="{fam_esc}" font-size="{10.5 * fscale:.1f}">{html.escape(format_tick_number(yt) + y_suf)}</text>')
    return out


def _render_ecdf_tui(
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
    mode = str(cell.get("mode", "step"))

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    if label:
        hdr = f" {label}"[:inner_w]
        lines.append(f"{_ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}" if ansi else f"{hdr:<{inner_w}}")

    series_list = list(cell.get("series") or ())
    if not series_list or interior_h - len(lines) < 3:
        while len(lines) < interior_h:
            lines.append(" " * inner_w)
        return lines[:interior_h]

    x0, x1, y0, y1 = compute_ecdf_bounds(cell)
    y_top_s, y_bot_s = format_tick_number(y1), format_tick_number(y0)
    gutter_w = max(5, len(y_top_s) + 1, len(y_bot_s) + 1)
    plot_cols = max(8, inner_w - gutter_w - 2)
    plot_rows = max(2, interior_h - len(lines) - 1)

    canvas = BrailleCanvas(plot_cols, plot_rows)
    pw_sub = plot_cols * 2 - 1
    ph_sub = plot_rows * 4 - 1
    d_left, d_right = (x0, x1) if orient == "v" else (y0, y1)

    def to_bx(xv: float) -> int:
        return max(0, min(pw_sub, int(round(((xv - x0) / max(1e-9, x1 - x0)) * pw_sub))))

    def to_by(yv: float) -> int:
        return max(0, min(ph_sub, int(round((1.0 - (yv - y0) / max(1e-9, y1 - y0)) * ph_sub))))

    for idx, sr in enumerate(series_list):
        xs = [float(v) for v in (sr.get("x") or ())]
        ys = [float(v) for v in (sr.get("y") or ())]
        if not xs:
            continue
        s_hex = str(sr.get("color") or "") or pick_series_color(None, idx, primary_accent)
        base_val = float(sr.get("base_val", 0.0))
        if mode == "step":
            pts_dv = _ecdf_step_vertices(xs, ys, base_val, d_left, d_right, orient)
            for p_a, p_b in zip(pts_dv[:-1], pts_dv[1:]):
                canvas.draw_line(to_bx(p_a[0]), to_by(p_a[1]), to_bx(p_b[0]), to_by(p_b[1]), s_hex)
        else:
            m_cnt = len(xs)
            for k_i, (xv, yv) in enumerate(zip(xs, ys)):
                d_end = xs[k_i + 1] if k_i + 1 < m_cnt else max(d_right, xv)
                p_a = (xv, yv) if orient == "v" else (yv, xv)
                p_b = (d_end, yv) if orient == "v" else (yv, d_end)
                canvas.draw_line(to_bx(p_a[0]), to_by(p_a[1]), to_bx(p_b[0]), to_by(p_b[1]), s_hex)

    m_seq = _ansi_fg(cs["muted"], ansi)
    b_rows = canvas.render_rows(ansi=ansi)
    for r_idx, br in enumerate(b_rows):
        yl = y_top_s if r_idx == 0 else (y_bot_s if r_idx == len(b_rows) - 1 else "")
        if ansi:
            lines.append(f"{m_seq}{yl:>{gutter_w}} │{rst}{br} ")
        else:
            lines.append(f"{yl:>{gutter_w}} │{br} "[:inner_w].ljust(inner_w))

    x_lo_s, x_hi_s = format_tick_number(x0), format_tick_number(x1)
    gap_sp = max(1, plot_cols - len(x_lo_s) - len(x_hi_s))
    foot = f"{'':>{gutter_w + 2}}{x_lo_s}{' ' * gap_sp}{x_hi_s}"[:inner_w]
    lines.append(f"{m_seq}{foot:<{inner_w}}{rst}" if ansi else f"{foot:<{inner_w}}")

    while len(lines) < interior_h:
        lines.append(" " * inner_w)
    return lines[:interior_h]


register_chart_renderers(
    "ecdf",
    pillow=_render_ecdf_pillow,
    svg=_render_ecdf_svg,
    tui=_render_ecdf_tui,
)
