/* Condensateurs : décodage des marquages (104, 4n7, 2A223J…), conversion
   pF / nF / µF, table des codes courants avec ce qui est en stock. */
import { dec, fmt, stock, same, loc, esc } from "./common.js";

const TOL = { B: "±0,1 pF", C: "±0,25 pF", D: "±0,5 pF", F: "±1 %", G: "±2 %", J: "±5 %", K: "±10 %", M: "±20 %", Z: "+80 / −20 %" };
const VOLT = { "0G": 4, "0L": 5.5, "0J": 6.3, "1A": 10, "1C": 16, "1E": 25, "1V": 35, "1H": 50, "1J": 63, "1K": 80,
  "2A": 100, "2Q": 110, "2B": 125, "2C": 160, "2Z": 180, "2D": 200, "2P": 220, "2E": 250, "2F": 315, "2V": 350,
  "2G": 400, "2W": 450, "2H": 500, "2J": 630, "3A": 1000 };
const CODES = ["100", "220", "470", "101", "221", "471", "102", "222", "472", "103", "223", "473", "104", "224", "474", "105", "225", "475", "106"];

/** Marquage → { pF, tol, volt } ou null. */
export function decode(raw) {
  let c = raw.trim().toUpperCase().replace(/\s+/g, "");
  let volt = null, tol = null, m;
  // Code de tension EIA (2A = 100 V) devant un code à 3 chiffres : 2A223J
  if ((m = c.match(/^([0-3][A-Z])(\d{3}[A-Z]?)$/)) && VOLT[m[1]]) { volt = VOLT[m[1]]; c = m[2]; }
  if ((m = c.match(/^(.*\d)([BCDFGJKMZ])$/))) { tol = TOL[m[2]]; c = m[1]; }
  let pF = null;
  if (/^\d{3}$/.test(c)) pF = +c.slice(0, 2) * 10 ** +c[2];
  else if (/^\d{1,2}$/.test(c)) pF = +c;
  else if ((m = c.match(/^(\d*)([PNU])(\d*)$/)) && (m[1] || m[3])) {
    pF = parseFloat(`${m[1] || "0"}.${m[3] || "0"}`) * { P: 1, N: 1e3, U: 1e6 }[m[2]];
  }
  return pF === null ? null : { pF, tol, volt };
}

const triple = (pF) => [pF, pF / 1e3, pF / 1e6].map((v) => dec(v, 4));

export function init(root) {
  const code = root.querySelector("[data-cap-code]");
  const fields = { pf: 1, nf: 1e3, uf: 1e6 };
  let caps = null;
  const inStock = (pF) => (caps || []).filter((c) => same(c.v, pF * 1e-12));

  const setOut = (key, html, hint, tone) => {
    const el = root.querySelector(`[data-res="${key}"]`);
    el.querySelector("[data-out]").innerHTML = html;
    el.querySelector("[data-hint]").innerHTML = hint;
    el.classList.toggle("is-ok", tone === "ok");
    el.classList.toggle("is-err", tone === "err");
  };

  const decodeNow = () => {
    const d = code.value.trim() ? decode(code.value) : null;
    if (!d) {
      setOut("decode", "—", code.value.trim() ? "format non reconnu : essaie 104, 4n7, 2A223J…" : "tape le marquage", code.value.trim() ? "err" : "");
      setOut("stock", "—", "");
      return;
    }
    const [p, n, u] = triple(d.pF);
    setOut("decode", fmt(d.pF * 1e-12, "F"), `${p} pF = ${n} nF = ${u} µF${d.tol ? ` · tolérance ${d.tol}` : ""}${d.volt ? ` · ${dec(d.volt)} V` : ""}`);
    if (!caps) { setOut("stock", "…", "chargement du stock"); return; }
    const hits = inStock(d.pF);
    setOut("stock", hits.length
      ? hits.slice(0, 3).map((c) => `<span class="tl-hit">✓ <a href="${esc(c.url)}">${esc(c.desc)}</a> ${loc(c)}</span>`).join("")
      : `Pas en stock · <a href="https://www.lcsc.com/search?q=${encodeURIComponent(fmt(d.pF * 1e-12, "F").replace(/\s/g, "") + " capacitor")}" target="_blank" rel="noopener">chercher chez LCSC</a>`,
    "", hits.length ? "ok" : "");
  };

  const table = () => {
    root.querySelector("[data-cap-table]").innerHTML = CODES.map((c) => {
      const pF = decode(c).pF, [p, n, u] = triple(pF), hits = inStock(pF);
      return `<div class="tl-row tl-row--cap"><b class="mono">${c}</b><span class="mono">${p}</span><span class="mono">${n}</span><span class="mono">${u}</span>
        <span>${hits.length ? `${loc(hits[0])}<span class="tl-muted">${hits.reduce((s, h) => s + h.qty, 0)} pcs</span>` : `<span class="tl-muted">—</span>`}</span></div>`;
    }).join("");
  };

  root.addEventListener("input", (e) => {
    if (e.target === code) { decodeNow(); return; }
    const key = e.target.dataset.in;
    if (!fields[key]) return;
    const v = parseFloat(e.target.value.replace(",", "."));
    if (!isFinite(v)) return;
    const pF = v * fields[key];
    Object.keys(fields).forEach((k) => {
      if (k !== key) root.querySelector(`[data-in="${k}"]`).value = dec(pF / fields[k], 6);
    });
  });
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-ex]");
    if (b) { code.value = b.dataset.ex; decodeNow(); }
  });
  decodeNow();
  table();
  stock(root, "farad").then((list) => { caps = list; decodeNow(); table(); });
}
