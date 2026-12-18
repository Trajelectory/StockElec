"""Plan d'assemblage d'un projet : quelles pièces, dans quel ordre, comment les poser,
quoi contrôler avant la mise sous tension.

Tout est déduit de la nomenclature du projet et, s'il est là, de son .kicad_pcb
(sinon du fichier de placement CPL). Les déductions sont des aides, pas des
certitudes : le sens d'une pièce vient de son préfixe et du nom de son empreinte,
la tension attendue d'un rail vient de son nom.
"""
import json
import os
import re

from app.database import get_db
from app.models import project as proj_model
from app.models import settings as settings_model
from app.models import storage as storage_model
from app.services import cpl as cpl_service
from app.services import pcb_board

# ───────── Ordre de soudure ─────────
STAGES = (
    ("small", "Petits passifs"),
    ("polar", "Polarisés"),
    ("ic", "Circuits intégrés"),
    ("big", "Autres CMS"),
    ("tht", "Traversants · connecteurs"),
)
_STAGE_RANK = {key: i for i, (key, _) in enumerate(STAGES)}

SMALL_CODES = ("01005", "0201", "0402", "0603", "0805", "1206", "1210", "1812", "2010", "2512")
_SMALL_PASSIVE = ("01005", "0201", "0402", "0603", "0805", "1206")
_THT = re.compile(r"THT|DIP|TO-?220|TO-?92|PTH|RADIAL|AXIAL|THROUGH|PinHeader|PinSocket", re.I)
_LAST = ("J", "P", "CN", "X", "SW", "K", "BT", "F", "TP")   # connecteurs, boutons, relais… : à la fin
FINE_PITCH = 0.65                                            # mm : en dessous, on inspecte à la loupe

# ───────── Sens des pièces ─────────
# kind → (titre, conseil, repère affiché sur la pastille 1 de l'empreinte)
ORIENTATION = {
    "free":  ("Sens libre", "Pièce non polarisée.", None),
    "diode": ("Diode : sens imposé", "Bande du composant = cathode (K).", "K"),
    "led":   ("LED : sens imposé", "Cathode (K) : marque verte, coin coupé ou point selon le modèle.", "K"),
    "cap":   ("Condensateur polarisé", "Chimique : la bande marque le −. Tantale : la bande marque le +.", "+"),
    "plus":  ("Sens imposé", "Respecte le + de la sérigraphie.", "+"),
    "ic":    ("Broche 1", "Point ou chanfrein du boîtier côté broche 1.", "1"),
    "fit":   ("Suit les pastilles", "Les pastilles n'acceptent qu'un sens.", None),
    "conn":  ("Vérifie le sens", "Détrompeur, ou côté bord de carte.", "1"),
}
POLARIZED = ("diode", "led", "cap", "plus", "ic")          # à vérifier au contrôle (connecteurs : détrompeur)
# Bibliothèques KiCad où la pastille 1 est la cathode (diodes, LED) ou le + (condensateurs CP)
_KICAD_STD = re.compile(r"^(Diode_SMD|Diode_THT|LED_SMD|LED_THT|Capacitor_SMD|Capacitor_THT|Capacitor_Tantalum_SMD):")


def _prefix(ref):
    m = re.match(r"[A-Za-z]+", ref or "")
    return m.group(0).upper() if m else ""


def _tokens(text):
    return [t.strip().upper() for t in re.split(r"[,;\s/]+", text or "") if t.strip()]


def orientation(refs, footprint, package, value, pad_count):
    """Type d'orientation d'une ligne (clé de ORIENTATION)."""
    prefix = _prefix(refs[0]) if refs else ""
    text = f"{footprint} {package} {value}".upper()
    if prefix == "LED" or (prefix == "D" and "LED" in text):
        return "led"
    if prefix == "D":
        return "diode"
    if prefix == "C" and re.search(r"CP_|ELEC|TANTAL|POLAR|CAPAE", text):
        return "cap"
    if prefix == "BT":
        return "plus"
    if prefix in ("U", "IC"):
        return "ic"
    if prefix in ("Q", "T"):
        return "fit"
    if prefix == "Y" and pad_count > 2:
        return "ic"
    if prefix in ("J", "P", "CN", "X"):
        return "conn"
    return "free"


def marker(kind, footprint):
    """Repère à dessiner sur la pastille 1 : « K » / « + » seulement si la convention est sûre."""
    mark = ORIENTATION[kind][2]
    if mark in ("K", "+") and not _KICAD_STD.match(footprint or ""):
        return "1"        # empreinte générée ou perso : pastille 1, sans présumer de son rôle
    return mark


_METRIC = {"0603": "0201", "1005": "0402", "1608": "0603", "2012": "0805", "3216": "1206", "3225": "1210"}


def _size_code(text, metric=False):
    """Code de taille impérial trouvé dans un nom (« R_0603_1608Metric » → 0603), ou ""."""
    for code in SMALL_CODES:
        if re.search(rf"(?<![\d.]){code}(?![\d.])", text):
            return code
    if metric:                                   # empreintes au nom métrique seul : « 1005_C » = 0402
        for m, code in _METRIC.items():
            if re.search(rf"(?<![\d.]){m}(?![\d.])", text):
                return code
    return ""


def package_key(package, footprint=""):
    """Clé courte d'un boîtier, pour les notes et les marges : « 0603 », « SOIC-8 », « QFN-20 »…
    L'empreinte du PCB fait foi ; le boîtier de la nomenclature sert de repli."""
    name = footprint.split(":")[-1]
    metric_only = bool(name) and "Metric" not in name
    code = _size_code(name.replace("Metric", ""), metric=metric_only) if name else ""
    if code:
        return code
    if not name:
        code = _size_code(package or "")
        if code:
            return code
    words = [w for w in re.split(r"[_ (]", (name or package or "").strip()) if w]
    if not words:
        return ""
    key = words[0] if len(words[0]) > 3 or len(words) == 1 else f"{words[0]}_{words[1]}"   # « R_Axial », « LED_D5.0mm »
    return key.upper()[:24]


def _stage(kind, refs, tht, key):
    if tht or kind == "conn" or (refs and _prefix(refs[0]) in _LAST):
        return "tht"
    if kind in ("diode", "led", "cap", "plus"):
        return "polar"
    if kind in ("ic", "fit"):
        return "ic"
    if key in _SMALL_PASSIVE:
        return "small"
    return "big"


# ───────── Carte ─────────
def board_file(project_id):
    """(fichier du projet, lignes CPL ou None) : le .kicad_pcb en priorité, sinon le placement."""
    files = proj_model.files(project_id)
    pcb = next((f for f in files if f["filename"].lower().endswith(".kicad_pcb") and os.path.isfile(f["path"])), None)
    if pcb:
        return pcb, None
    cpl = next((f for f in files if f["kind"] == "cpl" and os.path.isfile(f["path"])), None)
    if cpl:
        with open(cpl["path"], "rb") as fh:
            data = cpl_service.parse_cpl(fh.read())
        if data["ok"]:
            return cpl, data["rows"]
    return None, None


def load_board(project_id):
    """(géométrie de la carte, fichier) ou (None, None)."""
    f, rows = board_file(project_id)
    return (pcb_board.load(f["path"], rows), f) if f else (None, None)


# ───────── Lignes ─────────
def lines(project_id, board):
    """Lignes de la nomenclature, enrichies pour l'assemblage et numérotées dans l'ordre de soudure."""
    rows = proj_model.bom(project_id)
    ids = [r["component_id"] for r in rows if r["component_id"]]
    places = proj_model.placements(ids)
    extra = {}
    if ids:
        q = get_db().execute(f"SELECT id, min_stock, package FROM components WHERE id IN ({','.join('?' * len(ids))})", ids)
        extra = {r["id"]: r for r in q.fetchall()}
    trays = {(t["storage_id"], t["code"]): t for t in storage_model.all_trays()}
    fps = {f["ref"].upper(): f for f in (board or {}).get("footprints", [])}
    margins = load_margins()

    out = []
    for r in rows:
        refs = _tokens(r["designator"])
        cid = r["component_id"]
        ex = extra.get(cid)
        mine = [fps[x] for x in refs if x in fps]
        footprint = mine[0]["footprint"] if mine else ""
        package = r["package"] or (ex["package"] if ex else "") or ""
        key = package_key(package, footprint)
        tht = any(f["tht"] for f in mine) if mine else bool(_THT.search(f"{package} {footprint}"))
        kind = orientation(refs, footprint, package, r["value"] or "", len(mine[0]["pads"]) if mine else 0)
        stage = _stage(kind, refs, tht, key)
        side = "B" if mine and all(f["side"] == "B" for f in mine) else "F"
        area = max(((f["bbox"][2] - f["bbox"][0]) * (f["bbox"][3] - f["bbox"][1]) for f in mine), default=0)
        place = places.get(cid)
        tray = trays.get((place["storage"], place["tray"])) if place else None
        title, tip, _ = ORIENTATION[kind]
        out.append({
            "id": r["id"], "refs": refs, "per": r["quantity"] or len(refs) or 1,
            "value": r["value"] or "", "package": package, "pkg_key": key, "footprint": footprint,
            "name": r["comp_desc"] or r["value"] or r["mpn"] or r["lcsc"] or "—",
            "component_id": cid, "stock": r["stock_qty"] if cid else None,
            "min": (ex["min_stock"] or 0) if ex else 0, "price": r["unit_price"] or 0,
            "margin": margins.get(key, 0),
            "loc": place["loc"] if place else "", "tray": place["tray"] if place else "",
            "tray_id": tray["id"] if tray else None, "tray_name": (tray["name"] or "") if tray else "",
            "storage": tray["storage"] if tray else "", "idx": place["idx"] if place else None,
            "side": side, "tht": tht, "on_board": len(mine),
            "stage": stage, "kind": kind, "polarized": kind in POLARIZED,
            "orient": {"title": title, "tip": tip, "mark": marker(kind, footprint)},
            "fine": any(0 < f["pitch"] <= FINE_PITCH for f in mine), "epad": any(f["epad"] for f in mine),
            # par étape ; les connecteurs en dernier ; la face du dessus d'abord ; les plus petites pièces d'abord
            "_rank": (_STAGE_RANK[stage], kind == "conn", side == "B", round(area, 2), r["id"]),
        })
    for i, x in enumerate(sorted(out, key=lambda x: x["_rank"])):
        x["order"] = i
        del x["_rank"]
    return out


# ───────── Rails d'alimentation ─────────
_GROUND = re.compile(r"^(GND\w*|\w*GND|0V|VSS\w*)$", re.I)
_POWER = re.compile(r"^[+-]?\d+V\d*|^[+-]?\d+[.,]\d+V|^\+|^(VCC|VDD|VBUS|VBAT|VIN|VSYS|VMOT|VPP|VEE|VREF|VLED|PWR)", re.I)
_SIGNAL = re.compile(r"[_-](ON|OFF|EN|SENSE|SNS|DET|OK|PG)$|MCLR|\{slash\}", re.I)   # commandes, pas des rails
_VOLT = re.compile(r"^([+-])?(\d+)(?:V(\d*)|[.,](\d+)V)", re.I)


def expected_voltage(name):
    """Tension devinée du nom : « +3V3 » → 3.3, « 5V » → 5, « -12V » → -12 ; None si le nom ne la dit pas."""
    m = _VOLT.match(name)
    if not m:
        return None
    sign, whole, frac_v, frac_dot = m.groups()
    v = float(f"{whole}.{frac_v or frac_dot or 0}")
    return -v if sign == "-" else v


def rails(board):
    """Masse et rails d'alimentation trouvés dans les équipotentielles du PCB."""
    names = (board or {}).get("nets", [])
    base = lambda n: n.rsplit("/", 1)[-1]
    grounds = [n for n in names if _GROUND.match(base(n))]
    power = [n for n in names if not n.startswith("Net-(") and n not in grounds
             and _POWER.match(base(n)) and not _SIGNAL.search(base(n))]
    out = [{"net": n, "label": base(n), "expect": expected_voltage(base(n))} for n in power]
    out.sort(key=lambda r: (r["expect"] is None, -(abs(r["expect"]) if r["expect"] is not None else 0), r["label"]))
    ground = next((g for g in grounds if base(g).upper() == "GND"), grounds[0] if grounds else "")
    return {"ground": base(ground) if ground else "", "rails": out}


# ───────── Réglages de l'atelier ─────────
DEFAULT_MARGINS = {"0201": 3, "0402": 3, "0603": 2, "0805": 1}


def load_margins():
    """Pièces en plus à sortir par ligne, selon le boîtier (elles tombent, elles sautent de la pince…)."""
    try:
        m = json.loads(settings_model.get("asm_margins", "") or "null")
    except ValueError:
        m = None
    return m if isinstance(m, dict) else dict(DEFAULT_MARGINS)


def save_margins(raw):
    clean = {}
    for k, v in (raw or {}).items():
        key = package_key(str(k))
        try:
            n = max(0, min(50, int(v)))
        except (TypeError, ValueError):
            continue
        if key and n:
            clean[key] = n
    settings_model.set("asm_margins", json.dumps(clean))
    return clean


def load_package_notes():
    """Tes notes par boîtier (température, panne, technique) : {« 0805 » : « 340 °C… »}."""
    try:
        n = json.loads(settings_model.get("asm_pkg_notes", "") or "{}")
    except ValueError:
        n = {}
    return n if isinstance(n, dict) else {}


def save_package_note(key, text):
    notes = load_package_notes()
    key = package_key(str(key or ""))
    if not key:
        return notes
    text = str(text or "").strip()[:300]
    if text:
        notes[key] = text
    else:
        notes.pop(key, None)
    settings_model.set("asm_pkg_notes", json.dumps(notes, ensure_ascii=False))
    return notes


# ───────── Mémoire des assemblages précédents ─────────
def history(project_id, limit=30):
    """Notes prises lors des assemblages terminés de ce projet, les plus récentes d'abord."""
    rows = get_db().execute(
        "SELECT finished_at, note, progress FROM assembly_sessions "
        "WHERE project_id = ? AND finished_at IS NOT NULL ORDER BY finished_at DESC LIMIT 20", (project_id,)).fetchall()
    out = []
    for r in rows:
        date = (r["finished_at"] or "")[:10]
        try:
            prog = json.loads(r["progress"] or "{}")
        except ValueError:
            prog = {}
        rev = prog.get("revision") or ""
        for n in prog.get("notes") or []:
            out.append({"date": date, "rev": rev, "ref": n.get("ref", ""), "board": n.get("board"), "text": n.get("text", "")})
        if (r["note"] or "").strip():
            out.append({"date": date, "rev": rev, "ref": "", "board": None, "text": r["note"].strip()})
    seen, unique = set(), []
    for n in out:                         # la même remarque recopiée d'un assemblage à l'autre : une fois
        key = (n["ref"], n["text"].lower())
        if key not in seen:
            seen.add(key)
            unique.append(n)
    return unique[:limit]
