import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import type { IconSpec, StateTimelineCellSpec } from "../protocol";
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

interface StateSegHit {
  id: string;
  lane: string;
  state: string;
  start: number;
  end: number;
  predicted: boolean;
  color: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

export function renderStateTimelineChart(
  ctx: CanvasRenderingContext2D,
  cell: StateTimelineCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  pointerWorld: { x: number; y: number } | null,
  dpr = 1,
  iconsMap: Record<string, IconSpec> = {},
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

  const mergedIcons: Record<string, IconSpec> = { ...iconsMap, ...(cell.icons ?? {}) };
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

  // Interactive Grafana-style state legend
  const legHits: LegendHitBox[] = [];
  if (cell.state_legend.length > 0 && cell.legend !== "none") {
    ctx.save();
    ctx.font = `700 ${Math.max(9, Math.round(10 * s))}px ${font}`;
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    let lx = rect.x + padX;
    const ly = curY + 7 * s;
    for (const item of cell.state_legend) {
      const vis = getLegendItemVisibility(cell.id, item.label);
      const tw = ctx.measureText(item.label).width;
      const bw = 14 * s + tw + 8 * s;
      legHits.push({
        cellId: cell.id,
        label: item.label,
        relX: lx - rect.x - 3 * s,
        relY: curY - rect.y,
        width: bw,
        height: 16 * s,
      });
      ctx.save();
      ctx.globalAlpha *= 0.34 + 0.66 * vis;
      ctx.beginPath();
      addRoundedRectSubpath(ctx, lx, ly - 4.5 * s, 10 * s, 9 * s, 2.5 * s);
      ctx.fillStyle = item.color;
      ctx.fill();
      ctx.fillStyle = rgbaString(inkHex, 0.9);
      ctx.fillText(item.label, lx + 14 * s, ly);
      if (vis < 0.99) {
        ctx.beginPath();
        ctx.strokeStyle = rgbaString(inkHex, 0.8);
        ctx.lineWidth = 1.1;
        ctx.moveTo(lx + 14 * s, ly);
        ctx.lineTo(lx + 14 * s + tw * (1 - vis), ly);
        ctx.stroke();
      }
      ctx.restore();
      lx += bw + 6 * s;
    }
    ctx.restore();
    curY += 20 * s;
  }
  registerLegendHitBoxes(cell.id, legHits);

  if (cell.lanes.length === 0) return;

  let x0 = Infinity;
  let x1 = -Infinity;
  for (const ln of cell.lanes) {
    for (const seg of ln.segments) {
      if (seg.start < x0) x0 = seg.start;
      if (seg.end > x1) x1 = seg.end;
    }
  }
  if (!Number.isFinite(x0) || !Number.isFinite(x1) || x1 <= x0) {
    x0 = 0;
    x1 = 10;
  }

  const hasIc = cell.lanes.some((ln) => Boolean(ln.icon_id && mergedIcons[ln.icon_id]));
  ctx.save();
  ctx.font = `700 ${Math.max(9.5, Math.round(11 * s))}px ${font}`;
  let maxLbl = 40 * s;
  for (const ln of cell.lanes) {
    maxLbl = Math.max(maxLbl, ctx.measureText(ln.label).width);
  }
  ctx.restore();

  const leftM = Math.min(rect.width * 0.3, Math.max(54 * s, maxLbl + (hasIc ? 32 : 18) * s));
  const axX = rect.x + padX + leftM;
  const axR = rect.x + rect.width - padX;
  const axW = Math.max(40, axR - axX);
  const axY = curY + 6 * s;
  const axB = rect.y + rect.height - (cell.xlabel ? 36 : 24) * s;
  const axH = Math.max(30, axB - axY);
  const toPx = (xv: number): number => axX + ((xv - x0) / Math.max(1e-12, x1 - x0)) * axW;

  // Subtle forecast backdrop tint
  if (cell.prediction_start !== null && cell.prediction_start > x0 && cell.prediction_start < x1) {
    const pxF = toPx(cell.prediction_start);
    ctx.fillStyle = rgbaString(accentHex, 0.05);
    ctx.fillRect(pxF, axY, axR - pxF, axH);
  }

  const xTicks = computeAxisTicks(x0, x1, 6);
  if (cell.grid) {
    ctx.save();
    ctx.beginPath();
    ctx.strokeStyle = rgbaString(mutedHex, 0.14);
    ctx.lineWidth = 1;
    for (const xt of xTicks) {
      const px = toPx(xt);
      ctx.moveTo(px, axY);
      ctx.lineTo(px, axB);
    }
    ctx.stroke();
    ctx.restore();
  }

  const slotH = axH / Math.max(1, cell.lanes.length);
  const barH = Math.max(10 * s, slotH * cell.row_height);
  const hits: StateSegHit[] = [];

  cell.lanes.forEach((ln, lIdx) => {
    const cy = axY + (lIdx + 0.5) * slotH;
    const by0 = cy - barH * 0.5;

    if (ln.icon_id && mergedIcons[ln.icon_id]) {
      drawIconCanvas(ctx, mergedIcons[ln.icon_id]!, rect.x + padX + 9 * s, cy, 7.2 * s, accentHex, 1, false, dpr);
    }
    ctx.save();
    ctx.font = `700 ${Math.max(9.5, Math.round(11 * s))}px ${font}`;
    ctx.fillStyle = rgbaString(inkHex, 0.92);
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    ctx.fillText(truncateCanvasText(ctx, ln.label, leftM - (hasIc ? 26 : 10) * s), axX - 8 * s, cy);
    ctx.restore();

    ln.segments.forEach((seg, sIdx) => {
      const vis = getLegendItemVisibility(cell.id, seg.state);
      if (vis <= 0.01) return;
      const sx0 = toPx(seg.start);
      const sx1Full = toPx(seg.end);
      const swFull = sx1Full - sx0;
      if (swFull < 1.5) return;
      const sw = Math.max(1.5, swFull * vis);

      const baseOp = seg.predicted ? cell.prediction_alpha : 0.9;
      ctx.save();
      if (vis < 0.995) ctx.globalAlpha *= 0.2 + 0.8 * vis;
      ctx.beginPath();
      addRoundedRectSubpath(
        ctx,
        sx0 + 0.5,
        by0,
        Math.max(1, sw - 1),
        barH,
        Math.min(cell.bar_radius * s, sw * 0.35, barH * 0.35),
      );
      ctx.fillStyle = rgbaString(seg.color, baseOp);
      ctx.fill();
      if (seg.predicted) ctx.setLineDash([4 * s, 3 * s]);
      ctx.strokeStyle = rgbaString(lightenHex(seg.color, 0.25), seg.predicted ? 0.78 : 0.45);
      ctx.lineWidth = 1.1;
      ctx.stroke();
      ctx.setLineDash([]);

      if (cell.show_labels && sw > 28 * s) {
        ctx.font = `700 ${Math.max(8.5, Math.round(9.8 * s))}px ${font}`;
        ctx.fillStyle = rgbaString("#ffffff", seg.predicted ? 0.86 : 0.96);
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(truncateCanvasText(ctx, seg.state, sw - 6 * s), sx0 + sw * 0.5, cy);
      }
      ctx.restore();

      hits.push({
        id: `${lIdx}_${sIdx}`,
        lane: ln.label,
        state: seg.state,
        start: seg.start,
        end: seg.end,
        predicted: seg.predicted,
        color: seg.color,
        x: sx0,
        y: by0,
        w: sw,
        h: barH,
      });
    });
  });

  // Vertical Forecast divider line & badge
  if (cell.prediction_start !== null && cell.prediction_start >= x0 && cell.prediction_start <= x1) {
    const pxF = toPx(cell.prediction_start);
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

  // Bottom axis spine & ticks
  ctx.save();
  ctx.beginPath();
  ctx.moveTo(axX, axB);
  ctx.lineTo(axR, axB);
  ctx.strokeStyle = rgbaString(mutedHex, 0.34);
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.font = `500 ${Math.max(9, Math.round(10 * s))}px ${font}`;
  ctx.fillStyle = rgbaString(mutedHex, 0.85);
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (const xt of xTicks) {
    ctx.fillText(formatTickNumber(xt), toPx(xt), axB + 5 * s);
  }
  ctx.restore();

  if (!pointerWorld || rawHover <= 0.01) {
    if (!pointerWorld) clearStickyHoverTarget(cell.id);
    return;
  }
  const active = resolveStickyHoverTarget<string, StateSegHit>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      for (const h of hits) {
        if (wx >= h.x && wx <= h.x + h.w && wy >= h.y && wy <= h.y + h.h) {
          return { id: h.id, target: h };
        }
      }
      return null;
    },
    (id) => hits.find((h) => h.id === id) ?? null,
  );
  if (!active) return;

  const uSuf = cell.unit ? ` ${cell.unit}` : "";
  const rows: Array<[string, string]> = [
    ["State", active.state],
    ["Span", `${formatTickNumber(active.start)} → ${formatTickNumber(active.end)}${uSuf}`],
    ["Duration", `${formatTickNumber(active.end - active.start)}${uSuf}`],
  ];
  if (active.predicted) rows.push(["Type", cell.prediction_label]);

  const tipArea: PlotArea = {
    x: rect.x + 8,
    y: rect.y + 8,
    width: rect.width - 16,
    height: rect.height - 16,
  };
  renderKeyValueTooltip(ctx, tipArea, {
    anchorX: active.x + active.w * 0.5,
    anchorY: active.y + active.h * 0.5,
    offsetX: 12,
    accentColor: active.color,
    title: active.lane,
    rows,
    font,
    alpha: Math.max(0.86, hover),
  });
}
