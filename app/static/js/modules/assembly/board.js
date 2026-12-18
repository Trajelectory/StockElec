/* La carte à l'écran : pistes, empreintes, pièce en cours, broche 1, loupe.

   Le dessin est fait une fois ; ensuite on ne change que des classes.
   La loupe réutilise le même dessin (<use>), zoomé sur la référence en cours. */

import { esc, svgEl } from "./util.js";

export function createBoard(ctx) {
  const { root, store, $ } = ctx;
  const { st, byId } = store;
  const host = $("[data-board]");
  const loupe = { box: $("[data-loupe]"), svg: $("[data-loupe-svg]"), cap: $("[data-loupe-cap]"), foot: $("[data-loupe-foot]") };

  const view = { side: "F", show: "current", follow: false, loupe: true };
  let board = null, svg = null, scene = null, marks = null, labels = null;
  let vb = null, home = null;
  const fps = new Map();                   // réf. → {g, f}
  const lineOfRef = {};
  store.lines.forEach((l) => l.refs.forEach((r) => { lineOfRef[r] = l.id; }));

  /* ───────── Chargement ───────── */
  let loading = null;
  function load() {
    if (loading) return loading;
    const meta = store.data.board;
    if (!meta.has) {
      host.innerHTML = `<div class="asm-board__empty"><b>Pas de carte à afficher</b>
        <span class="asm-muted">Ajoute le <code>.kicad_pcb</code> du projet (ou son fichier de placement) à ses fichiers : la pièce en cours s'allumera sur la carte.</span>
        <a class="btn btn--ghost btn--sm" href="${esc(root.dataset.filesUrl)}">Ajouter le fichier</a></div>`;
      loading = Promise.resolve();
      return loading;
    }
    loading = fetch(root.dataset.boardUrl).then((r) => r.json()).then((j) => {
      if (!j.ok) { host.innerHTML = `<p class="asm-board__empty asm-muted">Le fichier ${esc(meta.name)} n'a pas pu être lu.</p>`; return; }
      board = j.board;
      $("[data-board-src]").textContent = board.kind === "pcb" ? `${meta.name} · molette = zoom · double-clic = tout voir` : `positions lues dans ${meta.name}`;
      build();
      paint();
    }).catch(() => { host.innerHTML = `<p class="asm-board__empty asm-muted">Erreur réseau : carte non chargée.</p>`; });
    return loading;
  }

  /* ───────── Dessin ───────── */
  function pad(p, parent) {
    const [x, y, w, h, ang, shape, drill, tht, rr] = p;
    let n;
    if (shape === "circle") n = svgEl("circle", { cx: x, cy: y, r: w / 2 }, parent);
    else {
      const r = shape === "oval" ? Math.min(w, h) / 2 : shape === "roundrect" ? rr * Math.min(w, h) : 0;
      n = svgEl("rect", { x: x - w / 2, y: y - h / 2, width: w, height: h, rx: r, ry: r, transform: ang ? `rotate(${-ang} ${x} ${y})` : "" }, parent);
    }
    n.setAttribute("class", tht ? "pad pad--tht" : "pad");
    if (drill) svgEl("circle", { cx: x, cy: y, r: drill / 2, class: "drill" }, parent);
  }

  function build() {
    const [x0, y0, x1, y1] = board.bounds;
    const m = Math.max(x1 - x0, y1 - y0) * 0.04;
    home = { x: x0 - m, y: y0 - m, w: x1 - x0 + 2 * m, h: y1 - y0 + 2 * m };
    vb = { ...home };
    host.innerHTML = "";
    svg = svgEl("svg", { class: "asm-svg", preserveAspectRatio: "xMidYMid meet" }, host);
    scene = svgEl("g", { id: "asm-scene", class: "asm-scene" }, svg);   // repris par la loupe
    const layer = (cls) => svgEl("g", { class: cls }, scene);
    for (const side of ["B", "F"]) {
      const t = board.tracks[side];
      const g = layer(`tracks tracks--${side}`);
      // une épaisseur moyenne suffit pour l'aperçu, et un seul chemin reste léger
      if (t.length) svgEl("path", { d: t.map(([a, b, c, d]) => `M${a} ${b}L${c} ${d}`).join(""), "stroke-width": t.reduce((s, x) => s + x[4], 0) / t.length }, g);
    }
    const vias = layer("vias");
    board.vias.forEach(([x, y, d]) => svgEl("circle", { cx: x, cy: y, r: d / 2 }, vias));
    const edge = layer("edge");
    board.outline.forEach((d) => svgEl("path", { d }, edge));
    const sideG = { F: layer("fps fps--F"), B: layer("fps fps--B") };
    sideG.B.parentNode.insertBefore(sideG.B, sideG.F);
    fps.clear();
    board.footprints.forEach((f) => {
      const g = svgEl("g", { class: "fp", "data-ref": f.ref }, sideG[f.side]);
      const [a, b, c, d] = f.bbox;
      svgEl("rect", { x: a, y: b, width: c - a, height: d - b, class: "fp__box" }, g);
      f.pads.forEach((p) => pad(p, g));
      if (!f.pads.length) svgEl("circle", { cx: f.x, cy: f.y, r: 0.6, class: "pad" }, g);
      if (f.ref) fps.set(f.ref.toUpperCase(), { g, f });
    });
    marks = layer("marks");                                   // broche 1 de la pièce en cours
    labels = svgEl("g", { class: "labels" }, svg);           // hors de la scène : pas de texte géant dans la loupe
    loupe.svg.innerHTML = "";
    svgEl("use", { href: "#asm-scene" }, loupe.svg);
    applySide();
    setViewBox();
    bindPanZoom();
  }

  /* ───────── Vue ───────── */
  const mirrorX = (x) => (view.side === "B" ? board.bounds[0] + board.bounds[2] - x : x);
  const setViewBox = () => svg && svg.setAttribute("viewBox", `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);
  function applySide() {
    if (!svg) return;
    const [x0, , x1] = board.bounds;
    scene.setAttribute("transform", view.side === "B" ? `translate(${x0 + x1} 0) scale(-1 1)` : "");
    scene.classList.toggle("is-bottom", view.side === "B");
  }
  function setSide(side) {
    view.side = side;
    root.querySelectorAll("[data-side]").forEach((b) => b.classList.toggle("is-on", b.dataset.side === side));
    applySide();
    paint();
  }

  /** Boîte englobante (repère écran, miroir compris) de quelques références. */
  function boxOf(refs) {
    const boxes = refs.map((r) => fps.get(r)?.f.bbox).filter(Boolean);
    if (!boxes.length) return null;
    let [a, b, c, d] = [Math.min(...boxes.map((x) => x[0])), Math.min(...boxes.map((x) => x[1])), Math.max(...boxes.map((x) => x[2])), Math.max(...boxes.map((x) => x[3]))];
    if (view.side === "B") [a, c] = [mirrorX(c), mirrorX(a)];
    return [a, b, c, d];
  }
  function focus() {
    const l = byId[st.cursor.line];
    const box = svg && l && boxOf(l.refs);
    if (!box) { if (svg) { vb = { ...home }; setViewBox(); } return; }
    const [a, b, c, d] = box;
    const w = Math.max(c - a, home.w / 5) * 1.8, h = Math.max(d - b, home.h / 5) * 1.8;
    vb = { x: (a + c) / 2 - w / 2, y: (b + d) / 2 - h / 2, w, h };
    setViewBox();
  }

  /* ───────── Mise à jour (à chaque geste) ───────── */
  function paint() {
    if (!svg) { paintLoupe(); return; }
    const cur = byId[st.cursor.line];
    const board_ = st.cursor.board;
    const curRefs = new Set(cur ? cur.refs : []);
    if (cur && cur.on_board && cur.side !== view.side && fps.has(cur.refs[0])) { setSide(cur.side); return; }

    fps.forEach(({ g }, ref) => {
      const l = byId[lineOfRef[ref]];
      let cls = "fp";
      if (!l) cls += " is-orphan";
      if (curRefs.has(ref)) {
        cls += ref === st.cursor.ref ? " is-now" : store.isDone(cur, board_, ref) ? " is-done-ref" : " is-current";
      } else if (l && view.show !== "current") {
        cls += store.lineDoneOn(l, board_) ? " is-done" : st.missing.has(l.id) ? " is-missing" : " is-left";
      }
      g.setAttribute("class", cls);
    });

    // Repère sur la pastille 1 des références de la ligne en cours
    marks.innerHTML = "";
    if (cur?.orient.mark) {
      cur.refs.forEach((ref) => {
        const f = fps.get(ref)?.f;
        if (!f?.pin1) return;
        const [x, y] = f.pin1;
        const r = Math.max(0.18, Math.min(0.5, Math.min(f.bbox[2] - f.bbox[0], f.bbox[3] - f.bbox[1]) * 0.12));
        svgEl("circle", { cx: x, cy: y, r, class: "pin1" }, marks);
      });
    }

    // Étiquettes des références en cours
    labels.innerHTML = "";
    curRefs.forEach((ref) => {
      const f = fps.get(ref)?.f;
      if (!f) return;
      const [a, b, c] = f.bbox;
      const size = Math.max(vb.w / 160, Math.min(vb.w / 70, Math.max(c - a, f.bbox[3] - b) * 0.7));
      const t = svgEl("text", { x: mirrorX((a + c) / 2), y: b - size * 0.3, "font-size": size,
        class: `label ${ref === st.cursor.ref ? "label--now" : store.isDone(cur, board_, ref) ? "label--done" : ""}` }, labels);
      t.textContent = ref;
    });
    if (view.follow) focus();
    paintLoupe();
  }

  function paintLoupe() {
    const l = byId[st.cursor.line];
    const f = l && fps.get(st.cursor.ref)?.f;
    const show = view.loupe && svg && board.kind === "pcb" && f && st.phase === "solder";
    loupe.box.hidden = !show;
    if (!show) return;
    const box = boxOf([st.cursor.ref]);
    const [a, b, c, d] = box;
    const size = Math.max(c - a, d - b) * 2.2 + 1.5;
    loupe.svg.setAttribute("viewBox", `${(a + c) / 2 - size * 0.65} ${(b + d) / 2 - size / 2} ${size * 1.3} ${size}`);
    loupe.cap.textContent = `LOUPE · ${st.cursor.ref}`;
    const mark = l.orient.mark;
    loupe.foot.innerHTML = !mark ? esc(l.orient.title)
      : f.pin1 ? `<i class="asm-pin1"></i> pastille 1${mark === "K" ? " = cathode" : mark === "+" ? " = +" : ""}` : esc(l.orient.title);
  }

  /* ───────── Souris ───────── */
  function bindPanZoom() {
    const toBoard = (cx, cy) => { const pt = svg.createSVGPoint(); pt.x = cx; pt.y = cy; return pt.matrixTransform(svg.getScreenCTM().inverse()); };
    svg.addEventListener("wheel", (e) => {
      e.preventDefault();
      const p = toBoard(e.clientX, e.clientY);
      const k = e.deltaY > 0 ? 1.18 : 1 / 1.18;
      const w = Math.min(home.w * 3, Math.max(home.w / 60, vb.w * k));
      const ratio = w / vb.w;
      vb = { x: p.x - (p.x - vb.x) * ratio, y: p.y - (p.y - vb.y) * ratio, w, h: vb.h * ratio };
      setViewBox();
      paint();
    }, { passive: false });
    let drag = null;
    svg.addEventListener("pointerdown", (e) => { drag = { x: e.clientX, y: e.clientY, v: { ...vb }, moved: false }; svg.setPointerCapture(e.pointerId); });
    svg.addEventListener("pointermove", (e) => {
      if (!drag) { tip(e); return; }
      const s = vb.w / svg.clientWidth;
      const dx = e.clientX - drag.x, dy = e.clientY - drag.y;
      if (Math.abs(dx) + Math.abs(dy) > 3) drag.moved = true;
      vb = { ...drag.v, x: drag.v.x - dx * s, y: drag.v.y - dy * s };
      setViewBox();
    });
    svg.addEventListener("pointerup", (e) => {
      const was = drag;
      drag = null;
      if (!was || was.moved) return;
      const g = document.elementFromPoint(e.clientX, e.clientY)?.closest?.(".fp");
      const ref = (g?.dataset.ref || "").toUpperCase();
      const lid = lineOfRef[ref];
      if (!lid) return;
      if (lid === st.cursor.line) store.actions.toggleRef(lid, ref);   // clic sur une réf. de la ligne en cours : soudée / pas soudée
      else store.actions.selectLine(lid);
    });
    svg.addEventListener("pointerleave", () => { $("[data-tip]").hidden = true; });
    svg.addEventListener("dblclick", () => { vb = { ...home }; setViewBox(); paint(); });
  }
  function tip(e) {
    const t = $("[data-tip]");
    const g = e.target.closest?.(".fp");
    if (!g) { t.hidden = true; return; }
    const ref = (g.dataset.ref || "").toUpperCase();
    const l = byId[lineOfRef[ref]];
    const f = fps.get(ref)?.f;
    t.hidden = false;
    t.innerHTML = `<b class="mono">${esc(ref)}</b> ${esc(l ? l.name : f?.value || "")}${l ? (store.isDone(l, st.cursor.board, ref) ? ` <span class="asm-ok">✓ soudée</span>` : "") : ` <span class="asm-muted">hors nomenclature</span>`}`;
    const r = host.getBoundingClientRect();
    t.style.left = `${e.clientX - r.left + 14}px`;
    t.style.top = `${e.clientY - r.top + 60}px`;
  }

  /* ───────── Boutons de la barre ───────── */
  root.querySelectorAll("[data-side]").forEach((b) => b.addEventListener("click", () => setSide(b.dataset.side)));
  root.querySelectorAll("[data-show]").forEach((b) => b.addEventListener("click", () => {
    view.show = b.dataset.show;
    root.querySelectorAll("[data-show]").forEach((x) => x.classList.toggle("is-on", x === b));
    paint();
  }));
  const followBtn = $("[data-follow]");
  followBtn.addEventListener("click", () => {
    view.follow = !view.follow;
    followBtn.classList.toggle("is-on", view.follow);
    if (view.follow) focus(); else if (svg) { vb = { ...home }; setViewBox(); }
    paint();
  });
  const loupeBtn = $("[data-loupe-toggle]");
  function toggleLoupe() {
    view.loupe = !view.loupe;
    loupeBtn.classList.toggle("is-on", view.loupe);
    paintLoupe();
  }
  loupeBtn.addEventListener("click", toggleLoupe);

  return { load, paint, flip: () => setSide(view.side === "F" ? "B" : "F"), toggleLoupe };
}
