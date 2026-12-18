"""Copilote KiCad : associations en attente (pièce du stock choisie pour un symbole
sans réf.) et journal des sauvegardes d'un projet."""
import json
import time

from app.database import get_db


# ───────── Associations ─────────
def associations(pid):
    """{ref: ligne} des associations en attente du projet."""
    rows = get_db().execute("""
        SELECT a.*, c.description, c.lcsc_part_number AS comp_lcsc, c.mpn AS comp_mpn
        FROM kicad_assoc a LEFT JOIN components c ON c.id = a.component_id
        WHERE a.project_id = ? ORDER BY a.id""", (pid,)).fetchall()
    return {r["ref"]: r for r in rows}


def associate(pid, refs, value, footprint, component_id, lcsc):
    db = get_db()
    for ref in refs:
        db.execute("""INSERT INTO kicad_assoc (project_id, ref, value, footprint, component_id, lcsc)
                      VALUES (?,?,?,?,?,?)
                      ON CONFLICT(project_id, ref) DO UPDATE SET value=excluded.value, footprint=excluded.footprint,
                        component_id=excluded.component_id, lcsc=excluded.lcsc,
                        created_at=datetime('now', 'localtime')""",
                   (pid, ref, value or "", footprint or "", component_id, lcsc or ""))
    db.commit()


def forget(pid, refs):
    if not refs:
        return
    db = get_db()
    db.execute(f"DELETE FROM kicad_assoc WHERE project_id = ? AND ref IN ({','.join('?' * len(refs))})",
               [pid, *refs])
    db.commit()


def apply(pid, symbols):
    """Symboles complétés des associations en attente (force_cid, pending) ; ménage de celles devenues inutiles."""
    assoc = associations(pid)
    done, out = [], []
    for s in symbols:
        s = dict(s)
        a = assoc.get(s["ref"])
        if a:
            if s["lcsc"] or s["mpn"]:
                done.append(s["ref"])            # le champ a été ajouté dans KiCad : plus rien à reporter
            elif (a["value"], a["footprint"]) != (s["value"], s["footprint"]) or not a["component_id"]:
                done.append(s["ref"])            # le symbole a changé depuis : association périmée
            else:
                s["force_cid"] = a["component_id"]
                s["pending"] = True
        out.append(s)
    present = {s["ref"] for s in symbols}
    done += [r for r in assoc if r not in present]
    if done:
        forget(pid, done)
    return out


def usage_counts(component_ids, exclude_pid):
    """{component_id: nombre de projets (hors celui-ci) qui l'utilisent}."""
    ids = [i for i in component_ids if i]
    if not ids:
        return {}
    rows = get_db().execute(f"""
        SELECT component_id AS cid, COUNT(DISTINCT project_id) AS n FROM project_bom
        WHERE component_id IN ({','.join('?' * len(ids))}) AND project_id != ?
        GROUP BY component_id""", [*ids, exclude_pid]).fetchall()
    return {r["cid"]: r["n"] for r in rows}


def reserved_elsewhere(component_ids, pid):
    """{component_id: (quantité réservée, [noms des projets])} par les autres projets réservés."""
    ids = [i for i in component_ids if i]
    if not ids:
        return {}
    rows = get_db().execute(f"""
        SELECT b.component_id AS cid, SUM(b.quantity * MAX(p.boards_planned, 1)) AS q,
               GROUP_CONCAT(DISTINCT p.name) AS names
        FROM project_bom b JOIN projects p ON p.id = b.project_id AND p.reserve = 1
        WHERE b.component_id IN ({','.join('?' * len(ids))}) AND p.id != ?
        GROUP BY b.component_id""", [*ids, pid]).fetchall()
    return {r["cid"]: (r["q"] or 0, (r["names"] or "").split(",")) for r in rows if r["q"]}


# ───────── Journal ─────────
def add_entry(pid, items, delta, cost, partial):
    db = get_db()
    db.execute("INSERT INTO kicad_journal (project_id, at, items, delta, cost, partial) VALUES (?,?,?,?,?,?)",
               (pid, time.time(), json.dumps(items, ensure_ascii=False), delta, cost, 1 if partial else 0))
    db.commit()


def journal(pid, limit=40):
    rows = get_db().execute("SELECT * FROM kicad_journal WHERE project_id = ? ORDER BY at DESC LIMIT ?",
                            (pid, limit)).fetchall()
    return [{**dict(r), "items": json.loads(r["items"] or "[]")} for r in rows]


def mark_in_notebook(ids):
    if not ids:
        return
    db = get_db()
    db.execute(f"UPDATE kicad_journal SET in_notebook = 1 WHERE id IN ({','.join('?' * len(ids))})", list(ids))
    db.commit()


def clear(pid):
    db = get_db()
    db.execute("DELETE FROM kicad_journal WHERE project_id = ?", (pid,))
    db.execute("DELETE FROM kicad_assoc WHERE project_id = ?", (pid,))
    db.commit()
