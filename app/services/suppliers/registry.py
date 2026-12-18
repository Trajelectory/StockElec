"""Registre des fournisseurs : le seul endroit qui dit quels fournisseurs existent.

Chaque fournisseur a sa colonne de référence dans `components`, un module d'API
dans ce paquet (fetch, enabled…), un nom, une couleur et des liens vers son site.
Le reste de l'application parcourt ce registre au lieu de recopier la liste :
ajouter un fournisseur, c'est écrire son module et ajouter une ligne ici
(plus la colonne dans app/database.py).

L'ordre compte : c'est l'ordre de préférence quand un composant a plusieurs
références (réappro, nom des images, recherche d'une pièce par sa référence).
"""
import importlib
from dataclasses import dataclass
from urllib.parse import quote


@dataclass(frozen=True)
class Supplier:
    key: str            # identifiant court, utilisé partout (« mouser »)
    name: str           # nom affiché (« Mouser »)
    short: str          # pastille (« MO »)
    color: str          # couleur de la pastille
    field: str          # colonne de la référence dans `components`
    site: str           # page d'accueil
    search: str         # recherche sur le site, la référence est ajoutée à la fin
    page: str = ""      # page produit, « {ref} » remplacé par la référence (sinon : la recherche)
    ref_hint: str = ""  # exemple de référence, pour les aides de saisie
    needs_key: bool = True   # faut-il une clé d'API pour l'interroger ?
    columns: tuple = ()      # en-têtes de colonne possibles dans un CSV (BOM, panier), en minuscules
    cart_column: str = "Part Number"   # en-tête attendu par l'import de panier du site

    @property
    def api(self):
        """Module d'API (app.services.suppliers.<key>), importé à la demande."""
        return importlib.import_module(f"app.services.suppliers.{self.key}")

    def enabled(self):
        """Interrogeable maintenant : pas besoin de clé, ou clé configurée."""
        return not self.needs_key or self.api.enabled()

    def url(self, ref):
        """Lien vers la pièce sur le site du fournisseur."""
        ref = quote(str(ref or ""))
        return self.page.replace("{ref}", ref) if self.page else self.search + ref

    @property
    def referer(self):
        """En-tête Referer pour télécharger les images du fournisseur (certains CDN l'exigent)."""
        return self.site.rstrip("/") + "/"

    def as_dict(self):
        """Pour les templates et le JavaScript."""
        return {"key": self.key, "name": self.name, "short": self.short, "color": self.color,
                "field": self.field, "site": self.site, "search": self.search, "page": self.page,
                "hint": self.ref_hint, "cart": self.cart_column}


SUPPLIERS = (
    Supplier("lcsc", "LCSC", "LC", "#e8843f", "lcsc_part_number", "https://www.lcsc.com",
             "https://www.lcsc.com/search?q=", page="https://www.lcsc.com/product-detail/{ref}.html",
             ref_hint="C25804", needs_key=False, cart_column="LCSC Part Number",
             columns=("lcsc", "lcsc part number", "lcsc part #", "lcsc#", "lcsc part",
                      "jlcpcb part #", "jlcpcb part", "jlc part #", "jlc part")),
    Supplier("mouser", "Mouser", "MO", "#2f9fd0", "mouser_part_number", "https://www.mouser.fr",
             "https://www.mouser.fr/c/?q=", ref_hint="595-NE5532P", cart_column="Mouser Part Number",
             columns=("mouser", "mouser part number", "mouser part #", "mouser #", "mouser part")),
    Supplier("digikey", "DigiKey", "DK", "#e04848", "digikey_part_number", "https://www.digikey.fr",
             "https://www.digikey.fr/en/products/result?keywords=", ref_hint="296-1340-5-ND",
             cart_column="Digi-Key Part Number",
             columns=("digikey", "digi-key", "digikey part number", "digikey part #",
                      "digi-key part number", "digi-key part #")),
    Supplier("tme", "TME", "TME", "#2b6cb0", "tme_part_number", "https://www.tme.eu/fr/",
             "https://www.tme.eu/fr/katalog/?queryPhrase=", ref_hint="NE5532P",
             cart_column="Symbol",         # format de l'import de liste TME non vérifié
             columns=("tme", "tme symbol", "tme part number", "tme part #", "symbol tme", "symbole tme")),
)

BY_KEY = {s.key: s for s in SUPPLIERS}
FIELDS = tuple(s.field for s in SUPPLIERS)
# Fournisseurs à API par clé, interrogeables par référence fabricant (pas LCSC)
API_SUPPLIERS = tuple(s for s in SUPPLIERS if s.needs_key)


def get(key):
    return BY_KEY.get(key)


def name(key, default="le fournisseur"):
    s = BY_KEY.get(key)
    return s.name if s else default


def enabled_api_suppliers():
    """Fournisseurs à clé effectivement configurés."""
    return [s for s in API_SUPPLIERS if s.enabled()]


def refs(row):
    """{clé: référence} des références renseignées d'une ligne `components` (ou d'un dict)."""
    keys = row.keys() if hasattr(row, "keys") else row
    return {s.key: row[s.field] for s in SUPPLIERS if s.field in keys and row[s.field]}


def first_ref(row):
    """(fournisseur, référence) préférés d'un composant, ou (None, "")."""
    for s in SUPPLIERS:
        try:
            ref = row[s.field]
        except (KeyError, IndexError):
            continue
        if ref:
            return s, ref
    return None, ""


def file_prefix(row, fallback):
    """Préfixe des fichiers d'un composant (images…) : sa première référence fournisseur."""
    return first_ref(row)[1] or fallback


def empty_groups():
    """Groupes vides dans l'ordre du registre, plus « unknown » (sans fournisseur)."""
    return {**{s.key: [] for s in SUPPLIERS}, "unknown": []}


def group_items(rows, make_item):
    """Range des lignes par fournisseur préféré : {clé: [item…], "unknown": […]}.
    `make_item(row)` construit l'item ; sa référence est ajoutée sous « ref »."""
    groups = empty_groups()
    for r in rows:
        s, ref = first_ref(r)
        groups[s.key if s else "unknown"].append({**make_item(r), "ref": ref})
    return groups


def for_templates():
    return [s.as_dict() for s in SUPPLIERS]
