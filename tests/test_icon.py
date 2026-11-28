import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw
import pytest
import fluxio as fx


BURGER_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
  <path d="M4 10 C4 5.5 20 5.5 20 10 Z" fill="#111827"/>
  <rect x="3" y="11.5" width="18" height="3" rx="1.5" fill="#111827"/>
  <path d="M4 16 L20 16 C20 19 18 20 12 20 C6 20 4 19 4 16 Z" fill="#111827"/>
</svg>"""

PIZZA_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
  <path fill-rule="evenodd" fill="#111827"
    d="M12 2 L22 20 Q12 23 2 20 Z M11 11 A1.6 1.6 0 1 0 11 14.2 A1.6 1.6 0 1 0 11 11 Z"/>
</svg>"""

MULTICOLOR_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
  <rect x="2" y="2" width="9" height="20" fill="#ef4444"/>
  <rect x="13" y="2" width="9" height="20" fill="#3b82f6"/>
</svg>"""


def test_icon_creation_svg_file_inline_and_png_raster(tmp_path):
    svg_file = tmp_path / "burger.svg"
    svg_file.write_text(BURGER_SVG, encoding="utf-8")

    png_file = tmp_path / "dark_logo.png"
    im = Image.new("RGBA", (32, 32), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse([6, 6, 26, 26], fill=(15, 23, 42, 255))
    im.save(png_file)

    ic_file = fx.Icon(svg_file, force_color=True, scale=1.2, symbol="🍔")
    ic_inline = fx.Icon(BURGER_SVG, force_color=True, scale=1.2, symbol="🍔")
    # Identical SVG content + identical options -> deterministic deduplicated ID
    assert ic_file.id == ic_inline.id
    assert ic_file.id.startswith("icon_")
    assert ic_file.kind == "svg"
    assert ic_file.force_color is True
    assert ic_file.scale == pytest.approx(1.2)
    assert ic_file.symbol == "🍔"

    ic_png = fx.Icon(
        png_file,
        force_color=False,
        anchor="bottom",
        badge=True,
        rotate=15.0,
        opacity=0.9,
        symbol="◈",
    )
    assert ic_png.kind == "raster"
    assert ic_png.anchor == "bottom"
    assert ic_png.badge == "#ffffff"
    assert ic_png.rotate == pytest.approx(15.0)
    assert ic_png.data_uri.startswith("data:image/png;base64,")

    with pytest.raises(ValueError):
        fx.Icon(BURGER_SVG, anchor="diagonal")


def test_icon_force_color_modes_preserve_or_tint_pixels():
    # 1. force_color=False preserves original red (#ef4444) and blue (#3b82f6) halves
    brand = fx.Icon(MULTICOLOR_LOGO_SVG, force_color=False)
    pil_orig = brand.render_pillow(48, target_color="#22c55e")
    assert pil_orig.size == (48, 48)
    left_px = pil_orig.getpixel((12, 24))
    right_px = pil_orig.getpixel((36, 24))
    assert left_px[0] > 200 and left_px[2] < 100  # Red half preserved
    assert right_px[2] > 200 and right_px[0] < 100  # Blue half preserved

    # 2. force_color=True dynamically tints to point/series target_color (#22c55e green)
    dynamic_tint = fx.Icon(BURGER_SVG, force_color=True)
    pil_green = dynamic_tint.render_pillow(48, target_color="#22c55e")
    mid_px = pil_green.getpixel((24, 26))
    assert mid_px[3] > 200
    assert mid_px[1] > 170 and mid_px[0] < 80  # Tinted green!

    # 3. force_color="#f97316" forces fixed orange regardless of target_color
    fixed_orange = fx.Icon(BURGER_SVG, force_color="#f97316")
    pil_orange = fixed_orange.render_pillow(48, target_color="#38bdf8")
    opx = pil_orange.getpixel((24, 26))
    assert opx[0] > 220 and 90 < opx[1] < 150 and opx[2] < 60

    # 4. Even-odd cutout hole inside PIZZA_SVG stays transparent!
    pizza = fx.Icon(PIZZA_SVG, force_color="#eab308")
    pil_pizza = pizza.render_pillow(64)
    # Pepperoni hole centered around (x=11/24*64≈29, y=12.6/24*64≈34)
    hole_px = pil_pizza.getpixel((29, 34))
    crust_px = pil_pizza.getpixel((32, 48))
    assert hole_px[3] < 40
    assert crust_px[3] > 200


def test_scatter_custom_icons_deduplication_mutations_fusion_and_exports(tmp_path, capsys):
    burger = fx.Icon(BURGER_SVG, force_color=True, scale=1.15, symbol="🍔")
    pizza = fx.Icon(PIZZA_SVG, force_color=True, scale=1.15, symbol="🍕")
    ai_logo = fx.Icon(
        MULTICOLOR_LOGO_SVG,
        force_color=False,
        anchor="bottom",
        badge="#ffffff",
        symbol="🤖",
    )

    # 6 points using only 2 distinct Icon instances -> deduplicated in spec["icons"]!
    sc = fx.Scatter(
        [1, 2, 3, 4, 2.5, 2.5],
        [2, 4, 3, 5, 3.0, 3.0],
        s=14,
        color=["#f97316", "#ef4444", "#f97316", "#eab308", "#f97316", "#ef4444"],
        marker=[burger, pizza, burger, pizza, burger, pizza],
        label="Fast-Food (Burger & Pizza)",
        title="Custom SVG Icons & Radial Icon Fusion",
    )

    spec0 = sc.to_spec()
    assert len(spec0["icons"]) == 2
    assert burger.id in spec0["icons"]
    assert pizza.id in spec0["icons"]

    # Post-creation mutation with a 3rd icon (`ai_logo` with badge & anchor="bottom")
    sc.add_points(5.0, 4.5, s=16, marker=ai_logo)
    sc.set_point(0, marker=pizza)
    spec1 = sc.to_spec()
    assert len(spec1["icons"]) == 3
    assert spec1["cells"][0]["series"][0]["markers"][0] == pizza.id
    assert spec1["cells"][0]["series"][0]["markers"][-1] == ai_logo.id

    # Terminal print with wide 2-column emojis ('🍔', '🍕', '🤖') must keep exact row alignment!
    txt_plain = sc.to_text(ansi=False, width=76)
    lines = [ln for ln in txt_plain.splitlines() if ln.strip()]
    # Every card border row must have identical visual column width
    from fluxio.icon import terminal_display_width

    box_lines = [ln for ln in lines if ln.startswith(("╭", "│", "╰"))]
    widths = {terminal_display_width(ln) for ln in box_lines}
    assert len(widths) == 1

    print(sc)
    assert "Custom SVG Icons" in capsys.readouterr().out

    # Exports: PNG, SVG, HTML, GIF, TERM.SVG
    png_p = sc.save(tmp_path / "icons_scatter.png", scale=1.0)
    svg_p = sc.save(tmp_path / "icons_scatter.svg")
    html_p = sc.save(tmp_path / "icons_scatter.html")
    term_svg_p = sc.save(tmp_path / "icons_scatter.term.svg")

    with Image.open(png_p) as im:
        assert im.size == (840, 460)

    svg_xml = svg_p.read_text(encoding="utf-8")
    ET.fromstring(svg_xml)
    assert "fx_wedge_" in svg_xml  # Half-burger / half-pizza radial fusion in SVG!
    assert burger.id in html_p.read_text(encoding="utf-8")
    ET.fromstring(term_svg_p.read_text(encoding="utf-8"))
