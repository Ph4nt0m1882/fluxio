import type { GridRect } from "../layout";
import type { StreamplotCellSpec } from "../protocol";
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
  unprojectSpherePoint,
} from "./field2d";

export function sampleStreamplotVelocity(
  cell: StreamplotCellSpec,
  xv: number,
  yv: number,
): { u: number; v: number; speed: number } | null {
  const xs = cell.x;
  const ys = cell.y;
  const ny = ys.length;
  const nx = xs.length;
  if (ny < 2 || nx < 2) return null;

  const xMin = xs[0]!;
  const xMax = xs[nx - 1]!;
  const yMin = ys[0]!;
  const yMax = ys[ny - 1]!;
  const xSpan = xMax - xMin;
  const ySpan = yMax - yMin;
  if (Math.abs(xSpan) < 1e-12 || Math.abs(ySpan) < 1e-12) return null;

  const uNorm = (xv - xMin) / xSpan;
  const vNorm = (yv - yMin) / ySpan;
  if (uNorm < 0 || uNorm > 1 || vNorm < 0 || vNorm > 1) return null;

  const fx = uNorm * (nx - 1);
  const fy = vNorm * (ny - 1);
  const ix = Math.min(nx - 2, Math.max(0, Math.floor(fx)));
  const iy = Math.min(ny - 2, Math.max(0, Math.floor(fy)));
  const tx = fx - ix;
  const ty = fy - iy;

  const sample = (grid: Array<Array<number | null>>): number | null => {
    const v00 = grid[iy]?.[ix];
    const v10 = grid[iy]?.[ix + 1];
    const v11 = grid[iy + 1]?.[ix + 1];
    const v01 = grid[iy + 1]?.[ix];
    if (
      v00 === null || v00 === undefined ||
      v10 === null || v10 === undefined ||
      v11 === null || v11 === undefined ||
      v01 === null || v01 === undefined
    ) {
      return null;
    }
    return (1 - tx) * (1 - ty) * v00 + tx * (1 - ty) * v10 + tx * ty * v11 + (1 - tx) * ty * v01;
  };

  const u = sample(cell.u);
  const v = sample(cell.v);
  if (u === null || v === null) return null;
  return { u, v, speed: Math.hypot(u, v) };
}

export function renderStreamplotChart(
  ctx: CanvasRenderingContext2D,
  cell: StreamplotCellSpec,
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
  const xSpan = xMax - xMin;
  const ySpan = yMax - yMin;

  if (isSpherical) {
    const cam = getField2DCameraState(cell.id, "3d", cell.elev, cell.azim, true, true);
    stepField2DCamera(cam);
    const vp = computeSphereViewport({ x: axX, y: axY, width: axW, height: axH });
    const vmin = cell.vmin ?? 0;
    const vmax = cell.vmax ?? 1;
    const vSpan = Math.max(1e-12, vmax - vmin);
    const maxSpeed = Math.max(1e-9, cell.max_speed);
    const baseColor = cell.stream_color || cs.accent;
    const alpha = Math.max(0.1, Math.min(1, cell.alpha));
    const headLen = Math.max(4.5, 6.8 * cell.arrowsize * fscale);
    const headW = headLen * 0.44;
    const eps = 0.014;

    beginSphereClipAndBackdrop(ctx, vp, cs);
    ctx.lineCap = "round";

    for (const sl of cell.streamlines) {
      const pts = sl.points;
      for (let k = 0; k < pts.length - 1; k++) {
        const p0 = pts[k]!, p1 = pts[k + 1]!;
        const q0 = projectSpherePoint((p0[0] - xMin) / xSpan, (p0[1] - yMin) / ySpan, vp, cam.elev, cam.azim);
        const q1 = projectSpherePoint((p1[0] - xMin) / xSpan, (p1[1] - yMin) / ySpan, vp, cam.elev, cam.azim);
        if (q0.z < 0 || q1.z < 0) continue;
        const spdM = 0.5 * (p0[2] + p1[2]);
        const cvM = 0.5 * (p0[3] + p1[3]);
        const colHex = cell.use_cmap
          ? sampleFieldColormap(Math.max(0, Math.min(1, (cvM - vmin) / vSpan)), cell.cmap)
          : baseColor;
        ctx.strokeStyle = rgbaString(colHex, alpha);
        ctx.lineWidth = cell.vary_linewidth
          ? 0.75 + 2.6 * Math.min(1, spdM / maxSpeed)
          : Math.max(0.7, cell.linewidth);
        ctx.beginPath();
        ctx.moveTo(q0.x, q0.y);
        ctx.lineTo(q1.x, q1.y);
        ctx.stroke();
      }

      for (const arr of sl.arrows) {
        const un = (arr[0] - xMin) / xSpan;
        const vn = (arr[1] - yMin) / ySpan;
        const q0 = projectSpherePoint(un, vn, vp, cam.elev, cam.azim);
        if (q0.z < 0.08) continue;
        const q1 = projectSpherePoint(un + eps * arr[2], vn + eps * arr[3], vp, cam.elev, cam.azim);
        const dxPx = q1.x - q0.x;
        const dyPx = q1.y - q0.y;
        const dn = Math.hypot(dxPx, dyPx);
        if (dn < 1e-9) continue;
        const ux = dxPx / dn, uy = dyPx / dn;
        const tipX = q0.x + ux * headLen * 0.55;
        const tipY = q0.y + uy * headLen * 0.55;
        const bx = tipX - ux * headLen, by = tipY - uy * headLen;
        const colHex = cell.use_cmap
          ? sampleFieldColormap(Math.max(0, Math.min(1, (arr[4] - vmin) / vSpan)), cell.cmap)
          : baseColor;
        ctx.fillStyle = rgbaString(colHex, Math.min(1, alpha + 0.05));
        ctx.beginPath();
        ctx.moveTo(tipX, tipY);
        ctx.lineTo(bx - uy * headW, by + ux * headW);
        ctx.lineTo(bx + uy * headW, by - ux * headW);
        ctx.closePath();
        ctx.fill();
      }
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

    if (pointerWorld) {
      const ray = unprojectSpherePoint(pointerWorld.x, pointerWorld.y, vp, cam.elev, cam.azim);
      if (ray) {
        const xv = xMin + ray.u * xSpan;
        const yv = yMin + ray.v * ySpan;
        const vel = sampleStreamplotVelocity(cell, xv, yv);
        if (vel) {
          const deg = (Math.atan2(vel.v, vel.u) * 180) / Math.PI;
          renderKeyValueTooltip(ctx, rect, {
            anchorX: pointerWorld.x,
            anchorY: pointerWorld.y,
            accentColor: cs.accent,
            title: `(${formatTickNumber(xv)}, ${formatTickNumber(yv)})`,
            rows: [
              ["|v|", formatTickNumber(vel.speed)],
              ["(u, v)", `(${formatTickNumber(vel.u)}, ${formatTickNumber(vel.v)})`],
              ["θ", `${deg.toFixed(1)}°`],
            ],
            highlightRowIndex: 0,
            font: fontFam,
            alpha: 0.96,
          });
        }
      }
    }
    return;
  }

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

  const vmin = cell.vmin ?? 0;
  const vmax = cell.vmax ?? 1;
  const vSpan = Math.max(1e-12, vmax - vmin);
  const maxSpeed = Math.max(1e-9, cell.max_speed);
  const baseColor = cell.stream_color || cs.accent;
  const alpha = Math.max(0.1, Math.min(1, cell.alpha));
  const headLen = Math.max(5, 7.2 * cell.arrowsize * fscale);
  const headW = headLen * 0.44;
  ctx.lineCap = "round";

  for (const sl of cell.streamlines) {
    const pts = sl.points;
    for (let k = 0; k < pts.length - 1; k++) {
      const p0 = pts[k]!;
      const p1 = pts[k + 1]!;
      const spdM = 0.5 * (p0[2] + p1[2]);
      const cvM = 0.5 * (p0[3] + p1[3]);
      const colHex = cell.use_cmap
        ? sampleFieldColormap(Math.max(0, Math.min(1, (cvM - vmin) / vSpan)), cell.cmap)
        : baseColor;
      ctx.strokeStyle = rgbaString(colHex, alpha);
      ctx.lineWidth = cell.vary_linewidth
        ? 0.75 + 2.6 * Math.min(1, spdM / maxSpeed)
        : Math.max(0.7, cell.linewidth);
      ctx.beginPath();
      ctx.moveTo(toPxX(p0[0]), toPxY(p0[1]));
      ctx.lineTo(toPxX(p1[0]), toPxY(p1[1]));
      ctx.stroke();
    }

    for (const arr of sl.arrows) {
      const px = toPxX(arr[0]);
      const py = toPxY(arr[1]);
      const dxPx = (arr[2] / xSpan) * axW;
      const dyPx = -(arr[3] / ySpan) * axH;
      const dn = Math.hypot(dxPx, dyPx);
      if (dn < 1e-9) continue;
      const ux = dxPx / dn;
      const uy = dyPx / dn;
      const tipX = px + ux * headLen * 0.55;
      const tipY = py + uy * headLen * 0.55;
      const bx = tipX - ux * headLen;
      const by = tipY - uy * headLen;
      const colHex = cell.use_cmap
        ? sampleFieldColormap(Math.max(0, Math.min(1, (arr[4] - vmin) / vSpan)), cell.cmap)
        : baseColor;
      ctx.fillStyle = rgbaString(colHex, Math.min(1, alpha + 0.05));
      ctx.beginPath();
      ctx.moveTo(tipX, tipY);
      ctx.lineTo(bx - uy * headW, by + ux * headW);
      ctx.lineTo(bx + uy * headW, by - ux * headW);
      ctx.closePath();
      ctx.fill();
    }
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

  // Interactive hover crosshair + bilinear velocity tooltip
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

  const xv = xMin + ((pointerWorld.x - axX) / axW) * xSpan;
  const yv = yMin + ((axY + axH - pointerWorld.y) / axH) * ySpan;
  const vel = sampleStreamplotVelocity(cell, xv, yv);

  const hit = resolveStickyHoverTarget<
    string,
    { xv: number; yv: number; u: number; v: number; speed: number }
  >(
    cell.id,
    pointerWorld,
    () =>
      vel
        ? {
            id: `${Math.round(pointerWorld.x / 2)}_${Math.round(pointerWorld.y / 2)}`,
            target: { xv, yv, ...vel },
          }
        : null,
    () => (vel ? { xv, yv, ...vel } : null),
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

    const deg = (Math.atan2(hit.v, hit.u) * 180) / Math.PI;
    renderKeyValueTooltip(ctx, rect, {
      anchorX: pointerWorld.x,
      anchorY: pointerWorld.y,
      accentColor: cs.accent,
      title: `(${formatTickNumber(hit.xv)}, ${formatTickNumber(hit.yv)})`,
      rows: [
        ["|v|", formatTickNumber(hit.speed)],
        ["(u, v)", `(${formatTickNumber(hit.u)}, ${formatTickNumber(hit.v)})`],
        ["θ", `${deg.toFixed(1)}°`],
      ],
      highlightRowIndex: 0,
      font: fontFam,
      alpha: 0.96,
    });
  }
}
