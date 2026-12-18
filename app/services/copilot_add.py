"""Copilote, onglet « Ajouter » : trouver une pièce (ton stock d'abord, LCSC ensuite),
l'avoir dans KiCad en un clic, tes pièces habituelles, calculs avec tes valeurs en stock.
"""
import glob
import json
import os
import re
import time

from flask import url_for

from app.database import get_db
from app.models import component as comp_model
from app.models import project as proj_model
from app.services import kicad, lcsc_lookup, stock_add, stock_search
from app.services.suppliers import lcsc

_FICHE_CACHE = {}          # réf. LCSC → (horodatage, fiche) pour les pièces hors stock
_FICHE_TTL = 600


def _ready(ref):
    """Symbole déjà généré pour cette réf. ? (test rapide, sans fusion)."""
    return bool(ref) and bool(glob.glob(os.path.join(lcsc_lookup.kicad_dir(), "*", f"*_{ref}")))


def _img(path):
    return url_for("media", filename=path) if path else None


def _stock_row(r, places):
    loc = (places.get(r["id"]) or {}).get("loc", "")
    return {"id": r["id"], "lcsc": r["lcsc_part_number"] or "", "name": r["description"] or r["mpn"] or r["lcsc_part_number"] or "?",
            "mpn": r["mpn"] or "", "manufacturer": r["manufacturer"] or "", "package": r["package"] or "",
            "qty": r["quantity"] or 0, "loc": loc, "price": r["unit_price"], "image": _img(r["image_path"]),
            "ready": _ready(r["lcsc_part_number"])}


def _lcsc_query(q):
    """« 3,3 V 500 mA » → « 3.3V 500mA » : LCSC comprend mieux les valeurs collées."""
    q = re.sub(r"(\d),(\d)", r"\1.\2", q)
    return re.sub(r"(\d)\s+(mA|A|V|mV|µF|uF|nF|pF|kΩ|Ω|k|M|W|mW|MHz|kHz|Hz)\b", r"\1\2", q)


def search(q):
    """Recherche « Il me faut… » : {"chips", "stock", "close", "lcsc", "lcsc_error"}.
    close = True si les pièces du stock ne correspondent qu'aux valeurs / boîtiers (pas aux mots)."""
    q = (q or "").strip()
    out = {"q": q, "chips": [], "stock": [], "close": False, "lcsc": [], "lcsc_error": ""}
    if not q:
        return out
    parsed = stock_search.parse(q)
    out["chips"] = parsed.tokens
    rows, _ = comp_model.search_page(parsed, sort="quantity", order="desc", per_page=8)
    if not rows and parsed.texts and (parsed.values or parsed.packages):
        loose = stock_search.parse(" ".join(t["text"] for t in parsed.tokens))
        rows, _ = comp_model.search_page(loose, sort="quantity", order="desc", per_page=8)
        out["close"] = bool(rows)
    places = proj_model.placements([r["id"] for r in rows])
    out["stock"] = [_stock_row(r, places) for r in rows]
    mine = {r["lcsc"] for r in out["stock"] if r["lcsc"]}
    try:
        for r in lcsc_lookup.search_marked(_lcsc_query(q), limit=10):
            if r["lcsc"] in mine:
                continue
            out["lcsc"].append({**r, "ready": _ready(r["lcsc"])})
    except lcsc.SearchError as e:
        out["lcsc_error"] = f"LCSC ne répond pas ({e})."
    return out


def take(ref):
    """Pièce LCSC choisie : fiche dans le stock (quantité 0) si besoin, puis génération KiCad.
    Renvoie (ok, {component_id, created, kicad} | message d'erreur)."""
    ref = (ref or "").strip().upper()
    if not lcsc.matches(ref):
        return False, "Référence LCSC invalide."
    comp = comp_model.get_by_lcsc(ref)
    created = False
    if not comp:
        info = lcsc.fetch(ref)
        if not info:
            return False, f"Impossible de lire la fiche {ref} chez LCSC."
        cid, created = stock_add.add_or_restock(info, quantity=0)
    else:
        cid = comp["id"]
    return True, {"component_id": cid, "created": created, "lcsc": ref, "kicad": lcsc_lookup.kicad_generate(ref)}


def _attrs(raw):
    try:
        a = json.loads(raw or "{}")
    except ValueError:
        return []
    return [(k, v) for k, v in a.items() if v not in (None, "", "-")][:8] if isinstance(a, dict) else []


def fiche(component_id=None, ref=None):
    """Fiche express : identité, caractéristiques, stock, case, prix, datasheet, brochage, nom KiCad."""
    row = comp_model.get(component_id) if component_id else (comp_model.get_by_lcsc(ref) if ref else None)
    if row:
        row = comp_model.get(row["id"])
        places = proj_model.placements([row["id"]])
        ref = row["lcsc_part_number"] or ""
        status = kicad.get_component_kicad_status(ref, lcsc_lookup.kicad_dir(), component_id=row["id"]) if ref else {}
        has_cad = bool(status.get("symbol") or status.get("footprint"))
        used = get_db().execute("SELECT GROUP_CONCAT(DISTINCT p.name) FROM project_bom b JOIN projects p ON p.id = b.project_id "
                                "WHERE b.component_id = ?", (row["id"],)).fetchone()[0]
        out = {"in_stock": True, "id": row["id"], "lcsc": ref, "name": row["description"] or row["mpn"] or ref,
               "mpn": row["mpn"] or "", "manufacturer": row["manufacturer"] or "", "package": row["package"] or "",
               "qty": row["quantity"] or 0, "loc": (places.get(row["id"]) or {}).get("loc", ""), "price": row["unit_price"],
               "datasheet": row["datasheet_url"] or "", "image": _img(row["image_path"]), "attrs": _attrs(row["attributes"]),
               "projects": [p for p in (used or "").split(",") if p],
               "pinout": url_for("kicad.cad_svg", component_id=row["id"], view="pinout") if has_cad else None,
               "footprint": url_for("kicad.cad_svg", component_id=row["id"], view="footprint") if has_cad else None,
               "detail": url_for("stock.detail", component_id=row["id"])}
    elif ref and lcsc.matches(ref.upper()):
        ref = ref.upper()
        hit = _FICHE_CACHE.get(ref)
        info = hit[1] if hit and time.time() - hit[0] < _FICHE_TTL else lcsc.fetch(ref)
        if not info:
            return None
        _FICHE_CACHE[ref] = (time.time(), info)
        out = {"in_stock": False, "id": None, "lcsc": ref, "name": info.get("description") or info.get("mpn") or ref,
               "mpn": info.get("mpn") or "", "manufacturer": info.get("manufacturer") or "", "package": info.get("package") or "",
               "qty": 0, "loc": "", "price": info.get("unit_price"), "datasheet": info.get("datasheet_url") or "",
               "image": info.get("image_url"), "attrs": list((info.get("attributes") or {}).items())[:8],
               "projects": [], "pinout": None, "footprint": None, "detail": None}
    else:
        return None
    entry = kicad.library_entry(ref, lcsc_lookup.kicad_dir(), lcsc_lookup.kicad_prefix()) if ref else None
    out["kicad"] = entry
    if not entry and ref:
        log = kicad.last_log(ref)
        out["kicad_state"] = "failed" if log and log["status"] in ("skip", "warn", "error") else ("running" if kicad.is_running() else "none")
        out["kicad_msg"] = log["msg"] if log and out["kicad_state"] == "failed" else ""
    else:
        out["kicad_state"] = "done" if entry else "none"
    return out


def usual(limit=8):
    """Tes pièces habituelles : celles qui reviennent dans le plus de projets (nomenclatures + associations KiCad)."""
    rows = get_db().execute("""
        SELECT c.*, COUNT(DISTINCT u.project_id) AS n FROM (
            SELECT project_id, component_id FROM project_bom WHERE component_id IS NOT NULL
            UNION SELECT project_id, component_id FROM kicad_assoc WHERE component_id IS NOT NULL) u
        JOIN components c ON c.id = u.component_id
        GROUP BY c.id HAVING n >= 2 ORDER BY n DESC, c.quantity DESC LIMIT ?""", (limit,)).fetchall()
    places = proj_model.placements([r["id"] for r in rows])
    return [{**_stock_row(r, places), "projects": r["n"]} for r in rows]


# ───────── Calculs avec tes valeurs en stock ─────────
def resistors():
    """Résistances en stock : [{"ohms", "label", "package", "loc", "qty", "id"}], une par valeur et boîtier."""
    rows = get_db().execute("SELECT id, description, package, quantity FROM components WHERE quantity > 0").fetchall()
    places = proj_model.placements([r["id"] for r in rows])
    seen, out = set(), []
    for r in rows:
        for tok in re.split(r"[\s,;/()]+", r["description"] or ""):
            val = stock_search.parse_value(tok)
            if val and val[1] == "Ω" and 0 < val[0] < 1e8:
                key = (round(val[0], 3), r["package"] or "")
                if key in seen:
                    break
                seen.add(key)
                out.append({"ohms": val[0], "label": stock_search.format_value(*val), "package": r["package"] or "",
                            "loc": (places.get(r["id"]) or {}).get("loc", ""), "qty": r["quantity"], "id": r["id"]})
                break
    return sorted(out, key=lambda x: x["ohms"])
