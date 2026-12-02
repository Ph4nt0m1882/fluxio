"""Shared internal utilities & composition helpers for Fluxio chart modules.

Kept strictly as pure functions and lightweight helper classes (never an OOP base class)
to preserve the 3-level hierarchy (`Visual -> Family -> ConcreteChart`)."""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Sequence
from typing import Any

from ..icon import Icon
from ..theme import hex_to_rgb

VALID_ORIENTATIONS: dict[str, str] = {
    "v": "v",
    "vert": "v",
    "vertical": "v",
    "h": "h",
    "horiz": "h",
    "horizontal": "h",
}

VALID_SORT_ORDERS: dict[str, str | None] = {
    "none": None,
    "": None,
    "desc": "desc",
    "descending": "desc",
    "reverse": "desc",
    "asc": "asc",
    "ascending": "asc",
}


def is_scalar_number(obj: Any) -> bool:
    """Return True if `obj` is an `int` or `float` (excluding `bool`)."""
    return isinstance(obj, (int, float)) and not isinstance(obj, bool)


def to_float_list(seq: Any) -> list[float]:
    """Convert any sequence / array-like object into a flat `list[float]`."""
    if hasattr(seq, "tolist"):
        seq = seq.tolist()
    return [float(v) for v in seq]


def mix_hex(c1: str, c2: str, t: float) -> str:
    """Linearly interpolate between two `#rrggbb` colors with clamping `t in [0, 1]`."""
    r1, g1, b1 = hex_to_rgb(c1)
    r2, g2, b2 = hex_to_rgb(c2)
    u = max(0.0, min(1.0, float(t)))
    r = int(round(r1 + (r2 - r1) * u))
    g = int(round(g1 + (g2 - g1) * u))
    b = int(round(b1 + (b2 - b1) * u))
    return f"#{r:02x}{g:02x}{b:02x}"


def lighten_hex(hex_col: str, u: float) -> str:
    """Lighten a hex color toward `#ffffff` by fraction `u`."""
    return mix_hex(hex_col, "#ffffff", u)


def normalize_orientation(raw: str | None, default: str = "v") -> str:
    """Normalize chart orientation to `'v'` or `'h'`."""
    if raw is None:
        return default
    key = str(raw).strip().lower()
    if key in VALID_ORIENTATIONS:
        return VALID_ORIENTATIONS[key]
    raise ValueError(
        f"Invalid orientation {raw!r}. Expected 'v' ('vertical') or 'h' ('horizontal')."
    )


def normalize_sort_order(raw: str | bool | None) -> str | None:
    """Normalize sort order to `None`, `'desc'`, or `'asc'`."""
    if raw is None or raw is False:
        return None
    if raw is True:
        return "desc"
    key = str(raw).strip().lower()
    if key in VALID_SORT_ORDERS:
        return VALID_SORT_ORDERS[key]
    raise ValueError(f"Invalid sort {raw!r}. Expected None, 'desc', or 'asc'.")


def normalize_icon_ref(
    ic: Icon | str | None,
    icons_out: dict[str, Icon] | None = None,
) -> str | None:
    """Register an `fx.Icon` instance in `icons_out` and return its string ID."""
    if ic is None:
        return None
    if isinstance(ic, Icon):
        if icons_out is not None:
            icons_out[ic.id] = ic
        return ic.id
    s = str(ic).strip()
    if s.startswith("icon_"):
        return s
    raise TypeError(f"Expected an fx.Icon instance or None for `icon`, got {ic!r}.")


def expand_icon_refs(
    raw_ic: Any,
    n: int,
    default_ic: str | None,
    icons_out: dict[str, Icon] | None = None,
) -> list[str | None]:
    """Expand a scalar or sequence of `fx.Icon`s to length `n`."""
    if n <= 0:
        return []
    if raw_ic is None:
        return [default_ic] * n
    if isinstance(raw_ic, (Icon, str)):
        norm = normalize_icon_ref(raw_ic, icons_out)
        return [norm] * n
    seq = list(raw_ic)
    if not seq:
        return [default_ic] * n
    return [normalize_icon_ref(seq[i % len(seq)], icons_out) for i in range(n)]


def expand_palette_colors(
    color: str | Sequence[str] | None,
    n: int,
    cmap: str | None = None,
    sample_cmap_fn: Callable[[float, str], str] | None = None,
) -> list[str | None]:
    """Resolve `color` (`str`, sequence, `cmap`, or `None`) into a list of length `n`."""
    if n <= 0:
        return []
    if isinstance(color, str):
        return [color] * n
    if isinstance(color, Sequence) and color:
        pal = [str(c) for c in color]
        return [pal[i % len(pal)] for i in range(n)]
    if cmap is not None and sample_cmap_fn is not None:
        return [sample_cmap_fn(i / max(1, n - 1), cmap) for i in range(n)]
    return [None] * n


def merge_bound_hints(
    x0: float,
    x1: float,
    y0: float,
    y1: float,
    raw_thresholds: Sequence[Any] = (),
    compiled_thresholds: Sequence[Mapping[str, Any]] = (),
) -> tuple[float, float, float, float]:
    """Expand `(x0, x1, y0, y1)` using `Threshold` bound hints (both raw & compiled)."""
    for th in raw_thresholds:
        for hx, hy in th.bound_hints():
            if hx is not None and isinstance(hx, (int, float)) and abs(hx) < float("inf"):
                x0, x1 = min(x0, float(hx)), max(x1, float(hx))
            if hy is not None and isinstance(hy, (int, float)) and abs(hy) < float("inf"):
                y0, y1 = min(y0, float(hy)), max(y1, float(hy))
    for th_d in compiled_thresholds:
        for hx, hy in th_d.get("bound_hints") or ():
            if isinstance(hx, (int, float)) and abs(hx) < float("inf"):
                x0, x1 = min(x0, float(hx)), max(x1, float(hx))
            if isinstance(hy, (int, float)) and abs(hy) < float("inf"):
                y0, y1 = min(y0, float(hy)), max(y1, float(hy))
    return (x0, x1, y0, y1)


class DynamicSourceBuffer:
    """Reusable composition helper managing live `f(t)` callables and cached `Iterator` streams."""

    def __init__(self) -> None:
        self.fn_source: Callable[[float], Any] | None = None
        self.iter_source: Iterator[Any] | None = None
        self.iter_cache: list[Any] = []
        self.iter_exhausted: bool = False
        self.step_cursor: int = 0

    def bind_callable(self, fn: Callable[[float], Any]) -> None:
        self.fn_source = fn

    def bind_iterator(self, it: Iterator[Any]) -> None:
        self.iter_source = it
        self.iter_cache.clear()
        self.iter_exhausted = False
        self.step_cursor = 0

    @property
    def is_active(self) -> bool:
        return self.fn_source is not None or self.iter_source is not None

    def reset(self) -> None:
        self.step_cursor = 0

    def evaluate(self, t: float = 0.0, step_index: int | None = None) -> Any:
        if self.fn_source is not None:
            return self.fn_source(float(t))
        if self.iter_source is None:
            return None
        idx_s = self.step_cursor if step_index is None else max(0, int(step_index))
        if step_index is None:
            self.step_cursor += 1
        while len(self.iter_cache) <= idx_s and not self.iter_exhausted:
            try:
                self.iter_cache.append(next(self.iter_source))
            except StopIteration:
                self.iter_exhausted = True
                break
        return self.iter_cache[min(idx_s, len(self.iter_cache) - 1)] if self.iter_cache else []
