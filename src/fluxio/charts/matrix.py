"""Level-3 `Matrix(Field2D)` — strict 2D real & complex algebraic matrix visualization + native matrix object."""

from __future__ import annotations

import cmath
import colorsys
import copy as _copy
import html
import math
import random as _random
from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

from PIL import Image, ImageDraw

from ..theme import MONOSPACE_STACK, hex_luminance, hex_to_rgb, resolve_cell_style
from ._common import DynamicSourceBuffer
from ._field2d_render import ansi_fg, ansi_rgb_bg, ansi_rgb_fg
from ._matrix_ops import (
    cholesky_flat,
    conj_transpose_flat,
    lu_decompose,
    matmul_flat,
    norm_flat,
    pinv_flat,
    qr_mgs_flat,
    rref_flat,
    solve_lu_flat,
)
from .base import register_chart_renderers
from .families import (
    Field2D,
    format_tick_number,
    sample_field_colormap_hex,
)
from .plot import _truncate_text_pillow

VALID_COMPLEX_MODES = ("phase_mag", "magnitude", "phase", "real", "imag")
VALID_TRIANGLES = ("full", "lower", "upper")


def _parse_matrix_2d(raw: Any) -> tuple[list[list[float | complex | None]], bool]:
    """Parse a 2D sequence, NumPy array, or `Matrix` into nested real/complex/None rows."""
    if isinstance(raw, Matrix):
        raw = raw.to_list()
    elif hasattr(raw, "tolist"):
        raw = raw.tolist()
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or len(raw) == 0:
        raise ValueError("Matrix data must be a non-empty 2D sequence or array.")
    rows: list[list[float | complex | None]] = []
    width: int | None = None
    has_complex = False
    for r in raw:
        if not isinstance(r, Sequence) or isinstance(r, (str, bytes)):
            raise ValueError("Matrix data must be a 2D sequence of rows.")
        if width is None:
            width = len(r)
            if width == 0:
                raise ValueError("Matrix rows cannot be empty.")
        elif len(r) != width:
            raise ValueError("All Matrix rows must have equal length.")
        parsed_r: list[float | complex | None] = []
        for v in r:
            if v is None:
                parsed_r.append(None)
            elif isinstance(v, complex):
                if math.isfinite(v.real) and math.isfinite(v.imag):
                    if abs(v.imag) > 0.0:
                        has_complex = True
                    parsed_r.append(v)
                else:
                    parsed_r.append(None)
            else:
                fv = float(v)
                parsed_r.append(fv if math.isfinite(fv) else None)
        rows.append(parsed_r)
    return rows, has_complex


def _complex_domain_color_hex(z: complex, mag_max: float, phase_only: bool = False) -> str:
    """Map a complex number `z` to `#rrggbb` via mathematical HLS domain coloring."""
    phase = math.atan2(z.imag, z.real)
    hue = (phase / (2.0 * math.pi)) % 1.0
    if phase_only:
        r, g, b = colorsys.hls_to_rgb(hue, 0.52, 0.88)
    else:
        mag_norm = min(1.0, abs(z) / max(1e-12, mag_max))
        lightness = 0.08 + 0.54 * (mag_norm ** 0.72)
        sat = 0.15 + 0.75 * (mag_norm ** 0.45)
        r, g, b = colorsys.hls_to_rgb(hue, lightness, sat)
    return f"#{int(round(r * 255)):02x}{int(round(g * 255)):02x}{int(round(b * 255)):02x}"


def _phase_wheel_hex(norm_01: float) -> str:
    """Sample the `(-pi, +pi]` hue spectrum used for phase colorbar legends."""
    # norm_01 = 0 -> -pi (hue=0.5 cyan), 0.5 -> 0 (hue=0 red), 1 -> +pi (hue=0.5 cyan)
    hue = (norm_01 - 0.5) % 1.0
    r, g, b = colorsys.hls_to_rgb(hue, 0.52, 0.88)
    return f"#{int(round(r * 255)):02x}{int(round(g * 255)):02x}{int(round(b * 255)):02x}"


def _format_matrix_cell_text(
    re: float,
    im: float | None,
    is_complex: bool,
    complex_mode: str,
    annotate: bool | str,
    precision: int | None,
) -> str:
    if is_complex and im is not None:
        z = complex(re, im)
        if complex_mode == "magnitude":
            val = abs(z)
        elif complex_mode == "phase":
            return f"{math.degrees(math.atan2(im, re)):.0f}°"
        elif complex_mode == "real":
            val = re
        elif complex_mode == "imag":
            val = im
        else:
            p = 1 if precision is None else max(0, precision)
            if abs(im) < 1e-9:
                return f"{re:.{p}f}"
            if abs(re) < 1e-9:
                return f"{im:.{p}f}j"
            sign = "+" if im >= 0 else "-"
            return f"{re:.{p}f}{sign}{abs(im):.{p}f}j"
    else:
        val = re

    if isinstance(annotate, str) and annotate.lower() != "auto":
        try:
            return format(val, annotate.strip())
        except Exception:
            return f"{val:.2f}"
    if precision is not None:
        return f"{val:.{max(0, int(precision))}f}"
    if abs(val) >= 100.0 or float(val).is_integer():
        return f"{val:.0f}"
    if abs(val) >= 10.0:
        return f"{val:.1f}"
    return f"{val:.2f}"


class Matrix(Field2D):
    """Strict 2D real & complex algebraic matrix visualization AND first-class manipulable matrix object.

    Visual features:
    - Matrix convention: row `0` at top, col `0` at left, square cells (`aspect="equal"`), column labels on top.
    - Native complex domain coloring (`complex_mode="phase_mag"|"magnitude"|"phase"|"real"|"imag"`).
    - `triangle="full"|"lower"|"upper"`, `diagonal=True/False`, `center=0.0`, `annotate="auto"|True|False|".2f"`.
    - `labels=[...]` shorthand for square matrices, or `row_labels=[...]` + `col_labels=[...]`.

    Algebraic features (zero extra imports):
    - Indexing & mutation: `M[i, j]`, `M[i, j] = val`, `M.shape`, `M.to_list()`
    - Linear algebra: `M.T`, `M.H` (Hermitian), `M.conj()`, `+`, `-`, `*`, `@` (matmul),
      `M.trace()`, `M.det()`, `M.inv()`, `M.norm()`
    - Constructors: `Matrix.zeros(m, n)`, `Matrix.ones(m, n)`, `Matrix.eye(n)`, `Matrix.diag(vals)`, `Matrix.dft(n)`.
    """

    kind: str = "matrix"

    def __init__(
        self,
        data: Any,
        *,
        labels: Sequence[str] | None = None,
        row_labels: Sequence[str] | None = None,
        col_labels: Sequence[str] | None = None,
        cmap: str = "viridis",
        vmin: float | None = None,
        vmax: float | None = None,
        center: float | None = None,
        complex_mode: str = "phase_mag",
        triangle: str = "full",
        diagonal: bool = True,
        annotate: bool | str = "auto",
        grid: bool = True,
        colorbar: bool = True,
        colorbar_label: str = "",
        unit: str = "",
        precision: int | None = None,
        xlabel: str = "",
        ylabel: str = "",
        card_title: str = "",
        label: str = "",
        color: str | None = None,
        description: str = "",
        **figure_kwargs: Any,
    ) -> None:
        if getattr(data, "kind", None) == "tex" and hasattr(data, "matrices"):
            mats = data.matrices
            if not mats:
                raise ValueError("Cannot build a Matrix from a Tex visual without a matrix definition (e.g. 'M = \\begin{pmatrix}...\\end{pmatrix}').")
            mname, mat_vals = next(iter(mats.items()))
            data = mat_vals
            if not card_title and not label:
                card_title = f"Matrix {mname}"

        cmode = str(complex_mode or "phase_mag").strip().lower()
        if cmode not in VALID_COMPLEX_MODES:
            raise ValueError(
                f"Invalid complex_mode '{complex_mode}'. Expected one of: {', '.join(VALID_COMPLEX_MODES)}"
            )
        tri = str(triangle or "full").strip().lower()
        if tri not in VALID_TRIANGLES:
            raise ValueError(
                f"Invalid triangle '{triangle}'. Expected one of: {', '.join(VALID_TRIANGLES)}"
            )
        super().__init__(
            cmap=cmap,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            vmin=vmin,
            vmax=vmax,
            allow_3d=False,
            view="2d",
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel="",
            grid=grid,
            label=card_title or label,
            description=description,
            color=color,
            **figure_kwargs,
        )
        self.complex_mode = cmode
        self.triangle = tri
        self._show_diagonal = bool(diagonal)
        self.center = float(center) if center is not None else None
        self.annotate: bool | str = annotate
        self.unit = str(unit)
        self.precision = int(precision) if precision is not None else None
        self.row_labels = (
            [str(x) for x in row_labels]
            if row_labels is not None
            else ([str(x) for x in labels] if labels is not None else None)
        )
        self.col_labels = (
            [str(x) for x in col_labels]
            if col_labels is not None
            else ([str(x) for x in labels] if labels is not None else None)
        )

        # Flat 1D internal storage for fast copy, reshape, and linear algebra
        self._flat: list[float | complex | None] = []
        self._nrows: int = 0
        self._ncols: int = 0
        self._has_complex: bool = False
        self._dyn_buf = DynamicSourceBuffer()

        if callable(data):
            self._dyn_buf.bind_callable(data)
        elif isinstance(data, Iterator):
            self._dyn_buf.bind_iterator(data)
        else:
            rows, is_c = _parse_matrix_2d(data)
            self._nrows = len(rows)
            self._ncols = len(rows[0])
            self._flat = [v for r in rows for v in r]
            self._has_complex = is_c

        # Validate eagerly at t=0
        self._compile_frame(t=0.0, step_index=0)

    # --- Brick 1: Constructors, Metadata, Predicates & Lifecycle ---

    @classmethod
    def _from_flat_internal(
        cls,
        flat: Sequence[float | complex | None],
        nrows: int,
        ncols: int,
        **kwargs: Any,
    ) -> Matrix:
        rows = [list(flat[i * ncols : (i + 1) * ncols]) for i in range(nrows)]
        return cls(rows, **kwargs)

    @classmethod
    def zeros(cls, rows: int, cols: int | None = None, **kwargs: Any) -> Matrix:
        """Create an `rows × cols` matrix filled with `0.0`."""
        r = max(1, int(rows))
        c = r if cols is None else max(1, int(cols))
        return cls([[0.0] * c for _ in range(r)], **kwargs)

    @classmethod
    def ones(cls, rows: int, cols: int | None = None, **kwargs: Any) -> Matrix:
        """Create an `rows × cols` matrix filled with `1.0`."""
        r = max(1, int(rows))
        c = r if cols is None else max(1, int(cols))
        return cls([[1.0] * c for _ in range(r)], **kwargs)

    @classmethod
    def full(cls, shape: tuple[int, int], value: float | complex, **kwargs: Any) -> Matrix:
        """Create a matrix of `shape=(rows, cols)` filled with `value`."""
        r, c = max(1, int(shape[0])), max(1, int(shape[1]))
        return cls([[value] * c for _ in range(r)], **kwargs)

    @classmethod
    def eye(cls, n: int, **kwargs: Any) -> Matrix:
        """Create an `n × n` identity matrix."""
        sz = max(1, int(n))
        return cls([[1.0 if i == j else 0.0 for j in range(sz)] for i in range(sz)], **kwargs)

    @classmethod
    def identity(cls, n: int, **kwargs: Any) -> Matrix:
        """Alias for `Matrix.eye(n)`."""
        return cls.eye(n, **kwargs)

    @classmethod
    def diag(cls, values: Sequence[float | complex], **kwargs: Any) -> Matrix:
        """Create a diagonal matrix from a 1D sequence of real or complex entries."""
        vals = list(values)
        n = len(vals)
        if n == 0:
            raise ValueError("Matrix.diag() requires at least 1 diagonal value.")
        return cls([[vals[i] if i == j else 0.0 for j in range(n)] for i in range(n)], **kwargs)

    @classmethod
    def dft(cls, n: int, *, normalized: bool = True, **kwargs: Any) -> Matrix:
        """Create an `n × n` complex Discrete Fourier Transform (DFT) matrix."""
        sz = max(1, int(n))
        scale = 1.0 / math.sqrt(sz) if normalized else 1.0
        rows = [
            [scale * cmath.exp(-2j * math.pi * i * j / sz) for j in range(sz)]
            for i in range(sz)
        ]
        return cls(rows, **kwargs)

    @classmethod
    def random(
        cls,
        shape: tuple[int, int],
        *,
        low: float = 0.0,
        high: float = 1.0,
        seed: int | None = None,
        **kwargs: Any,
    ) -> Matrix:
        """Create a matrix of uniform random floats in `[low, high]`."""
        rng = _random.Random(seed)
        r, c = max(1, int(shape[0])), max(1, int(shape[1]))
        return cls([[rng.uniform(low, high) for _ in range(c)] for _ in range(r)], **kwargs)

    @classmethod
    def randn(
        cls,
        shape: tuple[int, int],
        *,
        mu: float = 0.0,
        sigma: float = 1.0,
        seed: int | None = None,
        **kwargs: Any,
    ) -> Matrix:
        """Create a matrix of Gaussian random floats `N(mu, sigma^2)`."""
        rng = _random.Random(seed)
        r, c = max(1, int(shape[0])), max(1, int(shape[1]))
        return cls([[rng.gauss(mu, sigma) for _ in range(c)] for _ in range(r)], **kwargs)

    @classmethod
    def from_flat(
        cls,
        data: Sequence[float | complex | None],
        shape: tuple[int, int],
        **kwargs: Any,
    ) -> Matrix:
        """Create a `Matrix` from a flat 1D sequence and `(rows, cols)` shape."""
        r, c = int(shape[0]), int(shape[1])
        vals = list(data)
        if r <= 0 or c <= 0 or len(vals) != r * c:
            raise ValueError(f"Cannot reshape flat sequence of length {len(vals)} into {shape}.")
        return cls._from_flat_internal(vals, r, c, **kwargs)

    @classmethod
    def from_numpy(cls, arr: Any, **kwargs: Any) -> Matrix:
        """Create a `Matrix` from a 2D NumPy ndarray."""
        return cls(arr, **kwargs)

    @classmethod
    def hstack(cls, *matrices: Matrix, **kwargs: Any) -> Matrix:
        """Concatenate matrices horizontally (must share identical row count)."""
        if not matrices:
            raise ValueError("Matrix.hstack() requires at least one matrix.")
        m = matrices[0].nrows
        for mat in matrices[1:]:
            if mat.nrows != m:
                raise ValueError(f"hstack row mismatch: {m} vs {mat.nrows}.")
        rows = [
            [v for mat in matrices for v in mat.get_row(i)]
            for i in range(m)
        ]
        return cls(rows, **kwargs)

    @classmethod
    def vstack(cls, *matrices: Matrix, **kwargs: Any) -> Matrix:
        """Concatenate matrices vertically (must share identical column count)."""
        if not matrices:
            raise ValueError("Matrix.vstack() requires at least one matrix.")
        n = matrices[0].ncols
        for mat in matrices[1:]:
            if mat.ncols != n:
                raise ValueError(f"vstack column mismatch: {n} vs {mat.ncols}.")
        rows = [r for mat in matrices for r in mat.to_list()]
        return cls(rows, **kwargs)

    def _get_flat_and_shape(self) -> tuple[list[float | complex | None], int, int]:
        if self._dyn_buf.is_active:
            rows, _ = _parse_matrix_2d(self._dyn_buf.evaluate(0.0, 0))
            return [v for r in rows for v in r], len(rows), len(rows[0])
        return self._flat, self._nrows, self._ncols

    def _numeric_flat(self) -> tuple[list[float | complex], int, int]:
        flat, m, n = self._get_flat_and_shape()
        return [0.0 if v is None else v for v in flat], m, n

    @property
    def shape(self) -> tuple[int, int]:
        _, m, n = self._get_flat_and_shape()
        return (m, n)

    @property
    def ndim(self) -> int:
        return 2

    @property
    def numel(self) -> int:
        """Total number of entries (`nrows * ncols`); `self.size` remains the canvas pixel `(w, h)`."""
        m, n = self.shape
        return m * n

    def __len__(self) -> int:
        return self.nrows

    @property
    def nrows(self) -> int:
        return self.shape[0]

    @property
    def ncols(self) -> int:
        return self.shape[1]

    @property
    def is_complex(self) -> bool:
        if self._dyn_buf.is_active:
            _, is_c = _parse_matrix_2d(self._dyn_buf.evaluate(0.0, 0))
            return is_c
        return self._has_complex

    @property
    def sparse(self) -> Any:
        """Sparsity diagnostic & visualization accessor (`M.sparse.nnz`, `.pattern()`, `.to_coo()`, `.show()`)."""
        from .sparse import MatrixSparseAccessor

        return MatrixSparseAccessor(self)

    def copy(self) -> Matrix:
        """Return an independent deep copy of this `Matrix`."""
        flat, m, n = self._get_flat_and_shape()
        return Matrix._from_flat_internal(
            list(flat),
            m,
            n,
            row_labels=list(self.row_labels) if self.row_labels else None,
            col_labels=list(self.col_labels) if self.col_labels else None,
            cmap=self.cmap,
            complex_mode=self.complex_mode,
            triangle=self.triangle,
            diagonal=self._show_diagonal,
            center=self.center,
            annotate=self.annotate,
            card_title=self.label,
        )

    def __copy__(self) -> Matrix:
        return self.copy()

    def __deepcopy__(self, memo: dict[int, Any]) -> Matrix:
        res = self.copy()
        memo[id(self)] = res
        return res

    def __repr__(self) -> str:
        m, n = self.shape
        tag = "ℂ" if self.is_complex else "ℝ"
        lbl = f" '{self.label}'" if self.label else ""
        return f"<fluxio.Matrix{lbl} shape=({m}, {n}) {tag}>"

    def to_list(self) -> list[list[float | complex | None]]:
        """Return a deep copy of the underlying 2D Python list."""
        flat, m, n = self._get_flat_and_shape()
        return [list(flat[i * n : (i + 1) * n]) for i in range(m)]

    def to_numpy(self) -> Any:
        """Convert this `Matrix` to a `numpy.ndarray` (requires NumPy installed)."""
        import numpy as np  # type: ignore[import-not-found]

        return np.array(self.to_list())

    def __array__(self, dtype: Any = None, copy: Any = None) -> Any:
        """NumPy array protocol (`np.asarray(m)`, `np.sin(m)`, `np.linalg.svd(m)`)."""
        import numpy as np  # type: ignore[import-not-found]

        arr = np.array(self.to_list(), dtype=dtype)
        return arr.copy() if copy else arr

    # Structural predicates
    def is_square(self) -> bool:
        m, n = self.shape
        return m == n

    def is_symmetric(self, tol: float = 1e-8) -> bool:
        flat, m, n = self._numeric_flat()
        if m != n:
            return False
        for i in range(n):
            for j in range(i + 1, n):
                if abs(flat[i * n + j] - flat[j * n + i]) > tol:
                    return False
        return True

    def is_hermitian(self, tol: float = 1e-8) -> bool:
        flat, m, n = self._numeric_flat()
        if m != n:
            return False
        for i in range(n):
            for j in range(i, n):
                v_ji = flat[j * n + i]
                v_ji_c = v_ji.conjugate() if isinstance(v_ji, complex) else v_ji
                if abs(flat[i * n + j] - v_ji_c) > tol:
                    return False
        return True

    def is_diagonal(self, tol: float = 1e-8) -> bool:
        flat, m, n = self._numeric_flat()
        for i in range(m):
            for j in range(n):
                if i != j and abs(flat[i * n + j]) > tol:
                    return False
        return True

    def is_upper_triangular(self, tol: float = 1e-8) -> bool:
        flat, m, n = self._numeric_flat()
        for i in range(m):
            for j in range(min(i, n)):
                if abs(flat[i * n + j]) > tol:
                    return False
        return True

    def is_lower_triangular(self, tol: float = 1e-8) -> bool:
        flat, m, n = self._numeric_flat()
        for i in range(m):
            for j in range(i + 1, n):
                if abs(flat[i * n + j]) > tol:
                    return False
        return True

    def is_orthogonal(self, tol: float = 1e-8) -> bool:
        if not self.is_square():
            return False
        return (self.T @ self).allclose(Matrix.eye(self.nrows), atol=tol)

    def is_unitary(self, tol: float = 1e-8) -> bool:
        if not self.is_square():
            return False
        return (self.H @ self).allclose(Matrix.eye(self.nrows), atol=tol)

    def allclose(self, other: Any, *, rtol: float = 1e-5, atol: float = 1e-8) -> bool:
        """Return `True` if all elements match `other` within `atol + rtol * |other|`."""
        a, m, n = self._numeric_flat()
        b, bm, bn = self._coerce_other_flat(other)
        if (m, n) != (bm, bn):
            return False
        return all(abs(av - bv) <= atol + rtol * abs(bv) for av, bv in zip(a, b))

    # --- Brick 2: Polymorphic Indexing, Slicing, Masking & Geometry ---

    def __getitem__(self, key: Any) -> Any:
        flat, m, n = self._get_flat_and_shape()
        # Boolean Matrix mask
        if isinstance(key, Matrix):
            if key.shape != (m, n):
                raise ValueError(f"Boolean mask shape {key.shape} does not match Matrix shape {(m, n)}.")
            mflat, _, _ = key._get_flat_and_shape()
            return [v for v, keep in zip(flat, mflat) if bool(keep)]
        if isinstance(key, tuple) and len(key) == 2:
            rk, ck = key
            if isinstance(rk, int) and isinstance(ck, int):
                ri = rk + m if rk < 0 else rk
                ci = ck + n if ck < 0 else ck
                return flat[ri * n + ci]
            r_idxs = list(range(m))[rk] if isinstance(rk, slice) else [int(rk) + m if int(rk) < 0 else int(rk)]
            c_idxs = list(range(n))[ck] if isinstance(ck, slice) else [int(ck) + n if int(ck) < 0 else int(ck)]
            sub_rows = [[flat[i * n + j] for j in c_idxs] for i in r_idxs]
            return Matrix(sub_rows, cmap=self.cmap, complex_mode=self.complex_mode)
        if isinstance(key, slice):
            r_idxs = list(range(m))[key]
            return Matrix([[flat[i * n + j] for j in range(n)] for i in r_idxs], cmap=self.cmap, complex_mode=self.complex_mode)
        ri = int(key) + m if int(key) < 0 else int(key)
        return list(flat[ri * n : (ri + 1) * n])

    def _store_entry(self, idx: int, value: float | complex | None) -> None:
        if value is None:
            self._flat[idx] = None
        elif isinstance(value, complex):
            self._flat[idx] = value
            if abs(value.imag) > 0.0:
                self._has_complex = True
        else:
            self._flat[idx] = float(value)

    def __setitem__(self, key: Any, value: Any) -> None:
        if self._dyn_buf.is_active:
            raise TypeError("Cannot mutate entries on a dynamic callable/generator Matrix.")
        m, n = self._nrows, self._ncols
        if isinstance(key, Matrix):
            if key.shape != (m, n):
                raise ValueError(f"Boolean mask shape {key.shape} does not match Matrix shape {(m, n)}.")
            mflat, _, _ = key._get_flat_and_shape()
            idxs = [idx for idx, keep in enumerate(mflat) if bool(keep)]
            if isinstance(value, (int, float, complex)) or value is None:
                for idx in idxs:
                    self._store_entry(idx, value)
            else:
                vals = list(value)
                if len(vals) != len(idxs):
                    raise ValueError(f"Mask expects {len(idxs)} values, got {len(vals)}.")
                for idx, val in zip(idxs, vals):
                    self._store_entry(idx, val)
            return
        if isinstance(key, tuple) and len(key) == 2:
            rk, ck = key
            if isinstance(rk, int) and isinstance(ck, int):
                ri = rk + m if rk < 0 else rk
                ci = ck + n if ck < 0 else ck
                self._store_entry(ri * n + ci, value)
                return
            r_idxs = list(range(m))[rk] if isinstance(rk, slice) else [int(rk) + m if int(rk) < 0 else int(rk)]
            c_idxs = list(range(n))[ck] if isinstance(ck, slice) else [int(ck) + n if int(ck) < 0 else int(ck)]
            if isinstance(value, (int, float, complex)) or value is None:
                for i in r_idxs:
                    for j in c_idxs:
                        self._store_entry(i * n + j, value)
            else:
                v_flat, vm, vn = self._coerce_other_flat(value)
                if (vm, vn) != (len(r_idxs), len(c_idxs)):
                    raise ValueError(f"Slice assignment shape mismatch: {(len(r_idxs), len(c_idxs))} vs {(vm, vn)}.")
                for ii, i in enumerate(r_idxs):
                    for jj, j in enumerate(c_idxs):
                        self._store_entry(i * n + j, v_flat[ii * vn + jj])
            return
        raise TypeError(f"Unsupported Matrix index key: {key!r}")

    def transpose(self) -> Matrix:
        """Return the transposed `Matrix`."""
        flat, m, n = self._get_flat_and_shape()
        t_flat = [flat[i * n + j] for j in range(n) for i in range(m)]
        return Matrix._from_flat_internal(
            t_flat,
            n,
            m,
            row_labels=self.col_labels,
            col_labels=self.row_labels,
            cmap=self.cmap,
            complex_mode=self.complex_mode,
        )

    @property
    def T(self) -> Matrix:
        """Shorthand for `self.transpose()`."""
        return self.transpose()

    def conj(self) -> Matrix:
        """Return the elementwise complex conjugate `Matrix`."""
        flat, m, n = self._get_flat_and_shape()
        c_flat = [v.conjugate() if isinstance(v, complex) else v for v in flat]
        return Matrix._from_flat_internal(
            c_flat,
            m,
            n,
            row_labels=self.row_labels,
            col_labels=self.col_labels,
            cmap=self.cmap,
            complex_mode=self.complex_mode,
        )

    @property
    def H(self) -> Matrix:
        """Return the Hermitian (conjugate transpose) `Matrix`."""
        return self.transpose().conj()

    def flatten(self) -> list[float | complex | None]:
        """Return a flat 1D copy of all matrix entries in row-major order."""
        flat, _, _ = self._get_flat_and_shape()
        return list(flat)

    def reshape(self, rows: int, cols: int) -> Matrix:
        """Return a new `Matrix` with shape `(rows, cols)` (supports `-1` inference)."""
        flat, m, n = self._get_flat_and_shape()
        total = m * n
        r, c = int(rows), int(cols)
        if r == -1 and c > 0:
            r = total // c
        elif c == -1 and r > 0:
            c = total // r
        if r <= 0 or c <= 0 or r * c != total:
            raise ValueError(f"Cannot reshape Matrix of size {total} into ({rows}, {cols}).")
        return Matrix._from_flat_internal(flat, r, c, cmap=self.cmap, complex_mode=self.complex_mode)

    def squeeze(self) -> Any:
        """Collapse 1×1 matrix to scalar, or 1×N / N×1 vector to 1D list."""
        flat, m, n = self._get_flat_and_shape()
        if m == 1 and n == 1:
            return flat[0]
        if m == 1 or n == 1:
            return list(flat)
        return self.copy()

    def get_row(self, i: int) -> list[float | complex | None]:
        """Return a copy of matrix row `i` as a 1D list (`self.row` is the Figure grid row)."""
        flat, m, n = self._get_flat_and_shape()
        ri = i + m if i < 0 else i
        return list(flat[ri * n : (ri + 1) * n])

    def get_col(self, j: int) -> list[float | complex | None]:
        """Return a copy of matrix column `j` as a 1D list (`self.col` is the Figure grid col)."""
        flat, m, n = self._get_flat_and_shape()
        cj = j + n if j < 0 else j
        return [flat[i * n + cj] for i in range(m)]

    def diagonal(self, offset: int = 0) -> list[float | complex | None]:
        """Extract the main (or offset) diagonal entries as a 1D list."""
        flat, m, n = self._get_flat_and_shape()
        out: list[float | complex | None] = []
        for i in range(m):
            j = i + offset
            if 0 <= j < n:
                out.append(flat[i * n + j])
        return out

    def submatrix(self, drop_row: int, drop_col: int) -> Matrix:
        """Return the minor submatrix obtained by removing `drop_row` and `drop_col`."""
        flat, m, n = self._get_flat_and_shape()
        dr = drop_row + m if drop_row < 0 else drop_row
        dc = drop_col + n if drop_col < 0 else drop_col
        rows = [
            [flat[i * n + j] for j in range(n) if j != dc]
            for i in range(m)
            if i != dr
        ]
        return Matrix(rows, cmap=self.cmap, complex_mode=self.complex_mode)

    # Elementary row operations (chainable, in-place)
    def swap_rows(self, i: int, j: int) -> Matrix:
        """Swap rows `i` and `j` in-place."""
        if self._dyn_buf.is_active:
            raise TypeError("Cannot mutate a dynamic Matrix.")
        n = self._ncols
        for c in range(n):
            self._flat[i * n + c], self._flat[j * n + c] = self._flat[j * n + c], self._flat[i * n + c]
        return self

    def scale_row(self, i: int, factor: float | complex) -> Matrix:
        """Multiply row `i` in-place by `factor`."""
        if self._dyn_buf.is_active:
            raise TypeError("Cannot mutate a dynamic Matrix.")
        n = self._ncols
        for c in range(n):
            v = self._flat[i * n + c]
            if v is not None:
                self._store_entry(i * n + c, v * factor)
        return self

    def add_scaled_row(self, target: int, source: int, factor: float | complex) -> Matrix:
        """In-place `row[target] += factor * row[source]`."""
        if self._dyn_buf.is_active:
            raise TypeError("Cannot mutate a dynamic Matrix.")
        n = self._ncols
        for c in range(n):
            vt = self._flat[target * n + c]
            vs = self._flat[source * n + c]
            if vt is not None and vs is not None:
                self._store_entry(target * n + c, vt + factor * vs)
        return self

    # --- Brick 3: Complete Arithmetic & Comparison Operators ---

    def _coerce_other_flat(self, other: Any) -> tuple[list[float | complex], int, int]:
        if isinstance(other, Matrix):
            return other._numeric_flat()
        rows, _ = _parse_matrix_2d(other)
        return [0.0 if v is None else v for r in rows for v in r], len(rows), len(rows[0])

    def _binary_ew(self, other: Any, op: Callable[[Any, Any], Any], *, reverse: bool = False) -> Matrix:
        a, m, n = self._numeric_flat()
        if isinstance(other, (int, float, complex)):
            out = [op(other, v) if reverse else op(v, other) for v in a]
            return Matrix._from_flat_internal(out, m, n, cmap=self.cmap, complex_mode=self.complex_mode)
        if not isinstance(other, Matrix):
            return NotImplemented  # type: ignore[return-value]
        b, bm, bn = other._numeric_flat()
        if (m, n) != (bm, bn):
            raise ValueError(f"Elementwise operation shape mismatch: {(m, n)} vs {(bm, bn)}.")
        out = [op(bv, av) if reverse else op(av, bv) for av, bv in zip(a, b)]
        return Matrix._from_flat_internal(out, m, n, cmap=self.cmap, complex_mode=self.complex_mode)

    def _inplace_ew(self, other: Any, op: Callable[[Any, Any], Any]) -> Matrix:
        if self._dyn_buf.is_active:
            raise TypeError("Cannot mutate a dynamic Matrix in-place.")
        res = self._binary_ew(other, op)
        if res is NotImplemented:
            return NotImplemented  # type: ignore[return-value]
        self._flat = list(res._flat)
        self._has_complex = res._has_complex
        return self

    def __neg__(self) -> Matrix:
        return self * -1.0

    def __abs__(self) -> Matrix:
        a, m, n = self._numeric_flat()
        return Matrix._from_flat_internal([abs(v) for v in a], m, n, cmap=self.cmap)

    def __add__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: x + y)

    def __radd__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: x + y, reverse=True)

    def __iadd__(self, other: Any) -> Matrix:
        return self._inplace_ew(other, lambda x, y: x + y)

    def __sub__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: x - y)

    def __rsub__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: x - y, reverse=True)

    def __isub__(self, other: Any) -> Matrix:
        return self._inplace_ew(other, lambda x, y: x - y)

    def __mul__(self, other: Any) -> Matrix:
        """Hadamard (elementwise) product with same-shape Matrix, or scalar multiplication."""
        return self._binary_ew(other, lambda x, y: x * y)

    def __rmul__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: x * y, reverse=True)

    def __imul__(self, other: Any) -> Matrix:
        return self._inplace_ew(other, lambda x, y: x * y)

    def __truediv__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: x / y)

    def __rtruediv__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: x / y, reverse=True)

    def __itruediv__(self, other: Any) -> Matrix:
        return self._inplace_ew(other, lambda x, y: x / y)

    def __floordiv__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: x // y)

    def __rfloordiv__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: x // y, reverse=True)

    def __matmul__(self, other: Any) -> Matrix:
        a, m, k = self._numeric_flat()
        if isinstance(other, Matrix):
            b, k2, n = other._numeric_flat()
        elif isinstance(other, Sequence) and not isinstance(other, (str, bytes)):
            b, k2, n = self._coerce_other_flat(other)
        else:
            return NotImplemented  # type: ignore[return-value]
        if k != k2:
            raise ValueError(f"Matrix multiplication shape mismatch: ({m}x{k}) @ ({k2}x{n}).")
        out = matmul_flat(a, m, k, b, n)
        return Matrix._from_flat_internal(out, m, n, cmap=self.cmap, complex_mode=self.complex_mode)

    def __rmatmul__(self, other: Any) -> Matrix:
        if isinstance(other, Sequence) and not isinstance(other, (str, bytes)):
            return Matrix(other) @ self
        return NotImplemented  # type: ignore[return-value]

    def __imatmul__(self, other: Any) -> Matrix:
        if self._dyn_buf.is_active:
            raise TypeError("Cannot mutate a dynamic Matrix in-place.")
        res = self @ other
        if res is NotImplemented:
            return NotImplemented  # type: ignore[return-value]
        self._flat = list(res._flat)
        self._nrows, self._ncols = res._nrows, res._ncols
        self._has_complex = res._has_complex
        return self

    def __pow__(self, exponent: int) -> Matrix:
        if not isinstance(exponent, int):
            return NotImplemented  # type: ignore[return-value]
        if not self.is_square():
            raise ValueError("Matrix power `A ** k` requires a square matrix.")
        n = self.nrows
        if exponent == 0:
            return Matrix.eye(n, cmap=self.cmap, complex_mode=self.complex_mode)
        base = self.inv() if exponent < 0 else self.copy()
        k = abs(exponent)
        res = Matrix.eye(n, cmap=self.cmap, complex_mode=self.complex_mode)
        while k > 0:
            if k & 1:
                res = res @ base
            base = base @ base
            k >>= 1
        return res

    # Elementwise comparison masks (return 0/1 boolean-compatible Matrix for `m[m < 0] = 0`)
    def __lt__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: 1.0 if x < y else 0.0)

    def __le__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: 1.0 if x <= y else 0.0)

    def __gt__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: 1.0 if x > y else 0.0)

    def __ge__(self, other: Any) -> Matrix:
        return self._binary_ew(other, lambda x, y: 1.0 if x >= y else 0.0)

    def eq(self, other: Any) -> Matrix:
        """Elementwise equality mask (`1.0` where equal, `0.0` elsewhere)."""
        return self._binary_ew(other, lambda x, y: 1.0 if x == y else 0.0)

    def ne(self, other: Any) -> Matrix:
        """Elementwise inequality mask (`1.0` where not equal, `0.0` elsewhere)."""
        return self._binary_ew(other, lambda x, y: 1.0 if x != y else 0.0)

    # --- Brick 4: Linear Algebra & Decompositions ---

    def lu(self) -> tuple[Matrix, Matrix, Matrix]:
        """Partial-pivoting LU decomposition returning `(P, L, U)` such that `P @ A == L @ U`."""
        flat, m, n = self._numeric_flat()
        if m != n:
            raise ValueError("LU decomposition requires a square matrix.")
        p, l_f, u_f, _ = lu_decompose(flat, n)
        return (
            Matrix._from_flat_internal(p, n, n, cmap=self.cmap),
            Matrix._from_flat_internal(l_f, n, n, cmap=self.cmap, complex_mode=self.complex_mode),
            Matrix._from_flat_internal(u_f, n, n, cmap=self.cmap, complex_mode=self.complex_mode),
        )

    def rref(self, tol: float = 1e-10) -> Matrix:
        """Return the Reduced Row Echelon Form (RREF) of this matrix."""
        flat, m, n = self._numeric_flat()
        rf, _ = rref_flat(flat, m, n, tol=tol)
        return Matrix._from_flat_internal(rf, m, n, cmap=self.cmap, complex_mode=self.complex_mode)

    def rank(self, tol: float = 1e-10) -> int:
        """Return the numerical rank (number of non-zero pivots)."""
        flat, m, n = self._numeric_flat()
        _, rk = rref_flat(flat, m, n, tol=tol)
        return rk

    def solve(self, b: Any) -> Matrix:
        """Solve the linear system `A @ X = b` via LU decomposition."""
        a_flat, m, n = self._numeric_flat()
        if m != n:
            raise ValueError("solve() requires a square coefficient matrix.")
        if isinstance(b, Sequence) and b and isinstance(b[0], (int, float, complex)):
            b_flat = [complex(v) if isinstance(v, complex) else float(v) for v in b]
            bm, bn = len(b_flat), 1
        else:
            b_flat, bm, bn = self._coerce_other_flat(b)
        if bm != n:
            raise ValueError(f"solve() RHS row count {bm} does not match matrix size {n}.")
        x_flat = solve_lu_flat(a_flat, n, b_flat, bn)
        return Matrix._from_flat_internal(x_flat, n, bn, cmap=self.cmap, complex_mode=self.complex_mode)

    def det(self) -> float | complex:
        """Compute the determinant via partial-pivoting LU in `O(n^3)`."""
        flat, m, n = self._numeric_flat()
        if m != n:
            raise ValueError("Determinant is only defined for square matrices.")
        _, _, u_f, swaps = lu_decompose(flat, n)
        acc: float | complex = -1.0 if (swaps % 2 == 1) else 1.0
        for i in range(n):
            acc *= u_f[i * n + i]
        return acc

    def inv(self) -> Matrix:
        """Compute the exact matrix inverse `A^-1` via partial-pivoting LU."""
        if not self.is_square():
            raise ValueError("Inverse is only defined for square matrices.")
        return self.solve(Matrix.eye(self.nrows))

    def pinv(self, tol: float = 1e-10) -> Matrix:
        """Compute the Moore-Penrose pseudoinverse `A^+` (`ncols × nrows`)."""
        flat, m, n = self._numeric_flat()
        pf = pinv_flat(flat, m, n, tol=tol)
        return Matrix._from_flat_internal(pf, n, m, cmap=self.cmap, complex_mode=self.complex_mode)

    def qr(self) -> tuple[Matrix, Matrix]:
        """Reduced Modified Gram-Schmidt QR decomposition returning `(Q, R)` (`A == Q @ R`)."""
        flat, m, n = self._numeric_flat()
        k = min(m, n)
        qf, rf = qr_mgs_flat(flat, m, n)
        return (
            Matrix._from_flat_internal(qf, m, k, cmap=self.cmap, complex_mode=self.complex_mode),
            Matrix._from_flat_internal(rf, k, n, cmap=self.cmap, complex_mode=self.complex_mode),
        )

    def cholesky(self) -> Matrix:
        """Lower-triangular Cholesky factor `L` such that `L @ L.H == A` for SPD/HPD matrices."""
        flat, m, n = self._numeric_flat()
        if m != n:
            raise ValueError("Cholesky decomposition requires a square matrix.")
        lf = cholesky_flat(flat, n)
        return Matrix._from_flat_internal(lf, n, n, cmap=self.cmap, complex_mode=self.complex_mode)

    def trace(self) -> float | complex:
        """Return the sum of main diagonal entries."""
        flat, m, n = self._numeric_flat()
        k = min(m, n)
        acc: float | complex = 0.0
        for i in range(k):
            acc += flat[i * n + i]
        return acc

    def norm(self, ord: Any = "fro") -> float:
        """Return matrix norm (`'fro'` Frobenius, `1` max col sum, `'inf'` max row sum)."""
        flat, m, n = self._numeric_flat()
        return norm_flat(flat, m, n, ord)

    # --- Brick 5: Axis Reductions & Functional Transforms ---

    def _reduce_axis(self, axis: int | None, fn: Callable[[list[Any]], Any]) -> Any:
        flat, m, n = self._numeric_flat()
        if axis is None:
            return fn(flat)
        if axis == 0:
            return [fn([flat[i * n + j] for i in range(m)]) for j in range(n)]
        if axis == 1:
            return [fn(flat[i * n : (i + 1) * n]) for i in range(m)]
        raise ValueError(f"Invalid axis={axis!r}. Expected None, 0, or 1.")

    def sum(self, axis: int | None = None) -> Any:
        return self._reduce_axis(axis, sum)

    def prod(self, axis: int | None = None) -> Any:
        def _p(seq: list[Any]) -> Any:
            acc: Any = 1.0
            for v in seq:
                acc *= v
            return acc

        return self._reduce_axis(axis, _p)

    def mean(self, axis: int | None = None) -> Any:
        return self._reduce_axis(axis, lambda seq: sum(seq) / max(1, len(seq)))

    def var(self, axis: int | None = None) -> Any:
        def _v(seq: list[Any]) -> float:
            mu = sum(seq) / max(1, len(seq))
            return sum(abs(x - mu) ** 2 for x in seq) / max(1, len(seq))

        return self._reduce_axis(axis, _v)

    def std(self, axis: int | None = None) -> Any:
        def _s(seq: list[Any]) -> float:
            mu = sum(seq) / max(1, len(seq))
            return math.sqrt(sum(abs(x - mu) ** 2 for x in seq) / max(1, len(seq)))

        return self._reduce_axis(axis, _s)

    def min(self, axis: int | None = None) -> Any:
        return self._reduce_axis(axis, min)

    def max(self, axis: int | None = None) -> Any:
        return self._reduce_axis(axis, max)

    def argmin(self, axis: int | None = None) -> Any:
        flat, m, n = self._numeric_flat()
        if axis is None:
            idx = min(range(len(flat)), key=lambda k: flat[k])  # type: ignore[arg-type, return-value]
            return (idx // n, idx % n)
        if axis == 0:
            return [min(range(m), key=lambda i: flat[i * n + j]) for j in range(n)]  # type: ignore[arg-type, return-value]
        if axis == 1:
            return [min(range(n), key=lambda j: flat[i * n + j]) for i in range(m)]  # type: ignore[arg-type, return-value]
        raise ValueError(f"Invalid axis={axis!r}. Expected None, 0, or 1.")

    def argmax(self, axis: int | None = None) -> Any:
        flat, m, n = self._numeric_flat()
        if axis is None:
            idx = max(range(len(flat)), key=lambda k: flat[k])  # type: ignore[arg-type, return-value]
            return (idx // n, idx % n)
        if axis == 0:
            return [max(range(m), key=lambda i: flat[i * n + j]) for j in range(n)]  # type: ignore[arg-type, return-value]
        if axis == 1:
            return [max(range(n), key=lambda j: flat[i * n + j]) for i in range(m)]  # type: ignore[arg-type, return-value]
        raise ValueError(f"Invalid axis={axis!r}. Expected None, 0, or 1.")

    def any(self, axis: int | None = None) -> Any:
        return self._reduce_axis(axis, lambda seq: any(bool(v) for v in seq))

    def all(self, axis: int | None = None) -> Any:
        return self._reduce_axis(axis, lambda seq: all(bool(v) for v in seq))

    def map(self, fn: Callable[[Any], Any]) -> Matrix:
        """Apply a scalar function `fn` to every non-null coefficient."""
        flat, m, n = self._get_flat_and_shape()
        out = [None if v is None else fn(v) for v in flat]
        return Matrix._from_flat_internal(out, m, n, cmap=self.cmap, complex_mode=self.complex_mode)

    def apply(self, fn: Callable[[Any], Any]) -> Matrix:
        """Alias for `self.map(fn)`."""
        return self.map(fn)

    def clip(self, min_val: float | None = None, max_val: float | None = None) -> Matrix:
        """Clamp every real entry into `[min_val, max_val]`."""
        def _c(v: Any) -> Any:
            if isinstance(v, complex):
                return v
            if min_val is not None and v < min_val:
                v = float(min_val)
            if max_val is not None and v > max_val:
                v = float(max_val)
            return v

        return self.map(_c)

    def round(self, ndigits: int = 0) -> Matrix:
        """Round every coefficient to `ndigits` decimal places."""
        def _r(v: Any) -> Any:
            if isinstance(v, complex):
                return complex(round(v.real, ndigits), round(v.imag, ndigits))
            return round(float(v), ndigits)

        return self.map(_r)

    # --- Dynamic Evaluation & Serialization ---

    @property
    def is_dynamic(self) -> bool:
        return self._dyn_buf.is_active

    def reset_cursor(self) -> None:
        self._dyn_buf.reset()

    def _compile_frame(self, t: float = 0.0, step_index: int | None = 0) -> dict[str, Any]:
        if self._dyn_buf.is_active:
            raw = self._dyn_buf.evaluate(t, step_index)
            rows, is_c = _parse_matrix_2d(raw)
        else:
            rows = [
                list(self._flat[i * self._ncols : (i + 1) * self._ncols])
                for i in range(self._nrows)
            ]
            is_c = self._has_complex

        nrows = len(rows)
        ncols = len(rows[0])

        # Apply triangle / diagonal masking
        masked: list[list[float | complex | None]] = []
        for i in range(nrows):
            mr: list[float | complex | None] = []
            for j in range(ncols):
                v = rows[i][j]
                if not self._show_diagonal and i == j:
                    v = None
                elif self.triangle == "lower" and j > i:
                    v = None
                elif self.triangle == "upper" and j < i:
                    v = None
                mr.append(v)
            masked.append(mr)

        # Compute scalar projection & range
        real_grid: list[list[float | None]] = []
        imag_grid: list[list[float | None]] = []
        scalars: list[float] = []
        mags: list[float] = []

        for i in range(nrows):
            r_row: list[float | None] = []
            i_row: list[float | None] = []
            for j in range(ncols):
                v = masked[i][j]
                if v is None:
                    r_row.append(None)
                    i_row.append(None)
                elif isinstance(v, complex):
                    r_row.append(float(v.real))
                    i_row.append(float(v.imag))
                    mags.append(abs(v))
                    if self.complex_mode == "magnitude":
                        scalars.append(abs(v))
                    elif self.complex_mode == "phase":
                        scalars.append(math.atan2(v.imag, v.real))
                    elif self.complex_mode == "real":
                        scalars.append(float(v.real))
                    elif self.complex_mode == "imag":
                        scalars.append(float(v.imag))
                else:
                    fv = float(v)
                    r_row.append(fv)
                    i_row.append(0.0 if is_c else None)
                    scalars.append(fv)
                    mags.append(abs(fv))
            real_grid.append(r_row)
            imag_grid.append(i_row)

        if is_c and self.complex_mode == "phase_mag":
            v_min = 0.0
            v_max = float(self.vmax) if self.vmax is not None else (max(mags) if mags else 1.0)
            if v_max <= 0.0:
                v_max = 1.0
        elif is_c and self.complex_mode == "phase":
            v_min, v_max = -math.pi, math.pi
        else:
            v_min = float(self.vmin) if self.vmin is not None else (min(scalars) if scalars else 0.0)
            v_max = float(self.vmax) if self.vmax is not None else (max(scalars) if scalars else 1.0)
            if self.center is not None and self.vmin is None and self.vmax is None:
                half = max(abs(v_min - self.center), abs(v_max - self.center), 1e-9)
                v_min = self.center - half
                v_max = self.center + half
            if v_max <= v_min:
                v_max = v_min + 1.0

        v_span = max(1e-12, v_max - v_min)
        cell_colors: list[list[str | None]] = []
        for i in range(nrows):
            c_row: list[str | None] = []
            for j in range(ncols):
                v = masked[i][j]
                if v is None:
                    c_row.append(None)
                elif is_c and self.complex_mode in ("phase_mag", "phase"):
                    z = complex(v)
                    c_row.append(
                        _complex_domain_color_hex(
                            z, v_max, phase_only=(self.complex_mode == "phase")
                        )
                    )
                else:
                    if isinstance(v, complex):
                        if self.complex_mode == "magnitude":
                            sv = abs(v)
                        elif self.complex_mode == "imag":
                            sv = float(v.imag)
                        else:
                            sv = float(v.real)
                    else:
                        sv = float(v)
                    norm = max(0.0, min(1.0, (sv - v_min) / v_span))
                    c_row.append(sample_field_colormap_hex(norm, self.cmap))
            cell_colors.append(c_row)

        return {
            "nrows": nrows,
            "ncols": ncols,
            "is_complex": is_c,
            "real_values": real_grid,
            "imag_values": imag_grid if is_c else None,
            "cell_colors": cell_colors,
            "vmin": v_min,
            "vmax": v_max,
        }

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        fr = self._compile_frame(t=t, step_index=step_index)
        return {"id": self.id, "kind": "matrix", **fr}

    def to_dict(
        self,
        *,
        theme_dict: Mapping[str, Any] | None = None,
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        fr0 = self._compile_frame(t=t, step_index=step_index)
        frames: list[dict[str, Any]] | None = None
        if bake_duration is not None and bake_duration > 0 and self.is_dynamic:
            n_frames = max(2, int(round(bake_duration * fps)))
            frames = [
                self._compile_frame(t=i / fps, step_index=i)
                for i in range(n_frames)
            ]

        resolved = (
            resolve_cell_style(dict(theme_dict), self._style_overrides, self.color)
            if theme_dict is not None
            else None
        )
        return {
            **self.to_field2d_base_dict(theme_dict=theme_dict or {}, resolved_style=resolved),
            "kind": "matrix",
            "allow_3d": False,
            "view": "2d",
            "color": None,
            "resolved_style": resolved,
            "complex_mode": self.complex_mode,
            "triangle": self.triangle,
            "diagonal": self._show_diagonal,
            "annotate": self.annotate,
            "row_labels": self.row_labels,
            "col_labels": self.col_labels,
            "unit": self.unit,
            "precision": self.precision,
            **fr0,
            "frames": frames,
        }


def matrix(
    data: Any,
    *,
    labels: Sequence[str] | None = None,
    row_labels: Sequence[str] | None = None,
    col_labels: Sequence[str] | None = None,
    cmap: str = "viridis",
    vmin: float | None = None,
    vmax: float | None = None,
    center: float | None = None,
    complex_mode: str = "phase_mag",
    triangle: str = "full",
    diagonal: bool = True,
    annotate: bool | str = "auto",
    grid: bool = True,
    colorbar: bool = True,
    colorbar_label: str = "",
    unit: str = "",
    precision: int | None = None,
    xlabel: str = "",
    ylabel: str = "",
    card_title: str = "",
    label: str = "",
    color: str | None = None,
    description: str = "",
    **figure_kwargs: Any,
) -> Matrix:
    """Create a standalone 2D real or complex `Matrix` visualization & algebraic object."""
    return Matrix(
        data,
        labels=labels,
        row_labels=row_labels,
        col_labels=col_labels,
        cmap=cmap,
        vmin=vmin,
        vmax=vmax,
        center=center,
        complex_mode=complex_mode,
        triangle=triangle,
        diagonal=diagonal,
        annotate=annotate,
        grid=grid,
        colorbar=colorbar,
        colorbar_label=colorbar_label,
        unit=unit,
        precision=precision,
        xlabel=xlabel,
        ylabel=ylabel,
        card_title=card_title,
        label=label,
        color=color,
        description=description,
        **figure_kwargs,
    )


# ---------------------------------------------------------------------------
# Headless Pillow, Vector SVG & Terminal TUI Renderers
# ---------------------------------------------------------------------------


def _should_annotate(annotate: Any, nrows: int, ncols: int) -> bool:
    if isinstance(annotate, str) and annotate.strip().lower() == "auto":
        return nrows <= 10 and ncols <= 10
    return bool(annotate)


def _compute_matrix_layout(
    w: float,
    h: float,
    nrows: int,
    ncols: int,
    has_title: bool,
    show_cbar: bool,
    left_lbl_w: float,
    fscale: float,
    s: float,
) -> tuple[float, float, float, float, float]:
    """Return `(mx0, my0, cell_px, mw, mh)` with square cells centered inside the card."""
    top_pad = (38.0 if has_title else 16.0) * fscale * s + 18.0 * fscale * s
    bot_pad = 16.0 * fscale * s
    left_pad = max(24.0 * s, left_lbl_w + 16.0 * s)
    right_pad = (64.0 * fscale * s) if show_cbar else 18.0 * s
    avail_w = max(32.0 * s, w - left_pad - right_pad)
    avail_h = max(32.0 * s, h - top_pad - bot_pad)
    cell_px = min(avail_w / max(1, ncols), avail_h / max(1, nrows))
    mw = cell_px * ncols
    mh = cell_px * nrows
    mx0 = left_pad + (avail_w - mw) * 0.5
    my0 = top_pad + (avail_h - mh) * 0.5
    return mx0, my0, cell_px, mw, mh


def _render_matrix_pillow(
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
    load_font = helpers["load_font"]
    rgba = helpers["rgba"]
    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fs = fscale * card_ui

    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    txt_op = float(cs["text_opacity"])
    ink_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    ink_op = float(cs["muted_opacity"] if is_rev else 0.85)

    nrows = max(1, int(cell.get("nrows", 1)))
    ncols = max(1, int(cell.get("ncols", 1)))
    real_vals = cell.get("real_values") or []
    imag_vals = cell.get("imag_values")
    cell_colors = cell.get("cell_colors") or []
    is_complex = bool(cell.get("is_complex", False))
    complex_mode = str(cell.get("complex_mode", "phase_mag"))
    cmap_name = str(cell.get("cmap", "viridis"))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    show_grid = bool(cell.get("grid", True))
    show_cbar = bool(cell.get("colorbar", True))
    annotate = cell.get("annotate", "auto")
    precision = cell.get("precision")

    row_labels = cell.get("row_labels") or [str(i) for i in range(nrows)]
    col_labels = cell.get("col_labels") or [str(j) for j in range(ncols)]

    f_hdr = load_font(int(round(13.5 * fs * s)), bold=True, mono=is_mono)
    f_lbl = load_font(max(8, int(round(9.8 * fs * s))), bold=False, mono=True)
    label = str(cell.get("label", "")).strip()
    if label:
        fit = _truncate_text_pillow(tdraw, label, f_hdr, cw - 36.0 * s)
        tdraw.text((18.0 * s, 12.0 * fs * s), fit, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")

    left_lbl_w = max((tdraw.textlength(str(lb), font=f_lbl) for lb in row_labels[:nrows]), default=14.0 * s)
    mx0, my0, cell_px, mw, mh = _compute_matrix_layout(
        float(cw), float(ch), nrows, ncols, bool(label), show_cbar, left_lbl_w, fs, s
    )

    ann_on = _should_annotate(annotate, nrows, ncols) and cell_px >= 18.0 * s
    f_ann = load_font(max(7, int(round(min(10.5 * fs * s, cell_px * 0.30)))), bold=True, mono=True)

    # Cells
    for i in range(nrows):
        y0 = my0 + i * cell_px
        y1 = my0 + (i + 1) * cell_px
        for j in range(ncols):
            col_hex = cell_colors[i][j] if (i < len(cell_colors) and j < len(cell_colors[i])) else None
            if col_hex is None:
                continue
            x0 = mx0 + j * cell_px
            x1 = mx0 + (j + 1) * cell_px
            outline = rgba("#090d16", 0.45) if show_grid else None
            tdraw.rectangle([x0, y0, x1, y1], fill=rgba(col_hex, 0.98), outline=outline, width=max(1, int(round(0.8 * s))))
            if ann_on:
                rv = real_vals[i][j]
                if rv is not None:
                    iv = imag_vals[i][j] if (imag_vals and i < len(imag_vals) and j < len(imag_vals[i])) else None
                    txt = _format_matrix_cell_text(float(rv), iv, is_complex, complex_mode, annotate, precision)
                    ink = "#090d16" if hex_luminance(col_hex) > 0.52 else "#f8fafc"
                    tdraw.text(((x0 + x1) * 0.5, (y0 + y1) * 0.5), txt, fill=rgba(ink, 0.96), font=f_ann, anchor="mm")

    # Outer frame around matrix
    tdraw.rectangle([mx0, my0, mx0 + mw, my0 + mh], outline=rgba(ink_hex, 0.42), width=max(1, int(round(1.2 * s))))

    # Top column labels & Left row labels
    col_step = max(1, int(math.ceil((22.0 * s) / max(1.0, cell_px))))
    row_step = max(1, int(math.ceil((15.0 * s) / max(1.0, cell_px))))
    for j in range(0, ncols, col_step):
        if j < len(col_labels):
            cx = mx0 + (j + 0.5) * cell_px
            tdraw.text((cx, my0 - 5.0 * s), str(col_labels[j]), fill=rgba(ink_hex, ink_op), font=f_lbl, anchor="mb")
    for i in range(0, nrows, row_step):
        if i < len(row_labels):
            cy = my0 + (i + 0.5) * cell_px
            tdraw.text((mx0 - 6.0 * s, cy), str(row_labels[i]), fill=rgba(ink_hex, ink_op), font=f_lbl, anchor="rm")

    # Colorbar (Phase spectrum for complex domain coloring, else standard colormap)
    if show_cbar:
        cb_x = mx0 + mw + 14.0 * s
        cb_w = 11.0 * fs * s
        cb_y = my0
        cb_h = max(36.0 * s, mh)
        n_steps = max(24, int(round(cb_h)))
        is_phase_bar = is_complex and complex_mode in ("phase_mag", "phase")
        for si in range(n_steps):
            frac = 1.0 - si / max(1, n_steps - 1)
            c_hex = _phase_wheel_hex(frac) if is_phase_bar else sample_field_colormap_hex(frac, cmap_name)
            ya = cb_y + (si / n_steps) * cb_h
            yb = cb_y + ((si + 1) / n_steps) * cb_h
            tdraw.rectangle([cb_x, ya, cb_x + cb_w, yb + 1], fill=rgba(c_hex, 0.96))
        tdraw.rectangle([cb_x, cb_y, cb_x + cb_w, cb_y + cb_h], outline=rgba(ink_hex, 0.42), width=max(1, int(round(1.0 * s))))
        if is_phase_bar:
            tdraw.text((cb_x + cb_w + 5.0 * s, cb_y), "+π", fill=rgba(ink_hex, ink_op), font=f_lbl, anchor="lt")
            tdraw.text((cb_x + cb_w + 5.0 * s, cb_y + cb_h * 0.5), "0", fill=rgba(ink_hex, ink_op), font=f_lbl, anchor="lm")
            tdraw.text((cb_x + cb_w + 5.0 * s, cb_y + cb_h), "-π", fill=rgba(ink_hex, ink_op), font=f_lbl, anchor="lb")
        else:
            tdraw.text((cb_x + cb_w + 5.0 * s, cb_y), format_tick_number(vmax), fill=rgba(ink_hex, ink_op), font=f_lbl, anchor="lt")
            tdraw.text((cb_x + cb_w + 5.0 * s, cb_y + cb_h), format_tick_number(vmin), fill=rgba(ink_hex, ink_op), font=f_lbl, anchor="lb")


def _render_matrix_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    is_rev = cs["variant"] == "reverse"
    is_mono = cs["variant"] == "text"
    r_ui = min(rw / 620.0, rh / 360.0)
    card_ui = min(2.2, 1.0 + (r_ui - 1.0) * 0.52) if r_ui > 1.05 else 1.0
    fs = float(cs["font_scale"]) * card_ui
    txt_hex = str(cs["reverse_ink"] if is_rev else cs["text"])
    ink_hex = str(cs["reverse_ink"] if is_rev else cs["muted"])
    fam = html.escape(MONOSPACE_STACK if is_mono else cs["font"], quote=True)

    nrows = max(1, int(cell.get("nrows", 1)))
    ncols = max(1, int(cell.get("ncols", 1)))
    real_vals = cell.get("real_values") or []
    imag_vals = cell.get("imag_values")
    cell_colors = cell.get("cell_colors") or []
    is_complex = bool(cell.get("is_complex", False))
    complex_mode = str(cell.get("complex_mode", "phase_mag"))
    cmap_name = str(cell.get("cmap", "viridis"))
    vmin = float(cell.get("vmin", 0.0))
    vmax = float(cell.get("vmax", 1.0))
    show_grid = bool(cell.get("grid", True))
    show_cbar = bool(cell.get("colorbar", True))
    annotate = cell.get("annotate", "auto")
    precision = cell.get("precision")

    row_labels = cell.get("row_labels") or [str(i) for i in range(nrows)]
    col_labels = cell.get("col_labels") or [str(j) for j in range(ncols)]

    out: list[str] = []
    label = str(cell.get("label", "")).strip()
    if label:
        out.append(
            f'  <text x="{rx + 18.0:.1f}" y="{ry + 24.0 * fs:.1f}" fill="{txt_hex}" '
            f'font-family="{fam}" font-size="{13.5 * fs:.1f}" font-weight="700">{html.escape(label)}</text>'
        )

    left_lbl_w = max((len(str(lb)) * 6.4 * fs for lb in row_labels[:nrows]), default=14.0)
    lmx0, lmy0, cell_px, mw, mh = _compute_matrix_layout(
        rw, rh, nrows, ncols, bool(label), show_cbar, left_lbl_w, fs, 1.0
    )
    mx0, my0 = rx + lmx0, ry + lmy0
    ann_on = _should_annotate(annotate, nrows, ncols) and cell_px >= 18.0

    for i in range(nrows):
        y0 = my0 + i * cell_px
        for j in range(ncols):
            col_hex = cell_colors[i][j] if (i < len(cell_colors) and j < len(cell_colors[i])) else None
            if col_hex is None:
                continue
            x0 = mx0 + j * cell_px
            st_attr = 'stroke="#090d16" stroke-opacity="0.45" stroke-width="0.8"' if show_grid else f'stroke="{col_hex}" stroke-width="0.3"'
            out.append(
                f'  <rect x="{x0:.2f}" y="{y0:.2f}" width="{cell_px:.2f}" height="{cell_px:.2f}" fill="{col_hex}" {st_attr} />'
            )
            if ann_on:
                rv = real_vals[i][j]
                if rv is not None:
                    iv = imag_vals[i][j] if (imag_vals and i < len(imag_vals) and j < len(imag_vals[i])) else None
                    txt = html.escape(_format_matrix_cell_text(float(rv), iv, is_complex, complex_mode, annotate, precision))
                    ink = "#090d16" if hex_luminance(col_hex) > 0.52 else "#f8fafc"
                    fs_a = min(10.5 * fs, cell_px * 0.30)
                    out.append(
                        f'  <text x="{x0 + cell_px * 0.5:.1f}" y="{y0 + cell_px * 0.5:.1f}" text-anchor="middle" '
                        f'dominant-baseline="central" fill="{ink}" font-family="ui-monospace, monospace" '
                        f'font-size="{fs_a:.1f}" font-weight="700">{txt}</text>'
                    )

    out.append(
        f'  <rect x="{mx0:.2f}" y="{my0:.2f}" width="{mw:.2f}" height="{mh:.2f}" fill="none" stroke="{ink_hex}" stroke-opacity="0.42" stroke-width="1.2" />'
    )
    for j in range(ncols):
        if j < len(col_labels):
            out.append(
                f'  <text x="{mx0 + (j + 0.5) * cell_px:.1f}" y="{my0 - 5.0:.1f}" text-anchor="middle" '
                f'fill="{ink_hex}" font-family="ui-monospace, monospace" font-size="{9.5 * fs:.1f}">{html.escape(str(col_labels[j]))}</text>'
            )
    for i in range(nrows):
        if i < len(row_labels):
            out.append(
                f'  <text x="{mx0 - 6.0:.1f}" y="{my0 + (i + 0.5) * cell_px:.1f}" text-anchor="end" dominant-baseline="central" '
                f'fill="{ink_hex}" font-family="ui-monospace, monospace" font-size="{9.5 * fs:.1f}">{html.escape(str(row_labels[i]))}</text>'
            )

    if show_cbar:
        cb_x = mx0 + mw + 14.0
        cb_w = 11.0 * fs
        cb_y = my0
        cb_h = max(36.0, mh)
        is_phase_bar = is_complex and complex_mode in ("phase_mag", "phase")
        grad_id = f"mat_cb_{html.escape(str(cell.get('id', 'm')))}"
        stops = [
            f'<stop offset="{(k / 8.0) * 100:.1f}%" stop-color="{_phase_wheel_hex(1.0 - k / 8.0) if is_phase_bar else sample_field_colormap_hex(1.0 - k / 8.0, cmap_name)}" />'
            for k in range(9)
        ]
        out.append(f'  <defs><linearGradient id="{grad_id}" x1="0" y1="0" x2="0" y2="1">{"".join(stops)}</linearGradient></defs>')
        out.append(f'  <rect x="{cb_x:.1f}" y="{cb_y:.1f}" width="{cb_w:.1f}" height="{cb_h:.1f}" rx="2" fill="url(#{grad_id})" stroke="{ink_hex}" stroke-opacity="0.4" />')
        hi_lbl = "+π" if is_phase_bar else format_tick_number(vmax)
        lo_lbl = "-π" if is_phase_bar else format_tick_number(vmin)
        out.append(f'  <text x="{cb_x + cb_w + 5.0:.1f}" y="{cb_y + 8.0:.1f}" fill="{ink_hex}" font-family="ui-monospace, monospace" font-size="{9.5 * fs:.1f}">{html.escape(hi_lbl)}</text>')
        out.append(f'  <text x="{cb_x + cb_w + 5.0:.1f}" y="{cb_y + cb_h:.1f}" fill="{ink_hex}" font-family="ui-monospace, monospace" font-size="{9.5 * fs:.1f}">{html.escape(lo_lbl)}</text>')

    return out


def _render_matrix_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(helpers.get("ansi", True))
    cs = cell.get("resolved_style") or {"text": "#f8fafc", "muted": "#94a3b8"}
    rst = "\x1b[0m" if ansi else ""
    nrows = max(1, int(cell.get("nrows", 1)))
    ncols = max(1, int(cell.get("ncols", 1)))
    cell_colors = cell.get("cell_colors") or []
    is_complex = bool(cell.get("is_complex", False))
    lines: list[str] = []

    label = str(cell.get("label", "")).strip()
    if label:
        tag = f" [{nrows}×{ncols}{' ℂ' if is_complex else ''}]"
        hdr = f" {label}{tag}"[:inner_w]
        lines.append(f"{ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}" if ansi else f"{hdr:<{inner_w}}")

    avail_rows = max(2, inner_h - len(lines) - 1)
    plot_w = max(6, min(inner_w - 4, ncols * 2 if ncols * 2 <= inner_w - 4 else inner_w - 4))
    bg_empty = (12, 17, 29)

    if ansi:
        pix_h = avail_rows * 2
        for r_c in range(avail_rows):
            rt = min(nrows - 1, int((r_c * 2) * nrows / max(1, pix_h)))
            rb = min(nrows - 1, int((r_c * 2 + 1) * nrows / max(1, pix_h)))
            buf = ["  "]
            for c_x in range(plot_w):
                cj = min(ncols - 1, int(c_x * ncols / max(1, plot_w)))
                ht = cell_colors[rt][cj] if rt < len(cell_colors) and cj < len(cell_colors[rt]) else None
                hb = cell_colors[rb][cj] if rb < len(cell_colors) and cj < len(cell_colors[rb]) else None
                ct = hex_to_rgb(ht) if ht else bg_empty
                cb = hex_to_rgb(hb) if hb else bg_empty
                buf.append(f"{ansi_rgb_fg(*ct)}{ansi_rgb_bg(*cb)}▀")
            buf.append(rst)
            lines.append("".join(buf))
    else:
        shades = " ·░▒▓█"
        for r_c in range(avail_rows):
            ri = min(nrows - 1, int(r_c * nrows / max(1, avail_rows)))
            row_ch = []
            for c_x in range(plot_w):
                cj = min(ncols - 1, int(c_x * ncols / max(1, plot_w)))
                hc = cell_colors[ri][cj] if ri < len(cell_colors) and cj < len(cell_colors[ri]) else None
                if hc is None:
                    row_ch.append(" ")
                else:
                    lum = hex_luminance(hc)
                    row_ch.append(shades[max(1, min(len(shades) - 1, int(round(lum * (len(shades) - 1)))))])
            lines.append(("  " + "".join(row_ch))[:inner_w].ljust(inner_w))

    foot = f" matrix {nrows}×{ncols} ({cell.get('complex_mode', 'real') if is_complex else cell.get('cmap', 'viridis')})"[:inner_w]
    lines.append(f"{ansi_fg(cs['muted'], True)}{foot:<{inner_w}}{rst}" if ansi else f"{foot:<{inner_w}}")
    while len(lines) < inner_h:
        lines.append(" " * inner_w)
    return lines[:inner_h]


register_chart_renderers(
    "matrix",
    pillow=_render_matrix_pillow,
    svg=_render_matrix_svg,
    tui=_render_matrix_tui,
)
