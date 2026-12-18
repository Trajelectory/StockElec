"""Vignette PNG (1re page) pour les PDF joints à un projet (schémas…).

Rendu via pdf2image (poppler, `pdftoppm`) et mis en cache sur disque à côté
des fichiers du projet — regénéré uniquement si absent ou plus vieux que
le PDF source.
"""
import logging
import os

from pdf2image import convert_from_path

from app.models import settings as settings_model

logger = logging.getLogger(__name__)

_WIDTH = 640  # px, suffisant pour une carte de la galerie


def thumb_path(pdf_path, thumbs_dir, file_id):
    os.makedirs(thumbs_dir, exist_ok=True)
    return os.path.join(thumbs_dir, f"{file_id}.png")


def ensure_thumb(pdf_path, thumbs_dir, file_id):
    """Renvoie le chemin de la vignette, en la générant si besoin. None si échec."""
    dest = thumb_path(pdf_path, thumbs_dir, file_id)
    if os.path.exists(dest) and os.path.getmtime(dest) >= os.path.getmtime(pdf_path):
        return dest
    poppler_path = settings_model.get("poppler_path", "").strip() or None
    try:
        pages = convert_from_path(pdf_path, dpi=110, first_page=1, last_page=1,
                                  size=(_WIDTH, None), poppler_path=poppler_path)
    except Exception as e:
        logger.warning("[pdf_thumb] Échec de génération pour %s : %s — "
                       "poppler-utils (pdftoppm) est-il installé et son chemin renseigné "
                       "dans Réglages si besoin (Windows) ?", pdf_path, e)
        return None
    if not pages:
        return None
    pages[0].save(dest, "PNG")
    return dest
