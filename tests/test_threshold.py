import math
import xml.etree.ElementTree as ET
from PIL import Image
import pytest
import fluxio as fx


def test_threshold_analytic_horizontal_vertical_band_and_reusability():
    crit = fx.Threshold(y="> 80", label="Critique", color="#ef4444", linestyle="dashed")
    nominal = fx.Threshold(y=(30, 60), label="Nominal", color="#22c55e", fill_alpha=0.15)
    vline = fx.Threshold(x=3.5, label="T0", color="#38bdf8", linestyle="dotted", in_legend=True)

    p = fx.Plot([0, 1, 2, 3, 4, 5], [25, 42, 55, 78, 64, 48], label="Temp (°C)")
    p.threshold(crit).threshold(nominal).threshold(vline)

    # Reuse the exact same `crit` Threshold object on a Scatter chart!
    sc = fx.Scatter([0.5, 2.0, 4.5], [35, 85, 50], label="Pics")
    sc.threshold(crit)

    p_cell = p.to_spec()["cells"][0]
    sc_cell = sc.to_spec()["cells"][0]
    assert len(p_cell["thresholds"]) == 3
    assert len(sc_cell["thresholds"]) == 1

    # `crit` (`y="> 80"`) has 1 filled half-plane polygon above 80 and 1 horizontal boundary line at y=80
    t0 = p_cell["thresholds"][0]
    assert t0["label"] == "Critique"
    assert t0["color"] == "#ef4444"
    assert t0["linestyle"] == "dashed"
    assert len(t0["fill_polygons"]) == 1
    assert len(t0["contour_lines"]) == 1
    assert t0["contour_lines"][0][0][1] == pytest.approx(80.0)
    assert t0["contour_lines"][0][1][1] == pytest.approx(80.0)

    # `nominal` (`y=(30, 60)`) has 1 band polygon and 2 boundary lines (at 30 and 60)
    t1 = p_cell["thresholds"][1]
    assert len(t1["fill_polygons"]) == 1
    assert len(t1["contour_lines"]) == 2

    # `vline` (`x=3.5`) is a pure vertical line (no fill) with `in_legend=True`
    t2 = p_cell["thresholds"][2]
    assert len(t2["fill_polygons"]) == 0
    assert len(t2["contour_lines"]) == 1
    assert t2["contour_lines"][0][0][0] == pytest.approx(3.5)
    assert t2["in_legend"] is True


def test_threshold_radial_point_zone_and_smooth_organic_polygon():
    sc = fx.Scatter([1, 2, 3, 4, 5, 6], [1, 3, 4, 2, 5, 4], xlim=(0, 7), ylim=(0, 6))

    # 1. Distance zone around (3, 3.5) with radius 1.2
    sc.threshold(center=(3.0, 3.5), radius=1.2, label="Rayon sûr", color="#22c55e")

    # 2. Sharp polygon vs smooth Catmull-Rom organic blob (`smooth=True`)
    pts = [(4.2, 1.0), (6.2, 1.3), (6.4, 3.2), (4.5, 2.9)]
    sc.threshold(polygon=pts, smooth=False, color="#38bdf8", label="Zone A")
    sc.threshold(polygon=pts, smooth=True, color="#a855f7", label="Blob organique")

    ths = sc.to_spec()["cells"][0]["thresholds"]
    assert len(ths) == 3
    # Radial zone has closed curve vertices
    assert len(ths[0]["fill_polygons"][0]) >= 32
    # Smooth spline has many more interpolated points than the 4 raw polygon corners
    assert len(ths[1]["fill_polygons"][0]) == 4
    assert len(ths[2]["fill_polygons"][0]) >= 32


def test_threshold_declarative_where_string_callable_and_ast_safety():
    sc = fx.Scatter(
        [1, 2, 3, 4, 5, 6],
        [10, 25, 40, 35, 55, 70],
        xlim=(0, 7),
        ylim=(0, 80),
    )

    # 1. String rule with math & boolean `and`
    sc.threshold(
        "y > 10 * x + 5 and x > 1.5",
        label="Règle déclarative",
        color="#f97316",
        fill_alpha=0.18,
    )
    # 2. Callable rule (hyperbolic amorphous zone `x * y > 180`)
    sc.threshold(
        lambda x, y: x * y > 180.0,
        label="x·y > 180",
        color="#ef4444",
        linestyle="solid",
    )

    ths = sc.to_spec()["cells"][0]["thresholds"]
    assert len(ths) == 2
    assert len(ths[0]["fill_polygons"]) > 0
    assert len(ths[0]["contour_lines"]) > 0
    assert len(ths[1]["fill_polygons"]) > 0
    assert len(ths[1]["contour_lines"]) > 0

    # Unsafe AST expressions must be rejected immediately
    with pytest.raises(ValueError):
        fx.Threshold(where="__import__('os').system('echo bad')")


def test_threshold_all_exports_and_subplot_slot_chaining(tmp_path, capsys):
    fig = fx.Figure(rows=1, cols=2, title="Seuils & Zones Déclaratives", size=(920, 420))

    fig[0, 0].plot(
        [0, 1, 2, 3, 4, 5, 6],
        [30, 45, 82, 91, 68, 52, 40],
        label="Charge (%)",
        card_title="Seuils Horizontaux & Bande",
        ylim=(0, 100),
    ).threshold(
        y="> 80", label="Surchauffe", color="#ef4444"
    ).threshold(
        y=(35, 65), label="Nominal", color="#22c55e", linestyle="dotted"
    )

    fig[0, 1].scatter(
        [1, 2, 3, 4, 5, 6],
        [1.5, 3.2, 4.8, 2.5, 5.1, 3.9],
        s=11,
        label="Capteurs",
        card_title="Zones Radiale, Organique & Déclarative",
        xlim=(0, 7),
        ylim=(0, 6.5),
    ).threshold(
        center=(2.2, 3.0), radius=1.1, label="Cible", color="#38bdf8"
    ).threshold(
        "y > 0.65 * x + 1.8", label="y > 0.65x + 1.8", color="#f97316"
    )

    print(fig)
    out_term = capsys.readouterr().out
    assert "Seuils & Zones" in out_term

    png_p = fig.save(tmp_path / "thresholds.png", scale=1.0)
    svg_p = fig.save(tmp_path / "thresholds.svg")
    html_p = fig.save(tmp_path / "thresholds.html")

    with Image.open(png_p) as im:
        assert im.size == (920, 420)

    svg_txt = svg_p.read_text(encoding="utf-8")
    ET.fromstring(svg_txt)
    assert "Surchauffe" in svg_txt
    assert "y &gt; 0.65x + 1.8" in svg_txt
    assert "Surchauffe" in html_p.read_text(encoding="utf-8")
