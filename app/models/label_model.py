"""Modèles d'étiquettes, modèle par défaut selon l'usage, suivi des impressions.

Un modèle = un nom + un layout au schéma du moteur d'étiquettes :
{canvas: {w, h, bg}, blocks: [{id, type, x, y, w, h, ...}]} (unités : mm).
Les anciens réglages (`lbl_editor_layout`, `lbl_named_layouts`) sont importés
une seule fois, au premier accès, quand la table est vide.
"""
import json
import os

from app.database import get_db
from app.models import settings as settings_model

# Usages pour lesquels on peut choisir un modèle par défaut (clé → libellé).
USAGES = {
    "1x1": "Bac 1×1",
    "2x1": "Bac 2×1",
    "3x1": "Bac 3×1",
    "big": "Grand bac (2×2 et plus)",
    "none": "Composant non rangé",
    "facade": "Façade de tiroir",
}
# Usages qui n'impriment pas un composant : pas de repli sur le modèle d'un bac.
USAGES_TIROIR = {"facade"}

_LABELS_JS = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static", "js", "labels")
_FACADES = os.path.join(_LABELS_JS, "facades.json")
_FACES = os.path.join(_LABELS_JS, "faces.json")


def _json_templates(path):
    try:
        with open(path, encoding="utf-8") as f:
            return {k: v for k, v in json.load(f).items() if not k.startswith("_")}
    except (OSError, ValueError):
        return {}


def facade_templates():
    """Modèles intégrés de façade (facades.json, partagé avec l'éditeur)."""
    return _json_templates(_FACADES)


def face_templates():
    """Modèles intégrés « face avant de bac » (faces.json, partagé avec l'éditeur)."""
    return _json_templates(_FACES)


DEFAULT_LAYOUT = {
    "canvas": {"w": 50, "h": 30, "bg": "#ffffff"},
    "blocks": [
        {"id": "bar", "type": "rect", "name": "Barre catégorie", "x": 1, "y": 1, "w": 2, "h": 28,
         "bg": "category_color", "border_radius": 1},
        {"id": "name", "type": "text", "name": "Nom", "x": 4, "y": 2, "w": 30, "h": 9.5,
         "field": "description", "font_size": 2.8, "font_weight": "700", "color": "#111111",
         "line_clamp": 3, "line_height": 1.18, "fit": True, "min_size": 1.8},
        {"id": "ref", "type": "text", "name": "Réf. LCSC", "x": 4, "y": 12, "w": 30, "h": 3.6,
         "field": "lcsc_part_number", "font_size": 2.6, "font_weight": "500", "color": "#333333",
         "font_family": "mono", "line_clamp": 1},
        {"id": "pkg", "type": "text", "name": "Boîtier", "x": 4, "y": 16, "w": 30, "h": 3.4,
         "field": "package", "font_size": 2.2, "color": "#666666", "line_clamp": 1},
        {"id": "loc", "type": "badge", "name": "Emplacement", "x": 4, "y": 22.5, "w": 16, "h": 5,
         "field": "location", "bg": "category_color", "color": "#ffffff", "font_size": 2.2,
         "font_weight": "700", "border_radius": 1},
        {"id": "qr", "type": "qr", "name": "QR fiche", "x": 35, "y": 3, "w": 12, "h": 12},
    ],
}


def _row(r):
    if r is None:
        return None
    try:
        layout = json.loads(r["layout"])
    except (ValueError, TypeError):
        layout = DEFAULT_LAYOUT
    return {"id": r["id"], "name": r["name"], "layout": layout,
            "created_at": r["created_at"], "updated_at": r["updated_at"]}


def _import_legacy(db):
    """Reprend les étiquettes de l'ancien éditeur (une seule fois)."""
    seeds = []
    raw = settings_model.get("lbl_editor_layout", "")
    try:
        legacy = json.loads(raw) if raw else None
    except (ValueError, TypeError):
        legacy = None
    seeds.append(("Tiroir standard", legacy if legacy and legacy.get("blocks") else DEFAULT_LAYOUT))
    try:
        named = json.loads(settings_model.get("lbl_named_layouts", "{}") or "{}")
    except (ValueError, TypeError):
        named = {}
    for name, layout in sorted(named.items()):
        if isinstance(layout, dict) and layout.get("blocks") is not None:
            seeds.append((name, layout))
    for name, layout in seeds:
        db.execute("INSERT INTO label_models(name, layout) VALUES(?, ?)", (name, json.dumps(layout)))
    db.commit()


def all_models():
    db = get_db()
    if db.execute("SELECT 1 FROM label_models LIMIT 1").fetchone() is None:
        _import_legacy(db)
    return [_row(r) for r in db.execute("SELECT * FROM label_models ORDER BY updated_at DESC, id DESC")]


def get(model_id):
    all_models()  # garantit l'import initial
    return _row(get_db().execute("SELECT * FROM label_models WHERE id = ?", (model_id,)).fetchone())


def create(name, layout):
    db = get_db()
    cur = db.execute("INSERT INTO label_models(name, layout) VALUES(?, ?)",
                     ((name or "Nouveau modèle").strip()[:80], json.dumps(layout)))
    db.commit()
    return cur.lastrowid


def update(model_id, name=None, layout=None):
    sets, args = ["updated_at = datetime('now')"], []
    if name is not None:
        sets.append("name = ?")
        args.append(name.strip()[:80] or "Sans nom")
    if layout is not None:
        sets.append("layout = ?")
        args.append(json.dumps(layout))
    db = get_db()
    db.execute(f"UPDATE label_models SET {', '.join(sets)} WHERE id = ?", (*args, model_id))
    db.commit()


def duplicate(model_id):
    m = get(model_id)
    return create(f"{m['name']} (copie)", m["layout"]) if m else None


def delete(model_id):
    db = get_db()
    db.execute("DELETE FROM label_models WHERE id = ?", (model_id,))
    db.commit()
    defaults = get_defaults()
    set_defaults({k: v for k, v in defaults.items() if v != model_id})


# ── Modèle par défaut selon l'usage ──────────────────────────────────

def get_defaults():
    try:
        data = json.loads(settings_model.get("lbl_defaults", "{}") or "{}")
    except (ValueError, TypeError):
        data = {}
    return {k: int(v) for k, v in data.items() if k in USAGES and str(v).isdigit()}


def set_defaults(mapping):
    clean = {k: int(v) for k, v in (mapping or {}).items() if k in USAGES and str(v).isdigit()}
    settings_model.set("lbl_defaults", json.dumps(clean))


def usage_for_size(size):
    """Clé d'usage pour une taille de bac « LxH » (None = non rangé)."""
    if not size:
        return "none"
    try:
        w, h = (int(x) for x in size.split("x"))
    except ValueError:
        return "1x1"
    if w > 1 and h > 1:
        return "big"
    return {1: "1x1", 2: "2x1", 3: "3x1"}.get(max(w, h), "3x1")


def default_for(usage):
    """Modèle à utiliser pour un usage, avec repli sur le bac 1×1 puis le plus ancien.
    Façade de tiroir : sans modèle choisi, on crée « Façade · code en grand » depuis facades.json."""
    models = all_models()
    ids = {m["id"] for m in models}
    defaults = get_defaults()
    if usage in USAGES_TIROIR:
        if defaults.get(usage) in ids:
            return defaults[usage]
        return _creer_facade_par_defaut(usage)
    for key in (usage, "1x1"):
        if defaults.get(key) in ids:
            return defaults[key]
    return min(ids) if ids else None  # repli : le plus ancien modèle


def _creer_facade_par_defaut(usage):
    tpl = facade_templates().get("facade_code")
    if not tpl:
        return None
    model_id = create(tpl["label"], {"canvas": tpl["canvas"], "blocks": tpl["blocks"]})
    set_defaults({**get_defaults(), usage: model_id})
    return model_id


# ── Étiquettes de face avant : un modèle par largeur de bac ──────────

FACE_SETS = {"29": "", "12": "_fine"}       # hauteur du ruban → suffixe dans faces.json
FACE_LARGEURS = (1, 2, 3, 4)               # au-delà de 4 cases : le modèle 4 cases


def face_models(create=False):
    """{"29": {"1": id, …, "4": id}, "12": {…}} pour les jeux complets.
    create=True : crée depuis faces.json les modèles manquants (premier usage, ou modèle supprimé)."""
    try:
        saved = json.loads(settings_model.get("lbl_faces", "{}") or "{}")
    except (ValueError, TypeError):
        saved = {}
    ids = {m["id"] for m in all_models()}
    tpl = face_templates() if create else {}
    out, changed = {}, False
    for key, suffix in FACE_SETS.items():
        cur = {str(n): (saved.get(key) or {}).get(str(n)) for n in FACE_LARGEURS}
        if create:
            for n in FACE_LARGEURS:
                t = tpl.get(f"face_{n}{suffix}")
                if cur[str(n)] not in ids and t:
                    cur[str(n)] = create_model_from(t)
                    changed = True
        if all(v in ids or (create and v) for v in cur.values()):
            out[key] = cur
    if changed:
        settings_model.set("lbl_faces", json.dumps({**saved, **out}))
    return out


def ensure_faces_once():
    """Crée les modèles de face avant la première fois qu'on ouvre la bibliothèque, puis plus jamais
    (un modèle supprimé volontairement ne revient que si on relance l'impression automatique)."""
    if settings_model.get("lbl_faces", "") in ("", None):
        face_models(create=True)


def create_model_from(tpl):
    return create(tpl["label"], {"canvas": tpl["canvas"], "blocks": tpl["blocks"]})


# ── Suivi des impressions ────────────────────────────────────────────

def mark_printed(component_ids):
    db = get_db()
    db.executemany("INSERT INTO label_prints(component_id) VALUES(?) "
                   "ON CONFLICT(component_id) DO UPDATE SET printed_at = datetime('now')",
                   [(i,) for i in component_ids])
    db.commit()


def never_printed_ids():
    return [r[0] for r in get_db().execute(
        "SELECT c.id FROM components c LEFT JOIN label_prints p ON p.component_id = c.id "
        "WHERE p.component_id IS NULL ORDER BY c.id")]
