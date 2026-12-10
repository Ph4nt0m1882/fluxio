import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type EcdfCellSpec,
  type EcdfSeriesSpec,
  type IconSpec,
} from "../protocol";
import type { CellLayerCacheEntry } from "../renderer";
import {
  MONOSPACE_STACK,
  rgbaString,
  smoothstep,
  type ResolvedCellStyle,
} from "../themes";
import {
  clearStickyHoverTarget,
  dataToCanvasX,
  dataToCanvasY,
  getLegendItemVisibility,
  pickSeriesColor,
  renderAxis2DThresholdFills,
  renderAxis2DThresholdOverlays,
  renderKeyValueTooltip,
  renderOrientedAxis2DScaffold,
  resolveStickyHoverTarget,
  type AxisBounds,
  type LegendItemInput,
  type PlotArea,
} from "./axis2d";
import {
  computeCardUiScale,
  renderCardSurfaceAndFrame,
} from "./base";

export function computeEcdfBounds(cell: EcdfCellSpec): AxisBounds {
  const isV = cell.orientation === "v";
  let dLo = Infinity;
  let dHi = -Infinity;
  let pHiMax = cell.stat === "percent" ? 100 : 1;

  for (const sr of cell.series) {
    for (const xv of sr.x) {
      if (Number.isFinite(xv)) {
        if (xv < dLo) dLo = xv;
        if (xv > dHi) dHi = xv;
      }
    }
    if (cell.stat === "count" && sr.n > pHiMax) {
      pHiMax = sr.n;
    }
  }

  if (!Number.isFinite(dLo) || !Number.isFinite(dHi)) {
    dLo = 0;
    dHi = 1;
  } else if (dHi <= dLo) {
    dLo -= 1;
    dHi += 1;
  }

  const spanD = dHi - dLo;
  const autoD0 = dLo - spanD * 0.07;
  const autoD1 = dHi + spanD * 0.07;
  const autoP0 = -0.04 * pHiMax;
  const autoP1 = 1.05 * pHiMax;

  let xMin = isV ? autoD0 : autoP0;
  let xMax = isV ? autoD1 : autoP1;
  let yMin = isV ? autoP0 : autoD0;
  let yMax = isV ? autoP1 : autoD1;

  for (const th of cell.thresholds) {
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

  if (cell.xmin !== null) xMin = cell.xmin;
  else if (cell.xlim) xMin = cell.xlim[0];
  if (cell.xmax !== null) xMax = cell.xmax;
  else if (cell.xlim) xMax = cell.xlim[1];

  if (cell.ymin !== null) yMin = cell.ymin;
  else if (cell.ylim) yMin = cell.ylim[0];
  if (cell.ymax !== null) yMax = cell.ymax;
  else if (cell.ylim) yMax = cell.ylim[1];

  if (xMax <= xMin) xMax = xMin + 1;
  if (yMax <= yMin) yMax = yMin + 1;
  return { xMin, xMax, yMin, yMax };
}

function buildEcdfStepVertices(
  xs: number[],
  ys: number[],
  baseVal: number,
  dLeft: number,
  dRight: number,
  isV: boolean,
): Array<[number, number]> {
  if (xs.length === 0) return [];
  const pts: Array<[number, number]> = [[Math.min(dLeft, xs[0]!), baseVal]];
  let curV = baseVal;
  for (let i = 0; i < xs.length; i++) {
    const xv = xs[i]!;
    const yv = ys[i]!;
    pts.push([xv, curV]);
    pts.push([xv, yv]);
    curV = yv;
  }
  pts.push([Math.max(dRight, xs[xs.length - 1]!), curV]);
  return isV ? pts : pts.map(([d, v]) => [v, d]);
}

interface PlacedEcdfHit {
  id: string;
  series: EcdfSeriesSpec;
  kIdx: number;
  xVal: number;
  yVal: number;
  cnt: number;
  ciLo: number | null;
  ciHi: number | null;
  color: string;
  px: number;
  py: number;
  segEndPx: number;
  segEndPy: number;
}

export function renderEcdfChart(
  ctx: CanvasRenderingContext2D,
  cell: EcdfCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  _dpr = 1,
  _cacheEntry?: CellLayerCacheEntry,
  iconsLookup: Record<string, IconSpec> = {},
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const cardUi = computeCardUiScale(rect.width, rect.height);
  const isV = cell.orientation === "v";
  const bounds = computeEcdfBounds(cell);
  const pSuffix = cell.stat === "percent" ? "%" : "";

  const legendEntries: LegendItemInput[] = [];
  cell.series.forEach((sr, idx) => {
    if (sr.label.trim().length > 0) {
      legendEntries.push({
        label: sr.label,
        color: sr.color ?? pickSeriesColor(null, idx, cs.accent),
        linestyle: sr.linestyle,
      });
    }
  });
  for (const th of cell.thresholds) {
    if (th.in_legend && th.label.trim().length > 0 && th.linestyle !== "none") {
      legendEntries.push({
        label: th.label,
        color: th.color,
        linestyle: th.linestyle,
      });
    }
  }

  const layout = renderOrientedAxis2DScaffold(ctx, rect, cs, {
    label: cell.label,
    dynamic: cell.dynamic,
    playing,
    xlabel: cell.xlabel,
    ylabel: cell.ylabel,
    grid: cell.grid,
    bounds,
    orient: cell.orientation,
    xstep: cell.xstep,
    ystep: cell.ystep,
    xSuffix: isV ? cell.unit : pSuffix,
    ySuffix: isV ? pSuffix : cell.unit,
    gridAxes: "both",
    legendItems: legendEntries,
    legendPosition: cell.legend,
  });
  const { area, effFontScale: s } = layout;

  renderAxis2DThresholdFills(ctx, area, bounds, cell.thresholds);

  const icLookup = { ...iconsLookup, ...(cell.icons ?? {}) };
  const dLeft = isV ? bounds.xMin : bounds.yMin;
  const dRight = isV ? bounds.xMax : bounds.yMax;
  const scaleY = cell.stat === "percent" ? 100 : 1;
  const placedHits: PlacedEcdfHit[] = [];

  ctx.save();
  ctx.beginPath();
  ctx.rect(area.x, area.y, area.width, area.height);
  ctx.clip();

  cell.series.forEach((sr, sIdx) => {
    const vis = getLegendItemVisibility(cell.id, sr.label);
    if (vis <= 0.01) return;
    if (sr.x.length === 0) return;
    const col = sr.color ?? pickSeriesColor(null, sIdx, cs.accent);
    ctx.save();
    if (vis < 0.995) {
      ctx.beginPath();
      ctx.rect(area.x - 4, area.y - 6, (area.width + 8) * vis, area.height + 12);
      ctx.clip();
      ctx.globalAlpha *= 0.25 + 0.75 * vis;
    }

    // 1. Optional Simultaneous DKW Confidence Band
    if (sr.ci_lo && sr.ci_hi && sr.ci_lo.length === sr.x.length) {
      const up = buildEcdfStepVertices(
        sr.x,
        sr.ci_hi,
        sr.base_ci_hi ?? sr.base_val,
        dLeft,
        dRight,
        isV,
      );
      const lo = buildEcdfStepVertices(
        sr.x,
        sr.ci_lo,
        sr.base_ci_lo ?? sr.base_val,
        dLeft,
        dRight,
        isV,
      );
      ctx.beginPath();
      up.forEach(([pxD, pyD], i) => {
        const px = dataToCanvasX(pxD, area, bounds);
        const py = dataToCanvasY(pyD, area, bounds);
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      for (let i = lo.length - 1; i >= 0; i--) {
        const [pxD, pyD] = lo[i]!;
        ctx.lineTo(dataToCanvasX(pxD, area, bounds), dataToCanvasY(pyD, area, bounds));
      }
      ctx.closePath();
      ctx.fillStyle = rgbaString(col, 0.16 * cell.alpha);
      ctx.fill();
    }

    // 2. Optional Translucent Area Fill
    if (cell.fill && cell.fill_alpha > 0) {
      const pts = buildEcdfStepVertices(sr.x, sr.y, sr.base_val, dLeft, dRight, isV);
      ctx.beginPath();
      if (isV) {
        ctx.moveTo(dataToCanvasX(pts[0]![0], area, bounds), dataToCanvasY(0, area, bounds));
        for (const [dx, dy] of pts) {
          ctx.lineTo(dataToCanvasX(dx, area, bounds), dataToCanvasY(dy, area, bounds));
        }
        ctx.lineTo(dataToCanvasX(pts[pts.length - 1]![0], area, bounds), dataToCanvasY(0, area, bounds));
      } else {
        ctx.moveTo(dataToCanvasX(0, area, bounds), dataToCanvasY(pts[0]![1], area, bounds));
        for (const [dx, dy] of pts) {
          ctx.lineTo(dataToCanvasX(dx, area, bounds), dataToCanvasY(dy, area, bounds));
        }
        ctx.lineTo(dataToCanvasX(0, area, bounds), dataToCanvasY(pts[pts.length - 1]![1], area, bounds));
      }
      ctx.closePath();
      ctx.fillStyle = rgbaString(col, cell.fill_alpha * cell.alpha);
      ctx.fill();
    }

    // 3. Main ECDF Representation: "step" (staircase) vs "segments" (points + horizontal traits)
    ctx.save();
    if (sr.linestyle === "dashed") {
      ctx.setLineDash([cell.linewidth * 3.2, cell.linewidth * 2.2]);
    } else if (sr.linestyle === "dotted") {
      ctx.setLineDash([cell.linewidth * 0.9, cell.linewidth * 2.1]);
    }

    if (cell.mode === "step") {
      const pts = buildEcdfStepVertices(sr.x, sr.y, sr.base_val, dLeft, dRight, isV);
      ctx.beginPath();
      pts.forEach(([dx, dy], i) => {
        const px = dataToCanvasX(dx, area, bounds);
        const py = dataToCanvasY(dy, area, bounds);
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.strokeStyle = rgbaString(col, cell.alpha);
      ctx.lineWidth = cell.linewidth;
      ctx.lineJoin = "round";
      ctx.stroke();
    } else {
      const mCnt = sr.x.length;
      const dotR = Math.max(
        1.8,
        cell.marker_size * cardUi * (mCnt <= 45 ? 1 : Math.max(0.45, Math.sqrt(45 / mCnt))),
      );

      if (dLeft < sr.x[0]!) {
        ctx.beginPath();
        ctx.strokeStyle = rgbaString(col, cell.alpha * 0.52);
        ctx.lineWidth = Math.max(1, cell.linewidth * 0.85);
        if (isV) {
          ctx.moveTo(dataToCanvasX(dLeft, area, bounds), dataToCanvasY(sr.base_val, area, bounds));
          ctx.lineTo(dataToCanvasX(sr.x[0]!, area, bounds), dataToCanvasY(sr.base_val, area, bounds));
        } else {
          ctx.moveTo(dataToCanvasX(sr.base_val, area, bounds), dataToCanvasY(dLeft, area, bounds));
          ctx.lineTo(dataToCanvasX(sr.base_val, area, bounds), dataToCanvasY(sr.x[0]!, area, bounds));
        }
        ctx.stroke();
      }

      ctx.strokeStyle = rgbaString(col, cell.alpha);
      ctx.lineWidth = cell.linewidth;
      ctx.lineCap = "round";
      ctx.beginPath();
      for (let k = 0; k < mCnt; k++) {
        const xv = sr.x[k]!;
        const yv = sr.y[k]!;
        const dEnd = k + 1 < mCnt ? sr.x[k + 1]! : Math.max(dRight, xv);
        const sx0 = dataToCanvasX(isV ? xv : yv, area, bounds);
        const sy0 = dataToCanvasY(isV ? yv : xv, area, bounds);
        const sx1 = dataToCanvasX(isV ? dEnd : yv, area, bounds);
        const sy1 = dataToCanvasY(isV ? yv : dEnd, area, bounds);
        ctx.moveTo(sx0, sy0);
        ctx.lineTo(sx1, sy1);
      }
      ctx.stroke();

      ctx.setLineDash([]);
      if (cell.open_rings) {
        for (let k = 0; k < mCnt - 1; k++) {
          const yv = sr.y[k]!;
          const dEnd = sr.x[k + 1]!;
          const sx1 = dataToCanvasX(isV ? dEnd : yv, area, bounds);
          const sy1 = dataToCanvasY(isV ? yv : dEnd, area, bounds);
          ctx.beginPath();
          ctx.arc(sx1, sy1, dotR * 0.82, 0, Math.PI * 2);
          ctx.fillStyle = "#0f172a";
          ctx.fill();
          ctx.lineWidth = 1.3;
          ctx.strokeStyle = rgbaString(col, cell.alpha);
          ctx.stroke();
        }
      }

      for (let k = 0; k < mCnt; k++) {
        const xv = sr.x[k]!;
        const yv = sr.y[k]!;
        const cx = dataToCanvasX(isV ? xv : yv, area, bounds);
        const cy = dataToCanvasY(isV ? yv : xv, area, bounds);
        ctx.beginPath();
        ctx.arc(cx, cy, dotR, 0, Math.PI * 2);
        ctx.fillStyle = rgbaString(col, cell.alpha);
        ctx.fill();
        ctx.lineWidth = 1.2;
        ctx.strokeStyle = "rgba(15, 23, 42, 0.88)";
        ctx.stroke();
      }
    }
    ctx.restore();
    ctx.restore();

    // Record hover hit targets for each plateau [x_k, x_{k+1}]
    for (let k = 0; k < sr.x.length; k++) {
      const xv = sr.x[k]!;
      const yv = sr.y[k]!;
      const dEnd = k + 1 < sr.x.length ? sr.x[k + 1]! : Math.max(dRight, xv);
      placedHits.push({
        id: `${sIdx}__${k}`,
        series: sr,
        kIdx: k,
        xVal: xv,
        yVal: yv,
        cnt: sr.counts[k] ?? k + 1,
        ciLo: sr.ci_lo ? (sr.ci_lo[k] ?? null) : null,
        ciHi: sr.ci_hi ? (sr.ci_hi[k] ?? null) : null,
        color: col,
        px: dataToCanvasX(isV ? xv : yv, area, bounds),
        py: dataToCanvasY(isV ? yv : xv, area, bounds),
        segEndPx: dataToCanvasX(isV ? dEnd : yv, area, bounds),
        segEndPy: dataToCanvasY(isV ? yv : dEnd, area, bounds),
      });
    }
  });

  // 4. Top-pass fx.Icon Badges at Empirical Median (p50) so later ribbons never occlude icons
  cell.series.forEach((sr, sIdx) => {
    const vis = getLegendItemVisibility(cell.id, sr.label);
    if (vis <= 0.35) return;
    if (sr.x.length === 0 || !sr.icon_id || !icLookup[sr.icon_id]) return;
    const col = sr.color ?? pickSeriesColor(null, sIdx, cs.accent);
    const medP = cell.stat === "count" ? 0.5 * sr.n : 0.5 * scaleY;
    const ix = dataToCanvasX(isV ? sr.med_x : medP, area, bounds);
    const iy = dataToCanvasY(isV ? medP : sr.med_x, area, bounds);
    drawIconCanvas(ctx, icLookup[sr.icon_id]!, ix, iy, 8.2 * s, col);
  });

  ctx.restore();

  renderAxis2DThresholdOverlays(ctx, area, bounds, cell.thresholds, cs);

  if (!pointerWorld || rawHover <= 0.01 || placedHits.length === 0) {
    if (!pointerWorld) clearStickyHoverTarget(cell.id);
    return;
  }

  const snapped = resolveStickyHoverTarget<string, PlacedEcdfHit>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      if (
        wx < area.x - 8 ||
        wx > area.x + area.width + 8 ||
        wy < area.y - 8 ||
        wy > area.y + area.height + 8
      ) {
        return null;
      }
      let best: PlacedEcdfHit | null = null;
      let bestDist = Infinity;
      for (const h of placedHits) {
        let d: number;
        if (isV) {
          const clampedX = Math.max(Math.min(h.px, h.segEndPx), Math.min(Math.max(h.px, h.segEndPx), wx));
          d = Math.hypot(wx - clampedX, wy - h.py);
        } else {
          const clampedY = Math.max(Math.min(h.py, h.segEndPy), Math.min(Math.max(h.py, h.segEndPy), wy));
          d = Math.hypot(wx - h.px, wy - clampedY);
        }
        if (d <= 28 && d < bestDist) {
          bestDist = d;
          best = h;
        }
      }
      return best ? { id: best.id, target: best } : null;
    },
    (id) => placedHits.find((h) => h.id === id) ?? null,
  );

  if (!snapped) return;
  drawEcdfTooltip(ctx, area, cell, snapped, cs, smoothstep(rawHover));
}

function drawEcdfTooltip(
  ctx: CanvasRenderingContext2D,
  area: PlotArea,
  cell: EcdfCellSpec,
  hit: PlacedEcdfHit,
  cs: ResolvedCellStyle,
  alpha: number,
): void {
  const fmtX = (v: number) => `${formatNumberValue(v, cell.precision, "")}${cell.unit}`;
  const pSuf = cell.stat === "percent" ? "%" : "";
  const fmtP = (v: number) => `${formatNumberValue(v, cell.stat === "count" ? 0 : 3, "")}${pSuf}`;

  ctx.save();
  ctx.beginPath();
  ctx.strokeStyle = rgbaString("#ffffff", 0.9 * alpha);
  ctx.lineWidth = Math.max(3, cell.linewidth + 1.4);
  ctx.lineCap = "round";
  ctx.moveTo(hit.px, hit.py);
  ctx.lineTo(hit.segEndPx, hit.segEndPy);
  ctx.stroke();

  ctx.beginPath();
  ctx.arc(hit.px, hit.py, 4.6, 0, Math.PI * 2);
  ctx.fillStyle = "#ffffff";
  ctx.fill();
  ctx.lineWidth = 1.6;
  ctx.strokeStyle = hit.color;
  ctx.stroke();

  const rows: Array<[string, string]> = [
    ["Value (x)", fmtX(hit.xVal)],
    [cell.complementary ? "1 − F(x)" : "F(x)", fmtP(hit.yVal)],
    ["Samples ≤ x", `${hit.cnt} / ${hit.series.n}`],
  ];
  if (hit.ciLo !== null && hit.ciHi !== null) {
    rows.push(["DKW Band", `[${fmtP(hit.ciLo)}, ${fmtP(hit.ciHi)}]`]);
  }

  const title = hit.series.label || "ECDF";
  ctx.restore();
  renderKeyValueTooltip(ctx, area, {
    anchorX: hit.px,
    anchorY: hit.py,
    offsetX: 14,
    accentColor: hit.color,
    title,
    rows,
    highlightRowIndex: 1,
    font: cs.font,
    alpha,
  });
}
