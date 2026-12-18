/* Largeur de piste (IPC-2221) : I = k·ΔT^0,44·A^0,725, A en mil². */
import { inputs, out, fmt, dec, live } from "./common.js";

const MIL_PER_OZ = 1.378;        // épaisseur de 1 oz de cuivre en mil (35 µm)
const MM_PER_MIL = 0.0254;
const RHO = 1.72e-8;             // cuivre à 20 °C, Ω·m

/** Largeur minimale en mm. */
export function width(i, dt, oz, internal) {
  const k = internal ? 0.024 : 0.048;
  const area = (i / (k * dt ** 0.44)) ** (1 / 0.725);          // mil²
  return (area / (oz * MIL_PER_OZ)) * MM_PER_MIL;
}

/** Résistance d'une piste (Ω) : largeur et longueur en mm. */
export const resistance = (wMm, lenMm, oz) => (RHO * lenMm * 1e-3) / (wMm * 1e-3 * oz * MIL_PER_OZ * MM_PER_MIL * 1e-3);

export function init(root) {
  let oz = 1, internal = false;
  const pick = (attr, el) => root.querySelectorAll(`[${attr}]`).forEach((b) => b.classList.toggle("is-on", b === el));
  root.addEventListener("click", (e) => {
    const o = e.target.closest("[data-oz-v]");
    const l = e.target.closest("[data-layer-v]");
    if (o) { oz = +o.dataset.ozV; pick("data-oz-v", o); calc(); }
    if (l) { internal = l.dataset.layerV === "int"; pick("data-layer-v", l); calc(); }
  });

  const calc = () => {
    const v = inputs(root);
    const ok = v.i > 0 && v.dt > 0;
    const w = ok ? width(v.i, v.dt, oz, internal) : NaN;
    out(root, "w", ok ? `${dec(w, 3)} mm` : "—", ok ? `${dec(w / MM_PER_MIL, 3)} mil · arrondis au-dessus` : "renseigne le courant et l'échauffement", ok ? "" : "err");
    const len = v.len > 0 ? v.len : NaN;
    const r = ok && len ? resistance(w, len, oz) : NaN;
    out(root, "r", isFinite(r) ? fmt(r, "Ω") : "—", isFinite(r) ? `sur ${dec(len)} mm, à 20 °C` : (ok ? "donne la longueur" : ""));
    out(root, "drop", isFinite(r) ? fmt(r * v.i, "V") : "—", isFinite(r) ? `${fmt(r * v.i * v.i, "W", 2)} perdus en chaleur` : "");
    const dt = v.dt > 0 ? v.dt : 10;
    root.querySelector("[data-trace-table]").innerHTML = [0.5, 1, 2, 3, 5, 10].map((a) => {
      const wa = width(a, dt, oz, internal);
      return `<div class="tl-row tl-row--trace"><b class="mono">${dec(a)} A</b><span class="mono">${dec(wa, 3)} mm</span>
        <span class="mono">${dec(wa / MM_PER_MIL, 3)}</span><span class="mono">${fmt(resistance(wa, 10, oz), "Ω")}</span></div>`;
    }).join("");
  };
  live(root, calc);
}
