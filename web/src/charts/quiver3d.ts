import type { GridRect } from "../layout";
import type { Quiver3DCellSpec } from "../protocol";
import { rgbaString, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  formatTickNumber,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
} from "./axis2d";
import { sampleFieldColormap as sampleFieldColormapHex } from "./field2d";
import { renderSpace3DScaffold } from "./space3d";

export function renderQuiver3DChart(
  ctx: CanvasRenderingContext2D,
  cell: Quiver3DCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  _playing: boolean,
  pointerWorld: { x: number; y: number } | null,
): void {
  const alpha = Math.max(0.1, Math.min(1, cell.alpha));
  const fixedCol = cell.arrow_color || cs.accent;
  const drawn: Array<{
    idx: number;
    depth: number;
    x0: number;
    y0: number;
    x1: number;
    y1: number;
    col: string;
    arr: [number, number, number, number, number, number, number, number];
  }> = [];

  const vp = renderSpace3DScaffold(ctx, cell, rect, cs, rawHover, (v) => {
    const vSpan = Math.max(1e-12, v.vmax - v.vmin);
    for (let i = 0; i < cell.arrows.length; i++) {
      const arr = cell.arrows[i]!;
      const p0 = v.projData(arr[0], arr[1], arr[2]);
      const p1 = v.projData(arr[3], arr[4], arr[5]);
      const col = cell.use_cmap
        ? sampleFieldColormapHex(Math.max(0, Math.min(1, (arr[7] - v.vmin) / vSpan)), cell.cmap)
        : fixedCol;
      drawn.push({
        idx: i,
        depth: 0.5 * (p0.z + p1.z),
        x0: p0.x,
        y0: p0.y,
        x1: p1.x,
        y1: p1.y,
        col,
        arr,
      });
    }

    drawn.sort((a, b) => b.depth - a.depth);
    ctx.lineCap = "round";
    ctx.lineWidth = Math.max(0.8, cell.linewidth);

    for (const d of drawn) {
      const cStr = rgbaString(d.col, alpha);
      ctx.strokeStyle = cStr;
      ctx.beginPath();
      ctx.moveTo(d.x0, d.y0);
      ctx.lineTo(d.x1, d.y1);
      ctx.stroke();

      const dx = d.x1 - d.x0;
      const dy = d.y1 - d.y0;
      const ln = Math.hypot(dx, dy);
      if (ln >= 2) {
        const ux = dx / ln;
        const uy = dy / ln;
        const px = -uy;
        const py = ux;
        const hl = Math.min(8.5 * v.fscale, Math.max(3.5 * v.fscale, ln * 0.34));
        const hw = hl * 0.42;
        const bx = d.x1 - ux * hl;
        const by = d.y1 - uy * hl;
        ctx.fillStyle = cStr;
        ctx.beginPath();
        ctx.moveTo(d.x1, d.y1);
        ctx.lineTo(bx + px * hw, by + py * hw);
        ctx.lineTo(bx - px * hw, by - py * hw);
        ctx.closePath();
        ctx.fill();
      }
    }
  });

  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }
  const byId = new Map(drawn.map((d) => [`q_${d.idx}`, d]));
  const hit = resolveStickyHoverTarget<string, (typeof drawn)[number]>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      let best: (typeof drawn)[number] | null = null;
      let bestD2 = 20 * 20;
      for (let i = drawn.length - 1; i >= 0; i--) {
        const d = drawn[i]!;
        const mx = 0.5 * (d.x0 + d.x1);
        const my = 0.5 * (d.y0 + d.y1);
        const d2 = (mx - wx) ** 2 + (my - wy) ** 2;
        if (d2 < bestD2) {
          bestD2 = d2;
          best = d;
        }
      }
      return best ? { id: `q_${best.idx}`, target: best } : null;
    },
    (id) => byId.get(id) ?? null,
  );
  if (!hit) return;

  ctx.save();
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = cell.linewidth + 1.4;
  ctx.beginPath();
  ctx.moveTo(hit.x0, hit.y0);
  ctx.lineTo(hit.x1, hit.y1);
  ctx.stroke();
  ctx.restore();

  renderKeyValueTooltip(ctx, rect, {
    anchorX: hit.x1,
    anchorY: hit.y1,
    accentColor: hit.col,
    title: cell.label || "Quiver3D",
    rows: [
      [cell.colorbar_label || "|v|", formatTickNumber(hit.arr[6])],
      [cell.xlabel || "X", formatTickNumber(hit.arr[0])],
      [cell.ylabel || "Y", formatTickNumber(hit.arr[1])],
      [cell.zlabel || "Z", formatTickNumber(hit.arr[2])],
    ],
    highlightRowIndex: 0,
    font: vp.fontFam,
    alpha: 0.96,
  });
}
