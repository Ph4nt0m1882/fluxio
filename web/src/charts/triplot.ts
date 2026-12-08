import type { GridRect } from "../layout";
import type { TriplotCellSpec } from "../protocol";
import type { CellLayerCacheEntry } from "../renderer";
import { MONOSPACE_STACK, rgbaString, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  computeAxisTicks,
  formatTickNumber,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  truncateCanvasText,
  type PlotArea,
} from "./axis2d";
import { computeCardUiScale, renderCardSurfaceAndFrame } from "./base";
import { renderField2DColorbar, sampleFieldColormap } from "./field2d";

export interface TriplotMathZoomState {
  xMin: number;
  xMax: number;
  yMin: number;
  yMax: number;
  baseXMin: number;
  baseXMax: number;
  baseYMin: number;
  baseYMax: number;
  plotArea: PlotArea | null;
}

const mathZoomRegistry = new Map<string, TriplotMathZoomState>();

export function resetAllTriplotMathZooms(): void {
  mathZoomRegistry.clear();
}

export function getTriplotMathZoomState(
  cellId: string,
  baseXDomain: [number, number],
  baseYDomain: [number, number],
): TriplotMathZoomState {
  let st = mathZoomRegistry.get(cellId);
  if (!st) {
    st = {
      xMin: baseXDomain[0],
      xMax: baseXDomain[1],
      yMin: baseYDomain[0],
      yMax: baseYDomain[1],
      baseXMin: baseXDomain[0],
      baseXMax: baseXDomain[1],
      baseYMin: baseYDomain[0],
      baseYMax: baseYDomain[1],
      plotArea: null,
    };
    mathZoomRegistry.set(cellId, st);
  }
  return st;
}

export function getTriplotZoomFactor(st: TriplotMathZoomState): number {
  const baseW = Math.max(1e-12, st.baseXMax - st.baseXMin);
  const curW = Math.max(1e-12, st.xMax - st.xMin);
  return baseW / curW;
}

export function isTriplotMathZoomed(cellId: string): boolean {
  const st = mathZoomRegistry.get(cellId);
  return Boolean(st && getTriplotZoomFactor(st) > 1.005);
}

export function zoomTriplotMathAt(
  cellId: string,
  worldX: number,
  worldY: number,
  factor: number,
): boolean {
  const st = mathZoomRegistry.get(cellId);
  if (!st || !st.plotArea) return false;
  const a = st.plotArea;
  if (
    worldX < a.x ||
    worldX > a.x + a.width ||
    worldY < a.y ||
    worldY > a.y + a.height
  ) {
    return false;
  }

  const u = (worldX - a.x) / Math.max(1e-6, a.width);
  const v = (a.y + a.height - worldY) / Math.max(1e-6, a.height);
  const curW = st.xMax - st.xMin;
  const curH = st.yMax - st.yMin;
  const baseW = Math.max(1e-12, st.baseXMax - st.baseXMin);
  const baseH = Math.max(1e-12, st.baseYMax - st.baseYMin);

  // Clamp zoom between 1x and 262,144x (2^18, well within float64 precision)
  const targetW = Math.max(baseW / 262144, Math.min(baseW, curW / factor));
  const targetH = Math.max(baseH / 262144, Math.min(baseH, curH / factor));
  const anchorX = st.xMin + u * curW;
  const anchorY = st.yMin + v * curH;

  st.xMin = anchorX - u * targetW;
  st.xMax = st.xMin + targetW;
  st.yMin = anchorY - v * targetH;
  st.yMax = st.yMin + targetH;
  return true;
}

export function panTriplotMath(
  cellId: string,
  dxWorld: number,
  dyWorld: number,
): boolean {
  const st = mathZoomRegistry.get(cellId);
  if (!st || !st.plotArea) return false;
  const a = st.plotArea;
  const dxMath = -(dxWorld / Math.max(1e-6, a.width)) * (st.xMax - st.xMin);
  const dyMath = (dyWorld / Math.max(1e-6, a.height)) * (st.yMax - st.yMin);
  st.xMin += dxMath;
  st.xMax += dxMath;
  st.yMin += dyMath;
  st.yMax += dyMath;
  return true;
}

export function resetTriplotMathZoom(cellId: string): boolean {
  const st = mathZoomRegistry.get(cellId);
  if (!st) return false;
  st.xMin = st.baseXMin;
  st.xMax = st.baseXMax;
  st.yMin = st.baseYMin;
  st.yMax = st.baseYMax;
  return true;
}

export interface SubdividedTri {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  x2: number;
  y2: number;
  val: number;
  depth: number;
}

/**
 * Frustum-culled recursive LOD subdivision (`sierpinski` 1->3 or `midpoint` 1->4)
 * enabling smooth 60 FPS mathematical zooming up to ~262,144x!
 */
export function subdivideVisibleTriangles(
  baseTriangles: ReadonlyArray<[number, number, number, number, number, number, number]>,
  mode: "sierpinski" | "midpoint",
  baseDepth: number,
  xMin: number,
  xMax: number,
  yMin: number,
  yMax: number,
  axW: number,
  axH: number,
  zoomFactor: number,
): { tris: SubdividedTri[]; maxReachedDepth: number } {
  const xSpan = Math.max(1e-12, xMax - xMin);
  const ySpan = Math.max(1e-12, yMax - yMin);
  const targetDepth = Math.min(
    20,
    Math.max(baseDepth, Math.ceil(baseDepth + Math.log2(Math.max(1, zoomFactor)))),
  );
  const minSplitPx = mode === "sierpinski" ? 7.5 : 11.0;
  const maxEmit = 5200;

  const stack: SubdividedTri[] = [];
  for (let i = baseTriangles.length - 1; i >= 0; i--) {
    const t = baseTriangles[i]!;
    stack.push({
      x0: t[0],
      y0: t[1],
      x1: t[2],
      y1: t[3],
      x2: t[4],
      y2: t[5],
      val: t[6],
      depth: 0,
    });
  }

  const out: SubdividedTri[] = [];
  let maxReached = 0;

  while (stack.length > 0) {
    const cur = stack.pop()!;
    const tMinX = Math.min(cur.x0, cur.x1, cur.x2);
    const tMaxX = Math.max(cur.x0, cur.x1, cur.x2);
    const tMinY = Math.min(cur.y0, cur.y1, cur.y2);
    const tMaxY = Math.max(cur.y0, cur.y1, cur.y2);
    // Frustum culling: skip completely off-screen sub-triangles!
    if (tMaxX < xMin || tMinX > xMax || tMaxY < yMin || tMinY > yMax) {
      continue;
    }

    const pxW = ((tMaxX - tMinX) / xSpan) * axW;
    const pxH = ((tMaxY - tMinY) / ySpan) * axH;
    const pxSize = Math.max(pxW, pxH);

    if (
      cur.depth < targetDepth &&
      pxSize > minSplitPx &&
      out.length + stack.length < maxEmit
    ) {
      const m01x = 0.5 * (cur.x0 + cur.x1);
      const m01y = 0.5 * (cur.y0 + cur.y1);
      const m12x = 0.5 * (cur.x1 + cur.x2);
      const m12y = 0.5 * (cur.y1 + cur.y2);
      const m20x = 0.5 * (cur.x2 + cur.x0);
      const m20y = 0.5 * (cur.y2 + cur.y0);
      const d1 = cur.depth + 1;
      if (mode === "sierpinski") {
        stack.push({ x0: m20x, y0: m20y, x1: m12x, y1: m12y, x2: cur.x2, y2: cur.y2, val: cur.val * 0.65 + 0.35, depth: d1 });
        stack.push({ x0: m01x, y0: m01y, x1: cur.x1, y1: cur.y1, x2: m12x, y2: m12y, val: cur.val * 0.65 + 0.22, depth: d1 });
        stack.push({ x0: cur.x0, y0: cur.y0, x1: m01x, y1: m01y, x2: m20x, y2: m20y, val: cur.val * 0.65 + 0.05, depth: d1 });
      } else {
        stack.push({ x0: m01x, y0: m01y, x1: m12x, y1: m12y, x2: m20x, y2: m20y, val: cur.val * 0.72 + 0.2, depth: d1 });
        stack.push({ x0: m20x, y0: m20y, x1: m12x, y1: m12y, x2: cur.x2, y2: cur.y2, val: cur.val * 0.72 + 0.28, depth: d1 });
        stack.push({ x0: m01x, y0: m01y, x1: cur.x1, y1: cur.y1, x2: m12x, y2: m12y, val: cur.val * 0.72 + 0.16, depth: d1 });
        stack.push({ x0: cur.x0, y0: cur.y0, x1: m01x, y1: m01y, x2: m20x, y2: m20y, val: cur.val * 0.72 + 0.05, depth: d1 });
      }
    } else {
      if (cur.depth > maxReached) maxReached = cur.depth;
      out.push(cur);
    }
  }

  return { tris: out, maxReachedDepth: maxReached };
}

function pointInTri(
  px: number,
  py: number,
  x0: number,
  y0: number,
  x1: number,
  y1: number,
  x2: number,
  y2: number,
): boolean {
  const d1 = (px - x1) * (y0 - y1) - (x0 - x1) * (py - y1);
  const d2 = (px - x2) * (y1 - y2) - (x1 - x2) * (py - y2);
  const d3 = (px - x0) * (y2 - y0) - (x2 - x0) * (py - y0);
  const hasNeg = d1 < 0 || d2 < 0 || d3 < 0;
  const hasPos = d1 > 0 || d2 > 0 || d3 > 0;
  return !(hasNeg && hasPos);
}

function formatZoomBadge(z: number): string {
  if (z >= 10000) return `×${(z / 1000).toFixed(0)}k`;
  if (z >= 1000) return `×${(z / 1000).toFixed(1)}k`;
  if (z >= 10) return `×${Math.round(z)}`;
  return `×${z.toFixed(1)}`;
}

export function renderTriplotChart(
  ctx: CanvasRenderingContext2D,
  cell: TriplotCellSpec,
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
  const hasHeader = titleText.length > 0 || cell.math_zoom;
  const padT = Math.round((hasHeader ? 36 : 16) * fscale);
  const padB = Math.round((cell.xlabel ? 36 : 26) * fscale);

  if (titleText) {
    ctx.save();
    ctx.font = `700 ${Math.round(13 * fscale)}px ${fontFam}`;
    ctx.fillStyle = rgbaString(inkHex, isRev ? 0.96 : 0.95);
    ctx.textBaseline = "top";
    ctx.textAlign = "left";
    ctx.fillText(
      truncateCanvasText(ctx, titleText, Math.max(40, width - padL - padR - (cell.math_zoom ? 76 * fscale : 0))),
      x + Math.round(16 * fscale),
      y + Math.round(11 * fscale),
    );
    ctx.restore();
  }

  const axX = x + padL;
  const axY = y + padT;
  const axW = Math.max(24, width - padL - padR);
  const axH = Math.max(24, height - padT - padB);

  const mz = cell.math_zoom
    ? getTriplotMathZoomState(cell.id, cell.x_domain, cell.y_domain)
    : null;
  if (mz) {
    mz.plotArea = { x: axX, y: axY, width: axW, height: axH };
  }

  const xMin = mz ? mz.xMin : cell.x_domain[0];
  const xMax = mz ? mz.xMax : cell.x_domain[1] > xMin ? cell.x_domain[1] : xMin + 1;
  const yMin = mz ? mz.yMin : cell.y_domain[0];
  const yMax = mz ? mz.yMax : cell.y_domain[1] > yMin ? cell.y_domain[1] : yMin + 1;
  const xSpan = Math.max(1e-12, xMax - xMin);
  const ySpan = Math.max(1e-12, yMax - yMin);
  const zoomFactor = mz ? getTriplotZoomFactor(mz) : 1;

  const toPxX = (xv: number): number => axX + ((xv - xMin) / xSpan) * axW;
  const toPxY = (yv: number): number => axY + axH - ((yv - yMin) / ySpan) * axH;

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

  ctx.beginPath();
  ctx.rect(axX, axY, axW, axH);
  ctx.clip();

  // Compute triangles to draw (dynamic LOD subdivision when subdivide is active!)
  let drawTris: SubdividedTri[];
  let reachedDepth = cell.depth;
  if (cell.subdivide && cell.base_triangles.length > 0) {
    const res = subdivideVisibleTriangles(
      cell.base_triangles,
      cell.subdivide,
      cell.depth,
      xMin,
      xMax,
      yMin,
      yMax,
      axW,
      axH,
      zoomFactor,
    );
    drawTris = res.tris;
    reachedDepth = res.maxReachedDepth;
  } else {
    drawTris = cell.render_triangles.map((t) => ({
      x0: t[0],
      y0: t[1],
      x1: t[2],
      y1: t[3],
      x2: t[4],
      y2: t[5],
      val: t[6],
      depth: 0,
    }));
  }

  const vmin = cell.vmin ?? 0;
  const vmax = cell.vmax ?? 1;
  const vSpan = Math.max(1e-12, vmax - vmin);
  const fillCol = cell.fill_color || cs.accent;
  const edgeCol = cell.edgecolor || (cell.fill ? "#0f172a" : cs.accent);
  const edgeAlpha = cell.fill ? 0.5 : 0.92;
  const alpha = Math.max(0.1, Math.min(1, cell.alpha));
  ctx.lineWidth = Math.max(0.4, cell.linewidth);
  ctx.lineJoin = "round";

  for (const t of drawTris) {
    const p0x = toPxX(t.x0), p0y = toPxY(t.y0);
    const p1x = toPxX(t.x1), p1y = toPxY(t.y1);
    const p2x = toPxX(t.x2), p2y = toPxY(t.y2);
    ctx.beginPath();
    ctx.moveTo(p0x, p0y);
    ctx.lineTo(p1x, p1y);
    ctx.lineTo(p2x, p2y);
    ctx.closePath();
    if (cell.fill) {
      const colHex = cell.use_cmap
        ? sampleFieldColormap(Math.max(0, Math.min(1, (t.val - vmin) / vSpan)), cell.cmap)
        : fillCol;
      ctx.fillStyle = rgbaString(colHex, alpha);
      ctx.fill();
    }
    ctx.strokeStyle = rgbaString(edgeCol, edgeAlpha);
    ctx.stroke();
  }

  if (cell.show_nodes && !cell.subdivide) {
    const nr = Math.max(2, cell.node_size);
    ctx.fillStyle = rgbaString(isRev ? cs.reverse_ink : "#f8fafc", 0.95);
    ctx.strokeStyle = rgbaString(cs.accent, 0.95);
    ctx.lineWidth = 1.2;
    for (let i = 0; i < cell.x.length; i++) {
      const px = toPxX(cell.x[i]!);
      const py = toPxY(cell.y[i]!);
      ctx.beginPath();
      ctx.arc(px, py, nr, 0, Math.PI * 2);
      ctx.fill();
      ctx.stroke();
    }
  }
  ctx.restore();

  // Live Math-Zoom HUD badge (top-right)
  if (cell.math_zoom) {
    const badgeTxt = cell.subdivide
      ? `${formatZoomBadge(zoomFactor)} · L${reachedDepth}`
      : formatZoomBadge(zoomFactor);
    ctx.save();
    const bfs = Math.max(8.5, Math.round(9.5 * fscale));
    ctx.font = `700 ${bfs}px ${MONOSPACE_STACK}`;
    const btw = ctx.measureText(badgeTxt).width;
    const bw = btw + 12 * fscale;
    const bh = 18 * fscale;
    const bx = x + width - Math.round(14 * fscale) - bw;
    const by = y + Math.round(9 * fscale);
    ctx.fillStyle = rgbaString(cs.accent, zoomFactor > 1.05 ? 0.28 : 0.14);
    ctx.strokeStyle = rgbaString(cs.accent, zoomFactor > 1.05 ? 0.85 : 0.45);
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.roundRect(bx, by, bw, bh, 5);
    ctx.fill();
    ctx.stroke();
    ctx.fillStyle = rgbaString(inkHex, 0.96);
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(badgeTxt, bx + bw * 0.5, by + bh * 0.5 + 0.5);
    ctx.restore();
  }

  // Ticks & axis labels
  ctx.save();
  const tickFs = Math.max(8.5, Math.round(9.5 * fscale));
  ctx.font = `500 ${tickFs}px ${fontFam}`;
  ctx.fillStyle = rgbaString(mutedHex, isRev ? 0.85 : 0.78);
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (const xt of xTicks) {
    if (xt < xMin - 1e-9 || xt > xMax + 1e-9) continue;
    ctx.fillText(formatTickNumber(xt), toPxX(xt), axY + axH + 4);
  }
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const yt of yTicks) {
    if (yt < yMin - 1e-9 || yt > yMax + 1e-9) continue;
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

  // Interactive hover triangle highlight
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

  const mx = xMin + ((pointerWorld.x - axX) / axW) * xSpan;
  const my = yMin + ((axY + axH - pointerWorld.y) / axH) * ySpan;

  const hit = resolveStickyHoverTarget<number, { idx: number; tri: SubdividedTri }>(
    cell.id,
    pointerWorld,
    () => {
      for (let i = 0; i < drawTris.length; i++) {
        const t = drawTris[i]!;
        if (pointInTri(mx, my, t.x0, t.y0, t.x1, t.y1, t.x2, t.y2)) {
          return { id: i, target: { idx: i, tri: t } };
        }
      }
      return null;
    },
    (id) => (id >= 0 && id < drawTris.length ? { idx: id, tri: drawTris[id]! } : null),
  );

  if (hit) {
    const t = hit.tri;
    ctx.save();
    ctx.beginPath();
    ctx.moveTo(toPxX(t.x0), toPxY(t.y0));
    ctx.lineTo(toPxX(t.x1), toPxY(t.y1));
    ctx.lineTo(toPxX(t.x2), toPxY(t.y2));
    ctx.closePath();
    ctx.strokeStyle = rgbaString("#ffffff", 0.92);
    ctx.lineWidth = 1.8;
    ctx.stroke();
    ctx.restore();

    const area = 0.5 * Math.abs((t.x1 - t.x0) * (t.y2 - t.y0) - (t.x2 - t.x0) * (t.y1 - t.y0));
    const rows: Array<[string, string]> = [
      ["Value", formatTickNumber(t.val)],
      ["Area", area < 1e-3 ? area.toExponential(2) : formatTickNumber(area)],
    ];
    if (cell.subdivide) {
      rows.push(["Depth", `L${t.depth} (${formatZoomBadge(zoomFactor)})`]);
    }
    renderKeyValueTooltip(ctx, rect, {
      anchorX: pointerWorld.x,
      anchorY: pointerWorld.y,
      accentColor: cs.accent,
      title: `Triangle #${hit.idx}`,
      rows,
      highlightRowIndex: 0,
      font: fontFam,
      alpha: 0.96,
    });
  }
}
