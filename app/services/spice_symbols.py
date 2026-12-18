"""Symboles KiCad et simulation : lecture des broches, écriture des champs Sim.*.

L'écriture se fait au texte (comme kicad_write) : on recopie la propriété
« Datasheet » du symbole, qui est toujours là et cachée, pour garder la mise
en forme de l'outil qui a écrit le fichier (JLC2KiCadLib ou KiCad lui-même).
Les anciens champs Sim.* et Spice_* du symbole sont remplacés.

Deux fichiers par composant : la copie du dossier composant (relue à chaque
fusion complète) et la librairie fusionnée de la catégorie (celle que KiCad
utilise). On écrit dans les deux pour qu'une future fusion ne perde rien.
"""
import glob
import os
import re
import shutil

from app.services import sexpr
from app.services.kicad_write import _spans, _head, _properties

_NAME = re.compile(r'\(\s*symbol\s+"((?:[^"\\]|\\.)*)"')


def _natural(num):
    m = re.match(r"(\d+)", num)
    return (0, int(m.group(1)), num) if m else (1, 0, num)


def symbol_file(comp_dir):
    files = sorted(glob.glob(os.path.join(comp_dir, "*.kicad_sym")))
    return files[0] if files else None


def read_symbol(path):
    """(nom du symbole, [(numéro, nom de broche)]) du premier symbole du fichier."""
    try:
        with open(path, encoding="utf-8") as f:
            root = sexpr.parse(f.read())
    except OSError:
        return None, []
    syms = sexpr.children(root, "symbol")
    if not syms:
        return None, []
    top = syms[0]
    name = top[1] if len(top) > 1 else None
    seen = {}

    def walk(node):
        for c in node:
            if isinstance(c, list) and c:
                if c[0] == "pin":
                    num = sexpr.child(c, "number")
                    nm = sexpr.child(c, "name")
                    if num and len(num) > 1:
                        seen.setdefault(num[1], nm[1] if nm and len(nm) > 1 else "")
                elif c[0] == "symbol":
                    walk(c)
    walk(top)
    pins = sorted(seen.items(), key=lambda kv: _natural(kv[0]))
    return name, pins


def merged_lib_path(comp_dir, prefix):
    cat_dir = os.path.dirname(comp_dir)
    cat = os.path.basename(cat_dir)
    p = os.path.join(cat_dir, f"{prefix}{cat}.kicad_sym")
    return p if os.path.isfile(p) else None


def _find_top_symbol(text, name):
    for a, b in _spans(text, 0, None, 2):
        if _head(text, a) != "symbol":
            continue
        m = _NAME.match(text, a)
        if m and m.group(1) == name:
            return a, b
    return None


def _esc(v):
    return str(v).replace("\\", "\\\\").replace('"', '\\"')


def set_fields(path, sym_name, fields):
    """Remplace les champs Sim.*/Spice_* du symbole par `fields` (ordre conservé).
    fields vide = suppression seule. Renvoie (ok, message)."""
    with open(path, encoding="utf-8", newline="") as f:
        text = f.read()
    span = _find_top_symbol(text, sym_name)
    if not span:
        return False, f"symbole « {sym_name} » absent de {os.path.basename(path)}"
    a, b = span
    props = _properties(text, a, b)
    # 1. retire les anciens champs (de la fin vers le début pour garder les positions)
    for name, c, d in sorted((p for p in props if p[0].startswith(("sim.", "spice_"))), key=lambda p: -p[1]):
        ls = text.rfind("\n", 0, c)
        cut_from = ls if ls != -1 and not text[ls + 1:c].strip() else c
        text = text[:cut_from] + text[d:]
        b -= d - cut_from
    if not fields:
        return _save(path, text)
    props = _properties(text, a, b)
    model = next((p for p in props if p[0] == "datasheet"), None) or (props[-1] if props else None)
    if not model:
        return False, "symbole sans propriété à recopier"
    _, c, d = model
    tpl = text[c:d]
    ids = [int(x) for x in re.findall(r"\(\s*id\s+(\d+)\s*\)", text[a:b])]
    next_id = max(ids) + 1 if ids else None
    if "hide" not in tpl:                      # le modèle doit rester caché
        tpl = re.sub(r"(\(effects\s*\(font\s*\(size[^)]*\)\s*\))", r"\1 hide", tpl, count=1)
    line_start = text.rfind("\n", 0, c) + 1
    indent = text[line_start:c] if not text[line_start:c].strip() else ""
    nl = "\r\n" if "\r\n" in text[:4000] else "\n"
    blocks = []
    for k, v in fields.items():
        blk = re.sub(r'^(\(\s*property\s+)"(?:[^"\\]|\\.)*"(\s+)"(?:[^"\\]|\\.)*"',
                     lambda m: f'{m.group(1)}"{_esc(k)}"{m.group(2)}"{_esc(v)}"', tpl, count=1)
        if next_id is not None:
            blk = re.sub(r"\(\s*id\s+\d+\s*\)", f"(id {next_id})", blk, count=1)
            next_id += 1
        blocks.append(nl + indent + blk)
    text = text[:d] + "".join(blocks) + text[d:]
    return _save(path, text)


def _save(path, text):
    root = sexpr.parse(text)
    if not root or root[0] != "kicad_symbol_lib":
        return False, "vérification après écriture ratée (fichier non modifié)"
    tmp = path + ".stockelec.tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f:
        f.write(text)
    os.replace(tmp, path)
    return True, ""


def backup_once(path, done, backup_root, kicad_dir):
    """Copie le fichier la première fois qu'on le touche pendant une écriture, dans
    backup_root/<chemin relatif au dossier KiCad> (hors du dossier KiCad, pour ne
    polluer ni les ZIP ni les fusions)."""
    if path in done or not os.path.isfile(path):
        return
    try:
        rel = os.path.relpath(path, kicad_dir)
    except ValueError:                 # autre lecteur sous Windows
        rel = os.path.basename(path)
    if rel.startswith(".."):
        rel = os.path.basename(path)
    dst = os.path.join(backup_root, rel)
    os.makedirs(os.path.dirname(dst), exist_ok=True)
    shutil.copy2(path, dst)
    done.add(path)


def read_fields(path, sym_name):
    """{nom: valeur} des champs Sim.* actuels du symbole (pour l'affichage)."""
    try:
        with open(path, encoding="utf-8") as f:
            root = sexpr.parse(f.read())
    except OSError:
        return {}
    for s in sexpr.children(root, "symbol"):
        if len(s) > 1 and s[1] == sym_name:
            return {p[1]: p[2] for p in sexpr.children(s, "property")
                    if len(p) > 2 and str(p[1]).lower().startswith("sim.")}
    return {}
