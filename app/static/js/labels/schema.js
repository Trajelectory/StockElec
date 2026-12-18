/* Types de blocs : nom, glyphe, valeurs par défaut et panneau de propriétés.

   Le panneau est décrit, pas codé : chaque section liste des contrôles
   {key, label, kind, …} que l'éditeur sait afficher (voir editor.js, buildControl).
   kind : field | text | number | color | select | seg | toggle | range */

import { FIELDS, FONTS } from "./render.js";
import { supplierFields } from "../modules/suppliers.js";

const fieldOptions = FIELDS.map((f) => ({ value: f.key, label: f.label, group: f.group }));
const fontOptions = Object.keys(FONTS).map((k) => ({ value: k, label: k === "mono" ? "Monospace" : k }));
const weightOptions = [{ value: "400", label: "Normal" }, { value: "600", label: "Semi" }, { value: "700", label: "Gras" }];
const alignOptions = [{ value: "left", label: "Gauche" }, { value: "center", label: "Centre" }, { value: "right", label: "Droite" }];

const typography = (withClamp) => ({
  title: "Texte",
  controls: [
    { key: "font_family", label: "Police", kind: "select", options: fontOptions, half: true },
    { key: "font_size", label: "Taille", kind: "number", unit: "mm", step: 0.1, min: 0.8, max: 20, half: true },
    { key: "font_weight", label: "Graisse", kind: "seg", options: weightOptions },
    { key: "align", label: "Alignement", kind: "seg", options: alignOptions },
    { key: "color", label: "Couleur", kind: "color", category: true, half: true },
    ...(withClamp ? [
      { key: "line_clamp", label: "Lignes max", kind: "number", step: 1, min: 0, max: 10, half: true, hint: "0 = sans limite" },
      { key: "valign", label: "Vertical", kind: "seg", options: [{ value: "top", label: "Haut" }, { value: "middle", label: "Milieu" }, { value: "bottom", label: "Bas" }] },
      { key: "line_height", label: "Interligne", kind: "number", step: 0.05, min: 0.8, max: 2, half: true },
      { key: "fit", label: "Réduire le texte pour qu'il tienne", kind: "toggle" },
      { key: "min_size", label: "Taille mini", kind: "number", unit: "mm", step: 0.1, min: 0.8, max: 10, half: true, showIf: (b) => b.fit },
    ] : []),
  ],
});

const content = (fields) => ({
  title: "Contenu",
  controls: [
    { key: "field", label: "Champ", kind: "field", options: fields },
    { key: "fallback", label: "Si vide, afficher", kind: "field", options: [{ value: "", label: "— rien —", group: "" }, ...fields] },
    { key: "custom_text", label: "Texte", kind: "text", showIf: (b) => b.field === "custom", placeholder: "Texte libre" },
    { key: "prefix", label: "Préfixe", kind: "text", half: true, placeholder: "ex. ⌖ " },
    { key: "suffix", label: "Suffixe", kind: "text", half: true, placeholder: "ex. pcs" },
  ],
});

const appearance = (bgKey = "bg") => ({
  title: "Apparence",
  controls: [
    { key: bgKey, label: "Fond", kind: "color", category: true, half: true },
    { key: "border_radius", label: "Arrondi", kind: "number", unit: "mm", step: 0.5, min: 0, max: 20, half: true },
    { key: "border", label: "Bordure", kind: "toggle" },
    { key: "border_color", label: "Couleur bordure", kind: "color", half: true, showIf: (b) => b.border },
    { key: "border_width", label: "Épaisseur", kind: "number", unit: "mm", step: 0.1, min: 0.1, max: 3, half: true, showIf: (b) => b.border },
    { key: "opacity", label: "Opacité", kind: "range", min: 0.1, max: 1, step: 0.05 },
  ],
});

/* Conditions d'affichage, communes à tous les blocs. */
export const VISIBILITY = {
  title: "Affichage",
  controls: [
    { key: "hide_empty", label: "Masquer si le champ est vide", kind: "toggle", showIf: (b) => b.type === "text" || b.type === "badge" },
    { key: "only_cats", label: "Seulement pour les catégories", kind: "text", placeholder: "ex. résist, condens (vide = toutes)" },
  ],
};

export const TYPES = {
  text: {
    name: "Texte", glyph: "T", sub: "Champ ou texte libre", tint: "#a5a9f7",
    defaults: { w: 30, h: 6, field: "description", font_size: 2.5, font_weight: "700", color: "#111111",
      align: "left", font_family: "Arial", line_clamp: 2, line_height: 1.2, fit: true, min_size: 1.8 },
    panel: [content(fieldOptions), typography(true)],
  },
  badge: {
    name: "Badge", glyph: "◉", sub: "Emplacement, boîtier…", tint: "#f5b544",
    defaults: { w: 16, h: 4.5, field: "location", bg: "category_color", color: "#ffffff", font_size: 2,
      font_weight: "700", border_radius: 1, align: "center", font_family: "mono", prefix: "" },
    panel: [content(fieldOptions), typography(false), appearance()],
  },
  qr: {
    name: "QR code", glyph: "▦", sub: "Lien vers la fiche", tint: "#7fb0e8",
    defaults: { w: 12, h: 12, show_label: false, label_size: 1.2, bg: "#ffffff" },
    panel: [{
      title: "QR code",
      controls: [
        { kind: "note", text: "Le code mène à la fiche du composant (adresse réglée dans les Réglages)." },
        { key: "show_label", label: "Réf. LCSC sous le code", kind: "toggle" },
        { key: "label_size", label: "Taille légende", kind: "number", unit: "mm", step: 0.1, min: 0.8, max: 4, half: true, showIf: (b) => b.show_label },
      ],
    }],
  },
  barcode: {
    name: "Code-barres", glyph: "|||", sub: "Code 128 · LCSC, MPN", tint: "#5fdcef",
    defaults: { w: 30, h: 8, field: "lcsc_part_number", show_text: true, text_size: 1.4, bar_color: "#000000", bg: "#ffffff" },
    panel: [{
      title: "Code-barres",
      controls: [
        { key: "field", label: "Contenu", kind: "field", options: fieldOptions.filter((f) => [...supplierFields(), "manufacture_part_number", "location", "custom"].includes(f.value)) },
        { key: "custom_text", label: "Texte", kind: "text", showIf: (b) => b.field === "custom" },
        { key: "show_text", label: "Texte sous les barres", kind: "toggle" },
        { key: "text_size", label: "Taille du texte", kind: "number", unit: "mm", step: 0.1, min: 0.8, max: 4, half: true, showIf: (b) => b.show_text !== false },
        { key: "bar_color", label: "Couleur", kind: "color", half: true },
      ],
    }],
  },
  image: {
    name: "Photo", glyph: "▣", sub: "Image du composant", tint: "#6fd6a6",
    defaults: { w: 12, h: 12, fit: "contain", bg: "transparent", border_radius: 1 },
    panel: [{
      title: "Photo",
      controls: [
        { key: "fit", label: "Cadrage", kind: "seg", options: [{ value: "contain", label: "Entière" }, { value: "cover", label: "Remplir" }] },
        { key: "grayscale", label: "Noir et blanc", kind: "toggle" },
        { key: "padding", label: "Marge intérieure", kind: "number", unit: "mm", step: 0.5, min: 0, max: 10, half: true },
      ],
    }, appearance()],
  },
  rect: {
    name: "Forme", glyph: "■", sub: "Rectangle, pastille", tint: "#f0a6fb",
    defaults: { w: 20, h: 8, bg: "category_color", border_radius: 1 },
    panel: [{ title: "Forme", controls: [
      { key: "shape", label: "Forme", kind: "seg", options: [{ value: "", label: "Rectangle" }, { value: "ellipse", label: "Ellipse" }] },
    ] }, appearance()],
  },
  bands: {
    name: "Code couleur", glyph: "▥", sub: "Anneaux d'une résistance", tint: "#e9d6a8",
    defaults: { w: 13, h: 4.2, body: "#e9d6a8", only_cats: "" },
    panel: [{ title: "Code couleur", controls: [
      { kind: "note", text: "Anneaux calculés à partir de la valeur et de la tolérance. Rien n'est imprimé pour les composants qui ne sont pas des résistances." },
      { key: "body", label: "Corps", kind: "color", half: true },
    ] }],
  },
  separator: {
    name: "Ligne", glyph: "—", sub: "Séparateur", tint: "#aab4c3",
    defaults: { w: 30, h: 1, direction: "horizontal", thickness: 0.3, color: "#999999", dash: false },
    panel: [{
      title: "Ligne",
      controls: [
        { key: "direction", label: "Sens", kind: "seg", options: [{ value: "horizontal", label: "Horizontale" }, { value: "vertical", label: "Verticale" }] },
        { key: "thickness", label: "Épaisseur", kind: "number", unit: "mm", step: 0.1, min: 0.1, max: 3, half: true },
        { key: "color", label: "Couleur", kind: "color", category: true, half: true },
        { key: "dash", label: "Pointillés", kind: "toggle" },
      ],
    }],
  },
};

/* Panneau commun à tous les blocs : position et taille. */
export const GEOMETRY = {
  title: "Position et taille",
  controls: [
    { key: "x", label: "X", kind: "number", unit: "mm", step: 0.5, quarter: true },
    { key: "y", label: "Y", kind: "number", unit: "mm", step: 0.5, quarter: true },
    { key: "w", label: "L", kind: "number", unit: "mm", step: 0.5, min: 0.5, quarter: true },
    { key: "h", label: "H", kind: "number", unit: "mm", step: 0.5, min: 0.3, quarter: true },
  ],
};

/* Nom lisible d'un bloc (calques) : son nom, sinon le champ, sinon le type. */
export function blockName(b) {
  if (b.name) return b.name;
  const f = FIELDS.find((x) => x.key === b.field);
  if ((b.type === "text" || b.type === "badge") && f) return f.key === "custom" ? (b.custom_text || "Texte libre") : f.label;
  return TYPES[b.type]?.name || b.type;
}

export const PAPERS = [
  { name: "Blanc", bg: "#ffffff" }, { name: "Ivoire", bg: "#fbf5e6" }, { name: "Kraft", bg: "#cfa36b" },
  { name: "Jaune", bg: "#fff36b" }, { name: "Noir", bg: "#141414" }, { name: "Transparent", bg: "transparent" },
];

export const FORMATS = [
  { name: "Gridfinity 1×1", w: 41, h: 12 }, { name: "Gridfinity 2×1", w: 83, h: 12 },
  { name: "Gridfinity 3×1", w: 125, h: 12 }, { name: "Tiroir / sachet", w: 50, h: 30 },
  { name: "Compact", w: 40, h: 20 }, { name: "Rouleau 62 mm", w: 62, h: 29 }, { name: "Façade de tiroir", w: 70, h: 29 }, { name: "Grande boîte", w: 90, h: 50 },
  // Face avant d'un bac (faces.json) : partie plate de la face, ruban 29 ou bande 12
  { name: "Face avant 1 case", w: 32, h: 29 }, { name: "Face avant 2 cases", w: 74, h: 29 },
  { name: "Face avant 3 cases", w: 116, h: 29 }, { name: "Face avant 4 cases", w: 158, h: 29 },
  { name: "Face avant 1 case · bande 12", w: 32, h: 12 }, { name: "Face avant 2 cases · bande 12", w: 74, h: 12 },
  { name: "Face avant 3 cases · bande 12", w: 116, h: 12 }, { name: "Face avant 4 cases · bande 12", w: 158, h: 12 },
];
