import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type IconSpec,
  type RadarAxisSpec,
  type RadarCellSpec,
  type RadarCurveMode,
} from "../protocol";
import { MONOSPACE_STACK, rgbaString, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  formatTickNumber,
  getLegendItemVisibility,
  isLegendItemHidden,
  lightenHex,
  registerLegendHitBoxes,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  truncateCanvasText,
  type LegendHitBox as GlobalLegendHitBox,
} from "./axis2d";
import {
  computeCardUiScale,
  renderCardSurfaceAndFrame,
  renderTuiHeaderAndBadge,
} from "./base";

export interface Point2D {
  x: number;
  y: number;
}

export function radarPolarXY(cx: number, cy: number, r: number, deg: number): Point2D {
  const rad = (deg * Math.PI) / 180;
  return {
    x: cx + r * Math.cos(rad),
    y: cy - r * Math.sin(rad),
  };
}

export function radarSlotToDeg(
  slot: number,
  nAxes: number,
  startAngle: number,
  clockwise: boolean,
): number {
  const step = 360 / Math.max(1, nAxes);
  return clockwise ? startAngle - slot * step : startAngle + slot * step;
}

export interface CubicBezierSegment {
  b0: Point2D;
  cp1: Point2D;
  cp2: Point2D;
  b1: Point2D;
}

export function computeClosedCatmullBeziers(
  pts: ReadonlyArray<Point2D>,
  tension = 0.16,
): CubicBezierSegment[] {
  const n = pts.length;
  if (n < 3) return [];
  const segs: CubicBezierSegment[] = [];
  for (let i = 0; i < n; i++) {
    const a = pts[(i - 1 + n) % n]!;
    const b = pts[i]!;
    const c = pts[(i + 1) % n]!;
    const d = pts[(i + 2) % n]!;
    segs.push({
      b0: b,
      cp1: { x: b.x + tension * (c.x - a.x), y: b.y + tension * (c.y - a.y) },
      cp2: { x: c.x - tension * (d.x - b.x), y: c.y - tension * (d.y - b.y) },
      b1: c,
    });
  }
  return segs;
}

function traceClosedRadarSubpath(
  ctx: CanvasRenderingContext2D,
  pts: ReadonlyArray<Point2D>,
  curve: RadarCurveMode,
): void {
  if (pts.length === 0) return;
  ctx.moveTo(pts[0]!.x, pts[0]!.y);
  if (curve === "smooth" && pts.length >= 3) {
    const segs = computeClosedCatmullBeziers(pts);
    for (const seg of segs) {
      ctx.bezierCurveTo(
        seg.cp1.x,
        seg.cp1.y,
        seg.cp2.x,
        seg.cp2.y,
        seg.b1.x,
        seg.b1.y,
      );
    }
  } else {
    for (let i = 1; i < pts.length; i++) {
      ctx.lineTo(pts[i]!.x, pts[i]!.y);
    }
  }
  ctx.closePath();
}

function applyLinestyleDash(
  ctx: CanvasRenderingContext2D,
  linestyle: "solid" | "dashed" | "dotted",
  s: number,
): void {
  if (linestyle === "dashed") {
    ctx.setLineDash([6.5 * s, 4.5 * s]);
  } else if (linestyle === "dotted") {
    ctx.setLineDash([2.2 * s, 3.8 * s]);
  } else {
    ctx.setLineDash([]);
  }
}

interface RadarAxisHoverTarget {
  axisIdx: number;
  axis: RadarAxisSpec;
  anchorX: number;
  anchorY: number;
}

interface LegendHitBox {
  seriesUid: string | null;
  x: number;
  y: number;
  w: number;
  h: number;
}

export function renderRadarChart(
  ctx: CanvasRenderingContext2D,
  cell: RadarCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  dpr: number,
  iconsMap: Record<string, IconSpec>,
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const isRev = cs.variant === "reverse";
  const isMono = cs.variant === "text";
  const s = cs.font_scale * computeCardUiScale(rect.width, rect.height);
  const font = isMono ? MONOSPACE_STACK : cs.font;
  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const inkAlpha = isRev ? cs.muted_opacity : 0.85;
  const txtBase = isRev ? cs.reverse_ink : cs.text;

  const nAx = cell.axes.length;
  const padX = 18 * s;

  if (isMono) {
    renderTuiHeaderAndBadge(ctx, rect, cs, cell.label, cell.dynamic, playing, padX, 13 * s);
  } else if (cell.label.trim().length > 0) {
    ctx.save();
    ctx.font = `700 ${Math.round(14 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, cs.text_opacity);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    const fitTitle = truncateCanvasText(ctx, cell.label, rect.width - padX * 2);
    ctx.fillText(fitTitle, rect.x + padX, rect.y + 13 * s);
    ctx.restore();
  }

  if (nAx < 3) {
    clearStickyHoverTarget(cell.id);
    return;
  }

  // Legend layout & hit-testing
  interface LegEntry {
    uid: string | null;
    label: string;
    color: string;
    dashed: boolean;
  }
  const legEntries: LegEntry[] = [];
  if (cell.legend !== "none") {
    for (const sr of cell.series) {
      if (sr.label.trim()) {
        legEntries.push({
          uid: sr.uid,
          label: sr.label,
          color: sr.color,
          dashed: sr.linestyle !== "solid",
        });
      }
    }
    for (const th of cell.thresholds) {
      if (th.label.trim()) {
        legEntries.push({
          uid: null,
          label: th.label,
          color: th.color,
          dashed: true,
        });
      }
    }
  }

  let topY = rect.y + (cell.label.trim() || cell.dynamic ? 34 : 12) * s;
  let botY = rect.y + rect.height - 12 * s;
  const leftX = rect.x + padX;
  let rightX = rect.x + rect.width - padX;
  const legHitBoxes: LegendHitBox[] = [];
  const globalLegHits: GlobalLegendHitBox[] = [];

  ctx.save();
  const legFontPx = Math.max(9.5, Math.round(10.8 * s));
  ctx.font = `600 ${legFontPx}px ${font}`;

  if (legEntries.length > 0 && (cell.legend === "top" || cell.legend === "bottom")) {
    const legH = 22 * s;
    const ly = cell.legend === "top" ? topY + legH * 0.5 : botY - legH * 0.5;
    if (cell.legend === "top") topY += legH;
    else botY -= legH;

    let totalW = 0;
    const itemWidths = legEntries.map((e) => {
      const w = 15 * s + ctx.measureText(e.label).width;
      totalW += w;
      return w;
    });
    totalW += Math.max(0, legEntries.length - 1) * 14 * s;
    let curX = Math.max(leftX, rect.x + (rect.width - totalW) * 0.5);

    legEntries.forEach((entry, idx) => {
      const iw = itemWidths[idx]!;
      const isHidden = isLegendItemHidden(cell.id, entry.label);
      legHitBoxes.push({
        seriesUid: entry.uid,
        x: curX - 3 * s,
        y: ly - 9 * s,
        w: iw + 6 * s,
        h: 18 * s,
      });
      globalLegHits.push({
        cellId: cell.id,
        label: entry.label,
        relX: curX - 3 * s - rect.x,
        relY: ly - 9 * s - rect.y,
        width: iw + 6 * s,
        height: 18 * s,
      });
      ctx.save();
      if (isHidden) ctx.globalAlpha *= 0.34;
      if (entry.dashed) {
        ctx.beginPath();
        ctx.setLineDash([4 * s, 3 * s]);
        ctx.moveTo(curX, ly);
        ctx.lineTo(curX + 12 * s, ly);
        ctx.strokeStyle = entry.color;
        ctx.lineWidth = 2 * s;
        ctx.stroke();
        ctx.setLineDash([]);
      } else {
        ctx.beginPath();
        ctx.arc(curX + 5 * s, ly, 4.4 * s, 0, Math.PI * 2);
        ctx.fillStyle = entry.color;
        ctx.fill();
      }
      ctx.fillStyle = rgbaString(txtBase, 0.92);
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(entry.label, curX + 14 * s, ly + 0.5);
      if (isHidden) {
        const tw = ctx.measureText(entry.label).width;
        ctx.beginPath();
        ctx.strokeStyle = rgbaString(txtBase, 0.78);
        ctx.lineWidth = 1;
        ctx.moveTo(curX + 14 * s, ly);
        ctx.lineTo(curX + 14 * s + tw, ly);
        ctx.stroke();
      }
      ctx.restore();
      curX += iw + 14 * s;
    });
  } else if (legEntries.length > 0 && cell.legend === "right") {
    let maxW = 0;
    for (const e of legEntries) {
      maxW = Math.max(maxW, ctx.measureText(e.label).width);
    }
    const colW = Math.min(rect.width * 0.34, maxW + 32 * s);
    rightX -= colW;
    const rowH = 19 * s;
    const startLy = (topY + botY) * 0.5 - (legEntries.length * rowH) * 0.5;
    legEntries.forEach((entry, idx) => {
      const ly = startLy + (idx + 0.5) * rowH;
      const isHidden = isLegendItemHidden(cell.id, entry.label);
      legHitBoxes.push({
        seriesUid: entry.uid,
        x: rightX + 4 * s,
        y: ly - rowH * 0.45,
        w: colW,
        h: rowH * 0.9,
      });
      globalLegHits.push({
        cellId: cell.id,
        label: entry.label,
        relX: rightX + 4 * s - rect.x,
        relY: ly - rowH * 0.45 - rect.y,
        width: colW,
        height: rowH * 0.9,
      });
      ctx.save();
      if (isHidden) ctx.globalAlpha *= 0.34;
      ctx.beginPath();
      ctx.arc(rightX + 11 * s, ly, 4.4 * s, 0, Math.PI * 2);
      ctx.fillStyle = entry.color;
      ctx.fill();
      ctx.fillStyle = rgbaString(txtBase, 0.92);
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      const fit = truncateCanvasText(ctx, entry.label, colW - 22 * s);
      ctx.fillText(fit, rightX + 20 * s, ly + 0.5);
      if (isHidden) {
        const tw = ctx.measureText(fit).width;
        ctx.beginPath();
        ctx.strokeStyle = rgbaString(txtBase, 0.78);
        ctx.lineWidth = 1;
        ctx.moveTo(rightX + 20 * s, ly);
        ctx.lineTo(rightX + 20 * s + tw, ly);
        ctx.stroke();
      }
      ctx.restore();
    });
  }
  ctx.restore();
  registerLegendHitBoxes(cell.id, globalLegHits);

  // Check if pointer hovers a legend item
  let hoveredSeriesUid: string | null = null;
  if (pointerWorld) {
    for (const hb of legHitBoxes) {
      if (
        hb.seriesUid &&
        pointerWorld.x >= hb.x &&
        pointerWorld.x <= hb.x + hb.w &&
        pointerWorld.y >= hb.y &&
        pointerWorld.y <= hb.y + hb.h
      ) {
        hoveredSeriesUid = hb.seriesUid;
        break;
      }
    }
  }

  // Compute safe outer radius reserving room for spoke labels + `fx.Icon` badges
  const lblFontPx = Math.max(9.5, Math.round(11 * s));
  ctx.save();
  ctx.font = `700 ${lblFontPx}px ${font}`;
  let maxSideLbl = 32 * s;
  let hasAnyIcon = false;
  for (const ax of cell.axes) {
    maxSideLbl = Math.max(maxSideLbl, ctx.measureText(ax.label).width);
    if (ax.icon_id && iconsMap[ax.icon_id]) hasAnyIcon = true;
  }
  ctx.restore();

  const iconPad = hasAnyIcon ? 25 * s : 0;
  const sideMargin = Math.min(
    (rightX - leftX) * 0.31,
    maxSideLbl + iconPad + 18 * s,
  );
  const vertMargin = 26 * s + (hasAnyIcon ? 12 * s : 0);

  const cx = (leftX + rightX) * 0.5;
  const cy = (topY + botY) * 0.5;
  const rOut = Math.max(
    22 * s,
    Math.min((rightX - leftX) * 0.5 - sideMargin, (botY - topY) * 0.5 - vertMargin),
  );

  // Order axes by fractional `slot`
  const orderedIndices = Array.from({ length: nAx }, (_, i) => i).sort(
    (a, b) => cell.axes[a]!.slot - cell.axes[b]!.slot,
  );
  const degsByIdx = cell.axes.map((ax) =>
    radarSlotToDeg(ax.slot, nAx, cell.start_angle, cell.clockwise),
  );

  // Sticky hover hit-testing for spokes inside/around radar disk
  let hoveredAxisTarget: RadarAxisHoverTarget | null = null;
  if (!pointerWorld || hoveredSeriesUid) {
    clearStickyHoverTarget(cell.id);
  } else {
    const targetMap = new Map<string, RadarAxisHoverTarget>();
    for (let i = 0; i < nAx; i++) {
      const ax = cell.axes[i]!;
      const tip = radarPolarXY(cx, cy, rOut, degsByIdx[i]!);
      targetMap.set(ax.uid, {
        axisIdx: i,
        axis: ax,
        anchorX: tip.x,
        anchorY: tip.y,
      });
    }

    const hitAt = (
      px: number,
      py: number,
    ): { id: string; target: RadarAxisHoverTarget } | null => {
      const dx = px - cx;
      const dy = py - cy;
      const dist = Math.hypot(dx, dy);
      if (dist > rOut + 36 * s || dist < 4 * s) return null;
      const ptrDeg = (Math.atan2(-dy, dx) * 180) / Math.PI;
      let bestIdx = -1;
      let bestDiff = 360;
      for (let i = 0; i < nAx; i++) {
        const d = Math.abs(((((ptrDeg - degsByIdx[i]! + 180) % 360) + 360) % 360) - 180);
        if (d < bestDiff) {
          bestDiff = d;
          bestIdx = i;
        }
      }
      if (bestIdx >= 0 && bestDiff <= Math.max(18, 180 / nAx)) {
        const uid = cell.axes[bestIdx]!.uid;
        const t = targetMap.get(uid);
        return t ? { id: uid, target: t } : null;
      }
      return null;
    };

    hoveredAxisTarget = resolveStickyHoverTarget<string, RadarAxisHoverTarget>(
      cell.id,
      pointerWorld,
      hitAt,
      (id) => targetMap.get(id) ?? null,
    );
  }

  ctx.save();

  // 1. Alternating spiderweb rings + spokes
  for (let lv = cell.levels; lv >= 1; lv--) {
    const rl = rOut * (lv / cell.levels);
    ctx.beginPath();
    if (cell.grid_shape === "circle") {
      ctx.arc(cx, cy, rl, 0, Math.PI * 2);
    } else {
      const ringPts = orderedIndices.map((idx) =>
        radarPolarXY(cx, cy, rl, degsByIdx[idx]!),
      );
      traceClosedRadarSubpath(ctx, ringPts, "linear");
    }
    ctx.fillStyle = isRev
      ? rgbaString(txtBase, lv % 2 === 0 ? 0.09 : 0.04)
      : rgbaString("#090d16", lv % 2 === 0 ? 0.22 : 0.1);
    ctx.fill();
    ctx.strokeStyle = rgbaString(inkBase, lv === cell.levels ? 0.36 : 0.2);
    ctx.lineWidth = lv === cell.levels ? 1.25 : 1;
    ctx.stroke();
  }

  for (let i = 0; i < nAx; i++) {
    const tip = radarPolarXY(cx, cy, rOut, degsByIdx[i]!);
    const isHovSpoke = hoveredAxisTarget?.axisIdx === i;
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.lineTo(tip.x, tip.y);
    ctx.strokeStyle = isHovSpoke
      ? rgbaString(cs.accent, 0.85)
      : rgbaString(inkBase, 0.24);
    ctx.lineWidth = isHovSpoke ? 2 * s : 1;
    ctx.stroke();
  }

  // 2. Target threshold rings / polygons
  for (const th of cell.thresholds) {
    const tPts = orderedIndices.map((idx) =>
      radarPolarXY(cx, cy, rOut * (th.norms[idx] ?? 0), degsByIdx[idx]!),
    );
    ctx.beginPath();
    traceClosedRadarSubpath(ctx, tPts, cell.curve);
    if (th.fill && th.fill_alpha > 0.005) {
      ctx.fillStyle = rgbaString(th.color, th.fill_alpha);
      ctx.fill();
    }
    applyLinestyleDash(ctx, th.linestyle, s);
    ctx.strokeStyle = rgbaString(th.color, th.alpha);
    ctx.lineWidth = th.linewidth * s;
    ctx.stroke();
    ctx.setLineDash([]);
  }

  // 3. Data series polygons + radial gradient fills + vertex markers
  for (const sr of cell.series) {
    const vis = getLegendItemVisibility(cell.id, sr.label);
    if (vis <= 0.01) continue;
    const isDimmed = hoveredSeriesUid !== null && hoveredSeriesUid !== sr.uid;
    const isHighlighted = hoveredSeriesUid === sr.uid;
    const dimMul = (isDimmed ? 0.3 : 1) * (0.2 + 0.8 * vis);

    // Deflate radar polygon radially toward center on hide / expand on show
    const sPts = orderedIndices.map((idx) =>
      radarPolarXY(cx, cy, rOut * (sr.norms[idx] ?? 0) * vis, degsByIdx[idx]!),
    );

    ctx.beginPath();
    traceClosedRadarSubpath(ctx, sPts, cell.curve);

    if (sr.fill && sr.fill_alpha > 0.005) {
      const baseFillAlpha = isHighlighted
        ? Math.min(0.55, sr.fill_alpha * 1.55)
        : sr.fill_alpha * dimMul;
      const grad = ctx.createRadialGradient(cx, cy, 0, cx, cy, rOut);
      grad.addColorStop(0, rgbaString(sr.color, baseFillAlpha * 0.45));
      grad.addColorStop(1, rgbaString(sr.color, baseFillAlpha * 1.25));
      ctx.fillStyle = grad;
      ctx.fill();
    }

    applyLinestyleDash(ctx, sr.linestyle, s);
    ctx.strokeStyle = rgbaString(
      isHighlighted ? lightenHex(sr.color, 0.18) : sr.color,
      sr.alpha * dimMul,
    );
    ctx.lineWidth = (isHighlighted ? sr.linewidth * 1.28 : sr.linewidth) * s;
    ctx.lineJoin = "round";
    ctx.stroke();
    ctx.setLineDash([]);

    const mr = sr.marker_size * s * 0.85;
    if (sr.marker !== "none" && mr >= 1.2) {
      for (const idx of orderedIndices) {
        const pt = radarPolarXY(cx, cy, rOut * (sr.norms[idx] ?? 0), degsByIdx[idx]!);
        const isHovVtx = hoveredAxisTarget?.axisIdx === idx;
        if (isHovVtx && !isDimmed) {
          ctx.beginPath();
          ctx.arc(pt.x, pt.y, mr * 2.1, 0, Math.PI * 2);
          ctx.fillStyle = rgbaString(sr.color, 0.28);
          ctx.fill();
        }
        ctx.beginPath();
        if (sr.marker === "diamond") {
          const dr = (isHovVtx ? mr * 1.45 : mr) * 1.2;
          ctx.moveTo(pt.x, pt.y - dr);
          ctx.lineTo(pt.x + dr, pt.y);
          ctx.lineTo(pt.x, pt.y + dr);
          ctx.lineTo(pt.x - dr, pt.y);
          ctx.closePath();
        } else {
          ctx.arc(pt.x, pt.y, isHovVtx ? mr * 1.35 : mr, 0, Math.PI * 2);
        }
        ctx.fillStyle = "#0f172a";
        ctx.fill();
        ctx.lineWidth = Math.max(1.3, 1.8 * s);
        ctx.strokeStyle = rgbaString(sr.color, dimMul);
        ctx.stroke();
      }
    }

    if (cell.show_values && cell.series.length <= 2 && !isDimmed) {
      ctx.font = `600 ${Math.max(8.5, Math.round(9.5 * s))}px ${MONOSPACE_STACK}`;
      ctx.fillStyle = rgbaString(txtBase, 0.92);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      for (const idx of orderedIndices) {
        const pt = radarPolarXY(
          cx,
          cy,
          rOut * (sr.norms[idx] ?? 0) + 11 * s,
          degsByIdx[idx]!,
        );
        const uStr = cell.axes[idx]!.unit || cell.unit;
        ctx.fillText(
          `${formatNumberValue(sr.values[idx] ?? 0, cell.precision, "")}${uStr}`,
          pt.x,
          pt.y,
        );
      }
    }
  }

  // 4. Radial ring ticks along the primary spoke (when uniform scale)
  if (cell.show_ticks && !cell.heterogeneous_ranges && cell.ring_ticks.length > 0) {
    const topDeg = degsByIdx[orderedIndices[0]!]!;
    ctx.font = `500 ${Math.max(8.5, Math.round(9.5 * s))}px ${font}`;
    ctx.fillStyle = rgbaString(inkBase, inkAlpha * 0.85);
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    cell.ring_ticks.forEach((rtVal, kIdx) => {
      const rl = rOut * ((kIdx + 1) / cell.levels);
      const tp = radarPolarXY(cx, cy, rl, topDeg);
      ctx.fillText(`${formatTickNumber(rtVal)}${cell.unit}`, tp.x + 5 * s, tp.y);
    });
  }

  // 5. Spoke Axis Labels + Optional `fx.Icon` Badges
  const icBaseR = 7.8 * s;
  for (let i = 0; i < nAx; i++) {
    const ax = cell.axes[i]!;
    const deg = degsByIdx[i]!;
    const rad = (deg * Math.PI) / 180;
    const cosA = Math.cos(rad);
    const sinA = Math.sin(rad);
    const icSpec = ax.icon_id ? iconsMap[ax.icon_id] : undefined;
    const icCol =
      icSpec && typeof icSpec.force_color === "string" && icSpec.force_color.startsWith("#")
        ? icSpec.force_color
        : cs.accent;
    const isHovSpoke = hoveredAxisTarget?.axisIdx === i;

    const lblPt = radarPolarXY(cx, cy, rOut + 14 * s, deg);
    let lx = lblPt.x;
    const ly = lblPt.y;

    ctx.font = `700 ${lblFontPx}px ${font}`;
    const lblColor = isHovSpoke
      ? lightenHex(cs.accent, 0.25)
      : rgbaString(txtBase, 0.96);

    if (cosA > 0.22) {
      if (icSpec) {
        const ixC = lx + icBaseR * 1.35;
        drawIconCanvas(ctx, icSpec, ixC, ly, icBaseR, icCol, 1, true, dpr);
        lx = ixC + icBaseR * 1.65;
      }
      ctx.fillStyle = lblColor;
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      const fit = truncateCanvasText(ctx, ax.label, Math.max(28 * s, rightX + sideMargin - lx));
      ctx.fillText(fit, lx, ly);
    } else if (cosA < -0.22) {
      if (icSpec) {
        const ixC = lx - icBaseR * 1.35;
        drawIconCanvas(ctx, icSpec, ixC, ly, icBaseR, icCol, 1, true, dpr);
        lx = ixC - icBaseR * 1.65;
      }
      ctx.fillStyle = lblColor;
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      const fit = truncateCanvasText(ctx, ax.label, Math.max(28 * s, lx - (leftX - sideMargin)));
      ctx.fillText(fit, lx, ly);
    } else {
      const isTop = sinA >= 0;
      if (icSpec) {
        const tw = ctx.measureText(ax.label).width;
        const totW = icBaseR * 2.8 + 5 * s + tw;
        const ixC = lx - totW * 0.5 + icBaseR * 1.4;
        const iyC = isTop ? ly - 7 * s : ly + 7 * s;
        drawIconCanvas(ctx, icSpec, ixC, iyC, icBaseR, icCol, 1, true, dpr);
        ctx.fillStyle = lblColor;
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillText(ax.label, ixC + icBaseR * 1.55, iyC);
      } else {
        ctx.fillStyle = lblColor;
        ctx.textAlign = "center";
        ctx.textBaseline = isTop ? "bottom" : "top";
        ctx.fillText(ax.label, lx, ly);
      }
    }
  }

  ctx.restore();

  // 6. Rich Hover Tooltip (Spoke Comparison OR Hovered Legend Series Profile)
  if (hoveredAxisTarget) {
    const idx = hoveredAxisTarget.axisIdx;
    const ax = hoveredAxisTarget.axis;
    const uStr = ax.unit || cell.unit;
    const rows: Array<[string, string]> = [];
    for (const sr of cell.series) {
      const sName = sr.label.trim() || "Value";
      const vFmt = `${formatNumberValue(sr.values[idx] ?? 0, cell.precision, "")}${uStr}`;
      rows.push([sName, vFmt]);
    }
    for (const th of cell.thresholds) {
      const tName = th.label.trim() || "Target";
      const tFmt = `${formatNumberValue(th.values[idx] ?? 0, cell.precision, "")}${uStr}`;
      rows.push([tName, tFmt]);
    }
    if (cell.heterogeneous_ranges) {
      rows.push(["Range", `${formatTickNumber(ax.rmin)} → ${formatTickNumber(ax.rmax)}${uStr}`]);
    }
    renderKeyValueTooltip(ctx, rect, {
      anchorX: hoveredAxisTarget.anchorX,
      anchorY: hoveredAxisTarget.anchorY,
      accentColor: cell.series[0]?.color ?? cs.accent,
      title: ax.label,
      rows,
      highlightRowIndex: 0,
      font,
      alpha: 0.96,
    });
  } else if (hoveredSeriesUid && pointerWorld) {
    const sr = cell.series.find((item) => item.uid === hoveredSeriesUid);
    if (sr) {
      const rows: Array<[string, string]> = orderedIndices.slice(0, 8).map((idx) => {
        const ax = cell.axes[idx]!;
        const uStr = ax.unit || cell.unit;
        return [
          ax.label,
          `${formatNumberValue(sr.values[idx] ?? 0, cell.precision, "")}${uStr}`,
        ];
      });
      renderKeyValueTooltip(ctx, rect, {
        anchorX: pointerWorld.x,
        anchorY: pointerWorld.y,
        accentColor: sr.color,
        title: sr.label || "Profile",
        rows,
        font,
        alpha: 0.96,
      });
    }
  }
}
