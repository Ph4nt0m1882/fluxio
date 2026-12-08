import { worldToScreen, type GridRect, type Viewport } from "../layout";
import {
  formatNumberValue,
  type CellSpec,
  type ImageCellSpec,
  type ImageLoupeSpec,
} from "../protocol";
import { MONOSPACE_STACK, rgbaString, type ResolvedCellStyle } from "../themes";
import {
  computeAxisTicks,
  formatTickNumber,
  renderKeyValueTooltip,
  truncateCanvasText,
  type PlotArea,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
  renderTuiHeaderAndBadge,
} from "./base";
import {
  beginSphereClipAndBackdrop,
  computeSphereViewport,
  finishSphereGraticuleAndRim,
  getField2DCameraState,
  isCameraEffectively3D,
  projectFieldPoint3D,
  renderField2DColorbar,
  renderField2DToggleBadge,
  sampleFieldColormapRgb,
  shadeRgbHex,
  stepField2DCamera,
  unprojectSpherePoint,
} from "./field2d";

interface DecodedImageEntry {
  img: HTMLImageElement;
  pixels: Uint8ClampedArray | null;
  width: number;
  height: number;
}

export interface ImageRenderedLayout {
  imgRect: PlotArea;
  imgWidth: number;
  imgHeight: number;
  hasCompare: boolean;
  comparePos: number;
}

const decodedImageCache = new Map<string, DecodedImageEntry>();
const pendingListeners = new Map<string, Set<() => void>>();
const imageLayoutRegistry = new Map<string, ImageRenderedLayout>();

function extractImagePixels(img: HTMLImageElement): Uint8ClampedArray | null {
  if (typeof document === "undefined") return null;
  const w = img.naturalWidth || img.width;
  const h = img.naturalHeight || img.height;
  if (w <= 0 || h <= 0 || w * h > 4_200_000) return null;
  try {
    const off = document.createElement("canvas");
    off.width = w;
    off.height = h;
    const octx = off.getContext("2d");
    if (!octx) return null;
    octx.drawImage(img, 0, 0, w, h);
    return octx.getImageData(0, 0, w, h).data;
  } catch {
    return null;
  }
}

export function getDecodedImage(
  dataUrl: string,
  onReady?: () => void,
): DecodedImageEntry | null {
  if (!dataUrl || typeof Image === "undefined") return null;
  const existing = decodedImageCache.get(dataUrl);
  if (existing) {
    if (!existing.img.complete && onReady) {
      let set = pendingListeners.get(dataUrl);
      if (!set) {
        set = new Set();
        pendingListeners.set(dataUrl, set);
      }
      set.add(onReady);
    }
    return existing;
  }

  const img = new Image();
  const entry: DecodedImageEntry = {
    img,
    pixels: null,
    width: 0,
    height: 0,
  };
  decodedImageCache.set(dataUrl, entry);

  if (onReady) {
    pendingListeners.set(dataUrl, new Set([onReady]));
  }

  img.onload = () => {
    entry.width = img.naturalWidth || img.width;
    entry.height = img.naturalHeight || img.height;
    entry.pixels = extractImagePixels(img);
    const listeners = pendingListeners.get(dataUrl);
    pendingListeners.delete(dataUrl);
    if (listeners) {
      for (const cb of listeners) cb();
    }
  };
  img.src = dataUrl;
  if (img.complete && (img.naturalWidth > 0 || img.width > 0)) {
    entry.width = img.naturalWidth || img.width;
    entry.height = img.naturalHeight || img.height;
    entry.pixels = extractImagePixels(img);
  }
  return entry;
}

export function preloadCellImages(cells: CellSpec[], onReady: () => void): void {
  for (const c of cells) {
    if (c.kind === "image") {
      if (c.data_url) getDecodedImage(c.data_url, onReady);
      if (c.compare_data_url) getDecodedImage(c.compare_data_url, onReady);
    }
  }
}

export function computeFittedImageRect(
  area: PlotArea,
  imgWidth: number,
  imgHeight: number,
  aspect: "equal" | "auto",
): PlotArea {
  if (aspect === "auto" || imgWidth <= 0 || imgHeight <= 0) {
    return { ...area };
  }
  const scale = Math.min(area.width / imgWidth, area.height / imgHeight);
  const dw = imgWidth * scale;
  const dh = imgHeight * scale;
  return {
    x: area.x + (area.width - dw) * 0.5,
    y: area.y + (area.height - dh) * 0.5,
    width: dw,
    height: dh,
  };
}

export interface LoupeScreenGeometry {
  srcCx: number;
  srcCy: number;
  rSrc: number;
  lensCx: number;
  lensCy: number;
  rLens: number;
  imgX: number;
  imgY: number;
  sizeImg: number;
  zoom: number;
}

export function resolveLoupeScreenGeometry(
  lp: ImageLoupeSpec,
  imgRect: PlotArea,
  imgWidth: number,
  imgHeight: number,
  overrideImgPos?: { x: number; y: number },
): LoupeScreenGeometry {
  const pxSx = imgRect.width / Math.max(1, imgWidth);
  const pxSy = imgRect.height / Math.max(1, imgHeight);
  const pxS = Math.min(pxSx, pxSy);

  const rawImgX = overrideImgPos ? overrideImgPos.x : lp.x;
  const rawImgY = overrideImgPos ? overrideImgPos.y : lp.y;
  const imgX = Math.max(0, Math.min(imgWidth, rawImgX));
  const imgY = Math.max(0, Math.min(imgHeight, rawImgY));
  const minDim = Math.max(2, Math.min(imgWidth, imgHeight));
  const sizeImg = Math.max(2, Math.min(minDim, lp.size));
  const zoom = Math.max(1, lp.zoom);

  const srcCx = imgRect.x + imgX * pxSx;
  const srcCy = imgRect.y + imgY * pxSy;
  let rSrc = Math.max(3, sizeImg * 0.5 * pxS);
  let rLens = Math.max(10, rSrc * zoom);
  const maxR = Math.min(imgRect.width, imgRect.height) * 0.35;
  let effSizeImg = sizeImg;
  if (rLens > maxR && maxR > 8) {
    rLens = maxR;
    rSrc = Math.max(3, rLens / zoom);
    effSizeImg = Math.max(2, Math.min(minDim, (2 * rSrc) / Math.max(1e-6, pxS)));
  }

  let lensCx = srcCx;
  let lensCy = srcCy;
  const margin = Math.max(8, rLens * 0.14);
  if (lp.mode === "fixed" && lp.inset !== null) {
    if (lp.inset === "top-right") {
      lensCx = imgRect.x + imgRect.width - rLens - margin;
      lensCy = imgRect.y + rLens + margin;
    } else if (lp.inset === "top-left") {
      lensCx = imgRect.x + rLens + margin;
      lensCy = imgRect.y + rLens + margin;
    } else if (lp.inset === "bottom-right") {
      lensCx = imgRect.x + imgRect.width - rLens - margin;
      lensCy = imgRect.y + imgRect.height - rLens - margin;
    } else if (lp.inset === "bottom-left") {
      lensCx = imgRect.x + rLens + margin;
      lensCy = imgRect.y + imgRect.height - rLens - margin;
    } else if (Array.isArray(lp.inset)) {
      lensCx = imgRect.x + lp.inset[0] * pxSx;
      lensCy = imgRect.y + lp.inset[1] * pxSy;
    }
  }

  return {
    srcCx,
    srcCy,
    rSrc,
    lensCx,
    lensCy,
    rLens,
    imgX,
    imgY,
    sizeImg: effSizeImg,
    zoom,
  };
}

export function computeExternalCircleTangents(
  x0: number,
  y0: number,
  r0: number,
  x1: number,
  y1: number,
  r1: number,
): Array<[{ x: number; y: number }, { x: number; y: number }]> {
  const dx = x1 - x0;
  const dy = y1 - y0;
  const d = Math.hypot(dx, dy);
  if (d <= Math.abs(r1 - r0) + 1.5) return [];
  const theta = Math.atan2(dy, dx);
  const cosA = Math.max(-1, Math.min(1, (r0 - r1) / d));
  const alpha = Math.acos(cosA);
  const out: Array<[{ x: number; y: number }, { x: number; y: number }]> = [];
  for (const sign of [1, -1]) {
    const beta = theta + sign * alpha;
    const cb = Math.cos(beta);
    const sb = Math.sin(beta);
    out.push([
      { x: x0 + r0 * cb, y: y0 + r0 * sb },
      { x: x1 + r1 * cb, y: y1 + r1 * sb },
    ]);
  }
  return out;
}

function rgbToHex(r: number, g: number, b: number): string {
  const h = (n: number): string =>
    Math.max(0, Math.min(255, Math.round(n)))
      .toString(16)
      .padStart(2, "0");
  return `#${h(r)}${h(g)}${h(b)}`;
}

function drawOpticalLoupe(
  ctx: CanvasRenderingContext2D,
  geom: LoupeScreenGeometry,
  lp: ImageLoupeSpec,
  mainImg: HTMLImageElement | null,
  compImg: HTMLImageElement | null,
  comparePos: number | null,
  imgWidth: number,
  imgHeight: number,
  interpolation: "nearest" | "bilinear",
  accentColor: string,
  s: number,
  badgeText?: string,
): void {
  const { srcCx, srcCy, rSrc, lensCx, lensCy, rLens, imgX, imgY, sizeImg, zoom } = geom;
  const rimHex = lp.color ?? accentColor;

  ctx.save();

  // 1. Offset source ring + exact external tangent leader lines
  if (Math.hypot(lensCx - srcCx, lensCy - srcCy) > 2.5) {
    const tangents = computeExternalCircleTangents(srcCx, srcCy, rSrc, lensCx, lensCy, rLens);
    ctx.strokeStyle = rgbaString(rimHex, 0.82);
    ctx.lineWidth = Math.max(1.2, 1.5 * s);
    for (const [p0, p1] of tangents) {
      ctx.beginPath();
      ctx.moveTo(p0.x, p0.y);
      ctx.lineTo(p1.x, p1.y);
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.arc(srcCx, srcCy, rSrc, 0, Math.PI * 2);
    ctx.strokeStyle = rimHex;
    ctx.lineWidth = Math.max(1.5, 1.9 * s);
    ctx.stroke();
  }

  // 2. Soft drop shadow behind lens
  ctx.save();
  ctx.shadowColor = "rgba(2, 6, 23, 0.58)";
  ctx.shadowBlur = 14 * s;
  ctx.shadowOffsetY = 3 * s;
  ctx.beginPath();
  ctx.arc(lensCx, lensCy, rLens, 0, Math.PI * 2);
  ctx.fillStyle = "#0b1120";
  ctx.fill();
  ctx.restore();

  // 3. Circular clip & magnified drawImage
  ctx.save();
  ctx.beginPath();
  ctx.arc(lensCx, lensCy, rLens, 0, Math.PI * 2);
  ctx.clip();

  ctx.fillStyle = "#0b1120";
  ctx.fillRect(lensCx - rLens, lensCy - rLens, rLens * 2, rLens * 2);

  const sizeEff = Math.min(sizeImg, Math.max(2, Math.min(imgWidth, imgHeight)));
  const halfW = sizeEff * 0.5;
  const sampCx =
    imgWidth > sizeEff
      ? Math.max(halfW, Math.min(imgWidth - halfW, imgX))
      : imgWidth * 0.5;
  const sampCy =
    imgHeight > sizeEff
      ? Math.max(halfW, Math.min(imgHeight - halfW, imgY))
      : imgHeight * 0.5;
  const scale = (2 * rLens) / sizeEff;
  const drawX = lensCx - sampCx * scale;
  const drawY = lensCy - sampCy * scale;
  const drawW = imgWidth * scale;
  const drawH = imgHeight * scale;

  ctx.imageSmoothingEnabled = interpolation !== "nearest";

  if (mainImg && mainImg.complete && (mainImg.naturalWidth > 0 || mainImg.width > 0)) {
    if (
      compImg &&
      compImg.complete &&
      (compImg.naturalWidth > 0 || compImg.width > 0) &&
      comparePos !== null
    ) {
      ctx.drawImage(compImg, drawX, drawY, drawW, drawH);
      const splitWorldX = drawX + drawW * comparePos;
      ctx.save();
      ctx.beginPath();
      ctx.rect(lensCx - rLens, lensCy - rLens, Math.max(0, splitWorldX - (lensCx - rLens)), rLens * 2);
      ctx.clip();
      ctx.drawImage(mainImg, drawX, drawY, drawW, drawH);
      ctx.restore();
      if (splitWorldX >= lensCx - rLens && splitWorldX <= lensCx + rLens) {
        ctx.beginPath();
        ctx.moveTo(splitWorldX, lensCy - rLens);
        ctx.lineTo(splitWorldX, lensCy + rLens);
        ctx.strokeStyle = "rgba(255, 255, 255, 0.85)";
        ctx.lineWidth = 1.5;
        ctx.stroke();
      }
    } else {
      ctx.drawImage(mainImg, drawX, drawY, drawW, drawH);
    }
  }

  // 4. Fine pixel grid inside loupe at high nearest zoom
  if (interpolation === "nearest" && lp.pixel_grid && scale >= 6.5) {
    const x0Img = Math.max(0, Math.floor(sampCx - halfW));
    const x1Img = Math.min(imgWidth, Math.ceil(sampCx + halfW));
    const y0Img = Math.max(0, Math.floor(sampCy - halfW));
    const y1Img = Math.min(imgHeight, Math.ceil(sampCy + halfW));

    ctx.beginPath();
    for (let gx = x0Img; gx <= x1Img; gx++) {
      const sx = drawX + gx * scale;
      ctx.moveTo(sx, lensCy - rLens);
      ctx.lineTo(sx, lensCy + rLens);
    }
    for (let gy = y0Img; gy <= y1Img; gy++) {
      const sy = drawY + gy * scale;
      ctx.moveTo(lensCx - rLens, sy);
      ctx.lineTo(lensCx + rLens, sy);
    }
    ctx.strokeStyle = "rgba(255, 255, 255, 0.16)";
    ctx.lineWidth = 1;
    ctx.stroke();

    // Highlight exact center pixel box
    const cpx = Math.floor(imgX);
    const cpy = Math.floor(imgY);
    if (cpx >= 0 && cpx < imgWidth && cpy >= 0 && cpy < imgHeight) {
      ctx.strokeStyle = rgbaString(rimHex, 0.85);
      ctx.lineWidth = 1.3;
      ctx.strokeRect(drawX + cpx * scale, drawY + cpy * scale, scale, scale);
    }
  } else {
    // Subtle center reticle when smooth/low-zoom
    const ch = 5 * s;
    ctx.beginPath();
    ctx.moveTo(lensCx - ch, lensCy);
    ctx.lineTo(lensCx + ch, lensCy);
    ctx.moveTo(lensCx, lensCy - ch);
    ctx.lineTo(lensCx, lensCy + ch);
    ctx.strokeStyle = "rgba(255, 255, 255, 0.55)";
    ctx.lineWidth = 1.1;
    ctx.stroke();
  }

  ctx.restore();

  // 5. Crisp dual glass rim
  ctx.beginPath();
  ctx.arc(lensCx, lensCy, rLens, 0, Math.PI * 2);
  ctx.strokeStyle = "rgba(255, 255, 255, 0.9)";
  ctx.lineWidth = Math.max(1.8, 2.3 * s);
  ctx.stroke();

  ctx.beginPath();
  ctx.arc(lensCx, lensCy, rLens + 1.4 * s, 0, Math.PI * 2);
  ctx.strokeStyle = rgbaString(rimHex, 0.95);
  ctx.lineWidth = Math.max(1.2, 1.6 * s);
  ctx.stroke();

  // 6. Bottom-of-lens pill badge (`×zoom` or live pixel HUD)
  const pillLabel = badgeText ?? `×${Number(zoom.toFixed(2))}`;
  const fontPx = Math.max(9, Math.round(9.8 * s));
  ctx.font = `700 ${fontPx}px ${MONOSPACE_STACK}`;
  const tw = ctx.measureText(pillLabel).width;
  const pw = tw + 11 * s;
  const ph = 16 * s;
  const px = lensCx - pw * 0.5;
  const py = lensCy + rLens - ph * 0.55;
  ctx.beginPath();
  addRoundedRectSubpath(ctx, px, py, pw, ph, ph * 0.48);
  ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
  ctx.fill();
  ctx.lineWidth = 1.1;
  ctx.strokeStyle = rgbaString(rimHex, 0.9);
  ctx.stroke();

  ctx.fillStyle = "#f8fafc";
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(pillLabel, lensCx, py + ph * 0.5 + 0.5);

  ctx.restore();
}

export function renderImageChart(
  ctx: CanvasRenderingContext2D,
  cell: ImageCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  onAsyncImageDecode?: () => void,
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const isRev = cs.variant === "reverse";
  const isMono = cs.variant === "text";
  const s = cs.font_scale * computeCardUiScale(rect.width, rect.height);
  const font = isMono ? MONOSPACE_STACK : cs.font;
  const accentHex = cell.color ?? cs.accent;
  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const inkAlpha = isRev ? cs.muted_opacity : 0.85;
  const txtBase = isRev ? cs.reverse_ink : cs.text;

  const isSpherical = cell.geometry === "spherical";
  const allow3D = isSpherical || Boolean(cell.allow_3d && cell.scalar_grid && cell.scalar_grid.length > 0);
  const camState = getField2DCameraState(
    cell.id,
    cell.view,
    cell.elev,
    cell.azim,
    allow3D,
    isSpherical,
  );
  stepField2DCamera(camState);
  const in3D = isSpherical || (allow3D && isCameraEffectively3D(camState));

  const hasTitle = cell.label.trim().length > 0;
  const hasHeader = hasTitle || cell.dynamic || (allow3D && !isSpherical);
  const padX = 18 * s;

  if (isMono) {
    renderTuiHeaderAndBadge(ctx, rect, cs, cell.label, cell.dynamic, playing, padX, 13 * s);
  } else if (hasTitle) {
    ctx.save();
    ctx.font = `700 ${Math.round(14 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, cs.text_opacity);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    const toggleW = allow3D ? 46 * s : 0;
    const fitTitle = truncateCanvasText(ctx, cell.label, rect.width - padX * 2 - toggleW);
    ctx.fillText(fitTitle, rect.x + padX, rect.y + 13 * s);
    ctx.restore();
  }

  if (allow3D && !isSpherical) {
    renderField2DToggleBadge(
      ctx,
      camState,
      rect.x + rect.width - padX - 38 * s,
      rect.y + 11 * s,
      s,
      cs,
      pointerWorld,
    );
  }

  const vmin = cell.vmin ?? 0;
  const vmax = cell.vmax !== null && cell.vmax > vmin ? cell.vmax : vmin + 1;
  const zTicks = cell.colorbar ? computeAxisTicks(vmin, vmax, 5) : [];

  ctx.save();
  ctx.font = `500 ${Math.max(9, Math.round(10 * s))}px ${font}`;
  const xTicks = cell.axes && !in3D ? computeAxisTicks(0, cell.img_width, 5, cell.xstep) : [];
  const yTicks = cell.axes && !in3D ? computeAxisTicks(0, cell.img_height, 5, cell.ystep) : [];
  let maxYTicksW = 0;
  for (const yt of yTicks) {
    maxYTicksW = Math.max(maxYTicksW, ctx.measureText(formatTickNumber(yt)).width);
  }
  let maxZTicksW = 16 * s;
  for (const zt of zTicks) {
    maxZTicksW = Math.max(maxZTicksW, ctx.measureText(formatTickNumber(zt)).width);
  }
  ctx.restore();

  const hasDynBar = !in3D && cell.loupes.some((lp) => lp.mode === "dynamic");
  const dynBarReserve = hasDynBar ? 34 * s : 0;
  const topPad = (hasHeader ? 34 : 12) * s;
  const botPad = ((cell.axes && !in3D ? (cell.xlabel ? 36 : 24) : 14) * s) + dynBarReserve;
  const leftPad = cell.axes && !in3D ? maxYTicksW + (cell.ylabel ? 30 : 16) * s : 14 * s;
  const cbarReserve = cell.colorbar ? 24 * s + maxZTicksW + 14 * s : 14 * s;

  const plotBox: PlotArea = {
    x: rect.x + leftPad,
    y: rect.y + topPad,
    width: Math.max(36, rect.width - leftPad - cbarReserve),
    height: Math.max(32, rect.height - topPad - botPad),
  };

  // --- Spherical Textured Globe Mode ---
  if (isSpherical) {
    imageLayoutRegistry.delete(cell.id);
    const vp = computeSphereViewport(plotBox);
    const mainEntry = getDecodedImage(cell.data_url, onAsyncImageDecode);
    const mainReady = Boolean(
      mainEntry &&
        mainEntry.img.complete &&
        (mainEntry.img.naturalWidth > 0 || mainEntry.img.width > 0),
    );

    beginSphereClipAndBackdrop(ctx, vp, cs);
    if (mainReady && mainEntry && typeof document !== "undefined") {
      const sw = mainEntry.width || mainEntry.img.naturalWidth || mainEntry.img.width;
      const sh = mainEntry.height || mainEntry.img.naturalHeight || mainEntry.img.height;
      const src = mainEntry.pixels ?? extractImagePixels(mainEntry.img);
      if (src && sw > 0 && sh > 0) {
        mainEntry.pixels = src;
        const diam = Math.max(8, Math.ceil(vp.radius * 2));
        const gc = document.createElement("canvas");
        gc.width = diam;
        gc.height = diam;
        const gctx = gc.getContext("2d");
        if (gctx) {
          const outImg = gctx.createImageData(diam, diam);
          const dst = outImg.data;
          const localVp = { cx: diam * 0.5, cy: diam * 0.5, radius: diam * 0.5 };
          for (let py = 0; py < diam; py++) {
            for (let px = 0; px < diam; px++) {
              const hit = unprojectSpherePoint(px + 0.5, py + 0.5, localVp, camState.elev, camState.azim);
              if (!hit) continue;
              const sx = Math.min(sw - 1, Math.max(0, Math.round(hit.u * (sw - 1))));
              const sy = Math.min(sh - 1, Math.max(0, Math.round((1 - hit.v) * (sh - 1))));
              const sOff = (sy * sw + sx) * 4;
              const dOff = (py * diam + px) * 4;
              dst[dOff] = Math.min(255, Math.round(src[sOff]! * hit.shade));
              dst[dOff + 1] = Math.min(255, Math.round(src[sOff + 1]! * hit.shade));
              dst[dOff + 2] = Math.min(255, Math.round(src[sOff + 2]! * hit.shade));
              dst[dOff + 3] = src[sOff + 3]!;
            }
          }
          gctx.putImageData(outImg, 0, 0);
          ctx.drawImage(gc, vp.cx - vp.radius, vp.cy - vp.radius, vp.radius * 2, vp.radius * 2);
        }
      }
    }
    finishSphereGraticuleAndRim(ctx, vp, camState.elev, camState.azim, cell.grid, cs);

    if (cell.colorbar) {
      renderField2DColorbar(
        ctx,
        plotBox,
        vmin,
        vmax,
        zTicks,
        cell.cmap,
        cell.colorbar_label,
        cs,
        s,
      );
    }
    return;
  }

  // --- 3D Scalar Heightfield Mode ---
  if (in3D && cell.scalar_grid) {
    imageLayoutRegistry.delete(cell.id);
    const grid = cell.scalar_grid;
    const ny = grid.length;
    const nx = ny > 0 ? grid[0]!.length : 1;
    const vSpan = Math.max(1e-12, vmax - vmin);
    const stepX = Math.max(1, Math.floor(nx / 42));
    const stepY = Math.max(1, Math.floor(ny / 42));

    const phi = ((camState.azim + 90) * Math.PI) / 180;
    const sinP = Math.sin(phi);
    const cosP = Math.cos(phi);

    const xsIdx: number[] = [];
    for (let ix = 0; ix < nx; ix += stepX) xsIdx.push(ix);
    if (sinP >= 0) xsIdx.reverse();

    const ysIdx: number[] = [];
    for (let iy = 0; iy < ny; iy += stepY) ysIdx.push(iy);
    if (cosP < 0) ysIdx.reverse();

    ctx.save();
    for (const iy of ysIdx) {
      const iy1 = Math.min(ny, iy + stepY);
      const v0 = 0.5 - iy1 / ny;
      const v1 = 0.5 - iy / ny;
      const row = grid[iy]!;
      for (const ix of xsIdx) {
        const ix1 = Math.min(nx, ix + stepX);
        const u0 = ix / nx - 0.5;
        const u1 = ix1 / nx - 0.5;
        const val = row[ix] ?? vmin;
        const hn = Math.max(0, Math.min(1, (val - vmin) / vSpan));
        const rgb = sampleFieldColormapRgb((val - vmin) / vSpan, cell.cmap);

        const p00 = projectFieldPoint3D(u0, v0, hn, plotBox, camState.elev, camState.azim, cell.zscale);
        const p10 = projectFieldPoint3D(u1, v0, hn, plotBox, camState.elev, camState.azim, cell.zscale);
        const p11 = projectFieldPoint3D(u1, v1, hn, plotBox, camState.elev, camState.azim, cell.zscale);
        const p01 = projectFieldPoint3D(u0, v1, hn, plotBox, camState.elev, camState.azim, cell.zscale);

        if (hn > 1e-4) {
          const uf = sinP >= 0 ? u0 : u1;
          const b0 = projectFieldPoint3D(uf, v0, 0, plotBox, camState.elev, camState.azim, cell.zscale);
          const b1 = projectFieldPoint3D(uf, v1, 0, plotBox, camState.elev, camState.azim, cell.zscale);
          const t0 = sinP >= 0 ? p00 : p10;
          const t1 = sinP >= 0 ? p01 : p11;
          ctx.beginPath();
          ctx.moveTo(b0.x, b0.y);
          ctx.lineTo(b1.x, b1.y);
          ctx.lineTo(t1.x, t1.y);
          ctx.lineTo(t0.x, t0.y);
          ctx.closePath();
          ctx.fillStyle = shadeRgbHex(rgb, 0.66);
          ctx.fill();
        }

        ctx.beginPath();
        ctx.moveTo(p00.x, p00.y);
        ctx.lineTo(p10.x, p10.y);
        ctx.lineTo(p11.x, p11.y);
        ctx.lineTo(p01.x, p01.y);
        ctx.closePath();
        ctx.fillStyle = shadeRgbHex(rgb, 1.0);
        ctx.fill();
        ctx.strokeStyle = "rgba(9, 13, 22, 0.34)";
        ctx.lineWidth = 0.6;
        ctx.stroke();
      }
    }
    ctx.restore();

    if (cell.colorbar) {
      renderField2DColorbar(
        ctx,
        plotBox,
        vmin,
        vmax,
        zTicks,
        cell.cmap,
        cell.colorbar_label,
        cs,
        s,
      );
    }
    return;
  }

  // --- 2D Image & Loupe Mode ---
  const imgRect = computeFittedImageRect(plotBox, cell.img_width, cell.img_height, cell.aspect);
  const captionTxt = cell.caption.trim();
  if (captionTxt && !cell.axes && !hasDynBar) {
    const capNeed = 18 * s;
    const overflowBot = imgRect.y + imgRect.height + capNeed - (rect.y + rect.height);
    if (overflowBot > 0) {
      const slackTop = Math.max(0, imgRect.y - (rect.y + topPad));
      imgRect.y -= Math.min(overflowBot, slackTop + 2 * s);
    }
  }
  const mainEntry = getDecodedImage(cell.data_url, onAsyncImageDecode);
  const compEntry = cell.compare_data_url
    ? getDecodedImage(cell.compare_data_url, onAsyncImageDecode)
    : null;
  const hasCompare = Boolean(cell.compare_data_url);

  imageLayoutRegistry.set(cell.id, {
    imgRect,
    imgWidth: cell.img_width,
    imgHeight: cell.img_height,
    hasCompare,
    comparePos: cell.compare_pos,
  });

  ctx.save();
  ctx.fillStyle = "rgba(9, 13, 22, 0.42)";
  ctx.fillRect(imgRect.x, imgRect.y, imgRect.width, imgRect.height);
  ctx.imageSmoothingEnabled = cell.interpolation !== "nearest";

  const mainReady = Boolean(
    mainEntry &&
      mainEntry.img.complete &&
      (mainEntry.img.naturalWidth > 0 || mainEntry.img.width > 0),
  );
  const compReady = Boolean(
    compEntry &&
      compEntry.img.complete &&
      (compEntry.img.naturalWidth > 0 || compEntry.img.width > 0),
  );

  if (mainReady && mainEntry) {
    if (hasCompare && compReady && compEntry) {
      ctx.drawImage(compEntry.img, imgRect.x, imgRect.y, imgRect.width, imgRect.height);
      const splitW = imgRect.width * cell.compare_pos;
      ctx.save();
      ctx.beginPath();
      ctx.rect(imgRect.x, imgRect.y, splitW, imgRect.height);
      ctx.clip();
      ctx.drawImage(mainEntry.img, imgRect.x, imgRect.y, imgRect.width, imgRect.height);
      ctx.restore();
    } else {
      ctx.drawImage(mainEntry.img, imgRect.x, imgRect.y, imgRect.width, imgRect.height);
    }
  }

  // Crisp frame around image
  ctx.strokeStyle = rgbaString(inkBase, 0.38);
  ctx.lineWidth = 1.1;
  ctx.strokeRect(imgRect.x, imgRect.y, imgRect.width, imgRect.height);

  // Optional pixel grid overlay if `cell.grid` is enabled
  if (cell.grid) {
    const pxW = imgRect.width / Math.max(1, cell.img_width);
    const pxH = imgRect.height / Math.max(1, cell.img_height);
    ctx.beginPath();
    if (pxW >= 5 && pxH >= 5) {
      for (let gx = 1; gx < cell.img_width; gx++) {
        const sx = imgRect.x + gx * pxW;
        ctx.moveTo(sx, imgRect.y);
        ctx.lineTo(sx, imgRect.y + imgRect.height);
      }
      for (let gy = 1; gy < cell.img_height; gy++) {
        const sy = imgRect.y + gy * pxH;
        ctx.moveTo(imgRect.x, sy);
        ctx.lineTo(imgRect.x + imgRect.width, sy);
      }
    } else {
      for (const xt of xTicks) {
        const sx = imgRect.x + (xt / Math.max(1, cell.img_width)) * imgRect.width;
        ctx.moveTo(sx, imgRect.y);
        ctx.lineTo(sx, imgRect.y + imgRect.height);
      }
      for (const yt of yTicks) {
        const sy = imgRect.y + (yt / Math.max(1, cell.img_height)) * imgRect.height;
        ctx.moveTo(imgRect.x, sy);
        ctx.lineTo(imgRect.x + imgRect.width, sy);
      }
    }
    ctx.strokeStyle = "rgba(255, 255, 255, 0.14)";
    ctx.lineWidth = 1;
    ctx.stroke();
  }

  // A/B Compare Divider Line, Handle & Labels
  if (hasCompare) {
    const splitX = imgRect.x + imgRect.width * cell.compare_pos;
    ctx.beginPath();
    ctx.moveTo(splitX, imgRect.y);
    ctx.lineTo(splitX, imgRect.y + imgRect.height);
    ctx.strokeStyle = "rgba(255, 255, 255, 0.94)";
    ctx.lineWidth = Math.max(1.6, 2 * s);
    ctx.stroke();

    const hy = imgRect.y + imgRect.height * 0.5;
    const hr = 11.5 * s;
    ctx.beginPath();
    ctx.arc(splitX, hy, hr, 0, Math.PI * 2);
    ctx.fillStyle = "rgba(15, 23, 42, 0.9)";
    ctx.fill();
    ctx.lineWidth = 1.6;
    ctx.strokeStyle = "rgba(255, 255, 255, 0.94)";
    ctx.stroke();

    const cwC = 3.3 * s;
    const chC = 3.7 * s;
    ctx.beginPath();
    ctx.moveTo(splitX - 1.8 * s, hy - chC);
    ctx.lineTo(splitX - 1.8 * s - cwC, hy);
    ctx.lineTo(splitX - 1.8 * s, hy + chC);
    ctx.moveTo(splitX + 1.8 * s, hy - chC);
    ctx.lineTo(splitX + 1.8 * s + cwC, hy);
    ctx.lineTo(splitX + 1.8 * s, hy + chC);
    ctx.strokeStyle = "#f8fafc";
    ctx.lineWidth = Math.max(1.3, 1.6 * s);
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.stroke();

    const [lblLeft, lblRight] = cell.compare_labels;
    const drawCornerTag = (txt: string, isLeft: boolean): void => {
      if (!txt.trim()) return;
      ctx.font = `700 ${Math.max(9, Math.round(9.8 * s))}px ${font}`;
      const wTag = ctx.measureText(txt).width + 12 * s;
      const hTag = 17 * s;
      const tx = isLeft ? imgRect.x + 8 * s : imgRect.x + imgRect.width - wTag - 8 * s;
      const ty = imgRect.y + 8 * s;
      ctx.beginPath();
      addRoundedRectSubpath(ctx, tx, ty, wTag, hTag, 5 * s);
      ctx.fillStyle = "rgba(15, 23, 42, 0.78)";
      ctx.fill();
      ctx.fillStyle = "#f8fafc";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(txt, tx + wTag * 0.5, ty + hTag * 0.5 + 0.5);
    };
    drawCornerTag(lblLeft, true);
    drawCornerTag(lblRight, false);
  }

  // Axes ticks (0..W left-to-right, 0..H top-to-bottom)
  if (cell.axes) {
    const tickPx = Math.max(9, Math.round(10 * s));
    ctx.font = `500 ${tickPx}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, inkAlpha);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (const xt of xTicks) {
      if (xt >= -1e-6 && xt <= cell.img_width + 1e-6) {
        const sx = imgRect.x + (xt / Math.max(1, cell.img_width)) * imgRect.width;
        ctx.fillText(formatTickNumber(xt), sx, imgRect.y + imgRect.height + 5 * s);
      }
    }
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (const yt of yTicks) {
      if (yt >= -1e-6 && yt <= cell.img_height + 1e-6) {
        const sy = imgRect.y + (yt / Math.max(1, cell.img_height)) * imgRect.height;
        ctx.fillText(formatTickNumber(yt), imgRect.x - 6 * s, sy);
      }
    }
    if (cell.xlabel.trim()) {
      ctx.font = `600 ${Math.max(10, Math.round(11 * s))}px ${font}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillText(cell.xlabel, imgRect.x + imgRect.width * 0.5, imgRect.y + imgRect.height + 20 * s);
    }
    if (cell.ylabel.trim()) {
      ctx.save();
      ctx.font = `600 ${Math.max(10, Math.round(11 * s))}px ${font}`;
      ctx.translate(Math.max(rect.x + 11 * s, imgRect.x - maxYTicksW - 18 * s), imgRect.y + imgRect.height * 0.5);
      ctx.rotate(-Math.PI / 2);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(cell.ylabel, 0, 0);
      ctx.restore();
    }
  }

  ctx.restore();

  if (cell.colorbar) {
    renderField2DColorbar(
      ctx,
      { x: plotBox.x, y: imgRect.y, width: plotBox.width, height: imgRect.height },
      vmin,
      vmax,
      zTicks,
      cell.cmap,
      cell.colorbar_label,
      cs,
      s,
    );
  }

  // Subtle non-compressing source / caption text beneath the image
  if (captionTxt) {
    ctx.save();
    ctx.font = `500 ${Math.max(9, Math.round(9.8 * s))}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, Math.min(0.9, inkAlpha * 0.82));
    ctx.textAlign = "right";
    ctx.textBaseline = "top";
    const fitCap = truncateCanvasText(ctx, captionTxt, Math.max(40 * s, imgRect.width));
    const capY = Math.min(
      rect.y + rect.height - 14 * s - dynBarReserve,
      imgRect.y + imgRect.height + (cell.axes ? 21 : 4.5) * s,
    );
    ctx.fillText(fitCap, imgRect.x + imgRect.width, capY);
    ctx.restore();
  }

  // Pointer-in-image check
  const overImage = Boolean(
    pointerWorld &&
      pointerWorld.x >= imgRect.x &&
      pointerWorld.x <= imgRect.x + imgRect.width &&
      pointerWorld.y >= imgRect.y &&
      pointerWorld.y <= imgRect.y + imgRect.height,
  );
  const hoverImgX =
    overImage && pointerWorld
      ? ((pointerWorld.x - imgRect.x) / Math.max(1e-6, imgRect.width)) * cell.img_width
      : 0;
  const hoverImgY =
    overImage && pointerWorld
      ? ((pointerWorld.y - imgRect.y) / Math.max(1e-6, imgRect.height)) * cell.img_height
      : 0;

  const samplePixelSummary = (ixFloat: number, iyFloat: number): {
    px: number;
    py: number;
    scalarText: string | null;
    hexText: string | null;
    rgbText: string | null;
  } => {
    const px = Math.max(0, Math.min(cell.img_width - 1, Math.floor(ixFloat)));
    const py = Math.max(0, Math.min(cell.img_height - 1, Math.floor(iyFloat)));
    let scalarText: string | null = null;
    if (
      cell.scalar_grid &&
      py < cell.scalar_grid.length &&
      px < (cell.scalar_grid[py]?.length ?? 0)
    ) {
      const val = cell.scalar_grid[py]![px]!;
      scalarText = formatNumberValue(val, null, "");
    }
    const activeEntry =
      hasCompare && compEntry?.pixels && ixFloat / Math.max(1, cell.img_width) > cell.compare_pos
        ? compEntry
        : mainEntry;
    let hexText: string | null = null;
    let rgbText: string | null = null;
    if (activeEntry?.pixels && activeEntry.width > 0 && activeEntry.height > 0) {
      const sx = Math.min(activeEntry.width - 1, px);
      const sy = Math.min(activeEntry.height - 1, py);
      const off = (sy * activeEntry.width + sx) * 4;
      const r = activeEntry.pixels[off] ?? 0;
      const g = activeEntry.pixels[off + 1] ?? 0;
      const b = activeEntry.pixels[off + 2] ?? 0;
      hexText = rgbToHex(r, g, b);
      rgbText = `${r}, ${g}, ${b}`;
    }
    return { px, py, scalarText, hexText, rgbText };
  };

  // Render Fixed & Dynamic Loupes
  for (const lp of cell.loupes) {
    if (lp.mode === "fixed" || lp.mode === "dynamic") {
      const geom = resolveLoupeScreenGeometry(lp, imgRect, cell.img_width, cell.img_height);
      drawOpticalLoupe(
        ctx,
        geom,
        lp,
        mainEntry?.img ?? null,
        hasCompare ? (compEntry?.img ?? null) : null,
        hasCompare ? cell.compare_pos : null,
        cell.img_width,
        cell.img_height,
        cell.interpolation,
        accentHex,
        s,
      );
    }
  }

  // Render Follow Loupe (or Hover Pixel Inspector Tooltip when no Follow Loupe is active)
  const followLoupe = cell.loupes.find((lp) => lp.mode === "follow") ?? null;
  if (overImage && pointerWorld) {
    const info = samplePixelSummary(hoverImgX, hoverImgY);
    if (followLoupe) {
      const geom = resolveLoupeScreenGeometry(
        followLoupe,
        imgRect,
        cell.img_width,
        cell.img_height,
        { x: hoverImgX, y: hoverImgY },
      );
      const valTag = info.scalarText ?? info.hexText ?? "";
      const hud = valTag
        ? `(${info.px},${info.py}) ${valTag} · ×${Number(followLoupe.zoom.toFixed(1))}`
        : `(${info.px},${info.py}) · ×${Number(followLoupe.zoom.toFixed(1))}`;
      drawOpticalLoupe(
        ctx,
        geom,
        followLoupe,
        mainEntry?.img ?? null,
        hasCompare ? (compEntry?.img ?? null) : null,
        hasCompare ? cell.compare_pos : null,
        cell.img_width,
        cell.img_height,
        cell.interpolation,
        accentHex,
        s,
        hud,
      );
    } else {
      const normX = (info.px / Math.max(1, cell.img_width)).toFixed(2);
      const normY = (info.py / Math.max(1, cell.img_height)).toFixed(2);
      const rows: Array<[string, string]> = [
        ["Pixel", `(${info.px}, ${info.py})`],
        ["Norm", `(${normX}, ${normY})`],
      ];
      if (info.scalarText !== null) {
        rows.push(["Value", info.scalarText]);
      }
      if (info.rgbText !== null) {
        rows.push(["RGB", info.rgbText]);
      }
      if (info.hexText !== null) {
        rows.push(["Hex", info.hexText]);
      }
      renderKeyValueTooltip(ctx, rect, {
        anchorX: pointerWorld.x,
        anchorY: pointerWorld.y,
        accentColor: info.hexText ?? accentHex,
        title: cell.label.trim() || `${cell.img_width}×${cell.img_height} px`,
        rows,
        highlightRowIndex: 1,
        font,
        alpha: 0.96,
      });
    }
  }
}

// --- Interactive Hit-Testing & Dynamic 4-Input Bottom Bar ---

export function hitTestImageCompareHandle(
  worldX: number,
  worldY: number,
): string | null {
  for (const [cellId, lay] of imageLayoutRegistry.entries()) {
    if (!lay.hasCompare) continue;
    const splitX = lay.imgRect.x + lay.imgRect.width * lay.comparePos;
    if (
      Math.abs(worldX - splitX) <= 13 &&
      worldY >= lay.imgRect.y &&
      worldY <= lay.imgRect.y + lay.imgRect.height
    ) {
      return cellId;
    }
  }
  return null;
}

export function updateImageCompareFromPointer(
  cell: ImageCellSpec,
  worldX: number,
): boolean {
  const lay = imageLayoutRegistry.get(cell.id);
  if (!lay || !lay.hasCompare) return false;
  const next = Math.max(
    0.02,
    Math.min(0.98, (worldX - lay.imgRect.x) / Math.max(1, lay.imgRect.width)),
  );
  if (Math.abs(next - cell.compare_pos) < 1e-4) return false;
  cell.compare_pos = next;
  lay.comparePos = next;
  return true;
}

export function clickDynamicImageLoupe(
  cell: ImageCellSpec,
  worldX: number,
  worldY: number,
  rootEl: HTMLElement,
): boolean {
  const dyn = cell.loupes.find((lp) => lp.mode === "dynamic");
  const lay = imageLayoutRegistry.get(cell.id);
  if (!dyn || !lay) return false;
  const r = lay.imgRect;
  if (worldX < r.x || worldX > r.x + r.width || worldY < r.y || worldY > r.y + r.height) {
    return false;
  }
  dyn.x = Math.round(((worldX - r.x) / Math.max(1, r.width)) * cell.img_width * 10) / 10;
  dyn.y = Math.round(((worldY - r.y) / Math.max(1, r.height)) * cell.img_height * 10) / 10;

  const bar = rootEl.querySelector<HTMLDivElement>(
    `.fx-loupe-bar[data-cell-id="${cell.id}"]`,
  );
  if (bar) {
    const inX = bar.querySelector<HTMLInputElement>('input[data-field="x"]');
    const inY = bar.querySelector<HTMLInputElement>('input[data-field="y"]');
    if (inX) inX.value = String(dyn.x);
    if (inY) inY.value = String(dyn.y);
  }
  return true;
}

export function syncDynamicImageBars(
  rootEl: HTMLElement,
  cells: CellSpec[],
  rects: GridRect[],
  viewport: Viewport,
  onMutate: () => void,
): void {
  if (typeof document === "undefined") return;
  const rectById = new Map(rects.map((r) => [r.id, r]));
  const activeIds = new Set<string>();

  for (const cell of cells) {
    if (cell.kind !== "image") continue;
    const dyn = cell.loupes.find((lp) => lp.mode === "dynamic");
    const cRect = rectById.get(cell.id);
    if (!dyn || !cRect) continue;
    activeIds.add(cell.id);

    let bar = rootEl.querySelector<HTMLDivElement>(
      `.fx-loupe-bar[data-cell-id="${cell.id}"]`,
    );
    if (!bar) {
      bar = document.createElement("div");
      bar.className = "fx-loupe-bar";
      bar.setAttribute("data-cell-id", cell.id);

      // Isolate all keyboard, pointer & wheel events so Slidev / viewer never hijack typing!
      const stop = (ev: Event): void => {
        ev.stopPropagation();
      };
      for (const evName of [
        "pointerdown",
        "pointermove",
        "pointerup",
        "mousedown",
        "click",
        "dblclick",
        "wheel",
        "keydown",
        "keyup",
        "keypress",
      ]) {
        bar.addEventListener(evName, stop);
      }

      const fields: Array<{
        key: "x" | "y" | "size" | "zoom";
        label: string;
        step: string;
      }> = [
        { key: "x", label: "X", step: "1" },
        { key: "y", label: "Y", step: "1" },
        { key: "size", label: "Size", step: "2" },
        { key: "zoom", label: "×Zoom", step: "0.5" },
      ];

      for (const f of fields) {
        const wrap = document.createElement("label");
        wrap.className = "fx-loupe-field";
        const span = document.createElement("span");
        span.textContent = f.label;
        const inp = document.createElement("input");
        inp.type = "number";
        inp.step = f.step;
        inp.className = "fx-loupe-input";
        inp.setAttribute("data-field", f.key);
        inp.value = String(dyn[f.key]);

        const applyInput = (): void => {
          const parsed = Number(inp.value);
          if (!Number.isFinite(parsed)) return;
          const targetCell = cells.find(
            (c): c is ImageCellSpec => c.kind === "image" && c.id === cell.id,
          );
          const targetLp = targetCell?.loupes.find((l) => l.mode === "dynamic");
          if (!targetCell || !targetLp) return;
          if (f.key === "x") {
            targetLp.x = Math.max(0, Math.min(targetCell.img_width, parsed));
          } else if (f.key === "y") {
            targetLp.y = Math.max(0, Math.min(targetCell.img_height, parsed));
          } else if (f.key === "size") {
            targetLp.size = Math.max(2, parsed);
          } else if (f.key === "zoom") {
            targetLp.zoom = Math.max(1, Math.min(40, parsed));
          }
          targetLp.lens_size = targetLp.size * targetLp.zoom;
          onMutate();
        };

        inp.addEventListener("input", applyInput);
        inp.addEventListener("change", applyInput);
        wrap.appendChild(span);
        wrap.appendChild(inp);
        bar.appendChild(wrap);
      }

      rootEl.appendChild(bar);
    } else {
      // Sync external changes when input is not actively focused
      for (const key of ["x", "y", "size", "zoom"] as const) {
        const inp = bar.querySelector<HTMLInputElement>(`input[data-field="${key}"]`);
        if (inp && document.activeElement !== inp) {
          const nextStr = String(dyn[key]);
          if (inp.value !== nextStr) inp.value = nextStr;
        }
      }
    }

    // Position bottom bar inside the transformed cell rectangle
    const botCenter = worldToScreen(
      viewport,
      cRect.x + cRect.width * 0.5,
      cRect.y + cRect.height,
    );
    const maxW = Math.max(180, cRect.width * viewport.scale - 16);
    bar.style.left = `${Math.round(botCenter.x)}px`;
    bar.style.top = `${Math.round(botCenter.y - 6)}px`;
    bar.style.maxWidth = `${Math.round(maxW)}px`;
  }

  // Cleanup stale bars
  const allBars = rootEl.querySelectorAll<HTMLDivElement>(".fx-loupe-bar");
  allBars.forEach((el) => {
    const cid = el.getAttribute("data-cell-id");
    if (!cid || !activeIds.has(cid)) {
      el.remove();
    }
  });
}
