/* Filtre RC du premier ordre : fc = 1 / (2πRC), ou couples R / C pour une fc voulue. */
import { inputs, out, fmt, pct, errTone, series, stock, live, modes, loc } from "./common.js";

const TWO_PI = 2 * Math.PI;
export const fc = (r, c) => 1 / (TWO_PI * r * c);

/** Meilleurs couples (R, C) d'une liste de R et d'une liste de C, pour une fréquence. */
function rcPairs(rs, cs, f, n) {
  const pairs = [];
  for (const c of cs) {
    const rIdeal = 1 / (TWO_PI * f * c.v);
    if (rIdeal < 100 || rIdeal > 1e6) continue;
    for (const r of rs) {
      if (r.v < rIdeal / 1.3 || r.v > rIdeal * 1.3) continue;
      const got = fc(r.v, c.v);
      pairs.push({ r, c, f: got, err: (got - f) / f });
    }
  }
  // À écart voisin, on préfère R entre 1 k et 100 k.
  const score = (p) => Math.abs(p.err) + 0.002 * Math.abs(Math.log10(p.r.v / 1e4));
  const seen = new Set();
  return pairs.sort((a, b) => score(a) - score(b))
    .filter((p) => !seen.has(`${p.r.v}|${p.c.v}`) && seen.add(`${p.r.v}|${p.c.v}`)).slice(0, n);
}

export function init(root) {
  const pairsEl = root.querySelector("[data-pairs]");
  let rs = null, cs = null;
  const E24 = series("E24", 100, 1e6).map((v) => ({ v }));
  const E6 = series("E6", 10e-12, 100e-6).map((v) => ({ v }));

  const calc = () => {
    const v = inputs(root);
    if (mode() === "calc") {
      const ok = v.r > 0 && v.c > 0;
      out(root, "main", ok ? fmt(fc(v.r, v.c), "Hz") : "—", ok ? "−3 dB" : "renseigne R et C", ok ? "" : "err");
      out(root, "tau", ok ? fmt(v.r * v.c, "s") : "—", ok ? `charge à 99 % en 5τ = ${fmt(5 * v.r * v.c, "s")}` : "");
      out(root, "third", ok ? "−20 dB/déc." : "—", ok ? `${fmt(fc(v.r, v.c) * 10, "Hz")} → ÷10 en amplitude` : "");
      return;
    }
    const f = v.f;
    const ok = f > 0;
    const best = ok ? rcPairs(E24, E6, f, 1)[0] : null;
    out(root, "main", best ? `${fmt(best.r.v, "Ω")} / ${fmt(best.c.v, "F")}` : "—",
      best ? `R en E24, C en E6 · fc = ${fmt(best.f, "Hz", 4)}` : "renseigne la fréquence", ok ? "" : "err");
    out(root, "tau", best ? fmt(best.r.v * best.c.v, "s") : "—", "");
    out(root, "third", best ? pct(best.err) : "—", best ? "écart sur fc" : "");
    if (!rs || !cs) return;
    if (!ok) { pairsEl.innerHTML = `<p class="tl-empty">Donne une fréquence.</p>`; return; }
    const pairs = rcPairs(rs, cs, f, 5);
    pairsEl.innerHTML = pairs.length ? pairs.map((p) => `
      <div class="tl-row tl-row--pairs">
        <span class="tl-row__val"><b class="mono">${fmt(p.r.v, "Ω")}</b>${loc(p.r)}</span>
        <span class="tl-row__val"><b class="mono">${fmt(p.c.v, "F")}</b>${loc(p.c)}</span>
        <span class="mono">${fmt(p.f, "Hz", 4)}</span>
        <span class="tl-pill tl-pill--${errTone(p.err)}">${pct(p.err)}</span>
      </div>`).join("") : `<p class="tl-empty">Aucun couple de ton stock n'approche ${fmt(f, "Hz")} à 30 % près.</p>`;
  };
  const mode = modes(root, (m) => {
    root.querySelector('[data-res="main"] .tl-res__lbl').textContent = m === "calc" ? "Fréquence de coupure" : "Meilleur couple R / C";
    root.querySelector('[data-res="third"] .tl-res__lbl').textContent = m === "calc" ? "Atténuation" : "Écart";
    calc();
  });

  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-kind]");
    if (!b) return;
    root.querySelectorAll("[data-kind]").forEach((x) => x.classList.toggle("is-on", x === b));
    root.querySelectorAll("[data-svg]").forEach((s) => { s.toggleAttribute("hidden", s.dataset.svg !== b.dataset.kind); });
  });

  Promise.all([stock(root, "ohm"), stock(root, "farad")]).then(([r, c]) => {
    rs = r; cs = c;
    root.querySelector("[data-stock-note]").textContent =
      `les 5 couples les plus proches parmi tes ${r.length} résistances et ${c.length} condensateurs`;
    calc();
  });
  live(root, calc);
}
