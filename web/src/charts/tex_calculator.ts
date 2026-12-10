import type { GridRect } from "../layout";
import type { TexCalculatorCellSpec, TexCalculatorLineSpec } from "../protocol";
import { MONOSPACE_STACK, rgbaString, smoothstep, type ResolvedCellStyle } from "../themes";
import { resetAllAxis2DPanZooms } from "./axis2d";
import { addRoundedRectSubpath, computeCardUiScale, renderCardSurfaceAndFrame } from "./base";
import { checkTexMathSyntax, evalTexMath } from "./math_eval";
import {
  drawTexAst,
  measureTexAst,
  setActiveTexHoverLink,
  type ActiveTexHoverLink,
} from "./tex";
import { parseTexAstClient } from "./tex_parser";

export interface LiveTexFunctionEntry {
  varName: string;
  expr: string;
}

export interface TexCalcHitTarget {
  cellId: string;
  kind: "line" | "add" | "delete";
  lineIndex: number;
  x: number;
  y: number;
  width: number;
  height: number;
}

const liveTexFunctions = new Map<string, Map<string, LiveTexFunctionEntry>>();
const calcHitRegistry = new Map<string, TexCalcHitTarget[]>();

export function getLiveTexFunctionExpr(
  texCellId: string,
  fnName: string,
): LiveTexFunctionEntry | null {
  return liveTexFunctions.get(texCellId)?.get(fnName) ?? null;
}

export function hitTestTexCalculatorTarget(
  worldX: number,
  worldY: number,
): TexCalcHitTarget | null {
  for (const list of calcHitRegistry.values()) {
    for (let i = list.length - 1; i >= 0; i--) {
      const t = list[i]!;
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

function formatCalcResult(v: number): string {
  if (!Number.isFinite(v)) return v > 0 ? "∞" : v < 0 ? "−∞" : "NaN";
  if (Math.abs(v) < 1e-12) return "0";
  if (Math.abs(v - Math.round(v)) < 1e-9 && Math.abs(v) < 1e12) {
    return String(Math.round(v));
  }
  if (Math.abs(v) >= 1e6 || Math.abs(v) < 1e-4) return v.toPrecision(4);
  return Number(v.toFixed(4)).toString();
}

function simpsonClient(fn: (x: number) => number, a: number, b: number, n = 80): number {
  if (a === b) return 0;
  const fa = fn(a);
  const fb = fn(b);
  if (!Number.isFinite(fa) || !Number.isFinite(fb) || Math.abs(fa) > 1e9 || Math.abs(fb) > 1e9) {
    return NaN;
  }
  const h = (b - a) / n;
  let acc = fa + fb;
  for (let i = 1; i < n; i++) {
    const yi = fn(a + i * h);
    if (!Number.isFinite(yi) || Math.abs(yi) > 1e9) return NaN;
    acc += (i % 2 === 1 ? 4 : 2) * yi;
  }
  // Also probe near zero if [a, b] straddles 0 (catches poles like 5/x on [-2, 2]!)
  if ((a <= 0 && b >= 0) || (b <= 0 && a >= 0)) {
    const yZero = fn(0);
    if (!Number.isFinite(yZero) || Math.abs(yZero) > 1e9) return NaN;
  }
  return (acc * h) / 3;
}

/**
 * Re-evaluate every line in a `TexCalculatorCellSpec` top-to-bottom:
 * updates `ast`, `calculated`, `is_error`, `semantic`, and broadcasts live function definitions to linked `Plot` cells!
 */
export function recomputeTexCalculatorCell(
  cell: TexCalculatorCellSpec,
  fromUserEdit = false,
): void {
  const prevFnMap = liveTexFunctions.get(cell.id);
  const varsEnv: Record<string, number> = {};
  const userFuncs: Record<string, (x: number) => number> = {};
  const invalidFuncs = new Set<string>();
  const fnMap = new Map<string, LiveTexFunctionEntry>();

  for (const ln of cell.lines) {
    const combined = `${ln.default}${ln.edited}`.trim();
    ln.raw = combined;
    ln.display_raw = combined;
    ln.calculated = null;
    ln.is_error = false;
    ln.semantic = null;

    // 1. Definite integral `\int_a^b body dx =`
    const mInt = combined.match(
      /^\s*\\int_\{?([^\s^]+?)\}?\^\{?([^\s]+?)\}?\s*(.+?)\s*(?:\\,)?d([A-Za-z])\s*=\s*$/,
    );
    if (mInt) {
      const aVal = evalTexMath(mInt[1]!, varsEnv, userFuncs);
      const bVal = evalTexMath(mInt[2]!, varsEnv, userFuncs);
      const bodyStr = mInt[3]!.trim();
      const ivar = mInt[4]!;
      const snapV = { ...varsEnv };
      const snapF = { ...userFuncs };
      const mRef = bodyStr.match(/\b([A-Za-z][A-Za-z0-9_]*)\s*\(/);
      const refInvalid = Boolean(mRef && invalidFuncs.has(mRef[1]!));
      const syntaxOk =
        !refInvalid &&
        Number.isFinite(aVal) &&
        Number.isFinite(bVal) &&
        checkTexMathSyntax(bodyStr, [ivar, ...Object.keys(snapV)], snapF);
      if (!syntaxOk) {
        ln.calculated = "\\text{undefined}";
        ln.is_error = true;
      } else {
        const val = simpsonClient(
          (xv) => evalTexMath(bodyStr, { ...snapV, [ivar]: xv }, snapF),
          aVal,
          bVal,
        );
        if (Number.isFinite(val)) {
          ln.calculated = formatCalcResult(val);
          const fnRef =
            mRef && mRef[1]! in userFuncs
              ? mRef[1]!
              : fnMap.size > 0
                ? Array.from(fnMap.keys())[0]!
                : "f";
          ln.semantic = {
            kind: "integral_eval",
            fn_name: fnRef,
            a: aVal,
            b: bVal,
            value: val,
            auto_completed: true,
          };
        } else {
          ln.calculated = "\\text{undefined}";
          ln.is_error = true;
        }
      }
      ln.ast = parseTexAstClient(combined || "\\text{...}");
      continue;
    }

    // 2. Function definition `f(x) = expr` or evaluation `f(5) =`
    const mFn = combined.match(/^\s*([A-Za-z][A-Za-z0-9_]*)\s*\(([^()]+)\)\s*=\s*(.*)$/);
    if (mFn) {
      const fnName = mFn[1]!;
      const argStr = mFn[2]!.trim();
      const rhsStr = mFn[3]!.trim();
      const isSingleVar =
        /^[A-Za-z]$/.test(argStr) && !(argStr in varsEnv) && argStr !== "e";
      if (isSingleVar) {
        const snapV = { ...varsEnv };
        const snapF = { ...userFuncs };
        if (rhsStr.length > 0) {
          const ok = checkTexMathSyntax(rhsStr, [argStr, ...Object.keys(snapV)], snapF);
          if (ok) {
            userFuncs[fnName] = (xv: number) =>
              evalTexMath(rhsStr, { ...snapV, [argStr]: xv }, snapF);
            fnMap.set(fnName, { varName: argStr, expr: rhsStr });
          } else {
            invalidFuncs.add(fnName);
            fnMap.set(fnName, { varName: argStr, expr: "" });
            ln.calculated = "\\text{error}";
            ln.is_error = true;
          }
        } else {
          fnMap.set(fnName, { varName: argStr, expr: "" });
        }
        ln.semantic = {
          kind: "fn_def",
          fn_name: fnName,
          var: argStr,
          expr: rhsStr,
        };
        ln.ast = parseTexAstClient(combined || "\\text{...}");
        continue;
      } else if (fnName in userFuncs || invalidFuncs.has(fnName)) {
        if (!rhsStr) {
          if (invalidFuncs.has(fnName)) {
            ln.calculated = "\\text{undefined}";
            ln.is_error = true;
          } else {
            const xVal = evalTexMath(argStr, varsEnv, userFuncs);
            const yVal = Number.isFinite(xVal) ? userFuncs[fnName]!(xVal) : NaN;
            if (Number.isFinite(xVal) && Number.isFinite(yVal)) {
              ln.calculated = formatCalcResult(yVal);
              ln.semantic = {
                kind: "fn_eval",
                fn_name: fnName,
                x: xVal,
                y: yVal,
                auto_completed: true,
              };
            } else {
              ln.calculated = "\\text{undefined}";
              ln.is_error = true;
            }
          }
        }
        ln.ast = parseTexAstClient(combined || "\\text{...}");
        continue;
      }
    }

    // 3. Trailing `=` generic expression (`5 + 2 =` or `5 / 0 =`)
    if (combined.endsWith("=")) {
      const lhs = combined.slice(0, -1).trim();
      if (lhs) {
        const syntaxOk = checkTexMathSyntax(lhs, Object.keys(varsEnv), userFuncs);
        if (!syntaxOk) {
          ln.calculated = "\\text{error}";
          ln.is_error = true;
        } else {
          const val = evalTexMath(lhs, varsEnv, userFuncs);
          if (Number.isFinite(val)) {
            ln.calculated = formatCalcResult(val);
            ln.semantic = {
              kind: "expr_eval",
              value: val,
              auto_completed: true,
            };
          } else {
            ln.calculated = "\\text{undefined}";
            ln.is_error = true;
          }
        }
      }
      ln.ast = parseTexAstClient(combined || "\\text{...}");
      continue;
    }

    // 4. Scalar variable (`a = 3`)
    const mVar = combined.match(/^\s*([A-Za-z])\s*=\s*(.+)$/);
    if (mVar) {
      const rhsV = mVar[2]!.trim();
      if (checkTexMathSyntax(rhsV, Object.keys(varsEnv), userFuncs)) {
        const v = evalTexMath(rhsV, varsEnv, userFuncs);
        if (Number.isFinite(v)) varsEnv[mVar[1]!] = v;
        else {
          ln.calculated = "\\text{undefined}";
          ln.is_error = true;
        }
      } else if (rhsV.length > 0) {
        ln.calculated = "\\text{error}";
        ln.is_error = true;
      }
    }

    ln.ast = parseTexAstClient(combined || "\\text{...}");
  }

  // If a function formula changed due to user editing, reset stale Axis2D pan/zoom so the new curve is auto-framed!
  if (fromUserEdit) {
    let formulaChanged = false;
    for (const [k, v] of fnMap.entries()) {
      if (prevFnMap?.get(k)?.expr !== v.expr) {
        formulaChanged = true;
        break;
      }
    }
    if (formulaChanged) {
      resetAllAxis2DPanZooms();
    }
  }

  liveTexFunctions.set(cell.id, fnMap);
}

export function renderTexCalculatorChart(
  ctx: CanvasRenderingContext2D,
  cell: TexCalculatorCellSpec,
  rect: GridRect,
  cs: ResolvedCellStyle,
  rawHoverProgress: number,
  pointerWorld: { x: number; y: number } | null,
  activeEditLineIdx: number | null = null,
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
  let topY = rect.y + 16 * s;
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

  const lines: TexCalculatorLineSpec[] = cell.lines;
  const footerH = cell.add ? 34 * s : 12 * s;
  const availW = Math.max(40, rect.width - padX * 2);
  const availH = Math.max(30, rect.y + rect.height - topY - footerH - 8 * s);
  const numW = cell.numbered ? 28 * s : 0;
  const baseSz = cell.font_size * s;

  const rawMetrics = lines.map((ln) => {
    const baseM = measureTexAst(ctx, ln.ast, baseSz, isMono, bodyFont);
    if (ln.calculated) {
      const cAst = parseTexAstClient(ln.calculated);
      const cm = measureTexAst(ctx, cAst, baseSz, isMono, bodyFont);
      return {
        width: baseM.width + baseSz * 0.35 + cm.width,
        ascent: Math.max(baseM.ascent, cm.ascent),
        descent: Math.max(baseM.descent, cm.descent),
      };
    }
    return baseM;
  });

  const maxW = Math.max(1, ...rawMetrics.map((m) => m.width));
  const rawTotalH =
    rawMetrics.reduce((acc, m) => acc + m.ascent + m.descent, 0) +
    Math.max(0, lines.length - 1) * baseSz * Math.max(0.3, cell.line_spacing - 1);
  const fitScale = Math.min(1, (availW - numW - 28 * s) / maxW, availH / Math.max(1, rawTotalH));
  const effSz = Math.max(10, baseSz * fitScale);

  const metrics = lines.map((ln) => {
    const baseM = measureTexAst(ctx, ln.ast, effSz, isMono, bodyFont);
    const calcAst = ln.calculated ? parseTexAstClient(ln.calculated) : null;
    const calcM = calcAst ? measureTexAst(ctx, calcAst, effSz, isMono, bodyFont) : null;
    return {
      baseM,
      calcAst,
      calcM,
      totalW: baseM.width + (calcM ? effSz * 0.35 + calcM.width : 0),
      ascent: Math.max(baseM.ascent, calcM?.ascent ?? 0),
      descent: Math.max(baseM.descent, calcM?.descent ?? 0),
    };
  });

  const gapY = effSz * Math.max(0.32, cell.line_spacing - 1);
  const totalH =
    metrics.reduce((acc, m) => acc + m.ascent + m.descent, 0) +
    Math.max(0, lines.length - 1) * gapY;
  let curY = topY + Math.max(0, (availH - totalH) * 0.35);

  const hits: TexCalcHitTarget[] = [];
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
    const boxY = curY - 5 * s;
    const boxW = rect.width - padX * 2 + 12 * s;
    const boxH = rowH + 10 * s;

    if (ln.editable) {
      hits.push({
        cellId: cell.id,
        kind: "line",
        lineIndex: idx,
        x: boxX,
        y: boxY,
        width: boxW - (ln.user_added ? 24 * s : 0),
        height: boxH,
      });
    }

    const isEditing = activeEditLineIdx === idx;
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

    // Subtle row surface for editable / hovered / actively edited lines
    if (isEditing || isHovered || ln.editable) {
      ctx.beginPath();
      addRoundedRectSubpath(ctx, boxX, boxY, boxW, boxH, 7 * s);
      const fillOp = isEditing ? 0.16 : isHovered ? 0.1 : 0.04;
      const strokeOp = isEditing ? 0.78 : isHovered ? 0.42 : 0.16;
      ctx.fillStyle = rgbaString(ln.color ?? accentHex, fillOp);
      ctx.fill();
      ctx.strokeStyle = rgbaString(ln.color ?? accentHex, strokeOp);
      ctx.lineWidth = isEditing ? 1.5 : 1;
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
      cell.align === "center"
        ? mathLeft + Math.max(0, (availW - numW - m.totalW) * 0.5)
        : cell.align === "right"
          ? mathLeft + Math.max(0, availW - numW - m.totalW)
          : mathLeft;

    // 1. Draw base expression (`default + edited`)
    const drawnW = drawTexAst(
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

    // 2. Draw `calculated` result: muted/ghost gray while editing, solid full ink once committed (or soft rose on error/undefined)!
    if (m.calcAst) {
      const calcAlpha = ln.is_error
        ? ln.committed
          ? 0.94
          : 0.62
        : ln.committed
          ? cs.text_opacity
          : 0.44;
      const calcCol = ln.is_error
        ? "#f43f5e"
        : ln.committed
          ? (ln.color ?? inkHex)
          : mutedHex;
      drawTexAst(
        ctx,
        m.calcAst,
        mx + drawnW + effSz * 0.32,
        baselineY,
        ln.is_error ? effSz * 0.86 : effSz,
        calcCol,
        calcAlpha,
        isMono,
        bodyFont,
      );
    }

    // 3. Right-hand edit hint or delete button on user-added lines
    if (ln.user_added) {
      const delW = 18 * s;
      const delX = boxX + boxW - delW - 4 * s;
      const delY = boxY + (boxH - delW) * 0.5;
      hits.push({
        cellId: cell.id,
        kind: "delete",
        lineIndex: idx,
        x: delX,
        y: delY,
        width: delW,
        height: delW,
      });
      ctx.font = `700 ${Math.max(10, Math.round(12 * s))}px ${bodyFont}`;
      ctx.fillStyle = rgbaString(mutedHex, isHovered ? 0.9 : 0.55);
      ctx.textAlign = "center";
      ctx.textBaseline = "middle";
      ctx.fillText("×", delX + delW * 0.5, delY + delW * 0.5);
    } else if (ln.editable && (isHovered || isEditing)) {
      ctx.font = `600 ${Math.max(9, Math.round(10 * s))}px ${bodyFont}`;
      ctx.fillStyle = rgbaString(accentHex, 0.85);
      ctx.textAlign = "right";
      ctx.textBaseline = "middle";
      ctx.fillText(isEditing ? "editing…" : "click to edit", boxX + boxW - 8 * s, boxY + boxH * 0.5);
    } else if (ln.note.trim()) {
      ctx.font = `400 ${Math.max(9, Math.round(11 * s))}px ${bodyFont}`;
      ctx.fillStyle = rgbaString(mutedHex, 0.72);
      ctx.textAlign = "right";
      ctx.textBaseline = "alphabetic";
      ctx.fillText(ln.note.trim(), boxX + boxW - 6 * s, baselineY);
    }

    curY += rowH + gapY;
  });

  // `+ Add line` pill button when `cell.add === true`
  if (cell.add) {
    const btnW = 92 * s;
    const btnH = 24 * s;
    const btnX = rect.x + padX - 4 * s;
    const btnY = rect.y + rect.height - btnH - 10 * s;
    hits.push({
      cellId: cell.id,
      kind: "add",
      lineIndex: lines.length,
      x: btnX,
      y: btnY,
      width: btnW,
      height: btnH,
    });
    const overAdd =
      pointerWorld !== null &&
      pointerWorld.x >= btnX &&
      pointerWorld.x <= btnX + btnW &&
      pointerWorld.y >= btnY &&
      pointerWorld.y <= btnY + btnH;
    ctx.beginPath();
    addRoundedRectSubpath(ctx, btnX, btnY, btnW, btnH, 6 * s);
    ctx.fillStyle = rgbaString(accentHex, overAdd ? 0.24 : 0.12);
    ctx.fill();
    ctx.strokeStyle = rgbaString(accentHex, overAdd ? 0.75 : 0.42);
    ctx.lineWidth = 1;
    ctx.stroke();
    ctx.font = `600 ${Math.max(10, Math.round(11 * s))}px ${bodyFont}`;
    ctx.fillStyle = rgbaString(accentHex, 0.96);
    ctx.textAlign = "center";
    ctx.textBaseline = "middle";
    ctx.fillText("+ Add line", btnX + btnW * 0.5, btnY + btnH * 0.5);
  }

  ctx.restore();
  calcHitRegistry.set(cell.id, hits);
  if (hoveredSemanticLink) {
    setActiveTexHoverLink(hoveredSemanticLink);
  }
}
