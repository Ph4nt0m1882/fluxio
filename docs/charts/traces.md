# `Traces` — Hierarchical Waterfall & Distributed Tracing (`fx.Traces` / `fx.traces` / `fx.waterfall`)

**OOP Hierarchy**: `Visual` → `Scene` → **`Traces`**

Interactive hierarchical waterfall chart for **distributed traces (OpenTelemetry / Jaeger / Tempo), Chrome DevTools-style network waterfalls, and AI/RAG inference profiling**:

- **Parent-Child Span Tree + Aligned Waterfall Timeline** — indented tree connectors on the left with interactive collapse/expand chevrons (`▼` / `▶`) paired with synchronized horizontal timing bars on the right.
- **Descriptions & Clickable External Links (`description=`, `link=`)** — attach human-readable context and clickable URLs (Grafana Explore, Jaeger, GitHub, docs) to any span; displays a clickable `↗` pill on HTML5 `<canvas>` and native `<a href="...">` anchors in SVG exports.
- **Critical Path & Self-Time Breakdown** — automatically computes exclusive `self_time` (subtracting overlapping children) and highlights the longest critical path (`critical_path=True`).
- **Grafana-Style Service Legend Filter** — click any service badge in the legend to isolate or toggle spans by service.
- **Live Python Context Manager (`with tr.record(...)`)** — profile real Python code with zero boilerplate and automatic parent-child nesting.

![Traces Preview](../assets/charts/traces.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Traces / Waterfall
fx.Traces(
    spans: Sequence[Mapping[str, Any]] | fx.Tree | None = None,
    *,
    unit: str = "ms",               # Duration unit ("ms", "s", "µs", ...)
    critical_path: bool = True,     # Highlight spans on the longest critical path
    show_duration: bool = True,     # Show duration labels next to waterfall bars
    show_service: bool = True,      # Show service legend
    card_title: str = "",
    label: str = "",
    color: str | None = None,
    description: str = "",
    size: tuple[int, int] = (920, 480),
    title: str = "",
    subtitle: str = "",
    theme: str = "dark",
)

# Functional aliases & Figure / SubplotSlot methods:
fx.traces(spans=None, *, unit="ms", critical_path=True, ...) -> Traces
fx.waterfall(spans=None, *, unit="ms", critical_path=True, ...) -> Traces
fig.traces(spans=None, *, unit="ms", critical_path=True, row=None, col=None, ...) -> Traces
fig.waterfall(spans=None, *, unit="ms", critical_path=True, row=None, col=None, ...) -> Traces
```

## Builder & Profiling Methods

| Method | Description |
| :--- | :--- |
| `.span(span_id, name=None, *, start=0.0, duration=0.0, parent=None, service="", description="", link=None, status="ok", color=None, icon=None, tags=None)` | Add or update a span in the trace hierarchy (`status="ok" \| "warn" \| "error"`). |
| `with tr.record(name, *, service="python", description="", link=None, color=None, icon=None, tags=None):` | Context manager that measures real wall-clock execution time and nests spans automatically. |

## Examples

### 1. RAG & LLM Inference Waterfall with Clickable Links

```python
import fluxio as fx

tr = fx.traces(title="RAG Inference Trace (POST /chat)", unit="ms")
tr.span("req", "POST /chat", start=0, duration=420, service="gateway",
        description="Incoming user chat completion", link="https://grafana.com",
        icon=fx.Icon.lucide("globe", force_color=True))
tr.span("auth", "auth.verify", start=4, duration=42, parent="req", service="auth",
        description="JWT signature verification")
tr.span("rag", "rag.search", start=48, duration=178, parent="req", service="retrieval",
        description="Hybrid dense + BM25 retrieval")
tr.span("emb", "embed.query", start=52, duration=58, parent="rag", service="gpu",
        description="BGE-M3 embedding on GPU")
tr.span("db", "qdrant.knn", start=112, duration=112, parent="rag", service="vector-db",
        status="warn", description="High p99 latency on shard-3",
        link="https://qdrant.tech")
tr.span("llm", "llm.generate", start=230, duration=190, parent="req", service="inference",
        description="vLLM streaming generation (128 tokens)")
tr.span("prefill", "vllm.prefill", start=232, duration=38, parent="llm", service="inference")
tr.span("decode", "vllm.decode", start=270, duration=148, parent="llm", service="inference")
tr.show()
```

### 2. Automatic Python Execution Profiling (`with tr.record(...)`)

```python
import time
import fluxio as fx

tr = fx.waterfall(title="Live Recorded Python Pipeline", unit="ms")
with tr.record("pipeline", service="app", description="End-to-end ETL job"):
    with tr.record("load_data", service="io"):
        time.sleep(0.02)
    with tr.record("transform", service="cpu"):
        time.sleep(0.03)
tr.show()
```
