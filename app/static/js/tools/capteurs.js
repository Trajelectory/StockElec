/* Fiche capteurs : NTC en bas d'un pont diviseur (équation B), tension et valeur lue par l'ADC. */
import { inputs, out, fmt, dec, live } from "./common.js";

const T25 = 298.15;

/** Résistance de la NTC à t (°C). */
const ntcR = (r25, b, t) => r25 * Math.exp(b * (1 / (t + 273.15) - 1 / T25));
/** Tension au point milieu, NTC en bas. */
const divider = (vcc, rntc, rf) => (vcc * rntc) / (rntc + rf);

export function init(root) {
  const calc = () => {
    const v = inputs(root);
    const ok = v.r25 > 0 && v.b > 0 && v.rf > 0 && v.vcc > 0 && v.t > -273;
    const bits = v.bits >= 6 && v.bits <= 24 ? Math.round(v.bits) : NaN;
    const full = 2 ** bits - 1;
    const r = ok ? ntcR(v.r25, v.b, v.t) : NaN;
    const u = ok ? divider(v.vcc, r, v.rf) : NaN;
    out(root, "r", ok ? fmt(r, "Ω") : "—", ok ? `à ${dec(v.t)} °C` : "renseigne la NTC, la résistance fixe et Vcc", ok ? "" : "err");
    out(root, "v", ok ? fmt(u, "V") : "—", ok ? `${dec((u / v.vcc) * 100)} % de Vcc` : "");
    out(root, "code", ok && isFinite(full) ? `${Math.round((u / v.vcc) * full)}` : "—", isFinite(full) ? `sur ${full} (${bits} bits)` : "résolution entre 6 et 24 bits");

    const tbody = root.querySelector("[data-ntc-table]");
    if (!ok) { tbody.innerHTML = ""; return; }
    tbody.innerHTML = [-20, 0, 10, 20, 25, 30, 40, 50, 60, 80, 100].map((t) => {
      const rt = ntcR(v.r25, v.b, t), ut = divider(v.vcc, rt, v.rf);
      return `<div class="tl-row tl-row--trace"><b class="mono">${dec(t)} °C</b><span class="mono">${fmt(rt, "Ω")}</span>
        <span class="mono">${fmt(ut, "V")}</span><span class="mono">${isFinite(full) ? Math.round((ut / v.vcc) * full) : "—"}</span></div>`;
    }).join("");
  };
  live(root, calc);
}
