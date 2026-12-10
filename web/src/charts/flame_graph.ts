import type { GridRect } from "../layout";
import type { FlameGraphCellSpec, FlameGraphFrameSpec } from "../protocol";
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

export type FlameGraphHitTarget =
  | { kind: "frame"; cellId: string; frameId: string; link: string | null }
  | { kind: "reset"; cellId: string };

interface FlameHitBox {
  x: number;
  y: number;
  w: number;
  h: number;
  target: FlameGraphHitTarget;
}

const zoomedFrameMap = new Map<string, string | null>();
const flameHitBoxesMap = new Map<string, FlameHitBox[]>();

export function zoomFlameGraphFrame(cellId: string, frameId: string | null): void {
  if (!frameId || zoomedFrameMap.get(cellId) === frameId) {
    zoomedFrameMap.delete(cellId);
  } else {
    zoomedFrameMap.set(cellId, frameId);
  }
}

export function getZoomedFlameFrameId(cellId: string): string | null {
  return zoomedFrameMap.get(cellId) ?? null;
}

export function hitTestFlameGraphTarget(
  wx: number,
  wy: number,
): FlameGraphHitTarget | null {
  for (const boxes of flameHitBoxesMap.values()) {
    for (const b of boxes) {
      if (wx >= b.x && wx <= b.x + b.w && wy >= b.y && wy <= b.y + b.h) {
        return b.target;
      }
    }
  }
  return null;
}

function fmtVal(val: number, unit: string): string {
  let s: string;
  if (Math.abs(val) < 1e-9) s = "0";
  else if (Math.abs(val) >= 100 || Math.abs(val - Math.round(val)) < 1e-4) s = val.toFixed(0);
  else if (Math.abs(val) >= 10) s = val.toFixed(1);
  else s = val.toFixed(2);
  const u = unit.trim();
  return u ? `${s} ${u}` : s;
}

export function renderFlameGraphChart(
  ctx: CanvasRenderingContext2D,
  cell: FlameGraphCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  pointerWorld: { x: number; y: number } | null,
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const isRev = cs.variant === "reverse";
  const isMono = cs.variant === "text";
  const s = cs.font_scale * computeCardUiScale(rect.width, rect.height);
  const font = isMono ? MONOSPACE_STACK : cs.font;
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  const mutedBase = isRev ? cs.reverse_ink : cs.muted;
  const padX = 16 * s;

  const hitBoxes: FlameHitBox[] = [];
  flameHitBoxesMap.set(cell.id, hitBoxes);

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
    ctx.fillText(truncateCanvasText(ctx, cell.label, rect.width - padX * 2 - 90 * s), rect.x + padX, curY);
    ctx.restore();
    curY += 22 * s;
  }

  // Package / Diff legend (interactive filter in package mode)
  const legBoxes: LegendHitBox[] = [];
  if (cell.package_legend.length > 0) {
    const legFontPx = Math.max(8.5, Math.round(9.5 * s));
    ctx.save();
    ctx.font = `600 ${legFontPx}px ${font}`;
    let lx = rect.x + padX;
    for (const item of cell.package_legend) {
      const alpha = cell.palette === "package" ? getLegendItemVisibility(cell.id, item.label) : 1;
      const vis = alpha >= 0.5;
      const tw = ctx.measureText(item.label).width;
      const bw = 13 * s + tw + 10 * s;
      if (lx + bw > rect.x + rect.width - padX - 80 * s) break;

      ctx.globalAlpha = Math.max(0.25, alpha);
      ctx.beginPath();
      addRoundedRectSubpath(ctx, lx, curY + 2 * s, 9 * s, 9 * s, 2.5 * s);
      ctx.fillStyle = item.color;
      ctx.fill();

      ctx.fillStyle = rgbaString(mutedBase, vis ? 0.92 : 0.45);
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(item.label, lx + 13 * s, curY + 6.5 * s);

      if (cell.palette === "package") {
        legBoxes.push({
          cellId: cell.id,
          label: item.label,
          relX: lx - rect.x - 2 * s,
          relY: curY - rect.y - 1 * s,
          width: bw,
          height: 15 * s,
        });
      }
      lx += bw + 4 * s;
    }
    ctx.restore();
    curY += 19 * s;
  }
  registerLegendHitBoxes(cell.id, legBoxes);

  if (cell.frames.length === 0) {
    clearStickyHoverTarget(cell.id);
    return;
  }

  // Resolve zoom frame (if user clicked a frame to zoom into it)
  const zoomId = zoomedFrameMap.get(cell.id) ?? null;
  const zoomedFrame = zoomId ? cell.frames.find((f) => f.id === zoomId) ?? null : null;
  const viewX0 = zoomedFrame ? zoomedFrame.x0 : 0;
  const viewX1 = zoomedFrame ? zoomedFrame.x1 : 1;
  const viewSpan = Math.max(1e-6, viewX1 - viewX0);

  // Reset Zoom pill at top-right when zoomed
  if (zoomedFrame) {
    const rLbl = "↺ Reset Zoom";
    ctx.save();
    ctx.font = `600 ${Math.max(8.5, Math.round(9.5 * s))}px ${font}`;
    const rw = ctx.measureText(rLbl).width + 14 * s;
    const rh = 18 * s;
    const rx = rect.x + rect.width - padX - rw;
    const ry = rect.y + 11 * s;
    ctx.beginPath();
    addRoundedRectSubpath(ctx, rx, ry, rw, rh, 5 * s);
    ctx.fillStyle = "rgba(9, 13, 22, 0.86)";
    ctx.fill();
    ctx.strokeStyle = rgbaString(cs.accent, 0.78);
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = cs.accent;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(rLbl, rx + rw * 0.5, ry + rh * 0.5 + 0.5);
    ctx.restore();

    hitBoxes.push({
      x: rx,
      y: ry,
      w: rw,
      h: rh,
      target: { kind: "reset", cellId: cell.id },
    });
  }

  const areaW = Math.max(40 * s, rect.width - padX * 2);
  const areaH = Math.max(40 * s, rect.y + rect.height - curY - 14 * s);
  // When zoomed into a deep frame, compact ancestors above (keep at most 2 breadcrumb rows) so the zoomed subtree gets tall, readable bars!
  const depthOffset = zoomedFrame ? Math.max(0, zoomedFrame.depth - 2) : 0;
  let visibleMaxDepth = 0;
  for (const fr of cell.frames) {
    if (zoomedFrame) {
      if (fr.depth < depthOffset) continue;
      if (fr.depth >= zoomedFrame.depth && (fr.x1 <= viewX0 + 1e-7 || fr.x0 >= viewX1 - 1e-7)) continue;
      if (fr.depth < zoomedFrame.depth && !(fr.x0 <= zoomedFrame.x0 + 1e-6 && fr.x1 >= zoomedFrame.x1 - 1e-6)) continue;
    }
    visibleMaxDepth = Math.max(visibleMaxDepth, fr.depth - depthOffset);
  }
  const nRows = Math.max(1, visibleMaxDepth + 1);
  const rowH = Math.max(10 * s, Math.min(28 * s, areaH / nRows));
  const gap = Math.min(2 * s, rowH * 0.12);
  const barFontPx = Math.max(7.5, Math.min(Math.round(9.8 * s), Math.floor(rowH * 0.62)));

  interface PlacedFlame {
    frame: FlameGraphFrameSpec;
    x0: number;
    y0: number;
    w: number;
    h: number;
    dimmed: boolean;
  }

  const placed: PlacedFlame[] = [];
  for (const fr of cell.frames) {
    if (fr.depth < depthOffset) continue;
    // Project frame into current zoomed X window
    let nx0: number;
    let nx1: number;
    let dimmed = false;
    if (zoomedFrame) {
      if (fr.depth < zoomedFrame.depth) {
        // Ancestor breadcrumb spans full width (dimmed) if it encloses zoomedFrame
        if (fr.x0 <= zoomedFrame.x0 + 1e-6 && fr.x1 >= zoomedFrame.x1 - 1e-6) {
          nx0 = 0;
          nx1 = 1;
          dimmed = true;
        } else {
          continue;
        }
      } else {
        if (fr.x1 <= viewX0 + 1e-7 || fr.x0 >= viewX1 - 1e-7) continue;
        nx0 = Math.max(0, (fr.x0 - viewX0) / viewSpan);
        nx1 = Math.min(1, (fr.x1 - viewX0) / viewSpan);
      }
    } else {
      nx0 = fr.x0;
      nx1 = fr.x1;
    }

    const fx0 = rect.x + padX + nx0 * areaW;
    const fw = (nx1 - nx0) * areaW;
    if (fw < 1.2 * s) continue;

    const relDepth = fr.depth - depthOffset;
    const fy0 =
      cell.direction === "flame"
        ? rect.y + rect.height - 14 * s - (relDepth + 1) * rowH
        : curY + relDepth * rowH;
    const fh = rowH - gap;
    if (fy0 < curY - 2 * s || fy0 + fh > rect.y + rect.height - 6 * s) continue;

    if (cell.palette === "package" && getLegendItemVisibility(cell.id, fr.package) < 0.5) {
      dimmed = true;
    }

    placed.push({ frame: fr, x0: fx0, y0: fy0, w: fw, h: fh, dimmed });
    hitBoxes.push({
      x: fx0,
      y: fy0,
      w: fw,
      h: fh,
      target: { kind: "frame", cellId: cell.id, frameId: fr.id, link: fr.link },
    });
  }

  // Sticky hover hit-test
  let hovered: PlacedFlame | null = null;
  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
  } else {
    const byId = new Map<string, PlacedFlame>();
    for (const pf of placed) byId.set(pf.frame.id, pf);
    hovered = resolveStickyHoverTarget<string, PlacedFlame>(
      cell.id,
      pointerWorld,
      (wx, wy) => {
        for (const pf of placed) {
          if (wx >= pf.x0 && wx <= pf.x0 + pf.w && wy >= pf.y0 && wy <= pf.y0 + pf.h) {
            return { id: pf.frame.id, target: pf };
          }
        }
        return null;
      },
      (id) => byId.get(id) ?? null,
    );
  }

  // Render frames
  ctx.save();
  for (const pf of placed) {
    const isHov = hovered?.frame.id === pf.frame.id;
    const fillCol = isHov ? lightenHex(pf.frame.color, 0.18) : pf.frame.color;
    const alpha = pf.dimmed ? 0.32 : isHov ? 0.98 : 0.88;

    ctx.beginPath();
    addRoundedRectSubpath(ctx, pf.x0 + 0.5, pf.y0, Math.max(1.5, pf.w - 1), pf.h, 3.5 * s);
    ctx.fillStyle = rgbaString(fillCol, alpha);
    ctx.fill();
    ctx.strokeStyle = isHov ? "#ffffff" : "rgba(15, 23, 42, 0.55)";
    ctx.lineWidth = isHov ? 1.4 : 0.8;
    ctx.stroke();

    if (pf.w >= 32 * s) {
      ctx.font = `700 ${barFontPx}px ${font}`;
      const rawLbl =
        pf.w >= 110 * s
          ? `${pf.frame.name} (${pf.frame.pct.toFixed(1)}%)`
          : pf.frame.name;
      const fitLbl = truncateCanvasText(ctx, rawLbl, pf.w - 10 * s);
      ctx.fillStyle = pf.dimmed ? "rgba(226, 232, 240, 0.8)" : "#0f172a";
      ctx.textAlign = "left";
      ctx.textBaseline = "middle";
      ctx.fillText(fitLbl, pf.x0 + 5 * s, pf.y0 + pf.h * 0.5 + 0.5);
    }
  }
  ctx.restore();

  // Rich Hover Tooltip
  if (hovered) {
    const fr = hovered.frame;
    const rows: Array<[string, string]> = [
      ["Module", fr.package],
      ["Total", `${fmtVal(fr.value, cell.unit)} (${fr.pct.toFixed(1)}%)`],
      ["Self", fmtVal(fr.self_value, cell.unit)],
    ];
    if (fr.diff !== null) {
      const sign = fr.diff > 0 ? "+" : "";
      rows.push(["Diff", `${sign}${(fr.diff * 100).toFixed(0)}%`]);
    }
    rows.push(["Action", fr.link ? "Click: zoom · Ctrl+Click: source" : "Click to zoom"]);
    renderKeyValueTooltip(ctx, rect, {
      anchorX: hovered.x0 + hovered.w * 0.5,
      anchorY: hovered.y0 + hovered.h * 0.5,
      accentColor: fr.color,
      title: fr.name,
      rows,
      highlightRowIndex: 1,
      font,
      alpha: 0.96,
    });
  }
}
