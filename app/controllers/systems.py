"""Projets multi-cartes : page du système (cartes, nomenclature additionnée, liaisons, journal) et actions.

Une carte reste un projet normal (/projects/<id>) ; le système est un projet de kind « system »
dont la page est rendue ici (projects.detail y renvoie).
"""
import csv
import io

from flask import Blueprint, render_template, request, jsonify, redirect, url_for, flash, abort, Response

from app.models import project as proj_model
from app.models import settings as settings_model
from app.models import system as sys_model
from app.services import board_links as bl
from app.services import kicad_netlist

bp = Blueprint("systems", __name__, url_prefix="/projects/systemes")

STATUS_COLORS = {"idea": "#8a93a3", "wip": "#7fb0e8", "ordered": "#a5a9f7", "assembled": "#f0a6fb",
                 "testing": "#ebbb6f", "validated": "#46c08a", "failed": "#e8776c", "archived": "#646d7c"}


def _cli():
    return kicad_netlist.find_cli(settings_model.get("kicad_cli_path", ""))


def _system(sid):
    s = proj_model.get(sid)
    if not sys_model.is_system(s):
        abort(404)
    return s


def _body():
    return request.get_json(silent=True) or {}


def _int(v, default=None):
    try:
        return int(v)
    except (TypeError, ValueError):
        return default


# ───────── Contrôle d'une liaison ─────────
def check_link(row, wait=90):
    """Compare les deux connecteurs d'une liaison. {state, text, …, rows} ; enregistre le résultat
    et la compatibilité des révisions actuelles."""
    cli = _cli()
    if not cli:
        return {"state": "err", "text": "kicad-cli introuvable : contrôle impossible (chemin réglable dans le copilote)."}
    out = {}
    for side in ("a", "b"):
        sch = row[f"{side}_sch"]
        if not sch:
            return {"state": "err", "text": f"« {row[side + '_name']} » n'est lié à aucun schéma KiCad."}
        nets, st = bl.nets(sch, cli, wait)
        if nets is None:
            txt = "export de la netlist en cours…" if st == "running" else f"netlist illisible ({st.split(':', 1)[-1]})"
            return {"state": "running" if st == "running" else "err", "text": f"{row[side + '_name']} : {txt}"}
        conns = bl.connectors(nets)
        ref = row[f"{side}_ref"]
        if ref not in conns:
            return {"state": "err", "text": f"{ref} introuvable dans le schéma de « {row[side + '_name']} ».",
                    "available": sorted(conns)}
        out[side] = conns[ref]
    res = bl.compare(out["a"], out["b"], bool(row["mirror"]), sys_model.confirmed(row))
    sys_model.save_check(row["id"], res["state"], res["text"])
    # Compatibilité des révisions actuelles des deux cartes : la pire de toutes leurs liaisons
    pair = [l for l in sys_model.links_of(row["system_id"])
            if {l["a_project"], l["b_project"]} == {row["a_project"], row["b_project"]}]
    worst = next((l for l in pair if l["last_state"] == "bad"), None)
    if worst:
        sys_model.set_compat(row["system_id"], row["a_project"], row["a_rev"] or "", row["b_project"], row["b_rev"] or "",
                             "bad", f"{worst['a_ref']}↔{worst['b_ref']} : {worst['last_text']}")
    elif pair and all(l["last_state"] == "ok" for l in pair):
        sys_model.set_compat(row["system_id"], row["a_project"], row["a_rev"] or "", row["b_project"], row["b_rev"] or "",
                             "ok", "liaisons conformes")
    return res


# ───────── Page du système ─────────
def render_system(s):
    sid = s["id"]
    bs = sys_model.boards(sid)
    m = sys_model.metrics(sid)
    links = sys_model.links_of(sid)
    good, bad = sys_model.tested_with(sid, bs)
    n = max(1, request.args.get("n", type=int) or 1)
    exclude = {_int(x) for x in request.args.getlist("x")}
    lines = sys_model.bom(sid, n, exclude)
    cost_n = sum(l["price"] * l["need"] for l in lines if l["cid"])
    short_cost = sum(l["price"] * l["short"] for l in lines if l["cid"])
    covers = {b["id"]: proj_model.cover(b["id"]) is not None for b in bs}
    main = next((b for b in bs if b["board_role"] == "main"), bs[0] if bs else None)
    # Matrice des révisions : lignes = révisions de la carte principale, colonnes = autres cartes
    matrix = None
    if main:
        cmp = sys_model.compat(sid)
        revs = [main["revision"] or ""]
        for r in cmp:
            for p, rv in ((r["a_project"], r["a_rev"]), (r["b_project"], r["b_rev"])):
                if p == main["id"] and rv not in revs:
                    revs.append(rv)
        cells = {}
        for r in cmp:
            if main["id"] not in (r["a_project"], r["b_project"]):
                continue
            mrev, other, orev = ((r["a_rev"], r["b_project"], r["b_rev"]) if r["a_project"] == main["id"]
                                 else (r["b_rev"], r["a_project"], r["a_rev"]))
            cells.setdefault((mrev, other), []).append({"rev": orev, "state": r["state"], "note": r["note"]})
        matrix = {"revs": revs, "cols": [b for b in bs if b["id"] != main["id"]], "cells": cells}
    others = [p for p in proj_model.list_all() if not p["parent_id"] and (p["kind"] or "board") != "system"]
    diagram = {"boards": [{"id": b["id"], "name": b["name"], "rev": b["revision"] or "", "status": b["status"],
                           "role": b["board_role"] or "ext", "qty": b["board_qty"] or 1,
                           "url": url_for("projects.detail", project_id=b["id"])} for b in bs],
               "links": [{"id": l["id"], "a": l["a_project"], "b": l["b_project"], "a_ref": l["a_ref"], "b_ref": l["b_ref"],
                          "state": l["last_state"] or "", "mirror": l["mirror"]} for l in links],
               "colors": STATUS_COLORS, "names": dict(proj_model.STATUSES)}
    return render_template("projects/system.html", s=s, boards=bs, m=m, links=links, lines=lines, n=n, exclude=exclude,
                           cost_n=round(cost_n, 2), short_cost=round(short_cost, 2), covers=covers, good=good, bad=bad,
                           main=main, matrix=matrix, others=others, roles=sys_model.ROLES, role_names=sys_model.ROLE_NAMES,
                           colors=STATUS_COLORS, status_names=dict(proj_model.STATUSES), events=proj_model.events(sid),
                           diagram=diagram, cli=bool(_cli()), tab=request.args.get("tab", "cartes"))


@bp.route("/new", methods=["POST"])
def new():
    name = (request.form.get("name") or "").strip() or "Nouveau projet multi-cartes"
    sid = sys_model.create(name, request.form.get("description", ""))
    pid = _int(request.form.get("project_id"))
    if pid and proj_model.get(pid):
        sys_model.add_board(sid, pid, "main", 1)
    return redirect(url_for("projects.detail", project_id=sid))


@bp.route("/<int:sid>/edit", methods=["POST"])
def edit(sid):
    s = _system(sid)
    data = dict(s)
    data.update({"name": request.form.get("name") or s["name"], "description": request.form.get("description", s["description"])})
    proj_model.update(sid, data)
    return redirect(url_for("projects.detail", project_id=sid))


@bp.route("/<int:sid>/delete", methods=["POST"])
def delete(sid):
    _system(sid)
    sys_model.dissolve(sid)
    flash("Projet multi-cartes supprimé : ses cartes sont redevenues des projets indépendants.", "success")
    return redirect(url_for("projects.index"))


# ── Cartes ──
@bp.route("/<int:sid>/boards/add", methods=["POST"])
def add_board(sid):
    s = _system(sid)
    pid = _int(request.form.get("project_id"))
    if not pid:
        name = (request.form.get("new_name") or "").strip()
        if not name:
            flash("Choisis une carte ou donne un nom.", "warning")
            return redirect(url_for("projects.detail", project_id=sid))
        pid = proj_model.create({"name": name, "status": "idea"})
        proj_model.log(pid, "create", f"Carte créée dans « {s['name']} »")
    sys_model.add_board(sid, pid, request.form.get("role", "ext"), _int(request.form.get("qty"), 1))
    proj_model.log(sid, "create", f"Carte ajoutée : {proj_model.get(pid)['name']}")
    return redirect(url_for("projects.detail", project_id=sid))


@bp.route("/<int:sid>/boards/<int:pid>", methods=["POST"])
def update_board(sid, pid):
    _system(sid)
    d = _body()
    sys_model.set_board(pid, d.get("role"), _int(d.get("qty")), _int(d.get("pos")))
    return jsonify({"ok": True})


@bp.route("/<int:sid>/boards/<int:pid>/remove", methods=["POST"])
def remove_board(sid, pid):
    _system(sid)
    p = proj_model.get(pid)
    sys_model.remove_board(sid, pid)
    if p:
        proj_model.log(sid, "create", f"Carte retirée : {p['name']} (redevient un projet indépendant)")
    return redirect(url_for("projects.detail", project_id=sid))


# ── Fabrication, réservation, exports ──
@bp.route("/<int:sid>/build", methods=["POST"])
def build(sid):
    _system(sid)
    n = max(1, request.form.get("n", type=int) or 1)
    ids = {_int(x) for x in request.form.getlist("boards")}
    ok, msg = sys_model.consume(sid, n, ids)
    flash(msg, "success" if ok else "warning")
    return redirect(url_for("projects.detail", project_id=sid))


@bp.route("/<int:sid>/reserve", methods=["POST"])
def reserve(sid):
    _system(sid)
    n = max(1, request.form.get("n", type=int) or 1)
    on = request.form.get("on") == "1"
    sys_model.reserve(sid, on, n)
    flash(f"Stock réservé pour {n} système{'s' if n > 1 else ''}." if on else "Réservation levée.", "success")
    return redirect(url_for("projects.detail", project_id=sid, tab="bom", n=n))


def _csv(rows, header, name):
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(header)
    for r in rows:
        w.writerow(r)
    return Response(buf.getvalue(), mimetype="text/csv", headers={"Content-Disposition": f"attachment; filename={name}"})


@bp.route("/<int:sid>/bom.csv")
def bom_csv(sid):
    s = _system(sid)
    n = max(1, request.args.get("n", type=int) or 1)
    exclude = {_int(x) for x in request.args.getlist("x")}
    lines = sys_model.bom(sid, n, exclude)
    rows = [[l["name"], l["lcsc"], l["mpn"], " + ".join(f"{u['board']} ×{u['qty']}" for u in l["uses"]),
             l["per"], l["need"], "" if l["stock"] is None else l["stock"], l["short"]] for l in lines]
    return _csv(rows, ["Composant", "LCSC", "MPN", "Cartes", "Par système", f"Besoin x{n}", "Stock", "Manque"],
                f"BOM_{''.join(c if c.isalnum() else '_' for c in s['name'])}_x{n}.csv")


@bp.route("/<int:sid>/manques.csv")
def shortage_csv(sid):
    """Panier LCSC des manques (format de l'outil BOM de LCSC)."""
    _system(sid)
    n = max(1, request.args.get("n", type=int) or 1)
    exclude = {_int(x) for x in request.args.getlist("x")}
    rows = [[l["lcsc"], l["short"], l["mpn"], l["name"]] for l in sys_model.bom(sid, n, exclude) if l["short"] > 0]
    return _csv(rows, ["LCSC Part Number", "Quantity", "MPN", "Description"], f"manques_systeme_{sid}_x{n}.csv")


# ── Liaisons ──
@bp.route("/<int:sid>/connectors/<int:pid>")
def connectors(sid, pid):
    """Connecteurs d'une carte (pour déclarer une liaison) : [{ref, count}]."""
    _system(sid)
    p = proj_model.get(pid)
    if not p or not p["kicad_sch"]:
        return jsonify({"ok": False, "error": "Cette carte n'est liée à aucun schéma KiCad.", "items": []})
    cli = _cli()
    if not cli:
        return jsonify({"ok": False, "error": "kicad-cli introuvable.", "items": []})
    nets, st = bl.nets(p["kicad_sch"], cli, 60)
    if nets is None:
        return jsonify({"ok": False, "error": "Netlist indisponible : " + st, "items": []})
    conns = bl.connectors(nets)
    return jsonify({"ok": True, "items": [{"ref": r, "count": c["count"]} for r, c in
                                          sorted(conns.items(), key=lambda kv: (kv[0].rstrip("0123456789"), int("".join(ch for ch in kv[0] if ch.isdigit()) or 0)))]})


@bp.route("/<int:sid>/links/add", methods=["POST"])
def add_link(sid):
    _system(sid)
    d = _body()
    a, b = _int(d.get("a")), _int(d.get("b"))
    ids = {x["id"] for x in sys_model.boards(sid)}
    if a not in ids or b not in ids or not d.get("a_ref") or not d.get("b_ref"):
        return jsonify({"ok": False, "error": "Choisis deux cartes du système et leurs connecteurs."})
    lid = sys_model.add_link(sid, a, d["a_ref"], b, d["b_ref"], bool(d.get("mirror")))
    res = check_link(sys_model.link(lid))
    return jsonify({"ok": True, "id": lid, "state": res["state"], "text": res["text"]})


@bp.route("/<int:sid>/links/<int:lid>", methods=["POST"])
def update_link(sid, lid):
    _system(sid)
    d = _body()
    sys_model.update_link(lid, d.get("mirror") if "mirror" in d else None, d.get("confirm"))
    return jsonify({"ok": True})


@bp.route("/<int:sid>/links/<int:lid>/delete", methods=["POST"])
def delete_link(sid, lid):
    _system(sid)
    sys_model.delete_link(lid)
    return jsonify({"ok": True})


@bp.route("/<int:sid>/links/<int:lid>/check")
def link_check(sid, lid):
    _system(sid)
    row = sys_model.link(lid)
    if not row or row["system_id"] != sid:
        return jsonify({"state": "err", "text": "Liaison introuvable."}), 404
    res = check_link(row, wait=_int(request.args.get("wait"), 90))
    return jsonify({**res, "a_name": row["a_name"], "b_name": row["b_name"], "a_ref": row["a_ref"], "b_ref": row["b_ref"],
                    "a_rev": row["a_rev"] or "", "b_rev": row["b_rev"] or "", "mirror": bool(row["mirror"]),
                    "confirmed": sys_model.confirmed(row)})


@bp.route("/<int:sid>/links/suggest")
def suggest_links(sid):
    """Liaisons probables entre les cartes du système (pour les déclarer en un clic)."""
    _system(sid)
    cli = _cli()
    if not cli:
        return jsonify({"ok": False, "error": "kicad-cli introuvable.", "items": []})
    bs = [b for b in sys_model.boards(sid) if b["kicad_sch"]]
    conns = {}
    for b in bs:
        nets, _ = bl.nets(b["kicad_sch"], cli, 60)
        if nets:
            conns[b["id"]] = bl.connectors(nets)
    have = {(l["a_project"], l["a_ref"]) for l in sys_model.links_of(sid)} | {(l["b_project"], l["b_ref"]) for l in sys_model.links_of(sid)}
    items = []
    for i, a in enumerate(bs):
        for b in bs[i + 1:]:
            if a["id"] not in conns or b["id"] not in conns:
                continue
            for ra, rb, same, total, mir in bl.suggest(conns[a["id"]], conns[b["id"]]):
                if (a["id"], ra) in have or (b["id"], rb) in have:
                    continue
                items.append({"a": a["id"], "a_name": a["name"], "a_ref": ra, "b": b["id"], "b_name": b["name"],
                              "b_ref": rb, "same": same, "total": total, "mirror": mir,
                              "count": conns[a["id"]][ra]["count"]})
    return jsonify({"ok": True, "items": items})


@bp.route("/<int:sid>/compat", methods=["POST"])
def mark_compat(sid):
    """« Montées ensemble » : les révisions actuelles de deux cartes ont été assemblées et marchent."""
    _system(sid)
    d = _body()
    a, b = proj_model.get(_int(d.get("a"))), proj_model.get(_int(d.get("b")))
    if not a or not b:
        return jsonify({"ok": False})
    sys_model.set_compat(sid, a["id"], a["revision"] or "", b["id"], b["revision"] or "", "mounted", "montées ensemble")
    return jsonify({"ok": True})
