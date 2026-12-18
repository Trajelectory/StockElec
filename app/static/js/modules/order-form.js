/* Saisie d'une commande : lignes éditables, ajout par réf. ou recherche, vendeur et
   transporteur reconnus au format du n°, récap et panier CSV. Hook : [data-orf]. */

const detectVendor = (n) => {
  n = n.trim();
  if (/^W20\d{8,}$/i.test(n)) return "LCSC";
  if (/^Y\d[\w-]{6,}$/i.test(n)) return "JLCPCB";
  if (/^\d{3}-\d{7}-\d{7}$/.test(n)) return "Amazon";
  if (/^\d{15,17}$/.test(n)) return "AliExpress";
  if (/^\d{8,9}$/.test(n)) return "Mouser";
  return null;
};
const detectCarrier = (t) => {
  t = t.trim().toUpperCase().replace(/\s/g, "");
  if (/^1Z[0-9A-Z]{16}$/.test(t)) return "UPS";
  if (/^\d{10}$/.test(t) || /^JD\d{18}$/.test(t)) return "DHL Express";
  if (/^(\d{12}|\d{15})$/.test(t)) return "FedEx";
  if (/^(LP|CN|CAINIAO)\w+$/.test(t) || /^YT\d{16}$/.test(t)) return "Cainiao / YunExpress";
  if (/^[A-Z]{2}\d{9}[A-Z]{2}$/.test(t)) return t.endsWith("FR") ? "La Poste / Colissimo" : "Poste (international)";
  return null;
};
const num = (v) => { const x = parseFloat(String(v ?? "").replace(",", ".")); return Number.isFinite(x) ? x : 0; };
const euro = (v) => `${(v || 0).toFixed(2).replace(".", ",")} €`;
const priceTxt = (v) => (v === null || v === undefined || v === "" ? "" : String(+(+v).toFixed(4)).replace(".", ","));
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

export function initOrderForm() {
  const root = document.querySelector("[data-orf]");
  if (!root) return;
  // Vendeurs (initiales, couleur) et colonne de panier de chaque site, fournis par le serveur (registre des fournisseurs)
  const VENDORS = Object.fromEntries(JSON.parse(root.dataset.vendors || "[]").map((v) => [v.name, v]));
  const CART_COLUMNS = JSON.parse(root.dataset.cartColumns || "{}");
  const form = root.querySelector("[data-orf-form]");
  const rowsEl = root.querySelector("[data-orf-rows]");
  const addIn = root.querySelector("[data-orf-add]");
  const pick = root.querySelector("[data-orf-pick]");
  const $ = (s) => root.querySelector(s);
  const $$ = (s) => [...root.querySelectorAll(s)];
  let lines = JSON.parse($("[data-orf-lines-data]").textContent || "[]");
  let dirty = false;

  const vendor = () => (root.querySelector("[data-orf-vendor]:checked") || {}).value || "Autre";

  /* ───────── Lignes ───────── */
  const render = () => {
    rowsEl.innerHTML = lines.map((l, i) => `
      <div class="orf-line" data-i="${i}">
        <span class="orf-line__main">
          ${l.component_id
            ? `<span class="orf-line__name">${esc(l.description)}</span>`
            : `<input class="orf-in" data-k="description" value="${esc(l.description)}" placeholder="Description" aria-label="Description">`}
          <span class="orf-line__sub"><span class="orl-tag k-${l.component_id ? "stock" : "new"}">${l.component_id ? "dans le stock" : "nouvelle fiche"}</span>${l.why ? `<span>${esc(l.why)}</span>` : ""}</span>
        </span>
        <input class="orf-in mono" data-k="part" value="${esc(l.part)}" placeholder="réf." aria-label="Référence fournisseur">
        <span class="orf-qty">
          <button type="button" data-step="-1" aria-label="Moins">−</button>
          <input class="orf-in mono" data-k="quantity" inputmode="numeric" value="${l.quantity}" aria-label="Quantité">
          <button type="button" data-step="1" aria-label="Plus">+</button>
        </span>
        <input class="orf-in mono ta-r" data-k="unit_price" inputmode="decimal" value="${priceTxt(l.unit_price)}" placeholder="—" aria-label="Prix unitaire">
        <b class="mono ta-r" data-total>${l.unit_price ? euro(num(l.unit_price) * l.quantity) : "—"}</b>
        <button type="button" class="orf-del" data-del aria-label="Retirer la ligne" title="Retirer">✕</button>
      </div>`).join("");
    $("[data-orf-empty]").hidden = lines.length > 0;
    recap();
  };

  const recap = () => {
    const sub = lines.reduce((s, l) => s + num(l.unit_price) * (l.quantity || 0), 0);
    const ship = num($("[data-orf-ship]").value);
    const pieces = lines.reduce((s, l) => s + (l.quantity || 0), 0);
    const known = lines.filter((l) => l.component_id).length;
    const fresh = lines.length - known;
    $("[data-orf-count]").textContent = `${lines.length} ligne${lines.length > 1 ? "s" : ""} · ${pieces} pièces`;
    $("[data-orf-n]").textContent = lines.length;
    $("[data-orf-sub]").textContent = euro(sub);
    $("[data-orf-ship-show]").textContent = euro(ship);
    $("[data-orf-total]").textContent = euro(sub + ship);
    $("[data-orf-known]").textContent = known ? `✓ ${known} fiche${known > 1 ? "s" : ""} du stock mise${known > 1 ? "s" : ""} à jour` : "Aucune fiche existante concernée";
    $("[data-orf-new]").textContent = fresh ? `＋ ${fresh} nouvelle${fresh > 1 ? "s" : ""} fiche${fresh > 1 ? "s" : ""} (infos LCSC récupérées si c'est une réf. LCSC)` : "";
  };

  rowsEl.addEventListener("input", (e) => {
    const row = e.target.closest("[data-i]");
    const k = e.target.dataset.k;
    if (!row || !k) return;
    const l = lines[+row.dataset.i];
    l[k] = k === "quantity" ? Math.max(1, parseInt(e.target.value, 10) || 1) : (k === "unit_price" ? e.target.value : e.target.value);
    dirty = true;
    row.querySelector("[data-total]").textContent = l.unit_price ? euro(num(l.unit_price) * l.quantity) : "—";
    recap();
  });
  rowsEl.addEventListener("click", (e) => {
    const row = e.target.closest("[data-i]");
    if (!row) return;
    const i = +row.dataset.i;
    if (e.target.closest("[data-del]")) { lines.splice(i, 1); dirty = true; render(); return; }
    const st = e.target.closest("[data-step]");
    if (st) {
      const q = lines[i].quantity;
      const step = q >= 100 ? 10 : (q >= 20 ? 5 : 1);
      lines[i].quantity = Math.max(1, q + (+st.dataset.step) * step);
      dirty = true;
      render();
    }
  });

  /* ───────── Ajout d'une ligne ───────── */
  const addLine = (l) => {
    const same = lines.find((x) => (l.component_id && x.component_id === l.component_id) || (l.part && x.part === l.part));
    if (same) same.quantity += l.quantity || 1;
    else lines.push({ ...l });
    dirty = true;
    render();
  };
  const closePick = () => { pick.hidden = true; pick.innerHTML = ""; };
  addIn.addEventListener("keydown", async (e) => {
    if (e.key === "Escape") { closePick(); return; }
    if (e.key !== "Enter") return;
    e.preventDefault();
    const q = addIn.value.trim();
    if (!q) return;
    addIn.disabled = true;
    try {
      const r = await fetch(`${root.dataset.api}?q=${encodeURIComponent(q)}&vendor=${encodeURIComponent(vendor())}`);
      const j = await r.json();
      if (j.pick) {
        pick.innerHTML = j.lines.map((l, i) => `<button type="button" data-pi="${i}"><b>${esc(l.description)}</b><span class="mono">${esc(l.part || "pas de réf. " + vendor())} · ${esc(l.why)}</span></button>`).join("")
          + `<button type="button" data-raw><b>Ajouter « ${esc(q)} » tel quel</b><span>nouvelle ligne sans fiche</span></button>`;
        pick.hidden = false;
        pick.onclick = (ev) => {
          const b = ev.target.closest("button");
          if (!b) return;
          addLine(b.hasAttribute("data-raw") ? { component_id: null, part: q, description: q, quantity: 1, unit_price: null, why: "", kind: "new" } : j.lines[+b.dataset.pi]);
          closePick();
          addIn.value = "";
          addIn.focus();
        };
      } else if (j.lines.length) {
        addLine(j.lines[0]);
        addIn.value = "";
      }
    } catch (err) {
      addLine({ component_id: null, part: q, description: q, quantity: 1, unit_price: null, why: "", kind: "new" });
      addIn.value = "";
    } finally {
      addIn.disabled = false;
      addIn.focus();
    }
  });
  document.addEventListener("click", (e) => { if (!e.target.closest(".orf-add")) closePick(); });

  /* ───────── Vendeur, n° de commande, suivi ───────── */
  const paintVendor = () => {
    const v = vendor();
    $$("[data-orf-vendor-name]").forEach((el) => { el.textContent = v; });
    const badge = $("[data-orf-badge]");
    const meta = VENDORS[v] || VENDORS.Autre || {};
    badge.style.setProperty("--vc", meta.color || "#8a93a3");
    badge.querySelector("b").textContent = meta.short || "?";
    ["[data-orf-csv-vendor]", "[data-orf-proj-vendor]"].forEach((s) => { const el = $(s); if (el) el.value = v; });
  };
  $$("[data-orf-vendor]").forEach((r) => r.addEventListener("change", () => {
    paintVendor();
    // Réappro et projet dépendent du vendeur (colonne de réf.) : on recalcule tant que rien n'a été retouché.
    const src = root.dataset.source;
    if (!dirty && (src === "reorder" || (src === "project" && root.dataset.project) || (src === "block" && root.dataset.block) || (src === "kicad" && root.dataset.project))) {
      const u = new URL(root.dataset.newUrl, window.location.origin);
      u.searchParams.set("source", src);
      u.searchParams.set("vendor", vendor());
      if (src === "kicad") { u.searchParams.set("project", root.dataset.project); u.searchParams.set("boards", root.dataset.boards); }
      if (src === "project") { u.searchParams.set("project", root.dataset.project); u.searchParams.set("boards", root.dataset.boards); }
      if (src === "block") u.searchParams.set("block", root.dataset.block);
      window.location.href = u;
    }
  }));

  const numIn = $("[data-orf-num]");
  const numHint = $("[data-orf-num-hint]");
  const onNum = (auto) => {
    const v = detectVendor(numIn.value);
    $("[data-orf-num-show]").textContent = numIn.value.trim() || "n° pas encore saisi";
    if (v) {
      numHint.textContent = `✓ Format ${v} reconnu${auto ? ", vendeur choisi automatiquement" : ""}`;
      numHint.className = "orf-detect is-ok";
      const radio = root.querySelector(`[data-orf-vendor][value="${v}"]`);
      if (auto && radio && !radio.checked) { radio.checked = true; paintVendor(); }
    } else if (numIn.value.trim()) {
      numHint.textContent = "Format inconnu : choisis le vendeur ci-dessous.";
      numHint.className = "orf-detect";
    }
  };
  numIn.addEventListener("input", () => onNum(true));

  const trackIn = $("[data-orf-track]");
  const trackHint = $("[data-orf-track-hint]");
  const onTrack = () => {
    const c = detectCarrier(trackIn.value);
    trackHint.textContent = c ? `✓ ${c}` : (trackIn.value.trim() ? "Transporteur non reconnu, le suivi essaiera quand même" : "");
    trackHint.className = c ? "orf-detect is-ok" : "orf-detect";
  };
  trackIn.addEventListener("input", onTrack);
  $("[data-orf-ship]").addEventListener("input", recap);

  /* ───────── Panier CSV ───────── */
  $("[data-orf-export]").addEventListener("click", () => {
    const v = vendor();
    const head = CART_COLUMNS[v] || "Part Number";
    const rows = lines.filter((l) => l.part).map((l) => `${l.part},${l.quantity}`);
    if (!rows.length) return;
    const blob = new Blob([`${head},Quantity\n${rows.join("\n")}\n`], { type: "text/csv" });
    const a = document.createElement("a");
    a.href = URL.createObjectURL(blob);
    a.download = `panier-${v.toLowerCase()}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  });

  /* ───────── Envoi ───────── */
  const submit = () => {
    $("[data-orf-lines-input]").value = JSON.stringify(lines.map((l) => ({
      component_id: l.component_id || null, part: l.part || "", description: l.description || "",
      quantity: l.quantity || 1, unit_price: l.unit_price === "" ? null : l.unit_price })));
    form.submit();
  };
  $("[data-orf-submit]").addEventListener("click", submit);
  form.addEventListener("submit", (e) => { e.preventDefault(); submit(); });

  paintVendor();
  onNum(false);
  onTrack();
  render();
}
