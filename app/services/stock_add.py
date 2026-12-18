"""Ajout au stock depuis un dict normalisé — logique partagée entre
l'ajout par référence et l'import BOM.

Gère : composant déjà présent (réapprovisionnement), upsert de la catégorie,
téléchargement de l'image, création + mouvement initial.
"""
import json

from app.database import get_db
from app.services import image_fetch, stock_search
from app.models import component as comp_model
from app.models import category as cat_model
from app.services.suppliers import registry


def add_or_restock(data, quantity=0, min_stock=0, fetch_image=True):
    """Renvoie (component_id, created: bool).

    Si le composant (même réf. chez l'un de ses fournisseurs) existe déjà, on
    réapprovisionne au lieu de dupliquer.
    """
    existing = comp_model.get_by_supplier_ref(data)
    if existing:
        if quantity:
            comp_model.add_stock(existing["id"], quantity, "Import / ajout (réf déjà en stock)")
        return existing["id"], False

    if data.get("category_id"):
        cat_model.ensure(data["category_id"], data.get("category_path"),
                         data.get("parent_category_id"), data.get("parent_category_name"))

    image_path = None
    if fetch_image:
        image_path = image_fetch.fetch_for(data, registry.file_prefix(data, "comp"))

    cid = comp_model.create(data, quantity=quantity, min_stock=min_stock, image_path=image_path)
    return cid, True


def _with_loc(rows):
    locs = comp_model.locations_for([r["id"] for r in rows])
    out = []
    for r in rows:
        loc = locs.get(r["id"])
        out.append({"id": r["id"], "description": r["description"] or "", "lcsc": r["lcsc_part_number"] or "",
                    "quantity": r["quantity"] or 0, "loc": loc["label"] if loc else ""})
    return out


def existing_for(data):
    """Le composant déjà en stock pour cette pièce (même réf. fournisseur, sinon même MPN), ou None."""
    db = get_db()
    row = comp_model.get_by_supplier_ref(data)
    if not row and data.get("mpn"):
        row = db.execute("SELECT id, description, lcsc_part_number, quantity FROM components "
                         "WHERE UPPER(mpn) = UPPER(?) LIMIT 1", (data["mpn"],)).fetchone()
    return _with_loc([row])[0] if row else None


def similar_for(data, exclude_id=None, limit=3):
    """Composants de même valeur et même boîtier (une 10 kΩ 0603 d'une autre marque)."""
    wanted = stock_search.component_value({"attributes": json.dumps(data.get("attributes") or {}),
                                           "description": data.get("description") or ""})
    pkg = stock_search.norm_package(data.get("package"))
    if not wanted or not pkg:
        return []
    rows = get_db().execute("SELECT id, description, lcsc_part_number, package, quantity, attributes FROM components "
                            "WHERE package IS NOT NULL AND package != ''").fetchall()
    hits = []
    for r in rows:
        if r["id"] == exclude_id or stock_search.norm_package(r["package"]) != pkg:
            continue
        have = stock_search.component_value(r)
        if have and stock_search.same_value(wanted, have):
            hits.append(r)
    hits.sort(key=lambda r: -(r["quantity"] or 0))
    return _with_loc(hits[:limit])
