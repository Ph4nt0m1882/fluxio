/**
 * Zero-dependency safe recursive-descent LaTeX & standard math evaluator.
 * Shared by `Tex`↔`Plot` live curve resampling and `TexCalculator`.
 */

type Token = { kind: "NUM" | "IDENT" | "CMD" | "OP"; val: string };

const BUILTIN_FUNCS: Record<string, (v: number) => number> = {
  sin: Math.sin,
  cos: Math.cos,
  tan: Math.tan,
  asin: Math.asin,
  arcsin: Math.asin,
  acos: Math.acos,
  arccos: Math.acos,
  atan: Math.atan,
  arctan: Math.atan,
  sinh: Math.sinh,
  cosh: Math.cosh,
  tanh: Math.tanh,
  exp: Math.exp,
  ln: Math.log,
  log: Math.log10,
  log10: Math.log10,
  log2: Math.log2,
  sqrt: Math.sqrt,
  abs: Math.abs,
  floor: Math.floor,
  ceil: Math.ceil,
};

const BUILTIN_CONSTS: Record<string, number> = {
  pi: Math.PI,
  e: Math.E,
  tau: Math.PI * 2,
};

function tokenizeMath(src: string): Token[] {
  const s = src.replace(/−/g, "-").replace(/·/g, "*").replace(/×/g, "*");
  const out: Token[] = [];
  let i = 0;
  const n = s.length;
  while (i < n) {
    const c = s[i]!;
    if (c === " " || c === "\t" || c === "\r" || c === "\n" || c === "~") {
      i++;
      continue;
    }
    if (c === "\\") {
      i++;
      if (i >= n) break;
      const ch = s[i]!;
      if (!/[A-Za-z]/.test(ch)) {
        if (!",;:! ".includes(ch)) out.push({ kind: "OP", val: ch });
        i++;
        continue;
      }
      const start = i;
      while (i < n && /[A-Za-z]/.test(s[i]!)) i++;
      const cmd = s.slice(start, i);
      if (cmd === "left" || cmd === "right" || cmd === "quad" || cmd === "qquad" || cmd === "displaystyle") {
        continue;
      }
      if (cmd === "cdot" || cmd === "times") out.push({ kind: "OP", val: "*" });
      else if (cmd === "div") out.push({ kind: "OP", val: "/" });
      else out.push({ kind: "CMD", val: cmd });
      continue;
    }
    if (/[0-9]/.test(c) || (c === "." && i + 1 < n && /[0-9]/.test(s[i + 1]!))) {
      const start = i;
      while (i < n && (/[0-9]/.test(s[i]!) || s[i] === ".")) i++;
      out.push({ kind: "NUM", val: s.slice(start, i) });
      continue;
    }
    if (/[A-Za-z]/.test(c)) {
      const start = i;
      while (i < n && /[A-Za-z0-9_]/.test(s[i]!)) i++;
      const word = s.slice(start, i);
      if (
        word in BUILTIN_FUNCS ||
        word in BUILTIN_CONSTS ||
        word === "inf" ||
        word === "infty" ||
        (i < n && s[i] === "(")
      ) {
        out.push({ kind: "IDENT", val: word });
      } else {
        for (const ch of word) out.push({ kind: "IDENT", val: ch });
      }
      continue;
    }
    if ("+-*/^(){}[],|".includes(c)) {
      out.push({ kind: "OP", val: c });
    }
    i++;
  }
  return out;
}

class MathParser {
  private tokens: Token[];
  private pos = 0;
  private env: Record<string, number>;
  private userFuncs: Record<string, (x: number) => number>;

  constructor(
    src: string,
    env: Record<string, number>,
    userFuncs: Record<string, (x: number) => number>,
  ) {
    this.tokens = tokenizeMath(src);
    this.env = env;
    this.userFuncs = userFuncs;
  }

  private peek(): Token | undefined {
    return this.tokens[this.pos];
  }

  private consume(): Token {
    return this.tokens[this.pos++]!;
  }

  private matchOp(op: string): boolean {
    const t = this.peek();
    if (t && t.kind === "OP" && t.val === op) {
      this.pos++;
      return true;
    }
    return false;
  }

  parse(): number {
    return this.parseAdd();
  }

  private parseAdd(): number {
    let val = this.parseMul();
    while (true) {
      const t = this.peek();
      if (t && t.kind === "OP" && t.val === "+") {
        this.consume();
        val += this.parseMul();
      } else if (t && t.kind === "OP" && t.val === "-") {
        this.consume();
        val -= this.parseMul();
      } else {
        break;
      }
    }
    return val;
  }

  private startsImplicitMul(): boolean {
    const t = this.peek();
    if (!t) return false;
    return t.kind === "NUM" || t.kind === "IDENT" || t.kind === "CMD" || (t.kind === "OP" && t.val === "(");
  }

  private parseMul(): number {
    let val = this.parseUnary();
    while (true) {
      const t = this.peek();
      if (t && t.kind === "OP" && t.val === "*") {
        this.consume();
        val *= this.parseUnary();
      } else if (t && t.kind === "OP" && t.val === "/") {
        this.consume();
        val /= this.parseUnary();
      } else if (this.startsImplicitMul()) {
        val *= this.parseUnary();
      } else {
        break;
      }
    }
    return val;
  }

  private parseUnary(): number {
    if (this.matchOp("+")) return this.parseUnary();
    if (this.matchOp("-")) return -this.parseUnary();
    return this.parsePow();
  }

  private parsePow(): number {
    const base = this.parsePrimary();
    if (this.matchOp("^")) {
      const exp = this.parseUnary();
      return Math.pow(base, exp);
    }
    return base;
  }

  private parseGroupArg(): number {
    if (this.matchOp("{")) {
      const v = this.parseAdd();
      this.matchOp("}");
      return v;
    }
    if (this.matchOp("(")) {
      const v = this.parseAdd();
      this.matchOp(")");
      return v;
    }
    return this.parsePrimary();
  }

  private parsePrimary(): number {
    const t = this.peek();
    if (!t) return NaN;
    if (t.kind === "NUM") {
      this.consume();
      return Number(t.val);
    }
    if (t.kind === "OP" && t.val === "(") {
      this.consume();
      const v = this.parseAdd();
      this.matchOp(")");
      return v;
    }
    if (t.kind === "OP" && t.val === "{") {
      this.consume();
      const v = this.parseAdd();
      this.matchOp("}");
      return v;
    }
    if (t.kind === "OP" && t.val === "|") {
      this.consume();
      const v = Math.abs(this.parseAdd());
      this.matchOp("|");
      return v;
    }
    if (t.kind === "CMD") {
      this.consume();
      if (t.val === "frac" || t.val === "dfrac" || t.val === "tfrac") {
        const num = this.parseGroupArg();
        const den = this.parseGroupArg();
        return num / den;
      }
      if (t.val === "sqrt") {
        let rootN = 2;
        if (this.matchOp("[")) {
          rootN = this.parseAdd();
          this.matchOp("]");
        }
        const body = this.parseGroupArg();
        return Math.pow(body, 1 / rootN);
      }
      if (t.val in BUILTIN_CONSTS) return BUILTIN_CONSTS[t.val]!;
      if (t.val === "infty" || t.val === "inf") return Infinity;
      if (t.val in BUILTIN_FUNCS) {
        let pow: number | null = null;
        if (this.matchOp("^")) pow = this.parseUnary();
        const arg = this.parseGroupArg();
        const r = BUILTIN_FUNCS[t.val]!(arg);
        return pow !== null ? Math.pow(r, pow) : r;
      }
      return NaN;
    }
    if (t.kind === "IDENT") {
      this.consume();
      if (this.peek()?.kind === "OP" && this.peek()?.val === "(") {
        this.consume();
        const arg = this.parseAdd();
        this.matchOp(")");
        if (t.val in this.userFuncs) return this.userFuncs[t.val]!(arg);
        if (t.val in BUILTIN_FUNCS) return BUILTIN_FUNCS[t.val]!(arg);
        return NaN;
      }
      if (t.val in this.env) return this.env[t.val]!;
      if (t.val in BUILTIN_CONSTS) return BUILTIN_CONSTS[t.val]!;
      return NaN;
    }
    return NaN;
  }
}

export function evalTexMath(
  expr: string,
  env: Record<string, number> = {},
  userFuncs: Record<string, (x: number) => number> = {},
): number {
  try {
    return new MathParser(expr, env, userFuncs).parse();
  } catch {
    return NaN;
  }
}

export function sampleTexFunction(
  expr: string,
  varName: string,
  xMin: number,
  xMax: number,
  nPoints = 220,
): { x: number[]; y: number[] } {
  const xs: number[] = [];
  const ys: number[] = [];
  if (!Number.isFinite(xMin) || !Number.isFinite(xMax) || xMax <= xMin) {
    return { x: xs, y: ys };
  }
  const n = Math.max(16, nPoints);
  const env: Record<string, number> = {};
  for (let i = 0; i < n; i++) {
    const xv = xMin + (xMax - xMin) * (i / (n - 1));
    env[varName] = xv;
    const yv = evalTexMath(expr, env);
    if (Number.isFinite(yv)) {
      xs.push(xv);
      ys.push(yv);
    }
  }
  return { x: xs, y: ys };
}
