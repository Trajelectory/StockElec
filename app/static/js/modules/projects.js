/* Projets : branche la bonne page (liste, fiche projet, liste de commande). */
import { initProjectList } from "./project-list.js";
import { initProjectDetail } from "./project-detail.js";

export function initProjects() {
  initProjectList();
  initProjectDetail();
  initCopyLists();
}

// Page « liste de commande » : copier une liste de références dans le presse-papiers.
function initCopyLists() {
  document.querySelectorAll("[data-copy-list]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const ta = document.getElementById(btn.dataset.copyList);
      if (!ta || !navigator.clipboard) return;
      navigator.clipboard.writeText(ta.value.trim());
      const old = btn.innerHTML;
      btn.innerHTML = '<svg class="icon"><use href="#i-check"/></svg> Copié';
      setTimeout(() => { btn.innerHTML = old; }, 1400);
    });
  });
}
