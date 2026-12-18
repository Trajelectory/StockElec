/* Actions KiCad sur la fiche composant : génération unitaire (avec attente),
   upload manuel de fichier. Recharge la page une fois terminé. */

export function initKicadFiche() {
  const root = document.querySelector("[data-kicad-fiche]");
  if (!root) return;
  const ref = root.dataset.ref;
  const cid = root.dataset.componentId;

  const genBtn = root.querySelector("[data-kc-gen-one]");
  const statusEl = root.querySelector("[data-kc-status]");

  genBtn?.addEventListener("click", () => {
    genBtn.disabled = true;
    statusEl.textContent = "Génération en cours…";
    fetch("/kicad/generate-one", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ lcsc_ref: ref }),
    }).then((r) => r.json()).then((d) => {
      if (!d.ok) { genBtn.disabled = false; statusEl.textContent = "Erreur : " + d.error; return; }
      const poll = setInterval(() => {
        fetch("/kicad/status").then((r) => r.json()).then((s) => {
          if (!s.running) { clearInterval(poll); window.location.reload(); }
        });
      }, 1200);
    });
  });

  const upBtn = root.querySelector("[data-kc-upload-btn]");
  const upInput = root.querySelector("[data-kc-upload-input]");
  upBtn?.addEventListener("click", () => upInput.click());
  upInput?.addEventListener("change", () => {
    if (!upInput.files.length) return;
    const fd = new FormData();
    fd.append("kicad_file", upInput.files[0]);
    statusEl.textContent = "Envoi…";
    fetch(`/kicad/upload/${cid}`, { method: "POST", body: fd })
      .then((r) => r.json()).then((d) => {
        if (d.ok) window.location.reload();
        else statusEl.textContent = "Erreur : " + d.error;
      });
  });
}
