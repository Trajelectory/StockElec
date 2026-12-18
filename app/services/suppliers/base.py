"""Interface commune aux fournisseurs (un module par fournisseur dans ce paquet,
déclaré dans registry.py).

Chaque module expose :
    NAME              clé du fournisseur (« mouser »)
    REQUEST_DELAY     pause entre deux requêtes lors des relevés en série (s)
    enabled()         interrogeable (clé configurée) ?
    matches(ref)      la référence a-t-elle le format de ce fournisseur ?
    fetch(ref)        fiche normalisée (voir empty()) ou None
    price_check(ref)  relevé de prix : {"found", "price", "price10", "price100",
                      "currency", "stock", "lifecycle"}, {"found": 0} si la pièce
                      n'existe plus, None si le fournisseur ne répond pas
Les fournisseurs à clé exposent en plus :
    find_by_mpn(mpn, manufacturer)  {"status": found|none|error|disabled, "ref", "url"}
    test()            requête minimale ; lève une exception si la clé ne marche pas

La normalisation garantit que le flux d'ajout ne dépend pas du fournisseur.
"""
import re

import requests

from app.services.suppliers.registry import FIELDS


def empty():
    """Fiche normalisée vide."""
    return {
        "source": None,
        **{f: None for f in FIELDS},
        "mpn": None, "manufacturer": None, "package": None,
        "description": None, "description_long": None,
        "category_id": None, "category_path": None,
        "parent_category_id": None, "parent_category_name": None,
        "datasheet_url": None, "product_url": None, "image_url": None,
        "unit_price": None, "moq": None, "attributes": {},
    }


# ───────── Erreurs ─────────
class SupplierError(requests.RequestException):
    """Réponse d'erreur d'un fournisseur : code HTTP et explication, jamais l'URL
    (Mouser y met la clé d'API, qui finirait dans les journaux)."""

    def __init__(self, supplier, status, detail=""):
        self.status = status
        super().__init__(f"{supplier} {status}" + (f" : {detail}" if detail else ""))


def check_response(resp, supplier):
    """Lève SupplierError si la réponse est une erreur, avec le message renvoyé par le fournisseur."""
    if resp.ok:
        return
    try:
        body = resp.json()
    except ValueError:
        body = None
    detail = ""
    if isinstance(body, dict):
        errors = body.get("Errors") or body.get("errors")
        detail = (body.get("error_description") or body.get("message") or body.get("detail")
                  or (errors and "; ".join(str(e.get("Message", e)) if isinstance(e, dict) else str(e) for e in errors))
                  or body.get("error") or body.get("status") or "")
    raise SupplierError(supplier, resp.status_code, str(detail or resp.reason or "")[:200])


def bad_query(error):
    """Vrai si le fournisseur a refusé la recherche elle-même (400, 404) : la pièce est
    introuvable chez lui, ce n'est pas une panne (réseau, quota, clé)."""
    return getattr(error, "status", None) in (400, 404)


# ───────── Prix ─────────
def num(v):
    """« 1 234,50 € » → 1234.5 ; None si illisible."""
    if v in (None, ""):
        return None
    try:
        return float(re.sub(r"[^\d.,-]", "", str(v)).replace(",", "."))
    except ValueError:
        return None


def tiers_price(tiers):
    """[(quantité, prix)] → prix unitaire par 1, par 10, par 100 (palier applicable)."""
    tiers = sorted((q, p) for q, p in tiers if q and p is not None and p > 0)
    if not tiers:
        return None, None, None

    def at(n):
        ok = [p for q, p in tiers if q <= n]
        return ok[-1] if ok else tiers[0][1]
    return at(1), at(10), at(100)
