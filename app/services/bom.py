"""Analyse de BOM CSV : détection souple des colonnes, comparaison au stock.

Réorienté (vs l'ancien code lié aux projets) vers l'ajout au stock : on classe
chaque ligne en en-stock / insuffisant / à-ajouter / sans-référence.
"""
import csv
import io

from app.database import get_db
from app.services.suppliers import registry

# Candidats de colonnes (minuscules) — du plus spécifique au plus générique.
# Les colonnes de référence fournisseur sont dans le registre (Supplier.columns).
_QTY_COLS = ["qty", "quantity", "quantité", "qté", "qte"]
_REF_COLS = ["designator", "designators", "reference", "references", "refdes",
             "ref", "référence", "références", "désignation"]
_VAL_COLS = ["value", "valeur", "comment", "val"]

_EMPTY = ("", "~", "na", "n/a", "-", "—")


def _find_col(headers, candidates):
    lc = {h.lower().strip(): h for h in headers}
    for c in candidates:
        if c in lc:
            return lc[c]
    return None


def parse_csv(raw_bytes):
    """Décode + parse un CSV (détection du séparateur , ou ;). Renvoie une liste de dicts."""
    text = raw_bytes.decode("utf-8-sig", errors="replace")
    sample = text[:2048]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
        dialect.delimiter = ";" if sample.count(";") > sample.count(",") else ","
    reader = csv.DictReader(io.StringIO(text), dialect=dialect)
    return [r for r in reader if any((v or "").strip() for v in r.values())]


def _clean(v):
    return " ".join((v or "").split())


def _supplier_cols(headers):
    """{clé fournisseur: colonne trouvée} (seulement les colonnes présentes), dans l'ordre du registre."""
    found = {s.key: _find_col(headers, s.columns) for s in registry.SUPPLIERS}
    return {k: c for k, c in found.items() if c}


def first_part(row, sup_cols):
    """(fournisseur, référence) de la première colonne fournisseur renseignée, ou None.
    Les réf. LCSC sont mises en majuscules (Cxxxx)."""
    for key, col in sup_cols.items():
        v = _clean(row.get(col, ""))
        if v and v.lower() not in _EMPTY:
            return key, (v.upper() if key == "lcsc" else v)
    return None


def analyze(rows):
    """Classe les lignes. Renvoie None si aucune colonne de référence détectée."""
    if not rows:
        return None
    headers = list(rows[0].keys())
    sup_cols = _supplier_cols(headers)
    if not sup_cols:
        return None

    qty_col = _find_col(headers, _QTY_COLS)
    ref_col = _find_col(headers, _REF_COLS)
    val_col = _find_col(headers, _VAL_COLS)

    db = get_db()
    ok, low, missing, no_ref = [], [], [], []
    seen_missing = set()

    for row in rows:
        ref = (row.get(ref_col) or "").strip() if ref_col else ""
        val = (row.get(val_col) or "").strip() if val_col else ""
        qty_raw = (row.get(qty_col) or "1").strip() if qty_col else "1"
        try:
            qty = int(float(qty_raw))
        except ValueError:
            qty = max(1, qty_raw.count(",") + 1) if qty_raw else 1

        # toutes les réf. de la ligne, [(fournisseur, réf.)] : la pièce est cherchée dans le stock par chacune
        parts = [hit for key, col in sup_cols.items() if (hit := first_part(row, {key: col}))]
        if not parts:
            no_ref.append({"ref": ref, "value": val, "qty": qty})
            continue
        source, part = parts[0]

        stock = None
        for key, value in parts:
            stock = db.execute(f"SELECT id, description, quantity FROM components "
                               f"WHERE {registry.get(key).field} = ?", (value,)).fetchone()
            if stock:
                break

        entry = {"part": part, "source": source, "ref": ref, "value": val, "qty": qty}
        if stock:
            entry.update({"component_id": stock["id"], "description": stock["description"],
                          "stock_qty": stock["quantity"]})
            (ok if stock["quantity"] >= qty else low).append(entry)
        else:
            if part in seen_missing:
                continue
            seen_missing.add(part)
            missing.append(entry)

    return {
        "columns": {**{s.key: sup_cols.get(s.key) for s in registry.SUPPLIERS},
                    "qty": qty_col, "ref": ref_col, "value": val_col},
        "ok": ok, "low": low, "missing": missing, "no_ref": no_ref,
        "counts": {"ok": len(ok), "low": len(low), "missing": len(missing), "no_ref": len(no_ref)},
    }


_FP_COLS = ["footprint", "package", "empreinte", "boîtier", "boitier"]


def _split_refs(s):
    return [r for r in s.replace(";", ",").replace(" ", ",").split(",") if r]


def group_for_import(rows):
    """Lignes regroupées par pièce pour la page d'import (quantités additionnées,
    repères fusionnés). None si aucune colonne de référence fournisseur.

    Renvoie {"columns", "lines", "new", "stock", "no_ref"} :
    new / stock = {part, source, refs, value, footprint, qty} (+ component pour stock),
    no_ref = {refs, value, footprint, qty}.
    """
    if not rows:
        return None
    headers = list(rows[0].keys())
    sup_cols = _supplier_cols(headers)
    if not sup_cols:
        return None
    cols = {**sup_cols, **{k: _find_col(headers, c) for k, c in (
        ("qty", _QTY_COLS), ("ref", _REF_COLS), ("value", _VAL_COLS), ("footprint", _FP_COLS))}}

    def cell(row, key):
        return _clean(row.get(cols[key], "")) if cols[key] else ""

    groups, no_ref = {}, []
    for row in rows:
        refs = _split_refs(cell(row, "ref"))
        raw_qty = cell(row, "qty")
        try:
            qty = int(float(raw_qty.replace(",", "."))) if raw_qty else max(1, len(refs))
        except ValueError:
            qty = max(1, len(refs))
        line = {"refs": refs, "value": cell(row, "value"), "footprint": cell(row, "footprint"), "qty": qty}
        found = first_part(row, sup_cols)
        if not found:
            no_ref.append(line)
            continue
        src, part = found
        g = groups.get((src, part))
        if g:
            g["qty"] += qty
            g["refs"] += [r for r in refs if r not in g["refs"]]
            g["value"] = g["value"] or line["value"]
            g["footprint"] = g["footprint"] or line["footprint"]
        else:
            groups[(src, part)] = {"part": part, "source": src, **line}

    db = get_db()
    new, stock = [], []
    for (src, part), g in groups.items():
        comp = db.execute(
            f"SELECT comp.*, cat.full_path AS category_path FROM components comp "
            f"LEFT JOIN categories cat ON cat.id = comp.category_id "
            f"WHERE UPPER(comp.{registry.get(src).field}) = UPPER(?)", (part,)).fetchone()
        if comp:
            stock.append({**g, "component": comp})
        else:
            new.append(g)
    return {"columns": {k: v for k, v in cols.items() if v}, "lines": len(rows),
            "new": new, "stock": stock, "no_ref": no_ref}
