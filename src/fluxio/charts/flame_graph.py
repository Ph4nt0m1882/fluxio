from __future__ import annotations

import cProfile
import html
import os
import pstats
from contextlib import contextmanager
from typing import Any, Iterator, Mapping, Sequence

from ..theme import resolve_cell_style
from ._common import mix_hex
from .base import register_chart_renderers, sanitize_link_url
from .families import Scene

_PACKAGE_PALETTE = [
    "#38bdf8",
    "#a855f7",
    "#10b981",
    "#f59e0b",
    "#ec4899",
    "#6366f1",
    "#14b8a6",
    "#f97316",
]

_FLAME_PALETTE = [
    "#f59e0b",
    "#f97316",
    "#fb923c",
    "#ef4444",
    "#ea580c",
    "#fbbf24",
    "#f43f5e",
]


def _infer_package(name: str) -> str:
    s = name.strip()
    if not s:
        return "app"
    for sep in ("::", ".", "/", ":"):
        if sep in s:
            head = s.split(sep, 1)[0].strip()
            if head and not head.startswith("<"):
                return head
    return "app"


def _fmt_val(val: float, unit: str) -> str:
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


def _diff_color(diff: float | None) -> str:
    if diff is None or abs(diff) < 1e-6:
        return "#64748b"
    mag = min(1.0, abs(float(diff)))
    if diff > 0:
        return mix_hex("#64748b", "#ef4444", 0.3 + 0.7 * mag)
    return mix_hex("#64748b", "#22c55e", 0.3 + 0.7 * mag)


class _FlameNode:
    __slots__ = ("name", "package", "self_value", "total_value", "diff", "link", "children")

    def __init__(self, name: str, package: str = "") -> None:
        self.name: str = name
        self.package: str = package or _infer_package(name)
        self.self_value: float = 0.0
        self.total_value: float = 0.0
        self.diff: float | None = None
        self.link: str | None = None
        self.children: dict[str, _FlameNode] = {}


class FlameGraph(Scene):
    """Interactive Flame Graph / Icicle Chart (`fx.FlameGraph` / `fx.flame_graph()`).

    Visualizes hierarchical CPU/memory call stacks with click-to-zoom,
    readable module coloring (`palette='package'`), diff mode (`palette='diff'`),
    clickable source links (`vscode://file/...`), and built-in `with fg.profile():`
    cProfile integration.
    """

    kind = "flame_graph"

    def __init__(
        self,
        stacks: Any = None,
        *,
        direction: str = "icicle",
        palette: str = "package",
        unit: str = "ms",
        min_pct: float = 0.0,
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
        d_norm = str(direction or "icicle").strip().lower()
        self.direction: str = "flame" if d_norm in ("flame", "up", "bottom") else "icicle"
        p_norm = str(palette or "package").strip().lower()
        self.palette: str = p_norm if p_norm in ("package", "flame", "diff") else "package"
        self.unit: str = str(unit)
        self.min_pct: float = max(0.0, float(min_pct))
        self._entries: list[dict[str, Any]] = []

        if stacks is not None:
            self._ingest_stacks(stacks)

    @property
    def is_dynamic(self) -> bool:
        return False

    def add_stack(
        self,
        stack: str | Sequence[str],
        value: float,
        *,
        package: str | None = None,
        diff: float | None = None,
        link: str | None = None,
    ) -> FlameGraph:
        """Add one folded call stack (`'main;train;forward'` or `['main', 'train', 'forward']`)."""
        parts = [p.strip() for p in stack.split(";") if p.strip()] if isinstance(stack, str) else [str(p).strip() for p in stack if str(p).strip()]
        if not parts:
            return self
        val = max(0.0, float(value))
        if val <= 0.0:
            return self
        self._entries.append(
            {
                "parts": parts,
                "value": val,
                "package": str(package).strip() if package else None,
                "diff": float(diff) if diff is not None else None,
                "link": sanitize_link_url(link),
            }
        )
        return self

    def _ingest_stacks(self, stacks: Any) -> None:
        # Duck-type fx.Tree
        if hasattr(stacks, "nodes") and hasattr(stacks, "edges") and not isinstance(stacks, (list, tuple, dict)):
            from ..graph import Tree

            if isinstance(stacks, Tree) and stacks.root is not None:
                def _walk(uid: str, path: list[str]) -> None:
                    nd = stacks.node(uid)
                    cur = path + [nd.label]
                    ch = stacks.children(uid)
                    if not ch:
                        val = float(nd.value) if isinstance(nd.value, (int, float)) else 1.0
                        self.add_stack(cur, val, link=getattr(nd, "link", None))
                    else:
                        for c in ch:
                            _walk(c.id, cur)

                _walk(stacks.root, [])
                return

        if isinstance(stacks, Mapping):
            for k, v in stacks.items():
                self.add_stack(str(k), float(v))
            return

        for item in stacks:
            if isinstance(item, Mapping):
                st = item.get("stack") or item.get("path") or item.get("name") or ""
                val = float(item.get("value", 0.0))
                self.add_stack(
                    st,
                    val,
                    package=item.get("package"),
                    diff=item.get("diff"),
                    link=item.get("link") or item.get("url"),
                )
            elif isinstance(item, (tuple, list)) and len(item) >= 2:
                self.add_stack(item[0], float(item[1]))

    @contextmanager
    def profile(self, *, max_depth: int = 12) -> Iterator[FlameGraph]:
        """Context manager that profiles real Python code via stdlib `cProfile` and populates the FlameGraph."""
        prof = cProfile.Profile()
        prof.enable()
        try:
            yield self
        finally:
            prof.disable()
            self._ingest_cprofile(prof, max_depth=max_depth)

    def _ingest_cprofile(self, prof: cProfile.Profile, *, max_depth: int = 12) -> None:
        stats = pstats.Stats(prof)
        raw_stats = getattr(stats, "stats", {})
        if not raw_stats:
            return

        unit_scale = 1000.0
        u = self.unit.strip().lower()
        if u in ("s", "sec", "seconds"):
            unit_scale = 1.0
        elif u in ("us", "µs", "microseconds"):
            unit_scale = 1_000_000.0

        # Build caller -> callees adjacency from pstats
        callees: dict[tuple[str, int, str], list[tuple[str, int, str]]] = {}
        has_caller: set[tuple[str, int, str]] = set()
        for func, (_cc, _nc, _tt, _ct, callers) in raw_stats.items():
            for caller in callers.keys():
                callees.setdefault(caller, []).append(func)
                has_caller.add(func)

        def _fmt_func(fn: tuple[str, int, str]) -> tuple[str, str, str | None]:
            filename, lineno, funcname = fn
            if filename == "~" or filename.startswith("<"):
                pkg = "builtin"
                link = None
                label = funcname
            else:
                base = os.path.splitext(os.path.basename(filename))[0]
                pkg = base or "python"
                link = f"vscode://file/{os.path.abspath(filename)}:{lineno}" if lineno > 0 else None
                label = f"{base}.{funcname}" if base else funcname
            return label, pkg, link

        roots = [f for f in raw_stats.keys() if f not in has_caller]
        if not roots:
            roots = sorted(raw_stats.keys(), key=lambda f: raw_stats[f][3], reverse=True)[:3]

        emitted = 0
        for root_fn in roots:
            def _dfs(fn: tuple[str, int, str], path: list[str], seen: set[tuple[str, int, str]], depth: int) -> None:
                nonlocal emitted
                if depth > max_depth or fn in seen or fn not in raw_stats:
                    return
                _cc, _nc, tt, _ct, _callers = raw_stats[fn]
                lbl, pkg, link = _fmt_func(fn)
                cur_path = path + [lbl]
                self_val = max(0.0, float(tt) * unit_scale)
                if self_val > 1e-6:
                    self.add_stack(cur_path, self_val, package=pkg, link=link)
                    emitted += 1
                next_seen = seen | {fn}
                for child in callees.get(fn, ()):
                    _dfs(child, cur_path, next_seen, depth + 1)

            _dfs(root_fn, [], set(), 0)

        # Fallback if execution was ultra-fast (sub-microsecond): emit top cumulative functions
        if emitted == 0:
            for fn, (_cc, _nc, _tt, ct, _callers) in sorted(raw_stats.items(), key=lambda kv: kv[1][3], reverse=True)[:12]:
                lbl, pkg, link = _fmt_func(fn)
                self.add_stack([lbl], max(0.001, float(ct) * unit_scale), package=pkg, link=link)

    def flame_graph(self, stacks: Any = None, **kwargs: Any) -> FlameGraph:
        """Append stacks onto an existing `FlameGraph` grid slot."""
        if stacks is not None:
            self._ingest_stacks(stacks)
        if "direction" in kwargs and kwargs["direction"] is not None:
            d_norm = str(kwargs["direction"]).strip().lower()
            self.direction = "flame" if d_norm in ("flame", "up", "bottom") else "icicle"
        if "palette" in kwargs and kwargs["palette"] is not None:
            p_norm = str(kwargs["palette"]).strip().lower()
            if p_norm in ("package", "flame", "diff"):
                self.palette = p_norm
        return self

    def _compile_frames(self) -> tuple[list[dict[str, Any]], list[dict[str, str]], float, int]:
        if not self._entries:
            return [], [], 0.0, 0

        root = _FlameNode("__root__", "root")
        for ent in self._entries:
            cur = root
            parts: list[str] = ent["parts"]
            for idx, pname in enumerate(parts):
                is_leaf = idx == len(parts) - 1
                pkg = ent["package"] if (is_leaf and ent["package"]) else _infer_package(pname)
                if pname not in cur.children:
                    cur.children[pname] = _FlameNode(pname, pkg)
                cur = cur.children[pname]
                if is_leaf:
                    cur.self_value += float(ent["value"])
                    if ent["diff"] is not None:
                        cur.diff = float(ent["diff"])
                    if ent["link"]:
                        cur.link = ent["link"]

        def _calc_totals(nd: _FlameNode) -> float:
            tot = nd.self_value
            for ch in nd.children.values():
                tot += _calc_totals(ch)
            nd.total_value = tot
            return tot

        total_val = _calc_totals(root)
        if total_val <= 0.0:
            return [], [], 0.0, 0

        pkg_colors: dict[str, str] = {}
        frames: list[dict[str, Any]] = []
        max_depth = 0
        seq_id = 0

        def _pick_color(nd: _FlameNode, depth: int, idx_seed: int) -> str:
            if self.palette == "diff":
                return _diff_color(nd.diff)
            if self.palette == "flame":
                return _FLAME_PALETTE[(depth * 3 + idx_seed) % len(_FLAME_PALETTE)]
            if nd.package not in pkg_colors:
                pkg_colors[nd.package] = _PACKAGE_PALETTE[len(pkg_colors) % len(_PACKAGE_PALETTE)]
            return pkg_colors[nd.package]

        def _layout(nd: _FlameNode, depth: int, x0: float, x1: float, parent_id: str | None, path: list[str]) -> None:
            nonlocal max_depth, seq_id
            ordered_children = sorted(nd.children.values(), key=lambda c: (-c.total_value, c.name))
            cur_x = x0
            span_w = x1 - x0
            for c_idx, ch in enumerate(ordered_children):
                w = (ch.total_value / max(1e-12, nd.total_value)) * span_w if nd is not root else (ch.total_value / total_val)
                pct = (ch.total_value / total_val) * 100.0
                if pct < self.min_pct:
                    cur_x += w
                    continue
                fid = f"fg_{seq_id}"
                seq_id += 1
                max_depth = max(max_depth, depth)
                full_path = path + [ch.name]
                col = _pick_color(ch, depth, c_idx)
                frames.append(
                    {
                        "id": fid,
                        "parent_id": parent_id,
                        "name": ch.name,
                        "path": " ; ".join(full_path),
                        "package": ch.package,
                        "depth": depth,
                        "x0": cur_x,
                        "x1": cur_x + w,
                        "value": ch.total_value,
                        "self_value": ch.self_value,
                        "pct": pct,
                        "diff": ch.diff,
                        "link": ch.link,
                        "color": col,
                    }
                )
                _layout(ch, depth + 1, cur_x, cur_x + w, fid, full_path)
                cur_x += w

        _layout(root, 0, 0.0, 1.0, None, [])

        if self.palette == "package":
            pkg_legend = [{"label": p, "color": c} for p, c in pkg_colors.items()]
        elif self.palette == "diff":
            pkg_legend = [
                {"label": "Slower (+)", "color": "#ef4444"},
                {"label": "Neutral", "color": "#64748b"},
                {"label": "Faster (-)", "color": "#22c55e"},
            ]
        else:
            pkg_legend = []
        return frames, pkg_legend, total_val, max_depth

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
        frames, pkg_legend, total_val, max_depth = self._compile_frames()
        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "direction": self.direction,
            "palette": self.palette,
            "unit": self.unit,
            "label": self.label,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": res,
            "description": self.description,
            "dynamic": False,
            "frames": frames,
            "package_legend": pkg_legend,
            "total_value": total_val,
            "max_depth": max_depth,
        }


def flame_graph(
    stacks: Any = None,
    *,
    direction: str = "icicle",
    palette: str = "package",
    unit: str = "ms",
    min_pct: float = 0.0,
    card_title: str = "",
    label: str = "",
    color: str | None = None,
    description: str = "",
    **figure_kwargs: Any,
) -> FlameGraph:
    """Create a standalone interactive Flame Graph / Icicle Chart (`fx.FlameGraph`)."""
    return FlameGraph(
        stacks,
        direction=direction,
        palette=palette,
        unit=unit,
        min_pct=min_pct,
        card_title=card_title,
        label=label,
        color=color,
        description=description,
        **figure_kwargs,
    )


# ---------------------------------------------------------------------------
# Headless Pillow, SVG & Terminal Renderers
# ---------------------------------------------------------------------------


def _draw_flame_graph_pillow(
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
    w, h = float(cw), float(ch)
    is_rev = cs.get("variant") == "reverse"
    txt_col = cs["reverse_ink"] if is_rev else cs["text"]
    muted_col = cs["reverse_ink"] if is_rev else cs["muted"]

    f_title = load_font(int(round(14 * fscale * s)), bold=True)
    f_bar = load_font(int(round(9.5 * fscale * s)), bold=True)
    f_small = load_font(int(round(9 * fscale * s)), bold=False)

    pad_x = 16.0 * s
    cur_y = 12.0 * s
    title = str(cell.get("label") or "").strip()
    if title:
        tdraw.text((pad_x, cur_y), title, fill=rgba(txt_col, 0.96), font=f_title)
        cur_y += 22.0 * s

    pkg_legend = cell.get("package_legend") or []
    if pkg_legend:
        lx = pad_x
        for item in pkg_legend[:8]:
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

    frames = cell.get("frames") or []
    if not frames:
        return

    max_depth = int(cell.get("max_depth", 0))
    direction = str(cell.get("direction", "icicle"))
    unit = str(cell.get("unit", "ms"))
    area_w = max(40.0 * s, w - pad_x * 2)
    area_h = max(40.0 * s, h - cur_y - 14.0 * s)
    n_rows = max(1, max_depth + 1)
    row_h = max(10.0 * s, min(28.0 * s, area_h / n_rows))
    gap = min(2.0 * s, row_h * 0.12)

    for fr in frames:
        depth = int(fr["depth"])
        fx0 = pad_x + float(fr["x0"]) * area_w
        fx1 = pad_x + float(fr["x1"]) * area_w
        bw = fx1 - fx0
        if bw < 1.5 * s:
            continue
        if direction == "flame":
            fy0 = h - 14.0 * s - (depth + 1) * row_h
        else:
            fy0 = cur_y + depth * row_h
        fy1 = fy0 + row_h - gap
        if fy0 < cur_y - 2 * s or fy1 > h - 8 * s:
            continue

        col = str(fr.get("color") or "#38bdf8")
        tdraw.rounded_rectangle(
            [fx0 + 0.5 * s, fy0, max(fx0 + 1.5 * s, fx1 - 0.5 * s), fy1],
            radius=3.5 * s,
            fill=rgba(col, 0.9),
            outline=(15, 23, 42, 160),
            width=max(1, int(round(0.8 * s))),
        )
        if bw >= 34 * s:
            lbl = f"{fr['name']} ({fr['pct']:.0f}%)" if bw >= 95 * s else str(fr["name"])
            max_ch = max(3, int((bw - 10 * s) / (5.8 * s)))
            if len(lbl) > max_ch:
                lbl = lbl[: max_ch - 1] + "..."
            tdraw.text(
                (fx0 + 5 * s, (fy0 + fy1) * 0.5),
                lbl,
                fill=(15, 23, 42, 245),
                font=f_bar,
                anchor="lm",
            )


def _draw_flame_graph_svg(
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

    pad_x = 16.0
    cur_y = ry + 24.0
    title = str(cell.get("label") or "").strip()
    if title:
        parts.append(
            f'<text x="{rx + pad_x:.1f}" y="{cur_y:.1f}" fill="{txt_col}" '
            f'font-family="{font}" font-size="14" font-weight="700">{html.escape(title)}</text>'
        )
        cur_y += 18.0

    pkg_legend = cell.get("package_legend") or []
    if pkg_legend:
        lx = rx + pad_x
        for item in pkg_legend[:8]:
            col = str(item.get("color") or "#38bdf8")
            lbl = str(item.get("label") or "")
            parts.append(f'<rect x="{lx:.1f}" y="{cur_y - 7:.1f}" width="9" height="9" rx="2" fill="{col}"/>')
            parts.append(
                f'<text x="{lx + 13:.1f}" y="{cur_y + 1:.1f}" fill="{muted_col}" '
                f'font-family="{font}" font-size="9.5">{html.escape(lbl)}</text>'
            )
            lx += len(lbl) * 6.0 + 26.0
        cur_y += 16.0

    frames = cell.get("frames") or []
    if not frames:
        return parts

    max_depth = int(cell.get("max_depth", 0))
    direction = str(cell.get("direction", "icicle"))
    area_w = max(40.0, rw - pad_x * 2)
    area_h = max(40.0, ry + rh - cur_y - 12.0)
    row_h = max(16.0, min(28.0, area_h / max(1, max_depth + 1)))

    for fr in frames:
        depth = int(fr["depth"])
        fx0 = rx + pad_x + float(fr["x0"]) * area_w
        bw = (float(fr["x1"]) - float(fr["x0"])) * area_w
        if bw < 1.5:
            continue
        fy0 = (ry + rh - 12.0 - (depth + 1) * row_h) if direction == "flame" else (cur_y + depth * row_h)
        bh = row_h - 2.0
        col = str(fr.get("color") or "#38bdf8")
        link = fr.get("link")
        if link:
            parts.append(f'<a href="{html.escape(str(link), quote=True)}" target="_blank" rel="noopener noreferrer">')
        parts.append(
            f'<rect x="{fx0 + 0.5:.1f}" y="{fy0:.1f}" width="{max(1.5, bw - 1.0):.1f}" height="{bh:.1f}" '
            f'rx="3.5" fill="{col}" fill-opacity="0.9" stroke="#0f172a" stroke-opacity="0.6" stroke-width="0.8"/>'
        )
        if bw >= 34.0:
            lbl = str(fr["name"])[: max(3, int((bw - 10.0) / 5.8))]
            parts.append(
                f'<text x="{fx0 + 5:.1f}" y="{fy0 + bh * 0.5 + 3.5:.1f}" fill="#0f172a" '
                f'font-family="{font}" font-size="9.5" font-weight="700">{html.escape(lbl)}</text>'
            )
        if link:
            parts.append("</a>")
    return parts


def _draw_flame_graph_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    del colors, helpers
    frames = cell.get("frames") or []
    unit = str(cell.get("unit") or "ms")
    lines = [str(cell.get("label") or "FlameGraph")[:inner_w]]
    by_depth: dict[int, list[dict[str, Any]]] = {}
    for fr in frames:
        by_depth.setdefault(int(fr["depth"]), []).append(fr)
    depths = sorted(by_depth.keys(), reverse=(cell.get("direction") == "flame"))
    for d in depths[: max(1, inner_h - 1)]:
        row = [" "] * inner_w
        for fr in by_depth[d]:
            c0 = int(float(fr["x0"]) * inner_w)
            c1 = max(c0 + 1, int(float(fr["x1"]) * inner_w))
            w = c1 - c0
            if w <= 0:
                continue
            txt = f"[{fr['name']} {fr['pct']:.0f}%]" if w >= 10 else "█" * w
            txt = txt[:w].ljust(w, "░")
            for k, ch in enumerate(txt):
                if 0 <= c0 + k < inner_w:
                    row[c0 + k] = ch
        lines.append("".join(row))
    while len(lines) < inner_h:
        lines.append("")
    return lines[:inner_h]


register_chart_renderers(
    "flame_graph",
    pillow=_draw_flame_graph_pillow,
    svg=_draw_flame_graph_svg,
    tui=_draw_flame_graph_tui,
)
