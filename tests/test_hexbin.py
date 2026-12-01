"""Tests for `fx.Hexbin` / `fx.hexbin` / `fig.hexbin` (`Visual` -> `Field2D` -> `Hexbin`)
covering pointy-top axial binning, flush border clipping (zero jagged Matplotlib border gap),
`C` reductions, `fx.Icon` placement with hover magnification metadata, and 2D <-> 3D hexagonal columns."""

from __future__ import annotations

import math
import random
from pathlib import Path
from PIL import Image
import pytest

import fluxio as fx


def _bimodal_clusters(n: int = 360) -> tuple[list[float], list[float]]:
    rng = random.Random(77)
    xs: list[float] = []
    ys: list[float] = []
    for i in range(n):
        if i % 3 == 0:
            xs.append(rng.gauss(-1.4, 0.75))
            ys.append(rng.gauss(-1.0, 0.70))
        else:
            xs.append(rng.gauss(1.3, 0.85))
            ys.append(rng.gauss(1.1, 0.80))
    return xs, ys


def test_hexbin_hierarchy_counts_and_flush_border_clipping():
    xs, ys = _bimodal_clusters(300)

    # 1. Default sparse honeycomb (mincnt=1): total count across all bins == 300
    hb = fx.Hexbin(xs, ys, gridsize=14, cmap="viridis", title="Hex Density")
    assert isinstance(hb, fx.Hexbin)
    assert isinstance(hb, fx.Field2D)
    assert isinstance(hb, fx.Visual)

    spec = hb.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "hexbin"
    assert cell["allow_3d"] is True
    assert cell["view"] == "2d"
    bins = cell["hex_bins"]
    assert len(bins) > 10
    assert sum(b["count"] for b in bins) == 300

    # 2. Full-bleed honeycomb (mincnt=0 / show_empty=True): border hexes are Sutherland-Hodgman clipped
    # flush to exact [x_min, x_max] x [y_min, y_max] with ZERO protruding or missing saw-tooth border gaps!
    hb_full = fx.hexbin(xs, ys, gridsize=12, mincnt=0, xlim=(-4.0, 4.0), ylim=(-4.0, 4.0))
    c_full = hb_full.to_spec()["cells"][0]
    all_pts = [pt for b in c_full["hex_bins"] for pt in b["verts"]]
    xs_v = [p[0] for p in all_pts]
    ys_v = [p[1] for p in all_pts]
    assert min(xs_v) == pytest.approx(-4.0, abs=1e-5)
    assert max(xs_v) == pytest.approx(+4.0, abs=1e-5)
    assert min(ys_v) == pytest.approx(-4.0, abs=1e-5)
    assert max(ys_v) == pytest.approx(+4.0, abs=1e-5)
    # Verify boundary vertices touch all 4 edges flush (not stopping 0.3 units short like Matplotlib!)
    assert any(abs(x - (-4.0)) < 1e-5 for x in xs_v)
    assert any(abs(x - (+4.0)) < 1e-5 for x in xs_v)
    assert any(abs(y - (-4.0)) < 1e-5 for y in ys_v)
    assert any(abs(y - (+4.0)) < 1e-5 for y in ys_v)


def test_hexbin_c_reductions_and_stats():
    xs = [0.0, 0.02, 2.1, 2.12]
    ys = [0.0, 0.01, 2.1, 2.11]
    cs = [10.0, 30.0, 100.0, 200.0]

    hb_mean = fx.Hexbin(xs, ys, C=cs, reduce="mean", gridsize=6, xlim=(-1, 3), ylim=(-1, 3))
    vals = sorted(b["val"] for b in hb_mean.to_spec()["cells"][0]["hex_bins"])
    assert vals == pytest.approx([20.0, 150.0])

    hb_sum = fx.Hexbin(xs, ys, C=cs, reduce="sum", gridsize=6, xlim=(-1, 3), ylim=(-1, 3))
    vals_sum = sorted(b["val"] for b in hb_sum.to_spec()["cells"][0]["hex_bins"])
    assert vals_sum == pytest.approx([40.0, 300.0])

    hb_pct = fx.Hexbin(xs, ys, stat="percent", gridsize=6, xlim=(-1, 3), ylim=(-1, 3))
    vals_pct = [b["val"] for b in hb_pct.to_spec()["cells"][0]["hex_bins"]]
    assert sum(vals_pct) == pytest.approx(100.0)


def test_hexbin_icons_on_hexagons_and_spec_registration():
    xs, ys = _bimodal_clusters(240)
    ic_nv = fx.Icon.brand("nvidia", badge="#ffffff", symbol="N")
    ic_py = fx.Icon.brand("python", badge="#ffffff", symbol="P")

    hb = fx.Hexbin(
        xs,
        ys,
        gridsize=12,
        icons={(-1.4, -1.0): ic_py, (1.3, 1.1): ic_nv},
        hover_zoom=1.5,
    )
    spec = hb.to_spec()
    cell = spec["cells"][0]
    assert cell["hover_zoom"] == pytest.approx(1.5)
    assert ic_nv.id in spec["icons"]
    assert ic_py.id in spec["icons"]

    icon_bins = [b for b in cell["hex_bins"] if b.get("icon_id")]
    assert len(icon_bins) == 2
    assert {b["icon_id"] for b in icon_bins} == {ic_nv.id, ic_py.id}


def test_hexbin_2d_and_3d_exports_and_tui(tmp_path: Path):
    xs, ys = _bimodal_clusters(280)
    ic_gem = fx.Icon.brand("gemini", badge="#ffffff", symbol="✦")
    ic_nv = fx.Icon.brand("nvidia", badge="#ffffff", symbol="N")

    fig = fx.Figure(rows=1, cols=2, title="Hexbin — Flush 2D Honeycomb & 3D Basalt Columns", size=(900, 410))
    fig[0, 0].hexbin(
        xs,
        ys,
        gridsize=13,
        mincnt=0,
        cmap="viridis",
        icons={(1.3, 1.1): ic_gem, (-1.4, -1.0): ic_nv},
        card_title="2D Flush Honeycomb + Icons",
        xlabel="UMAP-1",
        ylabel="UMAP-2",
    )
    fig[0, 1].hexbin(
        xs,
        ys,
        gridsize=13,
        mincnt=1,
        cmap="plasma",
        view="3d",
        elev=36,
        azim=-50,
        icons={(1.3, 1.1): ic_gem},
        card_title="3D Hexagonal Columns",
        xlabel="UMAP-1",
        ylabel="UMAP-2",
        zlabel="Samples",
    )

    p_png = tmp_path / "hexbin.png"
    p_svg = tmp_path / "hexbin.svg"
    p_html = tmp_path / "hexbin.html"
    p_txt = tmp_path / "hexbin.txt"

    fig.save(p_png)
    fig.save(p_svg)
    fig.save(p_html)
    fig.save(p_txt)

    im = Image.open(p_png)
    assert im.size == (1800, 820)
    svg_txt = p_svg.read_text(encoding="utf-8")
    assert "<polygon" in svg_txt
    assert "3D Hexagonal Columns" in svg_txt
    html_txt = p_html.read_text(encoding="utf-8")
    assert '"kind": "hexbin"' in html_txt or '"kind":"hexbin"' in html_txt
    assert "2D Flush Honeycomb" in fig.to_text(ansi=False, width=84)


def test_hexbin_live_callable_and_generator():
    def stream_hex(t: float):
        cx, cy = math.cos(t * 2.0), math.sin(t * 2.0)
        xs = [cx + 0.4 * math.cos(i * 2.4) for i in range(60)]
        ys = [cy + 0.4 * math.sin(i * 2.4) for i in range(60)]
        return xs, ys

    hb = fx.Hexbin(stream_hex, gridsize=10, xlim=(-2, 2), ylim=(-2, 2), cmap="turbo")
    spec = hb.to_spec(bake_duration=1.0)
    c = spec["cells"][0]
    assert c["dynamic"] is True
    assert len(c["frames"]) > 5
