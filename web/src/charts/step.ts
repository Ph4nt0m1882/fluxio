import { drawIconCanvas, getIconGeneration } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type IconSpec,
  type ScatterMarkerShape,
  type StepCellSpec,
  type StepMode,
  type StepWhere,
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
  computeAxis2DBounds,
  computeAxis2DLayout,
  dataToCanvasX,
  dataToCanvasY,
  formatTickNumber,
  getLegendItemVisibility,
  isLegendItemHidden,
  pickSeriesColor,
  renderAxis2DHeaderAndLegend,
  renderAxis2DScaffold,
  renderAxis2DThresholdFills,
  renderAxis2DThresholdOverlays,
  resolveStickyHoverTarget,
  type Axis2DLayout,
  type AxisBounds,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
} from "./base";
import { traceMarkerShapePath } from "./scatter";

export interface StepPlateau {
  c0: number;
  c1: number;
  val: number;
  index: number;
  closedStart: boolean;
  closedEnd: boolean;
}

export interface StepRiser {
  c: number;
  v0: number;
  v1: number;
}

export interface StepKnot {
  c: number;
  val: number;
  closed: boolean;
}

export interface StepGeometry {
  plateaus: StepPlateau[];
  risers: StepRiser[];
  polyline: Array<{ c: number; val: number }>;
  knots: StepKnot[];
}

export function buildStepGeometry(
  mode: StepMode,
  where: StepWhere,
  cs: number[],
  vals: number[],
  baseline: number | null,
): StepGeometry {
  if (mode === "stairs") {
    const n = vals.length;
    if (n === 0 || cs.length < n + 1) {
      return { plateaus: [], risers: [], polyline: [], knots: [] };
    }
    const plateaus: StepPlateau[] = [];
    const risers: StepRiser[] = [];
    const polyline: Array<{ c: number; val: number }> = [];
    const knots: StepKnot[] = [];

    if (baseline !== null && Number.isFinite(baseline)) {
      risers.push({ c: cs[0]!, v0: baseline, v1: vals[0]! });
      polyline.push({ c: cs[0]!, val: baseline });
    }
    for (let i = 0; i < n; i++) {
      const e0 = cs[i]!;
      const e1 = cs[i + 1]!;
      const yv = vals[i]!;
      plateaus.push({
        c0: e0,
        c1: e1,
        val: yv,
        index: i,
        closedStart: true,
        closedEnd: false,
      });
      polyline.push({ c: e0, val: yv });
      polyline.push({ c: e1, val: yv });
      knots.push({ c: 0.5 * (e0 + e1), val: yv, closed: true });
      if (i < n - 1) {
        risers.push({ c: e1, v0: yv, v1: vals[i + 1]! });
      }
    }
    if (baseline !== null && Number.isFinite(baseline)) {
      risers.push({ c: cs[n]!, v0: vals[n - 1]!, v1: baseline });
      polyline.push({ c: cs[n]!, val: baseline });
    }
    return { plateaus, risers, polyline, knots };
  }

  const n = Math.min(cs.length, vals.length);
  if (n === 0) {
    return { plateaus: [], risers: [], polyline: [], knots: [] };
  }
  if (n === 1) {
    const c0 = cs[0]!;
    const v0 = vals[0]!;
    return {
      plateaus: [{ c0, c1: c0, val: v0, index: 0, closedStart: true, closedEnd: true }],
      risers: [],
      polyline: [{ c: c0, val: v0 }],
      knots: [{ c: c0, val: v0, closed: true }],
    };
  }

  const plateaus: StepPlateau[] = [];
  const risers: StepRiser[] = [];
  const polyline: Array<{ c: number; val: number }> = [];
  const knots: StepKnot[] = [];
  for (let i = 0; i < n; i++) {
    knots.push({ c: cs[i]!, val: vals[i]!, closed: true });
  }

  if (where === "pre") {
    polyline.push({ c: cs[0]!, val: vals[0]! });
    for (let i = 0; i < n - 1; i++) {
      const x0 = cs[i]!;
      const x1 = cs[i + 1]!;
      const y0 = vals[i]!;
      const y1 = vals[i + 1]!;
      const jumped = Math.abs(y1 - y0) > 1e-12;
      if (jumped) {
        risers.push({ c: x0, v0: y0, v1: y1 });
      }
      plateaus.push({
        c0: x0,
        c1: x1,
        val: y1,
        index: i + 1,
        closedStart: !jumped,
        closedEnd: true,
      });
      polyline.push({ c: x0, val: y1 });
      polyline.push({ c: x1, val: y1 });
    }
  } else if (where === "mid") {
    const mids: number[] = [];
    for (let i = 0; i < n - 1; i++) {
      mids.push(0.5 * (cs[i]! + cs[i + 1]!));
    }
    for (let i = 0; i < n; i++) {
      const c0 = i === 0 ? cs[0]! : mids[i - 1]!;
      const c1 = i === n - 1 ? cs[n - 1]! : mids[i]!;
      const yv = vals[i]!;
      plateaus.push({
        c0,
        c1,
        val: yv,
        index: i,
        closedStart: true,
        closedEnd: true,
      });
      polyline.push({ c: c0, val: yv });
      polyline.push({ c: c1, val: yv });
      if (i < n - 1 && Math.abs(vals[i + 1]! - yv) > 1e-12) {
        risers.push({ c: mids[i]!, v0: yv, v1: vals[i + 1]! });
      }
    }
  } else {
    // "post"
    for (let i = 0; i < n - 1; i++) {
      const x0 = cs[i]!;
      const x1 = cs[i + 1]!;
      const y0 = vals[i]!;
      const y1 = vals[i + 1]!;
      const jumped = Math.abs(y1 - y0) > 1e-12;
      plateaus.push({
        c0: x0,
        c1: x1,
        val: y0,
        index: i,
        closedStart: true,
        closedEnd: !jumped,
      });
      if (jumped) {
        risers.push({ c: x1, v0: y0, v1: y1 });
      }
      polyline.push({ c: x0, val: y0 });
      polyline.push({ c: x1, val: y0 });
    }
    polyline.push({ c: cs[n - 1]!, val: vals[n - 1]! });
  }

  return { plateaus, risers, polyline, knots };
}

export function computeStepBounds(cell: StepCellSpec): AxisBounds {
  const orient = cell.orientation;
  const equivSeries: Array<{ x: number[]; y: number[] }> = [];

  for (const sr of cell.series) {
    const csList = sr.x.filter(Number.isFinite);
    const vsList = sr.y.filter(Number.isFinite);
    if (sr.baseline !== null && Number.isFinite(sr.baseline)) {
      vsList.push(sr.baseline);
    } else if (sr.fill) {
      vsList.push(0);
    }
    const nm = Math.max(csList.length, vsList.length);
    if (nm > 0 && csList.length > 0 && vsList.length > 0) {
      const padC = [...csList];
      while (padC.length < nm) padC.push(csList[csList.length - 1]!);
      const padV = [...vsList];
      while (padV.length < nm) padV.push(vsList[vsList.length - 1]!);
      if (orient === "h") {
        equivSeries.push({ x: padV, y: padC });
      } else {
        equivSeries.push({ x: padC, y: padV });
      }
    }
  }

  const b = computeAxis2DBounds(
    equivSeries,
    cell.xlim,
    cell.ylim,
    cell.xmin,
    cell.xmax,
    cell.ymin,
    cell.ymax,
    cell.thresholds,
  );
  if (orient === "h") {
    const xSpan = Math.max(1e-9, b.xMax - b.xMin);
    const pad = xSpan * 0.08;
    const xMin =
      cell.xlim === null && cell.xmin === null && b.xMin < 0 ? b.xMin - pad : b.xMin;
    const xMax =
      cell.xlim === null && cell.xmax === null && b.xMax > 0 ? b.xMax + pad : b.xMax;
    return { ...b, xMin, xMax };
  }
  return b;
}

function asMarkerShape(m: string): ScatterMarkerShape {
  if (
    m === "square" ||
    m === "diamond" ||
    m === "triangle" ||
    m === "plus" ||
    m === "cross"
  ) {
    return m;
  }
  return "circle";
}

function setDashStyle(
  ctx: CanvasRenderingContext2D,
  style: string,
  scale: number,
): void {
  if (style === "dashed") {
    ctx.setLineDash([7 * scale, 5 * scale]);
  } else if (style === "dotted") {
    ctx.setLineDash([2.2 * scale, 4 * scale]);
  } else {
    ctx.setLineDash([]);
  }
}

function drawStepMarker(
  ctx: CanvasRenderingContext2D,
  px: number,
  py: number,
  mk: string,
  msize: number,
  closed: boolean,
  color: string,
  centerBg: string,
  icLookup: Record<string, IconSpec>,
  strokeScale: number,
  dpr: number,
): void {
  if (mk.startsWith("icon_") && closed) {
    const ic = icLookup[mk];
    if (ic) {
      drawIconCanvas(ctx, ic, px, py, msize * 1.15 * strokeScale, color, 1, false, dpr);
      return;
    }
  }

  const r = msize * 0.52 * strokeScale;
  if (!closed) {
    ctx.beginPath();
    ctx.arc(px, py, r, 0, Math.PI * 2);
    ctx.fillStyle = centerBg;
    ctx.fill();
    ctx.lineWidth = 1.8 * strokeScale;
    ctx.strokeStyle = color;
    ctx.stroke();
    return;
  }

  if (mk === "circle" || mk === "dot") {
    ctx.beginPath();
    ctx.arc(px, py, r, 0, Math.PI * 2);
    ctx.fillStyle = color;
    ctx.fill();
    return;
  }

  ctx.beginPath();
  traceMarkerShapePath(ctx, px, py, r * 1.15, asMarkerShape(mk));
  ctx.fillStyle = color;
  ctx.fill();
}

interface PlacedPlateauTarget {
  id: string;
  seriesIndex: number;
  plateauIndex: number;
  seriesLabel: string;
  spanLabel: string;
  value: number;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  cx: number;
  cy: number;
  color: string;
}

function collectPlateauTargets(
  cell: StepCellSpec,
  layout: Axis2DLayout,
  cs: ResolvedCellStyle,
): PlacedPlateauTarget[] {
  const { area, bounds } = layout;
  const orient = cell.orientation;
  const targets: PlacedPlateauTarget[] = [];

  const toCanvas = (c: number, v: number): { x: number; y: number } =>
    orient === "h"
      ? { x: dataToCanvasX(v, area, bounds), y: dataToCanvasY(c, area, bounds) }
      : { x: dataToCanvasX(c, area, bounds), y: dataToCanvasY(v, area, bounds) };

  cell.series.forEach((sr, sIdx) => {
    if (isLegendItemHidden(cell.id, sr.label)) return;
    const color =
      cs.variant === "reverse" && sIdx === 0 && !sr.color
        ? cs.reverse_ink
        : pickSeriesColor(sr.color, sIdx, cs.accent);
    const geom = buildStepGeometry(sr.mode, sr.where, sr.x, sr.y, sr.baseline);
    for (const pl of geom.plateaus) {
      const p0 = toCanvas(pl.c0, pl.val);
      const p1 = toCanvas(pl.c1, pl.val);
      const spanLabel =
        sr.mode === "stairs" || Math.abs(pl.c1 - pl.c0) > 1e-12
          ? `[${formatTickNumber(pl.c0)}, ${formatTickNumber(pl.c1)}]`
          : formatTickNumber(pl.c0);
      targets.push({
        id: `${sIdx}:${pl.index}`,
        seriesIndex: sIdx,
        plateauIndex: pl.index,
        seriesLabel: sr.label,
        spanLabel,
        value: pl.val,
        x0: p0.x,
        y0: p0.y,
        x1: p1.x,
        y1: p1.y,
        cx: 0.5 * (p0.x + p1.x),
        cy: 0.5 * (p0.y + p1.y),
        color,
      });
    }
  });
  return targets;
}

function pointToSegmentDist(
  px: number,
  py: number,
  x0: number,
  y0: number,
  x1: number,
  y1: number,
): number {
  const dx = x1 - x0;
  const dy = y1 - y0;
  const lenSq = dx * dx + dy * dy;
  if (lenSq < 1e-9) return Math.hypot(px - x0, py - y0);
  const t = Math.max(0, Math.min(1, ((px - x0) * dx + (py - y0) * dy) / lenSq));
  return Math.hypot(px - (x0 + t * dx), py - (y0 + t * dy));
}

function renderStepHoverTooltip(
  ctx: CanvasRenderingContext2D,
  cell: StepCellSpec,
  layout: Axis2DLayout,
  pointerWorld: { x: number; y: number },
  cs: ResolvedCellStyle,
  hoverProgress: number,
): void {
  const { area } = layout;
  const targets = collectPlateauTargets(cell, layout, cs);
  if (targets.length === 0) return;

  const hitAt = (wx: number, wy: number) => {
    if (
      wx < area.x - 14 ||
      wx > area.x + area.width + 14 ||
      wy < area.y - 14 ||
      wy > area.y + area.height + 14
    ) {
      return null;
    }
    let best: PlacedPlateauTarget | null = null;
    let bestDist = 42;
    for (const t of targets) {
      const d = pointToSegmentDist(wx, wy, t.x0, t.y0, t.x1, t.y1);
      if (d < bestDist) {
        bestDist = d;
        best = t;
      }
    }
    return best ? { id: best.id, target: best } : null;
  };

  const byId = (id: string) => targets.find((t) => t.id === id) ?? null;
  const active = resolveStickyHoverTarget(cell.id, pointerWorld, hitAt, byId);
  if (!active) return;

  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  ctx.save();
  ctx.globalAlpha = hoverProgress;

  // Highlight active plateau span + midpoint beacon
  ctx.beginPath();
  ctx.moveTo(active.x0, active.y0);
  ctx.lineTo(active.x1, active.y1);
  ctx.strokeStyle = active.color;
  ctx.lineWidth = 5.2;
  ctx.lineCap = "round";
  ctx.stroke();

  ctx.beginPath();
  ctx.arc(active.cx, active.cy, 5.5, 0, Math.PI * 2);
  ctx.fillStyle = "#f8fafc";
  ctx.fill();
  ctx.lineWidth = 2.2;
  ctx.strokeStyle = active.color;
  ctx.stroke();

  const valStr = `${formatNumberValue(active.value, cell.precision)}${cell.unit}`;
  const pref = active.seriesLabel ? `${active.seriesLabel}: ` : "";
  const line = `${pref}${valStr}`;

  ctx.font = `600 11.5px ${font}`;
  const boxW =
    Math.max(
      ctx.measureText(active.spanLabel).width,
      ctx.measureText(`● ${line}`).width,
    ) + 24;
  const boxH = 46;
  let bx = active.cx + 14;
  let by = active.cy - boxH - 10;
  if (bx + boxW > area.x + area.width) bx = active.cx - boxW - 14;
  if (bx < area.x + 4) bx = area.x + 4;
  if (by < area.y + 4) by = Math.min(area.y + area.height - boxH - 4, active.cy + 12);

  ctx.beginPath();
  addRoundedRectSubpath(ctx, bx, by, boxW, boxH, 8);
  ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = rgbaString(active.color, 0.78);
  ctx.stroke();

  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.font = `700 11.5px ${font}`;
  ctx.fillStyle = "#f8fafc";
  ctx.fillText(active.spanLabel, bx + 10, by + 14);

  ctx.font = `600 11.5px ${font}`;
  ctx.fillStyle = active.color;
  ctx.fillText("●", bx + 10, by + 32);
  ctx.fillStyle = "#e2e8f0";
  ctx.fillText(line, bx + 10 + ctx.measureText("● ").width, by + 32);
  ctx.restore();
}

function drawStepsIntoArea(
  ctx: CanvasRenderingContext2D,
  cell: StepCellSpec,
  cs: ResolvedCellStyle,
  layout: Axis2DLayout,
  icLookup: Record<string, IconSpec>,
  strokeScale: number,
  dpr: number,
): void {
  const { area, bounds } = layout;
  const orient = cell.orientation;
  const centerBg = cs.variant === "reverse" ? cs.accent : "#0f172a";

  const toCanvas = (c: number, v: number): { x: number; y: number } =>
    orient === "h"
      ? { x: dataToCanvasX(v, area, bounds), y: dataToCanvasY(c, area, bounds) }
      : { x: dataToCanvasX(c, area, bounds), y: dataToCanvasY(v, area, bounds) };

  ctx.save();
  ctx.beginPath();
  ctx.rect(
    Math.floor(area.x),
    Math.floor(area.y),
    Math.ceil(area.width),
    Math.ceil(area.height),
  );
  ctx.clip();

  cell.series.forEach((sr, idx) => {
    const vis = getLegendItemVisibility(cell.id, sr.label);
    if (vis <= 0.01) return;
    const geom = buildStepGeometry(sr.mode, sr.where, sr.x, sr.y, sr.baseline);
    if (geom.plateaus.length === 0 && geom.polyline.length === 0) return;

    ctx.save();
    if (vis < 0.995) {
      ctx.beginPath();
      ctx.rect(area.x - 4, area.y - 6, (area.width + 8) * vis, area.height + 12);
      ctx.clip();
      ctx.globalAlpha *= 0.25 + 0.75 * vis;
    }

    const baseColor =
      cs.variant === "reverse" && idx === 0 && !sr.color
        ? cs.reverse_ink
        : pickSeriesColor(sr.color, idx, cs.accent);

    // 1. Optional shaded polygon fill to baseline ?? 0
    if (sr.fill && sr.fill_alpha > 0 && geom.plateaus.length > 0) {
      const baseV = sr.baseline ?? 0;
      const firstPl = geom.plateaus[0]!;
      const lastPl = geom.plateaus[geom.plateaus.length - 1]!;
      const startBase = toCanvas(firstPl.c0, baseV);
      const endBase = toCanvas(lastPl.c1, baseV);

      ctx.beginPath();
      ctx.moveTo(startBase.x, startBase.y);
      let minPx = startBase.x;
      let maxPx = startBase.x;
      let minPy = startBase.y;
      let maxPy = startBase.y;
      for (const pl of geom.plateaus) {
        const p0 = toCanvas(pl.c0, pl.val);
        const p1 = toCanvas(pl.c1, pl.val);
        ctx.lineTo(p0.x, p0.y);
        ctx.lineTo(p1.x, p1.y);
        if (p0.x < minPx) minPx = p0.x;
        if (p0.x > maxPx) maxPx = p0.x;
        if (p0.y < minPy) minPy = p0.y;
        if (p0.y > maxPy) maxPy = p0.y;
      }
      ctx.lineTo(endBase.x, endBase.y);
      ctx.closePath();

      const effAlpha = sr.fill_alpha * sr.alpha;
      if (orient === "h") {
        const tipX = Math.abs(maxPx - startBase.x) >= Math.abs(minPx - startBase.x) ? maxPx : minPx;
        const grad = ctx.createLinearGradient(tipX, 0, startBase.x, 0);
        grad.addColorStop(0, rgbaString(baseColor, effAlpha * 1.15));
        grad.addColorStop(1, rgbaString(baseColor, effAlpha * 0.25));
        ctx.fillStyle = grad;
      } else {
        const tipY = Math.abs(minPy - startBase.y) >= Math.abs(maxPy - startBase.y) ? minPy : maxPy;
        const grad = ctx.createLinearGradient(0, tipY, 0, startBase.y);
        grad.addColorStop(0, rgbaString(baseColor, effAlpha * 1.15));
        grad.addColorStop(1, rgbaString(baseColor, effAlpha * 0.25));
        ctx.fillStyle = grad;
      }
      ctx.fill();
    }

    // 2. Stroke plateaus & risers
    const effRiser = sr.riser_style ?? sr.linestyle;
    const lw = Math.max(1, sr.linewidth * strokeScale);
    ctx.lineJoin = "round";
    ctx.lineCap = "round";

    if (effRiser === sr.linestyle && geom.polyline.length >= 2) {
      ctx.beginPath();
      setDashStyle(ctx, sr.linestyle, strokeScale);
      const pFirst = toCanvas(geom.polyline[0]!.c, geom.polyline[0]!.val);
      ctx.moveTo(pFirst.x, pFirst.y);
      for (let i = 1; i < geom.polyline.length; i++) {
        const pt = toCanvas(geom.polyline[i]!.c, geom.polyline[i]!.val);
        ctx.lineTo(pt.x, pt.y);
      }
      ctx.strokeStyle = rgbaString(baseColor, sr.alpha);
      ctx.lineWidth = lw;
      ctx.stroke();
      ctx.setLineDash([]);
    } else {
      ctx.beginPath();
      setDashStyle(ctx, sr.linestyle, strokeScale);
      for (const pl of geom.plateaus) {
        const p0 = toCanvas(pl.c0, pl.val);
        const p1 = toCanvas(pl.c1, pl.val);
        ctx.moveTo(p0.x, p0.y);
        ctx.lineTo(p1.x, p1.y);
      }
      ctx.strokeStyle = rgbaString(baseColor, sr.alpha);
      ctx.lineWidth = lw;
      ctx.stroke();
      ctx.setLineDash([]);

      if (effRiser !== "none" && geom.risers.length > 0) {
        ctx.beginPath();
        setDashStyle(ctx, effRiser, strokeScale);
        for (const r of geom.risers) {
          const p0 = toCanvas(r.c, r.v0);
          const p1 = toCanvas(r.c, r.v1);
          ctx.moveTo(p0.x, p0.y);
          ctx.lineTo(p1.x, p1.y);
        }
        ctx.strokeStyle = rgbaString(baseColor, sr.alpha * 0.78);
        ctx.lineWidth = Math.max(1, lw * 0.84);
        ctx.stroke();
        ctx.setLineDash([]);
      }
    }

    // 3. Optional markers (including closed/open discontinuity rings when riser_style === "none")
    if (sr.marker) {
      const mk = sr.marker;
      if (
        effRiser === "none" &&
        sr.mode === "step" &&
        (sr.where === "post" || sr.where === "pre") &&
        geom.plateaus.length > 0
      ) {
        for (const pl of geom.plateaus) {
          const pS = toCanvas(pl.c0, pl.val);
          const pE = toCanvas(pl.c1, pl.val);
          drawStepMarker(ctx, pS.x, pS.y, mk, sr.marker_size, pl.closedStart, baseColor, centerBg, icLookup, strokeScale, dpr);
          drawStepMarker(ctx, pE.x, pE.y, mk, sr.marker_size, pl.closedEnd, baseColor, centerBg, icLookup, strokeScale, dpr);
        }
        const extra = sr.where === "pre" ? geom.knots[0]! : geom.knots[geom.knots.length - 1]!;
        const pK = toCanvas(extra.c, extra.val);
        drawStepMarker(ctx, pK.x, pK.y, mk, sr.marker_size, true, baseColor, centerBg, icLookup, strokeScale, dpr);
      } else {
        for (const k of geom.knots) {
          const pK = toCanvas(k.c, k.val);
          drawStepMarker(ctx, pK.x, pK.y, mk, sr.marker_size, k.closed, baseColor, centerBg, icLookup, strokeScale, dpr);
        }
      }
    }
    ctx.restore();
  });

  ctx.restore();
}

export function renderStepChart(
  ctx: CanvasRenderingContext2D,
  cell: StepCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHoverProgress: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  dpr = 1,
  cacheEntry?: CellLayerCacheEntry,
  iconsMap?: Record<string, IconSpec>,
): void {
  const eased = smoothstep(rawHoverProgress);
  const strokeScale = Math.sqrt(computeCardUiScale(rect.width, rect.height));
  const icLookup: Record<string, IconSpec> = {
    ...(cell.icons ?? {}),
    ...(iconsMap ?? {}),
  };

  let bounds = computeStepBounds(cell);
  const legendItems = [
    ...cell.series.map((s) => ({
      label: s.label,
      color: s.color,
      linestyle: s.linestyle,
    })),
    ...cell.thresholds
      .filter((th) => th.in_legend && th.label.trim().length > 0)
      .map((th) => ({
        label: th.label,
        color: th.color,
        linestyle:
          th.linestyle === "dotted" || th.linestyle === "solid"
            ? th.linestyle
            : ("dashed" as const),
      })),
  ];

  if (
    cell.dynamic &&
    cacheEntry?.plotMeta &&
    cell.ylim === null &&
    cell.ymin === null &&
    cell.ymax === null
  ) {
    const prevMin = cacheEntry.plotMeta.envYMin;
    const prevMax = cacheEntry.plotMeta.envYMax;
    if (prevMin !== undefined && prevMax !== undefined) {
      const curSpan = bounds.yMax - bounds.yMin;
      const prevSpan = prevMax - prevMin;
      if (
        bounds.yMin >= prevMin &&
        bounds.yMax <= prevMax &&
        curSpan >= prevSpan * 0.55
      ) {
        bounds = { ...bounds, yMin: prevMin, yMax: prevMax };
      }
    }
  }

  if (cacheEntry) {
    const pad = 2;
    const pw = Math.max(4, Math.ceil((rect.width + pad * 2) * dpr));
    const ph = Math.max(4, Math.ceil((rect.height + pad * 2) * dpr));
    const hStep = Math.round(rawHoverProgress * 40);
    const bKey = `${bounds.xMin.toPrecision(6)},${bounds.xMax.toPrecision(6)},${bounds.yMin.toPrecision(6)},${bounds.yMax.toPrecision(6)}`;
    const icGen = getIconGeneration();

    if (!cell.dynamic) {
      const sig = cell.series
        .map((s) => `${s.mode}:${s.where}:${s.y.length}:${s.y[0] ?? 0}:${s.y[s.y.length - 1] ?? 0}`)
        .join("|");
      const key = `stepStatic|${pw}x${ph}|${dpr}|${hStep}|${bKey}|${cell.orientation}|${icGen}|${sig}`;
      if (cacheEntry.key !== key || !cacheEntry.plotMeta) {
        cacheEntry.canvas.width = pw;
        cacheEntry.canvas.height = ph;
        const cctx = cacheEntry.canvas.getContext("2d");
        if (cctx) {
          cctx.setTransform(dpr, 0, 0, dpr, 0, 0);
          const localRect: GridRect = {
            id: rect.id,
            x: pad,
            y: pad,
            width: rect.width,
            height: rect.height,
          };
          renderCardSurfaceAndFrame(cctx, localRect, cs, rawHoverProgress);
          const localLayout = computeAxis2DLayout(cctx, localRect, cs, bounds, {
            title: cell.label,
            dynamic: false,
            xlabel: cell.xlabel,
            ylabel: cell.ylabel,
            legend: cell.legend,
            xstep: cell.xstep,
            ystep: cell.ystep,
            xmin: cell.xmin,
            ymin: cell.ymin,
            legendItems,
          });
          renderAxis2DHeaderAndLegend(cctx, localRect, cs, localLayout, cell.label, false, playing);
          renderAxis2DScaffold(cctx, localLayout, cs, cell.xlabel, cell.ylabel, cell.grid);
          renderAxis2DThresholdFills(cctx, localLayout.area, bounds, cell.thresholds);
          drawStepsIntoArea(cctx, cell, cs, localLayout, icLookup, strokeScale, dpr);
          renderAxis2DThresholdOverlays(cctx, localLayout.area, bounds, cell.thresholds, cs, strokeScale);

          cacheEntry.plotMeta = {
            layout: {
              ...localLayout,
              area: {
                x: rect.x + (localLayout.area.x - pad),
                y: rect.y + (localLayout.area.y - pad),
                width: localLayout.area.width,
                height: localLayout.area.height,
              },
              bounds,
            },
          };
          cacheEntry.key = key;
        }
      }
      ctx.drawImage(cacheEntry.canvas, rect.x - pad, rect.y - pad, pw / dpr, ph / dpr);
      if (eased > 0.01 && pointerWorld && cacheEntry.plotMeta) {
        renderStepHoverTooltip(ctx, cell, cacheEntry.plotMeta.layout, pointerWorld, cs, eased);
      } else {
        clearStickyHoverTarget(cell.id);
      }
      return;
    }

    const key = `stepDyn|${pw}x${ph}|${dpr}|${hStep}|${playing}|${bKey}|${cell.orientation}|${cell.series.length}|${cell.thresholds.length}`;
    if (cacheEntry.key !== key || !cacheEntry.plotMeta) {
      cacheEntry.canvas.width = pw;
      cacheEntry.canvas.height = ph;
      const cctx = cacheEntry.canvas.getContext("2d");
      if (cctx) {
        cctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const localRect: GridRect = {
          id: rect.id,
          x: pad,
          y: pad,
          width: rect.width,
          height: rect.height,
        };
        renderCardSurfaceAndFrame(cctx, localRect, cs, rawHoverProgress);
        const localLayout = computeAxis2DLayout(cctx, localRect, cs, bounds, {
          title: cell.label,
          dynamic: true,
          xlabel: cell.xlabel,
          ylabel: cell.ylabel,
          legend: cell.legend,
          xstep: cell.xstep,
          ystep: cell.ystep,
          xmin: cell.xmin,
          ymin: cell.ymin,
          legendItems,
        });
        renderAxis2DHeaderAndLegend(cctx, localRect, cs, localLayout, cell.label, true, playing);
        renderAxis2DScaffold(cctx, localLayout, cs, cell.xlabel, cell.ylabel, cell.grid);
        renderAxis2DThresholdFills(cctx, localLayout.area, bounds, cell.thresholds);

        const prevMeta = cacheEntry.plotMeta;
        const envYMin =
          prevMeta?.envYMin !== undefined
            ? Math.min(prevMeta.envYMin, bounds.yMin)
            : bounds.yMin;
        const envYMax =
          prevMeta?.envYMax !== undefined
            ? Math.max(prevMeta.envYMax, bounds.yMax)
            : bounds.yMax;
        cacheEntry.plotMeta = {
          layout: {
            ...localLayout,
            area: {
              x: rect.x + (localLayout.area.x - pad),
              y: rect.y + (localLayout.area.y - pad),
              width: localLayout.area.width,
              height: localLayout.area.height,
            },
            bounds,
          },
          envYMin,
          envYMax,
        };
        cacheEntry.key = key;
      }
    }

    ctx.drawImage(cacheEntry.canvas, rect.x - pad, rect.y - pad, pw / dpr, ph / dpr);
    if (cacheEntry.plotMeta) {
      const wLayout = cacheEntry.plotMeta.layout;
      drawStepsIntoArea(ctx, cell, cs, wLayout, icLookup, strokeScale, dpr);
      renderAxis2DThresholdOverlays(ctx, wLayout.area, wLayout.bounds, cell.thresholds, cs, strokeScale);
      if (eased > 0.01 && pointerWorld) {
        renderStepHoverTooltip(ctx, cell, wLayout, pointerWorld, cs, eased);
      } else {
        clearStickyHoverTarget(cell.id);
      }
    }
    return;
  }

  renderCardSurfaceAndFrame(ctx, rect, cs, rawHoverProgress);
  const layout = computeAxis2DLayout(ctx, rect, cs, bounds, {
    title: cell.label,
    dynamic: cell.dynamic,
    xlabel: cell.xlabel,
    ylabel: cell.ylabel,
    legend: cell.legend,
    xstep: cell.xstep,
    ystep: cell.ystep,
    xmin: cell.xmin,
    ymin: cell.ymin,
    legendItems,
  });
  renderAxis2DHeaderAndLegend(ctx, rect, cs, layout, cell.label, cell.dynamic, playing);
  renderAxis2DScaffold(ctx, layout, cs, cell.xlabel, cell.ylabel, cell.grid);
  renderAxis2DThresholdFills(ctx, layout.area, bounds, cell.thresholds);
  drawStepsIntoArea(ctx, cell, cs, layout, icLookup, strokeScale, dpr);
  renderAxis2DThresholdOverlays(ctx, layout.area, bounds, cell.thresholds, cs, strokeScale);
  if (eased > 0.01 && pointerWorld) {
    renderStepHoverTooltip(ctx, cell, layout, pointerWorld, cs, eased);
  } else {
    clearStickyHoverTarget(cell.id);
  }
}
