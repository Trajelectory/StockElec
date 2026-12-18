"""Listing du stock et fiche composant."""

from flask import Blueprint, render_template, request, abort, current_app, jsonify, redirect, url_for, flash

from app.models import leds as led_model
from app.models import component as comp_model
from app.models import pcb as pcb_model
from app.models import project as proj_model
from app.models import category as cat_model
from app.models import price as price_model
from app.services import kicad as kicad_service
from app.services import spice_stock
from app.services import images
from app.services import easyeda as easyeda_service
from app.services import cad_preview
from app.services import component_form
from app.services import stock_search
from app.services import price_watch
from app.services.colors import category_color
from app.icons import row_icon
from app.services.suppliers import lcsc, registry

bp = Blueprint("stock", __name__)

PER_PAGE_OPTIONS = [25, 50, 100]
STATES = [("", "Tous", "var(--text-3)"), ("ok", "En stock", "var(--ok)"), ("low", "Stock bas", "var(--warn)"),
          ("out", "Rupture", "var(--danger)"), ("reserved", "Réservés", "var(--accent)"),
          ("todo", "À ranger", "#8b8ff0")]
# Pas de puce dédiée : lien « Alertes » de l'accueil (bas + ruptures, comme le réappro).
HIDDEN_STATES = {"alert": ("À commander", "var(--warn)")}
SORTS = {"date": "Ajout récent", "description": "Nom", "location": "Emplacement",
         "quantity": "Quantité", "price": "Prix"}
SORT_ORDERS = {"date": "desc", "description": "asc", "location": "asc", "quantity": "asc", "price": "desc"}


def _page_window(current, total, around=1):
    """Liste des numéros de page à afficher, avec None pour les coupures."""
    if total <= 1:
        return [1]
    pages = set([1, total, current])
    for d in range(1, around + 1):
        pages.add(current - d)
        pages.add(current + d)
    pages = sorted(p for p in pages if 1 <= p <= total)
    out, prev = [], 0
    for p in pages:
        if p - prev > 1:
            out.append(None)
        out.append(p)
        prev = p
    return out


def _list_args():
    """Filtres de la liste lus dans l'URL (avec les anciens paramètres low= et package=)."""
    a = request.args
    q = (a.get("q") or "").strip()
    if a.get("package"):
        q = f"{q} {a['package']}".strip()
    state = a.get("state") or ("alert" if a.get("low") == "1" else "")
    if state not in {k for k, _, _ in STATES} | set(HIDDEN_STATES):
        state = ""
    sort = a.get("sort") if a.get("sort") in SORTS else "date"
    per_page = a.get("per_page", type=int)
    return {
        "q": q, "cat": a.get("cat", type=int), "state": state, "sort": sort,
        "order": "asc" if a.get("order") == "asc" else "desc",
        "group": a.get("group") == "1", "view": "cards" if a.get("view") == "cards" else "list",
        "per_page": per_page if per_page in PER_PAGE_OPTIONS else PER_PAGE_OPTIONS[0],
        "page": max(1, a.get("page", type=int) or 1),
    }


def _url_args(args, **over):
    """Paramètres d'URL non vides, sans les valeurs par défaut."""
    d = {**args, **over}
    defaults = {"state": "", "sort": "date", "order": "desc", "group": False, "view": "list",
                "per_page": PER_PAGE_OPTIONS[0], "page": 1, "q": "", "cat": None}
    out = {k: v for k, v in d.items() if v not in (None, "", False) and defaults.get(k) != v}
    if out.get("group"):
        out["group"] = "1"
    return out


def _row_view(c, locations, reserved_map, kicad_dir):
    """Ce que la liste affiche pour un composant, calculé une fois ici."""
    have, minv = c["quantity"] or 0, c["min_stock"] or 0
    reserved = reserved_map.get(c["id"], 0)
    state = "out" if have <= 0 else ("low" if minv > 0 and have <= minv else "ok")
    # barre pleine à 3× le minimum : on voit venir la rupture
    bar = 0 if have <= 0 else (100 if minv <= 0 else min(100, round(have / (minv * 3) * 100)))
    refs = {s.key: c["lcsc_part_number"] if s.key == "lcsc" else c[s.key] for s in registry.SUPPLIERS}   # voir _LIST_COLS
    kicad = kicad_service.get_component_kicad_status(c["lcsc_part_number"], kicad_dir, component_id=c["id"])
    return {
        "id": c["id"], "c": c,
        "name": c["description"] or c["mpn"] or "Sans description",
        "sub": " · ".join(x for x in (c["mpn"], c["manufacturer"]) if x),
        "value": stock_search.value_label(c), "package": c["package"] or "",
        "image": f"/media/{c['image_path'].split('/')[-1]}" if c["image_path"] else None,
        "icon": row_icon(c), "color": category_color(c["category_path"]),
        "category": c["category_path"] or "",
        "loc": locations.get(c["id"]), "qty": have, "min": minv, "reserved": reserved,
        "available": have - reserved, "state": state, "bar": bar,
        "price": c["unit_price"],
        "refs": [{"key": s.key, "letter": s.short[0], "name": s.name, "color": s.color, "ref": refs[s.key],
                  "url": s.url(refs[s.key]) if refs[s.key] else None} for s in registry.SUPPLIERS],
        "kicad": {**{k: kicad[k] for k in ("symbol", "footprint", "model_3d")},
                  "spice": kicad["spice"] or spice_stock.is_native(c)},
        "datasheet": c["datasheet_url"],
    }


def _scope_from(args):
    query = stock_search.parse(args["q"])
    cat_ids = cat_model.descendants(args["cat"]) if args["cat"] else None
    return query, cat_ids


@bp.route("/stock")
def index():
    args = _list_args()
    query, cat_ids = _scope_from(args)
    per_page = args["per_page"]

    def fetch(page):
        return comp_model.search_page(
            query=query, category_ids=cat_ids, state=args["state"], sort=args["sort"],
            order=args["order"], page=page, per_page=per_page, group=args["group"])

    components, total = fetch(args["page"])
    total_pages = max(1, -(-total // per_page))
    if args["page"] > total_pages:
        args["page"] = total_pages
        components, total = fetch(total_pages)

    ids = [c["id"] for c in components]
    locations = comp_model.locations_for(ids)
    reserved_map = comp_model.reserved_for(ids)
    kicad_dir = kicad_service.resolve_dir(current_app.config["INSTANCE_DIR"])
    rows = [_row_view(c, locations, reserved_map, kicad_dir) for c in components]
    pw = price_model.badges(ids, price_watch.settings()["threshold"])
    for r in rows:
        r["pw"] = pw.get(r["id"])

    page = args["page"]
    pagination = {
        "page": page, "per_page": per_page, "total": total, "total_pages": total_pages,
        "start": 0 if total == 0 else (page - 1) * per_page + 1,
        "end": min(page * per_page, total), "window": _page_window(page, total_pages),
        "options": PER_PAGE_OPTIONS,
    }
    return render_template(
        "stock/index.html", rows=rows, args=args, query=query, pg=pagination,
        stats=comp_model.stats(), counts=comp_model.state_counts(query, cat_ids),
        cat_tree=cat_model.tree(), active_path=cat_model.ancestors(args["cat"]) if args["cat"] else set(),
        all_categories=cat_model.all_tree(), states=STATES, hidden_states=HIDDEN_STATES, sorts=SORTS, sort_orders=SORT_ORDERS,
        list_url=lambda **over: url_for("stock.index", **_url_args(args, **over)),
        pagination_endpoint="stock.index", pagination_args=_url_args(args, page=None))


@bp.route("/component/<int:component_id>/peek")
def peek(component_id):
    """Aperçu affiché à droite de la liste (fragment HTML)."""
    c = comp_model.list_row(component_id)
    if c is None:
        abort(404)
    kicad_dir = kicad_service.resolve_dir(current_app.config["INSTANCE_DIR"])
    r = _row_view(c, comp_model.locations_for([component_id]),
                  comp_model.reserved_for([component_id]), kicad_dir)
    return render_template("stock/_peek.html", r=r, movements=comp_model.movements(component_id, limit=3),
                           projects=comp_model.projects_using(component_id))


@bp.route("/stock/bulk", methods=["POST"])
def bulk():
    """Actions sur la sélection de la liste : catégorie ou suppression."""
    ids = [int(x) for x in request.form.get("ids", "").split(",") if x.strip().isdigit()]
    action = request.form.get("action")
    back = request.form.get("next") or url_for("stock.index")
    if not back.startswith("/"):
        back = url_for("stock.index")
    if not ids:
        flash("Aucun composant sélectionné.", "warning")
    elif action == "delete":
        comp_model.delete_many(ids)
        flash(f"{len(ids)} composant{'s' if len(ids) > 1 else ''} supprimé{'s' if len(ids) > 1 else ''}.", "success")
    elif action == "category":
        cat_id = request.form.get("category_id", type=int)
        if cat_id and cat_model.get(cat_id):
            comp_model.set_category_many(ids, cat_id)
            flash(f"Catégorie changée pour {len(ids)} composant{'s' if len(ids) > 1 else ''}.", "success")
        else:
            flash("Choisis une catégorie.", "warning")
    return redirect(back)


@bp.route("/export.csv")
def export_csv():
    import csv
    import io
    from flask import Response
    args = _list_args()
    query, cat_ids = _scope_from(args)
    ids = [int(x) for x in request.args.get("ids", "").split(",") if x.strip().isdigit()] or None
    rows = comp_model.all_for_export(query=query, category_ids=cat_ids, state=args["state"],
                                     sort=args["sort"], order=args["order"], ids=ids)
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    others = registry.API_SUPPLIERS                    # colonnes Mouser, DigiKey… après le prix, comme avant
    w.writerow(["LCSC", "MPN", "Fabricant", "Description", "Valeur", "Boitier", "Quantite",
                "Stock_mini", "Prix_unitaire", *(s.name for s in others), "Categorie"])
    for c in rows:
        w.writerow([c["lcsc_part_number"] or "", c["mpn"] or "", c["manufacturer"] or "",
                    c["description"] or "", stock_search.value_label(c), c["package"] or "",
                    c["quantity"], c["min_stock"], c["unit_price"] if c["unit_price"] is not None else "",
                    *(c[s.key] or "" for s in others), c["category_path"] or ""])
    return Response("\ufeff" + buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=stockelec.csv"})


@bp.route("/component/<int:component_id>")
def detail(component_id):
    row = comp_model.get(component_id)
    if row is None:
        abort(404)
    kicad_dir = kicad_service.resolve_dir(current_app.config["INSTANCE_DIR"])
    kicad_status = kicad_service.get_component_kicad_status(
        row["lcsc_part_number"], kicad_dir, component_id=component_id)
    # Brochage + empreinte rendus depuis les fichiers KiCad (None -> repli EasyEDA)
    cad = cad_preview.render_component(kicad_status["paths"], row["mpn"] or "")
    if cad:
        cad["age"] = _ago(cad["mtime"])
    qty = row["quantity"] or 0
    reserved = comp_model.reserved_for([component_id]).get(component_id, 0)
    pcb = pcb_model.view(row) if row["pcb_project_id"] else None
    return render_template(
        "stock/detail.html",
        cad=cad,
        c=row,
        attributes=comp_model.attributes(row),
        movements=comp_model.movements(component_id),
        location=comp_model.location(component_id),
        loc_map=comp_model.location_map(component_id),
        led_on=led_model.enabled(),
        kicad=kicad_status,
        sim=spice_stock.fiche_state(row, kicad_status),
        reserved=reserved,
        nav=comp_model.neighbors(component_id, row["category_id"]),
        projects=comp_model.projects_using(component_id),
        equivalents=comp_model.equivalents(row),
        spark=_sparkline(comp_model.history(component_id, qty), row["min_stock"] or 0),
        pw=price_model.badges([component_id], price_watch.settings()["threshold"]).get(component_id),
        sup_links=_supplier_links(row),
        pcb=pcb, pcb_hint=None if pcb else pcb_model.suggestion(row),
        pcb_colors=_PCB_COLORS, pcb_status_names=dict(proj_model.STATUSES),
    )


_PCB_COLORS = {"idea": "#8a93a3", "wip": "#7fb0e8", "ordered": "#a5a9f7", "assembled": "#f0a6fb",
               "testing": "#ebbb6f", "validated": "#46c08a", "failed": "#e8776c", "archived": "#646d7c"}


@bp.route("/component/<int:component_id>/pcb-link", methods=["POST"])
def pcb_link(component_id):
    """« C'est son PCB » : rattache une fiche existante à un projet comme ses PCB nus."""
    pid = request.form.get("project_id", type=int)
    keep = pcb_model.link(component_id, pid) if pid else None
    if not keep:
        flash("Choisis le projet.", "warning")
        return redirect(url_for("stock.detail", component_id=component_id))
    flash("Fiche rattachée au projet : elle sera décomptée à chaque carte fabriquée."
          + (" Elle a été fusionnée avec la fiche PCB qui existait déjà." if keep != component_id else ""), "success")
    return redirect(url_for("stock.detail", component_id=keep))


@bp.route("/component/<int:component_id>/pcb-unlink", methods=["POST"])
def pcb_unlink(component_id):
    from app.database import get_db
    db = get_db()
    db.execute("UPDATE components SET pcb_project_id = NULL WHERE id = ?", (component_id,))
    db.commit()
    flash("Fiche détachée du projet.", "success")
    return redirect(url_for("stock.detail", component_id=component_id))


def _supplier_links(row):
    """Une ligne par fournisseur pour la fiche : sa référence et le lien vers la pièce."""
    out = []
    for s in registry.SUPPLIERS:
        ref = row[s.field] or ""
        own = row["product_url"] if s.key == "lcsc" and "lcsc.com" in (row["product_url"] or "") else ""
        out.append({"sup": s, "ref": ref, "url": own or s.url(ref)})
    return out


def _ago(ts):
    """Horodatage -> « il y a 2 j » (fichiers KiCad)."""
    import time
    if not ts:
        return ""
    d = max(0, time.time() - ts)
    if d < 60:
        return "à l'instant"
    if d < 3600:
        return f"il y a {int(d // 60)} min"
    if d < 86400:
        return f"il y a {int(d // 3600)} h"
    if d < 86400 * 60:
        return f"il y a {int(d // 86400)} j"
    return time.strftime("le %d/%m/%Y", time.localtime(ts))


def _sparkline(points, min_stock, days=90, w=300, h=56):
    """Points (âge, qté) -> polyline SVG (viewBox 0 0 w h)."""
    if len(points) < 2:
        return None
    top = max([q for _, q in points] + [min_stock, 1])
    sx = lambda age: (days - min(age, days)) / days * w
    sy = lambda q: h - 6 - (q / top) * (h - 12)
    pts = " ".join(f"{sx(a):.1f},{sy(q):.1f}" for a, q in points)
    return {"points": pts, "last": (round(sx(0), 1), round(sy(points[-1][1]), 1)),
            "min_y": round(sy(min_stock), 1) if min_stock else None,
            "first": points[0][1], "now": points[-1][1]}


@bp.route("/component/<int:component_id>/edit", methods=["GET", "POST"])
def edit(component_id):
    row = comp_model.get(component_id)
    if row is None:
        abort(404)
    if request.method == "GET":
        return _render_edit(row)

    form = component_form.parse(request.form)
    other = comp_model.lcsc_taken(form.data["lcsc_part_number"], component_id)
    if other:
        name = other["mpn"] or other["description"] or f"#{other['id']}"
        form.errors["lcsc_part_number"] = f"Déjà utilisée par « {name} »."
    if not form.ok:
        flash("Rien n'a été enregistré : corrige les champs signalés.", "danger")
        return _render_edit(row, form), 400

    comp_model.update(component_id, form.data)
    if form.attributes_sent:
        comp_model.set_attributes(component_id, form.attributes)
    image_msg = _apply_image(row, request)
    if form.quantity is not None:
        comp_model.set_quantity(component_id, form.quantity, "Ajustement manuel")
    flash("Composant mis à jour." + (f" {image_msg}" if image_msg else ""), "success")
    return redirect(url_for("stock.detail", component_id=component_id))


def _edit_values(row):
    """Valeurs initiales du formulaire, toutes en texte."""
    v = {k: ("" if row[k] is None else str(row[k])) for k in row.keys()}
    v["unit_price"] = f"{row['unit_price']:.4f}".replace(".", ",") if row["unit_price"] is not None else ""
    v["moq"] = str(row["moq"]) if row["moq"] else ""
    return v


def _render_edit(row, form=None):
    """Page d'édition ; si `form` est fourni, réaffiche la saisie et ses erreurs."""
    orig = _edit_values(row)
    values = dict(orig)
    attrs = comp_model.attributes(row)
    if form is not None:
        values.update(form.values)
        if form.attributes_sent:
            attrs = form.raw_attributes
        cat = cat_model.get(form.data.get("category_id"))
        values["category_path"] = cat["full_path"] if cat else ""
    kicad_dir = kicad_service.resolve_dir(current_app.config["INSTANCE_DIR"])
    kicad = kicad_service.get_component_kicad_status(
        row["lcsc_part_number"], kicad_dir, component_id=row["id"])
    return render_template(
        "stock/edit.html",
        c=row, v=values, orig=orig, attrs=attrs, orig_attrs=comp_model.attributes(row),
        errors=form.errors if form else {},
        cat_tree=cat_model.tree(),
        packages=comp_model.common_packages(),
        frequent_cats=comp_model.frequent_categories(),
        kicad=kicad,
        max_description=component_form.MAX_DESCRIPTION,
    )


def _apply_image(row, req):
    """Photo envoyée avec le formulaire : fichier > photo fournisseur > retrait.
    Renvoie un message à afficher, ou None."""
    prefix = registry.file_prefix(row, f"comp{row['id']}")
    upload = req.files.get("image")
    if upload and upload.filename:
        fn = images.save_upload(upload, prefix)
        if not fn:
            return "Image ignorée : fichier invalide (JPG, PNG, GIF ou WebP)."
        comp_model.set_image(row["id"], fn)
        return None
    url = req.form.get("image_url", "").strip()
    if url:
        fn = images.download(url, prefix)
        if not fn:
            return "La photo du fournisseur n'a pas pu être téléchargée."
        comp_model.set_image(row["id"], fn)
        return None
    if req.form.get("remove_image") == "1":
        comp_model.set_image(row["id"], None)
    return None


# Champs renvoyés par la vérification fournisseur (clés du dict normalisé)
_SUPPLIER_FIELDS = (*registry.FIELDS, "mpn", "manufacturer", "package", "description", "description_long",
                    "datasheet_url", "product_url", "image_url", "unit_price", "moq")


@bp.route("/component/<int:component_id>/supplier/<source>")
def supplier_check(component_id, source):
    """Interroge un fournisseur pour la page d'édition.

    ?ref=…  : vérifie une référence fournisseur.
    ?mpn=…  : cherche la référence du fournisseur à partir du MPN.
    Renvoie {"found", "data"} ; ne modifie rien en base."""
    if comp_model.get(component_id) is None:
        abort(404)
    sup = registry.get(source)
    if sup is None:
        abort(404)
    module = sup.api
    if not sup.enabled():
        return jsonify({"found": False, "error": f"Clé API {sup.name} non configurée (Réglages)."})
    ref, mpn = request.args.get("ref", "").strip(), request.args.get("mpn", "").strip()
    if not (ref or mpn):
        return jsonify({"found": False, "error": "Référence vide."})
    if source == "lcsc" and mpn and not ref:
        info = lcsc.search_by_mpn(mpn)
    elif mpn and not ref:
        # Réf. retrouvée seulement si MPN et fabricant concordent, puis fiche complète
        c = comp_model.get(component_id)
        hit = module.find_by_mpn(mpn, c["manufacturer"])
        if hit["status"] == "error":
            return jsonify({"found": False, "error": "Fournisseur injoignable (réseau ou quota)."})
        info = module.fetch(hit["ref"]) if hit["status"] == "found" else None
        if info:
            info[sup.field] = hit["ref"]
    else:
        info = module.fetch(ref)
    if not info:
        return jsonify({"found": False, "error": "Introuvable chez ce fournisseur."})
    data = {k: info.get(k) for k in _SUPPLIER_FIELDS}
    data["attributes"] = list((info.get("attributes") or {}).items())
    cat = cat_model.get(info.get("category_id"))     # proposée seulement si elle existe déjà
    data["category"] = {"id": cat["id"], "path": cat["full_path"]} if cat else None
    return jsonify({"found": True, "data": data})


@bp.route("/component/<int:component_id>/duplicate", methods=["POST"])
def duplicate(component_id):
    new_id = comp_model.duplicate(component_id)
    if new_id is None:
        abort(404)
    flash("Copie créée, sans réf. LCSC ni stock : adapte-la puis enregistre.", "success")
    return redirect(url_for("stock.edit", component_id=new_id))


@bp.route("/component/<int:component_id>/delete", methods=["POST"])
def delete(component_id):
    if comp_model.get(component_id) is None:
        abort(404)
    comp_model.delete(component_id)
    flash("Composant supprimé.", "success")
    return redirect(url_for("stock.index"))


@bp.route("/component/<int:component_id>/adjust", methods=["POST"])
def adjust(component_id):
    row = comp_model.get(component_id)
    if row is None:
        abort(404)
    try:
        amount = abs(int(request.form.get("amount", 1)))
    except (TypeError, ValueError):
        amount = 1
    delta = amount if request.form.get("op") == "add" else -amount
    new_q = max(0, row["quantity"] + delta)
    if new_q != row["quantity"]:
        comp_model.set_quantity(component_id, new_q,
                                "Entrée de stock" if delta > 0 else "Sortie de stock")
        flash(f"Stock mis à jour : {row['quantity']} → {new_q}.", "success")
    nxt = request.form.get("next")
    if nxt and nxt.startswith("/"):
        return redirect(nxt)
    return redirect(url_for("stock.detail", component_id=component_id))


@bp.route("/component/<int:component_id>/setqty", methods=["POST"])
def set_qty(component_id):
    row = comp_model.get(component_id)
    if row is None:
        abort(404)
    d = request.get_json(silent=True) or request.form
    try:
        qty = max(0, int(d.get("quantity")))
    except (TypeError, ValueError):
        qty = row["quantity"]
    if qty != row["quantity"]:
        note = (str(d.get("note") or "")).strip()[:200] or "Ajustement (liste)"
        comp_model.set_quantity(component_id, qty, note)
    reserved = comp_model.reserved_for([component_id]).get(component_id, 0)
    minv = row["min_stock"] or 0
    state = "out" if qty <= 0 else ("low" if minv > 0 and qty <= minv else "ok")
    return jsonify({"ok": True, "quantity": qty, "reserved": reserved,
                    "available": qty - reserved, "state": state, "min_stock": minv})


@bp.route("/component/<int:component_id>/notes", methods=["POST"])
def save_notes(component_id):
    """Enregistrement des notes depuis la fiche (sans passer par « Modifier »)."""
    if comp_model.get(component_id) is None:
        abort(404)
    d = request.get_json(silent=True) or request.form
    notes = str(d.get("notes") or "")[:20000]
    comp_model.update(component_id, {"notes": notes})
    return jsonify({"ok": True})


@bp.route("/stock/reorder")
def reorder():
    return render_template("stock/reorder.html", data=comp_model.reorder_list())


@bp.route("/component/<int:component_id>/image", methods=["POST"])
def set_image(component_id):
    row = comp_model.get(component_id)
    if row is None:
        abort(404)
    file = request.files.get("image")
    if not file or not file.filename:
        flash("Aucun fichier sélectionné.", "warning")
        return redirect(url_for("stock.detail", component_id=component_id))
    fn = images.save_upload(file, registry.file_prefix(row, f"comp{component_id}"))
    if fn:
        comp_model.set_image(component_id, fn)
        flash("Image mise à jour.", "success")
    else:
        flash("Fichier invalide — choisis une image (JPG, PNG, GIF ou WebP).", "warning")
    return redirect(url_for("stock.detail", component_id=component_id))


@bp.route("/easyeda/<lcsc_ref>")
def easyeda_previews(lcsc_ref):
    """Aperçus symbole/empreinte EasyEDA (récupérés et mis en cache au besoin)."""
    media_dir = current_app.config["MEDIA_DIR"]
    data = easyeda_service.fetch_and_save(lcsc_ref, media_dir)
    return jsonify({k: (f"/media/{v}" if v else None) for k, v in data.items()})
