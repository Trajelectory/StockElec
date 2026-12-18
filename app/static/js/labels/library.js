/* Bibliothèque des modèles d'étiquettes : vignettes, création, duplication,
   suppression, modèle par défaut selon la taille du bac. */

import { mountScaled } from "./render.js";
import { FORMATS } from "./schema.js";
import { TEMPLATES } from "./templates.js";

const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" },
  body: JSON.stringify(body || {}) }).then((r) => r.json().then((j) => ({ ok: r.ok && j.ok !== false, ...j })));

export function initLabelLibrary() {
  const root = document.querySelector("[data-lb]");
  if (!root) return;
  const $ = (s) => root.querySelector(s);
  const data = JSON.parse(document.querySelector("[data-lb-data]").textContent);
  const sample = data.sample || { description: "Composant d'exemple", lcsc_part_number: "C000000", package: "SOIC-8", location: "A1", category_color: "#6366f1" };

  // Vignettes : la vraie étiquette, mise à l'échelle dans un cadre de 230 × 120 px.
  for (const m of data.models) {
    const host = root.querySelector(`[data-model="${m.id}"] [data-lb-thumb]`);
    const { w, h } = m.layout.canvas;
    mountScaled(host, m.layout, sample, Math.min(230 / w, 120 / h), {});
  }

  // Nouveau modèle
  const panel = $("[data-lb-new]");
  const wIn = $("[data-lb-w]"), hIn = $("[data-lb-h]"), nameIn = $("[data-lb-name]");
  $("[data-lb-new-toggle]").addEventListener("click", () => { panel.hidden = !panel.hidden; if (!panel.hidden) nameIn.select(); });
  const formats = $("[data-lb-formats]");
  formats.innerHTML = FORMATS.map((f, i) => {
    const k = Math.min(38 / f.w, 22 / f.h);
    return `<button type="button" class="lb-format${i === 3 ? " is-on" : ""}" data-i="${i}">
      <span class="lb-format__box"><i style="width:${f.w * k}px;height:${f.h * k}px"></i></span>
      <span><b>${f.name}</b><span class="mono">${f.w} × ${f.h} mm</span></span></button>`;
  }).join("");
  formats.addEventListener("click", (e) => {
    const b = e.target.closest("[data-i]"); if (!b) return;
    const f = FORMATS[b.dataset.i];
    formats.querySelectorAll(".lb-format").forEach((x) => x.classList.toggle("is-on", x === b));
    wIn.value = f.w; hIn.value = f.h;
    if (/^Nouveau modèle|^Modèle /.test(nameIn.value)) nameIn.value = "Modèle " + f.name;
  });
  [wIn, hIn].forEach((i) => i.addEventListener("input", () => formats.querySelectorAll(".lb-format").forEach((x) => x.classList.remove("is-on"))));
  $("[data-lb-create]").addEventListener("click", async (e) => {
    e.currentTarget.disabled = true;
    // Si un modèle intégré a exactement ce format, on part de lui plutôt que d'une étiquette vide.
    const w = parseFloat(wIn.value), h = parseFloat(hIn.value);
    const base = Object.values(TEMPLATES).find((t) => t.canvas.w === w && t.canvas.h === h);
    const layout = base ? { canvas: base.canvas, blocks: base.blocks } : undefined;
    const r = await post(data.createUrl, { name: nameIn.value, w, h, layout }).catch(() => ({}));
    if (r.ok) window.location.href = r.url;
    else { e.currentTarget.disabled = false; alert(r.error || "Création impossible."); }
  });

  // Dupliquer / supprimer
  root.addEventListener("click", async (e) => {
    const dup = e.target.closest("[data-lb-dup]"), del = e.target.closest("[data-lb-del]");
    if (dup) {
      const r = await post(`/labels/models/${dup.dataset.lbDup}/duplicate`);
      if (r.ok) window.location.href = r.url;
    } else if (del && confirm(`Supprimer le modèle « ${del.dataset.name} » ?`)) {
      const r = await post(`/labels/models/${del.dataset.lbDel}/delete`);
      if (r.ok) window.location.reload(); else alert(r.error || "Suppression impossible.");
    }
  });

  // Modèle par défaut selon l'usage
  const status = $("[data-lb-def-status]");
  root.querySelectorAll("[data-lb-default]").forEach((s) => s.addEventListener("change", async () => {
    const mapping = {};
    root.querySelectorAll("[data-lb-default]").forEach((x) => { if (x.value) mapping[x.dataset.lbDefault] = x.value; });
    status.textContent = "Enregistrement…";
    const r = await post(data.defaultsUrl, mapping).catch(() => ({}));
    status.textContent = r.ok ? "Enregistré — les badges des cartes se mettront à jour au prochain affichage." : "Échec de l'enregistrement.";
  }));
}
