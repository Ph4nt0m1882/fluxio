"""Pure-Python real & complex linear algebra decompositions for `fx.Matrix` (zero external dependencies)."""

from __future__ import annotations

import cmath
import math
from typing import Any

Scalar = float | complex


def matmul_flat(
    a: list[Scalar],
    m: int,
    k: int,
    b: list[Scalar],
    n: int,
) -> list[Scalar]:
    out: list[Scalar] = [0.0] * (m * n)
    for i in range(m):
        row_off = i * k
        out_off = i * n
        for p in range(k):
            av = a[row_off + p]
            if av == 0:
                continue
            b_off = p * n
            for j in range(n):
                out[out_off + j] += av * b[b_off + j]
    return out


def lu_decompose(
    flat: list[Scalar],
    n: int,
) -> tuple[list[Scalar], list[Scalar], list[Scalar], int]:
    """Partial-pivoting LU decomposition `P @ A = L @ U` returning `(P, L, U, swap_count)`."""
    u = list(flat)
    l_mat: list[Scalar] = [1.0 if i == j else 0.0 for i in range(n) for j in range(n)]
    perm = list(range(n))
    swaps = 0

    for col in range(n):
        piv = max(range(col, n), key=lambda r: abs(u[r * n + col]))
        if piv != col:
            perm[col], perm[piv] = perm[piv], perm[col]
            swaps += 1
            for j in range(n):
                u[col * n + j], u[piv * n + j] = u[piv * n + j], u[col * n + j]
            for j in range(col):
                l_mat[col * n + j], l_mat[piv * n + j] = l_mat[piv * n + j], l_mat[col * n + j]

        pv = u[col * n + col]
        if abs(pv) < 1e-14:
            continue
        for r in range(col + 1, n):
            fac = u[r * n + col] / pv
            l_mat[r * n + col] = fac
            u[r * n + col] = 0.0
            for j in range(col + 1, n):
                u[r * n + j] -= fac * u[col * n + j]

    p_mat: list[Scalar] = [1.0 if j == perm[i] else 0.0 for i in range(n) for j in range(n)]
    return p_mat, l_mat, u, swaps


def solve_lu_flat(
    a_flat: list[Scalar],
    n: int,
    b_flat: list[Scalar],
    nb: int,
) -> list[Scalar]:
    """Solve `A @ X = B` for `(n x n)` `A` and `(n x nb)` `B` using partial-pivoting LU."""
    p_mat, l_mat, u_mat, _ = lu_decompose(a_flat, n)
    # Apply P to B -> PB
    pb = matmul_flat(p_mat, n, n, b_flat, nb)

    # Forward substitution: L @ Y = PB
    y: list[Scalar] = [0.0] * (n * nb)
    for col_b in range(nb):
        for i in range(n):
            acc: Scalar = pb[i * nb + col_b]
            for k in range(i):
                acc -= l_mat[i * n + k] * y[k * nb + col_b]
            y[i * nb + col_b] = acc

    # Back substitution: U @ X = Y
    x: list[Scalar] = [0.0] * (n * nb)
    for col_b in range(nb):
        for i in range(n - 1, -1, -1):
            pv = u_mat[i * n + i]
            if abs(pv) < 1e-12:
                raise ValueError("Matrix is singular; system cannot be solved uniquely.")
            acc = y[i * nb + col_b]
            for k in range(i + 1, n):
                acc -= u_mat[i * n + k] * x[k * nb + col_b]
            x[i * nb + col_b] = acc / pv
    return x


def rref_flat(
    flat: list[Scalar],
    m: int,
    n: int,
    tol: float = 1e-10,
) -> tuple[list[Scalar], int]:
    """Compute Reduced Row Echelon Form `(rref_flat, rank)` for an `(m x n)` matrix."""
    a = list(flat)
    lead = 0
    rank = 0
    for r in range(m):
        if lead >= n:
            break
        i = r
        while abs(a[i * n + lead]) <= tol:
            i += 1
            if i == m:
                i = r
                lead += 1
                if lead == n:
                    break
        if lead >= n:
            break
        if i != r:
            for j in range(n):
                a[r * n + j], a[i * n + j] = a[i * n + j], a[r * n + j]
        pv = a[r * n + lead]
        if abs(pv) > tol:
            rank += 1
            for j in range(n):
                a[r * n + j] /= pv
            for k in range(m):
                if k == r:
                    continue
                fac = a[k * n + lead]
                if abs(fac) > tol:
                    for j in range(n):
                        a[k * n + j] -= fac * a[r * n + j]
        lead += 1
    # Clean near-zero floating noise
    for idx, v in enumerate(a):
        if abs(v) <= tol * 0.1:
            a[idx] = 0.0
    return a, rank


def qr_mgs_flat(
    flat: list[Scalar],
    m: int,
    n: int,
) -> tuple[list[Scalar], list[Scalar]]:
    """Reduced Modified Gram-Schmidt QR decomposition `A = Q @ R` (`Q` is `m x k`, `R` is `k x n`, `k = min(m, n)`)."""
    k = min(m, n)
    q_cols: list[list[Scalar]] = []
    r_flat: list[Scalar] = [0.0] * (k * n)

    for j in range(n):
        v = [flat[i * n + j] for i in range(m)]
        for i in range(min(j, k)):
            qi = q_cols[i]
            dot: Scalar = sum((qi[p].conjugate() if isinstance(qi[p], complex) else qi[p]) * v[p] for p in range(m))
            r_flat[i * n + j] = dot
            v = [v[p] - dot * qi[p] for p in range(m)]
        if j < k:
            nrm = math.sqrt(sum(abs(x) ** 2 for x in v))
            r_flat[j * n + j] = nrm
            if nrm > 1e-13:
                q_cols.append([x / nrm for x in v])
            else:
                q_cols.append([0.0] * m)

    q_flat: list[Scalar] = [q_cols[j][i] for i in range(m) for j in range(k)]
    return q_flat, r_flat


def cholesky_flat(flat: list[Scalar], n: int) -> list[Scalar]:
    """Lower-triangular Cholesky factor `L` such that `L @ L.H == A` for SPD / HPD matrices."""
    l_mat: list[Scalar] = [0.0] * (n * n)
    for i in range(n):
        for j in range(i + 1):
            acc: Scalar = flat[i * n + j]
            for k in range(j):
                ljk = l_mat[j * n + k]
                acc -= l_mat[i * n + k] * (ljk.conjugate() if isinstance(ljk, complex) else ljk)
            if i == j:
                re_val = acc.real if isinstance(acc, complex) else float(acc)
                if re_val <= 1e-14 or (isinstance(acc, complex) and abs(acc.imag) > 1e-8):
                    raise ValueError("Matrix is not symmetric/Hermitian positive-definite for Cholesky.")
                l_mat[i * n + j] = math.sqrt(re_val)
            else:
                l_mat[i * n + j] = acc / l_mat[j * n + j]
    return l_mat


def conj_transpose_flat(flat: list[Scalar], m: int, n: int) -> list[Scalar]:
    out: list[Scalar] = [0.0] * (m * n)
    for i in range(m):
        for j in range(n):
            v = flat[i * n + j]
            out[j * m + i] = v.conjugate() if isinstance(v, complex) else v
    return out


def pinv_flat(flat: list[Scalar], m: int, n: int, tol: float = 1e-10) -> list[Scalar]:
    """Moore-Penrose pseudoinverse `A^+` (`n x m`) via full-rank normal equations or damped Tikhonov fallback."""
    ah = conj_transpose_flat(flat, m, n)
    if m >= n:
        gram = matmul_flat(ah, n, m, flat, n)
        try:
            return solve_lu_flat(gram, n, ah, m)
        except ValueError:
            # Rank-deficient fallback: tiny ridge regularization
            reg = [gram[i * n + j] + (tol if i == j else 0.0) for i in range(n) for j in range(n)]
            return solve_lu_flat(reg, n, ah, m)
    else:
        gram = matmul_flat(flat, m, n, ah, m)
        try:
            inv_g = solve_lu_flat(gram, m, [1.0 if i == j else 0.0 for i in range(m) for j in range(m)], m)
        except ValueError:
            reg = [gram[i * m + j] + (tol if i == j else 0.0) for i in range(m) for j in range(m)]
            inv_g = solve_lu_flat(reg, m, [1.0 if i == j else 0.0 for i in range(m) for j in range(m)], m)
        return matmul_flat(ah, n, m, inv_g, m)


def norm_flat(flat: list[Scalar], m: int, n: int, ord_val: Any = "fro") -> float:
    if ord_val in ("fro", None):
        return math.sqrt(sum(abs(v) ** 2 for v in flat))
    if ord_val == 1:
        return max(
            (sum(abs(flat[i * n + j]) for i in range(m)) for j in range(n)),
            default=0.0,
        )
    if ord_val in ("inf", float("inf")):
        return max(
            (sum(abs(flat[i * n + j]) for j in range(n)) for i in range(m)),
            default=0.0,
        )
    raise ValueError(f"Unsupported matrix norm ord={ord_val!r}. Expected 'fro', 1, or 'inf'.")
