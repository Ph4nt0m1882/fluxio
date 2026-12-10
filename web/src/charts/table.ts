import { drawIconCanvas } from "../icons";
import type { GridRect } from "../layout";
import type { IconSpec, TableCellSpec } from "../protocol";
import { MONOSPACE_STACK, rgbaString, smoothstep, type ResolvedCellStyle } from "../themes";
import { truncateCanvasText } from "./axis2d";
import { addRoundedRectSubpath, computeCardUiScale, renderCardSurfaceAndFrame } from "./base";

export type TableCellValue = string | number | boolean;

export interface LiveTableState {
  columns: string[];
  rows: TableCellValue[][];
}

export interface TableHitTarget {
  cellId: string;
  kind: "cell" | "header" | "add_row" | "add_col" | "import_csv" | "delete_row";
  rowIdx: number;
  colIdx: number;
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface ActiveTableHover {
  tableId: string;
  rowIdx: number;
}

export interface FittedTableCurve {
  x: number[];
  y: number[];
  controlX: number[];
  controlY: number[];
  controlRowIndices: number[];
  equation: string;
}

const liveTables = new Map<string, LiveTableState>();
const tableHitRegistry = new Map<string, TableHitTarget[]>();
const tableSortState = new Map<string, { colIdx: number; asc: boolean }>();
const tableScrollOffset = new Map<string, number>();

let activeTableHover: ActiveTableHover | null = null;
let tableHoverDirty = false;
let activeTableEditKey: string | null = null;

export function setActiveTableEdit(cellId: string | null, rowIdx = -1, colIdx = -1): void {
  activeTableEditKey = cellId ? `${cellId}:${rowIdx}:${colIdx}` : null;
}

export function setActiveTableHover(tableId: string | null, rowIdx = -1): void {
  const prevId = activeTableHover?.tableId ?? null;
  const prevRow = activeTableHover?.rowIdx ?? -1;
  if (!tableId || rowIdx < 0) {
    if (activeTableHover !== null) {
      activeTableHover = null;
      tableHoverDirty = true;
    }
    return;
  }
  if (prevId !== tableId || prevRow !== rowIdx) {
    activeTableHover = { tableId, rowIdx };
    tableHoverDirty = true;
  }
}

export function getActiveTableHover(): ActiveTableHover | null {
  return activeTableHover;
}

export function consumeTableHoverChanged(): boolean {
  const changed = tableHoverDirty;
  tableHoverDirty = false;
  return changed;
}

export function syncLiveTable(cell: TableCellSpec): LiveTableState {
  const state: LiveTableState = {
    columns: cell.columns,
    rows: cell.rows,
  };
  liveTables.set(cell.id, state);
  return state;
}

export function getLiveTableColumn(
  tableId: string,
  colName: string | null | undefined,
): TableCellValue[] | null {
  const st = liveTables.get(tableId);
  if (!st) return null;
  if (!colName) return st.rows.map((_, idx) => idx);
  const idx = st.columns.indexOf(colName);
  if (idx < 0) return null;
  return st.rows.map((r) => (idx < r.length ? r[idx]! : ""));
}

export function parseTableInputValue(raw: string): TableCellValue {
  const trimmed = raw.trim();
  if (trimmed === "") return "";
  if (trimmed.toLowerCase() === "true") return true;
  if (trimmed.toLowerCase() === "false") return false;
  const num = Number(trimmed.replace(",", "."));
  if (Number.isFinite(num) && trimmed !== "") return num;
  return trimmed;
}

export function editTableCellValue(
  cell: TableCellSpec,
  rowIdx: number,
  colIdx: number,
  rawText: string,
): void {
  if (rowIdx < 0 || rowIdx >= cell.rows.length) return;
  if (colIdx < 0 || colIdx >= cell.columns.length) return;
  const row = cell.rows[rowIdx]!;
  while (row.length < cell.columns.length) row.push("");
  row[colIdx] = parseTableInputValue(rawText);
  syncLiveTable(cell);
}

export function addTableRow(cell: TableCellSpec): number {
  const nCols = cell.columns.length;
  const newRow: TableCellValue[] = [];
  for (let c = 0; c < nCols; c++) {
    const colNums = cell.rows
      .map((r) => (c < r.length ? Number(r[c]) : NaN))
      .filter((v) => Number.isFinite(v));
    if (colNums.length >= 2 && c === 0) {
      const step = colNums[colNums.length - 1]! - colNums[colNums.length - 2]!;
      const nextV = colNums[colNums.length - 1]! + (Math.abs(step) > 1e-9 ? step : 1);
      newRow.push(Number(nextV.toFixed(4)));
    } else if (colNums.length === 1 && c === 0) {
      newRow.push(Number((colNums[0]! + 1).toFixed(4)));
    } else if (colNums.length > 0) {
      newRow.push(colNums[colNums.length - 1]!);
    } else {
      newRow.push(c === 0 ? `Item ${cell.rows.length + 1}` : 0);
    }
  }
  cell.rows.push(newRow);
  syncLiveTable(cell);
  return cell.rows.length - 1;
}

export function deleteTableRow(cell: TableCellSpec, rowIdx: number): void {
  if (rowIdx < 0 || rowIdx >= cell.rows.length) return;
  cell.rows.splice(rowIdx, 1);
  if (rowIdx < cell.row_labels.length) cell.row_labels.splice(rowIdx, 1);
  if (rowIdx < cell.row_icon_ids.length) cell.row_icon_ids.splice(rowIdx, 1);
  syncLiveTable(cell);
}

export function addTableColumn(cell: TableCellSpec, name?: string): number {
  const baseName = (name ?? `Col ${cell.columns.length + 1}`).trim() || `Col ${cell.columns.length + 1}`;
  let colName = baseName;
  let k = 2;
  while (cell.columns.includes(colName)) {
    colName = `${baseName} ${k++}`;
  }
  cell.columns.push(colName);
  for (const row of cell.rows) {
    while (row.length < cell.columns.length) row.push("");
  }
  syncLiveTable(cell);
  return cell.columns.length - 1;
}

export function parseCsvText(
  rawText: string,
): { columns: string[]; rows: TableCellValue[][] } {
  const text = rawText.replace(/^\uFEFF/, "").trim();
  if (!text) return { columns: [], rows: [] };
  const firstLine = text.split(/\r?\n/)[0] ?? "";
  const delims = [",", ";", "\t"] as const;
  let delim: string = ",";
  let bestCount = 0;
  for (const d of delims) {
    const cnt = firstLine.split(d).length - 1;
    if (cnt > bestCount) {
      bestCount = cnt;
      delim = d;
    }
  }

  // RFC-4180 quote-aware CSV parser
  const parsedRows: string[][] = [];
  let row: string[] = [];
  let field = "";
  let inQuotes = false;
  for (let i = 0; i < text.length; i++) {
    const ch = text[i]!;
    if (inQuotes) {
      if (ch === '"') {
        if (text[i + 1] === '"') {
          field += '"';
          i++;
        } else {
          inQuotes = false;
        }
      } else {
        field += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === delim) {
      row.push(field);
      field = "";
    } else if (ch === "\n" || ch === "\r") {
      if (ch === "\r" && text[i + 1] === "\n") i++;
      row.push(field);
      field = "";
      if (row.some((c) => c.trim().length > 0)) parsedRows.push(row);
      row = [];
    } else {
      field += ch;
    }
  }
  row.push(field);
  if (row.some((c) => c.trim().length > 0)) parsedRows.push(row);
  if (parsedRows.length === 0) return { columns: [], rows: [] };

  const columns = parsedRows[0]!.map((c, idx) => c.trim() || `Col ${idx + 1}`);
  const rows: TableCellValue[][] = parsedRows.slice(1).map((rawRow) => {
    const out: TableCellValue[] = [];
    for (let c = 0; c < columns.length; c++) {
      out.push(parseTableInputValue(rawRow[c] ?? ""));
    }
    return out;
  });
  return { columns, rows };
}

export function loadCsvIntoTable(cell: TableCellSpec, rawText: string): boolean {
  const parsed = parseCsvText(rawText);
  if (parsed.columns.length === 0) return false;
  cell.columns = parsed.columns;
  cell.rows = parsed.rows;
  cell.row_labels = [];
  cell.row_icon_ids = [];
  tableSortState.delete(cell.id);
  tableScrollOffset.set(cell.id, 0);
  syncLiveTable(cell);
  return true;
}

export function sortTableByColumn(cell: TableCellSpec, colIdx: number): void {
  if (!cell.sortable || colIdx < 0 || colIdx >= cell.columns.length) return;
  const prev = tableSortState.get(cell.id);
  const asc = prev && prev.colIdx === colIdx ? !prev.asc : true;
  tableSortState.set(cell.id, { colIdx, asc });

  const indices = cell.rows.map((_, i) => i);
  indices.sort((ia, ib) => {
    const va = cell.rows[ia]?.[colIdx] ?? "";
    const vb = cell.rows[ib]?.[colIdx] ?? "";
    const na = typeof va === "number" ? va : Number(va);
    const nb = typeof vb === "number" ? vb : Number(vb);
    let cmp = 0;
    if (Number.isFinite(na) && Number.isFinite(nb) && va !== "" && vb !== "") {
      cmp = na - nb;
    } else {
      cmp = String(va).localeCompare(String(vb));
    }
    return asc ? cmp : -cmp;
  });

  cell.rows = indices.map((i) => cell.rows[i]!);
  if (cell.row_labels.length > 0) {
    cell.row_labels = indices.map((i) => cell.row_labels[i] ?? "");
  }
  if (cell.row_icon_ids.length > 0) {
    cell.row_icon_ids = indices.map((i) => cell.row_icon_ids[i] ?? null);
  }
  syncLiveTable(cell);
}

export function scrollTableByWheel(cellId: string, deltaY: number): boolean {
  const cur = tableScrollOffset.get(cellId) ?? 0;
  const next = Math.max(0, cur + (deltaY > 0 ? 1 : -1));
  if (next === cur) return false;
  tableScrollOffset.set(cellId, next);
  return true;
}

export function hitTestTableTarget(
  worldX: number,
  worldY: number,
): TableHitTarget | null {
  for (const targets of tableHitRegistry.values()) {
    // Check delete/add buttons before cells so overlapping controls win cleanly
    for (let i = targets.length - 1; i >= 0; i--) {
      const t = targets[i]!;
      if (
        worldX >= t.x &&
        worldX <= t.x + t.width &&
        worldY >= t.y &&
        worldY <= t.y + t.height
      ) {
        return t;
      }
    }
  }
  return null;
}

// ---------------------------------------------------------------------------
// Live Curve Fitting / Interpolation Engine (1 pt -> const, 2 -> line, 3 -> quad, 4 -> cubic, 5+ -> natural cubic spline)
// ---------------------------------------------------------------------------

const SUPERSCRIPTS: Record<string, string> = {
  "0": "⁰",
  "1": "¹",
  "2": "²",
  "3": "³",
  "4": "⁴",
  "5": "⁵",
  "6": "⁶",
  "7": "⁷",
  "8": "⁸",
  "9": "⁹",
};

function fmtCoeff(v: number): string {
  if (Math.abs(v - Math.round(v)) < 1e-4) return String(Math.round(v));
  const s = v.toFixed(3).replace(/0+$/, "").replace(/\.$/, "");
  return s === "-0" ? "0" : s;
}

function formatPolyEquation(coeffs: number[]): string {
  const parts: string[] = [];
  for (let p = coeffs.length - 1; p >= 0; p--) {
    const c = coeffs[p]!;
    if (Math.abs(c) < 1e-6) continue;
    const sign = c < 0 ? "-" : "+";
    const mag = Math.abs(c);
    let body = "";
    if (p === 0) {
      body = fmtCoeff(mag);
    } else if (p === 1) {
      body = Math.abs(mag - 1) < 1e-4 ? "x" : `${fmtCoeff(mag)}x`;
    } else {
      const sup = String(p)
        .split("")
        .map((ch) => SUPERSCRIPTS[ch] ?? ch)
        .join("");
      body = Math.abs(mag - 1) < 1e-4 ? `x${sup}` : `${fmtCoeff(mag)}x${sup}`;
    }
    if (parts.length === 0) {
      parts.push(sign === "-" ? `-${body}` : body);
    } else {
      parts.push(` ${sign} ${body}`);
    }
  }
  return parts.length > 0 ? `y = ${parts.join("")}` : "y = 0";
}

function solveLinearSystem(A: number[][], b: number[]): number[] | null {
  const n = b.length;
  const M = A.map((row, i) => [...row, b[i]!]);
  for (let col = 0; col < n; col++) {
    let pivot = col;
    for (let r = col + 1; r < n; r++) {
      if (Math.abs(M[r]![col]!) > Math.abs(M[pivot]![col]!)) pivot = r;
    }
    if (Math.abs(M[pivot]![col]!) < 1e-12) return null;
    const tmp = M[col]!;
    M[col] = M[pivot]!;
    M[pivot] = tmp;
    const piv = M[col]![col]!;
    for (let j = col; j <= n; j++) M[col]![j] = M[col]![j]! / piv;
    for (let r = 0; r < n; r++) {
      if (r === col) continue;
      const f = M[r]![col]!;
      if (Math.abs(f) < 1e-15) continue;
      for (let j = col; j <= n; j++) M[r]![j] = M[r]![j]! - f * M[col]![j]!;
    }
  }
  return M.map((row) => row[n]!);
}

function evalPiecewiseLinear(xs: number[], ys: number[], grid: number[]): number[] {
  const n = xs.length;
  const out: number[] = [];
  let idx = 0;
  for (const gx of grid) {
    if (gx <= xs[0]!) {
      out.push(ys[0]!);
    } else if (gx >= xs[n - 1]!) {
      out.push(ys[n - 1]!);
    } else {
      while (idx + 1 < n - 1 && xs[idx + 1]! < gx) idx++;
      const t = (gx - xs[idx]!) / Math.max(1e-12, xs[idx + 1]! - xs[idx]!);
      out.push(ys[idx]! + t * (ys[idx + 1]! - ys[idx]!));
    }
  }
  return out;
}

function evalNaturalCubicSpline(xs: number[], ys: number[], grid: number[]): number[] {
  const n = xs.length;
  if (n < 2) return grid.map(() => ys[0] ?? 0);
  const h: number[] = [];
  for (let i = 0; i < n - 1; i++) {
    const hi = xs[i + 1]! - xs[i]!;
    if (hi <= 1e-12) return evalPiecewiseLinear(xs, ys, grid);
    h.push(hi);
  }
  const alpha = new Array<number>(n).fill(0);
  for (let i = 1; i < n - 1; i++) {
    alpha[i] =
      (3 / h[i]!) * (ys[i + 1]! - ys[i]!) - (3 / h[i - 1]!) * (ys[i]! - ys[i - 1]!);
  }
  const l = new Array<number>(n).fill(0);
  const mu = new Array<number>(n).fill(0);
  const z = new Array<number>(n).fill(0);
  l[0] = 1;
  for (let i = 1; i < n - 1; i++) {
    l[i] = 2 * (xs[i + 1]! - xs[i - 1]!) - h[i - 1]! * mu[i - 1]!;
    if (Math.abs(l[i]!) < 1e-12) return evalPiecewiseLinear(xs, ys, grid);
    mu[i] = h[i]! / l[i]!;
    z[i] = (alpha[i]! - h[i - 1]! * z[i - 1]!) / l[i]!;
  }
  l[n - 1] = 1;
  const c = new Array<number>(n).fill(0);
  const b = new Array<number>(n - 1).fill(0);
  const d = new Array<number>(n - 1).fill(0);
  for (let j = n - 2; j >= 0; j--) {
    c[j] = z[j]! - mu[j]! * c[j + 1]!;
    b[j] = (ys[j + 1]! - ys[j]!) / h[j]! - (h[j]! * (c[j + 1]! + 2 * c[j]!)) / 3;
    d[j] = (c[j + 1]! - c[j]!) / (3 * h[j]!);
  }

  const out: number[] = [];
  let seg = 0;
  for (const gx of grid) {
    if (gx <= xs[0]!) seg = 0;
    else if (gx >= xs[n - 1]!) seg = n - 2;
    else {
      while (seg + 1 < n - 1 && xs[seg + 1]! < gx) seg++;
      while (seg > 0 && xs[seg]! > gx) seg--;
    }
    const dx = gx - xs[seg]!;
    out.push(ys[seg]! + b[seg]! * dx + c[seg]! * dx * dx + d[seg]! * dx * dx * dx);
  }
  return out;
}

export function fitTableCurveClient(
  rawXs: TableCellValue[],
  rawYs: TableCellValue[],
  mode: string | null,
  nSamples = 160,
): FittedTableCurve {
  const controlX: number[] = [];
  const controlY: number[] = [];
  const controlRowIndices: number[] = [];
  const pairs: Array<{ x: number; y: number; rowIdx: number }> = [];
  const nRaw = Math.min(rawXs.length, rawYs.length);
  for (let i = 0; i < nRaw; i++) {
    const xv = Number(rawXs[i]);
    const yv = Number(rawYs[i]);
    if (rawXs[i] !== "" && rawYs[i] !== "" && Number.isFinite(xv) && Number.isFinite(yv)) {
      controlX.push(xv);
      controlY.push(yv);
      controlRowIndices.push(i);
      pairs.push({ x: xv, y: yv, rowIdx: i });
    }
  }
  if (pairs.length === 0) {
    return { x: [], y: [], controlX: [], controlY: [], controlRowIndices: [], equation: "" };
  }

  pairs.sort((a, b) => a.x - b.x);
  const xs: number[] = [];
  const ys: number[] = [];
  for (const p of pairs) {
    if (xs.length > 0 && Math.abs(p.x - xs[xs.length - 1]!) < 1e-9) {
      ys[ys.length - 1] = 0.5 * (ys[ys.length - 1]! + p.y);
    } else {
      xs.push(p.x);
      ys.push(p.y);
    }
  }

  const n = xs.length;
  const effMode = (mode ?? "linear").toLowerCase();
  const m = Math.max(15, nSamples);

  if (!mode || effMode === "linear") {
    return {
      x: xs,
      y: ys,
      controlX,
      controlY,
      controlRowIndices,
      equation: n === 1 ? `y = ${fmtCoeff(ys[0]!)}` : `Piecewise linear (${n} pts)`,
    };
  }

  if (n === 1) {
    const x0 = xs[0]!;
    const y0 = ys[0]!;
    const grid = Array.from({ length: m }, (_, i) => x0 - 2 + (4 * i) / (m - 1));
    return {
      x: grid,
      y: grid.map(() => y0),
      controlX,
      controlY,
      controlRowIndices,
      equation: `y = ${fmtCoeff(y0)}`,
    };
  }

  const lo = xs[0]!;
  const hi = xs[n - 1]! > lo + 1e-12 ? xs[n - 1]! : lo + 2;
  const grid = Array.from({ length: m }, (_, i) => lo + ((hi - lo) * i) / (m - 1));

  if (effMode === "ols") {
    const mx = xs.reduce((a, b) => a + b, 0) / n;
    const my = ys.reduce((a, b) => a + b, 0) / n;
    let sxx = 0;
    let sxy = 0;
    for (let i = 0; i < n; i++) {
      sxx += (xs[i]! - mx) ** 2;
      sxy += (xs[i]! - mx) * (ys[i]! - my);
    }
    const slope = sxx > 1e-12 ? sxy / sxx : 0;
    const intercept = my - slope * mx;
    return {
      x: grid,
      y: grid.map((gx) => slope * gx + intercept),
      controlX,
      controlY,
      controlRowIndices,
      equation: formatPolyEquation([intercept, slope]),
    };
  }

  if (effMode === "poly" || (effMode === "auto" && n <= 4)) {
    if (n <= 8) {
      const A = xs.map((x) => Array.from({ length: n }, (_, p) => x ** p));
      const coeffs = solveLinearSystem(A, ys);
      if (coeffs) {
        const yg = grid.map((gx) =>
          coeffs.reduce((acc, c, p) => acc + c * gx ** p, 0),
        );
        return {
          x: grid,
          y: yg,
          controlX,
          controlY,
          controlRowIndices,
          equation: formatPolyEquation(coeffs),
        };
      }
    }
    // Lagrange fallback
    const yg = grid.map((gx) => {
      let tot = 0;
      for (let i = 0; i < n; i++) {
        let li = 1;
        for (let j = 0; j < n; j++) {
          if (i !== j) li *= (gx - xs[j]!) / (xs[i]! - xs[j]!);
        }
        tot += ys[i]! * li;
      }
      return tot;
    });
    return {
      x: grid,
      y: yg,
      controlX,
      controlY,
      controlRowIndices,
      equation: `Polynomial deg ${n - 1}`,
    };
  }

  // Natural cubic spline (`auto` with >= 5 pts, or explicit `spline`)
  return {
    x: grid,
    y: evalNaturalCubicSpline(xs, ys, grid),
    controlX,
    controlY,
    controlRowIndices,
    equation: `Cubic spline (${n} pts)`,
  };
}

// ---------------------------------------------------------------------------
// Canvas 2D Table Renderer
// ---------------------------------------------------------------------------

function formatCellText(v: TableCellValue | undefined, precision: number): string {
  if (v === undefined || v === null || v === "") return "";
  if (typeof v === "boolean") return v ? "true" : "false";
  if (typeof v === "number") {
    if (!Number.isFinite(v)) return "";
    if (Math.abs(v - Math.round(v)) < 1e-9) return String(Math.round(v));
    return v.toFixed(precision).replace(/0+$/, "").replace(/\.$/, "");
  }
  return String(v);
}

function isNumericCell(v: TableCellValue | undefined): boolean {
  if (typeof v === "number") return Number.isFinite(v);
  if (typeof v === "string" && v.trim() !== "") return Number.isFinite(Number(v.trim()));
  return false;
}

export function renderTableChart(
  ctx: CanvasRenderingContext2D,
  cell: TableCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  _playing: boolean,
  pointerWorld: { x: number; y: number } | null,
  dpr = 1,
  iconsMap: Record<string, IconSpec> = {},
): void {
  syncLiveTable(cell);
  const hover = smoothstep(rawHover);
  const uiScale = computeCardUiScale(rect.width, rect.height);
  const s = cs.font_scale * uiScale;
  const isRev = cs.variant === "reverse";
  const font = cs.variant === "text" ? MONOSPACE_STACK : cs.font;
  const inkHex = isRev ? cs.reverse_ink : cs.text;
  const mutedHex = isRev ? cs.reverse_ink : cs.muted;
  const accentHex = isRev ? cs.reverse_ink : cs.accent;

  renderCardSurfaceAndFrame(ctx, rect, cs, hover);

  const mergedIcons: Record<string, IconSpec> = { ...iconsMap, ...(cell.icons ?? {}) };
  const targets: TableHitTarget[] = [];

  const padX = 16 * s;
  let curY = rect.y + 14 * s;
  if (cell.label.trim()) {
    ctx.save();
    ctx.font = `700 ${Math.max(10, Math.round(14 * s))}px ${font}`;
    ctx.fillStyle = rgbaString(accentHex, 0.96);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(truncateCanvasText(ctx, cell.label, rect.width - padX * 2 - 70 * s), rect.x + padX, curY);

    if (cell.editable) {
      const badgeTxt = "Editable";
      ctx.font = `700 ${Math.max(8, Math.round(9.5 * s))}px ${font}`;
      const bw = ctx.measureText(badgeTxt).width + 12 * s;
      const bh = 16 * s;
      const bx = rect.x + rect.width - padX - bw;
      ctx.beginPath();
      addRoundedRectSubpath(ctx, bx, curY, bw, bh, 4 * s);
      ctx.fillStyle = rgbaString(accentHex, 0.16);
      ctx.fill();
      ctx.strokeStyle = rgbaString(accentHex, 0.55);
      ctx.lineWidth = 1;
      ctx.stroke();
      ctx.fillStyle = rgbaString(accentHex, 0.96);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(badgeTxt, bx + bw * 0.5, curY + bh * 0.5);
    }
    ctx.restore();
    curY += 24 * s;
  }

  const cols = cell.columns;
  if (cols.length === 0) {
    tableHitRegistry.set(cell.id, targets);
    return;
  }

  const hasRl = cell.row_labels.length > 0;
  const dispCols = hasRl ? ["", ...cols] : cols;
  const nDisp = dispCols.length;
  const delColW = cell.add_rows ? 22 * s : 0;

  const colAligns: Array<"left" | "center" | "right"> = dispCols.map((_, ci) => {
    if (hasRl && ci === 0) return "left";
    if (cell.align === "left" || cell.align === "center" || cell.align === "right") {
      return cell.align;
    }
    const dataCol = hasRl ? ci - 1 : ci;
    const nonEmpty = cell.rows.map((r) => r[dataCol]).filter((v) => v !== undefined && v !== "");
    return nonEmpty.length > 0 && nonEmpty.every((v) => isNumericCell(v)) ? "right" : "left";
  });

  const tableX = rect.x + padX;
  const tableW = Math.max(64 * s, rect.width - padX * 2);
  const hasActions = cell.add_rows || cell.add_columns || cell.import_csv;
  const botReserve = hasActions ? 36 * s : 14 * s;
  const availH = Math.max(40 * s, rect.y + rect.height - botReserve - curY);
  const hdrH = Math.max(24 * s, 28 * s);
  const rowH = Math.max(22 * s, 26 * s);
  const maxVisRows = Math.max(1, Math.floor((availH - hdrH) / rowH));

  const maxScroll = Math.max(0, cell.rows.length - maxVisRows);
  const scrollOff = Math.min(maxScroll, tableScrollOffset.get(cell.id) ?? 0);
  tableScrollOffset.set(cell.id, scrollOff);
  const visCount = Math.min(maxVisRows, Math.max(0, cell.rows.length - scrollOff));
  const totalH = hdrH + Math.max(1, visCount) * rowH;
  const colW = (tableW - delColW) / Math.max(1, nDisp);

  // Outer table frame
  ctx.save();
  ctx.beginPath();
  addRoundedRectSubpath(ctx, tableX, curY, tableW, totalH, 7 * s);
  ctx.fillStyle = rgbaString(inkHex, 0.03);
  ctx.fill();
  ctx.strokeStyle = rgbaString(mutedHex, 0.25);
  ctx.lineWidth = 1;
  ctx.stroke();

  // Header band
  ctx.beginPath();
  addRoundedRectSubpath(ctx, tableX, curY, tableW, hdrH, 7 * s);
  ctx.fillStyle = rgbaString(accentHex, isRev ? 0.24 : 0.16);
  ctx.fill();

  const sortInfo = tableSortState.get(cell.id);
  ctx.font = `700 ${Math.max(9.5, Math.round(11 * s))}px ${font}`;
  ctx.textBaseline = "middle";
  for (let ci = 0; ci < nDisp; ci++) {
    const cx0 = tableX + ci * colW;
    const dataCol = hasRl ? ci - 1 : ci;
    const al = colAligns[ci]!;
    let lbl = dispCols[ci]!;
    if (sortInfo && sortInfo.colIdx === dataCol) {
      lbl = `${lbl} ${sortInfo.asc ? "▲" : "▼"}`;
    }
    if (cell.sortable && dataCol >= 0) {
      targets.push({
        cellId: cell.id,
        kind: "header",
        rowIdx: -1,
        colIdx: dataCol,
        x: cx0,
        y: curY,
        width: colW,
        height: hdrH,
      });
    }
    ctx.fillStyle = rgbaString(inkHex, 0.95);
    ctx.textAlign = al;
    const tx =
      al === "right" ? cx0 + colW - 10 * s : al === "center" ? cx0 + colW * 0.5 : cx0 + 10 * s;
    ctx.fillText(truncateCanvasText(ctx, lbl, colW - 16 * s), tx, curY + hdrH * 0.5);
  }

  // Hover row detection inside table
  let hoveredRowIdx = -1;
  if (
    pointerWorld &&
    pointerWorld.x >= tableX &&
    pointerWorld.x <= tableX + tableW &&
    pointerWorld.y >= curY + hdrH &&
    pointerWorld.y <= curY + hdrH + visCount * rowH
  ) {
    const relRow = Math.floor((pointerWorld.y - (curY + hdrH)) / rowH);
    if (relRow >= 0 && relRow < visCount) {
      hoveredRowIdx = scrollOff + relRow;
    }
  }
  if (hoveredRowIdx >= 0) {
    setActiveTableHover(cell.id, hoveredRowIdx);
  } else if (activeTableHover?.tableId === cell.id && pointerWorld) {
    setActiveTableHover(null);
  }

  const externalHoverRow =
    activeTableHover?.tableId === cell.id ? activeTableHover.rowIdx : -1;

  // Data rows
  for (let vi = 0; vi < visCount; vi++) {
    const rIdx = scrollOff + vi;
    const row = cell.rows[rIdx]!;
    const ry0 = curY + hdrH + vi * rowH;
    const isHovRow = rIdx === hoveredRowIdx || rIdx === externalHoverRow;

    if (isHovRow) {
      ctx.fillStyle = rgbaString(accentHex, 0.14);
      ctx.fillRect(tableX + 1, ry0, tableW - 2, rowH);
    } else if (cell.striped && vi % 2 === 1) {
      ctx.fillStyle = rgbaString(inkHex, 0.04);
      ctx.fillRect(tableX + 1, ry0, tableW - 2, rowH);
    }

    ctx.beginPath();
    ctx.moveTo(tableX, ry0);
    ctx.lineTo(tableX + tableW, ry0);
    ctx.strokeStyle = rgbaString(mutedHex, 0.16);
    ctx.lineWidth = 0.85;
    ctx.stroke();

    for (let ci = 0; ci < nDisp; ci++) {
      const cx0 = tableX + ci * colW;
      const dataCol = hasRl ? ci - 1 : ci;
      const al = colAligns[ci]!;
      const val =
        hasRl && ci === 0
          ? (cell.row_labels[rIdx] ?? `#${rIdx + 1}`)
          : row[dataCol];
      const txt = formatCellText(val, cell.precision);
      const isNum = isNumericCell(val);

      if (cell.editable && dataCol >= 0) {
        targets.push({
          cellId: cell.id,
          kind: "cell",
          rowIdx: rIdx,
          colIdx: dataCol,
          x: cx0,
          y: ry0,
          width: colW,
          height: rowH,
        });
        if (activeTableEditKey === `${cell.id}:${rIdx}:${dataCol}`) {
          ctx.strokeStyle = rgbaString(accentHex, 0.9);
          ctx.lineWidth = 1.5;
          ctx.strokeRect(cx0 + 1, ry0 + 1, colW - 2, rowH - 2);
        }
      }

      let leftPad = 10 * s;
      if (ci === 0 && rIdx < cell.row_icon_ids.length && cell.row_icon_ids[rIdx]) {
        const ic = mergedIcons[cell.row_icon_ids[rIdx]!];
        if (ic) {
          drawIconCanvas(ctx, ic, cx0 + 14 * s, ry0 + rowH * 0.5, 7 * s, accentHex, 1, false, dpr);
          leftPad = 26 * s;
        }
      }

      ctx.font = `500 ${Math.max(9.5, Math.round(11 * s))}px ${isNum ? MONOSPACE_STACK : font}`;
      ctx.fillStyle = rgbaString(inkHex, hasRl && ci === 0 ? 0.72 : 0.92);
      ctx.textAlign = al;
      ctx.textBaseline = "middle";
      const tx =
        al === "right"
          ? cx0 + colW - 10 * s
          : al === "center"
            ? cx0 + colW * 0.5
            : cx0 + leftPad;
      ctx.fillText(truncateCanvasText(ctx, txt, colW - leftPad - 8 * s), tx, ry0 + rowH * 0.5);
    }

    if (cell.add_rows && cell.rows.length > 0) {
      const dx = tableX + tableW - delColW;
      targets.push({
        cellId: cell.id,
        kind: "delete_row",
        rowIdx: rIdx,
        colIdx: -1,
        x: dx,
        y: ry0,
        width: delColW,
        height: rowH,
      });
      ctx.fillStyle = rgbaString(mutedHex, isHovRow ? 0.85 : 0.35);
      ctx.font = `700 ${Math.max(10, Math.round(12 * s))}px ${font}`;
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText("×", dx + delColW * 0.5, ry0 + rowH * 0.5);
    }
  }

  // Bottom action pills ("+ Add row", "+ Add col", "Import CSV")
  if (hasActions) {
    const btnY = curY + totalH + 8 * s;
    const btnH = 22 * s;
    let bx = tableX;
    const actionDefs: Array<{
      enabled: boolean;
      kind: "add_row" | "add_col" | "import_csv";
      label: string;
      width: number;
    }> = [
      { enabled: cell.add_rows, kind: "add_row", label: "+ Add row", width: 84 * s },
      { enabled: cell.add_columns, kind: "add_col", label: "+ Add col", width: 84 * s },
      { enabled: cell.import_csv, kind: "import_csv", label: "Import CSV", width: 90 * s },
    ];

    for (const act of actionDefs) {
      if (!act.enabled) continue;
      const btnHover =
        pointerWorld !== null &&
        pointerWorld.x >= bx &&
        pointerWorld.x <= bx + act.width &&
        pointerWorld.y >= btnY &&
        pointerWorld.y <= btnY + btnH;

      targets.push({
        cellId: cell.id,
        kind: act.kind,
        rowIdx: -1,
        colIdx: -1,
        x: bx,
        y: btnY,
        width: act.width,
        height: btnH,
      });

      ctx.beginPath();
      addRoundedRectSubpath(ctx, bx, btnY, act.width, btnH, 5 * s);
      ctx.fillStyle = rgbaString(accentHex, btnHover ? 0.26 : 0.14);
      ctx.fill();
      ctx.strokeStyle = rgbaString(accentHex, btnHover ? 0.85 : 0.5);
      ctx.lineWidth = 1;
      ctx.stroke();

      ctx.font = `700 ${Math.max(9, Math.round(10.5 * s))}px ${font}`;
      ctx.fillStyle = rgbaString(accentHex, 0.96);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText(act.label, bx + act.width * 0.5, btnY + btnH * 0.5);
      bx += act.width + 8 * s;
    }

    if (maxScroll > 0) {
      ctx.font = `500 ${Math.max(8.5, Math.round(9.5 * s))}px ${font}`;
      ctx.fillStyle = rgbaString(mutedHex, 0.72);
      ctx.textAlign = "right";
      ctx.fillText(
        `Rows ${scrollOff + 1}–${scrollOff + visCount} / ${cell.rows.length}`,
        tableX + tableW,
        btnY + btnH * 0.5,
      );
    }
  }

  ctx.restore();
  tableHitRegistry.set(cell.id, targets);
}
