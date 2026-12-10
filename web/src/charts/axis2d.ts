import type { GridRect } from "../layout";
import { drawIconCanvas } from "../icons";
import {
  normalizeLegendPosition,
  type AxisScaleSpec,
  type IconSpec,
  type LegendPosition,
  type PlotCellSpec,
  type ScatterMarkerShape,
  type ThresholdSpec,
} from "../protocol";
import {
  MONOSPACE_STACK,
  rgbaString,
  smoothstep,
  type ResolvedCellStyle,
} from "../themes";
import { addRoundedRectSubpath, computeCardUiScale } from "./base";
import {
  computeScaleTicks,
  formatScaleTick,
  isNonLinearScale,
  scaleFraction,
} from "./scales";

export interface PlotArea {
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface AxisBounds {
  xMin: number;
  xMax: number;
  yMin: number;
  yMax: number;
  xscaleSpec?: AxisScaleSpec | null;
  yscaleSpec?: AxisScaleSpec | null;
}

export interface SnappedPoint {
  seriesIndex: number;
  pointIndex: number;
  seriesLabel: string;
  color: string;
  dataX: number;
  dataY: number;
  canvasX: number;
  canvasY: number;
}

interface StickyHoverState<TId> {
  targetId: TId | null;
  pointerX: number;
  pointerY: number;
}

const stickyHoverMap = new Map<string, StickyHoverState<unknown>>();
const STICKY_MOVE_DEADZONE_PX = 1.5;

export function clearStickyHoverTarget(cellId: string): void {
  stickyHoverMap.delete(cellId);
}

/**
 * Keeps a hovered tooltip locked onto its data target across real-time animation frames
 * as long as the user's cursor stays stationary (`<= 1.5px`), and immediately re-evaluates
 * (or dismisses in empty space) the instant the user moves the cursor.
 */
export function resolveStickyHoverTarget<TId, TTarget>(
  cellId: string,
  pointerWorld: { x: number; y: number } | null,
  hitTestAtCursor: (
    worldX: number,
    worldY: number,
  ) => { id: TId; target: TTarget } | null,
  findTargetById: (id: TId) => TTarget | null,
): TTarget | null {
  if (!pointerWorld) {
    stickyHoverMap.delete(cellId);
    return null;
  }

  const prev = stickyHoverMap.get(cellId) as StickyHoverState<TId> | undefined;
  const moved =
    !prev ||
    Math.hypot(pointerWorld.x - prev.pointerX, pointerWorld.y - prev.pointerY) >
      STICKY_MOVE_DEADZONE_PX;

  if (moved) {
    const hit = hitTestAtCursor(pointerWorld.x, pointerWorld.y);
    stickyHoverMap.set(cellId, {
      targetId: hit ? hit.id : null,
      pointerX: pointerWorld.x,
      pointerY: pointerWorld.y,
    });
    return hit ? hit.target : null;
  }

  if (prev.targetId !== null) {
    const tracked = findTargetById(prev.targetId);
    if (tracked !== null) {
      return tracked;
    }
    prev.targetId = null;
    return null;
  }

  // Stationary cursor in empty space: catch a moving point if one passes right under the cursor!
  const catchHit = hitTestAtCursor(pointerWorld.x, pointerWorld.y);
  if (catchHit) {
    prev.targetId = catchHit.id;
    return catchHit.target;
  }
  return null;
}

export const SERIES_PALETTE = [
  "#38bdf8",
  "#f97316",
  "#34d399",
  "#a78bfa",
  "#f43f5e",
  "#eab308",
  "#06b6d4",
];

export function pickSeriesColor(
  explicitColor: string | null,
  index: number,
  primaryAccent: string,
): string {
  if (explicitColor) return explicitColor;
  if (index === 0) return primaryAccent;
  const filtered = SERIES_PALETTE.filter(
    (c) => c.toLowerCase() !== primaryAccent.toLowerCase(),
  );
  return filtered[(index - 1) % filtered.length] ?? primaryAccent;
}

function niceNum(range: number, round: boolean): number {
  if (range <= 0 || !Number.isFinite(range)) return 1;
  const exponent = Math.floor(Math.log10(range));
  const fraction = range / Math.pow(10, exponent);
  let niceFraction: number;
  if (round) {
    if (fraction < 1.5) niceFraction = 1;
    else if (fraction < 3) niceFraction = 2;
    else if (fraction < 7) niceFraction = 5;
    else niceFraction = 10;
  } else {
    if (fraction <= 1) niceFraction = 1;
    else if (fraction <= 2) niceFraction = 2;
    else if (fraction <= 5) niceFraction = 5;
    else niceFraction = 10;
  }
  return niceFraction * Math.pow(10, exponent);
}

export function computeNiceTicks(
  minVal: number,
  maxVal: number,
  maxTicks = 5,
): number[] {
  let lo = minVal;
  let hi = maxVal;
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [0, 1];
  if (lo === hi) {
    const pad = lo === 0 ? 1 : Math.abs(lo) * 0.1;
    lo -= pad;
    hi += pad;
  }
  if (lo > hi) [lo, hi] = [hi, lo];

  const nTicks = Math.max(2, maxTicks);
  const range = niceNum(hi - lo, false);
  const step = niceNum(range / (nTicks - 1), true);
  const graphMin = Math.floor(lo / step) * step;
  const graphMax = Math.ceil(hi / step) * step;

  const ticks: number[] = [];
  for (let v = graphMin; v <= graphMax + step * 0.5; v += step) {
    const clean = Number(v.toPrecision(10));
    ticks.push(Object.is(clean, -0) ? 0 : clean);
    if (ticks.length > 20) break;
  }
  return ticks;
}

export function computeAxisTicks(
  minVal: number,
  maxVal: number,
  maxTicks = 5,
  step?: number | null,
  explicitMin?: number | null,
): number[] {
  if (typeof step !== "number" || !Number.isFinite(step) || step <= 0) {
    return computeNiceTicks(minVal, maxVal, maxTicks);
  }
  const lo = Math.min(minVal, maxVal);
  const hi = Math.max(minVal, maxVal);
  if (!Number.isFinite(lo) || !Number.isFinite(hi)) return [0, 1];

  const span = Math.max(0, hi - lo);
  let effStep = step;
  if (span / effStep > 200) {
    effStep *= Math.ceil(span / effStep / 100);
  }

  const eps = 1e-9 * effStep;
  let start: number;
  if (typeof explicitMin === "number" && Number.isFinite(explicitMin)) {
    start = explicitMin;
    if (start < lo - eps) {
      start += Math.ceil((lo - start - eps) / effStep) * effStep;
    }
  } else {
    start = Math.ceil((lo - eps) / effStep) * effStep;
  }

  const ticks: number[] = [];
  for (let k = 0; k <= 250; k++) {
    const v = start + k * effStep;
    if (v > hi + eps) break;
    const clean = Number(v.toPrecision(10));
    ticks.push(Object.is(clean, -0) ? 0 : clean);
  }
  return ticks.length > 0 ? ticks : [lo, hi];
}

export function formatTickNumber(v: number): string {
  const abs = Math.abs(v);
  if (abs === 0) return "0";
  if (abs >= 1e5 || abs < 1e-3) return v.toExponential(1);
  if (Number.isInteger(v)) return String(v);
  return Number(v.toFixed(abs < 1 ? 3 : abs < 10 ? 2 : 1)).toString();
}

export function computeAxis2DBounds(
  series: Array<{ x: number[]; y: number[] }>,
  xlim?: [number, number] | null,
  ylim?: [number, number] | null,
  xmin?: number | null,
  xmax?: number | null,
  ymin?: number | null,
  ymax?: number | null,
  thresholds?: ThresholdSpec[],
  xscaleSpec?: AxisScaleSpec | null,
  yscaleSpec?: AxisScaleSpec | null,
): AxisBounds {
  const isLogX = xscaleSpec?.type === "log";
  const isLogY = yscaleSpec?.type === "log";
  const effXMin =
    typeof xmin === "number" && Number.isFinite(xmin)
      ? xmin
      : xlim
        ? xlim[0]
        : null;
  const effXMax =
    typeof xmax === "number" && Number.isFinite(xmax)
      ? xmax
      : xlim
        ? xlim[1]
        : null;
  const effYMin =
    typeof ymin === "number" && Number.isFinite(ymin)
      ? ymin
      : ylim
        ? ylim[0]
        : null;
  const effYMax =
    typeof ymax === "number" && Number.isFinite(ymax)
      ? ymax
      : ylim
        ? ylim[1]
        : null;

  let xMin = Infinity;
  let xMax = -Infinity;
  let yMin = Infinity;
  let yMax = -Infinity;

  for (const s of series) {
    const n = Math.min(s.x.length, s.y.length);
    for (let i = 0; i < n; i++) {
      const xv = s.x[i]!;
      const yv = s.y[i]!;
      if (Number.isFinite(xv) && Number.isFinite(yv)) {
        if (!isLogX || xv > 0) {
          if (xv < xMin) xMin = xv;
          if (xv > xMax) xMax = xv;
        }
        if (!isLogY || yv > 0) {
          if (yv < yMin) yMin = yv;
          if (yv > yMax) yMax = yv;
        }
      }
    }
  }

  if (thresholds) {
    for (const th of thresholds) {
      for (const [hx, hy] of th.bound_hints) {
        if (typeof hx === "number" && Number.isFinite(hx)) {
          if (hx < xMin) xMin = hx;
          if (hx > xMax) xMax = hx;
        }
        if (typeof hy === "number" && Number.isFinite(hy)) {
          if (hy < yMin) yMin = hy;
          if (hy > yMax) yMax = hy;
        }
      }
    }
  }

  if (!Number.isFinite(xMin) || !Number.isFinite(xMax)) {
    xMin = isLogX ? 1 : 0;
    xMax = isLogX ? 10 : 1;
  }
  if (!Number.isFinite(yMin) || !Number.isFinite(yMax)) {
    yMin = isLogY ? 1 : 0;
    yMax = isLogY ? 10 : 1;
  }

  let outXMin = effXMin ?? xMin;
  let outXMax = effXMax ?? xMax;
  if (isLogX) {
    outXMin = Math.max(1e-12, outXMin);
    outXMax = Math.max(outXMin * 1.1, outXMax);
  }
  if (outXMin > outXMax) [outXMin, outXMax] = [outXMax, outXMin];
  if (outXMin === outXMax) {
    if (effXMin !== null && effXMax === null) outXMax = isLogX ? outXMin * 10 : outXMin + 1;
    else if (effXMax !== null && effXMin === null) outXMin = isLogX ? outXMax / 10 : outXMax - 1;
    else {
      outXMin = isLogX ? outXMin / 2 : outXMin - 0.5;
      outXMax = isLogX ? outXMax * 2 : outXMax + 0.5;
    }
  }

  let autoYMin: number;
  let autoYMax: number;
  if (isLogY) {
    const yLoP = Math.max(1e-12, yMin);
    const yHiP = Math.max(yLoP * 1.1, yMax);
    const l0 = Math.log10(yLoP);
    const l1 = Math.log10(yHiP);
    const padL = Math.max(0.08, (l1 - l0) * 0.06);
    autoYMin = 10 ** (l0 - padL);
    autoYMax = 10 ** (l1 + padL);
  } else if (yMin === yMax) {
    const d = yMin === 0 ? 1 : Math.abs(yMin) * 0.1;
    autoYMin = yMin - d;
    autoYMax = yMax + d;
  } else {
    const padY = (yMax - yMin) * 0.06;
    autoYMin = yMin - padY;
    autoYMax = yMax + padY;
  }

  let outYMin = effYMin ?? autoYMin;
  let outYMax = effYMax ?? autoYMax;
  if (isLogY) {
    outYMin = Math.max(1e-12, outYMin);
    outYMax = Math.max(outYMin * 1.1, outYMax);
  }
  if (outYMin > outYMax) [outYMin, outYMax] = [outYMax, outYMin];
  if (outYMin === outYMax) outYMax = outYMin + 1;

  return { xMin: outXMin, xMax: outXMax, yMin: outYMin, yMax: outYMax, xscaleSpec, yscaleSpec };
}

export function dataToCanvasX(
  x: number,
  area: PlotArea,
  bounds: AxisBounds,
): number {
  if (isNonLinearScale(bounds.xscaleSpec)) {
    const fr = scaleFraction(x, bounds.xMin, bounds.xMax, bounds.xscaleSpec);
    return area.x + (fr ?? 0) * area.width;
  }
  const span = bounds.xMax - bounds.xMin || 1;
  return area.x + ((x - bounds.xMin) / span) * area.width;
}

export function dataToCanvasY(
  y: number,
  area: PlotArea,
  bounds: AxisBounds,
): number {
  if (isNonLinearScale(bounds.yscaleSpec)) {
    const fr = scaleFraction(y, bounds.yMin, bounds.yMax, bounds.yscaleSpec);
    return area.y + area.height - (fr ?? 0) * area.height;
  }
  const span = bounds.yMax - bounds.yMin || 1;
  return area.y + area.height - ((y - bounds.yMin) / span) * area.height;
}

export interface LegendItemInput {
  label: string;
  color: string | null;
  linestyle?: "solid" | "dashed" | "dotted";
  markerShape?: ScatterMarkerShape;
  markerIcon?: IconSpec;
}

export interface PlacedLegendItem {
  label: string;
  color: string;
  linestyle: "solid" | "dashed" | "dotted";
  markerShape?: ScatterMarkerShape;
  markerIcon?: IconSpec;
  width: number;
}

export interface Axis2DLayout {
  area: PlotArea;
  bounds: AxisBounds;
  xTicks: number[];
  yTicks: number[];
  maxYTickWidth: number;
  legendPosition: LegendPosition;
  legendRows: PlacedLegendItem[][];
  legendBaseY: number;
  legendRowHeight: number;
  effFontScale: number;
}

export function truncateCanvasText(
  ctx: CanvasRenderingContext2D,
  text: string,
  maxWidth: number,
): string {
  if (maxWidth <= 12 || ctx.measureText(text).width <= maxWidth) return text;
  const ell = "…";
  let lo = 0;
  let hi = text.length;
  while (lo < hi) {
    const mid = (lo + hi + 1) >> 1;
    if (ctx.measureText(text.slice(0, mid) + ell).width <= maxWidth) {
      lo = mid;
    } else {
      hi = mid - 1;
    }
  }
  return lo > 0 ? text.slice(0, lo) + ell : ell;
}

export function packLegendRows(
  ctx: CanvasRenderingContext2D,
  items: LegendItemInput[],
  cs: ResolvedCellStyle,
  availWidth: number,
  effScale = cs.font_scale,
): PlacedLegendItem[][] {
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const fontPx = Math.max(10, Math.round(11.5 * effScale));
  ctx.font = `600 ${fontPx}px ${font}`;

  const swatchPlusGap = 19 * effScale;
  const itemGap = 16 * effScale;
  const maxW = Math.max(60, availWidth);

  const rows: PlacedLegendItem[][] = [];
  let curRow: PlacedLegendItem[] = [];
  let curW = 0;

  items.forEach((it, idx) => {
    const lbl = it.label.trim();
    if (!lbl) return;
    const col =
      isRev && idx === 0 && !it.color
        ? cs.reverse_ink
        : pickSeriesColor(it.color, idx, cs.accent);
    const ls = it.linestyle ?? "solid";
    const itemW = swatchPlusGap + ctx.measureText(lbl).width;
    const needed = curRow.length === 0 ? itemW : itemGap + itemW;

    if (curRow.length > 0 && curW + needed > maxW) {
      rows.push(curRow);
      curRow = [
        {
          label: lbl,
          color: col,
          linestyle: ls,
          markerShape: it.markerShape,
          markerIcon: it.markerIcon,
          width: itemW,
        },
      ];
      curW = itemW;
    } else {
      curRow.push({
        label: lbl,
        color: col,
        linestyle: ls,
        markerShape: it.markerShape,
        markerIcon: it.markerIcon,
        width: itemW,
      });
      curW += needed;
    }
  });

  if (curRow.length > 0) rows.push(curRow);
  return rows;
}

export function computeAxis2DLayout(
  ctx: CanvasRenderingContext2D,
  rect: GridRect,
  cs: ResolvedCellStyle,
  bounds: AxisBounds,
  opts: {
    title: string;
    dynamic: boolean;
    xlabel: string;
    ylabel: string;
    legend: LegendPosition | boolean;
    legendItems: LegendItemInput[];
    xstep?: number | null;
    ystep?: number | null;
    xmin?: number | null;
    ymin?: number | null;
  },
): Axis2DLayout {
  const s = cs.font_scale * computeCardUiScale(rect.width, rect.height);
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const hasTitle = opts.title.trim().length > 0;
  const hasHeader = hasTitle || opts.dynamic;
  const hasXLabel = opts.xlabel.trim().length > 0;
  const hasYLabel = opts.ylabel.trim().length > 0;

  const normLeg = normalizeLegendPosition(opts.legend);
  const hasLabels = opts.legendItems.some((i) => i.label.trim().length > 0);
  const effLeg: LegendPosition = hasLabels ? normLeg : "none";

  const padX = 20 * s;
  const badgeReserve = opts.dynamic
    ? (cs.variant === "text" ? 72 : 28) * s
    : 0;
  const legAvailW =
    rect.width -
    padX * 2 -
    (effLeg === "top" && !hasTitle ? badgeReserve : 0);

  const legendRows =
    effLeg !== "none"
      ? packLegendRows(ctx, opts.legendItems, cs, legAvailW, s)
      : [];
  const legendRowHeight = 18 * s;

  let topLegY0 = 0;
  let topPad: number;
  if (effLeg === "top" && legendRows.length > 0) {
    topLegY0 = (hasTitle ? 35 : 13) * s;
    topPad = topLegY0 + legendRows.length * legendRowHeight + 8 * s;
  } else {
    topPad = (hasHeader ? 38 : 18) * s;
  }

  const axesBotH = (hasXLabel ? 44 : 26) * s;
  const bottomPad =
    effLeg === "bottom" && legendRows.length > 0
      ? axesBotH + legendRows.length * legendRowHeight + 10 * s
      : (hasXLabel ? 46 : 30) * s;

  // Measure Y ticks first so rotated 90° ylabel NEVER collides with wide numbers
  const estHeight = Math.max(32, rect.height - topPad - bottomPad);
  const yTicks = isNonLinearScale(bounds.yscaleSpec)
    ? computeScaleTicks(bounds.yMin, bounds.yMax, Math.max(3, Math.floor(estHeight / (52 * s))), bounds.yscaleSpec).major
    : computeAxisTicks(
        bounds.yMin,
        bounds.yMax,
        Math.max(3, Math.floor(estHeight / (52 * s))),
        opts.ystep,
        opts.ymin,
      ).filter((yt) => yt >= bounds.yMin - 1e-9 && yt <= bounds.yMax + 1e-9);

  const tickFontPx = Math.max(10, Math.round(11 * s));
  ctx.font = `500 ${tickFontPx}px ${font}`;
  let maxYTickWidth = 20 * s;
  for (const yt of yTicks) {
    const w = ctx.measureText(formatScaleTick(yt, bounds.yscaleSpec)).width;
    if (w > maxYTickWidth) maxYTickWidth = w;
  }

  const leftPad = hasYLabel
    ? Math.max(58 * s, 38 * s + maxYTickWidth)
    : Math.max(44 * s, 22 * s + maxYTickWidth);

  const estWidth = Math.max(40, rect.width - leftPad - 22 * s);
  const xTicks = isNonLinearScale(bounds.xscaleSpec)
    ? computeScaleTicks(bounds.xMin, bounds.xMax, Math.max(3, Math.floor(estWidth / (85 * s))), bounds.xscaleSpec).major
    : computeAxisTicks(
        bounds.xMin,
        bounds.xMax,
        Math.max(3, Math.floor(estWidth / (85 * s))),
        opts.xstep,
        opts.xmin,
      ).filter((xt) => xt >= bounds.xMin - 1e-9 && xt <= bounds.xMax + 1e-9);
  const halfLastXW =
    xTicks.length > 0
      ? 0.5 * ctx.measureText(formatScaleTick(xTicks[xTicks.length - 1]!, bounds.xscaleSpec)).width
      : 0;
  const rightPad = Math.max(22 * s, halfLastXW + 14 * s);

  const area: PlotArea = {
    x: rect.x + leftPad,
    y: rect.y + topPad,
    width: Math.max(40, rect.width - leftPad - rightPad),
    height: Math.max(32, rect.height - topPad - bottomPad),
  };

  const legendBaseY =
    effLeg === "top" ? rect.y + topLegY0 : area.y + area.height + axesBotH;

  return {
    area,
    bounds,
    xTicks,
    yTicks,
    maxYTickWidth,
    legendPosition: effLeg,
    legendRows,
    legendBaseY,
    legendRowHeight,
    effFontScale: s,
  };
}

export interface LegendHitBox {
  cellId: string;
  label: string;
  relX: number;
  relY: number;
  width: number;
  height: number;
}

const hiddenLegendLabels = new Map<string, Set<string>>();
const legendHitRegistry = new Map<string, LegendHitBox[]>();
const legendVisibilityRaw = new Map<string, number>();
const legendVisibilityTarget = new Map<string, number>();
const LEGEND_TRANSITION_SPEED = 3.8; // ~260ms smoothstep transition
let activeAxis2DCellId = "";

function legendKey(cellId: string, label: string): string {
  return `${cellId}\0${label.trim()}`;
}

export function isLegendItemHidden(cellId: string, label: string): boolean {
  const lbl = label.trim();
  if (!lbl) return false;
  return hiddenLegendLabels.get(cellId)?.has(lbl) ?? false;
}

/**
 * Smooth `0..1` visibility scalar for adaptive legend-filter choreography.
 * Returns `1` when fully visible, `0` when fully hidden, and eases smoothly
 * via `smoothstep` over ~260ms on legend click.
 */
export function getLegendItemVisibility(cellId: string, label: string): number {
  const lbl = label.trim();
  if (!lbl) return 1;
  const key = legendKey(cellId, lbl);
  const raw = legendVisibilityRaw.get(key);
  if (raw !== undefined) {
    return smoothstep(Math.max(0, Math.min(1, raw)));
  }
  return isLegendItemHidden(cellId, lbl) ? 0 : 1;
}

export function stepLegendTransitions(dtSec: number): boolean {
  if (legendVisibilityTarget.size === 0) return false;
  const step = Math.max(0.001, dtSec) * LEGEND_TRANSITION_SPEED;
  let anyActive = false;
  for (const [key, target] of Array.from(legendVisibilityTarget.entries())) {
    const cur = legendVisibilityRaw.get(key) ?? (target === 1 ? 0 : 1);
    const diff = target - cur;
    if (Math.abs(diff) <= step + 1e-4) {
      if (target >= 1) {
        legendVisibilityRaw.delete(key);
        legendVisibilityTarget.delete(key);
      } else {
        legendVisibilityRaw.set(key, 0);
        legendVisibilityTarget.delete(key);
      }
    } else {
      legendVisibilityRaw.set(key, cur + Math.sign(diff) * step);
      anyActive = true;
    }
  }
  return anyActive;
}

export function isAnyLegendTransitioning(): boolean {
  return legendVisibilityTarget.size > 0;
}

export function hasActiveLegendFilter(cellId: string): boolean {
  const set = hiddenLegendLabels.get(cellId);
  return Boolean(set && set.size > 0);
}

export function registerLegendHitBoxes(cellId: string, boxes: LegendHitBox[]): void {
  if (boxes.length === 0) {
    legendHitRegistry.delete(cellId);
  } else {
    legendHitRegistry.set(cellId, boxes);
  }
}

export function hitTestLegendItem(
  worldX: number,
  worldY: number,
  rects: ReadonlyArray<GridRect>,
): LegendHitBox | null {
  for (const r of rects) {
    const boxes = legendHitRegistry.get(r.id);
    if (!boxes || boxes.length === 0) continue;
    const lx = worldX - r.x;
    const ly = worldY - r.y;
    for (const b of boxes) {
      if (
        lx >= b.relX &&
        lx <= b.relX + b.width &&
        ly >= b.relY &&
        ly <= b.relY + b.height
      ) {
        return b;
      }
    }
  }
  return null;
}

/**
 * Grafana-style legend filtering:
 * - Normal click: isolate `label` (hide all others); if `label` is already the only visible item, restore all.
 * - Ctrl/Cmd/Shift + click (`multiToggle = true`): toggle `label` independently (restoring all if none would remain visible).
 */
export function clickLegendItem(
  cellId: string,
  label: string,
  multiToggle = false,
): boolean {
  const boxes = legendHitRegistry.get(cellId);
  if (!boxes || boxes.length === 0) return false;
  const allLabels = Array.from(new Set(boxes.map((b) => b.label.trim()).filter(Boolean)));
  if (allLabels.length <= 1) return false;
  const target = label.trim();
  if (!allLabels.includes(target)) return false;

  const prev = hiddenLegendLabels.get(cellId) ?? new Set<string>();
  const next = new Set<string>(prev);

  if (multiToggle) {
    if (next.has(target)) {
      next.delete(target);
    } else {
      next.add(target);
      // Never leave 0 visible series -> restore all
      if (allLabels.every((l) => next.has(l))) {
        next.clear();
      }
    }
  } else {
    const visible = allLabels.filter((l) => !prev.has(l));
    if (visible.length === 1 && visible[0] === target) {
      // Already isolated on this item -> restore all!
      next.clear();
    } else {
      // Isolate this item (hide all others)
      next.clear();
      for (const l of allLabels) {
        if (l !== target) next.add(l);
      }
    }
  }

  if (next.size === 0) {
    hiddenLegendLabels.delete(cellId);
  } else {
    hiddenLegendLabels.set(cellId, next);
  }

  // Kick off smooth adaptive visibility transitions for all labels in this cell
  for (const l of allLabels) {
    const key = legendKey(cellId, l);
    if (!legendVisibilityRaw.has(key)) {
      legendVisibilityRaw.set(key, prev.has(l) ? 0 : 1);
    }
    const target = next.has(l) ? 0 : 1;
    if (Math.abs((legendVisibilityRaw.get(key) ?? target) - target) > 1e-4) {
      legendVisibilityTarget.set(key, target);
    } else if (target === 1) {
      legendVisibilityRaw.delete(key);
      legendVisibilityTarget.delete(key);
    }
  }
  return true;
}

export function resetAllLegendFilters(immediate = false): void {
  if (immediate) {
    hiddenLegendLabels.clear();
    legendVisibilityRaw.clear();
    legendVisibilityTarget.clear();
    return;
  }
  for (const [cellId, hiddenSet] of hiddenLegendLabels.entries()) {
    for (const l of hiddenSet) {
      const key = legendKey(cellId, l);
      if (!legendVisibilityRaw.has(key)) legendVisibilityRaw.set(key, 0);
      legendVisibilityTarget.set(key, 1);
    }
  }
  for (const key of legendVisibilityRaw.keys()) {
    legendVisibilityTarget.set(key, 1);
  }
  hiddenLegendLabels.clear();
}

export function renderAxis2DHeaderAndLegend(
  ctx: CanvasRenderingContext2D,
  rect: GridRect,
  cs: ResolvedCellStyle,
  layout: Axis2DLayout,
  title: string,
  dynamic: boolean,
  playing: boolean,
): void {
  activeAxis2DCellId = rect.id;
  const s = layout.effFontScale;
  const isRev = cs.variant === "reverse";
  const isMono = cs.variant === "text";
  const padX = 20 * s;
  const padY = 13 * s;
  const badgeReserve = dynamic ? (isMono ? 72 : 28) * s : 0;

  ctx.save();
  if (title.trim().length > 0) {
    const hdrPx = Math.round(14 * s);
    const font = isMono ? MONOSPACE_STACK : cs.font;
    ctx.font = `700 ${hdrPx}px ${font}`;
    ctx.textBaseline = "top";
    ctx.textAlign = "left";

    if (isMono) {
      const innerFit = truncateCanvasText(
        ctx,
        title,
        rect.width - padX * 2 - badgeReserve - ctx.measureText("┤  ├").width,
      );
      ctx.fillStyle = cs.accent;
      ctx.fillText("┤ ", rect.x + padX, rect.y + padY);
      const wL = ctx.measureText("┤ ").width;
      ctx.fillStyle = cs.text;
      ctx.fillText(innerFit, rect.x + padX + wL, rect.y + padY);
      const wT = ctx.measureText(innerFit).width;
      ctx.fillStyle = cs.accent;
      ctx.fillText(" ├", rect.x + padX + wL + wT, rect.y + padY);
    } else {
      const fit = truncateCanvasText(
        ctx,
        title,
        rect.width - padX * 2 - badgeReserve,
      );
      ctx.fillStyle = isRev
        ? rgbaString(cs.reverse_ink, cs.text_opacity)
        : rgbaString(cs.text, cs.text_opacity);
      ctx.fillText(fit, rect.x + padX, rect.y + padY);
    }
  }

  if (dynamic) {
    if (isMono) {
      const statusTxt = playing ? "● LIVE" : "⏸ PAUSE";
      ctx.font = `700 11px ${MONOSPACE_STACK}`;
      ctx.textAlign = "right";
      ctx.textBaseline = "top";
      ctx.fillStyle = playing ? "#22c55e" : "#eab308";
      ctx.fillText(statusTxt, rect.x + rect.width - padX, rect.y + padY + 1);
    } else {
      const dotX = rect.x + rect.width - padX - 4;
      const dotY = rect.y + padY + 7 * s;
      ctx.beginPath();
      ctx.arc(dotX, dotY, 4.2, 0, Math.PI * 2);
      ctx.fillStyle = isRev
        ? rgbaString(cs.reverse_ink, 0.85)
        : playing
          ? "#22c55e"
          : "#eab308";
      ctx.fill();
    }
  }

  // Render wrapped multi-row legend (either below title or below xlabel)
  const localLegendHits: LegendHitBox[] = [];
  if (layout.legendRows.length > 0) {
    const font = isMono ? MONOSPACE_STACK : cs.font;
    const fontPx = Math.max(10, Math.round(11.5 * s));
    const textCol = isRev
      ? rgbaString(cs.reverse_ink, cs.text_opacity * 0.92)
      : rgbaString(cs.text, cs.text_opacity * 0.92);

    ctx.font = `600 ${fontPx}px ${font}`;
    ctx.textBaseline = "middle";
    ctx.textAlign = "left";

    const swLen = 14 * s;
    const swGap = 5 * s;
    const itGap = 16 * s;

    layout.legendRows.forEach((row, rIdx) => {
      const cy = layout.legendBaseY + (rIdx + 0.5) * layout.legendRowHeight;
      let curX = rect.x + padX;
      for (const item of row) {
        const vis = getLegendItemVisibility(rect.id, item.label);
        localLegendHits.push({
          cellId: rect.id,
          label: item.label,
          relX: curX - rect.x - 4 * s,
          relY: cy - rect.y - layout.legendRowHeight * 0.5,
          width: item.width + 8 * s,
          height: layout.legendRowHeight,
        });

        ctx.save();
        ctx.globalAlpha *= 0.34 + 0.66 * vis;
        if (item.markerIcon) {
          drawIconCanvas(
            ctx,
            item.markerIcon,
            curX + swLen * 0.5,
            cy,
            5 * s,
            item.color,
            1.0,
            true,
          );
        } else if (item.markerShape) {
          drawMiniLegendShape(
            ctx,
            curX + swLen * 0.5,
            cy,
            5 * s,
            item.markerShape,
            item.color,
          );
        } else {
          ctx.beginPath();
          if (item.linestyle === "dashed") ctx.setLineDash([4, 3]);
          else if (item.linestyle === "dotted") ctx.setLineDash([1.5, 2.5]);
          else ctx.setLineDash([]);
          ctx.strokeStyle = item.color;
          ctx.lineWidth = 2.4;
          ctx.moveTo(curX, cy);
          ctx.lineTo(curX + swLen, cy);
          ctx.stroke();
          ctx.setLineDash([]);
        }

        ctx.fillStyle = textCol;
        ctx.fillText(item.label, curX + swLen + swGap, cy);
        if (vis < 0.99) {
          const lblW = ctx.measureText(item.label).width;
          ctx.beginPath();
          ctx.strokeStyle = textCol;
          ctx.lineWidth = 1.1;
          ctx.moveTo(curX + swLen + swGap, cy);
          ctx.lineTo(curX + swLen + swGap + lblW * (1 - vis), cy);
          ctx.stroke();
        }
        ctx.restore();
        curX += item.width + itGap;
      }
    });
  }
  registerLegendHitBoxes(rect.id, localLegendHits);
  ctx.restore();
}

function drawMiniLegendShape(
  ctx: CanvasRenderingContext2D,
  cx: number,
  cy: number,
  r: number,
  shape: ScatterMarkerShape,
  color: string,
): void {
  ctx.beginPath();
  if (shape === "circle") {
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
  } else if (shape === "square") {
    const h = r * 0.88;
    ctx.rect(cx - h, cy - h, h * 2, h * 2);
  } else if (shape === "diamond") {
    const d = r * 1.15;
    ctx.moveTo(cx, cy - d);
    ctx.lineTo(cx + d, cy);
    ctx.lineTo(cx, cy + d);
    ctx.lineTo(cx - d, cy);
    ctx.closePath();
  } else if (shape === "triangle") {
    ctx.moveTo(cx, cy - r * 1.16);
    ctx.lineTo(cx + r * 1.06, cy + r * 0.82);
    ctx.lineTo(cx - r * 1.06, cy + r * 0.82);
    ctx.closePath();
  } else {
    const L = r * 1.1;
    const t = r * 0.38;
    const pts: Array<[number, number]> = [
      [-t, -L],
      [t, -L],
      [t, -t],
      [L, -t],
      [L, t],
      [t, t],
      [t, L],
      [-t, L],
      [-t, t],
      [-L, t],
      [-L, -t],
      [-t, -t],
    ];
    const c45 = Math.SQRT1_2;
    pts.forEach(([dx, dy], idx) => {
      const rx = shape === "cross" ? (dx - dy) * c45 : dx;
      const ry = shape === "cross" ? (dx + dy) * c45 : dy;
      if (idx === 0) ctx.moveTo(cx + rx, cy + ry);
      else ctx.lineTo(cx + rx, cy + ry);
    });
    ctx.closePath();
  }
  ctx.fillStyle = color;
  ctx.fill();
}

export function renderAxis2DScaffold(
  ctx: CanvasRenderingContext2D,
  layout: Axis2DLayout,
  cs: ResolvedCellStyle,
  xlabel: string,
  ylabel: string,
  showGrid: boolean,
): void {
  const { area, bounds, xTicks, yTicks, maxYTickWidth, effFontScale: s } = layout;
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const tickFontPx = Math.max(10, Math.round(11 * s));
  const labelFontPx = Math.max(11, Math.round(12 * s));

  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const inkAlpha = isRev ? cs.muted_opacity : 0.85;
  const gridColor = isRev
    ? rgbaString(cs.reverse_ink, 0.14)
    : rgbaString(cs.muted, 0.16);
  const spineColor = isRev
    ? rgbaString(cs.reverse_ink, 0.32)
    : rgbaString(cs.muted, 0.35);

  ctx.save();
  ctx.lineWidth = 1;

  // Batch ALL gridlines into a single stroke() call for maximum Canvas 2D throughput
  if (showGrid) {
    const minorY = isNonLinearScale(bounds.yscaleSpec)
      ? computeScaleTicks(bounds.yMin, bounds.yMax, 5, bounds.yscaleSpec).minor
      : [];
    const minorX = isNonLinearScale(bounds.xscaleSpec)
      ? computeScaleTicks(bounds.xMin, bounds.xMax, 5, bounds.xscaleSpec).minor
      : [];
    if (minorX.length > 0 || minorY.length > 0) {
      ctx.beginPath();
      ctx.strokeStyle = isRev
        ? rgbaString(cs.reverse_ink, 0.06)
        : rgbaString(cs.muted, 0.07);
      for (const myt of minorY) {
        const py = dataToCanvasY(myt, area, bounds);
        ctx.moveTo(area.x, py);
        ctx.lineTo(area.x + area.width, py);
      }
      for (const mxt of minorX) {
        const px = dataToCanvasX(mxt, area, bounds);
        ctx.moveTo(px, area.y);
        ctx.lineTo(px, area.y + area.height);
      }
      ctx.stroke();
    }
  }
  if (showGrid && (xTicks.length > 0 || yTicks.length > 0)) {
    ctx.beginPath();
    ctx.strokeStyle = gridColor;
    for (const yt of yTicks) {
      const py = dataToCanvasY(yt, area, bounds);
      ctx.moveTo(area.x, py);
      ctx.lineTo(area.x + area.width, py);
    }
    for (const xt of xTicks) {
      const px = dataToCanvasX(xt, area, bounds);
      ctx.moveTo(px, area.y);
      ctx.lineTo(px, area.y + area.height);
    }
    ctx.stroke();
  }

  // Horizontal Y tick labels
  ctx.font = `500 ${tickFontPx}px ${font}`;
  ctx.fillStyle = rgbaString(inkBase, inkAlpha);
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  const yLblStride = Math.max(
    1,
    Math.ceil(yTicks.length / Math.max(2, Math.floor(area.height / (18 * s)))),
  );
  yTicks.forEach((yt, yIdx) => {
    if (yIdx % yLblStride === 0) {
      const py = dataToCanvasY(yt, area, bounds);
      ctx.fillText(formatScaleTick(yt, bounds.yscaleSpec), area.x - 8 * s, py);
    }
  });

  // Vertical X tick labels
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  const xLblStride = Math.max(
    1,
    Math.ceil(xTicks.length / Math.max(2, Math.floor(area.width / (38 * s)))),
  );
  xTicks.forEach((xt, xIdx) => {
    if (xIdx % xLblStride === 0) {
      const px = dataToCanvasX(xt, area, bounds);
      ctx.fillText(formatScaleTick(xt, bounds.xscaleSpec), px, area.y + area.height + 7 * s);
    }
  });

  // Axis L-spine
  ctx.beginPath();
  ctx.strokeStyle = spineColor;
  ctx.lineWidth = 1.2;
  ctx.moveTo(area.x, area.y);
  ctx.lineTo(area.x, area.y + area.height);
  ctx.lineTo(area.x + area.width, area.y + area.height);
  ctx.stroke();

  // X (bottom) & Y (left rotated -90°) axis titles
  ctx.font = `600 ${labelFontPx}px ${font}`;
  ctx.fillStyle = rgbaString(inkBase, Math.min(1, inkAlpha + 0.12));
  if (xlabel) {
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillText(xlabel, area.x + area.width / 2, area.y + area.height + 25 * s);
  }
  if (ylabel) {
    const yLabelX = Math.max(
      rectSafeLeft(area.x, maxYTickWidth, s),
      8 * s,
    );
    ctx.save();
    ctx.translate(yLabelX, area.y + area.height / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.textAlign = "center";
    ctx.textBaseline = "bottom";
    ctx.fillText(ylabel, 0, 0);
    ctx.restore();
  }

  ctx.restore();
}

function rectSafeLeft(areaX: number, maxYTickWidth: number, s: number): number {
  return areaX - 16 * s - maxYTickWidth;
}

export function findNearestPlotPoint(
  cell: PlotCellSpec,
  area: PlotArea,
  bounds: AxisBounds,
  worldX: number,
  worldY: number,
): SnappedPoint | null {
  if (
    worldX < area.x - 10 ||
    worldX > area.x + area.width + 10 ||
    worldY < area.y - 10 ||
    worldY > area.y + area.height + 10
  ) {
    return null;
  }

  let best: SnappedPoint | null = null;
  let bestScore = Infinity;

  cell.series.forEach((s, sIdx) => {
    if (isLegendItemHidden(cell.id, s.label)) return;
    const n = Math.min(s.x.length, s.y.length);
    const col = pickSeriesColor(s.color, sIdx, cell.color ?? "#38bdf8");
    for (let i = 0; i < n; i++) {
      const dxData = s.x[i]!;
      const dyData = s.y[i]!;
      if (!Number.isFinite(dxData) || !Number.isFinite(dyData)) continue;
      const cx = dataToCanvasX(dxData, area, bounds);
      const cy = dataToCanvasY(dyData, area, bounds);
      // Prioritize horizontal proximity (cursor column) with slight vertical tie-breaking
      const dist = Math.abs(cx - worldX) * 2.2 + Math.abs(cy - worldY) * 0.45;
      if (dist < bestScore) {
        bestScore = dist;
        best = {
          seriesIndex: sIdx,
          pointIndex: i,
          seriesLabel: s.label,
          color: col,
          dataX: dxData,
          dataY: dyData,
          canvasX: cx,
          canvasY: cy,
        };
      }
    }
  });

  return best;
}

export function resolveStickyPlotPoint(
  cell: PlotCellSpec,
  area: PlotArea,
  bounds: AxisBounds,
  pointerWorld: { x: number; y: number } | null,
): SnappedPoint | null {
  return resolveStickyHoverTarget<
    { s: number; p: number; x: number },
    SnappedPoint
  >(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      const hit = findNearestPlotPoint(cell, area, bounds, wx, wy);
      return hit
        ? {
            id: { s: hit.seriesIndex, p: hit.pointIndex, x: hit.dataX },
            target: hit,
          }
        : null;
    },
    (id) => {
      const sr = cell.series[id.s];
      if (!sr || sr.x.length === 0 || sr.y.length === 0) return null;
      const n = Math.min(sr.x.length, sr.y.length);
      let idx = -1;
      for (let i = 0; i < n; i++) {
        if (Math.abs(sr.x[i]! - id.x) < 1e-9) {
          idx = i;
          break;
        }
      }
      if (idx < 0) {
        idx = Math.min(id.p, n - 1);
      }
      const dx = sr.x[idx]!;
      const dy = sr.y[idx]!;
      if (
        !Number.isFinite(dx) ||
        !Number.isFinite(dy) ||
        dx < bounds.xMin - 1e-9 ||
        dx > bounds.xMax + 1e-9
      ) {
        return null;
      }
      return {
        seriesIndex: id.s,
        pointIndex: idx,
        seriesLabel: sr.label,
        color: pickSeriesColor(sr.color, id.s, cell.color ?? "#38bdf8"),
        dataX: dx,
        dataY: dy,
        canvasX: dataToCanvasX(dx, area, bounds),
        canvasY: dataToCanvasY(dy, area, bounds),
      };
    },
  );
}

export function renderHoverTooltip(
  ctx: CanvasRenderingContext2D,
  area: PlotArea,
  snapped: SnappedPoint,
  cs: ResolvedCellStyle,
  alpha: number,
): void {
  if (alpha <= 0.01) return;
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;

  ctx.save();
  ctx.globalAlpha = alpha;

  // Vertical magnetic crosshair line
  ctx.beginPath();
  ctx.setLineDash([4, 4]);
  ctx.strokeStyle = rgbaString(snapped.color, 0.55);
  ctx.lineWidth = 1.2;
  ctx.moveTo(snapped.canvasX, area.y);
  ctx.lineTo(snapped.canvasX, area.y + area.height);
  ctx.stroke();
  ctx.setLineDash([]);

  // Highlight glow + crisp dot on snapped point
  ctx.beginPath();
  ctx.arc(snapped.canvasX, snapped.canvasY, 7, 0, Math.PI * 2);
  ctx.fillStyle = rgbaString(snapped.color, 0.28);
  ctx.fill();

  ctx.beginPath();
  ctx.arc(snapped.canvasX, snapped.canvasY, 4, 0, Math.PI * 2);
  ctx.fillStyle = snapped.color;
  ctx.fill();
  ctx.lineWidth = 1.5;
  ctx.strokeStyle = "#ffffff";
  ctx.stroke();

  // Floating glass tooltip pill
  const coordText = `(${formatTickNumber(snapped.dataX)}, ${formatTickNumber(snapped.dataY)})`;
  const text = snapped.seriesLabel
    ? `${snapped.seriesLabel}: ${coordText}`
    : coordText;

  ctx.font = `600 11.5px ${font}`;
  const tw = ctx.measureText(text).width;
  const boxW = tw + 20;
  const boxH = 26;
  let bx = snapped.canvasX + 10;
  let by = snapped.canvasY - boxH - 10;
  if (bx + boxW > area.x + area.width) bx = snapped.canvasX - boxW - 10;
  if (by < area.y) by = snapped.canvasY + 10;

  ctx.beginPath();
  addRoundedRectSubpath(ctx, bx, by, boxW, boxH, 7);
  ctx.fillStyle = "rgba(15, 23, 42, 0.90)";
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = rgbaString(snapped.color, 0.75);
  ctx.stroke();

  ctx.fillStyle = "#f8fafc";
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.fillText(text, bx + 10, by + boxH / 2);

  ctx.restore();
}

function clipInfiniteLineToBox(
  x1: number,
  y1: number,
  dx: number,
  dy: number,
  xMin: number,
  xMax: number,
  yMin: number,
  yMax: number,
): Array<[number, number]> {
  const eps = 1e-12;
  const pts: Array<[number, number]> = [];
  if (Math.abs(dx) > eps) {
    for (const bx of [xMin, xMax]) {
      const t = (bx - x1) / dx;
      const y = y1 + t * dy;
      if (y >= yMin - 1e-9 * Math.abs(yMax - yMin) && y <= yMax + 1e-9 * Math.abs(yMax - yMin)) {
        pts.push([bx, Math.max(yMin, Math.min(yMax, y))]);
      }
    }
  }
  if (Math.abs(dy) > eps) {
    for (const by of [yMin, yMax]) {
      const t = (by - y1) / dy;
      const x = x1 + t * dx;
      if (x >= xMin - 1e-9 * Math.abs(xMax - xMin) && x <= xMax + 1e-9 * Math.abs(xMax - xMin)) {
        pts.push([Math.max(xMin, Math.min(xMax, x)), by]);
      }
    }
  }
  const uniq: Array<[number, number]> = [];
  const tol = 1e-7 * Math.max(1, Math.abs(xMax - xMin), Math.abs(yMax - yMin));
  for (const p of pts) {
    if (!uniq.some((q) => Math.hypot(p[0] - q[0], p[1] - q[1]) <= tol)) {
      uniq.push(p);
    }
  }
  if (uniq.length < 2) return [];
  uniq.sort((a, b) => (a[0] - x1) * dx + (a[1] - y1) * dy - ((b[0] - x1) * dx + (b[1] - y1) * dy));
  return [uniq[0]!, uniq[uniq.length - 1]!];
}

export function resolveThresholdGeometry(
  th: ThresholdSpec,
  bounds: AxisBounds,
): {
  fillPolygons: Array<Array<[number, number]>>;
  contourLines: Array<Array<[number, number]>>;
  labelAnchor: [number, number] | null;
} {
  const a = th.analytic;
  if (!a) {
    return {
      fillPolygons: th.fill_polygons,
      contourLines: th.contour_lines,
      labelAnchor: th.label_anchor,
    };
  }
  const { xMin, xMax, yMin, yMax } = bounds;
  const fillPolygons: Array<Array<[number, number]>> = [];
  const contourLines: Array<Array<[number, number]>> = [];
  let labelAnchor: [number, number] | null = null;
  const wantLabel = th.show_label !== false && th.label.trim().length > 0;

  if (a.kind === "line") {
    const clipped = clipInfiniteLineToBox(a.x1, a.y1, a.dx, a.dy, xMin, xMax, yMin, yMax);
    if (clipped.length === 2) {
      contourLines.push(clipped);
      if (wantLabel) {
        labelAnchor = [
          clipped[0]![0] + 0.82 * (clipped[1]![0] - clipped[0]![0]),
          clipped[0]![1] + 0.82 * (clipped[1]![1] - clipped[0]![1]),
        ];
      }
    }
  } else if (a.kind === "segments") {
    const decX = (v: number | "-inf" | "+inf"): number =>
      v === "-inf" ? xMin : v === "+inf" ? xMax : v;
    const decY = (v: number | "-inf" | "+inf"): number =>
      v === "-inf" ? yMin : v === "+inf" ? yMax : v;
    for (const [sx0, sy0, sx1, sy1] of a.segments) {
      contourLines.push([
        [decX(sx0), decY(sy0)],
        [decX(sx1), decY(sy1)],
      ]);
    }
    if (wantLabel && contourLines.length > 0) {
      const last = contourLines[contourLines.length - 1]!;
      labelAnchor = [
        0.5 * (last[0]![0] + last[1]![0]),
        0.5 * (last[0]![1] + last[1]![1]),
      ];
    }
  } else if (a.kind === "axis") {
    let bx0 = xMin;
    let bx1 = xMax;
    let by0 = yMin;
    let by1 = yMax;
    if (a.y_mode === "line" && a.y0 !== null) {
      contourLines.push([[xMin, a.y0], [xMax, a.y0]]);
      if (wantLabel) labelAnchor = [xMax - (xMax - xMin) * 0.03, a.y0];
    } else if (a.y_mode === "gt" && a.y0 !== null) {
      by0 = Math.max(by0, a.y0);
      contourLines.push([[xMin, a.y0], [xMax, a.y0]]);
      if (wantLabel) labelAnchor = [xMax - (xMax - xMin) * 0.03, a.y0];
    } else if (a.y_mode === "lt" && a.y1 !== null) {
      by1 = Math.min(by1, a.y1);
      contourLines.push([[xMin, a.y1], [xMax, a.y1]]);
      if (wantLabel) labelAnchor = [xMax - (xMax - xMin) * 0.03, a.y1];
    } else if (a.y_mode === "band" && a.y0 !== null && a.y1 !== null) {
      by0 = Math.max(by0, a.y0);
      by1 = Math.min(by1, a.y1);
      contourLines.push([[xMin, a.y0], [xMax, a.y0]]);
      contourLines.push([[xMin, a.y1], [xMax, a.y1]]);
      if (wantLabel) labelAnchor = [xMax - (xMax - xMin) * 0.03, a.y1];
    }

    if (a.x_mode === "line" && a.x0 !== null) {
      contourLines.push([[a.x0, yMin], [a.x0, yMax]]);
      if (wantLabel) labelAnchor = [a.x0, yMax - (yMax - yMin) * 0.06];
    } else if (a.x_mode === "gt" && a.x0 !== null) {
      bx0 = Math.max(bx0, a.x0);
      contourLines.push([[a.x0, yMin], [a.x0, yMax]]);
      if (wantLabel) labelAnchor = [a.x0, yMax - (yMax - yMin) * 0.06];
    } else if (a.x_mode === "lt" && a.x1 !== null) {
      bx1 = Math.min(bx1, a.x1);
      contourLines.push([[a.x1, yMin], [a.x1, yMax]]);
      if (wantLabel) labelAnchor = [a.x1, yMax - (yMax - yMin) * 0.06];
    } else if (a.x_mode === "band" && a.x0 !== null && a.x1 !== null) {
      bx0 = Math.max(bx0, a.x0);
      bx1 = Math.min(bx1, a.x1);
      contourLines.push([[a.x0, yMin], [a.x0, yMax]]);
      contourLines.push([[a.x1, yMin], [a.x1, yMax]]);
      if (wantLabel) labelAnchor = [a.x1, yMax - (yMax - yMin) * 0.06];
    }

    if (a.fill && bx1 > bx0 && by1 > by0) {
      fillPolygons.push([
        [bx0, by0],
        [bx1, by0],
        [bx1, by1],
        [bx0, by1],
      ]);
    }
  }

  return { fillPolygons, contourLines, labelAnchor };
}

export interface Axis2DPanZoomState {
  xMin: number;
  xMax: number;
  yMin: number;
  yMax: number;
  baseXMin: number;
  baseXMax: number;
  baseYMin: number;
  baseYMax: number;
  targetXMin?: number;
  targetXMax?: number;
  targetYMin?: number;
  targetYMax?: number;
  autoScrolling?: boolean;
  isLogX: boolean;
  isLogY: boolean;
  plotArea: PlotArea | null;
  enabled: boolean;
  active: boolean;
}

const axis2DPanZoomRegistry = new Map<string, Axis2DPanZoomState>();

export function hasInfiniteAnalyticThresholds(
  thresholds: ThresholdSpec[] | undefined,
): boolean {
  if (!thresholds || thresholds.length === 0) return false;
  return thresholds.some((th) => Boolean(th.analytic));
}

export function resetAllAxis2DPanZooms(): void {
  for (const st of axis2DPanZoomRegistry.values()) {
    st.xMin = st.baseXMin;
    st.xMax = st.baseXMax;
    st.yMin = st.baseYMin;
    st.yMax = st.baseYMax;
    st.autoScrolling = false;
    st.active = false;
  }
}

export function resetAxis2DPanZoom(cellId: string): boolean {
  const st = axis2DPanZoomRegistry.get(cellId);
  if (!st) return false;
  st.xMin = st.baseXMin;
  st.xMax = st.baseXMax;
  st.yMin = st.baseYMin;
  st.yMax = st.baseYMax;
  st.autoScrolling = false;
  st.active = false;
  return true;
}

export function scrollAxis2DToPoint(
  cellId: string,
  targetX: number,
  targetY: number,
): boolean {
  const st = axis2DPanZoomRegistry.get(cellId);
  if (!st || !st.enabled || !Number.isFinite(targetX) || !Number.isFinite(targetY)) {
    return false;
  }
  const curW = Math.max(1e-9, st.xMax - st.xMin);
  const curH = Math.max(1e-9, st.yMax - st.yMin);
  const padX = curW * 0.14;
  const padY = curH * 0.14;

  const refXMin = st.autoScrolling && st.targetXMin !== undefined ? st.targetXMin : st.xMin;
  const refXMax = st.autoScrolling && st.targetXMax !== undefined ? st.targetXMax : st.xMax;
  const refYMin = st.autoScrolling && st.targetYMin !== undefined ? st.targetYMin : st.yMin;
  const refYMax = st.autoScrolling && st.targetYMax !== undefined ? st.targetYMax : st.yMax;

  let nextXMin = refXMin;
  let nextXMax = refXMax;
  let nextYMin = refYMin;
  let nextYMax = refYMax;
  let needsMove = false;

  if (targetX < refXMin + padX) {
    const shift = targetX - (refXMin + curW * 0.35);
    nextXMin = refXMin + shift;
    nextXMax = nextXMin + curW;
    needsMove = true;
  } else if (targetX > refXMax - padX) {
    const shift = targetX - (refXMax - curW * 0.35);
    nextXMin = refXMin + shift;
    nextXMax = nextXMin + curW;
    needsMove = true;
  }

  if (targetY < refYMin + padY) {
    const shift = targetY - (refYMin + curH * 0.35);
    nextYMin = refYMin + shift;
    nextYMax = nextYMin + curH;
    needsMove = true;
  } else if (targetY > refYMax - padY) {
    const shift = targetY - (refYMax - curH * 0.35);
    nextYMin = refYMin + shift;
    nextYMax = nextYMin + curH;
    needsMove = true;
  }

  if (!needsMove) return Boolean(st.autoScrolling);
  st.targetXMin = nextXMin;
  st.targetXMax = nextXMax;
  st.targetYMin = nextYMin;
  st.targetYMax = nextYMax;
  st.autoScrolling = true;
  st.active = true;
  return true;
}

export function stepAxis2DAutoScrolls(): boolean {
  let anyActive = false;
  const alpha = 0.2;
  for (const st of axis2DPanZoomRegistry.values()) {
    if (
      !st.autoScrolling ||
      st.targetXMin === undefined ||
      st.targetXMax === undefined ||
      st.targetYMin === undefined ||
      st.targetYMax === undefined
    ) {
      continue;
    }
    const dx0 = st.targetXMin - st.xMin;
    const dx1 = st.targetXMax - st.xMax;
    const dy0 = st.targetYMin - st.yMin;
    const dy1 = st.targetYMax - st.yMax;
    const epsX = Math.max(1e-6, (st.xMax - st.xMin) * 1e-3);
    const epsY = Math.max(1e-6, (st.yMax - st.yMin) * 1e-3);
    if (
      Math.abs(dx0) <= epsX &&
      Math.abs(dx1) <= epsX &&
      Math.abs(dy0) <= epsY &&
      Math.abs(dy1) <= epsY
    ) {
      st.xMin = st.targetXMin;
      st.xMax = st.targetXMax;
      st.yMin = st.targetYMin;
      st.yMax = st.targetYMax;
      st.autoScrolling = false;
    } else {
      st.xMin += dx0 * alpha;
      st.xMax += dx1 * alpha;
      st.yMin += dy0 * alpha;
      st.yMax += dy1 * alpha;
      anyActive = true;
    }
  }
  return anyActive;
}

export function isAnyAxis2DAutoScrolling(): boolean {
  for (const st of axis2DPanZoomRegistry.values()) {
    if (st.autoScrolling) return true;
  }
  return false;
}

export function applyAxis2DPanZoom(
  cellId: string,
  baseBounds: AxisBounds,
  enabled: boolean,
): AxisBounds {
  const isLogX = baseBounds.xscaleSpec?.type === "log";
  const isLogY = baseBounds.yscaleSpec?.type === "log";
  let st = axis2DPanZoomRegistry.get(cellId);
  if (!enabled) {
    if (st) st.enabled = false;
    return baseBounds;
  }
  if (!st) {
    st = {
      xMin: baseBounds.xMin,
      xMax: baseBounds.xMax,
      yMin: baseBounds.yMin,
      yMax: baseBounds.yMax,
      baseXMin: baseBounds.xMin,
      baseXMax: baseBounds.xMax,
      baseYMin: baseBounds.yMin,
      baseYMax: baseBounds.yMax,
      isLogX,
      isLogY,
      plotArea: null,
      enabled: true,
      active: false,
    };
    axis2DPanZoomRegistry.set(cellId, st);
  } else {
    st.enabled = true;
    st.isLogX = isLogX;
    st.isLogY = isLogY;
    st.baseXMin = baseBounds.xMin;
    st.baseXMax = baseBounds.xMax;
    st.baseYMin = baseBounds.yMin;
    st.baseYMax = baseBounds.yMax;
    if (!st.active) {
      st.xMin = baseBounds.xMin;
      st.xMax = baseBounds.xMax;
      st.yMin = baseBounds.yMin;
      st.yMax = baseBounds.yMax;
    }
  }
  if (!st.active) return baseBounds;
  return {
    ...baseBounds,
    xMin: st.xMin,
    xMax: st.xMax,
    yMin: st.yMin,
    yMax: st.yMax,
  };
}

export function registerAxis2DPanZoomArea(
  cellId: string,
  plotArea: PlotArea,
  enabled: boolean,
): void {
  const st = axis2DPanZoomRegistry.get(cellId);
  if (!st) return;
  st.plotArea = plotArea;
  st.enabled = enabled;
}

export function isAxis2DPanZoomEnabled(cellId: string): boolean {
  const st = axis2DPanZoomRegistry.get(cellId);
  return Boolean(st && st.enabled && st.plotArea);
}

export function isAxis2DPannedOrZoomed(cellId: string): boolean {
  const st = axis2DPanZoomRegistry.get(cellId);
  return Boolean(st && st.enabled && st.active);
}

export function isAxis2DPointInPlotArea(
  cellId: string,
  worldX: number,
  worldY: number,
): boolean {
  const st = axis2DPanZoomRegistry.get(cellId);
  if (!st || !st.enabled || !st.plotArea) return false;
  const a = st.plotArea;
  return (
    worldX >= a.x &&
    worldX <= a.x + a.width &&
    worldY >= a.y &&
    worldY <= a.y + a.height
  );
}

export function panAxis2DData(
  cellId: string,
  dxWorld: number,
  dyWorld: number,
): boolean {
  const st = axis2DPanZoomRegistry.get(cellId);
  if (!st || !st.enabled || !st.plotArea) return false;
  const a = st.plotArea;
  const fracX = dxWorld / Math.max(1e-6, a.width);
  const fracY = dyWorld / Math.max(1e-6, a.height);

  if (st.isLogX && st.xMin > 0 && st.xMax > st.xMin) {
    const l0 = Math.log10(st.xMin);
    const l1 = Math.log10(st.xMax);
    const dl = -fracX * (l1 - l0);
    st.xMin = Math.max(1e-12, 10 ** (l0 + dl));
    st.xMax = Math.max(st.xMin * 1.01, 10 ** (l1 + dl));
  } else {
    const dxData = -fracX * (st.xMax - st.xMin);
    st.xMin += dxData;
    st.xMax += dxData;
  }

  if (st.isLogY && st.yMin > 0 && st.yMax > st.yMin) {
    const l0 = Math.log10(st.yMin);
    const l1 = Math.log10(st.yMax);
    const dl = fracY * (l1 - l0);
    st.yMin = Math.max(1e-12, 10 ** (l0 + dl));
    st.yMax = Math.max(st.yMin * 1.01, 10 ** (l1 + dl));
  } else {
    const dyData = fracY * (st.yMax - st.yMin);
    st.yMin += dyData;
    st.yMax += dyData;
  }

  st.autoScrolling = false;
  st.active = true;
  return true;
}

export function zoomAxis2DDataAt(
  cellId: string,
  worldX: number,
  worldY: number,
  factor: number,
): boolean {
  const st = axis2DPanZoomRegistry.get(cellId);
  if (!st || !st.enabled || !st.plotArea) return false;
  const a = st.plotArea;
  const u = Math.max(0, Math.min(1, (worldX - a.x) / Math.max(1e-6, a.width)));
  const v = Math.max(0, Math.min(1, (a.y + a.height - worldY) / Math.max(1e-6, a.height)));

  if (st.isLogX && st.xMin > 0 && st.xMax > st.xMin) {
    const l0 = Math.log10(st.xMin);
    const l1 = Math.log10(st.xMax);
    const curSpan = Math.max(1e-6, l1 - l0);
    const nextSpan = Math.max(0.05, Math.min(18, curSpan / factor));
    const anchor = l0 + u * curSpan;
    const nl0 = anchor - u * nextSpan;
    st.xMin = Math.max(1e-12, 10 ** nl0);
    st.xMax = Math.max(st.xMin * 1.01, 10 ** (nl0 + nextSpan));
  } else {
    const baseW = Math.max(1e-9, st.baseXMax - st.baseXMin);
    const curW = Math.max(1e-12, st.xMax - st.xMin);
    const nextW = Math.max(baseW / 1e5, Math.min(baseW * 1e5, curW / factor));
    const anchorX = st.xMin + u * curW;
    st.xMin = anchorX - u * nextW;
    st.xMax = st.xMin + nextW;
  }

  if (st.isLogY && st.yMin > 0 && st.yMax > st.yMin) {
    const l0 = Math.log10(st.yMin);
    const l1 = Math.log10(st.yMax);
    const curSpan = Math.max(1e-6, l1 - l0);
    const nextSpan = Math.max(0.05, Math.min(18, curSpan / factor));
    const anchor = l0 + v * curSpan;
    const nl0 = anchor - v * nextSpan;
    st.yMin = Math.max(1e-12, 10 ** nl0);
    st.yMax = Math.max(st.yMin * 1.01, 10 ** (nl0 + nextSpan));
  } else {
    const baseH = Math.max(1e-9, st.baseYMax - st.baseYMin);
    const curH = Math.max(1e-12, st.yMax - st.yMin);
    const nextH = Math.max(baseH / 1e5, Math.min(baseH * 1e5, curH / factor));
    const anchorY = st.yMin + v * curH;
    st.yMin = anchorY - v * nextH;
    st.yMax = st.yMin + nextH;
  }

  st.active = true;
  return true;
}

export function scrollAxis2DDataByWheel(
  cellId: string,
  deltaX: number,
  deltaY: number,
  worldX: number,
  worldY: number,
  shiftKey: boolean,
): boolean {
  if (!isAxis2DPointInPlotArea(cellId, worldX, worldY)) return false;
  if (shiftKey || Math.abs(deltaX) > Math.abs(deltaY) * 0.65) {
    const dx = shiftKey && Math.abs(deltaX) < 0.5 ? -deltaY : -deltaX;
    const dy = shiftKey ? 0 : -deltaY;
    return panAxis2DData(cellId, dx * 0.65, dy * 0.65);
  }
  const factor = deltaY < 0 ? 1.16 : 1 / 1.16;
  return zoomAxis2DDataAt(cellId, worldX, worldY, factor);
}

export function renderAxis2DPanBadge(
  ctx: CanvasRenderingContext2D,
  area: PlotArea,
  cellId: string,
  cs: ResolvedCellStyle,
): void {
  const st = axis2DPanZoomRegistry.get(cellId);
  if (!st || !st.enabled || !st.active) return;
  const baseW = Math.max(1e-12, st.baseXMax - st.baseXMin);
  const curW = Math.max(1e-12, st.xMax - st.xMin);
  const zf = baseW / curW;
  const zTxt =
    Math.abs(zf - 1) > 0.04
      ? zf >= 10
        ? `${Math.round(zf)}×`
        : `${zf.toFixed(1)}×`
      : "Pan";
  const label = `${zTxt} · dblclick reset`;
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;

  ctx.save();
  ctx.font = `600 10px ${font}`;
  const tw = ctx.measureText(label).width;
  const bw = tw + 14;
  const bh = 18;
  const bx = area.x + area.width - bw - 6;
  const by = area.y + 6;
  ctx.beginPath();
  addRoundedRectSubpath(ctx, bx, by, bw, bh, 5);
  ctx.fillStyle = "rgba(15, 23, 42, 0.78)";
  ctx.fill();
  ctx.strokeStyle = "rgba(148, 163, 184, 0.35)";
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.fillStyle = "#e2e8f0";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(label, bx + bw / 2, by + bh / 2);
  ctx.restore();
}

function getThresholdLegendVisibility(th: ThresholdSpec, cellId?: string): number {
  if (!th.in_legend || !th.label.trim()) return 1;
  const cid = cellId ?? activeAxis2DCellId;
  return cid ? getLegendItemVisibility(cid, th.label) : 1;
}

function computeCanvasCentroid(
  polys: Array<Array<[number, number]>>,
  area: PlotArea,
  bounds: AxisBounds,
): { x: number; y: number } | null {
  let sx = 0;
  let sy = 0;
  let cnt = 0;
  for (const pts of polys) {
    for (const p of pts) {
      sx += dataToCanvasX(p[0], area, bounds);
      sy += dataToCanvasY(p[1], area, bounds);
      cnt++;
    }
  }
  return cnt > 0 ? { x: sx / cnt, y: sy / cnt } : null;
}

export function renderAxis2DThresholdFills(
  ctx: CanvasRenderingContext2D,
  area: PlotArea,
  bounds: AxisBounds,
  thresholds: ThresholdSpec[] | undefined,
  cellId?: string,
): void {
  if (!thresholds || thresholds.length === 0) return;
  ctx.save();
  ctx.beginPath();
  ctx.rect(
    Math.floor(area.x),
    Math.floor(area.y),
    Math.ceil(area.width),
    Math.ceil(area.height),
  );
  ctx.clip();

  for (const th of thresholds) {
    const vis = getThresholdLegendVisibility(th, cellId);
    if (vis <= 0.01) continue;
    const geom = resolveThresholdGeometry(th, bounds);
    if (geom.fillPolygons.length === 0 || th.fill_alpha <= 1e-4) continue;
    ctx.save();
    if (vis < 0.995) {
      const c = computeCanvasCentroid(geom.fillPolygons, area, bounds);
      if (c) {
        ctx.translate(c.x, c.y);
        ctx.scale(vis, vis);
        ctx.translate(-c.x, -c.y);
      }
      ctx.globalAlpha *= vis;
    }
    ctx.beginPath();
    for (const poly of geom.fillPolygons) {
      if (poly.length < 3) continue;
      ctx.moveTo(
        dataToCanvasX(poly[0]![0], area, bounds),
        dataToCanvasY(poly[0]![1], area, bounds),
      );
      for (let i = 1; i < poly.length; i++) {
        ctx.lineTo(
          dataToCanvasX(poly[i]![0], area, bounds),
          dataToCanvasY(poly[i]![1], area, bounds),
        );
      }
      ctx.closePath();
    }
    ctx.fillStyle = rgbaString(th.color, th.fill_alpha);
    ctx.fill();
    ctx.restore();
  }

  ctx.restore();
}

export function renderAxis2DThresholdOverlays(
  ctx: CanvasRenderingContext2D,
  area: PlotArea,
  bounds: AxisBounds,
  thresholds: ThresholdSpec[] | undefined,
  cs: ResolvedCellStyle,
  strokeScale = 1,
  cellId?: string,
): void {
  if (!thresholds || thresholds.length === 0) return;
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const s = cs.font_scale * strokeScale;

  ctx.save();
  ctx.beginPath();
  ctx.rect(
    Math.floor(area.x),
    Math.floor(area.y),
    Math.ceil(area.width),
    Math.ceil(area.height),
  );
  ctx.clip();

  const placedBadges: Array<[number, number, number, number]> = [];
  const dpr =
    typeof ctx.getTransform === "function"
      ? Math.max(1, ctx.getTransform().a)
      : 1;

  // Pass 1: contours, vertex markers, and icons (registering icon bounding boxes in `placedBadges`)
  for (const th of thresholds) {
    const vis = getThresholdLegendVisibility(th, cellId);
    if (vis <= 0.01) continue;
    const geom = resolveThresholdGeometry(th, bounds);
    ctx.save();
    if (vis < 0.995) {
      const c =
        geom.fillPolygons.length > 0
          ? computeCanvasCentroid(geom.fillPolygons, area, bounds)
          : computeCanvasCentroid(geom.contourLines, area, bounds);
      if (c) {
        ctx.translate(c.x, c.y);
        ctx.scale(vis, vis);
        ctx.translate(-c.x, -c.y);
      }
      ctx.globalAlpha *= vis;
    }
    if (th.linestyle !== "none" && th.alpha > 1e-4 && geom.contourLines.length > 0) {
      ctx.beginPath();
      if (th.linestyle === "dashed") {
        ctx.setLineDash([6 * strokeScale, 4 * strokeScale]);
      } else if (th.linestyle === "dotted") {
        ctx.setLineDash([2 * strokeScale, 3.5 * strokeScale]);
      } else {
        ctx.setLineDash([]);
      }
      for (const line of geom.contourLines) {
        if (line.length < 2) continue;
        ctx.moveTo(
          dataToCanvasX(line[0]![0], area, bounds),
          dataToCanvasY(line[0]![1], area, bounds),
        );
        for (let i = 1; i < line.length; i++) {
          ctx.lineTo(
            dataToCanvasX(line[i]![0], area, bounds),
            dataToCanvasY(line[i]![1], area, bounds),
          );
        }
      }
      ctx.strokeStyle = rgbaString(th.color, th.alpha);
      ctx.lineWidth = Math.max(1, th.linewidth * strokeScale);
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      ctx.stroke();
      ctx.setLineDash([]);
    }

    if (th.vertex_marker && th.vertex_points && th.vertex_points.length > 0) {
      const mr = 3.8 * strokeScale;
      ctx.beginPath();
      for (const vp of th.vertex_points) {
        const vx = dataToCanvasX(vp[0], area, bounds);
        const vy = dataToCanvasY(vp[1], area, bounds);
        ctx.moveTo(vx + mr, vy);
        ctx.arc(vx, vy, mr, 0, Math.PI * 2);
      }
      ctx.fillStyle = "#0f172a";
      ctx.fill();
      ctx.lineWidth = 1.8 * strokeScale;
      ctx.strokeStyle = th.color;
      ctx.stroke();
    }

    if (th.icon_spec && th.icon_anchors && th.icon_anchors.length > 0) {
      const icRad = (th.icon_size ?? 11) * strokeScale;
      const halfSz = Math.max(2.5, icRad * th.icon_spec.scale * 1.25);
      const dy =
        th.icon_spec.anchor === "bottom"
          ? -halfSz
          : th.icon_spec.anchor === "top"
            ? halfSz
            : 0;
      const extR = th.icon_spec.badge ? halfSz * 1.2 : halfSz * 1.02;
      for (const ia of th.icon_anchors) {
        const ix = dataToCanvasX(ia[0], area, bounds);
        const iy = dataToCanvasY(ia[1], area, bounds);
        drawIconCanvas(ctx, th.icon_spec, ix, iy, icRad, th.color, 1, false, dpr);
        placedBadges.push([ix - extR, iy + dy - extR, extR * 2, extR * 2]);
      }
    }
    ctx.restore();
  }

  // Pass 2: inline threshold/polygon label pills (guaranteed zero overlap with icons & sibling pills)
  for (const th of thresholds) {
    const vis = getThresholdLegendVisibility(th, cellId);
    if (vis <= 0.01) continue;
    const geom = resolveThresholdGeometry(th, bounds);
    const lbl = th.label.trim();
    if (lbl && geom.labelAnchor) {
      const px = dataToCanvasX(geom.labelAnchor[0], area, bounds);
      const py = dataToCanvasY(geom.labelAnchor[1], area, bounds);
      const badgeFontPx = Math.max(9, Math.round(10.5 * s));
      ctx.font = `700 ${badgeFontPx}px ${font}`;
      const tw = ctx.measureText(lbl).width;
      const bw = tw + 12 * strokeScale;
      const bh = 17 * s;
      let bx = Math.max(
        area.x + 3,
        Math.min(area.x + area.width - bw - 3, px - bw * 0.5),
      );
      let by = Math.max(
        area.y + 3,
        Math.min(area.y + area.height - bh - 3, py - bh * 0.5),
      );
      const gap = 4 * strokeScale;
      for (let attempt = 0; attempt < 10; attempt++) {
        const hit = placedBadges.find(
          ([ox, oy, ow, oh]) =>
            bx < ox + ow + gap &&
            bx + bw + gap > ox &&
            by < oy + oh + gap &&
            by + bh + gap > oy,
        );
        if (!hit) break;
        const [ox, oy, ow, oh] = hit;
        if (oy + oh + gap + bh <= area.y + area.height - 3) {
          by = oy + oh + gap;
        } else if (oy - bh - gap >= area.y + 3) {
          by = oy - bh - gap;
        } else if (ox + ow + gap + bw <= area.x + area.width - 3) {
          bx = ox + ow + gap;
        } else if (ox - bw - gap >= area.x + 3) {
          bx = ox - bw - gap;
        } else {
          break;
        }
      }
      placedBadges.push([bx, by, bw, bh]);

      ctx.save();
      if (vis < 0.995) ctx.globalAlpha *= vis;
      ctx.beginPath();
      addRoundedRectSubpath(ctx, bx, by, bw, bh, 5);
      ctx.fillStyle = "rgba(15, 23, 42, 0.88)";
      ctx.fill();
      ctx.lineWidth = 1;
      ctx.strokeStyle = rgbaString(th.color, 0.85);
      ctx.stroke();

      ctx.fillStyle = th.color;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(lbl, bx + bw * 0.5, by + bh * 0.5);
      ctx.restore();
    }
  }

  ctx.restore();
}

export function lightenHex(hex: string, u: number): string {
  const s = hex.trim().replace(/^#/, "");
  if (s.length < 6) return "#f8fafc";
  const r = parseInt(s.slice(0, 2), 16) || 56;
  const g = parseInt(s.slice(2, 4), 16) || 189;
  const b = parseInt(s.slice(4, 6), 16) || 248;
  const mix = (c: number) => Math.min(255, Math.round(c + (255 - c) * u));
  return `#${mix(r).toString(16).padStart(2, "0")}${mix(g).toString(16).padStart(2, "0")}${mix(b).toString(16).padStart(2, "0")}`;
}

export interface KeyValueTooltipOptions {
  anchorX: number;
  anchorY: number;
  offsetX?: number;
  accentColor: string;
  title: string;
  rows: Array<[string, string]>;
  highlightRowIndex?: number;
  font: string;
  alpha: number;
}

export function renderKeyValueTooltip(
  ctx: CanvasRenderingContext2D,
  area: PlotArea,
  opts: KeyValueTooltipOptions,
): void {
  if (opts.alpha <= 0.01) return;
  const offsetX = opts.offsetX ?? 14;
  ctx.save();
  ctx.font = `700 11.5px ${opts.font}`;
  let maxW = ctx.measureText(opts.title).width;
  ctx.font = `500 10.5px ${MONOSPACE_STACK}`;
  for (const [k, v] of opts.rows) {
    maxW = Math.max(maxW, ctx.measureText(`${k}:  ${v}`).width);
  }

  const boxW = maxW + 24;
  const boxH = 26 + opts.rows.length * 15;
  let tx = opts.anchorX + offsetX;
  if (tx + boxW > area.x + area.width - 4) tx = opts.anchorX - boxW - offsetX;
  tx = Math.max(area.x + 4, tx);
  const ty = Math.max(
    area.y + 4,
    Math.min(area.y + area.height - boxH - 4, opts.anchorY - boxH * 0.5),
  );

  ctx.globalAlpha = opts.alpha;
  ctx.beginPath();
  addRoundedRectSubpath(ctx, tx, ty, boxW, boxH, 8);
  ctx.fillStyle = "rgba(15, 23, 42, 0.94)";
  ctx.fill();
  ctx.lineWidth = 1.2;
  ctx.strokeStyle = rgbaString(opts.accentColor, 0.88);
  ctx.stroke();

  ctx.fillStyle = "#f8fafc";
  ctx.font = `700 11.5px ${opts.font}`;
  ctx.textAlign = "left";
  ctx.textBaseline = "top";
  ctx.fillText(opts.title, tx + 11, ty + 7);

  ctx.font = `500 10.5px ${MONOSPACE_STACK}`;
  opts.rows.forEach(([k, v], rIdx) => {
    const ryLine = ty + 24 + rIdx * 15;
    ctx.fillStyle = "#94a3b8";
    ctx.textAlign = "left";
    ctx.fillText(k, tx + 11, ryLine);
    ctx.fillStyle =
      opts.highlightRowIndex === rIdx
        ? lightenHex(opts.accentColor, 0.35)
        : "#f8fafc";
    ctx.textAlign = "right";
    ctx.fillText(v, tx + boxW - 11, ryLine);
  });
  ctx.restore();
}

export interface CategoryTickSpec {
  pos: number;
  label: string;
  color?: string;
  bold?: boolean;
}

export interface OrientedAxis2DScaffoldOptions {
  label: string;
  dynamic: boolean;
  playing: boolean;
  xlabel: string;
  ylabel: string;
  grid: boolean;
  bounds: AxisBounds;
  orient: "v" | "h";
  xstep?: number | null;
  ystep?: number | null;
  xSuffix?: string;
  ySuffix?: string;
  gridAxes?: "both" | "x" | "y";
  catTicks?: CategoryTickSpec[] | null;
  legendItems?: LegendItemInput[];
  legendPosition?: LegendPosition | boolean;
}

export function renderOrientedAxis2DScaffold(
  ctx: CanvasRenderingContext2D,
  rect: GridRect,
  cs: ResolvedCellStyle,
  opts: OrientedAxis2DScaffoldOptions,
): Axis2DLayout {
  const s = cs.font_scale * computeCardUiScale(rect.width, rect.height);
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const isV = opts.orient === "v";
  const hasTitle = opts.label.trim().length > 0;
  const hasHeader = hasTitle || opts.dynamic;
  const legItems = opts.legendItems ?? [];
  const normLeg = normalizeLegendPosition(opts.legendPosition ?? false);
  const hasLabels = legItems.some((i) => i.label.trim().length > 0);
  const effLeg: LegendPosition = hasLabels ? normLeg : "none";

  const padX = 20 * s;
  const legendRows =
    effLeg !== "none"
      ? packLegendRows(ctx, legItems, cs, rect.width - padX * 2, s)
      : [];
  const legendRowHeight = 18 * s;
  const legH = legendRows.length * legendRowHeight + (legendRows.length > 0 ? 6 * s : 0);
  const topLegY0 = (hasHeader ? 34 : 12) * s;
  const topPad =
    effLeg === "top" && legendRows.length > 0
      ? topLegY0 + legH
      : (hasHeader ? 36 : 14) * s;
  const axesBotH = (opts.xlabel ? 42 : 26) * s;
  const bottomPad =
    effLeg === "bottom" && legendRows.length > 0 ? axesBotH + legH : axesBotH;

  const epsX = (opts.bounds.xMax - opts.bounds.xMin) * 1e-6;
  const epsY = (opts.bounds.yMax - opts.bounds.yMin) * 1e-6;
  const xTicks = computeAxisTicks(
    opts.bounds.xMin,
    opts.bounds.xMax,
    5,
    opts.xstep,
  ).filter((t) => t >= opts.bounds.xMin - epsX && t <= opts.bounds.xMax + epsX);
  const yTicks = computeAxisTicks(
    opts.bounds.yMin,
    opts.bounds.yMax,
    5,
    opts.ystep,
  ).filter((t) => t >= opts.bounds.yMin - epsY && t <= opts.bounds.yMax + epsY);

  const tickFontPx = Math.max(10, Math.round(11 * s));
  const catFontPx = Math.max(10, Math.round(11.5 * s));
  const xSuf = opts.xSuffix ?? "";
  const ySuf = opts.ySuffix ?? "";
  const cats = opts.catTicks ?? null;
  const isHorizCat = !isV && cats !== null;

  ctx.save();
  let maxLeftW = 24 * s;
  if (isHorizCat && cats) {
    ctx.font = `600 ${catFontPx}px ${font}`;
    for (const c of cats) {
      maxLeftW = Math.max(maxLeftW, Math.min(118 * s, ctx.measureText(c.label).width));
    }
  } else {
    ctx.font = `500 ${tickFontPx}px ${font}`;
    for (const yt of yTicks) {
      maxLeftW = Math.max(maxLeftW, ctx.measureText(`${formatTickNumber(yt)}${ySuf}`).width);
    }
  }
  ctx.restore();

  const leftPad = maxLeftW + (opts.ylabel ? 36 : 18) * s;
  const area: PlotArea = {
    x: rect.x + leftPad,
    y: rect.y + topPad,
    width: Math.max(40, rect.width - leftPad - 18 * s),
    height: Math.max(40, rect.height - topPad - bottomPad),
  };

  const layout: Axis2DLayout = {
    area,
    bounds: opts.bounds,
    xTicks,
    yTicks,
    maxYTickWidth: maxLeftW,
    effFontScale: s,
    legendPosition: effLeg,
    legendRows,
    legendBaseY:
      effLeg === "bottom" ? area.y + area.height + axesBotH : rect.y + topLegY0,
    legendRowHeight,
  };

  renderAxis2DHeaderAndLegend(
    ctx,
    rect,
    cs,
    layout,
    opts.label,
    opts.dynamic,
    opts.playing,
  );

  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  const gAxes = opts.gridAxes ?? "both";
  ctx.save();
  if (opts.grid) {
    ctx.beginPath();
    ctx.strokeStyle = rgbaString(inkBase, 0.15);
    ctx.lineWidth = 1;
    if (gAxes === "both" || gAxes === "y") {
      for (const yt of yTicks) {
        const py = dataToCanvasY(yt, area, opts.bounds);
        ctx.moveTo(area.x, py);
        ctx.lineTo(area.x + area.width, py);
      }
    }
    if (gAxes === "both" || gAxes === "x") {
      for (const xt of xTicks) {
        const px = dataToCanvasX(xt, area, opts.bounds);
        ctx.moveTo(px, area.y);
        ctx.lineTo(px, area.y + area.height);
      }
    }
    ctx.stroke();
  }

  ctx.beginPath();
  ctx.strokeStyle = rgbaString(inkBase, 0.35);
  ctx.lineWidth = 1.15;
  ctx.moveTo(area.x, area.y);
  ctx.lineTo(area.x, area.y + area.height);
  ctx.lineTo(area.x + area.width, area.y + area.height);
  ctx.stroke();

  if (isHorizCat && cats) {
    ctx.font = `600 ${catFontPx}px ${font}`;
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (const c of cats) {
      ctx.fillStyle = c.color ?? rgbaString(txtBase, 0.92);
      const fit = truncateCanvasText(ctx, c.label, maxLeftW + 4 * s);
      ctx.fillText(fit, area.x - 8 * s, dataToCanvasY(c.pos, area, opts.bounds));
    }
  } else {
    ctx.font = `500 ${tickFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, 0.85);
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (const yt of yTicks) {
      ctx.fillText(
        `${formatTickNumber(yt)}${ySuf}`,
        area.x - 8 * s,
        dataToCanvasY(yt, area, opts.bounds),
      );
    }
  }

  if (isV && cats !== null) {
    ctx.font = `600 ${catFontPx}px ${font}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const slotPxW = area.width / Math.max(1, cats.length);
    for (const c of cats) {
      ctx.fillStyle = c.color ?? rgbaString(txtBase, 0.92);
      const fit = truncateCanvasText(ctx, c.label, Math.max(28 * s, slotPxW - 6 * s));
      ctx.fillText(fit, dataToCanvasX(c.pos, area, opts.bounds), area.y + area.height + 7 * s);
    }
  } else {
    ctx.font = `500 ${tickFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, 0.85);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (const xt of xTicks) {
      ctx.fillText(
        `${formatTickNumber(xt)}${xSuf}`,
        dataToCanvasX(xt, area, opts.bounds),
        area.y + area.height + 7 * s,
      );
    }
  }

  const axisLabelFontPx = Math.max(10, Math.round(11.5 * s));
  ctx.font = `600 ${axisLabelFontPx}px ${font}`;
  ctx.fillStyle = rgbaString(inkBase, 0.92);
  if (opts.xlabel) {
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillText(opts.xlabel, area.x + area.width * 0.5, area.y + area.height + 24 * s);
  }
  if (opts.ylabel) {
    const lyX = Math.max(rect.x + 12 * s, area.x - maxLeftW - 22 * s);
    const lyY = area.y + area.height * 0.5;
    ctx.save();
    ctx.translate(lyX, lyY);
    ctx.rotate(-Math.PI / 2);
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(opts.ylabel, 0, 0);
    ctx.restore();
  }
  ctx.restore();

  return layout;
}
