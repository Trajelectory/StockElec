/* Copilote, onglets : « Ajouter » (trouver une pièce, l'avoir dans KiCad), « Mon schéma » (copilot.js)
   et « Fabriquer » (contrôles, exports JLCPCB, ce qui manque). Fiche express partagée par les deux premiers. */
import { spark } from "./copilot.js";

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }).then((r) => r.json());
const getJson = (url) => fetch(url, { cache: "no-store" }).then((r) => r.json());
const nb = (n) => Number(n).toLocaleString("fr-FR");
const store = { get: (k) => { try { return localStorage.getItem(k); } catch (_) { return null; } },
  set: (k, v) => { try { localStorage.setItem(k, v); } catch (_) { /* stockage indisponible */ } } };
const money = (v, cur) => (v == null ? "" : `${v < 0.1 ? v.toFixed(4) : v < 10 ? v.toFixed(3) : v.toFixed(2)} ${cur || "€"}`.replace(".", ","));
const ohm = (r) => {
  const [d, u] = r >= 1e6 ? [r / 1e6, "MΩ"] : r >= 1e3 ? [r / 1e3, "kΩ"] : [r, "Ω"];
  return `${String(Number(d.toPrecision(3))).replace(".", ",")} ${u}`;
};
const E96 = Array.from({ length: 96 }, (_, i) => Math.round(10 ** (i / 96) * 100) / 100);
const e96 = (r) => {          // valeur E96 la plus proche
  const dec = 10 ** Math.floor(Math.log10(r));
  return E96.concat([10]).reduce((b, v) => (Math.abs(v * dec - r) < Math.abs(b - r) ? v * dec : b), Infinity);
};

export function initCopilotTabs() {
  const root = document.querySelector("[data-cp]");
  if (!root || !root.querySelector("[data-cp-tabs]")) return;
  const $ = (s) => root.querySelector(s);
  const D = root.dataset;
  const TKEY = `cp-tab-${D.pid}`;
  let state = null;

  const toast = (t) => {
    const el = $("[data-cp-toast]");
    el.textContent = t; el.hidden = false;
    clearTimeout(toast.t); toast.t = setTimeout(() => { el.hidden = true; }, 2600);
  };
  const copy = async (txt, label) => {
    try { await navigator.clipboard.writeText(txt); toast(label || `« ${txt} » copié`); }
    catch (_) { toast("Copie impossible (presse-papiers indisponible)"); }
  };

  /* ── Onglets ── */
  let tab = store.get(TKEY) || "sch";
  const showTab = (t) => {
    tab = t; store.set(TKEY, t);
    root.querySelectorAll("[data-cp-tabs] button").forEach((b) => b.classList.toggle("is-on", b.dataset.tab === t));
    root.querySelectorAll("[data-cp-pane]").forEach((p) => { p.hidden = p.dataset.cpPane !== t; });
    if (t === "add") { loadSide(); $("[data-ca-q]").focus(); }
  };
  root.querySelectorAll("[data-cp-tabs] button").forEach((b) => b.addEventListener("click", () => showTab(b.dataset.tab)));
  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.ctrlKey || e.metaKey || e.target.closest("input, textarea, select")) return;
    e.preventDefault();
    showTab("add");
  });

  /* ═════ Fiche express ═════ */
  const kjobs = new Set();          // réf. LCSC en cours de génération
  const ficheHtml = (f, refs) => {
    const K = f.kicad;
    let kicad;
    if (K) {
      kicad = `<div class="cp-sym"><span class="cp-lbl">Dans KiCad</span>
        <button type="button" class="cp-sym__name mono" data-ca-copy="${esc(K.symbol)}" title="Copier, puis colle dans « Ajouter un symbole » de KiCad">${esc(K.symbol)} <span>⧉ Copier</span></button>
        ${K.footprint ? `<button type="button" class="cp-sym__fp mono" data-ca-copy="${esc(K.footprint)}" title="Copier le nom de l'empreinte">${esc(K.footprint)} ⧉</button>` : ""}
        <span class="cp-hint">${K.model_3d ? "symbole · empreinte · modèle 3D" : "symbole · empreinte (pas de modèle 3D)"}</span>
        ${K.registered === false ? `<span class="cp-hint cp-tone--warn">La librairie n'est pas encore déclarée dans KiCad.</span>
          <button type="button" class="btn btn--ghost btn--sm" data-ca-register="${esc(f.register_url)}">Déclarer dans KiCad</button>` : ""}</div>`;
    } else if (!f.lcsc) {
      kicad = `<div class="cp-sym"><span class="cp-hint">Pas de réf. LCSC sur cette fiche : pas de symbole généré automatiquement.</span></div>`;
    } else if (f.kicad_state === "running" || kjobs.has(f.lcsc)) {
      kicad = `<div class="cp-sym"><span class="cp-hint"><i class="cp-spin"></i> Génération du symbole, de l'empreinte et du modèle 3D…</span></div>`;
    } else {
      kicad = `<div class="cp-sym">${f.kicad_state === "failed" ? `<span class="cp-hint cp-tone--warn">Dernier essai : ${esc(f.kicad_msg)}</span>` : ""}
        <button type="button" class="btn" data-ca-take="${esc(f.lcsc)}">${f.in_stock ? "Générer pour KiCad" : "Prendre · fiche + symbole KiCad"}</button>
        <span class="cp-hint">${f.in_stock ? "Symbole, empreinte et modèle 3D depuis LCSC." : "Ajoute la fiche à ton stock (quantité 0) et génère symbole, empreinte et 3D."}</span></div>`;
    }
    const pics = f.pinout ? `<div class="cp-fiche__cad"><img src="${esc(f.pinout)}" alt="Brochage" loading="lazy"><img src="${esc(f.footprint)}" alt="Empreinte" loading="lazy"></div>`
      : f.image ? `<div class="cp-fiche__cad"><img class="is-photo" src="${esc(f.image)}" alt="" loading="lazy"></div>` : "";
    const links = [f.datasheet && `<a class="btn btn--ghost btn--sm" href="${esc(f.datasheet)}" target="_blank" rel="noopener">Datasheet</a>`,
      f.lcsc && `<a class="btn btn--ghost btn--sm" href="https://www.lcsc.com/product-detail/${esc(f.lcsc)}.html" target="_blank" rel="noopener">LCSC</a>`,
      f.detail && `<a class="btn btn--ghost btn--sm" href="${esc(f.detail)}" target="stockelec-main">Fiche stock</a>`].filter(Boolean).join("");
    return `${refs ? `<span class="cp-lbl">${esc(refs.slice(0, 8).join(" "))}</span>` : ""}
      <div class="cp-fiche__head"><b>${esc(f.name)}</b>
        <span class="mono cp-hint">${esc([f.lcsc, f.mpn, f.manufacturer, f.package].filter(Boolean).join(" · "))}</span></div>
      <div class="cp-fiche__stock">${f.in_stock
        ? `<span class="mono"><b>${nb(f.qty)}</b> en stock</span>${f.loc ? `<span class="cp-loc">${esc(f.loc)}</span>` : ""}`
        : `<span class="cp-pill cp-pill--off">pas dans ton stock</span>`}
        ${f.price != null ? `<span class="mono cp-hint">${money(f.price)} / pc</span>` : ""}</div>
      ${kicad}${pics}
      ${f.attrs.length ? `<dl class="cp-fiche__attrs">${f.attrs.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : ""}
      ${f.projects.length ? `<span class="cp-hint">Déjà dans : ${esc(f.projects.join(", "))}</span>` : ""}
      ${links ? `<div class="cp-fiche__links">${links}</div>` : ""}`;
  };
  let fSeq = 0;
  const lastFiche = { side: null, drawer: null };      // {id, lcsc, refs} pour rafraîchir
  async function showFiche(where, q) {
    const box = where === "side" ? $("[data-ca-fiche]") : $("[data-cp-drawer-body]");
    if (where === "drawer") $("[data-cp-drawer]").hidden = false;
    lastFiche[where] = q;
    const seq = ++fSeq;
    if (!box.innerHTML.trim() || box.querySelector(".cp-fiche__empty")) box.innerHTML = `<span class="cp-hint">Chargement de la fiche…</span>`;
    else box.classList.add("is-loading");
    const u = new URL(D.addFicheUrl, location.origin);
    if (q.id) u.searchParams.set("id", q.id); else u.searchParams.set("lcsc", q.lcsc);
    const j = await getJson(u).catch(() => ({ ok: false, error: "StockElec ne répond pas." }));
    if (seq !== fSeq && lastFiche[where] !== q) return;
    box.classList.remove("is-loading");
    box.innerHTML = j.ok ? ficheHtml(j, q.refs) : `<span class="cp-hint">${esc(j.error)}</span>`;
    if (j.ok && j.kicad_state === "running" && j.lcsc && !kjobs.has(j.lcsc)) watch(j.lcsc, j.id);
  }
  const closeDrawer = () => { $("[data-cp-drawer]").hidden = true; lastFiche.drawer = null; };
  $("[data-cp-drawer-close]").addEventListener("click", closeDrawer);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("[data-cp-drawer]").hidden) closeDrawer(); });
  root.addEventListener("cp:fiche", (e) => showFiche("drawer", e.detail));

  /* Génération KiCad : on suit jusqu'au bout, puis la fiche affiche le nom à copier */
  async function watch(ref, id) {
    kjobs.add(ref);
    for (let i = 0; i < 60; i++) {
      await new Promise((ok) => setTimeout(ok, 3000));
      const j = await post(D.lcscKicadUrl, { lcsc: ref }).catch(() => null);
      if (!j || !j.ok || j.state === "running") continue;
      kjobs.delete(ref);
      if (j.state === "done") toast(`${ref} prêt dans KiCad : ${j.symbol}`);
      else toast(`${ref} : génération impossible (${j.message || "voir la fiche"})`);
      refreshAfter(ref, id);
      return;
    }
    kjobs.delete(ref);
    toast(`${ref} : la génération est longue, regarde la fiche dans un moment.`);
  }
  const refreshAfter = (ref, id) => {
    ["side", "drawer"].forEach((w) => { const q = lastFiche[w]; if (q && (q.lcsc === ref || (id && q.id === id))) showFiche(w, { ...q, id: id || q.id }); });
    if (lastQ) search(lastQ, true);
    usualLoaded = false; if (tab === "add") loadSide();
  };
  async function take(ref, btn) {
    if (btn) { btn.disabled = true; btn.textContent = "Ajout…"; }
    const j = await post(D.addTakeUrl, { lcsc: ref }).catch(() => ({ ok: false, error: "StockElec ne répond pas." }));
    if (!j.ok) { toast(j.error); if (btn) { btn.disabled = false; btn.textContent = "Prendre"; } return; }
    toast(j.created ? `${ref} ajouté à ton stock (quantité 0)` : `${ref} : génération KiCad lancée`);
    if (j.kicad === "unavailable") toast("Génération KiCad indisponible (JLC2KiCadLib absent ?)");
    else if (j.kicad !== "done") { kjobs.add(ref); watch(ref, j.component_id); }
    showFiche("side", { id: j.component_id, lcsc: ref });
    if (lastQ) search(lastQ, true);
  }

  /* ═════ Recherche « Il me faut… » ═════ */
  let lastQ = "", sSeq = 0, sTimer = null, sel = null;
  const resRow = (r, src) => {
    const key = r.id ? `id:${r.id}` : `lcsc:${r.lcsc}`;
    const act = r.ready ? `<button type="button" class="btn btn--ghost btn--sm" data-ca-open="${esc(key)}">✓ dans KiCad</button>`
      : r.lcsc ? (kjobs.has(r.lcsc) ? `<span class="cp-hint"><i class="cp-spin"></i> KiCad…</span>` : `<button type="button" class="btn btn--sm" data-ca-take="${esc(r.lcsc)}">Prendre</button>`)
        : `<span class="cp-hint">sans réf. LCSC</span>`;
    const where = src === "stock"
      ? `<span class="mono">${nb(r.qty)} pcs</span>${r.loc ? `<span class="cp-loc">${esc(r.loc)}</span>` : ""}`
      : `<span class="mono cp-hint ${r.stock === 0 ? "cp-tone--bad" : ""}">${r.stock == null ? "?" : nb(r.stock)} chez LCSC</span>`;
    return `<div class="cp-res ${sel === key ? "is-sel" : ""}" data-ca-key="${esc(key)}">
      <span class="cp-res__img">${r.image || r.image_url ? `<img src="${esc(r.image || r.image_url)}" alt="" loading="lazy">` : ""}</span>
      <span class="cp-res__txt"><b class="cp-ellip">${esc(src === "stock" ? r.name : r.mpn || r.lcsc)}</b>
        <span class="mono cp-hint cp-ellip">${esc([r.lcsc, src === "stock" ? r.mpn : r.manufacturer, r.package, src === "lcsc" ? r.description : ""].filter(Boolean).join(" · "))}</span></span>
      <span class="cp-res__where">${where}</span>
      <span class="mono cp-hint cp-r">${money(r.price, r.currency)}</span>
      <span class="cp-r">${act}</span></div>`;
  };
  const paintResults = (j) => {
    $("[data-ca-chips]").innerHTML = (j.chips || []).map((c) => `<span class="cp-chip ${c.kind !== "Texte" ? "is-on" : ""}"><i>${esc(c.kind)}</i> ${esc(c.text)}</span>`).join("");
    const box = $("[data-ca-results]");
    if (!j.q) { box.innerHTML = ""; return; }
    const stock = j.stock.length
      ? `${j.close ? `<span class="cp-hint">Rien d'exact : ce qui s'en rapproche (mêmes valeurs ou boîtier).</span>` : ""}${j.stock.map((r) => resRow(r, "stock")).join("")}`
      : `<span class="cp-hint cp-res__none">Rien dans ton stock pour « ${esc(j.q)} ».</span>`;
    const lc = j.lcsc_error ? `<span class="cp-hint cp-tone--warn">${esc(j.lcsc_error)}</span>`
      : j.lcsc == null ? `<span class="cp-hint"><i class="cp-spin"></i> Recherche chez LCSC…</span>`
        : j.lcsc.length ? j.lcsc.map((r) => resRow(r, "lcsc")).join("") : `<span class="cp-hint">Rien chez LCSC non plus. Essaie la référence fabricant ou une réf. Cxxxx.</span>`;
    box.innerHTML = `<div class="cp-agrp"><span class="cp-lbl">Dans tes tiroirs</span><span class="cp-hint">${j.stock.length || ""}</span></div>${stock}
      <div class="cp-agrp"><span class="cp-lbl">Chez LCSC</span><span class="cp-hint">${j.lcsc?.length || ""}</span></div>${lc}`;
    box._rows = Object.fromEntries([...j.stock.map((r) => [`id:${r.id}`, r]), ...(j.lcsc || []).map((r) => [r.component_id ? `id:${r.component_id}` : `lcsc:${r.lcsc}`, r])]);
  };
  async function search(q, quiet) {
    lastQ = q;
    const seq = ++sSeq;
    if (!q) { paintResults({ q: "" }); return; }
    if (!quiet) $("[data-ca-results]").classList.add("is-loading");
    const j = await getJson(`${D.addSearchUrl}?q=${encodeURIComponent(q)}`).catch(() => ({ ok: false, q, chips: [], stock: [], lcsc: [], lcsc_error: "StockElec ne répond pas." }));
    if (seq !== sSeq) return;
    $("[data-ca-results]").classList.remove("is-loading");
    paintResults(j);
  }
  $("[data-ca-q]").addEventListener("input", (e) => {
    clearTimeout(sTimer);
    sTimer = setTimeout(() => search(e.target.value.trim()), 400);
  });
  $("[data-ca-q]").addEventListener("keydown", (e) => {
    if (e.key === "Enter") { clearTimeout(sTimer); search(e.target.value.trim()); }
  });

  /* ═════ Habituelles + résistances (chargées à l'ouverture de l'onglet) ═════ */
  let usualLoaded = false, resLoaded = false, resistors = [];
  async function loadSide() {
    if (!usualLoaded) {
      usualLoaded = true;
      const j = await getJson(D.addUsualUrl).catch(() => ({ rows: [] }));
      $("[data-ca-usual]").innerHTML = j.rows.map((r) => `<button type="button" class="cp-usual__it" data-ca-key="id:${r.id}" title="${esc(r.name)}">
          <b class="cp-ellip">${esc(r.name)}</b><span class="mono cp-hint cp-ellip">${esc([r.package, r.lcsc].filter(Boolean).join(" · "))}</span>
          <span class="cp-usual__foot"><span class="cp-hint">${r.projects} projets</span>${r.ready ? `<span class="cp-pill cp-pill--ok">KiCad ✓</span>` : ""}${r.loc ? `<span class="cp-loc">${esc(r.loc)}</span>` : ""}</span></button>`).join("")
        || `<span class="cp-hint">Les pièces que tu utilises dans au moins deux projets apparaîtront ici.</span>`;
    }
    if (!resLoaded) {
      resLoaded = true;
      resistors = (await getJson(D.addResUrl).catch(() => ({ rows: [] }))).rows;
      calc();
    }
  }

  /* ═════ Calculs ═════ */
  const val = (k) => parseFloat(String(root.querySelector(`[data-calc="${k}"]`).value).replace(",", "."));
  const rTag = (r, pkg = true) => `<span class="cp-calc__r" title="${esc(r.package)}"><b class="mono">${esc(r.label || ohm(r.ohms))}</b>${pkg && r.package ? `<span class="cp-hint">${esc(r.package)}</span>` : ""}${r.loc ? `<span class="cp-loc">${esc(r.loc)}</span>` : ""}</span>`;
  function calc() {
    const uniq = [];
    resistors.forEach((r) => { if (!uniq.some((u) => Math.abs(u.ohms - r.ohms) < 1e-6)) uniq.push(r); });
    // Pont diviseur : Vout = Vref × (1 + R1/R2)
    const vref = val("vref"), vout = val("vout");
    const div = $("[data-calc-div]");
    if (!(vref > 0 && vout > vref)) div.innerHTML = `<span class="cp-hint">Il faut V<sub>out</sub> &gt; V<sub>ref</sub> &gt; 0.</span>`;
    else {
      const k = vout / vref - 1;
      const pairs = [];
      uniq.forEach((r2) => {
        if (r2.ohms < 1e3 || r2.ohms > 1e6) return;          // courant du pont raisonnable
        uniq.forEach((r1) => { if (r1 !== r2) pairs.push({ r1, r2, out: vref * (1 + r1.ohms / r2.ohms) }); });
      });
      pairs.sort((a, b) => Math.abs(a.out - vout) - Math.abs(b.out - vout));
      const best = pairs.slice(0, 3);
      const i1 = e96(k * 10e3);
      div.innerHTML = (best.length ? best.map((p) => `<div class="cp-calc__line">R1 ${rTag(p.r1, false)} R2 ${rTag(p.r2, false)}
          <span class="mono ${Math.abs(p.out - vout) / vout > 0.02 ? "cp-tone--warn" : "cp-tone--ok"}">${p.out.toFixed(3).replace(".", ",")} V</span></div>`).join("")
        : `<span class="cp-hint">Pas assez de résistances en stock pour un pont.</span>`)
        + `<span class="cp-hint">Idéal (E96, hors stock) : R1 ${ohm(i1)} · R2 10 kΩ → ${(vref * (1 + i1 / 10e3)).toFixed(3).replace(".", ",")} V</span>`;
    }
    // LED : R = (Valim − Vf) / I
    const vs = val("vs"), vf = val("vf"), ma = val("ma");
    const led = $("[data-calc-led]");
    if (!(vs > vf && vf >= 0 && ma > 0)) led.innerHTML = `<span class="cp-hint">Il faut V<sub>alim</sub> &gt; V<sub>f</sub> et I &gt; 0.</span>`;
    else {
      const R = (vs - vf) / (ma / 1000);
      const above = uniq.filter((r) => r.ohms >= R).sort((a, b) => a.ohms - b.ohms)[0];
      const near = uniq.slice().sort((a, b) => Math.abs(a.ohms - R) - Math.abs(b.ohms - R))[0];
      const line = (r, why) => {
        const i = (vs - vf) / r.ohms, p = i * i * r.ohms;
        return `<div class="cp-calc__line">${rTag(r)}<span class="mono">${(i * 1000).toFixed(1).replace(".", ",")} mA · ${(p * 1000).toFixed(0)} mW</span><span class="cp-hint">${why}</span></div>`;
      };
      led.innerHTML = `<span class="cp-hint">Calcul : <b class="mono">${ohm(R)}</b></span>`
        + (above ? line(above, "juste au-dessus") : "")
        + (near && near !== above ? line(near, "la plus proche") : "")
        + (!uniq.length ? `<span class="cp-hint">Aucune résistance en stock.</span>` : "");
    }
  }
  root.querySelectorAll("[data-calc]").forEach((i) => i.addEventListener("input", calc));

  /* ═════ Clics de l'onglet Ajouter et des fiches ═════ */
  root.addEventListener("click", (e) => {
    const t = e.target;
    const cp = t.closest("[data-ca-copy]");
    if (cp) { copy(cp.dataset.caCopy, `« ${cp.dataset.caCopy} » copié · colle-le dans « Ajouter un symbole » de KiCad`); return; }
    const tk = t.closest("[data-ca-take]");
    if (tk) { take(tk.dataset.caTake, tk); return; }
    const reg = t.closest("[data-ca-register]");
    if (reg) {
      reg.disabled = true;
      post(reg.dataset.caRegister).then((j) => {
        toast(j.ok ? "Librairies déclarées dans KiCad. Redémarre KiCad pour qu'il les voie." : (j.symbols?.error || "Déclaration impossible"));
        ["side", "drawer"].forEach((w) => lastFiche[w] && showFiche(w, lastFiche[w]));
      }).catch(() => { reg.disabled = false; });
      return;
    }
    const it = t.closest("[data-ca-key]");
    if (it && !t.closest("a")) {
      const [kind, v] = it.dataset.caKey.split(":");
      sel = it.dataset.caKey;
      root.querySelectorAll(".cp-res").forEach((x) => x.classList.toggle("is-sel", x.dataset.caKey === sel));
      showFiche("side", kind === "id" ? { id: Number(v) } : { lcsc: v });
    }
  });

  /* ═════ Fabriquer + compteurs des onglets (à chaque état du schéma) ═════ */
  const ICON = { bad: "✕", warn: "!", ok: "✓" };
  root.addEventListener("cp:state", (e) => {
    state = e.detail;
    const S = state.summary, E = state.export;
    const todo = S.assoc + S.bad;
    const nS = $("[data-cp-tab-n=sch]"), nF = $("[data-cp-tab-n=fab]");
    nS.textContent = todo || S.lines; nS.className = todo ? "is-bad" : "";
    nF.textContent = S.order || (S.bad ? "!" : "✓"); nF.className = S.bad ? "is-bad" : S.order ? "is-warn" : "is-ok";

    $("[data-cf-pills]").innerHTML = (S.bad ? `<span class="cp-pill cp-pill--bad">${S.bad} bloquant${S.bad > 1 ? "s" : ""}</span>` : "")
      + (S.warn ? `<span class="cp-pill cp-pill--warn">${S.warn} à vérifier</span>` : "") + (!S.bad && !S.warn ? `<span class="cp-pill cp-pill--ok">rien à signaler</span>` : "");
    $("[data-cf-kpi]").innerHTML = [[S.cost, `par carte${S.partial ? "*" : ""}`], [S.total, `pour ${state.boards} carte${state.boards > 1 ? "s" : ""}`],
      [S.ready, "lignes prêtes"], [S.order, "à commander"], [S.assoc, "à associer"]]
      .map(([v, k]) => `<div class="cp-stat"><b class="mono">${esc(v)}</b><span class="cp-hint">${k}</span></div>`).join("");
    $("[data-cf-spark]").innerHTML = state.series.length > 1 ? `<span class="cp-hint cp-small">Coût par carte au fil des sauvegardes</span>${spark(state.series)}` : "";
    const bad = state.checks.filter((c) => c.level !== "ok");
    $("[data-cf-checks]").innerHTML = bad.map((k) => `<button type="button" class="cp-fab__chk cp-check--${k.level}" data-cf-goto>
        <span class="cp-check__ico">${ICON[k.level]}</span><span class="cp-fab__chk-txt"><b>${esc(k.title)}</b>${k.text ? `<span class="cp-hint">${esc(k.text)}</span>` : ""}</span></button>`).join("")
      + (S.assoc ? `<button type="button" class="cp-fab__chk cp-check--bad" data-cf-goto><span class="cp-check__ico">?</span><span class="cp-ellip">${S.assoc} ligne${S.assoc > 1 ? "s" : ""} à associer dans la nomenclature</span></button>` : "")
      || `<span class="cp-hint">Tous les contrôles sont au vert.</span>`;

    const order = state.rows.filter((r) => r.group === "order");
    $("[data-cf-order-hint]").textContent = order.length ? `pour ${state.boards} carte${state.boards > 1 ? "s" : ""}` : "";
    $("[data-cf-order]").innerHTML = order.map((r) => `<div class="cp-fab__row">
        <span class="mono cp-ellip">${esc(r.refs.slice(0, 4).join(" "))}${r.refs.length > 4 ? ` +${r.refs.length - 4}` : ""}</span>
        <span class="cp-ellip">${esc(r.name)}</span><span class="mono cp-hint">${esc(r.lcsc) || "—"}</span>
        <span class="mono cp-tone--warn">${nb(r.missing)}</span></div>`).join("")
      || `<span class="cp-hint">Tout est dans ton stock pour ${state.boards} carte${state.boards > 1 ? "s" : ""}.</span>`;
    const ob = $("[data-cf-order-btn]");
    ob.hidden = !order.length; ob.href = state.urls.order;
    ob.textContent = `Commander les ${order.length > 1 ? `${order.length} pièces` : "pièce"} qui manque${order.length > 1 ? "nt" : ""}`;

    const z = $("[data-cf-zip]");
    z.href = state.urls.zip;
    $("[data-cf-gerbers]").innerHTML = !E.has_pcb ? `<span><span class="mono">Gerbers + perçages</span><span class="cp-hint"> · pas de .kicad_pcb</span></span>`
      : state.cli ? `<span><span class="mono">Gerbers + perçages</span><span class="cp-hint"> · faits par kicad-cli dans « Tout télécharger »${E.pcb_late ? ` · <span class="cp-tone--warn">PCB en retard</span>` : ""}</span></span>`
        : `<span><span class="mono">Gerbers + perçages</span><span class="cp-hint"> · kicad-cli introuvable (⚙)</span></span>`;
  });
  root.addEventListener("click", (e) => { if (e.target.closest("[data-cf-goto]")) showTab("sch"); });

  showTab(tab);
}
