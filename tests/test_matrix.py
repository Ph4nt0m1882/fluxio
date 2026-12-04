"""TDD suite for `Matrix` (`Visual -> Field2D -> Matrix`) — visual rendering, complex domain coloring & matrix algebra."""

from __future__ import annotations

import cmath
import math
from pathlib import Path
from PIL import Image
import pytest

import fluxio as fx


def test_matrix_hierarchy_real_and_algebraic_operations() -> None:
    a = fx.Matrix([[1.0, 2.0], [3.0, 4.0]], labels=["x", "y"], card_title="A")
    assert isinstance(a, fx.Visual)
    assert isinstance(a, fx.Field2D)
    assert a.kind == "matrix"
    assert a.allow_3d is False
    assert a.shape == (2, 2)
    assert a[0, 1] == pytest.approx(2.0)

    # Item mutation updates matrix in-place
    a[0, 1] = 5.0
    assert a[0, 1] == pytest.approx(5.0)
    a[0, 1] = 2.0

    # Transpose, scalar mul, add, sub, matmul, trace, det, inv, norm
    assert a.T.to_list() == [[1.0, 3.0], [2.0, 4.0]]
    assert (a * 2.0).to_list() == [[2.0, 4.0], [6.0, 8.0]]
    assert (2.0 * a).to_list() == [[2.0, 4.0], [6.0, 8.0]]
    eye = fx.Matrix.eye(2)
    assert (a + eye).to_list() == [[2.0, 2.0], [3.0, 5.0]]
    assert (a - eye).to_list() == [[0.0, 2.0], [3.0, 3.0]]
    assert (a @ eye).to_list() == [[1.0, 2.0], [3.0, 4.0]]
    assert a.trace() == pytest.approx(5.0)
    assert a.det() == pytest.approx(-2.0)
    assert a.norm() == pytest.approx(math.sqrt(30.0))

    inv_a = a.inv()
    prod = a @ inv_a
    assert prod[0, 0] == pytest.approx(1.0, abs=1e-9)
    assert prod[0, 1] == pytest.approx(0.0, abs=1e-9)
    assert prod[1, 0] == pytest.approx(0.0, abs=1e-9)
    assert prod[1, 1] == pytest.approx(1.0, abs=1e-9)

    # Constructors
    assert fx.Matrix.zeros(2, 3).shape == (2, 3)
    assert fx.Matrix.ones(2, 2).to_list() == [[1.0, 1.0], [1.0, 1.0]]
    assert fx.Matrix.diag([2.0, 5.0]).to_list() == [[2.0, 0.0], [0.0, 5.0]]


def test_matrix_complex_domain_coloring_hermitian_and_dft() -> None:
    dft = fx.Matrix.dft(4)
    assert dft.shape == (4, 4)
    assert dft.is_complex is True
    # DFT normalized matrix is unitary: F @ F.H == I
    unit_check = dft @ dft.H
    assert abs(unit_check[0, 0] - 1.0) < 1e-9
    assert abs(unit_check[0, 1]) < 1e-9
    assert abs(unit_check[2, 2] - 1.0) < 1e-9

    spec = dft.to_spec()
    cell = spec["cells"][0]
    assert cell["kind"] == "matrix"
    assert cell["is_complex"] is True
    assert cell["complex_mode"] == "phase_mag"
    assert cell["allow_3d"] is False
    assert len(cell["real_values"]) == 4
    assert len(cell["imag_values"]) == 4
    assert len(cell["cell_colors"]) == 4 and len(cell["cell_colors"][0]) == 4
    assert cell["cell_colors"][0][0].startswith("#")

    # Complex mode switch ("phase", "magnitude", "real", "imag")
    m_mag = fx.matrix([[1 + 1j, -2j], [3.0, 0.0]], complex_mode="magnitude")
    cm = m_mag.to_spec()["cells"][0]
    assert cm["complex_mode"] == "magnitude"
    assert cm["vmax"] == pytest.approx(3.0)

    with pytest.raises(ValueError):
        fx.matrix([[1.0]], complex_mode="invalid")
    with pytest.raises(ValueError):
        fx.matrix([[1.0]], triangle="diagonal_only")


def test_matrix_triangle_center_annotations_subplots_and_all_exports(tmp_path: Path) -> None:
    corr = [
        [1.00, 0.82, -0.45, 0.12],
        [0.82, 1.00, -0.30, 0.55],
        [-0.45, -0.30, 1.00, -0.78],
        [0.12, 0.55, -0.78, 1.00],
    ]
    fig = fx.Figure(rows=1, cols=2, title="Matrix — Real Correlation & Complex DFT", size=(920, 420))
    fig[0, 0].matrix(
        corr,
        labels=["CPU", "RAM", "Lat", "Err"],
        cmap="coolwarm",
        center=0.0,
        triangle="lower",
        annotate=".2f",
        card_title="Lower Correlation Matrix",
    )
    fig[0, 1].matrix(
        fx.Matrix.dft(6),
        complex_mode="phase_mag",
        annotate=False,
        card_title="6×6 Complex DFT (Domain Coloring)",
    )

    spec = fig.to_spec()
    c0 = spec["cells"][0]
    assert c0["vmin"] == pytest.approx(-1.0)
    assert c0["vmax"] == pytest.approx(1.0)
    assert c0["real_values"][0][1] is None  # upper triangle masked out!
    assert c0["real_values"][1][0] == pytest.approx(0.82)

    p_png = fig.save(tmp_path / "mat.png", scale=1.0)
    p_nobg = fig.save(tmp_path / "mat_nobg.png", scale=1.0, no_bg=True)
    p_svg = fig.save(tmp_path / "mat.svg")
    p_html = fig.save(tmp_path / "mat.html")
    p_txt = fig.save(tmp_path / "mat.txt")

    assert p_png.exists() and p_png.stat().st_size > 2000
    assert p_svg.exists() and "<svg" in p_svg.read_text(encoding="utf-8")
    assert p_html.exists() and "matrix" in p_html.read_text(encoding="utf-8")
    assert p_txt.exists() and len(p_txt.read_text(encoding="utf-8").strip()) > 30
    with Image.open(p_nobg) as im:
        assert im.mode == "RGBA"
        assert im.getpixel((2, 2))[3] == 0


def test_matrix_dynamic_callable_gif(tmp_path: Path) -> None:
    def evolving_mat(t: float):
        return [
            [cmath.exp(1j * (i * 0.8 + j * 0.6 + t * 3.0)) for j in range(4)]
            for i in range(4)
        ]

    m = fx.matrix(evolving_mat, size=(380, 320), fps=8)
    assert m.is_dynamic is True
    p_gif = m.save(tmp_path / "mat_anim.gif", duration=0.5, fps=6, scale=0.5)
    assert p_gif.exists()
    with Image.open(p_gif) as gim:
        assert getattr(gim, "is_animated", False) is True
        assert getattr(gim, "n_frames", 0) >= 3


def test_matrix_constructors_predicates_slicing_and_boolean_masking() -> None:
    import copy

    # Constructors & metadata
    f = fx.Matrix.full((2, 3), 7.5)
    assert f.shape == (2, 3) and f.ndim == 2 and f.numel == 6 and len(f) == 2
    assert f.to_list() == [[7.5, 7.5, 7.5], [7.5, 7.5, 7.5]]

    flat_m = fx.Matrix.from_flat([1, 2, 3, 4, 5, 6], (2, 3))
    assert flat_m.flatten() == [1.0, 2.0, 3.0, 4.0, 5.0, 6.0]
    assert flat_m.reshape(3, -1).shape == (3, 2)
    assert fx.Matrix([[42.0]]).squeeze() == pytest.approx(42.0)

    r1 = fx.Matrix.random((3, 3), low=-1.0, high=1.0, seed=7)
    r2 = fx.Matrix.randn((3, 3), mu=0.0, sigma=1.0, seed=7)
    assert r1.shape == (3, 3) and r2.shape == (3, 3)
    assert all(-1.0 <= v <= 1.0 for v in r1.flatten())

    # Predicates
    eye3 = fx.Matrix.identity(3)
    assert eye3.is_square() and eye3.is_symmetric() and eye3.is_diagonal()
    assert eye3.is_orthogonal() and eye3.is_upper_triangular() and eye3.is_lower_triangular()

    # Copy isolation
    c = copy.deepcopy(flat_m)
    c[0, 0] = 99.0
    assert flat_m[0, 0] == pytest.approx(1.0)

    # Slicing, get_row/get_col/diagonal/submatrix/hstack/vstack
    sub = flat_m[:, 1:3]
    assert isinstance(sub, fx.Matrix) and sub.to_list() == [[2.0, 3.0], [5.0, 6.0]]
    assert flat_m.get_row(1) == [4.0, 5.0, 6.0]
    assert flat_m.get_col(0) == [1.0, 4.0]
    assert eye3.diagonal() == [1.0, 1.0, 1.0]
    assert eye3.submatrix(1, 1).to_list() == [[1.0, 0.0], [0.0, 1.0]]

    hs = fx.Matrix.hstack(fx.Matrix.eye(2), fx.Matrix.ones(2, 1))
    assert hs.shape == (2, 3)
    vs = fx.Matrix.vstack(fx.Matrix.ones(1, 2), fx.Matrix.zeros(2, 2))
    assert vs.shape == (3, 2)

    # Boolean masking: m[m < 0] = 0
    signed = fx.Matrix([[-2.0, 3.0], [4.0, -5.0]])
    mask = signed < 0
    assert mask.any() and not mask.all()
    assert signed[mask] == [-2.0, -5.0]
    signed[mask] = 0.0
    assert signed.to_list() == [[0.0, 3.0], [4.0, 0.0]]

    # Elementary row operations
    e_op = fx.Matrix([[1.0, 2.0], [3.0, 4.0]])
    e_op.swap_rows(0, 1).scale_row(0, 2.0).add_scaled_row(1, 0, -0.5)
    assert e_op.get_row(0) == [6.0, 8.0]
    assert e_op.get_row(1) == [-2.0, -2.0]


def test_matrix_arithmetic_decompositions_reductions_and_numpy_interop() -> None:
    a = fx.Matrix([[4.0, 2.0], [2.0, 3.0]])
    b = fx.Matrix([[1.0, 2.0], [3.0, 4.0]])

    # Hadamard *, power **, abs, in-place, floor div
    assert (a * b).to_list() == [[4.0, 4.0], [6.0, 12.0]]
    assert (a ** 0).allclose(fx.Matrix.eye(2))
    assert (a ** 2).allclose(a @ a)
    assert (a ** -1).allclose(a.inv())
    assert abs(fx.Matrix([[-3.0, 4.0]])).to_list() == [[3.0, 4.0]]

    # LU, RREF, solve, rank, pinv, QR, Cholesky, norms
    p, l_mat, u_mat = a.lu()
    assert (p @ a).allclose(l_mat @ u_mat)
    assert a.rref().allclose(fx.Matrix.eye(2))
    assert a.rank() == 2

    rhs = fx.Matrix([[8.0], [7.0]])
    sol = a.solve(rhs)
    assert (a @ sol).allclose(rhs)

    q, r = a.qr()
    assert (q @ r).allclose(a)
    assert (q.T @ q).allclose(fx.Matrix.eye(2))

    chol = a.cholesky()
    assert (chol @ chol.T).allclose(a)

    rect = fx.Matrix([[1.0, 0.0], [0.0, 2.0], [0.0, 0.0]])
    pi = rect.pinv()
    assert (pi @ rect).allclose(fx.Matrix.eye(2))

    assert a.norm("fro") == pytest.approx(math.sqrt(16 + 4 + 4 + 9))
    assert a.norm(1) == pytest.approx(6.0)
    assert a.norm("inf") == pytest.approx(6.0)

    # Axis reductions & functional transforms
    m = fx.Matrix([[1.0, 2.0, 3.0], [4.0, 5.0, 6.0]])
    assert m.sum() == pytest.approx(21.0)
    assert m.sum(axis=0) == [5.0, 7.0, 9.0]
    assert m.sum(axis=1) == [6.0, 15.0]
    assert m.prod() == pytest.approx(720.0)
    assert m.mean() == pytest.approx(3.5)
    assert m.min() == pytest.approx(1.0) and m.max() == pytest.approx(6.0)
    assert m.argmin() == (0, 0) and m.argmax() == (1, 2)
    assert m.std() > 0.0 and m.var() == pytest.approx(m.std() ** 2)
    assert m.clip(2.0, 5.0).to_list() == [[2.0, 2.0, 3.0], [4.0, 5.0, 5.0]]
    assert m.map(lambda x: x * 10.0).to_list() == [[10.0, 20.0, 30.0], [40.0, 50.0, 60.0]]
    assert fx.Matrix([[1.234, 5.678]]).round(1).to_list() == [[1.2, 5.7]]

    # Optional NumPy __array__ + from_numpy interop (when numpy is installed)
    assert hasattr(a, "__array__")
    try:
        import numpy as np  # type: ignore[import-not-found]
    except ImportError:
        np = None
    if np is not None:
        arr = np.asarray(a)
        assert arr.shape == (2, 2)
        assert fx.Matrix.from_numpy(arr).allclose(a)

