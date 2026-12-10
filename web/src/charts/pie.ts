import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type IconSpec,
  type PieCellSpec,
  type PieLabelMode,
  type PieSliceItem,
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
  getLegendItemVisibility,
  isLegendItemHidden,
  lightenHex,
  pickSeriesColor,
  registerLegendHitBoxes,
  resolveStickyHoverTarget,
  truncateCanvasText,
  type LegendHitBox,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
} from "./base";

interface PieSliceTrack {
  smoothVal: number;
  smoothHover: number;
}

interface PieAnimEntry {
  byUid: Map<string, PieSliceTrack>;
  lastMs: number;
  animating: boolean;
}

export interface PieSteppedState {
  values: number[];
  shares: number[];
  startDegs: number[];
  endDegs: number[];
  hoverAmounts: number[];
  total: number;
  animating: boolean;
}

const pieAnimMap = new Map<string, PieAnimEntry>();

export function resetAllPieAnimations(): void {
  pieAnimMap.clear();
}

export function isAnyPieAnimating(): boolean {
  for (const entry of pieAnimMap.values()) {
    if (entry.animating) return true;
  }
  return false;
}

/**
 * Steps per-slice smoothed values at 60 FPS so shrinking a slice progressively expands
 * all remaining slices (`sum(shares) === 1.0` at every frame, zero angular teleportation).
 */
export function stepPieAnimationState(
  cell: PieCellSpec,
  hoveredUid: string | null,
  nowMs: number,
): PieSteppedState {
  let entry = pieAnimMap.get(cell.id);
  const isFirst = !entry;
  if (!entry) {
    entry = { byUid: new Map(), lastMs: nowMs, animating: false };
    pieAnimMap.set(cell.id, entry);
  }

  const dt = isFirst
    ? 0
    : Math.min(0.1, Math.max(0.001, (nowMs - entry.lastMs) / 1000));
  entry.lastMs = nowMs;

  const rate = Math.max(4.5, 2.8 / Math.max(0.08, cell.transition_duration || 0.45));
  const alphaV = isFirst ? 1 : 1 - Math.exp(-dt * rate);
  const alphaH = isFirst ? 1 : 1 - Math.exp(-dt * 16);

  const activeUids = new Set(cell.slices.map((s) => s.uid));
  for (const k of Array.from(entry.byUid.keys())) {
    if (!activeUids.has(k)) entry.byUid.delete(k);
  }

  let animating = false;
  const rawTotal = cell.slices.reduce((acc, s) => acc + Math.max(0, s.value), 0);

  const values: number[] = [];
  const hoverAmounts: number[] = [];

  for (const sl of cell.slices) {
    // Support callers updating either `sl.value` or `sl.share` directly
    const targetVal = Math.max(0, sl.value);
    let tr = entry.byUid.get(sl.uid);
    if (!tr) {
      // Newly added slice after mount blooms smoothly from 0
      tr = {
        smoothVal: isFirst ? targetVal : 0,
        smoothHover: hoveredUid === sl.uid ? (isFirst ? 1 : 0) : 0,
      };
      entry.byUid.set(sl.uid, tr);
      if (!isFirst && targetVal > 1e-6) animating = true;
    } else if (!isFirst) {
      const diffV = targetVal - tr.smoothVal;
      const tol = Math.max(1e-5, rawTotal * 0.0006);
      if (Math.abs(diffV) <= tol) {
        tr.smoothVal = targetVal;
      } else {
        tr.smoothVal += diffV * alphaV;
        animating = true;
      }

      const targetH = hoveredUid === sl.uid ? 1 : 0;
      const diffH = targetH - tr.smoothHover;
      if (Math.abs(diffH) <= 0.005) {
        tr.smoothHover = targetH;
      } else {
        tr.smoothHover += diffH * alphaH;
        animating = true;
      }
    }

    values.push(Math.max(0, tr.smoothVal));
    hoverAmounts.push(tr.smoothHover);
  }

  const total = values.reduce((a, b) => a + b, 0);
  const n = cell.slices.length;
  const shares = values.map((v) =>
    total > 1e-12 ? v / total : 1 / Math.max(1, n),
  );

  const dir = cell.clockwise ? -1 : 1;
  let curDeg = cell.start_angle;
  const startDegs: number[] = [];
  const endDegs: number[] = [];
  for (const sh of shares) {
    const span = 360 * sh * dir;
    startDegs.push(curDeg);
    endDegs.push(curDeg + span);
    curDeg += span;
  }

  entry.animating = animating;
  return {
    values,
    shares,
    startDegs,
    endDegs,
    hoverAmounts,
    total,
    animating,
  };
}

function polarToCanvas(
  cx: number,
  cy: number,
  r: number,
  deg: number,
): { x: number; y: number } {
  const rad = (deg * Math.PI) / 180;
  return { x: cx + r * Math.cos(rad), y: cy - r * Math.sin(rad) };
}

function degToCanvasRad(deg: number): number {
  return (-deg * Math.PI) / 180;
}

function angleInSweep(degPt: number, startDeg: number, endDeg: number): boolean {
  const span = endDeg - startDeg;
  if (Math.abs(span) >= 359.99) return true;
  if (Math.abs(span) <= 1e-6) return false;
  if (span < 0) {
    const d = (((startDeg - degPt) % 360) + 360) % 360;
    return d <= Math.abs(span) + 1e-4;
  }
  const d = (((degPt - startDeg) % 360) + 360) % 360;
  return d <= span + 1e-4;
}

function formatSliceBadge(
  label: string,
  val: number,
  share: number,
  mode: PieLabelMode,
  precision: number | null,
  unit: string,
): string {
  const pctVal = share * 100;
  const pctPrec =
    typeof precision === "number" && precision >= 0
      ? precision
      : pctVal > 0 && pctVal < 10 && Math.abs(pctVal - Math.round(pctVal)) >= 0.05
        ? 1
        : 0;
  const pctStr = `${pctVal.toFixed(pctPrec)}%`;
  if (mode === "percent") return pctStr;
  if (mode === "value") return `${formatNumberValue(val, precision, "")}${unit}`;
  if (mode === "label") return label;
  if (mode === "label_percent") return `${label} · ${pctStr}`;
  return "";
}

interface CalloutEntry {
  p0: { x: number; y: number };
  p1: { x: number; y: number };
  y: number;
  text: string;
  color: string;
}

function relaxCallouts(
  items: CalloutEntry[],
  yMin: number,
  yMax: number,
  minGap: number,
): void {
  if (items.length <= 1) {
    if (items[0]) items[0].y = Math.max(yMin, Math.min(yMax, items[0].y));
    return;
  }
  items.sort((a, b) => a.y - b.y);
  items[0]!.y = Math.max(yMin, items[0]!.y);
  for (let i = 1; i < items.length; i++) {
    if (items[i]!.y < items[i - 1]!.y + minGap) {
      items[i]!.y = items[i - 1]!.y + minGap;
    }
  }
  if (items[items.length - 1]!.y > yMax) {
    items[items.length - 1]!.y = yMax;
    for (let i = items.length - 2; i >= 0; i--) {
      if (items[i]!.y > items[i + 1]!.y - minGap) {
        items[i]!.y = Math.max(yMin, items[i + 1]!.y - minGap);
      }
    }
  }
}

function traceSectorPath(
  ctx: CanvasRenderingContext2D,
  cx: number,
  cy: number,
  rIn: number,
  rOut: number,
  a0Deg: number,
  a1Deg: number,
  padDeg: number,
): { sDeg: number; eDeg: number } | null {
  const span = a1Deg - a0Deg;
  const absSpan = Math.abs(span);
  if (absSpan < 0.06) return null;

  const sign = span >= 0 ? 1 : -1;
  const effPad = absSpan < 359.5 ? Math.min(absSpan * 0.28, padDeg) : 0;
  const sDeg = a0Deg + sign * effPad * 0.5;
  const eDeg = a1Deg - sign * effPad * 0.5;
  const anticlockwiseCanvas = span > 0;

  ctx.beginPath();
  if (rIn <= 1) {
    const midDeg = 0.5 * (sDeg + eDeg);
    const apexOff = effPad > 0.1 ? rOut * ((effPad * Math.PI) / 180) * 0.42 : 0;
    const apex = polarToCanvas(cx, cy, apexOff, midDeg);
    ctx.moveTo(apex.x, apex.y);
    ctx.arc(
      cx,
      cy,
      rOut,
      degToCanvasRad(sDeg),
      degToCanvasRad(eDeg),
      anticlockwiseCanvas,
    );
    ctx.closePath();
  } else {
    const innerPadScale = Math.min(2.4, rOut / Math.max(8, rIn));
    const effInPad = Math.min(absSpan * 0.34, effPad * innerPadScale);
    const siDeg = a0Deg + sign * effInPad * 0.5;
    const eiDeg = a1Deg - sign * effInPad * 0.5;
    ctx.arc(
      cx,
      cy,
      rOut,
      degToCanvasRad(sDeg),
      degToCanvasRad(eDeg),
      anticlockwiseCanvas,
    );
    ctx.arc(
      cx,
      cy,
      rIn,
      degToCanvasRad(eiDeg),
      degToCanvasRad(siDeg),
      !anticlockwiseCanvas,
    );
    ctx.closePath();
  }
  return { sDeg, eDeg };
}

interface PlacedPieSlice {
  idx: number;
  slice: PieSliceItem;
  value: number;
  share: number;
  a0: number;
  a1: number;
  midDeg: number;
  scx: number;
  scy: number;
  rIn: number;
  rOut: number;
  color: string;
}

export function renderPieChart(
  ctx: CanvasRenderingContext2D,
  cell: PieCellSpec,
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
  const isMono = cs.variant === "text";
  const font = isMono ? MONOSPACE_STACK : cs.font;
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const padX = 20 * s;
  const padY = 13 * s;

  // Header & Live Status Dot
  const hasTitle = cell.label.trim().length > 0;
  const hasHeader = hasTitle || cell.dynamic;
  ctx.save();
  if (hasTitle) {
    ctx.font = `700 ${Math.round(14 * s)}px ${font}`;
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    const badgeRes = cell.dynamic ? (isMono ? 72 : 28) * s : 0;
    const fitTitle = truncateCanvasText(
      ctx,
      cell.label,
      rect.width - padX * 2 - badgeRes,
    );
    ctx.fillStyle = rgbaString(txtBase, cs.text_opacity);
    ctx.fillText(fitTitle, rect.x + padX, rect.y + padY);
  }
  if (cell.dynamic) {
    if (isMono) {
      ctx.font = `700 11px ${MONOSPACE_STACK}`;
      ctx.textAlign = "right";
      ctx.textBaseline = "top";
      ctx.fillStyle = playing ? "#22c55e" : "#eab308";
      ctx.fillText(
        playing ? "● LIVE" : "⏸ PAUSE",
        rect.x + rect.width - padX,
        rect.y + padY + 1,
      );
    } else {
      ctx.beginPath();
      ctx.arc(
        rect.x + rect.width - padX - 4,
        rect.y + padY + 7 * s,
        4.2,
        0,
        Math.PI * 2,
      );
      ctx.fillStyle = isRev
        ? rgbaString(cs.reverse_ink, 0.85)
        : playing
          ? "#22c55e"
          : "#eab308";
      ctx.fill();
    }
  }
  ctx.restore();

  const slices = cell.slices;
  if (slices.length === 0) {
    if (!pointerWorld) clearStickyHoverTarget(cell.id);
    return;
  }

  let topY = rect.y + (hasHeader ? 38 : 14) * s;
  let botY = rect.y + rect.height - 14 * s;
  const leftX = rect.x + padX;
  let rightX = rect.x + rect.width - padX;

  let effLeg = cell.legend;
  if (effLeg === "right" && rightX - leftX < 310 * s) {
    effLeg = "bottom";
  }

  let legBox: { x: number; y: number; w: number; h: number } | null = null;
  if (effLeg === "right") {
    const legW = Math.min((rightX - leftX) * 0.38, 195 * s);
    legBox = { x: rightX - legW, y: topY, w: legW, h: botY - topY };
    rightX -= legW + 10 * s;
  } else if (effLeg === "bottom") {
    const colsEst = rightX - leftX < 420 * s ? 2 : 3;
    const nRows = Math.max(1, Math.ceil(slices.length / colsEst));
    const legH = nRows * 20 * s + 6 * s;
    legBox = { x: leftX, y: botY - legH, w: rightX - leftX, h: legH };
    botY -= legH + 6 * s;
  } else if (effLeg === "top") {
    const colsEst = rightX - leftX < 420 * s ? 2 : 3;
    const nRows = Math.max(1, Math.ceil(slices.length / colsEst));
    const legH = nRows * 20 * s + 6 * s;
    legBox = { x: leftX, y: topY, w: rightX - leftX, h: legH };
    topY += legH + 6 * s;
  }

  const availW = Math.max(48 * s, rightX - leftX);
  const availH = Math.max(48 * s, botY - topY);
  const cx = leftX + availW * 0.5;
  const cy = topY + availH * 0.5;

  const icLookup = { ...iconsLookup, ...(cell.icons ?? {}) };
  const hasIcons = slices.some((sl) => Boolean(sl.icon_id && icLookup[sl.icon_id]));
  const maxExpl = slices.reduce((m, sl) => Math.max(m, sl.explode), 0);
  const marginFactor = cell.callout ? 0.66 : hasIcons ? 0.78 : 0.88;
  const baseROut =
    (Math.min(availW * (cell.callout ? 0.4 : 0.46), availH * 0.46) *
      marginFactor) /
    (1 + maxExpl);
  const rOut = Math.max(22 * s, baseROut);
  const rIn = rOut * cell.inner_radius;

  const nowMs = typeof performance !== "undefined" ? performance.now() : 0;

  // Read current smoothed angles (without advancing `lastMs`) to resolve sticky hover target first
  const curAnim = pieAnimMap.get(cell.id);
  const hitVals = slices.map(
    (sl) => curAnim?.byUid.get(sl.uid)?.smoothVal ?? Math.max(0, sl.value),
  );
  const hitTot = hitVals.reduce((a, b) => a + b, 0);
  const hitDir = cell.clockwise ? -1 : 1;
  let hitCurDeg = cell.start_angle;
  const tentative: PlacedPieSlice[] = slices.map((sl, idx) => {
    const share = hitTot > 1e-12 ? hitVals[idx]! / hitTot : 1 / slices.length;
    const a0 = hitCurDeg;
    const a1 = a0 + 360 * share * hitDir;
    hitCurDeg = a1;
    const midDeg = 0.5 * (a0 + a1);
    const sc = polarToCanvas(cx, cy, sl.explode * rOut, midDeg);
    return {
      idx,
      slice: sl,
      value: hitVals[idx]!,
      share,
      a0,
      a1,
      midDeg,
      scx: sc.x,
      scy: sc.y,
      rIn,
      rOut,
      color: pickSeriesColor(sl.color, idx, cs.accent),
    };
  });

  const hoveredTarget =
    pointerWorld && rawHover > 0.01
      ? resolveStickyHoverTarget<string, PlacedPieSlice>(
          cell.id,
          pointerWorld,
          (wx, wy) => {
            // Check right-side Grafana legend row hover first
            if (legBox && effLeg === "right") {
              const rowH = Math.min(24 * s, Math.max(16 * s, legBox.h / slices.length));
              const startLy = legBox.y + Math.max(0, (legBox.h - rowH * slices.length) * 0.5);
              if (wx >= legBox.x - 4 && wx <= legBox.x + legBox.w + 4) {
                const rIdx = Math.floor((wy - startLy) / rowH);
                if (rIdx >= 0 && rIdx < tentative.length) {
                  return { id: tentative[rIdx]!.slice.uid, target: tentative[rIdx]! };
                }
              }
            }
            // Check polar wedge hit
            for (const p of tentative) {
              const dx = wx - p.scx;
              const dy = p.scy - wy;
              const dist = Math.hypot(dx, dy);
              if (dist < p.rIn * 0.92 || dist > p.rOut + 12 * s) continue;
              const deg = (Math.atan2(dy, dx) * 180) / Math.PI;
              if (angleInSweep(deg, p.a0, p.a1)) {
                return { id: p.slice.uid, target: p };
              }
            }
            return null;
          },
          (uid) => tentative.find((p) => p.slice.uid === uid) ?? null,
        )
      : null;

  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
  }

  // Advance smooth values & hover pop-out ONCE per frame with full frame `dt`
  const stepped = stepPieAnimationState(
    cell,
    hoveredTarget ? hoveredTarget.slice.uid : null,
    nowMs,
  );

  const placed: PlacedPieSlice[] = slices.map((sl, idx) => {
    const a0 = stepped.startDegs[idx]!;
    const a1 = stepped.endDegs[idx]!;
    const midDeg = 0.5 * (a0 + a1);
    const hov = stepped.hoverAmounts[idx] ?? 0;
    const effExpl = sl.explode * rOut + hov * 6.5 * s;
    const sc = polarToCanvas(cx, cy, effExpl, midDeg);
    return {
      idx,
      slice: sl,
      value: stepped.values[idx]!,
      share: stepped.shares[idx]!,
      a0,
      a1,
      midDeg,
      scx: sc.x,
      scy: sc.y,
      rIn,
      rOut: rOut + hov * 2.2 * s,
      color: pickSeriesColor(sl.color, idx, cs.accent),
    };
  });

  const padDeg = slices.length > 1 ? cell.pad_angle : 0;

  // 1. Render Wedges with Grafana Radial Gradient Sheen & Rim Highlight
  ctx.save();
  for (const p of placed) {
    const vis = getLegendItemVisibility(cell.id, p.slice.label);
    if (vis <= 0.01) continue;
    const effROut = p.rIn + (p.rOut - p.rIn) * vis;
    const arcAngles = traceSectorPath(
      ctx,
      p.scx,
      p.scy,
      p.rIn,
      effROut,
      p.a0,
      p.a1,
      padDeg,
    );
    if (!arcAngles) continue;
    const hov = stepped.hoverAmounts[p.idx] ?? 0;

    if (cell.gradient) {
      const grad = ctx.createRadialGradient(
        p.scx,
        p.scy,
        Math.max(1, p.rIn),
        p.scx,
        p.scy,
        p.rOut,
      );
      grad.addColorStop(0, rgbaString(p.color, cell.alpha * 0.72));
      grad.addColorStop(0.78, rgbaString(p.color, cell.alpha * 0.9));
      grad.addColorStop(
        1,
        rgbaString(lightenHex(p.color, 0.22), Math.min(1, cell.alpha + 0.08)),
      );
      ctx.fillStyle = grad;
    } else {
      ctx.fillStyle = rgbaString(p.color, cell.alpha);
    }
    ctx.fill();

    // Crisp outer rim stroke
    ctx.beginPath();
    ctx.arc(
      p.scx,
      p.scy,
      p.rOut,
      degToCanvasRad(arcAngles.sDeg),
      degToCanvasRad(arcAngles.eDeg),
      p.a1 - p.a0 > 0,
    );
    ctx.lineWidth = cell.linewidth + hov * 1.1;
    ctx.strokeStyle =
      hov > 0.15
        ? "#ffffff"
        : rgbaString(lightenHex(p.color, 0.28), Math.min(1, cell.alpha + 0.1));
    ctx.stroke();
  }
  ctx.restore();

  // 2. Icons, Wedge Badges & Spider Callouts
  const calloutsLeft: CalloutEntry[] = [];
  const calloutsRight: CalloutEntry[] = [];

  ctx.save();
  const pctFontPx = Math.max(10, Math.round(11.5 * s));
  for (const p of placed) {
    const icId = p.slice.icon_id;
    if (icId && icLookup[icId] && p.share >= 0.03) {
      const icR = cell.callout ? p.rOut * 0.76 : p.rOut + 14.5 * s;
      const icPt = polarToCanvas(p.scx, p.scy, icR, p.midDeg);
      drawIconCanvas(ctx, icLookup[icId]!, icPt.x, icPt.y, 8.2 * s, p.color);
    }

    if (cell.callout && p.share >= 0.035) {
      const p0 = polarToCanvas(p.scx, p.scy, p.rOut + 3 * s, p.midDeg);
      const p1 = polarToCanvas(p.scx, p.scy, p.rOut * 1.15, p.midDeg);
      const isRight = Math.cos((p.midDeg * Math.PI) / 180) >= 0;
      const txt = formatSliceBadge(
        p.slice.label,
        p.value,
        p.share,
        cell.show_labels === "percent" ? "label_percent" : cell.show_labels,
        cell.precision,
        cell.unit,
      );
      if (txt) {
        const entryC: CalloutEntry = {
          p0,
          p1,
          y: p1.y,
          text: txt,
          color: p.color,
        };
        if (isRight) calloutsRight.push(entryC);
        else calloutsLeft.push(entryC);
      }
    } else if (!cell.callout && cell.show_labels !== "none" && p.share >= 0.065) {
      const bTxt = formatSliceBadge(
        p.slice.label,
        p.value,
        p.share,
        cell.show_labels,
        cell.precision,
        cell.unit,
      );
      if (bTxt) {
        const rLbl = p.rIn > 2 ? (p.rIn + p.rOut) * 0.5 : p.rOut * 0.63;
        const lPt = polarToCanvas(p.scx, p.scy, rLbl, p.midDeg);
        ctx.font = `700 ${pctFontPx}px ${font}`;
        const tw = ctx.measureText(bTxt).width;
        const bw = tw + 10 * s;
        const bh = 17 * s;
        ctx.beginPath();
        addRoundedRectSubpath(ctx, lPt.x - bw * 0.5, lPt.y - bh * 0.5, bw, bh, 5 * s);
        ctx.fillStyle = "rgba(9, 13, 22, 0.74)";
        ctx.fill();
        ctx.lineWidth = 1;
        ctx.strokeStyle = rgbaString(p.color, 0.55);
        ctx.stroke();

        ctx.fillStyle = "#f8fafc";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(bTxt, lPt.x, lPt.y + 0.5);
      }
    }
  }

  if (calloutsLeft.length > 0 || calloutsRight.length > 0) {
    const minGap = 17 * s;
    relaxCallouts(calloutsRight, topY + 10 * s, botY - 10 * s, minGap);
    relaxCallouts(calloutsLeft, topY + 10 * s, botY - 10 * s, minGap);
    ctx.font = `600 ${pctFontPx}px ${font}`;
    ctx.textBaseline = "middle";

    for (const [sideSign, group] of [
      [1, calloutsRight],
      [-1, calloutsLeft],
    ] as const) {
      for (const cIt of group) {
        const xEnd = cx + sideSign * (rOut * 1.24);
        ctx.beginPath();
        ctx.moveTo(cIt.p0.x, cIt.p0.y);
        ctx.lineTo(cIt.p1.x, cIt.y);
        ctx.lineTo(xEnd, cIt.y);
        ctx.strokeStyle = rgbaString(cIt.color, 0.8);
        ctx.lineWidth = 1.3;
        ctx.stroke();

        const maxTw = Math.max(
          36 * s,
          sideSign > 0 ? rightX - xEnd - 6 * s : xEnd - leftX - 6 * s,
        );
        const fit = truncateCanvasText(ctx, cIt.text, maxTw);
        ctx.fillStyle = rgbaString(txtBase, 0.94);
        ctx.textAlign = sideSign > 0 ? "left" : "right";
        ctx.fillText(fit, xEnd + sideSign * 5 * s, cIt.y);
      }
    }
  }
  ctx.restore();

  // 3. Donut Center KPI (shows live Total, or previews Hovered Slice when hovering!)
  if (rIn >= 18 * s && cell.center_value !== false) {
    ctx.save();
    const activeSlice = hoveredTarget
      ? placed[hoveredTarget.idx] ?? null
      : null;
    const topStr = activeSlice
      ? activeSlice.slice.label
      : cell.center_label !== null
        ? cell.center_label
        : "TOTAL";
    const mainStr = activeSlice
      ? `${(activeSlice.share * 100).toFixed(1)}%`
      : typeof cell.center_value === "string" && cell.center_value.trim()
        ? cell.center_value
        : `${formatNumberValue(stepped.total, cell.precision, "")}${cell.unit}`;

    const maxHoleW = rIn * 1.56;
    let valPx = Math.round(Math.min(20 * s, rIn * 0.46));
    ctx.font = `700 ${valPx}px ${font}`;
    while (valPx > 11 && ctx.measureText(mainStr).width > maxHoleW) {
      valPx -= 2;
      ctx.font = `700 ${valPx}px ${font}`;
    }

    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    if (topStr) {
      ctx.font = `700 ${Math.max(9, Math.round(10 * s))}px ${font}`;
      ctx.fillStyle = activeSlice
        ? activeSlice.color
        : rgbaString(inkBase, 0.85);
      ctx.fillText(
        truncateCanvasText(ctx, topStr, maxHoleW),
        cx,
        cy - valPx * 0.56,
      );
      ctx.font = `700 ${valPx}px ${font}`;
      ctx.fillStyle = rgbaString(txtBase, 0.98);
      ctx.fillText(mainStr, cx, cy + valPx * 0.28);
    } else {
      ctx.fillStyle = rgbaString(txtBase, 0.98);
      ctx.fillText(mainStr, cx, cy);
    }
    ctx.restore();
  }

  // 4. Grafana Live Legend Table
  const pieLegHits: LegendHitBox[] = [];
  if (legBox && placed.length > 0) {
    ctx.save();
    const legFontPx = Math.max(10, Math.round(11.5 * s));
    const valFontPx = Math.max(10, Math.round(11 * s));
    if (effLeg === "right") {
      const rowH = Math.min(24 * s, Math.max(16 * s, legBox.h / placed.length));
      const startLy = legBox.y + Math.max(0, (legBox.h - rowH * placed.length) * 0.5);
      placed.forEach((p, idx) => {
        if (idx * rowH > legBox.h - 8 * s) return;
        const ryC = startLy + (idx + 0.5) * rowH;
        const isHidden = isLegendItemHidden(cell.id, p.slice.label);
        pieLegHits.push({
          cellId: cell.id,
          label: p.slice.label,
          relX: legBox.x - rect.x - 4 * s,
          relY: ryC - rowH * 0.5 - rect.y,
          width: legBox.w + 8 * s,
          height: rowH,
        });
        ctx.save();
        if (isHidden) ctx.globalAlpha *= 0.34;
        const icId = p.slice.icon_id;
        if (icId && icLookup[icId]) {
          drawIconCanvas(ctx, icLookup[icId]!, legBox.x + 7 * s, ryC, 6.2 * s, p.color, 1, true);
        } else {
          ctx.beginPath();
          ctx.arc(legBox.x + 6.5 * s, ryC, 4.5 * s, 0, Math.PI * 2);
          ctx.fillStyle = p.color;
          ctx.fill();
        }

        const pctS = `${(p.share * 100).toFixed(0)}%`;
        ctx.font = `500 ${valFontPx}px ${MONOSPACE_STACK}`;
        const pctW = ctx.measureText(pctS).width;
        ctx.fillStyle = rgbaString(inkBase, 0.92);
        ctx.textAlign = "right";
        ctx.textBaseline = "middle";
        ctx.fillText(pctS, legBox.x + legBox.w, ryC);

        ctx.font = `600 ${legFontPx}px ${font}`;
        ctx.fillStyle = rgbaString(txtBase, 0.94);
        ctx.textAlign = "left";
        const fitL = truncateCanvasText(
          ctx,
          p.slice.label,
          Math.max(28 * s, legBox.w - 22 * s - pctW),
        );
        ctx.fillText(fitL, legBox.x + 16 * s, ryC);
        if (isHidden) {
          const tw = ctx.measureText(fitL).width;
          ctx.beginPath();
          ctx.strokeStyle = rgbaString(txtBase, 0.8);
          ctx.lineWidth = 1;
          ctx.moveTo(legBox.x + 16 * s, ryC);
          ctx.lineTo(legBox.x + 16 * s + tw, ryC);
          ctx.stroke();
        }
        ctx.restore();
      });
    } else {
      const colsMax = legBox.w < 420 * s ? 2 : 3;
      const colsN = Math.min(colsMax, Math.max(1, placed.length));
      const colW = legBox.w / colsN;
      const rowH = 19 * s;
      placed.forEach((p, idx) => {
        const rI = Math.floor(idx / colsN);
        const cI = idx % colsN;
        const ix = legBox.x + cI * colW + 4 * s;
        const iy = legBox.y + (rI + 0.5) * rowH;
        const isHidden = isLegendItemHidden(cell.id, p.slice.label);
        pieLegHits.push({
          cellId: cell.id,
          label: p.slice.label,
          relX: ix - rect.x - 4 * s,
          relY: iy - rowH * 0.5 - rect.y,
          width: colW,
          height: rowH,
        });
        ctx.save();
        if (isHidden) ctx.globalAlpha *= 0.34;
        ctx.beginPath();
        ctx.arc(ix + 4.2 * s, iy, 4.2 * s, 0, Math.PI * 2);
        ctx.fillStyle = p.color;
        ctx.fill();

        ctx.font = `600 ${legFontPx}px ${font}`;
        ctx.fillStyle = rgbaString(txtBase, 0.92);
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        const txtItem = `${p.slice.label} (${(p.share * 100).toFixed(0)}%)`;
        const fitT = truncateCanvasText(ctx, txtItem, colW - 18 * s);
        ctx.fillText(fitT, ix + 13 * s, iy);
        if (isHidden) {
          const tw = ctx.measureText(fitT).width;
          ctx.beginPath();
          ctx.strokeStyle = rgbaString(txtBase, 0.8);
          ctx.lineWidth = 1;
          ctx.moveTo(ix + 13 * s, iy);
          ctx.lineTo(ix + 13 * s + tw, iy);
          ctx.stroke();
        }
        ctx.restore();
      });
    }
    ctx.restore();
  }
  registerLegendHitBoxes(cell.id, pieLegHits);

  // 5. Sticky Hover Tooltip
  if (hoveredTarget && rawHover > 0.01) {
    const active = placed[hoveredTarget.idx];
    if (active) {
      drawPieTooltip(ctx, rect, cell, active, stepped.total, cs, smoothstep(rawHover));
    }
  }
}

function drawPieTooltip(
  ctx: CanvasRenderingContext2D,
  rect: GridRect,
  cell: PieCellSpec,
  hit: PlacedPieSlice,
  total: number,
  cs: ResolvedCellStyle,
  alpha: number,
): void {
  const rMid = hit.rIn > 2 ? (hit.rIn + hit.rOut) * 0.5 : hit.rOut * 0.62;
  const anchor = polarToCanvas(hit.scx, hit.scy, rMid, hit.midDeg);
  const rows: Array<[string, string]> = [
    ["Share", `${(hit.share * 100).toFixed(1)}%`],
    ["Value", `${formatNumberValue(hit.value, cell.precision, "")}${cell.unit}`],
    ["Total", `${formatNumberValue(total, cell.precision, "")}${cell.unit}`],
  ];

  ctx.save();
  ctx.font = `700 11.5px ${cs.font}`;
  let maxW = ctx.measureText(hit.slice.label).width;
  ctx.font = `500 10.5px ${MONOSPACE_STACK}`;
  for (const [k, v] of rows) {
    maxW = Math.max(maxW, ctx.measureText(`${k}:  ${v}`).width);
  }

  const boxW = maxW + 24;
  const boxH = 26 + rows.length * 15;
  let tx = anchor.x + 14;
  if (tx + boxW > rect.x + rect.width - 8) tx = anchor.x - boxW - 14;
  tx = Math.max(rect.x + 8, tx);
  const ty = Math.max(
    rect.y + 8,
    Math.min(rect.y + rect.height - boxH - 8, anchor.y - boxH * 0.5),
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
  ctx.fillText(hit.slice.label, tx + 11, ty + 7);

  ctx.font = `500 10.5px ${MONOSPACE_STACK}`;
  rows.forEach(([k, v], rIdx) => {
    const ryLine = ty + 24 + rIdx * 15;
    ctx.fillStyle = "#94a3b8";
    ctx.textAlign = "left";
    ctx.fillText(k, tx + 11, ryLine);
    ctx.fillStyle = "#f8fafc";
    ctx.textAlign = "right";
    ctx.fillText(v, tx + boxW - 11, ryLine);
  });
  ctx.restore();
}
