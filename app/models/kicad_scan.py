"""Projets KiCad détectés sur le disque : projets ignorés et dernier import de chaque schéma.

Le lien projet ↔ schéma reste `projects.kicad_sch` (celui du copilote) ; cette table ne
garde que ce qui n'a pas d'autre place : « ignoré » et l'instantané de la BOM au dernier
import, qui sert à afficher les changements depuis.
"""
import json

from app.database import get_db


def _key(path):
    import os
    return os.path.normcase(os.path.abspath(path))


def all_rows():
    return {r["sch_key"]: r for r in get_db().execute("SELECT * FROM kicad_scan").fetchall()}


def _upsert(path, **cols):
    db = get_db()
    k = _key(path)
    row = db.execute("SELECT sch_key FROM kicad_scan WHERE sch_key=?", (k,)).fetchone()
    if row is None:
        db.execute("INSERT INTO kicad_scan (sch_key, sch_path) VALUES (?, ?)", (k, path))
    sets = ", ".join(f"{c}=?" for c in cols)
    db.execute(f"UPDATE kicad_scan SET {sets}, sch_path=? WHERE sch_key=?", (*cols.values(), path, k))
    db.commit()


def set_ignored(path, ignored):
    _upsert(path, ignored=1 if ignored else 0)


def save_import(path, sig, refs):
    _upsert(path, imported_sig=sig or "", imported_refs=json.dumps(refs), imported_at=_now())


def imported_refs(row):
    try:
        return json.loads(row["imported_refs"]) if row and row["imported_refs"] else None
    except ValueError:
        return None


def _now():
    from datetime import datetime
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")
