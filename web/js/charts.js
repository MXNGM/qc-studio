// Wykresy jako SVG (bez bibliotek).
import { bits } from "./sim.js";

export const COLORS = ["#2f6fdc", "#e8743b", "#1a9e7a", "#d9a21b",
                       "#d9679a", "#3f8f2f", "#6a4ce2", "#d4414a"];

const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

function niceMax(v) {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v));
  for (const m of [1, 2, 2.5, 5, 10]) if (m * p >= v) return m * p;
  return 10 * p;
}

function axisY(x0, y0, h, max, w, fmt) {
  let s = "";
  for (let k = 0; k <= 4; k++) {
    const v = (max * k) / 4, y = y0 - (h * k) / 4;
    s += `<line x1="${x0}" x2="${x0 + w}" y1="${y}" y2="${y}" class="gridline"/>`;
    s += `<text x="${x0 - 6}" y="${y + 4}" text-anchor="end" class="tick">${fmt(v)}</text>`;
  }
  return s;
}

// --- podgląd na żywo: wysokość = prawdopodobieństwo, kolor = faza amplitudy ---
export function phaseColor(re, im) {
  const deg = ((Math.atan2(im, re) * 180) / Math.PI + 360) % 360;
  return `hsl(${deg.toFixed(0)} 70% 47%)`;
}

export function previewSvg(n, sv, probs, width, height) {
  const N = probs.length;
  let idx = [...Array(N).keys()];
  const narrow = width < 560;
  let title = narrow ? `Stan |q${n - 1}…q0⟩: szansa i faza`
                     : `Stan po obwodzie: prawdopodobieństwo i faza każdej amplitudy |q${n - 1}…q0⟩`;
  // od najbardziej prawdopodobnego; przy remisie w kolejności stanów
  idx.sort((a, b) => (Math.abs(probs[b] - probs[a]) > 1e-12 ? probs[b] - probs[a] : a - b));
  if (N > 32) {
    idx = idx.slice(0, 32);
    title = narrow ? `32 z ${N} stanów |q${n - 1}…q0⟩` : `32 najbardziej prawdopodobne z ${N} stanów |q${n - 1}…q0⟩`;
  }
  const L = 40, R = 12, T = 30, B = n >= 4 ? 64 : 34;
  const w = width - L - R, h = height - T - B;
  const bw = w / idx.length;
  let s = `<svg viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" role="img" aria-label="${esc(title)}">`;
  s += `<text x="${L}" y="16" class="chart-title">${esc(title)}</text>`;
  s += axisY(L, T + h, h, 1, w, (v) => (v === 0 ? "0" : `${Math.round(v * 100)}%`));
  idx.forEach((i, k) => {
    const p = probs[i], bh = Math.max(p * h, p > 1e-9 ? 1.5 : 0);
    const x = L + k * bw + bw * 0.14, y = T + h - bh;
    const label = bits(i, n);
    s += `<rect class="amp" x="${x}" y="${y}" width="${bw * 0.72}" height="${bh}" fill="${phaseColor(sv.re[i], sv.im[i])}">`
       + `<title>|${label}⟩  ${(p * 100).toFixed(2)}%  faza ${((Math.atan2(sv.im[i], sv.re[i]) * 180) / Math.PI).toFixed(0)}°</title></rect>`;
    const cx = L + k * bw + bw / 2;
    s += n >= 4
      ? `<text class="bit" transform="translate(${cx + 4} ${T + h + 8}) rotate(-90)" text-anchor="end">${label}</text>`
      : `<text class="bit" x="${cx}" y="${T + h + 18}" text-anchor="middle">${label}</text>`;
  });
  return s + "</svg>";
}

// --- wyniki (jak w aplikacji desktopowej) ---
export function totals(res) {
  const t = {};
  for (const c of res.counts) for (const [k, v] of Object.entries(c)) t[k] = (t[k] || 0) + v;
  return t;
}

export function resultsSvg(res, width, height) {
  const { num_qubits: n, runs, shots } = res;
  const tot = totals(res), exp = res.expected;
  const title = res.source === "symulacja" ? "Symulacja" : `IBM: ${res.backend}`;
  let s = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${width} ${height}" width="${width}" height="${height}" font-family="Schibsted Grotesk, sans-serif">`;
  s += `<style>.gridline{stroke:#d8e0e8;stroke-width:1}.tick{font-size:11px;fill:#5b6878}.chart-title{font-size:14px;fill:#16233a;font-weight:600}.sub{font-size:12px;fill:#16233a}.bit{font-size:11px;fill:#16233a;font-family:Spline Sans Mono,monospace}</style>`;
  s += `<rect width="${width}" height="${height}" fill="#ffffff"/>`;
  s += `<text x="16" y="22" class="chart-title">${esc(title)}</text>`;

  if (2 ** n <= COLORS.length) {
    // od najczęstszego wyniku; kolor zostaje przypisany do stanu
    const states = [...Array(2 ** n).keys()].map((i) => bits(i, n))
      .sort((a, b) => (tot[b] || 0) - (tot[a] || 0) || (exp[b] || 0) - (exp[a] || 0) || (a < b ? -1 : 1));
    const col = (st) => COLORS[parseInt(st, 2)];
    const gap = 36, L = 48, T = 64, B = 72;
    const w1 = (width - L - gap - 40) * 0.72, w2 = width - L - gap - 40 - w1;
    const h = height - T - B;
    const max1 = niceMax(Math.max(1, ...res.counts.flatMap((c) => states.map((st) => c[st] || 0)),
                                  ...states.map((st) => (exp[st] || 0) * shots)));
    s += `<text x="${L}" y="${T - 22}" class="sub">Wyniki w każdej serii (na ${shots} pomiarów)</text>`;
    s += axisY(L, T + h, h, max1, w1, (v) => Math.round(v));
    const gw = w1 / runs, bw = (gw * 0.8) / states.length;
    res.counts.forEach((c, r) => {
      states.forEach((st, i) => {
        const v = c[st] || 0, bh = (v / max1) * h;
        s += `<rect x="${L + r * gw + gw * 0.1 + i * bw}" y="${T + h - bh}" width="${bw * 0.9}" height="${bh}" fill="${col(st)}"><title>seria ${r + 1}, |${st}⟩: ${v}</title></rect>`;
      });
      s += `<text x="${L + r * gw + gw / 2}" y="${T + h + 16}" text-anchor="middle" class="tick">${r + 1}</text>`;
    });
    states.forEach((st) => {
      const e = (exp[st] || 0) * shots;
      if (e > 0) { const y = T + h - (e / max1) * h; s += `<line x1="${L}" x2="${L + w1}" y1="${y}" y2="${y}" stroke="#5b6878" stroke-dasharray="5 4"/>`; }
    });
    s += `<text x="${L + w1 / 2}" y="${T + h + 32}" text-anchor="middle" class="tick">Numer serii. Linia przerywana to wartość oczekiwana.</text>`;
    // legenda
    states.forEach((st, i) => {
      const lx = L + i * (n * 8 + 36);
      s += `<rect x="${lx}" y="${T + h + 47}" width="10" height="10" fill="${col(st)}"/>`
         + `<text x="${lx + 14}" y="${T + h + 56}" class="bit">|${st}⟩</text>`;
    });
    // suma
    const x2 = L + w1 + gap, max2 = niceMax(Math.max(1, ...states.map((st) => Math.max(tot[st] || 0, (exp[st] || 0) * runs * shots))));
    s += `<text x="${x2}" y="${T - 22}" class="sub">Suma (${runs * shots} pomiarów)</text>`;
    s += axisY(x2, T + h, h, max2, w2, (v) => Math.round(v));
    const sw = w2 / states.length;
    states.forEach((st, i) => {
      const v = tot[st] || 0, bh = (v / max2) * h, x = x2 + i * sw + sw * 0.18;
      s += `<rect x="${x}" y="${T + h - bh}" width="${sw * 0.64}" height="${bh}" fill="${col(st)}"><title>|${st}⟩: ${v}</title></rect>`;
      s += `<text x="${x + sw * 0.32}" y="${T + h - bh - 4}" text-anchor="middle" class="tick">${v}</text>`;
      s += `<text class="bit" ${n === 3 ? `transform="translate(${x + sw * 0.32 + 4} ${T + h + 8}) rotate(-90)" text-anchor="end"` : `x="${x + sw * 0.32}" y="${T + h + 16}" text-anchor="middle"`}>${st}</text>`;
    });
  } else {
    const N = runs * shots;
    const keys = [...new Set([...Object.keys(tot), ...Object.keys(exp).filter((k) => exp[k] > 1e-9)])]
      .sort((a, b) => Math.max(tot[b] || 0, (exp[b] || 0) * N) - Math.max(tot[a] || 0, (exp[a] || 0) * N))
      .slice(0, 24);
    const L = 52, T = 56, B = 30 + n * 7.5, R = 16;
    const w = width - L - R, h = height - T - B;
    const max = niceMax(Math.max(1, ...keys.map((k) => Math.max(tot[k] || 0, (exp[k] || 0) * N))));
    s += `<text x="${L}" y="${T - 22}" class="sub">Najczęstsze stany, suma ${N} pomiarów (kreska = oczekiwane)</text>`;
    s += axisY(L, T + h, h, max, w, (v) => Math.round(v));
    const sw = w / keys.length;
    keys.forEach((k, i) => {
      const v = tot[k] || 0, bh = (v / max) * h, x = L + i * sw + sw * 0.2;
      s += `<rect x="${x}" y="${T + h - bh}" width="${sw * 0.6}" height="${bh}" fill="${COLORS[0]}"><title>|${k}⟩: ${v}</title></rect>`;
      const e = (exp[k] || 0) * N;
      if (e > 0) { const y = T + h - (e / max) * h; s += `<line x1="${x - 3}" x2="${x + sw * 0.6 + 3}" y1="${y}" y2="${y}" stroke="#16233a" stroke-width="2.5"/>`; }
      s += `<text class="bit" transform="translate(${x + sw * 0.3 + 4} ${T + h + 8}) rotate(-90)" text-anchor="end">${k}</text>`;
    });
  }
  return s + "</svg>";
}

export function summaryText(res) {
  const { runs, shots } = res, N = runs * shots, tot = totals(res);
  const w = Math.max(6, res.num_qubits + 2);
  const lines = [`Źródło:   ${res.source}${res.backend ? ` (${res.backend})` : ""}`];
  if (res.job_id) lines.push(`Job:      ${res.job_id}`);
  lines.push(`Czas:     ${res.timestamp}`, `Pomiary:  ${runs} serii x ${shots} = ${N}`);
  if (res.usage) {
    const u = res.usage;
    const act = u.actual_ru != null ? `${u.actual_s} s = ${u.actual_ru.toFixed(4)} RU` : "jeszcze nieznane";
    lines.push(`Zużycie:  ${act} (szac. ${u.estimated_s.toFixed(1)} s = ${u.estimated_ru.toFixed(4)} RU)`);
  }
  lines.push("", `${"stan".padEnd(w)} ${"wynik".padStart(8)} ${"%".padStart(7)} ${"oczek. %".padStart(9)}`);
  const states = [...new Set([...Object.keys(tot), ...Object.keys(res.expected).filter((k) => res.expected[k] > 1e-12)])]
    .sort((a, b) => (tot[b] || 0) - (tot[a] || 0));
  for (const st of states.slice(0, 64)) {
    lines.push(`${st.padEnd(w)} ${String(tot[st] || 0).padStart(8)} ${((100 * (tot[st] || 0)) / N).toFixed(2).padStart(6)}% ${(100 * (res.expected[st] || 0)).toFixed(2).padStart(8)}%`);
  }
  if (states.length > 64) lines.push(`... i ${states.length - 64} innych stanów`);
  return lines.join("\n");
}
