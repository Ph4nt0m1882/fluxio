import type { GridRect } from "../layout";
import type { SpecgramCellSpec } from "../protocol";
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
  getField2DCameraState,
  isCameraEffectively3D,
  projectFieldPoint3D,
  renderField2DColorbar,
  renderField2DToggleBadge,
  sampleFieldColormap,
  stepField2DCamera,
} from "./field2d";
import { shadeHexColor } from "./space3d";

interface SpecgramScrollState {
  offsetSec: number;
  windowSec: number;
  totalStart: number;
  totalEnd: number;
  plotW: number;
  trackRect: { x: number; y: number; width: number; height: number } | null;
  thumbRect: { x: number; y: number; width: number; height: number } | null;
}

const specgramScrollRegistry = new Map<string, SpecgramScrollState>();

function getSpecgramScrollState(cell: SpecgramCellSpec, playing: boolean): SpecgramScrollState {
  const totalStart = cell.x_domain[0];
  const totalEnd = cell.x_domain[1] > totalStart ? cell.x_domain[1] : totalStart + 1;
  const totalDur = totalEnd - totalStart;
  const reqWin =
    cell.window_sec !== null && cell.window_sec > 0 && cell.window_sec < totalDur - 1e-6
      ? cell.window_sec
      : totalDur;

  let st = specgramScrollRegistry.get(cell.id);
  if (!st) {
    st = {
      offsetSec: playing && cell.dynamic ? Math.max(totalStart, totalEnd - reqWin) : totalStart,
      windowSec: reqWin,
      totalStart,
      totalEnd,
      plotW: 300,
      trackRect: null,
      thumbRect: null,
    };
    specgramScrollRegistry.set(cell.id, st);
  } else {
    const grew = totalEnd > st.totalEnd + 1e-4;
    st.totalStart = totalStart;
    st.totalEnd = totalEnd;
    if (cell.window_sec !== null && cell.window_sec > 0) {
      st.windowSec = Math.min(totalDur, cell.window_sec);
    } else if (st.windowSec > totalDur) {
      st.windowSec = totalDur;
    }
    const maxOff = Math.max(totalStart, totalEnd - st.windowSec);
    // Auto-follow the right edge while a live cumulative recording is actively growing
    if (playing && cell.dynamic && grew) {
      st.offsetSec = maxOff;
    } else {
      st.offsetSec = Math.max(totalStart, Math.min(maxOff, st.offsetSec));
    }
  }
  return st;
}

export function isSpecgramScrollable(cellId: string): boolean {
  const st = specgramScrollRegistry.get(cellId);
  return Boolean(st && st.windowSec < st.totalEnd - st.totalStart - 1e-6);
}

export function hitTestSpecgramScrollbar(
  wx: number,
  wy: number,
): { cellId: string; part: "thumb" | "track" } | null {
  for (const [cellId, st] of specgramScrollRegistry.entries()) {
    const tr = st.trackRect;
    if (!tr) continue;
    const padY = 4;
    if (wx >= tr.x && wx <= tr.x + tr.width && wy >= tr.y - padY && wy <= tr.y + tr.height + padY) {
      const th = st.thumbRect;
      const onThumb = Boolean(th && wx >= th.x && wx <= th.x + th.width);
      return { cellId, part: onThumb ? "thumb" : "track" };
    }
  }
  return null;
}

export function seekSpecgramScrollbar(cellId: string, wx: number): boolean {
  const st = specgramScrollRegistry.get(cellId);
  if (!st || !st.trackRect) return false;
  const totalDur = st.totalEnd - st.totalStart;
  if (st.windowSec >= totalDur - 1e-6) return false;
  const frac = Math.max(0, Math.min(1, (wx - st.trackRect.x) / Math.max(1, st.trackRect.width)));
  const maxOff = st.totalEnd - st.windowSec;
  st.offsetSec = Math.max(st.totalStart, Math.min(maxOff, st.totalStart + frac * totalDur - 0.5 * st.windowSec));
  return true;
}

export function scrollSpecgramByPx(cellId: string, dxPx: number, fromScrollbar: boolean): boolean {
  const st = specgramScrollRegistry.get(cellId);
  if (!st) return false;
  const totalDur = st.totalEnd - st.totalStart;
  if (st.windowSec >= totalDur - 1e-6) return false;
  const maxOff = st.totalEnd - st.windowSec;
  const dSec = fromScrollbar
    ? (dxPx / Math.max(1, st.trackRect?.width ?? st.plotW)) * totalDur
    : -(dxPx / Math.max(1, st.plotW)) * st.windowSec;
  st.offsetSec = Math.max(st.totalStart, Math.min(maxOff, st.offsetSec + dSec));
  return true;
}

export function scrollSpecgramByWheel(cellId: string, delta: number): boolean {
  const st = specgramScrollRegistry.get(cellId);
  if (!st) return false;
  const totalDur = st.totalEnd - st.totalStart;
  if (st.windowSec >= totalDur - 1e-6) return false;
  const maxOff = st.totalEnd - st.windowSec;
  const step = Math.sign(delta) * st.windowSec * 0.14;
  st.offsetSec = Math.max(st.totalStart, Math.min(maxOff, st.offsetSec + step));
  return true;
}

export function renderSpecgramChart(
  ctx: CanvasRenderingContext2D,
  cell: SpecgramCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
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

  const cam = getField2DCameraState(
    cell.id,
    cell.view,
    cell.elev,
    cell.azim,
    cell.allow_3d,
    false,
  );
  stepField2DCamera(cam);
  const in3D = isCameraEffectively3D(cam);

  const scrollSt = getSpecgramScrollState(cell, playing);
  const canScroll = !in3D && scrollSt.windowSec < scrollSt.totalEnd - scrollSt.totalStart - 1e-6;
  const hasCbar = Boolean(cell.colorbar);
  const padL = Math.round((in3D ? 22 : 52) * fscale);
  const padR = Math.round((hasCbar ? 62 : 18) * fscale);
  const titleText = cell.label || "";
  const hasHeader = titleText.length > 0 || cell.allow_3d;
  const padT = Math.round((hasHeader ? 38 : 16) * fscale);
  const scrollReserve = canScroll ? Math.round(16 * fscale) : 0;
  const padB = Math.round((in3D ? 20 : cell.xlabel ? 36 : 26) * fscale) + scrollReserve;

  let titleW = 0;
  if (titleText.length > 0) {
    ctx.save();
    ctx.font = `700 ${Math.round(13 * fscale)}px ${fontFam}`;
    ctx.fillStyle = rgbaString(inkHex, isRev ? 0.96 : 0.95);
    ctx.textBaseline = "top";
    ctx.textAlign = "left";
    const fit = truncateCanvasText(
      ctx,
      titleText,
      Math.max(40, width - padL - padR - (cell.allow_3d ? 54 * fscale : 0)),
    );
    titleW = ctx.measureText(fit).width;
    ctx.fillText(fit, x + Math.round(16 * fscale), y + Math.round(11 * fscale));
    ctx.restore();
  }
  if (cell.allow_3d) {
    const badgeX = x + Math.round(16 * fscale) + (titleW > 0 ? titleW + 10 * fscale : 0);
    renderField2DToggleBadge(ctx, cam, badgeX, y + Math.round(10 * fscale), fscale, cs, pointerWorld);
  }

  const axX = x + padL;
  const axY = y + padT;
  const axW = Math.max(24, width - padL - padR);
  const axH = Math.max(24, height - padT - padB);
  scrollSt.plotW = axW;

  const fullXMin = cell.x_domain[0];
  const fullXMax = cell.x_domain[1] > fullXMin ? cell.x_domain[1] : fullXMin + 1;
  const fullDur = fullXMax - fullXMin;
  const xMin = canScroll ? scrollSt.offsetSec : fullXMin;
  const xMax = canScroll ? Math.min(fullXMax, scrollSt.offsetSec + scrollSt.windowSec) : fullXMax;
  const yMin = cell.y_domain[0];
  const yMax = cell.y_domain[1] > yMin ? cell.y_domain[1] : yMin + 1;
  const vmin = cell.vmin ?? -80;
  const vmax = cell.vmax !== null && cell.vmax > vmin ? cell.vmax : vmin + 1;
  const vSpan = vmax - vmin;
  const nrows = cell.values.length;
  const ncols = nrows > 0 ? (cell.values[0]?.length ?? 0) : 0;

  if (in3D) {
    const area = { x: axX, y: axY, width: axW, height: axH };
    const proj3 = (u: number, v: number, hn: number) =>
      projectFieldPoint3D(u, v, hn, area, cam.elev, cam.azim, cell.zscale);

    ctx.save();
    const fl = [proj3(-0.5, -0.5, 0), proj3(0.5, -0.5, 0), proj3(0.5, 0.5, 0), proj3(-0.5, 0.5, 0)];
    ctx.fillStyle = rgbaString(mutedHex, 0.06);
    ctx.strokeStyle = rgbaString(mutedHex, 0.28);
    ctx.lineWidth = 1;
    ctx.beginPath();
    ctx.moveTo(fl[0]!.x, fl[0]!.y);
    for (let k = 1; k < 4; k++) ctx.lineTo(fl[k]!.x, fl[k]!.y);
    ctx.closePath();
    ctx.fill();
    ctx.stroke();

    if (nrows >= 2 && ncols >= 2) {
      const rStep = Math.max(1, Math.floor(nrows / 28));
      const cStep = Math.max(1, Math.floor(ncols / 36));
      const rs: number[] = [];
      for (let r = 0; r < nrows; r += rStep) rs.push(r);
      if (rs[rs.length - 1] !== nrows - 1) rs.push(nrows - 1);
      const csI: number[] = [];
      for (let c = 0; c < ncols; c += cStep) csI.push(c);
      if (csI[csI.length - 1] !== ncols - 1) csI.push(ncols - 1);

      const phiR = ((cam.azim + 90) * Math.PI) / 180;
      const cosP = Math.cos(phiR);
      const sinP = Math.sin(phiR);
      const quads: Array<{ d: number; pts: Array<{ x: number; y: number }>; col: string }> = [];

      for (let ii = 0; ii < rs.length - 1; ii++) {
        const r0 = rs[ii]!;
        const r1 = rs[ii + 1]!;
        const v0 = r0 / (nrows - 1) - 0.5;
        const v1 = r1 / (nrows - 1) - 0.5;
        for (let jj = 0; jj < csI.length - 1; jj++) {
          const c0 = csI[jj]!;
          const c1 = csI[jj + 1]!;
          const u0 = c0 / (ncols - 1) - 0.5;
          const u1 = c1 / (ncols - 1) - 0.5;
          const h00 = Math.max(0, Math.min(1, ((cell.values[r0]?.[c0] ?? vmin) - vmin) / vSpan));
          const h10 = Math.max(0, Math.min(1, ((cell.values[r0]?.[c1] ?? vmin) - vmin) / vSpan));
          const h11 = Math.max(0, Math.min(1, ((cell.values[r1]?.[c1] ?? vmin) - vmin) / vSpan));
          const h01 = Math.max(0, Math.min(1, ((cell.values[r1]?.[c0] ?? vmin) - vmin) / vSpan));
          const hm = 0.25 * (h00 + h10 + h11 + h01);
          const um = 0.5 * (u0 + u1);
          const vm = 0.5 * (v0 + v1);
          quads.push({
            d: -(um * sinP + vm * cosP),
            pts: [proj3(u0, v0, h00), proj3(u1, v0, h10), proj3(u1, v1, h11), proj3(u0, v1, h01)],
            col: sampleFieldColormap(hm, cell.cmap),
          });
        }
      }
      quads.sort((a, b) => a.d - b.d);
      ctx.lineWidth = 0.6;
      for (const q of quads) {
        ctx.fillStyle = rgbaString(q.col, 0.94);
        ctx.strokeStyle = rgbaString(shadeHexColor(q.col, 0.72), 0.65);
        ctx.beginPath();
        ctx.moveTo(q.pts[0]!.x, q.pts[0]!.y);
        for (let k = 1; k < 4; k++) ctx.lineTo(q.pts[k]!.x, q.pts[k]!.y);
        ctx.closePath();
        ctx.fill();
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
        cell.colorbar_label || "dB",
        cs,
        fscale,
      );
    }
    clearStickyHoverTarget(cell.id);
    return;
  }

  // 2D Spectrogram Heatmap (only visible columns [cStart..cEnd] for 60 FPS scrolling)
  const cStart =
    ncols > 0
      ? Math.max(0, Math.floor(((xMin - fullXMin) / fullDur) * ncols) - 1)
      : 0;
  const cEnd =
    ncols > 0
      ? Math.min(ncols, Math.ceil(((xMax - fullXMin) / fullDur) * ncols) + 1)
      : 0;
  const visSpan = Math.max(1e-9, xMax - xMin);

  ctx.save();
  ctx.beginPath();
  ctx.rect(axX, axY, axW, axH);
  ctx.clip();
  if (nrows > 0 && ncols > 0) {
    const colDt = fullDur / ncols;
    const cw = (colDt / visSpan) * axW;
    const ch = axH / nrows;
    for (let r = 0; r < nrows; r++) {
      const row = cell.values[r];
      if (!row) continue;
      const py = axY + axH - (r + 1) * ch;
      for (let c = cStart; c < cEnd; c++) {
        const val = row[c];
        if (val === undefined) continue;
        const colT0 = fullXMin + c * colDt;
        const px = axX + ((colT0 - xMin) / visSpan) * axW;
        const norm = Math.max(0, Math.min(1, (val - vmin) / vSpan));
        ctx.fillStyle = sampleFieldColormap(norm, cell.cmap);
        ctx.fillRect(px, py, cw + 0.6, ch + 0.6);
      }
    }
  }
  ctx.restore();

  ctx.save();
  ctx.strokeStyle = rgbaString(mutedHex, isRev ? 0.35 : 0.28);
  ctx.lineWidth = 1;
  ctx.strokeRect(axX + 0.5, axY + 0.5, axW - 1, axH - 1);

  const xTicks = computeAxisTicks(xMin, xMax, 5);
  const yTicks = computeAxisTicks(yMin, yMax, 5);
  const tickFs = Math.max(8.5, Math.round(9.5 * fscale));
  ctx.font = `500 ${tickFs}px ${fontFam}`;
  ctx.fillStyle = rgbaString(mutedHex, isRev ? 0.85 : 0.78);

  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (const xt of xTicks) {
    if (xt < xMin - 1e-6 || xt > xMax + 1e-6) continue;
    const px = axX + ((xt - xMin) / (xMax - xMin)) * axW;
    ctx.fillText(formatTickNumber(xt), px, axY + axH + 4);
  }
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (const yt of yTicks) {
    if (yt < yMin - 1e-6 || yt > yMax + 1e-6) continue;
    const py = axY + axH - ((yt - yMin) / (yMax - yMin)) * axH;
    ctx.fillText(formatTickNumber(yt), axX - 6, py);
  }

  if (cell.xlabel) {
    ctx.textAlign = "center";
    ctx.textBaseline = "bottom";
    ctx.fillStyle = rgbaString(txtHex, 0.76);
    ctx.fillText(cell.xlabel, axX + axW / 2, y + height - scrollReserve - 4);
  }
  if (canScroll) {
    const trH = Math.max(6, Math.round(7 * fscale));
    const trY = y + height - trH - Math.round(6 * fscale);
    scrollSt.trackRect = { x: axX, y: trY, width: axW, height: trH };
    const fracStart = (xMin - fullXMin) / fullDur;
    const fracLen = Math.max(0.06, (xMax - xMin) / fullDur);
    const thX = axX + fracStart * axW;
    const thW = Math.min(axW - (thX - axX), fracLen * axW);
    scrollSt.thumbRect = { x: thX, y: trY, width: thW, height: trH };

    ctx.fillStyle = rgbaString(mutedHex, 0.22);
    ctx.beginPath();
    ctx.roundRect(axX, trY, axW, trH, trH / 2);
    ctx.fill();
    ctx.fillStyle = rgbaString(inkHex, 0.78);
    ctx.beginPath();
    ctx.roundRect(thX, trY, thW, trH, trH / 2);
    ctx.fill();
  } else {
    scrollSt.trackRect = null;
    scrollSt.thumbRect = null;
  }
  if (cell.ylabel) {
    ctx.save();
    ctx.translate(x + 12, axY + axH / 2);
    ctx.rotate(-Math.PI / 2);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillStyle = rgbaString(txtHex, 0.76);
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
      cell.colorbar_label || "dB",
      cs,
      fscale,
    );
  }

  if (!pointerWorld || nrows === 0 || ncols === 0) {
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

  const uVis = Math.max(0, Math.min(0.9999, (pointerWorld.x - axX) / axW));
  const tCursor = xMin + uVis * visSpan;
  const uFull = Math.max(0, Math.min(0.9999, (tCursor - fullXMin) / fullDur));
  const v = Math.max(0, Math.min(0.9999, (axY + axH - pointerWorld.y) / axH));
  const ci = Math.floor(uFull * ncols);
  const ri = Math.floor(v * nrows);
  const val = cell.values[ri]?.[ci];
  const tVal = cell.x[ci] ?? tCursor;
  const fVal = cell.y[ri] ?? yMin + v * (yMax - yMin);

  const hit = resolveStickyHoverTarget<string, { tVal: number; fVal: number; val: number }>(
    cell.id,
    pointerWorld,
    () =>
      val !== undefined
        ? { id: `${ri}_${ci}`, target: { tVal, fVal, val } }
        : null,
    () => (val !== undefined ? { tVal, fVal, val } : null),
  );
  if (!hit) return;

  ctx.save();
  ctx.strokeStyle = rgbaString("#ffffff", 0.45);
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
    title: cell.label || `Specgram (${cell.mode})`,
    rows: [
      [cell.colorbar_label || "Level", `${formatTickNumber(hit.val)}${cell.scale === "db" ? " dB" : ""}`],
      [cell.xlabel || "Time", `${formatTickNumber(hit.tVal)} s`],
      [cell.ylabel || "Freq", `${formatTickNumber(hit.fVal)} Hz`],
    ],
    highlightRowIndex: 0,
    font: fontFam,
    alpha: 0.96,
  });
}
