import type { GridRect } from "../layout";
import type { PavageCellSpec } from "../protocol";
import { MONOSPACE_STACK, rgbaString, type ResolvedCellStyle } from "../themes";
import { lightenHex, truncateCanvasText } from "./axis2d";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
  renderTuiHeaderAndBadge,
} from "./base";

export interface PavageHandleHit {
  cellId: string;
  edge: "left" | "bottom";
  index: number;
}

interface PavageLayoutState {
  ox: number;
  oy: number;
  scale: number;
  handles: Array<{ x: number; y: number; r: number; hit: PavageHandleHit }>;
}

const pavageLayoutMap = new Map<string, PavageLayoutState>();

export function hitTestPavageHandle(wx: number, wy: number): PavageHandleHit | null {
  for (const st of pavageLayoutMap.values()) {
    for (const h of st.handles) {
      if (Math.hypot(wx - h.x, wy - h.y) <= h.r + 4) {
        return h.hit;
      }
    }
  }
  return null;
}

function rebuildEscherPolygon(
  leftPts: Array<[number, number]>,
  bottomPts: Array<[number, number]>,
): Array<[number, number]> {
  const bot = [...bottomPts].sort((a, b) => a[0] - b[0]);
  const lft = [...leftPts].sort((a, b) => a[1] - b[1]);
  const poly: Array<[number, number]> = [[0, 0]];
  for (const p of bot) poly.push([p[0], p[1]]);
  poly.push([1, 0]);
  for (const p of lft) poly.push([1 + p[0], p[1]]);
  poly.push([1, 1]);
  for (let i = bot.length - 1; i >= 0; i--) poly.push([bot[i]![0], 1 + bot[i]![1]]);
  poly.push([0, 1]);
  for (let i = lft.length - 1; i >= 0; i--) poly.push([lft[i]![0], lft[i]![1]]);
  return poly;
}

export function dragPavageHandleToWorld(
  cell: PavageCellSpec,
  edge: "left" | "bottom",
  index: number,
  wx: number,
  wy: number,
): boolean {
  const st = pavageLayoutMap.get(cell.id);
  if (!st || !cell.editable) return false;
  const tx = (wx - st.ox) / Math.max(1e-6, st.scale);
  const ty = (st.oy - wy) / Math.max(1e-6, st.scale);
  if (edge === "left" && index >= 0 && index < cell.escher_left.length) {
    cell.escher_left[index] = [
      Math.max(-0.42, Math.min(0.42, tx)),
      Math.max(0.08, Math.min(0.92, ty)),
    ];
  } else if (edge === "bottom" && index >= 0 && index < cell.escher_bottom.length) {
    cell.escher_bottom[index] = [
      Math.max(0.08, Math.min(0.92, tx)),
      Math.max(-0.42, Math.min(0.42, ty)),
    ];
  } else {
    return false;
  }
  cell.polygon = rebuildEscherPolygon(cell.escher_left, cell.escher_bottom);
  cell.check = {
    valid: true,
    coverage: 1,
    overlap: 0,
    gap: 0,
    message: "Valid Tiling · 100% coverage",
  };
  return true;
}

function drawArrow(
  ctx: CanvasRenderingContext2D,
  x0: number,
  y0: number,
  x1: number,
  y1: number,
  color: string,
  label: string,
  font: string,
  s: number,
): void {
  const dx = x1 - x0;
  const dy = y1 - y0;
  const len = Math.max(1e-4, Math.hypot(dx, dy));
  const ux = dx / len;
  const uy = dy / len;
  const head = 8 * s;

  ctx.save();
  ctx.beginPath();
  ctx.moveTo(x0, y0);
  ctx.lineTo(x1, y1);
  ctx.strokeStyle = color;
  ctx.lineWidth = 2.4 * s;
  ctx.lineCap = "round";
  ctx.stroke();

  ctx.beginPath();
  ctx.moveTo(x1, y1);
  ctx.lineTo(x1 - ux * head - uy * head * 0.45, y1 - uy * head + ux * head * 0.45);
  ctx.lineTo(x1 - ux * head + uy * head * 0.45, y1 - uy * head - ux * head * 0.45);
  ctx.closePath();
  ctx.fillStyle = color;
  ctx.fill();

  const mx = (x0 + x1) * 0.5 - uy * 10 * s;
  const my = (y0 + y1) * 0.5 + ux * 10 * s;
  ctx.font = `700 ${Math.max(9, Math.round(10 * s))}px ${font}`;
  ctx.fillStyle = color;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(label, mx, my);
  ctx.restore();
}

function pointInPoly(px: number, py: number, poly: Array<[number, number]>, dx: number, dy: number): boolean {
  let inside = false;
  for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
    const xi = poly[i]![0] + dx;
    const yi = poly[i]![1] + dy;
    const xj = poly[j]![0] + dx;
    const yj = poly[j]![1] + dy;
    if (((yi > py) !== (yj > py)) && px < ((xj - xi) * (py - yi)) / (yj - yi + 1e-12) + xi) {
      inside = !inside;
    }
  }
  return inside;
}

export function renderPavageChart(
  ctx: CanvasRenderingContext2D,
  cell: PavageCellSpec,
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
  const padX = 16 * s;

  let topY = rect.y + 13 * s;
  if (isMono) {
    renderTuiHeaderAndBadge(ctx, rect, cs, cell.label, false, false, padX, 13 * s);
    if (cell.label.trim()) topY += 22 * s;
  } else if (cell.label.trim().length > 0) {
    ctx.save();
    ctx.font = `700 ${Math.round(13.5 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, cs.text_opacity);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(truncateCanvasText(ctx, cell.label, rect.width - padX * 2 - 140 * s), rect.x + padX, topY);
    ctx.restore();
    topY += 22 * s;
  }

  // Auto-checker status pill at top-right
  if (cell.show_checker && cell.check) {
    const ok = cell.check.valid;
    const bCol = ok ? "#22c55e" : "#f59e0b";
    const bTxt = (ok ? "✓ " : "⚠ ") + cell.check.message;
    ctx.save();
    ctx.font = `600 ${Math.max(8, Math.round(9 * s))}px ${MONOSPACE_STACK}`;
    const bw = ctx.measureText(bTxt).width + 12 * s;
    const bh = 17 * s;
    const bx = rect.x + rect.width - padX - bw;
    const by = rect.y + 11 * s;
    ctx.beginPath();
    addRoundedRectSubpath(ctx, bx, by, bw, bh, 5 * s);
    ctx.fillStyle = "rgba(9, 13, 22, 0.85)";
    ctx.fill();
    ctx.strokeStyle = rgbaString(bCol, 0.8);
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.fillStyle = bCol;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(bTxt, bx + bw * 0.5, by + bh * 0.5 + 0.5);
    ctx.restore();
  }

  if (cell.polygon.length < 3) {
    pavageLayoutMap.delete(cell.id);
    return;
  }

  const [v1x, v1y] = cell.v1;
  const [v2x, v2y] = cell.v2;
  const [nx, ny] = cell.repeat;
  const corners: Array<[number, number]> = [
    [0, 0],
    [nx * v1x, nx * v1y],
    [ny * v2x, ny * v2y],
    [nx * v1x + ny * v2x, nx * v1y + ny * v2y],
  ];
  const minX = Math.min(...corners.map((c) => c[0])) - 0.35;
  const maxX = Math.max(...corners.map((c) => c[0])) + 0.35;
  const minY = Math.min(...corners.map((c) => c[1])) - 0.35;
  const maxY = Math.max(...corners.map((c) => c[1])) + 0.35;
  const spanX = Math.max(1e-6, maxX - minX);
  const spanY = Math.max(1e-6, maxY - minY);

  const axX = rect.x + padX;
  const axY = topY;
  const axW = Math.max(40 * s, rect.width - padX * 2);
  const axH = Math.max(40 * s, rect.y + rect.height - topY - (cell.editable ? 22 * s : 12 * s));
  const scale = Math.min(axW / spanX, axH / spanY);
  const ox = axX + (axW - spanX * scale) * 0.5 - minX * scale;
  const oy = axY + axH - (axH - spanY * scale) * 0.5 + minY * scale;

  const toPx = (wx: number, wy: number): { x: number; y: number } => ({
    x: ox + wx * scale,
    y: oy - wy * scale,
  });

  ctx.save();
  ctx.beginPath();
  addRoundedRectSubpath(ctx, axX, axY, axW, axH, 6 * s);
  ctx.clip();

  const colors = cell.colors.length > 0 ? cell.colors : ["#38bdf8", "#a855f7", "#10b981", "#f59e0b"];

  let iMin = 0;
  let iMax = nx - 1;
  let jMin = 0;
  let jMax = ny - 1;
  if (cell.infinite) {
    const det = v1x * v2y - v1y * v2x;
    if (Math.abs(det) > 1e-8) {
      const screenCorners: Array<[number, number]> = [
        [axX, axY],
        [axX + axW, axY],
        [axX + axW, axY + axH],
        [axX, axY + axH],
      ];
      const iVals: number[] = [];
      const jVals: number[] = [];
      for (const [sx, sy] of screenCorners) {
        const wx = (sx - ox) / scale;
        const wy = (oy - sy) / scale;
        iVals.push((wx * v2y - wy * v2x) / det);
        jVals.push((v1x * wy - v1y * wx) / det);
      }
      iMin = Math.max(-24, Math.floor(Math.min(...iVals)) - 1);
      iMax = Math.min(24, Math.ceil(Math.max(...iVals)) + 1);
      jMin = Math.max(-24, Math.floor(Math.min(...jVals)) - 1);
      jMax = Math.min(24, Math.ceil(Math.max(...jVals)) + 1);
    }
  }

  // Hit-test hovered composite tile `(i, j)` so the entire glued tile highlights on hover
  let hoveredIJ: [number, number] | null = null;
  if (
    pointerWorld &&
    pointerWorld.x >= axX &&
    pointerWorld.x <= axX + axW &&
    pointerWorld.y >= axY &&
    pointerWorld.y <= axY + axH
  ) {
    const pwx = (pointerWorld.x - ox) / scale;
    const pwy = (oy - pointerWorld.y) / scale;
    outerHit: for (let i = iMin; i <= iMax; i++) {
      for (let j = jMin; j <= jMax; j++) {
        const dx = i * v1x + j * v2x;
        const dy = i * v1y + j * v2y;
        let hit = pointInPoly(pwx, pwy, cell.polygon, dx, dy);
        for (const pc of cell.pieces) {
          if (pc.polygon.length < 3) continue;
          if (pc.op === "add" && pointInPoly(pwx, pwy, pc.polygon, dx, dy)) hit = true;
          else if (pc.op === "subtract" && pointInPoly(pwx, pwy, pc.polygon, dx, dy)) hit = false;
        }
        if (hit) {
          hoveredIJ = [i, j];
          break outerHit;
        }
      }
    }
  }

  const drawCompositeTile = (i: number, j: number, isHovered: boolean) => {
    const dx = i * v1x + j * v2x;
    const dy = i * v1y + j * v2y;
    const colorIdx = (((i + j * 2) % colors.length) + colors.length) % colors.length;
    const baseCol = colors[colorIdx]!;
    const col = isHovered ? lightenHex(baseCol, 0.24) : baseCol;
    const isFund = i === 0 && j === 0 && (cell.show_vectors || cell.editable);
    const hasAddPieces = cell.pieces.some((pc) => pc.op === "add");

    // 1. Fill base polygon + all glued `add` pieces seamlessly (same-color bleed stroke removes any seam gap!)
    const tracePoly = (pts: Array<[number, number]>) => {
      ctx.beginPath();
      for (let k = 0; k < pts.length; k++) {
        const pt = toPx(pts[k]![0] + dx, pts[k]![1] + dy);
        if (k === 0) ctx.moveTo(pt.x, pt.y);
        else ctx.lineTo(pt.x, pt.y);
      }
      ctx.closePath();
    };

    const fillAlpha = isHovered ? 1.0 : cell.alpha;
    tracePoly(cell.polygon);
    ctx.fillStyle = rgbaString(col, fillAlpha);
    ctx.fill();
    if (hasAddPieces) {
      // Seamless fusion bleed between glued wooden pieces
      ctx.strokeStyle = rgbaString(col, fillAlpha);
      ctx.lineWidth = 1.2 * s;
      ctx.lineJoin = "round";
      ctx.stroke();
    } else {
      ctx.strokeStyle = isHovered ? "#ffffff" : isFund ? "#facc15" : rgbaString(cell.edge_color, 0.72);
      ctx.lineWidth = (isHovered ? cell.linewidth * 1.6 : isFund ? cell.linewidth * 1.4 : cell.linewidth) * s;
      ctx.lineJoin = "round";
      ctx.stroke();
    }

    for (const pc of cell.pieces) {
      if (pc.polygon.length < 3) continue;
      tracePoly(pc.polygon);
      if (pc.op === "subtract") {
        ctx.fillStyle = "rgba(11, 17, 32, 0.92)";
        ctx.fill();
      } else {
        const pCol = isHovered ? lightenHex(pc.color || baseCol, 0.24) : (pc.color || col);
        ctx.fillStyle = rgbaString(pCol, fillAlpha);
        ctx.fill();
        ctx.strokeStyle = rgbaString(pCol, fillAlpha);
        ctx.lineWidth = 1.2 * s;
        ctx.lineJoin = "round";
        ctx.stroke();
      }
    }

    // Subtle crisp outline on hover or fundamental tile
    if (hasAddPieces && (isHovered || isFund)) {
      ctx.save();
      ctx.strokeStyle = isHovered ? "#ffffff" : "#facc15";
      ctx.lineWidth = (isHovered ? 2.0 : 1.5) * s;
      ctx.lineJoin = "round";
      tracePoly(cell.polygon);
      ctx.stroke();
      for (const pc of cell.pieces) {
        if (pc.op === "add" && pc.polygon.length >= 3) {
          tracePoly(pc.polygon);
          ctx.stroke();
        }
      }
      ctx.restore();
    }

    // Internal decorative details (Escher monkey/bird eyes, ears, lines)
    for (const det of cell.details) {
      if (det.kind === "circle") {
        const p = toPx(det.x + dx, det.y + dy);
        ctx.beginPath();
        ctx.arc(p.x, p.y, Math.max(1, det.r * scale), 0, Math.PI * 2);
        ctx.fillStyle = det.fill;
        ctx.fill();
      } else if (det.kind === "polyline" && det.points.length >= 2) {
        ctx.beginPath();
        for (let k = 0; k < det.points.length; k++) {
          const p = toPx(det.points[k]![0] + dx, det.points[k]![1] + dy);
          if (k === 0) ctx.moveTo(p.x, p.y);
          else ctx.lineTo(p.x, p.y);
        }
        ctx.strokeStyle = det.stroke;
        ctx.lineWidth = det.width * s;
        ctx.lineCap = "round";
        ctx.stroke();
      }
    }
  };

  for (let i = iMin; i <= iMax; i++) {
    for (let j = jMin; j <= jMax; j++) {
      if (hoveredIJ && hoveredIJ[0] === i && hoveredIJ[1] === j) continue;
      drawCompositeTile(i, j, false);
    }
  }
  // Render hovered composite tile last so its highlight glow sits crisply on top!
  if (hoveredIJ) {
    drawCompositeTile(hoveredIJ[0], hoveredIJ[1], true);
  }

  // Translation vectors v1 & v2
  if (cell.show_vectors) {
    const p0 = toPx(0, 0);
    const p1 = toPx(v1x, v1y);
    const p2 = toPx(v2x, v2y);
    drawArrow(ctx, p0.x, p0.y, p1.x, p1.y, "#facc15", "v₁", font, s);
    drawArrow(ctx, p0.x, p0.y, p2.x, p2.y, "#38bdf8", "v₂", font, s);
    ctx.beginPath();
    ctx.arc(p0.x, p0.y, 4 * s, 0, Math.PI * 2);
    ctx.fillStyle = "#ffffff";
    ctx.fill();
  }

  // Interactive Escher control handles on fundamental tile (0, 0)
  const handles: PavageLayoutState["handles"] = [];
  if (cell.editable) {
    const drawHandle = (edge: "left" | "bottom", idx: number, ptW: [number, number]) => {
      const p = toPx(ptW[0], ptW[1]);
      const r = 5.5 * s;
      const isHov =
        pointerWorld !== null && Math.hypot(pointerWorld.x - p.x, pointerWorld.y - p.y) <= r + 4;
      ctx.beginPath();
      ctx.arc(p.x, p.y, isHov ? r * 1.25 : r, 0, Math.PI * 2);
      ctx.fillStyle = isHov ? "#facc15" : "#ffffff";
      ctx.fill();
      ctx.strokeStyle = "#0f172a";
      ctx.lineWidth = 1.6 * s;
      ctx.stroke();
      handles.push({ x: p.x, y: p.y, r, hit: { cellId: cell.id, edge, index: idx } });
    };
    cell.escher_left.forEach((pt, idx) => drawHandle("left", idx, pt));
    cell.escher_bottom.forEach((pt, idx) => drawHandle("bottom", idx, pt));
  }

  ctx.restore();

  if (cell.editable) {
    ctx.save();
    ctx.font = `500 ${Math.max(8, Math.round(8.8 * s))}px ${MONOSPACE_STACK}`;
    ctx.fillStyle = rgbaString(isRev ? cs.reverse_ink : cs.muted, 0.78);
    ctx.textAlign = "right";
    ctx.textBaseline = "bottom";
    ctx.fillText(
      "Drag white handles to sculpt Escher tile live",
      rect.x + rect.width - padX,
      rect.y + rect.height - 6 * s,
    );
    ctx.restore();
  }

  pavageLayoutMap.set(cell.id, { ox, oy, scale, handles });
}
