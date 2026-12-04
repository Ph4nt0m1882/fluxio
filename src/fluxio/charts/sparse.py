"""Level-3 `Sparse(Field2D)` & `MatrixSparseAccessor` — structural sparsity diagnostic viewer."""

from __future__ import annotations

import html
import math
from collections.abc import Callable, Iterator, Mapping, Sequence
from pathlib import Path
from typing import TYPE_CHECKING, Any

from PIL import ImageDraw

from ..theme import MONOSPACE_STACK, hex_to_rgb, resolve_cell_style
from ._common import DynamicSourceBuffer, mix_hex
from ._field2d_render import ansi_fg, ansi_rgb_bg, ansi_rgb_fg
from .base import register_chart_renderers
from .families import Field2D, sample_field_colormap_hex
from .plot import _truncate_text_pillow

if TYPE_CHECKING:
    from .matrix import Matrix


def _extract_coo(
    raw: Any,
    *,
    shape: tuple[int, int] | None = None,
    precision: float = 0.0,
) -> tuple[int, int, list[int], list[int]]:
    """Extract `(nrows, ncols, row_indices, col_indices)` from Matrix, 2D array, scipy.sparse, or COO tuple."""
    from .matrix import Matrix

    tol = max(0.0, float(precision))

    # 1. scipy.sparse-like object exposing `.tocoo()`
    if hasattr(raw, "tocoo") and callable(raw.tocoo):
        coo = raw.tocoo()
        m, n = int(coo.shape[0]), int(coo.shape[1])
        r_out: list[int] = []
        c_out: list[int] = []
        for ri, ci, dv in zip(coo.row, coo.col, coo.data):
            if dv is not None and abs(dv) > tol:
                r_out.append(int(ri))
                c_out.append(int(ci))
        return m, n, r_out, c_out

    # 2. Raw COO tuple `(rows, cols)` or `(rows, cols, values)`
    if (
        isinstance(raw, tuple)
        and len(raw) in (2, 3)
        and isinstance(raw[0], Sequence)
        and isinstance(raw[1], Sequence)
        and (len(raw[0]) == 0 or not isinstance(raw[0][0], Sequence))
    ):
        r_in = [int(v) for v in raw[0]]
        c_in = [int(v) for v in raw[1]]
        if len(r_in) != len(c_in):
            raise ValueError("Sparse COO `(rows, cols)` sequences must have equal length.")
        if len(raw) == 3:
            vals = list(raw[2])
            if len(vals) != len(r_in):
                raise ValueError("Sparse COO `(rows, cols, values)` must have equal length.")
            keep = [i for i, v in enumerate(vals) if v is not None and abs(v) > tol]
            r_in = [r_in[i] for i in keep]
            c_in = [c_in[i] for i in keep]
        if shape is not None:
            m, n = max(1, int(shape[0])), max(1, int(shape[1]))
        else:
            m = (max(r_in) + 1) if r_in else 1
            n = (max(c_in) + 1) if c_in else 1
        return m, n, r_in, c_in

    # 3. Fluxio Matrix (fast flat scan!)
    if isinstance(raw, Matrix):
        flat, m, n = raw._get_flat_and_shape()
        r_out = []
        c_out = []
        for idx, v in enumerate(flat):
            if v is not None and abs(v) > tol:
                r_out.append(idx // n)
                c_out.append(idx % n)
        return m, n, r_out, c_out

    # 4. Dense 2D sequence / NumPy array
    if hasattr(raw, "tolist"):
        raw = raw.tolist()
    if not isinstance(raw, Sequence) or isinstance(raw, (str, bytes)) or len(raw) == 0:
        raise ValueError("Sparse expects a 2D array, fx.Matrix, scipy.sparse matrix, or COO `(rows, cols)`.")
    m = len(raw)
    n = len(raw[0])
    if n == 0:
        raise ValueError("Sparse matrix rows cannot be empty.")
    r_out = []
    c_out = []
    for i, row in enumerate(raw):
        for j, v in enumerate(row):
            if v is None:
                continue
            if isinstance(v, complex):
                if math.isfinite(v.real) and math.isfinite(v.imag) and abs(v) > tol:
                    r_out.append(i)
                    c_out.append(j)
            else:
                fv = float(v)
                if math.isfinite(fv) and abs(fv) > tol:
                    r_out.append(i)
                    c_out.append(j)
    return m, n, r_out, c_out


def _detect_sparse_pattern(
    nrows: int,
    ncols: int,
    nnz: int,
    kl: int,
    ku: int,
) -> str:
    if nnz == 0:
        return "empty"
    density = nnz / max(1, nrows * ncols)
    if nrows == ncols:
        if kl == 0 and ku == 0:
            return "diagonal"
        if kl <= 1 and ku <= 1:
            return "tridiagonal"
        if kl == 0 and ku > 0:
            return "upper_triangular"
        if ku == 0 and kl > 0:
            return "lower_triangular"
        if max(kl, ku) <= max(2, int(nrows * 0.15)):
            return "banded"
    if density >= 0.75:
        return "dense"
    return "sparse"


def _compile_sparse_stats_and_blocks(
    nrows: int,
    ncols: int,
    r_idx: list[int],
    c_idx: list[int],
    max_grid: int,
) -> dict[str, Any]:
    nnz = len(r_idx)
    total = max(1, nrows * ncols)
    density = nnz / total
    sparsity = 1.0 - density

    kl = 0
    ku = 0
    for r, c in zip(r_idx, c_idx):
        diff = r - c
        if diff > kl:
            kl = diff
        elif -diff > ku:
            ku = -diff

    pattern = _detect_sparse_pattern(nrows, ncols, nnz, kl, ku)

    mg = max(8, int(max_grid))
    b_rows = min(nrows, mg)
    b_cols = min(ncols, mg)

    # Aggregate into `(b_rows x b_cols)` density blocks
    counts: dict[tuple[int, int], int] = {}
    row_m = [0] * b_rows
    col_m = [0] * b_cols

    for r, c in zip(r_idx, c_idx):
        if not (0 <= r < nrows and 0 <= c < ncols):
            continue
        br = min(b_rows - 1, (r * b_rows) // nrows)
        bc = min(b_cols - 1, (c * b_cols) // ncols)
        counts[(br, bc)] = counts.get((br, bc), 0) + 1
        row_m[br] += 1
        col_m[bc] += 1

    cell_cap = max(1.0, (nrows / b_rows) * (ncols / b_cols))
    blocks = [
        [br, bc, cnt, round(min(1.0, cnt / cell_cap), 4)]
        for (br, bc), cnt in sorted(counts.items())
    ]

    max_rm = max(row_m) if row_m else 1
    max_cm = max(col_m) if col_m else 1
    row_marginal = [round(v / max(1, max_rm), 4) for v in row_m]
    col_marginal = [round(v / max(1, max_cm), 4) for v in col_m]

    return {
        "nrows": nrows,
        "ncols": ncols,
        "nnz": nnz,
        "density": round(density, 6),
        "sparsity": round(sparsity, 6),
        "bandwidth": [kl, ku],
        "pattern": pattern,
        "block_rows": b_rows,
        "block_cols": b_cols,
        "blocks": blocks,
        "row_marginal": row_marginal,
        "col_marginal": col_marginal,
    }


class MatrixSparseAccessor:
    """Pandas-style `.sparse` diagnostic & visualization accessor attached to `fx.Matrix`."""

    def __init__(self, matrix: Matrix) -> None:
        self._matrix = matrix

    def _coo_indices(self, precision: float = 0.0) -> tuple[int, int, list[int], list[int]]:
        return _extract_coo(self._matrix, precision=precision)

    @property
    def nnz(self) -> int:
        """Number of non-zero entries in this matrix."""
        _, _, r, _ = self._coo_indices(0.0)
        return len(r)

    @property
    def density(self) -> float:
        """Fraction of non-zero entries (`nnz / (nrows * ncols)`)."""
        m, n, r, _ = self._coo_indices(0.0)
        return len(r) / max(1, m * n)

    @property
    def sparsity(self) -> float:
        """Fraction of zero entries (`1.0 - density`)."""
        return 1.0 - self.density

    def bandwidth(self, precision: float = 0.0) -> tuple[int, int]:
        """Return `(lower_bandwidth, upper_bandwidth)` of non-zero entries."""
        _, _, r_idx, c_idx = self._coo_indices(precision)
        kl = ku = 0
        for r, c in zip(r_idx, c_idx):
            diff = r - c
            if diff > kl:
                kl = diff
            elif -diff > ku:
                ku = -diff
        return (kl, ku)

    def pattern(self, precision: float = 0.0) -> str:
        """Auto-detect structural matrix type (`diagonal`, `tridiagonal`, `banded`, `upper_triangular`, etc.)."""
        m, n, r_idx, c_idx = self._coo_indices(precision)
        kl, ku = self.bandwidth(precision)
        return _detect_sparse_pattern(m, n, len(r_idx), kl, ku)

    def to_coo(self, precision: float = 0.0) -> tuple[list[int], list[int], list[float | complex]]:
        """Export non-zero entries in Coordinate (COO) format `(rows, cols, values)`."""
        tol = max(0.0, float(precision))
        flat, _m, n = self._matrix._get_flat_and_shape()
        rows: list[int] = []
        cols: list[int] = []
        vals: list[float | complex] = []
        for idx, v in enumerate(flat):
            if v is not None and abs(v) > tol:
                rows.append(idx // n)
                cols.append(idx % n)
                vals.append(v)
        return rows, cols, vals

    def to_csr(self, precision: float = 0.0) -> tuple[list[int], list[int], list[float | complex]]:
        """Export non-zero entries in Compressed Sparse Row (CSR) format `(indptr, indices, data)`."""
        tol = max(0.0, float(precision))
        flat, m, n = self._matrix._get_flat_and_shape()
        indptr = [0]
        indices: list[int] = []
        data: list[float | complex] = []
        for i in range(m):
            row_off = i * n
            for j in range(n):
                v = flat[row_off + j]
                if v is not None and abs(v) > tol:
                    indices.append(j)
                    data.append(v)
            indptr.append(len(indices))
        return indptr, indices, data

    def view(
        self,
        *,
        precision: float = 0.0,
        color: str | None = None,
        cmap: str | None = None,
        marginals: bool = True,
        max_grid: int = 96,
        card_title: str = "",
        **kwargs: Any,
    ) -> Sparse:
        """Build a `Sparse` diagnostic visualization for this `Matrix`."""
        title = card_title or (f"{self._matrix.label} — Sparsity" if self._matrix.label else "")
        return Sparse(
            self._matrix,
            precision=precision,
            color=color,
            cmap=cmap,
            marginals=marginals,
            max_grid=max_grid,
            card_title=title,
            **kwargs,
        )

    def show(self, *, precision: float = 0.0, **kwargs: Any) -> str:
        """Open this matrix's sparsity pattern directly in an interactive Fluxio window."""
        return self.view(precision=precision, **kwargs).show()

    def save(
        self,
        path: str | Path,
        *,
        precision: float = 0.0,
        scale: float = 2.0,
        no_bg: bool = False,
        frameless: bool = False,
        **kwargs: Any,
    ) -> Path:
        """Export this matrix's sparsity pattern directly to `.png`, `.svg`, `.html`, `.json`, etc."""
        return self.view(precision=precision, **kwargs).save(
            path, scale=scale, no_bg=no_bg, frameless=frameless
        )


class Sparse(Field2D):
    """2D structural sparsity diagnostic visualization (`Visual -> Field2D -> Sparse`).

    Supports dense 2D arrays, `fx.Matrix`, `scipy.sparse` matrices, and raw COO `(rows, cols)` + `shape`
    without allocating dense storage, automatically aggregating large matrices into density-shaded blocks
    with optional row/column marginal density histograms and structural diagnostics (`nnz`, `sparsity %`,
    `bandwidth`, and auto-detected pattern).
    """

    kind: str = "sparse"

    def __init__(
        self,
        data: Any,
        *,
        shape: tuple[int, int] | None = None,
        precision: float = 0.0,
        color: str | None = None,
        cmap: str | None = None,
        marginals: bool = True,
        show_stats: bool = True,
        max_grid: int = 96,
        card_title: str = "",
        label: str = "",
        description: str = "",
        **figure_kwargs: Any,
    ) -> None:
        super().__init__(
            cmap=cmap or "viridis",
            colorbar=False,
            allow_3d=False,
            view="2d",
            grid=True,
            label=card_title or label,
            description=description,
            color=color,
            **figure_kwargs,
        )
        self.explicit_shape = (int(shape[0]), int(shape[1])) if shape is not None else None
        self.precision = max(0.0, float(precision))
        self.use_cmap = cmap is not None
        self.marginals = bool(marginals)
        self.show_stats = bool(show_stats)
        self.max_grid = max(8, int(max_grid))

        self._static_data: Any = None
        self._dyn_buf = DynamicSourceBuffer()
        if callable(data):
            self._dyn_buf.bind_callable(data)
        elif isinstance(data, Iterator):
            self._dyn_buf.bind_iterator(data)
        else:
            self._static_data = data

        self._compile_frame(t=0.0, step_index=0)

    @property
    def is_dynamic(self) -> bool:
        return self._dyn_buf.is_active

    def reset_cursor(self) -> None:
        self._dyn_buf.reset()

    def _compile_frame(self, t: float = 0.0, step_index: int | None = 0) -> dict[str, Any]:
        raw = self._dyn_buf.evaluate(t, step_index) if self._dyn_buf.is_active else self._static_data
        m, n, r_idx, c_idx = _extract_coo(raw, shape=self.explicit_shape, precision=self.precision)
        return _compile_sparse_stats_and_blocks(m, n, r_idx, c_idx, self.max_grid)

    def evaluate_tick_update(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> dict[str, Any]:
        fr = self._compile_frame(t=t, step_index=step_index)
        return {"id": self.id, "kind": "sparse", **fr}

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
            "kind": "sparse",
            "allow_3d": False,
            "view": "2d",
            "color": self.color,
            "use_cmap": self.use_cmap,
            "resolved_style": resolved,
            "marginals": self.marginals,
            "show_stats": self.show_stats,
            "precision": self.precision,
            **fr0,
            "frames": frames,
        }


def sparse(
    data: Any,
    *,
    shape: tuple[int, int] | None = None,
    precision: float = 0.0,
    color: str | None = None,
    cmap: str | None = None,
    marginals: bool = True,
    show_stats: bool = True,
    max_grid: int = 96,
    card_title: str = "",
    label: str = "",
    description: str = "",
    **figure_kwargs: Any,
) -> Sparse:
    """Create a standalone 2D `Sparse` structural sparsity diagnostic visualization."""
    return Sparse(
        data,
        shape=shape,
        precision=precision,
        color=color,
        cmap=cmap,
        marginals=marginals,
        show_stats=show_stats,
        max_grid=max_grid,
        card_title=card_title,
        label=label,
        description=description,
        **figure_kwargs,
    )


# ---------------------------------------------------------------------------
# Headless Pillow, Vector SVG & Terminal TUI Renderers
# ---------------------------------------------------------------------------


def _compute_sparse_layout(
    w: float,
    h: float,
    b_rows: int,
    b_cols: int,
    has_header: bool,
    marginals: bool,
    fscale: float,
    s: float,
) -> tuple[float, float, float, float, float, float]:
    """Return `(mx0, my0, cell_px, mw, mh, marg_px)`."""
    top_pad = (48.0 if has_header else 18.0) * fscale * s
    marg_px = (22.0 * fscale * s) if marginals else 0.0
    left_pad = 36.0 * fscale * s
    right_pad = 18.0 * s + (marg_px + 6.0 * s if marginals else 0.0)
    bot_pad = 18.0 * s + (marg_px + 6.0 * s if marginals else 0.0)
    avail_w = max(32.0 * s, w - left_pad - right_pad)
    avail_h = max(32.0 * s, h - top_pad - bot_pad)
    cell_px = min(avail_w / max(1, b_cols), avail_h / max(1, b_rows))
    mw = cell_px * b_cols
    mh = cell_px * b_rows
    mx0 = left_pad + (avail_w - mw) * 0.5
    my0 = top_pad + (avail_h - mh) * 0.5
    return mx0, my0, cell_px, mw, mh, marg_px


def _block_fill_hex(
    dens: float,
    base_col: str,
    use_cmap: bool,
    cmap_name: str,
) -> str:
    if use_cmap:
        return sample_field_colormap_hex(0.15 + 0.85 * dens, cmap_name)
    return mix_hex("#1e293b", base_col, 0.35 + 0.65 * (dens ** 0.65))


def _render_sparse_pillow(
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
    base_col = str(cell.get("color") or cs["accent"])
    use_cmap = bool(cell.get("use_cmap", False))
    cmap_name = str(cell.get("cmap", "viridis"))

    nrows = max(1, int(cell.get("nrows", 1)))
    ncols = max(1, int(cell.get("ncols", 1)))
    b_rows = max(1, int(cell.get("block_rows", nrows)))
    b_cols = max(1, int(cell.get("block_cols", ncols)))
    nnz = int(cell.get("nnz", 0))
    sparsity = float(cell.get("sparsity", 1.0))
    pattern = str(cell.get("pattern", "sparse"))
    blocks = cell.get("blocks") or []
    row_m = cell.get("row_marginal") or []
    col_m = cell.get("col_marginal") or []
    marginals = bool(cell.get("marginals", True))
    show_stats = bool(cell.get("show_stats", True))

    f_hdr = load_font(int(round(13.0 * fs * s)), bold=True, mono=is_mono)
    f_stat = load_font(max(8, int(round(8.8 * fs * s))), bold=True, mono=True)
    f_tick = load_font(max(8, int(round(8.8 * fs * s))), bold=False, mono=True)

    label = str(cell.get("label", "")).strip()
    if label:
        fit = _truncate_text_pillow(tdraw, label, f_hdr, cw - 36.0 * s)
        tdraw.text((18.0 * s, 11.0 * fs * s), fit, fill=rgba(txt_hex, txt_op), font=f_hdr, anchor="lt")
    if show_stats:
        stat_str = f"nnz={nnz} · {sparsity * 100:.1f}% sparse · {pattern}"
        stat_y = (28.0 if label else 12.0) * fs * s
        tdraw.text((18.0 * s, stat_y), _truncate_text_pillow(tdraw, stat_str, f_stat, cw - 36.0 * s), fill=rgba(base_col, 0.92), font=f_stat, anchor="lt")

    mx0, my0, cell_px, mw, mh, marg_px = _compute_sparse_layout(
        float(cw), float(ch), b_rows, b_cols, bool(label or show_stats), marginals, fs, s
    )

    if not cs.get("no_bg"):
        tdraw.rectangle([mx0, my0, mx0 + mw, my0 + mh], fill=rgba("#090d16" if not is_rev else str(cs["reverse_ink"]), 0.36 if not is_rev else 0.08))

    # Subtle diagonal guide for square matrices
    if nrows == ncols:
        tdraw.line([(mx0, my0), (mx0 + mw, my0 + mh)], fill=rgba(ink_hex, 0.16), width=max(1, int(round(0.9 * s))))

    pad_in = max(0.0, cell_px * 0.08) if cell_px >= 6.0 * s else 0.0
    for br, bc, _cnt, dens in blocks:
        x0 = mx0 + bc * cell_px + pad_in
        y0 = my0 + br * cell_px + pad_in
        x1 = mx0 + (bc + 1) * cell_px - pad_in
        y1 = my0 + (br + 1) * cell_px - pad_in
        col_hex = _block_fill_hex(float(dens), base_col, use_cmap, cmap_name)
        tdraw.rectangle([x0, y0, max(x0 + 1.0, x1), max(y0 + 1.0, y1)], fill=rgba(col_hex, 0.96))

    tdraw.rectangle([mx0, my0, mx0 + mw, my0 + mh], outline=rgba(ink_hex, 0.45), width=max(1, int(round(1.2 * s))))

    # Corner index ticks (0 .. nrows-1 / ncols-1)
    tdraw.text((mx0 - 5.0 * s, my0 + 2.0 * s), "0", fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rt")
    tdraw.text((mx0 - 5.0 * s, my0 + mh - 2.0 * s), str(nrows - 1), fill=rgba(ink_hex, ink_op), font=f_tick, anchor="rb")
    tdraw.text((mx0 + mw, my0 - 4.0 * s), f"{nrows}×{ncols}", fill=rgba(ink_hex, ink_op * 0.85), font=f_tick, anchor="rb")

    # Optional row & column density marginals
    if marginals and marg_px > 4.0:
        rx0 = mx0 + mw + 6.0 * s
        for i, frac in enumerate(row_m):
            if frac <= 0.0:
                continue
            y0 = my0 + i * cell_px
            y1 = my0 + (i + 1) * cell_px
            bw = max(1.0, float(frac) * marg_px)
            tdraw.rectangle([rx0, y0, rx0 + bw, max(y0 + 1.0, y1 - 0.3)], fill=rgba(base_col, 0.62))
        by0 = my0 + mh + 6.0 * s
        for j, frac in enumerate(col_m):
            if frac <= 0.0:
                continue
            x0 = mx0 + j * cell_px
            x1 = mx0 + (j + 1) * cell_px
            bh = max(1.0, float(frac) * marg_px)
            tdraw.rectangle([x0, by0, max(x0 + 1.0, x1 - 0.3), by0 + bh], fill=rgba(base_col, 0.62))


def _render_sparse_svg(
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
    base_col = str(cell.get("color") or cs["accent"])
    use_cmap = bool(cell.get("use_cmap", False))
    cmap_name = str(cell.get("cmap", "viridis"))
    fam = html.escape(MONOSPACE_STACK if is_mono else cs["font"], quote=True)

    nrows = max(1, int(cell.get("nrows", 1)))
    ncols = max(1, int(cell.get("ncols", 1)))
    b_rows = max(1, int(cell.get("block_rows", nrows)))
    b_cols = max(1, int(cell.get("block_cols", ncols)))
    nnz = int(cell.get("nnz", 0))
    sparsity = float(cell.get("sparsity", 1.0))
    pattern = str(cell.get("pattern", "sparse"))
    blocks = cell.get("blocks") or []
    row_m = cell.get("row_marginal") or []
    col_m = cell.get("col_marginal") or []
    marginals = bool(cell.get("marginals", True))
    show_stats = bool(cell.get("show_stats", True))

    out: list[str] = []
    label = str(cell.get("label", "")).strip()
    if label:
        out.append(
            f'  <text x="{rx + 18.0:.1f}" y="{ry + 22.0 * fs:.1f}" fill="{txt_hex}" '
            f'font-family="{fam}" font-size="{13.0 * fs:.1f}" font-weight="700">{html.escape(label)}</text>'
        )
    if show_stats:
        stat_str = f"nnz={nnz} · {sparsity * 100:.1f}% sparse · {pattern}"
        sy = ry + (37.0 if label else 21.0) * fs
        out.append(
            f'  <text x="{rx + 18.0:.1f}" y="{sy:.1f}" fill="{base_col}" '
            f'font-family="ui-monospace, monospace" font-size="{8.8 * fs:.1f}" font-weight="700">{html.escape(stat_str)}</text>'
        )

    lmx0, lmy0, cell_px, mw, mh, marg_px = _compute_sparse_layout(
        rw, rh, b_rows, b_cols, bool(label or show_stats), marginals, fs, 1.0
    )
    mx0, my0 = rx + lmx0, ry + lmy0
    if not cs.get("no_bg"):
        out.append(f'  <rect x="{mx0:.2f}" y="{my0:.2f}" width="{mw:.2f}" height="{mh:.2f}" fill="#090d16" fill-opacity="0.36" />')
    if nrows == ncols:
        out.append(f'  <line x1="{mx0:.1f}" y1="{my0:.1f}" x2="{mx0 + mw:.1f}" y2="{my0 + mh:.1f}" stroke="{ink_hex}" stroke-opacity="0.18" stroke-width="0.9" />')

    pad_in = max(0.0, cell_px * 0.08) if cell_px >= 6.0 else 0.0
    for br, bc, _cnt, dens in blocks:
        x0 = mx0 + bc * cell_px + pad_in
        y0 = my0 + br * cell_px + pad_in
        bw = max(0.8, cell_px - pad_in * 2.0)
        col_hex = _block_fill_hex(float(dens), base_col, use_cmap, cmap_name)
        out.append(f'  <rect x="{x0:.2f}" y="{y0:.2f}" width="{bw:.2f}" height="{bw:.2f}" fill="{col_hex}" fill-opacity="0.96" />')

    out.append(f'  <rect x="{mx0:.2f}" y="{my0:.2f}" width="{mw:.2f}" height="{mh:.2f}" fill="none" stroke="{ink_hex}" stroke-opacity="0.45" stroke-width="1.2" />')
    if marginals and marg_px > 4.0:
        rx0 = mx0 + mw + 6.0
        for i, frac in enumerate(row_m):
            if frac > 0.0:
                out.append(f'  <rect x="{rx0:.1f}" y="{my0 + i * cell_px:.2f}" width="{max(1.0, float(frac) * marg_px):.1f}" height="{max(0.8, cell_px - 0.3):.2f}" fill="{base_col}" fill-opacity="0.62" />')
        by0 = my0 + mh + 6.0
        for j, frac in enumerate(col_m):
            if frac > 0.0:
                out.append(f'  <rect x="{mx0 + j * cell_px:.2f}" y="{by0:.1f}" width="{max(0.8, cell_px - 0.3):.2f}" height="{max(1.0, float(frac) * marg_px):.1f}" fill="{base_col}" fill-opacity="0.62" />')
    return out


def _render_sparse_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    _colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    ansi = bool(helpers.get("ansi", True))
    cs = cell.get("resolved_style") or {"text": "#f8fafc", "muted": "#94a3b8", "accent": "#38bdf8"}
    rst = "\x1b[0m" if ansi else ""
    base_col = str(cell.get("color") or cs.get("accent", "#38bdf8"))
    nrows = max(1, int(cell.get("nrows", 1)))
    ncols = max(1, int(cell.get("ncols", 1)))
    b_rows = max(1, int(cell.get("block_rows", nrows)))
    b_cols = max(1, int(cell.get("block_cols", ncols)))
    nnz = int(cell.get("nnz", 0))
    sparsity = float(cell.get("sparsity", 1.0))
    pattern = str(cell.get("pattern", "sparse"))
    bmap = {(int(br), int(bc)): float(dens) for br, bc, _cnt, dens in (cell.get("blocks") or ())}

    lines: list[str] = []
    label = str(cell.get("label", "")).strip()
    if label:
        hdr = f" {label} [{nrows}×{ncols}]"[:inner_w]
        lines.append(f"{ansi_fg(cs['text'], True, bold=True)}{hdr:<{inner_w}}{rst}" if ansi else f"{hdr:<{inner_w}}")

    avail_rows = max(2, inner_h - len(lines) - 1)
    plot_w = max(6, min(inner_w - 4, avail_rows * 2))
    bg_empty = (12, 17, 29)
    fg_rgb = hex_to_rgb(base_col)

    if ansi:
        pix_h = avail_rows * 2
        for r_c in range(avail_rows):
            rt = min(b_rows - 1, int((r_c * 2) * b_rows / max(1, pix_h)))
            rb = min(b_rows - 1, int((r_c * 2 + 1) * b_rows / max(1, pix_h)))
            buf = ["  "]
            for c_x in range(plot_w):
                cj = min(b_cols - 1, int(c_x * b_cols / max(1, plot_w)))
                ct = fg_rgb if (rt, cj) in bmap else bg_empty
                cb = fg_rgb if (rb, cj) in bmap else bg_empty
                buf.append(f"{ansi_rgb_fg(*ct)}{ansi_rgb_bg(*cb)}▀")
            buf.append(rst)
            lines.append("".join(buf))
    else:
        for r_c in range(avail_rows):
            ri = min(b_rows - 1, int(r_c * b_rows / max(1, avail_rows)))
            row_ch = [
                "█" if (ri, min(b_cols - 1, int(c_x * b_cols / max(1, plot_w)))) in bmap else "·"
                for c_x in range(plot_w)
            ]
            lines.append(("  " + "".join(row_ch))[:inner_w].ljust(inner_w))

    foot = f" nnz={nnz} ({sparsity * 100:.1f}% sparse) · {pattern}"[:inner_w]
    lines.append(f"{ansi_fg(cs['muted'], True)}{foot:<{inner_w}}{rst}" if ansi else f"{foot:<{inner_w}}")
    while len(lines) < inner_h:
        lines.append(" " * inner_w)
    return lines[:inner_h]


register_chart_renderers(
    "sparse",
    pillow=_render_sparse_pillow,
    svg=_render_sparse_svg,
    tui=_render_sparse_tui,
)
