import type { GridRect } from "../layout";
import type { Surface3DCellSpec } from "../protocol";
import { rgbaString, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  formatTickNumber,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
} from "./axis2d";
import { sampleFieldColormap as sampleFieldColormapHex } from "./field2d";
import {
  lambertShadeFactor,
  renderSpace3DScaffold,
  shadeHexColor,
} from "./space3d";

export function renderSurface3DChart(
  ctx: CanvasRenderingContext2D,
  cell: Surface3DCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  _playing: boolean,
  pointerWorld: { x: number; y: number } | null,
): void {
  const alpha = Math.max(0.1, Math.min(1, cell.alpha));
  const facets: Array<{
    idx: number;
    depth: number;
    pts: Array<{ x: number; y: number }>;
    cx: number;
    cy: number;
    xv: number;
    yv: number;
    zv: number;
    fillHex: string;
    strokeHex: string | null;
  }> = [];

  const vp = renderSpace3DScaffold(ctx, cell, rect, cs, rawHover, (v) => {
    const xs = cell.x;
    const ys = cell.y;
    const zs = cell.z;
    const nV = Math.min(xs.length, ys.length, zs.length);
    const vSpan = Math.max(1e-12, v.vmax - v.vmin);

    if (cell.contours && cell.floor_isolines.length > 0) {
      ctx.lineWidth = 1.2;
      ctx.lineCap = "round";
      for (const iso of cell.floor_isolines) {
        ctx.strokeStyle = rgbaString(iso.color, 0.72);
        ctx.beginPath();
        for (const path of iso.paths) {
          if (path.length < 2) continue;
          const p0 = v.projData(path[0]![0]!, path[0]![1]!, v.zMin);
          ctx.moveTo(p0.x, p0.y);
          for (let k = 1; k < path.length; k++) {
            const pk = v.projData(path[k]![0]!, path[k]![1]!, v.zMin);
            ctx.lineTo(pk.x, pk.y);
          }
        }
        ctx.stroke();
      }
    }

    const nCoords: Array<[number, number, number]> = [];
    const pCoords: Array<{ x: number; y: number; z: number }> = [];
    for (let i = 0; i < nV; i++) {
      const nc: [number, number, number] = [v.normX(xs[i]!), v.normY(ys[i]!), v.normZ(zs[i]!)];
      nCoords.push(nc);
      pCoords.push(v.projNorm(nc[0], nc[1], nc[2]));
    }

    for (let fIdx = 0; fIdx < cell.faces.length; fIdx++) {
      const fc = cell.faces[fIdx]!;
      if (fc.length < 3) continue;
      let valid = true;
      let depth = 0;
      let xv = 0;
      let yv = 0;
      let zv = 0;
      let cx = 0;
      let cy = 0;
      const pts: Array<{ x: number; y: number }> = [];
      for (const vi of fc) {
        if (vi < 0 || vi >= nV) {
          valid = false;
          break;
        }
        const pc = pCoords[vi]!;
        pts.push({ x: pc.x, y: pc.y });
        depth += pc.z;
        cx += pc.x;
        cy += pc.y;
        xv += xs[vi]!;
        yv += ys[vi]!;
        zv += zs[vi]!;
      }
      if (!valid) continue;
      const m = fc.length;
      depth /= m;
      cx /= m;
      cy /= m;
      xv /= m;
      yv /= m;
      zv /= m;

      const normV = Math.max(0, Math.min(1, (zv - v.vmin) / vSpan));
      const baseHex = cell.surface_color || sampleFieldColormapHex(normV, cell.cmap);
      const fillHex =
        cell.fill && cell.lighting
          ? shadeHexColor(
              baseHex,
              lambertShadeFactor(nCoords[fc[0]!]!, nCoords[fc[1]!]!, nCoords[fc[2]!]!),
            )
          : baseHex;
      let strokeHex: string | null = null;
      if (cell.wireframe) {
        strokeHex = cell.edgecolor
          ? cell.edgecolor
          : cell.fill
            ? shadeHexColor(fillHex, 0.62)
            : baseHex;
      }

      facets.push({
        idx: fIdx,
        depth,
        pts,
        cx,
        cy,
        xv,
        yv,
        zv,
        fillHex,
        strokeHex,
      });
    }

    facets.sort((a, b) => b.depth - a.depth);
    ctx.lineJoin = "round";
    for (const f of facets) {
      ctx.beginPath();
      ctx.moveTo(f.pts[0]!.x, f.pts[0]!.y);
      for (let k = 1; k < f.pts.length; k++) {
        ctx.lineTo(f.pts[k]!.x, f.pts[k]!.y);
      }
      ctx.closePath();
      if (cell.fill) {
        ctx.fillStyle = rgbaString(f.fillHex, alpha);
        ctx.fill();
        ctx.strokeStyle = rgbaString(f.strokeHex ?? f.fillHex, f.strokeHex ? alpha * 0.78 : alpha);
        ctx.lineWidth = f.strokeHex ? cell.linewidth : 0.55;
        ctx.stroke();
      } else if (f.strokeHex) {
        ctx.strokeStyle = rgbaString(f.strokeHex, alpha);
        ctx.lineWidth = cell.linewidth;
        ctx.stroke();
      }
    }
  });

  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }
  const byIdx = new Map(facets.map((f) => [`f_${f.idx}`, f]));
  const hit = resolveStickyHoverTarget<string, (typeof facets)[number]>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      let best: (typeof facets)[number] | null = null;
      let bestD2 = 22 * 22;
      for (let i = facets.length - 1; i >= 0; i--) {
        const f = facets[i]!;
        const d2 = (f.cx - wx) ** 2 + (f.cy - wy) ** 2;
        if (d2 < bestD2) {
          bestD2 = d2;
          best = f;
        }
      }
      return best ? { id: `f_${best.idx}`, target: best } : null;
    },
    (id) => byIdx.get(id) ?? null,
  );
  if (!hit) return;

  ctx.save();
  ctx.strokeStyle = "#ffffff";
  ctx.lineWidth = 1.8;
  ctx.beginPath();
  ctx.moveTo(hit.pts[0]!.x, hit.pts[0]!.y);
  for (let k = 1; k < hit.pts.length; k++) ctx.lineTo(hit.pts[k]!.x, hit.pts[k]!.y);
  ctx.closePath();
  ctx.stroke();
  ctx.restore();

  renderKeyValueTooltip(ctx, rect, {
    anchorX: hit.cx,
    anchorY: hit.cy,
    accentColor: hit.fillHex,
    title:
      cell.label ||
      (!cell.fill ? "Wireframe3D" : cell.mesh_mode === "trisurf" ? "Trisurf3D" : "Surface3D"),
    rows: [
      [cell.zlabel || "Z", formatTickNumber(hit.zv)],
      [cell.xlabel || "X", formatTickNumber(hit.xv)],
      [cell.ylabel || "Y", formatTickNumber(hit.yv)],
    ],
    highlightRowIndex: 0,
    font: vp.fontFam,
    alpha: 0.96,
  });
}
