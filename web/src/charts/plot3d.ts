import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import type { IconSpec, Plot3DCellSpec } from "../protocol";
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

export function renderPlot3DChart(
  ctx: CanvasRenderingContext2D,
  cell: Plot3DCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  _playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  _iconsMap?: Record<string, IconSpec>,
): void {
  const alpha = Math.max(0.1, Math.min(1, cell.alpha));
  const hitCandidates: Array<{
    px: number;
    py: number;
    fx: number;
    fy: number;
    xv: number;
    yv: number;
    zv: number;
    seriesLabel: string;
    color: string;
    isShadow: boolean;
  }> = [];

  const vp = renderSpace3DScaffold(ctx, cell, rect, cs, rawHover, (v) => {
    const zFloor = v.zMin;
    const vSpan = Math.max(1e-12, v.vmax - v.vmin);
    // Smoothly fade floor shadow as camera approaches pure top-down / bottom-up (|elev| >= 72..86 deg)
    const absElev = Math.abs(v.elev);
    const tFade = Math.max(0, Math.min(1, (86 - absElev) / 14));
    const shadowFade = tFade * tFade * (3 - 2 * tFade);

    if (cell.shadow && shadowFade > 0.01) {
      ctx.lineWidth = 1.3;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      for (const s of cell.series) {
        const vis = s.label ? getLegendItemVisibility(cell.id, s.label) : 1;
        if (vis <= 0.01) continue;
        const n = Math.min(s.x.length, s.y.length, s.z.length);
        const nDraw = Math.max(2, Math.ceil(n * vis));
        if (n < 2) continue;
        ctx.strokeStyle = rgbaString(s.color, 0.22 * alpha * shadowFade * vis);
        ctx.beginPath();
        const p0 = v.projData(s.x[0]!, s.y[0]!, zFloor);
        ctx.moveTo(p0.x, p0.y);
        for (let i = 1; i < nDraw; i++) {
          const p = v.projData(s.x[i]!, s.y[i]!, zFloor);
          ctx.lineTo(p.x, p.y);
        }
        ctx.stroke();
      }
    }

    const segs: Array<{
      depth: number;
      x0: number;
      y0: number;
      x1: number;
      y1: number;
      col: string;
      lw: number;
    }> = [];

    for (const s of cell.series) {
      const vis = s.label ? getLegendItemVisibility(cell.id, s.label) : 1;
      if (vis <= 0.01) continue;
      const nFull = Math.min(s.x.length, s.y.length, s.z.length);
      const n = Math.max(2, Math.ceil(nFull * vis));
      if (nFull < 2) continue;
      const pts = [];
      for (let i = 0; i < n; i++) {
        const p = v.projData(s.x[i]!, s.y[i]!, s.z[i]!);
        const fp = v.projData(s.x[i]!, s.y[i]!, zFloor);
        pts.push(p);
        hitCandidates.push({
          px: p.x,
          py: p.y,
          fx: fp.x,
          fy: fp.y,
          xv: s.x[i]!,
          yv: s.y[i]!,
          zv: s.z[i]!,
          seriesLabel: s.label,
          color: s.color,
          isShadow: false,
        });
        if (cell.shadow && shadowFade > 0.15) {
          hitCandidates.push({
            px: fp.x,
            py: fp.y,
            fx: p.x,
            fy: p.y,
            xv: s.x[i]!,
            yv: s.y[i]!,
            zv: s.z[i]!,
            seriesLabel: s.label,
            color: s.color,
            isShadow: true,
          });
        }
      }
      for (let i = 0; i < n - 1; i++) {
        const p0 = pts[i]!;
        const p1 = pts[i + 1]!;
        const depth = 0.5 * (p0.z + p1.z);
        let col: string;
        if (s.c && i + 1 < s.c.length) {
          const cm = 0.5 * (s.c[i]! + s.c[i + 1]!);
          col = sampleFieldColormapHex(Math.max(0, Math.min(1, (cm - v.vmin) / vSpan)), cell.cmap);
        } else {
          col = shadeHexColor(s.color, Math.max(0.72, Math.min(1.12, 1 - 0.22 * depth)));
        }
        segs.push({ depth, x0: p0.x, y0: p0.y, x1: p1.x, y1: p1.y, col, lw: s.linewidth });
      }
    }

    segs.sort((a, b) => b.depth - a.depth);
    ctx.lineCap = "round";
    for (const sg of segs) {
      ctx.strokeStyle = rgbaString(sg.col, alpha);
      ctx.lineWidth = sg.lw;
      ctx.beginPath();
      ctx.moveTo(sg.x0, sg.y0);
      ctx.lineTo(sg.x1, sg.y1);
      ctx.stroke();
      if (cell.marker) {
        ctx.fillStyle = rgbaString(sg.col, alpha);
        ctx.beginPath();
        ctx.arc(sg.x1, sg.y1, Math.max(1.8, sg.lw * 1.1), 0, Math.PI * 2);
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
            width: 18 + tw + 8,
            height: rowH,
          });
        }
        ctx.save();
        if (isHidden) ctx.globalAlpha *= 0.34;
        ctx.strokeStyle = s.color;
        ctx.lineWidth = 2.2;
        ctx.beginPath();
        ctx.moveTo(lx, ly);
        ctx.lineTo(lx + 14, ly);
        ctx.stroke();
        ctx.fillStyle = rgbaString(v.txtHex, 0.88);
        ctx.fillText(s.label, lx + 18, ly);
        if (isHidden) {
          ctx.beginPath();
          ctx.strokeStyle = rgbaString(v.txtHex, 0.78);
          ctx.lineWidth = 1;
          ctx.moveTo(lx + 18, ly);
          ctx.lineTo(lx + 18 + tw, ly);
          ctx.stroke();
        }
        ctx.restore();
        ly += rowH;
      }
    }
    registerLegendHitBoxes(cell.id, legHits);
  });

  void drawIconCanvas;

  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }
  const hit = resolveStickyHoverTarget<string, (typeof hitCandidates)[number]>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      let best: (typeof hitCandidates)[number] | null = null;
      let bestD2 = 22 * 22;
      let bestIdx = -1;
      for (let i = 0; i < hitCandidates.length; i++) {
        const c = hitCandidates[i]!;
        const d2 = (c.px - wx) ** 2 + (c.py - wy) ** 2;
        if (d2 <= bestD2) {
          bestD2 = d2;
          best = c;
          bestIdx = i;
        }
      }
      return best ? { id: `p3d_${bestIdx}`, target: best } : null;
    },
    (id) => {
      const idx = Number(id.replace("p3d_", ""));
      return hitCandidates[idx] ?? null;
    },
  );
  if (!hit) return;

  ctx.save();
  // Vertical drop-line connecting the 3D point and its 2D XY-plane projection
  const absElev = Math.abs(vp.elev);
  if (cell.shadow && absElev < 86) {
    ctx.strokeStyle = rgbaString(hit.color, 0.52);
    ctx.lineWidth = 1.2;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(hit.px, hit.py);
    ctx.lineTo(hit.fx, hit.fy);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.strokeStyle = rgbaString(hit.color, 0.85);
    ctx.lineWidth = 1.4;
    ctx.beginPath();
    ctx.arc(hit.fx, hit.fy, 3.2, 0, Math.PI * 2);
    ctx.stroke();
  }
  ctx.fillStyle = hit.color;
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  ctx.arc(hit.px, hit.py, 4.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.stroke();
  ctx.restore();

  renderKeyValueTooltip(ctx, rect, {
    anchorX: hit.px,
    anchorY: hit.py,
    accentColor: hit.color,
    title: hit.isShadow
      ? `XY Projection (${hit.seriesLabel || "Plot3D"})`
      : hit.seriesLabel || cell.label || "Plot3D",
    rows: hit.isShadow
      ? [
          [cell.xlabel || "X", formatTickNumber(hit.xv)],
          [cell.ylabel || "Y", formatTickNumber(hit.yv)],
          [`${cell.zlabel || "Z"} (curve)`, formatTickNumber(hit.zv)],
        ]
      : [
          [cell.zlabel || "Z", formatTickNumber(hit.zv)],
          [cell.xlabel || "X", formatTickNumber(hit.xv)],
          [cell.ylabel || "Y", formatTickNumber(hit.yv)],
        ],
    highlightRowIndex: 0,
    font: vp.fontFam,
    alpha: 0.96,
  });
}
