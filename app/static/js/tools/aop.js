/* Fiche AOP : couple Rf / Rg pour un gain, bande passante (GBW / gain de bruit) et limite du slew rate. */
import { inputs, out, fmt, dec, series, stock, live, modes, pairsTable } from "./common.js";

/** Rapport Rf / Rg pour un gain donné (en valeur absolue). */
const ratioFor = (mode, g) => (mode === "inv" ? g : g - 1);
const gainOf = (mode, rf, rg) => (mode === "inv" ? rf / rg : 1 + rf / rg);

/** Meilleurs couples (Rf, Rg) ; Rg de préférence entre 1 k et 100 k. */
function gainPairs(rs, mode, g, n) {
  const want = ratioFor(mode, g);
  if (!(want > 0)) return [];
  const pairs = [];
  for (const rg of rs) {
    if (rg.v < 100 || rg.v > 1e6) continue;
    for (const rf of rs) {
      const r = rf.v / rg.v;
      if (r < want / 1.2 || r > want * 1.2) continue;
      const got = gainOf(mode, rf.v, rg.v);
      pairs.push({ a: rf, b: rg, out: got, err: (got - g) / g });
    }
  }
  const score = (p) => Math.abs(p.err) + 0.002 * Math.abs(Math.log10(p.b.v / 1e4));
  return pairs.sort((x, y) => score(x) - score(y)).slice(0, n);
}

export function init(root) {
  const pairsEl = root.querySelector("[data-pairs]");
  const E24 = series("E24", 100, 1e7).map((v) => ({ v }));
  let rs = null;

  const calc = () => {
    const v = inputs(root);
    const m = mode();
    const [gbw, sr] = root.querySelector("[data-amp]").value.split("|").map(Number);
    const g = Math.abs(v.g);
    const okG = g > 0 && (m === "inv" || g >= 1);
    const best = okG ? gainPairs(E24, m, g, 1)[0] : null;
    const follower = m === "noninv" && g === 1;
    out(root, "main", follower ? "suiveur" : best ? `${fmt(best.a.v, "Ω")} / ${fmt(best.b.v, "Ω")}` : "—",
      follower ? "sortie reliée à l'entrée −, pas de résistance" : best ? `E24 · gain ${dec(best.out, 4)}` : (m === "noninv" && g < 1 ? "un non-inverseur ne descend pas sous 1" : "renseigne le gain"),
      best || follower ? "" : "err");
    const noise = m === "inv" ? 1 + g : g;         // gain de bruit
    out(root, "bw", okG ? fmt(gbw / noise, "Hz") : "—", okG ? `${fmt(gbw, "Hz")} ÷ ${dec(noise)} (gain de bruit)` : "");
    const fsr = v.vp > 0 ? (sr * 1e6) / (2 * Math.PI * v.vp) : NaN;
    out(root, "sr", v.vp > 0 ? fmt(fsr, "Hz") : "—", v.vp > 0 ? `sinus de ${dec(v.vp)} V crête sans déformation` : "renseigne l'amplitude",
      v.vp > 0 && okG && fsr < gbw / noise ? "warn" : "");
    if (!rs) return;
    pairsEl.innerHTML = follower ? `<p class="tl-empty">Gain de 1 : monte l'ampli en suiveur.</p>`
      : okG ? pairsTable(gainPairs(rs, m, g, 5), "×", ["Rf", "Rg"]) : `<p class="tl-empty">Renseigne un gain valable.</p>`;
  };
  const mode = modes(root, calc);
  stock(root, "ohm").then((r) => {
    rs = r;
    root.querySelector("[data-stock-note]").textContent = `les 5 couples les plus proches parmi tes ${r.length} résistances`;
    calc();
  });
  live(root, calc);
}
