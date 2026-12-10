from __future__ import annotations

from pathlib import Path

import fluxio as fx


def test_flame_graph_folded_stacks_and_layout_math() -> None:
    stacks = {
        "app.main;torch.train;torch.forward": 120.0,
        "app.main;torch.train;torch.backward": 180.0,
        "app.main;torch.train;optim.step": 60.0,
        "app.main;io.dataloader": 40.0,
    }
    fg = fx.flame_graph(stacks, palette="package", direction="icicle", unit="ms", title="Training Profile")
    spec = fg.to_spec()
    assert spec["cells"][0]["kind"] == "flame_graph"
    cell = spec["cells"][0]
    assert cell["palette"] == "package"
    assert cell["direction"] == "icicle"
    assert abs(cell["total_value"] - 400.0) < 1e-6

    frames = {f["name"]: f for f in cell["frames"]}
    assert "app.main" in frames
    assert abs(frames["app.main"]["x0"] - 0.0) < 1e-6
    assert abs(frames["app.main"]["x1"] - 1.0) < 1e-6
    assert frames["app.main"]["depth"] == 0
    assert abs(frames["torch.train"]["value"] - 360.0) < 1e-6
    assert abs(frames["torch.backward"]["pct"] - 45.0) < 1e-4
    assert frames["torch.backward"]["package"] == "torch"
    assert frames["io.dataloader"]["package"] == "io"


def test_flame_graph_profile_context_manager_and_exports(tmp_path: Path) -> None:
    def _inner_work(n: int) -> int:
        total = 0
        for i in range(n):
            total += i * i
        return total

    def _outer_work() -> int:
        return _inner_work(8000) + _inner_work(4000)

    fg = fx.flame_graph(title="Live Python cProfile", unit="ms")
    with fg.profile():
        _outer_work()

    spec = fg.to_spec()
    cell = spec["cells"][0]
    assert len(cell["frames"]) >= 2
    assert cell["total_value"] > 0.0
    # cProfile frames carry vscode://file/... links to jump directly to source
    assert any((f.get("link") or "").startswith("vscode://file/") for f in cell["frames"])

    png_path = tmp_path / "flame.png"
    svg_path = tmp_path / "flame.svg"
    fg.save(png_path)
    fg.save(svg_path)
    assert png_path.exists() and png_path.stat().st_size > 1000
    assert "<svg" in svg_path.read_text(encoding="utf-8")
    assert len(fg.to_text()) > 20


def test_flame_graph_figure_grid_and_diff_mode() -> None:
    fig = fx.Figure(rows=1, cols=2, title="Flame vs Icicle Diff")
    c0 = fig[0, 0].flame_graph(
        {"root;parse": 30, "root;compute": 70},
        direction="flame",
        palette="flame",
        card_title="Classic Flame",
    )
    c1 = fig[0, 1].flame_graph(
        [
            {"stack": "root;query", "value": 80, "diff": 0.45, "link": "vscode://file/app/db.py:42"},
            {"stack": "root;cache", "value": 20, "diff": -0.35},
        ],
        direction="icicle",
        palette="diff",
        card_title="Regression Diff",
    )
    assert isinstance(c0, fx.FlameGraph)
    assert isinstance(c1, fx.FlameGraph)
    spec = fig.to_spec()
    assert len(spec["cells"]) == 2
    assert spec["cells"][0]["direction"] == "flame"
    assert spec["cells"][1]["palette"] == "diff"
    frames1 = {f["name"]: f for f in spec["cells"][1]["frames"]}
    assert frames1["query"]["diff"] == 0.45
    assert frames1["query"]["link"] == "vscode://file/app/db.py:42"
