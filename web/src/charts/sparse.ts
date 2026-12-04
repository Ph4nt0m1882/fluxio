import type { GridRect } from "../layout";
import type { SparseCellSpec } from "../protocol";
import {
  hexToRgb,
  MONOSPACE_STACK,
  rgbaString,
  type ResolvedCellStyle,
} from "../themes";
import {
  clearStickyHoverTarget,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  truncateCanvasText,
} from "./axis2d";
import { computeCardUiScale, renderCardSurfaceAndFrame } from "./base";
import { sampleFieldColormap } from "./field2d";

function mixHex(a: string, b: string, t: number): string {
  const [r1, g1, b1] = hexToRgb(a);
  const [r2, g2, b2] = hexToRgb(b);
  const p = Math.max(0, Math.min(1, t));
  const r = Math.round(r1 + (r2 - r1) * p);
  const g = Math.round(g1 + (g2 - g1) * p);
  const bl = Math.round(b1 + (b2 - b1) * p);
  return `#${r.toString(16).padStart(2, "0")}${g.toString(16).padStart(2, "0")}${bl.toString(16).padStart(2, "0")}`;
}

export interface SparseLayout {
  mx0: number;
  my0: number;
  cellPx: number;
  mw: number;
  mh: number;
  margPx: number;
}

export function computeSparseLayout(
  rect: GridRect,
  bRows: number,
  bCols: number,
  hasHeader: boolean,
  marginals: boolean,
  s: number,
): SparseLayout {
  const topPad = (hasHeader ? 48 : 18) * s;
  const margPx = marginals ? 22 * s : 0;
  const leftPad = 36 * s;
  const rightPad = 18 * s + (marginals ? margPx + 6 * s : 0);
  const botPad = 18 * s + (marginals ? margPx + 6 * s : 0);
  const availW = Math.max(32 * s, rect.width - leftPad - rightPad);
  const availH = Math.max(32 * s, rect.height - topPad - botPad);
  const cellPx = Math.min(availW / Math.max(1, bCols), availH / Math.max(1, bRows));
  const mw = cellPx * bCols;
  const mh = cellPx * bRows;
  const mx0 = rect.x + leftPad + (availW - mw) * 0.5;
  const my0 = rect.y + topPad + (availH - mh) * 0.5;
  return { mx0, my0, cellPx, mw, mh, margPx };
}

interface SparseHoverTarget {
  br: number;
  bc: number;
  cnt: number;
  dens: number;
  color: string;
  cx: number;
  cy: number;
}

export function renderSparseChart(
  ctx: CanvasRenderingContext2D,
  cell: SparseCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  _playing: boolean,
  pointerWorld: { x: number; y: number } | null,
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const s = cs.font_scale * computeCardUiScale(rect.width, rect.height);
  const isRev = cs.variant === "reverse";
  const isMono = cs.variant === "text";
  const font = isMono ? MONOSPACE_STACK : cs.font;
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const inkAlpha = isRev ? cs.muted_opacity : 0.85;
  const baseCol = cell.color ?? cs.accent;

  const titleText = cell.label.trim();
  ctx.save();
  if (titleText) {
    ctx.font = `700 ${Math.round(13 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, cs.text_opacity);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(truncateCanvasText(ctx, titleText, rect.width - 36 * s), rect.x + 18 * s, rect.y + 11 * s);
  }
  if (cell.show_stats) {
    const statStr = `nnz=${cell.nnz} · ${(cell.sparsity * 100).toFixed(1)}% sparse · ${cell.pattern}`;
    ctx.font = `700 ${Math.max(8, Math.round(8.8 * s))}px ${MONOSPACE_STACK}`;
    ctx.fillStyle = rgbaString(baseCol, 0.92);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(
      truncateCanvasText(ctx, statStr, rect.width - 36 * s),
      rect.x + 18 * s,
      rect.y + (titleText ? 28 : 12) * s,
    );
  }
  ctx.restore();

  const bRows = Math.max(1, cell.block_rows);
  const bCols = Math.max(1, cell.block_cols);
  const { mx0, my0, cellPx, mw, mh, margPx } = computeSparseLayout(
    rect,
    bRows,
    bCols,
    Boolean(titleText || cell.show_stats),
    cell.marginals,
    s,
  );

  ctx.save();
  if (!cs.no_bg) {
    ctx.fillStyle = rgbaString(isRev ? cs.reverse_ink : "#090d16", isRev ? 0.08 : 0.36);
    ctx.fillRect(mx0, my0, mw, mh);
  }

  // Subtle diagonal guide on square matrices
  if (cell.nrows === cell.ncols) {
    ctx.beginPath();
    ctx.moveTo(mx0, my0);
    ctx.lineTo(mx0 + mw, my0 + mh);
    ctx.strokeStyle = rgbaString(inkBase, 0.16);
    ctx.lineWidth = 0.9 * s;
    ctx.stroke();
  }

  const padIn = cellPx >= 6 * s ? cellPx * 0.08 : 0;
  const blockMap = new Map<string, SparseHoverTarget>();
  for (const [br, bc, cnt, dens] of cell.blocks) {
    const x0 = mx0 + bc * cellPx + padIn;
    const y0 = my0 + br * cellPx + padIn;
    const bw = Math.max(1, cellPx - padIn * 2);
    const colHex = cell.use_cmap
      ? sampleFieldColormap(0.15 + 0.85 * dens, cell.cmap)
      : mixHex("#1e293b", baseCol, 0.35 + 0.65 * Math.pow(dens, 0.65));
    ctx.fillStyle = rgbaString(colHex, 0.96);
    ctx.fillRect(x0, y0, bw, bw);
    blockMap.set(`${br}_${bc}`, {
      br,
      bc,
      cnt,
      dens,
      color: colHex,
      cx: mx0 + (bc + 0.5) * cellPx,
      cy: my0 + (br + 0.5) * cellPx,
    });
  }

  // Outer border & index ticks
  ctx.strokeStyle = rgbaString(inkBase, 0.45);
  ctx.lineWidth = 1.2;
  ctx.strokeRect(mx0, my0, mw, mh);

  ctx.font = `500 ${Math.max(8, Math.round(8.8 * s))}px ${MONOSPACE_STACK}`;
  ctx.fillStyle = rgbaString(inkBase, inkAlpha);
  ctx.textAlign = "right";
  ctx.textBaseline = "top";
  ctx.fillText("0", mx0 - 5 * s, my0 + 1 * s);
  ctx.textBaseline = "bottom";
  ctx.fillText(String(cell.nrows - 1), mx0 - 5 * s, my0 + mh - 1 * s);
  ctx.fillStyle = rgbaString(inkBase, inkAlpha * 0.85);
  ctx.fillText(`${cell.nrows}×${cell.ncols}`, mx0 + mw, my0 - 4 * s);

  // Marginal density bars
  if (cell.marginals && margPx > 4) {
    ctx.fillStyle = rgbaString(baseCol, 0.62);
    const rx0 = mx0 + mw + 6 * s;
    cell.row_marginal.forEach((frac, i) => {
      if (frac > 0) {
        ctx.fillRect(rx0, my0 + i * cellPx, Math.max(1, frac * margPx), Math.max(0.8, cellPx - 0.3));
      }
    });
    const by0 = my0 + mh + 6 * s;
    cell.col_marginal.forEach((frac, j) => {
      if (frac > 0) {
        ctx.fillRect(mx0 + j * cellPx, by0, Math.max(0.8, cellPx - 0.3), Math.max(1, frac * margPx));
      }
    });
  }
  ctx.restore();

  // Sticky hover tooltip
  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }

  const active = resolveStickyHoverTarget<string, SparseHoverTarget>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      if (wx < mx0 || wx > mx0 + mw || wy < my0 || wy > my0 + mh) return null;
      const bc = Math.floor((wx - mx0) / cellPx);
      const br = Math.floor((wy - my0) / cellPx);
      const id = `${br}_${bc}`;
      const tgt = blockMap.get(id);
      return tgt ? { id, target: tgt } : null;
    },
    (id) => blockMap.get(id) ?? null,
  );

  if (active) {
    ctx.save();
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 1.8;
    ctx.strokeRect(
      mx0 + active.bc * cellPx,
      my0 + active.br * cellPx,
      Math.max(2, cellPx),
      Math.max(2, cellPx),
    );
    ctx.restore();

    const r0 = Math.floor((active.br * cell.nrows) / bRows);
    const r1 = Math.max(r0, Math.floor(((active.br + 1) * cell.nrows) / bRows) - 1);
    const c0 = Math.floor((active.bc * cell.ncols) / bCols);
    const c1 = Math.max(c0, Math.floor(((active.bc + 1) * cell.ncols) / bCols) - 1);
    const rLbl = r0 === r1 ? `${r0}` : `${r0}..${r1}`;
    const cLbl = c0 === c1 ? `${c0}` : `${c0}..${c1}`;

    renderKeyValueTooltip(ctx, rect, {
      anchorX: active.cx,
      anchorY: active.cy,
      accentColor: active.color,
      title: `Block [${rLbl}, ${cLbl}]`,
      rows: [
        ["Non-zeros", String(active.cnt)],
        ["Block density", `${(active.dens * 100).toFixed(1)}%`],
        ["Bandwidth", `(${cell.bandwidth[0]}, ${cell.bandwidth[1]})`],
      ],
      highlightRowIndex: 0,
      font,
      alpha: 0.96,
    });
  }
}
