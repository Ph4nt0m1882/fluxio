"""Level-3 unified `Gauge` indicator (`Visual` -> `Indicator` -> `Gauge`) supporting radial arcs and linear bar/LCD gauges."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
import html
import math
from typing import Any

from PIL import ImageDraw

from ..icon import Icon, draw_icon_on_pillow, render_icon_svg_markup
from ..theme import MONOSPACE_STACK, resolve_cell_style
from ._common import lighten_hex, mix_hex
from .base import register_chart_renderers
from .braille import _ansi_fg
from .families import Indicator, pick_series_color

VALID_GAUGE_MODES = ("radial", "bar")
VALID_BAR_STYLES = ("gradient", "basic", "lcd")


def normalize_gauge_thresholds(
    raw: Mapping[float | int, str] | Sequence[tuple[float | int, str] | Mapping[str, Any]] | None,
) -> list[dict[str, Any]]:
    """Normalize threshold stops into sorted `[{'value': float, 'color': str}, ...]`."""
    if raw is None:
        return []
    out: list[dict[str, Any]] = []
    if isinstance(raw, Mapping):
        for k, col in raw.items():
            try:
                v = float(k)
            except (TypeError, ValueError):
                continue
            if math.isfinite(v):
                out.append({"value": v, "color": str(col)})
    else:
        for entry in raw:
            if isinstance(entry, Mapping) and "value" in entry and "color" in entry:
                v = float(entry["value"])
                if math.isfinite(v):
                    out.append({"value": v, "color": str(entry["color"])})
            elif isinstance(entry, (tuple, list)) and len(entry) >= 2:
                v = float(entry[0])
                if math.isfinite(v):
                    out.append({"value": v, "color": str(entry[1])})
    out.sort(key=lambda t: t["value"])
    return out


def resolve_gauge_threshold_color(
    value: float,
    thresholds: Sequence[Mapping[str, Any]],
    default_color: str,
) -> str:
    """Return the active threshold color for `value`, or `default_color` if below all thresholds."""
    active = default_color
    for th in thresholds:
        if value >= float(th["value"]):
            active = str(th["color"])
        else:
            break
    return active


def _format_gauge_value(
    val: float,
    prefix: str = "",
    unit: str = "",
    precision: int | None = None,
) -> str:
    if not math.isfinite(val):
        return f"{prefix}—{unit}"
    if precision is not None:
        num = f"{val:.{max(0, precision)}f}"
    elif abs(val - round(val)) < 1e-6:
        num = str(int(round(val)))
    else:
        num = f"{val:.1f}"
    return f"{prefix}{num}{unit}"


def _normalize_gauge_items(
    raw: Any,
    *,
    default_label: str,
    thresholds: Sequence[Mapping[str, Any]],
    default_color: str,
    icon_ids: Sequence[str | None],
) -> list[dict[str, Any]]:
    """Normalize scalar, sequence, or dict into `[{'label', 'value', 'color', 'icon_id'}, ...]`."""
    pairs: list[tuple[str, float]] = []
    if isinstance(raw, Mapping):
        for k, v in raw.items():
            try:
                fv = float(v)
            except (TypeError, ValueError):
                fv = 0.0
            pairs.append((str(k), fv if math.isfinite(fv) else 0.0))
    elif isinstance(raw, (list, tuple)):
        for i, v in enumerate(raw):
            if isinstance(v, Mapping) and "value" in v:
                lbl = str(v.get("label", f"#{i + 1}"))
                fv = float(v["value"])
                pairs.append((lbl, fv if math.isfinite(fv) else 0.0))
            elif isinstance(v, (tuple, list)) and len(v) >= 2:
                pairs.append((str(v[0]), float(v[1])))
            else:
                fv = float(v)
                pairs.append((f"#{i + 1}", fv if math.isfinite(fv) else 0.0))
    else:
        try:
            fv = float(raw)
        except (TypeError, ValueError):
            fv = 0.0
        pairs.append((default_label, fv if math.isfinite(fv) else 0.0))

    items: list[dict[str, Any]] = []
    for i, (lbl, fv) in enumerate(pairs):
        fallback_col = pick_series_color(None, i, default_color) if len(pairs) > 1 else default_color
        col = resolve_gauge_threshold_color(fv, thresholds, fallback_col) if thresholds else fallback_col
        ic_id = icon_ids[i] if i < len(icon_ids) else None
        items.append(
            {
                "label": lbl,
                "value": fv,
                "color": col,
                "icon_id": ic_id,
            }
        )
    return items


class Gauge(Indicator):
    """Unified radial arc gauge & linear bar/LCD gauge (`Visual` -> `Indicator` -> `Gauge`).

    Switch seamlessly between radial (`mode='radial'`) and linear bar (`mode='bar'`, with
    `bar_style='basic' | 'gradient' | 'lcd'` and `orientation='h' | 'v'`).
    """

    kind = "gauge"

    def __init__(
        self,
        value: Any,
        *,
        min: float = 0.0,
        max: float = 100.0,
        mode: str = "radial",
        orientation: str = "h",
        bar_style: str = "gradient",
        segments: int = 24,
        thresholds: Mapping[float | int, str] | Sequence[tuple[float | int, str] | Mapping[str, Any]] | None = None,
        show_thresholds: bool = True,
        needle: bool = False,
        reference: str | int | float | None = None,
        concentric: bool = True,
        start_angle: float = 150.0,
        end_angle: float = 390.0,
        icons: Sequence[Icon | str | None] | Icon | None = None,
        label: str = "",
        unit: str = "",
        prefix: str = "",
        precision: int | None = None,
        color: str | None = None,
        description: str = "",
        title: str = "",
        subtitle: str = "",
        theme: str = "dark",
        style: Mapping[str, Any] | None = None,
        size: tuple[int, int] = (780, 380),
        fps: int = 60,
        toolbar: bool | dict[str, bool] = True,
        row: int = 0,
        col: int = 0,
        row_span: int = 1,
        col_span: int = 1,
    ) -> None:
        super().__init__(
            unit=unit,
            prefix=prefix,
            precision=precision,
            label=label,
            description=description,
            color=color,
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
        m_norm = str(mode).strip().lower()
        if m_norm not in VALID_GAUGE_MODES:
            raise ValueError(f"Invalid gauge mode={mode!r}. Expected 'radial' or 'bar'.")
        self.mode: str = m_norm

        o_norm = str(orientation).strip().lower()
        self.orientation: str = "v" if o_norm in ("v", "vertical") else "h"

        bs_norm = str(bar_style).strip().lower()
        if bs_norm not in VALID_BAR_STYLES:
            raise ValueError(f"Invalid bar_style={bar_style!r}. Expected 'gradient', 'basic', or 'lcd'.")
        self.bar_style: str = bs_norm

        self.vmin: float = float(min)
        self.vmax: float = float(max) if float(max) > float(min) else float(min) + 100.0
        self.segments: int = int(__builtins__["max"](6, __builtins__["min"](60, int(segments)))) if isinstance(__builtins__, dict) else max(6, min(60, int(segments)))  # type: ignore[operator]
        self.thresholds: list[dict[str, Any]] = normalize_gauge_thresholds(thresholds)
        self.show_thresholds: bool = bool(show_thresholds)
        self.needle: bool = bool(needle)
        self.reference: str | int | float | None = reference
        self.concentric: bool = bool(concentric)
        self.start_angle: float = float(start_angle)
        self.end_angle: float = float(end_angle)

        self._icon_specs: dict[str, dict[str, Any]] = {}
        self.icon_ids: list[str | None] = []
        if isinstance(icons, Icon):
            ic_d = icons.to_dict()
            self._icon_specs[str(ic_d["id"])] = ic_d
            self.icon_ids = [str(ic_d["id"])]
        elif icons is not None:
            for ic in icons:
                if isinstance(ic, Icon):
                    ic_d = ic.to_dict()
                    self._icon_specs[str(ic_d["id"])] = ic_d
                    self.icon_ids.append(str(ic_d["id"]))
                else:
                    self.icon_ids.append(None)

        self._source: Any = value
        self._iter_history: list[Any] = []
        self._iter_exhausted: bool = False
        self._step_cursor: int = 0
        self._dynamic = callable(value) or (
            isinstance(value, Iterator) and not isinstance(value, (str, bytes, Mapping))
        )

    @property
    def is_dynamic(self) -> bool:
        return self._dynamic

    def _eval_raw(self, t: float, step_index: int | None = None) -> Any:
        if callable(self._source):
            return self._source(t)
        if isinstance(self._source, Iterator) and not isinstance(self._source, (str, bytes, Mapping)):
            idx = self._step_cursor if step_index is None else (0 if step_index < 0 else int(step_index))
            if step_index is None:
                self._step_cursor += 1
            while len(self._iter_history) <= idx and not self._iter_exhausted:
                try:
                    self._iter_history.append(next(self._source))
                except StopIteration:
                    self._iter_exhausted = True
                    break
            if not self._iter_history:
                return 0.0
            return self._iter_history[idx if idx < len(self._iter_history) else -1]
        return self._source

    def _eval_items(self, t: float, default_color: str, step_index: int | None = None) -> list[dict[str, Any]]:
        raw = self._eval_raw(t, step_index=step_index)
        return _normalize_gauge_items(
            raw,
            default_label=self.label,
            thresholds=self.thresholds,
            default_color=default_color,
            icon_ids=self.icon_ids,
        )

    def to_dict(
        self,
        theme_dict: dict[str, Any],
        *,
        t: float = 0.0,
        step_index: int | None = None,
        bake_duration: float | None = None,
        fps: int = 60,
    ) -> dict[str, Any]:
        del step_index
        cell_stub = {
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
        }
        resolved = resolve_cell_style(cell_stub, theme_dict)
        def_col = self.color or str(resolved["accent"])

        frames: list[dict[str, Any]] | None = None
        if bake_duration is not None and self.is_dynamic:
            n_frames = int(round(float(bake_duration) * int(fps)))
            n_frames = 1 if n_frames < 1 else n_frames
            frames = [
                {"items": self._eval_items(i / float(fps), def_col, step_index=i)}
                for i in range(n_frames)
            ]
            items = frames[0]["items"]
        else:
            items = self._eval_items(t, def_col)

        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "mode": self.mode,
            "orientation": self.orientation,
            "bar_style": self.bar_style,
            "segments": self.segments,
            "min": self.vmin,
            "max": self.vmax,
            "thresholds": list(self.thresholds),
            "show_thresholds": self.show_thresholds,
            "needle": self.needle,
            "reference": self.reference,
            "concentric": self.concentric,
            "start_angle": self.start_angle,
            "end_angle": self.end_angle,
            "items": items,
            "frames": frames,
            "label": self.label,
            "unit": self.unit,
            "prefix": self.prefix,
            "precision": self.precision,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": resolved,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "icons": dict(self._icon_specs),
        }

    def eval_tick(self, t: float) -> dict[str, Any] | None:
        if not self.is_dynamic:
            return None
        def_col = self.color or "#38bdf8"
        return {"items": self._eval_items(t, def_col)}


def gauge(
    value: Any,
    *,
    min: float = 0.0,
    max: float = 100.0,
    mode: str = "radial",
    orientation: str = "h",
    bar_style: str = "gradient",
    segments: int = 24,
    thresholds: Mapping[float | int, str] | Sequence[tuple[float | int, str] | Mapping[str, Any]] | None = None,
    show_thresholds: bool = True,
    needle: bool = False,
    reference: str | int | float | None = None,
    concentric: bool = True,
    start_angle: float = 150.0,
    end_angle: float = 390.0,
    icons: Sequence[Icon | str | None] | Icon | None = None,
    label: str = "",
    unit: str = "",
    prefix: str = "",
    precision: int | None = None,
    color: str | None = None,
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    style: Mapping[str, Any] | None = None,
    size: tuple[int, int] = (780, 380),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
    row: int = 0,
    col: int = 0,
    row_span: int = 1,
    col_span: int = 1,
) -> Gauge:
    """Create a standalone Fluxio `Gauge` (radial arc or linear bar/LCD)."""
    return Gauge(
        value,
        min=min,
        max=max,
        mode=mode,
        orientation=orientation,
        bar_style=bar_style,
        segments=segments,
        thresholds=thresholds,
        show_thresholds=show_thresholds,
        needle=needle,
        reference=reference,
        concentric=concentric,
        start_angle=start_angle,
        end_angle=end_angle,
        icons=icons,
        label=label,
        unit=unit,
        prefix=prefix,
        precision=precision,
        color=color,
        description=description,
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


def bar_gauge(
    value: Any,
    *,
    min: float = 0.0,
    max: float = 100.0,
    orientation: str = "h",
    bar_style: str = "gradient",
    segments: int = 24,
    thresholds: Mapping[float | int, str] | Sequence[tuple[float | int, str] | Mapping[str, Any]] | None = None,
    show_thresholds: bool = True,
    icons: Sequence[Icon | str | None] | Icon | None = None,
    label: str = "",
    unit: str = "",
    prefix: str = "",
    precision: int | None = None,
    color: str | None = None,
    description: str = "",
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
    style: Mapping[str, Any] | None = None,
    size: tuple[int, int] = (780, 380),
    fps: int = 60,
    toolbar: bool | dict[str, bool] = True,
    row: int = 0,
    col: int = 0,
    row_span: int = 1,
    col_span: int = 1,
) -> Gauge:
    """Convenience alias for `fx.Gauge(..., mode='bar')` (horizontal/vertical basic, gradient, or LCD bar gauge)."""
    return Gauge(
        value,
        min=min,
        max=max,
        mode="bar",
        orientation=orientation,
        bar_style=bar_style,
        segments=segments,
        thresholds=thresholds,
        show_thresholds=show_thresholds,
        icons=icons,
        label=label,
        unit=unit,
        prefix=prefix,
        precision=precision,
        color=color,
        description=description,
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


# ---------------------------------------------------------------------------
# Headless Renderers (Pillow, SVG, Terminal ANSI)
# ---------------------------------------------------------------------------


def _draw_thick_arc_pillow(
    draw: ImageDraw.ImageDraw,
    cx: float,
    cy: float,
    radius: float,
    a0_deg: float,
    a1_deg: float,
    width: float,
    fill_rgba: tuple[int, int, int, int],
) -> None:
    span = a1_deg - a0_deg
    if abs(span) < 0.2 or radius <= 2:
        return
    steps = max(12, int(abs(span) / 3.0))
    pts: list[tuple[float, float]] = []
    for i in range(steps + 1):
        ang = math.radians(a0_deg + span * (i / steps))
        pts.append((cx + radius * math.cos(ang), cy + radius * math.sin(ang)))
    w_px = max(2, int(round(width)))
    draw.line(pts, fill=fill_rgba, width=w_px, joint="curve")
    r_cap = w_px * 0.48
    for px, py in (pts[0], pts[-1]):
        draw.ellipse([px - r_cap, py - r_cap, px + r_cap, py + r_cap], fill=fill_rgba)


def _render_gauge_pillow(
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
    del rw, rh
    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    base_img = tdraw._image  # type: ignore[attr-defined]
    w, h = float(cw), float(ch)
    is_rev = cs["variant"] == "reverse"
    ink_hex = cs["reverse_ink"] if is_rev else cs["text"]
    muted_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    accent_hex = cs["accent"]

    items = cell.get("items") or []
    if not items:
        return
    vmin = float(cell.get("min", 0.0))
    vmax = float(cell.get("max", 100.0))
    span_v = max(1e-9, vmax - vmin)
    mode = str(cell.get("mode", "radial"))
    orient = str(cell.get("orientation", "h"))
    bar_style = str(cell.get("bar_style", "gradient"))
    n_segs = max(6, int(cell.get("segments", 24)))
    thresholds = cell.get("thresholds") or []
    show_th = bool(cell.get("show_thresholds", True))
    needle = bool(cell.get("needle", False))
    a0 = float(cell.get("start_angle", 150.0))
    a1 = float(cell.get("end_angle", 390.0))
    unit = str(cell.get("unit", ""))
    prefix = str(cell.get("prefix", ""))
    prec = cell.get("precision")
    merged_icons = cell.get("icons") or {}

    pad_x = 18.0 * s
    cur_y = 14.0 * s
    title = str(cell.get("label", "")).strip()
    if title:
        f_title = load_font(max(11, int(round(13.5 * fscale * s))), bold=True)
        tdraw.text((pad_x, cur_y), title, fill=rgba(ink_hex if is_rev else accent_hex, 0.96), font=f_title)
        cur_y += 24.0 * fscale * s

    if mode == "radial":
        n_it = len(items)
        concentric = bool(cell.get("concentric", True))
        ref_spec = cell.get("reference")
        if n_it > 1 and concentric:
            # Resolve reference index / benchmark value
            ref_idx = 0
            ref_val = float(items[0].get("value", 0.0))
            ref_lbl = str(items[0].get("label", "Ref"))
            if isinstance(ref_spec, str):
                for ri, it in enumerate(items):
                    if str(it.get("label", "")).strip() == ref_spec.strip():
                        ref_idx = ri
                        ref_val = float(it.get("value", 0.0))
                        ref_lbl = str(it.get("label", ""))
                        break
            elif isinstance(ref_spec, int) and not isinstance(ref_spec, bool) and 0 <= ref_spec < n_it:
                ref_idx = ref_spec
                ref_val = float(items[ref_idx].get("value", 0.0))
                ref_lbl = str(items[ref_idx].get("label", ""))
            elif isinstance(ref_spec, float):
                ref_idx = -1
                ref_val = ref_spec
                ref_lbl = "Ref"

            # Compact top legend strip showing each concentric ring (+ star on reference)
            f_leg = load_font(max(8, int(round(10.0 * fscale * s))), bold=True)
            lx = pad_x
            for ri, it in enumerate(items):
                ic_col = str(it.get("color") or accent_hex)
                tag = f"{it.get('label', '')} (ref)" if ri == ref_idx else str(it.get("label", ""))
                tdraw.ellipse([lx, cur_y + 3 * s, lx + 8 * s, cur_y + 11 * s], fill=rgba(ic_col, 0.96))
                tdraw.text((lx + 11 * s, cur_y + 7 * s), tag, fill=rgba(ink_hex, 0.94 if ri == ref_idx else 0.78), font=f_leg, anchor="lm")
                tb = tdraw.textbbox((0, 0), tag, font=f_leg)
                lx += (tb[2] - tb[0]) + 22 * s
            cur_y += 20.0 * fscale * s

            avail_h = max(60.0 * s, h - cur_y - 14.0 * s)
            cx = w * 0.5
            cy = cur_y + avail_h * 0.56
            r_outer = max(36.0 * s, min((w - pad_x * 2) * 0.43, avail_h * 0.48))
            ring_pitch = min(18.0 * s, (r_outer * 0.58) / max(1, n_it))
            thick = max(5.5 * s, ring_pitch * 0.68)

            # Draw concentric rings from outermost (0) to innermost (n_it - 1)
            for ri, it in enumerate(items):
                r_i = r_outer - ri * ring_pitch
                if r_i < 16.0 * s:
                    break
                val = float(it.get("value", 0.0))
                frac = max(0.0, min(1.0, (val - vmin) / span_v))
                col = str(it.get("color") or accent_hex)
                is_ref = ri == ref_idx
                _draw_thick_arc_pillow(tdraw, cx, cy, r_i, a0, a1, thick, rgba(muted_hex, 0.22 if is_ref else 0.14))
                if frac > 0.002:
                    _draw_thick_arc_pillow(
                        tdraw,
                        cx,
                        cy,
                        r_i,
                        a0,
                        a0 + (a1 - a0) * frac,
                        thick * (1.14 if is_ref else 0.94),
                        rgba(col, 0.98 if is_ref else 0.84),
                    )

            # Magnetic comparator needle pulled to the reference value, cutting across all concentric rings
            ref_frac = max(0.0, min(1.0, (ref_val - vmin) / span_v))
            ref_ang = math.radians(a0 + (a1 - a0) * ref_frac)
            ref_col = str(items[ref_idx].get("color") or accent_hex) if ref_idx >= 0 else accent_hex
            nx = cx + (r_outer + thick * 0.55) * math.cos(ref_ang)
            ny = cy + (r_outer + thick * 0.55) * math.sin(ref_ang)
            tdraw.line([(cx, cy), (nx, ny)], fill=rgba(ink_hex, 0.94), width=max(2, int(round(2.4 * s))))
            # Tip beacon on the reference ring
            r_tip_ring = r_outer - (ref_idx * ring_pitch if ref_idx >= 0 else 0.0)
            tx = cx + r_tip_ring * math.cos(ref_ang)
            ty = cy + r_tip_ring * math.sin(ref_ang)
            tr = max(4.0 * s, thick * 0.58)
            tdraw.ellipse([tx - tr, ty - tr, tx + tr, ty + tr], fill=rgba(ref_col, 1.0), outline=rgba("#ffffff", 0.95), width=max(1, int(round(1.4 * s))))
            pr = max(4.5 * s, r_outer * 0.065)
            tdraw.ellipse([cx - pr, cy - pr, cx + pr, cy + pr], fill=rgba(ref_col, 1.0), outline=rgba(ink_hex, 0.9), width=max(1, int(round(1.4 * s))))

            val_txt = _format_gauge_value(ref_val, prefix, unit, prec)
            f_val = load_font(max(11, int(round(r_outer * 0.25))), bold=True, mono=True)
            tdraw.text((cx, cy + r_outer * 0.28), val_txt, fill=rgba(ref_col if not is_rev else ink_hex, 0.98), font=f_val, anchor="mm")
            f_sub = load_font(max(8, int(round(10.0 * fscale * s))), bold=True)
            tdraw.text((cx, cy + r_outer * 0.48), f"REF · {ref_lbl}", fill=rgba(muted_hex, 0.9), font=f_sub, anchor="mm")
            return

        slot_w = (w - pad_x * 2) / max(1, n_it)
        avail_h = max(60.0 * s, h - cur_y - 16.0 * s)
        for idx, it in enumerate(items):
            cx = pad_x + (idx + 0.5) * slot_w
            cy = cur_y + avail_h * 0.55
            rad = max(24.0 * s, min(slot_w * 0.42, avail_h * 0.48))
            thick = max(7.0 * s, rad * 0.22)
            val = float(it.get("value", 0.0))
            frac = max(0.0, min(1.0, (val - vmin) / span_v))
            col = str(it.get("color") or accent_hex)

            # Background track
            _draw_thick_arc_pillow(tdraw, cx, cy, rad, a0, a1, thick, rgba(muted_hex, 0.20))

            # Optional thin outer threshold track
            if show_th and thresholds:
                th_r = rad + thick * 0.68
                th_w = max(2.2 * s, thick * 0.22)
                for ti, th in enumerate(thresholds):
                    tv0 = max(vmin, float(th["value"]))
                    tv1 = float(thresholds[ti + 1]["value"]) if ti + 1 < len(thresholds) else vmax
                    f0 = max(0.0, min(1.0, (tv0 - vmin) / span_v))
                    f1 = max(0.0, min(1.0, (tv1 - vmin) / span_v))
                    if f1 > f0 + 1e-4:
                        _draw_thick_arc_pillow(
                            tdraw,
                            cx,
                            cy,
                            th_r,
                            a0 + (a1 - a0) * f0,
                            a0 + (a1 - a0) * f1,
                            th_w,
                            rgba(str(th["color"]), 0.72),
                        )

            # Active progress arc
            if frac > 0.002:
                _draw_thick_arc_pillow(
                    tdraw,
                    cx,
                    cy,
                    rad,
                    a0,
                    a0 + (a1 - a0) * frac,
                    thick,
                    rgba(col, 0.96),
                )

            if needle:
                ang = math.radians(a0 + (a1 - a0) * frac)
                nx = cx + (rad - thick * 0.3) * math.cos(ang)
                ny = cy + (rad - thick * 0.3) * math.sin(ang)
                tdraw.line([(cx, cy), (nx, ny)], fill=rgba(ink_hex, 0.92), width=max(2, int(round(2.4 * s))))
                pr = max(4.0 * s, rad * 0.08)
                tdraw.ellipse([cx - pr, cy - pr, cx + pr, cy + pr], fill=rgba(col, 1.0), outline=rgba(ink_hex, 0.8), width=max(1, int(round(1.2 * s))))

            val_txt = _format_gauge_value(val, prefix, unit, prec)
            f_val = load_font(max(12, int(round(rad * 0.34))), bold=True, mono=True)
            tdraw.text((cx, cy + (rad * 0.26 if needle else 0.0)), val_txt, fill=rgba(col if not is_rev else ink_hex, 0.98), font=f_val, anchor="mm")

            sub_lbl = str(it.get("label", "")).strip()
            if sub_lbl and (n_it > 1 or sub_lbl != title):
                f_sub = load_font(max(9, int(round(11.0 * fscale * s))), bold=True)
                tdraw.text((cx, cy + rad * 0.62), sub_lbl, fill=rgba(muted_hex, 0.88), font=f_sub, anchor="mm")

            # Min / Max endpoint ticks
            f_end = load_font(max(8, int(round(9.5 * fscale * s))))
            for end_v, ang_d in ((vmin, a0), (vmax, a1)):
                ea = math.radians(ang_d)
                ex = cx + (rad + thick * 0.1) * math.cos(ea)
                ey = cy + (rad + thick * 0.1) * math.sin(ea) + thick * 0.72 + 8.0 * s
                tdraw.text((ex, ey), _format_gauge_value(end_v, "", "", 0 if abs(end_v - round(end_v)) < 1e-6 else 1), fill=rgba(muted_hex, 0.78), font=f_end, anchor="mm")
        return

    # Linear bar gauge (`mode == "bar"`)
    n_it = len(items)
    avail_w = max(80.0 * s, w - pad_x * 2)
    avail_h = max(60.0 * s, h - cur_y - 16.0 * s)

    if orient == "h":
        row_h = min(52.0 * s, avail_h / max(1, n_it))
        bar_h = max(12.0 * s, min(24.0 * s, row_h * 0.56))
        f_lbl = load_font(max(9, int(round(11.5 * fscale * s))), bold=True)
        f_val = load_font(max(10, int(round(12.0 * fscale * s))), bold=True, mono=True)
        has_ic = any(bool(it.get("icon_id") and merged_icons.get(it["icon_id"])) for it in items)
        lbl_col_w = min(avail_w * 0.28, (96.0 if has_ic else 74.0) * fscale * s)
        val_col_w = min(avail_w * 0.22, 64.0 * fscale * s)
        bar_x0 = pad_x + lbl_col_w + 8.0 * s
        bar_w = max(40.0 * s, avail_w - lbl_col_w - val_col_w - 16.0 * s)
        start_y = cur_y + max(0.0, (avail_h - row_h * n_it) * 0.5)

        for idx, it in enumerate(items):
            ry = start_y + (idx + 0.5) * row_h
            val = float(it.get("value", 0.0))
            frac = max(0.0, min(1.0, (val - vmin) / span_v))
            col = str(it.get("color") or accent_hex)
            lbl = str(it.get("label", ""))

            tx_lbl = pad_x
            ic_id = it.get("icon_id")
            if ic_id and merged_icons.get(ic_id) and base_img is not None:
                draw_icon_on_pillow(base_img, merged_icons[ic_id], pad_x + 9.0 * s, ry, 7.5 * fscale * s, col)
                tx_lbl += 22.0 * s
            tdraw.text((tx_lbl, ry), lbl, fill=rgba(ink_hex, 0.92), font=f_lbl, anchor="lm")

            by0 = ry - bar_h * 0.5
            by1 = ry + bar_h * 0.5
            if bar_style == "lcd":
                gap_s = max(1.5 * s, bar_w * 0.012)
                seg_w = (bar_w - gap_s * (n_segs - 1)) / n_segs
                lit = int(round(frac * n_segs))
                for si in range(n_segs):
                    sx0 = bar_x0 + si * (seg_w + gap_s)
                    seg_v = vmin + span_v * ((si + 0.5) / n_segs)
                    scol = resolve_gauge_threshold_color(seg_v, thresholds, col) if thresholds else col
                    tdraw.rounded_rectangle(
                        [sx0, by0, sx0 + seg_w, by1],
                        radius=max(1.5 * s, seg_w * 0.2),
                        fill=rgba(scol, 0.94 if si < lit else 0.14),
                    )
            else:
                tdraw.rounded_rectangle([bar_x0, by0, bar_x0 + bar_w, by1], radius=bar_h * 0.3, fill=rgba(muted_hex, 0.16))
                fw = bar_w * frac
                if fw > 1.5 * s:
                    if bar_style == "gradient":
                        n_st = 20
                        for gi in range(n_st):
                            gx0 = bar_x0 + fw * (gi / n_st)
                            gx1 = bar_x0 + fw * ((gi + 1) / n_st) + 0.8
                            gv = vmin + span_v * (frac * (gi + 0.5) / n_st)
                            gcol = resolve_gauge_threshold_color(gv, thresholds, col) if thresholds else mix_hex(lighten_hex(col, 0.18), col, gi / n_st)
                            tdraw.rectangle([gx0, by0, gx1, by1], fill=rgba(gcol, 0.92))
                    else:
                        tdraw.rounded_rectangle([bar_x0, by0, bar_x0 + fw, by1], radius=bar_h * 0.3, fill=rgba(col, 0.92))

            val_txt = _format_gauge_value(val, prefix, unit, prec)
            tdraw.text((w - pad_x, ry), val_txt, fill=rgba(col if not is_rev else ink_hex, 0.96), font=f_val, anchor="rm")
    else:
        # Vertical bar gauge
        col_slot = avail_w / max(1, n_it)
        bar_w = max(14.0 * s, min(42.0 * s, col_slot * 0.48))
        bar_y0 = cur_y + 22.0 * s
        bar_h = max(40.0 * s, avail_h - 46.0 * s)
        f_lbl = load_font(max(9, int(round(11.0 * fscale * s))), bold=True)
        f_val = load_font(max(9, int(round(11.5 * fscale * s))), bold=True, mono=True)
        for idx, it in enumerate(items):
            cx = pad_x + (idx + 0.5) * col_slot
            val = float(it.get("value", 0.0))
            frac = max(0.0, min(1.0, (val - vmin) / span_v))
            col = str(it.get("color") or accent_hex)
            bx0 = cx - bar_w * 0.5
            bx1 = cx + bar_w * 0.5
            if bar_style == "lcd":
                gap_s = max(1.5 * s, bar_h * 0.015)
                seg_h = (bar_h - gap_s * (n_segs - 1)) / n_segs
                lit = int(round(frac * n_segs))
                for si in range(n_segs):
                    sy1 = bar_y0 + bar_h - si * (seg_h + gap_s)
                    sy0 = sy1 - seg_h
                    seg_v = vmin + span_v * ((si + 0.5) / n_segs)
                    scol = resolve_gauge_threshold_color(seg_v, thresholds, col) if thresholds else col
                    tdraw.rounded_rectangle([bx0, sy0, bx1, sy1], radius=max(1.5 * s, seg_h * 0.2), fill=rgba(scol, 0.94 if si < lit else 0.14))
            else:
                tdraw.rounded_rectangle([bx0, bar_y0, bx1, bar_y0 + bar_h], radius=bar_w * 0.25, fill=rgba(muted_hex, 0.16))
                fh = bar_h * frac
                if fh > 1.5 * s:
                    tdraw.rounded_rectangle([bx0, bar_y0 + bar_h - fh, bx1, bar_y0 + bar_h], radius=bar_w * 0.25, fill=rgba(col, 0.92))
            tdraw.text((cx, bar_y0 - 8.0 * s), _format_gauge_value(val, prefix, unit, prec), fill=rgba(col, 0.96), font=f_val, anchor="mb")
            tdraw.text((cx, bar_y0 + bar_h + 12.0 * s), str(it.get("label", "")), fill=rgba(ink_hex, 0.9), font=f_lbl, anchor="mt")


def _svg_arc_path(cx: float, cy: float, r: float, a0_deg: float, a1_deg: float) -> str:
    span = a1_deg - a0_deg
    if abs(span) < 0.2:
        return ""
    rad0 = math.radians(a0_deg)
    rad1 = math.radians(a1_deg)
    x0, y0 = cx + r * math.cos(rad0), cy + r * math.sin(rad0)
    x1, y1 = cx + r * math.cos(rad1), cy + r * math.sin(rad1)
    large = 1 if abs(span) > 180 else 0
    sweep = 1 if span >= 0 else 0
    return f"M {x0:.2f} {y0:.2f} A {r:.2f} {r:.2f} 0 {large} {sweep} {x1:.2f} {y1:.2f}"


def _render_gauge_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    is_rev = cs["variant"] == "reverse"
    ink = cs["reverse_ink"] if is_rev else cs["text"]
    muted = cs["reverse_ink"] if is_rev else cs["muted"]
    accent = cs["accent"]
    fscale = float(cs.get("font_scale", 1.0))
    font_fam = cs["font"]

    items = cell.get("items") or []
    if not items:
        return []
    vmin = float(cell.get("min", 0.0))
    vmax = float(cell.get("max", 100.0))
    span_v = max(1e-9, vmax - vmin)
    mode = str(cell.get("mode", "radial"))
    bar_style = str(cell.get("bar_style", "gradient"))
    n_segs = max(6, int(cell.get("segments", 24)))
    thresholds = cell.get("thresholds") or []
    a0 = float(cell.get("start_angle", 150.0))
    a1 = float(cell.get("end_angle", 390.0))
    unit = str(cell.get("unit", ""))
    prefix = str(cell.get("prefix", ""))
    prec = cell.get("precision")
    merged_icons = cell.get("icons") or {}

    parts: list[str] = []
    pad_x = 18.0
    cur_y = ry + 14.0
    title = str(cell.get("label", "")).strip()
    if title:
        parts.append(
            f'<text x="{rx + pad_x:.1f}" y="{cur_y + 12:.1f}" fill="{ink if is_rev else accent}" '
            f'font-family="{html.escape(font_fam)}" font-size="{13.5 * fscale:.1f}" font-weight="700">'
            f"{html.escape(title)}</text>"
        )
        cur_y += 24.0 * fscale

    if mode == "radial":
        n_it = len(items)
        slot_w = (rw - pad_x * 2) / max(1, n_it)
        avail_h = max(60.0, (ry + rh) - cur_y - 16.0)
        for idx, it in enumerate(items):
            cx = rx + pad_x + (idx + 0.5) * slot_w
            cy = cur_y + avail_h * 0.55
            rad = max(24.0, min(slot_w * 0.42, avail_h * 0.48))
            thick = max(7.0, rad * 0.22)
            val = float(it.get("value", 0.0))
            frac = max(0.0, min(1.0, (val - vmin) / span_v))
            col = str(it.get("color") or accent)
            p_bg = _svg_arc_path(cx, cy, rad, a0, a1)
            parts.append(f'<path d="{p_bg}" fill="none" stroke="{muted}" stroke-opacity="0.20" stroke-width="{thick:.1f}" stroke-linecap="round"/>')
            if frac > 0.002:
                p_fg = _svg_arc_path(cx, cy, rad, a0, a0 + (a1 - a0) * frac)
                parts.append(f'<path d="{p_fg}" fill="none" stroke="{col}" stroke-opacity="0.96" stroke-width="{thick:.1f}" stroke-linecap="round"/>')
            val_txt = _format_gauge_value(val, prefix, unit, prec)
            parts.append(
                f'<text x="{cx:.1f}" y="{cy + 6:.1f}" text-anchor="middle" fill="{col}" '
                f'font-family="{html.escape(MONOSPACE_STACK)}" font-size="{rad * 0.34:.1f}" font-weight="700">'
                f"{html.escape(val_txt)}</text>"
            )
    else:
        n_it = len(items)
        avail_w = max(80.0, rw - pad_x * 2)
        avail_h = max(60.0, (ry + rh) - cur_y - 16.0)
        row_h = min(52.0, avail_h / max(1, n_it))
        bar_h = max(12.0, min(24.0, row_h * 0.56))
        lbl_col_w = min(avail_w * 0.28, 90.0 * fscale)
        val_col_w = min(avail_w * 0.22, 62.0 * fscale)
        bar_x0 = rx + pad_x + lbl_col_w + 8.0
        bar_w = max(40.0, avail_w - lbl_col_w - val_col_w - 16.0)
        start_y = cur_y + max(0.0, (avail_h - row_h * n_it) * 0.5)
        for idx, it in enumerate(items):
            cy = start_y + (idx + 0.5) * row_h
            val = float(it.get("value", 0.0))
            frac = max(0.0, min(1.0, (val - vmin) / span_v))
            col = str(it.get("color") or accent)
            tx_lbl = rx + pad_x
            ic_id = it.get("icon_id")
            if ic_id and merged_icons.get(ic_id):
                parts.append(render_icon_svg_markup(merged_icons[ic_id], rx + pad_x + 9.0, cy, 7.5 * fscale, col))
                tx_lbl += 22.0
            parts.append(
                f'<text x="{tx_lbl:.1f}" y="{cy + 4:.1f}" fill="{ink}" font-family="{html.escape(font_fam)}" '
                f'font-size="{11.5 * fscale:.1f}" font-weight="700">{html.escape(str(it.get("label", "")))}</text>'
            )
            by0 = cy - bar_h * 0.5
            if bar_style == "lcd":
                gap_s = max(1.5, bar_w * 0.012)
                seg_w = (bar_w - gap_s * (n_segs - 1)) / n_segs
                lit = int(round(frac * n_segs))
                for si in range(n_segs):
                    sx0 = bar_x0 + si * (seg_w + gap_s)
                    seg_v = vmin + span_v * ((si + 0.5) / n_segs)
                    scol = resolve_gauge_threshold_color(seg_v, thresholds, col) if thresholds else col
                    op = 0.94 if si < lit else 0.14
                    parts.append(f'<rect x="{sx0:.1f}" y="{by0:.1f}" width="{seg_w:.1f}" height="{bar_h:.1f}" rx="2" fill="{scol}" fill-opacity="{op}"/>')
            else:
                parts.append(f'<rect x="{bar_x0:.1f}" y="{by0:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="{bar_h * 0.3:.1f}" fill="{muted}" fill-opacity="0.16"/>')
                parts.append(f'<rect x="{bar_x0:.1f}" y="{by0:.1f}" width="{bar_w * frac:.1f}" height="{bar_h:.1f}" rx="{bar_h * 0.3:.1f}" fill="{col}" fill-opacity="0.92"/>')
            val_txt = _format_gauge_value(val, prefix, unit, prec)
            parts.append(
                f'<text x="{rx + rw - pad_x:.1f}" y="{cy + 4:.1f}" text-anchor="end" fill="{col}" '
                f'font-family="{html.escape(MONOSPACE_STACK)}" font-size="{12.0 * fscale:.1f}" font-weight="700">'
                f"{html.escape(val_txt)}</text>"
            )
    return parts


def _render_gauge_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    del helpers
    ansi = bool(colors.get("reset"))
    rst = colors.get("reset", "")
    out: list[str] = []
    title = str(cell.get("label", "")).strip()
    if title:
        out.append(_ansi_fg("#38bdf8", ansi, bold=True) + title[:inner_w] + rst)

    vmin = float(cell.get("min", 0.0))
    vmax = float(cell.get("max", 100.0))
    span_v = max(1e-9, vmax - vmin)
    unit = str(cell.get("unit", ""))
    prefix = str(cell.get("prefix", ""))
    prec = cell.get("precision")
    bar_style = str(cell.get("bar_style", "gradient"))
    items = cell.get("items") or []

    lbl_w = min(14, max((len(str(it.get("label", ""))) for it in items), default=6))
    bar_w = max(8, inner_w - lbl_w - 14)
    fill_ch = "▮" if bar_style == "lcd" else "█"
    empty_ch = "▯" if bar_style == "lcd" else "░"

    for it in items[: max(1, inner_h - len(out))]:
        val = float(it.get("value", 0.0))
        frac = max(0.0, min(1.0, (val - vmin) / span_v))
        lit = int(round(frac * bar_w))
        col = str(it.get("color") or "#38bdf8")
        lbl = str(it.get("label", ""))[:lbl_w].ljust(lbl_w)
        val_txt = _format_gauge_value(val, prefix, unit, prec).rjust(8)
        bar_str = _ansi_fg(col, ansi) + (fill_ch * lit) + _ansi_fg("#475569", ansi) + (empty_ch * (bar_w - lit)) + rst
        out.append(f"{lbl} {bar_str} {_ansi_fg(col, ansi, bold=True)}{val_txt}{rst}")

    while len(out) < inner_h:
        out.append("")
    return out[:inner_h]


register_chart_renderers(
    "gauge",
    pillow=_render_gauge_pillow,
    svg=_render_gauge_svg,
    tui=_render_gauge_tui,
)
