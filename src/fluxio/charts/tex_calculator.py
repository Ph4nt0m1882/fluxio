"""Fluxio `TexCalculator` (`Scene` family) — interactive LaTeX formula editor & live calculator."""

from __future__ import annotations

from collections.abc import Callable, Sequence
import re
from typing import Any

from .base import register_chart_renderers
from .families import Scene
from .tex import (
    _analyze_tex_lines,
    _format_tex_number,
    _render_tex_pillow,
    _render_tex_svg,
    _render_tex_tui,
    parse_tex_to_ast,
    strip_tex_delimiters,
)

TexCalculatorLineInput = (
    str
    | tuple[str, bool]
    | tuple[str, bool, str]
)

_RE_EMPTY_FN_PREFIX = re.compile(
    r"^\s*([A-Za-z][A-Za-z0-9_]*)\s*\(\s*([A-Za-z])\s*\)\s*=\s*$"
)


def _normalize_calc_entries(
    lines: str | Sequence[TexCalculatorLineInput],
) -> list[dict[str, Any]]:
    raw_items: list[TexCalculatorLineInput]
    if isinstance(lines, str):
        raw_items = [lines]
    else:
        raw_items = list(lines)
    if not raw_items:
        raw_items = [("", True, "")]

    out: list[dict[str, Any]] = []
    for item in raw_items:
        if isinstance(item, str):
            default_s = strip_tex_delimiters(item)
            editable = True
            edited_s = ""
        elif isinstance(item, tuple):
            if len(item) == 2:
                default_s = strip_tex_delimiters(str(item[0]))
                editable = bool(item[1])
                edited_s = ""
            elif len(item) >= 3:
                default_s = strip_tex_delimiters(str(item[0]))
                editable = bool(item[1])
                edited_s = strip_tex_delimiters(str(item[2]))
            else:
                default_s, editable, edited_s = "", True, ""
        else:
            default_s, editable, edited_s = strip_tex_delimiters(str(item)), True, ""
        # Preserve trailing space on default prefix like `"f(x) = "`
        if isinstance(item, tuple) and len(item) >= 1 and str(item[0]).endswith(" ") and default_s and not default_s.endswith(" "):
            default_s = default_s + " "
        elif isinstance(item, str) and item.endswith(" ") and default_s and not default_s.endswith(" "):
            default_s = default_s + " "
        out.append(
            {
                "default": default_s,
                "editable": editable,
                "edited": edited_s,
            }
        )
    return out


class TexCalculator(Scene):
    """Interactive LaTeX formula editor & live calculator (`default`, `edited`, `calculated`).

    Each entry can be a string or a tuple `(default_tex, editable)` / `(default_tex, editable, initial_edited)`.
    Set `add=True` to allow users to append/remove additional lines interactively.
    Pass a `TexCalculator` directly into `fig.plot(calc, ...)` so editing any function updates the curve live!
    """

    kind = "tex_calculator"

    def __init__(
        self,
        lines: str | Sequence[TexCalculatorLineInput] = (("", True, ""),),
        *,
        add: bool = True,
        label: str = "",
        align: str = "left",
        font_size: float = 20.0,
        line_spacing: float = 1.65,
        numbered: bool = False,
        notes: Sequence[str] | None = None,
        colors: Sequence[str | None] | None = None,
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
        self.add: bool = bool(add)
        al = str(align).strip().lower()
        self.align: str = al if al in ("left", "center", "right") else "left"
        self.font_size: float = max(10.0, min(64.0, float(font_size)))
        self.line_spacing: float = max(1.1, min(3.0, float(line_spacing)))
        self.numbered: bool = bool(numbered)
        self.notes: list[str] = [str(n) for n in notes] if notes is not None else []
        self.colors: list[str | None] = (
            [str(c) if c is not None else None for c in colors] if colors is not None else []
        )
        self._entries: list[dict[str, Any]] = _normalize_calc_entries(lines)

    @property
    def is_dynamic(self) -> bool:
        return False

    def _combined_raw_lines(self) -> list[str]:
        return [f"{e['default']}{e['edited']}" for e in self._entries]

    @property
    def default(self) -> list[str]:
        """Developer-imposed default TeX prefix for each line."""
        return [str(e["default"]) for e in self._entries]

    @property
    def edited(self) -> list[str]:
        """User-edited TeX suffix for each line."""
        return [str(e["edited"]) for e in self._entries]

    @property
    def calculated(self) -> list[float | None]:
        """Evaluated numeric result for each line (`None` when a line is a definition or non-numeric)."""
        analyzed = _analyze_tex_lines(self._combined_raw_lines())["analyzed"]
        out: list[float | None] = []
        for item in analyzed:
            sm = item.get("semantic")
            if isinstance(sm, dict):
                if sm.get("kind") == "fn_eval":
                    out.append(float(sm["y"]))
                    continue
                if sm.get("kind") in ("expr_eval", "integral_eval"):
                    out.append(float(sm["value"]))
                    continue
            out.append(None)
        return out

    @property
    def functions(self) -> dict[str, Callable[[float], float]]:
        return {k: v[2] for k, v in _analyze_tex_lines(self._combined_raw_lines())["fn_defs"].items()}

    @property
    def fn_definitions(self) -> dict[str, tuple[str, str, Callable[[float], float]]]:
        defs = dict(_analyze_tex_lines(self._combined_raw_lines())["fn_defs"])
        # Also expose empty developer prefixes like `("f(x) = ", True)` so `fig.plot(calc)` can bind immediately!
        for e in self._entries:
            comb = f"{e['default']}{e['edited']}".strip()
            m_empty = _RE_EMPTY_FN_PREFIX.match(comb)
            if m_empty and m_empty.group(1) not in defs:
                fn_name, var_name = m_empty.group(1), m_empty.group(2)
                defs[fn_name] = (var_name, "", lambda _x: float("nan"))
        return defs

    @property
    def fn2d_definitions(self) -> dict[str, tuple[str, str, str, Callable[[float, float], float]]]:
        return _analyze_tex_lines(self._combined_raw_lines())["fn2d_defs"]

    @property
    def sequences(self) -> dict[str, tuple[str, Callable[[int], float]]]:
        return _analyze_tex_lines(self._combined_raw_lines())["seq_defs"]

    @property
    def points(self) -> dict[str, tuple[float, float]]:
        return _analyze_tex_lines(self._combined_raw_lines())["points"]

    @property
    def polygons(self) -> dict[str, list[tuple[str, float, float]]]:
        return _analyze_tex_lines(self._combined_raw_lines())["polygons"]

    @property
    def matrices(self) -> dict[str, list[list[float]]]:
        return _analyze_tex_lines(self._combined_raw_lines())["matrices"]

    @property
    def vector_fields(self) -> dict[str, tuple[str, str, str, str, Callable[[float, float], tuple[float, float]]]]:
        return _analyze_tex_lines(self._combined_raw_lines())["vector_fields"]

    def sample_points(self) -> list[tuple[str, float, float]]:
        return _analyze_tex_lines(self._combined_raw_lines())["sample_points"]

    def _build_lines_payload(self) -> list[dict[str, Any]]:
        analyzed = _analyze_tex_lines(self._combined_raw_lines())["analyzed"]
        out: list[dict[str, Any]] = []
        for idx, (entry, item) in enumerate(zip(self._entries, analyzed)):
            sm = item.get("semantic")
            calc_str: str | None = None
            if isinstance(sm, dict):
                if sm.get("kind") == "fn_eval" and sm.get("auto_completed"):
                    calc_str = _format_tex_number(float(sm["y"]))
                elif sm.get("kind") in ("expr_eval", "integral_eval") and sm.get("auto_completed"):
                    calc_str = _format_tex_number(float(sm["value"]))
            out.append(
                {
                    "id": f"calc_line_{idx}",
                    "index": idx,
                    "default": entry["default"],
                    "edited": entry["edited"],
                    "editable": bool(entry["editable"]),
                    "calculated": calc_str,
                    "committed": True,
                    "user_added": False,
                    "raw": item["raw"],
                    "display_raw": item["display_raw"],
                    "ast": parse_tex_to_ast(item["raw"]),
                    "display_ast": parse_tex_to_ast(item["display_raw"]),
                    "semantic": sm,
                    "note": self.notes[idx] if idx < len(self.notes) else "",
                    "color": self.colors[idx] if idx < len(self.colors) else None,
                    "highlighted": False,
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
        del theme_dict, t, step_index, bake_duration, fps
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
            "dynamic": False,
            "add": self.add,
            "align": self.align,
            "font_size": self.font_size,
            "line_spacing": self.line_spacing,
            "numbered": self.numbered,
            "lines": self._build_lines_payload(),
        }


def tex_calculator(
    lines: str | Sequence[TexCalculatorLineInput] = (("", True, ""),),
    *,
    add: bool = True,
    label: str = "",
    align: str = "left",
    font_size: float = 20.0,
    line_spacing: float = 1.65,
    numbered: bool = False,
    notes: Sequence[str] | None = None,
    colors: Sequence[str | None] | None = None,
    color: str | None = None,
    style: dict[str, Any] | None = None,
    description: str = "",
) -> TexCalculator:
    """Create a standalone interactive `TexCalculator` formula editor & live calculator."""
    return TexCalculator(
        lines,
        add=add,
        label=label,
        align=align,
        font_size=font_size,
        line_spacing=line_spacing,
        numbered=numbered,
        notes=notes,
        colors=colors,
        color=color,
        style=style,
        description=description,
    )


register_chart_renderers(
    "tex_calculator",
    pillow=_render_tex_pillow,
    svg=_render_tex_svg,
    tui=_render_tex_tui,
)
