"""Modèles SPICE générés à partir des paramètres fournisseur (LCSC surtout).

Chaîne : attributs du composant -> famille -> paramètres effectifs
(défaut < fournisseur < saisie manuelle) -> modèle SPICE -> sous-circuit dont
les ports suivent les numéros de broches du symbole KiCad.

Les valeurs LCSC sont le plus souvent des MAX de datasheet (Rds(on), Vgs(th),
Vf…) : un modèle généré est donc plutôt « pire cas » que typique, et reste une
approximation (pas d'effet thermique, dynamique simplifiée).

Familles gérées : diode, Schottky, Zener, LED, MOSFET N/P (VDMOS), BJT NPN/PNP.
R, C, L : modèle natif de KiCad (rien à générer).
"""
import math
import os
import re
import shutil
import subprocess
import tempfile

VT = 0.025852  # tension thermique à 27 °C

# ───────────────────────── Lecture des valeurs ─────────────────────────

_SI = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "μ": 1e-6, "m": 1e-3, "": 1.0,
       "k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9}
_NUM = re.compile(r"([-+±]?\d+(?:[.,]\d+)?)\s*([pnuµμmkKMG]?)(Ω|ohm|[A-Za-z℃°%]*)")


def quantities(text):
    """'48mΩ@2.5V,5A' -> [(0.048, 'Ω'), (2.5, 'V'), (5.0, 'A')]. Signe ignoré (±, -)."""
    out = []
    for num, pre, unit in _NUM.findall(str(text or "")):
        try:
            v = abs(float(num.replace(",", ".").replace("±", "")))
        except ValueError:
            continue
        # « m » seul devant une unité inconnue : préfixe milli ; « M » idem méga
        out.append((v * _SI.get(pre, 1.0), unit.replace("ohm", "Ω")))
    return out


def first(text, unit=None):
    """Première valeur (de l'unité donnée si précisée). Une plage 'a~b' donne la moyenne."""
    s = str(text or "")
    if "~" in s and "@" not in s:
        vals = [v for v, u in quantities(s) if unit is None or u.upper().startswith(unit.upper())]
        if vals:
            return sum(vals) / len(vals)
    for v, u in quantities(s.split("@")[0] if unit is None else s):
        if unit is None or u.upper().startswith(unit.upper()):
            return v
    return None


def at(text, unit):
    """Valeur après '@' de l'unité donnée : '1V@50mA' , 'A' -> 0.05."""
    s = str(text or "")
    if "@" not in s:
        return None
    for v, u in quantities(s.split("@", 1)[1]):
        if u.upper().startswith(unit.upper()):
            return v
    return None


def _norm(k):
    return re.sub(r"[^a-z0-9]+", " ", k.lower()).strip()


def find_attr(attrs, *words, exclude=()):
    """Valeur du premier attribut dont le nom contient tous les mots (insensible à la casse)."""
    for k, v in (attrs or {}).items():
        n = _norm(k)
        if all(w in n for w in words) and not any(x in n for x in exclude):
            if str(v).strip() not in ("", "-"):
                return str(v)
    return None


# ───────────────────────── Familles ─────────────────────────

FAMILIES = {
    "diode":    {"label": "Diode",       "roles": ["A", "K"]},
    "schottky": {"label": "Schottky",    "roles": ["A", "K"]},
    "zener":    {"label": "Zener",       "roles": ["A", "K"]},
    "led":      {"label": "LED",         "roles": ["A", "K"]},
    "nmos":     {"label": "MOSFET N",    "roles": ["D", "G", "S"]},
    "pmos":     {"label": "MOSFET P",    "roles": ["D", "G", "S"]},
    "npn":      {"label": "BJT NPN",     "roles": ["C", "B", "E"]},
    "pnp":      {"label": "BJT PNP",     "roles": ["C", "B", "E"]},
    "tvs":      {"label": "TVS unidirectionnelle", "roles": ["A", "K"]},
    "tvs_bi":   {"label": "TVS bidirectionnelle",  "roles": ["T1", "T2"], "symmetric": True},
    "diode_series": {"label": "2 diodes en série",         "roles": ["A1", "K2", "M"]},
    "diode_cc": {"label": "2 diodes, cathode commune", "roles": ["A1", "A2", "K"]},
    "diode_ca": {"label": "2 diodes, anode commune",   "roles": ["K1", "K2", "A"]},
    "njfet":    {"label": "JFET N",      "roles": ["D", "G", "S"]},
    "pjfet":    {"label": "JFET P",      "roles": ["D", "G", "S"]},
    "npn2":     {"label": "Double NPN",  "roles": ["C1", "B1", "E1", "C2", "B2", "E2"]},
    "pnp2":     {"label": "Double PNP",  "roles": ["C1", "B1", "E1", "C2", "B2", "E2"]},
    "res_bussed": {"label": "Réseau de résistances (commun)", "roles": ["COM", "R"], "multi": ["R"]},
    "ptc":      {"label": "Fusible réarmable (PTC)", "roles": ["T1", "T2"], "symmetric": True},
    "fuse":     {"label": "Fusible",     "roles": ["T1", "T2"], "symmetric": True},
    "crystal":  {"label": "Quartz",      "roles": ["X1", "X2"], "optional": ["GND"]},
    "resonator": {"label": "Résonateur céramique", "roles": ["X1", "X2", "GND"]},
    "native":   {"label": "R / C / L",   "roles": []},
    "unsupported": {"label": "Non géré", "roles": []},
}


def classify(category_path, description, attrs):
    """(famille, raison). La raison explique un « non géré »."""
    cat = (category_path or "").lower()
    desc = (description or "").lower()
    txt = f"{cat} {desc}"
    typ = (find_attr(attrs, "type", exclude=("fet type", "scr type")) or "").lower()
    number = (find_attr(attrs, "number", exclude=("channels", "pins", "resistors", "h-bridges")) or "").lower()
    config = (find_attr(attrs, "diode configuration") or find_attr(attrs, "configuration") or "").lower()
    discrete_cat = re.search(r"discrete|diode|rectifier|zener|schottky|tvs|transistor|thyristor|bipolar|bjt|"
                             r"mosfet|jfet|\bfets?\b|led indication|optoelectronics", cat)

    # Réseaux de résistances (avant les R natives)
    if re.search(r"resistor networks|resistor arrays|réseau", cat) or ("res array" in desc):
        n_r = first(find_attr(attrs, "number of resistors") or "")
        n_p = first(find_attr(attrs, "number of pins") or "")
        if n_r and n_p and int(n_p) == int(n_r) + 1:
            return "res_bussed", ""
        return "unsupported", "Réseau de résistances isolées (pas encore)"
    if re.search(r"\b(resistor|résistance|resistance|capacitor|condensateur|inductor|inductance)s?\b", cat) \
            and not re.search(r"ferrite|bead|thermistor|varistor|crystal|quartz|network|array|photo", txt):
        return "native", ""
    if re.search(r"ptc|resettable|réarmable", txt):
        return "ptc", ""
    if re.search(r"\bfuses?\b", cat) and not re.search(r"holder|porte", txt):
        return "fuse", ""
    if re.search(r"crystal|quartz|resonator", cat):
        leaf = cat.split("/")[-1]                    # « Crystals, Oscillators, Resonators / Crystals »
        if re.search(r"oscillat", leaf) or re.search(r"xtal osc|\boscillator\b", desc):
            return "unsupported", "Oscillateur actif (alimenté) : pas de modèle générique"
        if re.search(r"resonator|résonateur|ceramic", leaf + " " + desc):
            return "resonator", ""
        return "crystal", ""
    if re.search(r"photoresist|thermistor|varistor|ldr", txt):
        return "unsupported", "Capteur / varistance : pas de modèle générique"

    # Circuits intégrés et mécanique : on le dit avant de chercher un « FET » dans le texte
    if not discrete_cat or re.search(r"driver|regulator|interface|transistor arrays", cat):
        if re.search(r"connector|header|socket|jumper|shunt|development|pc card|tactile|dip switch|slide switch|toggle|push", cat) \
                or (re.search(r"\bmodules?\b", cat) and not re.search(r"\bics?\b", cat)):
            return "unsupported", "Mécanique / module : rien à simuler"
        if re.search(r"relay", cat):
            return "unsupported", "Relais : pas de modèle générique"
        if re.search(r"amplifier|op amp|comparator", cat):
            return "unsupported", "Ampli-op / comparateur : modèle constructeur nécessaire"
        if re.search(r"timer", cat):
            return "unsupported", "Timer : modèle constructeur nécessaire"
        if re.search(r"regulator", cat):
            return "unsupported", "Régulateur : modèle constructeur nécessaire"
        if re.search(r"logic|flip flop|counter|shift register|latch|gates", cat):
            return "unsupported", "Logique numérique : pas de modèle générique"
        if re.search(r"display", cat):
            return "unsupported", "Afficheur : pas de modèle générique"
        if re.search(r"darlington|transistor arrays", txt) and not re.search(r"\b2\b", number):
            return "unsupported", "Réseau de Darlington : pas de modèle générique"
        if not re.search(r"transistor arrays", cat) and (cat or not re.search(r"diode|transistor|mosfet|led\b", desc)):
            return "unsupported", "Circuit intégré : pas de modèle générique"

    if re.search(r"\bleds?\b", txt) or "light emitting" in txt:
        if re.search(r"driver|controller|ws28|sk68|addressable|built-in ic|rgb|bicolor|bi-color|display|7-seg|segment|module", txt):
            return "unsupported", "LED multi-puces ou adressable"
        return "led", ""
    if re.search(r"tvs|esd|transient", txt):
        ch = first(find_attr(attrs, "number of channels") or "1") or 1
        if ch > 1 or "esd" in typ:
            return "unsupported", "Protection ESD multi-voies (pas encore)"
        pol = (find_attr(attrs, "polarity") or "").lower()
        return ("tvs_bi", "") if "bi" in pol or re.search(r"\d+ca\b", desc) else ("tvs", "")
    if re.search(r"\btriacs?\b|\bscrs?\b|thyristors?$|silicon controlled", cat) or re.search(r"\btriac\b|\bscr\b", desc):
        return "unsupported", "Triac / thyristor : pas de modèle générique"
    if re.search(r"diode|rectifier|redresseur|zener|schottky", txt):
        if re.search(r"bridge|pont", txt):
            return "unsupported", "Pont de diodes"
        if re.search(r"series", config):
            return "diode_series", ""
        if re.search(r"common cathode|cathode commune", config):
            return "diode_cc", ""
        if re.search(r"common anode|anode commune", config):
            return "diode_ca", ""
        if re.search(r"\b[2-9]\b|dual|double|array", config):
            return "unsupported", "Plusieurs diodes : configuration non reconnue"
        if "zener" in txt:
            return "zener", ""
        if "schottky" in txt:
            return "schottky", ""
        vf, iff = _vf_if(attrs)
        if vf and vf < 0.62 and (iff or 0) >= 0.1:
            return "schottky", ""
        return "diode", ""
    if "jfet" in txt or find_attr(attrs, "fet type"):
        ft = (find_attr(attrs, "fet type") or desc).lower()
        if "p-ch" in ft or "p ch" in ft:
            return "pjfet", ""
        if "n-ch" in ft or "n ch" in ft:
            return "njfet", ""
        return "unsupported", "JFET : canal N/P inconnu"
    if "mosfet" in txt or find_attr(attrs, "rds"):
        if re.search(r"\b2\b|dual", number) or "dual" in txt or "+p" in typ or "n+p" in txt:
            return "unsupported", "Double MOSFET (pas encore)"
        if "p-channel" in typ or "p channel" in typ or "p-channel" in number or "p-channel" in desc or "p-ch" in desc:
            return "pmos", ""
        if "n-channel" in typ or "n channel" in typ or "n-channel" in number or "n-channel" in desc or "n-ch" in desc:
            return "nmos", ""
        return "unsupported", "MOSFET : canal N/P inconnu"
    if re.search(r"bipolar|bjt|transistor", txt):
        if re.search(r"digital|pre-?biased|résistances intégrées|darlington|igbt", txt):
            return "unsupported", "Transistor numérique / Darlington / IGBT"
        t = typ or number or desc
        if re.search(r"\b2\b|dual", number):
            if "pnp" in t and "npn" not in t:
                return "pnp2", ""
            if "npn" in t and "pnp" not in t:
                return "npn2", ""
            return "unsupported", "Double transistor NPN+PNP (pas encore)"
        if "pnp" in t:
            return "pnp", ""
        if "npn" in t:
            return "npn", ""
        return "unsupported", "Transistor : NPN/PNP inconnu"
    return "unsupported", "Pas de modèle générique pour ce type de composant"


def _vf_if(attrs):
    raw = find_attr(attrs, "forward", "vf") or find_attr(attrs, "forward voltage")
    if not raw:
        return None, None
    vf = first(raw, "V")
    iff = at(raw, "A")
    if iff is None:
        iff = first(find_attr(attrs, "forward current", exclude=("surge", "peak")) or "", "A")
    return vf, iff


# ───────────────────────── Paramètres ─────────────────────────
# Chaque famille : [(clé, libellé, unité, défaut)] ; défaut None = obligatoire.

SCHEMA = {
    "diode": [("vf", "Vf (au courant If)", "V", None), ("if", "If (pour Vf)", "A", 0.01),
              ("vr", "Vr max", "V", 50), ("n", "Coef. d'émission N", "", 1.9),
              ("cj", "Capacité Cj", "F", 4e-12), ("trr", "trr", "s", 4e-9)],
    "schottky": [("vf", "Vf (au courant If)", "V", None), ("if", "If (pour Vf)", "A", 1.0),
                 ("vr", "Vr max", "V", 40), ("n", "Coef. d'émission N", "", 1.1),
                 ("cj", "Capacité Cj", "F", 100e-12)],
    "zener": [("vz", "Vz nominale", "V", None), ("izt", "Courant de test Izt", "A", 5e-3),
              ("zzt", "Impédance Zzt", "Ω", 10.0)],
    "led": [("vf", "Vf (au courant If)", "V", None), ("if", "If", "A", 0.02),
            ("n", "Coef. d'émission N", "", 2.0)],
    "nmos": [("vth", "Vgs(th)", "V", None), ("rds", "Rds(on)", "Ω", None),
             ("vgs_rds", "Vgs pour Rds(on)", "V", None), ("vds", "Vds max", "V", 30),
             ("ciss", "Ciss", "F", 500e-12), ("crss", "Crss", "F", 50e-12), ("coss", "Coss", "F", 80e-12)],
    "npn": [("hfe", "Gain hFE", "", None), ("ic", "Ic max", "A", 0.2), ("ft", "fT", "Hz", 100e6),
            ("vcesat", "Vce(sat)", "V", 0.3), ("cob", "Cob", "F", 4e-12), ("vceo", "Vceo", "V", 40)],
}
SCHEMA["pmos"] = SCHEMA["nmos"]
SCHEMA["pnp"] = SCHEMA["npn"]
SCHEMA.update({
    "tvs": [("vbr", "V claquage Vbr (à 1 mA)", "V", None), ("vc", "V écrêtage Vc (à Ipp)", "V", None),
            ("ipp", "Courant crête Ipp", "A", 1.0), ("cj", "Capacité", "F", 500e-12)],
    "diode_series": SCHEMA["diode"],
    "njfet": [("idss", "Idss", "A", None), ("vp", "|Vgs(off)|", "V", None), ("ciss", "Ciss", "F", 6e-12)],
    "res_bussed": [("r", "Résistance", "Ω", None)],
    "ptc": [("r", "Résistance à 25 °C", "Ω", None)],
    "fuse": [("r", "Résistance à froid", "Ω", None)],
    "crystal": [("f", "Fréquence", "Hz", None), ("esr", "ESR", "Ω", 50.0), ("c0", "Capacité shunt C0", "F", 2e-12),
                ("q", "Facteur Q", "", 30000)],
    "resonator": [("f", "Fréquence", "Hz", None), ("esr", "Impédance de résonance", "Ω", 40.0),
                  ("cl", "Capacité de charge intégrée", "F", 15e-12), ("c0", "Capacité shunt C0", "F", 10e-12),
                  ("q", "Facteur Q", "", 1000)],
})
for _k in ("tvs_bi",):
    SCHEMA[_k] = SCHEMA["tvs"]
for _k in ("diode_cc", "diode_ca"):
    SCHEMA[_k] = SCHEMA["diode"]
SCHEMA["pjfet"] = SCHEMA["njfet"]
SCHEMA["npn2"] = SCHEMA["pnp2"] = SCHEMA["npn"]

_LED_N = {"red": 1.9, "rouge": 1.9, "orange": 1.9, "yellow": 2.0, "jaune": 2.0, "amber": 1.9,
          "green": 3.0, "vert": 3.0, "blue": 3.5, "bleu": 3.5, "white": 3.5, "blanc": 3.5,
          "warm white": 3.5, "uv": 3.5, "purple": 3.5, "pink": 3.5}


def supplier_params(family, attrs):
    """Ce qu'on sait lire dans les attributs fournisseur, pour une famille."""
    p = {}
    if family in ("diode", "schottky", "led", "diode_series", "diode_cc", "diode_ca"):
        vf, iff = _vf_if(attrs)
        if vf:
            p["vf"] = vf
        if iff:
            p["if"] = iff
        vr = find_attr(attrs, "reverse", "vr", exclude=("leakage", "current", "recovery")) or \
            find_attr(attrs, "reverse voltage", exclude=("leakage",))
        if vr and first(vr, "V"):
            p["vr"] = first(vr, "V")
        trr = find_attr(attrs, "reverse recovery")
        if trr and first(trr, "s"):
            p["trr"] = first(trr, "s")
        cj = find_attr(attrs, "capacitance")
        if cj and first(cj, "F"):
            p["cj"] = first(cj, "F")
        if family == "led":
            color = (find_attr(attrs, "color", exclude=("lens", "temperature")) or "").lower()
            for k, n in _LED_N.items():
                if k in color:
                    p["n"] = n
    elif family == "zener":
        vz = find_attr(attrs, "zener voltage", "nom") or find_attr(attrs, "zener voltage")
        if vz and first(vz, "V"):
            p["vz"] = first(vz, "V")
        zzt = find_attr(attrs, "zzt")
        if zzt and first(zzt):
            p["zzt"] = first(zzt)
            if at(zzt, "A"):
                p["izt"] = at(zzt, "A")
        izt = find_attr(attrs, "test current")
        if izt and first(izt, "A"):
            p["izt"] = first(izt, "A")
    elif family in ("nmos", "pmos"):
        vth = find_attr(attrs, "threshold")
        if vth and first(vth, "V"):
            p["vth"] = first(vth, "V")
        rds = find_attr(attrs, "rds")
        if rds:
            r = first(rds, "Ω")
            if r:
                p["rds"] = r
                vg = at(rds, "V")
                if vg:
                    p["vgs_rds"] = vg
        for key, words in (("vds", ("drain to source",)), ("ciss", ("ciss",)), ("crss", ("crss",)),
                           ("coss", ("coss",))):
            raw = find_attr(attrs, *words)
            unit = "V" if key == "vds" else "F"
            if raw and first(raw, unit):
                p[key] = first(raw, unit)
    elif family in ("tvs", "tvs_bi"):
        for key, words, unit in (("vbr", ("breakdown",), "V"), ("vc", ("clamping",), "V"),
                                 ("ipp", ("peak pulse current",), "A"), ("cj", ("capacitance",), "F")):
            raw = find_attr(attrs, *words)
            if raw and first(raw, unit):
                p[key] = first(raw, unit)
    elif family in ("njfet", "pjfet"):
        raw = find_attr(attrs, "idss") or find_attr(attrs, "drain current")
        if raw and first(raw, "A"):
            p["idss"] = first(raw, "A")
        raw = find_attr(attrs, "cutoff") or find_attr(attrs, "vgs off")
        if raw and first(raw, "V"):
            p["vp"] = first(raw, "V")
        raw = find_attr(attrs, "ciss")
        if raw and first(raw, "F"):
            p["ciss"] = first(raw, "F")
    elif family == "res_bussed":
        raw = find_attr(attrs, "resistance")
        if raw and first(raw, "Ω"):
            p["r"] = first(raw, "Ω")
    elif family == "ptc":
        raw = find_attr(attrs, "resistance", "25", exclude=("trip",)) or \
            find_attr(attrs, "resistance", exclude=("trip", "post"))
        if raw and first(raw, "Ω"):
            p["r"] = first(raw, "Ω")
    elif family == "fuse":
        raw = find_attr(attrs, "resistance")
        if raw and first(raw, "Ω"):
            p["r"] = first(raw, "Ω")
    elif family in ("crystal", "resonator"):
        raw = find_attr(attrs, "frequency", exclude=("stability", "tolerance"))
        if raw and first(raw, "Hz"):
            p["f"] = first(raw, "Hz")
        raw = find_attr(attrs, "resonant impedance") or find_attr(attrs, "esr") or find_attr(attrs, "equivalent series")
        if raw and first(raw, "Ω"):
            p["esr"] = first(raw, "Ω")
        raw = find_attr(attrs, "load capacitance")
        if raw and first(raw, "F") and family == "resonator":
            p["cl"] = first(raw, "F")
    elif family in ("npn", "pnp", "npn2", "pnp2"):
        h = find_attr(attrs, "current gain") or find_attr(attrs, "hfe")
        if h and first(h):
            p["hfe"] = first(h.split("@")[0])
        for key, words, unit in (("ic", ("collector", "ic"), "A"), ("ft", ("transition",), "Hz"),
                                 ("vcesat", ("saturation",), "V"), ("cob", ("output capacitance",), "F"),
                                 ("vceo", ("vceo",), "V")):
            raw = find_attr(attrs, *words, exclude=("cutoff",))
            if raw and first(raw, unit):
                p[key] = first(raw, unit)
    return p


def effective(family, attrs, overrides=None):
    """[{key,label,unit,value,source}] + liste des obligatoires manquants."""
    sup = supplier_params(family, attrs)
    ov = {k: v for k, v in (overrides or {}).items() if v not in (None, "")}
    rows, missing = [], []
    for key, label, unit, default in SCHEMA.get(family, []):
        if key in ov:
            val, src = float(ov[key]), "manuel"
        elif key in sup:
            val, src = sup[key], "fournisseur"
        elif key == "vc" and family in ("tvs", "tvs_bi") and (ov.get("vbr") or sup.get("vbr")):
            val, src = 1.45 * float(ov.get("vbr") or sup.get("vbr")), "défaut"
        elif key == "r" and family == "fuse":
            irat = first(find_attr(attrs, "current rating") or find_attr(attrs, "rated current") or "", "A")
            if irat:
                val, src = round(0.1 / irat, 4), "défaut"      # ordre de grandeur d'un fusible CMS
            else:
                val, src = None, "manquant"
                missing.append(label)
        elif key == "vgs_rds" and family in ("nmos", "pmos"):
            vth = ov.get("vth") or sup.get("vth")
            val, src = (10.0 if (vth or 2) > 2.2 else 4.5), "défaut"
        elif default is not None:
            val, src = default, "défaut"
        else:
            val, src = None, "manquant"
            missing.append(label)
        rows.append({"key": key, "label": label, "unit": unit, "value": val, "source": src})
    return rows, missing


def _vals(rows):
    return {r["key"]: r["value"] for r in rows}


def _f(x):
    """Nombre SPICE compact."""
    if x == 0:
        return "0"
    for exp, suf in ((1e-12, "p"), (1e-9, "n"), (1e-6, "u"), (1e-3, "m"), (1, ""), (1e3, "k"), (1e6, "Meg")):
        if abs(x) < exp * 1000:
            return f"{x / exp:.4g}{suf}"
    return f"{x:.4g}"


# ───────────────────────── Modèles ─────────────────────────

def _diode_is(vf, iff, n, rs):
    vj = max(vf - iff * rs, 0.05)
    return iff / math.expm1(vj / (n * VT))


def model_card(family, p, name):
    """Texte .model (et l'élément à instancier). Renvoie (ligne_element, [lignes .model], notes, derived)."""
    notes = []
    if family in CUSTOM:
        return "", [], [], _derived(family, p)
    if family in ("diode", "schottky", "led"):
        vf, iff, n = p["vf"], p["if"], p["n"]
        frac = 0.05 if family == "led" else 0.15
        rs = frac * vf / iff
        is_ = _diode_is(vf, iff, n, rs)
        bv = p.get("vr", 5 if family == "led" else 50)
        bv = 5.0 if family == "led" else bv * 1.2
        parts = [f"Is={_f(is_)}", f"N={n:.3g}", f"Rs={_f(rs)}", f"BV={_f(bv)}", "IBV=10u"]
        cj = p.get("cj", 20e-12 if family == "led" else 4e-12)
        parts.append(f"Cjo={_f(cj)}")
        if family == "diode" and p.get("trr"):
            parts.append(f"TT={_f(p['trr'] / 1.5)}")
        return "D1 nA nK {m}", [f".model {{m}} D({' '.join(parts)})"], notes, {"is": is_, "rs": rs, "n": n}
    if family == "zener":
        vz, izt, zzt = p["vz"], p["izt"], p["zzt"]
        nbv = max(1.0, min(zzt * izt / VT, 60))
        parts = ["Is=1e-14", "N=1", "Rs=1", f"BV={_f(vz)}", f"IBV={_f(izt)}", f"NBV={nbv:.3g}", "Cjo=100p"]
        return "D1 nA nK {m}", [f".model {{m}} D({' '.join(parts)})"], notes, {"nbv": nbv}
    if family in ("nmos", "pmos"):
        vth, rds, vg = p["vth"], p["rds"], p["vgs_rds"]
        ov = vg - vth
        if ov < 0.3:
            notes.append(f"Vgs ({vg:g} V) très proche de Vth ({vth:g} V) : Kp calculé avec 0,3 V d'overdrive.")
            ov = 0.3
        rpar = 0.4 * rds
        kp = 1.0 / ((rds - rpar) * ov)
        crss = p["crss"]
        cgs = max(p["ciss"] - crss, crss)
        cjo = max(p["coss"] - crss, crss)
        rd, rs_ = rpar * 0.8, rpar * 0.2
        sgn = -1 if family == "pmos" else 1
        parts = (["pchan"] if family == "pmos" else []) + [
            f"Vto={_f(sgn * vth)}", f"Kp={kp:.4g}", f"Rd={_f(rd)}", f"Rs={_f(rs_)}", "Rg=2", "Lambda=0.01",
            f"Cgdmax={_f(crss * 4)}", f"Cgdmin={_f(crss * 0.5)}", "a=0.5", f"Cgs={_f(cgs)}",
            f"Cjo={_f(cjo)}", "M=0.5", "Is=1e-12", "N=1", f"Rb={_f(max(rds, 1e-3))}"]
        return "M1 nD nG nS {m}", [f".model {{m}} VDMOS ({' '.join(parts)})"], notes, \
            {"kp": kp, "rpar": rpar, "vth": vth}
    if family in ("npn", "pnp"):
        hfe, ic, ft, vcesat, cob = p["hfe"], p["ic"], p["ft"], p["vcesat"], p["cob"]
        is_ = 1e-14 * max(min(ic / 0.1, 100), 0.1)
        rc = max(0.5 * vcesat / ic, 0.01)
        tf = 0.7 / (2 * math.pi * ft)
        parts = [f"Is={_f(is_)}", f"Bf={hfe:.4g}", "Br=1", "Vaf=100", f"Ikf={_f(ic)}", f"Rc={_f(rc)}",
                 f"Re={_f(rc / 10)}", "Rb=10", f"Cje={_f(2 * cob)}", f"Cjc={_f(cob)}", f"Tf={_f(tf)}",
                 "Nf=1"]
        typ = "PNP" if family == "pnp" else "NPN"
        return "Q1 nC nB nE {m}", [f".model {{m}} {typ}({' '.join(parts)})"], notes, {"is": is_}
    raise ValueError(family)


# ── Familles à corps personnalisé (plusieurs éléments, broches multiples) ──

def _derived(family, p):
    if family in ("tvs", "tvs_bi"):
        return {"rs": max((p["vc"] - p["vbr"]) / max(p["ipp"], 1e-3), 1e-3)}
    if family in ("diode_series", "diode_cc", "diode_ca"):
        return model_card("diode", p, "x")[3]
    if family in ("njfet", "pjfet"):
        return {"beta": p["idss"] / p["vp"] ** 2}
    if family in ("crystal", "resonator"):
        w = 2 * math.pi * p["f"]
        lm = p["q"] * p["esr"] / w
        return {"lm": lm, "cm": 1 / (w * w * lm)}
    if family in ("npn2", "pnp2"):
        return model_card(family[:3], p, "x")[3]
    return {}


def _body(family, name, p, rp):
    """Lignes du sous-circuit. rp : {rôle: [ports]} (premier port = nœud du rôle)."""
    m = f"{name}_m"
    one = {r: v[0] for r, v in rp.items() if v}
    d = _derived(family, p)
    notes = []
    if family == "tvs":
        return [f"D1 {one['A']} {one['K']} {m}",
                f".model {m} D(Is=1e-12 N=1.1 Rs={_f(d['rs'])} BV={_f(p['vbr'])} IBV=1m NBV=1 Cjo={_f(p['cj'])})"], notes
    if family == "tvs_bi":
        bv = max(p["vbr"] - 0.65, 0.5)
        return [f"D1 {one['T1']} nmid {m}", f"D2 {one['T2']} nmid {m}",
                f".model {m} D(Is=1e-12 N=1.1 Rs={_f(d['rs'] / 2)} BV={_f(bv)} IBV=1m NBV=1 Cjo={_f(2 * p['cj'])})"], notes
    if family in ("diode_series", "diode_cc", "diode_ca"):
        _, models, _, _ = model_card("diode", p, name)
        pairs = {"diode_series": (("A1", "M"), ("M", "K2")), "diode_cc": (("A1", "K"), ("A2", "K")),
                 "diode_ca": (("A", "K1"), ("A", "K2"))}[family]
        return [f"D{i + 1} {one[a]} {one[k]} {m}" for i, (a, k) in enumerate(pairs)] + \
            [x.format(m=m) for x in models], notes
    if family in ("njfet", "pjfet"):
        typ = "PJF" if family == "pjfet" else "NJF"
        c = p["ciss"] / 2
        return [f"J1 {one['D']} {one['G']} {one['S']} {m}",
                f".model {m} {typ}(Vto={_f(-p['vp'])} Beta={_f(d['beta'])} Lambda=0.01 Rd=1 Rs=1 "
                f"Cgs={_f(c)} Cgd={_f(c)} Is=1e-14)"], notes
    if family == "res_bussed":
        return [f"R{i + 1} {port} {one['COM']} {_f(p['r'])}" for i, port in enumerate(rp.get("R", []))], notes
    if family in ("ptc", "fuse"):
        notes.append("Résistance seule : le déclenchement n'est pas simulé." if family == "ptc"
                     else "Résistance seule : la fusion n'est pas simulée.")
        return [f"R1 {one['T1']} {one['T2']} {_f(p['r'])}"], notes
    if family in ("crystal", "resonator"):
        lines = [f"Rm {one['X1']} nm1 {_f(p['esr'])}", f"Lm nm1 nm2 {_f(d['lm'])}", f"Cm nm2 {one['X2']} {_f(d['cm'])}",
                 f"C0 {one['X1']} {one['X2']} {_f(p['c0'])}"]
        if family == "resonator":
            lines += [f"CL1 {one['X1']} {one['GND']} {_f(2 * p['cl'])}", f"CL2 {one['X2']} {one['GND']} {_f(2 * p['cl'])}"]
        return lines, notes
    if family in ("npn2", "pnp2"):
        _, models, _, _ = model_card(family[:3], p, name)
        return [f"Q1 {one['C1']} {one['B1']} {one['E1']} {m}", f"Q2 {one['C2']} {one['B2']} {one['E2']} {m}"] + \
            [x.format(m=m) for x in models], notes
    raise ValueError(family)


CUSTOM = {"tvs", "tvs_bi", "diode_series", "diode_cc", "diode_ca", "njfet", "pjfet", "res_bussed", "ptc", "fuse",
          "crystal", "resonator", "npn2", "pnp2"}


def _port(num):
    return "p" + re.sub(r"[^A-Za-z0-9]", "_", str(num))


def build_subckt(name, family, p, pins, roles):
    """pins : [(numéro, nom)] dans l'ordre du symbole ; roles : {numéro: rôle|'NC'}.
    Renvoie (texte, sim_pins, notes). Lève ValueError si un rôle obligatoire manque."""
    need = FAMILIES[family]["roles"]
    ports = [_port(n) for n, _ in pins]
    if family in CUSTOM:
        return _build_custom(name, family, p, pins, roles, ports)
    elem, models, notes, _ = model_card(family, p, name)
    first_port = {}
    extra = []
    for (num, _), port in zip(pins, ports):
        role = roles.get(num, "NC")
        if role in need:
            if role in first_port:
                extra.append(f"R{port} {port} {first_port[role]} 1u")
            else:
                first_port[role] = port
    for r in need:
        if r not in first_port:
            raise ValueError(f"broche « {r} » non attribuée")
    anchor = first_port[need[-1]]
    for (num, _), port in zip(pins, ports):
        if roles.get(num, "NC") not in need:
            extra.append(f"R{port} {port} {anchor} 1T")
    mname = f"{name}_m"
    for r in need:
        elem = elem.replace(f"n{r} ", f"{first_port[r]} ", 1) if f"n{r} " in elem else elem
    elem = elem.format(m=mname)
    # ASCII pur : le parseur SPICE de KiCad 7 rejette tout le fichier sur un accent.
    label = FAMILIES[family]["label"].encode("ascii", "ignore").decode()
    lines = [f"* {name} - {label} - genere par StockElec (approximation)",
             f".subckt {name} {' '.join(ports)}", elem] + extra + \
            [m.format(m=mname) for m in models] + [f".ends {name}"]
    sim_pins = " ".join(f"{num}={port}" for (num, _), port in zip(pins, ports))
    return "\n".join(lines) + "\n", sim_pins, notes


def _header(name, family):
    # ASCII pur : le parseur SPICE de KiCad 7 rejette tout le fichier sur un accent.
    label = FAMILIES[family]["label"].encode("ascii", "ignore").decode()
    return f"* {name} - {label} - genere par StockElec (approximation)"


def _build_custom(name, family, p, pins, roles, ports):
    fam = FAMILIES[family]
    need, opt, multi = fam["roles"], fam.get("optional", []), fam.get("multi", [])
    rp, extra = {}, []
    for (num, _), port in zip(pins, ports):
        role = roles.get(num, "NC")
        if role in need or role in opt:
            if role in rp and role not in multi:
                extra.append(f"R{port} {port} {rp[role][0]} 1u")      # broches doublées : reliées
            else:
                rp.setdefault(role, []).append(port)
    for r in need:
        if r not in rp:
            raise ValueError(f"broche « {r} » non attribuée")
    anchor = rp[need[0]][0]
    for (num, _), port in zip(pins, ports):
        role = roles.get(num, "NC")
        if role not in need and role not in opt:
            extra.append(f"R{port} {port} {anchor} 1T")
        elif role in opt and rp[role][0] == port:
            extra.append(f"R{port}_ref {port} {anchor} 1T")            # broche de boîtier : jamais flottante
    body, notes = _body(family, name, p, rp)
    lines = [_header(name, family), f".subckt {name} {' '.join(ports)}"] + body + extra + [f".ends {name}"]
    sim_pins = " ".join(f"{num}={port}" for (num, _), port in zip(pins, ports))
    return "\n".join(lines) + "\n", sim_pins, notes


# ───────────────────────── Brochage ─────────────────────────

_ROLE_NAMES = {
    "A": {"a", "anode", "+"}, "K": {"k", "c", "cathode", "-", "ka"},
    "G": {"g", "gate"}, "D": {"d", "drain"}, "S": {"s", "source"},
    "B": {"b", "base"}, "C": {"c", "collector", "col"}, "E": {"e", "emitter", "emit"},
}
_NC = {"nc", "n c", "dnc", "~"}

# Brochages usuels quand les broches ne sont que des numéros (à confirmer à la main)
_GUESS = {
    ("diode", 2): {"1": "K", "2": "A"},
    ("nmos", 3): {"1": "G", "2": "S", "3": "D"},
    ("bjt", 3): {"1": "B", "2": "E", "3": "C"},
    ("mos8", 8): {"1": "S", "2": "S", "3": "S", "4": "G", "5": "D", "6": "D", "7": "D", "8": "D"},
}


_DIODES2 = ("diode", "schottky", "zener", "led", "tvs")
_GUESS.update({
    ("diode_series", 3): {"1": "A1", "2": "K2", "3": "M"},     # BAV99 / BAS40-04
    ("diode_cc", 3): {"1": "A1", "2": "A2", "3": "K"},         # BAT54C / BAV70
    ("diode_ca", 3): {"1": "K1", "2": "K2", "3": "A"},         # BAT54A / BAW56
    ("jfet", 3): {"1": "D", "2": "S", "3": "G"},               # MMBFJ201, J201, 2N5457 (SOT-23 / TO-92)
    ("crystal", 4): {"1": "X1", "2": "GND", "3": "X2", "4": "GND"},
    ("resonator", 3): {"1": "X1", "2": "GND", "3": "X2"},
    ("bjt2", 6): {"1": "E1", "2": "B1", "3": "C2", "4": "E2", "5": "B2", "6": "C1"},   # SOT-363 BC847BS/BC857BS
})


def guess_roles(family, pins, package=""):
    """(roles {num: rôle}, sûr: bool, note). « sûr » = déduit des noms de broches."""
    fam = FAMILIES[family]
    need, opt = fam["roles"], fam.get("optional", [])
    nums = [n for n, _ in pins]
    live = [n for n, nm in pins if (nm or "").strip().lower() not in _NC]
    if fam.get("symmetric") and len(live) == len(need):
        roles = {n: "NC" for n in nums}
        roles.update(dict(zip(live, need)))
        return roles, True, "composant symétrique : sens indifférent"
    if family == "crystal" and len(live) == 2:
        roles = {n: "NC" for n in nums}
        roles.update(dict(zip(live, ["X1", "X2"])))
        return roles, True, "quartz 2 broches : sens indifférent"

    roles, named = {}, 0
    for num, nm in pins:
        n = (nm or "").strip().lower()
        if n in _NC:
            roles[num] = "NC"
            continue
        hit = None
        for r in need + opt:
            if n == r.lower() or n in _ROLE_NAMES.get(r, ()) or n.rstrip("0123456789") in _ROLE_NAMES.get(r, ()):
                hit = r
                break
        if family in _DIODES2 and n == "c":
            hit = "K"
        if family == "res_bussed" and n in ("com", "common", "c"):
            hit = "COM"
        if hit:
            roles[num] = hit
            named += 1
    if family == "res_bussed":
        if "COM" in roles.values():
            return {n: roles.get(n, "R") if roles.get(n) != "NC" else "NC" for n in nums}, True, "commun déduit du nom de broche"
        g = {n: ("COM" if n == "1" else "R") for n in nums}
        return g, False, "broche 1 = commun supposée (repère du boîtier SIP), à vérifier"
    if named and all(r in roles.values() for r in need):
        for num, _ in pins:
            roles.setdefault(num, "NC")
        return roles, True, "déduit des noms de broches"

    key = None
    if family in _DIODES2 and len(nums) == 2:
        key = ("diode", 2)
    elif family in ("diode_series", "diode_cc", "diode_ca") and len(nums) == 3:
        key = (family, 3)
    elif family in ("njfet", "pjfet") and len(nums) == 3:
        key = ("jfet", 3)
    elif family == "crystal" and len(nums) == 4:
        key = ("crystal", 4)
    elif family == "resonator" and len(nums) == 3:
        key = ("resonator", 3)
    elif family in ("npn2", "pnp2") and len(nums) == 6:
        key = ("bjt2", 6)
    elif family in ("nmos", "pmos") and len(nums) == 3:
        key = ("nmos", 3)
        if re.search(r"to-?252|to-?220|to-?263|dpak|d2pak|to-?247", (package or "").lower()):
            return {"1": "G", "2": "D", "3": "S"}, False, "brochage TO-252/TO-220 supposé (1=G 2=D 3=S)"
    elif family in ("nmos", "pmos") and len(nums) in (8, 9):
        key = ("mos8", 8)
    elif family in ("npn", "pnp") and len(nums) == 3:
        key = ("bjt", 3)
    if key and all(n in _GUESS[key] or n.upper() in ("EP", "PAD", "9") for n in nums):
        g = dict(_GUESS[key])
        for n in nums:
            if n not in g:
                g[n] = "D" if family in ("nmos", "pmos") else "NC"
        return {n: g[n] for n in nums}, False, "brochage usuel supposé, à vérifier sur la datasheet"
    return {n: roles.get(n, "") for n in nums}, False, "brochage inconnu"


# ───────────────────────── Courbes analytiques ─────────────────────────

def curves(family, p, derived):
    """Courbe du modèle + point(s) datasheet pour l'aperçu. Dict prêt pour le JSON."""
    if family in ("tvs", "tvs_bi"):
        rs, vbr = derived["rs"], p["vbr"]
        pts = []
        for k in range(61):
            i = p["ipp"] * (k / 60) ** 2 + 1e-4
            pts.append([vbr + VT * math.log(i / 1e-3) + i * rs, i])
        return {"x": "V inverse (V)", "y": "I (A)", "curve": pts,
                "marks": [[vbr, 1e-3, "Vbr à 1 mA"], [p["vc"], p["ipp"], "Vc à Ipp"]]}
    if family in ("njfet", "pjfet"):
        vp, beta = p["vp"], derived["beta"]
        pts = [[-vp + vp * k / 60, beta * (vp * k / 60) ** 2 * 1e3] for k in range(61)]
        return {"x": "Vgs (V)" if family == "njfet" else "-Vgs (V)", "y": "Id (mA)", "curve": pts,
                "marks": [[0, p["idss"] * 1e3, "Idss"]]}
    if family in ("crystal", "resonator"):
        f0, lm, cm, rm, c0 = p["f"], derived["lm"], derived["cm"], p["esr"], p["c0"]
        span = 0.004 if family == "crystal" else 0.04
        pts = []
        for k in range(241):
            f = f0 * (1 - span / 2 + span * k / 240)
            w = 2 * math.pi * f
            zm = complex(rm, w * lm - 1 / (w * cm))
            z0 = complex(0, -1 / (w * c0))
            z = zm * z0 / (zm + z0)
            pts.append([f / 1e6, math.log10(max(abs(z), 1e-3))])
        return {"x": "f (MHz)", "y": "log10 |Z| (Ω)", "curve": pts, "marks": [[f0 / 1e6, math.log10(rm), "f nominale, ESR"]]}
    if family in ("diode_series", "diode_cc", "diode_ca"):
        return curves("diode", p, derived)
    if family in ("npn2", "pnp2"):
        return curves(family[:3], p, derived)
    if family in ("diode", "schottky", "led"):
        is_, n, rs = derived["is"], derived["n"], derived["rs"]
        iff = p["if"]
        pts = []
        for k in range(61):
            i = iff * 2 * (k / 60) ** 2 + 1e-9
            pts.append([n * VT * math.log(i / is_ + 1) + i * rs, i * 1e3])
        return {"x": "V (V)", "y": "I (mA)", "curve": pts, "marks": [[p["vf"], iff * 1e3, "datasheet"]]}
    if family == "zener":
        vz, izt, nbv = p["vz"], p["izt"], derived["nbv"]
        pts = []
        for k in range(61):
            i = izt * 3 * (k / 60) ** 2 + 1e-7
            pts.append([vz + nbv * VT * math.log(i / izt) + i * 1.0, i * 1e3])
        pts = [q for q in pts if q[0] > vz * 0.8]
        return {"x": "V inverse (V)", "y": "I (mA)", "curve": pts, "marks": [[vz, izt * 1e3, "Vz nominale"]]}
    if family in ("nmos", "pmos"):
        kp, rpar, vth = derived["kp"], derived["rpar"], derived["vth"]
        top = max(10.0, p["vgs_rds"] * 1.2)
        pts = []
        for k in range(61):
            vg = vth + 0.3 + (top - vth - 0.3) * k / 60
            pts.append([vg, (rpar + 1 / (kp * (vg - vth))) * 1e3])
        return {"x": "|Vgs| (V)", "y": "Rds(on) (mΩ)", "curve": pts,
                "marks": [[p["vgs_rds"], p["rds"] * 1e3, "datasheet"]]}
    if family in ("npn", "pnp"):
        is_ = derived["is"]
        pts = []
        for k in range(61):
            ic = p["ic"] * (k / 60) ** 2 + 1e-6
            pts.append([VT * math.log(ic / is_ + 1), ic * 1e3])
        return {"x": "|Vbe| (V)", "y": "Ic (mA)", "curve": pts, "marks": []}
    return None


# ───────────────────────── Vérification ngspice ─────────────────────────

_WIN_CANDIDATES = [r"C:\Spice64\bin\ngspice_con.exe", r"C:\Spice64\bin\ngspice.exe",
                   r"C:\Program Files\Spice64\bin\ngspice_con.exe", r"C:\Program Files\ngspice\bin\ngspice_con.exe"]


def find_ngspice(configured=""):
    if configured and os.path.isfile(configured):
        return configured
    for exe in ("ngspice_con", "ngspice"):
        p = shutil.which(exe)
        if p:
            return p
    for c in _WIN_CANDIDATES:
        if os.path.isfile(c):
            return c
    return ""


def _bench(family, name, ports_by_role, nports, p):
    """Banc de test : (lignes, expression mesurée, valeur attendue, libellé, tolérance)."""
    def inst(mapping):
        nodes = [mapping.get(i, f"nc{i}") for i in range(nports)]
        return f"X1 {' '.join(nodes)} {name}"
    idx = ports_by_role
    if family == "tvs":
        m = {idx["A"]: "0", idx["K"]: "k"}
        return [inst(m), "I1 0 k DC 1m", ".op"], "v(k)", p["vbr"], "Vbr à 1 mA", 0.10
    if family == "tvs_bi":
        m = {idx["T1"]: "k", idx["T2"]: "0"}
        return [inst(m), "I1 0 k DC 1m", ".op"], "v(k)", p["vbr"], "Vbr à 1 mA", 0.12
    if family in ("diode_series", "diode_cc", "diode_ca"):
        a, k = {"diode_series": ("A1", "M"), "diode_cc": ("A1", "K"), "diode_ca": ("A", "K1")}[family]
        m = {idx[a]: "a", idx[k]: "0"}
        return [inst(m), f"I1 0 a DC {_f(p['if'])}", ".op"], "v(a)", p["vf"], "Vf de la 1re diode", 0.12
    if family in ("njfet", "pjfet"):
        s = -1 if family == "pjfet" else 1
        m = {idx["D"]: "d", idx["G"]: "0", idx["S"]: "0"}
        return [inst(m), f"VD d 0 DC {s * 5}", ".op"], "abs(i(VD))", p["idss"], "Idss à Vgs = 0", 0.15
    if family in ("res_bussed", "ptc", "fuse"):
        a, b = ("COM", "R") if family == "res_bussed" else ("T1", "T2")
        m = {idx[a]: "t", idx[b]: "0"}
        return [inst(m), "V1 t 0 DC 0.1", ".op"], "0.1/abs(i(V1))", p["r"], "Résistance", 0.03
    if family in ("crystal", "resonator"):
        m = {idx["X1"]: "x", idx["X2"]: "0"}
        if "GND" in idx:
            m[idx["GND"]] = "0"
        f = p["f"]
        return [inst(m), "V1 x 0 DC 0 AC 1", f"*AC {f * 0.98:.6g} {f * 1.02:.6g}"], "mag(i(V1))", f, \
            "Résonance série", 0.01
    if family in ("npn2", "pnp2"):
        s = -1 if family == "pnp2" else 1
        ib = 0.01 / p["hfe"] if p["ic"] > 0.02 else p["ic"] / 4 / p["hfe"]
        m = {idx["C1"]: "c", idx["B1"]: "b", idx["E1"]: "0"}
        return [inst(m), f"VC c 0 DC {s * 5}", f"IB 0 b DC {_f(s * ib)}", ".op"], \
            f"abs(i(VC))/{ib}", p["hfe"], "hFE (transistor 1)", 0.35
    if family in ("diode", "schottky", "led"):
        m = {idx["A"]: "a", idx["K"]: "0"}
        return [inst(m), f"I1 0 a DC {_f(p['if'])}", ".op"], "v(a)", p["vf"], "Vf à If", 0.12
    if family == "zener":
        m = {idx["A"]: "0", idx["K"]: "k"}
        return [inst(m), f"I1 0 k DC {_f(p['izt'])}", ".op"], "v(k)", p["vz"], "Vz à Izt", 0.08
    if family in ("nmos", "pmos"):
        s = -1 if family == "pmos" else 1
        idr = 0.5 if p["rds"] < 0.5 else 0.01
        m = {idx["D"]: "d", idx["G"]: "g", idx["S"]: "0"}
        return [inst(m), f"VG g 0 DC {s * p['vgs_rds']}", f"I1 d 0 DC {_f(-s * idr)}", ".op"], \
            f"abs(v(d))/{idr}", p["rds"], "Rds(on) à Vgs", 0.15
    if family in ("npn", "pnp"):
        s = -1 if family == "pnp" else 1
        ib = 0.01 / p["hfe"] if p["ic"] > 0.02 else p["ic"] / 4 / p["hfe"]
        m = {idx["C"]: "c", idx["B"]: "b", idx["E"]: "0"}
        return [inst(m), f"VC c 0 DC {s * 5}", f"IB 0 b DC {_f(s * ib)}", ".op"], \
            f"abs(i(VC))/{ib}", p["hfe"], "hFE à Vce = 5 V", 0.35
    return None


def check(ngspice, family, name, subckt_text, pins, roles, p):
    """Lance ngspice sur le sous-circuit. {ok, value, expected, label, msg}."""
    if not ngspice:
        return {"ok": None, "msg": "ngspice introuvable : vérification non faite"}
    need = FAMILIES[family]["roles"] + FAMILIES[family].get("optional", [])
    nums = [n for n, _ in pins]
    by_role = {}
    for i, n in enumerate(nums):
        r = roles.get(n)
        if r in need and r not in by_role:
            by_role[r] = i
    bench = _bench(family, name, by_role, len(nums), p)
    if not bench:
        return {"ok": None, "msg": "pas de banc pour cette famille"}
    lines, expr, expected, label, tol = bench
    floating = sorted(set(re.findall(r"\bnc\d+\b", " ".join(lines))))
    pull = [f"R{n} {n} 0 1G" for n in floating]          # broches non câblées du banc : jamais flottantes
    ac = next((ln for ln in lines if ln.startswith("*AC ")), None)
    if ac:
        f1, f2 = ac.split()[1:3]
        ctrl = [".control", f"ac lin 4001 {f1} {f2}", f"let mz = {expr}", "meas ac pk MAX mz", "let res = 0", "print res",
                "quit", ".endc", ".end"]
    else:
        ctrl = [".control", "op", f"let res = {expr}", "print res", "quit", ".endc", ".end"]
    net = ["* banc StockElec", subckt_text] + [ln for ln in lines if not ln.startswith("*AC ")] + pull + ctrl
    with tempfile.TemporaryDirectory(prefix="se_spice_") as d:
        path = os.path.join(d, "bench.cir")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(net) + "\n")
        try:
            r = subprocess.run([ngspice, "-b", path], capture_output=True, text=True, timeout=15,
                               cwd=d, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except (OSError, subprocess.TimeoutExpired) as e:
            return {"ok": False, "msg": f"ngspice n'a pas tourné : {e}"}
    out = (r.stdout or "") + (r.stderr or "")
    m = re.search(r"pk\s*=\s*[-+0-9.eE]+\s+at\s*=\s*([-+0-9.eE]+)", out) if ac else \
        re.search(r"res\s*=\s*([-+0-9.eE]+)", out)
    if not m:
        err = next((ln.strip() for ln in out.splitlines() if "rror" in ln), "pas de résultat")
        return {"ok": False, "msg": f"ngspice : {err[:160]}"}
    val = float(m.group(1))
    ok = abs(val - expected) <= tol * abs(expected)
    return {"ok": ok, "value": val, "expected": expected, "label": label, "tol": tol,
            "msg": f"{label} : {val:.4g} (attendu {expected:.4g}, ±{int(tol * 100)} %)"}
