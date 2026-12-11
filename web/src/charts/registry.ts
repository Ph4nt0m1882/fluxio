import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type CellSpec,
  type IconSpec,
} from "../protocol";
import type { CellLayerCacheEntry } from "../renderer";
import type { ResolvedCellStyle } from "../themes";
import { isAnyBarRaceAnimating, renderBarChart } from "./bar";
import { renderBar3DChart } from "./bar3d";
import { renderBoxplotChart } from "./boxplot";
import { renderBrokenBarhChart } from "./broken_barh";
import { renderCandlestickChart } from "./candlestick";
import { isAnyGaugeAnimating, renderGaugeChart } from "./gauge";
import { renderStateTimelineChart } from "./state_timeline";
import { renderStatusHistoryChart } from "./status_history";
import { renderTracesChart } from "./traces";
import { renderFlameGraphChart } from "./flame_graph";
import { isAnyModel3DAnimating, renderModel3DChart } from "./model";
import { renderPavageChart } from "./pavage";
import { renderTableChart } from "./table";
import { renderColormeshChart } from "./colormesh";
import { renderContourChart } from "./contour";
import { renderCorrelogramChart } from "./correlogram";
import { renderCrossSpectrumChart } from "./cross_spectrum";
import { renderEcdfChart } from "./ecdf";
import { renderErrorbarChart } from "./errorbar";
import { renderEventplotChart } from "./eventplot";
import { isAnyField2DCameraAnimating } from "./field2d";
import { renderGeomapChart } from "./geomap";
import { isAnyHexIconZoomAnimating, renderHexbinChart } from "./hexbin";
import { renderHistChart } from "./hist";
import { renderHist2DChart } from "./hist2d";
import { renderImageChart } from "./image";
import { renderMatrixChart } from "./matrix";
import { renderNumberChart } from "./number";
import { isAnyNodeGraphAnimating, renderNodeGraphChart } from "./node_graph";
import { isAnyPieAnimating, renderPieChart } from "./pie";
import { renderPlotChart } from "./plot";
import { renderPlot3DChart } from "./plot3d";
import { renderPolarChart } from "./polar";
import { renderPsdChart } from "./psd";
import { renderQuiverChart } from "./quiver";
import { renderQuiver3DChart } from "./quiver3d";
import { renderRadarChart } from "./radar";
import { renderScatterChart } from "./scatter";
import { renderScatter3DChart } from "./scatter3d";
import { renderSparseChart } from "./sparse";
import { renderSpecgramChart } from "./specgram";
import { renderSpectrumChart } from "./spectrum";
import { renderStemChart } from "./stem";
import { renderStepChart } from "./step";
import { renderStreamplotChart } from "./streamplot";
import { renderSurface3DChart } from "./surface3d";
import { renderTexChart } from "./tex";
import { renderTexCalculatorChart } from "./tex_calculator";
import { renderTricontourChart } from "./tricontour";
import { renderTriplotChart } from "./triplot";
import { renderViolinplotChart } from "./violinplot";
import { renderVoxelsChart } from "./voxels";

export interface ChartRenderContext<C extends CellSpec = CellSpec> {
  ctx: CanvasRenderingContext2D;
  cell: C;
  rect: GridRect;
  cs: ResolvedCellStyle;
  rawHover: number;
  playing: boolean;
  pointerWorld: { x: number; y: number } | null;
  dpr: number;
  cacheEntry: CellLayerCacheEntry | undefined;
  iconsMap: Record<string, IconSpec>;
}

export interface ChartRegistryEntry<C extends CellSpec = CellSpec> {
  render: (rc: ChartRenderContext<C>) => void;
  applyOfflineFrame?: (cell: C, elapsedSec: number, fps: number) => void;
  isAnimating?: () => boolean;
}

export type ChartRegistryMap = {
  [K in CellSpec["kind"]]: ChartRegistryEntry<Extract<CellSpec, { kind: K }>>;
};

export const CHART_REGISTRY: ChartRegistryMap = {
  number: {
    render({ ctx, cell, rect, cs, rawHover, playing, dpr, cacheEntry }) {
      if (cacheEntry && !cell.dynamic) {
        const pad = 2;
        const pw = Math.max(4, Math.ceil((rect.width + pad * 2) * dpr));
        const ph = Math.max(4, Math.ceil((rect.height + pad * 2) * dpr));
        const hStep = Math.round(rawHover * 40);
        const key = `num|${pw}x${ph}|${dpr}|${hStep}|${cell.formatted}|${cell.unit}`;
        if (cacheEntry.key !== key) {
          cacheEntry.canvas.width = pw;
          cacheEntry.canvas.height = ph;
          const cctx = cacheEntry.canvas.getContext("2d");
          if (cctx) {
            cctx.setTransform(dpr, 0, 0, dpr, 0, 0);
            renderNumberChart(
              cctx,
              cell,
              { id: rect.id, x: pad, y: pad, width: rect.width, height: rect.height },
              cs,
              rawHover,
              playing,
            );
            cacheEntry.key = key;
          }
        }
        ctx.drawImage(
          cacheEntry.canvas,
          rect.x - pad,
          rect.y - pad,
          pw / dpr,
          ph / dpr,
        );
      } else {
        renderNumberChart(ctx, cell, rect, cs, rawHover, playing);
      }
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const idx = Math.floor(elapsedSec * fps) % cell.frames.length;
      const val = cell.frames[idx]!;
      cell.value = val;
      cell.formatted = formatNumberValue(val, cell.precision, cell.prefix);
    },
  },
  plot: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderPlotChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      for (const s of cell.series) {
        if (s.frames && s.frames.length > 0) {
          const fr = s.frames[Math.floor(elapsedSec * fps) % s.frames.length]!;
          s.x = fr.x;
          s.y = fr.y;
        }
      }
      for (const b of cell.bands) {
        if (b.frames && b.frames.length > 0) {
          const fr = b.frames[Math.floor(elapsedSec * fps) % b.frames.length]!;
          b.c = fr.c;
          b.v1 = fr.v1;
          b.v2 = fr.v2;
          if (fr.where !== undefined) b.where = fr.where;
        }
      }
    },
  },
  scatter: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap }) {
      renderScatterChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      for (const s of cell.series) {
        if (s.frames && s.frames.length > 0) {
          const fr = s.frames[Math.floor(elapsedSec * fps) % s.frames.length]!;
          s.x = fr.x;
          s.y = fr.y;
          if (fr.sizes) s.sizes = fr.sizes;
          if (fr.colors) s.colors = fr.colors;
          if (fr.markers) s.markers = fr.markers;
        }
      }
    },
  },
  bar: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap }) {
      renderBarChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      for (const s of cell.series) {
        if (s.frames && s.frames.length > 0) {
          const fr = s.frames[Math.floor(elapsedSec * fps) % s.frames.length]!;
          if (fr.categories) cell.categories = fr.categories;
          s.values = fr.values;
          if (fr.bases) s.bases = fr.bases;
          if (fr.totals) s.totals = fr.totals;
          if (fr.colors) s.colors = fr.colors;
          if (fr.icons) s.icons = fr.icons;
          if (fr.slots) s.slots = fr.slots;
          if (fr.uids) s.uids = fr.uids;
        }
      }
    },
    isAnimating: isAnyBarRaceAnimating,
  },
  stem: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap }) {
      renderStemChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      for (const s of cell.series) {
        if (s.frames && s.frames.length > 0) {
          const fr = s.frames[Math.floor(elapsedSec * fps) % s.frames.length]!;
          if (fr.categories) cell.categories = fr.categories;
          s.x = fr.x;
          s.y = fr.y;
          if (fr.sizes) s.sizes = fr.sizes;
          if (fr.colors) s.colors = fr.colors;
          if (fr.markers) s.markers = fr.markers;
        }
      }
    },
  },
  step: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap }) {
      renderStepChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      for (const s of cell.series) {
        if (s.frames && s.frames.length > 0) {
          const fr = s.frames[Math.floor(elapsedSec * fps) % s.frames.length]!;
          s.x = fr.x;
          s.y = fr.y;
        }
      }
    },
  },
  hist2d: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderHist2DChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.x_edges = fr.x_edges;
      cell.y_edges = fr.y_edges;
      cell.grid_values = fr.grid_values;
      cell.total_samples = fr.total_samples;
    },
    isAnimating: isAnyField2DCameraAnimating,
  },
  hist: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderHistChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      for (const s of cell.series) {
        if (s.frames && s.frames.length > 0) {
          const fr = s.frames[Math.floor(elapsedSec * fps) % s.frames.length]!;
          s.edges = fr.edges;
          s.values = fr.values;
          if (fr.kde_x) s.kde_x = fr.kde_x;
          if (fr.kde_y) s.kde_y = fr.kde_y;
          if (fr.colors) s.colors = fr.colors;
          if (fr.slots) s.slots = fr.slots;
          if (fr.uids) s.uids = fr.uids;
        }
      }
    },
  },
  hexbin: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap }) {
      renderHexbinChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.hex_rx = fr.hex_rx;
      cell.hex_ry = fr.hex_ry;
      cell.hex_bins = fr.hex_bins;
      cell.total_samples = fr.total_samples;
    },
    isAnimating: () => isAnyField2DCameraAnimating() || isAnyHexIconZoomAnimating(),
  },
  boxplot: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap }) {
      renderBoxplotChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.categories = fr.categories;
      cell.boxes = fr.boxes;
    },
  },
  violinplot: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap }) {
      renderViolinplotChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.categories = fr.categories;
      cell.violins = fr.violins;
    },
  },
  errorbar: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap }) {
      renderErrorbarChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      for (const s of cell.series) {
        if (s.frames && s.frames.length > 0) {
          const fr = s.frames[Math.floor(elapsedSec * fps) % s.frames.length]!;
          if (fr.categories) cell.categories = fr.categories;
          s.x = fr.x;
          s.y = fr.y;
          if (fr.xerr_lo) s.xerr_lo = fr.xerr_lo;
          if (fr.xerr_hi) s.xerr_hi = fr.xerr_hi;
          if (fr.yerr_lo) s.yerr_lo = fr.yerr_lo;
          if (fr.yerr_hi) s.yerr_hi = fr.yerr_hi;
          if (fr.sizes) s.sizes = fr.sizes;
          if (fr.colors) s.colors = fr.colors;
          if (fr.markers) s.markers = fr.markers;
        }
      }
    },
  },
  eventplot: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap }) {
      renderEventplotChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.categories = fr.categories;
      cell.lanes = fr.lanes;
      cell.rate_x = fr.rate_x;
      cell.rate_y = fr.rate_y;
    },
  },
  ecdf: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap }) {
      renderEcdfChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      cell.series = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
    },
  },
  pie: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap }) {
      renderPieChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.total = fr.total;
      cell.slices = fr.slices;
    },
    isAnimating: isAnyPieAnimating,
  },
  geomap: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap }) {
      renderGeomapChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      for (const rt of cell.routes) {
        if (rt.frames && rt.frames.length > 0) {
          rt.progress = rt.frames[Math.floor(elapsedSec * fps) % rt.frames.length]!;
        }
      }
    },
  },
  image: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld }) {
      renderImageChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.data_url = fr.data_url;
      cell.img_width = fr.img_width;
      cell.img_height = fr.img_height;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
      cell.scalar_grid = fr.scalar_grid;
    },
    isAnimating: isAnyField2DCameraAnimating,
  },
  radar: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, iconsMap }) {
      renderRadarChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.axes = fr.axes;
      cell.series = fr.series;
      cell.ring_ticks = fr.ring_ticks;
    },
  },
  node_graph: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, iconsMap }) {
      renderNodeGraphChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec) {
      cell.packet_phase = ((elapsedSec * 0.55) % 1 + 1) % 1;
      if (cell.walk && cell.walk.steps.length > 0) {
        cell.walk_time = Math.max(0, elapsedSec);
      }
    },
    isAnimating: isAnyNodeGraphAnimating,
  },
  colormesh: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderColormeshChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.mesh_type = fr.mesh_type;
      cell.shading = fr.shading;
      cell.x_edges = fr.x_edges;
      cell.y_edges = fr.y_edges;
      cell.x_grid = fr.x_grid;
      cell.y_grid = fr.y_grid;
      cell.values = fr.values;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
    },
    isAnimating: isAnyField2DCameraAnimating,
  },
  matrix: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld }) {
      renderMatrixChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.nrows = fr.nrows;
      cell.ncols = fr.ncols;
      cell.is_complex = fr.is_complex;
      cell.real_values = fr.real_values;
      cell.imag_values = fr.imag_values;
      cell.cell_colors = fr.cell_colors;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
    },
  },
  sparse: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld }) {
      renderSparseChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.nrows = fr.nrows;
      cell.ncols = fr.ncols;
      cell.nnz = fr.nnz;
      cell.density = fr.density;
      cell.sparsity = fr.sparsity;
      cell.bandwidth = fr.bandwidth;
      cell.pattern = fr.pattern;
      cell.block_rows = fr.block_rows;
      cell.block_cols = fr.block_cols;
      cell.blocks = fr.blocks;
      cell.row_marginal = fr.row_marginal;
      cell.col_marginal = fr.col_marginal;
    },
  },
  contour: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderContourChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.nrows = fr.nrows;
      cell.ncols = fr.ncols;
      cell.x = fr.x;
      cell.y = fr.y;
      cell.values = fr.values;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
      cell.levels = fr.levels;
      cell.band_colors = fr.band_colors;
      cell.isolines = fr.isolines;
    },
  },
  quiver: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderQuiverChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.arrows = fr.arrows;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.cell_dx = fr.cell_dx;
      cell.cell_dy = fr.cell_dy;
      cell.max_mag = fr.max_mag;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
    },
  },
  streamplot: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderStreamplotChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.nrows = fr.nrows;
      cell.ncols = fr.ncols;
      cell.x = fr.x;
      cell.y = fr.y;
      cell.u = fr.u;
      cell.v = fr.v;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.max_speed = fr.max_speed;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
      cell.streamlines = fr.streamlines;
    },
  },
  triplot: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderTriplotChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.x = fr.x;
      cell.y = fr.y;
      cell.triangles = fr.triangles;
      cell.tri_values = fr.tri_values;
      cell.base_triangles = fr.base_triangles;
      cell.render_triangles = fr.render_triangles;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
    },
  },
  tricontour: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderTricontourChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.x = fr.x;
      cell.y = fr.y;
      cell.z = fr.z;
      cell.triangles = fr.triangles;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
      cell.levels = fr.levels;
      cell.band_colors = fr.band_colors;
      cell.isolines = fr.isolines;
    },
  },
  plot3d: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, iconsMap }) {
      renderPlot3DChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.series = fr.series;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.z_domain = fr.z_domain;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
    },
  },
  scatter3d: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, iconsMap }) {
      renderScatter3DChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.series = fr.series;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.z_domain = fr.z_domain;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
    },
  },
  surface: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld }) {
      renderSurface3DChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.mesh_mode = fr.mesh_mode;
      cell.x = fr.x;
      cell.y = fr.y;
      cell.z = fr.z;
      cell.faces = fr.faces;
      cell.wire_lines = fr.wire_lines;
      cell.floor_isolines = fr.floor_isolines;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.z_domain = fr.z_domain;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
    },
  },
  bar3d: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld }) {
      renderBar3DChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.bars = fr.bars;
      cell.xticklabels = fr.xticklabels;
      cell.yticklabels = fr.yticklabels;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.z_domain = fr.z_domain;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
    },
  },
  quiver3d: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld }) {
      renderQuiver3DChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.arrows = fr.arrows;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.z_domain = fr.z_domain;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
    },
  },
  voxels: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld }) {
      renderVoxelsChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.shape = fr.shape;
      cell.active_count = fr.active_count;
      cell.voxels = fr.voxels;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.z_domain = fr.z_domain;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
    },
  },
  specgram: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld }) {
      renderSpecgramChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.nrows = fr.nrows;
      cell.ncols = fr.ncols;
      cell.x = fr.x;
      cell.y = fr.y;
      cell.values = fr.values;
      cell.x_domain = fr.x_domain;
      cell.y_domain = fr.y_domain;
      cell.vmin = fr.vmin;
      cell.vmax = fr.vmax;
    },
  },
  psd: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderPsdChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.series = fr.series;
    },
  },
  spectrum: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderSpectrumChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.series = fr.series;
    },
  },
  cross_spectrum: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderCrossSpectrumChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.series = fr.series;
    },
  },
  correlogram: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry }) {
      renderCorrelogramChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, cacheEntry);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.lags = fr.lags;
      cell.x = fr.x;
      cell.values = fr.values;
      cell.conf_bound = fr.conf_bound;
      cell.peak_lag = fr.peak_lag;
      cell.peak_x = fr.peak_x;
      cell.peak_val = fr.peak_val;
    },
  },
  polar: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld }) {
      renderPolarChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.layers = fr.layers;
    },
  },
  tex: {
    render({ ctx, cell, rect, cs, rawHover, pointerWorld }) {
      renderTexChart(ctx, cell, rect, cs, rawHover, pointerWorld);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.lines = fr.lines;
    },
  },
  tex_calculator: {
    render({ ctx, cell, rect, cs, rawHover, pointerWorld }) {
      renderTexCalculatorChart(ctx, cell, rect, cs, rawHover, pointerWorld);
    },
  },
  broken_barh: {
    render({ ctx, cell, rect, cs, rawHover, pointerWorld, dpr, iconsMap }) {
      renderBrokenBarhChart(ctx, cell, rect, cs, rawHover, pointerWorld, dpr, iconsMap);
    },
  },
  table: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, iconsMap }) {
      renderTableChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, iconsMap);
    },
  },
  gauge: {
    render({ ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, iconsMap }) {
      renderGaugeChart(ctx, cell, rect, cs, rawHover, playing, pointerWorld, dpr, iconsMap);
    },
    applyOfflineFrame(cell, elapsedSec, fps) {
      if (!cell.frames || cell.frames.length === 0) return;
      const fr = cell.frames[Math.floor(elapsedSec * fps) % cell.frames.length]!;
      cell.items = fr.items;
    },
    isAnimating: isAnyGaugeAnimating,
  },
  state_timeline: {
    render({ ctx, cell, rect, cs, rawHover, pointerWorld, dpr, iconsMap }) {
      renderStateTimelineChart(ctx, cell, rect, cs, rawHover, pointerWorld, dpr, iconsMap);
    },
  },
  status_history: {
    render({ ctx, cell, rect, cs, rawHover, pointerWorld, dpr, iconsMap }) {
      renderStatusHistoryChart(ctx, cell, rect, cs, rawHover, pointerWorld, dpr, iconsMap);
    },
  },
  candlestick: {
    render({ ctx, cell, rect, cs, rawHover, pointerWorld }) {
      renderCandlestickChart(ctx, cell, rect, cs, rawHover, pointerWorld);
    },
  },
  traces: {
    render({ ctx, cell, rect, cs, rawHover, pointerWorld, dpr, iconsMap }) {
      renderTracesChart(ctx, cell, rect, cs, rawHover, pointerWorld, dpr, iconsMap);
    },
  },
  flame_graph: {
    render({ ctx, cell, rect, cs, rawHover, pointerWorld }) {
      renderFlameGraphChart(ctx, cell, rect, cs, rawHover, pointerWorld);
    },
  },
  model: {
    render({ ctx, cell, rect, cs, rawHover, playing }) {
      renderModel3DChart(ctx, cell, rect, cs, rawHover, playing);
    },
    applyOfflineFrame(cell, elapsedSec) {
      if (cell.exposition === "rotate") {
        cell.rotate_angle = elapsedSec * cell.rotate_speed;
      }
    },
    isAnimating: isAnyModel3DAnimating,
  },
  pavage: {
    render({ ctx, cell, rect, cs, rawHover, pointerWorld }) {
      renderPavageChart(ctx, cell, rect, cs, rawHover, pointerWorld);
    },
  },
};

export function applyCellOfflineFrame(
  cell: CellSpec,
  elapsedSec: number,
  fps: number,
): void {
  const entry = CHART_REGISTRY[cell.kind] as ChartRegistryEntry<CellSpec>;
  entry.applyOfflineFrame?.(cell, elapsedSec, fps);
}

export function isAnyChartAnimating(): boolean {
  for (const entry of Object.values(CHART_REGISTRY)) {
    if (entry.isAnimating?.()) return true;
  }
  return false;
}
