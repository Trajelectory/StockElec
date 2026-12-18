"""Téléchargement et validation d'images produit -> instance/media/.

Téléchargement via urllib (méthode éprouvée, compatible avec les protections
anti-hotlink de Mouser/DigiKey qui filtrent selon le client). Essaie d'abord
avec le referer fourni, puis sans. Renvoie le nom de fichier (servi via
/media/<fichier>) ou None.
"""
import logging
import os
import urllib.parse
import urllib.request

from flask import current_app

logger = logging.getLogger(__name__)

_MIN_SIZE = 500
_VALID_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp"}
_MAGIC = (b"\xff\xd8\xff", b"\x89PNG", b"GIF8", b"RIFF", b"BM")
_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
       "(KHTML, like Gecko) Chrome/122.0.0.0 Safari/537.36")
_ACCEPT = "image/avif,image/webp,image/apng,image/svg+xml,image/*,*/*;q=0.8"


def _valid(content, ctype=""):
    if not content or len(content) < _MIN_SIZE:
        return False
    if ctype and ctype.lower().startswith("image/"):
        return True
    if content.lstrip()[:1] in (b"<", b"{"):
        return False
    if any(content.startswith(m) for m in _MAGIC):
        return True
    return len(content) >= _MIN_SIZE * 10


def _ext(url, ctype=""):
    ext = os.path.splitext(url.split("?")[0])[-1].lower()
    if ext in _VALID_EXTS:
        return ext
    m = {"image/jpeg": ".jpg", "image/png": ".png", "image/gif": ".gif",
         "image/webp": ".webp"}.get((ctype or "").split(";")[0].strip().lower())
    return m or ".jpg"


def _safe_url(url):
    url = (url or "").strip()
    if url.startswith("//"):
        url = "https:" + url
    p = urllib.parse.urlsplit(url)
    return urllib.parse.urlunsplit(p._replace(path=urllib.parse.quote(p.path, safe="/%")))


def _fetch(url, referer):
    headers = {"User-Agent": _UA, "Accept": _ACCEPT}
    if referer:
        headers["Referer"] = referer
    try:
        req = urllib.request.Request(url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.read(), resp.headers.get("Content-Type", "")
    except Exception as e:  # urllib lève des exceptions variées (HTTP, URL, SSL…)
        logger.warning("[images] urllib referer=%r -> %s", referer or "(aucun)", e)
        return None, ""


def _fetch_requests(url, referer):
    try:
        import requests
    except ImportError:
        return None, ""
    headers = {"User-Agent": _UA, "Accept": _ACCEPT}
    if referer:
        headers["Referer"] = referer
    try:
        r = requests.get(url, headers=headers, timeout=20, allow_redirects=True)
        r.raise_for_status()
        return r.content, r.headers.get("Content-Type", "")
    except Exception as e:
        logger.warning("[images] requests referer=%r -> %s", referer or "(aucun)", e)
        return None, ""


def _fetch_warmup(url, referer):
    """Session requests : on visite d'abord l'origine pour récupérer les cookies
    (ak_bmsc/bm_sz d'Akamai), puis on demande l'image avec la même session."""
    try:
        import requests
    except ImportError:
        return None, ""
    parts = urllib.parse.urlsplit(url)
    origin = f"{parts.scheme}://{parts.netloc}/"
    headers = {"User-Agent": _UA, "Accept": _ACCEPT, "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"}
    try:
        sess = requests.Session()
        sess.headers.update(headers)
        try:
            sess.get(origin, timeout=15)  # réchauffe les cookies
        except requests.RequestException:
            pass
        h = dict(headers)
        if referer:
            h["Referer"] = referer
        r = sess.get(url, headers=h, timeout=20, allow_redirects=True)
        r.raise_for_status()
        return r.content, r.headers.get("Content-Type", "")
    except requests.RequestException:
        return None, ""


def _fetch_curl(url, referer):
    """curl_cffi en imitant Chrome (empreinte TLS navigateur). Optionnel."""
    try:
        from curl_cffi import requests as cffi
    except ImportError:
        return None, ""
    headers = {"Accept": _ACCEPT, "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8"}
    if referer:
        headers["Referer"] = referer
    try:
        r = cffi.get(url, headers=headers, timeout=20, impersonate="chrome")
        if r.status_code != 200:
            return None, ""
        return r.content, r.headers.get("Content-Type", "")
    except Exception:
        return None, ""


def download(image_url, prefix, referer="https://www.lcsc.com/"):
    if not image_url:
        return None
    url = _safe_url(image_url)
    safe = prefix.replace("/", "_").replace(" ", "_").replace("\\", "_")
    media_dir = current_app.config["MEDIA_DIR"]
    os.makedirs(media_dir, exist_ok=True)

    # On essaie urllib puis requests, chacun avec/sans referer : empreintes
    # client différentes → couvre les protections anti-hotlink (Mouser/DigiKey)
    content, ctype = None, ""
    for fetch in (_fetch, _fetch_requests, _fetch_warmup, _fetch_curl):
        for ref in (referer, ""):
            content, ctype = fetch(url, ref)
            if _valid(content, ctype):
                break
        if _valid(content, ctype):
            break
    if not _valid(content, ctype):
        logger.warning("[images] %s — aucune image valide récupérée depuis %s", prefix, url)
        return None

    filename = f"{safe}{_ext(url, ctype)}"
    with open(os.path.join(media_dir, filename), "wb") as f:
        f.write(content)
    return filename


def save_upload(file_storage, prefix):
    """Enregistre une image fournie par l'utilisateur (upload manuel)."""
    if not file_storage or not file_storage.filename:
        return None
    content = file_storage.read()
    if not _valid(content, file_storage.mimetype or ""):
        return None
    safe = prefix.replace("/", "_").replace(" ", "_").replace("\\", "_")
    ext = os.path.splitext(file_storage.filename)[-1].lower()
    if ext not in _VALID_EXTS:
        ext = _ext(file_storage.filename, file_storage.mimetype or "")
    media_dir = current_app.config["MEDIA_DIR"]
    os.makedirs(media_dir, exist_ok=True)
    filename = f"{safe}{ext}"
    with open(os.path.join(media_dir, filename), "wb") as f:
        f.write(content)
    return filename
