"""Shared nonlinear & custom axis-scale engine for `Axis2D` charts.

Supports:
- `"linear"` (default)
- `"log"` / `"log10"`, `"log2"` (doubling steps), `"ln"`, or `("log", base)`
- `"symlog"` / `("symlog", linthresh)` (symmetric log handling 0 and negatives)
- `"sqrt"` (square-root scale)
- Explicit strictly-increasing numeric sequence `[1, 2, 4, 8, 16, 32]` (equal visual spacing per term)
- Arbitrary monotone Python callable `f(v)` compiled to a JSON-serializable LUT (`{"type": "lut", ...}`)
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from .families import compute_axis_ticks, format_tick_number

_SUPERSCRIPTS = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")


def normalize_axis_scale(scale: Any) -> dict[str, Any]:
    """Normalize a user-provided `xscale`/`yscale` argument into a canonical dict spec.

    Note: for Python callables, returns `{"type": "callable", "_fn": scale}` which must be
    compiled into a JSON-serializable `"lut"` spec via `compile_axis_scale(spec, lo, hi)`.
    """
    if scale is None:
        return {"type": "linear"}
    if isinstance(scale, Mapping):
        stype = str(scale.get("type", "linear")).strip().lower()
        if stype == "linear":
            return {"type": "linear"}
        if stype == "log":
            base = float(scale.get("base", 10.0))
            if not math.isfinite(base) or base <= 1.0:
                raise ValueError(f"Log scale base must be > 1, got {base!r}.")
            return {"type": "log", "base": round(base, 6)}
        if stype == "symlog":
            lt = float(scale.get("linthresh", 1.0))
            base = float(scale.get("base", 10.0))
            if lt <= 0 or base <= 1.0:
                raise ValueError("symlog requires linthresh > 0 and base > 1.")
            return {"type": "symlog", "linthresh": round(lt, 6), "base": round(base, 6)}
        if stype == "sqrt":
            return {"type": "sqrt"}
        if stype == "sequence":
            ticks = [float(v) for v in (scale.get("ticks") or ())]
            return _validate_sequence_scale(ticks)
        if stype == "lut":
            return dict(scale)
        raise ValueError(f"Unsupported axis scale type {stype!r}.")

    if isinstance(scale, str):
        key = scale.strip().lower()
        if key in ("", "linear", "lin"):
            return {"type": "linear"}
        if key in ("log", "log10"):
            return {"type": "log", "base": 10.0}
        if key == "log2":
            return {"type": "log", "base": 2.0}
        if key in ("ln", "loge"):
            return {"type": "log", "base": round(math.e, 6)}
        if key == "symlog":
            return {"type": "symlog", "linthresh": 1.0, "base": 10.0}
        if key == "sqrt":
            return {"type": "sqrt"}
        raise ValueError(
            f"Unsupported scale {scale!r}. Expected 'linear', 'log', 'log2', 'ln', 'symlog', 'sqrt', "
            f"a ('log', base) tuple, a strictly increasing sequence of ticks, or a monotone callable."
        )

    if callable(scale):
        return {"type": "callable", "_fn": scale}

    if isinstance(scale, tuple) and len(scale) >= 2 and isinstance(scale[0], str):
        head = scale[0].strip().lower()
        if head == "log":
            base = float(scale[1])
            if not math.isfinite(base) or base <= 1.0:
                raise ValueError(f"Log scale base must be > 1, got {base!r}.")
            return {"type": "log", "base": round(base, 6)}
        if head == "symlog":
            lt = float(scale[1])
            base = float(scale[2]) if len(scale) >= 3 else 10.0
            if lt <= 0 or base <= 1.0:
                raise ValueError("symlog requires linthresh > 0 and base > 1.")
            return {"type": "symlog", "linthresh": round(lt, 6), "base": round(base, 6)}

    if hasattr(scale, "tolist"):
        scale = scale.tolist()
    if isinstance(scale, Sequence) and not isinstance(scale, (str, bytes)):
        ticks = [float(v) for v in scale]
        return _validate_sequence_scale(ticks)

    raise ValueError(f"Unsupported axis scale specification: {scale!r}.")


def _validate_sequence_scale(ticks: list[float]) -> dict[str, Any]:
    if len(ticks) < 2:
        raise ValueError("Sequence axis scale requires at least 2 strictly increasing values.")
    for i in range(len(ticks)):
        if not math.isfinite(ticks[i]):
            raise ValueError("Sequence axis scale values must be finite.")
        if i > 0 and ticks[i] <= ticks[i - 1]:
            raise ValueError("Sequence axis scale values must be strictly increasing.")
    return {"type": "sequence", "ticks": [round(v, 6) for v in ticks]}


def scale_name_str(spec: Mapping[str, Any]) -> str:
    """Short string name for legacy `xscale`/`yscale` field."""
    st = str(spec.get("type", "linear"))
    if st == "log":
        base = float(spec.get("base", 10.0))
        if abs(base - 2.0) < 1e-4:
            return "log2"
        return "log"
    if st in ("linear", "symlog", "sqrt", "sequence", "lut"):
        return st
    return "custom"


def compile_axis_scale(spec: Mapping[str, Any], lo: float, hi: float) -> dict[str, Any]:
    """Ensure a scale spec is 100% JSON-serializable (compiling callables into a 128-pt LUT)."""
    st = str(spec.get("type", "linear"))
    if st != "callable":
        return {k: v for k, v in spec.items() if not str(k).startswith("_")}

    fn: Callable[[float], float] = spec["_fn"]
    if not math.isfinite(lo) or not math.isfinite(hi) or hi <= lo:
        lo, hi = 0.0, 1.0
    n_pts = 128
    domain: list[float] = []
    mapped: list[float] = []
    for i in range(n_pts):
        x = lo + (hi - lo) * (i / (n_pts - 1))
        try:
            y = float(fn(x))
        except Exception:
            continue
        if math.isfinite(y):
            domain.append(round(x, 6))
            mapped.append(round(y, 6))
    if len(domain) < 2 or abs(mapped[-1] - mapped[0]) < 1e-12:
        return {"type": "linear"}
    ticks = [round(t, 6) for t in compute_axis_ticks(lo, hi, 5) if lo - 1e-6 <= t <= hi + 1e-6]
    return {"type": "lut", "domain": domain, "mapped": mapped, "ticks": ticks}


def _interp_piecewise(x: float, xs: Sequence[float], ys: Sequence[float]) -> float:
    n = len(xs)
    if n == 0:
        return x
    if n == 1:
        return float(ys[0])
    if x <= xs[0]:
        dx = float(xs[1]) - float(xs[0])
        slope = (float(ys[1]) - float(ys[0])) / dx if abs(dx) > 1e-12 else 0.0
        return float(ys[0]) + slope * (x - float(xs[0]))
    if x >= xs[-1]:
        dx = float(xs[-1]) - float(xs[-2])
        slope = (float(ys[-1]) - float(ys[-2])) / dx if abs(dx) > 1e-12 else 0.0
        return float(ys[-1]) + slope * (x - float(xs[-1]))
    lo, hi = 0, n - 1
    while lo + 1 < hi:
        mid = (lo + hi) >> 1
        if xs[mid] <= x:
            lo = mid
        else:
            hi = mid
    x0, x1 = float(xs[lo]), float(xs[hi])
    y0, y1 = float(ys[lo]), float(ys[hi])
    frac = (x - x0) / (x1 - x0) if abs(x1 - x0) > 1e-12 else 0.0
    return y0 + frac * (y1 - y0)


def transform_scale_value(v: float, spec: Mapping[str, Any] | None) -> float | None:
    """Transform a data coordinate `v` into linear screen-mapping space."""
    if not math.isfinite(v):
        return None
    if not spec or spec.get("type", "linear") == "linear":
        return v
    st = str(spec.get("type", "linear"))
    if st == "log":
        if v <= 0.0:
            return None
        base = float(spec.get("base", 10.0))
        return math.log(v) / math.log(max(1.0001, base))
    if st == "symlog":
        lt = max(1e-12, float(spec.get("linthresh", 1.0)))
        base = max(1.0001, float(spec.get("base", 10.0)))
        av = abs(v)
        if av <= lt:
            return v / lt
        sgn = 1.0 if v >= 0.0 else -1.0
        return sgn * (1.0 + math.log(av / lt) / math.log(base))
    if st == "sqrt":
        if v < 0.0:
            return None
        return math.sqrt(v)
    if st == "sequence":
        ticks = spec.get("ticks") or ()
        if len(ticks) < 2:
            return v
        idx_ys = [float(i) for i in range(len(ticks))]
        return _interp_piecewise(v, ticks, idx_ys)
    if st == "lut":
        dom = spec.get("domain") or ()
        mp = spec.get("mapped") or ()
        if len(dom) < 2 or len(dom) != len(mp):
            return v
        return _interp_piecewise(v, dom, mp)
    if st == "callable" and "_fn" in spec:
        try:
            res = float(spec["_fn"](v))
            return res if math.isfinite(res) else None
        except Exception:
            return None
    return v


def scale_fraction(v: float, lo: float, hi: float, spec: Mapping[str, Any] | None) -> float | None:
    """Map data coordinate `v` to normalized axis fraction `[0, 1]` under `spec`."""
    tv = transform_scale_value(v, spec)
    if tv is None:
        return None
    t0 = transform_scale_value(lo, spec)
    t1 = transform_scale_value(hi, spec)
    if t0 is None or t1 is None:
        return (v - lo) / max(1e-12, hi - lo)
    span = t1 - t0
    if abs(span) < 1e-12:
        return 0.5
    return (tv - t0) / span


def format_scale_tick(val: float, spec: Mapping[str, Any] | None) -> str:
    """Format tick label cleanly for log10, log2, symlog, sequence, or linear scales."""
    if not spec or spec.get("type", "linear") == "linear":
        return format_tick_number(val)
    st = str(spec.get("type", "linear"))
    if st == "log":
        base = float(spec.get("base", 10.0))
        if val > 0.0 and abs(base - 10.0) < 1e-4:
            exp_f = math.log10(val)
            exp_i = int(round(exp_f))
            if abs(exp_f - exp_i) < 1e-4:
                if -2 <= exp_i <= 4:
                    return format_tick_number(10.0 ** exp_i)
                return f"10{str(exp_i).translate(_SUPERSCRIPTS)}"
        if val > 0.0 and abs(base - 2.0) < 1e-4:
            exp_f = math.log2(val)
            exp_i = int(round(exp_f))
            if abs(exp_f - exp_i) < 1e-4 and 0 <= exp_i <= 14:
                return str(1 << exp_i)
    return format_tick_number(val)


def compute_scale_ticks(
    lo: float,
    hi: float,
    max_ticks: int = 5,
    spec: Mapping[str, Any] | None = None,
    step: float | None = None,
) -> tuple[list[float], list[float]]:
    """Return `(major_ticks, minor_ticks)` in data coordinates for `spec` over `[lo, hi]`."""
    if not spec or spec.get("type", "linear") == "linear":
        eps = (hi - lo) * 1e-6
        maj = [t for t in compute_axis_ticks(lo, hi, max_ticks, step=step) if lo - eps <= t <= hi + eps]
        return maj, []

    st = str(spec.get("type", "linear"))
    if st == "log":
        base = max(1.0001, float(spec.get("base", 10.0)))
        eff_lo = max(1e-12, lo)
        eff_hi = max(eff_lo * base, hi)
        k0 = int(math.floor(math.log(eff_lo) / math.log(base) + 1e-9))
        k1 = int(math.ceil(math.log(eff_hi) / math.log(base) - 1e-9))
        all_k = list(range(k0, k1 + 1))
        stride = max(1, int(math.ceil(len(all_k) / max(2, max_ticks + 1))))
        major = [base ** k for k in all_k[::stride] if eff_lo * 0.999 <= base ** k <= eff_hi * 1.001]
        if len(major) < 2:
            major = [base ** k for k in all_k if eff_lo * 0.999 <= base ** k <= eff_hi * 1.001]
        minor: list[float] = []
        if abs(base - 10.0) < 1e-4 and len(all_k) <= 6:
            for k in range(k0 - 1, k1 + 1):
                p = 10.0 ** k
                for m in range(2, 10):
                    mv = m * p
                    if eff_lo < mv < eff_hi:
                        minor.append(mv)
        return major, minor

    if st == "sequence":
        ticks = [float(v) for v in (spec.get("ticks") or ()) if lo - 1e-6 <= float(v) <= hi + 1e-6]
        if len(ticks) > max_ticks + 3:
            stride = max(1, int(math.ceil(len(ticks) / max(2, max_ticks + 2))))
            ticks = ticks[::stride]
        return ticks, []

    if st == "symlog":
        lt = max(1e-12, float(spec.get("linthresh", 1.0)))
        base = max(1.0001, float(spec.get("base", 10.0)))
        pts: list[float] = []
        if lo <= 0.0 <= hi:
            pts.append(0.0)
        max_abs = max(abs(lo), abs(hi))
        if max_abs >= lt:
            k_max = int(math.ceil(math.log(max_abs / lt) / math.log(base)))
            stride = max(1, int(math.ceil((k_max + 1) / 3)))
            for k in range(0, k_max + 1, stride):
                v = lt * (base ** k)
                if lo <= v <= hi:
                    pts.append(v)
                if lo <= -v <= hi:
                    pts.append(-v)
        pts = sorted(set(pts))
        return pts, []

    # sqrt / lut: pick nice ticks across [lo, hi]
    eps = (hi - lo) * 1e-6
    maj = [t for t in compute_axis_ticks(lo, hi, max_ticks, step=step) if lo - eps <= t <= hi + eps]
    return maj, []
