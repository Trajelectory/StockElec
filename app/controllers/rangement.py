"""Rangement Gridfinity : tous les plateaux sont rendus en une fois (bascule
côté client, sans rechargement) pour permettre la recherche à travers tous
les plateaux et une navigation instantanée entre onglets — comme les autres
pages de l'appli, le popup d'assignation reste server-side pour la liste des
composants, mais la grille elle-même vit entièrement côté client une fois
chargée.
"""
import os
from flask import Blueprint, render_template, request, jsonify, url_for
from app.icons import category_icon
from app.services.colors import row_color
from app.database import get_db

from app.models import storage as storage_model

bp = Blueprint("rangement", __name__)


def _enrich_palette(pal):
    out = []
    for c in pal:
        d = dict(c)
        icon = category_icon(c["category_path"], c["description"])
        d["icon_img"] = url_for("static", filename="img/categories/" + icon + ".png")
        d["img"] = ("/media/" + os.path.basename(c["image_path"])) if c["image_path"] else d["icon_img"]
        d["color"] = row_color(c)
        qty = c["quantity"] or 0
        mn = (c["min_stock"] if "min_stock" in c.keys() else 0) or 0
        d["state"] = "out" if qty <= 0 else ("low" if mn > 0 and qty <= mn else "ok")
        out.append(d)
    return out


@bp.route("/rangement")
def index():
    storages = storage_model.storages()
    sid = request.args.get("storage")
    storage = next((s for s in storages if str(s["id"]) == str(sid)), None) \
        or storage_model.default_storage()
    trays = storage_model.trays(storage["id"])
    assignments, sizes = storage_model.layout(storage["id"])
    enriched = _enrich_palette(storage_model.palette())
    comps_by_id = {c["id"]: c for c in enriched}

    active = (request.args.get("tray") or "").strip()
    codes = [t["code"] for t in trays]
    if active not in codes:
        active = codes[0] if codes else ""

    # grille + stats pour CHAQUE plateau (tous rendus, bascule côté client)
    grids, tray_stats = [], {}
    for t in trays:
        code, cols, rows = t["code"], t["cols"], t["rows"]
        absorbed = storage_model.absorbed_cells(code, cols, rows, sizes)
        filled = sum(1 for k, v in assignments.items()
                    if k.startswith(code) and k[len(code):].isdigit() and v)
        # une case multi-unités compte pour une seule case
        tray_stats[code] = {"filled": filled, "total": cols * rows - len(absorbed)}
        grids.append({
            "tray": t, "code": code, "cols": cols, "rows": rows, "absorbed": absorbed,
        })

    top_cats = []
    for c in enriched:
        if c["category_path"]:
            top = c["category_path"].split(" / ")[0]
            if top not in top_cats:
                top_cats.append(top)

    # Les autres meubles : ce qui y est rangé ne doit pas apparaître « à ranger » ici.
    elsewhere = storage_model.elsewhere(storage["id"])
    placed = {int(v) for v in assignments.values() if v} | set(elsewhere)
    n_placed = len(placed & set(comps_by_id))
    n_total = len(enriched)

    # Calques « Utilisation » et « Projet », légende des catégories, compteur des stocks bas du meuble
    db = get_db()
    usage = {str(r["component_id"]): r["n"] for r in db.execute(
        """SELECT component_id, SUM(quantity) AS n FROM stock_movements
            WHERE type = 'out' AND created_at >= datetime('now', '-365 days') GROUP BY component_id""")}
    projects = []
    for p in db.execute("""SELECT p.id, p.name, p.revision FROM projects p
                            WHERE EXISTS (SELECT 1 FROM project_bom b WHERE b.project_id = p.id AND b.component_id IS NOT NULL)
                            ORDER BY p.updated_at DESC LIMIT 60"""):
        ids = [r[0] for r in db.execute("SELECT DISTINCT component_id FROM project_bom WHERE project_id = ? AND component_id IS NOT NULL", (p["id"],))]
        projects.append({"id": p["id"], "name": p["name"] + (f" {p['revision']}" if p["revision"] else ""), "comps": ids})
    here = {int(v) for v in assignments.values() if v}
    legend, seen = [], set()           # les couleurs telles qu'on les voit sur les bacs (une par catégorie)
    for c in enriched:
        path = c["category_path"] or ""
        if c["id"] in here and path and path not in seen:
            seen.add(path)
            legend.append({"name": path.split(" / ")[-1], "full": path, "color": c["color"]})
    legend.sort(key=lambda x: x["full"])
    legend = legend[:14]
    n_low = sum(1 for c in enriched if c["id"] in here and c["state"] != "ok")
    tray_cats = {}
    for k, v in assignments.items():
        comp = comps_by_id.get(int(v)) if v else None
        code = "".join(ch for ch in k if ch.isalpha())
        if comp:
            tray_cats.setdefault(code, [])
            if comp["color"] not in tray_cats[code] and len(tray_cats[code]) < 5:
                tray_cats[code].append(comp["color"])

    return render_template(
        "rangement/index.html", bench=_bench(), usage=usage, projects=projects, legend=legend, n_low=n_low, tray_cats=tray_cats,
        storage=storage, storages=storages, storage_stats=storage_model.storage_stats(),
        icons=storage_model.ICONS, elsewhere=elsewhere, trays=trays, active=active,
        grids=grids, assignments=assignments, sizes=sizes, tray_stats=tray_stats,
        comps_by_id=comps_by_id, palette=enriched, top_cats=sorted(top_cats),
        n_placed=n_placed, n_total=n_total, n_unplaced=n_total - n_placed,
        led_on=bool(dict(storage).get("led_ip")),
    )


@bp.route("/rangement/save", methods=["POST"])
def save():
    storages = storage_model.storages()
    data = request.get_json(silent=True) or {}
    sid = data.get("storage_id")
    storage = next((s for s in storages if str(s["id"]) == str(sid)), None) or storage_model.default_storage()
    assignments = data.get("assignments") or {}
    sizes = data.get("sizes") or {}
    storage_model.save_layout(storage["id"], assignments, sizes)
    return jsonify({"ok": True})


@bp.route("/rangement/trays/apply", methods=["POST"])
def trays_apply():
    """Applique en une fois : plateaux modifiés/ajoutés/supprimés, depuis le
    panneau « Gérer les plateaux » (pas de rechargement entre chaque geste)."""
    storages = storage_model.storages()
    data = request.get_json(silent=True) or {}
    sid = data.get("storage_id")
    storage = next((s for s in storages if str(s["id"]) == str(sid)), None) or storage_model.default_storage()

    for tray_id in data.get("deleted", []):
        try:
            storage_model.delete_tray(int(tray_id))
        except (TypeError, ValueError):
            pass

    errors = []
    for row in data.get("trays", []):
        tray_id = row.get("tray_id")
        code = (row.get("code") or "").strip().upper()
        name = (row.get("name") or "").strip()
        cols, rows = row.get("cols"), row.get("rows")
        if tray_id:
            storage_model.update_tray(int(tray_id), name, cols, rows, row.get("color"))
        else:
            _, error = storage_model.create_tray(storage["id"], code, name, cols, rows)
            if error:
                errors.append(error)

    if errors:
        return jsonify({"ok": False, "error": " · ".join(errors)}), 400
    return jsonify({"ok": True})


@bp.route("/rangement/storages/apply", methods=["POST"])
def storages_apply():
    """Panneau « Gérer les meubles » : ajouts, renommages, préfixes et suppressions en une fois."""
    data = request.get_json(silent=True) or {}
    deleted = [str(x) for x in data.get("deleted") or []]
    errors = storage_model.apply_storages(data.get("storages") or [], deleted)
    if errors:
        return jsonify({"ok": False, "error": " · ".join(errors)}), 400
    return jsonify({"ok": True})


@bp.route("/rangement/composant/<int:component_id>")
def component_info(component_id):
    """Panneau de droite : projets qui utilisent le composant et dernières entrées / sorties."""
    db = get_db()
    projects = [{"name": r["name"] + (f" {r['revision']}" if r["revision"] else ""), "qty": r["q"],
                 "url": url_for("projects.detail", project_id=r["id"])}
                for r in db.execute("""SELECT p.id, p.name, p.revision, SUM(b.quantity) AS q FROM project_bom b
                                        JOIN projects p ON p.id = b.project_id WHERE b.component_id = ?
                                        GROUP BY p.id ORDER BY p.updated_at DESC LIMIT 6""", (component_id,))]
    history = [{"type": r["type"], "qty": r["quantity"], "note": r["note"] or "", "date": (r["created_at"] or "")[:10]}
               for r in db.execute("""SELECT type, quantity, note, created_at FROM stock_movements
                                       WHERE component_id = ? ORDER BY id DESC LIMIT 5""", (component_id,))]
    # sorties des 6 derniers mois (du plus ancien au plus récent) et prévision du seuil
    months = []
    for k in range(5, -1, -1):
        r = db.execute("""SELECT COALESCE(SUM(quantity), 0) FROM stock_movements WHERE component_id = ? AND type = 'out'
                          AND created_at >= datetime('now', 'start of month', ?) AND created_at < datetime('now', 'start of month', ?)""",
                       (component_id, f"{-k:+d} months", f"{1 - k:+d} months")).fetchone()[0]
        months.append(r)
    c = db.execute("SELECT quantity, min_stock FROM components WHERE id = ?", (component_id,)).fetchone()
    out_180 = db.execute("""SELECT COALESCE(SUM(quantity), 0) FROM stock_movements WHERE component_id = ? AND type = 'out'
                            AND created_at >= datetime('now', '-180 days')""", (component_id,)).fetchone()[0]
    forecast = None
    if c and out_180:
        per_day = out_180 / 180
        forecast = max(0, round(((c["quantity"] or 0) - (c["min_stock"] or 0)) / per_day))
    return jsonify({"projects": projects, "history": history, "months": months, "out6": sum(months), "forecast_days": forecast})


# ───────── L'établi : ce qu'on a sorti pour travailler, et qu'on remettra en place ─────────
def _bench():
    return [dict(r) for r in get_db().execute(
        """SELECT b.id, b.component_id, b.qty, b.project, b.created_at,
                  c.description, c.package, c.lcsc_part_number AS lcsc
             FROM bench b JOIN components c ON c.id = b.component_id ORDER BY b.id""")]


@bp.route("/rangement/prendre", methods=["POST"])
def take():
    """Sort `qty` pièces du stock et les pose sur l'établi (fusionné avec une sortie du même composant)."""
    from app.models import component as comp_model
    d = request.get_json(silent=True) or {}
    try:
        cid, qty = int(d.get("component_id")), max(1, int(d.get("qty") or 1))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Paramètres invalides"}), 400
    row = comp_model.get(cid)
    if row is None:
        return jsonify({"ok": False, "error": "Composant introuvable"}), 404
    project = (str(d.get("project") or "")).strip()[:80]
    qty = min(qty, row["quantity"] or 0)
    if qty <= 0:
        return jsonify({"ok": False, "error": "Plus de pièces en stock."})
    comp_model.set_quantity(cid, row["quantity"] - qty, f"Pris pour {project}" if project else "Pris sur l'établi")
    db = get_db()
    cur = db.execute("SELECT id FROM bench WHERE component_id = ?", (cid,)).fetchone()
    if cur:
        db.execute("UPDATE bench SET qty = qty + ?, project = COALESCE(NULLIF(?, ''), project) WHERE id = ?", (qty, project, cur["id"]))
    else:
        db.execute("INSERT INTO bench(component_id, qty, project) VALUES(?,?,?)", (cid, qty, project))
    db.commit()
    return jsonify({"ok": True, "quantity": row["quantity"] - qty, "taken": qty, "bench": _bench()})


@bp.route("/rangement/etabli/remettre", methods=["POST"])
def bench_back():
    """Le composant est remis dans sa case ; `back` pièces non utilisées reviennent dans le stock."""
    from app.models import component as comp_model
    d = request.get_json(silent=True) or {}
    db = get_db()
    row = db.execute("SELECT * FROM bench WHERE id = ?", (d.get("id"),)).fetchone()
    if not row:
        return jsonify({"ok": True, "bench": _bench()})
    try:
        back = max(0, min(int(d.get("back") or 0), row["qty"]))
    except (TypeError, ValueError):
        back = 0
    qty = None
    if back:
        c = comp_model.get(row["component_id"])
        qty = (c["quantity"] or 0) + back
        comp_model.set_quantity(row["component_id"], qty, "Rendu de l'établi")
    db.execute("DELETE FROM bench WHERE id = ?", (row["id"],))
    db.commit()
    return jsonify({"ok": True, "quantity": qty, "component_id": row["component_id"], "bench": _bench()})
