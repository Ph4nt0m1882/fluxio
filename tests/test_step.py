"""Tests for unified `fx.Step` / `fx.step` and `fx.stairs` (`Visual` -> `Axis2D` -> `Step`)
across all 3 renderers (TypeScript JSON protocol, Pillow/SVG headless exporter, ANSI TrueColor TUI)."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image
import pytest

import fluxio as fx
from fluxio.charts.base import Visual
from fluxio.charts.families import Axis2D


def test_step_three_level_hierarchy_and_entrypoints():
    st = fx.Step([0, 10, 20, 30], [0.1, 0.05, 0.01, 0.002], label="StepLR")
    assert isinstance(st, fx.Step)
    assert isinstance(st, Axis2D)
    assert isinstance(st, Visual)

    fluxio_classes = [cls for cls in fx.Step.__mro__ if cls.__module__.startswith("fluxio.")]
    assert fluxio_classes == [fx.Step, Axis2D, Visual]

    # Top-level fx.step and fx.stairs convenience constructors
    s1 = fx.step([1.0, 0.5, 0.25], where="post", label="Decay")
    assert isinstance(s1, fx.Step)
    spec1 = s1.to_spec()
    cell1 = spec1["cells"][0]
    assert cell1["kind"] == "step"
    assert cell1["series"][0]["mode"] == "step"
    assert cell1["series"][0]["where"] == "post"
    assert cell1["series"][0]["x"] == [0.0, 1.0, 2.0]
    assert cell1["series"][0]["y"] == [1.0, 0.5, 0.25]

    # fx.stairs with explicit N+1 edges and auto edges
    s2 = fx.stairs([4.0, 9.0, 3.0], [0.0, 5.0, 15.0, 30.0], fill=True, baseline=0.0, label="Bins")
    assert isinstance(s2, fx.Step)
    cell2 = s2.to_spec()["cells"][0]
    assert cell2["kind"] == "step"
    assert cell2["series"][0]["mode"] == "stairs"
    assert cell2["series"][0]["x"] == [0.0, 5.0, 15.0, 30.0]
    assert cell2["series"][0]["y"] == [4.0, 9.0, 3.0]
    assert cell2["series"][0]["fill"] is True
    assert cell2["series"][0]["baseline"] == 0.0

    s3 = fx.stairs([2.0, 5.0, 1.0], baseline=None)
    cell3 = s3.to_spec()["cells"][0]
    assert cell3["series"][0]["mode"] == "stairs"
    assert cell3["series"][0]["x"] == [0.0, 1.0, 2.0, 3.0]
    assert cell3["series"][0]["baseline"] is None


def test_step_geometry_where_modes_and_stairs():
    from fluxio.charts.step import build_step_geometry

    # 1. where="post": plateau [x_i, x_{i+1}] at y_i, riser at x_{i+1} from y_i -> y_{i+1}
    g_post = build_step_geometry("step", "post", [0.0, 2.0, 5.0], [10.0, 20.0, 5.0], baseline=None)
    assert len(g_post.plateaus) == 2
    assert (g_post.plateaus[0].c0, g_post.plateaus[0].c1, g_post.plateaus[0].val) == (0.0, 2.0, 10.0)
    assert (g_post.plateaus[1].c0, g_post.plateaus[1].c1, g_post.plateaus[1].val) == (2.0, 5.0, 20.0)
    assert g_post.risers == [(2.0, 10.0, 20.0), (5.0, 20.0, 5.0)]

    # 2. where="pre": riser at x_i from y_i -> y_{i+1}, plateau [x_i, x_{i+1}] at y_{i+1}
    g_pre = build_step_geometry("step", "pre", [0.0, 2.0, 5.0], [10.0, 20.0, 5.0], baseline=None)
    assert len(g_pre.plateaus) == 2
    assert (g_pre.plateaus[0].c0, g_pre.plateaus[0].c1, g_pre.plateaus[0].val) == (0.0, 2.0, 20.0)
    assert (g_pre.plateaus[1].c0, g_pre.plateaus[1].c1, g_pre.plateaus[1].val) == (2.0, 5.0, 5.0)
    assert g_pre.risers == [(0.0, 10.0, 20.0), (2.0, 20.0, 5.0)]

    # 3. where="mid": midpoints at 1.0 and 3.5 -> 3 plateaus!
    g_mid = build_step_geometry("step", "mid", [0.0, 2.0, 5.0], [10.0, 20.0, 5.0], baseline=None)
    assert len(g_mid.plateaus) == 3
    assert (g_mid.plateaus[0].c0, g_mid.plateaus[0].c1, g_mid.plateaus[0].val) == (0.0, 1.0, 10.0)
    assert (g_mid.plateaus[1].c0, g_mid.plateaus[1].c1, g_mid.plateaus[1].val) == (1.0, 3.5, 20.0)
    assert (g_mid.plateaus[2].c0, g_mid.plateaus[2].c1, g_mid.plateaus[2].val) == (3.5, 5.0, 5.0)
    assert g_mid.risers == [(1.0, 10.0, 20.0), (3.5, 20.0, 5.0)]

    # 4. mode="stairs" with baseline=0.0 vs baseline=None
    g_st_closed = build_step_geometry("stairs", "post", [0.0, 10.0, 25.0], [3.0, 7.0], baseline=0.0)
    assert len(g_st_closed.plateaus) == 2
    assert (g_st_closed.plateaus[0].c0, g_st_closed.plateaus[0].c1, g_st_closed.plateaus[0].val) == (0.0, 10.0, 3.0)
    assert (g_st_closed.plateaus[1].c0, g_st_closed.plateaus[1].c1, g_st_closed.plateaus[1].val) == (10.0, 25.0, 7.0)
    # Includes outer vertical drops at e_0=0 and e_N=25 to baseline=0
    assert g_st_closed.risers == [(0.0, 0.0, 3.0), (10.0, 3.0, 7.0), (25.0, 7.0, 0.0)]

    g_st_open = build_step_geometry("stairs", "post", [0.0, 10.0, 25.0], [3.0, 7.0], baseline=None)
    assert g_st_open.risers == [(10.0, 3.0, 7.0)]


def test_step_dict_multiseries_and_figure_subplot_api():
    # Dict multi-series input
    logic = fx.step({"CLK": [0, 1, 0, 1, 0], "ENABLE": [0, 1, 1, 1, 0]}, where="post")
    spec = logic.to_spec()
    assert len(spec["cells"][0]["series"]) == 2
    assert spec["cells"][0]["series"][0]["label"] == "CLK"
    assert spec["cells"][0]["series"][1]["label"] == "ENABLE"

    # Multi-cell Figure with chained .step() and .stairs()
    fig = fx.Figure(rows=1, cols=2, title="Step & Stairs Grid")
    fig[0, 0].style(accent="#38bdf8").step(
        [0, 10, 20, 30], [0.1, 0.03, 0.01, 0.003], label="StepLR", where="post"
    ).step(
        [0, 10, 20, 30], [0.1, 0.05, 0.025, 0.012], label="ExpStep", where="mid", linestyle="dashed"
    )
    fig[0, 1].style(accent="#f97316").stairs(
        [12, 28, 19, 7], [0, 10, 25, 50, 100], fill=True, label="Latency Bins (ms)"
    )

    fspec = fig.to_spec()
    assert len(fspec["cells"]) == 2
    assert len(fspec["cells"][0]["series"]) == 2
    assert fspec["cells"][0]["series"][1]["where"] == "mid"
    assert fspec["cells"][1]["series"][0]["mode"] == "stairs"
    assert fspec["cells"][1]["series"][0]["fill"] is True


def test_step_validation_errors():
    with pytest.raises(ValueError, match="where"):
        fx.step([1, 2, 3], where="invalid")
    with pytest.raises(ValueError, match="riser_style"):
        fx.step([1, 2, 3], riser_style="zigzag")
    with pytest.raises(ValueError, match="orientation"):
        fx.step([1, 2, 3], orientation="diagonal")
    with pytest.raises(ValueError, match="length"):
        fx.step([0, 1, 2, 3, 4], [10, 20])
    with pytest.raises(ValueError, match="edges"):
        fx.stairs([10, 20, 30], [0, 1])


def test_step_exports_png_svg_html_tui_and_visual_differences(tmp_path: Path):
    ic_py = fx.Icon.brand("python", badge="#ffffff", symbol="P")

    st_post = fx.step(
        [0, 1, 2, 3, 4],
        [1.0, 4.0, 2.0, 5.0, 3.0],
        where="post",
        fill=True,
        marker=ic_py,
        riser_style="dashed",
        title="Step Post",
        size=(520, 320),
    ).threshold(y=3.5, label="Quota", color="#ef4444")

    st_pre = fx.step(
        [0, 1, 2, 3, 4],
        [1.0, 4.0, 2.0, 5.0, 3.0],
        where="pre",
        fill=False,
        riser_style="none",
        marker="circle",
        title="Step Pre Discontinuous",
        size=(520, 320),
    )

    st_horiz = fx.stairs(
        [15.0, 42.0, 28.0, 10.0],
        [0.0, 25.0, 50.0, 75.0, 100.0],
        orientation="h",
        fill=True,
        color="#a855f7",
        title="Horizontal Marginal Stairs",
        size=(520, 320),
    )

    p_post = tmp_path / "post.png"
    p_pre = tmp_path / "pre.png"
    p_horiz = tmp_path / "horiz.png"
    p_svg = tmp_path / "post.svg"
    p_svg_disc = tmp_path / "disc.svg"
    p_html = tmp_path / "post.html"
    p_txt = tmp_path / "post.txt"

    st_post.save(p_post)
    st_pre.save(p_pre)
    st_horiz.save(p_horiz)
    st_post.save(p_svg)
    st_pre.save(p_svg_disc)
    st_post.save(p_html)
    st_post.save(p_txt)

    img_post = Image.open(p_post)
    img_pre = Image.open(p_pre)
    img_horiz = Image.open(p_horiz)
    assert img_post.size == (1040, 640)
    assert img_post.tobytes() != img_pre.tobytes()
    assert img_post.tobytes() != img_horiz.tobytes()

    svg_text = p_svg.read_text(encoding="utf-8")
    assert "<svg" in svg_text
    assert "stroke-dasharray" in svg_text
    assert "Quota" in svg_text

    svg_disc = p_svg_disc.read_text(encoding="utf-8")
    assert "<circle" in svg_disc

    html_text = p_html.read_text(encoding="utf-8")
    assert '"kind": "step"' in html_text or '"kind":"step"' in html_text

    tui_text = st_post.to_text(width=76)
    assert "Step Post" in tui_text
    assert len(p_txt.read_text(encoding="utf-8").splitlines()) >= 10


def test_step_dynamic_callable_generator_and_mutations(tmp_path: Path):
    # 1. Dynamic callable on stairs + rolling generator on step
    def gen_clk():
        k = 0
        while True:
            yield float(k % 2)
            k += 1

    fig = fx.Figure(rows=1, cols=2, fps=8, size=(640, 280))
    fig[0, 0].step(gen_clk(), max_points=12, where="post", label="Clock")
    fig[0, 1].stairs(
        lambda t: [3.0 + 2.0 * math.sin(t * 3.0 + i) for i in range(4)],
        edges=[0.0, 1.0, 2.0, 4.0, 8.0],
        fill=True,
        label="Live Bins",
    )
    assert fig.is_dynamic

    gif_path = tmp_path / "live_step.gif"
    fig.save(gif_path, duration=0.8, fps=6)
    with Image.open(gif_path) as g:
        assert getattr(g, "is_animated", False) is True
        assert g.n_frames >= 3

    # 2. Imperative mutations (.set_data and .add_points)
    s = fx.step([0.0, 1.0], [10.0, 20.0])
    s.add_points([2.0, 3.0], [15.0, 25.0])
    assert s.to_spec()["cells"][0]["series"][0]["y"] == [10.0, 20.0, 15.0, 25.0]
    s.set_data([0.0, 5.0], [42.0, 84.0])
    assert s.to_spec()["cells"][0]["series"][0]["x"] == [0.0, 5.0]
    assert s.to_spec()["cells"][0]["series"][0]["y"] == [42.0, 84.0]
