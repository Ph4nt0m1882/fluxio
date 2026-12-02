import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  normalizeLegendPosition,
  type IconSpec,
  type ViolinItem,
  type ViolinplotCellSpec,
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
  dataToCanvasX,
  dataToCanvasY,
  lightenHex,
  pickSeriesColor,
  renderAxis2DThresholdFills,
  renderAxis2DThresholdOverlays,
  renderKeyValueTooltip,
  renderOrientedAxis2DScaffold,
  resolveStickyHoverTarget,
  type AxisBounds,
  type CategoryTickSpec,
  type LegendItemInput,
  type PlotArea,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
} from "./base";

function interpProfile(gridV: number[], dens: number[], qv: number): number {
  const m = Math.min(gridV.length, dens.length);
  if (m === 0) return 0;
  if (m === 1 || qv <= gridV[0]!) return dens[0]!;
  if (qv >= gridV[m - 1]!) return dens[m - 1]!;
  let lo = 0;
  let hi = m - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (gridV[mid]! <= qv) lo = mid;
    else hi = mid;
  }
  const span = gridV[hi]! - gridV[lo]!;
  if (span <= 1e-12) return dens[lo]!;
  const u = (qv - gridV[lo]!) / span;
  return dens[lo]! + (dens[hi]! - dens[lo]!) * u;
}

export function computeViolinplotBounds(cell: ViolinplotCellSpec): AxisBounds {
  const isV = cell.orientation === "v";
  const nSlots = Math.max(1, cell.categories.length);
  const hasIcons = cell.violins.some((v) => Boolean(v.icon_id));

  let vLo = Infinity;
  let vHi = -Infinity;
  for (const v of cell.violins) {
    if (v.grid_v.length > 0) {
      vLo = Math.min(vLo, v.grid_v[0]!);
      vHi = Math.max(vHi, v.grid_v[v.grid_v.length - 1]!);
    }
    if (Number.isFinite(v.vmin)) vLo = Math.min(vLo, v.vmin);
    if (Number.isFinite(v.vmax)) vHi = Math.max(vHi, v.vmax);
  }
  if (!Number.isFinite(vLo) || !Number.isFinite(vHi)) {
    vLo = 0;
    vHi = 1;
  } else if (vHi <= vLo) {
    vLo -= 1;
    vHi += 1;
  }

  const spanV = vHi - vLo;
  const autoV0 = vLo - spanV * 0.08;
  const autoV1 = vHi + spanV * (hasIcons ? 0.2 : 0.09);
  const catLo = -0.6;
  const catHi = nSlots - 0.4;

  let xMin = isV ? catLo : autoV0;
  let xMax = isV ? catHi : autoV1;
  let yMin = isV ? autoV0 : catLo;
  let yMax = isV ? autoV1 : catHi;

  for (const th of cell.thresholds) {
    for (const [hx, hy] of th.bound_hints) {
      if (typeof hx === "number" && Number.isFinite(hx)) {
        if (hx < xMin) xMin = hx;
        if (hx > xMax) xMax = hx;
      }
      if (typeof hy === "number" && Number.isFinite(hy)) {
        if (hy < yMin) yMin = hy;
        if (hy > yMax) yMax = hy;
      }
    }
  }

  if (cell.xmin !== null) xMin = cell.xmin;
  else if (cell.xlim) xMin = cell.xlim[0];
  if (cell.xmax !== null) xMax = cell.xmax;
  else if (cell.xlim) xMax = cell.xlim[1];

  if (cell.ymin !== null) yMin = cell.ymin;
  else if (cell.ylim) yMin = cell.ylim[0];
  if (cell.ymax !== null) yMax = cell.ymax;
  else if (cell.ylim) yMax = cell.ylim[1];

  if (xMax <= xMin) xMax = xMin + 1;
  if (yMax <= yMin) yMax = yMin + 1;
  return { xMin, xMax, yMin, yMax };
}

function buildViolinPolygon(
  sc: number,
  hw: number,
  side: "both" | "left" | "right",
  isSplit: boolean,
  gridV: number[],
  dens: number[],
  isV: boolean,
): Array<[number, number]> {
  const m = Math.min(gridV.length, dens.length);
  if (m < 2) return [];
  const seam = isSplit ? hw * 0.03 : 0;
  const pts: Array<[number, number]> = [];

  if (side === "left") {
    for (let i = 0; i < m; i++) {
      const cL = sc - seam - Math.max(0, dens[i]!) * (hw - seam);
      pts.push(isV ? [cL, gridV[i]!] : [gridV[i]!, cL]);
    }
    for (let i = m - 1; i >= 0; i--) {
      const c0 = sc - seam;
      pts.push(isV ? [c0, gridV[i]!] : [gridV[i]!, c0]);
    }
  } else if (side === "right") {
    for (let i = 0; i < m; i++) {
      const c0 = sc + seam;
      pts.push(isV ? [c0, gridV[i]!] : [gridV[i]!, c0]);
    }
    for (let i = m - 1; i >= 0; i--) {
      const cR = sc + seam + Math.max(0, dens[i]!) * (hw - seam);
      pts.push(isV ? [cR, gridV[i]!] : [gridV[i]!, cR]);
    }
  } else {
    for (let i = 0; i < m; i++) {
      const cL = sc - Math.max(0, dens[i]!) * hw;
      pts.push(isV ? [cL, gridV[i]!] : [gridV[i]!, cL]);
    }
    for (let i = m - 1; i >= 0; i--) {
      const cR = sc + Math.max(0, dens[i]!) * hw;
      pts.push(isV ? [cR, gridV[i]!] : [gridV[i]!, cR]);
    }
  }
  return pts;
}

interface PlacedViolinHit {
  violin: ViolinItem;
  color: string;
  cx: number;
  cy: number;
  polyPx: Array<[number, number]>;
}

export function renderViolinplotChart(
  ctx: CanvasRenderingContext2D,
  cell: ViolinplotCellSpec,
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
  const isV = cell.orientation === "v";
  const bounds = computeViolinplotBounds(cell);

  const seenLeg = new Set<string>();
  const legendItems: LegendItemInput[] = [];
  if (cell.split) {
    cell.violins.forEach((v, idx) => {
      const vl = v.label.trim();
      if (vl && !seenLeg.has(vl)) {
        seenLeg.add(vl);
        legendItems.push({
          label: vl,
          color: v.color ?? pickSeriesColor(null, idx, cs.accent),
          linestyle: "solid",
        });
      }
    });
  }
  for (const th of cell.thresholds) {
    if (th.in_legend && th.label.trim().length > 0) {
      legendItems.push({
        label: th.label,
        color: th.color,
        linestyle:
          th.linestyle === "dotted" || th.linestyle === "solid"
            ? th.linestyle
            : "dashed",
      });
    }
  }

  const nSlots = Math.max(1, cell.categories.length);
  const catTicks: CategoryTickSpec[] = cell.categories.map((cLbl, cIdx) => {
    const rawPos = !cell.split && cell.violins[cIdx] ? cell.violins[cIdx]!.slot : cIdx;
    return { pos: isV ? rawPos : nSlots - 1 - rawPos, label: cLbl };
  });

  const layout = renderOrientedAxis2DScaffold(ctx, rect, cs, {
    label: cell.label,
    dynamic: cell.dynamic,
    playing,
    xlabel: cell.xlabel,
    ylabel: cell.ylabel,
    grid: cell.grid,
    bounds,
    orient: cell.orientation,
    xstep: cell.xstep,
    ystep: cell.ystep,
    gridAxes: isV ? "y" : "x",
    catTicks,
    legendItems,
    legendPosition: cell.legend,
  });
  const { area, effFontScale: s } = layout;

  renderAxis2DThresholdFills(ctx, area, bounds, cell.thresholds);

  const icLookup = { ...iconsLookup, ...(cell.icons ?? {}) };
  const hw = cell.violin_width * 0.5;
  const placedHits: PlacedViolinHit[] = [];

  ctx.save();
  ctx.beginPath();
  ctx.rect(area.x, area.y, area.width, area.height);
  ctx.clip();

  cell.violins.forEach((v, idx) => {
    const col = v.color ?? pickSeriesColor(null, idx, cs.accent);
    const sc = isV ? v.slot : nSlots - 1 - v.slot;
    const polyD = buildViolinPolygon(sc, hw, v.side, cell.split, v.grid_v, v.dens, isV);
    const polyPx: Array<[number, number]> = polyD.map(([dx, dy]) => [
      dataToCanvasX(dx, area, bounds),
      dataToCanvasY(dy, area, bounds),
    ]);

    // 1. Violin KDE Silhouette with luminous gradient
    if (polyPx.length >= 4) {
      ctx.beginPath();
      polyPx.forEach(([px, py], pIdx) => {
        if (pIdx === 0) ctx.moveTo(px, py);
        else ctx.lineTo(px, py);
      });
      ctx.closePath();

      if (cell.gradient && v.grid_v.length >= 2) {
        const v0Px = isV
          ? dataToCanvasY(v.grid_v[0]!, area, bounds)
          : dataToCanvasX(v.grid_v[0]!, area, bounds);
        const v1Px = isV
          ? dataToCanvasY(v.grid_v[v.grid_v.length - 1]!, area, bounds)
          : dataToCanvasX(v.grid_v[v.grid_v.length - 1]!, area, bounds);
        const grad = isV
          ? ctx.createLinearGradient(0, v0Px, 0, v1Px)
          : ctx.createLinearGradient(v0Px, 0, v1Px, 0);
        grad.addColorStop(0, rgbaString(col, cell.alpha * 0.28));
        grad.addColorStop(0.5, rgbaString(col, cell.alpha * 0.54));
        grad.addColorStop(1, rgbaString(col, cell.alpha * 0.34));
        ctx.fillStyle = grad;
      } else {
        ctx.fillStyle = rgbaString(col, cell.alpha * 0.42);
      }
      ctx.fill();
      ctx.lineWidth = cell.linewidth;
      ctx.strokeStyle = rgbaString(col, Math.min(1, cell.alpha + 0.2));
      ctx.lineJoin = "round";
      ctx.stroke();
    }

    // 2. Raincloud / inner jittered points
    if (cell.points || cell.inner === "points") {
      ctx.fillStyle = rgbaString(col, 0.58);
      for (const [uOff, yv] of v.jitter_pts) {
        let cPos: number;
        if (v.side === "right" && cell.points) {
          cPos = sc - (0.1 + 0.62 * Math.abs(uOff)) * hw;
        } else if (v.side === "left" && cell.points) {
          cPos = sc + (0.1 + 0.62 * Math.abs(uOff)) * hw;
        } else {
          const locD = interpProfile(v.grid_v, v.dens, yv);
          cPos = sc + uOff * hw * Math.max(0.12, locD * 0.65);
        }
        const jx = dataToCanvasX(isV ? cPos : yv, area, bounds);
        const jy = dataToCanvasY(isV ? yv : cPos, area, bounds);
        ctx.beginPath();
        ctx.arc(jx, jy, 2.3 * cardUi, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // 3. Inner Anatomy ('box', 'quartiles', 'stick')
    if (cell.inner === "box") {
      const offC =
        v.side === "left" ? -hw * 0.14 : v.side === "right" ? hw * 0.14 : 0;
      const bc = sc + offC;
      const ibw = hw * (v.side !== "both" ? 0.1 : 0.13);

      ctx.beginPath();
      ctx.strokeStyle = "rgba(15, 23, 42, 0.9)";
      ctx.lineWidth = 1.7 * cardUi;
      if (isV) {
        ctx.moveTo(dataToCanvasX(bc, area, bounds), dataToCanvasY(v.whislo, area, bounds));
        ctx.lineTo(dataToCanvasX(bc, area, bounds), dataToCanvasY(v.whishi, area, bounds));
      } else {
        ctx.moveTo(dataToCanvasX(v.whislo, area, bounds), dataToCanvasY(bc, area, bounds));
        ctx.lineTo(dataToCanvasX(v.whishi, area, bounds), dataToCanvasY(bc, area, bounds));
      }
      ctx.stroke();

      const xA = dataToCanvasX(isV ? bc - ibw : v.q1, area, bounds);
      const xB = dataToCanvasX(isV ? bc + ibw : v.q3, area, bounds);
      const yA = dataToCanvasY(isV ? v.q3 : bc + ibw, area, bounds);
      const yB = dataToCanvasY(isV ? v.q1 : bc - ibw, area, bounds);
      const rx = Math.min(xA, xB);
      const ry = Math.min(yA, yB);
      const rw = Math.max(2, Math.abs(xB - xA));
      const rh = Math.max(2, Math.abs(yB - yA));

      ctx.beginPath();
      addRoundedRectSubpath(ctx, rx, ry, rw, rh, Math.min(3, rw * 0.45, rh * 0.45));
      ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
      ctx.fill();
      ctx.lineWidth = 1.1;
      ctx.strokeStyle = rgbaString(lightenHex(col, 0.35), 0.9);
      ctx.stroke();

      const mx = dataToCanvasX(isV ? bc : v.med, area, bounds);
      const my = dataToCanvasY(isV ? v.med : bc, area, bounds);
      ctx.beginPath();
      ctx.arc(mx, my, 2.9 * cardUi, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();
    } else if (cell.inner === "quartiles") {
      const seam = cell.split ? hw * 0.03 : 0;
      const qSpecs: Array<[number, boolean]> = [
        [v.q1, false],
        [v.med, true],
        [v.q3, false],
      ];
      for (const [qv, isMed] of qSpecs) {
        const dQ = interpProfile(v.grid_v, v.dens, qv);
        const cA =
          v.side === "both" || v.side === "left"
            ? sc - seam - dQ * (hw - seam)
            : sc + seam;
        const cB =
          v.side === "both" || v.side === "right"
            ? sc + seam + dQ * (hw - seam)
            : sc - seam;
        ctx.save();
        ctx.beginPath();
        if (!isMed) ctx.setLineDash([4, 3]);
        ctx.strokeStyle = isMed ? "#ffffff" : rgbaString(lightenHex(col, 0.45), 0.85);
        ctx.lineWidth = isMed ? 2.2 : 1.35;
        if (isV) {
          ctx.moveTo(dataToCanvasX(cA, area, bounds), dataToCanvasY(qv, area, bounds));
          ctx.lineTo(dataToCanvasX(cB, area, bounds), dataToCanvasY(qv, area, bounds));
        } else {
          ctx.moveTo(dataToCanvasX(qv, area, bounds), dataToCanvasY(cA, area, bounds));
          ctx.lineTo(dataToCanvasX(qv, area, bounds), dataToCanvasY(cB, area, bounds));
        }
        ctx.stroke();
        ctx.restore();
      }
    } else if (cell.inner === "stick") {
      ctx.strokeStyle = "rgba(255, 255, 255, 0.36)";
      ctx.lineWidth = 1;
      for (const [, yv] of v.jitter_pts.slice(0, 90)) {
        const dS = interpProfile(v.grid_v, v.dens, yv) * 0.75;
        const cA = v.side !== "right" ? sc - dS * hw : sc;
        const cB = v.side !== "left" ? sc + dS * hw : sc;
        ctx.beginPath();
        if (isV) {
          ctx.moveTo(dataToCanvasX(cA, area, bounds), dataToCanvasY(yv, area, bounds));
          ctx.lineTo(dataToCanvasX(cB, area, bounds), dataToCanvasY(yv, area, bounds));
        } else {
          ctx.moveTo(dataToCanvasX(yv, area, bounds), dataToCanvasY(cA, area, bounds));
          ctx.lineTo(dataToCanvasX(yv, area, bounds), dataToCanvasY(cB, area, bounds));
        }
        ctx.stroke();
      }
    }

    if (cell.showmeans) {
      const mx = dataToCanvasX(isV ? sc : v.mean, area, bounds);
      const my = dataToCanvasY(isV ? v.mean : sc, area, bounds);
      const dr = 4.0 * cardUi;
      ctx.beginPath();
      ctx.moveTo(mx, my - dr);
      ctx.lineTo(mx + dr, my);
      ctx.lineTo(mx, my + dr);
      ctx.lineTo(mx - dr, my);
      ctx.closePath();
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      ctx.lineWidth = 1.3;
      ctx.strokeStyle = col;
      ctx.stroke();
    }

    if (v.icon_id && icLookup[v.icon_id]) {
      const icPx = 18 * s;
      const topV = v.grid_v.length > 0 ? v.grid_v[v.grid_v.length - 1]! : v.whishi;
      const ix = isV
        ? dataToCanvasX(sc, area, bounds)
        : dataToCanvasX(topV, area, bounds) + icPx * 0.72;
      const iy = isV
        ? dataToCanvasY(topV, area, bounds) - icPx * 0.72
        : dataToCanvasY(sc, area, bounds);
      drawIconCanvas(ctx, icLookup[v.icon_id]!, ix, iy, icPx, col);
    }

    const hitOff = v.side === "left" ? -hw * 0.3 : v.side === "right" ? hw * 0.3 : 0;
    placedHits.push({
      violin: v,
      color: col,
      cx: dataToCanvasX(isV ? sc + hitOff : v.med, area, bounds),
      cy: dataToCanvasY(isV ? v.med : sc + hitOff, area, bounds),
      polyPx,
    });
  });

  ctx.restore();

  renderAxis2DThresholdOverlays(ctx, area, bounds, cell.thresholds, cs);

  if (!pointerWorld || rawHover <= 0.01 || placedHits.length === 0) {
    if (!pointerWorld) clearStickyHoverTarget(cell.id);
    return;
  }

  const snapped = resolveStickyHoverTarget<string, PlacedViolinHit>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      if (
        wx < area.x - 8 ||
        wx > area.x + area.width + 8 ||
        wy < area.y - 8 ||
        wy > area.y + area.height + 8
      ) {
        return null;
      }
      let best: PlacedViolinHit | null = null;
      let bestD = Infinity;
      for (const h of placedHits) {
        const d = isV
          ? Math.abs(h.cx - wx) * 2 + Math.abs(h.cy - wy) * 0.25
          : Math.abs(h.cy - wy) * 2 + Math.abs(h.cx - wx) * 0.25;
        if (d < bestD) {
          bestD = d;
          best = h;
        }
      }
      return best ? { id: best.violin.uid, target: best } : null;
    },
    (uid) => placedHits.find((h) => h.violin.uid === uid) ?? null,
  );

  if (!snapped) return;
  drawViolinTooltip(ctx, area, cell, snapped, cs, smoothstep(rawHover));
}

function drawViolinTooltip(
  ctx: CanvasRenderingContext2D,
  area: PlotArea,
  cell: ViolinplotCellSpec,
  hit: PlacedViolinHit,
  cs: ResolvedCellStyle,
  alpha: number,
): void {
  const v = hit.violin;
  const fmt = (n: number) => `${formatNumberValue(n, cell.precision, "")}${cell.unit}`;

  ctx.save();
  if (hit.polyPx.length >= 4) {
    ctx.beginPath();
    hit.polyPx.forEach(([px, py], idx) => {
      if (idx === 0) ctx.moveTo(px, py);
      else ctx.lineTo(px, py);
    });
    ctx.closePath();
    ctx.strokeStyle = rgbaString("#ffffff", 0.85 * alpha);
    ctx.lineWidth = 1.8;
    ctx.stroke();
  }

  const rows: Array<[string, string]> = [
    ["Median", fmt(v.med)],
    ["IQR (Q1–Q3)", `${fmt(v.q1)} – ${fmt(v.q3)}`],
    ["Range", `${fmt(v.vmin)} – ${fmt(v.vmax)}`],
    ["Mean", fmt(v.mean)],
    ["Samples (n)", String(v.n)],
  ];
  ctx.restore();
  renderKeyValueTooltip(ctx, area, {
    anchorX: hit.cx,
    anchorY: hit.cy,
    offsetX: 18,
    accentColor: hit.color,
    title: v.label,
    rows,
    highlightRowIndex: 0,
    font: cs.font,
    alpha,
  });
}
