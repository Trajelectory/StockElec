"""Sélecteur de dossier natif, côté serveur.

N'a de sens que parce que StockElec tourne en local : le process Flask et
le navigateur sont sur la même machine, donc une fenêtre native ouverte par
le serveur apparaît bien devant l'utilisateur. Implémenté via un
sous-processus tkinter (isolé du thread Flask, qui peut ne pas être le
thread principal).
"""
import subprocess
import sys

_SCRIPT = """
import sys
import tkinter as tk
from tkinter import filedialog
root = tk.Tk()
root.withdraw()
root.attributes("-topmost", True)
path = filedialog.askdirectory(initialdir=sys.argv[1] or None, title="Choisir un dossier")
root.destroy()
print(path or "", end="")
"""


def available():
    try:
        r = subprocess.run([sys.executable, "-c", "import tkinter"],
                           capture_output=True, timeout=10)
        return r.returncode == 0
    except Exception:
        return False


def pick_folder(initial=""):
    """Ouvre le sélecteur natif (bloquant jusqu'au choix/annulation de l'utilisateur).

    Renvoie (ok, path_ou_message_erreur).
    """
    try:
        r = subprocess.run([sys.executable, "-c", _SCRIPT, initial or ""],
                           capture_output=True, text=True, timeout=180)
    except subprocess.TimeoutExpired:
        return False, "Délai dépassé (fenêtre restée ouverte trop longtemps)."
    except Exception as e:
        return False, str(e)
    if r.returncode != 0:
        stderr = (r.stderr or "").strip().splitlines()
        detail = stderr[-1] if stderr else "tkinter indisponible"
        return False, f"Impossible d'ouvrir le sélecteur : {detail}"
    path = (r.stdout or "").strip()
    return True, path  # path == "" si l'utilisateur a annulé
