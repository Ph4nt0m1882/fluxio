"""Fluxio 3-level visualization class hierarchy (`Visual` -> Family -> Concrete Chart)."""

from .bar import Bar, barh
from .base import Visual
from .boxplot import Boxplot, boxplot
from .colormesh import Colormesh, colormesh
from .contour import Contour, contour, contourf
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
from .plot import Plot, fill, fill_between, fill_betweenx, plot, stackplot
from .quiver import Quiver, quiver
from .radar import Radar, radar
from .scatter import Scatter
from .sparse import MatrixSparseAccessor, Sparse, sparse
from .stem import Stem
from .step import Step, stairs, step
from .streamplot import Streamplot, streamplot
from .tricontour import Tricontour, tricontour, tricontourf
from .triplot import Triplot, triplot
from .violinplot import Violinplot, violinplot

__all__ = [
    "Axis2D",
    "Bar",
    "Boxplot",
    "Colormesh",
    "Contour",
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
    "Polar2D",
    "Quiver",
    "Radar",
    "Scatter",
    "Scene",
    "Space3D",
    "Sparse",
    "Stem",
    "Step",
    "Streamplot",
    "Tricontour",
    "Triplot",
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
    "format_number_value",
    "geomap",
    "hexbin",
    "hist",
    "hist2d",
    "image",
    "matrix",
    "node_graph",
    "pie",
    "plot",
    "quiver",
    "radar",
    "sparse",
    "stackplot",
    "stairs",
    "step",
    "streamplot",
    "tricontour",
    "tricontourf",
    "triplot",
    "violinplot",
]
