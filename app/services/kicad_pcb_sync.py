"""Le PCB suit-il le schéma ? Et fichiers BOM / placement au format JLCPCB.

Le .kicad_pcb est cherché à côté du schéma racine, avec le même nom.
"""
import csv
import io
import os
import re

from app.services import pcb_board

_PCB_ONLY = re.compile(r"^(REF\*\*|G\*\*\*|#|LOGO|H\d|MH\d|FID\d|TP\d|kibuzzard)", re.I)


def pcb_path(sch_path):
    p = os.path.splitext(sch_path)[0] + ".kicad_pcb"
    return p if os.path.isfile(p) else None


def footprints(sch_path):
    """(chemin, empreintes) du PCB, ou (None, None)."""
    p = pcb_path(sch_path)
    if not p:
        return None, None
    board = pcb_board.load(p)
    return p, (board or {}).get("footprints")


def compare(symbols, fps):
    """Écarts entre symboles (placés sur le PCB) et empreintes : manquants, en trop, valeurs."""
    sch = {s["ref"]: s for s in symbols if s["on_board"] and not s["ref"].endswith("?")}
    pcb = {f["ref"]: f for f in fps if f.get("ref")}
    missing = sorted((r for r in sch if r not in pcb), key=_key)
    extra = sorted((r for r, f in pcb.items() if r not in sch and not f.get("board_only") and not _PCB_ONLY.match(r)), key=_key)
    changed = []
    for r, s in sch.items():
        f = pcb.get(r)
        if not f:
            continue
        if (f.get("value") or "") != (s["value"] or ""):
            changed.append((r, f.get("value") or "", s["value"]))
        elif s["footprint"] and f.get("footprint") and f["footprint"] != s["footprint"]:
            changed.append((r, f["footprint"].split(":")[-1], s["footprint"].split(":")[-1]))
    changed.sort(key=lambda c: _key(c[0]))
    return {"missing": missing, "extra": extra, "changed": changed}


def _key(ref):
    m = re.match(r"([A-Za-z]+)(\d+)", ref)
    return (m.group(1), int(m.group(2))) if m else (ref, 0)


def check(diff):
    """Contrôle « avant commande » à partir de compare(), ou None si tout colle."""
    if not (diff["missing"] or diff["extra"] or diff["changed"]):
        return None
    bits = []
    if diff["missing"]:
        bits.append(f"{_list(diff['missing'])} dans le schéma mais pas sur le PCB")
    if diff["extra"]:
        bits.append(f"{_list(diff['extra'])} encore sur le PCB")
    if diff["changed"]:
        bits.append("valeur ou empreinte différente pour " + ", ".join(
            f"{r} ({a} → {b})" for r, a, b in diff["changed"][:3]) + ("…" if len(diff["changed"]) > 3 else ""))
    return {"level": "bad", "title": "Schéma et PCB pas synchronisés",
            "text": " ; ".join(bits) + ". Mets le PCB à jour depuis le schéma (F8 dans l'éditeur de PCB).",
            "refs": [], "tag": ""}


def _list(refs, n=6):
    return " ".join(refs[:n]) + (f" +{len(refs) - n}" if len(refs) > n else "")


# ───────── Exports JLCPCB ─────────
def bom_csv(parts):
    """Comment, Designator, Footprint, LCSC Part # — une ligne par groupe, pièces hors carte exclues."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Comment", "Designator", "Footprint", "LCSC Part #"])
    for p in parts:
        refs = [r for r in p["refs"] if not r.endswith("?")]
        if not refs:
            continue
        w.writerow([p["value"], ",".join(refs), p["footprint"].split(":")[-1], p["lcsc"] or p.get("stock_lcsc") or ""])
    return buf.getvalue()


def cpl_csv(fps):
    """Designator, Mid X, Mid Y, Layer, Rotation — coordonnées KiCad, Y inversé comme l'export de position de KiCad."""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["Designator", "Mid X", "Mid Y", "Layer", "Rotation"])
    n = 0
    for f in sorted(fps, key=lambda f: _key(f["ref"])):
        if (not f.get("ref") or not f.get("pos", True) or not f.get("bom", True) or f.get("dnp")
                or f.get("board_only") or _PCB_ONLY.match(f["ref"])):
            continue
        w.writerow([f["ref"], f"{f['x']:.4f}mm", f"{-f['y']:.4f}mm", "Top" if f["side"] == "F" else "Bottom",
                    f"{f['rot'] % 360:g}"])
        n += 1
    return buf.getvalue(), n
