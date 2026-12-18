/* Fiche composants passifs : code couleur des résistances (IEC 60062), dans les deux sens. */
import { num, fmt, dec, stock, out, modes, live, loc, same } from "./common.js";

const COLORS = [
  ["noir", "#1b1b1b"], ["marron", "#7a4a26"], ["rouge", "#d23c32"], ["orange", "#ee8a2b"], ["jaune", "#f2d43a"],
  ["vert", "#3c9a4f"], ["bleu", "#3769c9"], ["violet", "#8a52c4"], ["gris", "#8e939b"], ["blanc", "#f2f2f2"],
];
const MULT_EXTRA = { or: ["#c9a43b", 0.1], argent: ["#c0c4ca", 0.01] };
export const TOL = { marron: 1, rouge: 2, vert: 0.5, bleu: 0.25, violet: 0.1, gris: 0.05, or: 5, argent: 10 };
const HEX = Object.fromEntries([...COLORS, ...Object.entries(MULT_EXTRA).map(([k, [h]]) => [k, h])]);

/** Valeur → [noms des anneaux] ; null si la valeur ne s'écrit pas avec ce nombre de chiffres. */
function toBands(r, n, tol) {
  const digits = n === 5 ? 3 : 2;
  if (!(r > 0)) return null;
  for (let exp = -2; exp <= 9; exp++) {
    const sig = r / 10 ** exp;
    if (Math.abs(sig - Math.round(sig)) > 1e-6 * sig) continue;
    const s = Math.round(sig);
    if (s >= 10 ** digits) continue;
    const ds = String(s).padStart(digits, "0").split("").map(Number);
    if (ds[0] === 0 && digits > 1 && s !== 0) continue;
    const mult = exp >= 0 ? COLORS[exp]?.[0] : exp === -1 ? "or" : "argent";
    if (!mult) return null;
    return [...ds.map((d) => COLORS[d][0]), mult, tol];
  }
  return null;
}

/** [noms] → { r, tol } */
function fromBands(bands) {
  const digits = bands.slice(0, -2).map((c) => COLORS.findIndex(([n]) => n === c));
  const m = bands[bands.length - 2];
  const mult = MULT_EXTRA[m] ? MULT_EXTRA[m][1] : 10 ** COLORS.findIndex(([n]) => n === m);
  const sig = Number(digits.join(""));
  return { r: sig * mult, tol: TOL[bands[bands.length - 1]] };
}

function resistorSvg(bands) {
  const xs = bands.length === 5 ? [62, 82, 102, 122, 162] : [66, 90, 114, 162];
  return `<svg viewBox="0 0 240 70" class="fc-resistor__svg" role="img" aria-label="${bands.join(", ")}">
    <path d="M0 35h40M200 35h40" class="fc-resistor__lead"/>
    <rect x="40" y="14" width="160" height="42" rx="18" class="fc-resistor__body"/>
    ${bands.map((b, i) => `<rect x="${xs[i]}" y="14" width="12" height="42" fill="${HEX[b]}" class="fc-resistor__band"/>`).join("")}
  </svg><div class="fc-resistor__names">${bands.map((b) => `<span><i style="background:${HEX[b]}"></i>${b}</span>`).join("")}</div>`;
}

export function init(root) {
  const resEl = root.querySelector("[data-resistor]");
  const pickEl = root.querySelector("[data-pick]");
  let rs = null;
  let picked = ["jaune", "violet", "rouge", "or"];

  root.querySelector("[data-colors]").innerHTML = COLORS.map(([n, h], i) =>
    `<span class="fc-color"><i style="background:${h}"></i><b class="mono">${i}</b>${n}</span>`).join("")
    + `<span class="fc-color"><i style="background:${HEX.or}"></i><b class="mono">×0,1</b>or (±5 %)</span>`
    + `<span class="fc-color"><i style="background:${HEX.argent}"></i><b class="mono">×0,01</b>argent (±10 %)</span>`;

  const selects = () => {
    const n = picked.length;
    const opts = (i) => {
      const isMult = i === n - 2, isTol = i === n - 1;
      const names = isTol ? Object.keys(TOL) : isMult ? [...COLORS.map(([c]) => c), "or", "argent"] : COLORS.map(([c]) => c);
      return names.map((c) => `<option ${c === picked[i] ? "selected" : ""}>${c}</option>`).join("");
    };
    pickEl.innerHTML = `<label class="tl-f">Anneaux<span class="tl-in"><select class="fc-select" data-nb>
        <option value="4" ${n === 4 ? "selected" : ""}>4</option><option value="5" ${n === 5 ? "selected" : ""}>5</option></select></span></label>`
      + picked.map((_, i) => `<label class="tl-f">${i === n - 1 ? "Tolérance" : i === n - 2 ? "Multiplicateur" : `Chiffre ${i + 1}`}
        <span class="tl-in"><select class="fc-select" data-band="${i}">${opts(i)}</select></span></label>`).join("");
  };

  const calc = () => {
    let bands, r, tol;
    if (mode() === "to") {
      r = num(root.querySelector('[data-in="r"]').value);
      tol = root.querySelector("[data-tol]").value;
      bands = toBands(r, Number(root.querySelector("[data-bands]").value), tol);
      tol = TOL[tol];
    } else {
      bands = picked;
      ({ r, tol } = fromBands(picked));
    }
    resEl.innerHTML = bands ? resistorSvg(bands) : `<p class="tl-muted">Cette valeur ne s'écrit pas avec ce nombre d'anneaux (essaie 5 anneaux).</p>`;
    out(root, "main", r > 0 ? fmt(r, "Ω") : "—", bands ? `±${dec(tol)} %` : "", r > 0 && bands ? "" : "err");
    out(root, "second", r > 0 ? `${fmt(r * (1 - tol / 100), "Ω")} à ${fmt(r * (1 + tol / 100), "Ω")}` : "—", "");
    if (!rs) { out(root, "third", "…", ""); return; }
    const hit = r > 0 ? rs.find((x) => same(x.v, r)) : null;
    out(root, "third", hit ? `${hit.qty} pcs ${loc(hit)}` : "—", hit ? "" : r > 0 ? "pas dans ton stock" : "");
  };

  const mode = modes(root, () => { if (mode() === "from") selects(); calc(); });
  root.addEventListener("change", (e) => {
    if (e.target.matches("[data-nb]")) {
      const n = Number(e.target.value);
      picked = n === 5 ? [picked[0], picked[1], "noir", ...picked.slice(-2)] : [picked[0], picked[1], ...picked.slice(-2)];
      selects(); calc();
    } else if (e.target.matches("[data-band]")) {
      picked[Number(e.target.dataset.band)] = e.target.value; calc();
    }
  });
  stock(root, "ohm").then((r) => { rs = r; calc(); });
  live(root, calc);
}
