"""TDD suite for `Sparse` (`Visual -> Field2D -> Sparse`) and `Matrix.sparse` Accessor."""

from __future__ import annotations

from pathlib import Path
from PIL import Image
import pytest

import fluxio as fx


def test_sparse_hierarchy_dense_precision_and_coo_inputs() -> None:
    # Diagonal + small noise below precision threshold
    mat = [
        [1.0, 1e-9, 0.0, 0.0],
        [0.0, 2.0, 0.0, 0.0],
        [0.0, 0.0, 3.0, 1e-10],
        [0.0, 0.0, 0.0, 4.0],
    ]
    sp = fx.Sparse(mat, precision=1e-6, card_title="Diagonal Pattern")
    assert isinstance(sp, fx.Visual)
    assert isinstance(sp, fx.Field2D)
    assert sp.kind == "sparse"
    assert sp.allow_3d is False

    spec = sp.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "sparse"
    assert cell["nrows"] == 4 and cell["ncols"] == 4
    assert cell["nnz"] == 4
    assert cell["density"] == pytest.approx(0.25)
    assert cell["sparsity"] == pytest.approx(0.75)
    assert cell["bandwidth"] == [0, 0]
    assert cell["pattern"] == "diagonal"

    # Large 400x400 tridiagonal COO input (no dense allocation!) -> auto block aggregation
    n = 400
    rows: list[int] = []
    cols: list[int] = []
    for i in range(n):
        rows.append(i)
        cols.append(i)
        if i + 1 < n:
            rows.extend([i, i + 1])
            cols.extend([i + 1, i])

    sp_big = fx.sparse((rows, cols), shape=(n, n), marginals=True, max_grid=64)
    c_big = sp_big.to_spec()["cells"][0]
    assert c_big["nrows"] == 400 and c_big["ncols"] == 400
    assert c_big["nnz"] == len(rows)
    assert c_big["pattern"] == "tridiagonal"
    assert c_big["bandwidth"] == [1, 1]
    assert c_big["block_rows"] <= 64 and c_big["block_cols"] <= 64
    assert len(c_big["blocks"]) > 0
    assert len(c_big["row_marginal"]) == c_big["block_rows"]
    assert len(c_big["col_marginal"]) == c_big["block_cols"]


def test_matrix_sparse_accessor_diagnostics_and_view(tmp_path: Path) -> None:
    # Upper-triangular 5x5 matrix
    raw = [[float(i + j + 1) if j >= i else 0.0 for j in range(5)] for i in range(5)]
    m = fx.Matrix(raw, card_title="Upper")

    assert m.sparse.nnz == 15
    assert m.sparse.density == pytest.approx(15 / 25)
    assert m.sparse.sparsity == pytest.approx(10 / 25)
    assert m.sparse.bandwidth() == (0, 4)
    assert m.sparse.pattern() == "upper_triangular"

    r_idx, c_idx, vals = m.sparse.to_coo()
    assert len(r_idx) == 15 and len(c_idx) == 15 and len(vals) == 15
    indptr, indices, data = m.sparse.to_csr()
    assert len(indptr) == 6 and indptr[-1] == 15 and len(indices) == 15 and len(data) == 15

    v = m.sparse.view(color="#10b981", marginals=True)
    assert isinstance(v, fx.Sparse)
    p_png = m.sparse.save(tmp_path / "accessor_sparse.png", scale=1.0)
    assert p_png.exists() and p_png.stat().st_size > 1500


def test_sparse_subplots_no_bg_and_all_exports(tmp_path: Path) -> None:
    # Block-diagonal 24x24 matrix
    n = 24
    bd = [[0.0] * n for _ in range(n)]
    for blk in range(0, n, 6):
        for i in range(blk, blk + 6):
            for j in range(blk, blk + 6):
                bd[i][j] = 1.0

    # Arrowhead 24x24 matrix
    arr = [[1.0 if (i == 0 or j == 0 or i == j) else 0.0 for j in range(n)] for i in range(n)]

    fig = fx.Figure(rows=1, cols=2, title="Sparse Structural Diagnostics", size=(920, 420))
    fig[0, 0].sparse(bd, color="#38bdf8", marginals=True, card_title="Block-Diagonal 24×24")
    fig[0, 1].sparse(arr, color="#a855f7", marginals=True, card_title="Arrowhead 24×24")

    p_png = fig.save(tmp_path / "sp.png", scale=1.0)
    p_nobg = fig.save(tmp_path / "sp_nobg.png", scale=1.0, no_bg=True)
    p_svg = fig.save(tmp_path / "sp.svg")
    p_html = fig.save(tmp_path / "sp.html")
    p_txt = fig.save(tmp_path / "sp.txt")

    assert p_png.exists() and p_png.stat().st_size > 2000
    assert p_svg.exists() and "<svg" in p_svg.read_text(encoding="utf-8")
    assert p_html.exists() and "sparse" in p_html.read_text(encoding="utf-8")
    assert p_txt.exists() and len(p_txt.read_text(encoding="utf-8").strip()) > 30
    with Image.open(p_nobg) as im:
        assert im.mode == "RGBA"
        assert im.getpixel((2, 2))[3] == 0


def test_sparse_dynamic_pruning_gif(tmp_path: Path) -> None:
    def pruning_mask(t: float):
        thresh = 0.2 + 0.6 * t
        return [
            [1.0 if ((i * 7 + j * 13) % 10) / 10.0 > thresh else 0.0 for j in range(12)]
            for i in range(12)
        ]

    sp = fx.sparse(pruning_mask, color="#f43f5e", size=(380, 320), fps=8)
    assert sp.is_dynamic is True
    p_gif = sp.save(tmp_path / "prune.gif", duration=0.5, fps=6, scale=0.5)
    assert p_gif.exists()
    with Image.open(p_gif) as gim:
        assert getattr(gim, "is_animated", False) is True
        assert getattr(gim, "n_frames", 0) >= 3
