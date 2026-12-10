import { drawIconCanvas, getIconGeneration } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  normalizeLegendPosition,
  type IconSpec,
  type ScatterMarkerShape,
  type StemCellSpec,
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
import { stepBarRaceSlots } from "./bar";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
} from "./base";
import { traceMarkerShapePath } from "./scatter";

function asShape(m: string): ScatterMarkerShape {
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

export function computeStemBounds(cell: StemCellSpec): AxisBounds {
  const orient = cell.orientation;
  const baseline = cell.baseline;
  const cats = cell.categories;
  const hasIcons = cell.series.some(
    (s) =>
      s.marker.startsWith("icon_") ||
      s.markers.some((m) => m.startsWith("icon_")),
  );
  const headroom = hasIcons || cell.show_values ? 0.22 : 0.13;

  let valMin = baseline;
  let valMax = baseline;
  const posVals: number[] = [];

  for (const sr of cell.series) {
    for (const v of sr.y) {
      if (Number.isFinite(v)) {
        if (v < valMin) valMin = v;
        if (v > valMax) valMax = v;
      }
    }
    for (const xv of sr.x) {
      if (Number.isFinite(xv)) posVals.push(xv);
    }
  }

  for (const th of cell.thresholds) {
    for (const [hx, hy] of th.bound_hints) {
      const hv = orient === "h" ? hx : hy;
      if (typeof hv === "number" && Number.isFinite(hv)) {
        if (hv < valMin) valMin = hv;
        if (hv > valMax) valMax = hv;
      }
    }
  }

  const spanV = valMax - valMin || 1;
  const autoVHi =
    valMax > baseline
      ? valMax + spanV * headroom
      : valMin === baseline
        ? baseline + 1
        : baseline + spanV * 0.06;
  const autoVLo =
    valMin < baseline
      ? valMin - spanV * headroom
      : valMax > baseline
        ? baseline - spanV * 0.04
        : baseline;

  let autoPLo: number;
  let autoPHi: number;
  if (cats !== null) {
    const nCats = Math.max(1, cats.length);
    autoPLo = -0.6;
    autoPHi = nCats - 0.4;
  } else if (posVals.length > 0) {
    const pMin = Math.min(...posVals);
    const pMax = Math.max(...posVals);
    const pSpan = pMax - pMin || 1;
    autoPLo = pMin - pSpan * 0.07;
    autoPHi = pMax + pSpan * 0.07;
  } else {
    autoPLo = 0;
    autoPHi = 1;
  }

  const effXMin = cell.xmin ?? (cell.xlim ? cell.xlim[0] : null);
  const effXMax = cell.xmax ?? (cell.xlim ? cell.xlim[1] : null);
  const effYMin = cell.ymin ?? (cell.ylim ? cell.ylim[0] : null);
  const effYMax = cell.ymax ?? (cell.ylim ? cell.ylim[1] : null);

  let xMin = orient === "v" ? (effXMin ?? autoPLo) : (effXMin ?? autoVLo);
  let xMax = orient === "v" ? (effXMax ?? autoPHi) : (effXMax ?? autoVHi);
  let yMin = orient === "v" ? (effYMin ?? autoVLo) : (effYMin ?? autoPLo);
  let yMax = orient === "v" ? (effYMax ?? autoVHi) : (effYMax ?? autoPHi);
  if (xMin >= xMax) xMax = xMin + 1;
  if (yMin >= yMax) yMax = yMin + 1;
  return { xMin, xMax, yMin, yMax };
}

function computeStemLayout(
  ctx: CanvasRenderingContext2D,
  rect: GridRect,
  cell: StemCellSpec,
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
      markerShape: sr.marker.startsWith("icon_") ? undefined : asShape(sr.marker),
      markerIcon: sr.marker.startsWith("icon_") ? icLookup[sr.marker] : undefined,
      linestyle: sr.linestyle,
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
  if (cell.orientation === "h" && cell.categories !== null) {
    ctx.font = `600 ${catFontPx}px ${font}`;
    for (const cat of cell.categories) {
      const w = ctx.measureText(cat).width;
      if (w > maxLeftW) maxLeftW = w;
    }
    maxLeftW = Math.min(rect.width * 0.34, maxLeftW);
  } else {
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
  }

  const leftPad = hasYLabel
    ? Math.max(58 * s, 38 * s + maxLeftW)
    : Math.max(44 * s, 20 * s + maxLeftW);
  const estAreaW = Math.max(40, rect.width - leftPad - 22 * s);

  let xTicks: number[] = [];
  let halfLastXW = 0;
  if (!(cell.orientation === "v" && cell.categories !== null)) {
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

function renderStemCategoryLabels(
  ctx: CanvasRenderingContext2D,
  cell: StemCellSpec,
  layout: Axis2DLayout,
  cs: ResolvedCellStyle,
  slotMap?: Map<string, number>,
): void {
  const cats = cell.categories;
  if (!cats || cats.length === 0) return;
  const { area, bounds, maxYTickWidth, effFontScale: s } = layout;
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const catFontPx = Math.max(10, Math.round(11.5 * s));
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  const nCats = cats.length;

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
    cats.forEach((cLbl, cIdx) => {
      if (!slotMap && cIdx % catStride !== 0) return;
      const px = dataToCanvasX(slotMap?.get(cLbl) ?? cIdx, area, bounds);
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
    cats.forEach((cLbl, cIdx) => {
      if (!slotMap && cIdx % catStride !== 0) return;
      const py = dataToCanvasY(
        slotMap?.get(cLbl) ?? nCats - 1 - cIdx,
        area,
        bounds,
      );
      const fit = truncateCanvasText(ctx, cLbl, maxYTickWidth + 4 * s);
      ctx.fillText(fit, area.x - 8 * s, py);
    });
  }
  ctx.restore();
}

function renderStemScaffold(
  ctx: CanvasRenderingContext2D,
  cell: StemCellSpec,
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

  if (!(cell.orientation === "h" && cell.categories !== null)) {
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
  }

  if (!(cell.orientation === "v" && cell.categories !== null)) {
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

  if (cell.categories !== null && !skipCategoryLabels) {
    renderStemCategoryLabels(ctx, cell, layout, cs);
  }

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

interface PlacedStemHead {
  seriesIndex: number;
  pointIndex: number;
  category: string | null;
  seriesLabel: string;
  posLabel: string;
  value: number;
  cx: number;
  cy: number;
  color: string;
}

function drawStemsIntoArea(
  ctx: CanvasRenderingContext2D,
  cell: StemCellSpec,
  layout: Axis2DLayout,
  cs: ResolvedCellStyle,
  icLookup: Record<string, IconSpec>,
  rScale: number,
  dpr = 1,
  slotMap?: Map<string, number>,
): PlacedStemHead[] {
  const { area, bounds, effFontScale: s } = layout;
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const valFontPx = Math.max(9, Math.round(10.5 * s));
  const txtCol = rgbaString(isRev ? cs.reverse_ink : cs.text, 0.95);
  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const rimCol = isRev ? "rgba(255,255,255,0.45)" : "rgba(9,13,22,0.55)";
  const cats = cell.categories;
  const nCats = cats ? cats.length : 0;
  const heads: PlacedStemHead[] = [];

  ctx.save();
  ctx.beginPath();
  ctx.rect(
    Math.floor(area.x),
    Math.floor(area.y),
    Math.ceil(area.width),
    Math.ceil(area.height),
  );
  ctx.clip();

  // Prominent reference baseline
  ctx.beginPath();
  ctx.strokeStyle = rgbaString(inkBase, 0.62);
  ctx.lineWidth = 1.8;
  if (cell.orientation === "v") {
    const by = dataToCanvasY(cell.baseline, area, bounds);
    ctx.moveTo(area.x, by);
    ctx.lineTo(area.x + area.width, by);
  } else {
    const bx = dataToCanvasX(cell.baseline, area, bounds);
    ctx.moveTo(bx, area.y);
    ctx.lineTo(bx, area.y + area.height);
  }
  ctx.stroke();

  cell.series.forEach((sr, sIdx) => {
    const vis = getLegendItemVisibility(cell.id, sr.label);
    if (vis <= 0.01) return;
    const fallbackCol =
      isRev && sIdx === 0 && !sr.color
        ? cs.reverse_ink
        : pickSeriesColor(sr.color, sIdx, cs.accent);

    // Pass 1: Stems
    ctx.save();
    ctx.lineWidth = sr.linewidth;
    ctx.lineCap = "round";
    if (sr.linestyle === "dashed") {
      ctx.setLineDash([sr.linewidth * 3.2, sr.linewidth * 2.2]);
    } else if (sr.linestyle === "dotted") {
      ctx.setLineDash([sr.linewidth * 0.9, sr.linewidth * 2.1]);
    } else {
      ctx.setLineDash([]);
    }

    for (let i = 0; i < sr.y.length; i++) {
      const rawYv = sr.y[i]!;
      const xv = sr.x[i] ?? i;
      if (!Number.isFinite(rawYv) || !Number.isFinite(xv)) continue;
      // Retract stems smoothly toward baseline
      const yv = cell.baseline + (rawYv - cell.baseline) * vis;
      const col = sr.colors[i] ?? fallbackCol;
      ctx.strokeStyle = rgbaString(col, sr.alpha * 0.9 * (0.2 + 0.8 * vis));
      ctx.beginPath();
      if (cell.orientation === "v") {
        const slotX =
          cats && cats[i] !== undefined
            ? (slotMap?.get(cats[i]!) ?? xv)
            : xv;
        const px = dataToCanvasX(slotX, area, bounds);
        ctx.moveTo(px, dataToCanvasY(cell.baseline, area, bounds));
        ctx.lineTo(px, dataToCanvasY(yv, area, bounds));
      } else {
        const slotY =
          cats && cats[i] !== undefined
            ? (slotMap?.get(cats[i]!) ?? nCats - 1 - Math.round(xv))
            : xv;
        const py = dataToCanvasY(slotY, area, bounds);
        ctx.moveTo(dataToCanvasX(cell.baseline, area, bounds), py);
        ctx.lineTo(dataToCanvasX(yv, area, bounds), py);
      }
      ctx.stroke();
    }
    ctx.restore();

    // Pass 2: Marker / Icon heads + value labels
    for (let i = 0; i < sr.y.length; i++) {
      const rawYv = sr.y[i]!;
      const xv = sr.x[i] ?? i;
      if (!Number.isFinite(rawYv) || !Number.isFinite(xv)) continue;
      const yv = cell.baseline + (rawYv - cell.baseline) * vis;
      const col = sr.colors[i] ?? fallbackCol;
      const rad = Math.max(0.5, (sr.sizes[i] ?? 7) * rScale * vis);
      const mk = sr.markers[i] ?? sr.marker;

      let cx: number;
      let cy: number;
      let posLbl: string;
      if (cell.orientation === "v") {
        const slotX =
          cats && cats[i] !== undefined
            ? (slotMap?.get(cats[i]!) ?? xv)
            : xv;
        cx = dataToCanvasX(slotX, area, bounds);
        cy = dataToCanvasY(yv, area, bounds);
        posLbl = cats?.[i] ?? formatTickNumber(xv);
      } else {
        const slotY =
          cats && cats[i] !== undefined
            ? (slotMap?.get(cats[i]!) ?? nCats - 1 - Math.round(xv))
            : xv;
        cx = dataToCanvasX(yv, area, bounds);
        cy = dataToCanvasY(slotY, area, bounds);
        posLbl = cats?.[i] ?? formatTickNumber(xv);
      }

      if (mk.startsWith("icon_") && icLookup[mk]) {
        drawIconCanvas(ctx, icLookup[mk]!, cx, cy, rad, col, sr.alpha, true, dpr);
      } else {
        traceMarkerShapePath(ctx, cx, cy, rad, asShape(mk));
        ctx.fillStyle = rgbaString(col, sr.alpha);
        ctx.fill();
        ctx.lineWidth = 1.1;
        ctx.strokeStyle = rimCol;
        ctx.stroke();
      }

      if (cell.show_values) {
        const vStr = `${formatNumberValue(yv, cell.precision)}${cell.unit}`;
        ctx.font = `700 ${valFontPx}px ${font}`;
        ctx.fillStyle = txtCol;
        if (cell.orientation === "v") {
          const dirY = yv >= cell.baseline ? -1 : 1;
          const vy = Math.max(
            area.y + 7,
            Math.min(area.y + area.height - 7, cy + dirY * (rad + 9 * rScale)),
          );
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(vStr, cx, vy);
        } else {
          const dirX = yv >= cell.baseline ? 1 : -1;
          const tw = ctx.measureText(vStr).width;
          let vx = cx + dirX * (rad + 5 * rScale);
          if (dirX > 0 && vx + tw > area.x + area.width - 3) {
            vx = Math.max(area.x + 3, area.x + area.width - tw - 3);
          } else if (dirX < 0 && vx - tw < area.x + 3) {
            vx = Math.min(area.x + area.width - 3, area.x + tw + 3);
          }
          ctx.textAlign = dirX > 0 ? "left" : "right";
          ctx.textBaseline = "middle";
          ctx.fillText(vStr, vx, cy);
        }
      }

      heads.push({
        seriesIndex: sIdx,
        pointIndex: i,
        category: cats?.[i] ?? null,
        seriesLabel: sr.label,
        posLabel: posLbl,
        value: yv,
        cx,
        cy,
        color: col,
      });
    }
  });

  ctx.restore();
  return heads;
}

function renderStemHoverTooltip(
  ctx: CanvasRenderingContext2D,
  cell: StemCellSpec,
  heads: PlacedStemHead[],
  layout: Axis2DLayout,
  pointerWorld: { x: number; y: number } | null,
  cs: ResolvedCellStyle,
  alpha: number,
): void {
  const { area } = layout;
  if (alpha <= 0.01 || heads.length === 0 || !pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }

  const best = resolveStickyHoverTarget<
    { s: number; p: number; cat: string | null },
    PlacedStemHead
  >(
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
      let near: PlacedStemHead | null = null;
      let bestD2 = 44 * 44;
      for (const h of heads) {
        const d2 = (h.cx - wx) ** 2 + (h.cy - wy) ** 2;
        if (d2 < bestD2) {
          bestD2 = d2;
          near = h;
        }
      }
      return near
        ? {
            id: { s: near.seriesIndex, p: near.pointIndex, cat: near.category },
            target: near,
          }
        : null;
    },
    (id) => {
      for (const h of heads) {
        if (
          h.seriesIndex === id.s &&
          (id.cat !== null ? h.category === id.cat : h.pointIndex === id.p)
        ) {
          return h;
        }
      }
      return null;
    },
  );
  if (!best) return;

  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  ctx.save();
  ctx.globalAlpha = alpha;

  ctx.beginPath();
  ctx.arc(best.cx, best.cy, 11, 0, Math.PI * 2);
  ctx.fillStyle = rgbaString(best.color, 0.2);
  ctx.fill();

  const valStr = `${formatNumberValue(best.value, cell.precision)}${cell.unit}`;
  const pref = best.seriesLabel ? `${best.seriesLabel}: ` : "";
  const line = `${pref}${valStr}`;

  ctx.font = `600 11.5px ${font}`;
  const boxW = Math.max(ctx.measureText(best.posLabel).width, ctx.measureText(`● ${line}`).width) + 24;
  const boxH = 46;
  let bx = best.cx + 14;
  let by = best.cy - boxH * 0.5;
  if (bx + boxW > area.x + area.width) bx = best.cx - boxW - 14;
  if (by < area.y + 4) by = area.y + 4;
  if (by + boxH > area.y + area.height - 4) by = area.y + area.height - boxH - 4;

  ctx.beginPath();
  addRoundedRectSubpath(ctx, bx, by, boxW, boxH, 8);
  ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = rgbaString(best.color, 0.78);
  ctx.stroke();

  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.font = `700 11.5px ${font}`;
  ctx.fillStyle = "#f8fafc";
  ctx.fillText(best.posLabel, bx + 10, by + 14);

  ctx.font = `600 11.5px ${font}`;
  ctx.fillStyle = best.color;
  ctx.fillText("●", bx + 10, by + 32);
  ctx.fillStyle = "#e2e8f0";
  ctx.fillText(line, bx + 10 + ctx.measureText("● ").width, by + 32);
  ctx.restore();
}

export function renderStemChart(
  ctx: CanvasRenderingContext2D,
  cell: StemCellSpec,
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
  const bounds = computeStemBounds(cell);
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
        .map((s) => `${s.y.length}:${s.y[0] ?? 0}:${s.y[s.y.length - 1] ?? 0}`)
        .join("|");
      const key = `stemStatic|${pw}x${ph}|${dpr}|${hStep}|${bKey}|${cell.orientation}|${cell.baseline}|${cell.sort}|${icGen}|${valSig}`;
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
          const localLayout = computeStemLayout(cctx, localRect, cell, cs, bounds, icLookup);
          renderAxis2DHeaderAndLegend(cctx, localRect, cs, localLayout, cell.label, false, playing);
          renderStemScaffold(cctx, cell, localLayout, cs);
          renderAxis2DThresholdFills(cctx, localLayout.area, bounds, cell.thresholds);
          drawStemsIntoArea(cctx, cell, localLayout, cs, icLookup, rScale, dpr);
          renderAxis2DThresholdOverlays(cctx, localLayout.area, bounds, cell.thresholds, cs, rScale);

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
        const wLayout = cacheEntry.plotMeta.layout;
        const heads = cell.series.flatMap((sr, sIdx) => {
          const fallbackCol = pickSeriesColor(sr.color, sIdx, cs.accent);
          const cats = cell.categories;
          const nCats = cats ? cats.length : 0;
          return sr.y.map((yv, i) => {
            const xv = sr.x[i] ?? i;
            const cx =
              cell.orientation === "v"
                ? dataToCanvasX(xv, wLayout.area, wLayout.bounds)
                : dataToCanvasX(yv, wLayout.area, wLayout.bounds);
            const cy =
              cell.orientation === "v"
                ? dataToCanvasY(yv, wLayout.area, wLayout.bounds)
                : dataToCanvasY(
                    cats ? nCats - 1 - Math.round(xv) : xv,
                    wLayout.area,
                    wLayout.bounds,
                  );
            return {
              seriesIndex: sIdx,
              pointIndex: i,
              category: cats?.[i] ?? null,
              seriesLabel: sr.label,
              posLabel: cats?.[i] ?? formatTickNumber(xv),
              value: yv,
              cx,
              cy,
              color: sr.colors[i] ?? fallbackCol,
            };
          });
        });
        renderStemHoverTooltip(ctx, cell, heads, wLayout, pointerWorld, cs, eased);
      } else {
        clearStickyHoverTarget(cell.id);
      }
      return;
    }

    const isRace = Boolean(cell.sort) && cell.categories !== null;
    const catKey = cell.categories
      ? isRace
        ? [...cell.categories].sort().join(",")
        : cell.categories.join(",")
      : "num";
    const key = `stemDyn|${pw}x${ph}|${dpr}|${hStep}|${playing}|${bKey}|${cell.orientation}|${cell.baseline}|${catKey}|${cell.thresholds.length}`;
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
        const localLayout = computeStemLayout(cctx, localRect, cell, cs, bounds, icLookup);
        renderAxis2DHeaderAndLegend(cctx, localRect, cs, localLayout, cell.label, true, playing);
        renderStemScaffold(cctx, cell, localLayout, cs, isRace);
        renderAxis2DThresholdFills(cctx, localLayout.area, bounds, cell.thresholds);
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
    if (cacheEntry.plotMeta) {
      const wLayout = cacheEntry.plotMeta.layout;
      const raceSlots =
        isRace && cell.categories
          ? stepBarRaceSlots(
              cell.id,
              cell.categories,
              cell.orientation,
              typeof performance !== "undefined" ? performance.now() : Date.now(),
            ).slots
          : undefined;
      if (isRace) {
        renderStemCategoryLabels(ctx, cell, wLayout, cs, raceSlots);
      }
      const heads = drawStemsIntoArea(ctx, cell, wLayout, cs, icLookup, rScale, dpr, raceSlots);
      renderAxis2DThresholdOverlays(ctx, wLayout.area, wLayout.bounds, cell.thresholds, cs, rScale);
      if (eased > 0.01 && pointerWorld) {
        renderStemHoverTooltip(ctx, cell, heads, wLayout, pointerWorld, cs, eased);
      } else {
        clearStickyHoverTarget(cell.id);
      }
    }
    return;
  }

  renderCardSurfaceAndFrame(ctx, rect, cs, rawHoverProgress);
  const layout = computeStemLayout(ctx, rect, cell, cs, bounds, icLookup);
  renderAxis2DHeaderAndLegend(ctx, rect, cs, layout, cell.label, cell.dynamic, playing);
  renderStemScaffold(ctx, cell, layout, cs);
  renderAxis2DThresholdFills(ctx, layout.area, bounds, cell.thresholds);
  const heads = drawStemsIntoArea(ctx, cell, layout, cs, icLookup, rScale, dpr);
  renderAxis2DThresholdOverlays(ctx, layout.area, bounds, cell.thresholds, cs, rScale);
  if (eased > 0.01 && pointerWorld) {
    renderStemHoverTooltip(ctx, cell, heads, layout, pointerWorld, cs, eased);
  } else {
    clearStickyHoverTarget(cell.id);
  }
}
