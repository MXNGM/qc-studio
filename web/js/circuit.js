// Model obwodu - ten sam format co aplikacja desktopowa (qc_core.py).
// Komórka siatki: "H", "X", ..., "Rx(1.5707963267948966)", "•" (sterowanie), "Swap", 1/null = pusto.

export const CONTROL = "•";
export const SWAP = "Swap";
export const FIXED = ["H", "X", "Y", "Z", "S", "Sdg", "T", "Tdg", "SX"];
export const PARAM = ["Rx", "Ry", "Rz", "P"];
export const MAX_QUBITS = 12;

const LABELS = { Sdg: "S†", Tdg: "T†", SX: "√X" };
const METHOD = { H: "h", X: "x", Y: "y", Z: "z", S: "s", Sdg: "sdg", T: "t", Tdg: "tdg",
                 SX: "sx", Rx: "rx", Ry: "ry", Rz: "rz", P: "p" };
const ONE_CTRL = { H: "ch", X: "cx", Y: "cy", Z: "cz", S: "cs", Sdg: "csdg", SX: "csx",
                   Rx: "crx", Ry: "cry", Rz: "crz", P: "cp" };
const CLASS = { H: "HGate", X: "XGate", Y: "YGate", Z: "ZGate", S: "SGate", Sdg: "SdgGate",
                T: "TGate", Tdg: "TdgGate", SX: "SXGate", Rx: "RXGate", Ry: "RYGate",
                Rz: "RZGate", P: "PhaseGate" };

export const isEmpty = (c) => c === null || c === undefined || c === 1 || c === "" || c === "1";

const PARAM_RE = /^(Rx|Ry|Rz|P)\((.+)\)$/;

export function parseCell(cell) {
  if (isEmpty(cell)) return null;
  const m = PARAM_RE.exec(cell);
  if (m) return { name: m[1], theta: Number(m[2]) };
  if (FIXED.includes(cell) || cell === CONTROL || cell === SWAP) return { name: cell, theta: null };
  throw new Error(`Nieznana bramka: ${cell}`);
}

export function makeCell(name, theta = null) {
  if (!PARAM.includes(name)) return name;
  let s = String(theta);
  if (!/[.eE]/.test(s) && /^-?\d+$/.test(s)) s += ".0";   // zapis jak float w Pythonie
  return `${name}(${s})`;
}

function gcd(a, b) { return b ? gcd(b, a % b) : a; }

export function fmtAngle(theta, unicode = false) {
  let s = null;
  if (Math.abs(theta) < 1e-12) s = "0";
  else {
    for (const den of [1, 2, 3, 4, 6, 8, 12, 16]) {
      const num = theta * den / Math.PI;
      if (Math.abs(num - Math.round(num)) < 1e-9) {
        let n = Math.round(num);
        const g = gcd(Math.abs(n), den);
        n /= g; const d = den / g;
        const sign = n < 0 ? "-" : "";
        const a = Math.abs(n);
        s = sign + (a === 1 ? "pi" : `${a}*pi`) + (d !== 1 ? `/${d}` : "");
        break;
      }
    }
  }
  if (s === null) s = String(Number(theta.toPrecision(4)));
  return unicode ? s.replace("*pi", "π").replace("pi", "π") : s;
}

// Bezpieczne wyliczanie kąta: liczby, pi/π, + - * / ^, nawiasy, sqrt/sin/cos.
export function parseAngle(text) {
  const src = text.replace(/π/g, "pi").replace(/\s+/g, "");
  let i = 0;
  const peek = () => src[i];
  const fail = () => { throw new Error(`nie rozumiem „${text}”`); };
  function expr() {
    let v = term();
    while (peek() === "+" || peek() === "-") { const op = src[i++]; const r = term(); v = op === "+" ? v + r : v - r; }
    return v;
  }
  function term() {
    let v = factor();
    while (peek() === "*" || peek() === "/") { const op = src[i++]; const r = factor(); v = op === "*" ? v * r : v / r; }
    return v;
  }
  function factor() {
    if (peek() === "-") { i++; return -factor(); }
    if (peek() === "+") { i++; return factor(); }
    let v;
    if (peek() === "(") { i++; v = expr(); if (src[i++] !== ")") fail(); }
    else {
      const m = /^(\d+\.?\d*(?:e[+-]?\d+)?|\.\d+|pi|e|sqrt|sin|cos)/i.exec(src.slice(i));
      if (!m) fail();
      i += m[0].length;
      const w = m[0].toLowerCase();
      if (w === "pi") v = Math.PI;
      else if (w === "e") v = Math.E;
      else if (["sqrt", "sin", "cos"].includes(w)) {
        if (src[i++] !== "(") fail();
        const a = expr();
        if (src[i++] !== ")") fail();
        v = Math[w](a);
      } else v = Number(m[0]);
    }
    if (peek() === "*" && src[i + 1] === "*") { i += 2; v = v ** factor(); }
    return v;
  }
  const v = expr();
  if (i !== src.length || !Number.isFinite(v)) fail();
  return v;
}

export function cellLabel(cell) {
  const p = parseCell(cell);
  if (!p) return "";
  if (p.theta !== null) return `${p.name}\n${fmtAngle(p.theta, true)}`;
  return LABELS[p.name] || p.name;
}

export function normCol(col, n) {
  const c = (col || []).slice(0, n);
  while (c.length < n) c.push(1);
  return c;
}

export function colParts(col) {
  const ctrls = [], swaps = [], gates = [];
  col.forEach((cell, q) => {
    const p = parseCell(cell);
    if (!p) return;
    if (p.name === CONTROL) ctrls.push(q);
    else if (p.name === SWAP) swaps.push(q);
    else gates.push({ q, name: p.name, theta: p.theta });
  });
  return { ctrls, swaps, gates };
}

export function normalizeCols(cols, n) {
  const out = cols.map((c) => normCol(c, n));
  while (out.length && out[out.length - 1].every(isEmpty)) out.pop();
  return out;
}

// Siatka -> lista operacji (dla symulatora). Sterowania w kolumnie sterują każdą bramką w kolumnie.
export function buildOps(n, cols) {
  const ops = [];
  for (const col of cols) {
    const { ctrls, swaps, gates } = colParts(normCol(col, n));
    for (const g of gates) ops.push({ gate: g.name, theta: g.theta, ctrls, targets: [g.q] });
    if (swaps.length === 2) ops.push({ gate: SWAP, theta: null, ctrls, targets: swaps });
  }
  return ops;
}

const pyList = (a) => `[${a.join(", ")}]`;

// Siatka -> kod Qiskit (identyczny jak w aplikacji desktopowej).
export function generateCode(n, cols) {
  const body = [], imports = new Set();
  cols.forEach((col, ci) => {
    const { ctrls, swaps, gates } = colParts(normCol(col, n));
    const lines = [];
    for (const { q, name, theta } of gates) {
      const arg = theta !== null ? `${fmtAngle(theta)}, ` : "";
      const k = ctrls.length;
      if (k === 0) lines.push(`qc.${METHOD[name]}(${arg}${q})`);
      else if (k === 1 && ONE_CTRL[name]) lines.push(`qc.${ONE_CTRL[name]}(${arg}${ctrls[0]}, ${q})`);
      else if (k === 2 && (name === "X" || name === "Z")) lines.push(`qc.cc${name.toLowerCase()}(${ctrls[0]}, ${ctrls[1]}, ${q})`);
      else if (name === "X") lines.push(`qc.mcx(${pyList(ctrls)}, ${q})`);
      else {
        imports.add(CLASS[name]);
        const garg = theta !== null ? fmtAngle(theta) : "";
        lines.push(`qc.append(${CLASS[name]}(${garg}).control(${k}), ${pyList([...ctrls, q])})`);
      }
    }
    if (swaps.length === 2) {
      const [a, b] = swaps;
      if (!ctrls.length) lines.push(`qc.swap(${a}, ${b})`);
      else if (ctrls.length === 1) lines.push(`qc.cswap(${ctrls[0]}, ${a}, ${b})`);
      else { imports.add("SwapGate"); lines.push(`qc.append(SwapGate().control(${ctrls.length}), ${pyList([...ctrls, ...swaps])})`); }
    }
    if (lines.length) { body.push(`# kolumna ${ci + 1}`); body.push(...lines); }
  });
  const head = ["from qiskit import QuantumCircuit", "from math import pi"];
  if (imports.size) head.push(`from qiskit.circuit.library import ${[...imports].sort().join(", ")}`);
  return [...head, "", `qc = QuantumCircuit(${n})`, "", ...body].join("\n") + "\n";
}

// Lista operacji (np. z kodu) -> siatka. Zwykłe bramki 1-kubitowe dosuwa do poprzedniej kolumny.
export function opsToCols(n, ops) {
  const cols = [];
  for (const op of ops) {
    const col = new Array(n).fill(1);
    op.ctrls.forEach((c) => { col[c] = CONTROL; });
    const cell = op.gate === SWAP ? SWAP : makeCell(op.gate, op.theta);
    op.targets.forEach((t) => { col[t] = cell; });
    const prev = cols[cols.length - 1];
    if (prev && !op.ctrls.length && op.targets.length === 1 && op.gate !== SWAP
        && isEmpty(prev[op.targets[0]]) && !prev.some((c) => c === CONTROL || c === SWAP)) {
      prev[op.targets[0]] = cell;
    } else cols.push(col);
  }
  return cols;
}

// ---------- pliki .qc ----------
export function qcFile(data) {
  return JSON.stringify({ ...data, format: "qc", version: 1,
                          saved: new Date().toISOString().slice(0, 19) }, null, 2);
}

export function parseQcFile(text) {
  const d = JSON.parse(text);
  if (d.format !== "qc") throw new Error("To nie jest plik obwodu .qc");
  return { mode: "visual", cols: [], num_qubits: 2, code: "", ...d };
}
