/* Résistance série pour LED : valeur calculée, E12 au-dessus, et la plus proche
   au-dessus dans le stock. */
import { inputs, out, fmt, dec, seriesAbove, stock, live, loc, esc } from "./common.js";

const LEDS = [
  ["Rouge", 2.0, "#e05a4e"], ["Orange", 2.0, "#d9772e"], ["Jaune", 2.1, "#d9c22e"], ["Vert", 2.5, "#3a9e5f"],
  ["Bleu", 3.3, "#3a6fd9"], ["Blanc", 3.2, "#e8eaef"], ["UV", 3.4, "#7a3ad9"], ["IR", 1.3, "#7a2e2e"],
];

export function init(root) {
  const chips = root.querySelector("[data-leds]");
  const vfIn = root.querySelector('[data-in="vf"]');
  const warn = root.querySelector("[data-warn]");
  let resistors = [];
  chips.innerHTML = LEDS.map(([name, vf, c], i) =>
    `<button type="button" class="tl-chip" data-led="${i}" style="--c:${c}"><i></i>${esc(name)} <span class="mono">${dec(vf)} V</span></button>`).join("");
  chips.addEventListener("click", (e) => {
    const b = e.target.closest("[data-led]");
    if (!b) return;
    chips.querySelectorAll("[data-led]").forEach((x) => x.classList.toggle("is-on", x === b));
    vfIn.value = dec(LEDS[b.dataset.led][1]);
    calc();
  });
  vfIn.addEventListener("input", () => chips.querySelectorAll("[data-led]").forEach((x) => x.classList.remove("is-on")));
  chips.querySelector('[data-led="3"]').classList.add("is-on");

  const calc = () => {
    const v = inputs(root);
    const { vs, vf } = v;
    const i = v.if / 1000;
    const ok = vs > 0 && vf > 0 && i > 0 && vs > vf;
    const r = ok ? (vs - vf) / i : NaN;
    out(root, "r", ok ? fmt(r, "Ω") : "—", ok ? `${fmt((vs - vf) * i, "W", 2)} dissipés` : (vs <= vf ? "l'alimentation doit dépasser Vf" : ""), ok ? "" : "err");
    const e12 = ok ? seriesAbove("E12", r) : NaN;
    out(root, "e12", ok ? fmt(e12, "Ω") : "—", ok ? `→ ${dec((vs - vf) / e12 * 1000)} mA réels` : "");
    const st = ok ? resistors.find((x) => x.v >= r * 0.999) : null;
    out(root, "stock", st ? `${fmt(st.v, "Ω")} ${loc(st)}` : "—",
      st ? `→ ${dec((vs - vf) / st.v * 1000)} mA · ${st.pkg || "boîtier ?"} · ${st.qty} en stock`
        : (ok ? (resistors.length ? "aucune valeur assez grande en stock" : "aucune résistance en stock") : ""), st ? "ok" : "");
    const p = ok ? (vs - vf) * (vs - vf) / e12 : 0;
    warn.hidden = !(p > 0.1);
    warn.textContent = p > 0.25 ? `La résistance dissipe ${fmt(p, "W", 2)} : il faut une 1206 (¼ W) au minimum, ou mieux une traversante ½ W.`
      : `La résistance dissipe ${fmt(p, "W", 2)} : c'est trop pour une 0603 (0,1 W), prends une 0805 ou une 1206.`;
  };
  stock(root, "ohm").then((list) => { resistors = list; calc(); });
  live(root, calc);
}
