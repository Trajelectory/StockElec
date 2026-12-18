"""Fournisseur Mouser — API officielle v1 (clé gratuite).

Clé lue dans la config (MOUSER_API_KEY / variable d'env). Sans clé, fetch()
renvoie None : le fournisseur est simplement inactif.
"""
import logging

import requests
from flask import current_app

from app.models import settings
from app.services.suppliers.base import bad_query, check_response, empty, num, tiers_price
from app.services.suppliers.matching import mfr_compatible, mpn_matches, searchable_mpn

logger = logging.getLogger(__name__)

NAME = "mouser"
REQUEST_DELAY = 2.2          # 30 appels par minute au plus
API_URL = "https://api.mouser.com/api/v1/search/partnumber"

# Carte de la page Réglages (identifiants à saisir, aide)
SETTINGS = {
    "desc": "Réf. Mouser trouvées automatiquement, prix et disponibilité.",
    "fields": [("mouser_api_key", "Clé API")],
    "help_url": "https://www.mouser.fr/api-hub/",
    "help": "Gratuit avec un compte Mouser : « Search API » dans l'API Hub.",
    "missing": "Aucune clé Mouser enregistrée.",
}


def _key():
    return settings.get("mouser_api_key") or current_app.config.get("MOUSER_API_KEY", "")


def enabled():
    return bool(_key())


def matches(ref):
    return False  # pas de motif fiable -> tenté en repli par lookup


def normalize(part):
    if not part:
        return None
    info = empty()
    info["source"] = NAME
    info["mouser_part_number"] = part.get("MouserPartNumber")
    info["mpn"] = part.get("ManufacturerPartNumber")
    info["manufacturer"] = part.get("Manufacturer")
    info["description"] = part.get("Description")
    info["category_path"] = part.get("Category")
    info["datasheet_url"] = part.get("DataSheetUrl")
    info["product_url"] = part.get("ProductDetailUrl")
    info["image_url"] = part.get("ImagePath")
    breaks = part.get("PriceBreaks") or []
    if breaks:
        raw = str(breaks[0].get("Price", "")).replace("€", "").replace(",", ".").strip()
        try:
            info["unit_price"] = round(float(raw), 6)
        except ValueError:
            pass
        try:
            qty = int(breaks[0].get("Quantity", 0))
            if qty:
                info["moq"] = qty
        except (TypeError, ValueError):
            pass
    attrs = {}
    for a in part.get("ProductAttributes") or []:
        name, value = a.get("AttributeName"), a.get("AttributeValue")
        if name and value:
            attrs[name] = value
    info["attributes"] = attrs
    return info


def fetch_part(ref):
    """Pièce brute renvoyée par Mouser (prix par quantité, stock, cycle de vie), ou None."""
    key = _key()
    if not key:
        return None
    try:
        resp = requests.post(
            API_URL, params={"apiKey": key},
            json={"SearchByPartRequest": {"mouserPartNumber": ref.strip(),
                                          "partSearchOptions": "Exact"}},
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            timeout=15)
        check_response(resp, "Mouser")
        parts = (resp.json().get("SearchResults") or {}).get("Parts") or []
        return parts[0] if parts else None
    except (requests.RequestException, ValueError) as e:
        logger.warning("[Mouser] %s — %s", ref, e)
        return None


def fetch(ref):
    return normalize(fetch_part(ref))


def search_parts(query):
    """Recherche brute par référence (MPN ou réf. Mouser) : liste des pièces renvoyées.

    Contrairement à fetch(), les erreurs réseau / quota remontent
    (requests.RequestException) : l'appelant distingue « introuvable » d'« erreur ».
    """
    key = _key()
    if not key:
        return []
    resp = requests.post(
        API_URL, params={"apiKey": key},
        json={"SearchByPartRequest": {"mouserPartNumber": query.strip(), "partSearchOptions": "Exact"}},
        headers={"Content-Type": "application/json", "Accept": "application/json"}, timeout=12)
    check_response(resp, "Mouser")
    body = resp.json()
    if body.get("Errors"):
        raise requests.RequestException("Mouser : " + "; ".join(str(e.get("Message", e)) for e in body["Errors"]))
    return (body.get("SearchResults") or {}).get("Parts") or []


def test():
    """Requête minimale pour vérifier la clé (lève une exception en cas d'échec)."""
    search_parts("NE5532")


# ───────── Veille des prix ─────────
def price_check(ref):
    part = fetch_part(ref)
    if part is None:
        return None
    breaks = part.get("PriceBreaks") or []
    p1, p10, p100 = tiers_price([(int(num(b.get("Quantity")) or 0), num(b.get("Price"))) for b in breaks])
    cur = next((b.get("Currency") for b in breaks if b.get("Currency")), "")
    stock = num(part.get("AvailabilityInStock") or part.get("Availability"))
    return {"found": 1, "price": p1, "price10": p10, "price100": p100, "currency": cur or "€",
            "stock": int(stock) if stock is not None else None,
            "lifecycle": str(part.get("LifecycleStatus") or "")[:60]}


# ───────── Référence croisée (d'après le MPN) ─────────
def _min_qty(part):
    try:
        return int(str(part.get("Min") or "1").replace(" ", ""))
    except ValueError:
        return 1


def find_by_mpn(mpn, manufacturer):
    if not enabled():
        return {"status": "disabled"}
    if not searchable_mpn(mpn):
        return {"status": "none"}
    try:
        parts = search_parts(searchable_mpn(mpn))
    except (requests.RequestException, ValueError) as e:
        if bad_query(e):
            return {"status": "none"}
        logger.warning("[crossref Mouser] %s — %s", mpn, e)
        return {"status": "error", "error": str(e)[:160]}
    good = [p for p in parts
            if p.get("MouserPartNumber") and p.get("MouserPartNumber") != "N/A"
            and mpn_matches(mpn, p.get("ManufacturerPartNumber"))
            and mfr_compatible(manufacturer, p.get("Manufacturer"))]
    if not good:
        return {"status": "none"}
    # Plusieurs conditionnements : on préfère celui qui se commande à l'unité (bande coupée)
    best = min(good, key=_min_qty)
    return {"status": "found", "ref": best["MouserPartNumber"], "url": best.get("ProductDetailUrl") or ""}
