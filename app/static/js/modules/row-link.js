/* Rend les lignes <tr data-href> cliquables, sans casser les liens/boutons. */
export function initRowLinks() {
  document.querySelectorAll("tr[data-href]").forEach((row) => {
    row.addEventListener("click", (e) => {
      if (e.target.closest("a, button, input, label")) return;
      window.location.href = row.dataset.href;
    });
  });
}
