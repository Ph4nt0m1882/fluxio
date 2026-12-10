import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import type {
  BrokenBarhCellSpec,
  BrokenBarhMilestoneSpec,
  IconSpec,
} from "../protocol";
import { MONOSPACE_STACK, rgbaString, smoothstep, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  computeAxisTicks,
  formatTickNumber,
  getLegendItemVisibility,
  isLegendItemHidden,
  lightenHex,
  registerLegendHitBoxes,
  renderAxis2DThresholdFills,
  renderAxis2DThresholdOverlays,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  truncateCanvasText,
  type AxisBounds,
  type LegendHitBox,
  type PlotArea,
} from "./axis2d";
import { addRoundedRectSubpath, computeCardUiScale, renderCardSurfaceAndFrame } from "./base";

function computeBrokenBarhBounds(cell: BrokenBarhCellSpec): AxisBounds {
  let xMin = Infinity;
  let xMax = -Infinity;
  let yMin = Infinity;
  let yMax = -Infinity;

  for (const ln of cell.lanes) {
    if (ln.y < yMin) yMin = ln.y;
    if (ln.y + ln.height > yMax) yMax = ln.y + ln.height;
    for (const seg of ln.segments) {
      if (seg.start < xMin) xMin = seg.start;
      if (seg.start + seg.duration > xMax) xMax = seg.start + seg.duration;
    }
  }
  for (const ms of cell.milestones) {
    if (ms.x < xMin) xMin = ms.x;
    if (ms.x > xMax) xMax = ms.x;
    if (ms.y < yMin) yMin = ms.y;
    if (ms.y > yMax) yMax = ms.y;
  }

  if (!Number.isFinite(xMin) || !Number.isFinite(xMax)) {
    xMin = 0;
    xMax = 10;
  }
  if (xMax <= xMin) xMax = xMin + 1;
  const px = (xMax - xMin) * 0.06;
  xMin -= px;
  xMax += px;

  if (!Number.isFinite(yMin) || !Number.isFinite(yMax)) {
    yMin = -0.35;
    yMax = 1.35;
  } else {
    yMin -= 0.35;
    yMax += 0.35;
  }

  if (cell.xmin !== null) xMin = cell.xmin;
  else if (cell.xlim) xMin = cell.xlim[0];
  if (cell.xmax !== null) xMax = cell.xmax;
  else if (cell.xlim) xMax = cell.xlim[1];
  if (cell.ymin !== null) yMin = cell.ymin;
  else if (cell.ylim) yMin = cell.ylim[0];
  if (cell.ymax !== null) yMax = cell.ymax;
  else if (cell.ylim) yMax = cell.ylim[1];

  return { xMin, xMax, yMin, yMax };
}

function drawMilestoneSymbol(
  ctx: CanvasRenderingContext2D,
  sym: BrokenBarhMilestoneSpec["symbol"],
  cx: number,
  cy: number,
  r: number,
  fill: string,
  stroke: string,
  lw: number,
): void {
  ctx.save();
  ctx.beginPath();
  if (sym === "diamond") {
    ctx.moveTo(cx, cy - r * 1.18);
    ctx.lineTo(cx + r * 1.08, cy);
    ctx.lineTo(cx, cy + r * 1.18);
    ctx.lineTo(cx - r * 1.08, cy);
    ctx.closePath();
  } else if (sym === "star") {
    for (let i = 0; i < 10; i++) {
      const ang = -Math.PI / 2 + (i * Math.PI) / 5;
      const rad = i % 2 === 0 ? r * 1.25 : r * 0.52;
      const px = cx + rad * Math.cos(ang);
      const py = cy + rad * Math.sin(ang);
      if (i === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    }
    ctx.closePath();
  } else if (sym === "flag") {
    ctx.moveTo(cx - r * 0.45, cy + r * 1.15);
    ctx.lineTo(cx - r * 0.45, cy - r * 1.15);
    ctx.strokeStyle = stroke;
    ctx.lineWidth = Math.max(1.8, lw);
    ctx.lineCap = "round";
    ctx.stroke();
    ctx.beginPath();
    ctx.moveTo(cx - r * 0.45, cy - r * 1.15);
    ctx.lineTo(cx + r * 1.18, cy - r * 0.6);
    ctx.lineTo(cx - r * 0.45, cy - r * 0.05);
    ctx.closePath();
  } else if (sym === "triangle") {
    ctx.moveTo(cx, cy - r * 1.15);
    ctx.lineTo(cx + r * 1.05, cy + r * 0.85);
    ctx.lineTo(cx - r * 1.05, cy + r * 0.85);
    ctx.closePath();
  } else {
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
  }
  ctx.fillStyle = fill;
  ctx.fill();
  ctx.strokeStyle = stroke;
  ctx.lineWidth = lw;
  ctx.stroke();
  ctx.restore();
}

interface GanttHoverTarget {
  id: string;
  kind: "segment" | "milestone";
  x: number;
  y: number;
  w: number;
  h: number;
  cx: number;
  cy: number;
  title: string;
  color: string;
  rows: Array<[string, string]>;
}

export function renderBrokenBarhChart(
  ctx: CanvasRenderingContext2D,
  cell: BrokenBarhCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHoverProgress: number,
  pointerWorld: { x: number; y: number } | null,
  dpr = 1,
  iconsMap?: Record<string, IconSpec>,
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHoverProgress);
  const eased = smoothstep(rawHoverProgress);
  const s = cs.font_scale * computeCardUiScale(rect.width, rect.height);
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const inkHex = isRev ? cs.reverse_ink : cs.text;
  const mutedHex = isRev ? cs.reverse_ink : cs.muted;
  const accentHex = isRev ? cs.reverse_ink : cs.accent;
  const icLookup: Record<string, IconSpec> = {
    ...(cell.icons ?? {}),
    ...(iconsMap ?? {}),
  };

  let topY = rect.y + 16 * s;
  if (cell.label.trim()) {
    ctx.save();
    ctx.font = `700 ${Math.max(11, Math.round(13 * s))}px ${font}`;
    ctx.fillStyle = rgbaString(accentHex, 0.96);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(cell.label.trim(), rect.x + 18 * s, topY);
    ctx.restore();
    topY += 24 * s;
  }

  // Optional top legend from unique groups
  const legendEntries: Array<{ label: string; color: string }> = [];
  const seenGroups = new Set<string>();
  for (const ln of cell.lanes) {
    for (const seg of ln.segments) {
      const g = (seg.group || ln.group || ln.label).trim();
      if (g && !seenGroups.has(g)) {
        seenGroups.add(g);
        legendEntries.push({ label: g, color: seg.color ?? ln.color ?? accentHex });
      }
    }
  }
  const localLegendHits: LegendHitBox[] = [];
  if (cell.legend !== "none" && legendEntries.length > 1) {
    ctx.save();
    ctx.font = `600 ${Math.max(9.5, Math.round(10.5 * s))}px ${font}`;
    let lx = rect.x + 18 * s;
    const ly = topY + 6 * s;
    for (const it of legendEntries) {
      const tw = ctx.measureText(it.label).width;
      if (lx + tw + 24 * s > rect.x + rect.width - 14 * s) break;
      const isHidden = isLegendItemHidden(cell.id, it.label);
      localLegendHits.push({
        cellId: cell.id,
        label: it.label,
        relX: lx - rect.x - 4 * s,
        relY: ly - rect.y - 9 * s,
        width: tw + 20 * s,
        height: 18 * s,
      });
      ctx.save();
      if (isHidden) ctx.globalAlpha *= 0.34;
      ctx.fillStyle = it.color;
      ctx.beginPath();
      addRoundedRectSubpath(ctx, lx, ly - 4 * s, 10 * s, 8 * s, 2.5 * s);
      ctx.fill();
      ctx.fillStyle = rgbaString(inkHex, 0.86);
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(it.label, lx + 14 * s, ly);
      if (isHidden) {
        ctx.beginPath();
        ctx.strokeStyle = rgbaString(inkHex, 0.86);
        ctx.lineWidth = 1.1;
        ctx.moveTo(lx + 14 * s, ly);
        ctx.lineTo(lx + 14 * s + tw, ly);
        ctx.stroke();
      }
      ctx.restore();
      lx += tw + 26 * s;
    }
    ctx.restore();
    topY += 20 * s;
  }
  registerLegendHitBoxes(cell.id, localLegendHits);

  const bounds = computeBrokenBarhBounds(cell);
  const hasLaneIc = cell.lanes.some((ln) => Boolean(ln.icon_id));
  ctx.save();
  ctx.font = `600 ${Math.max(10, Math.round(11 * s))}px ${font}`;
  let maxLblW = 44 * s;
  for (const ln of cell.lanes) {
    maxLblW = Math.max(maxLblW, ctx.measureText(ln.label).width);
  }
  ctx.restore();

  const leftM = Math.min(rect.width * 0.34, Math.max(64 * s, 22 * s + maxLblW + (hasLaneIc ? 26 * s : 8 * s)));
  const axX = rect.x + leftM;
  const axR = rect.x + rect.width - 20 * s;
  const axY = topY + 6 * s;
  const axB = rect.y + rect.height - (cell.xlabel ? 42 * s : 28 * s);
  const area: PlotArea = {
    x: axX,
    y: axY,
    width: Math.max(40, axR - axX),
    height: Math.max(30, axB - axY),
  };

  const toPx = (xv: number): number =>
    area.x + ((xv - bounds.xMin) / Math.max(1e-12, bounds.xMax - bounds.xMin)) * area.width;
  const toPy = (yv: number): number =>
    area.y + ((yv - bounds.yMin) / Math.max(1e-12, bounds.yMax - bounds.yMin)) * area.height;
  // Threshold helpers use standard bottom-up `dataToCanvasY`; invert y for top-down Gantt
  const invBounds: AxisBounds = {
    ...bounds,
    yMin: bounds.yMax,
    yMax: bounds.yMin,
  };

  const xTicks = computeAxisTicks(bounds.xMin, bounds.xMax, 6, cell.xstep, cell.xmin);
  if (cell.grid) {
    ctx.save();
    ctx.beginPath();
    ctx.strokeStyle = rgbaString(mutedHex, 0.16);
    ctx.lineWidth = 1;
    for (const xt of xTicks) {
      const px = toPx(xt);
      ctx.moveTo(px, area.y);
      ctx.lineTo(px, area.y + area.height);
    }
    ctx.stroke();
    ctx.restore();
  }

  renderAxis2DThresholdFills(ctx, area, invBounds, cell.thresholds);

  const hoverTargets: GanttHoverTarget[] = [];
  const barRad = cell.bar_radius * s;

  // Draw lanes & segments
  for (const ln of cell.lanes) {
    const ly0 = toPy(ln.y);
    const ly1 = toPy(ln.y + ln.height);
    const topR = Math.min(ly0, ly1);
    const botR = Math.max(ly0, ly1);
    const hR = Math.max(4, botR - topR);
    const cy = 0.5 * (topR + botR);

    if (cell.track) {
      ctx.beginPath();
      addRoundedRectSubpath(ctx, area.x, topR, area.width, hR, barRad);
      ctx.fillStyle = rgbaString(mutedHex, 0.08);
      ctx.fill();
    }

    // Lane label & optional icon
    ctx.save();
    ctx.font = `600 ${Math.max(10, Math.round(11 * s))}px ${font}`;
    ctx.fillStyle = rgbaString(inkHex, 0.9);
    ctx.textAlign = "right";
    ctx.textBaseline = "middle";
    const clippedLbl = truncateCanvasText(ctx, ln.label, leftM - (hasLaneIc ? 34 * s : 16 * s));
    ctx.fillText(clippedLbl, area.x - 10 * s, cy);
    ctx.restore();

    if (ln.icon_id && icLookup[ln.icon_id]) {
      drawIconCanvas(ctx, icLookup[ln.icon_id]!, rect.x + 18 * s, cy, 8 * s, ln.color ?? accentHex, 1, false, dpr);
    }

    ln.segments.forEach((seg, sIdx) => {
      const segGroup = (seg.group || ln.group || ln.label).trim();
      const vis = getLegendItemVisibility(cell.id, segGroup);
      if (vis <= 0.01) return;
      const sx0 = Math.max(area.x, toPx(seg.start));
      const sx1Full = Math.min(area.x + area.width, toPx(seg.start + seg.duration));
      if (sx1Full - sx0 < 2) return;
      // Retract Gantt task bars smoothly toward their start edge
      const sw = Math.max(1.5, (sx1Full - sx0) * vis);
      const sx1 = sx0 + sw;
      const scol = seg.color ?? ln.color ?? accentHex;
      const hasProg = seg.progress !== null && seg.progress !== undefined;
      const baseOp = cell.alpha * (hasProg ? 0.42 : 1.0);

      ctx.save();
      if (vis < 0.995) ctx.globalAlpha *= 0.2 + 0.8 * vis;
      ctx.beginPath();
      addRoundedRectSubpath(ctx, sx0, topR, sw, hR, Math.min(barRad, sw * 0.4, hR * 0.4));
      ctx.fillStyle = rgbaString(scol, baseOp);
      ctx.fill();
      ctx.strokeStyle = rgbaString(lightenHex(scol, 0.25), 0.78);
      ctx.lineWidth = 1.1;
      ctx.stroke();

      if (hasProg && seg.progress! > 0) {
        const pw = Math.max(Math.min(sw, barRad * 2), sw * seg.progress!);
        ctx.beginPath();
        addRoundedRectSubpath(ctx, sx0, topR, pw, hR, Math.min(barRad, pw * 0.4, hR * 0.4));
        ctx.fillStyle = rgbaString(scol, Math.min(1, cell.alpha));
        ctx.fill();
      }

      let textLeft = sx0 + 8 * s;
      if (seg.icon_id && icLookup[seg.icon_id] && sw > 22 * s) {
        const ir = Math.min(8.5 * s, hR * 0.34);
        drawIconCanvas(ctx, icLookup[seg.icon_id]!, sx0 + ir * 1.7 + 4 * s, cy, ir, scol, 1, false, dpr);
        textLeft = sx0 + ir * 3.2 + 8 * s;
      }

      if (cell.show_labels && seg.label.trim() && sx1 - textLeft > 26 * s) {
        ctx.font = `700 ${Math.max(9, Math.round(10 * s))}px ${font}`;
        ctx.fillStyle = "rgba(255, 255, 255, 0.96)";
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillText(truncateCanvasText(ctx, seg.label.trim(), sx1 - textLeft - 6 * s), textLeft, cy);
      }
      ctx.restore();

      const rows: Array<[string, string]> = [
        ["Start", `${formatTickNumber(seg.start)}${cell.unit ? " " + cell.unit : ""}`],
        ["End", `${formatTickNumber(seg.start + seg.duration)}${cell.unit ? " " + cell.unit : ""}`],
        ["Duration", `${formatTickNumber(seg.duration)}${cell.unit ? " " + cell.unit : ""}`],
      ];
      if (hasProg) {
        rows.push(["Progress", `${Math.round(seg.progress! * 100)}%`]);
      }
      hoverTargets.push({
        id: `${ln.id}_s${sIdx}`,
        kind: "segment",
        x: sx0,
        y: topR,
        w: sw,
        h: hR,
        cx: sx0 + sw * 0.5,
        cy,
        title: seg.label.trim() ? `${ln.label} · ${seg.label}` : ln.label,
        color: scol,
        rows,
      });
    });
  }

  // Draw milestones
  for (const ms of cell.milestones) {
    const mx = toPx(ms.x);
    const my = toPy(ms.y);
    if (ms.vline) {
      ctx.save();
      ctx.beginPath();
      ctx.setLineDash([5 * s, 4 * s]);
      ctx.strokeStyle = rgbaString(ms.color, 0.55);
      ctx.lineWidth = 1.4;
      ctx.moveTo(mx, area.y);
      ctx.lineTo(mx, area.y + area.height);
      ctx.stroke();
      ctx.restore();
    }
    const r = 7 * s;
    if (ms.icon_id && icLookup[ms.icon_id]) {
      drawIconCanvas(ctx, icLookup[ms.icon_id]!, mx, my, 8.5 * s, ms.color, 1, false, dpr);
    } else {
      drawMilestoneSymbol(ctx, ms.symbol, mx, my, r, rgbaString(ms.color, 0.96), "#ffffff", 1.5);
    }
    if (ms.label.trim()) {
      ctx.save();
      ctx.font = `700 ${Math.max(9, Math.round(10 * s))}px ${font}`;
      const tw = ctx.measureText(ms.label.trim()).width;
      const bw = tw + 10 * s;
      const bh = 16 * s;
      const bx = Math.max(area.x + 2, Math.min(area.x + area.width - bw - 2, mx - bw * 0.5));
      const by = Math.max(area.y + 2, my - bh - 9 * s);
      ctx.beginPath();
      addRoundedRectSubpath(ctx, bx, by, bw, bh, 4 * s);
      ctx.fillStyle = "rgba(15, 23, 42, 0.88)";
      ctx.fill();
      ctx.strokeStyle = rgbaString(ms.color, 0.82);
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.fillStyle = ms.color;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(ms.label.trim(), bx + bw * 0.5, by + bh * 0.5);
      ctx.restore();
    }
    hoverTargets.push({
      id: ms.id,
      kind: "milestone",
      x: mx - r * 1.4,
      y: my - r * 1.4,
      w: r * 2.8,
      h: r * 2.8,
      cx: mx,
      cy: my,
      title: ms.label.trim() || "Milestone",
      color: ms.color,
      rows: [
        ["Milestone", ms.symbol],
        ["Position", `${formatTickNumber(ms.x)}${cell.unit ? " " + cell.unit : ""}`],
      ],
    });
  }

  renderAxis2DThresholdOverlays(ctx, area, invBounds, cell.thresholds, cs, s);

  // Axis spine & X ticks
  ctx.save();
  ctx.beginPath();
  ctx.strokeStyle = rgbaString(mutedHex, 0.35);
  ctx.lineWidth = 1.2;
  ctx.moveTo(area.x, area.y);
  ctx.lineTo(area.x, area.y + area.height);
  ctx.lineTo(area.x + area.width, area.y + area.height);
  ctx.stroke();

  ctx.font = `500 ${Math.max(10, Math.round(10.5 * s))}px ${font}`;
  ctx.fillStyle = rgbaString(mutedHex, 0.85);
  ctx.textAlign = "center";
  ctx.textBaseline = "top";
  for (const xt of xTicks) {
    ctx.fillText(formatTickNumber(xt), toPx(xt), area.y + area.height + 6 * s);
  }
  if (cell.xlabel) {
    ctx.font = `600 ${Math.max(11, Math.round(11.5 * s))}px ${font}`;
    ctx.fillText(cell.xlabel, area.x + area.width * 0.5, area.y + area.height + 24 * s);
  }
  ctx.restore();

  // Sticky hover tooltip
  if (eased > 0.01 && pointerWorld) {
    const hit = resolveStickyHoverTarget<string, GanttHoverTarget>(
      cell.id,
      pointerWorld,
      (wx, wy) => {
        // Prefer milestone hits over underlying segment hits
        for (let i = hoverTargets.length - 1; i >= 0; i--) {
          const t = hoverTargets[i]!;
          if (wx >= t.x && wx <= t.x + t.w && wy >= t.y && wy <= t.y + t.h) {
            return { id: t.id, target: t };
          }
        }
        return null;
      },
      (id) => hoverTargets.find((t) => t.id === id) ?? null,
    );
    if (hit) {
      renderKeyValueTooltip(ctx, area, {
        anchorX: hit.cx,
        anchorY: hit.cy,
        title: hit.title,
        rows: hit.rows,
        accentColor: hit.color,
        font,
        alpha: eased,
      });
    }
  } else {
    clearStickyHoverTarget(cell.id);
  }
}
