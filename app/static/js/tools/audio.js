/* Fiche audio : condensateur de liaison (passe-haut RC avec l'impédance d'entrée de l'étage suivant). */
import { inputs, out, fmt, series, stock, live, modes, loc } from "./common.js";

const capFor = (r, fc) => 1 / (2 * Math.PI * r * fc);
const cutoff = (r, c) => 1 / (2 * Math.PI * r * c);

export function init(root) {
  const E6 = series("E6", 1e-12, 1e-1);
  let cs = null;
  const label = (k, t) => { root.querySelector(`[data-res="${k}"] .tl-res__lbl`).textContent = t; };

  const calc = () => {
    const v = inputs(root);
    if (mode() === "fc") {
      label("main", "Fréquence de coupure"); label("second", "Atténuation à 20 Hz"); label("third", "À 10 Hz");
      const ok = v.r > 0 && v.c > 0;
      const f = ok ? cutoff(v.r, v.c) : NaN;
      const att = (fx) => 10 * Math.log10(1 + (f / fx) ** 2);
      out(root, "main", ok ? fmt(f, "Hz") : "—", ok ? "−3 dB à cette fréquence" : "renseigne R et C", ok ? "" : "err");
      out(root, "second", ok ? `−${att(20).toFixed(2).replace(".", ",")} dB` : "—", ok && f > 20 ? "les graves sont entamés" : "", ok && f > 20 ? "warn" : "");
      out(root, "third", ok ? `−${att(10).toFixed(2).replace(".", ",")} dB` : "—", "");
      return;
    }
    label("main", "Condensateur minimal"); label("second", "Valeur E6 au-dessus"); label("third", "Dans ton stock");
    const ok = v.r > 0 && v.fc > 0;
    const c = ok ? capFor(v.r, v.fc) : NaN;
    out(root, "main", ok ? fmt(c, "F") : "—", ok ? `pour fc = ${fmt(v.fc, "Hz")}` : "renseigne R et la fréquence", ok ? "" : "err");
    const e = ok ? E6.find((x) => x >= c * 0.9999) : null;
    out(root, "second", e ? fmt(e, "F") : "—", e ? `fc réelle ${fmt(cutoff(v.r, e), "Hz")}` : "");
    if (!cs) { out(root, "third", "…", ""); return; }
    const s = ok ? cs.find((x) => x.v >= c * 0.9999 && x.v <= c * 10) : null;
    out(root, "third", s ? `${fmt(s.v, "F")} ${loc(s)}` : "—", s ? `fc ${fmt(cutoff(v.r, s.v), "Hz")}` : ok ? "rien entre C et 10 × C dans ton stock" : "");
  };
  const mode = modes(root, calc);
  stock(root, "farad").then((c) => { cs = c; calc(); });
  live(root, calc);
}
