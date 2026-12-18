"""Petites vérifications pour la page Réglages : adresse sur le réseau, poppler, diagnostic."""
import os
import platform
import shutil
import socket
import subprocess
import sys

from app.database import get_db


def lan_ip():
    """IP de ce PC sur le réseau local (aucun paquet n'est réellement envoyé)."""
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            ip = s.getsockname()[0]
        return None if ip.startswith("127.") else ip
    except OSError:
        return None


def check_base_url(url):
    """(niveau, message) : ok | warn | err."""
    url = (url or "").strip()
    if not url:
        return "warn", "Vide : les QR encodent la réf. LCSC au lieu d'un lien vers la fiche."
    if not url.startswith(("http://", "https://")):
        return "err", "Doit commencer par http:// ou https://"
    if "localhost" in url or "127.0.0.1" in url:
        return "warn", "localhost ne marche que sur ce PC : le téléphone ne trouvera pas la fiche."
    return "ok", "Adresse valide : les nouveaux QR l'utilisent."


def poppler_exe(folder=""):
    exe = "pdftoppm.exe" if os.name == "nt" else "pdftoppm"
    if folder:
        path = os.path.join(folder, exe)
        return path if os.path.isfile(path) else None
    return shutil.which("pdftoppm")


def poppler_status(folder=""):
    """(trouvé, texte) ; la version est lue sur `pdftoppm -v`."""
    exe = poppler_exe(folder)
    if not exe:
        return False, "pdftoppm introuvable dans ce dossier" if folder else "poppler absent du PATH système"
    try:
        r = subprocess.run([exe, "-v"], capture_output=True, text=True, timeout=5)
        first = ((r.stderr or r.stdout or "").strip().splitlines() or [""])[0]
        ver = first.split()[-1] if first else ""
        return True, f"poppler {ver} trouvé" if ver else "poppler trouvé"
    except Exception:
        return True, "poppler trouvé"


def counts():
    db = get_db()
    q = lambda sql: db.execute(sql).fetchone()[0]  # noqa: E731
    return {"components": q("SELECT COUNT(*) FROM components"), "projects": q("SELECT COUNT(*) FROM projects"),
            "storages": q("SELECT COUNT(*) FROM storages"), "orders": q("SELECT COUNT(*) FROM orders")}


def dir_size(path):
    total = 0
    for base, _, files in os.walk(path):
        for f in files:
            try:
                total += os.path.getsize(os.path.join(base, f))
            except OSError:
                pass
    return total


def human(n):
    for unit in ("o", "Ko", "Mo", "Go"):
        if n < 1024 or unit == "Go":
            return f"{n:.0f} {unit}" if unit == "o" else f"{n:.1f} {unit}".replace(".", ",")
        n /= 1024


def diagnostic(db_path, extra=None):
    """Texte à copier quand on demande de l'aide."""
    try:
        import flask
        flask_v = flask.__version__ if hasattr(flask, "__version__") else ""
    except Exception:
        flask_v = ""
    c = counts()
    lines = [f"StockElec · Python {platform.python_version()} · Flask {flask_v} · {platform.system()} {platform.release()}",
             f"Base : {db_path}",
             f"{c['components']} composants · {c['projects']} projets · {c['storages']} rangements · {c['orders']} commandes",
             f"Exécutable : {sys.executable}"]
    lines += extra or []
    return "\n".join(lines)
