import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type PolarCellSpec,
  type PolarLayerSpec,
} from "../protocol";
import { rgbaString, smoothstep, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  computeNiceTicks,
  formatTickNumber,
  getLegendItemVisibility,
  isLegendItemHidden,
  registerLegendHitBoxes,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  type LegendHitBox,
  type PlotArea,
} from "./axis2d";
import { computeCardUiScale, renderCardSurfaceAndFrame } from "./base";

const COMPASS_LABELS = ["N", "NE", "E", "SE", "S", "SW", "W", "NW"];
const RAD_LABELS = ["0", "π/4", "π/2", "3π/4", "π", "5π/4", "3π/2", "7π/4"];

export function computePolarRBounds(cell: PolarCellSpec): [number, number] {
  let rLo = 0;
  let rHi = -Infinity;
  for (const ly of cell.layers) {
    for (let i = 0; i < ly.r.length; i++) {
      const rv = ly.r[i]!;
      const bv = i < ly.bottom.length ? ly.bottom[i]! : 0;
      const top = rv + bv;
      if (Number.isFinite(top) && top > rHi) rHi = top;
      if (Number.isFinite(rv) && rv < rLo) rLo = rv;
    }
  }
  for (const th of cell.thresholds) {
    if (Number.isFinite(th.r) && th.r > rHi) rHi = th.r;
  }
  if (!Number.isFinite(rHi) || rHi <= rLo) rHi = rLo + 1;
  const outMin = cell.rmin !== null ? cell.rmin : Math.min(0, rLo);
  const outMax = cell.rmax !== null ? cell.rmax : rHi * 1.08;
  return [outMin, outMax <= outMin ? outMin + 1 : outMax];
}

function polarXY(
  cx: number,
  cy: number,
  rPx: number,
  thetaDeg: number,
  startAngle: number,
  clockwise: boolean,
): { x: number; y: number } {
  const angDeg = clockwise ? startAngle - thetaDeg : startAngle + thetaDeg;
  const rad = (angDeg * Math.PI) / 180;
  return { x: cx + rPx * Math.cos(rad), y: cy - rPx * Math.sin(rad) };
}

function rToPx(
  rVal: number,
  rMin: number,
  rMax: number,
  rInner: number,
  rOuter: number,
): number {
  const frac = Math.max(0, Math.min(1.05, (rVal - rMin) / Math.max(1e-9, rMax - rMin)));
  return rInner + frac * (rOuter - rInner);
}

function angleLabels(cell: PolarCellSpec): Array<[number, string]> {
  if (cell.compass) return COMPASS_LABELS.map((lbl, i) => [i * 45, lbl]);
  if (cell.theta_unit === "deg") return Array.from({ length: 8 }, (_, i) => [i * 45, `${i * 45}°`]);
  return RAD_LABELS.map((lbl, i) => [i * 45, lbl]);
}

function traceWedgePath(
  ctx: CanvasRenderingContext2D,
  cx: number,
  cy: number,
  r0Px: number,
  r1Px: number,
  thCenterDeg: number,
  widthDeg: number,
  startAngle: number,
  clockwise: boolean,
): void {
  const half = widthDeg * 0.5;
  const a0 = thCenterDeg - half;
  const a1 = thCenterDeg + half;
  const steps = Math.max(4, Math.ceil(widthDeg / 6));
  ctx.beginPath();
  for (let k = 0; k <= steps; k++) {
    const pt = polarXY(cx, cy, r1Px, a0 + ((a1 - a0) * k) / steps, startAngle, clockwise);
    if (k === 0) ctx.moveTo(pt.x, pt.y);
    else ctx.lineTo(pt.x, pt.y);
  }
  if (r0Px <= 0.5) {
    ctx.lineTo(cx, cy);
  } else {
    for (let k = steps; k >= 0; k--) {
      const pt = polarXY(cx, cy, r0Px, a0 + ((a1 - a0) * k) / steps, startAngle, clockwise);
      ctx.lineTo(pt.x, pt.y);
    }
  }
  ctx.closePath();
}

export function renderPolarChart(
  ctx: CanvasRenderingContext2D,
  cell: PolarCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  _playing: boolean,
  pointerWorld: { x: number; y: number } | null,
): void {
  const hover = smoothstep(rawHover);
  const uiScale = computeCardUiScale(rect.width, rect.height);
  const fscale = cs.font_scale * uiScale;
  const isRev = cs.variant === "reverse";
  const inkHex = isRev ? cs.reverse_ink : cs.text;
  const mutedHex = isRev ? cs.reverse_ink : cs.muted;

  renderCardSurfaceAndFrame(ctx, rect, cs, hover);

  let topY = rect.y + 14;
  if (cell.label) {
    ctx.font = `700 ${Math.max(10, Math.round(13.5 * fscale))}px ${cs.font}`;
    ctx.fillStyle = rgbaString(isRev ? inkHex : cs.accent, 0.96);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(cell.label, rect.x + 16, topY);
    topY += 22 * fscale;
  }

  const legItems = cell.show_legend
    ? cell.layers.filter((ly) => Boolean(ly.label)).slice(0, 4)
    : [];
  const localLegHits: LegendHitBox[] = [];
  if (legItems.length > 0) {
    ctx.font = `500 ${Math.max(8, Math.round(10 * fscale))}px ${cs.font}`;
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    let lx = rect.x + 16;
    const itemH = 16 * fscale;
    for (const ly of legItems) {
      const hidden = isLegendItemHidden(cell.id, ly.label);
      const tw = ctx.measureText(ly.label).width;
      const startX = lx;
      localLegHits.push({
        cellId: cell.id,
        label: ly.label,
        relX: startX - rect.x - 4,
        relY: topY - rect.y - 2,
        width: 16 + tw + 8,
        height: itemH,
      });
      ctx.save();
      if (hidden) ctx.globalAlpha *= 0.34;
      ctx.fillStyle = rgbaString(ly.color || cs.accent, 0.95);
      ctx.beginPath();
      ctx.roundRect(lx, topY + 3, 12, 4.5, 2);
      ctx.fill();
      lx += 16;
      ctx.fillStyle = rgbaString(inkHex, 0.9);
      ctx.fillText(ly.label, lx, topY);
      if (hidden) {
        const strikeY = topY + 5 * fscale;
        ctx.beginPath();
        ctx.strokeStyle = rgbaString(inkHex, 0.75);
        ctx.lineWidth = 1;
        ctx.moveTo(lx, strikeY);
        ctx.lineTo(lx + tw, strikeY);
        ctx.stroke();
      }
      ctx.restore();
      lx += tw + 14;
    }
    topY += 18 * fscale;
  }
  registerLegendHitBoxes(cell.id, localLegHits);

  const cx = rect.x + rect.width * 0.5;
  const availH = Math.max(40, rect.y + rect.height - topY - 16);
  const availW = Math.max(40, rect.width - 32);
  const rOuter = Math.max(18, Math.min(availW, availH) * 0.5 - 22 * fscale);
  const cy = topY + availH * 0.5;
  const rInner = rOuter * cell.inner_radius;

  const [rMin, rMax] = computePolarRBounds(cell);
  const rTicks = computeNiceTicks(rMin, rMax, 4).filter(
    (t) => t > rMin + 1e-6 && t <= rMax + 1e-6,
  );

  // Polar grid
  if (cell.show_grid) {
    ctx.save();
    if (rInner > 0.5) {
      ctx.beginPath();
      ctx.arc(cx, cy, rInner, 0, Math.PI * 2);
      ctx.strokeStyle = rgbaString(inkHex, 0.22);
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    for (const rt of rTicks) {
      const rp = rToPx(rt, rMin, rMax, rInner, rOuter);
      ctx.beginPath();
      ctx.arc(cx, cy, rp, 0, Math.PI * 2);
      ctx.strokeStyle = rgbaString(inkHex, 0.16);
      ctx.lineWidth = 1;
      ctx.stroke();
    }
    ctx.beginPath();
    ctx.arc(cx, cy, rOuter, 0, Math.PI * 2);
    ctx.strokeStyle = rgbaString(inkHex, 0.28);
    ctx.lineWidth = 1.2;
    ctx.stroke();

    ctx.font = `500 ${Math.max(8, Math.round(10 * fscale))}px ${cs.font}`;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    for (const [angDeg, tag] of angleLabels(cell)) {
      const p0 = polarXY(cx, cy, rInner, angDeg, cell.start_angle, cell.clockwise);
      const p1 = polarXY(cx, cy, rOuter, angDeg, cell.start_angle, cell.clockwise);
      ctx.strokeStyle = rgbaString(inkHex, 0.14);
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.moveTo(p0.x, p0.y);
      ctx.lineTo(p1.x, p1.y);
      ctx.stroke();

      const ptLbl = polarXY(cx, cy, rOuter + 13 * fscale, angDeg, cell.start_angle, cell.clockwise);
      ctx.fillStyle = rgbaString(mutedHex, 0.88);
      ctx.fillText(tag, ptLbl.x, ptLbl.y);
    }
    ctx.restore();
  }

  interface PolarHit {
    id: string;
    px: number;
    py: number;
    thetaDeg: number;
    rVal: number;
    label: string;
    color: string;
  }
  const hits: PolarHit[] = [];

  // Render layers
  for (let lIdx = 0; lIdx < cell.layers.length; lIdx++) {
    const ly: PolarLayerSpec = cell.layers[lIdx]!;
    const vis = ly.label ? getLegendItemVisibility(cell.id, ly.label) : 1;
    if (vis <= 0.01) continue;
    const n = Math.min(ly.theta.length, ly.r.length);
    if (n === 0) continue;
    const col = ly.color || cs.accent;
    ctx.save();
    if (vis < 0.995) {
      // Scale polar layer radially toward the origin (cx, cy)
      ctx.translate(cx, cy);
      ctx.scale(vis, vis);
      ctx.translate(-cx, -cy);
      ctx.globalAlpha *= 0.2 + 0.8 * vis;
    }

    if (ly.type === "bar") {
      for (let i = 0; i < n; i++) {
        const thD = ly.theta[i]!;
        const rv = ly.r[i]!;
        const b0 = i < ly.bottom.length ? ly.bottom[i]! : 0;
        const wD = i < ly.width.length ? ly.width[i]! : 25;
        const rp0 = rToPx(b0, rMin, rMax, rInner, rOuter);
        const rp1 = rToPx(b0 + rv, rMin, rMax, rInner, rOuter);
        const cI = i < ly.point_colors.length ? ly.point_colors[i]! : col;

        traceWedgePath(ctx, cx, cy, rp0, rp1, thD, wD, cell.start_angle, cell.clockwise);
        ctx.fillStyle = rgbaString(cI, ly.alpha * 0.78);
        ctx.fill();
        ctx.strokeStyle = rgbaString(cI, Math.min(1, ly.alpha + 0.08));
        ctx.lineWidth = 1;
        ctx.stroke();

        const midPt = polarXY(cx, cy, (rp0 + rp1) * 0.5, thD, cell.start_angle, cell.clockwise);
        hits.push({
          id: `b_${lIdx}_${i}`,
          px: midPt.x,
          py: midPt.y,
          thetaDeg: thD,
          rVal: rv,
          label: ly.label || "Sector",
          color: cI,
        });
      }
    } else if (ly.type === "scatter") {
      for (let i = 0; i < n; i++) {
        const thD = ly.theta[i]!;
        const rv = ly.r[i]!;
        const rp = rToPx(rv, rMin, rMax, rInner, rOuter);
        const pt = polarXY(cx, cy, rp, thD, cell.start_angle, cell.clockwise);
        const mr = (i < ly.sizes.length ? ly.sizes[i]! : 4.5) * uiScale;
        const cI = i < ly.point_colors.length ? ly.point_colors[i]! : col;

        ctx.beginPath();
        ctx.arc(pt.x, pt.y, mr, 0, Math.PI * 2);
        ctx.fillStyle = rgbaString(cI, ly.alpha);
        ctx.fill();
        ctx.lineWidth = 1;
        ctx.strokeStyle = "rgba(255,255,255,0.55)";
        ctx.stroke();

        hits.push({
          id: `s_${lIdx}_${i}`,
          px: pt.x,
          py: pt.y,
          thetaDeg: thD,
          rVal: rv,
          label: ly.label || "Point",
          color: cI,
        });
      }
    } else {
      const pts: Array<{ x: number; y: number; th: number; r: number }> = [];
      for (let i = 0; i < n; i++) {
        const thD = ly.theta[i]!;
        const rv = ly.r[i]!;
        const rp = rToPx(rv, rMin, rMax, rInner, rOuter);
        const pt = polarXY(cx, cy, rp, thD, cell.start_angle, cell.clockwise);
        pts.push({ x: pt.x, y: pt.y, th: thD, r: rv });
        hits.push({
          id: `l_${lIdx}_${i}`,
          px: pt.x,
          py: pt.y,
          thetaDeg: thD,
          rVal: rv,
          label: ly.label || "Curve",
          color: col,
        });
      }
      if (ly.fill && pts.length >= 3) {
        ctx.beginPath();
        pts.forEach((p, idx) => (idx === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
        ctx.closePath();
        ctx.fillStyle = rgbaString(col, ly.fill_alpha);
        ctx.fill();
      }
      if (pts.length >= 2) {
        ctx.save();
        ctx.beginPath();
        pts.forEach((p, idx) => (idx === 0 ? ctx.moveTo(p.x, p.y) : ctx.lineTo(p.x, p.y)));
        ctx.strokeStyle = rgbaString(col, ly.alpha);
        ctx.lineWidth = ly.linewidth;
        ctx.lineJoin = "round";
        ctx.lineCap = "round";
        if (ly.linestyle === "dashed") ctx.setLineDash([6, 4]);
        else if (ly.linestyle === "dotted") ctx.setLineDash([2, 3]);
        ctx.stroke();
        ctx.restore();
      }
    }
    ctx.restore();
  }

  // Radial thresholds
  for (const th of cell.thresholds) {
    const rp = rToPx(th.r, rMin, rMax, rInner, rOuter);
    ctx.save();
    ctx.beginPath();
    ctx.arc(cx, cy, rp, 0, Math.PI * 2);
    ctx.strokeStyle = rgbaString(th.color, 0.9);
    ctx.lineWidth = th.linewidth;
    ctx.setLineDash([5, 4]);
    ctx.stroke();
    ctx.setLineDash([]);
    if (th.label) {
      const lp = polarXY(cx, cy, rp, 315, 0, false);
      ctx.font = `700 ${Math.max(8, Math.round(10 * fscale))}px ${cs.font}`;
      const tw = ctx.measureText(th.label).width;
      const thH = Math.max(10, Math.round(11 * fscale));
      ctx.fillStyle = "rgba(15,23,42,0.82)";
      ctx.strokeStyle = rgbaString(th.color, 0.85);
      ctx.lineWidth = 1;
      ctx.beginPath();
      ctx.roundRect(lp.x - tw * 0.5 - 4, lp.y - thH * 0.5 - 2, tw + 8, thH + 4, 3.5);
      ctx.fill();
      ctx.stroke();
      ctx.fillStyle = "#f8fafc";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(th.label, lp.x, lp.y);
    }
    ctx.restore();
  }

  // Radial tick labels
  if (cell.show_grid) {
    ctx.save();
    ctx.font = `500 ${Math.max(8, Math.round(9.5 * fscale))}px ${cs.font}`;
    ctx.fillStyle = rgbaString(mutedHex, 0.72);
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    for (const rt of rTicks) {
      const rp = rToPx(rt, rMin, rMax, rInner, rOuter);
      const pt = polarXY(cx, cy, rp, 22.5, 0, false);
      ctx.fillText(formatTickNumber(rt), pt.x + 3, pt.y);
    }
    ctx.restore();
  }

  // Interactive sticky hover tooltip
  if (!pointerWorld || hits.length === 0) {
    clearStickyHoverTarget(cell.id);
    return;
  }
  const distCenter = Math.hypot(pointerWorld.x - cx, pointerWorld.y - cy);
  if (distCenter > rOuter + 14) {
    clearStickyHoverTarget(cell.id);
    return;
  }

  const target = resolveStickyHoverTarget<string, PolarHit>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      let best: PolarHit | null = null;
      let bestD = Infinity;
      for (const h of hits) {
        const d = Math.hypot(wx - h.px, wy - h.py);
        if (d <= 26 && d < bestD) {
          bestD = d;
          best = h;
        }
      }
      return best ? { id: best.id, target: best } : null;
    },
    (id) => hits.find((h) => h.id === id) ?? null,
  );
  if (!target) return;

  ctx.save();
  ctx.beginPath();
  ctx.arc(target.px, target.py, 5.2 * uiScale, 0, Math.PI * 2);
  ctx.fillStyle = "#ffffff";
  ctx.fill();
  ctx.lineWidth = 2;
  ctx.strokeStyle = target.color;
  ctx.stroke();
  ctx.restore();

  const thetaStr =
    cell.theta_unit === "deg"
      ? `${formatNumberValue(target.thetaDeg, 1)}°`
      : `${formatNumberValue((target.thetaDeg * Math.PI) / 180, 3)} rad (${formatNumberValue(target.thetaDeg, 1)}°)`;

  const tipArea: PlotArea = {
    x: rect.x + 8,
    y: rect.y + 8,
    width: rect.width - 16,
    height: rect.height - 16,
  };
  renderKeyValueTooltip(ctx, tipArea, {
    anchorX: target.px,
    anchorY: target.py,
    offsetX: 14,
    accentColor: target.color,
    title: target.label,
    rows: [
      ["θ", thetaStr],
      ["r", formatNumberValue(target.rVal, 3)],
    ],
    font: cs.font,
    alpha: Math.max(0.85, hover),
  });
}
