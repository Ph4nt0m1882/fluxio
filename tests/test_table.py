"""TDD tests for `fx.Table` (`Scene` family), editable rows, and reactive `Table <-> Plot/Scatter/Bar` linking."""

from __future__ import annotations

import math
from pathlib import Path

import pytest

import fluxio as fx
from fluxio.charts.families import Scene
from fluxio.charts.base import Visual
from fluxio.charts.table import Table, TableColumnRef, fit_table_curve


def test_table_hierarchy_and_input_formats() -> None:
    assert issubclass(Table, Scene)
    assert issubclass(Table, Visual)

    # 1. List of lists + explicit columns
    t1 = fx.table(
        columns=["x", "y"],
        data=[[0, 1], [2, 3], [4, 2]],
        editable=True,
        add_rows=True,
        label="Control Points",
    )
    spec1 = t1.to_spec()["cells"][0]
    assert spec1["kind"] == "table"
    assert spec1["columns"] == ["x", "y"]
    assert spec1["rows"] == [[0, 1], [2, 3], [4, 2]]
    assert spec1["editable"] is True
    assert spec1["add_rows"] is True

    # 2. Dict of columns
    t2 = fx.Table({"Model": ["Llama", "Gemma"], "Score": [84.2, 88.9]})
    spec2 = t2.to_spec()["cells"][0]
    assert spec2["columns"] == ["Model", "Score"]
    assert spec2["rows"] == [["Llama", 84.2], ["Gemma", 88.9]]

    # 3. List of dicts
    t3 = fx.Table([{"a": 1, "b": 10}, {"a": 2, "b": 20}])
    spec3 = t3.to_spec()["cells"][0]
    assert spec3["columns"] == ["a", "b"]
    assert spec3["rows"] == [[1, 10], [2, 20]]


def test_table_column_ref_and_linking() -> None:
    fig = fx.Figure(1, 2, title="Table <-> Plot")
    tbl = fig[0, 0].table(
        columns=["x", "y"],
        data=[[0, 1], [1, 2], [2, 5]],
        editable=True,
        add_rows=True,
        label="Points",
    )
    x_ref = tbl["x"]
    y_ref = tbl["y"]
    assert isinstance(x_ref, TableColumnRef)
    assert isinstance(y_ref, TableColumnRef)
    assert x_ref.values() == [0, 1, 2]
    assert y_ref.values() == [1, 2, 5]

    with pytest.raises(KeyError):
        _ = tbl["nonexistent"]

    fig[0, 1].scatter(x_ref, y_ref, label="Samples")

    spec = fig.to_spec()
    tbl_cell = spec["cells"][0]
    sc_cell = spec["cells"][1]
    assert tbl_cell["kind"] == "table"
    assert sc_cell["kind"] == "scatter"
    assert sc_cell["series"][0]["source_table_id"] == tbl_cell["id"]
    assert sc_cell["series"][0]["source_x_col"] == "x"
    assert sc_cell["series"][0]["source_y_col"] == "y"

    # Dedicated linked figure for Plot + Scatter + Bar
    fig2 = fx.Figure(1, 3)
    t = fig2[0, 0].table({"x": [0, 1, 2], "y": [1, 2, 5], "cat": ["A", "B", "C"]}, editable=True)
    fig2[0, 1].plot(t["x"], t["y"], fit="auto", show_equation=True, label="Fit")
    fig2[0, 2].bar(t["cat"], t["y"], label="Bars")

    s2 = fig2.to_spec()
    t_id = s2["cells"][0]["id"]
    p_cell = s2["cells"][1]
    b_cell = s2["cells"][2]

    assert p_cell["kind"] == "plot"
    sr0 = p_cell["series"][0]
    assert sr0["source_table_id"] == t_id
    assert sr0["source_x_col"] == "x"
    assert sr0["source_y_col"] == "y"
    assert sr0["table_fit"] == "auto"
    assert sr0["show_equation"] is True
    assert len(sr0["x"]) >= 40  # smoothly sampled parabola

    assert b_cell["kind"] == "bar"
    assert b_cell["source_table_id"] == t_id
    assert b_cell["source_x_col"] == "cat"
    assert b_cell["source_y_col"] == "y"


def test_fit_table_curve_exact_degrees() -> None:
    # 1 point -> constant y = 5
    xs1, ys1, eq1 = fit_table_curve([2.0], [5.0], mode="auto", n_samples=11)
    assert len(xs1) == 11
    assert all(abs(y - 5.0) < 1e-6 for y in ys1)
    assert "5" in eq1

    # 2 points -> straight line y = 2x + 1
    xs2, ys2, eq2 = fit_table_curve([0.0, 2.0], [1.0, 5.0], mode="auto", n_samples=21)
    for x, y in zip(xs2, ys2):
        assert abs(y - (2.0 * x + 1.0)) < 1e-5
    assert "x" in eq2

    # 3 points -> parabola y = x^2 + 1
    xs3, ys3, eq3 = fit_table_curve([0.0, 1.0, 2.0], [1.0, 2.0, 5.0], mode="auto", n_samples=21)
    for x, y in zip(xs3, ys3):
        assert abs(y - (x * x + 1.0)) < 1e-4
    assert "x²" in eq3

    # 4 points -> cubic y = x^3
    xs4, ys4, eq4 = fit_table_curve([0.0, 1.0, 2.0, 3.0], [0.0, 1.0, 8.0, 27.0], mode="auto", n_samples=31)
    for x, y in zip(xs4, ys4):
        assert abs(y - (x**3)) < 1e-3
    assert "x³" in eq4

    # 5 points -> auto uses natural cubic spline passing through every knot
    pts_x = [0.0, 1.0, 2.0, 3.0, 4.0]
    pts_y = [0.0, 2.0, 1.0, 3.0, 2.5]
    xs5, ys5, eq5 = fit_table_curve(pts_x, pts_y, mode="auto", n_samples=41)
    assert len(xs5) == 41
    assert "spline" in eq5.lower()
    for kx, ky in zip(pts_x, pts_y):
        idx = min(range(len(xs5)), key=lambda i: abs(xs5[i] - kx))
        assert abs(ys5[idx] - ky) < 0.08

    # OLS linear regression
    xs_ols, ys_ols, eq_ols = fit_table_curve([0.0, 1.0, 2.0], [1.0, 3.0, 5.0], mode="ols", n_samples=11)
    assert math.isclose(ys_ols[0], 1.0, abs_tol=1e-5)
    assert math.isclose(ys_ols[-1], 5.0, abs_tol=1e-5)
    assert "x" in eq_ols


def test_table_exports_and_tui(tmp_path: Path) -> None:
    fig = fx.Figure(1, 2, title="Table Exports", size=(960, 460))
    tbl = fig[0, 0].table(
        columns=["Service", "Latency", "Status"],
        data=[
            ["API", 12.4, "OK"],
            ["Worker", 45.2, "WARN"],
            ["DB", 8.1, "OK"],
        ],
        icons=[fx.Icon.lucide("server"), fx.Icon.lucide("cpu"), fx.Icon.lucide("database")],
        editable=True,
        add_rows=True,
        label="Cluster Nodes",
    )
    fig[0, 1].plot(tbl["Latency"], fit="auto", label="Latency")

    png = tmp_path / "table.png"
    svg = tmp_path / "table.svg"
    html_file = tmp_path / "table.html"
    fig.save(png)
    fig.save(svg)
    fig.save(html_file)

    assert png.exists() and png.stat().st_size > 2000
    assert svg.exists() and "Cluster Nodes" in svg.read_text(encoding="utf-8")
    assert html_file.exists() and "table" in html_file.read_text(encoding="utf-8")

    ansi = fig.to_text(width=100)
    assert "Cluster Nodes" in ansi
    assert "Service" in ansi
    assert "API" in ansi


def test_table_csv_and_add_columns(tmp_path: Path) -> None:
    csv_file = tmp_path / "metrics.csv"
    csv_file.write_text("Name,Score,Active\nAlpha,91.5,true\nBeta,84,false\n", encoding="utf-8")

    t_path = fx.Table(csv_file, editable=True, add_rows=True, add_columns=True, import_csv=True)
    spec = t_path.to_spec()["cells"][0]
    assert spec["columns"] == ["Name", "Score", "Active"]
    assert spec["rows"] == [["Alpha", 91.5, True], ["Beta", 84, False]]
    assert spec["add_columns"] is True
    assert spec["import_csv"] is True

    t_from = fx.Table.from_csv(csv_file)
    assert t_from.columns == ["Name", "Score", "Active"]
    assert t_from.rows[0] == ["Alpha", 91.5, True]

    # Semicolon-delimited inline CSV string
    t_semi = fx.table("x;y\n0;1\n2;5\n")
    assert t_semi.columns == ["x", "y"]
    assert t_semi.rows == [[0, 1], [2, 5]]
