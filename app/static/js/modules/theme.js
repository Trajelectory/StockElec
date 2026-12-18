/* Bascule de thème sombre/clair, persistée dans localStorage. */
const KEY = "stockelec-theme";

function apply(theme) {
  document.documentElement.setAttribute("data-theme", theme);
}

export function initTheme() {
  const saved = localStorage.getItem(KEY) || "dark";
  apply(saved);

  document.querySelectorAll("[data-theme-toggle]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const next =
        document.documentElement.getAttribute("data-theme") === "light"
          ? "dark"
          : "light";
      apply(next);
      localStorage.setItem(KEY, next);
    });
  });
}
