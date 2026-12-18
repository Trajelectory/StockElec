"""Page « Commandes » : suivi des achats (LCSC, JLCPCB, Mouser, AliExpress…),
saisie d'une commande pré-remplie (fichier, réappro, manques d'un projet) et
réception dans le stock, ligne par ligne."""
import json
import os
from datetime import date, datetime, timedelta

from flask import Blueprint, render_template, request, redirect, url_for, flash, jsonify, abort

from app.models import design_block as block_model
from app.models import order as order_model
from app.models import component as comp_model
from app.models import project as proj_model
from app.services import orders as order_service
from app.services import tracking
from app.services.suppliers import registry

bp = Blueprint("orders", __name__, url_prefix="/orders")

# Vendeur → (initiales, couleur, logo static/img/<logo>.png) : les fournisseurs viennent du registre,
# les boutiques sans fiche fournisseur sont décrites ici.
_SHOPS = {"JLCPCB": ("JLC", "#3d8bfd", "jlcpcb"), "AliExpress": ("Ali", "#e8776c", "aliexpress"),
          "Amazon": ("AMZ", "#e0a64a", "amazon"), "Autre": ("?", "#8a93a3", None)}
_IMG_DIR = os.path.join(os.path.dirname(os.path.dirname(__file__)), "static", "img")
VENDOR_META = {**{s.name: (s.short, s.color, s.key if os.path.isfile(os.path.join(_IMG_DIR, f"{s.key}.png")) else None)
                  for s in registry.SUPPLIERS}, **_SHOPS}
SCOPE_LABELS = [("open", "En cours"), ("done", "Réceptionnées"), ("archived", "Archivées"), ("all", "Toutes")]
STEP_LABELS = ["Commandé", "Expédié", "En transit", "En livraison", "Livré"]
_DAYS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]


# ───────── Mise en forme ─────────
def _parse(iso):
    if not iso:
        return None
    try:
        return datetime.fromisoformat(str(iso).replace("Z", "+00:00")[:25]).replace(tzinfo=None)
    except ValueError:
        try:
            return datetime.strptime(str(iso)[:10], "%Y-%m-%d")
        except ValueError:
            return None


def _when(iso, with_time=True):
    """« aujourd'hui 07:42 », « hier 16:12 », « mar. 14:40 » (cette semaine), sinon « 03/11 »."""
    d = _parse(iso)
    if not d:
        return ""
    days = (date.today() - d.date()).days
    t = f" {d:%H:%M}" if with_time and (d.hour or d.minute) else ""
    if days == 0:
        return "aujourd'hui" + t
    if days == 1:
        return "hier" + t
    if 1 < days < 7:
        return _DAYS[d.weekday()] + t
    return f"{d:%d/%m}"


def _day(iso):
    d = _parse(iso)
    if not d:
        return ""
    if d.date() == date.today():
        return "Aujourd'hui"
    if d.date() == date.today() + timedelta(days=1):
        return "Demain"
    return f"{_DAYS[d.weekday()]} {d:%d/%m}"


def euro(v):
    return f"{v or 0:.2f} €".replace(".", ",")


def _vendor(v):
    short, color, logo = VENDOR_META.get(v, VENDOR_META["Autre"])
    return {"name": v, "short": short, "color": color,
            "logo": url_for("static", filename=f"img/{logo}.png") if logo else None}


def order_view(o):
    """Ce que la liste et le panneau affichent pour une commande."""
    st = order_model.stage_of(o)
    problem = (o["track_stage"] == "problem") and st != "received"
    idx = order_model.STAGES.index(st)
    ordered = o["ordered_at"] or (o["created_at"] or "")[:10]
    if st == "received":
        when = _when(o["received_at"], False)
        status, event = "Réceptionnée", f"le {when}" if when and when[0].isdigit() else when
        eta, eta_lbl = when or "Reçue", "réceptionnée"
    elif st == "delivered":
        status, event = "Livré", _when(o["track_event_at"]) + (f" · {o['track_event']}" if o["track_event"] else "")
        eta, eta_lbl = "Livré " + (_when(o["track_event_at"], False) or ""), "à réceptionner"
    else:
        status = tracking.status_label(o["track_status"]) if problem else \
            {"ordered": "Commandé", "shipped": "Expédié", "transit": "En transit", "out": "En cours de livraison"}[st]
        if o["track_event"]:
            event = f"{o['track_event']} · {_when(o['track_event_at'])}"
        elif st == "ordered":
            event = "pas encore de n° de suivi"
        elif not tracking.enabled():
            event = "suivi manuel (aucun service de suivi réglé)"
        else:
            event = o["track_error"] or "en attente des premières infos du transporteur"
        eta = "Aujourd'hui" if st == "out" else (_day(o["track_eta"]) or "—")
        eta_lbl = "livraison prévue" if o["track_eta"] else ("en route" if st != "ordered" else "en préparation")
    if st != "received" and 0 < (o["n_received"] or 0) < (o["n_lines"] or 0):
        status += f" · {o['n_received']}/{o['n_lines']} lignes réceptionnées"
    tone = "problem" if problem else ("warn" if st == "delivered" else ("done" if st == "received" else "go"))
    return {
        "o": o, "id": o["id"], "vendor": _vendor(o["vendor"]), "num": o["order_number"] or "",
        "project": o["project_name"], "project_id": o["project_id"],
        "date": f"{_parse(ordered):%d/%m}" if _parse(ordered) else "",
        "n_lines": o["n_lines"], "total": euro(order_model.total_of(o)), "stage": st, "tone": tone,
        "steps": [{"label": lbl, "on": i < min(idx + 1, 5)} for i, lbl in enumerate(STEP_LABELS)],
        "status": status, "event": event, "eta": eta, "eta_lbl": eta_lbl,
        "can_receive": st == "delivered",
        "carrier": tracking.detect_carrier(o["tracking_number"]) or o["track_carrier"] or "",
        "track_url": f"https://t.17track.net/fr#nums={o['tracking_number']}" if o["tracking_number"] else None,
    }


_PCB_SHOPS = ("jlcpcb", "pcbway", "aisler", "oshpark", "elecrow", "eurocircuits", "seeed", "nextpcb")


def _looks_like_pcb(it, o):
    """Ligne sans fiche d'une commande rattachée à un projet, qui a l'air d'être ses PCB."""
    if it["component_id"] or not o["project_id"]:
        return False
    text = f"{it['part'] or ''} {it['description'] or ''}".lower()
    return "pcb" in text or any(s in (o["vendor"] or "").lower() for s in _PCB_SHOPS)


def _lines_view(o):
    """Lignes du panneau. Une commande « reçue » avant la réception ligne par ligne
    (ancienne version) a toutes ses lignes considérées comme reçues."""
    out = []
    for it in order_model.items(o["id"]):
        stock = it["stock_qty"]
        received = bool(it["received"] or o["received"])
        if received:
            tag, kind = ("ajouté au stock" if it["stocked_qty"] or not it["received"] else "reçu, hors stock"), "done"
        elif it["part"] == "PCB" and it["component_id"]:
            tag, kind = f"PCB nus · {stock or 0} en stock", "stock"
        elif not it["component_id"]:
            tag, kind = ("nouvelle fiche" if it["part"] else "pas de fiche"), ("new" if it["part"] else "none")
        elif (stock or 0) <= 0:
            tag, kind = "en rupture chez toi", "out"
        elif it["stock_min"] and stock <= it["stock_min"]:
            tag, kind = f"stock bas · {stock}", "low"
        else:
            tag, kind = f"dans le stock · {stock}", "stock"
        out.append({"it": it, "id": it["id"], "name": it["stock_description"] or it["description"] or it["part"] or "Ligne",
                    "part": it["part"], "qty": it["quantity"], "received": received,
                    "price": euro(it["unit_price"]) if it["unit_price"] is not None else "",
                    "pcb_guess": _looks_like_pcb(it, o),
                    "tag": tag, "kind": kind, "href": url_for("stock.detail", component_id=it["component_id"]) if it["component_id"] else None,
                    "stock_default": bool(it["component_id"] or it["part"])})
    return out


def _events(o):
    try:
        evs = json.loads(o["track_events"] or "[]")
    except ValueError:
        evs = []
    out = [{"text": " — ".join(x for x in (e.get("text"), e.get("where")) if x), "when": _when(e.get("time"))}
           for e in evs if e.get("text")]
    if o["received"]:
        out.insert(0, {"text": "Réceptionnée dans le stock", "when": _when(o["received_at"])})
    if not out:
        out.append({"text": "Commandé" + (f" chez {o['vendor']}" if o["vendor"] else ""),
                    "when": _when(o["ordered_at"] or o["created_at"], False)})
    return out[:6]


# ───────── Liste ─────────
@bp.route("/")
def index():
    scope = request.args.get("scope") if request.args.get("scope") in dict(SCOPE_LABELS) else "open"
    q = (request.args.get("q") or "").strip()
    rows = [order_view(o) for o in order_model.list_orders(scope, q)]
    selected = request.args.get("id", type=int) or (rows[0]["id"] if rows else None)
    shortage = [s["cid"] for s in proj_model.grouped_shortage()]
    dash = order_model.dashboard(shortage)
    nxt = dash["next"]
    return render_template(
        "orders/index.html", rows=rows, scope=scope, q=q, selected=selected,
        scopes=[(k, lbl, n) for (k, lbl), n in zip(SCOPE_LABELS, order_model.scope_counts(q).values())],
        dash=dash, next_view=order_view(nxt[0]) if nxt else None, euro=euro,
        spend=[{**s, "color": _vendor(s["vendor"])["color"]} for s in dash["spend"]],
        tracking_on=tracking.enabled(), tracking_name=tracking.provider_name())


@bp.route("/<int:order_id>/panel")
def panel(order_id):
    o = order_model.get(order_id)
    if not o:
        abort(404)
    return render_template("orders/_panel.html", v=order_view(o), lines=_lines_view(o),
                           events=_events(o), tracking_on=tracking.enabled())


@bp.route("/tracking/refresh", methods=["POST"])
def tracking_refresh():
    force = request.args.get("force") == "1"
    try:
        changed = order_service.sync_tracking(order_id=request.args.get("id", type=int), force=force)
    except Exception as e:  # réseau, quota… : la page reste utilisable
        return jsonify({"ok": False, "error": str(e)}), 200
    return jsonify({"ok": True, "changed": changed})


# ───────── Réception ─────────
@bp.route("/<int:order_id>/receive", methods=["POST"])
def receive(order_id):
    o = order_model.get(order_id)
    if not o:
        abort(404)
    f = request.form
    arrived = {int(x) for x in f.getlist("arrived")}
    to_stock = {int(x) for x in f.getlist("stock")}
    as_pcb = {int(x) for x in f.getlist("pcb")} if o["project_id"] else set()
    to_stock |= as_pcb & arrived                  # un PCB reconnu va forcément au stock

    def create(it):
        # « C'est le PCB de <projet> » : la ligne va sur la fiche PCB nu du projet, pas sur une fiche générique
        if it["id"] in as_pcb:
            from app.models import pcb as pcb_model
            return pcb_model.ensure(o["project_id"])
        return order_service.create_component_for(it, o["vendor"])
    res = order_model.receive(order_id, arrived, to_stock, create)
    if not res or not res["lines"]:
        flash("Coche au moins une ligne arrivée.", "warning")
        return redirect(url_for("orders.index", id=order_id))
    msg = f"{res['lines']} ligne{'s' if res['lines'] > 1 else ''} réceptionnée{'s' if res['lines'] > 1 else ''}"
    if res["pieces"]:
        msg += f" · +{res['pieces']} pièces dans le stock"
    if res["created"]:
        msg += f" · {len(res['created'])} nouvelle{'s' if len(res['created']) > 1 else ''} fiche{'s' if len(res['created']) > 1 else ''}"
    flash(msg + ".", "success")
    if f.get("labels") and res["created"]:
        return redirect(url_for("labels.print_page", ids=",".join(map(str, res["created"]))))
    if f.get("place") and res["stocked"]:
        return redirect(url_for("rangement.index"))
    return redirect(url_for("orders.index", id=order_id, scope="open" if not order_model.get(order_id)["received"] else "done"))


@bp.route("/<int:order_id>/pcb", methods=["POST"])
def add_pcb(order_id):
    """Ajoute à la commande une ligne « PCB <projet> » : à la réception, les PCB entrent au stock comme le reste."""
    from app.models import pcb as pcb_model
    o = order_model.get(order_id)
    if not o or not o["project_id"]:
        abort(404)
    qty = max(1, min(10000, request.form.get("qty", type=int) or 5))
    cid = pcb_model.ensure(o["project_id"])
    comp = comp_model.get(cid)
    order_model.add_items(order_id, [{"component_id": cid, "part": "PCB", "description": comp["description"], "quantity": qty}])
    flash(f"Ligne ajoutée : {qty} × {comp['description']}.", "success")
    return redirect(url_for("orders.index", id=order_id))


@bp.route("/<int:order_id>/unreceive", methods=["POST"])
def unreceive(order_id):
    removed = order_model.unreceive(order_id)
    flash(f"Réception annulée{f' · {removed} pièces retirées du stock' if removed else ''}.", "success")
    return redirect(url_for("orders.index", id=order_id))


@bp.route("/<int:order_id>/archive", methods=["POST"])
def archive(order_id):
    o = order_model.get(order_id)
    if o:
        order_model.archive(order_id, not o["archived"])
    return redirect(url_for("orders.index", scope=request.form.get("scope") or "open"))


@bp.route("/<int:order_id>/delete", methods=["POST"])
def delete(order_id):
    order_model.delete(order_id)
    flash("Commande supprimée.", "success")
    return redirect(url_for("orders.index"))


# ───────── Saisie ─────────
def _form_context(order=None, lines=None, source=None, notice=None):
    o = order or {}
    return dict(
        order=o, lines_json=json.dumps(lines or [], ensure_ascii=False), source=source, notice=notice,
        vendors=[_vendor(v) for v in order_model.VENDORS], projects=proj_model.list_all(),
        cart_columns={s.name: s.cart_column for s in registry.SUPPLIERS} | {"JLCPCB": registry.get("lcsc").cart_column},
        today=date.today().isoformat(), vendor_refs=list(order_service.VENDOR_REF),
        boards=request.args.get("boards", type=int) or 1,
        project_id=request.args.get("project", type=int), block=_block_ref())


def _block_ref():
    b = block_model.get(request.args.get("block", type=int) or 0) if request.args.get("source") == "block" else None
    return {"id": b["id"], "name": b["name"]} if b else None


@bp.route("/new")
def new():
    vendor = request.args.get("vendor") or "LCSC"
    source = request.args.get("source") or "manual"
    lines = []
    if source == "reorder":
        lines = order_service.lines_from_reorder(vendor)
    elif source == "project" and request.args.get("project", type=int):
        lines = order_service.lines_from_project(request.args.get("project", type=int),
                                                 max(1, request.args.get("boards", type=int) or 1), vendor)
    elif source == "block" and request.args.get("block", type=int):
        lines = order_service.lines_from_block(request.args.get("block", type=int), vendor)
    elif source == "kicad" and request.args.get("project", type=int):
        lines = order_service.lines_from_kicad(request.args.get("project", type=int), vendor,
                                               request.args.get("boards", type=int) or 1)
    ctx = _form_context({"vendor": vendor, "project_id": request.args.get("project", type=int) if source in ("project", "kicad") else None},
                        lines, source)
    return render_template("orders/form.html", **ctx)


@bp.route("/new/csv", methods=["POST"])
def new_csv():
    f = request.files.get("file")
    lines, msg = (order_service.lines_from_csv(f.read()) if f and f.filename else (None, "Choisis un fichier CSV."))
    vendor = request.form.get("vendor") or "LCSC"
    ctx = _form_context({"vendor": vendor}, lines or [], "csv",
                        {"ok": lines is not None, "text": msg, "file": f.filename if f else ""})
    return render_template("orders/form.html", **ctx)


@bp.route("/api/line")
def api_line():
    return jsonify(order_service.lookup_line(request.args.get("q"), request.args.get("vendor") or "LCSC"))


def _read_form():
    f = request.form
    data = {"vendor": f.get("vendor") or "Autre", "order_number": f.get("order_number", "").strip(),
            "tracking_number": f.get("tracking_number", "").strip().replace(" ", ""),
            "project_id": f.get("project_id", type=int), "url": f.get("url", "").strip(),
            "notes": f.get("notes", "").strip(), "ordered_at": f.get("ordered_at") or date.today().isoformat(),
            "shipping": (f.get("shipping") or "0").replace(",", ".")}
    try:
        data["shipping"] = max(0.0, float(data["shipping"]))
    except ValueError:
        data["shipping"] = 0.0
    try:
        lines = json.loads(f.get("lines") or "[]")
    except ValueError:
        lines = []
    clean = []
    for ln in lines if isinstance(lines, list) else []:
        try:
            price = float(str(ln.get("unit_price")).replace(",", ".")) if ln.get("unit_price") not in (None, "") else None
        except ValueError:
            price = None
        if ln.get("part") or ln.get("description") or ln.get("component_id"):
            clean.append({"component_id": ln.get("component_id") or None, "part": str(ln.get("part") or "")[:80],
                          "description": str(ln.get("description") or "")[:300],
                          "quantity": max(1, int(ln.get("quantity") or 1)), "unit_price": price})
    return data, clean


@bp.route("/save", methods=["POST"])
def save():
    data, lines = _read_form()
    if not (data["order_number"] or data["tracking_number"] or lines):
        flash("Ajoute au moins une ligne, un n° de commande ou un n° de suivi.", "warning")
        return render_template("orders/form.html", **_form_context(data, lines, "manual"))
    oid = order_model.create(data)
    order_model.add_items(oid, lines)
    _start_tracking(oid)
    flash(f"Commande {data['vendor']} enregistrée · {len(lines)} ligne{'s' if len(lines) > 1 else ''}.", "success")
    return redirect(url_for("orders.index", id=oid))


@bp.route("/<int:order_id>/edit", methods=["GET", "POST"])
def edit(order_id):
    o = order_model.get(order_id)
    if not o:
        abort(404)
    if request.method == "POST":
        data, lines = _read_form()
        order_model.update(order_id, data)
        order_model.replace_items(order_id, lines)
        _start_tracking(order_id)
        flash("Commande mise à jour.", "success")
        return redirect(url_for("orders.index", id=order_id))
    pending = [{"component_id": it["component_id"], "part": it["part"], "description": it["stock_description"] or it["description"],
                "quantity": it["quantity"], "unit_price": it["unit_price"], "kind": "stock" if it["component_id"] else "new",
                "why": f"{it['stock_qty']} en stock" if it["component_id"] else "pas encore dans ton stock"}
               for it in order_model.items(order_id) if not it["received"]]
    received = sum(1 for it in order_model.items(order_id) if it["received"])
    return render_template("orders/form.html", **_form_context(dict(o), pending, "edit"), received_count=received)


def _start_tracking(order_id):
    """Inscrit le n° de suivi tout de suite ; une erreur réseau ne bloque pas l'enregistrement."""
    try:
        order_service.sync_tracking(order_id=order_id, force=True)
    except Exception:
        pass
