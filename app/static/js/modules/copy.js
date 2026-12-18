/* Copie presse-papier sur <button data-copy="valeur">. */
export function initCopy() {
  document.querySelectorAll("[data-copy]").forEach((btn) => {
    btn.addEventListener("click", async (e) => {
      e.stopPropagation();
      try {
        await navigator.clipboard.writeText(btn.dataset.copy);
        btn.classList.add("is-copied");
        setTimeout(() => btn.classList.remove("is-copied"), 900);
      } catch (_) { /* clipboard indisponible (http non sécurisé) */ }
    });
  });
}
