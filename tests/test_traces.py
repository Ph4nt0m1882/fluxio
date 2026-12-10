from __future__ import annotations

import time
from pathlib import Path

import fluxio as fx


def test_traces_builder_hierarchy_self_time_and_links() -> None:
    tr = fx.traces(title="RAG Inference Trace", unit="ms")
    tr.span(
        "req",
        "POST /chat",
        start=0,
        duration=420,
        service="gateway",
        description="Incoming user chat completion request",
        link="https://grafana.example.com/explore?trace=req-1",
    )
    tr.span("auth", "auth.verify", start=5, duration=40, parent="req", service="auth")
    tr.span(
        "rag",
        "rag.search",
        start=50,
        duration=180,
        parent="req",
        service="retrieval",
        description="Hybrid dense + BM25 search",
    )
    tr.span("emb", "embed.query", start=55, duration=60, parent="rag", service="gpu")
    tr.span(
        "db",
        "qdrant.knn",
        start=115,
        duration=110,
        parent="rag",
        service="vector-db",
        status="warn",
        link="https://qdrant.example.com/collections/docs",
    )
    tr.span("llm", "llm.generate", start=235, duration=185, parent="req", service="inference")

    spec = tr.to_spec()
    assert spec["cells"][0]["kind"] == "traces"
    cell = spec["cells"][0]
    spans = {s["id"]: s for s in cell["spans"]}

    assert spans["req"]["depth"] == 0
    assert spans["req"]["has_children"] is True
    assert spans["req"]["description"] == "Incoming user chat completion request"
    assert spans["req"]["link"] == "https://grafana.example.com/explore?trace=req-1"

    assert spans["rag"]["depth"] == 1
    assert spans["rag"]["has_children"] is True
    assert spans["emb"]["depth"] == 2
    assert spans["db"]["depth"] == 2
    assert spans["db"]["status"] == "warn"
    assert spans["db"]["link"] == "https://qdrant.example.com/collections/docs"

    # Self time of rag (180) minus children emb (60) + db (110) = 10 ms
    assert abs(spans["rag"]["self_time"] - 10.0) < 1e-6
    assert abs(spans["emb"]["self_time"] - 60.0) < 1e-6

    # Critical path should include root and the longest leaf branch
    assert spans["req"]["on_critical_path"] is True
    assert spans["llm"]["on_critical_path"] is True

    # Service legend contains all distinct services
    svc_labels = [it["label"] for it in cell["service_legend"]]
    assert set(svc_labels) == {"gateway", "auth", "retrieval", "gpu", "vector-db", "inference"}


def test_traces_record_context_manager_and_waterfall_alias(tmp_path: Path) -> None:
    tr = fx.waterfall(title="Recorded Python Pipeline", unit="ms")
    with tr.record("pipeline", service="app", description="Top-level pipeline"):
        with tr.record("step_a", service="cpu", link="https://docs.python.org"):
            time.sleep(0.005)
        with tr.record("step_b", service="io"):
            time.sleep(0.005)

    spec = tr.to_spec()
    cell = spec["cells"][0]
    assert len(cell["spans"]) == 3
    assert cell["spans"][0]["name"] == "pipeline"
    assert cell["spans"][1]["parent"] == cell["spans"][0]["id"]
    assert cell["spans"][1]["link"] == "https://docs.python.org"
    assert cell["spans"][2]["parent"] == cell["spans"][0]["id"]
    assert cell["spans"][0]["duration"] > 0.0

    # Export PNG, SVG (with clickable anchor), and TUI text
    png_path = tmp_path / "trace.png"
    svg_path = tmp_path / "trace.svg"
    tr.save(png_path)
    tr.save(svg_path)
    assert png_path.exists() and png_path.stat().st_size > 1000
    svg_txt = svg_path.read_text(encoding="utf-8")
    assert "https://docs.python.org" in svg_txt
    assert "pipeline" in tr.to_text()


def test_traces_figure_grid_and_tree_ingestion() -> None:
    tree = fx.Tree(
        fx.Node("root", "Request", value={"start": 0, "duration": 100, "service": "api"})
    )
    tree.add_child(
        "root",
        fx.Node("child", "DB Query", value={"start": 20, "duration": 60, "service": "db"}),
    )

    fig = fx.Figure(rows=1, cols=2, title="Traces & Waterfall")
    c0 = fig[0, 0].traces(tree, card_title="From fx.Tree")
    c1 = fig[0, 1].waterfall(
        [
            {"id": "a", "name": "Init", "start": 0, "duration": 30, "service": "boot"},
            {"id": "b", "name": "Run", "start": 30, "duration": 70, "parent": "a", "service": "worker"},
        ],
        card_title="From List",
    )
    assert isinstance(c0, fx.Traces)
    assert isinstance(c1, fx.Traces)
    spec = fig.to_spec()
    assert len(spec["cells"]) == 2
    assert spec["cells"][0]["kind"] == "traces"
    assert spec["cells"][1]["kind"] == "traces"
    assert len(spec["cells"][0]["spans"]) == 2
    assert len(spec["cells"][1]["spans"]) == 2


def test_universal_clickable_links_across_charts_and_figure(tmp_path: Path) -> None:
    fig = fx.Figure(
        rows=1,
        cols=2,
        title="Universal Source Links",
        link="https://github.com/fluxio",
        link_label="Repo",
    )
    fig[0, 0].plot(
        [0, 1, 2],
        [1, 3, 2],
        label="Loss",
        link="https://arxiv.org/abs/1706.03762",
        link_label="Paper",
    )
    fig[0, 1].bar(
        ["A", "B"],
        [10, 20],
        label="Throughput",
        link="https://grafana.com",
    )
    spec = fig.to_spec()
    assert spec["link"] == "https://github.com/fluxio"
    assert spec["link_label"] == "Repo"
    assert spec["cells"][0]["link"] == "https://arxiv.org/abs/1706.03762"
    assert spec["cells"][0]["link_label"] == "Paper"
    assert spec["cells"][1]["link"] == "https://grafana.com"

    svg_path = tmp_path / "links.svg"
    png_path = tmp_path / "links.png"
    fig.save(svg_path)
    fig.save(png_path)
    svg_txt = svg_path.read_text(encoding="utf-8")
    assert "https://github.com/fluxio" in svg_txt
    assert "https://arxiv.org/abs/1706.03762" in svg_txt
    assert "https://grafana.com" in svg_txt
    assert png_path.exists() and png_path.stat().st_size > 1000


def test_per_element_ssh_links_on_bar_and_node_graph() -> None:
    b = fx.barh(
        ["nas-01:/data", "gpu-01:/scratch"],
        [91, 42],
        links=["ssh://ops@nas-01/data", "ssh://ops@gpu-01/scratch"],
        sort="asc",
    )
    b_spec = b.to_spec()["cells"][0]
    # Sorted ascending -> gpu-01 (42) comes first, nas-01 (91) second
    assert b_spec["categories"] == ["gpu-01:/scratch", "nas-01:/data"]
    assert b_spec["series"][0]["links"] == [
        "ssh://ops@gpu-01/scratch",
        "ssh://ops@nas-01/data",
    ]

    g = fx.node_graph()
    g.node("srv", "Server", link="ssh://admin@10.0.0.5/var/log")
    g_spec = g.to_spec()["cells"][0]
    assert g_spec["nodes"][0]["link"] == "ssh://admin@10.0.0.5/var/log"


