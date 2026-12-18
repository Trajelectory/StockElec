"""Arbre des catégories (sources LCSC ou créées à la main)."""
from app.database import get_db


def all_tree():
    """Toutes les catégories, triées par chemin complet."""
    rows = get_db().execute(
        "SELECT id, parent_id, name, full_path FROM categories ORDER BY full_path"
    ).fetchall()
    return rows


def get(cat_id):
    if cat_id is None:
        return None
    return get_db().execute(
        "SELECT id, parent_id, name, full_path FROM categories WHERE id = ?",
        (cat_id,),
    ).fetchone()


def ensure(cat_id, path, parent_id=None, parent_name=None):
    """Crée la catégorie (et son parent) si absente. `path` = 'Parent / Feuille'."""
    if cat_id is None:
        return None
    db = get_db()
    if parent_id is not None and parent_name:
        db.execute(
            "INSERT OR IGNORE INTO categories(id, parent_id, name, full_path) "
            "VALUES(?,?,?,?)",
            (parent_id, None, parent_name, parent_name),
        )
    leaf = path.split(" / ")[-1] if path else str(cat_id)
    db.execute(
        "INSERT OR IGNORE INTO categories(id, parent_id, name, full_path) "
        "VALUES(?,?,?,?)",
        (cat_id, parent_id, leaf, path or leaf),
    )
    db.commit()
    return cat_id


def tree():
    """Catégories en arbre (parents -> enfants) ; `n` = compte direct, `total` = sous-arbre compris."""
    rows = get_db().execute("""
        SELECT c.id, c.parent_id, c.name, c.full_path, COUNT(comp.id) AS n
        FROM categories c LEFT JOIN components comp ON comp.category_id = c.id
        GROUP BY c.id, c.parent_id, c.name, c.full_path
    """).fetchall()
    nodes = {r["id"]: {"id": r["id"], "parent_id": r["parent_id"], "name": r["name"],
                       "full_path": r["full_path"], "n": r["n"], "children": []} for r in rows}
    roots = []
    for n in nodes.values():
        p = n["parent_id"]
        (nodes[p]["children"] if (p and p in nodes) else roots).append(n)

    def _sort(lst):
        lst.sort(key=lambda x: (x["name"] or "").lower())
        for x in lst:
            _sort(x["children"])
            x["total"] = x["n"] + sum(k["total"] for k in x["children"])
    _sort(roots)
    return roots


def descendants(cat_id):
    """La catégorie et toutes ses sous-catégories (ids)."""
    rows = get_db().execute("""
        WITH RECURSIVE sub(id) AS (
            SELECT ? UNION SELECT c.id FROM categories c JOIN sub ON c.parent_id = sub.id)
        SELECT id FROM sub""", (cat_id,)).fetchall()
    return [r[0] for r in rows]


def ancestors(cat_id):
    """Ensemble des id de la catégorie jusqu'à la racine (incluse)."""
    ids, cur, db = set(), cat_id, get_db()
    while cur:
        ids.add(cur)
        row = db.execute("SELECT parent_id FROM categories WHERE id = ?", (cur,)).fetchone()
        cur = row["parent_id"] if row else None
    return ids


def create_custom(name, parent_id=None):
    """Crée une catégorie personnelle (id négatif pour ne jamais heurter les id LCSC)."""
    name = (name or "").strip()
    if not name:
        return None, "Nom de catégorie vide."
    db = get_db()
    parent_id = parent_id or None
    dup = db.execute(
        "SELECT id FROM categories WHERE name = ? AND IFNULL(parent_id,0) = IFNULL(?,0)",
        (name, parent_id)).fetchone()
    if dup:
        return dup["id"], "Cette catégorie existe déjà."
    if parent_id:
        p = db.execute("SELECT full_path, name FROM categories WHERE id = ?", (parent_id,)).fetchone()
        full = ((p["full_path"] or p["name"]) + " / " + name) if p else name
    else:
        full = name
    mn = db.execute("SELECT COALESCE(MIN(id), 0) FROM categories").fetchone()[0]
    new_id = min(0, mn) - 1
    db.execute("INSERT INTO categories(id, parent_id, name, full_path) VALUES(?,?,?,?)",
               (new_id, parent_id, name, full))
    db.commit()
    return new_id, None


def delete(cat_id):
    """Supprime une catégorie : ses composants et sous-catégories sont détachés."""
    db = get_db()
    db.execute("UPDATE components SET category_id = NULL WHERE category_id = ?", (cat_id,))
    db.execute("UPDATE categories SET parent_id = NULL WHERE parent_id = ?", (cat_id,))
    db.execute("DELETE FROM categories WHERE id = ?", (cat_id,))
    db.commit()


def rename(cat_id, name):
    """Renomme une catégorie et recalcule le chemin complet de tout son sous-arbre.
    Les couleurs personnalisées suivent le nouveau chemin. Renvoie (ok, erreur)."""
    import json
    from app.models import settings as settings_model
    name = " ".join((name or "").split())
    if not name or "/" in name:
        return False, "Nom vide ou contenant « / »."
    db = get_db()
    cat = get(cat_id)
    if cat is None:
        return False, "Catégorie introuvable."
    parent = get(cat["parent_id"]) if cat["parent_id"] else None
    new_path = f"{parent['full_path']} / {name}" if parent else name
    old_path = cat["full_path"]
    db.execute("UPDATE categories SET name = ? WHERE id = ?", (name, cat_id))
    renamed = {}
    for row in db.execute("SELECT id, full_path FROM categories WHERE full_path = ? OR full_path LIKE ?",
                          (old_path, old_path + " / %")).fetchall():
        path = new_path + row["full_path"][len(old_path):]
        db.execute("UPDATE categories SET full_path = ? WHERE id = ?", (path, row["id"]))
        renamed[row["full_path"]] = path
    db.commit()
    try:
        palette = json.loads(settings_model.get("category_colors", "{}") or "{}")
        palette = {renamed.get(k, k): v for k, v in palette.items()}
        settings_model.set("category_colors", json.dumps(palette))
    except ValueError:
        pass
    return True, None


def delete_empty():
    """Supprime les catégories sans aucun composant dans leur sous-arbre. Renvoie le nombre supprimé."""
    gone = 0

    def walk(nodes):
        nonlocal gone
        for c in nodes:
            walk(c["children"])
            if c["total"] == 0:
                delete(c["id"])
                gone += 1
    walk(tree())
    return gone
