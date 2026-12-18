"""Modèles de simulation (ngspice) pour les symboles KiCad du stock.

  GET  /kicad/sim               page : rapport sur tout le stock
  GET  /kicad/sim/<id>          détail JSON (paramètres, brochage, courbe, vérif ngspice)
  POST /kicad/sim/<id>          enregistre famille / valeurs manuelles / brochage / ignoré
  POST /kicad/sim/write         écrit les modèles {ids: [...], force: bool}
  POST /kicad/sim/remove        retire les champs Sim.* {ids: [...]}
  POST /kicad/sim/check         vérifie avec ngspice {ids: [...]}
  POST /kicad/sim/ngspice       règle le chemin de ngspice {path}
"""
import os

from flask import Blueprint, current_app, jsonify, render_template, request, abort

from app.models import settings as settings_model
from app.services import kicad
from app.services import spice_gen
from app.services import spice_stock

bp = Blueprint("sim", __name__, url_prefix="/kicad/sim")


def _ctx():
    return kicad.resolve_dir(current_app.config["INSTANCE_DIR"]), settings_model.get("kicad_prefix", "StockElec_").strip()


def _ngspice():
    return spice_gen.find_ngspice(settings_model.get("ngspice_path", ""))


def _items(ids=None):
    kdir, prefix = _ctx()
    return spice_stock.analyse_all(kdir, prefix, ids)


def _ids():
    data = request.get_json(silent=True) or {}
    return [int(i) for i in data.get("ids") or [] if str(i).isdigit()], data


def _light(it):
    keep = ("id", "lcsc", "mpn", "manufacturer", "package", "category", "family", "family_label", "reason",
            "status", "status_label", "status_tone", "missing", "roles_note", "written_at")
    out = {k: it[k] for k in keep}
    out["key_params"] = key_params(it)
    return out


def key_params(it):
    """Les 2-3 valeurs qui comptent, pour la colonne du tableau."""
    v = {r["key"]: r for r in it["params"]}
    picks = {"diode": ["vf", "if"], "schottky": ["vf", "if"], "led": ["vf", "if"], "zener": ["vz", "zzt"],
             "nmos": ["rds", "vgs_rds", "vth"], "pmos": ["rds", "vgs_rds", "vth"],
             "npn": ["hfe", "ic"], "pnp": ["hfe", "ic"], "npn2": ["hfe", "ic"], "pnp2": ["hfe", "ic"],
             "tvs": ["vbr", "vc"], "tvs_bi": ["vbr", "vc"], "diode_series": ["vf", "if"], "diode_cc": ["vf", "if"],
             "diode_ca": ["vf", "if"], "njfet": ["idss", "vp"], "pjfet": ["idss", "vp"], "res_bussed": ["r"],
             "ptc": ["r"], "fuse": ["r"], "crystal": ["f", "esr"], "resonator": ["f", "cl"]}.get(it["family"], [])
    out = []
    for k in picks:
        r = v.get(k)
        if r and r["value"] is not None:
            out.append({"label": r["label"].split(" (")[0], "text": fmt(r["value"], r["unit"]), "source": r["source"]})
    return out


def fmt(val, unit):
    if val is None:
        return "—"
    if not unit:
        return f"{val:.3g}"
    a = abs(val)
    for mult, pre in ((1e9, "G"), (1e6, "M"), (1e3, "k"), (1, ""), (1e-3, "m"), (1e-6, "µ"), (1e-9, "n"), (1e-12, "p")):
        if a >= mult * 0.9999 or mult == 1e-12:
            return f"{val / mult:.3g} {pre}{unit}".replace(".", ",")
    return f"{val:.3g} {unit}"


@bp.route("")
def index():
    items = _items()
    ng = _ngspice()
    return render_template("sim/index.html", items=items, counts=spice_stock.summary(items),
                           statuses=spice_stock.STATUS, key_params=key_params, ngspice=ng,
                           ngspice_setting=settings_model.get("ngspice_path", ""),
                           families={k: v["label"] for k, v in spice_gen.FAMILIES.items()})


@bp.route("/<int:cid>")
def detail(cid):
    items = _items([cid])
    if not items:
        abort(404)
    d = spice_stock.detail(items[0], _ngspice())
    d["row"] = _light(items[0])
    return jsonify(d)


@bp.route("/<int:cid>", methods=["POST"])
def save(cid):
    spice_stock.save_settings(cid, request.get_json(silent=True) or {})
    return detail(cid)


@bp.route("/write", methods=["POST"])
def write():
    ids, data = _ids()
    if not ids:
        return jsonify({"ok": False, "msg": "Aucun composant sélectionné."}), 400
    kdir, _ = _ctx()
    rep = spice_stock.write(_items(ids), _ngspice(), current_app.config["INSTANCE_DIR"], kdir, force=bool(data.get("force")))
    rows = {it["id"]: _light(it) for it in _items(ids)}
    return jsonify({"ok": True, "report": rep, "rows": rows})


@bp.route("/remove", methods=["POST"])
def remove():
    ids, _ = _ids()
    kdir, _ = _ctx()
    done = spice_stock.remove(_items(ids), current_app.config["INSTANCE_DIR"], kdir)
    return jsonify({"ok": True, "done": done, "rows": {it["id"]: _light(it) for it in _items(ids)}})


@bp.route("/check", methods=["POST"])
def check():
    ids, _ = _ids()
    ng = _ngspice()
    if not ng:
        return jsonify({"ok": False, "msg": "ngspice introuvable."}), 400
    out = {}
    for it in _items(ids):
        if it["subckt"]:
            out[it["id"]] = spice_stock.run_check(it, ng)
    return jsonify({"ok": True, "results": out})


@bp.route("/ngspice", methods=["POST"])
def set_ngspice():
    path = str((request.get_json(silent=True) or {}).get("path") or "").strip().strip('"')
    if path and not os.path.isfile(path):
        return jsonify({"ok": False, "msg": "Fichier introuvable."})
    settings_model.set("ngspice_path", path)
    found = _ngspice()
    return jsonify({"ok": True, "path": found, "msg": f"ngspice : {found}" if found else "ngspice introuvable."})
