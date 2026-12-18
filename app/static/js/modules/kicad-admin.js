/* Réglages → KiCad : vérification de JLC2KiCadLib et de KiCad, génération suivie,
   fusion, export. Hook : [data-kicad-admin]. */

const pill = (el, ok, text, title) => {
  if (!el) return;
  el.className = `set-pill set-pill--${ok ? "ok" : "warn"}`;
  el.textContent = text;
  if (title) el.title = title;
};
const result = (el, ok, text) => {
  el.hidden = false;
  el.className = `set-msg is-${ok ? "ok" : "err"}`;
  el.textContent = text;
};
const dirOf = (p) => (p || "").replace(/\\/g, "/").split("/").slice(-2, -1)[0] || "";

export function initKicadAdmin() {
  const root = document.querySelector("[data-kicad-admin]");
  if (!root) return;
  const $ = (sel) => root.querySelector(sel);

  fetch("/kicad/check").then((r) => r.json()).then((d) => {
    const ver = (d.msg.match(/(\d+\.\d+(?:\.\d+)?)\s*$/) || [])[1];
    pill($("[data-kc-dep]"), d.ok, d.ok ? `✓ JLC2KiCadLib${ver ? ` ${ver}` : ""}` : "JLC2KiCadLib absent", d.msg);
    $("[data-kc-generate]").disabled = !d.ok;
  }).catch(() => pill($("[data-kc-dep]"), false, "JLC2KiCadLib : vérification impossible"));

  fetch("/kicad/detect").then((r) => r.json()).then((d) => {
    const ok = d.ok && (d.sym_table || d.fp_table);
    const ver = d.kicad_version ? `KiCad ${d.kicad_version}` : "KiCad";
    const paths = [d.sym_table, d.fp_table].filter(Boolean).join("\n");
    pill($("[data-kc-detect]"), ok, ok ? `✓ ${ver} détecté` : "KiCad non détecté",
      ok ? paths : "Lance KiCad au moins une fois, puis recharge cette page.");
    document.querySelectorAll("[data-kicad-version]").forEach((el) => pill(el, ok, ok ? ver : "KiCad non détecté"));
  }).catch(() => pill($("[data-kc-detect]"), false, "KiCad : détection impossible"));

  // Génération, suivie toutes les 1,5 s
  const genBtn = $("[data-kc-generate]");
  const progress = $("[data-kc-progress]");
  const fill = $("[data-kc-fill]");
  const ptext = $("[data-kc-progress-text]");
  const log = $("[data-kc-log]");
  let poll = null;
  const pollStatus = () => {
    fetch("/kicad/status").then((r) => r.json()).then((s) => {
      fill.style.width = `${s.total ? Math.round((s.current / s.total) * 100) : 0}%`;
      ptext.textContent = `${s.current} / ${s.total} · ${s.ref || ""} (${s.stats.n_sym} symboles, ${s.stats.n_fp} empreintes, ${s.stats.n_m3d} 3D)`;
      log.innerHTML = (s.log || []).slice(-60).map((e) => `<div class="set-log__${e.status}">${e.ref} · ${e.msg}</div>`).join("");
      log.scrollTop = log.scrollHeight;
      if (!s.running && s.done) {
        clearInterval(poll); poll = null;
        genBtn.disabled = false;
        ptext.textContent += " · terminé ✓ — pense à fusionner";
      }
    });
  };
  genBtn?.addEventListener("click", () => {
    genBtn.disabled = true;
    progress.hidden = false;
    fetch("/kicad/generate", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ delay: parseFloat($("[data-kc-delay]").value) }),
    }).then((r) => r.json()).then((d) => {
      if (!d.ok) { genBtn.disabled = false; ptext.textContent = `Erreur : ${d.error}`; return; }
      poll = setInterval(pollStatus, 1500);
      pollStatus();
    });
  });

  const mergeBtn = $("[data-kc-merge]");
  mergeBtn?.addEventListener("click", () => {
    mergeBtn.disabled = true;
    fetch("/kicad/merge", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ skip_existing: $("[data-kc-skip]").checked }),
    }).then((r) => r.json()).then((d) => {
      mergeBtn.disabled = false;
      result($("[data-kc-merge-result]"), d.ok, d.ok ? `✓ ${d.added} symbole(s) sur ${d.categories.length} librairie(s)` : `Erreur : ${d.error}`);
    });
  });

  const regBtn = $("[data-kc-register]");
  regBtn?.addEventListener("click", () => {
    regBtn.disabled = true;
    fetch("/kicad/register", { method: "POST" }).then((r) => r.json()).then((d) => {
      regBtn.disabled = false;
      const sym = d.symbols || {}, fp = d.footprints || {};
      const dir = dirOf(sym.table_path || fp.table_path);
      result($("[data-kc-register-result]"), d.ok, d.ok
        ? `✓ KiCad ${sym.kicad_version || fp.kicad_version || "?"}${dir ? ` (${dir})` : ""} : ${(sym.added || []).length} symbole(s), ${(fp.added || []).length} empreinte(s) ajoutée(s)`
        : `Erreur : ${sym.error || fp.error || "échec de l'enregistrement"}`);
    });
  });
}
