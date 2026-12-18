"""Associe une catégorie / description à une icône de app/static/img/categories.

Mapping par mots-clés, du plus spécifique au plus générique. Utilisé comme
filtre Jinja `cat_icon` sur une ligne de composant.
"""
import re

_RULES = [
    (r"microcontroll|cortex|\bmcu\b|avr 8-bit", "mcu"),
    (r"wi-fi|wifi|bluetooth|\bmodule\b", "module"),
    (r"display|tube|matrix|segment|character|lcd|oled", "display"),
    (r"\bled\b|light emitting", "led"),
    (r"mosfet", "mosfet"),
    (r"zener|diode|rectifier", "diode"),
    (r"bipolar|transistor", "transistor"),
    (r"crystal|resonator", "crystal"),
    (r"inductor", "inductor"),
    (r"ceramic cap|capacitor|tantalum|electrolytic", "capacitor"),
    (r"resistor", "resistor"),
    (r"socket|connector|header|terminal", "connector"),
    (r"switch", "switch"),
    (r"relay", "relay"),
    (r"sensor", "sensor"),
    (r"memory|flash|eeprom|sram", "memory"),
    (r"amplifier|op-?amp|gate|inverter|counter|divider|timer|oscillator|"
     r"logic|driver|decoder|latch|regulator", "ic"),
    (r"voltage|power|dc-dc|ldo", "power"),
    (r"fuse", "fuse"),
    (r"transformer", "transformer"),
    (r"antenna|\brf\b", "rf"),
    (r"vis|screw", "screw"),
    (r"ecrou|nut", "nut"),
    (r"rondelle|washer", "washer"),
    (r"battery|pile", "battery"),
    (r"crystal", "crystal"),
]


def category_icon(cat_path, description=""):
    blob = f"{cat_path or ''} {description or ''}".lower()
    for pattern, name in _RULES:
        if re.search(pattern, blob):
            return name
    return "misc"


def row_icon(row):
    """Filtre Jinja : prend une ligne (Row) et renvoie le nom d'icône."""
    cat = row["category_path"] if "category_path" in row.keys() else None
    return category_icon(cat, row["description"])
