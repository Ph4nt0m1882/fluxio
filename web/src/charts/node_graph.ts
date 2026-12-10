import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import type {
  IconSpec,
  NodeGraphCellSpec,
  NodeGraphEdgeSpec,
  NodeGraphNodeSpec,
} from "../protocol";
import { MONOSPACE_STACK, rgbaString, type ResolvedCellStyle } from "../themes";
import {
  clearStickyHoverTarget,
  lightenHex,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  truncateCanvasText,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  clearCellDataLinkHitBoxes,
  computeCardUiScale,
  registerDataLinkHitBox,
  renderCardSurfaceAndFrame,
  renderTuiHeaderAndBadge,
} from "./base";

export interface PlacedGraphNode {
  spec: NodeGraphNodeSpec;
  sx: number;
  sy: number;
  hw: number;
  hh: number;
}

interface NodeGraphLayoutCache {
  draggable: boolean;
  xMinPx: number;
  xMaxPx: number;
  yMinPx: number;
  yMaxPx: number;
  placed: Map<string, PlacedGraphNode>;
}

const graphLayoutMap = new Map<string, NodeGraphLayoutCache>();
const animatingGraphIds = new Set<string>();

export function isAnyNodeGraphAnimating(): boolean {
  return animatingGraphIds.size > 0;
}

export function clipRayFromNode(
  cx: number,
  cy: number,
  ux: number,
  uy: number,
  shape: "card" | "circle",
  hw: number,
  hh: number,
  pad: number,
): { x: number; y: number } {
  if (shape === "circle") {
    const r = hw + pad;
    return { x: cx + ux * r, y: cy + uy * r };
  }
  const tx = (hw + pad) / Math.max(1e-6, Math.abs(ux));
  const ty = (hh + pad) / Math.max(1e-6, Math.abs(uy));
  const t = Math.min(tx, ty);
  return { x: cx + ux * t, y: cy + uy * t };
}

export function evalQuadBezier(
  p0: { x: number; y: number },
  ctrl: { x: number; y: number },
  p1: { x: number; y: number },
  u: number,
): { x: number; y: number } {
  const mu = 1 - u;
  return {
    x: mu * mu * p0.x + 2 * mu * u * ctrl.x + u * u * p1.x,
    y: mu * mu * p0.y + 2 * mu * u * ctrl.y + u * u * p1.y,
  };
}

export interface EdgeCurveGeometry {
  p0: { x: number; y: number };
  ctrl: { x: number; y: number };
  p1: { x: number; y: number };
  d0: { x: number; y: number };
  d1: { x: number; y: number };
}

export function computeEdgeCurveGeometry(
  n0: PlacedGraphNode,
  n1: PlacedGraphNode,
  curvature: number,
  padStart: number,
  padEnd: number,
): EdgeCurveGeometry {
  const dx = n1.sx - n0.sx;
  const dy = n1.sy - n0.sy;
  const dist = Math.max(1e-3, Math.hypot(dx, dy));
  const ux = dx / dist;
  const uy = dy / dist;
  const nxP = -uy;
  const nyP = ux;

  const ctrl = {
    x: (n0.sx + n1.sx) * 0.5 + nxP * dist * curvature,
    y: (n0.sy + n1.sy) * 0.5 + nyP * dist * curvature,
  };

  const d0x = ctrl.x - n0.sx;
  const d0y = ctrl.y - n0.sy;
  const l0 = Math.max(1e-4, Math.hypot(d0x, d0y));
  const d0 = { x: d0x / l0, y: d0y / l0 };
  const p0 = clipRayFromNode(
    n0.sx,
    n0.sy,
    d0.x,
    d0.y,
    n0.spec.shape,
    n0.hw,
    n0.hh,
    padStart,
  );

  const d1x = n1.sx - ctrl.x;
  const d1y = n1.sy - ctrl.y;
  const l1 = Math.max(1e-4, Math.hypot(d1x, d1y));
  const d1 = { x: d1x / l1, y: d1y / l1 };
  const p1 = clipRayFromNode(
    n1.sx,
    n1.sy,
    -d1.x,
    -d1.y,
    n1.spec.shape,
    n1.hw,
    n1.hh,
    padEnd,
  );

  return { p0, ctrl, p1, d0, d1 };
}

function drawArrowHead(
  ctx: CanvasRenderingContext2D,
  tip: { x: number; y: number },
  dir: { x: number; y: number },
  size: number,
  color: string,
  alpha: number,
): void {
  const px = -dir.y;
  const py = dir.x;
  const bx = tip.x - dir.x * size;
  const by = tip.y - dir.y * size;
  const wing = size * 0.52;

  ctx.save();
  ctx.beginPath();
  ctx.moveTo(tip.x, tip.y);
  ctx.lineTo(bx + px * wing, by + py * wing);
  ctx.lineTo(bx - px * wing, by - py * wing);
  ctx.closePath();
  ctx.fillStyle = rgbaString(color, alpha);
  ctx.fill();
  ctx.restore();
}

type GraphHoverTarget =
  | {
      kind: "node";
      node: PlacedGraphNode;
    }
  | {
      kind: "edge";
      edge: NodeGraphEdgeSpec;
      midX: number;
      midY: number;
    };

export function renderNodeGraphChart(
  ctx: CanvasRenderingContext2D,
  cell: NodeGraphCellSpec,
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
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  const inkBase = isRev ? cs.reverse_ink : cs.muted;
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

  const hasAnimatedEdge = cell.edges.some((e) => e.animate);
  const walkSpec =
    cell.walk && cell.walk.steps.length > 0 ? cell.walk : null;
  if ((hasAnimatedEdge || walkSpec !== null) && playing) {
    animatingGraphIds.add(cell.id);
  } else {
    animatingGraphIds.delete(cell.id);
  }

  if (cell.nodes.length === 0) {
    graphLayoutMap.delete(cell.id);
    clearStickyHoverTarget(cell.id);
    return;
  }

  const nodeFontPx = Math.max(9.5, Math.round(10.8 * s));
  const subFontPx = Math.max(8, Math.round(8.8 * s));
  const edgeFontPx = Math.max(8, Math.round(8.8 * s));
  const zoneFontPx = Math.max(8.5, Math.round(9.5 * s));

  // Measure node boxes `(hw, hh)`
  const placed = new Map<string, PlacedGraphNode>();
  let maxHw = 24 * s;
  let maxHh = 22 * s;
  let anyCircle = false;

  ctx.save();
  for (const nd of cell.nodes) {
    let hw: number;
    let hh: number;
    if (nd.shape === "circle") {
      anyCircle = true;
      hw = 20 * s;
      hh = 20 * s;
    } else {
      ctx.font = `700 ${nodeFontPx}px ${font}`;
      const twLbl = ctx.measureText(nd.label).width;
      ctx.font = `500 ${subFontPx}px ${MONOSPACE_STACK}`;
      const twSub = nd.subtitle ? ctx.measureText(nd.subtitle).width : 0;
      const icW = nd.icon_id && iconsMap[nd.icon_id] ? 22 * s : 0;
      const stW = nd.status_color ? 12 * s : 0;
      const wCard = Math.max(
        86 * s,
        Math.min(172 * s, Math.max(twLbl, twSub) + icW + stW + 22 * s),
      );
      const hCard = (nd.subtitle ? 38 : 28) * s;
      hw = wCard * 0.5;
      hh = hCard * 0.5;
    }
    maxHw = Math.max(maxHw, hw);
    maxHh = Math.max(maxHh, hh);
    placed.set(nd.id, { spec: nd, sx: 0, sy: 0, hw, hh });
  }
  ctx.restore();

  const zonePad = cell.zones.length > 0 ? 14 * s : 0;
  const xMinPx = rect.x + padX + maxHw + zonePad;
  const xMaxPx = Math.max(xMinPx + 20 * s, rect.x + rect.width - padX - maxHw - zonePad);
  const yMinPx =
    rect.y +
    (cell.label.trim() || cell.dynamic ? 38 : 16) * s +
    maxHh +
    (cell.zones.length > 0 ? zonePad * 1.35 : 0);
  const yMaxPx = Math.max(
    yMinPx + 20 * s,
    rect.y +
      rect.height -
      18 * s -
      maxHh -
      zonePad -
      (anyCircle ? 14 * s : 0) -
      (walkSpec ? 24 * s : 0),
  );

  clearCellDataLinkHitBoxes(cell.id);
  for (const p of placed.values()) {
    p.sx = xMinPx + p.spec.x * (xMaxPx - xMinPx);
    p.sy = yMinPx + p.spec.y * (yMaxPx - yMinPx);
    if (p.spec.link) {
      registerDataLinkHitBox(
        cell.id,
        `node:${p.spec.id}`,
        p.spec.link,
        p.sx - p.hw,
        p.sy - p.hh,
        p.hw * 2,
        p.hh * 2,
      );
    }
  }

  graphLayoutMap.set(cell.id, {
    draggable: cell.draggable,
    xMinPx,
    xMaxPx,
    yMinPx,
    yMaxPx,
    placed,
  });

  // Precompute edge curves for both rendering & hover hit-testing
  const edgeGeoms = new Map<string, EdgeCurveGeometry>();
  const arrowSz = 7.5 * s;
  for (const ed of cell.edges) {
    const n0 = placed.get(ed.source);
    const n1 = placed.get(ed.target);
    if (!n0 || !n1 || n0.spec.id === n1.spec.id) continue;
    edgeGeoms.set(
      ed.uid,
      computeEdgeCurveGeometry(
        n0,
        n1,
        ed.curvature,
        ed.bidirectional ? arrowSz * 0.65 : 2 * s,
        ed.directed || ed.bidirectional ? arrowSz * 0.65 : 2 * s,
      ),
    );
  }

  // Sticky hover hit-testing (nodes take priority, then edge curves)
  let hoverTarget: GraphHoverTarget | null = null;
  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
  } else {
    const byId = new Map<string, GraphHoverTarget>();
    for (const p of placed.values()) {
      byId.set(`node:${p.spec.id}`, { kind: "node", node: p });
    }
    for (const ed of cell.edges) {
      const gm = edgeGeoms.get(ed.uid);
      if (gm) {
        const mid = evalQuadBezier(gm.p0, gm.ctrl, gm.p1, 0.5);
        byId.set(`edge:${ed.uid}`, {
          kind: "edge",
          edge: ed,
          midX: mid.x,
          midY: mid.y,
        });
      }
    }

    const hitAt = (
      wx: number,
      wy: number,
    ): { id: string; target: GraphHoverTarget } | null => {
      for (const p of placed.values()) {
        if (p.spec.shape === "circle") {
          if (Math.hypot(wx - p.sx, wy - p.sy) <= p.hw + 4 * s) {
            const id = `node:${p.spec.id}`;
            return { id, target: byId.get(id)! };
          }
        } else if (
          wx >= p.sx - p.hw - 3 * s &&
          wx <= p.sx + p.hw + 3 * s &&
          wy >= p.sy - p.hh - 3 * s &&
          wy <= p.sy + p.hh + 3 * s
        ) {
          const id = `node:${p.spec.id}`;
          return { id, target: byId.get(id)! };
        }
      }

      let bestEd: { id: string; target: GraphHoverTarget; dist: number } | null = null;
      for (const ed of cell.edges) {
        const gm = edgeGeoms.get(ed.uid);
        if (!gm) continue;
        for (let k = 0; k <= 12; k++) {
          const pt = evalQuadBezier(gm.p0, gm.ctrl, gm.p1, k / 12);
          const d = Math.hypot(wx - pt.x, wy - pt.y);
          if (d <= 8 * s && (!bestEd || d < bestEd.dist)) {
            const id = `edge:${ed.uid}`;
            bestEd = { id, target: byId.get(id)!, dist: d };
          }
        }
      }
      return bestEd ? { id: bestEd.id, target: bestEd.target } : null;
    };

    hoverTarget = resolveStickyHoverTarget<string, GraphHoverTarget>(
      cell.id,
      pointerWorld,
      hitAt,
      (id) => byId.get(id) ?? null,
    );
  }

  // Compute active spotlight sets when hovering a node or edge
  const activeNodeIds = new Set<string>();
  const activeEdgeUids = new Set<string>();
  const hasSpotlight = hoverTarget !== null;
  if (hoverTarget?.kind === "node") {
    const hid = hoverTarget.node.spec.id;
    activeNodeIds.add(hid);
    for (const ed of cell.edges) {
      if (ed.source === hid || ed.target === hid) {
        activeEdgeUids.add(ed.uid);
        activeNodeIds.add(ed.source);
        activeNodeIds.add(ed.target);
      }
    }
  } else if (hoverTarget?.kind === "edge") {
    activeEdgeUids.add(hoverTarget.edge.uid);
    activeNodeIds.add(hoverTarget.edge.source);
    activeNodeIds.add(hoverTarget.edge.target);
  }

  const nowPhase =
    playing && typeof performance !== "undefined"
      ? ((performance.now() / 1000) * 0.55) % 1
      : cell.packet_phase;

  // Compute current algorithm walk state if `cell.walk` is attached
  let walkStepIdx = 0;
  let walkSubT = 0;
  let walkStep: NonNullable<NodeGraphCellSpec["walk"]>["steps"][number] | null = null;
  const walkVisited = new Set<string>();
  const walkFrontier = new Set<string>();
  const walkPathNodes = new Set<string>();
  const walkPathEdgeKeys = new Set<string>();
  const edgePairKey = (a: string, b: string) => `${a}\u0000${b}`;

  if (walkSpec) {
    const nSteps = walkSpec.steps.length;
    const totalUnits = nSteps + 1.5;
    const rawPos = ((cell.walk_time ?? 0) * Math.max(0.15, walkSpec.speed)) % totalUnits;
    walkStepIdx = Math.min(nSteps - 1, Math.floor(Math.max(0, rawPos)));
    walkSubT = Math.max(0, Math.min(1, rawPos - walkStepIdx));
    walkStep = walkSpec.steps[walkStepIdx] ?? null;
    if (walkStep) {
      for (const nid of walkStep.visited) walkVisited.add(nid);
      for (const nid of walkStep.frontier) walkFrontier.add(nid);
      for (const nid of walkStep.path) walkPathNodes.add(nid);
      for (let pi = 0; pi + 1 < walkStep.path.length; pi++) {
        const a = walkStep.path[pi]!;
        const b = walkStep.path[pi + 1]!;
        walkPathEdgeKeys.add(edgePairKey(a, b));
        walkPathEdgeKeys.add(edgePairKey(b, a));
      }
    }
  }

  ctx.save();

  // 1. Subnet / VLAN Zone Enclosures
  for (const zn of cell.zones) {
    const mNodes = zn.node_ids
      .map((id) => placed.get(id))
      .filter((p): p is PlacedGraphNode => Boolean(p));
    if (mNodes.length === 0) continue;

    let zx0 = Infinity;
    let zy0 = Infinity;
    let zx1 = -Infinity;
    let zy1 = -Infinity;
    let zoneHasCircle = false;
    for (const m of mNodes) {
      zx0 = Math.min(zx0, m.sx - m.hw);
      zy0 = Math.min(zy0, m.sy - m.hh);
      zx1 = Math.max(zx1, m.sx + m.hw);
      zy1 = Math.max(zy1, m.sy + m.hh);
      if (m.spec.shape === "circle") zoneHasCircle = true;
    }
    zx0 -= 11 * s;
    zy0 -= 19 * s;
    zx1 += 11 * s;
    zy1 += (zoneHasCircle ? 18 : 10) * s;

    ctx.beginPath();
    addRoundedRectSubpath(ctx, zx0, zy0, zx1 - zx0, zy1 - zy0, 10 * s);
    ctx.fillStyle = rgbaString(zn.color, isRev ? 0.14 : 0.07);
    ctx.fill();
    ctx.setLineDash([6 * s, 4 * s]);
    ctx.strokeStyle = rgbaString(zn.color, 0.56);
    ctx.lineWidth = 1.3 * s;
    ctx.stroke();
    ctx.setLineDash([]);

    ctx.font = `700 ${zoneFontPx}px ${font}`;
    const zw = ctx.measureText(zn.label).width + 10 * s;
    const zh = 15 * s;
    ctx.beginPath();
    addRoundedRectSubpath(ctx, zx0 + 8 * s, zy0 - zh * 0.5, zw, zh, 4.5 * s);
    ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
    ctx.fill();
    ctx.strokeStyle = rgbaString(zn.color, 0.75);
    ctx.lineWidth = 1;
    ctx.stroke();

    ctx.fillStyle = zn.color;
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText(zn.label, zx0 + 8 * s + zw * 0.5, zy0 + 0.5);
  }

  // 2. Edges, Arrowheads, Animated Packets & Protocol Pills
  for (const ed of cell.edges) {
    const gm = edgeGeoms.get(ed.uid);
    const srcN = placed.get(ed.source);
    const dstN = placed.get(ed.target);
    if (!gm || !srcN || !dstN) continue;

    const isPathEdge =
      walkStep !== null &&
      walkPathEdgeKeys.has(edgePairKey(ed.source, ed.target));
    const isActiveWalkEdge =
      walkStep !== null &&
      walkStep.from_node !== null &&
      walkStep.to_node !== null &&
      ((ed.source === walkStep.from_node && ed.target === walkStep.to_node) ||
        (!ed.directed &&
          ed.source === walkStep.to_node &&
          ed.target === walkStep.from_node));

    const isFocused = !hasSpotlight || activeEdgeUids.has(ed.uid);
    const alphaMul = isFocused ? 1 : 0.24;
    const strokeCol = isPathEdge
      ? "#facc15"
      : isActiveWalkEdge
        ? "#38bdf8"
        : hasSpotlight && activeEdgeUids.has(ed.uid)
          ? lightenHex(ed.color, 0.22)
          : ed.color;

    ctx.beginPath();
    ctx.moveTo(gm.p0.x, gm.p0.y);
    ctx.quadraticCurveTo(gm.ctrl.x, gm.ctrl.y, gm.p1.x, gm.p1.y);
    if (ed.linestyle === "dashed") ctx.setLineDash([6.5 * s, 4.5 * s]);
    else if (ed.linestyle === "dotted") ctx.setLineDash([2.2 * s, 3.8 * s]);
    else ctx.setLineDash([]);
    ctx.strokeStyle = rgbaString(strokeCol, (isPathEdge || isActiveWalkEdge ? 0.98 : 0.88) * alphaMul);
    ctx.lineWidth =
      (isPathEdge
        ? Math.max(ed.linewidth * 1.55, 3.2)
        : isActiveWalkEdge
          ? Math.max(ed.linewidth * 1.35, 2.8)
          : hasSpotlight && activeEdgeUids.has(ed.uid)
            ? ed.linewidth * 1.3
            : ed.linewidth) * s;
    ctx.stroke();
    ctx.setLineDash([]);

    if (ed.directed || ed.bidirectional) {
      const tipEnd = clipRayFromNode(
        dstN.sx,
        dstN.sy,
        -gm.d1.x,
        -gm.d1.y,
        dstN.spec.shape,
        dstN.hw,
        dstN.hh,
        1.5 * s,
      );
      drawArrowHead(ctx, tipEnd, gm.d1, arrowSz, strokeCol, 0.96 * alphaMul);
    }
    if (ed.bidirectional) {
      const tipStart = clipRayFromNode(
        srcN.sx,
        srcN.sy,
        gm.d0.x,
        gm.d0.y,
        srcN.spec.shape,
        srcN.hw,
        srcN.hh,
        1.5 * s,
      );
      drawArrowHead(
        ctx,
        tipStart,
        { x: -gm.d0.x, y: -gm.d0.y },
        arrowSz,
        strokeCol,
        0.96 * alphaMul,
      );
    }

    if (ed.animate && isFocused) {
      for (const offset of [0, 0.5]) {
        const u = (nowPhase + offset) % 1;
        const pt = evalQuadBezier(gm.p0, gm.ctrl, gm.p1, u);
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 5.4 * s, 0, Math.PI * 2);
        ctx.fillStyle = rgbaString(ed.color, 0.36);
        ctx.fill();
        ctx.beginPath();
        ctx.arc(pt.x, pt.y, 2.5 * s, 0, Math.PI * 2);
        ctx.fillStyle = "#ffffff";
        ctx.fill();
      }
    }

    if (ed.label.trim()) {
      const mid = evalQuadBezier(gm.p0, gm.ctrl, gm.p1, 0.5);
      ctx.font = `700 ${edgeFontPx}px ${MONOSPACE_STACK}`;
      const ew = ctx.measureText(ed.label).width + 9 * s;
      const eh = 14.5 * s;
      ctx.save();
      ctx.globalAlpha = alphaMul;
      ctx.beginPath();
      addRoundedRectSubpath(ctx, mid.x - ew * 0.5, mid.y - eh * 0.5, ew, eh, 4.5 * s);
      ctx.fillStyle = "rgba(9, 13, 22, 0.92)";
      ctx.fill();
      ctx.strokeStyle = rgbaString(strokeCol, 0.68);
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.fillStyle = "#f8fafc";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(ed.label, mid.x, mid.y + 0.5);
      ctx.restore();
    }
  }

  // 3. Network Nodes (`card` & `circle`)
  for (const p of placed.values()) {
    const nd = p.spec;
    const isFocused = !hasSpotlight || activeNodeIds.has(nd.id);
    const isDirectlyHovered =
      hoverTarget?.kind === "node" && hoverTarget.node.spec.id === nd.id;
    const isWalkPath = walkPathNodes.has(nd.id);
    const isWalkActive = walkStep !== null && walkStep.active_node === nd.id;
    const isWalkFrontier = walkFrontier.has(nd.id);
    const isWalkVisited = walkVisited.has(nd.id);
    const alphaMul = isFocused ? 1 : 0.28;
    const walkAccent = isWalkPath
      ? "#facc15"
      : isWalkActive
        ? "#38bdf8"
        : isWalkFrontier
          ? "#f59e0b"
          : isWalkVisited
            ? "#22c55e"
            : null;
    const borderCol = isDirectlyHovered
      ? lightenHex(walkAccent ?? nd.color, 0.25)
      : (walkAccent ?? nd.color);
    const icSpec = nd.icon_id ? iconsMap[nd.icon_id] : undefined;

    ctx.save();
    ctx.globalAlpha = alphaMul;

    if (nd.shape === "circle") {
      if (isDirectlyHovered || isWalkActive || isWalkPath) {
        const pulse = isWalkActive ? (1 + 0.25 * Math.sin(walkSubT * Math.PI)) : 1;
        ctx.beginPath();
        ctx.arc(p.sx, p.sy, p.hw + 5.2 * s * pulse, 0, Math.PI * 2);
        ctx.fillStyle = rgbaString(walkAccent ?? nd.color, isWalkActive ? 0.3 : 0.22);
        ctx.fill();
      } else if (isWalkFrontier) {
        ctx.beginPath();
        ctx.setLineDash([3.5 * s, 3 * s]);
        ctx.arc(p.sx, p.sy, p.hw + 4 * s, 0, Math.PI * 2);
        ctx.strokeStyle = rgbaString("#f59e0b", 0.85);
        ctx.lineWidth = 1.6 * s;
        ctx.stroke();
        ctx.setLineDash([]);
      }
      ctx.beginPath();
      ctx.arc(p.sx, p.sy, p.hw, 0, Math.PI * 2);
      ctx.fillStyle = "rgba(15, 23, 42, 0.95)";
      ctx.fill();
      ctx.lineWidth = (isDirectlyHovered || isWalkActive || isWalkPath ? 2.6 : 1.8) * s;
      ctx.strokeStyle = borderCol;
      ctx.stroke();

      if (icSpec) {
        drawIconCanvas(ctx, icSpec, p.sx, p.sy, 8.2 * s, nd.color, 1, true, dpr);
      }
      if (nd.status_color) {
        const lx = p.sx + p.hw * 0.72;
        const ly = p.sy - p.hw * 0.72;
        ctx.beginPath();
        ctx.arc(lx, ly, 4.2 * s, 0, Math.PI * 2);
        ctx.fillStyle = nd.status_color;
        ctx.fill();
        ctx.lineWidth = 1.2;
        ctx.strokeStyle = "#0f172a";
        ctx.stroke();
      }
      ctx.font = `700 ${nodeFontPx}px ${font}`;
      ctx.fillStyle = rgbaString(txtBase, 0.96);
      ctx.textAlign = "center";
      ctx.textBaseline = "top";
      ctx.fillText(nd.label, p.sx, p.sy + p.hw + 5 * s);
    } else {
      const x0 = p.sx - p.hw;
      const y0 = p.sy - p.hh;
      const w = p.hw * 2;
      const h = p.hh * 2;

      ctx.save();
      ctx.shadowColor = isWalkActive || isWalkPath
        ? rgbaString(walkAccent ?? nd.color, 0.55)
        : isDirectlyHovered
          ? rgbaString(nd.color, 0.38)
          : "rgba(2, 6, 23, 0.48)";
      ctx.shadowBlur = (isWalkActive || isWalkPath ? 16 : isDirectlyHovered ? 14 : 8) * s;
      ctx.shadowOffsetY = 2.5 * s;
      ctx.beginPath();
      addRoundedRectSubpath(ctx, x0, y0, w, h, 8.5 * s);
      ctx.fillStyle = "rgba(15, 23, 42, 0.95)";
      ctx.fill();
      ctx.restore();

      if (isWalkFrontier && !isWalkActive && !isWalkPath) {
        ctx.beginPath();
        ctx.setLineDash([4 * s, 3 * s]);
        addRoundedRectSubpath(ctx, x0 - 3 * s, y0 - 3 * s, w + 6 * s, h + 6 * s, 10 * s);
        ctx.strokeStyle = rgbaString("#f59e0b", 0.85);
        ctx.lineWidth = 1.5 * s;
        ctx.stroke();
        ctx.setLineDash([]);
      }

      ctx.beginPath();
      addRoundedRectSubpath(ctx, x0, y0, w, h, 8.5 * s);
      ctx.lineWidth = (isDirectlyHovered || isWalkActive || isWalkPath ? 2.4 : 1.5) * s;
      ctx.strokeStyle = borderCol;
      ctx.stroke();

      // Left vertical status/accent bar inside card
      ctx.beginPath();
      ctx.moveTo(x0 + 3.2 * s, y0 + 6 * s);
      ctx.lineTo(x0 + 3.2 * s, y0 + h - 6 * s);
      ctx.strokeStyle = walkAccent ?? nd.color;
      ctx.lineWidth = 2.4 * s;
      ctx.lineCap = "round";
      ctx.stroke();

      let txCur = x0 + 10 * s;
      if (icSpec) {
        drawIconCanvas(ctx, icSpec, txCur + 8 * s, p.sy, 7.2 * s, nd.color, 1, true, dpr);
        txCur += 19.5 * s;
      }

      const maxTxtW = Math.max(
        24 * s,
        x0 + w - txCur - (nd.status_color ? 15 * s : 7 * s),
      );
      if (nd.subtitle.trim()) {
        ctx.font = `700 ${nodeFontPx}px ${font}`;
        ctx.fillStyle = "#f8fafc";
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillText(truncateCanvasText(ctx, nd.label, maxTxtW), txCur, p.sy - 6.2 * s);

        ctx.font = `500 ${subFontPx}px ${MONOSPACE_STACK}`;
        ctx.fillStyle = "#94a3b8";
        ctx.fillText(truncateCanvasText(ctx, nd.subtitle, maxTxtW), txCur, p.sy + 7.2 * s);
      } else {
        ctx.font = `700 ${nodeFontPx}px ${font}`;
        ctx.fillStyle = "#f8fafc";
        ctx.textAlign = "left";
        ctx.textBaseline = "middle";
        ctx.fillText(truncateCanvasText(ctx, nd.label, maxTxtW), txCur, p.sy + 0.5);
      }

      if (nd.status_color) {
        const lx = x0 + w - 8.5 * s;
        const ly = y0 + 8.5 * s;
        ctx.beginPath();
        ctx.arc(lx, ly, 6.4 * s, 0, Math.PI * 2);
        ctx.fillStyle = rgbaString(nd.status_color, 0.25);
        ctx.fill();
        ctx.beginPath();
        ctx.arc(lx, ly, 3.6 * s, 0, Math.PI * 2);
        ctx.fillStyle = nd.status_color;
        ctx.fill();
      }
    }

    // Optional Dijkstra / weighted distance badge
    if (walkStep && walkStep.distances[nd.id] !== undefined) {
      const dv = walkStep.distances[nd.id]!;
      const dStr = `d=${Number.isInteger(dv) ? dv : dv.toFixed(1)}`;
      ctx.font = `700 ${Math.max(8, Math.round(8.6 * s))}px ${MONOSPACE_STACK}`;
      const dw = ctx.measureText(dStr).width + 8 * s;
      const dh = 13.5 * s;
      const dx = p.sx + p.hw - dw * 0.5;
      const dy = p.sy - p.hh - dh * 0.6;
      ctx.beginPath();
      addRoundedRectSubpath(ctx, dx, dy, dw, dh, 4 * s);
      ctx.fillStyle = isWalkPath
        ? "#facc15"
        : isWalkActive
          ? "#38bdf8"
          : "rgba(15, 23, 42, 0.94)";
      ctx.fill();
      ctx.strokeStyle = isWalkPath || isWalkActive ? "#0f172a" : rgbaString(borderCol, 0.85);
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.fillStyle = isWalkPath || isWalkActive ? "#0f172a" : "#e2e8f0";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(dStr, dx + dw * 0.5, dy + dh * 0.5 + 0.5);
    }

    ctx.restore();
  }

  // 3b. Animated Algorithm Walker Orb & Step Caption Pill
  if (walkSpec && walkStep) {
    const smoothT = walkSubT * walkSubT * (3 - 2 * walkSubT);
    let orbPt: { x: number; y: number } | null = null;
    if (walkStep.from_node && walkStep.to_node) {
      const fromP = placed.get(walkStep.from_node);
      const toP = placed.get(walkStep.to_node);
      if (fromP && toP) {
        const fwdEdge = cell.edges.find(
          (e) => e.source === walkStep!.from_node && e.target === walkStep!.to_node,
        );
        const revEdge = !fwdEdge
          ? cell.edges.find(
              (e) => e.source === walkStep!.to_node && e.target === walkStep!.from_node,
            )
          : undefined;
        const gm = fwdEdge
          ? edgeGeoms.get(fwdEdge.uid)
          : revEdge
            ? edgeGeoms.get(revEdge.uid)
            : undefined;
        if (gm) {
          const u = fwdEdge ? smoothT : 1 - smoothT;
          orbPt = evalQuadBezier(gm.p0, gm.ctrl, gm.p1, u);
        } else {
          orbPt = {
            x: fromP.sx + (toP.sx - fromP.sx) * smoothT,
            y: fromP.sy + (toP.sy - fromP.sy) * smoothT,
          };
        }
      }
    }

    if (orbPt) {
      const orbColor = walkStep.path.length > 0 ? "#facc15" : "#38bdf8";
      ctx.beginPath();
      ctx.arc(orbPt.x, orbPt.y, 10.5 * s, 0, Math.PI * 2);
      ctx.fillStyle = rgbaString(orbColor, 0.28);
      ctx.fill();
      ctx.beginPath();
      ctx.arc(orbPt.x, orbPt.y, 6.2 * s, 0, Math.PI * 2);
      ctx.fillStyle = rgbaString(orbColor, 0.85);
      ctx.fill();
      ctx.beginPath();
      ctx.arc(orbPt.x, orbPt.y, 3.0 * s, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();
    }

    // Bottom-left step caption pill with progress bar
    const stepText = `Step ${walkStepIdx + 1}/${walkSpec.steps.length} · ${
      walkStep.caption || walkSpec.algorithm.toUpperCase()
    }`;
    const pillFontPx = Math.max(8.5, Math.round(9.5 * s));
    ctx.font = `600 ${pillFontPx}px ${MONOSPACE_STACK}`;
    const maxPillW = Math.max(80 * s, rect.width - padX * 2);
    const fitCaption = truncateCanvasText(ctx, stepText, maxPillW - 18 * s);
    const pw = Math.min(maxPillW, ctx.measureText(fitCaption).width + 18 * s);
    const ph = 19 * s;
    const px = rect.x + padX;
    const py = rect.y + rect.height - ph - 8 * s;

    ctx.beginPath();
    addRoundedRectSubpath(ctx, px, py, pw, ph, 6 * s);
    ctx.fillStyle = "rgba(9, 13, 22, 0.9)";
    ctx.fill();
    ctx.strokeStyle = rgbaString(
      walkStep.path.length > 0 ? "#facc15" : "#38bdf8",
      0.65,
    );
    ctx.lineWidth = 1;
    ctx.stroke();

    // Progress bar at bottom of pill
    const prog = (walkStepIdx + walkSubT) / Math.max(1, walkSpec.steps.length);
    ctx.beginPath();
    ctx.moveTo(px + 5 * s, py + ph - 1.5 * s);
    ctx.lineTo(px + 5 * s + (pw - 10 * s) * Math.min(1, prog), py + ph - 1.5 * s);
    ctx.strokeStyle = walkStep.path.length > 0 ? "#facc15" : "#38bdf8";
    ctx.lineWidth = 2 * s;
    ctx.lineCap = "round";
    ctx.stroke();

    ctx.fillStyle = "#f8fafc";
    ctx.textAlign = "left";
    ctx.textBaseline = "middle";
    ctx.fillText(fitCaption, px + 9 * s, py + ph * 0.46);
  }

  ctx.restore();

  // 4. Rich Hover Tooltip
  if (hoverTarget?.kind === "node") {
    const nd = hoverTarget.node.spec;
    const inCnt = cell.edges.filter((e) => e.target === nd.id || (e.bidirectional && e.source === nd.id)).length;
    const outCnt = cell.edges.filter((e) => e.source === nd.id || (e.bidirectional && e.target === nd.id)).length;
    const rows: Array<[string, string]> = [];
    if (nd.subtitle) rows.push(["Role / Addr", nd.subtitle]);
    if (nd.zone) rows.push(["Zone", nd.zone]);
    if (nd.status) rows.push(["Status", nd.status.toUpperCase()]);
    rows.push(["Links", `${inCnt} in · ${outCnt} out`]);
    if (nd.link) {
      const shortUrl = nd.link.length > 34 ? nd.link.slice(0, 31) + "..." : nd.link;
      rows.push(["Click →", shortUrl]);
    }
    for (const [dk, dv] of Object.entries(nd.details)) {
      rows.push([dk, dv]);
    }
    renderKeyValueTooltip(ctx, rect, {
      anchorX: hoverTarget.node.sx,
      anchorY: hoverTarget.node.sy,
      offsetX: hoverTarget.node.hw + 10 * s,
      accentColor: nd.color,
      title: nd.label,
      rows,
      highlightRowIndex: 0,
      font,
      alpha: 0.96,
    });
  } else if (hoverTarget?.kind === "edge") {
    const ed = hoverTarget.edge;
    const sLbl = placed.get(ed.source)?.spec.label ?? ed.source;
    const tLbl = placed.get(ed.target)?.spec.label ?? ed.target;
    const arrow = ed.bidirectional ? "↔" : ed.directed ? "→" : "─";
    const rows: Array<[string, string]> = [["Flow", `${sLbl} ${arrow} ${tLbl}`]];
    if (ed.label) rows.push(["Protocol", ed.label]);
    if (ed.animate) rows.push(["Stream", "Active"]);
    renderKeyValueTooltip(ctx, rect, {
      anchorX: hoverTarget.midX,
      anchorY: hoverTarget.midY,
      accentColor: ed.color,
      title: ed.label || "Network Link",
      rows,
      highlightRowIndex: 0,
      font,
      alpha: 0.96,
    });
  }
}

// --- Interactive Node Drag & Drop ---

export function hitTestDraggableGraphNode(
  worldX: number,
  worldY: number,
): { cellId: string; nodeId: string } | null {
  for (const [cellId, lay] of graphLayoutMap.entries()) {
    if (!lay.draggable) continue;
    for (const p of lay.placed.values()) {
      if (p.spec.shape === "circle") {
        if (Math.hypot(worldX - p.sx, worldY - p.sy) <= p.hw + 3) {
          return { cellId, nodeId: p.spec.id };
        }
      } else if (
        worldX >= p.sx - p.hw &&
        worldX <= p.sx + p.hw &&
        worldY >= p.sy - p.hh &&
        worldY <= p.sy + p.hh
      ) {
        return { cellId, nodeId: p.spec.id };
      }
    }
  }
  return null;
}

export function dragGraphNodeToWorld(
  cell: NodeGraphCellSpec,
  nodeId: string,
  worldX: number,
  worldY: number,
): boolean {
  const lay = graphLayoutMap.get(cell.id);
  if (!lay || !lay.draggable) return false;
  const target = cell.nodes.find((n) => n.id === nodeId);
  if (!target) return false;

  const spanX = Math.max(1, lay.xMaxPx - lay.xMinPx);
  const spanY = Math.max(1, lay.yMaxPx - lay.yMinPx);
  target.x = Math.max(0, Math.min(1, (worldX - lay.xMinPx) / spanX));
  target.y = Math.max(0, Math.min(1, (worldY - lay.yMinPx) / spanY));
  return true;
}
