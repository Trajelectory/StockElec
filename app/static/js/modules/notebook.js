/* Journal de projet : éditeur riche Quill + sauvegarde automatique. */
export function initNotebook() {
  const el = document.querySelector("[data-notebook]");
  if (!el || !window.Quill) return;

  const saveUrl = el.dataset.saveUrl;
  const status = document.querySelector("[data-nb-status]");
  const setStatus = (t) => { if (status) status.textContent = t; };

  const quill = new window.Quill(el, {
    theme: "snow",
    placeholder: "Cahier des charges, avancement, problèmes rencontrés, résultats de tests…",
    modules: {
      toolbar: [
        [{ header: [1, 2, 3, false] }],
        ["bold", "italic", "underline", "strike"],
        [{ color: [] }, { background: [] }],
        [{ list: "ordered" }, { list: "bullet" }, { list: "check" }],
        [{ indent: "-1" }, { indent: "+1" }, { align: [] }],
        ["blockquote", "code-block"],
        ["link", "image"],
        ["clean"],
      ],
    },
  });

  let timer = null, dirty = false;
  function payload() { return new URLSearchParams({ html: quill.root.innerHTML }); }
  async function save() {
    dirty = false;
    setStatus("Enregistrement…");
    try {
      const r = await fetch(saveUrl, {
        method: "POST",
        headers: { "Content-Type": "application/x-www-form-urlencoded" },
        body: payload(),
      });
      const j = await r.json();
      setStatus(j.ok ? "Enregistré ✓" : "Erreur d'enregistrement");
    } catch (e) { setStatus("Hors ligne — non enregistré"); }
  }

  quill.on("text-change", (_d, _o, source) => {
    if (source !== "user") return;
    dirty = true;
    setStatus("Modifié…");
    clearTimeout(timer);
    timer = setTimeout(save, 1200);
  });

  document.querySelector("[data-nb-save]")?.addEventListener("click", () => { clearTimeout(timer); save(); });

  window.addEventListener("beforeunload", () => {
    if (dirty && navigator.sendBeacon) navigator.sendBeacon(saveUrl, payload());
  });
}
