/* Fiche bus et niveaux logiques : plage des résistances de tirage I2C (méthode TI SLVA689). */
import { inputs, out, fmt, series, stock, live, modes, loc } from "./common.js";

// Temps de montée max et capacité max par mode (spécification I2C, tableau de SLVA689).
const MODES = { std: { tr: 1000e-9, cbMax: 400e-12 }, fast: { tr: 300e-9, cbMax: 400e-12 }, plus: { tr: 120e-9, cbMax: 550e-12 } };

/** { min, max } en ohms ; VOL / IOL : 0,4 V à 3 mA au-dessus de 2 V, sinon 0,2 × VCC à 2 mA. */
function pullupRange(vcc, cb, mode) {
  const [vol, iol] = vcc > 2 ? [0.4, 3e-3] : [0.2 * vcc, 2e-3];
  return { min: (vcc - vol) / iol, max: MODES[mode].tr / (0.8473 * cb) };
}

/** Valeur conseillée : la plus proche de la moyenne géométrique de la plage. */
export function pick(list, r) {
  const mid = Math.sqrt(r.min * r.max);
  return list.filter((x) => x.v >= r.min && x.v <= r.max)
    .sort((a, b) => Math.abs(Math.log(a.v / mid)) - Math.abs(Math.log(b.v / mid)))[0] || null;
}

export function init(root) {
  const E12 = series("E12", 100, 1e6).map((v) => ({ v }));
  let rs = null;
  const calc = () => {
    const v = inputs(root);
    const m = mode();
    const ok = v.vcc > 0 && v.cb > 0;
    const r = ok ? pullupRange(v.vcc, v.cb, m) : null;
    const possible = r && r.max >= r.min;
    out(root, "main", r ? `${fmt(r.min, "Ω")} à ${fmt(r.max, "Ω")}` : "—",
      !r ? "renseigne la tension et la capacité" : !possible ? "plage vide : réduis la capacité ou la vitesse" : v.cb > MODES[m].cbMax ? `au-delà de ${fmt(MODES[m].cbMax, "F")}, hors spécification` : "",
      !r || !possible ? "err" : v.cb > MODES[m].cbMax ? "warn" : "");
    const p = possible ? pick(E12, r) : null;
    out(root, "pick", p ? fmt(p.v, "Ω") : "—", p ? "série E12, au milieu de la plage" : "");
    if (!rs) { out(root, "stock", "…", ""); return; }
    const s = possible ? pick(rs, r) : null;
    out(root, "stock", s ? `${fmt(s.v, "Ω")} ${loc(s)}` : "—", s ? "dans la plage" : possible ? "aucune résistance de ton stock dans la plage" : "");
  };
  const mode = modes(root, calc);
  stock(root, "ohm").then((r) => { rs = r; calc(); });
  live(root, calc);
}
