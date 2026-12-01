import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type BoxplotCellSpec,
  type BoxplotItem,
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
  dataToCanvasX,
  dataToCanvasY,
  formatTickNumber,
  pickSeriesColor,
  renderAxis2DHeaderAndLegend,
  renderAxis2DThresholdFills,
  renderAxis2DThresholdOverlays,
  resolveStickyHoverTarget,
  truncateCanvasText,
  type Axis2DLayout,
  type AxisBounds,
  type PlotArea,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
} from "./base";

function lightenHex(hex: string, u: number): string {
  const s = hex.trim().replace(/^#/, "");
  if (s.length < 6) return "#f8fafc";
  const r = parseInt(s.slice(0, 2), 16) || 56;
  const g = parseInt(s.slice(2, 4), 16) || 189;
  const b = parseInt(s.slice(4, 6), 16) || 248;
  const mix = (c: number) => Math.min(255, Math.round(c + (255 - c) * u));
  return `#${mix(r).toString(16).padStart(2, "0")}${mix(g).toString(16).padStart(2, "0")}${mix(b).toString(16).padStart(2, "0")}`;
}

export function computeBoxplotBounds(cell: BoxplotCellSpec): AxisBounds {
  const isV = cell.orientation === "v";
  const nCats = Math.max(1, cell.boxes.length);
  const hasIcons = cell.boxes.some((b) => Boolean(b.icon_id));

  let vLo = Infinity;
  let vHi = -Infinity;
  for (const b of cell.boxes) {
    const cands = [b.whislo, b.whishi, b.q1, b.q3];
    if (cell.showfliers) cands.push(...b.fliers);
    if (cell.points) {
      for (const [, yv] of b.jitter_pts) cands.push(yv);
    }
    for (const cv of cands) {
      if (Number.isFinite(cv)) {
        if (cv < vLo) vLo = cv;
        if (cv > vHi) vHi = cv;
      }
    }
  }
  if (!Number.isFinite(vLo) || !Number.isFinite(vHi)) {
    vLo = 0;
    vHi = 1;
  } else if (vHi <= vLo) {
    vLo -= 1;
    vHi += 1;
  }

  const spanV = vHi - vLo;
  const autoV0 = vLo - spanV * 0.09;
  const autoV1 = vHi + spanV * (hasIcons ? 0.2 : 0.1);
  const catLo = -0.6;
  const catHi = nCats - 0.4;

  let xMin = isV ? catLo : autoV0;
  let xMax = isV ? catHi : autoV1;
  let yMin = isV ? autoV0 : catLo;
  let yMax = isV ? autoV1 : catHi;

  for (const th of cell.thresholds) {
    for (const [hx, hy] of th.bound_hints) {
      if (typeof hx === "number" && Number.isFinite(hx)) {
        if (hx < xMin) xMin = hx;
        if (hx > xMax) xMax = hx;
      }
      if (typeof hy === "number" && Number.isFinite(hy)) {
        if (hy < yMin) yMin = hy;
        if (hy > yMax) yMax = hy;
      }
    }
  }

  if (cell.xmin !== null) xMin = cell.xmin;
  else if (cell.xlim) xMin = cell.xlim[0];
  if (cell.xmax !== null) xMax = cell.xmax;
  else if (cell.xlim) xMax = cell.xlim[1];

  if (cell.ymin !== null) yMin = cell.ymin;
  else if (cell.ylim) yMin = cell.ylim[0];
  if (cell.ymax !== null) yMax = cell.ymax;
  else if (cell.ylim) yMax = cell.ylim[1];

  if (xMax <= xMin) xMax = xMin + 1;
  if (yMax <= yMin) yMax = yMin + 1;
  return { xMin, xMax, yMin, yMax };
}

function notchedBoxPolygon(
  sc: number,
  hw: number,
  q1: number,
  med: number,
  q3: number,
  cilo: number,
  cihi: number,
  isV: boolean,
): Array<[number, number]> {
  const nLo = Math.max(q1, Math.min(med, cilo));
  const nHi = Math.min(q3, Math.max(med, cihi));
  const waist = hw * 0.54;
  if (isV) {
    return [
      [sc - hw, q1],
      [sc - hw, nLo],
      [sc - waist, med],
      [sc - hw, nHi],
      [sc - hw, q3],
      [sc + hw, q3],
      [sc + hw, nHi],
      [sc + waist, med],
      [sc + hw, nLo],
      [sc + hw, q1],
    ];
  }
  return [
    [q1, sc - hw],
    [nLo, sc - hw],
    [med, sc - waist],
    [nHi, sc - hw],
    [q3, sc - hw],
    [q3, sc + hw],
    [nHi, sc + hw],
    [med, sc + waist],
    [nLo, sc + hw],
    [q1, sc + hw],
  ];
}

interface PlacedBoxHit {
  idx: number;
  box: BoxplotItem;
  color: string;
  cx: number;
  cy: number;
  rx: number;
  ry: number;
  rw: number;
  rh: number;
}

export function renderBoxplotChart(
  ctx: CanvasRenderingContext2D,
  cell: BoxplotCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  _dpr = 1,
  _cacheEntry?: CellLayerCacheEntry,
  iconsLookup: Record<string, IconSpec> = {},
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const cardUi = computeCardUiScale(rect.width, rect.height);
  const s = cs.font_scale * cardUi;
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const isV = cell.orientation === "v";
  const bounds = computeBoxplotBounds(cell);

  const epsX = (bounds.xMax - bounds.xMin) * 1e-6;
  const epsY = (bounds.yMax - bounds.yMin) * 1e-6;
  const xTicks = computeAxisTicks(bounds.xMin, bounds.xMax, 5, cell.xstep).filter(
    (t) => t >= bounds.xMin - epsX && t <= bounds.xMax + epsX,
  );
  const yTicks = computeAxisTicks(bounds.yMin, bounds.yMax, 5, cell.ystep).filter(
    (t) => t >= bounds.yMin - epsY && t <= bounds.yMax + epsY,
  );

  ctx.save();
  const tickFontPx = Math.max(10, Math.round(11 * s));
  const catFontPx = Math.max(10, Math.round(11.5 * s));
  ctx.font = `500 ${tickFontPx}px ${font}`;

  let maxLeftW = 24 * s;
  if (isV) {
    for (const yt of yTicks) {
      maxLeftW = Math.max(maxLeftW, ctx.measureText(formatTickNumber(yt)).width);
    }
  } else {
    ctx.font = `600 ${catFontPx}px ${font}`;
    for (const b of cell.boxes) {
      maxLeftW = Math.max(maxLeftW, Math.min(115 * s, ctx.measureText(b.label).width));
    }
  }
  ctx.restore();

  const hasHeader = cell.label.trim().length > 0 || cell.dynamic;
  const topPad = (hasHeader ? 36 : 14) * s;
  const botPad = (cell.xlabel ? 42 : 26) * s;
  const leftPad = maxLeftW + (cell.ylabel ? 36 : 18) * s;
  const area: PlotArea = {
    x: rect.x + leftPad,
    y: rect.y + topPad,
    width: Math.max(40, rect.width - leftPad - 18 * s),
    height: Math.max(40, rect.height - topPad - botPad),
  };

  const layout: Axis2DLayout = {
    area,
    bounds,
    xTicks,
    yTicks,
    maxYTickWidth: maxLeftW,
    effFontScale: s,
    legendPosition: "none",
    legendRows: [],
    legendBaseY: rect.y + 12 * s,
    legendRowHeight: 18 * s,
  };

  renderAxis2DHeaderAndLegend(
    ctx,
    rect,
    cs,
    layout,
    cell.label,
    cell.dynamic,
    playing,
  );

  // Grid & Spine + Category / Value Ticks
  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  ctx.save();
  if (cell.grid) {
    ctx.beginPath();
    ctx.strokeStyle = rgbaString(inkBase, 0.16);
    ctx.lineWidth = 1;
    if (isV) {
      for (const yt of yTicks) {
        const py = dataToCanvasY(yt, area, bounds);
        ctx.moveTo(area.x, py);
        ctx.lineTo(area.x + area.width, py);
      }
    } else {
      for (const xt of xTicks) {
        const px = dataToCanvasX(xt, area, bounds);
        ctx.moveTo(px, area.y);
        ctx.lineTo(px, area.y + area.height);
      }
    }
    ctx.stroke();
  }

  ctx.beginPath();
  ctx.strokeStyle = rgbaString(inkBase, 0.35);
  ctx.lineWidth = 1.15;
  ctx.moveTo(area.x, area.y);
  ctx.lineTo(area.x, area.y + area.height);
  ctx.lineTo(area.x + area.width, area.y + area.height);
  ctx.stroke();

  const nCats = cell.boxes.length;
  if (isV) {
    ctx.font = `500 ${tickFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, 0.85);
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (const yt of yTicks) {
      ctx.fillText(formatTickNumber(yt), area.x - 8 * s, dataToCanvasY(yt, area, bounds));
    }

    ctx.font = `600 ${catFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, 0.92);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const slotPxW = area.width / Math.max(1, nCats);
    cell.boxes.forEach((b, idx) => {
      const px = dataToCanvasX(b.slot ?? idx, area, bounds);
      const fit = truncateCanvasText(ctx, b.label, Math.max(28 * s, slotPxW - 6 * s));
      ctx.fillText(fit, px, area.y + area.height + 7 * s);
    });
  } else {
    ctx.font = `500 ${tickFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, 0.85);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (const xt of xTicks) {
      ctx.fillText(formatTickNumber(xt), dataToCanvasX(xt, area, bounds), area.y + area.height + 7 * s);
    }

    ctx.font = `600 ${catFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, 0.92);
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    cell.boxes.forEach((b, idx) => {
      const sc = nCats - 1 - (b.slot ?? idx);
      const py = dataToCanvasY(sc, area, bounds);
      const fit = truncateCanvasText(ctx, b.label, maxLeftW + 4 * s);
      ctx.fillText(fit, area.x - 8 * s, py);
    });
  }

  if (cell.xlabel) {
    ctx.font = `600 ${Math.round(12 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, 0.92);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillText(cell.xlabel, area.x + area.width * 0.5, area.y + area.height + 24 * s);
  }
  if (cell.ylabel) {
    ctx.save();
    ctx.translate(rect.x + 13 * s, area.y + area.height * 0.5);
    ctx.rotate(-Math.PI / 2);
    ctx.font = `600 ${Math.round(12 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, 0.92);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    ctx.fillText(cell.ylabel, 0, 0);
    ctx.restore();
  }
  ctx.restore();

  renderAxis2DThresholdFills(ctx, area, bounds, cell.thresholds);

  const icLookup = { ...iconsLookup, ...(cell.icons ?? {}) };
  const maxSqrtN = Math.max(
    1,
    ...cell.boxes.map((b) => Math.sqrt(Math.max(1, b.n))),
  );
  const placedHits: PlacedBoxHit[] = [];

  ctx.save();
  ctx.beginPath();
  ctx.rect(area.x, area.y, area.width, area.height);
  ctx.clip();

  cell.boxes.forEach((b, idx) => {
    const col = b.color ?? pickSeriesColor(null, idx, cs.accent);
    const rawSlot = b.slot ?? idx;
    const sc = isV ? rawSlot : nCats - 1 - rawSlot;
    const wScale = cell.varwidth
      ? 0.42 + 0.58 * (Math.sqrt(Math.max(1, b.n)) / maxSqrtN)
      : 1;
    const hw = cell.box_width * wScale * 0.5;
    const capHw = hw * 0.52;

    // 1. Optional jittered sample strip (raincloud-lite)
    if (cell.points && b.jitter_pts.length > 0) {
      ctx.fillStyle = rgbaString(col, 0.46);
      for (const [uOff, yv] of b.jitter_pts) {
        const cPos = sc + uOff * hw * 0.62;
        const jx = dataToCanvasX(isV ? cPos : yv, area, bounds);
        const jy = dataToCanvasY(isV ? yv : cPos, area, bounds);
        ctx.beginPath();
        ctx.arc(jx, jy, 2.4 * cardUi, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // 2. Whiskers & End-caps
    ctx.beginPath();
    ctx.strokeStyle = rgbaString(col, 0.86);
    ctx.lineWidth = cell.linewidth;
    if (isV) {
      const cx = dataToCanvasX(sc, area, bounds);
      ctx.moveTo(cx, dataToCanvasY(b.whislo, area, bounds));
      ctx.lineTo(cx, dataToCanvasY(b.q1, area, bounds));
      ctx.moveTo(cx, dataToCanvasY(b.q3, area, bounds));
      ctx.lineTo(cx, dataToCanvasY(b.whishi, area, bounds));
      ctx.moveTo(dataToCanvasX(sc - capHw, area, bounds), dataToCanvasY(b.whislo, area, bounds));
      ctx.lineTo(dataToCanvasX(sc + capHw, area, bounds), dataToCanvasY(b.whislo, area, bounds));
      ctx.moveTo(dataToCanvasX(sc - capHw, area, bounds), dataToCanvasY(b.whishi, area, bounds));
      ctx.lineTo(dataToCanvasX(sc + capHw, area, bounds), dataToCanvasY(b.whishi, area, bounds));
    } else {
      const cy = dataToCanvasY(sc, area, bounds);
      ctx.moveTo(dataToCanvasX(b.whislo, area, bounds), cy);
      ctx.lineTo(dataToCanvasX(b.q1, area, bounds), cy);
      ctx.moveTo(dataToCanvasX(b.q3, area, bounds), cy);
      ctx.lineTo(dataToCanvasX(b.whishi, area, bounds), cy);
      ctx.moveTo(dataToCanvasX(b.whislo, area, bounds), dataToCanvasY(sc - capHw, area, bounds));
      ctx.lineTo(dataToCanvasX(b.whislo, area, bounds), dataToCanvasY(sc + capHw, area, bounds));
      ctx.moveTo(dataToCanvasX(b.whishi, area, bounds), dataToCanvasY(sc - capHw, area, bounds));
      ctx.lineTo(dataToCanvasX(b.whishi, area, bounds), dataToCanvasY(sc + capHw, area, bounds));
    }
    ctx.stroke();

    // 3. [Q1, Q3] Box with subtle luminous gradient
    const xA = dataToCanvasX(isV ? sc - hw : b.q1, area, bounds);
    const xB = dataToCanvasX(isV ? sc + hw : b.q3, area, bounds);
    const yA = dataToCanvasY(isV ? b.q3 : sc + hw, area, bounds);
    const yB = dataToCanvasY(isV ? b.q1 : sc - hw, area, bounds);
    const rx = Math.min(xA, xB);
    const ry = Math.min(yA, yB);
    const rw = Math.max(1.5, Math.abs(xB - xA));
    const rh = Math.max(1.5, Math.abs(yB - yA));

    let fillPaint: string | CanvasGradient = rgbaString(col, cell.alpha * 0.36);
    if (cell.gradient) {
      const grad = isV
        ? ctx.createLinearGradient(rx, ry + rh, rx, ry)
        : ctx.createLinearGradient(rx, ry, rx + rw, ry);
      grad.addColorStop(0, rgbaString(col, cell.alpha * 0.24));
      grad.addColorStop(1, rgbaString(col, cell.alpha * 0.52));
      fillPaint = grad;
    }

    ctx.beginPath();
    let medHw = hw;
    if (cell.notch) {
      const pts = notchedBoxPolygon(sc, hw, b.q1, b.med, b.q3, b.cilo, b.cihi, isV);
      pts.forEach(([pxD, pyD], pIdx) => {
        const px = dataToCanvasX(pxD, area, bounds);
        const py = dataToCanvasY(pyD, area, bounds);
        if (pIdx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.closePath();
      medHw = hw * 0.54;
    } else {
      const rad = Math.min(cell.box_radius, rw * 0.42, rh * 0.42);
      addRoundedRectSubpath(ctx, rx, ry, rw, rh, rad);
    }
    ctx.fillStyle = fillPaint;
    ctx.fill();
    ctx.lineWidth = cell.linewidth;
    ctx.strokeStyle = rgbaString(col, Math.min(1, cell.alpha + 0.14));
    ctx.stroke();

    // 4. Crisp High-Contrast Median Bar
    ctx.beginPath();
    ctx.strokeStyle = lightenHex(col, 0.44);
    ctx.lineWidth = Math.max(2.2, cell.linewidth * 1.5);
    ctx.lineCap = "round";
    if (isV) {
      ctx.moveTo(dataToCanvasX(sc - medHw, area, bounds), dataToCanvasY(b.med, area, bounds));
      ctx.lineTo(dataToCanvasX(sc + medHw, area, bounds), dataToCanvasY(b.med, area, bounds));
    } else {
      ctx.moveTo(dataToCanvasX(b.med, area, bounds), dataToCanvasY(sc - medHw, area, bounds));
      ctx.lineTo(dataToCanvasX(b.med, area, bounds), dataToCanvasY(sc + medHw, area, bounds));
    }
    ctx.stroke();

    // 5. Optional Mean Diamond
    if (cell.showmeans) {
      const mx = dataToCanvasX(isV ? sc : b.mean, area, bounds);
      const my = dataToCanvasY(isV ? b.mean : sc, area, bounds);
      const dr = 4.4 * cardUi;
      ctx.beginPath();
      ctx.moveTo(mx, my - dr);
      ctx.lineTo(mx + dr, my);
      ctx.lineTo(mx, my + dr);
      ctx.lineTo(mx - dr, my);
      ctx.closePath();
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      ctx.lineWidth = 1.4;
      ctx.strokeStyle = col;
      ctx.stroke();
    }

    // 6. Softened Outliers
    if (cell.showfliers && !cell.points && b.fliers.length > 0) {
      const flR = 3.1 * cardUi;
      b.fliers.forEach((fv, fIdx) => {
        const jSm = b.fliers.length > 3 ? (((fIdx * 0.618) % 1) - 0.5) * hw * 0.28 : 0;
        const fx = dataToCanvasX(isV ? sc + jSm : fv, area, bounds);
        const fy = dataToCanvasY(isV ? fv : sc + jSm, area, bounds);
        ctx.beginPath();
        ctx.arc(fx, fy, flR, 0, Math.PI * 2);
        ctx.fillStyle = rgbaString(col, 0.24);
        ctx.fill();
        ctx.lineWidth = 1.25;
        ctx.strokeStyle = rgbaString(col, 0.9);
        ctx.stroke();
      });
    }

    // 7. Optional fx.Icon Badge
    if (b.icon_id && icLookup[b.icon_id]) {
      const icPx = 18 * s;
      const ix = isV
        ? dataToCanvasX(sc, area, bounds)
        : dataToCanvasX(b.whishi, area, bounds) + icPx * 0.72;
      const iy = isV
        ? dataToCanvasY(b.whishi, area, bounds) - icPx * 0.72
        : dataToCanvasY(sc, area, bounds);
      drawIconCanvas(ctx, icLookup[b.icon_id]!, ix, iy, icPx, col);
    }

    placedHits.push({
      idx,
      box: b,
      color: col,
      cx: isV ? rx + rw * 0.5 : dataToCanvasX(b.med, area, bounds),
      cy: isV ? dataToCanvasY(b.med, area, bounds) : ry + rh * 0.5,
      rx,
      ry,
      rw,
      rh,
    });
  });

  ctx.restore();

  renderAxis2DThresholdOverlays(ctx, area, bounds, cell.thresholds, cs);

  // Sticky Hover Highlight & Full Quantile Tooltip Card
  if (!pointerWorld || rawHover <= 0.01 || placedHits.length === 0) {
    if (!pointerWorld) clearStickyHoverTarget(cell.id);
    return;
  }

  const snapped = resolveStickyHoverTarget<string, PlacedBoxHit>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      if (
        wx < area.x - 8 ||
        wx > area.x + area.width + 8 ||
        wy < area.y - 8 ||
        wy > area.y + area.height + 8
      ) {
        return null;
      }
      let best: PlacedBoxHit | null = null;
      let bestD = Infinity;
      for (const h of placedHits) {
        const d = isV ? Math.abs(h.cx - wx) : Math.abs(h.cy - wy);
        if (d < bestD) {
          bestD = d;
          best = h;
        }
      }
      return best ? { id: best.box.uid, target: best } : null;
    },
    (uid) => placedHits.find((h) => h.box.uid === uid) ?? null,
  );

  if (!snapped) return;
  drawBoxplotTooltip(ctx, area, cell, snapped, cs, smoothstep(rawHover));
}

function drawBoxplotTooltip(
  ctx: CanvasRenderingContext2D,
  area: PlotArea,
  cell: BoxplotCellSpec,
  hit: PlacedBoxHit,
  cs: ResolvedCellStyle,
  alpha: number,
): void {
  const b = hit.box;
  const fmt = (v: number) => `${formatNumberValue(v, cell.precision, "")}${cell.unit}`;

  ctx.save();
  ctx.strokeStyle = rgbaString("#ffffff", 0.85 * alpha);
  ctx.lineWidth = 1.6;
  ctx.beginPath();
  addRoundedRectSubpath(
    ctx,
    hit.rx - 1.5,
    hit.ry - 1.5,
    hit.rw + 3,
    hit.rh + 3,
    Math.min(cell.box_radius + 1, hit.rw * 0.45, hit.rh * 0.45),
  );
  ctx.stroke();

  const rows: Array<[string, string]> = [
    ["Median", fmt(b.med)],
    ["IQR (Q1–Q3)", `${fmt(b.q1)} – ${fmt(b.q3)}`],
    ["Whiskers", `${fmt(b.whislo)} – ${fmt(b.whishi)}`],
    ["Mean", fmt(b.mean)],
    ["Samples (n)", String(b.n)],
  ];
  if (b.flier_count > 0) {
    rows.push(["Outliers", String(b.flier_count)]);
  }

  ctx.font = `700 11.5px ${cs.font}`;
  let maxW = ctx.measureText(b.label).width;
  ctx.font = `500 10.5px ${MONOSPACE_STACK}`;
  for (const [k, v] of rows) {
    maxW = Math.max(maxW, ctx.measureText(`${k}:  ${v}`).width);
  }

  const boxW = maxW + 24;
  const boxH = 26 + rows.length * 15;
  let tx = hit.cx + 16;
  if (tx + boxW > area.x + area.width - 4) tx = hit.cx - boxW - 16;
  tx = Math.max(area.x + 4, tx);
  const ty = Math.max(
    area.y + 4,
    Math.min(area.y + area.height - boxH - 4, hit.cy - boxH * 0.5),
  );

  ctx.globalAlpha = alpha;
  ctx.beginPath();
  addRoundedRectSubpath(ctx, tx, ty, boxW, boxH, 8);
  ctx.fillStyle = "rgba(15, 23, 42, 0.94)";
  ctx.fill();
  ctx.lineWidth = 1.2;
  ctx.strokeStyle = rgbaString(hit.color, 0.88);
  ctx.stroke();

  ctx.fillStyle = "#f8fafc";
  ctx.font = `700 11.5px ${cs.font}`;
  ctx.textAlign = "left";
  ctx.textBaseline = "top";
  ctx.fillText(b.label, tx + 11, ty + 7);

  ctx.font = `500 10.5px ${MONOSPACE_STACK}`;
  rows.forEach(([k, v], rIdx) => {
    const ryLine = ty + 24 + rIdx * 15;
    ctx.fillStyle = "#94a3b8";
    ctx.textAlign = "left";
    ctx.fillText(k, tx + 11, ryLine);
    ctx.fillStyle = rIdx === 0 ? lightenHex(hit.color, 0.35) : "#f8fafc";
    ctx.textAlign = "right";
    ctx.fillText(v, tx + boxW - 11, ryLine);
  });
  ctx.restore();
}
