import type { GridRect } from "../layout";
import { formatNumberValue, type ColormeshCellSpec } from "../protocol";
import type { CellLayerCacheEntry } from "../renderer";
import {
  hexLuminance,
  MONOSPACE_STACK,
  rgbaString,
  type ResolvedCellStyle,
} from "../themes";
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
  sampleFieldColormap,
  sampleFieldColormapRgb,
  shadeRgbHex,
  stepField2DCamera,
} from "./field2d";

export interface MeshCellQuad {
  iy: number;
  ix: number;
  quad: [
    { x: number; y: number },
    { x: number; y: number },
    { x: number; y: number },
    { x: number; y: number },
  ];
  avgVal: number;
  c4: [number, number, number, number] | null;
}

export function iterColormeshCells(cell: ColormeshCellSpec): MeshCellQuad[] {
  const out: MeshCellQuad[] = [];
  const vals = cell.values;
  if (cell.mesh_type === "rectilinear") {
    const xe = cell.x_edges ?? [];
    const ye = cell.y_edges ?? [];
    const ny = Math.max(0, ye.length - 1);
    const nx = Math.max(0, xe.length - 1);
    for (let iy = 0; iy < ny; iy++) {
      for (let ix = 0; ix < nx; ix++) {
        const quad: MeshCellQuad["quad"] = [
          { x: xe[ix]!, y: ye[iy]! },
          { x: xe[ix + 1]!, y: ye[iy]! },
          { x: xe[ix + 1]!, y: ye[iy + 1]! },
          { x: xe[ix]!, y: ye[iy + 1]! },
        ];
        if (cell.shading === "gouraud") {
          const r0 = vals[iy];
          const r1 = vals[iy + 1];
          if (!r0 || !r1) continue;
          const v00 = r0[ix];
          const v10 = r0[ix + 1];
          const v11 = r1[ix + 1];
          const v01 = r1[ix];
          if (
            v00 === null ||
            v00 === undefined ||
            v10 === null ||
            v10 === undefined ||
            v11 === null ||
            v11 === undefined ||
            v01 === null ||
            v01 === undefined
          ) {
            continue;
          }
          out.push({
            iy,
            ix,
            quad,
            avgVal: 0.25 * (v00 + v10 + v11 + v01),
            c4: [v00, v10, v11, v01],
          });
        } else {
          const v = vals[iy]?.[ix];
          if (v === null || v === undefined || !Number.isFinite(v)) continue;
          out.push({ iy, ix, quad, avgVal: v, c4: null });
        }
      }
    }
  } else {
    const xg = cell.x_grid ?? [];
    const yg = cell.y_grid ?? [];
    const ny = Math.max(0, xg.length - 1);
    const nx = Math.max(0, (xg[0]?.length ?? 0) - 1);
    for (let iy = 0; iy < ny; iy++) {
      const xr0 = xg[iy];
      const xr1 = xg[iy + 1];
      const yr0 = yg[iy];
      const yr1 = yg[iy + 1];
      if (!xr0 || !xr1 || !yr0 || !yr1) continue;
      for (let ix = 0; ix < nx; ix++) {
        const quad: MeshCellQuad["quad"] = [
          { x: xr0[ix]!, y: yr0[ix]! },
          { x: xr0[ix + 1]!, y: yr0[ix + 1]! },
          { x: xr1[ix + 1]!, y: yr1[ix + 1]! },
          { x: xr1[ix]!, y: yr1[ix]! },
        ];
        if (cell.shading === "gouraud") {
          const r0 = vals[iy];
          const r1 = vals[iy + 1];
          if (!r0 || !r1) continue;
          const v00 = r0[ix];
          const v10 = r0[ix + 1];
          const v11 = r1[ix + 1];
          const v01 = r1[ix];
          if (
            v00 === null ||
            v00 === undefined ||
            v10 === null ||
            v10 === undefined ||
            v11 === null ||
            v11 === undefined ||
            v01 === null ||
            v01 === undefined
          ) {
            continue;
          }
          out.push({
            iy,
            ix,
            quad,
            avgVal: 0.25 * (v00 + v10 + v11 + v01),
            c4: [v00, v10, v11, v01],
          });
        } else {
          const v = vals[iy]?.[ix];
          if (v === null || v === undefined || !Number.isFinite(v)) continue;
          out.push({ iy, ix, quad, avgVal: v, c4: null });
        }
      }
    }
  }
  return out;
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

function bilinearPt(
  q: ReadonlyArray<{ x: number; y: number }>,
  u: number,
  v: number,
): { x: number; y: number } {
  const p00 = q[0]!;
  const p10 = q[1]!;
  const p11 = q[2]!;
  const p01 = q[3]!;
  const mu = 1 - u;
  const mv = 1 - v;
  return {
    x: mu * mv * p00.x + u * mv * p10.x + u * v * p11.x + mu * v * p01.x,
    y: mu * mv * p00.y + u * mv * p10.y + u * v * p11.y + mu * v * p01.y,
  };
}

function drawQuad(
  ctx: CanvasRenderingContext2D,
  q: ReadonlyArray<{ x: number; y: number }>,
  fill: string,
  stroke?: string,
  lineWidth = 0.8,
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

function formatAnnotation(
  val: number,
  annotate: boolean | string,
  precision: number | null,
): string {
  if (typeof annotate === "string") {
    const m = annotate.match(/\.(\d+)f/);
    if (m) return val.toFixed(Number(m[1]));
  }
  if (precision !== null) return val.toFixed(Math.max(0, precision));
  if (Math.abs(val) >= 100 || Number.isInteger(val)) return val.toFixed(0);
  if (Math.abs(val) >= 10) return val.toFixed(1);
  return val.toFixed(2);
}

interface ColormeshHoverTarget {
  iy: number;
  ix: number;
  val: number;
  anchorX: number;
  anchorY: number;
  color: string;
  quad: ReadonlyArray<{ x: number; y: number }>;
  xRange: [number, number];
  yRange: [number, number];
}

export function renderColormeshChart(
  ctx: CanvasRenderingContext2D,
  cell: ColormeshCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  _playing: boolean,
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
  const txtBase = isRev ? cs.reverse_ink : cs.text;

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
  const in3D = isSpherical || isCameraEffectively3D(cam);

  const padX = 20 * s;
  const titleText = cell.label.trim();
  const topPad = (titleText || cell.allow_3d ? 40 : 18) * s;

  let titleWidth = 0;
  if (titleText) {
    ctx.save();
    ctx.font = `700 ${Math.round(13.5 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, cs.text_opacity);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    const maxW = Math.max(40, rect.width - padX * 2 - (cell.allow_3d ? 74 * s : 0));
    const fitTitle = truncateCanvasText(ctx, titleText, maxW);
    titleWidth = ctx.measureText(fitTitle).width;
    ctx.fillText(fitTitle, rect.x + padX, rect.y + 13 * s);
    ctx.restore();
  }

  if (cell.allow_3d && !isSpherical) {
    const badgeX = rect.x + padX + (titleWidth > 0 ? titleWidth + 10 * s : 0);
    renderField2DToggleBadge(ctx, cam, badgeX, rect.y + 11 * s, s, cs, pointerWorld);
  }

  const xMin = cell.xmin ?? cell.x_domain[0];
  const xMax = Math.max(xMin + 1e-9, cell.xmax ?? cell.x_domain[1]);
  const yMin = cell.ymin ?? cell.y_domain[0];
  const yMax = Math.max(yMin + 1e-9, cell.ymax ?? cell.y_domain[1]);
  const vmin = cell.vmin ?? 0;
  const vmax = Math.max(vmin + 1e-9, cell.vmax ?? 1);
  const vSpan = vmax - vmin;
  const xSpan = xMax - xMin;
  const ySpan = yMax - yMin;

  const xTicks = computeAxisTicks(xMin, xMax, 5, cell.xstep);
  const yTicks = computeAxisTicks(yMin, yMax, 5, cell.ystep);
  const zTicks = computeAxisTicks(vmin, vmax, 4, null);

  ctx.save();
  ctx.font = `500 ${Math.round(10.5 * s)}px ${font}`;
  const yLblTexts = cell.yticklabels ?? yTicks.map((t) => formatTickNumber(t));
  const maxYtW = yLblTexts.reduce((m, t) => Math.max(m, ctx.measureText(t).width), 18 * s);
  const maxZtW = zTicks.reduce(
    (m, t) => Math.max(m, ctx.measureText(formatTickNumber(t)).width),
    18 * s,
  );
  ctx.restore();

  const leftPad = !in3D ? maxYtW + (cell.ylabel ? 34 : 18) * s : 24 * s;
  const botPad = !in3D ? (cell.xlabel ? 42 : 26) * s : 22 * s;
  const cbarReserve = cell.colorbar ? 22 * s + maxZtW + 18 * s : 16 * s;

  const axX = rect.x + leftPad;
  const axY = rect.y + topPad;
  const axW = Math.max(40 * s, rect.width - leftPad - cbarReserve);
  const axH = Math.max(40 * s, rect.height - topPad - botPad);
  const area = { x: axX, y: axY, width: axW, height: axH };

  const toSx = (xv: number): number => axX + ((xv - xMin) / xSpan) * axW;
  const toSy = (yv: number): number => axY + axH - ((yv - yMin) / ySpan) * axH;
  const proj3d = (u: number, v: number, hn: number): { x: number; y: number } =>
    projectFieldPoint3D(u, v, hn, area, cam.elev, cam.azim, cell.zscale);

  const edgeCol =
    cell.edgecolors === "auto"
      ? isRev
        ? cs.reverse_ink
        : "#0f172a"
      : cell.edgecolors;

  const meshCells = iterColormeshCells(cell);
  const hitCandidates: Array<{ id: string; target: ColormeshHoverTarget }> = [];

  if (!in3D) {
    ctx.save();
    if (!cs.no_bg) {
      ctx.fillStyle = rgbaString(isRev ? cs.reverse_ink : "#090d16", isRev ? 0.08 : 0.34);
      ctx.fillRect(axX, axY, axW, axH);
    }
    ctx.beginPath();
    ctx.rect(axX, axY, axW, axH);
    ctx.clip();

    const annPx = Math.max(8, Math.round(9.5 * s));
    for (const mc of meshCells) {
      const sPts = mc.quad.map((p) => ({ x: toSx(p.x), y: toSy(p.y) }));
      const norm = Math.max(0, Math.min(1, (mc.avgVal - vmin) / vSpan));
      const baseHex = sampleFieldColormap(norm, cell.cmap);

      if (mc.c4) {
        const steps = 3;
        for (let sj = 0; sj < steps; sj++) {
          const v0 = sj / steps;
          const v1 = (sj + 1) / steps;
          const vm = 0.5 * (v0 + v1);
          for (let si = 0; si < steps; si++) {
            const u0 = si / steps;
            const u1 = (si + 1) / steps;
            const um = 0.5 * (u0 + u1);
            const vmVal =
              (1 - um) * (1 - vm) * mc.c4[0] +
              um * (1 - vm) * mc.c4[1] +
              um * vm * mc.c4[2] +
              (1 - um) * vm * mc.c4[3];
            const sn = Math.max(0, Math.min(1, (vmVal - vmin) / vSpan));
            const subHex = sampleFieldColormap(sn, cell.cmap);
            const subQ = [
              bilinearPt(sPts, u0, v0),
              bilinearPt(sPts, u1, v0),
              bilinearPt(sPts, u1, v1),
              bilinearPt(sPts, u0, v1),
            ];
            drawQuad(ctx, subQ, rgbaString(subHex, cell.alpha));
          }
        }
        if (edgeCol) {
          drawQuad(ctx, sPts, "rgba(0,0,0,0)", rgbaString(edgeCol, 0.78), cell.linewidth * s);
        }
      } else {
        drawQuad(
          ctx,
          sPts,
          rgbaString(baseHex, cell.alpha),
          edgeCol ? rgbaString(edgeCol, 0.78) : rgbaString(baseHex, Math.min(1, cell.alpha)),
          edgeCol ? cell.linewidth * s : 0.4,
        );
      }

      const cx = (sPts[0]!.x + sPts[1]!.x + sPts[2]!.x + sPts[3]!.x) * 0.25;
      const cy = (sPts[0]!.y + sPts[1]!.y + sPts[2]!.y + sPts[3]!.y) * 0.25;
      if (cell.annotate) {
        ctx.font = `700 ${annPx}px ${MONOSPACE_STACK}`;
        ctx.fillStyle = hexLuminance(baseHex) > 0.52 ? "#090d16" : "#f8fafc";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(formatAnnotation(mc.avgVal, cell.annotate, cell.precision), cx, cy);
      }

      const xs = mc.quad.map((p) => p.x);
      const ys = mc.quad.map((p) => p.y);
      hitCandidates.push({
        id: `${mc.iy}_${mc.ix}`,
        target: {
          iy: mc.iy,
          ix: mc.ix,
          val: mc.avgVal,
          anchorX: cx,
          anchorY: cy,
          color: baseHex,
          quad: sPts,
          xRange: [Math.min(...xs), Math.max(...xs)],
          yRange: [Math.min(...ys), Math.max(...ys)],
        },
      });
    }
    ctx.restore();

    // Axis border & ticks
    ctx.save();
    ctx.strokeStyle = rgbaString(inkBase, 0.42);
    ctx.lineWidth = 1.2;
    ctx.strokeRect(axX, axY, axW, axH);

    ctx.font = `500 ${Math.round(10.5 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, inkAlpha);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    if (cell.xticklabels) {
      const xe = cell.x_edges;
      cell.xticklabels.forEach((lbl, idx) => {
        const xc =
          xe && idx + 1 < xe.length
            ? 0.5 * (xe[idx]! + xe[idx + 1]!)
            : xMin + ((idx + 0.5) / Math.max(1, cell.xticklabels!.length)) * xSpan;
        ctx.fillText(lbl, toSx(xc), axY + axH + 6 * s);
      });
    } else {
      for (const xt of xTicks) {
        ctx.fillText(formatTickNumber(xt), toSx(xt), axY + axH + 6 * s);
      }
    }

    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    if (cell.yticklabels) {
      const ye = cell.y_edges;
      cell.yticklabels.forEach((lbl, idx) => {
        const yc =
          ye && idx + 1 < ye.length
            ? 0.5 * (ye[idx]! + ye[idx + 1]!)
            : yMin + ((idx + 0.5) / Math.max(1, cell.yticklabels!.length)) * ySpan;
        ctx.fillText(lbl, axX - 7 * s, toSy(yc));
      });
    } else {
      for (const yt of yTicks) {
        ctx.fillText(formatTickNumber(yt), axX - 7 * s, toSy(yt));
      }
    }

    if (cell.xlabel) {
      ctx.font = `600 ${Math.round(11 * s)}px ${font}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillText(cell.xlabel, axX + axW * 0.5, axY + axH + 22 * s);
    }
    if (cell.ylabel) {
      ctx.save();
      ctx.translate(rect.x + 14 * s, axY + axH * 0.5);
      ctx.rotate(-Math.PI / 2);
      ctx.font = `600 ${Math.round(11 * s)}px ${font}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(cell.ylabel, 0, 0);
      ctx.restore();
    }
    ctx.restore();
  } else if (isSpherical) {
    const vp = computeSphereViewport(area);
    beginSphereClipAndBackdrop(ctx, vp, cs);
    const facets: Array<{
      zAvg: number;
      pts: Array<{ x: number; y: number }>;
      mc: MeshCellQuad;
    }> = [];
    for (const mc of meshCells) {
      const p3 = mc.quad.map((q) =>
        projectSpherePoint((q.x - xMin) / xSpan, (q.y - yMin) / ySpan, vp, cam.elev, cam.azim),
      );
      const zs = p3.map((p) => p.z);
      if (Math.max(...zs) <= 0 || Math.min(...zs) < -0.18) continue;
      const zAvg = (zs[0]! + zs[1]! + zs[2]! + zs[3]!) * 0.25;
      facets.push({ zAvg, pts: p3.map((p) => ({ x: p.x, y: p.y })), mc });
    }
    facets.sort((a, b) => a.zAvg - b.zAvg);
    for (const { zAvg, pts, mc } of facets) {
      const norm = Math.max(0, Math.min(1, (mc.avgVal - vmin) / vSpan));
      const rgb = sampleFieldColormapRgb(norm, cell.cmap);
      const col = shadeRgbHex(rgb, 0.52 + 0.48 * Math.max(0, Math.min(1, zAvg)));
      drawQuad(
        ctx,
        pts,
        rgbaString(col, cell.alpha),
        edgeCol ? rgbaString(edgeCol, 0.55) : rgbaString(col, cell.alpha),
        edgeCol ? cell.linewidth : 0.6,
      );
      const cx = (pts[0]!.x + pts[1]!.x + pts[2]!.x + pts[3]!.x) * 0.25;
      const cy = (pts[0]!.y + pts[1]!.y + pts[2]!.y + pts[3]!.y) * 0.25;
      const xs = mc.quad.map((p) => p.x);
      const ys = mc.quad.map((p) => p.y);
      hitCandidates.push({
        id: `${mc.iy}_${mc.ix}`,
        target: {
          iy: mc.iy,
          ix: mc.ix,
          val: mc.avgVal,
          anchorX: cx,
          anchorY: cy,
          color: col,
          quad: pts,
          xRange: [Math.min(...xs), Math.max(...xs)],
          yRange: [Math.min(...ys), Math.max(...ys)],
        },
      });
    }
    finishSphereGraticuleAndRim(ctx, vp, cam.elev, cam.azim, cell.grid, cs);
  } else {
    // 3D orthographic view
    const floorPts = [
      proj3d(-0.5, -0.5, 0),
      proj3d(0.5, -0.5, 0),
      proj3d(0.5, 0.5, 0),
      proj3d(-0.5, 0.5, 0),
    ];
    drawQuad(
      ctx,
      floorPts,
      rgbaString("#090d16", cs.no_bg ? 0.16 : 0.44),
      rgbaString(inkBase, 0.36),
      1,
    );

    const phi = ((cam.azim + 90) * Math.PI) / 180;
    const sinP = Math.sin(phi);
    const cosP = Math.cos(phi);
    const ordered = meshCells
      .map((mc) => {
        const us = mc.quad.map((p) => (p.x - xMin) / xSpan - 0.5);
        const vs = mc.quad.map((p) => (p.y - yMin) / ySpan - 0.5);
        const depth =
          (us[0]! + us[1]! + us[2]! + us[3]!) * 0.25 * sinP +
          (vs[0]! + vs[1]! + vs[2]! + vs[3]!) * 0.25 * cosP;
        return { mc, us, vs, depth };
      })
      .sort((a, b) => b.depth - a.depth);

    const isRect = cell.mesh_type === "rectilinear";
    const wU: [number, number] = sinP >= 0 ? [3, 0] : [1, 2];
    const wV: [number, number] = cosP >= 0 ? [0, 1] : [2, 3];
    for (const { mc, us, vs } of ordered) {
      const norm = Math.max(0, Math.min(1, (mc.avgVal - vmin) / vSpan));
      const rgb = sampleFieldColormapRgb(norm, cell.cmap);
      const topPts = [0, 1, 2, 3].map((k) => proj3d(us[k]!, vs[k]!, norm));
      if (isRect) {
        const botPts = [0, 1, 2, 3].map((k) => proj3d(us[k]!, vs[k]!, 0));
        drawQuad(
          ctx,
          [botPts[wU[0]]!, botPts[wU[1]]!, topPts[wU[1]]!, topPts[wU[0]]!],
          rgbaString(shadeRgbHex(rgb, 0.72), cell.alpha),
          rgbaString("#090d16", 0.35),
          0.6,
        );
        drawQuad(
          ctx,
          [botPts[wV[0]]!, botPts[wV[1]]!, topPts[wV[1]]!, topPts[wV[0]]!],
          rgbaString(shadeRgbHex(rgb, 0.56), cell.alpha),
          rgbaString("#090d16", 0.35),
          0.6,
        );
      }
      const topCol = shadeRgbHex(rgb, 1.04);
      drawQuad(
        ctx,
        topPts,
        rgbaString(topCol, cell.alpha),
        rgbaString(edgeCol ?? "#0f172a", edgeCol ? 0.7 : 0.22),
        0.7,
      );
      const cx = (topPts[0]!.x + topPts[1]!.x + topPts[2]!.x + topPts[3]!.x) * 0.25;
      const cy = (topPts[0]!.y + topPts[1]!.y + topPts[2]!.y + topPts[3]!.y) * 0.25;
      const xs = mc.quad.map((p) => p.x);
      const ys = mc.quad.map((p) => p.y);
      hitCandidates.push({
        id: `${mc.iy}_${mc.ix}`,
        target: {
          iy: mc.iy,
          ix: mc.ix,
          val: mc.avgVal,
          anchorX: cx,
          anchorY: cy,
          color: topCol,
          quad: topPts,
          xRange: [Math.min(...xs), Math.max(...xs)],
          yRange: [Math.min(...ys), Math.max(...ys)],
        },
      });
    }
  }

  // Colorbar
  if (cell.colorbar) {
    renderField2DColorbar(
      ctx,
      area,
      vmin,
      vmax,
      zTicks,
      cell.cmap,
      cell.colorbar_label || cell.zlabel,
      cs,
      s,
    );
  }

  // Sticky hover highlight & tooltip
  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }
  const byId = new Map(hitCandidates.map((h) => [h.id, h.target]));
  const activeHit = resolveStickyHoverTarget<string, ColormeshHoverTarget>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      for (let i = hitCandidates.length - 1; i >= 0; i--) {
        const cand = hitCandidates[i]!;
        if (pointInConvexQuad(wx, wy, cand.target.quad)) {
          return cand;
        }
      }
      return null;
    },
    (id) => byId.get(id) ?? null,
  );

  if (activeHit) {
    ctx.save();
    drawQuad(ctx, activeHit.quad, "rgba(255,255,255,0.12)", "#ffffff", 1.8);
    ctx.restore();

    const xLabel = cell.xticklabels?.[activeHit.ix]
      ?? `[${formatTickNumber(activeHit.xRange[0])}, ${formatTickNumber(activeHit.xRange[1])}]`;
    const yLabel = cell.yticklabels?.[activeHit.iy]
      ?? `[${formatTickNumber(activeHit.yRange[0])}, ${formatTickNumber(activeHit.yRange[1])}]`;
    const valStr = `${formatNumberValue(activeHit.val, cell.precision)}${cell.unit}`;
    renderKeyValueTooltip(ctx, rect, {
      anchorX: activeHit.anchorX,
      anchorY: activeHit.anchorY,
      accentColor: activeHit.color,
      title: `Cell (${activeHit.iy}, ${activeHit.ix})`,
      rows: [
        [cell.zlabel || "Value", valStr],
        [cell.xlabel || "X", xLabel],
        [cell.ylabel || "Y", yLabel],
      ],
      highlightRowIndex: 0,
      font,
      alpha: 0.96,
    });
  }
}
