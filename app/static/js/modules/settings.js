/* Page Réglages : sections, enregistrement champ par champ, tests des intégrations,
   catégories, modèles d'étiquettes par défaut, effacement. Hook : [data-set]. */

const post = (url, body) => fetch(url, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}),
}).then((r) => r.json());

export function initSettings() {
  const root = document.querySelector("[data-set]");
  if (!root) return;
  const $ = (s, el = root) => el.querySelector(s);
  const $$ = (s, el = root) => [...el.querySelectorAll(s)];

  initObs(root);

  /* ───────── Sections (#ancre) ───────── */
  const sections = $$("[data-sec]");
  const show = (key) => {
    if (!sections.some((s) => s.dataset.sec === key)) key = "home";
    sections.forEach((s) => { s.hidden = s.dataset.sec !== key; });
    $$("[data-tab]").forEach((a) => a.classList.toggle("is-on", a.dataset.tab === key));
    window.scrollTo({ top: 0 });
  };
  window.addEventListener("hashchange", () => show(location.hash.slice(1)));
  show(location.hash.slice(1));

  /* ───────── Enregistrement champ par champ ───────── */
  const msgFor = (key) => $(`[data-msg-for="${key}"]`);
  const say = (el, level, text) => {
    if (!el) return;
    el.className = `set-msg is-${level}`;
    el.textContent = text;
  };
  const save = async (input) => {
    const key = input.dataset.field;
    const value = input.type === "checkbox" ? (input.checked ? "1" : "") : input.value;
    try {
      const j = await post("/settings/field", { key, value });
      say(msgFor(key), j.level || (j.ok ? "ok" : "err"), `${j.level === "ok" ? "✓ " : ""}${j.msg || ""}`);
      if (j.ok && input.type === "password") { input.value = ""; input.placeholder = "•••••••• (enregistrée)"; }
      // valeur normalisée par le serveur, sauf si le champ a encore bougé entre-temps (curseur au clavier)
      if (j.ok && typeof j.value === "string" && input.type !== "password" && input.type !== "checkbox" && input.value === value) {
        input.value = j.value;
        if (input.dataset.rangeOut) input.dispatchEvent(new Event("input"));   // met à jour le % affiché
      }
      if (key === "base_url") { const qr = $("[data-qr]"); if (qr) qr.src = `${qr.src.split("?")[0]}?t=${Date.now()}`; }
      if (key === "poppler_path") { const p = $("[data-poppler-pill]"); if (p) { p.className = `set-pill set-pill--${j.level === "ok" ? "ok" : "warn"}`; p.textContent = j.msg; } }
    } catch (e) {
      say(msgFor(key), "err", "Erreur réseau : pas enregistré.");
    }
  };
  // curseurs : la valeur s'affiche pendant le glissé, l'enregistrement se fait au relâché (« change », plus bas)
  $$("[data-range-out]").forEach((input) => {
    const out = $(`[data-out-for="${input.dataset.rangeOut}"]`);
    const show = () => { if (out) out.textContent = `${input.value} %`; input.setAttribute("aria-valuetext", `${input.value} %`); };
    input.addEventListener("input", show);
  });
  $$("[data-field]").forEach((input) => {
    input.addEventListener("change", () => save(input));
    if (input.tagName === "INPUT" && input.type !== "checkbox") {
      input.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); input.blur(); } });
    }
  });
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-set-value]");
    if (!b) return;
    const input = $(`[data-field="${b.dataset.setValue}"]`);
    input.value = b.dataset.value;
    save(input);
    b.remove();
  });

  /* Sélecteur de dossier natif (navigateur sur le même PC) */
  root.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-browse]");
    if (!b) return;
    const input = $(`[data-field="${b.dataset.browse}"]`);
    b.disabled = true;
    try {
      const j = await post("/settings/browse", { initial: input.value });
      if (j.ok && j.path) { input.value = j.path; save(input); }
      else if (!j.ok) say(msgFor(b.dataset.browse), "err", j.error);
    } finally { b.disabled = false; }
  });

  /* ───────── Intégrations ───────── */
  $$("[data-svc]").forEach((card) => {
    const body = $(".set-svc__body", card);
    const btn = $("[data-svc-toggle]", card);
    const label = btn.textContent;
    btn.addEventListener("click", () => {
      body.hidden = !body.hidden;
      btn.textContent = body.hidden ? label : "Fermer";
      btn.setAttribute("aria-expanded", String(!body.hidden));
    });
  });
  if (location.hash === "#integ") $$("[data-svc]").forEach((c) => { if ($(".set-pill--off", c)) $("[data-svc-toggle]", c).click(); });
  root.addEventListener("click", async (e) => {
    const b = e.target.closest("[data-test]");
    if (!b) return;
    const msg = $("[data-test-msg]", b.closest("[data-svc]"));
    b.disabled = true;
    say(msg, "", "Test en cours…");
    try {
      const j = await post(`/settings/test/${b.dataset.test}`);
      say(msg, j.ok ? "ok" : "err", `${j.ok ? "✓" : "✕"} ${j.msg}`);
    } catch (err) { say(msg, "err", "✕ Erreur réseau."); }
    b.disabled = false;
  });

  /* ───────── Diagnostic ───────── */
  $("[data-copy-diag]")?.addEventListener("click", async (e) => {
    try { await navigator.clipboard.writeText($("[data-diag]").textContent); e.target.textContent = "✓ Copié"; }
    catch (err) { e.target.textContent = "Sélectionne le texte à la main"; }
  });

  /* ───────── Étiquettes par défaut ───────── */
  const lbl = $("[data-label-defaults]");
  lbl?.addEventListener("change", async (e) => {
    const sel = e.target.closest("[data-usage]");
    if (!sel) return;
    const mapping = {};
    $$("[data-usage]", lbl).forEach((s) => { if (s.value) mapping[s.dataset.usage] = s.value; });
    try {
      await post(lbl.dataset.url, mapping);
      say(msgFor(`usage-${sel.dataset.usage}`), "ok", "✓");
    } catch (err) { say(msgFor(`usage-${sel.dataset.usage}`), "err", "Pas enregistré"); }
  });

  /* ───────── Catégories ───────── */
  const cats = $("[data-cats]");
  if (cats) {
    const list = $("[data-cat-list]", cats);
    const msg = $("[data-cat-msg]", cats);
    const nameIn = $("[data-cat-name]", cats);
    const parent = $("[data-cat-parent]", cats);
    const reload = async () => {
      const j = await (await fetch(cats.dataset.listUrl)).json();
      const keep = parent.value;
      list.innerHTML = j.html;
      parent.innerHTML = j.options;
      if ([...parent.options].some((o) => o.value === keep)) parent.value = keep;
      const n = $$(".set-cat.is-empty", list).length;
      const prune = $("[data-cat-prune]", cats);
      prune.disabled = n === 0;
      prune.textContent = `Supprimer les catégories vides${n ? ` (${n})` : ""}`;
    };
    const create = async () => {
      const name = nameIn.value.trim();
      if (!name) { say(msg, "err", "Donne un nom à la catégorie."); nameIn.focus(); return; }
      const j = await post("/settings/categories/create", { name, parent_id: parent.value || null });
      if (!j.ok) { say(msg, "err", j.error); return; }
      say(msg, j.warning ? "warn" : "ok", j.warning || `✓ « ${j.full_path} » créée.`);
      nameIn.value = "";
      reload();
    };
    $("[data-cat-create]", cats).addEventListener("click", create);
    nameIn.addEventListener("keydown", (e) => { if (e.key === "Enter") { e.preventDefault(); create(); } });

    list.addEventListener("input", (e) => {
      if (e.target.matches("[data-cat-color]")) e.target.parentElement.style.background = e.target.value;
    });
    list.addEventListener("change", async (e) => {
      if (!e.target.matches("[data-cat-color]")) return;
      const row = e.target.closest("[data-cat]");
      await post("/settings/categories/color", { path: row.dataset.path, color: e.target.value });
      say(msg, "ok", "✓ Couleur enregistrée.");
    });

    const rename = (row) => {
      const span = $("[data-cat-rename]", row);
      if (!span || $("input", span)) return;
      const old = span.textContent;
      span.innerHTML = `<input class="cfg-input" value="${old.replace(/"/g, "&quot;")}" aria-label="Nouveau nom">`;
      const inp = $("input", span);
      inp.focus(); inp.select();
      const done = async (ok) => {
        const name = inp.value.trim();
        if (!ok || !name || name === old) { span.textContent = old; return; }
        const j = await post(`/settings/categories/${row.dataset.cat}/rename`, { name });
        if (!j.ok) { span.textContent = old; say(msg, "err", j.error); return; }
        say(msg, "ok", `✓ Renommée en « ${name} ».`);
        reload();
      };
      inp.addEventListener("keydown", (e) => { if (e.key === "Enter") done(true); if (e.key === "Escape") done(false); });
      inp.addEventListener("blur", () => done(true));
    };
    list.addEventListener("dblclick", (e) => { const r = e.target.closest("[data-cat-rename]"); if (r) rename(r.closest("[data-cat]")); });
    list.addEventListener("click", async (e) => {
      const row = e.target.closest("[data-cat]");
      if (!row) return;
      if (e.target.closest("[data-cat-edit]")) { rename(row); return; }
      if (e.target.closest("[data-cat-delete]")) {
        const name = $("[data-cat-rename]", row).textContent;
        if (!window.confirm(`Supprimer « ${name} » ?\nSes composants deviennent « sans catégorie » et ses sous-catégories remontent à la racine.`)) return;
        await post(`/settings/categories/${row.dataset.cat}/delete`);
        say(msg, "ok", `✓ « ${name} » supprimée.`);
        reload();
      }
    });
    $("[data-cat-prune]", cats).addEventListener("click", async () => {
      const j = await post("/settings/categories/prune");
      say(msg, "ok", `✓ ${j.deleted} catégorie(s) vide(s) supprimée(s).`);
      reload();
    });
    $("[data-cat-reset]", cats).addEventListener("click", async () => {
      if (!window.confirm("Revenir aux couleurs automatiques pour toutes les catégories ?")) return;
      await post("/settings/categories/color", { reset: true });
      reload();
      say(msg, "ok", "✓ Couleurs automatiques rétablies.");
    });
  }

  /* ───────── Repartir de zéro ───────── */
  const wipe = $("[data-wipe]");
  if (wipe) {
    const go = $("[data-wipe-go]", wipe);
    const conf = $("[data-wipe-confirm]", wipe);
    const parts = () => $$("[data-wipe-part]:checked", wipe).map((c) => c.dataset.wipePart);
    const sync = () => {
      const n = parts().length;
      go.disabled = !(n && conf.value.trim().toUpperCase() === "EFFACER");
      go.lastChild.textContent = ` Effacer${n ? ` (${n})` : ""}`;
    };
    wipe.addEventListener("input", sync);
    wipe.addEventListener("change", sync);
    go.addEventListener("click", async () => {
      go.disabled = true;
      const msg = $("[data-wipe-msg]", wipe);
      say(msg, "", "Copie de sécurité puis effacement…");
      try {
        const j = await post("/settings/wipe", { parts: parts(), confirm: conf.value });
        if (!j.ok) { say(msg, "err", j.error); sync(); return; }
        say(msg, "ok", `✓ Effacé : ${j.summary}. Copie gardée : ${j.backup}`);
        setTimeout(() => { window.location.href = "/"; }, 2500);
      } catch (e) { say(msg, "err", "Erreur réseau."); sync(); }
    });
    sync();
  }
}


/* Onglet « Widgets OBS » : aperçus mis à l'échelle, adresse selon le projet choisi, copie. */
function initObs(root) {
  const sec = root.querySelector("[data-obs]");
  if (!sec) return;
  const fit = () => sec.querySelectorAll("[data-obs-preview]").forEach((box) => {
    const f = box.querySelector("iframe");
    f.style.transform = `scale(${box.clientWidth / f.width})`;
  });
  new ResizeObserver(fit).observe(sec);
  const dmm = sec.querySelector("[data-dmm-state]");
  if (dmm) {
    const TXT = { ok: ["ok", "détecté"], waiting: ["warn", "port ouvert, en attente de mesures"], silent: ["warn", "port ouvert mais rien ne vient : mode USB activé ?"],
      absent: ["warn", "câble introuvable"], busy: ["err", "port occupé"], lost: ["err", "connexion perdue"], no_pyserial: ["err", "pyserial non installé"], stopped: ["", "vérification…"] };
    const poll = async () => {
      if (sec.hidden) return;
      try {
        const j = await (await fetch("/stream/multimetre/etat", { cache: "no-store" })).json();
        const [lvl, txt] = TXT[j.status] || ["", j.status];
        dmm.className = `set-pill ${lvl ? `set-pill--${lvl}` : ""}`;
        dmm.textContent = `${txt}${j.port && j.status !== "absent" ? ` · ${j.port}` : ""}`;
        dmm.title = j.error || "";
      } catch (_) { /* StockElec injoignable : on réessaie au prochain tour */ }
    };
    poll();
    setInterval(poll, 2000);
  }
  sec.querySelectorAll("[data-obs-widget]").forEach((card) => {
    const name = card.dataset.obsWidget;
    const url = card.querySelector("[data-obs-url]");
    const update = () => {
      const q = new URLSearchParams();
      const pid = card.querySelector("[data-obs-project]")?.value;
      const param = card.querySelector("[data-obs-param]");
      if (pid) q.set("project", pid);
      if (param && param.value && param.value !== param.dataset.default) q.set(param.dataset.obsParam, param.value);
      const path = `/stream/${name}${q.size ? `?${q}` : ""}`;
      url.value = sec.dataset.base + path;
      q.set("demo", "1");
      card.querySelector("[data-obs-open]").href = `/stream/${name}?${q}`;
    };
    card.querySelectorAll("select, input[type=number]").forEach((el) => el.addEventListener("input", update));
    card.querySelector("[data-obs-copy]").addEventListener("click", async (e) => {
      const b = e.currentTarget;
      try { await navigator.clipboard.writeText(url.value); b.textContent = "Copié ✓"; }
      catch (_) { url.select(); b.textContent = "Ctrl+C"; }
      setTimeout(() => { b.textContent = "Copier"; }, 1200);
    });
  });
}
