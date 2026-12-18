"""Image d'aperçu d'un projet : rendu 3D de la carte par kicad-cli (« pcb render », KiCad 8+).

Le rendu se fait par lancer-de-rayons en mémoire, sans fenêtre : une à quelques
secondes selon la carte et les modèles 3D. Sans kicad-cli, la fonction est absente.
"""
import os
import subprocess
import sys

VIEWS = {
    "top": ["--side", "top"],
    "iso": ["--side", "top", "--perspective", "--rotate", "-30,0,15", "--zoom", "1.05"],
}
FILENAME = "apercu_kicad.png"


def render(cli, pcb_path, out_path, view="top", width=1600, height=1000):
    """Rend la carte en PNG (fond transparent). (ok, message d'erreur)."""
    if not cli:
        return False, "kicad-cli introuvable (réglage du chemin dans le copilote)."
    if not os.path.isfile(pcb_path):
        return False, "Pas de fichier .kicad_pcb à côté du schéma."
    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    tmp = out_path + ".tmp.png"
    flags = {"creationflags": 0x08000000} if sys.platform == "win32" else {}   # pas de fenêtre console
    cmd = [cli, "pcb", "render", *VIEWS.get(view, VIEWS["top"]), "--quality", "basic", "--background", "transparent",
           "-w", str(width), "-h", str(height), "-o", tmp, pcb_path]
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=180, **flags)
    except subprocess.TimeoutExpired:
        return False, "Rendu trop long (plus de 3 minutes)."
    except OSError as e:
        return False, f"Impossible de lancer kicad-cli : {e}"
    if r.returncode != 0 or not os.path.isfile(tmp):
        msg = (r.stderr or r.stdout or "").strip().splitlines()
        return False, "kicad-cli : " + (msg[-1][:200] if msg else "échec du rendu (version de KiCad trop ancienne ?)")
    os.replace(tmp, out_path)
    return True, ""
