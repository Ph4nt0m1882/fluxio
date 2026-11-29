"""Tests for Grafana-style `Plot(..., stack=...)` and `fx.stackplot` / `fig.stackplot`
across all 3 renderers (TypeScript JSON protocol, Pillow/SVG headless exporter, ANSI TrueColor TUI)."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image
import pytest

import fluxio as fx
from fluxio.charts.base import Visual
from fluxio.charts.families import Axis2D


def test_plot_stack_modes_and_stackplot_aliases():
    xs = [0.0, 1.0, 2.0, 3.0]
    y1 = [10.0, 20.0, 15.0, 25.0]
    y2 = [5.0, 10.0, 20.0, 15.0]
    y3 = [5.0, 10.0, 5.0, 10.0]

    # 1. Grafana-style stack=True directly on fx.Plot
    p = fx.Plot(xs, y1, label="Weights", stack=True).plot(xs, y2, label="KV Cache").plot(xs, y3, label="Activations")
    assert isinstance(p, fx.Plot)
    assert isinstance(p, Axis2D)
    assert isinstance(p, Visual)
    spec = p.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "plot"
    assert cell["stack"] == "normal"
    assert len(cell["series"]) == 3

    # 2. Matplotlib-style multi-arg fx.stackplot(x, y1, y2, y3, labels=..., colors=...)
    sp_multi = fx.stackplot(
        xs,
        y1,
        y2,
        y3,
        labels=["Weights", "KV Cache", "Activations"],
        colors=["#38bdf8", "#f97316", "#22c55e"],
    )
    assert isinstance(sp_multi, fx.Plot)
    c_multi = sp_multi.to_spec()["cells"][0]
    assert c_multi["stack"] == "normal"
    assert [s["label"] for s in c_multi["series"]] == ["Weights", "KV Cache", "Activations"]
    assert [s["color"] for s in c_multi["series"]] == ["#38bdf8", "#f97316", "#22c55e"]

    # 3. 2D matrix without explicit x + baseline="percent"
    sp_mat = fx.stackplot([y1, y2], labels=["A", "B"], baseline="percent")
    c_mat = sp_mat.to_spec()["cells"][0]
    assert c_mat["stack"] == "percent"
    assert c_mat["series"][0]["x"] == [0.0, 1.0, 2.0, 3.0]

    # 4. Dict input on fx.stackplot AND fx.Plot + fig[r, c].stackplot
    fig = fx.Figure(rows=1, cols=2)
    s_left = fig[0, 0].stackplot({"User": y1, "Kernel": y2, "IO": y3}, x=xs, stack="percent")
    s_right = fig[0, 1].stackplot(xs, y1, y2, baseline="sym", labels=["North", "South"])
    assert isinstance(s_left, fx.Plot)
    assert isinstance(s_right, fx.Plot)
    fspec = fig.to_spec()
    assert fspec["cells"][0]["stack"] == "percent"
    assert fspec["cells"][1]["stack"] == "sym"


def test_compute_stacked_bands_normal_percent_sym_and_async_x():
    from fluxio.charts.plot import compute_stacked_bands

    series_specs = [
        {"x": [0.0, 2.0, 4.0], "y": [10.0, 30.0, 20.0]},
        {"x": [0.0, 2.0, 4.0], "y": [30.0, 10.0, 20.0]},
    ]

    # 1. Normal cumulative stack
    b_norm = compute_stacked_bands(series_specs, "normal")
    assert len(b_norm) == 2
    assert b_norm[0]["lower"] == [0.0, 0.0, 0.0]
    assert b_norm[0]["upper"] == [10.0, 30.0, 20.0]
    assert b_norm[1]["lower"] == [10.0, 30.0, 20.0]
    assert b_norm[1]["upper"] == [40.0, 40.0, 40.0]
    assert b_norm[1]["total"] == [40.0, 40.0, 40.0]

    # 2. 100% normalized stack
    b_pct = compute_stacked_bands(series_specs, "percent")
    assert b_pct[0]["upper"] == pytest.approx([25.0, 75.0, 50.0])
    assert b_pct[1]["lower"] == pytest.approx([25.0, 75.0, 50.0])
    assert b_pct[1]["upper"] == pytest.approx([100.0, 100.0, 100.0])

    # 3. Symmetric streamgraph ("sym") centered around y = 0
    b_sym = compute_stacked_bands(series_specs, "sym")
    assert b_sym[0]["lower"] == pytest.approx([-20.0, -20.0, -20.0])
    assert b_sym[0]["upper"] == pytest.approx([-10.0, +10.0, 0.0])
    assert b_sym[1]["lower"] == pytest.approx([-10.0, +10.0, 0.0])
    assert b_sym[1]["upper"] == pytest.approx([+20.0, +20.0, +20.0])

    # 4. Asynchronous x arrays linearly interpolated onto unified grid [0, 1, 2]
    async_specs = [
        {"x": [0.0, 2.0], "y": [10.0, 30.0]},  # at x=1 -> 20.0
        {"x": [0.0, 1.0, 2.0], "y": [5.0, 15.0, 5.0]},
    ]
    b_async = compute_stacked_bands(async_specs, "normal")
    assert b_async[0]["x"] == [0.0, 1.0, 2.0]
    assert b_async[0]["upper"] == pytest.approx([10.0, 20.0, 30.0])
    assert b_async[1]["upper"] == pytest.approx([15.0, 35.0, 35.0])


def test_stackplot_validation_errors():
    with pytest.raises(ValueError, match="stack"):
        fx.Plot([1, 2, 3], stack="diagonal")
    with pytest.raises(ValueError, match="stack"):
        fx.stackplot([1, 2, 3], [4, 5, 6], baseline="unknown")


def test_stackplot_exports_png_svg_html_tui_and_visual_differences(tmp_path: Path):
    xs = [0, 1, 2, 3, 4, 5]
    s_weights = [16, 16, 16, 16, 16, 16]
    s_kv = [4, 10, 18, 28, 36, 42]
    s_act = [6, 8, 12, 10, 14, 12]

    p_unstacked = fx.Plot(
        {"Weights": s_weights, "KV Cache": s_kv, "Activations": s_act},
        x=xs,
        stack=False,
        title="Unstacked",
        size=(520, 320),
    )
    p_norm = fx.stackplot(
        {"Weights": s_weights, "KV Cache": s_kv, "Activations": s_act},
        x=xs,
        unit=" GB",
        title="Stacked Normal",
        size=(520, 320),
    ).threshold(y=64, label="VRAM Limit", color="#ef4444")

    p_pct = fx.stackplot(
        {"Weights": s_weights, "KV Cache": s_kv, "Activations": s_act},
        x=xs,
        stack="percent",
        title="Stacked 100%",
        size=(520, 320),
    )
    p_sym = fx.stackplot(
        xs,
        s_weights,
        s_kv,
        s_act,
        labels=["Weights", "KV Cache", "Activations"],
        baseline="sym",
        title="Streamgraph",
        size=(520, 320),
    )

    f_un = tmp_path / "un.png"
    f_nm = tmp_path / "nm.png"
    f_pc = tmp_path / "pc.png"
    f_sy = tmp_path / "sy.png"
    f_svg = tmp_path / "nm.svg"
    f_html = tmp_path / "nm.html"
    f_txt = tmp_path / "nm.txt"

    p_unstacked.save(f_un)
    p_norm.save(f_nm)
    p_pct.save(f_pc)
    p_sym.save(f_sy)
    p_norm.save(f_svg)
    p_norm.save(f_html)
    p_norm.save(f_txt)

    b_un = Image.open(f_un).tobytes()
    b_nm = Image.open(f_nm).tobytes()
    b_pc = Image.open(f_pc).tobytes()
    b_sy = Image.open(f_sy).tobytes()
    assert b_un != b_nm
    assert b_nm != b_pc
    assert b_nm != b_sy

    svg_txt = f_svg.read_text(encoding="utf-8")
    assert "<polygon" in svg_txt
    assert "VRAM Limit" in svg_txt

    html_txt = f_html.read_text(encoding="utf-8")
    assert '"stack": "normal"' in html_txt or '"stack":"normal"' in html_txt

    tui_txt = p_norm.to_text(width=76)
    assert "Stacked Normal" in tui_txt
    assert len(f_txt.read_text(encoding="utf-8").splitlines()) >= 10


def test_stackplot_dynamic_dict_callable_and_gif(tmp_path: Path):
    xs = [float(i) for i in range(10)]
    live_sp = fx.stackplot(
        lambda t: {
            "Weights": [14.0 for _ in xs],
            "KV Cache": [8.0 + 6.0 * math.sin(t * 3.0 + x * 0.4) for x in xs],
            "Activations": [5.0 + 3.0 * math.cos(t * 2.5 + x * 0.6) for x in xs],
        },
        x=xs,
        fps=8,
        size=(520, 300),
    )
    assert live_sp.is_dynamic

    gif_path = tmp_path / "stack_live.gif"
    live_sp.save(gif_path, duration=0.8, fps=6)
    with Image.open(gif_path) as g:
        assert getattr(g, "is_animated", False) is True
        assert g.n_frames >= 3
