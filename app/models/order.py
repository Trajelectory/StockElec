"""Commandes : achats externes (LCSC, JLCPCB, Mouser, AliExpress…), leurs lignes,
leur suivi de livraison et leur réception dans le stock.

Étapes d'une commande (stage) :
  ordered → shipped → transit → out → delivered → received
Le suivi (services/tracking.py) fournit transit/out/delivered ; « shipped » veut
dire qu'un n° de suivi existe sans info transporteur ; « received » est posé ici,
quand toutes les lignes sont réceptionnées.
"""
import json
from datetime import date, datetime, timedelta

from app.database import get_db
from app.models import component as comp_model
from app.services.suppliers import registry

# Vendeurs proposés : les fournisseurs du registre (JLCPCB juste après LCSC), puis les autres boutiques
VENDORS = [registry.SUPPLIERS[0].name, "JLCPCB", *(s.name for s in registry.SUPPLIERS[1:]),
           "AliExpress", "Amazon", "Autre"]
STAGES = ["ordered", "shipped", "transit", "out", "delivered", "received"]
ARCHIVE_AFTER_DAYS = 30

_SELECT = """
    SELECT o.*, p.name AS project_name,
           (SELECT COUNT(*) FROM order_items i WHERE i.order_id = o.id) AS n_lines,
           (SELECT COUNT(*) FROM order_items i WHERE i.order_id = o.id AND i.received = 1) AS n_received,
           (SELECT COALESCE(SUM(i.quantity * COALESCE(i.unit_price, 0)), 0)
              FROM order_items i WHERE i.order_id = o.id) AS subtotal
    FROM orders o LEFT JOIN projects p ON p.id = o.project_id
"""

# Portées de la liste. Une commande réceptionnée depuis longtemps part d'elle-même aux archives.
_OLD = f"(o.received = 1 AND o.received_at != '' AND o.received_at < date('now', '-{ARCHIVE_AFTER_DAYS} days'))"
SCOPES = {
    "open": "o.archived = 0 AND o.received = 0",
    "done": f"o.archived = 0 AND o.received = 1 AND NOT {_OLD}",
    "archived": f"(o.archived = 1 OR {_OLD})",
    "all": "1=1",
}


def stage_of(o):
    if o["received"]:
        return "received"
    st = o["track_stage"] or ""
    if st in ("transit", "out", "delivered"):
        return st
    if st == "problem":
        return "transit"
    return "shipped" if (o["tracking_number"] or st == "info") else "ordered"


def total_of(o):
    return (o["subtotal"] or 0) + (o["shipping"] or 0)


def _search(q):
    if not q:
        return "", []
    like = f"%{q}%"
    clause = (" AND (o.vendor LIKE ? OR o.order_number LIKE ? OR o.tracking_number LIKE ? "
              "OR o.notes LIKE ? OR p.name LIKE ? OR EXISTS (SELECT 1 FROM order_items i "
              "WHERE i.order_id = o.id AND (i.part LIKE ? OR i.description LIKE ?)))")
    return clause, [like] * 7


def list_orders(scope="open", q=""):
    where, args = _search(q)
    rows = get_db().execute(f"{_SELECT} WHERE {SCOPES.get(scope, SCOPES['open'])}{where} "
                            "ORDER BY COALESCE(NULLIF(o.ordered_at, ''), o.created_at) DESC, o.id DESC",
                            args).fetchall()
    if scope == "open":
        # Ce qui demande une action d'abord : livré, puis en livraison, en transit…
        prio = {"delivered": 0, "out": 1, "transit": 2, "shipped": 3, "ordered": 4}
        rows = sorted(rows, key=lambda o: prio.get(stage_of(o), 5))
    elif scope == "done":
        rows = sorted(rows, key=lambda o: o["received_at"] or "", reverse=True)
    return rows


def scope_counts(q=""):
    where, args = _search(q)
    db = get_db()
    return {k: db.execute(f"SELECT COUNT(*) FROM orders o LEFT JOIN projects p ON p.id = o.project_id "
                          f"WHERE {sql}{where}", args).fetchone()[0] for k, sql in SCOPES.items()}


def get(order_id):
    return get_db().execute(f"{_SELECT} WHERE o.id = ?", (order_id,)).fetchone()


def dashboard(shortage_ids=()):
    """Les quatre tuiles du haut de page."""
    db = get_db()
    open_orders = db.execute(f"{_SELECT} WHERE {SCOPES['open']}").fetchall()
    stages = [(o, stage_of(o)) for o in open_orders]
    to_receive = [o for o, s in stages if s == "delivered"]
    on_the_way = [(o, s) for o, s in stages if s != "delivered"]
    rank = {"out": 0, "transit": 1, "shipped": 2, "ordered": 3}
    nxt = min(on_the_way, key=lambda x: (rank.get(x[1], 9), x[0]["track_eta"] or "9999"), default=None)

    awaited = db.execute(f"""
        SELECT i.component_id AS cid, c.quantity AS stock, c.min_stock AS min
        FROM order_items i JOIN orders o ON o.id = i.order_id
        LEFT JOIN components c ON c.id = i.component_id
        WHERE {SCOPES['open']} AND i.received = 0""").fetchall()
    linked = {r["cid"]: r for r in awaited if r["cid"]}
    month = date.today().strftime("%Y-%m")
    spend = db.execute("""
        SELECT o.vendor, SUM((SELECT COALESCE(SUM(i.quantity * COALESCE(i.unit_price, 0)), 0)
                               FROM order_items i WHERE i.order_id = o.id) + COALESCE(o.shipping, 0)) AS total
        FROM orders o WHERE substr(COALESCE(NULLIF(o.ordered_at, ''), o.created_at), 1, 7) = ?
        GROUP BY o.vendor ORDER BY total DESC""", (month,)).fetchall()
    return {
        "on_the_way": len(on_the_way), "next": nxt, "to_receive": to_receive,
        "awaited": len(awaited),
        "awaited_out": sum(1 for r in linked.values() if (r["stock"] or 0) <= 0),
        "awaited_unblock": sum(1 for cid in linked if cid in set(shortage_ids)),
        "spend": [dict(r) for r in spend if r["total"]],
        "spend_total": sum(r["total"] or 0 for r in spend),
    }


# ───────── Écriture ─────────
_FIELDS = ("vendor", "order_number", "tracking_number", "project_id", "url", "notes", "ordered_at", "shipping")


def _values(data):
    return (data.get("vendor") or "Autre", data.get("order_number", ""), data.get("tracking_number", ""),
            data.get("project_id") or None, data.get("url", ""), data.get("notes", ""),
            data.get("ordered_at") or date.today().isoformat(), float(data.get("shipping") or 0))


def create(data):
    db = get_db()
    cur = db.execute(f"INSERT INTO orders ({', '.join(_FIELDS)}) VALUES ({', '.join('?' * len(_FIELDS))})",
                     _values(data))
    db.commit()
    return cur.lastrowid


def update(order_id, data):
    """Met à jour la commande ; un nouveau n° de suivi repart de zéro côté suivi."""
    db = get_db()
    old = get(order_id)
    db.execute(f"UPDATE orders SET {', '.join(f + ' = ?' for f in _FIELDS)} WHERE id = ?",
               _values(data) + (order_id,))
    if old and (old["tracking_number"] or "") != (data.get("tracking_number") or ""):
        reset_tracking(order_id)
    db.commit()


def reset_tracking(order_id):
    get_db().execute("""UPDATE orders SET track_carrier = '', track_registered = 0, track_status = '',
        track_stage = '', track_event = '', track_event_at = '', track_eta = '', track_events = '[]',
        track_error = '', track_checked_at = '' WHERE id = ?""", (order_id,))


def save_tracking(order_id, **fields):
    allowed = {"track_carrier", "track_registered", "track_status", "track_stage", "track_event",
               "track_event_at", "track_eta", "track_events", "track_error"}
    sets = {k: v for k, v in fields.items() if k in allowed}
    if "track_events" in sets and not isinstance(sets["track_events"], str):
        sets["track_events"] = json.dumps(sets["track_events"], ensure_ascii=False)
    sets["track_checked_at"] = datetime.now().isoformat(timespec="seconds")
    db = get_db()
    db.execute(f"UPDATE orders SET {', '.join(k + ' = ?' for k in sets)} WHERE id = ?",
               list(sets.values()) + [order_id])
    db.commit()


def tracking_due(max_age_hours=2, order_id=None):
    """Commandes en cours dont le suivi est à rafraîchir."""
    limit = (datetime.now() - timedelta(hours=max_age_hours)).isoformat(timespec="seconds")
    sql = (f"SELECT * FROM orders o WHERE {SCOPES['open']} AND o.tracking_number != '' "
           "AND (o.track_checked_at = '' OR o.track_checked_at < ?)")
    args = [limit]
    if order_id:
        sql = "SELECT * FROM orders o WHERE o.id = ? AND o.tracking_number != ''"
        args = [order_id]
    return get_db().execute(sql, args).fetchall()


def archive(order_id, archived=True):
    db = get_db()
    db.execute("UPDATE orders SET archived = ? WHERE id = ?", (1 if archived else 0, order_id))
    db.commit()


def delete(order_id):
    db = get_db()
    db.execute("DELETE FROM orders WHERE id = ?", (order_id,))
    db.commit()


# ───────── Lignes ─────────
def items(order_id):
    return get_db().execute("""
        SELECT i.*, c.description AS stock_description, c.quantity AS stock_qty, c.min_stock AS stock_min,
               c.lcsc_part_number AS stock_lcsc
        FROM order_items i LEFT JOIN components c ON c.id = i.component_id
        WHERE i.order_id = ? ORDER BY i.id""", (order_id,)).fetchall()


def replace_items(order_id, rows):
    """Remplace les lignes non encore réceptionnées (les reçues restent telles quelles)."""
    db = get_db()
    db.execute("DELETE FROM order_items WHERE order_id = ? AND received = 0", (order_id,))
    add_items(order_id, rows, commit=False)
    db.commit()


def add_items(order_id, rows, commit=True):
    """rows : dicts {component_id, part, description, quantity, unit_price}."""
    db = get_db()
    for r in rows:
        db.execute("INSERT INTO order_items (order_id, component_id, part, description, quantity, unit_price) "
                   "VALUES (?,?,?,?,?,?)",
                   (order_id, r.get("component_id") or None, (r.get("part") or "").strip(),
                    (r.get("description") or "").strip(), max(1, int(r.get("quantity") or 1)),
                    r.get("unit_price")))
    if commit:
        db.commit()


# ───────── Réception ─────────
def receive(order_id, arrived, stock_ids, create_component):
    """Réceptionne les lignes `arrived` (ids). Celles de `stock_ids` vont au stock :
    sur leur fiche si elle existe, sinon via `create_component(item) -> component_id|None`.
    La commande passe « reçue » quand plus aucune ligne n'est en attente.
    Renvoie {"lines": n, "pieces": n, "created": [ids], "stocked": [ids]}."""
    o = get(order_id)
    if not o:
        return None
    db = get_db()
    note = f"Commande {o['vendor']} {o['order_number']}".strip()
    out = {"lines": 0, "pieces": 0, "created": [], "stocked": []}
    for it in items(order_id):
        if it["received"] or it["id"] not in arrived:
            continue
        cid, stocked = it["component_id"], 0
        if it["id"] in stock_ids:
            if not cid:
                cid = create_component(it)
                if cid:
                    out["created"].append(cid)
            if cid:
                comp_model.add_stock(cid, it["quantity"], note=note)
                stocked = it["quantity"]
                out["stocked"].append(cid)
                out["pieces"] += stocked
        db.execute("UPDATE order_items SET received = 1, stocked_qty = ?, component_id = ? WHERE id = ?",
                   (stocked, cid, it["id"]))
        out["lines"] += 1
    pending = db.execute("SELECT COUNT(*) FROM order_items WHERE order_id = ? AND received = 0",
                         (order_id,)).fetchone()[0]
    if pending == 0:
        db.execute("UPDATE orders SET received = 1, received_at = ? WHERE id = ?",
                   (datetime.now().isoformat(timespec="seconds"), order_id))
    db.commit()
    return out


def unreceive(order_id):
    """Annule la réception : retire du stock ce qui y avait été ajouté. Les fiches créées restent."""
    o = get(order_id)
    if not o:
        return 0
    db = get_db()
    note = f"Annulation réception {o['vendor']} {o['order_number']}".strip()
    removed = 0
    for it in items(order_id):
        if it["component_id"] and it["stocked_qty"]:
            db.execute("UPDATE components SET quantity = MAX(0, quantity - ?) WHERE id = ?",
                       (it["stocked_qty"], it["component_id"]))
            comp_model.add_movement(it["component_id"], "out", it["stocked_qty"], note)
            removed += it["stocked_qty"]
    db.execute("UPDATE order_items SET received = 0, stocked_qty = 0 WHERE order_id = ?", (order_id,))
    db.execute("UPDATE orders SET received = 0, received_at = '' WHERE id = ?", (order_id,))
    db.commit()
    return removed
