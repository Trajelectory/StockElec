"""Ajout d'un composant : une référence (LCSC, Mouser, DigiKey, TME, MPN ou QR code
d'un sachet LCSC) remplit la fiche, StockElec signale ce qui est déjà en stock
et propose une case libre pour le ranger.

  GET  /add             page d'ajout
  POST /add/lookup      résout la référence → données + doublons + case proposée (JSON)
  GET  /add/cad         disponibilité KiCad / EasyEDA d'une réf. LCSC (JSON)
  GET  /add/place       case proposée pour une catégorie (JSON)
  GET  /add/tray/<id>   grille d'un plateau, pour choisir une autre case (JSON)
  POST /add/save        crée ou réapprovisionne, range, file la génération KiCad
"""
import json
import re

from flask import (Blueprint, render_template, request, redirect, url_for, flash, jsonify,
                   current_app, abort)

from app.services.lookup import resolve
from app.services import crossref, easyeda, images, kicad, placement, stock_add
from app.services import enrich as enrich_svc
from app.models import component as comp_model
from app.models import category as cat_model
from app.models import settings as settings_model
from app.models import storage as storage_model
from app.services.suppliers import registry

bp = Blueprint("enrichment", __name__)

# Champs normalisés transportés entre la recherche et l'enregistrement
_FIELDS = ("source", *registry.FIELDS, "mpn", "manufacturer", "package", "description", "description_long", "category_id",
           "category_path", "parent_category_id", "parent_category_name",
           "datasheet_url", "product_url", "image_url", "notes")

# QR code d'un sachet LCSC : {pbn:…,on:…,pc:C25744,pm:…,qty:100,…}
_QR_REF = re.compile(r"\bpc:(C\d+)", re.I)
_QR_QTY = re.compile(r"\bqty:(\d+)", re.I)
_PASSIVE = re.compile(r"resistor|capacitor|inductor|ferrite|résistance|condensateur", re.I)


@bp.route("/add")
def add():
    return render_template("enrichment/add.html", cat_tree=cat_model.tree(), recent=comp_model.recent(6),
                           trays=placement.trays_summary(),
                           kicad_ready=kicad.check_jlc2kicadlib()[0])


@bp.route("/add/lookup", methods=["POST"])
def lookup_json():
    raw = (request.form.get("ref") or "").strip()
    qr_qty = None
    m = _QR_REF.search(raw)
    if m:                                   # douchette sur un sachet LCSC
        q = _QR_QTY.search(raw)
        qr_qty = int(q.group(1)) if q else None
        raw = m.group(1).upper()
    data, error = resolve(raw)
    if error:
        return jsonify({"ok": False, "error": error, "ref": raw})
    crossref.fill(data)  # réf. des fournisseurs à clé retrouvées d'après le MPN
    existing = stock_add.existing_for(data)
    return jsonify({
        "ok": True, "ref": raw, "data": data, "qr_qty": qr_qty, "existing": existing,
        "similar": [] if existing else stock_add.similar_for(data),
        "passive": bool(_PASSIVE.search(data.get("category_path") or "")),
        "place": None if existing and existing["loc"] else
        _place(placement.suggest(data.get("category_id"), data.get("category_path"))),
    })


def _place(sug):
    if not sug:
        return None
    grid = storage_model.tray_grid(sug["tray_id"])
    return {**sug, "label": storage_model.cell_label(grid["tray"]["prefix"], grid["tray"]["code"], sug["idx"]), "grid": grid}


@bp.route("/add/cad")
def cad():
    """Ce que KiCad aura : fichiers déjà générés, sinon aperçus EasyEDA (symbole, empreinte)."""
    ref = (request.args.get("ref") or "").strip().upper()
    if not re.fullmatch(r"C\d+", ref):
        return jsonify({"ok": False})
    local = kicad.get_component_kicad_status(ref, kicad.resolve_dir(current_app.config["INSTANCE_DIR"]))
    prev = easyeda.fetch_and_save(ref, current_app.config["MEDIA_DIR"])
    media = lambda p: url_for("media", filename=p) if p else None  # noqa: E731
    return jsonify({"ok": True, "local": {k: local[k] for k in ("symbol", "footprint", "model_3d")},
                    "symbol": media(prev.get("symbol")), "footprint": media(prev.get("footprint"))})


@bp.route("/add/place")
def place():
    """Case proposée pour une catégorie (saisie manuelle, ou catégorie changée à la main)."""
    cat_id = request.args.get("category_id", type=int)
    path = request.args.get("category_path") or ""
    if cat_id and not path:
        cat = cat_model.get(cat_id)
        path = cat["full_path"] if cat else ""
    return jsonify({"place": _place(placement.suggest(cat_id, path))})


@bp.route("/add/tray/<int:tray_id>")
def tray(tray_id):
    grid = storage_model.tray_grid(tray_id)
    if not grid:
        abort(404)
    return jsonify(grid)


def _num(raw, cast=float):
    try:
        return cast(str(raw).replace(",", ".").strip()) if raw not in (None, "") else None
    except ValueError:
        return None


@bp.route("/add/save", methods=["POST"])
def save():
    f = request.form
    as_json = f.get("ajax") == "1"
    quantity = max(0, _num(f.get("quantity"), int) or 0)
    restock_id = _num(f.get("restock_id"), int)

    def fail(msg):
        if as_json:
            return jsonify({"ok": False, "error": msg}), 400
        flash(msg, "danger")
        return redirect(url_for("enrichment.add"))

    if restock_id:
        if not comp_model.get(restock_id):
            return fail("Ce composant n'existe plus.")
        if quantity:
            comp_model.add_stock(restock_id, quantity, "Réapprovisionnement (page d'ajout)")
        cid, created = restock_id, False
    else:
        data = {k: (f.get(k) or "").strip() or None for k in _FIELDS}
        if not data["lcsc_part_number"] and not data["description"]:
            return fail("Donne au moins une description ou une référence.")
        data["category_id"] = _num(data["category_id"], int)
        data["parent_category_id"] = _num(data["parent_category_id"], int)
        data["unit_price"] = _num(f.get("unit_price"))
        data["moq"] = _num(f.get("moq"), int)
        try:
            data["attributes"] = json.loads(f.get("attributes") or "{}")
        except ValueError:
            data["attributes"] = {}
        photo = request.files.get("photo")
        has_photo = bool(photo and photo.filename)
        cid, created = stock_add.add_or_restock(data, quantity=quantity,
                                                min_stock=max(0, _num(f.get("min_stock"), int) or 0),
                                                fetch_image=not has_photo)
        if created and has_photo:
            fn = images.save_upload(photo, f"comp_{cid}")
            if fn:
                comp_model.set_image(cid, fn)

    # Rangement
    warn = None
    tray_id, idx = _num(f.get("tray_id"), int), _num(f.get("cell_idx"), int)
    if tray_id and idx and not comp_model.location(cid):
        if not storage_model.assign(tray_id, idx, cid):
            warn = "La case choisie vient d'être prise : composant pas encore rangé."

    row = comp_model.get(cid)
    lcsc = row["lcsc_part_number"]
    if f.get("kicad") and lcsc and kicad.check_jlc2kicadlib()[0]:
        kicad.enqueue(lcsc, kicad.resolve_dir(current_app.config["INSTANCE_DIR"]),
                      settings_model.get("kicad_prefix", "StockElec_").strip())

    loc = comp_model.locations_for([cid]).get(cid)
    if as_json:
        return jsonify({"ok": True, "id": cid, "created": created, "description": row["description"] or "",
                        "ref": lcsc or row["mpn"] or "", "added": quantity, "quantity": row["quantity"],
                        "loc": loc["label"] if loc else "", "warning": warn,
                        "url": url_for("stock.detail", component_id=cid)})
    flash(f"{row['description'] or 'Composant'} : {'ajouté au stock' if created else f'+{quantity} en stock'}.", "success")
    if warn:
        flash(warn, "warning")
    if f.get("label"):
        return redirect(url_for("labels.print_page", ids=cid))
    return redirect(url_for("stock.detail", component_id=cid))


# ── Enrichissement automatique en masse (LCSC + EasyEDA) ──────────────


@bp.route("/enrichment/auto/start", methods=["POST"])
def auto_start():
    mode = (request.get_json(silent=True) or {}).get("mode")
    if mode not in ("lcsc", "easyeda", "crossref"):
        return jsonify({"ok": False, "error": "Mode invalide"}), 400
    ok, err = enrich_svc.start(
        current_app._get_current_object(), mode,
        media_dir=current_app.config["MEDIA_DIR"], delay=0.6)
    return jsonify({"ok": ok, "error": err})


@bp.route("/enrichment/auto/status")
def auto_status():
    return jsonify(enrich_svc.get_state())
