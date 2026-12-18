"""Composants : recherche, fiche, mouvements de stock."""
import json
import os

from app.database import get_db
from app.models.storage import LABEL_SQL
from app.services.suppliers import registry

# Colonnes exposées dans le listing
_LIST_COLS = """
    comp.id, comp.lcsc_part_number, comp.mpn, comp.manufacturer, comp.package,
    comp.description, comp.description_long, comp.quantity, comp.min_stock, comp.unit_price,
    comp.image_path, comp.datasheet_url, comp.category_id, cat.full_path AS category_path, comp.attributes,
""" + ", ".join(f"comp.{s.field} AS {s.key}" for s in registry.API_SUPPLIERS)     # réf. Mouser, DigiKey… sous leur clé

# Clé de tri « emplacement » : tiroir puis numéro de case ; non rangés à la fin.
_LOC_KEY = ("IFNULL((SELECT t.code || printf('%05d', c.idx) FROM cells c JOIN trays t ON t.id = c.tray_id "
            "WHERE c.component_id = comp.id LIMIT 1), '~')")

_SORTS = {"date": "comp.created_at", "description": "comp.description COLLATE NOCASE",
          "quantity": "comp.quantity", "price": "comp.unit_price", "location": _LOC_KEY}

_RESERVED_IDS = ("SELECT b.component_id FROM project_bom b JOIN projects p ON p.id = b.project_id "
                 "AND p.reserve = 1 WHERE b.component_id IS NOT NULL")
_PLACED_IDS = "SELECT component_id FROM cells WHERE component_id IS NOT NULL"

# États exclusifs : une rupture n'est pas aussi « bas ».
STATE_SQL = {
    "ok": "comp.quantity > 0 AND (comp.min_stock <= 0 OR comp.quantity > comp.min_stock)",
    "low": "comp.quantity > 0 AND comp.min_stock > 0 AND comp.quantity <= comp.min_stock",
    "out": "comp.quantity <= 0",
    "reserved": f"comp.id IN ({_RESERVED_IDS})",
    "todo": f"comp.id NOT IN ({_PLACED_IDS})",
    "alert": "comp.quantity <= 0 OR (comp.min_stock > 0 AND comp.quantity <= comp.min_stock)",
}

_TEXT_COLS = ("comp.description", "comp.mpn", "comp.manufacturer", "comp.package",
              *(f"comp.{f}" for f in registry.FIELDS))


def _scope(query=None, category_ids=None, ids=None):
    """Clauses communes (recherche, catégories, sélection), sans l'état."""
    where, args = [], []
    if query is not None:
        for tok in query.texts:
            where.append("(" + " OR ".join(f"{c} LIKE ?" for c in _TEXT_COLS) + ")")
            args += [f"%{tok}%"] * len(_TEXT_COLS)
        for pkg in query.packages:
            if pkg == "THT":
                where.append("(comp.package LIKE '%Through%' OR comp.package LIKE '%THT%' "
                             "OR comp.package LIKE '%DIP%' OR comp.package LIKE '%TO-%')")
            else:
                where.append("(REPLACE(REPLACE(UPPER(comp.package), '-', ''), ' ', '') LIKE ? "
                             "OR REPLACE(UPPER(comp.description), '-', '') LIKE ?)")
                args += [f"%{pkg}%"] * 2
    if category_ids:
        where.append(f"comp.category_id IN ({','.join('?' * len(category_ids))})")
        args += list(category_ids)
    if ids is not None:
        where.append(f"comp.id IN ({','.join('?' * len(ids))})" if ids else "0")
        args += list(ids)
    if query is not None and query.values:
        where, args = _with_values(where, args, query.values)
    return where, args


def _with_values(where, args, values):
    """Les valeurs (10k, 100n…) se comparent en Python : on restreint aux ids qui collent."""
    from app.services.stock_search import value_matches
    clause = " AND ".join(where) or "1=1"
    rows = get_db().execute(
        f"SELECT comp.id, comp.description, comp.attributes FROM components comp WHERE {clause}", args).fetchall()
    ok = [r["id"] for r in rows if all(value_matches(r, v) for v in values)]
    return [f"comp.id IN ({','.join('?' * len(ok))})" if ok else "0"], ok


def search_page(query=None, category_ids=None, state=None, sort="date", order="desc",
                page=1, per_page=25, group=False, ids=None):
    """Listing filtré + paginé. Renvoie (rows, total)."""
    where, args = _scope(query, category_ids, ids)
    if state in STATE_SQL:
        where.append(f"({STATE_SQL[state]})")
    clause = " AND ".join(where) or "1=1"
    db = get_db()
    total = db.execute(f"SELECT COUNT(*) FROM components comp WHERE {clause}", args).fetchone()[0]
    direction = "ASC" if order == "asc" else "DESC"
    order_by = f"{_SORTS.get(sort, _SORTS['date'])} {direction}, comp.id DESC"
    if group:
        order_by = "IFNULL(cat.full_path, '~') COLLATE NOCASE, " + order_by
    rows = db.execute(
        f"SELECT {_LIST_COLS} FROM components comp "
        f"LEFT JOIN categories cat ON cat.id = comp.category_id "
        f"WHERE {clause} ORDER BY {order_by} LIMIT ? OFFSET ?",
        args + [per_page, (page - 1) * per_page]).fetchall()
    return rows, total


def state_counts(query=None, category_ids=None):
    """Nombre de références par état, dans la recherche et la catégorie en cours."""
    where, args = _scope(query, category_ids)
    clause = " AND ".join(where) or "1=1"
    cols = ", ".join(f"SUM(CASE WHEN {sql} THEN 1 ELSE 0 END) AS {k}" for k, sql in STATE_SQL.items())
    row = get_db().execute(f"SELECT COUNT(*) AS all_, {cols} FROM components comp WHERE {clause}", args).fetchone()
    out = {k: row[k] or 0 for k in STATE_SQL}
    out[""] = row["all_"] or 0
    return out


def list_row(component_id):
    """Un composant avec les mêmes colonnes que la liste."""
    return get_db().execute(
        f"SELECT {_LIST_COLS} FROM components comp LEFT JOIN categories cat ON cat.id = comp.category_id "
        f"WHERE comp.id = ?", (component_id,)).fetchone()


def all_for_export(query=None, category_ids=None, state=None, sort="date", order="desc", ids=None):
    """Toutes les lignes filtrées (sans pagination) pour l'export CSV."""
    rows, _ = search_page(query=query, category_ids=category_ids, state=state, sort=sort,
                          order=order, page=1, per_page=1_000_000, ids=ids)
    return rows


def get(component_id):
    row = get_db().execute(
        """SELECT comp.*, cat.full_path AS category_path
           FROM components comp
           LEFT JOIN categories cat ON cat.id = comp.category_id
           WHERE comp.id = ?""",
        (component_id,),
    ).fetchone()
    return row


def attributes(row):
    """Décode le JSON d'attributs en liste de (clé, valeur)."""
    raw = row["attributes"] if row and row["attributes"] else None
    if not raw:
        return []
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        return []
    return list(data.items()) if isinstance(data, dict) else []


def movements(component_id, limit=50):
    return get_db().execute(
        "SELECT type, quantity, note, created_at FROM stock_movements "
        "WHERE component_id = ? ORDER BY created_at DESC LIMIT ?",
        (component_id, limit),
    ).fetchall()


def location(component_id):
    """Où est rangé le composant : (storage, tray, cell) ou None."""
    return get_db().execute(
        f"""SELECT s.name AS storage, s.icon AS icon,
                  t.code AS tray_code, t.name AS tray_name, c.idx AS idx, {LABEL_SQL} AS label
           FROM cells c
           JOIN trays t    ON t.id = c.tray_id
           JOIN storages s ON s.id = t.storage_id
           WHERE c.component_id = ?
           LIMIT 1""",
        (component_id,),
    ).fetchone()


def stats():
    db = get_db()
    total = db.execute("SELECT COUNT(*) FROM components").fetchone()[0]
    low = db.execute(
        "SELECT COUNT(*) FROM components WHERE min_stock > 0 AND quantity <= min_stock"
    ).fetchone()[0]
    out = db.execute("SELECT COUNT(*) FROM components WHERE quantity <= 0").fetchone()[0]
    value = db.execute(
        "SELECT COALESCE(SUM(quantity * unit_price), 0) FROM components"
    ).fetchone()[0]
    reserved = db.execute(
        "SELECT COUNT(DISTINCT b.component_id) FROM project_bom b "
        "JOIN projects p ON p.id = b.project_id AND p.reserve = 1 "
        "WHERE b.component_id IS NOT NULL"
    ).fetchone()[0]
    pieces, alert = db.execute(
        "SELECT COALESCE(SUM(quantity), 0), "
        "COALESCE(SUM(CASE WHEN quantity <= 0 OR (min_stock > 0 AND quantity <= min_stock) THEN 1 ELSE 0 END), 0) "
        "FROM components").fetchone()
    return {"total": total, "low": low, "out": out, "value": value, "reserved": reserved,
            "pieces": pieces, "alert": alert}


def get_by_lcsc(ref):
    if not ref:
        return None
    return get_db().execute(
        "SELECT id, quantity FROM components WHERE lcsc_part_number = ?", (ref,)
    ).fetchone()


def get_by_supplier_ref(data):
    """Composant du stock qui a l'une des réf. fournisseur de `data` (LCSC d'abord, puis l'ordre du registre)."""
    db = get_db()
    for s in registry.SUPPLIERS:
        ref = (data.get(s.field) or "").strip()
        if ref:
            row = db.execute(f"SELECT id, description, lcsc_part_number, quantity FROM components "
                             f"WHERE UPPER({s.field}) = UPPER(?) LIMIT 1", (ref,)).fetchone()
            if row:
                return row
    return None


def add_movement(component_id, type_, quantity, note=None):
    get_db().execute(
        "INSERT INTO stock_movements(component_id, type, quantity, note) VALUES(?,?,?,?)",
        (component_id, type_, quantity, note),
    )


def add_stock(component_id, delta, note="Réapprovisionnement"):
    db = get_db()
    db.execute("UPDATE components SET quantity = quantity + ? WHERE id = ?",
               (delta, component_id))
    add_movement(component_id, "in", delta, note)
    db.commit()


def create(data, quantity=0, min_stock=0, image_path=None):
    """Insère un composant depuis un dict normalisé. Renvoie l'id."""
    db = get_db()
    values = {
        **{f: data.get(f) for f in registry.FIELDS},
        "mpn": data.get("mpn"), "manufacturer": data.get("manufacturer"), "package": data.get("package"),
        "description": data.get("description"), "description_long": data.get("description_long"),
        "category_id": data.get("category_id"), "quantity": quantity, "min_stock": min_stock,
        "unit_price": data.get("unit_price"), "moq": data.get("moq"),
        "datasheet_url": data.get("datasheet_url"), "product_url": data.get("product_url"), "image_path": image_path,
        "attributes": json.dumps(data.get("attributes") or {}, ensure_ascii=False), "notes": data.get("notes"),
    }
    cur = db.execute(f"INSERT INTO components ({', '.join(values)}) VALUES ({', '.join('?' * len(values))})",
                     tuple(values.values()))
    cid = cur.lastrowid
    if quantity:
        add_movement(cid, "in", quantity, "Ajout initial")
    db.commit()
    return cid


def all_lcsc_refs():
    """Toutes les références LCSC du stock (pour la génération KiCad par lot)."""
    return [r[0] for r in get_db().execute(
        "SELECT lcsc_part_number FROM components "
        "WHERE lcsc_part_number IS NOT NULL AND lcsc_part_number != '' "
        "ORDER BY lcsc_part_number").fetchall()]


def samples_for_preview(n=18):
    """Quelques composants réels (lignes complètes) pour naviguer dans l'aperçu."""
    db = get_db()
    sql = ("SELECT comp.*, cat.full_path AS category_path FROM components comp "
           "LEFT JOIN categories cat ON cat.id = comp.category_id "
           "ORDER BY (comp.image_path IS NOT NULL) DESC, "
           "(comp.lcsc_part_number IS NOT NULL) DESC, comp.id DESC LIMIT ?")
    return db.execute(sql, (n,)).fetchall()


_EDITABLE = ["description", "description_long", "manufacturer", "mpn", "package", "min_stock",
             "unit_price", "moq", "notes", "datasheet_url", "product_url", "category_id", *registry.FIELDS]


def update(component_id, data):
    """Met à jour les champs scalaires autorisés."""
    sets, args = [], []
    for k in _EDITABLE:
        if k in data:
            sets.append(f"{k} = ?")
            args.append(data[k])
    if not sets:
        return
    args.append(component_id)
    db = get_db()
    db.execute(f"UPDATE components SET {', '.join(sets)} WHERE id = ?", args)
    db.commit()


def set_quantity(component_id, new_qty, note="Ajustement manuel"):
    """Fixe la quantité en enregistrant le mouvement correspondant."""
    db = get_db()
    cur = db.execute("SELECT quantity FROM components WHERE id = ?", (component_id,)).fetchone()
    if cur is None:
        return
    delta = new_qty - cur["quantity"]
    if delta == 0:
        return
    db.execute("UPDATE components SET quantity = ? WHERE id = ?", (new_qty, component_id))
    db.execute("INSERT INTO stock_movements(component_id, type, quantity, note) VALUES(?,?,?,?)",
               (component_id, "in" if delta > 0 else "out", abs(delta), note))
    db.commit()


def delete(component_id):
    """Supprime un composant (libère sa case, efface ses mouvements)."""
    db = get_db()
    db.execute("UPDATE cells SET component_id = NULL WHERE component_id = ?", (component_id,))
    db.execute("DELETE FROM stock_movements WHERE component_id = ?", (component_id,))
    db.execute("DELETE FROM components WHERE id = ?", (component_id,))
    db.commit()


def delete_many(ids):
    for cid in ids:
        delete(cid)


def set_category_many(ids, category_id):
    if not ids:
        return
    db = get_db()
    db.execute(f"UPDATE components SET category_id = ? WHERE id IN ({','.join('?' * len(ids))})",
               [category_id] + list(ids))
    db.commit()


def apply_enrichment(component_id, info, force=False):
    """Applique les données LCSC : description écrasée, autres champs remplis
    seulement s'ils sont vides. Renvoie True si quelque chose a changé."""
    if not info:
        return False
    row = get(component_id)
    if row is None:
        return False
    d = dict(row)
    fields, values = [], []

    def fill_if_empty(col, val):
        if val and col in d and not d[col]:
            fields.append(f"{col} = ?"); values.append(val)

    # description / description_long : toujours rafraîchies si fournies
    for col in ("description", "description_long"):
        if info.get(col) and col in d:
            fields.append(f"{col} = ?"); values.append(info[col])

    fill_if_empty("mpn", info.get("mpn"))
    fill_if_empty("manufacturer", info.get("manufacturer"))
    fill_if_empty("package", info.get("package"))
    fill_if_empty("datasheet_url", info.get("datasheet_url"))
    fill_if_empty("product_url", info.get("product_url"))
    if info.get("unit_price") and not d.get("unit_price"):
        fields.append("unit_price = ?"); values.append(info["unit_price"])
    if info.get("moq") and not d.get("moq"):
        fields.append("moq = ?"); values.append(info["moq"])

    # Catégorie : upsert + association si le composant n'en a pas
    from app.models import category as cat_model
    if info.get("category_id"):
        cat_model.ensure(info["category_id"], info.get("category_path"),
                         info.get("parent_category_id"), info.get("parent_category_name"))
        if not d.get("category_id"):
            fields.append("category_id = ?"); values.append(info["category_id"])

    # Attributs techniques : toujours mis à jour si fournis
    if info.get("attributes"):
        fields.append("attributes = ?"); values.append(json.dumps(info["attributes"], ensure_ascii=False))

    # Image : téléchargée si absente du disque (chemin vide OU fichier manquant), ou forcée
    if info.get("image_url"):
        from flask import current_app
        cur = d.get("image_path")
        need = force or not cur
        if cur and not need:
            fpath = os.path.join(current_app.config["MEDIA_DIR"], os.path.basename(cur))
            need = not os.path.exists(fpath)
        if need:
            from app.services import image_fetch
            prefix = registry.file_prefix(row, f"comp{component_id}")
            path = image_fetch.fetch_for(info, prefix)
            if path:
                fields.append("image_path = ?"); values.append(path)

    if not fields:
        return False
    values.append(component_id)
    db = get_db()
    db.execute(f"UPDATE components SET {', '.join(fields)} WHERE id = ?", values)
    db.commit()
    return True


def set_image(component_id, image_path):
    db = get_db()
    db.execute("UPDATE components SET image_path = ? WHERE id = ?", (image_path, component_id))
    db.commit()


def locations_for(ids):
    """Emplacement (storage, tray_code, idx) par composant, en lot."""
    if not ids:
        return {}
    ph = ",".join("?" * len(ids))
    rows = get_db().execute(
        f"""SELECT c.component_id AS cid, s.id AS storage_id, s.name AS storage, t.code AS tray_code,
                   t.name AS tray_name, c.idx AS idx, {LABEL_SQL} AS label
            FROM cells c JOIN trays t ON t.id = c.tray_id JOIN storages s ON s.id = t.storage_id
            WHERE c.component_id IN ({ph})""", list(ids)).fetchall()
    return {r["cid"]: {"storage_id": r["storage_id"], "storage": r["storage"], "tray_code": r["tray_code"],
                       "tray_name": r["tray_name"] or "", "idx": r["idx"], "label": r["label"]} for r in rows}


def reserved_for(ids):
    """Quantité réservée (projets reserve=1) par composant, en lot."""
    if not ids:
        return {}
    ph = ",".join("?" * len(ids))
    rows = get_db().execute(
        f"""SELECT b.component_id AS cid, SUM(b.quantity * p.boards_planned) AS reserved
            FROM project_bom b JOIN projects p ON p.id = b.project_id AND p.reserve = 1
            WHERE b.component_id IN ({ph}) GROUP BY b.component_id""", list(ids)).fetchall()
    return {r["cid"]: r["reserved"] or 0 for r in rows}


def reorder_list():
    """Réappro globale : composants bas/rupture, manque groupé par fournisseur."""
    rows = get_db().execute(
        f"""SELECT id, description, quantity, min_stock, {", ".join(registry.FIELDS)}
           FROM components
           WHERE (min_stock > 0 AND quantity <= min_stock) OR quantity <= 0
           ORDER BY (quantity <= 0) DESC, description""").fetchall()

    def need(r):
        n = (r["min_stock"] - r["quantity"]) if r["min_stock"] and r["min_stock"] > 0 else 0
        return max(1, n)
    groups = registry.group_items(rows, lambda r: {"descr": r["description"], "qty": need(r), "cid": r["id"]})
    return {"groups": groups, "total_items": sum(need(r) for r in rows), "count": len(rows)}


# ──────────────────────────────────────────────────────────────────────
#  Fiche composant (v2)
# ──────────────────────────────────────────────────────────────────────
def neighbors(component_id, category_id):
    """Précédent / suivant dans la même catégorie (ordre alphabétique)."""
    if category_id is None:
        rows = get_db().execute(
            "SELECT id FROM components WHERE category_id IS NULL "
            "ORDER BY description COLLATE NOCASE, id").fetchall()
    else:
        rows = get_db().execute(
            "SELECT id FROM components WHERE category_id = ? "
            "ORDER BY description COLLATE NOCASE, id", (category_id,)).fetchall()
    ids = [r["id"] for r in rows]
    if component_id not in ids:
        return None
    i = ids.index(component_id)
    return {"prev": ids[i - 1] if i > 0 else None,
            "next": ids[i + 1] if i < len(ids) - 1 else None,
            "pos": i + 1, "total": len(ids)}


def projects_using(component_id):
    """Projets dont la BOM utilise ce composant."""
    return get_db().execute(
        """SELECT p.id, p.name, p.revision, p.status, p.reserve,
                  COALESCE(p.boards_planned, 1) AS boards,
                  SUM(b.quantity) AS per_board,
                  GROUP_CONCAT(NULLIF(b.designator, ''), ', ') AS refs
           FROM project_bom b JOIN projects p ON p.id = b.project_id
           WHERE b.component_id = ?
           GROUP BY p.id ORDER BY p.reserve DESC, p.name COLLATE NOCASE""",
        (component_id,)).fetchall()


def equivalents(row, limit=4):
    """Autres composants en stock, même boîtier et même catégorie."""
    if not row["package"] or row["category_id"] is None:
        return []
    rows = get_db().execute(
        """SELECT id, mpn, description, package, quantity, min_stock, lcsc_part_number
           FROM components
           WHERE id != ? AND category_id = ? AND package = ? COLLATE NOCASE
           ORDER BY (quantity > 0) DESC, quantity DESC LIMIT ?""",
        (row["id"], row["category_id"], row["package"], limit)).fetchall()
    locs = locations_for([r["id"] for r in rows])
    out = []
    for r in rows:
        d = dict(r)
        d["loc"] = locs.get(r["id"])
        out.append(d)
    return out


def history(component_id, current_qty, days=90):
    """Courbe du stock sur `days` jours, reconstruite à rebours depuis la
    quantité actuelle. Renvoie [(age_jours, quantité), ...] du plus ancien
    au plus récent, ou [] s'il n'y a aucun mouvement sur la période."""
    rows = get_db().execute(
        """SELECT type, quantity,
                  julianday('now', 'localtime') - julianday(created_at) AS age
           FROM stock_movements
           WHERE component_id = ? AND created_at >= datetime('now', 'localtime', ?)
           ORDER BY created_at DESC, id DESC""",
        (component_id, f"-{int(days)} days")).fetchall()
    if not rows:
        return []
    pts, q = [(0.0, current_qty)], current_qty
    for r in rows:
        age = max(0.0, r["age"] or 0.0)
        pts.append((age, q))                       # palier avant l'instant présent
        q = q - r["quantity"] if r["type"] == "in" else q + r["quantity"]
        pts.append((age, max(0, q)))               # valeur juste avant le mouvement
    pts.append((float(days), max(0, q)))
    # construit du plus récent au plus ancien : on inverse pour avoir des marches
    # (palier puis saut) dans l'ordre chronologique
    return pts[::-1]


def location_map(component_id):
    """Emplacement + carte du plateau (cases occupées / case du composant)."""
    db = get_db()
    loc = db.execute(
        f"""SELECT s.id AS storage_id, s.name AS storage, t.id AS tray_id, t.code AS tray_code,
                  t.name AS tray_name, t.cols, t.rows, c.idx, c.width, c.height, {LABEL_SQL} AS label
           FROM cells c JOIN trays t ON t.id = c.tray_id JOIN storages s ON s.id = t.storage_id
           WHERE c.component_id = ? LIMIT 1""", (component_id,)).fetchone()
    if loc is None:
        return None
    cols, rows_n = loc["cols"], loc["rows"]
    grid = ["empty"] * (cols * rows_n)

    def cover(idx, w, h, val):
        r0, c0 = (idx - 1) // cols, (idx - 1) % cols
        for r in range(r0, min(r0 + (h or 1), rows_n)):
            for c in range(c0, min(c0 + (w or 1), cols)):
                grid[r * cols + c] = val

    for c in db.execute("SELECT idx, width, height, component_id FROM cells WHERE tray_id = ?",
                        (loc["tray_id"],)).fetchall():
        if c["component_id"]:
            cover(c["idx"], c["width"], c["height"], "filled")
    cover(loc["idx"], loc["width"], loc["height"], "here")
    d = dict(loc)
    d["grid"] = grid
    return d


# ──────────────────────────────────────────────────────────────────────
#  Page d'édition
# ──────────────────────────────────────────────────────────────────────
def lcsc_taken(lcsc_ref, exclude_id):
    """La réf. LCSC est-elle déjà utilisée par un autre composant ?"""
    if not lcsc_ref:
        return None
    return get_db().execute(
        "SELECT id, mpn, description FROM components WHERE lcsc_part_number = ? AND id != ?",
        (lcsc_ref, exclude_id)).fetchone()


def set_attributes(component_id, pairs):
    """Remplace les caractéristiques par la liste ordonnée [(clé, valeur), ...]."""
    data = {k: v for k, v in pairs if k}
    db = get_db()
    db.execute("UPDATE components SET attributes = ? WHERE id = ?",
               (json.dumps(data, ensure_ascii=False), component_id))
    db.commit()


def duplicate(component_id):
    """Copie un composant (sans réf. LCSC, unique, ni stock). Renvoie le nouvel id."""
    row = get(component_id)
    if row is None:
        return None
    data = dict(row)
    data["lcsc_part_number"] = None
    data["attributes"] = dict(attributes(row))
    return create(data, quantity=0, min_stock=row["min_stock"] or 0, image_path=row["image_path"])


def common_packages(limit=8):
    """Boîtiers les plus utilisés du stock (raccourcis de saisie)."""
    return [r[0] for r in get_db().execute(
        "SELECT package FROM components WHERE package IS NOT NULL AND TRIM(package) != '' "
        "GROUP BY package ORDER BY COUNT(*) DESC, package LIMIT ?", (limit,)).fetchall()]


def frequent_categories(limit=4):
    """Catégories les plus utilisées (raccourcis de saisie)."""
    return get_db().execute(
        """SELECT cat.id, cat.name, cat.full_path
           FROM components comp JOIN categories cat ON cat.id = comp.category_id
           GROUP BY cat.id ORDER BY COUNT(*) DESC, cat.name LIMIT ?""", (limit,)).fetchall()


def recent(limit=6):
    """Derniers composants ajoutés, avec leur emplacement."""
    rows = get_db().execute(
        "SELECT id, description, lcsc_part_number, mpn, quantity, image_path, created_at FROM components "
        "ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    locs = locations_for([r["id"] for r in rows])
    return [{**dict(r), "loc": locs.get(r["id"])} for r in rows]
