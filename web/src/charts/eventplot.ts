import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type EventLaneItem,
  type EventplotCellSpec,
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

export function computeEventplotBounds(cell: EventplotCellSpec): AxisBounds {
  const isH = cell.orientation === "h";
  const nLanes = Math.max(1, cell.lanes.length);
  const showRate = cell.rate && cell.rate_x.length >= 2;
  const hasIcons = cell.lanes.some((ln) => Boolean(ln.icon_id));

  let vLo = Infinity;
  let vHi = -Infinity;
  for (const ln of cell.lanes) {
    for (const pv of ln.positions) {
      if (Number.isFinite(pv)) {
        if (pv < vLo) vLo = pv;
        if (pv > vHi) vHi = pv;
      }
    }
  }
  if (showRate) {
    for (const rxv of cell.rate_x) {
      if (Number.isFinite(rxv)) {
        if (rxv < vLo) vLo = rxv;
        if (rxv > vHi) vHi = rxv;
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
  const padLo = spanV * (hasIcons && isH ? 0.16 : 0.05);
  const padHi = spanV * (hasIcons && !isH ? 0.16 : 0.05);
  const autoV0 = vLo - padLo;
  const autoV1 = vHi + padHi;

  const catLo = -0.58;
  const catHi = nLanes - 1 + (showRate ? 1.35 : 0.58);

  let xMin = isH ? autoV0 : catLo;
  let xMax = isH ? autoV1 : catHi;
  let yMin = isH ? catLo : autoV0;
  let yMax = isH ? catHi : autoV1;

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

interface PlacedEventHit {
  id: string;
  lane: EventLaneItem;
  evIdx: number;
  pos: number;
  prevDelta: number | null;
  color: string;
  cx: number;
  cy: number;
  x0: number;
  y0: number;
  x1: number;
  y1: number;
}

export function renderEventplotChart(
  ctx: CanvasRenderingContext2D,
  cell: EventplotCellSpec,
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
  const isH = cell.orientation === "h";
  const bounds = computeEventplotBounds(cell);

  const epsX = (bounds.xMax - bounds.xMin) * 1e-6;
  const epsY = (bounds.yMax - bounds.yMin) * 1e-6;
  const xTicks = computeAxisTicks(bounds.xMin, bounds.xMax, 6, cell.xstep).filter(
    (t) => t >= bounds.xMin - epsX && t <= bounds.xMax + epsX,
  );
  const yTicks = computeAxisTicks(bounds.yMin, bounds.yMax, 6, cell.ystep).filter(
    (t) => t >= bounds.yMin - epsY && t <= bounds.yMax + epsY,
  );

  ctx.save();
  const tickFontPx = Math.max(10, Math.round(11 * s));
  const catFontPx = Math.max(10, Math.round(11.5 * s));
  let maxLeftW = 28 * s;
  if (isH) {
    ctx.font = `600 ${catFontPx}px ${font}`;
    for (const ln of cell.lanes) {
      maxLeftW = Math.max(maxLeftW, Math.min(118 * s, ctx.measureText(ln.label).width));
    }
  } else {
    ctx.font = `500 ${tickFontPx}px ${font}`;
    for (const yt of yTicks) {
      maxLeftW = Math.max(maxLeftW, ctx.measureText(`${formatTickNumber(yt)}${cell.unit}`).width);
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

  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  const nLanes = cell.lanes.length;
  const showRate = cell.rate && cell.rate_x.length >= 2 && cell.rate_x.length === cell.rate_y.length && nLanes >= 1;

  ctx.save();
  if (cell.grid) {
    ctx.beginPath();
    ctx.strokeStyle = rgbaString(inkBase, 0.14);
    ctx.lineWidth = 1;
    if (isH) {
      for (const xt of xTicks) {
        const px = dataToCanvasX(xt, area, bounds);
        ctx.moveTo(px, area.y);
        ctx.lineTo(px, area.y + area.height);
      }
    } else {
      for (const yt of yTicks) {
        const py = dataToCanvasY(yt, area, bounds);
        ctx.moveTo(area.x, py);
        ctx.lineTo(area.x + area.width, py);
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

  if (isH) {
    ctx.font = `500 ${tickFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, 0.85);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    for (const xt of xTicks) {
      ctx.fillText(
        `${formatTickNumber(xt)}${cell.unit}`,
        dataToCanvasX(xt, area, bounds),
        area.y + area.height + 7 * s,
      );
    }

    ctx.font = `600 ${catFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, 0.92);
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    cell.lanes.forEach((ln, idx) => {
      const sc = nLanes - 1 - (ln.slot ?? idx);
      const py = dataToCanvasY(sc, area, bounds);
      const fit = truncateCanvasText(ctx, ln.label, maxLeftW + 4 * s);
      ctx.fillText(fit, area.x - 8 * s, py);
    });

    if (showRate) {
      ctx.font = `700 ${Math.max(8, Math.round(9.5 * s))}px ${MONOSPACE_STACK}`;
      ctx.fillStyle = rgbaString(cs.accent, 0.86);
      ctx.fillText("RATE", area.x - 8 * s, dataToCanvasY(nLanes - 1 + 0.8, area, bounds));
    }
  } else {
    ctx.font = `500 ${tickFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, 0.85);
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    for (const yt of yTicks) {
      ctx.fillText(
        `${formatTickNumber(yt)}${cell.unit}`,
        area.x - 8 * s,
        dataToCanvasY(yt, area, bounds),
      );
    }

    ctx.font = `600 ${catFontPx}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, 0.92);
    ctx.textAlign = "center";
    ctx.textBaseline = "top";
    const slotPxW = area.width / Math.max(1, nLanes + (showRate ? 1 : 0));
    cell.lanes.forEach((ln, idx) => {
      const px = dataToCanvasX(ln.slot ?? idx, area, bounds);
      const fit = truncateCanvasText(ctx, ln.label, Math.max(28 * s, slotPxW - 6 * s));
      ctx.fillText(fit, px, area.y + area.height + 7 * s);
    });
    if (showRate) {
      ctx.font = `700 ${Math.max(8, Math.round(9.5 * s))}px ${MONOSPACE_STACK}`;
      ctx.fillStyle = rgbaString(cs.accent, 0.86);
      ctx.fillText("RATE", dataToCanvasX(nLanes - 1 + 0.8, area, bounds), area.y + area.height + 7 * s);
    }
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
  const hasAnyIcons = cell.lanes.some((ln) => Boolean(ln.icon_id && icLookup[ln.icon_id]));
  const icPadPx = hasAnyIcons ? 29 * s : 6 * s;
  const placedHits: PlacedEventHit[] = [];

  ctx.save();
  ctx.beginPath();
  ctx.rect(area.x, area.y, area.width, area.height);
  ctx.clip();

  // 1. Optional Pooled Burst-Rate Envelope (PSTH / Incident Burst Header)
  if (showRate) {
    const rBase = nLanes - 1 + 0.44;
    const rAmp = 0.78;
    if (isH) {
      const basePy = dataToCanvasY(rBase, area, bounds);
      const topPy = dataToCanvasY(rBase + rAmp, area, bounds);
      ctx.beginPath();
      ctx.strokeStyle = rgbaString(inkBase, 0.22);
      ctx.lineWidth = 1;
      ctx.moveTo(area.x, basePy);
      ctx.lineTo(area.x + area.width, basePy);
      ctx.stroke();

      const grad = ctx.createLinearGradient(area.x, basePy, area.x, topPy);
      grad.addColorStop(0, rgbaString(cs.accent, 0.05));
      grad.addColorStop(1, rgbaString(cs.accent, 0.34));

      ctx.beginPath();
      ctx.moveTo(dataToCanvasX(cell.rate_x[0]!, area, bounds), basePy);
      cell.rate_x.forEach((rxv, rIdx) => {
        ctx.lineTo(
          dataToCanvasX(rxv, area, bounds),
          dataToCanvasY(rBase + cell.rate_y[rIdx]! * rAmp, area, bounds),
        );
      });
      ctx.lineTo(dataToCanvasX(cell.rate_x[cell.rate_x.length - 1]!, area, bounds), basePy);
      ctx.closePath();
      ctx.fillStyle = grad;
      ctx.fill();

      ctx.beginPath();
      cell.rate_x.forEach((rxv, rIdx) => {
        const px = dataToCanvasX(rxv, area, bounds);
        const py = dataToCanvasY(rBase + cell.rate_y[rIdx]! * rAmp, area, bounds);
        if (rIdx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.strokeStyle = lightenHex(cs.accent, 0.18);
      ctx.lineWidth = 1.9;
      ctx.lineJoin = "round";
      ctx.stroke();
    } else {
      const basePx = dataToCanvasX(rBase, area, bounds);
      const topPx = dataToCanvasX(rBase + rAmp, area, bounds);
      ctx.beginPath();
      ctx.strokeStyle = rgbaString(inkBase, 0.22);
      ctx.lineWidth = 1;
      ctx.moveTo(basePx, area.y);
      ctx.lineTo(basePx, area.y + area.height);
      ctx.stroke();

      const grad = ctx.createLinearGradient(basePx, area.y, topPx, area.y);
      grad.addColorStop(0, rgbaString(cs.accent, 0.05));
      grad.addColorStop(1, rgbaString(cs.accent, 0.34));

      ctx.beginPath();
      ctx.moveTo(basePx, dataToCanvasY(cell.rate_x[0]!, area, bounds));
      cell.rate_x.forEach((rxv, rIdx) => {
        ctx.lineTo(
          dataToCanvasX(rBase + cell.rate_y[rIdx]! * rAmp, area, bounds),
          dataToCanvasY(rxv, area, bounds),
        );
      });
      ctx.lineTo(basePx, dataToCanvasY(cell.rate_x[cell.rate_x.length - 1]!, area, bounds));
      ctx.closePath();
      ctx.fillStyle = grad;
      ctx.fill();

      ctx.beginPath();
      cell.rate_x.forEach((rxv, rIdx) => {
        const px = dataToCanvasX(rBase + cell.rate_y[rIdx]! * rAmp, area, bounds);
        const py = dataToCanvasY(rxv, area, bounds);
        if (rIdx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.strokeStyle = lightenHex(cs.accent, 0.18);
      ctx.lineWidth = 1.9;
      ctx.lineJoin = "round";
      ctx.stroke();
    }
  }

  // 2. Parallel Lanes: Track Rails + Event Raster Ticks + Lane Icons
  cell.lanes.forEach((ln, idx) => {
    const lnCol = ln.color ?? pickSeriesColor(null, idx, cs.accent);
    const rawSlot = ln.slot ?? idx;
    const sc = isH ? nLanes - 1 - rawSlot : rawSlot;
    const hw = ln.linelength * 0.5;

    if (cell.track) {
      const railHw = hw * 0.78;
      ctx.beginPath();
      if (isH) {
        const yA = dataToCanvasY(sc + railHw, area, bounds);
        const yB = dataToCanvasY(sc - railHw, area, bounds);
        const ry0 = Math.min(yA, yB);
        const rhR = Math.max(2, Math.abs(yB - yA));
        const rx0 = area.x + icPadPx;
        const rwR = Math.max(4, area.width - icPadPx - 6 * s);
        addRoundedRectSubpath(ctx, rx0, ry0, rwR, rhR, Math.min(6 * s, rhR * 0.45));
      } else {
        const xA = dataToCanvasX(sc - railHw, area, bounds);
        const xB = dataToCanvasX(sc + railHw, area, bounds);
        const rx0 = Math.min(xA, xB);
        const rwR = Math.max(2, Math.abs(xB - xA));
        const ry0 = area.y + icPadPx;
        const rhR = Math.max(4, area.height - icPadPx - 6 * s);
        addRoundedRectSubpath(ctx, rx0, ry0, rwR, rhR, Math.min(6 * s, rwR * 0.45));
      }
      ctx.fillStyle = rgbaString(inkBase, 0.065);
      ctx.fill();
      ctx.lineWidth = 0.9;
      ctx.strokeStyle = rgbaString(inkBase, 0.14);
      ctx.stroke();
    }

    ctx.lineWidth = cell.linewidth;
    ctx.lineCap = "round";
    ln.positions.forEach((pv, evIdx) => {
      const evCol =
        ln.event_colors && ln.event_colors[evIdx]
          ? ln.event_colors[evIdx]!
          : lnCol;
      let x0: number;
      let y0: number;
      let x1: number;
      let y1: number;
      if (isH) {
        const px = dataToCanvasX(pv, area, bounds);
        x0 = px;
        x1 = px;
        y0 = dataToCanvasY(sc + hw, area, bounds);
        y1 = dataToCanvasY(sc - hw, area, bounds);
      } else {
        const py = dataToCanvasY(pv, area, bounds);
        y0 = py;
        y1 = py;
        x0 = dataToCanvasX(sc - hw, area, bounds);
        x1 = dataToCanvasX(sc + hw, area, bounds);
      }
      ctx.beginPath();
      ctx.strokeStyle = rgbaString(evCol, cell.alpha);
      ctx.moveTo(x0, y0);
      ctx.lineTo(x1, y1);
      ctx.stroke();

      placedHits.push({
        id: `${ln.uid}__${evIdx}`,
        lane: ln,
        evIdx,
        pos: pv,
        prevDelta: evIdx > 0 ? pv - ln.positions[evIdx - 1]! : null,
        color: evCol,
        cx: (x0 + x1) * 0.5,
        cy: (y0 + y1) * 0.5,
        x0,
        y0,
        x1,
        y1,
      });
    });

    if (ln.icon_id && icLookup[ln.icon_id]) {
      const icRad = 8.2 * s;
      if (isH) {
        drawIconCanvas(
          ctx,
          icLookup[ln.icon_id]!,
          area.x + 15 * s,
          dataToCanvasY(sc, area, bounds),
          icRad,
          lnCol,
        );
      } else {
        drawIconCanvas(
          ctx,
          icLookup[ln.icon_id]!,
          dataToCanvasX(sc, area, bounds),
          area.y + 15 * s,
          icRad,
          lnCol,
        );
      }
    }
  });

  ctx.restore();

  renderAxis2DThresholdOverlays(ctx, area, bounds, cell.thresholds, cs);

  if (!pointerWorld || rawHover <= 0.01 || placedHits.length === 0) {
    if (!pointerWorld) clearStickyHoverTarget(cell.id);
    return;
  }

  const snapped = resolveStickyHoverTarget<string, PlacedEventHit>(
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
      let best: PlacedEventHit | null = null;
      let bestScore = Infinity;
      for (const h of placedHits) {
        const dLane = isH ? Math.abs(h.cy - wy) : Math.abs(h.cx - wx);
        const dPos = isH ? Math.abs(h.cx - wx) : Math.abs(h.cy - wy);
        const laneHalfPx = Math.max(10, Math.hypot(h.x1 - h.x0, h.y1 - h.y0) * 0.85);
        if (dLane <= laneHalfPx && dPos <= 26) {
          const score = dPos + dLane * 0.55;
          if (score < bestScore) {
            bestScore = score;
            best = h;
          }
        }
      }
      return best ? { id: best.id, target: best } : null;
    },
    (id) => placedHits.find((h) => h.id === id) ?? null,
  );

  if (!snapped) return;
  drawEventplotTooltip(ctx, area, cell, snapped, cs, smoothstep(rawHover));
}

function drawEventplotTooltip(
  ctx: CanvasRenderingContext2D,
  area: PlotArea,
  cell: EventplotCellSpec,
  hit: PlacedEventHit,
  cs: ResolvedCellStyle,
  alpha: number,
): void {
  const fmt = (v: number) => `${formatNumberValue(v, cell.precision, "")}${cell.unit}`;

  ctx.save();
  ctx.beginPath();
  ctx.strokeStyle = rgbaString("#ffffff", 0.92 * alpha);
  ctx.lineWidth = Math.max(3.2, cell.linewidth + 1.8);
  ctx.lineCap = "round";
  ctx.moveTo(hit.x0, hit.y0);
  ctx.lineTo(hit.x1, hit.y1);
  ctx.stroke();

  const rows: Array<[string, string]> = [
    ["Timestamp", fmt(hit.pos)],
    ["Δt prev", hit.prevDelta !== null ? `+${fmt(hit.prevDelta)}` : "—"],
    ["Event #", `${hit.evIdx + 1} / ${hit.lane.positions.length}`],
  ];

  ctx.font = `700 11.5px ${cs.font}`;
  let maxW = ctx.measureText(hit.lane.label).width;
  ctx.font = `500 10.5px ${MONOSPACE_STACK}`;
  for (const [k, v] of rows) {
    maxW = Math.max(maxW, ctx.measureText(`${k}:  ${v}`).width);
  }

  const boxW = maxW + 24;
  const boxH = 26 + rows.length * 15;
  let tx = hit.cx + 14;
  if (tx + boxW > area.x + area.width - 4) tx = hit.cx - boxW - 14;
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
  ctx.fillText(hit.lane.label, tx + 11, ty + 7);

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
