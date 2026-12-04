# Sparse — `fx.sparse()` & `Matrix.sparse`

`Sparse` (`Field2D`) is Fluxio's modern replacement for MATLAB/Matplotlib's `spy()`. It inspects the **non-zero sparsity pattern** of small or massive matrices with:

- **Adaptive Block-Density Aggregation** (`max_grid=96` default): matrices larger than `max_grid` are binned into density blocks (encoded by opacity and optional `cmap`) so `400×400` or `50 000×50 000` COO matrices render at 60 FPS with zero dense allocation.
- **Structural Diagnostics** (`show_stats=True`): displays `nnz`, `sparsity %`, and automatic structure classification (`"diagonal"`, `"tridiagonal"`, `"banded"`, `"upper_triangular"`, `"lower_triangular"`, `"sparse"`, `"dense"`, `"empty"`).
- **Marginal Density Spark-Bars** (`marginals=True`): right-side row density and bottom column density histograms reveal hub rows/columns and bottlenecks at a glance.
- **Pandas-Style `Matrix.sparse` Accessor**: inspect and visualize any `fx.Matrix` directly via `M.sparse.nnz`, `M.sparse.sparsity`, `M.sparse.bandwidth()`, `M.sparse.pattern()`, `M.sparse.to_coo()`, `M.sparse.to_csr()`, and `M.sparse.view()`.

![Sparse Gallery Preview](../assets/charts/sparse.png)

---

## Quick Start — `Matrix.sparse` Accessor

Every `fx.Matrix` exposes a zero-copy `.sparse` accessor (`MatrixSparseAccessor`) for structural diagnostics and one-line visualization:

```python
import fluxio as fx

# Build a tridiagonal 1D Laplacian matrix
n = 32
L = fx.Matrix.diag([2.0] * n)
for i in range(n - 1):
    L[i, i + 1] = -1.0
    L[i + 1, i] = -1.0

print(L.sparse.nnz)          # 94
print(L.sparse.sparsity)     # 0.9082... (90.8% zeros)
print(L.sparse.bandwidth())  # (1, 1) -> (kl, ku)
print(L.sparse.pattern())    # "tridiagonal"

# Convert to COO or CSR without SciPy
rows, cols, vals = L.sparse.to_coo()
indptr, indices, data = L.sparse.to_csr()

# Render directly via the accessor
L.sparse.view(color="#38bdf8", marginals=True, card_title="1D Laplacian").show()
```

---

## Standalone & Multi-Panel Dashboard (`fig.sparse`)

`fx.sparse()` and `fig.sparse()` accept:

1. An `fx.Matrix` instance.
2. A dense 2D Python list or NumPy array.
3. A `scipy.sparse`-like object (anything exposing `.tocoo()`).
4. A raw COO tuple `(rows, cols)` or `(rows, cols, values)` with `shape=(nrows, ncols)` — **no dense matrix is ever allocated**.

```python
import fluxio as fx

fig = fx.Figure(rows=1, cols=2, title="Sparsity Diagnostics")

# 1. From fx.Matrix
M = fx.Matrix.eye(24)
for i in range(23):
    M[i, i + 1] = 0.5
fig[0, 0].sparse(M, color="#38bdf8", card_title="Upper Bidiagonal")

# 2. From raw COO coordinates (zero dense allocation)
n = 300
rows = [i for i in range(n)] + [0] * n + [i for i in range(n)]
cols = [i for i in range(n)] + [i for i in range(n)] + [0] * n
fig[0, 1].sparse(
    (rows, cols),
    shape=(n, n),
    max_grid=64,
    color="#f43f5e",
    marginals=True,
    card_title="300×300 Arrowhead COO",
)

fig.show()
```

---

## Thresholding (`precision`) & Colormap Density (`cmap`)

- Set `precision=1e-2` to treat entries with `|x| <= precision` as structural zeros (ideal for inspecting pruned neural network weights or near-zero couplings).
- Pass `cmap="viridis"` (or `"plasma"`, `"magma"`, `"inferno"`, `"cividis"`, `"turbo"`) to map aggregated block densities through a perceptual colormap instead of monochrome opacity.

```python
import fluxio as fx

W = fx.Matrix.randn((48, 48), sigma=0.4, seed=7)
fx.sparse(
    W,
    precision=0.5,
    cmap="magma",
    marginals=True,
    card_title="Pruned Weights (|w| > 0.5)",
).show()
```

---

## Dynamic & Live Animations

Pass a callable `lambda t: ...` or a Python generator (`yield`) to animate sparsity evolution (e.g. iterative magnitude pruning or LU fill-in):

```python
import fluxio as fx

W = fx.Matrix.randn((32, 32), sigma=1.0, seed=42)

def prune_step(t: float):
    thresh = 0.2 + 1.8 * (t % 2.0) / 2.0
    return W.map(lambda v: v if abs(v) > thresh else 0.0)

fx.sparse(prune_step, color="#a855f7", card_title="Iterative Pruning").show()
```

---

## Key Parameters

| Parameter | Default | Description |
| :--- | :--- | :--- |
| `data` | *(required)* | `fx.Matrix`, dense 2D array, `.tocoo()` sparse object, `(rows, cols)` / `(rows, cols, values)` COO tuple, or callable/generator. |
| `shape` | `None` | Explicit `(nrows, ncols)` tuple (recommended for raw COO tuples). |
| `precision` | `0.0` | Threshold below which entries (`|x| <= precision`) are treated as zero. |
| `max_grid` | `96` | Maximum block grid resolution (`block_rows`, `block_cols`) before automatic density binning. |
| `color` | `None` | Accent color for monochrome density rendering (defaults to card accent). |
| `cmap` | `None` | Optional perceptual colormap (`"viridis"`, `"magma"`, `"plasma"`, ...) for block density. |
| `marginals` | `True` | Draw right-side row density and bottom column density spark-bars. |
| `show_stats` | `True` | Display diagnostic subtitle (`nnz · sparsity% · pattern`). |
| `show_grid` | `True` | Show subtle grid lines when the matrix is small enough (`<= 24×24`). |
| `square` | `True` | Preserve 1:1 square aspect ratio for matrix cells. |
| `no_bg` | `False` | Transparent background for Slidev decks and overlays. |
