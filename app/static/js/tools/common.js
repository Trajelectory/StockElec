/* Outils : briques communes (lecture des nombres, formatage, séries E, stock). */

const PREFIX = { p: 1e-12, n: 1e-9, u: 1e-6, "µ": 1e-6, m: 1e-3, k: 1e3, K: 1e3, M: 1e6, G: 1e9 };

/** « 4k7 » → 4700, « 100n » → 1e-7, « 3,3 » → 3.3, « 0R1 » → 0.1, « 10 mA » → 0.01. NaN sinon. */
export function num(raw) {
  const s = String(raw ?? "").trim().replace(/\s+/g, "");
  const m = s.match(/^(\d*(?:[.,]\d+)?|\d+[.,]?)([pnuµmkKMGR])?(\d{1,3})?([a-zA-ZΩ°]*)$/);
  if (!m || !m[1] || (m[3] && !m[2])) return NaN;
  let [, n, pre, tail] = m;
  n = n.replace(",", ".");
  if (tail) { if (n.includes(".")) return NaN; n = `${n}.${tail}`; }
  const v = parseFloat(n);
  if (!isFinite(v)) return NaN;
  return pre && pre !== "R" ? v * PREFIX[pre] : v;
}

/** 4700 → « 4,7 kΩ » ; 3 chiffres significatifs par défaut. */
export function fmt(v, unit = "", digits = 3) {
  if (v === null || v === undefined || !isFinite(v)) return "—";
  if (v === 0) return `0\u00a0${unit}`.trim();
  const steps = [["G", 1e9], ["M", 1e6], ["k", 1e3], ["", 1], ["m", 1e-3], ["µ", 1e-6], ["n", 1e-9], ["p", 1e-12]];
  const a = Math.abs(v);
  let [pre, mult] = steps.find(([, m]) => a >= m * 0.9995) || steps[steps.length - 1];
  if (unit === "Ω" && mult < 1) [pre, mult] = ["", 1];      // pas de « mΩ » pour 0,47 Ω
  if (unit === "%") [pre, mult] = ["", 1];
  return `${dec(v / mult, digits)}\u00a0${pre}${unit}`.trim();
}

/** Nombre à la française : 3 chiffres significatifs, virgule décimale. */
export function dec(v, digits = 3) {
  if (!isFinite(v)) return "—";
  return String(parseFloat(v.toPrecision(digits))).replace(".", ",");
}

export const pct = (e) => `${e >= 0 ? "+" : "−"}${Math.abs(e * 100).toFixed(1).replace(".", ",")} %`;

/** Classe de couleur d'un écart relatif. */
export const errTone = (e) => (Math.abs(e) < 0.01 ? "ok" : Math.abs(e) < 0.03 ? "warn" : "off");

const BASES = {
  E6: [1.0, 1.5, 2.2, 3.3, 4.7, 6.8],
  E12: [1.0, 1.2, 1.5, 1.8, 2.2, 2.7, 3.3, 3.9, 4.7, 5.6, 6.8, 8.2],
  E24: [1.0, 1.1, 1.2, 1.3, 1.5, 1.6, 1.8, 2.0, 2.2, 2.4, 2.7, 3.0, 3.3, 3.6, 3.9, 4.3, 4.7, 5.1, 5.6, 6.2, 6.8, 7.5, 8.2, 9.1],
};

/** Valeurs d'une série E entre min et max inclus. */
export function series(name, min, max) {
  const out = [];
  for (let e = Math.floor(Math.log10(min)) - 1; e <= Math.ceil(Math.log10(max)); e++) {
    for (const b of BASES[name]) {
      const v = parseFloat((b * 10 ** e).toPrecision(3));
      if (v >= min * 0.9999 && v <= max * 1.0001) out.push(v);
    }
  }
  return out;
}

/** Plus petite valeur de la série ≥ v. */
export const seriesAbove = (name, v) => series(name, v / 10, v * 10).find((x) => x >= v * 0.9999);

const stockCache = {};
/** Composants du stock pour une unité : kind = ohm | farad | henry. */
export function stock(root, kind) {
  if (!stockCache[kind]) {
    stockCache[kind] = fetch(root.dataset.stockUrl.replace("KIND", kind))
      .then((r) => (r.ok ? r.json() : []))
      .catch(() => []);
  }
  return stockCache[kind];
}

/** Valeurs égales à 0,1 % près. */
export const same = (a, b) => Math.abs(a - b) <= 1e-3 * Math.max(Math.abs(a), Math.abs(b));

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
export { esc };

/** Pastille d'emplacement cliquable. */
export function loc(item) {
  if (!item) return "";
  return item.loc
    ? `<a class="tl-loc" href="${esc(item.loc_url)}" title="Voir dans le rangement · ${esc(item.desc)}">⌖ ${esc(item.loc)}</a>`
    : `<a class="tl-loc tl-loc--none" href="${esc(item.url)}" title="${esc(item.desc)}">à ranger</a>`;
}

/** Remplit un bloc de résultat [data-res=key]. */
export function out(root, key, value, hint = "", tone = "") {
  const el = root.querySelector(`[data-res="${key}"]`);
  if (!el) return;
  el.querySelector("[data-out]").innerHTML = value;
  el.querySelector("[data-hint]").innerHTML = hint;
  el.classList.remove("is-ok", "is-warn", "is-err");
  if (tone) el.classList.add(`is-${tone}`);
}

/** Valeurs des champs [data-in] lues avec num(). */
export function inputs(root) {
  const vals = {};
  root.querySelectorAll("[data-in]").forEach((el) => { vals[el.dataset.in] = num(el.value); });
  return vals;
}

/** Onglets [data-mode] : affiche les [data-when~=mode] correspondants (attribut hidden : marche aussi sur les <svg>). */
export function modes(root, onChange) {
  let current = root.querySelector("[data-mode].is-on")?.dataset.mode;
  const apply = () => {
    root.querySelectorAll("[data-mode]").forEach((b) => {
      b.classList.toggle("is-on", b.dataset.mode === current);
      b.setAttribute("aria-selected", String(b.dataset.mode === current));
    });
    root.querySelectorAll("[data-when]").forEach((el) => { el.toggleAttribute("hidden", !el.dataset.when.split(" ").includes(current)); });
  };
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-mode]");
    if (!b || b.dataset.mode === current) return;
    current = b.dataset.mode;
    apply();
    onChange(current);
  });
  apply();
  return () => current;
}

/** Recalcule à chaque saisie dans un champ de l'outil. */
export function live(root, fn) {
  root.addEventListener("input", (e) => { if (e.target.matches("input, select")) fn(); });
  root.addEventListener("change", (e) => { if (e.target.matches("select")) fn(); });
  fn();
}

/** Tableau de couples de résistances (diviseur, régulateur). */
export function pairsTable(pairs, unitOut, labels = ["R1", "R2"]) {
  if (!pairs.length) return `<p class="tl-empty">Pas assez de résistances en stock pour proposer un couple.</p>`;
  return pairs.map((p) => `
    <div class="tl-row tl-row--pairs">
      <span class="tl-row__val"><b class="mono">${fmt(p.a.v, "Ω")}</b>${loc(p.a)}</span>
      <span class="tl-row__val"><b class="mono">${fmt(p.b.v, "Ω")}</b>${loc(p.b)}</span>
      <span class="mono">${dec(p.out, 4)} ${unitOut}</span>
      <span class="tl-pill tl-pill--${errTone(p.err)}">${pct(p.err)}</span>
    </div>`).join("");
}
