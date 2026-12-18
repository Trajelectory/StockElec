/* Sélecteur de catégorie en arbre (dépliable, filtrable). */
export function initTreeSelect() {
  document.querySelectorAll("[data-treesel]").forEach(setup);
}

function setup(root) {
  const trigger = root.querySelector("[data-treesel-trigger]");
  const panel = root.querySelector("[data-treesel-panel]");
  const label = root.querySelector("[data-treesel-label]");
  const input = root.querySelector("[data-treesel-input]");
  const search = root.querySelector("[data-treesel-search]");
  const tree = root.querySelector("[data-treesel-tree]");
  const AUTO = root.dataset.emptyLabel || "— Auto (depuis la recherche) —";

  const open = () => { panel.hidden = false; root.classList.add("is-open"); search.value = ""; filter(""); setTimeout(() => search.focus(), 0); };
  const close = () => { panel.hidden = true; root.classList.remove("is-open"); };
  trigger.addEventListener("click", () => (panel.hidden ? open() : close()));
  document.addEventListener("click", (e) => { if (!root.contains(e.target)) close(); });

  tree.addEventListener("click", (e) => {
    const tog = e.target.closest("[data-tnode-toggle]");
    if (tog) {
      const kids = tog.closest(".tnode").querySelector(":scope > .tnode__kids");
      const willOpen = kids.hidden;
      kids.hidden = !willOpen;
      tog.classList.toggle("is-open", willOpen);
      return;
    }
    const opt = e.target.closest("[data-treesel-opt]");
    if (opt) { select(opt.dataset.id, opt.dataset.path, opt.textContent.trim()); close(); }
  });

  function select(id, path, text) {
    const changed = input.value !== String(id || "");
    input.value = id || "";
    label.textContent = id ? (path || text) : AUTO;
    tree.querySelectorAll(".treesel__opt").forEach((o) =>
      o.classList.toggle("is-active", o.dataset.id === String(id || "")));
    if (changed) input.dispatchEvent(new Event("change", { bubbles: true }));
  }

  function visible(n, q) {
    const opt = n.querySelector(":scope > .tnode__row > [data-treesel-opt]");
    const path = (opt.dataset.path || opt.textContent).toLowerCase();
    let vis = path.includes(q);
    const kids = n.querySelector(":scope > .tnode__kids");
    if (kids) {
      let any = false;
      kids.querySelectorAll(":scope > .tnode").forEach((k) => { if (visible(k, q)) any = true; });
      if (any) { vis = true; kids.hidden = false; }
      const tog = n.querySelector(":scope > .tnode__row > [data-tnode-toggle]");
      if (tog) tog.classList.toggle("is-open", any && !kids.hidden);
    }
    n.hidden = !vis;
    return vis;
  }

  function filter(raw) {
    const q = raw.trim().toLowerCase();
    if (!q) {
      tree.querySelectorAll(".tnode").forEach((n) => { n.hidden = false; });
      tree.querySelectorAll(".tnode__kids").forEach((k) => { k.hidden = true; });
      tree.querySelectorAll("[data-tnode-toggle]").forEach((t) => { t.classList.remove("is-open"); });
      return;
    }
    tree.querySelectorAll(":scope > .tnode").forEach((n) => visible(n, q));
  }
  search.addEventListener("input", () => filter(search.value));

  // API pour le remplissage automatique (recherche de référence)
  root._setCategory = (id, path) => select(id || "", path || (id ? "Catégorie " + id : ""), path);
}
