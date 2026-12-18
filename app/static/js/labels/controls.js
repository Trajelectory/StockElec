/* Contrôles du panneau de propriétés, construits à partir du schéma (schema.js).

   buildSection(section, target, api) → élément <div class="le-sec">
   api = { get(key), set(key, value, {commit}) } : la lecture/écriture passe par
   l'éditeur, qui re-rend l'étiquette et gère l'historique. */

const esc = (s) => String(s ?? "").replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const fmt = (v) => (v == null || v === "" ? "" : String(Math.round(Number(v) * 100) / 100));

function wrap(ctrl, inner) {
  // <div> et non <label> : un label activerait le premier bouton d'un groupe.
  const d = document.createElement("div");
  d.className = "le-ctl" + (ctrl.half ? " le-ctl--half" : "") + (ctrl.quarter ? " le-ctl--quarter" : "");
  d.innerHTML = `<span class="le-ctl__lbl">${esc(ctrl.label)}</span>`;
  d.appendChild(inner);
  const input = inner.matches("input, select, button") ? inner : inner.querySelector("input, select");
  if (input && !input.hasAttribute("aria-label")) input.setAttribute("aria-label", ctrl.label);
  if (ctrl.hint) d.insertAdjacentHTML("beforeend", `<span class="le-ctl__hint">${esc(ctrl.hint)}</span>`);
  return d;
}

const BUILDERS = {
  note(ctrl) {
    const p = document.createElement("p");
    p.className = "le-hint le-ctl--full";
    p.textContent = ctrl.text;
    return p;
  },

  field(ctrl, api) {
    const s = document.createElement("select");
    s.className = "le-input";
    const groups = {};
    ctrl.options.forEach((o) => { (groups[o.group || ""] ||= []).push(o); });
    s.innerHTML = Object.entries(groups).map(([g, opts]) =>
      `<optgroup label="${esc(g)}">${opts.map((o) => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("")}</optgroup>`).join("");
    s.value = api.get(ctrl.key) ?? "";
    s.addEventListener("change", () => api.set(ctrl.key, s.value, { commit: true, rebuild: true }));
    return wrap(ctrl, s);
  },

  select(ctrl, api) {
    const s = document.createElement("select");
    s.className = "le-input";
    s.innerHTML = ctrl.options.map((o) => `<option value="${esc(o.value)}">${esc(o.label)}</option>`).join("");
    s.value = api.get(ctrl.key) ?? ctrl.options[0].value;
    s.addEventListener("change", () => api.set(ctrl.key, s.value, { commit: true }));
    return wrap(ctrl, s);
  },

  text(ctrl, api) {
    const i = document.createElement("input");
    i.type = "text"; i.className = "le-input"; i.placeholder = ctrl.placeholder || "";
    i.value = api.get(ctrl.key) ?? "";
    i.dataset.key = ctrl.key;
    i.addEventListener("input", () => api.set(ctrl.key, i.value));
    i.addEventListener("change", () => api.set(ctrl.key, i.value, { commit: true }));
    return wrap(ctrl, i);
  },

  number(ctrl, api) {
    const box = document.createElement("span");
    box.className = "le-num";
    box.innerHTML = `<input type="number" class="le-input mono" step="${ctrl.step || 0.1}"${ctrl.min != null ? ` min="${ctrl.min}"` : ""}${ctrl.max != null ? ` max="${ctrl.max}"` : ""}>`
      + (ctrl.unit ? `<span class="le-num__u">${esc(ctrl.unit)}</span>` : "");
    const i = box.querySelector("input");
    i.value = fmt(api.get(ctrl.key));
    i.dataset.key = ctrl.key;
    const read = () => {
      let v = parseFloat(i.value);
      if (Number.isNaN(v)) return null;
      if (ctrl.min != null) v = Math.max(ctrl.min, v);
      if (ctrl.max != null) v = Math.min(ctrl.max, v);
      return v;
    };
    i.addEventListener("input", () => { const v = read(); if (v != null) api.set(ctrl.key, v); });
    i.addEventListener("change", () => { const v = read(); if (v != null) { i.value = fmt(v); api.set(ctrl.key, v, { commit: true }); } });
    return wrap(ctrl, box);
  },

  color(ctrl, api) {
    const box = document.createElement("span");
    box.className = "le-color";
    const v = api.get(ctrl.key);
    const isCat = v === "category_color";
    box.innerHTML = (ctrl.category ? `<button type="button" class="le-color__cat${isCat ? " is-on" : ""}" title="Couleur de la catégorie du composant">Catégorie</button>` : "")
      + `<input type="color" class="le-color__pick${isCat ? "" : " is-on"}" value="${/^#[0-9a-f]{6}$/i.test(v || "") ? v : "#111111"}" aria-label="${esc(ctrl.label)}">`;
    box.querySelector(".le-color__cat")?.addEventListener("click", () => api.set(ctrl.key, "category_color", { commit: true, rebuild: true }));
    const pick = box.querySelector("input");
    pick.addEventListener("input", () => api.set(ctrl.key, pick.value));
    pick.addEventListener("change", () => api.set(ctrl.key, pick.value, { commit: true, rebuild: true }));
    return wrap(ctrl, box);
  },

  seg(ctrl, api) {
    const box = document.createElement("span");
    box.className = "le-seg le-seg--fill";
    const cur = String(api.get(ctrl.key) ?? ctrl.options[0].value);
    box.innerHTML = ctrl.options.map((o) =>
      `<button type="button" data-v="${esc(o.value)}"${o.title ? ` title="${esc(o.title)}"` : ""} class="${String(o.value) === cur ? "is-on" : ""}">${esc(o.label)}</button>`).join("");
    box.addEventListener("click", (e) => {
      const b = e.target.closest("button"); if (!b) return;
      box.querySelectorAll("button").forEach((x) => x.classList.toggle("is-on", x === b));
      api.set(ctrl.key, b.dataset.v, { commit: true, rebuild: true });
    });
    return wrap(ctrl, box);
  },

  toggle(ctrl, api) {
    const b = document.createElement("button");
    b.type = "button";
    b.className = "le-toggle";
    b.setAttribute("role", "switch");
    const on = ctrl.key === "show_text" ? api.get(ctrl.key) !== false : !!api.get(ctrl.key);
    b.setAttribute("aria-checked", String(on));
    b.addEventListener("click", () => api.set(ctrl.key, b.getAttribute("aria-checked") !== "true", { commit: true, rebuild: true }));
    const d = wrap(ctrl, b);
    d.classList.add("le-ctl--row");
    return d;
  },

  range(ctrl, api) {
    const box = document.createElement("span");
    box.className = "le-range";
    box.innerHTML = `<input type="range" min="${ctrl.min}" max="${ctrl.max}" step="${ctrl.step}"><span class="mono"></span>`;
    const i = box.querySelector("input"), out = box.querySelector("span");
    const show = () => { out.textContent = Math.round(i.value * 100) + " %"; };
    i.value = api.get(ctrl.key) ?? 1; show();
    i.addEventListener("input", () => { show(); api.set(ctrl.key, parseFloat(i.value)); });
    i.addEventListener("change", () => api.set(ctrl.key, parseFloat(i.value), { commit: true }));
    return wrap(ctrl, box);
  },
};

export function buildSection(section, target, api) {
  const sec = document.createElement("div");
  sec.className = "le-sec";
  if (section.title) sec.insertAdjacentHTML("beforeend", `<span class="le-lbl">${esc(section.title)}</span>`);
  const grid = document.createElement("div");
  grid.className = "le-ctls";
  for (const ctrl of section.controls) {
    if (ctrl.showIf && !ctrl.showIf(target)) continue;
    grid.appendChild(BUILDERS[ctrl.kind](ctrl, api));
  }
  sec.appendChild(grid);
  return sec;
}
