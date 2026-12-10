from __future__ import annotations

import html
import time
import uuid
from contextlib import contextmanager
from typing import Any, Iterator, Mapping, Sequence

from ..icon import Icon, draw_icon_on_pillow, render_icon_svg_markup
from .base import register_chart_renderers, sanitize_link_url
from ..theme import resolve_cell_style
from ._common import hex_to_rgb
from .families import Scene

_SERVICE_PALETTE = [
    "#38bdf8",
    "#a855f7",
    "#10b981",
    "#f59e0b",
    "#ec4899",
    "#6366f1",
    "#14b8a6",
    "#f97316",
]

_STATUS_COLORS = {
    "ok": "#22c55e",
    "warn": "#f59e0b",
    "warning": "#f59e0b",
    "error": "#ef4444",
    "err": "#ef4444",
    "crit": "#ef4444",
}


def _sanitize_link(link: str | None) -> str | None:
    return sanitize_link_url(link)


def _fmt_dur(val: float, unit: str) -> str:
    if abs(val) < 1e-9:
        s = "0"
    elif abs(val) >= 100 or abs(val - round(val)) < 1e-4:
        s = f"{val:.0f}"
    elif abs(val) >= 10:
        s = f"{val:.1f}"
    else:
        s = f"{val:.2f}"
    u = unit.strip()
    return f"{s} {u}" if u else s


class Traces(Scene):
    """Hierarchical trace waterfall visualization (`fx.traces()` / `fx.waterfall()`).

    Displays nested parent/child spans with timing bars, service colors,
    clickable external links, descriptions, self-time breakdown, and critical-path
    highlighting.
    """

    kind = "traces"

    def __init__(
        self,
        spans: Any = None,
        *,
        unit: str = "ms",
        critical_path: bool = True,
        show_duration: bool = True,
        show_service: bool = True,
        card_title: str = "",
        label: str = "",
        color: str | None = None,
        description: str = "",
        **figure_kwargs: Any,
    ) -> None:
        super().__init__(
            label=card_title or label,
            color=color,
            description=description,
            **figure_kwargs,
        )
        self.unit: str = str(unit)
        self.critical_path: bool = bool(critical_path)
        self.show_duration: bool = bool(show_duration)
        self.show_service: bool = bool(show_service)
        self._spans: list[dict[str, Any]] = []
        self._span_index: dict[str, dict[str, Any]] = {}
        self._icons_reg: dict[str, Icon] = {}
        self._record_t0: float | None = None
        self._record_stack: list[str] = []

        if spans is not None:
            self._ingest_spans(spans)

    @property
    def is_dynamic(self) -> bool:
        return False

    def _register_icon(self, icon: Any) -> str | None:
        if icon is None:
            return None
        if isinstance(icon, Icon):
            ic = icon
        elif isinstance(icon, str) and icon.strip():
            ic = Icon.lucide(icon.strip(), force_color=True)
        else:
            return None
        self._icons_reg[ic.id] = ic
        return ic.id

    def _ingest_spans(self, spans: Any) -> None:
        # Duck-type fx.Tree / fx.Graph objects
        if hasattr(spans, "nodes") and hasattr(spans, "edges") and not isinstance(spans, (list, tuple, dict)):
            from ..graph import Tree

            parent_map: dict[str, str | None] = {}
            if isinstance(spans, Tree):
                for nd in spans.nodes:
                    parent_map[nd.id] = spans.parent(nd.id)
            else:
                for ed in spans.edges:
                    parent_map.setdefault(ed.target, ed.source)

            for idx, nd in enumerate(spans.nodes):
                val = getattr(nd, "value", None)
                det = val if isinstance(val, Mapping) else (getattr(nd, "metadata", None) or getattr(nd, "details", None) or {})
                start = float(det.get("start", idx * 10.0))
                dur = float(det.get("duration", 20.0))
                svc = str(det.get("service", getattr(nd, "zone", None) or "default"))
                desc = str(det.get("description", getattr(nd, "subtitle", "") or ""))
                link = det.get("link") or det.get("url")
                self.span(
                    nd.id,
                    nd.label,
                    start=start,
                    duration=dur,
                    parent=parent_map.get(nd.id),
                    service=svc,
                    description=desc,
                    link=str(link) if link else None,
                    status=str(getattr(nd, "status", None) or "ok"),
                    color=getattr(nd, "color", None),
                    icon=getattr(nd, "icon", None),
                )
            return

        if isinstance(spans, Mapping):
            spans = [spans]
        for idx, item in enumerate(spans):
            if not isinstance(item, Mapping):
                continue
            sid = str(item.get("id") or f"sp_{len(self._spans)}_{idx}")
            name = str(item.get("name") or item.get("label") or sid)
            self.span(
                sid,
                name,
                start=float(item.get("start", 0.0)),
                duration=float(item.get("duration", 0.0)),
                parent=str(item["parent"]) if item.get("parent") is not None else None,
                service=str(item.get("service", "")),
                description=str(item.get("description", "")),
                link=item.get("link") or item.get("url"),
                status=str(item.get("status", "ok")),
                color=item.get("color"),
                icon=item.get("icon"),
                tags=item.get("tags"),
            )

    def span(
        self,
        span_id: str,
        name: str | None = None,
        *,
        start: float = 0.0,
        duration: float = 0.0,
        parent: str | None = None,
        service: str = "",
        description: str = "",
        link: str | None = None,
        status: str = "ok",
        color: str | None = None,
        icon: Icon | str | None = None,
        tags: Mapping[str, Any] | None = None,
    ) -> Traces:
        """Add or update a trace span with optional parent, description, and clickable URL link."""
        sid = str(span_id).strip()
        if not sid:
            raise ValueError("Traces.span() requires a non-empty `span_id`.")
        st_norm = str(status or "ok").strip().lower()
        if st_norm in ("warning",):
            st_norm = "warn"
        elif st_norm in ("err", "crit", "critical", "failed", "fail"):
            st_norm = "error"
        elif st_norm not in ("ok", "warn", "error"):
            st_norm = "ok"

        entry: dict[str, Any] = {
            "id": sid,
            "name": str(name if name is not None else sid),
            "start": max(0.0, float(start)),
            "duration": max(0.0, float(duration)),
            "parent": str(parent).strip() if parent is not None and str(parent).strip() else None,
            "service": str(service or "default").strip() or "default",
            "description": str(description or "").strip(),
            "link": _sanitize_link(link),
            "status": st_norm,
            "color": str(color) if color is not None else None,
            "icon_id": self._register_icon(icon),
            "tags": {str(k): str(v) for k, v in (tags or {}).items()},
        }
        if sid in self._span_index:
            idx = self._spans.index(self._span_index[sid])
            self._spans[idx] = entry
        else:
            self._spans.append(entry)
        self._span_index[sid] = entry
        return self

    @contextmanager
    def record(
        self,
        name: str,
        *,
        service: str = "python",
        description: str = "",
        link: str | None = None,
        color: str | None = None,
        icon: Icon | str | None = None,
        tags: Mapping[str, Any] | None = None,
    ) -> Iterator[str]:
        """Context manager that measures real Python execution time and nests spans automatically."""
        unit_scale = 1000.0
        u = self.unit.strip().lower()
        if u in ("s", "sec", "seconds"):
            unit_scale = 1.0
        elif u in ("us", "µs", "microseconds"):
            unit_scale = 1_000_000.0

        now = time.perf_counter()
        if self._record_t0 is None:
            self._record_t0 = now
        start_rel = (now - self._record_t0) * unit_scale
        parent_id = self._record_stack[-1] if self._record_stack else None
        sid = f"rec_{len(self._spans)}_{uuid.uuid4().hex[:5]}"

        # Reserve slot in preorder
        self.span(
            sid,
            name,
            start=start_rel,
            duration=0.0,
            parent=parent_id,
            service=service,
            description=description,
            link=link,
            color=color,
            icon=icon,
            tags=tags,
        )
        self._record_stack.append(sid)
        status = "ok"
        try:
            yield sid
        except Exception as exc:
            status = "error"
            if not description:
                description = f"{type(exc).__name__}: {exc}"
            raise
        finally:
            self._record_stack.pop()
            end_rel = (time.perf_counter() - self._record_t0) * unit_scale
            dur = max(0.001, end_rel - start_rel)
            sp = self._span_index[sid]
            sp["duration"] = dur
            sp["status"] = status
            if description:
                sp["description"] = description

    def traces(self, spans: Any = None, **kwargs: Any) -> Traces:
        """Append spans onto an existing `Traces` grid slot."""
        if spans is not None:
            self._ingest_spans(spans)
        if "unit" in kwargs and kwargs["unit"] is not None:
            self.unit = str(kwargs["unit"])
        return self

    def _compile_spans(self) -> tuple[list[dict[str, Any]], list[dict[str, str]], float, float]:
        if not self._spans:
            return [], [], 0.0, 1.0

        by_id = {sp["id"]: sp for sp in self._spans}
        children: dict[str, list[str]] = {sp["id"]: [] for sp in self._spans}
        roots: list[str] = []
        for sp in self._spans:
            p = sp["parent"]
            if p and p in by_id and p != sp["id"]:
                children[p].append(sp["id"])
            else:
                roots.append(sp["id"])

        # Order siblings chronologically by start time
        for cid_list in children.values():
            cid_list.sort(key=lambda sid: (by_id[sid]["start"], -by_id[sid]["duration"]))
        roots.sort(key=lambda sid: (by_id[sid]["start"], -by_id[sid]["duration"]))

        # Assign stable service colors
        svc_colors: dict[str, str] = {}
        for sp in self._spans:
            svc = sp["service"]
            if svc not in svc_colors:
                svc_colors[svc] = sp["color"] or _SERVICE_PALETTE[len(svc_colors) % len(_SERVICE_PALETTE)]

        # Compute exclusive self_time via merged child intervals
        self_times: dict[str, float] = {}
        for sp in self._spans:
            sid = sp["id"]
            s0 = sp["start"]
            s1 = s0 + sp["duration"]
            c_intervals: list[tuple[float, float]] = []
            for cid in children[sid]:
                csp = by_id[cid]
                cs0 = max(s0, csp["start"])
                cs1 = min(s1, csp["start"] + csp["duration"])
                if cs1 > cs0:
                    c_intervals.append((cs0, cs1))
            c_intervals.sort()
            covered = 0.0
            cur_s, cur_e = 0.0, 0.0
            for a, b in c_intervals:
                if covered == 0.0 and cur_e == 0.0:
                    cur_s, cur_e = a, b
                elif a <= cur_e:
                    cur_e = max(cur_e, b)
                else:
                    covered += cur_e - cur_s
                    cur_s, cur_e = a, b
            if c_intervals:
                covered += cur_e - cur_s
            self_times[sid] = max(0.0, sp["duration"] - covered)

        # Compute critical path (root-to-leaf path maximizing duration along active branch)
        critical_ids: set[str] = set()
        if self.critical_path and roots:
            memo_best: dict[str, tuple[float, list[str]]] = {}

            def _best_path(uid: str) -> tuple[float, list[str]]:
                if uid in memo_best:
                    return memo_best[uid]
                ch = children[uid]
                if not ch:
                    res = (by_id[uid]["duration"], [uid])
                    memo_best[uid] = res
                    return res
                best_child_dur = -1.0
                best_child_path: list[str] = []
                for cid in ch:
                    cd, cp = _best_path(cid)
                    if cd > best_child_dur:
                        best_child_dur = cd
                        best_child_path = cp
                res = (self_times[uid] + best_child_dur, [uid] + best_child_path)
                memo_best[uid] = res
                return res

            best_root_path: list[str] = []
            best_root_dur = -1.0
            for rid in roots:
                rd, rp = _best_path(rid)
                if rd > best_root_dur:
                    best_root_dur = rd
                    best_root_path = rp
            critical_ids = set(best_root_path)

        # Flatten in DFS preorder
        ordered: list[dict[str, Any]] = []
        visited: set[str] = set()

        def _dfs(uid: str, depth: int) -> None:
            if uid in visited:
                return
            visited.add(uid)
            sp = by_id[uid]
            ch = children[uid]
            ordered.append(
                {
                    "id": sp["id"],
                    "name": sp["name"],
                    "parent": sp["parent"] if sp["parent"] in by_id else None,
                    "depth": depth,
                    "has_children": len(ch) > 0,
                    "start": sp["start"],
                    "duration": sp["duration"],
                    "self_time": self_times[uid],
                    "service": sp["service"],
                    "description": sp["description"],
                    "link": sp["link"],
                    "status": sp["status"],
                    "color": sp["color"] or svc_colors[sp["service"]],
                    "icon_id": sp["icon_id"],
                    "on_critical_path": uid in critical_ids,
                    "tags": dict(sp["tags"]),
                }
            )
            for cid in ch:
                _dfs(cid, depth + 1)

        for rid in roots:
            _dfs(rid, 0)
        for sp in self._spans:
            if sp["id"] not in visited:
                _dfs(sp["id"], 0)

        t_min = min(sp["start"] for sp in ordered)
        t_max = max(sp["start"] + sp["duration"] for sp in ordered)
        if t_max <= t_min:
            t_max = t_min + 1.0

        svc_legend = [{"label": svc, "color": col} for svc, col in svc_colors.items()]
        return ordered, svc_legend, t_min, t_max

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
        ordered, svc_legend, t_min, t_max = self._compile_spans()
        icons_dict = {ic_id: ic.to_dict() for ic_id, ic in self._icons_reg.items()}
        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "unit": self.unit,
            "critical_path": self.critical_path,
            "show_duration": self.show_duration,
            "show_service": self.show_service,
            "label": self.label,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": res,
            "description": self.description,
            "dynamic": False,
            "icons": icons_dict,
            "spans": ordered,
            "service_legend": svc_legend,
            "t_min": t_min,
            "t_max": t_max,
        }


def traces(
    spans: Any = None,
    *,
    unit: str = "ms",
    critical_path: bool = True,
    show_duration: bool = True,
    show_service: bool = True,
    card_title: str = "",
    label: str = "",
    color: str | None = None,
    description: str = "",
    **figure_kwargs: Any,
) -> Traces:
    """Create a standalone hierarchical trace waterfall visualization (`fx.Traces`)."""
    return Traces(
        spans,
        unit=unit,
        critical_path=critical_path,
        show_duration=show_duration,
        show_service=show_service,
        card_title=card_title,
        label=label,
        color=color,
        description=description,
        **figure_kwargs,
    )


def waterfall(
    spans: Any = None,
    *,
    unit: str = "ms",
    critical_path: bool = True,
    show_duration: bool = True,
    show_service: bool = True,
    card_title: str = "",
    label: str = "",
    color: str | None = None,
    description: str = "",
    **figure_kwargs: Any,
) -> Traces:
    """Alias of `fx.traces()` for hierarchical timing waterfalls."""
    return traces(
        spans,
        unit=unit,
        critical_path=critical_path,
        show_duration=show_duration,
        show_service=show_service,
        card_title=card_title,
        label=label,
        color=color,
        description=description,
        **figure_kwargs,
    )


# ---------------------------------------------------------------------------
# Headless Pillow, SVG & Terminal Renderers
# ---------------------------------------------------------------------------


def _draw_traces_pillow(
    tdraw: Any,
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
    is_rev = cs.get("variant") == "reverse"
    txt_col = cs["reverse_ink"] if is_rev else cs["text"]
    muted_col = cs["reverse_ink"] if is_rev else cs["muted"]
    icons_map = cell.get("icons") or {}

    f_title = load_font(int(round(14 * fscale * s)), bold=True)
    f_row = load_font(int(round(10 * fscale * s)), bold=False)
    f_row_b = load_font(int(round(10 * fscale * s)), bold=True)
    f_small = load_font(int(round(9 * fscale * s)), bold=False)

    pad_x = 16.0 * s
    cur_y = 12.0 * s
    title = str(cell.get("label") or "").strip()
    if title:
        tdraw.text((pad_x, cur_y), title, fill=rgba(txt_col, 0.96), font=f_title)
        cur_y += 22.0 * s

    svc_legend = cell.get("service_legend") or []
    if svc_legend:
        lx = pad_x
        for item in svc_legend[:8]:
            col = str(item.get("color") or "#38bdf8")
            lbl = str(item.get("label") or "")
            tdraw.rounded_rectangle(
                [lx, cur_y + 2 * s, lx + 9 * s, cur_y + 11 * s],
                radius=2 * s,
                fill=rgba(col, 0.95),
            )
            tdraw.text((lx + 13 * s, cur_y), lbl, fill=rgba(muted_col, 0.9), font=f_small)
            lx += (len(lbl) * 6.2 + 26) * s
            if lx > w - 80 * s:
                break
        cur_y += 18.0 * s

    spans = cell.get("spans") or []
    if not spans:
        return

    unit = str(cell.get("unit") or "ms")
    t_min = float(cell.get("t_min", 0.0))
    t_max = float(cell.get("t_max", 1.0))
    t_span = max(1e-9, t_max - t_min)

    tree_w = max(140.0 * s, min(260.0 * s, w * 0.36))
    tl_x0 = pad_x + tree_w + 10.0 * s
    tl_x1 = w - pad_x
    tl_w = max(40.0 * s, tl_x1 - tl_x0)

    for k in range(5):
        frac = k / 4.0
        gx = tl_x0 + frac * tl_w
        tv = t_min + frac * t_span
        tdraw.line([(gx, cur_y + 14 * s), (gx, h - 10 * s)], fill=rgba(muted_col, 0.18), width=max(1, int(round(s))))
        if k == 4:
            tdraw.text((gx - 2 * s, cur_y), _fmt_dur(tv, unit), fill=rgba(muted_col, 0.85), font=f_small, anchor="ra")
        else:
            tdraw.text((gx + 2 * s, cur_y), _fmt_dur(tv, unit), fill=rgba(muted_col, 0.85), font=f_small)
    cur_y += 18.0 * s

    tdraw.line([(tl_x0 - 6 * s, cur_y - 4 * s), (tl_x0 - 6 * s, h - 10 * s)], fill=rgba(muted_col, 0.32), width=max(1, int(round(s))))

    avail_h = max(30.0 * s, h - 12.0 * s - cur_y)
    row_h = max(18.0 * s, min(28.0 * s, avail_h / max(1, len(spans))))
    bar_h = max(9.0 * s, row_h * 0.56)

    for idx, sp in enumerate(spans):
        y0 = cur_y + idx * row_h
        if y0 + row_h > h - 6 * s:
            break
        yc = y0 + row_h * 0.5

        if idx % 2 == 1:
            tdraw.rectangle(
                [pad_x - 4 * s, y0, tl_x1 + 4 * s, y0 + row_h],
                fill=(255, 255, 255, 10) if not is_rev else (0, 0, 0, 12),
            )

        depth = int(sp.get("depth", 0))
        indent = pad_x + depth * 14.0 * s
        if depth > 0:
            tdraw.line([(indent - 7 * s, y0), (indent - 7 * s, yc)], fill=rgba(muted_col, 0.42), width=max(1, int(round(s))))
            tdraw.line([(indent - 7 * s, yc), (indent - 2 * s, yc)], fill=rgba(muted_col, 0.42), width=max(1, int(round(s))))

        tx = indent
        if sp.get("has_children"):
            tdraw.polygon(
                [(tx, yc - 2.5 * s), (tx + 6 * s, yc - 2.5 * s), (tx + 3 * s, yc + 2.5 * s)],
                fill=rgba(muted_col, 0.9),
            )
            tx += 10 * s
        else:
            tx += 4 * s

        ic_id = sp.get("icon_id")
        if ic_id and ic_id in icons_map:
            draw_icon_on_pillow(base_img, icons_map[ic_id], tx + 5 * s, yc, 5.5 * fscale * s, str(sp.get("color") or "#38bdf8"))
            tx += 14 * s

        st = str(sp.get("status") or "ok")
        if st in ("warn", "error"):
            sc = _STATUS_COLORS.get(st, "#ef4444")
            tdraw.ellipse([tx, yc - 3 * s, tx + 6 * s, yc + 3 * s], fill=rgba(sc, 0.95))
            tx += 9 * s

        name_txt = str(sp.get("name") or sp.get("id") or "")
        max_chars = max(8, int((tl_x0 - 12 * s - tx) / (6.0 * s)))
        if len(name_txt) > max_chars:
            name_txt = name_txt[: max_chars - 1] + "..."
        tdraw.text(
            (tx, yc - 5.5 * s),
            name_txt,
            fill=rgba(txt_col, 0.95),
            font=f_row_b if sp.get("has_children") else f_row,
        )

        s_start = float(sp.get("start", 0.0))
        s_dur = float(sp.get("duration", 0.0))
        bx0 = tl_x0 + ((s_start - t_min) / t_span) * tl_w
        bx1 = max(bx0 + 3.0 * s, tl_x0 + ((s_start + s_dur - t_min) / t_span) * tl_w)
        col_hex = "#ef4444" if st == "error" else str(sp.get("color") or "#38bdf8")
        is_crit = bool(sp.get("on_critical_path")) and bool(cell.get("critical_path", True))
        tdraw.rounded_rectangle(
            [bx0, yc - bar_h * 0.5, bx1, yc + bar_h * 0.5],
            radius=3.5 * s,
            fill=rgba(col_hex, 0.9),
            outline=rgba("#facc15", 0.98) if is_crit else None,
            width=max(1, int(round(1.6 * s))) if is_crit else 0,
        )

        if cell.get("show_duration", True):
            d_lbl = _fmt_dur(s_dur, unit)
            if bx1 + 42 * s < tl_x1:
                tdraw.text((bx1 + 5 * s, yc - 5 * s), d_lbl, fill=rgba(muted_col, 0.9), font=f_small)
            elif bx1 - bx0 > 38 * s:
                tdraw.text((bx0 + 5 * s, yc - 5 * s), d_lbl, fill=(15, 23, 42, 240), font=f_small)


def _draw_traces_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    parts: list[str] = []
    is_rev = cs.get("variant") == "reverse"
    txt_col = cs["reverse_ink"] if is_rev else cs["text"]
    muted_col = cs["reverse_ink"] if is_rev else cs["muted"]
    font = html.escape(str(cs.get("font", "Inter, sans-serif")))
    icons_map = cell.get("icons") or {}

    pad_x = 16.0
    cur_y = ry + 24.0
    title = str(cell.get("label") or "").strip()
    if title:
        parts.append(
            f'<text x="{rx + pad_x:.1f}" y="{cur_y:.1f}" fill="{txt_col}" '
            f'font-family="{font}" font-size="14" font-weight="700">{html.escape(title)}</text>'
        )
        cur_y += 18.0

    svc_legend = cell.get("service_legend") or []
    if svc_legend:
        lx = rx + pad_x
        for item in svc_legend[:8]:
            col = str(item.get("color") or "#38bdf8")
            lbl = str(item.get("label") or "")
            parts.append(f'<rect x="{lx:.1f}" y="{cur_y - 7:.1f}" width="9" height="9" rx="2" fill="{col}"/>')
            parts.append(
                f'<text x="{lx + 13:.1f}" y="{cur_y + 1:.1f}" fill="{muted_col}" '
                f'font-family="{font}" font-size="9.5">{html.escape(lbl)}</text>'
            )
            lx += len(lbl) * 6.0 + 26.0
        cur_y += 16.0

    spans = cell.get("spans") or []
    if not spans:
        return parts

    unit = str(cell.get("unit") or "ms")
    t_min = float(cell.get("t_min", 0.0))
    t_max = float(cell.get("t_max", 1.0))
    t_span = max(1e-9, t_max - t_min)

    tree_w = max(140.0, min(260.0, rw * 0.36))
    tl_x0 = rx + pad_x + tree_w + 10.0
    tl_x1 = rx + rw - pad_x
    tl_w = max(40.0, tl_x1 - tl_x0)

    for k in range(5):
        frac = k / 4.0
        gx = tl_x0 + frac * tl_w
        tv = t_min + frac * t_span
        parts.append(
            f'<line x1="{gx:.1f}" y1="{cur_y + 6:.1f}" x2="{gx:.1f}" y2="{ry + rh - 10:.1f}" '
            f'stroke="{muted_col}" stroke-opacity="0.18" stroke-width="1"/>'
        )
        parts.append(
            f'<text x="{gx + 2:.1f}" y="{cur_y + 2:.1f}" fill="{muted_col}" '
            f'font-family="{font}" font-size="9">{html.escape(_fmt_dur(tv, unit))}</text>'
        )
    cur_y += 14.0

    avail_h = max(30.0, ry + rh - 12.0 - cur_y)
    row_h = max(18.0, min(28.0, avail_h / max(1, len(spans))))
    bar_h = max(9.0, row_h * 0.56)

    for idx, sp in enumerate(spans):
        y0 = cur_y + idx * row_h
        if y0 + row_h > ry + rh - 6.0:
            break
        yc = y0 + row_h * 0.5
        depth = int(sp.get("depth", 0))
        tx = rx + pad_x + depth * 14.0 + (10.0 if sp.get("has_children") else 4.0)

        ic_id = sp.get("icon_id")
        if ic_id and ic_id in icons_map:
            parts.append(render_icon_svg_markup(icons_map[ic_id], tx + 5.0, yc, 5.5, str(sp.get("color") or "#38bdf8")))
            tx += 14.0

        name_txt = str(sp.get("name") or sp.get("id") or "")
        link = sp.get("link")
        if link:
            parts.append(f'<a href="{html.escape(link)}" target="_blank" rel="noopener noreferrer">')
        parts.append(
            f'<text x="{tx:.1f}" y="{yc + 3.5:.1f}" fill="{txt_col}" '
            f'font-family="{font}" font-size="10" font-weight="{"700" if sp.get("has_children") else "500"}">'
            f'{html.escape(name_txt)}{" ↗" if link else ""}</text>'
        )

        s_start = float(sp.get("start", 0.0))
        s_dur = float(sp.get("duration", 0.0))
        bx0 = tl_x0 + ((s_start - t_min) / t_span) * tl_w
        bx1 = max(bx0 + 3.0, tl_x0 + ((s_start + s_dur - t_min) / t_span) * tl_w)
        col_hex = "#ef4444" if sp.get("status") == "error" else str(sp.get("color") or "#38bdf8")
        is_crit = bool(sp.get("on_critical_path")) and bool(cell.get("critical_path", True))
        stroke_attr = ' stroke="#facc15" stroke-width="1.6"' if is_crit else ""
        parts.append(
            f'<rect x="{bx0:.1f}" y="{yc - bar_h * 0.5:.1f}" width="{bx1 - bx0:.1f}" height="{bar_h:.1f}" '
            f'rx="3.5" fill="{col_hex}" fill-opacity="0.9"{stroke_attr}/>'
        )
        if link:
            parts.append("</a>")
    return parts


def _draw_traces_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    del colors, helpers
    spans = cell.get("spans") or []
    unit = str(cell.get("unit") or "ms")
    t_min = float(cell.get("t_min", 0.0))
    t_max = float(cell.get("t_max", 1.0))
    t_span = max(1e-9, t_max - t_min)
    lines: list[str] = []
    title = str(cell.get("label") or "Traces Waterfall")
    lines.append(title[:inner_w])
    label_w = max(14, min(28, inner_w // 3))
    bar_w = max(10, inner_w - label_w - 11)
    for sp in spans[: max(1, inner_h - 1)]:
        depth = int(sp.get("depth", 0))
        prefix = "  " * depth + ("▼ " if sp.get("has_children") else "├─")
        lbl = (prefix + str(sp.get("name") or sp.get("id")))[:label_w].ljust(label_w)
        s0 = float(sp.get("start", 0.0))
        sd = float(sp.get("duration", 0.0))
        c0 = int(((s0 - t_min) / t_span) * bar_w)
        c1 = max(c0 + 1, int(((s0 + sd - t_min) / t_span) * bar_w))
        row_chars = ["·"] * bar_w
        for ci in range(max(0, c0), min(bar_w, c1)):
            row_chars[ci] = "█"
        dur_s = _fmt_dur(sd, unit).rjust(8)
        lines.append(f"{lbl} {''.join(row_chars)} {dur_s}"[:inner_w])
    while len(lines) < inner_h:
        lines.append("")
    return lines[:inner_h]


register_chart_renderers(
    "traces",
    pillow=_draw_traces_pillow,
    svg=_draw_traces_svg,
    tui=_draw_traces_tui,
)
