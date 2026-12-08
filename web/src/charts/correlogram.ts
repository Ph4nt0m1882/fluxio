import type { GridRect } from "../layout";
import { formatNumberValue, type CorrelogramCellSpec } from "../protocol";
import type { CellLayerCacheEntry } from "../renderer";
import { rgbaString, smoothstep, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  dataToCanvasX,
  dataToCanvasY,
  renderAxis2DThresholdFills,
  renderAxis2DThresholdOverlays,
  renderKeyValueTooltip,
  renderOrientedAxis2DScaffold,
  resolveStickyHoverTarget,
  type AxisBounds,
} from "./axis2d";
import { computeCardUiScale, renderCardSurfaceAndFrame } from "./base";

function formatLagBadge(lag: number, fs: number | null): string {
  const sign = lag > 0 ? "+" : "";
  if (fs === null || fs <= 0) return `lag ${sign}${lag}`;
  const sec = lag / fs;
  if (Math.abs(sec) < 1) return `${sign}${(sec * 1000).toFixed(1)} ms`;
  return `${sign}${sec.toFixed(2)} s`;
}

export function computeCorrelogramBounds(cell: CorrelogramCellSpec): AxisBounds {
  let xMin = Infinity;
  let xMax = -Infinity;
  for (const xv of cell.x) {
    if (Number.isFinite(xv)) {
      if (xv < xMin) xMin = xv;
      if (xv > xMax) xMax = xv;
    }
  }
  if (!Number.isFinite(xMin) || !Number.isFinite(xMax)) {
    xMin = -10;
    xMax = 10;
  } else if (xMax <= xMin) {
    xMin -= 1;
    xMax += 1;
  }
  const dx = (xMax - xMin) * 0.04;
  const autoX0 = xMin - dx;
  const autoX1 = xMax + dx;

  let yLo = 0;
  let yHi = 0;
  for (const yv of cell.values) {
    if (Number.isFinite(yv)) {
      if (yv < yLo) yLo = yv;
      if (yv > yHi) yHi = yv;
    }
  }
  if (cell.conf_bound !== null && Number.isFinite(cell.conf_bound)) {
    yLo = Math.min(yLo, -cell.conf_bound);
    yHi = Math.max(yHi, cell.conf_bound);
  }

  let autoY0: number;
  let autoY1: number;
  if (cell.normed) {
    autoY0 = yLo < -0.15 ? Math.max(-1.16, yLo - 0.14) : Math.min(-0.15, yLo - 0.12);
    autoY1 = Math.max(1.08, yHi + 0.16);
  } else {
    const dy = Math.max(1e-6, yHi - yLo);
    autoY0 = yLo - dy * 0.12;
    autoY1 = yHi + dy * 0.16;
  }

  let outX0 = cell.xmin !== null ? cell.xmin : (cell.xlim ? cell.xlim[0] : autoX0);
  let outX1 = cell.xmax !== null ? cell.xmax : (cell.xlim ? cell.xlim[1] : autoX1);
  let outY0 = cell.ymin !== null ? cell.ymin : (cell.ylim ? cell.ylim[0] : autoY0);
  let outY1 = cell.ymax !== null ? cell.ymax : (cell.ylim ? cell.ylim[1] : autoY1);
  if (outX1 <= outX0) outX1 = outX0 + 1;
  if (outY1 <= outY0) outY1 = outY0 + 1;
  return { xMin: outX0, xMax: outX1, yMin: outY0, yMax: outY1 };
}

export function renderCorrelogramChart(
  ctx: CanvasRenderingContext2D,
  cell: CorrelogramCellSpec,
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
  const accent = cell.color || cs.accent;

  renderCardSurfaceAndFrame(ctx, rect, cs, hover);

  const bounds = computeCorrelogramBounds(cell);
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
    legendItems: [],
    legendPosition: "none",
  });
  const plotArea = layout.area;
  const fscale = layout.effFontScale;

  renderAxis2DThresholdFills(ctx, plotArea, bounds, cell.thresholds);

  ctx.save();
  ctx.beginPath();
  ctx.rect(plotArea.x, plotArea.y, plotArea.width, plotArea.height);
  ctx.clip();

  const zy = dataToCanvasY(0, plotArea, bounds);
  const cb = cell.conf_bound;

  // Translucent 95% confidence band around y=0
  if (cb !== null && cb > 0) {
    const yHiPx = dataToCanvasY(cb, plotArea, bounds);
    const yLoPx = dataToCanvasY(-cb, plotArea, bounds);
    ctx.fillStyle = rgbaString(accent, 0.13);
    ctx.fillRect(plotArea.x, yHiPx, plotArea.width, Math.max(0, yLoPx - yHiPx));
    ctx.save();
    ctx.strokeStyle = rgbaString(accent, 0.45);
    ctx.lineWidth = 1;
    ctx.setLineDash([4, 3]);
    ctx.beginPath();
    ctx.moveTo(plotArea.x, yHiPx);
    ctx.lineTo(plotArea.x + plotArea.width, yHiPx);
    ctx.moveTo(plotArea.x, yLoPx);
    ctx.lineTo(plotArea.x + plotArea.width, yLoPx);
    ctx.stroke();
    ctx.restore();
  }

  // Baseline y = 0
  ctx.strokeStyle = rgbaString(cs.text, 0.35);
  ctx.lineWidth = 1.2;
  ctx.beginPath();
  ctx.moveTo(plotArea.x, zy);
  ctx.lineTo(plotArea.x + plotArea.width, zy);
  ctx.stroke();

  // Subtle lag = 0 guide
  if (bounds.xMin < 0 && bounds.xMax > 0) {
    const zx = dataToCanvasX(0, plotArea, bounds);
    ctx.save();
    ctx.strokeStyle = rgbaString(cs.text, 0.18);
    ctx.lineWidth = 1;
    ctx.setLineDash([2, 3]);
    ctx.beginPath();
    ctx.moveTo(zx, plotArea.y);
    ctx.lineTo(zx, plotArea.y + plotArea.height);
    ctx.stroke();
    ctx.restore();
  }

  const nPts = cell.x.length;
  const barW = Math.max(2, Math.min(12, (plotArea.width / Math.max(1, nPts)) * 0.58));
  const effR =
    nPts <= 45
      ? cell.marker_size * uiScale
      : Math.max(1.8, cell.marker_size * uiScale * Math.sqrt(45 / nPts));

  for (let i = 0; i < nPts; i++) {
    const xv = cell.x[i]!;
    const yv = cell.values[i]!;
    const lg = cell.lags[i] ?? i;
    const px = dataToCanvasX(xv, plotArea, bounds);
    const py = dataToCanvasY(yv, plotArea, bounds);
    const isSig = cb === null || Math.abs(yv) > cb;
    const alpha = isSig ? 0.96 : 0.4;
    const isPeak = cell.show_peak && cell.peak_lag !== null && lg === cell.peak_lag;
    const col = isPeak ? "#f59e0b" : accent;

    if (cell.bar_style === "bar") {
      const topY = Math.min(py, zy);
      const h = Math.max(0.8, Math.abs(py - zy));
      ctx.fillStyle = rgbaString(col, alpha);
      ctx.fillRect(px - barW * 0.5, topY, barW, h);
    } else {
      ctx.strokeStyle = rgbaString(col, alpha);
      ctx.lineWidth = cell.linewidth + (isPeak ? 0.8 : 0);
      ctx.beginPath();
      ctx.moveTo(px, zy);
      ctx.lineTo(px, py);
      ctx.stroke();

      const r = effR * (isPeak ? 1.28 : 1.0);
      ctx.beginPath();
      ctx.arc(px, py, r, 0, Math.PI * 2);
      ctx.fillStyle = rgbaString(col, alpha);
      ctx.fill();
      if (isPeak || isSig) {
        ctx.lineWidth = 1.25;
        ctx.strokeStyle = rgbaString("#ffffff", isPeak ? 0.95 : 0.55);
        ctx.stroke();
      }
    }
  }

  // Peak lag badge
  if (cell.show_peak && cell.peak_lag !== null && cell.peak_x !== null && cell.peak_val !== null) {
    const px = dataToCanvasX(cell.peak_x, plotArea, bounds);
    const py = dataToCanvasY(cell.peak_val, plotArea, bounds);
    const tag = formatLagBadge(cell.peak_lag, cell.fs);
    ctx.font = `700 ${Math.max(8, Math.round(9.5 * fscale))}px ${cs.font}`;
    const tw = ctx.measureText(tag).width;
    const th = Math.max(10, Math.round(11 * fscale));
    const lx = Math.max(plotArea.x + 4, Math.min(plotArea.x + plotArea.width - tw - 8, px - tw * 0.5));
    const ly =
      cell.peak_val >= 0
        ? Math.max(plotArea.y + 3, py - th - 10)
        : Math.min(plotArea.y + plotArea.height - th - 5, py + 8);
    ctx.fillStyle = "rgba(15,23,42,0.85)";
    ctx.strokeStyle = "rgba(245,158,11,0.85)";
    ctx.lineWidth = 1.1;
    ctx.beginPath();
    ctx.roundRect(lx - 4, ly - 1.5, tw + 8, th + 3.5, 3.5);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = "#fef3c7";
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(tag, lx, ly);
  }

  ctx.restore();
  renderAxis2DThresholdOverlays(ctx, plotArea, bounds, cell.thresholds, cs, fscale);

  if (!pointerWorld || nPts === 0) {
    clearStickyHoverTarget(cell.id);
    return;
  }
  const inside =
    pointerWorld.x >= plotArea.x &&
    pointerWorld.x <= plotArea.x + plotArea.width &&
    pointerWorld.y >= plotArea.y &&
    pointerWorld.y <= plotArea.y + plotArea.height;
  if (!inside) {
    clearStickyHoverTarget(cell.id);
    return;
  }

  interface CorrHit {
    id: string;
    idx: number;
  }
  const target = resolveStickyHoverTarget<string, CorrHit>(
    cell.id,
    pointerWorld,
    (wx) => {
      let bestI = 0;
      let bestD = Infinity;
      for (let i = 0; i < nPts; i++) {
        const px = dataToCanvasX(cell.x[i]!, plotArea, bounds);
        const d = Math.abs(wx - px);
        if (d < bestD) {
          bestD = d;
          bestI = i;
        }
      }
      return { id: `lag_${bestI}`, target: { id: `lag_${bestI}`, idx: bestI } };
    },
    (id) => {
      const m = /^lag_(\d+)$/.exec(id);
      if (!m) return null;
      const idx = Number(m[1]);
      if (idx < 0 || idx >= nPts) return null;
      return { id, idx };
    },
  );
  if (!target) return;

  const idx = target.idx;
  const lg = cell.lags[idx] ?? idx;
  const xv = cell.x[idx]!;
  const yv = cell.values[idx]!;
  const px = dataToCanvasX(xv, plotArea, bounds);
  const py = dataToCanvasY(yv, plotArea, bounds);

  ctx.save();
  ctx.beginPath();
  ctx.arc(px, py, Math.max(5.0, effR + 1.8), 0, Math.PI * 2);
  ctx.fillStyle = "#ffffff";
  ctx.fill();
  ctx.lineWidth = 2;
  ctx.strokeStyle = accent;
  ctx.stroke();
  ctx.restore();

  const rows: Array<[string, string]> = [
    ["Lag", `${lg > 0 ? "+" : ""}${lg} samples`],
    [cell.mode === "acorr" ? "Rxx(lag)" : "Rxy(lag)", formatNumberValue(yv, 4)],
  ];
  if (cell.fs !== null && cell.fs > 0) {
    rows.splice(1, 0, ["Delay", formatLagBadge(lg, cell.fs)]);
  }
  if (cb !== null) {
    rows.push(["95% CI", Math.abs(yv) > cb ? `Significant (> ±${formatNumberValue(cb, 3)})` : "Inside band"]);
  }

  renderKeyValueTooltip(ctx, plotArea, {
    anchorX: px,
    anchorY: py,
    offsetX: 14,
    accentColor: accent,
    title: cell.label || (cell.mode === "acorr" ? "Autocorrelation" : "Cross-Correlation"),
    rows,
    font: cs.font,
    alpha: Math.max(0.85, hover),
  });
}
