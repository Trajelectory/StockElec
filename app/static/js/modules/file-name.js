/* Affiche le nom du fichier sélectionné dans une dropzone. */
export function initFileName() {
  document.querySelectorAll("[data-file-input]").forEach((input) => {
    const label = input.closest(".dropzone")?.querySelector("[data-file-name]");
    input.addEventListener("change", () => {
      if (label) label.textContent = input.files[0]?.name || "Aucun fichier sélectionné";
    });
  });
}
