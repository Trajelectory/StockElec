/* Fiche NE555 : astable (f, rapport cyclique) et monostable (durée), dans les deux sens.
   Formules de la datasheet : haut = 0,693·(R1+R2)·C, bas = 0,693·R2·C, impulsion = 1,1·R·C. */
import { inputs, out, fmt, pct, errTone, series, stock, live, modes, loc, dec } from "./common.js";

const K = Math.LN2;          // 0,693
const R_MIN = 1e3;           // en dessous, la décharge (DIS) tire trop de courant
const R_MAX = 10e6;

export const astable = (ra, rb, c) => {
  const hi = K * (ra + rb) * c, lo = K * rb * c;
  return { hi, lo, f: 1 / (hi + lo), duty: hi / (hi + lo) };
};
export const mono = (r, c) => 1.1 * r * c;

/** Pénalité hors de 10 kΩ – 1 MΩ : trop bas, la décharge chauffe ; trop haut, fuites et bruit pèsent. */
const rPenalty = (r) => 0.05 * (Math.max(0, Math.log10(r / 1e6)) + Math.max(0, Math.log10(1e4 / r)));

/** Valeur la plus proche dans une liste triée d'objets {v}. */
function nearest(list, v) {
  let best = null;
  for (const x of list) if (!best || Math.abs(Math.log(x.v / v)) < Math.abs(Math.log(best.v / v))) best = x;
  return best;
}

/** Combinaisons (R1, R2, C) pour une fréquence et un rapport cyclique. */
function astableCombos(rs, cs, f, duty, n) {
  const out = [];
  for (const c of cs) {
    const rb = (1 - duty) / (f * K * c.v);
    const ra = (2 * duty - 1) / (f * K * c.v);
    if (ra < R_MIN || rb < R_MIN || ra > R_MAX || rb > R_MAX) continue;
    const a = nearest(rs, ra), b = nearest(rs, rb);
    if (!a || !b) continue;
    const got = astable(a.v, b.v, c.v);
    const err = (got.f - f) / f;
    out.push({ a, b, c, got, err, score: Math.abs(err) + Math.abs(got.duty - duty) + rPenalty(a.v) + rPenalty(b.v) });
  }
  return out.sort((x, y) => x.score - y.score).slice(0, n);
}

function monoCombos(rs, cs, t, n) {
  const out = [];
  for (const c of cs) {
    const r = t / (1.1 * c.v);
    if (r < R_MIN || r > R_MAX) continue;
    const a = nearest(rs, r);
    if (!a) continue;
    const got = mono(a.v, c.v);
    out.push({ a, c, got, err: (got - t) / t, score: Math.abs((got - t) / t) + rPenalty(a.v) });
  }
  return out.sort((x, y) => x.score - y.score).slice(0, n);
}

export function init(root) {
  const combosEl = root.querySelector("[data-combos]");
  const E24 = series("E24", R_MIN, R_MAX).map((v) => ({ v }));
  const E6 = series("E6", 100e-12, 1000e-6).map((v) => ({ v }));
  let rs = null, cs = null, dir = "calc";

  const show = () => {
    const m = mode();
    root.querySelectorAll("[data-when], [data-dir-when]").forEach((el) => {
      const w = el.dataset.when, d = el.dataset.dirWhen;
      el.toggleAttribute("hidden", Boolean((w && !w.split(" ").includes(m)) || (d && d !== dir)));
    });
    root.querySelectorAll("[data-dir]").forEach((b) => b.classList.toggle("is-on", b.dataset.dir === dir));
    const lbl = (k, t) => { root.querySelector(`[data-res="${k}"] .tl-res__lbl`).textContent = t; };
    if (m === "astable") { lbl("main", dir === "calc" ? "Fréquence" : "Meilleur trio R1 / R2 / C"); lbl("second", "Rapport cyclique"); lbl("third", "Haut / bas"); }
    else { lbl("main", dir === "calc" ? "Durée de l'impulsion" : "Meilleur couple R / C"); lbl("second", dir === "calc" ? "Avec un C à ±20 %" : "Durée obtenue"); lbl("third", dir === "calc" ? "Constante R × C" : "Écart"); }
  };

  const row = (cells) => `<div class="tl-row fc-row--combo">${cells.join("")}</div>`;
  const val = (x, unit) => `<span class="tl-row__val"><b class="mono">${fmt(x.v, unit)}</b>${x.loc !== undefined || x.url ? loc(x) : ""}</span>`;

  const calc = () => {
    const v = inputs(root);
    const m = mode();
    if (m === "astable" && dir === "calc") {
      const ok = v.ra > 0 && v.rb > 0 && v.c > 0;
      const r = ok ? astable(v.ra, v.rb, v.c) : null;
      out(root, "main", r ? fmt(r.f, "Hz") : "—", r ? `période ${fmt(1 / r.f, "s")}` : "renseigne R1, R2 et C", r ? "" : "err");
      out(root, "second", r ? `${dec(r.duty * 100)} %` : "—", r ? "temps haut / période" : "");
      out(root, "third", r ? `${fmt(r.hi, "s")} / ${fmt(r.lo, "s")}` : "—", r && v.ra < R_MIN ? "R1 sous 1 kΩ : la décharge tire beaucoup de courant" : "");
    } else if (m === "astable") {
      const d = v.duty / 100;
      const ok = v.f > 0 && d > 0.5 && d < 1;
      const best = ok ? astableCombos(E24, E6, v.f, d, 1)[0] : null;
      out(root, "main", best ? `${fmt(best.a.v, "Ω")} / ${fmt(best.b.v, "Ω")} / ${fmt(best.c.v, "F")}` : "—",
        best ? `R en E24, C en E6 · f = ${fmt(best.got.f, "Hz", 4)}` : (v.duty <= 50 ? "au-dessus de 50 % (sinon : astuce de la diode)" : "renseigne f et le rapport cyclique"), best ? "" : "err");
      out(root, "second", best ? `${dec(best.got.duty * 100)} %` : "—", "");
      out(root, "third", best ? `${fmt(best.got.hi, "s")} / ${fmt(best.got.lo, "s")}` : "—", best ? `écart sur f : ${pct(best.err)}` : "");
      renderCombos(ok ? () => astableCombos(rs, cs, v.f, d, 5) : null, (p) => row([val(p.a, "Ω"), val(p.b, "Ω"), val(p.c, "F"),
        `<span class="mono">${fmt(p.got.f, "Hz", 4)} · ${dec(p.got.duty * 100)} %</span>`, `<span class="tl-pill tl-pill--${errTone(p.err)}">${pct(p.err)}</span>`]),
        ["R1", "R2", "C", "Obtenu", "Écart"]);
    } else if (dir === "calc") {
      const ok = v.rm > 0 && v.cm > 0;
      const t = ok ? mono(v.rm, v.cm) : null;
      out(root, "main", t ? fmt(t, "s") : "—", t ? "1,1 × R × C" : "renseigne R et C", t ? "" : "err");
      out(root, "second", t ? `${fmt(t * 0.8, "s")} à ${fmt(t * 1.2, "s")}` : "—", t ? "tolérance courante d'un chimique" : "");
      out(root, "third", t ? fmt(v.rm * v.cm, "s") : "—", "");
    } else {
      const ok = v.t > 0;
      const best = ok ? monoCombos(E24, E6, v.t, 1)[0] : null;
      out(root, "main", best ? `${fmt(best.a.v, "Ω")} / ${fmt(best.c.v, "F")}` : "—", best ? "R en E24, C en E6" : "renseigne la durée", best ? "" : "err");
      out(root, "second", best ? fmt(best.got, "s", 4) : "—", "");
      out(root, "third", best ? pct(best.err) : "—", "");
      renderCombos(ok ? () => monoCombos(rs, cs, v.t, 5) : null, (p) => row([val(p.a, "Ω"), val(p.c, "F"), "<span></span>",
        `<span class="mono">${fmt(p.got, "s", 4)}</span>`, `<span class="tl-pill tl-pill--${errTone(p.err)}">${pct(p.err)}</span>`]),
        ["R", "C", "", "Obtenu", "Écart"]);
    }
  };

  function renderCombos(get, fmtRow, head) {
    if (!rs || !cs) return;
    if (!get) { combosEl.innerHTML = `<p class="tl-empty">Complète les valeurs voulues.</p>`; return; }
    const list = get();
    combosEl.innerHTML = `<div class="tl-row tl-row--head fc-row--combo">${head.map((h) => `<span>${h}</span>`).join("")}</div>`
      + (list.length ? list.map(fmtRow).join("") : `<p class="tl-empty">Aucune combinaison de ton stock n'y arrive (R entre 1 kΩ et 10 MΩ).</p>`);
  }

  const mode = modes(root, () => { show(); calc(); });
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-dir]");
    if (!b || b.dataset.dir === dir) return;
    dir = b.dataset.dir;
    show(); calc();
  });
  Promise.all([stock(root, "ohm"), stock(root, "farad")]).then(([r, c]) => {
    rs = r; cs = c;
    root.querySelector("[data-stock-note]").textContent = `parmi tes ${r.length} résistances et ${c.length} condensateurs`;
    calc();
  });
  show();
  live(root, calc);
}
