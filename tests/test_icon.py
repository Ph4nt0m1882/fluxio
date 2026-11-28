from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import threading
from urllib.error import HTTPError
import xml.etree.ElementTree as ET
from PIL import Image, ImageDraw
import pytest
import fluxio as fx
import fluxio.icon as fx_icon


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


def test_icon_http_url_and_persistent_offline_disk_cache(tmp_path, monkeypatch):
    cache_root = tmp_path / "fx_cache"
    monkeypatch.setenv("FLUXIO_CACHE_DIR", str(cache_root))

    png_buf = io.BytesIO()
    im = Image.new("RGBA", (24, 24), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle([4, 4, 20, 20], fill=(34, 197, 94, 255))
    im.save(png_buf, format="PNG")
    png_bytes = png_buf.getvalue()

    hits: list[str] = []

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            hits.append(self.path)
            if self.path == "/logo.svg":
                body = MULTICOLOR_LOGO_SVG.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "image/svg+xml")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            elif self.path == "/badge.png":
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Length", str(len(png_bytes)))
                self.end_headers()
                self.wfile.write(png_bytes)
            else:
                self.send_response(404)
                self.end_headers()

        def log_message(self, format, *args):  # noqa: A002
            return

    server = HTTPServer(("127.0.0.1", 0), _Handler)
    port = server.server_port
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    svg_url = f"http://127.0.0.1:{port}/logo.svg"
    png_url = f"http://127.0.0.1:{port}/badge.png"
    try:
        ic_svg_1 = fx.Icon(svg_url, force_color=False)
        ic_png_1 = fx.Icon(png_url, force_color=False)
        assert ic_svg_1.kind == "svg"
        assert ic_png_1.kind == "raster"
        assert hits == ["/logo.svg", "/badge.png"]
    finally:
        # Shut down the HTTP server completely to prove 100% offline disk cache replay!
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)

    ic_svg_2 = fx.Icon(svg_url, force_color=False)
    ic_png_2 = fx.Icon(png_url, force_color=False)
    assert ic_svg_2.id == ic_svg_1.id
    assert ic_png_2.id == ic_png_1.id
    assert hits == ["/logo.svg", "/badge.png"]  # Zero extra network requests!
    assert any((cache_root / "icons").iterdir())


def test_icon_catalogs_simple_icons_lucide_iconify_and_svg_inheritance(tmp_path, monkeypatch):
    monkeypatch.setenv("FLUXIO_CACHE_DIR", str(tmp_path / "catalog_cache"))

    # Authentic Simple Icons format (`fill` on root `<svg>`, `<title>` child, no `width`/`height`)
    claude_si_svg = (
        '<svg role="img" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="#D97757">'
        "<title>Claude</title>"
        '<path d="M4 4 H20 V20 H4 Z"/>'
        "</svg>"
    )
    gemini_si_svg = (
        '<svg role="img" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg" fill="#8E75B2">'
        "<title>Google Gemini</title>"
        '<path d="M12 2 L22 12 L12 22 L2 12 Z"/>'
        "</svg>"
    )
    # Authentic Iconify Simple-Icons fallback (`fill="currentColor"`, `width="1em"`)
    openai_iconify_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1em" height="1em" viewBox="0 0 24 24">'
        '<path fill="currentColor" d="M4 4 H20 V20 H4 Z"/>'
        "</svg>"
    )
    # Authentic Lucide stroke-only format (`fill="none" stroke="currentColor" stroke-width="2"`)
    lucide_ring_svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="1em" height="1em" viewBox="0 0 24 24" '
        'fill="none" stroke="currentColor" stroke-width="2.5" stroke-linecap="round" stroke-linejoin="round">'
        '<circle cx="12" cy="12" r="8"/>'
        "</svg>"
    )

    requested_urls: list[str] = []

    def _fake_http_get(url: str, timeout: float = 6.0) -> tuple[bytes, str]:
        requested_urls.append(url)
        if url == "https://cdn.simpleicons.org/claude":
            return (claude_si_svg.encode("utf-8"), "image/svg+xml")
        if url == "https://cdn.simpleicons.org/googlegemini":
            return (gemini_si_svg.encode("utf-8"), "image/svg+xml")
        if url == "https://cdn.simpleicons.org/openai":
            raise HTTPError(url, 404, "Not Found", hdrs=None, fp=None)  # type: ignore[arg-type]
        if url == "https://api.iconify.design/simple-icons/openai.svg":
            return (openai_iconify_svg.encode("utf-8"), "image/svg+xml")
        if url == "https://api.iconify.design/lucide/pizza.svg":
            return (lucide_ring_svg.encode("utf-8"), "image/svg+xml")
        if url == "https://api.iconify.design/mdi/hamburger.svg":
            return (BURGER_SVG.encode("utf-8"), "image/svg+xml")
        if url == "https://api.iconify.design/tabler/rocket.svg":
            return (BURGER_SVG.encode("utf-8"), "image/svg+xml")
        raise AssertionError(f"Unexpected URL fetched: {url}")

    monkeypatch.setattr(fx_icon, "_http_get_bytes", _fake_http_get)

    # 1. `si:claude` & `fx.Icon.brand("claude")` share cache and preserve Simple Icons `#D97757`!
    ic_claude_a = fx.Icon("si:claude", badge="#ffffff")
    ic_claude_b = fx.Icon.brand("claude", badge="#ffffff")
    assert ic_claude_a.id == ic_claude_b.id
    assert requested_urls.count("https://cdn.simpleicons.org/claude") == 1

    pil_claude = ic_claude_a.render_pillow(48)
    c_px = pil_claude.getpixel((24, 24))
    # #D97757 -> (217, 119, 87)
    assert c_px[0] > 190 and 95 < c_px[1] < 145 and c_px[2] < 110

    # Vector SVG export must ALSO inherit `<svg fill="#D97757">` on inner `<g>` and drop `<title>`!
    svg_frag = fx_icon.render_icon_svg_markup(ic_claude_a.to_dict(), 50.0, 50.0, 12.0, "#38bdf8")
    ET.fromstring(svg_frag)
    assert "#D97757" in svg_frag or "#d97757" in svg_frag.lower()
    assert "<title>" not in svg_frag

    # 2. Friendly brand alias `gemini` -> `googlegemini`
    ic_gem = fx.Icon.brand("gemini")
    assert "https://cdn.simpleicons.org/googlegemini" in requested_urls
    assert ic_gem.kind == "svg"

    # 3. 404 fallback on `cdn.simpleicons.org/openai` -> `api.iconify.design/simple-icons/openai.svg` + `#10a37f`!
    ic_oai = fx.Icon.brand("gpt")  # alias `gpt` -> `openai`
    assert "https://cdn.simpleicons.org/openai" in requested_urls
    assert "https://api.iconify.design/simple-icons/openai.svg" in requested_urls
    pil_oai = ic_oai.render_pillow(48)
    oai_px = pil_oai.getpixel((24, 24))
    # #10a37f -> (16, 163, 127)
    assert oai_px[0] < 50 and oai_px[1] > 140 and oai_px[2] > 100

    # 4. Stroke-only Lucide icon (`lucide:pizza` / `fx.Icon.lucide("pizza")`) stays hollow at center!
    ic_luc = fx.Icon.lucide("pizza", force_color="#f97316")
    assert ic_luc.id == fx.Icon("lucide:pizza", force_color="#f97316").id
    pil_luc = ic_luc.render_pillow(64)
    # Center (32, 32) of ring r=8/24*64≈21.3 must be transparent, ring top (32, 11) must be orange!
    assert pil_luc.getpixel((32, 32))[3] < 20
    ring_px = pil_luc.getpixel((32, 11))
    assert ring_px[3] > 150 and ring_px[0] > 200

    svg_luc = fx_icon.render_icon_svg_markup(ic_luc.to_dict(), 40.0, 40.0, 12.0, "#38bdf8")
    ET.fromstring(svg_luc)
    assert 'fill="none"' in svg_luc

    # 5. `mdi:hamburger` and `fx.Icon.iconify("tabler:rocket")`
    ic_mdi = fx.Icon("mdi:hamburger", force_color=True)
    ic_tab = fx.Icon.iconify("tabler/rocket", force_color=True)
    assert ic_mdi.kind == "svg" and ic_tab.kind == "svg"

