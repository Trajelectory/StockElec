/* Rangement — tous les plateaux dans le DOM, bascule côté client.

   - Lecture / Édition (mémorisé par navigateur) ; en lecture, un clic sur un
     bac ouvre la fiche.
   - Édition : clic sur une case → popup d'assignation ; glisser un bac pour
     le déplacer (case vide) ou l'échanger (case pleine) ; glisser depuis le
     panneau « À ranger » pour ranger un composant.
   - Enregistrement automatique après chaque changement, avec statut visible
     et « Réessayer » en cas d'échec.
   - Recherche multi-plateaux (F3), avec les résultats des autres meubles
     en liste sous le champ ; infobulle, menu contextuel, panneaux de gestion
     des plateaux et des meubles, export PNG.
   - Un meuble par page : changer de meuble recharge la page. Les composants
     rangés dans un autre meuble (data.elsewhere) ne sont pas « à ranger ». */

import { pointerDrag } from "./pointer-drag.js";

const ZOOM_LEVELS = [60, 76, 92, 108, 124, 140, 160, 180];
const ZOOM_BASE = 92;

const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* stockage indisponible */ } },
};

export function initRangement() {
  const payloadEl = document.querySelector("[data-rg-payload]");
  const root = document.querySelector(".rg");
  if (!payloadEl || !root) return;

  const data = JSON.parse(payloadEl.textContent);
  const assignments = data.assignments || {};
  const sizes = data.sizes || {};
  const elsewhere = data.elsewhere || {};        // {compId: {storage_id, storage, icon, label, tray, tray_name, cell}}
  const palette = data.palette || [];
  const byId = new Map(palette.map((c) => [String(c.id), c]));

  const $ = (sel, el = document) => el.querySelector(sel);
  // Étiquettes des bacs : le plateau affiché, au format de face avant (le serveur crée les modèles au premier usage)
  document.addEventListener("click", (e) => {
    const a = e.target.closest("[data-rg-face-labels]"); if (!a) return;
    const id = $(".rg-plateau.is-active")?.dataset.trayId;
    if (id) { e.preventDefault(); const u = new URL(a.href, location.href); u.searchParams.set("tray", id); location.href = u.toString(); }
  });
  const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
  const esc = (s) => { const d = document.createElement("div"); d.textContent = s ?? ""; return d.innerHTML; };
  const compById = (id) => (id == null ? undefined : byId.get(String(id)));
  const trayOf = (cellId) => (String(cellId).match(/^([A-Za-z]+)/) || [])[1] || "";
  const idxOf = (cellId) => parseInt(String(cellId).replace(/^[A-Za-z]+/, ""), 10);
  const plateauEl = (code) => $(`.rg-plateau[data-plateau="${code}"]`);
  const cellEl = (cellId) => $(`.rg-plateau[data-plateau="${trayOf(cellId)}"] .rg-cell[data-cell="${cellId}"]`);
  const sizeOf = (cellId) => { const [w, h] = (sizes[cellId] || "1x1").split("x").map(Number); return { w: w || 1, h: h || 1 }; };
  const shapeOf = ({ w, h }) => (w === 1 && h === 1 ? "sq" : w > h ? "wide" : h > w ? "tall" : "big");
  const compState = (c) => { const q = c.quantity || 0, m = c.min_stock || 0; return q <= 0 ? "out" : (m > 0 && q <= m ? "low" : "ok"); };
  const placedIds = () => new Set([...Object.values(assignments).filter(Boolean).map(String), ...Object.keys(elsewhere)]);
  const placeUrl = (e) => `${data.indexUrl}?storage=${encodeURIComponent(e.storage_id)}&tray=${encodeURIComponent(e.tray)}&hl=${encodeURIComponent(e.cell)}`;

  let activeTray = data.active;
  let editMode = store.get("rg-mode") !== "read";

  /* ───────── Bascule Lecture / Édition ───────── */
  function setMode(edit) {
    editMode = edit;
    store.set("rg-mode", edit ? "edit" : "read");
    $$("[data-rg-mode]").forEach((x) => x.classList.toggle("is-active", (x.dataset.rgMode === "edit") === edit));
    root.classList.toggle("is-read", !edit);
    hideTip();
    document.dispatchEvent(new CustomEvent("rg:mode"));
  }
  $$("[data-rg-mode]").forEach((b) => b.addEventListener("click", () => setMode(b.dataset.rgMode === "edit")));

  /* ───────── Onglets plateaux (bascule sans rechargement) ───────── */
  const tabsEl = $("[data-rg-tabs]");

  function trayStats(code) {
    const tray = plateauEl(code);
    if (!tray) return null;
    return { total: $$(".rg-cell", tray).length, filled: $$(".rg-cell.is-filled", tray).length };
  }
  function updateCtrlStats(code) {
    const st = trayStats(code);
    if (!st) return;
    const grid = $(".rg-grid", plateauEl(code));
    const tab = $(`.rg-tab[data-tray="${code}"]`);
    $("[data-rg-tray-name]").textContent = tab?.querySelector(".rg-tab__name")?.textContent || code;
    $("[data-rg-tray-dims]").textContent = `${grid.dataset.cols} × ${grid.dataset.rows}`;
    $("[data-rg-tray-fill]").textContent = `${st.filled} / ${st.total} cases`;
  }
  function updateTabCount(code) {
    const st = trayStats(code);
    if (!st) return;
    const pct = st.total ? Math.round((st.filled / st.total) * 100) : 0;
    const c = $(`[data-tab-count="${code}"]`); if (c) c.textContent = `${st.filled}/${st.total}`;
    const b = $(`[data-tab-bar="${code}"]`); if (b) b.style.width = pct + "%";
    if (code === activeTray) updateCtrlStats(code);
  }
  function updateHeaderStats() {
    const placed = placedIds();
    const unplaced = palette.filter((c) => !placed.has(String(c.id))).length;
    const p = $("[data-hstat-placed]"); if (p) p.textContent = placed.size;
    const u = $("[data-hstat-unplaced]");
    if (u) { u.textContent = unplaced; u.classList.toggle("rg-hstat--warn", unplaced > 0); }
    const rb = $("[data-rg-ranger]");
    if (rb) { rb.disabled = !unplaced; rb.classList.toggle("btn--ghost", !unplaced); $("[data-rg-ranger-n]", rb).textContent = unplaced || ""; }
    const nr = $("[data-rg5-n-ranger]"); if (nr) nr.textContent = unplaced || "";
  }
  /* Remplissage du meuble affiché, sur sa pastille. */
  function updateFurnStat() {
    const el = $("[data-furn-stat] [data-furn-fill]");
    if (!el) return;
    const all = $$(".rg-plateau").map((p) => trayStats(p.dataset.plateau));
    el.textContent = `${all.reduce((n, s) => n + s.filled, 0)}/${all.reduce((n, s) => n + s.total, 0)}`;
  }
  function refreshCounts(...trays) {
    new Set(trays).forEach(updateTabCount);
    updateFurnStat();
    updateHeaderStats();
    renderTodo();
    updateLowCount();
    renderSum();
    if (findInput?.value) applyFind(findInput.value);
  }

  function switchTab(code, opts = {}) {
    if (!plateauEl(code)) return;
    activeTray = code;
    $$(".rg-plateau").forEach((p) => p.classList.toggle("is-active", p.dataset.plateau === code));
    $$(".rg-tab").forEach((t) => t.classList.toggle("is-active", t.dataset.tray === code));
    updateCtrlStats(code);
    if (fit) applyZoom();
    renderSum();
    const cc = $("[data-rg4-crumb-code]"), cn = $("[data-rg4-crumb-name]");
    if (cc) cc.textContent = code;
    if (cn) cn.textContent = $(`.rg-tab[data-tray="${code}"] .rg-tab__name`)?.textContent || "";
    // L'URL suit l'onglet : un rechargement (taille de bac modifiée…) revient ici.
    const url = new URL(window.location.href);
    url.searchParams.set("tray", code);
    history.replaceState(null, "", url);
    if (!opts.silent && findInput?.value) applyFind(findInput.value);
  }
  tabsEl?.querySelectorAll(".rg-tab").forEach((tab) => tab.addEventListener("click", () => switchTab(tab.dataset.tray)));

  const tabsL = $("[data-rg-tabs-l]"), tabsR = $("[data-rg-tabs-r]");
  function updateTabArrows() {
    if (!tabsEl) return;
    tabsL?.classList.toggle("is-visible", tabsEl.scrollLeft > 4);
    tabsR?.classList.toggle("is-visible", tabsEl.scrollLeft < tabsEl.scrollWidth - tabsEl.clientWidth - 4);
  }
  tabsL?.addEventListener("click", () => tabsEl.scrollBy({ left: -220, behavior: "smooth" }));
  tabsR?.addEventListener("click", () => tabsEl.scrollBy({ left: 220, behavior: "smooth" }));
  tabsEl?.addEventListener("scroll", updateTabArrows);
  window.addEventListener("resize", updateTabArrows);
  updateTabArrows();

  /* ───────── Zoom ───────── */
  const zoomVal = $("[data-rg-zoom-val]");
  let zoomPx = parseInt(store.get("rg-zoom-v3"), 10) || ZOOM_BASE;
  zoomPx = ZOOM_LEVELS.reduce((a, b) => (Math.abs(b - zoomPx) < Math.abs(a - zoomPx) ? b : a));
  const fitBtn = $("[data-rg-fit]");
  let fit = store.get("rg-fit") !== "0";
  function fitSize() {
    const wrap = $("[data-rg-gridwrap]"), grid = $(".rg-plateau.is-active .rg-grid");
    if (!wrap || !grid) return zoomPx;
    const cols = +grid.dataset.cols, rows = +grid.dataset.rows, gap = 7;
    const w = wrap.clientWidth - 28;
    const dock = $("[data-rg4-cmd]");                // la barre de commande flotte sous le tiroir
    const top = wrap.getBoundingClientRect().top + window.scrollY - (window.scrollY > 0 ? 0 : 0);
    const h = window.innerHeight - Math.max(top - window.scrollY, 120) - (dock ? dock.offsetHeight : 0) - 110;
    const cw = (w - gap * (cols - 1)) / cols, ch = (Math.max(h, 240) - gap * (rows - 1)) / rows;
    return Math.round(Math.max(56, Math.min(200, cw, Math.max(ch, 64))));
  }
  function applyZoom() {
    const px = fit ? fitSize() : zoomPx;
    document.documentElement.style.setProperty("--cell", px + "px");
    if (zoomVal) zoomVal.textContent = Math.round((px / ZOOM_BASE) * 100) + " %";
    fitBtn?.classList.toggle("is-active", fit); fitBtn?.setAttribute("aria-pressed", String(fit));
    if (!fit) store.set("rg-zoom-v3", zoomPx);
    store.set("rg-fit", fit ? "1" : "0");
    reliefScale();
  }
  /* En relief, le plateau est réduit pour que son bord avant (le plus large) tienne dans le cadre, quel que soit le zoom. */
  function reliefScale() {
    requestAnimationFrame(() => {
      const wrap = $("[data-rg-gridwrap]"), grid = $(".rg-plateau.is-active .rg-grid");
      if (!wrap || !grid) return;
      // largeur « naturelle » du plateau (sans réduction) : cases + espaces + bordure du plateau
      const cell = parseFloat(getComputedStyle(document.documentElement).getPropertyValue("--cell")) || ZOOM_BASE, cols = +grid.dataset.cols;
      const natural = cols * cell + (cols - 1) * 7 + 34;
      const s = fit ? Math.min(0.9, (wrap.clientWidth - 40) / natural) : 0.9;
      root.classList.toggle("rg4-zoom-manual", !fit);
      root.style.setProperty("--rg4-rs", s.toFixed(3));
    });
  }
  $$("[data-rg-zoom-step]").forEach((b) => b.addEventListener("click", () => {
    if (fit) { fit = false; zoomPx = ZOOM_LEVELS.reduce((a, z) => (Math.abs(z - fitSize()) < Math.abs(a - fitSize()) ? z : a)); }
    const i = ZOOM_LEVELS.indexOf(zoomPx) + Number(b.dataset.rgZoomStep);
    zoomPx = ZOOM_LEVELS[Math.max(0, Math.min(ZOOM_LEVELS.length - 1, i))];
    applyZoom();
  }));
  fitBtn?.addEventListener("click", () => { fit = !fit; applyZoom(); });
  let fitTimer = null;
  window.addEventListener("resize", () => { clearTimeout(fitTimer); fitTimer = setTimeout(() => fit && applyZoom(), 120); });
  applyZoom();

  /* ───────── Enregistrement automatique ───────── */
  const saveState = $("[data-rg-savestate]");
  const retryBtn = $("[data-rg-save]");
  let saveTimer = null, saving = null, dirty = false;

  function setSaveState(state) {
    const labels = { saving: "Enregistrement…", saved: "Enregistré", error: "Échec de l'enregistrement" };
    if (saveState) { saveState.className = "rg-savestate" + (state ? " is-" + state : ""); saveState.textContent = labels[state] || ""; }
    if (retryBtn) retryBtn.hidden = state !== "error";
  }
  function postLayout() {
    return fetch(data.saveUrl, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ storage_id: data.storageId, assignments, sizes }),
    }).then((r) => { if (!r.ok) throw new Error(r.status); });
  }
  function flush() {
    clearTimeout(saveTimer);
    dirty = false;
    setSaveState("saving");
    saving = postLayout()
      .then(() => { if (!dirty) setSaveState("saved"); })
      .catch(() => { dirty = true; setSaveState("error"); })
      .finally(() => { saving = null; });
    return saving;
  }
  function save() {
    dirty = true;
    setSaveState("saving");
    clearTimeout(saveTimer);
    saveTimer = setTimeout(flush, 400);
  }
  function saveAndReload() {
    clearTimeout(saveTimer);
    setSaveState("saving");
    postLayout().then(() => window.location.reload()).catch(() => { dirty = true; setSaveState("error"); });
  }
  retryBtn?.addEventListener("click", flush);
  window.addEventListener("beforeunload", (e) => { if (dirty || saving) { e.preventDefault(); e.returnValue = ""; } });

  /* ───────── Rendu d'une case (mise à jour directe, sans rechargement) ───────── */
  function cellInner(cellId, comp) {
    if (!comp) return `<span class="rg-cell__id mono">${cellId}</span>`;
    const size = sizes[cellId] || "1x1";
    const st = compState(comp);
    const flag = st === "low" ? `<span class="rg-bin__flag rg-bin__flag--low">bas</span>`
      : st === "out" ? `<span class="rg-bin__flag rg-bin__flag--out">rupture</span>` : "";
    const tag = size !== "1x1" ? ` <small>${size.replace("x", "×")}</small>` : "";
    const sub = comp.package ? `<span class="rg-bin__sub mono">${esc(comp.package)}</span>` : "";
    return `<span class="rg-bin__id mono">${cellId}${tag}</span>${flag}` +
      `<span class="rg-bin__body"><span class="rg-bin__ic"><img src="${esc(comp.img)}" alt="" loading="lazy"></span>` +
      `<span class="rg-bin__txt"><span class="rg-bin__val">${esc(comp.description || comp.lcsc || "?")}</span>${sub}</span></span>` +
      `<span class="rg-bin__tab"><span class="rg-bin__ref mono">${esc(comp.lcsc || "")}</span><span class="rg-bin__qty mono">${comp.quantity}</span></span>`;
  }
  function renderCell(cell) {
    const id = cell.dataset.cell;
    const comp = compById(assignments[id]);
    cell.innerHTML = cellInner(id, comp);
    cell.className = `rg-cell rg-cell--${shapeOf(sizeOf(id))}`;
    if (comp) {
      const st = compState(comp);
      cell.classList.add("is-filled");
      if (st !== "ok") cell.classList.add("rg-cell--" + st);
      cell.style.setProperty("--bin", comp.color || "transparent");
      Object.assign(cell.dataset, {
        comp: comp.id, cat: (comp.category_path || "").split(" / ")[0], href: `/component/${comp.id}`,
        name: `${comp.description || ""} ${comp.lcsc || ""} ${comp.mpn || ""} ${comp.package || ""} ${comp.category_path || ""}`.toLowerCase(),
      });
      const img = cell.querySelector("img");
      img.addEventListener("error", () => { img.src = comp.icon_img; }, { once: true });
      cell.setAttribute("aria-label", `Case ${id} : ${comp.description || comp.lcsc}, ${comp.quantity} pièces`);
    } else {
      cell.style.removeProperty("--bin");
      ["comp", "cat", "href", "name"].forEach((k) => delete cell.dataset[k]);
      cell.setAttribute("aria-label", `Case ${id} vide`);
    }
    layerCell(cell);
    if (selCell === id) { cell.classList.add("is-sel"); renderSide(); }
  }
  const renderCells = (...ids) => ids.forEach((id) => { const c = cellEl(id); if (c) renderCell(c); });

  /* Place un composant dans une case en le retirant de toute autre case. */
  function assign(cellId, compId) {
    const touched = [cellId];
    for (const [k, v] of Object.entries(assignments)) {
      if (String(v) === String(compId) && k !== cellId) { delete assignments[k]; touched.push(k); }
    }
    assignments[cellId] = compId;
    delete elsewhere[String(compId)];          // l'enregistrement le retire de l'autre meuble
    return touched;
  }

  /* ───────── Annuler (toast) ───────── */
  const toast = $("[data-rg-toast]");
  let toastTimer = null, undoSnap = null;
  const snapshot = () => ({ a: { ...assignments }, s: { ...sizes } });
  function showToast(msg, snap) {
    undoSnap = snap || null;
    $("[data-rg-toast-msg]", toast).textContent = msg;
    $("[data-rg-toast-undo]", toast).hidden = !undoSnap;
    toast.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toast.hidden = true; undoSnap = null; }, 6000);
  }
  $("[data-rg-toast-undo]")?.addEventListener("click", () => {
    if (!undoSnap) return;
    const snap = undoSnap;
    const changed = new Set([...Object.keys(assignments), ...Object.keys(snap.a)]
      .filter((k) => String(assignments[k] ?? "") !== String(snap.a[k] ?? "")));
    Object.keys(assignments).forEach((k) => delete assignments[k]);
    Object.assign(assignments, snap.a);
    Object.keys(sizes).forEach((k) => delete sizes[k]);
    Object.assign(sizes, snap.s);
    renderCells(...changed);
    refreshCounts(...[...changed].map(trayOf));
    toast.hidden = true; undoSnap = null;
    save();
  });

  /* ───────── Popup de case : ranger / remplacer / retirer / taille ───────── */
  const modal = $("[data-rg-modal]");
  const m = (sel) => modal.querySelector(sel);
  const listEl = m("[data-rg-list]");
  const searchEl = m("[data-rg-search]");
  const catEl = m("[data-rg-cat]");
  const LIST_MAX = 80;
  let curCell = null, scope = "todo", optIds = [], optActive = 0, sizerSize = null;

  const topCat = (c) => (c.category_path || "").split(" / ")[0];
  function gridOf(cellId) {
    const g = $(".rg-grid", plateauEl(trayOf(cellId)));
    return { cols: +g.dataset.cols, rows: +g.dataset.rows };
  }
  // Familles des cases voisines (gauche, droite, dessus, dessous) pour les suggestions.
  function neighborCats(cellId) {
    const { cols, rows } = gridOf(cellId);
    const i = idxOf(cellId) - 1, c = i % cols, r = Math.floor(i / cols), code = trayOf(cellId);
    const cats = new Set();
    [[c - 1, r], [c + 1, r], [c, r - 1], [c, r + 1]].forEach(([x, y]) => {
      if (x < 0 || y < 0 || x >= cols || y >= rows) return;
      const comp = compById(assignments[code + (y * cols + x + 1)]);
      if (comp && topCat(comp)) cats.add(topCat(comp));
    });
    return cats;
  }

  function openAssign(cellId) {
    curCell = cellId; scope = "todo"; sizerSize = null;
    const comp = compById(assignments[cellId]);
    const { cols } = gridOf(cellId);
    const i = idxOf(cellId) - 1;
    const trayName = $(`.rg-tab[data-tray="${trayOf(cellId)}"] .rg-tab__name`)?.textContent || trayOf(cellId);
    const size = sizes[cellId] || "1x1";
    m("[data-rg-code]").textContent = cellId;
    m("[data-rg-title]").textContent = comp ? `Case ${cellId}` : `Ranger dans la case ${cellId}`;
    m("[data-rg-sub]").textContent = `${trayName} · ligne ${Math.floor(i / cols) + 1}, colonne ${i % cols + 1}`
      + (size !== "1x1" ? ` · bac ${size.replace("x", "×")}` : "") + (comp ? "" : " · vide");
    m("[data-rg-size-cur]").textContent = size.replace("x", "×");
    m("[data-rg-sizer]").hidden = true;
    renderCurrent(comp);
    showPicker(!comp);
    modal.hidden = false;
    hideTip();
    if (!comp) setTimeout(() => searchEl.focus(), 30);
    else m("[data-rg-replace]").focus();
  }
  function closeAssign() { if (modal) modal.hidden = true; curCell = null; }

  function renderCurrent(comp) {
    m("[data-rg-cur]").hidden = !comp;
    if (!comp) return;
    const st = compState(comp);
    m("[data-rg-cur-card]").style.setProperty("--bin", comp.color || "");
    const img = m("[data-rg-cur-img]");
    img.onerror = () => { img.onerror = null; img.src = comp.icon_img; };
    img.src = comp.img;
    m("[data-rg-cur-name]").textContent = comp.description || comp.lcsc || "?";
    m("[data-rg-cur-meta]").textContent = [comp.lcsc, comp.package, topCat(comp)].filter(Boolean).join(" · ");
    const qty = m("[data-rg-cur-qty]");
    qty.textContent = comp.quantity;
    qty.style.color = st === "out" ? "var(--danger)" : st === "low" ? "var(--warn)" : "";
    const flag = m("[data-rg-cur-flag]");
    flag.hidden = st === "ok";
    flag.className = "rg-bin__flag rg-bin__flag--" + st;
    flag.textContent = st === "low" ? "bas" : "rupture";
    m("[data-rg-cur-open]").href = `/component/${comp.id}`;
  }

  function showPicker(show) {
    m("[data-rg-pick]").hidden = !show;
    m("[data-rg-keys]").hidden = !show;
    if (!show) return;
    searchEl.value = ""; catEl.value = "";
    setScope("todo");
  }
  function setScope(s) {
    scope = s;
    modal.querySelectorAll("[data-rg-scope]").forEach((b) => b.classList.toggle("is-active", b.dataset.rgScope === s));
    renderAssignList();
  }

  function renderAssignList() {
    const q = searchEl.value.trim().toLowerCase();
    const cat = catEl.value;
    const curId = String(assignments[curCell] ?? "");
    const where = new Map([...Object.entries(elsewhere).map(([id, e]) => [id, e.label]),
      ...Object.entries(assignments).filter(([, v]) => v).map(([k, v]) => [String(v), k])]);
    const todoCount = palette.filter((c) => !where.has(String(c.id))).length;
    m('[data-rg-scope-n="todo"]').textContent = todoCount;
    m('[data-rg-scope-n="all"]').textContent = palette.length;

    let items = palette.filter((c) => String(c.id) !== curId && (scope === "all" || !where.has(String(c.id))));
    if (cat) items = items.filter((c) => topCat(c) === cat);
    if (q) items = items.filter((c) => [c.description, c.lcsc, c.mpn, c.package].some((v) => (v || "").toLowerCase().includes(q)));

    // Sans recherche : les composants de la même famille que les voisins d'abord.
    let suggested = 0, near = [];
    if (!q && !cat) {
      const cats = neighborCats(curCell);
      if (cats.size) {
        const first = items.filter((c) => cats.has(topCat(c)));
        suggested = first.length;
        items = first.concat(items.filter((c) => !cats.has(topCat(c))));
        near = [...cats];
      }
    }
    m("[data-rg-count]").textContent = `${items.length} résultat${items.length > 1 ? "s" : ""}`;
    const shown = items.slice(0, LIST_MAX);
    optIds = shown.map((c) => String(c.id));
    optActive = 0;

    const mark = (text) => {
      const t = esc(text);
      if (!q) return t;
      const i = text.toLowerCase().indexOf(q);
      return i < 0 ? t : esc(text.slice(0, i)) + "<mark>" + esc(text.slice(i, i + q.length)) + "</mark>" + esc(text.slice(i + q.length));
    };
    const row = (c, i) => {
      const st = compState(c), w = where.get(String(c.id));
      return `<button type="button" class="rg-opt${i === 0 ? " is-active" : ""}" role="option" data-id="${c.id}" style="--bin:${esc(c.color || "")}">
        <span class="rg-opt__bar"></span>
        <span class="rg-opt__ic"><img src="${esc(c.img)}" alt="" loading="lazy" data-fallback="${esc(c.icon_img)}"></span>
        <span class="rg-opt__txt"><span class="rg-opt__name">${mark(c.description || c.mpn || c.lcsc || "—")}</span>
          <span class="rg-opt__meta">${[c.lcsc, c.package, topCat(c)].filter(Boolean).map(esc).join(" · ")}</span></span>
        ${w ? `<span class="rg-opt__where" title="Le choisir le déplace ici">déjà en ${esc(w)}</span>` : ""}
        <span class="rg-opt__qty ${st === "ok" ? "" : "is-" + st}">${c.quantity}</span>
        <kbd class="rg-opt__enter" title="Entrée pour ranger">↵</kbd>
      </button>`;
    };
    let html = "";
    shown.forEach((c, i) => {
      if (i === 0 && suggested) html += `<div class="rg-pick__group"><b>Suggestions</b> même famille que les cases voisines (${near.map(esc).join(", ")})</div>`;
      if (suggested && i === suggested) html += `<div class="rg-pick__group"><b>Autres</b></div>`;
      html += row(c, i);
    });
    if (!shown.length) {
      html = `<div class="rg-pick__note">${scope === "todo" && palette.length > todoCount
        ? "Rien à ranger ne correspond — essaie « Tout le stock »." : "Aucun composant ne correspond."}</div>`;
    } else if (items.length > LIST_MAX) {
      html += `<div class="rg-pick__more">… et ${items.length - LIST_MAX} autres — affine la recherche</div>`;
    }
    listEl.innerHTML = html;
    listEl.querySelectorAll("img[data-fallback]").forEach((img) =>
      img.addEventListener("error", () => { img.src = img.dataset.fallback; }, { once: true }));
    listEl.scrollTop = 0;
  }

  function setActiveOpt(i) {
    const opts = listEl.querySelectorAll(".rg-opt");
    if (!opts.length) return;
    optActive = (i + opts.length) % opts.length;
    opts.forEach((o, k) => o.classList.toggle("is-active", k === optActive));
    opts[optActive].scrollIntoView({ block: "nearest" });
  }

  function pick(compId) {
    if (!curCell) return;
    const snap = snapshot();
    const cellId = curCell;
    const from = Object.entries(assignments).find(([k, v]) => String(v) === String(compId) && k !== cellId)?.[0]
      || elsewhere[String(compId)]?.label;
    const touched = assign(cellId, compId);
    closeAssign();
    renderCells(...touched);
    refreshCounts(...touched.map(trayOf));
    save();
    const comp = compById(compId);
    showToast(from ? `${short(comp)} déplacé de ${from} vers ${cellId}` : `${short(comp)} rangé en ${cellId}`, snap);
  }
  function emptyCell(cellId) {
    if (!cellId) return;
    const snap = snapshot();
    delete assignments[cellId];
    closeAssign();
    renderCells(cellId);
    refreshCounts(trayOf(cellId));
    save();
    showToast(`Case ${cellId} vidée`, snap);
  }

  /* Taille du bac : mini-grille depuis le coin de la case, jusqu'à SIZER_MAX cases dans chaque sens
     (et jamais plus que ce qui reste du plateau). */
  const SIZER_MAX = 8;
  function renderSizer() {
    const { cols, rows } = gridOf(curCell);
    const i = idxOf(curCell) - 1, c0 = i % cols, r0 = Math.floor(i / cols);
    const occ = occupancy(trayOf(curCell), cols);
    const [w, h] = sizerSize;
    const ok = fits(curCell, curCell, `${w}x${h}`);
    const gw = Math.max(1, Math.min(SIZER_MAX, cols - c0)), gh = Math.max(1, Math.min(SIZER_MAX, rows - r0));
    const gridEl = m("[data-rg-sizer-grid]");
    gridEl.style.gridTemplateColumns = `repeat(${gw}, var(--sz, 28px))`;
    gridEl.style.gridTemplateRows = `repeat(${gh}, var(--sz, 28px))`;
    gridEl.style.setProperty("--sz", Math.max(gw, gh) > 5 ? "22px" : "28px");
    let html = "";
    for (let y = 0; y < gh; y++) for (let x = 0; x < gw; x++) {
      const out = c0 + x >= cols || r0 + y >= rows;
      const owner = occ.get((r0 + y) * cols + c0 + x);
      const taken = !out && owner && owner !== curCell;
      const cls = ["rg-sizer__cell", x < w && y < h ? "is-sel" : "", taken ? "is-taken" : "", out ? "is-out" : ""].join(" ");
      html += `<button type="button" class="${cls}" data-w="${x + 1}" data-h="${y + 1}" aria-label="${x + 1}×${y + 1}"${out ? " disabled" : ""}></button>`;
    }
    m("[data-rg-sizer-grid]").innerHTML = html;
    m("[data-rg-sizer-val]").textContent = `${w}×${h}`;
    const fit = m("[data-rg-sizer-fit]");
    fit.className = "rg-sizer__fit " + (ok ? "is-ok" : "is-bad");
    fit.textContent = ok ? "Tient ici" : "Ne tient pas : chevauche un bac voisin";
    const apply = m("[data-rg-sizer-apply]");
    apply.disabled = !ok || `${w}x${h}` === (sizes[curCell] || "1x1");
  }
  function toggleSizer(show) {
    const panel = m("[data-rg-sizer]");
    panel.hidden = !show;
    if (!show) return;
    const { w, h } = sizeOf(curCell);
    sizerSize = [w, h];
    renderSizer();
  }

  searchEl.addEventListener("input", renderAssignList);
  catEl.addEventListener("change", renderAssignList);
  modal.querySelectorAll("[data-rg-scope]").forEach((b) => b.addEventListener("click", () => setScope(b.dataset.rgScope)));
  listEl.addEventListener("click", (e) => { const o = e.target.closest(".rg-opt"); if (o) pick(o.dataset.id); });
  modal.addEventListener("keydown", (e) => {
    if (m("[data-rg-pick]").hidden) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); setActiveOpt(optActive + (e.key === "ArrowDown" ? 1 : -1)); }
    else if (e.key === "Enter" && e.target === searchEl && optIds[optActive]) { e.preventDefault(); pick(optIds[optActive]); }
  });
  m("[data-rg-replace]").addEventListener("click", () => { showPicker(true); setTimeout(() => searchEl.focus(), 30); });
  m("[data-rg-empty]").addEventListener("click", () => emptyCell(curCell));
  m("[data-rg-size-toggle]").addEventListener("click", () => toggleSizer(m("[data-rg-sizer]").hidden));
  m("[data-rg-sizer-cancel]").addEventListener("click", () => toggleSizer(false));
  m("[data-rg-sizer-grid]").addEventListener("click", (e) => {
    const b = e.target.closest("[data-w]"); if (!b) return;
    sizerSize = [+b.dataset.w, +b.dataset.h]; renderSizer();
  });
  m("[data-rg-sizer-apply]").addEventListener("click", () => {
    const size = sizerSize.join("x");
    if (!fits(curCell, curCell, size)) return;
    sizes[curCell] = size;
    closeAssign();
    saveAndReload();
  });
  modal.querySelectorAll("[data-rg-close]").forEach((b) => b.addEventListener("click", closeAssign));
  modal.addEventListener("click", (e) => { if (e.target === modal) closeAssign(); });

  /* ───────── Interactions sur les cases (délégation) ───────── */
  const gridwrap = $("[data-rg-gridwrap]");
  gridwrap?.addEventListener("click", (e) => {
    const cell = e.target.closest(".rg-cell[data-cell]");
    if (!cell) return;
    if (editMode) openAssign(cell.dataset.cell);
    else selectCell(cell.dataset.cell);
  });
  gridwrap?.addEventListener("dblclick", (e) => {
    const cell = e.target.closest(".rg-cell.is-filled");
    if (cell && !editMode && cell.dataset.href) window.location.href = cell.dataset.href;
  });
  gridwrap?.addEventListener("contextmenu", (e) => {
    const cell = e.target.closest(".rg-cell[data-cell]");
    if (!cell || !editMode) return;
    e.preventDefault();
    if (!drag?.isDragging()) openCtx(e, cell);
  });
  gridwrap?.addEventListener("mouseover", (e) => {
    const cell = e.target.closest(".rg-cell[data-cell]");
    if (cell && !cell.contains(e.relatedTarget)) showTip(e, cell);
  });
  gridwrap?.addEventListener("mousemove", (e) => moveTip(e));
  gridwrap?.addEventListener("mouseout", (e) => {
    const cell = e.target.closest(".rg-cell[data-cell]");
    if (cell && !cell.contains(e.relatedTarget)) hideTip();
  });

  /* ───────── Infobulle ───────── */
  const tip = $("[data-rg-tip]");
  let tipTimer = null, tipEv = null;
  function showTip(e, cell) {
    if (!tip || !cell.classList.contains("is-filled") || drag?.isDragging()) return;
    const comp = compById(cell.dataset.comp); if (!comp) return;
    tipEv = e; clearTimeout(tipTimer);
    tipTimer = setTimeout(() => {
      tip.querySelector("[data-tip-id]").textContent = `Case ${cell.dataset.cell}`;
      tip.querySelector("[data-tip-name]").textContent = comp.description || comp.lcsc || "?";
      tip.querySelector("[data-tip-lcsc]").textContent = comp.lcsc || "";
      const img = tip.querySelector("[data-tip-img]"); img.onerror = () => { img.onerror = null; img.src = comp.icon_img; }; img.src = comp.img;
      const st = compState(comp);
      const qtyColor = st === "out" ? "var(--danger)" : st === "low" ? "var(--warn)" : "var(--text-2)";
      tip.querySelector("[data-tip-tags]").innerHTML = `<span style="color:${qtyColor};font-weight:600">${comp.quantity} pcs</span>` +
        (comp.package ? `<span>${esc(comp.package)}</span>` : "");
      tip.querySelector("[data-tip-hint]").textContent = editMode
        ? "Glisser pour déplacer · clic droit : actions" : "Clic : détail · double-clic : fiche";
      tip.hidden = false;
      moveTip(tipEv);
    }, 220);
  }
  function moveTip(e) {
    tipEv = e;
    if (!tip || !e || tip.hidden) return;
    const x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 14);
    const y = Math.min(e.clientY + 14, window.innerHeight - tip.offsetHeight - 14);
    tip.style.left = x + "px"; tip.style.top = y + "px";
  }
  function hideTip() { clearTimeout(tipTimer); if (tip) tip.hidden = true; }

  /* ───────── Menu contextuel ───────── */
  const ctx = $("[data-rg-ctx]");
  let ctxCell = null;
  function openCtx(e, cell) {
    hideTip(); ctxCell = cell;
    ctx.querySelector("[data-ctx-lbl]").textContent = `Case ${cell.dataset.cell}`;
    const filled = cell.classList.contains("is-filled");
    ctx.querySelector("[data-ctx-open]").hidden = !filled;
    const clearBtn = ctx.querySelector("[data-ctx-clear]"); clearBtn.disabled = !filled; clearBtn.style.opacity = filled ? "1" : ".35";
    ctx.hidden = false;
    ctx.style.left = Math.min(e.clientX, window.innerWidth - ctx.offsetWidth - 8) + "px";
    ctx.style.top = Math.min(e.clientY, window.innerHeight - ctx.offsetHeight - 8) + "px";
  }
  function closeCtx() { if (ctx) ctx.hidden = true; ctxCell = null; }
  ctx?.querySelector("[data-ctx-open]")?.addEventListener("click", () => { const c = ctxCell; closeCtx(); if (c?.dataset.href) window.location.href = c.dataset.href; });
  ctx?.querySelector("[data-ctx-locate]")?.addEventListener("click", () => { const c = ctxCell; closeCtx(); if (c) document.dispatchEvent(new CustomEvent("rg:locate", { detail: { cell: c.dataset.cell } })); });
  ctx?.querySelector("[data-ctx-assign]")?.addEventListener("click", () => { const c = ctxCell; closeCtx(); if (c) openAssign(c.dataset.cell); });
  ctx?.querySelector("[data-ctx-clear]")?.addEventListener("click", () => { const c = ctxCell; closeCtx(); if (c?.classList.contains("is-filled")) emptyCell(c.dataset.cell); });
  document.addEventListener("mousedown", (e) => { if (ctx && !ctx.contains(e.target)) closeCtx(); });

  /* ───────── Panneau « À ranger » ───────── */
  const todo = $("[data-rg-todo]");
  const todoList = $("[data-rg-todo-list]");
  const todoFilter = $("[data-rg-todo-filter]");
  const TODO_MAX = 150;

  /* Valeur d'un passif (« 4,7kΩ », « 100nF », « 10 µH ») pour ranger dans l'ordre croissant. */
  const SI = { p: 1e-12, n: 1e-9, u: 1e-6, "µ": 1e-6, "μ": 1e-6, m: 1e-3, k: 1e3, K: 1e3, M: 1e6, G: 1e9 };
  function valueOf(c) {
    const m = String(c.description || "").replace(",", ".").match(/(\d+(?:\.\d+)?)\s*([pnuµμmkKMG]?)\s*(Ω|ohm|R|F|H)?/);
    if (!m || (!m[2] && !m[3])) return Infinity;
    return parseFloat(m[1]) * (SI[m[2]] || 1);
  }
  const todoCat = $("[data-rg-todo-cat]"), todoHere = $("[data-rg-todo-here]");
  function fillTodoCats(all) {
    if (!todoCat) return;
    const cur = todoCat.value, count = new Map();
    all.forEach((c) => {
      const parts = (c.category_path || "Sans catégorie").split(" / ");
      parts.forEach((_, i) => { const k = parts.slice(0, i + 1).join(" / "); count.set(k, (count.get(k) || 0) + 1); });
    });
    if (cur && !count.has(cur)) count.set(cur, 0);        // catégorie finie : on la garde affichée (0)
    const keys = [...count.keys()].sort((a, b) => a.localeCompare(b, "fr"));
    todoCat.innerHTML = `<option value="">Toutes les catégories (${all.length})</option>` + keys.map((k) => {
      const d = k.split(" / ").length - 1;
      return `<option value="${esc(k)}">${"\u00a0\u00a0".repeat(d)}${esc(k.split(" / ").pop())} (${count.get(k)})</option>`;
    }).join("");
    todoCat.value = cur;
  }
  function renderTodo() {
    if (!todo) return;
    const placed = placedIds();
    const all = palette.filter((c) => !placed.has(String(c.id)));
    fillTodoCats(all);
    const q = (todoFilter?.value || "").trim().toLowerCase();
    const cat = todoCat?.value || "";
    const items = all.filter((c) => (!cat || (c.category_path || "Sans catégorie") === cat || (c.category_path || "").startsWith(cat + " / "))
      && (!q || [c.description, c.lcsc, c.mpn, c.package, c.category_path].some((v) => (v || "").toLowerCase().includes(q))))
      // par catégorie, puis par valeur croissante : 10 Ω, 22 Ω… 1 kΩ, 4,7 kΩ (ils se rangent côte à côte, dans l'ordre)
      .sort((a, b) => (a.category_path || "").localeCompare(b.category_path || "", "fr") || (a.package || "").localeCompare(b.package || "")
        || valueOf(a) - valueOf(b) || (a.description || "").localeCompare(b.description || "", "fr"));
    $("[data-rg-todo-count]").textContent = all.length;
    todo.classList.toggle("is-done", all.length === 0);
    $("[data-rg-todo-done]").hidden = all.length > 0;
    todoFilter.closest(".rg-find").hidden = all.length === 0;
    todoList.hidden = all.length === 0;
    todoList.innerHTML = items.slice(0, TODO_MAX).map((c) => {
      const st = compState(c);
      const meta = [c.lcsc, c.package].filter(Boolean).map(esc).join(" · ");
      return `<div class="rg-todo__item" data-todo="${c.id}" style="--bin:${esc(c.color || "")}" title="${esc(c.description || "")}">
        <span class="rg-todo__grip" aria-hidden="true">⋮⋮</span><span class="rg-todo__bar"></span>
        <span class="rg-todo__txt"><span class="rg-todo__name">${esc(c.description || c.mpn || c.lcsc || "—")}</span>
        <span class="rg-todo__meta">${meta}</span></span>
        <span class="rg-todo__qty ${st === "ok" ? "" : "is-" + st}">${c.quantity}</span></div>`;
    }).join("")
      + (items.length > TODO_MAX ? `<div class="rg-todo__more">… et ${items.length - TODO_MAX} autres — filtre pour affiner</div>` : "")
      + (all.length && !items.length ? `<div class="rg-todo__empty">Aucun résultat</div>` : "");
  }
  todoFilter?.addEventListener("input", renderTodo);
  todoCat?.addEventListener("change", () => { if (propose) endPropose(); renderTodo(); });
  if (todoHere) { todoHere.checked = store.get("rg-todo-here") === "1"; todoHere.addEventListener("change", () => store.set("rg-todo-here", todoHere.checked ? "1" : "")); }
  todoList?.addEventListener("click", (e) => {
    const it = e.target.closest("[data-todo]");
    if (it && !drag?.isDragging()) startPropose(it.dataset.todo, false);
  });

  const todoToggle = $("[data-rg-todo-toggle]");
  function setTodoCollapsed(c) {
    todo?.classList.toggle("is-collapsed", c);
    todoToggle?.setAttribute("aria-expanded", String(!c));
    todoToggle?.setAttribute("aria-label", c ? "Déplier le panneau" : "Replier le panneau");
    store.set("rg-todo-collapsed", c ? "1" : "");
  }
  todoToggle?.addEventListener("click", () => setTodoCollapsed(!todo.classList.contains("is-collapsed")));
  setTodoCollapsed(store.get("rg-todo-collapsed") === "1");

  /* ───────── Glisser-déposer ───────── */

  // Cases du plateau couvertes par chaque ancre (bac multi-unités ou case pleine).
  function occupancy(code, cols) {
    const occ = new Map();
    for (const id of new Set([...Object.keys(assignments), ...Object.keys(sizes)])) {
      if (trayOf(id) !== code) continue;
      const { w, h } = sizeOf(id);
      if (!assignments[id] && w === 1 && h === 1) continue;
      const i = idxOf(id) - 1, c0 = i % cols, r0 = Math.floor(i / cols);
      for (let r = r0; r < r0 + h; r++) for (let c = c0; c < c0 + w; c++) occ.set(r * cols + c, id);
    }
    return occ;
  }
  // Le bac `fromId` (sa taille, ou `size`) tient-il en `toId` ?
  function fits(fromId, toId, size) {
    const code = trayOf(toId);
    const grid = $(".rg-grid", plateauEl(code));
    const cols = +grid.dataset.cols, rows = +grid.dataset.rows;
    const [w, h] = (size || sizes[fromId] || "1x1").split("x").map(Number);
    const i = idxOf(toId) - 1, c0 = i % cols, r0 = Math.floor(i / cols);
    if (c0 + w > cols || r0 + h > rows) return false;
    const occ = occupancy(code, cols);
    for (let r = r0; r < r0 + h; r++) for (let c = c0; c < c0 + w; c++) {
      const owner = occ.get(r * cols + c);
      if (owner && owner !== fromId && owner !== toId) return false;
    }
    return true;
  }

  /* Que se passe-t-il si on lâche `payload` sur `cell` ?
     → null (rien), { ok:false, label } (impossible) ou { ok:true, label, run() }. */
  function planDrop(payload, cell) {
    if (!cell) return null;
    const to = cell.dataset.cell;
    const target = compById(assignments[to]);

    if (payload.kind === "todo") {
      const comp = compById(payload.compId);
      return {
        ok: true, label: target ? "Remplacer" : "Ranger ici",
        run() {
          const touched = assign(to, comp.id);
          return { touched, msg: target ? `${short(comp)} rangé en ${to} · ${short(target)} remis à ranger` : `${short(comp)} rangé en ${to}` };
        },
      };
    }

    const from = payload.cellId;
    if (from === to) return null;
    const moving = compById(assignments[from]);
    if (target) {
      const sameSize = (sizes[from] || "1x1") === (sizes[to] || "1x1");
      return {
        ok: true, label: sameSize ? "Échanger" : "Échanger le contenu",
        run() {
          assignments[to] = moving.id; assignments[from] = target.id;
          return { touched: [from, to], msg: `${from} ⇄ ${to}` };
        },
      };
    }
    const sFrom = sizes[from] || "1x1", sTo = sizes[to] || "1x1";
    if (sFrom === "1x1" && sTo === "1x1") {
      return {
        ok: true, label: "Déplacer ici",
        run() {
          assignments[to] = moving.id; delete assignments[from];
          return { touched: [from, to], msg: `${short(moving)} déplacé en ${to}` };
        },
      };
    }
    // Bac multi-unités : il garde sa taille, il faut la place à l'arrivée.
    if (!fits(from, to)) return { ok: false, label: "Pas la place" };
    return {
      ok: true, label: "Déplacer ici",
      run() {
        assignments[to] = moving.id; delete assignments[from];
        sizes[to] = sFrom; sizes[from] = "1x1";
        return { reload: true };
      },
    };
  }
  const short = (c) => { const s = c.description || c.lcsc || "Composant"; return s.length > 32 ? s.slice(0, 31) + "…" : s; };

  let dropCell = null, tabHover = null, tabTimer = null;
  function clearDropMarks() {
    if (dropCell) { dropCell.classList.remove("is-drop-ok", "is-drop-bad"); delete dropCell.dataset.dropLabel; dropCell = null; }
    if (tabHover) { tabHover.classList.remove("is-drop-hover"); tabHover = null; }
    clearTimeout(tabTimer);
  }

  // Pas de glisser natif des images : il interromprait le glisser maison.
  root.addEventListener("dragstart", (e) => { if (e.target.closest(".rg-cell, .rg-todo__item")) e.preventDefault(); });

  const drag = pointerDrag(root, {
    handle: ".rg-plateau.is-active .rg-cell.is-filled, .rg-todo__item",
    target: ".rg-plateau.is-active .rg-cell, .rg-tab",
    scroller: gridwrap,
    start(el) {
      if (!editMode) return null;
      hideTip(); closeCtx();
      el.classList.add("is-drag-src");
      return el.dataset.todo
        ? { kind: "todo", compId: el.dataset.todo, el }
        : { kind: "cell", cellId: el.dataset.cell, compId: el.dataset.comp, el };
    },
    ghost(p) {
      const c = compById(p.compId);
      const g = document.createElement("div");
      g.className = "rg-ghost";
      g.style.setProperty("--bin", c.color || "");
      g.innerHTML = `<span class="rg-ghost__bar"></span><span class="rg-ghost__txt">
        <span class="rg-ghost__name">${esc(c.description || c.lcsc || "?")}</span>
        <span class="rg-ghost__meta">${esc([c.lcsc, c.quantity + " pcs"].filter(Boolean).join(" · "))}</span></span>`;
      return g;
    },
    over(target, p) {
      clearDropMarks();
      if (!target) return;
      if (target.classList.contains("rg-tab")) {
        if (target.dataset.tray === activeTray) return;
        tabHover = target; target.classList.add("is-drop-hover");
        tabTimer = setTimeout(() => switchTab(target.dataset.tray, { silent: true }), 450);
        return;
      }
      const plan = planDrop(p, target);
      if (!plan) return;
      dropCell = target;
      target.classList.add(plan.ok ? "is-drop-ok" : "is-drop-bad");
      target.dataset.dropLabel = plan.label;
    },
    drop(target, p) {
      if (!target || target.classList.contains("rg-tab")) return;
      const plan = planDrop(p, target);
      if (!plan?.ok) return;
      const snap = snapshot();
      const res = plan.run();
      if (res.reload) { saveAndReload(); return; }
      renderCells(...res.touched);
      refreshCounts(...res.touched.map(trayOf));
      save();
      showToast(res.msg, snap);
    },
    end(p) { clearDropMarks(); p.el.classList.remove("is-drag-src"); },
  });

  /* ───────── Recherche multi-plateaux ───────── */
  const findInput = $("[data-rg-find]");
  const findClear = $("[data-rg-find-clear]");
  const findNav = $("[data-rg-find-nav]");
  const findStatus = $("[data-rg-find-status]");
  const findOther = $("[data-rg-find-other]");
  let matches = [], matchIdx = 0;

  /* Résultats dans les autres meubles : liste sous le champ, pastille sur chaque meuble. */
  function findElsewhere(lq) {
    const hits = lq ? Object.entries(elsewhere).map(([id, e]) => ({ e, c: compById(id) }))
      .filter(({ c }) => c && [c.description, c.lcsc, c.mpn, c.category_path].some((v) => (v || "").toLowerCase().includes(lq))) : [];
    const per = new Map();
    hits.forEach(({ e }) => per.set(e.storage_id, (per.get(e.storage_id) || 0) + 1));
    $$("[data-furn-dot]").forEach((d) => { const n = per.get(d.dataset.furnDot); d.textContent = n || ""; d.classList.toggle("is-visible", !!n); });
    const sum = $("[data-furn-sum-dot]");
    if (sum) { sum.textContent = hits.length || ""; sum.hidden = !hits.length; sum.title = hits.length ? `${hits.length} résultat(s) dans d'autres meubles` : ""; }
    if (!findOther) return hits.length;
    findOther.hidden = !hits.length;
    findOther.innerHTML = `<div class="rg-other__head">Dans les autres meubles</div>` + hits.slice(0, 8).map(({ e, c }) =>
      `<a class="rg-other__row" href="${esc(placeUrl(e))}"><span class="rg-other__name"><b>${esc(c.description || c.mpn || c.lcsc || "—")}</b>${c.package ? ` · ${esc(c.package)}` : ""}</span>
        <span class="rg-other__where"><span class="mono">${esc(e.label)}</span> <small>${esc(e.icon)} ${esc(e.storage)}${e.tray_name ? ` › ${esc(e.tray_name)}` : ""}</small></span></a>`).join("")
      + (hits.length > 8 ? `<div class="rg-other__more">… et ${hits.length - 8} autres</div>` : "");
    return hits.length;
  }

  function applyFind(q) {
    const lq = q.trim().toLowerCase();
    findClear.hidden = !lq;
    const others = findElsewhere(lq);
    if (!lq) {
      $$(".rg-cell").forEach((c) => c.classList.remove("is-dim", "is-hit", "is-hit-current"));
      $$("[data-tab-dot]").forEach((d) => d.classList.remove("is-visible"));
      findNav.hidden = true; findStatus.textContent = ""; matches = [];
      findCount(0, 0); onFindLeds([]); renderChips(0); return;
    }
    if (lowOn) setLow(false, true);
    const hits = [];
    $$(".rg-cell").forEach((cell) => {
      const filled = cell.classList.contains("is-filled");
      const hit = filled && (cell.dataset.name || "").includes(lq);
      cell.classList.toggle("is-hit", hit);
      cell.classList.toggle("is-dim", !hit);
      cell.classList.remove("is-hit-current");
      if (hit) hits.push(cell);
    });
    const trays = new Set(hits.map((c) => c.dataset.tray));
    $$("[data-tab-dot]").forEach((d) => d.classList.toggle("is-visible", trays.has(d.dataset.tabDot) && d.dataset.tabDot !== activeTray));
    matches = hits;
    matchIdx = Math.max(0, matches.findIndex((c) => c.dataset.tray === activeTray));
    highlightCurrent();
    findStatus.textContent = matches.length ? `${matchIdx + 1}/${matches.length}` : others ? "ailleurs" : "Aucun résultat";
    findStatus.style.color = matches.length || others ? "var(--accent)" : "var(--danger)";
    findNav.hidden = false;
    findCount(matches.length, others, trays.size);
    onFindLeds(matches);
    renderChips(others);
  }
  function highlightCurrent() {
    $$(".is-hit-current").forEach((c) => c.classList.remove("is-hit-current"));
    matches[matchIdx]?.classList.add("is-hit-current");
  }
  function nextMatch(dir) {
    if (!matches.length) return;
    matchIdx = (matchIdx + dir + matches.length) % matches.length;
    const cell = matches[matchIdx];
    if (cell.dataset.tray !== activeTray) switchTab(cell.dataset.tray, { silent: true });
    highlightCurrent();
    findStatus.textContent = `${matchIdx + 1}/${matches.length}`;
    setTimeout(() => cell.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" }), 80);
  }
  findInput?.addEventListener("input", () => applyFind(findInput.value));
  findInput?.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && matches.length) { e.preventDefault(); chooseMatch(matches[matchIdx]); }
    else if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); nextMatch(e.key === "ArrowDown" ? 1 : -1); renderChips(); }
  });
  findClear?.addEventListener("click", () => { findInput.value = ""; findInput.focus(); applyFind(""); });
  $("[data-rg-find-prev]")?.addEventListener("click", () => nextMatch(-1));
  $("[data-rg-find-next]")?.addEventListener("click", () => nextMatch(1));

  document.addEventListener("keydown", (e) => {
    const typing = ["INPUT", "TEXTAREA", "SELECT"].includes(document.activeElement?.tagName);
    if (e.key === "Escape") {
      closeAssign(); closeCtx(); closeManage(); closeFurn();
      if (findInput?.value) { findInput.value = ""; applyFind(""); }
      if (lowOn) setLow(false); if (propose) endPropose(); if (selCell && !typing) selectCell(null);
    }
    if (propose && e.key === "Enter" && !typing && modal.hidden) { e.preventDefault(); proposeAccept(); }
    if ((e.ctrlKey && e.key === "f") || (e.key === "/" && !typing)) { e.preventDefault(); findInput?.focus(); findInput?.select(); }
    if ((e.ctrlKey || e.metaKey) && e.key === "s") { e.preventDefault(); flush(); }
    if (e.key === "F3") { e.preventDefault(); nextMatch(e.shiftKey ? -1 : 1); }
  });

  /* ───────── Vider le plateau actif ───────── */
  $("[data-rg-clear]")?.addEventListener("click", () => {
    if (!activeTray || !confirm(`Vider le plateau ${activeTray} ?`)) return;
    const keys = Object.keys(assignments).filter((k) => trayOf(k) === activeTray);
    const hadSizes = Object.keys(sizes).some((k) => trayOf(k) === activeTray && sizes[k] !== "1x1");
    keys.forEach((k) => { delete assignments[k]; });
    Object.keys(sizes).filter((k) => trayOf(k) === activeTray).forEach((k) => { sizes[k] = "1x1"; });
    if (hadSizes) { saveAndReload(); return; }
    renderCells(...keys);
    refreshCounts(activeTray);
    flush();
  });

  /* ───────── Panneau « Gérer les plateaux » ───────── */
  const mOverlay = $("[data-rg-manage-overlay]");
  const mPanel = $("[data-rg-manage-panel]");
  const mList = $("[data-rg-manage-list]");
  function openManage() { mOverlay.hidden = false; mPanel.hidden = false; }
  function closeManage() { if (mOverlay) { mOverlay.hidden = true; mPanel.hidden = true; } }
  $$("[data-rg-manage]").forEach((b) => b.addEventListener("click", openManage));
  $("[data-rg-manage-close]")?.addEventListener("click", closeManage);
  mOverlay?.addEventListener("click", closeManage);

  function wireRow(row) {
    const total = () => {
      const v = (k) => parseInt(row.querySelector(`[data-f="${k}"]`).value, 10) || 0;
      row.querySelector("[data-tray-total]").textContent = `= ${v("cols") * v("rows")} cases`;
    };
    row.querySelectorAll("[data-step]").forEach((btn) => btn.addEventListener("click", (e) => {
      e.preventDefault();                       // dans un <label> : ne pas refocaliser le champ
      const input = btn.parentElement.querySelector("input[type=number]");
      input.value = Math.min(30, Math.max(1, (parseInt(input.value, 10) || 1) + parseInt(btn.dataset.step, 10)));
      total();
    }));
    row.querySelectorAll("input[type=number]").forEach((i) => i.addEventListener("input", total));
    row.querySelector("[data-tray-remove]")?.addEventListener("click", () => { row.dataset.removed = "1"; row.hidden = true; });
  }
  mList?.querySelectorAll("[data-tray-row]").forEach(wireRow);

  $("[data-rg-manage-add]")?.addEventListener("click", () => {
    const row = document.createElement("div");
    row.className = "rg-tray"; row.dataset.trayRow = "";
    const used = new Set([...mList.querySelectorAll("[data-f=code]")].map((i) => i.value.toUpperCase()));
    const next = "ABCDEFGHIJKLMNOPQRSTUVWXYZ".split("").find((c) => !used.has(c)) || "";
    const step = (k, v, what) => `<label class="rg-dim"><span>${what}</span><span class="rg-stepper"><button type="button" data-step="-1" aria-label="Moins">−</button><input type="number" value="${v}" min="1" max="30" data-f="${k}"><button type="button" data-step="1" aria-label="Plus">+</button></span></label>`;
    row.innerHTML = `
      <div class="rg-panel__row">
        <input type="text" class="rg-panel__code mono" placeholder="X" value="${next}" maxlength="4" data-f="code" title="Code du plateau (lettres)">
        <input type="text" class="rg-panel__name" placeholder="Nom (ex. Tiroir 5)" data-f="name">
        <input type="color" class="rg-panel__color" value="#3a3f47" data-f="color" title="Couleur de la plaque">
        <button class="iconbtn rg-panel__del" type="button" data-tray-remove title="Supprimer"><svg class="icon"><use href="#i-trash"/></svg></button>
      </div>
      <div class="rg-tray__dims">${step("cols", 10, "Colonnes")}<span class="rg-tray__x">×</span>${step("rows", 5, "Lignes")}<span class="rg-tray__total mono" data-tray-total>= 50 cases</span></div>`;
    mList.appendChild(row); wireRow(row); row.querySelector("[data-f=name]").focus();
  });

  $("[data-rg-manage-apply]")?.addEventListener("click", () => {
    const trays = [], deleted = [];
    for (const row of mList.querySelectorAll("[data-tray-row]")) {
      if (row.dataset.removed === "1") { if (row.dataset.trayId) deleted.push(row.dataset.trayId); continue; }
      const f = (k) => row.querySelector(`[data-f="${k}"]`).value;
      trays.push({ tray_id: row.dataset.trayId || null, code: f("code"), name: f("name"), cols: f("cols"), rows: f("rows"), color: f("color") });
    }
    const btn = $("[data-rg-manage-apply]"); btn.disabled = true;
    fetch(data.applyUrl, { method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ storage_id: data.storageId, trays, deleted }) })
      .then((r) => r.json()).then((j) => {
        if (j.ok !== false) window.location.reload();
        else { alert(j.error || "Erreur"); btn.disabled = false; }
      }).catch(() => { alert("Erreur réseau."); btn.disabled = false; });
  });

  /* ───────── Panneau « Gérer les meubles » ───────── */
  const fOverlay = $("[data-rg-furn-overlay]");
  const fPanel = $("[data-rg-furn-panel]");
  const fList = $("[data-rg-furn-list]");
  const fErr = $("[data-rg-furn-err]");
  const openFurn = () => { fOverlay.hidden = false; fPanel.hidden = false; document.dispatchEvent(new CustomEvent("rg:furn-open")); };
  const closeFurn = () => { if (fOverlay) { fOverlay.hidden = true; fPanel.hidden = true; } };
  $("[data-rg-furn-manage]")?.addEventListener("click", openFurn);
  $("[data-rg-furn-close]")?.addEventListener("click", closeFurn);
  fOverlay?.addEventListener("click", closeFurn);
  const wireFurn = (row) => row.querySelector("[data-furn-remove]").addEventListener("click", () => {
    if (row.dataset.furnId && !confirm("Supprimer ce meuble et tous ses plateaux ? Ses composants repasseront « à ranger ».")) return;
    row.dataset.removed = "1"; row.hidden = true;
  });
  fList?.querySelectorAll("[data-furn-row]").forEach(wireFurn);
  $("[data-rg-furn-add]")?.addEventListener("click", () => {
    const row = document.createElement("div");
    row.className = "rg-panel__row rg-panel__row--furn"; row.dataset.furnRow = "";
    row.innerHTML = `<select class="rg-panel__icon" data-f="icon" aria-label="Icône">${data.icons.map((i, k) => `<option ${k === 1 ? "selected" : ""}>${i}</option>`).join("")}</select>
      <input type="text" class="rg-panel__name" placeholder="Nom (ex. Mallette CMS)" maxlength="40" data-f="name">
      <input type="text" class="rg-panel__code mono" placeholder="PRÉ" maxlength="4" data-f="prefix" title="Préfixe des cases (lettres ou chiffres, 4 au plus)">
      <span class="sub mono">nouveau</span>
      <button class="iconbtn rg-panel__del" type="button" data-furn-remove title="Supprimer"><svg class="icon"><use href="#i-trash"/></svg></button>
      <span class="rg-panel__led" title="LED du meuble">💡</span>
      <input type="text" class="rg-panel__ip mono" placeholder="💡 IP de l'ESP32 pour les LED (facultatif)" maxlength="80" data-f="led_ip" autocomplete="off" spellcheck="false">
      <span class="rg-panel__ledinfo" data-furn-led></span>`;
    fList.appendChild(row); wireFurn(row); row.querySelector("[data-f=name]").focus();
    document.dispatchEvent(new CustomEvent("rg:furn-row", { detail: { row } }));
  });
  $("[data-rg-furn-apply]")?.addEventListener("click", () => {
    const storages = [], deleted = [];
    for (const row of fList.querySelectorAll("[data-furn-row]")) {
      if (row.dataset.removed === "1") { if (row.dataset.furnId) deleted.push(row.dataset.furnId); continue; }
      const f = (k) => row.querySelector(`[data-f="${k}"]`).value;
      storages.push({ id: row.dataset.furnId || null, icon: f("icon"), name: f("name"), prefix: f("prefix"), led_ip: f("led_ip") });
    }
    const btn = $("[data-rg-furn-apply]"); btn.disabled = true; fErr.textContent = "";
    fetch(data.storagesUrl, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ storages, deleted }) })
      .then((r) => r.json()).then((j) => {
        if (j.ok) window.location.href = deleted.includes(String(data.storageId)) ? data.indexUrl : window.location.href;
        else { fErr.textContent = j.error || "Erreur"; btn.disabled = false; }
      }).catch(() => { fErr.textContent = "Erreur réseau."; btn.disabled = false; });
  });

  /* ───────── Export PNG ───────── */
  $("[data-rg-export]")?.addEventListener("click", () => exportPng(plateauEl(activeTray), activeTray));


  /* ═════════ v3 : calques, détail à droite, recherche en direct, stocks bas, case proposée ═════════ */
  const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
    .then((r) => r.json());
  const trayIdOf = (code) => plateauEl(code)?.dataset.trayId;
  const target = (cell) => [Number(trayIdOf(cell.dataset.tray)), idxOf(cell.dataset.cell)];
  const leds = (body) => (data.ledOn ? post("/leds/montrer", body).catch(() => null) : Promise.resolve(null));

  /* ── Calques : ce que racontent les couleurs des bacs ── */
  const usage = data.usage || {};
  const projects = new Map((data.projects || []).map((p) => [String(p.id), new Set(p.comps.map(String))]));
  const usageMax = Math.max(1, ...Object.values(usage));
  let layer = store.get("rg-layer") || "cat", projId = "";
  const heat = (t) => `color-mix(in oklab, #ff5a36 ${Math.round(t * 100)}%, #3a4250)`;
  function layerColor(comp) {
    if (layer === "stock") {
      const st = compState(comp);
      if (st === "out") return "var(--danger)";
      if (st === "low") return "var(--warn)";
      return (comp.min_stock && comp.quantity < comp.min_stock * 3) ? "#c7d93b" : "var(--ok, #3ddc84)";
    }
    if (layer === "usage") {
      const n = usage[String(comp.id)] || 0;
      return n ? heat(0.25 + 0.75 * Math.sqrt(n / usageMax)) : "#3a4250";
    }
    if (layer === "projet") return projId && projects.get(projId)?.has(String(comp.id)) ? "var(--accent)" : "#3a4250";
    return comp.color || "transparent";
  }
  function layerCell(cell) {
    const comp = compById(assignments[cell.dataset.cell]);
    cell.classList.remove("is-layer-off");
    if (!comp) return;
    cell.style.setProperty("--bin", layerColor(comp));
    const off = (layer === "projet" && projId && !projects.get(projId)?.has(String(comp.id)))
      || (layer === "usage" && !usage[String(comp.id)]);
    cell.classList.toggle("is-layer-off", off);
  }
  const legendCat = $("[data-rg-legend-cat]"), legendAlt = $("[data-rg-legend-alt]"), legendTitle = $("[data-rg-legend-title]");
  const LEGENDS = {
    stock: ["Couleurs = stock", [["var(--ok, #3ddc84)", "Confortable"], ["#c7d93b", "À surveiller"], ["var(--warn)", "Sous le seuil"], ["var(--danger)", "Rupture"]]],
    usage: ["Couleurs = utilisation (12 mois)", [[heat(1), "Sort très souvent"], [heat(.5), "De temps en temps"], ["#3a4250", "Jamais"]]],
    projet: ["Couleurs = projet", [["var(--accent)", "Dans le projet"], ["#3a4250", "Hors projet"]]],
  };
  function setLayer(l) {
    layer = l; store.set("rg-layer", l);
    $$("[data-rg-layer]").forEach((b) => b.classList.toggle("is-active", b.dataset.rgLayer === l));
    const sel = $("[data-rg-proj]"); if (sel) sel.hidden = l !== "projet";
    const legendBox = $("[data-rg-legend]");
    if (legendBox) legendBox.hidden = l === "cat";      // les catégories sont déjà dans le résumé du tiroir, à droite
    if (legendCat) {
      legendCat.hidden = l !== "cat"; legendAlt.hidden = l === "cat";
      legendTitle.textContent = l === "cat" ? "Couleurs = catégories" : LEGENDS[l][0];
      if (l !== "cat") legendAlt.innerHTML = LEGENDS[l][1].map(([c, t]) => `<span><i style="background:${c}"></i>${t}</span>`).join("");
    }
    $$(".rg-cell").forEach(layerCell);
    if (l === "projet" && !projId) $("[data-rg-proj]")?.focus();
  }
  $$("[data-rg-layer]").forEach((b) => b.addEventListener("click", () => setLayer(b.dataset.rgLayer)));
  $("[data-rg-proj]")?.addEventListener("change", (e) => {
    projId = e.target.value;
    $$(".rg-cell").forEach(layerCell);
    // les tiroirs qui contiennent des pièces du projet portent un point
    const trays = new Set($$(".rg-cell.is-filled:not(.is-layer-off)").map((c) => c.dataset.tray));
    $$("[data-tab-dot]").forEach((d) => d.classList.toggle("is-visible", !!projId && trays.has(d.dataset.tabDot) && d.dataset.tabDot !== activeTray));
  });

  /* ── Recherche : compteur et LED en direct ── */
  const findCountEl = $("[data-rg-find-count]");
  function findCount(here, others, ntrays = 0) {
    if (!findCountEl) return;
    const q = findInput?.value.trim();
    findCountEl.textContent = !q ? "" : here
      ? `${here} bac${here > 1 ? "s" : ""}${ntrays > 1 ? ` · ${ntrays} tiroirs` : ""}${others ? ` · ${others} ailleurs` : ""}`
      : others ? `${others} dans un autre meuble` : "rien";
    findCountEl.classList.toggle("is-none", !!q && !here && !others);
  }
  const liveEl = $("[data-rg-live]");
  if (liveEl) {
    liveEl.checked = store.get("rg-live") === "1";
    liveEl.addEventListener("change", () => { store.set("rg-live", liveEl.checked ? "1" : ""); applyFind(findInput.value); });
  }
  let liveTimer = null, liveOn = false;
  function onFindLeds(cells) {
    if (!liveEl) return;
    clearTimeout(liveTimer);
    liveTimer = setTimeout(() => {
      if (liveEl.checked && cells.length) { liveOn = true; leds({ targets: cells.map(target), seconds: 120 }); }
      else if (liveOn) { liveOn = false; leds({ off: true }); }
    }, 350);
  }

  /* ── Stocks bas : toutes les cases sous le seuil, à l'écran et en rouge dans le meuble ── */
  const lowBtn = $("[data-rg-low]");
  let lowOn = false;
  function setLow(on, quiet) {
    lowOn = on;
    root.classList.toggle("is-low-mode", on);
    lowBtn?.classList.toggle("is-on", on);
    lowBtn?.setAttribute("aria-pressed", String(on));
    if (!on) {
      $$(".rg-cell").forEach((c) => c.classList.remove("is-dim", "is-hit"));
      $$("[data-tab-dot]").forEach((d) => d.classList.remove("is-visible"));
      if (!quiet) leds({ off: true });
      return;
    }
    if (findInput?.value) { findInput.value = ""; applyFind(""); }
    const hits = [];
    $$(".rg-cell").forEach((c) => {
      const comp = compById(assignments[c.dataset.cell]);
      const hit = !!comp && compState(comp) !== "ok";
      c.classList.toggle("is-hit", hit); c.classList.toggle("is-dim", !hit);
      if (hit) hits.push(c);
    });
    const trays = new Set(hits.map((c) => c.dataset.tray));
    $$("[data-tab-dot]").forEach((d) => d.classList.toggle("is-visible", trays.has(d.dataset.tabDot) && d.dataset.tabDot !== activeTray));
    if (hits.length && !trays.has(activeTray)) switchTab(hits[0].dataset.tray, { silent: true });
    if (hits.length) leds({ targets: hits.map(target), color: "#ff2a2a", seconds: 120 });
    showToast(hits.length ? `${hits.length} case${hits.length > 1 ? "s" : ""} sous le seuil${data.ledOn ? ", allumées en rouge" : ""}` : "Aucun stock bas dans ce meuble 🎉");
  }
  lowBtn?.addEventListener("click", () => setLow(!lowOn));
  function updateLowCount() {
    const n = new Set(Object.values(assignments).filter(Boolean).map(String).filter((id) => { const c = compById(id); return c && compState(c) !== "ok"; })).size;
    const el = $("[data-rg-low-n]"); if (el) el.textContent = n;
  }

  const ringPct = (c) => { const m = c.min_stock || 0; return m ? Math.min(100, Math.round((c.quantity / (m * 4)) * 100)) : (c.quantity > 0 ? 100 : 0); };

  /* ── Détail du bac sélectionné (panneau de droite) ── */
  const side = $("[data-rg-side]"), sideBody = $("[data-rg-side-body]"), sideEmpty = $("[data-rg-side-empty]");
  let selCell = null;
  const infoCache = new Map();
  function selectCell(cellId) {
    hideTip();
    if (cellId) setTab("bac");
    $$(".rg-cell.is-sel").forEach((c) => c.classList.remove("is-sel"));
    const comp = cellId ? compById(assignments[cellId]) : null;
    selCell = comp ? cellId : null;
    if (selCell) cellEl(selCell)?.classList.add("is-sel");
    renderSide();
  }
  function renderSide() {
    if (!side) return;
    const comp = selCell ? compById(assignments[selCell]) : null;
    sideEmpty.hidden = !!comp; sideBody.hidden = !comp;
    if (!comp) return;
    const st = compState(comp);
    const path = (comp.category_path || "").split(" / ");
    const size = sizes[selCell] || "1x1";
    sideBody.innerHTML = `
      <div class="rg3-card">
        <div class="rg3-card__hd">
          <span class="rg3-card__img"><img src="${esc(comp.img)}" alt=""></span>
          <div class="rg3-card__t"><b>${esc(comp.description || comp.lcsc || "?")}</b>
            <span class="mono">${esc([comp.mpn, comp.lcsc].filter(Boolean).join(" · "))}</span></div>
        </div>
        <div class="rg3-card__tags">
          ${comp.category_path ? `<span class="rg3-chip" style="--c:${esc(comp.color || "")}">● ${esc(path.slice(-2).join(" / "))}</span>` : ""}
          ${comp.package ? `<span class="rg3-chip rg3-chip--n">${esc(comp.package)}</span>` : ""}
          <span class="rg3-chip rg3-chip--n mono">${esc(selCell)}${size !== "1x1" ? " · " + size.replace("x", "×") : ""}</span>
        </div>
        <div class="rg4-stock ${st !== "ok" ? "is-" + st : ""}">
          <div class="rg4-ring" style="--p:${ringPct(comp)};--rc:${st === "out" ? "var(--danger)" : st === "low" ? "var(--warn)" : esc(comp.color || "var(--accent)")}">
            <div><input class="rg3-qty__v mono" type="number" min="0" value="${comp.quantity}" data-side-qty aria-label="Quantité">
            <span>${comp.min_stock ? `seuil ${comp.min_stock}` : "pièces"}${comp.reserved ? ` · ${comp.reserved} rés.` : ""}</span></div>
          </div>
          <div class="rg4-spark" data-side-spark><div class="rg4-spark__t"><span>Sorties · 6 mois</span><span data-side-out6></span></div>
            <svg viewBox="0 0 200 54" preserveAspectRatio="none" data-side-svg></svg><div class="rg4-spark__eta" data-side-eta></div></div>
        </div>
        <div class="rg4-take">
          <button class="rg4-take__go" type="button" data-side-take>Prendre <input type="number" min="1" value="1" data-side-take-n aria-label="Combien"> <span data-side-take-for></span> <kbd>↵</kbd></button>
          <button type="button" data-side-step="-1">−1</button><button type="button" data-side-step="-10">−10</button>
          <button type="button" data-side-step="10">+10</button><button type="button" data-side-step="100">+100</button>
        </div>
        <div class="rg3-acts">
          ${data.ledOn ? `<button class="rg3-act" type="button" data-side-locate>💡 Montrer</button>` : ""}
          <button class="rg3-act" type="button" data-side-move>Déplacer</button>
          <button class="rg3-act" type="button" data-side-count>Recompter</button>
          <a class="rg3-act" href="${esc(comp.href || `/component/${comp.id}`)}">Fiche</a>
          ${comp.datasheet_url ? `<a class="rg3-act" href="${esc(comp.datasheet_url)}" target="_blank" rel="noopener">Datasheet</a>` : `<button class="rg3-act" type="button" data-side-assign>Remplacer…</button>`}
        </div>
        <p class="rg3-msg" data-side-msg hidden></p>
      </div>
      <div class="rg3-card"><span class="rg3-lbl">Utilisé dans</span><div class="rg3-list" data-side-proj><span class="rg3-mute">…</span></div></div>
      <div class="rg3-card"><span class="rg3-lbl">Derniers mouvements</span><div class="rg3-list" data-side-hist><span class="rg3-mute">…</span></div></div>`;
    const img = sideBody.querySelector("img"); img.onerror = () => { img.onerror = null; img.src = comp.icon_img; };
    const msg = (t) => { const m = sideBody.querySelector("[data-side-msg]"); m.textContent = t; m.hidden = !t; };
    const qtyEl = sideBody.querySelector("[data-side-qty]");
    const setQty = (q, note) => {
      q = Math.max(0, q | 0); if (q === comp.quantity) return;
      fetch(`/component/${comp.id}/setqty`, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ quantity: q, note }) }).then((r) => r.json()).then((j) => {
        if (!j.ok) return;
        comp.quantity = j.quantity; infoCache.delete(comp.id);
        Object.entries(assignments).filter(([, v]) => String(v) === String(comp.id)).forEach(([k]) => renderCells(k));
        updateLowCount(); renderSide();
      }).catch(() => msg("StockElec ne répond pas."));
    };
    let stepTimer = null;
    sideBody.querySelectorAll("[data-side-step]").forEach((b) => b.addEventListener("click", () => {
      qtyEl.value = Math.max(0, (parseInt(qtyEl.value, 10) || 0) + Number(b.dataset.sideStep));
      clearTimeout(stepTimer); stepTimer = setTimeout(() => setQty(parseInt(qtyEl.value, 10), "Ajustement (rangement)"), 700);
    }));
    qtyEl.addEventListener("change", () => setQty(parseInt(qtyEl.value, 10), "Ajustement (rangement)"));
    qtyEl.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); qtyEl.blur(); } });
    sideBody.querySelector("[data-side-locate]")?.addEventListener("click", () =>
      leds({ component_id: comp.id }).then((j) => msg(j?.msg || "")));
    sideBody.querySelector("[data-side-move]").addEventListener("click", () => {
      setMode(true); showToast(`Glisse le bac ${selCell} vers sa nouvelle case (ou sur un tiroir à gauche)`);
      cellEl(selCell)?.classList.add("is-hit-current"); setTimeout(() => cellEl(selCell)?.classList.remove("is-hit-current"), 2500);
    });
    sideBody.querySelector("[data-side-count]").addEventListener("click", () => {
      if (data.ledOn) leds({ component_id: comp.id });
      qtyEl.focus(); qtyEl.select(); msg("Compte les pièces, tape le nombre, puis Entrée.");
      qtyEl.addEventListener("change", () => setQty(parseInt(qtyEl.value, 10), "Recomptage (rangement)"), { once: true });
    });
    sideBody.querySelector("[data-side-assign]")?.addEventListener("click", () => openAssign(selCell));
    const takeN = sideBody.querySelector("[data-side-take-n]");
    takeN.addEventListener("click", (e) => e.stopPropagation());
    takeN.addEventListener("input", () => { takeN.dataset.touched = "1"; });
    takeN.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); take(); } });
    const take = () => {
      const n = Math.max(1, parseInt(takeN.value, 10) || 1);
      const forTxt = sideBody.querySelector("[data-side-take-for]").textContent.replace(/^pour /, "");
      post("/rangement/prendre", { component_id: comp.id, qty: n, project: forTxt }).then((j) => {
        if (!j.ok) { msg(j.error || "Impossible."); return; }
        comp.quantity = j.quantity; infoCache.delete(comp.id); bench = j.bench;
        Object.entries(assignments).filter(([, v]) => String(v) === String(comp.id)).forEach(([k]) => renderCells(k));
        updateLowCount(); renderBench(); renderSide();
        showToast(`${j.taken} × ${short(comp)} sur l'établi · onglet Établi`);
      }).catch(() => msg("StockElec ne répond pas."));
    };
    sideBody.querySelector("[data-side-take]").addEventListener("click", take);
    const fill = (j) => {
      const pj = sideBody.querySelector("[data-side-proj]"), hi = sideBody.querySelector("[data-side-hist]");
      if (!pj) return;
      pj.innerHTML = j.projects.length ? j.projects.map((p) => `<a href="${esc(p.url)}"><span>${esc(p.name)}</span><b class="mono">×${p.qty}</b></a>`).join("")
        : `<span class="rg3-mute">Aucun projet</span>`;
      // courbe des sorties et prévision
      const svg = sideBody.querySelector("[data-side-svg]"), m = j.months || [];
      if (svg && m.length) {
        const mx = Math.max(1, ...m), pts = m.map((v, i) => [i * 40, 50 - (v / mx) * 44]);
        const line = pts.map((p, i) => (i ? "L" : "M") + p[0] + " " + p[1].toFixed(1)).join(" ");
        svg.innerHTML = `<path d="${line} L200 54 L0 54Z" fill="color-mix(in srgb, ${comp.color || "#2dd4bf"} 22%, transparent)"/>` +
          `<path d="${line}" fill="none" stroke="${comp.color || "#2dd4bf"}" stroke-width="2" vector-effect="non-scaling-stroke"/>`;
        sideBody.querySelector("[data-side-out6]").textContent = j.out6 ? `−${j.out6}` : "aucune";
      }
      const eta = sideBody.querySelector("[data-side-eta]");
      if (eta) eta.innerHTML = j.forecast_days == null ? "Pas assez de sorties pour une prévision."
        : j.forecast_days === 0 ? `<b>Sous le seuil</b> : à recommander.`
        : `À ce rythme, seuil atteint dans <b>~${j.forecast_days > 60 ? Math.round(j.forecast_days / 30) + " mois" : j.forecast_days + " j"}</b>`;
      // « Prendre » : la quantité du projet choisi (calque Projet), sinon 1
      const proj = projId && (data.projects || []).find((p) => String(p.id) === projId);
      const inProj = proj && j.projects.find((p) => p.name === proj.name);
      const nEl = sideBody.querySelector("[data-side-take-n]");
      if (inProj && nEl && !nEl.dataset.touched) { nEl.value = inProj.qty; sideBody.querySelector("[data-side-take-for]").textContent = `pour ${proj.name}`; }
      hi.innerHTML = j.history.length ? j.history.map((h) => `<div><span><b class="mono ${h.type === "out" ? "is-out" : "is-in"}">${h.type === "out" ? "−" : "+"}${h.qty}</b> ${esc(h.note)}</span><small>${esc(h.date)}</small></div>`).join("")
        : `<span class="rg3-mute">Aucun mouvement</span>`;
    };
    if (infoCache.has(comp.id)) fill(infoCache.get(comp.id));
    else fetch(data.infoUrl.replace(/0$/, comp.id)).then((r) => r.json()).then((j) => { infoCache.set(comp.id, j); if (selCell && String(assignments[selCell]) === String(comp.id)) fill(j); }).catch(() => {});
  }

  /* ── v5 : onglets de la colonne de droite, menu « Affichage » ── */
  function setTab(name) {
    $$("[data-rg5-tab]").forEach((b) => { const on = b.dataset.rg5Tab === name; b.classList.toggle("is-active", on); b.setAttribute("aria-selected", String(on)); });
    $$("[data-rg5-pane]").forEach((p) => { p.hidden = p.dataset.rg5Pane !== name; });
  }
  $$("[data-rg5-tab]").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.rg5Tab)));
  if (["etabli", "ranger"].includes(location.hash.slice(1))) setTab(location.hash.slice(1));   // lien depuis l'accueil
  const affBtn = $("[data-rg5-aff]"), affMenu = $("[data-rg5-aff-menu]");
  const setAff = (open) => { if (!affMenu) return; affMenu.hidden = !open; affBtn.setAttribute("aria-expanded", String(open)); affBtn.classList.toggle("is-open", open); };
  affBtn?.addEventListener("click", (e) => { e.stopPropagation(); setAff(affMenu.hidden); });
  document.addEventListener("mousedown", (e) => { if (affMenu && !affMenu.hidden && !affMenu.contains(e.target) && !affBtn.contains(e.target)) setAff(false); });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") setAff(false); });

  /* ── Barre de commande : les résultats en pastilles ── */
  const chipsEl = $("[data-rg4-chips]");
  let othersN = 0;
  function renderChips(others) {
    if (!chipsEl) return;
    if (others !== undefined) othersN = others;
    if (!findInput?.value.trim()) { chipsEl.innerHTML = ""; return; }
    chipsEl.innerHTML = matches.slice(0, 6).map((c, i) => {
      const comp = compById(c.dataset.comp);
      return `<button type="button" class="rg4-chip ${i === matchIdx ? "is-cur" : ""}" data-chip="${i}" style="--c:${esc(comp?.color || "")}">
        <i></i>${esc(comp?.description || "?")} <small class="mono">${esc([comp?.package, c.dataset.cell].filter(Boolean).join(" · "))}</small></button>`;
    }).join("") + (matches.length > 6 ? `<span class="rg4-chip rg4-chip--more">+${matches.length - 6}</span>` : "")
      + (othersN ? `<button type="button" class="rg4-chip rg4-chip--other" data-chip-other>+ ${othersN} dans un autre meuble</button>` : "");
    chipsEl.querySelectorAll("[data-chip]").forEach((b) => b.addEventListener("click", () => chooseMatch(matches[+b.dataset.chip])));
    chipsEl.querySelector("[data-chip-other]")?.addEventListener("click", () => { findOther.hidden = !findOther.hidden; });
  }
  function chooseMatch(cell) {
    if (!cell) return;
    if (cell.dataset.tray !== activeTray) switchTab(cell.dataset.tray, { silent: true });
    if (editMode) setMode(false);
    matchIdx = Math.max(0, matches.indexOf(cell)); highlightCurrent(); renderChips();
    selectCell(cell.dataset.cell);
    setTimeout(() => cell.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" }), 60);
    if (data.ledOn) leds({ targets: [target(cell)] });
  }

  /* ── Relief : le tiroir en perspective, en mode Voir ── */
  const reliefBtn = $("[data-rg4-relief]");
  let relief = store.get("rg-relief") !== "0";
  function applyRelief() {
    reliefScale();
    root.classList.toggle("rg4-relief-on", relief);
    reliefBtn?.classList.toggle("is-active", relief);
    reliefBtn?.setAttribute("aria-checked", String(relief));
    reliefBtn?.setAttribute("title", editMode ? "Le relief s'applique en mode Voir (à plat pour organiser)" : "Tiroir en relief");
  }
  reliefBtn?.addEventListener("click", () => { relief = !relief; store.set("rg-relief", relief ? "1" : "0"); applyRelief(); if (!editMode && relief) return; });
  document.addEventListener("rg:mode", applyRelief);

  /* ── L'établi : ce qui est sorti, et où le remettre ── */
  let bench = data.bench || [];
  const benchList = $("[data-rg4-bench-list]"), benchStep = $("[data-rg4-bench-step]"), benchAll = $("[data-rg4-bench-all]");
  const cellOfComp = (id) => Object.keys(assignments).find((k) => String(assignments[k]) === String(id));
  let benchRun = null;          // { i } pendant « Tout ranger »
  function renderBench() {
    const box = $("[data-rg4-bench]"); if (!box) return;
    $("[data-rg4-bench-n]").textContent = bench.length ? `· ${bench.length}` : "";
    const nb = $("[data-rg5-n-etabli]"); if (nb) nb.textContent = bench.length || "";
    const first = bench[0]?.created_at;
    $("[data-rg4-bench-since]").textContent = first ? `depuis ${first.slice(11, 16)}` : "";
    box.classList.toggle("is-empty", !bench.length);
    benchList.innerHTML = bench.length ? bench.map((b, i) => {
      const comp = compById(b.component_id), cell = cellOfComp(b.component_id);
      return `<button type="button" class="rg4-bi ${benchRun?.i === i ? "is-cur" : ""}" data-bench-i="${i}" style="--c:${esc(comp?.color || "")}">
        <i></i><b>${esc(b.description || "?")}</b><small class="mono">${esc(cell || "pas rangé")} · −${b.qty}</small></button>`;
    }).join("") : `<span class="rg3-mute">Rien pour l'instant. « Prendre » sur un bac pose les pièces ici.</span>`;
    benchAll.hidden = !bench.length || !!benchRun;
    benchList.querySelectorAll("[data-bench-i]").forEach((el) => el.addEventListener("click", () => {
      const b = bench[+el.dataset.benchI], cell = cellOfComp(b.component_id);
      if (cell) { const c = cellEl(cell); if (c) chooseMatch(c); }
    }));
  }
  function benchShow(i) {
    if (i >= bench.length) return benchEnd(true);
    if (findInput?.value) { findInput.value = ""; applyFind(""); }      // la recherche estomperait la case à montrer
    if (lowOn) setLow(false, true);
    benchRun = { i };
    const b = bench[i], comp = compById(b.component_id), cell = cellOfComp(b.component_id);
    setTimeout(() => setTab("etabli"), 0);           // après la sélection du bac (qui ouvre l'onglet Bac)
    if (cell) {
      const c = cellEl(cell);
      if (c && c.dataset.tray !== activeTray) switchTab(c.dataset.tray, { silent: true });
      if (c) { selectCell(cell); c.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" }); leds({ targets: [target(c)], seconds: 120 }); }
    }
    benchStep.hidden = false;
    benchStep.innerHTML = `<div class="rg4-step__t">Remets <b>${esc(b.description || "?")}</b> ${cell ? `en <b class="mono">${esc(cell)}</b>` : "(pas de case)"} <span class="rg3-mute">${i + 1}/${bench.length}</span></div>
      <label class="rg4-step__back">Pièces non utilisées <input type="number" min="0" max="${b.qty}" value="0" data-step-back></label>
      <div class="rg4-step__btns"><button class="btn btn--sm" type="button" data-step-ok>Remis ✓ <kbd>↵</kbd></button>
        <button class="btn btn--ghost btn--sm" type="button" data-step-skip>Passer</button><button class="rg-ib rg-ib--sm" type="button" data-step-stop aria-label="Arrêter">✕</button></div>`;
    renderBench();
    const back = benchStep.querySelector("[data-step-back]");
    const ok = () => post("/rangement/etabli/remettre", { id: b.id, back: parseInt(back.value, 10) || 0 }).then((j) => {
      if (j.quantity != null && comp) { comp.quantity = j.quantity; infoCache.delete(comp.id); if (cell) renderCells(cell); updateLowCount(); }
      bench = j.bench; benchShow(i);            // l'élément a disparu : le suivant prend sa place
    });
    benchStep.querySelector("[data-step-ok]").addEventListener("click", ok);
    back.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); ok(); } });
    benchStep.querySelector("[data-step-skip]").addEventListener("click", () => benchShow(i + 1));
    benchStep.querySelector("[data-step-stop]").addEventListener("click", () => benchEnd(false));
    setTimeout(() => benchStep.querySelector("[data-step-ok]")?.focus(), 50);
  }
  function benchEnd(done) {
    benchRun = null; benchStep.hidden = true; benchStep.innerHTML = "";
    leds({ off: true }); renderBench();
    if (done) showToast(bench.length ? "Le reste attend sur l'établi" : "Établi rangé 🎉");
  }
  benchAll?.addEventListener("click", () => bench.length && benchShow(0));

  /* ── Palette de commandes (Ctrl+K) ── */
  const pal = $("[data-rg4-pal]"), palQ = $("[data-rg4-pal-q]"), palList = $("[data-rg4-pal-list]");
  let palItems = [], palCur = 0;
  function commands() {
    const cmds = [
      { t: "Stocks bas : les montrer (et les allumer)", k: "stock bas seuil rouge", run: () => setLow(true) },
      { t: "Ranger les composants à ranger", k: "ranger proposer", run: () => $("[data-rg-ranger]")?.click() },
      { t: "Tout ranger : l'établi", k: "etabli remettre ranger", run: () => bench.length ? benchShow(0) : showToast("L'établi est vide") },
      { t: "Mode Voir", k: "voir lecture", run: () => setMode(false) },
      { t: "Mode Organiser", k: "organiser edition", run: () => setMode(true) },
      { t: relief ? "Relief : désactiver" : "Relief : activer", k: "relief 3d perspective plat", run: () => reliefBtn?.click() },
      ...["cat", "stock", "usage", "projet"].map((l) => ({ t: `Calque : ${{ cat: "Catégories", stock: "Stock", usage: "Utilisation", projet: "Projet" }[l]}`, k: "calque couleur", run: () => setLayer(l) })),
      ...$$(".rg-tab[data-tray]").map((tb) => ({ t: `Tiroir ${tb.dataset.tray} · ${tb.querySelector(".rg-tab__name")?.textContent || ""}`, k: "tiroir ouvrir", run: () => switchTab(tb.dataset.tray) })),
      ...(data.projects || []).map((p) => ({ t: `Projet : ${p.name}`, k: "projet kit preparer", run: () => {
        setLayer("projet"); const sel = $("[data-rg-proj]"); sel.value = String(p.id); sel.dispatchEvent(new Event("change"));
        const cells = $$(".rg-cell.is-filled").filter((c) => p.comps.map(String).includes(c.dataset.comp));
        if (cells.length) leds({ targets: cells.map(target), seconds: 300 });
        showToast(`${p.name} : ${cells.length} case${cells.length > 1 ? "s" : ""} dans ce meuble`);
      } })),
    ];
    if ($("[data-led-chase]")) cmds.push({ t: "LED : faire défiler", k: "led chase defiler", run: () => $("[data-led-chase]").click() });
    if ($("[data-led-off]")) cmds.push({ t: "LED : tout éteindre", k: "led eteindre off", run: () => $("[data-led-off]").click() });
    if ($("[data-led-plan]")) cmds.push({ t: "LED : plan de câblage", k: "led plan cablage wled gpio", run: () => $("[data-led-plan]").click() });
    if (data.ledOn) cmds.push({ t: "LED : fiche de montage (à imprimer)", k: "led fiche montage cablage imprimer", run: () => { window.location.href = `/leds/meuble/${encodeURIComponent(data.storageId)}/cablage`; } });
    cmds.push({ t: "Étiquettes des façades", k: "etiquettes imprimer facades", run: () => $(".rg5-more a")?.click() });
    cmds.push({ t: "Étiquettes des bacs de ce plateau (face avant)", k: "etiquettes imprimer bacs face avant plateau", run: () => $("[data-rg-face-labels]")?.click() });
    cmds.push({ t: "Exporter le tiroir en PNG", k: "export png image", run: () => $("[data-rg-export]")?.click() });
    cmds.push({ t: "Gérer les plateaux", k: "plateaux tiroirs taille", run: () => $("[data-rg-manage]")?.click() });
    cmds.push({ t: "Gérer les meubles", k: "meubles ip led prefixe", run: () => $("[data-rg-furn-manage]")?.click() });
    return cmds;
  }
  function renderPal() {
    const q = palQ.value.trim().toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    const norm = (s) => s.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
    palItems = commands().filter((c) => !q || q.split(/\s+/).every((w) => norm(c.t + " " + c.k).includes(w)));
    palCur = Math.min(palCur, Math.max(0, palItems.length - 1));
    palList.innerHTML = palItems.map((c, i) => `<button type="button" class="rg4-pal__it ${i === palCur ? "is-cur" : ""}" data-pi="${i}">${esc(c.t)}</button>`).join("")
      || `<div class="rg3-mute" style="padding:10px 14px">Aucune commande</div>`;
    palList.querySelectorAll("[data-pi]").forEach((b) => b.addEventListener("click", () => runPal(+b.dataset.pi)));
    palList.querySelector(".is-cur")?.scrollIntoView({ block: "nearest" });
  }
  function openPal() { if (!pal) return; pal.hidden = false; palQ.value = ""; palCur = 0; renderPal(); setTimeout(() => palQ.focus(), 20); }
  function closePal() { if (pal) pal.hidden = true; }
  function runPal(i) { const c = palItems[i]; closePal(); c?.run(); }
  palQ?.addEventListener("input", () => { palCur = 0; renderPal(); });
  palQ?.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") { e.preventDefault(); palCur = (palCur + (e.key === "ArrowDown" ? 1 : -1) + palItems.length) % Math.max(1, palItems.length); renderPal(); }
    else if (e.key === "Enter") { e.preventDefault(); runPal(palCur); }
    else if (e.key === "Escape") { e.preventDefault(); e.stopPropagation(); closePal(); }
  });
  pal?.addEventListener("click", (e) => { if (e.target === pal) closePal(); });
  $("[data-rg4-palette-open]")?.addEventListener("click", openPal);
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") { e.preventDefault(); pal.hidden ? openPal() : closePal(); }
    if (benchRun && e.key === "Enter" && !["INPUT", "TEXTAREA"].includes(document.activeElement?.tagName) && document.activeElement?.dataset.stepOk === undefined) {
      e.preventDefault(); benchStep.querySelector("[data-step-ok]")?.click();
    }
  });

  /* ── Résumé du tiroir ouvert, quand aucun bac n'est sélectionné ── */
  const sumEl = $("[data-rg-sum]");
  function renderSum() {
    if (!sumEl || !activeTray) return;
    const st = trayStats(activeTray); if (!st) return;
    const name = $(`.rg-tab[data-tray="${activeTray}"] .rg-tab__name`)?.textContent || activeTray;
    const comps = $$(`.rg-plateau[data-plateau="${activeTray}"] .rg-cell.is-filled`).map((c) => [c.dataset.cell, compById(c.dataset.comp)]).filter(([, c]) => c);
    const low = comps.filter(([, c]) => compState(c) !== "ok").sort((a, b) => a[1].quantity - b[1].quantity);
    const used = comps.filter(([, c]) => usage[String(c.id)]).sort((a, b) => usage[String(b[1].id)] - usage[String(a[1].id)]).slice(0, 4);
    const cats = new Map(); comps.forEach(([, c]) => { const k = (c.category_path || "Sans catégorie").split(" / ").pop(); cats.set(k, [(cats.get(k)?.[0] || 0) + 1, c.color]); });
    const pct = st.total ? Math.round((st.filled / st.total) * 100) : 0;
    const row = ([id, c], right) => `<button type="button" class="rg3-sumrow" data-sum-cell="${esc(id)}"><span class="rg3-sumrow__c" style="--c:${esc(c.color || "")}"></span>
      <span class="rg3-sumrow__n">${esc(c.description || c.lcsc || "?")}</span><span class="mono">${right}</span></button>`;
    sumEl.innerHTML = `
      <div class="rg3-sum__hd"><span class="rg-tab__code mono">${esc(activeTray)}</span><b>${esc(name)}</b></div>
      <div class="rg3-sum__fill"><span><b class="mono">${st.filled}</b> / ${st.total} cases</span><span class="mono">${pct} %</span></div>
      <div class="rg3-sum__bar"><i style="width:${pct}%"></i></div>
      ${cats.size ? `<div class="rg3-sum__cats">${[...cats].sort((a, b) => b[1][0] - a[1][0]).slice(0, 6).map(([k, [n, col]]) =>
        `<span><i style="background:${esc(col || "")}"></i>${esc(k)} <b class="mono">${n}</b></span>`).join("")}</div>` : ""}
      <span class="rg3-lbl">Sous le seuil${low.length ? ` · ${low.length}` : ""}</span>
      <div class="rg3-list">${low.length ? low.slice(0, 6).map((x) => row(x, `<span class="${compState(x[1]) === "out" ? "is-out" : "is-low"}">${x[1].quantity}</span>`)).join("")
        : `<span class="rg3-mute">Rien à recommander dans ce tiroir.</span>`}</div>
      <span class="rg3-lbl">Le plus utilisé (12 mois)</span>
      <div class="rg3-list">${used.length ? used.map((x) => row(x, `−${usage[String(x[1].id)]}`)).join("") : `<span class="rg3-mute">Pas encore de sorties enregistrées.</span>`}</div>`;
    sumEl.querySelectorAll("[data-sum-cell]").forEach((b) => b.addEventListener("click", () => {
      if (editMode) setMode(false);
      selectCell(b.dataset.sumCell);
      cellEl(b.dataset.sumCell)?.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" });
    }));
  }

  /* ── Case proposée pour un composant à ranger, et « Ranger… » en série ── */
  const proposeEl = $("[data-rg-propose]");
  let propose = null;                  // { compId, cell, serie, skipped:Set }
  function bestCell(comp, exclude) {
    const tc = topCat(comp), path = comp.category_path || "";
    let best = null, bestScore = -1;
    const only = todoHere?.checked ? activeTray : null;
    $$(".rg-cell:not(.is-filled)").forEach((cell) => {
      const id = cell.dataset.cell;
      if (exclude?.has(id) || assignments[id] || (only && cell.dataset.tray !== only)) return;
      const { w, h } = sizeOf(id);
      const code = trayOf(id), { cols } = gridOf(id);
      const i = idxOf(id) - 1, c = i % cols, r = Math.floor(i / cols);
      let score = 0;
      [[c - 1, r], [c + 1, r], [c, r - 1], [c, r + 1]].forEach(([x, y]) => {
        const n = compById(assignments[code + (y * cols + x + 1)]);
        if (!n || x < 0 || x >= cols || y < 0) return;
        if (tc && topCat(n) === tc) score += 10;
        if (path && n.category_path === path) score += 6;
      });
      // même famille ailleurs dans le tiroir : un peu de bonus ; tiroir ouvert : départage
      if (tc && $$(`.rg-plateau[data-plateau="${code}"] .rg-cell.is-filled`).some((x) => x.dataset.cat === tc)) score += 3;
      if (code === activeTray) score += 1;
      if (w * h > 1) score -= 2;       // garder les grands bacs pour les grosses pièces
      if (score > bestScore) { bestScore = score; best = cell; }
    });
    return best;
  }
  function startPropose(compId, serie, skipped = new Set()) {
    const comp = compById(compId);
    if (!comp) return endPropose();
    const cell = bestCell(comp, skipped);
    $$(".rg-cell.is-suggest").forEach((c) => c.classList.remove("is-suggest"));
    $$(".rg-todo__item.is-pick").forEach((c) => c.classList.remove("is-pick"));
    $(`[data-todo="${compId}"]`)?.classList.add("is-pick");
    propose = { compId, cell: cell?.dataset.cell || null, serie, skipped };
    if (cell) {
      if (cell.dataset.tray !== activeTray) switchTab(cell.dataset.tray, { silent: true });
      cell.classList.add("is-suggest");
      setTimeout(() => cell.scrollIntoView({ behavior: "smooth", block: "nearest", inline: "nearest" }), 60);
      leds({ targets: [target(cell)], seconds: 120 });
    }
    proposeEl.hidden = false;
    proposeEl.innerHTML = `<span class="rg3-propose__c" style="--c:${esc(comp.color || "")}"></span>
      <span class="rg3-propose__t"><b>${esc(comp.description || comp.lcsc || "?")}</b> <span class="mono">${esc(comp.package || "")}</span></span>
      ${cell ? `<span class="rg3-propose__arrow">→ case <b class="mono">${esc(cell.dataset.cell)}</b>${data.ledOn ? " · allumée" : ""}</span>
        <button class="btn btn--sm" type="button" data-pr-ok>Ranger ici <kbd>↵</kbd></button>
        <button class="btn btn--ghost btn--sm" type="button" data-pr-other>Autre case</button>`
      : `<span class="rg3-propose__arrow">Plus de case libre ${todoHere?.checked ? "dans ce tiroir" : "dans ce meuble"}.</span>`}
      ${serie ? `<button class="btn btn--ghost btn--sm" type="button" data-pr-skip>Passer</button>` : ""}
      <button class="rg-ib rg-ib--sm" type="button" data-pr-close aria-label="Arrêter">✕</button>`;
    proposeEl.querySelector("[data-pr-ok]")?.addEventListener("click", proposeAccept);
    proposeEl.querySelector("[data-pr-other]")?.addEventListener("click", () => {
      if (propose.cell) skipped.add(propose.cell); startPropose(compId, serie, skipped);
    });
    proposeEl.querySelector("[data-pr-skip]")?.addEventListener("click", () => nextInSerie(compId));
    proposeEl.querySelector("[data-pr-close]").addEventListener("click", endPropose);
  }
  function proposeAccept() {
    if (!propose?.cell) return;
    const { compId, cell, serie } = propose;
    const snap = snapshot();
    const touched = assign(cell, compId);
    renderCells(...touched); refreshCounts(...touched.map(trayOf)); save(); updateLowCount();
    showToast(`${short(compById(compId))} rangé en ${cell}`, snap);
    if (serie) nextInSerie(compId); else endPropose();
  }
  const todoIds = () => $$("[data-todo]").map((x) => x.dataset.todo);
  function nextInSerie(afterId) {
    const ids = todoIds().filter((id) => id !== String(afterId) && !placedIds().has(id));
    if (!ids.length) {
      endPropose();
      const cat = todoCat?.value;
      showToast(cat ? `Toute la catégorie « ${cat.split(" / ").pop()} » est rangée 🎉` : "Tout est rangé 🎉");
      return;
    }
    startPropose(ids[0], true);
  }
  function endPropose() {
    if (!propose) return;
    propose = null;
    $$(".rg-cell.is-suggest").forEach((c) => c.classList.remove("is-suggest"));
    $$(".rg-todo__item.is-pick").forEach((c) => c.classList.remove("is-pick"));
    if (proposeEl) { proposeEl.hidden = true; proposeEl.innerHTML = ""; }
    leds({ off: true });
  }
  $("[data-rg-ranger]")?.addEventListener("click", () => {
    const ids = todoIds();
    if (ids.length) { setTodoCollapsed(false); setTab("ranger"); startPropose(ids[0], true); }
  });

  /* ───────── Démarrage ───────── */
  setMode(editMode);
  if (activeTray) switchTab(activeTray, { silent: true });
  renderTodo();
  setLayer(["cat", "stock", "usage", "projet"].includes(layer) ? layer : "cat");
  renderSum();
  applyZoom();
  applyRelief();
  renderBench();
  // le sélecteur de meuble se referme en cliquant ailleurs
  const furnSel = $("[data-rg-furnsel]");
  document.addEventListener("click", (e) => { if (furnSel?.open && !furnSel.contains(e.target)) furnSel.open = false; });
  highlightFromUrl();

  // ?hl=C17,A3 : cases à mettre en évidence (kit de fabrication d'un projet, lien depuis une BOM).
  function highlightFromUrl() {
    const url = new URL(window.location.href);
    const ids = (url.searchParams.get("hl") || "").split(",").map((s) => s.trim()).filter(Boolean);
    const cells = ids.map(cellEl).filter(Boolean);
    if (!cells.length) return;
    cells.forEach((c) => c.classList.add("is-hit"));
    const trays = new Set(cells.map((c) => c.dataset.tray));
    $$("[data-tab-dot]").forEach((d) => d.classList.toggle("is-visible", trays.has(d.dataset.tabDot) && d.dataset.tabDot !== activeTray));
    setTimeout(() => cells.find((c) => c.dataset.tray === activeTray)?.scrollIntoView({ block: "nearest", inline: "nearest" }), 100);
    showToast(`${cells.length} ${cells.length > 1 ? "cases mises" : "case mise"} en évidence`);
    url.searchParams.delete("hl");
    history.replaceState(null, "", url);
  }
}

/* Export du plateau en PNG : la grille est recopiée dans une iframe avec une
   feuille de style autonome (couleurs fixes, lisibles à l'impression). */
function exportPng(plateau, code) {
  if (!plateau || !window.html2canvas) return;
  const grid = plateau.querySelector(".rg-grid");
  const cell = 124, gap = 7;
  const cols = +grid.dataset.cols || 1, rows = +grid.dataset.rows || 1;
  const clone = grid.cloneNode(true);
  clone.style.cssText = `display:grid;gap:${gap}px;grid-template-columns:repeat(${cols},${cell}px);grid-template-rows:repeat(${rows},${cell}px);width:fit-content;`;
  clone.querySelectorAll(".rg-cell").forEach((c) => c.classList.remove("is-dim", "is-hit", "is-hit-current"));

  const iframe = document.createElement("iframe");
  iframe.style.cssText = `position:fixed;left:-9999px;top:0;width:${cols * (cell + gap) + 60}px;height:${rows * (cell + gap) + 60}px;border:none;`;
  document.body.appendChild(iframe);
  iframe.srcdoc = `<!doctype html><html><head><meta charset="utf-8"><style>
    *{margin:0;padding:0;box-sizing:border-box;font-family:sans-serif}
    body{background:#101216;padding:20px;display:inline-block}
    .rg-cell{position:relative;display:flex;flex-direction:column;border:1px dashed #2a3040;border-radius:10px;overflow:hidden;background:none;color:#7a8296;text-align:left}
    .rg-cell__id{margin:auto;font:600 10px monospace;color:#4a5263}
    .rg-cell.is-filled{background:#1d212a;border:1px solid #2e3542;border-top:3px solid var(--bin,#39414f)}
    .rg-cell--low{border-left:3px solid #e0a64a}
    .rg-cell--out{border-left:3px solid #e26b5f}
    .rg-bin__id{position:absolute;top:7px;left:8px;font:600 9.5px monospace;color:#7a8296}
    .rg-bin__id small{font-size:inherit;opacity:.75}
    .rg-bin__flag{position:absolute;top:6px;right:6px;font-size:9px;font-weight:700;padding:0 5px;border-radius:4px;color:#e0a64a;background:#e0a64a30}
    .rg-bin__flag--out{color:#e26b5f;background:#e26b5f30}
    .rg-bin__body{flex:1;display:flex;flex-direction:column;align-items:center;justify-content:center;gap:3px;padding:20px 8px 6px;text-align:center;overflow:hidden}
    .rg-cell--wide .rg-bin__body{align-items:flex-start;text-align:left;padding:20px 10px 6px}
    .rg-bin__ic{display:none}
    .rg-bin__txt{display:flex;flex-direction:column;gap:2px;max-width:100%}
    .rg-bin__val{font-size:11px;font-weight:600;line-height:1.2;color:#e8eaef;overflow:hidden;display:-webkit-box;-webkit-line-clamp:3;-webkit-box-orient:vertical}
    .rg-bin__sub{font:9px monospace;color:#7a8296}
    .rg-bin__tab{display:flex;justify-content:space-between;gap:6px;padding:4px 8px;border-top:1px solid #2a3040;background:#14171d;font:10px monospace;color:#9aa2b4}
    .rg-bin__qty{color:#e8eaef;font-weight:600}
  </style></head><body>${clone.outerHTML}</body></html>`;
  iframe.onload = () => {
    const script = iframe.contentDocument.createElement("script");
    script.src = "/static/js/vendor/html2canvas.min.js";
    script.onload = () => {
      iframe.contentWindow.html2canvas(iframe.contentDocument.body, { backgroundColor: "#101216", scale: 2 })
        .then((canvas) => {
          const link = document.createElement("a");
          link.download = `rangement-${code}.png`;
          link.href = canvas.toDataURL("image/png");
          link.click();
        })
        .catch(() => alert("Export échoué."))
        .finally(() => iframe.remove());
    };
    iframe.contentDocument.head.appendChild(script);
  };
}
