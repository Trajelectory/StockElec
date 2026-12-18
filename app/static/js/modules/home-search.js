/* Page d'accueil : recherche live avec suggestions (cases, composants, projets) ; « / » y met le curseur. */
export function initHomeSearch() {
  const form = document.querySelector("[data-home-search]");
  if (!form) return;
  const input = form.querySelector("[data-home-input]");
  const dd = form.querySelector("[data-home-dd]");
  const spin = form.querySelector("[data-home-spin]");
  const api = form.dataset.api;
  let timer = null, seq = 0;

  const esc = (s) => String(s).replace(/[&<>"]/g, (c) =>
    ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
  const close = () => { dd.hidden = true; dd.innerHTML = ""; };

  function render(data) {
    const c = data.components || [], p = data.projects || [], cells = data.cells || [];
    if (!c.length && !p.length && !cells.length) {
      dd.innerHTML = `<div class="hdd__empty">Aucun résultat — Entrée pour chercher dans le stock</div>`;
      dd.hidden = false; return;
    }
    let html = "";
    if (cells.length) {
      html += `<div class="hdd__grp">Case</div>`;
      html += cells.map((x) => `
        <a class="hdd__item" href="/component/${x.id}">
          <span class="hdd__thumb mono">${esc(x.label)}</span>
          <span class="hdd__main">
            <span class="hdd__name">${esc(x.description)}</span>
            <span class="hdd__meta">${x.tray ? "Tiroir " + esc(x.tray) : ""}</span>
          </span>
          <span class="hdd__qty mono">${x.quantity}</span>
        </a>`).join("");
    }
    if (c.length) {
      html += `<div class="hdd__grp">Composants</div>`;
      html += c.map((x) => `
        <a class="hdd__item" href="/component/${x.id}">
          <span class="hdd__thumb">${x.image ? `<img src="${esc(x.image)}" alt="">` : `<svg class="icon"><use href="#i-box"/></svg>`}</span>
          <span class="hdd__main">
            <span class="hdd__name">${esc(x.description)}</span>
            <span class="hdd__meta">${x.ref ? esc(x.ref) : ""}${x.package ? " · " + esc(x.package) : ""}${x.category ? " · " + esc(x.category) : ""}</span>
          </span>
          ${x.where ? `<span class="hdd__where">${esc(x.where)}</span>` : ""}
          <span class="hdd__qty mono">${x.quantity}</span>
        </a>`).join("");
    }
    if (p.length) {
      html += `<div class="hdd__grp">Projets</div>`;
      html += p.map((x) => `
        <a class="hdd__item" href="/projects/${x.id}">
          <span class="hdd__thumb"><svg class="icon"><use href="#i-box"/></svg></span>
          <span class="hdd__main"><span class="hdd__name">${esc(x.name)}</span>
          <span class="hdd__meta">Projet · ${esc(x.status)}</span></span>
        </a>`).join("");
    }
    dd.innerHTML = html;
    dd.hidden = false;
  }

  async function run(q) {
    const my = ++seq;
    spin.hidden = false;
    try {
      const r = await fetch(`${api}?q=${encodeURIComponent(q)}`);
      const data = await r.json();
      if (my !== seq) return;            // réponse périmée
      render(data);
    } catch (e) { /* silencieux */ }
    finally { if (my === seq) spin.hidden = true; }
  }

  input.addEventListener("input", () => {
    const q = input.value.trim();
    clearTimeout(timer);
    if (q.length < 2) { close(); spin.hidden = true; return; }
    timer = setTimeout(() => run(q), 180);
  });
  document.addEventListener("click", (e) => { if (!form.contains(e.target)) close(); });
  input.addEventListener("keydown", (e) => { if (e.key === "Escape") { close(); input.blur(); } });
  document.addEventListener("keydown", (e) => {
    if (e.key !== "/" || e.target.closest("input, textarea, select, [contenteditable]")) return;
    e.preventDefault(); input.focus(); input.select();
  });
}
