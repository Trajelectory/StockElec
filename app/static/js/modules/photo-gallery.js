/* Galerie projet + aperçus de fichiers code : cartes/boutons cliquables ->
   lightbox plein écran avec navigation précédent/suivant (flèches, clavier).
   Les boutons "Aperçu" des fichiers code (hors de la galerie photo) partagent
   la même lightbox — un seul composant à connaître pour tout prévisualiser. */

export function initPhotoGallery() {
  const modal = document.querySelector("[data-lightbox]");
  if (!modal) return;

  const triggers = Array.from(document.querySelectorAll("[data-gallery-item]"));
  const items = triggers.map((btn) => ({
    full: btn.dataset.full, kind: btn.dataset.kind, name: btn.dataset.name, lang: btn.dataset.lang,
  }));
  const stage = modal.querySelector("[data-lb-stage]");
  const nameEl = modal.querySelector("[data-lb-name]");
  const dl = modal.querySelector("[data-lb-download]");
  let idx = 0;

  const esc = (s) => s.replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  function parseCsv(text) {
    const delim = (text.slice(0, 1000).match(/;/g) || []).length > (text.slice(0, 1000).match(/,/g) || []).length ? ";" : ",";
    const rows = []; let row = [], field = "", inQuotes = false;
    for (let i = 0; i < text.length; i++) {
      const c = text[i];
      if (inQuotes) {
        if (c === '"') { if (text[i + 1] === '"') { field += '"'; i++; } else inQuotes = false; }
        else field += c;
      } else if (c === '"') inQuotes = true;
      else if (c === delim) { row.push(field); field = ""; }
      else if (c === "\n" || c === "\r") {
        if (c === "\r" && text[i + 1] === "\n") i++;
        row.push(field); field = ""; rows.push(row); row = [];
      } else field += c;
    }
    if (field !== "" || row.length) { row.push(field); rows.push(row); }
    return rows.filter((r) => r.some((c) => c.trim() !== ""));
  }

  function renderCsvTable(text) {
    const rows = parseCsv(text);
    if (!rows.length) return `<p class="lb-csv__empty">Fichier vide.</p>`;
    const [head, ...body] = rows;
    const thead = `<thead><tr>${head.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead>`;
    const tbody = `<tbody>${body.map((r) => `<tr>${head.map((_, i) => `<td>${esc(r[i] ?? "")}</td>`).join("")}</tr>`).join("")}</tbody>`;
    return `<div class="lb-csv"><table class="table">${thead}${tbody}</table></div>`;
  }

  function show(i) {
    idx = (i + items.length) % items.length;
    const item = items[idx];
    nameEl.textContent = item.name;
    dl.href = item.full;
    dl.setAttribute("download", item.name);
    stage.innerHTML = "";
    if (item.kind === "image") {
      const img = document.createElement("img");
      img.className = "lb-img"; img.alt = item.name; img.src = item.full;
      stage.appendChild(img);
    } else if (item.kind === "code") {
      stage.innerHTML = `<pre class="lb-code"><code class="language-${item.lang || "plaintext"}">Chargement…</code></pre>`;
      const codeEl = stage.querySelector("code");
      fetch(item.full).then((r) => r.text()).then((text) => {
        codeEl.innerHTML = esc(text);
        if (window.hljs) window.hljs.highlightElement(codeEl);
      }).catch(() => { codeEl.textContent = "Impossible de charger ce fichier."; });
    } else if (item.kind === "csv") {
      stage.innerHTML = `<div class="lb-csv-wrap">Chargement…</div>`;
      fetch(item.full).then((r) => r.text()).then((text) => {
        stage.innerHTML = `<div class="lb-csv-wrap">${renderCsvTable(text)}</div>`;
      }).catch(() => { stage.innerHTML = `<p class="lb-csv__empty">Impossible de charger ce fichier.</p>`; });
    } else if (item.kind === "kicad_sch") {
      stage.innerHTML = "";
      const embed = document.createElement("kicanvas-embed");
      embed.setAttribute("src", item.full);
      embed.setAttribute("controls", "basic");
      embed.className = "lb-sch";
      stage.appendChild(embed);
    } else if (item.kind === "docx") {
      stage.innerHTML = `<div class="lb-docx-wrap"><div class="lb-docx">Chargement…</div></div>`;
      fetch(item.full).then((r) => r.arrayBuffer()).then((buf) => window.mammoth.convertToHtml({ arrayBuffer: buf }))
        .then((res) => { stage.querySelector(".lb-docx").innerHTML = res.value || "<p>Document vide.</p>"; })
        .catch(() => { stage.querySelector(".lb-docx").innerHTML = `<p class="lb-csv__empty">Impossible de lire ce document.</p>`; });
    } else {
      const obj = document.createElement("iframe");
      obj.className = "lb-pdf"; obj.src = item.full; obj.title = item.name;
      stage.appendChild(obj);
    }
  }

  function open(i) { modal.hidden = false; show(i); }
  function close() { modal.hidden = true; stage.innerHTML = ""; }

  triggers.forEach((btn, i) => btn.addEventListener("click", () => open(i)));
  modal.querySelector("[data-lb-close]").addEventListener("click", close);
  modal.querySelector("[data-lb-prev]").addEventListener("click", () => show(idx - 1));
  modal.querySelector("[data-lb-next]").addEventListener("click", () => show(idx + 1));
  modal.addEventListener("click", (e) => { if (e.target === modal) close(); });

  document.addEventListener("keydown", (e) => {
    if (modal.hidden) return;
    if (e.key === "Escape") close();
    else if (e.key === "ArrowLeft") show(idx - 1);
    else if (e.key === "ArrowRight") show(idx + 1);
  });
}
