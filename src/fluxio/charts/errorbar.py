"""Level-3 Error Bar & 2D Uncertainty Cross Chart (`Visual` -> `Axis2D` -> `Errorbar`).

Features:
- Symmetric & asymmetric `yerr` and/or `xerr` (scalar float, 1D `±err`, or `(err_lo, err_hi)` 2-tuple).
- Numeric `(x, y)` or categorical inputs (`["A", "B"]`, or `{"Gemini": (92.6, 0.8), "Claude": (89.4, 1.2)}`).
- Connected curves (`linestyle='solid' | 'dashed' | 'dotted'`) OR discrete forest / 2D Pareto crosses (`line=False` / `linestyle='none'`).
- Clean end-caps by default (`capsize=4.5`), optional translucent confidence ribbon (`band=True`), all 6 vector markers + `fx.Icon` brand logos, `.threshold(...)`, and `.get_data()` + `.switch(...)` slot morphing."""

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
from ..morph import MorphItem, MorphTimeline, interp_slot_coords, resolve_switch_state
from ..theme import MONOSPACE_STACK, resolve_cell_style
from ..threshold import (
    render_thresholds_pillow_fills,
    render_thresholds_pillow_overlays,
    render_thresholds_svg_fills,
    render_thresholds_svg_overlays,
)
from .base import register_chart_renderers
from .braille import BrailleCanvas, _ansi_fg
from .families import (
    Axis2D,
    compute_axis_ticks,
    format_number_value,
    format_tick_number,
    normalize_axis_limits,
    normalize_legend_pos,
    pick_series_color,
)
from .plot import _draw_dashed_polyline_pillow, _pack_legend_rows, _truncate_text_pillow
from .scatter import (
    _expand_colors,
    _expand_markers,
    _expand_sizes,
    _is_scalar_number,
    _to_float_list,
    normalize_scatter_marker,
)

VALID_ERR_LINESTYLES: dict[str, str] = {
    "solid": "solid",
    "-": "solid",
    "dashed": "dashed",
    "--": "dashed",
    "dotted": "dotted",
    ":": "dotted",
    "none": "none",
    "": "none",
    "off": "none",
}


def _normalize_err_linestyle(raw: str | bool | None, line_flag: bool = True) -> str:
    if line_flag is False or raw is False:
        return "none"
    if raw is None or raw is True:
        return "solid"
    key = str(raw).strip().lower()
    if key in VALID_ERR_LINESTYLES:
        return VALID_ERR_LINESTYLES[key]
    raise ValueError(
        f"Invalid Errorbar linestyle={raw!r}. Expected 'solid', 'dashed', 'dotted', or 'none'."
    )


def _expand_err_pair(raw_err: Any, n: int) -> tuple[list[float], list[float]]:
    """Expand `None`, scalar `e`, 1D `[e_i]`, or 2-tuple `(lo_seq, hi_seq)` into `(err_lo, err_hi)` of length `n`."""
    if n <= 0 or raw_err is None:
        return ([0.0] * max(0, n), [0.0] * max(0, n))
    if _is_scalar_number(raw_err):
        v = abs(float(raw_err))
        return ([v] * n, [v] * n)

    seq = raw_err.tolist() if hasattr(raw_err, "tolist") else list(raw_err)
    if not seq:
        return ([0.0] * n, [0.0] * n)

    # Check 2-row asymmetric `(err_lo, err_hi)` where each element is an Iterable of numbers (and not a 2-point 1D scalar list unless nested!)
    if (
        len(seq) == 2
        and isinstance(seq[0], Iterable)
        and not isinstance(seq[0], (str, bytes))
        and isinstance(seq[1], Iterable)
        and not isinstance(seq[1], (str, bytes))
    ):
        lo_raw = _to_float_list(seq[0])
        hi_raw = _to_float_list(seq[1])
        lo = [abs(lo_raw[i % len(lo_raw)]) if lo_raw else 0.0 for i in range(n)]
        hi = [abs(hi_raw[i % len(hi_raw)]) if hi_raw else 0.0 for i in range(n)]
        return (lo, hi)

    vals = [abs(float(x)) for x in seq]
    expanded = [vals[i % len(vals)] for i in range(n)]
    return (list(expanded), list(expanded))


def _unpack_errorbar_inputs(
    x_or_y: Any,
    y_opt: Any,
    xerr_raw: Any,
    yerr_raw: Any,
) -> tuple[list[str] | None, list[float], list[float], list[float], list[float], list[float], list[float]]:
    """Unpack inputs into `(cats_or_None, xs, ys, xerr_lo, xerr_hi, yerr_lo, yerr_hi)`."""
    if isinstance(x_or_y, Mapping):
        cats: list[str] = []
        ys: list[float] = []
        ylo_d: list[float] = []
        yhi_d: list[float] = []
        has_inline_err = False
        for k, v in x_or_y.items():
            cats.append(str(k))
            if isinstance(v, Sequence) and not isinstance(v, (str, bytes)):
                ys.append(float(v[0]))
                if len(v) == 2:
                    e = abs(float(v[1]))
                    ylo_d.append(e)
                    yhi_d.append(e)
                    has_inline_err = True
                elif len(v) >= 3:
                    ylo_d.append(abs(float(v[1])))
                    yhi_d.append(abs(float(v[2])))
                    has_inline_err = True
                else:
                    ylo_d.append(0.0)
                    yhi_d.append(0.0)
            else:
                ys.append(float(v))
                ylo_d.append(0.0)
                yhi_d.append(0.0)
        n = len(ys)
        xs = [float(i) for i in range(n)]
        xlo, xhi = _expand_err_pair(xerr_raw, n)
        if yerr_raw is not None:
            ylo, yhi = _expand_err_pair(yerr_raw, n)
        elif has_inline_err:
            ylo, yhi = ylo_d, yhi_d
        else:
            ylo, yhi = [0.0] * n, [0.0] * n
        return (cats, xs, ys, xlo, xhi, ylo, yhi)

    if y_opt is not None:
        raw_x = x_or_y.tolist() if hasattr(x_or_y, "tolist") else list(x_or_y)
        ys = _to_float_list(y_opt)
        if len(raw_x) != len(ys):
            raise ValueError(
                f"Errorbar x and y must have identical lengths (got {len(raw_x)} vs {len(ys)})."
            )
        n = len(ys)
        if any(isinstance(el, str) for el in raw_x):
            cats_l = [str(el) for el in raw_x]
            xs = [float(i) for i in range(n)]
        else:
            cats_l = None
            xs = [float(el) for el in raw_x]
        xlo, xhi = _expand_err_pair(xerr_raw, n)
        ylo, yhi = _expand_err_pair(yerr_raw, n)
        return (cats_l, xs, ys, xlo, xhi, ylo, yhi)

    ys = _to_float_list(x_or_y)
    n = len(ys)
    xs = [float(i) for i in range(n)]
    xlo, xhi = _expand_err_pair(xerr_raw, n)
    ylo, yhi = _expand_err_pair(yerr_raw, n)
    return (None, xs, ys, xlo, xhi, ylo, yhi)


@dataclass
class _ErrorbarSeries:
    x_or_source: Any = None
    y_opt: Any = None
    yerr_raw: Any = None
    xerr_raw: Any = None
    s_raw: Any = 6.5
    color_raw: Any = None
    cmap: str = "viridis"
    marker_raw: Any = "circle"
    linestyle: str = "solid"
    linewidth: float = 2.0
    elinewidth: float = 1.6
    capsize: float = 4.5
    band: bool = False
    alpha: float = 0.92
    label: str = ""

    _static_cats: list[str] | None = field(default=None, init=False, repr=False)
    _static_x: list[float] = field(default_factory=list, init=False, repr=False)
    _static_y: list[float] = field(default_factory=list, init=False, repr=False)
    _static_xlo: list[float] = field(default_factory=list, init=False, repr=False)
    _static_xhi: list[float] = field(default_factory=list, init=False, repr=False)
    _static_ylo: list[float] = field(default_factory=list, init=False, repr=False)
    _static_yhi: list[float] = field(default_factory=list, init=False, repr=False)
    _static_sizes: list[float] = field(default_factory=list, init=False, repr=False)
    _static_colors: list[str | None] = field(default_factory=list, init=False, repr=False)
    _static_markers: list[str] = field(default_factory=list, init=False, repr=False)
    _static_uids: list[str] = field(default_factory=list, init=False, repr=False)
    _err_by_uid: dict[str, tuple[float, float, float, float]] = field(default_factory=dict, init=False, repr=False)
    _slot_xs: list[float] = field(default_factory=list, init=False, repr=False)
    _morph: MorphTimeline = field(default_factory=MorphTimeline, init=False, repr=False)
    _uniform_color: str | None = field(default=None, init=False, repr=False)
    _default_marker: str = field(default="circle", init=False, repr=False)
    _icons: dict[str, Icon] = field(default_factory=dict, init=False, repr=False)

    _is_callable: bool = field(default=False, init=False, repr=False)
    _is_iterator: bool = field(default=False, init=False, repr=False)
    _iter_items: list[Any] = field(default_factory=list, init=False, repr=False)
    _iter_exhausted: bool = field(default=False, init=False, repr=False)
    _step_cursor: int = field(default=0, init=False, repr=False)

    def __post_init__(self) -> None:
        self.linewidth = max(0.5, float(self.linewidth))
        self.elinewidth = max(0.6, float(self.elinewidth))
        self.capsize = max(0.0, float(self.capsize))
        self.alpha = max(0.05, min(1.0, float(self.alpha)))

        if isinstance(self.marker_raw, (str, Icon)) or self.marker_raw is None:
            if isinstance(self.marker_raw, str) and self.marker_raw.strip().lower() in ("none", ""):
                self._default_marker = "none"
            else:
                self._default_marker = normalize_scatter_marker(self.marker_raw, self._icons)
        else:
            seq_m = [normalize_scatter_marker(m, self._icons) for m in self.marker_raw]
            self._default_marker = seq_m[0] if seq_m else "circle"

        if self.x_or_source is None and self.y_opt is None:
            return

        if self.y_opt is not None or isinstance(self.x_or_source, Mapping):
            cats, xs, ys, xlo, xhi, ylo, yhi = _unpack_errorbar_inputs(
                self.x_or_source, self.y_opt, self.xerr_raw, self.yerr_raw
            )
            self._init_static(cats, xs, ys, xlo, xhi, ylo, yhi)
        elif callable(self.x_or_source):
            self._is_callable = True
            self._uniform_color = self.color_raw if isinstance(self.color_raw, str) else None
        elif isinstance(self.x_or_source, Iterator):
            self._is_iterator = True
            self._uniform_color = self.color_raw if isinstance(self.color_raw, str) else None
        elif isinstance(self.x_or_source, Iterable):
            cats, xs, ys, xlo, xhi, ylo, yhi = _unpack_errorbar_inputs(
                self.x_or_source, None, self.xerr_raw, self.yerr_raw
            )
            self._init_static(cats, xs, ys, xlo, xhi, ylo, yhi)
        else:
            raise TypeError(
                "Errorbar expects (x, y), a y sequence, a dict, a callable f(t), or a generator."
            )

    def _init_static(
        self,
        cats: list[str] | None,
        xs: list[float],
        ys: list[float],
        xlo: list[float],
        xhi: list[float],
        ylo: list[float],
        yhi: list[float],
    ) -> None:
        n = len(ys)
        self._static_cats = cats
        self._static_x = xs
        self._static_y = ys
        self._static_xlo = xlo
        self._static_xhi = xhi
        self._static_ylo = ylo
        self._static_yhi = yhi
        self._static_sizes = _expand_sizes(self.s_raw, n, 6.5)
        u_col, pt_cols = _expand_colors(self.color_raw, n, self.cmap)
        self._uniform_color = u_col
        self._static_colors = pt_cols
        if self._default_marker == "none":
            self._static_markers = ["circle"] * n
        else:
            self._static_markers = _expand_markers(self.marker_raw, n, self._default_marker, self._icons)
        self._static_uids = [f"eb_{i}_{cats[i] if cats else i}" for i in range(n)]
        self._err_by_uid = {
            self._static_uids[i]: (xlo[i], xhi[i], ylo[i], yhi[i])
            for i in range(n)
        }
        self._slot_xs = list(xs)
        self._morph.clear()

    @property
    def is_dynamic(self) -> bool:
        return self._is_callable or self._is_iterator or self._morph.active

    @property
    def morph_duration(self) -> float:
        return self._morph.recommended_duration()

    def reset_cursor(self) -> None:
        self._step_cursor = 0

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
                    uid=self._static_uids[i],
                    label=lbl,
                    value=float(self._static_y[i]),
                    x=float(self._static_x[i]),
                    color=self._static_colors[i] or self._uniform_color,
                    icon=ic,
                    marker=mk,
                    size=float(self._static_sizes[i]),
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
            raise RuntimeError("Cannot call .switch() on a dynamic callable/generator Errorbar series.")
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
        self._static_sizes = [float(it.size) if it.size is not None else 6.5 for it in nxt]
        self._static_colors = [it.color for it in nxt]
        self._static_markers = [it.icon or it.marker or "circle" for it in nxt]
        self._static_xlo = [self._err_by_uid.get(it.uid, (0.0, 0.0, 0.0, 0.0))[0] for it in nxt]
        self._static_xhi = [self._err_by_uid.get(it.uid, (0.0, 0.0, 0.0, 0.0))[1] for it in nxt]
        self._static_ylo = [self._err_by_uid.get(it.uid, (0.0, 0.0, 0.0, 0.0))[2] for it in nxt]
        self._static_yhi = [self._err_by_uid.get(it.uid, (0.0, 0.0, 0.0, 0.0))[3] for it in nxt]

    def _unpack_dynamic_payload(self, raw: Any) -> dict[str, Any]:
        if isinstance(raw, Mapping):
            cats, xs, ys, xlo, xhi, ylo, yhi = _unpack_errorbar_inputs(raw, None, self.xerr_raw, self.yerr_raw)
        elif isinstance(raw, tuple) and len(raw) == 4:
            cats, xs, ys, xlo, xhi, ylo, yhi = _unpack_errorbar_inputs(raw[0], raw[1], raw[3], raw[2])
        elif isinstance(raw, tuple) and len(raw) == 3:
            cats, xs, ys, xlo, xhi, ylo, yhi = _unpack_errorbar_inputs(raw[0], raw[1], self.xerr_raw, raw[2])
        elif isinstance(raw, tuple) and len(raw) == 2:
            cats, xs, ys, xlo, xhi, ylo, yhi = _unpack_errorbar_inputs(raw[0], raw[1], self.xerr_raw, self.yerr_raw)
        else:
            cats, xs, ys, xlo, xhi, ylo, yhi = _unpack_errorbar_inputs(raw, None, self.xerr_raw, self.yerr_raw)
        n = len(ys)
        _, cols = _expand_colors(self.color_raw, n, self.cmap)
        mks = ["circle"] * n if self._default_marker == "none" else _expand_markers(self.marker_raw, n, self._default_marker, self._icons)
        return {
            "categories": cats,
            "x": xs,
            "y": ys,
            "xerr_lo": xlo,
            "xerr_hi": xhi,
            "yerr_lo": ylo,
            "yerr_hi": yhi,
            "sizes": _expand_sizes(self.s_raw, n, 6.5),
            "colors": cols,
            "markers": mks,
        }

    def evaluate(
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
                    "categories": [it.label for it in items_t] if self._static_cats is not None else None,
                    "x": interp_slot_coords(self._slot_xs, slots_t),
                    "y": [float(it.value) for it in items_t],
                    "xerr_lo": [self._err_by_uid.get(it.uid, (0.0, 0.0, 0.0, 0.0))[0] for it in items_t],
                    "xerr_hi": [self._err_by_uid.get(it.uid, (0.0, 0.0, 0.0, 0.0))[1] for it in items_t],
                    "yerr_lo": [self._err_by_uid.get(it.uid, (0.0, 0.0, 0.0, 0.0))[2] for it in items_t],
                    "yerr_hi": [self._err_by_uid.get(it.uid, (0.0, 0.0, 0.0, 0.0))[3] for it in items_t],
                    "sizes": [float(it.size) if it.size is not None else 6.5 for it in items_t],
                    "colors": [it.color for it in items_t],
                    "markers": [it.icon or it.marker or "circle" for it in items_t],
                }
            return {
                "categories": list(self._static_cats) if self._static_cats is not None else None,
                "x": list(self._static_x),
                "y": list(self._static_y),
                "xerr_lo": list(self._static_xlo),
                "xerr_hi": list(self._static_xhi),
                "yerr_lo": list(self._static_ylo),
                "yerr_hi": list(self._static_yhi),
                "sizes": list(self._static_sizes),
                "colors": list(self._static_colors),
                "markers": list(self._static_markers),
            }

        if self._is_callable:
            assert callable(self.x_or_source)
            return self._unpack_dynamic_payload(self.x_or_source(float(t)))

        assert isinstance(self.x_or_source, Iterator)
        idx = self._step_cursor if step_index is None else max(0, int(step_index))
        if step_index is None:
            self._step_cursor += 1
        while len(self._iter_items) <= idx and not self._iter_exhausted:
            try:
                self._iter_items.append(next(self.x_or_source))
            except StopIteration:
                self._iter_exhausted = True
                break
        if not self._iter_items:
            return self._unpack_dynamic_payload([])
        return self._unpack_dynamic_payload(self._iter_items[min(idx, len(self._iter_items) - 1)])


class Errorbar(Axis2D):
    """2D Error Bar & Uncertainty Cross chart (`Visual` -> `Axis2D` -> `Errorbar`)."""

    kind: str = "errorbar"

    def __init__(
        self,
        x_or_y: Any = None,
        y: Any = None,
        *,
        yerr: Any = None,
        xerr: Any = None,
        line: bool = True,
        linestyle: str | bool | None = None,
        linewidth: float = 2.0,
        elinewidth: float = 1.6,
        capsize: float = 4.5,
        band: bool = False,
        marker: Any = "circle",
        s: Any = 6.5,
        sizes: Any = None,
        color: Any = None,
        cmap: str = "viridis",
        alpha: float = 0.92,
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
        self.unit = str(unit)
        self.precision = precision
        self._series: list[_ErrorbarSeries] = []
        self._mutation_version: int = 0

        if x_or_y is not None or y is not None:
            self.errorbar(
                x_or_y,
                y,
                yerr=yerr,
                xerr=xerr,
                line=line,
                linestyle=linestyle,
                linewidth=linewidth,
                elinewidth=elinewidth,
                capsize=capsize,
                band=band,
                marker=marker,
                s=sizes if sizes is not None else s,
                color=color,
                cmap=cmap,
                alpha=alpha,
                label=label,
            )

    def errorbar(
        self,
        x_or_y: Any,
        y: Any = None,
        *,
        yerr: Any = None,
        xerr: Any = None,
        line: bool = True,
        linestyle: str | bool | None = None,
        linewidth: float = 2.0,
        elinewidth: float = 1.6,
        capsize: float = 4.5,
        band: bool = False,
        marker: Any = "circle",
        s: Any = 6.5,
        sizes: Any = None,
        color: Any = None,
        cmap: str = "viridis",
        alpha: float = 0.92,
        label: str = "",
        card_title: str | None = None,
        xlabel: str | None = None,
        ylabel: str | None = None,
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        legend: bool | str | None = None,
    ) -> Errorbar:
        """Superpose an error-bar series onto this `Errorbar` chart."""
        if card_title is not None:
            self.label = card_title
        if xlabel is not None:
            self.xlabel = xlabel
        if ylabel is not None:
            self.ylabel = ylabel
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

        eff_ls = _normalize_err_linestyle(linestyle, line_flag=line)
        self._series.append(
            _ErrorbarSeries(
                x_or_source=x_or_y,
                y_opt=y,
                yerr_raw=yerr,
                xerr_raw=xerr,
                s_raw=sizes if sizes is not None else s,
                color_raw=color,
                cmap=cmap,
                marker_raw=marker,
                linestyle=eff_ls,
                linewidth=linewidth,
                elinewidth=elinewidth,
                capsize=capsize,
                band=bool(band),
                alpha=alpha,
                label=label,
            )
        )
        self._mutation_version += 1
        return self

    @property
    def is_dynamic(self) -> bool:
        return any(sr.is_dynamic for sr in self._series)

    @property
    def morph_duration(self) -> float:
        return max((sr.morph_duration for sr in self._series), default=0.0)

    def reset_cursor(self) -> None:
        for sr in self._series:
            sr.reset_cursor()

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
    ) -> Errorbar:
        """Swap or reorder points & their error bars smoothly across X/category slots."""
        if not self._series:
            return self
        if series < 0 or series >= len(self._series):
            raise IndexError(f"Series index {series} out of range (count={len(self._series)}).")
        self._series[series].apply_switch(swaps_or_items, second_idx, step_duration=step_duration)
        self._mutation_version += 1
        return self

    def evaluate_tick_update(self, t: float, step_index: int | None = None) -> dict[str, Any]:
        evals = [sr.evaluate(t, step_index=step_index, animated=True) for sr in self._series]
        cats = next((ev["categories"] for ev in evals if ev.get("categories") is not None), None)
        return {
            "id": self.id,
            "categories": cats,
            "series_data": evals,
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
        all_icons: dict[str, Icon] = {}
        used_icons: set[str] = set()
        series_specs: list[dict[str, Any]] = []
        categories: list[str] | None = None

        for sr in self._series:
            all_icons.update(sr._icons)
            frames: list[dict[str, Any]] | None = None
            if bake_duration is not None and sr.is_dynamic:
                sr.reset_cursor()
                n_frames = max(2, int(round(bake_duration * fps)))
                frames = [
                    sr.evaluate(i / fps, step_index=i, total_budget=bake_duration, animated=True)
                    for i in range(n_frames)
                ]
                cur = frames[0]
                for fr in frames:
                    for mid in fr.get("markers") or ():
                        if isinstance(mid, str) and mid.startswith("icon_"):
                            used_icons.add(mid)
            else:
                cur = sr.evaluate(t, step_index=step_index)

            if categories is None and cur.get("categories") is not None:
                categories = list(cur["categories"])

            for mid in cur.get("markers") or ():
                if isinstance(mid, str) and mid.startswith("icon_"):
                    used_icons.add(mid)
            rep_m = (
                "none"
                if sr._default_marker == "none"
                else (cur["markers"][0] if cur["markers"] else sr._default_marker)
            )
            if isinstance(rep_m, str) and rep_m.startswith("icon_"):
                used_icons.add(rep_m)

            series_specs.append(
                {
                    "label": sr.label,
                    "x": cur["x"],
                    "y": cur["y"],
                    "xerr_lo": cur["xerr_lo"],
                    "xerr_hi": cur["xerr_hi"],
                    "yerr_lo": cur["yerr_lo"],
                    "yerr_hi": cur["yerr_hi"],
                    "sizes": cur["sizes"],
                    "colors": cur["colors"],
                    "markers": cur["markers"],
                    "color": sr._uniform_color,
                    "marker": rep_m,
                    "linestyle": sr.linestyle,
                    "linewidth": sr.linewidth,
                    "elinewidth": sr.elinewidth,
                    "capsize": sr.capsize,
                    "band": sr.band,
                    "alpha": sr.alpha,
                    "frames": frames,
                }
            )

        icons_dict = {
            iid: all_icons[iid].to_dict()
            for iid in sorted(used_icons)
            if iid in all_icons
        }

        cell_tmp = {
            "categories": categories,
            "series": series_specs,
            "xlim": list(self.xlim) if self.xlim else None,
            "ylim": list(self.ylim) if self.ylim else None,
            "xmin": self.xmin,
            "xmax": self.xmax,
            "ymin": self.ymin,
            "ymax": self.ymax,
            "thresholds": [],
        }
        bx0, bx1, by0, by1 = compute_errorbar_bounds(cell_tmp, self._thresholds)
        compiled_th = [th.compile_spec(bx0, bx1, by0, by1) for th in self._thresholds]

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": "errorbar",
            "categories": categories,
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
            "series": series_specs,
        }


def errorbar(
    x_or_y: Any = None,
    y: Any = None,
    *,
    yerr: Any = None,
    xerr: Any = None,
    line: bool = True,
    linestyle: str | bool | None = None,
    linewidth: float = 2.0,
    elinewidth: float = 1.6,
    capsize: float = 4.5,
    band: bool = False,
    marker: Any = "circle",
    s: Any = 6.5,
    sizes: Any = None,
    color: Any = None,
    cmap: str = "viridis",
    alpha: float = 0.92,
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
) -> Errorbar:
    """Functional alias creating a standalone `Errorbar` chart."""
    return Errorbar(
        x_or_y,
        y,
        yerr=yerr,
        xerr=xerr,
        line=line,
        linestyle=linestyle,
        linewidth=linewidth,
        elinewidth=elinewidth,
        capsize=capsize,
        band=band,
        marker=marker,
        s=s,
        sizes=sizes,
        color=color,
        cmap=cmap,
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


def compute_errorbar_bounds(
    cell: Mapping[str, Any],
    raw_thresholds: Sequence[Any] = (),
) -> tuple[float, float, float, float]:
    series_list = list(cell.get("series") or ())
    cats = cell.get("categories")
    has_icons = any(
        (isinstance(sr.get("marker"), str) and str(sr["marker"]).startswith("icon_"))
        or any(isinstance(m, str) and m.startswith("icon_") for m in (sr.get("markers") or ()))
        for sr in series_list
    )

    x_lo, x_hi = float("inf"), float("-inf")
    y_lo, y_hi = float("inf"), float("-inf")
    for sr in series_list:
        xs = sr.get("x") or ()
        ys = sr.get("y") or ()
        xlos = sr.get("xerr_lo") or ()
        xhis = sr.get("xerr_hi") or ()
        ylos = sr.get("yerr_lo") or ()
        yhis = sr.get("yerr_hi") or ()
        n = min(len(xs), len(ys))
        for i in range(n):
            xv, yv = float(xs[i]), float(ys[i])
            if not (math.isfinite(xv) and math.isfinite(yv)):
                continue
            ex_l = float(xlos[i]) if i < len(xlos) else 0.0
            ex_h = float(xhis[i]) if i < len(xhis) else 0.0
            ey_l = float(ylos[i]) if i < len(ylos) else 0.0
            ey_h = float(yhis[i]) if i < len(yhis) else 0.0
            x_lo = min(x_lo, xv - ex_l)
            x_hi = max(x_hi, xv + ex_h)
            y_lo = min(y_lo, yv - ey_l)
            y_hi = max(y_hi, yv + ey_h)

    if not math.isfinite(x_lo) or not math.isfinite(x_hi):
        x_lo, x_hi = 0.0, 1.0
    elif x_hi <= x_lo:
        x_lo -= 0.5
        x_hi += 0.5

    if not math.isfinite(y_lo) or not math.isfinite(y_hi):
        y_lo, y_hi = 0.0, 1.0
    elif y_hi <= y_lo:
        y_lo -= 0.5
        y_hi += 0.5

    pad_frac = 0.14 if has_icons else 0.08
    if cats:
        x0, x1 = min(-0.55, x_lo - 0.3), max(len(cats) - 0.45, x_hi + 0.3)
    else:
        dx = (x_hi - x_lo) * pad_frac
        x0, x1 = x_lo - dx, x_hi + dx

    dy = (y_hi - y_lo) * pad_frac
    y0, y1 = y_lo - dy, y_hi + dy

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


def _draw_err_marker_pillow(
    pdraw: ImageDraw.ImageDraw,
    plot_layer: Image.Image,
    mk: str,
    px: float,
    py: float,
    rad: float,
    col_hex: str,
    alpha: float,
    rgba: Any,
    icons_map: Mapping[str, Any],
    s: float,
) -> None:
    if mk == "none":
        return
    if mk.startswith("icon_") and mk in icons_map:
        draw_icon_on_pillow(plot_layer, icons_map[mk], px, py, rad * 1.9, col_hex)
        return
    fill_c = rgba(col_hex, alpha)
    ring_c = rgba("#0f172a", 0.92)
    rw = max(1, int(round(1.3 * s)))
    if mk == "square":
        pdraw.rectangle([px - rad, py - rad, px + rad, py + rad], fill=fill_c, outline=ring_c, width=rw)
    elif mk == "diamond":
        r2 = rad * 1.18
        pdraw.polygon([(px, py - r2), (px + r2, py), (px, py + r2), (px - r2, py)], fill=fill_c, outline=ring_c)
    elif mk == "triangle":
        r2 = rad * 1.18
        pdraw.polygon([(px, py - r2), (px + r2, py + r2 * 0.85), (px - r2, py + r2 * 0.85)], fill=fill_c, outline=ring_c)
    else:
        pdraw.ellipse([px - rad, py - rad, px + rad, py + rad], fill=fill_c, outline=ring_c, width=rw)


def _render_errorbar_pillow(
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

    cats = cell.get("categories")
    series_list = list(cell.get("series") or ())
    thresholds = cell.get("thresholds") or []

    leg_items_all = [
        {"label": sr.get("label", ""), "color": sr.get("color"), "linestyle": sr.get("linestyle", "solid") if sr.get("linestyle") != "none" else "solid"}
        for sr in series_list
        if str(sr.get("label", "")).strip()
    ] + [
        {"label": th.get("label", ""), "color": th.get("color"), "linestyle": th.get("linestyle", "dashed")}
        for th in thresholds
        if th.get("in_legend") and str(th.get("label", "")).strip()
    ]
    leg_mode = normalize_legend_pos(cell.get("legend", True))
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
    f_axis = load_font(int(round(12.0 * fscale * s)), bold=True, mono=is_mono)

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

    x0, x1, y0, y1 = compute_errorbar_bounds(cell)
    eps_x, eps_y = (x1 - x0) * 1e-6, (y1 - y0) * 1e-6
    x_ticks = [t for t in compute_axis_ticks(x0, x1, 5, step=cell.get("xstep")) if x0 - eps_x <= t <= x1 + eps_x]
    y_ticks = [t for t in compute_axis_ticks(y0, y1, 5, step=cell.get("ystep")) if y0 - eps_y <= t <= y1 + eps_y]
    max_yt_w = max((tdraw.textlength(format_tick_number(t), font=f_tick) for t in y_ticks), default=22.0 * s)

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
        if not cats:
            for xt in x_ticks:
                px = ax_x + to_lx(xt)
                tdraw.line([(px, ax_y), (px, ax_y + ax_h)], fill=g_col, width=max(1, int(round(s))))
        for yt in y_ticks:
            py = ax_y + to_ly(yt)
            tdraw.line([(ax_x, py), (ax_x + ax_w, py)], fill=g_col, width=max(1, int(round(s))))

    pw_i, ph_i = max(4, int(round(ax_w))), max(4, int(round(ax_h)))
    plot_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
    if thresholds:
        plot_layer = render_thresholds_pillow_fills(plot_layer, thresholds, to_lx, to_ly, rgba)
    pdraw = ImageDraw.Draw(plot_layer)

    for s_idx, sr in enumerate(series_list):
        s_col = pick_series_color(sr.get("color"), s_idx, cs["accent"])
        s_alpha = float(sr.get("alpha", 0.92))
        xs = [float(v) for v in (sr.get("x") or ())]
        ys = [float(v) for v in (sr.get("y") or ())]
        xlos = [float(v) for v in (sr.get("xerr_lo") or ())]
        xhis = [float(v) for v in (sr.get("xerr_hi") or ())]
        ylos = [float(v) for v in (sr.get("yerr_lo") or ())]
        yhis = [float(v) for v in (sr.get("yerr_hi") or ())]
        sizes = [float(v) for v in (sr.get("sizes") or ())]
        pt_cols = sr.get("colors") or []
        pt_mks = sr.get("markers") or []
        def_mk = str(sr.get("marker", "circle"))
        ls = str(sr.get("linestyle", "solid"))
        lw = max(1, int(round(float(sr.get("linewidth", 2.0)) * s)))
        elw = max(1, int(round(float(sr.get("elinewidth", 1.6)) * s)))
        cap_px = float(sr.get("capsize", 4.5)) * s
        n = min(len(xs), len(ys))
        if n == 0:
            continue

        # 1. Optional translucent confidence band
        if sr.get("band") and n >= 2:
            band_layer = Image.new("RGBA", (pw_i, ph_i), (0, 0, 0, 0))
            b_pts = [(to_lx(xs[i]), to_ly(ys[i] + (yhis[i] if i < len(yhis) else 0.0))) for i in range(n)] + [
                (to_lx(xs[i]), to_ly(ys[i] - (ylos[i] if i < len(ylos) else 0.0))) for i in range(n - 1, -1, -1)
            ]
            ImageDraw.Draw(band_layer).polygon(b_pts, fill=rgba(s_col, 0.16))
            plot_layer = Image.alpha_composite(plot_layer, band_layer)
            pdraw = ImageDraw.Draw(plot_layer)

        # 2. Optional connecting curve
        if ls != "none" and n >= 2:
            line_pts = [(to_lx(xs[i]), to_ly(ys[i])) for i in range(n)]
            _draw_dashed_polyline_pillow(pdraw, line_pts, rgba(s_col, s_alpha), lw, ls, s)

        # 3. Error bars + caps
        for i in range(n):
            p_col = str(pt_cols[i]) if (i < len(pt_cols) and pt_cols[i]) else s_col
            e_rgba = rgba(p_col, min(1.0, s_alpha * 0.88))
            cx, cy = to_lx(xs[i]), to_ly(ys[i])
            ex_l = xlos[i] if i < len(xlos) else 0.0
            ex_h = xhis[i] if i < len(xhis) else 0.0
            ey_l = ylos[i] if i < len(ylos) else 0.0
            ey_h = yhis[i] if i < len(yhis) else 0.0

            if ey_l > 0.0 or ey_h > 0.0:
                py_lo, py_hi = to_ly(ys[i] - ey_l), to_ly(ys[i] + ey_h)
                pdraw.line([(cx, py_lo), (cx, py_hi)], fill=e_rgba, width=elw)
                if cap_px > 0.5:
                    pdraw.line([(cx - cap_px, py_lo), (cx + cap_px, py_lo)], fill=e_rgba, width=elw)
                    pdraw.line([(cx - cap_px, py_hi), (cx + cap_px, py_hi)], fill=e_rgba, width=elw)

            if ex_l > 0.0 or ex_h > 0.0:
                px_lo, px_hi = to_lx(xs[i] - ex_l), to_lx(xs[i] + ex_h)
                pdraw.line([(px_lo, cy), (px_hi, cy)], fill=e_rgba, width=elw)
                if cap_px > 0.5:
                    pdraw.line([(px_lo, cy - cap_px), (px_lo, cy + cap_px)], fill=e_rgba, width=elw)
                    pdraw.line([(px_hi, cy - cap_px), (px_hi, cy + cap_px)], fill=e_rgba, width=elw)

        # 4. Markers / Icons on top of error stems
        if def_mk != "none":
            for i in range(n):
                p_col = str(pt_cols[i]) if (i < len(pt_cols) and pt_cols[i]) else s_col
                mk_i = str(pt_mks[i]) if i < len(pt_mks) else def_mk
                rad_i = (sizes[i] if i < len(sizes) else 6.5) * 0.68 * s
                _draw_err_marker_pillow(pdraw, plot_layer, mk_i, to_lx(xs[i]), to_ly(ys[i]), rad_i, p_col, s_alpha, rgba, icons_map, s)

    if thresholds:
        render_thresholds_pillow_overlays(
            plot_layer, thresholds, to_lx, to_ly, rgba, load_font, fscale, s, is_mono, _draw_dashed_polyline_pillow
        )

    tdraw._image.alpha_composite(plot_layer, dest=(int(round(ax_x)), int(round(ax_y))))  # type: ignore[attr-defined]

    sp_col = rgba(ink_hex, 0.36)
    tdraw.line([(ax_x, ax_y), (ax_x, ax_y + ax_h), (ax_x + ax_w, ax_y + ax_h)], fill=sp_col, width=max(1, int(round(1.2 * s))))
    for yt in y_ticks:
        tdraw.text((ax_x - 8.0 * s, ax_y + to_ly(yt)), format_tick_number(yt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rm")
    if cats:
        slot_w = ax_w / max(1, len(cats))
        xs_ref = (series_list[0].get("x") or list(range(len(cats)))) if series_list else list(range(len(cats)))
        for idx_c, c_lbl in enumerate(cats):
            xv_c = float(xs_ref[idx_c]) if idx_c < len(xs_ref) else float(idx_c)
            fit_c = _truncate_text_pillow(tdraw, str(c_lbl), f_cat, max(28.0 * s, slot_w - 6.0 * s))
            tdraw.text((ax_x + to_lx(xv_c), ax_y + ax_h + 7.0 * s), fit_c, fill=rgba(txt_hex, 0.92), font=f_cat, anchor="mt")
    else:
        for xt in x_ticks:
            tdraw.text((ax_x + to_lx(xt), ax_y + ax_h + 7.0 * s), format_tick_number(xt), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="mt")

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


def _render_errorbar_svg(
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
    icons_map: dict[str, Any] = cell.get("icons") or {}

    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fscale = float(cs["font_scale"]) * card_ui

    cats = cell.get("categories")
    series_list = list(cell.get("series") or ())
    thresholds = cell.get("thresholds") or []
    label = str(cell.get("label", "")).strip()
    has_header = bool(label) or bool(cell.get("dynamic"))
    ink_hex = html.escape(cs["reverse_ink"] if is_rev else cs["muted"])
    txt_hex = html.escape(cs["reverse_ink"] if is_rev else cs["text"])

    x0, x1, y0, y1 = compute_errorbar_bounds(cell)
    left_pad = 48.0 * fscale
    top_pad = (38.0 if has_header else 14.0) * fscale
    bot_pad = 32.0 * fscale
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

    for s_idx, sr in enumerate(series_list):
        s_col = pick_series_color(sr.get("color"), s_idx, cs["accent"])
        xs = [float(v) for v in (sr.get("x") or ())]
        ys = [float(v) for v in (sr.get("y") or ())]
        xlos = [float(v) for v in (sr.get("xerr_lo") or ())]
        xhis = [float(v) for v in (sr.get("xerr_hi") or ())]
        ylos = [float(v) for v in (sr.get("yerr_lo") or ())]
        yhis = [float(v) for v in (sr.get("yerr_hi") or ())]
        sizes = [float(v) for v in (sr.get("sizes") or ())]
        pt_cols = sr.get("colors") or []
        pt_mks = sr.get("markers") or []
        def_mk = str(sr.get("marker", "circle"))
        ls = str(sr.get("linestyle", "solid"))
        lw = float(sr.get("linewidth", 2.0))
        elw = float(sr.get("elinewidth", 1.6))
        cap_px = float(sr.get("capsize", 4.5))
        n = min(len(xs), len(ys))
        if n == 0:
            continue

        if sr.get("band") and n >= 2:
            b_pts = [(to_sx(xs[i]), to_sy(ys[i] + (yhis[i] if i < len(yhis) else 0.0))) for i in range(n)] + [
                (to_sx(xs[i]), to_sy(ys[i] - (ylos[i] if i < len(ylos) else 0.0))) for i in range(n - 1, -1, -1)
            ]
            cmds = [f"M {b_pts[0][0]:.2f} {b_pts[0][1]:.2f}"] + [f"L {p[0]:.2f} {p[1]:.2f}" for p in b_pts[1:]]
            out.append(f'  <path d="{" ".join(cmds)} Z" fill="{html.escape(s_col)}" fill-opacity="0.16" />')

        if ls != "none" and n >= 2:
            dash = ' stroke-dasharray="5 3.5"' if ls == "dashed" else (' stroke-dasharray="1.8 3"' if ls == "dotted" else "")
            cmds_l = [f"M {to_sx(xs[0]):.2f} {to_sy(ys[0]):.2f}"] + [f"L {to_sx(xs[i]):.2f} {to_sy(ys[i]):.2f}" for i in range(1, n)]
            out.append(f'  <path d="{" ".join(cmds_l)}" fill="none" stroke="{html.escape(s_col)}" stroke-width="{lw:.2f}"{dash} />')

        for i in range(n):
            p_col = str(pt_cols[i]) if (i < len(pt_cols) and pt_cols[i]) else s_col
            p_esc = html.escape(p_col)
            cx, cy = to_sx(xs[i]), to_sy(ys[i])
            ex_l = xlos[i] if i < len(xlos) else 0.0
            ex_h = xhis[i] if i < len(xhis) else 0.0
            ey_l = ylos[i] if i < len(ylos) else 0.0
            ey_h = yhis[i] if i < len(yhis) else 0.0

            if ey_l > 0.0 or ey_h > 0.0:
                py_lo, py_hi = to_sy(ys[i] - ey_l), to_sy(ys[i] + ey_h)
                out.append(f'  <line x1="{cx:.2f}" y1="{py_lo:.2f}" x2="{cx:.2f}" y2="{py_hi:.2f}" stroke="{p_esc}" stroke-width="{elw:.2f}" />')
                if cap_px > 0.5:
                    out.append(f'  <line x1="{cx - cap_px:.2f}" y1="{py_lo:.2f}" x2="{cx + cap_px:.2f}" y2="{py_lo:.2f}" stroke="{p_esc}" stroke-width="{elw:.2f}" />')
                    out.append(f'  <line x1="{cx - cap_px:.2f}" y1="{py_hi:.2f}" x2="{cx + cap_px:.2f}" y2="{py_hi:.2f}" stroke="{p_esc}" stroke-width="{elw:.2f}" />')

            if ex_l > 0.0 or ex_h > 0.0:
                px_lo, px_hi = to_sx(xs[i] - ex_l), to_sx(xs[i] + ex_h)
                out.append(f'  <line x1="{px_lo:.2f}" y1="{cy:.2f}" x2="{px_hi:.2f}" y2="{cy:.2f}" stroke="{p_esc}" stroke-width="{elw:.2f}" />')
                if cap_px > 0.5:
                    out.append(f'  <line x1="{px_lo:.2f}" y1="{cy - cap_px:.2f}" x2="{px_lo:.2f}" y2="{cy + cap_px:.2f}" stroke="{p_esc}" stroke-width="{elw:.2f}" />')
                    out.append(f'  <line x1="{px_hi:.2f}" y1="{cy - cap_px:.2f}" x2="{px_hi:.2f}" y2="{cy + cap_px:.2f}" stroke="{p_esc}" stroke-width="{elw:.2f}" />')

            if def_mk != "none":
                mk_i = str(pt_mks[i]) if i < len(pt_mks) else def_mk
                rad_i = (sizes[i] if i < len(sizes) else 6.5) * 0.68
                if mk_i.startswith("icon_") and mk_i in icons_map:
                    out.append(render_icon_svg_markup(icons_map[mk_i], cx, cy, rad_i * 1.9, p_col))
                else:
                    out.append(f'  <circle cx="{cx:.2f}" cy="{cy:.2f}" r="{rad_i:.2f}" fill="{p_esc}" stroke="#0f172a" stroke-width="1.2" />')

    if thresholds:
        out.extend(render_thresholds_svg_overlays(thresholds, to_sx, to_sy, ax_x, ax_y, ax_w, ax_h, fam_esc, fscale))

    out.append(f'  <path d="M {ax_x:.1f} {ax_y:.1f} L {ax_x:.1f} {ax_y + ax_h:.1f} L {ax_x + ax_w:.1f} {ax_y + ax_h:.1f}" fill="none" stroke="{ink_hex}" stroke-opacity="0.36" stroke-width="1.2" />')
    return out


def _render_errorbar_tui(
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

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    if label:
        hdr = f" {label}"[:inner_w]
        lines.append(f"{_ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}" if ansi else f"{hdr:<{inner_w}}")

    x0, x1, y0, y1 = compute_errorbar_bounds(cell)
    yl_w = 7
    plot_cw = max(8, inner_w - yl_w - 1)
    plot_ch = max(3, interior_h - len(lines) - 1)
    braille = BrailleCanvas(plot_cw, plot_ch)
    pw_dots, ph_dots = plot_cw * 2, plot_ch * 4

    def to_bx(xv: float) -> int:
        return max(0, min(pw_dots - 1, int(round(((xv - x0) / (x1 - x0)) * (pw_dots - 1)))))

    def to_by(yv: float) -> int:
        return max(0, min(ph_dots - 1, int(round((1.0 - (yv - y0) / (y1 - y0)) * (ph_dots - 1)))))

    for s_idx, sr in enumerate(cell.get("series") or ()):
        s_col = pick_series_color(sr.get("color"), s_idx, primary_accent)
        xs = [float(v) for v in (sr.get("x") or ())]
        ys = [float(v) for v in (sr.get("y") or ())]
        xlos = [float(v) for v in (sr.get("xerr_lo") or ())]
        xhis = [float(v) for v in (sr.get("xerr_hi") or ())]
        ylos = [float(v) for v in (sr.get("yerr_lo") or ())]
        yhis = [float(v) for v in (sr.get("yerr_hi") or ())]
        n = min(len(xs), len(ys))
        if str(sr.get("linestyle", "solid")) != "none":
            for i in range(n - 1):
                braille.draw_line(to_bx(xs[i]), to_by(ys[i]), to_bx(xs[i + 1]), to_by(ys[i + 1]), s_col)
        for i in range(n):
            bx, by = to_bx(xs[i]), to_by(ys[i])
            if i < len(ylos) and (ylos[i] > 0 or yhis[i] > 0):
                braille.draw_line(bx, to_by(ys[i] - ylos[i]), bx, to_by(ys[i] + yhis[i]), s_col)
            if i < len(xlos) and (xlos[i] > 0 or xhis[i] > 0):
                braille.draw_line(to_bx(xs[i] - xlos[i]), by, to_bx(xs[i] + xhis[i]), by, s_col)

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
    "errorbar",
    pillow=_render_errorbar_pillow,
    svg=_render_errorbar_svg,
    tui=_render_errorbar_tui,
)
