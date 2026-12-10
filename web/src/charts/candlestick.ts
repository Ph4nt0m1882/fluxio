import type { GridRect } from "../layout";
import { formatNumberValue, type CandlestickCellSpec } from "../protocol";
import { MONOSPACE_STACK, rgbaString, smoothstep, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  computeAxisTicks,
  formatTickNumber,
  getLegendItemVisibility,
  lightenHex,
  registerLegendHitBoxes,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  truncateCanvasText,
  type LegendHitBox,
  type PlotArea,
} from "./axis2d";
import { addRoundedRectSubpath, computeCardUiScale, renderCardSurfaceAndFrame } from "./base";

interface CandleHit {
  idx: number;
  xLabel: string;
  o: number;
  h: number;
  l: number;
  c: number;
  v: number | null;
  predicted: boolean;
  color: string;
  cx: number;
  cy: number;
  x0: number;
  x1: number;
}

export function renderCandlestickChart(
  ctx: CanvasRenderingContext2D,
  cell: CandlestickCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  pointerWorld: { x: number; y: number } | null,
): void {
  const hover = smoothstep(rawHover);
  const uiScale = computeCardUiScale(rect.width, rect.height);
  const s = cs.font_scale * uiScale;
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const inkHex = isRev ? cs.reverse_ink : cs.text;
  const mutedHex = isRev ? cs.reverse_ink : cs.muted;
  const accentHex = isRev ? cs.reverse_ink : cs.accent;

  renderCardSurfaceAndFrame(ctx, rect, cs, hover);

  const padX = 16 * s;
  let curY = rect.y + 14 * s;
  if (cell.label.trim()) {
    ctx.save();
    ctx.font = `700 ${Math.max(10, Math.round(13.5 * s))}px ${font}`;
    ctx.fillStyle = rgbaString(accentHex, 0.96);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(truncateCanvasText(ctx, cell.label, rect.width - padX * 2), rect.x + padX, curY);
    ctx.restore();
    curY += 22 * s;
  }

  // Optional Moving Average legend with Grafana click filter
  const legHits: LegendHitBox[] = [];
  if (cell.ma_lines.length > 0 && cell.legend !== "none") {
    ctx.save();
    ctx.font = `700 ${Math.max(9, Math.round(10 * s))}px ${font}`;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    let lx = rect.x + padX;
    const ly = curY + 7 * s;
    for (const ma of cell.ma_lines) {
      const vis = getLegendItemVisibility(cell.id, ma.label);
      const tw = ctx.measureText(ma.label).width;
      const bw = 16 * s + tw + 8 * s;
      legHits.push({
        cellId: cell.id,
        label: ma.label,
        relX: lx - rect.x - 3 * s,
        relY: curY - rect.y,
        width: bw,
        height: 16 * s,
      });
      ctx.save();
      ctx.globalAlpha *= 0.34 + 0.66 * vis;
      ctx.beginPath();
      ctx.moveTo(lx, ly);
      ctx.lineTo(lx + 12 * s, ly);
      ctx.strokeStyle = ma.color;
      ctx.lineWidth = 2.2;
      ctx.stroke();
      ctx.fillStyle = rgbaString(inkHex, 0.9);
      ctx.fillText(ma.label, lx + 16 * s, ly);
      if (vis < 0.99) {
        ctx.beginPath();
        ctx.strokeStyle = rgbaString(inkHex, 0.8);
        ctx.lineWidth = 1.1;
        ctx.moveTo(lx + 16 * s, ly);
        ctx.lineTo(lx + 16 * s + tw * (1 - vis), ly);
        ctx.stroke();
      }
      ctx.restore();
      lx += bw + 6 * s;
    }
    ctx.restore();
    curY += 20 * s;
  }
  registerLegendHitBoxes(cell.id, legHits);

  const candles = cell.candles;
  if (candles.length === 0) return;

  let yLo = Infinity;
  let yHi = -Infinity;
  for (const c of candles) {
    if (c.l < yLo) yLo = c.l;
    if (c.h > yHi) yHi = c.h;
  }
  const ySpan = Math.max(1e-6, yHi - yLo);
  const y0 = yLo - ySpan * 0.08;
  const y1 = yHi + ySpan * 0.08;
  const yTicks = computeAxisTicks(y0, y1, 5);

  ctx.save();
  ctx.font = `500 ${Math.max(9, Math.round(10 * s))}px ${MONOSPACE_STACK}`;
  let maxYt = 34 * s;
  for (const yt of yTicks) maxYt = Math.max(maxYt, ctx.measureText(formatTickNumber(yt)).width);
  ctx.restore();

  const axX = rect.x + padX + maxYt + 10 * s;
  const axR = rect.x + rect.width - padX;
  const axW = Math.max(40, axR - axX);
  const axY = curY + 8 * s;
  const axB = rect.y + rect.height - 26 * s;
  const volH = cell.show_volume ? (axB - axY) * 0.22 : 0;
  const priceB = axB - volH - (cell.show_volume ? 6 * s : 0);
  const priceH = Math.max(30, priceB - axY);

  const n = candles.length;
  const stepX = axW / n;
  const bodyW = Math.max(2.5 * s, Math.min(22 * s, stepX * 0.62));
  const cxOf = (i: number): number => axX + (i + 0.5) * stepX;
  const pyOf = (v: number): number => priceB - ((v - y0) / Math.max(1e-12, y1 - y0)) * priceH;

  if (cell.prediction_start_idx !== null && cell.prediction_start_idx > 0 && cell.prediction_start_idx < n) {
    const pxF = axX + cell.prediction_start_idx * stepX;
    ctx.fillStyle = rgbaString(accentHex, 0.05);
    ctx.fillRect(pxF, axY, axR - pxF, axB - axY);
  }

  if (cell.grid) {
    ctx.save();
    ctx.beginPath();
    ctx.strokeStyle = rgbaString(mutedHex, 0.14);
    ctx.lineWidth = 1;
    for (const yt of yTicks) {
      const py = pyOf(yt);
      if (py >= axY && py <= priceB) {
        ctx.moveTo(axX, py);
        ctx.lineTo(axR, py);
      }
    }
    ctx.stroke();
    ctx.restore();
  }

  // Optional volume bars
  if (cell.show_volume) {
    let maxV = 1;
    for (const c of candles) if (c.v !== null && c.v > maxV) maxV = c.v;
    for (let i = 0; i < n; i++) {
      const c = candles[i]!;
      if (c.v === null) continue;
      const col = c.c >= c.o ? cell.up_color : cell.down_color;
      const op = c.predicted ? cell.prediction_alpha * 0.65 : 0.34;
      const vh = (c.v / maxV) * volH;
      const cx = cxOf(i);
      ctx.fillStyle = rgbaString(col, op);
      ctx.fillRect(cx - bodyW * 0.45, axB - vh, bodyW * 0.9, vh);
    }
  }

  // Candles
  const hits: CandleHit[] = [];
  for (let i = 0; i < n; i++) {
    const c = candles[i]!;
    const cx = cxOf(i);
    const col = c.c >= c.o ? cell.up_color : cell.down_color;
    const op = c.predicted ? cell.prediction_alpha : 0.94;
    const pyHi = pyOf(c.h);
    const pyLo = pyOf(c.l);
    const by0 = Math.min(pyOf(c.o), pyOf(c.c));
    const by1 = Math.max(pyOf(c.o), pyOf(c.c));
    const bh = Math.max(1.5 * s, by1 - by0);

    ctx.save();
    ctx.beginPath();
    ctx.moveTo(cx, pyHi);
    ctx.lineTo(cx, pyLo);
    ctx.strokeStyle = rgbaString(col, op);
    ctx.lineWidth = 1.5;
    ctx.stroke();

    ctx.beginPath();
    addRoundedRectSubpath(ctx, cx - bodyW * 0.5, by0, bodyW, bh, Math.min(2.5 * s, bodyW * 0.2));
    ctx.fillStyle = rgbaString(col, op);
    ctx.fill();
    if (c.predicted) ctx.setLineDash([3 * s, 2.5 * s]);
    ctx.strokeStyle = rgbaString(lightenHex(col, 0.25), c.predicted ? 0.8 : 0.95);
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.restore();

    hits.push({
      idx: i,
      xLabel: c.x,
      o: c.o,
      h: c.h,
      l: c.l,
      c: c.c,
      v: c.v,
      predicted: c.predicted,
      color: col,
      cx,
      cy: by0 + bh * 0.5,
      x0: axX + i * stepX,
      x1: axX + (i + 1) * stepX,
    });
  }

  // Moving average lines (with smooth right-to-left legend wipe)
  for (const ma of cell.ma_lines) {
    const vis = getLegendItemVisibility(cell.id, ma.label);
    if (vis <= 0.01) continue;
    ctx.save();
    if (vis < 0.995) {
      ctx.beginPath();
      ctx.rect(axX - 2, axY - 4, (axW + 4) * vis, priceH + 8);
      ctx.clip();
      ctx.globalAlpha *= 0.25 + 0.75 * vis;
    }
    ctx.beginPath();
    let started = false;
    for (let i = 0; i < ma.values.length; i++) {
      const mv = ma.values[i];
      if (mv === null || mv === undefined || !Number.isFinite(mv)) {
        started = false;
        continue;
      }
      const px = cxOf(i);
      const py = pyOf(mv);
      if (!started) {
        ctx.moveTo(px, py);
        started = true;
      } else {
        ctx.lineTo(px, py);
      }
    }
    ctx.strokeStyle = ma.color;
    ctx.lineWidth = 1.9;
    ctx.lineJoin = "round";
    ctx.stroke();
    ctx.restore();
  }

  // Forecast divider line & badge
  if (cell.prediction_start_idx !== null && cell.prediction_start_idx > 0 && cell.prediction_start_idx < n) {
    const pxF = axX + cell.prediction_start_idx * stepX;
    ctx.save();
    ctx.beginPath();
    ctx.setLineDash([5 * s, 4 * s]);
    ctx.moveTo(pxF, axY);
    ctx.lineTo(pxF, axB);
    ctx.strokeStyle = rgbaString(accentHex, 0.85);
    ctx.lineWidth = 1.5;
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.font = `700 ${Math.max(8.5, Math.round(9.5 * s))}px ${font}`;
    const tw = ctx.measureText(cell.prediction_label).width;
    const bw = tw + 12 * s;
    const bh = 16 * s;
    const bx = Math.min(axR - bw - 2 * s, pxF + 4 * s);
    ctx.beginPath();
    addRoundedRectSubpath(ctx, bx, axY + 2 * s, bw, bh, 4 * s);
    ctx.fillStyle = "rgba(15, 23, 42, 0.88)";
    ctx.fill();
    ctx.strokeStyle = rgbaString(accentHex, 0.78);
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = accentHex;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(cell.prediction_label, bx + bw * 0.5, axY + 2 * s + bh * 0.5);
    ctx.restore();
  }

  // Axes & tick labels
  ctx.save();
  ctx.beginPath();
  ctx.moveTo(axX, axY);
  ctx.lineTo(axX, axB);
  ctx.lineTo(axR, axB);
  ctx.strokeStyle = rgbaString(mutedHex, 0.34);
  ctx.lineWidth = 1;
  ctx.stroke();

  ctx.font = `500 ${Math.max(9, Math.round(10 * s))}px ${MONOSPACE_STACK}`;
  ctx.fillStyle = rgbaString(mutedHex, 0.85);
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const yt of yTicks) {
    const py = pyOf(yt);
    if (py >= axY && py <= priceB) {
      ctx.fillText(formatTickNumber(yt), axX - 6 * s, py);
    }
  }
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  const stride = Math.max(1, Math.floor(n / Math.max(2, axW / (46 * s))));
  for (let i = 0; i < n; i += stride) {
    ctx.fillText(candles[i]!.x, cxOf(i), axB + 6 * s);
  }
  ctx.restore();

  if (!pointerWorld || rawHover <= 0.01) {
    if (!pointerWorld) clearStickyHoverTarget(cell.id);
    return;
  }
  const active = resolveStickyHoverTarget<number, CandleHit>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      if (wx < axX || wx > axR || wy < axY || wy > axB) return null;
      const idx = Math.floor((wx - axX) / stepX);
      const h = hits[idx];
      return h ? { id: h.idx, target: h } : null;
    },
    (id) => hits[id] ?? null,
  );
  if (!active) return;

  // Vertical crosshair line
  ctx.save();
  ctx.beginPath();
  ctx.setLineDash([3, 3]);
  ctx.moveTo(active.cx, axY);
  ctx.lineTo(active.cx, axB);
  ctx.strokeStyle = rgbaString(active.color, 0.55);
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.restore();

  const uSuf = cell.unit ? ` ${cell.unit}` : "";
  const pct = active.o !== 0 ? ((active.c - active.o) / active.o) * 100 : 0;
  const rows: Array<[string, string]> = [
    ["Open", `${formatNumberValue(active.o, cell.precision)}${uSuf}`],
    ["High", `${formatNumberValue(active.h, cell.precision)}${uSuf}`],
    ["Low", `${formatNumberValue(active.l, cell.precision)}${uSuf}`],
    ["Close", `${formatNumberValue(active.c, cell.precision)}${uSuf} (${pct >= 0 ? "+" : ""}${pct.toFixed(1)}%)`],
  ];
  if (active.v !== null) rows.push(["Volume", formatNumberValue(active.v, 0)]);
  if (active.predicted) rows.push(["Type", cell.prediction_label]);

  const tipArea: PlotArea = {
    x: rect.x + 8,
    y: rect.y + 8,
    width: rect.width - 16,
    height: rect.height - 16,
  };
  renderKeyValueTooltip(ctx, tipArea, {
    anchorX: active.cx,
    anchorY: active.cy,
    offsetX: 12,
    accentColor: active.color,
    title: active.predicted ? `${active.xLabel} · ${cell.prediction_label}` : active.xLabel,
    rows,
    font,
    alpha: Math.max(0.86, hover),
  });
}
