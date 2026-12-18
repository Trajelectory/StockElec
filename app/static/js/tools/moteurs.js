/* Fiche moteurs : Vref d'un driver pas à pas (Pololu) et courant d'une bobine de relais. */
import { inputs, out, fmt, dec, series, live, modes } from "./common.js";

const vrefA4988 = (i, rcs) => 8 * i * rcs;
const vrefDrv8825 = (i) => i / 2;

export function init(root) {
  const E24 = series("E24", 10, 1e6);
  const label = (k, t) => { root.querySelector(`[data-res="${k}"] .tl-res__lbl`).textContent = t; };

  const stepper = (vref, i, coolLimit, maxLimit) => {
    out(root, "main", isFinite(vref) ? `${dec(vref * 1000, 3)} mV` : "—", isFinite(vref) ? "mesuré entre le point ref et la masse" : "renseigne le courant", isFinite(vref) ? "" : "err");
    out(root, "second", isFinite(vref) ? `${fmt(i, "A")} par phase` : "—", "");
    const tone = i > maxLimit ? "err" : i > coolLimit ? "warn" : "";
    out(root, "third", isFinite(vref) ? (i > maxLimit ? "hors limite" : i > coolLimit ? "radiateur + ventilation" : "sans radiateur") : "—",
      `≈ ${dec(coolLimit)} A sans refroidissement, ${dec(maxLimit)} A au maximum`, isFinite(vref) ? tone : "");
  };

  const calc = () => {
    const v = inputs(root);
    const m = mode();
    if (m === "a4988") {
      label("main", "Vref à régler"); label("second", "Courant limité à"); label("third", "Refroidissement");
      const ok = v.ia > 0 && v.rcs > 0;
      stepper(ok ? vrefA4988(v.ia, v.rcs) : NaN, v.ia, 1, 2);
      return;
    }
    if (m === "drv8825") {
      label("main", "Vref à régler"); label("second", "Courant limité à"); label("third", "Refroidissement");
      stepper(v.id > 0 ? vrefDrv8825(v.id) : NaN, v.id, 1.5, 2.2);
      return;
    }
    label("main", "Courant de la bobine"); label("second", "Puissance"); label("third", "Résistance de base");
    const ok = v.vc > 0 && v.rc > 0;
    const i = ok ? v.vc / v.rc : NaN;
    out(root, "main", ok ? fmt(i, "A") : "—", ok ? (i > 0.02 ? "trop pour un GPIO : passe par un transistor" : "") : "renseigne la tension et la résistance", ok ? "" : "err");
    out(root, "second", ok ? fmt(v.vc * i, "W") : "—", ok ? "dissipés en chaleur dans la bobine tant qu'elle est collée" : "");
    const okb = ok && v.vg > 0.7;
    const rb = okb ? (v.vg - 0.7) / (i / 10) : NaN;
    const e = okb ? E24.filter((x) => x <= rb * 1.0001).pop() : null;
    out(root, "third", e ? fmt(e, "Ω") : "—", e ? `NPN, β forcé de 10 : calcul ${fmt(rb, "Ω")} → E24 juste en dessous` : "");
  };
  const mode = modes(root, calc);
  live(root, calc);
}
