/* Projets KiCad détectés : dossiers suivis, filtres, import / lien / reprise de BOM.
   Hook : [data-kscan]. Chaque action recharge la page, qui relit l'état du disque. */

const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
  .then((r) => r.json()).catch(() => ({ ok: false, error: "StockElec ne répond pas." }));

export function initKicadScan() {
  const root = document.querySelector("[data-kscan]");
  if (!root) return;
  initGroups(root);
  const D = root.dataset;
  const $ = (s, el = root) => el.querySelector(s);
  const $$ = (s, el = root) => [...el.querySelectorAll(s)];

  /* ── Dossiers ── */
  const rootsBox = $("[data-ksc-roots]");
  const rootsMsg = $("[data-ksc-roots-msg]");
  const saveRoots = async () => {
    const j = await post(D.rootsUrl, { roots: rootsBox.value, view: $("[data-ksc-view]")?.value });
    if (!j.ok) { rootsMsg.textContent = j.error || "Enregistrement impossible."; return; }
    if (j.missing && j.missing.length) {
      rootsMsg.textContent = `Introuvable sur ce PC : ${j.missing.join(", ")}`;
      rootsMsg.classList.add("is-bad");
      return;
    }
    window.location.href = `${window.location.pathname}?rescan=1`;
  };
  $("[data-ksc-save-roots]")?.addEventListener("click", saveRoots);
  $("[data-ksc-browse]")?.addEventListener("click", async (e) => {
    e.target.disabled = true;
    try {
      const last = rootsBox.value.trim().split(/\r?\n/).pop() || "";
      const j = await post(D.browseUrl, { initial: last });
      if (j.ok && j.path) {
        const lines = rootsBox.value.split(/\r?\n/).map((l) => l.trim()).filter(Boolean);
        if (!lines.includes(j.path)) lines.push(j.path);
        rootsBox.value = lines.join("\n");
      } else if (!j.ok) rootsMsg.textContent = j.error || "Sélecteur indisponible.";
    } finally { e.target.disabled = false; }
  });

  /* ── Filtres ── */
  const chips = $$("[data-ksc-filters] [data-f]");
  chips.forEach((b) => b.addEventListener("click", () => {
    chips.forEach((x) => x.classList.toggle("is-on", x === b));
    const f = b.dataset.f;
    $$("[data-ksc-row]").forEach((r) => {
      r.hidden = f ? r.dataset.state !== f : r.dataset.state === "ign";
    });
  }));

  /* ── Lignes ── */
  $$("[data-ksc-toggle]").forEach((h) => h.addEventListener("click", (e) => {
    if (e.target.closest("a")) return;
    h.closest("[data-ksc-row]").classList.toggle("is-open");
  }));

  const act = async (row, btn, url, body, after) => {
    const err = $("[data-ksc-err]", row);
    err.textContent = "";
    btn.disabled = true;
    const j = await post(url, { path: row.dataset.path, ...body });
    if (!j.ok) { err.textContent = j.error || "Action impossible."; btn.disabled = false; return; }
    after(j);
  };
  const reload = () => window.location.reload();

  root.addEventListener("click", (e) => {
    const row = e.target.closest("[data-ksc-row]");
    if (!row) return;
    const b = e.target.closest("button");
    if (!b) return;
    if (b.matches("[data-ksc-import]")) {
      const name = $("[data-ksc-name]", row)?.value.trim();
      if (!name) { $("[data-ksc-err]", row).textContent = "Donne un nom au projet."; return; }
      b.textContent = "Import et rendu de l'aperçu…";
      act(row, b, D.importUrl, { name, status: $("[data-ksc-status]", row)?.value }, (j) => { window.location.href = j.url; });
    } else if (b.matches("[data-ksc-link]")) {
      act(row, b, D.linkUrl, { project_id: $("[data-ksc-link-to]", row)?.value }, reload);
    } else if (b.matches("[data-ksc-cover]")) {
      b.textContent = "Rendu en cours…";
      act(row, b, D.coverUrl, {}, reload);
    } else if (b.matches("[data-ksc-apply]")) {
      act(row, b, D.applyUrl, {}, reload);
    } else if (b.matches("[data-ksc-ignore]")) {
      act(row, b, D.ignoreUrl, { ignored: b.dataset.kscIgnore === "1" }, reload);
    }
  });
}

/* Projets multi-cartes détectés : créer le regroupement (importe les schémas qui ne le sont pas). */
function initGroups(root) {
  root.querySelectorAll("[data-ksc-group]").forEach((g) => {
    const btn = g.querySelector("[data-ksc-group-create]");
    const msg = g.querySelector("[data-ksc-group-msg]");
    btn?.addEventListener("click", async () => {
      const items = [...g.querySelectorAll("[data-ksc-gitem]")]
        .filter((tr) => tr.querySelector("[data-ksc-gon]").checked)
        .map((tr) => ({ path: tr.dataset.path, role: tr.querySelector("[data-ksc-grole]").value, qty: tr.querySelector("[data-ksc-gqty]").value }));
      if (!items.length) { msg.textContent = "Coche au moins un schéma."; return; }
      btn.disabled = true;
      btn.textContent = "Import des cartes…";
      try {
        const r = await fetch(root.dataset.groupUrl, { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ name: g.querySelector("[data-ksc-group-name]").value, items }) });
        const j = await r.json();
        if (j.ok) { window.location.href = j.url; return; }
        msg.textContent = j.error || "Impossible.";
      } catch (_) { msg.textContent = "StockElec ne répond pas."; }
      btn.disabled = false;
      btn.textContent = "Créer le projet multi-cartes";
    });
  });
}
