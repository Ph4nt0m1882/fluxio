"""Level-3 Network Topology & Directed Graph Visualization (`Visual` -> `Scene` -> `NodeGraph`).

Focused V1 Network Topology Engine:
- Declarative `.node(...)`, `.edge(...)`, and `.zone(...)` builder API + single-call `(nodes=..., edges=...)` shorthand.
- 3 deterministic layouts in normalized `[0..1]^2` space:
  1. `'layered'` (Sugiyama longest-path tiers + 4-sweep barycenter crossing minimization, `'LR' | 'RL' | 'TB' | 'BT'`),
  2. `'force'` (seeded deterministic Fruchterman-Reingold with subnet zone cohesion),
  3. `'circular'` (grouped ring), plus manual `pos=(x, y)` overrides.
- Automatic subnet / VLAN / DMZ dashed zone enclosures (`zone='...'`).
- Network `'card'` nodes (icon + title + monospace IP/port subtitle + status LED) & compact `'circle'` nodes.
- Ray-clipped quadratic Bezier / straight edges with protocol pills and animated glowing packet comets (`animate=True`)."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
import html
import math
from typing import Any
import uuid

from PIL import Image as PILImage, ImageDraw

from ..icon import Icon, draw_icon_on_pillow, render_icon_svg_markup
from ..theme import MONOSPACE_STACK, resolve_cell_style
from ._common import DynamicSourceBuffer
from .base import register_chart_renderers, sanitize_link_url
from .braille import BrailleCanvas, _ansi_fg
from .families import Scene, pick_series_color
from .plot import _truncate_text_pillow

VALID_GRAPH_LAYOUTS = ("layered", "force", "circular", "manual")
VALID_GRAPH_DIRECTIONS = ("LR", "RL", "TB", "BT")
VALID_NODE_SHAPES = ("card", "circle")
VALID_NODE_STATUSES = {
    "ok": "#10b981",
    "healthy": "#10b981",
    "up": "#10b981",
    "warn": "#f59e0b",
    "warning": "#f59e0b",
    "degraded": "#f59e0b",
    "crit": "#ef4444",
    "critical": "#ef4444",
    "down": "#ef4444",
    "error": "#ef4444",
    "idle": "#64748b",
    "unknown": "#64748b",
}
ZONE_DEFAULT_PALETTE = (
    "#38bdf8",
    "#f59e0b",
    "#ef4444",
    "#10b981",
    "#a855f7",
    "#06b6d4",
)


def _normalize_layout(raw: str) -> str:
    s = str(raw or "layered").strip().lower()
    if s in ("layered", "hierarchical", "dag", "sugiyama", "tiers"):
        return "layered"
    if s in ("force", "spring", "fruchterman"):
        return "force"
    if s in ("circular", "circle", "ring"):
        return "circular"
    if s in ("manual", "fixed"):
        return "manual"
    raise ValueError(f"Invalid NodeGraph layout={raw!r}. Expected 'layered', 'force', 'circular', or 'manual'.")


def _normalize_direction(raw: str) -> str:
    s = str(raw or "LR").strip().upper()
    if s in VALID_GRAPH_DIRECTIONS:
        return s
    raise ValueError(f"Invalid NodeGraph direction={raw!r}. Expected 'LR', 'RL', 'TB', or 'BT'.")


def _normalize_node_shape(raw: str) -> str:
    s = str(raw or "card").strip().lower()
    if s in ("card", "box", "rect", "rectangle"):
        return "card"
    if s in ("circle", "dot", "round", "medallion"):
        return "circle"
    raise ValueError(f"Invalid NodeGraph node_shape={raw!r}. Expected 'card' or 'circle'.")


def _resolve_status_color(status: str | None) -> tuple[str | None, str | None]:
    if not status:
        return (None, None)
    key = str(status).strip().lower()
    if key in VALID_NODE_STATUSES:
        canon = (
            "ok"
            if key in ("ok", "healthy", "up")
            else ("warn" if key in ("warn", "warning", "degraded") else ("crit" if key in ("crit", "critical", "down", "error") else "idle"))
        )
        return (canon, VALID_NODE_STATUSES[key])
    if key.startswith("#"):
        return ("custom", key)
    return (key, "#64748b")


# ---------------------------------------------------------------------------
# Deterministic Graph Layout Engine (`layered`, `force`, `circular`, `manual`)
# ---------------------------------------------------------------------------


def _compute_layered_positions(
    nodes: Sequence[dict[str, Any]],
    edges: Sequence[dict[str, Any]],
    direction: str,
) -> dict[str, tuple[float, float]]:
    n = len(nodes)
    if n == 0:
        return {}
    if n == 1:
        return {nodes[0]["id"]: (0.5, 0.5)}

    ids = [nd["id"] for nd in nodes]
    idx_by_id = {nid: i for i, nid in enumerate(ids)}
    adj: dict[str, list[str]] = {nid: [] for nid in ids}
    rev_adj: dict[str, list[str]] = {nid: [] for nid in ids}

    # Build DAG by ignoring self-loops & DFS back-edges
    raw_adj: dict[str, list[str]] = {nid: [] for nid in ids}
    for e in edges:
        u, v = e["source"], e["target"]
        if u in idx_by_id and v in idx_by_id and u != v:
            raw_adj[u].append(v)

    state: dict[str, int] = {nid: 0 for nid in ids}  # 0=unvisited, 1=visiting, 2=done
    dag_edges: list[tuple[str, str]] = []

    def dfs(u: str) -> None:
        state[u] = 1
        for v in raw_adj[u]:
            if state[v] == 1:
                continue  # break cycle back-edge
            dag_edges.append((u, v))
            if state[v] == 0:
                dfs(v)
        state[u] = 2

    for nid in ids:
        if state[nid] == 0:
            dfs(nid)

    in_deg: dict[str, int] = {nid: 0 for nid in ids}
    for u, v in dag_edges:
        adj[u].append(v)
        rev_adj[v].append(u)
        in_deg[v] += 1

    # Longest-path rank assignment (respecting explicit `layer` overrides)
    ranks: dict[str, int] = {}
    for nd in nodes:
        if nd.get("layer") is not None:
            ranks[nd["id"]] = max(0, int(nd["layer"]))

    queue = [nid for nid in ids if in_deg[nid] == 0]
    for nid in queue:
        ranks.setdefault(nid, 0)

    visited_topo: list[str] = []
    q_idx = 0
    rem_in = dict(in_deg)
    while q_idx < len(queue):
        u = queue[q_idx]
        q_idx += 1
        visited_topo.append(u)
        ru = ranks.get(u, 0)
        for v in adj[u]:
            if nodes[idx_by_id[v]].get("layer") is None:
                ranks[v] = max(ranks.get(v, 0), ru + 1)
            rem_in[v] -= 1
            if rem_in[v] == 0:
                queue.append(v)

    for nid in ids:
        ranks.setdefault(nid, 0)

    max_rank = max(ranks.values(), default=0)
    layers: list[list[str]] = [[] for _ in range(max_rank + 1)]
    zone_by_id = {nd["id"]: str(nd.get("zone") or "") for nd in nodes}
    for nid in ids:
        layers[ranks[nid]].append(nid)
    layers = [ly for ly in layers if ly]

    # Initial order inside each layer: group same-zone nodes together
    for ly in layers:
        ly.sort(key=lambda nid: (zone_by_id[nid], idx_by_id[nid]))

    # 4 passes of barycenter crossing minimization
    pos_in_layer: dict[str, float] = {}
    for _ in range(4):
        for ly in layers:
            for k, nid in enumerate(ly):
                pos_in_layer[nid] = k / max(1, len(ly) - 1) if len(ly) > 1 else 0.5
        for l_idx in range(1, len(layers)):
            ly = layers[l_idx]
            scored = []
            for k, nid in enumerate(ly):
                preds = rev_adj[nid]
                bary = (
                    sum(pos_in_layer[p] for p in preds) / len(preds)
                    if preds
                    else pos_in_layer[nid]
                )
                scored.append((zone_by_id[nid], bary, k, nid))
            scored.sort()
            layers[l_idx] = [t[3] for t in scored]

        for ly in layers:
            for k, nid in enumerate(ly):
                pos_in_layer[nid] = k / max(1, len(ly) - 1) if len(ly) > 1 else 0.5
        for l_idx in range(len(layers) - 2, -1, -1):
            ly = layers[l_idx]
            scored = []
            for k, nid in enumerate(ly):
                succs = adj[nid]
                bary = (
                    sum(pos_in_layer[s] for s in succs) / len(succs)
                    if succs
                    else pos_in_layer[nid]
                )
                scored.append((zone_by_id[nid], bary, k, nid))
            scored.sort()
            layers[l_idx] = [t[3] for t in scored]

    num_layers = len(layers)
    coords: dict[str, tuple[float, float]] = {}
    for l_idx, ly in enumerate(layers):
        u_rank = (l_idx / (num_layers - 1)) if num_layers > 1 else 0.5
        m_cnt = len(ly)
        for k_idx, nid in enumerate(ly):
            # Spread evenly in [0..1]; single node sits at 0.5
            v_ord = ((k_idx + 0.5) / m_cnt) if m_cnt > 1 else 0.5
            if m_cnt == 2:
                v_ord = 0.24 if k_idx == 0 else 0.76
            elif m_cnt >= 3:
                v_ord = 0.08 + 0.84 * (k_idx / (m_cnt - 1))

            if direction == "LR":
                coords[nid] = (u_rank, v_ord)
            elif direction == "RL":
                coords[nid] = (1.0 - u_rank, v_ord)
            elif direction == "TB":
                coords[nid] = (v_ord, u_rank)
            else:  # BT
                coords[nid] = (v_ord, 1.0 - u_rank)
    return coords


def _compute_force_positions(
    nodes: Sequence[dict[str, Any]],
    edges: Sequence[dict[str, Any]],
    seed: int = 42,
) -> dict[str, tuple[float, float]]:
    n = len(nodes)
    if n == 0:
        return {}
    if n == 1:
        return {nodes[0]["id"]: (0.5, 0.5)}

    ids = [nd["id"] for nd in nodes]
    idx_by_id = {nid: i for i, nid in enumerate(ids)}
    zones = [str(nd.get("zone") or "") for nd in nodes]

    # Deterministic golden-angle initial positions (zero `random` state mutation)
    xs = []
    ys = []
    for i in range(n):
        ang = ((i * 2.399963229728653) + seed * 0.71) % (2.0 * math.pi)
        rad = 0.32 * math.sqrt((i + 0.6) / n)
        xs.append(0.5 + rad * math.cos(ang))
        ys.append(0.5 + rad * math.sin(ang))

    edge_pairs = [
        (idx_by_id[e["source"]], idx_by_id[e["target"]])
        for e in edges
        if e["source"] in idx_by_id and e["target"] in idx_by_id and e["source"] != e["target"]
    ]

    k_ideal = math.sqrt(1.0 / max(2, n)) * 0.75
    temp = 0.18
    for _ in range(85):
        disp_x = [0.0] * n
        disp_y = [0.0] * n
        # Repulsive forces
        for i in range(n):
            for j in range(i + 1, n):
                dx = xs[i] - xs[j]
                dy = ys[i] - ys[j]
                dist = max(0.015, math.hypot(dx, dy))
                rep = (k_ideal * k_ideal) / dist
                fx_v = (dx / dist) * rep
                fy_v = (dy / dist) * rep
                disp_x[i] += fx_v
                disp_y[i] += fy_v
                disp_x[j] -= fx_v
                disp_y[j] -= fy_v
                # Subtle cohesion between nodes sharing a network zone
                if zones[i] and zones[i] == zones[j]:
                    coh = dist * 0.08
                    disp_x[i] -= (dx / dist) * coh
                    disp_y[i] -= (dy / dist) * coh
                    disp_x[j] += (dx / dist) * coh
                    disp_y[j] += (dy / dist) * coh

        # Attractive spring forces
        for ia, ib in edge_pairs:
            dx = xs[ia] - xs[ib]
            dy = ys[ia] - ys[ib]
            dist = max(0.015, math.hypot(dx, dy))
            att = (dist * dist) / k_ideal
            fx_v = (dx / dist) * att
            fy_v = (dy / dist) * att
            disp_x[ia] -= fx_v
            disp_y[ia] -= fy_v
            disp_x[ib] += fx_v
            disp_y[ib] += fy_v

        # Gentle gravity toward center
        for i in range(n):
            disp_x[i] += (0.5 - xs[i]) * 0.05
            disp_y[i] += (0.5 - ys[i]) * 0.05
            mag = math.hypot(disp_x[i], disp_y[i])
            if mag > 1e-9:
                step = min(mag, temp)
                xs[i] += (disp_x[i] / mag) * step
                ys[i] += (disp_y[i] / mag) * step
        temp *= 0.955

    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    span_x = max(1e-6, max_x - min_x)
    span_y = max(1e-6, max_y - min_y)
    return {
        ids[i]: (
            round(0.08 + 0.84 * ((xs[i] - min_x) / span_x), 5),
            round(0.08 + 0.84 * ((ys[i] - min_y) / span_y), 5),
        )
        for i in range(n)
    }


def _compute_circular_positions(
    nodes: Sequence[dict[str, Any]],
) -> dict[str, tuple[float, float]]:
    n = len(nodes)
    if n == 0:
        return {}
    if n == 1:
        return {nodes[0]["id"]: (0.5, 0.5)}
    ordered = sorted(range(n), key=lambda i: (str(nodes[i].get("zone") or ""), i))
    out: dict[str, tuple[float, float]] = {}
    for k, idx in enumerate(ordered):
        ang = -math.pi * 0.5 + (2.0 * math.pi * k) / n
        out[nodes[idx]["id"]] = (
            round(0.5 + 0.40 * math.cos(ang), 5),
            round(0.5 + 0.40 * math.sin(ang), 5),
        )
    return out


class NodeGraph(Scene):
    """Level-3 Network Topology & Directed Graph Visualization (`Visual` -> `Scene` -> `NodeGraph`)."""

    kind = "node_graph"

    def __init__(
        self,
        nodes: Any = None,
        edges: Sequence[Any] | None = None,
        *,
        layout: str = "layered",
        direction: str | None = None,
        node_shape: str = "card",
        directed: bool | None = None,
        draggable: bool = True,
        walk: Any = None,
        speed: float = 1.0,
        seed: int = 42,
        card_title: str = "",
        label: str = "",
        color: str | None = None,
        description: str = "",
        row_span: int = 1,
        col_span: int = 1,
        **figure_kwargs: Any,
    ) -> None:
        eff_title = card_title or label
        super().__init__(
            label=eff_title,
            color=color,
            description=description,
            row_span=row_span,
            col_span=col_span,
            **figure_kwargs,
        )
        from ..graph import Graph, GraphWalk

        is_fx_graph = isinstance(nodes, Graph)
        eff_dir = direction if direction is not None else (nodes.default_direction if is_fx_graph else "LR")
        eff_directed = bool(directed) if directed is not None else (nodes.directed if is_fx_graph else True)
        self.layout = _normalize_layout(layout)
        self.direction = _normalize_direction(eff_dir)
        self.node_shape = _normalize_node_shape(node_shape)
        self.directed = eff_directed
        self.draggable = bool(draggable)
        self.seed = int(seed)
        self._walk: GraphWalk | None = walk if isinstance(walk, GraphWalk) else None
        self._walk_speed: float = max(0.15, float(speed))

        self._nodes: dict[str, dict[str, Any]] = {}
        self._edges: list[dict[str, Any]] = []
        self._zones_meta: dict[str, dict[str, Any]] = {}
        self._icons_reg: dict[str, Icon] = {}

        self._dyn_buf = DynamicSourceBuffer()
        if callable(nodes):
            self._dyn_buf.bind_callable(nodes)
        elif isinstance(nodes, Iterator):
            self._dyn_buf.bind_iterator(nodes)
        else:
            if nodes is not None:
                self._ingest_nodes_arg(nodes)
            if edges is not None:
                self._ingest_edges_arg(edges)

    @property
    def is_dynamic(self) -> bool:
        return (
            self._dyn_buf.is_active
            or self._walk is not None
            or any(bool(e.get("animate")) for e in self._edges)
        )

    def _ingest_nodes_arg(self, raw_nodes: Any) -> None:
        from ..graph import Graph

        if isinstance(raw_nodes, Graph):
            show_w = any(abs(e.weight - 1.0) > 1e-6 for e in raw_nodes.edges)
            for nd in raw_nodes.nodes:
                d = nd.to_node_graph_dict()
                nid = d.pop("id")
                lbl = d.pop("label", nid)
                self.node(nid, lbl, **d)
            for ed in raw_nodes.edges:
                d = ed.to_node_graph_dict(show_weight=show_w)
                src = d.pop("source")
                dst = d.pop("target")
                self.edge(src, dst, **d)
            return

        # Support NetworkX-like graph objects (`hasattr(raw_nodes, 'nodes') and hasattr(raw_nodes, 'edges')`)
        if hasattr(raw_nodes, "nodes") and hasattr(raw_nodes, "edges"):
            for nid in raw_nodes.nodes:
                meta = dict(raw_nodes.nodes[nid]) if isinstance(raw_nodes.nodes, Mapping) else {}
                self.node(str(nid), meta.get("label", str(nid)), **{k: v for k, v in meta.items() if k != "label"})
            for u, v in raw_nodes.edges:
                self.edge(str(u), str(v))
            return

        if isinstance(raw_nodes, Mapping):
            for nid, val in raw_nodes.items():
                if isinstance(val, Mapping):
                    d = dict(val)
                    lbl = d.pop("label", str(nid))
                    self.node(str(nid), str(lbl), **d)
                else:
                    self.node(str(nid), str(val))
            return

        if isinstance(raw_nodes, Sequence) and not isinstance(raw_nodes, (str, bytes)):
            for item in raw_nodes:
                if isinstance(item, str):
                    self.node(item, item)
                elif isinstance(item, Mapping):
                    d = dict(item)
                    nid = str(d.pop("id"))
                    lbl = str(d.pop("label", nid))
                    self.node(nid, lbl, **d)
                elif isinstance(item, Sequence) and len(item) >= 2:
                    nid, lbl = str(item[0]), str(item[1])
                    extra = dict(item[2]) if len(item) >= 3 and isinstance(item[2], Mapping) else {}
                    self.node(nid, lbl, **extra)

    def _ingest_edges_arg(self, raw_edges: Sequence[Any]) -> None:
        for item in raw_edges:
            if isinstance(item, Mapping):
                d = dict(item)
                src = str(d.pop("source", d.pop("src", "")))
                dst = str(d.pop("target", d.pop("dst", "")))
                self.edge(src, dst, **d)
            elif isinstance(item, Sequence) and not isinstance(item, (str, bytes)) and len(item) >= 2:
                src, dst = str(item[0]), str(item[1])
                extra: dict[str, Any] = {}
                if len(item) >= 3:
                    if isinstance(item[2], Mapping):
                        extra = dict(item[2])
                    elif isinstance(item[2], str):
                        extra = {"label": item[2]}
                self.edge(src, dst, **extra)

    def node(
        self,
        node_id: str,
        label: str | None = None,
        *,
        subtitle: str = "",
        icon: Icon | None = None,
        status: str | None = None,
        zone: str | None = None,
        color: str | None = None,
        shape: str | None = None,
        pos: Sequence[float] | None = None,
        layer: int | None = None,
        link: str | None = None,
        details: Mapping[str, Any] | None = None,
    ) -> NodeGraph:
        """Add or update a topology node (`id`, `label`, `subtitle`, `icon`, `status`, `zone`)."""
        nid = str(node_id).strip()
        if not nid:
            raise ValueError("NodeGraph node_id cannot be empty.")
        ic_id: str | None = None
        if isinstance(icon, Icon):
            self._icons_reg[icon.id] = icon
            ic_id = icon.id

        existing = self._nodes.get(nid, {})
        st_canon, st_hex = _resolve_status_color(status if status is not None else existing.get("status"))
        norm_pos: list[float] | None = None
        if pos is not None and len(pos) >= 2:
            norm_pos = [float(pos[0]), float(pos[1])]
        elif existing.get("pos") is not None:
            norm_pos = existing["pos"]

        z_str = str(zone).strip() if zone is not None else existing.get("zone")
        if z_str:
            self._zones_meta.setdefault(z_str, {"id": z_str, "label": z_str, "color": None})

        self._nodes[nid] = {
            "id": nid,
            "label": str(label if label is not None else existing.get("label", nid)),
            "subtitle": str(subtitle if subtitle else existing.get("subtitle", "")),
            "icon_id": ic_id if ic_id is not None else existing.get("icon_id"),
            "status": st_canon,
            "status_color": st_hex,
            "zone": z_str or None,
            "color": str(color) if color is not None else existing.get("color"),
            "shape": _normalize_node_shape(shape) if shape is not None else existing.get("shape"),
            "pos": norm_pos,
            "layer": int(layer) if layer is not None else existing.get("layer"),
            "link": sanitize_link_url(link) if link is not None else existing.get("link"),
            "details": {str(k): str(v) for k, v in details.items()} if details else existing.get("details", {}),
        }
        return self

    def edge(
        self,
        source: str,
        target: str,
        *,
        label: str = "",
        color: str | None = None,
        linestyle: str = "solid",
        linewidth: float = 2.0,
        directed: bool | None = None,
        bidirectional: bool = False,
        animate: bool = False,
        curvature: float | None = None,
    ) -> NodeGraph:
        """Add a network link between `source` and `target` (auto-creates missing endpoints)."""
        src = str(source).strip()
        dst = str(target).strip()
        if not src or not dst:
            raise ValueError("NodeGraph edge requires non-empty `source` and `target` IDs.")
        if src not in self._nodes:
            self.node(src, src)
        if dst not in self._nodes:
            self.node(dst, dst)

        ls = str(linestyle or "solid").strip().lower()
        if ls not in ("solid", "dashed", "dotted"):
            raise ValueError(f"Invalid edge linestyle '{linestyle}'. Expected 'solid', 'dashed', or 'dotted'.")

        self._edges.append(
            {
                "uid": f"ed_{len(self._edges)}_{uuid.uuid4().hex[:5]}",
                "source": src,
                "target": dst,
                "label": str(label),
                "color": str(color) if color is not None else None,
                "linestyle": ls,
                "linewidth": max(0.8, float(linewidth)),
                "directed": self.directed if directed is None else bool(directed),
                "bidirectional": bool(bidirectional),
                "animate": bool(animate),
                "curvature": float(curvature) if curvature is not None else None,
            }
        )
        return self

    def zone(
        self,
        zone_id: str,
        *,
        label: str | None = None,
        color: str | None = None,
    ) -> NodeGraph:
        """Configure display title or accent border color for a network subnet / VLAN `zone`."""
        zid = str(zone_id).strip()
        entry = self._zones_meta.setdefault(zid, {"id": zid, "label": zid, "color": None})
        if label is not None:
            entry["label"] = str(label)
        if color is not None:
            entry["color"] = str(color)
        return self

    def node_graph(
        self,
        nodes: Any = None,
        edges: Sequence[Any] | None = None,
        **kwargs: Any,
    ) -> NodeGraph:
        """Append nodes/edges onto an existing `NodeGraph` grid slot."""
        if nodes is not None:
            self._ingest_nodes_arg(nodes)
        if edges is not None:
            self._ingest_edges_arg(edges)
        if "layout" in kwargs and kwargs["layout"] is not None:
            self.layout = _normalize_layout(kwargs["layout"])
        if "direction" in kwargs and kwargs["direction"] is not None:
            self.direction = _normalize_direction(kwargs["direction"])
        if "node_shape" in kwargs and kwargs["node_shape"] is not None:
            self.node_shape = _normalize_node_shape(kwargs["node_shape"])
        return self

    def _compile_scene_at(self, t: float, accent_fallback: str) -> dict[str, Any]:
        node_list = list(self._nodes.values())
        edge_list = list(self._edges)

        if self.layout == "force":
            auto_pos = _compute_force_positions(node_list, edge_list, seed=self.seed)
        elif self.layout == "circular":
            auto_pos = _compute_circular_positions(node_list)
        else:
            auto_pos = _compute_layered_positions(node_list, edge_list, self.direction)

        # Resolve manual `pos` overrides (normalizing arbitrary >1 coordinate sets if needed)
        manual_pts = [nd["pos"] for nd in node_list if nd.get("pos") is not None]
        needs_manual_norm = any(
            abs(p[0]) > 1.0001 or abs(p[1]) > 1.0001 or p[0] < -0.0001 or p[1] < -0.0001
            for p in manual_pts
        )
        if needs_manual_norm and len(manual_pts) >= 2:
            mx0 = min(p[0] for p in manual_pts)
            mx1 = max(p[0] for p in manual_pts)
            my0 = min(p[1] for p in manual_pts)
            my1 = max(p[1] for p in manual_pts)
            sx = max(1e-6, mx1 - mx0)
            sy = max(1e-6, my1 - my0)
        else:
            mx0 = my0 = 0.0
            sx = sy = 1.0

        compiled_nodes = []
        for idx, nd in enumerate(node_list):
            nid = nd["id"]
            if nd.get("pos") is not None:
                px, py = nd["pos"]
                nx = 0.08 + 0.84 * ((px - mx0) / sx) if needs_manual_norm else float(px)
                ny = 0.08 + 0.84 * ((py - my0) / sy) if needs_manual_norm else float(py)
            else:
                nx, ny = auto_pos.get(nid, (0.5, 0.5))

            n_col = nd.get("color") or nd.get("status_color") or pick_series_color(None, idx, accent_fallback)
            compiled_nodes.append(
                {
                    "id": nid,
                    "label": nd["label"],
                    "subtitle": nd["subtitle"],
                    "x": round(float(nx), 5),
                    "y": round(float(ny), 5),
                    "shape": nd.get("shape") or self.node_shape,
                    "status": nd.get("status"),
                    "status_color": nd.get("status_color"),
                    "zone": nd.get("zone"),
                    "color": n_col,
                    "icon_id": nd.get("icon_id"),
                    "link": nd.get("link"),
                    "details": dict(nd.get("details") or {}),
                }
            )

        node_xy_map = {nd["id"]: (nd["x"], nd["y"]) for nd in compiled_nodes}

        # Auto-curve parallel / opposing edges AND deflect long-span edges around intermediate nodes!
        pair_groups: dict[tuple[str, str], list[int]] = {}
        for ei, ed in enumerate(edge_list):
            a, b = ed["source"], ed["target"]
            canon_pair = (a, b) if a <= b else (b, a)
            pair_groups.setdefault(canon_pair, []).append(ei)

        compiled_edges = []
        for ei, ed in enumerate(edge_list):
            a, b = ed["source"], ed["target"]
            canon_pair = (a, b) if a <= b else (b, a)
            sibs = pair_groups[canon_pair]
            if ed.get("curvature") is not None:
                curv = float(ed["curvature"])
            elif len(sibs) > 1:
                rank_in_pair = sibs.index(ei)
                # Note: when `a > b`, vector `(dx, dy)` is already negated, so positive `0.20` bends to the opposite world side!
                if len(sibs) == 2 and edge_list[sibs[0]]["source"] != edge_list[sibs[1]]["source"]:
                    curv = 0.20
                else:
                    curv = (rank_in_pair - (len(sibs) - 1) * 0.5) * 0.24
            else:
                curv = 0.0
                p_a = node_xy_map.get(a)
                p_b = node_xy_map.get(b)
                if p_a is not None and p_b is not None and a != b:
                    dx = p_b[0] - p_a[0]
                    dy = p_b[1] - p_a[1]
                    seg_len = math.hypot(dx, dy)
                    if seg_len > 0.28:
                        best_abs = 0.14
                        best_sign = 0.0
                        for oid, (ox, oy) in node_xy_map.items():
                            if oid in (a, b):
                                continue
                            proj_t = ((ox - p_a[0]) * dx + (oy - p_a[1]) * dy) / (seg_len * seg_len)
                            if 0.14 < proj_t < 0.86:
                                signed_d = ((ox - p_a[0]) * (-dy) + (oy - p_a[1]) * dx) / seg_len
                                if abs(signed_d) < best_abs:
                                    best_abs = abs(signed_d)
                                    best_sign = -1.0 if signed_d >= 0.0 else 1.0
                        if best_sign != 0.0:
                            curv = round(best_sign * 0.26, 4)

            compiled_edges.append(
                {
                    "uid": ed["uid"],
                    "source": a,
                    "target": b,
                    "label": ed["label"],
                    "color": ed.get("color") or "#64748b",
                    "linestyle": ed["linestyle"],
                    "linewidth": ed["linewidth"],
                    "directed": ed["directed"],
                    "bidirectional": ed["bidirectional"],
                    "animate": ed["animate"],
                    "curvature": round(curv, 4),
                }
            )

        # Compile ordered subnet zones
        zones_out = []
        seen_z: list[str] = []
        for nd in compiled_nodes:
            z = nd.get("zone")
            if z and z not in seen_z:
                seen_z.append(z)
        for zi, zid in enumerate(seen_z):
            meta = self._zones_meta.get(zid, {"id": zid, "label": zid, "color": None})
            z_col = meta.get("color") or ZONE_DEFAULT_PALETTE[zi % len(ZONE_DEFAULT_PALETTE)]
            member_ids = [nd["id"] for nd in compiled_nodes if nd.get("zone") == zid]
            zones_out.append(
                {
                    "id": zid,
                    "label": str(meta.get("label") or zid),
                    "color": z_col,
                    "node_ids": member_ids,
                }
            )

        packet_phase = round((float(t) * 0.55) % 1.0, 4) if float(t) > 0.0 else 0.35
        return {
            "nodes": compiled_nodes,
            "edges": compiled_edges,
            "zones": zones_out,
            "packet_phase": packet_phase,
        }

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        return {
            "id": self.id,
            "packet_phase": round((float(t) * 0.55) % 1.0, 4),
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
        compiled = self._compile_scene_at(t, accent_fb)
        icons_dict = {ic_id: ic.to_dict() for ic_id, ic in self._icons_reg.items()}

        out_dict: dict[str, Any] = {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "layout": self.layout,
            "direction": self.direction,
            "node_shape": self.node_shape,
            "directed": self.directed,
            "draggable": self.draggable,
            "label": self.label,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": res,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "icons": icons_dict,
            "nodes": compiled["nodes"],
            "edges": compiled["edges"],
            "zones": compiled["zones"],
            "packet_phase": compiled["packet_phase"],
        }
        if self._walk is not None:
            wd = self._walk.to_dict()
            wd["speed"] = self._walk_speed
            out_dict["walk"] = wd
            out_dict["walk_time"] = float(t)
        return out_dict


def node_graph(
    nodes: Any = None,
    edges: Sequence[Any] | None = None,
    *,
    layout: str = "layered",
    direction: str = "LR",
    node_shape: str = "card",
    directed: bool = True,
    draggable: bool = True,
    seed: int = 42,
    walk: Any = None,
    speed: float = 1.0,
    card_title: str = "",
    label: str = "",
    color: str | None = None,
    description: str = "",
    **figure_kwargs: Any,
) -> NodeGraph:
    """Create a standalone network topology `NodeGraph` visualization."""
    return NodeGraph(
        nodes,
        edges,
        layout=layout,
        direction=direction,
        node_shape=node_shape,
        directed=directed,
        draggable=draggable,
        seed=seed,
        walk=walk,
        speed=speed,
        card_title=card_title,
        label=label,
        color=color,
        description=description,
        **figure_kwargs,
    )


# ---------------------------------------------------------------------------
# Shared Boundary Ray-Clipping & Bezier Helpers (Pillow & SVG)
# ---------------------------------------------------------------------------


def _clip_ray_from_node(
    cx: float,
    cy: float,
    ux: float,
    uy: float,
    shape: str,
    hw: float,
    hh: float,
    pad: float,
) -> tuple[float, float]:
    if shape == "circle":
        r = hw + pad
        return (cx + ux * r, cy + uy * r)
    tx = (hw + pad) / max(1e-6, abs(ux))
    ty = (hh + pad) / max(1e-6, abs(uy))
    t = min(tx, ty)
    return (cx + ux * t, cy + uy * t)


def _eval_quad_bezier(
    p0: tuple[float, float],
    ctrl: tuple[float, float],
    p1: tuple[float, float],
    u: float,
) -> tuple[float, float]:
    mu = 1.0 - u
    return (
        mu * mu * p0[0] + 2.0 * mu * u * ctrl[0] + u * u * p1[0],
        mu * mu * p0[1] + 2.0 * mu * u * ctrl[1] + u * u * p1[1],
    )


def _compute_edge_curve_points(
    n0: dict[str, Any],
    n1: dict[str, Any],
    curvature: float,
    pad_start: float,
    pad_end: float,
) -> tuple[tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float], tuple[float, float]]:
    """Return `(p0, ctrl, p1, start_dir, end_dir)` clipped to node outer boundaries."""
    x0, y0 = float(n0["sx"]), float(n0["sy"])
    x1, y1 = float(n1["sx"]), float(n1["sy"])
    dx = x1 - x0
    dy = y1 - y0
    dist = max(1e-3, math.hypot(dx, dy))
    ux, uy = dx / dist, dy / dist
    nx_p, ny_p = -uy, ux

    ctrl = (
        (x0 + x1) * 0.5 + nx_p * dist * curvature,
        (y0 + y1) * 0.5 + ny_p * dist * curvature,
    )

    # Exit ray from n0 toward ctrl
    d0x, d0y = ctrl[0] - x0, ctrl[1] - y0
    l0 = max(1e-4, math.hypot(d0x, d0y))
    u0x, u0y = d0x / l0, d0y / l0
    p0 = _clip_ray_from_node(x0, y0, u0x, u0y, str(n0["shape"]), float(n0["hw"]), float(n0["hh"]), pad_start)

    # Entry ray from ctrl toward n1 (so ray from n1 outward toward ctrl is -u1)
    d1x, d1y = x1 - ctrl[0], y1 - ctrl[1]
    l1 = max(1e-4, math.hypot(d1x, d1y))
    u1x, u1y = d1x / l1, d1y / l1
    p1 = _clip_ray_from_node(x1, y1, -u1x, -u1y, str(n1["shape"]), float(n1["hw"]), float(n1["hh"]), pad_end)

    return (p0, ctrl, p1, (u0x, u0y), (u1x, u1y))


def _draw_arrow_head_pillow(
    draw: ImageDraw.ImageDraw,
    tip: tuple[float, float],
    dir_vec: tuple[float, float],
    size: float,
    fill: tuple[int, int, int, int],
) -> None:
    ux, uy = dir_vec
    px, py = -uy, ux
    bx = tip[0] - ux * size
    by = tip[1] - uy * size
    wing = size * 0.52
    draw.polygon(
        [tip, (bx + px * wing, by + py * wing), (bx - px * wing, by - py * wing)],
        fill=fill,
    )


def _draw_dashed_open_pillow(
    draw: ImageDraw.ImageDraw,
    pts: Sequence[tuple[float, float]],
    fill: tuple[int, int, int, int],
    width: int,
    linestyle: str,
    s: float,
) -> None:
    if len(pts) < 2:
        return
    if linestyle == "solid":
        draw.line(list(pts), fill=fill, width=width, joint="curve")
        return
    on_len, off_len = (6.5 * s, 4.5 * s) if linestyle == "dashed" else (2.2 * s, 3.8 * s)
    cycle = on_len + off_len
    dist = 0.0
    for i in range(len(pts) - 1):
        x0, y0 = pts[i]
        x1, y1 = pts[i + 1]
        seg_len = math.hypot(x1 - x0, y1 - y0)
        if seg_len < 1e-4:
            continue
        ux, uy = (x1 - x0) / seg_len, (y1 - y0) / seg_len
        pos = 0.0
        while pos < seg_len - 1e-4:
            phase = (dist + pos) % cycle
            if phase < on_len - 1e-4:
                step = max(0.3, min(seg_len - pos, on_len - phase))
                draw.line(
                    [(x0 + ux * pos, y0 + uy * pos), (x0 + ux * (pos + step), y0 + uy * (pos + step))],
                    fill=fill,
                    width=width,
                )
                pos += step
            else:
                pos += max(0.3, min(seg_len - pos, cycle - phase))
        dist += seg_len


def _render_node_graph_pillow(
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
    nodes = cell.get("nodes") or []
    edges = cell.get("edges") or []
    zones = cell.get("zones") or []
    packet_phase = float(cell.get("packet_phase", 0.35))

    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fs = fscale * card_ui

    label = str(cell.get("label", "")).strip()
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    txt_op = float(cs["text_opacity"])
    ink_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])

    f_hdr = load_font(int(round(14.0 * fs * s)), bold=True, mono=is_mono)
    f_node = load_font(int(round(10.8 * fs * s)), bold=True, mono=is_mono)
    f_sub = load_font(int(round(8.8 * fs * s)), bold=False, mono=True)
    f_edge = load_font(int(round(8.8 * fs * s)), bold=True, mono=True)
    f_zone = load_font(int(round(9.5 * fs * s)), bold=True, mono=is_mono)

    pad_x = 18.0 * s
    if label:
        fit = _truncate_text_pillow(tdraw, label, f_hdr, cw - pad_x * 2.0)
        tdraw.text((pad_x, 12.0 * fs * s), fit, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    if not nodes:
        return

    # Measure each node's box `(hw, hh)` so layout margins fit 100% inside the card!
    placed: dict[str, dict[str, Any]] = {}
    max_hw = 24.0 * fs * s
    max_hh = 24.0 * fs * s
    for nd in nodes:
        shape = str(nd.get("shape", "card"))
        if shape == "circle":
            hw = 20.0 * fs * s
            hh = 20.0 * fs * s
        else:
            tw_lbl = tdraw.textlength(str(nd["label"]), font=f_node)
            tw_sub = tdraw.textlength(str(nd.get("subtitle", "")), font=f_sub) if nd.get("subtitle") else 0.0
            ic_w = 22.0 * fs * s if nd.get("icon_id") else 0.0
            st_w = 12.0 * fs * s if nd.get("status_color") else 0.0
            w_card = max(86.0 * fs * s, min(168.0 * fs * s, max(tw_lbl, tw_sub) + ic_w + st_w + 22.0 * fs * s))
            h_card = (38.0 if nd.get("subtitle") else 28.0) * fs * s
            hw = w_card * 0.5
            hh = h_card * 0.5
        max_hw = max(max_hw, hw)
        max_hh = max(max_hh, hh)
        placed[nd["id"]] = {**nd, "shape": shape, "hw": hw, "hh": hh}

    zone_pad = 14.0 * fs * s if zones else 0.0
    x_min_px = pad_x + max_hw + zone_pad
    x_max_px = max(x_min_px + 20.0 * s, cw - pad_x - max_hw - zone_pad)
    y_min_px = (38.0 if label else 16.0) * fs * s + max_hh + (zone_pad * 1.35 if zones else 0.0)
    y_max_px = max(y_min_px + 20.0 * s, ch - 18.0 * fs * s - max_hh - zone_pad - (14.0 * fs * s if any(n["shape"] == "circle" for n in placed.values()) else 0.0))

    for nid, p in placed.items():
        p["sx"] = x_min_px + float(p["x"]) * (x_max_px - x_min_px)
        p["sy"] = y_min_px + float(p["y"]) * (y_max_px - y_min_px)

    layer = PILImage.new("RGBA", (cw, ch), (0, 0, 0, 0))
    ldraw = ImageDraw.Draw(layer)

    # 1. Subnet / VLAN Zone Enclosures (behind edges & nodes)
    for zn in zones:
        m_nodes = [placed[nid] for nid in zn.get("node_ids", []) if nid in placed]
        if not m_nodes:
            continue
        z_col = str(zn.get("color") or "#38bdf8")
        zx0 = min(m["sx"] - m["hw"] for m in m_nodes) - 11.0 * fs * s
        zy0 = min(m["sy"] - m["hh"] for m in m_nodes) - 19.0 * fs * s
        zx1 = max(m["sx"] + m["hw"] for m in m_nodes) + 11.0 * fs * s
        zy1 = max(m["sy"] + m["hh"] for m in m_nodes) + (18.0 if any(m["shape"] == "circle" for m in m_nodes) else 10.0) * fs * s

        z_fill_layer = PILImage.new("RGBA", (cw, ch), (0, 0, 0, 0))
        ImageDraw.Draw(z_fill_layer).rounded_rectangle(
            [zx0, zy0, zx1, zy1],
            radius=10.0 * s,
            fill=rgba(z_col, 0.07 if not is_rev else 0.14),
        )
        layer.alpha_composite(z_fill_layer)
        ldraw = ImageDraw.Draw(layer)

        # Dashed zone perimeter
        z_pts = [(zx0, zy0), (zx1, zy0), (zx1, zy1), (zx0, zy1), (zx0, zy0)]
        _draw_dashed_open_pillow(ldraw, z_pts, rgba(z_col, 0.55), max(1, round(1.3 * s)), "dashed", s)

        z_lbl = str(zn.get("label") or zn["id"])
        zw = ldraw.textlength(z_lbl, font=f_zone) + 10.0 * s
        zh = 15.0 * fs * s
        ldraw.rounded_rectangle(
            [zx0 + 8.0 * s, zy0 - zh * 0.5, zx0 + 8.0 * s + zw, zy0 + zh * 0.5],
            radius=4.5 * s,
            fill=rgba("#0f172a", 0.92),
            outline=rgba(z_col, 0.72),
            width=max(1, round(s)),
        )
        ldraw.text((zx0 + 8.0 * s + zw * 0.5, zy0), z_lbl, fill=rgba(z_col, 0.98), font=f_zone, anchor="mm")

    # 2. Edges + Arrowheads + Animated Packets + Protocol Pills
    for ed in edges:
        src_n = placed.get(ed["source"])
        dst_n = placed.get(ed["target"])
        if not src_n or not dst_n or src_n["id"] == dst_n["id"]:
            continue
        e_col = str(ed.get("color") or ink_hex)
        lw = max(1, round(float(ed.get("linewidth", 2.0)) * s))
        arrow_sz = 7.5 * fs * s
        is_dir = bool(ed.get("directed", True))
        is_bi = bool(ed.get("bidirectional", False))

        p0, ctrl, p1, d0, d1 = _compute_edge_curve_points(
            src_n,
            dst_n,
            float(ed.get("curvature", 0.0)),
            pad_start=(arrow_sz * 0.65 if is_bi else 2.0 * s),
            pad_end=(arrow_sz * 0.65 if (is_dir or is_bi) else 2.0 * s),
        )
        curve_pts = [_eval_quad_bezier(p0, ctrl, p1, k / 20.0) for k in range(21)]
        _draw_dashed_open_pillow(ldraw, curve_pts, rgba(e_col, 0.88), lw, str(ed.get("linestyle", "solid")), s)

        if is_dir or is_bi:
            tip_end = _clip_ray_from_node(
                dst_n["sx"], dst_n["sy"], -d1[0], -d1[1], dst_n["shape"], dst_n["hw"], dst_n["hh"], 1.5 * s
            )
            _draw_arrow_head_pillow(ldraw, tip_end, d1, arrow_sz, rgba(e_col, 0.96))
        if is_bi:
            tip_start = _clip_ray_from_node(
                src_n["sx"], src_n["sy"], d0[0], d0[1], src_n["shape"], src_n["hw"], src_n["hh"], 1.5 * s
            )
            _draw_arrow_head_pillow(ldraw, tip_start, (-d0[0], -d0[1]), arrow_sz, rgba(e_col, 0.96))

        if ed.get("animate"):
            for k_pkt in (0.0, 0.5):
                u_p = (packet_phase + k_pkt) % 1.0
                px_p, py_p = _eval_quad_bezier(p0, ctrl, p1, u_p)
                r_glow = 5.2 * s
                r_core = 2.6 * s
                ldraw.ellipse([px_p - r_glow, py_p - r_glow, px_p + r_glow, py_p + r_glow], fill=rgba(e_col, 0.34))
                ldraw.ellipse([px_p - r_core, py_p - r_core, px_p + r_core, py_p + r_core], fill=rgba("#ffffff", 0.98))

        e_lbl = str(ed.get("label", "")).strip()
        if e_lbl:
            mx, my = _eval_quad_bezier(p0, ctrl, p1, 0.5)
            ew = ldraw.textlength(e_lbl, font=f_edge) + 9.0 * s
            eh = 14.5 * fs * s
            ldraw.rounded_rectangle(
                [mx - ew * 0.5, my - eh * 0.5, mx + ew * 0.5, my + eh * 0.5],
                radius=4.5 * s,
                fill=rgba("#090d16", 0.90),
                outline=rgba(e_col, 0.65),
                width=max(1, round(0.9 * s)),
            )
            ldraw.text((mx, my), e_lbl, fill=rgba("#f8fafc", 0.95), font=f_edge, anchor="mm")

    # 3. Network Nodes (`card` & `circle`)
    for nd in placed.values():
        sx_n, sy_n = float(nd["sx"]), float(nd["sy"])
        hw, hh = float(nd["hw"]), float(nd["hh"])
        n_col = str(nd.get("color") or cs["accent"])
        st_col = nd.get("status_color")
        ic_id = nd.get("icon_id")
        ic_spec = icons_map.get(str(ic_id)) if ic_id else None

        if nd["shape"] == "circle":
            # Soft shadow + medallion circle + center icon + bottom label
            ldraw.ellipse(
                [sx_n - hw - 1.5 * s, sy_n - hw + 1.5 * s, sx_n + hw + 1.5 * s, sy_n + hw + 3.5 * s],
                fill=rgba("#020617", 0.45),
            )
            ldraw.ellipse(
                [sx_n - hw, sy_n - hw, sx_n + hw, sy_n + hw],
                fill=rgba("#0f172a", 0.95),
                outline=rgba(n_col, 0.92),
                width=max(2, round(1.8 * s)),
            )
            if ic_spec:
                draw_icon_on_pillow(layer, ic_spec, sx_n, sy_n, 8.2 * fs * s, n_col)
                ldraw = ImageDraw.Draw(layer)
            if st_col:
                r_led = 4.2 * fs * s
                lx_led = sx_n + hw * 0.72
                ly_led = sy_n - hw * 0.72
                ldraw.ellipse([lx_led - r_led, ly_led - r_led, lx_led + r_led, ly_led + r_led], fill=rgba(str(st_col), 1.0), outline=rgba("#0f172a", 0.95), width=max(1, round(s)))
            ldraw.text((sx_n, sy_n + hw + 9.0 * fs * s), str(nd["label"]), fill=rgba(txt_hex, 0.96), font=f_node, anchor="mm")
        else:
            x0_c, y0_c = sx_n - hw, sy_n - hh
            x1_c, y1_c = sx_n + hw, sy_n + hh
            ldraw.rounded_rectangle(
                [x0_c, y0_c + 2.5 * s, x1_c, y1_c + 2.5 * s],
                radius=8.5 * s,
                fill=rgba("#020617", 0.44),
            )
            ldraw.rounded_rectangle(
                [x0_c, y0_c, x1_c, y1_c],
                radius=8.5 * s,
                fill=rgba("#0f172a", 0.94),
                outline=rgba(n_col, 0.85),
                width=max(1, round(1.5 * s)),
            )
            # Left colored accent strip on card
            ldraw.line([(x0_c + 3.0 * s, y0_c + 6.0 * s), (x0_c + 3.0 * s, y1_c - 6.0 * s)], fill=rgba(n_col, 0.95), width=max(2, round(2.4 * s)))

            tx_cur = x0_c + 10.0 * fs * s
            if ic_spec:
                ic_cx = tx_cur + 8.0 * fs * s
                draw_icon_on_pillow(layer, ic_spec, ic_cx, sy_n, 7.2 * fs * s, n_col)
                ldraw = ImageDraw.Draw(layer)
                tx_cur += 19.5 * fs * s

            max_txt_w = max(24.0 * s, x1_c - tx_cur - (15.0 * fs * s if st_col else 7.0 * s))
            sub_s = str(nd.get("subtitle", "")).strip()
            if sub_s:
                fit_t = _truncate_text_pillow(ldraw, str(nd["label"]), f_node, max_txt_w)
                fit_s = _truncate_text_pillow(ldraw, sub_s, f_sub, max_txt_w)
                ldraw.text((tx_cur, sy_n - 6.5 * fs * s), fit_t, fill=rgba("#f8fafc", 0.98), font=f_node, anchor="lm")
                ldraw.text((tx_cur, sy_n + 7.5 * fs * s), fit_s, fill=rgba("#94a3b8", 0.92), font=f_sub, anchor="lm")
            else:
                fit_t = _truncate_text_pillow(ldraw, str(nd["label"]), f_node, max_txt_w)
                ldraw.text((tx_cur, sy_n), fit_t, fill=rgba("#f8fafc", 0.98), font=f_node, anchor="lm")

            if st_col:
                r_led = 3.8 * fs * s
                lx_led = x1_c - 8.5 * fs * s
                ly_led = y0_c + 8.5 * fs * s
                ldraw.ellipse([lx_led - r_led * 1.7, ly_led - r_led * 1.7, lx_led + r_led * 1.7, ly_led + r_led * 1.7], fill=rgba(str(st_col), 0.26))
                ldraw.ellipse([lx_led - r_led, ly_led - r_led, lx_led + r_led, ly_led + r_led], fill=rgba(str(st_col), 1.0))

    tdraw._image.alpha_composite(layer)  # type: ignore[attr-defined]


def _render_node_graph_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    nodes = cell.get("nodes") or []
    edges = cell.get("edges") or []
    zones = cell.get("zones") or []
    icons_map = cell.get("icons") or {}
    if not nodes:
        return []

    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    font_fam = MONOSPACE_STACK if is_mono else "Inter, system-ui, sans-serif"
    fs = float(cs.get("font_scale", 1.0))
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    ink_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    label = str(cell.get("label", "")).strip()

    out: list[str] = []
    if label:
        out.append(
            f'  <text x="{rx + 18:.1f}" y="{ry + 24 * fs:.1f}" fill="{txt_hex}" '
            f'font-family="{font_fam}" font-size="{14 * fs:.1f}" font-weight="700">{html.escape(label)}</text>'
        )

    placed: dict[str, dict[str, Any]] = {}
    max_hw, max_hh = 24.0 * fs, 20.0 * fs
    for nd in nodes:
        sh = str(nd.get("shape", "card"))
        if sh == "circle":
            hw, hh = 20.0 * fs, 20.0 * fs
        else:
            est_w = max(len(str(nd["label"])) * 6.8, len(str(nd.get("subtitle", ""))) * 5.6) * fs + 38.0 * fs
            hw = max(44.0 * fs, min(84.0 * fs, est_w * 0.5))
            hh = (19.0 if nd.get("subtitle") else 14.0) * fs
        max_hw = max(max_hw, hw)
        max_hh = max(max_hh, hh)
        placed[nd["id"]] = {**nd, "shape": sh, "hw": hw, "hh": hh}

    z_pad = 14.0 * fs if zones else 0.0
    x0_b = rx + 18.0 + max_hw + z_pad
    x1_b = max(x0_b + 20.0, rx + rw - 18.0 - max_hw - z_pad)
    y0_b = ry + (38.0 if label else 16.0) * fs + max_hh + z_pad
    y1_b = max(y0_b + 20.0, ry + rh - 20.0 * fs - max_hh - z_pad)

    for p in placed.values():
        p["sx"] = x0_b + float(p["x"]) * (x1_b - x0_b)
        p["sy"] = y0_b + float(p["y"]) * (y1_b - y0_b)

    for zn in zones:
        m_nodes = [placed[nid] for nid in zn.get("node_ids", []) if nid in placed]
        if not m_nodes:
            continue
        z_col = str(zn.get("color") or "#38bdf8")
        zx0 = min(m["sx"] - m["hw"] for m in m_nodes) - 11.0 * fs
        zy0 = min(m["sy"] - m["hh"] for m in m_nodes) - 18.0 * fs
        zx1 = max(m["sx"] + m["hw"] for m in m_nodes) + 11.0 * fs
        zy1 = max(m["sy"] + m["hh"] for m in m_nodes) + 12.0 * fs
        out.append(
            f'  <rect x="{zx0:.1f}" y="{zy0:.1f}" width="{zx1 - zx0:.1f}" height="{zy1 - zy0:.1f}" rx="9" '
            f'fill="{z_col}" fill-opacity="0.07" stroke="{z_col}" stroke-opacity="0.55" stroke-dasharray="6 4" />'
        )
        out.append(
            f'  <text x="{zx0 + 12:.1f}" y="{zy0 - 4:.1f}" fill="{z_col}" font-family="{font_fam}" '
            f'font-size="{9.5 * fs:.1f}" font-weight="700">{html.escape(str(zn.get("label") or zn["id"]))}</text>'
        )

    dash_map = {"solid": "", "dashed": ' stroke-dasharray="6 4"', "dotted": ' stroke-dasharray="2 3.5"'}
    for ed in edges:
        src_n = placed.get(ed["source"])
        dst_n = placed.get(ed["target"])
        if not src_n or not dst_n or src_n["id"] == dst_n["id"]:
            continue
        e_col = str(ed.get("color") or ink_hex)
        p0, ctrl, p1, _, d1 = _compute_edge_curve_points(src_n, dst_n, float(ed.get("curvature", 0.0)), 2.0, 6.0)
        da = dash_map.get(str(ed.get("linestyle", "solid")), "")
        out.append(
            f'  <path d="M {p0[0]:.1f} {p0[1]:.1f} Q {ctrl[0]:.1f} {ctrl[1]:.1f} {p1[0]:.1f} {p1[1]:.1f}" '
            f'fill="none" stroke="{e_col}" stroke-width="{float(ed.get("linewidth", 2.0)):.1f}"{da} />'
        )
        if ed.get("directed", True) or ed.get("bidirectional", False):
            tip = _clip_ray_from_node(dst_n["sx"], dst_n["sy"], -d1[0], -d1[1], dst_n["shape"], dst_n["hw"], dst_n["hh"], 1.5)
            bx, by = tip[0] - d1[0] * 7.5 * fs, tip[1] - d1[1] * 7.5 * fs
            px, py = -d1[1] * 4.0 * fs, d1[0] * 4.0 * fs
            out.append(
                f'  <polygon points="{tip[0]:.1f},{tip[1]:.1f} {bx + px:.1f},{by + py:.1f} {bx - px:.1f},{by - py:.1f}" fill="{e_col}" />'
            )

    for nd in placed.values():
        sx_n, sy_n, hw, hh = float(nd["sx"]), float(nd["sy"]), float(nd["hw"]), float(nd["hh"])
        n_col = str(nd.get("color") or cs["accent"])
        ic_id = nd.get("icon_id")
        if nd["shape"] == "circle":
            out.append(f'  <circle cx="{sx_n:.1f}" cy="{sy_n:.1f}" r="{hw:.1f}" fill="#0f172a" stroke="{n_col}" stroke-width="1.8" />')
            if ic_id and str(ic_id) in icons_map:
                out.append(render_icon_svg_markup(icons_map[str(ic_id)], sx_n, sy_n, 8.0 * fs, n_col))
            out.append(
                f'  <text x="{sx_n:.1f}" y="{sy_n + hw + 12 * fs:.1f}" text-anchor="middle" fill="{txt_hex}" '
                f'font-family="{font_fam}" font-size="{10.5 * fs:.1f}" font-weight="700">{html.escape(str(nd["label"]))}</text>'
            )
        else:
            out.append(
                f'  <rect x="{sx_n - hw:.1f}" y="{sy_n - hh:.1f}" width="{hw * 2:.1f}" height="{hh * 2:.1f}" rx="8" '
                f'fill="#0f172a" stroke="{n_col}" stroke-width="1.5" />'
            )
            tx_n = sx_n - hw + 10.0 * fs
            if ic_id and str(ic_id) in icons_map:
                out.append(render_icon_svg_markup(icons_map[str(ic_id)], tx_n + 8 * fs, sy_n, 7.0 * fs, n_col))
                tx_n += 19.0 * fs
            out.append(
                f'  <text x="{tx_n:.1f}" y="{sy_n + (0 if not nd.get("subtitle") else -3 * fs):.1f}" fill="#f8fafc" '
                f'font-family="{font_fam}" font-size="{10.5 * fs:.1f}" font-weight="700">{html.escape(str(nd["label"]))}</text>'
            )
            if nd.get("subtitle"):
                out.append(
                    f'  <text x="{tx_n:.1f}" y="{sy_n + 10 * fs:.1f}" fill="#94a3b8" '
                    f'font-family="{MONOSPACE_STACK}" font-size="{8.8 * fs:.1f}">{html.escape(str(nd["subtitle"]))}</text>'
                )

    return out


def _render_node_graph_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(colors.get("reset"))
    rst = colors.get("reset", "")
    nodes = cell.get("nodes") or []
    edges = cell.get("edges") or []
    zones = cell.get("zones") or []

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    meta = f"{len(nodes)} nodes · {len(edges)} links"
    if zones:
        meta += f" · {len(zones)} zones"
    hdr = f"{label}  [{meta}]" if label else f"[{meta}]"
    lines.append(_ansi_fg(str(cell.get("color") or "#38bdf8"), ansi, bold=True) + hdr[:inner_w] + rst)

    if not nodes:
        lines.append("(empty topology)")
        while len(lines) < inner_h:
            lines.append("")
        return lines[:inner_h]

    # Braille mini-map + compact node/edge listing
    map_h = max(3, min(6, inner_h - len(lines) - 2))
    bc = BrailleCanvas(inner_w, map_h)
    pw, ph = inner_w * 2, map_h * 4
    by_id = {n["id"]: n for n in nodes}
    for ed in edges:
        n0 = by_id.get(ed["source"])
        n1 = by_id.get(ed["target"])
        if n0 and n1:
            x0 = round(4 + float(n0["x"]) * (pw - 8))
            y0 = round(3 + float(n0["y"]) * (ph - 6))
            x1 = round(4 + float(n1["x"]) * (pw - 8))
            y1 = round(3 + float(n1["y"]) * (ph - 6))
            bc.draw_line(x0, y0, x1, y1, str(ed.get("color") or "#64748b"))

    for row_s in bc.render_rows(ansi=ansi, restore_seq=rst):
        lines.append(row_s)

    for ed in edges[: max(1, inner_h - len(lines))]:
        n0 = by_id.get(ed["source"], {"label": ed["source"]})
        n1 = by_id.get(ed["target"], {"label": ed["target"]})
        arr = "↔" if ed.get("bidirectional") else ("→" if ed.get("directed", True) else "─")
        tag = f" ({ed['label']})" if ed.get("label") else ""
        ln = f"• {n0['label']} {arr} {n1['label']}{tag}"
        lines.append(_ansi_fg(str(ed.get("color") or "#94a3b8"), ansi) + ln[:inner_w] + rst)

    while len(lines) < inner_h:
        lines.append("")
    return lines[:inner_h]


register_chart_renderers(
    "node_graph",
    pillow=_render_node_graph_pillow,
    svg=_render_node_graph_svg,
    tui=_render_node_graph_tui,
)
