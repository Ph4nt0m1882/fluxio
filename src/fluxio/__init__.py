"""Fluxio — Modern, lightweight, real-time visualization engine for Python & AI chatbots."""

from __future__ import annotations
from pathlib import Path
from .charts import (
    Axis2D,
    Bar,
    Boxplot,
    Colormesh,
    Contour,
    Ecdf,
    Errorbar,
    Eventplot,
    Field2D,
    Geomap,
    Hexbin,
    Hist,
    Hist2D,
    Image,
    Indicator,
    Matrix,
    MatrixSparseAccessor,
    NodeGraph,
    Number,
    Pie,
    Plot,
    Polar2D,
    Radar,
    Scatter,
    Scene,
    Space3D,
    Sparse,
    Stem,
    Step,
    Violinplot,
    Visual,
    barh,
    boxplot,
    colormesh,
    contour,
    contourf,
    ecdf,
    errorbar,
    eventplot,
    fill,
    fill_between,
    fill_betweenx,
    geomap,
    hexbin,
    hist,
    hist2d,
    image,
    matrix,
    node_graph,
    pie,
    plot,
    radar,
    sparse,
    stackplot,
    stairs,
    step,
    violinplot,
)
from .figure import Figure, FigureStyle, SubplotSlot
from .icon import Icon
from .morph import MorphItem
from .protocol import NumberCell, ToolbarConfig
from .slidev import SLIDEV_DARK_THEME, SLIDEV_LIGHT_THEME, setup_slidev
from .threshold import Threshold
from .text_render import render_spec_to_terminal
from .theme import (
    BUILTIN_THEMES,
    VALID_ACCENT_SIDES,
    VALID_VARIANTS,
    BackgroundImage,
    Gradient,
    resolve_cell_style,
    resolve_theme,
)
from .window import show

__version__ = "0.1.0"

__all__ = [
    "BUILTIN_THEMES",
    "SLIDEV_DARK_THEME",
    "SLIDEV_LIGHT_THEME",
    "VALID_ACCENT_SIDES",
    "VALID_VARIANTS",
    "Axis2D",
    "BackgroundImage",
    "Bar",
    "Boxplot",
    "Colormesh",
    "Contour",
    "Ecdf",
    "Errorbar",
    "Eventplot",
    "Field2D",
    "Figure",
    "FigureStyle",
    "Geomap",
    "Gradient",
    "Hexbin",
    "Hist",
    "Hist2D",
    "Icon",
    "Image",
    "Indicator",
    "Matrix",
    "MatrixSparseAccessor",
    "MorphItem",
    "NodeGraph",
    "Number",
    "NumberCell",
    "Pie",
    "Plot",
    "Polar2D",
    "Radar",
    "Scatter",
    "Scene",
    "Space3D",
    "Sparse",
    "Stem",
    "Step",
    "SubplotSlot",
    "Threshold",
    "ToolbarConfig",
    "Violinplot",
    "Visual",
    "barh",
    "boxplot",
    "colormesh",
    "contour",
    "contourf",
    "ecdf",
    "errorbar",
    "eventplot",
    "fill",
    "fill_between",
    "fill_betweenx",
    "geomap",
    "hexbin",
    "hist",
    "hist2d",
    "image",
    "llm_context",
    "matrix",
    "node_graph",
    "pie",
    "plot",
    "print",
    "radar",
    "render_spec_to_terminal",
    "resolve_cell_style",
    "resolve_theme",
    "save",
    "setup_slidev",
    "show",
    "sparse",
    "stackplot",
    "stairs",
    "step",
    "violinplot",
]


def print(
    fig: Figure | Visual,
    *,
    duration: float | None = None,
    fps: int | None = None,
    controls: bool = True,
    ansi: bool = True,
    width: int | None = None,
) -> None:
    """Convenience wrapper calling `fig.print(...)` for live in-place terminal/Jupyter display."""
    fig.print(
        duration=duration,
        fps=fps,
        controls=controls,
        ansi=ansi,
        width=width,
    )


def llm_context(
    mode: str = "compact",
    *,
    chart: str | None = None,
) -> str:
    """Return AI-optimized Fluxio documentation at runtime (`'compact'`, `'full'`, `'stub'`, or `chart='...'`)."""
    from .ai_docs import llm_context as _llm_context

    return _llm_context(mode=mode, chart=chart)


def save(
    fig: Figure | Visual,
    path: str | Path,
    *,
    duration: float = 3.0,
    fps: int | None = None,
    scale: float = 2.0,
    no_bg: bool = False,
    frameless: bool = False,
) -> Path:
    """Convenience function calling `fig.save(...)`."""
    return fig.save(
        path,
        duration=duration,
        fps=fps,
        scale=scale,
        no_bg=no_bg,
        frameless=frameless,
    )
