"""Fluxio `Tex` (`Scene` family) — zero-dependency mathematical equation & proof renderer."""

from __future__ import annotations

import html
import math
import re
from collections.abc import Callable, Iterator, Sequence
from typing import Any

from functools import lru_cache
from pathlib import Path
from PIL import ImageDraw, ImageFont

from ._common import DynamicSourceBuffer
from .base import register_chart_renderers
from .braille import _ansi_fg
from .families import Scene

TexSource = (
    str
    | Sequence[str]
    | Callable[[float], str | Sequence[str]]
    | Iterator[str | Sequence[str]]
)

# ---------------------------------------------------------------------------
# Zero-dependency LaTeX math symbol tables & recursive-descent AST parser
# ---------------------------------------------------------------------------

_TEX_SYMBOLS: dict[str, str] = {
    # Lowercase Greek
    "alpha": "α", "beta": "β", "gamma": "γ", "delta": "δ",
    "epsilon": "ϵ", "varepsilon": "ε", "zeta": "ζ", "eta": "η",
    "theta": "θ", "vartheta": "ϑ", "iota": "ι", "kappa": "κ",
    "lambda": "λ", "mu": "μ", "nu": "ν", "xi": "ξ",
    "pi": "π", "varpi": "ϖ", "rho": "ρ", "varrho": "ϱ",
    "sigma": "σ", "varsigma": "ς", "tau": "τ", "upsilon": "υ",
    "phi": "ϕ", "varphi": "φ", "chi": "χ", "psi": "ψ", "omega": "ω",
    # Uppercase Greek
    "Gamma": "Γ", "Delta": "Δ", "Theta": "Θ", "Lambda": "Λ",
    "Xi": "Ξ", "Pi": "Π", "Sigma": "Σ", "Upsilon": "Υ",
    "Phi": "Φ", "Psi": "Ψ", "Omega": "Ω",
    # Relations, arrows & logic
    "infty": "∞", "partial": "∂", "nabla": "∇", "hbar": "ℏ", "ell": "ℓ",
    "pm": "±", "mp": "∓", "cdot": "·", "times": "×", "div": "÷", "ast": "∗",
    "star": "⋆", "circ": "∘", "bullet": "•", "oplus": "⊕", "otimes": "⊗",
    "leq": "≤", "le": "≤", "geq": "≥", "ge": "≥", "neq": "≠", "ne": "≠",
    "approx": "≈", "equiv": "≡", "sim": "∼", "simeq": "≃", "cong": "≅",
    "propto": "∝", "ll": "≪", "gg": "≫", "perp": "⊥", "parallel": "∥",
    "to": "→", "rightarrow": "→", "leftarrow": "←", "leftrightarrow": "↔",
    "Rightarrow": "⟹", "implies": "⟹", "Leftarrow": "⟸",
    "Leftrightarrow": "⟺", "iff": "⟺", "mapsto": "↦",
    "uparrow": "↑", "downarrow": "↓",
    "forall": "∀", "exists": "∃", "nexists": "∄",
    "in": "∈", "notin": "∉", "ni": "∋",
    "subset": "⊂", "subseteq": "⊆", "supset": "⊃", "supseteq": "⊇",
    "cup": "∪", "cap": "∩", "setminus": "∖", "emptyset": "∅", "varnothing": "∅",
    "land": "∧", "wedge": "∧", "lor": "∨", "vee": "∨", "lnot": "¬", "neg": "¬",
    "therefore": "∴", "because": "∵",
    "dots": "…", "ldots": "…", "cdots": "⋯", "vdots": "⋮", "ddots": "⋱",
    "angle": "∠", "triangle": "△", "square": "□", "prime": "′",
    "langle": "⟨", "rangle": "⟩", "lfloor": "⌊", "rfloor": "⌋",
    "lceil": "⌈", "rceil": "⌉",
    "{": "{", "}": "}", "|": "‖", "%": "%", "_": "_", "&": "&", "#": "#", "$": "$",
}

_BIG_OPS: dict[str, str] = {
    "sum": "∑", "prod": "∏", "coprod": "∐",
    "int": "∫", "iint": "∬", "iiint": "∭", "oint": "∮",
    "bigcup": "⋃", "bigcap": "⋂", "bigoplus": "⨁", "bigotimes": "⨂",
}

_LIMIT_OPS: set[str] = {"lim", "limsup", "liminf", "sup", "inf", "max", "min", "argmax", "argmin"}

_UPRIGHT_OPS: set[str] = {
    "sin", "cos", "tan", "cot", "sec", "csc",
    "arcsin", "arccos", "arctan", "sinh", "cosh", "tanh",
    "log", "ln", "exp", "det", "dim", "ker", "gcd", "deg", "Pr", "mod", "bmod",
}

_BINARY_SPACING_SYMS: set[str] = {
    "+", "-", "=", "<", ">", "≤", "≥", "≠", "≈", "≡", "∼", "≃", "≅", "∝",
    "±", "∓", "·", "×", "÷", "→", "←", "↔", "⟹", "⟸", "⟺", "↦",
    "∈", "∉", "⊂", "⊆", "⊃", "⊇", "∪", "∩", "∖", "∧", "∨", "⊕", "⊗",
}

_BLACKBOARD: dict[str, str] = {
    "R": "ℝ", "N": "ℕ", "Z": "ℤ", "Q": "ℚ", "C": "ℂ",
    "E": "𝔼", "P": "ℙ", "H": "ℍ", "F": "𝔽", "K": "𝕂",
}

_SPACES: dict[str, float] = {
    ",": 0.22,
    ":": 0.30,
    ";": 0.38,
    " ": 0.35,
    "!": -0.14,
    "quad": 1.0,
    "qquad": 2.0,
}

_ACCENTS: set[str] = {
    "vec", "hat", "widehat", "bar", "overline", "underline", "tilde", "widetilde", "dot", "ddot",
}

_MATRIX_DELIMS: dict[str, tuple[str, str]] = {
    "pmatrix": ("(", ")"),
    "bmatrix": ("[", "]"),
    "vmatrix": ("|", "|"),
    "Vmatrix": ("‖", "‖"),
    "Bmatrix": ("{", "}"),
    "matrix": ("", ""),
    "cases": ("{", ""),
}


_SUPERSCRIPT_MAP: dict[str, str] = {
    "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
    "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
    "⁺": "+", "⁻": "-",
}


def _normalize_unicode_math_str(raw: str) -> str:
    out: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch in _SUPERSCRIPT_MAP:
            sup: list[str] = []
            while i < n and raw[i] in _SUPERSCRIPT_MAP:
                sup.append(_SUPERSCRIPT_MAP[raw[i]])
                i += 1
            out.append(f"^{{{''.join(sup)}}}")
            continue
        out.append(ch)
        i += 1
    return "".join(out)


def strip_tex_delimiters(raw: str) -> str:
    """Remove outer `$ ... $`, `$$ ... $$`, `\\[ ... \\]`, or `\\( ... \\)` wrappers and normalize Unicode superscripts."""
    s = _normalize_unicode_math_str(str(raw).strip())
    if s.startswith("$$") and s.endswith("$$") and len(s) >= 4:
        return s[2:-2].strip()
    if s.startswith("$") and s.endswith("$") and len(s) >= 2 and s.count("$") == 2:
        return s[1:-1].strip()
    if s.startswith(r"\[") and s.endswith(r"\]") and len(s) >= 4:
        return s[2:-2].strip()
    if s.startswith(r"\(") and s.endswith(r"\)") and len(s) >= 4:
        return s[2:-2].strip()
    return s


def _split_top_level_lines(raw: str) -> list[str]:
    """Split a single TeX string on newlines or top-level `\\\\` (ignoring inside `\\begin{...}`)."""
    s = strip_tex_delimiters(raw)
    if not s:
        return [""]
    out: list[str] = []
    buf: list[str] = []
    env_depth = 0
    i = 0
    n = len(s)
    while i < n:
        if s.startswith(r"\begin{", i):
            env_depth += 1
            buf.append(r"\begin{")
            i += 7
            continue
        if s.startswith(r"\end{", i):
            env_depth = max(0, env_depth - 1)
            buf.append(r"\end{")
            i += 5
            continue
        if env_depth == 0:
            if s[i] == "\n":
                part = strip_tex_delimiters("".join(buf))
                if part:
                    out.append(part)
                buf = []
                i += 1
                continue
            if s.startswith(r"\\", i):
                part = strip_tex_delimiters("".join(buf))
                if part:
                    out.append(part)
                buf = []
                i += 2
                continue
        buf.append(s[i])
        i += 1
    tail = strip_tex_delimiters("".join(buf))
    if tail or not out:
        out.append(tail)
    return out


class _TexParser:
    """Zero-dependency recursive-descent LaTeX math parser producing a compact JSON AST."""

    def __init__(self, src: str) -> None:
        self.src = src
        self.n = len(src)
        self.pos = 0

    def _skip_ws(self) -> None:
        while self.pos < self.n and self.src[self.pos] in " \t\r\n":
            self.pos += 1

    def _read_command(self) -> str:
        # Assumes self.src[self.pos] == '\\'
        self.pos += 1
        if self.pos >= self.n:
            return ""
        ch = self.src[self.pos]
        if not ch.isalpha():
            self.pos += 1
            return ch
        start = self.pos
        while self.pos < self.n and self.src[self.pos].isalpha():
            self.pos += 1
        return self.src[start:self.pos]

    def _read_braced_raw(self) -> str:
        self._skip_ws()
        if self.pos >= self.n:
            return ""
        if self.src[self.pos] != "{":
            if self.src[self.pos] == "\\":
                return "\\" + self._read_command()
            ch = self.src[self.pos]
            self.pos += 1
            return ch
        self.pos += 1
        depth = 1
        start = self.pos
        while self.pos < self.n and depth > 0:
            c = self.src[self.pos]
            if c == "\\" and self.pos + 1 < self.n:
                self.pos += 2
                continue
            if c == "{":
                depth += 1
            elif c == "}":
                depth -= 1
                if depth == 0:
                    res = self.src[start:self.pos]
                    self.pos += 1
                    return res
            self.pos += 1
        return self.src[start:self.pos]

    def _read_bracket_raw(self) -> str | None:
        self._skip_ws()
        if self.pos >= self.n or self.src[self.pos] != "[":
            return None
        self.pos += 1
        depth = 1
        start = self.pos
        while self.pos < self.n and depth > 0:
            c = self.src[self.pos]
            if c == "[":
                depth += 1
            elif c == "]":
                depth -= 1
                if depth == 0:
                    res = self.src[start:self.pos]
                    self.pos += 1
                    return res
            self.pos += 1
        return self.src[start:self.pos]

    def _read_delim_char(self) -> str:
        self._skip_ws()
        if self.pos >= self.n:
            return ""
        if self.src[self.pos] == "\\":
            cmd = self._read_command()
            return _TEX_SYMBOLS.get(cmd, cmd)
        ch = self.src[self.pos]
        self.pos += 1
        return "" if ch == "." else ch

    def parse_row(self, stop_tokens: tuple[str, ...] = ()) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        while self.pos < self.n:
            self._skip_ws()
            if self.pos >= self.n:
                break
            if any(self.src.startswith(tok, self.pos) for tok in stop_tokens):
                break
            if self.src[self.pos] == "}":
                break
            atom = self._parse_scripted_atom()
            if atom is not None:
                items.append(atom)
        return {"type": "row", "items": items}

    def _parse_scripted_atom(self) -> dict[str, Any] | None:
        base = self._parse_atom()
        if base is None:
            return None
        sub: dict[str, Any] | None = None
        sup: dict[str, Any] | None = None
        while True:
            self._skip_ws()
            if self.pos >= self.n:
                break
            ch = self.src[self.pos]
            if ch == "_" and sub is None:
                self.pos += 1
                sub = self._parse_arg_node()
            elif ch == "^" and sup is None:
                self.pos += 1
                sup = self._parse_arg_node()
            elif ch == "'":
                self.pos += 1
                prime_node = {"type": "sym", "value": "′", "style": "upright"}
                if sup is None:
                    sup = prime_node
                elif sup.get("type") == "row":
                    sup["items"].append(prime_node)
                else:
                    sup = {"type": "row", "items": [sup, prime_node]}
            else:
                break
        if sub is not None or sup is not None:
            is_big = bool(
                base.get("type") == "sym"
                and base.get("big") is True
            )
            return {
                "type": "script",
                "base": base,
                "sub": sub,
                "sup": sup,
                "limits": is_big,
            }
        return base

    def _parse_arg_node(self) -> dict[str, Any]:
        self._skip_ws()
        if self.pos >= self.n:
            return {"type": "row", "items": []}
        if self.src[self.pos] == "{":
            self.pos += 1
            node = self.parse_row()
            if self.pos < self.n and self.src[self.pos] == "}":
                self.pos += 1
            return node
        atom = self._parse_atom()
        return atom if atom is not None else {"type": "row", "items": []}

    def _parse_atom(self) -> dict[str, Any] | None:
        self._skip_ws()
        if self.pos >= self.n:
            return None
        ch = self.src[self.pos]

        if ch == "{":
            self.pos += 1
            node = self.parse_row()
            if self.pos < self.n and self.src[self.pos] == "}":
                self.pos += 1
            return node

        if ch == "\\":
            cmd = self._read_command()
            if not cmd:
                return None
            if cmd in ("frac", "dfrac", "tfrac"):
                num = self._parse_arg_node()
                den = self._parse_arg_node()
                return {"type": "frac", "num": num, "den": den}
            if cmd == "binom":
                num = self._parse_arg_node()
                den = self._parse_arg_node()
                return {
                    "type": "delim",
                    "left": "(",
                    "right": ")",
                    "body": {"type": "frac", "num": num, "den": den, "bar": False},
                }
            if cmd == "sqrt":
                idx_raw = self._read_bracket_raw()
                idx_node = parse_tex_to_ast(idx_raw) if idx_raw else None
                body = self._parse_arg_node()
                return {"type": "sqrt", "body": body, "index": idx_node}
            if cmd == "left":
                ld = self._read_delim_char()
                body = self.parse_row(stop_tokens=(r"\right",))
                rd = ""
                if self.src.startswith(r"\right", self.pos):
                    self.pos += 6
                    rd = self._read_delim_char()
                return {"type": "delim", "left": ld, "right": rd, "body": body}
            if cmd == "begin":
                env = self._read_braced_raw().strip()
                end_tok = f"\\end{{{env}}}"
                end_idx = self.src.find(end_tok, self.pos)
                if end_idx == -1:
                    inner = self.src[self.pos:]
                    self.pos = self.n
                else:
                    inner = self.src[self.pos:end_idx]
                    self.pos = end_idx + len(end_tok)
                if env in _MATRIX_DELIMS:
                    ld, rd = _MATRIX_DELIMS[env]
                    raw_rows = [r.strip() for r in inner.split(r"\\") if r.strip()]
                    rows_ast: list[list[dict[str, Any]]] = []
                    for r_str in raw_rows:
                        cols = [parse_tex_to_ast(c.strip()) for c in r_str.split("&")]
                        rows_ast.append(cols)
                    return {"type": "matrix", "left": ld, "right": rd, "rows": rows_ast}
                return parse_tex_to_ast(inner)
            if cmd in ("text", "textrm", "mathrm", "operatorname"):
                txt = self._read_braced_raw()
                return {"type": "text", "value": txt, "style": "upright"}
            if cmd in ("mathbf", "textbf", "boldsymbol", "bm"):
                txt = self._read_braced_raw()
                return {"type": "text", "value": txt, "style": "bold"}
            if cmd in ("mathit", "textit"):
                txt = self._read_braced_raw()
                return {"type": "text", "value": txt, "style": "italic"}
            if cmd == "mathbb":
                txt = self._read_braced_raw()
                mapped = "".join(_BLACKBOARD.get(c, c) for c in txt)
                return {"type": "sym", "value": mapped, "style": "upright"}
            if cmd == "mathcal":
                txt = self._read_braced_raw()
                return {"type": "text", "value": txt, "style": "italic"}
            if cmd in ("color", "textcolor"):
                col = self._read_braced_raw().strip()
                body = self._parse_arg_node()
                return {"type": "color", "color": col, "body": body}
            if cmd in _ACCENTS:
                body = self._parse_arg_node()
                return {"type": "accent", "accent": cmd, "body": body}
            if cmd in _SPACES:
                return {"type": "space", "em": _SPACES[cmd]}
            if cmd in _BIG_OPS:
                return {"type": "sym", "value": _BIG_OPS[cmd], "style": "upright", "big": True}
            if cmd in _LIMIT_OPS:
                return {"type": "sym", "value": cmd, "style": "upright", "big": True, "op": True}
            if cmd in _UPRIGHT_OPS:
                return {"type": "sym", "value": cmd, "style": "upright", "op": True}
            if cmd in _TEX_SYMBOLS:
                sym = _TEX_SYMBOLS[cmd]
                return {
                    "type": "sym",
                    "value": sym,
                    "style": "upright",
                    "bin": sym in _BINARY_SPACING_SYMS,
                }
            # Unknown command fallback: render command name upright
            return {"type": "sym", "value": cmd, "style": "upright"}

        # Numbers (group consecutive digits + decimal point)
        if ch.isdigit():
            start = self.pos
            while self.pos < self.n and (self.src[self.pos].isdigit() or self.src[self.pos] == "."):
                self.pos += 1
            return {"type": "sym", "value": self.src[start:self.pos], "style": "upright"}

        # Single italic math letter
        if ch.isalpha():
            self.pos += 1
            return {"type": "sym", "value": ch, "style": "italic"}

        # Punctuation & operators
        self.pos += 1
        if ch == "&":
            return {"type": "space", "em": 0.45}
        if ch == "~":
            return {"type": "space", "em": 0.35}
        if ch == "-":
            return {"type": "sym", "value": "−", "style": "upright", "bin": True}
        return {
            "type": "sym",
            "value": ch,
            "style": "upright",
            "bin": ch in _BINARY_SPACING_SYMS,
        }


def parse_tex_to_ast(src: str) -> dict[str, Any]:
    """Parse a LaTeX math expression into a renderer-agnostic JSON AST."""
    return _TexParser(strip_tex_delimiters(src)).parse_row()


def ast_to_unicode_text(node: dict[str, Any]) -> str:
    """Convert a parsed TeX AST into crisp Unicode math text for Terminal ANSI output."""
    ntype = node.get("type", "")
    if ntype == "row":
        parts: list[str] = []
        for it in node.get("items") or []:
            s = ast_to_unicode_text(it)
            if it.get("bin"):
                parts.append(f" {s} ")
            elif it.get("op"):
                parts.append(f"{s} ")
            else:
                parts.append(s)
        return re.sub(r"\s{2,}", " ", "".join(parts)).strip()
    if ntype in ("sym", "text"):
        return str(node.get("value", ""))
    if ntype == "space":
        return " " if float(node.get("em", 0.3)) > 0 else ""
    if ntype == "frac":
        num = ast_to_unicode_text(node["num"])
        den = ast_to_unicode_text(node["den"])
        if node.get("bar") is False:
            return f"C({num}, {den})"
        return f"({num})/({den})"
    if ntype == "sqrt":
        body = ast_to_unicode_text(node["body"])
        idx = ast_to_unicode_text(node["index"]) if node.get("index") else ""
        return f"{idx}√({body})" if idx else f"√({body})"
    if ntype == "script":
        base = ast_to_unicode_text(node["base"])
        sub = ast_to_unicode_text(node["sub"]) if node.get("sub") else ""
        sup = ast_to_unicode_text(node["sup"]) if node.get("sup") else ""
        out = base
        if sub:
            out += f"_{sub}" if len(sub) == 1 else f"_({sub})"
        if sup:
            out += f"^{sup}" if len(sup) == 1 else f"^({sup})"
        return out
    if ntype == "delim":
        body = ast_to_unicode_text(node["body"])
        return f"{node.get('left', '')}{body}{node.get('right', '')}"
    if ntype == "matrix":
        rows = node.get("rows") or []
        inner = "; ".join(", ".join(ast_to_unicode_text(c) for c in r) for r in rows)
        return f"{node.get('left', '[')}{inner}{node.get('right', ']')}"
    if ntype == "accent":
        body = ast_to_unicode_text(node["body"])
        acc = node.get("accent", "")
        if acc == "vec":
            return f"{body}⃗"
        if acc in ("hat", "widehat"):
            return f"{body}̂"
        if acc in ("bar", "overline"):
            return f"{body}̄"
        return body
    if ntype == "color":
        return ast_to_unicode_text(node["body"])
    return ""


# ---------------------------------------------------------------------------
# Safe Zero-Dependency TeX Math Expression Evaluator & Auto-Completer
# ---------------------------------------------------------------------------

_BUILTIN_MATH_FUNCS: dict[str, Callable[[float], float]] = {
    "sin": math.sin,
    "cos": math.cos,
    "tan": math.tan,
    "asin": math.asin,
    "arcsin": math.asin,
    "acos": math.acos,
    "arccos": math.acos,
    "atan": math.atan,
    "arctan": math.atan,
    "sinh": math.sinh,
    "cosh": math.cosh,
    "tanh": math.tanh,
    "exp": math.exp,
    "ln": math.log,
    "log": math.log10,
    "log10": math.log10,
    "log2": math.log2,
    "sqrt": math.sqrt,
    "abs": abs,
    "floor": lambda v: float(math.floor(v)),
    "ceil": lambda v: float(math.ceil(v)),
}

_BUILTIN_CONSTS: dict[str, float] = {
    "pi": math.pi,
    "e": math.e,
    "tau": math.tau,
}


def _format_tex_number(v: float) -> str:
    if not math.isfinite(v):
        return r"\infty" if v > 0 else (r"-\infty" if v < 0 else r"\text{NaN}")
    if abs(v) < 1e-12:
        return "0"
    if abs(v - round(v)) < 1e-9 and abs(v) < 1e12:
        return str(int(round(v)))
    if abs(v) >= 1e6 or abs(v) < 1e-4:
        return f"{v:.4g}"
    return f"{v:.4f}".rstrip("0").rstrip(".")


class _TexMathEvaluator:
    """Safe recursive-descent evaluator for LaTeX & standard math expressions (no `eval`)."""

    def __init__(
        self,
        src: str,
        env: dict[str, float],
        user_funcs: dict[str, Callable[[float], float]],
    ) -> None:
        self.tokens = self._tokenize(src)
        self.pos = 0
        self.env = env
        self.user_funcs = user_funcs

    @staticmethod
    def _tokenize(src: str) -> list[tuple[str, str]]:
        s = _normalize_unicode_math_str(src).replace("−", "-").replace("·", "*").replace("×", "*").replace("÷", "/")
        tokens: list[tuple[str, str]] = []
        i = 0
        n = len(s)
        while i < n:
            c = s[i]
            if c in " \t\r\n~":
                i += 1
                continue
            if c == "\\":
                i += 1
                if i >= n:
                    break
                if not s[i].isalpha():
                    # Ignore spacing commands like \, \; \: \!
                    if s[i] in ",;:! ":
                        i += 1
                        continue
                    tokens.append(("OP", s[i]))
                    i += 1
                    continue
                start = i
                while i < n and s[i].isalpha():
                    i += 1
                cmd = s[start:i]
                if cmd in ("left", "right", "quad", "qquad", "displaystyle"):
                    continue
                if cmd in ("cdot", "times"):
                    tokens.append(("OP", "*"))
                elif cmd == "div":
                    tokens.append(("OP", "/"))
                else:
                    tokens.append(("CMD", cmd))
                continue
            if c.isdigit() or (c == "." and i + 1 < n and s[i + 1].isdigit()):
                start = i
                while i < n and (s[i].isdigit() or s[i] == "."):
                    i += 1
                tokens.append(("NUM", s[start:i]))
                continue
            if c.isalpha():
                # Keep multi-char builtin names together if followed by '(' or known const,
                # otherwise split single letters for implicit multiplication like 5x, ax, xy!
                start = i
                while i < n and (s[i].isalnum() or s[i] == "_"):
                    i += 1
                word = s[start:i]
                if (
                    word in _BUILTIN_MATH_FUNCS
                    or word in _BUILTIN_CONSTS
                    or word in ("inf", "infty")
                    or (i < n and s[i] == "(")
                ):
                    tokens.append(("IDENT", word))
                else:
                    for ch in word:
                        tokens.append(("IDENT", ch))
                continue
            if c in "+-*/^(){}[],|":
                tokens.append(("OP", c))
                i += 1
                continue
            i += 1
        return tokens

    def _peek(self) -> tuple[str, str] | None:
        return self.tokens[self.pos] if self.pos < len(self.tokens) else None

    def _consume(self) -> tuple[str, str]:
        tok = self.tokens[self.pos]
        self.pos += 1
        return tok

    def _match_op(self, op: str) -> bool:
        t = self._peek()
        if t is not None and t == ("OP", op):
            self.pos += 1
            return True
        return False

    def parse(self) -> float:
        val = self._parse_add()
        return val

    def _parse_add(self) -> float:
        val = self._parse_mul()
        while True:
            t = self._peek()
            if t == ("OP", "+"):
                self._consume()
                val += self._parse_mul()
            elif t == ("OP", "-"):
                self._consume()
                val -= self._parse_mul()
            else:
                break
        return val

    def _starts_implicit_mul(self) -> bool:
        t = self._peek()
        if t is None:
            return False
        if t[0] in ("NUM", "IDENT", "CMD"):
            return True
        if t == ("OP", "("):
            return True
        return False

    def _parse_mul(self) -> float:
        val = self._parse_unary()
        while True:
            t = self._peek()
            if t == ("OP", "*"):
                self._consume()
                val *= self._parse_unary()
            elif t == ("OP", "/"):
                self._consume()
                val /= self._parse_unary()
            elif self._starts_implicit_mul():
                val *= self._parse_unary()
            else:
                break
        return val

    def _parse_unary(self) -> float:
        if self._match_op("+"):
            return self._parse_unary()
        if self._match_op("-"):
            return -self._parse_unary()
        return self._parse_pow()

    def _parse_pow(self) -> float:
        base = self._parse_primary()
        if self._match_op("^"):
            exp = self._parse_unary()
            return float(base**exp)
        return base

    def _parse_group_arg(self) -> float:
        if self._match_op("{"):
            v = self._parse_add()
            self._match_op("}")
            return v
        if self._match_op("("):
            v = self._parse_add()
            self._match_op(")")
            return v
        return self._parse_primary()

    def _parse_primary(self) -> float:
        t = self._peek()
        if t is None:
            raise ValueError("Unexpected end of math expression")
        kind, val = t

        if kind == "NUM":
            self._consume()
            return float(val)

        if kind == "OP" and val == "(":
            self._consume()
            res = self._parse_add()
            self._match_op(")")
            return res

        if kind == "OP" and val == "{":
            self._consume()
            res = self._parse_add()
            self._match_op("}")
            return res

        if kind == "OP" and val == "|":
            self._consume()
            res = abs(self._parse_add())
            self._match_op("|")
            return res

        if kind == "CMD":
            self._consume()
            if val in ("frac", "dfrac", "tfrac"):
                num = self._parse_group_arg()
                den = self._parse_group_arg()
                return num / den
            if val == "sqrt":
                root_n = 2.0
                if self._match_op("["):
                    root_n = self._parse_add()
                    self._match_op("]")
                body = self._parse_group_arg()
                return float(body ** (1.0 / root_n))
            if val in _BUILTIN_CONSTS:
                return _BUILTIN_CONSTS[val]
            if val in ("infty", "inf"):
                return math.inf
            if val in _BUILTIN_MATH_FUNCS:
                # Support \sin^2(x)
                power: float | None = None
                if self._match_op("^"):
                    power = self._parse_unary()
                arg = self._parse_group_arg()
                res = _BUILTIN_MATH_FUNCS[val](arg)
                return float(res**power) if power is not None else float(res)
            raise ValueError(f"Unsupported TeX command \\{val}")

        if kind == "IDENT":
            self._consume()
            # Function call: f(x) or sin(x)
            if self._peek() == ("OP", "("):
                self._consume()
                arg = self._parse_add()
                self._match_op(")")
                if val in self.user_funcs:
                    return float(self.user_funcs[val](arg))
                if val in _BUILTIN_MATH_FUNCS:
                    return float(_BUILTIN_MATH_FUNCS[val](arg))
                raise ValueError(f"Unknown function '{val}'")
            if val in self.env:
                return float(self.env[val])
            if val in _BUILTIN_CONSTS:
                return _BUILTIN_CONSTS[val]
            raise ValueError(f"Unknown variable '{val}'")

        raise ValueError(f"Unexpected token {t!r}")


def eval_tex_expression(
    expr: str,
    env: dict[str, float] | None = None,
    user_funcs: dict[str, Callable[[float], float]] | None = None,
) -> float:
    """Safely evaluate a LaTeX / math expression string."""
    return _TexMathEvaluator(expr, env or {}, user_funcs or {}).parse()


_RE_FN_DEF = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*\(\s*([A-Za-z]|\\theta|\\phi|\\alpha|\\beta)\s*\)\s*=\s*(.+)$")
_RE_FN2D_DEF = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*\(\s*([A-Za-z])\s*,\s*([A-Za-z])\s*\)\s*=\s*(.+)$")
_RE_FN2D_EVAL = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*\(\s*([^,()]+)\s*,\s*([^,()]+)\s*\)\s*=\s*(.*)$")
_RE_FN_EVAL = re.compile(r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*\(([^()]+)\)\s*=\s*(.*)$")
_RE_INTEGRAL = re.compile(
    r"^\s*\\int_\{?([^\s^]+?)\}?\^\{?([^\s]+?)\}?\s*(.+?)\s*(?:\\,)?d([A-Za-z])\s*=\s*(.*)$"
)
_RE_MATRIX_DEF = re.compile(
    r"^\s*([A-Z])\s*=\s*\\begin\{(?:p|b|v|B)?matrix\}(.+?)\\end\{(?:p|b|v|B)?matrix\}\s*$",
    re.DOTALL,
)
_RE_DET_EVAL = re.compile(r"^\s*\\det\s*\(\s*([A-Z])\s*\)\s*=\s*$")
_RE_TR_EVAL = re.compile(r"^\s*(?:\\operatorname\{tr\}|\\text\{tr\}|tr)\s*\(\s*([A-Z])\s*\)\s*=\s*$")
_RE_VEC_FIELD = re.compile(
    r"^\s*\\vec\{([A-Za-z])\}\s*\(\s*([A-Za-z])\s*,\s*([A-Za-z])\s*\)\s*=\s*\(\s*([^,()]+)\s*,\s*([^,()]+)\s*\)\s*$"
)
_RE_SEQ_REC = re.compile(r"^\s*([A-Za-z])_\{?\s*n\s*\+\s*1\s*\}?\s*=\s*(.+)$")
_RE_SEQ_EXP = re.compile(r"^\s*([A-Za-z])_\{?\s*n\s*\}?\s*=\s*(.+)$")
_RE_SEQ_TERM = re.compile(r"^\s*([A-Za-z])_\{?\s*(\d+)\s*\}?\s*=\s*(.*)$")
_RE_POINT_DEF = re.compile(r"^\s*([A-Z])\s*=\s*\(\s*([^,()]+)\s*,\s*([^,()]+)\s*\)\s*$")
_RE_TRIANGLE = re.compile(r"\\triangle\s*([A-Z]{3,})")
_RE_SEG_LEN = re.compile(r"^\s*([A-Z])([A-Z])\s*=\s*$")
_RE_VAR_DEF = re.compile(r"^\s*([A-Za-z])\s*=\s*(.+)$")


def _simpson_integrate(fn: Callable[[float], float], a: float, b: float, n: int = 120) -> float:
    if a == b:
        return 0.0
    steps = n if n % 2 == 0 else n + 1
    h = (b - a) / steps
    acc = fn(a) + fn(b)
    for i in range(1, steps):
        x = a + i * h
        acc += (4.0 if i % 2 == 1 else 2.0) * fn(x)
    return acc * h / 3.0


def _matrix_det(mat: list[list[float]]) -> float | None:
    n = len(mat)
    if n == 0 or any(len(r) != n for r in mat):
        return None
    if n == 1:
        return mat[0][0]
    if n == 2:
        return mat[0][0] * mat[1][1] - mat[0][1] * mat[1][0]
    if n == 3:
        a, b, c = mat[0]
        d, e, f = mat[1]
        g, h, i = mat[2]
        return a * (e * i - f * h) - b * (d * i - f * g) + c * (d * h - e * g)
    return None


def _analyze_tex_lines(
    raw_lines: list[str],
) -> dict[str, Any]:
    """Analyze TeX lines for 1D/2D functions, integrals, sequences, matrices, vector fields, 2D geometry, and auto-completions."""
    fn_defs: dict[str, tuple[str, str, Callable[[float], float]]] = {}
    fn2d_defs: dict[str, tuple[str, str, str, Callable[[float, float], float]]] = {}
    user_funcs: dict[str, Callable[[float], float]] = {}
    seq_defs: dict[str, tuple[str, Callable[[int], float]]] = {}
    seq_bases: dict[str, dict[int, float]] = {}
    points: dict[str, tuple[float, float]] = {}
    polygons: dict[str, list[tuple[str, float, float]]] = {}
    matrices: dict[str, list[list[float]]] = {}
    vector_fields: dict[str, tuple[str, str, str, str, Callable[[float, float], tuple[float, float]]]] = {}
    vars_env: dict[str, float] = {}
    analyzed: list[dict[str, Any]] = []
    sample_points: list[tuple[str, float, float]] = []

    for raw in raw_lines:
        clean = strip_tex_delimiters(raw)
        display_raw = clean
        semantic: dict[str, Any] | None = None

        # 00a. Definite integral: `\int_0^3 f(x)\,dx =`
        m_int = _RE_INTEGRAL.match(clean)
        if m_int:
            a_str, b_str, body_str, ivar, rhs_i = (
                m_int.group(1),
                m_int.group(2),
                m_int.group(3).strip(),
                m_int.group(4),
                m_int.group(5).strip(),
            )
            try:
                a_val = eval_tex_expression(a_str, vars_env, user_funcs)
                b_val = eval_tex_expression(b_str, vars_env, user_funcs)
                snap_v = dict(vars_env)
                snap_f = dict(user_funcs)

                def _integrand(xv: float, _b: str = body_str, _iv: str = ivar, _sv: dict[str, float] = snap_v, _sf: dict[str, Callable[[float], float]] = snap_f) -> float:
                    loc = dict(_sv)
                    loc[_iv] = xv
                    return eval_tex_expression(_b, loc, _sf)

                area_val = _simpson_integrate(_integrand, a_val, b_val)
                if math.isfinite(area_val):
                    auto_c = False
                    if not rhs_i:
                        display_raw = f"{clean} {_format_tex_number(area_val)}"
                        auto_c = True
                    # Try to identify referenced function name (e.g. f(x))
                    m_ref = re.search(r"\b([A-Za-z][A-Za-z0-9_]*)\s*\(", body_str)
                    fn_ref = m_ref.group(1) if (m_ref and m_ref.group(1) in user_funcs) else (next(iter(fn_defs)) if fn_defs else "f")
                    semantic = {
                        "kind": "integral_eval",
                        "fn_name": fn_ref,
                        "a": round(a_val, 8),
                        "b": round(b_val, 8),
                        "value": round(area_val, 8),
                        "auto_completed": auto_c,
                    }
            except Exception:
                pass

        # 00b. Matrix definition: `M = \begin{pmatrix} 2 & 1 \\ 0 & 3 \end{pmatrix}`
        if semantic is None:
            m_mat = _RE_MATRIX_DEF.match(clean)
            if m_mat:
                mname, inner = m_mat.group(1), m_mat.group(2)
                try:
                    rows_m: list[list[float]] = []
                    for r_s in inner.split(r"\\"):
                        r_s = r_s.strip()
                        if not r_s:
                            continue
                        rows_m.append([eval_tex_expression(c.strip(), vars_env, user_funcs) for c in r_s.split("&")])
                    if rows_m and all(len(r) == len(rows_m[0]) for r in rows_m):
                        matrices[mname] = rows_m
                        semantic = {"kind": "fn_def", "fn_name": mname, "var": "ij", "expr": ""}
                except Exception:
                    pass

        # 00c. Determinant & trace auto-completion: `\det(M) =`, `\operatorname{tr}(M) =`
        if semantic is None:
            m_det = _RE_DET_EVAL.match(clean)
            if m_det and m_det.group(1) in matrices:
                dv = _matrix_det(matrices[m_det.group(1)])
                if dv is not None and math.isfinite(dv):
                    display_raw = f"{clean} {_format_tex_number(dv)}"
                    semantic = {"kind": "expr_eval", "value": round(dv, 8), "auto_completed": True}
        if semantic is None:
            m_tr = _RE_TR_EVAL.match(clean)
            if m_tr and m_tr.group(1) in matrices:
                mat = matrices[m_tr.group(1)]
                tv = sum(mat[i][i] for i in range(min(len(mat), len(mat[0]))))
                display_raw = f"{clean} {_format_tex_number(tv)}"
                semantic = {"kind": "expr_eval", "value": round(tv, 8), "auto_completed": True}

        # 00d. 2D Vector field: `\vec{F}(x, y) = (-y, x)`
        if semantic is None:
            m_vf = _RE_VEC_FIELD.match(clean)
            if m_vf:
                vfname, vx, vy, u_str, v_str = (
                    m_vf.group(1),
                    m_vf.group(2),
                    m_vf.group(3),
                    m_vf.group(4).strip(),
                    m_vf.group(5).strip(),
                )
                snap_v = dict(vars_env)
                snap_f = dict(user_funcs)

                def _make_vf(
                    vxn: str,
                    vyn: str,
                    ue: str,
                    ve: str,
                    bv: dict[str, float],
                    bf: dict[str, Callable[[float], float]],
                ) -> Callable[[float, float], tuple[float, float]]:
                    def _vf(xv: float, yv: float) -> tuple[float, float]:
                        loc = dict(bv)
                        loc[vxn] = float(xv)
                        loc[vyn] = float(yv)
                        return (eval_tex_expression(ue, loc, bf), eval_tex_expression(ve, loc, bf))

                    return _vf

                vector_fields[vfname] = (vx, vy, u_str, v_str, _make_vf(vx, vy, u_str, v_str, snap_v, snap_f))
                semantic = {"kind": "fn_def", "fn_name": vfname, "var": f"{vx},{vy}", "expr": f"({u_str}, {v_str})"}

        # 00e. 2-variable function `f(x, y) = \sin(x)\cos(y)` or eval `f(0, 0) =`
        if semantic is None:
            m_2e = _RE_FN2D_EVAL.match(clean)
            if m_2e:
                f2n, a1, a2, rhs2 = m_2e.group(1), m_2e.group(2).strip(), m_2e.group(3).strip(), m_2e.group(4).strip()
                is_vars = bool(re.match(r"^[A-Za-z]$", a1) and re.match(r"^[A-Za-z]$", a2)) and a1 not in vars_env and a2 not in vars_env
                if is_vars and rhs2 and f2n not in _BUILTIN_MATH_FUNCS:
                    snap_v = dict(vars_env)
                    snap_f = dict(user_funcs)

                    def _make_fn2d(
                        xvn: str,
                        yvn: str,
                        re2: str,
                        bv: dict[str, float],
                        bf: dict[str, Callable[[float], float]],
                    ) -> Callable[[float, float], float]:
                        def _f2(xv: float, yv: float) -> float:
                            loc = dict(bv)
                            loc[xvn] = float(xv)
                            loc[yvn] = float(yv)
                            return eval_tex_expression(re2, loc, bf)

                        return _f2

                    fn2d_defs[f2n] = (a1, a2, rhs2, _make_fn2d(a1, a2, rhs2, snap_v, snap_f))
                    semantic = {"kind": "fn_def", "fn_name": f2n, "var": f"{a1},{a2}", "expr": rhs2}
                elif f2n in fn2d_defs:
                    try:
                        x1v = eval_tex_expression(a1, vars_env, user_funcs)
                        x2v = eval_tex_expression(a2, vars_env, user_funcs)
                        zv = float(fn2d_defs[f2n][3](x1v, x2v))
                        if math.isfinite(zv):
                            auto_c = False
                            if not rhs2:
                                display_raw = f"{clean} {_format_tex_number(zv)}"
                                auto_c = True
                            semantic = {
                                "kind": "expr_eval",
                                "value": round(zv, 8),
                                "auto_completed": auto_c,
                            }
                    except Exception:
                        pass

        # 0a. 2D Point definition: `A = (0, 0)`
        m_pt = _RE_POINT_DEF.match(clean)
        if m_pt:
            pname = m_pt.group(1)
            try:
                px = eval_tex_expression(m_pt.group(2), vars_env, user_funcs)
                py = eval_tex_expression(m_pt.group(3), vars_env, user_funcs)
                if math.isfinite(px) and math.isfinite(py):
                    points[pname] = (px, py)
                    semantic = {
                        "kind": "fn_eval",
                        "fn_name": pname,
                        "x": round(px, 8),
                        "y": round(py, 8),
                        "auto_completed": False,
                    }
            except Exception:
                pass

        # 0b. Triangle / polygon declaration: `\triangle ABC`
        if semantic is None:
            m_tri = _RE_TRIANGLE.search(clean)
            if m_tri:
                poly_name = m_tri.group(1)
                verts = [(ch, points[ch][0], points[ch][1]) for ch in poly_name if ch in points]
                if len(verts) >= 3:
                    polygons[poly_name] = verts
                    # Pre-register perimeter P and area S / Area in vars_env
                    perim = sum(
                        math.hypot(verts[(i + 1) % len(verts)][1] - verts[i][1], verts[(i + 1) % len(verts)][2] - verts[i][2])
                        for i in range(len(verts))
                    )
                    area = 0.5 * abs(
                        sum(
                            verts[i][1] * verts[(i + 1) % len(verts)][2] - verts[(i + 1) % len(verts)][1] * verts[i][2]
                            for i in range(len(verts))
                        )
                    )
                    vars_env["P"] = perim
                    vars_env["S"] = area
                    vars_env["Area"] = area
                    if clean.rstrip().endswith("="):
                        display_raw = f"{clean} {_format_tex_number(area)}"
                    semantic = {
                        "kind": "fn_def",
                        "fn_name": poly_name,
                        "var": "t",
                        "expr": "",
                    }

        # 0c. Segment length auto-completion: `AB =`
        if semantic is None:
            m_seg = _RE_SEG_LEN.match(clean)
            if m_seg:
                p0, p1 = m_seg.group(1), m_seg.group(2)
                if p0 in points and p1 in points:
                    dist = math.hypot(points[p1][0] - points[p0][0], points[p1][1] - points[p0][1])
                    vars_env[f"{p0}{p1}"] = dist
                    display_raw = f"{clean} {_format_tex_number(dist)}"
                    semantic = {
                        "kind": "expr_eval",
                        "value": round(dist, 8),
                        "auto_completed": True,
                    }

        # 0d. Recurrent sequence: `u_{n+1} = 0.5 u_n + 2`
        if semantic is None:
            m_rec = _RE_SEQ_REC.match(clean)
            if m_rec:
                sname, rhs_s = m_rec.group(1), m_rec.group(2).strip()
                base_map = dict(seq_bases.get(sname, {0: 0.0}))
                snap_vars = dict(vars_env)
                snap_funcs = dict(user_funcs)
                # Replace `u_n` or `u_{n}` with placeholder variable `_prev`
                rhs_norm = re.sub(rf"\b{sname}_\{{\s*n\s*\}}|\b{sname}_n\b", "(__p__)", rhs_s)

                def _make_rec_seq(
                    rhs_e: str,
                    bmap: dict[int, float],
                    bvars: dict[str, float],
                    bfns: dict[str, Callable[[float], float]],
                ) -> Callable[[int], float]:
                    cache = dict(bmap)

                    def _seq(k: int) -> float:
                        kk = max(0, int(k))
                        if kk in cache:
                            return cache[kk]
                        start_k = max((idx for idx in cache if idx <= kk), default=0)
                        cur = cache.get(start_k, 0.0)
                        for step_n in range(start_k, kk):
                            loc = dict(bvars)
                            loc["n"] = float(step_n)
                            expr_step = rhs_e.replace("(__p__)", f"({cur})")
                            cur = eval_tex_expression(expr_step, loc, bfns)
                            cache[step_n + 1] = cur
                        return cur

                    return _seq

                seq_cb = _make_rec_seq(rhs_norm, base_map, snap_vars, snap_funcs)
                seq_defs[sname] = (rhs_s, seq_cb)
                semantic = {
                    "kind": "fn_def",
                    "fn_name": sname,
                    "var": "n",
                    "expr": rhs_s,
                }

        # 0e. Explicit sequence: `u_n = ...`
        if semantic is None:
            m_exp = _RE_SEQ_EXP.match(clean)
            if m_exp:
                sname, rhs_s = m_exp.group(1), m_exp.group(2).strip()
                snap_vars = dict(vars_env)
                snap_funcs = dict(user_funcs)

                def _make_exp_seq(
                    rhs_e: str,
                    bvars: dict[str, float],
                    bfns: dict[str, Callable[[float], float]],
                ) -> Callable[[int], float]:
                    def _seq(k: int) -> float:
                        loc = dict(bvars)
                        loc["n"] = float(k)
                        return eval_tex_expression(rhs_e, loc, bfns)

                    return _seq

                seq_cb = _make_exp_seq(rhs_s, snap_vars, snap_funcs)
                seq_defs[sname] = (rhs_s, seq_cb)
                semantic = {
                    "kind": "fn_def",
                    "fn_name": sname,
                    "var": "n",
                    "expr": rhs_s,
                }

        # 0f. Sequence base term or term auto-completion: `u_0 = 1` or `u_5 =`
        if semantic is None:
            m_term = _RE_SEQ_TERM.match(clean)
            if m_term:
                sname = m_term.group(1)
                idx_n = int(m_term.group(2))
                rhs_t = m_term.group(3).strip()
                if rhs_t:
                    try:
                        val = eval_tex_expression(rhs_t, vars_env, user_funcs)
                        if math.isfinite(val):
                            seq_bases.setdefault(sname, {})[idx_n] = val
                            semantic = {
                                "kind": "fn_eval",
                                "fn_name": sname,
                                "x": float(idx_n),
                                "y": round(val, 8),
                                "auto_completed": False,
                            }
                            sample_points.append((sname, float(idx_n), val))
                    except Exception:
                        pass
                elif sname in seq_defs:
                    try:
                        val = float(seq_defs[sname][1](idx_n))
                        if math.isfinite(val):
                            display_raw = f"{clean} {_format_tex_number(val)}"
                            semantic = {
                                "kind": "fn_eval",
                                "fn_name": sname,
                                "x": float(idx_n),
                                "y": round(val, 8),
                                "auto_completed": True,
                            }
                            sample_points.append((sname, float(idx_n), val))
                    except Exception:
                        pass

        # 1. Check `f(arg) = [rhs]` (also supports Greek variable like `r(\theta) = 1 + \cos(\theta)`)
        m_eval = _RE_FN_EVAL.match(clean) if semantic is None else None
        if m_eval:
            fn_name, arg_str, rhs_str = m_eval.group(1), m_eval.group(2).strip(), m_eval.group(3).strip()
            norm_arg = arg_str.lstrip("\\")
            is_single_var = (
                bool(re.match(r"^(?:[A-Za-z]|theta|phi|alpha|beta|gamma|omega)$", norm_arg))
                and norm_arg not in vars_env
                and norm_arg not in _BUILTIN_CONSTS
            )
            if is_single_var and rhs_str and fn_name not in _BUILTIN_MATH_FUNCS:
                # Normalize `\theta` -> `t` inside rhs_str so evaluator handles it cleanly
                eval_var = "t" if len(norm_arg) > 1 else norm_arg
                rhs_eval = re.sub(rf"\\{norm_arg}\b", eval_var, rhs_str) if len(norm_arg) > 1 else rhs_str
                snap_vars = dict(vars_env)
                snap_funcs = dict(user_funcs)

                def _make_fn(
                    var_n: str,
                    rhs_e: str,
                    base_env: dict[str, float],
                    base_fns: dict[str, Callable[[float], float]],
                ) -> Callable[[float], float]:
                    def _fn(xv: float) -> float:
                        local_env = dict(base_env)
                        local_env[var_n] = float(xv)
                        return eval_tex_expression(rhs_e, local_env, base_fns)

                    return _fn

                fn_cb = _make_fn(eval_var, rhs_eval, snap_vars, snap_funcs)
                fn_defs[fn_name] = (eval_var, rhs_eval, fn_cb)
                user_funcs[fn_name] = fn_cb
                semantic = {
                    "kind": "fn_def",
                    "fn_name": fn_name,
                    "var": eval_var,
                    "expr": rhs_eval,
                }
            elif fn_name in user_funcs:
                try:
                    x_val = eval_tex_expression(arg_str, vars_env, user_funcs)
                    y_val = float(user_funcs[fn_name](x_val))
                    if math.isfinite(x_val) and math.isfinite(y_val):
                        auto_completed = False
                        if not rhs_str:
                            display_raw = f"{clean} {_format_tex_number(y_val)}"
                            auto_completed = True
                        semantic = {
                            "kind": "fn_eval",
                            "fn_name": fn_name,
                            "x": round(x_val, 8),
                            "y": round(y_val, 8),
                            "auto_completed": auto_completed,
                        }
                        sample_points.append((fn_name, x_val, y_val))
                except Exception:
                    pass

        # 2. Trailing `=` generic expression auto-completion (e.g. `5 + 2 =`)
        if semantic is None and clean.rstrip().endswith("="):
            lhs = clean.rstrip()[:-1].strip()
            if lhs:
                try:
                    val = eval_tex_expression(lhs, vars_env, user_funcs)
                    if math.isfinite(val):
                        display_raw = f"{clean} {_format_tex_number(val)}"
                        semantic = {
                            "kind": "expr_eval",
                            "value": round(val, 8),
                            "auto_completed": True,
                        }
                except Exception:
                    pass

        # 3. Scalar variable definition (`a = 3`)
        if semantic is None:
            m_var = _RE_VAR_DEF.match(clean)
            if m_var:
                vname, rhs_v = m_var.group(1), m_var.group(2).strip()
                try:
                    val = eval_tex_expression(rhs_v, vars_env, user_funcs)
                    if math.isfinite(val):
                        vars_env[vname] = val
                except Exception:
                    pass

        analyzed.append(
            {
                "raw": clean,
                "display_raw": display_raw,
                "semantic": semantic,
            }
        )

    return {
        "analyzed": analyzed,
        "fn_defs": fn_defs,
        "fn2d_defs": fn2d_defs,
        "sample_points": sample_points,
        "seq_defs": seq_defs,
        "points": points,
        "polygons": polygons,
        "matrices": matrices,
        "vector_fields": vector_fields,
    }


# ---------------------------------------------------------------------------
# Concrete Level-3 Chart Class: Tex(Scene)
# ---------------------------------------------------------------------------


def _normalize_tex_lines(raw: str | Sequence[str]) -> list[str]:
    if isinstance(raw, str):
        return _split_top_level_lines(raw)
    out: list[str] = []
    for item in raw:
        out.extend(_split_top_level_lines(str(item)))
    return out or [""]


class Tex(Scene):
    """Display crisp mathematical equations, multi-line LaTeX blocks, or step-by-step proofs.

    Accepts either a single LaTeX string (supports `\\n` / `\\\\` line breaks and optional
    `$...$` / `$$...$$` delimiters) or a `list[str]` of expressions, plus dynamic `f(t)`
    callables and Python generators for animated step-by-step proofs.
    """

    kind = "tex"

    def __init__(
        self,
        content: TexSource,
        *,
        label: str = "",
        align: str = "center",
        font_size: float = 20.0,
        line_spacing: float = 1.6,
        numbered: bool = False,
        notes: Sequence[str] | None = None,
        colors: Sequence[str | None] | None = None,
        highlight: int | Sequence[int] | None = None,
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
        al = str(align).strip().lower()
        self.align: str = al if al in ("left", "center", "right") else "center"
        self.font_size: float = max(10.0, min(64.0, float(font_size)))
        self.line_spacing: float = max(1.1, min(3.0, float(line_spacing)))
        self.numbered: bool = bool(numbered)
        self.notes: list[str] = [str(n) for n in notes] if notes is not None else []
        self.colors: list[str | None] = (
            [str(c) if c is not None else None for c in colors] if colors is not None else []
        )
        if highlight is None:
            self.highlight_indices: set[int] = set()
        elif isinstance(highlight, int) and not isinstance(highlight, bool):
            self.highlight_indices = {int(highlight)}
        else:
            self.highlight_indices = {int(i) for i in highlight}

        self._buffer = DynamicSourceBuffer()
        self._static_lines: list[str] = [""]
        if callable(content):
            self._buffer.bind_callable(content)
            self._static_lines = _normalize_tex_lines(content(0.0))
        elif isinstance(content, Iterator):
            self._buffer.bind_iterator(content)
            first = self._buffer.next_from_iterator(0, fallback="")
            self._static_lines = _normalize_tex_lines(first)
        else:
            self._static_lines = _normalize_tex_lines(content)

    @property
    def is_dynamic(self) -> bool:
        return self._buffer.is_active

    def _eval_lines(self, t: float, step_index: int | None = None) -> list[str]:
        if self._buffer.fn_source is not None:
            return _normalize_tex_lines(self._buffer.fn_source(float(t)))
        if self._buffer.iter_source is not None:
            raw = self._buffer.next_from_iterator(step_index, fallback=self._static_lines)
            return _normalize_tex_lines(raw)
        return list(self._static_lines)

    @property
    def functions(self) -> dict[str, Callable[[float], float]]:
        """Return `{name: callable}` for all 1D mathematical functions defined in this `Tex` cell."""
        return {k: v[2] for k, v in _analyze_tex_lines(self._eval_lines(0.0))["fn_defs"].items()}

    @property
    def fn_definitions(self) -> dict[str, tuple[str, str, Callable[[float], float]]]:
        """Return `{name: (var, expr_str, callable)}` for all 1D defined functions."""
        return _analyze_tex_lines(self._eval_lines(0.0))["fn_defs"]

    @property
    def fn2d_definitions(self) -> dict[str, tuple[str, str, str, Callable[[float, float], float]]]:
        """Return `{name: (xvar, yvar, expr_str, callable(x, y))}` for all 2D defined functions."""
        return _analyze_tex_lines(self._eval_lines(0.0))["fn2d_defs"]

    @property
    def sequences(self) -> dict[str, tuple[str, Callable[[int], float]]]:
        """Return `{name: (expr_str, callable(n))}` for all defined sequences (`u_n`, `u_{n+1}`)."""
        return _analyze_tex_lines(self._eval_lines(0.0))["seq_defs"]

    @property
    def points(self) -> dict[str, tuple[float, float]]:
        """Return `{name: (x, y)}` for all 2D points defined (`A = (0, 0)`)."""
        return _analyze_tex_lines(self._eval_lines(0.0))["points"]

    @property
    def polygons(self) -> dict[str, list[tuple[str, float, float]]]:
        """Return `{name: [(vertex_name, x, y), ...]}` for all polygons/triangles (`\\triangle ABC`)."""
        return _analyze_tex_lines(self._eval_lines(0.0))["polygons"]

    @property
    def matrices(self) -> dict[str, list[list[float]]]:
        """Return `{name: 2D float matrix}` for all matrices defined (`M = \\begin{pmatrix}...`)."""
        return _analyze_tex_lines(self._eval_lines(0.0))["matrices"]

    @property
    def vector_fields(self) -> dict[str, tuple[str, str, str, str, Callable[[float, float], tuple[float, float]]]]:
        """Return `{name: (xvar, yvar, u_expr, v_expr, callable(x, y))}` for all 2D vector fields."""
        return _analyze_tex_lines(self._eval_lines(0.0))["vector_fields"]

    def fn(self, name: str | None = None) -> Callable[[float], float]:
        """Return a Python callable for the named 1D function (or the first defined function)."""
        fns = self.functions
        if not fns:
            raise ValueError("No function definition (e.g. 'f(x) = ...') found in this Tex visual.")
        if name is None:
            return next(iter(fns.values()))
        if name not in fns:
            raise KeyError(f"Function '{name}' not found in Tex visual (available: {list(fns)}).")
        return fns[name]

    def sample_points(self) -> list[tuple[str, float, float]]:
        """Return `(fn_name, x, y)` tuples for all evaluated sample lines (`f(n) = ...`)."""
        return _analyze_tex_lines(self._eval_lines(0.0))["sample_points"]

    def _build_lines_payload(self, raw_lines: list[str]) -> list[dict[str, Any]]:
        analyzed = _analyze_tex_lines(raw_lines)["analyzed"]
        out: list[dict[str, Any]] = []
        for idx, item in enumerate(analyzed):
            out.append(
                {
                    "id": f"line_{idx}",
                    "index": idx,
                    "raw": item["raw"],
                    "display_raw": item["display_raw"],
                    "ast": parse_tex_to_ast(item["display_raw"]),
                    "semantic": item["semantic"],
                    "note": self.notes[idx] if idx < len(self.notes) else "",
                    "color": self.colors[idx] if idx < len(self.colors) else None,
                    "highlighted": idx in self.highlight_indices,
                }
            )
        return out

    def to_dict(
        self,
        *,
        theme_dict: dict[str, Any] | None = None,
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
        fps: int = 30,
    ) -> dict[str, Any]:
        del theme_dict
        cur_lines = self._eval_lines(t, step_index=step_index)
        frames: list[dict[str, Any]] | None = None
        if bake_duration is not None and self.is_dynamic and bake_duration > 0.0:
            n_frames = max(2, int(round(bake_duration * max(1, int(fps)))))
            frames = []
            for fi in range(n_frames):
                ft = (fi / max(1, n_frames - 1)) * bake_duration
                fl = self._eval_lines(ft, step_index=fi)
                frames.append({"lines": self._build_lines_payload(fl)})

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
            "description": self.description,
            "dynamic": self.is_dynamic,
            "align": self.align,
            "font_size": self.font_size,
            "line_spacing": self.line_spacing,
            "numbered": self.numbered,
            "lines": self._build_lines_payload(cur_lines),
            "frames": frames,
        }

    def tick_payload(self, t: float, step_index: int | None = None) -> dict[str, Any]:
        cur_lines = self._eval_lines(t, step_index=step_index)
        return {
            "id": self.id,
            "lines": self._build_lines_payload(cur_lines),
        }


def tex(
    content: TexSource,
    *,
    label: str = "",
    align: str = "center",
    font_size: float = 20.0,
    line_spacing: float = 1.6,
    numbered: bool = False,
    notes: Sequence[str] | None = None,
    colors: Sequence[str | None] | None = None,
    highlight: int | Sequence[int] | None = None,
    color: str | None = None,
    style: dict[str, Any] | None = None,
    description: str = "",
) -> Tex:
    """Create a standalone `Tex` mathematical equation or multi-line proof visual."""
    return Tex(
        content,
        label=label,
        align=align,
        font_size=font_size,
        line_spacing=line_spacing,
        numbered=numbered,
        notes=notes,
        colors=colors,
        highlight=highlight,
        color=color,
        style=style,
        description=description,
    )


# ---------------------------------------------------------------------------
# Recursive AST Math Measurer & Renderer for Pillow (PNG/GIF/MP4) & SVG
# ---------------------------------------------------------------------------


@lru_cache(maxsize=128)
def _load_math_font(size: int, style: str, mono: bool) -> Any | None:
    sz = max(8, int(round(size)))
    if mono:
        candidates = (
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        )
    elif style == "italic":
        candidates = (
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Oblique.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/System/Library/Fonts/Supplemental/Times New Roman Italic.ttf",
            "C:/Windows/Fonts/timesi.ttf",
        )
    elif style == "bold":
        candidates = (
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
            "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf",
            "C:/Windows/Fonts/timesbd.ttf",
        )
    else:
        candidates = (
            "/usr/share/fonts/truetype/dejavu/DejaVuMathTeXGyre.ttf",
            "/usr/share/fonts/truetype/noto/NotoSansMath-Regular.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
            "/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf",
            "/System/Library/Fonts/Supplemental/STIXGeneral.otf",
            "C:/Windows/Fonts/cambria.ttc",
        )
    for p in candidates:
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, sz)
            except OSError:
                continue
    return None


def _get_math_font(size: float, style: str, mono: bool, fallback_load_font: Callable[..., Any]) -> Any:
    f = _load_math_font(max(8, int(round(size))), style, mono)
    if f is not None:
        return f
    return fallback_load_font(max(8, int(round(size))), bold=(style == "bold"), mono=mono)


def _measure_ast_pillow(
    draw: ImageDraw.ImageDraw,
    node: dict[str, Any],
    size: float,
    load_font: Callable[..., Any],
    mono: bool,
) -> tuple[float, float, float]:
    """Return `(width, ascent, descent)` in pixels for a TeX AST node."""
    ntype = node.get("type", "")
    if ntype == "row":
        w = 0.0
        asc = size * 0.72
        desc = size * 0.25
        for it in node.get("items") or []:
            iw, ia, id_ = _measure_ast_pillow(draw, it, size, load_font, mono)
            pad = size * 0.22 if it.get("bin") else (size * 0.12 if it.get("op") else 0.0)
            w += iw + pad * 2.0
            asc = max(asc, ia)
            desc = max(desc, id_)
        return (w, asc, desc)

    if ntype in ("sym", "text"):
        val = str(node.get("value", ""))
        big = bool(node.get("big"))
        eff_sz = size * (1.45 if big and len(val) == 1 else 1.0)
        st = str(node.get("style", "upright"))
        font = _get_math_font(eff_sz, st, mono, load_font)
        tw = float(draw.textlength(val, font=font)) if val else 0.0
        return (tw, eff_sz * 0.78, eff_sz * 0.26)

    if ntype == "space":
        return (max(0.0, float(node.get("em", 0.3)) * size), size * 0.5, 0.0)

    if ntype == "color":
        return _measure_ast_pillow(draw, node["body"], size, load_font, mono)

    if ntype == "accent":
        bw, ba, bd = _measure_ast_pillow(draw, node["body"], size, load_font, mono)
        acc = node.get("accent", "")
        if acc == "underline":
            return (bw, ba, bd + size * 0.20)
        return (max(bw, size * 0.45), ba + size * 0.28, bd)

    if ntype == "frac":
        sub_sz = max(9.0, size * 0.80)
        nw, na, nd = _measure_ast_pillow(draw, node["num"], sub_sz, load_font, mono)
        dw, da, dd = _measure_ast_pillow(draw, node["den"], sub_sz, load_font, mono)
        axis_y = size * 0.28
        gap = size * 0.14
        w = max(nw, dw) + size * 0.30
        asc = axis_y + gap + na + nd
        desc = max(size * 0.25, gap + da + dd - axis_y)
        return (w, asc, desc)

    if ntype == "sqrt":
        bw, ba, bd = _measure_ast_pillow(draw, node["body"], size, load_font, mono)
        hook_w = size * 0.55
        if node.get("index"):
            iw, _, _ = _measure_ast_pillow(draw, node["index"], max(8.0, size * 0.56), load_font, mono)
            hook_w = max(hook_w, iw + size * 0.25)
        return (hook_w + bw + size * 0.18, ba + size * 0.24, bd + size * 0.05)

    if ntype == "script":
        bw, ba, bd = _measure_ast_pillow(draw, node["base"], size, load_font, mono)
        scr_sz = max(8.0, size * 0.64)
        sw = sa = sd = 0.0
        pw = pa = pd = 0.0
        if node.get("sub"):
            sw, sa, sd = _measure_ast_pillow(draw, node["sub"], scr_sz, load_font, mono)
        if node.get("sup"):
            pw, pa, pd = _measure_ast_pillow(draw, node["sup"], scr_sz, load_font, mono)
        if node.get("limits"):
            w = max(bw, sw, pw) + size * 0.10
            asc = ba + (pa + pd + size * 0.10 if node.get("sup") else 0.0)
            desc = bd + (sa + sd + size * 0.10 if node.get("sub") else 0.0)
            return (w, asc, desc)
        w = bw + max(sw, pw) + size * 0.06
        asc = max(ba, size * 0.42 + pa) if node.get("sup") else ba
        desc = max(bd, size * 0.28 + sd) if node.get("sub") else bd
        return (w, asc, desc)

    if ntype == "delim":
        bw, ba, bd = _measure_ast_pillow(draw, node["body"], size, load_font, mono)
        dw = size * 0.34
        lw = dw if node.get("left") else 0.0
        rw = dw if node.get("right") else 0.0
        return (lw + bw + rw + size * 0.08, ba + size * 0.08, bd + size * 0.08)

    if ntype == "matrix":
        rows = node.get("rows") or []
        if not rows:
            return (size, size * 0.7, size * 0.25)
        sub_sz = max(9.0, size * 0.86)
        n_cols = max(len(r) for r in rows)
        col_w = [0.0] * n_cols
        row_h: list[float] = []
        for r in rows:
            rh = sub_sz * 1.1
            for ci, cnode in enumerate(r):
                cw, ca, cd = _measure_ast_pillow(draw, cnode, sub_sz, load_font, mono)
                col_w[ci] = max(col_w[ci], cw)
                rh = max(rh, ca + cd + sub_sz * 0.24)
            row_h.append(rh)
        col_gap = size * 0.55
        total_w = sum(col_w) + max(0, n_cols - 1) * col_gap
        total_h = sum(row_h)
        lw = size * 0.42 if node.get("left") else 0.0
        rw = size * 0.42 if node.get("right") else 0.0
        axis_y = size * 0.28
        return (lw + total_w + rw + size * 0.16, total_h * 0.5 + axis_y, max(size * 0.25, total_h * 0.5 - axis_y))

    return (0.0, size * 0.7, size * 0.25)


def _draw_delim_pillow(
    draw: ImageDraw.ImageDraw,
    ch: str,
    x: float,
    top: float,
    bottom: float,
    w: float,
    col_rgba: tuple[int, int, int, int],
    lw: int,
) -> None:
    if not ch:
        return
    h = max(4.0, bottom - top)
    mid = 0.5 * (top + bottom)
    cx = x + w * 0.5
    if ch == "|":
        draw.line([(cx, top), (cx, bottom)], fill=col_rgba, width=lw)
    elif ch == "‖":
        draw.line([(cx - lw * 1.1, top), (cx - lw * 1.1, bottom)], fill=col_rgba, width=lw)
        draw.line([(cx + lw * 1.1, top), (cx + lw * 1.1, bottom)], fill=col_rgba, width=lw)
    elif ch == "[":
        draw.line([(x + w * 0.85, top), (x + w * 0.25, top), (x + w * 0.25, bottom), (x + w * 0.85, bottom)], fill=col_rgba, width=lw)
    elif ch == "]":
        draw.line([(x + w * 0.15, top), (x + w * 0.75, top), (x + w * 0.75, bottom), (x + w * 0.15, bottom)], fill=col_rgba, width=lw)
    elif ch in ("(", ")"):
        sign = 1.0 if ch == "(" else -1.0
        pts: list[tuple[float, float]] = []
        steps = 12
        for i in range(steps + 1):
            u = i / steps
            yy = top + u * h
            curve = 4.0 * u * (1.0 - u)
            xx = cx + sign * (w * 0.34 - curve * w * 0.52)
            pts.append((xx, yy))
        draw.line(pts, fill=col_rgba, width=lw)
    elif ch in ("{", "}"):
        sign = 1.0 if ch == "{" else -1.0
        pts = [
            (cx + sign * w * 0.32, top),
            (cx, top + h * 0.12),
            (cx, mid - h * 0.08),
            (cx - sign * w * 0.32, mid),
            (cx, mid + h * 0.08),
            (cx, bottom - h * 0.12),
            (cx + sign * w * 0.32, bottom),
        ]
        draw.line(pts, fill=col_rgba, width=lw)
    elif ch in ("⟨", "⟩"):
        sign = 1.0 if ch == "⟨" else -1.0
        draw.line(
            [(cx + sign * w * 0.32, top), (cx - sign * w * 0.28, mid), (cx + sign * w * 0.32, bottom)],
            fill=col_rgba,
            width=lw,
        )


def _draw_ast_pillow(
    draw: ImageDraw.ImageDraw,
    node: dict[str, Any],
    x: float,
    baseline_y: float,
    size: float,
    color_hex: str,
    alpha: float,
    load_font: Callable[..., Any],
    rgba: Callable[[str, float], tuple[int, int, int, int]],
    mono: bool,
    s: float,
) -> float:
    """Draw a TeX AST node at `(x, baseline_y)` and return its rendered width."""
    ntype = node.get("type", "")
    col_rgba = rgba(color_hex, alpha)
    lw = max(1, int(round(max(1.1, size * 0.065))))

    if ntype == "row":
        cx = x
        for it in node.get("items") or []:
            pad = size * 0.22 if it.get("bin") else (size * 0.12 if it.get("op") else 0.0)
            cx += pad
            w = _draw_ast_pillow(draw, it, cx, baseline_y, size, color_hex, alpha, load_font, rgba, mono, s)
            cx += w + pad
        return cx - x

    if ntype in ("sym", "text"):
        val = str(node.get("value", ""))
        big = bool(node.get("big"))
        eff_sz = size * (1.45 if big and len(val) == 1 else 1.0)
        st = str(node.get("style", "upright"))
        font = _get_math_font(eff_sz, st, mono, load_font)
        y_off = eff_sz * 0.10 if (big and len(val) == 1) else 0.0
        draw.text((x, baseline_y + y_off), val, fill=col_rgba, font=font, anchor="ls")
        return float(draw.textlength(val, font=font)) if val else 0.0

    if ntype == "space":
        return max(0.0, float(node.get("em", 0.3)) * size)

    if ntype == "color":
        sub_col = str(node.get("color") or color_hex)
        return _draw_ast_pillow(draw, node["body"], x, baseline_y, size, sub_col, alpha, load_font, rgba, mono, s)

    if ntype == "accent":
        bw, ba, bd = _measure_ast_pillow(draw, node["body"], size, load_font, mono)
        _draw_ast_pillow(draw, node["body"], x, baseline_y, size, color_hex, alpha, load_font, rgba, mono, s)
        acc = node.get("accent", "")
        ay = baseline_y - ba - size * 0.08
        if acc == "underline":
            uy = baseline_y + bd + size * 0.06
            draw.line([(x, uy), (x + bw, uy)], fill=col_rgba, width=lw)
        elif acc in ("bar", "overline"):
            draw.line([(x, ay), (x + bw, ay)], fill=col_rgba, width=lw)
        elif acc == "vec":
            draw.line([(x, ay), (x + bw, ay)], fill=col_rgba, width=lw)
            draw.line([(x + bw - size * 0.16, ay - size * 0.10), (x + bw, ay), (x + bw - size * 0.16, ay + size * 0.10)], fill=col_rgba, width=lw)
        elif acc in ("hat", "widehat"):
            draw.line([(x, ay + size * 0.08), (x + bw * 0.5, ay - size * 0.12), (x + bw, ay + size * 0.08)], fill=col_rgba, width=lw)
        elif acc in ("dot", "ddot"):
            r = max(1.2, size * 0.06)
            xs = [x + bw * 0.5] if acc == "dot" else [x + bw * 0.34, x + bw * 0.66]
            for dx in xs:
                draw.ellipse([dx - r, ay - r, dx + r, ay + r], fill=col_rgba)
        return max(bw, size * 0.45)

    if ntype == "frac":
        sub_sz = max(9.0, size * 0.80)
        nw, na, nd = _measure_ast_pillow(draw, node["num"], sub_sz, load_font, mono)
        dw, da, dd = _measure_ast_pillow(draw, node["den"], sub_sz, load_font, mono)
        w = max(nw, dw) + size * 0.30
        bar_y = baseline_y - size * 0.28
        gap = size * 0.14
        _draw_ast_pillow(draw, node["num"], x + (w - nw) * 0.5, bar_y - gap - nd, sub_sz, color_hex, alpha, load_font, rgba, mono, s)
        if node.get("bar") is not False:
            draw.line([(x + size * 0.06, bar_y), (x + w - size * 0.06, bar_y)], fill=col_rgba, width=lw)
        _draw_ast_pillow(draw, node["den"], x + (w - dw) * 0.5, bar_y + gap + da, sub_sz, color_hex, alpha, load_font, rgba, mono, s)
        return w

    if ntype == "sqrt":
        bw, ba, bd = _measure_ast_pillow(draw, node["body"], size, load_font, mono)
        hook_w = size * 0.55
        if node.get("index"):
            idx_sz = max(8.0, size * 0.56)
            iw, _, _ = _measure_ast_pillow(draw, node["index"], idx_sz, load_font, mono)
            hook_w = max(hook_w, iw + size * 0.25)
            _draw_ast_pillow(draw, node["index"], x, baseline_y - ba * 0.55, idx_sz, color_hex, alpha, load_font, rgba, mono, s)
        top_y = baseline_y - ba - size * 0.14
        bot_y = baseline_y + bd * 0.55
        pts = [
            (x + hook_w * 0.15, baseline_y - ba * 0.25),
            (x + hook_w * 0.45, bot_y),
            (x + hook_w * 0.88, top_y),
            (x + hook_w + bw + size * 0.10, top_y),
        ]
        draw.line(pts, fill=col_rgba, width=lw)
        _draw_ast_pillow(draw, node["body"], x + hook_w, baseline_y, size, color_hex, alpha, load_font, rgba, mono, s)
        return hook_w + bw + size * 0.18

    if ntype == "script":
        bw, ba, bd = _measure_ast_pillow(draw, node["base"], size, load_font, mono)
        scr_sz = max(8.0, size * 0.64)
        sw = sa = sd = 0.0
        pw = pa = pd = 0.0
        if node.get("sub"):
            sw, sa, sd = _measure_ast_pillow(draw, node["sub"], scr_sz, load_font, mono)
        if node.get("sup"):
            pw, pa, pd = _measure_ast_pillow(draw, node["sup"], scr_sz, load_font, mono)
        if node.get("limits"):
            w = max(bw, sw, pw) + size * 0.10
            _draw_ast_pillow(draw, node["base"], x + (w - bw) * 0.5, baseline_y, size, color_hex, alpha, load_font, rgba, mono, s)
            if node.get("sup"):
                _draw_ast_pillow(draw, node["sup"], x + (w - pw) * 0.5, baseline_y - ba - pd - size * 0.06, scr_sz, color_hex, alpha, load_font, rgba, mono, s)
            if node.get("sub"):
                _draw_ast_pillow(draw, node["sub"], x + (w - sw) * 0.5, baseline_y + bd + sa + size * 0.06, scr_sz, color_hex, alpha, load_font, rgba, mono, s)
            return w
        _draw_ast_pillow(draw, node["base"], x, baseline_y, size, color_hex, alpha, load_font, rgba, mono, s)
        sx = x + bw + size * 0.04
        if node.get("sup"):
            _draw_ast_pillow(draw, node["sup"], sx, baseline_y - size * 0.42, scr_sz, color_hex, alpha, load_font, rgba, mono, s)
        if node.get("sub"):
            _draw_ast_pillow(draw, node["sub"], sx, baseline_y + size * 0.26, scr_sz, color_hex, alpha, load_font, rgba, mono, s)
        return bw + max(sw, pw) + size * 0.06

    if ntype == "delim":
        bw, ba, bd = _measure_ast_pillow(draw, node["body"], size, load_font, mono)
        dw = size * 0.34
        ld = str(node.get("left", ""))
        rd = str(node.get("right", ""))
        top = baseline_y - ba - size * 0.04
        bot = baseline_y + bd + size * 0.04
        cx = x
        if ld:
            _draw_delim_pillow(draw, ld, cx, top, bot, dw, col_rgba, lw)
            cx += dw
        cx += size * 0.04
        _draw_ast_pillow(draw, node["body"], cx, baseline_y, size, color_hex, alpha, load_font, rgba, mono, s)
        cx += bw + size * 0.04
        if rd:
            _draw_delim_pillow(draw, rd, cx, top, bot, dw, col_rgba, lw)
            cx += dw
        return cx - x

    if ntype == "matrix":
        rows = node.get("rows") or []
        if not rows:
            return size
        sub_sz = max(9.0, size * 0.86)
        n_cols = max(len(r) for r in rows)
        col_w = [0.0] * n_cols
        row_h: list[float] = []
        row_asc: list[float] = []
        for r in rows:
            rh = sub_sz * 1.1
            ra = sub_sz * 0.72
            for ci, cnode in enumerate(r):
                cw, ca, cd = _measure_ast_pillow(draw, cnode, sub_sz, load_font, mono)
                col_w[ci] = max(col_w[ci], cw)
                rh = max(rh, ca + cd + sub_sz * 0.24)
                ra = max(ra, ca)
            row_h.append(rh)
            row_asc.append(ra)
        col_gap = size * 0.55
        total_w = sum(col_w) + max(0, n_cols - 1) * col_gap
        total_h = sum(row_h)
        dw = size * 0.42
        ld = str(node.get("left", ""))
        rd = str(node.get("right", ""))
        top = baseline_y - size * 0.28 - total_h * 0.5
        bot = top + total_h
        cx = x
        if ld:
            _draw_delim_pillow(draw, ld, cx, top, bot, dw, col_rgba, lw)
            cx += dw
        cx += size * 0.08
        ry = top
        for ri, r in enumerate(rows):
            rb = ry + row_asc[ri] + sub_sz * 0.10
            rx = cx
            for ci, cnode in enumerate(r):
                cw, _, _ = _measure_ast_pillow(draw, cnode, sub_sz, load_font, mono)
                _draw_ast_pillow(draw, cnode, rx + (col_w[ci] - cw) * 0.5, rb, sub_sz, color_hex, alpha, load_font, rgba, mono, s)
                rx += col_w[ci] + col_gap
            ry += row_h[ri]
        cx += total_w + size * 0.08
        if rd:
            _draw_delim_pillow(draw, rd, cx, top, bot, dw, col_rgba, lw)
            cx += dw
        return cx - x

    return 0.0


def _render_tex_pillow(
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
    ink_hex = cs["reverse_ink"] if is_rev else cs["text"]
    muted_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    accent_hex = cs["reverse_ink"] if is_rev else cs["accent"]
    ink_op = cs["text_opacity"]

    label = str(cell.get("label", "")).strip()
    pad_x = 18.0 * s
    top_y = 16.0 * s
    if label:
        f_title = load_font(max(11, int(round(13.0 * fscale * s))), bold=True, mono=is_mono)
        tdraw.text((pad_x, top_y), label, fill=rgba(cs["reverse_ink"] if is_rev else cs["accent"], 0.95), font=f_title)
        top_y += 26.0 * fscale * s

    lines = cell.get("lines") or []
    if not lines:
        return

    align = str(cell.get("align", "center"))
    base_sz = float(cell.get("font_size", 20.0)) * fscale * s
    line_sp = float(cell.get("line_spacing", 1.6))
    numbered = bool(cell.get("numbered", False))
    avail_w = max(40.0, float(cw) - pad_x * 2.0)
    avail_h = max(30.0, float(ch) - top_y - 16.0 * s)

    f_num = load_font(max(9, int(round(11.0 * fscale * s))), bold=True, mono=True)
    f_note = load_font(max(9, int(round(11.0 * fscale * s))), bold=False, mono=is_mono)
    num_w = (28.0 * fscale * s) if numbered else 0.0
    max_note_w = max(
        (float(tdraw.textlength(str(ln.get("note", "")), font=f_note)) + 16.0 * s if str(ln.get("note", "")).strip() else 0.0)
        for ln in lines
    )
    math_avail_w = max(30.0, avail_w - num_w - max_note_w - 8.0 * s)

    # Measure all lines at base_sz and compute uniform fit scale
    metrics = [_measure_ast_pillow(tdraw, ln.get("display_ast") or ln["ast"], base_sz, load_font, is_mono) for ln in lines]
    max_w = max((m[0] for m in metrics), default=1.0)
    total_h = sum((m[1] + m[2]) for m in metrics) + max(0, len(lines) - 1) * base_sz * (line_sp - 1.0)
    scale = min(1.0, math_avail_w / max(1.0, max_w), avail_h / max(1.0, total_h))
    eff_sz = max(9.0, base_sz * scale)

    metrics = [_measure_ast_pillow(tdraw, ln.get("display_ast") or ln["ast"], eff_sz, load_font, is_mono) for ln in lines]
    gap_y = eff_sz * max(0.25, line_sp - 1.0)
    total_h = sum((m[1] + m[2]) for m in metrics) + max(0, len(lines) - 1) * gap_y
    cur_y = top_y + max(0.0, (avail_h - total_h) * 0.5)

    for idx, (ln, (mw, ma, md)) in enumerate(zip(lines, metrics)):
        row_h = ma + md
        baseline_y = cur_y + ma
        row_col = str(ln.get("color") or ink_hex)
        if ln.get("highlighted"):
            pad_r = 6.0 * s
            tdraw.rounded_rectangle(
                [pad_x - pad_r, cur_y - pad_r * 0.6, float(cw) - pad_x + pad_r, cur_y + row_h + pad_r * 0.6],
                radius=max(4, int(round(7.0 * s))),
                fill=rgba(accent_hex, 0.14 if not is_rev else 0.18),
                outline=rgba(accent_hex, 0.45),
                width=max(1, int(round(1.0 * s))),
            )

        if numbered:
            tdraw.text(
                (pad_x, baseline_y),
                f"({idx + 1})",
                fill=rgba(muted_hex, 0.72),
                font=f_num,
                anchor="ls",
            )

        math_left = pad_x + num_w
        if align == "left":
            mx = math_left
        elif align == "right":
            mx = math_left + math_avail_w - mw
        else:
            mx = math_left + (math_avail_w - mw) * 0.5

        _draw_ast_pillow(
            tdraw,
            ln.get("display_ast") or ln["ast"],
            mx,
            baseline_y,
            eff_sz,
            row_col,
            ink_op,
            load_font,
            rgba,
            is_mono,
            s,
        )

        note = str(ln.get("note", "")).strip()
        if note:
            tdraw.text(
                (float(cw) - pad_x, baseline_y),
                note,
                fill=rgba(muted_hex, 0.78),
                font=f_note,
                anchor="rs",
            )
        cur_y += row_h + gap_y


# ---------------------------------------------------------------------------
# Vector SVG Renderer for Tex
# ---------------------------------------------------------------------------


def _measure_ast_svg(node: dict[str, Any], size: float) -> tuple[float, float, float]:
    ntype = node.get("type", "")
    if ntype == "row":
        w = 0.0
        asc = size * 0.72
        desc = size * 0.25
        for it in node.get("items") or []:
            iw, ia, id_ = _measure_ast_svg(it, size)
            pad = size * 0.22 if it.get("bin") else (size * 0.12 if it.get("op") else 0.0)
            w += iw + pad * 2.0
            asc = max(asc, ia)
            desc = max(desc, id_)
        return (w, asc, desc)
    if ntype in ("sym", "text"):
        val = str(node.get("value", ""))
        big = bool(node.get("big"))
        eff_sz = size * (1.45 if big and len(val) == 1 else 1.0)
        return (len(val) * eff_sz * 0.58, eff_sz * 0.78, eff_sz * 0.26)
    if ntype == "space":
        return (max(0.0, float(node.get("em", 0.3)) * size), size * 0.5, 0.0)
    if ntype == "color":
        return _measure_ast_svg(node["body"], size)
    if ntype == "accent":
        bw, ba, bd = _measure_ast_svg(node["body"], size)
        return (max(bw, size * 0.45), ba + size * 0.28, bd + (size * 0.20 if node.get("accent") == "underline" else 0.0))
    if ntype == "frac":
        sub_sz = max(9.0, size * 0.80)
        nw, na, nd = _measure_ast_svg(node["num"], sub_sz)
        dw, da, dd = _measure_ast_svg(node["den"], sub_sz)
        axis_y = size * 0.28
        gap = size * 0.14
        return (max(nw, dw) + size * 0.30, axis_y + gap + na + nd, max(size * 0.25, gap + da + dd - axis_y))
    if ntype == "sqrt":
        bw, ba, bd = _measure_ast_svg(node["body"], size)
        return (size * 0.55 + bw + size * 0.18, ba + size * 0.24, bd + size * 0.05)
    if ntype == "script":
        bw, ba, bd = _measure_ast_svg(node["base"], size)
        scr_sz = max(8.0, size * 0.64)
        sw, sa, sd = _measure_ast_svg(node["sub"], scr_sz) if node.get("sub") else (0.0, 0.0, 0.0)
        pw, pa, pd = _measure_ast_svg(node["sup"], scr_sz) if node.get("sup") else (0.0, 0.0, 0.0)
        if node.get("limits"):
            return (max(bw, sw, pw) + size * 0.10, ba + (pa + pd + size * 0.10 if node.get("sup") else 0.0), bd + (sa + sd + size * 0.10 if node.get("sub") else 0.0))
        return (bw + max(sw, pw) + size * 0.06, max(ba, size * 0.42 + pa) if node.get("sup") else ba, max(bd, size * 0.28 + sd) if node.get("sub") else bd)
    if ntype == "delim":
        bw, ba, bd = _measure_ast_svg(node["body"], size)
        dw = size * 0.34
        return ((dw if node.get("left") else 0.0) + bw + (dw if node.get("right") else 0.0) + size * 0.08, ba + size * 0.08, bd + size * 0.08)
    if ntype == "matrix":
        rows = node.get("rows") or []
        if not rows:
            return (size, size * 0.7, size * 0.25)
        sub_sz = max(9.0, size * 0.86)
        n_cols = max(len(r) for r in rows)
        col_w = [0.0] * n_cols
        row_h: list[float] = []
        for r in rows:
            rh = sub_sz * 1.1
            for ci, cnode in enumerate(r):
                cw, ca, cd = _measure_ast_svg(cnode, sub_sz)
                col_w[ci] = max(col_w[ci], cw)
                rh = max(rh, ca + cd + sub_sz * 0.24)
            row_h.append(rh)
        total_w = sum(col_w) + max(0, n_cols - 1) * size * 0.55
        total_h = sum(row_h)
        lw = size * 0.42 if node.get("left") else 0.0
        rw = size * 0.42 if node.get("right") else 0.0
        return (lw + total_w + rw + size * 0.16, total_h * 0.5 + size * 0.28, max(size * 0.25, total_h * 0.5 - size * 0.28))
    return (0.0, size * 0.7, size * 0.25)


def _draw_ast_svg(
    out: list[str],
    node: dict[str, Any],
    x: float,
    baseline_y: float,
    size: float,
    color_hex: str,
    alpha: float,
    font_family: str,
) -> float:
    ntype = node.get("type", "")
    col = html.escape(color_hex)
    lw = max(1.0, size * 0.065)

    if ntype == "row":
        cx = x
        for it in node.get("items") or []:
            pad = size * 0.22 if it.get("bin") else (size * 0.12 if it.get("op") else 0.0)
            cx += pad
            w = _draw_ast_svg(out, it, cx, baseline_y, size, color_hex, alpha, font_family)
            cx += w + pad
        return cx - x
    if ntype in ("sym", "text"):
        val = str(node.get("value", ""))
        big = bool(node.get("big"))
        eff_sz = size * (1.45 if big and len(val) == 1 else 1.0)
        fstyle = "italic" if node.get("style") == "italic" else "normal"
        fweight = "700" if node.get("style") == "bold" else "400"
        y_off = eff_sz * 0.10 if (big and len(val) == 1) else 0.0
        out.append(
            f'    <text x="{x:.1f}" y="{baseline_y + y_off:.1f}" fill="{col}" fill-opacity="{alpha:.2f}" '
            f'font-family="{font_family}" font-size="{eff_sz:.1f}" font-style="{fstyle}" font-weight="{fweight}">'
            f'{html.escape(val)}</text>'
        )
        return len(val) * eff_sz * 0.58
    if ntype == "space":
        return max(0.0, float(node.get("em", 0.3)) * size)
    if ntype == "color":
        return _draw_ast_svg(out, node["body"], x, baseline_y, size, str(node.get("color") or color_hex), alpha, font_family)
    if ntype == "accent":
        bw, ba, bd = _measure_ast_svg(node["body"], size)
        _draw_ast_svg(out, node["body"], x, baseline_y, size, color_hex, alpha, font_family)
        acc = node.get("accent", "")
        ay = baseline_y - ba - size * 0.08
        if acc == "underline":
            uy = baseline_y + bd + size * 0.06
            out.append(f'    <line x1="{x:.1f}" y1="{uy:.1f}" x2="{x + bw:.1f}" y2="{uy:.1f}" stroke="{col}" stroke-width="{lw:.2f}" />')
        else:
            out.append(f'    <line x1="{x:.1f}" y1="{ay:.1f}" x2="{x + bw:.1f}" y2="{ay:.1f}" stroke="{col}" stroke-width="{lw:.2f}" />')
        return max(bw, size * 0.45)
    if ntype == "frac":
        sub_sz = max(9.0, size * 0.80)
        nw, na, nd = _measure_ast_svg(node["num"], sub_sz)
        dw, da, dd = _measure_ast_svg(node["den"], sub_sz)
        w = max(nw, dw) + size * 0.30
        bar_y = baseline_y - size * 0.28
        gap = size * 0.14
        _draw_ast_svg(out, node["num"], x + (w - nw) * 0.5, bar_y - gap - nd, sub_sz, color_hex, alpha, font_family)
        if node.get("bar") is not False:
            out.append(f'    <line x1="{x + size * 0.06:.1f}" y1="{bar_y:.1f}" x2="{x + w - size * 0.06:.1f}" y2="{bar_y:.1f}" stroke="{col}" stroke-width="{lw:.2f}" />')
        _draw_ast_svg(out, node["den"], x + (w - dw) * 0.5, bar_y + gap + da, sub_sz, color_hex, alpha, font_family)
        return w
    if ntype == "sqrt":
        bw, ba, bd = _measure_ast_svg(node["body"], size)
        hook_w = size * 0.55
        top_y = baseline_y - ba - size * 0.14
        bot_y = baseline_y + bd * 0.55
        d_str = f"M {x + hook_w * 0.15:.1f} {baseline_y - ba * 0.25:.1f} L {x + hook_w * 0.45:.1f} {bot_y:.1f} L {x + hook_w * 0.88:.1f} {top_y:.1f} L {x + hook_w + bw + size * 0.10:.1f} {top_y:.1f}"
        out.append(f'    <path d="{d_str}" fill="none" stroke="{col}" stroke-width="{lw:.2f}" stroke-linejoin="round" />')
        _draw_ast_svg(out, node["body"], x + hook_w, baseline_y, size, color_hex, alpha, font_family)
        return hook_w + bw + size * 0.18
    if ntype == "script":
        bw, ba, bd = _measure_ast_svg(node["base"], size)
        scr_sz = max(8.0, size * 0.64)
        sw, sa, sd = _measure_ast_svg(node["sub"], scr_sz) if node.get("sub") else (0.0, 0.0, 0.0)
        pw, pa, pd = _measure_ast_svg(node["sup"], scr_sz) if node.get("sup") else (0.0, 0.0, 0.0)
        if node.get("limits"):
            w = max(bw, sw, pw) + size * 0.10
            _draw_ast_svg(out, node["base"], x + (w - bw) * 0.5, baseline_y, size, color_hex, alpha, font_family)
            if node.get("sup"):
                _draw_ast_svg(out, node["sup"], x + (w - pw) * 0.5, baseline_y - ba - pd - size * 0.06, scr_sz, color_hex, alpha, font_family)
            if node.get("sub"):
                _draw_ast_svg(out, node["sub"], x + (w - sw) * 0.5, baseline_y + bd + sa + size * 0.06, scr_sz, color_hex, alpha, font_family)
            return w
        _draw_ast_svg(out, node["base"], x, baseline_y, size, color_hex, alpha, font_family)
        sx = x + bw + size * 0.04
        if node.get("sup"):
            _draw_ast_svg(out, node["sup"], sx, baseline_y - size * 0.42, scr_sz, color_hex, alpha, font_family)
        if node.get("sub"):
            _draw_ast_svg(out, node["sub"], sx, baseline_y + size * 0.26, scr_sz, color_hex, alpha, font_family)
        return bw + max(sw, pw) + size * 0.06
    if ntype == "delim":
        bw, ba, bd = _measure_ast_svg(node["body"], size)
        dw = size * 0.34
        cx = x
        if node.get("left"):
            out.append(f'    <text x="{cx:.1f}" y="{baseline_y:.1f}" fill="{col}" font-family="{font_family}" font-size="{(ba + bd):.1f}">{html.escape(str(node["left"]))}</text>')
            cx += dw
        cx += size * 0.04
        _draw_ast_svg(out, node["body"], cx, baseline_y, size, color_hex, alpha, font_family)
        cx += bw + size * 0.04
        if node.get("right"):
            out.append(f'    <text x="{cx:.1f}" y="{baseline_y:.1f}" fill="{col}" font-family="{font_family}" font-size="{(ba + bd):.1f}">{html.escape(str(node["right"]))}</text>')
            cx += dw
        return cx - x
    if ntype == "matrix":
        rows = node.get("rows") or []
        if not rows:
            return size
        sub_sz = max(9.0, size * 0.86)
        n_cols = max(len(r) for r in rows)
        col_w = [0.0] * n_cols
        row_h: list[float] = []
        row_asc: list[float] = []
        for r in rows:
            rh = sub_sz * 1.1
            ra = sub_sz * 0.72
            for ci, cnode in enumerate(r):
                cw, ca, cd = _measure_ast_svg(cnode, sub_sz)
                col_w[ci] = max(col_w[ci], cw)
                rh = max(rh, ca + cd + sub_sz * 0.24)
                ra = max(ra, ca)
            row_h.append(rh)
            row_asc.append(ra)
        col_gap = size * 0.55
        total_w = sum(col_w) + max(0, n_cols - 1) * col_gap
        total_h = sum(row_h)
        dw = size * 0.42
        top = baseline_y - size * 0.28 - total_h * 0.5
        cx = x + (dw if node.get("left") else 0.0) + size * 0.08
        ry = top
        for ri, r in enumerate(rows):
            rb = ry + row_asc[ri] + sub_sz * 0.10
            rx = cx
            for ci, cnode in enumerate(r):
                cw, _, _ = _measure_ast_svg(cnode, sub_sz)
                _draw_ast_svg(out, cnode, rx + (col_w[ci] - cw) * 0.5, rb, sub_sz, color_hex, alpha, font_family)
                rx += col_w[ci] + col_gap
            ry += row_h[ri]
        return (dw if node.get("left") else 0.0) + total_w + (dw if node.get("right") else 0.0) + size * 0.16
    return 0.0


def _render_tex_svg(
    cell: dict[str, Any],
    cs: dict[str, Any],
    rx: float,
    ry: float,
    rw: float,
    rh: float,
) -> list[str]:
    out: list[str] = []
    fscale = float(cs.get("font_scale", 1.0))
    cell_font = html.escape(str(cs.get("font", "Inter, sans-serif")), quote=True)
    is_rev = cs["variant"] == "reverse"
    ink_hex = cs["reverse_ink"] if is_rev else cs["text"]
    muted_hex = cs["reverse_ink"] if is_rev else cs["muted"]
    accent_hex = cs["reverse_ink"] if is_rev else cs["accent"]
    ink_op = cs["text_opacity"]

    pad_x = 18.0
    top_y = ry + 18.0
    label = str(cell.get("label", "")).strip()
    if label:
        out.append(
            f'    <text x="{rx + pad_x:.1f}" y="{top_y + 10.0:.1f}" fill="{html.escape(accent_hex)}" '
            f'font-family="{cell_font}" font-size="{13.0 * fscale:.1f}" font-weight="700">{html.escape(label)}</text>'
        )
        top_y += 26.0 * fscale

    lines = cell.get("lines") or []
    if not lines:
        return out

    align = str(cell.get("align", "center"))
    base_sz = float(cell.get("font_size", 20.0)) * fscale
    line_sp = float(cell.get("line_spacing", 1.6))
    numbered = bool(cell.get("numbered", False))
    avail_w = max(40.0, rw - pad_x * 2.0)
    avail_h = max(30.0, (ry + rh) - top_y - 16.0)
    num_w = 28.0 * fscale if numbered else 0.0
    max_note_w = max((len(str(ln.get("note", ""))) * 6.5 * fscale + 16.0 if str(ln.get("note", "")).strip() else 0.0) for ln in lines)
    math_avail_w = max(30.0, avail_w - num_w - max_note_w - 8.0)

    metrics = [_measure_ast_svg(ln.get("display_ast") or ln["ast"], base_sz) for ln in lines]
    max_w = max((m[0] for m in metrics), default=1.0)
    total_h = sum((m[1] + m[2]) for m in metrics) + max(0, len(lines) - 1) * base_sz * (line_sp - 1.0)
    scale = min(1.0, math_avail_w / max(1.0, max_w), avail_h / max(1.0, total_h))
    eff_sz = max(9.0, base_sz * scale)

    metrics = [_measure_ast_svg(ln.get("display_ast") or ln["ast"], eff_sz) for ln in lines]
    gap_y = eff_sz * max(0.25, line_sp - 1.0)
    total_h = sum((m[1] + m[2]) for m in metrics) + max(0, len(lines) - 1) * gap_y
    cur_y = top_y + max(0.0, (avail_h - total_h) * 0.5)

    for idx, (ln, (mw, ma, md)) in enumerate(zip(lines, metrics)):
        row_h = ma + md
        baseline_y = cur_y + ma
        row_col = str(ln.get("color") or ink_hex)
        if ln.get("highlighted"):
            out.append(
                f'    <rect x="{rx + pad_x - 6:.1f}" y="{cur_y - 4:.1f}" width="{rw - pad_x * 2 + 12:.1f}" '
                f'height="{row_h + 8:.1f}" rx="7" fill="{html.escape(accent_hex)}" fill-opacity="0.14" '
                f'stroke="{html.escape(accent_hex)}" stroke-opacity="0.45" stroke-width="1" />'
            )
        if numbered:
            out.append(
                f'    <text x="{rx + pad_x:.1f}" y="{baseline_y:.1f}" fill="{html.escape(muted_hex)}" '
                f'fill-opacity="0.72" font-family="monospace" font-size="{11.0 * fscale:.1f}" font-weight="700">({idx + 1})</text>'
            )
        math_left = rx + pad_x + num_w
        if align == "left":
            mx = math_left
        elif align == "right":
            mx = math_left + math_avail_w - mw
        else:
            mx = math_left + (math_avail_w - mw) * 0.5
        _draw_ast_svg(out, ln.get("display_ast") or ln["ast"], mx, baseline_y, eff_sz, row_col, ink_op, cell_font)
        note = str(ln.get("note", "")).strip()
        if note:
            out.append(
                f'    <text x="{rx + rw - pad_x:.1f}" y="{baseline_y:.1f}" text-anchor="end" '
                f'fill="{html.escape(muted_hex)}" fill-opacity="0.78" font-family="{cell_font}" '
                f'font-size="{11.0 * fscale:.1f}">{html.escape(note)}</text>'
            )
        cur_y += row_h + gap_y
    return out


# ---------------------------------------------------------------------------
# Terminal ANSI Unicode Math Renderer
# ---------------------------------------------------------------------------


def _render_tex_tui(
    cell: dict[str, Any],
    inner_w: int,
    inner_h: int,
    colors: dict[str, str],
    helpers: dict[str, Any],
) -> list[str]:
    del helpers
    ansi = bool(colors.get("reset"))
    rst = colors.get("reset", "")
    out: list[str] = []
    label = str(cell.get("label", "")).strip()
    accent = str(cell.get("color") or "#38bdf8")
    if label:
        out.append(_ansi_fg(accent, ansi, bold=True) + label[:inner_w] + rst)
        out.append("")

    numbered = bool(cell.get("numbered", False))
    align = str(cell.get("align", "center"))
    for idx, ln in enumerate(cell.get("lines") or []):
        if len(out) >= inner_h:
            break
        txt = ast_to_unicode_text(ln.get("display_ast") or ln.get("ast") or {})
        prefix = f"({idx + 1}) " if numbered else ""
        note = str(ln.get("note", "")).strip()
        suffix = f"   [{note}]" if note else ""
        full = (prefix + txt + suffix)[:inner_w]
        if align == "center":
            full = full.center(inner_w)
        elif align == "right":
            full = full.rjust(inner_w)
        col = str(ln.get("color") or "#f8fafc")
        out.append(_ansi_fg(col, ansi) + full + rst)

    while len(out) < inner_h:
        out.append("")
    return out[:inner_h]


register_chart_renderers(
    "tex",
    pillow=_render_tex_pillow,
    svg=_render_tex_svg,
    tui=_render_tex_tui,
)
