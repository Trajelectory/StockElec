/* Glisser-déposer générique basé sur les Pointer Events.

   Pourquoi pas le drag & drop HTML5 : il ne fonctionne pas sur les <button>
   dans Firefox, pas du tout au doigt, et ne permet pas d'afficher un
   « fantôme » propre. Ici :
   - souris / stylet : le glisser démarre après quelques pixels de mouvement
     (un simple clic reste un clic) ;
   - doigt : appui long (~280 ms) puis glisser, pour ne pas voler le
     défilement de la page ;
   - défilement automatique près des bords du conteneur et de la fenêtre ;
   - Échap annule.

   pointerDrag(root, {
     handle:  sélecteur des éléments déplaçables (délégation sur root),
     target:  sélecteur des zones de dépôt,
     scroller: élément défilant à faire défiler près des bords (optionnel),
     start(el)            → charge utile, ou null pour refuser,
     ghost(payload)       → élément affiché sous le pointeur,
     over(targetEl|null, payload) → appelé à chaque changement de cible,
     drop(targetEl|null, payload),
     end(payload)         → toujours appelé à la fin (nettoyage),
   })
   Renvoie { isDragging() }. */

const MOUSE_THRESHOLD = 5;
const TOUCH_DELAY = 280;
const TOUCH_SLOP = 8;
const EDGE = 48;

export function pointerDrag(root, opts) {
  let pending = null;   // appui en cours, glisser pas encore démarré
  let drag = null;      // glisser actif
  let swallowClick = false;

  root.addEventListener("pointerdown", (e) => {
    if (drag || e.button !== 0) return;
    const el = e.target.closest(opts.handle);
    if (!el || !root.contains(el)) return;
    pending = { el, id: e.pointerId, x: e.clientX, y: e.clientY, touch: e.pointerType === "touch", timer: null };
    if (pending.touch) pending.timer = setTimeout(() => begin(pending.x, pending.y), TOUCH_DELAY);
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
    window.addEventListener("pointercancel", onCancel);
  });

  function begin(x, y) {
    const p = pending;
    if (!p) return;
    pending = null;
    clearTimeout(p.timer);
    const payload = opts.start(p.el);
    if (payload == null) { unbind(); return; }
    const ghost = opts.ghost(payload);
    ghost.classList.add("pd-ghost");
    document.body.appendChild(ghost);
    drag = { payload, ghost, el: p.el, target: null, x, y, raf: 0 };
    document.documentElement.classList.add("pd-dragging");
    document.addEventListener("touchmove", blockTouchScroll, { passive: false });
    document.addEventListener("keydown", onKey, true);
    place(x, y);
    autoscroll();
  }

  function onMove(e) {
    if (pending && e.pointerId === pending.id) {
      const d = Math.hypot(e.clientX - pending.x, e.clientY - pending.y);
      if (pending.touch) {
        if (d > TOUCH_SLOP) { clearTimeout(pending.timer); pending = null; unbind(); }
        return;
      }
      if (d > MOUSE_THRESHOLD) begin(e.clientX, e.clientY);
      return;
    }
    if (!drag) return;
    e.preventDefault();
    place(e.clientX, e.clientY);
  }

  function place(x, y) {
    drag.x = x; drag.y = y;
    drag.ghost.style.transform = `translate(${x + 12}px, ${y + 10}px)`;
    const hit = document.elementFromPoint(x, y);
    const target = hit ? hit.closest(opts.target) : null;
    if (target !== drag.target) { drag.target = target; opts.over(target, drag.payload); }
  }

  function onUp(e) {
    if (pending) { clearTimeout(pending.timer); pending = null; unbind(); return; }
    if (!drag) return;
    place(e.clientX, e.clientY);
    const { target, payload } = drag;
    finish();
    swallowClick = true;
    setTimeout(() => { swallowClick = false; }, 0);
    opts.drop(target, payload);
  }

  function onCancel() {
    if (pending) { clearTimeout(pending.timer); pending = null; unbind(); return; }
    if (drag) finish();
  }

  function onKey(e) {
    if (e.key === "Escape" && drag) { e.preventDefault(); e.stopPropagation(); finish(); }
  }

  function finish() {
    const d = drag;
    drag = null;
    cancelAnimationFrame(d.raf);
    d.ghost.remove();
    document.documentElement.classList.remove("pd-dragging");
    document.removeEventListener("touchmove", blockTouchScroll);
    document.removeEventListener("keydown", onKey, true);
    unbind();
    opts.over(null, d.payload);
    opts.end?.(d.payload);
  }

  function unbind() {
    window.removeEventListener("pointermove", onMove);
    window.removeEventListener("pointerup", onUp);
    window.removeEventListener("pointercancel", onCancel);
  }

  function blockTouchScroll(e) { if (drag) e.preventDefault(); }

  // Défilement automatique : conteneur de la grille puis fenêtre.
  function autoscroll() {
    if (!drag) return;
    const { x, y } = drag;
    const speed = (dist) => Math.ceil((EDGE - dist) / 4);
    let moved = false;
    const sc = opts.scroller;
    if (sc) {
      const r = sc.getBoundingClientRect();
      if (y > r.top && y < r.bottom) {
        if (x < r.left + EDGE && x > r.left - EDGE) { sc.scrollLeft -= speed(x - r.left); moved = true; }
        else if (x > r.right - EDGE && x < r.right + EDGE) { sc.scrollLeft += speed(r.right - x); moved = true; }
      }
    }
    if (y < EDGE) { window.scrollBy(0, -speed(y)); moved = true; }
    else if (y > window.innerHeight - EDGE) { window.scrollBy(0, speed(window.innerHeight - y)); moved = true; }
    if (moved) place(x, y);
    drag.raf = requestAnimationFrame(autoscroll);
  }

  // Le clic qui suit un glisser ne doit pas ouvrir de popup.
  root.addEventListener("click", (e) => {
    if (swallowClick) { e.preventDefault(); e.stopImmediatePropagation(); swallowClick = false; }
  }, true);

  return { isDragging: () => !!drag };
}
