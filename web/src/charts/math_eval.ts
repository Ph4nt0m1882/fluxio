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

const SUPERSCRIPT_DIGITS: Record<string, string> = {
  "⁰": "0", "¹": "1", "²": "2", "³": "3", "⁴": "4",
  "⁵": "5", "⁶": "6", "⁷": "7", "⁸": "8", "⁹": "9",
  "⁺": "+", "⁻": "-",
};

export function normalizeUnicodeMath(raw: string): string {
  // Convert Unicode superscript runs like `x³` or `x⁻¹²` into `x^{3}` / `x^{-12}`
  let out = "";
  let i = 0;
  while (i < raw.length) {
    const ch = raw[i]!;
    if (ch in SUPERSCRIPT_DIGITS) {
      let sup = "";
      while (i < raw.length && raw[i]! in SUPERSCRIPT_DIGITS) {
        sup += SUPERSCRIPT_DIGITS[raw[i]!]!;
        i++;
      }
      out += `^{${sup}}`;
      continue;
    }
    out += ch;
    i++;
  }
  return out
    .replace(/−/g, "-")
    .replace(/·|×|∗/g, "*")
    .replace(/÷/g, "/")
    .replace(/π/g, "\\pi ");
}

function tokenizeMath(src: string): Token[] {
  const s = normalizeUnicodeMath(src);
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
      if (cmd === "cdot" || cmd === "times" || cmd === "ast") out.push({ kind: "OP", val: "*" });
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
      i++;
      continue;
    }
    // Unknown stray character -> emit invalid token so parser rejects malformed input
    out.push({ kind: "CMD", val: `__invalid_${c}` });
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
    if (this.tokens.length === 0) return NaN;
    const v = this.parseAdd();
    if (this.pos < this.tokens.length) return NaN;
    return v;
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

  private matchRequiredOp(op: string): boolean {
    if (this.matchOp(op)) return true;
    this.pos = this.tokens.length + 1;
    return false;
  }

  private parseGroupArg(): number {
    if (this.matchOp("{")) {
      const v = this.parseAdd();
      if (!this.matchRequiredOp("}")) return NaN;
      return v;
    }
    if (this.matchOp("(")) {
      const v = this.parseAdd();
      if (!this.matchRequiredOp(")")) return NaN;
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
      if (!this.matchOp(")")) return NaN;
      return v;
    }
    if (t.kind === "OP" && t.val === "{") {
      this.consume();
      const v = this.parseAdd();
      if (!this.matchOp("}")) return NaN;
      return v;
    }
    if (t.kind === "OP" && t.val === "|") {
      this.consume();
      const v = Math.abs(this.parseAdd());
      if (!this.matchOp("|")) return NaN;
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

export function checkTexMathSyntax(
  expr: string,
  allowedVars: string[] = [],
  userFuncs: Record<string, (x: number) => number> = {},
): boolean {
  if (!expr.trim()) return false;
  const probeEnv: Record<string, number> = {};
  for (const v of allowedVars) probeEnv[v] = 1.37;
  const tokens = tokenizeMath(expr);
  if (tokens.length === 0) return false;
  // Reject unknown commands or unbound variables (even if evaluation at 1.37 happened to divide by 0, Infinity is still syntactically valid!)
  const p = new MathParser(expr, probeEnv, userFuncs);
  const res = p.parse();
  if (!Number.isNaN(res)) return true;
  // Could be NaN due to domain at 1.37 (e.g. sqrt(-x)); try -1.37 and 0.5
  for (const testVal of [-1.37, 0.5, 2.5]) {
    for (const v of allowedVars) probeEnv[v] = testVal;
    const r2 = new MathParser(expr, probeEnv, userFuncs).parse();
    if (!Number.isNaN(r2)) return true;
  }
  return false;
}

export function sampleTexFunction(
  expr: string,
  varName: string,
  xMin: number,
  xMax: number,
  nPoints = 240,
): { x: number[]; y: number[] } {
  const xs: number[] = [];
  const ys: number[] = [];
  if (!Number.isFinite(xMin) || !Number.isFinite(xMax) || xMax <= xMin) {
    return { x: xs, y: ys };
  }
  const n = Math.max(16, nPoints);
  const env: Record<string, number> = {};
  const rawPts: Array<{ x: number; y: number }> = [];
  for (let i = 0; i < n; i++) {
    const xv = xMin + (xMax - xMin) * (i / (n - 1));
    env[varName] = xv;
    const yv = evalTexMath(expr, env);
    rawPts.push({ x: xv, y: Number.isFinite(yv) && Math.abs(yv) < 1e12 ? yv : NaN });
  }

  // Estimate typical finite vertical scale so we can split vertical asymptotes (e.g. 5/x, tan(x)) cleanly with NaN breaks!
  const finiteAbs = rawPts
    .map((p) => Math.abs(p.y))
    .filter((v) => Number.isFinite(v))
    .sort((a, b) => a - b);
  const p85 = finiteAbs.length > 0 ? finiteAbs[Math.floor(finiteAbs.length * 0.85)]! : 1;
  const jumpThresh = Math.max(10, p85 * 6);

  for (let i = 0; i < rawPts.length; i++) {
    const cur = rawPts[i]!;
    if (i > 0) {
      const prev = rawPts[i - 1]!;
      if (
        Number.isFinite(prev.y) &&
        Number.isFinite(cur.y) &&
        prev.y * cur.y < 0 &&
        Math.abs(cur.y - prev.y) > jumpThresh
      ) {
        // Verify pole by probing midpoint: if midpoint blows up or is non-finite, insert NaN break!
        env[varName] = 0.5 * (prev.x + cur.x);
        const midY = evalTexMath(expr, env);
        if (
          !Number.isFinite(midY) ||
          Math.abs(midY) > Math.max(Math.abs(prev.y), Math.abs(cur.y)) * 1.5
        ) {
          xs.push(0.5 * (prev.x + cur.x));
          ys.push(NaN);
        }
      }
    }
    xs.push(cur.x);
    ys.push(cur.y);
  }
  return { x: xs, y: ys };
}
