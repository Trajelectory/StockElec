"""Recherche dans le stock, avec la notation des électroniciens.

Chaque mot de la recherche est classé :
  - valeur  : 10k, 4k7, 0R1, 100n, 2u2, 16MHz… comparée numériquement à la valeur
              du composant (attributs LCSC, sinon description) ;
  - boîtier : 0603, SOT-23, SOIC-8, QFN-20, THT… ;
  - texte   : tout le reste, cherché dans la description, les réfs et le fabricant.
Tous les mots doivent correspondre (ET).
"""
import json
import re
from dataclasses import dataclass, field

_PREFIX = {"p": 1e-12, "n": 1e-9, "u": 1e-6, "µ": 1e-6, "m": 1e-3, "": 1.0,
           "k": 1e3, "M": 1e6, "G": 1e9}
_UNIT = {"ω": "Ω", "ohm": "Ω", "ohms": "Ω", "r": "Ω", "f": "F", "h": "H", "hz": "Hz"}

_PACKAGE_RE = re.compile(
    r"^(0201|0402|0603|0805|1206|1210|1812|2010|2512|THT|SMA|SMB|SMC|"
    r"(SOT|SOD|SOIC|SOP|SSOP|TSSOP|MSOP|QFN|VQFN|WQFN|DFN|TDFN|LQFP|TQFP|DIP|TO)-?\d+[A-Z]?(-\d+)?)$", re.I)

# nombre, préfixe ou « R » décimal, 1-2 chiffres après le préfixe (4k7, 1n5), unité.
# Plus de 2 chiffres après une lettre = une référence (1N4148, 2N2222), pas une valeur.
_VALUE_RE = re.compile(r"^(\d+(?:[.,]\d+)?)([pnuµmkKMGR])?(\d{1,2})?(Ω|ohms?|r|f|h|hz)?$", re.I)

# Valeur dans un texte libre : « 10kΩ », « 100 nF », « 16MHz », « 4.7uH »
_VALUE_IN_TEXT = re.compile(r"(?<![\w.,])(\d+(?:[.,]\d+)?)\s?([pnuµmkMG])?(Ω|ohms?|F|H|Hz)(?![A-Za-z])")

_ATTR_UNIT = {"resistance": "Ω", "capacitance": "F", "inductance": "H", "frequency": "Hz"}


@dataclass
class Query:
    values: list = field(default_factory=list)    # [(nombre, unité ou None)]
    packages: list = field(default_factory=list)  # ["SOIC8", …] (sans tiret, majuscules)
    texts: list = field(default_factory=list)
    tokens: list = field(default_factory=list)    # pour l'affichage « Compris : »

    def __bool__(self):
        return bool(self.values or self.packages or self.texts)


def _prefix(char, unit):
    if not char:
        return ""
    if char in "mM" and unit == "Hz":   # « 16mhz » : personne ne veut des milli-hertz
        return "M"
    if char == "M":
        return "M"
    return {"K": "k", "U": "u", "N": "n", "P": "p", "G": "G"}.get(char, char)


def parse_value(token):
    """« 4k7 » → (4700.0, None) ; « 100nF » → (1e-7, 'F') ; « 1N4148 » → None."""
    m = _VALUE_RE.match(token.strip())
    if not m:
        return None
    num, pre, tail, unit = m.groups()
    if not pre and not unit:
        return None                      # « 100 » tout seul reste du texte
    unit = _UNIT.get((unit or "").lower())
    if pre in ("R", "r"):                # 4R7, 0R1 : le R marque la virgule
        pre, unit = "", "Ω"
    elif tail and not pre:
        return None
    if tail and "," not in num and "." not in num:
        num = f"{num}.{tail}"
    elif tail:
        return None
    return float(num.replace(",", ".")) * _PREFIX[_prefix(pre, unit)], unit


def format_value(num, unit=None):
    """(4700, 'Ω') → « 4,7 kΩ »."""
    if num == 0:
        return f"0 {unit or ''}".strip()
    for pre, mult in (("G", 1e9), ("M", 1e6), ("k", 1e3), ("", 1), ("m", 1e-3),
                      ("µ", 1e-6), ("n", 1e-9), ("p", 1e-12)):
        if abs(num) >= mult * 0.9999:
            break
    txt = f"{num / mult:.3g}".replace(".", ",")
    return f"{txt} {pre}{unit or ''}".strip()


def component_value(row):
    """Valeur principale d'un composant : (nombre, unité) ou None."""
    raw = row["attributes"] if "attributes" in row.keys() else None
    if raw:
        try:
            attrs = json.loads(raw)
        except (ValueError, TypeError):
            attrs = {}
        for key, val in (attrs.items() if isinstance(attrs, dict) else []):
            unit = _ATTR_UNIT.get(str(key).strip().lower())
            if unit and val:
                m = _VALUE_IN_TEXT.search(str(val).replace(" ", "")) or _VALUE_IN_TEXT.search(str(val))
                if m:
                    return _from_match(m)
    m = _VALUE_IN_TEXT.search(row["description"] or "")
    return _from_match(m) if m else None


def _from_match(m):
    num, pre, unit = m.groups()
    unit = _UNIT.get(unit.lower(), unit)
    return float(num.replace(",", ".")) * _PREFIX[_prefix(pre, unit)], unit


def value_label(row):
    v = component_value(row)
    return format_value(*v) if v else ""


def same_value(a, b):
    """a = valeur cherchée (nombre, unité|None), b = valeur du composant."""
    if a[1] and b[1] and a[1] != b[1]:
        return False
    return abs(a[0] - b[0]) <= 1e-6 * max(abs(a[0]), abs(b[0]), 1e-15)


def norm_package(s):
    return (s or "").upper().replace("-", "").replace(" ", "")


def parse(q):
    query = Query()
    for tok in (q or "").split():
        if _PACKAGE_RE.match(tok):
            query.packages.append(norm_package(tok))
            query.tokens.append({"kind": "Boîtier", "text": tok.upper()})
            continue
        val = parse_value(tok)
        if val:
            query.values.append(val)
            query.tokens.append({"kind": "Valeur", "text": format_value(*val)})
            continue
        query.texts.append(tok)
        query.tokens.append({"kind": "Texte", "text": tok})
    return query


def value_matches(row, wanted):
    """Le composant a-t-il la valeur cherchée ? Sans valeur reconnue, on se rabat
    sur le texte de la description (« Résistance 10K » sans unité)."""
    have = component_value(row)
    if have:
        return same_value(wanted, have)
    desc = (row["description"] or "").lower().replace(" ", "")
    return format_value(wanted[0]).replace(",", ".").replace(" ", "").lower() in desc
