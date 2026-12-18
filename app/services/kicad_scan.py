"""Recherche des projets KiCad dans des dossiers racine et lecture de ce qui sert à leur fiche.

Tout est lu directement dans les fichiers (pas besoin de KiCad) :
- cartouche du schéma racine (titre, révision, date, commentaires) ;
- BOM via kicad_live (feuilles hiérarchiques comprises, mêmes règles que le copilote) ;
- PCB : taille de la carte (Edge.Cuts) et nombre de couches cuivre ;
- dépôt git (remote « origin »), présence de Gerbers.
Les lectures coûteuses sont mises en cache selon la date de modification des fichiers.
"""
import configparser
import glob
import os
import re
import threading
import time

from app.services import kicad_live, sexpr

SKIP_DIRS = {".git", ".svn", ".history", "__pycache__", "node_modules", "venv", ".venv", "fp-info-cache"}
MAX_DEPTH = 7
_GERBER_EXT = {".gbr", ".gtl", ".gbl", ".gko", ".gm1", ".gts", ".gbs", ".gto", ".gbo", ".drl"}
_REV_IN_NAME = re.compile(r"(?:^|[ _\-.(])(rev(?:ision)?[ _\-.]?[a-z0-9][a-z0-9.]*|v\d+(?:\.\d+)*[a-z]?)(?=$|[ _\-.)])", re.I)

_cache = {}
_lock = threading.Lock()


def _cached(kind, path, fn):
    try:
        m = os.path.getmtime(path)
    except OSError:
        return None
    k = (kind, path)
    with _lock:
        hit = _cache.get(k)
        if hit and hit[0] == m:
            return hit[1]
    val = fn(path)
    with _lock:
        _cache[k] = (m, val)
    return val


def clear_cache():
    with _lock:
        _cache.clear()
        _found.update(key=None, t=0, list=[])


# ───────── Recherche ─────────
_found = {"key": None, "t": 0, "list": []}


def find_projects(roots, max_age=20):
    """Chemins des .kicad_sch racine (un par .kicad_pro) sous les dossiers donnés.
    Résultat gardé quelques secondes : les vignettes d'une même page ne refont pas le parcours."""
    key = tuple(roots)
    with _lock:
        if _found["key"] == key and time.time() - _found["t"] < max_age:
            return list(_found["list"])
    found = _walk(roots)
    with _lock:
        _found.update(key=key, t=time.time(), list=found)
    return list(found)


def _walk(roots):
    found, seen = [], set()
    for root in roots:
        root = os.path.expanduser(root.strip().strip('"'))
        if not root or not os.path.isdir(root):
            continue
        base_depth = root.rstrip("\\/").count(os.sep)
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in SKIP_DIRS and not d.lower().endswith("-backups")
                           and not d.startswith(".")]
            if dirpath.count(os.sep) - base_depth >= MAX_DEPTH:
                dirnames[:] = []
            for f in filenames:
                if not f.lower().endswith(".kicad_pro"):
                    continue
                sch = os.path.join(dirpath, f[:-len(".kicad_pro")] + ".kicad_sch")
                k = os.path.normcase(os.path.abspath(sch))
                if k in seen:
                    continue
                seen.add(k)
                found.append(sch)
    return sorted(found, key=lambda p: os.path.basename(p).lower())


# ───────── Cartouche ─────────
def _title_block(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        head = fh.read(60000)
    i = head.find("(title_block")
    out = {"title": "", "rev": "", "date": "", "company": "", "comments": []}
    if i < 0:
        return out
    depth, j = 0, i
    while j < len(head):
        c = head[j]
        if c == '"':
            j += 1
            while j < len(head) and head[j] != '"':
                j += 2 if head[j] == "\\" else 1
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                break
        j += 1
    try:
        tb = sexpr.parse(head[i:j + 1])
    except Exception:
        return out
    for c in tb[1:]:
        if isinstance(c, list) and len(c) >= 2:
            if c[0] in ("title", "rev", "date", "company"):
                out[c[0]] = str(c[1]).strip()
            elif c[0] == "comment" and len(c) >= 3 and str(c[2]).strip():
                out["comments"].append(str(c[2]).strip())
    return out


def title_block(path):
    return _cached("tb", path, _title_block) or {"title": "", "rev": "", "date": "", "company": "", "comments": []}


def rev_from_name(sch_path):
    """Révision lue dans le nom du fichier ou du dossier (« _v2 », « RevB »…), sinon ''."""
    for name in (os.path.splitext(os.path.basename(sch_path))[0], os.path.basename(os.path.dirname(sch_path))):
        m = _REV_IN_NAME.search(name)
        if m:
            return m.group(1)
    return ""


# ───────── PCB ─────────
_NUM = r"(-?\d+(?:\.\d+)?)"
_PT = re.compile(r"\((?:start|end|xy|mid|center)\s+" + _NUM + r"\s+" + _NUM + r"\)")
_CU = re.compile(r'\(\s*\d+\s+"[^"]*\.Cu"\s+(?:signal|power|mixed|jumper)')


def _pcb_info(path):
    with open(path, encoding="utf-8", errors="replace") as fh:
        txt = fh.read()
    lay = txt.find("(layers")
    layers_block = txt[lay:txt.find("(setup", lay)] if lay >= 0 else ""
    copper = len(_CU.findall(layers_block))
    xs, ys = [], []
    for m in re.finditer(r"\n\s*\(gr_(?:line|rect|arc|circle|poly|curve)\b", txt):
        end = txt.find("\n\t(", m.end())
        chunk = txt[m.start():end if end > 0 else m.start() + 4000]
        if '"Edge.Cuts"' not in chunk:
            continue
        for x, y in _PT.findall(chunk):
            xs.append(float(x)); ys.append(float(y))
    size = (round(max(xs) - min(xs), 1), round(max(ys) - min(ys), 1)) if xs else None
    return {"copper": copper or None, "size": size}


def pcb_info(sch_path):
    p = os.path.splitext(sch_path)[0] + ".kicad_pcb"
    if not os.path.isfile(p):
        return None
    info = _cached("pcb", p, _pcb_info)
    return dict(info or {}, path=p)


# ───────── Dossier : git, Gerbers, activité ─────────
def git_remote(sch_path):
    d = os.path.dirname(os.path.abspath(sch_path))
    for _ in range(5):
        cfg = os.path.join(d, ".git", "config")
        if os.path.isfile(cfg):
            cp = configparser.ConfigParser()
            try:
                cp.read(cfg, encoding="utf-8")
                url = cp.get('remote "origin"', "url", fallback="")
            except configparser.Error:
                url = ""
            m = re.match(r"git@([^:]+):(.+?)(?:\.git)?$", url)
            if m:
                url = f"https://{m.group(1)}/{m.group(2)}"
            elif url.endswith(".git"):
                url = url[:-4]
            return url or "(dépôt local)"
        parent = os.path.dirname(d)
        if parent == d:
            break
        d = parent
    return ""


def has_gerbers(sch_path):
    d = os.path.dirname(sch_path)
    for pattern in ("*", "*/*"):
        for f in glob.glob(os.path.join(d, pattern)):
            low = os.path.basename(f).lower()
            if os.path.splitext(low)[1] in _GERBER_EXT or (low.endswith(".zip") and "gerber" in low):
                return True
    return False


def last_change(sch_path):
    """Date de modification la plus récente parmi les fichiers KiCad du projet (secondes epoch)."""
    base = os.path.splitext(sch_path)[0]
    times = []
    for ext in (".kicad_sch", ".kicad_pcb", ".kicad_pro"):
        try:
            times.append(os.path.getmtime(base + ext))
        except OSError:
            pass
    data = kicad_live.load(sch_path) if os.path.isfile(sch_path) else {}
    for f in (data.get("files") or {}):
        try:
            times.append(os.path.getmtime(f))
        except OSError:
            pass
    return max(times) if times else 0


def suggest_status(has_pcb, gerbers, mtime):
    """(statut StockElec proposé, raison). Ce n'est qu'une valeur de départ, modifiable à l'import."""
    months = (time.time() - mtime) / (30 * 86400) if mtime else 0
    if months > 6:
        return "archived", f"pas modifié depuis {int(months)} mois"
    if gerbers:
        return "wip", "Gerbers trouvés : prêt à commander ?"
    if has_pcb:
        return "wip", "PCB en cours"
    return "idea", "schéma sans PCB"
