/* Page d'accueil des projets : recherche, filtre par statut, tri, et vue
   « Avancement » où l'on glisse une carte d'une colonne à l'autre pour
   changer le statut du projet. */
import { pointerDrag } from "./pointer-drag.js";

const store = {
  get(k) { try { return localStorage.getItem(k); } catch { return null; } },
  set(k, v) { try { localStorage.setItem(k, v); } catch { /* indisponible */ } },
};

export function initProjectList() {
  const root = document.querySelector("[data-pjl]");
  if (!root) return;
  const $ = (s) => root.querySelector(s);
  const $$ = (s) => [...root.querySelectorAll(s)];
  const cards = $("[data-pjl-cards]"), board = $("[data-pjl-board]");
  if (!cards) return;

  let status = "", query = "", view = store.get("pjl-view") === "board" ? "board" : "cards";

  function apply() {
    // un projet multi-cartes porte les statuts de toutes ses cartes (séparés par des espaces) + « __system »
    const visible = (el) => (!status || el.dataset.status.split(" ").includes(status) || view === "board")
      && (!query || el.dataset.search.includes(query));
    let shown = 0;
    $$("[data-pjl-item]").forEach((el) => {
      const ok = visible(el);
      el.hidden = !ok;
      if (ok && el.closest(view === "board" ? "[data-pjl-board]" : "[data-pjl-cards]")) shown++;
    });
    $$("[data-col]").forEach((col) => {
      col.querySelector("[data-col-count]").textContent = col.querySelectorAll("[data-pjl-item]:not([hidden])").length;
    });
    $("[data-pjl-none]").hidden = shown > 0;
  }

  function setView(v) {
    view = v;
    store.set("pjl-view", v);
    cards.hidden = v !== "cards";
    board.hidden = v !== "board";
    $("[data-pjl-board-hint]").hidden = v !== "board";
    $("[data-pjl-chips]").classList.toggle("is-disabled", v === "board");
    $$("[data-view]").forEach((b) => b.classList.toggle("is-on", b.dataset.view === v));
    apply();
  }

  $("[data-pjl-search]").addEventListener("input", (e) => { query = e.target.value.trim().toLowerCase(); apply(); });
  $("[data-pjl-chips]").addEventListener("click", (e) => {
    const b = e.target.closest("[data-status]"); if (!b) return;
    status = b.dataset.status;
    $$("[data-pjl-chips] [data-status]").forEach((x) => x.classList.toggle("is-on", x === b));
    apply();
  });
  $("[data-pjl-sort]").addEventListener("change", (e) => {
    const key = e.target.value;
    const cmp = {
      updated: (a, b) => b.dataset.updated.localeCompare(a.dataset.updated),
      name: (a, b) => a.dataset.name.localeCompare(b.dataset.name, "fr"),
      buildable: (a, b) => Number(b.dataset.buildable) - Number(a.dataset.buildable),
    }[key];
    [...cards.children].sort(cmp).forEach((c) => cards.appendChild(c));
    $$("[data-col] .pjl-col__list").forEach((list) => {
      const empty = list.querySelector(".pjl-col__empty");
      [...list.querySelectorAll("[data-pjl-item]")].sort(cmp).forEach((c) => list.insertBefore(c, empty));
    });
  });
  $$("[data-view]").forEach((b) => b.addEventListener("click", () => setView(b.dataset.view)));

  // Les liens se glissent nativement dans le navigateur : on l'empêche, le glisser est géré ici.
  board.addEventListener("dragstart", (e) => e.preventDefault());

  // Glisser une carte vers une autre colonne = changer le statut (enregistré tout de suite).
  pointerDrag(board, {
    handle: ".pjl-kcard",
    target: "[data-col]",
    start: (el) => { el.classList.add("is-dragging"); return { el }; },
    ghost({ el }) {
      const g = el.cloneNode(true);
      g.classList.add("pjl-ghost");
      g.style.width = el.offsetWidth + "px";
      return g;
    },
    over(col) {
      $$("[data-col]").forEach((c) => c.classList.toggle("is-over", c === col));
    },
    async drop(col, { el }) {
      if (!col || col.dataset.col === el.dataset.status) return;
      const prev = el.closest("[data-col]");
      col.querySelector(".pjl-col__list").insertBefore(el, col.querySelector(".pjl-col__empty"));
      el.dataset.status = col.dataset.col;
      apply();
      const r = await fetch(el.dataset.url, { method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: col.dataset.col }) }).catch(() => null);
      if (!r || !r.ok) { // retour arrière si l'enregistrement échoue
        prev.querySelector(".pjl-col__list").insertBefore(el, prev.querySelector(".pjl-col__empty"));
        el.dataset.status = prev.dataset.col;
        apply();
        return;
      }
      // La carte correspondante de la vue « Cartes » suit le nouveau statut.
      const twin = cards.querySelector(`[href="${el.getAttribute("href")}"]`);
      if (twin) {
        twin.dataset.status = col.dataset.col;
        const pill = twin.querySelector(".pjl-status");
        pill.style.setProperty("--st", getComputedStyle(col).getPropertyValue("--st"));
        pill.lastChild.textContent = col.querySelector(".pjl-col__head b").textContent;
      }
    },
    end({ el }) { el.classList.remove("is-dragging"); $$("[data-col]").forEach((c) => c.classList.remove("is-over")); },
  });

  setView(view);
}
