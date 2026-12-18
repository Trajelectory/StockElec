"""Recherche LCSC et génération KiCad partagées entre le copilote et l'import de BOM."""
import time

from flask import current_app

from app.models import component as comp_model
from app.models import settings as settings_model
from app.services import kicad
from app.services.suppliers import lcsc

_cache = {}                      # mots-clés → (horodatage, lignes)
_TTL = 600


def search_marked(q, limit=6):
    """Lignes de recherche LCSC (voir lcsc.search), chacune avec component_id si la pièce
    est déjà dans le stock. Résultats gardés 10 min. lcsc.SearchError si LCSC ne répond pas."""
    q = (q or "").strip()
    if not q:
        return []
    hit = _cache.get(q.lower())
    if hit and time.time() - hit[0] < _TTL:
        rows = hit[1]
    else:
        rows = lcsc.search(q, limit=max(limit, 6))
        _cache[q.lower()] = (time.time(), rows)
    out = []
    for r in rows[:limit]:
        mine = comp_model.get_by_lcsc(r["lcsc"])
        out.append({**r, "component_id": mine["id"] if mine else None})
    return out


def kicad_dir():
    return kicad.resolve_dir(current_app.config["INSTANCE_DIR"])


def kicad_prefix():
    return settings_model.get("kicad_prefix", "StockElec_").strip()


def kicad_generate(ref):
    """Lance la génération symbole / empreinte / 3D d'une réf. LCSC si besoin.
    Renvoie "done" (déjà dans la librairie), "queued" ou "unavailable" (JLC2KiCadLib absent)."""
    if kicad.library_entry(ref, kicad_dir(), kicad_prefix()):
        return "done"
    if not kicad.check_jlc2kicadlib()[0]:
        return "unavailable"
    kicad.enqueue(ref, kicad_dir(), kicad_prefix())
    return "queued"
