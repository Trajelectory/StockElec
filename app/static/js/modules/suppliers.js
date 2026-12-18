/* Fournisseurs (LCSC, Mouser, DigiKey, TME…) : le registre du serveur, injecté une fois
   dans base.html (#se-suppliers). Les modules lisent ici au lieu de recopier la liste. */

let list = null;

/** [{key, name, short, color, field, site, search, page, hint, cart}] dans l'ordre du registre. */
export function suppliers() {
  if (!list) {
    try { list = JSON.parse(document.getElementById("se-suppliers")?.textContent || "[]"); } catch (_) { list = []; }
  }
  return list;
}

export const supplier = (key) => suppliers().find((s) => s.key === key) || null;
export const supplierName = (key, fallback = "le fournisseur") => supplier(key)?.name || fallback;
/** Colonnes de référence fournisseur (lcsc_part_number, mouser_part_number…). */
export const supplierFields = () => suppliers().map((s) => s.field);
