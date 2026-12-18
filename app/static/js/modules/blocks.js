/* Galerie des blocs de conception : recherche, tags, sélection et panneau de
   détail (aperçu KiCanvas schéma/PCB, composants, fichiers). Hook : [data-blk]. */

const norm = (s) => (s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

export function initBlocks() {
  const root = document.querySelector("[data-blk]");
  const grid = root?.querySelector("[data-blk-grid]");
  if (!grid) return;
  const $$ = (s, el = root) => [...el.querySelectorAll(s)];
  const panel = root.querySelector("[data-blk-panel]");
  const q = root.querySelector("[data-blk-q]");
  const cards = $$("[data-blk-card]");
  cards.forEach((c) => { c._search = norm(c.dataset.search); c._tags = JSON.parse(c.dataset.tags || "[]"); });
  let tag = "";

  /* ───────── Filtres ───────── */
  const filter = () => {
    const words = norm(q.value).split(/\s+/).filter(Boolean);
    let shown = 0;
    cards.forEach((c) => {
      const ok = (!tag || c._tags.includes(tag)) && words.every((w) => c._search.includes(w));
      c.hidden = !ok;
      shown += ok;
    });
    root.querySelector("[data-blk-none]").hidden = shown > 0;
  };
  q.addEventListener("input", filter);
  root.addEventListener("click", (e) => {
    const chip = e.target.closest("[data-blk-tag]");
    if (chip) {
      tag = chip.dataset.blkTag;
      $$("[data-blk-tag]").forEach((b) => b.classList.toggle("is-on", b === chip));
      filter();
    }
    if (e.target.closest("[data-blk-reset]")) {
      q.value = "";
      root.querySelector('[data-blk-tag=""]').click();
    }
  });
  document.addEventListener("keydown", (e) => {
    if (e.key === "/" && !e.target.closest("input, textarea, select, [contenteditable]")) { e.preventDefault(); q.focus(); }
  });

  /* ───────── Sélection + panneau ───────── */
  let token = 0;
  const select = async (id, scroll) => {
    cards.forEach((c) => c.classList.toggle("is-sel", c.dataset.blkCard === String(id)));
    const url = new URL(window.location.href);
    url.searchParams.set("id", id);
    history.replaceState(null, "", url);
    const mine = ++token;
    panel.classList.add("is-loading");
    try {
      const r = await fetch(root.dataset.panelUrl.replace("/0/", `/${id}/`));
      if (mine !== token) return;
      panel.innerHTML = r.ok ? await r.text() : `<p class="blk-muted" style="padding:18px">Bloc introuvable.</p>`;
    } catch (e) {
      if (mine === token) panel.innerHTML = `<p class="blk-muted" style="padding:18px">Erreur réseau : panneau non chargé.</p>`;
    } finally {
      if (mine === token) panel.classList.remove("is-loading");
    }
    if (scroll && window.matchMedia("(max-width: 1100px)").matches) panel.scrollIntoView({ behavior: "smooth", block: "start" });
  };
  grid.addEventListener("click", (e) => {
    const c = e.target.closest("[data-blk-card]");
    if (c) select(c.dataset.blkCard, true);
  });
  grid.addEventListener("keydown", (e) => {
    const c = e.target.closest("[data-blk-card]");
    if (c && (e.key === "Enter" || e.key === " ")) { e.preventDefault(); select(c.dataset.blkCard, true); }
  });
  if (root.dataset.selected) select(root.dataset.selected, false);

  /* Actions du panneau (contenu rechargé : écouteurs délégués) */
  panel.addEventListener("click", (e) => {
    const view = e.target.closest("[data-blk-view]");
    if (view) {
      const canvas = panel.querySelector("[data-blk-canvas]");
      if (canvas && !view.classList.contains("is-on")) {
        // KiCanvas ne recharge pas sur un changement de src : on remplace l'élément.
        const next = canvas.cloneNode(false);
        next.setAttribute("src", view.dataset.blkView);
        canvas.replaceWith(next);
        $$("[data-blk-view]", panel).forEach((b) => b.classList.toggle("is-on", b === view));
      }
    }
    if (e.target.closest("[data-blk-full]")) {
      const prev = panel.querySelector("[data-blk-prev]");
      if (document.fullscreenElement) document.exitFullscreen();
      else prev.requestFullscreen?.();
    }
  });
  panel.addEventListener("change", (e) => {
    const form = e.target.closest("form[data-blk-autosubmit]");
    if (form && e.target.files?.length) form.submit();
  });
  panel.addEventListener("submit", (e) => {
    const form = e.target.closest("form[data-blk-confirm]");
    if (form && !window.confirm(form.dataset.blkConfirm)) e.preventDefault();
  });
}
