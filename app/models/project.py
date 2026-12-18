"""Modèle « projets » : une carte que l'on fabrique.

Un projet porte une BOM (lignes reliées au stock), des pièces jointes
(Gerber, CPL, BOM, photos…) et des métriques de faisabilité.
"""
import json
import os
import re

from app.database import get_db
from app.services.suppliers import registry
from app.models.storage import LABEL_SQL

STATUSES = [
    ("idea", "Idée"), ("wip", "En cours"), ("ordered", "Commandé"),
    ("assembled", "Assemblé"), ("testing", "En test"), ("validated", "Validé"),
    ("failed", "Échec"), ("archived", "Archivé"),
]
FILE_KINDS = [
    ("gerber", "Gerber"), ("cpl", "Placement (CPL)"), ("bom", "BOM"),
    ("schematic", "Schéma"), ("pcb", "PCB (.kicad_pcb)"), ("photo", "Photo"), ("other", "Autre"),
]


# ── Projets ───────────────────────────────────────────────────────────
def list_all():
    return get_db().execute("SELECT * FROM projects ORDER BY updated_at DESC").fetchall()


def get(pid):
    return get_db().execute("SELECT * FROM projects WHERE id = ?", (pid,)).fetchone()


def create(data):
    db = get_db()
    cur = db.execute(
        "INSERT INTO projects (name, revision, status, description, repo_url, order_url, "
        "order_number, tracking_number, notes) VALUES (?,?,?,?,?,?,?,?,?)",
        (data.get("name") or "Sans nom", data.get("revision", ""), data.get("status", "idea"),
         data.get("description", ""), data.get("repo_url", ""), data.get("order_url", ""),
         data.get("order_number", ""), data.get("tracking_number", ""), data.get("notes", "")))
    db.commit()
    return cur.lastrowid


def update(pid, data):
    db = get_db()
    db.execute(
        "UPDATE projects SET name=?, revision=?, status=?, description=?, repo_url=?, "
        "order_url=?, order_number=?, tracking_number=?, notes=?, updated_at=datetime('now') WHERE id=?",
        (data.get("name") or "Sans nom", data.get("revision", ""), data.get("status", "idea"),
         data.get("description", ""), data.get("repo_url", ""), data.get("order_url", ""),
         data.get("order_number", ""), data.get("tracking_number", ""), data.get("notes", ""), pid))
    db.commit()


def touch(pid):
    db = get_db()
    db.execute("UPDATE projects SET updated_at=datetime('now') WHERE id=?", (pid,))
    db.commit()


def delete(pid):
    db = get_db()
    db.execute("DELETE FROM projects WHERE id=?", (pid,))
    db.commit()


# ── Historique ────────────────────────────────────────────────────────
# kind : create | status | bom | build | file | reserve | revision
def log(pid, kind, message):
    db = get_db()
    db.execute("INSERT INTO project_events (project_id, kind, message) VALUES (?,?,?)", (pid, kind, message))
    db.commit()


def events(pid, limit=100):
    return get_db().execute(
        "SELECT * FROM project_events WHERE project_id=? ORDER BY created_at DESC, id DESC LIMIT ?",
        (pid, limit)).fetchall()


def last_build(pid):
    return get_db().execute(
        "SELECT * FROM project_events WHERE project_id=? AND kind='build' ORDER BY created_at DESC, id DESC LIMIT 1",
        (pid,)).fetchone()


# ── Pièces jointes ────────────────────────────────────────────────────
def add_file(pid, kind, filename, path, size):
    db = get_db()
    cur = db.execute(
        "INSERT INTO project_files (project_id, kind, filename, path, size) VALUES (?,?,?,?,?)",
        (pid, kind, filename, path, size))
    db.commit()
    touch(pid)
    return cur.lastrowid


def files(pid):
    return get_db().execute(
        "SELECT * FROM project_files WHERE project_id=? ORDER BY created_at DESC", (pid,)).fetchall()


def get_file(fid):
    return get_db().execute("SELECT * FROM project_files WHERE id=?", (fid,)).fetchone()


def delete_file(fid):
    db = get_db()
    row = get_file(fid)
    db.execute("DELETE FROM project_files WHERE id=?", (fid,))
    db.commit()
    return row


def set_cpl_offset(fid, x, y):
    db = get_db()
    db.execute("UPDATE project_files SET cpl_offset_x=?, cpl_offset_y=? WHERE id=?",
               (float(x or 0), float(y or 0), fid))
    db.commit()


def get_cpl_placed(fid):
    f = get_file(fid)
    if not f:
        return set()
    try:
        return set(json.loads(f["cpl_placed"] or "[]"))
    except (TypeError, ValueError):
        return set()


def set_cpl_placed(fid, designator, placed):
    db = get_db()
    cur = get_cpl_placed(fid)
    designator = (designator or "").strip().upper()
    if not designator:
        return cur
    if placed:
        cur.add(designator)
    else:
        cur.discard(designator)
    db.execute("UPDATE project_files SET cpl_placed=? WHERE id=?", (json.dumps(sorted(cur)), fid))
    db.commit()
    return cur


def reset_cpl_placed(fid):
    db = get_db()
    db.execute("UPDATE project_files SET cpl_placed='[]' WHERE id=?", (fid,))
    db.commit()


# ── BOM ───────────────────────────────────────────────────────────────
def set_bom(pid, lines):
    db = get_db()
    db.execute("DELETE FROM project_bom WHERE project_id=?", (pid,))
    for ln in lines:
        db.execute(
            "INSERT INTO project_bom (project_id, designator, value, package, mpn, lcsc, "
            "quantity, component_id, comment) VALUES (?,?,?,?,?,?,?,?,?)",
            (pid, ln.get("designator", ""), ln.get("value", ""), ln.get("package", ""),
             ln.get("mpn", ""), ln.get("lcsc", ""), int(ln.get("quantity") or 1),
             ln.get("component_id"), ln.get("comment", "")))
    db.commit()
    touch(pid)


def bom(pid):
    return get_db().execute("""
        SELECT b.*, c.quantity AS stock_qty, c.description AS comp_desc,
               c.image_path AS comp_img, c.unit_price AS unit_price,
               c.lcsc_part_number AS comp_lcsc
        FROM project_bom b LEFT JOIN components c ON c.id = b.component_id
        WHERE b.project_id=? ORDER BY b.id""", (pid,)).fetchall()


def clear_bom(pid):
    db = get_db()
    db.execute("DELETE FROM project_bom WHERE project_id=?", (pid,))
    db.commit()
    touch(pid)


def link_line(line_id, component_id):
    db = get_db()
    db.execute("UPDATE project_bom SET component_id=? WHERE id=?", (component_id, line_id))
    db.commit()


def auto_link(pid):
    """Relie les lignes non liées par réf LCSC puis MPN."""
    db = get_db()
    rows = db.execute(
        "SELECT * FROM project_bom WHERE project_id=? AND component_id IS NULL", (pid,)).fetchall()
    for r in rows:
        comp = None
        if r["lcsc"]:
            comp = db.execute("SELECT id FROM components WHERE lcsc_part_number=?", (r["lcsc"],)).fetchone()
        if not comp and r["mpn"]:
            comp = db.execute("SELECT id FROM components WHERE mpn=?", (r["mpn"],)).fetchone()
        if comp:
            db.execute("UPDATE project_bom SET component_id=? WHERE id=?", (comp["id"], r["id"]))
    db.commit()


def metrics(pid):
    rows = bom(pid)
    buildable = None
    missing = []
    cost = 0.0
    linked = 0
    for r in rows:
        qty = r["quantity"] or 1
        if r["component_id"] and r["stock_qty"] is not None:
            linked += 1
            can = r["stock_qty"] // qty if qty else 0
            buildable = can if buildable is None else min(buildable, can)
            if r["unit_price"]:
                cost += r["unit_price"] * qty
            if r["stock_qty"] < qty:
                missing.append({"line": r, "need": qty, "have": r["stock_qty"], "short": qty - r["stock_qty"]})
        else:
            buildable = 0
            missing.append({"line": r, "need": qty, "have": 0, "short": qty})
    low = sum(1 for m in missing if m["line"]["component_id"])
    return {"buildable": buildable or 0, "missing": missing, "lines": len(rows),
            "linked": linked, "cost_per_board": round(cost, 4),
            "ok": len(rows) - len(missing), "low": low, "absent": len(missing) - low}


def consume_stock(pid, boards):
    """Décrémente le stock pour fabriquer `boards` cartes."""
    from app.models import component as comp_model
    rows = bom(pid)
    if not rows:
        return False, "La BOM est vide."
    need_by = {}
    for r in rows:
        if not r["component_id"]:
            return False, "Des lignes de la BOM ne sont pas reliées au stock."
        need_by[r["component_id"]] = need_by.get(r["component_id"], 0) + (r["quantity"] or 1) * boards
    for cid, need in need_by.items():
        cur = comp_model.get(cid)
        if not cur or cur["quantity"] < need:
            return False, "Stock insuffisant pour cette quantité de cartes."
    for cid, need in need_by.items():
        cur = comp_model.get(cid)
        comp_model.set_quantity(cid, cur["quantity"] - need, f"Fabrication projet #{pid} ({boards} carte(s))")
    from app.models import pcb as pcb_model
    used = pcb_model.consume(pid, boards, f"Fabrication projet #{pid} ({boards} carte(s))")
    touch(pid)
    return True, f"{boards} carte(s) fabriquée(s) — stock décrémenté" + (f", {used} PCB nu{'s' if used > 1 else ''} utilisé{'s' if used > 1 else ''}." if used else ".")


_IMG_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp")


def cover(pid):
    """Première image uploadée du projet (couverture), ou None."""
    rows = get_db().execute(
        "SELECT * FROM project_files WHERE project_id=? ORDER BY created_at ASC, id ASC", (pid,)).fetchall()
    for r in rows:
        ext = os.path.splitext(r["filename"])[1].lower()
        if r["kind"] == "photo" or ext in _IMG_EXTS:
            return r
    return None


# ── Journal / cahier des charges (HTML riche) ─────────────────────────
def notebook(pid):
    r = get(pid)
    return (r["notebook"] if r and "notebook" in r.keys() else "") or ""


def save_notebook(pid, html):
    db = get_db()
    db.execute("UPDATE projects SET notebook=?, updated_at=datetime('now') WHERE id=?", (html, pid))
    db.commit()


def set_status(pid, status):
    valid = {v for v, _ in STATUSES}
    if status not in valid:
        return False
    db = get_db()
    db.execute("UPDATE projects SET status=?, updated_at=datetime('now') WHERE id=?", (status, pid))
    db.commit()
    return True


def duplicate(pid):
    """Clone un projet (champs + lignes BOM, sans les fichiers). Retourne le nouvel id."""
    src = get(pid)
    if not src:
        return None
    new_id = create({
        "name": (src["name"] or "Projet") + " (copie)",
        "revision": src["revision"], "status": "idea",
        "description": src["description"], "repo_url": src["repo_url"],
        "order_url": src["order_url"], "notes": src["notes"],
    })
    lines = get_db().execute("SELECT * FROM project_bom WHERE project_id=?", (pid,)).fetchall()
    if lines:
        set_bom(new_id, [dict(l) for l in lines])
    return new_id


def add_bom_line(pid, data):
    db = get_db()
    cur = db.execute(
        "INSERT INTO project_bom (project_id, designator, value, package, mpn, lcsc, "
        "quantity, component_id, comment) VALUES (?,?,?,?,?,?,?,?,?)",
        (pid, data.get("designator", ""), data.get("value", ""), data.get("package", ""),
         data.get("mpn", ""), data.get("lcsc", ""), int(data.get("quantity") or 1),
         data.get("component_id"), data.get("comment", "")))
    db.commit()
    touch(pid)
    return cur.lastrowid


def update_bom_line(line_id, data):
    db = get_db()
    qty = data.get("quantity")
    db.execute(
        "UPDATE project_bom SET designator=COALESCE(?,designator), value=COALESCE(?,value), "
        "quantity=COALESCE(?,quantity) WHERE id=?",
        (data.get("designator"), data.get("value"), int(qty) if qty else None, line_id))
    db.commit()


def unlink_line(line_id):
    db = get_db()
    db.execute("UPDATE project_bom SET component_id=NULL WHERE id=?", (line_id,))
    db.commit()


def delete_bom_line(line_id):
    db = get_db()
    db.execute("DELETE FROM project_bom WHERE id=?", (line_id,))
    db.commit()


def set_reserve(pid, reserve, boards):
    db = get_db()
    db.execute("UPDATE projects SET reserve=?, boards_planned=?, updated_at=datetime('now') WHERE id=?",
               (1 if reserve else 0, max(1, int(boards or 1)), pid))
    db.commit()


def reservations_summary():
    """Par composant réservé (projets reserve=1) : stock, réservé, dispo, projets, conflit."""
    rows = get_db().execute("""
        SELECT b.component_id AS cid, c.description AS descr, c.lcsc_part_number AS lcsc,
               c.quantity AS stock, SUM(b.quantity * p.boards_planned) AS reserved,
               GROUP_CONCAT(DISTINCT p.name) AS projects
        FROM project_bom b
        JOIN projects p ON p.id = b.project_id AND p.reserve = 1
        JOIN components c ON c.id = b.component_id
        WHERE b.component_id IS NOT NULL
        GROUP BY b.component_id
        ORDER BY (c.quantity - SUM(b.quantity * p.boards_planned)) ASC
    """).fetchall()
    out = []
    for r in rows:
        reserved = r["reserved"] or 0
        out.append({"cid": r["cid"], "descr": r["descr"], "lcsc": r["lcsc"],
                    "stock": r["stock"] or 0, "reserved": reserved,
                    "available": (r["stock"] or 0) - reserved,
                    "projects": [x for x in (r["projects"] or "").split(",") if x]})
    return out


def order_list(pid, boards):
    """Manques pour fabriquer `boards` cartes, agrégés par composant et groupés par fournisseur."""
    boards = max(1, int(boards or 1))
    lines = get_db().execute(f"""
        SELECT b.quantity AS perqty, b.component_id AS cid, c.description AS descr, c.quantity AS stock,
               {', '.join('c.' + f for f in registry.FIELDS)}
        FROM project_bom b LEFT JOIN components c ON c.id = b.component_id
        WHERE b.project_id = ?""", (pid,)).fetchall()
    agg, unlinked = {}, 0
    for r in lines:
        if not r["cid"]:
            unlinked += 1
            continue
        a = agg.setdefault(r["cid"], {"need": 0, "descr": r["descr"], "stock": r["stock"] or 0, "cid": r["cid"],
                                      **{f: r[f] for f in registry.FIELDS}})
        a["need"] += (r["perqty"] or 1) * boards
    short = [a for a in agg.values() if a["need"] > a["stock"]]
    groups = registry.group_items(short, lambda a: {"descr": a["descr"], "qty": a["need"] - a["stock"], "cid": a["cid"]})
    return {"groups": groups, "unlinked": unlinked, "total_items": sum(a["need"] - a["stock"] for a in short),
            "count": len(short)}


# ── Vue d'ensemble (page d'accueil des projets) ───────────────────────
ACTIVE = ("wip", "ordered", "assembled", "testing")


def search_index():
    """{project_id: texte} : noms, valeurs et références de la BOM, pour la recherche."""
    rows = get_db().execute("""
        SELECT b.project_id AS pid,
               GROUP_CONCAT(COALESCE(b.value,'') || ' ' || COALESCE(b.lcsc,'') || ' ' || COALESCE(b.mpn,'')
                            || ' ' || COALESCE(c.description,''), ' ') AS txt
        FROM project_bom b LEFT JOIN components c ON c.id = b.component_id
        GROUP BY b.project_id""").fetchall()
    return {r["pid"]: (r["txt"] or "").lower() for r in rows}


def overview(projects, metrics_by_id):
    """Ce qui demande de l'attention : projets prêts, pièces bloquantes, commande groupée, réservations."""
    db = get_db()
    active = [p for p in projects if p["status"] in ACTIVE]
    ready = [p for p in projects if p["status"] not in ("failed", "archived")
             and metrics_by_id[p["id"]]["buildable"] > 0 and metrics_by_id[p["id"]]["lines"]]

    # Besoin cumulé des projets actifs (cartes prévues), comparé une seule fois au stock.
    need, unlinked = {}, 0
    if active:
        ids = [p["id"] for p in active]
        rows = db.execute(f"""
            SELECT b.project_id AS pid, b.component_id AS cid, b.quantity AS q, p.boards_planned AS n,
                   c.quantity AS stock, c.unit_price AS price, c.description AS descr, b.value AS value
            FROM project_bom b JOIN projects p ON p.id = b.project_id
            LEFT JOIN components c ON c.id = b.component_id
            WHERE b.project_id IN ({','.join('?' * len(ids))})""", ids).fetchall()
        for r in rows:
            if not r["cid"]:
                unlinked += 1
                continue
            a = need.setdefault(r["cid"], {"need": 0, "stock": r["stock"] or 0, "price": r["price"] or 0,
                                           "descr": r["descr"] or r["value"] or "", "projects": set()})
            a["need"] += (r["q"] or 1) * max(1, r["n"] or 1)
            a["projects"].add(r["pid"])
    short = {cid: a for cid, a in need.items() if a["need"] > a["stock"]}
    cost = sum((a["need"] - a["stock"]) * a["price"] for a in short.values())
    top = max(short.values(), key=lambda a: (len(a["projects"]), a["need"] - a["stock"]), default=None)

    res = db.execute("""
        SELECT COUNT(DISTINCT p.id) AS projects, COALESCE(SUM(b.quantity * p.boards_planned), 0) AS pieces,
               COALESCE(SUM(b.quantity * p.boards_planned * COALESCE(c.unit_price, 0)), 0) AS value
        FROM projects p JOIN project_bom b ON b.project_id = p.id AND b.component_id IS NOT NULL
        LEFT JOIN components c ON c.id = b.component_id
        WHERE p.reserve = 1""").fetchone()
    return {
        "ready": ready, "active_count": len(active),
        "short_count": len(short), "unlinked": unlinked, "order_cost": round(cost, 2),
        "top_blocker": {"name": top["descr"], "projects": len(top["projects"])} if top else None,
        "reserved": {"projects": res["projects"], "pieces": res["pieces"], "value": round(res["value"], 2)},
    }


def grouped_shortage():
    """Manques cumulés des projets actifs, par composant (pour le CSV de commande groupée)."""
    rows = get_db().execute(f"""
        SELECT c.id AS cid, c.lcsc_part_number AS lcsc, c.mpn AS mpn, c.description AS descr,
               c.quantity AS stock, SUM(b.quantity * MAX(1, COALESCE(p.boards_planned, 1))) AS need
        FROM project_bom b JOIN projects p ON p.id = b.project_id
        JOIN components c ON c.id = b.component_id
        WHERE p.status IN ({','.join('?' * len(ACTIVE))})
        GROUP BY c.id HAVING need > COALESCE(c.quantity, 0)
        ORDER BY c.lcsc_part_number""", ACTIVE).fetchall()
    return [{"cid": r["cid"], "lcsc": r["lcsc"] or "", "mpn": r["mpn"] or "", "descr": r["descr"] or "",
             "qty": r["need"] - (r["stock"] or 0)} for r in rows]


# ── Page projet : lignes enrichies (emplacement, candidats) ───────────
def placements(component_ids):
    """{component_id: {loc: "ALX-C17" (nom affiché), cell: "C17" (dans son meuble), tray, storage…}}."""
    ids = [i for i in component_ids if i]
    if not ids:
        return {}
    rows = get_db().execute(f"""
        SELECT c.component_id AS cid, {LABEL_SQL} AS loc, t.code || c.idx AS cell, t.code AS tray,
               t.name AS tray_name, t.storage_id AS storage, c.idx AS idx
        FROM cells c JOIN trays t ON t.id = c.tray_id JOIN storages s ON s.id = t.storage_id
        WHERE c.component_id IN ({','.join('?' * len(ids))})""", ids).fetchall()
    return {r["cid"]: {"loc": r["loc"], "cell": r["cell"], "tray": r["tray"], "tray_name": r["tray_name"] or "",
                       "storage": r["storage"], "idx": r["idx"]} for r in rows}


def _value_variants(value):
    v = (value or "").strip()
    if not v or len(v) > 40:
        return []
    out = {v}
    for a, b in (("u", "µ"), ("µ", "u"), ("k", "kΩ"), ("R", "Ω")):
        if a in v:
            out.add(v.replace(a, b))
    # « 10uF » → « 10 µF » (espace entre nombre et unité)
    for x in list(out):
        out.add(re.sub(r"^(\d+(?:[.,]\d+)?)\s*([a-zA-Zµ])", r"\1 \2", x))
    return list(out)


def candidates(line, limit=3):
    """Composants du stock qui ressemblent à une ligne non reliée (valeur + boîtier)."""
    variants = _value_variants(line["value"])
    if not variants:
        return []
    where = " OR ".join(["c.description LIKE ?"] * len(variants))
    args = [f"%{v}%" for v in variants]
    sql = f"SELECT c.id, c.description, c.lcsc_part_number, c.package, c.quantity FROM components c WHERE ({where})"
    pkg = (line["package"] or "").strip()
    if pkg:
        # le boîtier KiCad contient souvent le code métrique : « C_0805_2012Metric »
        m = re.search(r"(0201|0402|0603|0805|1206|1210|2512|SOT-?23|SOT-?223|SOIC-?\d+|QFN-?\d+|SOD-?\d+)", pkg, re.I)
        if m:
            sql += " AND REPLACE(UPPER(c.package), '-', '') LIKE ?"
            args.append("%" + m.group(1).upper().replace("-", "") + "%")
    sql += " ORDER BY c.quantity DESC LIMIT ?"
    args.append(limit)
    return [dict(r) for r in get_db().execute(sql, args).fetchall()]


# ───────── Copilote KiCad ─────────
def set_kicad(pid, path):
    """Change le schéma suivi ; l'instantané repart de zéro."""
    db = get_db()
    db.execute("UPDATE projects SET kicad_sch=?, kicad_snapshot='' WHERE id=?", (path or "", pid))
    db.commit()


def save_kicad_state(pid, snapshot_json):
    db = get_db()
    db.execute("UPDATE projects SET kicad_snapshot=? WHERE id=?", (snapshot_json, pid))
    db.commit()
