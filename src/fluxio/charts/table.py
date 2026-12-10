"""Fluxio `Table` (`Scene` family) — modern, editable, sortable data table with live `Table <-> Plot/Scatter/Bar` linking."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
import csv
import html
import io
import math
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw

from ..icon import Icon, draw_icon_on_pillow, render_icon_svg_markup
from ..theme import MONOSPACE_STACK
from ._common import DynamicSourceBuffer
from .base import register_chart_renderers
from .braille import _ansi_fg
from .families import Scene

VALID_TABLE_FITS = ("auto", "poly", "spline", "linear", "ols", "none")


def normalize_table_fit(raw: str | bool | None) -> str | None:
    """Normalize `fit=` option for table-linked curves."""
    if raw is None or raw is False:
        return None
    if raw is True:
        return "auto"
    key = str(raw).strip().lower()
    if key in ("", "none", "off", "false"):
        return None
    if key in ("auto", "poly", "spline", "linear", "ols"):
        return key
    raise ValueError(
        f"Invalid fit={raw!r}. Expected one of 'auto', 'poly', 'spline', 'linear', 'ols', or None."
    )


def _fmt_coeff(v: float) -> str:
    if abs(v - round(v)) < 1e-4:
        return str(int(round(v)))
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s == "-0" else s


_SUPERSCRIPTS = str.maketrans("0123456789", "⁰¹²³⁴⁵⁶⁷⁸⁹")


def _format_poly_equation(coeffs: Sequence[float]) -> str:
    """Format polynomial `c[0] + c[1]*x + c[2]*x^2 + ...` into clean Unicode math."""
    terms: list[str] = []
    deg = len(coeffs) - 1
    for p in range(deg, -1, -1):
        c = float(coeffs[p])
        if abs(c) < 1e-6:
            continue
        sign = "-" if c < 0 else "+"
        mag = abs(c)
        if p == 0:
            body = _fmt_coeff(mag)
        elif p == 1:
            body = "x" if abs(mag - 1.0) < 1e-4 else f"{_fmt_coeff(mag)}x"
        else:
            sup = str(p).translate(_SUPERSCRIPTS)
            body = f"x{sup}" if abs(mag - 1.0) < 1e-4 else f"{_fmt_coeff(mag)}x{sup}"
        if not terms:
            terms.append(f"-{body}" if sign == "-" else body)
        else:
            terms.append(f" {sign} {body}")
    if not terms:
        return "y = 0"
    return "y = " + "".join(terms)


def _solve_linear_system(A: list[list[float]], b: list[float]) -> list[float] | None:
    """Gaussian elimination with partial pivoting for small Vandermonde systems."""
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[pivot][col]) < 1e-12:
            return None
        M[col], M[pivot] = M[pivot], M[col]
        piv = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= piv
        for r in range(n):
            if r == col:
                continue
            f = M[r][col]
            if abs(f) < 1e-15:
                continue
            for j in range(col, n + 1):
                M[r][j] -= f * M[col][j]
    return [M[i][n] for i in range(n)]


def _eval_natural_cubic_spline(
    xs: Sequence[float],
    ys: Sequence[float],
    grid: Sequence[float],
) -> list[float]:
    """Natural cubic spline (C^2 smooth, exact interpolation through all knots)."""
    n = len(xs)
    if n < 2:
        return [ys[0] if ys else 0.0 for _ in grid]
    h = [xs[i + 1] - xs[i] for i in range(n - 1)]
    if any(hi <= 1e-12 for hi in h):
        # Fallback to linear if duplicate x exists
        return _eval_piecewise_linear(xs, ys, grid)

    alpha = [0.0] * n
    for i in range(1, n - 1):
        alpha[i] = (3.0 / h[i]) * (ys[i + 1] - ys[i]) - (3.0 / h[i - 1]) * (ys[i] - ys[i - 1])

    l = [1.0] + [0.0] * (n - 1)
    mu = [0.0] * n
    z = [0.0] * n
    for i in range(1, n - 1):
        l[i] = 2.0 * (xs[i + 1] - xs[i - 1]) - h[i - 1] * mu[i - 1]
        if abs(l[i]) < 1e-12:
            return _eval_piecewise_linear(xs, ys, grid)
        mu[i] = h[i] / l[i]
        z[i] = (alpha[i] - h[i - 1] * z[i - 1]) / l[i]
    l[n - 1] = 1.0

    c = [0.0] * n
    b = [0.0] * (n - 1)
    d = [0.0] * (n - 1)
    for j in range(n - 2, -1, -1):
        c[j] = z[j] - mu[j] * c[j + 1]
        b[j] = (ys[j + 1] - ys[j]) / h[j] - h[j] * (c[j + 1] + 2.0 * c[j]) / 3.0
        d[j] = (c[j + 1] - c[j]) / (3.0 * h[j])

    out: list[float] = []
    seg = 0
    for gx in grid:
        if gx <= xs[0]:
            seg = 0
        elif gx >= xs[-1]:
            seg = n - 2
        else:
            while seg + 1 < n - 1 and xs[seg + 1] < gx:
                seg += 1
            while seg > 0 and xs[seg] > gx:
                seg -= 1
        dx = gx - xs[seg]
        out.append(ys[seg] + b[seg] * dx + c[seg] * dx * dx + d[seg] * dx * dx * dx)
    return out


def _eval_piecewise_linear(
    xs: Sequence[float],
    ys: Sequence[float],
    grid: Sequence[float],
) -> list[float]:
    n = len(xs)
    out: list[float] = []
    idx = 0
    for gx in grid:
        if gx <= xs[0]:
            out.append(ys[0])
        elif gx >= xs[-1]:
            out.append(ys[-1])
        else:
            while idx + 1 < n - 1 and xs[idx + 1] < gx:
                idx += 1
            x0, x1 = xs[idx], xs[idx + 1]
            t = (gx - x0) / max(1e-12, x1 - x0)
            out.append(ys[idx] + t * (ys[idx + 1] - ys[idx]))
    return out


def fit_table_curve(
    xs_raw: Sequence[Any],
    ys_raw: Sequence[Any],
    *,
    mode: str = "auto",
    n_samples: int = 160,
    x_range: tuple[float, float] | None = None,
) -> tuple[list[float], list[float], str]:
    """Fit / interpolate a curve from `(x, y)` control points.

    - 1 point  -> constant `y = y0`
    - 2 points -> exact line `y = ax + b`
    - 3 points -> exact parabola `y = ax^2 + bx + c`
    - 4 points -> exact cubic `y = ax^3 + bx^2 + cx + d`
    - 5+ points -> natural cubic spline in `'auto'` / `'spline'`, or exact polynomial in `'poly'`
    """
    pairs_raw: list[tuple[float, float]] = []
    for xv, yv in zip(xs_raw, ys_raw):
        try:
            fx_v = float(xv)
            fy_v = float(yv)
            if math.isfinite(fx_v) and math.isfinite(fy_v):
                pairs_raw.append((fx_v, fy_v))
        except (TypeError, ValueError):
            continue

    if not pairs_raw:
        return [], [], ""

    # Sort by x and merge identical x values by averaging y
    pairs_raw.sort(key=lambda p: p[0])
    xs: list[float] = []
    ys: list[float] = []
    for xv, yv in pairs_raw:
        if xs and abs(xv - xs[-1]) < 1e-9:
            ys[-1] = 0.5 * (ys[-1] + yv)
        else:
            xs.append(xv)
            ys.append(yv)

    n = len(xs)
    eff_mode = normalize_table_fit(mode) or "linear"
    m = max(11, int(n_samples))

    if n == 1:
        x0, y0 = xs[0], ys[0]
        lo, hi = x_range if x_range is not None else (x0 - 2.0, x0 + 2.0)
        grid = [lo + (hi - lo) * i / (m - 1) for i in range(m)]
        return grid, [y0 for _ in grid], f"y = {_fmt_coeff(y0)}"

    lo, hi = x_range if x_range is not None else (xs[0], xs[-1])
    if hi <= lo + 1e-12:
        lo, hi = xs[0] - 1.0, xs[-1] + 1.0
    grid = [lo + (hi - lo) * i / (m - 1) for i in range(m)]

    if eff_mode == "linear":
        return list(xs), list(ys), f"Piecewise linear ({n} pts)"

    if eff_mode == "ols":
        mx = sum(xs) / n
        my = sum(ys) / n
        sxx = sum((x - mx) ** 2 for x in xs)
        sxy = sum((x - mx) * (y - my) for x, y in zip(xs, ys))
        slope = sxy / sxx if sxx > 1e-12 else 0.0
        intercept = my - slope * mx
        y_grid = [slope * gx + intercept for gx in grid]
        return grid, y_grid, _format_poly_equation([intercept, slope])

    if eff_mode == "poly" or (eff_mode == "auto" and n <= 4):
        deg = min(n - 1, 7)
        if n <= 8:
            A = [[x**p for p in range(n)] for x in xs]
            coeffs = _solve_linear_system(A, ys)
            if coeffs is not None:
                y_grid = [
                    sum(coeffs[p] * (gx**p) for p in range(len(coeffs)))
                    for gx in grid
                ]
                return grid, y_grid, _format_poly_equation(coeffs)
        # Fallback to Lagrange evaluation
        y_grid = []
        for gx in grid:
            total = 0.0
            for i in range(n):
                li = 1.0
                for j in range(n):
                    if i != j:
                        li *= (gx - xs[j]) / (xs[i] - xs[j])
                total += ys[i] * li
            y_grid.append(total)
        return grid, y_grid, f"Polynomial deg {deg}"

    # Natural cubic spline (`mode == 'spline'` or `mode == 'auto'` with n >= 5)
    y_grid = _eval_natural_cubic_spline(xs, ys, grid)
    return grid, y_grid, f"Cubic spline ({n} pts)"


class TableColumnRef:
    """Declarative reference to a column of a `Table` (`tbl['x']`) for live linking."""

    def __init__(self, table: Table, column: str, col_index: int) -> None:
        self.table = table
        self.column = column
        self.col_index = col_index

    def values(self) -> list[Any]:
        """Return current values in this column."""
        cols, rows = self.table._current_columns_and_rows()
        idx = self.col_index
        if self.column in cols:
            idx = cols.index(self.column)
        return [r[idx] if idx < len(r) else None for r in rows]

    def __len__(self) -> int:
        return len(self.values())

    def __iter__(self) -> Iterator[Any]:
        return iter(self.values())

    def __repr__(self) -> str:
        return f"TableColumnRef(table={self.table.id!r}, column={self.column!r})"


def _normalize_table_data(
    data: Any,
    columns: Sequence[str] | None = None,
) -> tuple[list[str], list[list[Any]]]:
    """Normalize list-of-lists, list-of-dicts, dict-of-columns, or DataFrame-like into `(columns, rows)`."""
    if data is None:
        cols = [str(c) for c in columns] if columns is not None else ["x", "y"]
        return cols, []

    # Pandas / Polars DataFrame-like
    if hasattr(data, "columns") and hasattr(data, "values") and not isinstance(data, Mapping):
        cols = [str(c) for c in list(data.columns)]
        raw_vals = data.values.tolist() if hasattr(data.values, "tolist") else list(data.values)
        rows = [[_clean_cell_val(v) for v in row] for row in raw_vals]
        if columns is not None:
            cols = [str(c) for c in columns]
        return cols, rows

    # Dict of columns: {"x": [0, 1], "y": [2, 3]}
    if isinstance(data, Mapping):
        cols = [str(c) for c in (columns if columns is not None else list(data.keys()))]
        col_lists = [list(data.get(c, [])) for c in cols]
        n_rows = max((len(cl) for cl in col_lists), default=0)
        rows = [
            [_clean_cell_val(col_lists[j][i]) if i < len(col_lists[j]) else "" for j in range(len(cols))]
            for i in range(n_rows)
        ]
        return cols, rows

    seq = list(data)
    if not seq:
        cols = [str(c) for c in columns] if columns is not None else ["x", "y"]
        return cols, []

    # List of dicts: [{"x": 0, "y": 1}, ...]
    if isinstance(seq[0], Mapping):
        if columns is not None:
            cols = [str(c) for c in columns]
        else:
            seen: list[str] = []
            for row in seq:
                if isinstance(row, Mapping):
                    for k in row.keys():
                        ks = str(k)
                        if ks not in seen:
                            seen.append(ks)
            cols = seen
        rows = [
            [_clean_cell_val(row.get(c, "")) if isinstance(row, Mapping) else "" for c in cols]
            for row in seq
        ]
        return cols, rows

    # List of rows (sequences)
    rows = []
    max_cols = 0
    for r in seq:
        if isinstance(r, (list, tuple)):
            clean_r = [_clean_cell_val(v) for v in r]
        else:
            clean_r = [_clean_cell_val(r)]
        max_cols = max(max_cols, len(clean_r))
        rows.append(clean_r)
    if columns is not None:
        cols = [str(c) for c in columns]
        max_cols = max(max_cols, len(cols))
    else:
        cols = [f"Col {i + 1}" for i in range(max_cols)]
    # Pad short rows
    for r in rows:
        while len(r) < len(cols):
            r.append("")
    return cols, rows


def _clean_cell_val(v: Any) -> Any:
    if v is None:
        return ""
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        if isinstance(v, float) and not math.isfinite(v):
            return ""
        return v
    return str(v)


def _format_cell_display(v: Any, precision: int = 2) -> str:
    if v is None or v == "":
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int):
        return str(v)
    if isinstance(v, float):
        if abs(v - round(v)) < 1e-9:
            return str(int(round(v)))
        return f"{v:.{precision}f}".rstrip("0").rstrip(".")
    return str(v)


def _is_numeric_val(v: Any) -> bool:
    if isinstance(v, bool):
        return False
    if isinstance(v, (int, float)):
        return math.isfinite(float(v))
    if isinstance(v, str) and v.strip():
        try:
            return math.isfinite(float(v.strip()))
        except ValueError:
            return False
    return False


def _coerce_csv_cell(raw: str) -> Any:
    s = raw.strip()
    if s == "":
        return ""
    low = s.lower()
    if low == "true":
        return True
    if low == "false":
        return False
    try:
        iv = int(s)
        return iv
    except ValueError:
        pass
    try:
        fv = float(s.replace(",", ".") if s.count(",") == 1 and "." not in s else s)
        if math.isfinite(fv):
            return fv
    except ValueError:
        pass
    return s


def _parse_csv_text(
    text: str,
    *,
    delimiter: str | None = None,
) -> tuple[list[str], list[list[Any]]]:
    """Parse CSV/TSV text into `(columns, rows)` with delimiter auto-detection & numeric coercion."""
    clean = text.lstrip("\ufeff").strip()
    if not clean:
        return [], []
    if delimiter is None:
        first_line = clean.splitlines()[0]
        counts = {d: first_line.count(d) for d in (",", ";", "\t")}
        best_d = max(counts, key=lambda k: counts[k])
        delimiter = best_d if counts[best_d] > 0 else ","
    reader = csv.reader(io.StringIO(clean), delimiter=delimiter)
    parsed = [row for row in reader if any(cell.strip() for cell in row)]
    if not parsed:
        return [], []
    cols = [c.strip() or f"Col {i + 1}" for i, c in enumerate(parsed[0])]
    rows: list[list[Any]] = []
    for raw_row in parsed[1:]:
        row = [_coerce_csv_cell(v) for v in raw_row[: len(cols)]]
        while len(row) < len(cols):
            row.append("")
        rows.append(row)
    return cols, rows


def _load_csv_file(
    path: str | Path,
    *,
    delimiter: str | None = None,
) -> tuple[list[str], list[list[Any]]]:
    p = Path(path)
    text = p.read_text(encoding="utf-8-sig")
    return _parse_csv_text(text, delimiter=delimiter)


class Table(Scene):
    """Interactive data table (`Scene` family) with optional inline editing, row/column creation, CSV import, sorting, and live `Table <-> Plot/Scatter/Bar` linking."""

    kind = "table"

    @classmethod
    def from_csv(
        cls,
        path: str | Path,
        *,
        delimiter: str | None = None,
        **kwargs: Any,
    ) -> Table:
        """Create a `Table` directly from a CSV / TSV file path."""
        cols, rows = _load_csv_file(path, delimiter=delimiter)
        kwargs.setdefault("columns", cols)
        return cls(rows, **kwargs)

    def __init__(
        self,
        data: Any = None,
        *,
        columns: Sequence[str] | None = None,
        row_labels: Sequence[str] | None = None,
        editable: bool = False,
        add_rows: bool = False,
        add_columns: bool = False,
        import_csv: bool = False,
        sortable: bool = True,
        striped: bool = True,
        align: str = "auto",
        icons: Sequence[Icon | str | None] | None = None,
        precision: int = 2,
        label: str = "",
        color: str | None = None,
        style: dict[str, Any] | None = None,
        description: str = "",
        row_span: int = 1,
        col_span: int = 1,
    ) -> None:
        super().__init__(
            label=label,
            color=color,
            style=style,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        self._explicit_columns: list[str] | None = (
            [str(c) for c in columns] if columns is not None else None
        )
        self.row_labels: list[str] = (
            [str(r) for r in row_labels] if row_labels is not None else []
        )
        self.editable: bool = bool(editable)
        self.add_rows: bool = bool(add_rows)
        self.add_columns: bool = bool(add_columns)
        self.import_csv: bool = bool(import_csv)
        self.sortable: bool = bool(sortable)
        self.striped: bool = bool(striped)
        al = str(align).strip().lower()
        self.align: str = al if al in ("auto", "left", "center", "right") else "auto"
        self.precision: int = max(0, min(8, int(precision)))

        self._icon_specs: dict[str, dict[str, Any]] = {}
        self.row_icon_ids: list[str | None] = []
        if icons is not None:
            for ic in icons:
                if isinstance(ic, Icon):
                    ic_spec = ic.to_dict()
                    ic_id = str(ic_spec["id"])
                    self._icon_specs[ic_id] = ic_spec
                    self.row_icon_ids.append(ic_id)
                else:
                    self.row_icon_ids.append(None)

        self._static_columns: list[str] = []
        self._static_rows: list[list[Any]] = []
        self._source_buf: DynamicSourceBuffer | None = None
        if isinstance(data, Path) or (
            isinstance(data, str)
            and (
                "\n" in data
                or data.lower().endswith((".csv", ".tsv"))
                or Path(data).is_file()
            )
        ):
            if isinstance(data, str) and "\n" in data:
                cols, rows = _parse_csv_text(data)
            else:
                cols, rows = _load_csv_file(data)
            if self._explicit_columns is not None:
                cols = self._explicit_columns
            self._static_columns = cols
            self._static_rows = rows
        elif callable(data) or (
            hasattr(data, "__next__") and not isinstance(data, (str, bytes, Mapping))
        ):
            self._source_buf = DynamicSourceBuffer(data)
            self._dynamic = True
            cols, rows = _normalize_table_data(self._source_buf.eval_at(0.0), self._explicit_columns)
            self._static_columns = cols
            self._static_rows = rows
        else:
            cols, rows = _normalize_table_data(data, self._explicit_columns)
            self._static_columns = cols
            self._static_rows = rows

    def _current_columns_and_rows(self, t: float = 0.0) -> tuple[list[str], list[list[Any]]]:
        if self._source_buf is not None:
            raw = self._source_buf.eval_at(t)
            return _normalize_table_data(raw, self._explicit_columns)
        return self._static_columns, self._static_rows

    @property
    def columns(self) -> list[str]:
        cols, _ = self._current_columns_and_rows(0.0)
        return list(cols)

    @property
    def rows(self) -> list[list[Any]]:
        _, rows = self._current_columns_and_rows(0.0)
        return [list(r) for r in rows]

    def __getitem__(self, column: str | int) -> TableColumnRef:
        cols, _ = self._current_columns_and_rows(0.0)
        if isinstance(column, int):
            if column < 0 or column >= len(cols):
                raise IndexError(f"Column index {column} out of range for Table with {len(cols)} columns.")
            return TableColumnRef(self, cols[column], column)
        key = str(column)
        if key not in cols:
            raise KeyError(f"Column {key!r} not found in Table (available: {cols}).")
        return TableColumnRef(self, key, cols.index(key))

    def to_dict(
        self,
        theme_dict: dict[str, Any],
        *,
        t: float = 0.0,
        step_index: int | None = None,
        bake_duration: float | None = None,
        fps: int = 60,
    ) -> dict[str, Any]:
        del step_index, bake_duration, fps
        from ..theme import resolve_cell_style

        cols, rows = self._current_columns_and_rows(t)
        cell_stub = {
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
        }
        resolved = resolve_cell_style(cell_stub, theme_dict)
        return {
            "id": self.id,
            "row": self.row,
            "col": self.col,
            "row_span": self.row_span,
            "col_span": self.col_span,
            "kind": self.kind,
            "label": self.label,
            "color": self.color,
            "style": dict(self._style_overrides) if self._style_overrides else None,
            "resolved_style": resolved,
            "description": self.description,
            "dynamic": self.is_dynamic,
            "columns": cols,
            "rows": rows,
            "row_labels": list(self.row_labels),
            "editable": self.editable,
            "add_rows": self.add_rows,
            "add_columns": self.add_columns,
            "import_csv": self.import_csv,
            "sortable": self.sortable,
            "striped": self.striped,
            "align": self.align,
            "precision": self.precision,
            "row_icon_ids": list(self.row_icon_ids),
            "icons": dict(self._icon_specs),
        }

    def eval_tick(self, t: float) -> dict[str, Any] | None:
        if not self.is_dynamic:
            return None
        cols, rows = self._current_columns_and_rows(t)
        return {"columns": cols, "rows": rows}


def table(
    data: Any = None,
    *,
    columns: Sequence[str] | None = None,
    row_labels: Sequence[str] | None = None,
    editable: bool = False,
    add_rows: bool = False,
    add_columns: bool = False,
    import_csv: bool = False,
    sortable: bool = True,
    striped: bool = True,
    align: str = "auto",
    icons: Sequence[Icon | str | None] | None = None,
    precision: int = 2,
    label: str = "",
    color: str | None = None,
    style: dict[str, Any] | None = None,
    description: str = "",
    row_span: int = 1,
    col_span: int = 1,
) -> Table:
    """Create a standalone Fluxio `Table` visual."""
    return Table(
        data,
        columns=columns,
        row_labels=row_labels,
        editable=editable,
        add_rows=add_rows,
        add_columns=add_columns,
        import_csv=import_csv,
        sortable=sortable,
        striped=striped,
        align=align,
        icons=icons,
        precision=precision,
        label=label,
        color=color,
        style=style,
        description=description,
        row_span=row_span,
        col_span=col_span,
    )


# ---------------------------------------------------------------------------
# Headless Renderers (Pillow, SVG, Terminal ANSI)
# ---------------------------------------------------------------------------


def _table_column_alignments(
    columns: Sequence[str],
    rows: Sequence[Sequence[Any]],
    align: str,
) -> list[str]:
    if align in ("left", "center", "right"):
        return [align for _ in columns]
    out: list[str] = []
    for c_idx in range(len(columns)):
        vals = [r[c_idx] for r in rows if c_idx < len(r) and r[c_idx] != ""]
        if vals and all(_is_numeric_val(v) for v in vals):
            out.append("right")
        else:
            out.append("left")
    return out


def _render_table_pillow(
    tdraw: ImageDraw.ImageDraw,
    cell: dict[str, Any],
    cs: dict[str, Any],
    cw: int,
    ch: int,
    rw: float,
    rh: float,
    fscale: float,
    s: float,
    helpers: dict[str, Any],
) -> None:
    del rw, rh
    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    base_img = tdraw._image  # type: ignore[attr-defined]
    x, y, w, h = 0.0, 0.0, float(cw), float(ch)
    is_rev = cs["variant"] == "reverse"
    ink_hex = cs["reverse_ink"] if is_rev else cs["text"]
    muted_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    accent_hex = cs["accent"]

    cols: list[str] = [str(c) for c in cell.get("columns", [])]
    rows: list[list[Any]] = [list(r) for r in cell.get("rows", [])]
    row_labels: list[str] = [str(r) for r in cell.get("row_labels", [])]
    row_icon_ids: list[str | None] = list(cell.get("row_icon_ids", []))
    prec = int(cell.get("precision", 2))
    striped = bool(cell.get("striped", True))
    editable = bool(cell.get("editable", False))
    add_rows = bool(cell.get("add_rows", False))
    add_columns = bool(cell.get("add_columns", False))
    import_csv = bool(cell.get("import_csv", False))
    has_actions = add_rows or add_columns or import_csv
    align = str(cell.get("align", "auto"))

    merged_icons: dict[str, Mapping[str, Any]] = {}
    if isinstance(cell.get("icons"), Mapping):
        merged_icons.update(cell["icons"])

    pad_x = 16.0 * s
    cur_y = y + 14.0 * s
    label = str(cell.get("label", "")).strip()
    if label:
        f_title = load_font(max(11, int(round(14.0 * fscale * s))), bold=True)
        tdraw.text(
            (x + pad_x, cur_y),
            label,
            fill=rgba(ink_hex if is_rev else accent_hex, 0.96),
            font=f_title,
        )
        if editable:
            f_tag = load_font(max(8, int(round(9.5 * fscale * s))), bold=True)
            tag_txt = "Editable"
            tb = tdraw.textbbox((0, 0), tag_txt, font=f_tag)
            tw = tb[2] - tb[0]
            th = tb[3] - tb[1]
            bh = th + 8.0 * s
            bw = tw + 14.0 * s
            bx = x + w - pad_x - bw
            by = cur_y + 1.0 * s
            tdraw.rounded_rectangle(
                [bx, by, bx + bw, by + bh],
                radius=4.0 * s,
                fill=rgba(accent_hex, 0.16),
                outline=rgba(accent_hex, 0.55),
                width=max(1, int(round(1.0 * s))),
            )
            tdraw.text((bx + bw * 0.5, by + bh * 0.5), tag_txt, fill=rgba(accent_hex, 0.95), font=f_tag, anchor="mm")
        cur_y += 24.0 * fscale * s

    if not cols:
        return

    has_rl = len(row_labels) > 0
    disp_cols = ([""] + cols) if has_rl else cols
    n_cols = len(disp_cols)
    col_aligns = (["left"] if has_rl else []) + _table_column_alignments(cols, rows, align)

    table_x = x + pad_x
    table_w = max(60.0 * s, w - pad_x * 2)
    bot_reserve = 36.0 * s if has_actions else 14.0 * s
    avail_h = max(40.0 * s, (y + h - bot_reserve) - cur_y)

    hdr_h = max(24.0 * s, 28.0 * fscale * s)
    row_h = max(22.0 * s, 26.0 * fscale * s)
    max_vis_rows = max(1, int((avail_h - hdr_h) // row_h))
    vis_rows = rows[:max_vis_rows]
    col_w = table_w / max(1, n_cols)

    total_h = hdr_h + len(vis_rows) * row_h
    tdraw.rounded_rectangle(
        [table_x, cur_y, table_x + table_w, cur_y + total_h],
        radius=7.0 * s,
        fill=rgba(ink_hex, 0.03),
        outline=rgba(muted_hex, 0.25),
        width=max(1, int(round(1.0 * s))),
    )
    tdraw.rounded_rectangle(
        [table_x, cur_y, table_x + table_w, cur_y + hdr_h],
        radius=7.0 * s,
        fill=rgba(accent_hex, 0.16 if not is_rev else 0.24),
    )
    f_hdr = load_font(max(9, int(round(11.0 * fscale * s))), bold=True)
    f_cell = load_font(max(9, int(round(11.0 * fscale * s))), bold=False)
    f_mono = load_font(max(9, int(round(10.8 * fscale * s))), bold=False, mono=True)

    for c_idx, cname in enumerate(disp_cols):
        cx0 = table_x + c_idx * col_w
        al = col_aligns[c_idx]
        tb = tdraw.textbbox((0, 0), cname, font=f_hdr)
        tw = tb[2] - tb[0]
        th = tb[3] - tb[1]
        ty = cur_y + (hdr_h - th) * 0.5 - tb[1]
        if al == "right":
            tx = cx0 + col_w - 10.0 * s - tw
        elif al == "center":
            tx = cx0 + (col_w - tw) * 0.5
        else:
            tx = cx0 + 10.0 * s
        tdraw.text((tx, ty), cname, fill=rgba(ink_hex, 0.95), font=f_hdr)

    for r_idx, row in enumerate(vis_rows):
        ry0 = cur_y + hdr_h + r_idx * row_h
        if striped and r_idx % 2 == 1:
            tdraw.rectangle(
                [table_x + 1, ry0, table_x + table_w - 1, ry0 + row_h],
                fill=rgba(ink_hex, 0.04),
            )
        tdraw.line(
            [(table_x, ry0), (table_x + table_w, ry0)],
            fill=rgba(muted_hex, 0.16),
            width=max(1, int(round(0.8 * s))),
        )

        disp_vals = ([row_labels[r_idx] if r_idx < len(row_labels) else f"#{r_idx + 1}"] + row) if has_rl else row
        for c_idx in range(n_cols):
            val = disp_vals[c_idx] if c_idx < len(disp_vals) else ""
            txt = _format_cell_display(val, prec)
            cx0 = table_x + c_idx * col_w
            al = col_aligns[c_idx]
            is_num = _is_numeric_val(val)
            f_use = f_mono if is_num else f_cell
            left_pad = 10.0 * s

            if c_idx == 0 and r_idx < len(row_icon_ids) and row_icon_ids[r_idx] and base_img is not None:
                ic_spec = merged_icons.get(row_icon_ids[r_idx] or "")
                if ic_spec:
                    draw_icon_on_pillow(
                        base_img,
                        ic_spec,
                        cx0 + 14.0 * s,
                        ry0 + row_h * 0.5,
                        7.2 * fscale * s,
                        accent_hex,
                    )
                    left_pad = 26.0 * s

            tb = tdraw.textbbox((0, 0), txt, font=f_use)
            tw = tb[2] - tb[0]
            th = tb[3] - tb[1]
            ty = ry0 + (row_h - th) * 0.5 - tb[1]
            if al == "right":
                tx = cx0 + col_w - 10.0 * s - tw
            elif al == "center":
                tx = cx0 + (col_w - tw) * 0.5
            else:
                tx = cx0 + left_pad
            tdraw.text(
                (tx, ty),
                txt,
                fill=rgba(ink_hex, 0.9 if not (has_rl and c_idx == 0) else 0.72),
                font=f_use,
            )

    if has_actions:
        btn_y = cur_y + total_h + 8.0 * s
        btn_h = 22.0 * s
        bx = table_x
        f_btn = load_font(max(8, int(round(10.0 * fscale * s))), bold=True)
        for enabled, lbl_btn, bw_btn in (
            (add_rows, "+ Add row", 86.0 * s),
            (add_columns, "+ Add col", 86.0 * s),
            (import_csv, "Import CSV", 92.0 * s),
        ):
            if not enabled:
                continue
            tdraw.rounded_rectangle(
                [bx, btn_y, bx + bw_btn, btn_y + btn_h],
                radius=5.0 * s,
                fill=rgba(accent_hex, 0.14),
                outline=rgba(accent_hex, 0.5),
                width=max(1, int(round(1.0 * s))),
            )
            tdraw.text((bx + bw_btn * 0.5, btn_y + btn_h * 0.5), lbl_btn, fill=rgba(accent_hex, 0.95), font=f_btn, anchor="mm")
            bx += bw_btn + 8.0 * s


def _render_table_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    x, y, w, h = rx, ry, rw, rh
    is_rev = cs["variant"] == "reverse"
    ink = cs["reverse_ink"] if is_rev else cs["text"]
    muted = cs["reverse_ink"] if is_rev else cs["muted"]
    accent = cs["accent"]
    fscale = float(cs.get("font_scale", 1.0))
    font_fam = cs["font"]

    cols: list[str] = [str(c) for c in cell.get("columns", [])]
    rows: list[list[Any]] = [list(r) for r in cell.get("rows", [])]
    row_labels: list[str] = [str(r) for r in cell.get("row_labels", [])]
    row_icon_ids: list[str | None] = list(cell.get("row_icon_ids", []))
    prec = int(cell.get("precision", 2))
    striped = bool(cell.get("striped", True))
    align = str(cell.get("align", "auto"))

    merged_icons: dict[str, Mapping[str, Any]] = {}
    if isinstance(cell.get("icons"), Mapping):
        merged_icons.update(cell["icons"])

    parts: list[str] = []
    pad_x = 16.0
    cur_y = y + 14.0
    label = str(cell.get("label", "")).strip()
    if label:
        parts.append(
            f'<text x="{x + pad_x:.1f}" y="{cur_y + 12:.1f}" fill="{ink if is_rev else accent}" '
            f'font-family="{html.escape(font_fam)}" font-size="{14 * fscale:.1f}" font-weight="700">'
            f"{html.escape(label)}</text>"
        )
        cur_y += 24.0 * fscale

    if not cols:
        return parts

    has_rl = len(row_labels) > 0
    disp_cols = ([""] + cols) if has_rl else cols
    n_cols = len(disp_cols)
    col_aligns = (["left"] if has_rl else []) + _table_column_alignments(cols, rows, align)
    table_x = x + pad_x
    table_w = max(60.0, w - pad_x * 2)
    hdr_h = 28.0 * fscale
    row_h = 26.0 * fscale
    max_vis_rows = max(1, int((y + h - 16.0 - cur_y - hdr_h) // row_h))
    vis_rows = rows[:max_vis_rows]
    col_w = table_w / max(1, n_cols)
    total_h = hdr_h + len(vis_rows) * row_h

    parts.append(
        f'<rect x="{table_x:.1f}" y="{cur_y:.1f}" width="{table_w:.1f}" height="{total_h:.1f}" '
        f'rx="7" fill="{ink}" fill-opacity="0.03" stroke="{muted}" stroke-opacity="0.25" stroke-width="1"/>'
    )
    parts.append(
        f'<rect x="{table_x:.1f}" y="{cur_y:.1f}" width="{table_w:.1f}" height="{hdr_h:.1f}" '
        f'rx="7" fill="{accent}" fill-opacity="0.16"/>'
    )

    for c_idx, cname in enumerate(disp_cols):
        cx0 = table_x + c_idx * col_w
        al = col_aligns[c_idx]
        anchor = "end" if al == "right" else ("middle" if al == "center" else "start")
        tx = cx0 + col_w - 10 if al == "right" else (cx0 + col_w * 0.5 if al == "center" else cx0 + 10)
        parts.append(
            f'<text x="{tx:.1f}" y="{cur_y + hdr_h * 0.5 + 4:.1f}" text-anchor="{anchor}" '
            f'fill="{ink}" font-family="{html.escape(font_fam)}" font-size="{11 * fscale:.1f}" font-weight="700">'
            f"{html.escape(cname)}</text>"
        )

    for r_idx, row in enumerate(vis_rows):
        ry0 = cur_y + hdr_h + r_idx * row_h
        if striped and r_idx % 2 == 1:
            parts.append(
                f'<rect x="{table_x + 1:.1f}" y="{ry0:.1f}" width="{table_w - 2:.1f}" height="{row_h:.1f}" '
                f'fill="{ink}" fill-opacity="0.04"/>'
            )
        parts.append(
            f'<line x1="{table_x:.1f}" y1="{ry0:.1f}" x2="{table_x + table_w:.1f}" y2="{ry0:.1f}" '
            f'stroke="{muted}" stroke-opacity="0.16" stroke-width="1"/>'
        )
        disp_vals = ([row_labels[r_idx] if r_idx < len(row_labels) else f"#{r_idx + 1}"] + row) if has_rl else row
        for c_idx in range(n_cols):
            val = disp_vals[c_idx] if c_idx < len(disp_vals) else ""
            txt = _format_cell_display(val, prec)
            cx0 = table_x + c_idx * col_w
            al = col_aligns[c_idx]
            anchor = "end" if al == "right" else ("middle" if al == "center" else "start")
            left_pad = 10.0
            if c_idx == 0 and r_idx < len(row_icon_ids) and row_icon_ids[r_idx]:
                ic_spec = merged_icons.get(row_icon_ids[r_idx] or "")
                if ic_spec:
                    parts.append(
                        render_icon_svg_markup(
                            ic_spec, cx0 + 14.0, ry0 + row_h * 0.5, 7.2 * fscale, accent
                        )
                    )
                    left_pad = 26.0
            tx = cx0 + col_w - 10 if al == "right" else (cx0 + col_w * 0.5 if al == "center" else cx0 + left_pad)
            ff = MONOSPACE_STACK if _is_numeric_val(val) else font_fam
            parts.append(
                f'<text x="{tx:.1f}" y="{ry0 + row_h * 0.5 + 4:.1f}" text-anchor="{anchor}" '
                f'fill="{ink}" fill-opacity="0.9" font-family="{html.escape(ff)}" font-size="{11 * fscale:.1f}">'
                f"{html.escape(txt)}</text>"
            )

    return parts


def _render_table_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    del helpers
    ansi = bool(colors.get("reset"))
    reset = colors.get("reset", "")
    c_acc = _ansi_fg("#38bdf8", ansi, bold=True)
    c_mut = _ansi_fg("#94a3b8", ansi)
    c_fg = _ansi_fg("#f1f5f9", ansi)

    cols: list[str] = [str(c) for c in cell.get("columns", [])]
    rows: list[list[Any]] = [list(r) for r in cell.get("rows", [])]
    prec = int(cell.get("precision", 2))
    label = str(cell.get("label", "")).strip()

    lines: list[str] = []
    if label:
        lines.append(f"{c_acc}{label[:inner_w]}{reset}")
    if not cols:
        while len(lines) < inner_h:
            lines.append("")
        return lines[:inner_h]

    n_cols = len(cols)
    inner_tbl_w = max(8, inner_w - n_cols - 1)
    cw = max(4, inner_tbl_w // n_cols)

    def _fit(s: str, width: int, right: bool = False) -> str:
        if len(s) > width:
            s = s[: max(1, width - 1)] + "…"
        return s.rjust(width) if right else s.ljust(width)

    top_b = "┌" + "┬".join("─" * cw for _ in cols) + "┐"
    mid_b = "├" + "┼".join("─" * cw for _ in cols) + "┤"
    bot_b = "└" + "┴".join("─" * cw for _ in cols) + "┘"

    lines.append(f"{c_mut}{top_b}{reset}")
    hdr_row = "│" + "│".join(_fit(c, cw) for c in cols) + "│"
    lines.append(f"{c_acc}{hdr_row}{reset}")
    lines.append(f"{c_mut}{mid_b}{reset}")

    max_r = max(1, inner_h - len(lines) - 1)
    for row in rows[:max_r]:
        cells_txt = []
        for c_idx in range(n_cols):
            val = row[c_idx] if c_idx < len(row) else ""
            cells_txt.append(_fit(_format_cell_display(val, prec), cw, right=_is_numeric_val(val)))
        lines.append(f"{c_fg}│" + "│".join(cells_txt) + f"│{reset}")
    lines.append(f"{c_mut}{bot_b}{reset}")
    while len(lines) < inner_h:
        lines.append("")
    return lines[:inner_h]


register_chart_renderers(
    "table",
    pillow=_render_table_pillow,
    svg=_render_table_svg,
    tui=_render_table_tui,
)
