"""Page d'accueil : ce qui t'attend maintenant (reprendre, à faire, en route), projets en cours,
activité récente, et la grande recherche (suggestions live : composants, cases, projets)."""
import json
import os
from datetime import date, datetime

from flask import Blueprint, render_template, request, jsonify, url_for

from app.controllers.orders import order_view
from app.controllers.projects import STATUS_COLORS
from app.database import get_db
from app.models import component as comp_model
from app.models import label_model
from app.models import order as order_model
from app.models import project as proj_model
from app.models.storage import LABEL_SQL
from app.services.suppliers import registry

bp = Blueprint("home", __name__)

ACTIVE = ("wip", "ordered", "assembled", "testing")           # projets « en cours »
PHASES = [("pick", "Kit"), ("solder", "Souder"), ("check", "Contrôler"), ("done", "Clore")]
JOURS = ["lun.", "mar.", "mer.", "jeu.", "ven.", "sam.", "dim."]
MOIS = ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août",
        "septembre", "octobre", "novembre", "décembre"]
JOURS_LONGS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]


def _plural(n, word, plural=None):
    return f"{n} {word if n == 1 else (plural or word + 's')}"


def _day(ts):
    """« aujourd'hui », « hier », « mer. » (cette semaine) ou « 12/11 »."""
    try:
        d = datetime.fromisoformat((ts or "")[:19]).date()
    except ValueError:
        return ""
    n = (date.today() - d).days
    if n <= 0:
        return "aujourd'hui"
    if n == 1:
        return "hier"
    return JOURS[d.weekday()] if n < 7 else f"{d:%d/%m}"


def _assemblies():
    """Assemblages non clos, le plus récent d'abord, avec leur avancement (pièces soudées / à souder)."""
    rows = get_db().execute("""
        SELECT a.*, p.name, p.revision FROM assembly_sessions a JOIN projects p ON p.id = a.project_id
        WHERE a.finished_at IS NULL ORDER BY COALESCE(NULLIF(a.updated_at, ''), a.started_at) DESC""").fetchall()
    out = []
    for r in rows:
        try:
            prog = json.loads(r["progress"] or "{}")
        except ValueError:
            prog = {}
        done = sum(len(refs) for boards in (prog.get("done") or {}).values() for refs in boards.values())
        per_board = sum(b["quantity"] or 1 for b in proj_model.bom(r["project_id"]))
        total = per_board * (r["boards"] or 1)
        phase = r["phase"] if r["phase"] in dict(PHASES) else "pick"
        idx = [k for k, _ in PHASES].index(phase)
        out.append({
            "project_id": r["project_id"], "name": r["name"], "revision": r["revision"], "boards": r["boards"] or 1,
            "done": min(done, total), "total": total, "pct": round(100 * done / total) if total else 0,
            "next": ((prog.get("cursor") or {}).get("ref") or "").upper(),
            "minutes": (r["active_seconds"] or 0) // 60,
            "steps": [{"label": lbl, "state": "done" if i < idx else ("on" if i == idx else "")}
                      for i, (_, lbl) in enumerate(PHASES)],
        })
    return out


def _projects(skip):
    """Projets en cours (sauf ceux déjà dans « Reprendre »), le plus récemment modifié d'abord."""
    rows = [p for p in proj_model.list_all()
            if p["status"] in ACTIVE and (p["kind"] or "board") != "system" and p["id"] not in skip]
    names = dict(proj_model.STATUSES)
    return [{"p": p, "m": proj_model.metrics(p["id"]), "cover": proj_model.cover(p["id"]) is not None,
             "status": names.get(p["status"], p["status"]), "color": STATUS_COLORS.get(p["status"], "var(--text-3)")}
            for p in rows[:6]]


def _todo(orders):
    """Ce qui demande une action, dans l'ordre où on s'en occupe. Une ligne n'apparaît que si elle a lieu d'être."""
    db = get_db()
    one = lambda sql, *a: db.execute(sql, a).fetchone()
    items = []

    for v in orders:
        if v["can_receive"]:
            items.append({"tone": "ok", "icon": "download", "title": f"Colis {v['vendor']['name']} arrivé",
                          "sub": _plural(v["n_lines"] or 0, "ligne") + (f" · {v['project']}" if v["project"] else ""),
                          "act": "Réceptionner", "url": url_for("orders.index", id=v["id"])})

    b = one("SELECT COUNT(*) AS n, SUM(qty) AS q, MIN(created_at) AS since FROM bench")
    if b["n"]:
        items.append({"tone": "acc", "icon": "grid", "title": f"{_plural(b['q'] or 0, 'pièce')} sur l'établi",
                      "sub": f"{_plural(b['n'], 'référence')} · sur l'établi depuis {_day(b['since'])}",
                      "act": "Remettre", "url": url_for("rangement.index") + "#etabli"})

    unplaced = db.execute("""SELECT c.description FROM components c
                             WHERE c.quantity > 0 AND NOT EXISTS (SELECT 1 FROM cells x WHERE x.component_id = c.id)
                             ORDER BY c.created_at DESC""").fetchall()
    if unplaced:
        first = unplaced[0]["description"] or ""
        items.append({"tone": "acc", "icon": "box", "title": _plural(len(unplaced), "fiche") + " sans case",
                      "sub": first + (f" et {len(unplaced) - 1} autre{'s' if len(unplaced) > 2 else ''}" if len(unplaced) > 1 else ""),
                      "act": "Ranger", "url": url_for("rangement.index") + "#ranger"})

    # Étiquettes : seulement les fiches récentes jamais imprimées (pas tout l'historique du stock).
    recent = {r[0] for r in db.execute("SELECT id FROM components WHERE created_at >= datetime('now', 'localtime', '-30 days')")}
    to_print = [i for i in label_model.never_printed_ids() if i in recent]
    if to_print:
        items.append({"tone": "", "icon": "tag", "title": _plural(len(to_print), "étiquette") + " à imprimer",
                      "sub": "fiches créées ces 30 derniers jours", "act": "Imprimer",
                      "url": url_for("labels.print_page", ids=",".join(map(str, to_print)))})

    low = db.execute("""SELECT c.id FROM components c
                        WHERE c.quantity <= 0 OR (c.min_stock > 0 AND c.quantity <= c.min_stock)""").fetchall()
    if low:
        ids = [r[0] for r in low]
        ph = ",".join("?" * len(ids))
        used = one(f"""SELECT COUNT(DISTINCT b.component_id) AS n FROM project_bom b JOIN projects p ON p.id = b.project_id
                       WHERE p.status IN ({",".join("?" * len(ACTIVE))}) AND b.component_id IN ({ph})""", *ACTIVE, *ids)["n"]
        items.append({"tone": "warn", "icon": "alert", "title": _plural(len(ids), "stock bas", "stocks bas"),
                      "sub": f"dont {used} utilisé{'s' if used > 1 else ''} par tes projets en cours" if used else "aucun ne bloque un projet en cours",
                      "act": "Réappro", "url": url_for("stock.reorder")})
    return items


def _on_the_way(orders):
    out = []
    for v in orders:
        if not v["can_receive"]:
            out.append({"vendor": v["vendor"], "status": v["status"], "eta": v["eta"], "eta_lbl": v["eta_lbl"],
                        "what": v["project"] or _plural(v["n_lines"] or 0, "ligne"),
                        "url": url_for("orders.index", id=v["id"]), "track": v["track_url"]})
    return out[:3]


def _watch():
    rows = get_db().execute("""SELECT a.component_id, a.message, c.description, c.quantity FROM price_alerts a
                               JOIN components c ON c.id = a.component_id
                               WHERE a.seen = 0 ORDER BY a.created_at DESC LIMIT 2""").fetchall()
    return [dict(r) for r in rows]


def _activity():
    """Derniers mouvements de stock (14 jours), avec la case de la pièce."""
    rows = get_db().execute("""SELECT m.component_id, m.type, m.quantity, m.note, m.created_at, c.description
                               FROM stock_movements m JOIN components c ON c.id = m.component_id
                               WHERE m.created_at >= datetime('now', 'localtime', '-14 days')
                               ORDER BY m.created_at DESC, m.id DESC LIMIT 7""").fetchall()
    locs = comp_model.locations_for({r["component_id"] for r in rows})
    return [{"cid": r["component_id"], "sign": "+" if r["type"] == "in" else "−", "qty": r["quantity"],
             "inout": "in" if r["type"] == "in" else "out", "what": r["description"] or "", "note": r["note"] or "",
             "when": _day(r["created_at"]), "where": (locs.get(r["component_id"]) or {}).get("label", "")}
            for r in rows]


def _stats():
    r = get_db().execute("""SELECT COUNT(*) AS refs, COALESCE(SUM(quantity), 0) AS pieces,
                                   COALESCE(SUM(quantity * unit_price), 0) AS value FROM components""").fetchone()
    return dict(r)


@bp.route("/")
def index():
    now = datetime.now()
    assemblies = _assemblies()
    orders = [order_view(o) for o in order_model.list_orders("open")]
    todo = _todo(orders)
    return render_template(
        "home/index.html",
        hello=f"{'Bonsoir' if now.hour >= 18 else 'Bonjour'} · {JOURS_LONGS[now.weekday()]} {now.day} {MOIS[now.month - 1]}",
        assemblies=assemblies, projects=_projects({a["project_id"] for a in assemblies[:1]}),
        todo=todo, on_the_way=_on_the_way(orders), watch=_watch(), activity=_activity(), stats=_stats())


@bp.route("/api/search")
def api_search():
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        return jsonify({"components": [], "projects": [], "cells": []})
    db = get_db()
    like = f"%{q}%"

    # Recherche dans la description, le MPN, le fabricant et toutes les réf. fournisseur ;
    # une réf. fournisseur exacte passe en tête.
    refs = [f"c.{f}" for f in registry.FIELDS]
    text = ["c.description", *refs, "c.mpn", "c.manufacturer"]
    comp_rows = db.execute(f"""
        SELECT c.id, c.description, c.package, c.quantity, c.image_path, {', '.join(refs)},
               cat.full_path AS category
        FROM components c LEFT JOIN categories cat ON cat.id = c.category_id
        WHERE {' OR '.join(f'{col} LIKE ?' for col in text)}
        ORDER BY CASE WHEN UPPER(c.lcsc_part_number) = ? OR {' OR '.join(f'{col} = ?' for col in refs[1:])}
                 THEN 0 ELSE 1 END, c.description
        LIMIT 8
    """, (*[like] * len(text), q.upper(), *[q] * (len(refs) - 1))).fetchall()

    proj_rows = db.execute("""
        SELECT id, name, status FROM projects
        WHERE name LIKE ? OR description LIKE ?
        ORDER BY updated_at DESC LIMIT 4
    """, (like, like)).fetchall()

    # Une case tapée telle quelle (« A3 », « AT-B12 ») : ce qu'elle contient.
    cell_rows = db.execute(f"""
        SELECT {LABEL_SQL} AS label, t.name AS tray, x.id, x.description, x.quantity
        FROM cells c JOIN trays t ON t.id = c.tray_id JOIN storages s ON s.id = t.storage_id
        JOIN components x ON x.id = c.component_id
        WHERE UPPER({LABEL_SQL}) = ? OR UPPER(t.code || c.idx) = ? LIMIT 4""", (q.upper(), q.upper())).fetchall()

    locs = comp_model.locations_for([r["id"] for r in comp_rows])
    components = []
    for r in comp_rows:
        ref = registry.first_ref(r)[1]
        img = ("/media/" + os.path.basename(r["image_path"])) if r["image_path"] else None
        components.append({
            "id": r["id"], "description": r["description"] or ref, "ref": ref,
            "package": r["package"] or "", "quantity": r["quantity"],
            "image": img, "category": r["category"] or "", "where": (locs.get(r["id"]) or {}).get("label", ""),
        })
    names = dict(proj_model.STATUSES)
    projects = [{"id": r["id"], "name": r["name"], "status": names.get(r["status"], r["status"])} for r in proj_rows]
    cells = [{"label": r["label"], "tray": r["tray"] or "", "id": r["id"], "description": r["description"] or "",
              "quantity": r["quantity"]} for r in cell_rows]
    return jsonify({"components": components, "projects": projects, "cells": cells})
