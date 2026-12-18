/* Liste du stock : sélection groupée, quantités en ligne, aperçu à droite, clavier.
   Hooks : [data-stl] (page), [data-stl-item] (ligne ou carte), [data-stl-peek] (aperçu). */

const SAVE_DELAY = 350;

export function initStockList() {
  const root = document.querySelector("[data-stl]");
  if (!root) return;

  const layout = root.querySelector("[data-stl-layout]");
  const peek = root.querySelector("[data-stl-peek]");
  const search = root.querySelector("[data-stl-search]");
  const items = () => Array.from(root.querySelectorAll(".stl-main [data-stl-item]"));
  const itemById = (id) => root.querySelector(`.stl-main [data-stl-item="${id}"]`);
  let active = null;      // id de l'élément ouvert dans l'aperçu
  let peekReq = 0;

  /* ───────── Navigation (tri) et catégories ───────── */
  root.querySelectorAll("[data-stl-nav]").forEach((sel) =>
    sel.addEventListener("change", () => { window.location.href = sel.value; }));

  root.querySelectorAll("[data-stl-tog]").forEach((btn) => btn.addEventListener("click", () => {
    const kids = btn.closest(".stl-catnode").querySelector(":scope > .stl-catkids");
    if (!kids) return;
    kids.hidden = !kids.hidden;
    btn.classList.toggle("is-open", !kids.hidden);
    btn.setAttribute("aria-expanded", String(!kids.hidden));
  }));

  /* ───────── Sélection ───────── */
  const selbar = root.querySelector("[data-stl-selbar]");
  const all = root.querySelector("[data-stl-all]");
  const boxes = () => Array.from(root.querySelectorAll(".stl-main [data-stl-item] .stl-check"));
  const selected = () => boxes().filter((b) => b.checked).map((b) => b.value);

  const refreshSel = () => {
    const ids = selected();
    selbar.hidden = ids.length === 0;
    root.querySelector("[data-stl-count]").textContent = ids.length;
    root.querySelector("[data-stl-plural]").hidden = ids.length < 2;
    root.querySelectorAll("[data-stl-ids]").forEach((i) => { i.value = ids.join(","); });
    boxes().forEach((b) => b.closest("[data-stl-item]").classList.toggle("is-sel", b.checked));
    if (all) {
      all.checked = ids.length > 0 && ids.length === boxes().length;
      all.indeterminate = ids.length > 0 && !all.checked;
    }
  };
  root.addEventListener("change", (e) => { if (e.target.matches(".stl-check")) refreshSel(); });
  all?.addEventListener("change", () => { boxes().forEach((b) => { b.checked = all.checked; }); refreshSel(); });
  root.querySelector("[data-stl-clear]")?.addEventListener("click", () => {
    boxes().forEach((b) => { b.checked = false; });
    refreshSel();
  });
  root.querySelector("[data-stl-labels]")?.addEventListener("click", () => {
    window.location.href = `/labels/print?ids=${selected().join(",")}`;
  });
  root.querySelector("[data-stl-csv]")?.addEventListener("click", (e) => {
    window.location.href = `${e.currentTarget.dataset.url}?ids=${selected().join(",")}`;
  });
  refreshSel();

  /* ───────── Quantités : mise à jour immédiate, enregistrement groupé ───────── */
  const pending = new Map();   // id → {timer, url}

  const stateOf = (q, min) => (q <= 0 ? "out" : (min > 0 && q <= min ? "low" : "ok"));
  // Même logique que la macro tag() de _list_macros.html
  const stateTag = (q, min, reserved, state) => {
    const avail = q - reserved;
    if (state === "out") return ["rupture", "is-out"];
    if (state === "low") return [`bas · min ${min}`, "is-low"];
    if (reserved && avail < 0) return [`manque ${-avail}`, "is-out"];
    if (reserved) return [`${reserved} rés.`, "is-res"];
    return [min ? `/ min ${min}` : "", ""];
  };
  const barOf = (q, min) => (q <= 0 ? 0 : (min > 0 ? Math.min(100, Math.round((q / (min * 3)) * 100)) : 100));

  const paint = (el, q) => {
    const min = +el.dataset.min || 0;
    const reserved = +el.dataset.reserved || 0;
    const state = stateOf(q, min);
    el.dataset.qty = q;
    el.querySelectorAll("[data-stl-n]").forEach((n) => { n.textContent = q; });
    el.querySelectorAll(".stl-stock, .stl-peek__qty").forEach((s) => {
      s.classList.remove("s-ok", "s-low", "s-out");
      s.classList.add(`s-${state}`);
    });
    const [txt, cls] = stateTag(q, min, reserved, state);
    el.querySelectorAll("[data-stl-tag]").forEach((t) => {
      t.className = `stl-tag ${cls}`;
      t.textContent = txt || (t.closest(".stl-peek__qty") ? "en stock" : "");
    });
    el.querySelectorAll("[data-stl-bar]").forEach((b) => { b.style.width = `${barOf(q, min)}%`; });
  };

  const views = (id) => [itemById(id), peek.querySelector(`[data-stl-item="${id}"]`)].filter(Boolean);

  const step = (id, delta) => {
    const el = views(id)[0];
    if (!el) return;
    const q = Math.max(0, (+el.dataset.qty || 0) + delta);
    views(id).forEach((v) => paint(v, q));
    const p = pending.get(id) || { url: el.dataset.setqty };
    clearTimeout(p.timer);
    p.timer = setTimeout(() => save(id, p.url, q), SAVE_DELAY);
    pending.set(id, p);
  };

  const save = async (id, url, q) => {
    pending.delete(id);
    try {
      const r = await fetch(url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ quantity: q }),
      });
      if (!r.ok) throw new Error(r.status);
      const j = await r.json();
      views(id).forEach((v) => { v.dataset.reserved = j.reserved; paint(v, j.quantity); });
    } catch (err) {
      views(id).forEach((v) => v.classList.add("is-error"));
      setTimeout(() => views(id).forEach((v) => v.classList.remove("is-error")), 2000);
    }
  };

  // Ne pas quitter la page avec un enregistrement en attente.
  window.addEventListener("beforeunload", () => {
    pending.forEach((p, id) => {
      clearTimeout(p.timer);
      const el = views(id)[0];
      if (el) navigator.sendBeacon(p.url, new Blob([JSON.stringify({ quantity: +el.dataset.qty })], { type: "application/json" }));
    });
  });

  /* ───────── Aperçu ───────── */
  const narrow = () => window.matchMedia("(max-width: 1180px)").matches;

  const open = async (id) => {
    if (!id) return;
    active = id;
    items().forEach((it) => it.classList.toggle("is-active", it.dataset.stlItem === id));
    const req = ++peekReq;
    peek.hidden = false;
    layout.classList.add("has-peek");
    peek.classList.add("is-loading");
    try {
      const r = await fetch(`/component/${id}/peek`);
      if (!r.ok) throw new Error(r.status);
      const html = await r.text();
      if (req !== peekReq) return;
      peek.innerHTML = html;
      // la ligne peut avoir une quantité pas encore enregistrée
      const row = itemById(id);
      const inner = peek.querySelector("[data-stl-item]");
      if (row && inner && row.dataset.qty !== inner.dataset.qty) paint(inner, +row.dataset.qty);
    } catch (err) {
      if (req === peekReq) peek.innerHTML = '<p class="stl-peek__err">Aperçu indisponible.</p>';
    } finally {
      if (req === peekReq) peek.classList.remove("is-loading");
    }
  };

  const close = () => {
    active = null;
    peekReq++;
    peek.hidden = true;
    peek.innerHTML = "";
    layout.classList.remove("has-peek");
    items().forEach((it) => it.classList.remove("is-active"));
  };

  const move = (dir) => {
    const list = items();
    if (!list.length) return;
    const i = list.findIndex((it) => it.dataset.stlItem === active);
    const next = list[Math.min(list.length - 1, Math.max(0, i < 0 ? 0 : i + dir))];
    next.scrollIntoView({ block: "nearest" });
    open(next.dataset.stlItem);
  };

  /* ───────── Clics ───────── */
  root.addEventListener("click", (e) => {
    const stepBtn = e.target.closest("[data-stl-step]");
    if (stepBtn) {
      const owner = stepBtn.closest("[data-stl-item]");
      step(owner.dataset.stlItem, +stepBtn.dataset.stlStep);
      return;
    }
    if (e.target.closest("[data-stl-close]")) { close(); return; }
    const item = e.target.closest(".stl-main [data-stl-item]");
    if (!item || e.target.closest("a, button, input, select, label")) return;
    if (active === item.dataset.stlItem && !narrow()) return;
    open(item.dataset.stlItem);
  });
  root.addEventListener("dblclick", (e) => {
    const item = e.target.closest(".stl-main [data-stl-item]");
    if (item && !e.target.closest("a, button, input, select")) window.location.href = item.dataset.detail;
  });

  /* ───────── Clavier ───────── */
  document.addEventListener("keydown", (e) => {
    const typing = e.target.closest("input:not([type=checkbox]):not([type=radio]), textarea, select, [contenteditable]");
    if (e.key === "/" && !typing) { e.preventDefault(); search?.focus(); search?.select(); return; }
    if (e.key === "Escape") {
      if (typing === search) { search.blur(); return; }
      if (active) close();
      return;
    }
    if (typing || e.ctrlKey || e.metaKey || e.altKey) return;
    if (e.key === "ArrowDown" || e.key === "j") { e.preventDefault(); move(1); }
    else if (e.key === "ArrowUp" || e.key === "k") { e.preventDefault(); move(-1); }
    else if (e.key === "Enter" && active) { window.location.href = itemById(active)?.dataset.detail || `/component/${active}`; }
    else if ((e.key === "+" || e.key === "=") && active) { step(active, 1); }
    else if ((e.key === "-" || e.key === "_") && active) { step(active, -1); }
    else if ((e.key === "x" || e.key === "X") && active) {
      const box = itemById(active)?.querySelector(".stl-check");
      if (box) { box.checked = !box.checked; refreshSel(); }
    }
  });
}
