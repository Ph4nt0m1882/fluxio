import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type PsdCellSpec,
  type PsdSeriesSpec,
} from "../protocol";
import type { CellLayerCacheEntry } from "../renderer";
import {
  rgbaString,
  smoothstep,
  type ResolvedCellStyle,
} from "../themes";
import {
  clearStickyHoverTarget,
  dataToCanvasX,
  dataToCanvasY,
  getLegendItemVisibility,
  isLegendItemHidden,
  pickSeriesColor,
  renderAxis2DThresholdFills,
  renderAxis2DThresholdOverlays,
  renderKeyValueTooltip,
  renderOrientedAxis2DScaffold,
  resolveStickyHoverTarget,
  type AxisBounds,
  type LegendItemInput,
} from "./axis2d";
import {
  computeCardUiScale,
  renderCardSurfaceAndFrame,
} from "./base";

function formatFreqLabel(hz: number): string {
  if (Math.abs(hz) >= 1000) {
    return `${(hz / 1000).toFixed(2).replace(/\.?0+$/, "")} kHz`;
  }
  if (Math.abs(hz - Math.round(hz)) < 0.05) {
    return `${Math.round(hz)} Hz`;
  }
  return `${hz.toFixed(1)} Hz`;
}

export function computePsdBounds(cell: PsdCellSpec): AxisBounds {
  let xMin = Infinity;
  let xMax = -Infinity;
  let yMin = Infinity;
  let yMax = -Infinity;

  for (const sr of cell.series) {
    for (const fv of sr.freqs) {
      if (Number.isFinite(fv)) {
        if (fv < xMin) xMin = fv;
        if (fv > xMax) xMax = fv;
      }
    }
    for (const yv of sr.values) {
      if (Number.isFinite(yv)) {
        if (yv < yMin) yMin = yv;
        if (yv > yMax) yMax = yv;
      }
    }
  }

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

  if (!Number.isFinite(xMin) || !Number.isFinite(xMax)) {
    xMin = 0;
    xMax = 1;
  } else if (xMax <= xMin) {
    xMax = xMin + 1;
  }

  if (!Number.isFinite(yMin) || !Number.isFinite(yMax)) {
    yMin = -80;
    yMax = 0;
  } else if (yMax <= yMin) {
    yMin -= 1;
    yMax += 1;
  }

  const dy = yMax - yMin;
  const isLinear = cell.scale === "linear";
  const autoY0 = isLinear ? 0 : yMin - dy * 0.06;
  const autoY1 = yMax + dy * 0.14;

  let outX0 = cell.xmin !== null ? cell.xmin : (cell.xlim ? cell.xlim[0] : xMin);
  let outX1 = cell.xmax !== null ? cell.xmax : (cell.xlim ? cell.xlim[1] : xMax);
  let outY0 = cell.ymin !== null ? cell.ymin : (cell.ylim ? cell.ylim[0] : autoY0);
  let outY1 = cell.ymax !== null ? cell.ymax : (cell.ylim ? cell.ylim[1] : autoY1);

  if (outX1 <= outX0) outX1 = outX0 + 1;
  if (outY1 <= outY0) outY1 = outY0 + 1;
  return { xMin: outX0, xMax: outX1, yMin: outY0, yMax: outY1 };
}

function nearestFreqIndex(freqs: number[], targetF: number): number {
  if (freqs.length <= 1) return 0;
  let lo = 0;
  let hi = freqs.length - 1;
  while (lo < hi) {
    const mid = (lo + hi) >> 1;
    if (freqs[mid]! < targetF) lo = mid + 1;
    else hi = mid;
  }
  if (lo > 0 && Math.abs(freqs[lo - 1]! - targetF) < Math.abs(freqs[lo]! - targetF)) {
    return lo - 1;
  }
  return lo;
}

export function renderPsdChart(
  ctx: CanvasRenderingContext2D,
  cell: PsdCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  _dpr: number,
  _cacheEntry: CellLayerCacheEntry | undefined,
): void {
  const hover = smoothstep(rawHover);
  const uiScale = computeCardUiScale(rect.width, rect.height);
  const isRev = cs.variant === "reverse";

  renderCardSurfaceAndFrame(ctx, rect, cs, hover);

  const bounds = computePsdBounds(cell);
  const legItems: LegendItemInput[] = cell.show_legend
    ? cell.series
        .filter((s) => Boolean(s.label))
        .map((s, idx) => ({
          label: s.label,
          color: s.color || pickSeriesColor(null, idx, cs.accent),
          linestyle: cell.linestyle,
        }))
    : [];

  const layout = renderOrientedAxis2DScaffold(ctx, rect, cs, {
    label: cell.label,
    dynamic: cell.dynamic,
    playing,
    xlabel: cell.xlabel,
    ylabel: cell.ylabel,
    grid: cell.grid,
    bounds,
    orient: "v",
    xstep: cell.xstep,
    ystep: cell.ystep,
    gridAxes: "both",
    legendItems: legItems,
    legendPosition: cell.legend_pos,
  });
  const plotArea = layout.area;
  const fscale = layout.effFontScale;

  renderAxis2DThresholdFills(ctx, plotArea, bounds, cell.thresholds);

  ctx.save();
  ctx.beginPath();
  ctx.rect(plotArea.x, plotArea.y, plotArea.width, plotArea.height);
  ctx.clip();

  const baseY = plotArea.y + plotArea.height;
  const dash =
    cell.linestyle === "dashed"
      ? [6, 4]
      : cell.linestyle === "dotted"
        ? [2, 3]
        : [];

  const placedBoxes: Array<[number, number]> = [];

  for (let idx = 0; idx < cell.series.length; idx++) {
    const sr: PsdSeriesSpec = cell.series[idx]!;
    const vis = getLegendItemVisibility(cell.id, sr.label);
    if (vis <= 0.01) continue;
    if (sr.freqs.length < 2 || sr.values.length !== sr.freqs.length) continue;
    const sCol = sr.color || pickSeriesColor(null, idx, cs.accent);
    ctx.save();
    if (vis < 0.995) {
      ctx.beginPath();
      ctx.rect(plotArea.x - 4, plotArea.y - 4, (plotArea.width + 8) * vis, plotArea.height + 8);
      ctx.clip();
      ctx.globalAlpha *= 0.25 + 0.75 * vis;
    }

    // Subtle translucent area fill beneath curve
    if (cell.fill && cell.fill_alpha > 0) {
      const effAlpha = cell.fill_alpha * (cell.series.length > 1 ? 0.72 : 1.0);
      const grad = ctx.createLinearGradient(0, plotArea.y, 0, baseY);
      grad.addColorStop(0, rgbaString(sCol, effAlpha));
      grad.addColorStop(1, rgbaString(sCol, effAlpha * 0.08));
      ctx.beginPath();
      const x0px = dataToCanvasX(sr.freqs[0]!, plotArea, bounds);
      ctx.moveTo(x0px, baseY);
      for (let i = 0; i < sr.freqs.length; i++) {
        ctx.lineTo(
          dataToCanvasX(sr.freqs[i]!, plotArea, bounds),
          dataToCanvasY(sr.values[i]!, plotArea, bounds),
        );
      }
      const xEndPx = dataToCanvasX(sr.freqs[sr.freqs.length - 1]!, plotArea, bounds);
      ctx.lineTo(xEndPx, baseY);
      ctx.closePath();
      ctx.fillStyle = grad;
      ctx.fill();
    }

    // Main PSD curve
    ctx.beginPath();
    for (let i = 0; i < sr.freqs.length; i++) {
      const px = dataToCanvasX(sr.freqs[i]!, plotArea, bounds);
      const py = dataToCanvasY(sr.values[i]!, plotArea, bounds);
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.strokeStyle = rgbaString(sCol, 0.96);
    ctx.lineWidth = cell.linewidth;
    ctx.lineJoin = "round";
    ctx.lineCap = "round";
    ctx.setLineDash(dash);
    ctx.stroke();
    ctx.setLineDash([]);

    // Spectral peak markers + frequency callout pills
    ctx.font = `700 ${Math.max(8, Math.round(9.5 * fscale))}px ${cs.font}`;
    for (const pk of sr.peaks) {
      if (pk.freq < bounds.xMin || pk.freq > bounds.xMax) continue;
      const px = dataToCanvasX(pk.freq, plotArea, bounds);
      const py = dataToCanvasY(pk.value, plotArea, bounds);

      ctx.save();
      ctx.strokeStyle = rgbaString(sCol, 0.35);
      ctx.lineWidth = 1;
      ctx.setLineDash([3, 3]);
      ctx.beginPath();
      ctx.moveTo(px, py + 4);
      ctx.lineTo(px, baseY);
      ctx.stroke();
      ctx.restore();

      ctx.beginPath();
      ctx.arc(px, py, 3.2 * uiScale, 0, Math.PI * 2);
      ctx.fillStyle = sCol;
      ctx.fill();
      ctx.lineWidth = 1.2;
      ctx.strokeStyle = "rgba(255,255,255,0.92)";
      ctx.stroke();

      if (placedBoxes.some(([ox, oy]) => Math.abs(px - ox) < 42 * fscale && Math.abs(py - oy) < 16 * fscale)) continue;
      placedBoxes.push([px, py]);
      const tag = formatFreqLabel(pk.freq);
      const tw = ctx.measureText(tag).width;
      const th = Math.max(10, Math.round(11 * fscale));
      const lx = Math.max(plotArea.x + 3, Math.min(plotArea.x + plotArea.width - tw - 7, px - tw * 0.5));
      const ly = Math.max(plotArea.y + 3, py - th - 8);
      ctx.fillStyle = isRev ? "rgba(15,23,42,0.85)" : "rgba(15,23,42,0.78)";
      ctx.strokeStyle = rgbaString(sCol, 0.65);
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.roundRect(lx - 3.5, ly - 1.5, tw + 7, th + 3.5, 3.5);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = "#f8fafc";
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      ctx.fillText(tag, lx, ly);
    }
    ctx.restore();
  }

  ctx.restore();
  renderAxis2DThresholdOverlays(ctx, plotArea, bounds, cell.thresholds, cs, fscale);

  // Interactive frequency crosshair & sticky hover tooltip
  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }
  const inside =
    pointerWorld.x >= plotArea.x &&
    pointerWorld.x <= plotArea.x + plotArea.width &&
    pointerWorld.y >= plotArea.y &&
    pointerWorld.y <= plotArea.y + plotArea.height;
  if (!inside || cell.series.length === 0) {
    clearStickyHoverTarget(cell.id);
    return;
  }

  interface PsdHoverHit {
    id: string;
    freq: number;
    idx: number;
  }

  const target = resolveStickyHoverTarget<string, PsdHoverHit>(
    cell.id,
    pointerWorld,
    (wx, _wy) => {
      const fracX = (wx - plotArea.x) / Math.max(1e-6, plotArea.width);
      const hoverF = bounds.xMin + fracX * (bounds.xMax - bounds.xMin);
      const firstSr = cell.series[0]!;
      const idx0 = nearestFreqIndex(firstSr.freqs, hoverF);
      const snappedF = firstSr.freqs[idx0] ?? hoverF;
      const hit: PsdHoverHit = { id: `bin_${idx0}`, freq: snappedF, idx: idx0 };
      return { id: hit.id, target: hit };
    },
    (id) => {
      const m = /^bin_(\d+)$/.exec(id);
      if (!m) return null;
      const idx0 = Number(m[1]);
      const firstSr = cell.series[0];
      if (!firstSr || idx0 < 0 || idx0 >= firstSr.freqs.length) return null;
      return { id, freq: firstSr.freqs[idx0]!, idx: idx0 };
    },
  );

  if (!target) return;
  const cx = dataToCanvasX(target.freq, plotArea, bounds);

  ctx.save();
  ctx.strokeStyle = rgbaString(cs.text, 0.32);
  ctx.lineWidth = 1;
  ctx.setLineDash([4, 3]);
  ctx.beginPath();
  ctx.moveTo(cx, plotArea.y);
  ctx.lineTo(cx, plotArea.y + plotArea.height);
  ctx.stroke();
  ctx.setLineDash([]);

  const unitStr = cell.scale === "linear" ? "Power/Hz" : "dB/Hz";
  const rows: Array<[string, string]> = [];
  let anchorY = pointerWorld.y;

  for (let idx = 0; idx < cell.series.length; idx++) {
    const sr = cell.series[idx]!;
    if (isLegendItemHidden(cell.id, sr.label)) continue;
    if (sr.freqs.length === 0) continue;
    const bi = nearestFreqIndex(sr.freqs, target.freq);
    const val = sr.values[bi]!;
    const py = dataToCanvasY(val, plotArea, bounds);
    if (idx === 0) anchorY = py;
    const sCol = sr.color || pickSeriesColor(null, idx, cs.accent);

    ctx.beginPath();
    ctx.arc(cx, py, 4.2 * uiScale, 0, Math.PI * 2);
    ctx.fillStyle = sCol;
    ctx.fill();
    ctx.lineWidth = 1.6;
    ctx.strokeStyle = "#ffffff";
    ctx.stroke();

    rows.push([
      sr.label || "PSD",
      `${formatNumberValue(val, cell.scale === "linear" ? 4 : 1)} ${unitStr}`,
    ]);
  }
  ctx.restore();

  renderKeyValueTooltip(ctx, plotArea, {
    anchorX: cx,
    anchorY,
    offsetX: 14,
    accentColor: cs.accent,
    title: formatFreqLabel(target.freq),
    rows,
    font: cs.font,
    alpha: Math.max(0.85, hover),
  });
}
