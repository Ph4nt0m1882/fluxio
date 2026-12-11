"""Fluxio 3-level visualization class hierarchy (`Visual` -> Family -> Concrete Chart)."""

from .bar import Bar, barh
from .bar3d import Bar3D, bar3d
from .base import Visual
from .boxplot import Boxplot, boxplot
from .broken_barh import BrokenBarh, broken_barh
from .candlestick import Candlestick, candlestick
from .gauge import Gauge, bar_gauge, gauge
from .state_timeline import StateTimeline, state_timeline
from .status_history import StatusHistory, status_history
from .table import Table, TableColumnRef, table
from .traces import Traces, traces, waterfall
from .flame_graph import FlameGraph, flame_graph
from .model import Model3D, model
from .pavage import Circle, Pavage, Quad, Segment, Tile, TilingCheck, Triangle, pavage
from .colormesh import Colormesh, colormesh
from .contour import Contour, contour, contourf
from .correlogram import Correlogram, acorr, xcorr
from .cross_spectrum import CrossSpectrum, cohere, csd
from .ecdf import Ecdf, ecdf
from .errorbar import Errorbar, errorbar
from .eventplot import Eventplot, eventplot
from .families import (
    Axis2D,
    Field2D,
    Indicator,
    Polar2D,
    Scene,
    Space3D,
    format_number_value,
)
from .geomap import Geomap, geomap
from .hexbin import Hexbin, hexbin
from .hist import Hist, hist
from .hist2d import Hist2D, hist2d
from .image import Image, image
from .matrix import Matrix, matrix
from .node_graph import NodeGraph, node_graph
from .number import Number, NumberSource
from .pie import Pie, pie
from .plot import (
    Plot,
    axhspan,
    axhline,
    axline,
    axvspan,
    axvline,
    fill,
    fill_between,
    fill_betweenx,
    hlines,
    loglog,
    plot,
    semilogx,
    semilogy,
    stackplot,
    vlines,
)
from .plot3d import Plot3D, plot3d
from .polar import Polar, polar
from .psd import Psd, psd
from .quiver import Quiver, quiver
from .quiver3d import Quiver3D, quiver3d
from .radar import Radar, radar
from .scatter import Scatter, scatter
from .scatter3d import Scatter3D, scatter3d
from .sparse import MatrixSparseAccessor, Sparse, sparse
from .specgram import Specgram, specgram
from .spectrum import Spectrum, angle_spectrum, magnitude_spectrum, phase_spectrum
from .stem import Stem
from .step import Step, stairs, step
from .streamplot import Streamplot, streamplot
from .surface3d import Surface3D, surface, trisurf, wireframe
from .tex import Tex, tex
from .tex_calculator import TexCalculator, tex_calculator
from .tricontour import Tricontour, tricontour, tricontourf
from .triplot import Triplot, triplot
from .violinplot import Violinplot, violinplot
from .voxels import Voxels, voxels

__all__ = [
    "Axis2D",
    "Bar",
    "Bar3D",
    "Boxplot",
    "BrokenBarh",
    "Candlestick",
    "Gauge",
    "StateTimeline",
    "StatusHistory",
    "Table",
    "TableColumnRef",
    "Traces",
    "FlameGraph",
    "Model3D",
    "Circle",
    "Pavage",
    "Quad",
    "Segment",
    "Tile",
    "TilingCheck",
    "Triangle",
    "Colormesh",
    "Contour",
    "Correlogram",
    "CrossSpectrum",
    "Ecdf",
    "Errorbar",
    "Eventplot",
    "Field2D",
    "Geomap",
    "Hexbin",
    "Hist",
    "Hist2D",
    "Image",
    "Indicator",
    "Matrix",
    "MatrixSparseAccessor",
    "NodeGraph",
    "Number",
    "NumberSource",
    "Pie",
    "Plot",
    "Plot3D",
    "Polar",
    "Polar2D",
    "Psd",
    "Quiver",
    "Quiver3D",
    "Radar",
    "Scatter",
    "Scatter3D",
    "Scene",
    "Space3D",
    "Sparse",
    "Specgram",
    "Spectrum",
    "Stem",
    "Step",
    "Streamplot",
    "Surface3D",
    "Tex",
    "TexCalculator",
    "Tricontour",
    "Triplot",
    "Violinplot",
    "Visual",
    "Voxels",
    "acorr",
    "angle_spectrum",
    "axhspan",
    "axhline",
    "axline",
    "axvspan",
    "axvline",
    "bar3d",
    "barh",
    "boxplot",
    "broken_barh",
    "bar_gauge",
    "candlestick",
    "gauge",
    "state_timeline",
    "status_history",
    "table",
    "traces",
    "waterfall",
    "flame_graph",
    "model",
    "pavage",
    "cohere",
    "colormesh",
    "contour",
    "contourf",
    "csd",
    "ecdf",
    "errorbar",
    "eventplot",
    "fill",
    "fill_between",
    "fill_betweenx",
    "format_number_value",
    "geomap",
    "hexbin",
    "hist",
    "hist2d",
    "hlines",
    "image",
    "loglog",
    "magnitude_spectrum",
    "matrix",
    "node_graph",
    "phase_spectrum",
    "pie",
    "plot",
    "plot3d",
    "polar",
    "psd",
    "quiver",
    "quiver3d",
    "radar",
    "scatter",
    "scatter3d",
    "semilogx",
    "semilogy",
    "sparse",
    "specgram",
    "stackplot",
    "stairs",
    "step",
    "streamplot",
    "surface",
    "tex",
    "tex_calculator",
    "tricontour",
    "tricontourf",
    "triplot",
    "trisurf",
    "violinplot",
    "vlines",
    "voxels",
    "wireframe",
    "xcorr",
]
