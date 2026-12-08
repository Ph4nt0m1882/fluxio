import math
from PIL import Image
import fluxio as fx


def test_space3d_strict_three_level_hierarchy_and_autodetection():
    classes_3d = (
        fx.Plot3D,
        fx.Scatter3D,
        fx.Surface3D,
        fx.Bar3D,
        fx.Quiver3D,
        fx.Voxels,
    )
    for cls in classes_3d:
        assert issubclass(cls, fx.Space3D)
        assert issubclass(cls, fx.Visual)
        ancestors = [c for c in cls.__mro__ if c is not object]
        assert ancestors == [cls, fx.Space3D, fx.Visual]

    # 2D vs 3D auto-detection on plot, scatter, quiver
    p2 = fx.plot([0, 1, 2], [1, 3, 2])
    p3 = fx.plot([0, 1, 2], [1, 3, 2], [0, 2, 4])
    assert isinstance(p2, fx.Plot)
    assert isinstance(p3, fx.Plot3D)

    s2 = fx.scatter([0, 1, 2], [1, 3, 2])
    s3 = fx.scatter([0, 1, 2], [1, 3, 2], [0, 2, 4], c=[10, 20, 30])
    assert isinstance(s2, fx.Scatter)
    assert isinstance(s3, fx.Scatter3D)

    q2 = fx.quiver([0, 1], [0, 1], [1, 0], [0, 1])
    q3 = fx.quiver([0, 1], [0, 1], [0, 1], [1, 0], [0, 1], [1, 1])
    assert isinstance(q2, fx.Quiver)
    assert isinstance(q3, fx.Quiver3D)

    # Unified Surface3D: grid, wireframe, and 1D Delaunay trisurf auto-detection
    surf_grid = fx.surface([[0, 1, 0], [1, 2, 1], [0, 1, 0]])
    surf_wire = fx.wireframe([[0, 1, 0], [1, 2, 1], [0, 1, 0]])
    surf_tri = fx.surface([0.0, 1.0, 0.0, 1.0, 0.5], [0.0, 0.0, 1.0, 1.0, 0.5], [0.0, 0.2, 0.2, 0.0, 1.0])
    assert surf_grid.to_spec()["cells"][0]["mesh_mode"] == "grid"
    assert surf_wire.to_spec()["cells"][0]["fill"] is False
    assert surf_tri.to_spec()["cells"][0]["mesh_mode"] == "trisurf"


def test_voxels_interior_face_culling_and_gap():
    # Solid 3x3x3 cube -> center voxel (1,1,1) is completely enclosed by 6 neighbors!
    cube_3x3x3 = [[[True for _ in range(3)] for _ in range(3)] for _ in range(3)]
    v_culled = fx.voxels(cube_3x3x3, gap=0.0)
    cell_culled = v_culled.to_spec()["cells"][0]
    assert cell_culled["active_count"] == 27
    assert len(cell_culled["voxels"]) == 26

    # With exploded gap > 0, interior voxel becomes visible
    v_exploded = fx.voxels(cube_3x3x3, gap=0.18)
    assert len(v_exploded.to_spec()["cells"][0]["voxels"]) == 27


def test_all_3d_charts_and_3d_contour_exports(tmp_path):
    fig = fx.Figure(rows=2, cols=4, title="3D Showcase", size=(1280, 680))

    ts = [i * 0.25 for i in range(30)]
    fig[0, 0].plot(
        [math.cos(t) for t in ts],
        [math.sin(t) for t in ts],
        ts,
        c=ts,
        card_title="Auto Plot3D Helix",
    )
    fig[0, 1].scatter(
        [math.cos(t) for t in ts[:16]],
        [math.sin(t) for t in ts[:16]],
        ts[:16],
        c=ts[:16],
        stems=True,
        card_title="Auto Scatter3D",
    )
    z_grid = [[math.sin(i * 0.5) * math.cos(j * 0.5) for j in range(9)] for i in range(9)]
    fig[0, 2].surface(z_grid, contours=True, card_title="Surface3D + Contours")
    fig[0, 3].wireframe(z_grid, cmap="plasma", card_title="Wireframe3D")

    fig[1, 0].bar3d([[3, 5, 2], [4, 8, 6], [1, 4, 3]], xlabels=["A", "B", "C"], ylabels=["Q1", "Q2", "Q3"], card_title="Bar3D")
    fig[1, 1].quiver([0, 1, 0, 1], [0, 0, 1, 1], [0, 0, 1, 1], [-1, 1, -1, 1], [1, 1, -1, -1], [1, 1, 1, 1], card_title="Auto Quiver3D")
    vox = [[[(i + j + k) % 2 == 0 for k in range(3)] for j in range(3)] for i in range(3)]
    fig[1, 2].voxels(vox, cmap="turbo", card_title="Voxels")
    fig[1, 3].contourf(z_grid, levels=7, view="3d", lines=True, card_title="Contourf 3D")

    png_p = fig.save(tmp_path / "all_3d.png", scale=1.0)
    svg_p = fig.save(tmp_path / "all_3d.svg")
    html_p = fig.save(tmp_path / "all_3d.html")
    txt_p = fig.save(tmp_path / "all_3d.txt")

    with Image.open(png_p) as im:
        assert im.size == (1280, 680)
    svg_txt = svg_p.read_text(encoding="utf-8")
    assert "<polygon" in svg_txt and "Surface3D" in svg_txt
    assert "Auto Plot3D Helix" in html_p.read_text(encoding="utf-8")
    assert "voxels" in txt_p.read_text(encoding="utf-8")


def test_dynamic_surface3d_animated_gif(tmp_path):
    def wave_3d(t: float):
        return [
            [math.sin(i * 0.6 - 2.0 * t) * math.cos(j * 0.6) for j in range(7)]
            for i in range(7)
        ]

    s = fx.surface(wave_3d, cmap="viridis", size=(420, 300), card_title="Wave 3D")
    gif_p = s.save(tmp_path / "wave3d.gif", duration=0.4, fps=5)
    assert gif_p.exists() and gif_p.stat().st_size > 1000
