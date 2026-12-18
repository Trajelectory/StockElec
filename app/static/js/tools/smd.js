/* Code de résistance CMS : 3 chiffres, 4 chiffres, notation R et EIA-96. */
import { fmt, stock, same, loc, esc } from "./common.js";

const EIA96 = [100, 102, 105, 107, 110, 113, 115, 118, 121, 124, 127, 130, 133, 137, 140, 143, 147, 150, 154, 158,
  162, 165, 169, 174, 178, 182, 187, 191, 196, 200, 205, 210, 215, 221, 226, 232, 237, 243, 249, 255,
  261, 267, 274, 280, 287, 294, 301, 309, 316, 324, 332, 340, 348, 357, 365, 374, 383, 392, 402, 412,
  422, 432, 442, 453, 464, 475, 487, 499, 511, 523, 536, 549, 562, 576, 590, 604, 619, 634, 649, 665,
  681, 698, 715, 732, 750, 768, 787, 806, 825, 845, 866, 887, 909, 931, 953, 976];
const EIA96_MULT = { Z: 0.001, Y: 0.01, R: 0.01, X: 0.1, S: 0.1, A: 1, B: 10, H: 10, C: 100, D: 1e3, E: 1e4, F: 1e5 };

/** Code → { v, kind, tol } ou null. */
export function decode(raw) {
  const c = raw.trim().toUpperCase();
  let m;
  if ((m = c.match(/^(\d*)R(\d+)$/)) || (m = c.match(/^(\d+)R$/))) {
    return { v: parseFloat(`${m[1] || "0"}.${m[2] || "0"}`), kind: "Notation R (le R marque la virgule)", tol: "" };
  }
  if (/^\d{3}$/.test(c)) return { v: +c.slice(0, 2) * 10 ** +c[2], kind: "Code à 3 chiffres", tol: "±5 %" };
  if (/^\d{4}$/.test(c)) return { v: +c.slice(0, 3) * 10 ** +c[3], kind: "Code à 4 chiffres", tol: "±1 %" };
  if ((m = c.match(/^(\d{2})([A-Z])$/)) && EIA96_MULT[m[2]] !== undefined && +m[1] >= 1 && +m[1] <= 96) {
    return { v: parseFloat((EIA96[+m[1] - 1] * EIA96_MULT[m[2]]).toPrecision(3)), kind: "Code EIA-96", tol: "±1 %" };
  }
  return null;
}

export function init(root) {
  const input = root.querySelector("[data-smd]");
  const show = root.querySelector("[data-smd-show]");
  const kind = root.querySelector("[data-smd-kind]");
  const setOut = (key, html, hint, tone) => {
    const el = root.querySelector(`[data-res="${key}"]`);
    el.querySelector("[data-out]").innerHTML = html;
    el.querySelector("[data-hint]").innerHTML = hint;
    el.classList.toggle("is-ok", tone === "ok");
    el.classList.toggle("is-err", tone === "err");
  };
  let resistors = null;

  const calc = () => {
    const code = input.value.trim().toUpperCase();
    show.textContent = code || "—";
    const d = code ? decode(code) : null;
    kind.textContent = d ? d.kind : "Code";
    setOut("value", d ? fmt(d.v, "Ω") : "—", d ? (d.tol ? `tolérance ${d.tol}` : "") : (code ? "code non reconnu" : "tape le code"), d ? "" : (code ? "err" : ""));
    if (!d) { setOut("stock", "—", ""); return; }
    if (!resistors) { setOut("stock", "…", "chargement du stock"); return; }
    const hits = resistors.filter((r) => same(r.v, d.v));
    const q = encodeURIComponent(`${fmt(d.v, "Ω").replace(/\s/g, "")} resistor`);
    setOut("stock", hits.length
      ? hits.slice(0, 3).map((r) => `<span class="tl-hit">✓ <a href="${esc(r.url)}">${fmt(r.v, "Ω")} ${esc(r.pkg)}</a> ${loc(r)} <span class="tl-muted">${r.qty} pcs</span></span>`).join("")
      : `Pas en stock · <a href="https://www.lcsc.com/search?q=${q}" target="_blank" rel="noopener">chercher chez LCSC</a>`,
    "", hits.length ? "ok" : "");
  };
  input.addEventListener("input", calc);
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-ex]");
    if (b) { input.value = b.dataset.ex; calc(); input.focus(); }
  });
  stock(root, "ohm").then((list) => { resistors = list; calc(); });
  calc();
}
