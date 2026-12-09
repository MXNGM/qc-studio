// Symulator wektora stanu (bez szumu). Kolejność bitów jak w Qiskit:
// kubit q to bit q indeksu, napis wyniku to q(n-1)...q0.
import { SWAP } from "./circuit.js";

const S2 = Math.SQRT1_2;

// macierz 2x2: [m00r, m00i, m01r, m01i, m10r, m10i, m11r, m11i]
function matrix(gate, t) {
  switch (gate) {
    case "H": return [S2, 0, S2, 0, S2, 0, -S2, 0];
    case "X": return [0, 0, 1, 0, 1, 0, 0, 0];
    case "Y": return [0, 0, 0, -1, 0, 1, 0, 0];
    case "Z": return [1, 0, 0, 0, 0, 0, -1, 0];
    case "S": return [1, 0, 0, 0, 0, 0, 0, 1];
    case "Sdg": return [1, 0, 0, 0, 0, 0, 0, -1];
    case "T": return [1, 0, 0, 0, 0, 0, S2, S2];
    case "Tdg": return [1, 0, 0, 0, 0, 0, S2, -S2];
    case "SX": return [0.5, 0.5, 0.5, -0.5, 0.5, -0.5, 0.5, 0.5];
    case "Rx": { const c = Math.cos(t / 2), s = Math.sin(t / 2); return [c, 0, 0, -s, 0, -s, c, 0]; }
    case "Ry": { const c = Math.cos(t / 2), s = Math.sin(t / 2); return [c, 0, -s, 0, s, 0, c, 0]; }
    case "Rz": { const c = Math.cos(t / 2), s = Math.sin(t / 2); return [c, -s, 0, 0, 0, 0, c, s]; }
    case "P": return [1, 0, 0, 0, 0, 0, Math.cos(t), Math.sin(t)];
    default: throw new Error(`Symulator nie zna bramki ${gate}`);
  }
}

export function statevector(n, ops) {
  const N = 1 << n;
  const re = new Float64Array(N), im = new Float64Array(N);
  re[0] = 1;
  for (const op of ops) {
    let cm = 0;
    for (const c of op.ctrls) cm |= 1 << c;
    if (op.gate === SWAP) {
      const a = 1 << op.targets[0], b = 1 << op.targets[1];
      for (let i = 0; i < N; i++) {
        if ((i & a) && !(i & b) && (i & cm) === cm) {
          const j = i ^ a ^ b;
          let t = re[i]; re[i] = re[j]; re[j] = t;
          t = im[i]; im[i] = im[j]; im[j] = t;
        }
      }
      continue;
    }
    const [ar, ai, br, bi, cr, ci, dr, di] = matrix(op.gate, op.theta);
    const tb = 1 << op.targets[0];
    for (let i = 0; i < N; i++) {
      if ((i & tb) || (i & cm) !== cm) continue;
      const j = i | tb;
      const xr = re[i], xi = im[i], yr = re[j], yi = im[j];
      re[i] = ar * xr - ai * xi + br * yr - bi * yi;
      im[i] = ar * xi + ai * xr + br * yi + bi * yr;
      re[j] = cr * xr - ci * xi + dr * yr - di * yi;
      im[j] = cr * xi + ci * xr + dr * yi + di * yr;
    }
  }
  return { re, im };
}

export const bits = (i, n) => i.toString(2).padStart(n, "0");

export function probabilities({ re, im }) {
  const p = new Float64Array(re.length);
  for (let i = 0; i < re.length; i++) p[i] = re[i] * re[i] + im[i] * im[i];
  return p;
}

export function expectedDict(n, probs) {
  const d = {};
  probs.forEach((v, i) => { if (v > 1e-12) d[bits(i, n)] = v; });
  return d;
}

// liczby losowe z puli (jedno wywołanie crypto na 8192 losowania)
const pool = new Uint32Array(16384);
let poolPos = pool.length;
function random01() {
  if (poolPos >= pool.length) { crypto.getRandomValues(pool); poolPos = 0; }
  const hi = pool[poolPos++] >>> 5, lo = pool[poolPos++] >>> 6;   // 27 + 26 bitów
  return (hi * 67108864 + lo) / 9007199254740992;
}

export function sampleCounts(n, probs, shots) {
  const cum = new Float64Array(probs.length);
  let s = 0;
  probs.forEach((v, i) => { s += v; cum[i] = s; });
  const counts = {};
  for (let k = 0; k < shots; k++) {
    const r = random01() * s;
    let lo = 0, hi = cum.length - 1;
    while (lo < hi) { const mid = (lo + hi) >> 1; if (cum[mid] < r) lo = mid + 1; else hi = mid; }
    const key = bits(lo, n);
    counts[key] = (counts[key] || 0) + 1;
  }
  return counts;
}
