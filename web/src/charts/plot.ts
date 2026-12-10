import { getIconGeneration } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type PlotCellSpec,
  type PlotSeriesSpec,
  type PlotStackMode,
} from "../protocol";
import type { CellLayerCacheEntry } from "../renderer";
import {
  MONOSPACE_STACK,
  rgbaString,
  smoothstep,
  type ResolvedCellStyle,
} from "../themes";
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
  isLegendItemHidden,
  pickSeriesColor,
  registerAxis2DPanZoomArea,
  renderAxis2DHeaderAndLegend,
  renderAxis2DPanBadge,
  renderAxis2DScaffold,
  renderAxis2DThresholdFills,
  renderAxis2DThresholdOverlays,
  renderHoverTooltip,
  resolveStickyHoverTarget,
  resolveStickyPlotPoint,
  scrollAxis2DToPoint,
  type Axis2DLayout,
  type AxisBounds,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
} from "./base";
import { sampleTexFunction } from "./math_eval";
import { getActiveTexHoverLink, type ActiveTexHoverLink } from "./tex";
import { getLiveTexFunctionExpr } from "./tex_calculator";
import {
  fitTableCurveClient,
  getActiveTableHover,
  getLiveTableColumn,
} from "./table";

export interface PlotCacheMeta {
  layout: Axis2DLayout;
  envYMin?: number;
  envYMax?: number;
}

export interface StackedBand {
  x: number[];
  lower: number[];
  upper: number[];
  raw: number[];
  total: number[];
}

export function buildFillBetweenPolygons(
  axis: "x" | "y",
  cs: number[],
  v1s: number[],
  v2s: number[],
  where: boolean[] | null,
  interpolate = true,
): Array<Array<{ x: number; y: number }>> {
  const n = Math.min(cs.length, v1s.length, v2s.length);
  if (n < 2) return [];

  const toXY = (c: number, v: number): { x: number; y: number } =>
    axis === "y" ? { x: v, y: c } : { x: c, y: v };

  const clean: Array<{ c: number; a: number; b: number; m: boolean }> = [];
  for (let i = 0; i < n; i++) {
    const c = cs[i]!;
    const a = v1s[i]!;
    const b = v2s[i]!;
    if (Number.isFinite(c) && Number.isFinite(a) && Number.isFinite(b)) {
      const m = !where || i >= where.length ? true : Boolean(where[i]);
      clean.push({ c, a, b, m });
    }
  }
  if (clean.length < 2) return [];

  const polys: Array<Array<{ x: number; y: number }>> = [];
  let runC: number[] = [];
  let runA: number[] = [];
  let runB: number[] = [];

  const flushRun = (): void => {
    if (runC.length >= 2) {
      const loop: Array<{ x: number; y: number }> = [];
      for (let k = 0; k < runC.length; k++) {
        loop.push(toXY(runC[k]!, runA[k]!));
      }
      for (let k = runC.length - 1; k >= 0; k--) {
        loop.push(toXY(runC[k]!, runB[k]!));
      }
      polys.push(loop);
    }
    runC = [];
    runA = [];
    runB = [];
  };

  for (let i = 0; i < clean.length; i++) {
    const cur = clean[i]!;
    if (i > 0) {
      const prev = clean[i - 1]!;
      if (prev.m !== cur.m) {
        if (interpolate) {
          const d0 = prev.a - prev.b;
          const d1 = cur.a - cur.b;
          const tFrac =
            d0 * d1 <= 0 && Math.abs(d0 - d1) > 1e-12
              ? Math.max(0, Math.min(1, d0 / (d0 - d1)))
              : 0.5;
          const cx = prev.c + tFrac * (cur.c - prev.c);
          const ax = prev.a + tFrac * (cur.a - prev.a);
          const bx = prev.b + tFrac * (cur.b - prev.b);
          if (prev.m && !cur.m) {
            runC.push(cx);
            runA.push(ax);
            runB.push(bx);
            flushRun();
          } else if (!prev.m && cur.m) {
            runC.push(cx);
            runA.push(ax);
            runB.push(bx);
          }
        } else if (prev.m && !cur.m) {
          flushRun();
        }
      }
    }
    if (cur.m) {
      runC.push(cur.c);
      runA.push(cur.a);
      runB.push(cur.b);
    }
  }
  flushRun();
  return polys;
}

function interpLinear1D(
  xs: number[],
  ys: number[],
  gridX: number[],
): number[] {
  const n = Math.min(xs.length, ys.length);
  if (n === 0) return gridX.map(() => 0);
  const pairs: Array<[number, number]> = [];
  for (let i = 0; i < n; i++) {
    const xv = xs[i]!;
    const yv = ys[i]!;
    if (Number.isFinite(xv) && Number.isFinite(yv)) {
      pairs.push([xv, yv]);
    }
  }
  pairs.sort((a, b) => a[0] - b[0]);
  if (pairs.length === 0) return gridX.map(() => 0);
  if (pairs.length === 1) return gridX.map(() => pairs[0]![1]);

  const out: number[] = [];
  let idx = 0;
  const m = pairs.length;
  for (const gx of gridX) {
    if (gx <= pairs[0]![0]) {
      out.push(pairs[0]![1]);
      continue;
    }
    if (gx >= pairs[m - 1]![0]) {
      out.push(pairs[m - 1]![1]);
      continue;
    }
    while (idx + 1 < m && pairs[idx + 1]![0] < gx) {
      idx++;
    }
    const [x0, y0] = pairs[idx]!;
    const [x1, y1] = pairs[Math.min(m - 1, idx + 1)]!;
    const span = x1 - x0;
    out.push(Math.abs(span) < 1e-12 ? y1 : y0 + ((gx - x0) / span) * (y1 - y0));
  }
  return out;
}

export function computeStackedBands(
  series: Array<Pick<PlotSeriesSpec, "x" | "y">>,
  stackMode: PlotStackMode,
): StackedBand[] {
  if (!stackMode || series.length === 0) return [];
  const kCount = series.length;
  const hasAny = series.some((s) => s.x.length > 0 && s.y.length > 0);
  if (!hasAny) {
    return series.map(() => ({ x: [], lower: [], upper: [], raw: [], total: [] }));
  }

  const firstValid = series.find((s) => s.x.length > 0 && s.y.length > 0)!.x;
  const sameGrid = series.every(
    (s) =>
      s.x.length === firstValid.length &&
      s.x.every((v, i) => v === firstValid[i]),
  );

  let gridX: number[];
  let interpYs: number[][];
  if (sameGrid) {
    gridX = firstValid.filter(Number.isFinite);
    const m = gridX.length;
    interpYs = series.map((s) => {
      const row: number[] = [];
      for (let j = 0; j < m; j++) {
        row.push(j < s.y.length && Number.isFinite(s.y[j]!) ? s.y[j]! : 0);
      }
      return row;
    });
  } else {
    const uniq = new Set<number>();
    for (const s of series) {
      for (const xv of s.x) {
        if (Number.isFinite(xv)) uniq.add(xv);
      }
    }
    gridX = Array.from(uniq).sort((a, b) => a - b);
    interpYs = series.map((s) => interpLinear1D(s.x, s.y, gridX));
  }

  const m = gridX.length;
  const lowers: number[][] = Array.from({ length: kCount }, () => new Array<number>(m).fill(0));
  const uppers: number[][] = Array.from({ length: kCount }, () => new Array<number>(m).fill(0));
  const totals: number[] = new Array<number>(m).fill(0);

  for (let j = 0; j < m; j++) {
    let totJ = 0;
    for (let k = 0; k < kCount; k++) totJ += interpYs[k]![j]!;
    totals[j] = totJ;

    if (stackMode === "percent") {
      let denom = 0;
      for (let k = 0; k < kCount; k++) denom += Math.max(0, interpYs[k]![j]!);
      if (denom <= 1e-12) {
        for (let k = 0; k < kCount; k++) denom += Math.abs(interpYs[k]![j]!);
      }
      let acc = 0;
      for (let k = 0; k < kCount; k++) {
        const h = denom > 1e-12 ? (100 * Math.max(0, interpYs[k]![j]!)) / denom : 0;
        lowers[k]![j] = acc;
        acc += h;
        uppers[k]![j] = acc;
      }
    } else if (stackMode === "sym") {
      let acc = -0.5 * totJ;
      for (let k = 0; k < kCount; k++) {
        lowers[k]![j] = acc;
        acc += interpYs[k]![j]!;
        uppers[k]![j] = acc;
      }
    } else {
      let posAcc = 0;
      let negAcc = 0;
      for (let k = 0; k < kCount; k++) {
        const v = interpYs[k]![j]!;
        if (v >= 0) {
          lowers[k]![j] = posAcc;
          posAcc += v;
          uppers[k]![j] = posAcc;
        } else {
          lowers[k]![j] = negAcc;
          negAcc += v;
          uppers[k]![j] = negAcc;
        }
      }
    }
  }

  return series.map((_, k) => ({
    x: gridX,
    lower: lowers[k]!,
    upper: uppers[k]!,
    raw: interpYs[k]!,
    total: totals,
  }));
}

function computePlotBounds(cell: PlotCellSpec): AxisBounds {
  const bandEquiv: Array<{ x: number[]; y: number[] }> = [];
  let hasHorizBand = false;
  for (const bs of cell.bands) {
    if (bs.c.length > 0 && bs.v1.length > 0 && bs.v2.length > 0) {
      if (bs.axis === "y") {
        hasHorizBand = true;
        bandEquiv.push({ x: bs.v1, y: bs.c });
        bandEquiv.push({ x: bs.v2, y: bs.c });
      } else {
        bandEquiv.push({ x: bs.c, y: bs.v1 });
        bandEquiv.push({ x: bs.c, y: bs.v2 });
      }
    }
  }

  if (!cell.stack) {
    const xLoProbe =
      cell.xmin !== null ? cell.xmin : cell.xlim ? cell.xlim[0] : -5;
    const xHiProbe =
      cell.xmax !== null ? cell.xmax : cell.xlim ? cell.xlim[1] : 5;
    const effSeries = cell.series.map((s) => {
      const liveFn =
        s.source_tex_id && s.source_fn_name
          ? getLiveTexFunctionExpr(s.source_tex_id, s.source_fn_name)
          : null;
      if (!liveFn) return s;
      if (!liveFn.expr) return { x: [xLoProbe, xHiProbe], y: [0, 0] };
      const sp = sampleTexFunction(liveFn.expr, liveFn.varName, xLoProbe, xHiProbe, 160);
      const finY = sp.y.filter((v) => Number.isFinite(v)).sort((a, b) => a - b);
      if (finY.length < 2) return { x: [xLoProbe, xHiProbe], y: [-1, 1] };
      // Smart asymptote clamping (e.g. 5/x, tan(x)): if extremes exceed 8x the 12%..88% core span, clamp bounds to core!
      const q12 = finY[Math.floor(finY.length * 0.12)]!;
      const q88 = finY[Math.floor(finY.length * 0.88)]!;
      const coreSpan = Math.max(1e-6, q88 - q12);
      const fullSpan = finY[finY.length - 1]! - finY[0]!;
      if (fullSpan > coreSpan * 8) {
        const pad = coreSpan * 0.85;
        return { x: [xLoProbe, xHiProbe], y: [q12 - pad, q88 + pad] };
      }
      return sp;
    });
    const b0 = computeAxis2DBounds(
      [...effSeries, ...bandEquiv],
      cell.xlim,
      cell.ylim,
      cell.xmin,
      cell.xmax,
      cell.ymin,
      cell.ymax,
      cell.thresholds,
      cell.xscale_spec,
      cell.yscale_spec,
    );
    if (hasHorizBand && cell.xlim === null) {
      const spanX = Math.max(1e-9, b0.xMax - b0.xMin);
      return {
        ...b0,
        xMin: cell.xmin === null ? b0.xMin - spanX * 0.05 : b0.xMin,
        xMax: cell.xmax === null ? b0.xMax + spanX * 0.05 : b0.xMax,
      };
    }
    if (
      cell.series.length === 0 &&
      bandEquiv.length === 0 &&
      cell.thresholds.length > 0 &&
      cell.xlim === null
    ) {
      const spanX = Math.max(1e-9, b0.xMax - b0.xMin);
      const spanY = Math.max(1e-9, b0.yMax - b0.yMin);
      return {
        ...b0,
        xMin: cell.xmin === null ? b0.xMin - spanX * 0.08 : b0.xMin,
        xMax: cell.xmax === null ? b0.xMax + spanX * 0.08 : b0.xMax,
        yMin: cell.ylim === null && cell.ymin === null ? b0.yMin - spanY * 0.06 : b0.yMin,
        yMax: cell.ylim === null && cell.ymax === null ? b0.yMax + spanY * 0.06 : b0.yMax,
      };
    }
    return b0;
  }
  const bands = computeStackedBands(cell.series, cell.stack);
  const equiv = [
    ...bands.filter((b) => b.x.length > 0).map((b) => ({ x: b.x, y: b.lower })),
    ...bands.filter((b) => b.x.length > 0).map((b) => ({ x: b.x, y: b.upper })),
    ...bandEquiv,
  ];
  const b = computeAxis2DBounds(
    equiv.length > 0 ? equiv : cell.series,
    cell.xlim,
    cell.ylim,
    cell.xmin,
    cell.xmax,
    cell.ymin,
    cell.ymax,
    cell.thresholds,
  );
  if (
    cell.stack === "percent" &&
    cell.ylim === null &&
    cell.ymin === null &&
    cell.ymax === null &&
    cell.thresholds.length === 0
  ) {
    return { ...b, yMin: 0, yMax: 100 };
  }
  return b;
}

function drawPlotCurvesIntoArea(
  ctx: CanvasRenderingContext2D,
  cell: PlotCellSpec,
  cs: ResolvedCellStyle,
  layout: Axis2DLayout,
  strokeScale: number,
  texLink: ActiveTexHoverLink | null = null,
): void {
  const { area, bounds } = layout;
  ctx.save();
  ctx.beginPath();
  ctx.rect(
    Math.floor(area.x),
    Math.floor(area.y),
    Math.ceil(area.width),
    Math.ceil(area.height),
  );
  ctx.clip();

  // Render fill_between & fill_betweenx bands underneath curves
  cell.bands.forEach((bs, bIdx) => {
    const vis = getLegendItemVisibility(cell.id, bs.label);
    if (vis <= 0.01) return;
    const bColor = pickSeriesColor(bs.color, cell.series.length + bIdx, cs.accent);
    // Smoothly collapse envelope onto its centerline on hide / breathe outward on show
    let effV1 = bs.v1;
    let effV2 = bs.v2;
    if (vis < 0.995) {
      const nB = Math.min(bs.v1.length, bs.v2.length);
      effV1 = new Array<number>(nB);
      effV2 = new Array<number>(nB);
      for (let i = 0; i < nB; i++) {
        const a = bs.v1[i]!;
        const b = bs.v2[i]!;
        const mid = 0.5 * (a + b);
        effV1[i] = mid + (a - mid) * vis;
        effV2[i] = mid + (b - mid) * vis;
      }
    }
    const polys = buildFillBetweenPolygons(
      bs.axis,
      bs.c,
      effV1,
      effV2,
      bs.where,
      bs.interpolate,
    );
    ctx.save();
    if (vis < 0.995) ctx.globalAlpha *= 0.22 + 0.78 * vis;
    if (bs.alpha > 0 && polys.length > 0) {
      ctx.fillStyle = rgbaString(bColor, bs.alpha);
      for (const loop of polys) {
        if (loop.length < 3) continue;
        ctx.beginPath();
        ctx.moveTo(
          dataToCanvasX(loop[0]!.x, area, bounds),
          dataToCanvasY(loop[0]!.y, area, bounds),
        );
        for (let k = 1; k < loop.length; k++) {
          ctx.lineTo(
            dataToCanvasX(loop[k]!.x, area, bounds),
            dataToCanvasY(loop[k]!.y, area, bounds),
          );
        }
        ctx.closePath();
        ctx.fill();
      }
    }
    if (bs.linewidth > 0) {
      if (bs.linestyle === "dashed") {
        ctx.setLineDash([7 * strokeScale, 5 * strokeScale]);
      } else if (bs.linestyle === "dotted") {
        ctx.setLineDash([2.2 * strokeScale, 4 * strokeScale]);
      } else {
        ctx.setLineDash([]);
      }
      ctx.strokeStyle = rgbaString(bColor, 0.9);
      ctx.lineWidth = Math.max(1, bs.linewidth * strokeScale);
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      for (const boundArr of [effV1, effV2]) {
        const nE = Math.min(bs.c.length, boundArr.length);
        if (nE < 2) continue;
        ctx.beginPath();
        for (let i = 0; i < nE; i++) {
          const dx = bs.axis === "y" ? boundArr[i]! : bs.c[i]!;
          const dy = bs.axis === "y" ? bs.c[i]! : boundArr[i]!;
          const px = dataToCanvasX(dx, area, bounds);
          const py = dataToCanvasY(dy, area, bounds);
          if (i === 0) ctx.moveTo(px, py);
          else ctx.lineTo(px, py);
        }
        ctx.stroke();
      }
      ctx.setLineDash([]);
    }
    ctx.restore();
  });

  if (cell.stack) {
    const scaledItems = cell.series
      .map((s, origIdx) => {
        const vis = getLegendItemVisibility(cell.id, s.label);
        return {
          origIdx,
          vis,
          series:
            vis < 0.995
              ? { ...s, y: s.y.map((v) => v * vis) }
              : s,
        };
      })
      .filter((item) => item.vis > 0.01);
    const bands = computeStackedBands(
      scaledItems.map((it) => it.series),
      cell.stack,
    );
    scaledItems.forEach((item, idx) => {
      const s = item.series;
      const band = bands[idx];
      if (!band || band.x.length === 0) return;
      const baseColor =
        cs.variant === "reverse" && item.origIdx === 0 && !s.color
          ? cs.reverse_ink
          : pickSeriesColor(s.color, item.origIdx, cs.accent);

      const upperPts = band.x.map((xv, j) => ({
        x: dataToCanvasX(xv, area, bounds),
        y: dataToCanvasY(band.upper[j]!, area, bounds),
      }));
      const lowerPts = band.x.map((xv, j) => ({
        x: dataToCanvasX(xv, area, bounds),
        y: dataToCanvasY(band.lower[j]!, area, bounds),
      }));

      const effAlpha = s.fill_alpha > 0 ? s.fill_alpha : 0.52;
      if (upperPts.length >= 2) {
        ctx.beginPath();
        ctx.moveTo(upperPts[0]!.x, upperPts[0]!.y);
        for (let i = 1; i < upperPts.length; i++) {
          ctx.lineTo(upperPts[i]!.x, upperPts[i]!.y);
        }
        for (let i = lowerPts.length - 1; i >= 0; i--) {
          ctx.lineTo(lowerPts[i]!.x, lowerPts[i]!.y);
        }
        ctx.closePath();

        if (cell.dynamic && area.width * area.height > 240_000) {
          ctx.fillStyle = rgbaString(baseColor, effAlpha * 0.85);
        } else {
          let minY = upperPts[0]!.y;
          let maxY = lowerPts[0]!.y;
          for (const p of upperPts) if (p.y < minY) minY = p.y;
          for (const p of lowerPts) if (p.y > maxY) maxY = p.y;
          const grad = ctx.createLinearGradient(0, minY, 0, Math.max(minY + 1, maxY));
          grad.addColorStop(0, rgbaString(baseColor, Math.min(0.92, effAlpha * 1.12)));
          grad.addColorStop(1, rgbaString(baseColor, effAlpha * 0.55));
          ctx.fillStyle = grad;
        }
        ctx.fill();
      }

      if (upperPts.length >= 2) {
        ctx.beginPath();
        if (s.linestyle === "dashed") {
          ctx.setLineDash([7 * strokeScale, 5 * strokeScale]);
        } else if (s.linestyle === "dotted") {
          ctx.setLineDash([2.2 * strokeScale, 4 * strokeScale]);
        } else {
          ctx.setLineDash([]);
        }
        ctx.moveTo(upperPts[0]!.x, upperPts[0]!.y);
        for (let i = 1; i < upperPts.length; i++) {
          ctx.lineTo(upperPts[i]!.x, upperPts[i]!.y);
        }
        ctx.strokeStyle = baseColor;
        ctx.lineWidth = Math.max(1, s.linewidth * strokeScale);
        ctx.lineJoin = "round";
        ctx.lineCap = "round";
        ctx.stroke();
        ctx.setLineDash([]);
      }
    });
    ctx.restore();
    return;
  }

  const baselineDataY = Math.max(bounds.yMin, Math.min(bounds.yMax, 0));
  const baselineY = dataToCanvasY(baselineDataY, area, bounds);

  const anySeriesLinkedToActiveTex =
    texLink !== null &&
    cell.series.some(
      (s) =>
        s.source_tex_id === texLink.texCellId &&
        s.source_fn_name === texLink.fnName,
    );

  cell.series.forEach((s, idx) => {
    const vis = getLegendItemVisibility(cell.id, s.label);
    if (vis <= 0.01) return;
    let rawX = s.x;
    let rawY = s.y;
    const liveFn =
      s.source_tex_id && s.source_fn_name
        ? getLiveTexFunctionExpr(s.source_tex_id, s.source_fn_name)
        : null;
    if (liveFn && !liveFn.expr) return;
    const effExpr = liveFn ? liveFn.expr : s.tex_expr;
    const effVar = liveFn ? liveFn.varName : s.tex_var;
    if (effExpr && effVar) {
      const sampled = sampleTexFunction(effExpr, effVar, bounds.xMin, bounds.xMax, 240);
      rawX = sampled.x;
      rawY = sampled.y;
    }
    const n = Math.min(rawX.length, rawY.length);
    if (n === 0) return;

    const baseColor =
      cs.variant === "reverse" && idx === 0 && !s.color
        ? cs.reverse_ink
        : pickSeriesColor(s.color, idx, cs.accent);

    const isTexHighlighted =
      texLink !== null &&
      s.source_tex_id === texLink.texCellId &&
      s.source_fn_name === texLink.fnName;
    const dimAlpha = anySeriesLinkedToActiveTex && !isTexHighlighted ? 0.32 : 1.0;

    // Split on NaN breaks so vertical asymptotes (e.g. 5/x, tan(x)) never draw a vertical spike across the pole!
    const runs: Array<Array<{ x: number; y: number }>> = [];
    let curRun: Array<{ x: number; y: number }> = [];
    for (let i = 0; i < n; i++) {
      const xv = rawX[i]!;
      const yv = rawY[i]!;
      if (!Number.isFinite(xv) || !Number.isFinite(yv)) {
        if (curRun.length > 0) {
          runs.push(curRun);
          curRun = [];
        }
        continue;
      }
      curRun.push({
        x: dataToCanvasX(xv, area, bounds),
        y: dataToCanvasY(yv, area, bounds),
      });
    }
    if (curRun.length > 0) runs.push(curRun);
    if (runs.length === 0) return;

    ctx.save();
    if (dimAlpha < 0.99) ctx.globalAlpha *= dimAlpha;
    if (vis < 0.995) {
      // Wipe curve smoothly right-to-left on hide and reveal left-to-right on show
      ctx.beginPath();
      ctx.rect(area.x - 4, area.y - 8, (area.width + 8) * vis, area.height + 16);
      ctx.clip();
      ctx.globalAlpha *= Math.min(1, 0.25 + 0.75 * vis);
    }

    for (const pts of runs) {
      if (s.fill_alpha > 0 && pts.length >= 2) {
        ctx.beginPath();
        ctx.moveTo(pts[0]!.x, baselineY);
        for (const pt of pts) {
          ctx.lineTo(pt.x, pt.y);
        }
        ctx.lineTo(pts[pts.length - 1]!.x, baselineY);
        ctx.closePath();

        const effFillAlpha = isTexHighlighted ? Math.min(0.32, s.fill_alpha * 1.7) : s.fill_alpha;
        if (cell.dynamic && area.width * area.height > 240_000) {
          ctx.fillStyle = rgbaString(baseColor, effFillAlpha * 0.62);
        } else {
          let minCanvasY = pts[0]!.y;
          for (const pt of pts) {
            if (pt.y < minCanvasY) minCanvasY = pt.y;
          }
          const grad = ctx.createLinearGradient(0, minCanvasY, 0, baselineY);
          grad.addColorStop(0, rgbaString(baseColor, effFillAlpha));
          grad.addColorStop(1, rgbaString(baseColor, 0));
          ctx.fillStyle = grad;
        }
        ctx.fill();
      }

      if (isTexHighlighted && pts.length >= 2) {
        ctx.beginPath();
        ctx.moveTo(pts[0]!.x, pts[0]!.y);
        for (let i = 1; i < pts.length; i++) {
          ctx.lineTo(pts[i]!.x, pts[i]!.y);
        }
        ctx.strokeStyle = rgbaString(baseColor, 0.32);
        ctx.lineWidth = Math.max(6, (s.linewidth + 5.5) * strokeScale);
        ctx.lineJoin = "round";
        ctx.lineCap = "round";
        ctx.stroke();
      }

      if (pts.length >= 2) {
        ctx.beginPath();
        if (s.linestyle === "dashed") {
          ctx.setLineDash([7 * strokeScale, 5 * strokeScale]);
        } else if (s.linestyle === "dotted") {
          ctx.setLineDash([2.2 * strokeScale, 4 * strokeScale]);
        } else {
          ctx.setLineDash([]);
        }
        ctx.moveTo(pts[0]!.x, pts[0]!.y);
        for (let i = 1; i < pts.length; i++) {
          ctx.lineTo(pts[i]!.x, pts[i]!.y);
        }
        ctx.strokeStyle = baseColor;
        ctx.lineWidth = Math.max(
          1,
          (isTexHighlighted ? s.linewidth + 1.4 : s.linewidth) * strokeScale,
        );
        ctx.lineJoin = "round";
        ctx.lineCap = "round";
        ctx.stroke();
        ctx.setLineDash([]);
      }

      if (s.marker) {
        const r = (s.marker === "circle" ? 3.5 : 2.8) * strokeScale;
        ctx.beginPath();
        for (const pt of pts) {
          ctx.moveTo(pt.x + r, pt.y);
          ctx.arc(pt.x, pt.y, r, 0, Math.PI * 2);
        }
        if (s.marker === "circle") {
          ctx.fillStyle = cs.variant === "reverse" ? cs.accent : "#0f172a";
          ctx.fill();
          ctx.lineWidth = 1.8 * strokeScale;
          ctx.strokeStyle = baseColor;
          ctx.stroke();
        } else {
          ctx.fillStyle = baseColor;
          ctx.fill();
        }
      }
    }
    ctx.restore();

    // Draw live Table control-point knots & equation badge when linked to a Table
    if (s.source_table_id) {
      const colX = getLiveTableColumn(s.source_table_id, s.source_x_col);
      const colY = getLiveTableColumn(s.source_table_id, s.source_y_col);
      if (colX && colY) {
        const fitted = fitTableCurveClient(colX, colY, s.table_fit ?? null, 160);
        const tblHov = getActiveTableHover();
        ctx.save();
        if (vis < 0.995) ctx.globalAlpha *= vis;
        for (let ki = 0; ki < fitted.controlX.length; ki++) {
          const kx = dataToCanvasX(fitted.controlX[ki]!, area, bounds);
          const ky = dataToCanvasY(fitted.controlY[ki]!, area, bounds);
          const rIdx = fitted.controlRowIndices[ki]!;
          const isHovPt =
            tblHov !== null &&
            tblHov.tableId === s.source_table_id &&
            tblHov.rowIdx === rIdx;
          if (isHovPt) {
            ctx.beginPath();
            ctx.arc(kx, ky, 9.5 * strokeScale, 0, Math.PI * 2);
            ctx.fillStyle = rgbaString(baseColor, 0.28);
            ctx.fill();
          }
          ctx.beginPath();
          ctx.arc(kx, ky, (isHovPt ? 5.6 : 4.2) * strokeScale, 0, Math.PI * 2);
          ctx.fillStyle = cs.variant === "reverse" ? cs.accent : "#0f172a";
          ctx.fill();
          ctx.lineWidth = (isHovPt ? 2.4 : 1.9) * strokeScale;
          ctx.strokeStyle = baseColor;
          ctx.stroke();
        }
        if (s.show_equation && fitted.equation) {
          const eqFontPx = Math.max(9.5, Math.round(11 * cs.font_scale * strokeScale));
          ctx.font = `700 ${eqFontPx}px ${MONOSPACE_STACK}`;
          const tw = ctx.measureText(fitted.equation).width;
          const bw = tw + 16 * strokeScale;
          const bh = 21 * strokeScale;
          const bx = area.x + area.width - bw - 8 * strokeScale;
          const by = area.y + 8 * strokeScale + idx * (bh + 5 * strokeScale);
          ctx.beginPath();
          addRoundedRectSubpath(ctx, bx, by, bw, bh, 5 * strokeScale);
          ctx.fillStyle = "rgba(15, 23, 42, 0.86)";
          ctx.fill();
          ctx.strokeStyle = rgbaString(baseColor, 0.72);
          ctx.lineWidth = 1.1;
          ctx.stroke();
          ctx.fillStyle = baseColor;
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(fitted.equation, bx + bw * 0.5, by + bh * 0.5);
        }
        ctx.restore();
      }
    }
  });

  ctx.restore();
}

interface StackedHoverTarget {
  id: string;
  seriesIndex: number;
  pointIndex: number;
  seriesLabel: string;
  xVal: number;
  rawVal: number;
  totalVal: number;
  pctShare: number;
  cx: number;
  cy: number;
  color: string;
}

function renderStackedPlotHover(
  ctx: CanvasRenderingContext2D,
  cell: PlotCellSpec,
  layout: Axis2DLayout,
  pointerWorld: { x: number; y: number },
  cs: ResolvedCellStyle,
  hoverProgress: number,
): void {
  const { area, bounds } = layout;
  const bands = computeStackedBands(cell.series, cell.stack);
  if (bands.length === 0 || bands[0]!.x.length === 0) return;

  const gridX = bands[0]!.x;
  const buildTarget = (sIdx: number, j: number): StackedHoverTarget | null => {
    const band = bands[sIdx];
    const sr = cell.series[sIdx];
    if (!band || !sr || j < 0 || j >= gridX.length) return null;
    const color =
      cs.variant === "reverse" && sIdx === 0 && !sr.color
        ? cs.reverse_ink
        : pickSeriesColor(sr.color, sIdx, cs.accent);
    const rawV = band.raw[j]!;
    const totV = band.total[j]!;
    const pct = Math.abs(totV) > 1e-12 ? (100 * Math.abs(rawV)) / Math.abs(totV) : 0;
    return {
      id: `${sIdx}:${j}`,
      seriesIndex: sIdx,
      pointIndex: j,
      seriesLabel: sr.label || `Series ${sIdx + 1}`,
      xVal: gridX[j]!,
      rawVal: rawV,
      totalVal: totV,
      pctShare: pct,
      cx: dataToCanvasX(gridX[j]!, area, bounds),
      cy: dataToCanvasY(band.upper[j]!, area, bounds),
      color,
    };
  };

  const hitAt = (wx: number, wy: number) => {
    if (
      wx < area.x - 14 ||
      wx > area.x + area.width + 14 ||
      wy < area.y - 14 ||
      wy > area.y + area.height + 14
    ) {
      return null;
    }
    let bestJ = 0;
    let bestDx = Infinity;
    for (let j = 0; j < gridX.length; j++) {
      const dx = Math.abs(dataToCanvasX(gridX[j]!, area, bounds) - wx);
      if (dx < bestDx) {
        bestDx = dx;
        bestJ = j;
      }
    }
    if (bestDx > 48) return null;

    // Pick band containing pointer Y, or nearest upper ridge
    let chosenIdx = -1;
    let bestDy = Infinity;
    for (let k = 0; k < bands.length; k++) {
      const yTop = dataToCanvasY(bands[k]!.upper[bestJ]!, area, bounds);
      const yBot = dataToCanvasY(bands[k]!.lower[bestJ]!, area, bounds);
      const minPy = Math.min(yTop, yBot);
      const maxPy = Math.max(yTop, yBot);
      if (wy >= minPy - 3 && wy <= maxPy + 3) {
        chosenIdx = k;
        break;
      }
      const dy = Math.abs(yTop - wy);
      if (dy < bestDy) {
        bestDy = dy;
        chosenIdx = k;
      }
    }
    if (chosenIdx < 0) return null;
    const tgt = buildTarget(chosenIdx, bestJ);
    return tgt ? { id: tgt.id, target: tgt } : null;
  };

  const byId = (id: string) => {
    const parts = id.split(":");
    const sIdx = Number(parts[0]);
    const j = Number(parts[1]);
    return buildTarget(sIdx, j);
  };

  const active = resolveStickyHoverTarget(cell.id, pointerWorld, hitAt, byId);
  if (!active) return;

  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  ctx.save();
  ctx.globalAlpha = hoverProgress;

  // Vertical crosshair + ridge beacon
  ctx.beginPath();
  ctx.setLineDash([4, 4]);
  ctx.moveTo(active.cx, area.y);
  ctx.lineTo(active.cx, area.y + area.height);
  ctx.strokeStyle = rgbaString(cs.muted, 0.42);
  ctx.lineWidth = 1;
  ctx.stroke();
  ctx.setLineDash([]);

  ctx.beginPath();
  ctx.arc(active.cx, active.cy, 5.2, 0, Math.PI * 2);
  ctx.fillStyle = "#f8fafc";
  ctx.fill();
  ctx.lineWidth = 2.2;
  ctx.strokeStyle = active.color;
  ctx.stroke();

  const unit = cell.stack === "percent" && !cell.unit ? "%" : cell.unit;
  const hdrLine = `x = ${formatTickNumber(active.xVal)}  •  Total: ${formatNumberValue(active.totalVal, cell.precision)}${cell.unit}`;
  const valDisp =
    cell.stack === "percent"
      ? `${active.pctShare.toFixed(1)}% (${formatNumberValue(active.rawVal, cell.precision)}${cell.unit})`
      : `${formatNumberValue(active.rawVal, cell.precision)}${unit} (${active.pctShare.toFixed(0)}%)`;
  const itemLine = `${active.seriesLabel}: ${valDisp}`;

  ctx.font = `600 11.5px ${font}`;
  const boxW =
    Math.max(ctx.measureText(hdrLine).width, ctx.measureText(`● ${itemLine}`).width) + 24;
  const boxH = 48;
  let bx = active.cx + 14;
  let by = active.cy - boxH * 0.5;
  if (bx + boxW > area.x + area.width) bx = active.cx - boxW - 14;
  if (bx < area.x + 4) bx = area.x + 4;
  if (by < area.y + 4) by = area.y + 4;
  if (by + boxH > area.y + area.height - 4) by = area.y + area.height - boxH - 4;

  ctx.beginPath();
  addRoundedRectSubpath(ctx, bx, by, boxW, boxH, 8);
  ctx.fillStyle = "rgba(15, 23, 42, 0.93)";
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = rgbaString(active.color, 0.78);
  ctx.stroke();

  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.font = `700 11px ${font}`;
  ctx.fillStyle = "#cbd5e1";
  ctx.fillText(hdrLine, bx + 10, by + 15);

  ctx.font = `600 11.5px ${font}`;
  ctx.fillStyle = active.color;
  ctx.fillText("●", bx + 10, by + 33);
  ctx.fillStyle = "#f8fafc";
  ctx.fillText(itemLine, bx + 10 + ctx.measureText("● ").width, by + 33);
  ctx.restore();
}

function renderBandOnlyPlotHover(
  ctx: CanvasRenderingContext2D,
  cell: PlotCellSpec,
  layout: Axis2DLayout,
  pointerWorld: { x: number; y: number },
  cs: ResolvedCellStyle,
  hoverProgress: number,
): void {
  const { area, bounds } = layout;
  const buildTarget = (bIdx: number, j: number) => {
    const bs = cell.bands[bIdx];
    if (!bs || j < 0 || j >= bs.c.length || j >= bs.v1.length || j >= bs.v2.length) return null;
    if (bs.where && j < bs.where.length && !bs.where[j]) return null;
    const cVal = bs.c[j]!;
    const aVal = bs.v1[j]!;
    const bVal = bs.v2[j]!;
    const midV = 0.5 * (aVal + bVal);
    const dx = bs.axis === "y" ? midV : cVal;
    const dy = bs.axis === "y" ? cVal : midV;
    const color = pickSeriesColor(bs.color, cell.series.length + bIdx, cs.accent);
    return {
      id: `${bIdx}:${j}`,
      axis: bs.axis,
      label: bs.label || "Band",
      cVal,
      low: Math.min(aVal, bVal),
      high: Math.max(aVal, bVal),
      cx: dataToCanvasX(dx, area, bounds),
      cy: dataToCanvasY(dy, area, bounds),
      color,
    };
  };

  const hitAt = (wx: number, wy: number) => {
    if (
      wx < area.x - 14 ||
      wx > area.x + area.width + 14 ||
      wy < area.y - 14 ||
      wy > area.y + area.height + 14
    ) {
      return null;
    }
    let best: ReturnType<typeof buildTarget> = null;
    let bestDist = 48;
    for (let bIdx = 0; bIdx < cell.bands.length; bIdx++) {
      const bs = cell.bands[bIdx]!;
      const n = Math.min(bs.c.length, bs.v1.length, bs.v2.length);
      for (let j = 0; j < n; j++) {
        const tgt = buildTarget(bIdx, j);
        if (!tgt) continue;
        const d = bs.axis === "y" ? Math.abs(tgt.cy - wy) : Math.abs(tgt.cx - wx);
        if (d < bestDist) {
          bestDist = d;
          best = tgt;
        }
      }
    }
    return best ? { id: best.id, target: best } : null;
  };

  const byId = (id: string) => {
    const parts = id.split(":");
    return buildTarget(Number(parts[0]), Number(parts[1]));
  };

  const active = resolveStickyHoverTarget(cell.id, pointerWorld, hitAt, byId);
  if (!active) return;

  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  ctx.save();
  ctx.globalAlpha = hoverProgress;

  ctx.beginPath();
  ctx.arc(active.cx, active.cy, 5, 0, Math.PI * 2);
  ctx.fillStyle = "#f8fafc";
  ctx.fill();
  ctx.lineWidth = 2.2;
  ctx.strokeStyle = active.color;
  ctx.stroke();

  const hdr = `${active.axis} = ${formatTickNumber(active.cVal)}`;
  const span = `${active.label}: [${formatNumberValue(active.low, cell.precision)}${cell.unit}, ${formatNumberValue(active.high, cell.precision)}${cell.unit}]`;
  ctx.font = `600 11.5px ${font}`;
  const boxW = Math.max(ctx.measureText(hdr).width, ctx.measureText(`● ${span}`).width) + 24;
  const boxH = 46;
  let bx = active.cx + 14;
  let by = active.cy - boxH * 0.5;
  if (bx + boxW > area.x + area.width) bx = active.cx - boxW - 14;
  if (bx < area.x + 4) bx = area.x + 4;
  if (by < area.y + 4) by = area.y + 4;
  if (by + boxH > area.y + area.height - 4) by = area.y + area.height - boxH - 4;

  ctx.beginPath();
  addRoundedRectSubpath(ctx, bx, by, boxW, boxH, 8);
  ctx.fillStyle = "rgba(15, 23, 42, 0.93)";
  ctx.fill();
  ctx.lineWidth = 1;
  ctx.strokeStyle = rgbaString(active.color, 0.78);
  ctx.stroke();

  ctx.textAlign = "left";
  ctx.textBaseline = "middle";
  ctx.font = `700 11px ${font}`;
  ctx.fillStyle = "#cbd5e1";
  ctx.fillText(hdr, bx + 10, by + 14);
  ctx.font = `600 11.5px ${font}`;
  ctx.fillStyle = active.color;
  ctx.fillText("●", bx + 10, by + 32);
  ctx.fillStyle = "#f8fafc";
  ctx.fillText(span, bx + 10 + ctx.measureText("● ").width, by + 32);
  ctx.restore();
}

function renderPlotHoverDispatch(
  ctx: CanvasRenderingContext2D,
  cell: PlotCellSpec,
  layout: Axis2DLayout,
  pointerWorld: { x: number; y: number },
  cs: ResolvedCellStyle,
  eased: number,
): void {
  if (cell.stack) {
    renderStackedPlotHover(ctx, cell, layout, pointerWorld, cs, eased);
  } else if (cell.series.length > 0) {
    const snapped = resolveStickyPlotPoint(cell, layout.area, layout.bounds, pointerWorld);
    if (snapped) renderHoverTooltip(ctx, layout.area, snapped, cs, eased);
  } else if (cell.bands.length > 0) {
    renderBandOnlyPlotHover(ctx, cell, layout, pointerWorld, cs, eased);
  }
}

function renderLinkedTexEvalTooltip(
  ctx: CanvasRenderingContext2D,
  cell: PlotCellSpec,
  layout: Axis2DLayout,
  cs: ResolvedCellStyle,
  texLink: ActiveTexHoverLink | null,
): boolean {
  if (!texLink) return false;
  if (texLink.kind === "integral_eval") {
    if (typeof texLink.a !== "number" || typeof texLink.b !== "number") return false;
    const sIdx = cell.series.findIndex(
      (s) =>
        s.source_tex_id === texLink.texCellId &&
        s.source_fn_name === texLink.fnName,
    );
    if (sIdx < 0) return false;
    const sr = cell.series[sIdx]!;
    const lo = Math.min(texLink.a, texLink.b);
    const hi = Math.max(texLink.a, texLink.b);
    const { area, bounds } = layout;
    const color =
      cs.variant === "reverse" && sIdx === 0 && !sr.color
        ? cs.reverse_ink
        : pickSeriesColor(sr.color, sIdx, cs.accent);
    const liveFn =
      sr.source_tex_id && sr.source_fn_name
        ? getLiveTexFunctionExpr(sr.source_tex_id, sr.source_fn_name)
        : null;
    const effExpr = liveFn ? liveFn.expr : sr.tex_expr;
    const effVar = liveFn ? liveFn.varName : sr.tex_var;
    const pts =
      effExpr && effVar
        ? sampleTexFunction(effExpr, effVar, lo, hi, 100)
        : {
            x: sr.x.filter((xv) => xv >= lo && xv <= hi),
            y: sr.y.filter((_, i) => (sr.x[i] ?? NaN) >= lo && (sr.x[i] ?? NaN) <= hi),
          };
    if (pts.x.length >= 2) {
      const midY = pts.y[Math.floor(pts.y.length / 2)] ?? 0;
      scrollAxis2DToPoint(cell.id, 0.5 * (lo + hi), midY);
      const baseY = dataToCanvasY(0, area, bounds);
      ctx.save();
      ctx.beginPath();
      ctx.rect(area.x, area.y, area.width, area.height);
      ctx.clip();
      ctx.beginPath();
      ctx.moveTo(dataToCanvasX(pts.x[0]!, area, bounds), baseY);
      for (let i = 0; i < pts.x.length; i++) {
        ctx.lineTo(
          dataToCanvasX(pts.x[i]!, area, bounds),
          dataToCanvasY(pts.y[i]!, area, bounds),
        );
      }
      ctx.lineTo(dataToCanvasX(pts.x[pts.x.length - 1]!, area, bounds), baseY);
      ctx.closePath();
      ctx.fillStyle = rgbaString(color, 0.34);
      ctx.fill();
      ctx.strokeStyle = rgbaString(color, 0.9);
      ctx.lineWidth = 1.6;
      ctx.setLineDash([4, 3]);
      ctx.beginPath();
      const xa = dataToCanvasX(lo, area, bounds);
      const xb = dataToCanvasX(hi, area, bounds);
      ctx.moveTo(xa, baseY);
      ctx.lineTo(xa, dataToCanvasY(pts.y[0]!, area, bounds));
      ctx.moveTo(xb, baseY);
      ctx.lineTo(xb, dataToCanvasY(pts.y[pts.y.length - 1]!, area, bounds));
      ctx.stroke();
      ctx.setLineDash([]);
      // Integral badge centered in the shaded region
      const labelTxt = `∫ [${formatTickNumber(lo)}, ${formatTickNumber(hi)}] = ${formatTickNumber(texLink.value ?? 0)}`;
      const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
      ctx.font = `700 11px ${font}`;
      const tw = ctx.measureText(labelTxt).width;
      const bw = tw + 16;
      const bh = 22;
      const cxMid = Math.max(area.x + bw / 2 + 4, Math.min(area.x + area.width - bw / 2 - 4, 0.5 * (xa + xb)));
      const cyMid = Math.max(area.y + bh / 2 + 4, Math.min(area.y + area.height - bh / 2 - 4, 0.5 * (baseY + dataToCanvasY(midY, area, bounds))));
      ctx.beginPath();
      addRoundedRectSubpath(ctx, cxMid - bw / 2, cyMid - bh / 2, bw, bh, 6);
      ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
      ctx.fill();
      ctx.strokeStyle = rgbaString(color, 0.85);
      ctx.lineWidth = 1.2;
      ctx.stroke();
      ctx.fillStyle = "#f8fafc";
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(labelTxt, cxMid, cyMid);
      ctx.restore();
    }
    return true;
  }
  if (texLink.kind !== "fn_eval") return false;
  if (typeof texLink.x !== "number" || typeof texLink.y !== "number") return false;
  let sIdx = cell.series.findIndex(
    (s) =>
      s.source_tex_id === texLink.texCellId &&
      s.source_fn_name === texLink.fnName,
  );
  let isVertexFallback = false;
  if (sIdx < 0) {
    // Allow vertex names (A, B, C) to highlight points on a polygon/points series linked to the same Tex cell
    sIdx = cell.series.findIndex(
      (s) =>
        s.source_tex_id === texLink.texCellId &&
        (s.source_fn_name?.includes(texLink.fnName) || s.source_fn_name === "Points"),
    );
    isVertexFallback = sIdx >= 0;
  }
  if (sIdx < 0) return false;
  const sr = cell.series[sIdx]!;
  scrollAxis2DToPoint(cell.id, texLink.x, texLink.y);

  const { area, bounds } = layout;
  const cx = dataToCanvasX(texLink.x, area, bounds);
  const cy = dataToCanvasY(texLink.y, area, bounds);
  if (
    cx < area.x - 12 ||
    cx > area.x + area.width + 12 ||
    cy < area.y - 12 ||
    cy > area.y + area.height + 12
  ) {
    return true;
  }
  const color =
    cs.variant === "reverse" && sIdx === 0 && !sr.color
      ? cs.reverse_ink
      : pickSeriesColor(sr.color, sIdx, cs.accent);
  renderHoverTooltip(
    ctx,
    area,
    {
      seriesIndex: sIdx,
      pointIndex: 0,
      seriesLabel: isVertexFallback ? texLink.fnName : sr.label || `${texLink.fnName}(x)`,
      dataX: texLink.x,
      dataY: texLink.y,
      canvasX: cx,
      canvasY: cy,
      color,
    },
    cs,
    1.0,
  );
  return true;
}

export function renderPlotChart(
  ctx: CanvasRenderingContext2D,
  cell: PlotCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHoverProgress: number,
  playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  dpr = 1,
  cacheEntry?: CellLayerCacheEntry,
): void {
  const eased = smoothstep(rawHoverProgress);
  const strokeScale = Math.sqrt(computeCardUiScale(rect.width, rect.height));

  // Sync live Table-linked series before computing bounds & cache keys
  let tableSig = "";
  for (const s of cell.series) {
    if (s.source_table_id) {
      const colX = getLiveTableColumn(s.source_table_id, s.source_x_col);
      const colY = getLiveTableColumn(s.source_table_id, s.source_y_col);
      if (colX && colY) {
        const fitted = fitTableCurveClient(colX, colY, s.table_fit ?? null, 160);
        s.x = fitted.x;
        s.y = fitted.y;
        s.table_equation = fitted.equation;
        tableSig += `${fitted.controlX.join(",")}:${fitted.controlY.join(",")}|`;
      }
    }
  }
  const activeTblHov = getActiveTableHover();
  if (activeTblHov && cell.series.some((s) => s.source_table_id === activeTblHov.tableId)) {
    tableSig += `hov:${activeTblHov.rowIdx}`;
  }

  const hasLinkedTex = cell.series.some((s) => Boolean(s.source_tex_id));
  const panEnabled = hasInfiniteAnalyticThresholds(cell.thresholds) || hasLinkedTex;
  const texLink = hasLinkedTex ? getActiveTexHoverLink() : null;
  const liveExprSig = hasLinkedTex
    ? cell.series
        .map((s) =>
          s.source_tex_id && s.source_fn_name
            ? (getLiveTexFunctionExpr(s.source_tex_id, s.source_fn_name)?.expr ?? s.tex_expr ?? "")
            : "",
        )
        .join("|")
    : "";
  const texLinkKey =
    (texLink &&
    cell.series.some(
      (s) =>
        s.source_tex_id === texLink.texCellId &&
        s.source_fn_name === texLink.fnName,
    )
      ? `${texLink.kind}:${texLink.fnName}:${texLink.x ?? ""}:${texLink.a ?? ""}`
      : "none") + `|${liveExprSig}|${tableSig}`;
  let bounds: AxisBounds = applyAxis2DPanZoom(
    cell.id,
    computePlotBounds(cell),
    panEnabled,
  );
  const plotLegendItems = [
    ...cell.series.map((s) => ({
      label: s.label,
      color: s.color,
      linestyle: s.linestyle,
    })),
    ...cell.bands
      .filter((bs) => bs.label.trim().length > 0)
      .map((bs, bIdx) => ({
        label: bs.label,
        color: pickSeriesColor(bs.color, cell.series.length + bIdx, cs.accent),
        linestyle: bs.linestyle,
      })),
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

  if (
    cell.dynamic &&
    cacheEntry?.plotMeta &&
    cell.ylim === null &&
    cell.ymin === null &&
    cell.ymax === null
  ) {
    const prevMin = cacheEntry.plotMeta.envYMin;
    const prevMax = cacheEntry.plotMeta.envYMax;
    if (prevMin !== undefined && prevMax !== undefined) {
      const curSpan = bounds.yMax - bounds.yMin;
      const prevSpan = prevMax - prevMin;
      if (
        bounds.yMin >= prevMin &&
        bounds.yMax <= prevMax &&
        curSpan >= prevSpan * 0.55
      ) {
        bounds = { ...bounds, yMin: prevMin, yMax: prevMax };
      }
    }
  }

  if (cacheEntry) {
    const pad = 2;
    const pw = Math.max(4, Math.ceil((rect.width + pad * 2) * dpr));
    const ph = Math.max(4, Math.ceil((rect.height + pad * 2) * dpr));
    const hStep = Math.round(rawHoverProgress * 40);
    const bKey = `${bounds.xMin.toPrecision(6)},${bounds.xMax.toPrecision(6)},${bounds.yMin.toPrecision(6)},${bounds.yMax.toPrecision(6)}`;

    if (!cell.dynamic) {
      const key = `plotStatic|${pw}x${ph}|${dpr}|${hStep}|${bKey}|${texLinkKey}|${cell.stack ?? "off"}|${cell.series.length}|${cell.bands.length}|${cell.thresholds.length}|${getIconGeneration()}`;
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
            legendItems: plotLegendItems,
          });
          renderAxis2DHeaderAndLegend(cctx, localRect, cs, localLayout, cell.label, false, playing);
          renderAxis2DScaffold(cctx, localLayout, cs, cell.xlabel, cell.ylabel, cell.grid);
          renderAxis2DThresholdFills(cctx, localLayout.area, bounds, cell.thresholds);
          drawPlotCurvesIntoArea(cctx, cell, cs, localLayout, strokeScale, texLink);
          renderAxis2DThresholdOverlays(cctx, localLayout.area, bounds, cell.thresholds, cs, strokeScale);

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
      ctx.drawImage(cacheEntry.canvas, rect.x - pad, rect.y - pad, pw / dpr, ph / dpr);
      if (cacheEntry.plotMeta) {
        registerAxis2DPanZoomArea(cell.id, cacheEntry.plotMeta.layout.area, panEnabled);
        renderAxis2DPanBadge(ctx, cacheEntry.plotMeta.layout.area, cell.id, cs);
      }
      if (cacheEntry.plotMeta && renderLinkedTexEvalTooltip(ctx, cell, cacheEntry.plotMeta.layout, cs, texLink)) {
        clearStickyHoverTarget(cell.id);
      } else if (eased > 0.01 && pointerWorld && cacheEntry.plotMeta) {
        renderPlotHoverDispatch(ctx, cell, cacheEntry.plotMeta.layout, pointerWorld, cs, eased);
      } else {
        clearStickyHoverTarget(cell.id);
      }
      return;
    }

    const key = `plotDyn|${pw}x${ph}|${dpr}|${hStep}|${playing}|${bKey}|${cell.stack ?? "off"}|${cell.series.length}|${cell.bands.length}|${cell.thresholds.length}`;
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
          legendItems: plotLegendItems,
        });
        renderAxis2DHeaderAndLegend(cctx, localRect, cs, localLayout, cell.label, true, playing);
        renderAxis2DScaffold(cctx, localLayout, cs, cell.xlabel, cell.ylabel, cell.grid);
        renderAxis2DThresholdFills(cctx, localLayout.area, bounds, cell.thresholds);

        const worldArea = {
          x: rect.x + (localLayout.area.x - pad),
          y: rect.y + (localLayout.area.y - pad),
          width: localLayout.area.width,
          height: localLayout.area.height,
        };
        cacheEntry.plotMeta = {
          layout: { ...localLayout, area: worldArea, bounds },
          envYMin: bounds.yMin,
          envYMax: bounds.yMax,
        };
        cacheEntry.key = key;
      }
    }

    ctx.drawImage(cacheEntry.canvas, rect.x - pad, rect.y - pad, pw / dpr, ph / dpr);
    if (cacheEntry.plotMeta) {
      const worldLayout = cacheEntry.plotMeta.layout;
      registerAxis2DPanZoomArea(cell.id, worldLayout.area, panEnabled);
      drawPlotCurvesIntoArea(ctx, cell, cs, worldLayout, strokeScale, texLink);
      renderAxis2DThresholdOverlays(
        ctx,
        worldLayout.area,
        worldLayout.bounds,
        cell.thresholds,
        cs,
        strokeScale,
      );
      renderAxis2DPanBadge(ctx, worldLayout.area, cell.id, cs);
      if (renderLinkedTexEvalTooltip(ctx, cell, worldLayout, cs, texLink)) {
        clearStickyHoverTarget(cell.id);
      } else if (eased > 0.01 && pointerWorld) {
        renderPlotHoverDispatch(ctx, cell, worldLayout, pointerWorld, cs, eased);
      } else {
        clearStickyHoverTarget(cell.id);
      }
    }
    return;
  }

  renderCardSurfaceAndFrame(ctx, rect, cs, rawHoverProgress);
  const layout = computeAxis2DLayout(ctx, rect, cs, bounds, {
    title: cell.label,
    dynamic: cell.dynamic,
    xlabel: cell.xlabel,
    ylabel: cell.ylabel,
    legend: cell.legend,
    xstep: cell.xstep,
    ystep: cell.ystep,
    xmin: cell.xmin,
    ymin: cell.ymin,
    legendItems: plotLegendItems,
  });
  renderAxis2DHeaderAndLegend(ctx, rect, cs, layout, cell.label, cell.dynamic, playing);
  renderAxis2DScaffold(ctx, layout, cs, cell.xlabel, cell.ylabel, cell.grid);
  renderAxis2DThresholdFills(ctx, layout.area, bounds, cell.thresholds);
  drawPlotCurvesIntoArea(ctx, cell, cs, layout, strokeScale, texLink);
  renderAxis2DThresholdOverlays(ctx, layout.area, bounds, cell.thresholds, cs, strokeScale);
  registerAxis2DPanZoomArea(cell.id, layout.area, panEnabled);
  renderAxis2DPanBadge(ctx, layout.area, cell.id, cs);

  if (renderLinkedTexEvalTooltip(ctx, cell, layout, cs, texLink)) {
    clearStickyHoverTarget(cell.id);
  } else if (eased > 0.01 && pointerWorld) {
    renderPlotHoverDispatch(ctx, cell, layout, pointerWorld, cs, eased);
  } else {
    clearStickyHoverTarget(cell.id);
  }
}
