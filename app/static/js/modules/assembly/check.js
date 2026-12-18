/* Étape 3 · Contrôler, carte par carte : courts-circuits, sens des pièces, pas fins, premier allumage. */

import { esc, plural } from "./util.js";

const OPEN = /^(ol|o\.l\.?|∞|inf|open|ouvert)$/i;

/** « 48k », « 1,2 M », « 12 », « OL » → ohms (Infinity pour un circuit ouvert), ou null. */
function parseOhms(raw) {
  const s = String(raw || "").trim().replace(",", ".").replace(/\s|Ω|ohms?/gi, "");
  if (!s) return null;
  if (OPEN.test(s)) return Infinity;
  const m = s.match(/^(\d+(?:\.\d+)?)([kKmM]?)$/);
  if (!m) return null;
  return Number(m[1]) * ({ k: 1e3, K: 1e3, m: 1e6, M: 1e6 }[m[2]] || 1);
}
const parseVolts = (raw) => {
  const v = Number(String(raw || "").trim().replace(",", ".").replace(/v$/i, ""));
  return String(raw || "").trim() && Number.isFinite(v) ? v : null;
};

/** Verdicts : ok / warn / bad / null (rien de saisi). */
function shortVerdict(raw) {
  const r = parseOhms(raw);
  if (r == null) return null;
  return r >= 1000 ? "ok" : r < 10 ? "bad" : "warn";
}
function voltVerdict(raw, expect) {
  const v = parseVolts(raw);
  if (v == null || expect == null) return null;
  const tol = Math.max(Math.abs(expect) * 0.05, 0.05);
  return Math.abs(v - expect) <= tol ? "ok" : Math.abs(v - expect) <= tol * 2 ? "warn" : "bad";
}
const VERDICT = { ok: ["ok", "ok"], warn: ["warn", "à vérifier"], bad: ["bad", "problème"] };

export function createCheck(ctx) {
  const { store, $ } = ctx;
  const { st, order } = store;
  const { rails, ground } = store.data.rails;
  let board = 1;

  const checksOf = (b) => st.checks[b] || { short: {}, volt: {}, pol: [], fine: [] };
  const polarized = () => order.filter((l) => l.polarized && !st.missing.has(l.id));
  const fine = () => order.filter((l) => (l.fine || l.epad) && !st.missing.has(l.id));
  const powered = () => rails.filter((r) => r.expect != null);

  /** Problèmes relevés sur une carte (pour « à reprendre »). */
  function problems(b) {
    const c = checksOf(b);
    const out = [];
    rails.forEach((r) => {
      if (shortVerdict(c.short[r.net]) === "bad") out.push(`${r.label} en court-circuit avec ${ground || "la masse"}`);
      if (voltVerdict(c.volt[r.net], r.expect) === "bad") out.push(`${r.label} à ${c.volt[r.net]} V au lieu de ${r.expect} V`);
    });
    return out;
  }
  function progress(b) {
    const c = checksOf(b);
    const total = rails.length + polarized().length + fine().length + powered().length;
    const done = Object.keys(c.short).length + c.pol.length + c.fine.length + Object.keys(c.volt).length;
    return { total, done: Math.min(done, total) };
  }

  const pill = (v) => (v ? `<span class="asm-pill asm-pill--${VERDICT[v][0]}">${VERDICT[v][1]}</span>` : "<span></span>");
  const tick = (section, l, c, text) => `<label class="asm-crow">
      <input type="checkbox" data-check-tick="${section}" value="${l.id}" ${c[section].includes(l.id) ? "checked" : ""}>
      <span><b class="mono">${esc(l.refs.join(" "))}</b> ${esc(l.name)}<br><span class="asm-muted">${esc(text)}</span></span></label>`;

  function paint() {
    $("[data-check-boards]").innerHTML = store.boardsList().map((b) => {
      const p = progress(b);
      return `<button type="button" data-check-board="${b}" class="${b === board ? "is-on" : ""}">Carte ${b}${p.total && p.done === p.total ? " ✓" : problems(b).length ? " ⚠" : ""}</button>`;
    }).join("");
    $("[data-check-boards]").hidden = st.boards < 2;
    const c = checksOf(board);
    const noRails = !rails.length;
    $("[data-check]").innerHTML = `
      <section><span class="asm-lbl">Avant d'alimenter · courts-circuits</span>
        <span class="asm-muted">Multimètre en ohmmètre entre chaque rail et ${esc(ground || "la masse")}. Un gros condensateur fait monter la valeur : attends qu'elle se stabilise. « OL » = ouvert.</span>
        ${noRails ? `<span class="asm-muted">${store.data.board.kind === "pcb" ? "Aucun rail d'alimentation reconnu dans le PCB." : "Il faut le .kicad_pcb pour connaître les rails."}</span>` : ""}
        ${rails.map((r) => `<div class="asm-meas"><b class="mono">${esc(r.label)} ↔ ${esc(ground || "GND")}</b>
          <input class="mono" data-check-in="short" data-net="${esc(r.net)}" value="${esc(c.short[r.net] || "")}" placeholder="Ω" inputmode="decimal">
          <span class="asm-muted">&gt; 1 kΩ</span>${pill(shortVerdict(c.short[r.net]))}</div>`).join("")}
      </section>
      ${polarized().length ? `<section><span class="asm-lbl">Sens des pièces polarisées</span>
        ${polarized().map((l) => tick("pol", l, c, `${l.orient.title} · ${l.orient.tip}`)).join("")}</section>` : ""}
      ${fine().length ? `<section><span class="asm-lbl">Loupe sur les pas fins</span>
        ${fine().map((l) => tick("fine", l, c, [l.fine ? "pas fin : ponts entre broches" : "", l.epad ? "pastille centrale soudée" : ""].filter(Boolean).join(" · "))).join("")}</section>` : ""}
      <section><span class="asm-lbl">Premier allumage · tensions</span>
        ${powered().length ? `<span class="asm-muted">Tension attendue devinée du nom du rail, tolérance ±5 %.</span>` : `<span class="asm-muted">Aucun rail dont le nom donne la tension (+3V3, 5V…).</span>`}
        ${rails.map((r) => `<div class="asm-meas"><b class="mono">${esc(r.label)}</b>
          <input class="mono" data-check-in="volt" data-net="${esc(r.net)}" value="${esc(c.volt[r.net] || "")}" placeholder="V" inputmode="decimal">
          <span class="asm-muted">${r.expect != null ? `${String(r.expect).replace(".", ",")} V` : "—"}</span>${pill(voltVerdict(c.volt[r.net], r.expect))}</div>`).join("")}
      </section>`;
    paintSummary();
  }

  function paintSummary() {
    const rows = store.boardsList().map((b) => {
      const p = progress(b), pb = problems(b);
      return `<div class="asm-csum"><span class="mono">Carte ${b}</span><span class="asm-muted">${p.done} / ${p.total}</span>
        ${pb.length ? `<span class="asm-pill asm-pill--bad">${plural(pb.length, "problème")}</span>` : p.total && p.done === p.total ? `<span class="asm-pill asm-pill--ok">ok</span>` : "<span></span>"}</div>
        ${pb.map((t) => `<span class="asm-muted asm-csum__pb">↳ ${esc(t)}</span>`).join("")}`;
    }).join("");
    $("[data-check-sum]").innerHTML = `<span class="asm-lbl">Résumé</span>${rows}
      <span class="asm-muted">Les cartes avec un problème iront dans « à reprendre ». Les mesures restent enregistrées avec l'assemblage.</span>`;
  }

  const root = $("[data-phase=check]");
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-check-board]");
    if (b) { board = Number(b.dataset.checkBoard); paint(); }
  });
  root.addEventListener("change", (e) => {
    const t = e.target;
    if (t.matches("[data-check-tick]")) store.actions.setCheck(board, t.dataset.checkTick, Number(t.value), t.checked);
    else if (t.matches("[data-check-in]")) store.actions.setCheck(board, t.dataset.checkIn, t.dataset.net, t.value.trim());
  });
  // Verdict en direct pendant la saisie, sans tout redessiner (le curseur reste dans le champ)
  root.addEventListener("input", (e) => {
    const t = e.target;
    if (!t.matches("[data-check-in]")) return;
    const r = rails.find((x) => x.net === t.dataset.net);
    const v = t.dataset.checkIn === "short" ? shortVerdict(t.value) : voltVerdict(t.value, r?.expect);
    t.parentElement.lastElementChild.outerHTML = pill(v);
  });

  return { paint, problems };
}
