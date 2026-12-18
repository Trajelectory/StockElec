/* Diviseur de tension : couple E24 et couples du stock pour une tension voulue,
   ou Vout à partir de R1 / R2. */
import { inputs, out, fmt, dec, series, stock, live, modes, pairsTable } from "./common.js";

const E24 = series("E24", 100, 1e6);

/** Meilleur couple d'une liste (objets {v}) : écart minimal, puis courant raisonnable. */
function bestPairs(list, vin, vout, n, totalMin = 1e3, totalMax = 1e6) {
  const k = vout / vin;
  const pairs = [];
  for (const b of list) {
    const aIdeal = b.v * (1 - k) / k;
    for (const a of list) {
      if (a.v < aIdeal / 1.25 || a.v > aIdeal * 1.25) continue;
      const total = a.v + b.v;
      if (total < totalMin || total > totalMax) continue;
      const o = vin * b.v / total;
      pairs.push({ a, b, out: o, err: (o - vout) / vout, total });
    }
  }
  // À écart égal (0,05 %), on préfère un pont autour de 10–50 kΩ.
  const score = (p) => Math.abs(p.err) + 0.0005 * Math.abs(Math.log10(p.total / 2e4));
  pairs.sort((x, y) => score(x) - score(y));
  const seen = new Set();
  return pairs.filter((p) => { const key = `${p.a.v}|${p.b.v}`; if (seen.has(key)) return false; seen.add(key); return true; }).slice(0, n);
}

export function init(root) {
  const pkgSel = root.querySelector("[data-pkg]");
  const pairsEl = root.querySelector("[data-pairs]");
  let resistors = null;

  const showPairs = (vin, vout) => {
    if (!resistors) return;
    if (!(vin > 0 && vout > 0 && vout < vin)) { pairsEl.innerHTML = `<p class="tl-empty">Vout doit être entre 0 et Vin.</p>`; return; }
    const list = resistors.filter((r) => !pkgSel.value || r.pkg === pkgSel.value);
    pairsEl.innerHTML = pairsTable(bestPairs(list, vin, vout, 4), "V");
  };

  const calc = () => {
    const v = inputs(root);
    if (mode() === "find") {
      const { vin, vout } = v;
      const ok = vin > 0 && vout > 0 && vout < vin;
      const best = ok ? bestPairs(E24.map((x) => ({ v: x })), vin, vout, 1, 2e3, 2e5)[0] : null;
      out(root, "main", best ? `${fmt(best.a.v, "Ω")} / ${fmt(best.b.v, "Ω")}` : "—",
        best ? `Vout = ${dec(best.out, 4)} V` : "Vout doit être entre 0 et Vin", ok ? "" : "err");
      out(root, "current", best ? fmt(vin / best.total, "A", 2) : "—", "à vide");
      out(root, "ratio", ok ? dec(vout / vin, 4) : "—", ok ? "Vout / Vin" : "");
      showPairs(vin, vout);
    } else {
      const { cvin, r1, r2 } = v;
      const ok = cvin > 0 && r1 >= 0 && r2 > 0;
      const vo = ok ? cvin * r2 / (r1 + r2) : NaN;
      out(root, "main", ok ? fmt(vo, "V", 4) : "—", ok ? "tension de sortie à vide" : "renseigne Vin, R1 et R2", ok ? "" : "err");
      out(root, "current", ok ? fmt(cvin / (r1 + r2), "A", 3) : "—", ok ? `${fmt(cvin * cvin / (r1 + r2), "W", 2)} dissipés` : "");
      out(root, "ratio", ok ? dec(r2 / (r1 + r2), 4) : "—", "");
    }
  };
  const mode = modes(root, (m) => {
    root.querySelector('[data-res="main"] .tl-res__lbl').textContent = m === "find" ? "Meilleur couple E24" : "Tension de sortie";
    calc();
  });

  stock(root, "ohm").then((list) => {
    resistors = list;
    const pkgs = [...new Set(list.map((r) => r.pkg).filter(Boolean))].sort();
    pkgSel.insertAdjacentHTML("beforeend", pkgs.map((p) => `<option>${p}</option>`).join(""));
    const counts = pkgs.map((p) => [p, list.filter((r) => r.pkg === p).length]).sort((a, b) => b[1] - a[1]);
    if (counts.length > 1 && counts[0][1] >= 8) pkgSel.value = counts[0][0];   // le boîtier le plus courant
    root.querySelector("[data-stock-note]").textContent = list.length
      ? `les 4 couples les plus proches parmi tes ${list.length} résistances en stock` : "aucune résistance en stock avec une valeur reconnue";
    calc();
  });
  live(root, calc);
}
