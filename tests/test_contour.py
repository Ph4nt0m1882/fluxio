from __future__ import annotations

import math
from pathlib import Path

from PIL import Image
import pytest

import fluxio as fx


def _make_peaks_grid(nx: int = 18, ny: int = 16) -> tuple[list[float], list[float], list[list[float]]]:
    xs = [-2.5 + 5.0 * j / (nx - 1) for j in range(nx)]
    ys = [-2.0 + 4.0 * i / (ny - 1) for i in range(ny)]
    z = [
        [
            math.exp(-((x - 0.8) ** 2 + (y - 0.5) ** 2))
            - 0.8 * math.exp(-((x + 0.9) ** 2 + (y + 0.6) ** 2))
            for x in xs
        ]
        for y in ys
    ]
    return xs, ys, z


def test_contour_hierarchy_matrix_list_and_numpy_inputs():
    assert issubclass(fx.Contour, fx.Field2D)
    assert issubclass(fx.Contour, fx.Visual)

    xs, ys, z = _make_peaks_grid()

    # 1. Standard 2D list input (isolines)
    c = fx.contour(z, x=xs, y=ys, levels=8, cmap="viridis", card_title="Peaks")
    assert isinstance(c, fx.Contour)
    spec = c.to_dict()
    assert spec["kind"] == "contour"
    assert spec["fill"] is False
    assert spec["lines"] is True
    assert len(spec["levels"]) >= 4
    assert len(spec["isolines"]) == len(spec["levels"])
    assert any(len(iso["paths"]) > 0 for iso in spec["isolines"])
    assert spec["x_domain"] == [pytest.approx(-2.5), pytest.approx(2.5)]
    assert spec["y_domain"] == [pytest.approx(-2.0), pytest.approx(2.0)]

    # 2. Native fx.Matrix input (real)
    mat = fx.Matrix(z)
    cf = fx.contourf(mat, x=xs, y=ys, levels=[-0.6, -0.3, 0.0, 0.3, 0.6, 0.9], cmap="plasma")
    assert isinstance(cf, fx.Contour)
    spec_f = cf.to_dict()
    assert spec_f["fill"] is True
    assert spec_f["levels"] == [-0.6, -0.3, 0.0, 0.3, 0.6, 0.9]
    assert len(spec_f["band_colors"]) == 5

    # 3. Complex fx.Matrix input (uses magnitude |Z|)
    dft = fx.Matrix.dft(8)
    c_cplx = fx.contour(dft, levels=5)
    spec_c = c_cplx.to_dict()
    assert spec_c["nrows"] == 8 and spec_c["ncols"] == 8
    assert spec_c["vmin"] >= 0.0

    # 4. NaN holes are safely ignored
    z_nan = [row[:] for row in z]
    z_nan[4][5] = float("nan")
    spec_nan = fx.contourf(z_nan, x=xs, y=ys, levels=6, lines=True).to_dict()
    assert spec_nan["values"][4][5] is None
    assert any(len(iso["paths"]) > 0 for iso in spec_nan["isolines"])


def test_contour_clabel_lines_overlay_and_validation():
    xs, ys, z = _make_peaks_grid(14, 14)

    cf_lines = fx.contourf(z, x=xs, y=ys, levels=7, lines=True, clabel=True, cmap="magma")
    spec = cf_lines.to_dict()
    assert spec["fill"] is True
    assert spec["lines"] is True
    assert spec["clabel"] is True
    assert any(iso.get("label_pos") is not None for iso in spec["isolines"])

    # Validation errors
    with pytest.raises(ValueError):
        fx.contour([[1.0]])  # too small (< 2x2)
    with pytest.raises(ValueError):
        fx.contour(z, x=[0.0, 1.0])  # x length mismatch
    with pytest.raises(ValueError):
        fx.contour(z, y=[0.0, 1.0])  # y length mismatch


def test_contour_subplots_no_bg_and_all_exports(tmp_path: Path):
    xs, ys, z = _make_peaks_grid(14, 12)
    mat = fx.Matrix(z)

    fig = fx.Figure(rows=1, cols=2, title="Contour Dashboard", size=(640, 320))
    c1 = fig[0, 0].contour(mat, x=xs, y=ys, levels=7, clabel=True, cmap="viridis", card_title="Isolines")
    c2 = fig[0, 1].contourf(z, x=xs, y=ys, levels=8, lines=True, cmap="inferno", card_title="Filled")
    assert isinstance(c1, fx.Contour)
    assert isinstance(c2, fx.Contour)

    png_path = tmp_path / "contour.png"
    svg_path = tmp_path / "contour.svg"
    html_path = tmp_path / "contour.html"
    fig.save(png_path)
    fig.save(svg_path)
    fig.save(html_path)

    assert png_path.exists() and png_path.stat().st_size > 2000
    svg_txt = svg_path.read_text(encoding="utf-8")
    assert "<svg" in svg_txt and ("<polyline" in svg_txt or "<polygon" in svg_txt)
    html_txt = html_path.read_text(encoding="utf-8")
    assert '"kind": "contour"' in html_txt or '"kind":"contour"' in html_txt

    # TUI export
    tui = c2.to_text(ansi=False, width=60)
    assert "Filled" in tui and len(tui.splitlines()) >= 6

    # Transparent no_bg export
    nobg_png = tmp_path / "contour_nobg.png"
    fx.contourf(mat, x=xs, y=ys, levels=6, no_bg=True, size=(320, 240)).save(nobg_png)
    im = Image.open(nobg_png).convert("RGBA")
    assert im.getpixel((2, 2))[3] == 0


def test_contour_dynamic_callable_and_gif(tmp_path: Path):
    xs = [-2.0 + 4.0 * j / 9.0 for j in range(10)]
    ys = [-2.0 + 4.0 * i / 9.0 for i in range(10)]

    def wave_field(t: float) -> fx.Matrix:
        return fx.Matrix(
            [
                [math.sin(x + 2.0 * t) * math.cos(y - t) for x in xs]
                for y in ys
            ]
        )

    c = fx.contourf(wave_field, x=xs, y=ys, levels=6, cmap="viridis", fps=5, size=(320, 240))
    assert c.is_dynamic
    gif_path = tmp_path / "contour_anim.gif"
    c.save(gif_path, duration=0.4, fps=5)
    assert gif_path.exists() and gif_path.stat().st_size > 500
    im = Image.open(gif_path)
    assert getattr(im, "n_frames", 1) >= 2
