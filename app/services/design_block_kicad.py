"""Enregistrement des Blocs de Conception StockElec comme bibliothèque KiCad.

Même principe que sym-lib-table / fp-lib-table pour les symboles/footprints
(voir app/services/kicad.py), mais pour design-block-lib-table (KiCad 10+).

Format réel du fichier (confirmé par un export utilisateur, KiCad 10 Windows) :

    (design_block_lib_table
        (version 7)
        (lib (name "KiCad") (type "Table") (uri "...") (options "") (descr "..."))
    )

Chaque bloc StockElec est recopié dans un dossier <lib_root>/<Nom>.kicad_block/
avec ses fichiers renommés selon la convention KiCad (même base que le
dossier : <Nom>.json, <Nom>.kicad_sch, <Nom>.kicad_pcb), pour que KiCad les
reconnaisse comme des blocs valides une fois la bibliothèque enregistrée.
"""
import logging
import os
import re
import shutil
import sys

logger = logging.getLogger(__name__)

_EXT_BY_KIND = {"sch": ".kicad_sch", "pcb": ".kicad_pcb", "json": ".json"}


def _safe_name(s: str) -> str:
    s = (s or "").strip()
    s = re.sub(r'[\\/:"*?<>|]', "-", s)
    s = re.sub(r"\s+", "_", s)
    s = re.sub(r"-{2,}", "-", s)
    return s or "Bloc"


# ------------------------------------------------------------------ #
#  Localisation de design-block-lib-table
# ------------------------------------------------------------------ #
def resolve_lib_dir(instance_dir: str) -> str:
    """Dossier racine de la bibliothèque KiCad générée : le chemin personnalisé
    des Réglages s'il est défini et accessible en écriture, sinon
    <instance_dir>/design_blocks_kicadlib. Même logique que
    app.services.kicad.resolve_dir pour les symboles/footprints."""
    from app.models import settings as settings_model
    custom = (settings_model.get("design_blocks_kicad_dir", "") or "").strip()
    if custom:
        try:
            os.makedirs(custom, exist_ok=True)
            return custom
        except OSError:
            pass  # dossier custom inaccessible -> repli
    d = os.path.join(instance_dir, "design_blocks_kicadlib")
    os.makedirs(d, exist_ok=True)
    return d


def _find_table() -> str | None:
    if sys.platform == "win32":
        base = os.path.join(os.environ.get("APPDATA", ""), "kicad")
    elif sys.platform == "darwin":
        base = os.path.expanduser("~/Library/Preferences/kicad")
    else:
        base = os.path.expanduser("~/.config/kicad")

    if not os.path.isdir(base):
        return None

    def _version_key(name):
        try:
            return tuple(int(x) for x in name.split("."))
        except ValueError:
            return (0,)

    versioned = sorted(
        (e for e in os.listdir(base) if os.path.isdir(os.path.join(base, e))),
        key=_version_key, reverse=True,
    )
    for entry in versioned:
        candidate = os.path.join(base, entry, "design-block-lib-table")
        if os.path.isfile(candidate):
            return candidate

    root = os.path.join(base, "design-block-lib-table")
    return root if os.path.isfile(root) else None


def detect() -> dict:
    """Détection sans rien modifier — pour affichage avant toute écriture."""
    table_path = _find_table()
    kicad_version = None
    if table_path:
        parts = table_path.replace("\\", "/").split("/")
        if len(parts) >= 2:
            cand = parts[-2]
            try:
                tuple(int(x) for x in cand.split("."))
                kicad_version = cand
            except ValueError:
                pass
    return {"ok": bool(table_path), "table_path": table_path, "kicad_version": kicad_version}


# ------------------------------------------------------------------ #
#  Reconstruction du dossier de bibliothèque à partir des blocs StockElec
# ------------------------------------------------------------------ #
def sync_library_folder(lib_root: str, blocks_with_files: list[tuple[dict, list]]) -> list[str]:
    """Recrée entièrement lib_root à partir des blocs fournis
    [(block_row, [file_row, ...]), ...]. Ignore les blocs sans .kicad_sch
    ni .kicad_pcb (rien d'exploitable pour KiCad). Retourne la liste des
    noms de blocs synchronisés.
    """
    shutil.rmtree(lib_root, ignore_errors=True)
    os.makedirs(lib_root, exist_ok=True)

    synced = []
    for block, files in blocks_with_files:
        usable = [f for f in files if f["kind"] in _EXT_BY_KIND and os.path.isfile(f["path"])]
        if not any(f["kind"] in ("sch", "pcb") for f in usable):
            continue  # rien à ouvrir dans KiCad pour ce bloc

        safe = _safe_name(block["name"])
        block_dir = os.path.join(lib_root, f"{safe}.kicad_block")
        os.makedirs(block_dir, exist_ok=True)

        seen_kinds = set()
        for f in usable:
            if f["kind"] in seen_kinds:
                continue  # un seul fichier par type (le plus récent, déjà trié par created_at DESC)
            dest = os.path.join(block_dir, f"{safe}{_EXT_BY_KIND[f['kind']]}")
            try:
                shutil.copy2(f["path"], dest)
                seen_kinds.add(f["kind"])
            except OSError as e:
                logger.warning("[DesignBlocks] Copie échouée pour %s : %s", f["filename"], e)
        if seen_kinds:
            synced.append(block["name"])

    return synced


def is_registered(lib_name: str = "StockElec_Blocks") -> bool:
    """La bibliothèque StockElec figure-t-elle dans design-block-lib-table ?"""
    table = _find_table()
    if not table:
        return False
    try:
        with open(table, encoding="utf-8") as f:
            return f'(name "{lib_name}")' in f.read()
    except OSError:
        return False


def sync_state(lib_root: str, block: dict, files: list) -> str | None:
    """« ok » si le bloc est dans la bibliothèque KiCad et à jour, « stale » si un
    fichier a changé depuis, « missing » s'il n'y est pas, None s'il n'a rien
    d'exploitable par KiCad (ni schéma ni PCB)."""
    usable = [f for f in files if f["kind"] in ("sch", "pcb") and os.path.isfile(f["path"])]
    if not usable:
        return None
    block_dir = os.path.join(lib_root, f"{_safe_name(block['name'])}.kicad_block")
    if not os.path.isdir(block_dir):
        return "missing"
    synced_at = os.path.getmtime(block_dir)
    return "stale" if any(os.path.getmtime(f["path"]) > synced_at for f in usable) else "ok"


# ------------------------------------------------------------------ #
#  Enregistrement dans design-block-lib-table
# ------------------------------------------------------------------ #
def _upsert_lib_entry(content: str, lib_name: str, uri: str) -> tuple[str, str]:
    marker = f'(name "{lib_name}")'
    idx = content.find(marker)
    if idx == -1:
        entry = (f'  (lib (name "{lib_name}")(type "KiCad")(uri "{uri}")'
                 f'(options "")(descr "StockElec — Blocs de conception"))\n')
        if content.rstrip().endswith(")"):
            content = content.rstrip()[:-1].rstrip() + "\n" + entry + ")\n"
        else:
            content = "(design_block_lib_table\n" + entry + ")\n"
        return content, "added"

    lib_start = content.rfind("(lib", 0, idx)
    if lib_start == -1:
        return content, "skipped"

    depth, i, end = 0, lib_start, None
    while i < len(content):
        if content[i] == "(":
            depth += 1
        elif content[i] == ")":
            depth -= 1
            if depth == 0:
                end = i + 1
                break
        i += 1
    if end is None:
        return content, "skipped"

    block = content[lib_start:end]
    m = re.search(r'\(uri "([^"]*)"\)', block)
    current_uri = m.group(1) if m else None
    if current_uri == uri:
        return content, "skipped"
    new_block = re.sub(r'\(uri "[^"]*"\)', f'(uri "{uri}")', block, count=1)
    return content[:lib_start] + new_block + content[end:], "updated"


def register(lib_root: str, lib_name: str = "StockElec_Blocks") -> dict:
    """Ajoute/actualise l'entrée StockElec dans design-block-lib-table.
    Une sauvegarde .bak est faite avant toute écriture."""
    result = {"ok": False, "table_path": None, "status": None, "error": None}

    table_path = _find_table()
    if not table_path:
        result["error"] = ("design-block-lib-table introuvable — ouvre au moins une fois le "
                            "panneau Design Blocks dans KiCad 10 pour qu'il soit créé.")
        return result
    result["table_path"] = table_path

    try:
        with open(table_path, encoding="utf-8") as f:
            content = f.read()
    except Exception as e:
        result["error"] = f"Impossible de lire design-block-lib-table : {e}"
        return result

    uri = lib_root.replace("\\", "/")
    content, status = _upsert_lib_entry(content, lib_name, uri)
    result["status"] = status

    if status == "skipped":
        result["ok"] = True
        return result

    try:
        shutil.copy2(table_path, table_path + ".bak")
    except OSError as e:
        logger.warning("[DesignBlocks] Sauvegarde de %s impossible : %s", table_path, e)

    try:
        with open(table_path, "w", encoding="utf-8") as f:
            f.write(content)
        result["ok"] = True
    except Exception as e:
        result["error"] = f"Impossible d'écrire design-block-lib-table : {e}"

    return result
