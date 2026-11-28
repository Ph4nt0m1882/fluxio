import itertools
import xml.etree.ElementTree as ET
from PIL import Image
import pytest
import fluxio as fx


AI_LOGO_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
  <polygon points="12,2 22,12 12,22 2,12" fill="#38bdf8"/>
  <circle cx="12" cy="12" r="4.5" fill="#f97316"/>
</svg>"""


def test_bar_three_level_hierarchy_and_orientations():
    assert issubclass(fx.Bar, fx.Axis2D)
    assert issubclass(fx.Axis2D, fx.Visual)
    ancestors = [c for c in fx.Bar.__mro__ if c is not object]
    assert ancestors == [fx.Bar, fx.Axis2D, fx.Visual]

    # 1. Vertical bar from categories + values
    b_v = fx.Bar(["Burger", "Pizza", "Tacos"], [64, 48, 31], label="Ventes", show_values=True, unit="k€")
    c_v = b_v.to_spec()["cells"][0]
    assert c_v["kind"] == "bar"
    assert c_v["orientation"] == "v"
    assert c_v["mode"] == "grouped"
    assert c_v["categories"] == ["Burger", "Pizza", "Tacos"]
    assert c_v["series"][0]["values"] == [64.0, 48.0, 31.0]
    assert c_v["show_values"] is True
    assert c_v["unit"] == "k€"

    # 2. Horizontal bar via `fx.barh(...)` convenience constructor + dict input
    b_h = fx.barh({"Gemini": 92.6, "Claude": 89.4, "GPT": 88.1}, show_values=True, unit="%")
    assert isinstance(b_h, fx.Bar)
    c_h = b_h.to_spec()["cells"][0]
    assert c_h["orientation"] == "h"
    assert c_h["categories"] == ["Gemini", "Claude", "GPT"]
    assert c_h["series"][0]["values"] == pytest.approx([92.6, 89.4, 88.1])


def test_bar_grouped_stacked_percent_modes_and_mutations():
    fig = fx.Figure(rows=1, cols=3, size=(960, 380))

    # Slot (0, 0): Grouped multi-series
    g = fig[0, 0].bar(["Paris", "Lyon"], [50, 40], label="Burgers", mode="grouped")
    g2 = fig[0, 0].bar(["Paris", "Lyon"], [30, 45], label="Pizzas")
    assert g is g2

    # Slot (0, 1): Stacked multi-series
    s = fig[0, 1].bar(["Q1", "Q2"], [30, 50], label="Cloud", mode="stacked")
    fig[0, 1].bar(["Q1", "Q2"], [20, 25], label="Edge")

    # Slot (0, 2): Percent (100% normalized) horizontal via `.barh(...)`
    pct = fig[0, 2].barh(["Mobile", "Desktop"], [75, 30], label="iOS/Mac", mode="percent")
    fig[0, 2].barh(["Mobile", "Desktop"], [25, 70], label="Android/Linux")

    spec = fig.to_spec()
    assert spec["cells"][0]["mode"] == "grouped"
    assert len(spec["cells"][0]["series"]) == 2
    assert spec["cells"][1]["mode"] == "stacked"
    assert spec["cells"][2]["mode"] == "percent"
    assert spec["cells"][2]["orientation"] == "h"

    # Post-creation mutations: `add_bars`, `set_bar` (by index & by category name!), `set_data`
    b = fx.Bar(["A", "B"], [10.0, 20.0], color="#38bdf8")
    b.add_bars("C", 30.0, color="#f97316")
    b.set_bar("B", 99.0, color="#22c55e")
    b.set_bar(0, 15.0)
    cell_after = b.to_spec()["cells"][0]
    assert cell_after["categories"] == ["A", "B", "C"]
    assert cell_after["series"][0]["values"] == [15.0, 99.0, 30.0]
    assert cell_after["series"][0]["colors"][1] == "#22c55e"
    assert cell_after["series"][0]["colors"][2] == "#f97316"

    b.set_data(["X", "Y"], [7.0, 8.0])
    assert b.to_spec()["cells"][0]["categories"] == ["X", "Y"]


def test_bar_with_custom_icons_thresholds_terminal_and_exports(tmp_path, capsys):
    logo_a = fx.Icon(AI_LOGO_SVG, force_color=False, badge="#ffffff", symbol="🤖")
    logo_b = fx.Icon(AI_LOGO_SVG, force_color="#22c55e", symbol="⚡")

    fig = fx.Figure(rows=1, cols=2, title="Benchmark IA — Bar & Barh + Icons + Thresholds", size=(960, 430))

    # Left: Vertical benchmark bars with custom SVG logos on top of each bar + target threshold!
    fig[0, 0].bar(
        ["Gemini", "Claude", "GPT", "Mistral"],
        [92.6, 89.4, 88.1, 84.5],
        color=["#38bdf8", "#f97316", "#22c55e", "#a855f7"],
        icon=[logo_a, logo_b, logo_a, logo_b],
        show_values=True,
        unit="%",
        precision=1,
        bar_radius=7,
        card_title="Vertical + Logos au sommet",
        ylabel="Score MMLU (%)",
    ).threshold(y=90.0, label="SOTA (90%)", color="#ef4444", linestyle="dashed")

    # Right: Horizontal bars with vertical threshold & icons at the bar tips!
    fig[0, 1].barh(
        ["Gemini", "Claude", "GPT", "Mistral"],
        [165, 118, 104, 142],
        color=[165, 118, 104, 142],
        cmap="plasma",
        icon=logo_a,
        show_values=True,
        unit=" tok/s",
        card_title="Horizontal (barh) + Seuil vertical",
        xlabel="Débit (tok/s)",
    ).threshold(x="> 140", label="Ultra-rapide", color="#22c55e")

    spec = fig.to_spec()
    assert logo_a.id in spec["icons"]
    assert logo_b.id in spec["icons"]

    print(fig)
    term_out = capsys.readouterr().out
    assert "Benchmark IA" in term_out
    assert "Gemini" in term_out

    png_p = fig.save(tmp_path / "bar_bench.png", scale=1.0)
    svg_p = fig.save(tmp_path / "bar_bench.svg")
    html_p = fig.save(tmp_path / "bar_bench.html")
    term_svg_p = fig.save(tmp_path / "bar_bench.term.svg")

    with Image.open(png_p) as im:
        assert im.size == (960, 430)

    svg_xml = svg_p.read_text(encoding="utf-8")
    ET.fromstring(svg_xml)
    assert "92.6%" in svg_xml
    assert "SOTA (90%)" in svg_xml
    assert "Ultra-rapide" in svg_xml
    assert "Gemini" in html_p.read_text(encoding="utf-8")
    ET.fromstring(term_svg_p.read_text(encoding="utf-8"))


def test_bar_dynamic_callable_and_generator_gif(tmp_path):
    gen = ([10.0 + i * 5.0, 40.0 - i * 3.0, 25.0 + i * 2.0] for i in itertools.count())
    b_gen = fx.Bar(gen, label="Live Cores", size=(420, 260))
    assert b_gen.is_dynamic is True
    upd = b_gen.evaluate_tick_update(0.2, step_index=2)
    assert upd["series_data"][0]["values"] == [20.0, 34.0, 29.0]

    b_fn = fx.Bar(
        lambda t: (["C0", "C1", "C2", "C3"], [30 + 20 * ((k + int(t * 10)) % 3) for k in range(4)]),
        show_values=True,
        size=(420, 260),
    )
    gif_p = b_fn.save(tmp_path / "bar_live.gif", duration=0.4, fps=8, scale=1.0)
    with Image.open(gif_p) as gim:
        assert getattr(gim, "is_animated", False) is True


def test_bar_sort_static_and_dynamic_bar_chart_race(tmp_path):
    ic_a = fx.Icon(AI_LOGO_SVG, force_color="#ef4444")
    ic_b = fx.Icon(AI_LOGO_SVG, force_color="#22c55e")
    ic_c = fx.Icon(AI_LOGO_SVG, force_color="#38bdf8")

    # 1. Static sort="desc" reorders categories, values, colors & icons together
    b_desc = fx.barh(
        ["Alpha", "Beta", "Gamma"],
        [42.0, 95.0, 68.0],
        color=["#ef4444", "#22c55e", "#38bdf8"],
        icon=[ic_a, ic_b, ic_c],
        sort="desc",
    )
    c_desc = b_desc.to_spec()["cells"][0]
    assert c_desc["sort"] == "desc"
    assert c_desc["categories"] == ["Beta", "Gamma", "Alpha"]
    assert c_desc["series"][0]["values"] == [95.0, 68.0, 42.0]
    assert c_desc["series"][0]["colors"] == ["#22c55e", "#38bdf8", "#ef4444"]
    assert c_desc["series"][0]["icons"] == [ic_b.id, ic_c.id, ic_a.id]

    # 2. Static sort="asc"
    b_asc = fx.Bar({"C": 30, "A": 10, "B": 20}, sort="asc")
    c_asc = b_asc.to_spec()["cells"][0]
    assert c_asc["categories"] == ["A", "B", "C"]
    assert c_asc["series"][0]["values"] == [10.0, 20.0, 30.0]

    # 3. Dynamic Bar Chart Race: at t=0 A=80 > B=40; at t=1 B=100 > A=60 -> rank swaps!
    race = fx.barh(
        lambda t: (["Runner A", "Runner B"], [80.0 - 20.0 * t, 40.0 + 60.0 * t]),
        color=["#38bdf8", "#f97316"],
        sort="desc",
        show_values=True,
        size=(480, 260),
        fps=4,
    )
    u0 = race.evaluate_tick_update(0.0)
    u1 = race.evaluate_tick_update(1.0)
    assert u0["categories"] == ["Runner A", "Runner B"]
    assert u0["series_data"][0]["colors"] == ["#38bdf8", "#f97316"]
    assert u1["categories"] == ["Runner B", "Runner A"]
    assert u1["series_data"][0]["values"] == [100.0, 60.0]
    assert u1["series_data"][0]["colors"] == ["#f97316", "#38bdf8"]

    baked = race.to_spec(bake_duration=1.2)["cells"][0]
    frs = baked["series"][0]["frames"]
    assert frs[0]["categories"] == ["Runner A", "Runner B"]
    assert frs[-1]["categories"] == ["Runner B", "Runner A"]


def test_bar_floating_base_waterfall_track_and_gradient_exports(tmp_path):
    from fluxio.charts.bar import compute_placed_bars

    fig = fx.Figure(rows=1, cols=2, title="Waterfall, Floating Base, Track & Gradient", size=(960, 420))

    # Left: Financial Waterfall (`None` auto-computes cumulative total from 0!)
    fig[0, 0].bar(
        {"Initial": 100, "Cloud": 45, "Services": 25, "Infra": -32, "R&D": -18, "Total Net": None},
        mode="waterfall",
        show_values=True,
        unit=" k€",
        gradient=True,
        card_title="Cascade Financière (Waterfall)",
    )

    # Right: Floating range bars (`base=...`) + `track=100` + `gradient=True`
    fig[0, 1].barh(
        ["Jan", "Avr", "Juil", "Oct"],
        [8, 12, 14, 10],
        base=[2, 8, 17, 9],
        color=["#38bdf8", "#22c55e", "#f97316", "#a855f7"],
        track=35,
        gradient=True,
        show_values=True,
        unit=" °C",
        card_title="Amplitudes Thermiques (base + track + gradient)",
    )

    spec = fig.to_spec()
    wf_cell = spec["cells"][0]
    fl_cell = spec["cells"][1]
    assert wf_cell["mode"] == "waterfall"
    assert wf_cell["gradient"] is True
    assert wf_cell["series"][0]["totals"] == [False, False, False, False, False, True]

    wf_placed = compute_placed_bars(wf_cell, wf_cell["resolved_style"], False)
    assert (wf_placed[0].val_v0, wf_placed[0].val_v1) == (0.0, 100.0)
    assert (wf_placed[1].val_v0, wf_placed[1].val_v1) == (100.0, 145.0)
    assert (wf_placed[3].val_v0, wf_placed[3].val_v1) == (170.0, 138.0)
    # Summary bar ("Total Net": None) starts at 0 and lands on 120.0!
    assert (wf_placed[5].val_v0, wf_placed[5].val_v1) == (0.0, 120.0)

    fl_placed = compute_placed_bars(fl_cell, fl_cell["resolved_style"], False)
    assert (fl_placed[2].val_v0, fl_placed[2].val_v1) == (17.0, 31.0)
    assert fl_cell["track"] == 35.0

    # Verify all renderers: PNG, SVG (linearGradient + waterfall bridges + track), HTML, TUI
    png_p = fig.save(tmp_path / "bar_advanced.png", scale=1.0)
    svg_p = fig.save(tmp_path / "bar_advanced.svg")
    html_p = fig.save(tmp_path / "bar_advanced.html")
    txt = fig.to_text(ansi=False, width=84)

    with Image.open(png_p) as im:
        assert im.size == (960, 420)

    svg_xml = svg_p.read_text(encoding="utf-8")
    ET.fromstring(svg_xml)
    assert "linearGradient" in svg_xml
    assert "+45 k€" in svg_xml
    assert "120 k€" in svg_xml
    assert "waterfall" in html_p.read_text(encoding="utf-8")
    assert "░" in txt  # Track rail rendered in terminal horizontal barh!
