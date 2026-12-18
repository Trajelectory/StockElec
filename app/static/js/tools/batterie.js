/* Fiche batterie : RPROG du TP4056 (tableau de la datasheet : I ≈ 1200 / RPROG) et autonomie. */
import { inputs, out, fmt, dec, series, stock, live, modes, loc } from "./common.js";

/** RPROG (Ω) pour un courant de charge (A) : 1,2 kΩ → 1 A. */
const rprog = (i) => 1200 / i;
const chargeCurrent = (r) => 1200 / r;

export function init(root) {
  const E24 = series("E24", 1e3, 1e5);
  let rs = null;
  const label = (k, t) => { root.querySelector(`[data-res="${k}"] .tl-res__lbl`).textContent = t; };

  const calc = () => {
    const v = inputs(root);
    if (mode() === "auto") {
      label("main", "Autonomie"); label("second", "Soit"); label("third", "Énergie stockée");
      const ok = v.capa > 0 && v.cons > 0 && v.use > 0 && v.use <= 100;
      const h = ok ? (v.capa * v.use / 100) / v.cons : NaN;
      out(root, "main", ok ? `${dec(h, 3)} h` : "—", ok ? "" : "renseigne la capacité et la consommation", ok ? "" : "err");
      out(root, "second", ok ? `${dec(h / 24, 3)} jours` : "—", "");
      out(root, "third", ok ? `${dec(v.capa * 3.7, 3)} Wh` : "—", ok ? "à 3,7 V nominal" : "");
      return;
    }
    label("main", "RPROG"); label("second", "Courant obtenu"); label("third", "Dans ton stock");
    const ok = v.ich > 0 && v.ich <= 1.2;
    const exact = ok ? rprog(v.ich) : NaN;
    const r = ok ? E24.find((x) => x >= exact * 0.9999) : null;     // au-dessus : courant ≤ voulu
    out(root, "main", r ? fmt(r, "Ω") : "—", ok ? `calcul : ${fmt(exact, "Ω")} → E24 juste au-dessus` : "entre 0 et 1 A (le TP4056 est donné jusqu'à 1 A)", ok ? "" : "err");
    const i = r ? chargeCurrent(r) : NaN;
    const c = v.cap > 0 && r ? i / v.cap : NaN;
    out(root, "second", r ? fmt(i, "A") : "—", isFinite(c) ? `soit ${dec(c, 2)} C · jusqu'à ${fmt((5 - 3) * i, "W", 2)} dissipés dans le TP4056` : "",
      isFinite(c) && c > 1 ? "warn" : "");
    if (!rs) { out(root, "third", "…", ""); return; }
    const s = r ? rs.filter((x) => x.v >= exact * 0.9999 && x.v <= exact * 1.25)[0] : null;
    out(root, "third", s ? `${fmt(s.v, "Ω")} ${loc(s)}` : "—", s ? `→ ${fmt(chargeCurrent(s.v), "A")}` : r ? "rien entre RPROG et +25 % dans ton stock" : "");
  };
  const mode = modes(root, calc);
  stock(root, "ohm").then((r) => { rs = r; calc(); });
  live(root, calc);
}
