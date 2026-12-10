import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import type { IconSpec, Scatter3DCellSpec } from "../protocol";
import { rgbaString, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  formatTickNumber,
  getLegendItemVisibility,
  isLegendItemHidden,
  registerLegendHitBoxes,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  type LegendHitBox,
} from "./axis2d";
import { sampleFieldColormap as sampleFieldColormapHex } from "./field2d";
import { renderSpace3DScaffold, shadeHexColor } from "./space3d";

export function renderScatter3DChart(
  ctx: CanvasRenderingContext2D,
  cell: Scatter3DCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  _playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  iconsMap: Record<string, IconSpec> = {},
): void {
  const alpha = Math.max(0.1, Math.min(1, cell.alpha));
  const drawnPts: Array<{
    uid: string;
    depth: number;
    px: number;
    py: number;
    rad: number;
    col: string;
    xv: number;
    yv: number;
    zv: number;
    cv: number | null;
    seriesLabel: string;
    iconId: string | null;
  }> = [];

  const vp = renderSpace3DScaffold(ctx, cell, rect, cs, rawHover, (v) => {
    const zFloor = v.zMin;
    const vSpan = Math.max(1e-12, v.vmax - v.vmin);
    const tFade = Math.max(0, Math.min(1, (86 - Math.abs(v.elev)) / 14));
    const shadowFade = tFade * tFade * (3 - 2 * tFade);

    for (let sIdx = 0; sIdx < cell.series.length; sIdx++) {
      const s = cell.series[sIdx]!;
      const vis = s.label ? getLegendItemVisibility(cell.id, s.label) : 1;
      if (vis <= 0.01) continue;
      const n = Math.min(s.x.length, s.y.length, s.z.length);
      for (let i = 0; i < n; i++) {
        const xv = s.x[i]!;
        const yv = s.y[i]!;
        const zv = s.z[i]!;
        const p = v.projData(xv, yv, zv);
        let col = s.color;
        let cv: number | null = null;
        if (s.point_colors && i < s.point_colors.length) {
          col = s.point_colors[i]!;
        } else if (s.c && i < s.c.length) {
          cv = s.c[i]!;
          col = sampleFieldColormapHex(Math.max(0, Math.min(1, (cv - v.vmin) / vSpan)), cell.cmap);
        }

        if ((cell.shadow && shadowFade > 0.01) || cell.stems) {
          const fp = v.projData(xv, yv, zFloor);
          if (cell.shadow && shadowFade > 0.01) {
            ctx.fillStyle = rgbaString(col, 0.18 * alpha * shadowFade);
            ctx.beginPath();
            ctx.arc(fp.x, fp.y, 2.1, 0, Math.PI * 2);
            ctx.fill();
          }
          if (cell.stems) {
            ctx.strokeStyle = rgbaString(col, 0.34 * alpha);
            ctx.lineWidth = 1;
            ctx.beginPath();
            ctx.moveTo(fp.x, fp.y);
            ctx.lineTo(p.x, p.y);
            ctx.stroke();
          }
        }

        const baseRad = (s.sizes[i] ?? 6.5) * 0.62 * vis;
        const perspScale = Math.max(0.72, Math.min(1.3, 1 - 0.25 * p.z));
        drawnPts.push({
          uid: `${sIdx}:${i}`,
          depth: p.z,
          px: p.x,
          py: p.y,
          rad: Math.max(0.4, baseRad * perspScale),
          col,
          xv,
          yv,
          zv,
          cv,
          seriesLabel: s.label,
          iconId: s.icon_ids?.[i] ?? null,
        });
      }
    }

    drawnPts.sort((a, b) => b.depth - a.depth);
    const mergedIcons = { ...iconsMap, ...(cell.icons ?? {}) };

    for (const pt of drawnPts) {
      const iconSpec = pt.iconId ? mergedIcons[pt.iconId] : undefined;
      if (iconSpec) {
        drawIconCanvas(ctx, iconSpec, pt.px, pt.py, 8.5 * v.fscale, pt.col, alpha);
      } else {
        ctx.fillStyle = rgbaString(pt.col, alpha);
        ctx.strokeStyle = rgbaString(shadeHexColor(pt.col, 0.55), alpha);
        ctx.lineWidth = 0.85;
        ctx.beginPath();
        ctx.arc(pt.px, pt.py, pt.rad, 0, Math.PI * 2);
        ctx.fill();
        ctx.stroke();

        ctx.fillStyle = rgbaString(shadeHexColor(pt.col, 1.32), Math.min(1, alpha * 0.85));
        ctx.beginPath();
        ctx.arc(pt.px - pt.rad * 0.32, pt.py - pt.rad * 0.32, Math.max(0.9, pt.rad * 0.34), 0, Math.PI * 2);
        ctx.fill();
      }
    }

    const legHits: LegendHitBox[] = [];
    if (cell.series.length > 1) {
      let ly = v.axY + 10;
      const lx = v.axX + 8;
      const rowH = 15 * v.fscale;
      ctx.font = `600 ${Math.round(9.5 * v.fscale)}px ${v.fontFam}`;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      for (const s of cell.series.slice(0, 5)) {
        const isHidden = Boolean(s.label) && isLegendItemHidden(cell.id, s.label);
        const tw = ctx.measureText(s.label).width;
        if (s.label) {
          legHits.push({
            cellId: cell.id,
            label: s.label,
            relX: lx - rect.x - 4,
            relY: ly - rowH * 0.5 - rect.y,
            width: 12 + tw + 8,
            height: rowH,
          });
        }
        ctx.save();
        if (isHidden) ctx.globalAlpha *= 0.34;
        ctx.fillStyle = s.color;
        ctx.beginPath();
        ctx.arc(lx + 4, ly, 3.6, 0, Math.PI * 2);
        ctx.fill();
        ctx.fillStyle = rgbaString(v.txtHex, 0.88);
        ctx.fillText(s.label, lx + 12, ly);
        if (isHidden) {
          ctx.beginPath();
          ctx.strokeStyle = rgbaString(v.txtHex, 0.78);
          ctx.lineWidth = 1;
          ctx.moveTo(lx + 12, ly);
          ctx.lineTo(lx + 12 + tw, ly);
          ctx.stroke();
        }
        ctx.restore();
        ly += rowH;
      }
    }
    registerLegendHitBoxes(cell.id, legHits);
  });

  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }
  const byUid = new Map(drawnPts.map((p) => [p.uid, p]));
  const hit = resolveStickyHoverTarget<string, (typeof drawnPts)[number]>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      let best: (typeof drawnPts)[number] | null = null;
      let bestD2 = 18 * 18;
      // Iterate front-to-back so closer spheres win ties
      for (let i = drawnPts.length - 1; i >= 0; i--) {
        const p = drawnPts[i]!;
        const d2 = (p.px - wx) ** 2 + (p.py - wy) ** 2;
        if (d2 <= Math.max(bestD2, (p.rad + 5) ** 2) && d2 < bestD2) {
          bestD2 = d2;
          best = p;
        }
      }
      return best ? { id: best.uid, target: best } : null;
    },
    (id) => byUid.get(id) ?? null,
  );
  if (!hit) return;

  ctx.save();
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 1.8;
  ctx.beginPath();
  ctx.arc(hit.px, hit.py, hit.rad + 2.5, 0, Math.PI * 2);
  ctx.stroke();
  ctx.restore();

  const rows: Array<[string, string]> = [
    [cell.zlabel || "Z", formatTickNumber(hit.zv)],
    [cell.xlabel || "X", formatTickNumber(hit.xv)],
    [cell.ylabel || "Y", formatTickNumber(hit.yv)],
  ];
  if (hit.cv !== null) {
    rows.unshift([cell.colorbar_label || "c", formatTickNumber(hit.cv)]);
  }

  renderKeyValueTooltip(ctx, rect, {
    anchorX: hit.px,
    anchorY: hit.py,
    accentColor: hit.col,
    title: hit.seriesLabel || cell.label || "Scatter3D",
    rows,
    highlightRowIndex: 0,
    font: vp.fontFam,
    alpha: 0.96,
  });
}
