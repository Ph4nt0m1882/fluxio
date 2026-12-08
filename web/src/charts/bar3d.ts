import type { GridRect } from "../layout";
import type { Bar3DCellSpec } from "../protocol";
import { rgbaString, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  formatTickNumber,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
} from "./axis2d";
import { sampleFieldColormap as sampleFieldColormapHex } from "./field2d";
import { renderSpace3DScaffold, shadeHexColor } from "./space3d";

export function renderBar3DChart(
  ctx: CanvasRenderingContext2D,
  cell: Bar3DCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  _playing: boolean,
  pointerWorld: { x: number; y: number } | null,
): void {
  const alpha = Math.max(0.1, Math.min(1, cell.alpha));
  const barTargets: Array<{
    idx: number;
    depth: number;
    cx: number;
    cy: number;
    xv: number;
    yv: number;
    val: number;
    baseHex: string;
    capPts: Array<{ x: number; y: number }>;
  }> = [];

  const vp = renderSpace3DScaffold(ctx, cell, rect, cs, rawHover, (v) => {
    const vSpan = Math.max(1e-12, v.vmax - v.vmin);
    const phi = ((v.azim + 90) * Math.PI) / 180;
    const sinP = Math.sin(phi);
    const cosP = Math.cos(phi);
    const zDir = v.bz < 0 ? 1 : -1;

    // Sort variable-height prisms strictly by horizontal camera depth `ry = nx*sin(phi) + ny*cos(phi)`
    // so taller back bars never jump in front of shorter front bars at steep camera elevations!
    const sorted = cell.bars
      .map((b, idx) => {
        const cx3 = b[0] + 0.5 * b[3];
        const cy3 = b[1] + 0.5 * b[4];
        const cz3 = b[2] + 0.5 * b[5];
        const p = v.projData(cx3, cy3, cz3);
        const ry = v.normX(cx3) * sinP + v.normY(cy3) * cosP;
        return { idx, b, depth: ry, zTie: -zDir * b[2], cx: p.x, cy: p.y, cx3, cy3 };
      })
      .sort((a, b) => (b.depth !== a.depth ? b.depth - a.depth : b.zTie - a.zTie));

    ctx.lineJoin = "round";
    ctx.lineWidth = 0.85;

    for (const item of sorted) {
      const [x0, y0, z0, dx, dy, dz, val, cOv] = item.b;
      const x1 = x0 + dx;
      const y1 = y0 + dy;
      const z1 = z0 + dz;
      const baseHex =
        cOv || sampleFieldColormapHex(Math.max(0, Math.min(1, (val - v.vmin) / vSpan)), cell.cmap);
      const edgeHex = cell.edgecolor || shadeHexColor(baseHex, 0.5);

      const drawQuadIfFront = (
        pts: Array<{ x: number; y: number }>,
        shade: number,
      ): boolean => {
        const cross =
          (pts[1]!.x - pts[0]!.x) * (pts[2]!.y - pts[0]!.y) -
          (pts[1]!.y - pts[0]!.y) * (pts[2]!.x - pts[0]!.x);
        if (cross >= -1e-4) return false;
        ctx.fillStyle = rgbaString(shadeHexColor(baseHex, shade), alpha);
        ctx.strokeStyle = rgbaString(edgeHex, Math.min(1, alpha * 0.85));
        ctx.beginPath();
        ctx.moveTo(pts[0]!.x, pts[0]!.y);
        for (let k = 1; k < pts.length; k++) ctx.lineTo(pts[k]!.x, pts[k]!.y);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
        return true;
      };

      // Perspective-exact 6-face outward-CCW back-face culling (never hollow from below or extreme angles)
      drawQuadIfFront(
        [v.projData(x0, y1, z0), v.projData(x0, y0, z0), v.projData(x0, y0, z1), v.projData(x0, y1, z1)],
        0.86,
      );
      drawQuadIfFront(
        [v.projData(x1, y0, z0), v.projData(x1, y1, z0), v.projData(x1, y1, z1), v.projData(x1, y0, z1)],
        0.82,
      );
      drawQuadIfFront(
        [v.projData(x0, y0, z0), v.projData(x1, y0, z0), v.projData(x1, y0, z1), v.projData(x0, y0, z1)],
        0.74,
      );
      drawQuadIfFront(
        [v.projData(x1, y1, z0), v.projData(x0, y1, z0), v.projData(x0, y1, z1), v.projData(x1, y1, z1)],
        0.68,
      );
      const botPts = [
        v.projData(x0, y0, z0),
        v.projData(x0, y1, z0),
        v.projData(x1, y1, z0),
        v.projData(x1, y0, z0),
      ];
      const topPts = [
        v.projData(x0, y0, z1),
        v.projData(x1, y0, z1),
        v.projData(x1, y1, z1),
        v.projData(x0, y1, z1),
      ];
      const drewBot = drawQuadIfFront(botPts, 0.62);
      drawQuadIfFront(topPts, 1.08);
      const capPts = drewBot ? botPts : topPts;

      barTargets.push({
        idx: item.idx,
        depth: item.depth,
        cx: 0.25 * (capPts[0]!.x + capPts[1]!.x + capPts[2]!.x + capPts[3]!.x),
        cy: 0.25 * (capPts[0]!.y + capPts[1]!.y + capPts[2]!.y + capPts[3]!.y),
        xv: item.cx3,
        yv: item.cy3,
        val,
        baseHex,
        capPts,
      });
    }
  });

  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }
  const byId = new Map(barTargets.map((t) => [`b_${t.idx}`, t]));
  const hit = resolveStickyHoverTarget<string, (typeof barTargets)[number]>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      let best: (typeof barTargets)[number] | null = null;
      let bestD2 = 24 * 24;
      for (let i = barTargets.length - 1; i >= 0; i--) {
        const t = barTargets[i]!;
        const d2 = (t.cx - wx) ** 2 + (t.cy - wy) ** 2;
        if (d2 < bestD2) {
          bestD2 = d2;
          best = t;
        }
      }
      return best ? { id: `b_${best.idx}`, target: best } : null;
    },
    (id) => byId.get(id) ?? null,
  );
  if (!hit) return;

  ctx.save();
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 2;
  ctx.beginPath();
  ctx.moveTo(hit.capPts[0]!.x, hit.capPts[0]!.y);
  for (let k = 1; k < hit.capPts.length; k++) ctx.lineTo(hit.capPts[k]!.x, hit.capPts[k]!.y);
  ctx.closePath();
  ctx.stroke();
  ctx.restore();

  renderKeyValueTooltip(ctx, rect, {
    anchorX: hit.cx,
    anchorY: hit.cy,
    accentColor: hit.baseHex,
    title: cell.label || "Bar3D",
    rows: [
      [cell.zlabel || "Value", formatTickNumber(hit.val)],
      [cell.xlabel || "X", formatTickNumber(hit.xv)],
      [cell.ylabel || "Y", formatTickNumber(hit.yv)],
    ],
    highlightRowIndex: 0,
    font: vp.fontFam,
    alpha: 0.96,
  });
}
