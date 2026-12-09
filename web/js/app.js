import * as C from "./circuit.js";
import * as S from "./sim.js";
import { previewSvg, resultsSvg, summaryText, totals } from "./charts.js";
import { runCode } from "./pyrun.js";

const $ = (s) => document.querySelector(s);
const CELL = 56, GATE = 42, GX = 58, GY = 30;
const FAM = { H: "h", X: "pauli", Y: "pauli", Z: "pauli", S: "phase", Sdg: "phase", T: "phase",
              Tdg: "phase", P: "phase", SX: "rot", Rx: "rot", Ry: "rot", Rz: "rot" };
const PALETTE = [
  ["Podstawowe", ["H", "X", "Y", "Z"]],
  ["Fazy", ["S", "Sdg", "T", "Tdg", "P"]],
  ["Obroty", ["SX", "Rx", "Ry", "Rz"]],
  ["Sterowanie", [C.CONTROL, C.SWAP]],
];
const DEFAULT_ANGLE = { Rx: "pi/2", Ry: "pi/2", Rz: "pi/2", P: "pi/4" };
const LS = { current: "qcstudio.current", key: "qcstudio.key", history: "qcstudio.usageHistory", pending: "qcstudio.pendingJob", notice: "qcstudio.noticeSeen" };

const state = {
  n: 2, cols: [], mode: "visual", codeModified: false, appliedCode: "",
  fileName: null, dirty: false, last: null, busy: false, tool: null,
  cursor: { q: 0, c: 0 }, settle: null,
};

// ======================= logi =======================
const logs = [];
const pad = (v, k = 2) => String(v).padStart(k, "0");
function stamp(d = new Date()) {
  return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())} ${pad(d.getHours())}:${pad(d.getMinutes())}:${pad(d.getSeconds())},${pad(d.getMilliseconds(), 3)}`;
}
const isoNow = () => stamp().slice(0, 19).replace(" ", "T");
function log(level, msg) {
  const line = `${stamp()} [${level}] ${msg}`;
  logs.push(line);
  const li = document.createElement("li");
  li.className = `l-${level}`;
  li.textContent = line;
  $("#logs").append(li);
  li.scrollIntoView({ block: "nearest" });
}
const LOG = { info: (m) => log("INFO", m), debug: (m) => log("DEBUG", m), warn: (m) => log("WARNING", m), error: (m) => log("ERROR", m) };

function setStatus(text) { $("#status").textContent = text; }
function setBusy(on, text) {
  state.busy = on;
  $("#busy").hidden = !on;
  $("#sim-btn").disabled = on;
  $("#ibm-btn").disabled = on;
  if (text) setStatus(text);
}

// ======================= pobieranie plików =======================
function download(name, data, type) {
  const blob = data instanceof Blob ? data : new Blob([data], { type });
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob);
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

// ======================= okna dialogowe =======================
function openDialog(dlg) {
  return new Promise((resolve) => {
    dlg.returnValue = "";
    const onKey = (e) => {
      // Enter w polu tekstowym = główny przycisk (a nie pierwszy przycisk formularza)
      if (e.key === "Enter" && e.target.tagName === "INPUT" && e.target.type !== "checkbox") {
        e.preventDefault();
        dlg.close(dlg.querySelector(".btn.primary").value);
      }
    };
    dlg.addEventListener("keydown", onKey);
    dlg.addEventListener("close", () => { dlg.removeEventListener("keydown", onKey); resolve(dlg.returnValue); }, { once: true });
    dlg.showModal();
  });
}

function askChoice(title, text, buttons) {
  const dlg = $("#dlg-confirm");
  $("#confirm-title").textContent = title;
  $("#confirm-text").textContent = text;
  const box = $("#confirm-actions");
  box.replaceChildren(...buttons.map((b) => {
    const el = document.createElement("button");
    el.className = `btn ${b.primary ? "primary" : "ghost"}`;
    el.value = b.value;
    el.textContent = b.label;
    return el;
  }));
  return openDialog(dlg);
}

async function askAngle(name, initial) {
  const dlg = $("#dlg-angle"), input = $("#angle-input"), err = $("#angle-error");
  $("#angle-label").textContent = `Kąt dla bramki ${name}`;
  input.value = initial;
  err.textContent = "";
  for (;;) {
    setTimeout(() => input.select(), 0);
    const v = await openDialog(dlg);
    if (v !== "ok") return null;
    try { return C.parseAngle(input.value); }
    catch (e) { err.textContent = `Nie da się policzyć kąta: ${e.message}. Wpisz np. pi/2.`; }
  }
}

// ======================= siatka =======================
const grid = $("#grid");

function gateSvg(cx, cy, cell, extra = "") {
  const p = C.parseCell(cell);
  if (!p) return "";
  if (p.name === C.CONTROL) return `<circle class="ctrl ${extra}" cx="${cx}" cy="${cy}" r="7.5"/>`;
  if (p.name === C.SWAP) {
    const d = 8;
    return `<g class="${extra}"><line class="swap" x1="${cx - d}" y1="${cy - d}" x2="${cx + d}" y2="${cy + d}"/><line class="swap" x1="${cx - d}" y1="${cy + d}" x2="${cx + d}" y2="${cy - d}"/></g>`;
  }
  const h = GATE / 2, label = C.cellLabel(cell);
  let text;
  if (label.includes("\n")) {
    const [a, b] = label.split("\n");
    text = `<text x="${cx}" y="${cy - 3}" text-anchor="middle" font-size="14">${a}</text><text x="${cx}" y="${cy + 13}" text-anchor="middle" font-size="12" font-weight="400">${b}</text>`;
  } else {
    text = `<text x="${cx}" y="${cy + 7}" text-anchor="middle" font-size="${label.length > 1 ? 17 : 20}">${label}</text>`;
  }
  return `<g class="gate f-${FAM[p.name]} ${extra}"><rect x="${cx - h}" y="${cy - h}" width="${GATE}" height="${GATE}" rx="3"/>${text}</g>`;
}

function getCell(q, c) {
  return c < state.cols.length && q < state.cols[c].length ? state.cols[c][q] : 1;
}
function setCell(q, c, cell) {
  while (state.cols.length <= c) state.cols.push(new Array(state.n).fill(1));
  state.cols[c] = C.normCol(state.cols[c], state.n);
  state.cols[c][q] = cell;
}

function renderGrid() {
  const { n, cols } = state;
  const ncols = Math.max(cols.length + 4, 16);
  const width = GX + ncols * CELL + 24, height = GY + n * CELL + 18;
  let s = "";
  for (let c = 0; c < ncols; c++) {
    const x = GX + c * CELL;
    if (c % 2 === 0) s += `<rect class="colband" x="${x}" y="${GY - 14}" width="${CELL}" height="${n * CELL + 14}"/>`;
    s += `<text class="colnum" x="${x + CELL / 2}" y="${GY - 4}" text-anchor="middle">${c + 1}</text>`;
  }
  for (let q = 0; q < n; q++) {
    const y = GY + q * CELL + CELL / 2;
    s += `<text class="qlabel" x="${GX - 12}" y="${y + 5}" text-anchor="end">q<tspan font-size="12" dy="3">${q}</tspan></text>`;
    s += `<line class="wire" x1="${GX}" y1="${y}" x2="${width - 12}" y2="${y}"/>`;
  }
  cols.forEach((col0, c) => {
    const col = C.normCol(col0, n);
    const { ctrls, swaps, gates } = C.colParts(col);
    const inv = [...ctrls, ...swaps, ...gates.map((g) => g.q)];
    const cx = GX + c * CELL + CELL / 2;
    if ((ctrls.length || swaps.length === 2) && inv.length > 1) {
      s += `<line class="link" x1="${cx}" x2="${cx}" y1="${GY + Math.min(...inv) * CELL + CELL / 2}" y2="${GY + Math.max(...inv) * CELL + CELL / 2}"/>`;
    }
    col.forEach((cell, q) => {
      if (C.isEmpty(cell)) return;
      const settle = state.settle && state.settle[0] === q && state.settle[1] === c ? "placed" : "";
      s += gateSvg(cx, GY + q * CELL + CELL / 2, cell, settle);
    });
  });
  const { q: cq, c: cc } = state.cursor;
  s += `<rect class="cursor" x="${GX + cc * CELL + 3}" y="${GY + cq * CELL + 3}" width="${CELL - 6}" height="${CELL - 6}" rx="4"/>`;
  s += `<rect class="drop" id="drop" x="0" y="0" width="${CELL - 4}" height="${CELL - 4}" rx="4" visibility="hidden"/>`;
  grid.setAttribute("width", width);
  grid.setAttribute("height", height);
  grid.setAttribute("viewBox", `0 0 ${width} ${height}`);
  grid.innerHTML = s;
  state.settle = null;
}

function cellAt(clientX, clientY) {
  const sc = $("#grid-scroll").getBoundingClientRect();
  if (clientX < sc.left || clientX > sc.right || clientY < sc.top || clientY > sc.bottom) return null;
  const r = grid.getBoundingClientRect();
  const x = clientX - r.left, y = clientY - r.top;
  const c = Math.floor((x - GX) / CELL), q = Math.floor((y - GY) / CELL);
  if (x >= GX && y >= GY && q >= 0 && q < state.n && c >= 0) return { q, c };
  return null;
}

function circuitChanged(settle = null) {
  state.cols = C.normalizeCols(state.cols, state.n);
  state.mode = "visual";
  setCode(C.generateCode(state.n, state.cols));
  state.settle = settle;
  renderGrid();
  schedulePreview();
  markDirty();
}

async function placeTool(tool, q, c) {
  let cell = tool;
  if (C.PARAM.includes(tool)) {
    const theta = await askAngle(tool, DEFAULT_ANGLE[tool]);
    if (theta === null) return;
    cell = C.makeCell(tool, theta);
  }
  setCell(q, c, cell);
  LOG.debug(`Bramka ${cell} -> q${q}, kolumna ${c + 1}`);
  circuitChanged([q, c]);
}

async function editAngle(q, c) {
  const p = C.parseCell(getCell(q, c));
  if (!p || p.theta === null) return;
  const theta = await askAngle(p.name, C.fmtAngle(p.theta));
  if (theta !== null) { setCell(q, c, C.makeCell(p.name, theta)); circuitChanged([q, c]); }
}

function removeCell(q, c) {
  if (C.isEmpty(getCell(q, c))) return;
  LOG.debug(`Usunięto bramkę ${getCell(q, c)} z q${q}`);
  setCell(q, c, 1);
  circuitChanged();
}

// ---------- przeciąganie (paleta i siatka) ----------
let drag = null;
const ghost = $("#ghost");

function ghostHtml(cell) {
  const p = C.parseCell(cell);
  const svg = gateSvg(GATE / 2 + 4, GATE / 2 + 4, cell);
  return `<svg width="${GATE + 8}" height="${GATE + 8}">${p.name === C.CONTROL || p.name === C.SWAP ? `<rect x="4" y="4" width="${GATE}" height="${GATE}" rx="3" fill="#fff" stroke="#16233a" stroke-dasharray="3 2"/>` : ""}${svg}</svg>`;
}

function startDrag(e, cell, from) {
  drag = { cell, from, x0: e.clientX, y0: e.clientY, moved: false };
}

window.addEventListener("pointermove", (e) => {
  if (!drag) return;
  if (!drag.moved) {
    if (Math.hypot(e.clientX - drag.x0, e.clientY - drag.y0) < 6) return;
    drag.moved = true;
    if (drag.from) { setCell(drag.from.q, drag.from.c, 1); renderGrid(); }
    const show = C.PARAM.includes(drag.cell) ? C.makeCell(drag.cell, 0) : drag.cell;
    ghost.innerHTML = ghostHtml(show);
    ghost.hidden = false;
    document.body.style.cursor = "grabbing";
  }
  ghost.style.left = `${e.clientX}px`;
  ghost.style.top = `${e.clientY}px`;
  const pos = cellAt(e.clientX, e.clientY), drop = $("#drop");
  if (pos) {
    drop.setAttribute("x", GX + pos.c * CELL + 2);
    drop.setAttribute("y", GY + pos.q * CELL + 2);
    drop.setAttribute("visibility", "visible");
  } else drop?.setAttribute("visibility", "hidden");
});

window.addEventListener("pointerup", async (e) => {
  if (!drag) return;
  const d = drag;
  drag = null;
  ghost.hidden = true;
  document.body.style.cursor = "";
  if (!d.moved) {
    if (!d.from) toggleTool(d.cell);                       // klik w palecie = wybór narzędzia
    else if (state.tool) placeTool(state.tool, d.from.q, d.from.c);
    return;
  }
  const pos = cellAt(e.clientX, e.clientY);
  if (!pos) {
    if (d.from) { LOG.debug(`Usunięto bramkę ${d.cell} z q${d.from.q}`); circuitChanged(); }
    else renderGrid();
    return;
  }
  if (d.from) {
    setCell(pos.q, pos.c, d.cell);
    circuitChanged([pos.q, pos.c]);
  } else await placeTool(d.cell, pos.q, pos.c);
  state.cursor = pos;
});

function toggleTool(cell) {
  state.tool = state.tool === cell ? null : cell;
  document.querySelectorAll(".tile").forEach((t) => t.setAttribute("aria-pressed", String(t.dataset.cell === state.tool)));
  setStatus(state.tool ? `Wybrano ${C.cellLabel(C.PARAM.includes(cell) ? C.makeCell(cell, 0) : cell).split("\n")[0]}. Kliknij pole na siatce albo naciśnij Enter. Esc kończy wybór.` : "Gotowe.");
}

function buildPalette() {
  const pal = $("#palette");
  for (const [group, cells] of PALETTE) {
    const g = document.createElement("div");
    g.className = "pal-group";
    g.innerHTML = `<span>${group}</span>`;
    const row = document.createElement("div");
    row.className = "pal-row";
    for (const cell of cells) {
      const b = document.createElement("button");
      b.className = "tile";
      b.dataset.cell = cell;
      b.setAttribute("aria-pressed", "false");
      if (FAM[cell]) b.dataset.fam = FAM[cell];
      if (cell === C.CONTROL) { b.innerHTML = `<svg width="20" height="20"><circle cx="10" cy="10" r="7.5" fill="#16233a"/></svg>`; b.setAttribute("aria-label", "Sterowanie"); }
      else if (cell === C.SWAP) { b.innerHTML = `<svg width="20" height="20"><path d="M3 3 17 17M3 17 17 3" stroke="#16233a" stroke-width="2.2" stroke-linecap="round"/></svg>`; b.setAttribute("aria-label", "Zamiana kubitów"); }
      else if (C.PARAM.includes(cell)) { b.textContent = `${cell}(θ)`; b.classList.add("small"); b.setAttribute("aria-label", `Bramka ${cell} z kątem`); }
      else { b.textContent = C.cellLabel(cell); b.setAttribute("aria-label", `Bramka ${C.cellLabel(cell)}`); }
      b.addEventListener("pointerdown", (e) => { if (e.button === 0) { e.preventDefault(); startDrag(e, cell, null); } });
      b.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); toggleTool(cell); } });
      row.append(b);
    }
    g.append(row);
    pal.append(g);
  }
}

grid.addEventListener("pointerdown", (e) => {
  if (e.button !== 0) return;
  const pos = cellAt(e.clientX, e.clientY);
  if (!pos) return;
  state.cursor = pos;
  grid.focus({ preventScroll: true });
  const cell = getCell(pos.q, pos.c);
  if (!C.isEmpty(cell)) { e.preventDefault(); startDrag(e, cell, pos); }
  else if (state.tool) { e.preventDefault(); placeTool(state.tool, pos.q, pos.c); }
  else renderGrid();
});

grid.addEventListener("dblclick", (e) => {
  const pos = cellAt(e.clientX, e.clientY);
  if (pos) editAngle(pos.q, pos.c);
});

grid.addEventListener("keydown", (e) => {
  const cur = state.cursor;
  const moves = { ArrowUp: [-1, 0], ArrowDown: [1, 0], ArrowLeft: [0, -1], ArrowRight: [0, 1] };
  if (moves[e.key]) {
    e.preventDefault();
    cur.q = Math.min(state.n - 1, Math.max(0, cur.q + moves[e.key][0]));
    cur.c = Math.max(0, cur.c + moves[e.key][1]);
    renderGrid();
    const cell = getCell(cur.q, cur.c);
    setStatus(`q${cur.q}, kolumna ${cur.c + 1}: ${C.isEmpty(cell) ? "puste" : C.cellLabel(cell).replace("\n", " ")}`);
  } else if (e.key === "Enter" || e.key === " ") {
    e.preventDefault();
    if (state.tool) placeTool(state.tool, cur.q, cur.c);
    else editAngle(cur.q, cur.c);
  } else if (e.key === "Delete" || e.key === "Backspace") {
    e.preventDefault();
    removeCell(cur.q, cur.c);
  } else if (e.key === "Escape" && state.tool) toggleTool(state.tool);
});

// ---------- menu kontekstowe ----------
const ctx = $("#ctx-menu");
function closeCtx() { ctx.hidden = true; }
grid.addEventListener("contextmenu", (e) => {
  const pos = cellAt(e.clientX, e.clientY);
  if (!pos) return;
  e.preventDefault();
  const { q, c } = pos;
  const cell = getCell(q, c), p = C.parseCell(cell);
  const items = [];
  if (p) {
    items.push([`Usuń bramkę ${C.cellLabel(cell).replace("\n", " ")}`, () => removeCell(q, c)]);
    if (p.theta !== null) items.push(["Zmień kąt…", () => editAngle(q, c)]);
  }
  items.push([`Wstaw pustą kolumnę przed ${c + 1}`, () => { if (c < state.cols.length) { state.cols.splice(c, 0, new Array(state.n).fill(1)); circuitChanged(); } }]);
  if (c < state.cols.length) items.push([`Usuń kolumnę ${c + 1}`, () => { state.cols.splice(c, 1); circuitChanged(); }]);
  items.push(["Wyczyść cały obwód", () => { state.cols = []; circuitChanged(); }]);
  ctx.replaceChildren(...items.map(([label, fn]) => {
    const b = document.createElement("button");
    b.setAttribute("role", "menuitem");
    b.textContent = label;
    b.addEventListener("click", () => { closeCtx(); fn(); });
    return b;
  }));
  ctx.hidden = false;
  ctx.style.left = `${Math.min(e.clientX, innerWidth - ctx.offsetWidth - 8)}px`;
  ctx.style.top = `${Math.min(e.clientY, innerHeight - ctx.offsetHeight - 8)}px`;
  ctx.querySelector("button").focus();
});
document.addEventListener("pointerdown", (e) => { if (!ctx.hidden && !ctx.contains(e.target)) closeCtx(); });
ctx.addEventListener("keydown", (e) => {
  const btns = [...ctx.querySelectorAll("button")], i = btns.indexOf(document.activeElement);
  if (e.key === "Escape") { closeCtx(); grid.focus(); }
  if (e.key === "ArrowDown") { e.preventDefault(); btns[(i + 1) % btns.length].focus(); }
  if (e.key === "ArrowUp") { e.preventDefault(); btns[(i - 1 + btns.length) % btns.length].focus(); }
});

// ======================= podgląd stanu =======================
let previewTimer = null;
function schedulePreview() {
  clearTimeout(previewTimer);
  previewTimer = setTimeout(renderPreview, 40);
}
function renderPreview() {
  const box = $("#preview");
  try {
    const ops = C.buildOps(state.n, state.cols);
    const sv = S.statevector(state.n, ops);
    const probs = S.probabilities(sv);
    const width = Math.max(320, box.clientWidth);
    box.innerHTML = previewSvg(state.n, sv, probs, width, state.n >= 4 ? 220 : 190);
  } catch (e) {
    box.innerHTML = `<p class="hint">Brak podglądu: ${e.message}</p>`;
  }
}

function drawPhaseWheel() {
  let s = "";
  const R = 30, r = 17, steps = 48;
  for (let k = 0; k < steps; k++) {
    const a0 = (k / steps) * 2 * Math.PI, a1 = ((k + 1) / steps) * 2 * Math.PI;
    const pt = (rad, a) => `${(rad * Math.cos(a)).toFixed(2)} ${(-rad * Math.sin(a)).toFixed(2)}`;
    s += `<path d="M${pt(r, a0)} L${pt(R, a0)} A${R} ${R} 0 0 0 ${pt(R, a1)} L${pt(r, a1)} A${r} ${r} 0 0 1 ${pt(r, a0)}Z" fill="hsl(${((a0 * 180) / Math.PI).toFixed(0)} 70% 47%)" stroke="hsl(${((a0 * 180) / Math.PI).toFixed(0)} 70% 47%)" stroke-width="0.6"/>`;
  }
  s += `<text x="35" y="3" text-anchor="start">0</text><text x="0" y="-33" text-anchor="middle">π/2</text><text x="-35" y="3" text-anchor="end">π</text>`;
  const svg = $("#phase-wheel");
  svg.setAttribute("viewBox", "-50 -42 100 84");
  svg.innerHTML = s;
}

// ======================= kod =======================
const codeEl = $("#code");
function setCode(text) {
  codeEl.value = text;
  state.appliedCode = text;
  state.codeModified = false;
  showCodeMsg(null);
}
function showCodeMsg(text, kind = "") {
  const el = $("#code-msg");
  el.hidden = !text;
  el.className = `code-msg ${kind}`;
  el.textContent = text || "";
}
codeEl.addEventListener("input", () => {
  state.codeModified = codeEl.value !== state.appliedCode;
  if (state.codeModified) { showCodeMsg("Kod zmieniony. Zastosuj go, żeby zobaczyć obwód, albo odtwórz kod z obwodu."); markDirty(); }
  else showCodeMsg(null);
});
codeEl.addEventListener("keydown", (e) => {
  if (e.key === "Tab" && !e.shiftKey) {
    e.preventDefault();
    codeEl.setRangeText("    ", codeEl.selectionStart, codeEl.selectionEnd, "end");
    codeEl.dispatchEvent(new Event("input"));
  } else if (e.key === "Enter" && (e.ctrlKey || e.metaKey)) {
    e.preventDefault();
    applyCode();
  }
});

async function applyCode() {
  const text = codeEl.value;
  const btn = $("#apply-code");
  btn.disabled = true;
  try {
    const res = await runCode(text, (m) => { setStatus(m); showCodeMsg(m); });
    if (res.n < 1) throw new Error("obwód musi mieć co najmniej 1 kubit");
    if (res.n > C.MAX_QUBITS) throw new Error(`wersja przeglądarkowa obsługuje do ${C.MAX_QUBITS} kubitów (kod tworzy ${res.n})`);
    state.n = res.n;
    state.cols = C.opsToCols(res.n, res.ops);
    state.mode = "code";
    state.appliedCode = text;
    state.codeModified = false;
    $("#n-input").value = res.n;
    res.warnings.forEach((w) => LOG.warn(w));
    showCodeMsg(res.warnings.length ? `Zastosowano. Uwaga: ${res.warnings.join("; ")}.` : null);
    LOG.info(`Zastosowano kod: ${res.n} kubitów, ${state.cols.length} kolumn`);
    setStatus(`Zastosowano kod: ${res.n} kubitów, ${state.cols.length} kolumn.`);
    renderGrid();
    schedulePreview();
    markDirty();
    return true;
  } catch (e) {
    LOG.error(`Błąd w kodzie: ${e.message}`);
    showCodeMsg(`Błąd w kodzie, ${e.message}`, "error");
    setStatus("Kod ma błąd. Szczegóły nad edytorem kodu.");
    return false;
  } finally {
    btn.disabled = false;
  }
}

$("#apply-code").addEventListener("click", applyCode);
$("#regen-code").addEventListener("click", () => setCode(C.generateCode(state.n, state.cols)));

// ======================= zakładki =======================
const tabs = [...document.querySelectorAll('[role="tab"]')];
let currentTab = "tab-circuit";
async function selectTab(id) {
  if (id === currentTab) return;
  if (currentTab === "tab-code" && state.codeModified) {
    const v = await askChoice("Kod został zmieniony", "Zastosować zmiany w kodzie przed przejściem dalej?", [
      { label: "Zostań w kodzie", value: "stay" },
      { label: "Odrzuć zmiany", value: "discard" },
      { label: "Zastosuj kod", value: "apply", primary: true },
    ]);
    if (v === "stay" || v === "") return;
    if (v === "apply" && !(await applyCode())) return;
    if (v === "discard") setCode(state.appliedCode);
  }
  currentTab = id;
  for (const t of tabs) {
    const on = t.id === id;
    t.setAttribute("aria-selected", String(on));
    t.tabIndex = on ? 0 : -1;
    $(`#${t.getAttribute("aria-controls")}`).hidden = !on;
  }
  if (id === "tab-circuit") schedulePreview();
  if (id === "tab-results" && state.last) renderResults();
}
tabs.forEach((t, i) => {
  t.addEventListener("click", () => selectTab(t.id));
  t.addEventListener("keydown", (e) => {
    const d = e.key === "ArrowRight" ? 1 : e.key === "ArrowLeft" ? -1 : 0;
    if (d) { const n = tabs[(i + d + tabs.length) % tabs.length]; n.focus(); selectTab(n.id); }
  });
});

// ======================= pliki =======================
function markDirty(v = true) {
  state.dirty = v;
  $("#filename").textContent = (state.fileName || "bez nazwy") + (v ? " (niezapisany)" : "");
  try { localStorage.setItem(LS.current, JSON.stringify({ ...qcData(), fileName: state.fileName })); } catch { /* pełna pamięć */ }
}

function qcData() {
  return { num_qubits: state.n, mode: state.mode, cols: state.cols, code: codeEl.value,
           runs: intVal("#runs-input", 1, 100, 10), shots: intVal("#shots-input", 1, 100000, 100) };
}

function intVal(sel, lo, hi, def) {
  const v = Math.round(Number($(sel).value));
  const r = Number.isFinite(v) ? Math.min(hi, Math.max(lo, v)) : def;
  $(sel).value = r;
  return r;
}

async function loadData(d, name, execCode = true) {
  state.n = Math.max(1, Math.min(C.MAX_QUBITS, Number(d.num_qubits) || 2));
  state.cols = C.normalizeCols(d.cols || [], state.n);
  state.fileName = name;
  $("#n-input").value = state.n;
  if (d.runs) $("#runs-input").value = d.runs;
  if (d.shots) $("#shots-input").value = d.shots;
  state.cursor = { q: 0, c: 0 };
  if (d.mode === "code" && d.code) {
    setCode(d.code);
    state.mode = "code";
    renderGrid();
    schedulePreview();
    if (execCode) await applyCode();     // siatka z pliku jest widoczna od razu, kod ją potwierdza
  } else circuitChanged();
  markDirty(false);
  if (name) LOG.info(`Wczytano obwód: ${name}`);
}

async function saveQc() {
  if (state.codeModified && !(await applyCode())) return;
  const text = C.qcFile(qcData());
  const name = state.fileName || "obwod.qc";
  if (window.showSaveFilePicker) {
    try {
      const h = await showSaveFilePicker({ suggestedName: name, types: [{ description: "Obwód kwantowy", accept: { "application/json": [".qc"] } }] });
      const w = await h.createWritable();
      await w.write(text);
      await w.close();
      state.fileName = h.name;
    } catch (e) {
      if (e.name === "AbortError") return;
      download(name, text, "application/json");
    }
  } else download(name, text, "application/json");
  markDirty(false);
  LOG.info(`Zapisano obwód: ${state.fileName || name}`);
  setStatus(`Zapisano ${state.fileName || name}.`);
}

async function newCircuit() {
  if (state.dirty) {
    const v = await askChoice("Nowy obwód", "Obecny obwód ma niezapisane zmiany.", [
      { label: "Anuluj", value: "cancel" },
      { label: "Porzuć zmiany", value: "new" },
      { label: "Zapisz najpierw", value: "save", primary: true },
    ]);
    if (v === "save") await saveQc();
    else if (v !== "new") return;
  }
  state.n = 2; state.cols = []; state.fileName = null;
  $("#n-input").value = 2;
  circuitChanged();
  markDirty(false);
  LOG.info("Nowy obwód");
}

$("#open-input").addEventListener("change", async (e) => {
  const f = e.target.files[0];
  e.target.value = "";
  if (!f) return;
  try { await loadData(C.parseQcFile(await f.text()), f.name); }
  catch (err) { LOG.error(`Nie udało się wczytać ${f.name}: ${err.message}`); setStatus(`Nie udało się wczytać ${f.name}: ${err.message}`); }
});

async function loadExamples() {
  const box = $("#examples-menu");
  try {
    const list = await (await fetch("przyklady/index.json")).json();
    for (const ex of list) {
      const b = document.createElement("button");
      b.setAttribute("role", "menuitem");
      b.textContent = ex.title;
      b.addEventListener("click", async () => {
        closeMenu();
        try { await loadData(C.parseQcFile(await (await fetch(`przyklady/${ex.file}`)).text()), ex.file); }
        catch (err) { LOG.error(`Nie udało się wczytać przykładu: ${err.message}`); }
      });
      box.append(b);
    }
  } catch { box.hidden = true; }
}

// ---------- wyniki do pliku ----------
function resultsFor(kind) {
  if (!state.last) { setStatus("Brak wyników. Najpierw uruchom symulację albo IBM."); return null; }
  return state.last;
}
function resultBase(res) {
  return `wyniki_${res.source === "IBM" ? "ibm" : "sym"}_${res.timestamp.replace(/:/g, "-")}`;
}
function saveResultsJson() {
  const res = resultsFor(); if (!res) return;
  const { _circuit, ...data } = res;
  download(`${resultBase(res)}.json`, JSON.stringify({ ...data, total: totals(res), circuit: _circuit }, null, 2), "application/json");
  LOG.info(`Zapisano wyniki: ${resultBase(res)}.json`);
}
function saveResultsCsv() {
  const res = resultsFor(); if (!res) return;
  const tot = totals(res), N = res.runs * res.shots;
  const states = [...new Set([...Object.keys(tot), ...Object.keys(res.expected)])].sort();
  const rows = [["źródło", res.source, "backend", res.backend || "", "job", res.job_id || "", "czas", res.timestamp],
                ["stan", ...res.counts.map((_, i) => `seria ${i + 1}`), "suma", "oczekiwane"]];
  for (const st of states) {
    rows.push([st, ...res.counts.map((c) => c[st] || 0), tot[st] || 0, ((res.expected[st] || 0) * N).toFixed(2).replace(".", ",")]);
  }
  download(`${resultBase(res)}.csv`, "﻿" + rows.map((r) => r.join(";")).join("\r\n"), "text/csv");
  LOG.info(`Zapisano wyniki: ${resultBase(res)}.csv`);
}
function saveChart(kind) {
  const res = resultsFor(); if (!res) return;
  const svg = resultsSvg(res, 1100, 560);
  if (kind === "svg") { download(`${resultBase(res)}.svg`, svg, "image/svg+xml"); return; }
  const img = new Image();
  img.onload = () => {
    const cv = document.createElement("canvas");
    cv.width = 2200; cv.height = 1120;
    const g = cv.getContext("2d");
    g.drawImage(img, 0, 0, 2200, 1120);
    cv.toBlob((b) => download(`${resultBase(res)}.png`, b), "image/png");
  };
  img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
  LOG.info(`Zapisano wykres: ${resultBase(res)}.png`);
}
function saveLog() {
  const d = new Date();
  download(`qc_${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}_${pad(d.getHours())}-${pad(d.getMinutes())}-${pad(d.getSeconds())}.log`,
           logs.join("\n") + "\n", "text/plain");
}

// ======================= uruchamianie =======================
async function prepareRun() {
  if (state.busy) return null;
  if (state.codeModified && !(await applyCode())) { selectTab("tab-code"); return null; }
  const runs = intVal("#runs-input", 1, 100, 10), shots = intVal("#shots-input", 1, 100000, 100);
  const ops = C.buildOps(state.n, state.cols);
  if (!ops.length) LOG.warn("Obwód jest pusty, więc wynikiem będą same zera.");
  return { n: state.n, cols: state.cols.map((c) => [...c]), ops, runs, shots, circuit: qcData() };
}

function newResult(p, source) {
  const probs = S.probabilities(S.statevector(p.n, p.ops));
  return { source, backend: null, job_id: null, timestamp: isoNow(), num_qubits: p.n,
           runs: p.runs, shots: p.shots, counts: [], expected: S.expectedDict(p.n, probs),
           _circuit: p.circuit, _probs: probs };
}

async function simulate() {
  const p = await prepareRun();
  if (!p) return;
  setBusy(true, "Symulacja…");
  LOG.info(`Symulacja: ${p.runs} serii x ${p.shots} pomiarów...`);
  await new Promise((r) => setTimeout(r, 20));
  try {
    const res = newResult(p, "symulacja");
    for (let i = 0; i < p.runs; i++) {
      const c = S.sampleCounts(p.n, res._probs, p.shots);
      res.counts.push(c);
      LOG.debug(`Seria ${i + 1}: ${JSON.stringify(c)}`);
    }
    delete res._probs;
    LOG.info("Symulacja zakończona.");
    showResult(res);
  } catch (e) {
    LOG.error(e.message);
    setStatus(`Błąd symulacji: ${e.message}`);
  } finally { setBusy(false); }
}

function renderResults() {
  const box = $("#results-chart");
  const w = Math.max(360, Math.min(1100, box.clientWidth - 32));
  box.innerHTML = resultsSvg(state.last, w, Math.round(Math.max(340, Math.min(560, w * 0.55))));
  $("#summary").textContent = summaryText(state.last);
}

function showResult(res) {
  state.last = res;
  selectTab("tab-results");
  renderResults();
  const where = res.source === "symulacja" ? "symulacji" : `IBM (${res.backend})`;
  setStatus(`Gotowe: wyniki z ${where}. Zapiszesz je w menu Plik.`);
}

// ---------- klucz IBM ----------
function getKey() {
  try {
    const raw = sessionStorage.getItem(LS.key) || localStorage.getItem(LS.key);
    return raw ? JSON.parse(raw) : null;
  } catch { return null; }
}
function updateKeyState() {
  const k = getKey();
  $("#key-state").textContent = k ? `Klucz IBM: ustawiony${localStorage.getItem(LS.key) ? " (zapamiętany)" : " (do zamknięcia karty)"}` : "Klucz IBM: brak";
}
async function keyDialog() {
  const k = getKey();
  $("#key-input").value = k?.apikey || "";
  $("#instance-input").value = k?.instance || "";
  $("#key-remember").checked = !!localStorage.getItem(LS.key);
  const v = await openDialog($("#dlg-key"));
  if (v === "forget") {
    sessionStorage.removeItem(LS.key); localStorage.removeItem(LS.key);
    LOG.info("Usunięto klucz IBM z przeglądarki.");
  } else if (v === "ok") {
    const apikey = $("#key-input").value.trim(), instance = $("#instance-input").value.trim();
    sessionStorage.removeItem(LS.key); localStorage.removeItem(LS.key);
    if (apikey) {
      const store = $("#key-remember").checked ? localStorage : sessionStorage;
      store.setItem(LS.key, JSON.stringify({ apikey, instance: instance || null }));
      LOG.info("Zapisano klucz IBM w przeglądarce.");
    }
  }
  updateKeyState();
  return !!getKey();
}

async function api(action, body) {
  let r;
  try {
    r = await fetch("/api/ibm", { method: "POST", headers: { "Content-Type": "application/json" },
                                  body: JSON.stringify({ action, ...body }) });
  } catch {
    throw new Error("brak połączenia z serwerem strony");
  }
  let data = {};
  try { data = await r.json(); } catch { /* nie-JSON */ }
  if (r.status === 404 && !data.error) throw new Error("ta kopia strony nie ma funkcji serwerowej /api/ibm (uruchom ją na Vercelu albo przez dev_server.py)");
  if (!r.ok || data.error) throw new Error(data.error || `serwer odpowiedział kodem ${r.status}`);
  return data;
}

// ---------- stan konta ----------
const esc = (t) => String(t).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
const fmtRu = (v) => (v == null ? "?" : String(Number(v.toFixed(3))));
async function accountDialog() {
  if (state.busy) return;
  if (!getKey() && !(await keyDialog())) { setStatus("Do sprawdzenia konta IBM potrzebny jest Twój klucz API."); return; }
  const key = getKey();
  setBusy(true, "Pobieranie stanu konta IBM. Łączenie zwykle trwa 15–30 s…");
  LOG.info("Pobieranie stanu konta IBM...");
  let a;
  try {
    a = await api("account", { apikey: key.apikey, instance: key.instance });
  } catch (e) {
    LOG.error(`Nie udało się pobrać stanu konta: ${e.message}`);
    setStatus(`Nie udało się pobrać stanu konta: ${e.message}`);
    setBusy(false);
    return;
  } finally { setBusy(false); }
  LOG.info(`Konto IBM: zużyto ${fmtRu(a.consumed_ru)} RU, zostało ${fmtRu(a.remaining_ru)} RU z ${fmtRu(a.limit_ru)} RU`);
  setStatus(a.remaining_ru != null ? `Konto IBM: zostało ${fmtRu(a.remaining_ru)} RU` : "Konto IBM: brak limitu");
  const rows = [], add = (k, v, cls = "") => rows.push(`<dt>${k}</dt><dd class="${cls}">${v}</dd>`);
  const meter = $("#account-meter");
  if (a.remaining_ru != null) {
    add("Zostało", `${a.remaining_s} s = ${fmtRu(a.remaining_ru)} RU`, "big");
    add("Zużyte", `${a.consumed_s} s = ${fmtRu(a.consumed_ru)} RU`);
    add("Limit", `${a.limit_s} s = ${fmtRu(a.limit_ru)} RU`);
    const used = a.limit_ru ? Math.min(1, (a.consumed_ru || 0) / a.limit_ru) : 0;
    meter.hidden = !a.limit_ru;
    meter.classList.toggle("low", used > 0.8);
    meter.firstElementChild.style.width = `${(used * 100).toFixed(1)}%`;
    meter.setAttribute("aria-label", `Zużyto ${(used * 100).toFixed(0)}% limitu`);
  } else {
    meter.hidden = true;
    add("Limit", "IBM nie podał limitu dla tej instancji");
  }
  add("Instancja", esc(`${a.instance || "?"}${a.plan ? ` (plan ${a.plan})` : ""}`));
  if (a.period_start) add("Okres", `${a.period_start.slice(0, 10)} – ${(a.period_end || "").slice(0, 10)}`);
  try {
    const hist = JSON.parse(localStorage.getItem(LS.history) || "[]");
    if (hist.length) add("Zadania z tej przeglądarki", `${hist.length}, razem ${fmtRu(hist.reduce((t, h) => t + (h.actual_ru || 0), 0))} RU`);
  } catch { /* brak historii */ }
  $("#account-body").innerHTML = rows.join("");
  $("#account-note").textContent = (a.limit_reached ? "Limit wyczerpany: nowe zadania poczekają, aż zwolni się pula. " : "")
    + "Plan Open liczy zużycie z ostatnich 28 dni, więc starsze zadania stopniowo wracają do puli. Sprawdzenie konta nie zużywa RU.";
  await openDialog($("#dlg-account"));
}

// ---------- wycena ----------
function usageCorrection() {
  try {
    const hist = JSON.parse(localStorage.getItem(LS.history) || "[]").slice(-10);
    const ratios = hist.filter((h) => h.actual_ru && h.estimated_raw_s).map((h) => (h.actual_ru * 60) / h.estimated_raw_s).sort((a, b) => a - b);
    return ratios.length ? ratios[Math.floor(ratios.length / 2)] : 1;
  } catch { return 1; }
}

function fillQuote(q) {
  const dl = $("#quote-body"), rows = [];
  const add = (k, v, cls = "") => rows.push(`<dt>${k}</dt><dd class="${cls}">${v}</dd>`);
  add("Szacowane zużycie", `ok. ${q.estimated_s.toFixed(1)} s, czyli ${q.estimated_ru.toFixed(3)} RU`, "big");
  add("Realny zakres", `${(q.estimated_s * 0.6).toFixed(1)}–${(q.estimated_s * 1.6).toFixed(1)} s`);
  if (q.remaining_ru != null) {
    add("Zostało w tym okresie", `${q.remaining_s} s = ${q.remaining_ru.toFixed(3)} RU z ${q.limit_ru} RU`);
    add("Po zadaniu", `ok. ${Math.max(0, q.remaining_ru - q.estimated_ru).toFixed(3)} RU`);
  }
  add("Komputer", `${q.backend} (w kolejce ${q.queue} zadań)`);
  add("Obwód po kompilacji", `głębokość ${q.depth}, bramek ${q.gates}, w tym 2-kubitowych ${q.two_qubit_gates}`);
  add("Czas jednego pomiaru", `ok. ${Math.round(q.shot_time_s * 1e6)} µs`);
  add("Pomiary", `${q.runs} serii po ${q.shots}`);
  add("Szansa na przebieg bez błędu", `ok. ${(q.fidelity * 100).toFixed(1)}%`);
  dl.innerHTML = rows.join("");
  const warn = $("#quote-warn"), msgs = [];
  if (q.remaining_ru != null && q.estimated_ru > q.remaining_ru) msgs.push("To zadanie prawdopodobnie przekroczy Twój limit u IBM.");
  if (q.fidelity < 0.05) msgs.push("Obwód ma za dużo bramek dla dzisiejszego sprzętu, więc wynik będzie praktycznie losowym szumem.");
  else if (q.fidelity < 0.5) msgs.push("Spodziewaj się wyraźnego szumu w wynikach.");
  warn.hidden = !msgs.length;
  warn.textContent = msgs.join(" ");
}

const sleep = (ms) => new Promise((r) => setTimeout(r, ms));

async function runIbm() {
  const p = await prepareRun();
  if (!p) return;
  if (!getKey() && !(await keyDialog())) { setStatus("Do uruchomienia na IBM potrzebny jest Twój klucz API."); return; }
  const key = getKey();
  setBusy(true, "Wycena zadania na IBM. Łączenie zwykle trwa 20–40 s…");
  LOG.info("Łączenie z IBM Quantum (wycena)...");
  let q;
  try {
    q = await api("quote", { apikey: key.apikey, instance: key.instance, n: p.n, cols: p.cols, runs: p.runs, shots: p.shots });
  } catch (e) {
    LOG.error(`Wycena nie powiodła się: ${e.message}`);
    setStatus(`Wycena nie powiodła się: ${e.message}`);
    setBusy(false);
    return;
  }
  setBusy(false);
  const corr = usageCorrection();
  q.estimated_s = q.estimated_raw_s * corr;
  q.estimated_ru = q.estimated_s * q.ru_per_s;
  LOG.info(`Wycena: ~${q.estimated_s.toFixed(1)} s = ~${q.estimated_ru.toFixed(3)} RU (głębokość ${q.depth}, bramek 2q ${q.two_qubit_gates}, wierność ~${(q.fidelity * 100).toFixed(1)}%, backend ${q.backend})`);
  setStatus(`Wycena: ok. ${q.estimated_s.toFixed(1)} s ≈ ${q.estimated_ru.toFixed(3)} RU`);
  fillQuote(q);
  if ((await openDialog($("#dlg-quote"))) !== "ok") { LOG.info("Wysyłanie na IBM anulowane."); setStatus("Nie wysłano zadania."); return; }

  setBusy(true, `Wysyłanie na ${q.backend}…`);
  let job;
  try {
    job = await api("submit", { apikey: key.apikey, instance: q.instance, backend: q.backend, n: p.n, cols: p.cols, runs: p.runs, shots: p.shots });
  } catch (e) {
    LOG.error(`Nie udało się wysłać zadania: ${e.message}`);
    setStatus(`Nie udało się wysłać zadania: ${e.message}`);
    setBusy(false);
    return;
  }
  LOG.info(`Job wysłany: ${job.job_id} na ${q.backend}`);
  const pending = { job_id: job.job_id, instance: q.instance, backend: q.backend, p: { ...p, ops: undefined },
                    quote: { estimated_s: q.estimated_s, estimated_ru: q.estimated_ru, estimated_raw_s: q.estimated_raw_s } };
  localStorage.setItem(LS.pending, JSON.stringify(pending));
  await pollJob(pending);
}

const JOB_STATUS = { QUEUED: "w kolejce", INITIALIZING: "przygotowanie", RUNNING: "działa", DONE: "gotowe" };

async function pollJob(pending) {
  const key = getKey();
  const p = { ...pending.p, ops: C.buildOps(pending.p.n, pending.p.cols) };
  setBusy(true, `Zadanie ${pending.job_id} na ${pending.backend}: czekam na wyniki…`);
  let data = null, usageTries = 0, errors = 0;
  for (;;) {
    try {
      data = await api("status", { apikey: key.apikey, instance: pending.instance, job_id: pending.job_id });
      errors = 0;
    } catch (e) {
      if (++errors >= 5) { LOG.error(`Sprawdzanie zadania nie działa: ${e.message}`); setStatus(`Nie mogę sprawdzić zadania ${pending.job_id}: ${e.message}`); setBusy(false); return; }
      await sleep(6000);
      continue;
    }
    if (["ERROR", "CANCELLED"].includes(data.status)) {
      localStorage.removeItem(LS.pending);
      LOG.error(`Zadanie ${pending.job_id} zakończone stanem ${data.status}: ${data.error || ""}`);
      setStatus(`IBM zakończył zadanie stanem ${data.status}. ${data.error || ""}`);
      setBusy(false);
      return;
    }
    if (data.status === "DONE" && data.counts) {
      if (data.usage?.status === "complete" || usageTries >= 10) break;
      usageTries++;
      setStatus("Wyniki są. Pobieram rzeczywiste zużycie…");
    } else setStatus(`Zadanie ${pending.job_id} na ${pending.backend}: ${JOB_STATUS[data.status] || data.status}.`);
    await sleep(data.status === "DONE" ? 2500 : 5000);
  }
  localStorage.removeItem(LS.pending);
  const res = newResult(p, "IBM");
  delete res._probs;
  res.backend = pending.backend;
  res.job_id = pending.job_id;
  res.counts = data.counts;
  data.counts.forEach((c, i) => LOG.debug(`IBM seria ${i + 1}: ${JSON.stringify(c)}`));
  LOG.info("Wyniki z IBM odebrane.");
  const u = data.usage || {};
  res.usage = { estimated_s: +pending.quote.estimated_s.toFixed(3), estimated_ru: +pending.quote.estimated_ru.toFixed(5),
                actual_s: u.qpu_charge_time_seconds ?? null, actual_ru: u.value ?? null };
  if (u.value != null) {
    LOG.info(`Zużycie: ${u.qpu_charge_time_seconds} s = ${u.value} RU (szacowane ${pending.quote.estimated_s.toFixed(1)} s = ${pending.quote.estimated_ru.toFixed(3)} RU)`);
    const hist = JSON.parse(localStorage.getItem(LS.history) || "[]");
    hist.push({ time: res.timestamp, job: pending.job_id, backend: pending.backend, estimated_raw_s: pending.quote.estimated_raw_s,
                actual_s: u.qpu_charge_time_seconds, actual_ru: u.value });
    localStorage.setItem(LS.history, JSON.stringify(hist.slice(-50)));
  } else LOG.warn(`IBM jeszcze nie policzył zużycia zadania ${pending.job_id}.`);
  setBusy(false);
  showResult(res);
}

// ======================= liczba kubitów =======================
$("#n-input").addEventListener("change", async () => {
  const el = $("#n-input");
  const n = intVal("#n-input", 1, C.MAX_QUBITS, state.n);
  if (n === state.n) return;
  const lost = state.cols.some((col) => col.slice(n).some((c) => !C.isEmpty(c)));
  if (lost) {
    const v = await askChoice("Mniej kubitów", "Usunięcie kubitów skasuje stojące na nich bramki.", [
      { label: "Anuluj", value: "cancel" }, { label: "Usuń kubity", value: "ok", primary: true }]);
    if (v !== "ok") { el.value = state.n; return; }
  }
  state.n = n;
  state.cursor.q = Math.min(state.cursor.q, n - 1);
  LOG.debug(`Liczba kubitów: ${n}`);
  circuitChanged();
});
["#runs-input", "#shots-input"].forEach((s) => $(s).addEventListener("change", () => markDirty()));

// ======================= menu i skróty =======================
const fileBtn = $("#file-btn"), fileMenu = $("#file-menu");
function closeMenu() { fileMenu.hidden = true; fileBtn.setAttribute("aria-expanded", "false"); }
fileBtn.addEventListener("click", () => {
  const open = fileMenu.hidden;
  fileMenu.hidden = !open;
  fileBtn.setAttribute("aria-expanded", String(open));
  if (open) fileMenu.querySelector("button").focus();
});
document.addEventListener("pointerdown", (e) => { if (!fileMenu.hidden && !fileMenu.contains(e.target) && e.target !== fileBtn) closeMenu(); });
fileMenu.addEventListener("keydown", (e) => {
  const btns = [...fileMenu.querySelectorAll("button")], i = btns.indexOf(document.activeElement);
  if (e.key === "Escape") { closeMenu(); fileBtn.focus(); }
  if (e.key === "ArrowDown") { e.preventDefault(); btns[(i + 1) % btns.length].focus(); }
  if (e.key === "ArrowUp") { e.preventDefault(); btns[(i - 1 + btns.length) % btns.length].focus(); }
});

const ACTIONS = {
  new: newCircuit, open: () => $("#open-input").click(), save: saveQc,
  "save-json": saveResultsJson, "save-csv": saveResultsCsv, "save-svg": () => saveChart("svg"),
  "save-png": () => saveChart("png"), "save-log": saveLog, key: keyDialog, account: accountDialog,
};
document.addEventListener("click", (e) => {
  const b = e.target.closest("[data-act]");
  if (!b) return;
  closeMenu();
  ACTIONS[b.dataset.act]?.();
});

$("#sim-btn").addEventListener("click", simulate);
$("#ibm-btn").addEventListener("click", runIbm);

document.addEventListener("keydown", (e) => {
  if (document.querySelector("dialog[open]")) return;
  if (e.key === "F5") { e.preventDefault(); simulate(); }
  else if (e.key === "F6") { e.preventDefault(); runIbm(); }
  else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") { e.preventDefault(); saveQc(); }
  else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "o") { e.preventDefault(); $("#open-input").click(); }
  else if ((e.ctrlKey || e.metaKey) && e.altKey && e.key.toLowerCase() === "n") { e.preventDefault(); newCircuit(); }
});

let resizeTimer;
window.addEventListener("resize", () => {
  clearTimeout(resizeTimer);
  resizeTimer = setTimeout(() => { schedulePreview(); if (state.last && currentTab === "tab-results") renderResults(); }, 120);
});

// ======================= powiadomienie: open source i klucz =======================
function showNotice() {
  let seen = false;
  try { seen = localStorage.getItem(LS.notice) === "1"; } catch { /* brak pamięci */ }
  if (seen) return;
  const box = $("#notice");
  box.hidden = false;
  $("#notice-ok").addEventListener("click", () => {
    box.hidden = true;
    try { localStorage.setItem(LS.notice, "1"); } catch { /* brak pamięci */ }
  }, { once: true });
}

// ======================= start =======================
async function init() {
  showNotice();
  buildPalette();
  drawPhaseWheel();
  updateKeyState();
  LOG.info("Start QC Studio (wersja przeglądarkowa).");
  loadExamples();
  let saved = null;
  try { saved = JSON.parse(localStorage.getItem(LS.current) || "null"); } catch { /* uszkodzone */ }
  if (saved && saved.cols) {
    await loadData(saved, saved.fileName || null, false);
    LOG.info("Przywrócono obwód z poprzedniej wizyty.");
  } else circuitChanged();
  markDirty(false);

  const pending = JSON.parse(localStorage.getItem(LS.pending) || "null");
  if (pending && getKey()) {
    const v = await askChoice("Niedokończone zadanie IBM", `Zadanie ${pending.job_id} na ${pending.backend} było wysłane przed zamknięciem strony. Sprawdzić teraz jego wyniki?`, [
      { label: "Zapomnij o nim", value: "drop" }, { label: "Później", value: "later" }, { label: "Sprawdź wyniki", value: "ok", primary: true }]);
    if (v === "ok") pollJob(pending);
    else if (v === "drop") localStorage.removeItem(LS.pending);
  }
}
init();
