/* Fiche composant : agrandissement du brochage / de l'empreinte dans un modal.

   Les SVG affichés dans la fiche sont clonés dans le modal (pas de requête).
   Le zoom et le déplacement modifient directement le viewBox du SVG : le
   rendu reste vectoriel et net quel que soit le niveau de zoom.
   Ctrl/Cmd/clic molette sur la vignette : ouverture classique dans un onglet. */

const MIN_ZOOM = 0.5;
const MAX_ZOOM = 40;

export function initCadModal() {
  const root = document.querySelector("[data-cad]");
  const modal = document.querySelector("[data-cad-modal]");
  if (!root || !modal) return;

  const canvas = modal.querySelector("[data-cad-canvas]");
  const tabs = [...modal.querySelectorAll("[data-cad-tab]")];
  const legend = modal.querySelector("[data-cad-legend]");
  const fpName = modal.querySelector("[data-cad-fpname]");
  const pct = modal.querySelector("[data-cad-pct]");
  const closeBtn = modal.querySelector("[data-cad-close]");

  const sources = {
    pinout: root.querySelector('[data-cad-open="pinout"] > svg'),
    footprint: root.querySelector('[data-cad-open="footprint"] > svg'),
  };

  let svg = null;        // SVG affiché
  let fitBox = null;     // viewBox "ajusté" (zoom 100 %)
  let vb = null;         // viewBox courant [x, y, w, h]
  let lastFocus = null;

  /* ---------- viewBox ---------- */
  const applyVB = () => {
    svg.setAttribute("viewBox", vb.map((v) => v.toFixed(3)).join(" "));
    if (pct) pct.textContent = `${Math.round((fitBox[2] / vb[2]) * 100)} %`;
  };

  function fit() {
    if (!svg) return;
    const r = canvas.getBoundingClientRect();
    if (!r.width || !r.height) return;
    const [x, y, w, h] = svg.dataset.base.split(" ").map(Number);
    // marge + même proportion que le canevas : la conversion écran -> SVG est exacte
    let W = w * 1.08, H = h * 1.08;
    if (W / H < r.width / r.height) W = H * (r.width / r.height);
    else H = W / (r.width / r.height);
    fitBox = [x + w / 2 - W / 2, y + h / 2 - H / 2, W, H];
    vb = fitBox.slice();
    applyVB();
  }

  function zoomAt(clientX, clientY, factor) {
    if (!svg) return;
    const r = canvas.getBoundingClientRect();
    const zoom = fitBox[2] / (vb[2] / factor);
    if (zoom < MIN_ZOOM || zoom > MAX_ZOOM) return;
    const fx = (clientX - r.left) / r.width;
    const fy = (clientY - r.top) / r.height;
    const px = vb[0] + fx * vb[2], py = vb[1] + fy * vb[3];
    vb[2] /= factor; vb[3] /= factor;
    vb[0] = px - fx * vb[2]; vb[1] = py - fy * vb[3];
    applyVB();
  }

  const zoomCenter = (factor) => {
    const r = canvas.getBoundingClientRect();
    zoomAt(r.left + r.width / 2, r.top + r.height / 2, factor);
  };

  /* ---------- vues ---------- */
  function show(view) {
    const src = sources[view];
    if (!src) return;
    svg = src.cloneNode(true);
    const base = src.getAttribute("viewBox");
    svg.dataset.base = base;
    svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
    // garde la police du SVG, mais libère la taille imposée dans la fiche
    svg.style.width = "100%";
    svg.style.height = "100%";
    svg.style.maxWidth = "none";
    svg.style.display = "block";
    canvas.replaceChildren(svg);
    tabs.forEach((t) => {
      const on = t.dataset.cadTab === view;
      t.classList.toggle("is-on", on);
      t.setAttribute("aria-selected", on ? "true" : "false");
    });
    if (legend) legend.hidden = view !== "pinout";
    if (fpName) fpName.hidden = view !== "footprint";
    fit();
  }

  function open(view) {
    lastFocus = document.activeElement;
    modal.hidden = false;
    document.body.style.overflow = "hidden";
    show(view);              // après l'affichage : le canevas a une taille
    closeBtn?.focus();
  }

  function close() {
    modal.hidden = true;
    document.body.style.overflow = "";
    canvas.replaceChildren();
    svg = null;
    lastFocus?.focus?.();
  }

  /* ---------- ouverture depuis la fiche ---------- */
  root.querySelectorAll("[data-cad-open]").forEach((a) => {
    a.addEventListener("click", (e) => {
      if (e.ctrlKey || e.metaKey || e.shiftKey || e.button === 1) return; // onglet
      e.preventDefault();
      open(a.dataset.cadOpen);
    });
  });

  /* ---------- commandes du modal ---------- */
  closeBtn?.addEventListener("click", close);
  modal.addEventListener("click", (e) => { if (e.target === modal) close(); });
  tabs.forEach((t) => t.addEventListener("click", () => show(t.dataset.cadTab)));
  modal.querySelectorAll("[data-cad-zoom]").forEach((b) => b.addEventListener("click", () => {
    const a = b.dataset.cadZoom;
    if (a === "in") zoomCenter(1.25);
    else if (a === "out") zoomCenter(1 / 1.25);
    else fit();
  }));

  canvas.addEventListener("wheel", (e) => {
    e.preventDefault();
    zoomAt(e.clientX, e.clientY, e.deltaY < 0 ? 1.15 : 1 / 1.15);
  }, { passive: false });

  let drag = null;
  canvas.addEventListener("pointerdown", (e) => {
    if (!svg) return;
    drag = { x: e.clientX, y: e.clientY };
    canvas.setPointerCapture(e.pointerId);
    canvas.classList.add("is-grabbing");
  });
  canvas.addEventListener("pointermove", (e) => {
    if (!drag) return;
    const r = canvas.getBoundingClientRect();
    vb[0] -= ((e.clientX - drag.x) / r.width) * vb[2];
    vb[1] -= ((e.clientY - drag.y) / r.height) * vb[3];
    drag = { x: e.clientX, y: e.clientY };
    applyVB();
  });
  const endDrag = () => { drag = null; canvas.classList.remove("is-grabbing"); };
  canvas.addEventListener("pointerup", endDrag);
  canvas.addEventListener("pointercancel", endDrag);
  canvas.addEventListener("dblclick", fit);

  document.addEventListener("keydown", (e) => {
    if (modal.hidden) return;
    if (e.key === "Escape") { close(); return; }
    if (e.target.closest("input, textarea")) return;
    if (e.key === "+" || e.key === "=") zoomCenter(1.25);
    else if (e.key === "-" || e.key === "_") zoomCenter(1 / 1.25);
    else if (e.key === "0") fit();
    else if (e.key === "Tab") {
      // garde le focus dans le modal
      const f = [...modal.querySelectorAll("button:not([disabled]), a[href]")];
      if (!f.length) return;
      const i = f.indexOf(document.activeElement);
      if (e.shiftKey && i <= 0) { e.preventDefault(); f[f.length - 1].focus(); }
      else if (!e.shiftKey && i === f.length - 1) { e.preventDefault(); f[0].focus(); }
    }
  });

  window.addEventListener("resize", () => { if (!modal.hidden) fit(); });
}
