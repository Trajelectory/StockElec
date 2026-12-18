"""Assemblage guidé d'un projet, en quatre étapes :
  1. Kit       : sortir les pièces tiroir par tiroir (avec une marge sur les petits boîtiers)
  2. Souder    : une référence à la fois, la carte et une loupe sous les yeux
  3. Contrôler : courts-circuits, sens des pièces, pas fins, premier allumage
  4. Clore     : décompter le stock, ou garder l'assemblage « à finir »
"""
from flask import Blueprint, abort, flash, jsonify, redirect, render_template, request, url_for

from app.models import assembly as asm_model
from app.models import leds as led_model
from app.models import project as proj_model
from app.models import storage as storage_model
from app.services import assembly_close, assembly_plan

bp = Blueprint("assembly", __name__, url_prefix="/projects/<int:project_id>/assemblage")


def _project(project_id):
    p = proj_model.get(project_id)
    if p is None:
        abort(404)
    return p


def _session(project_id, boards=None, new=False):
    """Session en cours (reprise), ou une nouvelle."""
    p = _project(project_id)
    sess = asm_model.active(project_id)
    if sess is None or new:
        return asm_model.start(project_id, boards or p["boards_planned"] or 1, p["revision"])
    if boards and boards != sess["boards"]:
        asm_model.save(sess["id"], {"boards": boards})
        sess = asm_model.get(sess["id"])
    return sess


def _upgrade_legacy(sess, lines):
    """Sessions d'avant le suivi par référence : une ligne « soudée » l'est sur toutes les cartes."""
    prog = sess["progress"]
    if prog["done"] or not sess["soldered"]:
        return
    boards = [str(b) for b in range(1, sess["boards"] + 1)]
    by_id = {x["id"]: x for x in lines}
    prog["done"] = {str(i): {b: by_id[i]["refs"] for b in boards} for i in sess["soldered"] if i in by_id and by_id[i]["refs"]}


def _led_front(trays):
    """Vue de face des meubles équipés de LED qui contiennent des pièces du kit."""
    if not led_model.enabled():
        return []
    sids = {t["storage_id"] for t in storage_model.all_trays() if t["id"] in trays}
    return [{"name": st["name"], "trays": [
                {"id": t["id"], "name": t["name"], "label": f"{st['prefix']}-{t['code']}" if st["prefix"] else t["code"]}
                for t in storage_model.trays(st["id"])]}
            for st in storage_model.storages() if st["id"] in sids and st["led_ip"]]


@bp.route("/")
def page(project_id):
    p = _project(project_id)
    sess = _session(project_id, request.args.get("boards", type=int), bool(request.args.get("new")))
    board, bfile = assembly_plan.load_board(project_id)
    lines = assembly_plan.lines(project_id, board)
    _upgrade_legacy(sess, lines)
    trays = {}
    for ln in lines:
        if ln["tray_id"] and ln["tray_id"] not in trays:
            trays[ln["tray_id"]] = storage_model.tray_grid(ln["tray_id"])
    data = {
        "sess": sess, "lines": lines, "trays": trays,
        "stages": assembly_plan.STAGES,
        "board": {"has": board is not None, "kind": board["kind"] if board else None,
                  "name": bfile["filename"] if bfile else ""},
        "rails": assembly_plan.rails(board),
        "history": assembly_plan.history(project_id),
        "margins": assembly_plan.load_margins(),
        "pkg_notes": assembly_plan.load_package_notes(),
    }
    return render_template("projects/assembly.html", p=p, data=data, led_on=led_model.enabled(),
                           led_front=_led_front(trays))


@bp.route("/board.json")
def board_json(project_id):
    board, _ = assembly_plan.load_board(project_id)
    return jsonify({"ok": True, "board": board} if board else {"ok": False})


@bp.route("/state", methods=["POST"])
def state(project_id):
    """Avancement envoyé par la page à chaque geste."""
    sess = asm_model.active(project_id)
    if not sess:
        return jsonify({"ok": False, "error": "Aucun assemblage en cours."}), 404
    asm_model.save(sess["id"], request.get_json(silent=True) or {})
    return jsonify({"ok": True})


@bp.route("/reglages", methods=["POST"])
def settings(project_id):
    """Réglages de l'atelier, communs à tous les projets : marges de perte, notes par boîtier."""
    _project(project_id)
    d = request.get_json(silent=True) or {}
    out = {"ok": True}
    if "margins" in d:
        out["margins"] = assembly_plan.save_margins(d["margins"])
    if "pkg_note" in d:
        note = d["pkg_note"] or {}
        out["pkg_notes"] = assembly_plan.save_package_note(note.get("key"), note.get("text"))
    return jsonify(out)


@bp.route("/finish", methods=["POST"])
def finish(project_id):
    p = _project(project_id)
    sess = asm_model.active(project_id)
    if not sess:
        return jsonify({"ok": False, "error": "Aucun assemblage en cours."}), 404
    d = request.get_json(silent=True) or {}
    tally = {int(k): max(0, int(v or 0)) for k, v in (d.get("tally") or {}).items() if str(k).isdigit()}
    msg = assembly_close.close(p, sess, tally, (d.get("note") or "").strip(), bool(d.get("keep_open")))
    flash(msg, "success")
    return jsonify({"ok": True, "redirect": url_for("projects.detail", project_id=project_id)})


@bp.route("/abandon", methods=["POST"])
def abandon(project_id):
    sess = asm_model.active(project_id)
    if sess:
        asm_model.delete(sess["id"])
    flash("Assemblage abandonné : le stock n'a pas été touché.", "success")
    return redirect(url_for("projects.detail", project_id=project_id))
