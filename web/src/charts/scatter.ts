import { drawIconCanvas, getIconGeneration } from "../icons";
import type { GridRect } from "../layout";
import type { IconSpec, ScatterCellSpec, ScatterMarkerShape } from "../protocol";
import type { CellLayerCacheEntry } from "../renderer";
import { MONOSPACE_STACK, rgbaString, smoothstep, type ResolvedCellStyle } from "../themes";
import {
  applyAxis2DPanZoom,
  clearStickyHoverTarget,
  computeAxis2DBounds,
  computeAxis2DLayout,
  dataToCanvasX,
  dataToCanvasY,
  formatTickNumber,
  getLegendItemVisibility,
  hasInfiniteAnalyticThresholds,
  pickSeriesColor,
  registerAxis2DPanZoomArea,
  renderAxis2DHeaderAndLegend,
  renderAxis2DPanBadge,
  renderAxis2DScaffold,
  renderAxis2DThresholdFills,
  renderAxis2DThresholdOverlays,
  resolveStickyHoverTarget,
  type Axis2DLayout,
  type AxisBounds,
} from "./axis2d";
import { addRoundedRectSubpath, computeCardUiScale, renderCardSurfaceAndFrame } from "./base";
import { getActiveTableHover, getLiveTableColumn } from "./table";

export interface ResolvedScatterPoint {
  seriesIndex: number;
  pointIndex: number;
  seriesLabel: string;
  dataX: number;
  dataY: number;
  canvasX: number;
  canvasY: number;
  radius: number;
  color: string;
  shape: ScatterMarkerShape;
  icon: IconSpec | null;
  alpha: number;
}

const SHAPE_GLYPHS: Record<ScatterMarkerShape, string> = {
  circle: "●",
  square: "■",
  diamond: "◆",
  triangle: "▲",
  plus: "✚",
  cross: "✖",
};

export function sectorStartAngle(k: number): number {
  if (k === 2) return -Math.PI / 2;
  if (k === 4) return -Math.PI;
  return -Math.PI / 2 - Math.PI / k;
}

export function traceMarkerShapePath(
  ctx: CanvasRenderingContext2D,
  cx: number,
  cy: number,
  r: number,
  shape: ScatterMarkerShape,
): void {
  ctx.beginPath();
  if (shape === "circle") {
    ctx.arc(cx, cy, r, 0, Math.PI * 2);
    return;
  }
  if (shape === "square") {
    const h = r * 0.88;
    ctx.rect(cx - h, cy - h, h * 2, h * 2);
    return;
  }
  if (shape === "diamond") {
    const d = r * 1.14;
    ctx.moveTo(cx, cy - d);
    ctx.lineTo(cx + d, cy);
    ctx.lineTo(cx, cy + d);
    ctx.lineTo(cx - d, cy);
    ctx.closePath();
    return;
  }
  if (shape === "triangle") {
    ctx.moveTo(cx, cy - r * 1.16);
    ctx.lineTo(cx + r * 1.06, cy + r * 0.82);
    ctx.lineTo(cx - r * 1.06, cy + r * 0.82);
    ctx.closePath();
    return;
  }
  const L = r * 1.08;
  const t = r * 0.38;
  const pts: Array<[number, number]> = [
    [-t, -L],
    [t, -L],
    [t, -t],
    [L, -t],
    [L, t],
    [t, t],
    [t, L],
    [-t, L],
    [-t, t],
    [-L, t],
    [-L, -t],
    [-t, -t],
  ];
  if (shape === "plus") {
    ctx.moveTo(cx + pts[0]![0], cy + pts[0]![1]);
    for (let i = 1; i < pts.length; i++) {
      ctx.lineTo(cx + pts[i]![0], cy + pts[i]![1]);
    }
    ctx.closePath();
    return;
  }
  // "cross" -> rotated 45 degrees
  const c45 = Math.SQRT1_2;
  ctx.moveTo(
    cx + (pts[0]![0] - pts[0]![1]) * c45,
    cy + (pts[0]![0] + pts[0]![1]) * c45,
  );
  for (let i = 1; i < pts.length; i++) {
    const [dx, dy] = pts[i]!;
    ctx.lineTo(cx + (dx - dy) * c45, cy + (dx + dy) * c45);
  }
  ctx.closePath();
}

function asShape(m: string): ScatterMarkerShape {
  if (
    m === "square" ||
    m === "diamond" ||
    m === "triangle" ||
    m === "plus" ||
    m === "cross"
  ) {
    return m;
  }
  return "circle";
}

export function clusterScatterPoints(
  cell: ScatterCellSpec,
  cs: ResolvedCellStyle,
  area: { x: number; y: number; width: number; height: number },
  bounds: AxisBounds,
  radiusScale: number,
  tolPx = 1.6,
  iconsMap?: Record<string, IconSpec>,
): ResolvedScatterPoint[][] {
  const isRev = cs.variant === "reverse";
  const flat: ResolvedScatterPoint[] = [];
  const icLookup: Record<string, IconSpec> = {
    ...(cell.icons ?? {}),
    ...(iconsMap ?? {}),
  };

  cell.series.forEach((sr, sIdx) => {
    const vis = getLegendItemVisibility(cell.id, sr.label);
    if (vis <= 0.01) return;
    const n = Math.min(sr.x.length, sr.y.length);
    if (n === 0) return;
    const fallbackCol =
      isRev && sIdx === 0 && !sr.color
        ? cs.reverse_ink
        : pickSeriesColor(sr.color, sIdx, cs.accent);

    for (let i = 0; i < n; i++) {
      const xv = sr.x[i]!;
      const yv = sr.y[i]!;
      if (!Number.isFinite(xv) || !Number.isFinite(yv)) continue;
      // Balloon-deflate shrink effect on hide / inflate on show
      const r = Math.max(0.4, (sr.sizes[i] ?? 8) * radiusScale * vis);
      const rawCol = sr.colors[i] ?? fallbackCol;
      const rawM = sr.markers[i] ?? sr.marker;
      const ic = rawM.startsWith("icon_") ? (icLookup[rawM] ?? null) : null;
      const effCol =
        ic && typeof ic.force_color === "string" && ic.force_color.trim()
          ? ic.force_color
          : rawCol;
      flat.push({
        seriesIndex: sIdx,
        pointIndex: i,
        seriesLabel: sr.label,
        dataX: xv,
        dataY: yv,
        canvasX: dataToCanvasX(xv, area, bounds),
        canvasY: dataToCanvasY(yv, area, bounds),
        radius: r,
        color: effCol,
        shape: asShape(rawM),
        icon: ic,
        alpha: sr.alpha,
      });
    }
  });

  if (!cell.merge_overlaps || flat.length <= 1) {
    return flat.map((p) => [p]);
  }

  const clusters: ResolvedScatterPoint[][] = [];
  for (const pt of flat) {
    let placed = false;
    for (const grp of clusters) {
      const head = grp[0]!;
      const sameData =
        Math.abs(pt.dataX - head.dataX) <= 1e-9 &&
        Math.abs(pt.dataY - head.dataY) <= 1e-9;
      const closePx =
        Math.hypot(pt.canvasX - head.canvasX, pt.canvasY - head.canvasY) <= tolPx;
      if (sameData || closePx) {
        grp.push(pt);
        placed = true;
        break;
      }
    }
    if (!placed) {
      clusters.push([pt]);
    }
  }
  return clusters;
}

let sharedStampCanvas: HTMLCanvasElement | null = null;

function drawScatterPointsIntoArea(
  ctx: CanvasRenderingContext2D,
  clusters: ResolvedScatterPoint[][],
  area: { x: number; y: number; width: number; height: number },
  isRev: boolean,
  dpr = 1,
): void {
  ctx.save();
  ctx.beginPath();
  ctx.rect(
    Math.floor(area.x),
    Math.floor(area.y),
    Math.ceil(area.width),
    Math.ceil(area.height),
  );
  ctx.clip();

  const rimColor = isRev ? "rgba(255,255,255,0.35)" : "rgba(9,13,22,0.5)";

  for (const grp of clusters) {
    if (grp.length === 1) {
      const pt = grp[0]!;
      if (pt.icon) {
        drawIconCanvas(
          ctx,
          pt.icon,
          pt.canvasX,
          pt.canvasY,
          pt.radius,
          pt.color,
          pt.alpha,
          false,
          dpr,
        );
      } else {
        traceMarkerShapePath(ctx, pt.canvasX, pt.canvasY, pt.radius, pt.shape);
        ctx.fillStyle = rgbaString(pt.color, pt.alpha);
        ctx.fill();
        ctx.lineWidth = 1;
        ctx.strokeStyle = rimColor;
        ctx.stroke();
      }
    } else {
      const slices = grp.slice(0, 8);
      const k = slices.length;
      const cx = slices[0]!.canvasX;
      const cy = slices[0]!.canvasY;
      let maxR = slices[0]!.radius;
      let anyIcon = false;
      for (const s of slices) {
        const effR = s.icon ? s.radius * s.icon.scale * 1.35 : s.radius;
        if (effR > maxR) maxR = effR;
        if (s.icon) anyIcon = true;
      }
      const clipR = maxR * 1.45 + 4;
      const theta0 = sectorStartAngle(k);
      const dTheta = (Math.PI * 2) / k;

      if (anyIcon && typeof document !== "undefined") {
        // Offscreen stamp with exact `source-atop` alpha masking for fused SVG/PNG icons
        const stampHalf = Math.ceil(clipR);
        const stampPx = Math.max(8, Math.ceil(stampHalf * 2 * dpr));
        if (!sharedStampCanvas) {
          sharedStampCanvas = document.createElement("canvas");
        }
        sharedStampCanvas.width = stampPx;
        sharedStampCanvas.height = stampPx;
        const sctx = sharedStampCanvas.getContext("2d");
        if (sctx) {
          sctx.setTransform(dpr, 0, 0, dpr, 0, 0);
          sctx.clearRect(0, 0, stampHalf * 2, stampHalf * 2);
          for (let i = 0; i < k; i++) {
            const pt = slices[i]!;
            const a0 = theta0 + i * dTheta;
            const a1 = a0 + dTheta;
            sctx.save();
            sctx.beginPath();
            sctx.moveTo(stampHalf, stampHalf);
            sctx.arc(stampHalf, stampHalf, clipR, a0, a1);
            sctx.closePath();
            sctx.clip();
            if (pt.icon) {
              drawIconCanvas(
                sctx,
                pt.icon,
                stampHalf,
                stampHalf,
                pt.radius,
                pt.color,
                pt.alpha,
                true,
                dpr,
              );
            } else {
              traceMarkerShapePath(
                sctx,
                stampHalf,
                stampHalf,
                pt.radius,
                pt.shape,
              );
              sctx.fillStyle = rgbaString(pt.color, pt.alpha);
              sctx.fill();
              sctx.lineWidth = 1;
              sctx.strokeStyle = rimColor;
              sctx.stroke();
            }
            sctx.restore();
          }
          sctx.save();
          sctx.globalCompositeOperation = "source-atop";
          sctx.beginPath();
          for (let i = 0; i < k; i++) {
            const ang = theta0 + i * dTheta;
            sctx.moveTo(stampHalf, stampHalf);
            sctx.lineTo(
              stampHalf + Math.cos(ang) * clipR,
              stampHalf + Math.sin(ang) * clipR,
            );
          }
          sctx.lineWidth = 1.25;
          sctx.strokeStyle = "rgba(9, 13, 22, 0.85)";
          sctx.stroke();
          sctx.restore();
          ctx.drawImage(
            sharedStampCanvas,
            cx - stampHalf,
            cy - stampHalf,
            stampHalf * 2,
            stampHalf * 2,
          );
          continue;
        }
      }

      for (let i = 0; i < k; i++) {
        const pt = slices[i]!;
        const a0 = theta0 + i * dTheta;
        const a1 = a0 + dTheta;

        ctx.save();
        ctx.beginPath();
        ctx.moveTo(cx, cy);
        ctx.arc(cx, cy, clipR, a0, a1);
        ctx.closePath();
        ctx.clip();

        traceMarkerShapePath(ctx, cx, cy, pt.radius, pt.shape);
        ctx.fillStyle = rgbaString(pt.color, pt.alpha);
        ctx.fill();
        ctx.lineWidth = 1;
        ctx.strokeStyle = rimColor;
        ctx.stroke();

        // Clip radial cut borders strictly to this slice's marker silhouette
        ctx.clip();
        ctx.beginPath();
        ctx.moveTo(cx + Math.cos(a0) * clipR, cy + Math.sin(a0) * clipR);
        ctx.lineTo(cx, cy);
        ctx.lineTo(cx + Math.cos(a1) * clipR, cy + Math.sin(a1) * clipR);
        ctx.lineWidth = 1.25;
        ctx.strokeStyle = "rgba(9, 13, 22, 0.82)";
        ctx.stroke();
        ctx.restore();
      }
    }
  }

  ctx.restore();
}

export function findNearestScatterCluster(
  clusters: ResolvedScatterPoint[][],
  area: { x: number; y: number; width: number; height: number },
  worldX: number,
  worldY: number,
): ResolvedScatterPoint[] | null {
  if (
    worldX < area.x - 14 ||
    worldX > area.x + area.width + 14 ||
    worldY < area.y - 14 ||
    worldY > area.y + area.height + 14
  ) {
    return null;
  }
  let best: ResolvedScatterPoint[] | null = null;
  let bestDist = 36;
  for (const grp of clusters) {
    const head = grp[0]!;
    const d = Math.hypot(head.canvasX - worldX, head.canvasY - worldY);
    if (d < bestDist) {
      bestDist = d;
      best = grp;
    }
  }
  return best;
}

function resolveStickyScatterCluster(
  cellId: string,
  clusters: ResolvedScatterPoint[][],
  area: { x: number; y: number; width: number; height: number },
  pointerWorld: { x: number; y: number } | null,
): ResolvedScatterPoint[] | null {
  return resolveStickyHoverTarget<
    { s: number; p: number },
    ResolvedScatterPoint[]
  >(
    cellId,
    pointerWorld,
    (wx, wy) => {
      const hit = findNearestScatterCluster(clusters, area, wx, wy);
      if (!hit || hit.length === 0) return null;
      let picked = hit[0]!;
      if (hit.length > 1) {
        // Pick the angular sector under the cursor so if a fused cluster splits, we follow that slice!
        const cx = hit[0]!.canvasX;
        const cy = hit[0]!.canvasY;
        const slices = hit.slice(0, 8);
        const k = slices.length;
        const theta0 = sectorStartAngle(k);
        let rel = Math.atan2(wy - cy, wx - cx) - theta0;
        while (rel < 0) rel += Math.PI * 2;
        while (rel >= Math.PI * 2) rel -= Math.PI * 2;
        const sIdx = Math.min(k - 1, Math.floor((rel / (Math.PI * 2)) * k));
        picked = slices[sIdx] ?? hit[0]!;
      }
      return {
        id: { s: picked.seriesIndex, p: picked.pointIndex },
        target: hit,
      };
    },
    (id) => {
      for (const grp of clusters) {
        if (grp.some((pt) => pt.seriesIndex === id.s && pt.pointIndex === id.p)) {
          return grp;
        }
      }
      return null;
    },
  );
}

function renderScatterHoverTooltip(
  ctx: CanvasRenderingContext2D,
  area: { x: number; y: number; width: number; height: number },
  cluster: ResolvedScatterPoint[],
  cs: ResolvedCellStyle,
  alpha: number,
): void {
  if (alpha <= 0.01 || cluster.length === 0) return;
  const head = cluster[0]!;
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const maxR = Math.max(...cluster.map((p) => p.radius));

  ctx.save();
  ctx.globalAlpha = alpha;

  // Halo ring around hovered point / fused glyph
  ctx.beginPath();
  ctx.arc(head.canvasX, head.canvasY, maxR + 5, 0, Math.PI * 2);
  ctx.strokeStyle = "#f8fafc";
  ctx.lineWidth = 1.6;
  ctx.stroke();

  const shown = cluster.slice(0, 6);
  const lines = shown.map((pt) => {
    const coord = `(${formatTickNumber(pt.dataX)}, ${formatTickNumber(pt.dataY)})`;
    const prefix = pt.seriesLabel ? `${pt.seriesLabel} ` : "";
    return {
      glyph: pt.icon ? pt.icon.symbol : SHAPE_GLYPHS[pt.shape],
      color: pt.color,
      text: `${prefix}${coord}`,
    };
  });
  if (cluster.length > shown.length) {
    lines.push({
      glyph: "+",
      color: "#94a3b8",
      text: `${cluster.length - shown.length} more overlapped`,
    });
  }

  ctx.font = `600 11.5px ${font}`;
  let maxTextW = 0;
  for (const l of lines) {
    const w = ctx.measureText(`${l.glyph} ${l.text}`).width;
    if (w > maxTextW) maxTextW = w;
  }

  const rowH = 18;
  const boxW = maxTextW + 24;
  const boxH = lines.length * rowH + 10;
  let bx = head.canvasX + maxR + 10;
  let by = head.canvasY - boxH / 2;
  if (bx + boxW > area.x + area.width) bx = head.canvasX - maxR - boxW - 10;
  if (by < area.y) by = area.y + 4;
  if (by + boxH > area.y + area.height) by = area.y + area.height - boxH - 4;

  ctx.beginPath();
  addRoundedRectSubpath(ctx, bx, by, boxW, boxH, 8);
  ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = rgbaString(head.color, 0.75);
  ctx.stroke();

  ctx.textBaseline = "middle";
  ctx.textAlign = "left";
  lines.forEach((l, idx) => {
    const ry = by + 5 + (idx + 0.5) * rowH;
    ctx.fillStyle = l.color;
    ctx.fillText(l.glyph, bx + 10, ry);
    const gw = ctx.measureText(`${l.glyph} `).width;
    ctx.fillStyle = "#f8fafc";
    ctx.fillText(l.text, bx + 10 + gw, ry);
  });

  ctx.restore();
}

function computeScatterBounds(cell: ScatterCellSpec): AxisBounds {
  const b = computeAxis2DBounds(
    cell.series,
    cell.xlim,
    cell.ylim,
    cell.xmin,
    cell.xmax,
    cell.ymin,
    cell.ymax,
    cell.thresholds,
  );
  if (cell.xlim === null && cell.xmin === null && cell.xmax === null) {
    const padX = (b.xMax - b.xMin) * 0.06;
    return { ...b, xMin: b.xMin - padX, xMax: b.xMax + padX };
  }
  return b;
}

/**
 * Level-3 `Scatter` chart renderer (family: `Axis2D`) with radial N-sector fusion & offscreen caching.
 */
export function renderScatterChart(
  ctx: CanvasRenderingContext2D,
  cell: ScatterCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHoverProgress: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  dpr = 1,
  cacheEntry?: CellLayerCacheEntry,
  iconsMap?: Record<string, IconSpec>,
): void {
  const eased = smoothstep(rawHoverProgress);
  const rScale = Math.sqrt(computeCardUiScale(rect.width, rect.height));
  const isRev = cs.variant === "reverse";

  // Sync live Table-linked scatter series
  for (const sr of cell.series) {
    if (sr.source_table_id) {
      const colX = getLiveTableColumn(sr.source_table_id, sr.source_x_col);
      const colY = getLiveTableColumn(sr.source_table_id, sr.source_y_col);
      if (colX && colY) {
        const xs: number[] = [];
        const ys: number[] = [];
        const n = Math.min(colX.length, colY.length);
        for (let i = 0; i < n; i++) {
          const xv = Number(colX[i]);
          const yv = Number(colY[i]);
          if (colX[i] !== "" && colY[i] !== "" && Number.isFinite(xv) && Number.isFinite(yv)) {
            xs.push(xv);
            ys.push(yv);
          }
        }
        sr.x = xs;
        sr.y = ys;
        const tblHov = getActiveTableHover();
        const hovIdx =
          tblHov && tblHov.tableId === sr.source_table_id ? tblHov.rowIdx : -1;
        sr.sizes = xs.map((_, i) => (i === hovIdx ? 12 : 8));
        sr.colors = xs.map(() => sr.color);
        sr.markers = xs.map(() => sr.marker);
      }
    }
  }
  const panEnabled = hasInfiniteAnalyticThresholds(cell.thresholds);
  const bounds = applyAxis2DPanZoom(
    cell.id,
    computeScatterBounds(cell),
    panEnabled,
  );
  const icLookup: Record<string, IconSpec> = {
    ...(cell.icons ?? {}),
    ...(iconsMap ?? {}),
  };

  const legendItems = [
    ...cell.series.map((s) => {
      const mIcon = s.marker.startsWith("icon_") ? icLookup[s.marker] : undefined;
      return {
        label: s.label,
        color: s.color,
        markerShape: mIcon ? undefined : asShape(s.marker),
        markerIcon: mIcon,
      };
    }),
    ...cell.thresholds
      .filter((th) => th.in_legend && th.label.trim().length > 0)
      .map((th) => ({
        label: th.label,
        color: th.color,
        linestyle:
          th.linestyle === "dotted" || th.linestyle === "solid"
            ? th.linestyle
            : ("dashed" as const),
      })),
  ];

  if (cacheEntry) {
    const pad = 2;
    const pw = Math.max(4, Math.ceil((rect.width + pad * 2) * dpr));
    const ph = Math.max(4, Math.ceil((rect.height + pad * 2) * dpr));
    const hStep = Math.round(rawHoverProgress * 40);
    const bKey = `${bounds.xMin.toPrecision(6)},${bounds.xMax.toPrecision(6)},${bounds.yMin.toPrecision(6)},${bounds.yMax.toPrecision(6)}`;
    const icGen = getIconGeneration();

    if (!cell.dynamic) {
      const ptsSig = cell.series
        .map((s) => `${s.x.length}:${s.x[0] ?? 0}:${s.y[s.y.length - 1] ?? 0}:${s.marker}`)
        .join("|");
      const key = `scatStatic|${pw}x${ph}|${dpr}|${hStep}|${bKey}|${cell.merge_overlaps}|${icGen}|${cell.thresholds.length}|${ptsSig}`;
      if (cacheEntry.key !== key || !cacheEntry.plotMeta) {
        cacheEntry.canvas.width = pw;
        cacheEntry.canvas.height = ph;
        const cctx = cacheEntry.canvas.getContext("2d");
        if (cctx) {
          cctx.setTransform(dpr, 0, 0, dpr, 0, 0);
          const localRect: GridRect = {
            id: rect.id,
            x: pad,
            y: pad,
            width: rect.width,
            height: rect.height,
          };
          renderCardSurfaceAndFrame(cctx, localRect, cs, rawHoverProgress);
          const localLayout = computeAxis2DLayout(cctx, localRect, cs, bounds, {
            title: cell.label,
            dynamic: false,
            xlabel: cell.xlabel,
            ylabel: cell.ylabel,
            legend: cell.legend,
            xstep: cell.xstep,
            ystep: cell.ystep,
            xmin: cell.xmin,
            ymin: cell.ymin,
            legendItems,
          });
          renderAxis2DHeaderAndLegend(
            cctx,
            localRect,
            cs,
            localLayout,
            cell.label,
            false,
            playing,
          );
          renderAxis2DScaffold(
            cctx,
            localLayout,
            cs,
            cell.xlabel,
            cell.ylabel,
            cell.grid,
          );
          renderAxis2DThresholdFills(
            cctx,
            localLayout.area,
            bounds,
            cell.thresholds,
          );
          const localClusters = clusterScatterPoints(
            cell,
            cs,
            localLayout.area,
            bounds,
            rScale,
            1.6,
            icLookup,
          );
          drawScatterPointsIntoArea(cctx, localClusters, localLayout.area, isRev, dpr);
          renderAxis2DThresholdOverlays(
            cctx,
            localLayout.area,
            bounds,
            cell.thresholds,
            cs,
            rScale,
          );

          const worldArea = {
            x: rect.x + (localLayout.area.x - pad),
            y: rect.y + (localLayout.area.y - pad),
            width: localLayout.area.width,
            height: localLayout.area.height,
          };
          cacheEntry.plotMeta = {
            layout: { ...localLayout, area: worldArea, bounds },
          };
          cacheEntry.key = key;
        }
      }
      ctx.drawImage(
        cacheEntry.canvas,
        rect.x - pad,
        rect.y - pad,
        pw / dpr,
        ph / dpr,
      );
      if (cacheEntry.plotMeta) {
        registerAxis2DPanZoomArea(cell.id, cacheEntry.plotMeta.layout.area, panEnabled);
        renderAxis2DPanBadge(ctx, cacheEntry.plotMeta.layout.area, cell.id, cs);
      }
      if (eased > 0.01 && pointerWorld && cacheEntry.plotMeta) {
        const wArea = cacheEntry.plotMeta.layout.area;
        const worldClusters = clusterScatterPoints(
          cell,
          cs,
          wArea,
          bounds,
          rScale,
          1.6,
          icLookup,
        );
        const hit = resolveStickyScatterCluster(
          cell.id,
          worldClusters,
          wArea,
          pointerWorld,
        );
        if (hit) {
          renderScatterHoverTooltip(ctx, wArea, hit, cs, eased);
        }
      } else {
        clearStickyHoverTarget(cell.id);
      }
      return;
    }

    // Dynamic Scatter: cache scaffold, draw points per tick
    const key = `scatDyn|${pw}x${ph}|${dpr}|${hStep}|${playing}|${bKey}|${icGen}|${cell.series.length}|${cell.thresholds.length}`;
    if (cacheEntry.key !== key || !cacheEntry.plotMeta) {
      cacheEntry.canvas.width = pw;
      cacheEntry.canvas.height = ph;
      const cctx = cacheEntry.canvas.getContext("2d");
      if (cctx) {
        cctx.setTransform(dpr, 0, 0, dpr, 0, 0);
        const localRect: GridRect = {
          id: rect.id,
          x: pad,
          y: pad,
          width: rect.width,
          height: rect.height,
        };
        renderCardSurfaceAndFrame(cctx, localRect, cs, rawHoverProgress);
        const localLayout = computeAxis2DLayout(cctx, localRect, cs, bounds, {
          title: cell.label,
          dynamic: true,
          xlabel: cell.xlabel,
          ylabel: cell.ylabel,
          legend: cell.legend,
          xstep: cell.xstep,
          ystep: cell.ystep,
          xmin: cell.xmin,
          ymin: cell.ymin,
          legendItems,
        });
        renderAxis2DHeaderAndLegend(
          cctx,
          localRect,
          cs,
          localLayout,
          cell.label,
          true,
          playing,
        );
        renderAxis2DScaffold(
          cctx,
          localLayout,
          cs,
          cell.xlabel,
          cell.ylabel,
          cell.grid,
        );
        renderAxis2DThresholdFills(
          cctx,
          localLayout.area,
          bounds,
          cell.thresholds,
        );
        const worldArea = {
          x: rect.x + (localLayout.area.x - pad),
          y: rect.y + (localLayout.area.y - pad),
          width: localLayout.area.width,
          height: localLayout.area.height,
        };
        cacheEntry.plotMeta = {
          layout: { ...localLayout, area: worldArea, bounds },
        };
        cacheEntry.key = key;
      }
    }
    ctx.drawImage(
      cacheEntry.canvas,
      rect.x - pad,
      rect.y - pad,
      pw / dpr,
      ph / dpr,
    );
    if (cacheEntry.plotMeta) {
      const wLayout = cacheEntry.plotMeta.layout;
      registerAxis2DPanZoomArea(cell.id, wLayout.area, panEnabled);
      const clusters = clusterScatterPoints(
        cell,
        cs,
        wLayout.area,
        wLayout.bounds,
        rScale,
        1.6,
        icLookup,
      );
      drawScatterPointsIntoArea(ctx, clusters, wLayout.area, isRev, dpr);
      renderAxis2DThresholdOverlays(
        ctx,
        wLayout.area,
        wLayout.bounds,
        cell.thresholds,
        cs,
        rScale,
      );
      renderAxis2DPanBadge(ctx, wLayout.area, cell.id, cs);
      if (eased > 0.01 && pointerWorld) {
        const hit = resolveStickyScatterCluster(
          cell.id,
          clusters,
          wLayout.area,
          pointerWorld,
        );
        if (hit) {
          renderScatterHoverTooltip(ctx, wLayout.area, hit, cs, eased);
        }
      } else {
        clearStickyHoverTarget(cell.id);
      }
    }
    return;
  }

  // Uncached path (active zoom != 100%)
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHoverProgress);
  const layout: Axis2DLayout = computeAxis2DLayout(ctx, rect, cs, bounds, {
    title: cell.label,
    dynamic: cell.dynamic,
    xlabel: cell.xlabel,
    ylabel: cell.ylabel,
    legend: cell.legend,
    xstep: cell.xstep,
    ystep: cell.ystep,
    xmin: cell.xmin,
    ymin: cell.ymin,
    legendItems,
  });
  renderAxis2DHeaderAndLegend(
    ctx,
    rect,
    cs,
    layout,
    cell.label,
    cell.dynamic,
    playing,
  );
  renderAxis2DScaffold(ctx, layout, cs, cell.xlabel, cell.ylabel, cell.grid);
  renderAxis2DThresholdFills(ctx, layout.area, bounds, cell.thresholds);
  const clusters = clusterScatterPoints(cell, cs, layout.area, bounds, rScale, 1.6, icLookup);
  drawScatterPointsIntoArea(ctx, clusters, layout.area, isRev, dpr);
  renderAxis2DThresholdOverlays(ctx, layout.area, bounds, cell.thresholds, cs, rScale);
  registerAxis2DPanZoomArea(cell.id, layout.area, panEnabled);
  renderAxis2DPanBadge(ctx, layout.area, cell.id, cs);

  if (eased > 0.01 && pointerWorld) {
    const hit = resolveStickyScatterCluster(cell.id, clusters, layout.area, pointerWorld);
    if (hit) {
      renderScatterHoverTooltip(ctx, layout.area, hit, cs, eased);
    }
  } else {
    clearStickyHoverTarget(cell.id);
  }
}
