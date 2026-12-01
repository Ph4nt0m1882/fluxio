import type { GridRect } from "../layout";
import { formatNumberValue, type Hist2DCellSpec } from "../protocol";
import type { CellLayerCacheEntry } from "../renderer";
import {
  MONOSPACE_STACK,
  rgbaString,
  smoothstep,
  type ResolvedCellStyle,
} from "../themes";
import {
  clearStickyHoverTarget,
  computeAxisTicks,
  formatTickNumber,
  resolveStickyHoverTarget,
  truncateCanvasText,
  type PlotArea,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
} from "./base";
import {
  getField2DCameraState,
  isCameraEffectively3D,
  projectFieldPoint3D,
  renderField2DColorbar,
  renderField2DToggleBadge,
  sampleFieldColormap,
  sampleFieldColormapRgb,
  shadeRgbHex,
  stepField2DCamera,
} from "./field2d";

interface Hist2DHoverTarget {
  ix: number;
  iy: number;
  x0: number;
  x1: number;
  y0: number;
  y1: number;
  val: number;
  anchorX: number;
  anchorY: number;
  color: string;
}

interface PrismHitQuad {
  ix: number;
  iy: number;
  topQuad: Array<{ x: number; y: number }>;
  wallU?: Array<{ x: number; y: number }>;
  wallV?: Array<{ x: number; y: number }>;
  anchorX: number;
  anchorY: number;
  color: string;
}

function pointInConvexQuad(
  px: number,
  py: number,
  q: ReadonlyArray<{ x: number; y: number }>,
): boolean {
  if (q.length < 3) return false;
  let pos = 0;
  let neg = 0;
  for (let i = 0; i < q.length; i++) {
    const a = q[i]!;
    const b = q[(i + 1) % q.length]!;
    const cross = (b.x - a.x) * (py - a.y) - (b.y - a.y) * (px - a.x);
    if (cross > 1e-6) pos++;
    else if (cross < -1e-6) neg++;
    if (pos > 0 && neg > 0) return false;
  }
  return true;
}

function resolveVRange(cell: Hist2DCellSpec): [number, number] {
  let maxV = 0;
  let hasAny = false;
  for (const row of cell.grid_values) {
    for (const v of row) {
      if (!Number.isFinite(v)) continue;
      if (cell.cmin !== null && v < cell.cmin) continue;
      if (cell.cmax !== null && v > cell.cmax) continue;
      if (!hasAny || v > maxV) {
        maxV = v;
        hasAny = true;
      }
    }
  }
  const v0 = cell.vmin !== null ? cell.vmin : 0;
  let v1 = cell.vmax !== null ? cell.vmax : hasAny ? maxV : 1;
  if (v1 <= v0) v1 = v0 + 1;
  return [v0, v1];
}

function isBinVisible(cell: Hist2DCellSpec, val: number): boolean {
  if (!Number.isFinite(val)) return false;
  if (cell.cmin !== null && val < cell.cmin) return false;
  if (cell.cmax !== null && val > cell.cmax) return false;
  if (!cell.show_empty && val <= 0) return false;
  return true;
}

function drawQuad(
  ctx: CanvasRenderingContext2D,
  q: ReadonlyArray<{ x: number; y: number }>,
  fill: string,
  stroke?: string,
  lineWidth = 0.7,
): void {
  if (q.length < 3) return;
  ctx.beginPath();
  ctx.moveTo(q[0]!.x, q[0]!.y);
  for (let i = 1; i < q.length; i++) {
    ctx.lineTo(q[i]!.x, q[i]!.y);
  }
  ctx.closePath();
  ctx.fillStyle = fill;
  ctx.fill();
  if (stroke) {
    ctx.lineWidth = lineWidth;
    ctx.strokeStyle = stroke;
    ctx.stroke();
  }
}

export function renderHist2DChart(
  ctx: CanvasRenderingContext2D,
  cell: Hist2DCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  _dpr = 1,
  _cacheEntry?: CellLayerCacheEntry,
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const cardUi = computeCardUiScale(rect.width, rect.height);
  const s = cs.font_scale * cardUi;
  const isRev = cs.variant === "reverse";
  const isMono = cs.variant === "text";
  const font = isMono ? MONOSPACE_STACK : cs.font;
  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const inkAlpha = isRev ? cs.muted_opacity : 0.85;

  const cam = getField2DCameraState(
    cell.id,
    cell.view,
    cell.elev,
    cell.azim,
    cell.allow_3d,
  );
  stepField2DCamera(cam);
  const in3D = isCameraEffectively3D(cam);

  const padX = 20 * s;
  const padY = 12 * s;
  // Reserve space on the top-right if the card sits near y=0 where the floating viewer toolbar lives
  const toolbarGuard = rect.y < 54 ? Math.min(rect.width * 0.42, 225) : 0;
  const liveReserve = cell.dynamic ? 18 * s : 0;
  const badgeReserve = cell.allow_3d ? 48 * s : 0;

  const title = cell.label.trim();
  let titleWidth = 0;
  if (title.length > 0) {
    const hdrPx = Math.round(14 * s);
    ctx.save();
    ctx.font = `700 ${hdrPx}px ${font}`;
    ctx.textBaseline = "top";
    ctx.textAlign = "left";
    const maxTitleW = Math.max(
      40,
      rect.width - padX * 2 - badgeReserve - liveReserve - toolbarGuard,
    );
    const fit = truncateCanvasText(ctx, title, maxTitleW);
    titleWidth = ctx.measureText(fit).width;
    ctx.fillStyle = isRev
      ? rgbaString(cs.reverse_ink, cs.text_opacity)
      : rgbaString(cs.text, cs.text_opacity);
    ctx.fillText(fit, rect.x + padX, rect.y + padY + 1 * s);
    ctx.restore();
  }

  const badgeLeftX =
    rect.x + padX + (titleWidth > 0 ? titleWidth + 10 * s : 0);
  const badgeAdvance = renderField2DToggleBadge(
    ctx,
    cam,
    badgeLeftX,
    rect.y + padY - 1 * s,
    s,
    cs,
    pointerWorld,
  );

  if (cell.dynamic) {
    const dotX =
      rect.y < 54
        ? badgeLeftX + badgeAdvance + 6 * s
        : rect.x + rect.width - padX - 4;
    const dotY = rect.y + padY + 8.5 * s;
    ctx.beginPath();
    ctx.arc(dotX, dotY, 4.2, 0, Math.PI * 2);
    ctx.fillStyle = playing ? "#22c55e" : "#eab308";
    ctx.fill();
  }

  const hasHeader = title.length > 0 || cell.allow_3d || cell.dynamic;
  const xEdges = cell.x_edges.length >= 2 ? cell.x_edges : [0, 1];
  const yEdges = cell.y_edges.length >= 2 ? cell.y_edges : [0, 1];
  const xMin = cell.xmin ?? (cell.xlim ? cell.xlim[0] : xEdges[0]!);
  const xMax =
    (cell.xmax ?? (cell.xlim ? cell.xlim[1] : xEdges[xEdges.length - 1]!)) > xMin
      ? (cell.xmax ?? (cell.xlim ? cell.xlim[1] : xEdges[xEdges.length - 1]!))
      : xMin + 1;
  const yMin = cell.ymin ?? (cell.ylim ? cell.ylim[0] : yEdges[0]!);
  const yMax =
    (cell.ymax ?? (cell.ylim ? cell.ylim[1] : yEdges[yEdges.length - 1]!)) > yMin
      ? (cell.ymax ?? (cell.ylim ? cell.ylim[1] : yEdges[yEdges.length - 1]!))
      : yMin + 1;

  const [vmin, vmax] = resolveVRange(cell);
  const epsX = (xMax - xMin) * 1e-6;
  const epsY = (yMax - yMin) * 1e-6;
  const epsZ = (vmax - vmin) * 1e-6;
  const xTicks = computeAxisTicks(xMin, xMax, 5, cell.xstep).filter(
    (t) => t >= xMin - epsX && t <= xMax + epsX,
  );
  const yTicks = computeAxisTicks(yMin, yMax, 5, cell.ystep).filter(
    (t) => t >= yMin - epsY && t <= yMax + epsY,
  );
  const zTicks = computeAxisTicks(vmin, vmax, 4).filter(
    (t) => t >= vmin - epsZ && t <= vmax + epsZ,
  );
  if (zTicks.length === 0 || vmax - zTicks[zTicks.length - 1]! > 0.22 * (vmax - vmin)) {
    zTicks.push(Number(vmax.toFixed(4)));
  }

  const tickFontPx = Math.max(9, Math.round(10.5 * s));
  ctx.font = `500 ${tickFontPx}px ${font}`;
  let maxYTickW = 18 * s;
  for (const yt of yTicks) {
    maxYTickW = Math.max(maxYTickW, ctx.measureText(formatTickNumber(yt)).width);
  }
  let maxZTickW = 18 * s;
  for (const zt of zTicks) {
    maxZTickW = Math.max(maxZTickW, ctx.measureText(formatTickNumber(zt)).width);
  }

  const tiltBlend = Math.max(0, Math.min(1, (90 - cam.elev) / 22));
  const left2D = maxYTickW + (cell.ylabel ? 34 : 18) * s;
  const left3D = 22 * s;
  const leftPad = left2D + (left3D - left2D) * tiltBlend;
  const bot2D = (cell.xlabel ? 40 : 25) * s;
  const bot3D = 22 * s;
  const botPad = bot2D + (bot3D - bot2D) * tiltBlend;
  const topPad = (hasHeader ? 38 : 16) * s;
  const cbarReserve = cell.colorbar ? 22 * s + maxZTickW + 18 * s : 16 * s;

  const area: PlotArea = {
    x: rect.x + leftPad,
    y: rect.y + topPad,
    width: Math.max(40, rect.width - leftPad - cbarReserve),
    height: Math.max(40, rect.height - topPad - botPad),
  };

  const nx = Math.max(1, xEdges.length - 1);
  const ny = Math.max(1, yEdges.length - 1);
  const prismHits: PrismHitQuad[] = [];

  if (!in3D) {
    // --- Pure 2D Orthographic Top-Down Grid ---
    ctx.save();
    ctx.fillStyle = isRev
      ? rgbaString(cs.reverse_ink, 0.08)
      : "rgba(9, 13, 22, 0.36)";
    ctx.fillRect(area.x, area.y, area.width, area.height);

    ctx.beginPath();
    ctx.rect(area.x, area.y, area.width, area.height);
    ctx.clip();

    for (let iy = 0; iy < ny; iy++) {
      const rowVals = cell.grid_values[iy];
      if (!rowVals) continue;
      const y0 = yEdges[iy]!;
      const y1 = yEdges[iy + 1]!;
      const py1 = area.y + area.height - ((y0 - yMin) / (yMax - yMin)) * area.height;
      const py0 = area.y + area.height - ((y1 - yMin) / (yMax - yMin)) * area.height;
      const gh = (py1 - py0) * cell.gap * 0.5;

      for (let ix = 0; ix < nx; ix++) {
        const val = rowVals[ix] ?? 0;
        if (!isBinVisible(cell, val)) continue;
        const x0 = xEdges[ix]!;
        const x1 = xEdges[ix + 1]!;
        const px0 = area.x + ((x0 - xMin) / (xMax - xMin)) * area.width;
        const px1 = area.x + ((x1 - xMin) / (xMax - xMin)) * area.width;
        const gw = (px1 - px0) * cell.gap * 0.5;
        const col = sampleFieldColormap((val - vmin) / (vmax - vmin), cell.cmap);
        ctx.fillStyle = rgbaString(col, cell.alpha);
        ctx.fillRect(
          px0 + gw,
          py0 + gh,
          Math.max(0.7, px1 - px0 - gw * 2 + (cell.gap === 0 ? 0.35 : 0)),
          Math.max(0.7, py1 - py0 - gh * 2 + (cell.gap === 0 ? 0.35 : 0)),
        );
      }
    }

    if (cell.grid) {
      ctx.beginPath();
      ctx.strokeStyle = rgbaString(inkBase, 0.16);
      ctx.lineWidth = 1;
      for (const xt of xTicks) {
        const px = area.x + ((xt - xMin) / (xMax - xMin)) * area.width;
        ctx.moveTo(px, area.y);
        ctx.lineTo(px, area.y + area.height);
      }
      for (const yt of yTicks) {
        const py = area.y + area.height - ((yt - yMin) / (yMax - yMin)) * area.height;
        ctx.moveTo(area.x, py);
        ctx.lineTo(area.x + area.width, py);
      }
      ctx.stroke();
    }
    ctx.restore();

    // 2D L-spine, ticks, and X/Y labels
    ctx.save();
    ctx.strokeStyle = rgbaString(inkBase, 0.36);
    ctx.lineWidth = 1.2;
    ctx.beginPath();
    ctx.moveTo(area.x, area.y);
    ctx.lineTo(area.x, area.y + area.height);
    ctx.lineTo(area.x + area.width, area.y + area.height);
    ctx.stroke();

    ctx.font = `500 ${tickFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, inkAlpha);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (const xt of xTicks) {
      const px = area.x + ((xt - xMin) / (xMax - xMin)) * area.width;
      ctx.fillText(formatTickNumber(xt), px, area.y + area.height + 6 * s);
    }
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (const yt of yTicks) {
      const py = area.y + area.height - ((yt - yMin) / (yMax - yMin)) * area.height;
      ctx.fillText(formatTickNumber(yt), area.x - 7 * s, py);
    }

    const labelFontPx = Math.max(10, Math.round(11.5 * s));
    ctx.font = `600 ${labelFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, Math.min(1, inkAlpha + 0.1));
    if (cell.xlabel) {
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillText(cell.xlabel, area.x + area.width * 0.5, area.y + area.height + 23 * s);
    }
    if (cell.ylabel) {
      ctx.save();
      ctx.translate(Math.max(rect.x + 10 * s, area.x - maxYTickW - 18 * s), area.y + area.height * 0.5);
      ctx.rotate(-Math.PI / 2);
      ctx.textAlign = "center";
      ctx.textBaseline = "bottom";
      ctx.fillText(cell.ylabel, 0, 0);
      ctx.restore();
    }
    ctx.restore();
  } else {
    // --- Desynchronized 3D Extruded Prisms (O(Nx * Ny) Deterministic Painter's Traversal) ---
    const extrude = Math.max(0, Math.min(1, (90 - cam.elev) / 14));
    const proj = (u: number, v: number, hn: number) =>
      projectFieldPoint3D(
        u,
        v,
        hn * extrude,
        area,
        cam.elev,
        cam.azim,
        cell.zscale,
      );

    ctx.save();
    const floorQuad = [
      proj(-0.5, -0.5, 0),
      proj(0.5, -0.5, 0),
      proj(0.5, 0.5, 0),
      proj(-0.5, 0.5, 0),
    ];
    drawQuad(
      ctx,
      floorQuad,
      isRev ? rgbaString(cs.reverse_ink, 0.09) : "rgba(9, 13, 22, 0.44)",
      rgbaString(inkBase, 0.36),
      1.1,
    );

    // Subtle 3D floor gridlines
    ctx.beginPath();
    ctx.strokeStyle = rgbaString(inkBase, 0.15);
    ctx.lineWidth = 1;
    for (const gu of [-0.25, 0, 0.25]) {
      const a = proj(gu, -0.5, 0);
      const b = proj(gu, 0.5, 0);
      ctx.moveTo(a.x, a.y);
      ctx.lineTo(b.x, b.y);
      const c = proj(-0.5, gu, 0);
      const d = proj(0.5, gu, 0);
      ctx.moveTo(c.x, c.y);
      ctx.lineTo(d.x, d.y);
    }
    ctx.stroke();

    const phi = ((cam.azim + 90) * Math.PI) / 180;
    const sinP = Math.sin(phi);
    const cosP = Math.cos(phi);

    // Z-axis post on back-left corner
    const zxU = cosP >= 0 ? -0.5 : 0.5;
    const zyV = sinP >= 0 ? 0.5 : -0.5;
    if (extrude > 0.15) {
      const zBot = proj(zxU, zyV, 0);
      const zTop = proj(zxU, zyV, 1);
      ctx.beginPath();
      ctx.strokeStyle = rgbaString(inkBase, 0.42 * extrude);
      ctx.lineWidth = 1.2;
      ctx.moveTo(zBot.x, zBot.y);
      ctx.lineTo(zTop.x, zTop.y);
      ctx.stroke();

      ctx.font = `500 ${tickFontPx}px ${font}`;
      ctx.fillStyle = rgbaString(inkBase, inkAlpha * extrude);
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      for (const zt of zTicks) {
        const zn = Math.max(0, Math.min(1, (zt - vmin) / (vmax - vmin)));
        const zp = proj(zxU, zyV, zn);
        ctx.fillText(formatTickNumber(zt), zp.x - 6 * s, zp.y);
      }
      if (cell.zlabel) {
        const zLblPt = proj(zxU, zyV, 1.09);
        ctx.font = `600 ${Math.max(10, Math.round(11 * s))}px ${font}`;
        ctx.textAlign = "center";
        ctx.textBaseline = "bottom";
        ctx.fillText(cell.zlabel, zLblPt.x, zLblPt.y);
      }
    }

    const effGap = Math.max(cell.gap, 0.06 * extrude);
    const rimStroke = "rgba(9, 13, 22, 0.52)";

    const iyStart = cosP >= 0 ? ny - 1 : 0;
    const iyEnd = cosP >= 0 ? -1 : ny;
    const iyStep = cosP >= 0 ? -1 : 1;

    const ixStart = sinP >= 0 ? nx - 1 : 0;
    const ixEnd = sinP >= 0 ? -1 : nx;
    const ixStep = sinP >= 0 ? -1 : 1;

    for (let iy = iyStart; iy !== iyEnd; iy += iyStep) {
      const rowVals = cell.grid_values[iy];
      if (!rowVals) continue;
      const y0 = yEdges[iy]!;
      const y1 = yEdges[iy + 1]!;
      const v0r = (y0 - yMin) / (yMax - yMin) - 0.5;
      const v1r = (y1 - yMin) / (yMax - yMin) - 0.5;
      const dv = (v1r - v0r) * effGap * 0.5;
      const v0 = v0r + dv;
      const v1 = v1r - dv;

      for (let ix = ixStart; ix !== ixEnd; ix += ixStep) {
        const val = rowVals[ix] ?? 0;
        if (!isBinVisible(cell, val)) continue;
        const x0 = xEdges[ix]!;
        const x1 = xEdges[ix + 1]!;
        const u0r = (x0 - xMin) / (xMax - xMin) - 0.5;
        const u1r = (x1 - xMin) / (xMax - xMin) - 0.5;
        const du = (u1r - u0r) * effGap * 0.5;
        const u0 = u0r + du;
        const u1 = u1r - du;

        const normT = (val - vmin) / (vmax - vmin);
        const hn = Math.max(0, Math.min(1, normT));
        const rgbTop = sampleFieldColormapRgb(normT, cell.cmap);
        const hexTop = shadeRgbHex(rgbTop, 1.0);
        const fillTop = rgbaString(hexTop, cell.alpha);
        const fillU = rgbaString(shadeRgbHex(rgbTop, 0.76), cell.alpha);
        const fillV = rgbaString(shadeRgbHex(rgbTop, 0.54), cell.alpha);

        let wallU: Array<{ x: number; y: number }> | undefined;
        let wallV: Array<{ x: number; y: number }> | undefined;

        if (hn * extrude > 1e-3) {
          const uf = sinP >= 0 ? u0 : u1;
          wallU = [proj(uf, v0, 0), proj(uf, v1, 0), proj(uf, v1, hn), proj(uf, v0, hn)];
          drawQuad(ctx, wallU, fillU, rimStroke, 0.65);

          const vf = cosP >= 0 ? v0 : v1;
          wallV = [proj(u0, vf, 0), proj(u1, vf, 0), proj(u1, vf, hn), proj(u0, vf, hn)];
          drawQuad(ctx, wallV, fillV, rimStroke, 0.65);
        }

        const topQuad = [
          proj(u0, v0, hn),
          proj(u1, v0, hn),
          proj(u1, v1, hn),
          proj(u0, v1, hn),
        ];
        drawQuad(ctx, topQuad, fillTop, rimStroke, 0.65);

        const topCenter = proj((u0 + u1) * 0.5, (v0 + v1) * 0.5, hn);
        prismHits.push({
          ix,
          iy,
          topQuad,
          wallU,
          wallV,
          anchorX: topCenter.x,
          anchorY: topCenter.y,
          color: hexTop,
        });
      }
    }

    // 3D Floor Axis Labels
    ctx.font = `600 ${Math.max(10, Math.round(11 * s))}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, inkAlpha);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    if (cell.xlabel) {
      const xp = proj(0, cosP >= 0 ? -0.58 : 0.58, 0);
      ctx.fillText(cell.xlabel, xp.x, xp.y);
    }
    if (cell.ylabel) {
      const yp = proj(sinP >= 0 ? -0.58 : 0.58, 0, 0);
      ctx.fillText(cell.ylabel, yp.x, yp.y);
    }
    ctx.restore();
  }

  if (cell.colorbar) {
    renderField2DColorbar(
      ctx,
      area,
      vmin,
      vmax,
      zTicks,
      cell.cmap,
      cell.colorbar_label,
      cs,
      s,
    );
  }

  // --- Sticky Hover Highlight & Tooltip (2D Grid OR 3D Prism) ---
  if (!pointerWorld || rawHover <= 0.01) {
    if (!pointerWorld) clearStickyHoverTarget(cell.id);
    return;
  }

  const hovered = resolveStickyHoverTarget<
    { ix: number; iy: number },
    Hist2DHoverTarget
  >(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      if (!in3D) {
        if (
          wx < area.x ||
          wx > area.x + area.width ||
          wy < area.y ||
          wy > area.y + area.height
        ) {
          return null;
        }
        const dx = xMin + ((wx - area.x) / area.width) * (xMax - xMin);
        const dy = yMax - ((wy - area.y) / area.height) * (yMax - yMin);
        let hitIx = -1;
        let hitIy = -1;
        for (let ix = 0; ix < nx; ix++) {
          if (dx >= xEdges[ix]! && dx <= xEdges[ix + 1]!) {
            hitIx = ix;
            break;
          }
        }
        for (let iy = 0; iy < ny; iy++) {
          if (dy >= yEdges[iy]! && dy <= yEdges[iy + 1]!) {
            hitIy = iy;
            break;
          }
        }
        if (hitIx < 0 || hitIy < 0) return null;
        const val = cell.grid_values[hitIy]?.[hitIx] ?? 0;
        if (!isBinVisible(cell, val)) return null;
        const x0 = xEdges[hitIx]!;
        const x1 = xEdges[hitIx + 1]!;
        const y0 = yEdges[hitIy]!;
        const y1 = yEdges[hitIy + 1]!;
        const cx = area.x + (((x0 + x1) * 0.5 - xMin) / (xMax - xMin)) * area.width;
        const cy =
          area.y +
          area.height -
          (((y0 + y1) * 0.5 - yMin) / (yMax - yMin)) * area.height;
        const col = sampleFieldColormap((val - vmin) / (vmax - vmin), cell.cmap);
        return {
          id: { ix: hitIx, iy: hitIy },
          target: { ix: hitIx, iy: hitIy, x0, x1, y0, y1, val, anchorX: cx, anchorY: cy, color: col },
        };
      }

      // Front-to-back reverse traversal over drawn 3D prisms
      for (let k = prismHits.length - 1; k >= 0; k--) {
        const pr = prismHits[k]!;
        if (
          pointInConvexQuad(wx, wy, pr.topQuad) ||
          (pr.wallU && pointInConvexQuad(wx, wy, pr.wallU)) ||
          (pr.wallV && pointInConvexQuad(wx, wy, pr.wallV))
        ) {
          const val = cell.grid_values[pr.iy]?.[pr.ix] ?? 0;
          return {
            id: { ix: pr.ix, iy: pr.iy },
            target: {
              ix: pr.ix,
              iy: pr.iy,
              x0: xEdges[pr.ix]!,
              x1: xEdges[pr.ix + 1]!,
              y0: yEdges[pr.iy]!,
              y1: yEdges[pr.iy + 1]!,
              val,
              anchorX: pr.anchorX,
              anchorY: pr.anchorY,
              color: pr.color,
            },
          };
        }
      }
      return null;
    },
    (id) => {
      if (id.iy < 0 || id.iy >= ny || id.ix < 0 || id.ix >= nx) return null;
      const val = cell.grid_values[id.iy]?.[id.ix] ?? 0;
      if (!isBinVisible(cell, val)) return null;
      const x0 = xEdges[id.ix]!;
      const x1 = xEdges[id.ix + 1]!;
      const y0 = yEdges[id.iy]!;
      const y1 = yEdges[id.iy + 1]!;
      const col = sampleFieldColormap((val - vmin) / (vmax - vmin), cell.cmap);
      if (!in3D) {
        const cx = area.x + (((x0 + x1) * 0.5 - xMin) / (xMax - xMin)) * area.width;
        const cy =
          area.y +
          area.height -
          (((y0 + y1) * 0.5 - yMin) / (yMax - yMin)) * area.height;
        return { ix: id.ix, iy: id.iy, x0, x1, y0, y1, val, anchorX: cx, anchorY: cy, color: col };
      }
      const match = prismHits.find((p) => p.ix === id.ix && p.iy === id.iy);
      if (!match) return null;
      return {
        ix: id.ix,
        iy: id.iy,
        x0,
        x1,
        y0,
        y1,
        val,
        anchorX: match.anchorX,
        anchorY: match.anchorY,
        color: match.color,
      };
    },
  );

  if (!hovered) return;
  const hAlpha = smoothstep(rawHover);

  ctx.save();
  ctx.globalAlpha = hAlpha;

  if (!in3D) {
    const px0 = area.x + ((hovered.x0 - xMin) / (xMax - xMin)) * area.width;
    const px1 = area.x + ((hovered.x1 - xMin) / (xMax - xMin)) * area.width;
    const py1 = area.y + area.height - ((hovered.y0 - yMin) / (yMax - yMin)) * area.height;
    const py0 = area.y + area.height - ((hovered.y1 - yMin) / (yMax - yMin)) * area.height;
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 1.8;
    ctx.strokeRect(px0, py0, px1 - px0, py1 - py0);
  } else {
    const pr = prismHits.find((p) => p.ix === hovered.ix && p.iy === hovered.iy);
    if (pr) {
      drawQuad(ctx, pr.topQuad, "rgba(255, 255, 255, 0.16)", "#ffffff", 1.8);
    }
  }

  const valFmt =
    cell.precision !== null
      ? formatNumberValue(hovered.val, cell.precision)
      : formatTickNumber(hovered.val);
  const unitSuffix =
    cell.unit || (cell.stat === "percent" ? "%" : "");
  const tipText = `[${formatTickNumber(hovered.x0)}, ${formatTickNumber(hovered.x1)}) × [${formatTickNumber(hovered.y0)}, ${formatTickNumber(hovered.y1)}): ${valFmt}${unitSuffix}`;

  ctx.font = `600 11.5px ${font}`;
  const tw = ctx.measureText(tipText).width;
  const boxW = tw + 20;
  const boxH = 26;
  let bx = hovered.anchorX + 12;
  let by = hovered.anchorY - boxH - 10;
  if (bx + boxW > rect.x + rect.width - 8) bx = hovered.anchorX - boxW - 12;
  if (bx < rect.x + 8) bx = rect.x + 8;
  if (by < rect.y + 8) by = hovered.anchorY + 12;

  ctx.beginPath();
  addRoundedRectSubpath(ctx, bx, by, boxW, boxH, 7);
  ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = rgbaString(hovered.color, 0.85);
  ctx.stroke();

  ctx.fillStyle = "#f8fafc";
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.fillText(tipText, bx + 10, by + boxH * 0.5);
  ctx.restore();
}
