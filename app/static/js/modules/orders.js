/* Page Commandes : panneau de détail chargé à la demande, réception, suivi rafraîchi tout seul.
   Hooks : [data-orl] (page), [data-orl-item] (carte), [data-orl-panel] (détail). */

export function initOrders() {
  const root = document.querySelector("[data-orl]");
  if (!root) return;
  const panel = root.querySelector("[data-orl-panel]");
  let req = 0;

  const select = async (id, push) => {
    if (!panel || !id) return;
    root.querySelectorAll("[data-orl-item]").forEach((c) => c.classList.toggle("is-sel", c.dataset.orlItem === String(id)));
    const n = ++req;
    panel.classList.add("is-loading");
    try {
      const r = await fetch(`/orders/${id}/panel`);
      if (!r.ok) throw new Error(r.status);
      const html = await r.text();
      if (n !== req) return;
      panel.innerHTML = html;
      refreshRecv();
      if (push) {
        const url = new URL(window.location.href);
        url.searchParams.set("id", id);
        history.replaceState(null, "", url);
      }
      if (window.matchMedia("(max-width: 1100px)").matches) panel.scrollIntoView({ behavior: "smooth", block: "start" });
    } catch (e) {
      if (n === req) panel.innerHTML = '<p class="orl-muted orl-pad">Détail indisponible.</p>';
    } finally {
      if (n === req) panel.classList.remove("is-loading");
    }
  };

  root.addEventListener("click", (e) => {
    const card = e.target.closest("[data-orl-item]");
    if (card && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      select(card.dataset.orlItem, true);
    }
  });

  /* Réception : libellé du bouton selon ce qui est coché */
  const refreshRecv = () => {
    const form = panel?.querySelector("[data-orl-recv]");
    if (!form) return;
    const boxes = [...form.querySelectorAll("[data-orl-arrived]")];
    const on = boxes.filter((b) => b.checked);
    const btn = form.querySelector("[data-orl-recv-btn]");
    const hint = form.querySelector("[data-orl-recv-hint]");
    boxes.forEach((b) => b.closest(".orl-line").classList.toggle("is-off", !b.checked));
    const pieces = on.reduce((s, b) => s + (+b.closest(".orl-line").querySelector(".orl-line__qty b").textContent.replace(/\D/g, "") || 0), 0);
    btn.disabled = on.length === 0;
    btn.textContent = on.length === boxes.length ? "Réceptionner tout" : `Réceptionner ${on.length} ligne${on.length > 1 ? "s" : ""} sur ${boxes.length}`;
    hint.textContent = on.length ? `${pieces} pièces · les lignes décochées restent en attente` : "Coche au moins une ligne arrivée";
  };
  panel?.addEventListener("change", (e) => { if (e.target.matches("[data-orl-arrived]")) refreshRecv(); });

  // Les formulaires du panneau arrivent après le chargement : confirmation déléguée.
  panel?.addEventListener("submit", (e) => {
    const f = e.target.closest("form[data-confirm]");
    if (f && !window.confirm(f.dataset.confirm)) e.preventDefault();
  });

  /* Suivi : rafraîchi sans bloquer la page ; recharge seulement si une étape a changé */
  const refresh = async (force, id, btn) => {
    const qs = new URLSearchParams();
    if (force) qs.set("force", "1");
    if (id) qs.set("id", id);
    try {
      const r = await fetch(`/orders/tracking/refresh?${qs}`, { method: "POST" });
      const j = await r.json();
      if (j.ok && (j.changed || force)) { window.location.reload(); return; }
      if (!j.ok && btn) { btn.title = `Suivi indisponible : ${j.error}`; btn.classList.add("is-error"); }
    } catch (err) { /* réseau : on garde l'affichage actuel */ }
    if (btn) { btn.disabled = false; btn.classList.remove("is-spin"); }
  };
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-orl-refresh]");
    if (!b) return;
    b.disabled = true;
    b.classList.add("is-spin");
    refresh(true, b.dataset.orlRefresh || null, b);
  });
  if (root.dataset.tracking === "1") refresh(false);

  select(root.dataset.selected, false);
}
