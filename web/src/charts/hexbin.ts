import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type HexBinItem,
  type HexbinCellSpec,
  type IconSpec,
} from "../protocol";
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

// --- Smooth 60 FPS Hover Magnification for Icon-Bearing Hexagons ---

interface HexZoomCellState {
  scales: Map<string, number>;
  lastMs: number;
  animating: boolean;
}

const hexIconZoomMap = new Map<string, HexZoomCellState>();

export function resetHexIconZoomState(): void {
  hexIconZoomMap.clear();
}

export function stepHexIconZoom(
  cellId: string,
  hoveredIconKey: string | null,
  targetZoom: number,
  explicitDtSec?: number,
): Map<string, number> {
  const now = typeof performance !== "undefined" ? performance.now() : 0;
  let st = hexIconZoomMap.get(cellId);
  if (!st) {
    st = { scales: new Map(), lastMs: now, animating: false };
    hexIconZoomMap.set(cellId, st);
  }
  const dt =
    explicitDtSec !== undefined
      ? explicitDtSec
      : Math.min(0.06, Math.max(0.001, (now - st.lastMs) / 1000));
  st.lastMs = now;

  if (hoveredIconKey && !st.scales.has(hoveredIconKey)) {
    st.scales.set(hoveredIconKey, 1.0);
  }

  const k = 1 - Math.exp(-dt * 18);
  let anyMoving = false;
  for (const [key, cur] of st.scales.entries()) {
    const goal = key === hoveredIconKey ? targetZoom : 1.0;
    const next = cur + (goal - cur) * k;
    if (Math.abs(goal - next) < 0.004) {
      if (goal === 1.0) {
        st.scales.delete(key);
      } else {
        st.scales.set(key, goal);
      }
    } else {
      st.scales.set(key, next);
      anyMoving = true;
    }
  }
  st.animating = anyMoving;
  return st.scales;
}

export function isAnyHexIconZoomAnimating(): boolean {
  for (const st of hexIconZoomMap.values()) {
    if (st.animating) return true;
  }
  return false;
}

// --- Geometry & Polygon Hit-Testing Helpers ---

function pointInPolygon(
  px: number,
  py: number,
  pts: ReadonlyArray<{ x: number; y: number }>,
): boolean {
  let inside = false;
  for (let i = 0, j = pts.length - 1; i < pts.length; j = i++) {
    const xi = pts[i]!.x;
    const yi = pts[i]!.y;
    const xj = pts[j]!.x;
    const yj = pts[j]!.y;
    const intersect =
      yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-12) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

function drawPolygon(
  ctx: CanvasRenderingContext2D,
  pts: ReadonlyArray<{ x: number; y: number }>,
  fill: string,
  stroke?: string,
  lineWidth = 0.65,
): void {
  if (pts.length < 3) return;
  ctx.beginPath();
  ctx.moveTo(pts[0]!.x, pts[0]!.y);
  for (let i = 1; i < pts.length; i++) {
    ctx.lineTo(pts[i]!.x, pts[i]!.y);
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

function resolveHexVRange(cell: HexbinCellSpec): [number, number] {
  let minV = Infinity;
  let maxV = -Infinity;
  for (const b of cell.hex_bins) {
    if (Number.isFinite(b.val)) {
      if (b.val < minV) minV = b.val;
      if (b.val > maxV) maxV = b.val;
    }
  }
  const v0 =
    cell.vmin !== null
      ? cell.vmin
      : cell.has_c && Number.isFinite(minV)
        ? minV
        : 0;
  let v1 = cell.vmax !== null ? cell.vmax : Number.isFinite(maxV) ? maxV : 1;
  if (v1 <= v0) v1 = v0 + 1;
  return [v0, v1];
}

interface HexScreenHit {
  bin: HexBinItem;
  topPoly: Array<{ x: number; y: number }>;
  walls: Array<Array<{ x: number; y: number }>>;
  anchorX: number;
  anchorY: number;
  color: string;
}

export function renderHexbinChart(
  ctx: CanvasRenderingContext2D,
  cell: HexbinCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  dpr = 1,
  _cacheEntry?: CellLayerCacheEntry,
  iconsMap: Record<string, IconSpec> = {},
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const cardUi = computeCardUiScale(rect.width, rect.height);
  const s = cs.font_scale * cardUi;
  const isRev = cs.variant === "reverse";
  const isMono = cs.variant === "text";
  const font = isMono ? MONOSPACE_STACK : cs.font;
  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const inkAlpha = isRev ? cs.muted_opacity : 0.85;
  const mergedIcons: Record<string, IconSpec> = {
    ...iconsMap,
    ...(cell.icons ?? {}),
  };

  const cam = getField2DCameraState(
    cell.id,
    cell.view,
    cell.elev,
    cell.azim,
    cell.allow_3d,
  );
  stepField2DCamera(cam);
  const in3D = isCameraEffectively3D(cam);

  // Header + toolbar-safe [3D]/[2D] pill right after card title
  const padX = 20 * s;
  const padY = 12 * s;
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

  const badgeLeftX = rect.x + padX + (titleWidth > 0 ? titleWidth + 10 * s : 0);
  const badgeAdv = renderField2DToggleBadge(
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
        ? badgeLeftX + badgeAdv + 6 * s
        : rect.x + rect.width - padX - 4;
    const dotY = rect.y + padY + 8.5 * s;
    ctx.beginPath();
    ctx.arc(dotX, dotY, 4.2, 0, Math.PI * 2);
    ctx.fillStyle = playing ? "#22c55e" : "#eab308";
    ctx.fill();
  }

  const hasHeader = title.length > 0 || cell.allow_3d || cell.dynamic;
  const [xMin, xMax] = cell.x_domain;
  const [yMin, yMax] = cell.y_domain;
  const [vmin, vmax] = resolveHexVRange(cell);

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
  const leftPad = left2D + (22 * s - left2D) * tiltBlend;
  const bot2D = (cell.xlabel ? 40 : 25) * s;
  const botPad = bot2D + (22 * s - bot2D) * tiltBlend;
  const topPad = (hasHeader ? 38 : 16) * s;
  const cbarReserve = cell.colorbar ? 22 * s + maxZTickW + 18 * s : 16 * s;

  const area: PlotArea = {
    x: rect.x + leftPad,
    y: rect.y + topPad,
    width: Math.max(40, rect.width - leftPad - cbarReserve),
    height: Math.max(40, rect.height - topPad - botPad),
  };

  // Pre-compute base screen geometry so we can resolve hover BEFORE stepping icon zoom!
  const screenHits: HexScreenHit[] = [];
  const extrude = in3D ? Math.max(0, Math.min(1, (90 - cam.elev) / 14)) : 0;
  const phi = ((cam.azim + 90) * Math.PI) / 180;
  const sinP = Math.sin(phi);
  const cosP = Math.cos(phi);

  const to2DX = (xv: number) => area.x + ((xv - xMin) / (xMax - xMin)) * area.width;
  const to2DY = (yv: number) =>
    area.y + area.height - ((yv - yMin) / (yMax - yMin)) * area.height;
  const proj3D = (u: number, v: number, hn: number) =>
    projectFieldPoint3D(u, v, hn * extrude, area, cam.elev, cam.azim, cell.zscale);

  const orderedBins = in3D
    ? [...cell.hex_bins].sort((a, b) => {
        const ua = (a.cx - xMin) / (xMax - xMin) - 0.5;
        const va = (a.cy - yMin) / (yMax - yMin) - 0.5;
        const ub = (b.cx - xMin) / (xMax - xMin) - 0.5;
        const vb = (b.cy - yMin) / (yMax - yMin) - 0.5;
        return ub * sinP + vb * cosP - (ua * sinP + va * cosP);
      })
    : cell.hex_bins;

  for (const b of orderedBins) {
    const normT = (b.val - vmin) / (vmax - vmin);
    const colHex = sampleFieldColormap(normT, cell.cmap);
    if (!in3D) {
      const topPoly = b.verts.map(([vx, vy]) => ({ x: to2DX(vx), y: to2DY(vy) }));
      screenHits.push({
        bin: b,
        topPoly,
        walls: [],
        anchorX: to2DX(b.cx),
        anchorY: to2DY(b.cy),
        color: colHex,
      });
    } else {
      const hn = Math.max(0, Math.min(1, normT));
      const uvVerts = b.verts.map(([vx, vy]) => [
        (vx - xMin) / (xMax - xMin) - 0.5,
        (vy - yMin) / (yMax - yMin) - 0.5,
      ] as [number, number]);
      const walls: Array<Array<{ x: number; y: number }>> = [];
      if (hn * extrude > 1e-3) {
        const m = uvVerts.length;
        for (let k = 0; k < m; k++) {
          const [ua, va] = uvVerts[k]!;
          const [ub, vb] = uvVerts[(k + 1) % m]!;
          const nu = vb - va;
          const nv = -(ub - ua);
          if (nu * sinP + nv * cosP < 0) {
            walls.push([
              proj3D(ua, va, 0),
              proj3D(ub, vb, 0),
              proj3D(ub, vb, hn),
              proj3D(ua, va, hn),
            ]);
          }
        }
      }
      const topPoly = uvVerts.map(([u, v]) => proj3D(u, v, hn));
      const uc = (b.cx - xMin) / (xMax - xMin) - 0.5;
      const vc = (b.cy - yMin) / (yMax - yMin) - 0.5;
      const tc = proj3D(uc, vc, hn);
      screenHits.push({
        bin: b,
        topPoly,
        walls,
        anchorX: tc.x,
        anchorY: tc.y,
        color: colHex,
      });
    }
  }

  // Resolve sticky hovered hex
  const hoveredHit =
    pointerWorld && rawHover > 0.01
      ? resolveStickyHoverTarget<string, HexScreenHit>(
          cell.id,
          pointerWorld,
          (wx, wy) => {
            for (let i = screenHits.length - 1; i >= 0; i--) {
              const h = screenHits[i]!;
              if (
                pointInPolygon(wx, wy, h.topPoly) ||
                h.walls.some((w) => pointInPolygon(wx, wy, w))
              ) {
                return { id: h.bin.key, target: h };
              }
            }
            return null;
          },
          (idKey) => screenHits.find((h) => h.bin.key === idKey) ?? null,
        )
      : null;

  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
  }

  const hoveredIconKey =
    hoveredHit && hoveredHit.bin.icon_id ? hoveredHit.bin.key : null;
  const zoomScales = stepHexIconZoom(cell.id, hoveredIconKey, cell.hover_zoom);
  const hexRxPx = (cell.hex_rx / (xMax - xMin)) * area.width;
  const hexRyPx = (cell.hex_ry / (yMax - yMin)) * area.height;
  const autoFitIconSz = Math.max(3.5 * s, Math.min(hexRxPx, hexRyPx) * 0.866 * 0.56);
  const icBaseSz = cell.icon_size !== null ? cell.icon_size * s : autoFitIconSz;

  if (!in3D) {
    // --- 2D Flush-Border Honeycomb ---
    ctx.save();
    ctx.fillStyle = isRev
      ? rgbaString(cs.reverse_ink, 0.08)
      : "rgba(9, 13, 22, 0.36)";
    ctx.fillRect(area.x, area.y, area.width, area.height);

    // Base pass: draw all hexagons at rest (clip flush to area)
    ctx.save();
    ctx.beginPath();
    ctx.rect(area.x, area.y, area.width, area.height);
    ctx.clip();

    const magnifiedList: Array<{ hit: HexScreenHit; zoom: number }> = [];

    for (const h of screenHits) {
      const z = h.bin.icon_id ? (zoomScales.get(h.bin.key) ?? 1.0) : 1.0;
      if (z > 1.006) {
        magnifiedList.push({ hit: h, zoom: z });
      }
      drawPolygon(
        ctx,
        h.topPoly,
        rgbaString(h.color, cell.alpha),
        "rgba(9, 13, 22, 0.38)",
        0.7,
      );
      if (h.bin.icon_id && z <= 1.006) {
        const ic = mergedIcons[h.bin.icon_id];
        if (ic) {
          drawIconCanvas(ctx, ic, h.anchorX, h.anchorY, icBaseSz, h.color, 1, false, dpr);
        }
      }
    }
    ctx.restore();

    // Frame spine & ticks
    ctx.strokeStyle = rgbaString(inkBase, 0.4);
    ctx.lineWidth = 1.2;
    ctx.strokeRect(area.x, area.y, area.width, area.height);

    ctx.font = `500 ${tickFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, inkAlpha);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (const xt of xTicks) {
      ctx.fillText(formatTickNumber(xt), to2DX(xt), area.y + area.height + 6 * s);
    }
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (const yt of yTicks) {
      ctx.fillText(formatTickNumber(yt), area.x - 7 * s, to2DY(yt));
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
      ctx.translate(
        Math.max(rect.x + 10 * s, area.x - maxYTickW - 18 * s),
        area.y + area.height * 0.5,
      );
      ctx.rotate(-Math.PI / 2);
      ctx.textAlign = "center";
      ctx.textBaseline = "bottom";
      ctx.fillText(cell.ylabel, 0, 0);
      ctx.restore();
    }

    // Elevated Foreground Pass: Magnified Icon-Hexagons (unclipped pop-out with soft shadow!)
    magnifiedList.sort((a, b) => a.zoom - b.zoom);
    for (const { hit, zoom } of magnifiedList) {
      const rxPx = (cell.hex_rx / (xMax - xMin)) * area.width * zoom;
      const ryPx = (cell.hex_ry / (yMax - yMin)) * area.height * zoom;
      const fullHex = Array.from({ length: 6 }, (_, k) => {
        const ang = ((90 + 60 * k) * Math.PI) / 180;
        return {
          x: hit.anchorX + rxPx * Math.cos(ang),
          y: hit.anchorY - ryPx * Math.sin(ang),
        };
      });
      ctx.save();
      ctx.shadowColor = "rgba(0, 0, 0, 0.58)";
      ctx.shadowBlur = 14 * (zoom - 1);
      ctx.shadowOffsetY = 3 * (zoom - 1);
      drawPolygon(ctx, fullHex, hit.color, "#ffffff", 2.0);
      ctx.restore();

      if (hit.bin.icon_id) {
        const ic = mergedIcons[hit.bin.icon_id];
        if (ic) {
          drawIconCanvas(
            ctx,
            ic,
            hit.anchorX,
            hit.anchorY,
            icBaseSz * zoom,
            hit.color,
            1,
            false,
            dpr,
          );
        }
      }
    }
    ctx.restore();
  } else {
    // --- 3D Extruded Hexagonal Basalt Columns ---
    ctx.save();
    const floorQuad = [
      proj3D(-0.5, -0.5, 0),
      proj3D(0.5, -0.5, 0),
      proj3D(0.5, 0.5, 0),
      proj3D(-0.5, 0.5, 0),
    ];
    drawPolygon(
      ctx,
      floorQuad,
      isRev ? rgbaString(cs.reverse_ink, 0.09) : "rgba(9, 13, 22, 0.44)",
      rgbaString(inkBase, 0.36),
      1.1,
    );

    const zxU = cosP >= 0 ? -0.5 : 0.5;
    const zyV = sinP >= 0 ? 0.5 : -0.5;
    if (extrude > 0.15) {
      const zBot = proj3D(zxU, zyV, 0);
      const zTop = proj3D(zxU, zyV, 1);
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
        const zp = proj3D(zxU, zyV, zn);
        ctx.fillText(formatTickNumber(zt), zp.x - 6 * s, zp.y);
      }
      if (cell.zlabel) {
        const zLblPt = proj3D(zxU, zyV, 1.09);
        ctx.font = `600 ${Math.max(10, Math.round(11 * s))}px ${font}`;
        ctx.textAlign = "center";
        ctx.textBaseline = "bottom";
        ctx.fillText(cell.zlabel, zLblPt.x, zLblPt.y);
      }
    }

    const rimStroke = "rgba(9, 13, 22, 0.52)";
    for (const h of screenHits) {
      const b = h.bin;
      const zoom = b.icon_id ? (zoomScales.get(b.key) ?? 1.0) : 1.0;
      const normT = (b.val - vmin) / (vmax - vmin);
      const hn = Math.min(1.12, Math.max(0, normT) + (zoom - 1) * 0.12);
      const rgbTop = sampleFieldColormapRgb(normT, cell.cmap);

      const uc = (b.cx - xMin) / (xMax - xMin) - 0.5;
      const vc = (b.cy - yMin) / (yMax - yMin) - 0.5;
      const uvVerts = b.verts.map(([vx, vy]) => {
        const uRaw = (vx - xMin) / (xMax - xMin) - 0.5;
        const vRaw = (vy - yMin) / (yMax - yMin) - 0.5;
        return [uc + (uRaw - uc) * zoom, vc + (vRaw - vc) * zoom] as [number, number];
      });

      if (hn * extrude > 1e-3) {
        const m = uvVerts.length;
        for (let k = 0; k < m; k++) {
          const [ua, va] = uvVerts[k]!;
          const [ub, vb] = uvVerts[(k + 1) % m]!;
          const nu = vb - va;
          const nv = -(ub - ua);
          if (nu * sinP + nv * cosP < 0) {
            const nLen = Math.max(1e-9, Math.hypot(nu, nv));
            const shade = 0.5 + 0.34 * Math.max(0, (-nu * cosP + nv * sinP) / nLen);
            drawPolygon(
              ctx,
              [proj3D(ua, va, 0), proj3D(ub, vb, 0), proj3D(ub, vb, hn), proj3D(ua, va, hn)],
              rgbaString(shadeRgbHex(rgbTop, shade), cell.alpha),
              zoom > 1.02 ? "#ffffff" : rimStroke,
              zoom > 1.02 ? 1.2 : 0.6,
            );
          }
        }
      }

      const topPoly = uvVerts.map(([u, v]) => proj3D(u, v, hn));
      drawPolygon(
        ctx,
        topPoly,
        rgbaString(shadeRgbHex(rgbTop, 1.0), cell.alpha),
        zoom > 1.02 ? "#ffffff" : rimStroke,
        zoom > 1.02 ? 1.8 : 0.6,
      );

      if (b.icon_id) {
        const ic = mergedIcons[b.icon_id];
        if (ic) {
          const tc = proj3D(uc, vc, hn);
          drawIconCanvas(
            ctx,
            ic,
            tc.x,
            tc.y,
            icBaseSz * 0.78 * zoom,
            h.color,
            1,
            false,
            dpr,
          );
        }
      }
    }

    ctx.font = `600 ${Math.max(10, Math.round(11 * s))}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, inkAlpha);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    if (cell.xlabel) {
      const xp = proj3D(0, cosP >= 0 ? -0.58 : 0.58, 0);
      ctx.fillText(cell.xlabel, xp.x, xp.y);
    }
    if (cell.ylabel) {
      const yp = proj3D(sinP >= 0 ? -0.58 : 0.58, 0, 0);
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

  // Hover Rim (only on non-icon hexes, since icon hexes magnify smoothly!) + Sticky Tooltip
  if (!hoveredHit || rawHover <= 0.01) return;
  const hAlpha = smoothstep(rawHover);

  ctx.save();
  ctx.globalAlpha = hAlpha;

  if (!hoveredHit.bin.icon_id) {
    drawPolygon(ctx, hoveredHit.topPoly, "rgba(255, 255, 255, 0.14)", "#ffffff", 1.8);
  }

  const hb = hoveredHit.bin;
  const vFmt =
    cell.precision !== null
      ? formatNumberValue(hb.val, cell.precision)
      : formatTickNumber(hb.val);
  const sfx = cell.unit || (cell.stat === "percent" && !cell.has_c ? "%" : "");
  const prefixLbl = hb.icon_label
    ? `${hb.icon_label} • `
    : "";
  const tipText = `${prefixLbl}⬡ (${formatTickNumber(hb.cx)}, ${formatTickNumber(hb.cy)}): ${vFmt}${sfx} (n=${hb.count})`;

  ctx.font = `600 11.5px ${font}`;
  const tw = ctx.measureText(tipText).width;
  const boxW = tw + 20;
  const boxH = 26;
  const curZoom = hb.icon_id ? (zoomScales.get(hb.key) ?? 1.0) : 1.0;
  const yOff = 12 + (curZoom - 1) * 14;
  let bx = hoveredHit.anchorX + 14;
  let by = hoveredHit.anchorY - boxH - yOff;
  if (bx + boxW > rect.x + rect.width - 8) bx = hoveredHit.anchorX - boxW - 14;
  if (bx < rect.x + 8) bx = rect.x + 8;
  if (by < rect.y + 8) by = hoveredHit.anchorY + yOff;

  ctx.beginPath();
  addRoundedRectSubpath(ctx, bx, by, boxW, boxH, 7);
  ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = rgbaString(hoveredHit.color, 0.85);
  ctx.stroke();

  ctx.fillStyle = "#f8fafc";
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.fillText(tipText, bx + 10, by + boxH * 0.5);
  ctx.restore();
}
