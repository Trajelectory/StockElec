/* Modèles de simulation : filtres, sélection, panneau de détail, écriture.
   Hook : [data-sim] (chargé à la demande depuis main.js). */

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
  .then((r) => r.json());

const SI = [[1e9, "G"], [1e6, "M"], [1e3, "k"], [1, ""], [1e-3, "m"], [1e-6, "µ"], [1e-9, "n"], [1e-12, "p"]];
function fmt(v, unit) {
  if (v === null || v === undefined) return "";
  if (!unit) return String(+v.toPrecision(4));
  const a = Math.abs(v);
  for (const [m, p] of SI) if (a >= m * 0.9999 || m === 1e-12) return `${+(v / m).toPrecision(4)}${p}`;
  return String(v);
}

/* Petit tracé SVG : courbe du modèle + points datasheet */
function plot(c) {
  if (!c || !c.curve || !c.curve.length) return "";
  const W = 420, H = 220, L = 46, B = 30, T = 10, R = 12;
  const xs = c.curve.map((p) => p[0]).concat(c.marks.map((m) => m[0]));
  const ys = c.curve.map((p) => p[1]).concat(c.marks.map((m) => m[1]));
  let x0 = Math.min(...xs), x1 = Math.max(...xs), y0 = Math.min(0, ...ys), y1 = Math.max(...ys) * 1.08;
  if (x1 === x0) x1 = x0 + 1;
  if (y1 === y0) y1 = y0 + 1;
  const X = (v) => L + (v - x0) / (x1 - x0) * (W - L - R), Y = (v) => H - B - (v - y0) / (y1 - y0) * (H - B - T);
  const ticks = (a, b) => [0, 0.25, 0.5, 0.75, 1].map((k) => a + (b - a) * k);
  // assez de chiffres pour distinguer les graduations (ex. 23,99 / 24,00 / 24,01 MHz)
  const digits = (a, b) => Math.min(9, Math.max(3, Math.ceil(Math.log10(Math.max(Math.abs(a), Math.abs(b)) / ((b - a) / 4 || 1))) + 1));
  const dx = digits(x0, x1), dy = digits(y0, y1);
  const grid = ticks(y0, y1).map((v) => `<line x1="${L}" x2="${W - R}" y1="${Y(v)}" y2="${Y(v)}" class="sm-grid"/><text x="${L - 6}" y="${Y(v) + 4}" text-anchor="end">${+v.toPrecision(dy)}</text>`).join("")
    + ticks(x0, x1).map((v) => `<text x="${X(v)}" y="${H - B + 16}" text-anchor="middle">${+v.toPrecision(dx)}</text>`).join("");
  const path = c.curve.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("");
  const marks = c.marks.map((m) => `<circle cx="${X(m[0])}" cy="${Y(m[1])}" r="5" class="sm-mark"><title>${esc(m[2])} : ${m[0]} ; ${m[1]}</title></circle>`).join("");
  return `<svg class="sm-plot" viewBox="0 0 ${W} ${H}" role="img" aria-label="Courbe du modèle">${grid}
    <path d="${path}" class="sm-curve"/>${marks}
    <text x="${W - R}" y="${H - 4}" text-anchor="end" class="sm-axis">${esc(c.x)}</text>
    <text x="${L}" y="${T + 2}" class="sm-axis" dy="-2">${esc(c.y)}</text></svg>
    <span class="sm-legend"><i class="sm-legend__line"></i> modèle <i class="sm-legend__dot"></i> point datasheet / fournisseur</span>`;
}

export function initSimModels() {
  const root = document.querySelector("[data-sim]");
  if (!root) return;
  const base = root.dataset.base;
  const $ = (s) => root.querySelector(s);
  const $$ = (s) => [...root.querySelectorAll(s)];
  const rows = () => $$("[data-row]");
  const filt = { status: "", family: "", q: "", hideOff: true };

  /* ── ngspice ── */
  $("[data-ng-toggle]").addEventListener("click", () => { $("[data-ng-box]").hidden = !$("[data-ng-box]").hidden; });
  $("[data-ng-save]").addEventListener("click", async () => {
    const d = await post(`${base}/ngspice`, { path: $("[data-ng-path]").value });
    $("[data-ng-msg]").textContent = d.msg;
    if (d.ok) setTimeout(() => location.reload(), 600);
  });

  /* ── Filtres ── */
  function apply() {
    let n = 0;
    for (const tr of rows()) {
      const st = tr.dataset.status;
      const off = ["native", "unsupported", "skip"].includes(st);
      const show = (!filt.status || st === filt.status) && (!filt.family || tr.dataset.family === filt.family)
        && (!filt.q || tr.dataset.q.includes(filt.q)) && !(filt.hideOff && off && !filt.status);
      tr.hidden = !show;
      if (show) n++;
    }
    $("[data-empty]").hidden = n > 0;
    $("[data-visible-count]").textContent = `${n} composant${n > 1 ? "s" : ""}`;
    selection();
  }
  $$("[data-filter-status]").forEach((b) => b.addEventListener("click", () => {
    const on = filt.status !== b.dataset.filterStatus;
    filt.status = on ? b.dataset.filterStatus : "";
    $$("[data-filter-status]").forEach((x) => x.setAttribute("aria-pressed", String(on && x === b)));
    apply();
  }));
  $("[data-filter-family]").addEventListener("change", (e) => { filt.family = e.target.value; apply(); });
  $("[data-search]").addEventListener("input", (e) => { filt.q = e.target.value.trim().toLowerCase(); apply(); });
  $("[data-hide-off]").addEventListener("change", (e) => { filt.hideOff = e.target.checked; apply(); });

  /* ── Sélection ── */
  const selected = () => $$("[data-check]:checked").filter((c) => !c.closest("tr").hidden).map((c) => +c.dataset.check);
  function selection() {
    const n = selected().length;
    $("[data-sel-count]").textContent = n;
    $("[data-actionbar]").hidden = n === 0;
  }
  root.addEventListener("change", (e) => { if (e.target.matches("[data-check]")) selection(); });
  $("[data-check-all]").addEventListener("change", (e) => {
    $$("[data-check]").forEach((c) => { if (!c.disabled && !c.closest("tr").hidden) c.checked = e.target.checked; });
    selection();
  });

  /* ── Mise à jour d'une ligne après action ── */
  function updateRow(r) {
    const tr = root.querySelector(`[data-row="${r.id}"]`);
    if (!tr) return;
    tr.dataset.status = r.status;
    tr.dataset.family = r.family;
    const pill = tr.querySelector(".sm-pill");
    pill.className = `sm-pill sm-pill--${r.status_tone}`;
    pill.textContent = r.status_label;
    tr.querySelector(".sm-fam").textContent = r.family_label;
    const kp = tr.querySelector(".sm-kp");
    kp.innerHTML = r.key_params.map((k) => `<span class="sm-kv ${k.source === "défaut" ? "is-default" : ""} ${k.source === "manuel" ? "is-manual" : ""}" title="${esc(k.label)} · ${esc(k.source)}">${esc(k.text)}</span>`).join("")
      + (r.missing.length ? `<span class="sm-miss">manque : ${esc(r.missing.join(", "))}</span>` : "");
    tr.children[4].textContent = r.roles_note || "";
    tr.querySelector("[data-check]").disabled = ["native", "unsupported", "nosymbol", "skip"].includes(r.status);
  }

  /* ── Actions groupées ── */
  const msg = (t, tone) => { const m = $("[data-act-msg]"); m.textContent = t; m.className = `sm-muted ${tone ? "is-" + tone : ""}`; };
  $("[data-act-write]").addEventListener("click", async () => {
    const ids = selected();
    msg("Écriture…");
    const d = await post(`${base}/write`, { ids });
    if (!d.ok) return msg(d.msg, "err");
    Object.values(d.rows).forEach(updateRow);
    const r = d.report;
    const parts = [`${r.done.length} écrit(s)`];
    if (r.skipped.length) parts.push(`${r.skipped.length} ignoré(s)`);
    if (r.errors.length) parts.push(`${r.errors.length} erreur(s)`);
    msg(parts.join(" · ") + (r.backups ? ` · ${r.backups} fichier(s) sauvegardé(s) avant modif` : ""), r.errors.length ? "err" : "ok");
    const why = r.skipped.concat(r.errors).map((x) => `${x[1]} : ${x[2]}`).join("\n");
    $("[data-act-msg]").title = why;
    apply();
  });
  $("[data-act-remove]").addEventListener("click", async () => {
    const ids = selected();
    if (!confirm(`Retirer les champs Sim.* de ${ids.length} symbole(s) ?`)) return;
    const d = await post(`${base}/remove`, { ids });
    Object.values(d.rows).forEach(updateRow);
    msg(`${d.done.length} symbole(s) nettoyé(s)`, "ok");
    apply();
  });
  $("[data-act-check]").addEventListener("click", async () => {
    const ids = selected();
    msg("Vérification ngspice…");
    const d = await post(`${base}/check`, { ids });
    if (!d.ok) return msg(d.msg, "err");
    const res = Object.values(d.results);
    const bad = res.filter((x) => x.ok === false).length;
    msg(`${res.length - bad} OK · ${bad} hors tolérance`, bad ? "err" : "ok");
    $("[data-act-msg]").title = Object.entries(d.results).map(([id, x]) => `#${id} ${x.msg}`).join("\n");
  });

  /* ── Panneau de détail ── */
  const drawer = $("[data-drawer]");
  let cur = null;
  $("[data-d-close]").addEventListener("click", () => { drawer.hidden = true; cur = null; });
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !drawer.hidden) { drawer.hidden = true; cur = null; } });
  root.addEventListener("click", (e) => {
    const b = e.target.closest("[data-open]");
    if (b) open(+b.dataset.open);
  });

  async function open(id) {
    cur = id;
    drawer.hidden = false;
    $("[data-d-body]").innerHTML = `<p class="sm-muted">Chargement…</p>`;
    render(await (await fetch(`${base}/${id}`)).json());
  }

  function render(d) {
    if (d.id !== cur) return;
    updateRow(d.row);
    $("[data-d-title]").textContent = d.mpn || d.lcsc || `#${d.id}`;
    $("[data-d-sub]").textContent = [d.lcsc, d.manufacturer, d.package, d.category].filter(Boolean).join(" · ");
    const fams = Object.entries(d.families).map(([k, l]) => `<option value="${k}" ${k === d.family ? "selected" : ""}>${esc(l)}${k === d.auto_family ? " (auto)" : ""}</option>`).join("");
    const params = d.params.map((p) => `<tr><td>${esc(p.label)}</td>
        <td class="mono">${p.value === null ? "—" : esc(fmt(p.value, p.unit))}${esc(p.unit)}</td>
        <td><span class="sm-src sm-src--${p.source === "fournisseur" ? "sup" : p.source === "manuel" ? "man" : p.source === "manquant" ? "miss" : "def"}">${esc(p.source)}</span></td>
        <td><input class="mono" data-ov="${p.key}" value="${d.overrides[p.key] !== undefined ? esc(fmt(d.overrides[p.key], p.unit)) : ""}" placeholder="ex. ${p.unit === "Ω" ? "48m" : p.unit === "F" ? "630p" : p.unit === "A" ? "20m" : "1.2"}"></td></tr>`).join("");
    const pins = d.pins.map(([num, name]) => `<tr><td class="mono">${esc(num)}</td><td class="mono">${esc(name || "—")}</td>
        <td><select data-role="${esc(num)}"><option value=""></option>${d.roles_choices.map((r) => `<option ${d.roles[num] === r ? "selected" : ""}>${r}</option>`).join("")}</select></td></tr>`).join("");
    const chk = d.check;
    const chkHtml = !chk ? "" : `<div class="sm-check-res sm-check-res--${chk.ok === true ? "ok" : chk.ok === false ? "err" : "off"}">
        ${chk.ok === true ? "✓" : chk.ok === false ? "✗" : "•"} ${esc(chk.msg)}</div>`;
    const attrs = Object.entries(d.attrs || {}).map(([k, v]) => `<tr><td>${esc(k)}</td><td class="mono">${esc(v)}</td></tr>`).join("");
    $("[data-d-body]").innerHTML = `
      <div class="sm-d-status"><span class="sm-pill sm-pill--${d.status_tone}">${esc(d.status_label)}</span>
        ${d.written_at ? `<span class="sm-muted">écrit le ${esc(d.written_at)}</span>` : ""}
        ${d.notes.length ? `<span class="sm-warnline">${d.notes.map(esc).join("<br>")}</span>` : ""}</div>
      ${d.status === "nosymbol" ? `<p class="sm-muted">Pas de symbole KiCad pour ce composant : génère-le d'abord (Réglages → KiCad → Générer).</p>` : ""}
      <section class="sm-sec"><h3>Famille</h3>
        <select data-family>${fams}</select>
        <label class="sm-check"><input type="checkbox" data-skip ${d.status === "skip" ? "checked" : ""}> Ignorer ce composant</label></section>
      ${d.params.length ? `<section class="sm-sec"><h3>Paramètres</h3>
        <p class="sm-muted">Valeurs fournisseur souvent <b>max</b> datasheet : modèle plutôt pire cas. Saisis une valeur pour la remplacer (suffixes p n u m k acceptés).</p>
        <table class="sm-mini"><thead><tr><th></th><th>Utilisé</th><th>Source</th><th>Manuel</th></tr></thead><tbody>${params}</tbody></table></section>` : ""}
      ${d.pins.length ? `<section class="sm-sec"><h3>Brochage</h3><p class="sm-muted">${esc(d.roles_note)}. Contrôle sur la datasheet : une broche inversée donne une simu fausse sans erreur.</p>
        <table class="sm-mini"><thead><tr><th>N°</th><th>Nom</th><th>Rôle</th></tr></thead><tbody>${pins}</tbody></table>
        <label class="sm-check"><input type="checkbox" data-roles-ok ${d.roles_ok ? "checked" : ""}> Brochage vérifié</label></section>` : ""}
      <div class="sm-d-acts"><button type="button" class="btn btn--sm" data-d-save><svg class="icon"><use href="#i-save"/></svg> Enregistrer</button>
        ${["ready", "outdated", "written"].includes(d.status) ? `<button type="button" class="btn btn--sm btn--ghost" data-d-write>Écrire ce composant</button>` : ""}
        <span class="sm-muted" data-d-msg></span></div>
      ${d.curves ? `<section class="sm-sec"><h3>Courbe du modèle</h3>${plot(d.curves)}${chkHtml}</section>` : chkHtml}
      ${d.subckt ? `<section class="sm-sec"><h3>Sous-circuit</h3><pre class="sm-pre">${esc(d.subckt)}</pre>
        <h3>Champs du symbole</h3><pre class="sm-pre">${esc(Object.entries(d.fields).map(([k, v]) => `${k} = ${v}`).join("\n"))}</pre>
        ${Object.keys(d.current_fields).length ? `<p class="sm-muted">Actuellement dans le symbole : ${esc(Object.entries(d.current_fields).map(([k, v]) => `${k}=${v}`).join(" · "))}</p>` : ""}</section>` : ""}
      ${attrs ? `<details class="sm-sec"><summary>Attributs fournisseur</summary><table class="sm-mini">${attrs}</table></details>` : ""}`;
    wire(d);
  }

  function wire(d) {
    const body = $("[data-d-body]");
    const q = (s) => body.querySelector(s);
    const dmsg = (t) => { const m = q("[data-d-msg]"); if (m) m.textContent = t; };
    q("[data-family]").addEventListener("change", async (e) => {
      render(await post(`${base}/${d.id}`, { family: e.target.value === d.auto_family ? "" : e.target.value }));
    });
    q("[data-skip]").addEventListener("change", async (e) => render(await post(`${base}/${d.id}`, { skip: e.target.checked })));
    q("[data-d-save]").addEventListener("click", async () => {
      const payload = {};
      const ov = {};
      body.querySelectorAll("[data-ov]").forEach((i) => { if (i.value.trim()) ov[i.dataset.ov] = i.value.trim(); });
      payload.overrides = ov;
      const roleSel = body.querySelectorAll("[data-role]");
      if (roleSel.length) {
        const roles = {};
        roleSel.forEach((s) => { roles[s.dataset.role] = s.value || "NC"; });
        const changed = Object.entries(roles).some(([k, v]) => (d.roles[k] || "NC") !== v);
        const ok = q("[data-roles-ok]").checked;
        if (changed || ok !== d.roles_ok) { payload.roles = roles; payload.roles_ok = ok; }
      }
      dmsg("Enregistrement…");
      render(await post(`${base}/${d.id}`, payload));
      apply();
    });
    const w = q("[data-d-write]");
    if (w) w.addEventListener("click", async () => {
      dmsg("Écriture…");
      const r = await post(`${base}/write`, { ids: [d.id] });
      const rep = r.report || {};
      if (rep.done && rep.done.length) open(d.id);
      else dmsg((rep.skipped || []).concat(rep.errors || []).map((x) => x[2]).join(" ; ") || r.msg || "Rien écrit.");
      apply();
    });
  }

  apply();
  const want = +new URLSearchParams(location.search).get("open");
  if (want && root.querySelector(`[data-row="${want}"]`)) {
    root.querySelector(`[data-row="${want}"]`).scrollIntoView({ block: "center" });
    open(want);
  }
}
