import { formatTickNumber, type PlotArea } from "./axis2d";
import { addRoundedRectSubpath } from "./base";
import type { Field2DViewMode } from "../protocol";
import { MONOSPACE_STACK, rgbaString, type ResolvedCellStyle } from "../themes";

export const FIELD_COLORMAPS: Record<string, ReadonlyArray<[number, number, number]>> = {
  viridis: [[68, 1, 84], [59, 82, 139], [33, 145, 140], [94, 201, 98], [253, 231, 37]],
  plasma: [[13, 8, 135], [126, 3, 168], [204, 71, 120], [248, 149, 64], [240, 249, 33]],
  inferno: [[0, 0, 4], [87, 16, 110], [188, 55, 84], [249, 142, 9], [252, 255, 164]],
  magma: [[0, 0, 4], [81, 18, 124], [183, 55, 121], [252, 137, 97], [252, 253, 191]],
  turbo: [[48, 18, 59], [40, 188, 235], [164, 252, 60], [251, 126, 33], [122, 4, 3]],
  cividis: [[0, 32, 76], [66, 78, 108], [124, 123, 120], [187, 173, 107], [253, 234, 69]],
  coolwarm: [[59, 76, 192], [141, 176, 254], [221, 221, 221], [244, 154, 123], [180, 4, 38]],
  blues: [[8, 29, 88], [34, 94, 168], [29, 145, 192], [127, 205, 187], [237, 248, 251]],
  ylgnbu: [[255, 255, 217], [199, 233, 180], [65, 182, 196], [34, 94, 168], [8, 29, 88]],
  hot: [[12, 4, 5], [145, 14, 14], [235, 92, 12], [250, 204, 21], [255, 255, 240]],
  gray: [[0, 0, 0], [128, 128, 128], [255, 255, 255]],
  grey: [[0, 0, 0], [128, 128, 128], [255, 255, 255]],
};

export function sampleFieldColormapRgb(
  t: number,
  cmapName = "viridis",
): [number, number, number] {
  const stops = FIELD_COLORMAPS[cmapName.toLowerCase()] ?? FIELD_COLORMAPS.viridis!;
  const u = Math.max(0, Math.min(1, t)) * (stops.length - 1);
  const i0 = Math.min(stops.length - 2, Math.floor(u));
  const f = u - i0;
  const c0 = stops[i0]!;
  const c1 = stops[i0 + 1]!;
  return [
    Math.round(c0[0] + (c1[0] - c0[0]) * f),
    Math.round(c0[1] + (c1[1] - c0[1]) * f),
    Math.round(c0[2] + (c1[2] - c0[2]) * f),
  ];
}

function byteHex(n: number): string {
  return Math.max(0, Math.min(255, Math.round(n)))
    .toString(16)
    .padStart(2, "0");
}

export function sampleFieldColormap(t: number, cmapName = "viridis"): string {
  const [r, g, b] = sampleFieldColormapRgb(t, cmapName);
  return `#${byteHex(r)}${byteHex(g)}${byteHex(b)}`;
}

export function shadeRgbHex(rgb: [number, number, number], factor: number): string {
  return `#${byteHex(rgb[0] * factor)}${byteHex(rgb[1] * factor)}${byteHex(rgb[2] * factor)}`;
}

/**
 * Unified 2D <-> 3D orthographic projection for `Field2D`:
 * At `(elevDeg = 90, azimDeg = -90)`, maps `(u, v) in [-0.5, 0.5]^2` onto `area` with zero sub-pixel drift.
 */
export function projectFieldPoint3D(
  u: number,
  v: number,
  hNorm: number,
  area: PlotArea,
  elevDeg = 90,
  azimDeg = -90,
  zScale = 1.0,
): { x: number; y: number } {
  const phi = ((azimDeg + 90) * Math.PI) / 180;
  const clampedElev = Math.max(5, Math.min(90, elevDeg));
  const theta = (clampedElev * Math.PI) / 180;
  const cosP = Math.cos(phi);
  const sinP = Math.sin(phi);
  const cosT = Math.cos(theta);
  const sinT = Math.sin(theta);

  const zCap = 0.52 * Math.max(0.05, zScale);
  const zW = Math.max(0, hNorm) * zCap;

  const rx = u * cosP - v * sinP;
  const ry = (u * sinP + v * cosP) * sinT + zW * cosT;

  const rxHalf = Math.max(1e-6, 0.5 * (Math.abs(cosP) + Math.abs(sinP)));
  const ryBaseHalf = 0.5 * (Math.abs(sinP) + Math.abs(cosP)) * sinT;
  const zProjMax = zCap * cosT;
  const wProj = 2 * rxHalf;
  const hProj = Math.max(1e-6, 2 * ryBaseHalf + zProjMax);
  const cyProj = 0.5 * zProjMax;

  const tiltT = Math.max(0, Math.min(1, (90 - clampedElev) / 20));
  const wrappedAz = ((((azimDeg + 90 + 180) % 360) + 360) % 360) - 180;
  const azDev = Math.abs(wrappedAz) / 45;
  let isoT = Math.max(tiltT, Math.min(1, azDev));
  isoT = isoT * isoT * (3 - 2 * isoT);

  const sx2d = area.width / wProj;
  const sy2d = area.height / hProj;
  const sIso = 0.88 * Math.min(sx2d, sy2d);
  const sx = sx2d + (sIso - sx2d) * isoT;
  const sy = sy2d + (sIso - sy2d) * isoT;

  return {
    x: area.x + area.width * 0.5 + rx * sx,
    y: area.y + area.height * 0.5 - (ry - cyProj) * sy,
  };
}

// --- Per-Cell Interactive 2D <-> 3D Camera State Machine ---

export interface Field2DCameraState {
  mode: Field2DViewMode;
  elev: number;
  azim: number;
  targetElev: number;
  targetAzim: number;
  savedElev3D: number;
  savedAzim3D: number;
  lastStepMs: number;
  animating: boolean;
  allow3d: boolean;
  spherical: boolean;
  toggleRect: { x: number; y: number; width: number; height: number } | null;
}

const cameraRegistry = new Map<string, Field2DCameraState>();

function shortestAngleTarget(current: number, target: number): number {
  const diff = ((((target - current + 180) % 360) + 360) % 360) - 180;
  return current + diff;
}

export function resetAllField2DCameras(): void {
  cameraRegistry.clear();
}

export function getField2DCameraState(
  cellId: string,
  initialView: Field2DViewMode = "2d",
  defaultElev3D = 38,
  defaultAzim3D = -52,
  allow3d = true,
  spherical = false,
): Field2DCameraState {
  let st = cameraRegistry.get(cellId);
  if (!st) {
    const startIn3D = spherical || (allow3d && initialView === "3d");
    const e0 = startIn3D ? defaultElev3D : 90;
    const a0 = startIn3D ? defaultAzim3D : -90;
    st = {
      mode: startIn3D ? "3d" : "2d",
      elev: e0,
      azim: a0,
      targetElev: e0,
      targetAzim: a0,
      savedElev3D: defaultElev3D,
      savedAzim3D: defaultAzim3D,
      lastStepMs: typeof performance !== "undefined" ? performance.now() : 0,
      animating: false,
      allow3d: spherical || allow3d,
      spherical,
      toggleRect: null,
    };
    cameraRegistry.set(cellId, st);
  }
  if (spherical) st.spherical = true;
  st.allow3d = st.spherical || allow3d;
  if (!st.allow3d && st.mode !== "2d") {
    st.mode = "2d";
    st.elev = 90;
    st.azim = -90;
    st.targetElev = 90;
    st.targetAzim = -90;
    st.animating = false;
  }
  return st;
}

export function stepField2DCamera(st: Field2DCameraState): void {
  const now = typeof performance !== "undefined" ? performance.now() : 0;
  const dt = Math.min(0.06, Math.max(0.001, (now - st.lastStepMs) / 1000));
  st.lastStepMs = now;
  if (!st.animating) return;

  const k = 1 - Math.exp(-dt * 14);
  st.elev += (st.targetElev - st.elev) * k;
  st.azim += (st.targetAzim - st.azim) * k;

  if (
    Math.abs(st.targetElev - st.elev) < 0.08 &&
    Math.abs(st.targetAzim - st.azim) < 0.08
  ) {
    st.elev = st.targetElev;
    st.azim = st.targetAzim;
    st.animating = false;
  }
}

export function toggleField2DCamera(
  cellId: string,
  defaultElev3D = 38,
  defaultAzim3D = -52,
): boolean {
  const st = getField2DCameraState(cellId, "2d", defaultElev3D, defaultAzim3D, true);
  if (!st.allow3d) return false;
  st.lastStepMs = typeof performance !== "undefined" ? performance.now() : 0;
  if (st.mode === "2d") {
    st.mode = "3d";
    st.targetElev = st.savedElev3D;
    st.targetAzim = shortestAngleTarget(st.azim, st.savedAzim3D);
    st.animating = true;
  } else {
    st.mode = "2d";
    st.targetElev = 90;
    st.targetAzim = shortestAngleTarget(st.azim, -90);
    st.animating = true;
  }
  return true;
}

export function orbitField2DCamera(
  cellId: string,
  dxPx: number,
  dyPx: number,
  defaultElev3D = 38,
  defaultAzim3D = -52,
): boolean {
  const st = getField2DCameraState(cellId, "2d", defaultElev3D, defaultAzim3D, true);
  if (!st.allow3d) return false;
  if (st.mode === "2d" && st.elev > 88.5) {
    // Smoothly detach out of 2D top-down as user drags
    st.mode = "3d";
  }
  const nextAzim = st.azim - dxPx * 0.58;
  const minElev = st.spherical ? -89.5 : 10;
  const nextElev = Math.max(minElev, Math.min(89.5, st.elev + dyPx * 0.46));
  st.azim = nextAzim;
  st.elev = nextElev;
  st.targetAzim = nextAzim;
  st.targetElev = nextElev;
  if (nextElev < 84) {
    st.savedElev3D = nextElev;
    st.savedAzim3D = ((((nextAzim + 180) % 360) + 360) % 360) - 180;
  }
  st.animating = false;
  st.lastStepMs = typeof performance !== "undefined" ? performance.now() : 0;
  return true;
}

export function hitTestField2DToggle(
  worldX: number,
  worldY: number,
): string | null {
  for (const [cellId, st] of cameraRegistry.entries()) {
    if (!st.allow3d || !st.toggleRect) continue;
    const r = st.toggleRect;
    if (
      worldX >= r.x &&
      worldX <= r.x + r.width &&
      worldY >= r.y &&
      worldY <= r.y + r.height
    ) {
      return cellId;
    }
  }
  return null;
}

export function isField2DCellIn3D(cellId: string): boolean {
  const st = cameraRegistry.get(cellId);
  return Boolean(st && st.allow3d && st.mode === "3d");
}

export function isAnyField2DCameraAnimating(): boolean {
  for (const st of cameraRegistry.values()) {
    if (st.animating) return true;
  }
  return false;
}

export function isCameraEffectively3D(st: Field2DCameraState): boolean {
  const wrappedAz = ((((st.azim + 90 + 180) % 360) + 360) % 360) - 180;
  return st.elev < 89.2 || Math.abs(wrappedAz) > 0.6;
}

// --- Shared Card UI Elements (`2D/3D` Toggle Pill & Vertical Colorbar) ---

export function renderField2DToggleBadge(
  ctx: CanvasRenderingContext2D,
  st: Field2DCameraState,
  leftX: number,
  topY: number,
  s: number,
  cs: ResolvedCellStyle,
  pointerWorld: { x: number; y: number } | null,
): number {
  if (!st.allow3d) {
    st.toggleRect = null;
    return 0;
  }
  const bw = 38 * s;
  const bh = 20 * s;
  const bx = leftX;
  const by = topY;
  st.toggleRect = { x: bx, y: by, width: bw, height: bh };

  const hovered = Boolean(
    pointerWorld &&
      pointerWorld.x >= bx &&
      pointerWorld.x <= bx + bw &&
      pointerWorld.y >= by &&
      pointerWorld.y <= by + bh,
  );
  const active3D = st.mode === "3d";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;

  ctx.save();
  ctx.beginPath();
  addRoundedRectSubpath(ctx, bx, by, bw, bh, 6 * s);
  if (active3D) {
    ctx.fillStyle = rgbaString(cs.accent, hovered ? 0.34 : 0.24);
    ctx.fill();
    ctx.lineWidth = 1.2;
    ctx.strokeStyle = rgbaString(cs.accent, 0.92);
    ctx.stroke();
  } else {
    ctx.fillStyle = rgbaString(cs.surface, hovered ? 0.22 : 0.12);
    ctx.fill();
    ctx.lineWidth = 1;
    ctx.strokeStyle = hovered
      ? rgbaString(cs.accent, 0.85)
      : rgbaString(cs.muted, 0.38);
    ctx.stroke();
  }

  ctx.font = `700 ${Math.max(9, Math.round(10.5 * s))}px ${font}`;
  ctx.fillStyle = active3D
    ? cs.accent
    : hovered
      ? cs.text
      : rgbaString(cs.text, 0.86);
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(active3D ? "2D" : "3D", bx + bw * 0.5, by + bh * 0.5 + 0.5);
  ctx.restore();

  return bw + 8 * s;
}

export function renderField2DColorbar(
  ctx: CanvasRenderingContext2D,
  area: PlotArea,
  vmin: number,
  vmax: number,
  zTicks: number[],
  cmapName: string,
  colorbarLabel: string,
  cs: ResolvedCellStyle,
  s: number,
): void {
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const inkAlpha = isRev ? cs.muted_opacity : 0.85;

  const cbX = area.x + area.width + 12 * s;
  const cbW = 10 * s;
  const cbY = area.y + 4 * s;
  const cbH = Math.max(28 * s, area.height - 8 * s);

  ctx.save();
  const grad = ctx.createLinearGradient(0, cbY + cbH, 0, cbY);
  const stops = FIELD_COLORMAPS[cmapName.toLowerCase()] ?? FIELD_COLORMAPS.viridis!;
  stops.forEach((rgb, idx) => {
    grad.addColorStop(
      idx / Math.max(1, stops.length - 1),
      `rgb(${rgb[0]}, ${rgb[1]}, ${rgb[2]})`,
    );
  });

  ctx.beginPath();
  addRoundedRectSubpath(ctx, cbX, cbY, cbW, cbH, 3 * s);
  ctx.fillStyle = grad;
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = rgbaString(inkBase, 0.36);
  ctx.stroke();

  const tickFontPx = Math.max(9, Math.round(10.5 * s));
  ctx.font = `500 ${tickFontPx}px ${font}`;
  ctx.fillStyle = rgbaString(inkBase, inkAlpha);
  ctx.textAlign = "left";
  ctx.textBaseline = "middle";

  const span = Math.max(1e-12, vmax - vmin);
  for (const zt of zTicks) {
    const zn = Math.max(0, Math.min(1, (zt - vmin) / span));
    const zy = cbY + cbH - zn * cbH;
    ctx.fillText(formatTickNumber(zt), cbX + cbW + 5 * s, zy);
  }

  if (colorbarLabel.trim()) {
    ctx.font = `600 ${Math.max(10, Math.round(11 * s))}px ${font}`;
    ctx.textAlign = "right";
    ctx.textBaseline = "bottom";
    ctx.fillText(colorbarLabel, cbX + cbW, cbY - 3 * s);
  }
  ctx.restore();
}

// --- Spherical Orthographic Globe Projection Helpers (`geometry === "spherical"`) ---

export interface SphereViewport {
  cx: number;
  cy: number;
  radius: number;
}

export function computeSphereViewport(area: PlotArea): SphereViewport {
  return {
    cx: area.x + area.width * 0.5,
    cy: area.y + area.height * 0.5,
    radius: Math.max(16, 0.46 * Math.min(area.width, area.height)),
  };
}

export function projectSpherePoint(
  uNorm: number,
  vNorm: number,
  vp: SphereViewport,
  elevDeg: number,
  azimDeg: number,
): { x: number; y: number; z: number } {
  const lon = (2 * uNorm - 1) * Math.PI;
  const lat = (vNorm - 0.5) * Math.PI;
  const phi0 = (elevDeg * Math.PI) / 180;
  const lam0 = (azimDeg * Math.PI) / 180;
  const dlam = lon - lam0;

  const cosLat = Math.cos(lat);
  const sinLat = Math.sin(lat);
  const cosP0 = Math.cos(phi0);
  const sinP0 = Math.sin(phi0);
  const cosDl = Math.cos(dlam);
  const sinDl = Math.sin(dlam);

  const xCam = cosLat * sinDl;
  const yCam = cosP0 * sinLat - sinP0 * cosLat * cosDl;
  const zCam = sinP0 * sinLat + cosP0 * cosLat * cosDl;
  return {
    x: vp.cx + vp.radius * xCam,
    y: vp.cy - vp.radius * yCam,
    z: zCam,
  };
}

export function unprojectSpherePoint(
  px: number,
  py: number,
  vp: SphereViewport,
  elevDeg: number,
  azimDeg: number,
): { u: number; v: number; shade: number } | null {
  const invR = 1 / Math.max(1e-9, vp.radius);
  const nx = (px - vp.cx) * invR;
  const ny = -(py - vp.cy) * invR;
  const r2 = nx * nx + ny * ny;
  if (r2 > 1) return null;
  const nz = Math.sqrt(Math.max(0, 1 - r2));

  const phi0 = (elevDeg * Math.PI) / 180;
  const lam0 = (azimDeg * Math.PI) / 180;
  const cosP0 = Math.cos(phi0);
  const sinP0 = Math.sin(phi0);

  const sinLat = Math.max(-1, Math.min(1, ny * cosP0 + nz * sinP0));
  const lat = Math.asin(sinLat);
  let lon = lam0 + Math.atan2(nx, nz * cosP0 - ny * sinP0);
  lon = ((((lon + Math.PI) % (2 * Math.PI)) + 2 * Math.PI) % (2 * Math.PI)) - Math.PI;

  const u = Math.max(0, Math.min(1, (lon / Math.PI + 1) * 0.5));
  const v = Math.max(0, Math.min(1, lat / Math.PI + 0.5));
  const dotL = Math.max(0, -0.38 * nx + 0.42 * ny + 0.824 * nz);
  return { u, v, shade: 0.34 + 0.66 * dotL };
}

export function beginSphereClipAndBackdrop(
  ctx: CanvasRenderingContext2D,
  vp: SphereViewport,
  cs: ResolvedCellStyle,
): void {
  ctx.save();
  ctx.beginPath();
  ctx.arc(vp.cx, vp.cy, vp.radius, 0, Math.PI * 2);
  ctx.fillStyle =
    cs.variant === "reverse"
      ? rgbaString(cs.reverse_ink, 0.16)
      : rgbaString("#0b1326", 0.92);
  ctx.fill();
  ctx.clip();
}

export function finishSphereGraticuleAndRim(
  ctx: CanvasRenderingContext2D,
  vp: SphereViewport,
  elevDeg: number,
  azimDeg: number,
  showGrid: boolean,
  cs: ResolvedCellStyle,
): void {
  if (showGrid) {
    ctx.strokeStyle =
      cs.variant === "reverse"
        ? rgbaString(cs.reverse_ink, 0.24)
        : rgbaString("#f8fafc", 0.22);
    ctx.lineWidth = 0.9;
    for (const latDeg of [-60, -30, 0, 30, 60]) {
      const vn = (latDeg + 90) / 180;
      ctx.beginPath();
      let penDown = false;
      for (let k = 0; k <= 72; k++) {
        const pt = projectSpherePoint(k / 72, vn, vp, elevDeg, azimDeg);
        if (pt.z >= 0) {
          if (!penDown) {
            ctx.moveTo(pt.x, pt.y);
            penDown = true;
          } else {
            ctx.lineTo(pt.x, pt.y);
          }
        } else {
          penDown = false;
        }
      }
      ctx.stroke();
    }
    for (let lonDeg = -150; lonDeg <= 180; lonDeg += 30) {
      const un = (lonDeg + 180) / 360;
      ctx.beginPath();
      let penDown = false;
      for (let k = 0; k <= 48; k++) {
        const pt = projectSpherePoint(un, k / 48, vp, elevDeg, azimDeg);
        if (pt.z >= 0) {
          if (!penDown) {
            ctx.moveTo(pt.x, pt.y);
            penDown = true;
          } else {
            ctx.lineTo(pt.x, pt.y);
          }
        } else {
          penDown = false;
        }
      }
      ctx.stroke();
    }
  }
  ctx.restore();

  ctx.save();
  ctx.beginPath();
  ctx.arc(vp.cx, vp.cy, vp.radius, 0, Math.PI * 2);
  ctx.strokeStyle = rgbaString(cs.accent, 0.55);
  ctx.lineWidth = 1.5;
  ctx.stroke();
  ctx.restore();
}
