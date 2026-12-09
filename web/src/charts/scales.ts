import type { AxisScaleSpec } from "../protocol";
import { computeNiceTicks, formatTickNumber } from "./axis2d";

const SUPERSCRIPTS: Record<string, string> = {
  "-": "⁻",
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

function toSuperscript(n: number): string {
  return String(n)
    .split("")
    .map((ch) => SUPERSCRIPTS[ch] ?? ch)
    .join("");
}

function interpPiecewise(x: number, xs: ReadonlyArray<number>, ys: ReadonlyArray<number>): number {
  const n = xs.length;
  if (n === 0) return x;
  if (n === 1) return ys[0]!;
  if (x <= xs[0]!) {
    const dx = xs[1]! - xs[0]!;
    const slope = Math.abs(dx) > 1e-12 ? (ys[1]! - ys[0]!) / dx : 0;
    return ys[0]! + slope * (x - xs[0]!);
  }
  if (x >= xs[n - 1]!) {
    const dx = xs[n - 1]! - xs[n - 2]!;
    const slope = Math.abs(dx) > 1e-12 ? (ys[n - 1]! - ys[n - 2]!) / dx : 0;
    return ys[n - 1]! + slope * (x - xs[n - 1]!);
  }
  let lo = 0;
  let hi = n - 1;
  while (lo + 1 < hi) {
    const mid = (lo + hi) >> 1;
    if (xs[mid]! <= x) lo = mid;
    else hi = mid;
  }
  const x0 = xs[lo]!;
  const x1 = xs[hi]!;
  const y0 = ys[lo]!;
  const y1 = ys[hi]!;
  const frac = Math.abs(x1 - x0) > 1e-12 ? (x - x0) / (x1 - x0) : 0;
  return y0 + frac * (y1 - y0);
}

export function isNonLinearScale(spec: AxisScaleSpec | null | undefined): boolean {
  return Boolean(spec && spec.type !== "linear");
}

export function transformScaleValue(v: number, spec: AxisScaleSpec | null | undefined): number | null {
  if (!Number.isFinite(v)) return null;
  if (!spec || spec.type === "linear") return v;
  if (spec.type === "log") {
    if (v <= 0) return null;
    const base = Math.max(1.0001, spec.base ?? 10);
    return Math.log(v) / Math.log(base);
  }
  if (spec.type === "symlog") {
    const lt = Math.max(1e-12, spec.linthresh ?? 1);
    const base = Math.max(1.0001, spec.base ?? 10);
    const av = Math.abs(v);
    if (av <= lt) return v / lt;
    const sgn = v >= 0 ? 1 : -1;
    return sgn * (1 + Math.log(av / lt) / Math.log(base));
  }
  if (spec.type === "sqrt") {
    if (v < 0) return null;
    return Math.sqrt(v);
  }
  if (spec.type === "sequence") {
    const ticks = spec.ticks;
    if (!ticks || ticks.length < 2) return v;
    const idxYs = ticks.map((_, i) => i);
    return interpPiecewise(v, ticks, idxYs);
  }
  if (spec.type === "lut") {
    if (!spec.domain || !spec.mapped || spec.domain.length < 2 || spec.domain.length !== spec.mapped.length) {
      return v;
    }
    return interpPiecewise(v, spec.domain, spec.mapped);
  }
  return v;
}

export function scaleFraction(
  v: number,
  lo: number,
  hi: number,
  spec: AxisScaleSpec | null | undefined,
): number | null {
  const tv = transformScaleValue(v, spec);
  if (tv === null) return null;
  const t0 = transformScaleValue(lo, spec);
  const t1 = transformScaleValue(hi, spec);
  if (t0 === null || t1 === null) {
    return (v - lo) / Math.max(1e-12, hi - lo);
  }
  const span = t1 - t0;
  if (Math.abs(span) < 1e-12) return 0.5;
  return (tv - t0) / span;
}

export function formatScaleTick(val: number, spec: AxisScaleSpec | null | undefined): string {
  if (!spec || spec.type === "linear") return formatTickNumber(val);
  if (spec.type === "log") {
    const base = spec.base ?? 10;
    if (val > 0 && Math.abs(base - 10) < 1e-4) {
      const expF = Math.log10(val);
      const expI = Math.round(expF);
      if (Math.abs(expF - expI) < 1e-4) {
        if (expI >= -2 && expI <= 4) return formatTickNumber(10 ** expI);
        return `10${toSuperscript(expI)}`;
      }
    }
    if (val > 0 && Math.abs(base - 2) < 1e-4) {
      const expF = Math.log2(val);
      const expI = Math.round(expF);
      if (Math.abs(expF - expI) < 1e-4 && expI >= 0 && expI <= 14) {
        return String(1 << expI);
      }
    }
  }
  return formatTickNumber(val);
}

export function computeScaleTicks(
  lo: number,
  hi: number,
  maxTicks = 5,
  spec: AxisScaleSpec | null | undefined = null,
): { major: number[]; minor: number[] } {
  if (!spec || spec.type === "linear") {
    const eps = (hi - lo) * 1e-6;
    const major = computeNiceTicks(lo, hi, maxTicks).filter((t) => t >= lo - eps && t <= hi + eps);
    return { major, minor: [] };
  }

  if (spec.type === "log") {
    const base = Math.max(1.0001, spec.base ?? 10);
    const effLo = Math.max(1e-12, lo);
    const effHi = Math.max(effLo * base, hi);
    const k0 = Math.floor(Math.log(effLo) / Math.log(base) + 1e-9);
    const k1 = Math.ceil(Math.log(effHi) / Math.log(base) - 1e-9);
    const allK: number[] = [];
    for (let k = k0; k <= k1; k++) allK.push(k);
    const stride = Math.max(1, Math.ceil(allK.length / Math.max(2, maxTicks + 1)));
    let major = allK
      .filter((_, idx) => idx % stride === 0)
      .map((k) => base ** k)
      .filter((v) => v >= effLo * 0.999 && v <= effHi * 1.001);
    if (major.length < 2) {
      major = allK
        .map((k) => base ** k)
        .filter((v) => v >= effLo * 0.999 && v <= effHi * 1.001);
    }
    const minor: number[] = [];
    if (Math.abs(base - 10) < 1e-4 && allK.length <= 6) {
      for (let k = k0 - 1; k <= k1; k++) {
        const p = 10 ** k;
        for (let m = 2; m <= 9; m++) {
          const mv = m * p;
          if (mv > effLo && mv < effHi) minor.push(mv);
        }
      }
    }
    return { major, minor };
  }

  if (spec.type === "sequence") {
    let ticks = (spec.ticks ?? []).filter((v) => v >= lo - 1e-6 && v <= hi + 1e-6);
    if (ticks.length > maxTicks + 3) {
      const stride = Math.max(1, Math.ceil(ticks.length / Math.max(2, maxTicks + 2)));
      ticks = ticks.filter((_, idx) => idx % stride === 0);
    }
    return { major: ticks, minor: [] };
  }

  if (spec.type === "symlog") {
    const lt = Math.max(1e-12, spec.linthresh ?? 1);
    const base = Math.max(1.0001, spec.base ?? 10);
    const pts = new Set<number>();
    if (lo <= 0 && hi >= 0) pts.add(0);
    const maxAbs = Math.max(Math.abs(lo), Math.abs(hi));
    if (maxAbs >= lt) {
      const kMax = Math.ceil(Math.log(maxAbs / lt) / Math.log(base));
      const stride = Math.max(1, Math.ceil((kMax + 1) / 3));
      for (let k = 0; k <= kMax; k += stride) {
        const v = lt * base ** k;
        if (v >= lo && v <= hi) pts.add(v);
        if (-v >= lo && -v <= hi) pts.add(-v);
      }
    }
    return { major: Array.from(pts).sort((a, b) => a - b), minor: [] };
  }

  const eps = (hi - lo) * 1e-6;
  const major = computeNiceTicks(lo, hi, maxTicks).filter((t) => t >= lo - eps && t <= hi + eps);
  return { major, minor: [] };
}
