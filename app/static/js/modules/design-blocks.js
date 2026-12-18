/* Blocs de conception : zone de dépôt du formulaire de création, synchronisation KiCad. */

export function initDesignBlocksDropzone() {
  const root = document.querySelector("[data-db-drop]");
  if (!root) return;

  const input = root.querySelector("[data-db-drop-input]");
  const zone = root.querySelector("[data-db-drop-zone]");
  const list = root.querySelector("[data-db-drop-list]");

  const render = () => {
    const files = Array.from(input.files || []);
    list.innerHTML = "";
    list.hidden = files.length === 0;
    files.forEach((file, idx) => {
      const li = document.createElement("li");
      li.className = "db-drop__chip";
      const kb = (file.size / 1024).toFixed(1);
      li.innerHTML =
        `<svg class="icon"><use href="#i-file"/></svg><span class="db-drop__chip-name">${file.name}</span>` +
        `<span class="db-drop__chip-size">${kb} Ko</span>` +
        `<button type="button" class="db-drop__chip-rm" data-idx="${idx}" aria-label="Retirer"><svg class="icon"><use href="#i-x"/></svg></button>`;
      list.appendChild(li);
    });
  };

  const setFiles = (fileList) => {
    const dt = new DataTransfer();
    const existing = Array.from(input.files || []);
    const seen = new Set(existing.map((f) => f.name + f.size));
    existing.forEach((f) => dt.items.add(f));
    Array.from(fileList).forEach((f) => {
      const key = f.name + f.size;
      if (!seen.has(key)) {
        dt.items.add(f);
        seen.add(key);
      }
    });
    input.files = dt.files;
    render();
  };

  input.addEventListener("change", () => render());

  list.addEventListener("click", (e) => {
    const btn = e.target.closest("[data-idx]");
    if (!btn) return;
    const idx = Number(btn.dataset.idx);
    const dt = new DataTransfer();
    Array.from(input.files).forEach((f, i) => { if (i !== idx) dt.items.add(f); });
    input.files = dt.files;
    render();
  });

  ["dragenter", "dragover"].forEach((evt) =>
    zone.addEventListener(evt, (e) => { e.preventDefault(); zone.classList.add("is-dragover"); }));
  ["dragleave", "drop"].forEach((evt) =>
    zone.addEventListener(evt, (e) => { e.preventDefault(); zone.classList.remove("is-dragover"); }));
  zone.addEventListener("drop", (e) => {
    if (e.dataTransfer?.files?.length) setFiles(e.dataTransfer.files);
  });
}

/* Synchronisation vers la bibliothèque de blocs KiCad : en-tête des Blocs et Réglages → KiCad. */
export function initDesignBlocksKicad() {
  document.querySelectorAll("[data-db-kicad]").forEach((root) => {
    const $ = (sel) => root.querySelector(sel);
    const say = (el, level, text) => { if (!el) return; el.hidden = false; el.className = `set-msg is-${level}`; el.textContent = text; };
    const dirOf = (p) => (p || "").replace(/\\/g, "/").split("/").slice(-2, -1)[0] || "";
    const detect = $("[data-db-detect]");

    fetch("/blocs/kicad/detect").then((r) => r.json()).then((d) => {
      if (d.ok && d.kicad_version) document.querySelectorAll("[data-kicad-label]").forEach((el) => { el.textContent = `KiCad ${d.kicad_version}`; });
      if (!detect) return;
      if (!d.ok) { say(detect, "warn", "Aucune bibliothèque de blocs KiCad détectée : ouvre le panneau Design Blocks de KiCad 10 une fois, puis recharge."); return; }
      const dir = dirOf(d.table_path);
      say(detect, "ok", `✓ ${d.kicad_version ? `KiCad ${d.kicad_version}` : "KiCad"}${dir ? ` · ${dir}/design-block-lib-table` : ""}`);
    }).catch(() => say(detect, "warn", "Impossible de détecter KiCad."));

    const btn = $("[data-db-sync]");
    const res = $("[data-db-sync-result]");
    btn?.addEventListener("click", async () => {
      btn.disabled = true;
      say(res, "", "Synchronisation…");
      try {
        const d = await (await fetch("/blocs/kicad/sync", { method: "POST" })).json();
        if (!d.ok) { say(res, "err", d.error || "Échec de la synchronisation."); return; }
        const n = d.synced.length;
        say(res, "ok", `✓ ${n} bloc${n > 1 ? "s" : ""} dans KiCad` + (d.status === "added" ? " · bibliothèque ajoutée" : d.status === "updated" ? " · chemin mis à jour" : ""));
        if (document.querySelector("[data-blk]")) setTimeout(() => window.location.reload(), 900);
      } catch (e) {
        say(res, "err", "Erreur réseau pendant la synchronisation.");
      } finally { btn.disabled = false; }
    });
  });
}
