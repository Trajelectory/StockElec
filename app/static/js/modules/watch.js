/* Veille des prix : filtres, mini-courbes, détail d'une pièce, vérification à la
   demande avec progression, réglages. Hook : [data-wt]. */

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const money = (v, cur = "") => (v == null ? "—" : `${v >= 1 ? v.toFixed(2) : String(Number(v.toPrecision(3)))}`.replace(".", ",") + (cur ? ` ${cur}` : ""));
const pctTxt = (p) => `${p >= 0 ? "+" : "−"}${Math.abs(Math.round(p * 100))} %`;
const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) }).then((r) => r.json());

/** Chemin SVG d'une série (valeurs nulles ignorées). */
function path(values, w, h, pad = 3) {
  const pts = values.map((v, i) => [i, v]).filter(([, v]) => v != null);
  if (pts.length < 2) return "";
  const vs = pts.map(([, v]) => v);
  const mn = Math.min(...vs), mx = Math.max(...vs), r = mx - mn || mx * 0.1 || 1;
  const n = values.length - 1 || 1;
  return pts.map(([i, v], k) => `${k ? "L" : "M"}${((i / n) * w).toFixed(1)} ${(h - pad - ((v - mn) / r) * (h - 2 * pad)).toFixed(1)}`).join(" ");
}

export function initWatch() {
  const root = document.querySelector("[data-wt]");
  if (!root) return;
  const $ = (s, el = root) => el.querySelector(s);
  const $$ = (s, el = root) => [...el.querySelectorAll(s)];
  const NS = "http://www.w3.org/2000/svg";
  const svgPath = (svg, d, cls) => { const p = document.createElementNS(NS, "path"); p.setAttribute("d", d); if (cls) p.setAttribute("class", cls); svg.appendChild(p); };

  /* Courbes */
  const vs = $("[data-value-spark]");
  if (vs) {
    const d = path(JSON.parse(vs.dataset.valueSpark), 240, 36);
    if (d) { svgPath(vs, `${d} L240 36 L0 36Z`, "area"); svgPath(vs, d, "line"); }
  }
  $$("[data-spark]").forEach((row) => {
    const d = path(JSON.parse(row.dataset.spark), 100, 26);
    if (d) svgPath($("svg", row), d);
  });

  /* Filtres */
  const thr = Number(root.dataset.threshold) / 100;
  let filter = "all";
  const q = $("[data-q]");
  const apply = () => {
    const words = (q.value || "").toLowerCase().split(/\s+/).filter(Boolean);
    let shown = 0;
    $$("[data-row]").forEach((r) => {
      const v = Number(r.dataset.var);
      const ok = (filter === "all" || (filter === "up" && v >= thr) || (filter === "down" && v <= -thr) || (filter === "proj" && r.dataset.proj))
        && words.every((w) => r.dataset.search.includes(w));
      r.hidden = !ok;
      shown += ok;
    });
    const none = $("[data-none]");
    if (none) none.hidden = shown > 0 || !$$("[data-row]").length;
  };
  $$("[data-filter]").forEach((b) => b.addEventListener("click", () => {
    filter = b.dataset.filter;
    $$("[data-filter]").forEach((x) => x.classList.toggle("is-on", x === b));
    apply();
  }));
  q.addEventListener("input", apply);

  /* Détail */
  const box = $("[data-detail]");
  let tier = "p1";
  let current = null;
  const paintDetail = () => {
    const d = current;
    if (!d) return;
    const series = d.series.map((s) => s[tier] ?? s.p1);
    const first = series.find((v) => v != null), last = series[series.length - 1];
    const v = first ? (last - first) / first : 0;
    const vals = series.filter((x) => x != null);
    const mn = vals.length ? Math.min(...vals) : 0, mx = vals.length ? Math.max(...vals) : 0;
    const line = path(series, 400, 150, 10);
    const tone = v > 0.005 ? "up" : v < -0.005 ? "down" : "flat";
    let buyMark = "";
    if (d.buy && vals.length && tier === "p1") {
      const r = mx - mn || mx * 0.1 || 1;
      const y = Math.max(6, Math.min(144, 150 - 10 - ((d.buy.price - mn) / r) * 130));
      buyMark = `<path d="M0 ${y.toFixed(1)}H400" class="buy"/>`;
    }
    const sup = Object.values(d.suppliers);
    box.innerHTML = `
      <div class="wt-detail__id"><span><b>${esc(d.name)}</b><span class="mono wt-muted">${esc(d.ref)}${d.mpn && d.mpn !== d.name ? ` · ${esc(d.mpn)}` : ""}</span></span>
        ${series.length > 1 ? `<span class="wt-pill wt-pill--${v > 0 ? "up" : "down"}">${pctTxt(v)}</span>` : ""}</div>
      <div class="wt-detail__bar"><span class="wt-lbl">Prix sur 90 jours</span>
        <span class="wt-seg">${[["p1", "par 1"], ["p10", "par 10"], ["p100", "par 100"]].map(([k, t]) => `<button type="button" data-tier="${k}" class="${tier === k ? "is-on" : ""}">${t}</button>`).join("")}</span></div>
      <div class="wt-chart">
        ${line ? `<svg viewBox="0 0 400 150" preserveAspectRatio="none" class="is-${tone}" aria-hidden="true">
          <path d="M0 37h400M0 75h400M0 112h400" class="grid"/>${buyMark}<path d="${line} L400 150 L0 150Z" class="area"/><path d="${line}" class="line"/></svg>
          <span class="mono wt-chart__max">${money(mx, d.currency)}</span><span class="mono wt-chart__min">${money(mn, d.currency)}</span>`
          : `<span class="wt-muted wt-chart__empty">${series.length ? "Un seul relevé pour l'instant : la courbe se dessine au fil des nuits." : "Pas encore de relevé."}</span>`}
        ${d.buy && tier === "p1" ? `<span class="wt-chart__buy">┄ ton dernier achat · ${money(d.buy.price, "€")}${d.buy.date ? ` · ${d.buy.date.slice(8, 10)}/${d.buy.date.slice(5, 7)}/${d.buy.date.slice(2, 4)}` : ""}</span>` : ""}
      </div>
      <div class="wt-sups">${sup.map((s) => `<div class="wt-sup"><span class="wt-muted">${esc(s.name)}</span>
        <b class="mono">${s.found ? money(s.price, s.currency) : "introuvable"}</b>
        <span class="wt-muted ${s.stock === 0 ? "wt-up" : ""}">${s.stock == null ? "stock ?" : s.stock === 0 ? "rupture" : `${s.stock.toLocaleString("fr-FR")} en stock`}</span>
        ${s.lifecycle ? `<span class="wt-pill wt-pill--up">${esc(s.lifecycle)}</span>` : ""}</div>`).join("") || `<span class="wt-muted">Aucun fournisseur vérifié.</span>`}</div>
      <span class="wt-muted">Chez toi : <b>${d.quantity}</b>${d.min ? ` (minimum ${d.min})` : ""}.
        ${d.projects.length ? `Utilisé dans ${d.projects.map((p) => `<a href="/projects/${p.id}">${esc(p.name)}</a>`).join(", ")}.` : "Utilisé dans aucun projet en cours."}</span>
      <div class="wt-detail__acts"><a class="btn btn--sm" href="/component/${d.id}">Ouvrir la fiche</a>
        <button type="button" class="btn btn--ghost btn--sm" data-ignore="${d.id}">Ne plus surveiller</button></div>`;
  };
  const pick = async (cid) => {
    $$("[data-row]").forEach((r) => r.classList.toggle("is-sel", r.dataset.row === String(cid)));
    box.classList.add("is-loading");
    try {
      const r = await fetch(root.dataset.detailUrl.replace("/0.json", `/${cid}.json`));
      if (r.ok) { current = await r.json(); paintDetail(); }
    } finally { box.classList.remove("is-loading"); }
  };
  root.addEventListener("click", (e) => {
    const t = e.target.closest("[data-tier]");
    if (t) { tier = t.dataset.tier; paintDetail(); return; }
    const ign = e.target.closest("[data-ignore]");
    if (ign) {
      if (!window.confirm("Ne plus surveiller ce composant ? Ses alertes sont marquées comme vues.")) return;
      post(root.dataset.ignoreUrl.replace("/0", `/${ign.dataset.ignore}`), { ignored: true }).then(() => window.location.reload());
      return;
    }
    if (e.target.closest("a")) return;
    const row = e.target.closest("[data-row], [data-pick]");
    if (row) pick(row.dataset.row || row.dataset.pick);
    const al = e.target.closest("[data-alert]");
    if (al && !al.classList.contains("is-seen")) {
      al.classList.add("is-seen");
      post(root.dataset.seenUrl, { id: Number(al.dataset.alert) });
    }
  });
  $("[data-seen-all]")?.addEventListener("click", (e) => {
    post(root.dataset.seenUrl, {});
    $$("[data-alert]").forEach((a) => a.classList.add("is-seen"));
    e.target.remove();
  });
  const firstRow = $("[data-row]");
  if (firstRow) pick(firstRow.dataset.row);

  /* Vérification à la demande */
  const runBtn = $("[data-run]");
  const prog = $("[data-progress]");
  let poll = null;
  const watch = () => {
    prog.hidden = false;
    runBtn.disabled = true;
    runBtn.querySelector("span").textContent = "Vérification…";
    poll = setInterval(async () => {
      const s = await (await fetch(root.dataset.statusUrl)).json();
      $("[data-progress-bar]").style.width = `${s.total ? Math.round((s.current / s.total) * 100) : 0}%`;
      $("[data-progress-txt]").textContent = s.total ? `${s.current} / ${s.total} · ${s.ref || ""} · ${s.ok} relevés, ${s.failed} échecs` : "Préparation…";
      if (!s.running) { clearInterval(poll); window.location.reload(); }
    }, 1500);
  };
  runBtn.addEventListener("click", async () => {
    const j = await post(root.dataset.runUrl);
    if (j.ok || /déjà/.test(j.error || "")) watch();
  });
  if (root.dataset.running) watch();

  /* Réglages */
  const panel = $("[data-settings]");
  $("[data-settings-toggle]").addEventListener("click", () => { panel.hidden = !panel.hidden; });
  panel.addEventListener("change", async (e) => {
    const el = e.target.closest("[data-set]");
    if (!el) return;
    const body = { [el.dataset.set]: el.type === "checkbox" ? el.checked : el.value };
    const j = await post(root.dataset.settingsUrl, body);
    const msg = $("[data-settings-msg]");
    msg.textContent = j.ok ? "✓ Enregistré." : j.error;
    if (j.ok) {
      const s = j.settings;
      $("[data-sched]").textContent = s.enabled ? `Chaque nuit à ${s.hour} h · alerte au-delà de ±${s.threshold} %` : "Vérification automatique désactivée";
    }
  });
}

/* Mini-courbe de prix sur la fiche composant. Hook : [data-pw-spark]. */
export function initPriceSparks() {
  document.querySelectorAll("[data-pw-spark]").forEach((el) => {
    const svg = el.querySelector("svg");
    const d = path(JSON.parse(el.dataset.pwSpark || "[]"), 100, 20);
    if (!svg || !d) { svg?.remove(); return; }
    const p = document.createElementNS("http://www.w3.org/2000/svg", "path");
    p.setAttribute("d", d);
    svg.appendChild(p);
  });
}
