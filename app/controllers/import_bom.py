"""Import de BOM CSV vers le stock : analyse, aperçu des pièces chez le fournisseur,
création des fiches manquantes et réapprovisionnement de celles qui existent."""
from flask import Blueprint, render_template, request, jsonify, url_for, flash

from app.icons import category_icon
from app.models import component as comp_model
from app.services import bom as bom_service
from app.services import lcsc_lookup, stock_add
from app.services.lookup import resolve
from app.services.suppliers import lcsc, registry
from app.services.suppliers.base import empty

bp = Blueprint("import_bom", __name__)

_preview_cache = {}            # (source, part) → aperçu


def _icon(cat, text):
    return url_for("static", filename=f"img/categories/{category_icon(cat, text)}.png")


def _stock_row(g):
    c = g["component"]
    loc = comp_model.locations_for([c["id"]]).get(c["id"])
    return {
        "part": g["part"], "source": g["source"], "refs": g["refs"], "qty": g["qty"],
        "component_id": c["id"], "url": url_for("stock.detail", component_id=c["id"]),
        "name": c["mpn"] or c["description"] or g["part"],
        "sub": " · ".join(x for x in (c["description"] if c["mpn"] else "", c["package"], c["lcsc_part_number"]) if x),
        "stock": c["quantity"] or 0, "loc": loc["label"] if loc else "",
        "image": f"/media/{c['image_path'].split('/')[-1]}" if c["image_path"] else None,
        "icon": _icon(c["category_path"], c["description"]),
    }


@bp.route("/import")
def index():
    return render_template("import/bom.html")


@bp.route("/import/analyze", methods=["POST"])
def analyze():
    file = request.files.get("file")
    if not file or not file.filename:
        return jsonify({"ok": False, "error": "Aucun fichier reçu."})
    try:
        rows = bom_service.parse_csv(file.read())
    except Exception:  # noqa: BLE001 — tout fichier illisible donne le même message
        return jsonify({"ok": False, "error": "Fichier illisible : vérifie que c'est bien un CSV."})
    g = bom_service.group_for_import(rows)
    if g is None:
        return jsonify({"ok": False, "error": f"Aucune colonne de référence ({', '.join(s.name for s in registry.SUPPLIERS)}) dans ce fichier."})
    return jsonify({
        "ok": True, "filename": file.filename, "lines": g["lines"], "columns": list(g["columns"].values()),
        "new": [{**x, "icon": _icon(None, x["value"])} for x in g["new"]],
        "stock": [_stock_row(x) for x in g["stock"]],
        "no_ref": [{**x, "icon": _icon(None, x["value"])} for x in g["no_ref"]],
    })


@bp.route("/import/preview")
def preview():
    """Fiche courte d'une pièce chez son fournisseur, pour la montrer avant de l'ajouter."""
    part = (request.args.get("part") or "").strip()
    source = request.args.get("source") or "lcsc"
    key = (source, part.upper())
    if key in _preview_cache:
        return jsonify(_preview_cache[key])
    out = {"ok": False}
    if source == "lcsc" and lcsc.matches(part):
        try:
            rows = lcsc.search(part)
        except lcsc.SearchError:
            rows = None
        if rows:
            out = {"ok": True, **rows[0]}
    elif part:
        data, _ = resolve(part)
        if data:
            out = {"ok": True, "mpn": data.get("mpn") or "", "manufacturer": data.get("manufacturer") or "",
                   "description": data.get("description") or "", "package": data.get("package") or "",
                   "price": data.get("unit_price"), "currency": "", "stock": None,
                   "datasheet_url": data.get("datasheet_url") or "", "product_url": data.get("product_url") or "",
                   "image_url": data.get("image_url") or ""}
    if out["ok"]:
        out["component_id"] = (comp_model.get_by_lcsc(out.get("lcsc")) or {"id": None})["id"] if out.get("lcsc") else None
        _preview_cache[key] = out
    return jsonify(out)


@bp.route("/import/lcsc")
def lcsc_search():
    q = (request.args.get("q") or "").strip()
    try:
        return jsonify({"ok": True, "q": q, "rows": lcsc_lookup.search_marked(q)})
    except lcsc.SearchError as e:
        return jsonify({"ok": False, "q": q, "rows": [], "error": f"LCSC ne répond pas ({e})."})


@bp.route("/import/add", methods=["POST"])
def add():
    data = request.get_json(silent=True) or {}
    added = restocked = 0
    kicad_refs, kicad_missing = [], False

    for it in data.get("new") or []:
        part = (it.get("part") or "").strip()
        qty = max(0, int(it.get("qty") or 0))
        if not part:
            continue
        info, error = resolve(part)
        if error or not info:            # fournisseur injoignable : fiche minimale, rien n'est perdu
            info = empty()
            sup = registry.get(it.get("source")) or registry.get("lcsc")
            info.update({"description": it.get("value") or part, "source": sup.key, sup.field: part})
        _, created = stock_add.add_or_restock(info, quantity=qty)
        added += created
        restocked += not created
        if data.get("kicad") and lcsc.matches(part):
            kicad_refs.append(part.upper())

    for it in data.get("restock") or []:
        qty = max(0, int(it.get("qty") or 0))
        if qty and comp_model.get(it.get("component_id") or 0):
            comp_model.add_stock(it["component_id"], qty, "Import de BOM")
            restocked += 1

    queued = 0
    for ref in kicad_refs:
        state = lcsc_lookup.kicad_generate(ref)
        queued += state == "queued"
        kicad_missing |= state == "unavailable"

    parts = [f"{added} fiche(s) créée(s)" if added else "", f"{restocked} réapprovisionnement(s)" if restocked else "",
             f"{queued} pièce(s) en génération KiCad" if queued else ""]
    msg = "Import terminé : " + (", ".join(p for p in parts if p) or "rien à faire") + "."
    if kicad_missing:
        msg += " JLC2KiCadLib n'est pas installé : pas de génération KiCad."
    flash(msg, "success" if (added or restocked) else "warning")
    return jsonify({"ok": True, "redirect": url_for("stock.index")})
