/* Régulateur ajustable : R2 pour une tension voulue, d'après Vref et R1, et les
   couples R1 / R2 du stock. Valeurs typiques des fiches techniques, à vérifier. */
import { inputs, out, fmt, dec, series, stock, live, pairsTable, esc } from "./common.js";

// nom, Vref, Iadj (µA), R1 conseillée, plage de R1, chute mini (V, linéaires), broche, note
const REGS = [
  ["LM317", 1.25, 50, 240, [100, 300], 2, "ADJ", "R1 entre 120 et 240 Ω pour assurer le courant de charge minimal (≈ 5 à 10 mA)."],
  ["AMS1117-ADJ", 1.25, 55, 120, [100, 250], 1.3, "ADJ", "Charge minimale de quelques mA : R1 autour de 120 Ω."],
  ["LM2596-ADJ", 1.23, 0, 1000, [1000, 5000], 0, "FB", "La fiche technique conseille R1 entre 1 et 5 kΩ."],
  ["XL4015", 1.25, 0, 1000, [1000, 10000], 0, "FB", ""],
  ["MP1584", 0.8, 0, 10000, [4700, 47000], 0, "FB", ""],
  ["MT3608", 0.6, 0, 2200, [1000, 22000], 0, "FB", "Convertisseur élévateur : Vout doit rester au-dessus de Vin."],
  ["Autre", 1.25, 0, 1000, [100, 1e6], 0, "FB", "Reprends Vref et la plage de R1 dans la fiche technique de ton composant."],
];
const E24 = series("E24", 10, 1e6);

export const vout = (vref, iadj, r1, r2) => vref * (1 + r2 / r1) + iadj * r2;

export function init(root) {
  const chips = root.querySelector("[data-regs]");
  const field = (k) => root.querySelector(`[data-in="${k}"]`);
  const pairsEl = root.querySelector("[data-pairs]");
  let reg = REGS[0], resistors = null;

  chips.innerHTML = REGS.map((r, i) => `<button type="button" class="tl-chip ${i === 0 ? "is-on" : ""}" data-reg="${i}">${esc(r[0])} <span class="mono">${dec(r[1])} V</span></button>`).join("");
  const pick = (i) => {
    reg = REGS[i];
    chips.querySelectorAll("[data-reg]").forEach((b) => b.classList.toggle("is-on", +b.dataset.reg === i));
    field("vref").value = dec(reg[1]);
    field("iadj").value = dec(reg[2]);
    field("r1").value = fmt(reg[3], "").replace(/\s/g, "");
    const lin = reg[6] === "ADJ";
    root.querySelector("[data-reg-chip]").textContent = reg[0].replace("-ADJ", "");
    root.querySelector("[data-reg-pin]").textContent = reg[6];
    root.querySelector("[data-reg-top]").textContent = lin ? "R1" : "R2";
    root.querySelector("[data-reg-bot]").textContent = lin ? "R2" : "R1";
    root.querySelector("[data-reg-formula]").textContent = lin ? "Vout = Vref × (1 + R2/R1) + Iadj × R2" : "Vout = Vref × (1 + R2 / R1)";
    root.querySelector("[data-reg-wiring]").textContent = lin
      ? "R1 entre OUT et ADJ, R2 entre ADJ et la masse. Un condensateur de 10 µF sur ADJ réduit le bruit."
      : "R1 entre FB et la masse, R2 entre la sortie et FB (les fiches techniques les nomment parfois à l'envers).";
    calc();
  };
  chips.addEventListener("click", (e) => { const b = e.target.closest("[data-reg]"); if (b) pick(+b.dataset.reg); });

  const calc = () => {
    const v = inputs(root);
    const iadj = (v.iadj || 0) * 1e-6;
    const ok = v.vout > v.vref && v.vref > 0 && v.r1 > 0;
    const r2 = ok ? (v.vout - v.vref) / (v.vref / v.r1 + iadj) : NaN;
    out(root, "r2", ok ? fmt(r2, "Ω") : "—", ok ? `courant dans R1 : ${fmt(v.vref / v.r1, "A", 2)}` : "Vout doit dépasser Vref", ok ? "" : "err");
    const e24 = ok ? E24.reduce((a, b) => (Math.abs(b - r2) < Math.abs(a - r2) ? b : a)) : NaN;
    out(root, "e24", ok ? fmt(e24, "Ω") : "—", ok ? `→ Vout = ${dec(vout(v.vref, iadj, v.r1, e24), 4)} V` : "");
    out(root, "vin", ok && reg[5] ? `${dec(v.vout + reg[5])} V` : "—", ok && reg[5] ? `Vout + ${dec(reg[5])} V de chute` : (ok ? "voir la fiche technique" : ""));
    root.querySelector("[data-reg-note]").textContent = `${reg[7]} Valeurs typiques : vérifie Vref et la plage de R1 dans la fiche technique.`.trim();

    if (!resistors) return;
    if (!ok) { pairsEl.innerHTML = `<p class="tl-empty">Vout doit dépasser Vref.</p>`; return; }
    const [lo, hi] = reg[4];
    const r1s = resistors.filter((r) => r.v >= lo && r.v <= hi);
    const pairs = [];
    for (const a of r1s) {
      const ideal = (v.vout - v.vref) / (v.vref / a.v + iadj);
      for (const b of resistors) {
        if (b.v < ideal / 1.3 || b.v > ideal * 1.3) continue;
        const o = vout(v.vref, iadj, a.v, b.v);
        pairs.push({ a, b, out: o, err: (o - v.vout) / v.vout });
      }
    }
    pairs.sort((x, y) => Math.abs(x.err) - Math.abs(y.err));
    const seen = new Set();
    const uniq = pairs.filter((p) => !seen.has(`${p.a.v}|${p.b.v}`) && seen.add(`${p.a.v}|${p.b.v}`));
    pairsEl.innerHTML = r1s.length ? pairsTable(uniq.slice(0, 4), "V")
      : `<p class="tl-empty">Aucune résistance entre ${fmt(lo, "Ω")} et ${fmt(hi, "Ω")} en stock pour R1.</p>`;
  };

  stock(root, "ohm").then((list) => {
    resistors = list;
    root.querySelector("[data-stock-note]").textContent = `R1 dans la plage conseillée, parmi tes ${list.length} résistances`;
    calc();
  });
  live(root, calc);
  pick(0);
}
