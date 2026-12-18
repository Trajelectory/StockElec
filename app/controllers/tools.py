"""Outils : calculateurs d'électronicien. Le calcul se fait côté client ; le
serveur rend les pages et fournit les valeurs du stock (résistances,
condensateurs…) pour que chaque résultat dise si tu peux câbler tout de suite."""
from flask import Blueprint, render_template, abort, jsonify, url_for

from app.database import get_db
from app.models import component as comp_model
from app.services import stock_search

bp = Blueprint("tools", __name__, url_prefix="/outils")

# (groupe, slug, icône, libellé, module JS, description, nouveau)
TOOLS = [
    ("Calculs", "loi-ohm", "Ω", "Loi d'Ohm", "ohm",
     "Deux grandeurs connues parmi U, I, R et P : les deux autres se calculent.", False),
    ("Calculs", "diviseur-tension", "⏚", "Diviseur de tension", "divider",
     "Donne la tension voulue : l'outil trouve le couple de résistances, en série E24 et dans ton stock.", False),
    ("Calculs", "led", "◉", "Résistance LED", "led",
     "Choisis la couleur : l'outil prend la tension typique et te dit quelle résistance prendre dans tes tiroirs.", False),
    ("Calculs", "filtre-rc", "∿", "Filtre RC", "rc",
     "Fréquence de coupure d'un passe-bas ou passe-haut, ou les couples R / C de ton stock pour une fréquence voulue.", True),
    ("Calculs", "regulateur", "⎓", "Régulateur ajustable", "regulator",
     "R1 et R2 pour un LM317, un AMS1117-ADJ ou un convertisseur, d'après la tension de référence du composant.", True),
    ("Lire un composant", "resistance-smd", "▭", "Code résistance SMD", "smd",
     "Tape ce qui est écrit sur la résistance : 103, 4702, 4R7, 01C…", False),
    ("Lire un composant", "condensateur", "⊣⊢", "Condensateurs", "capacitor",
     "Conversion pF / nF / µF et décodage des marquages (104, 4n7, 2A223J…).", False),
    ("PCB", "largeur-piste", "═", "Largeur de piste", "trace",
     "Largeur minimale pour un courant donné selon l'épaisseur de cuivre (IPC-2221), et la chute de tension sur la longueur.", True),
    ("Fiches", "fiche-memo", "≡", "Mémo de base", "memo",
     "Les formules, préfixes et réflexes qu'on devrait tous avoir en tête.", True),
    ("Fiches", "fiche-aop", "▷", "Amplificateur opérationnel", "aop",
     "Les montages à connaître, trois amplis courants comparés, et le couple de résistances pour ton gain.", True),
    ("Fiches", "fiche-ne555", "⌇", "NE555", "ne555",
     "Astable et monostable dans les deux sens, avec ce que tu as en stock, plus les pièges du 555.", True),
    ("Fiches", "fiche-transistors", "⊳", "Transistors en commutation", "transistors",
     "NPN ou MOSFET pour piloter une charge depuis un micro : résistance de base, dissipation, pièges.", True),
    ("Fiches", "fiche-alimentation", "⎍", "Alimentation", "alimentation",
     "Régulateurs linéaires, buck et boost : dissipation, rendement, brochages et pièges des classiques.", True),
    ("Fiches", "fiche-numerique", "⇄", "Bus et niveaux logiques", "numerique",
     "3,3 V contre 5 V, UART / I2C / SPI, et les résistances de tirage I2C calculées.", True),
    ("Fiches", "fiche-passifs", "⊓", "Composants passifs", "passifs",
     "Code couleur, séries E, diélectriques des céramiques et familles de diodes.", True),
    ("Fiches", "fiche-micros", "▦", "Microcontrôleurs", "micros",
     "ESP32 et CH32V003 : broches à éviter, montage minimal, programmation et pièges.", True),
    ("Fiches", "fiche-protections", "⛉", "Protections", "protections",
     "Inversion de polarité, surtensions, courts-circuits et décharges électrostatiques.", True),
    ("Fiches", "fiche-batterie", "▯", "Batterie Li-ion", "batterie",
     "Tensions à connaître, charge avec un TP4056, protection, et la résistance RPROG calculée.", True),
    ("Fiches", "fiche-moteurs", "⟲", "Moteurs et relais", "moteurs",
     "Relais, moteur à courant continu, servo, pas à pas : câblage, diode de roue libre, réglage du driver.", True),
    ("Fiches", "fiche-leds", "✺", "LEDs adressables", "leds",
     "WS2812B : câblage, alimentation, niveau 3,3 V contre 5 V, et le budget de courant de ta bande.", True),
    ("Fiches", "fiche-capteurs", "◔", "Capteurs simples", "capteurs",
     "Thermistance, potentiomètre, photorésistance, bouton : le pont diviseur et la lecture à l'ADC.", True),
    ("Fiches", "fiche-audio", "♫", "Audio", "audio",
     "Condensateur de liaison, polarisation en alimentation simple, niveaux, masses et ronflements.", True),
]
_NO_JS = {"memo", "micros", "protections"}         # fiches sans calcul : pas de module à charger
_BY_SLUG = {t[1]: t for t in TOOLS}
DEFAULT = "diviseur-tension"

# Unités servies par l'API stock.
_UNITS = {"ohm": "Ω", "farad": "F", "henry": "H"}


def _nav(current):
    groups = []
    for group, slug, ico, label, _js, _desc, new in TOOLS:
        if not groups or groups[-1]["name"] != group:
            groups.append({"name": group, "tools": []})
        groups[-1]["tools"].append({"slug": slug, "ico": ico, "label": label, "new": new, "on": slug == current})
    return groups


@bp.route("/")
def index():
    return tool(DEFAULT)


@bp.route("/<slug>")
def tool(slug):
    t = _BY_SLUG.get(slug)
    if not t:
        abort(404)
    _group, slug, _ico, label, js, desc, _new = t
    return render_template(f"tools/{js}.html", nav=_nav(slug), slug=slug, title=label, desc=desc,
                           js="" if js in _NO_JS else js)


@bp.route("/api/stock/<kind>")
def api_stock(kind):
    """Composants du stock dont la valeur principale est dans cette unité, triés par valeur."""
    unit = _UNITS.get(kind)
    if not unit:
        abort(404)
    rows = get_db().execute(
        "SELECT id, description, package, quantity, attributes FROM components WHERE quantity > 0").fetchall()
    found = []
    for r in rows:
        v = stock_search.component_value(r)
        if v and v[1] == unit and v[0] > 0:
            found.append((r, v[0]))
    locs = comp_model.locations_for([r["id"] for r, _ in found])
    out = []
    # À valeur égale : d'abord ce qui est rangé, puis la plus grosse quantité.
    for r, v in sorted(found, key=lambda x: (x[1], x[0]["id"] not in locs, -x[0]["quantity"])):
        loc = locs.get(r["id"])
        out.append({
            "id": r["id"], "v": v, "pkg": stock_search.norm_package(r["package"]) or "", "qty": r["quantity"],
            "desc": r["description"], "url": url_for("stock.detail", component_id=r["id"]),
            "loc": loc["label"] if loc else "",
            "loc_url": url_for("rangement.index", storage=loc["storage_id"], tray=loc["tray_code"],
                               hl=f"{loc['tray_code']}{loc['idx']}") if loc else url_for("stock.detail", component_id=r["id"]),
        })
    return jsonify(out)
