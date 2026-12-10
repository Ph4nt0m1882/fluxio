# `NodeGraph` — Network Topologies & Architecture Graphs (`fx.NodeGraph` / `fx.node_graph` / `fig.node_graph()`)

**OOP Hierarchy**: `Visual` → `Scene` → **`NodeGraph`**

Declarative, zero-dependency network topology and architecture graph visualization built for **cybersecurity attack-path diagrams, DMZ / VLAN segmentation, OT/IT convergence maps, and microservice meshes**:

- **Declarative Builder & Shorthand Ingestion** — chain `.node(...)`, `.edge(...)`, and `.zone(...)`, or pass a single-call `nodes` + `edges` dict/sequence (plus NetworkX-like `.nodes` / `.edges` graph objects). Missing endpoints referenced in `.edge(src, dst)` are created automatically.
- **Three Deterministic Layouts + Manual Coordinates**
  - `layout="layered"` *(default)* — Sugiyama-style longest-path tiering with 4-pass barycenter crossing minimization and `direction="LR" | "RL" | "TB" | "BT"` (with optional per-node `layer=int` pins).
  - `layout="force"` — seeded deterministic Fruchterman–Reingold spring layout (`seed=42`) with automatic intra-zone cohesion.
  - `layout="circular"` — clean ring layout grouped by network `zone`.
  - Per-node `pos=(x, y)` overrides in `[0, 1] × [0, 1]` (or arbitrary coordinates normalized automatically).
- **Network-First Visual Primitives**
  - **Subnet / VLAN Enclosures (`.zone(...)` / `zone="..."`)** — automatic rounded dashed bounding boxes with floating zone badges behind member nodes.
  - **`"card"` & `"circle"` Node Shapes** — `"card"` renders a hardware/service card with `fx.Icon`, bold label, monospace IP/port `subtitle`, accent bar, and glowing `status="ok" | "warn" | "crit" | "idle"` LED; `"circle"` renders a compact router/endpoint medallion with icon and label underneath.
  - **Boundary-Clipped Bezier Links & Animated Packets** — arrowheads clip cleanly to the exact outer perimeter of rectangular cards and circular medallions, opposing/parallel links curve apart automatically, protocol pills sit at curve midpoints, and `animate=True` streams glowing packet comets along active flows.
- **Interactive `<canvas>` Spotlight & Drag-and-Drop** — hovering any node or link spotlights its 1-hop neighborhood with a rich metadata tooltip (`Role / Addr`, `Zone`, `Status`, `Links`, custom `details`), and `draggable=True` lets viewers reposition nodes live with the pointer while edges and subnet zones follow in real time.
- **First-Class Graph Data Structures & Algorithm Animations (`fx.Graph`, `fx.DAG`, `fx.Tree`)** — construct classic object-oriented graphs with `fx.Node`, `fx.Edge`, `fx.Graph`, acyclic `fx.DAG` (`.topological_sort()`), and rooted `fx.Tree` (`.add_child()`, `.depth()`, `.height()`, `.leaves()`), then pass them directly to `fx.node_graph(g, walk=g.dijkstra("A", target="F"))` to animate BFS, DFS, Dijkstra shortest-path, Preorder/Postorder, or custom walks with a glowing edge-gliding orb, live `d=` distance badges, and Play/Pause/Replay controls.

![NodeGraph Preview](../assets/charts/node_graph.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone NodeGraph
fx.NodeGraph(
    nodes: Sequence[Any] | Mapping[str, Any] | Any = None,
    edges: Sequence[Any] | None = None,
    *,
    layout: str = "layered",        # "layered" | "force" | "circular" | "manual"
    direction: str = "LR",          # "LR" | "RL" | "TB" | "BT" (for layout="layered")
    node_shape: str = "card",       # Default node shape: "card" | "circle"
    directed: bool = True,          # Default directional arrowheads on edges
    draggable: bool = True,         # Interactive node drag-and-drop on HTML5 <canvas>
    seed: int = 42,                 # Deterministic RNG seed for layout="force"
    walk: GraphWalk | None = None,  # Algorithm traversal animation (g.bfs(), g.dfs(), g.dijkstra(), tree.preorder())
    speed: float = 1.0,             # Walk playback speed in steps/second
    card_title: str = "",
    label: str = "",
    color: str | None = None,
    description: str = "",
    size: tuple[int, int] = (860, 500),
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
)

# Functional alias & Figure / SubplotSlot methods:
fx.node_graph(nodes=None, edges=None, *, layout="layered", direction="LR", ...) -> NodeGraph
fig.node_graph(nodes=None, edges=None, *, layout="layered", direction="LR", row=None, col=None, ...) -> NodeGraph
```

## Builder Methods

| Method | Description |
| :--- | :--- |
| `.node(node_id, label=None, *, subtitle="", icon=None, status=None, zone=None, color=None, shape=None, pos=None, layer=None, details=None)` | Add or update a network node (`status` accepts `"ok"`, `"warn"`, `"crit"`, `"idle"`, `"up"`, `"down"`, or a hex color). |
| `.edge(source, target, *, label="", color=None, linestyle="solid", linewidth=2.0, directed=None, bidirectional=False, animate=False, curvature=None)` | Add a link between `source` and `target` (`linestyle="solid" \| "dashed" \| "dotted"`, `animate=True` for glowing packet comets). |
| `.zone(zone_id, *, label=None, color=None)` | Customize the display title and border/badge color of a subnet/VLAN enclosure referenced by `zone="..."` on nodes. |

## Examples

### 1. Segmented DMZ & Core Network with Attack Path

```python
import fluxio as fx

g = fx.node_graph(
    layout="layered",
    direction="LR",
    title="Segmented OT/IT Architecture & Lateral Movement Path",
)
g.zone("dmz", label="DMZ (VLAN 10)", color="#38bdf8")
g.zone("core", label="Internal Core (VLAN 20)", color="#a855f7")

g.node("inet", "Internet", shape="circle", icon=fx.Icon.lucide("globe", force_color=True), color="#94a3b8")
g.node("waf", "WAF Proxy", subtitle="10.0.10.4 :443", zone="dmz", status="ok", icon=fx.Icon.lucide("shield", force_color=True))
g.node("vpn", "Legacy VPN", subtitle="10.0.10.9 :1194", zone="dmz", status="warn", icon=fx.Icon.lucide("key", force_color=True))
g.node("api", "API Gateway", subtitle="10.0.20.15", zone="core", status="ok", icon=fx.Icon.lucide("server", force_color=True))
g.node("plc", "Cold-Room PLC", subtitle="10.0.20.88 :502", zone="core", status="crit", icon=fx.Icon.lucide("cpu", force_color=True))

g.edge("inet", "waf", label="TLS 1.3", color="#38bdf8", animate=True)
g.edge("inet", "vpn", label="Exposed UDP", color="#f59e0b", linestyle="dashed")
g.edge("waf", "api", label="mTLS :8443", color="#10b981", animate=True)
g.edge("vpn", "plc", label="Modbus Pivot", color="#f43f5e", linestyle="dashed", animate=True)
g.show()
```

### 2. Multi-Panel Subplot Comparison (`fig.node_graph()`)

```python
import fluxio as fx

fig = fx.Figure(rows=1, cols=2, title="Topology Layouts", size=(1080, 460))
fig[0, 0].node_graph(
    edges=[("Edge", "Core", {"label": "10G"}), ("Core", "DB-1"), ("Core", "DB-2")],
    layout="layered",
    card_title="Hierarchical (LR)",
)
fig[0, 1].node_graph(
    edges=[("N1", "N2"), ("N2", "N3"), ("N3", "N4"), ("N4", "N1"), ("N1", "N3")],
    layout="circular",
    node_shape="circle",
    directed=False,
    card_title="Ring Mesh (Circular)",
)
fig.save("topologies.png")
```

### 3. Classic `fx.Graph` / `fx.Tree` & Animated Algorithm Walks (`walk=`)

```python
import fluxio as fx

g = fx.Graph(directed=True)
for u, v, w in [("A", "B", 4), ("A", "C", 2), ("C", "B", 1), ("B", "D", 5), ("C", "D", 8), ("B", "E", 2), ("E", "D", 1)]:
    g.add_edge(u, v, weight=w)

walk = g.dijkstra("A", target="D", speed=1.1)
fx.node_graph(g, walk=walk, node_shape="circle", title="Dijkstra Shortest Path (A → D)").show()

tree = fx.Tree("Root")
tree.add_child("Root", "Left")
tree.add_child("Root", "Right")
tree.add_child("Left", "LL")
tree.add_child("Left", "LR")
fx.node_graph(tree, walk=tree.preorder(speed=1.2), title="Tree Preorder Traversal").show()
```
