import {
  resolveTheme,
  type CellStyleOverride,
  type ThemeSpec,
} from "./themes";

export interface ToolbarSpec {
  enabled: boolean;
  zoom: boolean;
  capture: boolean;
  playback: boolean;
  fullscreen: boolean;
}

export interface BaseCellFields {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  label: string;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  link?: string | null;
  link_label?: string;
  dynamic: boolean;
}

export interface AxisScaleSpec {
  type: "linear" | "log" | "symlog" | "sqrt" | "sequence" | "lut";
  base?: number;
  linthresh?: number;
  ticks?: number[];
  domain?: number[];
  mapped?: number[];
}

export interface Axis2DBaseFields extends BaseCellFields {
  xlabel: string;
  ylabel: string;
  xscale: string;
  yscale: string;
  xscale_spec?: AxisScaleSpec;
  yscale_spec?: AxisScaleSpec;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  legend: LegendPosition;
  thresholds: ThresholdSpec[];
}

export interface Field2DBaseFields extends BaseCellFields {
  cmap: string;
  colorbar: boolean;
  colorbar_label: string;
  vmin: number | null;
  vmax: number | null;
  allow_3d: boolean;
  view: Field2DViewMode;
  geometry: "planar" | "spherical";
  elev: number;
  azim: number;
  zscale: number;
  xlabel: string;
  ylabel: string;
  zlabel: string;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
}

export interface Space3DBaseFields extends BaseCellFields {
  allow_3d: true;
  view: "3d";
  elev: number;
  azim: number;
  projection: "persp" | "ortho";
  cmap: string;
  colorbar: boolean;
  colorbar_label: string;
  vmin: number | null;
  vmax: number | null;
  xlabel: string;
  ylabel: string;
  zlabel: string;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  zlim: [number, number] | null;
  grid: boolean;
  icons?: Record<string, IconSpec>;
}

export interface NumberCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "number";
  label: string;
  value: number;
  formatted: string;
  unit: string;
  precision: number | null;
  prefix: string;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  frames: number[] | null;
}

export interface PlotSeriesFrame {
  x: number[];
  y: number[];
}

export interface PlotSeriesSpec {
  label: string;
  x: number[];
  y: number[];
  color: string | null;
  linewidth: number;
  linestyle: "solid" | "dashed" | "dotted";
  marker: "circle" | "dot" | null;
  fill_alpha: number;
  frames: PlotSeriesFrame[] | null;
  source_tex_id?: string | null;
  source_fn_name?: string | null;
  tex_expr?: string | null;
  tex_var?: string | null;
  source_table_id?: string | null;
  source_x_col?: string | null;
  source_y_col?: string | null;
  table_fit?: string | null;
  show_equation?: boolean;
  table_equation?: string | null;
}

export type LegendPosition = "top" | "bottom" | "none";

export function normalizeLegendPosition(raw: unknown): LegendPosition {
  if (raw === false) return "none";
  if (raw === true || raw === undefined || raw === null) return "top";
  if (typeof raw === "string") {
    const low = raw.trim().toLowerCase();
    if (low === "bottom") return "bottom";
    if (low === "none" || low === "false") return "none";
  }
  return "top";
}

export type ThresholdAnalyticCoord = number | "-inf" | "+inf";

export type ThresholdAnalyticSpec =
  | { kind: "line"; x1: number; y1: number; dx: number; dy: number }
  | {
      kind: "segments";
      segments: Array<
        [
          ThresholdAnalyticCoord,
          ThresholdAnalyticCoord,
          ThresholdAnalyticCoord,
          ThresholdAnalyticCoord,
        ]
      >;
    }
  | {
      kind: "axis";
      y_mode: "line" | "gt" | "lt" | "band" | null;
      y0: number | null;
      y1: number | null;
      x_mode: "line" | "gt" | "lt" | "band" | null;
      x0: number | null;
      x1: number | null;
      fill: boolean;
    };

export interface ThresholdSpec {
  label: string;
  in_legend: boolean;
  color: string;
  linestyle: "solid" | "dashed" | "dotted" | "none";
  linewidth: number;
  alpha: number;
  fill_alpha: number;
  fill_polygons: Array<Array<[number, number]>>;
  contour_lines: Array<Array<[number, number]>>;
  label_anchor: [number, number] | null;
  icon_id: string | null;
  icon_spec: IconSpec | null;
  icon_size: number;
  icon_anchors: Array<[number, number]>;
  vertex_marker: string | null;
  vertex_points: Array<[number, number]>;
  bound_hints: Array<[number | null, number | null]>;
  analytic?: ThresholdAnalyticSpec | null;
  show_label?: boolean;
}

export type PlotStackMode = "normal" | "percent" | "sym" | null;

export function normalizePlotStack(raw: unknown): PlotStackMode {
  if (raw === null || raw === undefined || raw === false) return null;
  if (raw === true) return "normal";
  const s = String(raw).trim().toLowerCase();
  if (s === "" || s === "off" || s === "none" || s === "false") return null;
  if (s === "normal" || s === "zero" || s === "stack" || s === "stacked" || s === "true") {
    return "normal";
  }
  if (s === "percent" || s === "100%" || s === "100") return "percent";
  if (s === "sym" || s === "stream" || s === "wiggle" || s === "symmetric") return "sym";
  return null;
}

export interface PlotBandFrame {
  c: number[];
  v1: number[];
  v2: number[];
  where?: boolean[] | null;
}

export interface PlotBandSpec {
  axis: "x" | "y";
  label: string;
  c: number[];
  v1: number[];
  v2: number[];
  where: boolean[] | null;
  interpolate: boolean;
  color: string | null;
  alpha: number;
  linewidth: number;
  linestyle: "solid" | "dashed" | "dotted";
  frames: PlotBandFrame[] | null;
}

export interface PlotCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "plot";
  stack: PlotStackMode;
  unit: string;
  precision: number | null;
  label: string;
  xlabel: string;
  ylabel: string;
  xscale: string;
  yscale: string;
  xscale_spec?: AxisScaleSpec;
  yscale_spec?: AxisScaleSpec;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  legend: LegendPosition;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  thresholds: ThresholdSpec[];
  bands: PlotBandSpec[];
  series: PlotSeriesSpec[];
}

export type IconAnchor = "center" | "bottom" | "top";

export interface IconSpec {
  id: string;
  kind: "svg" | "raster";
  svg: string | null;
  data_uri: string;
  view_box: [number, number, number, number];
  force_color: boolean | string;
  scale: number;
  rotate: number;
  opacity: number;
  anchor: IconAnchor;
  badge: string | null;
  symbol: string;
}

export type ScatterMarkerShape =
  | "circle"
  | "square"
  | "diamond"
  | "triangle"
  | "plus"
  | "cross";

export type ScatterMarkerId = ScatterMarkerShape | string;

export function normalizeScatterMarker(raw: unknown): ScatterMarkerId {
  const trimmed = typeof raw === "string" ? raw.trim() : "circle";
  if (trimmed.startsWith("icon_")) return trimmed;
  const s = trimmed.toLowerCase();
  if (s === "square" || s === "s") return "square";
  if (s === "diamond" || s === "d") return "diamond";
  if (s === "triangle" || s === "^") return "triangle";
  if (s === "plus" || s === "+") return "plus";
  if (s === "cross" || s === "x") return "cross";
  return "circle";
}

export interface ScatterSeriesFrame {
  x: number[];
  y: number[];
  sizes?: number[];
  colors?: Array<string | null>;
  markers?: ScatterMarkerId[];
}

export interface ScatterSeriesSpec {
  label: string;
  x: number[];
  y: number[];
  sizes: number[];
  colors: Array<string | null>;
  markers: ScatterMarkerId[];
  color: string | null;
  marker: ScatterMarkerId;
  alpha: number;
  frames: ScatterSeriesFrame[] | null;
  source_table_id?: string | null;
  source_x_col?: string | null;
  source_y_col?: string | null;
}

export interface ScatterCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "scatter";
  label: string;
  xlabel: string;
  ylabel: string;
  xscale: string;
  yscale: string;
  xscale_spec?: AxisScaleSpec;
  yscale_spec?: AxisScaleSpec;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  legend: LegendPosition;
  merge_overlaps: boolean;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  thresholds: ThresholdSpec[];
  series: ScatterSeriesSpec[];
}

export type BarOrientation = "v" | "h";
export type BarMode = "grouped" | "stacked" | "percent" | "waterfall";
export type BarSortOrder = "desc" | "asc" | null;

export interface BarSeriesFrame {
  categories?: string[];
  values: number[];
  bases?: number[];
  totals?: boolean[];
  colors?: Array<string | null>;
  icons?: Array<string | null>;
  slots?: number[];
  uids?: string[];
}

export interface BarSeriesSpec {
  label: string;
  values: number[];
  bases: number[];
  totals: boolean[];
  colors: Array<string | null>;
  icons: Array<string | null>;
  links?: Array<string | null>;
  slots?: number[];
  uids?: string[];
  color: string | null;
  icon: string | null;
  alpha: number;
  frames: BarSeriesFrame[] | null;
}

export interface BarCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "bar";
  orientation: BarOrientation;
  mode: BarMode;
  sort: BarSortOrder;
  track: boolean | number | null;
  gradient: boolean;
  categories: string[];
  bar_width: number;
  bar_radius: number;
  show_values: boolean;
  unit: string;
  precision: number | null;
  label: string;
  xlabel: string;
  ylabel: string;
  xscale: string;
  yscale: string;
  xscale_spec?: AxisScaleSpec;
  yscale_spec?: AxisScaleSpec;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  legend: LegendPosition;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  thresholds: ThresholdSpec[];
  series: BarSeriesSpec[];
  source_table_id?: string | null;
  source_x_col?: string | null;
  source_y_col?: string | null;
}

export interface StemSeriesFrame {
  categories?: string[] | null;
  x: number[];
  y: number[];
  sizes?: number[];
  colors?: Array<string | null>;
  markers?: ScatterMarkerId[];
}

export interface StemSeriesSpec {
  label: string;
  x: number[];
  y: number[];
  sizes: number[];
  colors: Array<string | null>;
  markers: ScatterMarkerId[];
  color: string | null;
  marker: ScatterMarkerId;
  linestyle: "solid" | "dashed" | "dotted";
  linewidth: number;
  alpha: number;
  frames: StemSeriesFrame[] | null;
}

export interface StemCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "stem";
  orientation: BarOrientation;
  baseline: number;
  sort: BarSortOrder;
  categories: string[] | null;
  show_values: boolean;
  unit: string;
  precision: number | null;
  label: string;
  xlabel: string;
  ylabel: string;
  xscale: string;
  yscale: string;
  xscale_spec?: AxisScaleSpec;
  yscale_spec?: AxisScaleSpec;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  legend: LegendPosition;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  thresholds: ThresholdSpec[];
  series: StemSeriesSpec[];
}

export type StepMode = "step" | "stairs";
export type StepWhere = "post" | "pre" | "mid";
export type StepRiserStyle = "solid" | "dashed" | "dotted" | "none" | null;

export interface StepSeriesFrame {
  x: number[];
  y: number[];
}

export interface StepSeriesSpec {
  mode: StepMode;
  where: StepWhere;
  label: string;
  x: number[];
  y: number[];
  color: string | null;
  linestyle: "solid" | "dashed" | "dotted";
  riser_style: StepRiserStyle;
  linewidth: number;
  marker: ScatterMarkerId | "dot" | null;
  marker_size: number;
  fill: boolean;
  fill_alpha: number;
  baseline: number | null;
  alpha: number;
  frames: StepSeriesFrame[] | null;
}

export interface StepCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "step";
  orientation: BarOrientation;
  unit: string;
  precision: number | null;
  label: string;
  xlabel: string;
  ylabel: string;
  xscale: string;
  yscale: string;
  xscale_spec?: AxisScaleSpec;
  yscale_spec?: AxisScaleSpec;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  legend: LegendPosition;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  thresholds: ThresholdSpec[];
  series: StepSeriesSpec[];
}

export type Field2DViewMode = "2d" | "3d";
export type Hist2DStat = "count" | "density" | "probability" | "percent";

export interface Hist2DFrame {
  x_edges: number[];
  y_edges: number[];
  grid_values: number[][];
  total_samples: number;
}

export interface Hist2DCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "hist2d";
  label: string;
  description: string;
  dynamic: boolean;
  color: string | null;
  style: CellStyleOverride | null;
  cmap: string;
  colorbar: boolean;
  colorbar_label: string;
  vmin: number | null;
  vmax: number | null;
  cmin: number | null;
  cmax: number | null;
  show_empty: boolean;
  gap: number;
  stat: Hist2DStat;
  unit: string;
  precision: number | null;
  alpha: number;
  allow_3d: boolean;
  view: Field2DViewMode;
  geometry: "planar" | "spherical";
  elev: number;
  azim: number;
  zscale: number;
  xlabel: string;
  ylabel: string;
  zlabel: string;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  x_edges: number[];
  y_edges: number[];
  grid_values: number[][];
  total_samples: number;
  frames: Hist2DFrame[] | null;
}

export type HistType = "bar" | "stepfilled" | "step" | "stack" | "dodge";

export interface HistSeriesFrame {
  edges: number[];
  values: number[];
  kde_x?: number[];
  kde_y?: number[];
  colors?: Array<string | null>;
  slots?: number[];
  uids?: string[];
}

export interface HistSeriesSpec {
  label: string;
  edges: number[];
  values: number[];
  kde_x: number[];
  kde_y: number[];
  colors?: Array<string | null>;
  slots?: number[];
  uids?: string[];
  color: string | null;
  alpha: number;
  frames: HistSeriesFrame[] | null;
}

export interface HistCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "hist";
  histtype: HistType;
  orientation: BarOrientation;
  stat: Hist2DStat;
  cumulative: boolean | number;
  kde: boolean;
  gap: number;
  bar_radius: number;
  linewidth: number;
  unit: string;
  precision: number | null;
  label: string;
  xlabel: string;
  ylabel: string;
  xscale: string;
  yscale: string;
  xscale_spec?: AxisScaleSpec;
  yscale_spec?: AxisScaleSpec;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  legend: LegendPosition;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  thresholds: ThresholdSpec[];
  series: HistSeriesSpec[];
}

export interface HexBinItem {
  key: string;
  cx: number;
  cy: number;
  val: number;
  count: number;
  verts: Array<[number, number]>;
  icon_id: string | null;
  icon_label?: string;
}

export interface HexbinFrame {
  x_domain: [number, number];
  y_domain: [number, number];
  hex_rx: number;
  hex_ry: number;
  total_samples: number;
  hex_bins: HexBinItem[];
}

export interface HexbinCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "hexbin";
  label: string;
  description: string;
  dynamic: boolean;
  color: string | null;
  style: CellStyleOverride | null;
  cmap: string;
  colorbar: boolean;
  colorbar_label: string;
  vmin: number | null;
  vmax: number | null;
  mincnt: number;
  show_empty: boolean;
  gap: number;
  stat: Hist2DStat;
  has_c: boolean;
  reduce: string;
  icon_size: number | null;
  hover_zoom: number;
  unit: string;
  precision: number | null;
  alpha: number;
  allow_3d: boolean;
  view: Field2DViewMode;
  geometry: "planar" | "spherical";
  elev: number;
  azim: number;
  zscale: number;
  xlabel: string;
  ylabel: string;
  zlabel: string;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  icons?: Record<string, IconSpec>;
  x_domain: [number, number];
  y_domain: [number, number];
  hex_rx: number;
  hex_ry: number;
  total_samples: number;
  hex_bins: HexBinItem[];
  frames: HexbinFrame[] | null;
}

export interface BoxplotItem {
  uid: string;
  label: string;
  slot: number;
  n: number;
  q1: number;
  med: number;
  q3: number;
  mean: number;
  whislo: number;
  whishi: number;
  cilo: number;
  cihi: number;
  fliers: number[];
  flier_count: number;
  jitter_pts: Array<[number, number]>;
  color: string | null;
  icon_id: string | null;
}

export interface BoxplotFrame {
  categories: string[];
  boxes: BoxplotItem[];
}

export interface BoxplotCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "boxplot";
  orientation: BarOrientation;
  notch: boolean;
  showmeans: boolean;
  showfliers: boolean;
  points: boolean;
  varwidth: boolean;
  gradient: boolean;
  sort: BarSortOrder;
  box_width: number;
  box_radius: number;
  linewidth: number;
  alpha: number;
  unit: string;
  precision: number | null;
  label: string;
  xlabel: string;
  ylabel: string;
  xscale: string;
  yscale: string;
  xscale_spec?: AxisScaleSpec;
  yscale_spec?: AxisScaleSpec;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  legend: LegendPosition;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  thresholds: ThresholdSpec[];
  categories: string[];
  boxes: BoxplotItem[];
  frames: BoxplotFrame[] | null;
}

export type ViolinInnerMode = "box" | "quartiles" | "stick" | "points" | "none";
export type ViolinSide = "both" | "left" | "right";
export type ViolinScaleMode = "width" | "area" | "count";

export interface ViolinItem {
  uid: string;
  label: string;
  slot: number;
  side: ViolinSide;
  n: number;
  grid_v: number[];
  dens: number[];
  q1: number;
  med: number;
  q3: number;
  mean: number;
  whislo: number;
  whishi: number;
  vmin: number;
  vmax: number;
  jitter_pts: Array<[number, number]>;
  color: string | null;
  icon_id: string | null;
}

export interface ViolinplotFrame {
  categories: string[];
  violins: ViolinItem[];
}

export interface ViolinplotCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "violinplot";
  orientation: BarOrientation;
  inner: ViolinInnerMode;
  points: boolean;
  split: boolean;
  scale: ViolinScaleMode;
  gradient: boolean;
  showmeans: boolean;
  sort: BarSortOrder;
  violin_width: number;
  linewidth: number;
  alpha: number;
  unit: string;
  precision: number | null;
  label: string;
  xlabel: string;
  ylabel: string;
  xscale: string;
  yscale: string;
  xscale_spec?: AxisScaleSpec;
  yscale_spec?: AxisScaleSpec;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  legend: LegendPosition;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  thresholds: ThresholdSpec[];
  categories: string[];
  violins: ViolinItem[];
  frames: ViolinplotFrame[] | null;
}

export interface ErrorbarSeriesFrame {
  categories?: string[] | null;
  x: number[];
  y: number[];
  xerr_lo?: number[];
  xerr_hi?: number[];
  yerr_lo?: number[];
  yerr_hi?: number[];
  sizes?: number[];
  colors?: Array<string | null>;
  markers?: ScatterMarkerId[];
}

export interface ErrorbarSeriesSpec {
  label: string;
  x: number[];
  y: number[];
  xerr_lo: number[];
  xerr_hi: number[];
  yerr_lo: number[];
  yerr_hi: number[];
  sizes: number[];
  colors: Array<string | null>;
  markers: ScatterMarkerId[];
  color: string | null;
  marker: ScatterMarkerId | "none";
  linestyle: "solid" | "dashed" | "dotted" | "none";
  linewidth: number;
  elinewidth: number;
  capsize: number;
  band: boolean;
  alpha: number;
  frames: ErrorbarSeriesFrame[] | null;
}

export interface ErrorbarCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "errorbar";
  categories: string[] | null;
  unit: string;
  precision: number | null;
  label: string;
  xlabel: string;
  ylabel: string;
  xscale: string;
  yscale: string;
  xscale_spec?: AxisScaleSpec;
  yscale_spec?: AxisScaleSpec;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  legend: LegendPosition;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  thresholds: ThresholdSpec[];
  series: ErrorbarSeriesSpec[];
}

export interface EventLaneItem {
  uid: string;
  label: string;
  slot: number;
  positions: number[];
  event_colors: Array<string | null> | null;
  linelength: number;
  color: string | null;
  icon_id: string | null;
}

export interface EventplotFrame {
  categories: string[];
  lanes: EventLaneItem[];
  rate_x: number[];
  rate_y: number[];
}

export interface EventplotCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "eventplot";
  orientation: BarOrientation;
  track: boolean;
  rate: boolean;
  sort: BarSortOrder;
  linewidth: number;
  alpha: number;
  unit: string;
  precision: number | null;
  label: string;
  xlabel: string;
  ylabel: string;
  xscale: string;
  yscale: string;
  xscale_spec?: AxisScaleSpec;
  yscale_spec?: AxisScaleSpec;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  legend: LegendPosition;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  thresholds: ThresholdSpec[];
  categories: string[];
  lanes: EventLaneItem[];
  rate_x: number[];
  rate_y: number[];
  frames: EventplotFrame[] | null;
}

export type EcdfMode = "step" | "segments";
export type EcdfStat = "proportion" | "percent" | "count";

export interface EcdfSeriesSpec {
  label: string;
  n: number;
  x: number[];
  y: number[];
  counts: number[];
  base_val: number;
  base_ci_lo: number | null;
  base_ci_hi: number | null;
  ci_lo: number[] | null;
  ci_hi: number[] | null;
  med_x: number;
  color: string | null;
  linestyle: "solid" | "dashed" | "dotted";
  icon_id: string | null;
}

export interface EcdfCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "ecdf";
  mode: EcdfMode;
  complementary: boolean;
  stat: EcdfStat;
  ci: number | null;
  fill: boolean;
  fill_alpha: number;
  open_rings: boolean;
  orientation: BarOrientation;
  linewidth: number;
  marker_size: number;
  alpha: number;
  unit: string;
  precision: number | null;
  label: string;
  xlabel: string;
  ylabel: string;
  xscale: string;
  yscale: string;
  xscale_spec?: AxisScaleSpec;
  yscale_spec?: AxisScaleSpec;
  xlim: [number, number] | null;
  ylim: [number, number] | null;
  xmin: number | null;
  xmax: number | null;
  xstep: number | null;
  ymin: number | null;
  ymax: number | null;
  ystep: number | null;
  grid: boolean;
  legend: LegendPosition;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  thresholds: ThresholdSpec[];
  series: EcdfSeriesSpec[];
  frames: EcdfSeriesSpec[][] | null;
}

export type PieLabelMode =
  | "percent"
  | "value"
  | "label"
  | "label_percent"
  | "none";

export type PieLegendPosition = "right" | "bottom" | "top" | "none";

export interface PieSliceItem {
  uid: string;
  label: string;
  slot: number;
  value: number;
  share: number;
  start_deg: number;
  end_deg: number;
  explode: number;
  color: string | null;
  icon_id: string | null;
}

export interface PieFrame {
  total: number;
  slices: PieSliceItem[];
}

export interface PieCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "pie";
  inner_radius: number;
  start_angle: number;
  clockwise: boolean;
  pad_angle: number;
  corner_radius: number;
  gradient: boolean;
  linewidth: number;
  show_labels: PieLabelMode;
  callout: boolean;
  center_label: string | null;
  center_value: string | boolean | null;
  legend: PieLegendPosition;
  sort: BarSortOrder;
  transition_duration: number;
  alpha: number;
  unit: string;
  precision: number | null;
  label: string;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  total: number;
  slices: PieSliceItem[];
  frames: PieFrame[] | null;
}

export type GeomapScope = "global" | "local";
export type GeomapStyle = "lowpoly" | "realistic" | "streets" | "buildings";
export type GeomapBubbleMode = "hover" | "click" | "always" | "none";

export type GeomapFacetItem = [
  [number, number],
  [number, number],
  [number, number],
  number,
];

export interface GeomapCountryItem {
  iso2: string;
  iso3: string;
  name: string;
  centroid: [number, number];
  value: number | null;
  fill: string | null;
  rings: Array<Array<[number, number]>>;
  facets?: GeomapFacetItem[][];
}

export interface GeomapRoadItem {
  name: string;
  tier: string;
  coords: Array<[number, number]>;
}

export interface GeomapBuildingItem {
  name: string;
  height: number;
  coords: Array<[number, number]>;
}

export interface GeomapPinItem {
  uid: string;
  lat: number;
  lon: number;
  label: string;
  description: string;
  category: string;
  address: string;
  rating: number | null;
  review_count: number | null;
  hours: string;
  website: string;
  phone: string;
  color: string | null;
  size: number;
  icon_id: string | null;
  radius_m: number | null;
  bubble: GeomapBubbleMode;
}

export interface GeomapRouteItem {
  uid: string;
  label: string;
  mode: string;
  distance_km: number;
  duration_min: number;
  color: string;
  linewidth: number;
  animate: boolean;
  progress: number;
  coords: Array<[number, number]>;
  frames: number[] | null;
}

export interface GeomapArcItem {
  uid: string;
  src: [number, number];
  dst: [number, number];
  label: string;
  distance_km: number;
  color: string;
  linewidth: number;
  curvature: number;
  dashed: boolean;
}

export interface GeomapCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "geomap";
  scope: GeomapScope;
  map_style: GeomapStyle;
  region: string;
  bbox: [number, number, number, number];
  value_mode: "none" | "heatmap" | "categorical";
  cmap: string;
  colorbar: boolean;
  colorbar_label: string;
  vmin: number;
  vmax: number;
  unit: string;
  precision: number | null;
  scale_bar: boolean;
  graticule: boolean;
  label: string;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  countries: GeomapCountryItem[];
  roads: GeomapRoadItem[];
  buildings: GeomapBuildingItem[];
  parks: Array<Array<[number, number]>>;
  water: Array<Array<[number, number]>>;
  pins: GeomapPinItem[];
  routes: GeomapRouteItem[];
  arcs: GeomapArcItem[];
}

export type ImageLoupeMode = "fixed" | "dynamic" | "follow";
export type ImageLoupeInset =
  | "top-right"
  | "top-left"
  | "bottom-right"
  | "bottom-left"
  | [number, number]
  | null;

export interface ImageLoupeSpec {
  uid: string;
  mode: ImageLoupeMode;
  x: number;
  y: number;
  size: number;
  zoom: number;
  lens_size: number;
  inset: ImageLoupeInset;
  color: string | null;
  pixel_grid: boolean;
}

export interface ImageFrameSpec {
  data_url: string;
  img_width: number;
  img_height: number;
  vmin: number;
  vmax: number;
  scalar_grid: number[][] | null;
}

export interface ImageCellSpec extends Field2DBaseFields {
  kind: "image";
  source_kind: "rgba" | "scalar";
  data_url: string;
  img_width: number;
  img_height: number;
  interpolation: "nearest" | "bilinear";
  aspect: "equal" | "auto";
  axes: boolean;
  scalar_grid: number[][] | null;
  loupes: ImageLoupeSpec[];
  compare_data_url: string | null;
  compare_pos: number;
  compare_labels: [string, string];
  caption: string;
  frames: ImageFrameSpec[] | null;
}

export type RadarGridShape = "polygon" | "circle";
export type RadarCurveMode = "linear" | "smooth";
export type RadarLegendPosition = "top" | "bottom" | "right" | "none";

export interface RadarAxisSpec {
  uid: string;
  label: string;
  slot: number;
  rmin: number;
  rmax: number;
  unit: string;
  icon_id: string | null;
}

export interface RadarSeriesSpec {
  uid: string;
  label: string;
  values: number[];
  norms: number[];
  color: string;
  fill: boolean;
  fill_alpha: number;
  linewidth: number;
  linestyle: "solid" | "dashed" | "dotted";
  marker: string;
  marker_size: number;
  alpha: number;
}

export interface RadarThresholdSpec {
  uid: string;
  label: string;
  values: number[];
  norms: number[];
  color: string;
  linestyle: "solid" | "dashed" | "dotted";
  linewidth: number;
  fill: boolean;
  fill_alpha: number;
  alpha: number;
  icon_id?: string | null;
  icon_spec?: IconSpec | null;
}

export interface RadarFrameSpec {
  axes: RadarAxisSpec[];
  series: RadarSeriesSpec[];
  ring_ticks: number[];
}

export interface RadarCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "radar";
  start_angle: number;
  clockwise: boolean;
  grid_shape: RadarGridShape;
  curve: RadarCurveMode;
  levels: number;
  show_values: boolean;
  show_ticks: boolean;
  legend: RadarLegendPosition;
  unit: string;
  precision: number | null;
  rmin: number;
  rmax: number;
  ring_ticks: number[];
  heterogeneous_ranges: boolean;
  label: string;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  axes: RadarAxisSpec[];
  series: RadarSeriesSpec[];
  thresholds: RadarThresholdSpec[];
  frames: RadarFrameSpec[] | null;
}

export type NodeGraphLayout = "layered" | "force" | "circular" | "manual";
export type NodeGraphDirection = "LR" | "RL" | "TB" | "BT";
export type NodeGraphShape = "card" | "circle";

export interface NodeGraphNodeSpec {
  id: string;
  label: string;
  subtitle: string;
  x: number;
  y: number;
  shape: NodeGraphShape;
  status: string | null;
  status_color: string | null;
  zone: string | null;
  color: string;
  icon_id: string | null;
  link?: string | null;
  details: Record<string, string>;
}

export interface NodeGraphEdgeSpec {
  uid: string;
  source: string;
  target: string;
  label: string;
  color: string;
  linestyle: "solid" | "dashed" | "dotted";
  linewidth: number;
  directed: boolean;
  bidirectional: boolean;
  animate: boolean;
  curvature: number;
}

export interface NodeGraphZoneSpec {
  id: string;
  label: string;
  color: string;
  node_ids: string[];
}

export interface GraphWalkStepSpec {
  active_node: string | null;
  from_node: string | null;
  to_node: string | null;
  visited: string[];
  frontier: string[];
  distances: Record<string, number>;
  path: string[];
  caption: string;
}

export interface GraphWalkSpec {
  algorithm: string;
  steps: GraphWalkStepSpec[];
  path: string[];
  speed: number;
}

export interface NodeGraphCellSpec {
  id: string;
  row: number;
  col: number;
  row_span: number;
  col_span: number;
  kind: "node_graph";
  layout: NodeGraphLayout;
  direction: NodeGraphDirection;
  node_shape: NodeGraphShape;
  directed: boolean;
  draggable: boolean;
  label: string;
  color: string | null;
  style: CellStyleOverride | null;
  description: string;
  dynamic: boolean;
  icons?: Record<string, IconSpec>;
  nodes: NodeGraphNodeSpec[];
  edges: NodeGraphEdgeSpec[];
  zones: NodeGraphZoneSpec[];
  packet_phase: number;
  walk?: GraphWalkSpec | null;
  walk_time?: number;
}

export interface ColormeshFrame {
  mesh_type: "rectilinear" | "curvilinear";
  shading: "flat" | "gouraud";
  x_edges: number[] | null;
  y_edges: number[] | null;
  x_grid: number[][] | null;
  y_grid: number[][] | null;
  values: Array<Array<number | null>>;
  x_domain: [number, number];
  y_domain: [number, number];
  vmin: number;
  vmax: number;
}

export interface ColormeshCellSpec extends Field2DBaseFields {
  kind: "colormesh";
  mesh_type: "rectilinear" | "curvilinear";
  shading: "flat" | "gouraud";
  x_edges: number[] | null;
  y_edges: number[] | null;
  x_grid: number[][] | null;
  y_grid: number[][] | null;
  values: Array<Array<number | null>>;
  x_domain: [number, number];
  y_domain: [number, number];
  edgecolors: string | null;
  linewidth: number;
  alpha: number;
  annotate: boolean | string;
  xticklabels: string[] | null;
  yticklabels: string[] | null;
  unit: string;
  precision: number | null;
  frames: ColormeshFrame[] | null;
}

export type MatrixComplexMode = "phase_mag" | "magnitude" | "phase" | "real" | "imag";

export interface MatrixFrame {
  nrows: number;
  ncols: number;
  is_complex: boolean;
  real_values: Array<Array<number | null>>;
  imag_values: Array<Array<number | null>> | null;
  cell_colors: Array<Array<string | null>>;
  vmin: number;
  vmax: number;
}

export interface MatrixCellSpec extends Field2DBaseFields {
  kind: "matrix";
  nrows: number;
  ncols: number;
  is_complex: boolean;
  complex_mode: MatrixComplexMode;
  triangle: "full" | "lower" | "upper";
  diagonal: boolean;
  annotate: boolean | string;
  row_labels: string[] | null;
  col_labels: string[] | null;
  unit: string;
  precision: number | null;
  real_values: Array<Array<number | null>>;
  imag_values: Array<Array<number | null>> | null;
  cell_colors: Array<Array<string | null>>;
  frames: MatrixFrame[] | null;
}

export interface SparseFrame {
  nrows: number;
  ncols: number;
  nnz: number;
  density: number;
  sparsity: number;
  bandwidth: [number, number];
  pattern: string;
  block_rows: number;
  block_cols: number;
  blocks: Array<[number, number, number, number]>;
  row_marginal: number[];
  col_marginal: number[];
}

export interface SparseCellSpec extends Field2DBaseFields {
  kind: "sparse";
  use_cmap: boolean;
  marginals: boolean;
  show_stats: boolean;
  precision: number;
  nrows: number;
  ncols: number;
  nnz: number;
  density: number;
  sparsity: number;
  bandwidth: [number, number];
  pattern: string;
  block_rows: number;
  block_cols: number;
  blocks: Array<[number, number, number, number]>;
  row_marginal: number[];
  col_marginal: number[];
  frames: SparseFrame[] | null;
}

export interface ContourIsolineSpec {
  level: number;
  label: string;
  color: string;
  paths: Array<Array<[number, number]>>;
  label_pos: [number, number, number] | null;
}

export interface ContourFrame {
  nrows: number;
  ncols: number;
  x: number[];
  y: number[];
  values: Array<Array<number | null>>;
  x_domain: [number, number];
  y_domain: [number, number];
  vmin: number;
  vmax: number;
  levels: number[];
  band_colors: string[];
  isolines: ContourIsolineSpec[];
}

export interface ContourCellSpec extends Field2DBaseFields {
  kind: "contour";
  fill: boolean;
  lines: boolean;
  clabel: boolean;
  linewidth: number;
  alpha: number;
  nrows: number;
  ncols: number;
  x: number[];
  y: number[];
  values: Array<Array<number | null>>;
  x_domain: [number, number];
  y_domain: [number, number];
  levels: number[];
  band_colors: string[];
  isolines: ContourIsolineSpec[];
  frames: ContourFrame[] | null;
}

export interface QuiverFrame {
  arrows: Array<[number, number, number, number, number, number]>;
  x_domain: [number, number];
  y_domain: [number, number];
  cell_dx: number;
  cell_dy: number;
  max_mag: number;
  vmin: number;
  vmax: number;
}

export interface QuiverCellSpec extends Field2DBaseFields {
  kind: "quiver";
  use_cmap: boolean;
  arrow_color: string | null;
  normalize: boolean;
  pivot: "tail" | "mid" | "tip";
  scale: number;
  linewidth: number;
  alpha: number;
  arrows: Array<[number, number, number, number, number, number]>;
  x_domain: [number, number];
  y_domain: [number, number];
  cell_dx: number;
  cell_dy: number;
  max_mag: number;
  frames: QuiverFrame[] | null;
}

export interface StreamlineItem {
  points: Array<[number, number, number, number]>;
  arrows: Array<[number, number, number, number, number]>;
}

export interface StreamplotFrame {
  nrows: number;
  ncols: number;
  x: number[];
  y: number[];
  u: Array<Array<number | null>>;
  v: Array<Array<number | null>>;
  x_domain: [number, number];
  y_domain: [number, number];
  max_speed: number;
  vmin: number;
  vmax: number;
  streamlines: StreamlineItem[];
}

export interface StreamplotCellSpec extends Field2DBaseFields {
  kind: "streamplot";
  use_cmap: boolean;
  stream_color: string | null;
  vary_linewidth: boolean;
  linewidth: number;
  arrowsize: number;
  alpha: number;
  nrows: number;
  ncols: number;
  x: number[];
  y: number[];
  u: Array<Array<number | null>>;
  v: Array<Array<number | null>>;
  x_domain: [number, number];
  y_domain: [number, number];
  max_speed: number;
  streamlines: StreamlineItem[];
  frames: StreamplotFrame[] | null;
}

export interface TriplotFrame {
  x: number[];
  y: number[];
  triangles: Array<[number, number, number]>;
  tri_values: number[];
  base_triangles: Array<[number, number, number, number, number, number, number]>;
  render_triangles: Array<[number, number, number, number, number, number, number]>;
  x_domain: [number, number];
  y_domain: [number, number];
  vmin: number;
  vmax: number;
}

export interface TriplotCellSpec extends Field2DBaseFields {
  kind: "triplot";
  subdivide: "sierpinski" | "midpoint" | null;
  depth: number;
  math_zoom: boolean;
  fill: boolean;
  use_cmap: boolean;
  fill_color: string | null;
  edgecolor: string | null;
  linewidth: number;
  alpha: number;
  show_nodes: boolean;
  node_size: number;
  x: number[];
  y: number[];
  triangles: Array<[number, number, number]>;
  tri_values: number[];
  base_triangles: Array<[number, number, number, number, number, number, number]>;
  render_triangles: Array<[number, number, number, number, number, number, number]>;
  x_domain: [number, number];
  y_domain: [number, number];
  frames: TriplotFrame[] | null;
}

export interface TricontourFrame {
  x: number[];
  y: number[];
  z: number[];
  triangles: Array<[number, number, number]>;
  x_domain: [number, number];
  y_domain: [number, number];
  vmin: number;
  vmax: number;
  levels: number[];
  band_colors: string[];
  isolines: ContourIsolineSpec[];
}

export interface TricontourCellSpec extends Field2DBaseFields {
  kind: "tricontour";
  fill: boolean;
  lines: boolean;
  clabel: boolean;
  show_mesh: boolean;
  show_points: boolean;
  linewidth: number;
  alpha: number;
  x: number[];
  y: number[];
  z: number[];
  triangles: Array<[number, number, number]>;
  x_domain: [number, number];
  y_domain: [number, number];
  levels: number[];
  band_colors: string[];
  isolines: ContourIsolineSpec[];
  frames: TricontourFrame[] | null;
}

export interface Plot3DSeriesSpec {
  label: string;
  color: string;
  linewidth: number;
  x: number[];
  y: number[];
  z: number[];
  c: number[] | null;
}

export interface Plot3DFrame {
  series: Plot3DSeriesSpec[];
  x_domain: [number, number];
  y_domain: [number, number];
  z_domain: [number, number];
  vmin: number;
  vmax: number;
}

export interface Plot3DCellSpec extends Space3DBaseFields {
  kind: "plot3d";
  linewidth: number;
  alpha: number;
  marker: boolean;
  shadow: boolean;
  series: Plot3DSeriesSpec[];
  x_domain: [number, number];
  y_domain: [number, number];
  z_domain: [number, number];
  frames: Plot3DFrame[] | null;
}

export interface Scatter3DSeriesSpec {
  label: string;
  color: string;
  x: number[];
  y: number[];
  z: number[];
  sizes: number[];
  c: number[] | null;
  point_colors: string[] | null;
  icon_ids: Array<string | null> | null;
}

export interface Scatter3DFrame {
  series: Scatter3DSeriesSpec[];
  x_domain: [number, number];
  y_domain: [number, number];
  z_domain: [number, number];
  vmin: number;
  vmax: number;
}

export interface Scatter3DCellSpec extends Space3DBaseFields {
  kind: "scatter3d";
  alpha: number;
  stems: boolean;
  shadow: boolean;
  series: Scatter3DSeriesSpec[];
  x_domain: [number, number];
  y_domain: [number, number];
  z_domain: [number, number];
  frames: Scatter3DFrame[] | null;
}

export interface SurfaceFloorIsolineSpec {
  level: number;
  color: string;
  paths: Array<Array<[number, number]>>;
}

export interface Surface3DFrame {
  mesh_mode: "grid" | "trisurf";
  x: number[];
  y: number[];
  z: number[];
  faces: number[][];
  wire_lines: number[][];
  floor_isolines: SurfaceFloorIsolineSpec[];
  x_domain: [number, number];
  y_domain: [number, number];
  z_domain: [number, number];
  vmin: number;
  vmax: number;
}

export interface Surface3DCellSpec extends Space3DBaseFields {
  kind: "surface";
  fill: boolean;
  wireframe: boolean;
  lighting: boolean;
  contours: boolean;
  surface_color: string | null;
  edgecolor: string | null;
  linewidth: number;
  alpha: number;
  mesh_mode: "grid" | "trisurf";
  x: number[];
  y: number[];
  z: number[];
  faces: number[][];
  wire_lines: number[][];
  floor_isolines: SurfaceFloorIsolineSpec[];
  x_domain: [number, number];
  y_domain: [number, number];
  z_domain: [number, number];
  frames: Surface3DFrame[] | null;
}

export type Bar3DItemTuple = [
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  string | null,
];

export interface Bar3DFrame {
  bars: Bar3DItemTuple[];
  xticklabels: string[] | null;
  yticklabels: string[] | null;
  x_domain: [number, number];
  y_domain: [number, number];
  z_domain: [number, number];
  vmin: number;
  vmax: number;
}

export interface Bar3DCellSpec extends Space3DBaseFields {
  kind: "bar3d";
  edgecolor: string | null;
  alpha: number;
  bars: Bar3DItemTuple[];
  xticklabels: string[] | null;
  yticklabels: string[] | null;
  x_domain: [number, number];
  y_domain: [number, number];
  z_domain: [number, number];
  frames: Bar3DFrame[] | null;
}

export type Quiver3DArrowTuple = [
  number,
  number,
  number,
  number,
  number,
  number,
  number,
  number,
];

export interface Quiver3DFrame {
  arrows: Quiver3DArrowTuple[];
  x_domain: [number, number];
  y_domain: [number, number];
  z_domain: [number, number];
  vmin: number;
  vmax: number;
}

export interface Quiver3DCellSpec extends Space3DBaseFields {
  kind: "quiver3d";
  use_cmap: boolean;
  arrow_color: string | null;
  normalize: boolean;
  pivot: "tail" | "mid" | "tip";
  scale: number;
  linewidth: number;
  alpha: number;
  arrows: Quiver3DArrowTuple[];
  x_domain: [number, number];
  y_domain: [number, number];
  z_domain: [number, number];
  frames: Quiver3DFrame[] | null;
}

export type VoxelItemTuple = [number, number, number, number, number, string | null];

export interface VoxelsFrame {
  shape: [number, number, number];
  active_count: number;
  voxels: VoxelItemTuple[];
  x_domain: [number, number];
  y_domain: [number, number];
  z_domain: [number, number];
  vmin: number;
  vmax: number;
}

export interface VoxelsCellSpec extends Space3DBaseFields {
  kind: "voxels";
  edgecolor: string | null;
  alpha: number;
  gap: number;
  shape: [number, number, number];
  active_count: number;
  voxels: VoxelItemTuple[];
  x_domain: [number, number];
  y_domain: [number, number];
  z_domain: [number, number];
  frames: VoxelsFrame[] | null;
}

export interface SpecgramFrame {
  nrows: number;
  ncols: number;
  x: number[];
  y: number[];
  values: number[][];
  x_domain: [number, number];
  y_domain: [number, number];
  vmin: number;
  vmax: number;
}

export interface SpecgramCellSpec extends Field2DBaseFields {
  kind: "specgram";
  fs: number;
  nfft: number;
  window: string;
  mode: "psd" | "magnitude" | "mel";
  scale: "db" | "linear";
  window_sec: number | null;
  nrows: number;
  ncols: number;
  x: number[];
  y: number[];
  values: number[][];
  x_domain: [number, number];
  y_domain: [number, number];
  frames: SpecgramFrame[] | null;
}

export interface PsdPeakSpec {
  freq: number;
  value: number;
}

export interface PsdSeriesSpec {
  label: string;
  color: string;
  freqs: number[];
  values: number[];
  peaks: PsdPeakSpec[];
}

export interface PsdFrame {
  t: number;
  series: PsdSeriesSpec[];
}

export interface PsdCellSpec extends Axis2DBaseFields {
  kind: "psd";
  fs: number;
  nfft: number;
  window: string;
  detrend: string;
  scale: "db" | "linear";
  fill: boolean;
  fill_alpha: number;
  linewidth: number;
  linestyle: "solid" | "dashed" | "dotted";
  show_legend: boolean;
  legend_pos: "top" | "bottom" | "none";
  series: PsdSeriesSpec[];
  frames: PsdFrame[] | null;
}

export interface SpectrumSeriesSpec {
  label: string;
  color: string;
  freqs: number[];
  values: number[];
  peaks: PsdPeakSpec[];
}

export interface SpectrumFrame {
  t: number;
  series: SpectrumSeriesSpec[];
}

export interface SpectrumCellSpec extends Axis2DBaseFields {
  kind: "spectrum";
  mode: "magnitude" | "phase" | "angle";
  fs: number;
  window: string;
  detrend: string;
  scale: "db" | "linear";
  units: "rad" | "deg";
  fill: boolean;
  fill_alpha: number;
  linewidth: number;
  linestyle: "solid" | "dashed" | "dotted";
  show_legend: boolean;
  legend_pos: "top" | "bottom" | "none";
  series: SpectrumSeriesSpec[];
  frames: SpectrumFrame[] | null;
}

export interface CrossSpectrumSeriesSpec {
  label: string;
  color: string;
  freqs: number[];
  values: number[];
  phase_deg: number[];
  peaks: PsdPeakSpec[];
}

export interface CrossSpectrumFrame {
  t: number;
  series: CrossSpectrumSeriesSpec[];
}

export interface CrossSpectrumCellSpec extends Axis2DBaseFields {
  kind: "cross_spectrum";
  mode: "csd" | "cohere";
  fs: number;
  nfft: number;
  window: string;
  detrend: string;
  scale: "db" | "linear";
  fill: boolean;
  fill_alpha: number;
  linewidth: number;
  linestyle: "solid" | "dashed" | "dotted";
  show_legend: boolean;
  legend_pos: "top" | "bottom" | "none";
  series: CrossSpectrumSeriesSpec[];
  frames: CrossSpectrumFrame[] | null;
}

export interface CorrelogramFrame {
  t: number;
  lags: number[];
  x: number[];
  values: number[];
  conf_bound: number | null;
  peak_lag: number | null;
  peak_x: number | null;
  peak_val: number | null;
}

export interface CorrelogramCellSpec extends Axis2DBaseFields {
  kind: "correlogram";
  mode: "acorr" | "xcorr";
  normed: boolean;
  fs: number | null;
  ci: number | null;
  show_peak: boolean;
  bar_style: "stem" | "bar";
  linewidth: number;
  marker_size: number;
  lags: number[];
  x: number[];
  values: number[];
  conf_bound: number | null;
  peak_lag: number | null;
  peak_x: number | null;
  peak_val: number | null;
  frames: CorrelogramFrame[] | null;
}

export interface PolarLayerSpec {
  type: "line" | "bar" | "scatter";
  theta: number[];
  r: number[];
  bottom: number[];
  width: number[];
  sizes: number[];
  point_colors: string[];
  color: string;
  label: string;
  linewidth: number;
  linestyle: "solid" | "dashed" | "dotted";
  fill: boolean;
  fill_alpha: number;
  alpha: number;
}

export interface PolarThresholdSpec {
  r: number;
  label: string;
  color: string;
  linestyle: string;
  linewidth: number;
  icon_id?: string | null;
  icon_spec?: IconSpec | null;
}

export interface PolarFrame {
  t: number;
  layers: PolarLayerSpec[];
}

export interface PolarCellSpec extends BaseCellFields {
  kind: "polar";
  start_angle: number;
  clockwise: boolean;
  theta_unit: "rad" | "deg";
  theta_zero: string;
  compass: boolean;
  inner_radius: number;
  rmin: number | null;
  rmax: number | null;
  rstep: number | null;
  show_grid: boolean;
  show_legend: boolean;
  legend_pos: "top" | "bottom" | "none";
  layers: PolarLayerSpec[];
  thresholds: PolarThresholdSpec[];
  frames: PolarFrame[] | null;
}

export type TexAstNode =
  | { type: "row"; items: TexAstNode[] }
  | { type: "sym"; value: string; style?: "italic" | "upright" | "bold"; big?: boolean; op?: boolean; bin?: boolean }
  | { type: "text"; value: string; style?: "italic" | "upright" | "bold" }
  | { type: "space"; em: number }
  | { type: "color"; color: string; body: TexAstNode }
  | { type: "accent"; accent: string; body: TexAstNode }
  | { type: "frac"; num: TexAstNode; den: TexAstNode; bar?: boolean }
  | { type: "sqrt"; body: TexAstNode; index?: TexAstNode | null }
  | { type: "script"; base: TexAstNode; sub?: TexAstNode | null; sup?: TexAstNode | null; limits?: boolean }
  | { type: "delim"; left: string; right: string; body: TexAstNode }
  | { type: "matrix"; left: string; right: string; rows: TexAstNode[][] };

export type TexLineSemantic =
  | { kind: "fn_def"; fn_name: string; var: string; expr: string }
  | { kind: "fn_eval"; fn_name: string; x: number; y: number; auto_completed: boolean }
  | { kind: "integral_eval"; fn_name: string; a: number; b: number; value: number; auto_completed: boolean }
  | { kind: "expr_eval"; value: number; auto_completed: boolean };

export interface TexLineSpec {
  id: string;
  index: number;
  raw: string;
  display_raw?: string;
  ast: TexAstNode;
  semantic?: TexLineSemantic | null;
  note: string;
  color: string | null;
  highlighted: boolean;
}

export interface TexFrameSpec {
  lines: TexLineSpec[];
}

export interface TexCellSpec extends BaseCellFields {
  kind: "tex";
  align: "left" | "center" | "right";
  font_size: number;
  line_spacing: number;
  numbered: boolean;
  lines: TexLineSpec[];
  frames: TexFrameSpec[] | null;
}

export interface TexCalculatorLineSpec extends TexLineSpec {
  default: string;
  edited: string;
  editable: boolean;
  calculated: string | null;
  is_error?: boolean;
  committed: boolean;
  user_added: boolean;
}

export interface TexCalculatorCellSpec extends BaseCellFields {
  kind: "tex_calculator";
  add: boolean;
  align: "left" | "center" | "right";
  font_size: number;
  line_spacing: number;
  numbered: boolean;
  lines: TexCalculatorLineSpec[];
}

export interface BrokenBarhSegmentSpec {
  start: number;
  duration: number;
  label: string;
  color: string | null;
  progress: number | null;
  icon_id: string | null;
  group: string;
}

export interface BrokenBarhLaneSpec {
  id: string;
  index: number;
  label: string;
  y: number;
  height: number;
  color: string | null;
  icon_id: string | null;
  group: string;
  segments: BrokenBarhSegmentSpec[];
}

export interface BrokenBarhMilestoneSpec {
  id: string;
  x: number;
  y: number;
  lane_index: number | null;
  label: string;
  symbol: "diamond" | "star" | "flag" | "triangle" | "circle";
  color: string;
  icon_id: string | null;
  vline: boolean;
}

export interface BrokenBarhCellSpec extends Axis2DBaseFields {
  kind: "broken_barh";
  track: boolean;
  show_labels: boolean;
  bar_radius: number;
  alpha: number;
  unit: string;
  precision: number | null;
  icons?: Record<string, IconSpec>;
  lanes: BrokenBarhLaneSpec[];
  milestones: BrokenBarhMilestoneSpec[];
}

export interface StateTimelineSegmentSpec {
  start: number;
  end: number;
  state: string;
  color: string;
  predicted: boolean;
}

export interface StateTimelineLaneSpec {
  id: string;
  label: string;
  icon_id: string | null;
  segments: StateTimelineSegmentSpec[];
}

export interface StateTimelineCellSpec extends BaseCellFields {
  kind: "state_timeline";
  xlabel: string;
  ylabel: string;
  grid: boolean;
  legend: LegendPosition;
  lanes: StateTimelineLaneSpec[];
  state_legend: Array<{ label: string; color: string }>;
  prediction_start: number | null;
  prediction_alpha: number;
  prediction_label: string;
  show_labels: boolean;
  row_height: number;
  bar_radius: number;
  unit: string;
  icons?: Record<string, IconSpec>;
}

export interface StatusHistoryCellItemSpec {
  state: string;
  color: string;
  predicted: boolean;
}

export interface StatusHistoryRowSpec {
  id: string;
  label: string;
  icon_id: string | null;
  cells: StatusHistoryCellItemSpec[];
}

export interface StatusHistoryCellSpec extends BaseCellFields {
  kind: "status_history";
  xlabel: string;
  ylabel: string;
  grid: boolean;
  legend: LegendPosition;
  columns: string[];
  rows: StatusHistoryRowSpec[];
  state_legend: Array<{ label: string; color: string }>;
  prediction_start_col: number | null;
  prediction_alpha: number;
  prediction_label: string;
  show_values: boolean;
  cell_radius: number;
  icons?: Record<string, IconSpec>;
}

export interface CandleItemSpec {
  x: string;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number | null;
  predicted: boolean;
}

export interface CandleMaSpec {
  label: string;
  window: number;
  color: string;
  values: Array<number | null>;
}

export interface CandlestickCellSpec extends BaseCellFields {
  kind: "candlestick";
  xlabel: string;
  ylabel: string;
  grid: boolean;
  legend: LegendPosition;
  candles: CandleItemSpec[];
  ma_lines: CandleMaSpec[];
  up_color: string;
  down_color: string;
  show_volume: boolean;
  prediction_start_idx: number | null;
  prediction_alpha: number;
  prediction_label: string;
  unit: string;
  precision: number;
}

export interface GaugeThresholdSpec {
  value: number;
  color: string;
  icon_id?: string | null;
  icon_spec?: IconSpec | null;
}

export interface GaugeItemSpec {
  label: string;
  value: number;
  color: string;
  icon_id: string | null;
}

export interface GaugeCellSpec extends BaseCellFields {
  kind: "gauge";
  mode: "radial" | "bar";
  orientation: "h" | "v";
  bar_style: "gradient" | "basic" | "lcd";
  segments: number;
  min: number;
  max: number;
  thresholds: GaugeThresholdSpec[];
  show_thresholds: boolean;
  needle: boolean;
  reference: string | number | null;
  concentric: boolean;
  start_angle: number;
  end_angle: number;
  items: GaugeItemSpec[];
  frames: Array<{ items: GaugeItemSpec[] }> | null;
  unit: string;
  prefix: string;
  precision: number | null;
  icons?: Record<string, IconSpec>;
}

export interface TableCellSpec extends BaseCellFields {
  kind: "table";
  columns: string[];
  rows: Array<Array<string | number | boolean>>;
  row_labels: string[];
  editable: boolean;
  add_rows: boolean;
  add_columns: boolean;
  import_csv: boolean;
  sortable: boolean;
  striped: boolean;
  align: "auto" | "left" | "center" | "right";
  precision: number;
  row_icon_ids: Array<string | null>;
  icons?: Record<string, IconSpec>;
}

export interface TracesSpanSpec {
  id: string;
  name: string;
  parent: string | null;
  depth: number;
  has_children: boolean;
  start: number;
  duration: number;
  self_time: number;
  service: string;
  description: string;
  link: string | null;
  status: "ok" | "warn" | "error";
  color: string;
  icon_id: string | null;
  on_critical_path: boolean;
  tags: Record<string, string>;
}

export interface TracesCellSpec extends BaseCellFields {
  kind: "traces";
  unit: string;
  critical_path: boolean;
  show_duration: boolean;
  show_service: boolean;
  spans: TracesSpanSpec[];
  service_legend: Array<{ label: string; color: string }>;
  t_min: number;
  t_max: number;
  icons?: Record<string, IconSpec>;
}

export interface FlameGraphFrameSpec {
  id: string;
  parent_id: string | null;
  name: string;
  path: string;
  package: string;
  depth: number;
  x0: number;
  x1: number;
  value: number;
  self_value: number;
  pct: number;
  diff: number | null;
  link: string | null;
  color: string;
}

export interface FlameGraphCellSpec extends BaseCellFields {
  kind: "flame_graph";
  direction: "flame" | "icicle";
  palette: "package" | "flame" | "diff";
  unit: string;
  frames: FlameGraphFrameSpec[];
  package_legend: Array<{ label: string; color: string }>;
  total_value: number;
  max_depth: number;
}

export interface Model3DCellSpec extends Space3DBaseFields {
  kind: "model";
  mode: "solid" | "wireframe" | "both" | "xray";
  exposition: "static" | "fix" | "rotate";
  rotate_speed: number;
  rotate_angle?: number;
  texture: string | null;
  edge_color: string | null;
  linewidth: number;
  alpha: number;
  show_axes: boolean;
  vertices: Array<[number, number, number]>;
  faces: Array<[number, number, number]>;
  face_colors: string[];
}

export interface PavagePieceSpec {
  op: "add" | "subtract";
  shape: string;
  offset: [number, number];
  scale: number;
  rotate: number;
  color: string | null;
  polygon: Array<[number, number]>;
}

export type PavageDetailSpec =
  | { kind: "circle"; x: number; y: number; r: number; fill: string }
  | { kind: "polyline"; points: Array<[number, number]>; stroke: string; width: number };

export interface PavageCheckSpec {
  valid: boolean;
  coverage: number;
  overlap: number;
  gap: number;
  message: string;
}

export interface PavageCellSpec extends BaseCellFields {
  kind: "pavage";
  tile_name: string;
  polygon: Array<[number, number]>;
  escher_left: Array<[number, number]>;
  escher_bottom: Array<[number, number]>;
  pieces: PavagePieceSpec[];
  details: PavageDetailSpec[];
  v1: [number, number];
  v2: [number, number];
  repeat: [number, number];
  infinite: boolean;
  colors: string[];
  show_vectors: boolean;
  show_checker: boolean;
  editable: boolean;
  edge_color: string;
  linewidth: number;
  alpha: number;
  check: PavageCheckSpec;
}

export type CellSpec =
  | NumberCellSpec
  | GaugeCellSpec
  | StateTimelineCellSpec
  | StatusHistoryCellSpec
  | CandlestickCellSpec
  | TracesCellSpec
  | FlameGraphCellSpec
  | Model3DCellSpec
  | PavageCellSpec
  | TableCellSpec
  | PlotCellSpec
  | ScatterCellSpec
  | BarCellSpec
  | StemCellSpec
  | StepCellSpec
  | Hist2DCellSpec
  | HistCellSpec
  | HexbinCellSpec
  | BoxplotCellSpec
  | ViolinplotCellSpec
  | ErrorbarCellSpec
  | EventplotCellSpec
  | EcdfCellSpec
  | PieCellSpec
  | GeomapCellSpec
  | ImageCellSpec
  | RadarCellSpec
  | NodeGraphCellSpec
  | ColormeshCellSpec
  | MatrixCellSpec
  | SparseCellSpec
  | ContourCellSpec
  | QuiverCellSpec
  | StreamplotCellSpec
  | TriplotCellSpec
  | TricontourCellSpec
  | Plot3DCellSpec
  | Scatter3DCellSpec
  | Surface3DCellSpec
  | Bar3DCellSpec
  | Quiver3DCellSpec
  | VoxelsCellSpec
  | SpecgramCellSpec
  | PsdCellSpec
  | SpectrumCellSpec
  | CrossSpectrumCellSpec
  | CorrelogramCellSpec
  | PolarCellSpec
  | TexCellSpec
  | TexCalculatorCellSpec
  | BrokenBarhCellSpec;

export interface FigureSpec {
  version: string;
  id: string;
  title: string;
  subtitle: string;
  link?: string | null;
  link_label?: string;
  rows: number;
  cols: number;
  size: [number, number];
  fps: number;
  dynamic: boolean;
  theme: ThemeSpec;
  style_overrides?: Record<string, unknown>;
  toolbar: ToolbarSpec;
  icons: Record<string, IconSpec>;
  cells: CellSpec[];
}

export interface TickUpdate {
  id: string;
  value?: number;
  formatted?: string;
  categories?: string[];
  x_edges?: number[];
  y_edges?: number[];
  grid_values?: number[][];
  x_domain?: [number, number];
  y_domain?: [number, number];
  z_domain?: [number, number];
  hex_rx?: number;
  hex_ry?: number;
  hex_bins?: HexBinItem[];
  total_samples?: number;
  boxes?: BoxplotItem[];
  violins?: ViolinItem[];
  lanes?: EventLaneItem[];
  rate_x?: number[];
  rate_y?: number[];
  ecdf_series?: EcdfSeriesSpec[];
  total?: number;
  slices?: PieSliceItem[];
  route_progress?: number[];
  country_fills?: Record<string, string>;
  data_url?: string;
  img_width?: number;
  img_height?: number;
  vmin?: number;
  vmax?: number;
  scalar_grid?: number[][] | null;
  radar_axes?: RadarAxisSpec[];
  radar_series?: RadarSeriesSpec[];
  ring_ticks?: number[];
  packet_phase?: number;
  walk_time?: number;
  x_grid?: number[][] | null;
  y_grid?: number[][] | null;
  values?: Array<Array<number | null>>;
  nrows?: number;
  ncols?: number;
  is_complex?: boolean;
  real_values?: Array<Array<number | null>>;
  imag_values?: Array<Array<number | null>> | null;
  cell_colors?: Array<Array<string | null>>;
  nnz?: number;
  density?: number;
  sparsity?: number;
  bandwidth?: [number, number];
  pattern?: string;
  block_rows?: number;
  block_cols?: number;
  blocks?: Array<[number, number, number, number]>;
  row_marginal?: number[];
  col_marginal?: number[];
  x?: number[];
  y?: number[];
  z?: number[];
  levels?: number[];
  band_colors?: string[];
  isolines?: ContourIsolineSpec[];
  arrows?: Array<[number, number, number, number, number, number]> | Quiver3DArrowTuple[];
  faces?: number[][];
  wire_lines?: number[][];
  floor_isolines?: SurfaceFloorIsolineSpec[];
  mesh_mode?: "grid" | "trisurf";
  bars?: Bar3DItemTuple[];
  xticklabels?: string[] | null;
  yticklabels?: string[] | null;
  shape?: [number, number, number];
  active_count?: number;
  voxels?: VoxelItemTuple[];
  series?: Plot3DSeriesSpec[] & Scatter3DSeriesSpec[];
  cell_dx?: number;
  cell_dy?: number;
  max_mag?: number;
  u?: Array<Array<number | null>>;
  v?: Array<Array<number | null>>;
  max_speed?: number;
  streamlines?: StreamlineItem[];
  triangles?: Array<[number, number, number]>;
  tri_values?: number[];
  base_triangles?: Array<[number, number, number, number, number, number, number]>;
  render_triangles?: Array<[number, number, number, number, number, number, number]>;
  bands_data?: Array<Partial<PlotBandFrame>>;
  series_data?: Array<
    Partial<PlotSeriesFrame> &
      Partial<ScatterSeriesFrame> &
      Partial<BarSeriesFrame> &
      Partial<HistSeriesFrame> &
      Partial<ErrorbarSeriesFrame>
  >;
}

export interface TickMessage {
  type: "tick";
  t: number;
  updates: TickUpdate[];
}

export interface SnapshotMessage {
  type: "snapshot";
  spec: unknown;
}

export interface StateMessage {
  type: "state";
  playing: boolean;
}

export interface CaptureSavedMessage {
  type: "capture_saved";
  path: string;
}

export type ServerMessage =
  | TickMessage
  | SnapshotMessage
  | StateMessage
  | CaptureSavedMessage;

export function formatNumberValue(
  value: number,
  precision: number | null | undefined,
  prefix = "",
): string {
  if (!Number.isFinite(value)) {
    return String(value);
  }
  let numStr: string;
  if (typeof precision === "number" && precision >= 0) {
    numStr = value.toFixed(precision);
  } else if (Number.isInteger(value)) {
    numStr = String(value);
  } else {
    numStr = Number(value.toFixed(3)).toString();
  }
  return `${prefix}${numStr}`;
}

function parseOptFiniteNumber(raw: unknown): number | null {
  if (typeof raw === "number" && Number.isFinite(raw)) return raw;
  return null;
}

function parseTuple2(raw: unknown): [number, number] | null {
  if (
    Array.isArray(raw) &&
    raw.length >= 2 &&
    typeof raw[0] === "number" &&
    typeof raw[1] === "number"
  ) {
    return [Number(raw[0]), Number(raw[1])];
  }
  return null;
}

function parseIconsRecord(raw: unknown): Record<string, IconSpec> {
  if (!raw || typeof raw !== "object") return {};
  const out: Record<string, IconSpec> = {};
  for (const [key, val] of Object.entries(raw as Record<string, unknown>)) {
    if (!val || typeof val !== "object") continue;
    const o = val as Record<string, unknown>;
    const vbRaw = Array.isArray(o.view_box) ? o.view_box : [0, 0, 24, 24];
    const anc = String(o.anchor ?? "center").toLowerCase();
    const fc = o.force_color;
    out[key] = {
      id: String(o.id ?? key),
      kind: o.kind === "raster" ? "raster" : "svg",
      svg: typeof o.svg === "string" ? o.svg : null,
      data_uri: String(o.data_uri ?? ""),
      view_box: [
        Number(vbRaw[0] ?? 0),
        Number(vbRaw[1] ?? 0),
        Number(vbRaw[2] ?? 24),
        Number(vbRaw[3] ?? 24),
      ],
      force_color:
        typeof fc === "boolean" || typeof fc === "string" ? fc : false,
      scale: Math.max(0.1, Number(o.scale ?? 1)),
      rotate: Number(o.rotate ?? 0),
      opacity: Math.max(0.05, Math.min(1, Number(o.opacity ?? 1))),
      anchor: anc === "bottom" || anc === "top" ? anc : "center",
      badge: typeof o.badge === "string" ? o.badge : null,
      symbol: String(o.symbol ?? "◈"),
    };
  }
  return out;
}

function parseThresholdsArray(raw: unknown): ThresholdSpec[] {
  if (!Array.isArray(raw)) return [];
  const parsePolyList = (arr: unknown): Array<Array<[number, number]>> => {
    if (!Array.isArray(arr)) return [];
    return arr
      .map((poly) =>
        Array.isArray(poly)
          ? poly
              .filter((pt) => Array.isArray(pt) && pt.length >= 2)
              .map((pt) => [Number(pt[0]), Number(pt[1])] as [number, number])
          : [],
      )
      .filter((poly) => poly.length >= 2);
  };

  return raw
    .filter((it) => it && typeof it === "object")
    .map((it) => {
      const o = it as Record<string, unknown>;
      const ls = String(o.linestyle ?? "dashed").toLowerCase();
      const anc = parseTuple2(o.label_anchor);
      const rawHints = Array.isArray(o.bound_hints) ? o.bound_hints : [];
      const hints: Array<[number | null, number | null]> = rawHints
        .filter((h) => Array.isArray(h) && h.length >= 2)
        .map((h) => [parseOptFiniteNumber(h[0]), parseOptFiniteNumber(h[1])]);
      const parsePtPairs = (arr: unknown): Array<[number, number]> => {
        if (!Array.isArray(arr)) return [];
        return arr
          .filter((p) => Array.isArray(p) && p.length >= 2)
          .map((p) => [Number(p[0]), Number(p[1])] as [number, number]);
      };
      const iconId = typeof o.icon_id === "string" && o.icon_id.length > 0 ? o.icon_id : null;
      let iconSpec: IconSpec | null = null;
      if (iconId && o.icon_spec && typeof o.icon_spec === "object") {
        const parsedIc = parseIconsRecord({ [iconId]: o.icon_spec });
        iconSpec = parsedIc[iconId] ?? null;
      }
      let analytic: ThresholdAnalyticSpec | null = null;
      if (o.analytic && typeof o.analytic === "object") {
        const a = o.analytic as Record<string, unknown>;
        const ak = String(a.kind ?? "");
        if (ak === "line") {
          const x1 = Number(a.x1);
          const y1 = Number(a.y1);
          const dx = Number(a.dx);
          const dy = Number(a.dy);
          if ([x1, y1, dx, dy].every(Number.isFinite)) {
            analytic = { kind: "line", x1, y1, dx, dy };
          }
        } else if (ak === "segments" && Array.isArray(a.segments)) {
          const parseCoord = (v: unknown): ThresholdAnalyticCoord | null => {
            if (v === "-inf" || v === "+inf") return v;
            const n = Number(v);
            return Number.isFinite(n) ? n : null;
          };
          const segs: Array<
            [
              ThresholdAnalyticCoord,
              ThresholdAnalyticCoord,
              ThresholdAnalyticCoord,
              ThresholdAnalyticCoord,
            ]
          > = [];
          for (const rawS of a.segments) {
            if (Array.isArray(rawS) && rawS.length >= 4) {
              const c0 = parseCoord(rawS[0]);
              const c1 = parseCoord(rawS[1]);
              const c2 = parseCoord(rawS[2]);
              const c3 = parseCoord(rawS[3]);
              if (c0 !== null && c1 !== null && c2 !== null && c3 !== null) {
                segs.push([c0, c1, c2, c3]);
              }
            }
          }
          if (segs.length > 0) {
            analytic = { kind: "segments", segments: segs };
          }
        } else if (ak === "axis") {
          const parseMode = (v: unknown): "line" | "gt" | "lt" | "band" | null =>
            v === "line" || v === "gt" || v === "lt" || v === "band" ? v : null;
          analytic = {
            kind: "axis",
            y_mode: parseMode(a.y_mode),
            y0: parseOptFiniteNumber(a.y0),
            y1: parseOptFiniteNumber(a.y1),
            x_mode: parseMode(a.x_mode),
            x0: parseOptFiniteNumber(a.x0),
            x1: parseOptFiniteNumber(a.x1),
            fill: Boolean(a.fill),
          };
        }
      }
      return {
        label: String(o.label ?? ""),
        in_legend: Boolean(o.in_legend ?? false),
        color: typeof o.color === "string" ? o.color : "#ef4444",
        linestyle:
          ls === "solid" || ls === "dotted" || ls === "none" ? ls : "dashed",
        linewidth: Math.max(0.5, Number(o.linewidth ?? 1.8)),
        alpha: Math.max(0, Math.min(1, Number(o.alpha ?? 0.9))),
        fill_alpha: Math.max(0, Math.min(1, Number(o.fill_alpha ?? 0.14))),
        fill_polygons: parsePolyList(o.fill_polygons),
        contour_lines: parsePolyList(o.contour_lines),
        label_anchor: anc,
        icon_id: iconId,
        icon_spec: iconSpec,
        icon_size: Math.max(4, Number(o.icon_size ?? 11)),
        icon_anchors: parsePtPairs(o.icon_anchors),
        vertex_marker: typeof o.vertex_marker === "string" && o.vertex_marker.length > 0 ? o.vertex_marker : null,
        vertex_points: parsePtPairs(o.vertex_points),
        bound_hints: hints,
        analytic,
        show_label: o.show_label === undefined ? true : Boolean(o.show_label),
      };
    });
}

function parseBaseCellFields(
  item: Record<string, unknown>,
  idx: number,
  styleObj: CellStyleOverride | null,
): BaseCellFields {
  return {
    id: String(item.id ?? `cell_${idx}`),
    row: Math.max(0, Number(item.row ?? 0)),
    col: Math.max(0, Number(item.col ?? 0)),
    row_span: Math.max(1, Number(item.row_span ?? 1)),
    col_span: Math.max(1, Number(item.col_span ?? 1)),
    label: String(item.label ?? ""),
    color: typeof item.color === "string" ? item.color : null,
    style: styleObj,
    description: String(item.description ?? ""),
    link: typeof item.link === "string" && item.link.trim() ? item.link.trim() : null,
    link_label: String(item.link_label ?? ""),
    dynamic: Boolean(item.dynamic ?? false),
  };
}

function parseAxisScaleSpec(raw: unknown, fallbackStr: unknown): AxisScaleSpec {
  if (raw && typeof raw === "object") {
    const r = raw as Record<string, unknown>;
    const t = String(r.type ?? "linear").trim().toLowerCase();
    if (t === "log") {
      return { type: "log", base: Math.max(1.0001, Number(r.base ?? 10)) };
    }
    if (t === "symlog") {
      return {
        type: "symlog",
        linthresh: Math.max(1e-12, Number(r.linthresh ?? 1)),
        base: Math.max(1.0001, Number(r.base ?? 10)),
      };
    }
    if (t === "sqrt") return { type: "sqrt" };
    if (t === "sequence" && Array.isArray(r.ticks)) {
      return { type: "sequence", ticks: r.ticks.map((v) => Number(v ?? 0)) };
    }
    if (t === "lut" && Array.isArray(r.domain) && Array.isArray(r.mapped)) {
      return {
        type: "lut",
        domain: r.domain.map((v) => Number(v ?? 0)),
        mapped: r.mapped.map((v) => Number(v ?? 0)),
        ticks: Array.isArray(r.ticks) ? r.ticks.map((v) => Number(v ?? 0)) : undefined,
      };
    }
  }
  const s = String(fallbackStr ?? "linear").trim().toLowerCase();
  if (s === "log" || s === "log10") return { type: "log", base: 10 };
  if (s === "log2") return { type: "log", base: 2 };
  if (s === "ln") return { type: "log", base: Math.E };
  if (s === "symlog") return { type: "symlog", linthresh: 1, base: 10 };
  if (s === "sqrt") return { type: "sqrt" };
  return { type: "linear" };
}

function parseAxis2DBaseFields(
  item: Record<string, unknown>,
  idx: number,
  styleObj: CellStyleOverride | null,
  legendFallback?: unknown,
): Axis2DBaseFields {
  const xscale_spec = parseAxisScaleSpec(item.xscale_spec, item.xscale);
  const yscale_spec = parseAxisScaleSpec(item.yscale_spec, item.yscale);
  return {
    ...parseBaseCellFields(item, idx, styleObj),
    xlabel: String(item.xlabel ?? ""),
    ylabel: String(item.ylabel ?? ""),
    xscale: String(item.xscale ?? xscale_spec.type),
    yscale: String(item.yscale ?? yscale_spec.type),
    xscale_spec,
    yscale_spec,
    xlim: parseTuple2(item.xlim),
    ylim: parseTuple2(item.ylim),
    xmin: parseOptFiniteNumber(item.xmin),
    xmax: parseOptFiniteNumber(item.xmax),
    xstep: parseOptFiniteNumber(item.xstep),
    ymin: parseOptFiniteNumber(item.ymin),
    ymax: parseOptFiniteNumber(item.ymax),
    ystep: parseOptFiniteNumber(item.ystep),
    grid: Boolean(item.grid ?? true),
    legend: normalizeLegendPosition(
      legendFallback !== undefined ? (item.legend ?? legendFallback) : item.legend,
    ),
    thresholds: parseThresholdsArray(item.thresholds),
  };
}

function parseField2DBaseFields(
  item: Record<string, unknown>,
  idx: number,
  styleObj: CellStyleOverride | null,
): Field2DBaseFields {
  const geomRaw = String(item.geometry ?? "planar").trim().toLowerCase();
  const geometry: "planar" | "spherical" = geomRaw === "spherical" ? "spherical" : "planar";
  const allow_3d = geometry === "spherical" ? true : Boolean(item.allow_3d ?? true);
  const view: Field2DViewMode =
    geometry === "spherical" ||
    (allow_3d && String(item.view ?? "2d").trim().toLowerCase() === "3d")
      ? "3d"
      : "2d";
  const elevNum = Number(item.elev ?? (geometry === "spherical" ? 22 : 38));
  const elev =
    geometry === "spherical"
      ? Math.max(-89.5, Math.min(89.5, elevNum))
      : Math.max(8, Math.min(89.5, elevNum));
  const azim = Number(item.azim ?? (geometry === "spherical" ? -20 : -52));
  return {
    ...parseBaseCellFields(item, idx, styleObj),
    cmap: String(item.cmap ?? "viridis").trim().toLowerCase() || "viridis",
    colorbar: Boolean(item.colorbar ?? true),
    colorbar_label: String(item.colorbar_label ?? ""),
    vmin: parseOptFiniteNumber(item.vmin),
    vmax: parseOptFiniteNumber(item.vmax),
    allow_3d,
    view,
    geometry,
    elev,
    azim,
    zscale: Math.max(0.1, Number(item.zscale ?? 1)),
    xlabel: String(item.xlabel ?? ""),
    ylabel: String(item.ylabel ?? ""),
    zlabel: String(item.zlabel ?? "Count"),
    xlim: parseTuple2(item.xlim),
    ylim: parseTuple2(item.ylim),
    xmin: parseOptFiniteNumber(item.xmin),
    xmax: parseOptFiniteNumber(item.xmax),
    xstep: parseOptFiniteNumber(item.xstep),
    ymin: parseOptFiniteNumber(item.ymin),
    ymax: parseOptFiniteNumber(item.ymax),
    ystep: parseOptFiniteNumber(item.ystep),
    grid: Boolean(item.grid ?? false),
  };
}

function parseSpace3DBaseFields(
  item: Record<string, unknown>,
  idx: number,
  styleObj: CellStyleOverride | null,
): Space3DBaseFields {
  const projRaw = String(item.projection ?? "persp").trim().toLowerCase();
  const projection: "persp" | "ortho" = projRaw === "ortho" ? "ortho" : "persp";
  const icons = parseIconsRecord(item.icons);
  return {
    ...parseBaseCellFields(item, idx, styleObj),
    allow_3d: true,
    view: "3d",
    elev: Math.max(-89.5, Math.min(89.5, Number(item.elev ?? 26))),
    azim: Number(item.azim ?? -58),
    projection,
    cmap: String(item.cmap ?? "viridis").trim().toLowerCase() || "viridis",
    colorbar: Boolean(item.colorbar ?? false),
    colorbar_label: String(item.colorbar_label ?? ""),
    vmin: parseOptFiniteNumber(item.vmin),
    vmax: parseOptFiniteNumber(item.vmax),
    xlabel: String(item.xlabel ?? "X"),
    ylabel: String(item.ylabel ?? "Y"),
    zlabel: String(item.zlabel ?? "Z"),
    xlim: parseTuple2(item.xlim),
    ylim: parseTuple2(item.ylim),
    zlim: parseTuple2(item.zlim),
    grid: Boolean(item.grid ?? true),
    ...(Object.keys(icons).length > 0 ? { icons } : {}),
  };
}

export function parseFigureSpec(raw: unknown): FigureSpec {
  if (!raw || typeof raw !== "object") {
    throw new Error("Invalid Fluxio FigureSpec: expected object");
  }
  const obj = raw as Record<string, unknown>;
  const rows = Math.max(1, Number(obj.rows ?? 1));
  const cols = Math.max(1, Number(obj.cols ?? 1));
  const rawSize = Array.isArray(obj.size) ? obj.size : [900, 520];
  const width = Math.max(160, Number(rawSize[0] ?? 900));
  const height = Math.max(120, Number(rawSize[1] ?? 520));
  const theme = resolveTheme(
    (obj.theme as Partial<ThemeSpec>) ?? { name: "dark" },
  );

  const rawToolbar = (obj.toolbar as Partial<ToolbarSpec>) ?? {};
  const toolbar: ToolbarSpec = {
    enabled: rawToolbar.enabled ?? true,
    zoom: rawToolbar.zoom ?? true,
    capture: rawToolbar.capture ?? true,
    playback: rawToolbar.playback ?? true,
    fullscreen: rawToolbar.fullscreen ?? true,
  };

  const rawCells = Array.isArray(obj.cells) ? obj.cells : [];
  const cells: CellSpec[] = rawCells.map((c, idx) => {
    const item = c as Record<string, unknown>;
    const kind = String(item.kind ?? "number");
    const styleObj =
      item.style && typeof item.style === "object"
        ? (item.style as CellStyleOverride)
        : null;

    if (kind === "plot") {
      const rawSeries = Array.isArray(item.series) ? item.series : [];
      const series: PlotSeriesSpec[] = rawSeries.map((sRaw) => {
        const s = sRaw as Record<string, unknown>;
        const ls = String(s.linestyle ?? "solid");
        const mk = s.marker ? String(s.marker) : null;
        return {
          label: String(s.label ?? ""),
          x: Array.isArray(s.x) ? s.x.map((n) => Number(n)) : [],
          y: Array.isArray(s.y) ? s.y.map((n) => Number(n)) : [],
          color: typeof s.color === "string" ? s.color : null,
          linewidth: Number(s.linewidth ?? 2.4),
          linestyle:
            ls === "dashed" || ls === "dotted" ? ls : "solid",
          marker: mk === "circle" || mk === "dot" ? mk : null,
          fill_alpha: Number(s.fill_alpha ?? 0.12),
          source_tex_id: typeof s.source_tex_id === "string" ? s.source_tex_id : null,
          source_fn_name: typeof s.source_fn_name === "string" ? s.source_fn_name : null,
          tex_expr: typeof s.tex_expr === "string" ? s.tex_expr : null,
          tex_var: typeof s.tex_var === "string" ? s.tex_var : null,
          source_table_id: typeof s.source_table_id === "string" ? s.source_table_id : null,
          source_x_col: typeof s.source_x_col === "string" ? s.source_x_col : null,
          source_y_col: typeof s.source_y_col === "string" ? s.source_y_col : null,
          table_fit: typeof s.table_fit === "string" ? s.table_fit : null,
          show_equation: Boolean(s.show_equation),
          table_equation: typeof s.table_equation === "string" ? s.table_equation : null,
          frames: Array.isArray(s.frames)
            ? s.frames.map((fr) => {
                const fObj = fr as Record<string, unknown>;
                return {
                  x: Array.isArray(fObj.x) ? fObj.x.map((n) => Number(n)) : [],
                  y: Array.isArray(fObj.y) ? fObj.y.map((n) => Number(n)) : [],
                };
              })
            : null,
        };
      });

      const rawBands = Array.isArray(item.bands) ? item.bands : [];
      const parseBandFrame = (frRaw: unknown): PlotBandFrame => {
        const fObj = (frRaw && typeof frRaw === "object" ? frRaw : {}) as Record<string, unknown>;
        return {
          c: Array.isArray(fObj.c) ? fObj.c.map((n) => Number(n)) : [],
          v1: Array.isArray(fObj.v1) ? fObj.v1.map((n) => Number(n)) : [],
          v2: Array.isArray(fObj.v2) ? fObj.v2.map((n) => Number(n)) : [],
          where: Array.isArray(fObj.where) ? fObj.where.map((b) => Boolean(b)) : null,
        };
      };
      const bands: PlotBandSpec[] = rawBands.map((bRaw) => {
        const b = (bRaw && typeof bRaw === "object" ? bRaw : {}) as Record<string, unknown>;
        const ls = String(b.linestyle ?? "solid");
        return {
          axis: b.axis === "y" ? "y" : "x",
          label: String(b.label ?? ""),
          c: Array.isArray(b.c) ? b.c.map((n) => Number(n)) : [],
          v1: Array.isArray(b.v1) ? b.v1.map((n) => Number(n)) : [],
          v2: Array.isArray(b.v2) ? b.v2.map((n) => Number(n)) : [],
          where: Array.isArray(b.where) ? b.where.map((w) => Boolean(w)) : null,
          interpolate: Boolean(b.interpolate ?? true),
          color: typeof b.color === "string" ? b.color : null,
          alpha: Math.max(0, Math.min(1, Number(b.alpha ?? 0.22))),
          linewidth: Math.max(0, Number(b.linewidth ?? 0)),
          linestyle: ls === "dashed" || ls === "dotted" ? ls : "solid",
          frames: Array.isArray(b.frames) ? b.frames.map(parseBandFrame) : null,
        };
      });

      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "plot",
        stack: normalizePlotStack(item.stack),
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        bands,
        series,
      };
    }

    if (kind === "scatter") {
      const rawSeries = Array.isArray(item.series) ? item.series : [];
      const parseScatFrame = (fr: unknown): ScatterSeriesFrame => {
        const fObj = fr as Record<string, unknown>;
        return {
          x: Array.isArray(fObj.x) ? fObj.x.map((n) => Number(n)) : [],
          y: Array.isArray(fObj.y) ? fObj.y.map((n) => Number(n)) : [],
          sizes: Array.isArray(fObj.sizes)
            ? fObj.sizes.map((n) => Number(n))
            : undefined,
          colors: Array.isArray(fObj.colors)
            ? fObj.colors.map((c) => (typeof c === "string" ? c : null))
            : undefined,
          markers: Array.isArray(fObj.markers)
            ? fObj.markers.map((m) => normalizeScatterMarker(m))
            : undefined,
        };
      };
      const series: ScatterSeriesSpec[] = rawSeries.map((sRaw) => {
        const s = sRaw as Record<string, unknown>;
        const xs = Array.isArray(s.x) ? s.x.map((n) => Number(n)) : [];
        const ys = Array.isArray(s.y) ? s.y.map((n) => Number(n)) : [];
        const defMarker = normalizeScatterMarker(s.marker);
        return {
          label: String(s.label ?? ""),
          x: xs,
          y: ys,
          sizes: Array.isArray(s.sizes)
            ? s.sizes.map((n) => Number(n))
            : xs.map(() => 8),
          colors: Array.isArray(s.colors)
            ? s.colors.map((c) => (typeof c === "string" ? c : null))
            : xs.map(() => null),
          markers: Array.isArray(s.markers)
            ? s.markers.map((m) => normalizeScatterMarker(m))
            : xs.map(() => defMarker),
          color: typeof s.color === "string" ? s.color : null,
          marker: defMarker,
          alpha: Math.max(0.05, Math.min(1, Number(s.alpha ?? 0.9))),
          frames: Array.isArray(s.frames) ? s.frames.map(parseScatFrame) : null,
          source_table_id: typeof s.source_table_id === "string" ? s.source_table_id : null,
          source_x_col: typeof s.source_x_col === "string" ? s.source_x_col : null,
          source_y_col: typeof s.source_y_col === "string" ? s.source_y_col : null,
        };
      });

      const cellIcons = parseIconsRecord(item.icons);
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "scatter",
        merge_overlaps: Boolean(item.merge_overlaps ?? true),
        icons: cellIcons,
        series,
      };
    }

    if (kind === "bar") {
      const orientRaw = String(item.orientation ?? "v").trim().toLowerCase();
      const orientation: BarOrientation =
        orientRaw === "h" || orientRaw === "horiz" || orientRaw === "horizontal"
          ? "h"
          : "v";
      const modeRaw = String(item.mode ?? "grouped").trim().toLowerCase();
      const mode: BarMode =
        modeRaw === "stacked" || modeRaw === "stack"
          ? "stacked"
          : modeRaw === "percent" || modeRaw === "100%"
            ? "percent"
            : modeRaw === "waterfall" || modeRaw === "bridge" || modeRaw === "cascade"
              ? "waterfall"
              : "grouped";
      const sortRaw = item.sort;
      const sort: BarSortOrder =
        sortRaw === true || sortRaw === "desc" || sortRaw === "descending"
          ? "desc"
          : sortRaw === "asc" || sortRaw === "ascending"
            ? "asc"
            : null;
      const track: boolean | number | null =
        item.track === true
          ? true
          : typeof item.track === "number" && Number.isFinite(item.track)
            ? Number(item.track)
            : null;
      const gradient = Boolean(item.gradient ?? false);
      const categories = Array.isArray(item.categories)
        ? item.categories.map((c) => String(c))
        : [];
      const rawSeries = Array.isArray(item.series) ? item.series : [];
      const parseBarFrame = (fr: unknown): BarSeriesFrame => {
        const fObj = fr as Record<string, unknown>;
        return {
          categories: Array.isArray(fObj.categories)
            ? fObj.categories.map((c) => String(c))
            : undefined,
          values: Array.isArray(fObj.values)
            ? fObj.values.map((n) => Number(n))
            : [],
          bases: Array.isArray(fObj.bases)
            ? fObj.bases.map((n) => Number(n))
            : undefined,
          totals: Array.isArray(fObj.totals)
            ? fObj.totals.map((t) => Boolean(t))
            : undefined,
          colors: Array.isArray(fObj.colors)
            ? fObj.colors.map((c) => (typeof c === "string" ? c : null))
            : undefined,
          icons: Array.isArray(fObj.icons)
            ? fObj.icons.map((ic) => (typeof ic === "string" ? ic : null))
            : undefined,
          slots: Array.isArray(fObj.slots)
            ? fObj.slots.map((n) => Number(n))
            : undefined,
          uids: Array.isArray(fObj.uids)
            ? fObj.uids.map((u) => String(u))
            : undefined,
        };
      };

      const series: BarSeriesSpec[] = rawSeries.map((sRaw) => {
        const s = sRaw as Record<string, unknown>;
        const vals = Array.isArray(s.values)
          ? s.values.map((n) => Number(n))
          : [];
        const defIc = typeof s.icon === "string" ? s.icon : null;
        return {
          label: String(s.label ?? ""),
          values: vals,
          bases: Array.isArray(s.bases)
            ? s.bases.map((n) => Number(n))
            : vals.map(() => 0),
          totals: Array.isArray(s.totals)
            ? s.totals.map((t) => Boolean(t))
            : vals.map(() => false),
          colors: Array.isArray(s.colors)
            ? s.colors.map((c) => (typeof c === "string" ? c : null))
            : vals.map(() => null),
          icons: Array.isArray(s.icons)
            ? s.icons.map((ic) => (typeof ic === "string" ? ic : null))
            : vals.map(() => defIc),
          links: Array.isArray(s.links)
            ? s.links.map((lk) => (typeof lk === "string" && lk.trim() ? lk.trim() : null))
            : vals.map(() => null),
          slots: Array.isArray(s.slots)
            ? s.slots.map((n) => Number(n))
            : undefined,
          uids: Array.isArray(s.uids)
            ? s.uids.map((u) => String(u))
            : undefined,
          color: typeof s.color === "string" ? s.color : null,
          icon: defIc,
          alpha: Math.max(0.05, Math.min(1, Number(s.alpha ?? 0.92))),
          frames: Array.isArray(s.frames) ? s.frames.map(parseBarFrame) : null,
        };
      });

      const cellIcons = parseIconsRecord(item.icons);
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "bar",
        orientation,
        mode,
        sort,
        track,
        gradient,
        categories,
        source_table_id: typeof item.source_table_id === "string" ? item.source_table_id : null,
        source_x_col: typeof item.source_x_col === "string" ? item.source_x_col : null,
        source_y_col: typeof item.source_y_col === "string" ? item.source_y_col : null,
        bar_width: Math.max(0.1, Math.min(0.96, Number(item.bar_width ?? 0.72))),
        bar_radius: Math.max(0, Number(item.bar_radius ?? 6)),
        show_values: Boolean(item.show_values ?? false),
        unit: String(item.unit ?? (mode === "percent" ? "%" : "")),
        precision: typeof item.precision === "number" ? item.precision : null,
        icons: cellIcons,
        series,
      };
    }

    if (kind === "stem") {
      const orientRaw = String(item.orientation ?? "v").trim().toLowerCase();
      const orientation: BarOrientation =
        orientRaw === "h" || orientRaw === "horiz" || orientRaw === "horizontal"
          ? "h"
          : "v";
      const sortRaw = item.sort;
      const sort: BarSortOrder =
        sortRaw === true || sortRaw === "desc" || sortRaw === "descending"
          ? "desc"
          : sortRaw === "asc" || sortRaw === "ascending"
            ? "asc"
            : null;
      const categories = Array.isArray(item.categories)
        ? item.categories.map((c) => String(c))
        : null;
      const rawSeries = Array.isArray(item.series) ? item.series : [];
      const parseStemFrame = (fr: unknown): StemSeriesFrame => {
        const fObj = fr as Record<string, unknown>;
        return {
          categories: Array.isArray(fObj.categories)
            ? fObj.categories.map((c) => String(c))
            : null,
          x: Array.isArray(fObj.x) ? fObj.x.map((n) => Number(n)) : [],
          y: Array.isArray(fObj.y) ? fObj.y.map((n) => Number(n)) : [],
          sizes: Array.isArray(fObj.sizes)
            ? fObj.sizes.map((n) => Number(n))
            : undefined,
          colors: Array.isArray(fObj.colors)
            ? fObj.colors.map((c) => (typeof c === "string" ? c : null))
            : undefined,
          markers: Array.isArray(fObj.markers)
            ? fObj.markers.map((m) => normalizeScatterMarker(m))
            : undefined,
        };
      };
      const series: StemSeriesSpec[] = rawSeries.map((sRaw) => {
        const s = sRaw as Record<string, unknown>;
        const xs = Array.isArray(s.x) ? s.x.map((n) => Number(n)) : [];
        const ys = Array.isArray(s.y) ? s.y.map((n) => Number(n)) : [];
        const defMk = normalizeScatterMarker(s.marker);
        const ls = String(s.linestyle ?? "solid");
        return {
          label: String(s.label ?? ""),
          x: xs,
          y: ys,
          sizes: Array.isArray(s.sizes)
            ? s.sizes.map((n) => Number(n))
            : ys.map(() => 7),
          colors: Array.isArray(s.colors)
            ? s.colors.map((c) => (typeof c === "string" ? c : null))
            : ys.map(() => null),
          markers: Array.isArray(s.markers)
            ? s.markers.map((m) => normalizeScatterMarker(m))
            : ys.map(() => defMk),
          color: typeof s.color === "string" ? s.color : null,
          marker: defMk,
          linestyle: ls === "dashed" || ls === "dotted" ? ls : "solid",
          linewidth: Math.max(0.5, Number(s.linewidth ?? 2)),
          alpha: Math.max(0.05, Math.min(1, Number(s.alpha ?? 0.92))),
          frames: Array.isArray(s.frames) ? s.frames.map(parseStemFrame) : null,
        };
      });
      const cellIcons = parseIconsRecord(item.icons);
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "stem",
        orientation,
        baseline: Number(item.baseline ?? 0),
        sort,
        categories,
        show_values: Boolean(item.show_values ?? false),
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        icons: cellIcons,
        series,
      };
    }

    if (item.kind === "step") {
      const orientation: BarOrientation = item.orientation === "h" ? "h" : "v";
      const rawSeries = Array.isArray(item.series) ? item.series : [];
      const parseStepFrame = (frRaw: unknown): StepSeriesFrame => {
        const fr = (frRaw && typeof frRaw === "object" ? frRaw : {}) as Record<string, unknown>;
        return {
          x: Array.isArray(fr.x) ? fr.x.map((n) => Number(n)) : [],
          y: Array.isArray(fr.y) ? fr.y.map((n) => Number(n)) : [],
        };
      };
      const series: StepSeriesSpec[] = rawSeries.map((sRaw) => {
        const s = (sRaw && typeof sRaw === "object" ? sRaw : {}) as Record<string, unknown>;
        const mode: StepMode = s.mode === "stairs" ? "stairs" : "step";
        const where: StepWhere =
          s.where === "pre" || s.where === "mid" ? s.where : "post";
        const xs = Array.isArray(s.x) ? s.x.map((n) => Number(n)) : [];
        const ys = Array.isArray(s.y) ? s.y.map((n) => Number(n)) : [];
        const ls = String(s.linestyle ?? "solid");
        const rsRaw = s.riser_style;
        const riser_style: StepRiserStyle =
          rsRaw === "solid" ||
          rsRaw === "dashed" ||
          rsRaw === "dotted" ||
          rsRaw === "none"
            ? rsRaw
            : null;
        let marker: ScatterMarkerId | "dot" | null = null;
        if (s.marker === "dot") {
          marker = "dot";
        } else if (typeof s.marker === "string" && s.marker.length > 0 && s.marker !== "none") {
          marker = normalizeScatterMarker(s.marker);
        }
        return {
          mode,
          where,
          label: String(s.label ?? ""),
          x: xs,
          y: ys,
          color: typeof s.color === "string" ? s.color : null,
          linestyle: ls === "dashed" || ls === "dotted" ? ls : "solid",
          riser_style,
          linewidth: Math.max(0.5, Number(s.linewidth ?? 2.4)),
          marker,
          marker_size: Math.max(1.5, Number(s.marker_size ?? 7)),
          fill: Boolean(s.fill ?? false),
          fill_alpha: Math.max(0, Math.min(1, Number(s.fill_alpha ?? 0.18))),
          baseline:
            typeof s.baseline === "number" && Number.isFinite(s.baseline)
              ? s.baseline
              : null,
          alpha: Math.max(0.05, Math.min(1, Number(s.alpha ?? 0.95))),
          frames: Array.isArray(s.frames) ? s.frames.map(parseStepFrame) : null,
        };
      });
      const cellIcons = parseIconsRecord(item.icons);
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "step",
        orientation,
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        icons: cellIcons,
        series,
      };
    }

    if (kind === "hist2d") {
      const parseH2DGrid = (rawG: unknown): number[][] =>
        Array.isArray(rawG)
          ? rawG.map((row) =>
              Array.isArray(row) ? row.map((n) => Number(n ?? 0)) : [],
            )
          : [];
      const parseH2DFrame = (fr: unknown): Hist2DFrame => {
        const fo = fr as Record<string, unknown>;
        return {
          x_edges: Array.isArray(fo.x_edges) ? fo.x_edges.map((n) => Number(n)) : [0, 1],
          y_edges: Array.isArray(fo.y_edges) ? fo.y_edges.map((n) => Number(n)) : [0, 1],
          grid_values: parseH2DGrid(fo.grid_values),
          total_samples: Math.max(0, Number(fo.total_samples ?? 0)),
        };
      };
      const allow3d = Boolean(item.allow_3d ?? true);
      const rawView = String(item.view ?? "2d").trim().toLowerCase();
      const view: Field2DViewMode = allow3d && rawView === "3d" ? "3d" : "2d";
      const rawStat = String(item.stat ?? "count").trim().toLowerCase();
      const stat: Hist2DStat =
        rawStat === "density" || rawStat === "probability" || rawStat === "percent"
          ? rawStat
          : "count";
      return {
        ...parseField2DBaseFields(item, idx, styleObj),
        kind: "hist2d",
        cmin: parseOptFiniteNumber(item.cmin),
        cmax: parseOptFiniteNumber(item.cmax),
        show_empty: Boolean(item.show_empty ?? false),
        gap: Math.max(0, Math.min(0.38, Number(item.gap ?? 0))),
        stat,
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        alpha: Math.max(0.05, Math.min(1, Number(item.alpha ?? 0.96))),
        x_edges: Array.isArray(item.x_edges) ? item.x_edges.map((n) => Number(n)) : [0, 1],
        y_edges: Array.isArray(item.y_edges) ? item.y_edges.map((n) => Number(n)) : [0, 1],
        grid_values: parseH2DGrid(item.grid_values),
        total_samples: Math.max(0, Number(item.total_samples ?? 0)),
        frames: Array.isArray(item.frames) ? item.frames.map(parseH2DFrame) : null,
      };
    }

    if (kind === "hist") {
      const htRaw = String(item.histtype ?? "bar").trim().toLowerCase();
      const histtype: HistType =
        htRaw === "stepfilled" || htRaw === "step_filled"
          ? "stepfilled"
          : htRaw === "step" || htRaw === "outline"
            ? "step"
            : htRaw === "stack" || htRaw === "stacked" || htRaw === "barstacked"
              ? "stack"
              : htRaw === "dodge" || htRaw === "side" || htRaw === "grouped"
                ? "dodge"
                : "bar";
      const orientRaw = String(item.orientation ?? "v").trim().toLowerCase();
      const orientation: BarOrientation =
        orientRaw === "h" || orientRaw === "horiz" || orientRaw === "horizontal"
          ? "h"
          : "v";
      const stRaw = String(item.stat ?? "count").trim().toLowerCase();
      const stat: Hist2DStat =
        stRaw === "density" || stRaw === "probability" || stRaw === "percent"
          ? stRaw
          : "count";
      const rawSeries = Array.isArray(item.series) ? item.series : [];
      const parseHistFrame = (fr: unknown): HistSeriesFrame => {
        const fo = fr as Record<string, unknown>;
        return {
          edges: Array.isArray(fo.edges) ? fo.edges.map((n) => Number(n)) : [0, 1],
          values: Array.isArray(fo.values) ? fo.values.map((n) => Number(n)) : [],
          kde_x: Array.isArray(fo.kde_x) ? fo.kde_x.map((n) => Number(n)) : undefined,
          kde_y: Array.isArray(fo.kde_y) ? fo.kde_y.map((n) => Number(n)) : undefined,
          colors: Array.isArray(fo.colors)
            ? fo.colors.map((c) => (typeof c === "string" ? c : null))
            : undefined,
          slots: Array.isArray(fo.slots) ? fo.slots.map((n) => Number(n)) : undefined,
          uids: Array.isArray(fo.uids) ? fo.uids.map((u) => String(u)) : undefined,
        };
      };
      const series: HistSeriesSpec[] = rawSeries.map((sRaw) => {
        const s = sRaw as Record<string, unknown>;
        return {
          label: String(s.label ?? ""),
          edges: Array.isArray(s.edges) ? s.edges.map((n) => Number(n)) : [0, 1],
          values: Array.isArray(s.values) ? s.values.map((n) => Number(n)) : [],
          kde_x: Array.isArray(s.kde_x) ? s.kde_x.map((n) => Number(n)) : [],
          kde_y: Array.isArray(s.kde_y) ? s.kde_y.map((n) => Number(n)) : [],
          colors: Array.isArray(s.colors)
            ? s.colors.map((c) => (typeof c === "string" ? c : null))
            : undefined,
          slots: Array.isArray(s.slots) ? s.slots.map((n) => Number(n)) : undefined,
          uids: Array.isArray(s.uids) ? s.uids.map((u) => String(u)) : undefined,
          color: typeof s.color === "string" ? s.color : null,
          alpha: Math.max(0.05, Math.min(1, Number(s.alpha ?? 0.75))),
          frames: Array.isArray(s.frames) ? s.frames.map(parseHistFrame) : null,
        };
      });
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "hist",
        histtype,
        orientation,
        stat,
        cumulative:
          typeof item.cumulative === "number"
            ? item.cumulative
            : Boolean(item.cumulative ?? false),
        kde: Boolean(item.kde ?? false),
        gap: Math.max(0, Math.min(0.45, Number(item.gap ?? 0.06))),
        bar_radius: Math.max(0, Number(item.bar_radius ?? 3)),
        linewidth: Math.max(0.8, Number(item.linewidth ?? 2)),
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        series,
      };
    }

    if (kind === "hexbin") {
      const parseHexBins = (rawB: unknown): HexBinItem[] =>
        Array.isArray(rawB)
          ? rawB.map((bi, bIdx) => {
              const bo = bi as Record<string, unknown>;
              const verts: Array<[number, number]> = Array.isArray(bo.verts)
                ? bo.verts
                    .map((v) => parseTuple2(v))
                    .filter((v): v is [number, number] => v !== null)
                : [];
              return {
                key: String(bo.key ?? `h_${bIdx}`),
                cx: Number(bo.cx ?? 0),
                cy: Number(bo.cy ?? 0),
                val: Number(bo.val ?? 0),
                count: Math.max(0, Number(bo.count ?? 0)),
                verts,
                icon_id: typeof bo.icon_id === "string" ? bo.icon_id : null,
                icon_label: bo.icon_label ? String(bo.icon_label) : undefined,
              };
            })
          : [];
      const parseHexFrame = (fr: unknown): HexbinFrame => {
        const fo = fr as Record<string, unknown>;
        return {
          x_domain: parseTuple2(fo.x_domain) ?? [0, 1],
          y_domain: parseTuple2(fo.y_domain) ?? [0, 1],
          hex_rx: Math.max(1e-6, Number(fo.hex_rx ?? 0.1)),
          hex_ry: Math.max(1e-6, Number(fo.hex_ry ?? 0.1)),
          total_samples: Math.max(0, Number(fo.total_samples ?? 0)),
          hex_bins: parseHexBins(fo.hex_bins),
        };
      };
      const allow3d = Boolean(item.allow_3d ?? true);
      const rawView = String(item.view ?? "2d").trim().toLowerCase();
      const view: Field2DViewMode = allow3d && rawView === "3d" ? "3d" : "2d";
      const rawStat = String(item.stat ?? "count").trim().toLowerCase();
      const stat: Hist2DStat =
        rawStat === "density" || rawStat === "probability" || rawStat === "percent"
          ? rawStat
          : "count";
      const cellIcons = parseIconsRecord(item.icons);
      return {
        ...parseField2DBaseFields(item, idx, styleObj),
        kind: "hexbin",
        mincnt: Math.max(0, Number(item.mincnt ?? 1)),
        show_empty: Boolean(item.show_empty ?? false),
        gap: Math.max(0, Math.min(0.35, Number(item.gap ?? 0.03))),
        stat,
        has_c: Boolean(item.has_c ?? false),
        reduce: String(item.reduce ?? "mean"),
        icon_size: parseOptFiniteNumber(item.icon_size),
        hover_zoom: Math.max(1, Math.min(2.8, Number(item.hover_zoom ?? 1.85))),
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        alpha: Math.max(0.05, Math.min(1, Number(item.alpha ?? 0.96))),
        icons: cellIcons,
        x_domain: parseTuple2(item.x_domain) ?? [0, 1],
        y_domain: parseTuple2(item.y_domain) ?? [0, 1],
        hex_rx: Math.max(1e-6, Number(item.hex_rx ?? 0.1)),
        hex_ry: Math.max(1e-6, Number(item.hex_ry ?? 0.1)),
        total_samples: Math.max(0, Number(item.total_samples ?? 0)),
        hex_bins: parseHexBins(item.hex_bins),
        frames: Array.isArray(item.frames) ? item.frames.map(parseHexFrame) : null,
      };
    }

    if (kind === "boxplot") {
      const orientRaw = String(item.orientation ?? "v").trim().toLowerCase();
      const orientation: BarOrientation =
        orientRaw === "h" || orientRaw === "horiz" || orientRaw === "horizontal"
          ? "h"
          : "v";
      const sortRaw = item.sort;
      const sort: BarSortOrder =
        sortRaw === true || sortRaw === "desc" || sortRaw === "descending"
          ? "desc"
          : sortRaw === "asc" || sortRaw === "ascending"
            ? "asc"
            : null;
      const parseBoxes = (rawB: unknown): BoxplotItem[] =>
        Array.isArray(rawB)
          ? rawB.map((bi, bIdx) => {
              const bo = (bi && typeof bi === "object" ? bi : {}) as Record<string, unknown>;
              const med = Number(bo.med ?? 0);
              const q1 = Number(bo.q1 ?? med);
              const q3 = Number(bo.q3 ?? med);
              const fliers = Array.isArray(bo.fliers) ? bo.fliers.map((n) => Number(n)) : [];
              const jitterPts: Array<[number, number]> = Array.isArray(bo.jitter_pts)
                ? bo.jitter_pts
                    .map((p) => parseTuple2(p))
                    .filter((p): p is [number, number] => p !== null)
                : [];
              return {
                uid: String(bo.uid ?? `bx_${bIdx}`),
                label: String(bo.label ?? `Group ${bIdx + 1}`),
                slot: typeof bo.slot === "number" && Number.isFinite(bo.slot) ? bo.slot : bIdx,
                n: Math.max(1, Number(bo.n ?? 1)),
                q1,
                med,
                q3,
                mean: Number(bo.mean ?? med),
                whislo: Number(bo.whislo ?? q1),
                whishi: Number(bo.whishi ?? q3),
                cilo: Number(bo.cilo ?? med),
                cihi: Number(bo.cihi ?? med),
                fliers,
                flier_count: Math.max(fliers.length, Number(bo.flier_count ?? fliers.length)),
                jitter_pts: jitterPts,
                color: typeof bo.color === "string" ? bo.color : null,
                icon_id: typeof bo.icon_id === "string" ? bo.icon_id : null,
              };
            })
          : [];
      const parseBoxFrame = (fr: unknown): BoxplotFrame => {
        const fo = (fr && typeof fr === "object" ? fr : {}) as Record<string, unknown>;
        const bxs = parseBoxes(fo.boxes);
        return {
          categories: Array.isArray(fo.categories)
            ? fo.categories.map((c) => String(c))
            : bxs.map((b) => b.label),
          boxes: bxs,
        };
      };
      const boxes = parseBoxes(item.boxes);
      const cellIcons = parseIconsRecord(item.icons);
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "boxplot",
        orientation,
        notch: Boolean(item.notch ?? false),
        showmeans: Boolean(item.showmeans ?? false),
        showfliers: Boolean(item.showfliers ?? true),
        points: Boolean(item.points ?? false),
        varwidth: Boolean(item.varwidth ?? false),
        gradient: Boolean(item.gradient ?? true),
        sort,
        box_width: Math.max(0.14, Math.min(0.9, Number(item.box_width ?? 0.52))),
        box_radius: Math.max(0, Number(item.box_radius ?? 5)),
        linewidth: Math.max(0.8, Number(item.linewidth ?? 1.8)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.86))),
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        icons: cellIcons,
        categories: Array.isArray(item.categories)
          ? item.categories.map((c) => String(c))
          : boxes.map((b) => b.label),
        boxes,
        frames: Array.isArray(item.frames) ? item.frames.map(parseBoxFrame) : null,
      };
    }

    if (kind === "violinplot") {
      const orientRaw = String(item.orientation ?? "v").trim().toLowerCase();
      const orientation: BarOrientation =
        orientRaw === "h" || orientRaw === "horiz" || orientRaw === "horizontal"
          ? "h"
          : "v";
      const inRaw = String(item.inner ?? "box").trim().toLowerCase();
      const inner: ViolinInnerMode =
        inRaw === "none" || inRaw === "" || item.inner === null || item.inner === false
          ? "none"
          : inRaw === "quartiles" || inRaw === "quartile" || inRaw === "quantiles"
            ? "quartiles"
            : inRaw === "stick" || inRaw === "sticks" || inRaw === "rug"
              ? "stick"
              : inRaw === "points" || inRaw === "point"
                ? "points"
                : "box";
      const scRaw = String(item.scale ?? "width").trim().toLowerCase();
      const scale: ViolinScaleMode =
        scRaw === "area" || scRaw === "count" ? scRaw : "width";
      const sortRaw = item.sort;
      const sort: BarSortOrder =
        sortRaw === true || sortRaw === "desc" || sortRaw === "descending"
          ? "desc"
          : sortRaw === "asc" || sortRaw === "ascending"
            ? "asc"
            : null;
      const parseViolins = (rawV: unknown): ViolinItem[] =>
        Array.isArray(rawV)
          ? rawV.map((vi, vIdx) => {
              const vo = (vi && typeof vi === "object" ? vi : {}) as Record<string, unknown>;
              const sdRaw = String(vo.side ?? "both").trim().toLowerCase();
              const side: ViolinSide =
                sdRaw === "left" || sdRaw === "right" ? sdRaw : "both";
              const grid_v = Array.isArray(vo.grid_v) ? vo.grid_v.map((n) => Number(n)) : [];
              const dens = Array.isArray(vo.dens) ? vo.dens.map((n) => Number(n)) : [];
              const med = Number(vo.med ?? 0);
              const q1 = Number(vo.q1 ?? med);
              const q3 = Number(vo.q3 ?? med);
              const jitterPts: Array<[number, number]> = Array.isArray(vo.jitter_pts)
                ? vo.jitter_pts
                    .map((p) => parseTuple2(p))
                    .filter((p): p is [number, number] => p !== null)
                : [];
              return {
                uid: String(vo.uid ?? `vp_${vIdx}`),
                label: String(vo.label ?? `Group ${vIdx + 1}`),
                slot: typeof vo.slot === "number" && Number.isFinite(vo.slot) ? vo.slot : vIdx,
                side,
                n: Math.max(1, Number(vo.n ?? 1)),
                grid_v,
                dens,
                q1,
                med,
                q3,
                mean: Number(vo.mean ?? med),
                whislo: Number(vo.whislo ?? q1),
                whishi: Number(vo.whishi ?? q3),
                vmin: Number(vo.vmin ?? (grid_v[0] ?? q1)),
                vmax: Number(vo.vmax ?? (grid_v[grid_v.length - 1] ?? q3)),
                jitter_pts: jitterPts,
                color: typeof vo.color === "string" ? vo.color : null,
                icon_id: typeof vo.icon_id === "string" ? vo.icon_id : null,
              };
            })
          : [];
      const parseViolinFrame = (fr: unknown): ViolinplotFrame => {
        const fo = (fr && typeof fr === "object" ? fr : {}) as Record<string, unknown>;
        const vios = parseViolins(fo.violins);
        return {
          categories: Array.isArray(fo.categories)
            ? fo.categories.map((c) => String(c))
            : vios.map((v) => v.label),
          violins: vios,
        };
      };
      const violins = parseViolins(item.violins);
      const cellIcons = parseIconsRecord(item.icons);
      const split = Boolean(item.split ?? false);
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj, split ? "top" : false),
        kind: "violinplot",
        orientation,
        inner,
        points: Boolean(item.points ?? false),
        split,
        scale,
        gradient: Boolean(item.gradient ?? true),
        showmeans: Boolean(item.showmeans ?? false),
        sort,
        violin_width: Math.max(0.18, Math.min(0.95, Number(item.violin_width ?? 0.76))),
        linewidth: Math.max(0.8, Number(item.linewidth ?? 1.8)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.78))),
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        icons: cellIcons,
        categories: Array.isArray(item.categories)
          ? item.categories.map((c) => String(c))
          : violins.map((v) => v.label),
        violins,
        frames: Array.isArray(item.frames) ? item.frames.map(parseViolinFrame) : null,
      };
    }

    if (kind === "errorbar") {
      const categories = Array.isArray(item.categories)
        ? item.categories.map((c) => String(c))
        : null;
      const rawSeries = Array.isArray(item.series) ? item.series : [];
      const parseErrFrame = (fr: unknown): ErrorbarSeriesFrame => {
        const fo = (fr && typeof fr === "object" ? fr : {}) as Record<string, unknown>;
        return {
          categories: Array.isArray(fo.categories)
            ? fo.categories.map((c) => String(c))
            : null,
          x: Array.isArray(fo.x) ? fo.x.map((n) => Number(n)) : [],
          y: Array.isArray(fo.y) ? fo.y.map((n) => Number(n)) : [],
          xerr_lo: Array.isArray(fo.xerr_lo) ? fo.xerr_lo.map((n) => Number(n)) : undefined,
          xerr_hi: Array.isArray(fo.xerr_hi) ? fo.xerr_hi.map((n) => Number(n)) : undefined,
          yerr_lo: Array.isArray(fo.yerr_lo) ? fo.yerr_lo.map((n) => Number(n)) : undefined,
          yerr_hi: Array.isArray(fo.yerr_hi) ? fo.yerr_hi.map((n) => Number(n)) : undefined,
          sizes: Array.isArray(fo.sizes) ? fo.sizes.map((n) => Number(n)) : undefined,
          colors: Array.isArray(fo.colors)
            ? fo.colors.map((c) => (typeof c === "string" ? c : null))
            : undefined,
          markers: Array.isArray(fo.markers)
            ? fo.markers.map((m) => normalizeScatterMarker(m))
            : undefined,
        };
      };
      const series: ErrorbarSeriesSpec[] = rawSeries.map((sRaw) => {
        const s = (sRaw && typeof sRaw === "object" ? sRaw : {}) as Record<string, unknown>;
        const xs = Array.isArray(s.x) ? s.x.map((n) => Number(n)) : [];
        const ys = Array.isArray(s.y) ? s.y.map((n) => Number(n)) : [];
        const mkRaw = typeof s.marker === "string" ? s.marker.trim() : "circle";
        const defMk: ScatterMarkerId | "none" =
          mkRaw.toLowerCase() === "none" || mkRaw === ""
            ? "none"
            : normalizeScatterMarker(mkRaw);
        const lsRaw = String(s.linestyle ?? "solid").trim().toLowerCase();
        const linestyle: "solid" | "dashed" | "dotted" | "none" =
          lsRaw === "dashed" || lsRaw === "dotted" || lsRaw === "none"
            ? lsRaw
            : "solid";
        return {
          label: String(s.label ?? ""),
          x: xs,
          y: ys,
          xerr_lo: Array.isArray(s.xerr_lo)
            ? s.xerr_lo.map((n) => Number(n))
            : ys.map(() => 0),
          xerr_hi: Array.isArray(s.xerr_hi)
            ? s.xerr_hi.map((n) => Number(n))
            : ys.map(() => 0),
          yerr_lo: Array.isArray(s.yerr_lo)
            ? s.yerr_lo.map((n) => Number(n))
            : ys.map(() => 0),
          yerr_hi: Array.isArray(s.yerr_hi)
            ? s.yerr_hi.map((n) => Number(n))
            : ys.map(() => 0),
          sizes: Array.isArray(s.sizes)
            ? s.sizes.map((n) => Number(n))
            : ys.map(() => 6.5),
          colors: Array.isArray(s.colors)
            ? s.colors.map((c) => (typeof c === "string" ? c : null))
            : ys.map(() => null),
          markers: Array.isArray(s.markers)
            ? s.markers.map((m) => normalizeScatterMarker(m))
            : ys.map(() => (defMk === "none" ? "circle" : defMk)),
          color: typeof s.color === "string" ? s.color : null,
          marker: defMk,
          linestyle,
          linewidth: Math.max(0.5, Number(s.linewidth ?? 2)),
          elinewidth: Math.max(0.6, Number(s.elinewidth ?? 1.6)),
          capsize: Math.max(0, Number(s.capsize ?? 4.5)),
          band: Boolean(s.band ?? false),
          alpha: Math.max(0.05, Math.min(1, Number(s.alpha ?? 0.92))),
          frames: Array.isArray(s.frames) ? s.frames.map(parseErrFrame) : null,
        };
      });
      const cellIcons = parseIconsRecord(item.icons);
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "errorbar",
        categories,
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        icons: cellIcons,
        series,
      };
    }

    if (kind === "eventplot") {
      const orientRaw = String(item.orientation ?? "h").trim().toLowerCase();
      const orientation: BarOrientation =
        orientRaw === "v" || orientRaw === "vert" || orientRaw === "vertical"
          ? "v"
          : "h";
      const sortRaw = item.sort;
      const sort: BarSortOrder =
        sortRaw === true || sortRaw === "desc" || sortRaw === "descending"
          ? "desc"
          : sortRaw === "asc" || sortRaw === "ascending"
            ? "asc"
            : null;
      const parseLanes = (rawL: unknown): EventLaneItem[] =>
        Array.isArray(rawL)
          ? rawL.map((li, lIdx) => {
              const lo = (li && typeof li === "object" ? li : {}) as Record<string, unknown>;
              const positions = Array.isArray(lo.positions)
                ? lo.positions.map((n) => Number(n)).filter((n) => Number.isFinite(n))
                : [];
              const eventColors = Array.isArray(lo.event_colors)
                ? lo.event_colors.map((c) => (typeof c === "string" ? c : null))
                : null;
              return {
                uid: String(lo.uid ?? `ev_${lIdx}`),
                label: String(lo.label ?? `Lane ${lIdx + 1}`),
                slot: typeof lo.slot === "number" && Number.isFinite(lo.slot) ? lo.slot : lIdx,
                positions,
                event_colors: eventColors,
                linelength: Math.max(0.12, Math.min(0.96, Number(lo.linelength ?? 0.68))),
                color: typeof lo.color === "string" ? lo.color : null,
                icon_id: typeof lo.icon_id === "string" ? lo.icon_id : null,
              };
            })
          : [];
      const parseEventFrame = (fr: unknown): EventplotFrame => {
        const fo = (fr && typeof fr === "object" ? fr : {}) as Record<string, unknown>;
        const lns = parseLanes(fo.lanes);
        return {
          categories: Array.isArray(fo.categories)
            ? fo.categories.map((c) => String(c))
            : lns.map((l) => l.label),
          lanes: lns,
          rate_x: Array.isArray(fo.rate_x) ? fo.rate_x.map((n) => Number(n)) : [],
          rate_y: Array.isArray(fo.rate_y) ? fo.rate_y.map((n) => Number(n)) : [],
        };
      };
      const lanes = parseLanes(item.lanes);
      const cellIcons = parseIconsRecord(item.icons);
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "eventplot",
        orientation,
        track: Boolean(item.track ?? true),
        rate: Boolean(item.rate ?? false),
        sort,
        linewidth: Math.max(0.8, Number(item.linewidth ?? 2.2)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.9))),
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        icons: cellIcons,
        categories: Array.isArray(item.categories)
          ? item.categories.map((c) => String(c))
          : lanes.map((l) => l.label),
        lanes,
        rate_x: Array.isArray(item.rate_x) ? item.rate_x.map((n) => Number(n)) : [],
        rate_y: Array.isArray(item.rate_y) ? item.rate_y.map((n) => Number(n)) : [],
        frames: Array.isArray(item.frames) ? item.frames.map(parseEventFrame) : null,
      };
    }

    if (kind === "ecdf") {
      const modeRaw = String(item.mode ?? "step").trim().toLowerCase();
      const mode: EcdfMode =
        modeRaw === "segments" ||
        modeRaw === "points" ||
        modeRaw === "horizontals" ||
        modeRaw === "cadlag"
          ? "segments"
          : "step";
      const statRaw = String(item.stat ?? "proportion").trim().toLowerCase();
      const stat: EcdfStat =
        statRaw === "percent" ? "percent" : statRaw === "count" ? "count" : "proportion";
      const orientRaw = String(item.orientation ?? "v").trim().toLowerCase();
      const orientation: BarOrientation =
        orientRaw === "h" || orientRaw === "horiz" || orientRaw === "horizontal"
          ? "h"
          : "v";
      const parseEcdfSeriesList = (rawS: unknown): EcdfSeriesSpec[] =>
        Array.isArray(rawS)
          ? rawS.map((si, sIdx) => {
              const so = (si && typeof si === "object" ? si : {}) as Record<string, unknown>;
              const xs = Array.isArray(so.x) ? so.x.map((n) => Number(n)) : [];
              const ys = Array.isArray(so.y) ? so.y.map((n) => Number(n)) : [];
              const lsRaw = String(so.linestyle ?? "solid").trim().toLowerCase();
              const linestyle: "solid" | "dashed" | "dotted" =
                lsRaw === "dashed" || lsRaw === "dotted" ? lsRaw : "solid";
              return {
                label: String(so.label ?? `Series ${sIdx + 1}`),
                n: Math.max(xs.length, Number(so.n ?? xs.length)),
                x: xs,
                y: ys,
                counts: Array.isArray(so.counts)
                  ? so.counts.map((n) => Number(n))
                  : xs.map((_, k) => k + 1),
                base_val: Number(so.base_val ?? 0),
                base_ci_lo: parseOptFiniteNumber(so.base_ci_lo),
                base_ci_hi: parseOptFiniteNumber(so.base_ci_hi),
                ci_lo: Array.isArray(so.ci_lo) ? so.ci_lo.map((n) => Number(n)) : null,
                ci_hi: Array.isArray(so.ci_hi) ? so.ci_hi.map((n) => Number(n)) : null,
                med_x: Number(so.med_x ?? xs[Math.floor(xs.length / 2)] ?? 0),
                color: typeof so.color === "string" ? so.color : null,
                linestyle,
                icon_id: typeof so.icon_id === "string" ? so.icon_id : null,
              };
            })
          : [];
      const series = parseEcdfSeriesList(item.series);
      const cellIcons = parseIconsRecord(item.icons);
      return {
        ...parseAxis2DBaseFields(
          item,
          idx,
          styleObj,
          series.length > 1 ? "top" : "none",
        ),
        kind: "ecdf",
        mode,
        complementary: Boolean(item.complementary ?? false),
        stat,
        ci: parseOptFiniteNumber(item.ci),
        fill: Boolean(item.fill ?? false),
        fill_alpha: Math.max(0, Math.min(1, Number(item.fill_alpha ?? 0.14))),
        open_rings: Boolean(item.open_rings ?? false),
        orientation,
        linewidth: Math.max(0.8, Number(item.linewidth ?? 2.3)),
        marker_size: Math.max(1.8, Number(item.marker_size ?? 4.4)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.94))),
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        icons: cellIcons,
        series,
        frames: Array.isArray(item.frames) ? item.frames.map(parseEcdfSeriesList) : null,
      };
    }

    if (kind === "pie") {
      const lblRaw = item.show_labels;
      let showLabels: PieLabelMode = "percent";
      if (lblRaw === false || lblRaw === null) {
        showLabels = "none";
      } else if (typeof lblRaw === "string") {
        const sl = lblRaw.trim().toLowerCase();
        if (sl === "none" || sl === "off" || sl === "false" || sl === "") {
          showLabels = "none";
        } else if (sl === "value" || sl === "val" || sl === "values") {
          showLabels = "value";
        } else if (sl === "label" || sl === "labels" || sl === "name") {
          showLabels = "label";
        } else if (sl === "label_percent" || sl === "all" || sl === "both") {
          showLabels = "label_percent";
        }
      }

      const legRaw = item.legend;
      let legend: PieLegendPosition = "right";
      if (legRaw === false || legRaw === null) {
        legend = "none";
      } else if (typeof legRaw === "string") {
        const lg = legRaw.trim().toLowerCase();
        if (lg === "bottom" || lg === "top" || lg === "none") legend = lg;
        else if (lg === "false") legend = "none";
      }

      const sortRaw = item.sort;
      const sort: BarSortOrder =
        sortRaw === true || sortRaw === "desc" || sortRaw === "descending"
          ? "desc"
          : sortRaw === "asc" || sortRaw === "ascending"
            ? "asc"
            : null;

      const startAngle = Number(item.start_angle ?? 90);
      const clockwise = Boolean(item.clockwise ?? true);
      const parseSlices = (rawS: unknown): PieSliceItem[] => {
        if (!Array.isArray(rawS)) return [];
        const rawObjs = rawS.map((si, sIdx) => {
          const so = (si && typeof si === "object" ? si : {}) as Record<
            string,
            unknown
          >;
          const val = Math.max(0, Number(so.value ?? 0));
          return {
            uid: String(so.uid ?? `pie_${sIdx}`),
            label: String(so.label ?? `Slice ${sIdx + 1}`),
            slot:
              typeof so.slot === "number" && Number.isFinite(so.slot)
                ? so.slot
                : sIdx,
            value: Number.isFinite(val) ? val : 0,
            rawShare:
              typeof so.share === "number" && Number.isFinite(so.share)
                ? so.share
                : null,
            rawStart:
              typeof so.start_deg === "number" && Number.isFinite(so.start_deg)
                ? so.start_deg
                : null,
            rawEnd:
              typeof so.end_deg === "number" && Number.isFinite(so.end_deg)
                ? so.end_deg
                : null,
            explode: Math.max(0, Math.min(0.35, Number(so.explode ?? 0))),
            color: typeof so.color === "string" ? so.color : null,
            icon_id: typeof so.icon_id === "string" ? so.icon_id : null,
          };
        });
        const sumV = rawObjs.reduce((acc, r) => acc + r.value, 0);
        const dir = clockwise ? -1 : 1;
        let curD = startAngle;
        return rawObjs.map((r) => {
          const share =
            r.rawShare ??
            (sumV > 1e-12 ? r.value / sumV : 1 / Math.max(1, rawObjs.length));
          const sDeg = r.rawStart ?? curD;
          const eDeg = r.rawEnd ?? sDeg + 360 * share * dir;
          curD = eDeg;
          return {
            uid: r.uid,
            label: r.label,
            slot: r.slot,
            value: r.value,
            share,
            start_deg: sDeg,
            end_deg: eDeg,
            explode: r.explode,
            color: r.color,
            icon_id: r.icon_id,
          };
        });
      };

      const parsePieFrame = (fr: unknown): PieFrame => {
        const fo = (fr && typeof fr === "object" ? fr : {}) as Record<
          string,
          unknown
        >;
        const sls = parseSlices(fo.slices);
        const sumS = sls.reduce((acc, s) => acc + s.value, 0);
        return {
          total:
            typeof fo.total === "number" && Number.isFinite(fo.total)
              ? fo.total
              : sumS,
          slices: sls,
        };
      };

      const slices = parseSlices(item.slices);
      const sumSlices = slices.reduce((acc, s) => acc + s.value, 0);
      const cellIcons = parseIconsRecord(item.icons);
      const cvRaw = item.center_value;
      const centerValue: string | boolean | null =
        typeof cvRaw === "string" || typeof cvRaw === "boolean" ? cvRaw : null;

      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "pie",
        inner_radius: Math.max(0, Math.min(0.88, Number(item.inner_radius ?? 0))),
        start_angle: startAngle,
        clockwise,
        pad_angle: Math.max(0, Math.min(12, Number(item.pad_angle ?? 1.8))),
        corner_radius: Math.max(0, Math.min(18, Number(item.corner_radius ?? 5))),
        gradient: Boolean(item.gradient ?? true),
        linewidth: Math.max(0.5, Number(item.linewidth ?? 1.8)),
        show_labels: showLabels,
        callout: Boolean(item.callout ?? false),
        center_label:
          typeof item.center_label === "string" ? item.center_label : null,
        center_value: centerValue,
        legend,
        sort,
        transition_duration: Math.max(
          0.05,
          Number(item.transition_duration ?? 0.45),
        ),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.88))),
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        icons: cellIcons,
        total:
          typeof item.total === "number" && Number.isFinite(item.total)
            ? item.total
            : sumSlices,
        slices,
        frames: Array.isArray(item.frames) ? item.frames.map(parsePieFrame) : null,
      };
    }

    if (kind === "geomap") {
      const scope: GeomapScope = item.scope === "local" ? "local" : "global";
      const rawStyle = String(item.map_style ?? "").toLowerCase();
      const mapStyle: GeomapStyle =
        rawStyle === "realistic" ||
        rawStyle === "streets" ||
        rawStyle === "buildings" ||
        rawStyle === "lowpoly"
          ? rawStyle
          : scope === "local"
            ? "streets"
            : "lowpoly";

      const rawBbox = Array.isArray(item.bbox) ? item.bbox : [];
      const bbox: [number, number, number, number] =
        rawBbox.length === 4
          ? [
              Number(rawBbox[0]),
              Number(rawBbox[1]),
              Number(rawBbox[2]),
              Number(rawBbox[3]),
            ]
          : [34.8, -11.5, 70.5, 35.0];

      const parseCoordPairs = (arr: unknown): Array<[number, number]> =>
        Array.isArray(arr)
          ? arr
              .filter((p) => Array.isArray(p) && p.length >= 2)
              .map((p) => [Number((p as unknown[])[0]), Number((p as unknown[])[1])])
          : [];

      const countries: GeomapCountryItem[] = Array.isArray(item.countries)
        ? item.countries.map((cRaw) => {
            const co =
              cRaw && typeof cRaw === "object"
                ? (cRaw as Record<string, unknown>)
                : {};
            const cent = Array.isArray(co.centroid) ? co.centroid : [0, 0];
            const rings = Array.isArray(co.rings)
              ? co.rings.map((rg) => parseCoordPairs(rg))
              : [];
            const facets: GeomapFacetItem[][] | undefined = Array.isArray(
              co.facets,
            )
              ? co.facets.map((ringFacets) =>
                  Array.isArray(ringFacets)
                    ? ringFacets
                        .filter((fc) => Array.isArray(fc) && fc.length >= 4)
                        .map((fc) => {
                          const fArr = fc as unknown[];
                          const p0 = fArr[0] as number[];
                          const p1 = fArr[1] as number[];
                          const p2 = fArr[2] as number[];
                          return [
                            [Number(p0[0]), Number(p0[1])],
                            [Number(p1[0]), Number(p1[1])],
                            [Number(p2[0]), Number(p2[1])],
                            Number(fArr[3]),
                          ] as GeomapFacetItem;
                        })
                    : [],
                )
              : undefined;
            return {
              iso2: String(co.iso2 ?? ""),
              iso3: String(co.iso3 ?? ""),
              name: String(co.name ?? ""),
              centroid: [Number(cent[0] ?? 0), Number(cent[1] ?? 0)],
              value:
                typeof co.value === "number" && Number.isFinite(co.value)
                  ? co.value
                  : null,
              fill: typeof co.fill === "string" ? co.fill : null,
              rings,
              ...(facets ? { facets } : {}),
            };
          })
        : [];

      const roads: GeomapRoadItem[] = Array.isArray(item.roads)
        ? item.roads.map((rRaw) => {
            const ro =
              rRaw && typeof rRaw === "object"
                ? (rRaw as Record<string, unknown>)
                : {};
            return {
              name: String(ro.name ?? ""),
              tier: String(ro.tier ?? "residential"),
              coords: parseCoordPairs(ro.coords),
            };
          })
        : [];

      const buildings: GeomapBuildingItem[] = Array.isArray(item.buildings)
        ? item.buildings.map((bRaw) => {
            const bo =
              bRaw && typeof bRaw === "object"
                ? (bRaw as Record<string, unknown>)
                : {};
            return {
              name: String(bo.name ?? ""),
              height: Number(bo.height ?? 12),
              coords: parseCoordPairs(bo.coords),
            };
          })
        : [];

      const parks = Array.isArray(item.parks)
        ? item.parks.map((pk) => parseCoordPairs(pk))
        : [];
      const water = Array.isArray(item.water)
        ? item.water.map((wt) => parseCoordPairs(wt))
        : [];

      const pins: GeomapPinItem[] = Array.isArray(item.pins)
        ? item.pins.map((pRaw, pIdx) => {
            const po =
              pRaw && typeof pRaw === "object"
                ? (pRaw as Record<string, unknown>)
                : {};
            const bStr = String(po.bubble ?? "hover").toLowerCase();
            const bubble: GeomapBubbleMode =
              bStr === "always" || bStr === "click" || bStr === "none"
                ? bStr
                : "hover";
            return {
              uid: String(po.uid ?? `pin_${pIdx}`),
              lat: Number(po.lat ?? 0),
              lon: Number(po.lon ?? 0),
              label: String(po.label ?? ""),
              description: String(po.description ?? ""),
              category: String(po.category ?? ""),
              address: String(po.address ?? ""),
              rating:
                typeof po.rating === "number" && Number.isFinite(po.rating)
                  ? po.rating
                  : null,
              review_count:
                typeof po.review_count === "number" &&
                Number.isFinite(po.review_count)
                  ? po.review_count
                  : null,
              hours: String(po.hours ?? ""),
              website: String(po.website ?? ""),
              phone: String(po.phone ?? ""),
              color: typeof po.color === "string" ? po.color : null,
              size: Math.max(0.3, Number(po.size ?? 1)),
              icon_id: typeof po.icon_id === "string" ? po.icon_id : null,
              radius_m:
                typeof po.radius_m === "number" && po.radius_m > 0
                  ? po.radius_m
                  : null,
              bubble,
            };
          })
        : [];

      const routes: GeomapRouteItem[] = Array.isArray(item.routes)
        ? item.routes.map((rtRaw, rIdx) => {
            const ro =
              rtRaw && typeof rtRaw === "object"
                ? (rtRaw as Record<string, unknown>)
                : {};
            return {
              uid: String(ro.uid ?? `rt_${rIdx}`),
              label: String(ro.label ?? `Route ${rIdx + 1}`),
              mode: String(ro.mode ?? "driving"),
              distance_km: Number(ro.distance_km ?? 0),
              duration_min: Number(ro.duration_min ?? 0),
              color: String(ro.color ?? "#38bdf8"),
              linewidth: Math.max(1, Number(ro.linewidth ?? 3.2)),
              animate: Boolean(ro.animate ?? false),
              progress: Math.max(0, Math.min(1, Number(ro.progress ?? 1))),
              coords: parseCoordPairs(ro.coords),
              frames: Array.isArray(ro.frames)
                ? ro.frames.map((n) => Number(n))
                : null,
            };
          })
        : [];

      const arcs: GeomapArcItem[] = Array.isArray(item.arcs)
        ? item.arcs.map((aRaw, aIdx) => {
            const ao =
              aRaw && typeof aRaw === "object"
                ? (aRaw as Record<string, unknown>)
                : {};
            const sArr = Array.isArray(ao.src) ? ao.src : [0, 0];
            const dArr = Array.isArray(ao.dst) ? ao.dst : [0, 0];
            return {
              uid: String(ao.uid ?? `arc_${aIdx}`),
              src: [Number(sArr[0] ?? 0), Number(sArr[1] ?? 0)],
              dst: [Number(dArr[0] ?? 0), Number(dArr[1] ?? 0)],
              label: String(ao.label ?? ""),
              distance_km: Number(ao.distance_km ?? 0),
              color: String(ao.color ?? "#f59e0b"),
              linewidth: Math.max(1, Number(ao.linewidth ?? 2.2)),
              curvature: Number(ao.curvature ?? 0.24),
              dashed: Boolean(ao.dashed ?? true),
            };
          })
        : [];

      const vmStr = String(item.value_mode ?? "none");
      const valueMode: "none" | "heatmap" | "categorical" =
        vmStr === "heatmap" || vmStr === "categorical" ? vmStr : "none";

      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "geomap",
        scope,
        map_style: mapStyle,
        region: String(item.region ?? "world"),
        bbox,
        value_mode: valueMode,
        cmap: String(item.cmap ?? "viridis"),
        colorbar: Boolean(item.colorbar ?? false),
        colorbar_label: String(item.colorbar_label ?? ""),
        vmin: Number(item.vmin ?? 0),
        vmax: Number(item.vmax ?? 1),
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        scale_bar: Boolean(item.scale_bar ?? true),
        graticule: Boolean(item.graticule ?? true),
        icons: parseIconsRecord(item.icons),
        countries,
        roads,
        buildings,
        parks,
        water,
        pins,
        routes,
        arcs,
      };
    }

    if (kind === "image") {
      const imgW = Math.max(1, Math.round(Number(item.img_width ?? 16)));
      const imgH = Math.max(1, Math.round(Number(item.img_height ?? 16)));
      const interpRaw = String(item.interpolation ?? "nearest").toLowerCase();
      const interpolation: "nearest" | "bilinear" =
        interpRaw === "bilinear" || interpRaw === "smooth" ? "bilinear" : "nearest";
      const aspectRaw = String(item.aspect ?? "equal").toLowerCase();
      const aspect: "equal" | "auto" = aspectRaw === "auto" ? "auto" : "equal";
      const srcKind: "rgba" | "scalar" =
        item.source_kind === "scalar" ? "scalar" : "rgba";

      const parseScalarGrid = (rawG: unknown): number[][] | null => {
        if (!Array.isArray(rawG)) return null;
        return rawG.map((row) =>
          Array.isArray(row) ? row.map((v) => Number(v ?? 0)) : [],
        );
      };

      const loupes: ImageLoupeSpec[] = Array.isArray(item.loupes)
        ? item.loupes.map((lpRaw, lIdx) => {
            const lo =
              lpRaw && typeof lpRaw === "object"
                ? (lpRaw as Record<string, unknown>)
                : {};
            const mStr = String(lo.mode ?? "fixed").toLowerCase();
            const mode: ImageLoupeMode =
              mStr === "dynamic" || mStr === "follow" ? mStr : "fixed";
            const minDim = Math.max(2, Math.min(imgW, imgH));
            let sVal = Number(lo.size ?? Math.round(minDim * 0.16));
            if (sVal > 0 && sVal <= 1 && minDim >= 8) {
              sVal = sVal * minDim;
            }
            const size = Math.max(2, Math.min(minDim, sVal));
            const zoom = Math.max(1, Number(lo.zoom ?? 4));
            let rawX = Number(lo.x ?? imgW * 0.5);
            let rawY = Number(lo.y ?? imgH * 0.5);
            if (
              lo.x !== undefined &&
              lo.y !== undefined &&
              imgW >= 8 &&
              imgH >= 8 &&
              rawX >= 0 &&
              rawX <= 1 &&
              rawY >= 0 &&
              rawY <= 1 &&
              !(rawX === 0 && rawY === 0) &&
              (!Number.isInteger(rawX) || !Number.isInteger(rawY))
            ) {
              rawX = rawX * imgW;
              rawY = rawY * imgH;
            }
            const clampedX = Math.max(0, Math.min(imgW, rawX));
            const clampedY = Math.max(0, Math.min(imgH, rawY));
            let inset: ImageLoupeInset = null;
            if (typeof lo.inset === "string") {
              const ins = lo.inset.toLowerCase();
              if (
                ins === "top-right" ||
                ins === "top-left" ||
                ins === "bottom-right" ||
                ins === "bottom-left"
              ) {
                inset = ins;
              }
            } else if (Array.isArray(lo.inset) && lo.inset.length >= 2) {
              let ix0 = Number(lo.inset[0]);
              let iy0 = Number(lo.inset[1]);
              if (imgW >= 8 && imgH >= 8 && ix0 > 0 && ix0 <= 1 && iy0 > 0 && iy0 <= 1) {
                ix0 *= imgW;
                iy0 *= imgH;
              }
              inset = [
                Math.max(0, Math.min(imgW, ix0)),
                Math.max(0, Math.min(imgH, iy0)),
              ];
            }
            return {
              uid: String(lo.uid ?? `lp_${lIdx}`),
              mode,
              x: clampedX,
              y: clampedY,
              size,
              zoom,
              lens_size: Number(lo.lens_size ?? size * zoom),
              inset,
              color: typeof lo.color === "string" ? lo.color : null,
              pixel_grid: Boolean(lo.pixel_grid ?? true),
            };
          })
        : [];

      const cLabelsRaw = Array.isArray(item.compare_labels)
        ? item.compare_labels
        : ["Before", "After"];
      const compareLabels: [string, string] = [
        String(cLabelsRaw[0] ?? "Before"),
        String(cLabelsRaw[1] ?? "After"),
      ];

      const frames: ImageFrameSpec[] | null = Array.isArray(item.frames)
        ? item.frames.map((frRaw) => {
            const fo =
              frRaw && typeof frRaw === "object"
                ? (frRaw as Record<string, unknown>)
                : {};
            return {
              data_url: String(fo.data_url ?? ""),
              img_width: Math.max(1, Number(fo.img_width ?? imgW)),
              img_height: Math.max(1, Number(fo.img_height ?? imgH)),
              vmin: Number(fo.vmin ?? 0),
              vmax: Number(fo.vmax ?? 1),
              scalar_grid: parseScalarGrid(fo.scalar_grid),
            };
          })
        : null;

      return {
        ...parseField2DBaseFields(
          {
            ...item,
            allow_3d: item.allow_3d ?? false,
            colorbar: item.colorbar ?? (srcKind === "scalar"),
          },
          idx,
          styleObj,
        ),
        kind: "image",
        source_kind: srcKind,
        data_url: String(item.data_url ?? ""),
        img_width: imgW,
        img_height: imgH,
        interpolation,
        aspect,
        axes: Boolean(item.axes ?? (srcKind === "scalar")),
        scalar_grid: parseScalarGrid(item.scalar_grid),
        loupes,
        compare_data_url:
          typeof item.compare_data_url === "string" && item.compare_data_url.length > 0
            ? item.compare_data_url
            : null,
        compare_pos: Math.max(0.02, Math.min(0.98, Number(item.compare_pos ?? 0.5))),
        compare_labels: compareLabels,
        caption: String(item.caption ?? item.credit ?? "").trim(),
        frames,
      };
    }

    if (kind === "radar") {
      const parseRadarAxes = (rawA: unknown): RadarAxisSpec[] => {
        if (!Array.isArray(rawA)) return [];
        return rawA.map((aRaw, aIdx) => {
          const ao =
            aRaw && typeof aRaw === "object"
              ? (aRaw as Record<string, unknown>)
              : {};
          return {
            uid: String(ao.uid ?? `rax_${aIdx}`),
            label: String(ao.label ?? `Axis ${aIdx + 1}`),
            slot: typeof ao.slot === "number" && Number.isFinite(ao.slot) ? ao.slot : aIdx,
            rmin: Number(ao.rmin ?? 0),
            rmax: Number(ao.rmax ?? 100),
            unit: String(ao.unit ?? ""),
            icon_id: typeof ao.icon_id === "string" ? ao.icon_id : null,
          };
        });
      };

      const parseRadarSeries = (rawS: unknown): RadarSeriesSpec[] => {
        if (!Array.isArray(rawS)) return [];
        return rawS.map((sRaw, sIdx) => {
          const so =
            sRaw && typeof sRaw === "object"
              ? (sRaw as Record<string, unknown>)
              : {};
          const ls = String(so.linestyle ?? "solid").toLowerCase();
          return {
            uid: String(so.uid ?? `rs_${sIdx}`),
            label: String(so.label ?? ""),
            values: Array.isArray(so.values) ? so.values.map((n) => Number(n)) : [],
            norms: Array.isArray(so.norms) ? so.norms.map((n) => Number(n)) : [],
            color: String(so.color ?? "#38bdf8"),
            fill: Boolean(so.fill ?? true),
            fill_alpha: Math.max(0, Math.min(1, Number(so.fill_alpha ?? 0.22))),
            linewidth: Math.max(0.6, Number(so.linewidth ?? 2.3)),
            linestyle: ls === "dashed" || ls === "dotted" ? ls : "solid",
            marker: String(so.marker ?? "circle").toLowerCase(),
            marker_size: Math.max(0, Number(so.marker_size ?? 4.6)),
            alpha: Math.max(0.05, Math.min(1, Number(so.alpha ?? 0.94))),
          };
        });
      };

      const parseRadarThresholds = (rawT: unknown): RadarThresholdSpec[] => {
        if (!Array.isArray(rawT)) return [];
        return rawT.map((tRaw, tIdx) => {
          const to =
            tRaw && typeof tRaw === "object"
              ? (tRaw as Record<string, unknown>)
              : {};
          const ls = String(to.linestyle ?? "dashed").toLowerCase();
          return {
            uid: String(to.uid ?? `rth_${tIdx}`),
            label: String(to.label ?? ""),
            values: Array.isArray(to.values) ? to.values.map((n) => Number(n)) : [],
            norms: Array.isArray(to.norms) ? to.norms.map((n) => Number(n)) : [],
            color: String(to.color ?? "#f59e0b"),
            linestyle: ls === "solid" || ls === "dotted" ? ls : "dashed",
            linewidth: Math.max(0.6, Number(to.linewidth ?? 1.8)),
            fill: Boolean(to.fill ?? false),
            fill_alpha: Math.max(0, Math.min(1, Number(to.fill_alpha ?? 0.1))),
            alpha: Math.max(0.05, Math.min(1, Number(to.alpha ?? 0.92))),
          };
        });
      };

      const gsRaw = String(item.grid_shape ?? "polygon").toLowerCase();
      const gridShape: RadarGridShape = gsRaw === "circle" ? "circle" : "polygon";
      const cvRaw = String(item.curve ?? "linear").toLowerCase();
      const curve: RadarCurveMode = cvRaw === "smooth" ? "smooth" : "linear";
      const legRaw = String(item.legend ?? "none").toLowerCase();
      const legend: RadarLegendPosition =
        legRaw === "top" || legRaw === "bottom" || legRaw === "right"
          ? legRaw
          : "none";

      const frames: RadarFrameSpec[] | null = Array.isArray(item.frames)
        ? item.frames.map((frRaw) => {
            const fo =
              frRaw && typeof frRaw === "object"
                ? (frRaw as Record<string, unknown>)
                : {};
            return {
              axes: parseRadarAxes(fo.axes),
              series: parseRadarSeries(fo.series),
              ring_ticks: Array.isArray(fo.ring_ticks)
                ? fo.ring_ticks.map((n) => Number(n))
                : [],
            };
          })
        : null;

      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "radar",
        start_angle: Number(item.start_angle ?? 90),
        clockwise: Boolean(item.clockwise ?? true),
        grid_shape: gridShape,
        curve,
        levels: Math.max(2, Math.min(10, Math.round(Number(item.levels ?? 4)))),
        show_values: Boolean(item.show_values ?? false),
        show_ticks: Boolean(item.show_ticks ?? true),
        legend,
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        rmin: Number(item.rmin ?? 0),
        rmax: Number(item.rmax ?? 100),
        ring_ticks: Array.isArray(item.ring_ticks)
          ? item.ring_ticks.map((n) => Number(n))
          : [],
        heterogeneous_ranges: Boolean(item.heterogeneous_ranges ?? false),
        icons: parseIconsRecord(item.icons),
        axes: parseRadarAxes(item.axes),
        series: parseRadarSeries(item.series),
        thresholds: parseRadarThresholds(item.thresholds),
        frames,
      };
    }

    if (kind === "node_graph") {
      const layStr = String(item.layout ?? "layered").toLowerCase();
      const layout: NodeGraphLayout =
        layStr === "force" || layStr === "circular" || layStr === "manual"
          ? layStr
          : "layered";
      const dirStr = String(item.direction ?? "LR").toUpperCase();
      const direction: NodeGraphDirection =
        dirStr === "RL" || dirStr === "TB" || dirStr === "BT" ? dirStr : "LR";
      const defShape: NodeGraphShape =
        String(item.node_shape ?? "card").toLowerCase() === "circle"
          ? "circle"
          : "card";

      const nodes: NodeGraphNodeSpec[] = Array.isArray(item.nodes)
        ? item.nodes.map((nRaw, nIdx) => {
            const no =
              nRaw && typeof nRaw === "object"
                ? (nRaw as Record<string, unknown>)
                : {};
            const shRaw = String(no.shape ?? defShape).toLowerCase();
            const rawDet =
              no.details && typeof no.details === "object"
                ? (no.details as Record<string, unknown>)
                : {};
            const details: Record<string, string> = {};
            for (const [dk, dv] of Object.entries(rawDet)) {
              details[dk] = String(dv ?? "");
            }
            return {
              id: String(no.id ?? `n_${nIdx}`),
              label: String(no.label ?? no.id ?? `Node ${nIdx + 1}`),
              subtitle: String(no.subtitle ?? ""),
              x: Number(no.x ?? 0.5),
              y: Number(no.y ?? 0.5),
              shape: shRaw === "circle" ? "circle" : "card",
              status: typeof no.status === "string" ? no.status : null,
              status_color:
                typeof no.status_color === "string" ? no.status_color : null,
              zone: typeof no.zone === "string" ? no.zone : null,
              color: String(no.color ?? "#38bdf8"),
              icon_id: typeof no.icon_id === "string" ? no.icon_id : null,
              link: typeof no.link === "string" && no.link.trim() ? no.link.trim() : null,
              details,
            };
          })
        : [];

      const edges: NodeGraphEdgeSpec[] = Array.isArray(item.edges)
        ? item.edges.map((eRaw, eIdx) => {
            const eo =
              eRaw && typeof eRaw === "object"
                ? (eRaw as Record<string, unknown>)
                : {};
            const ls = String(eo.linestyle ?? "solid").toLowerCase();
            return {
              uid: String(eo.uid ?? `ed_${eIdx}`),
              source: String(eo.source ?? ""),
              target: String(eo.target ?? ""),
              label: String(eo.label ?? ""),
              color: String(eo.color ?? "#64748b"),
              linestyle: ls === "dashed" || ls === "dotted" ? ls : "solid",
              linewidth: Math.max(0.8, Number(eo.linewidth ?? 2)),
              directed: Boolean(eo.directed ?? item.directed ?? true),
              bidirectional: Boolean(eo.bidirectional ?? false),
              animate: Boolean(eo.animate ?? false),
              curvature: Number(eo.curvature ?? 0),
            };
          })
        : [];

      const zones: NodeGraphZoneSpec[] = Array.isArray(item.zones)
        ? item.zones.map((zRaw, zIdx) => {
            const zo =
              zRaw && typeof zRaw === "object"
                ? (zRaw as Record<string, unknown>)
                : {};
            return {
              id: String(zo.id ?? `z_${zIdx}`),
              label: String(zo.label ?? zo.id ?? `Zone ${zIdx + 1}`),
              color: String(zo.color ?? "#38bdf8"),
              node_ids: Array.isArray(zo.node_ids)
                ? zo.node_ids.map((v) => String(v))
                : [],
            };
          })
        : [];

      let walk: GraphWalkSpec | null = null;
      if (item.walk && typeof item.walk === "object") {
        const wRaw = item.walk as Record<string, unknown>;
        const rawSteps = Array.isArray(wRaw.steps) ? wRaw.steps : [];
        const steps: GraphWalkStepSpec[] = rawSteps.map((sRaw) => {
          const sr =
            sRaw && typeof sRaw === "object"
              ? (sRaw as Record<string, unknown>)
              : {};
          const distMap: Record<string, number> = {};
          if (sr.distances && typeof sr.distances === "object") {
            for (const [dk, dv] of Object.entries(
              sr.distances as Record<string, unknown>,
            )) {
              const nv = Number(dv);
              if (Number.isFinite(nv)) distMap[dk] = nv;
            }
          }
          return {
            active_node:
              typeof sr.active_node === "string" ? sr.active_node : null,
            from_node: typeof sr.from_node === "string" ? sr.from_node : null,
            to_node: typeof sr.to_node === "string" ? sr.to_node : null,
            visited: Array.isArray(sr.visited)
              ? sr.visited.map((v) => String(v))
              : [],
            frontier: Array.isArray(sr.frontier)
              ? sr.frontier.map((v) => String(v))
              : [],
            distances: distMap,
            path: Array.isArray(sr.path) ? sr.path.map((v) => String(v)) : [],
            caption: String(sr.caption ?? ""),
          };
        });
        walk = {
          algorithm: String(wRaw.algorithm ?? "walk"),
          steps,
          path: Array.isArray(wRaw.path)
            ? wRaw.path.map((v) => String(v))
            : [],
          speed: Math.max(0.15, Number(wRaw.speed ?? 1.0)),
        };
      }

      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "node_graph",
        layout,
        direction,
        node_shape: defShape,
        directed: Boolean(item.directed ?? true),
        draggable: Boolean(item.draggable ?? true),
        icons: parseIconsRecord(item.icons),
        nodes,
        edges,
        zones,
        packet_phase: Number(item.packet_phase ?? 0.35),
        walk,
        walk_time: Number(item.walk_time ?? 0),
      };
    }

    if (kind === "colormesh") {
      const parseNumGrid = (raw: unknown): number[][] | null => {
        if (!Array.isArray(raw)) return null;
        return raw.map((row) =>
          Array.isArray(row) ? row.map((v) => Number(v)) : [],
        );
      };
      const parseValGrid = (raw: unknown): Array<Array<number | null>> => {
        if (!Array.isArray(raw)) return [];
        return raw.map((row) =>
          Array.isArray(row)
            ? row.map((v) =>
                v === null || v === undefined || !Number.isFinite(Number(v))
                  ? null
                  : Number(v),
              )
            : [],
        );
      };
      const parseFrame = (frRaw: Record<string, unknown>): ColormeshFrame => {
        const mt =
          String(frRaw.mesh_type ?? "rectilinear").toLowerCase() === "curvilinear"
            ? "curvilinear"
            : "rectilinear";
        const sh =
          String(frRaw.shading ?? "flat").toLowerCase() === "gouraud"
            ? "gouraud"
            : "flat";
        const xd = parseTuple2(frRaw.x_domain) ?? [0, 1];
        const yd = parseTuple2(frRaw.y_domain) ?? [0, 1];
        return {
          mesh_type: mt,
          shading: sh,
          x_edges: Array.isArray(frRaw.x_edges)
            ? frRaw.x_edges.map((v) => Number(v))
            : null,
          y_edges: Array.isArray(frRaw.y_edges)
            ? frRaw.y_edges.map((v) => Number(v))
            : null,
          x_grid: parseNumGrid(frRaw.x_grid),
          y_grid: parseNumGrid(frRaw.y_grid),
          values: parseValGrid(frRaw.values),
          x_domain: xd,
          y_domain: yd,
          vmin: Number(frRaw.vmin ?? 0),
          vmax: Number(frRaw.vmax ?? 1),
        };
      };
      const baseFr = parseFrame(item);
      const frames: ColormeshFrame[] | null = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseFrame(f))
        : null;
      const annRaw = item.annotate;
      const annotate: boolean | string =
        typeof annRaw === "string" ? annRaw : Boolean(annRaw);
      return {
        ...parseField2DBaseFields(item, idx, styleObj),
        kind: "colormesh",
        mesh_type: baseFr.mesh_type,
        shading: baseFr.shading,
        x_edges: baseFr.x_edges,
        y_edges: baseFr.y_edges,
        x_grid: baseFr.x_grid,
        y_grid: baseFr.y_grid,
        values: baseFr.values,
        x_domain: baseFr.x_domain,
        y_domain: baseFr.y_domain,
        vmin: baseFr.vmin,
        vmax: baseFr.vmax,
        edgecolors: typeof item.edgecolors === "string" ? item.edgecolors : null,
        linewidth: Math.max(0.2, Number(item.linewidth ?? 0.8)),
        alpha: Math.max(0.05, Math.min(1, Number(item.alpha ?? 1))),
        annotate,
        xticklabels: Array.isArray(item.xticklabels)
          ? item.xticklabels.map((s) => String(s))
          : null,
        yticklabels: Array.isArray(item.yticklabels)
          ? item.yticklabels.map((s) => String(s))
          : null,
        unit: String(item.unit ?? ""),
        precision:
          typeof item.precision === "number" ? item.precision : null,
        frames,
      };
    }

    if (kind === "matrix") {
      const parseOptGrid = (raw: unknown): Array<Array<number | null>> => {
        if (!Array.isArray(raw)) return [];
        return raw.map((row) =>
          Array.isArray(row)
            ? row.map((v) =>
                v === null || v === undefined || !Number.isFinite(Number(v))
                  ? null
                  : Number(v),
              )
            : [],
        );
      };
      const parseColGrid = (raw: unknown): Array<Array<string | null>> => {
        if (!Array.isArray(raw)) return [];
        return raw.map((row) =>
          Array.isArray(row)
            ? row.map((v) => (typeof v === "string" ? v : null))
            : [],
        );
      };
      const parseMFrame = (frRaw: Record<string, unknown>): MatrixFrame => ({
        nrows: Math.max(1, Number(frRaw.nrows ?? 1)),
        ncols: Math.max(1, Number(frRaw.ncols ?? 1)),
        is_complex: Boolean(frRaw.is_complex ?? false),
        real_values: parseOptGrid(frRaw.real_values),
        imag_values: Array.isArray(frRaw.imag_values)
          ? parseOptGrid(frRaw.imag_values)
          : null,
        cell_colors: parseColGrid(frRaw.cell_colors),
        vmin: Number(frRaw.vmin ?? 0),
        vmax: Number(frRaw.vmax ?? 1),
      });
      const baseFr = parseMFrame(item);
      const frames: MatrixFrame[] | null = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseMFrame(f))
        : null;
      const cmRaw = String(item.complex_mode ?? "phase_mag").toLowerCase();
      const complex_mode: MatrixComplexMode =
        cmRaw === "magnitude" || cmRaw === "phase" || cmRaw === "real" || cmRaw === "imag"
          ? cmRaw
          : "phase_mag";
      const triRaw = String(item.triangle ?? "full").toLowerCase();
      const triangle = triRaw === "lower" || triRaw === "upper" ? triRaw : "full";
      const annRaw = item.annotate;
      const annotate: boolean | string =
        typeof annRaw === "string" ? annRaw : Boolean(annRaw ?? true);
      return {
        ...parseField2DBaseFields(item, idx, styleObj),
        kind: "matrix",
        allow_3d: false,
        view: "2d",
        nrows: baseFr.nrows,
        ncols: baseFr.ncols,
        is_complex: baseFr.is_complex,
        complex_mode,
        triangle,
        diagonal: Boolean(item.diagonal ?? true),
        annotate,
        row_labels: Array.isArray(item.row_labels)
          ? item.row_labels.map((s) => String(s))
          : null,
        col_labels: Array.isArray(item.col_labels)
          ? item.col_labels.map((s) => String(s))
          : null,
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        real_values: baseFr.real_values,
        imag_values: baseFr.imag_values,
        cell_colors: baseFr.cell_colors,
        vmin: baseFr.vmin,
        vmax: baseFr.vmax,
        frames,
      };
    }

    if (kind === "sparse") {
      const parseSFrame = (frRaw: Record<string, unknown>): SparseFrame => {
        const bw = parseTuple2(frRaw.bandwidth) ?? [0, 0];
        const blocks: Array<[number, number, number, number]> = Array.isArray(frRaw.blocks)
          ? frRaw.blocks
              .filter((b): b is unknown[] => Array.isArray(b) && b.length >= 4)
              .map((b) => [Number(b[0]), Number(b[1]), Number(b[2]), Number(b[3])])
          : [];
        return {
          nrows: Math.max(1, Number(frRaw.nrows ?? 1)),
          ncols: Math.max(1, Number(frRaw.ncols ?? 1)),
          nnz: Math.max(0, Number(frRaw.nnz ?? 0)),
          density: Number(frRaw.density ?? 0),
          sparsity: Number(frRaw.sparsity ?? 1),
          bandwidth: bw,
          pattern: String(frRaw.pattern ?? "sparse"),
          block_rows: Math.max(1, Number(frRaw.block_rows ?? frRaw.nrows ?? 1)),
          block_cols: Math.max(1, Number(frRaw.block_cols ?? frRaw.ncols ?? 1)),
          blocks,
          row_marginal: Array.isArray(frRaw.row_marginal)
            ? frRaw.row_marginal.map((v) => Number(v))
            : [],
          col_marginal: Array.isArray(frRaw.col_marginal)
            ? frRaw.col_marginal.map((v) => Number(v))
            : [],
        };
      };
      const baseFr = parseSFrame(item);
      const frames: SparseFrame[] | null = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseSFrame(f))
        : null;
      return {
        ...parseField2DBaseFields(item, idx, styleObj),
        kind: "sparse",
        allow_3d: false,
        view: "2d",
        use_cmap: Boolean(item.use_cmap ?? false),
        marginals: Boolean(item.marginals ?? true),
        show_stats: Boolean(item.show_stats ?? true),
        precision: Math.max(0, Number(item.precision ?? 0)),
        ...baseFr,
        frames,
      };
    }

    if (kind === "contour") {
      const parseCFrame = (frRaw: Record<string, unknown>): ContourFrame => {
        const xs = Array.isArray(frRaw.x) ? frRaw.x.map((v) => Number(v)) : [0, 1];
        const ys = Array.isArray(frRaw.y) ? frRaw.y.map((v) => Number(v)) : [0, 1];
        const vals: Array<Array<number | null>> = Array.isArray(frRaw.values)
          ? frRaw.values.map((r) =>
              Array.isArray(r)
                ? r.map((v) => (v === null || v === undefined ? null : Number(v)))
                : [],
            )
          : [];
        const xdRaw = Array.isArray(frRaw.x_domain) && frRaw.x_domain.length >= 2
          ? ([Number(frRaw.x_domain[0]), Number(frRaw.x_domain[1])] as [number, number])
          : ([xs[0] ?? 0, xs[xs.length - 1] ?? 1] as [number, number]);
        const ydRaw = Array.isArray(frRaw.y_domain) && frRaw.y_domain.length >= 2
          ? ([Number(frRaw.y_domain[0]), Number(frRaw.y_domain[1])] as [number, number])
          : ([ys[0] ?? 0, ys[ys.length - 1] ?? 1] as [number, number]);
        const levels = Array.isArray(frRaw.levels) ? frRaw.levels.map((v) => Number(v)) : [];
        const band_colors = Array.isArray(frRaw.band_colors)
          ? frRaw.band_colors.map((v) => String(v))
          : [];
        const isolines: ContourIsolineSpec[] = Array.isArray(frRaw.isolines)
          ? frRaw.isolines
              .filter((io): io is Record<string, unknown> => Boolean(io && typeof io === "object"))
              .map((io) => ({
                level: Number(io.level ?? 0),
                label: String(io.label ?? io.level ?? ""),
                color: String(io.color ?? "#38bdf8"),
                paths: Array.isArray(io.paths)
                  ? io.paths
                      .filter((p): p is unknown[] => Array.isArray(p))
                      .map((p) =>
                        p
                          .filter((pt): pt is unknown[] => Array.isArray(pt) && pt.length >= 2)
                          .map((pt) => [Number(pt[0]), Number(pt[1])] as [number, number]),
                      )
                  : [],
                label_pos:
                  Array.isArray(io.label_pos) && io.label_pos.length >= 2
                    ? ([
                        Number(io.label_pos[0]),
                        Number(io.label_pos[1]),
                        Number(io.label_pos[2] ?? 0),
                      ] as [number, number, number])
                    : null,
              }))
          : [];
        return {
          nrows: Math.max(2, Number(frRaw.nrows ?? ys.length)),
          ncols: Math.max(2, Number(frRaw.ncols ?? xs.length)),
          x: xs,
          y: ys,
          values: vals,
          x_domain: xdRaw,
          y_domain: ydRaw,
          vmin: Number(frRaw.vmin ?? 0),
          vmax: Number(frRaw.vmax ?? 1),
          levels,
          band_colors,
          isolines,
        };
      };
      const baseFr = parseCFrame(item);
      const frames: ContourFrame[] | null = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseCFrame(f))
        : null;
      const fBase = parseField2DBaseFields(item, idx, styleObj);
      return {
        ...fBase,
        kind: "contour",
        fill: Boolean(item.fill ?? false),
        lines: Boolean(item.lines ?? !item.fill),
        clabel: Boolean(item.clabel ?? false),
        linewidth: Math.max(0.5, Number(item.linewidth ?? 1.6)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.92))),
        ...baseFr,
        frames,
      };
    }

    if (kind === "quiver") {
      const parseQFrame = (frRaw: Record<string, unknown>): QuiverFrame => {
        const arrows: Array<[number, number, number, number, number, number]> = Array.isArray(frRaw.arrows)
          ? frRaw.arrows
              .filter((a): a is unknown[] => Array.isArray(a) && a.length >= 6)
              .map((a) => [
                Number(a[0]),
                Number(a[1]),
                Number(a[2]),
                Number(a[3]),
                Number(a[4]),
                Number(a[5]),
              ])
          : [];
        const xdRaw =
          Array.isArray(frRaw.x_domain) && frRaw.x_domain.length >= 2
            ? ([Number(frRaw.x_domain[0]), Number(frRaw.x_domain[1])] as [number, number])
            : ([0, 1] as [number, number]);
        const ydRaw =
          Array.isArray(frRaw.y_domain) && frRaw.y_domain.length >= 2
            ? ([Number(frRaw.y_domain[0]), Number(frRaw.y_domain[1])] as [number, number])
            : ([0, 1] as [number, number]);
        return {
          arrows,
          x_domain: xdRaw,
          y_domain: ydRaw,
          cell_dx: Math.max(1e-6, Number(frRaw.cell_dx ?? 1)),
          cell_dy: Math.max(1e-6, Number(frRaw.cell_dy ?? 1)),
          max_mag: Math.max(1e-9, Number(frRaw.max_mag ?? 1)),
          vmin: Number(frRaw.vmin ?? 0),
          vmax: Number(frRaw.vmax ?? 1),
        };
      };
      const baseFr = parseQFrame(item);
      const frames: QuiverFrame[] | null = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseQFrame(f))
        : null;
      const pivRaw = String(item.pivot ?? "mid").toLowerCase();
      const pivot: "tail" | "mid" | "tip" =
        pivRaw === "tail" || pivRaw === "tip" ? pivRaw : "mid";
      const fBase = parseField2DBaseFields(item, idx, styleObj);
      return {
        ...fBase,
        kind: "quiver",
        allow_3d: fBase.geometry === "spherical",
        view: fBase.geometry === "spherical" ? "3d" : "2d",
        use_cmap: Boolean(item.use_cmap ?? true),
        arrow_color: typeof item.arrow_color === "string" ? item.arrow_color : null,
        normalize: Boolean(item.normalize ?? false),
        pivot,
        scale: Math.max(0.2, Number(item.scale ?? 1)),
        linewidth: Math.max(0.6, Number(item.linewidth ?? 1.6)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.94))),
        ...baseFr,
        frames,
      };
    }

    if (kind === "streamplot") {
      const parseSpFrame = (frRaw: Record<string, unknown>): StreamplotFrame => {
        const xs = Array.isArray(frRaw.x) ? frRaw.x.map((v) => Number(v)) : [0, 1];
        const ys = Array.isArray(frRaw.y) ? frRaw.y.map((v) => Number(v)) : [0, 1];
        const parseGrid = (g: unknown): Array<Array<number | null>> =>
          Array.isArray(g)
            ? g.map((r) =>
                Array.isArray(r)
                  ? r.map((v) => (v === null || v === undefined ? null : Number(v)))
                  : [],
              )
            : [];
        const xdRaw =
          Array.isArray(frRaw.x_domain) && frRaw.x_domain.length >= 2
            ? ([Number(frRaw.x_domain[0]), Number(frRaw.x_domain[1])] as [number, number])
            : ([xs[0] ?? 0, xs[xs.length - 1] ?? 1] as [number, number]);
        const ydRaw =
          Array.isArray(frRaw.y_domain) && frRaw.y_domain.length >= 2
            ? ([Number(frRaw.y_domain[0]), Number(frRaw.y_domain[1])] as [number, number])
            : ([ys[0] ?? 0, ys[ys.length - 1] ?? 1] as [number, number]);
        const streamlines: StreamlineItem[] = Array.isArray(frRaw.streamlines)
          ? frRaw.streamlines
              .filter((sl): sl is Record<string, unknown> => Boolean(sl && typeof sl === "object"))
              .map((sl) => ({
                points: Array.isArray(sl.points)
                  ? sl.points
                      .filter((p): p is unknown[] => Array.isArray(p) && p.length >= 4)
                      .map((p) => [Number(p[0]), Number(p[1]), Number(p[2]), Number(p[3])])
                  : [],
                arrows: Array.isArray(sl.arrows)
                  ? sl.arrows
                      .filter((a): a is unknown[] => Array.isArray(a) && a.length >= 5)
                      .map((a) => [Number(a[0]), Number(a[1]), Number(a[2]), Number(a[3]), Number(a[4])])
                  : [],
              }))
          : [];
        return {
          nrows: Math.max(2, Number(frRaw.nrows ?? ys.length)),
          ncols: Math.max(2, Number(frRaw.ncols ?? xs.length)),
          x: xs,
          y: ys,
          u: parseGrid(frRaw.u),
          v: parseGrid(frRaw.v),
          x_domain: xdRaw,
          y_domain: ydRaw,
          max_speed: Math.max(1e-9, Number(frRaw.max_speed ?? 1)),
          vmin: Number(frRaw.vmin ?? 0),
          vmax: Number(frRaw.vmax ?? 1),
          streamlines,
        };
      };
      const baseFr = parseSpFrame(item);
      const frames: StreamplotFrame[] | null = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseSpFrame(f))
        : null;
      const fBase = parseField2DBaseFields(item, idx, styleObj);
      return {
        ...fBase,
        kind: "streamplot",
        allow_3d: fBase.geometry === "spherical",
        view: fBase.geometry === "spherical" ? "3d" : "2d",
        use_cmap: Boolean(item.use_cmap ?? true),
        stream_color: typeof item.stream_color === "string" ? item.stream_color : null,
        vary_linewidth: Boolean(item.vary_linewidth ?? false),
        linewidth: Math.max(0.6, Number(item.linewidth ?? 1.6)),
        arrowsize: Math.max(0.4, Number(item.arrowsize ?? 1)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.94))),
        ...baseFr,
        frames,
      };
    }

    if (kind === "triplot") {
      const parsePolyTris = (rawArr: unknown): Array<[number, number, number, number, number, number, number]> =>
        Array.isArray(rawArr)
          ? rawArr
              .filter((t): t is unknown[] => Array.isArray(t) && t.length >= 7)
              .map((t) => [
                Number(t[0]),
                Number(t[1]),
                Number(t[2]),
                Number(t[3]),
                Number(t[4]),
                Number(t[5]),
                Number(t[6]),
              ])
          : [];
      const parseTFrame = (frRaw: Record<string, unknown>): TriplotFrame => {
        const xs = Array.isArray(frRaw.x) ? frRaw.x.map((v) => Number(v)) : [0, 1, 0.5];
        const ys = Array.isArray(frRaw.y) ? frRaw.y.map((v) => Number(v)) : [0, 0, 1];
        const triangles: Array<[number, number, number]> = Array.isArray(frRaw.triangles)
          ? frRaw.triangles
              .filter((t): t is unknown[] => Array.isArray(t) && t.length >= 3)
              .map((t) => [Number(t[0]), Number(t[1]), Number(t[2])])
          : [];
        const tri_values = Array.isArray(frRaw.tri_values)
          ? frRaw.tri_values.map((v) => Number(v))
          : [];
        const base_triangles = parsePolyTris(frRaw.base_triangles);
        const render_triangles = parsePolyTris(frRaw.render_triangles ?? frRaw.base_triangles);
        const xdRaw =
          Array.isArray(frRaw.x_domain) && frRaw.x_domain.length >= 2
            ? ([Number(frRaw.x_domain[0]), Number(frRaw.x_domain[1])] as [number, number])
            : ([0, 1] as [number, number]);
        const ydRaw =
          Array.isArray(frRaw.y_domain) && frRaw.y_domain.length >= 2
            ? ([Number(frRaw.y_domain[0]), Number(frRaw.y_domain[1])] as [number, number])
            : ([0, 1] as [number, number]);
        return {
          x: xs,
          y: ys,
          triangles,
          tri_values,
          base_triangles,
          render_triangles,
          x_domain: xdRaw,
          y_domain: ydRaw,
          vmin: Number(frRaw.vmin ?? 0),
          vmax: Number(frRaw.vmax ?? 1),
        };
      };
      const baseFr = parseTFrame(item);
      const frames: TriplotFrame[] | null = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseTFrame(f))
        : null;
      const subRaw = typeof item.subdivide === "string" ? item.subdivide.trim().toLowerCase() : null;
      const subdivide: "sierpinski" | "midpoint" | null =
        subRaw === "sierpinski" || subRaw === "midpoint" ? subRaw : null;
      return {
        ...parseField2DBaseFields(item, idx, styleObj),
        kind: "triplot",
        allow_3d: false,
        view: "2d",
        subdivide,
        depth: Math.max(0, Math.min(8, Number(item.depth ?? 4))),
        math_zoom: Boolean(item.math_zoom ?? subdivide !== null),
        fill: Boolean(item.fill ?? false),
        use_cmap: Boolean(item.use_cmap ?? false),
        fill_color: typeof item.fill_color === "string" ? item.fill_color : null,
        edgecolor: typeof item.edgecolor === "string" ? item.edgecolor : null,
        linewidth: Math.max(0.3, Number(item.linewidth ?? 1.2)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.88))),
        show_nodes: Boolean(item.show_nodes ?? false),
        node_size: Math.max(1.5, Number(item.node_size ?? 3.2)),
        ...baseFr,
        frames,
      };
    }

    if (kind === "tricontour") {
      const parseTcFrame = (frRaw: Record<string, unknown>): TricontourFrame => {
        const xs = Array.isArray(frRaw.x) ? frRaw.x.map((v) => Number(v)) : [0, 1, 0.5];
        const ys = Array.isArray(frRaw.y) ? frRaw.y.map((v) => Number(v)) : [0, 0, 1];
        const zs = Array.isArray(frRaw.z) ? frRaw.z.map((v) => Number(v)) : [0, 0.5, 1];
        const triangles: Array<[number, number, number]> = Array.isArray(frRaw.triangles)
          ? frRaw.triangles
              .filter((t): t is unknown[] => Array.isArray(t) && t.length >= 3)
              .map((t) => [Number(t[0]), Number(t[1]), Number(t[2])])
          : [];
        const xdRaw =
          Array.isArray(frRaw.x_domain) && frRaw.x_domain.length >= 2
            ? ([Number(frRaw.x_domain[0]), Number(frRaw.x_domain[1])] as [number, number])
            : ([0, 1] as [number, number]);
        const ydRaw =
          Array.isArray(frRaw.y_domain) && frRaw.y_domain.length >= 2
            ? ([Number(frRaw.y_domain[0]), Number(frRaw.y_domain[1])] as [number, number])
            : ([0, 1] as [number, number]);
        const levels = Array.isArray(frRaw.levels) ? frRaw.levels.map((v) => Number(v)) : [];
        const band_colors = Array.isArray(frRaw.band_colors)
          ? frRaw.band_colors.map((v) => String(v))
          : [];
        const isolines: ContourIsolineSpec[] = Array.isArray(frRaw.isolines)
          ? frRaw.isolines
              .filter((io): io is Record<string, unknown> => Boolean(io && typeof io === "object"))
              .map((io) => ({
                level: Number(io.level ?? 0),
                label: String(io.label ?? io.level ?? ""),
                color: String(io.color ?? "#38bdf8"),
                paths: Array.isArray(io.paths)
                  ? io.paths
                      .filter((p): p is unknown[] => Array.isArray(p))
                      .map((p) =>
                        p
                          .filter((pt): pt is unknown[] => Array.isArray(pt) && pt.length >= 2)
                          .map((pt) => [Number(pt[0]), Number(pt[1])] as [number, number]),
                      )
                  : [],
                label_pos:
                  Array.isArray(io.label_pos) && io.label_pos.length >= 2
                    ? ([
                        Number(io.label_pos[0]),
                        Number(io.label_pos[1]),
                        Number(io.label_pos[2] ?? 0),
                      ] as [number, number, number])
                    : null,
              }))
          : [];
        return {
          x: xs,
          y: ys,
          z: zs,
          triangles,
          x_domain: xdRaw,
          y_domain: ydRaw,
          vmin: Number(frRaw.vmin ?? 0),
          vmax: Number(frRaw.vmax ?? 1),
          levels,
          band_colors,
          isolines,
        };
      };
      const baseFr = parseTcFrame(item);
      const frames: TricontourFrame[] | null = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseTcFrame(f))
        : null;
      const fill = Boolean(item.fill ?? false);
      return {
        ...parseField2DBaseFields(item, idx, styleObj),
        kind: "tricontour",
        allow_3d: false,
        view: "2d",
        fill,
        lines: Boolean(item.lines ?? !fill),
        clabel: Boolean(item.clabel ?? false),
        show_mesh: Boolean(item.show_mesh ?? false),
        show_points: Boolean(item.show_points ?? false),
        linewidth: Math.max(0.3, Number(item.linewidth ?? (fill ? 1.0 : 1.7))),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.92))),
        ...baseFr,
        frames,
      };
    }

    if (kind === "plot3d") {
      const parseDom = (raw: unknown): [number, number] =>
        Array.isArray(raw) && raw.length >= 2
          ? [Number(raw[0]), Number(raw[1])]
          : [0, 1];
      const parseP3Fr = (frRaw: Record<string, unknown>): Plot3DFrame => ({
        series: Array.isArray(frRaw.series)
          ? frRaw.series
              .filter((s): s is Record<string, unknown> => Boolean(s && typeof s === "object"))
              .map((s) => ({
                label: String(s.label ?? "Series"),
                color: String(s.color ?? "#38bdf8"),
                linewidth: Math.max(0.5, Number(s.linewidth ?? 2.3)),
                x: Array.isArray(s.x) ? s.x.map((v) => Number(v)) : [],
                y: Array.isArray(s.y) ? s.y.map((v) => Number(v)) : [],
                z: Array.isArray(s.z) ? s.z.map((v) => Number(v)) : [],
                c: Array.isArray(s.c) ? s.c.map((v) => Number(v)) : null,
              }))
          : [],
        x_domain: parseDom(frRaw.x_domain),
        y_domain: parseDom(frRaw.y_domain),
        z_domain: parseDom(frRaw.z_domain),
        vmin: Number(frRaw.vmin ?? 0),
        vmax: Number(frRaw.vmax ?? 1),
      });
      const baseFr = parseP3Fr(item);
      const frames = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseP3Fr(f))
        : null;
      return {
        ...parseSpace3DBaseFields(item, idx, styleObj),
        kind: "plot3d",
        linewidth: Math.max(0.5, Number(item.linewidth ?? 2.3)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.95))),
        marker: Boolean(item.marker ?? false),
        shadow: Boolean(item.shadow ?? true),
        ...baseFr,
        frames,
      };
    }

    if (kind === "scatter3d") {
      const parseDom = (raw: unknown): [number, number] =>
        Array.isArray(raw) && raw.length >= 2
          ? [Number(raw[0]), Number(raw[1])]
          : [0, 1];
      const parseSc3Fr = (frRaw: Record<string, unknown>): Scatter3DFrame => ({
        series: Array.isArray(frRaw.series)
          ? frRaw.series
              .filter((s): s is Record<string, unknown> => Boolean(s && typeof s === "object"))
              .map((s) => ({
                label: String(s.label ?? "Cluster"),
                color: String(s.color ?? "#38bdf8"),
                x: Array.isArray(s.x) ? s.x.map((v) => Number(v)) : [],
                y: Array.isArray(s.y) ? s.y.map((v) => Number(v)) : [],
                z: Array.isArray(s.z) ? s.z.map((v) => Number(v)) : [],
                sizes: Array.isArray(s.sizes) ? s.sizes.map((v) => Number(v)) : [],
                c: Array.isArray(s.c) ? s.c.map((v) => Number(v)) : null,
                point_colors: Array.isArray(s.point_colors)
                  ? s.point_colors.map((v) => String(v))
                  : null,
                icon_ids: Array.isArray(s.icon_ids)
                  ? s.icon_ids.map((v) => (typeof v === "string" ? v : null))
                  : null,
              }))
          : [],
        x_domain: parseDom(frRaw.x_domain),
        y_domain: parseDom(frRaw.y_domain),
        z_domain: parseDom(frRaw.z_domain),
        vmin: Number(frRaw.vmin ?? 0),
        vmax: Number(frRaw.vmax ?? 1),
      });
      const baseFr = parseSc3Fr(item);
      const frames = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseSc3Fr(f))
        : null;
      return {
        ...parseSpace3DBaseFields(item, idx, styleObj),
        kind: "scatter3d",
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.9))),
        stems: Boolean(item.stems ?? false),
        shadow: Boolean(item.shadow ?? true),
        ...baseFr,
        frames,
      };
    }

    if (kind === "surface") {
      const parseDom = (raw: unknown): [number, number] =>
        Array.isArray(raw) && raw.length >= 2
          ? [Number(raw[0]), Number(raw[1])]
          : [0, 1];
      const parseSfFr = (frRaw: Record<string, unknown>): Surface3DFrame => ({
        mesh_mode: frRaw.mesh_mode === "trisurf" ? "trisurf" : "grid",
        x: Array.isArray(frRaw.x) ? frRaw.x.map((v) => Number(v)) : [],
        y: Array.isArray(frRaw.y) ? frRaw.y.map((v) => Number(v)) : [],
        z: Array.isArray(frRaw.z) ? frRaw.z.map((v) => Number(v)) : [],
        faces: Array.isArray(frRaw.faces)
          ? frRaw.faces
              .filter((fc): fc is unknown[] => Array.isArray(fc))
              .map((fc) => fc.map((v) => Number(v)))
          : [],
        wire_lines: Array.isArray(frRaw.wire_lines)
          ? frRaw.wire_lines
              .filter((wl): wl is unknown[] => Array.isArray(wl))
              .map((wl) => wl.map((v) => Number(v)))
          : [],
        floor_isolines: Array.isArray(frRaw.floor_isolines)
          ? frRaw.floor_isolines
              .filter((io): io is Record<string, unknown> => Boolean(io && typeof io === "object"))
              .map((io) => ({
                level: Number(io.level ?? 0),
                color: String(io.color ?? "#38bdf8"),
                paths: Array.isArray(io.paths)
                  ? io.paths
                      .filter((p): p is unknown[] => Array.isArray(p))
                      .map((p) =>
                        p
                          .filter((pt): pt is unknown[] => Array.isArray(pt) && pt.length >= 2)
                          .map((pt) => [Number(pt[0]), Number(pt[1])] as [number, number]),
                      )
                  : [],
              }))
          : [],
        x_domain: parseDom(frRaw.x_domain),
        y_domain: parseDom(frRaw.y_domain),
        z_domain: parseDom(frRaw.z_domain),
        vmin: Number(frRaw.vmin ?? 0),
        vmax: Number(frRaw.vmax ?? 1),
      });
      const baseFr = parseSfFr(item);
      const frames = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseSfFr(f))
        : null;
      return {
        ...parseSpace3DBaseFields(item, idx, styleObj),
        kind: "surface",
        fill: Boolean(item.fill ?? true),
        wireframe: Boolean(item.wireframe ?? true),
        lighting: Boolean(item.lighting ?? true),
        contours: Boolean(item.contours ?? false),
        surface_color: typeof item.surface_color === "string" ? item.surface_color : null,
        edgecolor: typeof item.edgecolor === "string" ? item.edgecolor : null,
        linewidth: Math.max(0.3, Number(item.linewidth ?? 0.85)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.94))),
        ...baseFr,
        frames,
      };
    }

    if (kind === "bar3d") {
      const parseDom = (raw: unknown): [number, number] =>
        Array.isArray(raw) && raw.length >= 2
          ? [Number(raw[0]), Number(raw[1])]
          : [0, 1];
      const parseB3Fr = (frRaw: Record<string, unknown>): Bar3DFrame => ({
        bars: Array.isArray(frRaw.bars)
          ? frRaw.bars
              .filter((b): b is unknown[] => Array.isArray(b) && b.length >= 7)
              .map(
                (b) =>
                  [
                    Number(b[0]),
                    Number(b[1]),
                    Number(b[2]),
                    Number(b[3]),
                    Number(b[4]),
                    Number(b[5]),
                    Number(b[6]),
                    typeof b[7] === "string" ? b[7] : null,
                  ] as Bar3DItemTuple,
              )
          : [],
        xticklabels: Array.isArray(frRaw.xticklabels)
          ? frRaw.xticklabels.map((v) => String(v))
          : null,
        yticklabels: Array.isArray(frRaw.yticklabels)
          ? frRaw.yticklabels.map((v) => String(v))
          : null,
        x_domain: parseDom(frRaw.x_domain),
        y_domain: parseDom(frRaw.y_domain),
        z_domain: parseDom(frRaw.z_domain),
        vmin: Number(frRaw.vmin ?? 0),
        vmax: Number(frRaw.vmax ?? 1),
      });
      const baseFr = parseB3Fr(item);
      const frames = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseB3Fr(f))
        : null;
      return {
        ...parseSpace3DBaseFields(item, idx, styleObj),
        kind: "bar3d",
        edgecolor: typeof item.edgecolor === "string" ? item.edgecolor : null,
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.94))),
        ...baseFr,
        frames,
      };
    }

    if (kind === "quiver3d") {
      const parseDom = (raw: unknown): [number, number] =>
        Array.isArray(raw) && raw.length >= 2
          ? [Number(raw[0]), Number(raw[1])]
          : [0, 1];
      const parseQ3Fr = (frRaw: Record<string, unknown>): Quiver3DFrame => ({
        arrows: Array.isArray(frRaw.arrows)
          ? frRaw.arrows
              .filter((a): a is unknown[] => Array.isArray(a) && a.length >= 8)
              .map(
                (a) =>
                  [
                    Number(a[0]),
                    Number(a[1]),
                    Number(a[2]),
                    Number(a[3]),
                    Number(a[4]),
                    Number(a[5]),
                    Number(a[6]),
                    Number(a[7]),
                  ] as Quiver3DArrowTuple,
              )
          : [],
        x_domain: parseDom(frRaw.x_domain),
        y_domain: parseDom(frRaw.y_domain),
        z_domain: parseDom(frRaw.z_domain),
        vmin: Number(frRaw.vmin ?? 0),
        vmax: Number(frRaw.vmax ?? 1),
      });
      const baseFr = parseQ3Fr(item);
      const frames = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseQ3Fr(f))
        : null;
      const pivRaw = String(item.pivot ?? "tail").trim().toLowerCase();
      const pivot: "tail" | "mid" | "tip" =
        pivRaw === "mid" || pivRaw === "tip" ? pivRaw : "tail";
      return {
        ...parseSpace3DBaseFields(item, idx, styleObj),
        kind: "quiver3d",
        use_cmap: Boolean(item.use_cmap ?? true),
        arrow_color: typeof item.arrow_color === "string" ? item.arrow_color : null,
        normalize: Boolean(item.normalize ?? false),
        pivot,
        scale: Math.max(0.05, Number(item.scale ?? 1)),
        linewidth: Math.max(0.5, Number(item.linewidth ?? 1.7)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.94))),
        ...baseFr,
        frames,
      };
    }

    if (kind === "voxels") {
      const parseDom = (raw: unknown): [number, number] =>
        Array.isArray(raw) && raw.length >= 2
          ? [Number(raw[0]), Number(raw[1])]
          : [0, 1];
      const parseVxFr = (frRaw: Record<string, unknown>): VoxelsFrame => ({
        shape:
          Array.isArray(frRaw.shape) && frRaw.shape.length >= 3
            ? [Number(frRaw.shape[0]), Number(frRaw.shape[1]), Number(frRaw.shape[2])]
            : [1, 1, 1],
        active_count: Number(frRaw.active_count ?? 0),
        voxels: Array.isArray(frRaw.voxels)
          ? frRaw.voxels
              .filter((vx): vx is unknown[] => Array.isArray(vx) && vx.length >= 5)
              .map(
                (vx) =>
                  [
                    Number(vx[0]),
                    Number(vx[1]),
                    Number(vx[2]),
                    Number(vx[3]),
                    Number(vx[4]),
                    typeof vx[5] === "string" ? vx[5] : null,
                  ] as VoxelItemTuple,
              )
          : [],
        x_domain: parseDom(frRaw.x_domain),
        y_domain: parseDom(frRaw.y_domain),
        z_domain: parseDom(frRaw.z_domain),
        vmin: Number(frRaw.vmin ?? 0),
        vmax: Number(frRaw.vmax ?? 1),
      });
      const baseFr = parseVxFr(item);
      const frames = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseVxFr(f))
        : null;
      return {
        ...parseSpace3DBaseFields(item, idx, styleObj),
        kind: "voxels",
        edgecolor: typeof item.edgecolor === "string" ? item.edgecolor : null,
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.95))),
        gap: Math.max(0, Math.min(0.38, Number(item.gap ?? 0))),
        ...baseFr,
        frames,
      };
    }

    if (kind === "specgram") {
      const parseSpFr = (frRaw: Record<string, unknown>): SpecgramFrame => {
        const xs = Array.isArray(frRaw.x) ? frRaw.x.map((v) => Number(v)) : [];
        const ys = Array.isArray(frRaw.y) ? frRaw.y.map((v) => Number(v)) : [];
        const values = Array.isArray(frRaw.values)
          ? frRaw.values.map((r) => (Array.isArray(r) ? r.map((v) => Number(v)) : []))
          : [];
        const xd: [number, number] =
          Array.isArray(frRaw.x_domain) && frRaw.x_domain.length >= 2
            ? [Number(frRaw.x_domain[0]), Number(frRaw.x_domain[1])]
            : [0, 1];
        const yd: [number, number] =
          Array.isArray(frRaw.y_domain) && frRaw.y_domain.length >= 2
            ? [Number(frRaw.y_domain[0]), Number(frRaw.y_domain[1])]
            : [0, 1];
        return {
          nrows: Number(frRaw.nrows ?? values.length),
          ncols: Number(frRaw.ncols ?? (values[0]?.length ?? 0)),
          x: xs,
          y: ys,
          values,
          x_domain: xd,
          y_domain: yd,
          vmin: Number(frRaw.vmin ?? -80),
          vmax: Number(frRaw.vmax ?? 0),
        };
      };
      const baseFr = parseSpFr(item);
      const frames = Array.isArray(item.frames)
        ? item.frames
            .filter((f): f is Record<string, unknown> => Boolean(f && typeof f === "object"))
            .map((f) => parseSpFr(f))
        : null;
      const modeRaw = String(item.mode ?? "psd").trim().toLowerCase();
      const mode: "psd" | "magnitude" | "mel" =
        modeRaw === "mel" || modeRaw === "magnitude" ? modeRaw : "psd";
      const scaleRaw = String(item.scale ?? "db").trim().toLowerCase();
      const scale: "db" | "linear" = scaleRaw === "linear" ? "linear" : "db";
      return {
        ...parseField2DBaseFields(item, idx, styleObj),
        kind: "specgram",
        fs: Math.max(1e-6, Number(item.fs ?? 1)),
        nfft: Math.max(8, Number(item.nfft ?? 256)),
        window: String(item.window ?? "hann"),
        mode,
        scale,
        window_sec: parseOptFiniteNumber(item.window_sec),
        ...baseFr,
        frames,
      };
    }

    if (kind === "psd") {
      const parsePsdSeries = (rawList: unknown): PsdSeriesSpec[] => {
        if (!Array.isArray(rawList)) return [];
        return rawList.map((srRaw) => {
          const s = (srRaw ?? {}) as Record<string, unknown>;
          const freqs = Array.isArray(s.freqs) ? s.freqs.map((v) => Number(v ?? 0)) : [];
          const values = Array.isArray(s.values) ? s.values.map((v) => Number(v ?? 0)) : [];
          const peaks: PsdPeakSpec[] = Array.isArray(s.peaks)
            ? s.peaks.map((pkRaw) => {
                const pk = (pkRaw ?? {}) as Record<string, unknown>;
                return {
                  freq: Number(pk.freq ?? 0),
                  value: Number(pk.value ?? 0),
                };
              })
            : [];
          return {
            label: String(s.label ?? ""),
            color: String(s.color ?? ""),
            freqs,
            values,
            peaks,
          };
        });
      };
      const frames: PsdFrame[] | null = Array.isArray(item.frames)
        ? item.frames.map((frRaw) => {
            const fr = (frRaw ?? {}) as Record<string, unknown>;
            return {
              t: Number(fr.t ?? 0),
              series: parsePsdSeries(fr.series),
            };
          })
        : null;
      const scaleRaw = String(item.scale ?? "db").trim().toLowerCase();
      const scale: "db" | "linear" = scaleRaw === "linear" ? "linear" : "db";
      const lsRaw = String(item.linestyle ?? "solid").trim().toLowerCase();
      const linestyle: "solid" | "dashed" | "dotted" =
        lsRaw === "dashed" || lsRaw === "dotted" ? lsRaw : "solid";
      const lpRaw = String(item.legend_pos ?? "top").trim().toLowerCase();
      const legend_pos: "top" | "bottom" | "none" =
        lpRaw === "bottom" || lpRaw === "none" ? lpRaw : "top";
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "psd",
        fs: Math.max(1e-6, Number(item.fs ?? 2)),
        nfft: Math.max(16, Number(item.nfft ?? 256)),
        window: String(item.window ?? "hann"),
        detrend: String(item.detrend ?? "mean"),
        scale,
        fill: item.fill !== false,
        fill_alpha: Math.max(0, Math.min(0.85, Number(item.fill_alpha ?? 0.22))),
        linewidth: Math.max(0.8, Number(item.linewidth ?? 2.2)),
        linestyle,
        show_legend: Boolean(item.show_legend),
        legend_pos,
        series: parsePsdSeries(item.series),
        frames,
      };
    }

    if (kind === "spectrum") {
      const parseSpecSeries = (rawList: unknown): SpectrumSeriesSpec[] => {
        if (!Array.isArray(rawList)) return [];
        return rawList.map((srRaw) => {
          const s = (srRaw ?? {}) as Record<string, unknown>;
          return {
            label: String(s.label ?? ""),
            color: String(s.color ?? ""),
            freqs: Array.isArray(s.freqs) ? s.freqs.map((v) => Number(v ?? 0)) : [],
            values: Array.isArray(s.values) ? s.values.map((v) => Number(v ?? 0)) : [],
            peaks: Array.isArray(s.peaks)
              ? s.peaks.map((pkRaw) => {
                  const pk = (pkRaw ?? {}) as Record<string, unknown>;
                  return { freq: Number(pk.freq ?? 0), value: Number(pk.value ?? 0) };
                })
              : [],
          };
        });
      };
      const frames: SpectrumFrame[] | null = Array.isArray(item.frames)
        ? item.frames.map((frRaw) => {
            const fr = (frRaw ?? {}) as Record<string, unknown>;
            return { t: Number(fr.t ?? 0), series: parseSpecSeries(fr.series) };
          })
        : null;
      const modeRaw = String(item.mode ?? "magnitude").trim().toLowerCase();
      const mode: "magnitude" | "phase" | "angle" =
        modeRaw === "phase" || modeRaw === "angle" ? modeRaw : "magnitude";
      const scale: "db" | "linear" =
        String(item.scale ?? "linear").trim().toLowerCase() === "db" ? "db" : "linear";
      const units: "rad" | "deg" =
        String(item.units ?? "rad").trim().toLowerCase() === "deg" ? "deg" : "rad";
      const lsRaw = String(item.linestyle ?? "solid").trim().toLowerCase();
      const linestyle: "solid" | "dashed" | "dotted" =
        lsRaw === "dashed" || lsRaw === "dotted" ? lsRaw : "solid";
      const lpRaw = String(item.legend_pos ?? "top").trim().toLowerCase();
      const legend_pos: "top" | "bottom" | "none" =
        lpRaw === "bottom" || lpRaw === "none" ? lpRaw : "top";
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "spectrum",
        mode,
        fs: Math.max(1e-6, Number(item.fs ?? 2)),
        window: String(item.window ?? "hann"),
        detrend: String(item.detrend ?? "none"),
        scale,
        units,
        fill: item.fill !== undefined ? Boolean(item.fill) : mode === "magnitude",
        fill_alpha: Math.max(0, Math.min(0.85, Number(item.fill_alpha ?? 0.22))),
        linewidth: Math.max(0.8, Number(item.linewidth ?? 2.1)),
        linestyle,
        show_legend: Boolean(item.show_legend),
        legend_pos,
        series: parseSpecSeries(item.series),
        frames,
      };
    }

    if (kind === "cross_spectrum") {
      const parseCrossSeries = (rawList: unknown): CrossSpectrumSeriesSpec[] => {
        if (!Array.isArray(rawList)) return [];
        return rawList.map((srRaw) => {
          const s = (srRaw ?? {}) as Record<string, unknown>;
          return {
            label: String(s.label ?? ""),
            color: String(s.color ?? ""),
            freqs: Array.isArray(s.freqs) ? s.freqs.map((v) => Number(v ?? 0)) : [],
            values: Array.isArray(s.values) ? s.values.map((v) => Number(v ?? 0)) : [],
            phase_deg: Array.isArray(s.phase_deg) ? s.phase_deg.map((v) => Number(v ?? 0)) : [],
            peaks: Array.isArray(s.peaks)
              ? s.peaks.map((pkRaw) => {
                  const pk = (pkRaw ?? {}) as Record<string, unknown>;
                  return { freq: Number(pk.freq ?? 0), value: Number(pk.value ?? 0) };
                })
              : [],
          };
        });
      };
      const frames: CrossSpectrumFrame[] | null = Array.isArray(item.frames)
        ? item.frames.map((frRaw) => {
            const fr = (frRaw ?? {}) as Record<string, unknown>;
            return { t: Number(fr.t ?? 0), series: parseCrossSeries(fr.series) };
          })
        : null;
      const mode: "csd" | "cohere" =
        String(item.mode ?? "csd").trim().toLowerCase() === "cohere" ? "cohere" : "csd";
      const scale: "db" | "linear" =
        String(item.scale ?? "db").trim().toLowerCase() === "linear" ? "linear" : "db";
      const lsRaw = String(item.linestyle ?? "solid").trim().toLowerCase();
      const linestyle: "solid" | "dashed" | "dotted" =
        lsRaw === "dashed" || lsRaw === "dotted" ? lsRaw : "solid";
      const lpRaw = String(item.legend_pos ?? "top").trim().toLowerCase();
      const legend_pos: "top" | "bottom" | "none" =
        lpRaw === "bottom" || lpRaw === "none" ? lpRaw : "top";
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "cross_spectrum",
        mode,
        fs: Math.max(1e-6, Number(item.fs ?? 2)),
        nfft: Math.max(16, Number(item.nfft ?? 256)),
        window: String(item.window ?? "hann"),
        detrend: String(item.detrend ?? "mean"),
        scale,
        fill: item.fill !== false,
        fill_alpha: Math.max(0, Math.min(0.85, Number(item.fill_alpha ?? 0.22))),
        linewidth: Math.max(0.8, Number(item.linewidth ?? 2.2)),
        linestyle,
        show_legend: Boolean(item.show_legend),
        legend_pos,
        series: parseCrossSeries(item.series),
        frames,
      };
    }

    if (kind === "correlogram") {
      const parseCorrFrame = (frRaw: Record<string, unknown>): CorrelogramFrame => ({
        t: Number(frRaw.t ?? 0),
        lags: Array.isArray(frRaw.lags) ? frRaw.lags.map((v) => Math.round(Number(v ?? 0))) : [],
        x: Array.isArray(frRaw.x) ? frRaw.x.map((v) => Number(v ?? 0)) : [],
        values: Array.isArray(frRaw.values) ? frRaw.values.map((v) => Number(v ?? 0)) : [],
        conf_bound: parseOptFiniteNumber(frRaw.conf_bound),
        peak_lag: parseOptFiniteNumber(frRaw.peak_lag),
        peak_x: parseOptFiniteNumber(frRaw.peak_x),
        peak_val: parseOptFiniteNumber(frRaw.peak_val),
      });
      const baseFr = parseCorrFrame(item);
      const frames: CorrelogramFrame[] | null = Array.isArray(item.frames)
        ? item.frames.map((f) => parseCorrFrame((f ?? {}) as Record<string, unknown>))
        : null;
      const mode: "acorr" | "xcorr" =
        String(item.mode ?? "acorr").trim().toLowerCase() === "xcorr" ? "xcorr" : "acorr";
      const bar_style: "stem" | "bar" =
        String(item.bar_style ?? "stem").trim().toLowerCase() === "bar" ? "bar" : "stem";
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "correlogram",
        mode,
        normed: item.normed !== false,
        fs: parseOptFiniteNumber(item.fs),
        ci: parseOptFiniteNumber(item.ci),
        show_peak: item.show_peak !== false,
        bar_style,
        linewidth: Math.max(0.8, Number(item.linewidth ?? 2.0)),
        marker_size: Math.max(1.5, Number(item.marker_size ?? 4.2)),
        lags: baseFr.lags,
        x: baseFr.x,
        values: baseFr.values,
        conf_bound: baseFr.conf_bound,
        peak_lag: baseFr.peak_lag,
        peak_x: baseFr.peak_x,
        peak_val: baseFr.peak_val,
        frames,
      };
    }

    if (kind === "polar") {
      const parsePolarLayers = (rawList: unknown): PolarLayerSpec[] => {
        if (!Array.isArray(rawList)) return [];
        return rawList.map((lyRaw) => {
          const ly = (lyRaw ?? {}) as Record<string, unknown>;
          const tRaw = String(ly.type ?? "line").trim().toLowerCase();
          const type: "line" | "bar" | "scatter" =
            tRaw === "bar" || tRaw === "scatter" ? tRaw : "line";
          const lsRaw = String(ly.linestyle ?? "solid").trim().toLowerCase();
          const linestyle: "solid" | "dashed" | "dotted" =
            lsRaw === "dashed" || lsRaw === "dotted" ? lsRaw : "solid";
          return {
            type,
            theta: Array.isArray(ly.theta) ? ly.theta.map((v) => Number(v ?? 0)) : [],
            r: Array.isArray(ly.r) ? ly.r.map((v) => Number(v ?? 0)) : [],
            bottom: Array.isArray(ly.bottom) ? ly.bottom.map((v) => Number(v ?? 0)) : [],
            width: Array.isArray(ly.width) ? ly.width.map((v) => Number(v ?? 25)) : [],
            sizes: Array.isArray(ly.sizes) ? ly.sizes.map((v) => Number(v ?? 4.5)) : [],
            point_colors: Array.isArray(ly.point_colors) ? ly.point_colors.map((v) => String(v ?? "")) : [],
            color: String(ly.color ?? ""),
            label: String(ly.label ?? ""),
            linewidth: Math.max(0.8, Number(ly.linewidth ?? 2.2)),
            linestyle,
            fill: Boolean(ly.fill),
            fill_alpha: Math.max(0, Math.min(0.85, Number(ly.fill_alpha ?? 0.24))),
            alpha: Math.max(0.05, Math.min(1, Number(ly.alpha ?? 0.9))),
          };
        });
      };
      const frames: PolarFrame[] | null = Array.isArray(item.frames)
        ? item.frames.map((frRaw) => {
            const fr = (frRaw ?? {}) as Record<string, unknown>;
            return { t: Number(fr.t ?? 0), layers: parsePolarLayers(fr.layers) };
          })
        : null;
      const thresholds: PolarThresholdSpec[] = Array.isArray(item.thresholds)
        ? item.thresholds.map((tRaw) => {
            const th = (tRaw ?? {}) as Record<string, unknown>;
            return {
              r: Number(th.r ?? 0),
              label: String(th.label ?? ""),
              color: String(th.color ?? "#f43f5e"),
              linestyle: String(th.linestyle ?? "dashed"),
              linewidth: Math.max(0.8, Number(th.linewidth ?? 1.6)),
            };
          })
        : [];
      const theta_unit: "rad" | "deg" =
        String(item.theta_unit ?? "rad").trim().toLowerCase() === "deg" ? "deg" : "rad";
      const lpRaw = String(item.legend_pos ?? "top").trim().toLowerCase();
      const legend_pos: "top" | "bottom" | "none" =
        lpRaw === "bottom" || lpRaw === "none" ? lpRaw : "top";
      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "polar",
        start_angle: Number(item.start_angle ?? 0),
        clockwise: Boolean(item.clockwise),
        theta_unit,
        theta_zero: String(item.theta_zero ?? "E"),
        compass: Boolean(item.compass),
        inner_radius: Math.max(0, Math.min(0.72, Number(item.inner_radius ?? 0))),
        rmin: parseOptFiniteNumber(item.rmin),
        rmax: parseOptFiniteNumber(item.rmax),
        rstep: parseOptFiniteNumber(item.rstep),
        show_grid: item.show_grid !== false,
        show_legend: Boolean(item.show_legend),
        legend_pos,
        layers: parsePolarLayers(item.layers),
        thresholds,
        frames,
      };
    }

    if (kind === "tex" || kind === "tex_calculator") {
      const parseTexNode = (rawNode: unknown): TexAstNode => {
        if (!rawNode || typeof rawNode !== "object") return { type: "row", items: [] };
        const n = rawNode as Record<string, unknown>;
        const t = String(n.type ?? "row");
        if (t === "row") {
          return {
            type: "row",
            items: Array.isArray(n.items) ? n.items.map(parseTexNode) : [],
          };
        }
        if (t === "sym") {
          const st = n.style === "italic" || n.style === "bold" ? n.style : "upright";
          return {
            type: "sym",
            value: String(n.value ?? ""),
            style: st,
            big: Boolean(n.big),
            op: Boolean(n.op),
            bin: Boolean(n.bin),
          };
        }
        if (t === "text") {
          const st = n.style === "italic" || n.style === "bold" ? n.style : "upright";
          return { type: "text", value: String(n.value ?? ""), style: st };
        }
        if (t === "space") return { type: "space", em: Number(n.em ?? 0.3) };
        if (t === "color") {
          return {
            type: "color",
            color: String(n.color ?? "#38bdf8"),
            body: parseTexNode(n.body),
          };
        }
        if (t === "accent") {
          return {
            type: "accent",
            accent: String(n.accent ?? "bar"),
            body: parseTexNode(n.body),
          };
        }
        if (t === "frac") {
          return {
            type: "frac",
            num: parseTexNode(n.num),
            den: parseTexNode(n.den),
            bar: n.bar !== false,
          };
        }
        if (t === "sqrt") {
          return {
            type: "sqrt",
            body: parseTexNode(n.body),
            index: n.index ? parseTexNode(n.index) : null,
          };
        }
        if (t === "script") {
          return {
            type: "script",
            base: parseTexNode(n.base),
            sub: n.sub ? parseTexNode(n.sub) : null,
            sup: n.sup ? parseTexNode(n.sup) : null,
            limits: Boolean(n.limits),
          };
        }
        if (t === "delim") {
          return {
            type: "delim",
            left: String(n.left ?? ""),
            right: String(n.right ?? ""),
            body: parseTexNode(n.body),
          };
        }
        if (t === "matrix") {
          const rows = Array.isArray(n.rows)
            ? n.rows.map((r) => (Array.isArray(r) ? r.map(parseTexNode) : []))
            : [];
          return {
            type: "matrix",
            left: String(n.left ?? "("),
            right: String(n.right ?? ")"),
            rows,
          };
        }
        return { type: "row", items: [] };
      };
      const parseTexLines = (arr: unknown): TexLineSpec[] => {
        if (!Array.isArray(arr)) return [];
        return arr
          .filter((it) => it && typeof it === "object")
          .map((it, li) => {
            const o = it as Record<string, unknown>;
            let semantic: TexLineSemantic | null = null;
            if (o.semantic && typeof o.semantic === "object") {
              const sm = o.semantic as Record<string, unknown>;
              const sk = String(sm.kind ?? "");
              if (sk === "fn_def") {
                semantic = {
                  kind: "fn_def",
                  fn_name: String(sm.fn_name ?? "f"),
                  var: String(sm.var ?? "x"),
                  expr: String(sm.expr ?? ""),
                };
              } else if (sk === "fn_eval") {
                const xv = Number(sm.x);
                const yv = Number(sm.y);
                if (Number.isFinite(xv) && Number.isFinite(yv)) {
                  semantic = {
                    kind: "fn_eval",
                    fn_name: String(sm.fn_name ?? "f"),
                    x: xv,
                    y: yv,
                    auto_completed: Boolean(sm.auto_completed),
                  };
                }
              } else if (sk === "integral_eval") {
                const av = Number(sm.a);
                const bv = Number(sm.b);
                const vv = Number(sm.value);
                if (Number.isFinite(av) && Number.isFinite(bv) && Number.isFinite(vv)) {
                  semantic = {
                    kind: "integral_eval",
                    fn_name: String(sm.fn_name ?? "f"),
                    a: av,
                    b: bv,
                    value: vv,
                    auto_completed: Boolean(sm.auto_completed),
                  };
                }
              } else if (sk === "expr_eval") {
                const vv = Number(sm.value);
                if (Number.isFinite(vv)) {
                  semantic = {
                    kind: "expr_eval",
                    value: vv,
                    auto_completed: Boolean(sm.auto_completed),
                  };
                }
              }
            }
            return {
              id: String(o.id ?? `line_${li}`),
              index: Number(o.index ?? li),
              raw: String(o.raw ?? ""),
              display_raw: typeof o.display_raw === "string" ? o.display_raw : String(o.raw ?? ""),
              ast: parseTexNode(o.ast),
              semantic,
              note: String(o.note ?? ""),
              color: typeof o.color === "string" ? o.color : null,
              highlighted: Boolean(o.highlighted),
            };
          });
      };
      const alRaw = String(item.align ?? "center").trim().toLowerCase();
      const align: "left" | "center" | "right" =
        alRaw === "left" || alRaw === "right" ? alRaw : "center";
      const frames: TexFrameSpec[] | null = Array.isArray(item.frames)
        ? item.frames.map((fr) => {
            const f = (fr ?? {}) as Record<string, unknown>;
            return { lines: parseTexLines(f.lines) };
          })
        : null;
      if (kind === "tex_calculator") {
        const rawLines = Array.isArray(item.lines) ? item.lines : [];
        const baseLines = parseTexLines(rawLines);
        const calcLines: TexCalculatorLineSpec[] = baseLines.map((bl, li) => {
          const o = (rawLines[li] && typeof rawLines[li] === "object"
            ? rawLines[li]
            : {}) as Record<string, unknown>;
          return {
            ...bl,
            default: String(o.default ?? bl.raw),
            edited: String(o.edited ?? ""),
            editable: o.editable !== false,
            calculated: typeof o.calculated === "string" ? o.calculated : null,
            committed: o.committed !== false,
            user_added: Boolean(o.user_added),
          };
        });
        return {
          ...parseBaseCellFields(item, idx, styleObj),
          kind: "tex_calculator",
          add: item.add !== false,
          align,
          font_size: Math.max(10, Math.min(64, Number(item.font_size ?? 20))),
          line_spacing: Math.max(1.1, Math.min(3.0, Number(item.line_spacing ?? 1.65))),
          numbered: Boolean(item.numbered),
          lines: calcLines,
        };
      }
      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "tex",
        align,
        font_size: Math.max(10, Math.min(64, Number(item.font_size ?? 20))),
        line_spacing: Math.max(1.1, Math.min(3.0, Number(item.line_spacing ?? 1.6))),
        numbered: Boolean(item.numbered),
        lines: parseTexLines(item.lines),
        frames,
      };
    }

    if (kind === "broken_barh") {
      const icons = parseIconsRecord(item.icons);
      const rawLanes = Array.isArray(item.lanes) ? item.lanes : [];
      const lanes: BrokenBarhLaneSpec[] = rawLanes
        .filter((l) => l && typeof l === "object")
        .map((l, li) => {
          const o = l as Record<string, unknown>;
          const rawSegs = Array.isArray(o.segments) ? o.segments : [];
          const segments: BrokenBarhSegmentSpec[] = rawSegs
            .filter((sg) => sg && typeof sg === "object")
            .map((sg) => {
              const sObj = sg as Record<string, unknown>;
              const pRaw = parseOptFiniteNumber(sObj.progress);
              return {
                start: Number(sObj.start ?? 0),
                duration: Math.max(0, Number(sObj.duration ?? 0)),
                label: String(sObj.label ?? ""),
                color: typeof sObj.color === "string" ? sObj.color : null,
                progress: pRaw !== null ? Math.max(0, Math.min(1, pRaw)) : null,
                icon_id: typeof sObj.icon_id === "string" ? sObj.icon_id : null,
                group: String(sObj.group ?? ""),
              };
            });
          return {
            id: String(o.id ?? `lane_${li}`),
            index: Number(o.index ?? li),
            label: String(o.label ?? `Task ${li + 1}`),
            y: Number(o.y ?? li),
            height: Math.max(0.1, Number(o.height ?? 0.68)),
            color: typeof o.color === "string" ? o.color : null,
            icon_id: typeof o.icon_id === "string" ? o.icon_id : null,
            group: String(o.group ?? ""),
            segments,
          };
        });
      const rawMs = Array.isArray(item.milestones) ? item.milestones : [];
      const milestones: BrokenBarhMilestoneSpec[] = rawMs
        .filter((m) => m && typeof m === "object")
        .map((m, mi) => {
          const o = m as Record<string, unknown>;
          const symRaw = String(o.symbol ?? "diamond").toLowerCase();
          const symbol: BrokenBarhMilestoneSpec["symbol"] =
            symRaw === "star" || symRaw === "flag" || symRaw === "triangle" || symRaw === "circle"
              ? symRaw
              : "diamond";
          return {
            id: String(o.id ?? `ms_${mi}`),
            x: Number(o.x ?? 0),
            y: Number(o.y ?? 0),
            lane_index: typeof o.lane_index === "number" ? o.lane_index : null,
            label: String(o.label ?? ""),
            symbol,
            color: typeof o.color === "string" ? o.color : "#f59e0b",
            icon_id: typeof o.icon_id === "string" ? o.icon_id : null,
            vline: Boolean(o.vline),
          };
        });
      return {
        ...parseAxis2DBaseFields(item, idx, styleObj),
        kind: "broken_barh",
        track: item.track !== false,
        show_labels: item.show_labels !== false,
        bar_radius: Math.max(0, Number(item.bar_radius ?? 6)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.9))),
        unit: String(item.unit ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        icons,
        lanes,
        milestones,
      };
    }

    if (kind === "table") {
      const icons = parseIconsRecord(item.icons);
      const cols = Array.isArray(item.columns) ? item.columns.map((c) => String(c)) : [];
      const rowsRaw = Array.isArray(item.rows) ? item.rows : [];
      const rows = rowsRaw.map((r) =>
        Array.isArray(r)
          ? r.map((v) =>
              typeof v === "number" || typeof v === "boolean" ? v : String(v ?? ""),
            )
          : [],
      );
      const alRaw = String(item.align ?? "auto").toLowerCase();
      const align: TableCellSpec["align"] =
        alRaw === "left" || alRaw === "center" || alRaw === "right" ? alRaw : "auto";
      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "table",
        columns: cols,
        rows,
        row_labels: Array.isArray(item.row_labels)
          ? item.row_labels.map((rl) => String(rl))
          : [],
        editable: Boolean(item.editable),
        add_rows: Boolean(item.add_rows),
        add_columns: Boolean(item.add_columns),
        import_csv: Boolean(item.import_csv),
        sortable: item.sortable !== false,
        striped: item.striped !== false,
        align,
        precision: Math.max(0, Math.min(8, Number(item.precision ?? 2))),
        row_icon_ids: Array.isArray(item.row_icon_ids)
          ? item.row_icon_ids.map((id) => (typeof id === "string" ? id : null))
          : [],
        icons,
      };
    }

    if (kind === "gauge") {
      const icons = parseIconsRecord(item.icons);
      const rawTh = Array.isArray(item.thresholds) ? item.thresholds : [];
      const thresholds: GaugeThresholdSpec[] = rawTh
        .filter((t) => t && typeof t === "object")
        .map((t) => {
          const o = t as Record<string, unknown>;
          return {
            value: Number(o.value ?? 0),
            color: String(o.color ?? "#38bdf8"),
          };
        });
      const parseItems = (raw: unknown): GaugeItemSpec[] =>
        Array.isArray(raw)
          ? raw
              .filter((x) => x && typeof x === "object")
              .map((x) => {
                const o = x as Record<string, unknown>;
                return {
                  label: String(o.label ?? ""),
                  value: Number(o.value ?? 0),
                  color: String(o.color ?? "#38bdf8"),
                  icon_id: typeof o.icon_id === "string" ? o.icon_id : null,
                };
              })
          : [];
      const rawFrames = Array.isArray(item.frames) ? item.frames : null;
      const frames = rawFrames
        ? rawFrames
            .filter((f) => f && typeof f === "object")
            .map((f) => ({ items: parseItems((f as Record<string, unknown>).items) }))
        : null;
      const modeRaw = String(item.mode ?? "radial").toLowerCase();
      const bsRaw = String(item.bar_style ?? "gradient").toLowerCase();
      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "gauge",
        mode: modeRaw === "bar" ? "bar" : "radial",
        orientation: String(item.orientation ?? "h").toLowerCase() === "v" ? "v" : "h",
        bar_style: bsRaw === "lcd" || bsRaw === "basic" ? bsRaw : "gradient",
        segments: Math.max(6, Math.min(60, Number(item.segments ?? 24))),
        min: Number(item.min ?? 0),
        max: Number(item.max ?? 100),
        thresholds,
        show_thresholds: item.show_thresholds !== false,
        needle: Boolean(item.needle),
        reference:
          typeof item.reference === "string" || typeof item.reference === "number"
            ? item.reference
            : null,
        concentric: item.concentric !== false,
        start_angle: Number(item.start_angle ?? 150),
        end_angle: Number(item.end_angle ?? 390),
        items: parseItems(item.items),
        frames,
        unit: String(item.unit ?? ""),
        prefix: String(item.prefix ?? ""),
        precision: typeof item.precision === "number" ? item.precision : null,
        icons,
      };
    }

    if (kind === "state_timeline") {
      const icons = parseIconsRecord(item.icons);
      const rawLanes = Array.isArray(item.lanes) ? item.lanes : [];
      const lanes: StateTimelineLaneSpec[] = rawLanes
        .filter((l) => l && typeof l === "object")
        .map((l, li) => {
          const o = l as Record<string, unknown>;
          const segs = Array.isArray(o.segments)
            ? o.segments
                .filter((sg) => sg && typeof sg === "object")
                .map((sg) => {
                  const s = sg as Record<string, unknown>;
                  return {
                    start: Number(s.start ?? 0),
                    end: Number(s.end ?? 1),
                    state: String(s.state ?? ""),
                    color: String(s.color ?? "#38bdf8"),
                    predicted: Boolean(s.predicted),
                  };
                })
            : [];
          return {
            id: String(o.id ?? `lane_${li}`),
            label: String(o.label ?? ""),
            icon_id: typeof o.icon_id === "string" ? o.icon_id : null,
            segments: segs,
          };
        });
      const rawLeg = Array.isArray(item.state_legend) ? item.state_legend : [];
      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "state_timeline",
        xlabel: String(item.xlabel ?? ""),
        ylabel: String(item.ylabel ?? ""),
        grid: item.grid !== false,
        legend: normalizeLegendPosition(item.legend),
        lanes,
        state_legend: rawLeg
          .filter((x) => x && typeof x === "object")
          .map((x) => ({
            label: String((x as Record<string, unknown>).label ?? ""),
            color: String((x as Record<string, unknown>).color ?? "#38bdf8"),
          })),
        prediction_start:
          typeof item.prediction_start === "number" ? item.prediction_start : null,
        prediction_alpha: Math.max(0.15, Math.min(0.85, Number(item.prediction_alpha ?? 0.38))),
        prediction_label: String(item.prediction_label ?? "Forecast"),
        show_labels: item.show_labels !== false,
        row_height: Math.max(0.3, Math.min(0.95, Number(item.row_height ?? 0.72))),
        bar_radius: Math.max(0, Number(item.bar_radius ?? 5)),
        unit: String(item.unit ?? ""),
        icons,
      };
    }

    if (kind === "status_history") {
      const icons = parseIconsRecord(item.icons);
      const rawRows = Array.isArray(item.rows) ? item.rows : [];
      const rows: StatusHistoryRowSpec[] = rawRows
        .filter((r) => r && typeof r === "object")
        .map((r, ri) => {
          const o = r as Record<string, unknown>;
          const cells = Array.isArray(o.cells)
            ? o.cells
                .filter((c) => c && typeof c === "object")
                .map((c) => {
                  const co = c as Record<string, unknown>;
                  return {
                    state: String(co.state ?? ""),
                    color: String(co.color ?? "#334155"),
                    predicted: Boolean(co.predicted),
                  };
                })
            : [];
          return {
            id: String(o.id ?? `row_${ri}`),
            label: String(o.label ?? ""),
            icon_id: typeof o.icon_id === "string" ? o.icon_id : null,
            cells,
          };
        });
      const rawLeg = Array.isArray(item.state_legend) ? item.state_legend : [];
      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "status_history",
        xlabel: String(item.xlabel ?? ""),
        ylabel: String(item.ylabel ?? ""),
        grid: Boolean(item.grid),
        legend: normalizeLegendPosition(item.legend),
        columns: Array.isArray(item.columns) ? item.columns.map((c) => String(c)) : [],
        rows,
        state_legend: rawLeg
          .filter((x) => x && typeof x === "object")
          .map((x) => ({
            label: String((x as Record<string, unknown>).label ?? ""),
            color: String((x as Record<string, unknown>).color ?? "#38bdf8"),
          })),
        prediction_start_col:
          typeof item.prediction_start_col === "number" ? item.prediction_start_col : null,
        prediction_alpha: Math.max(0.15, Math.min(0.85, Number(item.prediction_alpha ?? 0.36))),
        prediction_label: String(item.prediction_label ?? "Forecast"),
        show_values: Boolean(item.show_values),
        cell_radius: Math.max(0, Number(item.cell_radius ?? 4)),
        icons,
      };
    }

    if (kind === "pavage") {
      const parsePts = (raw: unknown): Array<[number, number]> =>
        Array.isArray(raw)
          ? raw
              .filter((p) => Array.isArray(p) && p.length >= 2)
              .map((p) => [Number(p[0]), Number(p[1])] as [number, number])
          : [];
      const pieces: PavagePieceSpec[] = Array.isArray(item.pieces)
        ? item.pieces.map((pRaw) => {
            const pr =
              pRaw && typeof pRaw === "object"
                ? (pRaw as Record<string, unknown>)
                : {};
            return {
              op: pr.op === "subtract" ? "subtract" : "add",
              shape: String(pr.shape ?? "polygon"),
              offset: Array.isArray(pr.offset) && pr.offset.length >= 2
                ? [Number(pr.offset[0]), Number(pr.offset[1])]
                : [0, 0],
              scale: Number(pr.scale ?? 1),
              rotate: Number(pr.rotate ?? 0),
              color: typeof pr.color === "string" ? pr.color : null,
              polygon: parsePts(pr.polygon),
            };
          })
        : [];
      const details: PavageDetailSpec[] = Array.isArray(item.details)
        ? item.details
            .map((dRaw): PavageDetailSpec | null => {
              const dr =
                dRaw && typeof dRaw === "object"
                  ? (dRaw as Record<string, unknown>)
                  : {};
              if (dr.kind === "circle") {
                return {
                  kind: "circle",
                  x: Number(dr.x ?? 0),
                  y: Number(dr.y ?? 0),
                  r: Number(dr.r ?? 0.05),
                  fill: String(dr.fill ?? "#ffffff"),
                };
              }
              if (dr.kind === "polyline") {
                return {
                  kind: "polyline",
                  points: parsePts(dr.points),
                  stroke: String(dr.stroke ?? "#0f172a"),
                  width: Number(dr.width ?? 1.5),
                };
              }
              return null;
            })
            .filter((d): d is PavageDetailSpec => d !== null)
        : [];
      const chkRaw =
        item.check && typeof item.check === "object"
          ? (item.check as Record<string, unknown>)
          : {};
      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "pavage",
        tile_name: String(item.tile_name ?? "Tile"),
        polygon: parsePts(item.polygon),
        escher_left: parsePts(item.escher_left),
        escher_bottom: parsePts(item.escher_bottom),
        pieces,
        details,
        v1: Array.isArray(item.v1) && item.v1.length >= 2 ? [Number(item.v1[0]), Number(item.v1[1])] : [1, 0],
        v2: Array.isArray(item.v2) && item.v2.length >= 2 ? [Number(item.v2[0]), Number(item.v2[1])] : [0, 1],
        repeat: Array.isArray(item.repeat) && item.repeat.length >= 2
          ? [Math.max(1, Number(item.repeat[0])), Math.max(1, Number(item.repeat[1]))]
          : [5, 4],
        infinite: Boolean(item.infinite ?? false),
        colors: Array.isArray(item.colors) ? item.colors.map((c) => String(c)) : ["#38bdf8", "#a855f7", "#10b981", "#f59e0b"],
        show_vectors: Boolean(item.show_vectors ?? true),
        show_checker: Boolean(item.show_checker ?? true),
        editable: Boolean(item.editable ?? false),
        edge_color: String(item.edge_color ?? "#0f172a"),
        linewidth: Math.max(0.4, Number(item.linewidth ?? 1.4)),
        alpha: Math.max(0.15, Math.min(1, Number(item.alpha ?? 0.92))),
        check: {
          valid: Boolean(chkRaw.valid ?? true),
          coverage: Number(chkRaw.coverage ?? 1),
          overlap: Number(chkRaw.overlap ?? 0),
          gap: Number(chkRaw.gap ?? 0),
          message: String(chkRaw.message ?? ""),
        },
      };
    }

    if (kind === "model") {
      const mRaw = String(item.mode ?? "solid").trim().toLowerCase();
      const mode: "solid" | "wireframe" | "both" | "xray" =
        mRaw === "wireframe" || mRaw === "both" || mRaw === "xray" ? mRaw : "solid";
      const eRaw = String(item.exposition ?? "fix").trim().toLowerCase();
      const exposition: "static" | "fix" | "rotate" =
        eRaw === "static" || eRaw === "rotate" ? eRaw : "fix";
      const vertices: Array<[number, number, number]> = Array.isArray(item.vertices)
        ? item.vertices
            .filter((v) => Array.isArray(v) && v.length >= 3)
            .map((v) => [Number(v[0]), Number(v[1]), Number(v[2])] as [number, number, number])
        : [];
      const faces: Array<[number, number, number]> = Array.isArray(item.faces)
        ? item.faces
            .filter((f) => Array.isArray(f) && f.length >= 3)
            .map((f) => [Number(f[0]), Number(f[1]), Number(f[2])] as [number, number, number])
        : [];
      const face_colors: string[] = Array.isArray(item.face_colors)
        ? item.face_colors.map((c) => String(c ?? "#38bdf8"))
        : [];
      return {
        ...parseSpace3DBaseFields(item, idx, styleObj),
        kind: "model",
        mode,
        exposition,
        rotate_speed: Number(item.rotate_speed ?? 36),
        rotate_angle: 0,
        texture: typeof item.texture === "string" ? item.texture : null,
        edge_color: typeof item.edge_color === "string" ? item.edge_color : null,
        linewidth: Math.max(0.5, Number(item.linewidth ?? 1.4)),
        alpha: Math.max(0.1, Math.min(1, Number(item.alpha ?? 0.94))),
        show_axes: Boolean(item.show_axes ?? false),
        vertices,
        faces,
        face_colors,
      };
    }

    if (kind === "flame_graph") {
      const dirRaw = String(item.direction ?? "icicle").trim().toLowerCase();
      const direction: "flame" | "icicle" =
        dirRaw === "flame" || dirRaw === "up" || dirRaw === "bottom"
          ? "flame"
          : "icicle";
      const palRaw = String(item.palette ?? "package").trim().toLowerCase();
      const palette: "package" | "flame" | "diff" =
        palRaw === "flame" || palRaw === "diff" ? palRaw : "package";
      const frames: FlameGraphFrameSpec[] = Array.isArray(item.frames)
        ? item.frames.map((fRaw, fIdx) => {
            const fr =
              fRaw && typeof fRaw === "object"
                ? (fRaw as Record<string, unknown>)
                : {};
            return {
              id: String(fr.id ?? `fg_${fIdx}`),
              parent_id: typeof fr.parent_id === "string" ? fr.parent_id : null,
              name: String(fr.name ?? `fn_${fIdx}`),
              path: String(fr.path ?? fr.name ?? ""),
              package: String(fr.package ?? "app"),
              depth: Math.max(0, Number(fr.depth ?? 0)),
              x0: Math.max(0, Math.min(1, Number(fr.x0 ?? 0))),
              x1: Math.max(0, Math.min(1, Number(fr.x1 ?? 1))),
              value: Math.max(0, Number(fr.value ?? 0)),
              self_value: Math.max(0, Number(fr.self_value ?? 0)),
              pct: Math.max(0, Number(fr.pct ?? 0)),
              diff:
                typeof fr.diff === "number" && Number.isFinite(fr.diff)
                  ? fr.diff
                  : null,
              link:
                typeof fr.link === "string" && fr.link.trim()
                  ? fr.link.trim()
                  : null,
              color: String(fr.color ?? "#38bdf8"),
            };
          })
        : [];
      const package_legend = Array.isArray(item.package_legend)
        ? item.package_legend.map((lRaw) => {
            const lr =
              lRaw && typeof lRaw === "object"
                ? (lRaw as Record<string, unknown>)
                : {};
            return {
              label: String(lr.label ?? ""),
              color: String(lr.color ?? "#38bdf8"),
            };
          })
        : [];
      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "flame_graph",
        direction,
        palette,
        unit: String(item.unit ?? "ms"),
        frames,
        package_legend,
        total_value: Math.max(0, Number(item.total_value ?? 0)),
        max_depth: Math.max(0, Number(item.max_depth ?? 0)),
      };
    }

    if (kind === "traces") {
      const spans: TracesSpanSpec[] = Array.isArray(item.spans)
        ? item.spans.map((sRaw, sIdx) => {
            const sr =
              sRaw && typeof sRaw === "object"
                ? (sRaw as Record<string, unknown>)
                : {};
            const stRaw = String(sr.status ?? "ok").trim().toLowerCase();
            const status: "ok" | "warn" | "error" =
              stRaw === "error" || stRaw === "err" || stRaw === "crit"
                ? "error"
                : stRaw === "warn" || stRaw === "warning"
                  ? "warn"
                  : "ok";
            const tags: Record<string, string> = {};
            if (sr.tags && typeof sr.tags === "object") {
              for (const [tk, tv] of Object.entries(sr.tags as Record<string, unknown>)) {
                tags[tk] = String(tv);
              }
            }
            return {
              id: String(sr.id ?? `sp_${sIdx}`),
              name: String(sr.name ?? sr.id ?? `Span ${sIdx + 1}`),
              parent: typeof sr.parent === "string" ? sr.parent : null,
              depth: Math.max(0, Number(sr.depth ?? 0)),
              has_children: Boolean(sr.has_children ?? false),
              start: Math.max(0, Number(sr.start ?? 0)),
              duration: Math.max(0, Number(sr.duration ?? 0)),
              self_time: Math.max(0, Number(sr.self_time ?? sr.duration ?? 0)),
              service: String(sr.service ?? "default"),
              description: String(sr.description ?? ""),
              link: typeof sr.link === "string" && sr.link.trim() ? sr.link.trim() : null,
              status,
              color: String(sr.color ?? "#38bdf8"),
              icon_id: typeof sr.icon_id === "string" ? sr.icon_id : null,
              on_critical_path: Boolean(sr.on_critical_path ?? false),
              tags,
            };
          })
        : [];
      const service_legend = Array.isArray(item.service_legend)
        ? item.service_legend.map((lRaw) => {
            const lr =
              lRaw && typeof lRaw === "object"
                ? (lRaw as Record<string, unknown>)
                : {};
            return {
              label: String(lr.label ?? ""),
              color: String(lr.color ?? "#38bdf8"),
            };
          })
        : [];
      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "traces",
        unit: String(item.unit ?? "ms"),
        critical_path: Boolean(item.critical_path ?? true),
        show_duration: Boolean(item.show_duration ?? true),
        show_service: Boolean(item.show_service ?? true),
        spans,
        service_legend,
        t_min: Number(item.t_min ?? 0),
        t_max: Number(item.t_max ?? 1),
        icons: parseIconsRecord(item.icons),
      };
    }

    if (kind === "candlestick") {
      const rawC = Array.isArray(item.candles) ? item.candles : [];
      const candles: CandleItemSpec[] = rawC
        .filter((c) => c && typeof c === "object")
        .map((c, ci) => {
          const o = c as Record<string, unknown>;
          return {
            x: String(o.x ?? ci),
            o: Number(o.o ?? 0),
            h: Number(o.h ?? 0),
            l: Number(o.l ?? 0),
            c: Number(o.c ?? 0),
            v: typeof o.v === "number" ? o.v : null,
            predicted: Boolean(o.predicted),
          };
        });
      const rawMa = Array.isArray(item.ma_lines) ? item.ma_lines : [];
      const ma_lines: CandleMaSpec[] = rawMa
        .filter((m) => m && typeof m === "object")
        .map((m) => {
          const o = m as Record<string, unknown>;
          return {
            label: String(o.label ?? "MA"),
            window: Number(o.window ?? 5),
            color: String(o.color ?? "#38bdf8"),
            values: Array.isArray(o.values)
              ? o.values.map((v) => (typeof v === "number" && Number.isFinite(v) ? v : null))
              : [],
          };
        });
      return {
        ...parseBaseCellFields(item, idx, styleObj),
        kind: "candlestick",
        xlabel: String(item.xlabel ?? ""),
        ylabel: String(item.ylabel ?? ""),
        grid: item.grid !== false,
        legend: normalizeLegendPosition(item.legend),
        candles,
        ma_lines,
        up_color: String(item.up_color ?? "#22c55e"),
        down_color: String(item.down_color ?? "#ef4444"),
        show_volume: Boolean(item.show_volume),
        prediction_start_idx:
          typeof item.prediction_start_idx === "number" ? item.prediction_start_idx : null,
        prediction_alpha: Math.max(0.15, Math.min(0.85, Number(item.prediction_alpha ?? 0.36))),
        prediction_label: String(item.prediction_label ?? "Forecast"),
        unit: String(item.unit ?? ""),
        precision: Math.max(0, Math.min(6, Number(item.precision ?? 2))),
      };
    }

    const val = Number(item.value ?? 0);
    const precision =
      typeof item.precision === "number" ? item.precision : null;
    const prefix = String(item.prefix ?? "");
    return {
      ...parseBaseCellFields(item, idx, styleObj),
      kind: "number",
      value: val,
      formatted:
        typeof item.formatted === "string"
          ? item.formatted
          : formatNumberValue(val, precision, prefix),
      unit: String(item.unit ?? ""),
      precision,
      prefix,
      frames: Array.isArray(item.frames)
        ? item.frames.map((n) => Number(n))
        : null,
    };
  });

  const icons = parseIconsRecord(obj.icons);
  for (const c of cells) {
    if ("icons" in c && c.icons) {
      Object.assign(icons, c.icons);
    }
    if ("thresholds" in c) {
      for (const th of c.thresholds) {
        if (th.icon_id && th.icon_spec) {
          icons[th.icon_id] = th.icon_spec;
        } else if (th.icon_id && !th.icon_spec && icons[th.icon_id]) {
          th.icon_spec = icons[th.icon_id]!;
        }
      }
    }
  }

  const styleOverridesRaw = obj.style_overrides;
  const style_overrides =
    styleOverridesRaw &&
    typeof styleOverridesRaw === "object" &&
    !Array.isArray(styleOverridesRaw)
      ? { ...(styleOverridesRaw as Record<string, unknown>) }
      : undefined;

  return {
    version: String(obj.version ?? "0.1"),
    id: String(obj.id ?? "fig_default"),
    title: String(obj.title ?? ""),
    subtitle: String(obj.subtitle ?? ""),
    link: typeof obj.link === "string" && obj.link.trim() ? obj.link.trim() : null,
    link_label: String(obj.link_label ?? ""),
    rows,
    cols,
    size: [width, height],
    fps: Math.max(1, Number(obj.fps ?? 30)),
    dynamic: Boolean(obj.dynamic ?? cells.some((c) => c.dynamic)),
    theme,
    ...(style_overrides ? { style_overrides } : {}),
    toolbar,
    icons,
    cells,
  };
}

export function applyTickMessage(spec: FigureSpec, msg: TickMessage): void {
  const byId = new Map(spec.cells.map((c) => [c.id, c]));
  for (const upd of msg.updates) {
    const cell = byId.get(upd.id);
    if (!cell) continue;
    if (cell.kind === "number" && typeof upd.value === "number") {
      cell.value = upd.value;
      cell.formatted =
        upd.formatted ??
        formatNumberValue(upd.value, cell.precision, cell.prefix);
    } else if (cell.kind === "plot") {
      if (Array.isArray(upd.series_data)) {
        upd.series_data.forEach((sd, i) => {
          const target = cell.series[i];
          if (target && sd.x && sd.y) {
            target.x = sd.x;
            target.y = sd.y;
          }
        });
      }
      if (Array.isArray(upd.bands_data)) {
        upd.bands_data.forEach((bd, i) => {
          const targetB = cell.bands[i];
          if (targetB && bd.c && bd.v1 && bd.v2) {
            targetB.c = bd.c;
            targetB.v1 = bd.v1;
            targetB.v2 = bd.v2;
            if (bd.where !== undefined) targetB.where = bd.where;
          }
        });
      }
    } else if (cell.kind === "scatter" && Array.isArray(upd.series_data)) {
      upd.series_data.forEach((sd, i) => {
        const target = cell.series[i];
        if (target && sd.x && sd.y) {
          target.x = sd.x;
          target.y = sd.y;
          if (sd.sizes) target.sizes = sd.sizes;
          if (sd.colors) target.colors = sd.colors;
          if (sd.markers) target.markers = sd.markers.map((m) => normalizeScatterMarker(m));
        }
      });
    } else if (cell.kind === "bar" && Array.isArray(upd.series_data)) {
      if (Array.isArray(upd.categories)) {
        cell.categories = upd.categories;
      }
      upd.series_data.forEach((sd, i) => {
        const target = cell.series[i];
        if (target && Array.isArray(sd.values)) {
          target.values = sd.values;
          if (sd.bases) target.bases = sd.bases;
          if (sd.totals) target.totals = sd.totals;
          if (sd.colors) target.colors = sd.colors;
          if (sd.icons) target.icons = sd.icons;
          if (sd.slots) target.slots = sd.slots;
          if (sd.uids) target.uids = sd.uids;
        }
      });
    } else if (cell.kind === "stem" && Array.isArray(upd.series_data)) {
      if (Array.isArray(upd.categories)) {
        cell.categories = upd.categories;
      }
      upd.series_data.forEach((sd, i) => {
        const target = cell.series[i];
        if (target && sd.x && sd.y) {
          target.x = sd.x;
          target.y = sd.y;
          if (sd.sizes) target.sizes = sd.sizes;
          if (sd.colors) target.colors = sd.colors;
          if (sd.markers) {
            target.markers = sd.markers.map((m) => normalizeScatterMarker(m));
          }
        }
      });
    } else if (cell.kind === "step" && Array.isArray(upd.series_data)) {
      upd.series_data.forEach((sd, i) => {
        const target = cell.series[i];
        if (target && sd.x && sd.y) {
          target.x = sd.x;
          target.y = sd.y;
        }
      });
    } else if (cell.kind === "hist2d") {
      if (Array.isArray(upd.x_edges)) cell.x_edges = upd.x_edges;
      if (Array.isArray(upd.y_edges)) cell.y_edges = upd.y_edges;
      if (Array.isArray(upd.grid_values)) cell.grid_values = upd.grid_values;
      if (typeof upd.total_samples === "number") cell.total_samples = upd.total_samples;
    } else if (cell.kind === "hist" && Array.isArray(upd.series_data)) {
      upd.series_data.forEach((sd, i) => {
        const target = cell.series[i];
        if (target && Array.isArray(sd.edges) && Array.isArray(sd.values)) {
          target.edges = sd.edges;
          target.values = sd.values;
          if (sd.kde_x) target.kde_x = sd.kde_x;
          if (sd.kde_y) target.kde_y = sd.kde_y;
          if (sd.colors) target.colors = sd.colors;
          if (sd.slots) target.slots = sd.slots;
          if (sd.uids) target.uids = sd.uids;
        }
      });
    } else if (cell.kind === "hexbin") {
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (typeof upd.hex_rx === "number") cell.hex_rx = upd.hex_rx;
      if (typeof upd.hex_ry === "number") cell.hex_ry = upd.hex_ry;
      if (Array.isArray(upd.hex_bins)) cell.hex_bins = upd.hex_bins;
      if (typeof upd.total_samples === "number") cell.total_samples = upd.total_samples;
    } else if (cell.kind === "boxplot") {
      if (Array.isArray(upd.categories)) cell.categories = upd.categories;
      if (Array.isArray(upd.boxes)) cell.boxes = upd.boxes;
    } else if (cell.kind === "violinplot") {
      if (Array.isArray(upd.categories)) cell.categories = upd.categories;
      if (Array.isArray(upd.violins)) cell.violins = upd.violins;
    } else if (cell.kind === "errorbar" && Array.isArray(upd.series_data)) {
      if (Array.isArray(upd.categories)) cell.categories = upd.categories;
      upd.series_data.forEach((sd, i) => {
        const target = cell.series[i];
        if (target && sd.x && sd.y) {
          target.x = sd.x;
          target.y = sd.y;
          if (sd.xerr_lo) target.xerr_lo = sd.xerr_lo;
          if (sd.xerr_hi) target.xerr_hi = sd.xerr_hi;
          if (sd.yerr_lo) target.yerr_lo = sd.yerr_lo;
          if (sd.yerr_hi) target.yerr_hi = sd.yerr_hi;
          if (sd.sizes) target.sizes = sd.sizes;
          if (sd.colors) target.colors = sd.colors;
          if (sd.markers) {
            target.markers = sd.markers.map((m) => normalizeScatterMarker(m));
          }
        }
      });
    } else if (cell.kind === "eventplot") {
      if (Array.isArray(upd.categories)) cell.categories = upd.categories;
      if (Array.isArray(upd.lanes)) cell.lanes = upd.lanes;
      if (Array.isArray(upd.rate_x)) cell.rate_x = upd.rate_x;
      if (Array.isArray(upd.rate_y)) cell.rate_y = upd.rate_y;
    } else if (cell.kind === "ecdf") {
      if (Array.isArray(upd.ecdf_series)) cell.series = upd.ecdf_series;
    } else if (cell.kind === "pie") {
      if (typeof upd.total === "number") cell.total = upd.total;
      if (Array.isArray(upd.slices)) cell.slices = upd.slices;
    } else if (cell.kind === "geomap") {
      if (Array.isArray(upd.route_progress)) {
        upd.route_progress.forEach((p, idx) => {
          if (cell.routes[idx]) {
            cell.routes[idx]!.progress = Math.max(0, Math.min(1, Number(p)));
          }
        });
      }
      if (upd.country_fills && typeof upd.country_fills === "object") {
        for (const c of cell.countries) {
          if (c.iso2 in upd.country_fills) {
            c.fill = upd.country_fills[c.iso2] ?? null;
          }
        }
      }
    } else if (cell.kind === "image") {
      if (typeof upd.data_url === "string") cell.data_url = upd.data_url;
      if (typeof upd.img_width === "number") cell.img_width = upd.img_width;
      if (typeof upd.img_height === "number") cell.img_height = upd.img_height;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
      if (upd.scalar_grid !== undefined) cell.scalar_grid = upd.scalar_grid;
    } else if (cell.kind === "radar") {
      if (Array.isArray(upd.radar_axes)) cell.axes = upd.radar_axes;
      if (Array.isArray(upd.radar_series)) cell.series = upd.radar_series;
      if (Array.isArray(upd.ring_ticks)) cell.ring_ticks = upd.ring_ticks;
    } else if (cell.kind === "node_graph") {
      if (typeof upd.packet_phase === "number") cell.packet_phase = upd.packet_phase;
      if (typeof upd.walk_time === "number") cell.walk_time = upd.walk_time;
    } else if (cell.kind === "colormesh") {
      if (Array.isArray(upd.x_edges)) cell.x_edges = upd.x_edges;
      if (Array.isArray(upd.y_edges)) cell.y_edges = upd.y_edges;
      if (upd.x_grid !== undefined) cell.x_grid = upd.x_grid;
      if (upd.y_grid !== undefined) cell.y_grid = upd.y_grid;
      if (Array.isArray(upd.values)) cell.values = upd.values;
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
    } else if (cell.kind === "matrix") {
      if (typeof upd.nrows === "number") cell.nrows = upd.nrows;
      if (typeof upd.ncols === "number") cell.ncols = upd.ncols;
      if (typeof upd.is_complex === "boolean") cell.is_complex = upd.is_complex;
      if (Array.isArray(upd.real_values)) cell.real_values = upd.real_values;
      if (upd.imag_values !== undefined) cell.imag_values = upd.imag_values;
      if (Array.isArray(upd.cell_colors)) cell.cell_colors = upd.cell_colors;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
    } else if (cell.kind === "sparse") {
      if (typeof upd.nrows === "number") cell.nrows = upd.nrows;
      if (typeof upd.ncols === "number") cell.ncols = upd.ncols;
      if (typeof upd.nnz === "number") cell.nnz = upd.nnz;
      if (typeof upd.density === "number") cell.density = upd.density;
      if (typeof upd.sparsity === "number") cell.sparsity = upd.sparsity;
      if (upd.bandwidth) cell.bandwidth = upd.bandwidth;
      if (typeof upd.pattern === "string") cell.pattern = upd.pattern;
      if (typeof upd.block_rows === "number") cell.block_rows = upd.block_rows;
      if (typeof upd.block_cols === "number") cell.block_cols = upd.block_cols;
      if (Array.isArray(upd.blocks)) cell.blocks = upd.blocks;
      if (Array.isArray(upd.row_marginal)) cell.row_marginal = upd.row_marginal;
      if (Array.isArray(upd.col_marginal)) cell.col_marginal = upd.col_marginal;
    } else if (cell.kind === "contour") {
      if (typeof upd.nrows === "number") cell.nrows = upd.nrows;
      if (typeof upd.ncols === "number") cell.ncols = upd.ncols;
      if (Array.isArray(upd.x)) cell.x = upd.x;
      if (Array.isArray(upd.y)) cell.y = upd.y;
      if (Array.isArray(upd.values)) cell.values = upd.values;
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
      if (Array.isArray(upd.levels)) cell.levels = upd.levels;
      if (Array.isArray(upd.band_colors)) cell.band_colors = upd.band_colors;
      if (Array.isArray(upd.isolines)) cell.isolines = upd.isolines;
    } else if (cell.kind === "quiver") {
      if (Array.isArray(upd.arrows))
        cell.arrows = upd.arrows as Array<[number, number, number, number, number, number]>;
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (typeof upd.cell_dx === "number") cell.cell_dx = upd.cell_dx;
      if (typeof upd.cell_dy === "number") cell.cell_dy = upd.cell_dy;
      if (typeof upd.max_mag === "number") cell.max_mag = upd.max_mag;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
    } else if (cell.kind === "streamplot") {
      if (typeof upd.nrows === "number") cell.nrows = upd.nrows;
      if (typeof upd.ncols === "number") cell.ncols = upd.ncols;
      if (Array.isArray(upd.x)) cell.x = upd.x;
      if (Array.isArray(upd.y)) cell.y = upd.y;
      if (Array.isArray(upd.u)) cell.u = upd.u;
      if (Array.isArray(upd.v)) cell.v = upd.v;
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (typeof upd.max_speed === "number") cell.max_speed = upd.max_speed;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
      if (Array.isArray(upd.streamlines)) cell.streamlines = upd.streamlines;
    } else if (cell.kind === "triplot") {
      if (Array.isArray(upd.x)) cell.x = upd.x;
      if (Array.isArray(upd.y)) cell.y = upd.y;
      if (Array.isArray(upd.triangles)) cell.triangles = upd.triangles;
      if (Array.isArray(upd.tri_values)) cell.tri_values = upd.tri_values;
      if (Array.isArray(upd.base_triangles)) cell.base_triangles = upd.base_triangles;
      if (Array.isArray(upd.render_triangles)) cell.render_triangles = upd.render_triangles;
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
    } else if (cell.kind === "tricontour") {
      if (Array.isArray(upd.x)) cell.x = upd.x;
      if (Array.isArray(upd.y)) cell.y = upd.y;
      if (Array.isArray(upd.z)) cell.z = upd.z;
      if (Array.isArray(upd.triangles)) cell.triangles = upd.triangles;
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
      if (Array.isArray(upd.levels)) cell.levels = upd.levels;
      if (Array.isArray(upd.band_colors)) cell.band_colors = upd.band_colors;
      if (Array.isArray(upd.isolines)) cell.isolines = upd.isolines;
    } else if (cell.kind === "plot3d") {
      if (Array.isArray(upd.series)) cell.series = upd.series;
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (upd.z_domain) cell.z_domain = upd.z_domain;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
    } else if (cell.kind === "scatter3d") {
      if (Array.isArray(upd.series)) cell.series = upd.series;
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (upd.z_domain) cell.z_domain = upd.z_domain;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
    } else if (cell.kind === "surface") {
      if (upd.mesh_mode) cell.mesh_mode = upd.mesh_mode;
      if (Array.isArray(upd.x)) cell.x = upd.x;
      if (Array.isArray(upd.y)) cell.y = upd.y;
      if (Array.isArray(upd.z)) cell.z = upd.z;
      if (Array.isArray(upd.faces)) cell.faces = upd.faces;
      if (Array.isArray(upd.wire_lines)) cell.wire_lines = upd.wire_lines;
      if (Array.isArray(upd.floor_isolines)) cell.floor_isolines = upd.floor_isolines;
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (upd.z_domain) cell.z_domain = upd.z_domain;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
    } else if (cell.kind === "bar3d") {
      if (Array.isArray(upd.bars)) cell.bars = upd.bars;
      if (upd.xticklabels !== undefined) cell.xticklabels = upd.xticklabels;
      if (upd.yticklabels !== undefined) cell.yticklabels = upd.yticklabels;
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (upd.z_domain) cell.z_domain = upd.z_domain;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
    } else if (cell.kind === "quiver3d") {
      if (Array.isArray(upd.arrows)) cell.arrows = upd.arrows as Quiver3DArrowTuple[];
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (upd.z_domain) cell.z_domain = upd.z_domain;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
    } else if (cell.kind === "voxels") {
      if (upd.shape) cell.shape = upd.shape;
      if (typeof upd.active_count === "number") cell.active_count = upd.active_count;
      if (Array.isArray(upd.voxels)) cell.voxels = upd.voxels;
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (upd.z_domain) cell.z_domain = upd.z_domain;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
    } else if (cell.kind === "specgram") {
      if (typeof upd.nrows === "number") cell.nrows = upd.nrows;
      if (typeof upd.ncols === "number") cell.ncols = upd.ncols;
      if (Array.isArray(upd.x)) cell.x = upd.x;
      if (Array.isArray(upd.y)) cell.y = upd.y;
      if (Array.isArray(upd.values))
        cell.values = upd.values.map((r) => r.map((v) => Number(v ?? 0)));
      if (upd.x_domain) cell.x_domain = upd.x_domain;
      if (upd.y_domain) cell.y_domain = upd.y_domain;
      if (typeof upd.vmin === "number") cell.vmin = upd.vmin;
      if (typeof upd.vmax === "number") cell.vmax = upd.vmax;
    } else if (cell.kind === "psd") {
      if (Array.isArray(upd.series)) {
        cell.series = (upd.series as unknown as PsdSeriesSpec[]).map((s) => ({
          label: String(s.label ?? ""),
          color: String(s.color ?? ""),
          freqs: Array.isArray(s.freqs) ? s.freqs.map((v) => Number(v ?? 0)) : [],
          values: Array.isArray(s.values) ? s.values.map((v) => Number(v ?? 0)) : [],
          peaks: Array.isArray(s.peaks)
            ? s.peaks.map((pk) => ({
                freq: Number(pk.freq ?? 0),
                value: Number(pk.value ?? 0),
              }))
            : [],
        }));
      }
    } else if (cell.kind === "spectrum") {
      if (Array.isArray(upd.series)) {
        cell.series = (upd.series as unknown as SpectrumSeriesSpec[]).map((s) => ({
          label: String(s.label ?? ""),
          color: String(s.color ?? ""),
          freqs: Array.isArray(s.freqs) ? s.freqs.map((v) => Number(v ?? 0)) : [],
          values: Array.isArray(s.values) ? s.values.map((v) => Number(v ?? 0)) : [],
          peaks: Array.isArray(s.peaks)
            ? s.peaks.map((pk) => ({
                freq: Number(pk.freq ?? 0),
                value: Number(pk.value ?? 0),
              }))
            : [],
        }));
      }
    } else if (cell.kind === "cross_spectrum") {
      if (Array.isArray(upd.series)) {
        cell.series = (upd.series as unknown as CrossSpectrumSeriesSpec[]).map((s) => ({
          label: String(s.label ?? ""),
          color: String(s.color ?? ""),
          freqs: Array.isArray(s.freqs) ? s.freqs.map((v) => Number(v ?? 0)) : [],
          values: Array.isArray(s.values) ? s.values.map((v) => Number(v ?? 0)) : [],
          phase_deg: Array.isArray(s.phase_deg) ? s.phase_deg.map((v) => Number(v ?? 0)) : [],
          peaks: Array.isArray(s.peaks)
            ? s.peaks.map((pk) => ({
                freq: Number(pk.freq ?? 0),
                value: Number(pk.value ?? 0),
              }))
            : [],
        }));
      }
    } else if (cell.kind === "correlogram") {
      const u = upd as unknown as Record<string, unknown>;
      if (Array.isArray(u.lags)) cell.lags = u.lags.map((v) => Math.round(Number(v ?? 0)));
      if (Array.isArray(u.x)) cell.x = u.x.map((v) => Number(v ?? 0));
      if (Array.isArray(u.values)) cell.values = u.values.map((v) => Number(v ?? 0));
      if ("conf_bound" in u) cell.conf_bound = typeof u.conf_bound === "number" ? u.conf_bound : null;
      if ("peak_lag" in u) cell.peak_lag = typeof u.peak_lag === "number" ? u.peak_lag : null;
      if ("peak_x" in u) cell.peak_x = typeof u.peak_x === "number" ? u.peak_x : null;
      if ("peak_val" in u) cell.peak_val = typeof u.peak_val === "number" ? u.peak_val : null;
    } else if (cell.kind === "polar") {
      const u = upd as unknown as Record<string, unknown>;
      if (Array.isArray(u.layers)) {
        cell.layers = (u.layers as PolarLayerSpec[]).map((ly) => ({
          type: ly.type === "bar" || ly.type === "scatter" ? ly.type : "line",
          theta: Array.isArray(ly.theta) ? ly.theta.map((v) => Number(v ?? 0)) : [],
          r: Array.isArray(ly.r) ? ly.r.map((v) => Number(v ?? 0)) : [],
          bottom: Array.isArray(ly.bottom) ? ly.bottom.map((v) => Number(v ?? 0)) : [],
          width: Array.isArray(ly.width) ? ly.width.map((v) => Number(v ?? 25)) : [],
          sizes: Array.isArray(ly.sizes) ? ly.sizes.map((v) => Number(v ?? 4.5)) : [],
          point_colors: Array.isArray(ly.point_colors) ? ly.point_colors.map((v) => String(v ?? "")) : [],
          color: String(ly.color ?? ""),
          label: String(ly.label ?? ""),
          linewidth: Math.max(0.8, Number(ly.linewidth ?? 2.2)),
          linestyle: ly.linestyle === "dashed" || ly.linestyle === "dotted" ? ly.linestyle : "solid",
          fill: Boolean(ly.fill),
          fill_alpha: Math.max(0, Math.min(0.85, Number(ly.fill_alpha ?? 0.24))),
          alpha: Math.max(0.05, Math.min(1, Number(ly.alpha ?? 0.9))),
        }));
      }
    } else if (cell.kind === "tex") {
      const u = upd as unknown as Record<string, unknown>;
      if (Array.isArray(u.lines)) {
        cell.lines = u.lines as TexLineSpec[];
      }
    } else if (cell.kind === "gauge") {
      const u = upd as unknown as Record<string, unknown>;
      if (Array.isArray(u.items)) {
        cell.items = (u.items as Array<Record<string, unknown>>).map((it) => ({
          label: String(it.label ?? ""),
          value: Number(it.value ?? 0),
          color: String(it.color ?? "#38bdf8"),
          icon_id: typeof it.icon_id === "string" ? it.icon_id : null,
        }));
      }
    }
  }
}
