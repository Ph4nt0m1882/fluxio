import type { GridRect } from "../layout";
import type { VoxelsCellSpec } from "../protocol";
import { rgbaString, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  formatTickNumber,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
} from "./axis2d";
import { sampleFieldColormap as sampleFieldColormapHex } from "./field2d";
import { renderSpace3DScaffold, shadeHexColor } from "./space3d";

function pointInQuad(
  px: number,
  py: number,
  q: Array<{ x: number; y: number }>,
): boolean {
  let sign = 0;
  for (let i = 0; i < 4; i++) {
    const a = q[i]!;
    const b = q[(i + 1) % 4]!;
    const cross = (b.x - a.x) * (py - a.y) - (b.y - a.y) * (px - a.x);
    if (Math.abs(cross) < 1e-6) continue;
    const s = cross > 0 ? 1 : -1;
    if (sign === 0) sign = s;
    else if (sign !== s) return false;
  }
  return sign !== 0;
}

export function renderVoxelsChart(
  ctx: CanvasRenderingContext2D,
  cell: VoxelsCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  _playing: boolean,
  pointerWorld: { x: number; y: number } | null,
): void {
  const alpha = Math.max(0.1, Math.min(1, cell.alpha));
  const halfG = 0.5 * Math.max(0, Math.min(0.38, cell.gap));
  const voxTargets: Array<{
    uid: string;
    cx: number;
    cy: number;
    ix: number;
    iy: number;
    iz: number;
    val: number;
    baseHex: string;
    quads: Array<Array<{ x: number; y: number }>>;
  }> = [];

  const vp = renderSpace3DScaffold(ctx, cell, rect, cs, rawHover, (v) => {
    const vSpan = Math.max(1e-12, v.vmax - v.vmin);
    const sorted = cell.voxels
      .map((vx) => {
        const p = v.projData(vx[0] + 0.5, vx[1] + 0.5, vx[2] + 0.5);
        return { vx, depth: p.z, cx: p.x, cy: p.y };
      })
      .sort((a, b) => b.depth - a.depth);

    ctx.lineJoin = "round";
    ctx.lineWidth = 0.75;

    for (const item of sorted) {
      const [ix, iy, iz, mask, val, cOv] = item.vx;
      const x0 = ix + halfG;
      const x1 = ix + 1 - halfG;
      const y0 = iy + halfG;
      const y1 = iy + 1 - halfG;
      const z0 = iz + halfG;
      const z1 = iz + 1 - halfG;

      const baseHex =
        cOv || sampleFieldColormapHex(Math.max(0, Math.min(1, (val - v.vmin) / vSpan)), cell.cmap);
      const edgeHex = cell.edgecolor || shadeHexColor(baseHex, 0.48);
      const visibleQuads: Array<Array<{ x: number; y: number }>> = [];

      const drawQuadIfFront = (
        pts: Array<{ x: number; y: number }>,
        shade: number,
      ): boolean => {
        const cross =
          (pts[1]!.x - pts[0]!.x) * (pts[2]!.y - pts[0]!.y) -
          (pts[1]!.y - pts[0]!.y) * (pts[2]!.x - pts[0]!.x);
        if (cross >= -1e-4) return false;
        ctx.fillStyle = rgbaString(shadeHexColor(baseHex, shade), alpha);
        ctx.strokeStyle = rgbaString(edgeHex, Math.min(1, alpha * 0.82));
        ctx.beginPath();
        ctx.moveTo(pts[0]!.x, pts[0]!.y);
        for (let k = 1; k < pts.length; k++) ctx.lineTo(pts[k]!.x, pts[k]!.y);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
        visibleQuads.push(pts);
        return true;
      };

      if (mask & 1) {
        drawQuadIfFront([v.projData(x0, y1, z0), v.projData(x0, y0, z0), v.projData(x0, y0, z1), v.projData(x0, y1, z1)], 0.88);
      }
      if (mask & 2) {
        drawQuadIfFront([v.projData(x1, y0, z0), v.projData(x1, y1, z0), v.projData(x1, y1, z1), v.projData(x1, y0, z1)], 0.84);
      }
      if (mask & 4) {
        drawQuadIfFront([v.projData(x0, y0, z0), v.projData(x1, y0, z0), v.projData(x1, y0, z1), v.projData(x0, y0, z1)], 0.74);
      }
      if (mask & 8) {
        drawQuadIfFront([v.projData(x1, y1, z0), v.projData(x0, y1, z0), v.projData(x0, y1, z1), v.projData(x1, y1, z1)], 0.68);
      }
      if (mask & 16) {
        drawQuadIfFront([v.projData(x0, y0, z0), v.projData(x0, y1, z0), v.projData(x1, y1, z0), v.projData(x1, y0, z0)], 0.62);
      }
      if (mask & 32) {
        drawQuadIfFront([v.projData(x0, y0, z1), v.projData(x1, y0, z1), v.projData(x1, y1, z1), v.projData(x0, y1, z1)], 1.08);
      }

      if (visibleQuads.length > 0) {
        voxTargets.push({
          uid: `${ix}_${iy}_${iz}`,
          cx: item.cx,
          cy: item.cy,
          ix,
          iy,
          iz,
          val,
          baseHex,
          quads: visibleQuads,
        });
      }
    }
  });

  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }
  const byUid = new Map(voxTargets.map((t) => [t.uid, t]));
  const hit = resolveStickyHoverTarget<string, (typeof voxTargets)[number]>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      // Exact front-to-back quad hit-testing so we always pick the visible voxel under the cursor
      for (let i = voxTargets.length - 1; i >= 0; i--) {
        const t = voxTargets[i]!;
        for (const q of t.quads) {
          if (pointInQuad(wx, wy, q)) {
            return { id: t.uid, target: t };
          }
        }
      }
      return null;
    },
    (id) => byUid.get(id) ?? null,
  );
  if (!hit) return;

  // Render a 1.18x magnified 3D cube pop-out with crisp white outline for the hovered voxel
  const magHalf = (0.5 - halfG) * 1.18;
  const cx3 = hit.ix + 0.5;
  const cy3 = hit.iy + 0.5;
  const cz3 = hit.iz + 0.5;
  const hx0 = cx3 - magHalf;
  const hx1 = cx3 + magHalf;
  const hy0 = cy3 - magHalf;
  const hy1 = cy3 + magHalf;
  const hz0 = cz3 - magHalf;
  const hz1 = cz3 + magHalf;

  const popFaces: Array<{ pts: Array<{ x: number; y: number }>; shade: number }> = [
    { pts: [vp.projData(hx0, hy1, hz0), vp.projData(hx0, hy0, hz0), vp.projData(hx0, hy0, hz1), vp.projData(hx0, hy1, hz1)], shade: 1.02 },
    { pts: [vp.projData(hx1, hy0, hz0), vp.projData(hx1, hy1, hz0), vp.projData(hx1, hy1, hz1), vp.projData(hx1, hy0, hz1)], shade: 0.98 },
    { pts: [vp.projData(hx0, hy0, hz0), vp.projData(hx1, hy0, hz0), vp.projData(hx1, hy0, hz1), vp.projData(hx0, hy0, hz1)], shade: 0.88 },
    { pts: [vp.projData(hx1, hy1, hz0), vp.projData(hx0, hy1, hz0), vp.projData(hx0, hy1, hz1), vp.projData(hx1, hy1, hz1)], shade: 0.82 },
    { pts: [vp.projData(hx0, hy0, hz0), vp.projData(hx0, hy1, hz0), vp.projData(hx1, hy1, hz0), vp.projData(hx1, hy0, hz0)], shade: 0.76 },
    { pts: [vp.projData(hx0, hy0, hz1), vp.projData(hx1, hy0, hz1), vp.projData(hx1, hy1, hz1), vp.projData(hx0, hy1, hz1)], shade: 1.22 },
  ];

  ctx.save();
  ctx.lineJoin = "round";
  ctx.lineWidth = 1.65;
  for (const pf of popFaces) {
    const pts = pf.pts;
    const cross =
      (pts[1]!.x - pts[0]!.x) * (pts[2]!.y - pts[0]!.y) -
      (pts[1]!.y - pts[0]!.y) * (pts[2]!.x - pts[0]!.x);
    if (cross >= -1e-4) continue;
    ctx.fillStyle = rgbaString(shadeHexColor(hit.baseHex, pf.shade), 0.98);
    ctx.strokeStyle = rgbaString("#ffffff", 0.92);
    ctx.beginPath();
    ctx.moveTo(pts[0]!.x, pts[0]!.y);
    for (let k = 1; k < pts.length; k++) ctx.lineTo(pts[k]!.x, pts[k]!.y);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();
  }
  ctx.restore();

  renderKeyValueTooltip(ctx, rect, {
    anchorX: hit.cx,
    anchorY: hit.cy,
    accentColor: hit.baseHex,
    title: cell.label || `Voxels (${cell.shape.join("×")})`,
    rows: [
      ["Voxel", `(${hit.ix}, ${hit.iy}, ${hit.iz})`],
      [cell.colorbar_label || "Value", formatTickNumber(hit.val)],
    ],
    highlightRowIndex: 0,
    font: vp.fontFam,
    alpha: 0.96,
  });
}
