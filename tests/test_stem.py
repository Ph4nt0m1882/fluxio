import itertools
import xml.etree.ElementTree as ET
from PIL import Image
import pytest
import fluxio as fx


STAR_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">
  <polygon points="12,2 15,9 22,9.5 16.5,14.5 18.2,22 12,17.8 5.8,22 7.5,14.5 2,9.5 9,9" fill="#f59e0b"/>
</svg>"""


def test_stem_three_level_hierarchy_numeric_categorical_and_orientations():
    assert issubclass(fx.Stem, fx.Axis2D)
    assert issubclass(fx.Axis2D, fx.Visual)
    ancestors = [c for c in fx.Stem.__mro__ if c is not object]
    assert ancestors == [fx.Stem, fx.Axis2D, fx.Visual]

    # 1. Single-arg numeric sequence -> auto x = [0, 1, 2, ...]
    st_num = fx.Stem([0.4, -0.25, 0.7, -0.1], baseline=0.0, linestyle="dashed", label="Impulses")
    c_num = st_num.to_spec()["cells"][0]
    assert c_num["kind"] == "stem"
    assert c_num["orientation"] == "v"
    assert c_num["baseline"] == pytest.approx(0.0)
    assert c_num["categories"] is None
    assert c_num["series"][0]["x"] == [0.0, 1.0, 2.0, 3.0]
    assert c_num["series"][0]["y"] == pytest.approx([0.4, -0.25, 0.7, -0.1])
    assert c_num["series"][0]["linestyle"] == "dashed"

    # 2. Categorical dict + horizontal lollipop + signed colors + sort="desc"
    st_shap = fx.Stem(
        {"dropout": -0.31, "lr": 0.48, "batch_size": -0.12, "depth": 0.29},
        orientation="h",
        color=("#22c55e", "#ef4444"),
        sort="desc",
        marker="diamond",
    )
    c_shap = st_shap.to_spec()["cells"][0]
    assert c_shap["orientation"] == "h"
    assert c_shap["sort"] == "desc"
    assert c_shap["categories"] == ["lr", "depth", "batch_size", "dropout"]
    assert c_shap["series"][0]["y"] == pytest.approx([0.48, 0.29, -0.12, -0.31])
    assert c_shap["series"][0]["colors"] == ["#22c55e", "#22c55e", "#ef4444", "#ef4444"]
    assert c_shap["series"][0]["markers"] == ["diamond"] * 4


def test_stem_superposition_mutations_icons_thresholds_and_exports(tmp_path, capsys):
    star_ic = fx.Icon(STAR_SVG, force_color=False, badge="#ffffff", symbol="★")

    fig = fx.Figure(rows=1, cols=2, title="Stem — Discrete Signals & Signed SHAP Lollipops", size=(960, 420))

    # Left: Vertical discrete signal with custom baseline, superposed series, 6 shapes + fx.Icon
    s0 = fig[0, 0].stem(
        [0, 1, 2, 3, 4, 5],
        [1.2, -0.6, 1.8, 0.3, -0.9, 2.1],
        baseline=0.0,
        color="signed",
        marker=["circle", "square", "diamond", "triangle", "plus", star_ic],
        s=[7, 7, 8, 8, 7, 11],
        label="Channel A",
        card_title="Impulse Response & Custom Icon",
        xlabel="Sample n",
        ylabel="Amplitude",
    )
    s1 = fig[0, 0].stem(
        [0.5, 2.5, 4.5],
        [0.8, 1.1, -0.4],
        linestyle="dotted",
        color="#38bdf8",
        marker="cross",
        label="Echo",
    )
    assert s0 is s1
    s0.threshold(y=1.5, label="Clip", color="#f97316")

    # Right: Horizontal SHAP feature importance lollipop
    fig[0, 1].stem(
        {"token_len": 0.44, "temp": -0.29, "top_p": 0.18, "penalty": -0.37},
        orientation="h",
        color=("#22c55e", "#ef4444"),
        sort="desc",
        show_values=True,
        precision=2,
        card_title="SHAP Feature Attribution (orientation='h')",
        xlabel="SHAP value",
    )

    spec = fig.to_spec()
    assert star_ic.id in spec["icons"]
    assert len(spec["cells"][0]["series"]) == 2

    # Post-creation mutations (`add_stems`, `set_stem`, `set_data`)
    m_st = fx.Stem([1.0, 2.0], [10.0, -5.0], color="signed")
    m_st.add_stems(3.0, 15.0, marker="triangle")
    m_st.set_stem(1, y=8.0)
    mc = m_st.to_spec()["cells"][0]
    assert mc["series"][0]["x"] == [1.0, 2.0, 3.0]
    assert mc["series"][0]["y"] == [10.0, 8.0, 15.0]
    assert mc["series"][0]["colors"][1] == "#22c55e"  # Updated from -5 (red) to +8 (green)!
    m_st.set_data([0.0, 1.0], [-2.0, 4.0])
    assert m_st.to_spec()["cells"][0]["series"][0]["y"] == [-2.0, 4.0]

    # Terminal print & headless exports
    print(fig)
    out = capsys.readouterr().out
    assert "Impulse Response" in out
    assert "token_len" in out

    png_p = fig.save(tmp_path / "stem_demo.png", scale=1.0)
    svg_p = fig.save(tmp_path / "stem_demo.svg")
    html_p = fig.save(tmp_path / "stem_demo.html")
    term_svg_p = fig.save(tmp_path / "stem_demo.term.svg")

    with Image.open(png_p) as im:
        assert im.size == (960, 420)

    svg_xml = svg_p.read_text(encoding="utf-8")
    ET.fromstring(svg_xml)
    assert "Clip" in svg_xml
    assert "0.44" in svg_xml
    assert "token_len" in html_p.read_text(encoding="utf-8")
    ET.fromstring(term_svg_p.read_text(encoding="utf-8"))


def test_stem_dynamic_callable_and_rolling_generator_gif(tmp_path):
    # 1. Rolling scalar generator (impulse train)
    gen = ((-1.0 if i % 2 else 1.0) * (0.2 + 0.1 * i) for i in itertools.count())
    st_gen = fx.Stem(gen, color="signed", max_points=6, size=(420, 260))
    assert st_gen.is_dynamic is True
    u = st_gen.evaluate_tick_update(0.3, step_index=3)
    assert len(u["series_data"][0]["y"]) == 4

    # 2. Full-frame callable f(t) -> GIF export
    st_fn = fx.Stem(
        lambda t: ([0, 1, 2, 3, 4], [(-1) ** k * (0.5 + 0.3 * k + 0.8 * t) for k in range(5)]),
        color=("#38bdf8", "#f97316"),
        size=(440, 260),
    )
    gif_p = st_fn.save(tmp_path / "stem_live.gif", duration=0.4, fps=8, scale=1.0)
    with Image.open(gif_p) as gim:
        assert getattr(gim, "is_animated", False) is True
