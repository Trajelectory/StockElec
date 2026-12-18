"""Analyse des fichiers de placement (CPL / pick-and-place).

Formats visés : export KiCad (« Ref,Val,Package,PosX,PosY,Rot,Side »),
JLCPCB/EasyEDA (« Designator,Mid X,Mid Y,Layer,Rotation ») et variantes
Altium (« Center-X(mm) »...). Détection souple des colonnes, unités en mm
par défaut (converties depuis les pouces si l'en-tête le précise).
"""
import csv
import io
import re

_DES_COLS = ["designator", "ref", "refdes", "ref des", "reference", "référence", "name"]
_X_COLS = ["mid x", "posx", "pos x", "center-x(mm)", "center-x", "x(mm)", "x"]
_Y_COLS = ["mid y", "posy", "pos y", "center-y(mm)", "center-y", "y(mm)", "y"]
_ROT_COLS = ["rotation", "rot"]
_SIDE_COLS = ["layer", "side", "tb"]

_SIDE_MAP = {
    "t": "top", "top": "top", "toplayer": "top", "f.cu": "top", "f": "top",
    "b": "bottom", "bottom": "bottom", "bottomlayer": "bottom", "b.cu": "bottom", "bot": "bottom",
}


def _find_col(headers, candidates):
    lc = {h.lower().strip(): h for h in headers}
    for c in candidates:
        if c in lc:
            return lc[c]
    # repli : colonne dont le nom contient le candidat (ex. "Center-X(mm)")
    for c in candidates:
        for h in headers:
            if c in h.lower():
                return h
    return None


def _sniff_delimiter(text):
    sample = text[:2048]
    try:
        return csv.Sniffer().sniff(sample, delimiters=",;\t").delimiter
    except csv.Error:
        return ";" if sample.count(";") > sample.count(",") else ","


_NUM = re.compile(r"-?\d+(?:[.,]\d+)?")


def _num(raw):
    """« 150.4mm », « -12,5 », « 90° » → nombre ; ValueError si rien de lisible."""
    m = _NUM.search(raw or "")
    if not m:
        raise ValueError(raw)
    return float(m.group(0).replace(",", "."))


def parse_cpl(raw_bytes):
    """Renvoie {"ok": bool, "unit": "mm", "rows": [{designator, x, y, rot, side}], "error": str|None}."""
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    delim = _sniff_delimiter(text)
    reader = csv.DictReader(io.StringIO(text), delimiter=delim)
    rows_raw = [r for r in reader if any((v or "").strip() for v in r.values())]
    if not rows_raw:
        return {"ok": False, "error": "Fichier vide ou illisible.", "rows": [], "unit": "mm"}

    headers = list(rows_raw[0].keys())
    des_col = _find_col(headers, _DES_COLS)
    x_col = _find_col(headers, _X_COLS)
    y_col = _find_col(headers, _Y_COLS)
    if not (des_col and x_col and y_col):
        return {"ok": False, "error": "Colonnes désignateur / X / Y non reconnues.", "rows": [], "unit": "mm"}
    rot_col = _find_col(headers, _ROT_COLS)
    side_col = _find_col(headers, _SIDE_COLS)

    # Unité : pouces si l'en-tête le précise explicitement, mm par défaut.
    unit_hint = " ".join(headers).lower()
    inch = bool(re.search(r"\(in\)|inch|mil(?!limet)", unit_hint))
    factor = 25.4 if inch else 1.0

    rows = []
    for r in rows_raw:
        des = (r.get(des_col) or "").strip()
        try:
            x = _num(r.get(x_col)) * factor
            y = _num(r.get(y_col)) * factor
        except ValueError:
            continue
        rot = 0.0
        if rot_col:
            try:
                rot = _num(r.get(rot_col))
            except ValueError:
                rot = 0.0
        side_raw = (r.get(side_col) or "").strip().lower() if side_col else ""
        side = _SIDE_MAP.get(side_raw, "top")
        if not des:
            continue
        rows.append({"designator": des, "x": round(x, 4), "y": round(y, 4),
                     "rot": rot, "side": side})

    if not rows:
        return {"ok": False, "error": "Aucune ligne de placement exploitable.", "rows": [], "unit": "mm"}
    return {"ok": True, "error": None, "rows": rows, "unit": "mm"}
