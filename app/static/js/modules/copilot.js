/* Copilote KiCad : page plein écran qui relit le schéma et le PCB à chaque Ctrl+S.
   Hook : [data-cp] (page), [data-cp-open] (bouton de la page projet). */

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }).then((r) => r.json());
const nb = (n) => Number(n).toLocaleString("fr-FR");
const refsTxt = (refs, max = 6) => esc(refs.slice(0, max).join(" ") + (refs.length > max ? ` +${refs.length - max}` : ""));
const store = { get: (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch (_) { /* stockage indisponible */ } } };

/** Bouton de la page projet : ouvre le copilote dans un onglet à lui, réutilisé d'une fois sur l'autre. */
export function initCopilotOpen() {
  document.querySelectorAll("[data-cp-open]").forEach((a) => a.addEventListener("click", (e) => {
    e.preventDefault();
    window.name = window.name || "stockelec-main";
    const w = window.open(a.href, `stockelec-copilote-${a.dataset.cpOpen}`);
    if (!w) window.location.href = a.href;
  }));
}

function ago(sec) {
  if (sec < 5) return "à l'instant";
  if (sec < 60) return `il y a ${Math.round(sec)} s`;
  if (sec < 3600) return `il y a ${Math.round(sec / 60)} min`;
  if (sec < 86400) return `il y a ${Math.round(sec / 3600)} h`;
  return `il y a ${Math.round(sec / 86400)} j`;
}

/** Courbe du coût par carte (SVG). */
export function spark(values) {
  const v = values.filter((x) => x != null);
  if (v.length < 2) return "";
  const W = 360, H = 56, P = 6;
  const mn = Math.min(...v), mx = Math.max(...v), r = mx - mn || mx * 0.1 || 1;
  const pts = v.map((y, i) => [(i / (v.length - 1)) * W, H - P - ((y - mn) / r) * (H - 2 * P)]);
  const d = pts.map(([x, y], i) => `${i ? "L" : "M"}${x.toFixed(1)} ${y.toFixed(1)}`).join(" ");
  const [lx, ly] = pts[pts.length - 1];
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none" aria-hidden="true"><path d="M0 ${H / 3}h${W}M0 ${(2 * H) / 3}h${W}" class="grid"/>
    <path d="${d}" class="line"/><circle cx="${lx}" cy="${ly}" r="3.5"/></svg>`;
}

export function initCopilot() {
  const root = document.querySelector("[data-cp]");
  if (!root) return;
  const $ = (s) => root.querySelector(s);
  const D = root.dataset;
  const BKEY = `cp-boards-${D.pid}`;

  let sig = "", data = null, skew = 0, timer = null, lastFull = 0;
  let boards = Number(store.get(BKEY)) || 1;
  let open = null;                    // clé de la ligne dont l'association est ouverte
  const assocCache = {};              // clé → {q, rows}
  let seenChange = 0;

  /* ── Petits messages ── */
  const toast = (t) => {
    const el = $("[data-cp-toast]");
    el.textContent = t; el.hidden = false;
    clearTimeout(toast.t); toast.t = setTimeout(() => { el.hidden = true; }, 2600);
  };
  const copy = async (txt, label) => {
    try { await navigator.clipboard.writeText(txt); toast(label || `« ${txt} » copié`); }
    catch (_) { toast("Copie impossible (presse-papiers indisponible)"); }
  };

  /* ── Réglages ── */
  const setup = $("[data-cp-setup]"), body = $("[data-cp-body]");
  const showSetup = (on) => { setup.hidden = !on; body.hidden = on; if (on) $("[data-cp-path]").focus(); };
  $("[data-cp-settings]").addEventListener("click", () => showSetup(setup.hidden));
  $("[data-cp-cancel]")?.addEventListener("click", () => showSetup(false));
  const setupMsg = (t, bad) => { const m = $("[data-cp-setup-msg]"); m.textContent = t; m.classList.toggle("cp-tone--bad", !!bad); };
  $("[data-cp-browse]").addEventListener("click", async (e) => {
    e.target.disabled = true;
    setupMsg("Une fenêtre de sélection s'est ouverte sur le PC…");
    try {
      const j = await post("/settings/browse", { initial: $("[data-cp-path]").value });
      if (j.ok && j.path) { $("[data-cp-path]").value = j.path; setupMsg(""); } else setupMsg(j.error || "", !!j.error);
    } finally { e.target.disabled = false; }
  });
  const save = async () => {
    const j = await post(D.pathUrl, { path: $("[data-cp-path]").value, cli: $("[data-cp-cli]").value });
    if (!j.ok) { setupMsg(j.error, true); return; }
    $("[data-cp-path]").value = j.path;
    setupMsg(""); showSetup(false);
    sig = ""; data = null; refresh(true);
  };
  $("[data-cp-save]").addEventListener("click", save);
  $("[data-cp-path]").addEventListener("keydown", (e) => { if (e.key === "Enter") save(); });

  /* ── Nombre de cartes ── */
  const paintBoards = () => root.querySelectorAll("[data-cp-boards] button").forEach((b) => b.classList.toggle("is-on", Number(b.dataset.n) === boards));
  root.querySelectorAll("[data-cp-boards] button").forEach((b) => b.addEventListener("click", () => {
    boards = Number(b.dataset.n); store.set(BKEY, boards); paintBoards(); refresh(true);
  }));
  paintBoards();

  /* ── En-tête ── */
  const now = () => Date.now() / 1000 - skew;
  const paintTimes = () => {
    if (!data || data.status !== "ok") return;
    $("[data-cp-watch]").innerHTML = `<span class="mono">${esc(data.file)}</span>${data.sheets > 1 ? ` · ${data.sheets} feuilles` : ""} · enregistré ${ago(now() - data.saved_at)}`;
    const ch = $("[data-cp-ago]");
    if (ch && data.changes) ch.textContent = ago(now() - data.changes.at);
  };
  const paintTop = () => {
    const pcb = data.pcb;
    $("[data-cp-pcb]").hidden = false;
    $("[data-cp-pcb-dot]").className = `cp-dot cp-dot--${!pcb ? "off" : pcb.late ? "warn" : "ok"}`;
    $("[data-cp-pcb-txt]").innerHTML = pcb ? `<span class="mono">${esc(pcb.file)}</span> · ${pcb.late ? "en retard sur le schéma" : "à jour"}` : "pas de .kicad_pcb à côté du schéma";
    const lock = $("[data-cp-lock]");
    lock.hidden = false;
    lock.className = `cp-lock ${data.locked ? "is-locked" : ""}`;
    lock.textContent = data.locked ? "🔒 Schéma ouvert dans KiCad" : "🔓 Schéma fermé";
    lock.title = data.locked ? "KiCad a ouvert le schéma : StockElec n'y écrit pas (KiCad écraserait le changement)." : "StockElec peut écrire les champs LCSC dans le schéma.";
    const S = data.summary, ord = $("[data-cp-order]");
    ord.hidden = !S.order;
    ord.href = data.urls.order;
    ord.textContent = `Commander ${S.order > 1 ? `les ${S.order} pièces qui manquent` : "la pièce qui manque"}`;
    const todo = S.bad + S.assoc;
    document.title = `${todo ? `● ${todo} à régler · ` : ""}${D.name} · Copilote`;
  };

  const paintSummary = () => {
    const S = data.summary, N = data.boards;
    $("[data-cp-sum]").innerHTML = [[S.lines, "lignes", ""], [S.ready, "prêtes", "ok"], [S.order, "à commander", S.order ? "warn" : ""],
      [S.assoc, "à associer", S.assoc ? "bad" : ""], [S.cost, `par carte${S.partial ? "*" : ""}`, ""], [S.total, `pour ${N} carte${N > 1 ? "s" : ""}${S.partial ? "*" : ""}`, ""]]
      .map(([v, k, t]) => `<div class="cp-stat"><b class="mono ${t ? `cp-tone--${t}` : ""}">${esc(v)}</b><span class="cp-hint">${k}</span></div>`).join("");
    const al = $("[data-cp-alert]");
    al.hidden = !S.partial;
    al.textContent = S.partial ? `* Coût partiel : prix inconnu pour certaines pièces${data.fetching ? " — recherche chez LCSC en cours…" : "."}` : "";
  };

  /* ── Changements + journal ── */
  const SIGNS = { "+": ["+", "add"], "~": ["~", "mod"], "-": ["−", "del"] };
  const paintChanges = () => {
    const box = $("[data-cp-changes]"), c = data.changes;
    if (!c) {
      box.innerHTML = `<section class="cp-live cp-live--idle"><span class="cp-lbl">Dernière sauvegarde</span>
        <span class="cp-hint">Ajoute ou modifie un composant puis fais Ctrl+S dans KiCad : ce qui change s'affiche ici, avec l'écart de coût.</span></section>`;
      return;
    }
    box.innerHTML = `<section class="cp-live ${seenChange && c.at > seenChange ? "is-new" : ""}">
      <span class="cp-live__head"><span class="cp-lbl cp-tone--accent">Dernière sauvegarde</span>
        <span class="cp-hint"><span data-cp-ago></span>${c.delta ? ` · <b class="${c.up ? "cp-tone--warn" : "cp-tone--ok"}">${esc(c.delta)} / carte</b>${c.partial ? "*" : ""}` : ""}</span></span>
      ${c.items.map((it) => `<div class="cp-chg">
        <b class="mono cp-chg--${SIGNS[it.sign][1]}">${SIGNS[it.sign][0]}</b>
        <span class="cp-chg__txt"><span class="cp-ellip"><b class="mono">${refsTxt(it.refs, 5)}</b> ${esc(it.name)}</span><span class="cp-hint">${esc(it.sub)}</span></span>
        <span class="cp-chg__end">${it.price ? `<span class="mono cp-hint">${esc(it.price)}</span>` : ""}${it.loc ? `<span class="cp-loc">${esc(it.loc)}</span>` : ""}</span>
      </div>`).join("")}</section>`;
    seenChange = Math.max(seenChange, c.at);
  };
  const paintJournal = () => {
    $("[data-cp-spark]").innerHTML = data.series.length > 1 ? `<span class="cp-hint cp-small">Coût par carte au fil des sauvegardes</span>${spark(data.series)}` : "";
    $("[data-cp-journal]").innerHTML = data.journal.map((j) => `<li class="cp-tl__item">
      <span class="mono cp-hint">${esc(j.when)}</span><i class="cp-tl__dot cp-tl__dot--${j.tone}"></i>
      <span class="cp-tl__txt"><span class="mono">${esc(j.what)}</span><span class="cp-hint">${esc(j.sub)}${j.in_notebook ? " · dans le carnet" : ""}</span></span></li>`).join("")
      || `<li class="cp-hint cp-empty">Chaque sauvegarde qui change des composants s'ajoute ici.</li>`;
    const nbk = $("[data-cp-notebook]");
    nbk.hidden = !data.journal_new;
    nbk.textContent = `Ajouter au carnet (${data.journal_new})`;
  };

  /* ── Nomenclature ── */
  const GROUPS = [["order", "À commander", "warn"], ["assoc", "À associer", "bad"], ["stock", "Prêt dans ton stock", "ok"]];
  const assocQuery = (r) => (r.package && /^(R|C|L|FB)\d/i.test(r.refs[0]) && !r.value.toUpperCase().includes(r.package) ? `${r.value} ${r.package}` : r.value);
  const rowHtml = (r) => {
    const clickable = r.group === "assoc" && !r.unannotated;
    return `<div class="cp-tr cp-row ${clickable ? "is-click" : r.component_id || r.lcsc ? "is-fiche" : ""} ${open === r.key ? "is-open" : ""}" data-key="${esc(r.key)}" data-search="${esc([r.refs.join(" "), r.name, r.value, r.footprint, r.lcsc, r.mpn].join(" ").toLowerCase())}">
      <span class="mono cp-refs" data-cp-refs="${esc(r.refs.join(" "))}" title="Copier pour Ctrl+F dans KiCad">${refsTxt(r.refs, 5)}</span>
      <span class="cp-name"><span class="cp-ellip">${r.component_id ? `<a href="/component/${r.component_id}" target="stockelec-main">${esc(r.name)}</a>` : esc(r.name)}</span>
        ${r.datasheet ? `<a class="cp-ds" href="${esc(r.datasheet)}" target="_blank" rel="noopener" title="Datasheet">PDF</a>` : ""}
        ${r.pending ? `<span class="cp-pill cp-pill--ind" title="Associé dans StockElec, pas encore dans le schéma">à reporter dans KiCad</span>` : ""}
        ${r.footprint ? `<span class="cp-name__fp mono cp-hint cp-ellip" title="${esc(r.footprint)}">${esc(r.footprint)}</span>` : ""}</span>
      <span class="mono cp-hint cp-ellip" title="${esc(r.footprint)}">${esc(r.footprint) || "—"}</span>
      <span class="mono cp-hint">${esc(r.lcsc) || "—"}</span>
      <span class="cp-qty"><span class="mono">${r.have == null ? "—" : nb(r.have)} / ${nb(r.need)}</span>${r.reserved ? `<span class="cp-hint cp-tone--warn">dont ${nb(r.reserved)} réservés${r.reserved_by ? ` · ${esc(r.reserved_by)}` : ""}</span>` : ""}</span>
      <span>${r.loc ? `<span class="cp-loc">${esc(r.loc)}</span>` : ""}</span>
      <span class="mono cp-hint cp-r">${esc(r.total)}</span>
      <span><span class="cp-pill cp-pill--${r.tone}">${esc(r.pill)}</span></span>
    </div>${open === r.key ? assocHtml(r) : ""}`;
  };
  const assocHtml = (r) => {
    const c = assocCache[r.key] || { q: assocQuery(r), rows: null };
    const list = c.rows == null ? `<span class="cp-hint">Recherche…</span>`
      : c.rows.length ? c.rows.map((a) => `<div class="cp-pick ${a.usual ? "is-usual" : ""}">
          <span class="cp-pick__txt"><span class="cp-pick__name"><b>${esc(a.name)}</b>${a.usual ? `<span class="cp-pill cp-pill--acc">ta pièce habituelle · dans ${a.usage} projet${a.usage > 1 ? "s" : ""}</span>` : ""}</span>
            <span class="mono cp-hint">${esc(a.sub)}</span></span>
          <span>${a.loc ? `<span class="cp-loc">${esc(a.loc)}</span>` : ""}</span>
          <span class="mono cp-hint">${nb(a.qty)} pcs</span>
          <button type="button" class="btn btn--sm" data-cp-pick="${a.id}">Associer</button></div>`).join("")
      : `<span class="cp-hint">Rien de tel dans ton stock.</span>`;
    return `<div class="cp-assoc" data-cp-assoc="${esc(r.key)}">
      <div class="cp-assoc__bar"><label class="cp-filter cp-filter--big"><svg class="icon"><use href="#i-search"/></svg>
        <input type="search" data-cp-aq value="${esc(c.q)}" autocomplete="off" spellcheck="false"></label>
        <button type="button" class="btn btn--ghost btn--sm" data-cp-close>Fermer</button></div>
      ${list}
      ${lcscHtml(c)}
      <span class="cp-hint cp-small">${data.locked
        ? "Le schéma est ouvert dans KiCad : l'association est gardée ici (la ligne passe tout de suite en stock), à reporter avec le bouton Copier ou à écrire quand tu fermes le schéma."
        : "Le schéma est fermé : StockElec écrit directement le champ LCSC dans le symbole, après une copie de sauvegarde du fichier."}</span>
    </div>`;
  };
  /* Chez LCSC : proposé quand le stock n'a rien, ou à la demande */
  const money = (v, cur) => (v == null ? "—" : `${v < 0.1 ? v.toFixed(4) : v < 10 ? v.toFixed(3) : v.toFixed(2)} ${cur || "$"}`.replace(".", ","));
  const lcscHtml = (c) => {
    if (c.rows == null) return "";
    if (!c.lcsc) return `<button type="button" class="cp-link cp-lcsc__more" data-cp-lcsc-go>Chercher aussi chez LCSC</button>`;
    const head = `<span class="cp-lbl cp-lcsc__head">Chez LCSC <span class="cp-hint">« ${esc(c.lcsc.q)} »</span></span>`;
    if (c.lcsc.rows == null) return `${head}<span class="cp-hint">Recherche chez LCSC…</span>`;
    if (c.lcsc.error) return `${head}<span class="cp-hint cp-tone--warn">${esc(c.lcsc.error)}</span>`;
    if (!c.lcsc.rows.length) return `${head}<span class="cp-hint">Rien chez LCSC non plus. Essaie la référence fabricant, ou une réf. Cxxxx.</span>`;
    return head + c.lcsc.rows.map((a) => `<div class="cp-pick cp-pick--lcsc">
        <span class="cp-pick__txt"><span class="cp-pick__name"><b>${esc(a.mpn || a.lcsc)}</b><span class="cp-hint">${esc(a.manufacturer)}</span>
          ${a.datasheet_url ? `<a class="cp-ds" href="${esc(a.datasheet_url)}" target="_blank" rel="noopener" title="Datasheet">PDF</a>` : ""}
          <a class="cp-ds" href="${esc(a.product_url)}" target="_blank" rel="noopener" title="Fiche LCSC">LCSC</a></span>
          <span class="mono cp-hint cp-ellip" title="${esc(a.description)}">${esc([a.lcsc, a.package, a.description].filter(Boolean).join(" · "))}</span></span>
        <span class="mono cp-hint" title="Prix unitaire au premier palier${a.moq ? ` (${a.moq} pcs mini)` : ""}">${money(a.price, a.currency)}</span>
        <span class="mono cp-hint ${a.stock === 0 ? "cp-tone--bad" : ""}" title="Stock chez LCSC">${a.stock == null ? "?" : nb(a.stock)} dispo</span>
        ${a.component_id
          ? `<button type="button" class="btn btn--sm" data-cp-pick="${a.component_id}" title="Déjà une fiche dans ton stock">Associer</button>`
          : `<button type="button" class="btn btn--sm" data-cp-take="${esc(a.lcsc)}" title="Fiche dans le stock (quantité 0), symbole + empreinte + 3D pour KiCad, association">Prendre celle-ci</button>`}
      </div>`).join("");
  };
  let lSeq = 0;
  async function searchLcsc(r, q) {
    const seq = ++lSeq;
    const c = assocCache[r.key];
    c.lcsc = { q, rows: null };
    repaintAssoc(r);
    let j;
    try { j = await (await fetch(`${D.lcscSearchUrl}?q=${encodeURIComponent(q)}`)).json(); }
    catch (_) { j = { ok: false, error: "LCSC injoignable." }; }
    if (seq !== lSeq || assocCache[r.key] !== c) return;
    c.lcsc = { q, rows: j.rows || [], error: j.ok ? "" : j.error };
    repaintAssoc(r);
  }

  /* Génération KiCad suivie dans la colonne de droite (le temps de la session) */
  const kjobs = new Map();               // réf. LCSC → {state, symbol, footprint, model_3d, library, registered, message}
  const paintKicad = () => {
    const box = $("[data-cp-kicad]");
    box.hidden = !kjobs.size;
    const copyBtn = (v, what) => (v ? `<button type="button" class="btn btn--ghost btn--sm mono" data-cp-copy="${esc(v)}" title="Copier le nom du ${what}">⧉ ${esc(v)}</button>` : "");
    $("[data-cp-kicad-list]").innerHTML = [...kjobs].map(([ref, k]) => `<div class="cp-kjob">
      <span class="cp-card__line"><b class="mono">${esc(ref)}</b><span class="cp-pill cp-pill--${k.state === "done" ? "ok" : k.state === "running" ? "ind" : "warn"}">${
        { running: "génération…", done: `prêt${k.model_3d ? " · 3D" : " · sans 3D"}`, failed: "échec", unavailable: "JLC2KiCadLib absent", slow: "toujours en cours" }[k.state]}</span></span>
      ${k.state === "done" ? `${copyBtn(k.symbol, "symbole")}${copyBtn(k.footprint, "empreinte")}
        ${k.registered === false ? `<span class="cp-hint">La librairie ${esc(k.library)} n'est pas encore déclarée dans KiCad.</span>
          <button type="button" class="btn btn--sm" data-cp-register="${esc(k.register_url)}">Déclarer dans KiCad</button>`
          : `<span class="cp-hint">Si le symbole n'apparaît pas dans le sélecteur, ferme et rouvre KiCad.</span>`}` : ""}
      ${k.state === "failed" ? `<span class="cp-hint">${esc(k.message || "")} · Symbole et empreinte à faire à la main ou via easyeda2kicad.</span>` : ""}
      ${k.state === "unavailable" ? `<span class="cp-hint">Installe-le (pip install JLC2KiCadLib) pour générer symbole, empreinte et 3D.</span>` : ""}
    </div>`).join("");
  };
  async function watchKicad(ref) {
    for (let i = 0; i < 60; i++) {           // ~3 min au plus : JLC2KiCadLib a son propre délai de 60 s par pièce
      await new Promise((ok) => setTimeout(ok, 3000));
      const j = await post(D.lcscKicadUrl, { lcsc: ref }).catch(() => null);
      if (!j || !j.ok || j.state === "running") continue;
      kjobs.set(ref, j);
      paintKicad();
      if (j.state === "done") toast(`${ref} : symbole et empreinte prêts dans ${j.library}`);
      return;
    }
    kjobs.set(ref, { state: "slow" });
    paintKicad();
  }
  const repaintAssoc = (r) => {
    const box = root.querySelector(`[data-cp-assoc="${CSS.escape(r.key)}"]`);
    if (!box) return;
    const focused = document.activeElement?.matches("[data-cp-aq]");
    const pos = focused ? document.activeElement.selectionStart : null;
    box.outerHTML = assocHtml(r);
    if (focused) { const inp = root.querySelector("[data-cp-aq]"); inp.focus(); inp.setSelectionRange(pos, pos); }
  };

  const paintRows = () => {
    const rows = data.rows;
    $("[data-cp-bom-hint]").textContent = `pour ${data.boards} carte${data.boards > 1 ? "s" : ""} · clic sur les réfs = copier pour Ctrl+F dans KiCad`;
    $("[data-cp-rows]").innerHTML = GROUPS.map(([g, title, tone]) => {
      const rs = rows.filter((r) => r.group === g);
      if (!rs.length) return "";
      return `<div class="cp-grp" data-grp><div class="cp-grp__head"><span class="cp-lbl cp-tone--${tone}">${title}</span><span class="cp-hint">${rs.length}</span>
        ${g === "order" ? `<a class="cp-link" href="${esc(data.urls.order)}" target="stockelec-main">commander</a>` : ""}</div>${rs.map(rowHtml).join("")}</div>`;
    }).join("") || `<p class="cp-hint cp-empty">Aucun composant dans ce schéma pour l'instant.</p>`;
    applyFilter();
    if (open) {
      const r = rows.find((x) => x.key === open);
      if (!r || r.group !== "assoc") open = null;
      else if (!assocCache[open]) searchAssoc(r, assocQuery(r));
    }
  };
  const applyFilter = () => {
    const words = ($("[data-cp-filter]").value || "").toLowerCase().split(/\s+/).filter(Boolean);
    root.querySelectorAll("[data-cp-rows] .cp-row").forEach((el) => { el.hidden = !words.every((w) => el.dataset.search.includes(w)); });
    root.querySelectorAll("[data-grp]").forEach((g) => { g.hidden = ![...g.querySelectorAll(".cp-row")].some((x) => !x.hidden); });
  };
  $("[data-cp-filter]").addEventListener("input", applyFilter);

  let aSeq = 0;
  async function searchAssoc(r, q) {
    const seq = ++aSeq;
    assocCache[r.key] = { q, rows: assocCache[r.key]?.rows ?? null };
    const j = await (await fetch(`${D.assocSearchUrl}?q=${encodeURIComponent(q)}`)).json();
    if (seq !== aSeq) return;
    assocCache[r.key] = { q, rows: j.rows, lcsc: null };
    if (!j.rows.length && q) searchLcsc(r, q);
    else repaintAssoc(r);
  }

  /* ── Contrôles ── */
  const ICON = { bad: "✕", warn: "!", ok: "✓" };
  const paintChecks = () => {
    const S = data.summary;
    $("[data-cp-check-pills]").innerHTML = (S.bad ? `<span class="cp-pill cp-pill--bad">${S.bad} bloquant${S.bad > 1 ? "s" : ""}</span>` : "")
      + (S.warn ? `<span class="cp-pill cp-pill--warn">${S.warn} à vérifier</span>` : "") + (!S.bad && !S.warn ? `<span class="cp-pill cp-pill--ok">rien à signaler</span>` : "");
    $("[data-cp-checks]").innerHTML = data.checks.map((k) => `<div class="cp-check cp-check--${k.level}">
      <span class="cp-check__ico">${ICON[k.level]}</span>
      <span class="cp-check__txt"><span class="cp-check__title"><b>${esc(k.title)}</b>${k.tag ? `<span class="cp-pill cp-pill--off">${esc(k.tag)}</span>` : ""}</span>
        <span class="cp-hint">${esc(k.text)}</span>
        ${k.copy || k.link ? `<span class="cp-check__acts">${k.copy ? `<button type="button" class="btn btn--ghost btn--sm" data-cp-copy="${esc(k.copy)}">Copier ${esc(k.copy)}</button>` : ""}${k.link ? `<a class="btn btn--ghost btn--sm" href="${esc(k.link)}" target="stockelec-main">Fiche</a>` : ""}</span>` : ""}</span>
    </div>`).join("");
    const nl = { ok: "", running: "Contrôles électriques : export de la netlist en cours…", nocli: "Contrôles électriques désactivés : kicad-cli introuvable (⚙ pour indiquer son chemin).",
      error: `Contrôles électriques : kicad-cli a échoué (${data.netlist_error}).` }[data.netlist] ?? "";
    $("[data-cp-netlist]").textContent = nl;
  };

  /* ── Associations en attente ── */
  const paintPending = () => {
    const P = data.pending;
    $("[data-cp-npending]").textContent = P.length || "";
    $("[data-cp-pending]").innerHTML = P.map((p) => `<div class="cp-pend">
      <b class="mono">${esc(p.ref)}</b><span class="cp-ellip">${esc(p.name)}</span>
      ${p.lcsc ? `<button type="button" class="btn btn--ghost btn--sm" data-cp-copy="${esc(p.lcsc)}">⧉ ${esc(p.lcsc)}</button>` : `<span class="cp-hint">sans réf. LCSC</span>`}
      <button type="button" class="cp-x" data-cp-forget="${esc(p.ref)}" title="Annuler l'association">×</button></div>`).join("")
      || `<span class="cp-hint">Rien en attente : clique sur une ligne « à associer » pour choisir une pièce de ton stock ou chez LCSC.</span>`;
    const writable = P.filter((p) => p.writable).length;
    const btn = $("[data-cp-write]");
    btn.disabled = data.locked || !writable;
    btn.classList.toggle("btn--ghost", btn.disabled);
    $("[data-cp-write-hint]").textContent = !P.length ? "" : data.locked ? "ferme le schéma dans KiCad pour écrire"
      : writable ? `${writable} symbole${writable > 1 ? "s" : ""} à compléter` : "aucune réf. LCSC à écrire";
  };

  /* ── Export ── */
  const paintExport = () => {
    const E = data.export;
    const bom = `<a class="cp-exp" href="${esc(data.urls.bom)}"><span><span class="mono">BOM_JLCPCB.csv</span><span class="cp-hint"> · ${E.bom_lines} lignes · ${E.bom_nolcsc ? `<span class="cp-tone--warn">${E.bom_nolcsc} sans réf. LCSC</span>` : "complet"}</span></span><span class="btn btn--ghost btn--sm">⤓</span></a>`;
    const cpl = E.has_pcb
      ? `<a class="cp-exp" href="${esc(data.urls.cpl)}"><span><span class="mono">CPL_JLCPCB.csv</span><span class="cp-hint"> · ${E.cpl} positions${E.pcb_late ? ` · <span class="cp-tone--warn">PCB en retard</span>` : ""}</span></span><span class="btn btn--ghost btn--sm">⤓</span></a>`
      : `<span class="cp-exp is-off"><span><span class="mono">CPL_JLCPCB.csv</span><span class="cp-hint"> · pas de .kicad_pcb</span></span></span>`;
    const zip = `<a class="cp-exp" href="${esc(data.urls.zip)}"><span><span class="mono">JLCPCB.zip</span><span class="cp-hint"> · BOM + CPL${E.has_pcb && data.cli ? " + Gerbers" : ""}</span></span><span class="btn btn--ghost btn--sm">⤓</span></a>`;
    $("[data-cp-export]").innerHTML = bom + cpl;
    $("[data-cp-export-menu]").innerHTML = bom + cpl + zip;
  };

  const render = () => {
    paintTop(); paintSummary(); paintChanges(); paintJournal(); paintRows(); paintChecks(); paintPending(); paintExport(); paintTimes();
    root.dispatchEvent(new CustomEvent("cp:state", { detail: data }));     // onglets Ajouter / Fabriquer (copilot_add.js)
  };
  const status = (st, text) => {
    $("[data-cp-dot]").className = `cp-dot cp-dot--${st}`;
    if (text != null) $("[data-cp-watch]").textContent = text;
  };
  const alert = (t) => { const a = $("[data-cp-alert]"); a.hidden = false; a.textContent = t; };

  /* ── Interrogation ── */
  async function refresh(full) {
    clearTimeout(timer);
    try {
      const u = new URL(D.stateUrl, window.location.origin);
      u.searchParams.set("boards", boards);
      const t = Date.now();
      if (sig && !full && t - lastFull < 30000) u.searchParams.set("sig", sig);     // stock et prix : relecture complète toutes les 30 s
      else lastFull = t;
      const j = await (await fetch(u)).json();
      if (j.status === "setup") { showSetup(true); status("off", "aucun schéma suivi"); return; }
      if (j.status === "missing") { status("bad", `${j.file} introuvable`); alert(`Le fichier ${j.path} n'existe plus. Change de schéma avec ⚙.`); }
      else if (j.status === "error") { status("bad", `${j.file} illisible`); alert(`Lecture impossible : ${j.error}`); sig = j.sig || ""; }
      else if (j.unchanged) {
        skew = Date.now() / 1000 - j.now;
        if (data && data.fetching && !j.fetching) lastFull = 0;
        status("ok"); paintTimes();
      } else {
        const changed = sig && j.sig.split("|")[0] !== sig.split("|")[0];
        data = j; sig = j.sig; skew = Date.now() / 1000 - j.now;
        status("ok"); render();
        if (changed) { root.classList.add("is-flash"); setTimeout(() => root.classList.remove("is-flash"), 900); }
        if (j.fetching) lastFull = 0;
      }
    } catch (_) {
      status("bad", "StockElec ne répond pas…");
    } finally {
      timer = setTimeout(() => refresh(false), document.hidden ? 10000 : 2500);
    }
  }
  document.addEventListener("visibilitychange", () => { if (!document.hidden) refresh(false); });
  setInterval(paintTimes, 5000);

  /* ── Actions ── */
  let aqTimer = null;
  root.addEventListener("input", (e) => {
    if (!e.target.matches("[data-cp-aq]")) return;
    const r = data.rows.find((x) => x.key === open);
    clearTimeout(aqTimer);
    aqTimer = setTimeout(() => r && searchAssoc(r, e.target.value.trim()), 250);
  });
  root.addEventListener("click", async (e) => {
    const t = e.target;
    const refs = t.closest("[data-cp-refs]");
    if (refs) { copy(refs.dataset.cpRefs, `« ${refs.dataset.cpRefs} » copié · Ctrl+F dans KiCad`); return; }
    const cp = t.closest("[data-cp-copy]");
    if (cp) { copy(cp.dataset.cpCopy); return; }
    if (t.closest("[data-cp-close]")) { open = null; paintRows(); return; }
    const pick = t.closest("[data-cp-pick]");
    if (pick) {
      const r = data.rows.find((x) => x.key === open);
      pick.disabled = true;
      const j = await post(D.assocUrl, { refs: r.refs, component_id: Number(pick.dataset.cpPick) });
      toast(j.ok ? j.message : j.error);
      if (j.ok) { open = null; delete assocCache[r.key]; refresh(true); } else pick.disabled = false;
      return;
    }
    if (t.closest("[data-cp-lcsc-go]")) {
      const r = data.rows.find((x) => x.key === open);
      if (r) searchLcsc(r, assocCache[r.key].q);
      return;
    }
    const take = t.closest("[data-cp-take]");
    if (take) {
      const r = data.rows.find((x) => x.key === open);
      take.disabled = true;
      take.textContent = "Ajout…";
      const j = await post(D.lcscTakeUrl, { refs: r.refs, lcsc: take.dataset.cpTake }).catch(() => ({ ok: false, error: "StockElec ne répond pas." }));
      toast(j.ok ? j.message : j.error);
      if (!j.ok) { take.disabled = false; take.textContent = "Prendre celle-ci"; return; }
      if (j.kicad === "unavailable") kjobs.set(j.lcsc, { state: "unavailable" });
      else { kjobs.set(j.lcsc, { state: "running" }); watchKicad(j.lcsc); }   // « done » : les noms arrivent au premier passage
      paintKicad();
      open = null; delete assocCache[r.key]; refresh(true);
      return;
    }
    const reg = t.closest("[data-cp-register]");
    if (reg) {
      reg.disabled = true;
      const j = await post(reg.dataset.cpRegister).catch(() => ({ ok: false }));
      toast(j.ok ? "Librairies déclarées dans KiCad. Redémarre KiCad pour qu'il les voie." : (j.symbols?.error || "Déclaration impossible"));
      if (j.ok) kjobs.forEach((k) => { if (k.registered === false) k.registered = true; });
      paintKicad();
      return;
    }
    const fg = t.closest("[data-cp-forget]");
    if (fg) { await post(D.forgetUrl, { refs: [fg.dataset.cpForget] }); refresh(true); return; }
    if (t.closest("[data-cp-write]")) {
      const j = await post(D.writeUrl);
      toast(j.ok ? `${j.done} champ${j.done > 1 ? "s" : ""} LCSC écrit${j.done > 1 ? "s" : ""} dans le schéma (copie .stockelec.bak à côté). Rouvre le schéma dans KiCad.` : j.error);
      refresh(true); return;
    }
    if (t.closest("[data-cp-notebook]")) {
      const j = await post(D.notebookUrl);
      toast(j.ok ? `${j.added} entrée${j.added > 1 ? "s" : ""} ajoutée${j.added > 1 ? "s" : ""} au carnet du projet` : "Échec");
      refresh(true); return;
    }
    if (t.closest("[data-cp-bom]")) {
      if (!window.confirm("Remplacer la nomenclature du projet par celle du schéma ? Les lignes actuelles sont effacées.")) return;
      const j = await post(D.bomUrl);
      toast(j.ok ? `Nomenclature du projet mise à jour (${j.lines} lignes)` : j.error);
      return;
    }
    if (t.closest("a, button, input, .cp-assoc")) return;
    const fr = t.closest(".cp-row.is-fiche");
    if (fr) {
      const r = data.rows.find((x) => x.key === fr.dataset.key);
      if (r) root.dispatchEvent(new CustomEvent("cp:fiche", { detail: { id: r.component_id, lcsc: r.lcsc, refs: r.refs } }));
      return;
    }
    const row = t.closest(".cp-row.is-click");
    if (row) {
      open = open === row.dataset.key ? null : row.dataset.key;
      paintRows();
      root.querySelector("[data-cp-aq]")?.focus();
    }
  });
  document.addEventListener("click", (e) => {     // ferme le menu d'export en cliquant ailleurs
    const m = root.querySelector(".cp-menu[open]");
    if (m && !m.contains(e.target)) m.open = false;
  });

  refresh(true);
}
