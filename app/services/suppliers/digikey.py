"""Fournisseur DigiKey — API officielle v4 (OAuth2 client credentials).

Identifiants lus dans les réglages (base), repli sur la config/env.
Sans identifiants, fetch() renvoie None.

Stratégie de récupération (reprise du code éprouvé) :
  1. productdetails (riche : Parameters/attributs, PhotoUrl, prix) sur la réf
     telle quelle, puis sans un éventuel préfixe "NNN-".
  2. Repli /keyword (allégé) si productdetails échoue, puis 2e appel
     productdetails sur la réf DigiKey exacte pour récupérer les attributs.
"""
import logging
import re
import threading
import time
from urllib.parse import unquote

import requests
from flask import current_app

from app.models import settings
from app.services.suppliers.base import bad_query, check_response, empty, num, tiers_price
from app.services.suppliers.matching import mfr_compatible, mpn_matches, searchable_mpn

logger = logging.getLogger(__name__)

NAME = "digikey"
REQUEST_DELAY = 0.7
TOKEN_URL = "https://api.digikey.com/v1/oauth2/token"
SEARCH_URL = "https://api.digikey.com/products/v4/search/keyword"
DETAILS_URL = "https://api.digikey.com/products/v4/search/{part}/productdetails"

# Carte de la page Réglages (identifiants à saisir, aide)
SETTINGS = {
    "desc": "Réf. DigiKey trouvées automatiquement (connexion OAuth).",
    "fields": [("digikey_client_id", "Client ID"), ("digikey_client_secret", "Client Secret")],
    "help_url": "https://developer.digikey.com/",
    "help": "Crée une application « Production » sur le portail développeur, avec l'API Product Information.",
    "missing": "Client ID et Secret DigiKey requis.",
}

_token = {"value": None, "exp": 0}
_lock = threading.Lock()


def _id():
    return settings.get("digikey_client_id") or current_app.config.get("DIGIKEY_CLIENT_ID", "")


def _secret():
    return settings.get("digikey_client_secret") or current_app.config.get("DIGIKEY_CLIENT_SECRET", "")


def enabled():
    return bool(_id() and _secret())


def matches(ref):
    return False


def _get_token(force=False):
    now = time.time()
    if not force:
        with _lock:
            if _token["value"] and now < _token["exp"] - 60:
                return _token["value"]
    try:
        resp = requests.post(TOKEN_URL, data={
            "client_id": _id(), "client_secret": _secret(),
            "grant_type": "client_credentials",
        }, timeout=15)
        resp.raise_for_status()
        data = resp.json()
        with _lock:
            _token["value"] = data.get("access_token")
            _token["exp"] = now + int(data.get("expires_in", 1800))
        return _token["value"]
    except (requests.RequestException, ValueError) as e:
        logger.warning("[DigiKey] token — %s", e)
        return None


def _headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "X-DIGIKEY-Client-Id": _id(),
        "Content-Type": "application/json",
        "X-DIGIKEY-Locale-Site": "FR",
        "X-DIGIKEY-Locale-Language": "en",
        "X-DIGIKEY-Locale-Currency": "EUR",
    }


def _details(candidate, headers):
    url = DETAILS_URL.format(part=requests.utils.quote(candidate, safe=""))
    resp = requests.get(url, headers=headers, timeout=15)
    if resp.status_code == 401:
        token = _get_token(force=True)
        if token:
            headers["Authorization"] = f"Bearer {token}"
            resp = requests.get(url, headers=headers, timeout=15)
    if resp.status_code == 200:
        data = resp.json()
        return data.get("Product") or data
    return None


def fetch_raw(ref):
    token = _get_token() if enabled() else None
    if not token:
        return None
    headers = _headers(token)

    candidates = [ref]
    stripped = re.sub(r"^\d{2,4}-", "", ref)
    if stripped != ref:
        candidates.append(stripped)
    for cand in candidates:
        try:
            product = _details(cand, headers)
            if product:
                return product
        except (requests.RequestException, ValueError):
            pass                                   # candidat suivant

    try:
        resp = requests.post(SEARCH_URL, headers=headers,
                             json={"Keywords": ref, "Limit": 1}, timeout=15)
        resp.raise_for_status()
        products = resp.json().get("Products") or []
        if not products:
            return None
        product = products[0]
        dk = next((v.get("DigiKeyProductNumber") or v.get("DigiKeyPartNumber")
                   for v in (product.get("ProductVariations") or [])
                   if v.get("DigiKeyProductNumber") or v.get("DigiKeyPartNumber")), None)
        if dk:
            try:
                richer = _details(dk, headers)
                if richer and richer.get("Parameters"):
                    return richer
            except (requests.RequestException, ValueError):
                pass
        return product
    except (requests.RequestException, ValueError) as e:
        logger.warning("[DigiKey] %s — %s", ref, e)
        return None


def normalize(product):
    if not product:
        return None
    info = empty()
    info["source"] = NAME

    desc = product.get("Description") or {}
    info["description"] = desc.get("ProductDescription") or desc.get("DetailedDescription")
    if desc.get("DetailedDescription") and desc["DetailedDescription"] != info["description"]:
        info["description_long"] = desc["DetailedDescription"]

    info["mpn"] = product.get("ManufacturerProductNumber")

    variations = product.get("ProductVariations") or []
    if variations:
        info["digikey_part_number"] = (variations[0].get("DigiKeyProductNumber")
                                       or variations[0].get("DigiKeyPartNumber"))
    info["manufacturer"] = (product.get("Manufacturer") or {}).get("Name")
    info["category_path"] = (product.get("Category") or {}).get("Name")

    params = product.get("Parameters") or []
    for p in params:
        name = str(p.get("ParameterText") or p.get("Parameter") or "").lower()
        if "package" in name or "case" in name:
            info["package"] = str(p.get("ValueText") or p.get("Value") or "")
            break

    info["datasheet_url"] = product.get("DatasheetUrl")

    photo = (product.get("PhotoUrl") or product.get("PrimaryPhoto")
             or next((v.get("PhotoUrl") for v in variations if v.get("PhotoUrl")), None))
    if photo:
        info["image_url"] = unquote(photo)

    price = product.get("UnitPrice")
    if price:
        try:
            info["unit_price"] = round(float(price), 6) if float(price) > 0 else None
        except (TypeError, ValueError):
            pass
    if info["unit_price"] is None:
        for v in variations:
            pricing = v.get("StandardPricing") or []
            if pricing:
                try:
                    cheapest = sorted(pricing, key=lambda x: int(x.get("BreakQuantity", 0)))[0]
                    val = float(cheapest.get("UnitPrice", 0))
                    if val > 0:
                        info["unit_price"] = round(val, 6)
                        qty = int(cheapest.get("BreakQuantity", 0))
                        if qty:
                            info["moq"] = qty
                        break
                except (ValueError, IndexError, TypeError):
                    pass

    attrs = {}
    for p in params:
        name = str(p.get("ParameterText") or p.get("Parameter") or "")
        value = str(p.get("ValueText") or p.get("Value") or "")
        if name and value and value not in ("", "-", "N/A", "None"):
            attrs[name] = value
    info["attributes"] = attrs

    if product.get("ProductUrl"):
        info["product_url"] = product["ProductUrl"]
    return info


def fetch(ref):
    return normalize(fetch_raw(ref))


def search_products(keyword, limit=10):
    """Recherche brute par mot-clé (MPN) : correspondances exactes d'abord, puis produits.

    Les erreurs réseau / quota remontent (requests.RequestException).
    """
    token = _get_token() if enabled() else None
    if not token:
        return []
    headers = _headers(token)
    body = {"Keywords": keyword.strip(), "Limit": limit}
    resp = requests.post(SEARCH_URL, headers=headers, json=body, timeout=12)
    if resp.status_code == 401:
        token = _get_token(force=True)
        if token:
            headers["Authorization"] = f"Bearer {token}"
            resp = requests.post(SEARCH_URL, headers=headers, json=body, timeout=12)
    check_response(resp, "DigiKey")
    data = resp.json()
    return (data.get("ExactMatches") or []) + (data.get("Products") or [])


def test():
    """Requête minimale pour vérifier les identifiants (lève une exception en cas d'échec)."""
    search_products("NE5532", limit=1)


# ───────── Veille des prix ─────────
def price_check(ref):
    prod = fetch_raw(ref)
    if prod is None:
        return None
    pricing = prod.get("StandardPricing") or []
    if not pricing:
        for v in prod.get("ProductVariations") or []:
            pricing = v.get("StandardPricing") or []
            if pricing:
                break
    p1, p10, p100 = tiers_price([(int(num(t.get("BreakQuantity")) or 0), num(t.get("UnitPrice"))) for t in pricing])
    status = prod.get("ProductStatus")
    if isinstance(status, dict):
        status = status.get("Status")
    stock = num(prod.get("QuantityAvailable"))
    return {"found": 1, "price": p1, "price10": p10, "price100": p100, "currency": "€",
            "stock": int(stock) if stock is not None else None, "lifecycle": str(status or "")[:60]}


# ───────── Référence croisée (d'après le MPN) ─────────
def _best_variation(product):
    """Conditionnement préféré : bande coupée, puis vrac / tube / plateau, puis le reste."""
    variations = [v for v in (product.get("ProductVariations") or [])
                  if v.get("DigiKeyProductNumber") or v.get("DigiKeyPartNumber")]
    if not variations:
        return None

    def rank(v):
        pkg = str((v.get("PackageType") or {}).get("Name") or "").lower()
        return (0 if "cut tape" in pkg else 1 if "bulk" in pkg or "tube" in pkg or "tray" in pkg else 2,
                v.get("MinimumOrderQuantity") or 1)
    best = min(variations, key=rank)
    return best.get("DigiKeyProductNumber") or best.get("DigiKeyPartNumber")


def find_by_mpn(mpn, manufacturer):
    if not enabled():
        return {"status": "disabled"}
    if not searchable_mpn(mpn):
        return {"status": "none"}
    try:
        products = search_products(searchable_mpn(mpn))
    except (requests.RequestException, ValueError) as e:
        if bad_query(e):
            return {"status": "none"}
        logger.warning("[crossref DigiKey] %s — %s", mpn, e)
        return {"status": "error", "error": str(e)[:160]}
    for p in products:
        mfr = (p.get("Manufacturer") or {}).get("Name") or (p.get("Manufacturer") or {}).get("Value")
        if mpn_matches(mpn, p.get("ManufacturerProductNumber") or p.get("ManufacturerPartNumber")) \
                and mfr_compatible(manufacturer, mfr):
            ref = _best_variation(p)
            if ref:
                return {"status": "found", "ref": ref, "url": p.get("ProductUrl") or ""}
    return {"status": "none"}
