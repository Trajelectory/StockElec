/* Fiche alimentation : dissipation d'un régulateur linéaire, rapport cyclique et courant d'entrée d'un buck / boost. */
import { inputs, out, fmt, dec, live, modes } from "./common.js";

const linear = (vin, vout, i, rth, ta) => {
  const p = (vin - vout) * i;
  return { p, tj: ta + p * rth, eff: vout / vin };
};
const switching = (kind, vin, vout, iout, eta) => ({
  duty: kind === "buck" ? vout / vin : 1 - vin / vout,
  iin: (vout * iout) / (vin * eta),
  loss: vout * iout * (1 / eta - 1),
});

export function init(root) {
  const label = (k, t) => { root.querySelector(`[data-res="${k}"] .tl-res__lbl`).textContent = t; };
  const calc = () => {
    const v = inputs(root);
    const m = mode();
    if (m === "lin") {
      label("main", "Puissance dissipée"); label("second", "Température de jonction"); label("third", "Rendement");
      const ok = v.vin > v.vout && v.vout > 0 && v.iout > 0;
      const r = ok ? linear(v.vin, v.vout, v.iout, v.rth, v.ta) : null;
      out(root, "main", r ? fmt(r.p, "W") : "—", r ? `${dec(v.vin - v.vout)} V × ${fmt(v.iout, "A")}` : "Vin doit dépasser Vout", r ? (r.p > 1 ? "warn" : "") : "err");
      const hot = r && v.rth > 0 && r.tj > 125;
      out(root, "second", r && v.rth > 0 ? `${dec(r.tj)} °C` : "—", hot ? "au-delà de 125 °C : dissipateur ou convertisseur" : r ? "à comparer au Tj max de la datasheet" : "", hot ? "warn" : "");
      out(root, "third", r ? `${dec(r.eff * 100)} %` : "—", r ? "Vout / Vin, au mieux" : "");
      return;
    }
    label("main", "Rapport cyclique"); label("second", "Courant d'entrée"); label("third", "Pertes");
    const okDir = m === "buck" ? v.vin > v.vout : v.vout > v.vin;
    const ok = okDir && v.vin > 0 && v.vout > 0 && v.iout > 0 && v.eta > 0 && v.eta <= 100;
    const r = ok ? switching(m, v.vin, v.vout, v.iout, v.eta / 100) : null;
    out(root, "main", r ? `${dec(r.duty * 100)} %` : "—", r ? "idéal, conduction continue" : (okDir ? "renseigne les valeurs" : m === "buck" ? "un buck abaisse : Vout < Vin" : "un boost élève : Vout > Vin"), r ? "" : "err");
    out(root, "second", r ? fmt(r.iin, "A") : "—", r ? `pour ${fmt(v.vout * v.iout, "W")} en sortie` : "");
    out(root, "third", r ? fmt(r.loss, "W") : "—", r ? "chaleur dans le convertisseur" : "");
  };
  const mode = modes(root, calc);
  live(root, calc);
}
