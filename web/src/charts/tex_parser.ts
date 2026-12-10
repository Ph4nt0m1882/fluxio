/**
 * Compact zero-dependency client-side LaTeX math AST parser for live `TexCalculator` editing.
 */

import type { TexAstNode } from "../protocol";
import { normalizeUnicodeMath } from "./math_eval";

const SYMBOLS: Record<string, string> = {
  alpha: "α", beta: "β", gamma: "γ", delta: "δ", epsilon: "ϵ", varepsilon: "ε",
  zeta: "ζ", eta: "η", theta: "θ", iota: "ι", kappa: "κ", lambda: "λ",
  mu: "μ", nu: "ν", xi: "ξ", pi: "π", rho: "ρ", sigma: "σ", tau: "τ",
  upsilon: "υ", phi: "ϕ", varphi: "φ", chi: "χ", psi: "ψ", omega: "ω",
  Gamma: "Γ", Delta: "Δ", Theta: "Θ", Lambda: "Λ", Pi: "Π", Sigma: "Σ", Phi: "Φ", Psi: "Ψ", Omega: "Ω",
  infty: "∞", pm: "±", mp: "∓", cdot: "·", times: "×", div: "÷",
  leq: "≤", le: "≤", geq: "≥", ge: "≥", neq: "≠", ne: "≠", approx: "≈", equiv: "≡",
  to: "→", rightarrow: "→", leftarrow: "←", Rightarrow: "⟹", implies: "⟹", iff: "⟺",
  forall: "∀", exists: "∃", in: "∈", notin: "∉", subset: "⊂", cup: "∪", cap: "∩",
  partial: "∂", nabla: "∇", langle: "⟨", rangle: "⟩",
  "{": "{", "}": "}", "|": "‖", "%": "%",
};

const BIG_OPS: Record<string, string> = {
  sum: "∑", prod: "∏", int: "∫", iint: "∬", oint: "∮",
};

const UPRIGHT_OPS = new Set([
  "sin", "cos", "tan", "asin", "acos", "atan", "sinh", "cosh", "tanh",
  "log", "ln", "exp", "lim", "max", "min", "det", "tr", "abs",
]);

const BIN_SYMS = new Set([
  "+", "-", "−", "=", "<", ">", "≤", "≥", "≠", "≈", "±", "·", "×", "÷", "→", "⟹", "∈",
]);

const SPACES: Record<string, number> = {
  ",": 0.22, ":": 0.3, ";": 0.38, " ": 0.35, "!": -0.14, quad: 1.0, qquad: 2.0,
};

class ClientTexParser {
  private pos = 0;
  constructor(private src: string) {}

  private skipWs(): void {
    while (this.pos < this.src.length && " \t\r\n".includes(this.src[this.pos]!)) this.pos++;
  }

  private readCmd(): string {
    this.pos++; // skip '\'
    if (this.pos >= this.src.length) return "";
    const ch = this.src[this.pos]!;
    if (!/[A-Za-z]/.test(ch)) {
      this.pos++;
      return ch;
    }
    const start = this.pos;
    while (this.pos < this.src.length && /[A-Za-z]/.test(this.src[this.pos]!)) this.pos++;
    return this.src.slice(start, this.pos);
  }

  private readBracedRaw(): string {
    this.skipWs();
    if (this.pos >= this.src.length) return "";
    if (this.src[this.pos] !== "{") return this.src[this.pos++]!;
    this.pos++;
    let depth = 1;
    const start = this.pos;
    while (this.pos < this.src.length && depth > 0) {
      const c = this.src[this.pos]!;
      if (c === "{") depth++;
      else if (c === "}") {
        depth--;
        if (depth === 0) {
          const out = this.src.slice(start, this.pos);
          this.pos++;
          return out;
        }
      }
      this.pos++;
    }
    return this.src.slice(start, this.pos);
  }

  parseRow(stop?: string): TexAstNode {
    const items: TexAstNode[] = [];
    while (this.pos < this.src.length) {
      this.skipWs();
      if (this.pos >= this.src.length) break;
      if (stop && this.src.startsWith(stop, this.pos)) break;
      if (this.src[this.pos] === "}") break;
      const atom = this.parseScripted();
      if (atom) items.push(atom);
    }
    return { type: "row", items };
  }

  private parseScripted(): TexAstNode | null {
    const base = this.parseAtom();
    if (!base) return null;
    let sub: TexAstNode | null = null;
    let sup: TexAstNode | null = null;
    while (this.pos < this.src.length) {
      this.skipWs();
      const ch = this.src[this.pos];
      if (ch === "_" && !sub) {
        this.pos++;
        sub = this.parseArg();
      } else if (ch === "^" && !sup) {
        this.pos++;
        sup = this.parseArg();
      } else if (ch === "'") {
        this.pos++;
        const pr: TexAstNode = { type: "sym", value: "′", style: "upright" };
        sup = sup ? { type: "row", items: [sup, pr] } : pr;
      } else {
        break;
      }
    }
    if (sub || sup) {
      const limits = base.type === "sym" && Boolean(base.big);
      return { type: "script", base, sub, sup, limits };
    }
    return base;
  }

  private parseArg(): TexAstNode {
    this.skipWs();
    if (this.pos >= this.src.length) return { type: "row", items: [] };
    if (this.src[this.pos] === "{") {
      this.pos++;
      const n = this.parseRow();
      if (this.src[this.pos] === "}") this.pos++;
      return n;
    }
    return this.parseAtom() ?? { type: "row", items: [] };
  }

  private parseAtom(): TexAstNode | null {
    this.skipWs();
    if (this.pos >= this.src.length) return null;
    const ch = this.src[this.pos]!;
    if (ch === "{") {
      this.pos++;
      const n = this.parseRow();
      if (this.src[this.pos] === "}") this.pos++;
      return n;
    }
    if (ch === "\\") {
      const cmd = this.readCmd();
      if (!cmd) return null;
      if (cmd === "frac" || cmd === "dfrac" || cmd === "tfrac") {
        return { type: "frac", num: this.parseArg(), den: this.parseArg(), bar: true };
      }
      if (cmd === "sqrt") {
        return { type: "sqrt", body: this.parseArg(), index: null };
      }
      if (cmd === "left") {
        this.skipWs();
        const ld = this.src[this.pos] === "." ? (this.pos++, "") : (this.src[this.pos++] ?? "");
        const body = this.parseRow("\\right");
        let rd = "";
        if (this.src.startsWith("\\right", this.pos)) {
          this.pos += 6;
          this.skipWs();
          rd = this.src[this.pos] === "." ? (this.pos++, "") : (this.src[this.pos++] ?? "");
        }
        return { type: "delim", left: ld, right: rd, body };
      }
      if (cmd === "text" || cmd === "mathrm" || cmd === "operatorname") {
        return { type: "text", value: this.readBracedRaw(), style: "upright" };
      }
      if (cmd === "mathbf" || cmd === "textbf") {
        return { type: "text", value: this.readBracedRaw(), style: "bold" };
      }
      if (cmd in SPACES) return { type: "space", em: SPACES[cmd]! };
      if (cmd in BIG_OPS) return { type: "sym", value: BIG_OPS[cmd]!, style: "upright", big: true };
      if (UPRIGHT_OPS.has(cmd)) return { type: "sym", value: cmd, style: "upright", op: true };
      if (cmd in SYMBOLS) {
        const s = SYMBOLS[cmd]!;
        return { type: "sym", value: s, style: "upright", bin: BIN_SYMS.has(s) };
      }
      return { type: "sym", value: cmd, style: "upright" };
    }
    if (/[0-9]/.test(ch)) {
      const start = this.pos;
      while (this.pos < this.src.length && /[0-9.]/.test(this.src[this.pos]!)) this.pos++;
      return { type: "sym", value: this.src.slice(start, this.pos), style: "upright" };
    }
    if (/[A-Za-z]/.test(ch)) {
      const start = this.pos;
      while (this.pos < this.src.length && /[A-Za-z]/.test(this.src[this.pos]!)) this.pos++;
      const word = this.src.slice(start, this.pos);
      if (UPRIGHT_OPS.has(word)) {
        return { type: "sym", value: word, style: "upright", op: true };
      }
      if (word === "pi") return { type: "sym", value: "π", style: "upright" };
      // Split single italic variables (e.g. `xy` -> `x`, `y`)
      this.pos = start + 1;
      return { type: "sym", value: ch, style: "italic" };
    }
    this.pos++;
    if (ch === "-") return { type: "sym", value: "−", style: "upright", bin: true };
    if (ch === "*") return { type: "sym", value: "·", style: "upright", bin: true };
    return { type: "sym", value: ch, style: "upright", bin: BIN_SYMS.has(ch) };
  }
}

export function parseTexAstClient(src: string): TexAstNode {
  let s = src.trim().replace(/^\$\$|\$\$$/g, "").replace(/^\$|\$$/g, "").trim();
  // Convert Unicode superscripts (e.g. `x³` -> `x^{3}`) while preserving `\times`, `\cdot`, etc.
  s = normalizeUnicodeMath(s.replace(/×/g, "\\times ").replace(/÷/g, "\\div "))
    .replace(/\*/g, " \\cdot ");
  return new ClientTexParser(s).parseRow();
}
