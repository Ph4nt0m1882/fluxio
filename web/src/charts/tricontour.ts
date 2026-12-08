import type { GridRect } from "../layout";
import type { TricontourCellSpec } from "../protocol";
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
import { renderField2DColorbar } from "./field2d";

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
      const t =
        Math.abs(dv) < 1e-12
          ? 0.5
          : Math.max(0, Math.min(1, (threshold - a.v) / dv));
      out.push({
        x: a.x + t * (b.x - a.x),
        y: a.y + t * (b.y - a.y),
        v: threshold,
      });
    }
  }
  return out;
}

export function sampleTricontourBarycentric(
  cell: TricontourCellSpec,
  xv: number,
  yv: number,
): number | null {
  const xs = cell.x;
  const ys = cell.y;
  const zs = cell.z;
  for (const tri of cell.triangles) {
    const i0 = tri[0];
    const i1 = tri[1];
    const i2 = tri[2];
    const x0 = xs[i0];
    const y0 = ys[i0];
    const x1 = xs[i1];
    const y1 = ys[i1];
    const x2 = xs[i2];
    const y2 = ys[i2];
    if (
      x0 === undefined ||
      y0 === undefined ||
      x1 === undefined ||
      y1 === undefined ||
      x2 === undefined ||
      y2 === undefined
    ) {
      continue;
    }
    const denom = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2);
    if (Math.abs(denom) < 1e-12) continue;
    const w0 = ((y1 - y2) * (xv - x2) + (x2 - x1) * (yv - y2)) / denom;
    if (w0 < -1e-6) continue;
    const w1 = ((y2 - y0) * (xv - x2) + (x0 - x2) * (yv - y2)) / denom;
    if (w1 < -1e-6) continue;
    const w2 = 1 - w0 - w1;
    if (w2 < -1e-6) continue;
    const z0 = zs[i0] ?? 0;
    const z1 = zs[i1] ?? 0;
    const z2 = zs[i2] ?? 0;
    return w0 * z0 + w1 * z1 + w2 * z2;
  }
  return null;
}

export function renderTricontourChart(
  ctx: CanvasRenderingContext2D,
  cell: TricontourCellSpec,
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

  const padL = Math.round(44 * fscale);
  const hasCbar = Boolean(cell.colorbar);
  const padR = Math.round((hasCbar ? 62 : 18) * fscale);
  const titleText = cell.label || "";
  const hasHeader = titleText.length > 0;
  const padT = Math.round((hasHeader ? 36 : 16) * fscale);
  const padB = Math.round((cell.xlabel ? 36 : 26) * fscale);

  if (hasHeader) {
    ctx.save();
    ctx.font = `700 ${Math.round(13 * fscale)}px ${fontFam}`;
    ctx.fillStyle = rgbaString(inkHex, isRev ? 0.96 : 0.95);
    ctx.textBaseline = "top";
    ctx.textAlign = "left";
    ctx.fillText(
      truncateCanvasText(ctx, titleText, Math.max(40, width - padL - padR + 24)),
      x + Math.round(16 * fscale),
      y + Math.round(11 * fscale),
    );
    ctx.restore();
  }

  const axX = x + padL;
  const axY = y + padT;
  const axW = Math.max(24, width - padL - padR);
  const axH = Math.max(24, height - padT - padB);

  const xMin = cell.x_domain[0];
  const xMax = cell.x_domain[1] > xMin ? cell.x_domain[1] : xMin + 1;
  const yMin = cell.y_domain[0];
  const yMax = cell.y_domain[1] > yMin ? cell.y_domain[1] : yMin + 1;

  const toPxX = (xv: number): number => axX + ((xv - xMin) / (xMax - xMin)) * axW;
  const toPxY = (yv: number): number => axY + axH - ((yv - yMin) / (yMax - yMin)) * axH;

  const xTicks = computeAxisTicks(xMin, xMax, 5);
  const yTicks = computeAxisTicks(yMin, yMax, 5);

  ctx.save();
  // Subtle plot backdrop & grid
  if (!cs.no_bg) {
    ctx.fillStyle = rgbaString(isRev ? cs.reverse_ink : cs.surface, isRev ? 0.06 : 0.03);
    ctx.fillRect(axX, axY, axW, axH);
    ctx.strokeStyle = rgbaString(mutedHex, isRev ? 0.22 : 0.14);
    ctx.lineWidth = 1;
    ctx.strokeRect(axX + 0.5, axY + 0.5, axW - 1, axH - 1);

    ctx.strokeStyle = rgbaString(mutedHex, isRev ? 0.14 : 0.08);
    ctx.beginPath();
    for (const xt of xTicks) {
      if (xt <= xMin + 1e-6 || xt >= xMax - 1e-6) continue;
      const px = Math.round(toPxX(xt)) + 0.5;
      ctx.moveTo(px, axY);
      ctx.lineTo(px, axY + axH);
    }
    for (const yt of yTicks) {
      if (yt <= yMin + 1e-6 || yt >= yMax - 1e-6) continue;
      const py = Math.round(toPxY(yt)) + 0.5;
      ctx.moveTo(axX, py);
      ctx.lineTo(axX + axW, py);
    }
    ctx.stroke();
  }

  // Clipped plot region
  ctx.beginPath();
  ctx.rect(axX, axY, axW, axH);
  ctx.clip();

  const xs = cell.x;
  const ys = cell.y;
  const zs = cell.z;

  // 1. Filled contour bands clipped per triangle
  if (cell.fill && cell.levels.length >= 2 && cell.triangles.length > 0) {
    const levels = cell.levels;
    const nBands = Math.min(levels.length - 1, cell.band_colors.length);
    const alpha = Math.max(0.1, Math.min(1, cell.alpha));
    ctx.lineWidth = 0.65;
    for (const tri of cell.triangles) {
      const i0 = tri[0];
      const i1 = tri[1];
      const i2 = tri[2];
      const v0 = zs[i0];
      const v1 = zs[i1];
      const v2 = zs[i2];
      if (v0 === undefined || v1 === undefined || v2 === undefined) continue;
      const tMin = Math.min(v0, v1, v2);
      const tMax = Math.max(v0, v1, v2);
      const polyTri: PolyVert[] = [
        { x: xs[i0]!, y: ys[i0]!, v: v0 },
        { x: xs[i1]!, y: ys[i1]!, v: v1 },
        { x: xs[i2]!, y: ys[i2]!, v: v2 },
      ];
      for (let b = 0; b < nBands; b++) {
        const lo = levels[b]!;
        const hi = levels[b + 1]!;
        if (tMax < lo || tMin > hi) continue;
        let poly = clipPolyHalfspace(polyTri, lo, true);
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

  // 2. Optional underlying Delaunay wireframe
  if (cell.show_mesh && cell.triangles.length > 0) {
    ctx.strokeStyle = rgbaString(
      cell.fill ? "#ffffff" : mutedHex,
      cell.fill ? 0.22 : 0.28,
    );
    ctx.lineWidth = 0.75;
    ctx.beginPath();
    for (const tri of cell.triangles) {
      const i0 = tri[0];
      const i1 = tri[1];
      const i2 = tri[2];
      const x0 = toPxX(xs[i0]!);
      const y0 = toPxY(ys[i0]!);
      const x1 = toPxX(xs[i1]!);
      const y1 = toPxY(ys[i1]!);
      const x2 = toPxX(xs[i2]!);
      const y2 = toPxY(ys[i2]!);
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.lineTo(x2, y2);
      ctx.closePath();
    }
    ctx.stroke();
  }

  // 3. Isoline polylines
  if (cell.lines || !cell.fill) {
    const lineOp = cell.fill ? 0.74 : 0.95;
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

  // 4. Optional irregular sample points
  if (cell.show_points && xs.length > 0) {
    const dotR = Math.max(1.8, 2.2 * fscale);
    const strokeCol =
      cell.fill
        ? "#0b1120"
        : cs.text === "#0f172a" || cs.text === "#111827"
          ? "#f8fafc"
          : "#0b1120";
    ctx.fillStyle = rgbaString(txtHex, 0.88);
    ctx.strokeStyle = rgbaString(strokeCol, 0.8);
    ctx.lineWidth = 0.8;
    for (let i = 0; i < xs.length; i++) {
      const px = toPxX(xs[i]!);
      const py = toPxY(ys[i]!);
      ctx.beginPath();
      ctx.arc(px, py, dotR, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
  }

  // 5. Inline contour labels (clabel)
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
    ctx.fillText(formatTickNumber(xt), toPxX(xt), axY + axH + 4);
  }
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const yt of yTicks) {
    if (yt < yMin - 1e-6 || yt > yMax + 1e-6) continue;
    ctx.fillText(formatTickNumber(yt), axX - 6, toPxY(yt));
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

  // Interactive hover crosshair & barycentric value tooltip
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
  const zv = sampleTricontourBarycentric(cell, xv, yv);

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
  if (!hit) return;

  ctx.save();
  ctx.strokeStyle = rgbaString(txtHex, 0.32);
  ctx.lineWidth = 1;
  ctx.setLineDash([3, 3]);
  ctx.beginPath();
  ctx.moveTo(pointerWorld.x, axY);
  ctx.lineTo(pointerWorld.x, axY + axH);
  ctx.moveTo(axX, pointerWorld.y);
  ctx.lineTo(axX + axW, pointerWorld.y);
  ctx.stroke();
  ctx.setLineDash([]);
  ctx.fillStyle = inkHex;
  ctx.beginPath();
  ctx.arc(pointerWorld.x, pointerWorld.y, 3.5, 0, Math.PI * 2);
  ctx.fill();
  ctx.restore();

  renderKeyValueTooltip(ctx, rect, {
    anchorX: pointerWorld.x,
    anchorY: pointerWorld.y,
    accentColor: cs.accent,
    title: cell.label || (cell.fill ? "Tricontourf" : "Tricontour"),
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
