"""Core Figure container: subplot grid, `.style(...)`, hybrid `Visual` composition, and exports."""

from __future__ import annotations

import sys
import time
import uuid
from collections.abc import Iterator, Mapping, MutableMapping, Sequence
from pathlib import Path
from typing import Any

from .charts import (
    Axis2D,
    Bar,
    Boxplot,
    Ecdf,
    Errorbar,
    Eventplot,
    Hexbin,
    Hist,
    Hist2D,
    Number,
    NumberSource,
    Pie,
    Plot,
    Scatter,
    Stem,
    Step,
    Violinplot,
    Visual,
)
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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Number:
        return self._figure.number(
            value,
            label=label,
            unit=unit,
            prefix=prefix,
            precision=precision,
            color=color,
            description=description,
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

    def plot(
        self,
        x_or_y: Any,
        y: Any = None,
        *,
        x: Sequence[float] | None = None,
        stack: bool | str | None = None,
        unit: str = "",
        precision: int | None = None,
        label: str = "",
        color: str | Sequence[str] | None = None,
        linewidth: float = 2.4,
        linestyle: str = "solid",
        marker: str | None = None,
        fill: bool | None = None,
        fill_alpha: float | None = None,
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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Plot:
        return self._figure.plot(
            x_or_y,
            y,
            x=x,
            stack=stack,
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Plot:
        return self._figure.stackplot(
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Plot:
        return self._figure.fill_between(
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Plot:
        return self._figure.fill_betweenx(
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Axis2D:
        return self._figure.fill(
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

    def scatter(
        self,
        x_or_y: Any = None,
        y: Any = None,
        *,
        s: Any = 8.0,
        sizes: Any = None,
        color: Any = None,
        cmap: str = "viridis",
        marker: Any = "circle",
        alpha: float = 0.90,
        merge_overlaps: bool = True,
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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Scatter:
        return self._figure.scatter(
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
        if not isinstance(existing, Axis2D):
            raise RuntimeError(
                f"No Axis2D chart at ({self._row}, {self._col}) to attach a threshold to."
            )
        return existing.threshold(threshold_or_where, **kwargs)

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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Bar:
        return self._figure.bar(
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Stem:
        return self._figure.stem(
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Step:
        return self._figure.step(
            x_or_source,
            y,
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Step:
        return self._figure.stairs(
            values,
            edges,
            orientation=orientation,
            baseline=baseline,
            fill=fill,
            fill_alpha=fill_alpha,
            linestyle=linestyle,
            riser_style=riser_style,
            linewidth=linewidth,
            marker=marker,
            s=s,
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

    def hist2d(
        self,
        x: Any = None,
        y: Any = None,
        *,
        bins: Any = 20,
        range: Sequence[Sequence[float]] | None = None,
        weights: Sequence[float] | None = None,
        density: bool = False,
        stat: str = "count",
        cmin: float | None = None,
        cmax: float | None = None,
        show_empty: bool = False,
        gap: float = 0.0,
        cmap: str = "viridis",
        colorbar: bool = True,
        colorbar_label: str = "",
        vmin: float | None = None,
        vmax: float | None = None,
        allow_3d: bool = True,
        view: str = "2d",
        elev: float = 38.0,
        azim: float = -52.0,
        zscale: float = 1.0,
        unit: str = "",
        precision: int | None = None,
        alpha: float = 0.96,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = False,
        description: str = "",
        row_span: int = 1,
        col_span: int = 1,
    ) -> Hist2D:
        return self._figure.hist2d(
            x,
            y,
            bins=bins,
            range=range,
            weights=weights,
            density=density,
            stat=stat,
            cmin=cmin,
            cmax=cmax,
            show_empty=show_empty,
            gap=gap,
            cmap=cmap,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            vmin=vmin,
            vmax=vmax,
            allow_3d=allow_3d,
            view=view,
            elev=elev,
            azim=azim,
            zscale=zscale,
            unit=unit,
            precision=precision,
            alpha=alpha,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel=zlabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            description=description,
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

    def hist(
        self,
        data: Any = None,
        *,
        bins: Any = "auto",
        range: tuple[float, float] | Sequence[float] | None = None,
        weights: Sequence[float] | None = None,
        density: bool = False,
        stat: str = "count",
        cumulative: bool | int = False,
        histtype: str = "bar",
        kde: bool = False,
        orientation: str = "v",
        gap: float = 0.06,
        bar_radius: float = 3.0,
        linewidth: float = 2.0,
        alpha: float | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        label: str = "",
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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Hist:
        return self._figure.hist(
            data,
            bins=bins,
            range=range,
            weights=weights,
            density=density,
            stat=stat,
            cumulative=cumulative,
            histtype=histtype,
            kde=kde,
            orientation=orientation,
            gap=gap,
            bar_radius=bar_radius,
            linewidth=linewidth,
            alpha=alpha,
            color=color,
            cmap=cmap,
            label=label,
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

    def hexbin(
        self,
        x: Any = None,
        y: Any = None,
        *,
        C: Sequence[float] | None = None,
        reduce: str = "mean",
        gridsize: int | tuple[int, int] | Sequence[int] = 16,
        extent: Sequence[float] | None = None,
        density: bool = False,
        stat: str = "count",
        mincnt: int = 1,
        show_empty: bool = False,
        clip_border: bool = True,
        gap: float = 0.03,
        icon: Any = None,
        icon_pos: Any = "peak",
        icons: Any = None,
        icon_size: float | None = None,
        hover_zoom: float = 1.85,
        cmap: str = "viridis",
        colorbar: bool = True,
        colorbar_label: str = "",
        vmin: float | None = None,
        vmax: float | None = None,
        allow_3d: bool = True,
        view: str = "2d",
        elev: float = 38.0,
        azim: float = -52.0,
        zscale: float = 1.0,
        unit: str = "",
        precision: int | None = None,
        alpha: float = 0.96,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = False,
        description: str = "",
        row_span: int = 1,
        col_span: int = 1,
    ) -> Hexbin:
        return self._figure.hexbin(
            x,
            y,
            C=C,
            reduce=reduce,
            gridsize=gridsize,
            extent=extent,
            density=density,
            stat=stat,
            mincnt=mincnt,
            show_empty=show_empty,
            clip_border=clip_border,
            gap=gap,
            icon=icon,
            icon_pos=icon_pos,
            icons=icons,
            icon_size=icon_size,
            hover_zoom=hover_zoom,
            cmap=cmap,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            vmin=vmin,
            vmax=vmax,
            allow_3d=allow_3d,
            view=view,
            elev=elev,
            azim=azim,
            zscale=zscale,
            unit=unit,
            precision=precision,
            alpha=alpha,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel=zlabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            description=description,
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

    def boxplot(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        whis: float | tuple[float, float] | str = 1.5,
        notch: bool = False,
        showmeans: bool = False,
        showfliers: bool = True,
        points: bool = False,
        jitter: bool | None = None,
        varwidth: bool = False,
        gradient: bool = True,
        orientation: str = "v",
        sort: str | bool | None = None,
        width: float = 0.52,
        box_radius: float = 5.0,
        linewidth: float = 1.8,
        alpha: float = 0.86,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        label: str = "",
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
        legend: bool | str = False,
        description: str = "",
        row_span: int = 1,
        col_span: int = 1,
    ) -> Boxplot:
        return self._figure.boxplot(
            data,
            labels=labels,
            whis=whis,
            notch=notch,
            showmeans=showmeans,
            showfliers=showfliers,
            points=points,
            jitter=jitter,
            varwidth=varwidth,
            gradient=gradient,
            orientation=orientation,
            sort=sort,
            width=width,
            box_radius=box_radius,
            linewidth=linewidth,
            alpha=alpha,
            color=color,
            cmap=cmap,
            icon=icon,
            label=label,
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

    def violinplot(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        split: bool = False,
        split_labels: tuple[str, str] | Sequence[str] | None = None,
        side: str = "both",
        inner: str | None = "box",
        points: bool = False,
        jitter: bool | None = None,
        showmeans: bool = False,
        bw: str | float = "silverman",
        cut: float = 0.0,
        scale: str = "width",
        gradient: bool = True,
        orientation: str = "v",
        sort: str | bool | None = None,
        width: float = 0.76,
        linewidth: float = 1.8,
        alpha: float = 0.78,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        label: str = "",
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
        legend: bool | str | None = None,
        description: str = "",
        row_span: int = 1,
        col_span: int = 1,
    ) -> Violinplot:
        return self._figure.violinplot(
            data,
            labels=labels,
            split=split,
            split_labels=split_labels,
            side=side,
            inner=inner,
            points=points,
            jitter=jitter,
            showmeans=showmeans,
            bw=bw,
            cut=cut,
            scale=scale,
            gradient=gradient,
            orientation=orientation,
            sort=sort,
            width=width,
            linewidth=linewidth,
            alpha=alpha,
            color=color,
            cmap=cmap,
            icon=icon,
            label=label,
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

    def errorbar(
        self,
        x_or_y: Any = None,
        y: Any = None,
        *,
        yerr: Any = None,
        xerr: Any = None,
        line: bool = True,
        linestyle: str | bool | None = None,
        linewidth: float = 2.0,
        elinewidth: float = 1.6,
        capsize: float = 4.5,
        band: bool = False,
        marker: Any = "circle",
        s: Any = 6.5,
        sizes: Any = None,
        color: Any = None,
        cmap: str = "viridis",
        alpha: float = 0.92,
        label: str = "",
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
        row_span: int = 1,
        col_span: int = 1,
    ) -> Errorbar:
        return self._figure.errorbar(
            x_or_y,
            y,
            yerr=yerr,
            xerr=xerr,
            line=line,
            linestyle=linestyle,
            linewidth=linewidth,
            elinewidth=elinewidth,
            capsize=capsize,
            band=band,
            marker=marker,
            s=s,
            sizes=sizes,
            color=color,
            cmap=cmap,
            alpha=alpha,
            label=label,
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

    def eventplot(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        weights: Any = None,
        orientation: str = "h",
        linelength: float | Sequence[float] = 0.68,
        linewidth: float = 2.2,
        track: bool = True,
        rate: bool = False,
        sort: str | bool | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float = 0.90,
        label: str = "",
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
        legend: bool | str = False,
        description: str = "",
        row_span: int = 1,
        col_span: int = 1,
    ) -> Eventplot:
        return self._figure.eventplot(
            data,
            labels=labels,
            weights=weights,
            orientation=orientation,
            linelength=linelength,
            linewidth=linewidth,
            track=track,
            rate=rate,
            sort=sort,
            color=color,
            cmap=cmap,
            icon=icon,
            alpha=alpha,
            label=label,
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

    def ecdf(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        weights: Any = None,
        mode: str = "step",
        risers: bool | None = None,
        complementary: bool = False,
        stat: str = "proportion",
        ci: float | bool | None = None,
        band: bool = False,
        fill: bool = False,
        fill_alpha: float = 0.14,
        open_rings: bool = False,
        orientation: str = "v",
        linewidth: float = 2.3,
        linestyle: str = "solid",
        marker_size: float = 4.4,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float = 0.94,
        label: str = "",
        unit: str = "",
        precision: int | None = None,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xscale: str = "linear",
        yscale: str = "linear",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str | None = None,
        description: str = "",
        row_span: int = 1,
        col_span: int = 1,
    ) -> Ecdf:
        return self._figure.ecdf(
            data,
            labels=labels,
            weights=weights,
            mode=mode,
            risers=risers,
            complementary=complementary,
            stat=stat,
            ci=ci,
            band=band,
            fill=fill,
            fill_alpha=fill_alpha,
            open_rings=open_rings,
            orientation=orientation,
            linewidth=linewidth,
            linestyle=linestyle,
            marker_size=marker_size,
            color=color,
            cmap=cmap,
            icon=icon,
            alpha=alpha,
            label=label,
            unit=unit,
            precision=precision,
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
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

    def pie(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        donut: bool | float = False,
        inner_radius: float | None = None,
        wedge_width: float | None = None,
        start_angle: float = 90.0,
        clockwise: bool = True,
        pad_angle: float = 1.8,
        corner_radius: float = 5.0,
        explode: float | Sequence[float] | Mapping[str, float] | None = None,
        gradient: bool = True,
        linewidth: float = 1.8,
        show_labels: str | bool = "percent",
        callout: bool = False,
        center_label: str | None = None,
        center_value: str | bool | None = None,
        legend: str | bool = "right",
        sort: str | bool | None = None,
        transition_duration: float = 0.45,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float = 0.88,
        unit: str = "",
        precision: int | None = None,
        card_title: str = "",
        description: str = "",
        row_span: int = 1,
        col_span: int = 1,
    ) -> Pie:
        return self._figure.pie(
            data,
            labels=labels,
            donut=donut,
            inner_radius=inner_radius,
            wedge_width=wedge_width,
            start_angle=start_angle,
            clockwise=clockwise,
            pad_angle=pad_angle,
            corner_radius=corner_radius,
            explode=explode,
            gradient=gradient,
            linewidth=linewidth,
            show_labels=show_labels,
            callout=callout,
            center_label=center_label,
            center_value=center_value,
            legend=legend,
            sort=sort,
            transition_duration=transition_duration,
            color=color,
            cmap=cmap,
            icon=icon,
            alpha=alpha,
            unit=unit,
            precision=precision,
            card_title=card_title,
            description=description,
            row=self._row,
            col=self._col,
            row_span=row_span,
            col_span=col_span,
        )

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


class Figure:
    """Global Fluxio visualization container supporting grids, custom styles, terminal print, and exports."""

    def __init__(
        self,
        rows: int = 1,
        cols: int = 1,
        *,
        title: str = "",
        subtitle: str = "",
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
        *,
        x: Sequence[float] | None = None,
        stack: bool | str | None = None,
        unit: str = "",
        precision: int | None = None,
        label: str = "",
        color: str | Sequence[str] | None = None,
        linewidth: float = 2.4,
        linestyle: str = "solid",
        marker: str | None = None,
        fill: bool | None = None,
        fill_alpha: float | None = None,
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
    ) -> Plot:
        """Add or superpose a 2D line / stacked-area series (`Plot`) on the target grid cell."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Plot):
                        return existing.plot(
                            x_or_y,
                            y,
                            stack=stack,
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
        *,
        s: Any = 8.0,
        sizes: Any = None,
        color: Any = None,
        cmap: str = "viridis",
        marker: Any = "circle",
        alpha: float = 0.90,
        merge_overlaps: bool = True,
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
    ) -> Scatter:
        """Add or superpose a 2D point cloud (`Scatter`) on the target grid cell."""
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
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Bar:
        """Add or superpose a vertical/horizontal `Bar` series on the target grid cell."""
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

    def hist2d(
        self,
        x: Any = None,
        y: Any = None,
        *,
        bins: Any = 20,
        range: Sequence[Sequence[float]] | None = None,
        weights: Sequence[float] | None = None,
        density: bool = False,
        stat: str = "count",
        cmin: float | None = None,
        cmax: float | None = None,
        show_empty: bool = False,
        gap: float = 0.0,
        cmap: str = "viridis",
        colorbar: bool = True,
        colorbar_label: str = "",
        vmin: float | None = None,
        vmax: float | None = None,
        allow_3d: bool = True,
        view: str = "2d",
        elev: float = 38.0,
        azim: float = -52.0,
        zscale: float = 1.0,
        unit: str = "",
        precision: int | None = None,
        alpha: float = 0.96,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = False,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Hist2D:
        """Create a 2D rectangular density `Hist2D` cell (with 2D top-down default & 3D prism desynchronization)."""
        visual = Hist2D(
            x,
            y,
            bins=bins,
            range=range,
            weights=weights,
            density=density,
            stat=stat,
            cmin=cmin,
            cmax=cmax,
            show_empty=show_empty,
            gap=gap,
            cmap=cmap,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            vmin=vmin,
            vmax=vmax,
            allow_3d=allow_3d,
            view=view,
            elev=elev,
            azim=azim,
            zscale=zscale,
            unit=unit,
            precision=precision,
            alpha=alpha,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel=zlabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def hist(
        self,
        data: Any = None,
        *,
        bins: Any = "auto",
        range: tuple[float, float] | Sequence[float] | None = None,
        weights: Sequence[float] | None = None,
        density: bool = False,
        stat: str = "count",
        cumulative: bool | int = False,
        histtype: str = "bar",
        kde: bool = False,
        orientation: str = "v",
        gap: float = 0.06,
        bar_radius: float = 3.0,
        linewidth: float = 2.0,
        alpha: float | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        label: str = "",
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
    ) -> Hist:
        """Create or superpose a 1D `Hist` cell at `(row, col)`."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Hist):
                        return existing.hist(
                            data,
                            weights=weights,
                            kde=kde if kde else None,
                            color=color,
                            cmap=cmap,
                            alpha=alpha,
                            label=label,
                            card_title=card_title or None,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                        )
                    break

        visual = Hist(
            data,
            bins=bins,
            range=range,
            weights=weights,
            density=density,
            stat=stat,
            cumulative=cumulative,
            histtype=histtype,
            kde=kde,
            orientation=orientation,
            gap=gap,
            bar_radius=bar_radius,
            linewidth=linewidth,
            alpha=alpha,
            color=color,
            cmap=cmap,
            label=label,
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

    def hexbin(
        self,
        x: Any = None,
        y: Any = None,
        *,
        C: Sequence[float] | None = None,
        reduce: str = "mean",
        gridsize: int | tuple[int, int] | Sequence[int] = 16,
        extent: Sequence[float] | None = None,
        density: bool = False,
        stat: str = "count",
        mincnt: int = 1,
        show_empty: bool = False,
        clip_border: bool = True,
        gap: float = 0.03,
        icon: Any = None,
        icon_pos: Any = "peak",
        icons: Any = None,
        icon_size: float | None = None,
        hover_zoom: float = 1.85,
        cmap: str = "viridis",
        colorbar: bool = True,
        colorbar_label: str = "",
        vmin: float | None = None,
        vmax: float | None = None,
        allow_3d: bool = True,
        view: str = "2d",
        elev: float = 38.0,
        azim: float = -52.0,
        zscale: float = 1.0,
        unit: str = "",
        precision: int | None = None,
        alpha: float = 0.96,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        zlabel: str = "",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = False,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Hexbin:
        """Create a 2D hexagonal density / spatial aggregation `Hexbin` cell (with flush borders, `fx.Icon` hover zoom, and 3D basalt columns)."""
        visual = Hexbin(
            x,
            y,
            C=C,
            reduce=reduce,
            gridsize=gridsize,
            extent=extent,
            density=density,
            stat=stat,
            mincnt=mincnt,
            show_empty=show_empty,
            clip_border=clip_border,
            gap=gap,
            icon=icon,
            icon_pos=icon_pos,
            icons=icons,
            icon_size=icon_size,
            hover_zoom=hover_zoom,
            cmap=cmap,
            colorbar=colorbar,
            colorbar_label=colorbar_label,
            vmin=vmin,
            vmax=vmax,
            allow_3d=allow_3d,
            view=view,
            elev=elev,
            azim=azim,
            zscale=zscale,
            unit=unit,
            precision=precision,
            alpha=alpha,
            card_title=card_title,
            xlabel=xlabel,
            ylabel=ylabel,
            zlabel=zlabel,
            xlim=xlim,
            ylim=ylim,
            xmin=xmin,
            xmax=xmax,
            xstep=xstep,
            ymin=ymin,
            ymax=ymax,
            ystep=ystep,
            grid=grid,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

    def boxplot(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        whis: float | tuple[float, float] | str = 1.5,
        notch: bool = False,
        showmeans: bool = False,
        showfliers: bool = True,
        points: bool = False,
        jitter: bool | None = None,
        varwidth: bool = False,
        gradient: bool = True,
        orientation: str = "v",
        sort: str | bool | None = None,
        width: float = 0.52,
        box_radius: float = 5.0,
        linewidth: float = 1.8,
        alpha: float = 0.86,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        label: str = "",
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
        legend: bool | str = False,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Boxplot:
        """Create or superpose a statistical `Boxplot` cell at `(row, col)`."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Boxplot):
                        return existing.boxplot(
                            data,
                            labels=labels,
                            color=color,
                            cmap=cmap,
                            icon=icon,
                            label=label,
                            card_title=card_title or None,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                        )
                    break

        visual = Boxplot(
            data,
            labels=labels,
            whis=whis,
            notch=notch,
            showmeans=showmeans,
            showfliers=showfliers,
            points=points,
            jitter=jitter,
            varwidth=varwidth,
            gradient=gradient,
            orientation=orientation,
            sort=sort,
            width=width,
            box_radius=box_radius,
            linewidth=linewidth,
            alpha=alpha,
            color=color,
            cmap=cmap,
            icon=icon,
            label=label,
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

    def violinplot(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        split: bool = False,
        split_labels: tuple[str, str] | Sequence[str] | None = None,
        side: str = "both",
        inner: str | None = "box",
        points: bool = False,
        jitter: bool | None = None,
        showmeans: bool = False,
        bw: str | float = "silverman",
        cut: float = 0.0,
        scale: str = "width",
        gradient: bool = True,
        orientation: str = "v",
        sort: str | bool | None = None,
        width: float = 0.76,
        linewidth: float = 1.8,
        alpha: float = 0.78,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        label: str = "",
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
        legend: bool | str | None = None,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Violinplot:
        """Create or superpose a kernel density `Violinplot` cell at `(row, col)`."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Violinplot):
                        return existing.violinplot(
                            data,
                            labels=labels,
                            split=split,
                            split_labels=split_labels,
                            side=side,
                            inner=inner,
                            color=color,
                            cmap=cmap,
                            icon=icon,
                            label=label,
                            card_title=card_title or None,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                        )
                    break

        visual = Violinplot(
            data,
            labels=labels,
            split=split,
            split_labels=split_labels,
            side=side,
            inner=inner,
            points=points,
            jitter=jitter,
            showmeans=showmeans,
            bw=bw,
            cut=cut,
            scale=scale,
            gradient=gradient,
            orientation=orientation,
            sort=sort,
            width=width,
            linewidth=linewidth,
            alpha=alpha,
            color=color,
            cmap=cmap,
            icon=icon,
            label=label,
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

    def errorbar(
        self,
        x_or_y: Any = None,
        y: Any = None,
        *,
        yerr: Any = None,
        xerr: Any = None,
        line: bool = True,
        linestyle: str | bool | None = None,
        linewidth: float = 2.0,
        elinewidth: float = 1.6,
        capsize: float = 4.5,
        band: bool = False,
        marker: Any = "circle",
        s: Any = 6.5,
        sizes: Any = None,
        color: Any = None,
        cmap: str = "viridis",
        alpha: float = 0.92,
        label: str = "",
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
    ) -> Errorbar:
        """Create or superpose an `Errorbar` cell at `(row, col)`."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col:
                    if isinstance(existing, Errorbar):
                        return existing.errorbar(
                            x_or_y,
                            y,
                            yerr=yerr,
                            xerr=xerr,
                            line=line,
                            linestyle=linestyle,
                            linewidth=linewidth,
                            elinewidth=elinewidth,
                            capsize=capsize,
                            band=band,
                            marker=marker,
                            s=s,
                            sizes=sizes,
                            color=color,
                            cmap=cmap,
                            alpha=alpha,
                            label=label,
                            card_title=card_title or None,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                            xlim=xlim,
                            ylim=ylim,
                            xmin=xmin,
                            xmax=xmax,
                            xstep=xstep,
                            ymin=ymin,
                            ymax=ymax,
                            ystep=ystep,
                            legend=legend,
                        )
                    break

        visual = Errorbar(
            x_or_y,
            y,
            yerr=yerr,
            xerr=xerr,
            line=line,
            linestyle=linestyle,
            linewidth=linewidth,
            elinewidth=elinewidth,
            capsize=capsize,
            band=band,
            marker=marker,
            s=s,
            sizes=sizes,
            color=color,
            cmap=cmap,
            alpha=alpha,
            label=label,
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

    def eventplot(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        weights: Any = None,
        orientation: str = "h",
        linelength: float | Sequence[float] = 0.68,
        linewidth: float = 2.2,
        track: bool = True,
        rate: bool = False,
        sort: str | bool | None = None,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float = 0.90,
        label: str = "",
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
        legend: bool | str = False,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Eventplot:
        """Create or append parallel event lanes (`Eventplot`) at `(row, col)`."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col and isinstance(existing, Eventplot):
                    if data is not None:
                        existing.eventplot(
                            data,
                            labels=labels,
                            weights=weights,
                            orientation=orientation,
                            linelength=linelength,
                            linewidth=linewidth,
                            track=track,
                            rate=rate,
                            sort=sort,
                            color=color,
                            cmap=cmap,
                            icon=icon,
                            alpha=alpha,
                            label=label,
                            card_title=card_title or None,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                        )
                    return existing

        visual = Eventplot(
            data,
            labels=labels,
            weights=weights,
            orientation=orientation,
            linelength=linelength,
            linewidth=linewidth,
            track=track,
            rate=rate,
            sort=sort,
            color=color,
            cmap=cmap,
            icon=icon,
            alpha=alpha,
            label=label,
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

    def ecdf(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        weights: Any = None,
        mode: str = "step",
        risers: bool | None = None,
        complementary: bool = False,
        stat: str = "proportion",
        ci: float | bool | None = None,
        band: bool = False,
        fill: bool = False,
        fill_alpha: float = 0.14,
        open_rings: bool = False,
        orientation: str = "v",
        linewidth: float = 2.3,
        linestyle: str = "solid",
        marker_size: float = 4.4,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float = 0.94,
        label: str = "",
        unit: str = "",
        precision: int | None = None,
        card_title: str = "",
        xlabel: str = "",
        ylabel: str = "",
        xscale: str = "linear",
        yscale: str = "linear",
        xlim: Sequence[float | None] | None = None,
        ylim: Sequence[float | None] | None = None,
        xmin: float | None = None,
        xmax: float | None = None,
        xstep: float | None = None,
        ymin: float | None = None,
        ymax: float | None = None,
        ystep: float | None = None,
        grid: bool = True,
        legend: bool | str | None = None,
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Ecdf:
        """Create or append empirical CDF series (`Ecdf`) at `(row, col)`."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col and isinstance(existing, Ecdf):
                    if data is not None:
                        existing.ecdf(
                            data,
                            labels=labels,
                            weights=weights,
                            mode=mode,
                            risers=risers,
                            complementary=complementary,
                            stat=stat,
                            ci=ci,
                            band=band,
                            fill=fill,
                            open_rings=open_rings,
                            orientation=orientation,
                            linewidth=linewidth,
                            linestyle=linestyle,
                            marker_size=marker_size,
                            color=color,
                            cmap=cmap,
                            icon=icon,
                            alpha=alpha,
                            label=label,
                            card_title=card_title or None,
                            xlabel=xlabel or None,
                            ylabel=ylabel or None,
                            legend=legend,
                        )
                    return existing

        visual = Ecdf(
            data,
            labels=labels,
            weights=weights,
            mode=mode,
            risers=risers,
            complementary=complementary,
            stat=stat,
            ci=ci,
            band=band,
            fill=fill,
            fill_alpha=fill_alpha,
            open_rings=open_rings,
            orientation=orientation,
            linewidth=linewidth,
            linestyle=linestyle,
            marker_size=marker_size,
            color=color,
            cmap=cmap,
            icon=icon,
            alpha=alpha,
            label=label,
            unit=unit,
            precision=precision,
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

    def pie(
        self,
        data: Any = None,
        *,
        labels: Sequence[str] | None = None,
        donut: bool | float = False,
        inner_radius: float | None = None,
        wedge_width: float | None = None,
        start_angle: float = 90.0,
        clockwise: bool = True,
        pad_angle: float = 1.8,
        corner_radius: float = 5.0,
        explode: float | Sequence[float] | Mapping[str, float] | None = None,
        gradient: bool = True,
        linewidth: float = 1.8,
        show_labels: str | bool = "percent",
        callout: bool = False,
        center_label: str | None = None,
        center_value: str | bool | None = None,
        legend: str | bool = "right",
        sort: str | bool | None = None,
        transition_duration: float = 0.45,
        color: str | Sequence[str] | None = None,
        cmap: str | None = None,
        icon: Any = None,
        alpha: float = 0.88,
        unit: str = "",
        precision: int | None = None,
        card_title: str = "",
        description: str = "",
        row: int | None = None,
        col: int | None = None,
        row_span: int = 1,
        col_span: int = 1,
    ) -> Pie:
        """Create or update a Grafana-style `Pie` / Donut chart at `(row, col)`."""
        if row is not None and col is not None:
            for existing in self.cells:
                if existing.row == row and existing.col == col and isinstance(existing, Pie):
                    if data is not None:
                        existing.pie(
                            data,
                            labels=labels,
                            donut=donut,
                            inner_radius=inner_radius,
                            wedge_width=wedge_width,
                            explode=explode,
                            show_labels=show_labels,
                            callout=callout,
                            center_label=center_label,
                            center_value=center_value,
                            legend=legend,
                            sort=sort,
                            color=color,
                            cmap=cmap,
                            icon=icon,
                            alpha=alpha,
                            card_title=card_title or None,
                        )
                    return existing

        visual = Pie(
            data,
            labels=labels,
            donut=donut,
            inner_radius=inner_radius,
            wedge_width=wedge_width,
            start_angle=start_angle,
            clockwise=clockwise,
            pad_angle=pad_angle,
            corner_radius=corner_radius,
            explode=explode,
            gradient=gradient,
            linewidth=linewidth,
            show_labels=show_labels,
            callout=callout,
            center_label=center_label,
            center_value=center_value,
            legend=legend,
            sort=sort,
            transition_duration=transition_duration,
            color=color,
            cmap=cmap,
            icon=icon,
            alpha=alpha,
            unit=unit,
            precision=precision,
            card_title=card_title,
            description=description,
            row_span=row_span,
            col_span=col_span,
        )
        self.add(visual, row=row, col=col, row_span=row_span, col_span=col_span)
        return visual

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
        cell_dicts = [
            c.to_dict(
                theme_dict=theme_dict,
                t=t,
                step_index=step_index,
                bake_duration=bake_duration,
                fps=self.fps,
            )
            for c in self.cells
        ]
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
            "rows": self.rows,
            "cols": self.cols,
            "size": [self.size[0], self.size[1]],
            "fps": self.fps,
            "dynamic": self.is_dynamic,
            "theme": theme_dict,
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
    ) -> Path:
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
        elif ext == ".txt":
            out.write_text(self.to_text(ansi=False) + "\n", encoding="utf-8")
        elif ext == ".ans":
            out.write_text(self.to_text(ansi=True) + "\n", encoding="utf-8")
        else:
            raise ValueError(
                f"Unsupported export format '{ext}'. Supported: .png, .svg, .gif, .mp4, .webm, .html, .txt, .ans"
            )
        return out
