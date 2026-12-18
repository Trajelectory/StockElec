/* Page « Ajouter un composant » : recherche (réf. ou QR code LCSC), fiche
   trouvée ou saisie manuelle, doublons, case proposée, ajout en série.
   Hook : [data-add]. */

import { supplierFields, supplierName, suppliers } from "./suppliers.js";

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const num = (v) => { const n = parseFloat(String(v ?? "").replace(",", ".")); return isFinite(n) ? n : null; };
const money = (v) => (v === null ? "" : v.toLocaleString("fr-FR", { minimumFractionDigits: 2, maximumFractionDigits: v < 0.1 ? 4 : 2 }));
const cellLabel = (t, idx) => `${t.prefix ? t.prefix + "-" : ""}${t.code}${idx}`;
const SESSION_KEY = "stockelec-add-session";
const CROSS = { found: ["d'après le MPN", "warn", "retrouvée automatiquement : vérifie"], none: ["introuvable", "off", ""],
  error: ["injoignable", "off", "réessaie depuis la fiche"], disabled: ["pas de clé API", "off", "voir Réglages → Intégrations"] };

export function initAdd() {
  const root = document.querySelector("[data-add]");
  if (!root) return;
  const $ = (s, el = root) => el.querySelector(s);
  const $$ = (s, el = root) => [...el.querySelectorAll(s)];
  const form = $("[data-ad-form]");
  const refIn = $("[data-ad-ref]");
  const status = $("[data-ad-status]");
  const field = (name) => form.querySelector(`[name="${name}"]`);
  const qtyIn = $("[data-ad-qty]");
  const priceIn = $("[data-ad-price]");
  const treesel = $("[data-treesel]", form);
  const kicadReady = root.dataset.kicadReady === "1";

  let st = {};   // état de la saisie en cours
  const resetState = () => { st = { mode: "empty", lastRef: "", step: 1, restock: null, cellPicked: false, later: false, place: null }; };
  resetState();

  /* ───────── Champs ───────── */
  const set = (name, val) => {
    const v = val === null || val === undefined ? "" : String(val);
    const el = field(name);
    if (el) el.value = v;
    $$(`[data-bind="${name}"]`, form).forEach((b) => { b.value = v; });
  };
  form.addEventListener("input", (e) => {
    const b = e.target.closest("[data-bind]");
    if (b) {
      field(b.dataset.bind).value = b.value;
      $$(`[data-bind="${b.dataset.bind}"]`, form).forEach((o) => { if (o !== b) o.value = b.value; });
    }
    if (e.target === qtyIn || e.target === priceIn) paintQty();
  });

  const say = (html, tone = "") => { status.hidden = !html; status.className = `ad-status ${tone ? `is-${tone}` : ""}`; status.innerHTML = html; };
  const show = (mode) => {
    st.mode = mode;
    $("[data-ad-empty]").hidden = mode !== "empty";
    form.hidden = mode === "empty";
    $("[data-ad-found]").hidden = mode !== "found";
    $("[data-ad-details]").hidden = mode !== "found";
    $("[data-ad-manual]").hidden = mode !== "manual";
    paintSession();
  };

  /* ───────── Quantité, prix ───────── */
  const paintQty = () => {
    const q = parseInt(qtyIn.value, 10) || 0;
    const p = num(priceIn.value);
    $("[data-ad-value]").textContent = p !== null && q ? `valeur : ${money(q * p)} €` : "";
    if (st.restock) $("[data-ad-after-val]").textContent = `${st.restock.quantity.toLocaleString("fr-FR")} → ${(st.restock.quantity + q).toLocaleString("fr-FR")}`;
    $("[data-ad-submit]").textContent = st.restock ? `Ajouter ${q} pcs au stock` : "Ajouter au stock";
  };
  $$("[data-ad-step]").forEach((b) => b.addEventListener("click", () => {
    const q = parseInt(qtyIn.value, 10) || 0;
    qtyIn.value = Math.max(0, q + Number(b.dataset.adStep) * st.step);
    paintQty();
  }));

  /* ───────── Réappro d'un composant existant ───────── */
  const setRestock = (item) => {
    st.restock = item;
    field("restock_id").value = item ? item.id : "";
    const banner = $("[data-ad-existing]");
    banner.hidden = !item;
    if (item) {
      $("[data-ad-existing-title]").innerHTML = `Déjà dans ton stock : ${item.quantity.toLocaleString("fr-FR")} pcs${item.loc ? `, case <span class="ad-loc">⌖ ${esc(item.loc)}</span>` : ", pas encore rangé"}`
        + (item.lcsc && item.lcsc !== field("lcsc_part_number").value ? ` <span class="mono ad-muted">(${esc(item.lcsc)})</span>` : "");
      $("[data-ad-existing-link]").href = `/component/${item.id}`;
    }
    $("[data-ad-panel-title]").textContent = item ? "Réapprovisionner" : "Mise en stock";
    $("[data-ad-qty-label]").textContent = item ? "Quantité à ajouter" : "Quantité";
    $("[data-ad-after]").hidden = !item;
    $("[data-ad-new-only]").hidden = !!item;
    $("[data-ad-kicad-row]").hidden = !!item;
    $("[data-ad-next]").textContent = item ? "Réapprovisionner et passer au suivant" : "Ajouter et saisir le suivant";
    $("[data-ad-place]").hidden = !!(item && item.loc);
    if (item && !item.loc && !st.place) fetchPlace();
    paintQty();
  };

  /* ───────── Case proposée ───────── */
  const placeBox = $("[data-ad-place-box]");
  const renderGrid = (grid, idx, why) => {
    const t = grid.tray;
    st.place = { tray_id: t.id, idx };
    field("tray_id").value = st.later || !idx ? "" : t.id;
    field("cell_idx").value = st.later || !idx ? "" : idx;
    $("[data-ad-tray]").value = String(t.id);
    $("[data-ad-cell]").textContent = idx ? `⌖ ${cellLabel(t, idx)}` : "plein";
    $("[data-ad-tray-name]").textContent = `${t.storage} · ${t.code}${t.name ? ` · ${t.name}` : ""}`;
    $("[data-ad-why]").textContent = why || "";
    const g = $("[data-ad-grid]");
    g.style.setProperty("--cols", t.cols);
    g.classList.toggle("is-dense", t.cols > 12);
    g.innerHTML = grid.cells.map((c) => {
      const span = `grid-column: span ${c.w}; grid-row: span ${c.h}`;
      if (c.used) return `<span class="ad-cell is-used" style="${span}" title="${esc(`${cellLabel(t, c.idx)} · ${c.desc}`)}">${c.idx}</span>`;
      return `<button type="button" class="ad-cell ${c.idx === idx ? "is-on" : ""}" style="${span}" data-cell="${c.idx}" title="${esc(cellLabel(t, c.idx))} · libre">${c.idx}</button>`;
    }).join("");
    st.grid = grid;
  };
  const renderPlace = (p) => {
    if (!p) {
      placeBox.innerHTML = `<p class="ad-muted">Plus aucune case libre dans tes tiroirs : ajoute un plateau dans le Rangement.</p>`;
      return;
    }
    renderGrid(p.grid, p.idx, p.why);
  };
  const fetchPlace = async () => {
    const u = new URL(root.dataset.placeUrl, location.origin);
    const cat = field("category_id").value;
    if (cat) u.searchParams.set("category_id", cat);
    if (field("category_path").value) u.searchParams.set("category_path", field("category_path").value);
    try { const j = await (await fetch(u)).json(); if (!st.cellPicked) renderPlace(j.place); } catch (e) { /* la case reste vide */ }
  };
  $("[data-ad-grid]").addEventListener("click", (e) => {
    const b = e.target.closest("[data-cell]");
    if (!b) return;
    st.cellPicked = true;
    renderGrid(st.grid, Number(b.dataset.cell), "choisie à la main");
  });
  $("[data-ad-tray]").addEventListener("change", async (e) => {
    const grid = await (await fetch(root.dataset.trayUrl.replace("/0", `/${e.target.value}`))).json();
    const free = grid.cells.find((c) => !c.used);
    st.cellPicked = true;
    renderGrid(grid, free ? free.idx : null, free ? "première case libre de ce tiroir" : "tiroir plein");
  });
  const setLater = (later) => {
    st.later = later;
    placeBox.hidden = later;
    $("[data-ad-place-off]").hidden = !later;
    $("[data-ad-later]").hidden = later;
    field("tray_id").value = later || !st.place?.idx ? "" : st.place.tray_id;
    field("cell_idx").value = later || !st.place?.idx ? "" : st.place.idx;
  };
  $("[data-ad-later]").addEventListener("click", () => setLater(true));
  $("[data-ad-later-undo]").addEventListener("click", () => setLater(false));
  field("category_id").addEventListener("change", () => { if (!st.cellPicked && !st.restock) fetchPlace(); });

  /* ───────── KiCad ───────── */
  const setKicad = (lcsc, passive) => {
    const box = $("[data-ad-kicad]");
    const hint = $("[data-ad-kicad-hint]");
    box.disabled = !lcsc || !kicadReady;
    box.checked = !!lcsc && kicadReady && !passive;
    hint.textContent = !lcsc ? "réf. LCSC nécessaire" : !kicadReady ? "JLC2KiCadLib absent : voir Réglages → KiCad"
      : passive ? "inutile pour un passif courant : les bibliothèques de KiCad suffisent" : "en arrière-plan, avec JLC2KiCadLib";
  };
  const loadCad = async (lcsc, passive) => {
    const box = $("[data-ad-cad]");
    const note = $("[data-ad-cad-note]");
    if (!lcsc) { box.innerHTML = `<span class="ad-muted">Pas de réf. LCSC : pas de génération automatique.</span>`; note.textContent = ""; return; }
    box.innerHTML = `<span class="ad-muted">Vérification chez EasyEDA…</span>`;
    try {
      const j = await (await fetch(`${root.dataset.cadUrl}?ref=${encodeURIComponent(lcsc)}`)).json();
      if (field("lcsc_part_number").value !== lcsc) return;
      const l = j.local || {};
      const line = (ok, name, src) => `<span class="ad-cad__line"><span class="${ok ? "ad-ok" : "ad-off"}">${ok ? "✓" : "–"}</span><span>${name}</span><span class="ad-muted">${src}</span></span>`;
      box.innerHTML = (j.symbol || j.footprint ? `<span class="ad-cad__prev">${j.symbol ? `<img src="${esc(j.symbol)}" alt="Symbole">` : ""}${j.footprint ? `<img src="${esc(j.footprint)}" alt="Empreinte">` : ""}</span>` : "")
        + line(l.symbol || !!j.symbol, "Symbole", l.symbol ? "déjà généré" : j.symbol ? "EasyEDA" : "introuvable")
        + line(l.footprint || !!j.footprint, "Empreinte", l.footprint ? "déjà générée" : j.footprint ? "EasyEDA" : "introuvable")
        + line(l.model_3d, "Modèle 3D", l.model_3d ? "déjà généré" : "selon EasyEDA, vu à la génération");
      note.textContent = l.symbol && l.footprint ? "Déjà dans ta bibliothèque StockElec : pas besoin de régénérer."
        : passive ? "Composant courant : les bibliothèques de KiCad suffisent." : j.symbol ? "Coche la génération dans le panneau : ils arriveront dans ta bibliothèque StockElec." : "";
      if (l.symbol && l.footprint) $("[data-ad-kicad]").checked = false;
    } catch (e) { box.innerHTML = `<span class="ad-muted">EasyEDA injoignable.</span>`; }
  };

  /* ───────── Remplissage ───────── */
  const clearForm = () => {
    form.reset();
    $$('input[type="hidden"]', form).forEach((i) => { i.value = ""; });
    field("attributes").value = "{}";
    treesel?._setCategory("", "");
    $("[data-ad-photo-img]").hidden = true;
    $("[data-ad-photo-empty]").hidden = false;
    $("[data-ad-similar]").hidden = true;
    $("[data-ad-error]").hidden = true;
    st.cellPicked = false;
    st.place = null;
    setLater(false);
    setRestock(null);
  };

  const fill = (j) => {
    clearForm();
    const d = j.data;
    ["source", ...supplierFields(), "mpn", "manufacturer", "package", "description", "description_long", "category_path", "parent_category_id", "parent_category_name", "datasheet_url", "product_url", "image_url", "moq"]
      .forEach((k) => set(k, d[k]));
    field("attributes").value = JSON.stringify(d.attributes || {});
    treesel?._setCategory(d.category_id || "", d.category_path || "");

    const img = $("[data-ad-img]");
    img.innerHTML = d.image_url ? `<img src="${esc(d.image_url)}" alt="">` : `<svg class="icon"><use href="#i-cat-ic"/></svg>`;
    const im = img.querySelector("img");
    if (im) im.onerror = () => { img.innerHTML = `<svg class="icon"><use href="#i-cat-ic"/></svg>`; };
    $("[data-ad-long]").textContent = d.description_long || "";
    $("[data-ad-pills]").innerHTML = [
      d.manufacturer || d.mpn ? `<span class="ad-pill">${esc(d.manufacturer || "")}${d.mpn ? ` · <span class="mono">${esc(d.mpn)}</span>` : ""}</span>` : "",
      d.package ? `<span class="ad-pill">Boîtier <span class="mono">${esc(d.package)}</span></span>` : "",
      d.category_path ? `<span class="ad-pill ad-pill--cat">${esc(d.category_path.replace(/ \/ /g, " › "))}</span>` : "",
    ].join("");

    const cr = d.crossref || {};
    $("[data-ad-refs]").innerHTML = suppliers().map(({ key, name, field: col }) => {
      const ref = d[col];
      let state = ["introuvable", "off", ""];
      if (d.source === key && ref) state = ["récupérée", "ok", key === "lcsc" ? [d.unit_price ? `${money(d.unit_price)} €` : "", d.moq ? `MOQ ${d.moq}` : ""].filter(Boolean).join(" · ") : ""];
      else if (ref && cr[key]) state = CROSS[cr[key]] || state;
      else if (ref) state = ["connue", "ok", ""];
      else if (cr[key]) state = CROSS[cr[key]] || state;
      return `<div class="ad-ref ad-ref--${state[1]}"><span class="ad-ref__top"><b>${name}</b><span class="ad-chip ad-chip--${state[1]}">${state[0]}</span></span>
        <span class="mono">${esc(ref || "—")}</span><span class="ad-muted">${esc(state[2])}</span></div>`;
    }).join("");

    const attrs = Object.entries(d.attributes || {});
    $("[data-ad-attrs]").innerHTML = attrs.length ? attrs.map(([k, v]) => `<div class="ad-attr"><span>${esc(k)}</span><b>${esc(v)}</b></div>`).join("")
      : `<span class="ad-muted">Aucune caractéristique fournie.</span>`;
    $("[data-ad-src]").textContent = d.source ? `récupérées chez ${supplierName(d.source)}` : "";
    $("[data-ad-links]").innerHTML = [d.datasheet_url ? `<a href="${esc(d.datasheet_url)}" target="_blank" rel="noopener">↗ Datasheet</a>` : "",
      d.product_url ? `<a href="${esc(d.product_url)}" target="_blank" rel="noopener">↗ Page produit</a>` : ""].join("");

    // Quantité : celle du sachet scanné, sinon le MOQ
    st.step = d.moq && d.moq > 1 ? d.moq : 1;
    qtyIn.value = j.qr_qty || d.moq || 1;
    $("[data-ad-qty-hint]").textContent = j.qr_qty ? "quantité lue sur le sachet" : d.moq > 1 ? `vendu par ${d.moq} chez ${d.source === "lcsc" ? "LCSC" : "le fournisseur"}` : d.moq ? `MOQ : ${d.moq}` : "";
    priceIn.value = d.unit_price ? String(d.unit_price).replace(".", ",") : "";

    setKicad(d.lcsc_part_number, j.passive);
    loadCad(d.lcsc_part_number, j.passive);
    show("found");
    if (j.existing) setRestock(j.existing);
    else renderPlace(j.place);

    const sim = $("[data-ad-similar]");
    sim.hidden = !(j.similar && j.similar.length);
    if (!sim.hidden) {
      sim.innerHTML = `<span class="ad-similar__ico">!</span><span class="ad-similar__txt">Même valeur et même boîtier déjà en stock :`
        + j.similar.map((s, i) => `<span class="ad-similar__item">${esc(s.description)} <span class="mono">${esc(s.lcsc)}</span> · ${s.quantity} pcs${s.loc ? ` <span class="ad-loc">⌖ ${esc(s.loc)}</span>` : ""}
          <button type="button" class="btn btn--ghost btn--sm" data-sim="${i}">Compléter celui-là</button></span>`).join("")
        + `<span class="ad-muted">Sinon, ajoute-le comme un nouveau composant.</span></span>`;
      sim._items = j.similar;
    }
    paintQty();
  };
  $("[data-ad-similar]").addEventListener("click", (e) => {
    const b = e.target.closest("[data-sim]");
    if (!b) return;
    const sim = $("[data-ad-similar]");
    setRestock(sim._items[b.dataset.sim]);
    sim.hidden = true;
  });

  /* ───────── Recherche ───────── */
  const lookup = async () => {
    const raw = refIn.value.trim();
    if (!raw) return;
    const btn = $("[data-ad-lookup]");
    btn.disabled = true;
    say("Recherche…");
    try {
      const r = await fetch(root.dataset.lookupUrl, { method: "POST", headers: { "Content-Type": "application/x-www-form-urlencoded" }, body: new URLSearchParams({ ref: raw }) });
      const j = await r.json();
      if (!j.ok) {
        say(`<span class="ad-chip ad-chip--danger">${esc(j.error || "Référence introuvable.")}</span> <button type="button" class="ad-link" data-ad-manual-open data-prefill="${esc(j.ref || raw)}">Saisir ce composant à la main</button>`);
        return;
      }
      refIn.value = j.ref;
      st.lastRef = j.ref;
      fill(j);
      const d = j.data, cr = d.crossref || {};
      const chips = [`<span class="ad-chip ad-chip--ok">✓ Trouvé chez ${supplierName(d.source)}</span>`];
      if (j.existing) chips.push(`<span class="ad-chip ad-chip--ok">Déjà en stock</span>`);
      if (j.similar?.length) chips.push(`<span class="ad-chip ad-chip--warn">Même valeur et même boîtier déjà en stock</span>`);
      Object.entries(cr).forEach(([k, s]) => { if (s === "found") chips.push(`<span class="ad-chip ad-chip--warn">${supplierName(k)} : réf. retrouvée d'après le MPN</span>`); });
      if (j.qr_qty) chips.push(`<span class="ad-chip">QR code : ${j.qr_qty} pcs</span>`);
      say(chips.join("") + `<span class="ad-muted ad-status__note">${j.existing ? "mode réapprovisionnement" : j.similar?.length ? "vérifie que ce n'est pas un doublon" : ""}</span>`);
    } catch (e) {
      say(`<span class="ad-chip ad-chip--danger">Erreur réseau.</span>`);
    } finally { btn.disabled = false; }
  };
  $("[data-ad-lookup]").addEventListener("click", lookup);
  refIn.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    e.preventDefault();
    // Deuxième Entrée sur la même réf. (douchette) : on ajoute et on passe au suivant.
    if (st.mode === "found" && refIn.value.trim() === st.lastRef) addNext();
    else lookup();
  });

  /* ───────── Saisie manuelle ───────── */
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-ad-manual-open]");
    if (!b) return;
    clearForm();
    const pre = b.dataset.prefill || "";
    if (pre && !/^C\d+$/i.test(pre)) set("mpn", pre);
    set("source", "manual");
    qtyIn.value = 1;
    st.step = 1;
    $("[data-ad-qty-hint]").textContent = "";
    setKicad("", false);
    show("manual");
    say("");
    fetchPlace();
    $('[data-ad-manual] [data-bind="description"]').focus();
  });
  const photoIn = $("[data-ad-photo-input]");
  const showPhoto = () => {
    const f = photoIn.files[0];
    const img = $("[data-ad-photo-img]");
    img.hidden = !f;
    $("[data-ad-photo-empty]").hidden = !!f;
    if (f) img.src = URL.createObjectURL(f);
  };
  photoIn.addEventListener("change", showPhoto);
  const drop = $("[data-ad-photo]");
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.add("is-over"); }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, (e) => { e.preventDefault(); drop.classList.remove("is-over"); }));
  drop.addEventListener("drop", (e) => {
    const f = [...(e.dataTransfer?.files || [])].find((x) => x.type.startsWith("image/"));
    if (!f) return;
    const dt = new DataTransfer();
    dt.items.add(f);
    photoIn.files = dt.files;
    showPhoto();
  });

  /* ───────── Enregistrement ───────── */
  const valid = () => {
    if (!field("restock_id").value && !field("lcsc_part_number").value && !field("description").value.trim()) {
      const err = $("[data-ad-error]");
      err.hidden = false;
      err.textContent = "Donne au moins une description.";
      return false;
    }
    return true;
  };
  form.addEventListener("submit", (e) => {
    field("ajax").value = "";
    if (!valid()) e.preventDefault();
  });
  const addNext = async () => {
    if (!valid()) return;
    const btn = $("[data-ad-next]");
    btn.disabled = true;
    field("ajax").value = "1";
    const label = $("[data-ad-label]").checked;
    try {
      const r = await fetch(form.action, { method: "POST", body: new FormData(form) });
      const j = await r.json();
      if (!j.ok) { const err = $("[data-ad-error]"); err.hidden = false; err.textContent = j.error || "Pas enregistré."; return; }
      const items = session();
      items.unshift({ id: j.id, d: j.description, ref: j.ref, q: j.added, loc: j.loc, label, created: j.created });
      saveSession(items.slice(0, 50));
      clearForm();
      refIn.value = "";
      show("empty");
      say(`<span class="ad-chip ad-chip--ok">✓ ${esc(j.description || j.ref)} : ${j.created ? "ajouté" : `+${j.added} pcs`}${j.loc ? ` · case ${esc(j.loc)}` : ""}</span>`
        + (j.warning ? `<span class="ad-chip ad-chip--warn">${esc(j.warning)}</span>` : "") + `<a class="ad-link" href="${esc(j.url)}">voir la fiche</a>`, "");
      resetState();
      refIn.focus();
    } catch (e) {
      const err = $("[data-ad-error]"); err.hidden = false; err.textContent = "Erreur réseau : pas enregistré.";
    } finally { btn.disabled = false; field("ajax").value = ""; }
  };
  $("[data-ad-next]").addEventListener("click", addNext);

  /* ───────── Session ───────── */
  function session() { try { return JSON.parse(sessionStorage.getItem(SESSION_KEY) || "[]"); } catch (e) { return []; } }
  function saveSession(items) { try { sessionStorage.setItem(SESSION_KEY, JSON.stringify(items)); } catch (e) { /* navigation privée */ } paintSession(); }
  function paintSession() {
    const items = session();
    const box = $("[data-ad-session]");
    // Page vide : la session prend la place de « Ajoutés récemment » ; sinon, sous la fiche.
    const recent = $("[data-ad-recent]");
    if (st.mode === "empty") { if (box.nextElementSibling !== recent) recent.before(box); recent.hidden = items.length > 0; }
    else if (box.parentElement !== $(".ad-main", form)) $(".ad-main", form).append(box);
    box.hidden = !items.length;
    const toPrint = items.filter((i) => i.label);
    $("[data-ad-session-sum]").textContent = `${items.length} composant${items.length > 1 ? "s" : ""}${toPrint.length ? ` · ${toPrint.length} étiquette${toPrint.length > 1 ? "s" : ""} à imprimer` : ""}`;
    const pr = $("[data-ad-session-print]");
    pr.hidden = !toPrint.length;
    pr.textContent = `Imprimer ${toPrint.length > 1 ? `les ${toPrint.length} étiquettes` : "l'étiquette"}`;
    pr.href = `${root.dataset.printUrl}?ids=${[...new Set(toPrint.map((i) => i.id))].join(",")}`;
    $("[data-ad-session-rows]").innerHTML = items.map((i) => `
      <a class="ad-srow" href="/component/${i.id}">
        <span class="ad-srow__name">${esc(i.d || "—")} <span class="mono ad-muted">${esc(i.ref)}</span></span>
        <span class="mono">${i.created ? "" : "+"}${i.q}</span>
        <span>${i.loc ? `<span class="ad-loc">⌖ ${esc(i.loc)}</span>` : `<span class="ad-loc ad-loc--none">à ranger</span>`}</span>
        <span class="ad-muted">${i.label ? "à imprimer" : "—"}</span></a>`).join("");
  }
  $("[data-ad-session-print]").addEventListener("click", () => saveSession(session().map((i) => ({ ...i, label: false }))));
  $("[data-ad-session-clear]").addEventListener("click", () => saveSession([]));

  show("empty");
}
