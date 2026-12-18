/* Rangement lumineux, version simple : un meuble avec l'IP de son ESP32 a des LED.
   « Montrer », préparation de kit, simulation à l'écran, plan de câblage. */

const post = (url, body) => fetch(url, {
  method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}),
}).then((r) => r.json());
const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const getJson = (url) => fetch(url, { cache: "no-store" }).then((r) => r.json());

/* ───────── Préparation de kit (appelé par la page Assemblage) ───────── */
let kitTimer = null, kitLast = "";
export function ledKit(now, todo) {
  const body = JSON.stringify({ now, todo });
  if (body === kitLast) return;
  kitLast = body;
  clearTimeout(kitTimer);
  kitTimer = setTimeout(() => post("/leds/kit", { now, todo }).catch(() => {}), 250);
}
export function ledKitOff() {
  kitLast = "";
  clearTimeout(kitTimer);
  try { navigator.sendBeacon("/leds/kit", new Blob(["{}"], { type: "application/json" })); } catch (_) { /* rien */ }
}

/* ───────── Bouton « Montrer » (fiche composant) ───────── */
export function initLedLocate() {
  document.querySelectorAll("[data-led-locate]").forEach((btn) => btn.addEventListener("click", async () => {
    const out = btn.parentElement.querySelector("[data-led-msg]");
    btn.disabled = true;
    try {
      const j = await post("/leds/montrer", { component_id: btn.dataset.ledLocate });
      if (out) { out.textContent = j.msg || ""; out.hidden = false; }
    } catch (_) {
      if (out) { out.textContent = "StockElec ne répond pas."; out.hidden = false; }
    }
    btn.disabled = false;
  }));
}

/* ───────── Page Rangement ───────── */
export function initLedRangement() {
  const payload = document.querySelector("[data-rg-payload]");
  if (!payload) return;
  const codeById = Object.fromEntries([...document.querySelectorAll(".rg-plateau")].map((p) => [p.dataset.trayId, p.dataset.plateau]));
  const strip = document.querySelector("[data-led-strip]");
  const storageId = strip?.dataset.storage;

  /* Simulation : ce qui est allumé « en vrai » brille aussi à l'écran ; état de l'ESP32 */
  let litEls = [];
  const poll = async () => {
    if (document.hidden) return;
    let snap;
    try { snap = await getJson("/leds/etat"); } catch (_) { return; }
    litEls.forEach((el) => el.classList.remove("led-lit", "led-blink", "led-dim"));
    litEls = [];
    (snap.lit || []).forEach((t) => {
      const code = codeById[t.t];
      if (!code) return;
      const el = t.c == null ? document.querySelector(`.rg-tab[data-tray="${code}"]`)
        : document.querySelector(`.rg-plateau[data-plateau="${code}"] .rg-cell[data-cell="${code}${t.c}"]`);
      if (!el) return;
      el.style.setProperty("--led", t.color);
      el.classList.add("led-lit");
      if (t.blink) el.classList.add("led-blink");
      if (t.dim) el.classList.add("led-dim");
      litEls.push(el);
    });
    if (strip) {
      const s = (snap.strips || []).find((x) => x.id === storageId);
      const pill = strip.querySelector("[data-led-pill]");
      const [cls, txt] = !s ? ["", "💡 …"] : s.online === true ? ["ok", "💡 en ligne"] : s.online === false ? ["err", "💡 ne répond pas"] : ["", "💡 …"];
      pill.className = `set-pill ${cls ? `set-pill--${cls}` : ""}`;
      pill.textContent = txt;
    }
  };
  poll();
  setInterval(poll, 1000);

  /* Menu contextuel « Montrer » (événement envoyé par rangement.js) */
  document.addEventListener("rg:locate", async (e) => {
    const cellId = e.detail.cell;
    const code = cellId.replace(/\d+$/, "");
    const pl = document.querySelector(`.rg-plateau[data-plateau="${code}"]`);
    await post("/leds/montrer", { tray_id: Number(pl?.dataset.trayId), idx: Number(cellId.slice(code.length)) });
    poll();
  });

  /* Barre du meuble : faire défiler, plan de câblage, tout éteindre */
  if (strip) {
    const modal = document.querySelector("[data-led-plan-modal]");
    const M = (s) => modal.querySelector(s);
    const url = (end) => `/leds/meuble/${encodeURIComponent(storageId)}/${end}`;
    const paintPlan = (p) => {
      strip.querySelector("[data-led-total]").textContent = p.total;
      M("[data-led-F]").textContent = p.F;
      M("[data-led-F2]").textContent = p.F;
      M("[data-led-nf]").textContent = p.nf > 1 ? `${p.nf} LED` : "1 LED";
      M("[data-led-C]").textContent = p.C;
      M("[data-led-T]").textContent = p.total;
      M("[data-led-fway]").textContent = p.rev_f ? "du dernier tiroir au premier" : "du premier tiroir au dernier";
      M("[data-led-plan-furn]").innerHTML = p.trays.map((t) => {
        const cells = [];
        for (let i = 1; i <= t.cols * t.rows; i++) cells.push(`<span>${t.units[i]}</span>`);
        const side = (v, txt) => `<button type="button" class="${t.entree === v ? "on" : ""}" data-led-entree="${v}" aria-pressed="${t.entree === v}">${txt}</button>`;
        return `<div class="led-pd" data-tray="${t.id}"><span class="led-pd__f" title="LED de façade (GPIO 1)">${esc(t.front_txt)}</span>
          <div class="led-pd__tete"><b class="mono">${esc(t.label)}</b>
            <span class="led-pd__ent" title="Côté où arrive le câble, rangée du fond">câble ${side("gauche", "◀ gauche")}${side("droite", "droite ▶")}</span>
            <button class="btn btn--ghost btn--xs" type="button" data-led-atelier title="Appliquer le fichier tiroir_….json de l'Atelier Gridfinity">Atelier…</button></div>
          <div class="led-pd__grille"><small>fond</small>
            <div class="led-pd__cells" style="grid-template-columns:repeat(${t.cols}, minmax(0, 1fr))">${cells.join("")}</div><small>façade</small></div></div>`;
      }).join("") || `<p class="led-plan__note">Ce meuble n'a pas encore de tiroir.</p>`;
    };
    const loadPlan = async () => paintPlan(await getJson(url("plan")));
    loadPlan();
    /* Faire défiler : le tiroir affiché (sa façade puis ses cases). Le bouton affiche la durée. */
    const chaseBtn = strip.querySelector("[data-led-chase]");
    let chaseTimer = null;
    chaseBtn.addEventListener("click", async () => {
      const shown = [...document.querySelectorAll(".rg-plateau[data-tray-id]")].find((p) => p.offsetParent !== null);
      const r = await post(url("defiler"), shown ? { tray_id: Number(shown.dataset.trayId) } : {});
      clearTimeout(chaseTimer);
      if (r && r.ok) {
        chaseBtn.textContent = `Défilement… ${r.seconds} s`;
        chaseBtn.title = r.msg;
        chaseTimer = setTimeout(() => { chaseBtn.textContent = "Faire défiler"; }, (r.seconds + 1) * 1000);
      } else {
        chaseBtn.textContent = (r && r.msg) || "Impossible";
        chaseTimer = setTimeout(() => { chaseBtn.textContent = "Faire défiler"; }, 3000);
      }
    });
    strip.querySelector("[data-led-off]").addEventListener("click", () => post("/leds/eteindre").then(poll));
    const close = () => { modal.hidden = true; };
    strip.querySelector("[data-led-plan]").addEventListener("click", async () => { await loadPlan(); modal.hidden = false; });
    M("[data-led-plan-close]").addEventListener("click", close);
    modal.addEventListener("click", (e) => { if (e.target === modal) close(); });
    document.addEventListener("keydown", (e) => { if (!modal.hidden && e.key === "Escape") close(); });
    modal.querySelectorAll("[data-led-rev]").forEach((b) => b.addEventListener("click", async () => {
      paintPlan(await post(url("inverser")));
    }));
    // côté d'arrivée du câble, et fichier de l'Atelier Gridfinity, tiroir par tiroir
    const fichier = Object.assign(document.createElement("input"), { type: "file", accept: ".json,application/json", hidden: true });
    modal.append(fichier);
    let trayAtelier = null;
    M("[data-led-plan-furn]").addEventListener("click", async (e) => {
      const tray = e.target.closest("[data-tray]")?.dataset.tray;
      const ent = e.target.closest("[data-led-entree]");
      if (tray && ent) paintPlan(await post(`/leds/tiroir/${tray}/arrivee`, { entree: ent.dataset.ledEntree }));
      if (tray && e.target.closest("[data-led-atelier]")) { trayAtelier = tray; fichier.value = ""; fichier.click(); }
    });
    fichier.addEventListener("change", async () => {
      if (!fichier.files[0] || !trayAtelier) return;
      let data;
      try { data = JSON.parse(await fichier.files[0].text()); } catch (_) { data = {}; }
      const r = await fetch(`/leds/tiroir/${trayAtelier}/atelier`, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(data) }).then((x) => x.json());
      if (!r.ok) { M("[data-led-atelier-msg]").textContent = r.msg || "Fichier refusé."; return; }
      location.reload();                      // la grille du tiroir a peut-être changé de taille
    });
  }

  /* Panneau « Gérer les meubles » : nombre de LED et état de l'ESP32 sous chaque meuble */
  const paintRow = async (row) => {
    const out = row.querySelector("[data-furn-led]");
    const inp = row.querySelector("[data-f=led_ip]");
    if (!out || !inp) return;
    const ip = inp.value.trim();
    const id = row.dataset.furnId;
    let count = "";
    if (id) {
      const p = await getJson(`/leds/meuble/${encodeURIComponent(id)}/plan`).catch(() => null);
      if (p?.ok) count = `<span><i class="led-dot f"></i> <b>${p.F}</b> façade${p.F > 1 ? "s" : ""}</span><span><i class="led-dot c"></i> <b>${p.C}</b> cases</span><span class="led-muted">→ WLED : <b>${p.total}</b> LED</span>`;
    }
    if (!ip) { out.innerHTML = id ? `<span class="led-muted">sans IP, pas de LED</span>` : ""; return; }
    out.innerHTML = `<span class="set-pill">vérification…</span>${count}`;
    const j = await post("/leds/detecter", { host: ip }).catch(() => ({ ok: false }));
    const pill = out.querySelector(".set-pill");
    if (pill) { pill.className = `set-pill set-pill--${j.ok ? "ok" : "err"}`; pill.textContent = j.ok ? "ESP32 en ligne" : "ESP32 ne répond pas"; pill.title = j.msg || ""; }
  };
  const wireRow = (row) => {
    const inp = row.querySelector("[data-f=led_ip]");
    if (!inp) return;
    let t = null;
    inp.addEventListener("input", () => { clearTimeout(t); t = setTimeout(() => paintRow(row), 600); });
  };
  document.querySelectorAll("[data-furn-row]").forEach(wireRow);
  document.addEventListener("rg:furn-open", () => document.querySelectorAll("[data-furn-row]").forEach(paintRow));
  document.addEventListener("rg:furn-row", (e) => wireRow(e.detail.row));
}
