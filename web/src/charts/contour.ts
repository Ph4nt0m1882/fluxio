import type { GridRect } from "../layout";
import type { ContourCellSpec } from "../protocol";
import type { CellLayerCacheEntry } from "../renderer";
import { MONOSPACE_STACK, rgbaString, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  computeAxisTicks,
  formatTickNumber,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  truncateCanvasText,
} from "./axis2d";
import { computeCardUiScale, renderCardSurfaceAndFrame } from "./base";
import {
  beginSphereClipAndBackdrop,
  computeSphereViewport,
  finishSphereGraticuleAndRim,
  getField2DCameraState,
  isCameraEffectively3D,
  projectFieldPoint3D,
  projectSpherePoint,
  renderField2DColorbar,
  renderField2DToggleBadge,
  stepField2DCamera,
  unprojectSpherePoint,
} from "./field2d";

interface PolyVert {
  x: number;
  y: number;
  v: number;
}

function clipPolyHalfspace(
  poly: PolyVert[],
  threshold: number,
  keepGte: boolean,
): PolyVert[] {
  if (poly.length === 0) return [];
  const out: PolyVert[] = [];
  const n = poly.length;
  for (let idx = 0; idx < n; idx++) {
    const a = poly[idx]!;
    const b = poly[(idx + 1) % n]!;
    const aIn = keepGte ? a.v >= threshold : a.v <= threshold;
    const bIn = keepGte ? b.v >= threshold : b.v <= threshold;
    if (aIn) out.push(a);
    if (aIn !== bIn) {
      const dv = b.v - a.v;
      const t = Math.abs(dv) < 1e-12 ? 0.5 : Math.max(0, Math.min(1, (threshold - a.v) / dv));
      out.push({
        x: a.x + t * (b.x - a.x),
        y: a.y + t * (b.y - a.y),
        v: threshold,
      });
    }
  }
  return out;
}

export function sampleContourBilinear(
  cell: ContourCellSpec,
  xv: number,
  yv: number,
): number | null {
  const xs = cell.x;
  const ys = cell.y;
  const vals = cell.values;
  const ny = ys.length;
  const nx = xs.length;
  if (ny < 2 || nx < 2) return null;

  let ix = -1;
  for (let j = 0; j < nx - 1; j++) {
    const lo = Math.min(xs[j]!, xs[j + 1]!);
    const hi = Math.max(xs[j]!, xs[j + 1]!);
    if (xv >= lo && xv <= hi) {
      ix = j;
      break;
    }
  }
  let iy = -1;
  for (let i = 0; i < ny - 1; i++) {
    const lo = Math.min(ys[i]!, ys[i + 1]!);
    const hi = Math.max(ys[i]!, ys[i + 1]!);
    if (yv >= lo && yv <= hi) {
      iy = i;
      break;
    }
  }
  if (ix < 0 || iy < 0) return null;

  const v00 = vals[iy]?.[ix];
  const v10 = vals[iy]?.[ix + 1];
  const v11 = vals[iy + 1]?.[ix + 1];
  const v01 = vals[iy + 1]?.[ix];
  if (
    v00 === null || v00 === undefined ||
    v10 === null || v10 === undefined ||
    v11 === null || v11 === undefined ||
    v01 === null || v01 === undefined
  ) {
    return null;
  }

  const dx = xs[ix + 1]! - xs[ix]!;
  const dy = ys[iy + 1]! - ys[iy]!;
  const u = Math.abs(dx) < 1e-12 ? 0.5 : Math.max(0, Math.min(1, (xv - xs[ix]!) / dx));
  const v = Math.abs(dy) < 1e-12 ? 0.5 : Math.max(0, Math.min(1, (yv - ys[iy]!) / dy));
  return (1 - u) * (1 - v) * v00 + u * (1 - v) * v10 + u * v * v11 + (1 - u) * v * v01;
}

export function renderContourChart(
  ctx: CanvasRenderingContext2D,
  cell: ContourCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  _playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  _dpr = 1,
  _cacheEntry?: CellLayerCacheEntry,
): void {
  const { width, height, x, y } = rect;
  const fscale = computeCardUiScale(width, height) * cs.font_scale;
  const isMono = cs.variant === "text";
  const fontFam = isMono ? MONOSPACE_STACK : cs.font;
  const isRev = cs.variant === "reverse";
  const inkHex = isRev ? cs.reverse_ink : cs.accent;
  const txtHex = isRev ? cs.reverse_ink : cs.text;
  const mutedHex = isRev ? cs.reverse_ink : cs.muted;

  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const isSpherical = cell.geometry === "spherical";
  const cam = getField2DCameraState(
    cell.id,
    cell.view,
    cell.elev,
    cell.azim,
    cell.allow_3d,
    isSpherical,
  );
  stepField2DCamera(cam);
  const in3D = !isSpherical && isCameraEffectively3D(cam);

  const padL = Math.round((isSpherical || in3D ? 22 : 44) * fscale);
  const hasCbar = Boolean(cell.colorbar);
  const padR = Math.round((hasCbar ? 62 : 18) * fscale);
  const titleText = cell.label || "";
  const hasHeader = titleText.length > 0 || (cell.allow_3d && !isSpherical);
  const padT = Math.round((hasHeader ? 38 : 16) * fscale);
  const padB = Math.round((isSpherical || in3D ? 20 : cell.xlabel ? 36 : 26) * fscale);

  let titleWidth = 0;
  if (titleText.length > 0) {
    ctx.save();
    ctx.font = `700 ${Math.round(13 * fscale)}px ${fontFam}`;
    ctx.fillStyle = rgbaString(inkHex, isRev ? 0.96 : 0.95);
    ctx.textBaseline = "top";
    ctx.textAlign = "left";
    const fitTitle = truncateCanvasText(
      ctx,
      titleText,
      Math.max(40, width - padL - padR - (cell.allow_3d ? 54 * fscale : 0)),
    );
    titleWidth = ctx.measureText(fitTitle).width;
    ctx.fillText(fitTitle, x + Math.round(16 * fscale), y + Math.round(11 * fscale));
    ctx.restore();
  }
  if (cell.allow_3d && !isSpherical) {
    const badgeX = x + Math.round(16 * fscale) + (titleWidth > 0 ? titleWidth + 10 * fscale : 0);
    renderField2DToggleBadge(ctx, cam, badgeX, y + Math.round(10 * fscale), fscale, cs, pointerWorld);
  }

  const axX = x + padL;
  const axY = y + padT;
  const axW = Math.max(24, width - padL - padR);
  const axH = Math.max(24, height - padT - padB);

  const xMin = cell.x_domain[0];
  const xMax = cell.x_domain[1] > xMin ? cell.x_domain[1] : xMin + 1;
  const yMin = cell.y_domain[0];
  const yMax = cell.y_domain[1] > yMin ? cell.y_domain[1] : yMin + 1;

  if (isSpherical) {
    const cam = getField2DCameraState(cell.id, "3d", cell.elev, cell.azim, true, true);
    stepField2DCamera(cam);
    const vp = computeSphereViewport({ x: axX, y: axY, width: axW, height: axH });
    const xSpan = xMax - xMin;
    const ySpan = yMax - yMin;
    const projXY = (xv: number, yv: number) =>
      projectSpherePoint((xv - xMin) / xSpan, (yv - yMin) / ySpan, vp, cam.elev, cam.azim);

    beginSphereClipAndBackdrop(ctx, vp, cs);

    if (cell.fill && cell.levels.length >= 2 && cell.x.length >= 2 && cell.y.length >= 2) {
      const xs = cell.x;
      const ys = cell.y;
      const vals = cell.values;
      const levels = cell.levels;
      const nBands = Math.min(levels.length - 1, cell.band_colors.length);
      const alpha = Math.max(0.1, Math.min(1, cell.alpha));
      ctx.lineWidth = 0.7;
      for (let i = 0; i < ys.length - 1; i++) {
        const y0 = ys[i]!, y1 = ys[i + 1]!, yc = 0.5 * (y0 + y1);
        const row0 = vals[i], row1 = vals[i + 1];
        if (!row0 || !row1) continue;
        for (let j = 0; j < xs.length - 1; j++) {
          const v00 = row0[j], v10 = row0[j + 1], v11 = row1[j + 1], v01 = row1[j];
          if (v00 == null || v10 == null || v11 == null || v01 == null) continue;
          const x0 = xs[j]!, x1 = xs[j + 1]!, xc = 0.5 * (x0 + x1);
          const vc = 0.25 * (v00 + v10 + v11 + v01);
          const p00: PolyVert = { x: x0, y: y0, v: v00 };
          const p10: PolyVert = { x: x1, y: y0, v: v10 };
          const p11: PolyVert = { x: x1, y: y1, v: v11 };
          const p01: PolyVert = { x: x0, y: y1, v: v01 };
          const pc: PolyVert = { x: xc, y: yc, v: vc };
          const tris: [PolyVert, PolyVert, PolyVert][] = [
            [p00, p10, pc],
            [p10, p11, pc],
            [p11, p01, pc],
            [p01, p00, pc],
          ];
          for (const tri of tris) {
            const tMin = Math.min(tri[0].v, tri[1].v, tri[2].v);
            const tMax = Math.max(tri[0].v, tri[1].v, tri[2].v);
            for (let b = 0; b < nBands; b++) {
              const lo = levels[b]!, hi = levels[b + 1]!;
              if (tMax < lo || tMin > hi) continue;
              let poly = clipPolyHalfspace(tri, lo, true);
              if (poly.length >= 3) poly = clipPolyHalfspace(poly, hi, false);
              if (poly.length >= 3) {
                const p3 = poly.map((pt) => projXY(pt.x, pt.y));
                let maxZ = -2, minZ = 2;
                for (const q of p3) {
                  if (q.z > maxZ) maxZ = q.z;
                  if (q.z < minZ) minZ = q.z;
                }
                if (maxZ <= 0 || minZ < -0.12) continue;
                const col = rgbaString(cell.band_colors[b]!, alpha);
                ctx.fillStyle = col;
                ctx.strokeStyle = col;
                ctx.beginPath();
                ctx.moveTo(p3[0]!.x, p3[0]!.y);
                for (let k = 1; k < p3.length; k++) ctx.lineTo(p3[k]!.x, p3[k]!.y);
                ctx.closePath();
                ctx.fill();
                ctx.stroke();
              }
            }
          }
        }
      }
    }

    if (cell.lines || !cell.fill) {
      const lineOp = cell.fill ? 0.72 : 0.95;
      ctx.lineWidth = Math.max(0.75, cell.linewidth);
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      for (const iso of cell.isolines) {
        ctx.strokeStyle = rgbaString(iso.color, lineOp);
        ctx.beginPath();
        for (const path of iso.paths) {
          let pen = false;
          for (const pt of path) {
            const q = projXY(pt[0], pt[1]);
            if (q.z >= 0) {
              if (!pen) {
                ctx.moveTo(q.x, q.y);
                pen = true;
              } else {
                ctx.lineTo(q.x, q.y);
              }
            } else {
              pen = false;
            }
          }
        }
        ctx.stroke();
      }
    }

    if (cell.clabel) {
      const fs = Math.max(8.5, Math.round(9.5 * fscale));
      ctx.font = `700 ${fs}px ${fontFam}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      const pillBg = isRev ? cs.accent : cs.text === "#0f172a" || cs.text === "#111827" ? "#f8fafc" : "#0b1120";
      for (const iso of cell.isolines) {
        const anchor = iso.label_pos;
        if (!anchor || anchor.length < 2) continue;
        const q = projXY(anchor[0], anchor[1]);
        if (q.z < 0.22) continue;
        const tw = ctx.measureText(iso.label).width;
        ctx.fillStyle = rgbaString(pillBg, 0.88);
        ctx.beginPath();
        ctx.roundRect(q.x - tw / 2 - 4, q.y - fs / 2 - 2, tw + 8, fs + 4, 3);
        ctx.fill();
        ctx.fillStyle = rgbaString(iso.color, 0.98);
        ctx.fillText(iso.label, q.x, q.y);
      }
    }

    finishSphereGraticuleAndRim(ctx, vp, cam.elev, cam.azim, cell.grid, cs);

    if (hasCbar) {
      const vmin = cell.vmin ?? 0;
      const vmax = cell.vmax ?? 1;
      const zTicks = computeAxisTicks(vmin, vmax, 4);
      renderField2DColorbar(
        ctx,
        { x: axX, y: axY, width: axW, height: axH },
        vmin,
        vmax,
        zTicks,
        cell.cmap,
        cell.colorbar_label || "",
        cs,
        fscale,
      );
    }

    if (!pointerWorld) {
      clearStickyHoverTarget(cell.id);
      return;
    }
    const ray = unprojectSpherePoint(pointerWorld.x, pointerWorld.y, vp, cam.elev, cam.azim);
    if (!ray) {
      clearStickyHoverTarget(cell.id);
      return;
    }
    const xv = xMin + ray.u * xSpan;
    const yv = yMin + ray.v * ySpan;
    const zv = sampleContourBilinear(cell, xv, yv);
    if (zv !== null) {
      renderKeyValueTooltip(ctx, rect, {
        anchorX: pointerWorld.x,
        anchorY: pointerWorld.y,
        accentColor: cs.accent,
        title: cell.fill ? "Spherical Contourf" : "Spherical Contour",
        rows: [
          [cell.colorbar_label || "z", formatTickNumber(zv)],
          [cell.xlabel || "lon", formatTickNumber(xv)],
          [cell.ylabel || "lat", formatTickNumber(yv)],
        ],
        highlightRowIndex: 0,
        font: fontFam,
        alpha: 0.96,
      });
    }
    return;
  }

  if (in3D) {
    const area = { x: axX, y: axY, width: axW, height: axH };
    const vmin = cell.vmin ?? 0;
    const vmax = cell.vmax !== null && cell.vmax > vmin ? cell.vmax : vmin + 1;
    const vSpan = vmax - vmin;
    const xSpan = xMax - xMin;
    const ySpan = yMax - yMin;
    const proj3 = (xv: number, yv: number, zv: number) =>
      projectFieldPoint3D(
        (xv - xMin) / xSpan - 0.5,
        (yv - yMin) / ySpan - 0.5,
        Math.max(0, Math.min(1, (zv - vmin) / vSpan)),
        area,
        cam.elev,
        cam.azim,
        cell.zscale,
      );
    const phiR = ((cam.azim + 90) * Math.PI) / 180;
    const cosP = Math.cos(phiR);
    const sinP = Math.sin(phiR);
    const depthOf = (xv: number, yv: number, zv: number) => {
      const u = (xv - xMin) / xSpan - 0.5;
      const v = (yv - yMin) / ySpan - 0.5;
      return -(u * sinP + v * cosP) - 0.25 * ((zv - vmin) / vSpan);
    };

    // Floor plate & Z spine
    ctx.save();
    const fl = [
      projectFieldPoint3D(-0.5, -0.5, 0, area, cam.elev, cam.azim, cell.zscale),
      projectFieldPoint3D(0.5, -0.5, 0, area, cam.elev, cam.azim, cell.zscale),
      projectFieldPoint3D(0.5, 0.5, 0, area, cam.elev, cam.azim, cell.zscale),
      projectFieldPoint3D(-0.5, 0.5, 0, area, cam.elev, cam.azim, cell.zscale),
    ];
    ctx.fillStyle = rgbaString(mutedHex, 0.06);
    ctx.strokeStyle = rgbaString(mutedHex, 0.28);
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(fl[0]!.x, fl[0]!.y);
    for (let k = 1; k < 4; k++) ctx.lineTo(fl[k]!.x, fl[k]!.y);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    if (cell.fill && cell.levels.length >= 2 && cell.x.length >= 2 && cell.y.length >= 2) {
      const xs = cell.x;
      const ys = cell.y;
      const vals = cell.values;
      const levels = cell.levels;
      const nBands = Math.min(levels.length - 1, cell.band_colors.length);
      const alpha = Math.max(0.1, Math.min(1, cell.alpha));
      const polys: Array<{ d: number; pts: Array<{ x: number; y: number }>; col: string }> = [];
      for (let i = 0; i < ys.length - 1; i++) {
        const y0 = ys[i]!, y1 = ys[i + 1]!, yc = 0.5 * (y0 + y1);
        const row0 = vals[i], row1 = vals[i + 1];
        if (!row0 || !row1) continue;
        for (let j = 0; j < xs.length - 1; j++) {
          const v00 = row0[j], v10 = row0[j + 1], v11 = row1[j + 1], v01 = row1[j];
          if (v00 == null || v10 == null || v11 == null || v01 == null) continue;
          const x0 = xs[j]!, x1 = xs[j + 1]!, xc = 0.5 * (x0 + x1);
          const vc = 0.25 * (v00 + v10 + v11 + v01);
          const p00: PolyVert = { x: x0, y: y0, v: v00 };
          const p10: PolyVert = { x: x1, y: y0, v: v10 };
          const p11: PolyVert = { x: x1, y: y1, v: v11 };
          const p01: PolyVert = { x: x0, y: y1, v: v01 };
          const pc: PolyVert = { x: xc, y: yc, v: vc };
          for (const tri of [[p00, p10, pc], [p10, p11, pc], [p11, p01, pc], [p01, p00, pc]] as const) {
            const tMin = Math.min(tri[0].v, tri[1].v, tri[2].v);
            const tMax = Math.max(tri[0].v, tri[1].v, tri[2].v);
            for (let b = 0; b < nBands; b++) {
              const lo = levels[b]!, hi = levels[b + 1]!;
              if (tMax < lo || tMin > hi) continue;
              let poly = clipPolyHalfspace([...tri], lo, true);
              if (poly.length >= 3) poly = clipPolyHalfspace(poly, hi, false);
              if (poly.length >= 3) {
                let cx3 = 0, cy3 = 0, cz3 = 0;
                const pts = poly.map((pt) => {
                  cx3 += pt.x;
                  cy3 += pt.y;
                  cz3 += pt.v;
                  return proj3(pt.x, pt.y, pt.v);
                });
                const m = poly.length;
                polys.push({
                  d: depthOf(cx3 / m, cy3 / m, cz3 / m),
                  pts,
                  col: cell.band_colors[b]!,
                });
              }
            }
          }
        }
      }
      polys.sort((a, b) => a.d - b.d);
      ctx.lineWidth = 0.6;
      for (const pl of polys) {
        const cStr = rgbaString(pl.col, alpha);
        ctx.fillStyle = cStr;
        ctx.strokeStyle = cStr;
        ctx.beginPath();
        ctx.moveTo(pl.pts[0]!.x, pl.pts[0]!.y);
        for (let k = 1; k < pl.pts.length; k++) ctx.lineTo(pl.pts[k]!.x, pl.pts[k]!.y);
        ctx.closePath();
        ctx.fill();
        ctx.stroke();
      }
    }

    if (cell.lines || !cell.fill) {
      const lineOp = cell.fill ? 0.75 : 0.96;
      ctx.lineCap = "round";
      ctx.lineJoin = "round";
      for (const iso of cell.isolines) {
        if (!iso.paths || iso.paths.length === 0) continue;
        if (!cell.fill) {
          ctx.strokeStyle = rgbaString(iso.color, 0.22);
          ctx.lineWidth = 1;
          ctx.beginPath();
          for (const path of iso.paths) {
            if (path.length < 2) continue;
            const s0 = proj3(path[0]![0]!, path[0]![1]!, vmin);
            ctx.moveTo(s0.x, s0.y);
            for (let k = 1; k < path.length; k++) {
              const sk = proj3(path[k]![0]!, path[k]![1]!, vmin);
              ctx.lineTo(sk.x, sk.y);
            }
          }
          ctx.stroke();
        }
        ctx.strokeStyle = rgbaString(iso.color, lineOp);
        ctx.lineWidth = Math.max(0.75, cell.linewidth);
        ctx.beginPath();
        for (const path of iso.paths) {
          if (path.length < 2) continue;
          const p0 = proj3(path[0]![0]!, path[0]![1]!, iso.level);
          ctx.moveTo(p0.x, p0.y);
          for (let k = 1; k < path.length; k++) {
            const pk = proj3(path[k]![0]!, path[k]![1]!, iso.level);
            ctx.lineTo(pk.x, pk.y);
          }
        }
        ctx.stroke();
      }
    }
    ctx.restore();

    if (hasCbar) {
      const zTicks = computeAxisTicks(vmin, vmax, 4);
      renderField2DColorbar(
        ctx,
        { x: axX, y: axY, width: axW, height: axH },
        vmin,
        vmax,
        zTicks,
        cell.cmap,
        cell.colorbar_label || "",
        cs,
        fscale,
      );
    }
    return;
  }

  const toPxX = (xv: number): number => axX + ((xv - xMin) / (xMax - xMin)) * axW;
  const toPxY = (yv: number): number => axY + axH - ((yv - yMin) / (yMax - yMin)) * axH;

  // Axis frame & subtle grid
  ctx.save();
  ctx.strokeStyle = rgbaString(mutedHex, isRev ? 0.35 : 0.25);
  ctx.lineWidth = 1;
  ctx.strokeRect(axX, axY, axW, axH);

  const xTicks = computeAxisTicks(xMin, xMax, 5);
  const yTicks = computeAxisTicks(yMin, yMax, 5);

  if (cell.grid) {
    ctx.strokeStyle = rgbaString(mutedHex, 0.14);
    ctx.beginPath();
    for (const xt of xTicks) {
      if (xt <= xMin || xt >= xMax) continue;
      const px = toPxX(xt);
      ctx.moveTo(px, axY);
      ctx.lineTo(px, axY + axH);
    }
    for (const yt of yTicks) {
      if (yt <= yMin || yt >= yMax) continue;
      const py = toPxY(yt);
      ctx.moveTo(axX, py);
      ctx.lineTo(axX + axW, py);
    }
    ctx.stroke();
  }

  // Clipped plot region
  ctx.beginPath();
  ctx.rect(axX, axY, axW, axH);
  ctx.clip();

  // 1. Filled contour bands (4-triangle symmetric cell clipping)
  if (cell.fill && cell.levels.length >= 2 && cell.x.length >= 2 && cell.y.length >= 2) {
    const xs = cell.x;
    const ys = cell.y;
    const vals = cell.values;
    const levels = cell.levels;
    const nBands = Math.min(levels.length - 1, cell.band_colors.length);
    const alpha = Math.max(0.1, Math.min(1, cell.alpha));
    ctx.lineWidth = 0.6;
    for (let i = 0; i < ys.length - 1; i++) {
      const y0 = ys[i]!;
      const y1 = ys[i + 1]!;
      const yc = 0.5 * (y0 + y1);
      const row0 = vals[i];
      const row1 = vals[i + 1];
      if (!row0 || !row1) continue;
      for (let j = 0; j < xs.length - 1; j++) {
        const v00 = row0[j];
        const v10 = row0[j + 1];
        const v11 = row1[j + 1];
        const v01 = row1[j];
        if (
          v00 === null || v00 === undefined ||
          v10 === null || v10 === undefined ||
          v11 === null || v11 === undefined ||
          v01 === null || v01 === undefined
        ) {
          continue;
        }
        const x0 = xs[j]!;
        const x1 = xs[j + 1]!;
        const xc = 0.5 * (x0 + x1);
        const vc = 0.25 * (v00 + v10 + v11 + v01);
        const p00: PolyVert = { x: x0, y: y0, v: v00 };
        const p10: PolyVert = { x: x1, y: y0, v: v10 };
        const p11: PolyVert = { x: x1, y: y1, v: v11 };
        const p01: PolyVert = { x: x0, y: y1, v: v01 };
        const pc: PolyVert = { x: xc, y: yc, v: vc };
        const tris: [PolyVert, PolyVert, PolyVert][] = [
          [p00, p10, pc],
          [p10, p11, pc],
          [p11, p01, pc],
          [p01, p00, pc],
        ];
        for (const tri of tris) {
          const tMin = Math.min(tri[0].v, tri[1].v, tri[2].v);
          const tMax = Math.max(tri[0].v, tri[1].v, tri[2].v);
          for (let b = 0; b < nBands; b++) {
            const lo = levels[b]!;
            const hi = levels[b + 1]!;
            if (tMax < lo || tMin > hi) continue;
            let poly = clipPolyHalfspace(tri, lo, true);
            if (poly.length >= 3) poly = clipPolyHalfspace(poly, hi, false);
            if (poly.length >= 3) {
              const col = rgbaString(cell.band_colors[b]!, alpha);
              ctx.fillStyle = col;
              ctx.strokeStyle = col;
              ctx.beginPath();
              ctx.moveTo(toPxX(poly[0]!.x), toPxY(poly[0]!.y));
              for (let k = 1; k < poly.length; k++) {
                ctx.lineTo(toPxX(poly[k]!.x), toPxY(poly[k]!.y));
              }
              ctx.closePath();
              ctx.fill();
              ctx.stroke();
            }
          }
        }
      }
    }
  }

  // 2. Isoline polylines
  if (cell.lines || !cell.fill) {
    const lineOp = cell.fill ? 0.72 : 0.95;
    ctx.lineWidth = Math.max(0.75, cell.linewidth);
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    for (const iso of cell.isolines) {
      if (!iso.paths || iso.paths.length === 0) continue;
      ctx.strokeStyle = rgbaString(iso.color, lineOp);
      ctx.beginPath();
      for (const path of iso.paths) {
        if (path.length < 2) continue;
        ctx.moveTo(toPxX(path[0]![0]!), toPxY(path[0]![1]!));
        for (let k = 1; k < path.length; k++) {
          ctx.lineTo(toPxX(path[k]![0]!), toPxY(path[k]![1]!));
        }
      }
      ctx.stroke();
    }
  }

  // 3. Inline contour labels (clabel)
  if (cell.clabel) {
    const fs = Math.max(8.5, Math.round(9.5 * fscale));
    ctx.font = `700 ${fs}px ${fontFam}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    for (const iso of cell.isolines) {
      const anchor = iso.label_pos;
      if (!anchor || anchor.length < 2) continue;
      const px = toPxX(anchor[0]!);
      const py = toPxY(anchor[1]!);
      if (px < axX + 14 || px > axX + axW - 14 || py < axY + 10 || py > axY + axH - 10) {
        continue;
      }
      const tw = ctx.measureText(iso.label).width;
      const padX = 4;
      const padY = 2;
      const pillBg = isRev
        ? cs.accent
        : cs.text === "#0f172a" || cs.text === "#111827"
          ? "#f8fafc"
          : "#0b1120";
      ctx.fillStyle = rgbaString(pillBg, 0.88);
      ctx.beginPath();
      ctx.roundRect(px - tw / 2 - padX, py - fs / 2 - padY, tw + padX * 2, fs + padY * 2, 3);
      ctx.fill();
      ctx.fillStyle = rgbaString(iso.color, 0.98);
      ctx.fillText(iso.label, px, py);
    }
  }
  ctx.restore();

  // Axis ticks & labels
  ctx.save();
  const tickFs = Math.max(8.5, Math.round(9.5 * fscale));
  ctx.font = `500 ${tickFs}px ${fontFam}`;
  ctx.fillStyle = rgbaString(mutedHex, isRev ? 0.85 : 0.78);

  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (const xt of xTicks) {
    if (xt < xMin - 1e-6 || xt > xMax + 1e-6) continue;
    const px = toPxX(xt);
    ctx.fillText(formatTickNumber(xt), px, axY + axH + 4);
  }
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const yt of yTicks) {
    if (yt < yMin - 1e-6 || yt > yMax + 1e-6) continue;
    const py = toPxY(yt);
    ctx.fillText(formatTickNumber(yt), axX - 6, py);
  }

  if (cell.xlabel) {
    ctx.textAlign = "center";
    ctx.textBaseline = "bottom";
    ctx.fillStyle = rgbaString(txtHex, 0.75);
    ctx.fillText(cell.xlabel, axX + axW / 2, y + height - 4);
  }
  if (cell.ylabel) {
    ctx.save();
    ctx.translate(x + 12, axY + axH / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillStyle = rgbaString(txtHex, 0.75);
    ctx.fillText(cell.ylabel, 0, 0);
    ctx.restore();
  }
  ctx.restore();

  // Optional colorbar
  if (hasCbar) {
    const vmin = cell.vmin ?? 0;
    const vmax = cell.vmax ?? 1;
    const zTicks = computeAxisTicks(vmin, vmax, 4);
    renderField2DColorbar(
      ctx,
      { x: axX, y: axY, width: axW, height: axH },
      vmin,
      vmax,
      zTicks,
      cell.cmap,
      cell.colorbar_label || "",
      cs,
      fscale,
    );
  }

  // Interactive hover crosshair & interpolated value tooltip
  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }
  const inside =
    pointerWorld.x >= axX &&
    pointerWorld.x <= axX + axW &&
    pointerWorld.y >= axY &&
    pointerWorld.y <= axY + axH;
  if (!inside) {
    clearStickyHoverTarget(cell.id);
    return;
  }

  const xv = xMin + ((pointerWorld.x - axX) / axW) * (xMax - xMin);
  const yv = yMin + ((axY + axH - pointerWorld.y) / axH) * (yMax - yMin);
  const zv = sampleContourBilinear(cell, xv, yv);

  const hit = resolveStickyHoverTarget<string, { xv: number; yv: number; zv: number }>(
    cell.id,
    pointerWorld,
    () =>
      zv !== null
        ? {
            id: `${Math.round(pointerWorld.x / 2)}_${Math.round(pointerWorld.y / 2)}`,
            target: { xv, yv, zv },
          }
        : null,
    () => (zv !== null ? { xv, yv, zv } : null),
  );

  if (hit) {
    ctx.save();
    ctx.strokeStyle = rgbaString(txtHex, 0.35);
    ctx.lineWidth = 1;
    ctx.setLineDash([3, 3]);
    ctx.beginPath();
    ctx.moveTo(pointerWorld.x, axY);
    ctx.lineTo(pointerWorld.x, axY + axH);
    ctx.moveTo(axX, pointerWorld.y);
    ctx.lineTo(axX + axW, pointerWorld.y);
    ctx.stroke();
    ctx.restore();

    renderKeyValueTooltip(ctx, rect, {
      anchorX: pointerWorld.x,
      anchorY: pointerWorld.y,
      accentColor: cs.accent,
      title: cell.fill ? "Contourf" : "Contour",
      rows: [
        [cell.colorbar_label || "z", formatTickNumber(hit.zv)],
        [cell.xlabel || "x", formatTickNumber(hit.xv)],
        [cell.ylabel || "y", formatTickNumber(hit.yv)],
      ],
      highlightRowIndex: 0,
      font: fontFam,
      alpha: 0.96,
    });
  }
}
