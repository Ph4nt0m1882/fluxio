import type { GridRect } from "../layout";
import type { TexAstNode, TexCellSpec, TexLineSpec } from "../protocol";
import { MONOSPACE_STACK, rgbaString, smoothstep, type ResolvedCellStyle } from "../themes";
import { addRoundedRectSubpath, computeCardUiScale, renderCardSurfaceAndFrame } from "./base";

const MATH_SERIF_STACK = "'STIX Two Math', 'Cambria Math', Georgia, 'Times New Roman', serif";

export interface TexMetrics {
  width: number;
  ascent: number;
  descent: number;
}

export interface TexLineHitBox {
  lineId: string;
  index: number;
  raw: string;
  x: number;
  y: number;
  width: number;
  height: number;
}

export interface ActiveTexHoverLink {
  texCellId: string;
  lineId: string;
  kind: "fn_def" | "fn_eval" | "integral_eval";
  fnName: string;
  x?: number;
  y?: number;
  a?: number;
  b?: number;
  value?: number;
}

const texLineHitRegistry = new Map<string, TexLineHitBox[]>();
let activeTexHoverLink: ActiveTexHoverLink | null = null;
let texHoverChanged = false;

export function getActiveTexHoverLink(): ActiveTexHoverLink | null {
  return activeTexHoverLink;
}

export function setActiveTexHoverLink(link: ActiveTexHoverLink | null): void {
  const prev = activeTexHoverLink;
  const same =
    (prev === null && link === null) ||
    (prev !== null &&
      link !== null &&
      prev.texCellId === link.texCellId &&
      prev.lineId === link.lineId &&
      prev.kind === link.kind &&
      prev.fnName === link.fnName &&
      prev.x === link.x &&
      prev.y === link.y &&
      prev.a === link.a &&
      prev.b === link.b);
  if (!same) {
    activeTexHoverLink = link;
    texHoverChanged = true;
  }
}

export function consumeTexHoverChanged(): boolean {
  const v = texHoverChanged;
  texHoverChanged = false;
  return v;
}

export function getTexHoveredLine(
  cellId: string,
  worldX: number,
  worldY: number,
): TexLineHitBox | null {
  const boxes = texLineHitRegistry.get(cellId);
  if (!boxes) return null;
  for (const b of boxes) {
    if (
      worldX >= b.x &&
      worldX <= b.x + b.width &&
      worldY >= b.y &&
      worldY <= b.y + b.height
    ) {
      return b;
    }
  }
  return null;
}

function setMathFont(
  ctx: CanvasRenderingContext2D,
  size: number,
  style: "italic" | "upright" | "bold",
  isMono: boolean,
  bodyFont: string,
): void {
  const px = Math.max(8, size);
  const weight = style === "bold" ? "700" : "400";
  const fstyle = style === "italic" ? "italic" : "normal";
  const fam = isMono ? MONOSPACE_STACK : style === "italic" ? MATH_SERIF_STACK : bodyFont;
  ctx.font = `${fstyle} ${weight} ${px.toFixed(1)}px ${fam}`;
}

export function measureTexAst(
  ctx: CanvasRenderingContext2D,
  node: TexAstNode,
  size: number,
  isMono: boolean,
  bodyFont: string,
): TexMetrics {
  switch (node.type) {
    case "row": {
      let w = 0;
      let asc = size * 0.72;
      let desc = size * 0.25;
      for (const it of node.items) {
        const m = measureTexAst(ctx, it, size, isMono, bodyFont);
        const pad =
          it.type === "sym" && it.bin
            ? size * 0.22
            : it.type === "sym" && it.op
              ? size * 0.12
              : 0;
        w += m.width + pad * 2;
        if (m.ascent > asc) asc = m.ascent;
        if (m.descent > desc) desc = m.descent;
      }
      return { width: w, ascent: asc, descent: desc };
    }
    case "sym":
    case "text": {
      const val = node.value;
      const big = node.type === "sym" && Boolean(node.big) && val.length === 1;
      const effSz = big ? size * 1.45 : size;
      const st = node.style === "italic" || node.style === "bold" ? node.style : "upright";
      setMathFont(ctx, effSz, st, isMono, bodyFont);
      const tw = val ? ctx.measureText(val).width : 0;
      return { width: tw, ascent: effSz * 0.78, descent: effSz * 0.26 };
    }
    case "space":
      return { width: Math.max(0, node.em * size), ascent: size * 0.5, descent: 0 };
    case "color":
      return measureTexAst(ctx, node.body, size, isMono, bodyFont);
    case "accent": {
      const bm = measureTexAst(ctx, node.body, size, isMono, bodyFont);
      if (node.accent === "underline") {
        return { width: bm.width, ascent: bm.ascent, descent: bm.descent + size * 0.2 };
      }
      return {
        width: Math.max(bm.width, size * 0.45),
        ascent: bm.ascent + size * 0.28,
        descent: bm.descent,
      };
    }
    case "frac": {
      const subSz = Math.max(9, size * 0.8);
      const nm = measureTexAst(ctx, node.num, subSz, isMono, bodyFont);
      const dm = measureTexAst(ctx, node.den, subSz, isMono, bodyFont);
      const axisY = size * 0.28;
      const gap = size * 0.14;
      return {
        width: Math.max(nm.width, dm.width) + size * 0.3,
        ascent: axisY + gap + nm.ascent + nm.descent,
        descent: Math.max(size * 0.25, gap + dm.ascent + dm.descent - axisY),
      };
    }
    case "sqrt": {
      const bm = measureTexAst(ctx, node.body, size, isMono, bodyFont);
      let hookW = size * 0.55;
      if (node.index) {
        const im = measureTexAst(ctx, node.index, Math.max(8, size * 0.56), isMono, bodyFont);
        hookW = Math.max(hookW, im.width + size * 0.25);
      }
      return {
        width: hookW + bm.width + size * 0.18,
        ascent: bm.ascent + size * 0.24,
        descent: bm.descent + size * 0.05,
      };
    }
    case "script": {
      const bm = measureTexAst(ctx, node.base, size, isMono, bodyFont);
      const scrSz = Math.max(8, size * 0.64);
      const sm = node.sub
        ? measureTexAst(ctx, node.sub, scrSz, isMono, bodyFont)
        : { width: 0, ascent: 0, descent: 0 };
      const pm = node.sup
        ? measureTexAst(ctx, node.sup, scrSz, isMono, bodyFont)
        : { width: 0, ascent: 0, descent: 0 };
      if (node.limits) {
        return {
          width: Math.max(bm.width, sm.width, pm.width) + size * 0.1,
          ascent: bm.ascent + (node.sup ? pm.ascent + pm.descent + size * 0.1 : 0),
          descent: bm.descent + (node.sub ? sm.ascent + sm.descent + size * 0.1 : 0),
        };
      }
      return {
        width: bm.width + Math.max(sm.width, pm.width) + size * 0.06,
        ascent: node.sup ? Math.max(bm.ascent, size * 0.42 + pm.ascent) : bm.ascent,
        descent: node.sub ? Math.max(bm.descent, size * 0.28 + sm.descent) : bm.descent,
      };
    }
    case "delim": {
      const bm = measureTexAst(ctx, node.body, size, isMono, bodyFont);
      const dw = size * 0.34;
      return {
        width: (node.left ? dw : 0) + bm.width + (node.right ? dw : 0) + size * 0.08,
        ascent: bm.ascent + size * 0.08,
        descent: bm.descent + size * 0.08,
      };
    }
    case "matrix": {
      if (node.rows.length === 0) {
        return { width: size, ascent: size * 0.7, descent: size * 0.25 };
      }
      const subSz = Math.max(9, size * 0.86);
      const nCols = Math.max(...node.rows.map((r) => r.length));
      const colW = new Array<number>(nCols).fill(0);
      let totalH = 0;
      for (const r of node.rows) {
        let rh = subSz * 1.1;
        r.forEach((cnode, ci) => {
          const cm = measureTexAst(ctx, cnode, subSz, isMono, bodyFont);
          if (cm.width > colW[ci]!) colW[ci] = cm.width;
          rh = Math.max(rh, cm.ascent + cm.descent + subSz * 0.24);
        });
        totalH += rh;
      }
      const colGap = size * 0.55;
      const totalW = colW.reduce((a, b) => a + b, 0) + Math.max(0, nCols - 1) * colGap;
      const lw = node.left ? size * 0.42 : 0;
      const rw = node.right ? size * 0.42 : 0;
      const axisY = size * 0.28;
      return {
        width: lw + totalW + rw + size * 0.16,
        ascent: totalH * 0.5 + axisY,
        descent: Math.max(size * 0.25, totalH * 0.5 - axisY),
      };
    }
  }
}

function drawStretchyDelim(
  ctx: CanvasRenderingContext2D,
  ch: string,
  x: number,
  top: number,
  bottom: number,
  w: number,
  strokeStyle: string,
  lw: number,
): void {
  if (!ch) return;
  const h = Math.max(4, bottom - top);
  const mid = 0.5 * (top + bottom);
  const cx = x + w * 0.5;
  ctx.save();
  ctx.strokeStyle = strokeStyle;
  ctx.lineWidth = lw;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";
  ctx.beginPath();
  if (ch === "|") {
    ctx.moveTo(cx, top);
    ctx.lineTo(cx, bottom);
  } else if (ch === "‖") {
    ctx.moveTo(cx - lw * 1.1, top);
    ctx.lineTo(cx - lw * 1.1, bottom);
    ctx.moveTo(cx + lw * 1.1, top);
    ctx.lineTo(cx + lw * 1.1, bottom);
  } else if (ch === "[") {
    ctx.moveTo(x + w * 0.85, top);
    ctx.lineTo(x + w * 0.25, top);
    ctx.lineTo(x + w * 0.25, bottom);
    ctx.lineTo(x + w * 0.85, bottom);
  } else if (ch === "]") {
    ctx.moveTo(x + w * 0.15, top);
    ctx.lineTo(x + w * 0.75, top);
    ctx.lineTo(x + w * 0.75, bottom);
    ctx.lineTo(x + w * 0.15, bottom);
  } else if (ch === "(" || ch === ")") {
    const sign = ch === "(" ? 1 : -1;
    ctx.moveTo(cx + sign * w * 0.32, top);
    ctx.quadraticCurveTo(cx - sign * w * 0.36, mid, cx + sign * w * 0.32, bottom);
  } else if (ch === "{" || ch === "}") {
    const sign = ch === "{" ? 1 : -1;
    ctx.moveTo(cx + sign * w * 0.32, top);
    ctx.quadraticCurveTo(cx, top, cx, top + h * 0.16);
    ctx.lineTo(cx, mid - h * 0.09);
    ctx.quadraticCurveTo(cx, mid, cx - sign * w * 0.32, mid);
    ctx.quadraticCurveTo(cx, mid, cx, mid + h * 0.09);
    ctx.lineTo(cx, bottom - h * 0.16);
    ctx.quadraticCurveTo(cx, bottom, cx + sign * w * 0.32, bottom);
  } else if (ch === "⟨" || ch === "⟩") {
    const sign = ch === "⟨" ? 1 : -1;
    ctx.moveTo(cx + sign * w * 0.32, top);
    ctx.lineTo(cx - sign * w * 0.28, mid);
    ctx.lineTo(cx + sign * w * 0.32, bottom);
  }
  ctx.stroke();
  ctx.restore();
}

export function drawTexAst(
  ctx: CanvasRenderingContext2D,
  node: TexAstNode,
  x: number,
  baselineY: number,
  size: number,
  colorHex: string,
  alpha: number,
  isMono: boolean,
  bodyFont: string,
): number {
  const fillCol = rgbaString(colorHex, alpha);
  const lw = Math.max(1.1, size * 0.065);

  switch (node.type) {
    case "row": {
      let cx = x;
      for (const it of node.items) {
        const pad =
          it.type === "sym" && it.bin
            ? size * 0.22
            : it.type === "sym" && it.op
              ? size * 0.12
              : 0;
        cx += pad;
        cx += drawTexAst(ctx, it, cx, baselineY, size, colorHex, alpha, isMono, bodyFont);
        cx += pad;
      }
      return cx - x;
    }
    case "sym":
    case "text": {
      const val = node.value;
      const big = node.type === "sym" && Boolean(node.big) && val.length === 1;
      const effSz = big ? size * 1.45 : size;
      const st = node.style === "italic" || node.style === "bold" ? node.style : "upright";
      setMathFont(ctx, effSz, st, isMono, bodyFont);
      ctx.fillStyle = fillCol;
      ctx.textAlign = "left";
      ctx.textBaseline = "alphabetic";
      const yOff = big ? effSz * 0.1 : 0;
      ctx.fillText(val, x, baselineY + yOff);
      return val ? ctx.measureText(val).width : 0;
    }
    case "space":
      return Math.max(0, node.em * size);
    case "color":
      return drawTexAst(
        ctx,
        node.body,
        x,
        baselineY,
        size,
        node.color || colorHex,
        alpha,
        isMono,
        bodyFont,
      );
    case "accent": {
      const bm = measureTexAst(ctx, node.body, size, isMono, bodyFont);
      drawTexAst(ctx, node.body, x, baselineY, size, colorHex, alpha, isMono, bodyFont);
      const ay = baselineY - bm.ascent - size * 0.08;
      ctx.save();
      ctx.strokeStyle = fillCol;
      ctx.fillStyle = fillCol;
      ctx.lineWidth = lw;
      ctx.lineCap = "round";
      ctx.beginPath();
      if (node.accent === "underline") {
        const uy = baselineY + bm.descent + size * 0.06;
        ctx.moveTo(x, uy);
        ctx.lineTo(x + bm.width, uy);
        ctx.stroke();
      } else if (node.accent === "bar" || node.accent === "overline") {
        ctx.moveTo(x, ay);
        ctx.lineTo(x + bm.width, ay);
        ctx.stroke();
      } else if (node.accent === "vec") {
        ctx.moveTo(x, ay);
        ctx.lineTo(x + bm.width, ay);
        ctx.moveTo(x + bm.width - size * 0.16, ay - size * 0.1);
        ctx.lineTo(x + bm.width, ay);
        ctx.lineTo(x + bm.width - size * 0.16, ay + size * 0.1);
        ctx.stroke();
      } else if (node.accent === "hat" || node.accent === "widehat") {
        ctx.moveTo(x, ay + size * 0.08);
        ctx.lineTo(x + bm.width * 0.5, ay - size * 0.12);
        ctx.lineTo(x + bm.width, ay + size * 0.08);
        ctx.stroke();
      } else if (node.accent === "tilde" || node.accent === "widetilde") {
        ctx.moveTo(x, ay + size * 0.04);
        ctx.bezierCurveTo(
          x + bm.width * 0.33,
          ay - size * 0.14,
          x + bm.width * 0.66,
          ay + size * 0.14,
          x + bm.width,
          ay - size * 0.04,
        );
        ctx.stroke();
      } else if (node.accent === "dot" || node.accent === "ddot") {
        const r = Math.max(1.2, size * 0.06);
        const xs =
          node.accent === "dot"
            ? [x + bm.width * 0.5]
            : [x + bm.width * 0.34, x + bm.width * 0.66];
        for (const dx of xs) {
          ctx.moveTo(dx + r, ay);
          ctx.arc(dx, ay, r, 0, Math.PI * 2);
        }
        ctx.fill();
      }
      ctx.restore();
      return Math.max(bm.width, size * 0.45);
    }
    case "frac": {
      const subSz = Math.max(9, size * 0.8);
      const nm = measureTexAst(ctx, node.num, subSz, isMono, bodyFont);
      const dm = measureTexAst(ctx, node.den, subSz, isMono, bodyFont);
      const w = Math.max(nm.width, dm.width) + size * 0.3;
      const barY = baselineY - size * 0.28;
      const gap = size * 0.14;
      drawTexAst(
        ctx,
        node.num,
        x + (w - nm.width) * 0.5,
        barY - gap - nm.descent,
        subSz,
        colorHex,
        alpha,
        isMono,
        bodyFont,
      );
      if (node.bar !== false) {
        ctx.save();
        ctx.strokeStyle = fillCol;
        ctx.lineWidth = lw;
        ctx.beginPath();
        ctx.moveTo(x + size * 0.06, barY);
        ctx.lineTo(x + w - size * 0.06, barY);
        ctx.stroke();
        ctx.restore();
      }
      drawTexAst(
        ctx,
        node.den,
        x + (w - dm.width) * 0.5,
        barY + gap + dm.ascent,
        subSz,
        colorHex,
        alpha,
        isMono,
        bodyFont,
      );
      return w;
    }
    case "sqrt": {
      const bm = measureTexAst(ctx, node.body, size, isMono, bodyFont);
      let hookW = size * 0.55;
      if (node.index) {
        const idxSz = Math.max(8, size * 0.56);
        const im = measureTexAst(ctx, node.index, idxSz, isMono, bodyFont);
        hookW = Math.max(hookW, im.width + size * 0.25);
        drawTexAst(
          ctx,
          node.index,
          x,
          baselineY - bm.ascent * 0.55,
          idxSz,
          colorHex,
          alpha,
          isMono,
          bodyFont,
        );
      }
      const topY = baselineY - bm.ascent - size * 0.14;
      const botY = baselineY + bm.descent * 0.55;
      ctx.save();
      ctx.strokeStyle = fillCol;
      ctx.lineWidth = lw;
      ctx.lineJoin = "round";
      ctx.lineCap = "round";
      ctx.beginPath();
      ctx.moveTo(x + hookW * 0.15, baselineY - bm.ascent * 0.25);
      ctx.lineTo(x + hookW * 0.45, botY);
      ctx.lineTo(x + hookW * 0.88, topY);
      ctx.lineTo(x + hookW + bm.width + size * 0.1, topY);
      ctx.stroke();
      ctx.restore();
      drawTexAst(ctx, node.body, x + hookW, baselineY, size, colorHex, alpha, isMono, bodyFont);
      return hookW + bm.width + size * 0.18;
    }
    case "script": {
      const bm = measureTexAst(ctx, node.base, size, isMono, bodyFont);
      const scrSz = Math.max(8, size * 0.64);
      const sm = node.sub
        ? measureTexAst(ctx, node.sub, scrSz, isMono, bodyFont)
        : { width: 0, ascent: 0, descent: 0 };
      const pm = node.sup
        ? measureTexAst(ctx, node.sup, scrSz, isMono, bodyFont)
        : { width: 0, ascent: 0, descent: 0 };
      if (node.limits) {
        const w = Math.max(bm.width, sm.width, pm.width) + size * 0.1;
        drawTexAst(ctx, node.base, x + (w - bm.width) * 0.5, baselineY, size, colorHex, alpha, isMono, bodyFont);
        if (node.sup) {
          drawTexAst(
            ctx,
            node.sup,
            x + (w - pm.width) * 0.5,
            baselineY - bm.ascent - pm.descent - size * 0.06,
            scrSz,
            colorHex,
            alpha,
            isMono,
            bodyFont,
          );
        }
        if (node.sub) {
          drawTexAst(
            ctx,
            node.sub,
            x + (w - sm.width) * 0.5,
            baselineY + bm.descent + sm.ascent + size * 0.06,
            scrSz,
            colorHex,
            alpha,
            isMono,
            bodyFont,
          );
        }
        return w;
      }
      drawTexAst(ctx, node.base, x, baselineY, size, colorHex, alpha, isMono, bodyFont);
      const sx = x + bm.width + size * 0.04;
      if (node.sup) {
        drawTexAst(ctx, node.sup, sx, baselineY - size * 0.42, scrSz, colorHex, alpha, isMono, bodyFont);
      }
      if (node.sub) {
        drawTexAst(ctx, node.sub, sx, baselineY + size * 0.26, scrSz, colorHex, alpha, isMono, bodyFont);
      }
      return bm.width + Math.max(sm.width, pm.width) + size * 0.06;
    }
    case "delim": {
      const bm = measureTexAst(ctx, node.body, size, isMono, bodyFont);
      const dw = size * 0.34;
      const top = baselineY - bm.ascent - size * 0.04;
      const bot = baselineY + bm.descent + size * 0.04;
      let cx = x;
      if (node.left) {
        drawStretchyDelim(ctx, node.left, cx, top, bot, dw, fillCol, lw);
        cx += dw;
      }
      cx += size * 0.04;
      drawTexAst(ctx, node.body, cx, baselineY, size, colorHex, alpha, isMono, bodyFont);
      cx += bm.width + size * 0.04;
      if (node.right) {
        drawStretchyDelim(ctx, node.right, cx, top, bot, dw, fillCol, lw);
        cx += dw;
      }
      return cx - x;
    }
    case "matrix": {
      if (node.rows.length === 0) return size;
      const subSz = Math.max(9, size * 0.86);
      const nCols = Math.max(...node.rows.map((r) => r.length));
      const colW = new Array<number>(nCols).fill(0);
      const rowH: number[] = [];
      const rowAsc: number[] = [];
      for (const r of node.rows) {
        let rh = subSz * 1.1;
        let ra = subSz * 0.72;
        r.forEach((cnode, ci) => {
          const cm = measureTexAst(ctx, cnode, subSz, isMono, bodyFont);
          if (cm.width > colW[ci]!) colW[ci] = cm.width;
          rh = Math.max(rh, cm.ascent + cm.descent + subSz * 0.24);
          if (cm.ascent > ra) ra = cm.ascent;
        });
        rowH.push(rh);
        rowAsc.push(ra);
      }
      const colGap = size * 0.55;
      const totalW = colW.reduce((a, b) => a + b, 0) + Math.max(0, nCols - 1) * colGap;
      const totalH = rowH.reduce((a, b) => a + b, 0);
      const dw = size * 0.42;
      const top = baselineY - size * 0.28 - totalH * 0.5;
      const bot = top + totalH;
      let cx = x;
      if (node.left) {
        drawStretchyDelim(ctx, node.left, cx, top, bot, dw, fillCol, lw);
        cx += dw;
      }
      cx += size * 0.08;
      let ry = top;
      node.rows.forEach((r, ri) => {
        const rb = ry + rowAsc[ri]! + subSz * 0.1;
        let rx = cx;
        r.forEach((cnode, ci) => {
          const cm = measureTexAst(ctx, cnode, subSz, isMono, bodyFont);
          drawTexAst(
            ctx,
            cnode,
            rx + (colW[ci]! - cm.width) * 0.5,
            rb,
            subSz,
            colorHex,
            alpha,
            isMono,
            bodyFont,
          );
          rx += colW[ci]! + colGap;
        });
        ry += rowH[ri]!;
      });
      cx += totalW + size * 0.08;
      if (node.right) {
        drawStretchyDelim(ctx, node.right, cx, top, bot, dw, fillCol, lw);
        cx += dw;
      }
      return cx - x;
    }
  }
}

export function renderTexChart(
  ctx: CanvasRenderingContext2D,
  cell: TexCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHoverProgress: number,
  pointerWorld: { x: number; y: number } | null,
): void {
  renderCardSurfaceAndFrame(ctx, rect, cs, rawHoverProgress);
  const eased = smoothstep(rawHoverProgress);
  const s = cs.font_scale * computeCardUiScale(rect.width, rect.height);
  const isRev = cs.variant === "reverse";
  const isMono = cs.variant === "text";
  const bodyFont = isMono ? MONOSPACE_STACK : cs.font;
  const inkHex = isRev ? cs.reverse_ink : cs.text;
  const mutedHex = isRev ? cs.reverse_ink : cs.muted;
  const accentHex = isRev ? cs.reverse_ink : cs.accent;

  const padX = 18 * s;
  let topY = rect.y + 18 * s;
  if (cell.label.trim()) {
    ctx.save();
    ctx.font = `700 ${Math.max(11, Math.round(13 * s))}px ${bodyFont}`;
    ctx.fillStyle = rgbaString(accentHex, 0.95);
    ctx.textAlign = "left";
    ctx.textBaseline = "top";
    ctx.fillText(cell.label.trim(), rect.x + padX, topY);
    ctx.restore();
    topY += 26 * s;
  }

  const lines: TexLineSpec[] = cell.lines;
  if (lines.length === 0) {
    texLineHitRegistry.delete(cell.id);
    return;
  }

  const baseSz = cell.font_size * s;
  const availW = Math.max(40, rect.width - padX * 2);
  const availH = Math.max(30, rect.y + rect.height - topY - 16 * s);
  const numW = cell.numbered ? 28 * s : 0;

  ctx.save();
  ctx.font = `400 ${Math.max(9, Math.round(11 * s))}px ${bodyFont}`;
  let maxNoteW = 0;
  for (const ln of lines) {
    if (ln.note.trim()) {
      maxNoteW = Math.max(maxNoteW, ctx.measureText(ln.note.trim()).width + 16 * s);
    }
  }
  ctx.restore();

  const mathAvailW = Math.max(30, availW - numW - maxNoteW - 8 * s);
  const rawMetrics = lines.map((ln) => measureTexAst(ctx, ln.ast, baseSz, isMono, bodyFont));
  const maxW = Math.max(1, ...rawMetrics.map((m) => m.width));
  const rawTotalH =
    rawMetrics.reduce((acc, m) => acc + m.ascent + m.descent, 0) +
    Math.max(0, lines.length - 1) * baseSz * Math.max(0.25, cell.line_spacing - 1);
  const fitScale = Math.min(1, mathAvailW / maxW, availH / Math.max(1, rawTotalH));
  const effSz = Math.max(9, baseSz * fitScale);

  const metrics = lines.map((ln) => measureTexAst(ctx, ln.ast, effSz, isMono, bodyFont));
  const gapY = effSz * Math.max(0.25, cell.line_spacing - 1);
  const totalH =
    metrics.reduce((acc, m) => acc + m.ascent + m.descent, 0) +
    Math.max(0, lines.length - 1) * gapY;
  let curY = topY + Math.max(0, (availH - totalH) * 0.5);

  const hitBoxes: TexLineHitBox[] = [];
  let hoveredSemanticLink: ActiveTexHoverLink | null = null;
  ctx.save();
  ctx.beginPath();
  ctx.rect(rect.x + 2, rect.y + 2, rect.width - 4, rect.height - 4);
  ctx.clip();

  lines.forEach((ln, idx) => {
    const m = metrics[idx]!;
    const rowH = m.ascent + m.descent;
    const baselineY = curY + m.ascent;
    const boxX = rect.x + padX - 6 * s;
    const boxY = curY - 4 * s;
    const boxW = rect.width - padX * 2 + 12 * s;
    const boxH = rowH + 8 * s;

    hitBoxes.push({
      lineId: ln.id,
      index: idx,
      raw: ln.raw,
      x: boxX,
      y: boxY,
      width: boxW,
      height: boxH,
    });

    const isHovered =
      eased > 0.01 &&
      pointerWorld !== null &&
      pointerWorld.x >= boxX &&
      pointerWorld.x <= boxX + boxW &&
      pointerWorld.y >= boxY &&
      pointerWorld.y <= boxY + boxH;

    if (isHovered && ln.semantic) {
      if (ln.semantic.kind === "fn_def") {
        hoveredSemanticLink = {
          texCellId: cell.id,
          lineId: ln.id,
          kind: "fn_def",
          fnName: ln.semantic.fn_name,
        };
      } else if (ln.semantic.kind === "fn_eval") {
        hoveredSemanticLink = {
          texCellId: cell.id,
          lineId: ln.id,
          kind: "fn_eval",
          fnName: ln.semantic.fn_name,
          x: ln.semantic.x,
          y: ln.semantic.y,
        };
      } else if (ln.semantic.kind === "integral_eval") {
        hoveredSemanticLink = {
          texCellId: cell.id,
          lineId: ln.id,
          kind: "integral_eval",
          fnName: ln.semantic.fn_name,
          a: ln.semantic.a,
          b: ln.semantic.b,
          value: ln.semantic.value,
        };
      }
    }

    if (ln.highlighted || isHovered) {
      ctx.beginPath();
      addRoundedRectSubpath(ctx, boxX, boxY, boxW, boxH, 7 * s);
      const fillOp = ln.highlighted ? (isRev ? 0.18 : 0.14) : 0.09 * eased;
      const strokeOp = ln.highlighted ? 0.48 : 0.34 * eased;
      ctx.fillStyle = rgbaString(ln.color ?? accentHex, fillOp);
      ctx.fill();
      ctx.strokeStyle = rgbaString(ln.color ?? accentHex, strokeOp);
      ctx.lineWidth = 1;
      ctx.stroke();
    }

    if (cell.numbered) {
      ctx.font = `700 ${Math.max(9, Math.round(11 * s))}px ${MONOSPACE_STACK}`;
      ctx.fillStyle = rgbaString(mutedHex, 0.72);
      ctx.textAlign = "left";
      ctx.textBaseline = "alphabetic";
      ctx.fillText(`(${idx + 1})`, rect.x + padX, baselineY);
    }

    const mathLeft = rect.x + padX + numW;
    const mx =
      cell.align === "left"
        ? mathLeft
        : cell.align === "right"
          ? mathLeft + mathAvailW - m.width
          : mathLeft + (mathAvailW - m.width) * 0.5;

    drawTexAst(
      ctx,
      ln.ast,
      mx,
      baselineY,
      effSz,
      ln.color ?? inkHex,
      cs.text_opacity,
      isMono,
      bodyFont,
    );

    if (ln.note.trim()) {
      ctx.font = `400 ${Math.max(9, Math.round(11 * s))}px ${bodyFont}`;
      ctx.fillStyle = rgbaString(mutedHex, 0.78);
      ctx.textAlign = "right";
      ctx.textBaseline = "alphabetic";
      ctx.fillText(ln.note.trim(), rect.x + rect.width - padX, baselineY);
    }

    curY += rowH + gapY;
  });

  ctx.restore();
  texLineHitRegistry.set(cell.id, hitBoxes);
  if (hoveredSemanticLink) {
    setActiveTexHoverLink(hoveredSemanticLink);
  } else if (activeTexHoverLink && activeTexHoverLink.texCellId === cell.id) {
    setActiveTexHoverLink(null);
  }
}
