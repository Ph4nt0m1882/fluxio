"""Core Figure container: subplot grid, `.style(...)`, hybrid `Visual` composition, and exports."""

from __future__ import annotations

import inspect
import json
import sys
import time
import uuid
from collections.abc import Iterator, Mapping, MutableMapping, Sequence
from pathlib import Path
from typing import Any

from .charts import (
    Axis2D,
    Bar,
    Bar3D,
    Boxplot,
    BrokenBarh,
    Candlestick,
    Gauge,
    StateTimeline,
    StatusHistory,
    Table,
    Traces,
    FlameGraph,
    Model3D,
    Pavage,
    bar_gauge as _bar_gauge_factory,
    Colormesh,
    Contour,
    Correlogram,
    CrossSpectrum,
    Ecdf,
    Errorbar,
    Eventplot,
    Geomap,
    Hexbin,
    Hist,
    Hist2D,
    Image,
    Matrix,
    NodeGraph,
    Number,
    NumberSource,
    Pie,
    Plot,
    Plot3D,
    Polar,
    Psd,
    Quiver,
    Quiver3D,
    Radar,
    Scatter,
    Scatter3D,
    Sparse,
    Specgram,
    Spectrum,
    Stem,
    Step,
    Streamplot,
    Surface3D,
    Tex,
    TexCalculator,
    Tricontour,
    Triplot,
    Violinplot,
    Visual,
    Voxels,
    acorr as _acorr_factory,
    angle_spectrum as _angle_spectrum_factory,
    cohere as _cohere_factory,
    csd as _csd_factory,
    magnitude_spectrum as _magnitude_spectrum_factory,
    phase_spectrum as _phase_spectrum_factory,
    xcorr as _xcorr_factory,
)
from .charts.base import sanitize_link_url
from .charts.plot3d import is_3d_series_dict
from .html_export import render_jupyter_html, render_standalone_html
from .protocol import ToolbarConfig
from .render_2d import save_gif, save_png, save_svg, save_video
from .threshold import Threshold
from .text_render import (
    get_active_ipython_kernel,
    live_print_figure,
    render_ansi_to_svg,
    render_spec_to_terminal,
)
from .theme import BackgroundImage, Gradient, resolve_theme
from .window import show as _show_window


class FigureStyle(MutableMapping[str, Any]):
    """Callable style controller for `fig.style(...)` that also supports dict access."""

    def __init__(self, figure: Figure, initial: dict[str, Any] | None = None) -> None:
        self._figure = figure
        self._data: dict[str, Any] = dict(initial) if initial else {}

    def __call__(
        self,
        *,
        theme: str | None = None,
        variant: str | None = None,
        background: str | Gradient | BackgroundImage | dict[str, Any] | None = None,
        transparent: bool | None = None,
        no_bg: bool | None = None,
        frameless: bool | None = None,
        padding: float | None = None,
        gap: float | None = None,
        hover_ms: float | None = None,
        title_color: str | None = None,
        subtitle_color: str | None = None,
        surface: str | None = None,
        surface_opacity: float | None = None,
        border: str | None = None,
        border_opacity: float | None = None,
        border_width: float | None = None,
        hover_border_width: float | None = None,
        radius: float | None = None,
        accent: str | None = None,
        accent_side: str | None = None,
        accent_width: float | None = None,
        text: str | None = None,
        text_opacity: float | None = None,
        muted: str | None = None,
        unit_color: str | None = None,
        font: str | None = None,
        font_scale: float | None = None,
        **extra: Any,
    ) -> Figure:
        if theme is not None:
            self._figure.theme_name = theme
        updates = {
            "variant": variant,
            "background": background,
            "transparent": transparent,
            "no_bg": no_bg,
            "frameless": frameless,
            "padding": padding,
            "gap": gap,
            "hover_ms": hover_ms,
            "title_color": title_color,
            "subtitle_color": subtitle_color,
            "surface": surface,
            "surface_opacity": surface_opacity,
            "border": border,
            "border_opacity": border_opacity,
            "border_width": border_width,
            "hover_border_width": hover_border_width,
            "radius": radius,
            "accent": accent,
            "accent_side": accent_side,
            "accent_width": accent_width,
            "text": text,
            "text_opacity": text_opacity,
            "muted": muted,
            "unit_color": unit_color,
            "font": font,
            "font_scale": font_scale,
            **extra,
        }
        for key, val in updates.items():
            if val is not None:
                self._data[key] = val
        resolve_theme(self._figure.theme_name, self._data)
        return self._figure

    def __getitem__(self, key: str) -> Any:
        return self._data[key]

    def __setitem__(self, key: str, value: Any) -> None:
        self._data[key] = value

    def __delitem__(self, key: str) -> None:
        del self._data[key]

    def __iter__(self) -> Iterator[str]:
        return iter(self._data)

    def __len__(self) -> int:
        return len(self._data)


_STANDALONE_INIT_ONLY = frozenset(
    {"title", "subtitle", "theme", "style", "size", "fps", "toolbar"}
)
_SUP_NONE_IF_FALSE = frozenset({"kde"})
_SUP_NONE_IF_EMPTY = frozenset({"card_title", "xlabel", "ylabel"})


def _make_figure_chart_method(
    chart_cls: type[Visual],
    method_name: str,
    *,
    factory: Any = None,
    superpose_attr: str | None = None,
    require_first_pos_for_superpose: bool = False,
    exclude_init_params: tuple[str, ...] = (),
    doc: str = "",
):
    """Build an explicit-signature `Figure.<chart>` method delegating to `chart_cls` (or `factory`)."""
    ctor = factory if factory is not None else chart_cls.__init__
    init_sig = inspect.signature(ctor)
    skip = _STANDALONE_INIT_ONLY | {"self", "row", "col", "row_span", "col_span"} | set(exclude_init_params)

    pos_params: list[inspect.Parameter] = []
    kw_params: list[inspect.Parameter] = []
    for param in init_sig.parameters.values():
        if param.name in skip:
            continue
        if param.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD):
            pos_params.append(param)
        elif param.kind == inspect.Parameter.KEYWORD_ONLY:
            kw_params.append(param)

    kw_name_set = {p.name for p in kw_params}
    grid_params = [
        inspect.Parameter("row", inspect.Parameter.KEYWORD_ONLY, default=None, annotation="int | None"),
        inspect.Parameter("col", inspect.Parameter.KEYWORD_ONLY, default=None, annotation="int | None"),
        inspect.Parameter("row_span", inspect.Parameter.KEYWORD_ONLY, default=1, annotation="int"),
        inspect.Parameter("col_span", inspect.Parameter.KEYWORD_ONLY, default=1, annotation="int"),
    ]
    if "link" not in kw_name_set:
        grid_params.append(
            inspect.Parameter("link", inspect.Parameter.KEYWORD_ONLY, default=None, annotation="str | None")
        )
    if "link_label" not in kw_name_set:
        grid_params.append(
            inspect.Parameter("link_label", inspect.Parameter.KEYWORD_ONLY, default="", annotation="str")
        )
    self_param = inspect.Parameter("self", inspect.Parameter.POSITIONAL_OR_KEYWORD)
    fig_sig = inspect.Signature(
        [self_param, *pos_params, *kw_params, *grid_params],
        return_annotation=chart_cls.__name__,
    )
    pos_names = [p.name for p in pos_params]
    kw_names = [p.name for p in kw_params]

    sup_sig: inspect.Signature | None = None
    sup_pos_names: list[str] = []
    sup_kw_params: dict[str, inspect.Parameter] = {}
    if superpose_attr is not None:
        sup_sig = inspect.signature(getattr(chart_cls, superpose_attr))
        for p in sup_sig.parameters.values():
            if p.name == "self":
                continue
            if p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD):
                sup_pos_names.append(p.name)
            elif p.kind == inspect.Parameter.KEYWORD_ONLY:
                sup_kw_params[p.name] = p

    def _chart_method(self: Figure, *args: Any, **kwargs: Any) -> Any:
        bound = fig_sig.bind(self, *args, **kwargs)
        bound.apply_defaults()
        values = bound.arguments
        row = values["row"]
        col = values["col"]
        row_span = values["row_span"]
        col_span = values["col_span"]

        if superpose_attr is not None and row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, chart_cls):
                        if require_first_pos_for_superpose and pos_names and values[pos_names[0]] is None:
                            return existing
                        sup_pos = [values[n] for n in sup_pos_names if n in values]
                        sup_kw: dict[str, Any] = {}
                        for k, p_def in sup_kw_params.items():
                            if k not in values:
                                continue
                            val = values[k]
                            if k in _SUP_NONE_IF_EMPTY and p_def.default is None and val == "":
                                val = None
                            elif k in _SUP_NONE_IF_FALSE and p_def.default is None and not val:
                                val = None
                            sup_kw[k] = val
                        return getattr(existing, superpose_attr)(*sup_pos, **sup_kw)
                    break

        init_pos = [values[n] for n in pos_names]
        init_kw = {k: values[k] for k in kw_names}
        init_kw["row_span"] = row_span
        init_kw["col_span"] = col_span
        visual = factory(*init_pos, **init_kw) if factory is not None else chart_cls(*init_pos, **init_kw)
        link_val = values.get("link")
        if link_val is not None:
            visual.link = sanitize_link_url(link_val)
        link_lbl_val = values.get("link_label")
        if link_lbl_val:
            visual.link_label = str(link_lbl_val).strip()
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    _chart_method.__name__ = method_name
    _chart_method.__qualname__ = f"Figure.{method_name}"
    _chart_method.__doc__ = doc or getattr(chart_cls, "__doc__", "")
    _chart_method.__signature__ = fig_sig  # type: ignore[attr-defined]
    _chart_method.__annotations__ = {
        **{p.name: p.annotation for p in [*pos_params, *kw_params, *grid_params] if p.annotation is not inspect.Parameter.empty},
        "return": chart_cls.__name__,
    }
    return _chart_method


_SUBPLOT_SLOT_CHART_METHODS = (
    "number",
    "plot",
    "semilogx",
    "semilogy",
    "loglog",
    "axhline",
    "axvline",
    "axline",
    "hlines",
    "vlines",
    "axhspan",
    "axvspan",
    "stackplot",
    "fill_between",
    "fill_betweenx",
    "fill",
    "scatter",
    "bar",
    "barh",
    "broken_barh",
    "stem",
    "step",
    "stairs",
    "hist2d",
    "hist",
    "hexbin",
    "boxplot",
    "violinplot",
    "errorbar",
    "eventplot",
    "ecdf",
    "pie",
    "geomap",
    "image",
    "colormesh",
    "contour",
    "contourf",
    "matrix",
    "sparse",
    "quiver",
    "streamplot",
    "triplot",
    "tricontour",
    "tricontourf",
    "plot3d",
    "scatter3d",
    "surface",
    "wireframe",
    "trisurf",
    "bar3d",
    "quiver3d",
    "voxels",
    "specgram",
    "psd",
    "csd",
    "cohere",
    "magnitude_spectrum",
    "phase_spectrum",
    "angle_spectrum",
    "acorr",
    "xcorr",
    "polar",
    "radar",
    "node_graph",
    "tex",
    "tex_calculator",
    "table",
    "gauge",
    "bar_gauge",
    "state_timeline",
    "status_history",
    "candlestick",
    "traces",
    "waterfall",
    "flame_graph",
    "model",
    "pavage",
)


def _bind_subplot_slot_chart_methods(slot_cls: type[SubplotSlot], figure_cls: type[Figure]) -> None:
    """Attach universal `link`/`link_label` support and explicit-signature `SubplotSlot.<chart>` forwarders."""
    for name in _SUBPLOT_SLOT_CHART_METHODS:
        fig_fn = getattr(figure_cls, name)
        fig_sig = inspect.signature(fig_fn)

        if "link" not in fig_sig.parameters:
            params_list = list(fig_sig.parameters.values())
            var_kw_idx = next(
                (i for i, p in enumerate(params_list) if p.kind == inspect.Parameter.VAR_KEYWORD),
                len(params_list),
            )
            extra_params = [
                inspect.Parameter("link", inspect.Parameter.KEYWORD_ONLY, default=None, annotation="str | None"),
                inspect.Parameter("link_label", inspect.Parameter.KEYWORD_ONLY, default="", annotation="str"),
            ]
            new_params = params_list[:var_kw_idx] + extra_params + params_list[var_kw_idx:]
            wrapped_sig = fig_sig.replace(parameters=new_params)

            def _make_link_wrapper(orig_fn: Any, w_sig: inspect.Signature) -> Any:
                def _wrapped(self: Figure, *args: Any, **kwargs: Any) -> Any:
                    lnk = kwargs.pop("link", None)
                    lnk_lbl = kwargs.pop("link_label", "")
                    res = orig_fn(self, *args, **kwargs)
                    if lnk is not None and hasattr(res, "link"):
                        res.link = sanitize_link_url(lnk)
                    if lnk_lbl and hasattr(res, "link_label"):
                        res.link_label = str(lnk_lbl).strip()
                    return res

                _wrapped.__name__ = orig_fn.__name__
                _wrapped.__qualname__ = orig_fn.__qualname__
                _wrapped.__doc__ = getattr(orig_fn, "__doc__", None)
                _wrapped.__signature__ = w_sig  # type: ignore[attr-defined]
                _wrapped.__annotations__ = {
                    **getattr(orig_fn, "__annotations__", {}),
                    "link": "str | None",
                    "link_label": "str",
                }
                return _wrapped

            fig_fn = _make_link_wrapper(fig_fn, wrapped_sig)
            setattr(figure_cls, name, fig_fn)
            fig_sig = wrapped_sig

        slot_params = [p for p in fig_sig.parameters.values() if p.name not in ("row", "col")]
        slot_sig = fig_sig.replace(parameters=slot_params)

        def _make_slot_fn(chart_name: str, sig: inspect.Signature, src_fn: Any) -> Any:
            def _slot_method(self: SubplotSlot, *args: Any, **kwargs: Any) -> Any:
                return getattr(self._figure, chart_name)(*args, row=self._row, col=self._col, **kwargs)

            _slot_method.__name__ = chart_name
            _slot_method.__qualname__ = f"SubplotSlot.{chart_name}"
            _slot_method.__doc__ = getattr(src_fn, "__doc__", None)
            _slot_method.__signature__ = sig  # type: ignore[attr-defined]
            _slot_method.__annotations__ = {
                k: v for k, v in getattr(src_fn, "__annotations__", {}).items() if k not in ("row", "col")
            }
            return _slot_method

        setattr(slot_cls, name, _make_slot_fn(name, slot_sig, fig_fn))


class SubplotSlot:
    """Proxy returned by `fig[row, col]` for cell placement and per-cell `.style(...)`."""

    def __init__(self, figure: Figure, row: int, col: int) -> None:
        self._figure = figure
        self._row = row
        self._col = col

    def style(
        self,
        *,
        variant: str | None = None,
        surface: str | None = None,
        surface_opacity: float | None = None,
        border: str | None = None,
        border_opacity: float | None = None,
        border_width: float | None = None,
        hover_border_width: float | None = None,
        radius: float | None = None,
        accent: str | None = None,
        accent_side: str | None = None,
        accent_width: float | None = None,
        text: str | None = None,
        text_opacity: float | None = None,
        muted: str | None = None,
        unit_color: str | None = None,
        font: str | None = None,
        font_scale: float | None = None,
        **extra: Any,
    ) -> SubplotSlot:
        """Configure aesthetics specifically for cell `(row, col)` (chainable)."""
        updates = {
            "variant": variant,
            "surface": surface,
            "surface_opacity": surface_opacity,
            "border": border,
            "border_opacity": border_opacity,
            "border_width": border_width,
            "hover_border_width": hover_border_width,
            "radius": radius,
            "accent": accent,
            "accent_side": accent_side,
            "accent_width": accent_width,
            "text": text,
            "text_opacity": text_opacity,
            "muted": muted,
            "unit_color": unit_color,
            "font": font,
            "font_scale": font_scale,
            **extra,
        }
        clean = {k: v for k, v in updates.items() if v is not None}
        self._figure._set_slot_style(self._row, self._col, clean)
        return self

    def add(
        self,
        visual: Visual,
        *,
        row_span: int | None = None,
        col_span: int | None = None,
    ) -> Visual:
        """Place a `Visual` instance at this `(row, col)` grid slot."""
        return self._figure.add(
            visual,
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )


    def threshold(
        self,
        threshold_or_where: Any = None,
        **kwargs: Any,
    ) -> Axis2D:
        """Attach a `Threshold` onto the existing `Axis2D` chart at `(row, col)`."""
        existing = next(
            (c for c in self._figure.cells if c.row == self._row and c.col == self._col),
            None,
        )
        if not isinstance(existing, (Axis2D, Radar)):
            raise RuntimeError(
                f"No Axis2D or Radar chart at ({self._row}, {self._col}) to attach a threshold to."
            )
        return existing.threshold(threshold_or_where, **kwargs)


    def _get_slot_visual(self) -> Visual:
        for cell in self._figure.cells:
            if cell.row == self._row and cell.col == self._col:
                return cell
        raise KeyError(f"No visualization attached at Figure slot ({self._row}, {self._col}).")

    def get_data(self, *args: Any, **kwargs: Any) -> list[Any]:
        """Extract sortable `MorphItem` elements from the visualization at `(row, col)`."""
        return self._get_slot_visual().get_data(*args, **kwargs)

    def switch(
        self,
        swaps_or_items: Any,
        second_idx: int | None = None,
        *,
        step_duration: float | None = None,
    ) -> Visual:
        """Swap or reorder discrete elements inside the visualization at `(row, col)`."""
        return self._get_slot_visual().switch(
            swaps_or_items,
            second_idx,
            step_duration=step_duration,
        )


def _serialize_style_overrides(style_map: Mapping[str, Any]) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for k, v in style_map.items():
        if v is None:
            continue
        if hasattr(v, "to_spec") and callable(v.to_spec):
            out[k] = v.to_spec()
        elif isinstance(v, Path):
            out[k] = str(v)
        else:
            out[k] = v
    return out


class Figure:
    """Global Fluxio visualization container supporting grids, custom styles, terminal print, and exports."""

    def __init__(
        self,
        rows: int = 1,
        cols: int = 1,
        *,
        title: str = "",
        subtitle: str = "",
        link: str | None = None,
        link_label: str = "",
        theme: str = "dark",
        style: dict[str, Any] | None = None,
        size: tuple[int, int] = (900, 520),
        fps: int = 60,
        toolbar: bool | dict[str, bool] = True,
    ) -> None:
        if rows < 1 or cols < 1:
            raise ValueError("Figure rows and cols must both be >= 1")
        self.id = f"fig_{uuid.uuid4().hex[:8]}"
        self.rows = int(rows)
        self.cols = int(cols)
        self.title = title
        self.subtitle = subtitle
        self.link: str | None = sanitize_link_url(link)
        self.link_label: str = str(link_label or "").strip()
        self.theme_name = theme
        self.style = FigureStyle(self, style)
        self.size = (int(size[0]), int(size[1]))
        self.fps = max(1, int(fps))

        if isinstance(toolbar, bool):
            self.toolbar = ToolbarConfig(enabled=toolbar)
        else:
            self.toolbar = ToolbarConfig(**toolbar)

        self.cells: list[Visual] = []
        self._occupied: set[tuple[int, int]] = set()
        self._slot_styles: dict[tuple[int, int], dict[str, Any]] = {}
        self._str_call_count: int = 0
        self._str_start_time: float | None = None
        self._str_prev_lines: int = 0
        self._str_last_ip_exec: Any = None
        _ = self.resolved_theme

    def _set_slot_style(self, row: int, col: int, updates: dict[str, Any]) -> None:
        slot = self._slot_styles.setdefault((row, col), {})
        slot.update(updates)
        for cell in self.cells:
            if cell.row == row and cell.col == col:
                cell.style(**updates)

    @property
    def resolved_theme(self) -> dict[str, Any]:
        return resolve_theme(self.theme_name, self.style)

    @property
    def is_dynamic(self) -> bool:
        return any(c.is_dynamic for c in self.cells)

    @property
    def morph_duration(self) -> float:
        return max((c.morph_duration for c in self.cells), default=0.0)

    def _swap_grid_cells(self, pos_a: tuple[int, int], pos_b: tuple[int, int]) -> None:
        r1, c1 = int(pos_a[0]), int(pos_a[1])
        r2, c2 = int(pos_b[0]), int(pos_b[1])
        self._validate_bounds(r1, c1, 1, 1)
        self._validate_bounds(r2, c2, 1, 1)
        vis_a = next((v for v in self.cells if v.row == r1 and v.col == c1), None)
        vis_b = next((v for v in self.cells if v.row == r2 and v.col == c2), None)
        if vis_a is not None:
            vis_a.row, vis_a.col = r2, c2
            vis_a.id = f"cell_{r2}_{c2}"
        if vis_b is not None:
            vis_b.row, vis_b.col = r1, c1
            vis_b.id = f"cell_{r1}_{c1}"
        self._occupied = {
            (r, c)
            for v in self.cells
            for r in range(v.row, v.row + v.row_span)
            for c in range(v.col, v.col + v.col_span)
        }

    def get_data(self, row: int = 0, col: int = 0, **kwargs: Any) -> list[Any]:
        """Extract sortable `MorphItem` elements from `(row, col)` (or the sole cell of a 1x1 `Figure`)."""
        for v in self.cells:
            if v.row == row and v.col == col:
                return v.get_data(**kwargs)
        if len(self.cells) == 1 and row == 0 and col == 0:
            return self.cells[0].get_data(**kwargs)
        raise KeyError(f"No visualization attached at Figure slot ({row}, {col}).")

    def switch(
        self,
        a: Any,
        b: Any = None,
        *,
        step_duration: float | None = None,
    ) -> Figure:
        """Swap two subplot grid positions `fig.switch((r1, c1), (r2, c2))` or delegate to a 1x1 Figure's chart."""
        if (
            b is not None
            and isinstance(a, tuple)
            and isinstance(b, tuple)
            and len(a) == 2
            and len(b) == 2
            and isinstance(a[0], int)
            and isinstance(b[0], int)
        ):
            self._swap_grid_cells(a, b)
            return self
        if (
            b is None
            and isinstance(a, Sequence)
            and not isinstance(a, (str, bytes))
            and len(a) > 0
            and isinstance(a[0], Sequence)
            and len(a[0]) == 2
            and isinstance(a[0][0], tuple)
            and isinstance(a[0][1], tuple)
        ):
            for pa, pb in a:
                self._swap_grid_cells(pa, pb)
            return self
        if len(self.cells) == 1:
            self.cells[0].switch(a, b, step_duration=step_duration)
            return self
        raise TypeError(
            "On a multi-cell Figure, call `fig.switch((r1, c1), (r2, c2))` to swap subplots, "
            "or `fig[r, c].switch(...)` to morph elements inside a specific subplot."
        )

    def _parse_grid_key(self, key: tuple[int, int] | int) -> tuple[int, int]:
        if isinstance(key, int):
            row, col = divmod(key, self.cols)
        else:
            row, col = key
        self._validate_bounds(row, col, 1, 1)
        return row, col

    def __getitem__(self, key: tuple[int, int] | int) -> SubplotSlot:
        row, col = self._parse_grid_key(key)
        return SubplotSlot(self, row, col)

    def __setitem__(self, key: tuple[int, int] | int, visual: Visual) -> None:
        if not isinstance(visual, Visual):
            raise TypeError(
                f"Expected a fluxio.Visual instance (e.g. fx.Number), got {type(visual).__name__}."
            )
        row, col = self._parse_grid_key(key)
        self.add(visual, row=row, col=col)

    def _validate_bounds(
        self,
        row: int,
        col: int,
        row_span: int,
        col_span: int,
    ) -> None:
        if (
            row < 0
            or col < 0
            or row + row_span > self.rows
            or col + col_span > self.cols
        ):
            raise ValueError(
                f"Cell position (row={row}, col={col}, span={row_span}x{col_span}) "
                f"is out of bounds for Figure grid ({self.rows}x{self.cols})."
            )

    def _find_next_free_slot(self) -> tuple[int, int]:
        for r in range(self.rows):
            for c in range(self.cols):
                if (r, c) not in self._occupied:
                    return (r, c)
        raise ValueError(
            f"All slots in Figure ({self.rows}x{self.cols}) are already occupied."
        )

    def add(
        self,
        visual: Visual,
        *,
        row: int | None = None,
        col: int | None = None,
        row_span: int | None = None,
        col_span: int | None = None,
    ) -> Visual:
        """Attach any `Visual` subclass instance to the Figure grid."""
        if not isinstance(visual, Visual):
            raise TypeError(
                f"Expected a fluxio.Visual instance, got {type(visual).__name__}."
            )

        if row is None and col is None:
            row, col = self._find_next_free_slot()
        elif row is None or col is None:
            raise ValueError(
                "Specify both row and col, or omit both for auto-placement."
            )

        r_span = row_span if row_span is not None else visual.row_span
        c_span = col_span if col_span is not None else visual.col_span
        self._validate_bounds(row, col, r_span, c_span)

        slots = {
            (r, c) for r in range(row, row + r_span) for c in range(col, col + c_span)
        }
        overlap = slots & self._occupied
        if overlap:
            raise ValueError(f"Grid cell(s) {sorted(overlap)} already occupied.")

        self._occupied |= slots
        visual.id = f"cell_{row}_{col}"
        visual.row = row
        visual.col = col
        visual.row_span = r_span
        visual.col_span = c_span

        pending_slot_style = self._slot_styles.get((row, col))
        if pending_slot_style:
            visual._apply_slot_defaults(pending_slot_style)

        self.cells.append(visual)
        return visual

    def number(
        self,
        value: NumberSource,
        *,
        label: str = "",
        unit: str = "",
        prefix: str = "",
        precision: int | None = None,
        color: str | None = None,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Number:
        """Add a static or dynamic `Number` indicator widget to the Figure grid."""
        visual = Number(
            value,
            label=label,
            unit=unit,
            prefix=prefix,
            precision=precision,
            color=color,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def plot(
        self,
        x_or_y: Any,
        y: Any = None,
        z: Any = None,
        *,
        x: Sequence[float] | None = None,
        c: Sequence[float] | None = None,
        stack: bool | str | None = None,
        fit: str | bool | None = None,
        show_equation: bool = False,
        unit: str = "",
        precision: int | None = None,
        label: str = "",
        color: str | Sequence[str] | None = None,
        cmap: str = "viridis",
        linewidth: float = 2.4,
        alpha: float = 0.95,
        linestyle: str = "solid",
        marker: str | bool | None = None,
        shadow: bool = True,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool | None = None,
        colorbar_label: str = "",
        fill: bool | None = None,
        fill_alpha: float | None = None,
        max_points: int = 120,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "Z",
        xscale: Any = "linear",
        yscale: Any = "linear",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        zlim: Sequence[float] | None = None,
        elev: float = 26.0,
        azim: float = -58.0,
        projection: str = "persp",
        theta_unit: str = "rad",
        theta_zero: str = "E",
        clockwise: bool = False,
        compass: bool = False,
        inner_radius: float = 0.0,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Any:
        """Add or superpose a 2D `Plot` curve (or 3D `Plot3D` when `z` is provided, or `Polar` when `projection='polar'`)."""
        if str(projection).strip().lower() == "polar":
            return self.polar(
                x_or_y,
                y,
                mode="line",
                theta_unit=theta_unit,
                theta_zero=theta_zero,
                clockwise=clockwise,
                compass=compass,
                inner_radius=inner_radius,
                fill=bool(fill),
                fill_alpha=fill_alpha if fill_alpha is not None else 0.24,
                linewidth=linewidth,
                linestyle=linestyle,
                alpha=alpha,
                color=color,
                label=label,
                show_grid=grid,
                card_title=card_title,
                description=description,
                row=row,
                col=col,
                row_span=row_span,
                col_span=col_span,
            )
        if z is not None or is_3d_series_dict(x_or_y):
            return self.plot3d(
                x_or_y,
                y,
                z,
                c=c,
                label=label,
                color=color,
                cmap=cmap,
                linewidth=linewidth,
                alpha=alpha,
                marker=bool(marker),
                shadow=shadow,
                vmin=vmin,
                vmax=vmax,
                colorbar=colorbar,
                colorbar_label=colorbar_label,
                xlabel=xlabel or "X",
                ylabel=ylabel or "Y",
                zlabel=zlabel,
                xlim=xlim,  # type: ignore[arg-type]
                ylim=ylim,  # type: ignore[arg-type]
                zlim=zlim,
                elev=elev,
                azim=azim,
                projection=projection,
                show_grid=grid,
                card_title=card_title,
                description=description,
                row=row,
                col=col,
                row_span=row_span,
                col_span=col_span,
            )
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Plot):
                        return existing.plot(
                            x_or_y,
                            y,
                            stack=stack,
                            fit=fit,
                            show_equation=show_equation,
                            unit=unit or None,
                            precision=precision,
                            label=label,
                            color=color if isinstance(color, str) else None,
                            linewidth=linewidth,
                            linestyle=linestyle,
                            marker=marker,
                            fill=fill,
                            fill_alpha=fill_alpha,
                            max_points=max_points,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                            card_title=card_title or None,
                            xlim=xlim,
                            ylim=ylim,
                            xmin=xmin,
                            xmax=xmax,
                            xstep=xstep,
                            ymin=ymin,
                            ymax=ymax,
                            ystep=ystep,
                        )
                    break

        visual = Plot(
            x_or_y,
            y,
            x=x,
            stack=stack,
            fit=fit,
            show_equation=show_equation,
            unit=unit,
            precision=precision,
            label=label,
            color=color,
            linewidth=linewidth,
            linestyle=linestyle,
            marker=marker,
            fill=fill,
            fill_alpha=fill_alpha,
            max_points=max_points,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            xscale=xscale,
            yscale=yscale,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            legend=legend,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def semilogx(
        self,
        x_or_y: Any,
        y: Any = None,
        *,
        base: float = 10.0,
        label: str = "",
        color: str | Sequence[str] | None = None,
        linewidth: float = 2.4,
        alpha: float = 0.95,
        linestyle: str = "solid",
        marker: str | bool | None = None,
        fill: bool | None = None,
        fill_alpha: float | None = None,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Plot:
        """Add a 2D `Plot` with a logarithmic X axis (`base=10` or e.g. `base=2` for doubling steps)."""
        return self.plot(
            x_or_y,
            y,
            label=label,
            color=color,
            linewidth=linewidth,
            alpha=alpha,
            linestyle=linestyle,
            marker=marker,
            fill=fill,
            fill_alpha=fill_alpha,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            xscale=("log", float(base)),
            xlim=xlim,
            ylim=ylim,
            grid=grid,
            legend=legend,
            description=description,
            row=row,
            col=col,
            row_span=row_span,
            col_span=col_span,
        )

    def semilogy(
        self,
        x_or_y: Any,
        y: Any = None,
        *,
        base: float = 10.0,
        label: str = "",
        color: str | Sequence[str] | None = None,
        linewidth: float = 2.4,
        alpha: float = 0.95,
        linestyle: str = "solid",
        marker: str | bool | None = None,
        fill: bool | None = None,
        fill_alpha: float | None = None,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Plot:
        """Add a 2D `Plot` with a logarithmic Y axis (`base=10` or e.g. `base=2` for doubling steps)."""
        return self.plot(
            x_or_y,
            y,
            label=label,
            color=color,
            linewidth=linewidth,
            alpha=alpha,
            linestyle=linestyle,
            marker=marker,
            fill=fill,
            fill_alpha=fill_alpha,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            yscale=("log", float(base)),
            xlim=xlim,
            ylim=ylim,
            grid=grid,
            legend=legend,
            description=description,
            row=row,
            col=col,
            row_span=row_span,
            col_span=col_span,
        )

    def loglog(
        self,
        x_or_y: Any,
        y: Any = None,
        *,
        basex: float = 10.0,
        basey: float = 10.0,
        base: float | None = None,
        label: str = "",
        color: str | Sequence[str] | None = None,
        linewidth: float = 2.4,
        alpha: float = 0.95,
        linestyle: str = "solid",
        marker: str | bool | None = None,
        fill: bool | None = None,
        fill_alpha: float | None = None,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Plot:
        """Add a 2D `Plot` with logarithmic X and Y axes (`basex`, `basey`, or shared `base`)."""
        bx = float(base if base is not None else basex)
        by = float(base if base is not None else basey)
        return self.plot(
            x_or_y,
            y,
            label=label,
            color=color,
            linewidth=linewidth,
            alpha=alpha,
            linestyle=linestyle,
            marker=marker,
            fill=fill,
            fill_alpha=fill_alpha,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            xscale=("log", bx),
            yscale=("log", by),
            xlim=xlim,
            ylim=ylim,
            grid=grid,
            legend=legend,
            description=description,
            row=row,
            col=col,
            row_span=row_span,
            col_span=col_span,
        )

    def _resolve_axis2d_target(
        self,
        row: int | None,
        col: int | None,
        *,
        row_span: int = 1,
        col_span: int = 1,
        card_title: str = "",
        xlim: Sequence[Any] | None = None,
        ylim: Sequence[Any] | None = None,
    ) -> Axis2D:
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col and isinstance(existing, Axis2D):
                    return existing
        elif row is None and col is None and self.cells and isinstance(self.cells[-1], Axis2D):
            return self.cells[-1]
        p = Plot(card_title=card_title, xlim=xlim, ylim=ylim, row_span=row_span, col_span=col_span)
        self.add(p, row=row, col=col, row_span=row_span, col_span=col_span)
        return p

    def axhline(
        self,
        y: float = 0.0,
        xmin: Any = None,
        xmax: Any = None,
        *,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#94a3b8",
        linestyle: str = "dashed",
        linewidth: float = 1.6,
        alpha: float = 0.90,
        card_title: str = "",
        xlim: Sequence[Any] | None = None,
        ylim: Sequence[Any] | None = None,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Axis2D:
        """Add an infinite horizontal reference line at `y` onto the target `Axis2D` cell (or a new `Plot`)."""
        tgt = self._resolve_axis2d_target(row, col, row_span=row_span, col_span=col_span, card_title=card_title, xlim=xlim, ylim=ylim)
        return tgt.axhline(y, xmin, xmax, label=label, show_label=show_label, in_legend=in_legend, color=color, linestyle=linestyle, linewidth=linewidth, alpha=alpha)

    def axvline(
        self,
        x: float = 0.0,
        ymin: Any = None,
        ymax: Any = None,
        *,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#94a3b8",
        linestyle: str = "dashed",
        linewidth: float = 1.6,
        alpha: float = 0.90,
        card_title: str = "",
        xlim: Sequence[Any] | None = None,
        ylim: Sequence[Any] | None = None,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Axis2D:
        """Add an infinite vertical reference line at `x` onto the target `Axis2D` cell (or a new `Plot`)."""
        tgt = self._resolve_axis2d_target(row, col, row_span=row_span, col_span=col_span, card_title=card_title, xlim=xlim, ylim=ylim)
        return tgt.axvline(x, ymin, ymax, label=label, show_label=show_label, in_legend=in_legend, color=color, linestyle=linestyle, linewidth=linewidth, alpha=alpha)

    def axline(
        self,
        xy1: tuple[float, float] | Sequence[float],
        xy2: tuple[float, float] | Sequence[float] | None = None,
        *,
        slope: float | None = None,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#10b981",
        linestyle: str = "dashed",
        linewidth: float = 1.8,
        alpha: float = 0.92,
        card_title: str = "",
        xlim: Sequence[Any] | None = None,
        ylim: Sequence[Any] | None = None,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Axis2D:
        """Add an infinite line through `xy1` & `xy2` (or `xy1` + `slope`) onto the target `Axis2D` cell."""
        tgt = self._resolve_axis2d_target(row, col, row_span=row_span, col_span=col_span, card_title=card_title, xlim=xlim, ylim=ylim)
        return tgt.axline(xy1, xy2, slope=slope, label=label, show_label=show_label, in_legend=in_legend, color=color, linestyle=linestyle, linewidth=linewidth, alpha=alpha)

    def hlines(
        self,
        y: float | Sequence[float],
        xmin: Any,
        xmax: Any,
        *,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#f59e0b",
        linestyle: str = "solid",
        linewidth: float = 2.0,
        alpha: float = 0.92,
        card_title: str = "",
        xlim: Sequence[Any] | None = None,
        ylim: Sequence[Any] | None = None,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Axis2D:
        """Add one or more horizontal segments / rays `(y, xmin, xmax)` onto the target `Axis2D` cell."""
        tgt = self._resolve_axis2d_target(row, col, row_span=row_span, col_span=col_span, card_title=card_title, xlim=xlim, ylim=ylim)
        return tgt.hlines(y, xmin, xmax, label=label, show_label=show_label, in_legend=in_legend, color=color, linestyle=linestyle, linewidth=linewidth, alpha=alpha)

    def vlines(
        self,
        x: float | Sequence[float],
        ymin: Any,
        ymax: Any,
        *,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#10b981",
        linestyle: str = "solid",
        linewidth: float = 2.0,
        alpha: float = 0.92,
        card_title: str = "",
        xlim: Sequence[Any] | None = None,
        ylim: Sequence[Any] | None = None,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Axis2D:
        """Add one or more vertical segments / rays `(x, ymin, ymax)` onto the target `Axis2D` cell."""
        tgt = self._resolve_axis2d_target(row, col, row_span=row_span, col_span=col_span, card_title=card_title, xlim=xlim, ylim=ylim)
        return tgt.vlines(x, ymin, ymax, label=label, show_label=show_label, in_legend=in_legend, color=color, linestyle=linestyle, linewidth=linewidth, alpha=alpha)

    def axhspan(
        self,
        ymin: Any,
        ymax: Any,
        *,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#38bdf8",
        alpha: float = 0.16,
        linestyle: str = "dashed",
        linewidth: float = 1.2,
        card_title: str = "",
        xlim: Sequence[Any] | None = None,
        ylim: Sequence[Any] | None = None,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Axis2D:
        """Add a horizontal shaded band `[ymin, ymax]` (accepts `fx.infty` / `'infinite'`) onto the target `Axis2D` cell."""
        tgt = self._resolve_axis2d_target(row, col, row_span=row_span, col_span=col_span, card_title=card_title, xlim=xlim, ylim=ylim)
        return tgt.axhspan(ymin, ymax, label=label, show_label=show_label, in_legend=in_legend, color=color, alpha=alpha, linestyle=linestyle, linewidth=linewidth)

    def axvspan(
        self,
        xmin: Any,
        xmax: Any,
        *,
        label: str = "",
        show_label: bool = True,
        in_legend: bool = False,
        color: str = "#a855f7",
        alpha: float = 0.16,
        linestyle: str = "dashed",
        linewidth: float = 1.2,
        card_title: str = "",
        xlim: Sequence[Any] | None = None,
        ylim: Sequence[Any] | None = None,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Axis2D:
        """Add a vertical shaded band `[xmin, xmax]` (accepts `fx.infty` / `'infinite'`) onto the target `Axis2D` cell."""
        tgt = self._resolve_axis2d_target(row, col, row_span=row_span, col_span=col_span, card_title=card_title, xlim=xlim, ylim=ylim)
        return tgt.axvspan(xmin, xmax, label=label, show_label=show_label, in_legend=in_legend, color=color, alpha=alpha, linestyle=linestyle, linewidth=linewidth)

    def stackplot(
        self,
        x_or_data: Any = None,
        *ys: Any,
        x: Sequence[float] | None = None,
        labels: Sequence[str] | None = None,
        colors: Sequence[str] | None = None,
        color: str | Sequence[str] | None = None,
        baseline: str = "zero",
        stack: bool | str | None = None,
        linewidth: float = 2.0,
        linestyle: str = "solid",
        fill_alpha: float = 0.52,
        max_points: int = 120,
        unit: str = "",
        precision: int | None = None,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Plot:
        """Add or superpose a Grafana-style stacked area `Plot` (`stack='normal' | 'percent' | 'sym'`)."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Plot):
                        return existing.stackplot(
                            x_or_data,
                            *ys,
                            x=x,
                            labels=labels,
                            colors=colors,
                            color=color,
                            baseline=baseline,
                            stack=stack,
                            linewidth=linewidth,
                            linestyle=linestyle,
                            fill_alpha=fill_alpha,
                            max_points=max_points,
                            unit=unit or None,
                            precision=precision,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                            card_title=card_title or None,
                        )
                    break

        from .charts.plot import normalize_plot_stack

        eff_stack = normalize_plot_stack(stack if stack is not None else baseline) or "normal"
        visual = Plot(
            stack=eff_stack,
            unit=unit,
            precision=precision,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            legend=legend,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        if x_or_data is not None or ys:
            visual.stackplot(
                x_or_data,
                *ys,
                x=x,
                labels=labels,
                colors=colors,
                color=color,
                baseline=baseline,
                stack=eff_stack,
                linewidth=linewidth,
                linestyle=linestyle,
                fill_alpha=fill_alpha,
                max_points=max_points,
            )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def fill_between(
        self,
        x_or_source: Any = None,
        y1: Any = None,
        y2: Any = 0.0,
        *,
        where: Any = None,
        interpolate: bool = True,
        label: str = "",
        color: str | None = None,
        alpha: float = 0.22,
        linewidth: float = 0.0,
        linestyle: str = "solid",
        unit: str = "",
        precision: int | None = None,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Plot:
        """Add or superpose a vertical `fill_between` band on the target `Plot` grid cell."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Plot):
                        return existing.fill_between(
                            x_or_source,
                            y1,
                            y2,
                            where=where,
                            interpolate=interpolate,
                            label=label,
                            color=color,
                            alpha=alpha,
                            linewidth=linewidth,
                            linestyle=linestyle,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                            card_title=card_title or None,
                        )
                    break

        visual = Plot(
            unit=unit,
            precision=precision,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            legend=legend,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        if x_or_source is not None:
            visual.fill_between(
                x_or_source,
                y1,
                y2,
                where=where,
                interpolate=interpolate,
                label=label,
                color=color,
                alpha=alpha,
                linewidth=linewidth,
                linestyle=linestyle,
            )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def fill_betweenx(
        self,
        y_or_source: Any = None,
        x1: Any = None,
        x2: Any = 0.0,
        *,
        where: Any = None,
        interpolate: bool = True,
        label: str = "",
        color: str | None = None,
        alpha: float = 0.22,
        linewidth: float = 0.0,
        linestyle: str = "solid",
        unit: str = "",
        precision: int | None = None,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Plot:
        """Add or superpose a horizontal `fill_betweenx` band on the target `Plot` grid cell."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Plot):
                        return existing.fill_betweenx(
                            y_or_source,
                            x1,
                            x2,
                            where=where,
                            interpolate=interpolate,
                            label=label,
                            color=color,
                            alpha=alpha,
                            linewidth=linewidth,
                            linestyle=linestyle,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                            card_title=card_title or None,
                        )
                    break

        visual = Plot(
            unit=unit,
            precision=precision,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            legend=legend,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        if y_or_source is not None:
            visual.fill_betweenx(
                y_or_source,
                x1,
                x2,
                where=where,
                interpolate=interpolate,
                label=label,
                color=color,
                alpha=alpha,
                linewidth=linewidth,
                linestyle=linestyle,
            )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def fill(
        self,
        x_or_poly: Any = None,
        y: Sequence[float] | None = None,
        *,
        color: str | Sequence[str] | None = None,
        alpha: float = 0.24,
        linestyle: str = "solid",
        linewidth: float = 2.0,
        edge_alpha: float = 0.90,
        smooth: bool = False,
        label: str = "",
        show_label: bool = True,
        in_legend: bool | None = None,
        icon: Any = None,
        icon_pos: Any = "center",
        icon_size: float = 11.0,
        marker: str | None = None,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Axis2D:
        """Draw or superpose filled 2D polygon(s) on any `Axis2D` grid cell (or create a `Plot` cell if empty)."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Axis2D):
                        if card_title:
                            existing.label = card_title
                        if xlabel:
                            existing.xlabel = xlabel
                        if ylabel:
                            existing.ylabel = ylabel
                        return existing.fill(
                            x_or_poly,
                            y,
                            color=color,
                            alpha=alpha,
                            linestyle=linestyle,
                            linewidth=linewidth,
                            edge_alpha=edge_alpha,
                            smooth=smooth,
                            label=label,
                            show_label=show_label,
                            in_legend=in_legend,
                            icon=icon,
                            icon_pos=icon_pos,
                            icon_size=icon_size,
                            marker=marker,
                        )
                    break

        visual = Plot(
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            legend=legend,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        if x_or_poly is not None:
            visual.fill(
                x_or_poly,
                y,
                color=color,
                alpha=alpha,
                linestyle=linestyle,
                linewidth=linewidth,
                edge_alpha=edge_alpha,
                smooth=smooth,
                label=label,
                show_label=show_label,
                in_legend=in_legend,
                icon=icon,
                icon_pos=icon_pos,
                icon_size=icon_size,
                marker=marker,
            )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def scatter(
        self,
        x_or_y: Any = None,
        y: Any = None,
        z: Any = None,
        *,
        c: Any = None,
        s: Any = 8.0,
        sizes: Any = None,
        icon: Any = None,
        color: Any = None,
        cmap: str = "viridis",
        marker: Any = "circle",
        alpha: float = 0.90,
        stems: bool = False,
        shadow: bool = True,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool | None = None,
        colorbar_label: str = "",
        merge_overlaps: bool = True,
        label: str = "",
        max_points: int = 120,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "Z",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        zlim: Sequence[float] | None = None,
        elev: float = 26.0,
        azim: float = -58.0,
        projection: str = "persp",
        theta_unit: str = "rad",
        theta_zero: str = "E",
        clockwise: bool = False,
        compass: bool = False,
        inner_radius: float = 0.0,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Any:
        """Add or superpose a 2D `Scatter` cloud (or 3D `Scatter3D` when `z` is provided, or `Polar` when `projection='polar'`)."""
        if str(projection).strip().lower() == "polar":
            return self.polar(
                x_or_y,
                y,
                mode="scatter",
                theta_unit=theta_unit,
                theta_zero=theta_zero,
                clockwise=clockwise,
                compass=compass,
                inner_radius=inner_radius,
                s=sizes if sizes is not None else s,
                c=c,
                cmap=cmap,
                alpha=alpha,
                color=color,
                label=label,
                show_grid=grid,
                card_title=card_title,
                description=description,
                row=row,
                col=col,
                row_span=row_span,
                col_span=col_span,
            )
        if z is not None or is_3d_series_dict(x_or_y):
            return self.scatter3d(
                x_or_y,
                y,
                z,
                c=c,
                s=sizes if sizes is not None else s,
                icon=icon,
                label=label,
                color=color,
                cmap=cmap,
                alpha=alpha,
                stems=stems,
                shadow=shadow,
                vmin=vmin,
                vmax=vmax,
                colorbar=colorbar,
                colorbar_label=colorbar_label,
                xlabel=xlabel or "X",
                ylabel=ylabel or "Y",
                zlabel=zlabel,
                xlim=xlim,  # type: ignore[arg-type]
                ylim=ylim,  # type: ignore[arg-type]
                zlim=zlim,
                elev=elev,
                azim=azim,
                projection=projection,
                show_grid=grid,
                card_title=card_title,
                description=description,
                row=row,
                col=col,
                row_span=row_span,
                col_span=col_span,
            )
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Scatter):
                        return existing.scatter(
                            x_or_y,
                            y,
                            s=s,
                            sizes=sizes,
                            color=color,
                            cmap=cmap,
                            marker=marker,
                            alpha=alpha,
                            merge_overlaps=merge_overlaps,
                            label=label,
                            max_points=max_points,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                            card_title=card_title or None,
                            xlim=xlim,
                            ylim=ylim,
                            xmin=xmin,
                            xmax=xmax,
                            xstep=xstep,
                            ymin=ymin,
                            ymax=ymax,
                            ystep=ystep,
                        )
                    break

        visual = Scatter(
            x_or_y,
            y,
            s=s,
            sizes=sizes,
            color=color,
            cmap=cmap,
            marker=marker,
            alpha=alpha,
            merge_overlaps=merge_overlaps,
            label=label,
            max_points=max_points,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            legend=legend,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def bar(
        self,
        cats_or_vals: Any = None,
        values: Any = None,
        *,
        orientation: str = "v",
        mode: str = "grouped",
        base: Any = None,
        sort: str | bool | None = None,
        track: bool | float | None = None,
        gradient: bool = False,
        width: float = 0.72,
        bar_radius: float = 6.0,
        color: Any = None,
        cmap: str = "viridis",
        icon: Any = None,
        links: Any = None,
        show_values: bool = False,
        unit: str = "",
        precision: int | None = None,
        alpha: float = 0.92,
        label: str = "",
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        projection: str = "rectilinear",
        theta_unit: str = "rad",
        theta_zero: str = "E",
        clockwise: bool = False,
        compass: bool = False,
        inner_radius: float = 0.0,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Any:
        """Add or superpose a vertical/horizontal `Bar` series (or polar wind-rose bars when `projection='polar'`)."""
        if str(projection).strip().lower() == "polar":
            return self.polar(
                cats_or_vals,
                values,
                mode="bar",
                theta_unit=theta_unit,
                theta_zero=theta_zero,
                clockwise=clockwise,
                compass=compass,
                inner_radius=inner_radius,
                width=None if width == 0.72 else width,
                bottom=base,
                color=color,
                cmap=cmap,
                alpha=alpha,
                label=label,
                show_grid=grid,
                card_title=card_title,
                description=description,
                row=row,
                col=col,
                row_span=row_span,
                col_span=col_span,
            )
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Bar):
                        return existing.bar(
                            cats_or_vals,
                            values,
                            orientation=orientation if orientation != "v" else None,
                            mode=mode if mode != "grouped" else None,
                            base=base,
                            sort=sort,
                            track=track,
                            gradient=gradient if gradient else None,
                            width=width if width != 0.72 else None,
                            bar_radius=bar_radius if bar_radius != 6.0 else None,
                            color=color,
                            cmap=cmap,
                            icon=icon,
                            links=links,
                            show_values=show_values if show_values else None,
                            unit=unit if unit else None,
                            precision=precision,
                            alpha=alpha,
                            label=label,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                            card_title=card_title or None,
                            xlim=xlim,
                            ylim=ylim,
                            xmin=xmin,
                            xmax=xmax,
                            xstep=xstep,
                            ymin=ymin,
                            ymax=ymax,
                            ystep=ystep,
                        )
                    break

        visual = Bar(
            cats_or_vals,
            values,
            orientation=orientation,
            mode=mode,
            base=base,
            sort=sort,
            track=track,
            gradient=gradient,
            width=width,
            bar_radius=bar_radius,
            color=color,
            cmap=cmap,
            icon=icon,
            links=links,
            show_values=show_values,
            unit=unit,
            precision=precision,
            alpha=alpha,
            label=label,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            legend=legend,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def barh(
        self,
        cats_or_vals: Any = None,
        values: Any = None,
        **kwargs: Any,
    ) -> Bar:
        """Convenience alias calling `self.bar(..., orientation='h')`."""
        kwargs.setdefault("orientation", "h")
        return self.bar(cats_or_vals, values, **kwargs)

    def stem(
        self,
        x_or_y: Any = None,
        y: Any = None,
        *,
        orientation: str = "v",
        baseline: float = 0.0,
        linestyle: str = "solid",
        linewidth: float = 2.0,
        s: Any = 7.0,
        sizes: Any = None,
        color: Any = None,
        neg_color: str | None = None,
        cmap: str = "viridis",
        marker: Any = "circle",
        sort: str | bool | None = None,
        show_values: bool = False,
        unit: str = "",
        precision: int | None = None,
        alpha: float = 0.92,
        label: str = "",
        max_points: int = 120,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Stem:
        """Add or superpose a discrete `Stem` / lollipop series on the target grid cell."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Stem):
                        return existing.stem(
                            x_or_y,
                            y,
                            orientation=orientation if orientation != "v" else None,
                            baseline=baseline if baseline != 0.0 else None,
                            linestyle=linestyle,
                            linewidth=linewidth,
                            s=s,
                            sizes=sizes,
                            color=color,
                            neg_color=neg_color,
                            cmap=cmap,
                            marker=marker,
                            sort=sort,
                            show_values=show_values if show_values else None,
                            unit=unit if unit else None,
                            precision=precision,
                            alpha=alpha,
                            label=label,
                            max_points=max_points,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                            card_title=card_title or None,
                            xlim=xlim,
                            ylim=ylim,
                            xmin=xmin,
                            xmax=xmax,
                            xstep=xstep,
                            ymin=ymin,
                            ymax=ymax,
                            ystep=ystep,
                        )
                    break

        visual = Stem(
            x_or_y,
            y,
            orientation=orientation,
            baseline=baseline,
            linestyle=linestyle,
            linewidth=linewidth,
            s=s,
            sizes=sizes,
            color=color,
            neg_color=neg_color,
            cmap=cmap,
            marker=marker,
            sort=sort,
            show_values=show_values,
            unit=unit,
            precision=precision,
            alpha=alpha,
            label=label,
            max_points=max_points,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            legend=legend,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def step(
        self,
        x_or_source: Any = None,
        y: Any = None,
        *,
        where: str = "post",
        orientation: str = "v",
        linestyle: str = "solid",
        riser_style: str | bool | None = None,
        linewidth: float = 2.4,
        marker: Any = None,
        s: float = 7.0,
        fill: bool = False,
        fill_alpha: float = 0.18,
        baseline: float | None = None,
        alpha: float = 0.95,
        color: str | Sequence[str] | None = None,
        label: str = "",
        max_points: int = 120,
        unit: str = "",
        precision: int | None = None,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Step:
        """Add or superpose a staircase `Step` series on the target grid cell."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Step):
                        if card_title:
                            existing.label = card_title
                        if xlabel:
                            existing.xlabel = xlabel
                        if ylabel:
                            existing.ylabel = ylabel
                        return existing.step(
                            x_or_source,
                            y,
                            where=where,
                            label=label,
                            color=color if isinstance(color, str) else None,
                            linestyle=linestyle,
                            riser_style=riser_style,
                            linewidth=linewidth,
                            marker=marker,
                            s=s,
                            fill=fill,
                            fill_alpha=fill_alpha,
                            baseline=baseline,
                            alpha=alpha,
                            max_points=max_points,
                        )
                    break

        visual = Step(
            x_or_source,
            y,
            mode="step",
            where=where,
            orientation=orientation,
            linestyle=linestyle,
            riser_style=riser_style,
            linewidth=linewidth,
            marker=marker,
            s=s,
            fill=fill,
            fill_alpha=fill_alpha,
            baseline=baseline,
            alpha=alpha,
            color=color,
            label=label,
            max_points=max_points,
            unit=unit,
            precision=precision,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            legend=legend,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def stairs(
        self,
        values: Any = None,
        edges: Any = None,
        *,
        orientation: str = "v",
        baseline: float | None = 0.0,
        fill: bool = False,
        fill_alpha: float = 0.22,
        linestyle: str = "solid",
        riser_style: str | bool | None = None,
        linewidth: float = 2.4,
        marker: Any = None,
        s: float = 7.0,
        alpha: float = 0.95,
        color: str | Sequence[str] | None = None,
        label: str = "",
        max_points: int = 120,
        unit: str = "",
        precision: int | None = None,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str = True,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Step:
        """Add or superpose a binned interval `stairs` series on the target grid cell."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Step):
                        if card_title:
                            existing.label = card_title
                        if xlabel:
                            existing.xlabel = xlabel
                        if ylabel:
                            existing.ylabel = ylabel
                        return existing.stairs(
                            values,
                            edges,
                            baseline=baseline,
                            fill=fill,
                            fill_alpha=fill_alpha,
                            label=label,
                            color=color if isinstance(color, str) else None,
                            linestyle=linestyle,
                            riser_style=riser_style,
                            linewidth=linewidth,
                            marker=marker,
                            s=s,
                            alpha=alpha,
                            max_points=max_points,
                        )
                    break

        visual = Step(
            values,
            edges,
            mode="stairs",
            where="post",
            orientation=orientation,
            linestyle=linestyle,
            riser_style=riser_style,
            linewidth=linewidth,
            marker=marker,
            s=s,
            fill=fill,
            fill_alpha=fill_alpha,
            baseline=baseline,
            alpha=alpha,
            color=color,
            label=label,
            max_points=max_points,
            unit=unit,
            precision=precision,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            legend=legend,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    hist2d = _make_figure_chart_method(
        Hist2D,
        "hist2d",
        doc="Create a 2D rectangular density `Hist2D` cell (with 2D top-down default & 3D prism desynchronization).",
    )
    hist = _make_figure_chart_method(
        Hist,
        "hist",
        superpose_attr="hist",
        exclude_init_params=("xscale", "yscale"),
        doc="Create or superpose a 1D `Hist` cell at `(row, col)`.",
    )
    hexbin = _make_figure_chart_method(
        Hexbin,
        "hexbin",
        doc="Create a 2D hexagonal density / spatial aggregation `Hexbin` cell (with flush borders, `fx.Icon` hover zoom, and 3D basalt columns).",
    )
    boxplot = _make_figure_chart_method(
        Boxplot,
        "boxplot",
        superpose_attr="boxplot",
        exclude_init_params=("xscale", "yscale"),
        doc="Create or superpose a statistical box-and-whisker `Boxplot` cell at `(row, col)`.",
    )
    violinplot = _make_figure_chart_method(
        Violinplot,
        "violinplot",
        superpose_attr="violinplot",
        exclude_init_params=("xscale", "yscale"),
        doc="Create or superpose a kernel density `Violinplot` cell at `(row, col)`.",
    )
    errorbar = _make_figure_chart_method(
        Errorbar,
        "errorbar",
        superpose_attr="errorbar",
        exclude_init_params=("xscale", "yscale"),
        doc="Create or superpose an `Errorbar` cell at `(row, col)`.",
    )
    eventplot = _make_figure_chart_method(
        Eventplot,
        "eventplot",
        superpose_attr="eventplot",
        require_first_pos_for_superpose=True,
        exclude_init_params=("xscale", "yscale"),
        doc="Create or append parallel event lanes (`Eventplot`) at `(row, col)`.",
    )
    ecdf = _make_figure_chart_method(
        Ecdf,
        "ecdf",
        superpose_attr="ecdf",
        require_first_pos_for_superpose=True,
        doc="Create or append empirical CDF series (`Ecdf`) at `(row, col)`.",
    )
    pie = _make_figure_chart_method(
        Pie,
        "pie",
        superpose_attr="pie",
        require_first_pos_for_superpose=True,
        doc="Create or update a Grafana-style `Pie` / Donut chart at `(row, col)`.",
    )
    geomap = _make_figure_chart_method(
        Geomap,
        "geomap",
        superpose_attr="geomap",
        require_first_pos_for_superpose=True,
        doc="Create or update a layered geospatial `Geomap` (`global` or `local`) at `(row, col)`.",
    )
    image = _make_figure_chart_method(
        Image,
        "image",
        superpose_attr="image",
        require_first_pos_for_superpose=True,
        doc="Create or update an `Image` cell (Light file/PIL or Hard 2D/3D array + circular `loupe` & A/B `compare`) at `(row, col)`.",
    )
    radar = _make_figure_chart_method(
        Radar,
        "radar",
        superpose_attr="radar",
        require_first_pos_for_superpose=True,
        doc="Create or superpose a multi-series `Radar` / spider chart at `(row, col)`.",
    )
    node_graph = _make_figure_chart_method(
        NodeGraph,
        "node_graph",
        superpose_attr="node_graph",
        require_first_pos_for_superpose=True,
        doc="Create or update a network topology `NodeGraph` (`layered`, `force`, or `circular`) at `(row, col)`.",
    )
    colormesh = _make_figure_chart_method(
        Colormesh,
        "colormesh",
        doc="Add a 2D/3D `Colormesh` (rectilinear, non-uniform, or curvilinear quad mesh) at `(row, col)`.",
    )
    matrix = _make_figure_chart_method(
        Matrix,
        "matrix",
        doc="Add a strict 2D real or complex `Matrix` visualization at `(row, col)`.",
    )
    sparse = _make_figure_chart_method(
        Sparse,
        "sparse",
        doc="Add a 2D `Sparse` structural sparsity diagnostic visualization at `(row, col)`.",
    )
    contour = _make_figure_chart_method(
        Contour,
        "contour",
        doc="Add a 2D or 3D (`view='3d'`) `Contour` isoline chart at `(row, col)`.",
    )
    plot3d = _make_figure_chart_method(
        Plot3D,
        "plot3d",
        superpose_attr="plot3d",
        doc="Add or superpose a 3D line / trajectory chart (`Plot3D`) at `(row, col)`.",
    )
    scatter3d = _make_figure_chart_method(
        Scatter3D,
        "scatter3d",
        superpose_attr="scatter3d",
        doc="Add or superpose a 3D point cloud chart (`Scatter3D`) at `(row, col)`.",
    )
    surface = _make_figure_chart_method(
        Surface3D,
        "surface",
        doc="Add a unified 3D `Surface3D` (2D grid surface, wireframe, or 1D Delaunay `trisurf`) at `(row, col)`.",
    )
    bar3d = _make_figure_chart_method(
        Bar3D,
        "bar3d",
        doc="Add a 3D shaded prism bar chart (`Bar3D`) at `(row, col)`.",
    )
    quiver3d = _make_figure_chart_method(
        Quiver3D,
        "quiver3d",
        doc="Add a 3D spatial vector field chart (`Quiver3D`) at `(row, col)`.",
    )
    voxels = _make_figure_chart_method(
        Voxels,
        "voxels",
        doc="Add a 3D volumetric voxel grid (`Voxels`) with interior face culling at `(row, col)`.",
    )
    specgram = _make_figure_chart_method(
        Specgram,
        "specgram",
        doc="Add a time-frequency STFT / Mel `Specgram` (2D heatmap + 3D waterfall, static or live `AudioStream`) at `(row, col)`.",
    )
    psd = _make_figure_chart_method(
        Psd,
        "psd",
        doc="Add a Welch Power Spectral Density `Psd` chart (dB/Hz or linear, multi-series, auto-peaks, static or live `AudioStream`) at `(row, col)`.",
    )
    csd = _make_figure_chart_method(
        CrossSpectrum,
        "csd",
        factory=_csd_factory,
        doc="Add a two-signal Welch Cross Spectral Density `CrossSpectrum` chart (`|P_xy(f)|` + cross-phase) at `(row, col)`.",
    )
    cohere = _make_figure_chart_method(
        CrossSpectrum,
        "cohere",
        factory=_cohere_factory,
        doc="Add a two-signal Magnitude-Squared Coherence `CrossSpectrum` chart (`C_xy(f)` in `[0, 1]`) at `(row, col)`.",
    )
    magnitude_spectrum = _make_figure_chart_method(
        Spectrum,
        "magnitude_spectrum",
        factory=_magnitude_spectrum_factory,
        doc="Add an FFT Magnitude Spectrum `Spectrum` chart (`|X(f)|`, linear or dB) at `(row, col)`.",
    )
    phase_spectrum = _make_figure_chart_method(
        Spectrum,
        "phase_spectrum",
        factory=_phase_spectrum_factory,
        doc="Add an unwrapped FFT Phase Spectrum `Spectrum` chart (`rad` or `deg`) at `(row, col)`.",
    )
    angle_spectrum = _make_figure_chart_method(
        Spectrum,
        "angle_spectrum",
        factory=_angle_spectrum_factory,
        doc="Add a wrapped FFT Angle Spectrum `Spectrum` chart (`[-pi, pi]` or `[-180, 180]`) at `(row, col)`.",
    )
    acorr = _make_figure_chart_method(
        Correlogram,
        "acorr",
        factory=_acorr_factory,
        doc="Add an Autocorrelation `Correlogram` chart (`R_xx(lag)` with 95% confidence band & peak lag callout) at `(row, col)`.",
    )
    xcorr = _make_figure_chart_method(
        Correlogram,
        "xcorr",
        factory=_xcorr_factory,
        doc="Add a Cross-Correlation `Correlogram` chart (`R_xy(lag)` delay estimator with 95% confidence band) at `(row, col)`.",
    )
    polar = _make_figure_chart_method(
        Polar,
        "polar",
        doc="Add a continuous `Polar` coordinates chart (`line`, `bar`/wind-rose, `scatter`, superposition & radial thresholds) at `(row, col)`.",
    )
    tex = _make_figure_chart_method(
        Tex,
        "tex",
        doc="Add a `Tex` mathematical equation or multi-line LaTeX proof visual at `(row, col)`.",
    )
    tex_calculator = _make_figure_chart_method(
        TexCalculator,
        "tex_calculator",
        doc="Add an interactive `TexCalculator` formula editor & live calculator at `(row, col)`.",
    )
    broken_barh = _make_figure_chart_method(
        BrokenBarh,
        "broken_barh",
        superpose_attr="broken_barh",
        doc="Add a horizontal `BrokenBarh` (Gantt / timeline schedule with `fx.Icon` & milestones) at `(row, col)`.",
    )
    table = _make_figure_chart_method(
        Table,
        "table",
        doc="Add a modern interactive `Table` (`editable`, `add_rows`, `add_columns`, `import_csv`, `sortable`, and live `Table <-> Plot/Scatter/Bar` linking) at `(row, col)`.",
    )
    gauge = _make_figure_chart_method(
        Gauge,
        "gauge",
        doc="Add a unified `Gauge` indicator (`mode='radial'` arc/needle or `mode='bar'` basic/gradient/LCD) at `(row, col)`.",
    )
    bar_gauge = _make_figure_chart_method(
        Gauge,
        "bar_gauge",
        factory=_bar_gauge_factory,
        doc="Add a linear `Gauge(..., mode='bar')` (horizontal/vertical basic, gradient, or LCD bar gauge) at `(row, col)`.",
    )
    state_timeline = _make_figure_chart_method(
        StateTimeline,
        "state_timeline",
        doc="Add a continuous `StateTimeline` chart with state transitions, `fx.Icon`, and translucent `prediction=` forecast at `(row, col)`.",
    )
    status_history = _make_figure_chart_method(
        StatusHistory,
        "status_history",
        doc="Add a periodic `StatusHistory` discrete status grid with `fx.Icon` and translucent `prediction=` forecast at `(row, col)`.",
    )
    candlestick = _make_figure_chart_method(
        Candlestick,
        "candlestick",
        doc="Add a Japanese OHLC `Candlestick` chart with volume bars, moving averages, and translucent `prediction=` forecast at `(row, col)`.",
    )
    traces = _make_figure_chart_method(
        Traces,
        "traces",
        superpose_attr="traces",
        doc="Add a hierarchical `Traces` / waterfall chart with nested spans, descriptions, clickable links, and critical-path highlighting at `(row, col)`.",
    )
    waterfall = _make_figure_chart_method(
        Traces,
        "waterfall",
        superpose_attr="traces",
        doc="Alias of `traces()` — add a hierarchical `Traces` waterfall chart at `(row, col)`.",
    )
    flame_graph = _make_figure_chart_method(
        FlameGraph,
        "flame_graph",
        superpose_attr="flame_graph",
        doc="Add an interactive `FlameGraph` / Icicle chart with click-to-zoom, module coloring, diff mode, and cProfile support at `(row, col)`.",
    )
    model = _make_figure_chart_method(
        Model3D,
        "model",
        doc="Add a 3D mesh / procedural `Model3D` visualization (.obj/.stl/.ply, NumPy, wireframe/solid/rainbow, isometric, static/fix/rotate exposition) at `(row, col)`.",
    )
    pavage = _make_figure_chart_method(
        Pavage,
        "pavage",
        doc="Add a 2D Escher-style `Pavage` tessellation with constructive `fx.Tile`, vector lattice, auto-checker, and live Escher editor at `(row, col)`.",
    )

    def quiver(
        self,
        u_or_x: Any,
        v_or_y: Any = None,
        u: Any = None,
        v: Any = None,
        v_3d: Any = None,
        w_3d: Any = None,
        *,
        x: Any = None,
        y: Any = None,
        z: Any = None,
        w: Any = None,
        c: Any = None,
        cmap: str = "viridis",
        color: str | None = None,
        normalize: bool = False,
        pivot: str = "mid",
        scale: float = 1.0,
        stride: int = 1,
        linewidth: float = 1.6,
        alpha: float = 0.94,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool | None = None,
        colorbar_label: str = "",
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "Z",
        xlim: tuple[float, float] | None = None,
        ylim: tuple[float, float] | None = None,
        zlim: tuple[float, float] | None = None,
        geometry: str = "planar",
        elev: float = 22.0,
        azim: float = -20.0,
        projection: str = "persp",
        show_grid: bool = True,
        card_title: str = "",
        card_subtitle: str = "",
        no_bg: bool = False,
        frameless: bool = False,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Any:
        """Add a 2D `Quiver` vector field (or auto-detect 3D `Quiver3D` for 6-arg `(x, y, z, u, v, w)` or 3D `(U, V, W)`)."""
        is_3d_6arg = v_3d is not None and w_3d is not None
        is_3d_3arg = u is not None and v is None and v_3d is None and w_3d is None
        is_3d_kw = z is not None or w is not None
        if is_3d_6arg or is_3d_3arg or is_3d_kw:
            eff_piv = "tail" if pivot == "mid" else pivot
            eff_elev = 24.0 if elev == 22.0 else elev
            eff_azim = -56.0 if azim == -20.0 else azim
            if is_3d_6arg:
                return self.quiver3d(
                    u_or_x, v_or_y, u, v, v_3d, w_3d,
                    c=c, cmap=cmap, color=color, normalize=normalize, pivot=eff_piv,
                    scale=scale, linewidth=linewidth, alpha=alpha, vmin=vmin, vmax=vmax,
                    colorbar=colorbar, colorbar_label=colorbar_label,
                    xlabel=xlabel or "X", ylabel=ylabel or "Y", zlabel=zlabel,
                    xlim=xlim, ylim=ylim, zlim=zlim, elev=eff_elev, azim=eff_azim,
                    projection=projection, show_grid=show_grid, card_title=card_title,
                    description=card_subtitle, row=row, col=col, row_span=row_span, col_span=col_span,
                )
            if is_3d_kw and x is not None and y is not None and z is not None and w is not None:
                return self.quiver3d(
                    x, y, z, u_or_x, v_or_y, w,
                    c=c, cmap=cmap, color=color, normalize=normalize, pivot=eff_piv,
                    scale=scale, linewidth=linewidth, alpha=alpha, vmin=vmin, vmax=vmax,
                    colorbar=colorbar, colorbar_label=colorbar_label,
                    xlabel=xlabel or "X", ylabel=ylabel or "Y", zlabel=zlabel,
                    xlim=xlim, ylim=ylim, zlim=zlim, elev=eff_elev, azim=eff_azim,
                    projection=projection, show_grid=show_grid, card_title=card_title,
                    description=card_subtitle, row=row, col=col, row_span=row_span, col_span=col_span,
                )
            return self.quiver3d(
                u_or_x, v_or_y, u,
                c=c, cmap=cmap, color=color, normalize=normalize, pivot=eff_piv,
                scale=scale, linewidth=linewidth, alpha=alpha, vmin=vmin, vmax=vmax,
                colorbar=colorbar, colorbar_label=colorbar_label,
                xlabel=xlabel or "X", ylabel=ylabel or "Y", zlabel=zlabel,
                xlim=xlim, ylim=ylim, zlim=zlim, elev=eff_elev, azim=eff_azim,
                projection=projection, show_grid=show_grid, card_title=card_title,
                description=card_subtitle, row=row, col=col, row_span=row_span, col_span=col_span,
            )
        visual = Quiver(
            u_or_x, v_or_y, u, v,
            x=x, y=y, c=c, cmap=cmap, color=color, normalize=normalize,
            pivot=pivot, scale=scale, stride=stride, linewidth=linewidth, alpha=alpha,
            vmin=vmin, vmax=vmax, colorbar=colorbar, colorbar_label=colorbar_label,
            xlabel=xlabel, ylabel=ylabel, xlim=xlim, ylim=ylim,
            geometry=geometry, elev=elev, azim=azim, show_grid=show_grid,
            card_title=card_title, card_subtitle=card_subtitle,
            no_bg=no_bg, frameless=frameless, row_span=row_span, col_span=col_span,
        )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def wireframe(
        self,
        z_or_x: Any,
        y: Any = None,
        z: Any = None,
        *,
        x: Sequence[float] | None = None,
        triangles: Sequence[Sequence[int]] | None = None,
        contours: bool = False,
        cmap: str = "viridis",
        color: str | None = None,
        linewidth: float = 1.25,
        alpha: float = 0.94,
        stride: int = 1,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool | None = None,
        colorbar_label: str = "",
        xlabel: str = "X",
        ylabel: str = "Y",
        zlabel: str = "Z",
        xlim: Sequence[float] | None = None,
        ylim: Sequence[float] | None = None,
        zlim: Sequence[float] | None = None,
        elev: float = 28.0,
        azim: float = -56.0,
        projection: str = "persp",
        show_grid: bool = True,
        card_title: str = "",
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Surface3D:
        """Add a 3D wireframe surface (`Surface3D(..., fill=False, wireframe=True)`) at `(row, col)`."""
        return self.surface(
            z_or_x,
            y,
            z,
            x=x,
            triangles=triangles,
            fill=False,
            wireframe=True,
            lighting=False,
            contours=contours,
            cmap=cmap,
            color=color,
            linewidth=linewidth,
            alpha=alpha,
            stride=stride,
            vmin=vmin,
            vmax=vmax,
            colorbar=False if colorbar is None else colorbar,
            colorbar_label=colorbar_label,
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel=zlabel,
            xlim=xlim,
            ylim=ylim,
            zlim=zlim,
            elev=elev,
            azim=azim,
            projection=projection,
            show_grid=show_grid,
            card_title=card_title,
            description=description,
            row=row,
            col=col,
            row_span=row_span,
            col_span=col_span,
        )

    def trisurf(
        self,
        x: Any,
        y: Any = None,
        z: Any = None,
        triangles: Sequence[Sequence[int]] | None = None,
        *,
        fill: bool = True,
        wireframe: bool = True,
        lighting: bool = True,
        contours: bool = False,
        cmap: str = "viridis",
        color: str | None = None,
        edgecolor: str | None = None,
        linewidth: float = 0.85,
        alpha: float = 0.94,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool | None = None,
        colorbar_label: str = "",
        xlabel: str = "X",
        ylabel: str = "Y",
        zlabel: str = "Z",
        xlim: Sequence[float] | None = None,
        ylim: Sequence[float] | None = None,
        zlim: Sequence[float] | None = None,
        elev: float = 28.0,
        azim: float = -56.0,
        projection: str = "persp",
        show_grid: bool = True,
        card_title: str = "",
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Surface3D:
        """Add a triangulated 3D surface (`Surface3D`) with automatic Delaunay triangulation at `(row, col)`."""
        return self.surface(
            x,
            y,
            z,
            triangles=triangles,
            fill=fill,
            wireframe=wireframe,
            lighting=lighting,
            contours=contours,
            cmap=cmap,
            color=color,
            edgecolor=edgecolor,
            linewidth=linewidth,
            alpha=alpha,
            vmin=vmin,
            vmax=vmax,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel=zlabel,
            xlim=xlim,
            ylim=ylim,
            zlim=zlim,
            elev=elev,
            azim=azim,
            projection=projection,
            show_grid=show_grid,
            card_title=card_title,
            description=description,
            row=row,
            col=col,
            row_span=row_span,
            col_span=col_span,
        )
    streamplot = _make_figure_chart_method(
        Streamplot,
        "streamplot",
        doc="Add a 2D `Streamplot` continuous flow streamline chart (RK2 integration, segment colormapping, `fx.Matrix`) at `(row, col)`.",
    )
    triplot = _make_figure_chart_method(
        Triplot,
        "triplot",
        doc="Add a 2D `Triplot` unstructured triangular mesh (Delaunay, Sierpinski/midpoint subdivision, mathematical LOD zoom) at `(row, col)`.",
    )
    tricontour = _make_figure_chart_method(
        Tricontour,
        "tricontour",
        doc="Add a 2D `Tricontour` unstructured marching-triangles isoline chart at `(row, col)`.",
    )

    def tricontourf(
        self,
        x: Any,
        y: Any = None,
        z: Any = None,
        triangles: Sequence[Sequence[int]] | None = None,
        *,
        levels: int | Sequence[float] = 10,
        lines: bool = False,
        clabel: bool = False,
        show_mesh: bool = False,
        show_points: bool = False,
        cmap: str = "viridis",
        line_color: str | None = None,
        linewidth: float = 1.1,
        alpha: float = 0.92,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool = True,
        colorbar_label: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xlim: tuple[float, float] | None = None,
        ylim: tuple[float, float] | None = None,
        show_grid: bool = True,
        card_title: str = "",
        card_subtitle: str = "",
        no_bg: bool = False,
        frameless: bool = False,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Tricontour:
        """Add a filled 2D unstructured contour band chart (`Tricontour(..., fill=True)`) at `(row, col)`."""
        return self.tricontour(
            x,
            y,
            z,
            triangles,
            levels=levels,
            fill=True,
            lines=lines,
            clabel=clabel,
            show_mesh=show_mesh,
            show_points=show_points,
            cmap=cmap,
            line_color=line_color,
            linewidth=linewidth,
            alpha=alpha,
            vmin=vmin,
            vmax=vmax,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            xlabel=xlabel,
            ylabel=ylabel,
            xlim=xlim,
            ylim=ylim,
            show_grid=show_grid,
            card_title=card_title,
            card_subtitle=card_subtitle,
            no_bg=no_bg,
            frameless=frameless,
            row=row,
            col=col,
            row_span=row_span,
            col_span=col_span,
        )

    def contourf(
        self,
        z: Any,
        *,
        x: Sequence[float] | None = None,
        y: Sequence[float] | None = None,
        levels: int | Sequence[float] = 10,
        lines: bool = False,
        clabel: bool = False,
        cmap: str = "viridis",
        line_color: str | None = None,
        linewidth: float = 1.1,
        alpha: float = 0.92,
        vmin: float | None = None,
        vmax: float | None = None,
        colorbar: bool = True,
        colorbar_label: str = "",
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "",
        xlim: tuple[float, float] | None = None,
        ylim: tuple[float, float] | None = None,
        view: str = "2d",
        geometry: str = "planar",
        elev: float = 34.0,
        azim: float = -52.0,
        zscale: float = 1.0,
        show_grid: bool = True,
        card_title: str = "",
        card_subtitle: str = "",
        no_bg: bool = False,
        frameless: bool = False,
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Contour:
        """Add a filled 2D or 3D (`view='3d'`) contour band chart (`Contour(..., fill=True)`) at `(row, col)`."""
        return self.contour(
            z,
            x=x,
            y=y,
            levels=levels,
            fill=True,
            lines=lines,
            clabel=clabel,
            cmap=cmap,
            line_color=line_color,
            linewidth=linewidth,
            alpha=alpha,
            vmin=vmin,
            vmax=vmax,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel=zlabel,
            xlim=xlim,
            ylim=ylim,
            view=view,
            geometry=geometry,
            elev=elev,
            azim=azim,
            zscale=zscale,
            show_grid=show_grid,
            card_title=card_title,
            card_subtitle=card_subtitle,
            no_bg=no_bg,
            frameless=frameless,
            row=row,
            col=col,
            row_span=row_span,
            col_span=col_span,
        )

    def evaluate_frame(
        self,
        t: float,
        *,
        step_index: int | None = None,
    ) -> list[dict[str, Any]]:
        return [
            cell.evaluate_tick_update(t, step_index=step_index)
            for cell in self.cells
            if cell.is_dynamic
        ]

    def to_spec(
        self,
        *,
        t: float = 0.0,
        step_index: int | None = 0,
        bake_duration: float | None = None,
    ) -> dict[str, Any]:
        theme_dict = self.resolved_theme
        cell_dicts = []
        for c in self.cells:
            cd = c.to_dict(
                theme_dict=theme_dict,
                t=t,
                step_index=step_index,
                bake_duration=bake_duration,
                fps=self.fps,
            )
            if getattr(c, "link", None):
                cd["link"] = c.link
                cd["link_label"] = getattr(c, "link_label", "") or ""
            cell_dicts.append(cd)
        merged_icons: dict[str, Any] = {}
        for cd in cell_dicts:
            c_icons = cd.get("icons")
            if isinstance(c_icons, dict):
                merged_icons.update(c_icons)
            for th in cd.get("thresholds") or ():
                th_ic_id = th.get("icon_id")
                th_ic_sp = th.get("icon_spec")
                if isinstance(th_ic_id, str) and isinstance(th_ic_sp, dict):
                    merged_icons[th_ic_id] = th_ic_sp
        return {
            "version": "0.1",
            "id": self.id,
            "title": self.title,
            "subtitle": self.subtitle,
            "link": self.link,
            "link_label": self.link_label,
            "rows": self.rows,
            "cols": self.cols,
            "size": [self.size[0], self.size[1]],
            "fps": self.fps,
            "dynamic": self.is_dynamic,
            "theme": theme_dict,
            "style_overrides": _serialize_style_overrides(self.style),
            "toolbar": self.toolbar.to_dict(),
            "icons": merged_icons,
            "cells": cell_dicts,
        }

    def to_text(
        self,
        *,
        ansi: bool = True,
        width: int | None = None,
        t: float = 0.0,
        step_index: int | None = 0,
    ) -> str:
        spec = self.to_spec(t=t, step_index=step_index)
        return render_spec_to_terminal(spec, ansi=ansi, width=width)

    def reset_print(self) -> Figure:
        self._str_call_count = 0
        self._str_start_time = None
        self._str_prev_lines = 0
        self._str_last_ip_exec = None
        return self

    def print(
        self,
        *,
        duration: float | None = None,
        fps: int | None = None,
        controls: bool = True,
        ansi: bool = True,
        width: int | None = None,
    ) -> None:
        live_print_figure(
            self,
            duration=duration,
            fps=fps,
            controls=controls,
            ansi=ansi,
            width=width,
        )

    def __str__(self) -> str:
        ip = get_active_ipython_kernel()
        if ip is not None:
            exec_cnt = getattr(ip, "execution_count", None)
            if exec_cnt != self._str_last_ip_exec:
                self._str_prev_lines = 0
                self._str_last_ip_exec = exec_cnt

        now = time.monotonic()
        if self._str_call_count == 0 or self._str_start_time is None:
            self._str_start_time = now
            t = 0.0
        else:
            t = now - self._str_start_time

        step_idx = self._str_call_count
        self._str_call_count += 1

        rendered = self.to_text(ansi=True, t=t, step_index=step_idx)
        is_tty = bool(getattr(sys.stdout, "isatty", lambda: False)())

        if self._str_prev_lines > 0:
            if is_tty:
                prefix = f"\x1b[{self._str_prev_lines}A\r\x1b[J"
                self._str_prev_lines = rendered.count("\n") + 1
                return prefix + rendered
            if ip is not None:
                from IPython.display import clear_output  # type: ignore

                clear_output(wait=True)

        self._str_prev_lines = rendered.count("\n") + 1
        return rendered

    def __repr__(self) -> str:
        label = f" '{self.title}'" if self.title else ""
        return f"<fluxio.Figure{label} grid={self.rows}x{self.cols} cells={len(self.cells)}>"

    def _repr_html_(self) -> str:
        bake = max(5.0, self.morph_duration) if self.is_dynamic else None
        old_fps = self.fps
        if bake is not None and self.fps > 24:
            self.fps = 24
        try:
            spec = self.to_spec(t=0.0, step_index=0, bake_duration=bake)
        finally:
            self.fps = old_fps
        return render_jupyter_html(spec)

    def show(
        self,
        *,
        backend: str = "auto",
        block: bool = True,
        host: str = "127.0.0.1",
        port: int = 0,
        close_after: float | None = None,
    ) -> str:
        return _show_window(
            self,
            backend=backend,
            block=block,
            host=host,
            port=port,
            close_after=close_after,
        )

    def save(
        self,
        path: str | Path,
        *,
        duration: float = 3.0,
        fps: int | None = None,
        scale: float = 2.0,
        no_bg: bool = False,
        frameless: bool = False,
    ) -> Path:
        saved_style: dict[str, Any] | None = None
        if no_bg or frameless:
            saved_style = dict(self.style)
            self.style(no_bg=True, frameless=True if frameless else None)

        try:
            out = Path(path)
            out.parent.mkdir(parents=True, exist_ok=True)
            ext = out.suffix.lower()
            default_export_fps = min(20, self.fps) if ext == ".gif" else min(30, self.fps)
            effective_fps = fps if fps is not None else default_export_fps

            if ext == ".png":
                save_png(self, out, scale=scale)
            elif out.name.lower().endswith(".term.svg"):
                svg_title = f"terminal — {self.title}" if self.title else "terminal — print(fig)"
                out.write_text(
                    render_ansi_to_svg(self.to_text(ansi=True, width=76), title=svg_title),
                    encoding="utf-8",
                )
            elif ext == ".svg":
                save_svg(self, out)
            elif ext == ".gif":
                save_gif(self, out, duration=duration, fps=effective_fps, scale=scale)
            elif ext in (".mp4", ".webm"):
                save_video(self, out, duration=duration, fps=effective_fps, scale=scale)
            elif ext in (".html", ".htm"):
                bake = duration if self.is_dynamic else None
                old_fps = self.fps
                self.fps = effective_fps
                try:
                    spec = self.to_spec(t=0.0, step_index=0, bake_duration=bake)
                finally:
                    self.fps = old_fps
                html_doc = render_standalone_html(spec, ws_url=None, full_viewport=True)
                out.write_text(html_doc, encoding="utf-8")
            elif ext == ".json":
                bake = max(duration, self.morph_duration) if self.is_dynamic else None
                old_fps = self.fps
                self.fps = effective_fps
                try:
                    spec = self.to_spec(t=0.0, step_index=0, bake_duration=bake)
                finally:
                    self.fps = old_fps
                out.write_text(json.dumps(spec, ensure_ascii=False), encoding="utf-8")
                # Auto-sync components/fluxio-viewer.js when saving into an existing Slidev project
                resolved_parent = out.resolve().parent
                for cand in (resolved_parent, resolved_parent.parent, resolved_parent.parent.parent):
                    if (cand / "components" / "fluxio-viewer.js").is_file():
                        from .slidev import setup_slidev

                        setup_slidev(cand)
                        break
            elif ext == ".txt":
                out.write_text(self.to_text(ansi=False) + "\n", encoding="utf-8")
            elif ext == ".ans":
                out.write_text(self.to_text(ansi=True) + "\n", encoding="utf-8")
            else:
                raise ValueError(
                    f"Unsupported export format '{ext}'. Supported: .png, .svg, .gif, .mp4, .webm, .html, .json, .txt, .ans"
                )
            return out
        finally:
            if saved_style is not None:
                self.style.clear()
                self.style.update(saved_style)

_bind_subplot_slot_chart_methods(SubplotSlot, Figure)
