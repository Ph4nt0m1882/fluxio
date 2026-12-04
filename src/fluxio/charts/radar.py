"""Level-3 Multi-Series Radar / Spider Chart (`Visual` -> `Polar2D` -> `Radar`).

Features:
- Zero polar-angle boilerplate: pass a `dict`, `(axes, values)`, `(axes, {"Series A": [...], "Series B": [...]})`,
  or chain `.radar(values, label=..., color=..., linestyle=...)` — polygons close automatically around 360°.
- Polygonal spiderweb (`grid_shape='polygon'`) or concentric sonar rings (`grid_shape='circle'`).
- Straight edges (`curve='linear'`) or $C^1$-continuous closed periodic Catmull-Rom spline (`curve='smooth'`).
- Uniform radial scale (`rlim=(rmin, rmax)`, `levels=4`) OR heterogeneous / inverted per-axis scales
  (`ranges={'Latency': (200, 0, ' ms'), 'Uptime': (95, 100, '%'), ...}`).
- Custom `fx.Icon` badges per branch, target `.threshold(...)` rings/profiles, `.get_data()` + `.switch(...)`
  fractional angular slot gliding, `f(t)` / generator streaming, and synchronized Canvas, Pillow, SVG & Braille TUI renderers."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
import html
import math
from typing import Any
import uuid

from PIL import Image as PILImage, ImageDraw

from ..icon import Icon, draw_icon_on_pillow, render_icon_svg_markup
from ..morph import MorphItem, MorphTimeline, resolve_switch_state
from ..theme import MONOSPACE_STACK, resolve_cell_style
from ._common import DynamicSourceBuffer, expand_icon_refs, expand_palette_colors
from .base import register_chart_renderers
from .braille import BrailleCanvas, _ansi_fg
from .families import (
    Polar2D,
    compute_nice_ticks,
    format_number_value,
    format_tick_number,
    pick_series_color,
    sample_field_colormap_hex,
)
from .plot import _truncate_text_pillow

VALID_RADAR_GRID_SHAPES = ("polygon", "circle")
VALID_RADAR_CURVES = ("linear", "smooth")
VALID_RADAR_LINESTYLES = ("solid", "dashed", "dotted")
VALID_RADAR_LEGEND_POS = ("top", "bottom", "right", "none")


def _normalize_grid_shape(raw: str) -> str:
    s = str(raw or "polygon").strip().lower()
    if s in ("polygon", "poly", "spider", "web"):
        return "polygon"
    if s in ("circle", "circular", "polar", "round"):
        return "circle"
    raise ValueError(f"Invalid Radar grid_shape={raw!r}. Expected 'polygon' or 'circle'.")


def _normalize_radar_curve(raw: str) -> str:
    s = str(raw or "linear").strip().lower()
    if s in ("linear", "straight", "polygon"):
        return "linear"
    if s in ("smooth", "spline", "curved", "catmull"):
        return "smooth"
    raise ValueError(f"Invalid Radar curve={raw!r}. Expected 'linear' or 'smooth'.")


def _normalize_radar_linestyle(raw: str) -> str:
    s = str(raw or "solid").strip().lower()
    if s in VALID_RADAR_LINESTYLES:
        return s
    raise ValueError(f"Invalid Radar linestyle={raw!r}. Expected 'solid', 'dashed', or 'dotted'.")


def _normalize_radar_legend(raw: str | bool | None, default_pos: str = "top") -> str:
    if raw is False:
        return "none"
    if raw is True:
        return default_pos if default_pos != "none" else "top"
    if raw is None:
        return default_pos
    s = str(raw).strip().lower()
    if s in ("none", "off", "false", ""):
        return "none"
    if s in VALID_RADAR_LEGEND_POS:
        return s
    raise ValueError(f"Invalid Radar legend={raw!r}. Expected 'top', 'bottom', 'right', or 'none'.")


def _is_num(v: Any) -> bool:
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _parse_radar_inputs(
    axes_or_data: Any,
    values: Any = None,
    *,
    default_label: str = "",
) -> tuple[list[str], list[tuple[str, list[float]]]]:
    """Parse flexible Radar inputs into `(axis_labels, [(series_label, [v0..vN-1]), ...])`."""
    if axes_or_data is None and values is None:
        return ([], [])

    # Case 1: Single dict `{"Auth": 40, "Net": 80, ...}` OR dict of series `{"Legacy": [..], "New": [..]}`
    if values is None and isinstance(axes_or_data, Mapping):
        if not axes_or_data:
            return ([], [])
        first_val = next(iter(axes_or_data.values()))
        if _is_num(first_val):
            ax_labels = [str(k) for k in axes_or_data.keys()]
            vals = [float(v) for v in axes_or_data.values()]
            return (ax_labels, [(default_label, vals)])
        if isinstance(first_val, Mapping):
            # Nested `{series_name: {axis_name: val}}`
            first_map = first_val
            ax_labels = [str(k) for k in first_map.keys()]
            series_out: list[tuple[str, list[float]]] = []
            for s_name, s_map in axes_or_data.items():
                if not isinstance(s_map, Mapping):
                    raise ValueError("Nested Radar mapping must map each series name to an axis->value dict.")
                series_out.append((str(s_name), [float(s_map.get(ax, 0.0)) for ax in ax_labels]))
            return (ax_labels, series_out)
        if isinstance(first_val, Sequence) and not isinstance(first_val, (str, bytes)):
            n_len = len(first_val)
            ax_labels = [f"Axis {i + 1}" for i in range(n_len)]
            series_out = [(str(k), [float(x) for x in seq]) for k, seq in axes_or_data.items()]
            return (ax_labels, series_out)

    # Case 2: Single sequence of numbers `[40, 80, 90, 50]` without explicit axis labels
    if values is None and isinstance(axes_or_data, Sequence) and not isinstance(axes_or_data, (str, bytes)):
        seq_list = list(axes_or_data)
        if not seq_list:
            return ([], [])
        if _is_num(seq_list[0]):
            ax_labels = [f"Axis {i + 1}" for i in range(len(seq_list))]
            return (ax_labels, [(default_label, [float(v) for v in seq_list])])

    # Case 3: `(axes, values_or_mapping_of_series)`
    if isinstance(axes_or_data, Sequence) and not isinstance(axes_or_data, (str, bytes)):
        ax_labels = [str(a) for a in axes_or_data]
        if isinstance(values, Mapping):
            series_out = []
            for s_name, s_seq in values.items():
                if isinstance(s_seq, Mapping):
                    vals = [float(s_seq.get(a, 0.0)) for a in ax_labels]
                else:
                    vals = [float(x) for x in s_seq]
                if len(vals) != len(ax_labels):
                    raise ValueError(
                        f"Radar series '{s_name}' has {len(vals)} values, expected {len(ax_labels)} axes."
                    )
                series_out.append((str(s_name), vals))
            return (ax_labels, series_out)
        if isinstance(values, Sequence) and not isinstance(values, (str, bytes)):
            v_list = list(values)
            if v_list and isinstance(v_list[0], Sequence) and not isinstance(v_list[0], (str, bytes)):
                series_out = []
                for idx, sub in enumerate(v_list):
                    vals = [float(x) for x in sub]
                    if len(vals) != len(ax_labels):
                        raise ValueError(
                            f"Radar series {idx} has {len(vals)} values, expected {len(ax_labels)} axes."
                        )
                    series_out.append((default_label if idx == 0 else f"Series {idx + 1}", vals))
                return (ax_labels, series_out)
            vals = [float(x) for x in v_list]
            if len(vals) != len(ax_labels):
                raise ValueError(
                    f"Radar expected equal-length axes ({len(ax_labels)}) and values ({len(vals)})."
                )
            return (ax_labels, [(default_label, vals)])

    raise ValueError(
        "Unsupported Radar inputs: pass a dict {'Axis': val}, (axes, values), or (axes, {'Series': values})."
    )


def _polar_xy(cx: float, cy: float, r: float, deg: float) -> tuple[float, float]:
    rad = math.radians(deg)
    return (cx + r * math.cos(rad), cy - r * math.sin(rad))


def _slot_to_deg(slot: float, n_axes: int, start_angle: float, clockwise: bool) -> float:
    step = 360.0 / max(1, n_axes)
    return start_angle - slot * step if clockwise else start_angle + slot * step


def _closed_catmull_beziers(
    pts: Sequence[tuple[float, float]],
    tension: float = 0.16,
) -> list[tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]]:
    """Return closed periodic cubic Bezier segments `(b0, cp1, cp2, b1)` for `N >= 3` vertices."""
    n = len(pts)
    if n < 3:
        return []
    segs = []
    for i in range(n):
        a = pts[(i - 1) % n]
        b = pts[i]
        c = pts[(i + 1) % n]
        d = pts[(i + 2) % n]
        cp1 = (b[0] + tension * (c[0] - a[0]), b[1] + tension * (c[1] - a[1]))
        cp2 = (c[0] - tension * (d[0] - b[0]), c[1] - tension * (d[1] - b[1]))
        segs.append((b, cp1, cp2, c))
    return segs


def _sample_closed_smooth_polygon(
    pts: Sequence[tuple[float, float]],
    subdivs: int = 14,
) -> list[tuple[float, float]]:
    if len(pts) < 3:
        return list(pts)
    out: list[tuple[float, float]] = []
    for b0, cp1, cp2, b1 in _closed_catmull_beziers(pts):
        for s in range(subdivs):
            u = s / subdivs
            mu = 1.0 - u
            x = (
                (mu ** 3) * b0[0]
                + 3.0 * (mu ** 2) * u * cp1[0]
                + 3.0 * mu * (u ** 2) * cp2[0]
                + (u ** 3) * b1[0]
            )
            y = (
                (mu ** 3) * b0[1]
                + 3.0 * (mu ** 2) * u * cp1[1]
                + 3.0 * mu * (u ** 2) * cp2[1]
                + (u ** 3) * b1[1]
            )
            out.append((x, y))
    return out


class Radar(Polar2D):
    """Level-3 Multi-Series Radar / Spider Chart (`Visual` -> `Polar2D` -> `Radar`)."""

    kind = "radar"

    def __init__(
        self,
        axes_or_data: Any = None,
        values: Any = None,
        *,
        ranges: Mapping[str, Sequence[Any]] | Sequence[Sequence[Any]] | None = None,
        rlim: tuple[float, float] | Sequence[float] | None = None,
        rmin: float | None = None,
        rmax: float | None = None,
        levels: int = 4,
        grid_shape: str = "polygon",
        curve: str = "linear",
        start_angle: float = 90.0,
        clockwise: bool = True,
        fill: bool = True,
        fill_alpha: float = 0.22,
        linewidth: float = 2.3,
        linestyle: str = "solid",
        marker: str = "circle",
        s: float = 4.6,
        show_values: bool = False,
        show_ticks: bool = True,
        legend: str | bool | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float = 0.94,
        unit: str = "",
        precision: int | None = None,
        label: str = "",
        card_title: str = "",
        description: str = "",
        row_span: int = 1,
        col_span: int = 1,
        **figure_kwargs: Any,
    ) -> None:
        eff_card_title = card_title or ""
        super().__init__(
            start_angle=start_angle,
            clockwise=clockwise,
            label=eff_card_title,
            color=color if isinstance(color, str) else None,
            description=description,
            row_span=row_span,
            col_span=col_span,
            **figure_kwargs,
        )
        self.grid_shape = _normalize_grid_shape(grid_shape)
        self.curve = _normalize_radar_curve(curve)
        self.levels = max(2, min(10, int(levels)))
        self.show_values = bool(show_values)
        self.show_ticks = bool(show_ticks)
        self.unit = str(unit)
        self.precision = int(precision) if precision is not None else None
        self._explicit_legend = legend
        self._ranges_cfg = ranges

        if rlim is not None and len(rlim) >= 2:
            self.rmin: float | None = float(rlim[0])
            self.rmax: float | None = float(rlim[1])
        else:
            self.rmin = float(rmin) if rmin is not None else None
            self.rmax = float(rmax) if rmax is not None else None

        self._icons_reg: dict[str, Icon] = {}
        self._raw_icon_arg = icon
        self._axis_labels: list[str] = []
        self._axis_uids: list[str] = []
        self._series_specs: list[dict[str, Any]] = []
        self._thresholds: list[dict[str, Any]] = []
        self._morph = MorphTimeline()

        self._dyn_buf = DynamicSourceBuffer()
        if callable(axes_or_data):
            self._dyn_buf.bind_callable(axes_or_data)
            self._default_dyn_style = {
                "label": label,
                "color": color,
                "cmap": cmap,
                "fill": bool(fill),
                "fill_alpha": float(fill_alpha),
                "linewidth": float(linewidth),
                "linestyle": _normalize_radar_linestyle(linestyle),
                "marker": str(marker or "circle"),
                "marker_size": float(s),
                "alpha": float(alpha),
            }
        elif isinstance(axes_or_data, Iterator):
            self._dyn_buf.bind_iterator(axes_or_data)
            self._default_dyn_style = {
                "label": label,
                "color": color,
                "cmap": cmap,
                "fill": bool(fill),
                "fill_alpha": float(fill_alpha),
                "linewidth": float(linewidth),
                "linestyle": _normalize_radar_linestyle(linestyle),
                "marker": str(marker or "circle"),
                "marker_size": float(s),
                "alpha": float(alpha),
            }
        else:
            self._default_dyn_style = {}
            if axes_or_data is not None or values is not None:
                self._ingest_static(
                    axes_or_data,
                    values,
                    label=label,
                    color=color,
                    cmap=cmap,
                    fill=fill,
                    fill_alpha=fill_alpha,
                    linewidth=linewidth,
                    linestyle=linestyle,
                    marker=marker,
                    s=s,
                    alpha=alpha,
                )

    @property
    def is_dynamic(self) -> bool:
        return self._dyn_buf.is_active or self._morph.active

    @property
    def morph_duration(self) -> float:
        return self._morph.recommended_duration()

    def _ingest_static(
        self,
        axes_or_data: Any,
        values: Any = None,
        *,
        label: str = "",
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        fill: bool = True,
        fill_alpha: float = 0.22,
        linewidth: float = 2.3,
        linestyle: str = "solid",
        marker: str = "circle",
        s: float = 4.6,
        alpha: float = 0.94,
    ) -> None:
        if self._axis_labels and values is None and not isinstance(axes_or_data, Mapping):
            # Appending a raw sequence `[v0, v1, ...]` onto existing Radar axes!
            ax_labels = list(self._axis_labels)
            parsed_series = [(label or f"Series {len(self._series_specs) + 1}", [float(x) for x in axes_or_data])]
            if len(parsed_series[0][1]) != len(ax_labels):
                raise ValueError(
                    f"Appended Radar series has {len(parsed_series[0][1])} values, expected {len(ax_labels)} axes."
                )
        else:
            ax_labels, parsed_series = _parse_radar_inputs(axes_or_data, values, default_label=label)

        if len(ax_labels) < 3:
            raise ValueError(f"Radar requires at least 3 axes (got {len(ax_labels)}).")

        if not self._axis_labels:
            self._axis_labels = ax_labels
            self._axis_uids = [f"rax_{i}_{uuid.uuid4().hex[:5]}" for i in range(len(ax_labels))]
        elif len(ax_labels) != len(self._axis_labels):
            raise ValueError(
                f"Cannot superpose {len(ax_labels)}-axis Radar series onto existing {len(self._axis_labels)}-axis Radar."
            )

        n_new = len(parsed_series)
        pal_cols = expand_palette_colors(
            color,
            n_new,
            cmap=cmap,
            sample_cmap_fn=sample_field_colormap_hex,
        )
        ls_norm = _normalize_radar_linestyle(linestyle)
        for idx, (s_lbl, s_vals) in enumerate(parsed_series):
            self._series_specs.append(
                {
                    "uid": f"rs_{len(self._series_specs)}_{uuid.uuid4().hex[:5]}",
                    "label": s_lbl,
                    "values": [float(v) for v in s_vals],
                    "color": pal_cols[idx],
                    "fill": bool(fill),
                    "fill_alpha": max(0.0, min(1.0, float(fill_alpha))),
                    "linewidth": max(0.6, float(linewidth)),
                    "linestyle": ls_norm,
                    "marker": str(marker or "circle").strip().lower(),
                    "marker_size": max(0.0, float(s)),
                    "alpha": max(0.05, min(1.0, float(alpha))),
                }
            )

    def radar(
        self,
        axes_or_data: Any,
        values: Any = None,
        *,
        label: str = "",
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        fill: bool = True,
        fill_alpha: float = 0.22,
        linewidth: float = 2.3,
        linestyle: str = "solid",
        marker: str = "circle",
        s: float = 4.6,
        alpha: float = 0.94,
        icon: Any = None,
        ranges: Any = None,
        **extra_kwargs: Any,
    ) -> Radar:
        """Superpose an additional radar profile onto this `Radar` chart."""
        if icon is not None:
            self._raw_icon_arg = icon
        if ranges is not None:
            self._ranges_cfg = ranges
        if "rlim" in extra_kwargs and extra_kwargs["rlim"] is not None:
            rl = extra_kwargs["rlim"]
            self.rmin, self.rmax = float(rl[0]), float(rl[1])
        self._ingest_static(
            axes_or_data,
            values,
            label=label,
            color=color,
            cmap=cmap,
            fill=fill,
            fill_alpha=fill_alpha,
            linewidth=linewidth,
            linestyle=linestyle,
            marker=marker,
            s=s,
            alpha=alpha,
        )
        return self

    def threshold(
        self,
        value_or_map: float | Sequence[float] | Mapping[str, float],
        *,
        label: str = "",
        color: str = "#f59e0b",
        linestyle: str = "dashed",
        linewidth: float = 1.8,
        fill: bool = False,
        fill_alpha: float = 0.10,
        alpha: float = 0.92,
    ) -> Radar:
        """Add a target threshold ring or per-axis policy polygon onto the Radar."""
        self._thresholds.append(
            {
                "raw": value_or_map,
                "label": str(label),
                "color": str(color),
                "linestyle": _normalize_radar_linestyle(linestyle),
                "linewidth": max(0.6, float(linewidth)),
                "fill": bool(fill),
                "fill_alpha": max(0.0, min(1.0, float(fill_alpha))),
                "alpha": max(0.05, min(1.0, float(alpha))),
            }
        )
        return self

    def _resolve_axis_icons(self, ax_labels: Sequence[str]) -> list[str | None]:
        n = len(ax_labels)
        if self._raw_icon_arg is None or n == 0:
            return [None] * n
        if isinstance(self._raw_icon_arg, Mapping):
            out: list[str | None] = []
            for lbl in ax_labels:
                ic = self._raw_icon_arg.get(lbl)
                if isinstance(ic, Icon):
                    self._icons_reg[ic.id] = ic
                    out.append(ic.id)
                else:
                    out.append(None)
            return out
        return expand_icon_refs(self._raw_icon_arg, n, None, self._icons_reg)

    def get_data(self, series: int = 0) -> list[MorphItem]:
        """Extract `MorphItem` axis spokes (naturally sortable by `.value` of `series`)."""
        if self._morph.keyframes:
            return [it.clone() for it in self._morph.keyframes[-1]]
        if not self._axis_labels:
            return []
        s_idx = max(0, min(len(self._series_specs) - 1, int(series))) if self._series_specs else -1
        vals = self._series_specs[s_idx]["values"] if s_idx >= 0 else [0.0] * len(self._axis_labels)
        ic_ids = self._resolve_axis_icons(self._axis_labels)
        return [
            MorphItem(
                uid=self._axis_uids[i],
                label=self._axis_labels[i],
                value=float(vals[i]),
                icon=ic_ids[i],
            )
            for i in range(len(self._axis_labels))
        ]

    def switch(
        self,
        swaps_or_items: Any,
        second_idx: int | None = None,
        *,
        step_duration: float | None = None,
    ) -> Radar:
        """Smoothly glide Radar axes around the 360° dial without teleportation."""
        cur = self.get_data()
        nxt = resolve_switch_state(cur, swaps_or_items, second_idx)
        self._morph.record(cur, nxt, step_duration=step_duration)
        return self

    def _compile_snapshot(
        self,
        ax_labels: list[str],
        ax_uids: list[str],
        ax_slots: list[float],
        series_list: list[dict[str, Any]],
        accent_fallback: str,
    ) -> dict[str, Any]:
        n_ax = len(ax_labels)
        ic_ids = self._resolve_axis_icons(ax_labels)

        # Resolve global or per-axis ranges
        hetero = self._ranges_cfg is not None
        axis_rmins: list[float] = []
        axis_rmaxs: list[float] = []
        axis_units: list[str] = []

        if hetero:
            for idx, lbl in enumerate(ax_labels):
                spec_r: Any = None
                if isinstance(self._ranges_cfg, Mapping):
                    spec_r = self._ranges_cfg.get(lbl)
                elif isinstance(self._ranges_cfg, Sequence) and idx < len(self._ranges_cfg):
                    spec_r = self._ranges_cfg[idx]
                if spec_r is not None and len(spec_r) >= 2:
                    axis_rmins.append(float(spec_r[0]))
                    axis_rmaxs.append(float(spec_r[1]))
                    axis_units.append(str(spec_r[2]) if len(spec_r) >= 3 else self.unit)
                else:
                    vals_i = [float(s["values"][idx]) for s in series_list if idx < len(s["values"])]
                    lo_i = min(0.0, min(vals_i, default=0.0))
                    hi_i = max(vals_i, default=1.0)
                    if abs(hi_i - lo_i) < 1e-9:
                        hi_i = lo_i + 1.0
                    axis_rmins.append(lo_i)
                    axis_rmaxs.append(hi_i)
                    axis_units.append(self.unit)
            g_rmin, g_rmax = 0.0, 1.0
            ring_ticks = [round((k + 1) / self.levels, 4) for k in range(self.levels)]
        else:
            all_vals: list[float] = []
            for s in series_list:
                all_vals.extend(float(v) for v in s["values"])
            for th in self._thresholds:
                raw_t = th["raw"]
                if _is_num(raw_t):
                    all_vals.append(float(raw_t))
                elif isinstance(raw_t, Mapping):
                    all_vals.extend(float(v) for v in raw_t.values() if _is_num(v))
                elif isinstance(raw_t, Sequence) and not isinstance(raw_t, (str, bytes)):
                    all_vals.extend(float(v) for v in raw_t if _is_num(v))

            g_rmin = float(self.rmin) if self.rmin is not None else min(0.0, min(all_vals, default=0.0))
            if self.rmax is not None:
                g_rmax = float(self.rmax)
            else:
                raw_hi = max(all_vals, default=1.0)
                nice = compute_nice_ticks(g_rmin, raw_hi if raw_hi > g_rmin else g_rmin + 1.0, self.levels + 1)
                g_rmax = float(nice[-1]) if nice and nice[-1] > g_rmin else (raw_hi if raw_hi > g_rmin else g_rmin + 1.0)
            if abs(g_rmax - g_rmin) < 1e-9:
                g_rmax = g_rmin + 1.0
            axis_rmins = [g_rmin] * n_ax
            axis_rmaxs = [g_rmax] * n_ax
            axis_units = [self.unit] * n_ax
            ring_ticks = [
                round(g_rmin + (g_rmax - g_rmin) * ((k + 1) / self.levels), 6)
                for k in range(self.levels)
            ]

        def norm_on_axis(val: float, i_ax: int) -> float:
            lo = axis_rmins[i_ax]
            hi = axis_rmaxs[i_ax]
            span = hi - lo
            if abs(span) < 1e-12:
                return 0.0
            return round(max(0.0, min(1.0, (float(val) - lo) / span)), 6)

        axes_out = [
            {
                "uid": ax_uids[i],
                "label": ax_labels[i],
                "slot": round(float(ax_slots[i]), 5),
                "rmin": axis_rmins[i],
                "rmax": axis_rmaxs[i],
                "unit": axis_units[i],
                "icon_id": ic_ids[i],
            }
            for i in range(n_ax)
        ]

        series_out = []
        for s_idx, s in enumerate(series_list):
            col = pick_series_color(s.get("color"), s_idx, accent_fallback)
            vals = [float(v) for v in s["values"]]
            norms = [norm_on_axis(vals[i], i) for i in range(n_ax)]
            series_out.append(
                {
                    "uid": str(s.get("uid") or f"rs_{s_idx}"),
                    "label": str(s.get("label") or (f"Series {s_idx + 1}" if len(series_list) > 1 else "")),
                    "values": vals,
                    "norms": norms,
                    "color": col,
                    "fill": bool(s.get("fill", True)),
                    "fill_alpha": float(s.get("fill_alpha", 0.22)),
                    "linewidth": float(s.get("linewidth", 2.3)),
                    "linestyle": str(s.get("linestyle", "solid")),
                    "marker": str(s.get("marker", "circle")),
                    "marker_size": float(s.get("marker_size", 4.6)),
                    "alpha": float(s.get("alpha", 0.94)),
                }
            )

        thresholds_out = []
        for t_idx, th in enumerate(self._thresholds):
            raw_t = th["raw"]
            if _is_num(raw_t):
                t_vals = [float(raw_t)] * n_ax
            elif isinstance(raw_t, Mapping):
                t_vals = [float(raw_t.get(lbl, axis_rmins[i])) for i, lbl in enumerate(ax_labels)]
            elif isinstance(raw_t, Sequence) and not isinstance(raw_t, (str, bytes)):
                seq_t = list(raw_t)
                t_vals = [float(seq_t[i % len(seq_t)]) for i in range(n_ax)]
            else:
                continue
            thresholds_out.append(
                {
                    "uid": f"rth_{t_idx}",
                    "label": th["label"],
                    "values": t_vals,
                    "norms": [norm_on_axis(t_vals[i], i) for i in range(n_ax)],
                    "color": th["color"],
                    "linestyle": th["linestyle"],
                    "linewidth": th["linewidth"],
                    "fill": th["fill"],
                    "fill_alpha": th["fill_alpha"],
                    "alpha": th["alpha"],
                }
            )

        return {
            "axes": axes_out,
            "series": series_out,
            "thresholds": thresholds_out,
            "rmin": g_rmin,
            "rmax": g_rmax,
            "ring_ticks": ring_ticks,
            "heterogeneous_ranges": hetero,
        }

    def _evaluate_snapshot_at(
        self,
        t: float,
        step_index: int | None,
        accent_fallback: str,
        *,
        animated: bool = False,
        total_budget: float | None = None,
    ) -> dict[str, Any]:
        if self._dyn_buf.is_active:
            raw_dyn = self._dyn_buf.evaluate(t, step_index)
            st = self._default_dyn_style
            ax_labels, parsed = _parse_radar_inputs(raw_dyn, None, default_label=str(st.get("label") or ""))
            if len(ax_labels) < 3:
                ax_labels = ["A", "B", "C"]
                parsed = [("", [0.0, 0.0, 0.0])]
            pal = expand_palette_colors(
                st.get("color"),
                len(parsed),
                cmap=st.get("cmap"),
                sample_cmap_fn=sample_field_colormap_hex,
            )
            s_list = [
                {
                    "uid": f"rs_{idx}",
                    "label": s_lbl,
                    "values": s_vals,
                    "color": pal[idx],
                    "fill": st.get("fill", True),
                    "fill_alpha": st.get("fill_alpha", 0.22),
                    "linewidth": st.get("linewidth", 2.3),
                    "linestyle": st.get("linestyle", "solid"),
                    "marker": st.get("marker", "circle"),
                    "marker_size": st.get("marker_size", 4.6),
                    "alpha": st.get("alpha", 0.94),
                }
                for idx, (s_lbl, s_vals) in enumerate(parsed)
            ]
            uids = [f"rax_{i}" for i in range(len(ax_labels))]
            slots = [float(i) for i in range(len(ax_labels))]
            return self._compile_snapshot(ax_labels, uids, slots, s_list, accent_fallback)

        ax_labels = list(self._axis_labels)
        ax_uids = list(self._axis_uids)
        if not ax_labels:
            ax_labels = ["A", "B", "C"]
            ax_uids = ["rax_0", "rax_1", "rax_2"]
            s_list = [{"uid": "rs_0", "label": "", "values": [0.0, 0.0, 0.0]}]
            return self._compile_snapshot(ax_labels, ax_uids, [0.0, 1.0, 2.0], s_list, accent_fallback)

        if self._morph.active:
            if animated or float(t) > 0.0:
                m_items, m_slots = self._morph.interpolate_at(t, total_budget=total_budget)
            else:
                last_kf = self._morph.keyframes[-1]
                m_items = [it.clone() for it in last_kf]
                m_slots = [float(i) for i in range(len(last_kf))]
            slot_by_uid = {it.uid: m_slots[idx] for idx, it in enumerate(m_items)}
            slots = [float(slot_by_uid.get(uid, float(i))) for i, uid in enumerate(ax_uids)]
        else:
            slots = [float(i) for i in range(len(ax_labels))]

        return self._compile_snapshot(ax_labels, ax_uids, slots, self._series_specs, accent_fallback)

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        snap = self._evaluate_snapshot_at(t, step_index, self.color or "#38bdf8", animated=True)
        return {
            "id": self.id,
            "radar_axes": snap["axes"],
            "radar_series": snap["series"],
            "ring_ticks": snap["ring_ticks"],
        }

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any],
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        res = resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
        accent_fb = str(self.color or res.get("accent") or "#38bdf8")

        snap = self._evaluate_snapshot_at(
            t,
            step_index,
            accent_fb,
            animated=False,
            total_budget=bake_duration,
        )
        has_multi_or_th = len(snap["series"]) > 1 or any(
            bool(th["label"]) for th in snap["thresholds"]
        )
        default_leg = "top" if has_multi_or_th else "none"
        eff_legend = _normalize_radar_legend(self._explicit_legend, default_leg)

        frames: list[dict[str, Any]] | None = None
        if self.is_dynamic and bake_duration is not None and bake_duration > 0:
            n_frames = max(2, min(240, int(round(bake_duration * max(1, fps)))))
            frames = []
            for fi in range(n_frames):
                ft = fi / max(1, fps)
                f_snap = self._evaluate_snapshot_at(
                    ft,
                    fi,
                    accent_fb,
                    animated=True,
                    total_budget=bake_duration,
                )
                frames.append(
                    {
                        "axes": f_snap["axes"],
                        "series": f_snap["series"],
                        "ring_ticks": f_snap["ring_ticks"],
                    }
                )

        icons_dict = {ic_id: ic.to_dict() for ic_id, ic in self._icons_reg.items()}
        base = self.to_polar2d_base_dict(
            theme_dict=theme_dict,
            icons=icons_dict,
            resolved_style=res,
        )
        base.update(
            {
                "grid_shape": self.grid_shape,
                "curve": self.curve,
                "levels": self.levels,
                "show_values": self.show_values,
                "show_ticks": self.show_ticks,
                "legend": eff_legend,
                "unit": self.unit,
                "precision": self.precision,
                "rmin": snap["rmin"],
                "rmax": snap["rmax"],
                "ring_ticks": snap["ring_ticks"],
                "heterogeneous_ranges": snap["heterogeneous_ranges"],
                "axes": snap["axes"],
                "series": snap["series"],
                "thresholds": snap["thresholds"],
                "frames": frames,
            }
        )
        return base


def radar(
    axes_or_data: Any = None,
    values: Any = None,
    *,
    ranges: Mapping[str, Sequence[Any]] | Sequence[Sequence[Any]] | None = None,
    rlim: tuple[float, float] | Sequence[float] | None = None,
    rmin: float | None = None,
    rmax: float | None = None,
    levels: int = 4,
    grid_shape: str = "polygon",
    curve: str = "linear",
    start_angle: float = 90.0,
    clockwise: bool = True,
    fill: bool = True,
    fill_alpha: float = 0.22,
    linewidth: float = 2.3,
    linestyle: str = "solid",
    marker: str = "circle",
    s: float = 4.6,
    show_values: bool = False,
    show_ticks: bool = True,
    legend: str | bool | None = None,
    color: str | Sequence[str] | None = None,
    cmap: str | None = None,
    icon: Any = None,
    alpha: float = 0.94,
    unit: str = "",
    precision: int | None = None,
    label: str = "",
    card_title: str = "",
    description: str = "",
    **figure_kwargs: Any,
) -> Radar:
    """Create a standalone multi-series `Radar` / spider chart."""
    return Radar(
        axes_or_data,
        values,
        ranges=ranges,
        rlim=rlim,
        rmin=rmin,
        rmax=rmax,
        levels=levels,
        grid_shape=grid_shape,
        curve=curve,
        start_angle=start_angle,
        clockwise=clockwise,
        fill=fill,
        fill_alpha=fill_alpha,
        linewidth=linewidth,
        linestyle=linestyle,
        marker=marker,
        s=s,
        show_values=show_values,
        show_ticks=show_ticks,
        legend=legend,
        color=color,
        cmap=cmap,
        icon=icon,
        alpha=alpha,
        unit=unit,
        precision=precision,
        label=label,
        card_title=card_title,
        description=description,
        **figure_kwargs,
    )


# ---------------------------------------------------------------------------
# Synchronized Headless Pillow, Vector SVG & Braille Terminal Renderers
# ---------------------------------------------------------------------------


def _draw_dashed_polyline_pillow(
    draw: ImageDraw.ImageDraw,
    pts: Sequence[tuple[float, float]],
    fill: tuple[int, int, int, int],
    width: int,
    linestyle: str,
    s: float,
    closed: bool = True,
) -> None:
    if len(pts) < 2:
        return
    seq = [*pts, pts[0]] if closed else list(pts)
    if linestyle == "solid":
        draw.line(seq, fill=fill, width=width, joint="curve")
        return
    dash = (6.5 * s, 4.5 * s) if linestyle == "dashed" else (2.2 * s, 3.8 * s)
    on_len, off_len = dash
    cycle = on_len + off_len
    dist = 0.0
    for i in range(len(seq) - 1):
        x0, y0 = seq[i]
        x1, y1 = seq[i + 1]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if seg_len < 1e-6:
            continue
        ux, uy = (x1 - x0) / seg_len, (y1 - y0) / seg_len
        pos = 0.0
        while pos < seg_len - 1e-5:
            phase = (dist + pos) % cycle
            if phase < on_len - 1e-5:
                step = max(0.25, min(seg_len - pos, on_len - phase))
                draw.line(
                    [(x0 + ux * pos, y0 + uy * pos), (x0 + ux * (pos + step), y0 + uy * (pos + step))],
                    fill=fill,
                    width=width,
                )
                pos += step
            else:
                pos += max(0.25, min(seg_len - pos, cycle - phase))
        dist += seg_len


def _render_radar_pillow(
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
    icons_map = cell.get("icons") or {}
    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fs = fscale * card_ui

    label = str(cell.get("label", "")).strip()
    axes = cell.get("axes") or []
    series_list = cell.get("series") or []
    thresholds = cell.get("thresholds") or []
    n_ax = len(axes)
    if n_ax < 3:
        return

    start_angle = float(cell.get("start_angle", 90.0))
    clockwise = bool(cell.get("clockwise", True))
    grid_shape = str(cell.get("grid_shape", "polygon"))
    curve_mode = str(cell.get("curve", "linear"))
    levels = max(2, int(cell.get("levels", 4)))
    show_values = bool(cell.get("show_values", False))
    show_ticks = bool(cell.get("show_ticks", True))
    hetero = bool(cell.get("heterogeneous_ranges", False))
    eff_leg = str(cell.get("legend", "none"))
    prec = cell.get("precision")
    unit_global = str(cell.get("unit", ""))

    ink_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    ink_op = float(cs["muted_opacity"]) if is_rev else 0.85
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    txt_op = float(cs["text_opacity"])

    f_hdr = load_font(int(round(14.0 * fs * s)), bold=True, mono=is_mono)
    f_lbl = load_font(int(round(11.0 * fs * s)), bold=True, mono=is_mono)
    f_tick = load_font(int(round(9.5 * fs * s)), bold=False, mono=is_mono)
    f_leg = load_font(int(round(10.5 * fs * s)), bold=True, mono=is_mono)

    pad_x = 18.0 * s
    if label:
        fit_hdr = _truncate_text_pillow(tdraw, label, f_hdr, cw - pad_x * 2.0)
        tdraw.text((pad_x, 12.0 * fs * s), fit_hdr, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    # Legend items (series + labeled thresholds)
    leg_items: list[tuple[str, str, bool]] = []
    if eff_leg != "none":
        for sr in series_list:
            if sr.get("label"):
                leg_items.append((str(sr["label"]), str(sr["color"]), False))
        for th in thresholds:
            if th.get("label"):
                leg_items.append((str(th["label"]), str(th["color"]), True))

    top_y = (34.0 if label else 12.0) * fs * s
    bot_y = ch - 12.0 * s
    left_x = pad_x
    right_x = cw - pad_x

    if leg_items and eff_leg in ("top", "bottom"):
        leg_h = 22.0 * fs * s
        ly = top_y + leg_h * 0.5 if eff_leg == "top" else bot_y - leg_h * 0.5
        if eff_leg == "top":
            top_y += leg_h
        else:
            bot_y -= leg_h
        total_lw = sum(tdraw.textlength(t_lbl, font=f_leg) + 24.0 * s for t_lbl, _, _ in leg_items)
        lx_cur = max(left_x, (cw - total_lw) * 0.5)
        for t_lbl, t_col, is_dash in leg_items:
            if is_dash:
                tdraw.line([(lx_cur, ly), (lx_cur + 12.0 * s, ly)], fill=rgba(t_col, 0.95), width=max(2, round(1.8 * s)))
            else:
                r_dot = 4.5 * s
                tdraw.ellipse([lx_cur, ly - r_dot, lx_cur + r_dot * 2, ly + r_dot], fill=rgba(t_col, 0.95))
            tx_l = lx_cur + (15.0 if is_dash else 13.0) * s
            tdraw.text((tx_l, ly), t_lbl, fill=rgba(txt_hex, 0.92), font=f_leg, anchor="lm")
            lx_cur = tx_l + tdraw.textlength(t_lbl, font=f_leg) + 14.0 * s
    elif leg_items and eff_leg == "right":
        max_leg_w = max(tdraw.textlength(t_lbl, font=f_leg) for t_lbl, _, _ in leg_items) + 34.0 * s
        right_x -= min(cw * 0.34, max_leg_w)
        ly0 = (top_y + bot_y) * 0.5 - (len(leg_items) * 19.0 * fs * s) * 0.5
        for idx_l, (t_lbl, t_col, _) in enumerate(leg_items):
            ly = ly0 + (idx_l + 0.5) * 19.0 * fs * s
            r_dot = 4.5 * s
            tdraw.ellipse([right_x + 8.0 * s, ly - r_dot, right_x + 8.0 * s + r_dot * 2, ly + r_dot], fill=rgba(t_col, 0.95))
            tdraw.text((right_x + 21.0 * s, ly), t_lbl, fill=rgba(txt_hex, 0.92), font=f_leg, anchor="lm")

    # Compute safe outer radius reserving exact horizontal & vertical space for spoke labels + icons
    has_any_icon = any(bool(ax.get("icon_id")) for ax in axes)
    ic_pad = 24.0 * fs * s if has_any_icon else 0.0
    max_side_lbl = max((tdraw.textlength(str(ax["label"]), font=f_lbl) for ax in axes), default=36.0 * s)
    side_margin = min((right_x - left_x) * 0.30, max_side_lbl + ic_pad + 18.0 * s)
    vert_margin = (26.0 * fs * s) + (12.0 * fs * s if has_any_icon else 0.0)

    cx = (left_x + right_x) * 0.5
    cy = (top_y + bot_y) * 0.5
    r_out = max(24.0 * s, min((right_x - left_x) * 0.5 - side_margin, (bot_y - top_y) * 0.5 - vert_margin))

    # Order axes around the circle by current `slot` so polygon edges follow current angular order!
    ordered_indices = sorted(range(n_ax), key=lambda idx: float(axes[idx].get("slot", idx)))
    degs_by_idx = [
        _slot_to_deg(float(axes[idx].get("slot", idx)), n_ax, start_angle, clockwise)
        for idx in range(n_ax)
    ]

    radar_layer = PILImage.new("RGBA", (cw, ch), (0, 0, 0, 0))
    rdraw = ImageDraw.Draw(radar_layer)

    # 1. Alternating spiderweb rings + spokes
    for lv in range(levels, 0, -1):
        frac = lv / levels
        rl = r_out * frac
        band_fill = rgba("#090d16" if not is_rev else txt_hex, (0.22 if lv % 2 == 0 else 0.10) if not is_rev else (0.09 if lv % 2 == 0 else 0.04))
        ring_stroke = rgba(ink_hex, 0.34 if lv == levels else 0.20)
        if grid_shape == "circle":
            rdraw.ellipse([cx - rl, cy - rl, cx + rl, cy + rl], fill=band_fill, outline=ring_stroke, width=max(1, round((1.3 if lv == levels else 1.0) * s)))
        else:
            ring_pts = [_polar_xy(cx, cy, rl, degs_by_idx[i]) for i in ordered_indices]
            rdraw.polygon(ring_pts, fill=band_fill, outline=ring_stroke, width=max(1, round((1.3 if lv == levels else 1.0) * s)))

    for i in range(n_ax):
        tip = _polar_xy(cx, cy, r_out, degs_by_idx[i])
        rdraw.line([(cx, cy), tip], fill=rgba(ink_hex, 0.24), width=max(1, round(1.0 * s)))

    # 2. Target thresholds (behind or dashed over)
    for th in thresholds:
        t_col = str(th["color"])
        t_norms = th["norms"]
        raw_pts = [_polar_xy(cx, cy, r_out * float(t_norms[i]), degs_by_idx[i]) for i in ordered_indices]
        draw_pts = _sample_closed_smooth_polygon(raw_pts) if curve_mode == "smooth" else raw_pts
        if th.get("fill"):
            fill_layer = PILImage.new("RGBA", (cw, ch), (0, 0, 0, 0))
            ImageDraw.Draw(fill_layer).polygon(draw_pts, fill=rgba(t_col, float(th.get("fill_alpha", 0.10))))
            radar_layer.alpha_composite(fill_layer)
            rdraw = ImageDraw.Draw(radar_layer)
        _draw_dashed_polyline_pillow(
            rdraw,
            draw_pts,
            rgba(t_col, float(th.get("alpha", 0.9))),
            max(1, round(float(th.get("linewidth", 1.8)) * s)),
            str(th.get("linestyle", "dashed")),
            s,
        )

    # 3. Data series polygons (translucent fill + crisp stroke + vertex markers)
    for sr in series_list:
        s_col = str(sr["color"])
        s_alpha = float(sr.get("alpha", 0.94))
        norms = sr["norms"]
        vals = sr["values"]
        raw_pts = [_polar_xy(cx, cy, r_out * float(norms[i]), degs_by_idx[i]) for i in ordered_indices]
        poly_pts = _sample_closed_smooth_polygon(raw_pts) if curve_mode == "smooth" else raw_pts

        if sr.get("fill", True) and float(sr.get("fill_alpha", 0.22)) > 0.005:
            poly_layer = PILImage.new("RGBA", (cw, ch), (0, 0, 0, 0))
            ImageDraw.Draw(poly_layer).polygon(poly_pts, fill=rgba(s_col, float(sr.get("fill_alpha", 0.22))))
            radar_layer.alpha_composite(poly_layer)
            rdraw = ImageDraw.Draw(radar_layer)

        _draw_dashed_polyline_pillow(
            rdraw,
            poly_pts,
            rgba(s_col, s_alpha),
            max(2, round(float(sr.get("linewidth", 2.3)) * s)),
            str(sr.get("linestyle", "solid")),
            s,
        )

        m_kind = str(sr.get("marker", "circle"))
        m_r = float(sr.get("marker_size", 4.6)) * s * 0.85
        if m_kind != "none" and m_r >= 1.2:
            for i in ordered_indices:
                vx, vy = _polar_xy(cx, cy, r_out * float(norms[i]), degs_by_idx[i])
                if m_kind == "diamond":
                    d_r = m_r * 1.2
                    rdraw.polygon(
                        [(vx, vy - d_r), (vx + d_r, vy), (vx, vy + d_r), (vx - d_r, vy)],
                        fill=rgba("#0f172a", 0.95),
                        outline=rgba(s_col, 1.0),
                        width=max(1, round(1.8 * s)),
                    )
                else:
                    rdraw.ellipse(
                        [vx - m_r, vy - m_r, vx + m_r, vy + m_r],
                        fill=rgba("#0f172a", 0.95),
                        outline=rgba(s_col, 1.0),
                        width=max(1, round(1.8 * s)),
                    )

        if show_values and len(series_list) <= 2:
            for i in ordered_indices:
                vx, vy = _polar_xy(cx, cy, r_out * float(norms[i]) + 11.0 * s, degs_by_idx[i])
                ax_u = str(axes[i].get("unit") or unit_global)
                v_str = f"{format_number_value(float(vals[i]), prec, '')}{ax_u}"
                rdraw.text((vx, vy), v_str, fill=rgba(txt_hex, 0.92), font=f_tick, anchor="mm")

    # 4. Radial ring tick labels along the first spoke (when uniform scale)
    if show_ticks and not hetero:
        ring_ticks = cell.get("ring_ticks") or []
        top_deg = degs_by_idx[ordered_indices[0]]
        for k_lv, rt_val in enumerate(ring_ticks):
            rl = r_out * ((k_lv + 1) / levels)
            tx, ty = _polar_xy(cx, cy, rl, top_deg)
            t_str = f"{format_tick_number(float(rt_val))}{unit_global}"
            rdraw.text((tx + 5.0 * s, ty), t_str, fill=rgba(ink_hex, ink_op * 0.85), font=f_tick, anchor="lm")

    # 5. Spoke Axis Labels + Optional `fx.Icon` Badges (base radius ~8.0 * fs * s -> crisp ~23px badge!)
    for i in range(n_ax):
        ax = axes[i]
        deg = degs_by_idx[i]
        rad = math.radians(deg)
        cos_a, sin_a = math.cos(rad), math.sin(rad)
        ax_lbl = str(ax["label"])
        ic_id = ax.get("icon_id")
        has_ic = bool(ic_id and str(ic_id) in icons_map)
        ic_spec = icons_map.get(str(ic_id)) if has_ic else None
        ic_col = (
            str(ic_spec["force_color"])
            if ic_spec and isinstance(ic_spec.get("force_color"), str) and ic_spec["force_color"].startswith("#")
            else str(cs["accent"])
        )
        ic_base_r = 7.8 * fs * s

        lbl_dist = r_out + (14.0 * fs * s)
        lx, ly = _polar_xy(cx, cy, lbl_dist, deg)

        if cos_a > 0.22:
            if has_ic and ic_spec:
                ix_c = lx + ic_base_r * 1.35
                draw_icon_on_pillow(radar_layer, ic_spec, ix_c, ly, ic_base_r, ic_col)
                rdraw = ImageDraw.Draw(radar_layer)
                lx = ix_c + ic_base_r * 1.65
            fit_a = _truncate_text_pillow(rdraw, ax_lbl, f_lbl, max(28.0 * s, right_x - lx))
            rdraw.text((lx, ly), fit_a, fill=rgba(txt_hex, 0.96), font=f_lbl, anchor="lm")
        elif cos_a < -0.22:
            if has_ic and ic_spec:
                ix_c = lx - ic_base_r * 1.35
                draw_icon_on_pillow(radar_layer, ic_spec, ix_c, ly, ic_base_r, ic_col)
                rdraw = ImageDraw.Draw(radar_layer)
                lx = ix_c - ic_base_r * 1.65
            fit_a = _truncate_text_pillow(rdraw, ax_lbl, f_lbl, max(28.0 * s, lx - left_x))
            rdraw.text((lx, ly), fit_a, fill=rgba(txt_hex, 0.96), font=f_lbl, anchor="rm")
        else:
            is_top = sin_a >= 0.0
            anc = "mb" if is_top else "mt"
            if has_ic and ic_spec:
                tw_a = rdraw.textlength(ax_lbl, font=f_lbl)
                tot_w = ic_base_r * 2.8 + 5.0 * s + tw_a
                ix_c = lx - tot_w * 0.5 + ic_base_r * 1.4
                iy_c = ly - 7.0 * fs * s if is_top else ly + 7.0 * fs * s
                draw_icon_on_pillow(radar_layer, ic_spec, ix_c, iy_c, ic_base_r, ic_col)
                rdraw = ImageDraw.Draw(radar_layer)
                rdraw.text((ix_c + ic_base_r * 1.55, iy_c), ax_lbl, fill=rgba(txt_hex, 0.96), font=f_lbl, anchor="lm")
            else:
                rdraw.text((lx, ly), ax_lbl, fill=rgba(txt_hex, 0.96), font=f_lbl, anchor=anc)

    tdraw._image.alpha_composite(radar_layer)  # type: ignore[attr-defined]


def _svg_closed_path(pts: Sequence[tuple[float, float]], curve_mode: str) -> str:
    if not pts:
        return ""
    if curve_mode == "smooth" and len(pts) >= 3:
        segs = _closed_catmull_beziers(pts)
        cmds = [f"M {pts[0][0]:.2f} {pts[0][1]:.2f}"]
        for _, cp1, cp2, b1 in segs:
            cmds.append(
                f"C {cp1[0]:.2f} {cp1[1]:.2f}, {cp2[0]:.2f} {cp2[1]:.2f}, {b1[0]:.2f} {b1[1]:.2f}"
            )
        cmds.append("Z")
        return " ".join(cmds)
    cmds = [f"M {pts[0][0]:.2f} {pts[0][1]:.2f}"]
    for p in pts[1:]:
        cmds.append(f"L {p[0]:.2f} {p[1]:.2f}")
    cmds.append("Z")
    return " ".join(cmds)


def _render_radar_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    axes = cell.get("axes") or []
    series_list = cell.get("series") or []
    thresholds = cell.get("thresholds") or []
    icons_map = cell.get("icons") or {}
    n_ax = len(axes)
    if n_ax < 3:
        return []

    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    font_fam = MONOSPACE_STACK if is_mono else "Inter, system-ui, sans-serif"
    fs = float(cs.get("font_scale", 1.0))
    ink_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])

    label = str(cell.get("label", "")).strip()
    start_angle = float(cell.get("start_angle", 90.0))
    clockwise = bool(cell.get("clockwise", True))
    grid_shape = str(cell.get("grid_shape", "polygon"))
    curve_mode = str(cell.get("curve", "linear"))
    levels = max(2, int(cell.get("levels", 4)))
    eff_leg = str(cell.get("legend", "none"))

    out: list[str] = []
    if label:
        out.append(
            f'  <text x="{rx + 18:.1f}" y="{ry + 24 * fs:.1f}" fill="{txt_hex}" '
            f'font-family="{font_fam}" font-size="{14 * fs:.1f}" font-weight="700">{html.escape(label)}</text>'
        )

    top_y = ry + (36.0 if label else 14.0) * fs
    bot_y = ry + rh - 14.0
    if eff_leg == "top":
        top_y += 20.0 * fs
    elif eff_leg == "bottom":
        bot_y -= 20.0 * fs
    cx = rx + rw * 0.5
    cy = (top_y + bot_y) * 0.5
    r_out = max(24.0, min(rw * 0.34, (bot_y - top_y) * 0.38))

    ordered_indices = sorted(range(n_ax), key=lambda idx: float(axes[idx].get("slot", idx)))
    degs_by_idx = [
        _slot_to_deg(float(axes[idx].get("slot", idx)), n_ax, start_angle, clockwise)
        for idx in range(n_ax)
    ]

    for lv in range(levels, 0, -1):
        rl = r_out * (lv / levels)
        if grid_shape == "circle":
            out.append(
                f'  <circle cx="{cx:.2f}" cy="{cy:.2f}" r="{rl:.2f}" '
                f'fill="#090d16" fill-opacity="0.12" stroke="{ink_hex}" stroke-opacity="0.28" stroke-width="1" />'
            )
        else:
            rpts = [_polar_xy(cx, cy, rl, degs_by_idx[i]) for i in ordered_indices]
            pts_str = " ".join(f"{p[0]:.2f},{p[1]:.2f}" for p in rpts)
            out.append(
                f'  <polygon points="{pts_str}" fill="#090d16" fill-opacity="0.12" '
                f'stroke="{ink_hex}" stroke-opacity="0.28" stroke-width="1" />'
            )

    for i in range(n_ax):
        tip = _polar_xy(cx, cy, r_out, degs_by_idx[i])
        out.append(
            f'  <line x1="{cx:.2f}" y1="{cy:.2f}" x2="{tip[0]:.2f}" y2="{tip[1]:.2f}" '
            f'stroke="{ink_hex}" stroke-opacity="0.25" stroke-width="1" />'
        )

    dash_svg = {"solid": "", "dashed": ' stroke-dasharray="6 4"', "dotted": ' stroke-dasharray="2 3.5"'}

    for th in thresholds:
        t_col = str(th["color"])
        t_pts = [_polar_xy(cx, cy, r_out * float(th["norms"][i]), degs_by_idx[i]) for i in ordered_indices]
        d_str = _svg_closed_path(t_pts, curve_mode)
        da = dash_svg.get(str(th.get("linestyle", "dashed")), ' stroke-dasharray="6 4"')
        fill_attr = f'fill="{t_col}" fill-opacity="{float(th.get("fill_alpha", 0.1)):.2f}"' if th.get("fill") else 'fill="none"'
        out.append(
            f'  <path d="{d_str}" {fill_attr} stroke="{t_col}" stroke-width="{float(th.get("linewidth", 1.8)):.1f}"{da} />'
        )

    for sr in series_list:
        s_col = str(sr["color"])
        norms = sr["norms"]
        s_pts = [_polar_xy(cx, cy, r_out * float(norms[i]), degs_by_idx[i]) for i in ordered_indices]
        d_str = _svg_closed_path(s_pts, curve_mode)
        da = dash_svg.get(str(sr.get("linestyle", "solid")), "")
        fill_attr = (
            f'fill="{s_col}" fill-opacity="{float(sr.get("fill_alpha", 0.22)):.2f}"'
            if sr.get("fill", True)
            else 'fill="none"'
        )
        out.append(
            f'  <path d="{d_str}" {fill_attr} stroke="{s_col}" stroke-opacity="{float(sr.get("alpha", 0.94)):.2f}" '
            f'stroke-width="{float(sr.get("linewidth", 2.3)):.1f}"{da} />'
        )
        for p in s_pts:
            out.append(
                f'  <circle cx="{p[0]:.2f}" cy="{p[1]:.2f}" r="3.6" fill="#0f172a" stroke="{s_col}" stroke-width="1.8" />'
            )

    for i in range(n_ax):
        ax = axes[i]
        deg = degs_by_idx[i]
        cos_a = math.cos(math.radians(deg))
        lx, ly = _polar_xy(cx, cy, r_out + 15.0 * fs, deg)
        anc = "start" if cos_a > 0.22 else ("end" if cos_a < -0.22 else "middle")
        ic_id = ax.get("icon_id")
        if ic_id and str(ic_id) in icons_map:
            out.append(render_icon_svg_markup(icons_map[str(ic_id)], lx, ly, 7.8 * fs, str(cs["accent"])))
            lx += 16.0 * fs if cos_a >= 0 else -16.0 * fs
        out.append(
            f'  <text x="{lx:.2f}" y="{ly + 4 * fs:.2f}" text-anchor="{anc}" fill="{txt_hex}" '
            f'font-family="{font_fam}" font-size="{11 * fs:.1f}" font-weight="700">{html.escape(str(ax["label"]))}</text>'
        )

    return out


def _render_radar_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(colors.get("reset"))
    rst = colors.get("reset", "")
    axes = cell.get("axes") or []
    series_list = cell.get("series") or []
    n_ax = len(axes)
    if n_ax < 3:
        return ["(empty radar)"][:inner_h]

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    if label:
        lines.append(_ansi_fg(str(cell.get("color") or "#38bdf8"), ansi, bold=True) + label[:inner_w] + rst)

    # Legend summary line
    if series_list:
        leg_parts = []
        for sr in series_list[:4]:
            s_lbl = str(sr.get("label") or "Profile")
            leg_parts.append(_ansi_fg(str(sr["color"]), ansi, bold=True) + f"◆ {s_lbl}" + rst)
        lines.append("  ".join(leg_parts))

    avail_h = max(4, inner_h - len(lines))
    char_w = max(12, min(inner_w, avail_h * 2 + 8))
    bc = BrailleCanvas(char_w, avail_h)
    pw = char_w * 2
    ph = avail_h * 4
    cx, cy = pw * 0.5, ph * 0.5
    r_px = max(4.0, min(pw, ph) * 0.44)

    start_angle = float(cell.get("start_angle", 90.0))
    clockwise = bool(cell.get("clockwise", True))
    ordered_indices = sorted(range(n_ax), key=lambda idx: float(axes[idx].get("slot", idx)))
    degs = [_slot_to_deg(float(axes[i].get("slot", i)), n_ax, start_angle, clockwise) for i in range(n_ax)]

    # Outer web polygon + spokes
    outer_pts = [_polar_xy(cx, cy, r_px, degs[i]) for i in ordered_indices]
    for k in range(len(outer_pts)):
        p0 = outer_pts[k]
        p1 = outer_pts[(k + 1) % len(outer_pts)]
        bc.draw_line(round(p0[0]), round(p0[1]), round(p1[0]), round(p1[1]), "#475569")
        bc.draw_line(round(cx), round(cy), round(p0[0]), round(p0[1]), "#334155")

    for sr in series_list:
        s_col = str(sr["color"])
        s_pts = [_polar_xy(cx, cy, r_px * float(sr["norms"][i]), degs[i]) for i in ordered_indices]
        for k in range(len(s_pts)):
            p0 = s_pts[k]
            p1 = s_pts[(k + 1) % len(s_pts)]
            bc.draw_line(round(p0[0]), round(p0[1]), round(p1[0]), round(p1[1]), s_col)

    pad = " " * max(0, (inner_w - char_w) // 2)
    for row_str in bc.render_rows(ansi=ansi, restore_seq=rst):
        lines.append(pad + row_str)
    while len(lines) < inner_h:
        lines.append("")
    return lines[:inner_h]


register_chart_renderers(
    "radar",
    pillow=_render_radar_pillow,
    svg=_render_radar_svg,
    tui=_render_radar_tui,
)
