import type { GridRect } from "../layout";
import type { QuiverCellSpec } from "../protocol";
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
  projectSpherePoint,
  renderField2DColorbar,
  sampleFieldColormap,
  stepField2DCamera,
} from "./field2d";

export interface QuiverArrowGeom {
  x0: number;
  y0: number;
  x1: number;
  y1: number;
  hlx: number;
  hly: number;
  hrx: number;
  hry: number;
}

export function computeQuiverArrowGeom(
  px: number,
  py: number,
  u: number,
  v: number,
  mag: number,
  maxMag: number,
  spacingPx: number,
  scale: number,
  normalize: boolean,
  pivot: "tail" | "mid" | "tip",
): QuiverArrowGeom | null {
  if (mag < 1e-12) return null;
  const ux = u / mag;
  const uy = -v / mag;
  const len = normalize
    ? Math.max(4, 0.72 * spacingPx * scale)
    : Math.max(1.8, 0.86 * spacingPx * scale * Math.min(1, mag / Math.max(1e-9, maxMag)));

  let x0: number;
  let y0: number;
  let x1: number;
  let y1: number;
  if (pivot === "tail") {
    x0 = px;
    y0 = py;
    x1 = px + ux * len;
    y1 = py + uy * len;
  } else if (pivot === "tip") {
    x1 = px;
    y1 = py;
    x0 = px - ux * len;
    y0 = py - uy * len;
  } else {
    const half = 0.5 * len;
    x0 = px - ux * half;
    y0 = py - uy * half;
    x1 = px + ux * half;
    y1 = py + uy * half;
  }

  const headLen = Math.max(1.8, Math.min(len * 0.34, 0.26 * spacingPx * scale));
  const headW = headLen * 0.38;
  const bx = x1 - ux * headLen;
  const by = y1 - uy * headLen;
  return {
    x0,
    y0,
    x1,
    y1,
    hlx: bx - uy * headW,
    hly: by + ux * headW,
    hrx: bx + uy * headW,
    hry: by - ux * headW,
  };
}

export function renderQuiverChart(
  ctx: CanvasRenderingContext2D,
  cell: QuiverCellSpec,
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
  const padL = Math.round((isSpherical ? 18 : 44) * fscale);
  const hasCbar = Boolean(cell.colorbar);
  const padR = Math.round((hasCbar ? 62 : 18) * fscale);
  const titleText = cell.label || "";
  const hasHeader = titleText.length > 0;
  const padT = Math.round((hasHeader ? 36 : 16) * fscale);
  const padB = Math.round((isSpherical ? 18 : cell.xlabel ? 36 : 26) * fscale);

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

  if (isSpherical) {
    const cam = getField2DCameraState(cell.id, "3d", cell.elev, cell.azim, true, true);
    stepField2DCamera(cam);
    const vp = computeSphereViewport({ x: axX, y: axY, width: axW, height: axH });
    const xSpan = xMax - xMin;
    const ySpan = yMax - yMin;
    const spacingPx = Math.max(
      20,
      Math.min((cell.cell_dx / xSpan) * 1.45 * Math.PI * vp.radius, (cell.cell_dy / ySpan) * 1.45 * Math.PI * vp.radius),
    );
    const vmin = cell.vmin ?? 0;
    const vmax = cell.vmax ?? 1;
    const vSpan = Math.max(1e-12, vmax - vmin);
    const baseColor = cell.arrow_color || cs.accent;
    const alpha = Math.max(0.1, Math.min(1, cell.alpha));
    const eps = 0.012;

    beginSphereClipAndBackdrop(ctx, vp, cs);
    ctx.lineWidth = Math.max(0.8, cell.linewidth);
    ctx.lineCap = "round";

    for (const arr of cell.arrows) {
      const [ax, ay, u, v, mag, cv] = arr;
      if (mag < 1e-12) continue;
      const un = (ax - xMin) / xSpan;
      const vn = (ay - yMin) / ySpan;
      if (vn < 0.03 || vn > 0.97) continue;
      const p0 = projectSpherePoint(un, vn, vp, cam.elev, cam.azim);
      if (p0.z <= 0.08) continue;
      const p1 = projectSpherePoint(un + eps * (u / mag), vn + eps * (v / mag), vp, cam.elev, cam.azim);
      const su = p1.x - p0.x;
      const sv = -(p1.y - p0.y);
      const sm = Math.hypot(su, sv);
      if (sm < 1e-9) continue;
      const geom = computeQuiverArrowGeom(
        p0.x,
        p0.y,
        (su / sm) * mag,
        (sv / sm) * mag,
        mag,
        cell.max_mag,
        spacingPx * (0.55 + 0.45 * p0.z),
        cell.scale,
        cell.normalize,
        cell.pivot,
      );
      if (!geom) continue;
      const colHex = cell.use_cmap
        ? sampleFieldColormap(Math.max(0, Math.min(1, (cv - vmin) / vSpan)), cell.cmap)
        : baseColor;
      const col = rgbaString(colHex, alpha);
      const bx = 0.5 * (geom.hlx + geom.hrx);
      const by = 0.5 * (geom.hly + geom.hry);
      ctx.strokeStyle = col;
      ctx.beginPath();
      ctx.moveTo(geom.x0, geom.y0);
      ctx.lineTo(bx, by);
      ctx.stroke();

      ctx.fillStyle = col;
      ctx.beginPath();
      ctx.moveTo(geom.x1, geom.y1);
      ctx.lineTo(geom.hlx, geom.hly);
      ctx.lineTo(geom.hrx, geom.hry);
      ctx.closePath();
      ctx.fill();
    }

    finishSphereGraticuleAndRim(ctx, vp, cam.elev, cam.azim, cell.grid, cs);

    if (hasCbar) {
      const zTicks = computeAxisTicks(vmin, vmax, 4);
      renderField2DColorbar(
        ctx,
        { x: axX, y: axY, width: axW, height: axH },
        vmin,
        vmax,
        zTicks,
        cell.cmap,
        cell.colorbar_label || "|v|",
        cs,
        fscale,
      );
    }
    return;
  }

  const toPxX = (xv: number): number => axX + ((xv - xMin) / (xMax - xMin)) * axW;
  const toPxY = (yv: number): number => axY + axH - ((yv - yMin) / (yMax - yMin)) * axH;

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

  const dxPx = (cell.cell_dx / (xMax - xMin)) * axW;
  const dyPx = (cell.cell_dy / (yMax - yMin)) * axH;
  const spacingPx = Math.max(8, Math.min(dxPx, dyPx));
  const vmin = cell.vmin ?? 0;
  const vmax = cell.vmax ?? 1;
  const vSpan = Math.max(1e-12, vmax - vmin);
  const baseColor = cell.arrow_color || cs.accent;
  const alpha = Math.max(0.1, Math.min(1, cell.alpha));
  ctx.lineWidth = Math.max(0.8, cell.linewidth);
  ctx.lineCap = "round";

  interface ArrowHit {
    idx: number;
    px: number;
    py: number;
    ax: number;
    ay: number;
    u: number;
    v: number;
    mag: number;
    colHex: string;
  }
  const hitList: ArrowHit[] = [];

  for (let i = 0; i < cell.arrows.length; i++) {
    const arr = cell.arrows[i]!;
    const ax = arr[0];
    const ay = arr[1];
    const u = arr[2];
    const v = arr[3];
    const mag = arr[4];
    const cv = arr[5];
    const px = toPxX(ax);
    const py = toPxY(ay);
    const geom = computeQuiverArrowGeom(
      px,
      py,
      u,
      v,
      mag,
      cell.max_mag,
      spacingPx,
      cell.scale,
      cell.normalize,
      cell.pivot,
    );
    if (!geom) continue;
    const colHex = cell.use_cmap
      ? sampleFieldColormap(Math.max(0, Math.min(1, (cv - vmin) / vSpan)), cell.cmap)
      : baseColor;
    const col = rgbaString(colHex, alpha);
    const bx = 0.5 * (geom.hlx + geom.hrx);
    const by = 0.5 * (geom.hly + geom.hry);

    ctx.strokeStyle = col;
    ctx.beginPath();
    ctx.moveTo(geom.x0, geom.y0);
    ctx.lineTo(bx, by);
    ctx.stroke();

    ctx.fillStyle = col;
    ctx.beginPath();
    ctx.moveTo(geom.x1, geom.y1);
    ctx.lineTo(geom.hlx, geom.hly);
    ctx.lineTo(geom.hrx, geom.hry);
    ctx.closePath();
    ctx.fill();

    hitList.push({ idx: i, px, py, ax, ay, u, v, mag, colHex });
  }
  ctx.restore();

  // Ticks & axis labels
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
    const zTicks = computeAxisTicks(vmin, vmax, 4);
    renderField2DColorbar(
      ctx,
      { x: axX, y: axY, width: axW, height: axH },
      vmin,
      vmax,
      zTicks,
      cell.cmap,
      cell.colorbar_label || "|v|",
      cs,
      fscale,
    );
  }

  // Sticky hover nearest arrow
  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }
  const byId = new Map(hitList.map((h) => [h.idx, h]));
  const maxDistSq = Math.pow(Math.max(18, spacingPx * 0.9), 2);
  const active = resolveStickyHoverTarget<number, ArrowHit>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      if (wx < axX || wx > axX + axW || wy < axY || wy > axY + axH) return null;
      let best: ArrowHit | null = null;
      let bestD2 = maxDistSq;
      for (const h of hitList) {
        const d2 = (h.px - wx) ** 2 + (h.py - wy) ** 2;
        if (d2 < bestD2) {
          bestD2 = d2;
          best = h;
        }
      }
      return best ? { id: best.idx, target: best } : null;
    },
    (id) => byId.get(id) ?? null,
  );

  if (active) {
    ctx.save();
    ctx.strokeStyle = rgbaString("#ffffff", 0.85);
    ctx.lineWidth = 1.6;
    ctx.beginPath();
    ctx.arc(active.px, active.py, Math.max(4, spacingPx * 0.28), 0, Math.PI * 2);
    ctx.stroke();
    ctx.restore();

    const deg = (Math.atan2(active.v, active.u) * 180) / Math.PI;
    renderKeyValueTooltip(ctx, rect, {
      anchorX: active.px,
      anchorY: active.py,
      accentColor: active.colHex,
      title: `(${formatTickNumber(active.ax)}, ${formatTickNumber(active.ay)})`,
      rows: [
        ["|v|", formatTickNumber(active.mag)],
        ["(u, v)", `(${formatTickNumber(active.u)}, ${formatTickNumber(active.v)})`],
        ["θ", `${deg.toFixed(1)}°`],
      ],
      highlightRowIndex: 0,
      font: fontFam,
      alpha: 0.96,
    });
  }
}
