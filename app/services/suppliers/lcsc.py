"""Fournisseur LCSC — endpoint JSON interne (sans clé).

GET https://wmsc.lcsc.com/ftps/wm/product/detail?productCode=Cxxxx
Réponse : {"code":200,"ok":true,"result":{...}}
"""
import logging
import re

import requests

from app.services.suppliers.base import empty, num, tiers_price

logger = logging.getLogger(__name__)

NAME = "lcsc"
REQUEST_DELAY = 0.6
DETAIL_URL = "https://wmsc.lcsc.com/ftps/wm/product/detail"

_SESSION = requests.Session()
_SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
    "Referer": "https://www.lcsc.com/",
    "Origin": "https://www.lcsc.com",
})

_RE = re.compile(r"^C\d+$", re.IGNORECASE)


def enabled():
    return True                      # pas de clé : toujours interrogeable


def matches(ref):
    return bool(_RE.match(ref.strip()))


def fetch_raw(ref):
    """Renvoie le dict `result` brut de LCSC, ou None."""
    try:
        resp = _SESSION.get(DETAIL_URL, params={"productCode": ref.strip()}, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") == 200 and payload.get("ok"):
            return payload.get("result") or {}
        logger.warning("[LCSC] %s — code %s", ref, payload.get("code"))
    except (requests.RequestException, ValueError) as e:
        logger.warning("[LCSC] %s — %s", ref, e)
    return None


def normalize(result):
    """result LCSC -> dict normalisé."""
    if not result:
        return None
    info = empty()
    info["source"] = NAME
    info["lcsc_part_number"] = result.get("productCode")

    for k in ("productNameEn", "productIntroEn", "productDescEn", "productName"):
        if result.get(k):
            info["description"] = result[k]
            break
    for k in ("productDescEn", "productIntroEn"):
        v = result.get(k)
        if v and v != info["description"]:
            info["description_long"] = v
            break

    info["mpn"] = result.get("productModel")
    for k in ("brandNameEn", "brandName", "manufacturerNameEn"):
        if result.get(k):
            info["manufacturer"] = result[k]
            break
    for k in ("encapStandard", "encap", "packageName", "package"):
        if result.get(k):
            info["package"] = result[k]
            break

    info["category_id"] = result.get("catalogId")
    leaf = result.get("catalogName")
    info["parent_category_id"] = result.get("parentCatalogId")
    parent = result.get("parentCatalogName")
    info["parent_category_name"] = parent
    if leaf:
        info["category_path"] = f"{parent} / {leaf}" if parent else leaf

    images = result.get("productImages") or []
    if isinstance(images, list) and images:
        info["image_url"] = images[0]
    elif isinstance(images, str):
        info["image_url"] = images

    prices = result.get("productPriceList") or result.get("priceList") or []
    if isinstance(prices, list) and prices:
        try:
            first = sorted(prices, key=lambda x: x.get("ladder", 0) or x.get("quantity", 0))[0]
            price = first.get("price") or first.get("usdPrice") or first.get("productPrice")
            if price:
                info["unit_price"] = round(float(price), 6)
            moq = first.get("ladder") or first.get("quantity")
            if moq:
                info["moq"] = int(moq)
        except (IndexError, KeyError, TypeError, ValueError):
            pass

    params = result.get("paramVOList") or result.get("paramList") or []
    attrs = {}
    for p in params if isinstance(params, list) else []:
        name = p.get("paramNameEn") or p.get("paramName")
        value = p.get("paramValueEn") or p.get("paramValue")
        if name and value:
            attrs[name] = value
    info["attributes"] = attrs

    if result.get("pdfUrl"):
        info["datasheet_url"] = result["pdfUrl"]
    if result.get("productCode"):
        info["product_url"] = f"https://www.lcsc.com/product-detail/{result['productCode']}.html"
    return info


def fetch(ref):
    return normalize(fetch_raw(ref))


# Recherche du site (non documentée) : POST v3 depuis 2025, l'ancien GET en secours.
SEARCH_URL = "https://wmsc.lcsc.com/ftps/wm/search/v3/global"
SEARCH_URL_OLD = "https://wmsc.lcsc.com/ftps/wm/search/global"
LIST_URL = "https://wmsc.lcsc.com/ftps/wm/product/query/list"   # liste paginée : trouve TDA7293 → TDA7293V


class SearchError(Exception):
    """LCSC n'a pas répondu à une recherche (message lisible : statut HTTP, réseau…)."""


def _find_products(obj):
    """Cherche récursivement les dicts ressemblant à un produit (avec productCode)."""
    found = []
    if isinstance(obj, dict):
        if obj.get("productCode"):
            found.append(obj)
        for v in obj.values():
            found += _find_products(v)
    elif isinstance(obj, list):
        for v in obj:
            found += _find_products(v)
    return found


def _search_payload(keyword):
    """Réponse JSON brute d'une recherche ; SearchError si aucune des deux adresses ne répond."""
    errors = []
    for method, url in (("post", SEARCH_URL), ("get", SEARCH_URL_OLD)):
        try:
            if method == "post":
                resp = _SESSION.post(url, json={"keyword": keyword}, timeout=15)
            else:
                resp = _SESSION.get(url, params={"keyword": keyword}, timeout=15)
            resp.raise_for_status()
            payload = resp.json()
        except requests.HTTPError as e:
            errors.append(f"HTTP {e.response.status_code}")
            continue
        except ValueError:
            errors.append("réponse non JSON")
            continue
        except requests.RequestException as e:
            errors.append(type(e).__name__)
            continue
        if isinstance(payload, dict) and payload.get("code") not in (None, 200):
            errors.append(f"code {payload.get('code')} : {str(payload.get('msg') or '')[:60]}")
            continue
        return payload
    raise SearchError(" / ".join(errors))


def _norm(s):
    return re.sub(r"[\s.\-_/]", "", str(s or "")).lower()


def _list_products(keyword):
    """Liste produit filtrée par mot-clé : sert quand la recherche globale ne propose
    rien pour une réf. fabricant incomplète (suffixe de boîtier, d'emballage…)."""
    try:
        resp = _SESSION.post(LIST_URL, json={"keyword": keyword, "currentPage": 1, "pageSize": 25}, timeout=15)
        resp.raise_for_status()
        payload = resp.json()
    except (requests.RequestException, ValueError):
        return []
    products = _find_products(payload)
    if " " not in keyword.strip():                  # une réf. : on garde ce qui la contient vraiment
        k = _norm(keyword)
        products = [p for p in products if k in _norm(p.get("productModel")) or k == _norm(p.get("productCode"))]
    return products


def _search_products(keyword):
    """Produits d'une recherche. Une réf. exacte peut renvoyer une simple redirection
    vers la fiche : on lit alors la fiche complète. Rien trouvé : liste produit en secours."""
    payload = _search_payload(keyword)
    result = payload.get("result") if isinstance(payload, dict) else None
    if isinstance(result, dict) and result.get("scene") == "REDIRECT_PRODUCT_DETAIL":
        code = (result.get("tipProductDetailUrlVO") or {}).get("productCode")
        raw = fetch_raw(code) if code else None
        if raw:
            return [raw]
    return _find_products(payload) or _list_products(keyword)


def search_by_mpn(mpn):
    """Cherche un composant LCSC par référence fabricant. Renvoie l'info
    normalisée (avec image_url LCSC) ou None. Tout échec -> None (best effort)."""
    mpn = (mpn or "").strip()
    if not mpn:
        return None
    try:
        products = _search_products(mpn)
    except SearchError:
        return None
    if not products:
        return None
    norm = mpn.lower().replace(" ", "")
    best = next((p for p in products
                 if norm in str(p.get("productModel") or p.get("productIntroEn") or "").lower().replace(" ", "")),
                products[0])
    code = best.get("productCode")
    return fetch(code) if code else None


def _num(v):
    try:
        return float(str(v).replace(",", "."))
    except (TypeError, ValueError):
        return None


def _light(p):
    """Produit d'une recherche LCSC -> ligne courte pour une liste de choix."""
    tiers = p.get("productPriceList") or p.get("priceList") or []
    tiers = sorted((t for t in tiers if isinstance(t, dict)), key=lambda t: t.get("ladder") or t.get("quantity") or 0)
    first = tiers[0] if tiers else {}
    price = next((_num(first.get(k)) for k in ("currencyPrice", "discountPrice", "productPrice", "price", "usdPrice")
                  if _num(first.get(k))), None)
    stock = next((p[k] for k in ("stockNumber", "stockNum", "stock", "productStock") if p.get(k) is not None), None)
    if stock is None and any(k in p for k in ("stockSz", "stockJs", "wmStockHk")):   # stock par entrepôt
        stock = sum(_num(p.get(k)) or 0 for k in ("stockSz", "stockJs", "wmStockHk"))
    code = p.get("productCode")
    return {
        "lcsc": code,
        "mpn": p.get("productModel") or "",
        "manufacturer": p.get("brandNameEn") or p.get("brandName") or "",
        "package": p.get("encapStandard") or p.get("encap") or p.get("packageName") or "",
        "description": p.get("productIntroEn") or p.get("productDescEn") or p.get("productNameEn") or "",
        "price": price,
        "currency": first.get("currencySymbol") or "",
        "moq": int(first.get("ladder") or first.get("quantity") or 0) or None,
        "stock": int(_num(stock)) if _num(stock) is not None else None,
        "datasheet_url": p.get("pdfUrl") or "",
        "product_url": f"https://www.lcsc.com/product-detail/{code}.html",
        "image_url": _first_image(p),
    }


def _first_image(p):
    imgs = p.get("productImages") or p.get("productImageUrl") or ""
    if isinstance(imgs, list):
        imgs = imgs[0] if imgs else ""
    return imgs if isinstance(imgs, str) else ""


def search(keyword, limit=6):
    """Recherche par mots-clés (endpoint interne du site, non documenté).

    Renvoie une liste de lignes courtes (voir _light), les mieux stockées
    d'abord. SearchError si LCSC ne répond pas (à distinguer d'une liste vide).
    """
    keyword = (keyword or "").strip()
    if not keyword:
        return []
    if matches(keyword):                         # une réf. Cxxxx : la fiche directe est plus sûre
        raw = fetch_raw(keyword)
        if raw is None:
            raise SearchError("fiche produit injoignable")
        return [_light(raw)] if raw else []
    seen, rows = set(), []
    for p in _search_products(keyword):
        code = p.get("productCode")
        if code in seen or not matches(str(code)):
            continue
        seen.add(code)
        rows.append(_light(p))
    rows.sort(key=lambda r: -(r["stock"] or 0))
    return rows[:limit]


# ───────── Veille des prix ─────────
def price_check(ref):
    raw = fetch_raw(ref)
    if raw is None:
        return None                          # LCSC injoignable : on ne conclut rien
    if not raw:
        return {"found": 0}
    tiers, currency = [], ""
    for t in raw.get("productPriceList") or raw.get("priceList") or []:
        q = t.get("ladder") or t.get("quantity")
        p = num(t.get("currencyPrice")) if t.get("currencyPrice") is not None else \
            num(t.get("productPrice") or t.get("price") or t.get("usdPrice"))
        currency = currency or (t.get("currencySymbol") or "")
        tiers.append((int(q or 0), p))
    p1, p10, p100 = tiers_price(tiers)
    stock = next((raw[k] for k in ("stockNumber", "stockNum", "stock", "productStock") if raw.get(k) is not None), None)
    life = next((str(v) for k, v in raw.items() if re.search(r"cycle|discontin", k, re.I) and v not in (None, "", False, 0)), "")
    return {"found": 1, "price": p1, "price10": p10, "price100": p100, "currency": currency or "",
            "stock": int(num(stock)) if num(stock) is not None else None, "lifecycle": life[:60]}
