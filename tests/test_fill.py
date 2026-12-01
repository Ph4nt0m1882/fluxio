"""Tests for the `.fill(...)` polygon alias on `Axis2D`, `fx.fill`, and `fig.fill`
with pimped `fx.Icon` placement (`icon_pos='center' | int | 'top' | 'vertices' | (x, y)`) and vertex markers."""

from __future__ import annotations

from pathlib import Path
from PIL import Image
import pytest

import fluxio as fx


def test_fill_standalone_xy_vertices_and_dict_multipolygon():
    # 1. Matplotlib-style (xs, ys) standalone fx.fill -> returns Plot
    xs = [0.0, 4.0, 3.0, 0.5]
    ys = [0.0, 1.0, 4.0, 3.2]
    p1 = fx.fill(xs, ys, label="Safe Envelope", color="#38bdf8", alpha=0.28)
    assert isinstance(p1, fx.Plot)
    spec1 = p1.to_spec()
    th1 = spec1["cells"][0]["thresholds"][0]
    assert th1["label"] == "Safe Envelope"
    assert th1["color"] == "#38bdf8"
    assert th1["linestyle"] == "solid"
    assert len(th1["fill_polygons"]) == 1

    # 2. List of (x, y) vertices + smooth=True + dict multi-polygon input
    ic_a = fx.Icon.brand("python", badge="#ffffff", symbol="P")
    ic_b = fx.Icon.lucide("cpu", badge="#0f172a", force_color="#f97316", symbol="C")
    p_dict = fx.fill(
        {
            "Cluster A": [(0, 0), (3, 0), (2.5, 2.8), (0.2, 2.4)],
            "Cluster B": ([4, 7, 6.5], [1, 1.5, 4.2]),
        },
        smooth=True,
        icon=[ic_a, ic_b],
        icon_pos="center",
    )
    spec_d = p_dict.to_spec()
    ths = spec_d["cells"][0]["thresholds"]
    assert len(ths) == 2
    assert ths[0]["icon_id"] == ic_a.id
    assert ths[1]["icon_id"] == ic_b.id
    assert len(ths[0]["icon_anchors"]) == 1
    # Centroid of Cluster A lies strictly inside [0..3] x [0..2.8]
    cx, cy = ths[0]["icon_anchors"][0]
    assert 0.5 < cx < 2.5
    assert 0.5 < cy < 2.2
    # Icons are registered in FigureSpec.icons for browser preloading
    assert ic_a.id in spec_d["icons"]
    assert ic_b.id in spec_d["icons"]


def test_fill_icon_pos_vertex_index_cardinal_and_all_vertices():
    verts = [(0.0, 0.0), (4.0, 0.0), (2.0, 5.0)]
    ic = fx.Icon.lucide("star", badge="#ffffff", force_color="#eab308", symbol="*")

    # Vertex index 2 -> exact apex (2.0, 5.0)
    p_v2 = fx.fill(verts, icon=ic, icon_pos=2)
    anc_v2 = p_v2.to_spec()["cells"][0]["thresholds"][0]["icon_anchors"]
    assert anc_v2 == [[2.0, 5.0]]

    # Negative vertex index -1 -> (2.0, 5.0)
    p_vn = fx.fill(verts, icon=ic, icon_pos=-1)
    assert p_vn.to_spec()["cells"][0]["thresholds"][0]["icon_anchors"] == [[2.0, 5.0]]

    # Cardinal "left" -> (0.0, 0.0), "right" -> (4.0, 0.0), "top" -> (2.0, 5.0)
    assert fx.fill(verts, icon=ic, icon_pos="right").to_spec()["cells"][0]["thresholds"][0]["icon_anchors"] == [[4.0, 0.0]]
    assert fx.fill(verts, icon=ic, icon_pos="top").to_spec()["cells"][0]["thresholds"][0]["icon_anchors"] == [[2.0, 5.0]]

    # "vertices" -> all 3 polygon vertices!
    anc_all = fx.fill(verts, icon=ic, icon_pos="vertices").to_spec()["cells"][0]["thresholds"][0]["icon_anchors"]
    assert anc_all == [[0.0, 0.0], [4.0, 0.0], [2.0, 5.0]]

    # Explicit (x, y) tuple
    anc_xy = fx.fill(verts, icon=ic, icon_pos=(1.5, 1.2)).to_spec()["cells"][0]["thresholds"][0]["icon_anchors"]
    assert anc_xy == [[1.5, 1.2]]


def test_fill_superposed_on_scatter_and_figure_slot_exports(tmp_path: Path):
    ic_nv = fx.Icon.brand("nvidia", badge="#ffffff", symbol="N")
    ic_amd = fx.Icon.lucide("zap", badge="#ffffff", force_color="#f97316", symbol="Z")

    fig = fx.Figure(rows=1, cols=2, title="Polygon Fills on Scatter & Standalone", size=(760, 360))
    # Left: Scatter point cloud with smooth convex cluster polygon + centroid icon!
    sc = fig[0, 0].scatter([1.2, 1.8, 2.1, 1.5], [2.0, 2.6, 1.9, 2.4], color="#22c55e", label="Embeddings")
    sc.fill(
        [(0.8, 1.5), (2.5, 1.5), (2.6, 2.9), (0.9, 2.8)],
        smooth=True,
        color="#22c55e",
        alpha=0.18,
        icon=ic_nv,
        icon_pos="center",
        label="GPU Cluster",
    )

    # Right: Standalone polygon on slot [0, 1] with vertex markers + apex icon
    fig[0, 1].fill(
        [0, 5, 4, 1],
        [0, 1, 5, 4],
        color="#f97316",
        alpha=0.25,
        marker="circle",
        icon=ic_amd,
        icon_pos=2,
        label="OBB Detection",
        card_title="Polygon + Apex Icon",
    )

    p_png = tmp_path / "fill.png"
    p_svg = tmp_path / "fill.svg"
    p_html = tmp_path / "fill.html"
    p_txt = tmp_path / "fill.txt"

    fig.save(p_png)
    fig.save(p_svg)
    fig.save(p_html)
    fig.save(p_txt)

    assert Image.open(p_png).size == (1520, 720)
    svg_txt = p_svg.read_text(encoding="utf-8")
    assert "<path" in svg_txt
    assert "GPU Cluster" in svg_txt
    html_txt = p_html.read_text(encoding="utf-8")
    assert '"icon_anchors"' in html_txt
    assert "Polygon Fills" in fig.to_text(width=78)


def test_fill_icon_never_occluded_by_label_pill_and_show_label_false():
    verts = [(0.8, 0.8), (4.8, 1.5), (3.6, 4.6), (0.6, 3.4)]
    ic = fx.Icon.lucide("flag", badge="#0f172a", force_color="#f97316", symbol="F")

    # 1. When icon_pos=2 sits on the topmost vertex (3.6, 4.6), label_anchor moves to the centroid!
    p = fx.fill(verts, icon=ic, icon_pos=2, label="Flight Envelope", xlim=(0, 5.8), ylim=(0, 5.6))
    th = p.to_spec()["cells"][0]["thresholds"][0]
    assert th["icon_anchors"] == [[3.6, 4.6]]
    lx, ly = th["label_anchor"]
    assert abs(ly - 4.6) > 1.2  # Relocated cleanly into the interior centroid (~2.45, ~2.55)
    assert 1.5 < lx < 3.5 and 1.5 < ly < 3.6

    # 2. show_label=False suppresses the inline pill while keeping label in the legend
    p_nolbl = fx.fill(verts, icon=ic, icon_pos=2, label="Flight Envelope", show_label=False)
    th_nolbl = p_nolbl.to_spec()["cells"][0]["thresholds"][0]
    assert th_nolbl["in_legend"] is True
    assert th_nolbl["label_anchor"] is None


def test_fill_validation_errors():
    with pytest.raises(ValueError, match="3"):
        fx.fill([0.0, 1.0], [0.0, 1.0])
    with pytest.raises(ValueError, match="icon_pos"):
        fx.fill([0, 2, 1], [0, 0, 2], icon="si:python", icon_pos="nowhere")
