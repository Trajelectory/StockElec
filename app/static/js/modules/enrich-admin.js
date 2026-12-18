/* Réglages → Données des composants : lance une tâche d'enrichissement et suit sa
   progression dans sa propre carte. Hook : [data-enrich-admin], cartes [data-job]. */
export function initEnrichAdmin() {
  const root = document.querySelector("[data-enrich-admin]");
  if (!root) return;
  const buttons = root.querySelectorAll("[data-enr-start]");
  let poll = null;

  const card = (mode) => root.querySelector(`[data-job="${mode}"]`);
  const setBusy = (busy) => buttons.forEach((b) => { b.disabled = busy || b.hasAttribute("data-locked"); });
  root.querySelectorAll("[data-enr-start][disabled]").forEach((b) => b.setAttribute("data-locked", ""));

  const show = (s) => {
    const c = card(s.mode);
    if (!c) return;
    const $ = (sel) => c.querySelector(sel);
    $("[data-enr-progress]").hidden = false;
    $("[data-enr-fill]").style.width = `${s.total ? Math.round((s.current / s.total) * 100) : 0}%`;
    $("[data-enr-text]").textContent = `${s.current} / ${s.total} · ${s.ref || ""} (${s.ok} ok, ${s.failed} échec)`
      + (!s.running && s.done ? " · terminé ✓" : "");
    const log = $("[data-enr-log]");
    log.innerHTML = (s.log || []).slice(-60).map((e) => `<div class="set-log__${e.status}">${e.ref} · ${e.msg}</div>`).join("");
    log.scrollTop = log.scrollHeight;
    const btn = $("[data-enr-start]");
    btn.textContent = s.running ? "En cours…" : "Relancer";
  };

  const pollStatus = () => fetch("/enrichment/auto/status").then((r) => r.json()).then((s) => {
    show(s);
    if (!s.running) { clearInterval(poll); poll = null; setBusy(false); }
  });

  buttons.forEach((btn) => btn.addEventListener("click", () => {
    setBusy(true);
    fetch("/enrichment/auto/start", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode: btn.dataset.enrStart }),
    }).then((r) => r.json()).then((d) => {
      if (!d.ok) { setBusy(false); show({ mode: btn.dataset.enrStart, total: 0, current: 0, ok: 0, failed: 0, ref: d.error || "Erreur" }); return; }
      poll = setInterval(pollStatus, 1500);
      pollStatus();
    });
  }));

  // Une tâche déjà en cours (lancée avant d'ouvrir la page) reprend son affichage.
  fetch("/enrichment/auto/status").then((r) => r.json()).then((s) => {
    if (s.running) { setBusy(true); show(s); poll = setInterval(pollStatus, 1500); }
  }).catch(() => {});
}
