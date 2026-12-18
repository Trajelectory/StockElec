"""Maintenance de la base. La table `settings` (clés API, réglages) n'est JAMAIS touchée."""
from app.database import get_db


def wipe(parts):
    """Vide des groupes de données choisis et renvoie le nombre d'éléments supprimés.

    Groupes : inventory, projects, storage, categories.
    La table `settings` (clés API Mouser/DigiKey, URL de base, couleurs, etc.)
    n'est jamais modifiée.
    """
    db = get_db()
    parts = set(parts)
    done = {}

    def n(table):
        return db.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

    if "inventory" in parts:
        done["composants"] = n("components")
        done["mouvements"] = n("stock_movements")
        db.execute("DELETE FROM stock_movements")
        db.execute("UPDATE cells SET component_id = NULL")
        db.execute("UPDATE project_bom SET component_id = NULL")
        db.execute("DELETE FROM components")

    if "projects" in parts:
        done["projets"] = n("projects")
        db.execute("DELETE FROM project_bom")
        db.execute("DELETE FROM project_files")
        db.execute("DELETE FROM projects")

    if "storage" in parts:
        done["rangements"] = n("storages")
        db.execute("DELETE FROM cells")
        db.execute("DELETE FROM trays")
        db.execute("DELETE FROM storages")

    if "categories" in parts:
        done["catégories"] = n("categories")
        db.execute("UPDATE components SET category_id = NULL")
        db.execute("DELETE FROM categories")

    db.commit()
    return done
