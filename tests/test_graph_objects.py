"""TDD tests for `fx.Node`, `fx.Edge`, `fx.Graph`, `fx.DAG`, `fx.Tree`, and algorithm traversal animations (`walk=`)."""

from __future__ import annotations

from pathlib import Path
import pytest

import fluxio as fx
from fluxio.graph import DAG, Edge, Graph, GraphWalk, Node, Tree


def test_graph_node_edge_basics_and_adjacency() -> None:
    g = Graph(directed=True)
    a = g.add_node("A", label="Alpha")
    b = g.add_node("B", label="Beta")
    c = g.add_node("C", label="Gamma")
    e1 = g.add_edge(a, b, weight=2.5)
    e2 = g.add_edge("B", "C", weight=1.5)

    assert isinstance(a, Node)
    assert isinstance(e1, Edge)
    assert "A" in g and "Z" not in g
    assert g["A"] is a
    assert [n.id for n in g.neighbors("A")] == ["B"]
    assert g.degree("B") == 2
    assert g.has_cycle() is False
    assert g.is_connected() is True

    adj, labels = g.to_adjacency_matrix()
    assert labels == ["A", "B", "C"]
    assert adj == [
        [0.0, 2.5, 0.0],
        [0.0, 0.0, 1.5],
        [0.0, 0.0, 0.0],
    ]

    # Adding cycle C -> A makes has_cycle() True
    g.add_edge(c, a)
    assert g.has_cycle() is True
    assert e2.weight == 1.5


def test_dag_and_tree_invariants() -> None:
    dag = DAG()
    dag.add_edge("A", "B")
    dag.add_edge("B", "C")
    dag.add_edge("A", "C")
    assert dag.topological_sort() == ["A", "B", "C"]
    with pytest.raises(ValueError, match="cycle"):
        dag.add_edge("C", "A")

    tree = Tree(root="R")
    tree.add_child("R", "L")
    tree.add_child("R", "D")
    tree.add_child("L", "LL")
    tree.add_child("L", "LR")
    assert tree.root == "R"
    assert tree.parent("LL") == "L"
    assert [n.id for n in tree.children("L")] == ["LL", "LR"]
    assert tree.depth("LL") == 2
    assert tree.height() == 2
    assert tree.leaves() == ["LL", "LR", "D"]

    # Tree must reject second parent (would violate tree invariant)
    with pytest.raises(ValueError, match="parent"):
        tree.add_child("D", "LL")


def test_bfs_dfs_dijkstra_and_tree_walks() -> None:
    g = Graph(directed=True)
    g.add_edge("A", "B", weight=4)
    g.add_edge("A", "C", weight=1)
    g.add_edge("C", "B", weight=2)
    g.add_edge("B", "D", weight=1)
    g.add_edge("C", "D", weight=5)

    w_bfs = g.bfs("A", target="D")
    assert isinstance(w_bfs, GraphWalk)
    assert w_bfs.algorithm == "bfs"
    assert len(w_bfs.steps) >= 3
    assert w_bfs.path[0] == "A" and w_bfs.path[-1] == "D"

    w_dfs = g.dfs("A")
    assert w_dfs.algorithm == "dfs"
    assert len(w_dfs.steps) >= 4

    w_dij = g.dijkstra("A", target="D")
    assert w_dij.algorithm == "dijkstra"
    assert w_dij.path == ["A", "C", "B", "D"]
    assert w_dij.steps[-1].distances["D"] == 4.0

    tree = Tree(root="1")
    tree.add_child("1", "2")
    tree.add_child("1", "3")
    tree.add_child("2", "4")
    w_pre = tree.preorder()
    assert [s.active_node for s in w_pre.steps] == ["1", "2", "4", "3"]
    w_post = tree.postorder()
    assert [s.active_node for s in w_post.steps] == ["4", "2", "3", "1"]


def test_node_graph_accepts_graph_tree_and_walk(tmp_path: Path) -> None:
    g = fx.Graph(directed=True)
    g.add_edge("S", "A", weight=2)
    g.add_edge("S", "B", weight=5)
    g.add_edge("A", "T", weight=3)
    g.add_edge("B", "T", weight=1)

    walk = g.dijkstra("S", target="T")
    fig = fx.Figure(1, 2, title="Graph & Tree Walks", size=(960, 440))
    fig[0, 0].node_graph(g, walk=walk, speed=1.2, label="Dijkstra")

    tr = fx.Tree(root="Root")
    tr.add_child("Root", "Left")
    tr.add_child("Root", "Right")
    fig[0, 1].node_graph(tr, walk=tr.preorder(), label="Tree Preorder")

    spec = fig.to_spec()
    c0, c1 = spec["cells"][0], spec["cells"][1]
    assert c0["kind"] == "node_graph"
    assert c0["dynamic"] is True
    assert c0["walk"]["algorithm"] == "dijkstra"
    assert c0["walk"]["path"] == ["S", "A", "T"]
    assert len(c0["walk"]["steps"]) >= 4

    assert c1["kind"] == "node_graph"
    assert c1["direction"] == "TB"
    assert c1["walk"]["algorithm"] == "preorder"

    png = tmp_path / "graph_walk.png"
    svg = tmp_path / "graph_walk.svg"
    fig.save(png)
    fig.save(svg)
    assert png.exists() and png.stat().st_size > 2000
    assert svg.exists() and "Dijkstra" in svg.read_text(encoding="utf-8")
