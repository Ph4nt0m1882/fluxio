import type { GridRect } from "../layout";
import { formatNumberValue, type HistCellSpec } from "../protocol";
import type { CellLayerCacheEntry } from "../renderer";
import {
  MONOSPACE_STACK,
  rgbaString,
  smoothstep,
  type ResolvedCellStyle,
} from "../themes";
import {
  clearStickyHoverTarget,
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
  type AxisBounds,
  type PlotArea,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
} from "./base";

export function computeHistBounds(cell: HistCellSpec): AxisBounds {
  const isV = cell.orientation === "v";
  let domMin = Infinity;
  let domMax = -Infinity;
  let valMax = 0;

  if (cell.histtype === "stack" && cell.series.length > 0) {
    const first = cell.series[0]!;
    if (first.edges.length >= 2) {
      domMin = first.edges[0]!;
      domMax = first.edges[first.edges.length - 1]!;
    }
    const nb = Math.max(0, first.edges.length - 1);
    for (let ib = 0; ib < nb; ib++) {
      let colSum = 0;
      for (const sr of cell.series) {
        colSum += sr.values[ib] ?? 0;
      }
      if (colSum > valMax) valMax = colSum;
    }
  } else {
    for (const sr of cell.series) {
      if (sr.edges.length >= 2) {
        domMin = Math.min(domMin, sr.edges[0]!);
        domMax = Math.max(domMax, sr.edges[sr.edges.length - 1]!);
      }
      for (const v of sr.values) {
        if (Number.isFinite(v) && v > valMax) valMax = v;
      }
      for (const ky of sr.kde_y) {
        if (Number.isFinite(ky) && ky > valMax) valMax = ky;
      }
    }
  }

  if (!Number.isFinite(domMin) || !Number.isFinite(domMax) || domMax <= domMin) {
    domMin = 0;
    domMax = 1;
  }
  valMax = valMax <= 0 ? 1 : valMax * 1.1;

  let xMin = isV ? domMin : 0;
  let xMax = isV ? domMax : valMax;
  let yMin = isV ? 0 : domMin;
  let yMax = isV ? valMax : domMax;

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

function buildStepSilhouette(
  edges: number[],
  values: number[],
  orient: "v" | "h",
): Array<[number, number]> {
  const nb = Math.min(values.length, edges.length - 1);
  if (nb <= 0) return [];
  const pts: Array<[number, number]> = [];
  if (orient === "v") {
    pts.push([edges[0]!, 0]);
    for (let i = 0; i < nb; i++) {
      const v = values[i]!;
      pts.push([edges[i]!, v]);
      pts.push([edges[i + 1]!, v]);
    }
    pts.push([edges[nb]!, 0]);
  } else {
    pts.push([0, edges[0]!]);
    for (let i = 0; i < nb; i++) {
      const v = values[i]!;
      pts.push([v, edges[i]!]);
      pts.push([v, edges[i + 1]!]);
    }
    pts.push([0, edges[nb]!]);
  }
  return pts;
}

interface HistHoverBin {
  sIdx: number;
  bIdx: number;
  seriesLabel: string;
  e0: number;
  e1: number;
  val: number;
  cx: number;
  cy: number;
  rx: number;
  ry: number;
  rw: number;
  rh: number;
  color: string;
}

export function renderHistChart(
  ctx: CanvasRenderingContext2D,
  cell: HistCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  _dpr = 1,
  _cacheEntry?: CellLayerCacheEntry,
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const cardUi = computeCardUiScale(rect.width, rect.height);
  const bounds = computeHistBounds(cell);

  const legendItems = [
    ...cell.series
      .filter((s) => s.label.trim().length > 0)
      .map((s, idx) => ({
        label: s.label,
        color: pickSeriesColor(s.color, idx, cs.accent),
        linestyle: "solid" as const,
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

  const layout = computeAxis2DLayout(ctx, rect, cs, bounds, {
    title: cell.label,
    dynamic: cell.dynamic,
    xlabel: cell.xlabel,
    ylabel: cell.ylabel,
    legend: cell.legend,
    xstep: cell.xstep,
    ystep: cell.ystep,
    xmin: cell.xmin ?? (cell.xlim ? cell.xlim[0] : null),
    ymin: cell.ymin ?? (cell.ylim ? cell.ylim[0] : null),
    legendItems,
  });

  renderAxis2DHeaderAndLegend(
    ctx,
    rect,
    cs,
    layout,
    cell.label,
    cell.dynamic,
    playing,
  );
  renderAxis2DScaffold(
    ctx,
    layout,
    cs,
    cell.xlabel,
    cell.ylabel,
    cell.grid,
  );

  const { area } = layout;
  renderAxis2DThresholdFills(ctx, area, bounds, cell.thresholds);

  const isV = cell.orientation === "v";
  const nSer = Math.max(1, cell.series.length);
  const cumStack = new Map<number, number>();
  const placedBins: HistHoverBin[] = [];

  ctx.save();
  ctx.beginPath();
  ctx.rect(area.x, area.y, area.width, area.height);
  ctx.clip();

  cell.series.forEach((sr, sIdx) => {
    const vis = getLegendItemVisibility(cell.id, sr.label);
    if (vis <= 0.01) return;
    const col = pickSeriesColor(sr.color, sIdx, cs.accent);
    const nb = Math.min(sr.values.length, Math.max(0, sr.edges.length - 1));

    if (cell.histtype === "step" || cell.histtype === "stepfilled") {
      const scaledVals = vis < 0.995 ? sr.values.map((val) => val * vis) : sr.values;
      const pts = buildStepSilhouette(sr.edges, scaledVals, cell.orientation);
      if (pts.length >= 4) {
        ctx.beginPath();
        ctx.moveTo(
          dataToCanvasX(pts[0]![0], area, bounds),
          dataToCanvasY(pts[0]![1], area, bounds),
        );
        for (let i = 1; i < pts.length; i++) {
          ctx.lineTo(
            dataToCanvasX(pts[i]![0], area, bounds),
            dataToCanvasY(pts[i]![1], area, bounds),
          );
        }
        if (cell.histtype === "stepfilled") {
          ctx.closePath();
          ctx.fillStyle = rgbaString(col, sr.alpha);
          ctx.fill();
        }
        ctx.strokeStyle = rgbaString(col, 0.96);
        ctx.lineWidth = cell.linewidth;
        ctx.lineJoin = "round";
        ctx.stroke();
      }
      for (let ib = 0; ib < nb; ib++) {
        const v = sr.values[ib]! * vis;
        if (Math.abs(v) <= 1e-12) continue;
        const e0 = sr.edges[ib]!;
        const e1 = sr.edges[ib + 1]!;
        const xA = isV ? dataToCanvasX(e0, area, bounds) : dataToCanvasX(0, area, bounds);
        const xB = isV ? dataToCanvasX(e1, area, bounds) : dataToCanvasX(v, area, bounds);
        const yA = isV ? dataToCanvasY(v, area, bounds) : dataToCanvasY(e1, area, bounds);
        const yB = isV ? dataToCanvasY(0, area, bounds) : dataToCanvasY(e0, area, bounds);
        const rx = Math.min(xA, xB);
        const ry = Math.min(yA, yB);
        const rw = Math.abs(xB - xA);
        const rh = Math.abs(yB - yA);
        placedBins.push({
          sIdx,
          bIdx: ib,
          seriesLabel: sr.label,
          e0,
          e1,
          val: v,
          cx: isV ? rx + rw * 0.5 : xB,
          cy: isV ? yA : ry + rh * 0.5,
          rx,
          ry,
          rw,
          rh,
          color: col,
        });
      }
    } else {
      const meanSpan =
        sr.edges.length >= 2
          ? (sr.edges[sr.edges.length - 1]! - sr.edges[0]!) /
            Math.max(1, sr.edges.length - 1)
          : 1;
      for (let ib = 0; ib < nb; ib++) {
        const v = sr.values[ib]! * vis;
        if (Math.abs(v) <= 1e-12) continue;
        const binCol = sr.colors?.[ib] ?? col;
        const slotF = sr.slots?.[ib];
        const e0 =
          typeof slotF === "number" && Number.isFinite(slotF) && sr.edges.length >= 2
            ? sr.edges[0]! + slotF * meanSpan
            : sr.edges[ib]!;
        const e1 =
          typeof slotF === "number" && Number.isFinite(slotF) && sr.edges.length >= 2
            ? e0 + meanSpan
            : sr.edges[ib + 1]!;
        const spanE = e1 - e0;
        const padE = spanE * cell.gap * 0.5;
        let d0 = e0 + padE;
        let d1 = e1 - padE;
        let bLo = 0;
        let bHi = v;

        if (cell.histtype === "dodge") {
          const usable = spanE - padE * 2;
          const subW = usable / nSer;
          d0 = e0 + padE + sIdx * subW;
          d1 = d0 + subW * 0.92;
        } else if (cell.histtype === "stack") {
          bLo = cumStack.get(ib) ?? 0;
          bHi = bLo + v;
          cumStack.set(ib, bHi);
        }

        const xA = isV ? dataToCanvasX(d0, area, bounds) : dataToCanvasX(bLo, area, bounds);
        const xB = isV ? dataToCanvasX(d1, area, bounds) : dataToCanvasX(bHi, area, bounds);
        const yA = isV ? dataToCanvasY(bHi, area, bounds) : dataToCanvasY(d1, area, bounds);
        const yB = isV ? dataToCanvasY(bLo, area, bounds) : dataToCanvasY(d0, area, bounds);
        const rx = Math.min(xA, xB);
        const ry = Math.min(yA, yB);
        const rw = Math.max(0.8, Math.abs(xB - xA));
        const rh = Math.max(0.8, Math.abs(yB - yA));
        const rad = Math.min(cell.bar_radius, rw * 0.45, rh * 0.45);

        ctx.beginPath();
        addRoundedRectSubpath(ctx, rx, ry, rw, rh, rad);
        ctx.fillStyle = rgbaString(binCol, sr.alpha);
        ctx.fill();
        ctx.lineWidth = 1.1;
        ctx.strokeStyle = rgbaString(binCol, Math.min(1, sr.alpha + 0.28));
        ctx.stroke();

        placedBins.push({
          sIdx,
          bIdx: ib,
          seriesLabel: sr.label,
          e0,
          e1,
          val: v,
          cx: isV ? rx + rw * 0.5 : xB,
          cy: isV ? ry : ry + rh * 0.5,
          rx,
          ry,
          rw,
          rh,
          color: binCol,
        });
      }
    }
  });

  // Smooth Silverman Gaussian KDE curves overlaid on top
  cell.series.forEach((sr, sIdx) => {
    const vis = getLegendItemVisibility(cell.id, sr.label);
    if (vis <= 0.01) return;
    const nK = Math.min(sr.kde_x.length, sr.kde_y.length);
    if (nK < 2) return;
    ctx.save();
    if (vis < 0.995) {
      ctx.beginPath();
      ctx.rect(area.x - 4, area.y - 4, (area.width + 8) * vis, area.height + 8);
      ctx.clip();
      ctx.globalAlpha *= Math.min(1, 0.25 + 0.75 * vis);
    }
    const col = pickSeriesColor(sr.color, sIdx, cs.accent);
    ctx.beginPath();
    for (let i = 0; i < nK; i++) {
      const dx = isV ? sr.kde_x[i]! : sr.kde_y[i]!;
      const dy = isV ? sr.kde_y[i]! : sr.kde_x[i]!;
      const px = dataToCanvasX(dx, area, bounds);
      const py = dataToCanvasY(dy, area, bounds);
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.strokeStyle = col;
    ctx.lineWidth = 2.4;
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.stroke();
    ctx.restore();
  });

  ctx.restore();

  renderAxis2DThresholdOverlays(ctx, area, bounds, cell.thresholds, cs);

  // Sticky Hover Bin Highlight & Tooltip
  if (!pointerWorld || rawHover <= 0.01) {
    if (!pointerWorld) clearStickyHoverTarget(cell.id);
    return;
  }

  const snapped = resolveStickyHoverTarget<
    { sIdx: number; bIdx: number },
    HistHoverBin
  >(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      if (
        wx < area.x - 6 ||
        wx > area.x + area.width + 6 ||
        wy < area.y - 6 ||
        wy > area.y + area.height + 6
      ) {
        return null;
      }
      // Exact rectangle hit first (reverse order so top/front series wins)
      for (let i = placedBins.length - 1; i >= 0; i--) {
        const b = placedBins[i]!;
        if (wx >= b.rx && wx <= b.rx + b.rw && wy >= b.ry && wy <= b.ry + b.rh) {
          return { id: { sIdx: b.sIdx, bIdx: b.bIdx }, target: b };
        }
      }
      // Fallback: nearest bin column along primary axis
      let best: HistHoverBin | null = null;
      let bestD = Infinity;
      for (const b of placedBins) {
        const d = isV
          ? Math.abs(b.cx - wx) * 2 + Math.abs(b.cy - wy) * 0.25
          : Math.abs(b.cy - wy) * 2 + Math.abs(b.cx - wx) * 0.25;
        if (d < bestD) {
          bestD = d;
          best = b;
        }
      }
      return best ? { id: { sIdx: best.sIdx, bIdx: best.bIdx }, target: best } : null;
    },
    (id) =>
      placedBins.find((b) => b.sIdx === id.sIdx && b.bIdx === id.bIdx) ?? null,
  );

  if (!snapped) return;
  drawHistTooltip(ctx, area, cell, snapped, cs, smoothstep(rawHover));
}

function drawHistTooltip(
  ctx: CanvasRenderingContext2D,
  area: PlotArea,
  cell: HistCellSpec,
  b: HistHoverBin,
  cs: ResolvedCellStyle,
  alpha: number,
): void {
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  ctx.save();
  ctx.globalAlpha = alpha;

  ctx.beginPath();
  addRoundedRectSubpath(ctx, b.rx, b.ry, b.rw, b.rh, Math.min(cell.bar_radius, 4));
  ctx.fillStyle = "rgba(255, 255, 255, 0.14)";
  ctx.fill();
  ctx.lineWidth = 1.6;
  ctx.strokeStyle = "#ffffff";
  ctx.stroke();

  const vFmt =
    cell.precision !== null
      ? formatNumberValue(b.val, cell.precision)
      : formatTickNumber(b.val);
  const sfx = cell.unit || (cell.stat === "percent" ? "%" : "");
  const binRange = `[${formatTickNumber(b.e0)}, ${formatTickNumber(b.e1)})`;
  const text = b.seriesLabel
    ? `${b.seriesLabel} ${binRange}: ${vFmt}${sfx}`
    : `${binRange}: ${vFmt}${sfx}`;

  ctx.font = `600 11.5px ${font}`;
  const tw = ctx.measureText(text).width;
  const boxW = tw + 20;
  const boxH = 26;
  let bx = b.cx + 10;
  let by = b.cy - boxH - 10;
  if (bx + boxW > area.x + area.width + 12) bx = b.cx - boxW - 10;
  if (bx < area.x - 8) bx = area.x;
  if (by < area.y - 8) by = b.cy + 12;

  ctx.beginPath();
  addRoundedRectSubpath(ctx, bx, by, boxW, boxH, 7);
  ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = rgbaString(b.color, 0.85);
  ctx.stroke();

  ctx.fillStyle = "#f8fafc";
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.fillText(text, bx + 10, by + boxH * 0.5);
  ctx.restore();
}
