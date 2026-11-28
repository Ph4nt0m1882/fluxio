import itertools
import math
import xml.etree.ElementTree as ET
from PIL import Image
import pytest
import fluxio as fx


def test_scatter_three_level_hierarchy_and_variable_size_color_marker():
    assert issubclass(fx.Scatter, fx.Axis2D)
    assert issubclass(fx.Axis2D, fx.Visual)
    ancestors = [c for c in fx.Scatter.__mro__ if c is not object]
    assert ancestors == [fx.Scatter, fx.Axis2D, fx.Visual]

    sc = fx.Scatter(
        [1, 2, 3, 4, 5, 6],
        [10, 25, 18, 32, 24, 40],
        s=[6, 9, 12, 15, 10, 14],
        color=["#38bdf8", "#f97316", "#22c55e", "#a855f7", "#eab308", "#ef4444"],
        marker=["circle", "square", "diamond", "triangle", "plus", "cross"],
        label="Six Shapes",
        title="Variable Scatter",
    )
    spec = sc.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "scatter"
    assert cell["merge_overlaps"] is True
    sr = cell["series"][0]
    assert sr["x"] == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    assert sr["sizes"] == [6.0, 9.0, 12.0, 15.0, 10.0, 14.0]
    assert sr["markers"] == ["circle", "square", "diamond", "triangle", "plus", "cross"]
    assert len(sr["colors"]) == 6

    # Short aliases ('o', 's', 'd', '^', '+', 'x') + numeric colormap values
    sc_alias = fx.Scatter(
        [0, 1, 2, 3, 4, 5],
        [1, 2, 3, 4, 5, 6],
        sizes=10,
        color=[0.0, 0.2, 0.4, 0.6, 0.8, 1.0],
        cmap="viridis",
        marker=["o", "s", "d", "^", "+", "x"],
    )
    sr2 = sc_alias.to_spec()["cells"][0]["series"][0]
    assert sr2["markers"] == ["circle", "square", "diamond", "triangle", "plus", "cross"]
    assert all(c.startswith("#") and len(c) == 7 for c in sr2["colors"])


def test_scatter_post_creation_add_points_set_point_and_set_data():
    sc = fx.Scatter([1.0, 2.0], [10.0, 20.0], s=8, color="#38bdf8", marker="circle", label="S1")

    # 1. Append single point and batch of points afterwards
    sc.add_points(3.0, 30.0, s=14, color="#f97316", marker="diamond")
    sc.add_points([4.0, 5.0], [40.0, 50.0], s=[10, 12], marker=["plus", "cross"])

    sr = sc.to_spec()["cells"][0]["series"][0]
    assert sr["x"] == [1.0, 2.0, 3.0, 4.0, 5.0]
    assert sr["y"] == [10.0, 20.0, 30.0, 40.0, 50.0]
    assert sr["markers"][2] == "diamond"
    assert sr["markers"][3:] == ["plus", "cross"]

    # 2. Modify an existing point in-place (`set_point`)
    sc.set_point(1, x=2.5, y=99.0, s=20.0, color="#22c55e", marker="triangle")
    sr_after = sc.to_spec()["cells"][0]["series"][0]
    assert sr_after["x"][1] == 2.5
    assert sr_after["y"][1] == 99.0
    assert sr_after["sizes"][1] == 20.0
    assert sr_after["colors"][1] == "#22c55e"
    assert sr_after["markers"][1] == "triangle"

    # 3. Replace series data (`set_data`)
    sc.set_data([0.0, 10.0], [5.0, 15.0], s=9.0, color="#a855f7", marker="square")
    sr_rep = sc.to_spec()["cells"][0]["series"][0]
    assert sr_rep["x"] == [0.0, 10.0]
    assert sr_rep["markers"] == ["square", "square"]


def test_scatter_superposition_and_radial_overlap_fusion_exports(tmp_path, capsys):
    # Place 4 distinct shapes at (2, 2) and 6 distinct shapes at (5, 5) to exercise N-sector fusion!
    fig = fx.Figure(rows=1, cols=2, title="Scatter Overlap Fusion", size=(920, 420))

    sc = fig[0, 0].scatter(
        [2, 2, 2, 2],
        [2, 2, 2, 2],
        s=[14, 14, 14, 14],
        color=["#38bdf8", "#f97316", "#22c55e", "#ef4444"],
        marker=["circle", "diamond", "triangle", "square"],
        label="4-Quarter Fusion",
        card_title="4 & 6 Point Radial Fusion",
        xmin=0,
        xmax=8,
        xstep=2,
        ymin=0,
        ymax=8,
        ystep=2,
    )
    # Superpose a 2nd series on the SAME slot (0, 0) with 6 overlapping shapes at (5, 5)!
    sc2 = fig[0, 0].scatter(
        [5, 5, 5, 5, 5, 5],
        [5, 5, 5, 5, 5, 5],
        s=16,
        color=["#0f172a", "#06b6d4", "#d946ef", "#eab308", "#22c55e", "#ef4444"],
        marker=["circle", "diamond", "plus", "cross", "triangle", "square"],
        label="6-Sector Fusion",
    )
    assert sc is sc2

    # Right cell: merge_overlaps=False for comparison
    fig[0, 1].scatter(
        [2, 2, 4],
        [3, 3, 5],
        s=14,
        color=["#38bdf8", "#f97316", "#34d399"],
        marker=["circle", "square", "plus"],
        merge_overlaps=False,
        label="Unmerged",
    )

    # Terminal print
    print(fig)
    term_out = capsys.readouterr().out
    assert "Scatter Overlap Fusion" in term_out

    # Headless exports: PNG, SVG (must contain radial clipPath wedges!), HTML, TXT, TERM.SVG
    png_p = fig.save(tmp_path / "scatter.png", scale=1.0)
    svg_p = fig.save(tmp_path / "scatter.svg")
    html_p = fig.save(tmp_path / "scatter.html")
    term_svg_p = fig.save(tmp_path / "scatter.term.svg")

    with Image.open(png_p) as im:
        assert im.size == (920, 420)

    svg_text = svg_p.read_text(encoding="utf-8")
    ET.fromstring(svg_text)
    assert "fx_wedge_" in svg_text  # Proves N-part radial wedge clipping was generated!
    assert "Scatter Overlap Fusion" in html_p.read_text(encoding="utf-8")
    ET.fromstring(term_svg_p.read_text(encoding="utf-8"))


def test_scatter_dynamic_callable_and_generator(tmp_path):
    # 1. Rolling point generator
    gen = ((float(i), math.sin(i * 0.4) * 10.0) for i in itertools.count())
    sc_roll = fx.Scatter(gen, label="Stream", max_points=5, marker="plus")
    assert sc_roll.is_dynamic is True
    for step in range(7):
        upd = sc_roll.evaluate_tick_update(step * 0.1, step_index=step)
    assert len(upd["series_data"][0]["x"]) == 5

    # 2. Animated particle cloud f(t) -> (xs, ys)
    sc_cloud = fx.Scatter(
        lambda t: (
            [math.cos(t + k) for k in range(6)],
            [math.sin(t + k) for k in range(6)],
        ),
        s=[8, 10, 12, 9, 11, 14],
        marker=["o", "s", "d", "^", "+", "x"],
        size=(400, 260),
    )
    gif_p = sc_cloud.save(tmp_path / "cloud.gif", duration=0.4, fps=8, scale=1.0)
    with Image.open(gif_p) as gim:
        assert getattr(gim, "is_animated", False) is True
