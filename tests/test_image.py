"""Tests for `fx.Image` / `fx.image` / `fig.image` (`Field2D` family: Light file/PIL & Hard 2D/3D array viewer with circular Loupe & A/B compare)."""

from __future__ import annotations

import io
import math
from pathlib import Path
from PIL import Image as PILImage
import pytest

import fluxio as fx


class _DuckArray:
    """Minimal NumPy/PyTorch-like array wrapper for testing `.shape` / `.dtype` / `.tolist()` without requiring torch."""

    def __init__(self, data: list, shape: tuple[int, ...], dtype: str = "float32") -> None:
        self._data = data
        self.shape = shape
        self.dtype = dtype

    def tolist(self) -> list:
        return self._data


def _make_sample_pil(w: int = 80, h: int = 60) -> PILImage.Image:
    im = PILImage.new("RGBA", (w, h), (18, 26, 46, 255))
    px = im.load()
    assert px is not None
    for y in range(h):
        for x in range(w):
            # Crisp high-contrast target cross at (40, 30) for loupe verification
            if abs(x - 40) <= 1 and abs(y - 30) <= 8:
                px[x, y] = (56, 189, 248, 255)
            elif abs(y - 30) <= 1 and abs(x - 40) <= 8:
                px[x, y] = (249, 115, 22, 255)
            elif (x // 8 + y // 8) % 2 == 0:
                px[x, y] = (30, 41, 59, 255)
    return im


def test_image_hierarchy_and_exclusive_naming():
    pil_im = _make_sample_pil(48, 36)
    vis = fx.Image(pil_im, title="Chip Die Inspection")
    assert isinstance(vis, fx.Image)
    assert isinstance(vis, fx.Field2D)
    assert isinstance(vis, fx.Visual)
    assert not isinstance(vis, fx.Axis2D)

    # User explicitly requested `image()` only (no `imshow` clutter)
    assert hasattr(fx, "image")
    assert hasattr(fx.Figure, "image")
    assert not hasattr(fx, "imshow")
    assert not hasattr(fx.Figure, "imshow")


def test_image_light_modes_file_bytes_pil_and_data_url(tmp_path: Path):
    pil_im = _make_sample_pil(64, 48)
    png_path = tmp_path / "sample.png"
    pil_im.save(png_path, format="PNG")
    raw_bytes = png_path.read_bytes()

    # 1. File path (str and Path)
    v_str = fx.image(str(png_path), label="From Str Path")
    c_str = v_str.to_spec()["cells"][0]
    assert c_str["kind"] == "image"
    assert c_str["source_kind"] == "rgba"
    assert c_str["img_width"] == 64
    assert c_str["img_height"] == 48
    assert c_str["axes"] is False
    assert c_str["colorbar"] is False
    assert c_str["interpolation"] == "nearest"
    assert c_str["aspect"] == "equal"
    assert c_str["data_url"].startswith("data:image/png;base64,")

    # 2. Path object & raw bytes & PIL Image & data URI
    v_path = fx.image(png_path)
    v_bytes = fx.image(raw_bytes)
    v_pil = fx.image(pil_im)
    v_uri = fx.image(c_str["data_url"])
    for v in (v_path, v_bytes, v_pil, v_uri):
        cell = v.to_spec()["cells"][0]
        assert cell["img_width"] == 64
        assert cell["img_height"] == 48
        assert cell["data_url"].startswith("data:image/png;base64,")


def test_image_hard_modes_scalar_2d_rgb_float_and_chw_tensor():
    # 1. 2D scalar matrix -> mapped via cmap ('magma' & 'gray'), axes=True & colorbar=True by default
    mat_2d = [
        [math.sin(x * 0.3) * math.cos(y * 0.25) * 10.0 for x in range(24)]
        for y in range(16)
    ]
    v_mat = fx.image(mat_2d, cmap="magma", vmin=-10.0, vmax=10.0, label="Wavelet Matrix")
    c_mat = v_mat.to_spec()["cells"][0]
    assert c_mat["source_kind"] == "scalar"
    assert c_mat["img_width"] == 24
    assert c_mat["img_height"] == 16
    assert c_mat["axes"] is True
    assert c_mat["colorbar"] is True
    assert c_mat["vmin"] == pytest.approx(-10.0)
    assert c_mat["vmax"] == pytest.approx(10.0)
    assert len(c_mat["scalar_grid"]) == 16
    assert len(c_mat["scalar_grid"][0]) == 24

    # Grayscale colormap support
    v_gray = fx.image(mat_2d, cmap="gray")
    assert v_gray.to_spec()["cells"][0]["cmap"] == "gray"

    # 2. 3D RGB float [0..1] array (H, W, 3)
    rgb_float = [
        [[x / 19.0, y / 11.0, 0.5] for x in range(20)]
        for y in range(12)
    ]
    c_rgb = fx.image(rgb_float).to_spec()["cells"][0]
    assert c_rgb["source_kind"] == "rgba"
    assert c_rgb["img_width"] == 20
    assert c_rgb["img_height"] == 12
    assert c_rgb["axes"] is False
    assert c_rgb["colorbar"] is False

    # 3. Channel-first (3, H, W) PyTorch/Vision tensor auto-detection
    chw_data = [
        [[1.0 for _ in range(18)] for _ in range(10)],  # R
        [[0.5 for _ in range(18)] for _ in range(10)],  # G
        [[0.2 for _ in range(18)] for _ in range(10)],  # B
    ]
    chw_tensor = _DuckArray(chw_data, shape=(3, 10, 18), dtype="float32")
    c_chw = fx.image(chw_tensor).to_spec()["cells"][0]
    assert c_chw["img_width"] == 18
    assert c_chw["img_height"] == 10
    assert c_chw["source_kind"] == "rgba"


def test_image_loupe_three_modes_and_exact_multiplier_math():
    pil_im = _make_sample_pil(120, 90)

    # Mode 1: Fixed / hardcoded (20 px diameter * 5 multiplier = 100 px lens diameter)
    v_fixed = fx.image(pil_im, loupe=(60, 45, 20, 5))
    v_fixed.loupe(x=24, y=20, size=14, zoom=4, inset="top-right", color="#f97316")
    loupes_fixed = v_fixed.to_spec()["cells"][0]["loupes"]
    assert len(loupes_fixed) == 2
    assert loupes_fixed[0]["mode"] == "fixed"
    assert loupes_fixed[0]["x"] == pytest.approx(60.0)
    assert loupes_fixed[0]["y"] == pytest.approx(45.0)
    assert loupes_fixed[0]["size"] == pytest.approx(20.0)
    assert loupes_fixed[0]["zoom"] == pytest.approx(5.0)
    assert loupes_fixed[0]["lens_size"] == pytest.approx(100.0)
    assert loupes_fixed[0]["inset"] is None
    assert loupes_fixed[1]["inset"] == "top-right"
    assert loupes_fixed[1]["lens_size"] == pytest.approx(56.0)

    # Mode 2: Dynamic (4 editable text inputs on bottom bar)
    v_dyn = fx.image(pil_im).loupe("dynamic", x=50, y=40, size=20, multiplier=5)
    l_dyn = v_dyn.to_spec()["cells"][0]["loupes"]
    assert len(l_dyn) == 1
    assert l_dyn[0]["mode"] == "dynamic"
    assert l_dyn[0]["x"] == pytest.approx(50.0)
    assert l_dyn[0]["y"] == pytest.approx(40.0)
    assert l_dyn[0]["size"] == pytest.approx(20.0)
    assert l_dyn[0]["zoom"] == pytest.approx(5.0)

    # Mode 3: Follow (tracks cursor on hover)
    v_fol = fx.image(pil_im).loupe("follow", size=24, zoom=4)
    l_fol = v_fol.to_spec()["cells"][0]["loupes"]
    assert len(l_fol) == 1
    assert l_fol[0]["mode"] == "follow"
    assert l_fol[0]["size"] == pytest.approx(24.0)
    assert l_fol[0]["zoom"] == pytest.approx(4.0)

    # Normalized [0..1] coordinates & out-of-bounds safety clamping + credit/caption line
    v_norm = fx.image(pil_im, credit="Source : Danfoss").loupe(
        "fixed", x=0.25, y=0.50, size=0.20, zoom=2.5, inset="bottom-right"
    ).loupe("fixed", x=9999, y=-50, size=20, zoom=2.2)
    c_norm = v_norm.to_spec()["cells"][0]
    assert c_norm["caption"] == "Source : Danfoss"
    # Standalone size automatically adds vertical room for caption without compressing image!
    assert v_norm.to_spec()["size"] == [900, 538]
    lp_n, lp_clamp = c_norm["loupes"]
    assert lp_n["x"] == pytest.approx(120 * 0.25)
    assert lp_n["y"] == pytest.approx(90 * 0.50)
    assert lp_n["size"] == pytest.approx(90 * 0.20)
    assert lp_clamp["x"] == pytest.approx(120.0)
    assert lp_clamp["y"] == pytest.approx(0.0)


def test_image_ab_compare_and_all_exports_and_variants(tmp_path: Path):
    before = _make_sample_pil(80, 60)
    after = PILImage.new("RGBA", (80, 60), (16, 185, 129, 255))

    fig = fx.Figure(rows=1, cols=2, title="Image Inspection Suite", size=(780, 420))
    fig[0, 0].style(accent="#38bdf8", accent_side="left").image(
        before,
        compare=after,
        compare_pos=0.45,
        compare_labels=("Raw", "Filtered"),
        card_title="A/B Split + Inset Loupe",
    ).loupe(x=40, y=30, size=16, zoom=4, inset="top-right")

    mat = [[math.cos(x * 0.25) + math.sin(y * 0.25) for x in range(20)] for y in range(16)]
    fig[0, 1].style(variant="reverse", accent="#7c3aed", accent_side="right").image(
        mat,
        cmap="viridis",
        colorbar=True,
        allow_3d=True,
        view="3d",
        card_title="Scalar Matrix + Dynamic Loupe",
    ).loupe("dynamic", x=10, y=8, size=6, zoom=4)

    spec = fig.to_spec()
    assert spec["cells"][0]["compare_data_url"].startswith("data:image/png;base64,")
    assert spec["cells"][0]["compare_pos"] == pytest.approx(0.45)
    assert spec["cells"][0]["compare_labels"] == ["Raw", "Filtered"]

    p_png = fig.save(tmp_path / "img.png", scale=1.5)
    p_svg = fig.save(tmp_path / "img.svg")
    p_html = fig.save(tmp_path / "img.html")
    p_json = fig.save(tmp_path / "img.json")
    txt = fig.to_text(ansi=True, width=76)

    assert p_png.stat().st_size > 2000
    with PILImage.open(p_png) as out_im:
        assert out_im.size == (int(780 * 1.5), int(420 * 1.5))
    svg_text = p_svg.read_text(encoding="utf-8")
    assert "<svg" in svg_text and "data:image/png;base64," in svg_text
    assert p_html.stat().st_size > 4000
    assert p_json.stat().st_size > 1000
    assert "Image Inspection Suite" in txt


def test_image_dynamic_callable_gif_export(tmp_path: Path):
    dyn_img = fx.image(
        lambda t: [
            [math.sin(x * 0.35 + t * math.pi) * math.cos(y * 0.35) for x in range(16)]
            for y in range(12)
        ],
        cmap="plasma",
        vmin=-1.0,
        vmax=1.0,
        size=(420, 280),
        fps=10,
    )
    assert dyn_img.is_dynamic is True
    gif_path = dyn_img.save(tmp_path / "wave_img.gif", duration=0.6, fps=10, scale=0.8)
    assert gif_path.exists() and gif_path.stat().st_size > 1000
