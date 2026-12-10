"""Level-3 Continuous Polar Coordinates Chart (`Visual` -> `Polar2D` -> `Polar`).

Supports continuous `(theta, r)` polar plotting and multi-layer superposition:
- `mode="line"` (or `.plot()`): polar curves, spirals, antenna lobes, and translucent area envelopes.
- `mode="bar"` (or `.bar()`): trapezoidal / circular-sector bars (simple or stacked wind roses / Nightingale charts).
- `mode="scatter"` (or `.scatter()`): polar scatter clouds with variable marker size `s` and colormap `c`.
- `.threshold(r=...)`: circular radial tolerance rings with pill labels.

Works standalone (`fx.polar(...)`), via `fig.polar(...)` / `fig[r, c].polar(...)`, and via
Matplotlib-style `projection="polar"` on `fig.plot`, `fig.scatter`, and `fig.bar`.
"""

from __future__ import annotations

import html
import math
from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from PIL import Image, ImageDraw

from ..theme import MONOSPACE_STACK, resolve_cell_style, resolve_theme
from ._common import DynamicSourceBuffer, expand_palette_colors
from ._signal import to_float_signal
from .base import register_chart_renderers
from .braille import BrailleCanvas, _ansi_fg
from .families import (
    Polar2D,
    compute_axis_ticks,
    format_tick_number,
    normalize_legend_pos,
    pick_series_color,
    sample_field_colormap_hex,
)
from .plot import VALID_LINESTYLES, _draw_dashed_polyline_pillow

_VALID_POLAR_MODES = ("line", "bar", "scatter")
_VALID_THETA_UNITS = ("rad", "deg")
_THETA_ZERO_TO_DEG: dict[str, float] = {
    "e": 0.0,
    "n": 90.0,
    "w": 180.0,
    "s": 270.0,
}
_COMPASS_LABELS = ("N", "NE", "E", "SE", "S", "SW", "W", "NW")


def _to_deg_list(theta_raw: Any, theta_unit: str) -> list[float]:
    vals = to_float_signal(theta_raw, "theta")
    if theta_unit == "deg":
        return vals
    return [math.degrees(v) for v in vals]


def _normalize_size_list(s_raw: Any, n: int, default_r: float = 4.5) -> list[float]:
    if s_raw is None:
        return [default_r] * n
    if isinstance(s_raw, (int, float)):
        v = float(s_raw)
        # Accept either direct radius (~2..18) or Matplotlib area (~20..400)
        r = math.sqrt(v / math.pi) if v > 22.0 else v
        return [max(1.8, min(22.0, r))] * n
    seq = to_float_signal(s_raw, "s")
    if not seq:
        return [default_r] * n
    mx = max(seq)
    out: list[float] = []
    for i in range(n):
        v = seq[i % len(seq)]
        r = math.sqrt(max(1.0, v) / math.pi) if mx > 24.0 else v
        out.append(round(max(1.8, min(22.0, r)), 2))
    return out


def _resolve_point_colors(
    c_raw: Any,
    n: int,
    cmap: str,
    fallback_col: str,
) -> list[str]:
    if c_raw is None:
        return [fallback_col] * n
    if isinstance(c_raw, str):
        return [c_raw] * n
    if hasattr(c_raw, "tolist"):
        c_raw = c_raw.tolist()
    if isinstance(c_raw, Sequence) and not isinstance(c_raw, (str, bytes)):
        if not c_raw:
            return [fallback_col] * n
        if isinstance(c_raw[0], str):
            return [str(c_raw[i % len(c_raw)]) for i in range(n)]
        nums = [float(v) for v in c_raw]
        lo, hi = min(nums), max(nums)
        span = (hi - lo) if hi > lo else 1.0
        return [
            sample_field_colormap_hex((nums[i % len(nums)] - lo) / span, cmap)
            for i in range(n)
        ]
    return [fallback_col] * n


@dataclass
class _PolarLayerDef:
    layer_type: str  # "line" | "bar" | "scatter"
    theta_deg: list[float]
    r: list[float]
    bottom: list[float] = field(default_factory=list)
    width_deg: list[float] = field(default_factory=list)
    sizes: list[float] = field(default_factory=list)
    point_colors: list[str] = field(default_factory=list)
    color: str = "#38bdf8"
    label: str = ""
    linewidth: float = 2.2
    linestyle: str = "solid"
    fill: bool = False
    fill_alpha: float = 0.24
    alpha: float = 0.90
    edgecolor: str = ""


class Polar(Polar2D):
    """Continuous polar coordinates chart (`Visual -> Polar2D -> Polar`)."""

    kind = "polar"

    def __init__(
        self,
        theta: Any,
        r: Any = None,
        *,
        mode: str = "line",
        theta_unit: str = "rad",
        theta_zero: str = "E",
        clockwise: bool = False,
        compass: bool = False,
        inner_radius: float = 0.0,
        rmin: float | None = None,
        rmax: float | None = None,
        rstep: float | None = None,
        width: float | Sequence[float] | None = None,
        bottom: float | Sequence[float] | None = None,
        s: float | Sequence[float] | None = None,
        c: str | Sequence[Any] | None = None,
        cmap: str = "viridis",
        fill: bool = False,
        fill_alpha: float = 0.24,
        linewidth: float = 2.2,
        linestyle: str = "solid",
        alpha: float = 0.90,
        color: str | Sequence[str] | None = None,
        label: str | Sequence[str] | None = None,
        show_legend: bool | None = None,
        legend_pos: str = "top",
        show_grid: bool = True,
        card_title: str = "",
        description: str = "",
        title: str = "",
        subtitle: str = "",
        size: tuple[int, int] = (540, 440),
        theme: str = "dark",
        fps: int = 20,
        no_bg: bool = False,
        frameless: bool = False,
        row_span: int = 1,
        col_span: int = 1,
    ) -> None:
        if r is None and getattr(theta, "kind", None) == "tex" and hasattr(theta, "fn_definitions"):
            fn_defs = theta.fn_definitions
            if not fn_defs:
                raise ValueError("Cannot build a Polar chart from a Tex visual without a function definition (e.g. 'r(\\theta) = 1 + \\cos(\\theta)').")
            fn_name, (_, _, fn_cb) = next(iter(fn_defs.items()))
            n_pts = 240
            ths = [2.0 * math.pi * i / n_pts for i in range(n_pts + 1)]
            rs = [float(fn_cb(t_v)) for t_v in ths]
            theta = ths
            r = rs
            if label is None:
                label = f"{fn_name}(θ)"

        mode_norm = str(mode).strip().lower()
        if mode_norm not in _VALID_POLAR_MODES:
            raise ValueError(f"Unsupported mode {mode!r}; expected one of {list(_VALID_POLAR_MODES)}.")
        unit_norm = str(theta_unit).strip().lower()
        if unit_norm not in _VALID_THETA_UNITS:
            raise ValueError(f"Unsupported theta_unit {theta_unit!r}; expected 'rad' or 'deg'.")
        tz_key = str(theta_zero).strip().lower()
        if tz_key not in _THETA_ZERO_TO_DEG:
            raise ValueError(f"Unsupported theta_zero {theta_zero!r}; expected 'E', 'N', 'W', or 'S'.")
        ls_norm = str(linestyle).strip().lower()
        if ls_norm not in VALID_LINESTYLES:
            raise ValueError(f"Unsupported linestyle {linestyle!r}; expected one of {sorted(VALID_LINESTYLES)}.")

        start_deg = _THETA_ZERO_TO_DEG[tz_key]

        super().__init__(
            start_angle=start_deg,
            clockwise=clockwise,
            label=card_title or title,
            description=description,
            title=title or card_title,
            subtitle=subtitle,
            theme=theme,
            size=size,
            fps=fps,
            row_span=row_span,
            col_span=col_span,
        )
        if no_bg or frameless:
            self.style(no_bg=no_bg, frameless=frameless)

        self.mode = mode_norm
        self.theta_unit = unit_norm
        self.theta_zero = tz_key.upper()
        self.compass = bool(compass)
        self.inner_radius = max(0.0, min(0.72, float(inner_radius)))
        self.rmin = None if rmin is None else float(rmin)
        self.rmax = None if rmax is None else float(rmax)
        self.rstep = None if rstep is None else float(rstep)
        self.show_grid = bool(show_grid)
        self.show_legend = show_legend
        self.legend_pos = normalize_legend_pos(legend_pos)

        self._layers: list[_PolarLayerDef] = []
        self._thresholds: list[dict[str, Any]] = []
        self._source = DynamicSourceBuffer()
        self._dyn_opts: dict[str, Any] = {
            "mode": mode_norm,
            "width": width,
            "bottom": bottom,
            "s": s,
            "c": c,
            "cmap": cmap,
            "fill": fill,
            "fill_alpha": fill_alpha,
            "linewidth": linewidth,
            "linestyle": ls_norm,
            "alpha": alpha,
            "color": color,
            "label": label,
        }

        if callable(theta) and r is None:
            self._source.bind_callable(theta)
        elif isinstance(theta, Iterator) and r is None:
            self._source.bind_iterator(theta)
        elif theta is not None:
            self._add_layer_from_inputs(
                theta,
                r,
                mode=mode_norm,
                width=width,
                bottom=bottom,
                s=s,
                c=c,
                cmap=cmap,
                fill=fill,
                fill_alpha=fill_alpha,
                linewidth=linewidth,
                linestyle=ls_norm,
                alpha=alpha,
                color=color,
                label=label,
            )

    def _add_layer_from_inputs(
        self,
        theta: Any,
        r: Any,
        *,
        mode: str,
        width: float | Sequence[float] | None = None,
        bottom: float | Sequence[float] | None = None,
        s: float | Sequence[float] | None = None,
        c: str | Sequence[Any] | None = None,
        cmap: str = "viridis",
        fill: bool = False,
        fill_alpha: float = 0.24,
        linewidth: float = 2.2,
        linestyle: str = "solid",
        alpha: float = 0.90,
        color: str | Sequence[str] | None = None,
        label: str | Sequence[str] | None = None,
        target_list: list[_PolarLayerDef] | None = None,
    ) -> None:
        dest = self._layers if target_list is None else target_list
        if r is None and isinstance(theta, Mapping):
            # Multi-series mapping: {"Series A": (theta, r), ...}
            n_m = max(1, len(theta))
            cols = expand_palette_colors(color, n_m)
            for idx, (k, pair) in enumerate(theta.items()):
                if not isinstance(pair, Sequence) or len(pair) != 2:
                    raise ValueError(f"Mapping entry {k!r} must be a (theta, r) 2-tuple.")
                col_i = cols[idx] if idx < len(cols) and cols[idx] else pick_series_color(None, len(dest), "#38bdf8")
                self._add_layer_from_inputs(
                    pair[0],
                    pair[1],
                    mode=mode,
                    width=width,
                    bottom=bottom,
                    s=s,
                    c=c,
                    cmap=cmap,
                    fill=fill,
                    fill_alpha=fill_alpha,
                    linewidth=linewidth,
                    linestyle=linestyle,
                    alpha=alpha,
                    color=col_i,
                    label=str(k),
                    target_list=dest,
                )
            return

        if r is None and isinstance(theta, tuple) and len(theta) == 2:
            theta, r = theta[0], theta[1]
        if r is None:
            # Uniformly spaced angles around [0, 360)
            r_vals = to_float_signal(theta, "r")
            n = len(r_vals)
            th_deg = [360.0 * i / max(1, n) for i in range(n)]
        else:
            th_deg = _to_deg_list(theta, self.theta_unit)
            r_vals = to_float_signal(r, "r")
            n = min(len(th_deg), len(r_vals))
            th_deg = th_deg[:n]
            r_vals = r_vals[:n]

        n = len(r_vals)
        if n == 0:
            return

        col_str = (
            color
            if isinstance(color, str) and color
            else (
                str(color[0])
                if isinstance(color, Sequence) and not isinstance(color, str) and len(color) > 0
                else pick_series_color(None, len(dest), "#38bdf8")
            )
        )
        lbl_str = (
            label
            if isinstance(label, str)
            else (str(label[0]) if isinstance(label, Sequence) and not isinstance(label, str) and len(label) > 0 else "")
        )

        # Compute bar angular widths (in degrees)
        w_deg: list[float] = []
        b_vals: list[float] = []
        if mode == "bar":
            if width is None:
                if n >= 2:
                    diffs = sorted(abs(th_deg[(i + 1) % n] - th_deg[i]) for i in range(n))
                    pos_diffs = [d for d in diffs if 1e-4 < d < 180.0]
                    default_w = (pos_diffs[0] if pos_diffs else (360.0 / n)) * 0.84
                else:
                    default_w = 30.0
                w_deg = [round(default_w, 3)] * n
            elif isinstance(width, (int, float)):
                wv = float(width) if self.theta_unit == "deg" else math.degrees(float(width))
                w_deg = [round(max(1.0, abs(wv)), 3)] * n
            else:
                w_raw = _to_deg_list(width, self.theta_unit)
                w_deg = [round(max(1.0, abs(w_raw[i % len(w_raw)])), 3) for i in range(n)]

            if bottom is None:
                b_vals = [0.0] * n
            elif isinstance(bottom, (int, float)):
                b_vals = [float(bottom)] * n
            else:
                b_seq = to_float_signal(bottom, "bottom")
                b_vals = [b_seq[i % len(b_seq)] for i in range(n)]

        sizes = _normalize_size_list(s, n, default_r=4.6) if mode == "scatter" else []
        pt_cols = (
            _resolve_point_colors(c, n, cmap, col_str)
            if (mode == "scatter" or c is not None)
            else []
        )

        dest.append(
            _PolarLayerDef(
                layer_type=mode,
                theta_deg=[round(v, 4) for v in th_deg],
                r=[round(v, 5) for v in r_vals],
                bottom=[round(v, 5) for v in b_vals],
                width_deg=w_deg,
                sizes=sizes,
                point_colors=pt_cols,
                color=col_str,
                label=lbl_str,
                linewidth=max(0.8, float(linewidth)),
                linestyle=linestyle,
                fill=bool(fill),
                fill_alpha=max(0.0, min(0.85, float(fill_alpha))),
                alpha=max(0.05, min(1.0, float(alpha))),
            )
        )

    # --- Superposition helpers on Polar ---

    def plot(
        self,
        theta: Any,
        r: Any = None,
        *,
        fill: bool = False,
        fill_alpha: float = 0.24,
        linewidth: float = 2.2,
        linestyle: str = "solid",
        alpha: float = 0.92,
        color: str | None = None,
        label: str = "",
    ) -> Polar:
        """Superpose a polar curve layer onto this `Polar` chart."""
        self._add_layer_from_inputs(
            theta,
            r,
            mode="line",
            fill=fill,
            fill_alpha=fill_alpha,
            linewidth=linewidth,
            linestyle=linestyle,
            alpha=alpha,
            color=color,
            label=label,
        )
        self._mutation_version = getattr(self, "_mutation_version", 0) + 1
        return self

    def bar(
        self,
        theta: Any,
        r: Any = None,
        *,
        width: float | Sequence[float] | None = None,
        bottom: float | Sequence[float] | None = None,
        alpha: float = 0.85,
        color: str | None = None,
        c: str | Sequence[Any] | None = None,
        cmap: str = "viridis",
        label: str = "",
    ) -> Polar:
        """Superpose a polar bar / wind-rose sector layer onto this `Polar` chart."""
        self._add_layer_from_inputs(
            theta,
            r,
            mode="bar",
            width=width,
            bottom=bottom,
            c=c,
            cmap=cmap,
            alpha=alpha,
            color=color,
            label=label,
        )
        self._mutation_version = getattr(self, "_mutation_version", 0) + 1
        return self

    def scatter(
        self,
        theta: Any,
        r: Any = None,
        *,
        s: float | Sequence[float] | None = None,
        c: str | Sequence[Any] | None = None,
        cmap: str = "viridis",
        alpha: float = 0.90,
        color: str | None = None,
        label: str = "",
    ) -> Polar:
        """Superpose a polar scatter layer onto this `Polar` chart."""
        self._add_layer_from_inputs(
            theta,
            r,
            mode="scatter",
            s=s,
            c=c,
            cmap=cmap,
            alpha=alpha,
            color=color,
            label=label,
        )
        self._mutation_version = getattr(self, "_mutation_version", 0) + 1
        return self

    def threshold(
        self,
        r: float,
        *,
        label: str = "",
        color: str = "#f43f5e",
        linestyle: str = "dashed",
        linewidth: float = 1.6,
    ) -> Polar:
        """Add a circular radial threshold ring at radius `r`."""
        self._thresholds.append(
            {
                "r": round(float(r), 5),
                "label": str(label),
                "color": str(color),
                "linestyle": str(linestyle).strip().lower(),
                "linewidth": max(0.8, float(linewidth)),
            }
        )
        self._mutation_version = getattr(self, "_mutation_version", 0) + 1
        return self

    @property
    def is_dynamic(self) -> bool:
        return self._source.is_active

    def reset_cursor(self) -> None:
        self._source.reset()

    def _serialize_layers(self, layers: list[_PolarLayerDef]) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        for ly in layers:
            out.append(
                {
                    "type": ly.layer_type,
                    "theta": ly.theta_deg,
                    "r": ly.r,
                    "bottom": ly.bottom,
                    "width": ly.width_deg,
                    "sizes": ly.sizes,
                    "point_colors": ly.point_colors,
                    "color": ly.color,
                    "label": ly.label,
                    "linewidth": ly.linewidth,
                    "linestyle": ly.linestyle,
                    "fill": ly.fill,
                    "fill_alpha": ly.fill_alpha,
                    "alpha": ly.alpha,
                }
            )
        return out

    def _eval_layers(self, t: float = 0.0, step_index: int | None = 0) -> list[dict[str, Any]]:
        if not self._source.is_active:
            return self._serialize_layers(self._layers)
        raw = self._source.evaluate(t, step_index)
        dyn_layers: list[_PolarLayerDef] = []
        self._add_layer_from_inputs(raw, None, **self._dyn_opts, target_list=dyn_layers)
        return self._serialize_layers(dyn_layers)

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        if not self.is_dynamic:
            return {}
        return {"id": self.id, "kind": "polar", "layers": self._eval_layers(t, step_index)}

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any] | None = None,
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        layers = self._eval_layers(t, step_index)
        eff_theme = (
            dict(theme_dict)
            if theme_dict is not None
            else resolve_theme(str(getattr(self, "theme", "dark")))
        )
        resolved = resolve_cell_style(eff_theme, self._style_overrides, self.color)
        base = self.to_polar2d_base_dict(theme_dict=eff_theme, resolved_style=resolved)
        has_labels = sum(1 for ly in layers if ly.get("label")) > 0
        eff_show_leg = (len(layers) > 1 and has_labels) if self.show_legend is None else bool(self.show_legend)

        base.update(
            {
                "kind": "polar",
                "theta_unit": self.theta_unit,
                "theta_zero": self.theta_zero,
                "compass": self.compass,
                "inner_radius": round(self.inner_radius, 4),
                "rmin": self.rmin,
                "rmax": self.rmax,
                "rstep": self.rstep,
                "show_grid": self.show_grid,
                "show_legend": eff_show_leg,
                "legend_pos": self.legend_pos,
                "layers": layers,
                "thresholds": list(self._thresholds),
            }
        )
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, int(round(bake_duration * fps)))
            base["frames"] = [
                {"t": round(fi / float(fps), 4), "layers": self._eval_layers(fi / float(fps), fi)}
                for fi in range(n_frames)
            ]
        return base


def compute_polar_rmax(cell: Mapping[str, Any]) -> tuple[float, float]:
    r_lo = 0.0
    r_hi = -math.inf
    for ly in cell.get("layers") or ():
        rs = ly.get("r") or ()
        bs = ly.get("bottom") or ()
        for i, rv in enumerate(rs):
            top = float(rv) + (float(bs[i]) if i < len(bs) else 0.0)
            if math.isfinite(top):
                r_hi = max(r_hi, top)
            if math.isfinite(float(rv)):
                r_lo = min(r_lo, float(rv))
    for th in cell.get("thresholds") or ():
        rv = float(th.get("r", 0.0))
        if math.isfinite(rv):
            r_hi = max(r_hi, rv)
    if not math.isfinite(r_hi) or r_hi <= r_lo:
        r_hi = r_lo + 1.0
    out_min = float(cell["rmin"]) if cell.get("rmin") is not None else min(0.0, r_lo)
    out_max = float(cell["rmax"]) if cell.get("rmax") is not None else (r_hi * 1.08)
    if out_max <= out_min:
        out_max = out_min + 1.0
    return (out_min, out_max)


def _polar_xy(
    cx: float,
    cy: float,
    radius_px: float,
    theta_deg: float,
    start_angle: float,
    clockwise: bool,
) -> tuple[float, float]:
    ang_deg = (start_angle - theta_deg) if clockwise else (start_angle + theta_deg)
    rad = math.radians(ang_deg)
    return (cx + radius_px * math.cos(rad), cy - radius_px * math.sin(rad))


def _r_to_px(r_val: float, r_min: float, r_max: float, r_inner_px: float, r_outer_px: float) -> float:
    frac = max(0.0, min(1.05, (r_val - r_min) / max(1e-9, r_max - r_min)))
    return r_inner_px + frac * (r_outer_px - r_inner_px)


def _wedge_polygon_pts(
    cx: float,
    cy: float,
    r0_px: float,
    r1_px: float,
    th_center_deg: float,
    width_deg: float,
    start_angle: float,
    clockwise: bool,
) -> list[tuple[float, float]]:
    half = width_deg * 0.5
    a0 = th_center_deg - half
    a1 = th_center_deg + half
    steps = max(4, int(math.ceil(width_deg / 6.0)))
    outer = [
        _polar_xy(cx, cy, r1_px, a0 + (a1 - a0) * (k / steps), start_angle, clockwise)
        for k in range(steps + 1)
    ]
    if r0_px <= 0.5:
        return [(cx, cy), *outer]
    inner = [
        _polar_xy(cx, cy, r0_px, a1 - (a1 - a0) * (k / steps), start_angle, clockwise)
        for k in range(steps + 1)
    ]
    return [*outer, *inner]


def _angle_tick_labels(cell: Mapping[str, Any]) -> list[tuple[float, str]]:
    if cell.get("compass", False):
        return [(i * 45.0, _COMPASS_LABELS[i]) for i in range(8)]
    if str(cell.get("theta_unit", "rad")).lower() == "deg":
        return [(i * 45.0, f"{i * 45}°") for i in range(8)]
    rad_labels = ["0", "π/4", "π/2", "3π/4", "π", "5π/4", "3π/2", "7π/4"]
    return [(i * 45.0, rad_labels[i]) for i in range(8)]


def _render_polar_pillow(
    tdraw: ImageDraw.ImageDraw,
    cell: Mapping[str, Any],
    cs: Mapping[str, Any],
    cw: float,
    ch: float,
    rw: float,
    rh: float,
    fscale: float,
    s: float,
    helpers: dict[str, Any],
) -> None:
    rgba = helpers["rgba"]
    load_font = helpers["load_font"]
    cw_i, ch_i = int(round(cw)), int(round(ch))
    is_rev = cs.get("variant") == "reverse"
    ink_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    muted_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])

    f_hdr = load_font(max(10, int(round(13.5 * fscale * s))), bold=True, mono=False)
    f_tick = load_font(max(8, int(round(10.0 * fscale * s))), bold=False, mono=False)
    f_lbl = load_font(max(8, int(round(10.5 * fscale * s))), bold=True, mono=False)

    title_str = str(cell.get("label") or "").strip()
    top_y = 14.0 * s
    if title_str:
        tdraw.text((16.0 * s, top_y), title_str, fill=rgba(str(cs["accent"]) if not is_rev else ink_hex, 0.96), font=f_hdr)
        top_y += 22.0 * fscale * s

    layers = list(cell.get("layers") or ())
    show_leg = bool(cell.get("show_legend", False))
    leg_items = [(str(ly.get("label") or ""), str(ly.get("color") or cs["accent"])) for ly in layers if ly.get("label")]
    if show_leg and leg_items:
        lx = 16.0 * s
        for lbl, col in leg_items[:4]:
            tdraw.rounded_rectangle([lx, top_y + 3.0 * s, lx + 12.0 * s, top_y + 7.5 * s], radius=2.0 * s, fill=rgba(col, 0.95))
            lx += 16.0 * s
            tdraw.text((lx, top_y), lbl, fill=rgba(ink_hex, 0.90), font=f_tick)
            tb = tdraw.textbbox((0, 0), lbl, font=f_tick)
            lx += (tb[2] - tb[0]) + 14.0 * s
        top_y += 18.0 * fscale * s

    cx = cw_i * 0.5
    avail_h = max(40.0 * s, ch_i - top_y - 16.0 * s)
    avail_w = max(40.0 * s, cw_i - 32.0 * s)
    r_outer = max(18.0 * s, min(avail_w, avail_h) * 0.5 - 22.0 * fscale * s)
    cy = top_y + avail_h * 0.5
    r_inner = r_outer * float(cell.get("inner_radius", 0.0))

    r_min, r_max = compute_polar_rmax(cell)
    start_angle = float(cell.get("start_angle", 0.0))
    clockwise = bool(cell.get("clockwise", False))
    r_ticks = [t for t in compute_axis_ticks(r_min, r_max, 4, step=cell.get("rstep")) if r_min < t <= r_max + 1e-6]

    # Polar grid rings & spokes
    if cell.get("show_grid", True):
        if r_inner > 0.5:
            tdraw.ellipse([cx - r_inner, cy - r_inner, cx + r_inner, cy + r_inner], outline=rgba(ink_hex, 0.22), width=max(1, int(round(1.0 * s))))
        for rt in r_ticks:
            rp = _r_to_px(rt, r_min, r_max, r_inner, r_outer)
            tdraw.ellipse([cx - rp, cy - rp, cx + rp, cy + rp], outline=rgba(ink_hex, 0.16), width=max(1, int(round(1.0 * s))))
        # Outer rim
        tdraw.ellipse([cx - r_outer, cy - r_outer, cx + r_outer, cy + r_outer], outline=rgba(ink_hex, 0.28), width=max(1, int(round(1.2 * s))))

        for ang_deg, tag in _angle_tick_labels(cell):
            x0, y0 = _polar_xy(cx, cy, r_inner, ang_deg, start_angle, clockwise)
            x1, y1 = _polar_xy(cx, cy, r_outer, ang_deg, start_angle, clockwise)
            tdraw.line([(x0, y0), (x1, y1)], fill=rgba(ink_hex, 0.14), width=max(1, int(round(1.0 * s))))
            tx, ty = _polar_xy(cx, cy, r_outer + 13.0 * fscale * s, ang_deg, start_angle, clockwise)
            tb = tdraw.textbbox((0, 0), tag, font=f_tick)
            tw, th = tb[2] - tb[0], tb[3] - tb[1]
            tdraw.text((tx - tw * 0.5, ty - th * 0.5), tag, fill=rgba(muted_hex, 0.88), font=f_tick)

    # Render data layers
    for ly in layers:
        ltype = str(ly.get("type", "line"))
        th_list = [float(v) for v in (ly.get("theta") or ())]
        r_list = [float(v) for v in (ly.get("r") or ())]
        if not th_list or len(th_list) != len(r_list):
            continue
        col = str(ly.get("color") or cs["accent"])
        alpha = float(ly.get("alpha", 0.90))
        lw = max(1, int(round(float(ly.get("linewidth", 2.2)) * s)))
        ls = str(ly.get("linestyle", "solid"))

        if ltype == "bar":
            widths = [float(v) for v in (ly.get("width") or ())]
            bottoms = [float(v) for v in (ly.get("bottom") or ())]
            pt_cols = list(ly.get("point_colors") or ())
            for i, (th_d, rv) in enumerate(zip(th_list, r_list)):
                b0 = bottoms[i] if i < len(bottoms) else 0.0
                w_d = widths[i] if i < len(widths) else 25.0
                rp0 = _r_to_px(b0, r_min, r_max, r_inner, r_outer)
                rp1 = _r_to_px(b0 + rv, r_min, r_max, r_inner, r_outer)
                c_i = str(pt_cols[i]) if i < len(pt_cols) else col
                poly = _wedge_polygon_pts(cx, cy, rp0, rp1, th_d, w_d, start_angle, clockwise)
                if len(poly) >= 3:
                    tdraw.polygon(poly, fill=rgba(c_i, alpha * 0.78), outline=rgba(c_i, min(1.0, alpha + 0.08)))
        elif ltype == "scatter":
            sizes = [float(v) for v in (ly.get("sizes") or ())]
            pt_cols = list(ly.get("point_colors") or ())
            for i, (th_d, rv) in enumerate(zip(th_list, r_list)):
                rp = _r_to_px(rv, r_min, r_max, r_inner, r_outer)
                px, py = _polar_xy(cx, cy, rp, th_d, start_angle, clockwise)
                mr = (sizes[i] if i < len(sizes) else 4.5) * s
                c_i = str(pt_cols[i]) if i < len(pt_cols) else col
                tdraw.ellipse(
                    [px - mr, py - mr, px + mr, py + mr],
                    fill=rgba(c_i, alpha),
                    outline=rgba("#ffffff", 0.55),
                    width=max(1, int(round(1.0 * s))),
                )
        else:
            pts = [
                _polar_xy(cx, cy, _r_to_px(rv, r_min, r_max, r_inner, r_outer), th_d, start_angle, clockwise)
                for th_d, rv in zip(th_list, r_list)
            ]
            if ly.get("fill") and len(pts) >= 3:
                tdraw.polygon(pts, fill=rgba(col, float(ly.get("fill_alpha", 0.24))))
            if len(pts) >= 2:
                if ls in ("dashed", "dotted"):
                    _draw_dashed_polyline_pillow(tdraw, pts, rgba(col, alpha), lw, ls, s)
                else:
                    tdraw.line(pts, fill=rgba(col, alpha), width=lw, joint="curve")

    # Radial thresholds
    for th in cell.get("thresholds") or ():
        rv = float(th.get("r", 0.0))
        t_col = str(th.get("color", "#f43f5e"))
        rp = _r_to_px(rv, r_min, r_max, r_inner, r_outer)
        ring_pts = [_polar_xy(cx, cy, rp, k * 5.0, start_angle, clockwise) for k in range(73)]
        _draw_dashed_polyline_pillow(tdraw, ring_pts, rgba(t_col, 0.90), max(1, int(round(float(th.get("linewidth", 1.6)) * s))), "dashed", s)
        tlbl = str(th.get("label") or "").strip()
        if tlbl:
            lx, ly = _polar_xy(cx, cy, rp, 315.0, 0.0, False)
            tb = tdraw.textbbox((0, 0), tlbl, font=f_lbl)
            tw, th_h = tb[2] - tb[0], tb[3] - tb[1]
            tdraw.rounded_rectangle([lx - tw * 0.5 - 4 * s, ly - th_h * 0.5 - 2 * s, lx + tw * 0.5 + 4 * s, ly + th_h * 0.5 + 2 * s], radius=3.5 * s, fill=rgba("#0f172a", 0.82), outline=rgba(t_col, 0.85), width=max(1, int(round(1.0 * s))))
            tdraw.text((lx - tw * 0.5, ly - th_h * 0.5), tlbl, fill=rgba("#f8fafc", 0.96), font=f_lbl)

    # Radial tick numbers along 22.5 deg spoke
    if cell.get("show_grid", True):
        for rt in r_ticks:
            rp = _r_to_px(rt, r_min, r_max, r_inner, r_outer)
            rx_t, ry_t = _polar_xy(cx, cy, rp, 22.5, 0.0, False)
            tdraw.text((rx_t + 3 * s, ry_t - 6 * s), format_tick_number(rt), fill=rgba(muted_hex, 0.72), font=f_tick)


def _render_polar_svg(
    cell: Mapping[str, Any],
    cs: Mapping[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    out: list[str] = []
    fscale = float(cs.get("font_scale", 1.0))
    is_rev = cs.get("variant") == "reverse"
    ink_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    muted_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    font_fam = html.escape(str(cs.get("font", MONOSPACE_STACK)), quote=True)

    top_y = ry + 14.0
    title_str = str(cell.get("label") or "").strip()
    if title_str:
        t_col = ink_hex if is_rev else str(cs["accent"])
        out.append(
            f'<text x="{rx + 16.0:.1f}" y="{top_y + 13.0:.1f}" fill="{html.escape(t_col)}" '
            f'font-family="{font_fam}" font-size="{13.5 * fscale:.1f}" font-weight="700">{html.escape(title_str)}</text>'
        )
        top_y += 22.0 * fscale

    cx = rx + rw * 0.5
    avail_h = max(40.0, (ry + rh) - top_y - 16.0)
    avail_w = max(40.0, rw - 32.0)
    r_outer = max(18.0, min(avail_w, avail_h) * 0.5 - 22.0 * fscale)
    cy = top_y + avail_h * 0.5
    r_inner = r_outer * float(cell.get("inner_radius", 0.0))

    r_min, r_max = compute_polar_rmax(cell)
    start_angle = float(cell.get("start_angle", 0.0))
    clockwise = bool(cell.get("clockwise", False))
    r_ticks = [t for t in compute_axis_ticks(r_min, r_max, 4, step=cell.get("rstep")) if r_min < t <= r_max + 1e-6]

    if cell.get("show_grid", True):
        for rt in r_ticks:
            rp = _r_to_px(rt, r_min, r_max, r_inner, r_outer)
            out.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{rp:.2f}" fill="none" stroke="{ink_hex}" stroke-opacity="0.16" stroke-width="1"/>')
        out.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{r_outer:.2f}" fill="none" stroke="{ink_hex}" stroke-opacity="0.28" stroke-width="1.2"/>')
        for ang_deg, tag in _angle_tick_labels(cell):
            x0, y0 = _polar_xy(cx, cy, r_inner, ang_deg, start_angle, clockwise)
            x1, y1 = _polar_xy(cx, cy, r_outer, ang_deg, start_angle, clockwise)
            out.append(f'<line x1="{x0:.2f}" y1="{y0:.2f}" x2="{x1:.2f}" y2="{y1:.2f}" stroke="{ink_hex}" stroke-opacity="0.14" stroke-width="1"/>')
            tx, ty = _polar_xy(cx, cy, r_outer + 13.0 * fscale, ang_deg, start_angle, clockwise)
            out.append(f'<text x="{tx:.2f}" y="{ty + 3.5:.2f}" text-anchor="middle" fill="{muted_hex}" fill-opacity="0.88" font-family="{font_fam}" font-size="{10.0 * fscale:.1f}">{html.escape(tag)}</text>')

    for ly in cell.get("layers") or ():
        ltype = str(ly.get("type", "line"))
        th_list = [float(v) for v in (ly.get("theta") or ())]
        r_list = [float(v) for v in (ly.get("r") or ())]
        if not th_list or len(th_list) != len(r_list):
            continue
        col = str(ly.get("color") or cs["accent"])
        alpha = float(ly.get("alpha", 0.90))
        lw = float(ly.get("linewidth", 2.2))

        if ltype == "bar":
            widths = [float(v) for v in (ly.get("width") or ())]
            bottoms = [float(v) for v in (ly.get("bottom") or ())]
            pt_cols = list(ly.get("point_colors") or ())
            for i, (th_d, rv) in enumerate(zip(th_list, r_list)):
                b0 = bottoms[i] if i < len(bottoms) else 0.0
                w_d = widths[i] if i < len(widths) else 25.0
                rp0 = _r_to_px(b0, r_min, r_max, r_inner, r_outer)
                rp1 = _r_to_px(b0 + rv, r_min, r_max, r_inner, r_outer)
                c_i = str(pt_cols[i]) if i < len(pt_cols) else col
                poly = _wedge_polygon_pts(cx, cy, rp0, rp1, th_d, w_d, start_angle, clockwise)
                pts_s = " ".join(f"{px:.2f},{py:.2f}" for px, py in poly)
                out.append(f'<polygon points="{pts_s}" fill="{c_i}" fill-opacity="{alpha * 0.78:.2f}" stroke="{c_i}" stroke-width="1"/>')
        elif ltype == "scatter":
            sizes = [float(v) for v in (ly.get("sizes") or ())]
            pt_cols = list(ly.get("point_colors") or ())
            for i, (th_d, rv) in enumerate(zip(th_list, r_list)):
                rp = _r_to_px(rv, r_min, r_max, r_inner, r_outer)
                px, py = _polar_xy(cx, cy, rp, th_d, start_angle, clockwise)
                mr = sizes[i] if i < len(sizes) else 4.5
                c_i = str(pt_cols[i]) if i < len(pt_cols) else col
                out.append(f'<circle cx="{px:.2f}" cy="{py:.2f}" r="{mr:.2f}" fill="{c_i}" fill-opacity="{alpha:.2f}" stroke="#ffffff" stroke-opacity="0.55" stroke-width="1"/>')
        else:
            pts = [_polar_xy(cx, cy, _r_to_px(rv, r_min, r_max, r_inner, r_outer), th_d, start_angle, clockwise) for th_d, rv in zip(th_list, r_list)]
            pts_s = " ".join(f"{px:.2f},{py:.2f}" for px, py in pts)
            if ly.get("fill") and len(pts) >= 3:
                out.append(f'<polygon points="{pts_s}" fill="{col}" fill-opacity="{float(ly.get("fill_alpha", 0.24)):.2f}"/>')
            out.append(f'<polyline points="{pts_s}" fill="none" stroke="{col}" stroke-opacity="{alpha:.2f}" stroke-width="{lw:.2f}" stroke-linecap="round" stroke-linejoin="round"/>')

    for th in cell.get("thresholds") or ():
        rv = float(th.get("r", 0.0))
        t_col = str(th.get("color", "#f43f5e"))
        rp = _r_to_px(rv, r_min, r_max, r_inner, r_outer)
        out.append(f'<circle cx="{cx:.2f}" cy="{cy:.2f}" r="{rp:.2f}" fill="none" stroke="{t_col}" stroke-width="1.6" stroke-dasharray="5,4"/>')

    return out


def _render_polar_tui(
    cell: Mapping[str, Any],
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

    plot_rows = max(3, interior_h - len(lines))
    plot_cols = max(8, inner_w - 2)
    canvas = BrailleCanvas(plot_cols, plot_rows)
    pw_sub, ph_sub = plot_cols * 2 - 1, plot_rows * 4 - 1
    cx, cy = pw_sub * 0.5, ph_sub * 0.5
    rad = min(pw_sub * 0.44, ph_sub * 0.44)
    r_inner = rad * float(cell.get("inner_radius", 0.0))
    r_min, r_max = compute_polar_rmax(cell)
    start_angle = float(cell.get("start_angle", 0.0))
    clockwise = bool(cell.get("clockwise", False))

    # Outer circle guide
    for k in range(36):
        p0 = _polar_xy(cx, cy, rad, k * 10.0, 0.0, False)
        p1 = _polar_xy(cx, cy, rad, (k + 1) * 10.0, 0.0, False)
        canvas.draw_line(int(round(p0[0])), int(round(p0[1])), int(round(p1[0])), int(round(p1[1])), cs["muted"])

    for ly in cell.get("layers") or ():
        th_list = [float(v) for v in (ly.get("theta") or ())]
        r_list = [float(v) for v in (ly.get("r") or ())]
        col = str(ly.get("color") or primary_accent)
        ltype = str(ly.get("type", "line"))
        if ltype == "bar":
            bottoms = [float(v) for v in (ly.get("bottom") or ())]
            for i, (th_d, rv) in enumerate(zip(th_list, r_list)):
                b0 = bottoms[i] if i < len(bottoms) else 0.0
                p0 = _polar_xy(cx, cy, _r_to_px(b0, r_min, r_max, r_inner, rad), th_d, start_angle, clockwise)
                p1 = _polar_xy(cx, cy, _r_to_px(b0 + rv, r_min, r_max, r_inner, rad), th_d, start_angle, clockwise)
                canvas.draw_line(int(round(p0[0])), int(round(p0[1])), int(round(p1[0])), int(round(p1[1])), col)
        else:
            pts = [_polar_xy(cx, cy, _r_to_px(rv, r_min, r_max, r_inner, rad), th_d, start_angle, clockwise) for th_d, rv in zip(th_list, r_list)]
            for i in range(len(pts) - 1):
                canvas.draw_line(int(round(pts[i][0])), int(round(pts[i][1])), int(round(pts[i + 1][0])), int(round(pts[i + 1][1])), col)

    for br in canvas.render_rows(ansi=ansi):
        lines.append(f" {br} " if ansi else f" {br} "[:inner_w].ljust(inner_w))
    while len(lines) < interior_h:
        lines.append(" " * inner_w)
    return lines[:interior_h]


def polar(
    theta: Any,
    r: Any = None,
    *,
    mode: str = "line",
    theta_unit: str = "rad",
    theta_zero: str = "E",
    clockwise: bool = False,
    compass: bool = False,
    inner_radius: float = 0.0,
    rmin: float | None = None,
    rmax: float | None = None,
    rstep: float | None = None,
    width: float | Sequence[float] | None = None,
    bottom: float | Sequence[float] | None = None,
    s: float | Sequence[float] | None = None,
    c: str | Sequence[Any] | None = None,
    cmap: str = "viridis",
    fill: bool = False,
    fill_alpha: float = 0.24,
    linewidth: float = 2.2,
    linestyle: str = "solid",
    alpha: float = 0.90,
    color: str | Sequence[str] | None = None,
    label: str | Sequence[str] | None = None,
    show_legend: bool | None = None,
    legend_pos: str = "top",
    show_grid: bool = True,
    card_title: str = "",
    description: str = "",
    title: str = "",
    subtitle: str = "",
    size: tuple[int, int] = (540, 440),
    theme: str = "dark",
    fps: int = 20,
    no_bg: bool = False,
    frameless: bool = False,
    row_span: int = 1,
    col_span: int = 1,
) -> Polar:
    """Create a standalone continuous Polar Coordinates chart (`line`, `bar`/wind-rose, `scatter`)."""
    return Polar(
        theta,
        r,
        mode=mode,
        theta_unit=theta_unit,
        theta_zero=theta_zero,
        clockwise=clockwise,
        compass=compass,
        inner_radius=inner_radius,
        rmin=rmin,
        rmax=rmax,
        rstep=rstep,
        width=width,
        bottom=bottom,
        s=s,
        c=c,
        cmap=cmap,
        fill=fill,
        fill_alpha=fill_alpha,
        linewidth=linewidth,
        linestyle=linestyle,
        alpha=alpha,
        color=color,
        label=label,
        show_legend=show_legend,
        legend_pos=legend_pos,
        show_grid=show_grid,
        card_title=card_title,
        description=description,
        title=title,
        subtitle=subtitle,
        size=size,
        theme=theme,
        fps=fps,
        no_bg=no_bg,
        frameless=frameless,
        row_span=row_span,
        col_span=col_span,
    )


register_chart_renderers("polar", pillow=_render_polar_pillow, svg=_render_polar_svg, tui=_render_polar_tui)
