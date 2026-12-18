/* Page d'un projet : statut, onglets, nomenclature recalculée pour N cartes,
   fabrication, réservation, liste de prélèvement (kit), fichiers. */

const eur = (v) => v.toFixed(2).replace(".", ",") + " €";
const plural = (n, s, p = s + "s") => (n > 1 ? p : s);
const esc = (t) => String(t ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const post = (url, data) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data || {}) });
const store = {
  get(k) { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* indisponible */ } },
};

export function initProjectDetail() {
  const root = document.querySelector("[data-pjd]");
  if (!root) return;
  const $ = (s) => root.querySelector(s);
  const $$ = (s) => [...root.querySelectorAll(s)];
  const pid = root.dataset.pid;
  let boards = 1, filter = "all", reserved = root.dataset.reserved === "1";

  /* ───────── Onglets ───────── */
  function showTab(name) {
    $$("[data-tab]").forEach((t) => t.classList.toggle("is-on", t.dataset.tab === name));
    $$("[data-pane]").forEach((p) => { p.hidden = p.dataset.pane !== name; });
    const url = new URL(location.href);
    if (name === "bom") url.searchParams.delete("tab"); else url.searchParams.set("tab", name);
    history.replaceState(null, "", url);
  }
  $$("[data-tab]").forEach((t) => t.addEventListener("click", () => showTab(t.dataset.tab)));
  root.addEventListener("click", (e) => { const g = e.target.closest("[data-tab-go]"); if (g) showTab(g.dataset.tabGo); });
  const initialTab = new URL(location.href).searchParams.get("tab");
  if (initialTab && $(`[data-tab="${initialTab}"]`)) showTab(initialTab);

  /* ───────── Statut (frise cliquable) ───────── */
  $("[data-pjd-steps]").addEventListener("click", async (e) => {
    const b = e.target.closest("[data-status]"); if (!b || b.classList.contains("is-cur")) return;
    const r = await post(root.dataset.statusUrl, { status: b.dataset.status }).catch(() => null);
    if (!r?.ok) return;
    const steps = $$("[data-pjd-steps] [data-status]");
    const idx = steps.filter((s) => !s.classList.contains("pjd-step--alt")).indexOf(b);
    steps.forEach((s, i) => {
      s.classList.toggle("is-cur", s === b);
      s.classList.toggle("is-done", idx >= 0 && !s.classList.contains("pjd-step--alt") && i < idx);
    });
  });

  /* ───────── Nomenclature pour N cartes ───────── */
  function lines() {
    return $$(".pjd-line").map((tr) => ({
      tr, qty: Number(tr.querySelector("[data-bom-qty]").value) || 1,
      have: tr.dataset.have === "" ? null : Number(tr.dataset.have), price: Number(tr.dataset.price) || 0,
    }));
  }

  function recompute() {
    const all = lines();
    const groups = { todo: $('[data-group="todo"]'), ok: $('[data-group="ok"]') };
    const n = { ok: 0, low: 0, bad: 0 };
    let buildable = all.length ? Infinity : 0, cost = 0, shortCost = 0;
    for (const l of all) {
      const need = l.qty * boards;
      const state = l.have == null ? "bad" : (l.have >= need ? "ok" : "low");
      n[state]++;
      buildable = Math.min(buildable, l.have == null ? 0 : Math.floor(l.have / l.qty));
      cost += l.price * need;
      if (state !== "ok") shortCost += l.price * (need - (l.have || 0));
      const color = { ok: "var(--ok)", low: "var(--warn)", bad: "var(--danger)" }[state];
      l.tr.querySelector("[data-need]").textContent = need;
      const stock = l.tr.querySelector("[data-stock]");
      stock.style.color = state === "ok" ? "" : color;
      const bar = l.tr.querySelector("[data-bar]");
      bar.style.width = (l.have == null ? 0 : Math.min(100, (l.have / need) * 100)) + "%";
      bar.style.background = color;
      const pill = l.tr.querySelector("[data-pill]");
      pill.className = "pjd-pill is-" + state;
      pill.textContent = state === "ok" ? "OK" : state === "low" ? "−" + (need - l.have)
        : (l.tr.dataset.linked === "1" ? "rupture" : (l.tr.querySelector(".pjd-cands") ? "non relié" : "absent"));
      l.tr.classList.toggle("is-todo", state !== "ok");
      // Range la ligne dans son groupe (en gardant l'ordre de la BOM)
      const target = state === "ok" ? groups.ok : groups.todo;
      if (target && l.tr.parentNode !== target) target.appendChild(l.tr);
    }
    if (groups.todo) {
      const order = (tb) => [...tb.querySelectorAll(".pjd-line")].sort((a, b) => Number(a.dataset.line) - Number(b.dataset.line)).forEach((tr) => tb.appendChild(tr));
      order(groups.todo); order(groups.ok);
      groups.todo.querySelector("[data-group-count]").textContent = n.low + n.bad;
      groups.ok.querySelector("[data-group-count]").textContent = n.ok;
      groups.todo.hidden = !(n.low + n.bad) || filter === "ok";
      groups.ok.hidden = !n.ok || filter === "todo";
      // Les en-têtes de groupe ne servent que quand les deux groupes sont visibles
      root.querySelector("[data-bom-table]").classList.toggle("is-filtered", filter !== "all");
    }
    const todo = n.low + n.bad;
    const set = (sel, v) => $$(sel).forEach((el) => { el.textContent = v; });
    set("[data-count-todo]", todo); set("[data-count-ok]", n.ok);
    set("[data-cost-total]", eur(cost)); set("[data-boards-n]", boards);
    set("[data-boards-lbl]", `${boards} ${plural(boards, "carte")}`);
    set("[data-n-ok]", n.ok); set("[data-n-low]", n.low); set("[data-n-bad]", n.bad);
    const meter = $("[data-build-meter]");
    if (meter && all.length) [n.ok, n.low, n.bad].forEach((v, i) => { meter.children[i].style.width = (v / all.length) * 100 + "%"; });

    const btn = $("[data-build-btn]");
    if (btn) {
      const can = todo === 0 && all.length > 0;
      btn.disabled = !can;
      $("[data-build-lbl]").textContent = `Fabriquer ${boards} ${plural(boards, "carte")}`;
      $("[data-boards-hidden]").value = boards;
      $("[data-build-hint]").textContent = can
        ? "Le stock de chaque pièce sera décrémenté, et la fabrication notée dans l'historique."
        : `Impossible tant que ${todo} ${plural(todo, "ligne est", "lignes sont")} à traiter.`;
      const order = $("[data-order-btn]");
      order.href = `${root.dataset.orderUrl}?boards=${boards}`;
      const asm = $("[data-assembly-btn]");
      if (asm) asm.href = `${asm.href.split("?")[0]}?boards=${boards}`;
      order.classList.toggle("is-disabled", !todo);
      // Les lignes non reliées n'ont pas de prix : le montant ne couvre que les pièces connues.
      $("[data-order-lbl]").textContent = !todo ? "Rien à commander"
        : (shortCost > 0 ? `Liste de commande · ${eur(shortCost)}` : "Liste de commande");
    }
    if (Number.isFinite(buildable)) set("[data-kpi-buildable]", buildable);
    renderReserve();
    renderKit();
  }

  /* Nombre de cartes */
  const boardsIn = $("[data-boards]");
  function setBoards(v) {
    boards = Math.max(1, Math.min(999, Math.round(v) || 1));
    boardsIn.value = boards;
    recompute();
  }
  boardsIn.addEventListener("input", () => setBoards(Number(boardsIn.value)));
  $$("[data-boards-step]").forEach((b) => b.addEventListener("click", () => setBoards(boards + Number(b.dataset.boardsStep))));

  /* Filtre des lignes */
  $("[data-bom-filter]")?.addEventListener("click", (e) => {
    const b = e.target.closest("[data-f]"); if (!b) return;
    filter = b.dataset.f;
    $$("[data-bom-filter] [data-f]").forEach((x) => x.classList.toggle("is-on", x === b));
    recompute();
  });

  /* Fabriquer : confirmation explicite */
  $("[data-build-form]")?.addEventListener("submit", (e) => {
    if (!confirm(`Fabriquer ${boards} ${plural(boards, "carte")} et retirer les pièces du stock ?`)) e.preventDefault();
  });

  /* ───────── Réservation ───────── */
  const resBtn = $("[data-reserve-btn]");
  function renderReserve() {
    if (!resBtn) return;
    resBtn.innerHTML = reserved
      ? `<svg class="icon"><use href="#i-check"/></svg> Réservé pour ${root.dataset.boardsPlanned} ${plural(Number(root.dataset.boardsPlanned), "carte")} — libérer`
      : `<svg class="icon"><use href="#i-tag"/></svg> Réserver les pièces pour ${boards} ${plural(boards, "carte")}`;
    resBtn.classList.toggle("is-on", reserved);
  }
  resBtn?.addEventListener("click", async () => {
    const next = !reserved;
    const r = await post(root.dataset.reserveUrl, { reserve: next ? 1 : 0, boards }).catch(() => null);
    if (!r?.ok) return;
    reserved = next;
    if (next) root.dataset.boardsPlanned = boards;
    const kpi = $("[data-kpi-reserved]");
    if (kpi) {
      kpi.textContent = reserved ? root.dataset.boardsPlanned : 0;
      $("[data-kpi-reserved-lbl]").textContent = reserved ? "carte(s) bloquée(s) dans le stock" : "rien de bloqué";
    }
    renderReserve();
  });

  /* ───────── Kit (liste de prélèvement) ───────── */
  const kitKey = `pjd-kit-${pid}`;
  const picked = new Set(store.get(kitKey) || []);
  function renderKit() {
    const items = $$("[data-kit-item]");
    if (!items.length) return;
    items.forEach((cb) => {
      cb.checked = picked.has(cb.dataset.kitItem);
      cb.closest(".pjd-kit__item").classList.toggle("is-done", cb.checked);
      const q = cb.closest(".pjd-kit__item").querySelector("[data-kit-qty]");
      const need = Number(q.dataset.kitQty) * boards, have = Number(q.dataset.kitHave);
      q.textContent = "×" + Math.min(need, have) + (need > have ? ` / ${need}` : "");
      q.classList.toggle("is-short", need > have);
    });
    $("[data-kit-count]").textContent = `${items.filter((c) => c.checked).length} / ${items.length}`;
  }
  $("[data-kit]")?.addEventListener("change", (e) => {
    const cb = e.target.closest("[data-kit-item]"); if (!cb) return;
    if (cb.checked) picked.add(cb.dataset.kitItem); else picked.delete(cb.dataset.kitItem);
    store.set(kitKey, [...picked]);
    renderKit();
  });

  /* ───────── Fichiers : glisser-déposer ───────── */
  const drop = $("[data-pj-drop]");
  if (drop) {
    const input = drop.querySelector("[data-pj-fileinput]");
    ["dragenter", "dragover"].forEach((ev) => drop.addEventListener(ev, (e) => { e.preventDefault(); drop.classList.add("is-drag"); }));
    drop.addEventListener("dragleave", (e) => { if (!drop.contains(e.relatedTarget)) drop.classList.remove("is-drag"); });
    drop.addEventListener("drop", (e) => {
      e.preventDefault(); drop.classList.remove("is-drag");
      if (e.dataTransfer.files.length) { input.files = e.dataTransfer.files; drop.submit(); }
    });
    input.addEventListener("change", () => { if (input.files.length) drop.submit(); });
  }

  initBomWorkbench(root, pid, recompute);
  recompute();
}

/* Ajout / liaison de lignes via le sélecteur de composant, quantités,
   suppression ; la nomenclature est rechargée sans recharger la page. */
function initBomWorkbench(root, pid, onRefresh) {
  const modal = document.querySelector("[data-pk-modal]");
  const region = root.querySelector("[data-bom-region]");
  if (!modal || !region) return;
  const input = modal.querySelector("[data-pk-input]");
  const results = modal.querySelector("[data-pk-results]");
  const title = modal.querySelector("[data-pk-title]");
  const qtyRow = modal.querySelector("[data-pk-addrow]");
  const qtyIn = modal.querySelector("[data-pk-qty]");
  let mode = null, lineId = null, timer = null;

  async function refresh() {
    const j = await fetch(region.dataset.fragmentUrl).then((r) => r.json()).catch(() => null);
    if (!j) { location.reload(); return; }
    region.innerHTML = j.bom;
    onRefresh();
  }
  const hint = (t) => { results.innerHTML = `<p class="pk-hint">${t}</p>`; };
  function open(m, lid, label) {
    mode = m; lineId = lid || null;
    title.textContent = m === "add" ? "Ajouter un composant du stock" : `Relier « ${label || "ligne"} »`;
    qtyRow.hidden = m !== "add";
    modal.hidden = false; input.value = ""; hint("Tape au moins 2 caractères.");
    setTimeout(() => input.focus(), 30);
  }
  const close = () => { modal.hidden = true; };

  async function search(q) {
    if (q.length < 2) return hint("Tape au moins 2 caractères.");
    const j = await fetch(`/api/search?q=${encodeURIComponent(q)}`).then((r) => r.json()).catch(() => null);
    const cs = j?.components || [];
    if (!cs.length) return hint(j ? "Aucun composant trouvé." : "Erreur de recherche.");
    results.innerHTML = cs.map((x) => `<button class="pk-item" type="button" data-cid="${x.id}">
      <span class="pk-item__thumb">${x.image ? `<img src="${esc(x.image)}" alt="">` : `<svg class="icon"><use href="#i-cat-component"/></svg>`}</span>
      <span class="pk-item__main"><span class="pk-item__name">${esc(x.description)}</span>
      <span class="pk-item__meta">${esc(x.ref || "")}${x.package ? " · " + esc(x.package) : ""}</span></span>
      <span class="pk-item__q mono">${x.quantity}</span></button>`).join("");
  }
  input.addEventListener("input", () => { clearTimeout(timer); const q = input.value.trim(); timer = setTimeout(() => search(q), 180); });
  results.addEventListener("click", async (e) => {
    const it = e.target.closest("[data-cid]"); if (!it) return;
    if (mode === "add") await post(`/projects/${pid}/bom/add`, { component_id: it.dataset.cid, quantity: qtyIn.value || 1 });
    else await post(`/projects/${pid}/bom/line/${lineId}/link`, { component_id: it.dataset.cid });
    close(); await refresh();
  });
  modal.querySelector("[data-pk-close]").addEventListener("click", close);
  modal.addEventListener("click", (e) => { if (e.target === modal) close(); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !modal.hidden) close(); });
  root.querySelector("[data-bom-add]")?.addEventListener("click", () => open("add"));

  region.addEventListener("click", async (e) => {
    const tr = e.target.closest("[data-line]"); if (!tr) return;
    const lid = tr.dataset.line;
    const pick = e.target.closest("[data-bom-pick]");
    if (pick) { pick.disabled = true; await post(`/projects/${pid}/bom/line/${lid}/link`, { component_id: pick.dataset.bomPick }); await refresh(); return; }
    if (e.target.closest("[data-bom-relink]")) { open("link", lid, tr.querySelector(".pjd-line__des")?.textContent.trim()); return; }
    if (e.target.closest("[data-bom-del]") && confirm("Supprimer cette ligne de la BOM ?")) {
      await post(`/projects/${pid}/bom/line/${lid}/delete`); await refresh();
    }
  });
  region.addEventListener("input", (e) => { if (e.target.closest("[data-bom-qty]")) onRefresh(); });
  region.addEventListener("change", async (e) => {
    const q = e.target.closest("[data-bom-qty]"); if (!q) return;
    await post(`/projects/${pid}/bom/line/${q.closest("[data-line]").dataset.line}/qty`, { quantity: Math.max(1, Number(q.value) || 1) });
  });
}
