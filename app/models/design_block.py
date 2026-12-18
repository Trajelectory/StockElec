"""Modèle « blocs de conception » : galerie de sous-circuits KiCad réutilisables
(symboles/fils de schéma + pistes PCB), à l'image des Design Blocks de KiCad 10.

Chaque bloc porte une fiche (nom, description, tags), une vignette optionnelle,
et un ou plusieurs fichiers (.kicad_sch, .kicad_pcb, archive .zip du dossier
de bloc complet…).
"""
from app.database import get_db

FILE_KINDS = [
    ("sch", "Schéma (.kicad_sch)"), ("pcb", "PCB (.kicad_pcb)"),
    ("json", "Métadonnées (.json)"), ("archive", "Archive du bloc (.zip)"), ("other", "Autre"),
]


# ── Blocs ─────────────────────────────────────────────────────────────
def list_all():
    return get_db().execute("SELECT * FROM design_blocks ORDER BY updated_at DESC").fetchall()


def get(block_id):
    return get_db().execute("SELECT * FROM design_blocks WHERE id = ?", (block_id,)).fetchone()


def create(data):
    db = get_db()
    cur = db.execute(
        "INSERT INTO design_blocks (name, description, tags) VALUES (?,?,?)",
        (data.get("name") or "Sans nom", data.get("description", ""), data.get("tags", "")))
    db.commit()
    return cur.lastrowid


def update(block_id, data):
    db = get_db()
    db.execute(
        "UPDATE design_blocks SET name=?, description=?, tags=?, updated_at=datetime('now') WHERE id=?",
        (data.get("name") or "Sans nom", data.get("description", ""), data.get("tags", ""), block_id))
    db.commit()


def touch(block_id):
    db = get_db()
    db.execute("UPDATE design_blocks SET updated_at=datetime('now') WHERE id=?", (block_id,))
    db.commit()


def delete(block_id):
    db = get_db()
    db.execute("DELETE FROM design_blocks WHERE id=?", (block_id,))
    db.commit()


def set_thumbnail(block_id, filename):
    db = get_db()
    db.execute("UPDATE design_blocks SET thumbnail=?, updated_at=datetime('now') WHERE id=?",
               (filename or "", block_id))
    db.commit()


def tag_list(block):
    return [t.strip() for t in (block["tags"] or "").split(",") if t.strip()]


# ── Fichiers ──────────────────────────────────────────────────────────
def add_file(block_id, kind, filename, path, size):
    db = get_db()
    cur = db.execute(
        "INSERT INTO design_block_files (block_id, kind, filename, path, size) VALUES (?,?,?,?,?)",
        (block_id, kind, filename, path, size))
    db.commit()
    touch(block_id)
    return cur.lastrowid


def files(block_id):
    return get_db().execute(
        "SELECT * FROM design_block_files WHERE block_id=? ORDER BY created_at DESC", (block_id,)).fetchall()


def get_file(file_id):
    return get_db().execute("SELECT * FROM design_block_files WHERE id=?", (file_id,)).fetchone()


def delete_file(file_id):
    db = get_db()
    row = get_file(file_id)
    db.execute("DELETE FROM design_block_files WHERE id=?", (file_id,))
    db.commit()
    return row
