/* Rendu d'une étiquette — partagé par l'éditeur, la bibliothèque et l'impression.

   Tout est exprimé en millimètres (unités CSS `mm`) : l'élément produit a la
   taille réelle de l'étiquette. Pour l'afficher plus grand ou plus petit, on
   le met à l'échelle avec `transform` (voir mountScaled). À l'impression, il
   sort donc exactement au bon format.

   Schéma : layout = {canvas: {w, h, bg}, blocks: [{id, type, x, y, w, h, …}]}
   Types : text, badge, qr, barcode, image, rect (ou ellipse), separator, bands.
   Options communes : only_cats (n'afficher que pour certaines catégories),
   hide_empty (texte masqué si le champ est vide), fallback (champ de repli). */

import { code128Bits } from "./code128.js";
import { valueShort, specs, shortName, bands } from "./smart.js";
import { suppliers } from "../modules/suppliers.js";

export const MM_PX = 96 / 25.4; // pixels CSS par mm

/* ── Champs disponibles ───────────────────────────────────────────── */
export const FIELDS = [
  { key: "value_short", label: "Valeur courte", group: "Intelligents", hint: "10 kΩ, 100 nF, LM358…" },
  { key: "specs", label: "Caractéristiques", group: "Intelligents", hint: "±1 % · 125 mW, 50 V · X7R" },
  { key: "short_name", label: "Nom court", group: "Intelligents", hint: "LM358, ESP32-S3" },
  { key: "description", label: "Description", group: "Composant" },
  { key: "description_long", label: "Description longue", group: "Composant" },
  { key: "manufacture_part_number", label: "MPN", group: "Composant" },
  { key: "manufacturer", label: "Fabricant", group: "Composant" },
  { key: "package", label: "Boîtier", group: "Composant" },
  { key: "category", label: "Catégorie", group: "Composant" },
  ...suppliers().map((s) => ({ key: s.field, label: `Réf. ${s.name}`, group: "Fournisseurs" })),
  { key: "location", label: "Emplacement", group: "Stock" },
  { key: "quantity", label: "Quantité", group: "Stock" },
  { key: "min_stock", label: "Stock mini", group: "Stock" },
  { key: "unit_price", label: "Prix unitaire", group: "Stock" },
  { key: "total_price", label: "Valeur du stock", group: "Stock" },
  { key: "tray_code", label: "Code du tiroir", group: "Tiroir" },
  { key: "tray_location", label: "Code complet (meuble-tiroir)", group: "Tiroir" },
  { key: "tray_title", label: "Nom du tiroir (ou contenu)", group: "Tiroir" },
  { key: "tray_contents", label: "Contenu (catégories)", group: "Tiroir" },
  { key: "tray_rank", label: "Rang (3 sur 5)", group: "Tiroir" },
  { key: "tray_rank_label", label: "Rang (Tiroir 3 / 5)", group: "Tiroir" },
  { key: "tray_grid", label: "Grille (20 × 10)", group: "Tiroir" },
  { key: "tray_info", label: "Rang et grille", group: "Tiroir" },
  { key: "storage_name", label: "Nom du meuble", group: "Tiroir" },
  { key: "storage_code", label: "Code du meuble", group: "Tiroir" },
  { key: "storage_label", label: "Meuble · code", group: "Tiroir" },
  { key: "storage_rank", label: "Meuble · rang", group: "Tiroir" },
  { key: "notes", label: "Notes", group: "Divers" },
  { key: "print_date", label: "Date d'impression", group: "Divers" },
  { key: "custom", label: "Texte libre", group: "Divers" },
];
export const FIELD_LABEL = Object.fromEntries(FIELDS.map((f) => [f.key, f.label]));

// Anciennes clés de badge → clés de champ
const ALIASES = { lcsc: "lcsc_part_number", mpn: "manufacture_part_number", mouser: "mouser_part_number",
  digikey: "digikey_part_number", price: "unit_price", total: "total_price" };

const money = (v, d) => (v > 0 ? v.toFixed(d).replace(".", ",") + " €" : "");

export function fieldValue(field, comp, blk = {}) {
  const c = comp || {};
  const key = ALIASES[field] || field;
  switch (key) {
    case "custom": return blk.custom_text || "";
    case "category": return String(c.category || "").split(" / ").pop();
    case "unit_price": return money(parseFloat(c.unit_price) || 0, 4);
    case "total_price": return money((parseFloat(c.unit_price) || 0) * (parseInt(c.quantity, 10) || 0), 2);
    case "quantity": return c.quantity != null ? String(c.quantity) : "";
    case "min_stock": return c.min_stock ? String(c.min_stock) : "";
    case "rohs": return c.rohs === "YES" ? "RoHS" : "";
    case "print_date": return new Date().toLocaleDateString("fr-FR");
    case "value_short": return valueShort(c);
    case "specs": return specs(c);
    case "short_name": return shortName(c);
    default: return c[key] != null ? String(c[key]) : "";
  }
}

/* Texte affiché par un bloc texte/badge (préfixe/suffixe compris), "" si vide. */
export function blockText(blk, comp) {
  const v = fieldValue(blk.field || "description", comp, blk) || (blk.fallback ? fieldValue(blk.fallback, comp, blk) : "");
  return v ? (blk.prefix || "") + v + (blk.suffix || "") : "";
}

export const FONTS = {
  Arial: "Arial, Helvetica, sans-serif",
  "Arial Narrow": "'Arial Narrow', 'Roboto Condensed', Arial, sans-serif",
  Verdana: "Verdana, Geneva, sans-serif",
  Georgia: "Georgia, serif",
  mono: "ui-monospace, 'JetBrains Mono', Consolas, 'Courier New', monospace",
  "Courier New": "'Courier New', Courier, monospace",
};
const font = (f) => FONTS[f] || FONTS.Arial;
const color = (v, comp, fallback) => (v === "category_color" ? (comp?.category_color || "#6366f1") : (v || fallback));
const border = (b) => (b.border ? `${b.border_width || 0.3}mm ${b.border_style || "solid"} ${b.border_color || "#000"}` : "none");

function el(tag, cls, style) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (style) e.style.cssText = style;
  return e;
}

/* ── Contenu de chaque type de bloc ───────────────────────────────── */
const RENDERERS = {
  text(b, comp, opts) {
    const box = el("div", "lbl-t", `justify-content:${{ middle: "center", bottom: "flex-end" }[b.valign] || "flex-start"};`
      + (b.bg_color && b.bg_color !== "transparent" ? `background:${color(b.bg_color, comp)};` : ""));
    const t = el("div", "lbl-t__in", `font-family:${font(b.font_family)};font-size:${b.font_size || 2.5}mm;`
      + `font-weight:${b.font_weight || "400"};font-style:${b.font_style || "normal"};color:${color(b.color, comp, "#111")};`
      + `text-align:${b.align || "left"};line-height:${b.line_height || 1.2};letter-spacing:${b.letter_spacing || 0}mm;`
      + (b.line_clamp > 0 ? `display:-webkit-box;-webkit-box-orient:vertical;-webkit-line-clamp:${b.line_clamp};` : ""));
    const text = blockText(b, comp);
    t.textContent = text || (opts.editor ? `{${FIELD_LABEL[b.field] || b.field}}` : "");
    if (!text && opts.editor) t.classList.add("is-empty");
    box.appendChild(t);
    return box;
  },
  badge(b, comp, opts) {
    const text = blockText(b, comp);
    if (!text && !opts.editor) return null;
    const j = { left: "flex-start", right: "flex-end" }[b.align] || "center";
    const box = el("div", "lbl-badge", `justify-content:${j};background:${color(b.bg, comp, "#ebebeb")};`
      + `color:${color(b.color, comp, "#333")};border-radius:${b.border_radius ?? 1}mm;border:${border(b)};`
      + `font-family:${font(b.font_family)};font-size:${b.font_size || 1.6}mm;font-weight:${b.font_weight || "600"};`);
    const t = el("span", "lbl-badge__in");
    t.textContent = text || `{${FIELD_LABEL[ALIASES[b.field] || b.field] || b.field}}`;
    if (!text) box.classList.add("is-empty");
    box.appendChild(t);
    return box;
  },
  qr(b, comp) {
    const box = el("div", "lbl-qr", `background:${b.bg || "#fff"};`);
    if (comp?.qr_url) {
      const img = el("img");
      img.src = comp.qr_url; img.alt = "";
      box.appendChild(img);
    } else box.classList.add("is-ph");
    if (b.show_label && comp?.lcsc_part_number) {
      const l = el("span", "lbl-qr__lbl", `font-size:${b.label_size || 1.2}mm`);
      l.textContent = comp.lcsc_part_number;
      box.appendChild(l);
    }
    return box;
  },
  barcode(b, comp) {
    const value = fieldValue(b.field || "lcsc_part_number", comp, b) || "C000000";
    const bits = code128Bits(value);
    const ink = b.bar_color || "#000";
    const box = el("div", "lbl-bc", `background:${b.bg || "#fff"};color:${ink};`);
    const ns = "http://www.w3.org/2000/svg";
    const svg = document.createElementNS(ns, "svg");
    svg.setAttribute("viewBox", `0 0 ${bits.length} 10`);
    svg.setAttribute("preserveAspectRatio", "none");
    let d = "";
    for (let i = 0; i < bits.length; i++) if (bits[i] === "1") d += `M${i} 0h1v10h-1z`;
    const path = document.createElementNS(ns, "path");
    path.setAttribute("d", d); path.setAttribute("fill", "currentColor");
    svg.appendChild(path);
    box.appendChild(svg);
    if (b.show_text !== false) {
      const t = el("span", "lbl-bc__txt", `font-size:${b.text_size || 1.4}mm`);
      t.textContent = value;
      box.appendChild(t);
    }
    return box;
  },
  image(b, comp) {
    const box = el("div", "lbl-img", `background:${b.bg || "transparent"};border:${border(b)};border-radius:${b.border_radius || 0}mm;`
      + `padding:${b.padding || 0}mm;`);
    if (comp?.image_url) {
      const img = el("img", "", `object-fit:${b.fit || "contain"};${b.grayscale ? "filter:grayscale(1);" : ""}`);
      img.src = comp.image_url; img.alt = "";
      img.addEventListener("error", () => { img.remove(); box.classList.add("is-ph"); }, { once: true });
      box.appendChild(img);
    } else box.classList.add("is-ph");
    return box;
  },
  rect(b, comp) {
    const radius = b.shape === "ellipse" ? "50%" : `${b.border_radius || 0}mm`;
    return el("div", "lbl-rect", `background:${color(b.bg, comp, "#ebebeb")};border:${border(b)};border-radius:${radius};`);
  },
  // Code couleur d'une résistance : corps beige + anneaux. Rien pour les autres composants.
  bands(b, comp, opts) {
    const cols = bands(comp) || (opts.editor ? ["#8b4513", "#111111", "#f97316", "#d4a017"] : null);
    if (!cols) return null;
    const box = el("div", "lbl-bands", `background:${b.body || "#e9d6a8"};border-radius:${b.h / 2}mm / 50%;`
      + (bands(comp) ? "" : "opacity:.35;"));
    const n = cols.length, w = b.w, bw = Math.min(w * 0.09, 1.6);
    cols.forEach((c, i) => {
      const left = i === n - 1 ? w * 0.82 : w * 0.16 + i * (w * 0.5 / Math.max(1, n - 2));
      box.appendChild(el("i", "", `left:${left}mm;width:${bw}mm;background:${c}`));
    });
    return box;
  },
  separator(b) {
    const v = b.direction === "vertical";
    const line = `${b.thickness || 0.3}mm ${b.dash ? "dashed" : "solid"} ${b.color || "#999"}`;
    const box = el("div", "lbl-sep", v ? "justify-content:center;" : "align-items:center;");
    box.appendChild(el("span", "", v ? `height:100%;border-left:${line}` : `width:100%;border-top:${line}`));
    return box;
  },
};

/* Conditions d'affichage d'un bloc pour un composant donné. */
export function visibleFor(b, comp) {
  if (b.only_cats) {
    const cat = String(comp?.category || "").toLowerCase();
    const want = String(b.only_cats).toLowerCase().split(",").map((x) => x.trim()).filter(Boolean);
    if (want.length && !want.some((w) => cat.includes(w))) return false;
  }
  if (b.hide_empty && (b.type === "text" || b.type === "badge") && !blockText(b, comp)) return false;
  return true;
}

/* Rend l'étiquette d'un composant. opts.editor : affiche aussi les blocs vides
   (avec le nom du champ) et les blocs masqués en transparence. */
export function renderLabel(layout, comp, opts = {}) {
  const cv = layout.canvas || { w: 50, h: 30 };
  const root = el("div", "lbl", `width:${cv.w}mm;height:${cv.h}mm;background:${cv.bg || "#fff"};`);
  for (const b of layout.blocks || []) {
    if (b.hidden && !opts.editor) continue;
    const off = !visibleFor(b, comp);                    // condition d'affichage non remplie
    if (off && !opts.editor) continue;
    const content = (RENDERERS[b.type] || (() => null))(b, comp, opts);
    if (!content) continue;
    const wrap = el("div", "lbl-b", `left:${b.x}mm;top:${b.y}mm;width:${b.w}mm;height:${b.h}mm;`
      + `opacity:${b.hidden || off ? 0.25 : (b.opacity ?? 1)};`);
    wrap.dataset.id = b.id;
    wrap.appendChild(content);
    root.appendChild(wrap);
  }
  return root;
}

/* Ajuste les textes « réduire pour tenir » et mesure les débordements.
   À appeler une fois l'étiquette dans le document (il faut mesurer).
   Renvoie {id: "ok" | "shrunk" | "truncated"} pour les blocs texte et badge. */
export function fitLabel(root, layout) {
  const out = {};
  for (const b of layout.blocks || []) {
    if (b.hidden || (b.type !== "text" && b.type !== "badge")) continue;
    const wrap = root.querySelector(`.lbl-b[data-id="${CSS.escape(b.id)}"]`);
    const inner = wrap?.querySelector(".lbl-t__in, .lbl-badge__in");
    if (!inner || inner.classList.contains("is-empty") || wrap.querySelector(".is-empty")) { continue; }
    const over = () => (b.type === "badge"
      ? inner.scrollWidth > inner.clientWidth + 0.5
      : inner.scrollHeight > inner.clientHeight + 0.5 || inner.offsetHeight > wrap.clientHeight + 0.5);
    let status = "ok";
    if (over()) {
      status = "truncated";
      if (b.fit) {
        const start = b.font_size || 2.5, min = b.min_size || Math.max(1.2, start * 0.65);
        for (let s = start - 0.1; s >= min - 1e-6; s -= 0.1) {
          inner.style.fontSize = s.toFixed(2) + "mm";
          if (!over()) { status = "shrunk"; break; }
        }
      }
    }
    out[b.id] = status;
  }
  return out;
}

/* Place une étiquette à l'échelle `scale` (px par mm) dans `host`. */
export function mountScaled(host, layout, comp, scale, opts) {
  const cv = layout.canvas || { w: 50, h: 30 };
  const label = renderLabel(layout, comp, opts);
  const k = scale / MM_PX;
  label.style.transform = `scale(${k})`;
  label.style.transformOrigin = "0 0";
  host.style.width = cv.w * scale + "px";
  host.style.height = cv.h * scale + "px";
  host.replaceChildren(label);
  fitLabel(label, layout);
  return label;
}

/* Attend le chargement des images d'un conteneur (avant impression). */
export function imagesReady(root) {
  return Promise.all([...root.querySelectorAll("img")].map((img) => (img.complete ? null
    : new Promise((r) => { img.addEventListener("load", r, { once: true }); img.addEventListener("error", r, { once: true }); }))));
}
