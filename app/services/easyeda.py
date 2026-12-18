"""Aperçus EasyEDA — symbole schématique + empreinte PCB d'un composant LCSC.

API : https://easyeda.com/api/products/<REF>/svgs
result[0] = symbole, result[1] = empreinte ; chacun a un 'svg' et parfois un 'png'.

Proprement : on sauve le PNG si EasyEDA en fournit un, sinon le SVG brut
(le navigateur rend les deux). Cache dans instance/media/easyeda/, servi par
la route /media existante. Aucune dépendance image (ni Pillow ni cairosvg).
"""
import logging
import os
import urllib.request

import requests

logger = logging.getLogger(__name__)

API_URL = "https://easyeda.com/api/products/{ref}/svgs"
SUBDIR = "easyeda"

_SESSION = requests.Session()
_SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36",
    "Referer": "https://easyeda.com/",
    "Accept": "application/json",
})
_IMG_HEADERS = {"User-Agent": "Mozilla/5.0", "Referer": "https://easyeda.com/"}


def _dir(media_dir):
    d = os.path.join(media_dir, SUBDIR)
    os.makedirs(d, exist_ok=True)
    return d


def cached(ref, media_dir):
    """Chemins relatifs des aperçus déjà en cache (ou None)."""
    ref = ref.strip().upper()
    d = _dir(media_dir)
    out = {"symbol": None, "footprint": None}
    for kind in ("symbol", "footprint"):
        for ext in (".png", ".svg"):
            name = f"{ref}_{kind}{ext}"
            if os.path.isfile(os.path.join(d, name)):
                out[kind] = f"{SUBDIR}/{name}"
                break
    return out


def _save_item(item, dest_base):
    """Sauve le PNG (si dispo) sinon le SVG. Renvoie le nom de fichier ou None."""
    png = item.get("png") or ""
    if png:
        url = ("https:" + png) if png.startswith("//") else png
        try:
            req = urllib.request.Request(url, headers=_IMG_HEADERS)
            with urllib.request.urlopen(req, timeout=15) as r:
                raw = r.read()
            if len(raw) > 100:
                with open(dest_base + ".png", "wb") as f:
                    f.write(raw)
                return os.path.basename(dest_base + ".png")
        except Exception:  # noqa: BLE001 — pas de PNG : on essaie le SVG ci-dessous
            pass
    svg = item.get("svg") or ""
    if svg and svg.lstrip().startswith("<"):
        with open(dest_base + ".svg", "w", encoding="utf-8") as f:
            f.write(svg)
        return os.path.basename(dest_base + ".svg")
    return None


def fetch_and_save(ref, media_dir):
    """Renvoie {'symbol': relpath|None, 'footprint': relpath|None}.

    Court-circuite si déjà en cache (aucun appel réseau).
    """
    ref = ref.strip().upper()
    hit = cached(ref, media_dir)
    if hit["symbol"] or hit["footprint"]:
        return hit

    try:
        resp = _SESSION.get(API_URL.format(ref=ref), timeout=15)
        resp.raise_for_status()
        data = resp.json()
    except (requests.RequestException, ValueError) as e:
        logger.warning("[EasyEDA] %s — %s", ref, e)
        return {"symbol": None, "footprint": None}

    if not data.get("success"):
        return {"symbol": None, "footprint": None}
    result = data.get("result") or []

    d = _dir(media_dir)
    out = {"symbol": None, "footprint": None}
    if len(result) > 0:
        name = _save_item(result[0], os.path.join(d, f"{ref}_symbol"))
        if name:
            out["symbol"] = f"{SUBDIR}/{name}"
    if len(result) > 1:
        name = _save_item(result[1], os.path.join(d, f"{ref}_footprint"))
        if name:
            out["footprint"] = f"{SUBDIR}/{name}"
    return out
