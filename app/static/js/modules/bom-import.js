/* Import de BOM : dépôt du CSV, analyse, aperçu des pièces chez le fournisseur,
   choix des quantités, puis création des fiches et réapprovisionnement en un envoi. */

const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nb = (n) => Number(n).toLocaleString("fr-FR");
const money = (v, cur) => (v == null ? "—" : `${v < 0.1 ? v.toFixed(4) : v < 10 ? v.toFixed(3) : v.toFixed(2)}`.replace(".", ",") + ` ${cur || "$"}`);
const isLcsc = (s) => /^C\d{2,}$/i.test((s || "").trim());
const refsTxt = (refs) => (refs.length > 4 ? `${refs.slice(0, 3).join(" ")} +${refs.length - 3}` : refs.join(" ")) || "—";

export function initBomImport() {
  const root = document.querySelector("[data-bi]");
  if (!root) return;
  const D = root.dataset;
  const $ = (s) => root.querySelector(s);
  const drop = $("[data-bi-drop]"), input = $("[data-bi-input]");
  let data = null;               // {new, stock, no_ref} enrichis de l'état de chaque ligne
  let mode = "bom", filter = null, seq = 0;

  /* ── Quantités ── */
  const boards = () => Math.max(1, parseInt($("[data-bi-boards]").value, 10) || 1);
  const qtyFor = (item) => (mode === "zero" ? 0 : mode === "boards" ? item.qty * boards() : item.qty);
  const resetQty = () => { for (const k of ["new", "stock", "no_ref"]) data[k].forEach((it) => { it.set = qtyFor(it); }); };

  /* ── Rendu ── */
  const thumb = (img, icon) => `<span class="bi-th">${img ? `<img src="${esc(img)}" alt="" loading="lazy" data-fallback="${esc(icon)}">` : `<img class="is-cat" src="${esc(icon)}" alt="">`}</span>`;
  const qtyInput = (k, i, it) => `<input class="bi-qty" type="number" min="0" value="${it.set}" data-q="${k}:${i}" aria-label="Quantité">`;
  const check = (k, i, it) => `<input type="checkbox" data-c="${k}:${i}" ${it.on ? "checked" : ""} aria-label="Inclure">`;

  const newRow = (it, i) => {
    const p = it.preview;
    const name = p?.ok ? `<b>${esc(p.mpn || it.part)} <span class="bi-hint">${esc(p.manufacturer)}</span></b>
        <span>${esc([p.description, p.package].filter(Boolean).join(" · "))}${p.datasheet_url ? ` · <a class="bi-ds" href="${esc(p.datasheet_url)}" target="_blank" rel="noopener">PDF</a>` : ""}</span>`
      : `<b>${esc(it.value || it.part)}</b><span class="${p ? "" : "bi-wait"}">${p ? "fiche fournisseur indisponible : créée avec la valeur de la BOM" : "lecture de la fiche…"}${it.footprint ? ` · ${esc(it.footprint)}` : ""}</span>`;
    const price = p?.ok ? `${money(p.price, p.currency)}<span class="bi-small">${p.stock == null ? "" : `${nb(p.stock)} dispo`}</span>` : "—";
    return `<div class="bi-row ${it.on ? "" : "is-off"}">${check("new", i, it)}${thumb(p?.image_url, it.icon)}
      <span class="bi-name">${name}</span><span class="bi-mono" title="${esc(it.refs.join(" "))}">${esc(refsTxt(it.refs))}</span>
      <span class="bi-mono">${p?.product_url ? `<a href="${esc(p.product_url)}" target="_blank" rel="noopener">${esc(it.part)}</a>` : esc(it.part)}</span>
      <span class="bi-mono">${price}</span>${qtyInput("new", i, it)}</div>`;
  };

  const stockRow = (it, i) => `<div class="bi-row ${it.on ? "" : "is-off"}">${check("stock", i, it)}${thumb(it.image, it.icon)}
      <span class="bi-name"><b><a href="${esc(it.url)}">${esc(it.name)}</a>${it.stock === 0 ? ' <span class="bi-pill bi-pill--zero">à 0</span>' : ""}</b><span>${esc(it.sub)}</span></span>
      <span class="bi-mono" title="${esc(it.refs.join(" "))}">${esc(refsTxt(it.refs))}</span>
      <span>${it.loc ? `<span class="bi-loc">⌖ ${esc(it.loc)}</span>` : '<span class="bi-hint">à ranger</span>'}</span>
      <span class="bi-mono bi-arrow">${it.on && it.set > 0 ? `${nb(it.stock)} → <em>${nb(it.stock + it.set)}</em>` : nb(it.stock)}</span>${qtyInput("stock", i, it)}</div>`;

  const noRefRow = (it, i) => {
    const p = it.preview;
    const res = it.results;
    return `<div class="bi-nr">${thumb(p?.ok ? p.image_url : null, it.icon)}
      <span class="bi-name"><b>${esc(p?.ok ? p.mpn || it.ref : it.value || "Sans valeur")} ${p?.ok ? `<span class="bi-hint">${esc(it.ref.toUpperCase())}</span>` : ""}</b>
        <span>${esc([refsTxt(it.refs), p?.ok ? p.description : it.footprint].filter(Boolean).join(" · "))}</span></span>
      <span class="bi-nr__act">
        <input type="text" placeholder="réf. LCSC" value="${esc(it.ref)}" data-r="${i}" class="${p?.ok ? "is-ok" : ""}" spellcheck="false">
        <button type="button" class="btn btn--ghost btn--sm" data-s="${i}">Chercher chez LCSC</button>
        ${p?.ok ? qtyInput("no_ref", i, it) : ""}
      </span>
      ${res ? `<div class="bi-res">${res.error ? `<span class="bi-hint">${esc(res.error)}</span>`
        : res.rows == null ? '<span class="bi-hint">Recherche chez LCSC…</span>'
        : !res.rows.length ? '<span class="bi-hint">Rien trouvé : essaie la référence fabricant.</span>'
        : res.rows.map((r) => `<div class="bi-res__row"><span class="bi-name"><b>${esc(r.mpn || r.lcsc)} <span class="bi-hint">${esc(r.lcsc)}</span></b><span>${esc([r.manufacturer, r.package, r.description].filter(Boolean).join(" · "))}</span></span>
            <span class="bi-mono">${money(r.price, r.currency)}</span><span class="bi-mono bi-hint">${r.stock == null ? "" : `${nb(r.stock)} dispo`}</span>
            <button type="button" class="btn btn--sm" data-pick="${i}:${esc(r.lcsc)}">Choisir</button></div>`).join("")}</div>` : ""}
    </div>`;
  };

  const section = (key, title, count, tone, hint, head, body, extra = "") => `<section class="bi-sec" data-sec="${key}">
      <div class="bi-sec__head"><b>${title}</b><span class="bi-count ${tone}">${count}</span>${extra}<span class="bi-hint">${hint}</span></div>${head}${body}</section>`;
  const th = (cols) => `<div class="bi-row bi-row--th"><span></span><span></span>${cols.map((c) => `<span>${c}</span>`).join("")}</div>`;

  function render() {
    const zero = data.stock.filter((s) => s.stock === 0).length;
    const chips = [["new", data.new.length, "nouvelles", "var(--accent)"], ["zero", zero, "dans ton stock à 0", "var(--warn)"],
      ["stock", data.stock.length - zero, "déjà en stock", "var(--ok)"], ["noref", data.no_ref.length, "sans référence", "var(--text-3)"]];
    $("[data-bi-sum]").innerHTML = chips.map(([k, n, t, c]) => `<button type="button" class="bi-chip ${filter === k ? "is-on" : ""}" data-f="${k}" style="--dot:${c}" ${n ? "" : "disabled"}><i></i><b>${n}</b> ${t}</button>`).join("");

    const show = (k) => !filter || filter === k;
    const stockRows = data.stock.map((s, i) => [s, i]).filter(([s]) => !filter || (filter === "zero" ? s.stock === 0 : filter === "stock" ? s.stock > 0 : false));
    const allOn = data.stock.length && data.stock.every((s) => s.on);
    $("[data-bi-sections]").innerHTML = [
      data.new.length && show("new") ? section("new", "Nouvelles pièces", data.new.length, "bi-count--new", "fiches lues chez le fournisseur pendant que tu regardes",
        th(["Pièce", "Repères", "Réf.", "Prix · dispo", "Qté"]), data.new.map(newRow).join("")) : "",
      stockRows.length ? section("stock", "Déjà dans ton stock", data.stock.length, "bi-count--ok", "coche pour réapprovisionner (après une commande, par exemple)",
        th(["Pièce", "Repères", "Case", "Stock", "Qté"]), stockRows.map(([s, i]) => stockRow(s, i)).join(""),
        `<button type="button" class="bi-link" data-all>${allOn ? "tout décocher" : "tout cocher"}</button>`) : "",
      data.no_ref.length && show("noref") ? section("noref", "Sans référence fournisseur", data.no_ref.length, "", "donne une réf. LCSC, ou cherche-la, pour l'ajouter aussi",
        "", data.no_ref.map(noRefRow).join("")) : "",
    ].join("");
    recap();
  }

  function picked() {
    const items = [...data.new.filter((n) => n.on).map((n) => ({ part: n.part, source: n.source, qty: n.set, value: n.value })),
      ...data.no_ref.filter((n) => n.preview?.ok).map((n) => ({ part: n.ref.toUpperCase(), source: "lcsc", qty: n.set, value: n.value }))];
    const restock = data.stock.filter((s) => s.on && s.set > 0).map((s) => ({ component_id: s.component_id, qty: s.set }));
    return { items, restock };
  }

  function recap() {
    const { items, restock } = picked();
    const kicad = $("[data-bi-kicad]").checked ? items.filter((x) => isLcsc(x.part)).length : 0;
    $("[data-bi-recap]").innerHTML = [`<b>${items.length}</b> nouvelle${items.length > 1 ? "s" : ""} fiche${items.length > 1 ? "s" : ""}`,
      `<b>${restock.length}</b> réapprovisionnement${restock.length > 1 ? "s" : ""}`, kicad ? `KiCad : ${kicad} pièce${kicad > 1 ? "s" : ""} à générer` : ""].filter(Boolean).join(" · ");
    $("[data-bi-submit]").disabled = !items.length && !restock.length;
  }

  /* ── Aperçus fournisseur, deux à la fois ── */
  async function previews(run) {
    const queue = data.new.filter((n) => !n.preview);
    const worker = async () => {
      for (let it = queue.shift(); it; it = queue.shift()) {
        it.preview = await fetchPreview(it.part, it.source);
        if (run !== seq) return;
        render();
      }
    };
    await Promise.all([worker(), worker()]);
  }
  const fetchPreview = (part, source) => fetch(`${D.previewUrl}?part=${encodeURIComponent(part)}&source=${source}`)
    .then((r) => r.json()).catch(() => ({ ok: false }));

  /* ── Fichier ── */
  async function load(file) {
    if (!file) return;
    drop.classList.add("is-busy"); drop.classList.remove("is-err");
    $("[data-bi-drop-msg]").textContent = `Analyse de ${file.name}…`;
    const fd = new FormData(); fd.append("file", file);
    let j;
    try { j = await (await fetch(D.analyzeUrl, { method: "POST", body: fd })).json(); }
    catch (_) { j = { ok: false, error: "StockElec ne répond pas." }; }
    drop.classList.remove("is-busy");
    if (!j.ok) { drop.classList.add("is-err"); $("[data-bi-drop-msg]").textContent = j.error; return; }

    data = { new: j.new.map((x) => ({ ...x, on: true })), stock: j.stock.map((x) => ({ ...x, on: x.stock === 0 })),
      no_ref: j.no_ref.map((x) => ({ ...x, ref: "" })) };
    mode = "bom"; filter = null; resetQty();
    root.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("is-on", b.dataset.mode === mode));
    $("[data-bi-fname]").textContent = j.filename;
    $("[data-bi-fmeta]").textContent = `${j.lines} ligne${j.lines > 1 ? "s" : ""} · colonnes ${j.columns.join(", ")}`;
    drop.hidden = true;
    $("[data-bi-file]").hidden = $("[data-bi-body]").hidden = $("[data-bi-bar]").hidden = false;
    render();
    previews(++seq);
  }
  function reset() {
    seq++; data = null; input.value = "";
    drop.hidden = false; drop.classList.remove("is-err");
    $("[data-bi-drop-msg]").textContent = "ou clique pour le choisir · export KiCad, LCSC, JLCPCB, Mouser, DigiKey, TME…";
    $("[data-bi-file]").hidden = $("[data-bi-body]").hidden = $("[data-bi-bar]").hidden = true;
  }

  input.addEventListener("change", () => load(input.files[0]));
  drop.addEventListener("dragover", (e) => { e.preventDefault(); drop.classList.add("is-over"); });
  drop.addEventListener("dragleave", () => drop.classList.remove("is-over"));
  drop.addEventListener("drop", (e) => { e.preventDefault(); drop.classList.remove("is-over"); load(e.dataTransfer.files[0]); });

  /* ── Interactions ── */
  root.addEventListener("click", async (e) => {
    const t = e.target;
    if (t.closest("[data-bi-change]")) return reset();
    const m = t.closest("[data-mode]");
    if (m && data && !t.matches("input")) {
      mode = m.dataset.mode;
      root.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("is-on", b === m));
      resetQty(); render(); return;
    }
    const f = t.closest("[data-f]");
    if (f) { filter = filter === f.dataset.f ? null : f.dataset.f; render(); return; }
    if (t.closest("[data-all]")) { const on = !data.stock.every((s) => s.on); data.stock.forEach((s) => { s.on = on; }); render(); return; }
    const s = t.closest("[data-s]");
    if (s) {
      const it = data.no_ref[+s.dataset.s];
      const q = it.ref && !isLcsc(it.ref) ? it.ref : [it.value, it.footprint].filter(Boolean).join(" ");
      it.results = { rows: null }; render();
      const j = await fetch(`${D.searchUrl}?q=${encodeURIComponent(q)}`).then((r) => r.json()).catch(() => ({ ok: false, error: "LCSC injoignable." }));
      it.results = j.ok ? { rows: j.rows } : { error: j.error };
      render(); return;
    }
    const pk = t.closest("[data-pick]");
    if (pk) {
      const [i, ref] = pk.dataset.pick.split(":");
      const it = data.no_ref[+i];
      it.ref = ref; it.results = null; it.preview = null; render();
      it.preview = await fetchPreview(ref, "lcsc"); render(); return;
    }
    if (t.closest("[data-bi-submit]")) {
      const b = t.closest("[data-bi-submit]");
      const { items, restock } = picked();
      b.disabled = true; b.lastChild.textContent = " Ajout en cours…";
      const j = await fetch(D.addUrl, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ new: items, restock, kicad: $("[data-bi-kicad]").checked }) }).then((r) => r.json()).catch(() => ({ ok: false }));
      if (j.ok) { window.location = j.redirect; return; }
      b.disabled = false; b.lastChild.textContent = " Ajouter au stock";
      $("[data-bi-recap]").textContent = "L'ajout a échoué : StockElec ne répond pas.";
    }
  });

  root.addEventListener("change", (e) => {
    const t = e.target;
    if (t.matches("[data-c]")) { const [k, i] = t.dataset.c.split(":"); data[k][+i].on = t.checked; render(); }
    else if (t.matches("[data-q]")) { const [k, i] = t.dataset.q.split(":"); data[k][+i].set = Math.max(0, parseInt(t.value, 10) || 0); render(); }
    else if (t.matches("[data-bi-kicad]")) recap();
  });
  root.addEventListener("input", (e) => {
    const t = e.target;
    if (t.matches("[data-bi-boards]") && data) { mode = "boards"; root.querySelectorAll("[data-mode]").forEach((b) => b.classList.toggle("is-on", b.dataset.mode === "boards")); resetQty(); render(); t.focus(); }
  });
  root.addEventListener("keydown", async (e) => {
    const t = e.target;
    if (!t.matches("[data-r]") || e.key !== "Enter") return;
    e.preventDefault();
    const it = data.no_ref[+t.dataset.r];
    it.ref = t.value.trim();
    if (isLcsc(it.ref)) { it.preview = await fetchPreview(it.ref, "lcsc"); render(); }
    else t.closest(".bi-nr").querySelector("[data-s]").click();
  });
  root.addEventListener("focusout", async (e) => {
    const t = e.target;
    if (!t.matches?.("[data-r]")) return;
    const it = data.no_ref[+t.dataset.r];
    const v = t.value.trim();
    if (v === it.ref) return;
    it.ref = v; it.preview = null;
    if (isLcsc(v)) it.preview = await fetchPreview(v, "lcsc");
    render();
  });
  /* Image fournisseur introuvable : icône de catégorie à la place */
  root.addEventListener("error", (e) => {
    const img = e.target;
    if (img.tagName === "IMG" && img.dataset.fallback) { img.src = img.dataset.fallback; img.classList.add("is-cat"); delete img.dataset.fallback; }
  }, true);
}
