# `Matrix` — 2D Real & Complex Algebraic Matrices (`fx.Matrix` / `fx.matrix` / `fig.matrix()`)

**OOP Hierarchy**: `Visual` → `Field2D` → **`Matrix`** *(strictly 2D)*

Direct algebraic matrix visualization **and** first-class manipulable matrix object with zero extra imports:

- **Pure Linear-Algebra Layout**:
  - Top-left origin (`row 0` at top, `col 0` at left), square cells (`aspect="equal"`), column labels on **top**, and row labels on the **left**.
  - `labels=[...]` shorthand for square matrices (correlation, confusion, covariance, adjacency) or separate `row_labels=[...]` + `col_labels=[...]`.
  - `triangle="full" | "lower" | "upper"`, `diagonal=True | False`, `center=0.0` (symmetric diverging scale), and `annotate="auto" | True | False | ".2f"`.
- **Native Complex Matrices & Domain Coloring (`complex` / `np.complex128`)**:
  - `complex_mode="phase_mag" | "magnitude" | "phase" | "real" | "imag"` (defaults to `"phase_mag"` HLS domain coloring where hue encodes phase $\arg(z) \in (-\pi, \pi]$ and lightness encodes magnitude $|z|$).
  - Hovering any complex cell displays `z = a + bj`, `|z|`, and `arg(z)°`.
- **Built-In Matrix Algebra — All 6 Bricks (Zero Extra Imports, Flat 1D Storage & NumPy `__array__` Interop)**:
  - **Constructors & Introspection**: `zeros`, `ones`, `full`, `eye` / `identity`, `diag`, `dft`, `random`, `randn`, `from_flat`, `from_numpy`, `hstack`, `vstack`; `.shape`, `.ndim`, `.numel`, `.T`, `.H`, `.copy()`; predicates `is_square`, `is_symmetric`, `is_hermitian`, `is_diagonal`, `is_orthogonal`, `is_unitary`, `is_upper_triangular`, `is_lower_triangular`, `allclose`.
  - **Polymorphic Indexing, Slicing & Geometry**: `M[i, j]`, `M[1:3, :]`, boolean masks (`M[M < 0] = 0`), `reshape(r, c)`, `flatten()`, `squeeze()`, `get_row(i)`, `get_col(j)`, `diagonal(offset=0)`, `submatrix(r, c)`, elementary row ops (`swap_rows`, `scale_row`, `add_scaled_row`).
  - **Complete Arithmetic & Comparisons**: elementwise `+`, `-`, `*` (Hadamard or scalar), `/`, `//`, `-M`, `abs(M)`, in-place `+=`/`-=`/`*=`/`/=`/`@=`, matrix product `@`, fast square power `**`, and `<`, `<=`, `>`, `>=`, `.eq()`, `.ne()`.
  - **Linear Algebra & Decompositions**: `lu()` ($PA = LU$), `rref()`, `rank()`, `solve(b)`, `det()`, `inv()`, `pinv()` (Moore–Penrose), `qr()` (Modified Gram–Schmidt), `cholesky()`, `trace()`, `norm("fro" | 1 | "inf")`.
  - **Axis Reductions & Functional Transforms**: `sum`, `prod`, `mean`, `var`, `std`, `min`, `max`, `argmin`, `argmax`, `any`, `all` (with `axis=None | 0 | 1`), plus `map(fn)` / `apply(fn)`, `clip(lo, hi)`, and `round(ndigits)`.

![Matrix Preview](../assets/charts/matrix.png){ .fx-chart-preview }

## Signatures

```python
# 1. Standalone Matrix (also supports algebraic operations!)
fx.Matrix(
    data: Sequence[Sequence[float | complex | None]] | Matrix | Callable | Iterator,
    *,
    labels: Sequence[str] | None = None,
    row_labels: Sequence[str] | None = None,
    col_labels: Sequence[str] | None = None,
    cmap: str = "viridis",
    vmin: float | None = None,
    vmax: float | None = None,
    center: float | None = None,
    complex_mode: str = "phase_mag",   # "phase_mag" | "magnitude" | "phase" | "real" | "imag"
    triangle: str = "full",            # "full" | "lower" | "upper"
    diagonal: bool = True,
    annotate: bool | str = "auto",     # "auto" (<= 10x10) | True | False | ".2f"
    grid: bool = True,
    colorbar: bool = True,
    colorbar_label: str = "",
    unit: str = "",
    precision: int | None = None,
    card_title: str = "",
    title: str = "",
    size: tuple[int, int] = (720, 440),
    theme: str = "dark",
)

# Functional alias & Figure / SubplotSlot methods:
fx.matrix(data, *, labels=None, cmap="viridis", ...) -> Matrix
fig.matrix(data, *, labels=None, cmap="viridis", row=None, col=None, ...) -> Matrix
```

## Examples

### 1. Native Matrix Algebra + Complex Domain Coloring (Zero NumPy Needed)

```python
import fluxio as fx

F = fx.Matrix.dft(8)          # 8x8 unitary complex DFT matrix
I_check = F @ F.H             # Hermitian verification: F @ F.H == I
print("det(F) =", F.det(), "trace(I) =", I_check.trace())
F.show()
```

### 2. Lower-Triangle Correlation Matrix + Complex DFT Side-by-Side (`fig.matrix()`)

```python
import fluxio as fx

corr = [
    [1.00, 0.82, -0.45, 0.12],
    [0.82, 1.00, -0.30, 0.55],
    [-0.45, -0.30, 1.00, -0.78],
    [0.12, 0.55, -0.78, 1.00],
]
fig = fx.Figure(rows=1, cols=2, title="Real Correlation & Complex DFT", size=(920, 420))
fig[0, 0].matrix(corr, labels=["CPU", "RAM", "Lat", "Err"], cmap="coolwarm", center=0.0, triangle="lower", annotate=".2f")
fig[0, 1].matrix(fx.Matrix.dft(8), complex_mode="phase_mag", annotate=False, card_title="8×8 Complex DFT")
fig.save("matrix_demo.png")
```
