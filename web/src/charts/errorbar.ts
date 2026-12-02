import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  normalizeLegendPosition,
  type ErrorbarCellSpec,
  type IconSpec,
  type ScatterMarkerShape,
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
  truncateCanvasText,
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
import { traceMarkerShapePath } from "./scatter";

export function computeErrorbarBounds(cell: ErrorbarCellSpec): AxisBounds {
  const hasIcons = cell.series.some(
    (s) =>
      s.marker.startsWith("icon_") ||
      s.markers.some((m) => m.startsWith("icon_")),
  );

  let xLo = Infinity;
  let xHi = -Infinity;
  let yLo = Infinity;
  let yHi = -Infinity;

  for (const sr of cell.series) {
    const n = Math.min(sr.x.length, sr.y.length);
    for (let i = 0; i < n; i++) {
      const xv = sr.x[i]!;
      const yv = sr.y[i]!;
      if (!Number.isFinite(xv) || !Number.isFinite(yv)) continue;
      const exL = sr.xerr_lo[i] ?? 0;
      const exH = sr.xerr_hi[i] ?? 0;
      const eyL = sr.yerr_lo[i] ?? 0;
      const eyH = sr.yerr_hi[i] ?? 0;
      xLo = Math.min(xLo, xv - exL);
      xHi = Math.max(xHi, xv + exH);
      yLo = Math.min(yLo, yv - eyL);
      yHi = Math.max(yHi, yv + eyH);
    }
  }

  if (!Number.isFinite(xLo) || !Number.isFinite(xHi)) {
    xLo = 0;
    xHi = 1;
  } else if (xHi <= xLo) {
    xLo -= 0.5;
    xHi += 0.5;
  }
  if (!Number.isFinite(yLo) || !Number.isFinite(yHi)) {
    yLo = 0;
    yHi = 1;
  } else if (yHi <= yLo) {
    yLo -= 0.5;
    yHi += 0.5;
  }

  const padFrac = hasIcons ? 0.14 : 0.08;
  let xMin = cell.categories
    ? Math.min(-0.55, xLo - 0.3)
    : xLo - (xHi - xLo) * padFrac;
  let xMax = cell.categories
    ? Math.max(cell.categories.length - 0.45, xHi + 0.3)
    : xHi + (xHi - xLo) * padFrac;
  let yMin = yLo - (yHi - yLo) * padFrac;
  let yMax = yHi + (yHi - yLo) * padFrac;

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

interface PlacedErrPoint {
  sIdx: number;
  pIdx: number;
  seriesLabel: string;
  catLabel: string | null;
  x: number;
  y: number;
  exLo: number;
  exHi: number;
  eyLo: number;
  eyHi: number;
  cx: number;
  cy: number;
  color: string;
}

export function renderErrorbarChart(
  ctx: CanvasRenderingContext2D,
  cell: ErrorbarCellSpec,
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
  const bounds = computeErrorbarBounds(cell);

  const epsX = (bounds.xMax - bounds.xMin) * 1e-6;
  const epsY = (bounds.yMax - bounds.yMin) * 1e-6;
  const xTicks = computeAxisTicks(bounds.xMin, bounds.xMax, 5, cell.xstep).filter(
    (t) => t >= bounds.xMin - epsX && t <= bounds.xMax + epsX,
  );
  const yTicks = computeAxisTicks(bounds.yMin, bounds.yMax, 5, cell.ystep).filter(
    (t) => t >= bounds.yMin - epsY && t <= bounds.yMax + epsY,
  );

  const legendItems: LegendItemInput[] = [
    ...cell.series
      .filter((sr) => sr.label.trim().length > 0)
      .map((sr, idx) => ({
        label: sr.label,
        color: pickSeriesColor(sr.color, idx, cs.accent),
        linestyle:
          sr.linestyle === "dashed" || sr.linestyle === "dotted"
            ? sr.linestyle
            : ("solid" as const),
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
  const effLeg = legendItems.length > 0 ? normLeg : "none";
  const legendRows =
    effLeg !== "none"
      ? packLegendRows(ctx, legendItems, cs, rect.width - 40 * s, s)
      : [];
  const legendRowHeight = 18 * s;
  const legH = legendRows.length * legendRowHeight + (legendRows.length > 0 ? 6 * s : 0);

  ctx.save();
  const tickFontPx = Math.max(10, Math.round(11 * s));
  const catFontPx = Math.max(10, Math.round(11.5 * s));
  ctx.font = `500 ${tickFontPx}px ${font}`;
  let maxYtW = 22 * s;
  for (const yt of yTicks) {
    maxYtW = Math.max(maxYtW, ctx.measureText(formatTickNumber(yt)).width);
  }
  ctx.restore();

  const hasHeader = cell.label.trim().length > 0 || cell.dynamic;
  const topLegY0 = rect.y + (hasHeader ? 34 : 12) * s;
  const topPad = (hasHeader ? 34 : 12) * s + (effLeg === "top" ? legH : 4 * s);
  const axesBotH = (cell.xlabel ? 42 : 26) * s;
  const botPad = axesBotH + (effLeg === "bottom" ? legH : 0);
  const leftPad = maxYtW + (cell.ylabel ? 36 : 18) * s;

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
    maxYTickWidth: maxYtW,
    effFontScale: s,
    legendPosition: effLeg,
    legendRows,
    legendBaseY: effLeg === "top" ? topLegY0 : area.y + area.height + axesBotH,
    legendRowHeight,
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
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  ctx.save();
  if (cell.grid) {
    ctx.beginPath();
    ctx.strokeStyle = rgbaString(inkBase, 0.16);
    ctx.lineWidth = 1;
    if (!cell.categories) {
      for (const xt of xTicks) {
        const px = dataToCanvasX(xt, area, bounds);
        ctx.moveTo(px, area.y);
        ctx.lineTo(px, area.y + area.height);
      }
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
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const yt of yTicks) {
    ctx.fillText(formatTickNumber(yt), area.x - 8 * s, dataToCanvasY(yt, area, bounds));
  }

  if (cell.categories && cell.categories.length > 0) {
    ctx.font = `600 ${catFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, 0.92);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const slotW = area.width / cell.categories.length;
    const refXs = cell.series[0]?.x ?? [];
    cell.categories.forEach((cLbl, cIdx) => {
      const xv = refXs[cIdx] ?? cIdx;
      const fit = truncateCanvasText(ctx, cLbl, Math.max(28 * s, slotW - 6 * s));
      ctx.fillText(fit, dataToCanvasX(xv, area, bounds), area.y + area.height + 7 * s);
    });
  } else {
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (const xt of xTicks) {
      ctx.fillText(formatTickNumber(xt), dataToCanvasX(xt, area, bounds), area.y + area.height + 7 * s);
    }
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
  const placedPts: PlacedErrPoint[] = [];

  ctx.save();
  ctx.beginPath();
  ctx.rect(area.x, area.y, area.width, area.height);
  ctx.clip();

  cell.series.forEach((sr, sIdx) => {
    const sCol = pickSeriesColor(sr.color, sIdx, cs.accent);
    const n = Math.min(sr.x.length, sr.y.length);
    if (n === 0) return;

    // 1. Optional translucent confidence ribbon
    if (sr.band && n >= 2) {
      ctx.beginPath();
      for (let i = 0; i < n; i++) {
        const px = dataToCanvasX(sr.x[i]!, area, bounds);
        const py = dataToCanvasY(sr.y[i]! + (sr.yerr_hi[i] ?? 0), area, bounds);
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      for (let i = n - 1; i >= 0; i--) {
        const px = dataToCanvasX(sr.x[i]!, area, bounds);
        const py = dataToCanvasY(sr.y[i]! - (sr.yerr_lo[i] ?? 0), area, bounds);
        ctx.lineTo(px, py);
      }
      ctx.closePath();
      ctx.fillStyle = rgbaString(sCol, 0.16);
      ctx.fill();
    }

    // 2. Optional connecting line
    if (sr.linestyle !== "none" && n >= 2) {
      ctx.save();
      ctx.beginPath();
      if (sr.linestyle === "dashed") ctx.setLineDash([6, 4]);
      else if (sr.linestyle === "dotted") ctx.setLineDash([2, 3.5]);
      for (let i = 0; i < n; i++) {
        const px = dataToCanvasX(sr.x[i]!, area, bounds);
        const py = dataToCanvasY(sr.y[i]!, area, bounds);
        if (i === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      }
      ctx.strokeStyle = rgbaString(sCol, sr.alpha);
      ctx.lineWidth = sr.linewidth;
      ctx.stroke();
      ctx.restore();
    }

    // 3. Error bars + caps
    const capPx = sr.capsize * cardUi;
    for (let i = 0; i < n; i++) {
      const pCol = sr.colors[i] ?? sCol;
      const cx = dataToCanvasX(sr.x[i]!, area, bounds);
      const cy = dataToCanvasY(sr.y[i]!, area, bounds);
      const exLo = sr.xerr_lo[i] ?? 0;
      const exHi = sr.xerr_hi[i] ?? 0;
      const eyLo = sr.yerr_lo[i] ?? 0;
      const eyHi = sr.yerr_hi[i] ?? 0;

      ctx.beginPath();
      ctx.strokeStyle = rgbaString(pCol, Math.min(1, sr.alpha * 0.9));
      ctx.lineWidth = sr.elinewidth;

      if (eyLo > 0 || eyHi > 0) {
        const pyLo = dataToCanvasY(sr.y[i]! - eyLo, area, bounds);
        const pyHi = dataToCanvasY(sr.y[i]! + eyHi, area, bounds);
        ctx.moveTo(cx, pyLo);
        ctx.lineTo(cx, pyHi);
        if (capPx > 0.4) {
          ctx.moveTo(cx - capPx, pyLo);
          ctx.lineTo(cx + capPx, pyLo);
          ctx.moveTo(cx - capPx, pyHi);
          ctx.lineTo(cx + capPx, pyHi);
        }
      }
      if (exLo > 0 || exHi > 0) {
        const pxLo = dataToCanvasX(sr.x[i]! - exLo, area, bounds);
        const pxHi = dataToCanvasX(sr.x[i]! + exHi, area, bounds);
        ctx.moveTo(pxLo, cy);
        ctx.lineTo(pxHi, cy);
        if (capPx > 0.4) {
          ctx.moveTo(pxLo, cy - capPx);
          ctx.lineTo(pxLo, cy + capPx);
          ctx.moveTo(pxHi, cy - capPx);
          ctx.lineTo(pxHi, cy + capPx);
        }
      }
      ctx.stroke();
    }

    // 4. Markers / Icons on top
    for (let i = 0; i < n; i++) {
      const pCol = sr.colors[i] ?? sCol;
      const cx = dataToCanvasX(sr.x[i]!, area, bounds);
      const cy = dataToCanvasY(sr.y[i]!, area, bounds);
      const rad = (sr.sizes[i] ?? 6.5) * 0.68 * cardUi;

      if (sr.marker !== "none") {
        const mk = sr.markers[i] ?? sr.marker;
        if (mk.startsWith("icon_") && icLookup[mk]) {
          drawIconCanvas(ctx, icLookup[mk]!, cx, cy, rad * 1.9, pCol);
        } else {
          traceMarkerShapePath(
            ctx,
            cx,
            cy,
            rad,
            mk as ScatterMarkerShape,
          );
          ctx.fillStyle = rgbaString(pCol, sr.alpha);
          ctx.fill();
          ctx.lineWidth = 1.3;
          ctx.strokeStyle = "#0f172a";
          ctx.stroke();
        }
      }

      placedPts.push({
        sIdx,
        pIdx: i,
        seriesLabel: sr.label,
        catLabel: cell.categories?.[i] ?? null,
        x: sr.x[i]!,
        y: sr.y[i]!,
        exLo: sr.xerr_lo[i] ?? 0,
        exHi: sr.xerr_hi[i] ?? 0,
        eyLo: sr.yerr_lo[i] ?? 0,
        eyHi: sr.yerr_hi[i] ?? 0,
        cx,
        cy,
        color: pCol,
      });
    }
  });

  ctx.restore();

  renderAxis2DThresholdOverlays(ctx, area, bounds, cell.thresholds, cs);

  if (!pointerWorld || rawHover <= 0.01 || placedPts.length === 0) {
    if (!pointerWorld) clearStickyHoverTarget(cell.id);
    return;
  }

  const snapped = resolveStickyHoverTarget<
    { sIdx: number; pIdx: number },
    PlacedErrPoint
  >(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      if (
        wx < area.x - 10 ||
        wx > area.x + area.width + 10 ||
        wy < area.y - 10 ||
        wy > area.y + area.height + 10
      ) {
        return null;
      }
      let best: PlacedErrPoint | null = null;
      let bestD = Infinity;
      for (const p of placedPts) {
        const d = Math.hypot(p.cx - wx, p.cy - wy);
        if (d < bestD) {
          bestD = d;
          best = p;
        }
      }
      return best ? { id: { sIdx: best.sIdx, pIdx: best.pIdx }, target: best } : null;
    },
    (id) =>
      placedPts.find((p) => p.sIdx === id.sIdx && p.pIdx === id.pIdx) ?? null,
  );

  if (!snapped) return;
  drawErrorbarTooltip(ctx, area, cell, snapped, cs, smoothstep(rawHover));
}

function drawErrorbarTooltip(
  ctx: CanvasRenderingContext2D,
  area: PlotArea,
  cell: ErrorbarCellSpec,
  hit: PlacedErrPoint,
  cs: ResolvedCellStyle,
  alpha: number,
): void {
  const fmt = (n: number) => `${formatNumberValue(n, cell.precision, "")}${cell.unit}`;
  const fmtErr = (v: number, lo: number, hi: number, withUnit: boolean): string => {
    const u = withUnit ? cell.unit : "";
    const fv = `${formatNumberValue(v, cell.precision, "")}${u}`;
    if (lo <= 1e-12 && hi <= 1e-12) return fv;
    if (Math.abs(lo - hi) <= 1e-6) {
      return `${fv} ± ${formatNumberValue(hi, cell.precision, "")}${u}`;
    }
    return `${fv} (−${formatNumberValue(lo, cell.precision, "")} / +${formatNumberValue(hi, cell.precision, "")}${u})`;
  };

  ctx.save();
  ctx.beginPath();
  ctx.arc(hit.cx, hit.cy, 7, 0, Math.PI * 2);
  ctx.strokeStyle = rgbaString("#ffffff", 0.88 * alpha);
  ctx.lineWidth = 1.8;
  ctx.stroke();

  const header =
    hit.catLabel ??
    (hit.seriesLabel || `x = ${formatTickNumber(hit.x)}`);
  const rows: Array<[string, string]> = [
    ["Value", fmtErr(hit.y, hit.eyLo, hit.eyHi, true)],
  ];
  if (hit.eyLo > 0 || hit.eyHi > 0) {
    rows.push(["Y Span", `[${fmt(hit.y - hit.eyLo)}, ${fmt(hit.y + hit.eyHi)}]`]);
  }
  if (hit.exLo > 0 || hit.exHi > 0) {
    rows.push(["X", fmtErr(hit.x, hit.exLo, hit.exHi, false)]);
  } else if (!hit.catLabel) {
    rows.push(["X", formatTickNumber(hit.x)]);
  }

  ctx.font = `700 11.5px ${cs.font}`;
  let maxW = ctx.measureText(header).width;
  ctx.font = `500 10.5px ${MONOSPACE_STACK}`;
  for (const [k, v] of rows) {
    maxW = Math.max(maxW, ctx.measureText(`${k}:  ${v}`).width);
  }

  const boxW = maxW + 24;
  const boxH = 26 + rows.length * 15;
  let tx = hit.cx + 14;
  if (tx + boxW > area.x + area.width - 4) tx = hit.cx - boxW - 14;
  tx = Math.max(area.x + 4, tx);
  const ty = Math.max(
    area.y + 4,
    Math.min(area.y + area.height - boxH - 4, hit.cy - boxH * 0.5),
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
  ctx.fillText(header, tx + 11, ty + 7);

  ctx.font = `500 10.5px ${MONOSPACE_STACK}`;
  rows.forEach(([k, v], rIdx) => {
    const ryLine = ty + 24 + rIdx * 15;
    ctx.fillStyle = "#94a3b8";
    ctx.textAlign = "left";
    ctx.fillText(k, tx + 11, ryLine);
    ctx.fillStyle = "#f8fafc";
    ctx.textAlign = "right";
    ctx.fillText(v, tx + boxW - 11, ryLine);
  });
  ctx.restore();
}
