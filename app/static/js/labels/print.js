/* Impression en série : choix des composants et du support, aperçu des
   planches (avec départ sur une planche entamée), puis impression navigateur
   au format exact (unités mm, @page à la taille du support). */

import { renderLabel, fitLabel, mountScaled, imagesReady } from "./render.js";

const PAGES = { a4: { w: 210, h: 297, name: "A4" }, letter: { w: 215.9, h: 279.4, name: "Letter" } };
const store = {
  get(k) { try { return JSON.parse(localStorage.getItem(k) || "null"); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, JSON.stringify(v)); } catch { /* indisponible */ } },
};
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = (v) => String(Math.round(v * 10) / 10).replace(".", ",");

export function initLabelPrint() {
  const root = document.querySelector("[data-lp]");
  if (!root) return;
  const $ = (s) => root.querySelector(s);
  const data = JSON.parse(document.querySelector("[data-lp-data]").textContent);

  const opts = { media: "a4", margin: 6, gap: 2, cut: false, mark: true, ...(store.get("lp-opts") || {}) };
  let source = data.source, items = [], start = 0, page = 0, stock = null;
  const byId = (id) => data.models.find((m) => m.id === Number(id));
  const pick = () => $("[data-lp-model]").value;
  const isAuto = () => pick().startsWith("auto:");
  // Face avant « selon la largeur » : le modèle de chaque composant suit la largeur de son bac (1 à 4 cases).
  const width = (comp) => Math.max(1, Math.min(4, parseInt(String(comp?.size || "1x1").split("x")[0], 10) || 1));
  const modelFor = (comp) => {
    if (!isAuto()) return byId(pick()) || data.models[0];
    const set = (data.faceModels || {})[pick().slice(5)] || {};
    return byId(set[width(comp)]) || data.models[0];
  };
  const model = () => modelFor(queue()[0] || items[0]?.comp);

  /* ───────── Géométrie des planches ───────── */
  function grid(mod = model()) {
    const { w, h } = mod.layout.canvas;
    if (opts.media === "single") return { single: true, pw: w, ph: h, cols: 1, rows: 1, per: 1, m: 0, g: 0 };
    const P = PAGES[opts.media], m = opts.margin, g = opts.gap;
    const cols = Math.max(0, Math.floor((P.w - 2 * m + g) / (w + g)));
    const rows = Math.max(0, Math.floor((P.h - 2 * m + g) / (h + g)));
    return { pw: P.w, ph: P.h, cols, rows, per: cols * rows, m, g, name: P.name };
  }
  // File d'impression : un composant par copie, dans l'ordre de la liste.
  const queue = () => items.filter((it) => it.on).flatMap((it) => Array(it.copies).fill(it.comp));
  // Répartit la file en pages {m, G, cells} ; `start` cases sautées sur la première planche.
  // En mode « selon la largeur », un groupe par format : sur planche, chaque format sur ses propres planches ;
  // une par page, l'ordre de la liste est gardé (chaque page a la taille de son étiquette).
  function pages() {
    const q = queue();
    if (isAuto() && opts.media !== "single") return packMixed(q);
    const groups = [];
    const single = opts.media === "single";
    for (const comp of q) {
      const m = modelFor(comp);
      let g = single ? groups[groups.length - 1] : groups.find((x) => x.m.id === m.id);
      if (!g || g.m.id !== m.id) { g = { m, comps: [] }; groups.push(g); }
      g.comps.push(comp);
    }
    if (!groups.length) groups.push({ m: model(), comps: [] });
    const out = [];
    groups.forEach((g, gi) => {
      const G = grid(g.m);
      if (!G.per) return;
      const offset = G.single || gi ? 0 : start;
      for (let first = 0; first < offset + g.comps.length; first += G.per) {
        out.push({ m: g.m, G, cells: Array.from({ length: G.per }, (_, k) => {
          const slot = first + k;
          return slot < offset ? { used: true } : (g.comps[slot - offset] ? { comp: g.comps[slot - offset] } : { free: true });
        }) });
      }
    });
    return out;
  }

  // Planche mélangée (mode « selon la largeur » sur feuille) : toutes les largeurs sur les mêmes planches.
  // Rangement par rangées, les plus larges d'abord, puis les petites dans les trous (first-fit decreasing).
  function packMixed(q) {
    const P = PAGES[opts.media], mg = opts.margin, gap = opts.gap;
    const W = P.w - 2 * mg, H = P.h - 2 * mg, eps = 1e-6;
    const G = { pw: P.w, ph: P.h, m: mg, g: gap, name: P.name, mixed: true, per: 1, cols: 0, rows: 0 };
    const list = q.map((comp, i) => ({ comp, m: modelFor(comp), i }))
      .sort((a, b) => b.m.layout.canvas.w - a.m.layout.canvas.w || a.i - b.i);
    const sheets = [];
    const put = (sh, row, it) => {
      const { w, h } = it.m.layout.canvas;
      sh.cells.push({ comp: it.comp, m: it.m, x: mg + row.used, y: mg + row.y, w, h });
      row.used += w + gap;
    };
    const newRow = (sh, h) => { const r = { y: sh.bottom, h, used: 0 }; sh.rows.push(r); sh.bottom += h + gap; return r; };
    for (const it of list) {
      const { w, h } = it.m.layout.canvas;
      if (w > W + eps || h > H + eps) continue;                 // plus grande que la feuille : ignorée
      let done = false;
      for (const sh of sheets) {
        const row = sh.rows.find((r) => h <= r.h + eps && r.used + w <= W + eps);
        if (row) { put(sh, row, it); done = true; break; }
        if (sh.bottom + h <= H + eps) { put(sh, newRow(sh, h), it); done = true; break; }
      }
      if (!done) { const sh = { rows: [], cells: [], bottom: 0 }; sheets.push(sh); put(sh, newRow(sh, h), it); }
    }
    return sheets.map((sh) => ({ m: sh.cells[0].m, G, cells: sh.cells }));
  }

  /* ───────── Composants ───────── */
  async function load() {
    let url = data.componentsUrl;
    if (source === "facades") url = `${data.traysUrl}?storage=${encodeURIComponent($("[data-lp-storage]").value)}`;
    else if (source === "tray") url += `?tray=${$("[data-lp-tray]").value}`;
    else if (source === "new") url += "?source=new";
    else url += `?ids=${(data.ids || []).join(",")}`;
    $("[data-lp-list]").innerHTML = `<p class="lb-hint">Chargement…</p>`;
    const comps = (source === "ids" && !data.ids.length) ? [] : await fetch(url).then((r) => r.json()).catch(() => []);
    items = comps.map((comp) => ({ comp, on: true, copies: 1 }));
    start = 0; page = 0;
    renderList(); render();
  }

  function renderList() {
    const list = $("[data-lp-list]");
    const on = items.filter((i) => i.on).length;
    const quoi = source === "facades" ? "tiroir" : "composant";
    $("[data-lp-count]").textContent = items.length ? `${on} / ${items.length} ${quoi}${items.length > 1 ? "s" : ""}` : `Aucun ${quoi}`;
    $("[data-lp-all]").checked = items.length > 0 && on === items.length;
    $("[data-lp-all]").indeterminate = on > 0 && on < items.length;
    list.innerHTML = items.length ? items.map((it, i) => `
      <div class="lp-item${it.on ? "" : " is-off"}" data-i="${i}">
        <input type="checkbox" ${it.on ? "checked" : ""} aria-label="Imprimer ${esc(it.comp.description)}">
        <span class="lp-item__bar" style="background:${esc(it.comp.category_color)}"></span>
        <span class="lp-item__txt"><span>${esc(it.comp.description || it.comp.lcsc_part_number || "#" + it.comp.id)}</span>
          <span class="mono">${esc([it.comp.lcsc_part_number, it.comp.package, it.comp.location].filter(Boolean).join(" · "))}</span></span>
        <span class="lp-item__copies"><button type="button" data-d="-1" aria-label="Une copie de moins">−</button><span class="mono">${it.copies}</span><button type="button" data-d="1" aria-label="Une copie de plus">+</button></span>
        ${source === "ids" ? `<button type="button" class="lp-item__rm" data-rm aria-label="Retirer de la liste">✕</button>` : ""}
      </div>`).join("")
      : `<p class="lb-hint">${source === "ids" ? "Cherche un composant ci-dessus pour l'ajouter, ou sélectionne des lignes dans la page Stock."
        : source === "facades" ? "Ce meuble n'a pas encore de tiroir." : "Rien à imprimer ici."}</p>`;
  }
  $("[data-lp-list]").addEventListener("click", (e) => {
    const row = e.target.closest("[data-i]"); if (!row) return;
    const it = items[row.dataset.i];
    if (e.target.matches("input")) it.on = e.target.checked;
    else if (e.target.closest("[data-d]")) it.copies = Math.max(1, Math.min(99, it.copies + Number(e.target.closest("[data-d]").dataset.d)));
    else if (e.target.closest("[data-rm]")) { items.splice(row.dataset.i, 1); data.ids = items.map((x) => x.comp.id); }
    else return;
    renderList(); render();
  });
  $("[data-lp-all]").addEventListener("change", (e) => { items.forEach((it) => { it.on = e.target.checked; }); renderList(); render(); });

  /* Recherche pour ajouter un composant à la sélection */
  const searchIn = $("[data-lp-search-input]"), pop = $("[data-lp-search-pop]");
  searchIn.addEventListener("input", async () => {
    const q = searchIn.value.trim().toLowerCase();
    if (q.length < 2) { pop.hidden = true; return; }
    stock ||= await fetch(data.stockUrl).then((r) => r.json()).catch(() => []);
    const have = new Set(items.map((i) => i.comp.id));
    const hits = stock.filter((c) => !have.has(c.id) && [c.description, c.lcsc_part_number, c.manufacture_part_number, c.package]
      .some((v) => (v || "").toLowerCase().includes(q))).slice(0, 8);
    pop.innerHTML = hits.map((c) => `<button type="button" data-id="${c.id}"><span>${esc(c.description || c.lcsc_part_number)}</span><span class="mono">${esc(c.lcsc_part_number || "")}</span></button>`).join("")
      || `<span class="lb-hint">Aucun résultat</span>`;
    pop.hidden = false;
  });
  pop.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-id]"); if (!b) return;
    const [comp] = await fetch(`${data.componentsUrl}?ids=${b.dataset.id}`).then((r) => r.json());
    if (comp) { items.push({ comp, on: true, copies: 1 }); data.ids = items.map((x) => x.comp.id); }
    searchIn.value = ""; pop.hidden = true; searchIn.focus();
    renderList(); render();
  });
  document.addEventListener("pointerdown", (e) => { if (!e.target.closest("[data-lp-search]")) pop.hidden = true; });

  /* ───────── Aperçu ───────── */
  const preview = $("[data-lp-preview]"), stage = $("[data-lp-stage]");
  function render() {
    const all = pages(), q = queue();
    page = Math.max(0, Math.min(page, all.length - 1));
    const cur = all[page];
    const m = cur ? cur.m : model();
    const G = cur ? cur.G : grid(m);
    const formats = new Set(all.flatMap((p) => p.cells.filter((c) => c.comp).map((c) => (c.m || p.m).id))).size;
    // Un seul modèle imposé alors que les bacs n'ont pas tous la même largeur : on le signale.
    const widths = [...new Set(q.filter((c) => c.size).map(width))].sort();
    const hint = $("[data-lp-hint]");
    hint.hidden = isAuto() || source === "facades" || widths.length < 2;
    if (!hint.hidden) $("[data-lp-hint-txt]").textContent =
      `Ces composants sont dans des bacs de ${widths.join(", ").replace(/, (\d)$/, " et $1")} cases, mais tout sort au format « ${m.name} ».`;
    $("[data-lp-model-edit]").href = `/labels/${m.id}/edit`;
    mountScaled($("[data-lp-model-thumb]"), m.layout, q[0] || items[0]?.comp || {}, Math.min(64 / m.layout.canvas.w, 40 / m.layout.canvas.h), {});

    const n = q.length, sheets = all.length;
    if (G.mixed) start = 0;
    $("[data-lp-summary]").textContent = G.mixed ? `${n} étiquette${n > 1 ? "s" : ""} · ${sheets} planche${sheets > 1 ? "s" : ""}`
      : !G.per ? "L'étiquette est plus grande que la page."
      : `${n} étiquette${n > 1 ? "s" : ""} · ${sheets} ${G.single ? "page" : "planche"}${sheets > 1 ? "s" : ""}`
        + (!G.single && sheets ? ` · ${sheets * G.per - start - n} emplacement${sheets * G.per - start - n > 1 ? "s" : ""} libre${sheets * G.per - start - n > 1 ? "s" : ""} à la fin` : "");
    $("[data-lp-print]").disabled = !n || !G.per;
    $("[data-lp-print-lbl]").textContent = n ? `Imprimer ${n} étiquette${n > 1 ? "s" : ""}` : "Imprimer";
    $("[data-lp-page-lbl]").textContent = sheets ? `${G.single ? "Page" : "Planche"} ${page + 1} / ${sheets}` : "Aucune planche";
    $("[data-lp-grid-lbl]").textContent = G.mixed ? `${G.name} · ${formats} format${formats > 1 ? "s" : ""} sur les mêmes planches` : (G.single ? `${fmt(G.pw)} × ${fmt(G.ph)} mm par page` : `${G.name} · ${G.cols} × ${G.rows} = ${G.per} emplacements`)
      + (formats > 1 ? ` · ${m.name} · ${formats} formats` : "");
    root.querySelectorAll("[data-lp-page]").forEach((b) => { b.disabled = sheets < 2; });
    $("[data-lp-sheet-opts]").hidden = G.single;
    $("[data-lp-media-hint]").textContent = G.mixed
      ? "Les différentes largeurs partagent les mêmes planches, rangée par rangée : les plus longues d'abord, les petites comblent les trous."
      : G.single
      ? "Pour une imprimante d'étiquettes : chaque étiquette sort sur sa propre page, au format exact du modèle."
      : "Planche déjà entamée ? Clique dans l'aperçu sur la première étiquette libre : les précédentes sont sautées.";
    $("[data-lp-start]").textContent = !G.single && start ? `Les ${start} premières étiquettes de la planche 1 sont sautées.` : "";

    if (!sheets) { preview.replaceChildren(); return; }
    const sheet = buildPage(cur, { preview: true, firstPage: page === 0 });
    const avail = Math.min(stage.clientWidth - 48, 620);
    const k = Math.min(avail / G.pw, (G.single ? 260 : 900) / G.ph);
    sheet.style.transform = `scale(${k / (96 / 25.4)})`;
    preview.style.width = G.pw * k + "px";
    preview.style.height = G.ph * k + "px";
    preview.replaceChildren(sheet);
    fitAll(sheet);
  }
  // Les étiquettes se mesurent une fois dans le document, chacune avec son propre modèle.
  const fitAll = (host) => host.querySelectorAll(".lp-slot[data-model]").forEach((s) => {
    const l = s.querySelector(".lbl"); if (l) fitLabel(l, byId(s.dataset.model).layout);
  });

  // Une page au format réel (mm). En aperçu, les cases sont cliquables (départ).
  function buildPage({ m, G, cells }, { preview: isPreview, firstPage } = {}) {
    const { w, h } = m.layout.canvas;
    const pageEl = document.createElement("div");
    pageEl.className = "lp-page";
    pageEl.style.cssText = `width:${G.pw}mm;height:${G.ph}mm;`;
    cells.forEach((cell, k) => {
      const c = k % G.cols, r = Math.floor(k / G.cols);
      const cm = cell.m || m;                                   // planche mélangée : chaque case a son modèle
      const slot = document.createElement("div");
      slot.className = "lp-slot" + (cell.used ? " is-used" : cell.free ? " is-free" : "") + (opts.cut && cell.comp ? " is-cut" : "");
      slot.style.cssText = cell.x != null
        ? `left:${cell.x}mm;top:${cell.y}mm;width:${cell.w}mm;height:${cell.h}mm;`
        : `left:${G.m + c * (w + G.g)}mm;top:${G.m + r * (h + G.g)}mm;width:${w}mm;height:${h}mm;`;
      if (cell.comp) { slot.appendChild(renderLabel(cm.layout, cell.comp, {})); slot.dataset.model = cm.id; }
      if (isPreview && firstPage && !G.single && !G.mixed) {
        slot.dataset.slot = k;
        slot.title = k === start ? "Début de l'impression" : "Commencer ici";
        if (k === start) slot.classList.add("is-start");
      }
      pageEl.appendChild(slot);
    });
    return pageEl;
  }
  preview.addEventListener("click", (e) => {
    const s = e.target.closest("[data-slot]"); if (!s) return;
    start = Number(s.dataset.slot);
    render();
  });
  root.querySelectorAll("[data-lp-page]").forEach((b) => b.addEventListener("click", () => { page += Number(b.dataset.lpPage); render(); }));
  new ResizeObserver(() => render()).observe(stage);

  /* ───────── Réglages ───────── */
  function syncSeg(sel, value) { root.querySelectorAll(`${sel} button`).forEach((b) => b.classList.toggle("is-on", b.dataset.v === value)); }
  function setSource(s) {
    if (s === "facades" && !data.facadeModel) {         // le serveur crée le modèle de façade au premier usage
      window.location.href = `?source=facades&storage=${encodeURIComponent($("[data-lp-storage]").value)}`;
      return;
    }
    const avant = source;
    source = s;
    syncSeg("[data-lp-source]", s);
    $("[data-lp-storage]").hidden = s !== "facades";
    // façades ↔ composants : le modèle suit (une étiquette de composant n'a pas les champs d'un tiroir)
    if (s === "facades" && avant !== "facades") $("[data-lp-model]").value = data.facadeModel;
    $("[data-lp-model] optgroup").disabled = s === "facades";      // une façade n'a pas de largeur de bac
    $("[data-lp-tray]").hidden = s !== "tray";
    $("[data-lp-search]").hidden = s !== "ids";
    load();
  }
  $("[data-lp-source]").addEventListener("click", (e) => { const b = e.target.closest("[data-v]"); if (b && b.dataset.v !== source) setSource(b.dataset.v); });
  $("[data-lp-tray]").addEventListener("change", load);
  $("[data-lp-storage]").addEventListener("change", load);
  $("[data-lp-hint-go]").addEventListener("click", () => {
    const sel = $("[data-lp-model]");
    sel.value = "auto:" + (m0Height() <= 15 ? "12" : "29");
    sel.dispatchEvent(new Event("change"));
  });
  const m0Height = () => (byId(pick()) || data.models[0]).layout.canvas.h;
  $("[data-lp-model]").addEventListener("change", () => {
    const v = pick();
    if (v.startsWith("auto:") && !(data.faceModels || {})[v.slice(5)]) {
      // premier usage : le serveur crée les 4 modèles (un par largeur) depuis faces.json
      const u = new URL(window.location.href);
      u.searchParams.set("model", "faces" + v.slice(5));
      u.searchParams.set("source", source);
      if (source === "tray") u.searchParams.set("tray", $("[data-lp-tray]").value);
      if (source === "ids") u.searchParams.set("ids", (data.ids || []).join(","));
      window.location.href = u.toString();
      return;
    }
    start = 0; page = 0; render();
  });
  $("[data-lp-media]").addEventListener("click", (e) => {
    const b = e.target.closest("[data-v]"); if (!b) return;
    opts.media = b.dataset.v; store.set("lp-opts", opts); syncSeg("[data-lp-media]", opts.media); start = 0; page = 0; render();
  });
  root.querySelectorAll("[data-lp-opt]").forEach((i) => {
    const k = i.dataset.lpOpt;
    if (i.type === "checkbox") i.checked = !!opts[k]; else i.value = opts[k];
    i.addEventListener(i.type === "checkbox" ? "change" : "input", () => {
      opts[k] = i.type === "checkbox" ? i.checked : Math.max(0, parseFloat(i.value) || 0);
      store.set("lp-opts", opts); render();
    });
  });
  syncSeg("[data-lp-media]", opts.media);
  if (!$("[data-lp-tray] option") && source === "tray") source = "ids";
  $("[data-lp-source] [data-v='tray']").disabled = !$("[data-lp-tray] option");

  if (data.modelId && !isAuto() && !byId(pick())) $("[data-lp-model]").value = data.modelId;

  /* ───────── Impression ───────── */
  $("[data-lp-print]").addEventListener("click", async () => {
    const all = pages();
    const host = document.createElement("div");
    host.className = "lp-print-root";
    // une page nommée par taille : chaque format sort à sa taille exacte dans la même impression
    const sizes = [...new Set(all.map((p) => `${p.G.pw}x${p.G.ph}`))];
    all.forEach((p) => {
      const el = buildPage(p);
      el.style.page = `lp${sizes.indexOf(`${p.G.pw}x${p.G.ph}`)}`;
      host.appendChild(el);
    });
    const style = document.createElement("style");
    style.textContent = `@page { size: ${all[0].G.pw}mm ${all[0].G.ph}mm; margin: 0; }\n`
      + sizes.map((sz, i) => { const [pw, ph] = sz.split("x"); return `@page lp${i} { size: ${pw}mm ${ph}mm; margin: 0; }`; }).join("\n");
    document.head.appendChild(style);
    document.body.appendChild(host);
    await imagesReady(host);
    fitAll(host);
    const ids = source === "facades" ? [] : [...new Set(queue().map((c) => c.id))];   // le suivi ne concerne que les composants
    window.addEventListener("afterprint", () => {
      host.remove(); style.remove();
      if (opts.mark && ids.length) {
        fetch(data.printedUrl, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ids }) });
      }
    }, { once: true });
    window.print();
  });

  setSource(source);
}
