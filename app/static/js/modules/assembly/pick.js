/* Étape 1 · Kit : sortir les pièces tiroir par tiroir, avec une marge sur les petits boîtiers. */

import { ledKit, ledKitOff } from "../leds.js";
import { esc, nb, plural, postJson } from "./util.js";

export function createPick(ctx) {
  const { root, store, $, $$ } = ctx;
  const { st, lines } = store;
  const list = $("[data-pick-list]");

  /** Tiroirs dans l'ordre des cases, puis ce qui n'est pas rangé, puis ce qui n'est pas en stock. */
  function groups() {
    const map = new Map();
    const add = (key, head, sub, l) => { if (!map.has(key)) map.set(key, { key, head, sub, rows: [] }); map.get(key).rows.push(l); };
    [...lines].sort((a, b) => (a.storage + a.tray).localeCompare(b.storage + b.tray) || (a.idx || 0) - (b.idx || 0)).forEach((l) => {
      if (l.loc) add(`t${l.tray_id}`, `Tiroir ${l.tray}${l.tray_name ? ` · ${l.tray_name}` : ""}`, l.storage, l);
      else if (l.component_id) add("unplaced", "Pas encore rangé", "dans ton stock, mais sans case", l);
      else add("absent", "Pas dans ton stock", "à trouver ailleurs : rien ne sera décompté", l);
    });
    const rank = (g) => (g.key === "absent" ? 2 : g.key === "unplaced" ? 1 : 0);
    return [...map.values()].sort((a, b) => rank(a) - rank(b));
  }
  const nextTray = () => groups().find((g) => g.key.startsWith("t") && g.rows.some((l) => !st.picked.has(l.id)));

  function pill(l) {
    if (!l.component_id) return `<span class="asm-pill asm-pill--off">hors stock</span>`;
    if (store.short(l)) return `<span class="asm-pill asm-pill--warn">manque ${store.need(l) - l.stock}</span>`;
    const after = l.stock - store.pickQty(l);
    return `<span class="asm-pill asm-pill--ok">${nb(l.stock)} en stock</span>${after >= 0 && l.min && after <= l.min ? `<span class="asm-muted"> · il en restera ${after}</span>` : ""}`;
  }

  function paintList() {
    list.innerHTML = groups().map((g) => {
      const left = g.rows.filter((l) => !st.picked.has(l.id)).length;
      return `<div class="asm-group"><span class="asm-lbl">${esc(g.head)}</span><span class="asm-muted">${esc(g.sub)}</span>
        ${left ? `<button type="button" class="asm-link" data-pick-all="${g.key}">tout cocher</button>` : `<span class="asm-ok">✓</span>`}</div>`
        + g.rows.map((l) => {
          const done = st.picked.has(l.id);
          const order = l.order + 1;
          return `<button type="button" class="asm-row ${done ? "is-done" : ""}" data-pick="${l.id}" aria-pressed="${done}">
            <span class="asm-box">${done ? "✓" : ""}</span>
            <span>${l.loc ? `<span class="asm-loc">${esc(l.loc)}</span>` : ""}</span>
            <span class="asm-row__name"><b>${esc(l.name)}</b><span class="mono">${esc(l.refs.join(" "))}</span></span>
            <span class="asm-muted mono" title="Ordre de soudure">n° ${order} · ${esc(l.pkg_key || l.package)}</span>
            <span class="asm-row__qty"><b class="mono">${store.need(l)}</b>${l.margin ? `<span class="asm-margin">+${l.margin}</span>` : ""} pcs</span>
            <span class="asm-row__state">${pill(l)}</span></button>`;
        }).join("");
    }).join("") || `<p class="asm-empty">La nomenclature du projet est vide : importe une BOM depuis la page du projet.</p>`;
  }

  function paintNextTray() {
    const g = nextTray();
    const box = $("[data-next-tray]");
    if (!g) { box.innerHTML = `<span class="asm-lbl">Tiroirs</span><b class="asm-big-ok">✓ Tout ce qui est rangé est sorti</b>`; return; }
    const l0 = g.rows[0];
    const grid = store.data.trays[l0.tray_id];
    const todo = new Set(g.rows.filter((l) => !st.picked.has(l.id)).map((l) => l.idx));
    const taken = new Set(g.rows.filter((l) => st.picked.has(l.id)).map((l) => l.idx));
    const cell = (c) => `<span data-idx="${c.idx}" class="asm-cell ${todo.has(c.idx) ? "is-todo" : taken.has(c.idx) ? "is-taken" : c.used ? "is-used" : ""}"
      style="grid-column: span ${c.w}; grid-row: span ${c.h}" title="${esc(`${grid.tray.prefix ? `${grid.tray.prefix}-` : ""}${grid.tray.code}${c.idx} ${c.desc}`)}">${grid.tray.cols <= 12 ? c.idx : ""}</span>`;
    box.innerHTML = `<span class="asm-lbl">Prochain tiroir</span>
      <span class="asm-next"><b class="mono">${esc(l0.tray)}</b><span class="asm-muted">${esc(l0.storage)}${l0.tray_name ? ` · ${esc(l0.tray_name)}` : ""} — ${plural(todo.size, "case")} à ouvrir</span></span>
      ${grid ? `<div class="asm-grid" data-tray="${l0.tray_id}" style="--cols:${grid.tray.cols}">${grid.cells.map(cell).join("")}</div>` : ""}`;
  }

  function paintMissing() {
    const miss = lines.filter((l) => store.short(l) || !l.component_id);
    const box = $("[data-missing]");
    box.hidden = !miss.length;
    if (!miss.length) return;
    const linked = lines.filter((l) => l.component_id);
    const buildable = Math.min(...linked.map((l) => Math.floor(l.stock / l.per)), Infinity);
    box.innerHTML = `<b>${miss.length > 1 ? `${miss.length} lignes posent problème` : "Une ligne pose problème"}</b>`
      + miss.map((l) => `<span class="asm-muted"><span class="mono">${esc(l.refs.join(" "))}</span> · ${esc(l.name)} : ${l.component_id ? `${l.stock} en stock pour ${store.need(l)}` : "pas dans ton stock"}</span>`).join("")
      + (Number.isFinite(buildable) && buildable >= 1 && buildable < st.boards ? `<span class="asm-muted">Avec le stock actuel : ${plural(buildable, "carte")} complète${buildable > 1 ? "s" : ""}.</span>` : "")
      + `<span class="asm-muted">Tu peux souder sans : touche <kbd>M</kbd> sur la ligne, elle passera dans « à finir ».</span>`
      + `<a class="btn btn--ghost btn--sm" href="${esc(root.dataset.orderUrl)}&boards=${st.boards}">Commander ce qui manque</a>`;
  }

  list.addEventListener("click", (e) => {
    const all = e.target.closest("[data-pick-all]");
    if (all) { store.actions.pickAll(groups().find((g) => g.key === all.dataset.pickAll)?.rows.map((l) => l.id) || []); return; }
    const b = e.target.closest("[data-pick]");
    if (b) store.actions.togglePicked(Number(b.dataset.pick));
  });
  $("[data-print]").addEventListener("click", () => window.print());

  /* ───────── Marges de perte ───────── */
  const dlg = $("[data-margins-dialog]");
  const fields = $("[data-margins-fields]");
  const SIZES = ["0201", "0402", "0603", "0805", "1206"];
  $("[data-margins-open]").addEventListener("click", () => {
    const m = store.data.margins;
    fields.innerHTML = SIZES.map((k) => `<label><span class="mono">${k}</span><input type="number" min="0" max="50" value="${m[k] || 0}" data-margin="${k}"> pcs</label>`).join("");
    dlg.showModal();
  });
  $("[data-margins-cancel]").addEventListener("click", () => dlg.close());
  dlg.addEventListener("close", async () => {
    if (dlg.returnValue !== "ok") return;
    dlg.returnValue = "";
    const margins = Object.fromEntries($$("[data-margin]", fields).map((i) => [i.dataset.margin, Number(i.value) || 0]));
    try {
      const j = await postJson(root.dataset.settingsUrl, { margins });
      store.data.margins = j.margins;
      lines.forEach((l) => { l.margin = j.margins[l.pkg_key] || 0; });
      paint();
    } catch (_) { ctx.toast("Marges non enregistrées (StockElec ne répond pas)."); }
  });

  /* ───────── LED du rangement : les cases du kit s'allument ───────── */
  const leds = root.dataset.leds === "1";
  let kitOn = false;
  function paintLeds() {
    if (!leds) return;
    if (st.phase !== "pick") { if (kitOn) { kitOn = false; ledKitOff(); } return; }
    const left = lines.filter((l) => l.tray_id && l.idx && !st.picked.has(l.id));
    const tray = nextTray()?.rows[0].tray_id ?? null;
    const pair = (l) => [l.tray_id, l.idx];
    kitOn = true;
    ledKit(left.filter((l) => l.tray_id === tray).map(pair), left.filter((l) => l.tray_id !== tray).map(pair));
  }
  if (leds) {
    window.addEventListener("pagehide", () => { if (kitOn) ledKitOff(); });
    const front = $("[data-led-front]");
    setInterval(async () => {
      if (st.phase !== "pick" || document.hidden) return;
      let snap;
      try { snap = await (await fetch("/leds/etat", { cache: "no-store" })).json(); } catch (_) { return; }
      const byTray = {};
      (snap.lit || []).forEach((t) => { if (t.t != null) (byTray[t.t] ||= []).push(t); });
      if (front) {
        front.hidden = false;
        $$("[data-led-tray-tile]", front).forEach((el) => {
          const lit = byTray[el.dataset.ledTrayTile] || [];
          el.classList.toggle("is-lit", lit.length > 0);
          el.classList.toggle("is-blink", lit.some((x) => x.blink));
          el.style.setProperty("--led", (lit.find((x) => x.blink) || lit[0])?.color || "");
        });
      }
      const grid = $("[data-next-tray] .asm-grid");
      $$("[data-next-tray] .asm-cell").forEach((el) => el.classList.remove("led-on"));
      (byTray[grid?.dataset.tray] || []).forEach((t) => { if (t.c != null) $(`[data-next-tray] .asm-cell[data-idx="${t.c}"]`)?.classList.add("led-on"); });
    }, 1000);
  }

  function paint() {
    paintList();
    paintNextTray();
    paintMissing();
  }
  return { paint, paintLeds };
}
