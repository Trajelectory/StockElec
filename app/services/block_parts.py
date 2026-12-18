"""Composants d'un bloc de conception, lus dans son .kicad_sch et croisés avec le stock.

Le schéma est un fichier S-expression. On garde les symboles placés (pas la
section lib_symbols), sans les symboles d'alimentation (#PWR, #FLG) ni ceux
marqués « hors nomenclature ». Les symboles multi-unités (U1A, U1B…) ne
comptent qu'une fois.

Rapprochement avec le stock, dans l'ordre : réf. LCSC, MPN, puis valeur +
boîtier pour les passifs (« 10k » + R_0603_1608Metric → la 10 kΩ 0603).
Résultat mis en cache par (chemin, date de modification).
"""
import os
import re

from app.database import get_db
from app.models import design_block as block_model
from app.services import sexpr, stock_search

_LCSC_KEYS = ("lcsc", "lcsc part", "lcsc part #", "lcsc part number", "lcsc#", "jlcpcb part",
              "jlcpcb part #", "jlc", "jlcpcb")
_MPN_KEYS = ("mpn", "manufacturer part number", "manufacturer_part_number", "mfr. part #",
             "mfr part", "part number", "partnumber")
_LCSC_RE = re.compile(r"^C\d{3,9}$", re.I)
_PKG_RE = re.compile(r"(?<![0-9])(0201|0402|0603|0805|1206|1210|1812|2010|2512)(?![0-9])")
_PASSIVE_UNIT = {"R": "Ω", "C": "F", "L": "H", "FB": None}

# Ordre d'affichage : les circuits intégrés d'abord, les passifs ensuite.
_ORDER = {"U": 0, "IC": 0, "Q": 1, "K": 2, "J": 3, "P": 3, "CN": 3, "SW": 4, "Y": 5, "X": 5,
          "R": 6, "C": 7, "L": 8, "FB": 8, "D": 9, "LED": 9}

_cache = {}


# ───────── Lecture du schéma ─────────
_parse, _child, _flag = sexpr.parse, sexpr.child, sexpr.flag


def read_symbols(path):
    """[{ref, value, footprint, lcsc, mpn, lib_id}] des symboles placés du schéma."""
    with open(path, encoding="utf-8", errors="replace") as f:
        root = _parse(f.read())
    seen, out = set(), []
    for node in root[1:] if root else []:
        if not (isinstance(node, list) and node and node[0] == "symbol"):
            continue
        props = {}
        for c in node:
            if isinstance(c, list) and len(c) >= 3 and c[0] == "property":
                props[str(c[1]).strip().lower()] = str(c[2]).strip()
        ref = props.get("reference", "")
        if not ref or ref.startswith("#") or _flag(node, "dnp"):
            continue
        in_bom = _child(node, "in_bom")
        if in_bom and len(in_bom) > 1 and in_bom[1] == "no":
            continue
        # Référence réelle de l'instance si le symbole vient d'un bloc réutilisé
        inst = _instance_ref(node)
        ref = inst or ref
        if ref in seen:
            continue
        seen.add(ref)
        lib = _child(node, "lib_id")
        lcsc = next((props[k] for k in _LCSC_KEYS if props.get(k)), "")
        out.append({
            "ref": ref, "value": props.get("value", ""), "footprint": props.get("footprint", ""),
            "lcsc": lcsc.upper() if _LCSC_RE.match(lcsc) else "",
            "mpn": next((props[k] for k in _MPN_KEYS if props.get(k)), ""),
            "lib_id": lib[1] if lib and len(lib) > 1 else "",
            "description": props.get("description", ""),
        })
    return out


def _instance_ref(node):
    inst = _child(node, "instances")
    if not inst:
        return ""
    for proj in inst[1:]:
        for p in (proj[1:] if isinstance(proj, list) else []):
            r = _child(p, "reference") if isinstance(p, list) else None
            if r and len(r) > 1 and not str(r[1]).endswith("?"):
                return r[1]
    return ""


def _ref_prefix(ref):
    m = re.match(r"[A-Za-z]+", ref)
    return m.group(0).upper() if m else ""


def _ref_key(ref):
    m = re.match(r"([A-Za-z]+)(\d+)", ref)
    return (m.group(1), int(m.group(2))) if m else (ref, 0)


def _package(footprint):
    m = _PKG_RE.search(footprint or "")
    if m:
        return m.group(1)
    tail = (footprint or "").split(":")[-1]
    m = re.match(r"(SOT-\d+(?:-\d+)?|SOD-\d+\w*|SOIC-\d+|TSSOP-\d+|QFN-\d+|MSOP-\d+|DFN-\d+|LQFP-\d+|TO-\d+\w*)", tail, re.I)
    return m.group(1).upper() if m else ""


# ───────── Regroupement + stock ─────────
def _group(symbols):
    groups = {}
    for s in symbols:
        key = (f"cid:{s['force_cid']}" if s.get("force_cid") else
               s["lcsc"] or s["mpn"].upper() or f"{s['value'].upper()}|{_package(s['footprint'])}|{s['lib_id']}")
        g = groups.setdefault(key, {**s, "refs": []})
        g["refs"].append(s["ref"])
    out = list(groups.values())
    for g in out:
        g["refs"].sort(key=_ref_key)
        g["count"] = len(g["refs"])
        g["package"] = _package(g["footprint"])
    out.sort(key=lambda g: (_ORDER.get(_ref_prefix(g["refs"][0]), 9), _ref_key(g["refs"][0])))
    return out


_COLS = "id, description, quantity, min_stock, unit_price, lcsc_part_number, mpn, package, attributes, datasheet_url"


def _match(db, g, passives):
    if g.get("force_cid"):          # pièce choisie à la main (copilote KiCad)
        row = db.execute(f"SELECT {_COLS} FROM components WHERE id = ?", (g["force_cid"],)).fetchone()
        if row:
            return row
    if g["lcsc"]:
        row = db.execute(f"SELECT {_COLS} FROM components WHERE UPPER(lcsc_part_number) = ? LIMIT 1",
                         (g["lcsc"],)).fetchone()
        if row:
            return row
    if g["mpn"]:
        row = db.execute(f"SELECT {_COLS} FROM components WHERE UPPER(mpn) = UPPER(?) LIMIT 1",
                         (g["mpn"],)).fetchone()
        if row:
            return row
    unit = _PASSIVE_UNIT.get(_ref_prefix(g["refs"][0]), "-")
    if unit == "-" or not g["package"]:
        return None
    val = stock_search.parse_value(g["value"].replace(" ", ""))
    if not val and unit == "Ω" and re.fullmatch(r"\d+(?:[.,]\d+)?", g["value"]):
        val = (float(g["value"].replace(",", ".")), "Ω")
    if not val:
        return None
    wanted = (val[0], val[1] or unit)
    best = None
    for row in passives:
        if stock_search.norm_package(row["package"]) != g["package"]:
            continue
        have = stock_search.component_value(row)
        if have and stock_search.same_value(wanted, have) and (not best or row["quantity"] > best["quantity"]):
            best = row
    return best


def _state(row, need):
    if not row:
        return "new"
    qty = row["quantity"] or 0
    if qty <= 0:
        return "out"
    if qty < need:
        return "short"
    if row["min_stock"] and qty <= row["min_stock"]:
        return "low"
    return "ok"


def analyze(path):
    """Composants groupés + état du stock. None si le fichier est illisible."""
    try:
        mtime = os.path.getmtime(path)
    except OSError:
        return None
    key = (path, mtime)
    if key not in _cache:
        try:
            _cache[key] = _group(read_symbols(path))
        except (OSError, ValueError, IndexError):
            _cache[key] = None
    groups = _cache[key]
    return None if groups is None else match_stock(groups)


def stock_parts(symbols):
    """Même analyse qu'analyze(), sur une liste de symboles déjà lue."""
    return match_stock(_group(symbols))


def _passives(db):
    return db.execute(f"SELECT {_COLS} FROM components WHERE package IS NOT NULL AND package != ''").fetchall()


def match_stock(groups):
    """Groupes → mêmes groupes complétés du composant du stock et de son état."""
    db = get_db()
    passives = _passives(db)
    out = []
    for g in groups:
        row = _match(db, g, passives)
        state = _state(row, g["count"])
        out.append({**g, "component_id": row["id"] if row else None,
                    "stock_description": row["description"] if row else "",
                    "quantity": row["quantity"] if row else 0, "unit_price": row["unit_price"] if row else None,
                    "stock_lcsc": (row["lcsc_part_number"] or "") if row else "",
                    "datasheet_url": (row["datasheet_url"] or "") if row else "",
                    "state": state, "missing": _missing(state, row, g["count"])})
    return out


def other_packages(part):
    """Passif sans correspondance : composants du stock de même valeur dans un autre boîtier."""
    if part.get("component_id") or not part.get("package"):
        return []
    db = get_db()
    rows = [r for r in _passives(db) if stock_search.norm_package(r["package"]) != part["package"]
            and (r["quantity"] or 0) > 0]
    found = []
    for r in rows:
        if _match(db, {**part, "lcsc": "", "mpn": "", "package": stock_search.norm_package(r["package"])}, [r]):
            found.append(r)
    return sorted(found, key=lambda r: -(r["quantity"] or 0))


def _missing(state, row, need):
    if state in ("new", "out"):
        return need
    if state == "short":
        return need - (row["quantity"] or 0)
    return 0


def label(part):
    """Libellé lisible d'un groupe : description du stock, sinon valeur + boîtier."""
    if part["stock_description"]:
        return part["stock_description"]
    bits = [part["value"]]
    if part["package"] and part["package"] not in part["value"]:
        bits.append(part["package"])
    return " ".join(b for b in bits if b) or part["lib_id"]


def summary(parts):
    """Résumé pour une carte de la galerie."""
    parts = parts or []
    return {"n_parts": sum(p["count"] for p in parts),
            "n_missing": sum(1 for p in parts if p["missing"]),
            "search": " ".join(f"{p['value']} {p['lcsc']} {p['mpn']} {p['stock_description']}" for p in parts)}


def sch_file(files):
    """Premier .kicad_sch présent sur le disque parmi les fichiers d'un bloc."""
    for f in files:
        if (f["kind"] == "sch" or f["filename"].lower().endswith(".kicad_sch")) and os.path.isfile(f["path"]):
            return f
    return None


def for_block(block_id):
    """(fichier schéma, composants analysés) d'un bloc ; (None, None) sans schéma."""
    f = sch_file(block_model.files(block_id))
    return (f, analyze(f["path"])) if f else (None, None)
