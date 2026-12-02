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
  computeAxisTicks,
  dataToCanvasX,
  dataToCanvasY,
  formatTickNumber,
  packLegendRows,
  pickSeriesColor,
  renderAxis2DHeaderAndLegend,
  renderAxis2DThresholdFills,
  renderAxis2DThresholdOverlays,
  resolveStickyHoverTarget,
  type Axis2DLayout,
  type AxisBounds,
  type LegendItemInput,
  type PlotArea,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
} from "./base";

function lightenHex(hex: string, u: number): string {
  const s = hex.trim().replace(/^#/, "");
  if (s.length < 6) return "#f8fafc";
  const r = parseInt(s.slice(0, 2), 16) || 56;
  const g = parseInt(s.slice(2, 4), 16) || 189;
  const b = parseInt(s.slice(4, 6), 16) || 248;
  const mix = (c: number) => Math.min(255, Math.round(c + (255 - c) * u));
  return `#${mix(r).toString(16).padStart(2, "0")}${mix(g).toString(16).padStart(2, "0")}${mix(b).toString(16).padStart(2, "0")}`;
}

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
  const s = cs.font_scale * cardUi;
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const isV = cell.orientation === "v";
  const bounds = computeEcdfBounds(cell);

  const epsX = (bounds.xMax - bounds.xMin) * 1e-6;
  const epsY = (bounds.yMax - bounds.yMin) * 1e-6;
  const xTicks = computeAxisTicks(bounds.xMin, bounds.xMax, 5, cell.xstep).filter(
    (t) => t >= bounds.xMin - epsX && t <= bounds.xMax + epsX,
  );
  const yTicks = computeAxisTicks(bounds.yMin, bounds.yMax, 5, cell.ystep).filter(
    (t) => t >= bounds.yMin - epsY && t <= bounds.yMax + epsY,
  );

  const pSuffix = cell.stat === "percent" ? "%" : "";
  const xSuf = isV ? cell.unit : pSuffix;
  const ySuf = isV ? pSuffix : cell.unit;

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
  const effLegPos = legendEntries.length > 0 ? cell.legend : "none";

  ctx.save();
  const tickFontPx = Math.max(10, Math.round(11 * s));
  const padX = 20 * s;
  const legRowH = 18 * s;
  const legendRows =
    effLegPos !== "none"
      ? packLegendRows(ctx, legendEntries, cs, Math.max(80, rect.width - padX * 2), s)
      : [];

  ctx.font = `500 ${tickFontPx}px ${font}`;
  let maxLeftW = 28 * s;
  for (const yt of yTicks) {
    maxLeftW = Math.max(maxLeftW, ctx.measureText(`${formatTickNumber(yt)}${ySuf}`).width);
  }
  ctx.restore();

  const hasHeader = cell.label.trim().length > 0 || cell.dynamic;
  const legH = legendRows.length * legRowH + (legendRows.length > 0 ? 6 * s : 0);
  const topLegY0 = rect.y + (hasHeader ? 34 : 12) * s;
  const topPad = (hasHeader ? 34 : 12) * s + (effLegPos === "top" ? legH : 4 * s);
  const axesBotH = (cell.xlabel ? 42 : 26) * s;
  const botPad = axesBotH + (effLegPos === "bottom" ? legH : 0);
  const leftPad = maxLeftW + (cell.ylabel ? 36 : 18) * s;

  const area: PlotArea = {
    x: rect.x + leftPad,
    y: rect.y + topPad,
    width: Math.max(40, rect.width - leftPad - 18 * s),
    height: Math.max(40, rect.height - topPad - botPad),
  };

  const layout: Axis2DLayout = {
    area,
    bounds,
    xTicks,
    yTicks,
    maxYTickWidth: maxLeftW,
    effFontScale: s,
    legendPosition: effLegPos,
    legendRows,
    legendBaseY: effLegPos === "top" ? topLegY0 : area.y + area.height + axesBotH,
    legendRowHeight: legRowH,
  };

  renderAxis2DHeaderAndLegend(
    ctx,
    rect,
    cs,
    layout,
    cell.label,
    cell.dynamic,
    playing,
  );

  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  ctx.save();
  if (cell.grid) {
    ctx.beginPath();
    ctx.strokeStyle = rgbaString(inkBase, 0.15);
    ctx.lineWidth = 1;
    for (const xt of xTicks) {
      const px = dataToCanvasX(xt, area, bounds);
      ctx.moveTo(px, area.y);
      ctx.lineTo(px, area.y + area.height);
    }
    for (const yt of yTicks) {
      const py = dataToCanvasY(yt, area, bounds);
      ctx.moveTo(area.x, py);
      ctx.lineTo(area.x + area.width, py);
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

  ctx.font = `500 ${tickFontPx}px ${font}`;
  ctx.fillStyle = rgbaString(inkBase, 0.85);
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (const xt of xTicks) {
    ctx.fillText(
      `${formatTickNumber(xt)}${xSuf}`,
      dataToCanvasX(xt, area, bounds),
      area.y + area.height + 7 * s,
    );
  }
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const yt of yTicks) {
    ctx.fillText(
      `${formatTickNumber(yt)}${ySuf}`,
      area.x - 8 * s,
      dataToCanvasY(yt, area, bounds),
    );
  }

  if (cell.xlabel) {
    ctx.font = `600 ${Math.round(12 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, 0.92);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillText(cell.xlabel, area.x + area.width * 0.5, area.y + area.height + 24 * s);
  }
  if (cell.ylabel) {
    ctx.save();
    ctx.translate(rect.x + 13 * s, area.y + area.height * 0.5);
    ctx.rotate(-Math.PI / 2);
    ctx.font = `600 ${Math.round(12 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, 0.92);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillText(cell.ylabel, 0, 0);
    ctx.restore();
  }
  ctx.restore();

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
    if (sr.x.length === 0) return;
    const col = sr.color ?? pickSeriesColor(null, sIdx, cs.accent);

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
  ctx.font = `700 11.5px ${cs.font}`;
  let maxW = ctx.measureText(title).width;
  ctx.font = `500 10.5px ${MONOSPACE_STACK}`;
  for (const [k, v] of rows) {
    maxW = Math.max(maxW, ctx.measureText(`${k}:  ${v}`).width);
  }

  const boxW = maxW + 24;
  const boxH = 26 + rows.length * 15;
  let tx = hit.px + 14;
  if (tx + boxW > area.x + area.width - 4) tx = hit.px - boxW - 14;
  tx = Math.max(area.x + 4, tx);
  const ty = Math.max(
    area.y + 4,
    Math.min(area.y + area.height - boxH - 4, hit.py - boxH * 0.5),
  );

  ctx.globalAlpha = alpha;
  ctx.beginPath();
  addRoundedRectSubpath(ctx, tx, ty, boxW, boxH, 8);
  ctx.fillStyle = "rgba(15, 23, 42, 0.94)";
  ctx.fill();
  ctx.lineWidth = 1.2;
  ctx.strokeStyle = rgbaString(hit.color, 0.88);
  ctx.stroke();

  ctx.fillStyle = "#f8fafc";
  ctx.font = `700 11.5px ${cs.font}`;
  ctx.textAlign = "left";
  ctx.textBaseline = "top";
  ctx.fillText(title, tx + 11, ty + 7);

  ctx.font = `500 10.5px ${MONOSPACE_STACK}`;
  rows.forEach(([k, v], rIdx) => {
    const ryLine = ty + 24 + rIdx * 15;
    ctx.fillStyle = "#94a3b8";
    ctx.textAlign = "left";
    ctx.fillText(k, tx + 11, ryLine);
    ctx.fillStyle = rIdx === 1 ? lightenHex(hit.color, 0.35) : "#f8fafc";
    ctx.textAlign = "right";
    ctx.fillText(v, tx + boxW - 11, ryLine);
  });
  ctx.restore();
}
