/* Page Outils : recherche dans la liste d'outils, puis chargement du module de
   l'outil affiché (data-tool). */
const norm = (s) => (s || "").toLowerCase().normalize("NFD").replace(/[̀-ͯ]/g, "");

export function initTools() {
  const main = document.querySelector("[data-tool]");
  if (!main) return;
  const find = document.querySelector("[data-tl-find]");
  find?.addEventListener("input", () => {
    const q = norm(find.value.trim());
    document.querySelectorAll("[data-tl-group]").forEach((g) => {
      let any = false;
      g.querySelectorAll("[data-tl-item]").forEach((a) => {
        const ok = !q || norm(a.textContent).includes(q);
        a.hidden = !ok;
        any ||= ok;
      });
      g.hidden = !any;
    });
  });
  find?.addEventListener("keydown", (e) => {
    if (e.key !== "Enter") return;
    const first = document.querySelector("[data-tl-item]:not([hidden])");
    if (first) window.location.href = first.href;
  });
  if (main.dataset.tool) import(`./${main.dataset.tool}.js`).then((m) => m.init(main));   // les fiches sans calcul n'ont pas de module
}
