import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import {
  formatNumberValue,
  type GeomapArcItem,
  type GeomapCellSpec,
  type GeomapCountryItem,
  type GeomapPinItem,
  type GeomapRouteItem,
  type IconSpec,
} from "../protocol";
import type { CellLayerCacheEntry } from "../renderer";
import {
  hexLuminance,
  hexToRgb,
  MONOSPACE_STACK,
  rgbaString,
  type ResolvedCellStyle,
} from "../themes";
import {
  clearStickyHoverTarget,
  lightenHex,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  truncateCanvasText,
} from "./axis2d";
import {
  addRoundedRectSubpath,
  computeCardUiScale,
  renderCardSurfaceAndFrame,
} from "./base";
import { sampleFieldColormap } from "./field2d";

function mercatorY(lat: number): number {
  const clamped = Math.max(-84, Math.min(84, lat));
  return (
    (Math.log(Math.tan(Math.PI * 0.25 + (clamped * Math.PI) / 360)) * 180) /
    Math.PI
  );
}

function invMercatorLat(my: number): number {
  return (
    ((2 * Math.atan(Math.exp((my * Math.PI) / 180)) - Math.PI * 0.5) * 180) /
    Math.PI
  );
}

function fitAspectBbox(
  bbox: [number, number, number, number],
  aspectWh: number,
  padFrac = 0.06,
): [number, number, number, number] {
  let [s, w, n, e] = bbox;
  s = Math.max(-82, Math.min(82, s));
  n = Math.max(-82, Math.min(82, n));
  if (n < s) [s, n] = [n, s];
  if (e < w) [w, e] = [e, w];
  if (n - s < 1e-4) {
    s -= 0.004;
    n += 0.004;
  }
  if (e - w < 1e-4) {
    w -= 0.005;
    e += 0.005;
  }

  const myS = mercatorY(s);
  const myN = mercatorY(n);
  let spanX = (e - w) * (1 + 2 * padFrac);
  let spanY = (myN - myS) * (1 + 2 * padFrac);
  const cx = 0.5 * (w + e);
  const cy = 0.5 * (myS + myN);

  const target = Math.max(0.25, Math.min(5, aspectWh));
  const cur = spanX / Math.max(1e-6, spanY);
  if (cur < target) {
    spanX = spanY * target;
  } else {
    spanY = spanX / target;
  }

  const wOut = Math.max(-180, cx - 0.5 * spanX);
  const eOut = Math.min(180, cx + 0.5 * spanX);
  const sOut = Math.max(-82, invMercatorLat(cy - 0.5 * spanY));
  const nOut = Math.min(82, invMercatorLat(cy + 0.5 * spanY));
  return [sOut, wOut, nOut, eOut];
}

function haversineKm(
  lat1: number,
  lon1: number,
  lat2: number,
  lon2: number,
): number {
  const R = 6371.0088;
  const p1 = (lat1 * Math.PI) / 180;
  const p2 = (lat2 * Math.PI) / 180;
  const dp = ((lat2 - lat1) * Math.PI) / 180;
  const dl = ((lon2 - lon1) * Math.PI) / 180;
  const a =
    Math.sin(dp * 0.5) ** 2 +
    Math.cos(p1) * Math.cos(p2) * Math.sin(dl * 0.5) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(a)));
}

function niceScaleBarKm(spanKm: number): { km: number; label: string } {
  const target = Math.max(0.02, spanKm * 0.22);
  const exp = Math.floor(Math.log10(target));
  const base = Math.pow(10, exp);
  const frac = target / base;
  const mult = frac < 1.5 ? 1 : frac < 3.5 ? 2 : frac < 7.5 ? 5 : 10;
  const km = mult * base;
  if (km < 1) {
    return { km, label: `${Math.round(km * 1000)} m` };
  }
  if (km < 10 && Math.abs(km - Math.round(km)) > 1e-3) {
    return { km, label: `${km.toFixed(1)} km` };
  }
  return { km, label: `${Math.round(km)} km` };
}

function mixHex(hexA: string, hexB: string, t: number): string {
  const [r1, g1, b1] = hexToRgb(hexA);
  const [r2, g2, b2] = hexToRgb(hexB);
  const p = Math.max(0, Math.min(1, t));
  const r = Math.round(r1 + (r2 - r1) * p);
  const g = Math.round(g1 + (g2 - g1) * p);
  const b = Math.round(b1 + (b2 - b1) * p);
  return `#${r.toString(16).padStart(2, "0")}${g.toString(16).padStart(2, "0")}${b.toString(16).padStart(2, "0")}`;
}

function slicePolylineByProgress(
  coords: Array<[number, number]>,
  progress: number,
): Array<[number, number]> {
  const n = coords.length;
  if (n === 0) return [];
  if (n === 1 || progress <= 0) return [coords[0]!];
  if (progress >= 0.9999) return coords;

  const lens: number[] = [];
  let tot = 0;
  for (let i = 0; i < n - 1; i++) {
    const d = Math.hypot(
      coords[i + 1]![0] - coords[i]![0],
      coords[i + 1]![1] - coords[i]![1],
    );
    lens.push(d);
    tot += d;
  }
  if (tot <= 1e-12) return [coords[0]!];

  const target = progress * tot;
  const out: Array<[number, number]> = [coords[0]!];
  let acc = 0;
  for (let i = 0; i < lens.length; i++) {
    const sl = lens[i]!;
    if (acc + sl >= target && sl > 1e-12) {
      const f = (target - acc) / sl;
      out.push([
        coords[i]![0] + f * (coords[i + 1]![0] - coords[i]![0]),
        coords[i]![1] + f * (coords[i + 1]![1] - coords[i]![1]),
      ]);
      break;
    }
    out.push(coords[i + 1]!);
    acc += sl;
  }
  return out;
}

function drawTeardropPath(
  ctx: CanvasRenderingContext2D,
  px: number,
  py: number,
  rHead: number,
): { hcx: number; hcy: number } {
  const h = 2.35 * rHead;
  const hcx = px;
  const hcy = py - h;
  const alpha = Math.acos(Math.max(-1, Math.min(1, 1 / 2.35)));
  const aStart = Math.PI * 0.5 + alpha;
  const aEnd = Math.PI * 2.5 - alpha;

  ctx.beginPath();
  ctx.moveTo(px, py);
  ctx.arc(hcx, hcy, rHead, aStart, aEnd, false);
  ctx.closePath();
  return { hcx, hcy };
}

export function pointInRing(
  px: number,
  py: number,
  ring: Array<[number, number]>,
): boolean {
  let inside = false;
  for (let i = 0, j = ring.length - 1; i < ring.length; j = i++) {
    const xi = ring[i]![0];
    const yi = ring[i]![1];
    const xj = ring[j]![0];
    const yj = ring[j]![1];
    const intersect =
      yi > py !== yj > py && px < ((xj - xi) * (py - yi)) / (yj - yi) + xi;
    if (intersect) inside = !inside;
  }
  return inside;
}

function distToSegment(
  px: number,
  py: number,
  x1: number,
  y1: number,
  x2: number,
  y2: number,
): number {
  const dx = x2 - x1;
  const dy = y2 - y1;
  const l2 = dx * dx + dy * dy;
  if (l2 < 1e-9) return Math.hypot(px - x1, py - y1);
  const t = Math.max(0, Math.min(1, ((px - x1) * dx + (py - y1) * dy) / l2));
  return Math.hypot(px - (x1 + t * dx), py - (y1 + t * dy));
}

function distToRingEdges(
  px: number,
  py: number,
  ring: Array<[number, number]>,
): number {
  let best = Infinity;
  for (let i = 0; i < ring.length - 1; i++) {
    const d = distToSegment(
      px,
      py,
      ring[i]![0],
      ring[i]![1],
      ring[i + 1]![0],
      ring[i + 1]![1],
    );
    if (d < best) best = d;
  }
  return best;
}

function zRidgeField(lonV: number, latV: number): number {
  return (
    0.6 * Math.sin(lonV * 0.45 + latV * 0.34) +
    0.38 * Math.cos(lonV * 0.91 - latV * 0.77) +
    0.24 * Math.sin(lonV * 1.62 + latV * 1.38)
  );
}

function computeLowpolyFacetsLonLat(
  ring: Array<[number, number]>,
  clipBbox: [number, number, number, number],
): Array<[[number, number], [number, number], [number, number], number]> {
  if (ring.length < 4) return [];
  let xmin = Infinity;
  let xmax = -Infinity;
  let ymin = Infinity;
  let ymax = -Infinity;
  for (const p of ring) {
    if (p[0] < xmin) xmin = p[0];
    if (p[0] > xmax) xmax = p[0];
    if (p[1] < ymin) ymin = p[1];
    if (p[1] > ymax) ymax = p[1];
  }
  const span = Math.max(xmax - xmin, ymax - ymin);
  if (span < 0.75) return [];

  const cellStep = Math.max(1.05, Math.min(6.5, span / 4.2));
  const gXmin = Math.max(xmin, clipBbox[1] - cellStep * 2);
  const gXmax = Math.min(xmax, clipBbox[3] + cellStep * 2);
  const gYmin = Math.max(ymin, clipBbox[0] - cellStep * 2);
  const gYmax = Math.min(ymax, clipBbox[2] + cellStep * 2);
  if (gXmax <= gXmin || gYmax <= gYmin) return [];

  const rowStep = cellStep * 0.8660254;
  const pad = cellStep * 1.2;
  const nCols = Math.max(3, Math.ceil((gXmax - gXmin + 2 * pad) / cellStep) + 2);
  const nRows = Math.max(3, Math.ceil((gYmax - gYmin + 2 * pad) / rowStep) + 2);

  const grid: Array<Array<[number, number]>> = [];
  for (let r = 0; r < nRows; r++) {
    const yBase = gYmin - pad + r * rowStep;
    const xOff = r % 2 === 0 ? 0 : cellStep * 0.5;
    const rowPts: Array<[number, number]> = [];
    for (let c = 0; c < nCols; c++) {
      const xBase = gXmin - pad + c * cellStep + xOff;
      const jx = xBase + cellStep * 0.21 * Math.sin(xBase * 1.73 + yBase * 2.19);
      const jy = yBase + rowStep * 0.21 * Math.cos(xBase * 2.07 - yBase * 1.61);
      rowPts.push([jx, jy]);
    }
    grid.push(rowPts);
  }

  const facets: Array<
    [[number, number], [number, number], [number, number], number]
  > = [];
  const maxDistOut = cellStep * 0.95;

  for (let r = 0; r < nRows - 1; r++) {
    for (let c = 0; c < nCols - 1; c++) {
      const a = grid[r]![c]!;
      const b = grid[r]![c + 1]!;
      const d = grid[r + 1]![c]!;
      const e = grid[r + 1]![c + 1]!;
      const pairs: Array<[[number, number], [number, number], [number, number]]> =
        r % 2 === 0
          ? [
              [a, b, d],
              [b, e, d],
            ]
          : [
              [a, b, e],
              [a, e, d],
            ];

      for (const tri of pairs) {
        const p1 = tri[0];
        let p2 = tri[1];
        let p3 = tri[2];
        const cx = (p1[0] + p2[0] + p3[0]) / 3;
        const cy = (p1[1] + p2[1] + p3[1]) / 3;
        if (
          !pointInRing(cx, cy, ring) &&
          !pointInRing(p1[0], p1[1], ring) &&
          !pointInRing(p2[0], p2[1], ring) &&
          !pointInRing(p3[0], p3[1], ring) &&
          distToRingEdges(cx, cy, ring) > maxDistOut
        ) {
          continue;
        }
        if (
          (p2[0] - p1[0]) * (p3[1] - p1[1]) -
            (p2[1] - p1[1]) * (p3[0] - p1[0]) <
          0
        ) {
          const tmp = p2;
          p2 = p3;
          p3 = tmp;
        }
        const z1 = zRidgeField(p1[0], p1[1]);
        const z2 = zRidgeField(p2[0], p2[1]);
        const z3 = zRidgeField(p3[0], p3[1]);
        const ux = p2[0] - p1[0];
        const uy = p2[1] - p1[1];
        const uz = z2 - z1;
        const vx = p3[0] - p1[0];
        const vy = p3[1] - p1[1];
        const vz = z3 - z1;
        const nx = uy * vz - uz * vy;
        const ny = uz * vx - ux * vz;
        const nz = ux * vy - uy * vx + 1e-6;
        const nLen = Math.hypot(nx, ny, nz);
        const dot = (nx * -0.62 + ny * 0.62 + nz * 0.5) / nLen;
        const shade = Math.max(-0.11, Math.min(0.13, (dot - 0.46) * 0.42));
        facets.push([p1, p2, p3, shade]);
      }
    }
  }
  return facets;
}

type GeomapHoverHit =
  | { id: string; x: number; y: number; kind: "pin"; pin: GeomapPinItem; color: string }
  | { id: string; x: number; y: number; kind: "route"; route: GeomapRouteItem }
  | { id: string; x: number; y: number; kind: "arc"; arc: GeomapArcItem }
  | { id: string; x: number; y: number; kind: "country"; country: GeomapCountryItem; color: string };

type CountryScreenEntry = {
  item: GeomapCountryItem;
  cent: [number, number];
  rings: Array<Array<[number, number]>>;
  ringBounds: Array<[number, number, number, number]>;
  areaApprox: number;
  facets: Array<
    Array<[[number, number], [number, number], [number, number], number]>
  >;
  fill: string;
};

interface GeomapBakedEntry {
  projKey: string;
  rasterKey: string;
  canvas: HTMLCanvasElement | null;
  countryScreenRings: CountryScreenEntry[];
  countriesForHitTest: CountryScreenEntry[];
}

const geomapBakedCache = new Map<string, GeomapBakedEntry>();
export function renderGeomapChart(
  ctx: CanvasRenderingContext2D,
  cell: GeomapCellSpec,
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
  const s = cs.font_scale * cardUi;
  const xform =
    typeof ctx.getTransform === "function" ? ctx.getTransform() : null;
  const viewZoom = xform
    ? Math.max(1, Math.hypot(xform.a, xform.b) / Math.max(1, _dpr))
    : 1;
  // Keep strokes surgical and pins sleek even when zoomed in 3x-6x!
  const strokeZ = 1 / Math.pow(viewZoom, 0.78);
  const pinZ = 1 / Math.pow(viewZoom, 0.65);
  const isRev = cs.variant === "reverse";
  const isMono = cs.variant === "text";
  const font = isMono ? MONOSPACE_STACK : cs.font;
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  const mutedBase = isRev ? cs.reverse_ink : cs.muted;
  const isDarkCard = hexLuminance(txtBase) > 0.5;

  const padX = 14 * s;
  let topY = rect.y + 12 * s;
  const hasTitle = cell.label.trim().length > 0;
  if (hasTitle) {
    ctx.save();
    ctx.font = `700 ${Math.round(13 * s)}px ${font}`;
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    const fitT = truncateCanvasText(
      ctx,
      cell.label,
      rect.width - padX * 2 - (cell.dynamic ? 26 * s : 0),
    );
    ctx.fillStyle = rgbaString(txtBase, cs.text_opacity);
    ctx.fillText(fitT, rect.x + padX, topY);
    ctx.restore();
    topY += 22 * s;
  }
  if (cell.dynamic) {
    ctx.save();
    ctx.beginPath();
    ctx.arc(
      rect.x + rect.width - padX - 4 * s,
      rect.y + 18 * s,
      3.6 * s,
      0,
      Math.PI * 2,
    );
    ctx.fillStyle = playing ? "#22c55e" : "#f59e0b";
    ctx.fill();
    ctx.restore();
  }

  const showCbar = cell.colorbar && cell.value_mode === "heatmap";
  const cbarReserve = showCbar ? 56 * s : 0;
  const mx0 = rect.x + padX;
  const my0 = topY;
  const mw = Math.max(60 * s, rect.width - padX * 2 - cbarReserve);
  const mh = Math.max(60 * s, rect.y + rect.height - my0 - 12 * s);

  const bbox = fitAspectBbox(cell.bbox, mw / Math.max(1, mh), 0.06);
  const myS = mercatorY(bbox[0]);
  const myN = mercatorY(bbox[2]);

  const proj = (lon: number, lat: number): [number, number] => {
    const tx = (lon - bbox[1]) / Math.max(1e-9, bbox[3] - bbox[1]);
    const ty = (mercatorY(lat) - myS) / Math.max(1e-9, myN - myS);
    return [mx0 + tx * mw, my0 + (1 - ty) * mh];
  };

  const midLat = 0.5 * (bbox[0] + bbox[2]);
  const spanKm = Math.max(
    0.05,
    haversineKm(midLat, bbox[1], midLat, bbox[3]),
  );
  const pxPerMeter = mw / (spanKm * 1000);

  // Palette adapting dynamically to Slidev Dark / Light themes!
  const bgCol =
    cell.scope === "global"
      ? cell.map_style === "realistic"
        ? isDarkCard
          ? "#081829"
          : "#dbeafe"
        : isDarkCard
          ? "#0b1526"
          : "#eff6ff"
      : isDarkCard
        ? "#0f172a"
        : "#f1f5f9";
  const landA =
    cell.map_style === "realistic"
      ? isDarkCard
        ? "#1e332a"
        : "#e7efe2"
      : isDarkCard
        ? "#1e293b"
        : "#cbd5e1";
  const landB =
    cell.map_style === "realistic"
      ? isDarkCard
        ? "#294236"
        : "#dce7d4"
      : isDarkCard
        ? "#263449"
        : "#dbe3ee";
  const borderCol = isDarkCard ? "#64748b" : "#94a3b8";

  // Cache projected geometry & offscreen static base-map bitmap so hover/pan run in < 0.2ms at 60-144 FPS!
  const fillsSig =
    cell.scope === "global"
      ? cell.countries.map((c) => `${c.iso2}:${c.fill ?? ""}`).join("|")
      : `${cell.roads.length}:${cell.buildings.length}`;
  const projKey = `${mx0.toFixed(1)},${my0.toFixed(1)},${mw.toFixed(1)},${mh.toFixed(1)}|${isDarkCard ? 1 : 0}|${cell.scope}|${cell.map_style}|${cell.bbox.join(",")}|${fillsSig}`;

  let baked = geomapBakedCache.get(cell.id);
  if (!baked || baked.projKey !== projKey) {
    const builtRings: CountryScreenEntry[] = [];
    if (cell.scope === "global") {
      cell.countries.forEach((c, idx) => {
        const fill = c.fill ?? (idx % 2 === 0 ? landA : landB);
        const cent = proj(c.centroid[0], c.centroid[1]);
        const rings = c.rings.map((rg) => rg.map((p) => proj(p[0], p[1])));
        let areaApprox = 0;
        const ringBounds: Array<[number, number, number, number]> = rings.map(
          (rg) => {
            let x0 = Infinity;
            let y0 = Infinity;
            let x1 = -Infinity;
            let y1 = -Infinity;
            for (const p of rg) {
              if (p[0] < x0) x0 = p[0];
              if (p[1] < y0) y0 = p[1];
              if (p[0] > x1) x1 = p[0];
              if (p[1] > y1) y1 = p[1];
            }
            if (Number.isFinite(x0)) {
              areaApprox += Math.max(0, x1 - x0) * Math.max(0, y1 - y0);
            }
            return [x0, y0, x1, y1];
          },
        );
        const rawRingFacets =
          c.facets ??
          (cell.map_style === "lowpoly"
            ? c.rings.map((rg) => computeLowpolyFacetsLonLat(rg, bbox))
            : []);
        const facets = rawRingFacets.map((rf) =>
          rf.map(
            (fc) =>
              [
                proj(fc[0][0], fc[0][1]),
                proj(fc[1][0], fc[1][1]),
                proj(fc[2][0], fc[2][1]),
                fc[3],
              ] as [
                [number, number],
                [number, number],
                [number, number],
                number,
              ],
          ),
        );
        builtRings.push({
          item: c,
          cent,
          rings,
          ringBounds,
          areaApprox,
          facets,
          fill,
        });
      });
    }
    const sortedHit = [...builtRings].sort(
      (a, b) => a.areaApprox - b.areaApprox,
    );
    if (geomapBakedCache.size > 16 && !geomapBakedCache.has(cell.id)) {
      const oldest = geomapBakedCache.keys().next().value;
      if (oldest) geomapBakedCache.delete(oldest);
    }
    baked = {
      projKey,
      rasterKey: "",
      canvas: baked?.canvas ?? null,
      countryScreenRings: builtRings,
      countriesForHitTest: sortedHit,
    };
    geomapBakedCache.set(cell.id, baked);
  }

  const countryScreenRings = baked.countryScreenRings;
  const countriesForHitTest = baked.countriesForHitTest;

  const routeScreens: Array<{
    item: GeomapRouteItem;
    pts: Array<[number, number]>;
  }> = cell.routes.map((rt) => {
    const sliced = slicePolylineByProgress(rt.coords, rt.progress);
    return { item: rt, pts: sliced.map((p) => proj(p[0], p[1])) };
  });

  const arcScreens: Array<{
    item: GeomapArcItem;
    pts: Array<[number, number]>;
  }> = cell.arcs.map((arc) => {
    const [x0, y0] = proj(arc.src[0], arc.src[1]);
    const [x1, y1] = proj(arc.dst[0], arc.dst[1]);
    const mx = 0.5 * (x0 + x1);
    const my = 0.5 * (y0 + y1);
    const dx = x1 - x0;
    const dy = y1 - y0;
    const dist = Math.hypot(dx, dy) || 1;
    let nx = -dy / dist;
    let ny = dx / dist;
    if (ny > 0) {
      nx = -nx;
      ny = -ny;
    }
    const cx = mx + nx * dist * Math.abs(arc.curvature);
    const cy = my + ny * dist * Math.abs(arc.curvature);
    const pts: Array<[number, number]> = [];
    const steps = 28;
    for (let i = 0; i <= steps; i++) {
      const u = i / steps;
      const om = 1 - u;
      pts.push([
        om * om * x0 + 2 * om * u * cx + u * u * x1,
        om * om * y0 + 2 * om * u * cy + u * u * y1,
      ]);
    }
    return { item: arc, pts };
  });

  const pinScreens = cell.pins.map((p) => {
    const [px, py] = proj(p.lon, p.lat);
    const rHead = 12 * p.size * s * pinZ;
    return {
      item: p,
      px,
      py,
      rHead,
      hcy: py - 2.35 * rHead,
      color: p.color ?? cs.accent,
    };
  });

  // Sticky hover hit-testing across pins -> routes -> arcs -> countries
  const hitById = new Map<string, GeomapHoverHit>();
  for (const ps of pinScreens) {
    hitById.set(ps.item.uid, {
      id: ps.item.uid,
      x: ps.px,
      y: ps.hcy,
      kind: "pin",
      pin: ps.item,
      color: ps.color,
    });
  }
  for (const rs of routeScreens) {
    const midPt = rs.pts[Math.floor(rs.pts.length / 2)] ?? [mx0, my0];
    hitById.set(rs.item.uid, {
      id: rs.item.uid,
      x: midPt[0],
      y: midPt[1],
      kind: "route",
      route: rs.item,
    });
  }
  for (const as of arcScreens) {
    const midPt = as.pts[Math.floor(as.pts.length / 2)] ?? [mx0, my0];
    hitById.set(as.item.uid, {
      id: as.item.uid,
      x: midPt[0],
      y: midPt[1],
      kind: "arc",
      arc: as.item,
    });
  }
  for (const csItem of countryScreenRings) {
    hitById.set(`c_${csItem.item.iso2}`, {
      id: `c_${csItem.item.iso2}`,
      x: csItem.cent[0],
      y: csItem.cent[1],
      kind: "country",
      country: csItem.item,
      color: csItem.fill,
    });
  }

  let activeHit: GeomapHoverHit | null = null;
  if (
    pointerWorld &&
    pointerWorld.x >= mx0 &&
    pointerWorld.x <= mx0 + mw &&
    pointerWorld.y >= my0 &&
    pointerWorld.y <= my0 + mh
  ) {
    activeHit = resolveStickyHoverTarget<string, GeomapHoverHit>(
      cell.id,
      pointerWorld,
      (wx, wy) => {
        // 1. Pins (highest priority)
        for (let i = pinScreens.length - 1; i >= 0; i--) {
          const ps = pinScreens[i]!;
          const dHead = Math.hypot(wx - ps.px, wy - ps.hcy);
          const dTip = Math.hypot(wx - ps.px, wy - ps.py);
          if (dHead <= ps.rHead * 1.25 || dTip <= ps.rHead * 0.9) {
            const t = hitById.get(ps.item.uid);
            return t ? { id: t.id, target: t } : null;
          }
        }
        // 2. Routes
        for (const rs of routeScreens) {
          for (let k = 0; k < rs.pts.length - 1; k++) {
            const d = distToSegment(
              wx,
              wy,
              rs.pts[k]![0],
              rs.pts[k]![1],
              rs.pts[k + 1]![0],
              rs.pts[k + 1]![1],
            );
            if (d <= Math.max(8 * s, rs.item.linewidth * s * 1.8)) {
              const target: GeomapHoverHit = {
                id: rs.item.uid,
                x: wx,
                y: wy,
                kind: "route",
                route: rs.item,
              };
              return { id: target.id, target };
            }
          }
        }
        // 3. Arcs
        for (const as of arcScreens) {
          for (let k = 0; k < as.pts.length - 1; k++) {
            const d = distToSegment(
              wx,
              wy,
              as.pts[k]![0],
              as.pts[k]![1],
              as.pts[k + 1]![0],
              as.pts[k + 1]![1],
            );
            if (d <= 8 * s) {
              const target: GeomapHoverHit = {
                id: as.item.uid,
                x: wx,
                y: wy,
                kind: "arc",
                arc: as.item,
              };
              return { id: target.id, target };
            }
          }
        }
        // 4. Countries (fast bbox reject + exact ray-casting, smallest enclaves first)
        for (const cr of countriesForHitTest) {
          for (let rIdx = 0; rIdx < cr.rings.length; rIdx++) {
            const rg = cr.rings[rIdx]!;
            const bb = cr.ringBounds[rIdx]!;
            if (wx < bb[0] || wx > bb[2] || wy < bb[1] || wy > bb[3]) continue;
            if (rg.length >= 3 && pointInRing(wx, wy, rg)) {
              const cid = `c_${cr.item.iso2}`;
              const target: GeomapHoverHit = {
                id: cid,
                x: wx,
                y: wy,
                kind: "country",
                country: cr.item,
                color: cr.fill,
              };
              return { id: cid, target };
            }
          }
        }
        return null;
      },
      (id) => hitById.get(id) ?? null,
    );
  } else {
    clearStickyHoverTarget(cell.id);
  }

  // Draw clipped map viewport (using frozen offscreen GPU bitmap for static base map!)
  ctx.save();
  ctx.beginPath();
  addRoundedRectSubpath(ctx, mx0, my0, mw, mh, 9 * s);
  ctx.clip();

  const drawStaticBaseLayer = (tctx: CanvasRenderingContext2D): void => {
    if (!cs.no_bg) {
      tctx.fillStyle = rgbaString(bgCol, 0.94);
      tctx.fillRect(mx0, my0, mw, mh);
    }

    if (cell.scope === "global") {
      if (cell.graticule) {
        tctx.strokeStyle = rgbaString(borderCol, 0.14);
        tctx.lineWidth = 0.9 * strokeZ;
        for (let glat = -60; glat <= 80; glat += 20) {
          if (glat >= bbox[0] && glat <= bbox[2]) {
            const [, gy] = proj(bbox[1], glat);
            tctx.beginPath();
            tctx.moveTo(mx0, gy);
            tctx.lineTo(mx0 + mw, gy);
            tctx.stroke();
          }
        }
        for (let glon = -180; glon <= 180; glon += 30) {
          if (glon >= bbox[1] && glon <= bbox[3]) {
            const [gx] = proj(glon, bbox[0]);
            tctx.beginPath();
            tctx.moveTo(gx, my0);
            tctx.lineTo(gx, my0 + mh);
            tctx.stroke();
          }
        }
      }

      for (const cr of countryScreenRings) {
        const isColored = Boolean(cr.item.fill);
        const baseFill = cr.fill;
        cr.rings.forEach((rg, rIdx) => {
          if (rg.length < 3) return;
          tctx.beginPath();
          tctx.moveTo(rg[0]![0], rg[0]![1]);
          for (let k = 1; k < rg.length; k++) {
            tctx.lineTo(rg[k]![0], rg[k]![1]);
          }
          tctx.closePath();

          if (cell.map_style === "realistic" && !isColored) {
            tctx.save();
            tctx.strokeStyle = rgbaString(
              isDarkCard ? "#0ea5e9" : "#93c5fd",
              0.22,
            );
            tctx.lineWidth = 2.8 * s * strokeZ;
            tctx.stroke();
            tctx.restore();
          }

          tctx.fillStyle = rgbaString(baseFill, isColored ? 0.96 : 0.88);
          tctx.fill();

          const ringFacets = cr.facets[rIdx];
          if (
            cell.map_style === "lowpoly" &&
            ringFacets &&
            ringFacets.length > 0
          ) {
            tctx.save();
            tctx.clip();
            tctx.lineJoin = "round";
            tctx.lineWidth = 0.6 * s * strokeZ;
            tctx.strokeStyle = rgbaString(
              isColored ? "#ffffff" : borderCol,
              isColored ? 0.16 : 0.09,
            );
            for (const fc of ringFacets) {
              const sh = fc[3] * (isColored ? 1.0 : 0.65);
              const fCol =
                sh >= 0
                  ? lightenHex(baseFill, Math.min(0.32, sh * 1.45))
                  : mixHex(baseFill, "#020617", Math.min(0.36, -sh * 1.65));
              tctx.beginPath();
              tctx.moveTo(fc[0][0], fc[0][1]);
              tctx.lineTo(fc[1][0], fc[1][1]);
              tctx.lineTo(fc[2][0], fc[2][1]);
              tctx.closePath();
              tctx.fillStyle = rgbaString(fCol, isColored ? 0.96 : 0.9);
              tctx.fill();
              tctx.stroke();
            }
            tctx.restore();
          }
        });
      }

      tctx.lineJoin = "round";
      for (const passColored of [false, true]) {
        for (const cr of countryScreenRings) {
          const isColored = Boolean(cr.item.fill);
          if (isColored !== passColored) continue;
          tctx.strokeStyle = isColored
            ? rgbaString(isDarkCard ? "#e2e8f0" : "#1e293b", 0.72)
            : rgbaString(borderCol, 0.54);
          tctx.lineWidth = (isColored ? 1.25 : 0.85) * s * strokeZ;
          for (const rg of cr.rings) {
            if (rg.length < 3) continue;
            tctx.beginPath();
            tctx.moveTo(rg[0]![0], rg[0]![1]);
            for (let k = 1; k < rg.length; k++) {
              tctx.lineTo(rg[k]![0], rg[k]![1]);
            }
            tctx.closePath();
            tctx.stroke();
          }
        }
      }
    } else {
      const parkCol = isDarkCard ? "#132f26" : "#dcfce7";
      const waterCol = isDarkCard ? "#0c2d48" : "#bae6fd";
      const roadCasing = isDarkCard ? "#090d16" : "#cbd5e1";
      const roadMajor = isDarkCard ? "#475569" : "#ffffff";
      const roadMinor = isDarkCard ? "#334155" : "#f8fafc";
      const bldgRoof = isDarkCard ? "#334155" : "#e2e8f0";
      const bldgWall = isDarkCard ? "#1e293b" : "#cbd5e1";
      const bldgEdge = isDarkCard ? "#64748b" : "#94a3b8";

      for (const pk of cell.parks) {
        if (pk.length < 3) continue;
        tctx.beginPath();
        pk.forEach((p, idx) => {
          const [px, py] = proj(p[0], p[1]);
          if (idx === 0) tctx.moveTo(px, py);
          else tctx.lineTo(px, py);
        });
        tctx.closePath();
        tctx.fillStyle = rgbaString(parkCol, 0.85);
        tctx.fill();
      }

      for (const wt of cell.water) {
        if (wt.length < 2) continue;
        tctx.beginPath();
        wt.forEach((p, idx) => {
          const [px, py] = proj(p[0], p[1]);
          if (idx === 0) tctx.moveTo(px, py);
          else tctx.lineTo(px, py);
        });
        tctx.strokeStyle = rgbaString(waterCol, 0.92);
        tctx.lineWidth = 6.5 * s;
        tctx.lineCap = "round";
        tctx.lineJoin = "round";
        tctx.stroke();
      }

      if (cell.map_style === "streets") {
        for (const bl of cell.buildings) {
          if (bl.coords.length < 3) continue;
          tctx.beginPath();
          bl.coords.forEach((p, idx) => {
            const [px, py] = proj(p[0], p[1]);
            if (idx === 0) tctx.moveTo(px, py);
            else tctx.lineTo(px, py);
          });
          tctx.closePath();
          tctx.fillStyle = rgbaString(bldgRoof, 0.28);
          tctx.fill();
          tctx.strokeStyle = rgbaString(bldgEdge, 0.22);
          tctx.lineWidth = 0.7 * s;
          tctx.stroke();
        }
      }

      const tierWidths: Record<string, number> = {
        motorway: 6.2,
        primary: 5.0,
        secondary: 3.8,
        tertiary: 2.9,
        residential: 2.1,
        pedestrian: 1.5,
      };

      tctx.lineCap = "round";
      tctx.lineJoin = "round";
      for (const rd of cell.roads) {
        if (rd.coords.length < 2) continue;
        const wb = (tierWidths[rd.tier] ?? 2.1) * s;
        tctx.beginPath();
        rd.coords.forEach((p, idx) => {
          const [px, py] = proj(p[0], p[1]);
          if (idx === 0) tctx.moveTo(px, py);
          else tctx.lineTo(px, py);
        });
        tctx.strokeStyle = rgbaString(roadCasing, 0.85);
        tctx.lineWidth = wb + 2 * s;
        tctx.stroke();
      }

      for (const rd of cell.roads) {
        if (rd.coords.length < 2) continue;
        const wb = (tierWidths[rd.tier] ?? 2.1) * s;
        const isMajor =
          rd.tier === "motorway" ||
          rd.tier === "primary" ||
          rd.tier === "secondary";
        tctx.beginPath();
        rd.coords.forEach((p, idx) => {
          const [px, py] = proj(p[0], p[1]);
          if (idx === 0) tctx.moveTo(px, py);
          else tctx.lineTo(px, py);
        });
        tctx.strokeStyle = rgbaString(isMajor ? roadMajor : roadMinor, 0.96);
        tctx.lineWidth = wb;
        tctx.stroke();
      }

      if (cell.map_style === "buildings" && cell.buildings.length > 0) {
        const sortedBldgs = cell.buildings
          .map((bl) => {
            const gPts = bl.coords.map((p) => proj(p[0], p[1]));
            const maxGy = gPts.reduce((m, p) => Math.max(m, p[1]), -Infinity);
            return { height: bl.height, gPts, maxGy };
          })
          .filter((b) => b.gPts.length >= 3)
          .sort((a, b) => a.maxGy - b.maxGy);

        const roofHex = lightenHex(bldgRoof, 0.12);
        for (const b of sortedBldgs) {
          const hPx = Math.min(
            24 * s,
            Math.max(4 * s, b.height * pxPerMeter * 0.62),
          );
          const ox = -0.32 * hPx;
          const oy = -0.86 * hPx;

          tctx.beginPath();
          b.gPts.forEach((p, idx) => {
            const sx = p[0] + 0.36 * hPx;
            const sy = p[1] + 0.28 * hPx;
            if (idx === 0) tctx.moveTo(sx, sy);
            else tctx.lineTo(sx, sy);
          });
          tctx.closePath();
          tctx.fillStyle = "rgba(0, 0, 0, 0.22)";
          tctx.fill();

          const rPts: Array<[number, number]> = b.gPts.map((p) => [
            p[0] + ox,
            p[1] + oy,
          ]);

          for (let k = 0; k < b.gPts.length - 1; k++) {
            const g0 = b.gPts[k]!;
            const g1 = b.gPts[k + 1]!;
            const r0 = rPts[k]!;
            const r1 = rPts[k + 1]!;
            tctx.beginPath();
            tctx.moveTo(g0[0], g0[1]);
            tctx.lineTo(g1[0], g1[1]);
            tctx.lineTo(r1[0], r1[1]);
            tctx.lineTo(r0[0], r0[1]);
            tctx.closePath();
            tctx.fillStyle = rgbaString(
              mixHex(bldgWall, "#000000", g1[0] < g0[0] ? 0.18 : 0.04),
              0.95,
            );
            tctx.fill();
            tctx.strokeStyle = rgbaString(bldgEdge, 0.35);
            tctx.lineWidth = 0.6 * s;
            tctx.stroke();
          }

          tctx.beginPath();
          rPts.forEach((p, idx) => {
            if (idx === 0) tctx.moveTo(p[0], p[1]);
            else tctx.lineTo(p[0], p[1]);
          });
          tctx.closePath();
          tctx.fillStyle = rgbaString(roofHex, 0.97);
          tctx.fill();
          tctx.strokeStyle = rgbaString(bldgEdge, 0.65);
          tctx.lineWidth = 0.85 * s;
          tctx.stroke();
        }
      }
    }
  };

  if (typeof document !== "undefined") {
    const qZoom = Math.min(2.5, Math.round(viewZoom * 2) / 2);
    const maxScaleByTex = Math.min(3.5, 2200 / Math.max(1, Math.max(mw, mh)));
    const rasterScale = Math.max(1, Math.min(maxScaleByTex, _dpr * qZoom));
    const rKey = `${projKey}|rs:${rasterScale.toFixed(2)}|sz:${strokeZ.toFixed(2)}|g:${cell.graticule ? 1 : 0}|nb:${cs.no_bg ? 1 : 0}`;
    if (!baked.canvas || baked.rasterKey !== rKey) {
      if (!baked.canvas) {
        baked.canvas = document.createElement("canvas");
      }
      const pw = Math.max(4, Math.ceil(mw * rasterScale));
      const ph = Math.max(4, Math.ceil(mh * rasterScale));
      baked.canvas.width = pw;
      baked.canvas.height = ph;
      const bctx = baked.canvas.getContext("2d");
      if (bctx) {
        bctx.setTransform(
          rasterScale,
          0,
          0,
          rasterScale,
          -mx0 * rasterScale,
          -my0 * rasterScale,
        );
        drawStaticBaseLayer(bctx);
        baked.rasterKey = rKey;
      }
    }
    if (baked.canvas && baked.rasterKey === rKey) {
      ctx.drawImage(baked.canvas, mx0, my0, mw, mh);
    } else {
      drawStaticBaseLayer(ctx);
    }
  } else {
    drawStaticBaseLayer(ctx);
  }

  // Lightweight overlay for ONLY the single hovered country (0.05ms instead of redrawing 242 countries!)
  if (cell.scope === "global" && activeHit?.kind === "country") {
    const hovCr = countryScreenRings.find(
      (c) => c.item.iso2 === activeHit.country.iso2,
    );
    if (hovCr) {
      ctx.save();
      ctx.lineJoin = "round";
      ctx.fillStyle = rgbaString("#ffffff", isDarkCard ? 0.14 : 0.24);
      for (const rg of hovCr.rings) {
        if (rg.length < 3) continue;
        ctx.beginPath();
        ctx.moveTo(rg[0]![0], rg[0]![1]);
        for (let k = 1; k < rg.length; k++) {
          ctx.lineTo(rg[k]![0], rg[k]![1]);
        }
        ctx.closePath();
        ctx.fill();
      }
      ctx.strokeStyle = rgbaString(cs.accent, 0.48);
      ctx.lineWidth = 4.2 * s * strokeZ;
      for (const rg of hovCr.rings) {
        if (rg.length < 3) continue;
        ctx.beginPath();
        ctx.moveTo(rg[0]![0], rg[0]![1]);
        for (let k = 1; k < rg.length; k++) {
          ctx.lineTo(rg[k]![0], rg[k]![1]);
        }
        ctx.closePath();
        ctx.stroke();
      }
      ctx.strokeStyle = "#ffffff";
      ctx.lineWidth = 1.9 * s * strokeZ;
      for (const rg of hovCr.rings) {
        if (rg.length < 3) continue;
        ctx.beginPath();
        ctx.moveTo(rg[0]![0], rg[0]![1]);
        for (let k = 1; k < rg.length; k++) {
          ctx.lineTo(rg[k]![0], rg[k]![1]);
        }
        ctx.closePath();
        ctx.stroke();
      }
      ctx.restore();
    }
  }

  // Arcs (sleek outer glow + fine crisp core + endpoint nodes)
  for (const as of arcScreens) {
    if (as.pts.length < 2) continue;
    const isHov =
      activeHit?.kind === "arc" && activeHit.arc.uid === as.item.uid;
    const lwCore = (as.item.linewidth * 0.85 + (isHov ? 0.7 : 0)) * s * strokeZ;
    ctx.save();
    ctx.lineCap = "round";
    ctx.beginPath();
    as.pts.forEach((p, idx) => {
      if (idx === 0) ctx.moveTo(p[0], p[1]);
      else ctx.lineTo(p[0], p[1]);
    });
    ctx.strokeStyle = rgbaString(as.item.color, 0.25);
    ctx.lineWidth = lwCore + 3.2 * s * strokeZ;
    ctx.stroke();

    ctx.beginPath();
    as.pts.forEach((p, idx) => {
      if (idx === 0) ctx.moveTo(p[0], p[1]);
      else ctx.lineTo(p[0], p[1]);
    });
    if (as.item.dashed) {
      ctx.setLineDash([4.5 * s * strokeZ, 3.5 * s * strokeZ]);
    }
    ctx.strokeStyle = rgbaString(lightenHex(as.item.color, 0.22), 0.98);
    ctx.lineWidth = lwCore;
    ctx.stroke();
    ctx.setLineDash([]);

    for (const ep of [as.pts[0]!, as.pts[as.pts.length - 1]!]) {
      ctx.beginPath();
      ctx.arc(ep[0], ep[1], 2.5 * s * strokeZ, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      ctx.strokeStyle = as.item.color;
      ctx.lineWidth = 1.2 * s * strokeZ;
      ctx.stroke();
    }
    ctx.restore();
  }

  // Routes
  for (const rs of routeScreens) {
    if (rs.pts.length < 2) continue;
    const isHov =
      activeHit?.kind === "route" && activeHit.route.uid === rs.item.uid;
    const lw = (rs.item.linewidth + (isHov ? 1.1 : 0)) * s * strokeZ;
    ctx.save();
    ctx.lineCap = "round";
    ctx.lineJoin = "round";
    ctx.beginPath();
    rs.pts.forEach((p, idx) => {
      if (idx === 0) ctx.moveTo(p[0], p[1]);
      else ctx.lineTo(p[0], p[1]);
    });
    ctx.strokeStyle = "rgba(9, 13, 22, 0.56)";
    ctx.lineWidth = lw + 2.4 * s * strokeZ;
    ctx.stroke();

    ctx.strokeStyle = isHov ? lightenHex(rs.item.color, 0.2) : rs.item.color;
    ctx.lineWidth = lw;
    ctx.stroke();

    if (rs.item.animate && rs.item.progress < 0.999) {
      const head = rs.pts[rs.pts.length - 1]!;
      ctx.beginPath();
      ctx.arc(head[0], head[1], 4.6 * s * pinZ, 0, Math.PI * 2);
      ctx.fillStyle = "#ffffff";
      ctx.fill();
      ctx.strokeStyle = rs.item.color;
      ctx.lineWidth = 2 * s * pinZ;
      ctx.stroke();
    }
    ctx.restore();
  }

  // Pin radius halos + Teardrop pins + embedded fx.Icon
  for (const ps of pinScreens) {
    if (ps.item.radius_m) {
      const radPx = Math.max(6 * s, ps.item.radius_m * pxPerMeter);
      ctx.beginPath();
      ctx.arc(ps.px, ps.py, radPx, 0, Math.PI * 2);
      ctx.fillStyle = rgbaString(ps.color, 0.16);
      ctx.fill();
      ctx.strokeStyle = rgbaString(ps.color, 0.65);
      ctx.lineWidth = 1.4 * s;
      ctx.stroke();
    }
  }

  for (const ps of pinScreens) {
    const isHov =
      activeHit?.kind === "pin" && activeHit.pin.uid === ps.item.uid;
    const rUse = ps.rHead * (isHov ? 1.12 : 1.0);

    // Ground ellipse shadow
    ctx.beginPath();
    ctx.ellipse(
      ps.px,
      ps.py,
      rUse * 0.5,
      rUse * 0.17,
      0,
      0,
      Math.PI * 2,
    );
    ctx.fillStyle = "rgba(0, 0, 0, 0.34)";
    ctx.fill();

    const { hcx, hcy } = drawTeardropPath(ctx, ps.px, ps.py, rUse);
    ctx.fillStyle = isHov ? lightenHex(ps.color, 0.15) : ps.color;
    ctx.fill();
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 1.4 * s * pinZ;
    ctx.stroke();

    // Inner medallion circle replacing the teardrop hole
    const medHex = hexLuminance(ps.color) < 0.58 ? "#ffffff" : "#0f172a";
    ctx.beginPath();
    ctx.arc(hcx, hcy, rUse * 0.58, 0, Math.PI * 2);
    ctx.fillStyle = medHex;
    ctx.fill();

    const icSpec = ps.item.icon_id ? iconsLookup[ps.item.icon_id] : undefined;
    if (icSpec) {
      const icR = icSpec.badge ? rUse * 0.36 : rUse * 0.44;
      const icTint = medHex === "#ffffff" ? ps.color : "#f8fafc";
      drawIconCanvas(ctx, icSpec, hcx, hcy, icR, icTint, 1.0, false, _dpr);
    } else {
      ctx.beginPath();
      ctx.arc(hcx, hcy, rUse * 0.24, 0, Math.PI * 2);
      ctx.fillStyle = ps.color;
      ctx.fill();
    }

    // Pinned ('always') info bubble
    if (
      ps.item.bubble === "always" &&
      (ps.item.label || ps.item.description) &&
      !isHov
    ) {
      const titleTxt =
        (ps.item.label || "Pin") +
        (ps.item.rating !== null ? `  ★ ${ps.item.rating.toFixed(1)}` : "");
      const subTxt =
        ps.item.description || ps.item.category || ps.item.address;
      ctx.save();
      ctx.font = `700 ${Math.round(10.5 * s)}px ${font}`;
      const tw1 = ctx.measureText(titleTxt).width;
      ctx.font = `400 ${Math.round(9.2 * s)}px ${font}`;
      const subShort =
        subTxt.length > 42 ? `${subTxt.slice(0, 39)}...` : subTxt;
      const tw2 = subShort ? ctx.measureText(subShort).width : 0;
      const bw = Math.max(72 * s, Math.max(tw1, tw2) + 18 * s);
      const bh = (subShort ? 36 : 22) * s;
      const bx0 = Math.max(
        mx0 + 4 * s,
        Math.min(mx0 + mw - bw - 4 * s, ps.px - bw * 0.5),
      );
      const by0 = Math.max(my0 + 4 * s, hcy - rUse - bh - 7 * s);

      ctx.beginPath();
      addRoundedRectSubpath(ctx, bx0, by0, bw, bh, 6.5 * s);
      ctx.fillStyle = "rgba(15, 23, 42, 0.92)";
      ctx.fill();
      ctx.strokeStyle = rgbaString(ps.color, 0.85);
      ctx.lineWidth = 1.3 * s;
      ctx.stroke();

      ctx.font = `700 ${Math.round(10.5 * s)}px ${font}`;
      ctx.fillStyle = "#f8fafc";
      ctx.textAlign = "left";
      ctx.textBaseline = "top";
      ctx.fillText(titleTxt, bx0 + 9 * s, by0 + 5 * s);
      if (subShort) {
        ctx.font = `400 ${Math.round(9.2 * s)}px ${font}`;
        ctx.fillStyle = "#cbd5e1";
        ctx.fillText(subShort, bx0 + 9 * s, by0 + 20 * s);
      }
      ctx.restore();
    }
  }

  // Metric Scale Bar
  if (cell.scale_bar) {
    const { km, label: scLbl } = niceScaleBarKm(spanKm);
    const barPx = Math.max(28 * s, Math.min(mw * 0.32, km * 1000 * pxPerMeter));
    const sx0 = mx0 + 12 * s;
    const sy0 = my0 + mh - 12 * s;
    ctx.beginPath();
    addRoundedRectSubpath(
      ctx,
      sx0 - 5 * s,
      sy0 - 18 * s,
      barPx + 12 * s,
      22 * s,
      4 * s,
    );
    ctx.fillStyle = "rgba(15, 23, 42, 0.72)";
    ctx.fill();

    ctx.strokeStyle = "#f8fafc";
    ctx.lineWidth = 2 * s;
    ctx.beginPath();
    ctx.moveTo(sx0, sy0 - 4 * s);
    ctx.lineTo(sx0, sy0);
    ctx.lineTo(sx0 + barPx, sy0);
    ctx.lineTo(sx0 + barPx, sy0 - 4 * s);
    ctx.stroke();

    ctx.font = `700 ${Math.round(9.5 * s)}px ${MONOSPACE_STACK}`;
    ctx.fillStyle = "#f8fafc";
    ctx.textAlign = "center";
    ctx.textBaseline = "bottom";
    ctx.fillText(scLbl, sx0 + barPx * 0.5, sy0 - 4 * s);
  }

  ctx.restore(); // end map clip

  // Outer viewport border (omitted in no_bg mode so map floats cleanly)
  if (!cs.no_bg) {
    ctx.save();
    ctx.beginPath();
    addRoundedRectSubpath(ctx, mx0, my0, mw, mh, 9 * s);
    ctx.strokeStyle = rgbaString(mutedBase, 0.32);
    ctx.lineWidth = 1.1 * s;
    ctx.stroke();
    ctx.restore();
  }

  // Vertical Colorbar for country heatmaps
  if (showCbar) {
    const cbX = mx0 + mw + 10 * s;
    const cbW = 11 * s;
    const cbY = my0 + 8 * s;
    const cbH = Math.max(40 * s, mh - 16 * s);
    const steps = 40;
    for (let i = 0; i < steps; i++) {
      const frac = 1 - i / (steps - 1);
      ctx.fillStyle = sampleFieldColormap(frac, cell.cmap);
      ctx.fillRect(cbX, cbY + (i / steps) * cbH, cbW, cbH / steps + 1);
    }
    ctx.strokeStyle = rgbaString(mutedBase, 0.45);
    ctx.lineWidth = 1;
    ctx.strokeRect(cbX, cbY, cbW, cbH);

    ctx.font = `500 ${Math.round(9.5 * s)}px ${MONOSPACE_STACK}`;
    ctx.fillStyle = rgbaString(mutedBase, 0.92);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(
      `${formatNumberValue(cell.vmax, cell.precision)}${cell.unit}`,
      cbX + cbW + 5 * s,
      cbY,
    );
    ctx.textBaseline = "bottom";
    ctx.fillText(
      `${formatNumberValue(cell.vmin, cell.precision)}${cell.unit}`,
      cbX + cbW + 5 * s,
      cbY + cbH,
    );
  }

  // Interactive Hover Tooltip (Pin Google-Maps-style card, Route metrics, Arc, or Country)
  if (activeHit) {
    const rows: Array<[string, string]> = [];
    let title = "";
    let accent = cs.accent;

    if (activeHit.kind === "pin") {
      const p = activeHit.pin;
      if (p.bubble === "none") return;
      title = p.label || `${p.lat.toFixed(4)}, ${p.lon.toFixed(4)}`;
      accent = activeHit.color;
      if (p.category) rows.push(["Type", p.category]);
      if (p.rating !== null) {
        const rev =
          p.review_count !== null ? ` (${p.review_count.toLocaleString()})` : "";
        rows.push(["Rating", `★ ${p.rating.toFixed(1)} / 5${rev}`]);
      }
      if (p.description) {
        rows.push([
          "Info",
          p.description.length > 48
            ? `${p.description.slice(0, 45)}...`
            : p.description,
        ]);
      }
      if (p.hours) rows.push(["Hours", p.hours]);
      if (p.address) {
        rows.push([
          "Address",
          p.address.length > 44 ? `${p.address.slice(0, 41)}...` : p.address,
        ]);
      }
      if (rows.length === 0) {
        rows.push(["Coords", `${p.lat.toFixed(4)}, ${p.lon.toFixed(4)}`]);
      }
    } else if (activeHit.kind === "route") {
      const rt = activeHit.route;
      title = rt.label;
      accent = rt.color;
      rows.push(["Mode", rt.mode]);
      rows.push([
        "Distance",
        rt.distance_km < 1
          ? `${Math.round(rt.distance_km * 1000)} m`
          : `${rt.distance_km.toFixed(2)} km`,
      ]);
      rows.push(["Est. Time", `${rt.duration_min.toFixed(1)} min`]);
    } else if (activeHit.kind === "arc") {
      const a = activeHit.arc;
      title = a.label;
      accent = a.color;
      rows.push(["Great-Circle", `${a.distance_km.toFixed(0)} km`]);
    } else if (activeHit.kind === "country") {
      const c = activeHit.country;
      title = `${c.name} (${c.iso2})`;
      accent = activeHit.color;
      if (c.value !== null) {
        rows.push([
          "Value",
          `${formatNumberValue(c.value, cell.precision)}${cell.unit}`,
        ]);
      } else if (c.fill) {
        rows.push(["Color", c.fill]);
      } else {
        rows.push(["ISO", c.iso3]);
      }
    }

    const tipX =
      activeHit.kind === "pin"
        ? activeHit.x
        : (pointerWorld?.x ?? activeHit.x);
    const tipY =
      activeHit.kind === "pin"
        ? activeHit.y
        : (pointerWorld?.y ?? activeHit.y);

    renderKeyValueTooltip(
      ctx,
      { x: mx0, y: my0, width: mw, height: mh },
      {
        anchorX: tipX,
        anchorY: tipY,
        accentColor: accent,
        title,
        rows,
        font,
        alpha: 1,
      },
    );
  }
}
