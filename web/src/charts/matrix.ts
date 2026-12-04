import type { GridRect } from "../layout";
import { formatNumberValue, type MatrixCellSpec } from "../protocol";
import {
  hexLuminance,
  MONOSPACE_STACK,
  rgbaString,
  type ResolvedCellStyle,
} from "../themes";
import {
  clearStickyHoverTarget,
  formatTickNumber,
  renderKeyValueTooltip,
  resolveStickyHoverTarget,
  truncateCanvasText,
} from "./axis2d";
import { computeCardUiScale, renderCardSurfaceAndFrame } from "./base";
import { sampleFieldColormap } from "./field2d";

function hslToHex(h: number, s: number, l: number): string {
  const hue = ((h % 1) + 1) % 1;
  const c = (1 - Math.abs(2 * l - 1)) * s;
  const x = c * (1 - Math.abs(((hue * 6) % 2) - 1));
  const m = l - c / 2;
  let r = 0;
  let g = 0;
  let b = 0;
  const sector = Math.floor(hue * 6);
  if (sector === 0) [r, g, b] = [c, x, 0];
  else if (sector === 1) [r, g, b] = [x, c, 0];
  else if (sector === 2) [r, g, b] = [0, c, x];
  else if (sector === 3) [r, g, b] = [0, x, c];
  else if (sector === 4) [r, g, b] = [x, 0, c];
  else [r, g, b] = [c, 0, x];
  const toH = (v: number) =>
    Math.max(0, Math.min(255, Math.round((v + m) * 255)))
      .toString(16)
      .padStart(2, "0");
  return `#${toH(r)}${toH(g)}${toH(b)}`;
}

function phaseSpectrumHex(norm01: number): string {
  return hslToHex(norm01 - 0.5, 0.88, 0.52);
}

function shouldAnnotate(annotate: boolean | string, nrows: number, ncols: number): boolean {
  if (typeof annotate === "string" && annotate.trim().toLowerCase() === "auto") {
    return nrows <= 10 && ncols <= 10;
  }
  return Boolean(annotate);
}

function formatMatrixCellText(
  re: number,
  im: number | null,
  isComplex: boolean,
  complexMode: string,
  annotate: boolean | string,
  precision: number | null,
): string {
  if (isComplex && im !== null) {
    if (complexMode === "magnitude") {
      const val = Math.hypot(re, im);
      return formatNumberValue(val, precision ?? 2);
    }
    if (complexMode === "phase") {
      return `${Math.round((Math.atan2(im, re) * 180) / Math.PI)}°`;
    }
    if (complexMode === "real") return formatNumberValue(re, precision ?? 2);
    if (complexMode === "imag") return formatNumberValue(im, precision ?? 2);
    const p = precision ?? 1;
    if (Math.abs(im) < 1e-9) return re.toFixed(p);
    if (Math.abs(re) < 1e-9) return `${im.toFixed(p)}j`;
    const sign = im >= 0 ? "+" : "-";
    return `${re.toFixed(p)}${sign}${Math.abs(im).toFixed(p)}j`;
  }
  if (typeof annotate === "string" && annotate.toLowerCase() !== "auto") {
    const m = annotate.match(/\.(\d+)f/);
    if (m) return re.toFixed(Number(m[1]));
  }
  if (precision !== null) return re.toFixed(Math.max(0, precision));
  if (Math.abs(re) >= 100 || Number.isInteger(re)) return re.toFixed(0);
  if (Math.abs(re) >= 10) return re.toFixed(1);
  return re.toFixed(2);
}

export interface MatrixSquareLayout {
  mx0: number;
  my0: number;
  cellPx: number;
  mw: number;
  mh: number;
}

export function computeMatrixSquareLayout(
  rect: GridRect,
  nrows: number,
  ncols: number,
  hasTitle: boolean,
  showCbar: boolean,
  leftLblW: number,
  s: number,
): MatrixSquareLayout {
  const topPad = (hasTitle ? 38 : 16) * s + 18 * s;
  const botPad = 16 * s;
  const leftPad = Math.max(24 * s, leftLblW + 16 * s);
  const rightPad = showCbar ? 64 * s : 18 * s;
  const availW = Math.max(32 * s, rect.width - leftPad - rightPad);
  const availH = Math.max(32 * s, rect.height - topPad - botPad);
  const cellPx = Math.min(availW / Math.max(1, ncols), availH / Math.max(1, nrows));
  const mw = cellPx * ncols;
  const mh = cellPx * nrows;
  const mx0 = rect.x + leftPad + (availW - mw) * 0.5;
  const my0 = rect.y + topPad + (availH - mh) * 0.5;
  return { mx0, my0, cellPx, mw, mh };
}

interface MatrixHoverTarget {
  i: number;
  j: number;
  re: number;
  im: number | null;
  color: string;
  cx: number;
  cy: number;
}

export function renderMatrixChart(
  ctx: CanvasRenderingContext2D,
  cell: MatrixCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHover: number,
  _playing: boolean,
  pointerWorld: { x: number; y: number } | null,
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHover);

  const s = cs.font_scale * computeCardUiScale(rect.width, rect.height);
  const isRev = cs.variant === "reverse";
  const isMono = cs.variant === "text";
  const font = isMono ? MONOSPACE_STACK : cs.font;
  const txtBase = isRev ? cs.reverse_ink : cs.text;
  const inkBase = isRev ? cs.reverse_ink : cs.muted;
  const inkAlpha = isRev ? cs.muted_opacity : 0.85;

  const titleText = cell.label.trim();
  if (titleText) {
    ctx.save();
    ctx.font = `700 ${Math.round(13.5 * s)}px ${font}`;
    ctx.fillStyle = rgbaString(txtBase, cs.text_opacity);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(truncateCanvasText(ctx, titleText, rect.width - 36 * s), rect.x + 18 * s, rect.y + 12 * s);
    ctx.restore();
  }

  const nrows = Math.max(1, cell.nrows);
  const ncols = Math.max(1, cell.ncols);
  const rowLabels = cell.row_labels ?? Array.from({ length: nrows }, (_, i) => String(i));
  const colLabels = cell.col_labels ?? Array.from({ length: ncols }, (_, j) => String(j));

  const lblFontPx = Math.max(8, Math.round(9.8 * s));
  ctx.save();
  ctx.font = `500 ${lblFontPx}px ${MONOSPACE_STACK}`;
  const leftLblW = rowLabels
    .slice(0, nrows)
    .reduce((m, lb) => Math.max(m, ctx.measureText(lb).width), 14 * s);
  ctx.restore();

  const { mx0, my0, cellPx, mw, mh } = computeMatrixSquareLayout(
    rect,
    nrows,
    ncols,
    Boolean(titleText),
    cell.colorbar,
    leftLblW,
    s,
  );

  const annOn = shouldAnnotate(cell.annotate, nrows, ncols) && cellPx >= 18 * s;
  const annFontPx = Math.max(7, Math.round(Math.min(10.5 * s, cellPx * 0.3)));

  // Draw square cells
  ctx.save();
  for (let i = 0; i < nrows; i++) {
    const y0 = my0 + i * cellPx;
    for (let j = 0; j < ncols; j++) {
      const colHex = cell.cell_colors[i]?.[j] ?? null;
      if (!colHex) continue;
      const x0 = mx0 + j * cellPx;
      ctx.fillStyle = rgbaString(colHex, 0.98);
      ctx.fillRect(x0, y0, cellPx + 0.3, cellPx + 0.3);
      if (cell.grid) {
        ctx.strokeStyle = "rgba(9, 13, 22, 0.45)";
        ctx.lineWidth = Math.max(0.7, 0.8 * s);
        ctx.strokeRect(x0, y0, cellPx, cellPx);
      }
      if (annOn) {
        const rv = cell.real_values[i]?.[j];
        if (rv !== null && rv !== undefined) {
          const iv = cell.imag_values?.[i]?.[j] ?? null;
          const txt = formatMatrixCellText(
            rv,
            iv,
            cell.is_complex,
            cell.complex_mode,
            cell.annotate,
            cell.precision,
          );
          ctx.font = `700 ${annFontPx}px ${MONOSPACE_STACK}`;
          ctx.fillStyle = hexLuminance(colHex) > 0.52 ? "#090d16" : "#f8fafc";
          ctx.textAlign = "center";
          ctx.textBaseline = "middle";
          ctx.fillText(txt, x0 + cellPx * 0.5, y0 + cellPx * 0.5);
        }
      }
    }
  }

  // Matrix outer border
  ctx.strokeStyle = rgbaString(inkBase, 0.42);
  ctx.lineWidth = 1.2;
  ctx.strokeRect(mx0, my0, mw, mh);

  // Top column labels & Left row labels
  ctx.font = `500 ${lblFontPx}px ${MONOSPACE_STACK}`;
  ctx.fillStyle = rgbaString(inkBase, inkAlpha);
  const colStep = Math.max(1, Math.ceil((22 * s) / Math.max(1, cellPx)));
  const rowStep = Math.max(1, Math.ceil((15 * s) / Math.max(1, cellPx)));

  ctx.textAlign = "center";
  ctx.textBaseline = "bottom";
  for (let j = 0; j < ncols; j += colStep) {
    if (j < colLabels.length) {
      ctx.fillText(colLabels[j]!, mx0 + (j + 0.5) * cellPx, my0 - 5 * s);
    }
  }
  ctx.textAlign = "right";
  ctx.textBaseline = "middle";
  for (let i = 0; i < nrows; i += rowStep) {
    if (i < rowLabels.length) {
      ctx.fillText(rowLabels[i]!, mx0 - 6 * s, my0 + (i + 0.5) * cellPx);
    }
  }

  // Colorbar (phase spectrum vs standard colormap)
  if (cell.colorbar) {
    const cbX = mx0 + mw + 14 * s;
    const cbW = 11 * s;
    const cbY = my0;
    const cbH = Math.max(36 * s, mh);
    const isPhaseBar =
      cell.is_complex &&
      (cell.complex_mode === "phase_mag" || cell.complex_mode === "phase");
    const steps = 40;
    for (let k = 0; k < steps; k++) {
      const frac = 1 - k / (steps - 1);
      ctx.fillStyle = isPhaseBar
        ? phaseSpectrumHex(frac)
        : sampleFieldColormap(frac, cell.cmap);
      const ya = cbY + (k / steps) * cbH;
      const yb = cbY + ((k + 1) / steps) * cbH;
      ctx.fillRect(cbX, ya, cbW, yb - ya + 0.6);
    }
    ctx.strokeStyle = rgbaString(inkBase, 0.42);
    ctx.lineWidth = 1;
    ctx.strokeRect(cbX, cbY, cbW, cbH);

    ctx.textAlign = "left";
    ctx.fillStyle = rgbaString(inkBase, inkAlpha);
    if (isPhaseBar) {
      ctx.textBaseline = "top";
      ctx.fillText("+π", cbX + cbW + 5 * s, cbY);
      ctx.textBaseline = "middle";
      ctx.fillText("0", cbX + cbW + 5 * s, cbY + cbH * 0.5);
      ctx.textBaseline = "bottom";
      ctx.fillText("-π", cbX + cbW + 5 * s, cbY + cbH);
    } else {
      ctx.textBaseline = "top";
      ctx.fillText(formatTickNumber(cell.vmax ?? 1), cbX + cbW + 5 * s, cbY);
      ctx.textBaseline = "bottom";
      ctx.fillText(formatTickNumber(cell.vmin ?? 0), cbX + cbW + 5 * s, cbY + cbH);
    }
  }
  ctx.restore();

  // Sticky hover highlight & rich real/complex tooltip
  if (!pointerWorld) {
    clearStickyHoverTarget(cell.id);
    return;
  }

  const makeTarget = (i: number, j: number): MatrixHoverTarget | null => {
    const col = cell.cell_colors[i]?.[j];
    const re = cell.real_values[i]?.[j];
    if (!col || re === null || re === undefined) return null;
    const im = cell.imag_values?.[i]?.[j] ?? null;
    return {
      i,
      j,
      re,
      im,
      color: col,
      cx: mx0 + (j + 0.5) * cellPx,
      cy: my0 + (i + 0.5) * cellPx,
    };
  };

  const active = resolveStickyHoverTarget<string, MatrixHoverTarget>(
    cell.id,
    pointerWorld,
    (wx, wy) => {
      if (wx < mx0 || wx > mx0 + mw || wy < my0 || wy > my0 + mh) return null;
      const j = Math.floor((wx - mx0) / cellPx);
      const i = Math.floor((wy - my0) / cellPx);
      if (i < 0 || i >= nrows || j < 0 || j >= ncols) return null;
      const tgt = makeTarget(i, j);
      return tgt ? { id: `${i}_${j}`, target: tgt } : null;
    },
    (id) => {
      const [si, sj] = id.split("_");
      return makeTarget(Number(si), Number(sj));
    },
  );

  if (active) {
    ctx.save();
    ctx.strokeStyle = "#ffffff";
    ctx.lineWidth = 2;
    ctx.strokeRect(
      mx0 + active.j * cellPx + 0.5,
      my0 + active.i * cellPx + 0.5,
      cellPx - 1,
      cellPx - 1,
    );
    ctx.restore();

    const rLbl = rowLabels[active.i] ?? String(active.i);
    const cLbl = colLabels[active.j] ?? String(active.j);
    const rows: Array<[string, string]> = [];
    if (cell.is_complex && active.im !== null) {
      const p = cell.precision ?? 3;
      const sign = active.im >= 0 ? "+" : "-";
      const mag = Math.hypot(active.re, active.im);
      const deg = (Math.atan2(active.im, active.re) * 180) / Math.PI;
      rows.push(["z", `${active.re.toFixed(p)} ${sign} ${Math.abs(active.im).toFixed(p)}j`]);
      rows.push(["|z|", mag.toFixed(p)]);
      rows.push(["arg(z)", `${deg.toFixed(1)}°`]);
    } else {
      rows.push(["Value", `${formatNumberValue(active.re, cell.precision)}${cell.unit}`]);
    }
    renderKeyValueTooltip(ctx, rect, {
      anchorX: active.cx,
      anchorY: active.cy,
      accentColor: active.color,
      title: `M[${rLbl}, ${cLbl}]`,
      rows,
      highlightRowIndex: 0,
      font,
      alpha: 0.96,
    });
  }
}
