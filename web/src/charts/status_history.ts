import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import type { IconSpec, StatusHistoryCellSpec } from "../protocol";
import { MONOSPACE_STACK, rgbaString, smoothstep, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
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

interface StatusCellHit {
  id: string;
  rowLabel: string;
  colLabel: string;
  state: string;
  predicted: boolean;
  color: string;
  x: number;
  y: number;
  w: number;
  h: number;
}

export function renderStatusHistoryChart(
  ctx: CanvasRenderingContext2D,
  cell: StatusHistoryCellSpec,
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

  const nRows = cell.rows.length;
  const nCols = cell.columns.length;
  if (nRows === 0 || nCols === 0) return;

  const hasIc = cell.rows.some((r) => Boolean(r.icon_id && mergedIcons[r.icon_id]));
  ctx.save();
  ctx.font = `700 ${Math.max(9.5, Math.round(11 * s))}px ${font}`;
  let maxLbl = 40 * s;
  for (const r of cell.rows) maxLbl = Math.max(maxLbl, ctx.measureText(r.label).width);
  ctx.restore();

  const leftM = Math.min(rect.width * 0.28, Math.max(54 * s, maxLbl + (hasIc ? 32 : 18) * s));
  const gx0 = rect.x + padX + leftM;
  const gx1 = rect.x + rect.width - padX;
  const gw = Math.max(40, gx1 - gx0);
  const gy0 = curY + 8 * s;
  const gy1 = rect.y + rect.height - 26 * s;
  const gh = Math.max(30, gy1 - gy0);

  const cw = gw / nCols;
  const ch = gh / nRows;
  const gapX = Math.min(4 * s, cw * 0.14);
  const gapY = Math.min(5 * s, ch * 0.18);

  if (cell.prediction_start_col !== null && cell.prediction_start_col > 0 && cell.prediction_start_col < nCols) {
    const pxF = gx0 + cell.prediction_start_col * cw;
    ctx.fillStyle = rgbaString(accentHex, 0.05);
    ctx.fillRect(pxF, gy0, gx1 - pxF, gh);
  }

  const hits: StatusCellHit[] = [];

  cell.rows.forEach((rObj, ri) => {
    const cy = gy0 + (ri + 0.5) * ch;
    if (rObj.icon_id && mergedIcons[rObj.icon_id]) {
      drawIconCanvas(ctx, mergedIcons[rObj.icon_id]!, rect.x + padX + 9 * s, cy, 7.2 * s, accentHex, 1, false, dpr);
    }
    ctx.save();
    ctx.font = `700 ${Math.max(9.5, Math.round(11 * s))}px ${font}`;
    ctx.fillStyle = rgbaString(inkHex, 0.92);
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    ctx.fillText(truncateCanvasText(ctx, rObj.label, leftM - (hasIc ? 26 : 10) * s), gx0 - 8 * s, cy);
    ctx.restore();

    rObj.cells.forEach((cObj, ci) => {
      const vis = cObj.state ? getLegendItemVisibility(cell.id, cObj.state) : 1;
      if (vis <= 0.01) return;
      const bwFull = Math.max(2, cw - gapX);
      const bhFull = Math.max(2, ch - gapY);
      const bw = bwFull * vis;
      const bh = bhFull * vis;
      const cx0 = gx0 + ci * cw + gapX * 0.5 + (bwFull - bw) * 0.5;
      const cy0 = gy0 + ri * ch + gapY * 0.5 + (bhFull - bh) * 0.5;
      const baseOp = cObj.predicted ? cell.prediction_alpha : 0.9;

      ctx.save();
      if (vis < 0.995) ctx.globalAlpha *= 0.2 + 0.8 * vis;
      ctx.beginPath();
      addRoundedRectSubpath(
        ctx,
        cx0,
        cy0,
        bw,
        bh,
        Math.min(cell.cell_radius * s, bw * 0.3, bh * 0.3),
      );
      ctx.fillStyle = rgbaString(cObj.color, baseOp);
      ctx.fill();
      if (cObj.predicted) ctx.setLineDash([3 * s, 2.5 * s]);
      ctx.strokeStyle = rgbaString(lightenHex(cObj.color, 0.25), cObj.predicted ? 0.78 : 0.35);
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.setLineDash([]);

      if (cell.show_values && bw > 22 * s && bh > 14 * s && cObj.state) {
        ctx.font = `700 ${Math.max(8, Math.round(9.5 * s))}px ${font}`;
        ctx.fillStyle = rgbaString("#ffffff", cObj.predicted ? 0.86 : 0.96);
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(truncateCanvasText(ctx, cObj.state, bw - 4 * s), cx0 + bw * 0.5, cy0 + bh * 0.5);
      }
      ctx.restore();

      hits.push({
        id: `${ri}_${ci}`,
        rowLabel: rObj.label,
        colLabel: cell.columns[ci] ?? `#${ci + 1}`,
        state: cObj.state,
        predicted: cObj.predicted,
        color: cObj.color,
        x: cx0,
        y: cy0,
        w: bw,
        h: bh,
      });
    });
  });

  if (cell.prediction_start_col !== null && cell.prediction_start_col > 0 && cell.prediction_start_col < nCols) {
    const pxF = gx0 + cell.prediction_start_col * cw;
    ctx.save();
    ctx.beginPath();
    ctx.setLineDash([5 * s, 4 * s]);
    ctx.moveTo(pxF, gy0);
    ctx.lineTo(pxF, gy1);
    ctx.strokeStyle = rgbaString(accentHex, 0.85);
    ctx.lineWidth = 1.5;
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.font = `700 ${Math.max(8.5, Math.round(9.5 * s))}px ${font}`;
    const tw = ctx.measureText(cell.prediction_label).width;
    const bw = tw + 12 * s;
    const bh = 16 * s;
    const bx = Math.min(gx1 - bw - 2 * s, pxF + 4 * s);
    ctx.beginPath();
    addRoundedRectSubpath(ctx, bx, gy0 - bh * 0.4, bw, bh, 4 * s);
    ctx.fillStyle = "rgba(15, 23, 42, 0.88)";
    ctx.fill();
    ctx.strokeStyle = rgbaString(accentHex, 0.78);
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = accentHex;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(cell.prediction_label, bx + bw * 0.5, gy0 + bh * 0.1);
    ctx.restore();
  }

  // Column labels
  ctx.save();
  ctx.font = `500 ${Math.max(8.5, Math.round(9.5 * s))}px ${font}`;
  ctx.fillStyle = rgbaString(mutedHex, 0.84);
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  const stride = Math.max(1, Math.floor(nCols / Math.max(2, gw / (38 * s))));
  for (let ci = 0; ci < nCols; ci += stride) {
    ctx.fillText(cell.columns[ci] ?? "", gx0 + (ci + 0.5) * cw, gy1 + 6 * s);
  }
  ctx.restore();

  if (!pointerWorld || rawHover <= 0.01) {
    if (!pointerWorld) clearStickyHoverTarget(cell.id);
    return;
  }
  const active = resolveStickyHoverTarget<string, StatusCellHit>(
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

  const rows: Array<[string, string]> = [
    ["Bucket", active.colLabel],
    ["Status", active.state || "—"],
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
    title: active.rowLabel,
    rows,
    font,
    alpha: Math.max(0.86, hover),
  });
}
