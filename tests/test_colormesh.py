"""TDD suite for `Colormesh` (`Visual -> Field2D -> Colormesh`)."""

from __future__ import annotations

import math
from pathlib import Path
from PIL import Image
import pytest

import fluxio as fx


def test_colormesh_hierarchy_uniform_and_nonuniform_1d_grids() -> None:
    c = [
        [1.0, 2.0, 3.0],
        [4.0, float("nan"), 6.0],
    ]
    cm = fx.Colormesh(c, cmap="magma", card_title="Uniform Grid")
    assert isinstance(cm, fx.Visual)
    assert isinstance(cm, fx.Field2D)
    assert cm.kind == "colormesh"

    spec = cm.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "colormesh"
    assert cell["mesh_type"] == "rectilinear"
    assert cell["x_edges"] == [0.0, 1.0, 2.0, 3.0]
    assert cell["y_edges"] == [0.0, 1.0, 2.0]
    assert cell["values"][1][1] is None  # NaN masked cleanly as null hole
    assert cell["vmin"] == pytest.approx(1.0)
    assert cell["vmax"] == pytest.approx(6.0)

    # Non-uniform 1D edges (N+1, M+1) — e.g. log-spaced hyperparameters
    x_edges = [1e-4, 1e-3, 1e-2, 1e-1]
    y_edges = [16.0, 32.0, 128.0]
    cm_nonunif = fx.colormesh(x_edges, y_edges, c, edgecolors="#0f172a", annotate=True)
    c_nu = cm_nonunif.to_spec()["cells"][0]
    assert c_nu["x_edges"] == [0.0001, 0.001, 0.01, 0.1]
    assert c_nu["y_edges"] == [16.0, 32.0, 128.0]
    assert c_nu["edgecolors"] == "#0f172a"
    assert c_nu["annotate"] is True

    # 1D centers (N, M) auto-expand into (N+1, M+1) midpoint boundaries
    cm_centers = fx.colormesh([10.0, 20.0, 40.0], [1.0, 3.0], c, shading="nearest")
    c_ct = cm_centers.to_spec()["cells"][0]
    assert len(c_ct["x_edges"]) == 4
    assert len(c_ct["y_edges"]) == 3
    assert c_ct["x_edges"][1] == pytest.approx(15.0)
    assert c_ct["x_edges"][2] == pytest.approx(30.0)


def test_colormesh_curvilinear_2d_quads_gouraud_and_validation() -> None:
    # Polar wedge curvilinear 2D grid (M+1=4 rows, N+1=5 cols -> 3x4 cells)
    radii = [1.0, 2.0, 3.0, 4.0]
    angles = [0.0, 0.4, 0.8, 1.2, 1.6]
    X = [[r * math.cos(th) for th in angles] for r in radii]
    Y = [[r * math.sin(th) for th in angles] for r in radii]
    C = [[float(i + j) for j in range(4)] for i in range(3)]

    cm = fx.colormesh(X, Y, C, cmap="plasma", edgecolors="#ffffff", linewidth=0.9)
    cell = cm.to_spec()["cells"][0]
    assert cell["mesh_type"] == "curvilinear"
    assert len(cell["x_grid"]) == 4 and len(cell["x_grid"][0]) == 5
    assert len(cell["values"]) == 3 and len(cell["values"][0]) == 4
    assert cell["x_domain"][0] < cell["x_domain"][1]
    assert cell["y_domain"][0] < cell["y_domain"][1]

    # Gouraud shading on (M, N) vertex grid
    C_vert = [[float(i * 2 + j) for j in range(5)] for i in range(4)]
    cm_g = fx.colormesh(X, Y, C_vert, shading="gouraud")
    cg = cm_g.to_spec()["cells"][0]
    assert cg["shading"] == "gouraud"
    assert len(cg["values"]) == 4 and len(cg["values"][0]) == 5

    # Validation errors
    with pytest.raises(ValueError):
        fx.colormesh([[1.0, 2.0]], shading="invalid_mode")
    with pytest.raises(ValueError):
        fx.colormesh([0.0, 1.0], [0.0, 1.0], [[1.0, 2.0, 3.0]])


def test_colormesh_subplots_2d_3d_no_bg_and_all_exports(tmp_path: Path) -> None:
    C = [
        [0.12, 0.45, 0.88, 0.72],
        [0.34, float("nan"), 0.95, 0.61],
        [0.78, 0.52, 0.29, 0.14],
    ]
    fig = fx.Figure(rows=1, cols=2, title="Colormesh 2D & 3D", size=(920, 420))
    fig[0, 0].colormesh(
        C,
        cmap="viridis",
        xticklabels=["1e-4", "1e-3", "1e-2", "1e-1"],
        yticklabels=["BS=16", "BS=32", "BS=64"],
        edgecolors="#0f172a",
        annotate=".2f",
        xlabel="Learning Rate",
        ylabel="Batch Size",
        card_title="2D Hyperparameter Grid",
    )
    fig[0, 1].colormesh(
        C,
        cmap="inferno",
        view="3d",
        elev=36,
        azim=-48,
        card_title="3D Extruded Field",
    )

    p_png = fig.save(tmp_path / "cm.png", scale=1.0)
    p_nobg = fig.save(tmp_path / "cm_nobg.png", scale=1.0, no_bg=True)
    p_svg = fig.save(tmp_path / "cm.svg")
    p_html = fig.save(tmp_path / "cm.html")
    p_txt = fig.save(tmp_path / "cm.txt")

    assert p_png.exists() and p_png.stat().st_size > 2000
    assert p_svg.exists() and "<svg" in p_svg.read_text(encoding="utf-8")
    assert p_html.exists() and "colormesh" in p_html.read_text(encoding="utf-8")
    assert p_txt.exists() and len(p_txt.read_text(encoding="utf-8").strip()) > 30

    with Image.open(p_nobg) as im:
        assert im.mode == "RGBA"
        assert im.getpixel((2, 2))[3] == 0


def test_colormesh_dynamic_callable_and_generator_gif(tmp_path: Path) -> None:
    def wave_field(t: float):
        return [
            [math.sin(x * 0.7 + t * 4.0) * math.cos(y * 0.6) for x in range(6)]
            for y in range(5)
        ]

    cm = fx.colormesh(wave_field, cmap="turbo", vmin=-1.0, vmax=1.0, size=(420, 280), fps=8)
    assert cm.is_dynamic is True
    p_gif = cm.save(tmp_path / "wave.gif", duration=0.5, fps=6, scale=0.5)
    assert p_gif.exists()
    with Image.open(p_gif) as gim:
        assert getattr(gim, "is_animated", False) is True
        assert getattr(gim, "n_frames", 0) >= 3
