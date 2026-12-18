/* Projet multi-cartes : onglets, schéma d'assemblage, réglage des cartes, nomenclature, liaisons
   (déclaration, propositions, comparaison broche à broche). Hook : [data-sys]. */

const NS = "http://www.w3.org/2000/svg";
const STATE_COLOR = { ok: "#46c08a", warn: "#e0a64a", bad: "#e8776c", err: "#e8776c", "": "#646d7c" };

function el(parent, tag, attrs, text) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text != null) e.textContent = text;
  parent.appendChild(e);
  return e;
}
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
  .then((r) => r.json()).catch(() => ({ ok: false, error: "StockElec ne répond pas." }));
const getJSON = (url) => fetch(url).then((r) => r.json()).catch(() => ({ ok: false, state: "err", text: "StockElec ne répond pas." }));

/* ── Schéma d'assemblage : principale au centre, « sous la principale » dessous, extensions autour ── */
function drawDiagram(svg, data, onLink) {
  const W = 640, bw0 = 170, bh = 54, gap = 14;
  const mains = data.boards.filter((b) => b.role === "main");
  const unders = data.boards.filter((b) => b.role === "under");
  const exts = data.boards.filter((b) => b.role !== "main" && b.role !== "under");
  const top = exts.length > 4 ? exts.slice(0, Math.ceil(exts.length / 2)) : exts;
  const bottom = exts.length > 4 ? exts.slice(Math.ceil(exts.length / 2)) : [];
  const pos = {};
  const row = (list, y, w = bw0) => {
    const bw = Math.min(w, (W - 20 - gap * (list.length - 1)) / Math.max(1, list.length));
    const total = list.length * bw + (list.length - 1) * gap;
    list.forEach((b, i) => { pos[b.id] = { x: (W - total) / 2 + i * (bw + gap), y, w: bw, h: bh }; });
  };
  let y = 14;
  if (top.length) { row(top, y); y += bh + 70; }
  const coreY = y;
  row(mains.length ? mains : [], y, 300); if (mains.length) y += bh + 6;
  unders.forEach((u) => { row([u], y, 300); y += bh - 6; });
  const coreEnd = y;
  if (top.length || bottom.length) y += 60;
  if (bottom.length) { row(bottom, y); y += bh; }
  const H = Math.max(y + 14, 120);
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.innerHTML = "";
  if (!data.boards.length) {
    el(svg, "text", { x: W / 2, y: 60, "text-anchor": "middle", fill: "var(--text-3)", "font-size": 13 }, "Aucune carte");
    return;
  }
  if (unders.length && mains.length) {
    const xs = [...mains, ...unders].map((b) => pos[b.id]);
    const x0 = Math.min(...xs.map((p) => p.x)) - 10, x1 = Math.max(...xs.map((p) => p.x + p.w)) + 10;
    el(svg, "rect", { x: x0, y: coreY - 10, width: x1 - x0, height: coreEnd - coreY + 16, rx: 12, fill: "none", stroke: "var(--border-2)", "stroke-dasharray": "5 4" });
  }
  // liaisons d'abord (sous les cartes)
  const g = el(svg, "g", {});
  const anchor = (p, toward) => {
    if (toward.y > p.y + p.h) return { x: p.x + p.w / 2, y: p.y + p.h };
    if (toward.y + toward.h < p.y) return { x: p.x + p.w / 2, y: p.y };
    return toward.x > p.x ? { x: p.x + p.w, y: p.y + p.h / 2 } : { x: p.x, y: p.y + p.h / 2 };
  };
  data.links.forEach((l, i) => {
    const A = pos[l.a], B = pos[l.b];
    if (!A || !B) return;
    let a = anchor(A, B), b = anchor(B, A);
    const color = STATE_COLOR[l.state] || STATE_COLOR[""];
    let d;
    if (a.y === b.y || Math.abs(a.y - b.y) < 20) {
      const bulge = Math.max(a.x, b.x) + 50;
      a = { x: A.x + A.w, y: A.y + A.h / 2 }; b = { x: B.x + B.w, y: B.y + B.h / 2 };
      d = `M${a.x},${a.y} C${bulge},${a.y} ${bulge},${b.y} ${b.x},${b.y}`;
    } else {
      const my = (a.y + b.y) / 2;
      d = `M${a.x},${a.y} C${a.x},${my} ${b.x},${my} ${b.x},${b.y}`;
    }
    const path = el(g, "path", { d, fill: "none", stroke: color, "stroke-width": 2.5, class: "sys-dg-link" });
    const label = `${l.state === "bad" || l.state === "warn" ? "⚠ " : ""}${l.a_ref} ↔ ${l.b_ref}${l.mirror ? " · miroir" : ""}`;
    const mx = (a.x + b.x) / 2 + (Math.abs(a.y - b.y) < 20 ? 60 : 0), my = (a.y + b.y) / 2;
    const tw = label.length * 6.4 + 12;
    const lg = el(g, "g", { class: "sys-dg-label", transform: `translate(${mx - tw / 2},${my - 9})` });
    el(lg, "rect", { width: tw, height: 18, rx: 4, fill: "var(--bg)", stroke: color });
    el(lg, "text", { x: 6, y: 13, fill: color, "font-size": 10.5, "font-family": "var(--mono)" }, label);
    for (const t of [path, lg]) t.addEventListener("click", () => onLink(l.id));
  });
  data.boards.forEach((b) => {
    const p = pos[b.id];
    if (!p) return;
    const a = el(svg, "a", { href: b.url });
    el(a, "rect", { x: p.x, y: p.y, width: p.w, height: p.h, rx: 10, fill: "var(--surface-2)", stroke: b.role === "main" ? "var(--accent)" : "var(--border-2)", "stroke-width": b.role === "main" ? 2 : 1 });
    const maxc = Math.floor((p.w - 20) / 7.4);
    const name = b.name.length > maxc ? b.name.slice(0, maxc - 1) + "…" : b.name;
    el(a, "text", { x: p.x + 12, y: p.y + 22, fill: "var(--text)", "font-weight": 700, "font-size": 13 }, name + (b.qty > 1 ? `  ×${b.qty}` : ""));
    el(a, "circle", { cx: p.x + 16, cy: p.y + 38, r: 4, fill: data.colors[b.status] || "#888" });
    el(a, "text", { x: p.x + 25, y: p.y + 42, fill: "var(--text-3)", "font-size": 11 }, `${data.names[b.status] || b.status}${b.rev ? " · " + b.rev : ""}`);
  });
}

/* ── Détail d'une liaison ── */
function renderDetail(box, j, lid, base, reload) {
  if (j.state === "running") {
    box.innerHTML = `<p class="sys-note" style="padding:20px">${esc(j.text)}</p>`;
    setTimeout(reload, 1500);
    return;
  }
  if (!j.rows) {
    box.innerHTML = `<div class="sys-detail__head"><b>${esc(j.a_name || "")} ${esc(j.a_ref || "")} ↔ ${esc(j.b_name || "")} ${esc(j.b_ref || "")}</b>
      <button class="sys-linkbtn sys-linkbtn--danger" type="button" data-del>Supprimer</button></div>
      <p class="sys-alert">${esc(j.text)}${j.available ? `<br>Connecteurs trouvés : ${esc(j.available.join(", "))}` : ""}</p>`;
  } else {
    const cls = { bad: "is-bad", warn: "is-warn", acc: "is-acc", free: "is-free", ok: "" };
    const res = (r) => {
      if (r.lvl === "ok") return `<span class="is-ok">✓</span>`;
      if (r.lvl === "free") return `<span class="sys-dim">libre</span>`;
      if (r.lvl === "acc") return `<span class="sys-dim">${esc(r.msg)} · accepté</span> <button class="sys-linkbtn" type="button" data-unconfirm="${esc(r.pa)}">annuler</button>`;
      let btn = "";
      if (r.lvl === "warn") {
        btn = r.msg.startsWith("noms") || r.msg.startsWith("signal")
          ? ` <button class="sys-linkbtn" type="button" data-confirm-pin="${esc(r.pa)}" data-v="same">Oui, c'est le même</button>`
          : ` <button class="sys-linkbtn" type="button" data-confirm-pin="${esc(r.pa)}" data-v="nc">C'est voulu</button>`;
      }
      return `<span class="${r.lvl === "bad" ? "is-bad" : "is-warn"}">${esc(r.msg)}</span>${btn}`;
    };
    const kindCls = (k) => (k === "pwr" ? "is-pwr" : k === "gnd" ? "is-gnd" : "");
    const showAll = box.dataset.all === "1";
    const rows = j.rows.filter((r) => showAll || r.lvl !== "free");
    box.innerHTML = `
      <div class="sys-detail__head">
        <b>${esc(j.a_name)} ${esc(j.a_ref)} ↔ ${esc(j.b_name)} ${esc(j.b_ref)}</b>
        <span class="sys-chip">${j.count} broches${j.two_rows ? " · 2 rangées" : ""}</span>
        <span class="sys-state sys-state--${esc(j.state)}">${esc(j.text)}</span>
        <span class="sys-detail__acts">
          <label class="sys-check"><input type="checkbox" data-mirror ${j.mirror ? "checked" : ""}> ${esc(j.b_name)} retournée / nappe (miroir)</label>
          <button class="sys-linkbtn" type="button" data-mount title="Les révisions actuelles (${esc(j.a_rev || "sans rév.")} / ${esc(j.b_rev || "sans rév.")}) ont été assemblées et marchent">Montées ensemble</button>
          <button class="sys-linkbtn sys-linkbtn--danger" type="button" data-del>Supprimer</button>
        </span>
      </div>
      <p class="sys-note">Lu dans les schémas actuels (${esc(j.a_name)} ${esc(j.a_rev)}, ${esc(j.b_name)} ${esc(j.b_rev)}), refait à chaque ouverture après un enregistrement dans KiCad.${j.mirror ? " Miroir : " + (j.two_rows ? "les rangées sont inversées (1↔2, 3↔4…)." : "l'ordre des broches est inversé.") : ""}</p>
      <div class="sys-tablewrap"><table class="sys-t sys-pins">
        <tr><th>Broche</th><th>${esc(j.a_name)} · ${esc(j.a_ref)}</th><th></th><th>${esc(j.b_name)} · ${esc(j.b_ref)}</th><th>Broche</th><th>Résultat</th></tr>
        ${rows.map((r) => `<tr class="${cls[r.lvl] || ""}"><td class="mono sys-dim">${esc(r.pa)}</td><td class="mono ${kindCls(r.ka)}">${esc(r.na || "—")}</td><td class="sys-dim">⇄</td><td class="mono ${kindCls(r.kb)}">${esc(r.nb || "—")}</td><td class="mono sys-dim">${esc(r.pb)}</td><td>${res(r)}</td></tr>`).join("")}
      </table></div>
      ${j.rows.some((r) => r.lvl === "free") ? `<button class="sys-linkbtn" type="button" data-all style="margin:8px 10px">${showAll ? "Masquer" : "Afficher"} les broches libres</button>` : ""}`;
  }
  const url = `${base}/links/${lid}`;
  box.querySelector("[data-del]")?.addEventListener("click", async () => {
    if (!window.confirm("Supprimer cette liaison ?")) return;
    await post(`${url}/delete`);
    window.location.href = `${window.location.pathname}?tab=liaisons`;
  });
  box.querySelector("[data-mirror]")?.addEventListener("change", async (e) => { await post(url, { mirror: e.target.checked }); reload(); });
  box.querySelector("[data-mount]")?.addEventListener("click", async (e) => {
    const l = window.__sysData.links.find((x) => x.id === lid);
    const r = await post(`${base}/compat`, { a: l.a, b: l.b });
    e.target.textContent = r.ok ? "Noté ✓" : "Impossible";
  });
  box.querySelectorAll("[data-confirm-pin]").forEach((b) => b.addEventListener("click", async () => {
    await post(url, { confirm: { [b.dataset.confirmPin]: b.dataset.v } }); reload();
  }));
  box.querySelectorAll("[data-unconfirm]").forEach((b) => b.addEventListener("click", async () => {
    await post(url, { confirm: { [b.dataset.unconfirm]: null } }); reload();
  }));
  box.querySelector("[data-all]")?.addEventListener("click", () => { box.dataset.all = box.dataset.all === "1" ? "0" : "1"; renderDetail(box, j, lid, base, reload); });
}

export function initSystem() {
  const root = document.querySelector("[data-sys]");
  if (!root) return;
  const $ = (s) => root.querySelector(s);
  const $$ = (s) => [...root.querySelectorAll(s)];
  const base = root.dataset.base;
  let data;
  try { data = JSON.parse($("[data-sys-data]").textContent); } catch (_) { data = { boards: [], links: [] }; }
  window.__sysData = data;

  /* Onglets (gardés dans l'URL pour revenir au même endroit après un envoi de formulaire) */
  const setTab = (t) => {
    $$("[data-sys-tab]").forEach((b) => b.classList.toggle("is-on", b.dataset.sysTab === t));
    $$("[data-sys-pane]").forEach((p) => { p.hidden = p.dataset.sysPane !== t; });
    const u = new URL(window.location.href);
    u.searchParams.set("tab", t);
    window.history.replaceState(null, "", u);
  };
  $$("[data-sys-tab]").forEach((b) => b.addEventListener("click", () => setTab(b.dataset.sysTab)));
  setTab(["cartes", "bom", "liaisons", "journal"].includes(root.dataset.tab) ? root.dataset.tab : "cartes");
  $$("[data-sys-go]").forEach((b) => b.addEventListener("click", () => {
    setTab(b.dataset.sysGo);
    const target = $(`[data-sys-panel-focus="${b.dataset.sysFocus}"]`);
    if (target) { target.scrollIntoView({ behavior: "smooth", block: "center" }); target.classList.add("is-flash"); setTimeout(() => target.classList.remove("is-flash"), 1200); }
  }));
  $$("[data-sys-toggle]").forEach((b) => b.addEventListener("click", () => {
    const p = $(`[data-sys-panel="${b.dataset.sysToggle}"]`);
    if (p) p.hidden = !p.hidden;
  }));

  /* Rôle et quantité des cartes : enregistrés tout de suite */
  $$("[data-sys-board]").forEach((inp) => inp.addEventListener("change", async () => {
    const r = await post(`${base}/boards/${inp.dataset.sysBoard}`, { [inp.dataset.field]: inp.value });
    if (r.ok) window.location.reload();
  }));

  /* Nomenclature : par composant / par carte, manquants seulement */
  $$("[data-sys-bomview]").forEach((b) => b.addEventListener("click", () => {
    $$("[data-sys-bomview]").forEach((x) => x.classList.toggle("is-on", x === b));
    $$("[data-sys-bom]").forEach((t) => { t.hidden = t.dataset.sysBom !== b.dataset.sysBomview; });
  }));
  $("[data-sys-onlyshort]")?.addEventListener("change", (e) => {
    $$("[data-sys-bom] tr[data-state]").forEach((tr) => { tr.hidden = e.target.checked && tr.dataset.state === "ok"; });
  });
  $("[data-sys-bomform]")?.addEventListener("change", (e) => {
    if (e.target.name === "n" || e.target.name === "x") e.currentTarget.submit();
  });

  /* Liaisons : détail */
  const detail = $("[data-sys-detail]");
  const openLink = (lid) => {
    setTab("liaisons");
    $$("[data-sys-link]").forEach((b) => b.classList.toggle("is-on", +b.dataset.sysLink === lid));
    detail.innerHTML = `<p class="sys-note" style="padding:20px">Lecture des schémas…</p>`;
    const load = () => getJSON(`${base}/links/${lid}/check?wait=20`).then((j) => {
      renderDetail(detail, j, lid, base, load);
      const btn = $(`[data-sys-link="${lid}"]`);
      if (btn && j.state !== "running") {
        btn.dataset.state = j.state;
        btn.querySelector(".sys-pair__ic").textContent = { ok: "✓", bad: "⚠", warn: "⚠", err: "!" }[j.state] || "·";
        btn.querySelector("small").textContent = j.text + (j.mirror ? " · miroir" : "");
      }
    });
    load();
  };
  $$("[data-sys-link]").forEach((b) => b.addEventListener("click", () => openLink(+b.dataset.sysLink)));
  const svg = $("[data-sys-diagram]");
  if (svg) drawDiagram(svg, data, openLink);
  const params = new URL(window.location.href).searchParams;
  const want = params.get("link");
  if (want) openLink(+want);

  /* Déclarer une liaison : les connecteurs viennent du schéma de chaque carte */
  const form = $("[data-sys-declare]");
  $$("[data-sys-conn-board]").forEach((sel) => sel.addEventListener("change", async () => {
    const side = sel.dataset.sysConnBoard;
    const refSel = $(`[data-sys-conn-ref="${side}"]`);
    refSel.innerHTML = `<option value="">lecture du schéma…</option>`;
    if (!sel.value) { refSel.innerHTML = `<option value="">connecteur</option>`; return; }
    const j = await getJSON(`${base}/connectors/${sel.value}`);
    refSel.innerHTML = j.ok && j.items.length
      ? j.items.map((c) => `<option value="${esc(c.ref)}">${esc(c.ref)} · ${c.count} broches</option>`).join("")
      : `<option value="">${esc(j.error || "aucun connecteur")}</option>`;
  }));
  form?.addEventListener("submit", async (e) => {
    e.preventDefault();
    const f = new FormData(form);
    const msg = $("[data-sys-declare-msg]");
    msg.textContent = "Vérification…";
    const j = await post(`${base}/links/add`, { a: f.get("a"), a_ref: f.get("a_ref"), b: f.get("b"), b_ref: f.get("b_ref"), mirror: !!f.get("mirror") });
    if (!j.ok) { msg.textContent = j.error; return; }
    window.location.href = `${window.location.pathname}?tab=liaisons&link=${j.id}`;
  });

  /* Propositions automatiques */
  const sugBox = $("[data-sys-suggestions]");
  $("[data-sys-suggest]")?.addEventListener("click", async () => {
    sugBox.hidden = false;
    sugBox.innerHTML = `<p class="sys-note">Lecture des schémas des cartes…</p>`;
    const j = await getJSON(`${base}/links/suggest`);
    if (!j.ok || !j.items.length) { sugBox.innerHTML = `<p class="sys-note">${esc(j.error || "Rien à proposer : aucun connecteur de même brochage avec des signaux en commun.")}</p>`; return; }
    sugBox.innerHTML = j.items.map((s, i) => `<div class="sys-sug"><span><b>${esc(s.a_name)} ${esc(s.a_ref)}</b> ↔ <b>${esc(s.b_name)} ${esc(s.b_ref)}</b>
      <small>${s.count} broches · ${s.same}/${s.total} signaux de même nom${s.mirror ? " · en miroir" : ""}</small></span>
      <button class="btn btn--sm" type="button" data-sug="${i}">Déclarer</button></div>`).join("");
    sugBox.querySelectorAll("[data-sug]").forEach((b) => b.addEventListener("click", async () => {
      const s = j.items[+b.dataset.sug];
      b.disabled = true; b.textContent = "…";
      const r = await post(`${base}/links/add`, { a: s.a, a_ref: s.a_ref, b: s.b, b_ref: s.b_ref, mirror: s.mirror });
      if (r.ok) window.location.href = `${window.location.pathname}?tab=liaisons&link=${r.id}`;
      else b.textContent = r.error || "Erreur";
    }));
  });
  if (params.get("suggest") && $("[data-sys-suggest]")) $("[data-sys-suggest]").click();   // juste après la création
}
