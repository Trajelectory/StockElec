/* Page d'édition d'un composant (templates/stock/edit.html).

   Organisation :
   - createTracker  : suivi des modifications (badges, Rétablir, compteur,
                      récapitulatif, sommaire, alerte en quittant la page)
   - initAttributes : caractéristiques éditables (ajout, suppression, glisser)
   - initPhoto      : photo (fichier, glisser-déposer, coller, photo fournisseur)
   - initSuppliers  : vérification fournisseur + suggestions à appliquer
   - initHints / initPreview / initCompleteness : retours en direct
   - initToc / initKeyboard

   Les champs suivis portent data-track (libellé) et data-orig (valeur en base).
   Les blocs plus riches (caractéristiques, photo) s'enregistrent comme
   « groupes » auprès du tracker. */

import { supplier, supplierFields, supplierName } from "./suppliers.js";

const $ = (sel, el = document) => el.querySelector(sel);
const $$ = (sel, el = document) => [...el.querySelectorAll(sel)];
const short = (s, n = 60) => (s.length > n ? `${s.slice(0, n - 1)}…` : s);
const show = (s) => (s === "" ? "vide" : short(s));
const parsePrice = (s) => {
  const n = parseFloat(String(s).replace(/\s|€/g, "").replace(",", "."));
  return Number.isFinite(n) ? n : null;
};
const formatEur = (n) => `${n.toFixed(2).replace(".", ",")} €`;

function setValue(el, value) {
  el.value = value;
  el.dispatchEvent(new Event("input", { bubbles: true }));
}

export function initComponentEdit() {
  const root = $("[data-ce]");
  if (!root) return;
  const form = $("#ce-form", root);
  const tracker = createTracker(root, form);
  const attrs = initAttributes(root, tracker);
  const photo = initPhoto(root, tracker);
  initSuppliers(root, form, { attrs, photo });
  initHints(root, form);
  initPreview(root, form);
  initCompleteness(root, form, { tracker, photo, attrs });
  initToc(root);
  initKeyboard(root, form);
  tracker.refresh();
}

/* ───────────────────────── Suivi des modifications ───────────────────────── */
function createTracker(root, form) {
  const fields = $$("[data-track]", form);
  const groups = [];
  const listeners = [];
  const counter = $("[data-dirty]", root);
  const list = $("[data-changes]", root);
  const empty = $("[data-changes-empty]", root);
  let leaving = false;

  const categoryLabel = () => $("[data-treesel-label]", root)?.textContent.trim() ?? "";

  function describe(el) {
    if (el.name === "category_id") {
      return { label: el.dataset.track, from: el.dataset.origLabel, to: categoryLabel() };
    }
    return { label: el.dataset.track, from: show(el.dataset.orig), to: show(el.value) };
  }

  function reset(el) {
    if (el.name === "category_id") {
      $("[data-treesel]", root)._setCategory(el.dataset.orig, el.dataset.origLabel);
    } else {
      setValue(el, el.dataset.orig);
    }
  }

  // Badge + bouton Rétablir de chaque champ
  fields.forEach((el) => {
    const box = el.closest("[data-field]");
    $("[data-undo]", box)?.addEventListener("click", () => { reset(el); el.focus?.(); });
  });

  function refresh() {
    const changes = [];
    const perSection = {};
    fields.forEach((el) => {
      const changed = el.value !== el.dataset.orig;
      const box = el.closest("[data-field]");
      box.classList.toggle("is-changed", changed);
      $("[data-chg-tag]", box).hidden = !changed;
      const undo = $("[data-undo]", box);
      undo.hidden = !changed;
      undo.textContent = `↺ Rétablir${el.dataset.orig ? ` « ${short(describe(el).from, 30)} »` : ""}`;
      if (changed) {
        changes.push(describe(el));
        const sec = el.closest("[data-sec]")?.dataset.sec;
        perSection[sec] = (perSection[sec] || 0) + 1;
      }
    });
    groups.forEach((g) => {
      const change = g.change();
      g.mark(Boolean(change));
      if (change) {
        changes.push(change);
        perSection[g.section] = (perSection[g.section] || 0) + 1;
      }
    });

    counter.hidden = changes.length === 0;
    $("[data-dirty-count]", counter).textContent = changes.length === 1
      ? "1 modification non enregistrée" : `${changes.length} modifications non enregistrées`;

    list.replaceChildren(...changes.map(({ label, from, to }) => {
      const li = document.createElement("li");
      const k = Object.assign(document.createElement("span"), { className: "ce-changes__k", textContent: label });
      const a = Object.assign(document.createElement("span"), { className: "ce-changes__from", textContent: from });
      const b = Object.assign(document.createElement("span"), { className: "ce-changes__to", textContent: to });
      li.append(k, a, b);
      return li;
    }));
    empty.hidden = changes.length > 0;

    $$("[data-toc]", root).forEach((a) => {
      const n = perSection[a.dataset.toc] || 0;
      const sec = $(`[data-sec="${a.dataset.toc}"]`, root);
      a.classList.toggle("is-changed", n > 0);
      a.classList.toggle("has-error", Boolean(sec && $(".has-error", sec)));
      $("[data-toc-n]", a).textContent = n || "";
    });
    listeners.forEach((fn) => fn());
    return changes.length;
  }

  form.addEventListener("input", refresh);
  form.addEventListener("change", refresh);

  // Alerte en quittant la page avec des modifications ; pas pour un envoi volontaire
  form.addEventListener("submit", () => { leaving = true; });
  $$("form", root).filter((f) => f !== form).forEach((f) =>
    f.addEventListener("submit", (e) => { if (!e.defaultPrevented) leaving = true; }));
  window.addEventListener("beforeunload", (e) => {
    if (!leaving && refresh() > 0) e.preventDefault();
  });

  return {
    refresh,
    /** g = { section, change(): {label, from, to} | null, mark(changed) } */
    addGroup(g) { groups.push(g); },
    /** fn est appelée après chaque mise à jour (saisie, lignes, photo…) */
    onRefresh(fn) { listeners.push(fn); },
  };
}

/* ───────────────────────── Caractéristiques ───────────────────────── */
function initAttributes(root, tracker) {
  const box = $("[data-attrs]", root);
  const template = $("[data-attr-template]", root);
  const original = JSON.parse(box.dataset.orig || "[]");
  const tag = $("[data-attrs-tag]", root);
  const undo = $("[data-attrs-undo]", root);

  const rows = () => $$("[data-attr]", box);
  const pairs = () => rows()
    .map((r) => $$("input", r).map((i) => i.value.trim()))
    .filter(([k, v]) => k || v);

  function addRow(key = "", value = "") {
    const row = template.content.firstElementChild.cloneNode(true);
    const [k, v] = $$("input", row);
    k.value = key;
    v.value = value;
    box.append(row);
    return row;
  }

  function setRows(list) {
    rows().forEach((r) => r.remove());
    list.forEach(([k, v]) => addRow(k, v));
    tracker.refresh();
  }

  $("[data-attr-add]", root).addEventListener("click", () => {
    $("input", addRow()).focus();
    tracker.refresh();
  });
  box.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-attr-remove]");
    if (!btn) return;
    btn.closest("[data-attr]").remove();
    tracker.refresh();
  });
  undo.addEventListener("click", () => setRows(original));

  // Réordonnancement : seule la poignée démarre le glisser (le texte reste sélectionnable)
  let dragged = null;
  box.addEventListener("pointerdown", (e) => {
    const row = e.target.closest("[data-attr]");
    if (row) row.draggable = Boolean(e.target.closest(".ce-attr__grip"));
  });
  box.addEventListener("dragstart", (e) => {
    dragged = e.target.closest("[data-attr]");
    dragged?.classList.add("is-dragging");
    e.dataTransfer.effectAllowed = "move";
  });
  box.addEventListener("dragover", (e) => {
    if (!dragged) return;
    e.preventDefault();
    const over = e.target.closest("[data-attr]");
    if (!over || over === dragged) return;
    const after = e.clientY > over.getBoundingClientRect().top + over.offsetHeight / 2;
    over[after ? "after" : "before"](dragged);
  });
  box.addEventListener("dragend", () => {
    dragged?.classList.remove("is-dragging");
    dragged = null;
    tracker.refresh();
  });

  tracker.addGroup({
    section: "carac",
    change() {
      const now = pairs();
      if (JSON.stringify(now) === JSON.stringify(original)) return null;
      return { label: "Caractéristiques", from: `${original.length} ligne(s)`, to: `${now.length} ligne(s)` };
    },
    mark(changed) { tag.hidden = !changed; undo.hidden = !changed; },
  });

  return {
    count: () => pairs().length,
    keys: () => new Set(pairs().map(([k]) => k.toLowerCase())),
    add: (list) => { list.forEach(([k, v]) => addRow(k, v)); tracker.refresh(); },
    replace: setRows,
  };
}

/* ───────────────────────── Photo ───────────────────────── */
function initPhoto(root, tracker) {
  const boxImg = $("[data-photo-box]", root);
  const img = $("[data-photo-img]", root);
  const input = $("[data-photo-input]", root);
  const urlField = $("[data-photo-url]", root);
  const removeField = $("[data-photo-remove]", root);
  const drop = $("[data-photo-drop]", root);
  const status = $("[data-photo-status]", root);
  const clearBtn = $("[data-photo-clear]", root);
  const origSrc = boxImg.dataset.origSrc;
  const fallback = boxImg.dataset.fallback;
  let mode = "orig";          // orig | file | supplier | removed
  let objectUrl = null;

  function preview(src) {
    img.classList.toggle("is-cat", !src);
    img.src = src || fallback;
  }

  function setMode(next, src, message = "") {
    if (objectUrl && next !== "file") { URL.revokeObjectURL(objectUrl); objectUrl = null; }
    mode = next;
    if (next !== "file") input.value = "";
    urlField.value = next === "supplier" ? src : "";
    removeField.value = next === "removed" ? "1" : "";
    preview(next === "removed" ? "" : src);
    clearBtn.disabled = next === "removed" || (next === "orig" && !origSrc);
    status.textContent = message;
    tracker.refresh();
  }

  function useFile(file) {
    if (!file || !file.type.startsWith("image/")) {
      status.textContent = "Ce fichier n'est pas une image.";
      return;
    }
    const dt = new DataTransfer();
    dt.items.add(file);
    input.files = dt.files;
    if (objectUrl) URL.revokeObjectURL(objectUrl);
    objectUrl = URL.createObjectURL(file);
    setMode("file", objectUrl, `Nouvelle photo : ${file.name}`);
  }

  input.addEventListener("change", () => useFile(input.files[0]));
  ["dragenter", "dragover"].forEach((t) => drop.addEventListener(t, (e) => {
    e.preventDefault();
    drop.classList.add("is-over");
  }));
  ["dragleave", "drop"].forEach((t) => drop.addEventListener(t, () => drop.classList.remove("is-over")));
  drop.addEventListener("drop", (e) => { e.preventDefault(); useFile(e.dataTransfer.files[0]); });
  document.addEventListener("paste", (e) => {
    const file = [...(e.clipboardData?.files || [])].find((f) => f.type.startsWith("image/"));
    if (file) { e.preventDefault(); useFile(file); }
  });
  clearBtn.addEventListener("click", () => setMode("removed", "", "La photo sera retirée à l'enregistrement."));
  $("[data-photo-undo]", root).addEventListener("click", () => setMode("orig", origSrc));

  const labels = { orig: origSrc ? "actuelle" : "aucune", file: "nouveau fichier", supplier: "photo fournisseur", removed: "retirée" };
  tracker.addGroup({
    section: "photo",
    change: () => (mode === "orig" ? null : { label: "Photo", from: labels.orig, to: labels[mode] }),
    mark(changed) {
      $("[data-photo-tag]", root).hidden = !changed;
      $("[data-photo-undo]", root).hidden = !changed;
    },
  });

  return {
    hasPhoto: () => mode === "file" || mode === "supplier" || (mode === "orig" && Boolean(origSrc)),
    useSupplier: (url) => setMode("supplier", url, "La photo du fournisseur sera téléchargée à l'enregistrement."),
  };
}

/* ───────────────────────── Fournisseurs ───────────────────────── */
// Champs comparés avec la réponse du fournisseur : [nom du champ, libellé]
const SUGGESTED_FIELDS = [
  ["mpn", "Réf. fabricant"], ["manufacturer", "Fabricant"], ["package", "Boîtier"],
  ["description", "Description courte"], ["description_long", "Description longue"],
  ["datasheet_url", "Datasheet"], ["product_url", "Page produit"],
  ["unit_price", "Prix unitaire"], ["moq", "MOQ"],
];

function initSuppliers(root, form, { attrs, photo }) {
  const urlTemplate = root.dataset.supplierUrl;
  const mpn = form.elements.mpn;
  const panel = $("[data-suggest]", root);
  const rowTemplate = $("[data-suggest-row]", root);
  const cache = {};            // "source|ref" -> data
  let pending = [];            // suggestions affichées : [{ checkbox, apply }]

  async function query(source, { ref, byMpn }) {
    const key = `${source}|${ref || `mpn:${byMpn}`}`;
    if (cache[key]) return cache[key];
    const params = new URLSearchParams(ref ? { ref } : { mpn: byMpn });
    const res = await fetch(`${urlTemplate.replace("__SRC__", source)}?${params}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const json = await res.json();
    if (json.found) cache[key] = json;
    return json;
  }

  function buttonLabel(row) {
    const input = $("[data-sup-input]", row);
    $("[data-sup-check]", row).textContent = !input.value.trim() && mpn.value.trim() ? "Chercher par MPN" : "Vérifier";
  }

  $$("[data-sup]", root).forEach((row) => {
    const source = row.dataset.sup;
    const input = $("[data-sup-input]", row);
    const button = $("[data-sup-check]", row);
    const status = $("[data-sup-status]", row);
    buttonLabel(row);
    input.addEventListener("input", () => { buttonLabel(row); status.textContent = ""; status.className = "ce-sup__status"; });
    mpn.addEventListener("input", () => buttonLabel(row));

    button.addEventListener("click", async () => {
      const ref = input.value.trim();
      const byMpn = mpn.value.trim();
      if (!ref && !byMpn) { setStatus(status, "err", "Saisis une référence ou un MPN."); return; }
      button.disabled = true;
      setStatus(status, "", ref ? "Vérification…" : "Recherche par MPN…");
      try {
        const res = await query(source, { ref, byMpn: ref ? "" : byMpn });
        if (!res.found) { setStatus(status, "err", res.error || "Introuvable."); return; }
        const found = res.data[supplier(source)?.field];
        if (!ref && found) setValue(input, found);
        const who = [res.data.mpn, res.data.manufacturer].filter(Boolean).join(" · ");
        setStatus(status, "ok", `✓ Trouvé${who ? ` : ${who}` : ""}`);
        showSuggestions(source, res.data);
      } catch {
        setStatus(status, "err", "Fournisseur injoignable. Réessaie plus tard.");
      } finally {
        button.disabled = false;
      }
    });
  });

  function setStatus(el, kind, text) {
    el.className = `ce-sup__status${kind ? ` is-${kind}` : ""}`;
    el.textContent = text;
  }

  /* Suggestions : tout ce qui diffère. Coché par défaut si le champ est vide. */
  function showSuggestions(source, data) {
    pending = [];
    const list = $("[data-suggest-list]", panel);
    list.replaceChildren();

    const add = (label, current, proposed, apply) => {
      const row = rowTemplate.content.firstElementChild.cloneNode(true);
      const checkbox = $("input", row);
      checkbox.checked = current === "" || current === "aucune";
      $("[data-k]", row).textContent = label;
      $("[data-old]", row).textContent = show(current);
      $("[data-new]", row).textContent = short(proposed, 90);
      list.append(row);
      pending.push({ checkbox, apply });
    };

    SUGGESTED_FIELDS.forEach(([name, label]) => {
      const el = form.elements[name];
      let proposed = data[name];
      if (proposed === null || proposed === undefined || proposed === "") return;
      if (name === "unit_price") proposed = Number(proposed).toFixed(4).replace(".", ",");
      proposed = String(proposed).trim();
      const same = name === "unit_price"
        ? parsePrice(el.value) === parsePrice(proposed)
        : el.value.trim().toLowerCase() === proposed.toLowerCase();
      if (!same) add(label, el.value.trim(), proposed, () => setValue(el, proposed));
    });

    const cat = data.category;
    const catInput = form.elements.category_id;
    if (cat && String(cat.id) !== catInput.value) {
      add("Catégorie", $("[data-treesel-label]", root).textContent.trim(), cat.path,
        () => $("[data-treesel]", root)._setCategory(String(cat.id), cat.path));
    }

    const known = attrs.keys();
    const missing = (data.attributes || []).filter(([k]) => !known.has(k.toLowerCase()));
    if (missing.length) {
      add("Caractéristiques", `${attrs.count()} ligne(s)`, `+ ${missing.map(([k]) => k).join(", ")}`,
        () => attrs.add(missing));
    }

    if (data.image_url && !photo.hasPhoto()) {
      add("Photo", "aucune", `Photo ${supplierName(source)}`, () => photo.useSupplier(data.image_url));
    }

    const n = pending.length;
    $("[data-suggest-title]", panel).textContent = n
      ? `${supplierName(source)} peut compléter ${n} champ${n > 1 ? "s" : ""}`
      : `${supplierName(source)} : rien à compléter`;
    $("[data-suggest-apply]", panel).hidden = n === 0;
    panel.hidden = false;
  }

  $("[data-suggest-apply]", panel).addEventListener("click", () => {
    pending.filter((p) => p.checkbox.checked).forEach((p) => p.apply());
    panel.hidden = true;
  });
  $("[data-suggest-dismiss]", panel).addEventListener("click", () => { panel.hidden = true; });

  // Raccourcis qui ont besoin de la fiche LCSC
  async function lcscData() {
    const ref = form.elements.lcsc_part_number.value.trim();
    if (!ref) return null;
    const res = await query("lcsc", { ref });
    return res.found ? res.data : null;
  }

  async function withLcsc(button, action) {
    button.disabled = true;
    try {
      const data = await lcscData();
      if (data) action(data);
    } catch {
      /* fournisseur injoignable : le bouton reste utilisable */
    } finally {
      button.disabled = false;
    }
  }

  const reload = $("[data-attrs-reload]", root);
  reload.addEventListener("click", () => withLcsc(reload, (d) => {
    if (d.attributes?.length) attrs.replace(d.attributes);
  }));
  const usePhoto = $("[data-photo-supplier]", root);
  usePhoto.addEventListener("click", () => withLcsc(usePhoto, (d) => {
    if (d.image_url) photo.useSupplier(d.image_url);
  }));
  form.elements.lcsc_part_number.addEventListener("input", (e) => {
    const has = Boolean(e.target.value.trim());
    reload.disabled = !has;
    usePhoto.disabled = !has;
  });
}

/* ───────────────────────── Aides de saisie ───────────────────────── */
function initHints(root, form) {
  const el = form.elements;
  const qtyHint = $("[data-qty-hint]", root);
  const minHint = $("[data-min-hint]", root);
  const valueHint = $("[data-value-hint]", root);
  const count = $("[data-count]", root);

  function update() {
    const qty = parseInt(el.quantity.value, 10);
    const orig = parseInt(el.quantity.dataset.orig, 10) || 0;
    const min = parseInt(el.min_stock.value, 10) || 0;
    const price = parsePrice(el.unit_price.value);

    qtyHint.textContent = Number.isInteger(qty) && qty !== orig
      ? `${orig} → ${qty} : un mouvement « Ajustement manuel » sera enregistré.` : "";
    if (Number.isInteger(qty)) {
      const state = qty <= 0 ? ["Rupture", "is-out"] : (min > 0 && qty <= min ? ["Stock bas", "is-low"] : ["OK", "is-ok"]);
      minHint.innerHTML = "";
      minHint.append(min > 0 ? `Alerte quand ≤ ${min}. Actuellement : ` : "Pas d'alerte. Actuellement : ",
        Object.assign(document.createElement("span"), { className: state[1], textContent: state[0] }));
    }
    valueHint.textContent = price !== null && Number.isInteger(qty) ? `Valeur du stock : ${formatEur(price * qty)}` : "";
    if (count) count.textContent = `${el.description.value.length} / ${count.dataset.count}`;
  }

  // Boîtier / catégorie en un clic
  $$("[data-fill]", root).forEach((chip) => chip.addEventListener("click", () => setValue(el[chip.dataset.fill], chip.dataset.value)));
  $$("[data-cat-id]", root).forEach((chip) => chip.addEventListener("click", () =>
    $("[data-treesel]", root)._setCategory(chip.dataset.catId, chip.dataset.catPath)));

  // Boutons « ouvrir » des URL
  $$("[data-url-open]", root).forEach((a) => {
    const input = a.parentElement.querySelector("input");
    input.addEventListener("input", () => {
      const ok = /^https?:\/\//i.test(input.value.trim());
      a.hidden = !ok;
      if (ok) a.href = input.value.trim();
    });
  });

  form.addEventListener("input", update);
  update();
}

/* ───────────────────────── Aperçu ───────────────────────── */
function initPreview(root, form) {
  const el = form.elements;
  const pv = Object.fromEntries($$("[data-pv]", root).map((n) => [n.dataset.pv, n]));

  function update() {
    const desc = el.description.value.trim();
    const meta = [el.lcsc_part_number.value.trim(), el.package.value.trim()].filter(Boolean).join(" · ");
    const qty = parseInt(el.quantity.value, 10) || 0;
    const min = parseInt(el.min_stock.value, 10) || 0;
    pv.desc.textContent = desc || el.mpn.value.trim() || "Sans description";
    pv.meta.textContent = meta || "—";
    pv.qty.textContent = qty;
    pv.qty.className = `mono ce-pv-row__qty ${qty <= 0 ? "is-out" : (min > 0 && qty <= min ? "is-low" : "is-ok")}`;
    pv.title.textContent = el.mpn.value.trim() || el.lcsc_part_number.value.trim() || desc || "—";
    pv.desc2.textContent = desc;
    pv.meta2.textContent = meta;
  }
  form.addEventListener("input", update);
  update();
}

/* ───────────────────────── Complétude ───────────────────────── */
function initCompleteness(root, form, { tracker, photo, attrs }) {
  const el = form.elements;
  const filled = (name) => Boolean(el[name].value.trim());
  const kicad = (key) => root.dataset[key] === "1";
  const checks = [
    ["description", () => filled("description")],
    ["MPN", () => filled("mpn")],
    ["fabricant", () => filled("manufacturer")],
    ["boîtier", () => filled("package")],
    ["catégorie", () => filled("category_id")],
    ["réf. fournisseur", () => supplierFields().some(filled)],
    ["datasheet", () => filled("datasheet_url")],
    ["photo", () => photo.hasPhoto()],
    ["caractéristiques", () => attrs.count() > 0],
    ["symbole KiCad", () => kicad("hasSymbol")],
    ["empreinte KiCad", () => kicad("hasFootprint")],
    ["modèle 3D", () => kicad("hasModel")],
  ];

  function update() {
    const missing = checks.filter(([, ok]) => !ok()).map(([name]) => name);
    const pct = Math.round(((checks.length - missing.length) / checks.length) * 100);
    $("[data-complete-pct]", root).textContent = `${pct} %`;
    $("[data-complete-bar]", root).style.width = `${pct}%`;
    $("[data-complete-missing]", root).textContent = missing.length ? `Manque : ${missing.join(", ")}.` : "Rien ne manque.";
  }
  tracker.onRefresh(update);
}

/* ───────────────────────── Sommaire ───────────────────────── */
// Section active = la dernière dont le haut a dépassé le tiers de l'écran,
// ou la dernière section quand on est tout en bas de la page.
function initToc(root) {
  const sections = $$("[data-sec]", root);
  const links = new Map($$("[data-toc]", root).map((a) => [a.dataset.toc, a]));
  let scheduled = false;

  function update() {
    scheduled = false;
    const atBottom = window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4;
    const line = window.innerHeight / 3;
    const current = atBottom ? sections.at(-1)
      : sections.filter((s) => s.getBoundingClientRect().top <= line).at(-1) || sections[0];
    links.forEach((a, key) => a.classList.toggle("is-active", key === current.dataset.sec));
  }
  window.addEventListener("scroll", () => {
    if (!scheduled) { scheduled = true; requestAnimationFrame(update); }
  }, { passive: true });
  update();
}

/* ───────────────────────── Clavier ───────────────────────── */
function initKeyboard(root, form) {
  document.addEventListener("keydown", (e) => {
    if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "s") {
      e.preventDefault();
      form.requestSubmit();
      return;
    }
    if (e.key !== "Escape") return;
    const inField = e.target.closest("input, textarea, select");
    const panelOpen = $("[data-treesel-panel]:not([hidden])", root);
    if (inField) { e.target.blur(); return; }
    if (!panelOpen) window.location.href = root.dataset.detailUrl;
  });
}
