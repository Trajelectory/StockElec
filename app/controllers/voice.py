"""Commande vocale : « StockElec, cherche les WS2812B » → réponse écrite (et lue par le navigateur) + LED.

POST /voix/ecouter   audio enregistré par le navigateur → transcription locale → réponse
POST /voix/texte     texte déjà transcrit (reconnaissance du navigateur) → réponse
GET  /voix/etat      faster-whisper installé ? modèle prêt ? (lance le chargement en arrière-plan)
"""
import os
import re
import tempfile
import time

from flask import Blueprint, jsonify, request, url_for

from app.controllers.leds import sync as led_sync
from app.database import get_db
from app.models import component as comp_model
from app.models import leds as led_model
from app.models import settings as settings_model
from app.services import stock_search
from app.services import voice
from app.services.led_engine import engine

bp = Blueprint("voice", __name__, url_prefix="/voix")
MAX_AUDIO = 4 * 1024 * 1024          # ~4 Mo : une phrase de 10 s en opus fait quelques dizaines de ko
_vocab = {"t": 0.0, "txt": ""}


def modele():
    nom = settings_model.get("voix_modele", voice.MODELE_DEFAUT)
    return nom if nom in voice.MODELES else voice.MODELE_DEFAUT


def _vocabulaire():
    """Références du stock, pour aider la transcription à écrire « WS2812B » plutôt que « double S 28 12 B »."""
    if time.time() - _vocab["t"] > 600:
        rows = get_db().execute(
            "SELECT DISTINCT mpn FROM components WHERE IFNULL(mpn, '') <> '' AND LENGTH(mpn) <= 20 "
            "ORDER BY quantity DESC LIMIT 60").fetchall()
        _vocab.update(t=time.time(), txt=", ".join(r["mpn"] for r in rows))
    return _vocab["txt"]


def _par_reference(texte):
    """« WS2812B » trouve aussi « WS-2812B » ou « WS2812B-B/W » : on compare les MPN et réf. LCSC sans ponctuation."""
    mots = [re.sub(r"[^0-9A-Za-z]", "", m).upper() for m in texte.split()]
    mots = [m for m in mots if len(m) >= 3]
    if not mots:
        return []
    col = "UPPER(REPLACE(REPLACE(REPLACE(REPLACE(IFNULL({c}, ''), '-', ''), ' ', ''), '/', ''), '.', ''))"
    cond = " AND ".join(f"({col.format(c='comp.mpn')} LIKE ? OR {col.format(c='comp.lcsc_part_number')} LIKE ?)" for _ in mots)
    args = [a for m in mots for a in (f"%{m}%", f"%{m}%")]
    ids = [r["id"] for r in get_db().execute(f"SELECT comp.id FROM components comp WHERE {cond} "
                                              "ORDER BY comp.quantity DESC LIMIT 12", args).fetchall()]
    return comp_model.search_page(ids=ids, sort="quantity", order="desc", per_page=12)[0] if ids else []


def _nom(c):
    """Nom à dire : le MPN s'il est parlant, sinon le début de la description (pas « C17408 »)."""
    mpn = (c["mpn"] or "").strip()
    if mpn and len(mpn) <= 20 and not re.fullmatch(r"C\d{3,}", mpn):
        return mpn
    desc = " ".join((c["description"] or "").split()[:5])
    return desc or mpn or c["lcsc_part_number"] or f"#{c['id']}"


def _pour_oreille(txt):
    """Ce que lit la synthèse vocale : symboles en mots, sans les tolérances illisibles à voix haute."""
    txt = re.sub(r"±\s*\d+(?:[.,]\d+)?\s*%", "", txt)
    for a, b in (("kΩ", " kilo-ohms"), ("MΩ", " méga-ohms"), ("Ω", " ohms"), ("µF", " microfarads"), ("nF", " nanofarads"),
                 ("pF", " picofarads"), ("mW", " milliwatts"), ("/", " ")):
        txt = txt.replace(a, b)
    txt = re.sub(r"(\d)k\b", r"\1 kilo", txt)
    txt = re.sub(r"(\d)R\b", r"\1 ohms", txt)
    return re.sub(r"\s{2,}", " ", txt)


def _ou(loc):
    """Pour l'oreille : « Alex, tiroir C, case 17 »."""
    tiroir = loc["tray_name"] or loc["tray_code"]
    return f"{loc['storage']}, tiroir {tiroir}, case {loc['idx']}"


def _liste(mots):
    return mots[0] if len(mots) == 1 else ", ".join(mots[:-1]) + " et " + mots[-1]


def repondre(texte):
    """Phrase → {"ok", "entendu", "compris", "dit", "resultats": [...], "leds"}."""
    intention = voice.comprendre(texte)
    base = {"ok": True, "entendu": texte, "compris": intention["requete"], "resultats": [], "leds": 0}
    if intention["action"] == "vide":
        return {**base, "ok": False, "dit": "Je n'ai pas compris ce qu'il faut chercher."}
    if intention["action"] == "eteindre":
        led_sync(); engine.all_off()
        return {**base, "dit": "J'éteins."}
    rows, requete = [], intention["requete"]
    for v in intention["variantes"]:                       # de la plus fidèle à la plus large
        rows, _ = comp_model.search_page(stock_search.parse(v), sort="quantity", order="desc", per_page=12)
        if rows:
            requete = v
            break
    if not rows:                                           # dernier recours : référence sans tirets ni espaces
        rows, requete = _par_reference(intention["variantes"][-1]), intention["variantes"][-1]
    base["compris"] = requete
    if not rows:
        return {**base, "ok": False, "dit": f"Je n'ai rien trouvé pour {requete}."}
    locs = comp_model.locations_for([r["id"] for r in rows])
    ranges = [r for r in rows if r["id"] in locs]
    base["resultats"] = [{"id": r["id"], "nom": _nom(r), "boitier": r["package"] or "", "qte": r["quantity"] or 0,
                          "ou": locs[r["id"]]["label"] if r["id"] in locs else "",
                          "url": url_for("stock.detail", component_id=r["id"])}
                         for r in rows]
    if not ranges:
        n = len(rows)
        return {**base, "dit": f"J'ai {n} référence{'s' if n > 1 else ''} pour {requete}, mais rien n'est rangé."}
    led_sync()
    cibles = [t for r in ranges for t in led_model.component_targets(r["id"])]
    res = led_model.resolve(cibles, couleurs=True)
    engine.locate(res, led_model.LOCATE_S)
    base["leds"] = sum(len(x["leds"]) for x in res)
    vides = [r for r in ranges if (r["quantity"] or 0) <= 0]
    if len(ranges) == 1:
        r = ranges[0]
        q = r["quantity"] or 0
        dit = f"{_nom(r)} : {_ou(locs[r['id']])}" + (f", il en reste {q}." if q > 0 else ".")
    else:
        groupes = {}                                       # même tiroir : « cases 42 et 44 » plutôt que de tout répéter
        for r in ranges[:6]:
            l = locs[r["id"]]
            groupes.setdefault((l["storage"], l["tray_name"] or l["tray_code"]), []).append(str(l["idx"]))
        lieux = [f"{m}, tiroir {t}, case{'s' if len(c) > 1 else ''} {_liste(sorted(c, key=int))}" for (m, t), c in list(groupes.items())[:3]]
        reste = len(ranges) - 6
        dit = f"{len(ranges)} emplacements pour {requete} : {'; '.join(lieux)}" + (f", et {reste} autres." if reste > 0 else ".")
    if vides:
        dit += " Attention, stock à zéro." if len(vides) == len(ranges) else f" Attention, {len(vides)} à zéro."
    dit += (" Je l'allume." if len(ranges) == 1 else " Je les allume.") if base["leds"] else ""
    return {**base, "dit": dit}


@bp.route("/etat")
def state():
    return jsonify(voice.etat(modele()))


def _reponse(r):
    r["parle"] = _pour_oreille(r.get("dit", ""))
    return jsonify(r)


@bp.route("/texte", methods=["POST"])
def from_text():
    texte = str((request.get_json(silent=True) or {}).get("texte") or "").strip()[:300]
    return _reponse(repondre(texte))


@bp.route("/ecouter", methods=["POST"])
def listen():
    f = request.files.get("audio")
    if not f:
        return jsonify({"ok": False, "dit": "Je n'ai rien reçu."}), 400
    data = f.read(MAX_AUDIO + 1)
    if len(data) > MAX_AUDIO:
        return jsonify({"ok": False, "dit": "Enregistrement trop long."}), 413
    fd, chemin = tempfile.mkstemp(suffix=".webm" if "webm" in (f.mimetype or "") else ".ogg")
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
        try:
            texte = voice.transcrire(chemin, modele(), _vocabulaire())
        except RuntimeError as e:
            return jsonify({"ok": False, "dit": str(e)}), 503
    finally:
        os.remove(chemin)
    if not texte:
        return jsonify({"ok": False, "entendu": "", "dit": f"L'enregistrement est arrivé ({len(data) // 1024} ko) mais la "
                        "transcription est vide : parle un peu plus près du micro, ou vérifie le micro choisi par Firefox."})
    return _reponse(repondre(texte))
