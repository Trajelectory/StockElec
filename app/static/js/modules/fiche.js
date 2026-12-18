/* Fiche composant v2 : stock rapide, notes enregistrées automatiquement,
   filtre des caractéristiques, navigation clavier dans la catégorie. */

const STATE_LABEL = { ok: "En stock", low: "Stock bas", out: "Rupture" };

const eur = (v) => `${v.toFixed(2).replace(".", ",")} €`;

export function initFiche() {
  initStock();
  initNotes();
  initAttrFilter();
  initKeys();
}

/* ───────────────────────── Stock ───────────────────────── */
function initStock() {
  const card = document.querySelector("[data-fv-stock]");
  if (!card) return;
  const input = card.querySelector("[data-fv-qty]");
  const noteEl = card.querySelector("[data-fv-note]");
  const msg = card.querySelector("[data-fv-msg]");
  const gauge = card.querySelector("[data-fv-gauge]");
  const avail = card.querySelector("[data-fv-avail]");
  const value = card.querySelector("[data-fv-value]");
  const buttons = [...card.querySelectorAll("[data-fv-delta]")];
  const pill = document.querySelector("[data-fv-state]");
  const min = parseInt(card.dataset.min, 10) || 0;
  const price = card.dataset.price === "" ? null : parseFloat(card.dataset.price);
  let reserved = parseInt(card.dataset.reserved, 10) || 0;
  let saved = parseInt(input.value, 10) || 0;   // dernière valeur confirmée par le serveur
  let busy = false;

  // largeur du champ = nombre de chiffres (repli si field-sizing n'est pas géré)
  const fit = () => { input.style.width = `${Math.max(2, String(input.value).length) + 0.5}ch`; };
  fit();
  input.addEventListener("input", fit);

  const stateOf = (q) => (q <= 0 ? "out" : (min > 0 && q <= min ? "low" : "ok"));

  function paint(q) {
    const st = stateOf(q);
    fit();
    card.classList.remove("fv-stock--ok", "fv-stock--low", "fv-stock--out");
    card.classList.add(`fv-stock--${st}`);
    if (gauge) {
      const w = min > 0 ? Math.min(100, (q / (min * 3)) * 100) : (q > 0 ? 100 : 0);
      gauge.style.width = `${w.toFixed(1)}%`;
    }
    if (avail) avail.textContent = Math.max(0, q - reserved);
    if (value && price !== null) value.textContent = eur(price * q);
    if (pill) {
      pill.className = `fv-state fv-state--${st}`;
      pill.querySelector("[data-fv-state-label]").textContent = STATE_LABEL[st];
      pill.querySelector("[data-fv-state-qty]").textContent = q;
    }
  }

  function addMove(delta, note) {
    const list = document.querySelector("[data-fv-moves]");
    if (!list) return;
    const li = document.createElement("li");
    li.className = "fv-move is-new";
    const q = document.createElement("span");
    q.className = `fv-move__q fv-move__q--${delta > 0 ? "in" : "out"} mono`;
    q.textContent = delta > 0 ? `+${delta}` : `−${-delta}`;
    const what = document.createElement("span");
    what.className = "fv-move__what";
    what.textContent = note || "Ajustement (fiche)";
    const when = document.createElement("span");
    when.className = "fv-move__when";
    when.textContent = "à l'instant";
    li.append(q, what, when);
    list.prepend(li);
    document.querySelector("[data-fv-moves-empty]")?.setAttribute("hidden", "");
  }

  async function commit(q) {
    q = Math.max(0, Math.round(q));
    if (busy || q === saved) { input.value = saved; paint(saved); return; }
    busy = true;
    buttons.forEach((b) => (b.disabled = true));
    paint(q);
    const note = (noteEl?.value || "").trim();
    try {
      const r = await fetch(card.dataset.url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ quantity: q, note: note || "Ajustement (fiche)" }),
      });
      if (!r.ok) throw new Error(r.status);
      const d = await r.json();
      const delta = d.quantity - saved;
      saved = d.quantity;
      reserved = d.reserved ?? reserved;
      input.value = saved;
      paint(saved);
      if (delta) addMove(delta, note || "Ajustement (fiche)");
      msg.textContent = "";
      msg.classList.remove("is-err");
    } catch {
      input.value = saved;
      paint(saved);
      msg.textContent = "Échec de l'enregistrement : la quantité n'a pas changé.";
      msg.classList.add("is-err");
    } finally {
      busy = false;
      buttons.forEach((b) => (b.disabled = false));
    }
  }

  buttons.forEach((b) => b.addEventListener("click", () => {
    commit((parseInt(input.value, 10) || 0) + parseInt(b.dataset.fvDelta, 10));
  }));
  input.addEventListener("change", () => commit(parseInt(input.value, 10) || 0));
  input.addEventListener("keydown", (e) => {
    if (e.key === "Enter") { e.preventDefault(); input.blur(); }
    if (e.key === "Escape") { input.value = saved; input.blur(); }
  });
}

/* ───────────────────────── Notes ───────────────────────── */
function initNotes() {
  const ta = document.querySelector("[data-fv-notes]");
  if (!ta) return;
  const status = document.querySelector("[data-fv-notes-status]");
  let last = ta.value;
  let timer = null;

  async function save() {
    clearTimeout(timer);
    if (ta.value === last) return;
    const val = ta.value;
    status.textContent = "Enregistrement…";
    try {
      const r = await fetch(ta.dataset.url, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ notes: val }),
      });
      if (!r.ok) throw new Error(r.status);
      last = val;
      status.textContent = "Enregistré";
    } catch {
      status.textContent = "Non enregistré : réessaie";
    }
  }

  ta.addEventListener("input", () => {
    status.textContent = "Modifié";
    clearTimeout(timer);
    timer = setTimeout(save, 900);
  });
  ta.addEventListener("blur", save);
  // Départ de la page (lien, flèches ←/→, fermeture) : envoi garanti sans dialogue
  window.addEventListener("pagehide", () => {
    if (ta.value === last) return;
    const blob = new Blob([JSON.stringify({ notes: ta.value })], { type: "application/json" });
    if (navigator.sendBeacon(ta.dataset.url, blob)) last = ta.value;
  });
}

/* ───────────────────────── Caractéristiques ───────────────────────── */
function initAttrFilter() {
  const input = document.querySelector("[data-fv-attr-filter]");
  if (!input) return;
  const rows = [...document.querySelectorAll("[data-fv-attr]")];
  const none = document.querySelector("[data-fv-attr-none]");
  input.addEventListener("input", () => {
    const q = input.value.trim().toLowerCase();
    let shown = 0;
    rows.forEach((r) => {
      const ok = !q || r.dataset.fvAttr.includes(q);
      r.hidden = !ok;
      if (ok) shown += 1;
    });
    if (none) none.hidden = shown > 0;
  });
}

/* ───────────────────────── Clavier ───────────────────────── */
function initKeys() {
  const prev = document.querySelector("[data-fv-prev]");
  const next = document.querySelector("[data-fv-next]");
  if (!prev && !next) return;
  document.addEventListener("keydown", (e) => {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (e.target.closest("input, textarea, select, [contenteditable]")) return;
    if (document.querySelector("[data-cad-modal]:not([hidden])")) return;
    if (e.key === "ArrowLeft" && prev) window.location.href = prev.href;
    if (e.key === "ArrowRight" && next) window.location.href = next.href;
  });
}
