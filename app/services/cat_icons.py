"""Associe un nom de catégorie à une icône de composant (id du sprite)."""

# (mot-clé en minuscule -> suffixe d'icône). Ordre = priorité.
_RULES = [
    ("photoresistor", "cat-sensor"), ("photocoupler", "cat-led"), ("optocoupler", "cat-led"),
    ("resistor", "cat-resistor"), ("résistance", "cat-resistor"),
    ("potentiom", "cat-potentiometer"), ("trimmer", "cat-potentiometer"), ("rheostat", "cat-potentiometer"),
    ("capacitor", "cat-capacitor"), ("condensa", "cat-capacitor"),
    ("transformer", "cat-transformer"),
    ("inductor", "cat-inductor"), ("coil", "cat-inductor"), ("choke", "cat-inductor"), ("ferrite", "cat-inductor"), ("bead", "cat-inductor"),
    ("led", "cat-led"), ("optoelectron", "cat-led"), ("light emitting", "cat-led"), ("display", "cat-led"),
    ("diode", "cat-diode"), ("rectifier", "cat-diode"),
    ("transistor", "cat-transistor"), ("mosfet", "cat-transistor"), ("thyristor", "cat-transistor"),
    ("triac", "cat-transistor"), ("jfet", "cat-transistor"), ("igbt", "cat-transistor"), ("bjt", "cat-transistor"),
    ("connector", "cat-connector"), ("interconnect", "cat-connector"), ("header", "cat-connector"),
    ("socket", "cat-connector"), ("terminal", "cat-connector"), ("jack", "cat-connector"), ("usb", "cat-connector"),
    ("switch", "cat-switch"), ("relay", "cat-relay"),
    ("button", "cat-button"), ("tactile", "cat-button"), ("push", "cat-button"),
    ("crystal", "cat-crystal"), ("oscillator", "cat-crystal"), ("resonator", "cat-crystal"),
    ("sensor", "cat-sensor"), ("photo", "cat-sensor"), ("detect", "cat-sensor"), ("temperature", "cat-sensor"),
    ("battery", "cat-battery"), ("power", "cat-battery"), ("cell", "cat-battery"), ("supply", "cat-battery"),
    ("fuse", "cat-fuse"), ("protection", "cat-fuse"), ("varistor", "cat-fuse"), ("tvs", "cat-fuse"),
    ("antenna", "cat-antenna"), ("wireless", "cat-antenna"), ("rf ", "cat-antenna"),
    ("audio", "cat-speaker"), ("speaker", "cat-speaker"), ("buzzer", "cat-speaker"), ("sound", "cat-speaker"),
    # circuits intégrés (large)
    ("amplifier", "cat-ic"), ("op amp", "cat-ic"), ("amps", "cat-ic"), ("buffer", "cat-ic"), ("comparator", "cat-ic"), ("regulator", "cat-ic"), ("converter", "cat-ic"),
    ("logic", "cat-ic"), ("microcontroller", "cat-ic"), ("processor", "cat-ic"), ("memory", "cat-ic"),
    ("interface", "cat-ic"), ("driver", "cat-ic"), ("clock", "cat-ic"), ("timing", "cat-ic"),
    ("isolator", "cat-ic"), ("acquisition", "cat-ic"), ("signal", "cat-ic"), ("circuit", "cat-ic"),
    ("ic", "cat-ic"), ("embedded", "cat-ic"), ("controller", "cat-ic"),
]


def icon_for(name):
    n = (name or "").lower()
    for kw, icon in _RULES:
        if kw in n:
            return icon
    return "cat-component"
