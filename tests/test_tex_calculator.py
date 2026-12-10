from __future__ import annotations

from pathlib import Path

import fluxio as fx
from fluxio.charts.families import Scene


def test_tex_calculator_hierarchy_tuples_and_3_states() -> None:
    calc = fx.TexCalculator(
        [
            (r"f(x) = ", True, "5x + 2"),
            (r"f(0) = ", False),
            (r"f(5) = ", False),
            (r"5 + 2 = ", True),
        ],
        add=True,
        label="Interactive Calculator",
    )
    assert isinstance(calc, Scene)
    assert calc.kind == "tex_calculator"
    assert calc.add is True
    assert calc.default == [r"f(x) = ", r"f(0) = ", r"f(5) = ", r"5 + 2 = "]
    assert calc.edited == ["5x + 2", "", "", ""]
    assert calc.calculated[1] == 2.0
    assert calc.calculated[2] == 27.0
    assert calc.calculated[3] == 7.0

    spec = calc.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "tex_calculator"
    assert cell["add"] is True
    assert len(cell["lines"]) == 4
    assert cell["lines"][0]["default"] == "f(x) = "
    assert cell["lines"][0]["edited"] == "5x + 2"
    assert cell["lines"][0]["editable"] is True
    assert cell["lines"][1]["editable"] is False
    assert cell["lines"][1]["calculated"] == "2"
    assert cell["lines"][2]["calculated"] == "27"
    assert cell["lines"][3]["calculated"] == "7"


def test_tex_calculator_plot_linking_and_exports(tmp_path: Path) -> None:
    fig = fx.Figure(rows=1, cols=2, title="Live Calculator + Plot")
    calc = fig[0, 0].tex_calculator(
        [
            (r"f(x) = ", True, "0.5x^2 - 2"),
            (r"f(0) = ", False),
            (r"f(4) = ", False),
        ],
        add=True,
        label="Edit f(x) Live",
    )
    fig[0, 1].plot(calc, xlim=(-5.0, 5.0), card_title="Live Curve")

    spec = fig.to_spec()
    c_calc, c_plot = spec["cells"]
    assert c_calc["kind"] == "tex_calculator"
    assert c_calc["lines"][1]["calculated"] == "-2"
    assert c_calc["lines"][2]["calculated"] == "6"

    assert len(c_plot["series"]) == 1
    sr = c_plot["series"][0]
    assert sr["source_tex_id"] == calc.id
    assert sr["source_fn_name"] == "f"
    assert sr["tex_expr"] == "0.5x^2 - 2"

    # Verify all static exports (PNG, SVG, HTML, Terminal)
    png_p = tmp_path / "calc.png"
    svg_p = tmp_path / "calc.svg"
    html_p = tmp_path / "calc.html"
    fig.save(png_p)
    fig.save(svg_p)
    fig.save(html_p)
    assert png_p.exists() and png_p.stat().st_size > 2000
    assert "<svg" in svg_p.read_text(encoding="utf-8")
    assert "Edit f(x) Live" in html_p.read_text(encoding="utf-8")
    tui = fig.to_text(width=80)
    assert "Edit f(x) Live" in tui and "6" in tui
