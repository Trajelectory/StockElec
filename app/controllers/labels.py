"""Étiquettes : bibliothèque de modèles, éditeur, impression en série.

Le rendu est fait côté navigateur (static/js/labels/render.js) pour que
l'éditeur, les vignettes et l'impression affichent exactement la même chose.
Le serveur fournit les modèles et les données des composants (comp_data).
"""
from collections import Counter

from flask import Blueprint, render_template, request, abort, jsonify, redirect, url_for

from app.database import get_db
from app.models.storage import LABEL_SQL
from app.models import component as comp_model
from app.models import label_model
from app.models import settings as settings_model
from app.models import storage as storage_model
from app.services import colors
from app.services.qr_generator import qr_svg_data_url
from app.services.suppliers import registry

bp = Blueprint("labels", __name__)

_COMP_SQL = ("SELECT comp.*, cat.full_path AS category_path FROM components comp "
             "LEFT JOIN categories cat ON cat.id = comp.category_id")


# ── Données des composants ───────────────────────────────────────────

def _placements(ids=None):
    """{component_id: {"location": "ALX-C17", "size": "2x1", "tray_id": 3}}."""
    sql = (f"SELECT c.component_id AS cid, c.width, c.height, t.id AS tray_id, {LABEL_SQL} AS label "
           "FROM cells c JOIN trays t ON t.id = c.tray_id JOIN storages s ON s.id = t.storage_id "
           "WHERE c.component_id IS NOT NULL")
    args = []
    if ids is not None:
        if not ids:
            return {}
        sql += f" AND c.component_id IN ({','.join('?' * len(ids))})"
        args = list(ids)
    return {r["cid"]: {"location": r["label"], "size": f"{r['width']}x{r['height']}",
                       "tray_id": r["tray_id"]}
            for r in get_db().execute(sql, args)}


def comp_data(row, place=None, with_qr=True):
    """Données d'un composant pour le rendu des étiquettes."""
    base = settings_model.get("base_url", "").strip().rstrip("/")
    place = place or {}
    data = {
        "id": row["id"],
        "description": row["description"] or "",
        "description_long": row["description_long"] or "",
        "manufacture_part_number": row["mpn"] or "",
        "manufacturer": row["manufacturer"] or "",
        **{f: row[f] or "" for f in registry.FIELDS},          # réf. LCSC, Mouser, DigiKey, TME…
        "package": row["package"] or "",
        "category": row["category_path"] or "",
        "quantity": row["quantity"] or 0,
        "min_stock": row["min_stock"] or 0,
        "unit_price": float(row["unit_price"] or 0),
        "notes": row["notes"] or "",
        "location": place.get("location", ""),
        "size": place.get("size", ""),
        "image_url": f"/media/{row['image_path'].split('/')[-1]}" if row["image_path"] else "",
        "category_color": colors.category_color(row["category_path"]),
    }
    if with_qr:
        target = f"{base}/component/{row['id']}" if base else (row["lcsc_part_number"] or str(row["id"]))
        data["qr_url"] = qr_svg_data_url(target)
    return data


def _components(ids, with_qr=True):
    """comp_data pour une liste d'ids, dans l'ordre demandé."""
    if not ids:
        return []
    rows = {r["id"]: r for r in get_db().execute(
        f"{_COMP_SQL} WHERE comp.id IN ({','.join('?' * len(ids))})", list(ids))}
    places = _placements(ids)
    return [comp_data(rows[i], places.get(i), with_qr) for i in ids if i in rows]


# ── Données des tiroirs (étiquettes de façade) ─────────────────────

def _contenu(tray_id, n_max=2):
    """« Résistances · Condensateurs · +3 » : catégories (dernier niveau) les plus présentes dans le tiroir."""
    rows = get_db().execute(
        """SELECT cat.full_path AS path, COUNT(*) AS n FROM cells c JOIN components comp ON comp.id = c.component_id
           LEFT JOIN categories cat ON cat.id = comp.category_id WHERE c.tray_id = ? GROUP BY cat.full_path
           ORDER BY n DESC""", (tray_id,)).fetchall()
    noms = [(r["path"] or "Sans catégorie").split(" / ")[-1] for r in rows]
    if not noms:
        return ""
    return " · ".join(noms[:n_max]) + (f" · +{len(noms) - n_max}" if len(noms) > n_max else "")


def tray_data(storage, tray, rang, total, with_qr=True):
    """Champs d'une étiquette de façade (clés « tray_* » et « storage_* » de render.js)."""
    base = settings_model.get("base_url", "").strip().rstrip("/")
    prefix = storage["prefix"] or ""
    loc = f"{prefix}-{tray['code']}" if prefix else tray["code"]
    contenu = _contenu(tray["id"])
    titre = tray["name"] or contenu or f"Tiroir {tray['code']}"
    grille = f"{tray['cols']} × {tray['rows']}"
    data = {
        "id": f"t{tray['id']}", "tray_id": tray["id"],
        "tray_code": tray["code"], "tray_location": loc, "tray_title": titre, "tray_name": tray["name"] or "",
        "tray_contents": contenu, "tray_rank": f"{rang} sur {total}", "tray_rank_label": f"Tiroir {rang} / {total}",
        "tray_grid": grille, "tray_info": f"Tiroir {rang} sur {total} · {grille} cases",
        "storage_name": storage["name"], "storage_code": prefix,
        "storage_label": f"{storage['name']} · {prefix}" if prefix else storage["name"],
        "storage_rank": f"{storage['name']} · tiroir {rang} sur {total}",
        # pour la liste de la page d'impression
        "description": titre, "lcsc_part_number": loc, "package": storage["name"], "category_color": "#c8102e",
    }
    if with_qr:
        target = f"{base}{url_for('rangement.index', storage=storage['id'], tray=tray['code'])}" if base else loc
        data["qr_url"] = qr_svg_data_url(target)
    return data


def _trays_of(storage_id=None, tray_id=None, with_qr=True):
    out = []
    for s in storage_model.storages():
        if storage_id is not None and str(s["id"]) != str(storage_id):
            continue
        ts = storage_model.trays(s["id"])
        for k, t in enumerate(ts, 1):
            if tray_id is None or t["id"] == tray_id:
                out.append(tray_data(s, t, k, len(ts), with_qr))
    return out


def _avec_tiroir(comps):
    """Exemples de l'éditeur : chaque composant porte aussi les champs de son tiroir (aperçu des façades)."""
    tiroirs = {t["tray_id"]: t for t in _trays_of(with_qr=False)}
    defaut = next(iter(tiroirs.values()), {
        "tray_code": "A3", "tray_location": "CL-A3", "tray_title": "Résistances 0603", "tray_contents": "Résistances · Condensateurs",
        "tray_rank": "3 sur 5", "tray_rank_label": "Tiroir 3 / 5", "tray_grid": "20 × 10", "tray_info": "Tiroir 3 sur 5 · 20 × 10 cases",
        "storage_name": "Classeur", "storage_code": "CL", "storage_label": "Classeur · CL", "storage_rank": "Classeur · tiroir 3 sur 5"})
    places = _placements([c["id"] for c in comps])
    champs = ("tray_code", "tray_location", "tray_title", "tray_contents", "tray_rank", "tray_rank_label", "tray_grid",
              "tray_info", "storage_name", "storage_code", "storage_label", "storage_rank")
    for c in comps:
        t = tiroirs.get(places.get(c["id"], {}).get("tray_id")) or defaut
        c.update({k: t.get(k, "") for k in champs})
    return comps


def _ids_arg(raw):
    return [int(x) for x in (raw or "").split(",") if x.strip().isdigit()]


def _tray_component_ids(tray_id):
    return [r[0] for r in get_db().execute(
        "SELECT component_id FROM cells WHERE tray_id = ? AND component_id IS NOT NULL ORDER BY idx", (tray_id,))]


def _trays():
    """Tous les plateaux, pour le choix « imprimer un plateau »."""
    out = []
    for s in storage_model.storages():
        for t in storage_model.trays(s["id"]):
            n = get_db().execute("SELECT COUNT(*) FROM cells WHERE tray_id = ? AND component_id IS NOT NULL",
                                 (t["id"],)).fetchone()[0]
            out.append({"id": t["id"], "label": f"{s['name']} · {t['code']} — {t['name'] or 'Plateau'}", "count": n})
    return out


def _model_or_404(model_id):
    model = label_model.get(model_id)
    if model is None:
        abort(404)
    return model


def _sample_components(n=24):
    return [r["id"] for r in comp_model.samples_for_preview(n)]


# ── Bibliothèque ─────────────────────────────────────────────────────

@bp.route("/labels")
def index():
    label_model.ensure_faces_once()
    models = label_model.all_models()
    sample = _avec_tiroir(_components(_sample_components(1)))
    return render_template(
        "labels/index.html", models=models, defaults=label_model.get_defaults(),
        usages=label_model.USAGES, sample=sample[0] if sample else None,
        never_printed=len(label_model.never_printed_ids()),
    )


@bp.route("/labels/models", methods=["POST"])
def create_model():
    data = request.get_json(silent=True) or {}
    layout = data.get("layout")
    if not isinstance(layout, dict) or "blocks" not in layout:
        try:
            w = max(5.0, min(300.0, float(data.get("w") or 50)))
            h = max(5.0, min(300.0, float(data.get("h") or 30)))
        except (TypeError, ValueError):
            return jsonify({"ok": False, "error": "Format invalide"}), 400
        layout = {"canvas": {"w": w, "h": h, "bg": "#ffffff"}, "blocks": []}
    model_id = label_model.create(data.get("name") or "Nouveau modèle", layout)
    return jsonify({"ok": True, "id": model_id, "url": url_for("labels.edit", model_id=model_id)})


@bp.route("/labels/models/<int:model_id>", methods=["POST"])
def save_model(model_id):
    _model_or_404(model_id)
    data = request.get_json(silent=True) or {}
    layout = data.get("layout")
    if layout is not None and (not isinstance(layout, dict) or not isinstance(layout.get("blocks"), list)):
        return jsonify({"ok": False, "error": "Étiquette invalide"}), 400
    label_model.update(model_id, name=data.get("name"), layout=layout)
    return jsonify({"ok": True})


@bp.route("/labels/models/<int:model_id>/duplicate", methods=["POST"])
def duplicate_model(model_id):
    _model_or_404(model_id)
    new_id = label_model.duplicate(model_id)
    return jsonify({"ok": True, "id": new_id, "url": url_for("labels.edit", model_id=new_id)})


@bp.route("/labels/models/<int:model_id>/delete", methods=["POST"])
def delete_model(model_id):
    _model_or_404(model_id)
    if len(label_model.all_models()) <= 1:
        return jsonify({"ok": False, "error": "Il faut garder au moins un modèle."}), 400
    label_model.delete(model_id)
    return jsonify({"ok": True})


@bp.route("/labels/defaults", methods=["POST"])
def save_defaults():
    label_model.set_defaults(request.get_json(silent=True) or {})
    return jsonify({"ok": True, "defaults": label_model.get_defaults()})


# ── Éditeur ──────────────────────────────────────────────────────────

def _family(model):
    """Modèles de la même famille (une étiquette déclinée en plusieurs largeurs), dans l'ordre des largeurs.
    Familles connues : les faces avant (ruban 29 / bande 12), ou layout.family identique."""
    for key, ids in label_model.face_models().items():
        ordered = [int(ids[n]) for n in sorted(ids, key=int)]
        if model["id"] in ordered:
            members = [label_model.get(i) for i in ordered]
            return f"Face avant · {'ruban 29' if key == '29' else 'bande 12'}", [m for m in members if m]
    fam = (model["layout"] or {}).get("family")
    if fam:
        members = [m for m in label_model.all_models() if (m["layout"] or {}).get("family") == fam]
        members.sort(key=lambda m: (m["layout"].get("canvas") or {}).get("w", 0))
        return fam, members
    return None, [model]


@bp.route("/labels/<int:model_id>/edit")
def edit(model_id):
    model = _model_or_404(model_id)
    family_name, family = _family(model)
    fam_ids = {m["id"] for m in family}
    others = [{"id": m["id"], "name": m["name"], "layout": m["layout"]}
              for m in label_model.all_models() if m["id"] not in fam_ids]
    return render_template("labels/editor.html", model=model, others=others,
                           family=[{"id": m["id"], "name": m["name"], "layout": m["layout"]} for m in family],
                           family_name=family_name, trays=_trays(),
                           samples=_avec_tiroir(_components(_sample_components())))


@bp.route("/labels/editor")
def legacy_editor():
    """Ancienne adresse de l'éditeur (navigation, réglages) → modèle par défaut."""
    return redirect(url_for("labels.edit", model_id=label_model.default_for("1x1")))


# ── Impression ───────────────────────────────────────────────────────

@bp.route("/labels/print")
def print_page():
    ids = _ids_arg(request.args.get("ids"))
    tray = request.args.get("tray", type=int)
    source = request.args.get("source") or ("tray" if tray else ("ids" if ids else "new"))

    storage = request.args.get("storage")
    if source == "facades":
        storage = storage or (storage_model.storages()[0]["id"] if storage_model.storages() else None)
    raw_model = request.args.get("model", "")
    auto_model = None
    if raw_model.startswith("faces"):                     # « face avant selon la largeur » : modèles créés au besoin
        key = raw_model[5:] or "29"
        if key in label_model.FACE_SETS and key in label_model.face_models(create=True):
            auto_model = f"auto:{key}"
    model_id = request.args.get("model", type=int)
    if not label_model.get(model_id or 0) and source == "facades":
        model_id = label_model.default_for("facade")
    if not label_model.get(model_id or 0):
        # Modèle par défaut selon la taille des bacs concernés
        pick = ids or (_tray_component_ids(tray) if tray else [])
        sizes = [p["size"] for p in _placements(pick).values()] if pick else []
        usage = label_model.usage_for_size(Counter(sizes).most_common(1)[0][0]) if sizes \
            else ("none" if pick else "1x1")
        model_id = label_model.default_for(usage)

    models = [{"id": m["id"], "name": m["name"], "layout": m["layout"]} for m in label_model.all_models()]
    return render_template("labels/print.html", models=models, model_id=model_id, source=source,
                           ids=ids, tray=tray, trays=_trays(), storage=storage,
                           facade_model=label_model.get_defaults().get("facade"),
                           auto_model=auto_model, face_models=label_model.face_models(),
                           storages=[{"id": s["id"], "label": s["name"] + (f" ({s['prefix']})" if s["prefix"] else "")}
                                     for s in storage_model.storages()])


@bp.route("/labels/api/components")
def api_components():
    """Composants complets (avec QR) : ?ids=1,2 | ?tray=3 | ?source=new."""
    if request.args.get("tray", type=int):
        ids = _tray_component_ids(request.args.get("tray", type=int))
    elif request.args.get("source") == "new":
        ids = label_model.never_printed_ids()
    else:
        ids = _ids_arg(request.args.get("ids"))
    return jsonify(_components(ids[:500]))


@bp.route("/labels/api/trays")
def api_trays():
    """Étiquettes de façade : ?storage=<id> (tous ses tiroirs) | ?tray=<id> (un seul)."""
    return jsonify(_trays_of(request.args.get("storage"), request.args.get("tray", type=int)))


@bp.route("/labels/api/stock")
def api_stock():
    """Tous les composants, sans QR : vérification des débordements et recherche."""
    places = _placements()
    rows = get_db().execute(f"{_COMP_SQL} ORDER BY comp.id").fetchall()
    return jsonify([comp_data(r, places.get(r["id"]), with_qr=False) for r in rows])


@bp.route("/labels/printed", methods=["POST"])
def mark_printed():
    ids = [int(i) for i in (request.get_json(silent=True) or {}).get("ids", []) if str(i).isdigit()]
    label_model.mark_printed(ids)
    return jsonify({"ok": True, "count": len(ids)})


# Anciennes adresses d'impression → nouvelle page
@bp.route("/labels/print/<int:component_id>")
def print_one(component_id):
    return redirect(url_for("labels.print_page", ids=component_id))


@bp.route("/labels/sheet")
def sheet():
    return redirect(url_for("labels.print_page", ids=request.args.get("ids", "")))
