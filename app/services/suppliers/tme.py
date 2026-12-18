"""Fournisseur TME (Transfer Multisort Elektronik) — API officielle v2.

Documentation : https://developers.tme.eu/en/api-doc/v2 (spécification OpenAPI :
https://developers.tme.eu/openapi.json). Les clés créées après le 14 mai 2026 ne
marchent qu'avec cette version.

Identifiants (réglages) : le token de l'application (50 caractères) et son secret
(20 caractères). Ils servent à obtenir un jeton d'accès de courte durée
(POST /auth/token, Basic token:secret), renouvelé automatiquement. Sans
identifiants, le fournisseur est simplement inactif.

Une fiche se construit en quatre requêtes : produit, prix et stock, caractéristiques,
documents (photos, datasheet). Prix demandés en EUR, pour la France, hors TVA.
"""
import base64
import logging
import re
import threading
import time

import requests
from flask import current_app

from app.models import settings
from app.services.suppliers import registry
from app.services.suppliers.base import SupplierError, bad_query, check_response, empty, tiers_price
from app.services.suppliers.matching import mfr_compatible, mpn_matches, searchable_mpn

logger = logging.getLogger(__name__)

NAME = "tme"
REQUEST_DELAY = 0.5
API = "https://api.tme.eu"
COUNTRY, CURRENCY, LANGUAGE = "FR", "EUR", "fr"
TIMEOUT = 12

# Carte de la page Réglages (identifiants à saisir, aide)
SETTINGS = {
    "desc": "Fiches, prix (EUR, hors TVA) et stock TME ; réf. TME trouvées d'après le MPN.",
    "fields": [("tme_token", "Token"), ("tme_secret", "Secret de l'application")],
    "help_url": "https://developers.tme.eu/",
    "help": "Compte développeur gratuit : crée une application, puis copie son token (50 caractères) et son secret (20).",
    "missing": "Token et secret TME requis.",
}

_token = {"value": None, "exp": 0}
_lock = threading.Lock()


class TmeError(SupplierError):
    """Identifiants TME manifestement mal copiés (vérifiés avant tout appel)."""

    def __init__(self, detail):
        super().__init__("TME", "réglages", detail)


# ───────── Identifiants et jeton ─────────
def _app_token():
    return (settings.get("tme_token") or current_app.config.get("TME_TOKEN", "")).strip()


def _app_secret():
    return (settings.get("tme_secret") or current_app.config.get("TME_SECRET", "")).strip()


def enabled():
    return bool(_app_token() and _app_secret())


def matches(ref):
    return False        # les symboles TME n'ont pas de format reconnaissable : tenté en repli


def _access_token(force=False):
    """Jeton d'accès valide (mis en cache jusqu'à 30 s avant son expiration)."""
    with _lock:
        if not force and _token["value"] and time.time() < _token["exp"] - 30:
            return _token["value"]
    basic = base64.b64encode(f"{_app_token()}:{_app_secret()}".encode()).decode()
    resp = requests.post(f"{API}/auth/token", data={"grant_type": "client_credentials"},
                         headers={"Authorization": f"Basic {basic}", "Accept": "application/json"}, timeout=TIMEOUT)
    check_response(resp, "TME")
    body = resp.json()
    with _lock:
        _token["value"] = body["access_token"]
        _token["exp"] = time.time() + int(body.get("expires_in") or 300)
        return _token["value"]


def _data(path, params):
    """GET authentifié ; un jeton refusé est redemandé une fois. Renvoie l'objet « data » de la réponse.
    Les erreurs réseau / identifiants remontent (requests.RequestException)."""
    params = {"country": COUNTRY, **params}
    for attempt in (0, 1):
        headers = {"Authorization": f"Bearer {_access_token(force=attempt == 1)}",
                   "Accept": "application/json", "Accept-Language": LANGUAGE}
        resp = requests.get(f"{API}{path}", params=params, headers=headers, timeout=TIMEOUT)
        if resp.status_code == 401 and attempt == 0:
            continue
        check_response(resp, "TME")
        return (resp.json() or {}).get("data") or {}
    return {}


def _get(path, params):
    """Liste d'une réponse TME (data.elements) : /products, /products/data, /parameters, /files."""
    return _data(path, params).get("elements") or []


def _url(u):
    """Les photos et documents TME arrivent souvent sans protocole (« //… »)."""
    return f"https:{u}" if u and u.startswith("//") else (u or None)


# ───────── Lecture ─────────
def _lookup(params):
    """/products avec ces paramètres ; une requête refusée (400, 404) compte comme « rien trouvé »."""
    try:
        return _get("/products", params)
    except SupplierError as e:
        if bad_query(e):
            return []
        raise


def _product(ref):
    """Produit TME pour une référence, None si introuvable. Trois essais, du plus précis au plus large :
      1. symbole TME exact : souvent différent de la réf. fabricant (« 1N4007-DIO ») ;
      2. réf. fabricant exacte ;
      3. recherche texte, en gardant le produit dont le symbole ou la réf. fabricant correspond
         (la doc de /products est ambiguë sur symbols[] / mpns[], la recherche sert de filet)."""
    for key in ("symbols[]", "mpns[]"):
        items = _lookup({key: ref})
        if items:
            return items[0]
    phrase = searchable_mpn(ref)
    if not phrase:
        return None
    try:
        found = search_products(phrase, limit=20)
    except SupplierError as e:
        if bad_query(e):
            return None
        raise
    return next((p for p in found if mpn_matches(ref, p.get("symbol"))
                 or any(mpn_matches(ref, m) for m in p.get("manufacturer_symbols") or [])), None)


def _first(items):
    return items[0] if items else {}


def fetch_raw(ref):
    """{"product", "data", "parameters", "files"} bruts, {} si introuvable, None si TME ne répond pas."""
    if not enabled():
        return None
    ref = (ref or "").strip()
    try:
        product = _product(ref)
        if not product:
            return {}
        sym = product["symbol"]
        return {
            "product": product,
            "data": _first(_get("/products/data", {"symbols[]": sym, "scope[]": ["prices", "stock"], "currency": CURRENCY})),
            "parameters": _first(_get("/products/parameters", {"symbols[]": sym})),
            "files": _first(_get("/products/files", {"symbols[]": sym})),
        }
    except (requests.RequestException, ValueError, KeyError) as e:
        logger.warning("[TME] %s — %s", ref, e)
        return None


def _parameters(raw):
    """{nom: valeur} des caractéristiques TME."""
    out = {}
    for p in ((raw.get("parameters") or {}).get("parameters") or {}).get("elements") or []:
        values = ", ".join(str(v.get("value")) for v in p.get("values") or [] if v.get("value") not in (None, ""))
        if p.get("name") and values:
            out[p["name"]] = values
    return out


_PACKAGE_PARAM = re.compile(r"^(bo[iî]tier|case|package|enveloppe)", re.I)


def _price_breaks(raw):
    return [(int(t.get("amount") or 0), t.get("price"))
            for t in (((raw.get("data") or {}).get("prices") or {}).get("elements") or [])]


def normalize(raw):
    if not raw:
        return None
    p = raw["product"]
    files = raw.get("files") or {}
    attrs = _parameters(raw)
    photo = (p.get("assets") or {}).get("primary_photo") or (files.get("assets") or {}).get("primary_photo") or {}
    docs = (files.get("documents") or {}).get("elements") or []
    sheet = next((d for d in docs if d.get("type") == "DTE"), None) or next(iter(docs), None)
    breaks = sorted(b for b in _price_breaks(raw) if b[0])
    info = empty()
    info.update({
        "source": NAME,
        "tme_part_number": p.get("symbol"),
        "mpn": next(iter(p.get("manufacturer_symbols") or []), None),
        "manufacturer": (p.get("manufacturer") or {}).get("name"),
        "description": p.get("description"),
        "category_path": (p.get("category") or {}).get("name"),
        "package": next((v for k, v in attrs.items() if _PACKAGE_PARAM.match(k)), None),
        "image_url": _url(photo.get("high_resolution") or photo.get("prime")),
        "datasheet_url": _url(sheet.get("url")) if sheet else None,
        "product_url": registry.get(NAME).url(p.get("symbol")),
        "unit_price": round(float(breaks[0][1]), 6) if breaks and breaks[0][1] is not None else None,
        "moq": p.get("minimal_amount") or None,
        "attributes": attrs,
    })
    return info


def fetch(ref):
    return normalize(fetch_raw(ref))


def search_products(phrase, limit=10):
    """Recherche brute par mot-clé ou MPN (2 à 40 caractères). Les erreurs remontent."""
    if not enabled():
        return []
    phrase = (phrase or "").strip()[:40]
    if len(phrase) < 2:
        return []
    data = _data("/products/search", {"phrase": phrase, "scope[]": "products", "limit": max(1, min(100, limit))})
    return (data.get("products") or {}).get("elements") or []        # la recherche range sa liste sous data.products


def test():
    """Requête minimale pour vérifier les identifiants (lève une exception en cas d'échec).
    Les longueurs sont vérifiées d'abord : c'est l'erreur de copie la plus courante."""
    token, secret = _app_token(), _app_secret()
    if len(token) != 50:
        raise TmeError(f"le token doit faire 50 caractères, celui enregistré en fait {len(token)}. "
                       "C'est la « private key » (bouton « Show private keys »), pas le token temporaire.")
    if len(secret) != 20:
        raise TmeError(f"le secret doit faire 20 caractères, celui enregistré en fait {len(secret)} "
                       "(« Application secret » de ton application).")
    _access_token(force=True)
    search_products("NE5532", limit=1)


# ───────── Veille des prix ─────────
def price_check(ref):
    if not enabled():
        return None
    try:
        product = _product(ref)
        if not product:
            return {"found": 0}
        data = _first(_get("/products/data", {"symbols[]": product["symbol"], "scope[]": ["prices", "stock"],
                                              "currency": CURRENCY}))
    except (requests.RequestException, ValueError, KeyError) as e:
        logger.warning("[TME] relevé %s — %s", ref, e)
        return None
    p1, p10, p100 = tiers_price(_price_breaks({"data": data}))
    status = ", ".join(str(s) for s in product.get("product_status") or [])
    stock = data.get("stock_quantity")
    return {"found": 1, "price": p1, "price10": p10, "price100": p100,
            "currency": "€" if ((data.get("prices") or {}).get("currency") or CURRENCY) == "EUR" else data["prices"]["currency"],
            "stock": int(stock) if isinstance(stock, (int, float)) else None, "lifecycle": status[:60]}


# ───────── Référence croisée (d'après le MPN) ─────────
def find_by_mpn(mpn, manufacturer):
    if not enabled():
        return {"status": "disabled"}
    if not searchable_mpn(mpn):
        return {"status": "none"}
    try:
        products = search_products(searchable_mpn(mpn), limit=20)
    except (requests.RequestException, ValueError) as e:
        if bad_query(e):
            return {"status": "none"}
        logger.warning("[crossref TME] %s — %s", mpn, e)
        return {"status": "error", "error": str(e)[:160]}
    for p in products:
        mpns = p.get("manufacturer_symbols") or []
        if any(mpn_matches(mpn, m) for m in mpns) and mfr_compatible(manufacturer, (p.get("manufacturer") or {}).get("name")):
            sym = p.get("symbol")
            if sym:
                return {"status": "found", "ref": sym, "url": registry.get(NAME).url(sym)}
    return {"status": "none"}
