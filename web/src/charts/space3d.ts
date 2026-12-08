import type { GridRect } from "../layout";
import type { Space3DBaseFields } from "../protocol";
import { MONOSPACE_STACK, rgbaString, type ResolvedCellStyle } from "../themes";
import { computeAxisTicks, formatTickNumber, truncateCanvasText } from "./axis2d";
import { computeCardUiScale, renderCardSurfaceAndFrame } from "./base";
import {
  getField2DCameraState,
  renderField2DColorbar,
  stepField2DCamera,
} from "./field2d";

export interface Space3DViewport {
  axX: number;
  axY: number;
  axW: number;
  axH: number;
  cx: number;
  cy: number;
  scale: number;
  fscale: number;
  fontFam: string;
  isRev: boolean;
  inkHex: string;
  txtHex: string;
  mutedHex: string;
  elev: number;
  azim: number;
  persp: number;
  xMin: number;
  xMax: number;
  yMin: number;
  yMax: number;
  zMin: number;
  zMax: number;
  vmin: number;
  vmax: number;
  bx: number;
  by: number;
  bz: number;
  normX: (xv: number) => number;
  normY: (yv: number) => number;
  normZ: (zv: number) => number;
  projNorm: (nx: number, ny: number, nz: number) => { x: number; y: number; z: number; w: number };
  projData: (xv: number, yv: number, zv: number) => { x: number; y: number; z: number; w: number };
}

export function projectSpace3DPoint(
  nx: number,
  ny: number,
  nz: number,
  cx: number,
  cy: number,
  scale: number,
  elevDeg = 26,
  azimDeg = -58,
  persp = 0.18,
): { x: number; y: number; z: number; w: number } {
  const phi = ((azimDeg + 90) * Math.PI) / 180;
  const clampedElev = Math.max(-89.5, Math.min(89.5, elevDeg));
  const theta = (clampedElev * Math.PI) / 180;
  const cosP = Math.cos(phi);
  const sinP = Math.sin(phi);
  const cosT = Math.cos(theta);
  const sinT = Math.sin(theta);

  const rx = nx * cosP - ny * sinP;
  const ry = nx * sinP + ny * cosP;
  const camX = rx;
  const camY = nz * cosT + ry * sinT;
  const camZ = ry * cosT - nz * sinT;

  const w = persp > 0 ? 1 / Math.max(0.35, 1 + persp * camZ) : 1;
  return {
    x: cx + scale * camX * w,
    y: cy - scale * camY * w,
    z: camZ,
    w,
  };
}

export function shadeHexColor(hexColor: string, factor: number): string {
  const s = hexColor.trim().replace(/^#/, "");
  const full = s.length === 3 ? `${s[0]}${s[0]}${s[1]}${s[1]}${s[2]}${s[2]}` : s;
  if (full.length < 6) return "#38bdf8";
  const r = Math.max(0, Math.min(255, Math.round(parseInt(full.slice(0, 2), 16) * factor)));
  const g = Math.max(0, Math.min(255, Math.round(parseInt(full.slice(2, 4), 16) * factor)));
  const b = Math.max(0, Math.min(255, Math.round(parseInt(full.slice(4, 6), 16) * factor)));
  const hx = (v: number) => v.toString(16).padStart(2, "0");
  return `#${hx(r)}${hx(g)}${hx(b)}`;
}

export function lambertShadeFactor(
  p0: [number, number, number],
  p1: [number, number, number],
  p2: [number, number, number],
  ambient = 0.66,
  diffuse = 0.44,
): number {
  const ux = p1[0] - p0[0];
  const uy = p1[1] - p0[1];
  const uz = p1[2] - p0[2];
  const vx = p2[0] - p0[0];
  const vy = p2[1] - p0[1];
  const vz = p2[2] - p0[2];
  let nx = uy * vz - uz * vy;
  let ny = uz * vx - ux * vz;
  let nz = ux * vy - uy * vx;
  const norm = Math.hypot(nx, ny, nz);
  if (norm < 1e-12) return 1;
  nx /= norm;
  ny /= norm;
  nz /= norm;
  if (nz < 0) {
    nx = -nx;
    ny = -ny;
    nz = -nz;
  }
  const dot = Math.max(0, nx * -0.42 + ny * -0.52 + nz * 0.74);
  return ambient + diffuse * dot;
}

function outwardOffset(
  px: number,
  py: number,
  cx: number,
  cy: number,
  dist: number,
): { x: number; y: number } {
  const dx = px - cx;
  const dy = py - cy;
  const mag = Math.hypot(dx, dy);
  if (mag < 1e-6) return { x: px, y: py + dist };
  return { x: px + (dx / mag) * dist, y: py + (dy / mag) * dist };
}

export function computeBackCorner(
  elevDeg: number,
  azimDeg: number,
): { bx: number; by: number; bz: number } {
  const czXlo = projectSpace3DPoint(-0.5, 0, 0, 0, 0, 1, elevDeg, azimDeg, 0).z;
  const czXhi = projectSpace3DPoint(0.5, 0, 0, 0, 0, 1, elevDeg, azimDeg, 0).z;
  const czYlo = projectSpace3DPoint(0, -0.5, 0, 0, 0, 1, elevDeg, azimDeg, 0).z;
  const czYhi = projectSpace3DPoint(0, 0.5, 0, 0, 0, 1, elevDeg, azimDeg, 0).z;
  const czZlo = projectSpace3DPoint(0, 0, -0.5, 0, 0, 1, elevDeg, azimDeg, 0).z;
  const czZhi = projectSpace3DPoint(0, 0, 0.5, 0, 0, 1, elevDeg, azimDeg, 0).z;
  return {
    bx: czXlo >= czXhi ? -0.5 : 0.5,
    by: czYlo >= czYhi ? -0.5 : 0.5,
    bz: czZlo >= czZhi ? -0.5 : 0.5,
  };
}

export function renderSpace3DScaffold(
  ctx: CanvasRenderingContext2D,
  cell: Space3DBaseFields & {
    x_domain: [number, number];
    y_domain: [number, number];
    z_domain: [number, number];
    xticklabels?: string[] | null;
    yticklabels?: string[] | null;
  },
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  drawScene: (vp: Space3DViewport) => void,
): Space3DViewport {
  const { width, height, x, y } = rect;
  const fscale = computeCardUiScale(width, height) * cs.font_scale;
  const isMono = cs.variant === "text";
  const fontFam = isMono ? MONOSPACE_STACK : cs.font;
  const isRev = cs.variant === "reverse";
  const inkHex = isRev ? cs.reverse_ink : cs.accent;
  const txtHex = isRev ? cs.reverse_ink : cs.text;
  const mutedHex = isRev ? cs.reverse_ink : cs.muted;

  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const cam = getField2DCameraState(cell.id, "3d", cell.elev, cell.azim, true, true);
  stepField2DCamera(cam);
  const elev = cam.elev;
  const azim = cam.azim;
  const persp = cell.projection === "ortho" ? 0 : 0.18;

  const hasCbar = Boolean(cell.colorbar);
  const padL = Math.round(22 * fscale);
  const padR = Math.round((hasCbar ? 62 : 16) * fscale);
  const titleText = cell.label || "";
  const hasHeader = titleText.length > 0;
  const padT = Math.round((hasHeader ? 36 : 14) * fscale);
  const padB = Math.round(18 * fscale);

  if (hasHeader) {
    ctx.save();
    ctx.font = `700 ${Math.round(13 * fscale)}px ${fontFam}`;
    ctx.fillStyle = rgbaString(inkHex, isRev ? 0.96 : 0.95);
    ctx.textBaseline = "top";
    ctx.textAlign = "left";
    ctx.fillText(
      truncateCanvasText(ctx, titleText, Math.max(40, width - padL - padR + 18)),
      x + Math.round(16 * fscale),
      y + Math.round(11 * fscale),
    );
    ctx.restore();
  }

  const axX = x + padL;
  const axY = y + padT;
  const axW = Math.max(32, width - padL - padR);
  const axH = Math.max(32, height - padT - padB);
  const cx = axX + axW * 0.52;
  const cy = axY + axH * 0.5;
  const scale = Math.max(24, 0.58 * Math.min(axW, axH));

  const xMin = cell.x_domain[0];
  const xMax = cell.x_domain[1] > xMin ? cell.x_domain[1] : xMin + 1;
  const yMin = cell.y_domain[0];
  const yMax = cell.y_domain[1] > yMin ? cell.y_domain[1] : yMin + 1;
  const zMin = cell.z_domain[0];
  const zMax = cell.z_domain[1] > zMin ? cell.z_domain[1] : zMin + 1;
  const vmin = cell.vmin ?? zMin;
  const vmax = cell.vmax !== null && cell.vmax > vmin ? cell.vmax : vmin + 1;

  const xSpan = xMax - xMin;
  const ySpan = yMax - yMin;
  const zSpan = zMax - zMin;
  const normX = (xv: number) => (xv - xMin) / xSpan - 0.5;
  const normY = (yv: number) => (yv - yMin) / ySpan - 0.5;
  const normZ = (zv: number) => (zv - zMin) / zSpan - 0.5;
  const projNorm = (nx: number, ny: number, nz: number) =>
    projectSpace3DPoint(nx, ny, nz, cx, cy, scale, elev, azim, persp);
  const projData = (xv: number, yv: number, zv: number) =>
    projNorm(normX(xv), normY(yv), normZ(zv));

  const { bx, by, bz } = computeBackCorner(elev, azim);
  const xTicks = computeAxisTicks(xMin, xMax, 4);
  const yTicks = computeAxisTicks(yMin, yMax, 4);
  const zTicks = computeAxisTicks(zMin, zMax, 4);

  // 1. Back-facing cube walls & grid
  ctx.save();
  if (!cs.no_bg) {
    const wallHex = isRev ? cs.reverse_ink : "#94a3b8";
    const walls: Array<{ corners: Array<[number, number, number]>; op: number }> = [
      {
        corners: [
          [-0.5, -0.5, bz],
          [0.5, -0.5, bz],
          [0.5, 0.5, bz],
          [-0.5, 0.5, bz],
        ],
        op: 0.06,
      },
      {
        corners: [
          [-0.5, by, -0.5],
          [0.5, by, -0.5],
          [0.5, by, 0.5],
          [-0.5, by, 0.5],
        ],
        op: 0.045,
      },
      {
        corners: [
          [bx, -0.5, -0.5],
          [bx, 0.5, -0.5],
          [bx, 0.5, 0.5],
          [bx, -0.5, 0.5],
        ],
        op: 0.035,
      },
    ];
    ctx.strokeStyle = rgbaString(mutedHex, 0.24);
    ctx.lineWidth = 1;
    for (const w of walls) {
      const pts = w.corners.map((c) => projNorm(c[0], c[1], c[2]));
      ctx.fillStyle = rgbaString(wallHex, w.op);
      ctx.beginPath();
      ctx.moveTo(pts[0]!.x, pts[0]!.y);
      for (let k = 1; k < pts.length; k++) ctx.lineTo(pts[k]!.x, pts[k]!.y);
      ctx.closePath();
      ctx.fill();
      ctx.stroke();
    }

    if (cell.grid) {
      ctx.strokeStyle = rgbaString(mutedHex, 0.14);
      ctx.lineWidth = 0.85;
      ctx.beginPath();
      for (const xt of xTicks) {
        if (xt < xMin - 1e-6 || xt > xMax + 1e-6) continue;
        const nx = normX(xt);
        const p0 = projNorm(nx, -0.5, bz);
        const p1 = projNorm(nx, by, bz);
        const p2 = projNorm(nx, by, -bz);
        ctx.moveTo(p0.x, p0.y);
        ctx.lineTo(p1.x, p1.y);
        ctx.lineTo(p2.x, p2.y);
      }
      for (const yt of yTicks) {
        if (yt < yMin - 1e-6 || yt > yMax + 1e-6) continue;
        const ny = normY(yt);
        const p0 = projNorm(-0.5, ny, bz);
        const p1 = projNorm(bx, ny, bz);
        const p2 = projNorm(bx, ny, -bz);
        ctx.moveTo(p0.x, p0.y);
        ctx.lineTo(p1.x, p1.y);
        ctx.lineTo(p2.x, p2.y);
      }
      for (const zt of zTicks) {
        if (zt < zMin - 1e-6 || zt > zMax + 1e-6) continue;
        const nz = normZ(zt);
        const p0 = projNorm(-bx, by, nz);
        const p1 = projNorm(bx, by, nz);
        const p2 = projNorm(bx, -by, nz);
        ctx.moveTo(p0.x, p0.y);
        ctx.lineTo(p1.x, p1.y);
        ctx.lineTo(p2.x, p2.y);
      }
      ctx.stroke();
    }
  }

  // 2. Outer silhouette axis spines + ticks + labels
  const tickFs = Math.max(8, Math.round(9.2 * fscale));
  const axisFs = Math.max(9.5, Math.round(10.8 * fscale));
  ctx.strokeStyle = rgbaString(mutedHex, 0.44);
  ctx.lineWidth = 1.1;
  ctx.beginPath();
  const x0p = projNorm(-0.5, -by, bz);
  const x1p = projNorm(0.5, -by, bz);
  ctx.moveTo(x0p.x, x0p.y);
  ctx.lineTo(x1p.x, x1p.y);
  const y0p = projNorm(-bx, -0.5, bz);
  const y1p = projNorm(-bx, 0.5, bz);
  ctx.moveTo(y0p.x, y0p.y);
  ctx.lineTo(y1p.x, y1p.y);
  const candAx = projNorm(-bx, by, 0).x;
  const candBx = projNorm(bx, -by, 0).x;
  const zxN = candAx <= candBx ? -bx : bx;
  const zyN = candAx <= candBx ? by : -by;
  const z0p = projNorm(zxN, zyN, -0.5);
  const z1p = projNorm(zxN, zyN, 0.5);
  ctx.moveTo(z0p.x, z0p.y);
  ctx.lineTo(z1p.x, z1p.y);
  ctx.stroke();

  ctx.font = `500 ${tickFs}px ${fontFam}`;
  ctx.fillStyle = rgbaString(mutedHex, isRev ? 0.86 : 0.8);
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  if (cell.xticklabels && cell.xticklabels.length > 0) {
    const nXc = cell.xticklabels.length;
    for (let i = 0; i < nXc; i++) {
      const nx = -0.5 + (i + 0.5) / nXc;
      const p = projNorm(nx, -by, bz);
      const r = projNorm(nx, 0, bz);
      const t = outwardOffset(p.x, p.y, r.x, r.y, 12 * fscale);
      ctx.fillText(cell.xticklabels[i]!, t.x, t.y);
    }
  } else {
    for (const xt of xTicks) {
      if (xt < xMin - 1e-6 || xt > xMax + 1e-6) continue;
      const nx = normX(xt);
      const p = projNorm(nx, -by, bz);
      const r = projNorm(nx, 0, bz);
      const t = outwardOffset(p.x, p.y, r.x, r.y, 12 * fscale);
      ctx.fillText(formatTickNumber(xt), t.x, t.y);
    }
  }
  if (cell.yticklabels && cell.yticklabels.length > 0) {
    const nYc = cell.yticklabels.length;
    for (let i = 0; i < nYc; i++) {
      const ny = -0.5 + (i + 0.5) / nYc;
      const p = projNorm(-bx, ny, bz);
      const r = projNorm(0, ny, bz);
      const t = outwardOffset(p.x, p.y, r.x, r.y, 12 * fscale);
      ctx.fillText(cell.yticklabels[i]!, t.x, t.y);
    }
  } else {
    for (const yt of yTicks) {
      if (yt < yMin - 1e-6 || yt > yMax + 1e-6) continue;
      const ny = normY(yt);
      const p = projNorm(-bx, ny, bz);
      const r = projNorm(0, ny, bz);
      const t = outwardOffset(p.x, p.y, r.x, r.y, 12 * fscale);
      ctx.fillText(formatTickNumber(yt), t.x, t.y);
    }
  }

  ctx.textAlign = "right";
  for (const zt of zTicks) {
    if (zt < zMin - 1e-6 || zt > zMax + 1e-6) continue;
    const p = projNorm(zxN, zyN, normZ(zt));
    ctx.fillText(formatTickNumber(zt), p.x - 6, p.y);
  }

  ctx.font = `700 ${axisFs}px ${fontFam}`;
  ctx.fillStyle = rgbaString(txtHex, 0.8);
  ctx.textAlign = "center";
  if (cell.xlabel) {
    const p = projNorm(0, -by, bz);
    const r = projNorm(0, 0, bz);
    const t = outwardOffset(p.x, p.y, r.x, r.y, 25 * fscale);
    ctx.fillText(cell.xlabel, t.x, t.y);
  }
  if (cell.ylabel) {
    const p = projNorm(-bx, 0, bz);
    const r = projNorm(0, 0, bz);
    const t = outwardOffset(p.x, p.y, r.x, r.y, 25 * fscale);
    ctx.fillText(cell.ylabel, t.x, t.y);
  }
  if (cell.zlabel) {
    const p = projNorm(zxN, zyN, 0.57);
    ctx.textBaseline = "bottom";
    ctx.fillText(cell.zlabel, p.x, p.y);
  }
  ctx.restore();

  const vp: Space3DViewport = {
    axX,
    axY,
    axW,
    axH,
    cx,
    cy,
    scale,
    fscale,
    fontFam,
    isRev,
    inkHex,
    txtHex,
    mutedHex,
    elev,
    azim,
    persp,
    xMin,
    xMax,
    yMin,
    yMax,
    zMin,
    zMax,
    vmin,
    vmax,
    bx,
    by,
    bz,
    normX,
    normY,
    normZ,
    projNorm,
    projData,
  };

  ctx.save();
  drawScene(vp);
  ctx.restore();

  if (hasCbar) {
    const cbTicks = computeAxisTicks(vmin, vmax, 4);
    renderField2DColorbar(
      ctx,
      { x: axX, y: axY + 6, width: axW, height: Math.max(24, axH - 12) },
      vmin,
      vmax,
      cbTicks,
      cell.cmap,
      cell.colorbar_label || "",
      cs,
      fscale,
    );
  }

  return vp;
}
