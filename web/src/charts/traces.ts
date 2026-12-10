import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import type { IconSpec, TracesCellSpec, TracesSpanSpec } from "../protocol";
import { MONOSPACE_STACK, rgbaString, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  getLegendItemVisibility,
  lightenHex,
  registerLegendHitBoxes,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  truncateCanvasText,
  type LegendHitBox,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
  renderTuiHeaderAndBadge,
} from "./base";

export type TracesHitTarget =
  | { kind: "toggle"; cellId: string; spanId: string }
  | { kind: "link"; cellId: string; spanId: string; url: string };

interface TracesInteractiveBox {
  x: number;
  y: number;
  w: number;
  h: number;
  target: TracesHitTarget;
}

const collapsedSpansMap = new Map<string, Set<string>>();
const interactiveBoxesMap = new Map<string, TracesInteractiveBox[]>();

export function toggleTraceSpanCollapse(cellId: string, spanId: string): boolean {
  let set = collapsedSpansMap.get(cellId);
  if (!set) {
    set = new Set<string>();
    collapsedSpansMap.set(cellId, set);
  }
  if (set.has(spanId)) {
    set.delete(spanId);
    return false;
  }
  set.add(spanId);
  return true;
}

export function isTraceSpanCollapsed(cellId: string, spanId: string): boolean {
  return collapsedSpansMap.get(cellId)?.has(spanId) ?? false;
}

export function hitTestTracesTarget(wx: number, wy: number): TracesHitTarget | null {
  for (const boxes of interactiveBoxesMap.values()) {
    for (const b of boxes) {
      if (wx >= b.x && wx <= b.x + b.w && wy >= b.y && wy <= b.y + b.h) {
        return b.target;
      }
    }
  }
  return null;
}

function fmtDur(val: number, unit: string): string {
  let s: string;
  if (Math.abs(val) < 1e-9) s = "0";
  else if (Math.abs(val) >= 100 || Math.abs(val - Math.round(val)) < 1e-4) s = val.toFixed(0);
  else if (Math.abs(val) >= 10) s = val.toFixed(1);
  else s = val.toFixed(2);
  const u = unit.trim();
  return u ? `${s} ${u}` : s;
}

function getVisibleSpans(cell: TracesCellSpec): TracesSpanSpec[] {
  const collapsed = collapsedSpansMap.get(cell.id);
  const hiddenByCollapse = new Set<string>();
  const out: TracesSpanSpec[] = [];

  for (const sp of cell.spans) {
    if (sp.parent && (hiddenByCollapse.has(sp.parent) || collapsed?.has(sp.parent))) {
      hiddenByCollapse.add(sp.id);
      continue;
    }
    if (getLegendItemVisibility(cell.id, sp.service) < 0.05) {
      continue;
    }
    out.push(sp);
  }
  return out;
}

export function renderTracesChart(
  ctx: CanvasRenderingContext2D,
  cell: TracesCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  pointerWorld: { x: number; y: number } | null,
  dpr: number,
  iconsMap: Record<string, IconSpec>,
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const isRev = cs.variant === "reverse";
  const isMono = cs.variant === "text";
  const s = cs.font_scale * computeCardUiScale(rect.width, rect.height);
  const font = isMono ? MONOSPACE_STACK : cs.font;
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  const mutedBase = isRev ? cs.reverse_ink : cs.muted;
  const padX = 16 * s;

  let curY = rect.y + 13 * s;
  if (isMono) {
    renderTuiHeaderAndBadge(ctx, rect, cs, cell.label, false, false, padX, 13 * s);
    if (cell.label.trim()) curY += 22 * s;
  } else if (cell.label.trim().length > 0) {
    ctx.save();
    ctx.font = `700 ${Math.round(14 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, cs.text_opacity);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(truncateCanvasText(ctx, cell.label, rect.width - padX * 2), rect.x + padX, curY);
    ctx.restore();
    curY += 22 * s;
  }

  // Service legend (interactive Grafana-style filter)
  const legBoxes: LegendHitBox[] = [];
  if (cell.service_legend.length > 0) {
    const legFontPx = Math.max(8.5, Math.round(9.5 * s));
    ctx.save();
    ctx.font = `600 ${legFontPx}px ${font}`;
    let lx = rect.x + padX;
    for (const item of cell.service_legend) {
      const alpha = getLegendItemVisibility(cell.id, item.label);
      const vis = alpha >= 0.5;
      const tw = ctx.measureText(item.label).width;
      const bw = 13 * s + tw + 10 * s;
      if (lx + bw > rect.x + rect.width - padX) break;

      ctx.globalAlpha = Math.max(0.25, alpha);
      ctx.beginPath();
      addRoundedRectSubpath(ctx, lx, curY + 2 * s, 9 * s, 9 * s, 2.5 * s);
      ctx.fillStyle = item.color;
      ctx.fill();

      ctx.fillStyle = rgbaString(mutedBase, vis ? 0.92 : 0.45);
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(item.label, lx + 13 * s, curY + 6.5 * s);

      legBoxes.push({
        cellId: cell.id,
        label: item.label,
        relX: lx - rect.x - 2 * s,
        relY: curY - rect.y - 1 * s,
        width: bw,
        height: 15 * s,
      });
      lx += bw + 4 * s;
    }
    ctx.restore();
    curY += 19 * s;
  }
  registerLegendHitBoxes(cell.id, legBoxes);

  const spans = getVisibleSpans(cell);
  const boxes: TracesInteractiveBox[] = [];
  interactiveBoxesMap.set(cell.id, boxes);

  if (spans.length === 0) {
    clearStickyHoverTarget(cell.id);
    return;
  }

  const tMin = cell.t_min;
  const tMax = cell.t_max > tMin ? cell.t_max : tMin + 1;
  const tSpan = tMax - tMin;

  const treeW = Math.max(135 * s, Math.min(270 * s, rect.width * 0.37));
  const tlX0 = rect.x + padX + treeW + 10 * s;
  const tlX1 = rect.x + rect.width - padX;
  const tlW = Math.max(40 * s, tlX1 - tlX0);

  // Time axis header ticks & vertical gridlines
  const tickFontPx = Math.max(8, Math.round(9 * s));
  ctx.save();
  ctx.font = `500 ${tickFontPx}px ${MONOSPACE_STACK}`;
  for (let k = 0; k <= 4; k++) {
    const frac = k / 4;
    const gx = tlX0 + frac * tlW;
    const tv = tMin + frac * tSpan;
    ctx.beginPath();
    ctx.moveTo(gx, curY + 13 * s);
    ctx.lineTo(gx, rect.y + rect.height - 10 * s);
    ctx.strokeStyle = rgbaString(mutedBase, 0.14);
    ctx.lineWidth = 1;
    ctx.stroke();

    ctx.fillStyle = rgbaString(mutedBase, 0.8);
    ctx.textAlign = k === 4 ? "right" : "left";
    ctx.textBaseline = "top";
    ctx.fillText(fmtDur(tv, cell.unit), k === 4 ? gx : gx + 2 * s, curY);
  }
  curY += 17 * s;

  // Vertical splitter between tree and waterfall
  ctx.beginPath();
  ctx.moveTo(tlX0 - 6 * s, curY - 3 * s);
  ctx.lineTo(tlX0 - 6 * s, rect.y + rect.height - 10 * s);
  ctx.strokeStyle = rgbaString(mutedBase, 0.28);
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.restore();

  const availH = Math.max(30 * s, rect.y + rect.height - 10 * s - curY);
  const rowH = Math.max(19 * s, Math.min(28 * s, availH / Math.max(1, spans.length)));
  const barH = Math.max(9.5 * s, rowH * 0.56);
  const rowFontPx = Math.max(8.8, Math.round(10 * s));
  const durFontPx = Math.max(8, Math.round(8.8 * s));

  interface PlacedSpanRow {
    span: TracesSpanSpec;
    y0: number;
    yc: number;
    bx0: number;
    bx1: number;
  }

  const placedRows: PlacedSpanRow[] = [];
  for (let i = 0; i < spans.length; i++) {
    const sp = spans[i]!;
    const y0 = curY + i * rowH;
    if (y0 + rowH > rect.y + rect.height - 4 * s) break;
    const yc = y0 + rowH * 0.5;
    const bx0 = tlX0 + ((sp.start - tMin) / tSpan) * tlW;
    const bx1 = Math.max(bx0 + 3.5 * s, tlX0 + ((sp.start + sp.duration - tMin) / tSpan) * tlW);
    placedRows.push({ span: sp, y0, yc, bx0, bx1 });
  }

  // Sticky hover hit-test on rows
  let hoveredRow: PlacedSpanRow | null = null;
  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
  } else {
    const byId = new Map<string, PlacedSpanRow>();
    for (const pr of placedRows) byId.set(pr.span.id, pr);
    hoveredRow = resolveStickyHoverTarget<string, PlacedSpanRow>(
      cell.id,
      pointerWorld,
      (wx, wy) => {
        if (wx < rect.x + padX - 4 * s || wx > tlX1 + 4 * s) return null;
        for (const pr of placedRows) {
          if (wy >= pr.y0 && wy <= pr.y0 + rowH) {
            return { id: pr.span.id, target: pr };
          }
        }
        return null;
      },
      (id) => byId.get(id) ?? null,
    );
  }

  // Draw rows
  ctx.save();
  for (let i = 0; i < placedRows.length; i++) {
    const pr = placedRows[i]!;
    const sp = pr.span;
    const isHov = hoveredRow?.span.id === sp.id;

    // Alternating / hover row band
    if (isHov) {
      ctx.fillStyle = rgbaString(cs.accent, isRev ? 0.2 : 0.12);
      ctx.fillRect(rect.x + padX - 4 * s, pr.y0, tlX1 - rect.x - padX + 8 * s, rowH);
    } else if (i % 2 === 1) {
      ctx.fillStyle = isRev ? "rgba(0,0,0,0.06)" : "rgba(255,255,255,0.03)";
      ctx.fillRect(rect.x + padX - 4 * s, pr.y0, tlX1 - rect.x - padX + 8 * s, rowH);
    }

    // Tree indent & branch connector
    const indent = rect.x + padX + sp.depth * 14 * s;
    if (sp.depth > 0) {
      ctx.beginPath();
      ctx.moveTo(indent - 7 * s, pr.y0);
      ctx.lineTo(indent - 7 * s, pr.yc);
      ctx.lineTo(indent - 2 * s, pr.yc);
      ctx.strokeStyle = rgbaString(mutedBase, 0.35);
      ctx.lineWidth = 1;
      ctx.stroke();
    }

    let tx = indent;
    if (sp.has_children) {
      const isCol = isTraceSpanCollapsed(cell.id, sp.id);
      ctx.beginPath();
      if (isCol) {
        // Right chevron ▶
        ctx.moveTo(tx + 1 * s, pr.yc - 3.5 * s);
        ctx.lineTo(tx + 6.5 * s, pr.yc);
        ctx.lineTo(tx + 1 * s, pr.yc + 3.5 * s);
      } else {
        // Down chevron ▼
        ctx.moveTo(tx, pr.yc - 2.5 * s);
        ctx.lineTo(tx + 6.5 * s, pr.yc - 2.5 * s);
        ctx.lineTo(tx + 3.25 * s, pr.yc + 3 * s);
      }
      ctx.closePath();
      ctx.fillStyle = rgbaString(mutedBase, 0.9);
      ctx.fill();

      boxes.push({
        x: tx - 4 * s,
        y: pr.y0,
        w: 14 * s,
        h: rowH,
        target: { kind: "toggle", cellId: cell.id, spanId: sp.id },
      });
      tx += 11 * s;
    } else {
      tx += 4 * s;
    }

    // Optional icon
    const icSpec = sp.icon_id ? iconsMap[sp.icon_id] : undefined;
    if (icSpec) {
      drawIconCanvas(ctx, icSpec, tx + 5.5 * s, pr.yc, 5.5 * s, sp.color, 1, true, dpr);
      tx += 14 * s;
    }

    // Status dot for warn/error
    if (sp.status === "warn" || sp.status === "error") {
      ctx.beginPath();
      ctx.arc(tx + 3 * s, pr.yc, 3 * s, 0, Math.PI * 2);
      ctx.fillStyle = sp.status === "error" ? "#ef4444" : "#f59e0b";
      ctx.fill();
      tx += 9 * s;
    }

    const maxNameW = Math.max(24 * s, tlX0 - 12 * s - tx);

    ctx.font = `${sp.has_children ? 700 : 500} ${rowFontPx}px ${font}`;
    const fitName = truncateCanvasText(ctx, sp.name, maxNameW);
    ctx.fillStyle = rgbaString(txtBase, isHov ? 1 : 0.92);
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.fillText(fitName, tx, pr.yc + 0.5);

    // Silent full-row clickable link (cursor changes to pointer naturally, no visual badge clutter)
    if (sp.link) {
      boxes.push({
        x: tx - 2 * s,
        y: pr.y0,
        w: Math.max(20 * s, tlX1 - tx + 4 * s),
        h: rowH,
        target: { kind: "link", cellId: cell.id, spanId: sp.id, url: sp.link },
      });
    }

    // Waterfall timing bar
    const baseCol = sp.status === "error" ? "#ef4444" : sp.color;
    const barCol = isHov ? lightenHex(baseCol, 0.18) : baseCol;
    const isCrit = sp.on_critical_path && cell.critical_path;

    ctx.beginPath();
    addRoundedRectSubpath(ctx, pr.bx0, pr.yc - barH * 0.5, pr.bx1 - pr.bx0, barH, 3.5 * s);
    ctx.fillStyle = rgbaString(barCol, isHov ? 0.98 : 0.88);
    ctx.fill();

    if (isCrit) {
      ctx.lineWidth = 1.6 * s;
      ctx.strokeStyle = "#facc15";
      ctx.stroke();
    }

    if (cell.show_duration) {
      const dStr = fmtDur(sp.duration, cell.unit);
      ctx.font = `600 ${durFontPx}px ${MONOSPACE_STACK}`;
      const dw = ctx.measureText(dStr).width;
      ctx.textBaseline = "middle";
      if (pr.bx1 + dw + 8 * s <= tlX1) {
        ctx.fillStyle = rgbaString(mutedBase, 0.9);
        ctx.textAlign = "left";
        ctx.fillText(dStr, pr.bx1 + 5 * s, pr.yc + 0.5);
      } else if (pr.bx1 - pr.bx0 >= dw + 10 * s) {
        ctx.fillStyle = "#0f172a";
        ctx.textAlign = "left";
        ctx.fillText(dStr, pr.bx0 + 5 * s, pr.yc + 0.5);
      }
    }
  }
  ctx.restore();

  // Rich hover tooltip (description, self-time, critical path, clickable link hint, tags)
  if (hoveredRow) {
    const sp = hoveredRow.span;
    const rows: Array<[string, string]> = [
      ["Service", sp.service],
      ["Duration", `${fmtDur(sp.duration, cell.unit)} (self: ${fmtDur(sp.self_time, cell.unit)})`],
      ["Window", `${fmtDur(sp.start, cell.unit)} → ${fmtDur(sp.start + sp.duration, cell.unit)}`],
    ];
    if (sp.status !== "ok") rows.push(["Status", sp.status.toUpperCase()]);
    if (sp.on_critical_path && cell.critical_path) rows.push(["Critical", "Yes (longest path)"]);
    if (sp.description) rows.push(["Info", sp.description]);
    if (sp.link) {
      const shortUrl = sp.link.length > 34 ? sp.link.slice(0, 31) + "..." : sp.link;
      rows.push(["Link ↗", shortUrl]);
    }
    for (const [tk, tv] of Object.entries(sp.tags)) {
      rows.push([tk, tv]);
    }
    renderKeyValueTooltip(ctx, rect, {
      anchorX: Math.min(tlX1 - 20 * s, (hoveredRow.bx0 + hoveredRow.bx1) * 0.5),
      anchorY: hoveredRow.yc,
      accentColor: sp.status === "error" ? "#ef4444" : sp.color,
      title: sp.name,
      rows,
      highlightRowIndex: 1,
      font,
      alpha: 0.96,
    });
  }
}
