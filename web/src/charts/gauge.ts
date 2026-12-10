import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type GaugeCellSpec,
  type GaugeThresholdSpec,
  type IconSpec,
} from "../protocol";
import { MONOSPACE_STACK, rgbaString, smoothstep, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  getLegendItemVisibility,
  isLegendItemHidden,
  lightenHex,
  registerLegendHitBoxes,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  truncateCanvasText,
  type LegendHitBox,
  type PlotArea,
} from "./axis2d";
import { addRoundedRectSubpath, computeCardUiScale, renderCardSurfaceAndFrame } from "./base";

export function resolveGaugeThresholdColor(
  value: number,
  thresholds: GaugeThresholdSpec[],
  defaultColor: string,
): string {
  let active = defaultColor;
  for (const th of thresholds) {
    if (value >= th.value) active = th.color;
    else break;
  }
  return active;
}

function fmtGaugeValue(
  val: number,
  prefix: string,
  unit: string,
  precision: number | null,
): string {
  if (!Number.isFinite(val)) return `${prefix}—${unit}`;
  const num =
    precision !== null
      ? formatNumberValue(val, precision)
      : Math.abs(val - Math.round(val)) < 1e-6
        ? String(Math.round(val))
        : val.toFixed(1);
  return `${prefix}${num}${unit}`;
}

interface GaugeHoverHit {
  id: string;
  label: string;
  value: number;
  pct: number;
  delta?: number | null;
  refLabel?: string;
  color: string;
  x: number;
  y: number;
  w: number;
  h: number;
  anchorX: number;
  anchorY: number;
}

const gaugeNeedleState = new Map<
  string,
  { curAng: number; targetAng: number; lastMs: number; active: boolean }
>();

export function isAnyGaugeAnimating(): boolean {
  for (const st of gaugeNeedleState.values()) {
    if (st.active) return true;
  }
  return false;
}

function stepGaugeNeedleAngle(cellId: string, targetAng: number): number {
  const now = typeof performance !== "undefined" ? performance.now() : 0;
  const st = gaugeNeedleState.get(cellId);
  if (!st) {
    gaugeNeedleState.set(cellId, {
      curAng: targetAng,
      targetAng,
      lastMs: now,
      active: false,
    });
    return targetAng;
  }
  const dt = Math.min(0.05, Math.max(0.001, (now - st.lastMs) / 1000));
  st.lastMs = now;
  st.targetAng = targetAng;
  const diff = targetAng - st.curAng;
  if (Math.abs(diff) < 0.002) {
    st.curAng = targetAng;
    st.active = false;
  } else {
    st.curAng += diff * Math.min(1, dt * 11.5);
    st.active = true;
  }
  return st.curAng;
}

export function renderGaugeChart(
  ctx: CanvasRenderingContext2D,
  cell: GaugeCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  dpr = 1,
  iconsMap: Record<string, IconSpec> = {},
): void {
  const hover = smoothstep(rawHover);
  const uiScale = computeCardUiScale(rect.width, rect.height);
  const s = cs.font_scale * uiScale;
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const inkHex = isRev ? cs.reverse_ink : cs.text;
  const mutedHex = isRev ? cs.reverse_ink : cs.muted;
  const accentHex = isRev ? cs.reverse_ink : cs.accent;

  renderCardSurfaceAndFrame(ctx, rect, cs, hover);

  const items = cell.items;
  if (items.length === 0) return;

  const vmin = cell.min;
  const vmax = cell.max > cell.min ? cell.max : cell.min + 100;
  const spanV = Math.max(1e-9, vmax - vmin);
  const mergedIcons: Record<string, IconSpec> = { ...iconsMap, ...(cell.icons ?? {}) };
  const hits: GaugeHoverHit[] = [];

  const padX = 18 * s;
  let curY = rect.y + 14 * s;
  if (cell.label.trim()) {
    ctx.save();
    ctx.font = `700 ${Math.max(10, Math.round(13.5 * s))}px ${font}`;
    ctx.fillStyle = rgbaString(accentHex, 0.96);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(truncateCanvasText(ctx, cell.label, rect.width - padX * 2 - 20 * s), rect.x + padX, curY);
    if (cell.dynamic) {
      ctx.beginPath();
      ctx.arc(rect.x + rect.width - padX - 4, curY + 7 * s, 4, 0, Math.PI * 2);
      ctx.fillStyle = playing ? "#22c55e" : "#eab308";
      ctx.fill();
    }
    ctx.restore();
    curY += 24 * s;
  }

  const availW = Math.max(60 * s, rect.width - padX * 2);
  const availH = Math.max(60 * s, rect.y + rect.height - curY - 16 * s);

  if (cell.mode === "radial") {
    const nIt = items.length;
    const a0Rad = (cell.start_angle * Math.PI) / 180;
    const a1Rad = (cell.end_angle * Math.PI) / 180;
    const sweepRad = a1Rad - a0Rad;

    if (nIt > 1 && cell.concentric) {
      // Resolve reference ring (string label, integer index, numeric benchmark, or default 0)
      let refIdx = 0;
      let refVal = items[0]!.value;
      let refLbl = items[0]!.label || "Ref";
      if (typeof cell.reference === "string") {
        const found = items.findIndex((it) => it.label.trim() === cell.reference!.toString().trim());
        if (found >= 0) {
          refIdx = found;
          refVal = items[found]!.value;
          refLbl = items[found]!.label;
        }
      } else if (typeof cell.reference === "number") {
        if (Number.isInteger(cell.reference) && cell.reference >= 0 && cell.reference < nIt) {
          refIdx = cell.reference;
          refVal = items[refIdx]!.value;
          refLbl = items[refIdx]!.label;
        } else {
          refIdx = -1;
          refVal = cell.reference;
          refLbl = "Ref";
        }
      }

      // Compact interactive legend strip at top (with Grafana-style click filtering)
      const legBoxes: Array<{ idx: number; x: number; y: number; w: number; h: number }> = [];
      const globalLegHits: LegendHitBox[] = [];
      ctx.save();
      ctx.font = `700 ${Math.max(8.5, Math.round(10 * s))}px ${font}`;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      let lx = rect.x + padX;
      const ly = curY + 7 * s;
      items.forEach((it, ri) => {
        const tag = ri === refIdx ? `★ ${it.label}` : it.label;
        const tw = ctx.measureText(tag).width;
        const bw = 12 * s + tw + 8 * s;
        const vis = getLegendItemVisibility(cell.id, it.label);
        legBoxes.push({ idx: ri, x: lx - 3 * s, y: curY, w: bw, h: 16 * s });
        globalLegHits.push({
          cellId: cell.id,
          label: it.label,
          relX: lx - 3 * s - rect.x,
          relY: curY - rect.y,
          width: bw,
          height: 16 * s,
        });
        ctx.save();
        ctx.globalAlpha *= 0.34 + 0.66 * vis;
        ctx.beginPath();
        ctx.arc(lx + 4 * s, ly, 4 * s, 0, Math.PI * 2);
        ctx.fillStyle = it.color || accentHex;
        ctx.fill();
        ctx.fillStyle = rgbaString(inkHex, ri === refIdx ? 0.96 : 0.8);
        ctx.fillText(tag, lx + 11 * s, ly);
        if (vis < 0.99) {
          ctx.beginPath();
          ctx.strokeStyle = rgbaString(inkHex, 0.82);
          ctx.lineWidth = 1.1;
          ctx.moveTo(lx + 11 * s, ly);
          ctx.lineTo(lx + 11 * s + tw * (1 - vis), ly);
          ctx.stroke();
        }
        ctx.restore();
        lx += bw + 6 * s;
      });
      ctx.restore();
      registerLegendHitBoxes(cell.id, globalLegHits);
      curY += 20 * s;

      const cAvailH = Math.max(60 * s, rect.y + rect.height - curY - 14 * s);
      const cx = rect.x + rect.width * 0.5;
      const cy = curY + cAvailH * 0.56;
      const rOuter = Math.max(36 * s, Math.min(availW * 0.43, cAvailH * 0.48));
      const ringPitch = Math.min(18 * s, (rOuter * 0.58) / Math.max(1, nIt));
      const thick = Math.max(5.5 * s, ringPitch * 0.68);

      // Detect hovered ring (from legend or concentric annulus)
      let hoveredIdx = -1;
      if (pointerWorld) {
        for (const lb of legBoxes) {
          if (
            pointerWorld.x >= lb.x &&
            pointerWorld.x <= lb.x + lb.w &&
            pointerWorld.y >= lb.y &&
            pointerWorld.y <= lb.y + lb.h
          ) {
            hoveredIdx = lb.idx;
            break;
          }
        }
        if (hoveredIdx < 0) {
          const dist = Math.hypot(pointerWorld.x - cx, pointerWorld.y - cy);
          for (let ri = 0; ri < nIt; ri++) {
            if (isLegendItemHidden(cell.id, items[ri]!.label)) continue;
            const rI = rOuter - ri * ringPitch;
            if (Math.abs(dist - rI) <= ringPitch * 0.5) {
              hoveredIdx = ri;
              break;
            }
          }
        }
      }

      // Draw concentric rings from outermost (0) to innermost (nIt - 1)
      items.forEach((it, ri) => {
        const rI = rOuter - ri * ringPitch;
        if (rI < 16 * s) return;
        const vis = getLegendItemVisibility(cell.id, it.label);
        const frac = Math.max(0, Math.min(1, (it.value - vmin) / spanV)) * vis;
        const col = it.color || accentHex;
        const isRef = ri === refIdx;
        const isHov = ri === hoveredIdx;
        const dimMul = hoveredIdx >= 0 && !isHov && !isRef ? 0.35 : 1.0;

        ctx.save();
        ctx.beginPath();
        ctx.arc(cx, cy, rI, a0Rad, a1Rad);
        ctx.strokeStyle = rgbaString(mutedHex, (isRef || isHov ? 0.24 : 0.14) * dimMul * (0.25 + 0.75 * vis));
        ctx.lineWidth = thick;
        ctx.lineCap = "round";
        ctx.stroke();

        if (vis > 0.01 && frac > 0.002) {
          ctx.beginPath();
          ctx.arc(cx, cy, rI, a0Rad, a0Rad + sweepRad * frac);
          ctx.strokeStyle = rgbaString(col, (isHov || isRef ? 0.98 : 0.85) * dimMul * (0.2 + 0.8 * vis));
          ctx.lineWidth = thick * (isHov ? 1.2 : isRef ? 1.12 : 0.94);
          ctx.lineCap = "round";
          ctx.stroke();
        }
        ctx.restore();
      });

      // Reference dashed ghost ray when pointer pulls needle to another ring
      const refFrac = Math.max(0, Math.min(1, (refVal - vmin) / spanV));
      const refAng = a0Rad + sweepRad * refFrac;
      const activeIdx = hoveredIdx >= 0 ? hoveredIdx : refIdx;
      const activeVal = activeIdx >= 0 ? items[activeIdx]!.value : refVal;
      const activeLbl = activeIdx >= 0 ? items[activeIdx]!.label : refLbl;
      const activeCol =
        activeIdx >= 0 ? (items[activeIdx]!.color || accentHex) : accentHex;
      const targetFrac = Math.max(0, Math.min(1, (activeVal - vmin) / spanV));
      const targetAng = a0Rad + sweepRad * targetFrac;
      const needleAng = stepGaugeNeedleAngle(cell.id, targetAng);

      ctx.save();
      if (hoveredIdx >= 0 && hoveredIdx !== refIdx) {
        const refCol = refIdx >= 0 ? (items[refIdx]!.color || accentHex) : mutedHex;
        ctx.beginPath();
        ctx.setLineDash([4 * s, 3 * s]);
        ctx.moveTo(cx, cy);
        ctx.lineTo(
          cx + (rOuter + thick * 0.6) * Math.cos(refAng),
          cy + (rOuter + thick * 0.6) * Math.sin(refAng),
        );
        ctx.strokeStyle = rgbaString(refCol, 0.55);
        ctx.lineWidth = 1.5 * s;
        ctx.stroke();
        ctx.setLineDash([]);
      }

      // Magnetic comparator needle cutting cleanly across ALL concentric rings
      const nx = cx + (rOuter + thick * 0.55) * Math.cos(needleAng);
      const ny = cy + (rOuter + thick * 0.55) * Math.sin(needleAng);
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.lineTo(nx, ny);
      ctx.strokeStyle = rgbaString(inkHex, 0.94);
      ctx.lineWidth = Math.max(2, 2.4 * s);
      ctx.lineCap = "round";
      ctx.stroke();

      // Glowing beacon dot on the active ring
      const beaconR = rOuter - (activeIdx >= 0 ? activeIdx * ringPitch : 0);
      const bx = cx + beaconR * Math.cos(needleAng);
      const by = cy + beaconR * Math.sin(needleAng);
      ctx.beginPath();
      ctx.arc(bx, by, Math.max(4 * s, thick * 0.58), 0, Math.PI * 2);
      ctx.fillStyle = activeCol;
      ctx.fill();
      ctx.strokeStyle = "rgba(255, 255, 255, 0.95)";
      ctx.lineWidth = 1.5;
      ctx.stroke();

      // Center pivot cap
      ctx.beginPath();
      ctx.arc(cx, cy, Math.max(4.5 * s, rOuter * 0.065), 0, Math.PI * 2);
      ctx.fillStyle = activeCol;
      ctx.fill();
      ctx.strokeStyle = rgbaString(inkHex, 0.9);
      ctx.lineWidth = 1.4;
      ctx.stroke();

      // Center readout: value + label (+ signed delta vs reference when hovering another ring!)
      const valTxt = fmtGaugeValue(activeVal, cell.prefix, cell.unit, cell.precision);
      ctx.font = `700 ${Math.max(11, Math.round(rOuter * 0.25))}px ${MONOSPACE_STACK}`;
      ctx.fillStyle = rgbaString(isRev ? inkHex : activeCol, 0.98);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(valTxt, cx, cy + rOuter * 0.28);

      ctx.font = `700 ${Math.max(8.5, Math.round(10 * s))}px ${font}`;
      if (hoveredIdx >= 0 && hoveredIdx !== refIdx) {
        const delta = activeVal - refVal;
        const sign = delta >= 0 ? "+" : "";
        const dTxt = `${activeLbl} (${sign}${fmtGaugeValue(delta, "", cell.unit, 1)} vs ${refLbl})`;
        ctx.fillStyle = rgbaString(delta >= 0 ? "#22c55e" : "#f43f5e", 0.95);
        ctx.fillText(truncateCanvasText(ctx, dTxt, rOuter * 1.9), cx, cy + rOuter * 0.48);
      } else {
        ctx.fillStyle = rgbaString(mutedHex, 0.9);
        ctx.fillText(`★ ${activeLbl}`, cx, cy + rOuter * 0.48);
      }
      ctx.restore();
      return;
    }

    const slotW = availW / Math.max(1, nIt);

    items.forEach((it, idx) => {
      const cx = rect.x + padX + (idx + 0.5) * slotW;
      const cy = curY + availH * 0.55;
      const rad = Math.max(24 * s, Math.min(slotW * 0.42, availH * 0.48));
      const thick = Math.max(7 * s, rad * 0.22);
      const frac = Math.max(0, Math.min(1, (it.value - vmin) / spanV));
      const col = it.color || resolveGaugeThresholdColor(it.value, cell.thresholds, accentHex);

      ctx.save();
      // Background track
      ctx.beginPath();
      ctx.arc(cx, cy, rad, a0Rad, a1Rad);
      ctx.strokeStyle = rgbaString(mutedHex, 0.2);
      ctx.lineWidth = thick;
      ctx.lineCap = "round";
      ctx.stroke();

      // Optional outer thin threshold rim
      if (cell.show_thresholds && cell.thresholds.length > 0) {
        const thR = rad + thick * 0.68;
        const thW = Math.max(2.2 * s, thick * 0.22);
        for (let ti = 0; ti < cell.thresholds.length; ti++) {
          const th = cell.thresholds[ti]!;
          const tv0 = Math.max(vmin, th.value);
          const tv1 = ti + 1 < cell.thresholds.length ? cell.thresholds[ti + 1]!.value : vmax;
          const f0 = Math.max(0, Math.min(1, (tv0 - vmin) / spanV));
          const f1 = Math.max(0, Math.min(1, (tv1 - vmin) / spanV));
          if (f1 > f0 + 1e-4) {
            ctx.beginPath();
            ctx.arc(cx, cy, thR, a0Rad + sweepRad * f0, a0Rad + sweepRad * f1);
            ctx.strokeStyle = rgbaString(th.color, 0.72);
            ctx.lineWidth = thW;
            ctx.lineCap = "butt";
            ctx.stroke();
          }
        }
      }

      // Active value arc
      if (frac > 0.002) {
        ctx.beginPath();
        ctx.arc(cx, cy, rad, a0Rad, a0Rad + sweepRad * frac);
        ctx.strokeStyle = rgbaString(col, 0.96);
        ctx.lineWidth = thick;
        ctx.lineCap = "round";
        ctx.stroke();
      }

      // Optional needle
      if (cell.needle) {
        const ang = a0Rad + sweepRad * frac;
        const nx = cx + (rad - thick * 0.3) * Math.cos(ang);
        const ny = cy + (rad - thick * 0.3) * Math.sin(ang);
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.lineTo(nx, ny);
        ctx.strokeStyle = rgbaString(inkHex, 0.92);
        ctx.lineWidth = Math.max(2, 2.4 * s);
        ctx.lineCap = "round";
        ctx.stroke();

        ctx.beginPath();
        ctx.arc(cx, cy, Math.max(4 * s, rad * 0.08), 0, Math.PI * 2);
        ctx.fillStyle = col;
        ctx.fill();
        ctx.strokeStyle = rgbaString(inkHex, 0.85);
        ctx.lineWidth = 1.3;
        ctx.stroke();
      }

      // Centered value readout
      const valTxt = fmtGaugeValue(it.value, cell.prefix, cell.unit, cell.precision);
      ctx.font = `700 ${Math.max(12, Math.round(rad * 0.34))}px ${MONOSPACE_STACK}`;
      ctx.fillStyle = rgbaString(isRev ? inkHex : col, 0.98);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(valTxt, cx, cy + (cell.needle ? rad * 0.28 : 0));

      const subLbl = it.label.trim();
      if (subLbl && (nIt > 1 || subLbl !== cell.label.trim())) {
        ctx.font = `700 ${Math.max(9, Math.round(11 * s))}px ${font}`;
        ctx.fillStyle = rgbaString(mutedHex, 0.88);
        ctx.fillText(truncateCanvasText(ctx, subLbl, slotW - 16 * s), cx, cy + rad * 0.62);
      }

      // Min / Max endpoint ticks
      ctx.font = `500 ${Math.max(8, Math.round(9.5 * s))}px ${font}`;
      ctx.fillStyle = rgbaString(mutedHex, 0.72);
      for (const [ev, angR] of [
        [vmin, a0Rad],
        [vmax, a1Rad],
      ] as const) {
        const ex = cx + (rad + thick * 0.1) * Math.cos(angR);
        const ey = cy + (rad + thick * 0.1) * Math.sin(angR) + thick * 0.72 + 8 * s;
        ctx.fillText(
          fmtGaugeValue(ev, "", "", Math.abs(ev - Math.round(ev)) < 1e-6 ? 0 : 1),
          ex,
          ey,
        );
      }
      ctx.restore();

      hits.push({
        id: `g_${idx}`,
        label: subLbl || cell.label || `Gauge ${idx + 1}`,
        value: it.value,
        pct: frac * 100,
        color: col,
        x: cx - rad - thick,
        y: cy - rad - thick,
        w: (rad + thick) * 2,
        h: (rad + thick) * 2,
        anchorX: cx,
        anchorY: cy - rad * 0.35,
      });
    });
  } else if (cell.orientation === "h") {
    // Horizontal linear / LCD bar gauge
    const nIt = items.length;
    const rowH = Math.min(52 * s, availH / Math.max(1, nIt));
    const barH = Math.max(12 * s, Math.min(24 * s, rowH * 0.56));
    const hasIc = items.some((it) => Boolean(it.icon_id && mergedIcons[it.icon_id]));
    const lblColW = Math.min(availW * 0.28, (hasIc ? 98 : 74) * s);
    const valColW = Math.min(availW * 0.22, 64 * s);
    const barX0 = rect.x + padX + lblColW + 8 * s;
    const barW = Math.max(40 * s, availW - lblColW - valColW - 16 * s);
    const startY = curY + Math.max(0, (availH - rowH * nIt) * 0.5);

    items.forEach((it, idx) => {
      const ry = startY + (idx + 0.5) * rowH;
      const frac = Math.max(0, Math.min(1, (it.value - vmin) / spanV));
      const col = it.color || resolveGaugeThresholdColor(it.value, cell.thresholds, accentHex);

      ctx.save();
      let txLbl = rect.x + padX;
      if (it.icon_id && mergedIcons[it.icon_id]) {
        drawIconCanvas(ctx, mergedIcons[it.icon_id]!, rect.x + padX + 9 * s, ry, 7.5 * s, col, 1, false, dpr);
        txLbl += 22 * s;
      }
      ctx.font = `700 ${Math.max(9.5, Math.round(11.5 * s))}px ${font}`;
      ctx.fillStyle = rgbaString(inkHex, 0.92);
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(truncateCanvasText(ctx, it.label, lblColW - (txLbl - (rect.x + padX)) - 4 * s), txLbl, ry);

      const by0 = ry - barH * 0.5;
      if (cell.bar_style === "lcd") {
        const nSegs = Math.max(6, cell.segments);
        const gap = Math.max(1.5 * s, barW * 0.012);
        const segW = (barW - gap * (nSegs - 1)) / nSegs;
        const lit = Math.round(frac * nSegs);
        for (let si = 0; si < nSegs; si++) {
          const sx0 = barX0 + si * (segW + gap);
          const sv = vmin + spanV * ((si + 0.5) / nSegs);
          const scol =
            cell.thresholds.length > 0
              ? resolveGaugeThresholdColor(sv, cell.thresholds, col)
              : col;
          ctx.beginPath();
          addRoundedRectSubpath(ctx, sx0, by0, segW, barH, Math.max(1.5 * s, segW * 0.2));
          ctx.fillStyle = rgbaString(scol, si < lit ? 0.94 : 0.14);
          ctx.fill();
        }
      } else {
        ctx.beginPath();
        addRoundedRectSubpath(ctx, barX0, by0, barW, barH, barH * 0.3);
        ctx.fillStyle = rgbaString(mutedHex, 0.16);
        ctx.fill();

        const fw = barW * frac;
        if (fw > 1.5 * s) {
          ctx.beginPath();
          addRoundedRectSubpath(ctx, barX0, by0, fw, barH, Math.min(barH * 0.3, fw * 0.45));
          if (cell.bar_style === "gradient") {
            const grad = ctx.createLinearGradient(barX0, 0, barX0 + barW, 0);
            if (cell.thresholds.length >= 2) {
              for (const th of cell.thresholds) {
                const stop = Math.max(0, Math.min(1, (th.value - vmin) / spanV));
                grad.addColorStop(stop, rgbaString(th.color, 0.94));
              }
              grad.addColorStop(1, rgbaString(cell.thresholds[cell.thresholds.length - 1]!.color, 0.96));
            } else {
              grad.addColorStop(0, rgbaString(lightenHex(col, 0.18), 0.85));
              grad.addColorStop(1, rgbaString(col, 0.96));
            }
            ctx.fillStyle = grad;
          } else {
            ctx.fillStyle = rgbaString(col, 0.92);
          }
          ctx.fill();
        }
      }

      const valTxt = fmtGaugeValue(it.value, cell.prefix, cell.unit, cell.precision);
      ctx.font = `700 ${Math.max(10, Math.round(12 * s))}px ${MONOSPACE_STACK}`;
      ctx.fillStyle = rgbaString(isRev ? inkHex : col, 0.96);
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      ctx.fillText(valTxt, rect.x + rect.width - padX, ry);
      ctx.restore();

      hits.push({
        id: `g_${idx}`,
        label: it.label || cell.label || `Bar ${idx + 1}`,
        value: it.value,
        pct: frac * 100,
        color: col,
        x: rect.x + padX,
        y: ry - rowH * 0.45,
        w: availW,
        h: rowH * 0.9,
        anchorX: barX0 + barW * frac,
        anchorY: ry,
      });
    });
  } else {
    // Vertical bar / LCD gauge
    const nIt = items.length;
    const colSlot = availW / Math.max(1, nIt);
    const barW = Math.max(14 * s, Math.min(42 * s, colSlot * 0.48));
    const barY0 = curY + 22 * s;
    const barH = Math.max(40 * s, availH - 46 * s);

    items.forEach((it, idx) => {
      const cx = rect.x + padX + (idx + 0.5) * colSlot;
      const frac = Math.max(0, Math.min(1, (it.value - vmin) / spanV));
      const col = it.color || resolveGaugeThresholdColor(it.value, cell.thresholds, accentHex);
      const bx0 = cx - barW * 0.5;

      ctx.save();
      if (cell.bar_style === "lcd") {
        const nSegs = Math.max(6, cell.segments);
        const gap = Math.max(1.5 * s, barH * 0.015);
        const segH = (barH - gap * (nSegs - 1)) / nSegs;
        const lit = Math.round(frac * nSegs);
        for (let si = 0; si < nSegs; si++) {
          const sy1 = barY0 + barH - si * (segH + gap);
          const sy0 = sy1 - segH;
          const sv = vmin + spanV * ((si + 0.5) / nSegs);
          const scol =
            cell.thresholds.length > 0
              ? resolveGaugeThresholdColor(sv, cell.thresholds, col)
              : col;
          ctx.beginPath();
          addRoundedRectSubpath(ctx, bx0, sy0, barW, segH, Math.max(1.5 * s, segH * 0.2));
          ctx.fillStyle = rgbaString(scol, si < lit ? 0.94 : 0.14);
          ctx.fill();
        }
      } else {
        ctx.beginPath();
        addRoundedRectSubpath(ctx, bx0, barY0, barW, barH, barW * 0.25);
        ctx.fillStyle = rgbaString(mutedHex, 0.16);
        ctx.fill();
        const fh = barH * frac;
        if (fh > 1.5 * s) {
          ctx.beginPath();
          addRoundedRectSubpath(ctx, bx0, barY0 + barH - fh, barW, fh, Math.min(barW * 0.25, fh * 0.45));
          if (cell.bar_style === "gradient") {
            const grad = ctx.createLinearGradient(0, barY0 + barH, 0, barY0);
            if (cell.thresholds.length >= 2) {
              for (const th of cell.thresholds) {
                const stop = Math.max(0, Math.min(1, (th.value - vmin) / spanV));
                grad.addColorStop(stop, rgbaString(th.color, 0.94));
              }
              grad.addColorStop(1, rgbaString(cell.thresholds[cell.thresholds.length - 1]!.color, 0.96));
            } else {
              grad.addColorStop(0, rgbaString(lightenHex(col, 0.18), 0.85));
              grad.addColorStop(1, rgbaString(col, 0.96));
            }
            ctx.fillStyle = grad;
          } else {
            ctx.fillStyle = rgbaString(col, 0.92);
          }
          ctx.fill();
        }
      }

      const valTxt = fmtGaugeValue(it.value, cell.prefix, cell.unit, cell.precision);
      ctx.font = `700 ${Math.max(9.5, Math.round(11.5 * s))}px ${MONOSPACE_STACK}`;
      ctx.fillStyle = rgbaString(isRev ? inkHex : col, 0.96);
      ctx.textAlign = "center";
      ctx.textBaseline = "bottom";
      ctx.fillText(valTxt, cx, barY0 - 6 * s);

      ctx.font = `700 ${Math.max(9, Math.round(11 * s))}px ${font}`;
      ctx.fillStyle = rgbaString(inkHex, 0.9);
      ctx.textBaseline = "top";
      ctx.fillText(truncateCanvasText(ctx, it.label, colSlot - 8 * s), cx, barY0 + barH + 8 * s);
      ctx.restore();

      hits.push({
        id: `g_${idx}`,
        label: it.label || cell.label || `Bar ${idx + 1}`,
        value: it.value,
        pct: frac * 100,
        color: col,
        x: cx - colSlot * 0.45,
        y: barY0,
        w: colSlot * 0.9,
        h: barH,
        anchorX: cx,
        anchorY: barY0 + barH * (1 - frac),
      });
    });
  }

  // Sticky hover tooltip
  if (!pointerWorld || rawHover <= 0.01) {
    if (!pointerWorld) clearStickyHoverTarget(cell.id);
    return;
  }
  const active = resolveStickyHoverTarget<string, GaugeHoverHit>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      for (const h of hits) {
        if (wx >= h.x && wx <= h.x + h.w && wy >= h.y && wy <= h.y + h.h) {
          return { id: h.id, target: h };
        }
      }
      return null;
    },
    (id) => hits.find((h) => h.id === id) ?? null,
  );
  if (!active) return;

  const tipArea: PlotArea = {
    x: rect.x + 8,
    y: rect.y + 8,
    width: rect.width - 16,
    height: rect.height - 16,
  };
  renderKeyValueTooltip(ctx, tipArea, {
    anchorX: active.anchorX,
    anchorY: active.anchorY,
    offsetX: 12,
    accentColor: active.color,
    title: active.label,
    rows: [
      ["Value", fmtGaugeValue(active.value, cell.prefix, cell.unit, cell.precision)],
      ["Range", `${fmtGaugeValue(vmin, "", "", 0)} – ${fmtGaugeValue(vmax, "", "", 0)}`],
      ["Fill", `${active.pct.toFixed(1)}%`],
    ],
    font,
    alpha: Math.max(0.86, hover),
  });
}
