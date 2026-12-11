from __future__ import annotations

from pathlib import Path

import fluxio as fx


def test_tile_auto_checker_valid_and_invalid_tilings() -> None:
    # 1. Standard unit square with (1, 0), (0, 1) -> 100% valid tiling
    sq = fx.Tile.square()
    chk = sq.check_tiling()
    assert chk.valid is True
    assert chk.coverage > 0.95
    assert chk.overlap < 0.05
    assert chk.gap < 0.05

    # 2. Escher sculpted edge (left bulge -> complementary right notch) -> still 100% valid!
    escher = fx.Tile.square().sculpt_edge("left", [(0.22, 0.35), (-0.15, 0.7)]).sculpt_edge("bottom", [(0.3, -0.2), (0.7, 0.18)])
    chk_e = escher.check_tiling()
    assert chk_e.valid is True
    assert chk_e.coverage > 0.93

    # 3. Invalid tiling: square with oversized spacing vectors -> large gaps!
    chk_bad = sq.check_tiling(v1=(1.6, 0.0), v2=(0.0, 1.6))
    assert chk_bad.valid is False
    assert chk_bad.gap > 0.4


def test_tile_constructive_assembly_and_escher_monkey_preset() -> None:
    # Constructive builder: square + resized/slid triangle
    t = fx.Tile.square().add("triangle", offset=(0.5, 0.15), scale=0.38, rotate=15.0)
    assert len(t.pieces) == 1
    assert t.pieces[0]["shape"] == "triangle"
    assert t.pieces[0]["scale"] == 0.38

    # Escher Monkey preset: valid tiling with internal facial details
    monkey = fx.Tile.escher_monkey()
    chk = monkey.check_tiling()
    assert chk.valid is True
    assert len(monkey.details) >= 3


def test_pavage_figure_and_exports(tmp_path: Path) -> None:
    fig = fx.Figure(rows=1, cols=2, title="Escher Monkey & Hex Pavage", size=(960, 440))
    c0 = fig[0, 0].pavage("escher_monkey", infinite=True, show_vectors=True, editable=True, card_title="Escher Monkeys")
    c1 = fig[0, 1].pavage("hexagon", show_vectors=False, card_title="Hexagonal Grid")
    assert isinstance(c0, fx.Pavage)
    assert isinstance(c1, fx.Pavage)

    spec = fig.to_spec()
    assert len(spec["cells"]) == 2
    assert spec["cells"][0]["kind"] == "pavage"
    assert spec["cells"][0]["infinite"] is True
    assert spec["cells"][0]["check"]["valid"] is True
    assert spec["cells"][0]["editable"] is True
    assert spec["cells"][1]["check"]["valid"] is True

    png_path = tmp_path / "pavage.png"
    svg_path = tmp_path / "pavage.svg"
    fig.save(png_path)
    fig.save(svg_path)
    assert png_path.exists() and png_path.stat().st_size > 2000
    assert "<svg" in svg_path.read_text(encoding="utf-8")
    assert len(fig.to_text()) > 20


def test_pavage_geometric_subobjects_quad_triangle_edge_snapping() -> None:
    # Example 1: triangle's shortest edge snapped flush onto square's top edge
    sq = fx.Quad.square(1.0)
    assert abs(sq.top.length - 1.0) < 1e-6
    assert abs(sq.angle("top", "left") - 90.0) < 1e-6

    tri = fx.Triangle.right(3, 4)
    assert abs(tri.shortest.length - 3.0) < 1e-6
    assert abs(tri.middle.length - 4.0) < 1e-6
    assert abs(tri.longest.length - 5.0) < 1e-6

    tile1 = (
        fx.Tile.from_shape(sq)
        .attach(tri, edge=tri.shortest, to=sq.top, op="add")
        .attach(tri, edge=tri.shortest, to=sq.bottom, op="subtract")
    )
    assert len(tile1.pieces) == 2
    chk1 = tile1.check_tiling()
    assert chk1.valid is True

    # Example 2: angle(shortest, longest) == angle(top, left) of square, shortest == 0.5 * sq.top
    tri2 = fx.Triangle.from_angle_and_sides(
        angle=sq.angle("top", "left"),
        shortest=0.5 * sq.top.length,
        longest=0.7 * sq.top.length,
    )
    assert abs(tri2.shortest.length - 0.5) < 1e-6
    tile2 = (
        fx.Tile.from_shape(sq)
        .attach(tri2, edge=tri2.shortest, to=sq.top, ratio=0.5, align="start", op="add")
        .attach(tri2, edge=tri2.shortest, to=sq.bottom, ratio=0.5, align="end", op="subtract")
    )
    assert len(tile2.pieces) == 2
    assert tile2.check_tiling().valid is True

