/* Étape 4 · Clore : bilan, « à finir », décompte du stock (soudées + perdues), note. */

import { duration, esc, money, nb, plural, postJson } from "./util.js";

export function createClose(ctx) {
  const { root, store, check, $ } = ctx;
  const { st, lines, byId } = store;
  const linked = () => lines.filter((l) => l.component_id);

  /** Pièces à retirer par ligne : soudées + perdues − déjà décomptées, dans la limite du stock
      (partagé quand un composant sert à plusieurs lignes). Les corrections à la main priment. */
  function tally() {
    const left = {}, out = {};
    linked().forEach((l) => {
      if (!(l.component_id in left)) left[l.component_id] = Math.max(0, l.stock);
      const auto = store.solderedPieces(l) + (st.lost[l.id] || 0) - (st.deducted[l.id] || 0);
      const q = Math.max(0, Math.min(st.tally[l.id] ?? auto, left[l.component_id]));
      out[l.id] = q;
      left[l.component_id] -= q;
    });
    return out;
  }
  function usedByComponent(t) {
    const u = {};
    linked().forEach((l) => { u[l.component_id] = (u[l.component_id] || 0) + t[l.id]; });
    return u;
  }

  function paintTally(t) {
    const used = usedByComponent(t);
    const absent = lines.filter((l) => !l.component_id);
    $("[data-tally]").innerHTML = linked().map((l) => {
      const after = l.stock - used[l.component_id];
      const lost = st.lost[l.id], already = st.deducted[l.id];
      const detail = [store.solderedPieces(l) ? `${store.solderedPieces(l)} soudée${store.solderedPieces(l) > 1 ? "s" : ""}` : "",
        lost ? `${lost} perdue${lost > 1 ? "s" : ""}` : "", already ? `${already} déjà décomptée${already > 1 ? "s" : ""}` : ""].filter(Boolean).join(" + ");
      return `<div class="asm-tally">
        <span class="asm-row__name"><span>${esc(l.name)}</span><span class="mono">${esc(l.refs.join(" "))}${detail ? ` · ${detail}` : ""}</span></span>
        <span>${l.loc ? `<span class="asm-loc">${esc(l.loc)}</span>` : ""}</span>
        <span class="ta-r"><span class="asm-step"><button type="button" data-tally="${l.id}" data-d="-1" aria-label="Moins">−</button><b class="mono">${t[l.id]}</b><button type="button" data-tally="${l.id}" data-d="1" aria-label="Plus">+</button></span></span>
        <span class="ta-r mono ${l.min && after <= l.min ? "asm-warn-txt" : ""}">${nb(l.stock)} → ${nb(after)}</span></div>`;
    }).join("") + (absent.length ? `<p class="asm-empty">Hors stock, pas décompté : ${absent.map((l) => esc(l.refs.join(" ") || l.name)).join(" · ")}</p>` : "");
  }

  function paintKpis(t) {
    const tot = store.totals();
    const removed = Object.values(t).reduce((s, n) => s + n, 0);
    const cost = lines.reduce((s, l) => s + l.per * (l.price || 0), 0);
    const secs = store.elapsed();
    const rework = store.boardsList().filter((b) => check.problems(b).length);
    $("[data-kpis]").innerHTML = [
      [st.boards > 1 ? "cartes" : "carte", st.boards], [st.boards > 1 ? `de travail · ${duration(secs / st.boards)} par carte` : "de travail", duration(secs)],
      ["pièces à retirer", removed], ["perdues", tot.lost],
      ["par carte", cost ? money(cost) : "—"], ["à reprendre", rework.length],
    ].map(([k, v]) => `<div><b class="mono">${esc(v)}</b><span class="asm-muted">${k}</span></div>`).join("");
    const used = usedByComponent(t);
    const seen = new Set();
    const below = linked().filter((l) => !seen.has(l.component_id) && seen.add(l.component_id) && l.min && l.stock > l.min && l.stock - used[l.component_id] <= l.min);
    $("[data-below]").textContent = below.length
      ? `${plural(below.length, "composant")} passe${below.length > 1 ? "nt" : ""} sous ${below.length > 1 ? "leur" : "son"} minimum : il${below.length > 1 ? "s apparaîtront" : " apparaîtra"} dans le réappro.`
      : "Aucun composant ne passe sous son minimum.";
    return rework;
  }

  /** Ce qui reste à faire : pièces « pas là », lignes pas finies, cartes à reprendre. */
  function paintTodo(rework) {
    const missing = lines.filter((l) => st.missing.has(l.id));
    const unfinished = lines.filter((l) => !st.missing.has(l.id) && !store.lineDone(l));
    const box = $("[data-todo]");
    box.hidden = !missing.length && !unfinished.length && !rework.length;
    box.innerHTML = `<b>À finir</b>`
      + missing.map((l) => `<span class="asm-todo"><span class="asm-pill asm-pill--warn">pas là</span><span><b class="mono">${esc(l.refs.join(" "))}</b> ${esc(l.name)}</span></span>`).join("")
      + (unfinished.length ? `<span class="asm-todo"><span class="asm-pill asm-pill--off">pas soudé</span><span>${plural(unfinished.length, "ligne")} : ${esc(unfinished.slice(0, 6).map((l) => l.refs[0] || l.name).join(", "))}${unfinished.length > 6 ? "…" : ""}</span></span>` : "")
      + rework.map((b) => `<span class="asm-todo"><span class="asm-pill asm-pill--bad">reprise</span><span><b>Carte ${b}</b> · ${esc(check.problems(b).join(" ; "))}</span></span>`).join("")
      + (missing.length ? `<a class="btn btn--ghost btn--sm" href="${esc(root.dataset.orderUrl)}&boards=${st.boards}">Commander ce qui manque</a>` : "");
    return missing.length + unfinished.length;
  }

  function paintButtons(open) {
    $("[data-finish-box]").innerHTML = open
      ? `<button type="button" class="btn asm-big" data-finish="keep">Décompter ce qui est soudé · garder « à finir »</button>
         <span class="asm-muted">L'assemblage reste ouvert : quand les pièces arrivent, rouvre-le, il ne reste que ces lignes.</span>
         <button type="button" class="btn btn--ghost" data-finish="close">Décompter et clore quand même</button>`
      : `<button type="button" class="btn asm-big" data-finish="close">Décompter et clore</button>`;
  }

  function paint() {
    const t = tally();
    paintTally(t);
    const rework = paintKpis(t);
    paintButtons(paintTodo(rework) > 0);
  }

  $("[data-tally]").addEventListener("click", (e) => {
    const b = e.target.closest("[data-tally]");
    if (!b) return;
    const l = byId[b.dataset.tally];
    const t = tally();
    const room = l.stock - usedByComponent(t)[l.component_id] + t[l.id];
    store.actions.setTally(l.id, Math.max(0, Math.min(room, t[l.id] + Number(b.dataset.d))));
  });

  const note = $("[data-note]");
  note.value = st.note;
  note.addEventListener("change", () => store.actions.setNote(note.value));

  $("[data-finish-box]").addEventListener("click", async (e) => {
    const btn = e.target.closest("[data-finish]");
    if (!btn) return;
    btn.disabled = true;
    const err = $("[data-error]");
    err.hidden = true;
    try {
      store.actions.setNote(note.value);
      await store.flush();
      const j = await postJson(root.dataset.finishUrl, { tally: tally(), note: note.value, keep_open: btn.dataset.finish === "keep" });
      if (!j.ok) throw new Error(j.error);
      window.location.href = j.redirect;
    } catch (ex) {
      err.hidden = false;
      err.textContent = ex.message && !ex.message.startsWith("HTTP") ? ex.message : "StockElec ne répond pas : rien n'a été décompté.";
      btn.disabled = false;
    }
  });
  $("[data-asm-abandon]").addEventListener("submit", (e) => {
    if (!window.confirm("Abandonner cet assemblage ? L'avancement est perdu, le stock n'est pas touché.")) e.preventDefault();
  });

  return { paint };
}
