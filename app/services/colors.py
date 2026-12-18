"""Couleurs de catégories pour les étiquettes / indicateurs.

Chaque catégorie reçoit une couleur **distincte et stable**, dérivée de son
chemin (hash → teinte HSL). L'utilisateur peut surcharger n'importe quelle
catégorie via le réglage `category_colors` (JSON {chemin: hex}).
"""
import colorsys
import hashlib
import json

from app.models import settings as settings_model

DEFAULT = "#6366f1"


def _palette():
    try:
        return json.loads(settings_model.get("category_colors", "{}") or "{}")
    except (ValueError, TypeError):
        return {}


def derived(category_path):
    """Couleur stable dérivée du chemin de catégorie (lisible sur fond blanc)."""
    if not category_path:
        return DEFAULT
    seed = category_path.strip().lower()
    h = int(hashlib.md5(seed.encode()).hexdigest(), 16)
    hue = (h % 360) / 360.0
    # saturation/luminosité modérées -> couleurs vives mais lisibles
    r, g, b = colorsys.hls_to_rgb(hue, 0.46, 0.62)
    return "#{:02x}{:02x}{:02x}".format(int(r * 255), int(g * 255), int(b * 255))


def category_color(category_path, default=None):
    if not category_path:
        return default or DEFAULT
    overrides = _palette()
    if category_path in overrides:
        return overrides[category_path]
    # compat : surcharge par un niveau du chemin
    for part in reversed([p.strip() for p in category_path.split("/")]):
        if overrides.get(part):
            return overrides[part]
    return derived(category_path)


def row_color(row):
    """Filtre Jinja : couleur d'une ligne composant (via category_path)."""
    try:
        cat = row["category_path"]
    except (KeyError, IndexError, TypeError):
        cat = None
    return category_color(cat)
