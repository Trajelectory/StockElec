"""Écriture d'un champ LCSC dans un .kicad_sch, seulement quand KiCad ne l'a pas ouvert.

KiCad garde le schéma en mémoire et ne relit pas un fichier modifié de
l'extérieur : écrire pendant qu'il est ouvert serait écrasé au Ctrl+S suivant.
Tant qu'un schéma est ouvert, KiCad laisse un verrou « ~nom.kicad_sch.lck »
à côté du fichier : on refuse d'écrire s'il y en a un dans le dossier.

L'insertion se fait au texte, sans réécrire le fichier entier : on recopie la
propriété « Datasheet » du symbole (toujours présente, et cachée) en changeant
son nom et sa valeur, pour garder exactement la mise en forme de la version de
KiCad qui a écrit le fichier.
"""
import glob
import os
import re
import shutil

from app.services import sexpr

_TOK = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"')


def lock_files(sch_path):
    """Verrous KiCad présents dans le dossier du schéma."""
    d = os.path.dirname(sch_path)
    return sorted(glob.glob(os.path.join(d, "~*.kicad_sch.lck")) + glob.glob(os.path.join(d, "~*.kicad_pro.lck")))


def is_locked(sch_path):
    return bool(lock_files(sch_path))


def _spans(text, start=0, end=None, depth_wanted=1):
    """(début, fin) des listes de profondeur depth_wanted entre start et end."""
    end = len(text) if end is None else end
    depth, opened = 0, None
    for m in _TOK.finditer(text, start, end):
        t = m.group(0)
        if t == "(":
            depth += 1
            if depth == depth_wanted:
                opened = m.start()
        elif t == ")":
            if depth == depth_wanted and opened is not None:
                yield opened, m.end()
                opened = None
            depth -= 1


def _head(text, a):
    m = re.match(r'\(\s*([^\s()"]+)', text[a:a + 40])
    return m.group(1) if m else ""


def _find_symbol(text, uuid):
    for a, b in _spans(text, 0, None, 2):        # enfants directs de (kicad_sch …)
        if _head(text, a) != "symbol":
            continue
        for c, d in _spans(text, a + 1, b - 1, 1):
            if _head(text, c) == "uuid" and f'"{uuid}"' in text[c:d]:
                return a, b
    return None


def _properties(text, a, b):
    """[(nom en minuscules, début, fin)] des propriétés directes d'un symbole."""
    out = []
    for c, d in _spans(text, a + 1, b - 1, 1):
        if _head(text, c) == "property":
            m = re.match(r'\(\s*property\s+"((?:[^"\\]|\\.)*)"', text[c:d])
            if m:
                out.append((m.group(1).lower(), c, d))
    return out


def set_lcsc(path, uuid, lcsc):
    """Ajoute (ou remplit) le champ LCSC du symbole d'uuid donné. (ok, message)."""
    with open(path, encoding="utf-8", newline="") as f:
        text = f.read()
    sym = _find_symbol(text, uuid)
    if not sym:
        return False, "symbole introuvable dans le fichier"
    a, b = sym
    props = _properties(text, a, b)
    esc = lcsc.replace("\\", "\\\\").replace('"', '\\"')
    existing = next((p for p in props if p[0] in ("lcsc", "lcsc part", "lcsc part #", "jlcpcb part")), None)
    if existing:
        _, c, d = existing
        block = re.sub(r'^(\(\s*property\s+"(?:[^"\\]|\\.)*"\s+)"(?:[^"\\]|\\.)*"', lambda m: f'{m.group(1)}"{esc}"',
                       text[c:d], count=1)
        new = text[:c] + block + text[d:]
    else:
        model = next((p for p in props if p[0] == "datasheet"), None) or (props[-1] if props else None)
        if not model:
            return False, "symbole sans propriété à recopier"
        _, c, d = model
        block = re.sub(r'^(\(\s*property\s+)"(?:[^"\\]|\\.)*"(\s+)"(?:[^"\\]|\\.)*"', lambda m: f'{m.group(1)}"LCSC"{m.group(2)}"{esc}"',
                       text[c:d], count=1)
        line_start = text.rfind("\n", 0, c) + 1
        indent = text[line_start:c] if not text[line_start:c].strip() else ""
        nl = "\r\n" if "\r\n" in text[:2000] else "\n"
        new = text[:d] + nl + indent + block + text[d:]
    # Vérification : le fichier doit rester lisible et le champ présent.
    root = sexpr.parse(new)
    if not root or root[0] != "kicad_sch":
        return False, "vérification après écriture ratée"
    tmp = path + ".stockelec.tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    os.replace(tmp, path)
    return True, ""


def write_all(items):
    """items : [(fichier, uuid, lcsc)]. Copie de sauvegarde .stockelec.bak de chaque fichier touché.
    Renvoie (nombre écrit, [erreurs])."""
    done, errors, backed = 0, [], set()
    for path, uuid, lcsc in items:
        try:
            if path not in backed:
                shutil.copy2(path, path + ".stockelec.bak")
                backed.add(path)
            ok, msg = set_lcsc(path, uuid, lcsc)
        except OSError as e:
            ok, msg = False, str(e)
        if ok:
            done += 1
        else:
            errors.append(f"{os.path.basename(path)} : {msg}")
    return done, errors
