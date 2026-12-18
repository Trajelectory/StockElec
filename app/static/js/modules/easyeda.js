/* Aperçus symbole/empreinte EasyEDA sur la fiche : récupération paresseuse
   à l'ouverture (mise en cache côté serveur), puis affichage sous l'image. */

export function initEasyeda() {
  const root = document.querySelector("[data-easyeda]");
  if (!root) return;
  const ref = root.dataset.ref;
  const symBox = root.querySelector("[data-easyeda-symbol]");
  const fpBox = root.querySelector("[data-easyeda-footprint]");

  const place = (box, url, label) => {
    if (url) {
      box.innerHTML = `<img src="${url}" alt="${label}" loading="lazy">`;
    } else {
      box.innerHTML = `<span class="cad-empty">indisponible</span>`;
    }
  };

  fetch(`/easyeda/${encodeURIComponent(ref)}`)
    .then((r) => r.json())
    .then((d) => {
      place(symBox, d.symbol, "symbole");
      place(fpBox, d.footprint, "empreinte");
    })
    .catch(() => {
      place(symBox, null, "");
      place(fpBox, null, "");
    });
}
