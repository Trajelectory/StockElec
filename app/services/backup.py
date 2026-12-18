"""Sauvegardes : archive .zip téléchargeable et copie automatique quotidienne de la base.

La base est copiée avec l'API de sauvegarde SQLite (cohérente même pendant une
écriture), puis les clés API sont vidées dans la copie : une sauvegarde peut
traîner sur une clé USB ou un cloud sans exposer les comptes fournisseurs."""
import glob
import os
import sqlite3
import tempfile
import zipfile
from datetime import date, datetime

from app.services.suppliers import registry

SECRET_KEYS = ("track17_api_key", "trackingmore_api_key",
               *(field for s in registry.API_SUPPLIERS for field, _ in s.api.SETTINGS["fields"]))
KEEP_AUTO = 14


def _copy_db(src, dest):
    with sqlite3.connect(src) as a, sqlite3.connect(dest) as b:
        a.backup(b)
        b.execute(f"UPDATE settings SET value = '' WHERE key IN ({','.join('?' * len(SECRET_KEYS))})", SECRET_KEYS)
        b.commit()


def make_zip(db_path, instance_dir, full=False):
    """Crée l'archive dans un fichier temporaire et renvoie son chemin.
    full=True ajoute images et fichiers de projets (pas la bibliothèque KiCad, qui se régénère)."""
    tmpdir = tempfile.mkdtemp(prefix="stockelec-")
    db_copy = os.path.join(tmpdir, "stock.db")
    _copy_db(db_path, db_copy)
    out = os.path.join(tmpdir, f"stockelec-{datetime.now():%Y-%m-%d-%H%M}{'-complet' if full else ''}.zip")
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        z.write(db_copy, "instance/stock.db")
        if full:
            for sub in ("media", "projects"):
                root = os.path.join(instance_dir, sub)
                for base, _, files in os.walk(root):
                    for f in files:
                        p = os.path.join(base, f)
                        z.write(p, os.path.relpath(p, os.path.dirname(instance_dir)))
        z.writestr("LISEZMOI.txt", "Sauvegarde StockElec.\nPour restaurer : arrête StockElec, remplace le dossier "
                                   "instance/ (ou seulement instance/stock.db) par celui de l'archive, relance.\n"
                                   "Les clés API ne sont pas incluses : ressaisis-les dans Réglages → Intégrations.\n")
    os.remove(db_copy)
    return out


def snapshot(db_path, folder, label="auto"):
    """Copie datée de la base dans `folder` ; garde les KEEP_AUTO plus récentes de ce type."""
    os.makedirs(folder, exist_ok=True)
    dest = os.path.join(folder, f"stock-{label}-{datetime.now():%Y-%m-%d-%H%M%S}.db")
    _copy_db(db_path, dest)
    old = sorted(glob.glob(os.path.join(folder, f"stock-{label}-*.db")))[:-KEEP_AUTO]
    for f in old:
        try:
            os.remove(f)
        except OSError:
            pass
    return dest


def auto_backup_if_due(app):
    """Au démarrage : une copie par jour si l'option est active. Ne bloque jamais le lancement."""
    from app.models import settings as settings_model
    with app.app_context():
        try:
            if settings_model.get("backup_auto", "") != "1":
                return None
            folder = settings_model.get("backup_dir", "").strip() or os.path.join(app.config["INSTANCE_DIR"], "backups")
            if settings_model.get("backup_auto_last", "") == date.today().isoformat():
                return None
            path = snapshot(app.config["DATABASE"], folder)
            settings_model.set("backup_auto_last", date.today().isoformat())
            settings_model.set("backup_last_at", datetime.now().isoformat(timespec="seconds"))
            return path
        except Exception as e:  # disque plein, dossier débranché… : on n'empêche pas l'appli de démarrer
            app.logger.warning("Copie automatique de la base impossible : %s", e)
            return None
