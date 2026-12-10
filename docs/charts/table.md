# Table — `fx.Table` / `fig.table()`

![Table preview](../assets/charts/table.png)

`Table` (`Scene` family) renders a modern, sortable, and optionally **editable** data table that can stream its columns live into `Plot`, `Scatter`, and `Bar` charts via declarative `tbl["col"]` references — with zero callbacks and 60 FPS client-side curve fitting.

## Quick Start: Live Editable `Table ↔ Plot`

```python
import fluxio as fx

fig = fx.Figure(1, 2, title="Interactive Table -> Curve Fitting", size=(960, 440))
tbl = fig[0, 0].table(
    columns=["x", "y"],
    data=[[0, 1], [1, 2], [2, 5], [3, 10]],
    editable=True,
    add_rows=True,
    label="Control Points (Click to Edit)",
)
fig[0, 1].plot(
    tbl["x"],
    tbl["y"],
    fit="auto",
    show_equation=True,
    label="Fitted Curve",
    xlabel="x",
    ylabel="y",
)
fig.show()
```

### Adaptive Curve Fitting (`fit=`)
- **`fit="auto"`**: automatically adapts to the number of points in the table:
  - **1 point** → horizontal constant $y = y_0$
  - **2 points** → exact straight line $y = ax + b$
  - **3 points** → exact parabola $y = ax^2 + bx + c$
  - **4 points** → exact cubic $y = ax^3 + bx^2 + cx + d$
  - **5+ points** → natural cubic spline ($C^2$ smooth, no Runge oscillation)
- **`fit="poly"`**: exact Lagrange polynomial of degree $n - 1$
- **`fit="spline"`**: natural cubic spline
- **`fit="ols"`**: ordinary least-squares linear regression
- **`fit="linear"`**: piecewise linear segments

## Key Parameters

| Parameter | Type | Default | Description |
| --- | --- | --- | --- |
| `data` | `list \| dict \| DataFrame \| Callable` | `None` | List of rows, list of dicts, dict of columns, DataFrame, or dynamic `f(t)` source. |
| `columns` | `Sequence[str] \| None` | `None` | Explicit column header names. |
| `row_labels` | `Sequence[str] \| None` | `None` | Optional leading row-header labels. |
| `editable` | `bool` | `False` | Enable click-to-edit inline cell input (`Enter`, `Tab`, `Esc`). |
| `add_rows` | `bool` | `False` | Show `+ Add row` button and per-row `×` delete controls. |
| `add_columns` | `bool` | `False` | Show `+ Add col` button to append columns interactively. |
| `import_csv` | `bool` | `False` | Show `Import CSV` button to load a local `.csv`/`.tsv` file directly in the viewer. |
| `sortable` | `bool` | `True` | Click any column header to sort ascending / descending. |
| `striped` | `bool` | `True` | Alternate subtle row striping. |
| `icons` | `Sequence[Icon \| None] \| None` | `None` | Optional per-row `fx.Icon` badges in the first column. |
| `align` | `"auto" \| "left" \| "center" \| "right"` | `"auto"` | Column alignment (`"auto"` right-aligns numbers in monospace). |
| `precision` | `int` | `2` | Decimal precision for numeric formatting. |
