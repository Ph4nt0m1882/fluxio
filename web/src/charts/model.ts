import type { GridRect } from "../layout";
import type { Model3DCellSpec } from "../protocol";
import { MONOSPACE_STACK, rgbaString, type ResolvedCellStyle } from "../themes";
import { truncateCanvasText } from "./axis2d";
import {
  computeCardUiScale,
  renderCardSurfaceAndFrame,
  renderTuiHeaderAndBadge,
} from "./base";
import { getField2DCameraState, isAnyField2DCameraAnimating } from "./field2d";
import {
  lambertShadeFactor,
  projectSpace3DPoint,
  shadeHexColor,
} from "./space3d";

const animatingModelIds = new Set<string>();

export function isAnyModel3DAnimating(): boolean {
  return animatingModelIds.size > 0 || isAnyField2DCameraAnimating();
}

export function renderModel3DChart(
  ctx: CanvasRenderingContext2D,
  cell: Model3DCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  playing: boolean,
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const isRev = cs.variant === "reverse";
  const isMono = cs.variant === "text";
  const s = cs.font_scale * computeCardUiScale(rect.width, rect.height);
  const font = isMono ? MONOSPACE_STACK : cs.font;
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  const mutedBase = isRev ? cs.reverse_ink : cs.muted;
  const accentBase = isRev ? cs.reverse_ink : cs.accent;
  const padX = 16 * s;

  let topY = rect.y + 13 * s;
  if (isMono) {
    renderTuiHeaderAndBadge(ctx, rect, cs, cell.label, cell.exposition === "rotate", playing, padX, 13 * s);
    if (cell.label.trim()) topY += 22 * s;
  } else if (cell.label.trim().length > 0) {
    ctx.save();
    ctx.font = `700 ${Math.round(13.5 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, cs.text_opacity);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(truncateCanvasText(ctx, cell.label, rect.width - padX * 2), rect.x + padX, topY);
    ctx.restore();
    topY += 22 * s;
  }

  if (cell.exposition === "rotate" && playing) {
    animatingModelIds.add(cell.id);
  } else {
    animatingModelIds.delete(cell.id);
  }

  if (cell.vertices.length === 0 || cell.faces.length === 0) return;

  // Resolve camera angles based on exposition mode
  let elev = cell.elev;
  let azim = cell.azim;
  if (cell.exposition !== "static") {
    const cam = getField2DCameraState(cell.id, "3d", cell.elev, cell.azim);
    elev = cam.elev;
    azim = cam.azim + (cell.exposition === "rotate" ? (cell.rotate_angle ?? 0) : 0);
  }

  const areaW = Math.max(40 * s, rect.width - padX * 2);
  const areaH = Math.max(40 * s, rect.y + rect.height - topY - 22 * s);
  const cx = rect.x + padX + areaW * 0.5;
  const cy = topY + areaH * 0.52;
  const scale = Math.max(24, 0.66 * Math.min(areaW, areaH));
  const persp = cell.projection === "ortho" ? 0 : 0.34;

  // Project all vertices once
  const proj: Array<{ x: number; y: number; z: number }> = new Array(cell.vertices.length);
  for (let i = 0; i < cell.vertices.length; i++) {
    const v = cell.vertices[i]!;
    proj[i] = projectSpace3DPoint(v[0], v[1], v[2], cx, cy, scale, elev, azim, persp);
  }

  // Painter's sort faces back-to-front
  const order = cell.faces.map((f, idx) => {
    const p0 = proj[f[0]]!;
    const p1 = proj[f[1]]!;
    const p2 = proj[f[2]]!;
    return { idx, f, zAvg: (p0.z + p1.z + p2.z) / 3 };
  });
  order.sort((a, b) => b.zAvg - a.zAvg);

  const edgeCol = cell.edge_color || accentBase;
  const lw = cell.linewidth * s;

  ctx.save();
  ctx.lineJoin = "round";
  ctx.lineCap = "round";

  for (const item of order) {
    const [i0, i1, i2] = item.f;
    const p0 = proj[i0]!;
    const p1 = proj[i1]!;
    const p2 = proj[i2]!;
    const baseC = cell.face_colors[item.idx] || accentBase;

    ctx.beginPath();
    ctx.moveTo(p0.x, p0.y);
    ctx.lineTo(p1.x, p1.y);
    ctx.lineTo(p2.x, p2.y);
    ctx.closePath();

    if (cell.mode === "wireframe") {
      ctx.strokeStyle = rgbaString(baseC, 0.94);
      ctx.lineWidth = lw;
      ctx.stroke();
    } else {
      const v0 = cell.vertices[i0]!;
      const v1 = cell.vertices[i1]!;
      const v2 = cell.vertices[i2]!;
      const shade = lambertShadeFactor(v0, v1, v2);
      const shaded = shadeHexColor(baseC, shade);
      const fillAlpha = cell.mode === "xray" ? 0.28 : cell.alpha;
      ctx.fillStyle = rgbaString(shaded, fillAlpha);
      ctx.fill();

      if (cell.mode === "both" || cell.mode === "xray") {
        ctx.strokeStyle = rgbaString(edgeCol, 0.88);
        ctx.lineWidth = lw;
        ctx.stroke();
      } else {
        ctx.strokeStyle = rgbaString(shaded, 0.45);
        ctx.lineWidth = 0.6;
        ctx.stroke();
      }
    }
  }

  // Subtle exposition / mesh stats footer hint
  const modeHint =
    cell.exposition === "static"
      ? "static"
      : cell.exposition === "rotate"
        ? "rotate · drag"
        : "drag to orbit";
  const infoTxt = `${cell.vertices.length}v · ${cell.faces.length}f · ${modeHint}`;
  ctx.font = `500 ${Math.max(8, Math.round(8.8 * s))}px ${MONOSPACE_STACK}`;
  ctx.fillStyle = rgbaString(mutedBase, 0.7);
  ctx.textAlign = "right";
  ctx.textBaseline = "bottom";
  ctx.fillText(infoTxt, rect.x + rect.width - padX, rect.y + rect.height - 8 * s);
  ctx.restore();
}
