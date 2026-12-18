/* Fiche transistors : résistance de base d'un NPN en commutation, dissipation d'un MOSFET. */
import { inputs, out, fmt, dec, series, stock, live, modes, loc } from "./common.js";

const baseResistor = (vin, vbe, ic, beta) => (vin - vbe) / (ic / beta);

/** Plus grande valeur de la liste qui ne dépasse pas v (plus de courant de base = saturé plus franchement). */
export const below = (list, v) => list.filter((x) => x.v <= v * 1.0001).pop() || null;

export function init(root) {
  const E24 = series("E24", 10, 1e6).map((v) => ({ v }));
  let rs = null;
  const label = (k, t) => { root.querySelector(`[data-res="${k}"] .tl-res__lbl`).textContent = t; };

  const calc = () => {
    const v = inputs(root);
    if (mode() === "bjt") {
      label("main", "Résistance de base"); label("second", "Courant de base"); label("third", "Dans ton stock");
      const ok = v.vin > v.vbe && v.ic > 0 && v.beta > 0;
      const rb = ok ? baseResistor(v.vin, v.vbe, v.ic, v.beta) : NaN;
      const e24 = ok ? below(E24, rb) : null;
      out(root, "main", e24 ? fmt(e24.v, "Ω") : "—", ok ? `calcul : ${fmt(rb, "Ω")} → valeur E24 juste en dessous` : "Vcommande doit dépasser Vbe", ok ? "" : "err");
      out(root, "second", ok ? fmt(v.ic / v.beta, "A") : "—",
        ok && v.ic / v.beta > 0.01 ? "plus de 10 mA : vérifie le courant max de ta sortie, ou passe à un MOSFET" : ok ? "fourni par la sortie du micro" : "",
        ok && v.ic / v.beta > 0.01 ? "warn" : "");
      if (!rs) { out(root, "third", "…", ""); return; }
      const s = ok ? below(rs.filter((x) => x.v >= rb / 2), rb) : null;
      out(root, "third", s ? `${fmt(s.v, "Ω")} ${loc(s)}` : "—", s ? "entre Rb/2 et Rb" : ok ? "rien entre Rb/2 et Rb dans ton stock" : "");
      return;
    }
    label("main", "Puissance dissipée"); label("second", "Chute de tension"); label("third", "Part perdue");
    const ok = v.id > 0 && v.rds > 0;
    const p = ok ? v.id * v.id * v.rds : NaN, dv = ok ? v.id * v.rds : NaN;
    out(root, "main", ok ? fmt(p, "W") : "—", ok ? "I² × RDS(on)" : "renseigne le courant et la RDS(on)", ok ? (p > 0.4 ? "warn" : "") : "err");
    out(root, "second", ok ? fmt(dv, "V") : "—", "");
    out(root, "third", ok && v.vload > 0 ? `${dec((dv / v.vload) * 100)} %` : "—", ok && p > 0.4 ? "un SOT-23 chauffe nettement au-delà de quelques centaines de mW" : "");
  };
  const mode = modes(root, calc);
  stock(root, "ohm").then((r) => { rs = r; calc(); });
  live(root, calc);
}
