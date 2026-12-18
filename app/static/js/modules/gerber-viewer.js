/* Visualiseur Gerber : rendu réaliste (pcb-stackup via window.GerberStackup)
   — carte dessus/dessous composée + inspection couche par couche,
   avec zoom molette (centré curseur), déplacement flèches/glisser.
   Overlay optionnel : placement CPL superposé (clic -> surligne la ligne BOM). */

const TYPE_LABELS = {
  copper: "Cuivre", soldermask: "Masque", silkscreen: "Sérigraphie",
  solderpaste: "Pâte", outline: "Contour", drill: "Perçage", drawing: "Dessin",
};
const SIDE_LABELS = { top: "dessus", bottom: "dessous", all: "" };
const STATE_LABELS = { ok: "en stock", missing: "en manque", unlinked: "non reliée", unknown: "hors BOM" };

export function initGerberViewer() {
  const modal = document.querySelector("[data-gerber-viewer]");
  if (!modal) return;
  const canvas = modal.querySelector("[data-gv-canvas]");
  const pz = createPanZoom(canvas);

  document.querySelectorAll("[data-gerber-open]").forEach((btn) =>
    btn.addEventListener("click", () => open(btn.dataset.gerberOpen, btn.dataset.gerberName || "",
      btn.dataset.gerberCpl || "", btn.dataset.gerberCplOffsetUrl || "",
      btn.dataset.gerberCplPlacedUrl || "", modal, pz)));
  modal.querySelector("[data-gv-close]")?.addEventListener("click", () => { modal.hidden = true; });
  modal.addEventListener("click", (e) => { if (e.target === modal) modal.hidden = true; });

  // Déplacement au clavier + zoom +/- + reset, quand la fenêtre est ouverte.
  document.addEventListener("keydown", (e) => {
    if (modal.hidden) return;
    const step = 50;
    switch (e.key) {
      case "ArrowUp": pz.panBy(0, -step); break;
      case "ArrowDown": pz.panBy(0, step); break;
      case "ArrowLeft": pz.panBy(-step, 0); break;
      case "ArrowRight": pz.panBy(step, 0); break;
      case "+": case "=": pz.zoomCenter(1.2); break;
      case "-": case "_": pz.zoomCenter(1 / 1.2); break;
      case "0": pz.reset(); break;
      case "Escape": modal.hidden = true; return;
      default: return;
    }
    e.preventDefault();
  });
}

function createPanZoom(canvas) {
  const stage = document.createElement("div");
  stage.className = "gv-stage";
  canvas.appendChild(stage);
  let scale = 1, tx = 0, ty = 0;

  const apply = () => { stage.style.transform = `translate(${tx}px, ${ty}px) scale(${scale})`; };
  const reset = () => { scale = 1; tx = 0; ty = 0; apply(); };
  function zoomAt(clientX, clientY, factor) {
    const r = canvas.getBoundingClientRect();
    const px = clientX - r.left, py = clientY - r.top;
    const ns = Math.min(60, Math.max(0.2, scale * factor));
    tx = px - (px - tx) * (ns / scale);
    ty = py - (py - ty) * (ns / scale);
    scale = ns; apply();
  }
  const zoomCenter = (factor) => {
    const r = canvas.getBoundingClientRect();
    zoomAt(r.left + r.width / 2, r.top + r.height / 2, factor);
  };

  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    zoomAt(e.clientX, e.clientY, e.deltaY < 0 ? 1.15 : 1 / 1.15);
  }, { passive: false });

  let drag = false, lx = 0, ly = 0;
  canvas.addEventListener("pointerdown", (e) => {
    drag = true; lx = e.clientX; ly = e.clientY;
    canvas.setPointerCapture(e.pointerId); canvas.classList.add("gv-grabbing");
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!drag) return;
    tx += e.clientX - lx; ty += e.clientY - ly; lx = e.clientX; ly = e.clientY; apply();
  });
  const endDrag = () => { drag = false; canvas.classList.remove("gv-grabbing"); };
  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", endDrag);
  canvas.addEventListener("dblclick", reset);

  return { stage, reset, zoomCenter, panBy: (dx, dy) => { tx += dx; ty += dy; apply(); } };
}

/* Extrait le viewBox + le facteur user-units/mm d'un SVG pcb-stackup
   (attribut width="123.4mm" ou "4.86in" + viewBox en millièmes de cette unité). */
function parseBox(svgString) {
  let doc;
  try { doc = new DOMParser().parseFromString(svgString, "image/svg+xml"); }
  catch { return null; }
  const svg = doc.documentElement;
  if (!svg || svg.querySelector("parsererror")) return null;
  const vb = (svg.getAttribute("viewBox") || "").trim().split(/\s+/).map(Number);
  if (vb.length !== 4 || vb.some((n) => Number.isNaN(n))) return null;
  const m = (svg.getAttribute("width") || "").match(/^([\d.]+)([a-z]+)$/i);
  if (!m) return null;
  return { viewBox: vb, unit: m[2].toLowerCase(), scale: vb[2] / parseFloat(m[1]) };
}

async function open(url, name, cplUrl, cplOffsetUrl, cplPlacedUrl, modal, pz) {
  const panel = modal.querySelector("[data-gv-layers]");
  modal.querySelector("[data-gv-title]").textContent = name || "Aperçu Gerber";
  modal.hidden = false;
  msg(pz, "Rendu en cours…");
  panel.innerHTML = "";

  if (!window.GerberStackup) { msg(pz, "Bibliothèque de rendu non chargée.", true); return; }
  let data;
  try { data = await (await fetch(url)).json(); }
  catch { msg(pz, "Erreur de chargement.", true); return; }
  if (!data.ok) { msg(pz, data.error || "Erreur", true); return; }

  let stack;
  try {
    const layers = data.layers.map((L) => ({ filename: L.filename, gerber: L.content, type: L.type, side: L.side }));
    stack = await window.GerberStackup(layers);
  } catch (e) { msg(pz, "Rendu impossible : " + e.message, true); return; }

  const box = { top: parseBox(stack.top), bottom: parseBox(stack.bottom) };

  const views = [
    { id: "top", label: "Carte — dessus", svg: stack.top, side: "top" },
    { id: "bottom", label: "Carte — dessous", svg: stack.bottom, side: "bottom" },
    ...stack.layers.filter((l) => l.svg).map((l, i) => ({
      id: "L" + i, single: true,
      label: `${TYPE_LABELS[l.type] || l.type} ${SIDE_LABELS[l.side] || ""}`.trim(),
      svg: l.svg,
    })),
  ];
  const byId = Object.fromEntries(views.map((v) => [v.id, v]));

  // État de l'overlay CPL, propre à cette ouverture de la modale.
  const cpl = { rows: null, on: false, flipY: false, offset: { x: 0, y: 0 }, filter: "" };
  let current = views[0];

  function show(v) {
    setSvg(pz, v.svg, v.single);
    panel.querySelectorAll("[data-gv-view]").forEach((b) => b.classList.toggle("is-active", b.dataset.gvView === v.id));
    current = v;
    renderOverlay();
  }

  async function renderOverlay() {
    clearOverlay(pz);
    if (!cplUrl || !cpl.on || current.single) { renderList(); return; }
    const b = box[current.side];
    if (!b) { renderList(); return; }
    if (!cpl.rows) {
      try {
        const r = await (await fetch(cplUrl)).json();
        cpl.rows = r.ok ? r.rows : [];
        if (r.offset) { cpl.offset = r.offset; syncOffsetInputs(); }
        if (!r.ok) cpl.error = r.error;
      } catch { cpl.rows = []; cpl.error = "Erreur de chargement du placement."; }
    }
    const rows = (cpl.rows || []).filter((r) => r.side === current.side);
    drawOverlay(pz, b, rows, cpl.flipY);
    renderList();
  }

  function renderList() {
    const listEl = panel.querySelector("[data-gv-cpl-list]");
    const progressEl = panel.querySelector("[data-gv-cpl-progress]");
    if (!listEl) return;
    if (!cpl.on || !cpl.rows || !cpl.rows.length) { listEl.innerHTML = ""; if (progressEl) progressEl.textContent = ""; return; }
    const sideRows = cpl.rows.filter((r) => r.side === current.side);
    const q = cpl.filter.trim().toUpperCase();
    const shown = q ? sideRows.filter((r) => r.designator.toUpperCase().includes(q)) : sideRows;
    const placedCount = sideRows.filter((r) => r.placed).length;
    if (progressEl) progressEl.textContent = `${placedCount}/${sideRows.length} placés (${SIDE_LABELS[current.side] || current.side})`;
    listEl.innerHTML = shown
      .slice().sort((a, b) => a.designator.localeCompare(b.designator, undefined, { numeric: true }))
      .map((r) => `
        <label class="gv-cpl-item ${r.placed ? "is-placed" : ""}" data-cpl-item="${r.designator}">
          <input type="checkbox" data-cpl-check="${r.designator}" ${r.placed ? "checked" : ""}>
          <i class="gv-dot gv-dot--${r.state}"></i>
          <span>${r.designator}</span>
        </label>`).join("");

    listEl.querySelectorAll("[data-cpl-item]").forEach((item) => {
      const des = item.dataset.cplItem;
      item.addEventListener("mouseenter", () => pulseDot(pz, des));
      item.addEventListener("focusin", () => pulseDot(pz, des));
    });
    listEl.querySelectorAll("[data-cpl-check]").forEach((cb) => {
      cb.addEventListener("change", () => togglePlaced(cb.dataset.cplCheck, cb.checked));
    });
  }

  async function togglePlaced(designator, placed) {
    const row = (cpl.rows || []).find((r) => r.designator === designator);
    if (row) row.placed = placed;
    renderOverlayDotsOnly();
    renderList();
    if (!cplPlacedUrl) return;
    try {
      await fetch(cplPlacedUrl, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ designator, placed }),
      });
    } catch { /* l'état reste correct localement, on retentera au prochain changement */ }
  }

  function renderOverlayDotsOnly() {
    const b = box[current.side];
    if (!b || !cpl.on || current.single) return;
    const rows = (cpl.rows || []).filter((r) => r.side === current.side);
    drawOverlay(pz, b, rows, cpl.flipY);
  }

  let syncOffsetInputs = () => {};
  let offsetSaveTimer = null;
  function saveOffset(x, y) {
    if (!cplOffsetUrl) return;
    clearTimeout(offsetSaveTimer);
    offsetSaveTimer = setTimeout(async () => {
      try {
        await fetch(cplOffsetUrl, {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ x, y }),
        });
      } catch { /* tant pis, on retentera au prochain changement */ }
      cpl.rows = null; // refetch avec le nouveau décalage appliqué côté serveur
      renderOverlay();
    }, 400);
  }

  const btn = (v) => `<button type="button" class="gv-view" data-gv-view="${v.id}">${v.label}</button>`;
  const cplBlock = cplUrl ? `
    <div class="gv-grp">Placement (CPL)</div>
    <label class="gv-cpl-toggle"><input type="checkbox" data-gv-cpl-toggle> Superposer le placement</label>
    <button type="button" class="gv-view" data-gv-cpl-flip hidden>Inverser l'axe Y</button>
    <div class="gv-cpl-offset" data-gv-cpl-offset hidden>
      <span class="gv-cpl-offset__hint">Décalage si mal aligné (mm) :</span>
      <label>X <input type="number" step="0.1" value="0" data-gv-cpl-offx></label>
      <label>Y <input type="number" step="0.1" value="0" data-gv-cpl-offy></label>
    </div>
    <div class="gv-cpl-legend" data-gv-cpl-legend hidden>
      <span><i class="gv-dot gv-dot--ok"></i> en stock</span>
      <span><i class="gv-dot gv-dot--missing"></i> en manque</span>
      <span><i class="gv-dot gv-dot--unlinked"></i> non reliée</span>
      <span><i class="gv-dot gv-dot--unknown"></i> hors BOM</span>
    </div>
    <div class="gv-cpl-checklist" data-gv-cpl-checklist hidden>
      <input type="text" class="gv-cpl-search" placeholder="Filtrer (ex. R1, 10k…)" data-gv-cpl-filter>
      <div class="gv-cpl-progress" data-gv-cpl-progress></div>
      <div class="gv-cpl-list" data-gv-cpl-list></div>
    </div>` : "";

  panel.innerHTML =
    `<div class="gv-grp">Vue</div>` + views.filter((v) => !v.single).map(btn).join("") +
    `<div class="gv-grp">Couches</div>` + views.filter((v) => v.single).map(btn).join("") +
    cplBlock +
    `<div class="gv-zoom">
       <button type="button" class="gv-zbtn" data-gv-zoom="out">−</button>
       <button type="button" class="gv-zbtn" data-gv-zoom="reset">⟳</button>
       <button type="button" class="gv-zbtn" data-gv-zoom="in">+</button>
     </div>
     <div class="gv-hint">Molette : zoom · glisser ou flèches : déplacer · double-clic : réinitialiser</div>`;

  panel.querySelectorAll("[data-gv-view]").forEach((b) =>
    b.addEventListener("click", () => show(byId[b.dataset.gvView])));
  panel.querySelectorAll("[data-gv-zoom]").forEach((b) =>
    b.addEventListener("click", () => {
      const a = b.dataset.gvZoom;
      if (a === "in") pz.zoomCenter(1.2); else if (a === "out") pz.zoomCenter(1 / 1.2); else pz.reset();
    }));

  const cplToggle = panel.querySelector("[data-gv-cpl-toggle]");
  const cplFlip = panel.querySelector("[data-gv-cpl-flip]");
  const cplLegend = panel.querySelector("[data-gv-cpl-legend]");
  const cplOffsetWrap = panel.querySelector("[data-gv-cpl-offset]");
  const cplChecklist = panel.querySelector("[data-gv-cpl-checklist]");
  const cplFilter = panel.querySelector("[data-gv-cpl-filter]");
  const offX = panel.querySelector("[data-gv-cpl-offx]");
  const offY = panel.querySelector("[data-gv-cpl-offy]");
  syncOffsetInputs = () => {
    if (offX) offX.value = cpl.offset.x;
    if (offY) offY.value = cpl.offset.y;
  };
  cplToggle?.addEventListener("change", () => {
    cpl.on = cplToggle.checked;
    cplFlip.hidden = !cpl.on; cplLegend.hidden = !cpl.on;
    cplOffsetWrap.hidden = !cpl.on; cplChecklist.hidden = !cpl.on;
    renderOverlay();
  });
  cplFlip?.addEventListener("click", () => { cpl.flipY = !cpl.flipY; renderOverlay(); });
  cplFilter?.addEventListener("input", () => { cpl.filter = cplFilter.value; renderList(); });
  offX?.addEventListener("input", () => {
    cpl.offset.x = parseFloat(offX.value) || 0;
    saveOffset(cpl.offset.x, cpl.offset.y);
  });
  offY?.addEventListener("input", () => {
    cpl.offset.y = parseFloat(offY.value) || 0;
    saveOffset(cpl.offset.x, cpl.offset.y);
  });

  show(views[0]);
}

function msg(pz, text, err) {
  pz.reset();
  clearOverlay(pz);
  pz.stage.innerHTML = `<div class="gv-msg${err ? " gv-err" : ""}">${text}</div>`;
}

function clearOverlay(pz) {
  pz.stage.querySelector("[data-gv-overlay]")?.remove();
}

function setSvg(pz, svgString, single) {
  pz.stage.parentElement.classList.toggle("gv-canvas--single", !!single);
  clearOverlay(pz);
  pz.stage.innerHTML = "";
  pz.reset();
  if (single) {
    let svg = null;
    try {
      const d = new DOMParser().parseFromString(svgString, "image/svg+xml");
      if (!d.querySelector("parsererror")) svg = document.importNode(d.documentElement, true);
    } catch (e) { /* repli */ }
    if (svg) {
      svg.removeAttribute("width"); svg.removeAttribute("height");
      svg.classList.add("gv-svg"); pz.stage.appendChild(svg);
    } else { pz.stage.innerHTML = svgString; }
  } else {
    const wrap = document.createElement("div");
    wrap.className = "gv-imgwrap";
    const img = document.createElement("img");
    img.className = "gv-svg"; img.alt = "Aperçu de la carte";
    const blob = new Blob([svgString], { type: "image/svg+xml" });
    const u = URL.createObjectURL(blob);
    img.onload = () => URL.revokeObjectURL(u);
    img.src = u;
    wrap.appendChild(img);
    pz.stage.appendChild(wrap);
  }
}

/* Dessine les points de placement en surimpression de la carte composite
   (dans le même wrapper que l'image -> suit le pan/zoom automatiquement). */
function drawOverlay(pz, box, rows, flipY) {
  const wrap = pz.stage.querySelector(".gv-imgwrap");
  if (!wrap || !rows.length) return;
  const [vx, vy, vw, vh] = box.viewBox;
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("viewBox", `${vx} ${vy} ${vw} ${vh}`);
  svg.setAttribute("data-gv-overlay", "");
  svg.classList.add("gv-cpl-overlay");
  const r = Math.max(vw, vh) * 0.006;

  rows.forEach((row) => {
    const physX = box.unit === "in" ? row.x / 25.4 : row.x;
    const physY = box.unit === "in" ? row.y / 25.4 : row.y;
    const px = vx + physX * box.scale;
    // Le rendu composite retourne l'axe Y natif du Gerber (math., vers le haut)
    // pour l'afficher en écran (vers le bas) : py = 2*vy + vh - Y*scale.
    // Le bouton "Inverser l'axe Y" bascule sur l'ancienne formule directe,
    // utile si un exporteur CPL différent donne déjà du Y-écran.
    const py = flipY ? (vy + physY * box.scale) : (2 * vy + vh - physY * box.scale);
    const c = document.createElementNS("http://www.w3.org/2000/svg", "circle");
    c.setAttribute("cx", px); c.setAttribute("cy", py); c.setAttribute("r", r);
    c.setAttribute("class", `gv-cpl-dot gv-cpl-dot--${row.state}${row.placed ? " gv-cpl-dot--placed" : ""}`);
    c.setAttribute("data-designator", row.designator);
    c.setAttribute("tabindex", "0");
    const title = document.createElementNS("http://www.w3.org/2000/svg", "title");
    title.textContent = `${row.designator} — ${STATE_LABELS[row.state] || row.state}${row.placed ? " — placé" : ""}`;
    c.appendChild(title);
    c.addEventListener("click", () => {
      if (row.line_id) highlightBomLine(row.line_id);
      flashListItem(row.designator);
    });
    c.addEventListener("keydown", (e) => { if (e.key === "Enter" && row.line_id) highlightBomLine(row.line_id); });
    svg.appendChild(c);
  });
  wrap.appendChild(svg);
}

/* Fait "pulser" le point d'un désignateur sur la carte (survol depuis la checklist). */
function pulseDot(pz, designator) {
  const dot = pz.stage.querySelector(`[data-designator="${CSS.escape(designator)}"]`);
  if (!dot) return;
  dot.classList.add("gv-cpl-dot--pulse");
  setTimeout(() => dot.classList.remove("gv-cpl-dot--pulse"), 900);
}

/* Fait "clignoter" la ligne de la checklist correspondante (clic depuis la carte). */
function flashListItem(designator) {
  const panel = document.querySelector("[data-gv-layers]");
  const item = panel?.querySelector(`[data-cpl-item="${CSS.escape(designator)}"]`);
  if (!item) return;
  item.scrollIntoView({ behavior: "smooth", block: "nearest" });
  item.classList.add("gv-cpl-item--flash");
  setTimeout(() => item.classList.remove("gv-cpl-item--flash"), 1200);
}

function highlightBomLine(lineId) {
  const tr = document.querySelector(`[data-bom-region] tr[data-line="${lineId}"]`);
  if (!tr) return;
  tr.scrollIntoView({ behavior: "smooth", block: "center" });
  tr.classList.add("pj-line--flash");
  setTimeout(() => tr.classList.remove("pj-line--flash"), 1600);
}
