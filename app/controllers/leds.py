"""Rangement lumineux : « Montrer », préparation de kit, plan de câblage d'un meuble."""
from datetime import datetime

from flask import Blueprint, jsonify, request, render_template, abort

from app.models import leds as led_model
from app.services.led_engine import engine

bp = Blueprint("leds", __name__, url_prefix="/leds")


def sync():
    """Passe les meubles équipés (IP + nombre de LED, recalculé) au moteur. Sans effet s'il n'y a rien de neuf."""
    engine.configure(led_model.strips(), led_model.config())


def _body():
    return request.get_json(silent=True) or {}


def _int(v, default=None):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


def _targets(raw):
    out = []
    for item in raw or []:
        if isinstance(item, (list, tuple)) and len(item) == 2 and _int(item[0]) is not None:
            out.append((_int(item[0]), _int(item[1])))
    return out


@bp.route("/etat")
def state():
    """Ce qui est allumé (pour la simulation à l'écran) et l'état de chaque ESP32."""
    sync()
    snap = engine.snapshot()
    snap["enabled"] = bool(snap["strips"])
    resp = jsonify(snap)
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.route("/montrer", methods=["POST"])
def locate():
    """Allume l'emplacement d'un composant (component_id) ou une case précise (tray_id, idx)."""
    sync()
    d = _body()
    if d.get("off"):                                       # Rangement : recherche effacée, mode fini
        engine.locate([], 0)
        return jsonify({"ok": True, "leds": 0, "msg": ""})
    if d.get("component_id"):
        targets = led_model.component_targets(_int(d["component_id"]))
    elif d.get("targets") is not None:                     # plusieurs cases (recherche en direct, stocks bas, case proposée)
        targets = _targets(d.get("targets"))[:400]
    else:
        targets = _targets([[d.get("tray_id"), d.get("idx")]])
    if not targets:
        engine.locate([], 0)
        return jsonify({"ok": False, "msg": "Ce composant n'est rangé nulle part."})
    color = d.get("color") if isinstance(d.get("color"), str) and d.get("color", "").startswith("#") else None
    res = led_model.resolve(targets, couleurs=not color)   # chaque bac dans la couleur de sa catégorie
    if color:
        for r in res:
            if r["c"] is not None:
                r["color"] = color
    engine.locate(res, max(1, min(600, _int(d.get("seconds"), led_model.LOCATE_S))))
    n = sum(len(r["leds"]) for r in res)
    return jsonify({"ok": True, "leds": n,
                    "msg": f"Allumé pour {led_model.LOCATE_S} s." if n else "Ce meuble n'a pas de LED (pas d'IP d'ESP32)."})


@bp.route("/kit", methods=["POST"])
def kit():
    """Préparation de kit : now = cases du prochain tiroir (clignotent), todo = les suivantes (atténuées)."""
    sync()
    d = _body()
    now, todo = _targets(d.get("now")), _targets(d.get("todo"))
    # chaque bac dans la couleur de sa catégorie (comme « Montrer ») : ceux du prochain tiroir clignotent,
    # les suivants restent fixes et atténués ; la façade du tiroir à ouvrir clignote en blanc
    engine.kit(led_model.resolve(now, couleurs=True),
               led_model.resolve(todo, front=False, couleurs=True) if todo else [])
    return jsonify({"ok": True})


@bp.route("/eteindre", methods=["POST"])
def all_off():
    sync()
    engine.all_off()
    return jsonify({"ok": True})


@bp.route("/meuble/<storage_id>/plan")
def plan(storage_id):
    """Plan de câblage : n° de chaque LED, et ce qu'il faut régler dans WLED."""
    lay = led_model.layout(storage_id)
    if not lay:
        return jsonify({"ok": False}), 404
    return jsonify({"ok": True, **lay})


@bp.route("/meuble/<storage_id>/inverser", methods=["POST"])
def reverse(storage_id):
    """Bande des façades branchée par l'autre bout."""
    led_model.set_reverse_front(storage_id)
    sync()
    return jsonify({"ok": True, **led_model.layout(storage_id)})


@bp.route("/tiroir/<int:tray_id>/arrivee", methods=["POST"])
def entry_side(tray_id):
    """Côté d'arrivée du câble dans un tiroir : entree = gauche | droite."""
    sid = led_model.set_entree(tray_id, _body().get("entree"))
    if sid is None:
        return jsonify({"ok": False}), 400
    sync()
    return jsonify({"ok": True, **led_model.layout(sid)})


@bp.route("/tiroir/<int:tray_id>/atelier", methods=["POST"])
def from_atelier(tray_id):
    """Applique le fichier tiroir_<nom>.json de l'Atelier Gridfinity (taille + arrivée du câble)."""
    sid, err = led_model.appliquer_atelier(tray_id, _body())
    if err:
        return jsonify({"ok": False, "msg": err}), 400
    sync()
    return jsonify({"ok": True, **led_model.layout(sid)})


CHASE_SPEED = 6          # LED par seconde : assez lent pour suivre la comète des yeux et vérifier l'ordre
CHASE_FAST = 12          # pour tout un grand meuble, sinon ça dure des minutes
CHASE_LONG = 40          # au-delà de ~40 s on accélère


@bp.route("/meuble/<storage_id>/defiler", methods=["POST"])
def chase(storage_id):
    """Une petite lumière parcourt les LED une par une, dans l'ordre des numéros.
    Avec `tray_id` : seulement la façade puis les cases de ce tiroir (le tiroir affiché)."""
    sync()
    lay = led_model.layout(storage_id)
    if not lay or not lay["ip"]:
        return jsonify({"ok": False, "msg": "Ce meuble n'a pas d'adresse d'ESP32."}), 404
    tid = _int(_body().get("tray_id"))
    tray = next((t for t in lay["trays"] if t["id"] == tid), None)
    if tray:
        leds = list(tray["fronts"]) + list(range(lay["F"] + tray["c_from"], lay["F"] + tray["c_from"] + tray["c_n"]))
        what = f"façade puis cases de {tray['label']}"
    else:
        leds = list(range(lay["total"]))
        what = "façades puis toutes les cases"
    if not leds:
        return jsonify({"ok": False, "msg": "Aucune LED à faire défiler."}), 400
    speed = CHASE_SPEED if len(leds) / CHASE_SPEED <= CHASE_LONG else min(CHASE_FAST, len(leds) / CHASE_LONG)
    secs = engine.chase(storage_id, 0, speed=speed, leds=leds)
    return jsonify({"ok": True, "seconds": round(secs), "leds": len(leds),
                    "msg": f"{len(leds)} LED ({what}), environ {max(1, round(secs))} s."})


@bp.route("/detecter", methods=["POST"])
def probe():
    """Vérifie qu'un ESP32 WLED répond à cette adresse (panneau « Gérer les meubles »)."""
    host = str(_body().get("host") or "").strip().removeprefix("http://").removeprefix("https://").rstrip("/")
    if not host:
        return jsonify({"ok": False, "msg": ""})
    ok, val, ver = engine.probe(host)
    if not ok:
        return jsonify({"ok": False, "msg": "ne répond pas"})
    return jsonify({"ok": True, "count": val, "msg": f"WLED {ver} · {val} LED réglées"})


# ───────── Fiche de câblage imprimable ─────────
VERIF_S = 120


@bp.route("/meuble/<storage_id>/cablage")
def cablage(storage_id):
    """Fiche de câblage d'un meuble : vue d'ensemble + une page par tiroir, à imprimer pendant le montage."""
    data = led_model.cablage(storage_id)
    if not data:
        abort(404)
    return render_template("rangement/cablage.html", c=data, now_txt=datetime.now().strftime("%d/%m/%Y"))


@bp.route("/meuble/<storage_id>/cablage/reglages", methods=["POST"])
def cablage_reglages(storage_id):
    if not led_model.cablage(storage_id):
        return jsonify({"ok": False}), 404
    led_model.set_cablage(storage_id, _body())
    sync()
    return jsonify({"ok": True})


@bp.route("/meuble/<storage_id>/verifier", methods=["POST"])
def verifier(storage_id):
    """Mode vérification : 1re LED de chaque barrette en rouge, dernière en vert (tout le meuble ou un tiroir)."""
    sync()
    targets = led_model.verif_targets(storage_id, _int(_body().get("tray_id")))
    if not targets:
        return jsonify({"ok": False, "msg": "Rien à allumer."}), 404
    engine.show("verif", targets, VERIF_S)
    lay = led_model.layout(storage_id)
    return jsonify({"ok": True, "msg": f"Allumé pour {VERIF_S // 60} min." if lay and lay["ip"]
                    else "Ce meuble n'a pas d'IP d'ESP32 : rien n'est envoyé aux LED."})
