"""Rangement Gridfinity : storages (meubles) > trays (plateaux) > cells."""
import re
import uuid

from app.database import get_db

# Nom complet d'une case dans une requête (alias s = storages, t = trays, c = cells) :
# « ALX-D7 » si le meuble a un préfixe, « D7 » sinon.
LABEL_SQL = ("CASE WHEN IFNULL(s.prefix, '') <> '' THEN s.prefix || '-' || t.code || c.idx "
             "ELSE t.code || c.idx END")

ICONS = ["🗄️", "🧰", "📦", "🗃️", "⬛", "🔌"]


def cell_label(prefix, code, idx):
    return f"{prefix}-{code}{idx}" if prefix else f"{code}{idx}"


def storages():
    return get_db().execute(
        "SELECT id, name, icon, position, IFNULL(prefix, '') AS prefix, IFNULL(led_ip, '') AS led_ip, "
        "IFNULL(led_rev_front, 0) AS led_rev_front FROM storages ORDER BY position, name"
    ).fetchall()


def trays(storage_id):
    return get_db().execute(
        "SELECT id, code, name, cols, rows, position, color FROM trays "
        "WHERE storage_id = ? ORDER BY position, code",
        (storage_id,),
    ).fetchall()


def cells(tray_id):
    """Cellules occupées ou redimensionnées d'un plateau, avec le composant."""
    return get_db().execute(
        """SELECT c.idx, c.width, c.height, c.component_id,
                  comp.description, comp.lcsc_part_number, comp.image_path
           FROM cells c
           LEFT JOIN components comp ON comp.id = c.component_id
           WHERE c.tray_id = ? ORDER BY c.idx""",
        (tray_id,),
    ).fetchall()


def default_storage():
    """Le rangement principal (en crée un si la base est vierge)."""
    db = get_db()
    sql = "SELECT id, name, icon, IFNULL(prefix, '') AS prefix FROM storages"
    row = db.execute(sql + " ORDER BY position, name LIMIT 1").fetchone()
    if row is None:
        db.execute("INSERT INTO storages(id, name, icon) VALUES('bureau', 'Rangement', '🗄️')")
        db.commit()
        row = db.execute(sql + " WHERE id='bureau'").fetchone()
    return row


def storage_stats():
    """{storage_id: {"trays": n, "filled": cases occupées, "total": cases visibles}}."""
    out = {}
    for st in storages():
        trs = trays(st["id"])
        assignments, sizes = layout(st["id"])
        total = sum(t["cols"] * t["rows"] - len(absorbed_cells(t["code"], t["cols"], t["rows"], sizes)) for t in trs)
        out[st["id"]] = {"trays": len(trs), "filled": sum(1 for v in assignments.values() if v), "total": total}
    return out


def elsewhere(storage_id):
    """Composants rangés dans les AUTRES meubles : {comp_id: {storage_id, storage, icon, label, tray, tray_name, cell}}."""
    rows = get_db().execute(
        f"""SELECT c.component_id AS cid, s.id AS sid, s.name AS storage, s.icon, {LABEL_SQL} AS label,
                   t.code AS tray, IFNULL(t.name, '') AS tray_name, t.code || c.idx AS cell
            FROM cells c JOIN trays t ON t.id = c.tray_id JOIN storages s ON s.id = t.storage_id
            WHERE c.component_id IS NOT NULL AND s.id <> ?""", (storage_id,)).fetchall()
    return {r["cid"]: {"storage_id": r["sid"], "storage": r["storage"], "icon": r["icon"] or "",
                       "label": r["label"], "tray": r["tray"], "tray_name": r["tray_name"], "cell": r["cell"]}
            for r in rows}


# ── Meubles ───────────────────────────────────────────────────────────
def clean_prefix(prefix):
    return re.sub(r"[^A-Za-z0-9]", "", prefix or "").upper()[:4]


def clean_ip(v):
    """Adresse de l'ESP32 : « 192.168.1.50 », « esp-bureau.local », avec port éventuel. '' = pas de LED, None = invalide."""
    v = re.sub(r"^https?://", "", str(v or "").strip()).rstrip("/")
    if not v:
        return ""
    return v if re.fullmatch(r"[A-Za-z0-9.\-]+(:\d{1,5})?", v) and len(v) <= 80 else None


def apply_storages(rows, deleted):
    """Crée, modifie et supprime des meubles en une fois (panneau « Gérer les meubles »).
    rows = [{id?, name, icon, prefix}]. Renvoie une liste d'erreurs (vide si tout va bien)."""
    db = get_db()
    errors, seen = [], {}
    keep = [r for r in rows if r.get("id") not in deleted]
    if not keep:
        return ["Il faut garder au moins un meuble."]
    for r in keep:
        p = clean_prefix(r.get("prefix"))
        if p and p in seen:
            errors.append(f"Le préfixe « {p} » est utilisé par « {seen[p]} » et « {r.get('name') or '?'} ».")
        seen[p] = r.get("name") or "?"
        if not (r.get("name") or "").strip():
            errors.append("Chaque meuble a besoin d'un nom.")
    if len([r for r in keep if not clean_prefix(r.get("prefix"))]) > 1:
        errors.append("Avec plusieurs meubles, donne un préfixe à chacun (au plus un sans préfixe).")
    ips = {}
    for r in keep:
        ip = clean_ip(r.get("led_ip"))
        if ip is None:
            errors.append(f"« {r.get('led_ip')} » n'est pas une adresse valable (ex. 192.168.1.50).")
        elif ip and ip in ips:
            errors.append(f"L'ESP32 {ip} est donné à « {ips[ip]} » et à « {r.get('name') or '?'} » : un ESP32 par meuble.")
        elif ip:
            ips[ip] = r.get("name") or "?"
    if errors:
        return errors
    for sid in deleted:
        db.execute("DELETE FROM storages WHERE id = ?", (sid,))       # cascade -> plateaux -> cases
    for pos, r in enumerate(keep):
        name = r["name"].strip()[:40]
        icon = r.get("icon") if r.get("icon") in ICONS else ICONS[0]
        prefix = clean_prefix(r.get("prefix"))
        ip = clean_ip(r.get("led_ip")) or ""
        if r.get("id"):
            db.execute("UPDATE storages SET name = ?, icon = ?, prefix = ?, position = ?, led_ip = ? WHERE id = ?",
                       (name, icon, prefix, pos, ip, r["id"]))
        else:
            db.execute("INSERT INTO storages(id, name, icon, prefix, position, led_ip) VALUES(?,?,?,?,?,?)",
                       ("m" + uuid.uuid4().hex[:8], name, icon, prefix, pos, ip))
    db.commit()
    return []


def layout(storage_id):
    """Renvoie (assignments {cellId: compId}, sizes {cellId: 'WxH'}) du rangement."""
    rows = get_db().execute(
        """SELECT t.code, c.idx, c.width, c.height, c.component_id
           FROM cells c JOIN trays t ON t.id = c.tray_id
           WHERE t.storage_id = ?""", (storage_id,)).fetchall()
    assignments, sizes = {}, {}
    for r in rows:
        cid = f"{r['code']}{r['idx']}"
        if r["component_id"]:
            assignments[cid] = r["component_id"]
        if r["width"] != 1 or r["height"] != 1:
            sizes[cid] = f"{r['width']}x{r['height']}"
    return assignments, sizes


def palette():
    """Tous les composants, format léger pour le popup d'assignation."""
    return get_db().execute(
        """SELECT comp.id, comp.description, comp.lcsc_part_number AS lcsc,
                  comp.mpn, comp.package, comp.quantity, comp.min_stock, comp.image_path,
                  comp.datasheet_url,
                  cat.full_path AS category_path,
                  (SELECT COALESCE(SUM(b.quantity * p.boards_planned), 0)
                     FROM project_bom b JOIN projects p ON p.id = b.project_id AND p.reserve = 1
                    WHERE b.component_id = comp.id) AS reserved
           FROM components comp LEFT JOIN categories cat ON cat.id = comp.category_id
           ORDER BY comp.description""").fetchall()


def save_layout(storage_id, assignments, sizes):
    """Réécrit les cellules du rangement depuis assignments + sizes."""
    db = get_db()
    trays = {t["code"]: t["id"] for t in
             db.execute("SELECT id, code FROM trays WHERE storage_id = ?", (storage_id,))}
    for tid in trays.values():
        db.execute("DELETE FROM cells WHERE tray_id = ?", (tid,))

    for cell_id in set(assignments) | set(sizes):
        m = re.match(r"^([A-Za-z]+)(\d+)$", str(cell_id))
        if not m:
            continue
        code, idx = m.group(1), int(m.group(2))
        tid = trays.get(code)
        if not tid:
            continue
        comp = assignments.get(cell_id)
        comp = int(comp) if comp else None
        size = sizes.get(cell_id, "1x1")
        try:
            w, h = (int(x) for x in size.split("x"))
        except (ValueError, AttributeError):
            w, h = 1, 1
        if comp is not None and not db.execute(
                "SELECT 1 FROM components WHERE id = ?", (comp,)).fetchone():
            comp = None
        if comp is None and w == 1 and h == 1:
            continue
        db.execute("INSERT INTO cells(tray_id, idx, width, height, component_id) "
                   "VALUES(?,?,?,?,?)", (tid, idx, w, h, comp))
    # Un composant n'a qu'une case : rangé ici, il quitte celle d'un autre meuble.
    placed = [int(v) for v in assignments.values() if v]
    if placed:
        ph = ",".join("?" * len(placed))
        db.execute(f"""UPDATE cells SET component_id = NULL WHERE component_id IN ({ph})
                       AND tray_id IN (SELECT id FROM trays WHERE storage_id <> ?)""", placed + [storage_id])
        db.execute("DELETE FROM cells WHERE component_id IS NULL AND width = 1 AND height = 1")
    db.commit()


def absorbed_cells(code, cols, rows, sizes):
    """Cellules masquées car couvertes par une case multi-unités."""
    absorbed = set()
    for cell_id, size in sizes.items():
        if not cell_id.startswith(code):
            continue
        suffix = cell_id[len(code):]
        if not suffix.isdigit():
            continue
        idx = int(suffix)
        if idx < 1 or idx > cols * rows:
            continue
        try:
            sw, sh = (int(x) for x in size.split("x"))
        except ValueError:
            continue
        if sw == 1 and sh == 1:
            continue
        col, row = (idx - 1) % cols, (idx - 1) // cols
        for r in range(row, min(row + sh, rows)):
            for c in range(col, min(col + sw, cols)):
                if r == row and c == col:
                    continue
                absorbed.add(f"{code}{r * cols + c + 1}")
    return absorbed


def _clamp(v, lo, hi, default):
    try:
        return max(lo, min(hi, int(v)))
    except (TypeError, ValueError):
        return default


def create_tray(storage_id, code, name, cols, rows):
    """Crée un plateau. Renvoie (tray_id, None) ou (None, message d'erreur)."""
    code = re.sub(r"[^A-Za-z]", "", (code or "")).upper()[:4]
    if not code:
        return None, "Le code du plateau doit contenir au moins une lettre (A, B, C…)."
    cols = _clamp(cols, 1, 30, 10)
    rows = _clamp(rows, 1, 30, 5)
    db = get_db()
    if db.execute("SELECT 1 FROM trays WHERE storage_id = ? AND code = ?",
                  (storage_id, code)).fetchone():
        return None, f"Le plateau « {code} » existe déjà."
    pos = db.execute("SELECT COALESCE(MAX(position), 0) + 1 FROM trays WHERE storage_id = ?",
                     (storage_id,)).fetchone()[0]
    cur = db.execute(
        "INSERT INTO trays(storage_id, code, name, cols, rows, position) VALUES(?,?,?,?,?,?)",
        (storage_id, code, (name or "").strip()[:60], cols, rows, pos))
    db.commit()
    return cur.lastrowid, None


def update_tray(tray_id, name, cols, rows, color=None):
    """Met à jour un plateau ; supprime les cellules hors de la nouvelle grille."""
    cols = _clamp(cols, 1, 30, 10)
    rows = _clamp(rows, 1, 30, 5)
    db = get_db()
    color = (color or "").strip()[:9] or None
    db.execute("UPDATE trays SET name = ?, cols = ?, rows = ?, color = ? WHERE id = ?",
               ((name or "").strip()[:60], cols, rows, color, tray_id))
    db.execute("DELETE FROM cells WHERE tray_id = ? AND idx > ?", (tray_id, cols * rows))
    db.commit()


def delete_tray(tray_id):
    db = get_db()
    db.execute("DELETE FROM trays WHERE id = ?", (tray_id,))  # cascade -> cells
    db.commit()


# ── Cases libres (ajout de composant) ─────────────────────────────────
def all_trays():
    """Tous les plateaux de tous les rangements, dans l'ordre d'affichage."""
    return get_db().execute(
        """SELECT t.id, t.code, t.name, t.cols, t.rows, s.id AS storage_id, s.name AS storage,
                  IFNULL(s.prefix, '') AS prefix
           FROM trays t JOIN storages s ON s.id = t.storage_id
           ORDER BY s.position, s.name, t.position, t.code""").fetchall()


def tray_grid(tray_id):
    """Cases visibles d'un plateau (hors cases absorbées par une case multi-unités),
    avec leur occupant et sa catégorie. None si le plateau n'existe pas."""
    db = get_db()
    t = db.execute(
        """SELECT t.id, t.code, t.name, t.cols, t.rows, s.id AS storage_id, s.name AS storage,
                  IFNULL(s.prefix, '') AS prefix
           FROM trays t JOIN storages s ON s.id = t.storage_id WHERE t.id = ?""", (tray_id,)).fetchone()
    if not t:
        return None
    rows = db.execute(
        """SELECT c.idx, c.width, c.height, c.component_id, comp.description, comp.category_id,
                  cat.full_path AS category_path
           FROM cells c LEFT JOIN components comp ON comp.id = c.component_id
           LEFT JOIN categories cat ON cat.id = comp.category_id
           WHERE c.tray_id = ?""", (tray_id,)).fetchall()
    by_idx = {r["idx"]: r for r in rows}
    sizes = {f"{t['code']}{r['idx']}": f"{r['width']}x{r['height']}" for r in rows
             if (r["width"], r["height"]) != (1, 1)}
    absorbed = absorbed_cells(t["code"], t["cols"], t["rows"], sizes)
    cells = []
    for idx in range(1, t["cols"] * t["rows"] + 1):
        if f"{t['code']}{idx}" in absorbed:
            continue
        r = by_idx.get(idx)
        cells.append({"idx": idx, "w": r["width"] if r else 1, "h": r["height"] if r else 1,
                      "used": bool(r and r["component_id"]), "desc": (r["description"] if r else "") or "",
                      "category_id": r["category_id"] if r else None,
                      "category_path": (r["category_path"] if r else "") or ""})
    return {"tray": dict(t), "cells": cells}


def assign(tray_id, idx, component_id):
    """Range un composant dans une case libre. False si la case est prise ou n'existe pas."""
    grid = tray_grid(tray_id)
    cell = next((c for c in grid["cells"] if c["idx"] == idx), None) if grid else None
    if not cell or cell["used"]:
        return False
    db = get_db()
    if db.execute("SELECT 1 FROM cells WHERE tray_id = ? AND idx = ?", (tray_id, idx)).fetchone():
        db.execute("UPDATE cells SET component_id = ? WHERE tray_id = ? AND idx = ?", (component_id, tray_id, idx))
    else:
        db.execute("INSERT INTO cells(tray_id, idx, width, height, component_id) VALUES(?,?,1,1,?)",
                   (tray_id, idx, component_id))
    db.commit()
    return True
