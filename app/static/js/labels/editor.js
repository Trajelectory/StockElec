/* Éditeur d'étiquettes « studio ».

   Organisation (comme un logiciel de mise en page) :
   - barre de menus, barre d'options contextuelle, boîte à outils, onglets de documents ;
   - un espace de travail avec règles, repères et plusieurs « plans de travail » : quand le modèle
     appartient à une famille (ex. faces avant 1 à 4 cases), toutes les largeurs sont posées
     ensemble et les réglages de style se propagent aux blocs liés des autres largeurs ;
   - panneaux ancrés : Propriétés, Calques / Champs / Modèles, Nuancier / Historique ;
   - panneau Données : banc d'essai (tes cas difficiles), tout le stock, un plateau ;
   - aperçu « sur le bac » et barre d'état (zoom, curseur, santé du modèle sur tout le stock).

   Le rendu est celui de l'impression (render.js) : ce qu'on voit est ce qui sort.
   Toute modification passe par commit(libellé) : historique nommé, enregistrement
   automatique de chaque modèle modifié, vérification sur le stock. */

import { renderLabel, fitLabel, FIELDS, FIELD_LABEL, MM_PX, fieldValue, blockText, visibleFor } from "./render.js";
import { TYPES, GEOMETRY, VISIBILITY, PAPERS, FORMATS, blockName } from "./schema.js";
import { TEMPLATES } from "./templates.js";
import { buildSection } from "./controls.js";
import { pointerDrag } from "../modules/pointer-drag.js";

const ZOOMS = [1.5, 2, 3, 4, 5, 6, 8, 10, 12, 14, 16, 20, 24, 30, 40]; // px par mm
const GRID = 0.5;          // mm
const SNAP_PX = 6;         // distance d'aimantation, en pixels écran
const MIN = 0.5;           // taille mini d'un bloc, mm
const PAD = 64;            // marge autour des plans de travail, px
const AB_GAP = 58;         // espace entre deux plans de travail, px
const GEOM = new Set(["id", "x", "y", "w", "h", "link", "locked", "hidden", "name"]);
const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* indisponible */ } },
};
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const r2 = (v) => Math.round(v * 100) / 100;
const fmtMM = (v) => String(r2(v)).replace(".", ",");
const clone = (o) => JSON.parse(JSON.stringify(o));
const newId = () => "b" + Math.random().toString(36).slice(2, 8);
const norm = (s) => String(s || "").toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "").replace(/[^a-z0-9]+/g, " ").trim();
const svg = (d) => `<svg viewBox="0 0 24 24">${d}</svg>`;

/* Outils : clé, nom, raccourci, icône, type de bloc créé. */
const TOOLS = [
  { k: "select", name: "Sélection", key: "V", ico: '<path d="M5 3l14 8-6 1.5L10 19z"/>' },
  { k: "hand", name: "Main (ou Espace maintenu)", key: "H", ico: '<path d="M8 13V5.5a1.5 1.5 0 0 1 3 0V12m0-7a1.5 1.5 0 0 1 3 0v7m0-5.5a1.5 1.5 0 0 1 3 0V14a6 6 0 0 1-6 6h-1a6 6 0 0 1-5-2.7L3.6 14a1.5 1.5 0 0 1 2.4-1.8L8 14"/>' },
  { k: "zoom", name: "Zoom (Alt : arrière)", key: "Z", ico: '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l5 5M8 10.5h5M10.5 8v5"/>' },
  "-",
  { k: "text", name: "Texte libre", key: "T", type: "text", ico: '<path d="M5 6V4h14v2M12 4v16M9 20h6"/>' },
  { k: "field", name: "Champ de données", key: "F", type: "text", ico: '<path d="M8 4c-2 0-3 1-3 3v2c0 1.5-1 3-2 3 1 0 2 1.5 2 3v2c0 2 1 3 3 3M16 4c2 0 3 1 3 3v2c0 1.5 1 3 2 3-1 0-2 1.5-2 3v2c0 2-1 3-3 3"/>' },
  { k: "badge", name: "Badge", key: "U", type: "badge", ico: '<rect x="3" y="8" width="18" height="8" rx="4"/>' },
  "-",
  { k: "rect", name: "Rectangle", key: "M", type: "rect", ico: '<rect x="4" y="6" width="16" height="12" rx="1"/>' },
  { k: "ellipse", name: "Ellipse", key: "L", type: "rect", extra: { shape: "ellipse" }, ico: '<ellipse cx="12" cy="12" rx="8" ry="6"/>' },
  { k: "line", name: "Ligne", key: "/", type: "separator", ico: '<path d="M5 19L19 5"/>' },
  "-",
  { k: "qr", name: "QR code", key: "Q", type: "qr", ico: '<rect x="4" y="4" width="6" height="6"/><rect x="14" y="4" width="6" height="6"/><rect x="4" y="14" width="6" height="6"/><path d="M14 14h2v2h-2zM18 18h2v2h-2zM14 19h2M19 14v2"/>' },
  { k: "barcode", name: "Code-barres", key: "B", type: "barcode", ico: '<path d="M4 5v14M7 5v14M9 5v14M12 5v14M16 5v14M18 5v14M20 5v14"/>' },
  { k: "image", name: "Photo du composant", key: "I", type: "image", ico: '<rect x="3" y="5" width="18" height="14" rx="2"/><circle cx="9" cy="10" r="1.6"/><path d="M21 16l-5-5-8 8"/>' },
  { k: "bands", name: "Code couleur (résistances)", key: "R", type: "bands", ico: '<rect x="3" y="8" width="18" height="8" rx="4"/><path d="M8 8v8M11 8v8M14 8v8M18 8v8"/>' },
  "-",
  { k: "pipette", name: "Pipette de style : clique un bloc pour copier son style sur la sélection", key: "Y", ico: '<path d="M14 4l6 6-2 2-6-6zM12 6l-8 8v4h4l8-8"/>' },
];
const TOOL = Object.fromEntries(TOOLS.filter((t) => t !== "-").map((t) => [t.k, t]));
const STYLE_COPY = ["font_family", "font_size", "font_weight", "font_style", "color", "align", "valign", "line_height", "letter_spacing",
  "bg", "bg_color", "border", "border_color", "border_width", "border_radius", "opacity", "fit", "min_size", "line_clamp", "thickness", "dash"];
const PALETTE = ["#111111", "#3a3a3a", "#6b7280", "#9ca3af", "#e5e7eb", "#ffffff", "#e02424", "#f97316", "#facc15", "#16a34a",
  "#2fa84f", "#14b8a6", "#2b7de9", "#2563eb", "#8b5cf6", "#d946ef", "#e8a23a", "#8b4513", "#cfa36b", "#fbf5e6"];

export function initLabelEditor() {
  const root = document.querySelector("[data-le]");
  if (!root) return;
  const $ = (s) => root.querySelector(s);
  const $$ = (s) => [...root.querySelectorAll(s)];
  const data = JSON.parse(document.querySelector("[data-le-data]").textContent);

  /* ═════════ État ═════════ */
  const members = (data.family?.length ? data.family : [data.model]).map((m) => ({ id: m.id, name: m.name, layout: normalize(m.layout) }));
  let ai = Math.max(0, members.findIndex((m) => m.id === data.model.id));     // plan de travail actif
  const L = () => members[ai].layout;
  const family = members.length > 1;
  let sel = [];
  let tool = "select";
  const samples = data.samples.length ? data.samples : [{ id: 0, description: "10kΩ ±1% 125mW 0805", lcsc_part_number: "C17414", package: "0805",
    location: "A1", category: "Passifs / Résistances", category_color: "#2fa84f" }];
  let sampleIdx = 0;
  const opts = { snap: true, smart: true, rulers: true, margins: false, guidesOn: true, linkAll: true, nav: false, data: true, preview: false,
    lastField: "value_short", ...JSON.parse(store.get("lx-opts") || "{}") };
  const saveOpts = () => store.set("lx-opts", JSON.stringify(opts));
  let zoom = 8;

  function normalize(l) {
    const out = { ...(l || {}), canvas: { w: 50, h: 30, bg: "#ffffff", ...(l?.canvas || {}) }, blocks: [] };
    out.guides = { x: [...(l?.guides?.x || [])], y: [...(l?.guides?.y || [])] };
    const weights = { bold: "700", normal: "400" };
    for (const b of l?.blocks || []) {
      const blk = { ...(TYPES[b.type]?.defaults || {}), ...b, id: b.id || newId() };
      if (weights[blk.font_weight]) blk.font_weight = weights[blk.font_weight];
      out.blocks.push(blk);
    }
    return out;
  }
  const byId = (id, lay = L()) => lay.blocks.find((b) => b.id === id);
  const selected = () => sel.map((id) => byId(id)).filter(Boolean);
  const comp = () => samples[sampleIdx];

  /* ── Famille : blocs liés d'une largeur à l'autre ── */
  const keyOf = (b) => b.link || (b.name ? "n:" + norm(b.name) : `t:${b.type}:${b.field || ""}`);
  if (family) {
    // Lien automatique par nom (ou type + champ) quand le même bloc existe dans une autre largeur.
    const counts = {};
    members.forEach((m) => new Set(m.layout.blocks.map(keyOf)).forEach((k) => { counts[k] = (counts[k] || 0) + 1; }));
    members.forEach((m) => {
      const seen = new Set();
      m.layout.blocks.forEach((b) => { const k = keyOf(b); if (!b.link && counts[k] > 1 && !seen.has(k)) b.link = k; seen.add(k); });
    });
  }
  const twin = (b, m) => (b?.link ? m.layout.blocks.find((x) => x.link === b.link) : null);
  // État d'un bloc dans chaque largeur : "cur" | "ok" (même style) | "diff" | "miss"
  function linkState(b) {
    return members.map((m, i) => {
      if (i === ai) return "cur";
      const t = twin(b, m);
      if (!t) return "miss";
      return Object.keys({ ...b, ...t }).some((k) => !GEOM.has(k) && JSON.stringify(b[k]) !== JSON.stringify(t[k])) ? "diff" : "ok";
    });
  }
  function abState(i) {
    if (i === ai || !family) return null;
    let diff = 0;
    for (const b of L().blocks) { const t = twin(b, members[i]); if (t && Object.keys({ ...b, ...t }).some((k) => !GEOM.has(k) && JSON.stringify(b[k]) !== JSON.stringify(t[k]))) diff++; }
    return diff;
  }

  /* ═════════ Historique nommé ═════════ */
  const snap = () => JSON.stringify(members.map((m) => m.layout));
  const history = [{ s: snap(), label: "Ouverture", ai }];
  let hIdx = 0;
  function commit(label = "Modification") {
    const s = snap();
    if (s === history[hIdx].s) return;
    history.splice(hIdx + 1);
    history.push({ s, label, ai });
    if (history.length > 250) history.shift();
    hIdx = history.length - 1;
    afterChange();
  }
  function travel(i) {
    if (i < 0 || i >= history.length || i === hIdx) return;
    hIdx = i;
    JSON.parse(history[i].s).forEach((lay, k) => { members[k].layout = lay; });
    sel = sel.filter((id) => byId(id));
    renderAll();
    afterChange();
  }
  const undo = () => travel(hIdx - 1), redo = () => travel(hIdx + 1);
  function afterChange() {
    $('[data-lx-cmd="undo"]').disabled = hIdx <= 0;
    $('[data-lx-cmd="redo"]').disabled = hIdx >= history.length - 1;
    renderHistory();
    scheduleSave();
    scheduleCheck();
  }

  /* ═════════ Enregistrement automatique (chaque modèle modifié) ═════════ */
  const saveEl = $("[data-le-save]");
  const saved = members.map((m) => JSON.stringify({ n: m.name, l: m.layout }));
  let saveTimer = null, saving = null;
  const isDirty = () => members.some((m, i) => JSON.stringify({ n: m.name, l: m.layout }) !== saved[i]);
  function setSave(state) {
    const txt = { saving: "Enregistrement…", saved: "Enregistré", error: "Échec — réessayer" };
    saveEl.className = "lx-save" + (state ? " is-" + state : "");
    saveEl.textContent = txt[state] || "";
  }
  function scheduleSave() { if (!isDirty()) return; setSave("saving"); clearTimeout(saveTimer); saveTimer = setTimeout(flush, 700); }
  async function flush() {
    clearTimeout(saveTimer);
    if (saving) await saving;
    const todo = members.map((m, i) => ({ m, i, s: JSON.stringify({ n: m.name, l: m.layout }) })).filter((x) => x.s !== saved[x.i]);
    if (!todo.length) return;
    setSave("saving");
    saving = Promise.all(todo.map(({ m, i, s }) => fetch(data.saveUrl.replace(/0$/, m.id), {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: m.name, layout: m.layout }),
    }).then((r) => { if (!r.ok) throw new Error(r.status); saved[i] = s; })))
      .then(() => setSave(isDirty() ? "saving" : "saved"))
      .catch(() => setSave("error"))
      .finally(() => { saving = null; if (isDirty()) scheduleSave(); });
    return saving;
  }
  saveEl.addEventListener("click", () => { if (saveEl.classList.contains("is-error")) flush(); });
  window.addEventListener("beforeunload", (e) => { if (isDirty() || saving) { e.preventDefault(); e.returnValue = ""; } });
  const nameInput = $("[data-le-name]");
  nameInput.addEventListener("input", () => {
    members[ai].name = nameInput.value.trim() || "Sans nom";
    document.title = members[ai].name + " · Étiquettes";
    renderTabs(); renderWorldNames(); scheduleSave();
  });
  nameInput.addEventListener("keydown", (e) => { if (e.key === "Enter") nameInput.blur(); });

  /* ═════════ Espace de travail : plans de travail ═════════ */
  const ws = $("[data-lx-ws]"), world = $("[data-lx-world]");
  let abs = [];            // [{root, paper, host, ov, label, x, y}]
  let guideLayer = null;

  function placeArtboards() {
    const wsR = ws.getBoundingClientRect();
    const maxW = Math.max(...members.map((m) => m.layout.canvas.w)) * zoom;
    const totalH = members.reduce((s, m) => s + m.layout.canvas.h * zoom + AB_GAP, -AB_GAP);
    const navSpace = opts.nav ? 300 : 0;             // l'aperçu « sur le bac » flotte à droite : on centre dans la place restante
    const x0 = Math.max(PAD, (wsR.width - navSpace - maxW) / 2);
    let y = Math.max(PAD, (wsR.height - totalH) / 2);
    const pos = members.map((m) => { const p = { x: x0, y }; y += m.layout.canvas.h * zoom + AB_GAP; return p; });
    world.style.width = Math.max(wsR.width, x0 + maxW + PAD + navSpace) + "px";
    world.style.height = Math.max(wsR.height, y - AB_GAP + PAD) + "px";
    return pos;
  }
  function renderWorld() {
    const pos = placeArtboards();
    world.replaceChildren();
    abs = members.map((m, i) => {
      const { w, h, bg } = m.layout.canvas;
      const el = document.createElement("div");
      el.className = "lx-ab" + (i === ai ? " is-on" : "");
      el.style.cssText = `left:${pos[i].x}px;top:${pos[i].y}px`;
      el.dataset.ab = i;
      el.innerHTML = `<div class="lx-ab__name" data-ab-name="${i}"></div>
        <div class="lx-paper${bg === "transparent" ? " is-clear" : ""}" style="width:${w * zoom}px;height:${h * zoom}px">
          <div class="lx-paper__label"></div>${i === ai ? '<div class="lx-ov"></div>' : ""}</div>`;
      world.appendChild(el);
      return { root: el, paper: el.querySelector(".lx-paper"), host: el.querySelector(".lx-paper__label"), ov: el.querySelector(".lx-ov"), x: pos[i].x, y: pos[i].y };
    });
    abs[ai].paper.dataset.lxActive = "";
    guideLayer = document.createElement("div");
    guideLayer.className = "lx-ov";
    guideLayer.style.zIndex = 2;
    world.appendChild(guideLayer);
    members.forEach((_, i) => renderLabelOf(i));
    renderWorldNames();
    renderGuides();
    renderOverlay();
  }
  function renderWorldNames() {
    abs.forEach((a, i) => {
      const m = members[i], st = abState(i);
      const n = a.root.querySelector("[data-ab-name]");
      n.innerHTML = `<b>${esc(m.name)}</b><em>${fmtMM(m.layout.canvas.w)} × ${fmtMM(m.layout.canvas.h)} mm</em>`
        + (family ? (i === ai ? '<span class="lx-ab__st is-ok">plan actif</span>'
          : `<span class="lx-ab__st ${st ? "is-diff" : "is-ok"}">${st ? `${st} écart${st > 1 ? "s" : ""}` : "lié"}</span>`) : "");
    });
  }
  function renderLabelOf(i) {
    const a = abs[i]; if (!a) return;
    const lay = members[i].layout;
    const lab = renderLabel(lay, comp(), { editor: !opts.preview });
    lab.style.transform = `scale(${zoom / MM_PX})`;
    lab.style.transformOrigin = "0 0";
    a.host.replaceChildren(lab);
    a.label = lab;
    fitLabel(lab, lay);                          // réduit les textes « ajuster » une fois dans la page
    a.paper.classList.toggle("is-clear", lay.canvas.bg === "transparent");
    a.paper.style.width = lay.canvas.w * zoom + "px";
    a.paper.style.height = lay.canvas.h * zoom + "px";
  }
  const renderActive = () => { renderLabelOf(ai); scheduleNav(); };
  const renderOthers = () => { members.forEach((_, i) => { if (i !== ai) renderLabelOf(i); }); renderWorldNames(); };
  const paperOf = () => abs[ai].paper;
  const toMM = (e) => { const r = paperOf().getBoundingClientRect(); return { x: (e.clientX - r.left) / zoom, y: (e.clientY - r.top) / zoom }; };

  /* ── Calque de sélection du plan actif ── */
  let hover = null, marquee = null, drawRect = null, snapLinesShown = [];
  function renderOverlay() {
    const ov = abs[ai]?.ov; if (!ov) return;
    let html = "";
    const z = zoom;
    if (opts.margins) html += `<div class="lx-margin" style="left:${z}px;top:${z}px;right:${z}px;bottom:${z}px"></div>`;
    if (!opts.preview) {
      const hb = hover && !sel.includes(hover) ? byId(hover) : null;
      if (hb) html += `<div class="lx-hover" style="left:${hb.x * z}px;top:${hb.y * z}px;width:${hb.w * z}px;height:${hb.h * z}px"></div>`;
      const bl = selected();
      for (const b of bl) {
        const one = bl.length === 1 && !b.locked;
        html += `<div class="lx-selbox${b.locked ? " is-locked" : ""}" style="left:${b.x * z}px;top:${b.y * z}px;width:${b.w * z}px;height:${b.h * z}px">`
          + (one ? ["nw", "n", "ne", "e", "se", "s", "sw", "w"].map((d) => {
            const px = d.includes("w") ? 0 : d.includes("e") ? 100 : 50, py = d.includes("n") ? 0 : d.includes("s") ? 100 : 50;
            return `<span class="lx-hdl" data-hdl="${d}" style="left:${px}%;top:${py}%"></span>`;
          }).join("") : "")
          + (bl.length === 1 ? `<span class="lx-size">${fmtMM(b.w)} × ${fmtMM(b.h)} mm</span>` : "")
          + "</div>";
      }
      if (bl.length > 1) { const bb = bounds(bl); html += `<div class="lx-selbox is-group" style="left:${bb.x * z}px;top:${bb.y * z}px;width:${bb.w * z}px;height:${bb.h * z}px"></div>`; }
    }
    for (const g of snapLinesShown) html += g.axis === "x" ? `<div class="lx-snap lx-snap--x" style="left:${g.at * z}px"></div>` : `<div class="lx-snap lx-snap--y" style="top:${g.at * z}px"></div>`;
    if (marquee) html += `<div class="lx-marq" style="left:${marquee.x * z}px;top:${marquee.y * z}px;width:${marquee.w * z}px;height:${marquee.h * z}px"></div>`;
    if (drawRect) html += `<div class="lx-draw" style="left:${drawRect.x * z}px;top:${drawRect.y * z}px;width:${drawRect.w * z}px;height:${drawRect.h * z}px"></div>`;
    ov.innerHTML = html;
    renderRulers();
    renderStatusSel();
  }
  function bounds(blocks) {
    if (!blocks.length) return null;
    const x = Math.min(...blocks.map((b) => b.x)), y = Math.min(...blocks.map((b) => b.y));
    const x2 = Math.max(...blocks.map((b) => b.x + b.w)), y2 = Math.max(...blocks.map((b) => b.y + b.h));
    return { x, y, w: x2 - x, h: y2 - y };
  }

  /* ── Repères (enregistrés dans le modèle, ignorés à l'impression) ── */
  function renderGuides(ghost) {
    if (!guideLayer) return;
    const a = abs[ai], g = L().guides;
    let html = "";
    if (opts.guidesOn && !opts.preview) {
      g.x.forEach((v, i) => { html += `<div class="lx-guide lx-guide--x" data-guide="x" data-gi="${i}" style="left:${a.x + v * zoom}px"><span class="lx-guide__v">${fmtMM(v)}</span></div>`; });
      g.y.forEach((v, i) => { html += `<div class="lx-guide lx-guide--y" data-guide="y" data-gi="${i}" style="top:${a.y + v * zoom}px"><span class="lx-guide__v">${fmtMM(v)}</span></div>`; });
    }
    if (ghost) html += ghost.axis === "x"
      ? `<div class="lx-guide lx-guide--x is-ghost" style="left:${a.x + ghost.at * zoom}px"><span class="lx-guide__v">${fmtMM(ghost.at)}</span></div>`
      : `<div class="lx-guide lx-guide--y is-ghost" style="top:${a.y + ghost.at * zoom}px"><span class="lx-guide__v">${fmtMM(ghost.at)}</span></div>`;
    guideLayer.innerHTML = html;
    guideLayer.style.pointerEvents = "none";
  }

  /* ── Règles (graduées en mm depuis le coin du plan actif) ── */
  const rh = $("[data-lx-rh-in]"), rv = $("[data-lx-rv-in]");
  let cursorMM = null;
  function renderRulers() {
    $("[data-lx-stage]").style.gridTemplateColumns = opts.rulers ? "" : "0 minmax(0, 1fr)";
    $("[data-lx-stage]").style.gridTemplateRows = opts.rulers ? "" : "0 minmax(0, 1fr)";
    if (!opts.rulers || !abs[ai]) { rh.innerHTML = rv.innerHTML = ""; return; }
    const ox = abs[ai].x - ws.scrollLeft, oy = abs[ai].y - ws.scrollTop;
    const W = ws.clientWidth, H = ws.clientHeight;
    const step = zoom >= 8 ? 1 : zoom >= 4 ? 2 : zoom >= 2 ? 5 : 10;
    const every = zoom >= 12 ? 5 : zoom >= 4 ? 10 : 20;
    const ticks = (from, to, o, horiz) => {
      let s = "";
      for (let i = Math.ceil(from / step) * step; i <= to; i += step) {
        const p = o + i * zoom, size = i % 10 === 0 ? 9 : i % 5 === 0 ? 6 : 3;
        s += horiz ? `<i style="left:${p}px;height:${size}px"></i>` : `<i style="top:${p}px;width:${size}px"></i>`;
        if (i % every === 0) s += horiz ? `<b style="left:${p + 2}px">${i}</b>` : `<b style="top:${p + 2}px">${i}</b>`;
      }
      return s;
    };
    const bb = bounds(selected());
    let h = ticks(-ox / zoom, (W - ox) / zoom, ox, true), v = ticks(-oy / zoom, (H - oy) / zoom, oy, false);
    if (bb) { h += `<span class="lx-ruler__sel" style="left:${ox + bb.x * zoom}px;width:${bb.w * zoom}px"></span>`; v += `<span class="lx-ruler__sel" style="top:${oy + bb.y * zoom}px;height:${bb.h * zoom}px"></span>`; }
    if (cursorMM) { h += `<span class="lx-ruler__cur" style="left:${ox + cursorMM.x * zoom}px"></span>`; v += `<span class="lx-ruler__cur" style="top:${oy + cursorMM.y * zoom}px"></span>`; }
    rh.innerHTML = h; rv.innerHTML = v;
  }
  ws.addEventListener("scroll", renderRulers, { passive: true });

  function renderAll() {
    renderWorld();
    renderTools();
    renderOpts();
    renderProps();
    renderLayers();
    renderStatus();
    renderTabs();
    scheduleNav();
  }

  /* ═════════ Aimantation : grille, bords, centres, autres blocs, repères ═════════ */
  function snapTargets(exclude) {
    const { w, h } = L().canvas;
    const xs = [0, w / 2, w], ys = [0, h / 2, h];
    if (opts.margins) { xs.push(1, w - 1); ys.push(1, h - 1); }
    if (opts.guidesOn) { xs.push(...L().guides.x); ys.push(...L().guides.y); }
    for (const b of L().blocks) {
      if (exclude.has(b.id) || b.hidden) continue;
      xs.push(b.x, b.x + b.w / 2, b.x + b.w);
      ys.push(b.y, b.y + b.h / 2, b.y + b.h);
    }
    return { xs, ys };
  }
  function nearest(edges, lines) {
    let best = null;
    const tol = SNAP_PX / zoom;
    for (const e of edges) for (const l of lines) {
      const d = l - e;
      if (Math.abs(d) <= tol && (!best || Math.abs(d) < Math.abs(best.d))) best = { d, at: l };
    }
    return best;
  }
  const gridSnap = (v) => (opts.snap ? Math.round(v / GRID) * GRID : r2(v));
  function snapPoint(p, exclude = new Set(), free = false) {
    if (free) return { x: r2(p.x), y: r2(p.y), lines: [] };
    const t = snapTargets(exclude), lines = [];
    let { x, y } = p;
    const sx = opts.smart ? nearest([x], t.xs) : null, sy = opts.smart ? nearest([y], t.ys) : null;
    if (sx) { x += sx.d; lines.push({ axis: "x", at: sx.at }); } else x = gridSnap(x);
    if (sy) { y += sy.d; lines.push({ axis: "y", at: sy.at }); } else y = gridSnap(y);
    return { x: r2(x), y: r2(y), lines };
  }

  /* ═════════ Modifications ═════════ */
  const linked = () => family && opts.linkAll;
  // Règle un réglage de style/contenu : sur la sélection, et sur les blocs liés des autres largeurs.
  function setProp(blocks, key, value, { commit: c = false, label } = {}) {
    let spread = false;
    for (const b of blocks) {
      if (value === undefined) delete b[key]; else b[key] = value;
      if (linked() && !GEOM.has(key)) members.forEach((m, i) => {
        if (i === ai) return;
        const t = twin(b, m);
        if (t) { if (value === undefined) delete t[key]; else t[key] = value; spread = true; }
      });
    }
    renderActive(); renderOverlay();
    if (spread) renderOthers();
    if (key === "name" || key === "field" || key === "custom_text") renderLayers();
    if (c) commit(label || `${blocks.length > 1 ? blocks.length + " blocs" : blockName(blocks[0])} · ${KEY_LABEL[key] || key}`);
  }
  const KEY_LABEL = { font_size: "taille", font_weight: "graisse", font_family: "police", color: "couleur", bg: "fond", align: "alignement",
    field: "champ", custom_text: "texte", fit: "ajustement", border_radius: "arrondi", opacity: "opacité", line_clamp: "lignes", fallback: "repli",
    hide_empty: "masquer si vide", only_cats: "catégories", shape: "forme", thickness: "épaisseur", body: "corps" };

  function addBlock(type, rect, extra = {}, label) {
    const def = TYPES[type];
    const { w: W, h: H } = L().canvas;
    const b = { id: newId(), type, ...clone(def.defaults), ...extra };
    if (rect && rect.w > 0.8 && rect.h > 0.4) Object.assign(b, { x: rect.x, y: rect.y, w: rect.w, h: rect.h });
    else {
      b.w = Math.min(b.w, W); b.h = Math.min(b.h, H);
      const cx = rect ? rect.x - b.w / 2 : (W - b.w) / 2, cy = rect ? rect.y - b.h / 2 : (H - b.h) / 2;
      b.x = gridSnap(Math.max(0, Math.min(W - b.w, cx))); b.y = gridSnap(Math.max(0, Math.min(H - b.h, cy)));
    }
    if (type === "separator" && rect && rect.h > rect.w) { b.direction = "vertical"; }
    if (linked()) {
      b.link = b.id;
      members.forEach((m, i) => {
        if (i === ai) return;
        const rx = m.layout.canvas.w / W, ry = m.layout.canvas.h / H;
        const c = { ...clone(b), id: newId() };
        const wide = b.w > W * 0.35;
        c.w = r2(wide ? b.w * rx : b.w); c.h = r2(b.h * ry);
        c.x = r2(Math.max(0, Math.min(m.layout.canvas.w - c.w, b.x * rx))); c.y = r2(Math.max(0, Math.min(m.layout.canvas.h - c.h, b.y * ry)));
        m.layout.blocks.push(c);
      });
    }
    L().blocks.push(b);
    sel = [b.id];
    renderActive(); if (linked()) renderOthers();
    renderOverlay(); renderLayers(); renderProps(); renderOpts();
    commit(label || `Ajouter · ${blockName(b)}`);
    return b;
  }
  function removeSelected() {
    const bl = selected(); if (!bl.length) return;
    const ids = new Set(sel);
    if (linked()) members.forEach((m, i) => { if (i !== ai) m.layout.blocks = m.layout.blocks.filter((x) => !bl.some((b) => b.link && x.link === b.link)); });
    L().blocks = L().blocks.filter((b) => !ids.has(b.id));
    sel = [];
    renderAll();
    commit(bl.length > 1 ? `Supprimer · ${bl.length} blocs` : `Supprimer · ${blockName(bl[0])}`);
    toast(bl.length > 1 ? `${bl.length} éléments supprimés${linked() ? " (toutes les largeurs)" : ""}` : `« ${blockName(bl[0])} » supprimé${linked() && bl[0].link ? " dans toutes les largeurs" : ""}`, true);
  }
  function duplicateSelected(offset = 1) {
    const copies = selected().map((b) => { const c = { ...clone(b), id: newId(), x: r2(b.x + offset), y: r2(b.y + offset) }; delete c.link; if (b.name) c.name = b.name + " (copie)"; return c; });
    if (!copies.length) return;
    L().blocks.push(...copies);
    sel = copies.map((b) => b.id);
    renderActive(); renderOverlay(); renderLayers(); renderProps();
    commit(`Dupliquer · ${copies.length} bloc${copies.length > 1 ? "s" : ""}`);
  }
  let clipboard = null;
  function copySel(cut) {
    if (!sel.length) return;
    clipboard = clone(selected());
    if (cut) removeSelected(); else toast(`${clipboard.length} élément${clipboard.length > 1 ? "s" : ""} copié${clipboard.length > 1 ? "s" : ""}`);
  }
  function paste() {
    if (!clipboard?.length) return;
    const copies = clipboard.map((b) => { const c = { ...clone(b), id: newId(), x: r2(b.x + 1), y: r2(b.y + 1) }; delete c.link; return c; });
    clipboard = copies.map(clone);
    L().blocks.push(...copies); sel = copies.map((b) => b.id);
    renderActive(); renderOverlay(); renderLayers(); renderProps();
    commit("Coller");
  }
  let nudgeT = null;
  function nudge(dx, dy) {
    const bl = selected().filter((b) => !b.locked); if (!bl.length) return;
    bl.forEach((b) => { b.x = r2(b.x + dx); b.y = r2(b.y + dy); });
    renderActive(); renderOverlay(); renderOpts(); refreshGeomInputs();
    clearTimeout(nudgeT); nudgeT = setTimeout(() => commit("Déplacer au clavier"), 400);
  }
  function setOrder(dir) {
    const ids = new Set(sel); if (!ids.size) return;
    const bl = L().blocks;
    if (dir === "front") L().blocks = [...bl.filter((b) => !ids.has(b.id)), ...bl.filter((b) => ids.has(b.id))];
    else if (dir === "back") L().blocks = [...bl.filter((b) => ids.has(b.id)), ...bl.filter((b) => !ids.has(b.id))];
    else {
      const arr = [...bl], step = dir === "up" ? 1 : -1;
      const order = step > 0 ? [...arr.keys()].reverse() : [...arr.keys()];
      for (const i of order) if (ids.has(arr[i].id)) { const j = i + step; if (j >= 0 && j < arr.length && !ids.has(arr[j].id)) [arr[i], arr[j]] = [arr[j], arr[i]]; }
      L().blocks = arr;
    }
    renderActive(); renderLayers();
    commit({ front: "Premier plan", back: "Arrière-plan", up: "Avancer", down: "Reculer" }[dir]);
  }
  function align(how) {
    const bl = selected().filter((b) => !b.locked); if (!bl.length) return;
    const ref = bl.length > 1 ? bounds(bl) : { x: 0, y: 0, w: L().canvas.w, h: L().canvas.h };
    if (how === "hdist" || how === "vdist") {
      if (bl.length < 3) return toast("Il faut au moins 3 éléments pour répartir");
      const hz = how === "hdist", s = [...bl].sort((a, b) => (hz ? a.x - b.x : a.y - b.y));
      const total = s.reduce((t, b) => t + (hz ? b.w : b.h), 0);
      const gap = ((hz ? ref.w : ref.h) - total) / (s.length - 1);
      let p = hz ? ref.x : ref.y;
      s.forEach((b) => { if (hz) b.x = r2(p); else b.y = r2(p); p += (hz ? b.w : b.h) + gap; });
    } else for (const b of bl) {
      if (how === "left") b.x = ref.x;
      if (how === "right") b.x = r2(ref.x + ref.w - b.w);
      if (how === "hcenter") b.x = r2(ref.x + (ref.w - b.w) / 2);
      if (how === "top") b.y = ref.y;
      if (how === "bottom") b.y = r2(ref.y + ref.h - b.h);
      if (how === "vcenter") b.y = r2(ref.y + (ref.h - b.h) / 2);
    }
    renderActive(); renderOverlay(); refreshGeomInputs();
    commit("Aligner · " + ({ left: "gauche", right: "droite", hcenter: "centre", top: "haut", bottom: "bas", vcenter: "milieu", hdist: "répartir", vdist: "répartir" }[how]));
  }
  function toggleFlag(flag) {
    const bl = selected(); if (!bl.length) return;
    const on = !bl.every((b) => b[flag]);
    bl.forEach((b) => { if (on) b[flag] = true; else delete b[flag]; });
    renderActive(); renderOverlay(); renderLayers(); renderProps();
    commit(`${flag === "locked" ? (on ? "Verrouiller" : "Déverrouiller") : (on ? "Masquer" : "Afficher")} · ${bl.length > 1 ? bl.length + " blocs" : blockName(bl[0])}`);
  }
  function applyLayout(next, message) {
    members[ai].layout = normalize(clone(next));
    sel = [];
    fitZoom(); renderAll(); commit(message || "Appliquer un modèle");
    toast(message || "Modèle appliqué", true);
  }
  // Pipette : style du bloc cliqué → sélection
  function pipette(src) {
    const bl = selected().filter((b) => b.id !== src.id);
    if (!bl.length) return toast("Sélectionne d'abord les blocs à modifier, puis clique le bloc modèle");
    // On ne copie que les réglages que le type de bloc visé connaît (une forme n'a pas de police).
    bl.forEach((b) => {
      const known = new Set([...Object.keys(TYPES[b.type]?.defaults || {}), "opacity", "border", "border_color", "border_width"]);
      STYLE_COPY.forEach((k) => { if (src[k] !== undefined && known.has(k)) b[k] = clone(src[k]); });
    });
    renderActive(); renderOverlay(); renderProps();
    commit(`Pipette · style de « ${blockName(src)} »`);
    toast(`Style de « ${blockName(src)} » appliqué à ${bl.length} bloc${bl.length > 1 ? "s" : ""}`, true);
  }

  /* ═════════ Pointeur sur l'espace de travail ═════════ */
  let gesture = null, spaceDown = false;
  const hitBlock = (e) => e.target.closest(".lx-ab.is-on .lbl-b")?.dataset.id;
  ws.addEventListener("pointerdown", (e) => {
    if (e.button === 2) return;
    if (e.target.closest(".lx-inline")) return;
    ws.focus({ preventScroll: true });
    closeMenus();
    // Main (outil, Espace, ou bouton du milieu)
    if (tool === "hand" || spaceDown || e.button === 1) {
      gesture = { kind: "pan", sx: e.clientX, sy: e.clientY, l: ws.scrollLeft, t: ws.scrollTop };
      ws.classList.add("is-panning");
    } else if (e.target.closest("[data-guide]")) {
      const g = e.target.closest("[data-guide]");
      gesture = { kind: "guide", axis: g.dataset.guide, gi: Number(g.dataset.gi) };
    } else {
      // Clic sur un autre plan de travail : il devient actif
      const ab = e.target.closest(".lx-ab");
      if (ab && Number(ab.dataset.ab) !== ai) {
        const id = e.target.closest(".lbl-b")?.dataset.id;
        activate(Number(ab.dataset.ab), id ? [id] : []);
        return;
      }
      const p = toMM(e);
      if (tool === "zoom") { zoomAt(e.altKey ? -1 : 1, e); return; }
      if (tool === "pipette") { const id = hitBlock(e); if (id) pipette(byId(id)); return; }
      if (TOOL[tool]?.type) {
        const s = snapPoint(p);
        gesture = { kind: "draw", start: s };
        drawRect = { x: s.x, y: s.y, w: 0, h: 0 };
      } else {
        const hdl = e.target.closest("[data-hdl]");
        const id = hitBlock(e);
        if (hdl) {
          const b = selected()[0];
          gesture = { kind: "resize", dir: hdl.dataset.hdl, start: p, orig: { ...b }, id: b.id };
        } else if (id) {
          if (e.shiftKey) { toggleSel(id); if (!sel.includes(id)) return; }
          else if (!sel.includes(id)) select([id]);
          const movable = selected().filter((b) => !b.locked);
          if (e.altKey && movable.length) {           // Alt + glisser : duplique puis déplace
            duplicateSelected(0);
          }
          gesture = { kind: "move", start: p, orig: selected().filter((b) => !b.locked).map((b) => ({ id: b.id, x: b.x, y: b.y })), clickId: id, shift: e.shiftKey };
        } else {
          if (!e.shiftKey && sel.length) select([]);
          gesture = { kind: "marquee", start: p, base: e.shiftKey ? [...sel] : [] };
        }
      }
    }
    gesture.moved = false;
    ws.setPointerCapture(e.pointerId);
    e.preventDefault();
  });
  ws.addEventListener("pointermove", (e) => {
    const onPaper = !!abs[ai];
    if (onPaper) { cursorMM = toMM(e); $('[data-st="cursor"]').textContent = `X ${fmtMM(r2(cursorMM.x))} · Y ${fmtMM(r2(cursorMM.y))} mm`; }
    if (!gesture) {
      const id = tool === "select" ? hitBlock(e) || null : null;
      if (id !== hover) { hover = id; renderOverlay(); } else renderRulers();
      return;
    }
    const p = toMM(e);
    if (gesture.kind === "pan") { ws.scrollLeft = gesture.l - (e.clientX - gesture.sx); ws.scrollTop = gesture.t - (e.clientY - gesture.sy); return; }
    if (gesture.kind === "guide") {
      const v = gesture.axis === "x" ? p.x : p.y;
      L().guides[gesture.axis][gesture.gi] = opts.snap ? Math.round(v / GRID) * GRID : r2(v);
      gesture.moved = true;
      gesture.out = gesture.axis === "x" ? e.clientX < ws.getBoundingClientRect().left : e.clientY < ws.getBoundingClientRect().top;
      renderGuides();
      return;
    }
    let dx = p.x - gesture.start.x, dy = p.y - gesture.start.y;
    if (!gesture.moved && Math.hypot(dx, dy) * zoom < 3) return;
    gesture.moved = true;
    if (gesture.kind === "move") moveTo(dx, dy, e.ctrlKey, e.shiftKey);
    else if (gesture.kind === "resize") resizeTo(dx, dy, e.shiftKey, e.ctrlKey);
    else if (gesture.kind === "marquee") marqueeTo(p);
    else if (gesture.kind === "draw") {
      const s = snapPoint(p, new Set(), e.ctrlKey);
      let x2 = s.x, y2 = s.y;
      if (e.shiftKey) { const d = Math.max(Math.abs(x2 - gesture.start.x), Math.abs(y2 - gesture.start.y)); x2 = gesture.start.x + Math.sign(x2 - gesture.start.x || 1) * d; y2 = gesture.start.y + Math.sign(y2 - gesture.start.y || 1) * d; }
      drawRect = { x: Math.min(gesture.start.x, x2), y: Math.min(gesture.start.y, y2), w: Math.abs(x2 - gesture.start.x), h: Math.abs(y2 - gesture.start.y) };
      snapLinesShown = s.lines;
      renderOverlay();
    }
  });
  ws.addEventListener("pointerleave", () => { cursorMM = null; hover = null; $('[data-st="cursor"]').textContent = "—"; if (!gesture) renderOverlay(); });
  function endGesture() {
    if (!gesture) return;
    const g = gesture; gesture = null;
    ws.classList.remove("is-panning");
    snapLinesShown = [];
    if (g.kind === "pan") return;
    if (g.kind === "guide") {
      if (g.out) { L().guides[g.axis].splice(g.gi, 1); renderGuides(); commit("Supprimer un repère"); }
      else if (g.moved) commit("Déplacer un repère");
      return;
    }
    if (g.kind === "draw") {
      const r = drawRect; drawRect = null;
      const t = TOOL[tool];
      const extra = { ...(t.extra || {}) };
      if (tool === "text") Object.assign(extra, { field: "custom", custom_text: "Texte", fit: true, line_clamp: 1, font_size: 3 });
      if (tool === "field") Object.assign(extra, fieldBlock(opts.lastField));
      const b = addBlock(t.type, g.moved ? r : { x: g.start.x, y: g.start.y, w: 0, h: 0 }, extra);
      if (tool === "text") setTimeout(() => inlineEdit(b), 30);
      if (!opts.stickyTool) setTool("select");
      return;
    }
    if (g.kind === "marquee") { marquee = null; renderOverlay(); renderLayers(); renderProps(); renderOpts(); return; }
    if (!g.moved) {
      if (g.kind === "move" && !g.shift && sel.length > 1) select([g.clickId]);
      return;
    }
    renderActive(); renderOverlay(); renderProps(); renderOpts();
    const bl = selected();
    commit(g.kind === "resize" ? `Redimensionner · ${blockName(bl[0])}` : `Déplacer · ${bl.length > 1 ? bl.length + " blocs" : blockName(bl[0])}`);
  }
  ws.addEventListener("pointerup", endGesture);
  ws.addEventListener("pointercancel", endGesture);
  ws.addEventListener("dblclick", (e) => {
    const id = hitBlock(e); if (!id) return;
    const b = byId(id);
    if ((b.type === "text" || b.type === "badge") && b.field === "custom") inlineEdit(b);
    else if (b.type === "text" || b.type === "badge" || b.type === "barcode") $("[data-lx-opts] [data-o='field']")?.focus();
  });

  function moveTo(dx, dy, free, axisLock) {
    const items = gesture.orig.map((o) => ({ o, b: byId(o.id) })).filter((x) => x.b);
    if (!items.length) return;
    if (axisLock) { if (Math.abs(dx) > Math.abs(dy)) dy = 0; else dx = 0; }
    const bb = bounds(gesture.orig.map((o) => ({ ...byId(o.id), x: o.x, y: o.y })));
    let nx = bb.x + dx, ny = bb.y + dy;
    const lines = [];
    if (!free) {
      const t = snapTargets(new Set(gesture.orig.map((o) => o.id)));
      const sx = opts.smart ? nearest([nx, nx + bb.w / 2, nx + bb.w], t.xs) : null;
      const sy = opts.smart ? nearest([ny, ny + bb.h / 2, ny + bb.h], t.ys) : null;
      if (sx) { nx += sx.d; lines.push({ axis: "x", at: sx.at }); } else nx = gridSnap(nx);
      if (sy) { ny += sy.d; lines.push({ axis: "y", at: sy.at }); } else ny = gridSnap(ny);
    }
    const ddx = nx - bb.x, ddy = ny - bb.y;
    for (const { o, b } of items) { b.x = r2(o.x + ddx); b.y = r2(o.y + ddy); }
    for (const { b } of items) {
      const el = abs[ai].label.querySelector(`.lbl-b[data-id="${CSS.escape(b.id)}"]`);
      if (el) { el.style.left = b.x + "mm"; el.style.top = b.y + "mm"; }
    }
    snapLinesShown = lines;
    renderOverlay(); refreshGeomInputs();
  }
  function resizeTo(dx, dy, keepRatio, free) {
    const o = gesture.orig, b = byId(gesture.id), d = gesture.dir;
    let x = o.x, y = o.y, x2 = o.x + o.w, y2 = o.y + o.h;
    if (d.includes("w")) x = o.x + dx;
    if (d.includes("e")) x2 = o.x + o.w + dx;
    if (d.includes("n")) y = o.y + dy;
    if (d.includes("s")) y2 = o.y + o.h + dy;
    const lines = [];
    if (!free) {
      const t = snapTargets(new Set([b.id]));
      const fix = (v, axis, list) => { const s = opts.smart ? nearest([v], list) : null; if (s) { lines.push({ axis, at: s.at }); return v + s.d; } return gridSnap(v); };
      if (d.includes("w")) x = fix(x, "x", t.xs);
      if (d.includes("e")) x2 = fix(x2, "x", t.xs);
      if (d.includes("n")) y = fix(y, "y", t.ys);
      if (d.includes("s")) y2 = fix(y2, "y", t.ys);
    }
    if (x2 - x < MIN) { if (d.includes("w")) x = x2 - MIN; else x2 = x + MIN; }
    if (y2 - y < MIN) { if (d.includes("n")) y = y2 - MIN; else y2 = y + MIN; }
    if (keepRatio && d.length === 2) { const h = (x2 - x) / (o.w / o.h); if (d.includes("n")) y = y2 - h; else y2 = y + h; }
    Object.assign(b, { x: r2(x), y: r2(y), w: r2(x2 - x), h: r2(y2 - y) });
    snapLinesShown = lines;
    renderActive(); renderOverlay(); refreshGeomInputs();
  }
  function marqueeTo(p) {
    const s = gesture.start;
    marquee = { x: Math.min(s.x, p.x), y: Math.min(s.y, p.y), w: Math.abs(p.x - s.x), h: Math.abs(p.y - s.y) };
    const inside = L().blocks.filter((b) => !b.hidden && !b.locked && b.x < marquee.x + marquee.w && b.x + b.w > marquee.x
      && b.y < marquee.y + marquee.h && b.y + b.h > marquee.y).map((b) => b.id);
    sel = [...new Set([...gesture.base, ...inside])];
    renderOverlay();
  }

  /* ── Sélection, plan actif, outil ── */
  function select(ids, { add = false } = {}) {
    sel = add ? [...sel.filter((i) => !ids.includes(i)), ...ids] : ids;
    renderOverlay(); renderLayers(); renderProps(); renderOpts();
  }
  function toggleSel(id) { sel = sel.includes(id) ? sel.filter((i) => i !== id) : [...sel, id]; renderOverlay(); renderLayers(); renderProps(); renderOpts(); }
  function activate(i, ids = []) {
    if (i === ai) return select(ids);
    ai = i; sel = ids.filter((id) => byId(id));
    nameInput.value = members[ai].name;
    renderAll(); scheduleCheck();
  }
  function setTool(k) {
    tool = k;
    ws.classList.toggle("is-pan", k === "hand");
    ws.style.cursor = k === "zoom" ? "zoom-in" : TOOL[k]?.type ? "crosshair" : k === "pipette" ? "copy" : "";
    renderTools(); renderOpts();
  }

  /* ── Repères tirés depuis les règles ── */
  function rulerDrag(axis) {
    return (e) => {
      if (e.button !== 0 || !abs[ai]) return;
      e.preventDefault();
      const move = (ev) => {
        const p = toMM(ev);
        const v = axis === "x" ? p.x : p.y;
        const at = opts.snap ? Math.round(v / GRID) * GRID : r2(v);
        const r = ws.getBoundingClientRect();
        const inside = axis === "x" ? ev.clientX > r.left : ev.clientY > r.top;
        renderGuides(inside ? { axis, at } : null);
        move.last = inside ? at : null;
      };
      const up = () => {
        window.removeEventListener("pointermove", move); window.removeEventListener("pointerup", up);
        if (move.last != null) { L().guides[axis].push(move.last); commit(`Repère ${axis === "x" ? "vertical" : "horizontal"} · ${fmtMM(move.last)} mm`); }
        renderGuides();
      };
      window.addEventListener("pointermove", move); window.addEventListener("pointerup", up);
    };
  }
  $("[data-lx-rh]").addEventListener("pointerdown", rulerDrag("y"));
  $("[data-lx-rv]").addEventListener("pointerdown", rulerDrag("x"));

  /* ── Édition directe d'un texte libre ── */
  function inlineEdit(b) {
    if (!b || b.field !== "custom") return;
    sel = [b.id]; renderOverlay();
    const ta = document.createElement("input");
    ta.className = "lx-inline";
    ta.value = b.custom_text || "";
    const a = abs[ai];
    Object.assign(ta.style, { left: a.x + b.x * zoom + "px", top: a.y + b.y * zoom + "px", width: Math.max(60, b.w * zoom) + "px", height: b.h * zoom + "px",
      fontSize: Math.max(11, (b.font_size || 2.5) * zoom) + "px", fontWeight: b.font_weight || "400", textAlign: b.align || "left" });
    world.appendChild(ta);
    ta.focus(); ta.select();
    let finished = false;
    const done = (ok) => {
      if (finished) return;
      finished = true;                       // Entrée retire le champ, ce qui déclenche aussi « blur »
      ta.remove();
      if (ok && ta.value !== b.custom_text) setProp([b], "custom_text", ta.value, { commit: true, label: `Texte · « ${ta.value.slice(0, 20)} »` });
    };
    ta.addEventListener("keydown", (e) => { e.stopPropagation(); if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); });
    ta.addEventListener("blur", () => done(true));
  }

  /* ═════════ Zoom ═════════ */
  function setZoom(z, anchor) {
    const old = zoom;
    zoom = Math.max(ZOOMS[0], Math.min(ZOOMS[ZOOMS.length - 1], z));
    let mm = null;
    if (anchor) mm = toMM(anchor);
    renderWorld();
    if (anchor && mm) {
      const r = ws.getBoundingClientRect();
      ws.scrollLeft = abs[ai].x + mm.x * zoom - (anchor.clientX - r.left);
      ws.scrollTop = abs[ai].y + mm.y * zoom - (anchor.clientY - r.top);
    }
    renderStatus();
    if (old !== zoom) renderRulers();
  }
  const stepZoom = (dir) => { const i = ZOOMS.indexOf(ZOOMS.reduce((a, c) => (Math.abs(c - zoom) < Math.abs(a - zoom) ? c : a))); return ZOOMS[Math.max(0, Math.min(ZOOMS.length - 1, i + dir))]; };
  const zoomAt = (dir, e) => setZoom(stepZoom(dir), e);
  function fitZoom(all = false) {
    const r = ws.getBoundingClientRect();
    if (!r.width) return;
    const lay = L().canvas;
    let z;
    if (all && family) {
      const maxW = Math.max(...members.map((m) => m.layout.canvas.w)), sumH = members.reduce((s, m) => s + m.layout.canvas.h, 0);
      z = Math.min((r.width - 2 * PAD) / maxW, (r.height - 40 - AB_GAP * (members.length - 1)) / sumH);
    } else z = Math.min((r.width - 2 * PAD - (opts.nav ? 300 : 0)) / lay.w, (r.height - 2 * PAD) / lay.h);
    // Vue d'ensemble : zoom exact (au quart près) ; sinon le palier juste en dessous
    zoom = all ? Math.max(ZOOMS[0], Math.floor(z * 4) / 4) : (ZOOMS.filter((v) => v <= z).pop() || ZOOMS[0]);
    renderWorld();
    const a = abs[ai];
    if (!all) { ws.scrollLeft = a.x - (r.width - lay.w * zoom) / 2; ws.scrollTop = a.y - (r.height - lay.h * zoom) / 2; }
    else { ws.scrollTop = Math.max(0, abs[0].y - 34); ws.scrollLeft = Math.max(0, abs[0].x - (r.width - Math.max(...members.map((m) => m.layout.canvas.w)) * zoom) / 2); }
    renderStatus();
  }
  ws.addEventListener("wheel", (e) => {
    if (!e.ctrlKey && !e.metaKey) return;
    e.preventDefault();
    zoomAt(e.deltaY < 0 ? 1 : -1, e);
  }, { passive: false });

  /* ═════════ Boîte à outils ═════════ */
  const toolsEl = $("[data-lx-tools]");
  function renderTools() {
    toolsEl.innerHTML = TOOLS.map((t) => (t === "-" ? "<hr>" : `<button type="button" class="lx-tool${tool === t.k ? " is-on" : ""}" data-tool="${t.k}" data-tip="${esc(t.name)}" data-key="${esc(t.key)}" aria-label="${esc(t.name)}">${svg(t.ico)}<span class="lx-tool__k">${esc(t.key)}</span></button>`)).join("");
  }
  toolsEl.addEventListener("click", (e) => { const b = e.target.closest("[data-tool]"); if (b) setTool(b.dataset.tool); });
  // Info-bulles (outils et boutons à icône)
  let tipEl = null;
  root.addEventListener("pointerover", (e) => {
    const t = e.target.closest("[data-tip]");
    tipEl?.remove(); tipEl = null;
    if (!t) return;
    tipEl = document.createElement("div");
    tipEl.className = "lx-tip";
    tipEl.innerHTML = esc(t.dataset.tip) + (t.dataset.key ? `<kbd>${esc(t.dataset.key)}</kbd>` : "");
    document.body.appendChild(tipEl);
    const r = t.getBoundingClientRect();
    const right = r.right + 8 + tipEl.offsetWidth < innerWidth;
    tipEl.style.left = (t.closest(".lx-tools") && right ? r.right + 8 : Math.min(innerWidth - tipEl.offsetWidth - 6, r.left)) + "px";
    tipEl.style.top = (t.closest(".lx-tools") ? r.top + r.height / 2 - tipEl.offsetHeight / 2 : r.bottom + 6) + "px";
  });
  root.addEventListener("pointerdown", () => { tipEl?.remove(); tipEl = null; }, true);

  /* ═════════ Barre d'options ═════════ */
  const optsEl = $("[data-lx-opts]");
  const ALIGN_ICONS = {
    left: '<path d="M4 3v18M8 7h12M8 15h7"/>', hcenter: '<path d="M12 3v18M6 7h12M8 15h8"/>', right: '<path d="M20 3v18M4 7h12M9 15h7"/>',
    top: '<path d="M3 4h18M7 8v12M15 8v7"/>', vcenter: '<path d="M3 12h18M7 6v12M15 8v8"/>', bottom: '<path d="M3 20h18M7 4v12M15 9v7"/>',
    hdist: '<path d="M3 4v16M21 4v16M9 8h6v8H9z"/>', vdist: '<path d="M4 3h16M4 21h16M8 9h8v6H8z"/>',
  };
  const ALIGN_TIPS = { left: "Aligner à gauche", hcenter: "Centrer horizontalement", right: "Aligner à droite", top: "Aligner en haut",
    vcenter: "Centrer verticalement", bottom: "Aligner en bas", hdist: "Répartir horizontalement", vdist: "Répartir verticalement" };
  const alignGroup = (keys) => `<span class="lx-seg lx-seg--icons">${keys.map((k) => `<button type="button" data-align="${k}" data-tip="${ALIGN_TIPS[k]}">${svg(ALIGN_ICONS[k])}</button>`).join("")}</span>`;
  const num = (k, label, v, step = 0.5, w) => `<span class="lx-o"><span class="lx-o__l">${label}</span><span class="lx-num"><input class="lx-in lx-in--num" ${w ? `style="width:${w}px"` : ""} type="number" step="${step}" data-o="${k}" value="${v == null ? "" : r2(v)}"><i>mm</i></span></span>`;
  const colorBtn = (k, v, tip) => `<span class="lx-color${v === "category_color" ? " is-cat" : ""}" style="--c:${v && v !== "category_color" && v !== "transparent" ? v : "#fff"}" data-tip="${tip}"><input type="color" data-o="${k}" value="${/^#[0-9a-f]{6}$/i.test(v || "") ? v : "#111111"}"></span>`;
  const fieldSelect = (v) => {
    const groups = {};
    FIELDS.forEach((f) => { (groups[f.group] ||= []).push(f); });
    return `<select class="lx-in" data-o="field" style="width:170px">${Object.entries(groups).map(([g, list]) => `<optgroup label="${esc(g)}">${list.map((f) => `<option value="${f.key}"${f.key === v ? " selected" : ""}>${esc(f.label)}</option>`).join("")}</optgroup>`).join("")}</select>`;
  };
  function renderOpts() {
    const bl = selected();
    let h = "";
    const t = TOOL[tool];
    if (t && t.k !== "select" && (t.type || ["hand", "zoom", "pipette"].includes(t.k))) {
      h += `<span class="lx-o__chip">${svg(t.ico).replace("<svg", '<svg width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.8"')} ${esc(t.name.split(" (")[0])}</span>`;
      const hints = { hand: "Glisse pour te déplacer · Ctrl + molette pour zoomer", zoom: "Clic : zoom avant · Alt + clic : zoom arrière",
        pipette: "Sélectionne les blocs à modifier, puis clique le bloc dont tu veux copier le style",
        field: "Clique ou trace un cadre sur l'étiquette pour poser le champ choisi", text: "Clique ou trace un cadre, puis tape ton texte" };
      h += `<span class="lx-hint">${esc(hints[t.k] || "Clique pour poser l'élément, ou trace son cadre · Maj : carré · Ctrl : sans aimant")}</span>`;
      if (t.k === "field") h += `<span class="lx-sep"></span><span class="lx-o"><span class="lx-o__l">Champ</span>${fieldSelect(opts.lastField).replace('data-o="field"', 'data-o="lastField"')}</span>`;
      h += `<span class="lx-sep"></span><label class="lx-o"><input type="checkbox" data-o="stickyTool"${opts.stickyTool ? " checked" : ""}> <span class="lx-o__l">Garder l'outil après usage</span></label>`;
    } else if (!bl.length) {
      const cv = L().canvas;
      h += `<span class="lx-o__chip" style="--t:#5fd3c6">Étiquette</span>` + num("cw", "L", cv.w, 0.5) + num("ch", "H", cv.h, 0.5);
      h += `<select class="lx-in" data-o="preset" style="width:200px"><option value="">Format…</option>${FORMATS.map((f, i) => `<option value="${i}"${f.w === cv.w && f.h === cv.h ? " selected" : ""}>${esc(f.name)} · ${f.w}×${f.h}</option>`).join("")}</select>`;
      h += `<span class="lx-sep"></span><span class="lx-o"><span class="lx-o__l">Support</span>${colorBtn("paper", cv.bg, "Couleur du support")}</span>`;
      h += `<span class="lx-sep"></span><span class="lx-hint">${L().blocks.length} élément${L().blocks.length > 1 ? "s" : ""} · Ctrl+A pour tout sélectionner · tire un repère depuis une règle</span>`;
    } else if (bl.length === 1) {
      const b = bl[0], T = TYPES[b.type] || {};
      h += `<span class="lx-o__chip" style="--t:${T.tint}">${esc(T.glyph)} ${esc(blockName(b))}</span>`;
      h += num("x", "X", b.x) + num("y", "Y", b.y) + num("w", "L", b.w) + num("h", "H", b.h);
      h += `<span class="lx-sep"></span>`;
      if (b.type === "text" || b.type === "badge") {
        h += `<span class="lx-o">${fieldSelect(b.field)}</span>`;
        if (b.field === "custom") h += `<input class="lx-in" data-o="custom_text" value="${esc(b.custom_text || "")}" style="width:140px" placeholder="Texte">`;
        h += `<select class="lx-in" data-o="font_family" style="width:108px">${["Arial", "Arial Narrow", "Verdana", "Georgia", "mono", "Courier New"].map((f) => `<option value="${f}"${(b.font_family || "Arial") === f ? " selected" : ""}>${f === "mono" ? "Monospace" : f}</option>`).join("")}</select>`;
        h += num("font_size", "", b.font_size, 0.1, 58);
        h += `<span class="lx-seg"><button type="button" data-o="bold" class="${Number(b.font_weight) >= 700 ? "is-on" : ""}" data-tip="Gras"><b>G</b></button><button type="button" data-o="italic" class="${b.font_style === "italic" ? "is-on" : ""}" data-tip="Italique"><i>I</i></button></span>`;
        h += `<span class="lx-seg">${["left", "center", "right"].map((a) => `<button type="button" data-o="talign" data-v="${a}" class="${(b.align || (b.type === "badge" ? "center" : "left")) === a ? "is-on" : ""}" data-tip="${{ left: "Texte à gauche", center: "Texte centré", right: "Texte à droite" }[a]}">${{ left: "⇤", center: "↔", right: "⇥" }[a]}</button>`).join("")}</span>`;
        h += colorBtn("color", b.color, "Couleur du texte");
        if (b.type === "badge") h += colorBtn("bg", b.bg, "Fond du badge");
        if (b.type === "text") h += `<label class="lx-o" data-tip="Réduit la taille jusqu'au minimum pour que le texte tienne"><input type="checkbox" data-o="fit"${b.fit ? " checked" : ""}> <span class="lx-o__l">Ajuster</span></label>`;
      } else if (b.type === "rect") {
        h += `<span class="lx-o"><span class="lx-o__l">Fond</span>${colorBtn("bg", b.bg, "Fond")}</span>` + (b.shape === "ellipse" ? "" : num("border_radius", "Arrondi", b.border_radius, 0.5));
      } else if (b.type === "separator") {
        h += colorBtn("color", b.color, "Couleur") + num("thickness", "Épaisseur", b.thickness, 0.1);
      } else if (b.type === "barcode") {
        h += `<span class="lx-o"><span class="lx-o__l">Contenu</span>${fieldSelect(b.field)}</span>`;
      } else if (b.type === "bands") {
        h += `<span class="lx-o"><span class="lx-o__l">Corps</span>${colorBtn("body", b.body, "Couleur du corps")}</span>`;
      }
      h += `<span class="lx-sep"></span>${alignGroup(["left", "hcenter", "right", "top", "vcenter", "bottom"])}`;
    } else {
      h += `<span class="lx-o__chip" style="--t:#5fd3c6">${bl.length} éléments</span>`;
      const bb = bounds(bl);
      h += num("gx", "X", bb.x) + num("gy", "Y", bb.y);
      h += `<span class="lx-sep"></span>${alignGroup(["left", "hcenter", "right", "top", "vcenter", "bottom", "hdist", "vdist"])}`;
    }
    if (family && !opts.preview) h += `<span class="lx-sep"></span><span class="lx-o" data-tip="Les réglages de style et de contenu se propagent aux mêmes blocs des autres largeurs. La position reste propre à chaque largeur."><span class="lx-o__l">Appliquer à</span><select class="lx-in" data-o="linkAll" style="width:170px"><option value="1"${opts.linkAll ? " selected" : ""}>toutes les largeurs (lié)</option><option value="0"${opts.linkAll ? "" : " selected"}>cette largeur seulement</option></select></span>`;
    optsEl.innerHTML = h;
  }
  const refreshGeomInputs = () => {
    const bl = selected();
    if (bl.length === 1) ["x", "y", "w", "h"].forEach((k) => { const i = optsEl.querySelector(`[data-o="${k}"]`); if (i && document.activeElement !== i) i.value = r2(bl[0][k]); });
    renderPropsGeom();
  };
  optsEl.addEventListener("click", (e) => {
    const a = e.target.closest("[data-align]"); if (a) return align(a.dataset.align);
    const o = e.target.closest("button[data-o]"); if (!o) return;
    const b = selected()[0]; if (!b) return;
    if (o.dataset.o === "bold") setProp(selected(), "font_weight", Number(b.font_weight) >= 700 ? "400" : "700", { commit: true });
    if (o.dataset.o === "italic") setProp(selected(), "font_style", b.font_style === "italic" ? undefined : "italic", { commit: true });
    if (o.dataset.o === "talign") setProp(selected(), "align", o.dataset.v, { commit: true });
    renderOpts(); renderProps();
  });
  function onOpt(e, final) {
    const i = e.target.closest("[data-o]"); if (!i || i.tagName === "BUTTON") return;
    const k = i.dataset.o, bl = selected();
    const v = i.type === "checkbox" ? i.checked : i.value;
    const n = parseFloat(v);
    if (k === "linkAll") { opts.linkAll = v === "1"; saveOpts(); renderProps(); return; }
    if (k === "stickyTool") { opts.stickyTool = i.checked; saveOpts(); return; }
    if (k === "lastField") { opts.lastField = v; saveOpts(); return; }
    if (k === "cw" || k === "ch") { if (Number.isNaN(n) || n < 5) return; L().canvas[k === "cw" ? "w" : "h"] = r2(n); if (final) { renderWorld(); commit("Format de l'étiquette"); renderProps(); } else renderActive(); return; }
    if (k === "preset") { const f = FORMATS[v]; if (!f) return; L().canvas.w = f.w; L().canvas.h = f.h; fitZoom(); commit(`Format · ${f.name}`); renderAll(); return; }
    if (k === "paper") { L().canvas.bg = v; renderActive(); if (final) commit("Couleur du support"); return; }
    if (k === "gx" || k === "gy") {
      if (Number.isNaN(n)) return;
      const bb = bounds(bl), d = n - (k === "gx" ? bb.x : bb.y);
      bl.forEach((b) => { if (k === "gx") b.x = r2(b.x + d); else b.y = r2(b.y + d); });
      renderActive(); renderOverlay(); if (final) commit("Déplacer · " + bl.length + " blocs");
      return;
    }
    if (!bl.length) return;
    if (["x", "y", "w", "h", "font_size", "border_radius", "thickness"].includes(k)) {
      if (Number.isNaN(n)) return;
      if (GEOM.has(k)) { bl.forEach((b) => { b[k] = r2(Math.max(k === "w" || k === "h" ? MIN : -999, n)); }); renderActive(); renderOverlay(); renderPropsGeom(); if (final) commit(`${blockName(bl[0])} · ${{ x: "X", y: "Y", w: "largeur", h: "hauteur" }[k]}`); }
      else setProp(bl, k, n, { commit: final });
      return;
    }
    if (k === "fit") return setProp(bl, "fit", i.checked || undefined, { commit: true });
    setProp(bl, k, v, { commit: final });
    if (final && (k === "field")) { renderOpts(); renderProps(); }
  }
  optsEl.addEventListener("input", (e) => onOpt(e, false));
  optsEl.addEventListener("change", (e) => { onOpt(e, true); if (e.target.type !== "number") renderProps(); });
  optsEl.addEventListener("keydown", (e) => { if (e.key === "Enter") e.target.blur?.(); e.stopPropagation(); });

  /* ═════════ Propriétés ═════════ */
  const props = $("[data-le-props]");
  const closedSecs = new Set(JSON.parse(store.get("lx-closed") || "[]"));
  props.addEventListener("click", (e) => {
    const t = e.target.closest(".le-sec > .le-lbl"); if (!t) return;
    const sec = t.parentElement, k = t.textContent.trim();
    sec.classList.toggle("is-closed");
    if (sec.classList.contains("is-closed")) closedSecs.add(k); else closedSecs.delete(k);
    store.set("lx-closed", JSON.stringify([...closedSecs]));
  });
  function section(def, target, api) {
    const s = buildSection(def, target, api);
    if (closedSecs.has(def.title)) s.classList.add("is-closed");
    return s;
  }
  function renderProps() {
    props.replaceChildren();
    const bl = selected();
    if (!bl.length) return renderCanvasProps();
    if (bl.length > 1) {
      props.innerHTML = `<div class="lx-props-head"><span class="lx-glyph" style="--t:#5fd3c6">${bl.length}</span><span style="flex:1"><b>${bl.length} éléments</b><small>Maj+clic pour ajouter ou retirer</small></span></div>
        <div class="lx-actions"><button class="btn btn--ghost btn--sm" data-act="dup">Dupliquer</button><button class="btn btn--ghost btn--sm" data-act="front">Premier plan</button>
        <button class="btn btn--ghost btn--sm" data-act="back">Arrière-plan</button><button class="btn btn--ghost btn--sm" data-act="lock">Verrouiller</button><button class="btn btn--ghost btn--sm" data-act="del">Supprimer</button></div>`;
      return;
    }
    const b = bl[0], T = TYPES[b.type] || { name: b.type, glyph: "?", panel: [] };
    const head = document.createElement("div");
    head.className = "lx-props-head";
    head.innerHTML = `<span class="lx-glyph" style="--t:${T.tint}">${esc(T.glyph)}</span><span style="flex:1;min-width:0"><input value="${esc(blockName(b))}" aria-label="Nom du calque" spellcheck="false"><small>${esc(T.name)}${b.link && family ? " · lié aux autres largeurs" : ""}</small></span>`;
    const nameIn = head.querySelector("input");
    nameIn.addEventListener("input", () => { b.name = nameIn.value.trim() || undefined; renderLayers(); renderOpts(); });
    nameIn.addEventListener("change", () => commit(`Renommer · ${blockName(b)}`));
    props.appendChild(head);

    // Champ intelligent : la chaîne de transformation, sur le composant d'aperçu
    if ((b.type === "text" || b.type === "badge") && ["value_short", "specs", "short_name"].includes(b.field)) {
      const c = comp(), res = blockText(b, c);
      const steps = { value_short: ["Description", "valeur + unité", "format court"], specs: ["Description", "tolérance, tension, puissance…"], short_name: ["MPN", "sans le suffixe de boîtier"] }[b.field];
      const box = document.createElement("div");
      box.className = "le-sec";
      box.innerHTML = `<span class="le-lbl">Champ intelligent</span><div class="lx-chain">${steps.map((s) => `<span>${esc(s)}</span><em>→</em>`).join("")}<span class="is-res">${esc(res || "rien trouvé")}</span></div>
        <span class="lx-hint">${res ? "Calculé pour le composant d'aperçu." : "Rien de reconnu pour ce composant : règle un champ de repli ci-dessous."}</span>`;
      if (closedSecs.has("Champ intelligent")) box.classList.add("is-closed");
      props.appendChild(box);
    }
    // Liens entre les largeurs
    if (family) {
      const st = linkState(b);
      const box = document.createElement("div");
      box.className = "le-sec";
      box.innerHTML = `<span class="le-lbl">Largeurs</span><div class="lx-links">${members.map((m, i) => `<span class="${{ cur: "is-ok is-cur", ok: "is-ok", diff: "is-diff", miss: "is-miss" }[st[i]]}" title="${esc(m.name)}">${fmtMM(m.layout.canvas.w)} · ${{ cur: "ici", ok: "lié", diff: "écart", miss: "absent" }[st[i]]}</span>`).join("")}</div>
        <div class="lx-actions" style="padding:0">${st.includes("diff") ? '<button class="btn btn--ghost btn--sm" data-act="spread">Copier ce style aux autres largeurs</button>' : ""}${st.includes("miss") ? '<button class="btn btn--ghost btn--sm" data-act="addmiss">Créer dans les largeurs où il manque</button>' : ""}${b.link ? '<button class="btn btn--ghost btn--sm" data-act="unlink">Délier</button>' : ""}</div>`;
      if (closedSecs.has("Largeurs")) box.classList.add("is-closed");
      props.appendChild(box);
    }
    const api = {
      get: (k) => b[k],
      set: (k, v, o = {}) => {
        if (GEOM.has(k)) { b[k] = v; renderActive(); renderOverlay(); renderOpts(); if (o.commit) commit(`${blockName(b)} · ${k}`); return; }
        setProp([b], k, v === "" && k === "fallback" ? undefined : v, { commit: o.commit });
        if (o.rebuild) renderProps();
        if (o.commit) renderOpts();
      },
    };
    for (const sec of T.panel) props.appendChild(section(sec, b, api));
    props.appendChild(section(VISIBILITY, b, api));
    const geo = section(GEOMETRY, b, api);
    geo.dataset.geom = "";
    props.appendChild(geo);
    const acts = document.createElement("div");
    acts.className = "lx-actions";
    acts.innerHTML = `<button class="btn btn--ghost btn--sm" data-act="dup">Dupliquer</button><button class="btn btn--ghost btn--sm" data-act="front">Premier plan</button>
      <button class="btn btn--ghost btn--sm" data-act="back">Arrière-plan</button><button class="btn btn--ghost btn--sm" data-act="lock">${b.locked ? "Déverrouiller" : "Verrouiller"}</button>
      <button class="btn btn--ghost btn--sm" data-act="del">Supprimer</button>`;
    props.appendChild(acts);
  }
  function renderPropsGeom() {
    const b = selected()[0], g = props.querySelector("[data-geom]");
    if (!b || !g || selected().length !== 1) return;
    g.querySelectorAll("input[data-key]").forEach((i) => { if (document.activeElement !== i) i.value = r2(b[i.dataset.key]); });
  }
  props.addEventListener("click", (e) => {
    const a = e.target.closest("[data-act]")?.dataset.act; if (!a) return;
    const b = selected()[0];
    if (a === "dup") duplicateSelected();
    if (a === "del") removeSelected();
    if (a === "front" || a === "back") setOrder(a);
    if (a === "lock") toggleFlag("locked");
    if (a === "spread" && b) {
      members.forEach((m, i) => { if (i === ai) return; const t = twin(b, m); if (t) Object.keys({ ...b, ...t }).forEach((k) => { if (!GEOM.has(k)) { if (b[k] === undefined) delete t[k]; else t[k] = clone(b[k]); } }); });
      renderOthers(); renderProps(); commit(`Copier le style de « ${blockName(b)} » aux autres largeurs`);
    }
    if (a === "addmiss" && b) {
      if (!b.link) b.link = b.id;
      const W = L().canvas.w, H = L().canvas.h;
      members.forEach((m, i) => {
        if (i === ai || twin(b, m)) return;
        const rx = m.layout.canvas.w / W, ry = m.layout.canvas.h / H, c = { ...clone(b), id: newId() };
        c.w = r2(b.w > W * 0.35 ? b.w * rx : b.w); c.h = r2(b.h * ry);
        c.x = r2(Math.max(0, Math.min(m.layout.canvas.w - c.w, b.x * rx))); c.y = r2(Math.max(0, Math.min(m.layout.canvas.h - c.h, b.y * ry)));
        m.layout.blocks.push(c);
      });
      renderOthers(); renderProps(); commit(`Créer « ${blockName(b)} » dans toutes les largeurs`);
    }
    if (a === "unlink" && b) {
      const k = b.link;
      delete b.link;
      // Si un seul autre bloc garde ce lien, il n'a plus de partenaire : on le délie aussi
      const rest = members.flatMap((m) => m.layout.blocks.filter((x) => x.link === k));
      if (rest.length === 1) delete rest[0].link;
      renderWorldNames(); renderProps(); renderLayers(); commit(`Délier « ${blockName(b)} »`);
    }
  });
  function renderCanvasProps() {
    const cv = L().canvas;
    props.innerHTML = `<div class="lx-props-head"><span class="lx-glyph" style="--t:#5fd3c6"><svg class="icon"><use href="#i-tag"/></svg></span><span style="flex:1"><b>${esc(members[ai].name)}</b><small>Clique un élément pour le modifier</small></span></div>`;
    const api = {
      get: (k) => cv[k],
      set: (k, v, o = {}) => { cv[k] = v; renderActive(); if (o.commit) { renderWorld(); commit(k === "bg" ? "Couleur du support" : "Format de l'étiquette"); } if (o.rebuild) renderProps(); },
    };
    const fmt = section({ title: "Format", controls: [
      { key: "w", label: "Largeur", kind: "number", unit: "mm", step: 0.5, min: 5, max: 300, half: true },
      { key: "h", label: "Hauteur", kind: "number", unit: "mm", step: 0.5, min: 5, max: 300, half: true },
    ] }, cv, api);
    const pre = document.createElement("div");
    pre.className = "lx-presets";
    pre.innerHTML = FORMATS.map((f, i) => `<button type="button" class="lx-preset${f.w === cv.w && f.h === cv.h ? " is-on" : ""}" data-fi="${i}">${esc(f.name)}<span>${f.w} × ${f.h}</span></button>`).join("");
    pre.addEventListener("click", (e) => { const f = FORMATS[e.target.closest("[data-fi]")?.dataset.fi]; if (!f) return; cv.w = f.w; cv.h = f.h; fitZoom(); renderAll(); commit(`Format · ${f.name}`); });
    fmt.appendChild(pre);
    props.appendChild(fmt);
    const paper = document.createElement("div");
    paper.className = "le-sec";
    paper.innerHTML = `<span class="le-lbl">Support</span><div class="lx-sw__grid" style="grid-template-columns:repeat(6,1fr)">${PAPERS.map((p) => `<button type="button" data-paper="${p.bg}" title="${p.name}" style="--c:${p.bg === "transparent" ? "repeating-conic-gradient(#ccc 0 25%,#fff 0 50%) 0 0/8px 8px" : p.bg}${cv.bg === p.bg ? ";outline:2px solid var(--accent)" : ""}"></button>`).join("")}</div>`;
    paper.addEventListener("click", (e) => { const p = e.target.closest("[data-paper]"); if (!p) return; cv.bg = p.dataset.paper; renderWorld(); renderProps(); commit("Couleur du support"); });
    props.appendChild(paper);
    if (family) {
      const fam = document.createElement("div");
      fam.className = "le-sec";
      fam.innerHTML = `<span class="le-lbl">Famille · ${esc(data.familyName || "")}</span>
        <p class="lx-hint" style="margin:0 0 8px">${members.length} largeurs posées ensemble. Les réglages de style et de contenu se propagent aux blocs liés (même nom) ; chaque largeur garde ses positions.</p>
        <div class="lx-links">${members.map((m, i) => `<span class="${i === ai ? "is-ok is-cur" : abState(i) ? "is-diff" : "is-ok"}">${fmtMM(m.layout.canvas.w)} mm</span>`).join("")}</div>
        <button class="btn btn--ghost btn--sm" data-act="fitall">Voir toutes les largeurs</button>`;
      fam.querySelector("[data-act]").addEventListener("click", () => fitZoom(true));
      props.appendChild(fam);
    }
    const g = L().guides;
    if (g.x.length + g.y.length) {
      const gs = document.createElement("div");
      gs.className = "le-sec";
      gs.innerHTML = `<span class="le-lbl">Repères</span><p class="lx-hint" style="margin:0 0 8px">${g.x.length} vertical${g.x.length > 1 ? "aux" : ""}, ${g.y.length} horizonta${g.y.length > 1 ? "ux" : "l"}. Glisse un repère sur sa règle pour le retirer.</p><button class="btn btn--ghost btn--sm">Effacer les repères</button>`;
      gs.querySelector("button").addEventListener("click", () => { g.x = []; g.y = []; renderGuides(); renderProps(); commit("Effacer les repères"); });
      props.appendChild(gs);
    }
  }

  /* ═════════ Panneaux à onglets ═════════ */
  root.querySelectorAll(".lx-pn").forEach((pn) => pn.addEventListener("click", (e) => {
    const t = e.target.closest("[data-pt]"); if (!t) return;
    pn.querySelectorAll("[data-pt]").forEach((x) => x.classList.toggle("is-on", x === t));
    pn.querySelectorAll("[data-pb]").forEach((b) => { b.hidden = b.dataset.pb !== t.dataset.pt; });
    if (t.dataset.pt === "fields") renderFields();
    if (t.dataset.pt === "tpl") renderTemplates();
    if (t.dataset.pt === "hist") renderHistory();
    if (t.dataset.pt === "sw") renderSwatches();
  }));

  /* ── Calques ── */
  const layersEl = $("[data-lx-layers]");
  function renderLayers() {
    $("[data-lx-layer-count]").textContent = L().blocks.length;
    layersEl.innerHTML = [...L().blocks].reverse().map((b) => {
      const T = TYPES[b.type] || {};
      const src = b.field && b.field !== "custom" ? FIELD_LABEL[b.field] || b.field : "";
      return `<div class="lx-layer${sel.includes(b.id) ? " is-sel" : ""}${b.hidden ? " is-hidden" : ""}" data-id="${esc(b.id)}" role="option" aria-selected="${sel.includes(b.id)}">
        <button type="button" class="lx-layer__btn${b.hidden ? " is-off" : ""}" data-l="hide" aria-label="${b.hidden ? "Afficher" : "Masquer"}" data-tip="${b.hidden ? "Afficher" : "Masquer"}"><svg class="icon"><use href="#i-eye"/></svg></button>
        <button type="button" class="lx-layer__btn${b.locked ? " is-on" : ""}" data-l="lock" aria-label="Verrouiller" data-tip="${b.locked ? "Déverrouiller" : "Verrouiller"}"><svg viewBox="0 0 24 24" class="icon"><rect x="5" y="11" width="14" height="10" rx="2" fill="none" stroke="currentColor" stroke-width="2"/><path d="${b.locked ? "M8 11V7a4 4 0 0 1 8 0v4" : "M8 11V7a4 4 0 0 1 7.5-2"}" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round"/></svg></button>
        <span class="lx-glyph lx-glyph--sm" style="--t:${T.tint}">${esc(T.glyph)}</span>
        <span class="lx-layer__name">${esc(blockName(b))}</span>
        ${src && src !== blockName(b) ? `<span class="lx-layer__src">${esc(src)}</span>` : ""}
        ${family && b.link ? '<span class="lx-layer__link" title="Lié aux autres largeurs">⛓</span>' : ""}
      </div>`;
    }).join("") || `<p class="lx-layers__empty">Étiquette vide : choisis un outil à gauche, ou glisse un champ depuis l'onglet Champs.</p>`;
  }
  let layerDrag = null;
  layersEl.addEventListener("click", (e) => {
    const row = e.target.closest(".lx-layer"); if (!row || layerDrag?.moved) return;
    const b = byId(row.dataset.id); if (!b) return;
    const act = e.target.closest("[data-l]")?.dataset.l;
    if (act) { sel = sel.includes(b.id) ? sel : [b.id]; toggleFlag(act === "hide" ? "hidden" : "locked"); return; }
    if (e.shiftKey || e.ctrlKey || e.metaKey) toggleSel(b.id); else select([b.id]);
  });
  layersEl.addEventListener("dblclick", (e) => {
    const row = e.target.closest(".lx-layer"); if (!row || e.target.closest("[data-l]")) return;
    const b = byId(row.dataset.id), cell = row.querySelector(".lx-layer__name");
    cell.innerHTML = `<input value="${esc(blockName(b))}">`;
    const i = cell.querySelector("input"); i.focus(); i.select();
    const done = () => { b.name = i.value.trim() || undefined; renderLayers(); renderProps(); renderOpts(); commit(`Renommer · ${blockName(b)}`); };
    i.addEventListener("keydown", (ev) => { ev.stopPropagation(); if (ev.key === "Enter") i.blur(); if (ev.key === "Escape") { i.value = blockName(b); i.blur(); } });
    i.addEventListener("blur", done, { once: true });
  });
  layersEl.addEventListener("pointerdown", (e) => {
    const row = e.target.closest(".lx-layer");
    if (!row || e.target.closest("[data-l], input") || e.button !== 0) return;
    layerDrag = { id: row.dataset.id, y: e.clientY, moved: false };
    layersEl.setPointerCapture(e.pointerId);
  });
  layersEl.addEventListener("pointermove", (e) => {
    if (!layerDrag) return;
    if (!layerDrag.moved && Math.abs(e.clientY - layerDrag.y) < 5) return;
    layerDrag.moved = true;
    const rows = [...layersEl.querySelectorAll(".lx-layer")];
    let idx = rows.findIndex((r) => e.clientY < r.getBoundingClientRect().top + r.offsetHeight / 2);
    if (idx < 0) idx = rows.length;
    layerDrag.to = idx;
    rows.forEach((r, i) => { r.classList.toggle("is-drop-before", i === idx); r.classList.toggle("is-drop-after", idx === rows.length && i === rows.length - 1); r.classList.toggle("is-dragging", r.dataset.id === layerDrag.id); });
  });
  layersEl.addEventListener("pointerup", () => {
    const d = layerDrag;
    setTimeout(() => { layerDrag = null; }, 0);
    if (!d?.moved || d.to == null) { renderLayers(); return; }
    const visual = [...L().blocks].reverse();
    const from = visual.findIndex((b) => b.id === d.id);
    const [moved] = visual.splice(from, 1);
    visual.splice(d.to > from ? d.to - 1 : d.to, 0, moved);
    L().blocks = visual.reverse();
    renderActive(); renderLayers(); commit(`Ordre des calques · ${blockName(moved)}`);
  });

  /* ── Champs (glisser sur l'étiquette, ou clic = ajout au centre) ── */
  const fieldsEl = $('[data-pb="fields"]');
  function renderFields() {
    const c = comp(), groups = {};
    FIELDS.forEach((f) => { (groups[f.group] ||= []).push(f); });
    fieldsEl.innerHTML = Object.entries(groups).map(([g, list]) => `<div class="lx-fg"><b>${esc(g)}</b>`
      + list.map((f) => `<button type="button" class="lx-field${g === "Intelligents" ? " lx-field--smart" : ""}" data-field="${f.key}" title="${esc(f.hint || "")}"><span>${esc(f.label)}</span><em>${esc(f.key === "custom" ? "" : fieldValue(f.key, c) || "—")}</em></button>`).join("") + "</div>").join("");
  }
  function fieldBlock(field) {
    const big = field === "description" || field === "value_short";
    return { field, font_weight: big ? "700" : "400", font_size: field === "value_short" ? 5 : big ? 2.6 : 2, line_clamp: big ? 2 : 1,
      h: field === "value_short" ? 6.5 : big ? 6 : 3.5, w: field === "value_short" ? 24 : 30, fit: true,
      font_family: /part_number|lcsc|location|short_name/.test(field) ? "mono" : "Arial", custom_text: field === "custom" ? "Texte" : "" };
  }
  let lastPointer = null;
  window.addEventListener("pointermove", (e) => { lastPointer = e; }, { passive: true });
  pointerDrag(fieldsEl, {
    handle: "[data-field]",
    target: "[data-lx-active]",
    start: (el) => ({ field: el.dataset.field }),
    ghost(p) { const g = document.createElement("div"); g.className = "lx-ghost"; g.textContent = FIELD_LABEL[p.field] || p.field; return g; },
    over(target) { paperOf().classList.toggle("is-drop", !!target); },
    drop(target, p) { if (target && lastPointer) { const m = toMM(lastPointer); addBlock("text", { x: m.x, y: m.y, w: 0, h: 0 }, fieldBlock(p.field)); } },
    end() { paperOf()?.classList.remove("is-drop"); },
  });
  fieldsEl.addEventListener("click", (e) => { const f = e.target.closest("[data-field]"); if (f) addBlock("text", null, fieldBlock(f.dataset.field)); });

  /* ── Modèles ── */
  const tplEl = $('[data-pb="tpl"]');
  function thumb(l) {
    const k = Math.min(118 / l.canvas.w, 50 / l.canvas.h);
    const box = document.createElement("span");
    box.className = "lx-tpl__box";
    box.style.cssText = `width:${l.canvas.w * k}px;height:${l.canvas.h * k}px`;
    const lab = renderLabel(normalize(l), comp(), {});
    lab.style.transform = `scale(${k / MM_PX})`; lab.style.transformOrigin = "0 0";
    box.appendChild(lab);
    return box;
  }
  function renderTemplates() {
    tplEl.replaceChildren();
    const intro = document.createElement("p");
    intro.className = "lx-hint"; intro.style.cssText = "padding:8px 10px 0;margin:0";
    intro.textContent = "Appliquer un modèle remplace le plan actif (Ctrl+Z pour revenir).";
    tplEl.appendChild(intro);
    const group = (title, items) => {
      if (!items.length) return;
      const g = document.createElement("div");
      g.innerHTML = `<div class="lx-fg"><b>${esc(title)}</b></div><div class="lx-tpls"></div>`;
      const grid = g.querySelector(".lx-tpls");
      for (const it of items) {
        const b = document.createElement("button");
        b.type = "button"; b.className = "lx-tpl";
        b.appendChild(thumb(it.layout));
        b.insertAdjacentHTML("beforeend", `<b>${esc(it.name)}</b><span class="mono">${fmtMM(it.layout.canvas.w)} × ${fmtMM(it.layout.canvas.h)}</span>`);
        b.addEventListener("click", () => applyLayout(it.layout, `Modèle « ${it.name} » appliqué`));
        grid.appendChild(b);
      }
      tplEl.appendChild(g);
    };
    group("Mes modèles", data.others.map((m) => ({ name: m.name, layout: m.layout })));
    const tpl = Object.values(TEMPLATES);
    group("Faces avant de bac", tpl.filter((t) => t.group === "face").map((t) => ({ name: t.label, layout: t })));
    group("Façades de tiroir", tpl.filter((t) => t.group === "facade").map((t) => ({ name: t.label, layout: t })));
    group("Gridfinity", tpl.filter((t) => t.group === "gridfinity").map((t) => ({ name: t.label, layout: t })));
    group("Génériques", tpl.filter((t) => t.group === "generic").map((t) => ({ name: t.label, layout: t })));
  }

  /* ── Nuancier ── */
  const swEl = $('[data-pb="sw"]');
  let stock = null;
  function categories() {
    const seen = new Map();
    (stock || samples).forEach((c) => { const k = String(c.category || "").split(" / ").pop(); if (k && !seen.has(k)) seen.set(k, { name: k, color: c.category_color, id: c.id, n: 0 }); if (k) seen.get(k).n++; });
    return [...seen.values()].sort((a, b) => b.n - a.n).slice(0, 12);
  }
  function renderSwatches() {
    const used = new Set();
    members.forEach((m) => m.layout.blocks.forEach((b) => ["color", "bg", "body", "border_color"].forEach((k) => { if (/^#[0-9a-f]{6}$/i.test(b[k] || "")) used.add(b[k].toLowerCase()); })));
    swEl.innerHTML = `<div class="lx-sw">
      <div class="lx-sw__lbl">Clic : couleur principale (texte, ou fond d'un badge / d'une forme) · Alt+clic : l'autre</div>
      <div class="lx-sw__grid"><button type="button" class="is-cat" data-sw="category_color" title="Couleur de la catégorie (la même que les LED)"></button>${PALETTE.map((c) => `<button type="button" style="--c:${c}" data-sw="${c}" title="${c}"></button>`).join("")}</div>
      ${used.size ? `<div class="lx-sw__lbl">Dans ce modèle</div><div class="lx-sw__grid">${[...used].map((c) => `<button type="button" style="--c:${c}" data-sw="${c}" title="${c}"></button>`).join("")}</div>` : ""}
      <div class="lx-sw__lbl">Catégories · clic : aperçu avec un composant de la catégorie</div>
      <div class="lx-cats">${categories().map((c) => `<button type="button" class="lx-cat" data-cat="${c.id}"><i style="background:${c.color}"></i>${esc(c.name)}<em>${c.n}</em></button>`).join("")}</div></div>`;
  }
  swEl.addEventListener("click", (e) => {
    const s = e.target.closest("[data-sw]");
    if (s) {
      const v = s.dataset.sw, bl = selected();
      if (!bl.length) { if (v !== "category_color") { L().canvas.bg = v; renderWorld(); commit("Couleur du support"); } return; }
      const main = (b) => (b.type === "text" || b.type === "separator" ? "color" : b.type === "bands" ? "body" : "bg");
      const other = (b) => (b.type === "badge" ? "color" : b.type === "text" ? "bg_color" : null);
      bl.forEach((b) => { const k = e.altKey ? other(b) : main(b); if (k) setProp([b], k, v); });
      commit(`Couleur · ${bl.length > 1 ? bl.length + " blocs" : blockName(bl[0])}`);
      renderOpts(); renderProps();
      return;
    }
    const c = e.target.closest("[data-cat]");
    if (c) showComponent(Number(c.dataset.cat));
  });

  /* ── Historique ── */
  const histEl = $('[data-pb="hist"]');
  function renderHistory() {
    if (histEl.hidden) return;
    histEl.innerHTML = `<div class="lx-hist">${history.map((h, i) => `<button type="button" data-h="${i}" class="${i === hIdx ? "is-on" : i > hIdx ? "is-future" : ""}"><i>${i + 1}</i>${esc(h.label)}</button>`).join("")}</div>`;
    histEl.scrollTop = histEl.scrollHeight;
  }
  histEl.addEventListener("click", (e) => { const b = e.target.closest("[data-h]"); if (b) travel(Number(b.dataset.h)); });

  /* ═════════ Onglets de documents (modèles ouverts récemment) ═════════ */
  const tabsEl = $("[data-lx-tabs]");
  let recent = JSON.parse(store.get("lx-recent") || "[]").filter((r) => r && r.id);
  recent = [{ id: data.model.id, name: data.model.name }, ...recent.filter((r) => r.id !== data.model.id && !members.some((m) => m.id === r.id))].slice(0, 7);
  store.set("lx-recent", JSON.stringify(recent));
  function renderTabs() {
    recent[0].name = family ? (data.familyName || members[ai].name) : members[ai].name;
    tabsEl.innerHTML = recent.map((r, i) => `<button type="button" class="lx-tab${i === 0 ? " is-on" : ""}" data-tab="${r.id}" title="${esc(r.name)}"><span>${esc(r.name)}</span>${i === 0 && isDirty() ? "<i>●</i>" : ""}<b data-close="${r.id}" aria-label="Fermer l'onglet">×</b></button>`).join("")
      + `<a class="lx-tab lx-tab--add" href="${data.libraryUrl}" data-tip="Ouvrir un autre modèle">+</a>`;
  }
  tabsEl.addEventListener("click", async (e) => {
    const close = e.target.closest("[data-close]");
    if (close) {
      e.stopPropagation();
      const id = Number(close.dataset.close);
      recent = recent.filter((r) => r.id !== id);
      store.set("lx-recent", JSON.stringify(recent));
      if (id === data.model.id) { await flush(); location.href = data.libraryUrl; } else renderTabs();
      return;
    }
    const t = e.target.closest("[data-tab]");
    if (t && Number(t.dataset.tab) !== data.model.id) { await flush(); location.href = data.editUrl.replace("/0/", `/${t.dataset.tab}/`); }
  });

  /* ═════════ Menus ═════════ */
  const menusEl = $("[data-lx-menus]");
  const has = () => sel.length > 0;
  const chk = (on) => ({ checked: on });
  const MENUS = () => [
    { t: "Fichier", items: [
      { l: "Enregistrer maintenant", k: "Ctrl+S", run: flush },
      { l: "Imprimer…", k: "Ctrl+P", run: printNow },
      "-",
      { l: "Exporter en image PNG", run: () => exportPNG() },
      { l: "Exporter le modèle (.json)", run: () => exportJSON() },
      { l: "Importer un modèle (.json)…", run: () => $("[data-le-import-file]").click() },
      "-",
      { l: "Retour à la bibliothèque", run: async () => { await flush(); location.href = data.libraryUrl; } },
    ] },
    { t: "Édition", items: [
      { l: `Annuler${history[hIdx] && hIdx > 0 ? " · " + history[hIdx].label : ""}`, k: "Ctrl+Z", run: undo, off: hIdx <= 0 },
      { l: "Rétablir", k: "Ctrl+Y", run: redo, off: hIdx >= history.length - 1 },
      "-",
      { l: "Couper", k: "Ctrl+X", run: () => copySel(true), off: !has() },
      { l: "Copier", k: "Ctrl+C", run: () => copySel(false), off: !has() },
      { l: "Coller", k: "Ctrl+V", run: paste, off: !clipboard?.length },
      { l: "Dupliquer", k: "Ctrl+D", run: () => duplicateSelected(), off: !has() },
      { l: "Supprimer", k: "Suppr", run: removeSelected, off: !has() },
      "-",
      { l: "Tout sélectionner", k: "Ctrl+A", run: () => select(L().blocks.filter((b) => !b.locked).map((b) => b.id)) },
      { l: "Désélectionner", k: "Échap", run: () => select([]), off: !has() },
    ] },
    { t: "Objet", items: [
      { l: "Premier plan", k: "Ctrl+Maj+]", run: () => setOrder("front"), off: !has() },
      { l: "Avancer", k: "Ctrl+]", run: () => setOrder("up"), off: !has() },
      { l: "Reculer", k: "Ctrl+[", run: () => setOrder("down"), off: !has() },
      { l: "Arrière-plan", k: "Ctrl+Maj+[", run: () => setOrder("back"), off: !has() },
      "-",
      { l: "Verrouiller / déverrouiller", k: "Ctrl+L", run: () => toggleFlag("locked"), off: !has() },
      { l: "Masquer / afficher", k: "Ctrl+Maj+H", run: () => toggleFlag("hidden"), off: !has() },
      "-",
      { lbl: "Ajouter" },
      ...TOOLS.filter((t) => t !== "-" && t.type).map((t) => ({ l: t.name, k: t.key, run: () => addBlock(t.type, null, { ...(t.extra || {}), ...(t.k === "text" ? { field: "custom", custom_text: "Texte" } : t.k === "field" ? fieldBlock(opts.lastField) : {}) }) })),
    ] },
    { t: "Disposition", items: [
      ...["left", "hcenter", "right", "top", "vcenter", "bottom"].map((k) => ({ l: ALIGN_TIPS[k] + (sel.length > 1 ? "" : " de l'étiquette"), run: () => align(k), off: !has() })),
      "-",
      { l: "Répartir horizontalement", run: () => align("hdist"), off: sel.length < 3 },
      { l: "Répartir verticalement", run: () => align("vdist"), off: sel.length < 3 },
    ] },
    { t: "Affichage", items: [
      { l: "Zoom avant", k: "Ctrl++", run: () => setZoom(stepZoom(1)) },
      { l: "Zoom arrière", k: "Ctrl+−", run: () => setZoom(stepZoom(-1)) },
      { l: "Ajuster à l'écran", k: "Ctrl+0", run: () => fitZoom() },
      { l: "Taille réelle (100 %)", k: "Ctrl+1", run: () => setZoom(MM_PX) },
      ...(family ? [{ l: "Voir toutes les largeurs", run: () => fitZoom(true) }] : []),
      "-",
      { l: "Règles", ...chk(opts.rulers), run: () => toggleOpt("rulers") },
      { l: "Repères", ...chk(opts.guidesOn), run: () => toggleOpt("guidesOn") },
      { l: "Aimanter à la grille (0,5 mm)", ...chk(opts.snap), run: () => toggleOpt("snap") },
      { l: "Repères intelligents (bords, centres, blocs)", ...chk(opts.smart), run: () => toggleOpt("smart") },
      { l: "Zone de sécurité (1 mm)", ...chk(opts.margins), run: () => toggleOpt("margins") },
      "-",
      { l: "Aperçu sans aides", k: "W", ...chk(opts.preview), run: () => toggleOpt("preview") },
      { l: "Aperçu sur le bac", k: "N", ...chk(opts.nav), run: () => toggleOpt("nav") },
      { l: "Panneau Données", ...chk(opts.data), run: () => toggleOpt("data") },
    ] },
    { t: "Données", items: [
      { l: "Composant suivant", k: ".", run: () => stepSample(1) },
      { l: "Composant précédent", k: ",", run: () => stepSample(-1) },
      "-",
      { l: "Banc d'essai (cas difficiles)", run: () => openData("bench") },
      { l: "Chercher dans le stock…", run: () => openData("stock") },
      { l: "Tester sur un plateau…", run: () => openData("tray") },
    ] },
    { t: "Aide", items: [{ l: "Raccourcis clavier", k: "?", run: showKeys }] },
  ];
  function toggleOpt(k) {
    opts[k] = !opts[k]; saveOpts();
    if (k === "data") $("[data-lx-data]").classList.toggle("is-collapsed", !opts.data);
    if (k === "nav") $("[data-lx-nav]").hidden = !opts.nav;
    if (k === "nav" || k === "data") requestAnimationFrame(() => fitZoom()); else renderWorld();
    renderOpts(); scheduleNav();
  }
  let openMenu = null;
  function renderMenus() {
    menusEl.innerHTML = MENUS().map((m, i) => `<div class="lx-m" data-m="${i}"><button type="button">${esc(m.t)}</button></div>`).join("");
  }
  function menuHTML(items) {
    return items.map((it, j) => (it === "-" ? '<div class="lx-m__sep"></div>' : it.lbl ? `<div class="lx-m__lbl">${esc(it.lbl)}</div>`
      : `<button type="button" class="lx-mi" data-mi="${j}"${it.off ? " disabled" : ""}><span class="lx-mi__chk">${it.checked ? "✓" : ""}</span>${esc(it.l)}${it.k ? `<kbd>${esc(it.k)}</kbd>` : ""}</button>`)).join("");
  }
  function showMenu(i) {
    closeMenus();
    const m = MENUS()[i], host = menusEl.querySelector(`[data-m="${i}"]`);
    host.classList.add("is-open");
    const pop = document.createElement("div");
    pop.className = "lx-m__pop";
    pop.innerHTML = menuHTML(m.items);
    pop.addEventListener("click", (e) => { const b = e.target.closest("[data-mi]"); if (!b || b.disabled) return; closeMenus(); m.items[b.dataset.mi].run(); });
    host.appendChild(pop);
    openMenu = i;
  }
  function closeMenus() {
    menusEl.querySelectorAll(".lx-m").forEach((m) => { m.classList.remove("is-open"); m.querySelector(".lx-m__pop")?.remove(); });
    openMenu = null;
    ctxEl.hidden = true;
  }
  menusEl.addEventListener("click", (e) => { const m = e.target.closest(".lx-m > button")?.parentElement; if (!m) return; if (openMenu === Number(m.dataset.m)) closeMenus(); else showMenu(Number(m.dataset.m)); });
  menusEl.addEventListener("pointerover", (e) => { const m = e.target.closest(".lx-m"); if (m && openMenu != null && openMenu !== Number(m.dataset.m)) showMenu(Number(m.dataset.m)); });
  document.addEventListener("pointerdown", (e) => { if (!e.target.closest(".lx-m, .lx-ctx")) closeMenus(); });

  /* ── Menu contextuel ── */
  const ctxEl = $("[data-lx-ctx]");
  ws.addEventListener("contextmenu", (e) => {
    e.preventDefault();
    const id = hitBlock(e);
    if (id && !sel.includes(id)) select([id]);
    const items = [
      { l: "Couper", k: "Ctrl+X", run: () => copySel(true), off: !has() }, { l: "Copier", k: "Ctrl+C", run: () => copySel(false), off: !has() },
      { l: "Coller", k: "Ctrl+V", run: paste, off: !clipboard?.length }, { l: "Dupliquer", k: "Ctrl+D", run: () => duplicateSelected(), off: !has() },
      "-",
      { l: "Premier plan", run: () => setOrder("front"), off: !has() }, { l: "Arrière-plan", run: () => setOrder("back"), off: !has() },
      { l: "Verrouiller / déverrouiller", run: () => toggleFlag("locked"), off: !has() }, { l: "Masquer", run: () => toggleFlag("hidden"), off: !has() },
      "-",
      { l: "Supprimer", k: "Suppr", run: removeSelected, off: !has() },
    ];
    ctxEl.innerHTML = menuHTML(items);
    ctxEl.hidden = false;
    ctxEl.style.left = Math.min(e.clientX, innerWidth - 230) + "px";
    ctxEl.style.top = Math.min(e.clientY, innerHeight - ctxEl.offsetHeight - 8) + "px";
    ctxEl.onclick = (ev) => { const b = ev.target.closest("[data-mi]"); if (!b || b.disabled) return; ctxEl.hidden = true; items[b.dataset.mi].run(); };
  });

  /* ═════════ Clavier ═════════ */
  const KEYS = [
    ["V / H / Z", "Sélection, main, zoom"], ["T / F / U", "Texte libre, champ, badge"], ["M / L / /", "Rectangle, ellipse, ligne"],
    ["Q / B / I / R", "QR, code-barres, photo, code couleur"], ["Y", "Pipette de style"], ["Espace maintenu", "Se déplacer"],
    ["Ctrl+Z / Ctrl+Y", "Annuler, rétablir"], ["Ctrl+C / X / V", "Copier, couper, coller"], ["Ctrl+D", "Dupliquer"], ["Alt + glisser", "Dupliquer en déplaçant"],
    ["Suppr", "Supprimer"], ["Flèches", "Déplacer de 0,5 mm (Maj : 2 mm)"], ["Maj + glisser", "Contraindre à un axe / un carré"], ["Ctrl + glisser", "Sans aimant"],
    ["Ctrl+A", "Tout sélectionner"], ["Ctrl+] / [", "Avancer, reculer (Maj : au bout)"], ["Ctrl+L", "Verrouiller"], ["Ctrl+Maj+H", "Masquer"],
    ["Ctrl+0 / Ctrl+1", "Ajuster, taille réelle"], ["Ctrl + molette", "Zoom"], ["W", "Aperçu sans aides"], ["N", "Aperçu sur le bac"],
    [". / ,", "Composant suivant, précédent"], ["Double-clic", "Modifier un texte libre"], ["Ctrl+S / Ctrl+P", "Enregistrer, imprimer"], ["?", "Cette aide"],
  ];
  function showKeys() {
    $("[data-lx-keys-list]").innerHTML = KEYS.map(([k, t]) => `<div><span>${esc(t)}</span><kbd>${esc(k)}</kbd></div>`).join("");
    $("[data-lx-keys]").showModal();
  }
  document.addEventListener("keydown", (e) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName) || document.activeElement?.isContentEditable;
    const mod = e.ctrlKey || e.metaKey, k = e.key.toLowerCase();
    if (mod && k === "s") { e.preventDefault(); flush(); return; }
    if (mod && k === "p") { e.preventDefault(); printNow(); return; }
    if (typing) return;
    if (e.key === " " && !spaceDown) { spaceDown = true; ws.classList.add("is-pan"); e.preventDefault(); return; }
    if (mod) {
      if (k === "z") { e.preventDefault(); e.shiftKey ? redo() : undo(); }
      else if (k === "y") { e.preventDefault(); redo(); }
      else if (k === "a") { e.preventDefault(); select(L().blocks.filter((b) => !b.locked && !b.hidden).map((b) => b.id)); }
      else if (k === "d") { e.preventDefault(); duplicateSelected(); }
      else if (k === "c") copySel(false);
      else if (k === "x") { e.preventDefault(); copySel(true); }
      else if (k === "v") { e.preventDefault(); paste(); }
      else if (k === "l") { e.preventDefault(); toggleFlag("locked"); }
      else if (k === "h" && e.shiftKey) { e.preventDefault(); toggleFlag("hidden"); }
      else if (e.key === "]" || e.key === "}") { e.preventDefault(); setOrder(e.shiftKey ? "front" : "up"); }
      else if (e.key === "[" || e.key === "{") { e.preventDefault(); setOrder(e.shiftKey ? "back" : "down"); }
      else if (e.key === "0") { e.preventDefault(); fitZoom(); }
      else if (e.key === "1") { e.preventDefault(); setZoom(MM_PX); }
      else if (e.key === "+" || e.key === "=") { e.preventDefault(); setZoom(stepZoom(1)); }
      else if (e.key === "-") { e.preventDefault(); setZoom(stepZoom(-1)); }
      return;
    }
    if (e.key === "Delete" || e.key === "Backspace") { if (sel.length) { e.preventDefault(); removeSelected(); } return; }
    if (e.key === "Escape") { if (tool !== "select") setTool("select"); else select([]); closeMenus(); return; }
    if (e.key === "?") { showKeys(); return; }
    if (e.key === ".") { stepSample(1); return; }
    if (e.key === ",") { stepSample(-1); return; }
    if (k === "w") { toggleOpt("preview"); return; }
    if (k === "n") { toggleOpt("nav"); return; }
    const t = TOOLS.find((x) => x !== "-" && x.key.toLowerCase() === k);
    if (t) { setTool(t.k); return; }
    const step = e.shiftKey ? 2 : GRID;
    const arrows = { ArrowLeft: [-step, 0], ArrowRight: [step, 0], ArrowUp: [0, -step], ArrowDown: [0, step] };
    if (arrows[e.key] && sel.length) { e.preventDefault(); nudge(...arrows[e.key]); }
  });
  document.addEventListener("keyup", (e) => { if (e.key === " ") { spaceDown = false; ws.classList.toggle("is-pan", tool === "hand"); } });
  root.querySelectorAll("[data-lx-cmd]").forEach((b) => b.addEventListener("click", () => {
    const c = b.dataset.lxCmd;
    if (c === "undo") undo(); if (c === "redo") redo();
    if (c === "nav") toggleOpt("nav");
    if (c === "data") toggleOpt("data");
  }));

  /* ═════════ Barre d'état ═════════ */
  function renderStatus() {
    $('[data-st="zoom"]').textContent = Math.round(zoom / MM_PX * 100) + " %";
    const cv = L().canvas;
    $('[data-st="ab"]').textContent = `${members[ai].name} · ${fmtMM(cv.w)} × ${fmtMM(cv.h)} mm`;
    renderStatusSel();
  }
  function renderStatusSel() {
    const bb = bounds(selected());
    $('[data-st="sel"]').textContent = bb ? `${fmtMM(bb.w)} × ${fmtMM(bb.h)} mm${sel.length > 1 ? ` · ${sel.length} blocs` : ""}` : "—";
  }
  $("[data-lx-health]").addEventListener("click", () => openData("bench"));

  /* ═════════ Aperçu « sur le bac » ═════════ */
  let navT = null;
  const scheduleNav = () => { clearTimeout(navT); navT = setTimeout(renderNav, 120); };
  function renderNav() {
    const nav = $("[data-lx-nav]");
    nav.hidden = !opts.nav;
    if (!opts.nav) return;
    const cv = L().canvas, c = comp();
    // Plus petit bac dont la partie plate de la face accueille l'étiquette (bac n cases : n × 42 − 0,5 − 7,5 mm de plat)
    let n = 1; while (n < 8 && n * 42 - 8 < cv.w) n++;
    const binW = n * 42 - 0.5, binH = Math.max(37, cv.h + 8);
    const k = Math.min(254 / binW, 4);
    const bin = $("[data-lx-nav-bin]");
    bin.style.cssText = `width:${binW * k}px;height:${binH * k}px;--cap:${c.category_color || "#dff8e6"}`;
    const lab = renderLabel(L(), c, {});
    lab.style.transform = `scale(${k / MM_PX})`; lab.style.transformOrigin = "0 0";
    const holder = document.createElement("div");
    holder.style.cssText = `left:${(binW - cv.w) / 2 * k}px;top:${4 * k}px;width:${cv.w * k}px;height:${cv.h * k}px`;
    holder.appendChild(lab);
    bin.replaceChildren(holder);
    fitLabel(lab, L());
    // Lisibilité : plus gros texte réellement affiché (après réduction), règle ≈ 1 mm de hauteur de capitale pour 12 cm
    let big = 0;
    abs[ai]?.label?.querySelectorAll(".lbl-t__in, .lbl-badge__in").forEach((el) => {
      if (el.classList.contains("is-empty")) return;
      const fs = parseFloat(el.style.fontSize) || 0; if (fs > big) big = fs;
    });
    const cm = Math.round(big * 0.7 * 12 / 5) * 5;
    const read = $("[data-lx-nav-read]");
    read.textContent = big ? `plus gros texte lisible à ≈ ${cm} cm` : "";
    read.className = cm >= 60 ? "is-ok" : "is-warn";
    $("[data-lx-nav-bin]").title = `Bac de ${n} case${n > 1 ? "s" : ""} · face ${fmtMM(binW)} × ${binH} mm`;
    const far = $("[data-lx-nav-far]");
    const kf = 0.9;
    const lf = renderLabel(L(), c, {});
    lf.style.transform = `scale(${kf / MM_PX})`; lf.style.transformOrigin = "0 0";
    const hf = document.createElement("div");
    hf.style.cssText = `position:relative;width:${cv.w * kf}px;height:${cv.h * kf}px;overflow:hidden`;
    hf.appendChild(lf);
    far.replaceChildren(hf);
    fitLabel(lf, L());
  }

  /* ═════════ Composant d'aperçu ═════════ */
  function setSample(i) {
    sampleIdx = (i + samples.length) % samples.length;
    members.forEach((_, j) => renderLabelOf(j));
    renderOverlay(); renderSampleName(); scheduleNav();
    if (!fieldsEl.hidden) renderFields();
    if (selected().length === 1) renderProps();
    $$(".lx-card").forEach((c) => c.classList.toggle("is-on", Number(c.dataset.cid) === comp().id));
  }
  const stepSample = (d) => setSample(sampleIdx + d);
  function renderSampleName() {
    const c = comp();
    $("[data-lx-sample-name]").textContent = `${c.description || c.lcsc_part_number || "—"}${c.lcsc_part_number ? " · " + c.lcsc_part_number : ""}`;
  }
  root.querySelectorAll("[data-lx-sample]").forEach((b) => b.addEventListener("click", () => stepSample(Number(b.dataset.lxSample))));
  async function showComponent(id) {
    let i = samples.findIndex((s) => s.id === id);
    if (i < 0) {
      const r = await fetch(`${data.componentsUrl}?ids=${id}`).then((x) => x.json()).catch(() => []);
      if (!r.length) return;
      samples.push(r[0]); i = samples.length - 1;
    }
    setSample(i);
  }

  /* ═════════ Panneau Données ═════════ */
  const dbody = $("[data-lx-dbody]"), dtools = $("[data-lx-dtools]");
  let dtab = "bench", lastCheck = null, trayComps = [], stockQuery = "";
  function openData(t) {
    if (!opts.data) toggleOpt("data");
    dtab = t;
    $$("[data-lx-dtabs] button").forEach((b) => b.classList.toggle("is-on", b.dataset.dt === t));
    renderData();
    if (t === "stock") setTimeout(() => dtools.querySelector("input")?.focus(), 30);
  }
  $("[data-lx-dtabs]").addEventListener("click", (e) => { const b = e.target.closest("[data-dt]"); if (b) openData(b.dataset.dt); });
  function card(c, status, note) {
    const k = Math.min(2.6, 74 / L().canvas.h, 230 / L().canvas.w);
    const d = document.createElement("div");
    d.className = `lx-card${status === "shrunk" ? " is-warn" : status === "truncated" ? " is-bad" : ""}${c.id === comp().id ? " is-on" : ""}`;
    d.dataset.cid = c.id;
    const host = document.createElement("span");
    host.className = "lx-card__l";
    host.style.cssText = `width:${L().canvas.w * k}px;height:${L().canvas.h * k}px;position:relative;overflow:hidden`;
    const lab = renderLabel(L(), c, {});
    lab.style.transform = `scale(${k / MM_PX})`; lab.style.transformOrigin = "0 0";
    host.appendChild(lab);
    d.appendChild(host);
    d.insertAdjacentHTML("beforeend", `<span class="lx-card__t"><i class="lx-dot ${{ shrunk: "is-warn", truncated: "is-bad", empty: "is-empty" }[status] || ""}"></i><span>${esc(note || c.description || c.lcsc_part_number || "")}</span></span>`);
    d.addEventListener("click", () => showComponent(c.id));
    return d;
  }
  function renderData() {
    dtools.innerHTML = "";
    dbody.replaceChildren();
    if (dtab === "bench") {
      if (!lastCheck) { dbody.innerHTML = '<span class="lx-empty">Vérification sur ton stock en cours…</span>'; return; }
      const r = lastCheck;
      dtools.innerHTML = `<span class="lx-hint">${r.truncated.length} coupé${r.truncated.length > 1 ? "s" : ""} · ${r.shrunk.length} réduit${r.shrunk.length > 1 ? "s" : ""} · ${r.empty.length} champ${r.empty.length > 1 ? "s" : ""} vide${r.empty.length > 1 ? "s" : ""}</span>`;
      const list = [...r.truncated.slice(0, 6).map((x) => [x, "truncated", "coupé : " + x.why]), ...r.shrunk.slice(0, 6).map((x) => [x, "shrunk", "réduit : " + x.why]),
        ...r.empty.slice(0, 4).map((x) => [x, "empty", "vide : " + x.why]), ...r.ok.slice(0, 3).map((x) => [x, "ok", "impeccable"])];
      if (!list.length) { dbody.innerHTML = '<span class="lx-empty">Aucun composant à tester.</span>'; return; }
      list.forEach(([x, st, note]) => { const c = (stock || []).find((s) => s.id === x.id) || x; dbody.appendChild(card(c, st, note)); });
      // Les vignettes doivent mesurer leurs textes une fois dans la page
      dbody.querySelectorAll(".lbl").forEach((l) => fitLabel(l, L()));
    } else if (dtab === "stock") {
      dtools.innerHTML = `<input class="lx-in" type="search" placeholder="Référence, description, boîtier…" value="${esc(stockQuery)}" style="width:260px" data-q>`;
      const q = norm(stockQuery);
      const list = (stock || []).filter((c) => !q || norm(`${c.description} ${c.lcsc_part_number} ${c.manufacture_part_number} ${c.package} ${c.category}`).includes(q)).slice(0, 90);
      const wrap = document.createElement("div");
      wrap.className = "lx-rows";
      wrap.innerHTML = list.map((c) => `<div class="lx-row" data-cid="${c.id}"><i style="background:${c.category_color}"></i><span>${esc(c.description || "—")}</span><span class="mono">${esc(c.lcsc_part_number || "")}</span></div>`).join("")
        || '<span class="lx-empty">Aucun composant.</span>';
      dbody.appendChild(wrap);
      dtools.querySelector("input").addEventListener("input", (e) => { stockQuery = e.target.value; const pos = e.target.selectionStart; renderData(); const i = dtools.querySelector("input"); i.focus(); i.setSelectionRange(pos, pos); });
    } else if (dtab === "tray") {
      dtools.innerHTML = `<select class="lx-in" data-tray style="width:280px"><option value="">Choisir un plateau…</option>${data.trays.map((t) => `<option value="${t.id}"${String(t.id) === String(opts.tray || "") ? " selected" : ""}>${esc(t.label)} (${t.count})</option>`).join("")}</select>`;
      if (!trayComps.length) dbody.innerHTML = '<span class="lx-empty">Choisis un plateau pour voir l\'étiquette de chacun de ses composants.</span>';
      trayComps.forEach((c) => dbody.appendChild(card(c, null, `${c.location || ""} · ${c.description || ""}`)));
      dbody.querySelectorAll(".lbl").forEach((l) => fitLabel(l, L()));
      dtools.querySelector("select").addEventListener("change", async (e) => {
        opts.tray = e.target.value; saveOpts();
        trayComps = e.target.value ? await fetch(`${data.componentsUrl}?tray=${e.target.value}`).then((r) => r.json()).catch(() => []) : [];
        trayComps.forEach((c) => { if (!samples.some((s) => s.id === c.id)) samples.push(c); });
        renderData();
      });
      if (opts.tray && !trayComps.length && !renderData.loading) { renderData.loading = true; dtools.querySelector("select").dispatchEvent(new Event("change")); setTimeout(() => { renderData.loading = false; }, 0); }
    }
  }
  dbody.addEventListener("click", (e) => { const r = e.target.closest(".lx-row"); if (r) showComponent(Number(r.dataset.cid)); });

  /* ═════════ Vérification sur tout le stock ═════════ */
  let checkTimer = null, checkRun = 0;
  const measure = document.createElement("div");
  measure.className = "lx-measure";
  document.body.appendChild(measure);
  function scheduleCheck() { clearTimeout(checkTimer); checkTimer = setTimeout(runCheck, 600); }
  async function runCheck() {
    const run = ++checkRun;
    if (!stock) { stock = await fetch(data.stockUrl).then((r) => r.json()).catch(() => []); if (!swEl.hidden) renderSwatches(); }
    const lay = L();
    const textual = lay.blocks.filter((b) => !b.hidden && (b.type === "text" || b.type === "badge"));
    const light = { ...lay, blocks: textual };
    const res = { ok: [], shrunk: [], truncated: [], empty: [] };
    for (let i = 0; i < stock.length; i += 40) {
      if (run !== checkRun) return;
      for (const c of stock.slice(i, i + 40)) {
        let worst = "ok", why = "";
        if (textual.length) {
          const lab = renderLabel(light, c, {});
          measure.replaceChildren(lab);
          const st = fitLabel(lab, light);
          const bad = Object.entries(st).find(([, v]) => v === "truncated"), mid = Object.entries(st).find(([, v]) => v === "shrunk");
          if (bad) { worst = "truncated"; why = blockName(byId(bad[0], lay) || {}); }
          else if (mid) { worst = "shrunk"; why = blockName(byId(mid[0], lay) || {}); }
          else {
            const empty = textual.find((b) => b.field !== "custom" && !b.hide_empty && visibleFor(b, c) && !blockText(b, c));
            if (empty) { worst = "empty"; why = blockName(empty); }
          }
        }
        res[worst].push({ id: c.id, description: c.description, why });
      }
      await new Promise((r) => requestAnimationFrame(r));
    }
    measure.replaceChildren();
    lastCheck = res;
    const total = stock.length || 1;
    const bar = $(".lx-health__bar").children;
    bar[0].style.width = (res.ok.length + res.empty.length) / total * 100 + "%";
    bar[1].style.width = res.shrunk.length / total * 100 + "%";
    bar[2].style.width = res.truncated.length / total * 100 + "%";
    $('[data-st="health"]').innerHTML = `Sur ton stock : <b style="color:var(--ok)">${res.ok.length} parfaites</b> · <b style="color:var(--warn)">${res.shrunk.length} réduites</b> · <b style="color:var(--danger)">${res.truncated.length} coupées</b>${res.empty.length ? ` · ${res.empty.length} champ${res.empty.length > 1 ? "s" : ""} vide${res.empty.length > 1 ? "s" : ""}` : ""}`;
    if (dtab === "bench") renderData();
  }

  /* ═════════ Export, import, impression ═════════ */
  const download = (url, name) => { const a = document.createElement("a"); a.href = url; a.download = name; a.click(); };
  const slug = () => members[ai].name.normalize("NFD").replace(/[^\w]+/g, "-").replace(/^-|-$/g, "").toLowerCase() || "etiquette";
  function exportJSON() {
    const blob = new Blob([JSON.stringify({ name: members[ai].name, layout: L() }, null, 2)], { type: "application/json" });
    download(URL.createObjectURL(blob), slug() + ".json");
  }
  async function exportPNG() {
    if (!window.html2canvas) return toast("Export PNG indisponible");
    const lab = renderLabel(L(), comp(), {});
    measure.replaceChildren(lab); fitLabel(lab, L());
    const canvas = await window.html2canvas(lab, { scale: 8, backgroundColor: null, logging: false });
    measure.replaceChildren();
    download(canvas.toDataURL("image/png"), slug() + ".png");
  }
  $("[data-le-import-file]").addEventListener("change", async (e) => {
    const file = e.target.files[0]; e.target.value = "";
    if (!file) return;
    try {
      const json = JSON.parse(await file.text());
      const next = json.layout || json;
      if (!next.canvas || !Array.isArray(next.blocks)) throw new Error();
      applyLayout(next, "Modèle importé");
    } catch { toast("Ce fichier n'est pas un modèle d'étiquette."); }
  });
  async function printNow() {
    await flush();
    const faces = data.familyName && /^Face avant/.test(data.familyName);
    location.href = `${data.printUrl}?model=${faces ? (/12/.test(data.familyName) ? "faces12" : "faces29") : members[ai].id}`;
  }
  $("[data-le-print]").addEventListener("click", (e) => { e.preventDefault(); printNow(); });

  /* ═════════ Toast (avec Annuler) ═════════ */
  const toastEl = $("[data-le-toast]");
  let toastTimer = null;
  function toast(msg, withUndo) {
    $("[data-le-toast-msg]").textContent = msg;
    $("[data-le-toast-undo]").hidden = !withUndo;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastEl.hidden = true; }, 4500);
  }
  $("[data-le-toast-undo]").addEventListener("click", () => { toastEl.hidden = true; undo(); });

  /* ═════════ Démarrage ═════════ */
  $("[data-lx-data]").classList.toggle("is-collapsed", !opts.data);
  renderMenus();
  renderSampleName();
  renderData();
  renderSwatches();
  afterChange.init = true;
  $('[data-lx-cmd="undo"]').disabled = true;
  $('[data-lx-cmd="redo"]').disabled = true;
  requestAnimationFrame(() => {
    fitZoom();
    renderAll();
    scheduleCheck();
  });
  let resizeT = null;
  new ResizeObserver(() => { clearTimeout(resizeT); resizeT = setTimeout(() => { renderWorld(); }, 60); }).observe(ws);
}
