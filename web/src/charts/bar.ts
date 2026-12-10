import { drawIconCanvas, getIconGeneration } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  normalizeLegendPosition,
  type BarCellSpec,
  type BarOrientation,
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
  getLegendItemVisibility,
  isLegendItemHidden,
  packLegendRows,
  pickSeriesColor,
  renderAxis2DHeaderAndLegend,
  renderAxis2DThresholdFills,
  renderAxis2DThresholdOverlays,
  resolveStickyHoverTarget,
  truncateCanvasText,
  type Axis2DLayout,
  type AxisBounds,
  type PlotArea,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  clearCellDataLinkHitBoxes,
  computeCardUiScale,
  registerDataLinkHitBox,
  renderCardSurfaceAndFrame,
} from "./base";
import { getLiveTableColumn } from "./table";

export interface PlacedCanvasBar {
  catIndex: number;
  seriesIndex: number;
  category: string;
  seriesLabel: string;
  rawValue: number;
  displayValue: number;
  catC0: number;
  catC1: number;
  valV0: number;
  valV1: number;
  color: string;
  alpha: number;
  icon: IconSpec | null;
  isOuterTip: boolean;
  isWaterfallDelta: boolean;
}

interface BarRaceEntry {
  slots: Map<string, number>;
  lastMs: number;
  animating: boolean;
}

const barRaceMap = new Map<string, BarRaceEntry>();

export function stepBarRaceSlots(
  cellId: string,
  categories: string[],
  orient: BarOrientation,
  nowMs: number,
): { slots: Map<string, number>; animating: boolean } {
  let entry = barRaceMap.get(cellId);
  if (!entry) {
    entry = { slots: new Map(), lastMs: nowMs, animating: false };
    barRaceMap.set(cellId, entry);
  }
  const dt = Math.min(0.1, Math.max(0.001, (nowMs - entry.lastMs) / 1000));
  entry.lastMs = nowMs;

  const n = categories.length;
  const activeSet = new Set(categories);
  for (const k of Array.from(entry.slots.keys())) {
    if (!activeSet.has(k)) entry.slots.delete(k);
  }

  let animating = false;
  categories.forEach((cat, cIdx) => {
    const target = orient === "h" ? n - 1 - cIdx : cIdx;
    const prev = entry!.slots.get(cat);
    if (prev === undefined) {
      entry!.slots.set(cat, target);
    } else {
      const diff = target - prev;
      if (Math.abs(diff) <= 0.002) {
        entry!.slots.set(cat, target);
      } else {
        const next = prev + diff * (1 - Math.exp(-dt * 11.0));
        entry!.slots.set(cat, next);
        animating = true;
      }
    }
  });
  entry.animating = animating;
  return { slots: entry.slots, animating };
}

export function isAnyBarRaceAnimating(): boolean {
  for (const entry of barRaceMap.values()) {
    if (entry.animating) return true;
  }
  return false;
}

function mixHexColor(c1: string, c2: string, t: number): string {
  const parse = (h: string): [number, number, number] => {
    const s = h.trim().replace(/^#/, "");
    if (s.length === 3) {
      return [
        parseInt(s[0]! + s[0]!, 16),
        parseInt(s[1]! + s[1]!, 16),
        parseInt(s[2]! + s[2]!, 16),
      ];
    }
    if (s.length >= 6) {
      return [
        parseInt(s.slice(0, 2), 16) || 0,
        parseInt(s.slice(2, 4), 16) || 0,
        parseInt(s.slice(4, 6), 16) || 0,
      ];
    }
    return [56, 189, 248];
  };
  const [r1, g1, b1] = parse(c1);
  const [r2, g2, b2] = parse(c2);
  const u = Math.max(0, Math.min(1, t));
  const r = Math.round(r1 + (r2 - r1) * u);
  const g = Math.round(g1 + (g2 - g1) * u);
  const b = Math.round(b1 + (b2 - b1) * u);
  return `#${r.toString(16).padStart(2, "0")}${g.toString(16).padStart(2, "0")}${b.toString(16).padStart(2, "0")}`;
}

export function computeBarBounds(cell: BarCellSpec): AxisBounds {
  const orient = cell.orientation;
  const mode = cell.mode;
  const nCats = Math.max(1, cell.categories.length);
  const hasIcons = cell.series.some(
    (s) => Boolean(s.icon) || s.icons.some((ic) => Boolean(ic)),
  );
  const showVals = cell.show_values;
  const headroomFrac =
    hasIcons && showVals ? 0.28 : hasIcons || showVals ? 0.2 : 0.1;

  let valMin = 0;
  let valMax = 0;
  if (mode === "percent") {
    valMin = 0;
    valMax = 100;
  } else if (mode === "waterfall" && cell.series.length > 0) {
    const sr0 = cell.series[0]!;
    let running = 0;
    for (let c = 0; c < nCats; c++) {
      const isTot = Boolean(sr0.totals[c]);
      const rv = Number.isFinite(sr0.values[c]) ? sr0.values[c]! : 0;
      if (!isTot) running += rv;
      if (running > valMax) valMax = running;
      if (running < valMin) valMin = running;
    }
  } else if (mode === "stacked") {
    for (let c = 0; c < nCats; c++) {
      let posS = 0;
      let negS = 0;
      for (const sr of cell.series) {
        const v = sr.values[c] ?? 0;
        if (Number.isFinite(v)) {
          if (v >= 0) posS += v;
          else negS += v;
        }
      }
      if (posS > valMax) valMax = posS;
      if (negS < valMin) valMin = negS;
    }
  } else {
    for (const sr of cell.series) {
      sr.values.forEach((v, idx) => {
        const b = sr.bases[idx] ?? 0;
        if (Number.isFinite(v) && Number.isFinite(b)) {
          valMax = Math.max(valMax, b, b + v);
          valMin = Math.min(valMin, b, b + v);
        }
      });
    }
  }

  if (typeof cell.track === "number" && Number.isFinite(cell.track)) {
    valMax = Math.max(valMax, cell.track);
    valMin = Math.min(valMin, cell.track);
  }

  for (const th of cell.thresholds) {
    for (const [hx, hy] of th.bound_hints) {
      const hv = orient === "h" ? hx : hy;
      if (typeof hv === "number" && Number.isFinite(hv)) {
        if (hv > valMax) valMax = hv;
        if (hv < valMin) valMin = hv;
      }
    }
  }

  const spanV = valMax - valMin || 1;
  let autoVLo: number;
  let autoVHi: number;
  if (mode === "percent" && !hasIcons && !showVals) {
    autoVLo = 0;
    autoVHi = 100;
  } else {
    autoVHi =
      valMax > 0
        ? valMax + spanV * headroomFrac
        : valMin === 0
          ? 1
          : 0;
    autoVLo = valMin < 0 ? valMin - spanV * headroomFrac : 0;
  }

  const catLo = -0.6;
  const catHi = nCats - 0.4;
  const effXMin = cell.xmin ?? (cell.xlim ? cell.xlim[0] : null);
  const effXMax = cell.xmax ?? (cell.xlim ? cell.xlim[1] : null);
  const effYMin = cell.ymin ?? (cell.ylim ? cell.ylim[0] : null);
  const effYMax = cell.ymax ?? (cell.ylim ? cell.ylim[1] : null);

  let xMin = orient === "v" ? (effXMin ?? catLo) : (effXMin ?? autoVLo);
  let xMax = orient === "v" ? (effXMax ?? catHi) : (effXMax ?? autoVHi);
  let yMin = orient === "v" ? (effYMin ?? autoVLo) : (effYMin ?? catLo);
  let yMax = orient === "v" ? (effYMax ?? autoVHi) : (effYMax ?? catHi);
  if (xMin >= xMax) xMax = xMin + 1;
  if (yMin >= yMax) yMax = yMin + 1;
  return { xMin, xMax, yMin, yMax };
}

export function computePlacedCanvasBars(
  cell: BarCellSpec,
  cs: ResolvedCellStyle,
  icLookup: Record<string, IconSpec>,
  slotMap?: Map<string, number>,
): PlacedCanvasBar[] {
  const cats = cell.categories;
  const nCats = cats.length;
  const kSer = cell.series.length;
  if (nCats === 0 || kSer === 0) return [];

  const isRev = cs.variant === "reverse";
  const orient = cell.orientation;
  const mode = cell.mode;
  const bw = cell.bar_width;
  const slotCenter = (i: number, srSlots?: number[]): number => {
    if (srSlots && typeof srSlots[i] === "number" && Number.isFinite(srSlots[i])) {
      const rawS = srSlots[i]!;
      return orient === "h" ? nCats - 1 - rawS : rawS;
    }
    const cName = cats[i]!;
    if (slotMap && slotMap.has(cName)) {
      return slotMap.get(cName)!;
    }
    return orient === "h" ? nCats - 1 - i : i;
  };
  const out: PlacedCanvasBar[] = [];

  if (mode === "waterfall") {
    const sr0 = cell.series[0]!;
    const swWf = bw * 0.78;
    let running = 0;
    for (let c = 0; c < nCats; c++) {
      const sc = slotCenter(c, sr0.slots);
      const c0 = sc - swWf * 0.5;
      const c1 = sc + swWf * 0.5;
      const isTot = Boolean(sr0.totals[c]);
      const rawV = Number.isFinite(sr0.values[c]) ? sr0.values[c]! : 0;
      let v0: number;
      let v1: number;
      let dispV: number;
      let semCol: string;
      if (isTot) {
        v0 = 0;
        v1 = running;
        dispV = running;
        semCol = "#38bdf8";
      } else {
        v0 = running;
        v1 = running + rawV;
        dispV = rawV;
        running = v1;
        semCol = rawV >= 0 ? "#22c55e" : "#ef4444";
      }
      const col = sr0.colors[c] ?? sr0.color ?? semCol;
      const icId = sr0.icons[c] ?? sr0.icon;
      out.push({
        catIndex: c,
        seriesIndex: 0,
        category: cats[c]!,
        seriesLabel: sr0.label,
        rawValue: rawV,
        displayValue: dispV,
        catC0: c0,
        catC1: c1,
        valV0: v0,
        valV1: v1,
        color: col,
        alpha: sr0.alpha,
        icon: icId ? (icLookup[icId] ?? null) : null,
        isOuterTip: true,
        isWaterfallDelta: !isTot && c > 0,
      });
    }
    return out;
  }

  if (mode === "grouped") {
    const gap = kSer > 1 ? 0.06 * bw : 0;
    const sw = (bw - gap * (kSer - 1)) / kSer;
    for (let c = 0; c < nCats; c++) {
      cell.series.forEach((sr, sIdx) => {
        const vis = getLegendItemVisibility(cell.id, sr.label);
        if (vis <= 0.01) return;
        const sc = slotCenter(c, sr.slots);
        const startC = sc - bw * 0.5;
        const rawV = Number.isFinite(sr.values[c]) ? sr.values[c]! : 0;
        const baseV = Number.isFinite(sr.bases[c]) ? sr.bases[c]! : 0;
        const v0 = baseV;
        const v1 = baseV + rawV * vis;
        const dispV = Math.abs(baseV) > 1e-9 ? baseV + rawV : rawV;
        const fallbackCol =
          isRev && sIdx === 0 && !sr.color
            ? cs.reverse_ink
            : pickSeriesColor(sr.color, sIdx, cs.accent);
        const col = sr.colors[c] ?? fallbackCol;
        const icId = sr.icons[c] ?? sr.icon;
        const ic = icId ? (icLookup[icId] ?? null) : null;
        const c0 = startC + sIdx * (sw + gap);
        out.push({
          catIndex: c,
          seriesIndex: sIdx,
          category: cats[c]!,
          seriesLabel: sr.label,
          rawValue: rawV,
          displayValue: dispV,
          catC0: c0,
          catC1: c0 + sw,
          valV0: v0,
          valV1: v1,
          color: col,
          alpha: sr.alpha * (0.18 + 0.82 * vis),
          icon: vis > 0.35 ? ic : null,
          isOuterTip: true,
          isWaterfallDelta: false,
        });
      });
    }
    return out;
  }

  const swStack = bw * 0.8;
  const primarySlots = cell.series[0]?.slots;
  for (let c = 0; c < nCats; c++) {
    const sc = slotCenter(c, primarySlots);
    const c0 = sc - swStack * 0.5;
    const c1 = sc + swStack * 0.5;
    const colVis = cell.series.map((sr) => getLegendItemVisibility(cell.id, sr.label));
    const colRaw = cell.series.map((sr, idx) =>
      colVis[idx]! > 0.01 && Number.isFinite(sr.values[c])
        ? sr.values[c]! * colVis[idx]!
        : 0,
    );
    const totAbs = colRaw.reduce((acc, v) => acc + Math.abs(v), 0) || 1;
    let posAcc = 0;
    let negAcc = 0;
    let lastPos = -1;
    let lastNeg = -1;
    colRaw.forEach((v, idx) => {
      if (colVis[idx]! <= 0.01) return;
      if (v >= 0) lastPos = idx;
      else lastNeg = idx;
    });

    cell.series.forEach((sr, sIdx) => {
      if (colVis[sIdx]! <= 0.01) return;
      const rawV = colRaw[sIdx]!;
      const dispV = mode === "percent" ? (rawV / totAbs) * 100 : rawV;
      let v0: number;
      let v1: number;
      let isTip: boolean;
      if (dispV >= 0) {
        v0 = posAcc;
        v1 = posAcc + dispV;
        posAcc = v1;
        isTip = sIdx === lastPos;
      } else {
        v0 = negAcc;
        v1 = negAcc + dispV;
        negAcc = v1;
        isTip = sIdx === lastNeg;
      }
      const fallbackCol =
        isRev && sIdx === 0 && !sr.color
          ? cs.reverse_ink
          : pickSeriesColor(sr.color, sIdx, cs.accent);
      const col = sr.colors[c] ?? fallbackCol;
      const icId = isTip ? (sr.icons[c] ?? sr.icon) : null;
      out.push({
        catIndex: c,
        seriesIndex: sIdx,
        category: cats[c]!,
        seriesLabel: sr.label,
        rawValue: rawV,
        displayValue: dispV,
        catC0: c0,
        catC1: c1,
        valV0: v0,
        valV1: v1,
        color: col,
        alpha: sr.alpha,
        icon: icId ? (icLookup[icId] ?? null) : null,
        isOuterTip: isTip,
        isWaterfallDelta: false,
      });
    });
  }
  return out;
}

function computeBarLayout(
  ctx: CanvasRenderingContext2D,
  rect: GridRect,
  cell: BarCellSpec,
  cs: ResolvedCellStyle,
  bounds: AxisBounds,
  icLookup: Record<string, IconSpec>,
): Axis2DLayout {
  const s = cs.font_scale * computeCardUiScale(rect.width, rect.height);
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const hasTitle = cell.label.trim().length > 0;
  const hasHeader = hasTitle || cell.dynamic;
  const hasXLabel = cell.xlabel.trim().length > 0;
  const hasYLabel = cell.ylabel.trim().length > 0;

  const legendItems = [
    ...cell.series.map((sr) => ({
      label: sr.label,
      color: sr.color,
      markerShape: sr.icon ? undefined : ("square" as const),
      markerIcon: sr.icon ? icLookup[sr.icon] : undefined,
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

  const normLeg = normalizeLegendPosition(cell.legend);
  const effLeg = legendItems.some((i) => i.label.trim().length > 0)
    ? normLeg
    : "none";
  const padX = 20 * s;
  const badgeReserve = cell.dynamic
    ? (cs.variant === "text" ? 72 : 28) * s
    : 0;
  const legAvailW =
    rect.width - padX * 2 - (effLeg === "top" && !hasTitle ? badgeReserve : 0);
  const legendRows =
    effLeg !== "none"
      ? packLegendRows(ctx, legendItems, cs, legAvailW, s)
      : [];
  const legendRowHeight = 18 * s;

  let legendBaseY = 0;
  let topPad: number;
  if (effLeg === "top" && legendRows.length > 0) {
    legendBaseY = rect.y + (hasTitle ? 35 : 13) * s;
    topPad =
      legendBaseY - rect.y + legendRows.length * legendRowHeight + 8 * s;
  } else {
    topPad = (hasHeader ? 38 : 18) * s;
  }

  const axesBotH = (hasXLabel ? 44 : 26) * s;
  const bottomPad =
    effLeg === "bottom" && legendRows.length > 0
      ? axesBotH + legendRows.length * legendRowHeight + 10 * s
      : (hasXLabel ? 46 : 30) * s;

  const estAreaH = Math.max(32, rect.height - topPad - bottomPad);
  const tickFontPx = Math.max(10, Math.round(11 * s));
  const catFontPx = Math.max(10, Math.round(11.5 * s));

  let yTicks: number[] = [];
  let maxLeftW = 20 * s;
  if (cell.orientation === "v") {
    yTicks = computeAxisTicks(
      bounds.yMin,
      bounds.yMax,
      Math.max(3, Math.floor(estAreaH / (50 * s))),
      cell.ystep,
      cell.ymin,
    ).filter((t) => t >= bounds.yMin - 1e-9 && t <= bounds.yMax + 1e-9);
    ctx.font = `500 ${tickFontPx}px ${font}`;
    for (const yt of yTicks) {
      const w = ctx.measureText(formatTickNumber(yt)).width;
      if (w > maxLeftW) maxLeftW = w;
    }
  } else {
    ctx.font = `600 ${catFontPx}px ${font}`;
    for (const cat of cell.categories) {
      const w = ctx.measureText(cat).width;
      if (w > maxLeftW) maxLeftW = w;
    }
    maxLeftW = Math.min(rect.width * 0.34, maxLeftW);
  }

  const leftPad = hasYLabel
    ? Math.max(58 * s, 38 * s + maxLeftW)
    : Math.max(44 * s, 20 * s + maxLeftW);
  const estAreaW = Math.max(40, rect.width - leftPad - 22 * s);

  let xTicks: number[] = [];
  let halfLastXW = 0;
  if (cell.orientation === "h") {
    xTicks = computeAxisTicks(
      bounds.xMin,
      bounds.xMax,
      Math.max(3, Math.floor(estAreaW / (80 * s))),
      cell.xstep,
      cell.xmin,
    ).filter((t) => t >= bounds.xMin - 1e-9 && t <= bounds.xMax + 1e-9);
    if (xTicks.length > 0) {
      ctx.font = `500 ${tickFontPx}px ${font}`;
      halfLastXW =
        0.5 * ctx.measureText(formatTickNumber(xTicks[xTicks.length - 1]!)).width;
    }
  }

  const rightPad = Math.max(22 * s, halfLastXW + 14);
  const area: PlotArea = {
    x: rect.x + leftPad,
    y: rect.y + topPad,
    width: Math.max(40, rect.width - leftPad - rightPad),
    height: Math.max(32, rect.height - topPad - bottomPad),
  };
  if (effLeg === "bottom" && legendRows.length > 0) {
    legendBaseY = area.y + area.height + axesBotH;
  }

  return {
    area,
    bounds,
    xTicks,
    yTicks,
    maxYTickWidth: maxLeftW,
    legendPosition: effLeg,
    legendRows,
    legendBaseY,
    legendRowHeight,
    effFontScale: s,
  };
}

function renderBarCategoryLabels(
  ctx: CanvasRenderingContext2D,
  cell: BarCellSpec,
  layout: Axis2DLayout,
  cs: ResolvedCellStyle,
  slotMap?: Map<string, number>,
): void {
  const { area, bounds, maxYTickWidth, effFontScale: s } = layout;
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const catFontPx = Math.max(10, Math.round(11.5 * s));
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  const nCats = cell.categories.length;
  if (nCats === 0) return;

  ctx.save();
  ctx.font = `600 ${catFontPx}px ${font}`;
  ctx.fillStyle = rgbaString(txtBase, 0.92);

  if (cell.orientation === "v") {
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const catStride = Math.max(
      1,
      Math.ceil(nCats / Math.max(2, Math.floor(area.width / (56 * s)))),
    );
    const slotPxW = area.width / Math.max(1, nCats);
    cell.categories.forEach((cLbl, cIdx) => {
      const expSlot = cell.series[0]?.slots?.[cIdx];
      if (!slotMap && expSlot === undefined && cIdx % catStride !== 0) return;
      const slotPos =
        typeof expSlot === "number" && Number.isFinite(expSlot)
          ? expSlot
          : (slotMap?.get(cLbl) ?? cIdx);
      const px = dataToCanvasX(slotPos, area, bounds);
      const fit = truncateCanvasText(
        ctx,
        cLbl,
        Math.max(28 * s, slotPxW * catStride - 6 * s),
      );
      ctx.fillText(fit, px, area.y + area.height + 7 * s);
    });
  } else {
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    const catStride = Math.max(
      1,
      Math.ceil(nCats / Math.max(2, Math.floor(area.height / (18 * s)))),
    );
    cell.categories.forEach((cLbl, cIdx) => {
      const expSlot = cell.series[0]?.slots?.[cIdx];
      if (!slotMap && expSlot === undefined && cIdx % catStride !== 0) return;
      const slotPos =
        typeof expSlot === "number" && Number.isFinite(expSlot)
          ? nCats - 1 - expSlot
          : (slotMap?.get(cLbl) ?? nCats - 1 - cIdx);
      const py = dataToCanvasY(slotPos, area, bounds);
      const fit = truncateCanvasText(ctx, cLbl, maxYTickWidth + 4 * s);
      ctx.fillText(fit, area.x - 8 * s, py);
    });
  }
  ctx.restore();
}

function renderBarScaffold(
  ctx: CanvasRenderingContext2D,
  cell: BarCellSpec,
  layout: Axis2DLayout,
  cs: ResolvedCellStyle,
  skipCategoryLabels = false,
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

  if (cell.orientation === "v") {
    if (cell.grid && yTicks.length > 0) {
      ctx.beginPath();
      ctx.strokeStyle = gridColor;
      for (const yt of yTicks) {
        const py = dataToCanvasY(yt, area, bounds);
        ctx.moveTo(area.x, py);
        ctx.lineTo(area.x + area.width, py);
      }
      ctx.stroke();
    }
    ctx.font = `500 ${tickFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, inkAlpha);
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    const yStride = Math.max(
      1,
      Math.ceil(yTicks.length / Math.max(2, Math.floor(area.height / (18 * s)))),
    );
    yTicks.forEach((yt, idx) => {
      if (idx % yStride === 0) {
        ctx.fillText(
          formatTickNumber(yt),
          area.x - 8 * s,
          dataToCanvasY(yt, area, bounds),
        );
      }
    });
  } else {
    if (cell.grid && xTicks.length > 0) {
      ctx.beginPath();
      ctx.strokeStyle = gridColor;
      for (const xt of xTicks) {
        const px = dataToCanvasX(xt, area, bounds);
        ctx.moveTo(px, area.y);
        ctx.lineTo(px, area.y + area.height);
      }
      ctx.stroke();
    }
    ctx.font = `500 ${tickFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, inkAlpha);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const xStride = Math.max(
      1,
      Math.ceil(xTicks.length / Math.max(2, Math.floor(area.width / (38 * s)))),
    );
    xTicks.forEach((xt, idx) => {
      if (idx % xStride === 0) {
        ctx.fillText(
          formatTickNumber(xt),
          dataToCanvasX(xt, area, bounds),
          area.y + area.height + 7 * s,
        );
      }
    });
  }

  if (!skipCategoryLabels) {
    renderBarCategoryLabels(ctx, cell, layout, cs);
  }

  // L-spine
  ctx.beginPath();
  ctx.strokeStyle = spineColor;
  ctx.lineWidth = 1.2;
  ctx.moveTo(area.x, area.y);
  ctx.lineTo(area.x, area.y + area.height);
  ctx.lineTo(area.x + area.width, area.y + area.height);
  ctx.stroke();

  ctx.font = `600 ${labelFontPx}px ${font}`;
  ctx.fillStyle = rgbaString(inkBase, Math.min(1, inkAlpha + 0.12));
  if (cell.xlabel) {
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillText(
      cell.xlabel,
      area.x + area.width / 2,
      area.y + area.height + 25 * s,
    );
  }
  if (cell.ylabel) {
    const yLabelX = Math.max(area.x - 16 * s - maxYTickWidth, 8 * s);
    ctx.save();
    ctx.translate(yLabelX, area.y + area.height / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.textAlign = "center";
    ctx.textBaseline = "bottom";
    ctx.fillText(cell.ylabel, 0, 0);
    ctx.restore();
  }
  ctx.restore();
}

function traceTipRoundedRect(
  ctx: CanvasRenderingContext2D,
  x0: number,
  y0: number,
  x1: number,
  y1: number,
  radius: number,
  side: "top" | "bottom" | "right" | "left" | "both" | "none",
): void {
  const w = Math.max(0, x1 - x0);
  const h = Math.max(0, y1 - y0);
  const r = Math.min(radius, w * 0.5, h * 0.5);
  ctx.beginPath();
  if (r < 0.8 || side === "none") {
    ctx.rect(x0, y0, w, h);
    return;
  }
  if (side === "both") {
    addRoundedRectSubpath(ctx, x0, y0, w, h, r);
    return;
  }
  if (side === "top") {
    ctx.moveTo(x0, y1);
    ctx.lineTo(x0, y0 + r);
    ctx.arcTo(x0, y0, x0 + r, y0, r);
    ctx.lineTo(x1 - r, y0);
    ctx.arcTo(x1, y0, x1, y0 + r, r);
    ctx.lineTo(x1, y1);
    ctx.closePath();
  } else if (side === "bottom") {
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1, y0);
    ctx.lineTo(x1, y1 - r);
    ctx.arcTo(x1, y1, x1 - r, y1, r);
    ctx.lineTo(x0 + r, y1);
    ctx.arcTo(x0, y1, x0, y1 - r, r);
    ctx.closePath();
  } else if (side === "right") {
    ctx.moveTo(x0, y0);
    ctx.lineTo(x1 - r, y0);
    ctx.arcTo(x1, y0, x1, y0 + r, r);
    ctx.lineTo(x1, y1 - r);
    ctx.arcTo(x1, y1, x1 - r, y1, r);
    ctx.lineTo(x0, y1);
    ctx.closePath();
  } else {
    ctx.moveTo(x1, y0);
    ctx.lineTo(x1, y1);
    ctx.lineTo(x0 + r, y1);
    ctx.arcTo(x0, y1, x0, y1 - r, r);
    ctx.lineTo(x0, y0 + r);
    ctx.arcTo(x0, y0, x0 + r, y0, r);
    ctx.closePath();
  }
}

function formatCanvasBarTipValue(
  br: PlacedCanvasBar,
  precision: number | null,
  unit: string,
): string {
  let numStr = formatNumberValue(br.displayValue, precision);
  if (br.isWaterfallDelta && br.displayValue > 0 && !numStr.startsWith("+")) {
    numStr = `+${numStr}`;
  }
  return `${numStr}${unit}`;
}

function drawBarsIntoArea(
  ctx: CanvasRenderingContext2D,
  cell: BarCellSpec,
  placed: PlacedCanvasBar[],
  layout: Axis2DLayout,
  cs: ResolvedCellStyle,
  rScale: number,
  dpr = 1,
): void {
  const { area, bounds, effFontScale: s } = layout;
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const valFontPx = Math.max(9, Math.round(10.5 * s));
  const txtCol = rgbaString(isRev ? cs.reverse_ink : cs.text, 0.96);
  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const rimCol = isRev ? "rgba(255,255,255,0.32)" : "rgba(9,13,22,0.40)";

  ctx.save();
  ctx.beginPath();
  ctx.rect(
    Math.floor(area.x),
    Math.floor(area.y),
    Math.ceil(area.width),
    Math.ceil(area.height),
  );
  ctx.clip();

  // 1. Optional background track rails (`track=True | number`)
  const trackCeiling =
    cell.track === true
      ? cell.mode === "percent"
        ? 100
        : cell.orientation === "v"
          ? bounds.yMax
          : bounds.xMax
      : typeof cell.track === "number" && Number.isFinite(cell.track)
        ? cell.track
        : null;

  if (trackCeiling !== null && placed.length > 0) {
    const seenCats = new Set<number>();
    const trFill = rgbaString(inkBase, 0.08);
    const trStroke = rgbaString(inkBase, 0.17);
    for (const br of placed) {
      if (!(cell.mode === "grouped" && cell.series.length > 1)) {
        if (seenCats.has(br.catIndex)) continue;
        seenCats.add(br.catIndex);
      }
      let tx0: number;
      let tx1: number;
      let ty0: number;
      let ty1: number;
      let tSide: "top" | "bottom" | "right" | "left";
      if (cell.orientation === "v") {
        const px0 = dataToCanvasX(br.catC0, area, bounds);
        const px1 = dataToCanvasX(br.catC1, area, bounds);
        const py0 = dataToCanvasY(0, area, bounds);
        const py1 = dataToCanvasY(trackCeiling, area, bounds);
        tx0 = Math.min(px0, px1);
        tx1 = Math.max(px0, px1);
        ty0 = Math.min(py0, py1);
        ty1 = Math.max(py0, py1);
        tSide = trackCeiling >= 0 ? "top" : "bottom";
      } else {
        const px0 = dataToCanvasX(0, area, bounds);
        const px1 = dataToCanvasX(trackCeiling, area, bounds);
        const py0 = dataToCanvasY(br.catC0, area, bounds);
        const py1 = dataToCanvasY(br.catC1, area, bounds);
        tx0 = Math.min(px0, px1);
        tx1 = Math.max(px0, px1);
        ty0 = Math.min(py0, py1);
        ty1 = Math.max(py0, py1);
        tSide = trackCeiling >= 0 ? "right" : "left";
      }
      if (tx1 - tx0 >= 0.6 && ty1 - ty0 >= 0.6) {
        traceTipRoundedRect(ctx, tx0, ty0, tx1, ty1, cell.bar_radius, tSide);
        ctx.fillStyle = trFill;
        ctx.fill();
        ctx.lineWidth = 1;
        ctx.strokeStyle = trStroke;
        ctx.stroke();
      }
    }
  }

  // 2. Waterfall dashed step connectors
  if (cell.mode === "waterfall" && placed.length >= 2) {
    ctx.save();
    ctx.setLineDash([4, 3]);
    ctx.lineWidth = 1.2;
    ctx.strokeStyle = rgbaString(inkBase, 0.52);
    ctx.beginPath();
    for (let i = 0; i < placed.length - 1; i++) {
      const ba = placed[i]!;
      const bb = placed[i + 1]!;
      const lvl = ba.valV1;
      if (cell.orientation === "v") {
        const py = dataToCanvasY(lvl, area, bounds);
        ctx.moveTo(dataToCanvasX(ba.catC1, area, bounds), py);
        ctx.lineTo(dataToCanvasX(bb.catC0, area, bounds), py);
      } else {
        const px = dataToCanvasX(lvl, area, bounds);
        ctx.moveTo(px, dataToCanvasY(ba.catC0, area, bounds));
        ctx.lineTo(px, dataToCanvasY(bb.catC1, area, bounds));
      }
    }
    ctx.stroke();
    ctx.restore();
  }

  // 3. Bars + Gradients + Tip Icons + Numeric Labels
  for (const br of placed) {
    let rx0: number;
    let rx1: number;
    let ry0: number;
    let ry1: number;
    let side: "top" | "bottom" | "right" | "left" | "both" | "none";
    const tipPos = br.valV1 >= br.valV0;
    const floatingPill = cell.mode === "grouped" && Math.abs(br.valV0) > 1e-9;

    if (cell.orientation === "v") {
      const px0 = dataToCanvasX(br.catC0, area, bounds);
      const px1 = dataToCanvasX(br.catC1, area, bounds);
      const pyA = dataToCanvasY(br.valV0, area, bounds);
      const pyB = dataToCanvasY(br.valV1, area, bounds);
      rx0 = Math.min(px0, px1);
      rx1 = Math.max(px0, px1);
      ry0 = Math.min(pyA, pyB);
      ry1 = Math.max(pyA, pyB);
      side = floatingPill
        ? "both"
        : br.isOuterTip
          ? tipPos
            ? "top"
            : "bottom"
          : "none";
    } else {
      const pxA = dataToCanvasX(br.valV0, area, bounds);
      const pxB = dataToCanvasX(br.valV1, area, bounds);
      const py0 = dataToCanvasY(br.catC0, area, bounds);
      const py1 = dataToCanvasY(br.catC1, area, bounds);
      rx0 = Math.min(pxA, pxB);
      rx1 = Math.max(pxA, pxB);
      ry0 = Math.min(py0, py1);
      ry1 = Math.max(py0, py1);
      side = floatingPill
        ? "both"
        : br.isOuterTip
          ? tipPos
            ? "right"
            : "left"
          : "none";
    }

    if (rx1 - rx0 >= 0.6 && ry1 - ry0 >= 0.6) {
      traceTipRoundedRect(ctx, rx0, ry0, rx1, ry1, cell.bar_radius, side);
      if (cell.gradient) {
        const grad =
          cell.orientation === "v"
            ? ctx.createLinearGradient(0, tipPos ? ry1 : ry0, 0, tipPos ? ry0 : ry1)
            : ctx.createLinearGradient(tipPos ? rx0 : rx1, 0, tipPos ? rx1 : rx0, 0);
        grad.addColorStop(
          0,
          rgbaString(mixHexColor(br.color, "#090d16", 0.36), br.alpha * 0.88),
        );
        grad.addColorStop(0.62, rgbaString(br.color, br.alpha));
        grad.addColorStop(
          1,
          rgbaString(mixHexColor(br.color, "#ffffff", 0.25), Math.min(1, br.alpha + 0.05)),
        );
        ctx.fillStyle = grad;
      } else {
        ctx.fillStyle = rgbaString(br.color, br.alpha);
      }
      ctx.fill();
      ctx.lineWidth = 1;
      ctx.strokeStyle = rimCol;
      ctx.stroke();
    }

    if (br.isOuterTip && (br.icon || cell.show_values)) {
      if (cell.orientation === "v") {
        const cxT = 0.5 * (rx0 + rx1);
        const tipY = tipPos ? ry0 : ry1;
        const dirY = tipPos ? -1 : 1;
        const icR = Math.min(13 * rScale, Math.max(7 * rScale, (rx1 - rx0) * 0.34));
        let curOff = 5 * rScale;
        if (br.icon) {
          drawIconCanvas(
            ctx,
            br.icon,
            cxT,
            tipY + dirY * (curOff + icR * 1.15),
            icR,
            br.color,
            1.0,
            true,
            dpr,
          );
          curOff += icR * 2.35 + 4 * rScale;
        }
        if (cell.show_values) {
          const vStr = formatCanvasBarTipValue(br, cell.precision, cell.unit);
          const vy = Math.max(
            area.y + 7,
            Math.min(area.y + area.height - 7, tipY + dirY * (curOff + 6 * rScale)),
          );
          ctx.font = `700 ${valFontPx}px ${font}`;
          ctx.fillStyle = txtCol;
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(vStr, cxT, vy);
        }
      } else {
        const cyT = 0.5 * (ry0 + ry1);
        const tipX = tipPos ? rx1 : rx0;
        const dirX = tipPos ? 1 : -1;
        const icR = Math.min(11.5 * rScale, Math.max(6.5 * rScale, (ry1 - ry0) * 0.38));
        let curOff = 5 * rScale;
        if (br.icon) {
          drawIconCanvas(
            ctx,
            br.icon,
            tipX + dirX * (curOff + icR * 1.15),
            cyT,
            icR,
            br.color,
            1.0,
            true,
            dpr,
          );
          curOff += icR * 2.35 + 5 * rScale;
        }
        if (cell.show_values) {
          const vStr = formatCanvasBarTipValue(br, cell.precision, cell.unit);
          ctx.font = `700 ${valFontPx}px ${font}`;
          const tw = ctx.measureText(vStr).width;
          let vx = tipX + dirX * curOff;
          if (dirX > 0 && vx + tw > area.x + area.width - 3) {
            vx = Math.max(area.x + 3, area.x + area.width - tw - 3);
          }
          ctx.fillStyle = txtCol;
          ctx.textAlign = dirX > 0 ? "left" : "right";
          ctx.textBaseline = "middle";
          ctx.fillText(vStr, vx, cyT);
        }
      }
    }
  }

  ctx.restore();
}

function renderBarHoverTooltip(
  ctx: CanvasRenderingContext2D,
  cell: BarCellSpec,
  placed: PlacedCanvasBar[],
  layout: Axis2DLayout,
  pointerWorld: { x: number; y: number } | null,
  cs: ResolvedCellStyle,
  alpha: number,
): void {
  const { area, bounds } = layout;
  if (alpha <= 0.01 || placed.length === 0 || !pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }

  const nCats = Math.max(1, cell.categories.length);
  const slotPxSpan =
    (cell.orientation === "v" ? area.width : area.height) / nCats;

  const catBars = resolveStickyHoverTarget<string, PlacedCanvasBar[]>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      if (
        wx < area.x ||
        wx > area.x + area.width ||
        wy < area.y ||
        wy > area.y + area.height
      ) {
        return null;
      }
      let bestCat: string | null = null;
      let bestDist = Math.max(28, slotPxSpan * 0.65);
      for (const b of placed) {
        const midSlot = 0.5 * (b.catC0 + b.catC1);
        const pos =
          cell.orientation === "v"
            ? dataToCanvasX(midSlot, area, bounds)
            : dataToCanvasY(midSlot, area, bounds);
        const d = Math.abs(pos - (cell.orientation === "v" ? wx : wy));
        if (d < bestDist) {
          bestDist = d;
          bestCat = b.category;
        }
      }
      if (!bestCat) return null;
      return {
        id: bestCat,
        target: placed.filter((b) => b.category === bestCat),
      };
    },
    (catName) => {
      const m = placed.filter((b) => b.category === catName);
      return m.length > 0 ? m : null;
    },
  );
  if (!catBars || catBars.length === 0) return;

  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  ctx.save();
  ctx.globalAlpha = alpha;

  const minC = Math.min(...catBars.map((b) => b.catC0)) - 0.08;
  const maxC = Math.max(...catBars.map((b) => b.catC1)) + 0.08;
  const tipBar = catBars[catBars.length - 1]!;
  let anchorX: number;
  let anchorY: number;

  // Subtle highlight band following the tracked category slot (even during Bar Chart Race!)
  if (cell.orientation === "v") {
    const sx0 = dataToCanvasX(minC, area, bounds);
    const sx1 = dataToCanvasX(maxC, area, bounds);
    ctx.fillStyle = "rgba(248, 250, 252, 0.05)";
    ctx.fillRect(Math.min(sx0, sx1), area.y, Math.abs(sx1 - sx0), area.height);
    anchorX = 0.5 * (sx0 + sx1);
    anchorY = dataToCanvasY(tipBar.valV1, area, bounds);
  } else {
    const sy0 = dataToCanvasY(minC, area, bounds);
    const sy1 = dataToCanvasY(maxC, area, bounds);
    ctx.fillStyle = "rgba(248, 250, 252, 0.05)";
    ctx.fillRect(area.x, Math.min(sy0, sy1), area.width, Math.abs(sy1 - sy0));
    anchorX = dataToCanvasX(tipBar.valV1, area, bounds);
    anchorY = 0.5 * (sy0 + sy1);
  }

  const header = tipBar.category;
  const lines = catBars.map((b) => {
    const disp = formatCanvasBarTipValue(b, cell.precision, cell.unit);
    const rawSuffix =
      cell.mode === "percent"
        ? ` (${formatNumberValue(b.rawValue, cell.precision)})`
        : "";
    const pref = b.seriesLabel ? `${b.seriesLabel}: ` : "";
    const srLink = cell.series[b.seriesIndex]?.links?.[b.catIndex];
    const linkHint = srLink
      ? ` · ${srLink.length > 28 ? srLink.slice(0, 25) + "..." : srLink}`
      : "";
    return { color: b.color, text: `${pref}${disp}${rawSuffix}${linkHint}` };
  });

  ctx.font = `600 11.5px ${font}`;
  let maxW = ctx.measureText(header).width;
  for (const l of lines) {
    const w = ctx.measureText(`■ ${l.text}`).width;
    if (w > maxW) maxW = w;
  }

  const rowH = 18;
  const boxW = maxW + 24;
  const boxH = (lines.length + 1) * rowH + 10;
  let bx = anchorX + 14;
  let by = anchorY - boxH * 0.5;
  if (bx + boxW > area.x + area.width) bx = anchorX - boxW - 14;
  if (bx < area.x + 4) bx = area.x + 4;
  if (by < area.y + 4) by = area.y + 4;
  if (by + boxH > area.y + area.height - 4) by = area.y + area.height - boxH - 4;

  ctx.beginPath();
  addRoundedRectSubpath(ctx, bx, by, boxW, boxH, 8);
  ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = rgbaString(catBars[0]!.color, 0.75);
  ctx.stroke();

  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.font = `700 11.5px ${font}`;
  ctx.fillStyle = "#f8fafc";
  ctx.fillText(header, bx + 10, by + 5 + 0.5 * rowH);

  ctx.font = `600 11.5px ${font}`;
  lines.forEach((l, idx) => {
    const ry = by + 5 + (idx + 1.5) * rowH;
    ctx.fillStyle = l.color;
    ctx.fillText("■", bx + 10, ry);
    const gw = ctx.measureText("■ ").width;
    ctx.fillStyle = "#e2e8f0";
    ctx.fillText(l.text, bx + 10 + gw, ry);
  });

  ctx.restore();
}

/**
 * Level-3 unified `Bar` chart renderer (`orientation='v' | 'h'`, `grouped | stacked | percent`) with offscreen caching.
 */
function registerBarDataLinks(
  cell: BarCellSpec,
  placed: PlacedCanvasBar[],
  layout: Axis2DLayout,
): void {
  clearCellDataLinkHitBoxes(cell.id);
  const { area, bounds } = layout;
  for (const b of placed) {
    const sr = cell.series[b.seriesIndex];
    const url = sr?.links?.[b.catIndex];
    if (!url) continue;
    let x0: number;
    let x1: number;
    let y0: number;
    let y1: number;
    if (cell.orientation === "v") {
      x0 = dataToCanvasX(b.catC0, area, bounds);
      x1 = dataToCanvasX(b.catC1, area, bounds);
      y0 = dataToCanvasY(Math.max(b.valV0, b.valV1), area, bounds);
      y1 = dataToCanvasY(Math.min(b.valV0, b.valV1), area, bounds);
    } else {
      x0 = dataToCanvasX(Math.min(b.valV0, b.valV1), area, bounds);
      x1 = dataToCanvasX(Math.max(b.valV0, b.valV1), area, bounds);
      y0 = dataToCanvasY(b.catC1, area, bounds);
      y1 = dataToCanvasY(b.catC0, area, bounds);
    }
    registerDataLinkHitBox(
      cell.id,
      `bar:${b.seriesIndex}:${b.catIndex}`,
      url,
      Math.min(x0, x1),
      Math.min(y0, y1),
      Math.max(6, Math.abs(x1 - x0)),
      Math.max(6, Math.abs(y1 - y0)),
    );
  }
}

export function renderBarChart(
  ctx: CanvasRenderingContext2D,
  cell: BarCellSpec,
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
  const rScale = Math.sqrt(computeCardUiScale(rect.width, rect.height));

  // Sync live Table-linked bar categories & values
  if (cell.source_table_id && cell.series.length > 0) {
    const colCat = getLiveTableColumn(cell.source_table_id, cell.source_x_col);
    const colVal = getLiveTableColumn(cell.source_table_id, cell.source_y_col);
    if (colCat && colVal) {
      const n = Math.min(colCat.length, colVal.length);
      const cats: string[] = [];
      const vals: number[] = [];
      for (let i = 0; i < n; i++) {
        const v = Number(colVal[i]);
        cats.push(String(colCat[i] ?? `#${i + 1}`));
        vals.push(Number.isFinite(v) ? v : 0);
      }
      cell.categories = cats;
      const sr0 = cell.series[0]!;
      sr0.values = vals;
      sr0.bases = vals.map(() => 0);
      sr0.totals = vals.map(() => false);
      sr0.colors = vals.map(() => sr0.color);
      sr0.icons = vals.map(() => sr0.icon);
    }
  }

  const bounds = computeBarBounds(cell);
  const icLookup: Record<string, IconSpec> = {
    ...(cell.icons ?? {}),
    ...(iconsMap ?? {}),
  };

  if (cacheEntry) {
    const pad = 2;
    const pw = Math.max(4, Math.ceil((rect.width + pad * 2) * dpr));
    const ph = Math.max(4, Math.ceil((rect.height + pad * 2) * dpr));
    const hStep = Math.round(rawHoverProgress * 40);
    const bKey = `${bounds.xMin.toPrecision(6)},${bounds.xMax.toPrecision(6)},${bounds.yMin.toPrecision(6)},${bounds.yMax.toPrecision(6)}`;
    const icGen = getIconGeneration();

    if (!cell.dynamic) {
      const valSig = cell.series
        .map((s) => `${s.values.length}:${s.values[0] ?? 0}:${s.values[s.values.length - 1] ?? 0}`)
        .join("|");
      const key = `barStatic|${pw}x${ph}|${dpr}|${hStep}|${bKey}|${cell.orientation}|${cell.mode}|${cell.sort}|${cell.track}|${cell.gradient}|${icGen}|${cell.thresholds.length}|${valSig}`;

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
          const localLayout = computeBarLayout(
            cctx,
            localRect,
            cell,
            cs,
            bounds,
            icLookup,
          );
          renderAxis2DHeaderAndLegend(
            cctx,
            localRect,
            cs,
            localLayout,
            cell.label,
            false,
            playing,
          );
          renderBarScaffold(cctx, cell, localLayout, cs);
          renderAxis2DThresholdFills(
            cctx,
            localLayout.area,
            bounds,
            cell.thresholds,
          );
          const placedLocal = computePlacedCanvasBars(cell, cs, icLookup);
          drawBarsIntoArea(cctx, cell, placedLocal, localLayout, cs, rScale, dpr);
          renderAxis2DThresholdOverlays(
            cctx,
            localLayout.area,
            bounds,
            cell.thresholds,
            cs,
            rScale,
          );

          const worldArea = {
            x: rect.x + (localLayout.area.x - pad),
            y: rect.y + (localLayout.area.y - pad),
            width: localLayout.area.width,
            height: localLayout.area.height,
          };
          cacheEntry.plotMeta = {
            layout: { ...localLayout, area: worldArea, bounds },
          };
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
      if (cacheEntry.plotMeta) {
        const wLayout = cacheEntry.plotMeta.layout;
        const placedWorld = computePlacedCanvasBars(cell, cs, icLookup);
        registerBarDataLinks(cell, placedWorld, wLayout);
        if (eased > 0.01 && pointerWorld) {
          renderBarHoverTooltip(
            ctx,
            cell,
            placedWorld,
            wLayout,
            pointerWorld,
            cs,
            eased,
          );
        } else {
          clearStickyHoverTarget(cell.id);
        }
      } else {
        clearStickyHoverTarget(cell.id);
      }
      return;
    }

    // Dynamic Bar: cache card surface + header + axes + threshold fill; glide sorted race or switch() morph bars & labels at 60 FPS!
    const isMorphSlots = cell.series.some(
      (s) => Array.isArray(s.slots) && s.slots.length > 0,
    );
    const isRace = Boolean(cell.sort);
    const isDynamicCats = isRace || isMorphSlots;
    const catKey = isDynamicCats
      ? [...cell.categories].sort().join(",")
      : cell.categories.join(",");
    const key = `barDyn|${pw}x${ph}|${dpr}|${hStep}|${playing}|${bKey}|${cell.orientation}|${cell.mode}|${cell.sort}|${isMorphSlots}|${catKey}|${cell.thresholds.length}`;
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
        const localLayout = computeBarLayout(
          cctx,
          localRect,
          cell,
          cs,
          bounds,
          icLookup,
        );
        renderAxis2DHeaderAndLegend(
          cctx,
          localRect,
          cs,
          localLayout,
          cell.label,
          true,
          playing,
        );
        renderBarScaffold(cctx, cell, localLayout, cs, isDynamicCats);
        renderAxis2DThresholdFills(
          cctx,
          localLayout.area,
          bounds,
          cell.thresholds,
        );
        const worldArea = {
          x: rect.x + (localLayout.area.x - pad),
          y: rect.y + (localLayout.area.y - pad),
          width: localLayout.area.width,
          height: localLayout.area.height,
        };
        cacheEntry.plotMeta = {
          layout: { ...localLayout, area: worldArea, bounds },
        };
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
    if (cacheEntry.plotMeta) {
      const wLayout = cacheEntry.plotMeta.layout;
      const raceSlots =
        isRace && !isMorphSlots
          ? stepBarRaceSlots(
              cell.id,
              cell.categories,
              cell.orientation,
              typeof performance !== "undefined" ? performance.now() : Date.now(),
            ).slots
          : undefined;
      if (isDynamicCats) {
        renderBarCategoryLabels(ctx, cell, wLayout, cs, raceSlots);
      }
      const placedDyn = computePlacedCanvasBars(cell, cs, icLookup, raceSlots);
      drawBarsIntoArea(ctx, cell, placedDyn, wLayout, cs, rScale, dpr);
      renderAxis2DThresholdOverlays(
        ctx,
        wLayout.area,
        wLayout.bounds,
        cell.thresholds,
        cs,
        rScale,
      );
      if (eased > 0.01 && pointerWorld) {
        renderBarHoverTooltip(
          ctx,
          cell,
          placedDyn,
          wLayout,
          pointerWorld,
          cs,
          eased,
        );
      } else {
        clearStickyHoverTarget(cell.id);
      }
    }
    return;
  }

  renderCardSurfaceAndFrame(ctx, rect, cs, rawHoverProgress);
  const layout = computeBarLayout(ctx, rect, cell, cs, bounds, icLookup);
  renderAxis2DHeaderAndLegend(
    ctx,
    rect,
    cs,
    layout,
    cell.label,
    cell.dynamic,
    playing,
  );
  renderBarScaffold(ctx, cell, layout, cs);
  renderAxis2DThresholdFills(ctx, layout.area, bounds, cell.thresholds);
  const placed = computePlacedCanvasBars(cell, cs, icLookup);
  drawBarsIntoArea(ctx, cell, placed, layout, cs, rScale, dpr);
  renderAxis2DThresholdOverlays(
    ctx,
    layout.area,
    bounds,
    cell.thresholds,
    cs,
    rScale,
  );

  if (eased > 0.01 && pointerWorld) {
    renderBarHoverTooltip(ctx, cell, placed, layout, pointerWorld, cs, eased);
  } else {
    clearStickyHoverTarget(cell.id);
  }
}
