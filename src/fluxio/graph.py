"""First-class Python graph data structures (`Node`, `Edge`, `Graph`, `DAG`, `Tree`) & algorithm traversal traces (`GraphWalk`)."""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, field
import heapq
from typing import Any

from .icon import Icon


@dataclass
class Node:
    """Vertex / node inside a `Graph`, `DAG`, or `Tree`."""

    id: str
    label: str = ""
    subtitle: str = ""
    value: Any = None
    color: str | None = None
    icon: Icon | None = None
    status: str | None = None
    zone: str | None = None
    pos: tuple[float, float] | None = None
    shape: str | None = None
    link: str | None = None

    def __post_init__(self) -> None:
        self.id = str(self.id)
        if not self.label:
            self.label = self.id

    def to_node_graph_dict(self) -> dict[str, Any]:
        out: dict[str, Any] = {
            "id": self.id,
            "label": self.label,
            "subtitle": self.subtitle if self.subtitle else (str(self.value) if self.value is not None else ""),
        }
        if self.color is not None:
            out["color"] = self.color
        if self.icon is not None:
            out["icon"] = self.icon
        if self.status is not None:
            out["status"] = self.status
        if self.zone is not None:
            out["zone"] = self.zone
        if self.pos is not None:
            out["pos"] = self.pos
        if self.shape is not None:
            out["shape"] = self.shape
        if self.link is not None:
            out["link"] = self.link
        return out


@dataclass
class Edge:
    """Directed or undirected edge connecting `source` -> `target`."""

    source: str
    target: str
    weight: float = 1.0
    label: str = ""
    directed: bool = True
    color: str | None = None
    style: str = "solid"

    def __post_init__(self) -> None:
        self.source = self.source.id if isinstance(self.source, Node) else str(self.source)
        self.target = self.target.id if isinstance(self.target, Node) else str(self.target)
        self.weight = float(self.weight)

    def to_node_graph_dict(self, *, show_weight: bool = False) -> dict[str, Any]:
        lbl = self.label
        if not lbl and show_weight:
            lbl = str(int(self.weight)) if abs(self.weight - round(self.weight)) < 1e-6 else f"{self.weight:.2f}".rstrip("0").rstrip(".")
        out: dict[str, Any] = {
            "source": self.source,
            "target": self.target,
            "label": lbl,
            "directed": self.directed,
            "linestyle": self.style,
        }
        if self.color is not None:
            out["color"] = self.color
        return out


@dataclass
class WalkStep:
    """One atomic step of an animated graph algorithm traversal."""

    active_node: str | None = None
    from_node: str | None = None
    to_node: str | None = None
    visited: list[str] = field(default_factory=list)
    frontier: list[str] = field(default_factory=list)
    distances: dict[str, float] = field(default_factory=dict)
    path: list[str] = field(default_factory=list)
    caption: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "active_node": self.active_node,
            "from_node": self.from_node,
            "to_node": self.to_node,
            "visited": list(self.visited),
            "frontier": list(self.frontier),
            "distances": {k: float(v) for k, v in self.distances.items()},
            "path": list(self.path),
            "caption": self.caption,
        }


@dataclass
class GraphWalk:
    """Declarative step-by-step traversal animation trace (BFS, DFS, Dijkstra, Preorder, Custom)."""

    algorithm: str
    steps: list[WalkStep]
    path: list[str] = field(default_factory=list)
    speed: float = 1.0

    def to_dict(self) -> dict[str, Any]:
        return {
            "algorithm": self.algorithm,
            "steps": [s.to_dict() for s in self.steps],
            "path": list(self.path),
            "speed": max(0.15, float(self.speed)),
        }


def _nid(n: Node | str) -> str:
    return n.id if isinstance(n, Node) else str(n)


class Graph:
    """Classic directed or undirected graph object (`Node` + `Edge`) with built-in traversal & shortest-path animations."""

    def __init__(
        self,
        nodes: Sequence[Node | str] | None = None,
        edges: Sequence[Edge | tuple[Any, ...]] | None = None,
        *,
        directed: bool = True,
        default_layout: str = "layered",
        default_direction: str = "LR",
    ) -> None:
        self.directed: bool = bool(directed)
        self.default_layout: str = default_layout
        self.default_direction: str = default_direction
        self._nodes: dict[str, Node] = {}
        self._edges: list[Edge] = []

        if nodes:
            for n in nodes:
                if isinstance(n, Node):
                    self.add_node(n)
                else:
                    self.add_node(str(n))
        if edges:
            for e in edges:
                if isinstance(e, Edge):
                    self.add_edge(e)
                elif isinstance(e, tuple) and len(e) >= 2:
                    w = float(e[2]) if len(e) >= 3 else 1.0
                    lbl = str(e[3]) if len(e) >= 4 else ""
                    self.add_edge(e[0], e[1], weight=w, label=lbl)

    @property
    def nodes(self) -> list[Node]:
        return list(self._nodes.values())

    @property
    def edges(self) -> list[Edge]:
        return list(self._edges)

    def __contains__(self, node_id: object) -> bool:
        return _nid(node_id) in self._nodes if isinstance(node_id, (str, Node)) else False

    def __getitem__(self, node_id: str) -> Node:
        return self._nodes[str(node_id)]

    def __len__(self) -> int:
        return len(self._nodes)

    def add_node(
        self,
        node_or_id: Node | str,
        *,
        label: str = "",
        subtitle: str = "",
        value: Any = None,
        color: str | None = None,
        icon: Icon | None = None,
        status: str | None = None,
        zone: str | None = None,
        pos: tuple[float, float] | None = None,
        shape: str | None = None,
    ) -> Node:
        if isinstance(node_or_id, Node):
            node = node_or_id
        else:
            node = Node(
                id=str(node_or_id),
                label=label or str(node_or_id),
                subtitle=subtitle,
                value=value,
                color=color,
                icon=icon,
                status=status,
                zone=zone,
                pos=pos,
                shape=shape,
            )
        self._nodes[node.id] = node
        return node

    def add_edge(
        self,
        source_or_edge: Edge | Node | str,
        target: Node | str | None = None,
        *,
        weight: float = 1.0,
        label: str = "",
        color: str | None = None,
        style: str = "solid",
    ) -> Edge:
        if isinstance(source_or_edge, Edge):
            edge = source_or_edge
            edge.directed = self.directed
        else:
            if target is None:
                raise ValueError("Specify both source and target when calling add_edge(u, v).")
            edge = Edge(
                source=_nid(source_or_edge),
                target=_nid(target),
                weight=weight,
                label=label,
                directed=self.directed,
                color=color,
                style=style,
            )
        if edge.source not in self._nodes:
            self.add_node(edge.source)
        if edge.target not in self._nodes:
            self.add_node(edge.target)
        self._edges.append(edge)
        return edge

    def out_edges(self, node_or_id: Node | str) -> list[Edge]:
        u = _nid(node_or_id)
        if self.directed:
            return [e for e in self._edges if e.source == u]
        return [e for e in self._edges if e.source == u or e.target == u]

    def in_edges(self, node_or_id: Node | str) -> list[Edge]:
        u = _nid(node_or_id)
        if self.directed:
            return [e for e in self._edges if e.target == u]
        return [e for e in self._edges if e.source == u or e.target == u]

    def neighbors(self, node_or_id: Node | str) -> list[Node]:
        u = _nid(node_or_id)
        seen: list[str] = []
        for e in self.out_edges(u):
            v = e.target if e.source == u else e.source
            if v not in seen:
                seen.append(v)
        return [self._nodes[v] for v in seen if v in self._nodes]

    def degree(self, node_or_id: Node | str) -> int:
        u = _nid(node_or_id)
        if not self.directed:
            return len(self.out_edges(u))
        return len(self.in_edges(u)) + len(self.out_edges(u))

    def is_connected(self) -> bool:
        if not self._nodes:
            return True
        start = next(iter(self._nodes))
        visited: set[str] = {start}
        q: deque[str] = deque([start])
        while q:
            u = q.popleft()
            for e in self._edges:
                nxt = None
                if e.source == u:
                    nxt = e.target
                elif e.target == u:
                    nxt = e.source
                if nxt is not None and nxt not in visited:
                    visited.add(nxt)
                    q.append(nxt)
        return len(visited) == len(self._nodes)

    def has_cycle(self) -> bool:
        if self.directed:
            color: dict[str, int] = {nid: 0 for nid in self._nodes}  # 0=white, 1=gray, 2=black

            def _dfs(u: str) -> bool:
                color[u] = 1
                for nb in self.neighbors(u):
                    if color[nb.id] == 1:
                        return True
                    if color[nb.id] == 0 and _dfs(nb.id):
                        return True
                color[u] = 2
                return False

            return any(color[nid] == 0 and _dfs(nid) for nid in self._nodes)

        visited: set[str] = set()

        def _dfs_undir(u: str, parent: str | None) -> bool:
            visited.add(u)
            for nb in self.neighbors(u):
                if nb.id not in visited:
                    if _dfs_undir(nb.id, u):
                        return True
                elif nb.id != parent:
                    return True
            return False

        return any(nid not in visited and _dfs_undir(nid, None) for nid in self._nodes)

    def to_adjacency_matrix(self) -> tuple[list[list[float]], list[str]]:
        """Return `(matrix, node_labels)` directly usable in `fx.matrix(...)` / `fx.matshow(...)`."""
        ids = list(self._nodes.keys())
        idx = {nid: i for i, nid in enumerate(ids)}
        n = len(ids)
        mat = [[0.0 for _ in range(n)] for _ in range(n)]
        for e in self._edges:
            i, j = idx[e.source], idx[e.target]
            mat[i][j] = e.weight
            if not self.directed:
                mat[j][i] = e.weight
        return mat, ids

    # ------------------------------------------------------------------
    # Built-in Algorithm Traversal Generators (return `GraphWalk`)
    # ------------------------------------------------------------------

    def bfs(self, start: Node | str, *, target: Node | str | None = None, speed: float = 1.0) -> GraphWalk:
        s_id = _nid(start)
        t_id = _nid(target) if target is not None else None
        if s_id not in self._nodes:
            raise KeyError(f"Start node {s_id!r} not in Graph.")
        visited_order: list[str] = []
        visited_set: set[str] = {s_id}
        parent: dict[str, str | None] = {s_id: None}
        q: deque[tuple[str, str | None]] = deque([(s_id, None)])
        steps: list[WalkStep] = []
        found = False

        while q:
            u, prev = q.popleft()
            visited_order.append(u)
            frontier_ids = [x[0] for x in q]
            steps.append(
                WalkStep(
                    active_node=u,
                    from_node=prev,
                    to_node=u if prev is not None else None,
                    visited=list(visited_order),
                    frontier=frontier_ids,
                    caption=f"BFS · Visit {u}" if prev is None else f"BFS · {prev} → {u}",
                )
            )
            if t_id is not None and u == t_id:
                found = True
                break
            for nb in self.neighbors(u):
                if nb.id not in visited_set:
                    visited_set.add(nb.id)
                    parent[nb.id] = u
                    q.append((nb.id, u))

        path: list[str] = []
        if found and t_id is not None:
            cur: str | None = t_id
            while cur is not None:
                path.append(cur)
                cur = parent.get(cur)
            path.reverse()
            steps.append(
                WalkStep(
                    active_node=t_id,
                    visited=list(visited_order),
                    path=list(path),
                    caption=f"BFS · Path: {' → '.join(path)}",
                )
            )
        return GraphWalk(algorithm="bfs", steps=steps, path=path, speed=speed)

    def dfs(self, start: Node | str, *, target: Node | str | None = None, speed: float = 1.0) -> GraphWalk:
        s_id = _nid(start)
        t_id = _nid(target) if target is not None else None
        if s_id not in self._nodes:
            raise KeyError(f"Start node {s_id!r} not in Graph.")
        visited_order: list[str] = []
        visited_set: set[str] = set()
        parent: dict[str, str | None] = {s_id: None}
        stack: list[tuple[str, str | None]] = [(s_id, None)]
        steps: list[WalkStep] = []
        found = False

        while stack:
            u, prev = stack.pop()
            if u in visited_set:
                continue
            visited_set.add(u)
            visited_order.append(u)
            steps.append(
                WalkStep(
                    active_node=u,
                    from_node=prev,
                    to_node=u if prev is not None else None,
                    visited=list(visited_order),
                    frontier=[x[0] for x in stack if x[0] not in visited_set],
                    caption=f"DFS · Visit {u}" if prev is None else f"DFS · {prev} → {u}",
                )
            )
            if t_id is not None and u == t_id:
                found = True
                break
            nbs = self.neighbors(u)
            for nb in reversed(nbs):
                if nb.id not in visited_set:
                    parent.setdefault(nb.id, u)
                    stack.append((nb.id, u))

        path: list[str] = []
        if found and t_id is not None:
            cur: str | None = t_id
            while cur is not None:
                path.append(cur)
                cur = parent.get(cur)
            path.reverse()
            steps.append(
                WalkStep(
                    active_node=t_id,
                    visited=list(visited_order),
                    path=list(path),
                    caption=f"DFS · Path: {' → '.join(path)}",
                )
            )
        return GraphWalk(algorithm="dfs", steps=steps, path=path, speed=speed)

    def dijkstra(self, start: Node | str, *, target: Node | str | None = None, speed: float = 1.0) -> GraphWalk:
        s_id = _nid(start)
        t_id = _nid(target) if target is not None else None
        if s_id not in self._nodes:
            raise KeyError(f"Start node {s_id!r} not in Graph.")

        dist: dict[str, float] = {s_id: 0.0}
        parent: dict[str, str | None] = {s_id: None}
        visited_order: list[str] = []
        visited_set: set[str] = set()
        pq: list[tuple[float, str, str | None]] = [(0.0, s_id, None)]
        steps: list[WalkStep] = []

        while pq:
            d_u, u, prev = heapq.heappop(pq)
            if u in visited_set:
                continue
            visited_set.add(u)
            visited_order.append(u)
            steps.append(
                WalkStep(
                    active_node=u,
                    from_node=prev,
                    to_node=u if prev is not None else None,
                    visited=list(visited_order),
                    frontier=list({x[1] for x in pq if x[1] not in visited_set}),
                    distances=dict(dist),
                    caption=f"Dijkstra · Settle {u} (d={d_u:g})" if prev is None else f"Dijkstra · {prev} → {u} (d={d_u:g})",
                )
            )
            if t_id is not None and u == t_id:
                break
            for e in self.out_edges(u):
                v = e.target if e.source == u else e.source
                if v in visited_set:
                    continue
                nd = d_u + max(0.0, e.weight)
                if v not in dist or nd < dist[v]:
                    dist[v] = nd
                    parent[v] = u
                    heapq.heappush(pq, (nd, v, u))

        path: list[str] = []
        if t_id is not None and t_id in dist:
            cur: str | None = t_id
            while cur is not None:
                path.append(cur)
                cur = parent.get(cur)
            path.reverse()
            steps.append(
                WalkStep(
                    active_node=t_id,
                    visited=list(visited_order),
                    distances=dict(dist),
                    path=list(path),
                    caption=f"Shortest path: {' → '.join(path)} (cost={dist[t_id]:g})",
                )
            )
        return GraphWalk(algorithm="dijkstra", steps=steps, path=path, speed=speed)

    def custom_walk(
        self,
        steps: Sequence[WalkStep | tuple[str, str]],
        *,
        algorithm: str = "custom",
        path: Sequence[str] | None = None,
        speed: float = 1.0,
    ) -> GraphWalk:
        out_steps: list[WalkStep] = []
        visited: list[str] = []
        for item in steps:
            if isinstance(item, WalkStep):
                out_steps.append(item)
            else:
                u, v = _nid(item[0]), _nid(item[1])
                if u not in visited:
                    visited.append(u)
                if v not in visited:
                    visited.append(v)
                out_steps.append(
                    WalkStep(
                        active_node=v,
                        from_node=u,
                        to_node=v,
                        visited=list(visited),
                        caption=f"{u} → {v}",
                    )
                )
        return GraphWalk(
            algorithm=algorithm,
            steps=out_steps,
            path=list(path) if path is not None else [],
            speed=speed,
        )

    def to_node_graph(self, **kwargs: Any) -> Any:
        from .charts.node_graph import NodeGraph

        return NodeGraph(self, **kwargs)

    def show(self, **kwargs: Any) -> Any:
        return self.to_node_graph(**kwargs).show()


class DAG(Graph):
    """Directed Acyclic Graph — enforces acyclicity on every `add_edge` and provides `.topological_sort()`."""

    def __init__(
        self,
        nodes: Sequence[Node | str] | None = None,
        edges: Sequence[Edge | tuple[Any, ...]] | None = None,
        *,
        default_direction: str = "LR",
    ) -> None:
        super().__init__(nodes=nodes, edges=None, directed=True, default_layout="layered", default_direction=default_direction)
        if edges:
            for e in edges:
                if isinstance(e, Edge):
                    self.add_edge(e)
                elif isinstance(e, tuple) and len(e) >= 2:
                    w = float(e[2]) if len(e) >= 3 else 1.0
                    lbl = str(e[3]) if len(e) >= 4 else ""
                    self.add_edge(e[0], e[1], weight=w, label=lbl)

    def add_edge(
        self,
        source_or_edge: Edge | Node | str,
        target: Node | str | None = None,
        *,
        weight: float = 1.0,
        label: str = "",
        color: str | None = None,
        style: str = "solid",
    ) -> Edge:
        edge = super().add_edge(
            source_or_edge,
            target,
            weight=weight,
            label=label,
            color=color,
            style=style,
        )
        if self.has_cycle():
            self._edges.pop()
            raise ValueError(f"Adding edge {edge.source!r} -> {edge.target!r} would create a cycle in DAG.")
        return edge

    def topological_sort(self) -> list[str]:
        in_deg: dict[str, int] = {nid: 0 for nid in self._nodes}
        for e in self._edges:
            in_deg[e.target] += 1
        q: deque[str] = deque([nid for nid, d in in_deg.items() if d == 0])
        order: list[str] = []
        while q:
            u = q.popleft()
            order.append(u)
            for nb in self.neighbors(u):
                in_deg[nb.id] -= 1
                if in_deg[nb.id] == 0:
                    q.append(nb.id)
        return order


class Tree(DAG):
    """Rooted Directed Acyclic Connected Tree — enforces at most 1 parent per node, defaults to top-down `'TB'` layout, and provides tree traversals."""

    def __init__(
        self,
        root: Node | str | None = None,
        *,
        default_direction: str = "TB",
    ) -> None:
        super().__init__(default_direction=default_direction)
        self._root: str | None = None
        if root is not None:
            n = self.add_node(root)
            self._root = n.id

    @property
    def root(self) -> str | None:
        if self._root is not None:
            return self._root
        for nid in self._nodes:
            if not self.in_edges(nid):
                return nid
        return next(iter(self._nodes), None)

    def add_edge(
        self,
        source_or_edge: Edge | Node | str,
        target: Node | str | None = None,
        *,
        weight: float = 1.0,
        label: str = "",
        color: str | None = None,
        style: str = "solid",
    ) -> Edge:
        tgt_id = source_or_edge.target if isinstance(source_or_edge, Edge) else _nid(target) if target is not None else ""
        if tgt_id and tgt_id in self._nodes and (len(self.in_edges(tgt_id)) > 0 or tgt_id == self._root):
            raise ValueError(f"Node {tgt_id!r} already has a parent (or is root) in Tree.")
        edge = super().add_edge(
            source_or_edge,
            target,
            weight=weight,
            label=label,
            color=color,
            style=style,
        )
        if self._root is None:
            self._root = edge.source
        return edge

    def add_child(
        self,
        parent: Node | str,
        child: Node | str,
        *,
        weight: float = 1.0,
        label: str = "",
        color: str | None = None,
        icon: Icon | None = None,
    ) -> Node:
        p_id = _nid(parent)
        if p_id not in self._nodes:
            self.add_node(parent)
        if isinstance(child, Node):
            c_node = self.add_node(child)
        else:
            c_node = self.add_node(str(child), color=color, icon=icon)
        self.add_edge(p_id, c_node.id, weight=weight, label=label)
        return c_node

    def parent(self, node_or_id: Node | str) -> str | None:
        inc = self.in_edges(node_or_id)
        return inc[0].source if inc else None

    def children(self, node_or_id: Node | str) -> list[Node]:
        return self.neighbors(node_or_id)

    def depth(self, node_or_id: Node | str) -> int:
        d = 0
        cur: str | None = _nid(node_or_id)
        while cur is not None:
            p = self.parent(cur)
            if p is None:
                break
            d += 1
            cur = p
        return d

    def height(self) -> int:
        return max((self.depth(nid) for nid in self._nodes), default=0)

    def leaves(self) -> list[str]:
        r = self.root
        if r is None:
            return []
        result: list[str] = []

        def _collect(u: str) -> None:
            ch = self.children(u)
            if not ch:
                result.append(u)
            else:
                for c in ch:
                    _collect(c.id)

        _collect(r)
        return result

    def preorder(self, *, speed: float = 1.0) -> GraphWalk:
        r = self.root
        if r is None:
            return GraphWalk(algorithm="preorder", steps=[], speed=speed)
        steps: list[WalkStep] = []
        visited: list[str] = []

        def _visit(u: str, prev: str | None) -> None:
            visited.append(u)
            steps.append(
                WalkStep(
                    active_node=u,
                    from_node=prev,
                    to_node=u if prev is not None else None,
                    visited=list(visited),
                    caption=f"Preorder · {u}" if prev is None else f"Preorder · {prev} → {u}",
                )
            )
            for ch in self.children(u):
                _visit(ch.id, u)

        _visit(r, None)
        return GraphWalk(algorithm="preorder", steps=steps, speed=speed)

    def postorder(self, *, speed: float = 1.0) -> GraphWalk:
        r = self.root
        if r is None:
            return GraphWalk(algorithm="postorder", steps=[], speed=speed)
        steps: list[WalkStep] = []
        visited: list[str] = []

        def _visit(u: str, prev: str | None) -> None:
            for ch in self.children(u):
                _visit(ch.id, u)
            visited.append(u)
            steps.append(
                WalkStep(
                    active_node=u,
                    from_node=prev,
                    to_node=u if prev is not None else None,
                    visited=list(visited),
                    caption=f"Postorder · {u}",
                )
            )

        _visit(r, None)
        return GraphWalk(algorithm="postorder", steps=steps, speed=speed)
