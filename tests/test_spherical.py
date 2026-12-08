from __future__ import annotations

import math
from pathlib import Path

from PIL import Image as PILImage
import pytest

import fluxio as fx


def _make_latlon_field(nlat: int = 18, nlon: int = 32):
    lons = [-180.0 + 360.0 * j / (nlon - 1) for j in range(nlon)]
    lats = [-90.0 + 180.0 * i / (nlat - 1) for i in range(nlat)]
    # Y_3^2-like planetary wave + zonal temperature gradient
    z = [
        [
            math.cos(math.radians(lat)) ** 2 * math.cos(2.0 * math.radians(lon))
            + 0.6 * math.cos(math.radians(lat))
            for lon in lons
        ]
        for lat in lats
    ]
    # Zonal trade winds + Rossby wave perturbation
    u = [
        [
            -math.cos(2.0 * math.radians(lat)) * math.cos(math.radians(lat))
            for _lon in lons
        ]
        for lat in lats
    ]
    v = [
        [
            0.45 * math.sin(2.0 * math.radians(lon)) * math.cos(math.radians(lat))
            for lon in lons
        ]
        for lat in lats
    ]
    return lons, lats, z, u, v


def test_spherical_geometry_property_and_validation():
    lons, lats, z, u, v = _make_latlon_field(12, 20)
    mat_z = fx.Matrix(z)

    c = fx.contourf(mat_z, x=lons, y=lats, geometry="spherical", cmap="turbo")
    spec = c.to_dict()
    assert spec["geometry"] == "spherical"
    assert spec["allow_3d"] is True
    assert spec["view"] == "3d"

    # Planar default remains unchanged
    c_plan = fx.contour(mat_z, x=lons, y=lats)
    assert c_plan.to_dict()["geometry"] == "planar"

    # Invalid geometry raises ValueError
    with pytest.raises(ValueError):
        fx.contour(mat_z, geometry="hyperbolic")
    with pytest.raises(ValueError):
        fx.quiver(u, v, geometry="torus")


def test_spherical_all_five_field2d_charts_and_exports(tmp_path: Path):
    lons, lats, z, u, v = _make_latlon_field(16, 28)

    # Create a synthetic equirectangular RGB planetary texture (32x64)
    tex = PILImage.new("RGB", (64, 32))
    px = tex.load()
    for iy in range(32):
        for ix in range(64):
            lat = 90.0 - 180.0 * iy / 31.0
            lon = -180.0 + 360.0 * ix / 63.0
            land = math.sin(math.radians(lon) * 2.0) * math.cos(math.radians(lat) * 1.5) > 0.15
            px[ix, iy] = (34, 139, 87) if land else (22, 78, 160)

    fig = fx.Figure(rows=2, cols=3, title="Spherical Field2D Suite", size=(960, 580))
    c_img = fig[0, 0].image(tex, geometry="spherical", elev=24, azim=-25, card_title="Earth Texture")
    c_mesh = fig[0, 1].colormesh(z, x=lons, y=lats, geometry="spherical", cmap="viridis", card_title="Spherical Mesh")
    c_cnt = fig[0, 2].contourf(fx.Matrix(z), x=lons, y=lats, levels=8, lines=True, geometry="spherical", cmap="turbo", card_title="Spherical Contourf")
    c_qv = fig[1, 0].quiver(fx.Matrix(u), fx.Matrix(v), x=lons, y=lats, stride=2, normalize=True, geometry="spherical", cmap="plasma", card_title="Planetary Winds")
    c_st = fig[1, 1].streamplot(fx.Matrix(u), fx.Matrix(v), x=lons, y=lats, density=0.9, geometry="spherical", cmap="inferno", card_title="Jet Streamlines")
    c_iso = fig[1, 2].contour(fx.Matrix(z), x=lons, y=lats, levels=7, clabel=True, geometry="spherical", elev=-20, azim=45, cmap="magma", card_title="Southern Hemisphere")

    for vis in (c_img, c_mesh, c_cnt, c_qv, c_st, c_iso):
        assert vis.geometry == "spherical"

    png_path = tmp_path / "spherical_suite.png"
    svg_path = tmp_path / "spherical_suite.svg"
    html_path = tmp_path / "spherical_suite.html"
    fig.save(png_path)
    fig.save(svg_path)
    fig.save(html_path)

    assert png_path.exists() and png_path.stat().st_size > 5000
    svg_txt = svg_path.read_text(encoding="utf-8")
    assert "<svg" in svg_txt and "<circle" in svg_txt
    html_txt = html_path.read_text(encoding="utf-8")
    assert '"geometry": "spherical"' in html_txt or '"geometry":"spherical"' in html_txt

    # Transparent no_bg spherical export
    nobg_png = tmp_path / "globe_nobg.png"
    fx.contourf(fx.Matrix(z), x=lons, y=lats, geometry="spherical", no_bg=True, size=(320, 280)).save(nobg_png)
    im = PILImage.open(nobg_png).convert("RGBA")
    assert im.getpixel((2, 2))[3] == 0


def test_spherical_dynamic_wave_gif(tmp_path: Path):
    lons = [-180.0 + 360.0 * j / 19.0 for j in range(20)]
    lats = [-90.0 + 180.0 * i / 11.0 for i in range(12)]

    def planetary_wave(t: float) -> fx.Matrix:
        phase = 2.0 * math.pi * t
        return fx.Matrix(
            [
                [
                    math.cos(math.radians(lat)) ** 2 * math.cos(2.0 * math.radians(lon) - phase)
                    for lon in lons
                ]
                for lat in lats
            ]
        )

    g = fx.contourf(
        planetary_wave,
        x=lons,
        y=lats,
        levels=7,
        geometry="spherical",
        cmap="turbo",
        fps=5,
        size=(320, 260),
    )
    gif_path = tmp_path / "globe_wave.gif"
    g.save(gif_path, duration=0.4, fps=5)
    assert gif_path.exists() and gif_path.stat().st_size > 500
    im = PILImage.open(gif_path)
    assert getattr(im, "n_frames", 1) >= 2
