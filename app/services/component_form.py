"""Lecture et validation du formulaire d'édition d'un composant.

Le contrôleur reste mince : il appelle `parse(form)`, vérifie ce qui demande
la base (unicité LCSC), puis enregistre. En cas d'erreur, `values` permet de
réafficher le formulaire tel que l'utilisateur l'a rempli.
"""
from dataclasses import dataclass, field

from app.services.suppliers import registry

# Champs texte libres, enregistrés tels quels (espaces retirés). La réf. LCSC est à part (format, unicité).
TEXT_FIELDS = ("description", "description_long", "manufacturer", "mpn", "package", "notes",
               *(s.field for s in registry.API_SUPPLIERS))
URL_FIELDS = ("datasheet_url", "product_url")
MAX_DESCRIPTION = 80     # au-delà, l'étiquette et la liste tronquent


@dataclass
class EditForm:
    data: dict = field(default_factory=dict)          # champs prêts pour comp_model.update
    quantity: int | None = None                       # None = inchangé / invalide
    attributes: list = field(default_factory=list)    # [(clé, valeur), ...] dans l'ordre saisi
    attributes_sent: bool = False                     # la section était présente dans le POST
    raw_attributes: list = field(default_factory=list)  # lignes telles que saisies (réaffichage)
    values: dict = field(default_factory=dict)        # saisie brute, pour réafficher
    errors: dict = field(default_factory=dict)        # {champ: message}

    @property
    def ok(self):
        return not self.errors


def _int(raw, *, minimum=0):
    raw = (raw or "").strip()
    if raw == "":
        return None
    value = int(raw)                                  # ValueError géré par l'appelant
    if value < minimum:
        raise ValueError
    return value


def _price(raw):
    raw = (raw or "").replace("€", "").replace(" ", "").replace(",", ".").strip()
    if raw == "":
        return None
    value = float(raw)
    if value < 0:
        raise ValueError
    return value


def parse(form):
    """form : request.form (MultiDict). Renvoie un EditForm."""
    f = EditForm(values={k: form.get(k, "") for k in form.keys()})
    d = f.data

    for name in TEXT_FIELDS:
        d[name] = form.get(name, "").strip()
    if len(d["description"]) > MAX_DESCRIPTION:
        f.errors["description"] = f"{MAX_DESCRIPTION} caractères maximum."

    for name in URL_FIELDS:
        url = form.get(name, "").strip()
        if url and not url.lower().startswith(("http://", "https://")):
            f.errors[name] = "L'adresse doit commencer par http:// ou https://."
        d[name] = url

    # Réf. LCSC : vide -> None (champ UNIQUE : deux chaînes vides entreraient en conflit)
    d["lcsc_part_number"] = form.get("lcsc_part_number", "").strip().upper() or None

    cat = form.get("category_id", "").strip()
    d["category_id"] = int(cat) if cat.isdigit() else None

    try:
        d["min_stock"] = _int(form.get("min_stock")) or 0
    except ValueError:
        f.errors["min_stock"] = "Nombre entier positif attendu."
    try:
        d["moq"] = _int(form.get("moq"), minimum=1)
    except ValueError:
        f.errors["moq"] = "Nombre entier, au moins 1."
    try:
        d["unit_price"] = _price(form.get("unit_price"))
    except ValueError:
        f.errors["unit_price"] = "Prix invalide (ex. 0,3200)."
    try:
        f.quantity = _int(form.get("quantity"))
    except ValueError:
        f.errors["quantity"] = "Nombre entier positif attendu."

    if "attr_key" in form or form.get("attributes_sent"):
        f.attributes_sent = True
        keys, vals = form.getlist("attr_key"), form.getlist("attr_value")
        f.raw_attributes = list(zip(keys, vals))
        seen = set()
        for k, v in zip(keys, vals):
            k, v = k.strip(), v.strip()
            if not k and not v:
                continue                              # ligne vide : ignorée
            if not k:
                f.errors["attributes"] = "Chaque valeur doit avoir un nom de paramètre."
                continue
            if k.lower() in seen:
                f.errors["attributes"] = f"Paramètre en double : « {k} »."
                continue
            seen.add(k.lower())
            f.attributes.append((k, v))
    return f
