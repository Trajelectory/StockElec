/* Loi d'Ohm : les deux derniers champs saisis donnent les deux autres. */
import { num, dec } from "./common.js";

const UNITS = { u: "V", i: "A", r: "Ω", p: "W" };

/** Deux grandeurs connues → les quatre. null si incohérent. */
function solve(known) {
  const k = Object.keys(known).sort().join("");
  const { u, i, r, p } = known;
  const all = {
    iu: () => ({ r: u / i, p: u * i }),
    ru: () => ({ i: u / r, p: (u * u) / r }),
    pu: () => ({ i: p / u, r: (u * u) / p }),
    ir: () => ({ u: i * r, p: i * i * r }),
    ip: () => ({ u: p / i, r: p / (i * i) }),
    pr: () => (r > 0 && p >= 0 ? { u: Math.sqrt(p * r), i: Math.sqrt(p / r) } : null),
  }[k]?.();
  if (!all || Object.values(all).some((v) => !isFinite(v) || v < 0)) return null;
  return { ...known, ...all };
}

/** 0,02 → « 20 m » pour un champ déjà muni de son unité. */
const short = (v) => {
  if (v === 0) return "0";
  const steps = [["M", 1e6], ["k", 1e3], ["", 1], ["m", 1e-3], ["µ", 1e-6], ["n", 1e-9]];
  const [pre, m] = steps.find(([, s]) => Math.abs(v) >= s * 0.9995) || steps[steps.length - 1];
  return `${dec(v / m, 4)}${pre ? ` ${pre}` : ""}`;
};

export function init(root) {
  const el = Object.fromEntries(Object.keys(UNITS).map((k) => [k, root.querySelector(`[data-in="${k}"]`)]));
  const msg = root.querySelector("[data-ohm-msg]");
  let order = Object.keys(UNITS).filter((k) => el[k].value.trim());   // saisis par l'utilisateur, du plus ancien au plus récent

  const calc = () => {
    const calcKeys = Object.keys(UNITS).filter((k) => !order.includes(k));
    calcKeys.forEach((k) => el[k].closest(".tl-in").classList.add("is-calc"));
    order.forEach((k) => el[k].closest(".tl-in").classList.remove("is-calc"));
    if (order.length < 2) {
      calcKeys.forEach((k) => { el[k].value = ""; });
      msg.textContent = "Il manque une valeur.";
      return;
    }
    const known = Object.fromEntries(order.map((k) => [k, num(el[k].value)]));
    const res = Object.values(known).every((v) => isFinite(v)) ? solve(known) : null;
    if (!res) {
      calcKeys.forEach((k) => { el[k].value = ""; });
      msg.textContent = "Valeurs incohérentes (zéro, négatif ou nombre illisible).";
      return;
    }
    calcKeys.forEach((k) => { el[k].value = short(res[k]); });
    msg.textContent = `Calculé à partir de ${order.map((k) => k.toUpperCase()).join(" et ")}.`;
  };

  root.addEventListener("input", (e) => {
    const k = e.target.dataset.in;
    if (!k) return;
    order = order.filter((x) => x !== k);
    if (e.target.value.trim()) order.push(k);
    if (order.length > 2) order = order.slice(-2);
    calc();
  });
  root.addEventListener("focusin", (e) => { if (e.target.closest(".is-calc")) e.target.select(); });
  root.querySelector("[data-ohm-reset]").addEventListener("click", () => {
    Object.values(el).forEach((x) => { x.value = ""; });
    order = [];
    calc();
    el.u.focus();
  });
  calc();
}
