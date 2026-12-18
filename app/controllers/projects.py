"""Gestion des projets (cartes à fabriquer)."""
import io
import os
import re
import zipfile
from flask import jsonify

from flask import (Blueprint, render_template, request, redirect, url_for,
                   flash, abort, current_app, send_file, Response)
from werkzeug.utils import secure_filename

from app.models import project as proj_model
from app.models import system as sys_model
from app.models import component as comp_model
from app.services import bom as bom_service
from app.services import cpl as cpl_service
from app.services import pdf_thumb as pdf_thumb_service
from app.services.suppliers import registry

bp = Blueprint("projects", __name__, url_prefix="/projects")

_PKG_COLS = ["package", "footprint", "empreinte", "boitier", "boîtier", "case"]
_MPN_COLS = ["mpn", "manufacturer part", "manufacturer part number", "mfr part",
             "mfr. part", "manufacturer_part_number", "part number"]


def _projects_dir():
    return current_app.config.get("PROJECTS_DIR",
                                  os.path.join(current_app.config["INSTANCE_DIR"], "projects"))


STATUS_COLORS = {"idea": "#8a93a3", "wip": "#7fb0e8", "ordered": "#a5a9f7", "assembled": "#f0a6fb",
                 "testing": "#ebbb6f", "validated": "#46c08a", "failed": "#e8776c", "archived": "#646d7c"}
PIPELINE = ["idea", "wip", "ordered", "assembled", "testing", "validated"]


@bp.route("/")
def index():
    projects = [p for p in proj_model.list_all() if (p["kind"] or "board") != "system"]   # les cartes
    metrics = {p["id"]: proj_model.metrics(p["id"]) for p in projects}
    search = proj_model.search_index()
    covers = {p["id"]: proj_model.cover(p["id"]) is not None for p in projects}

    def row(p):
        return {"p": p, "m": metrics[p["id"]], "cover": covers[p["id"]],
                "search": " ".join([(p["name"] or ""), (p["revision"] or ""), (p["description"] or "")]).lower()
                          + " " + search.get(p["id"], "")}
    by_id = {p["id"]: p for p in projects}
    systems = []
    for s in sys_model.systems():
        bs = sys_model.boards(s["id"])
        sm = sys_model.metrics(s["id"])
        main = next((b for b in bs if b["board_role"] == "main"), bs[0] if bs else None)
        links = sys_model.links_of(s["id"])
        systems.append({"s": s, "boards": [row(b) for b in bs if b["id"] in by_id], "m": sm, "main": main,
                        "cover": bool(main and covers.get(main["id"])), "links": links,
                        "bad": next((l for l in links if l["last_state"] == "bad"), None),
                        "statuses": " ".join(sorted({b["status"] for b in bs})),
                        "updated": max([s["updated_at"]] + [b["updated_at"] for b in bs]),
                        "search": " ".join([s["name"] or "", s["description"] or ""] + [row(b)["search"] for b in bs if b["id"] in by_id]).lower()})
    rows = [row(p) for p in projects if not p["parent_id"] or p["parent_id"] not in {x["s"]["id"] for x in systems}]
    board_rows = [row(p) for p in projects]
    counts = {v: 0 for v, _ in proj_model.STATUSES}
    for p in projects:
        counts[p["status"]] = counts.get(p["status"], 0) + 1
    all_links = [l for x in systems for l in x["links"]]
    links_info = {"total": len(all_links), "bad": [l for l in all_links if l["last_state"] in ("bad", "warn", "err")]}
    return render_template("projects/index.html", rows=rows, board_rows=board_rows, systems=systems, counts=counts,
                           total=len(projects), top_total=len(rows) + len(systems), links_info=links_info,
                           statuses=proj_model.STATUSES, status_names=dict(proj_model.STATUSES),
                           colors=STATUS_COLORS, pipeline=PIPELINE, role_names=sys_model.ROLE_NAMES,
                           overview=proj_model.overview(projects, metrics))


@bp.route("/reorder-all.csv")
def reorder_all_csv():
    """Commande groupée : manques cumulés des projets actifs (format accepté par l'outil BOM de LCSC)."""
    import csv
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["LCSC Part Number", "Quantity", "MPN", "Description"])
    for r in proj_model.grouped_shortage():
        w.writerow([r["lcsc"], r["qty"], r["mpn"], r["descr"]])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": "attachment; filename=commande_groupee_projets.csv"})


@bp.route("/new", methods=["GET", "POST"])
def new():
    if request.method == "POST":
        pid = proj_model.create(request.form)
        proj_model.log(pid, "create", "Projet créé")
        flash("Projet créé.", "success")
        return redirect(url_for("projects.detail", project_id=pid))
    return render_template("projects/form.html", project=None, statuses=proj_model.STATUSES)


@bp.route("/reservations")
def reservations():
    summary = proj_model.reservations_summary()
    conflicts = [r for r in summary if r["available"] < 0]
    return render_template("projects/reservations.html", summary=summary, conflicts=conflicts)


@bp.route("/<int:project_id>/reserve", methods=["POST"])
def reserve(project_id):
    d = request.get_json(silent=True) or request.form
    on = str(d.get("reserve", "1")) in ("1", "true", "on", "True")
    boards = max(1, int(d.get("boards") or 1))
    proj_model.set_reserve(project_id, on, boards)
    proj_model.log(project_id, "reserve", f"Pièces réservées pour {boards} carte(s)" if on else "Réservation libérée")
    return jsonify({"ok": True, "reserve": on})


@bp.route("/<int:project_id>/order")
def order(project_id):
    p = proj_model.get(project_id)
    if p is None:
        abort(404)
    boards = request.args.get("boards", type=int) or (p["boards_planned"] or 1)
    data = proj_model.order_list(project_id, boards)
    return render_template("projects/order.html", p=p, data=data, boards=boards)


def _bom_rows(project_id):
    """Lignes de BOM enrichies : état, emplacement dans le rangement, candidats si non reliée."""
    lines = proj_model.bom(project_id)
    places = proj_model.placements([r["component_id"] for r in lines])
    out = []
    for r in lines:
        qty = r["quantity"] or 1
        have = r["stock_qty"] if r["component_id"] else None
        state = "absent" if have is None else ("ok" if have >= qty else "low")
        out.append({"r": r, "qty": qty, "have": have, "state": state, "price": r["unit_price"] or 0,
                    "place": places.get(r["component_id"]),
                    "candidates": proj_model.candidates(r) if not r["component_id"] else []})
    # À traiter d'abord, puis les lignes prêtes ; ordre d'import conservé dans chaque groupe
    out.sort(key=lambda x: x["state"] == "ok")
    return out


@bp.route("/<int:project_id>")
def detail(project_id):
    p = proj_model.get(project_id)
    if p is None:
        abort(404)
    if sys_model.is_system(p):                      # projet multi-cartes : page du système
        from app.controllers.systems import render_system
        return render_system(p)
    rows = _bom_rows(project_id)
    metrics = proj_model.metrics(project_id)
    all_files = proj_model.files(project_id)
    cover = proj_model.cover(project_id)

    img_exts = (".png", ".jpg", ".jpeg", ".gif", ".webp")
    code_lang_by_ext = {".c": "c", ".h": "c", ".cpp": "cpp", ".hpp": "cpp", ".cc": "cpp",
                        ".ino": "cpp", ".py": "python"}
    gallery, files, code_langs, csv_files, sch_files, docx_files = [], [], {}, set(), set(), set()
    for f in all_files:
        ext = os.path.splitext(f["filename"])[1].lower()
        if f["kind"] == "photo" or ext in img_exts:
            gallery.append({"f": f, "type": "image"})
        elif ext == ".pdf":
            gallery.append({"f": f, "type": "pdf"})
        else:
            files.append(f)
        if ext in code_lang_by_ext:
            code_langs[f["id"]] = code_lang_by_ext[ext]
        elif ext == ".csv":
            csv_files.add(f["id"])
        elif ext == ".kicad_sch":
            sch_files.add(f["id"])
        elif ext == ".docx":
            docx_files.add(f["id"])

    cpl_file = next((f for f in all_files if f["kind"] == "cpl"), None)
    # Liste de prélèvement : par meuble et plateau, puis par numéro de case.
    # group = nom de la case sans son numéro (« ALX-C »), pour titrer chaque plateau.
    kit = sorted(({"loc": pl["loc"], "cell": pl["cell"], "group": pl["loc"][:-len(str(pl["idx"]))],
                   "tray": pl["tray"], "tray_name": pl["tray_name"], "storage": pl["storage"], "idx": pl["idx"],
                   "name": x["r"]["comp_desc"] or x["r"]["value"] or "", "qty": x["qty"], "have": x["have"] or 0}
                  for x in rows if (pl := x["place"])), key=lambda k: (k["storage"], k["tray"], k["idx"]))
    return render_template("projects/detail.html", p=p, rows=rows, metrics=metrics,
                           files=files, gallery=gallery, cover=cover, code_langs=code_langs,
                           csv_files=csv_files, sch_files=sch_files, docx_files=docx_files,
                           cpl_file=cpl_file, statuses=proj_model.STATUSES, pipeline=PIPELINE,
                           status_names=dict(proj_model.STATUSES), colors=STATUS_COLORS,
                           file_kinds=proj_model.FILE_KINDS, events=proj_model.events(project_id),
                           last_build=proj_model.last_build(project_id), kit=kit,
                           notebook_html=proj_model.notebook(project_id),
                           system=sys_model.system_of(p), role_names=sys_model.ROLE_NAMES,
                           pcb=_pcb(project_id), pcb_loc=_pcb_loc(project_id))


@bp.route("/<int:project_id>/edit", methods=["GET", "POST"])
def edit(project_id):
    p = proj_model.get(project_id)
    if p is None:
        abort(404)
    if request.method == "POST":
        proj_model.update(project_id, request.form)
        if request.form.get("status") and request.form.get("status") != p["status"]:
            proj_model.log(project_id, "status", f"Statut passé à « {dict(proj_model.STATUSES).get(request.form['status'])} »")
        flash("Projet mis à jour.", "success")
        return redirect(url_for("projects.detail", project_id=project_id))
    return render_template("projects/form.html", project=p, statuses=proj_model.STATUSES)


@bp.route("/<int:project_id>/status", methods=["POST"])
def set_status(project_id):
    status = request.form.get("status") or (request.get_json(silent=True) or {}).get("status")
    ok = proj_model.set_status(project_id, status)
    if ok:
        proj_model.log(project_id, "status", f"Statut passé à « {dict(proj_model.STATUSES)[status]} »")
    return jsonify({"ok": ok, "status": status})


@bp.route("/<int:project_id>/duplicate", methods=["POST"])
def duplicate(project_id):
    new_id = proj_model.duplicate(project_id)
    if not new_id:
        abort(404)
    src = proj_model.get(project_id)
    proj_model.log(new_id, "create", f"Créé à partir de « {src['name']} »")
    flash("Projet dupliqué : pense à changer la révision.", "success")
    return redirect(url_for("projects.detail", project_id=new_id))


@bp.route("/<int:project_id>/delete", methods=["POST"])
def delete(project_id):
    proj_model.delete(project_id)
    flash("Projet supprimé.", "success")
    return redirect(url_for("projects.index"))


# ── Pièces jointes ────────────────────────────────────────────────────
def _guess_kind(filename):
    """Type d'une pièce jointe d'après son nom (quand on choisit « automatique »)."""
    name = filename.lower()
    ext = os.path.splitext(name)[1]
    if ext in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
        return "photo"
    if ext in (".kicad_sch", ".sch"):
        return "schematic"
    if ext == ".kicad_pcb":
        return "pcb"
    if ext in (".gbr", ".gtl", ".gbl", ".gto", ".gbo", ".gts", ".gbs", ".gko", ".gm1", ".drl", ".xln") \
            or (ext == ".zip" and ("gerber" in name or "gbr" in name)):
        return "gerber"
    if ext in (".csv", ".pos", ".xlsx"):
        if any(k in name for k in ("cpl", "pos", "placement", "pick")):
            return "cpl"
        if "bom" in name:
            return "bom"
    return "other"


@bp.route("/<int:project_id>/files", methods=["POST"])
def upload_file(project_id):
    if proj_model.get(project_id) is None:
        abort(404)
    uploads = [f for f in request.files.getlist("file") if f and f.filename]
    if not uploads:
        flash("Aucun fichier sélectionné.", "warning")
        return redirect(url_for("projects.detail", project_id=project_id, tab="files"))
    pdir = os.path.join(_projects_dir(), str(project_id))
    os.makedirs(pdir, exist_ok=True)
    for file in uploads:
        kind = request.form.get("kind") or "auto"
        if kind == "auto":
            kind = _guess_kind(file.filename)
        dest = os.path.join(pdir, f"{kind}_{secure_filename(file.filename)}")
        file.save(dest)
        proj_model.add_file(project_id, kind, file.filename, dest, os.path.getsize(dest))
    names = ", ".join(f.filename for f in uploads[:3]) + ("…" if len(uploads) > 3 else "")
    proj_model.log(project_id, "file", f"Fichier{'s' if len(uploads) > 1 else ''} ajouté{'s' if len(uploads) > 1 else ''} : {names}")
    flash(f"{len(uploads)} fichier{'s' if len(uploads) > 1 else ''} ajouté{'s' if len(uploads) > 1 else ''}.", "success")
    return redirect(url_for("projects.detail", project_id=project_id, tab="files"))


@bp.route("/<int:project_id>/files/<int:file_id>/download")
def download_file(project_id, file_id):
    f = proj_model.get_file(file_id)
    if not f or f["project_id"] != project_id or not os.path.exists(f["path"]):
        abort(404)
    return send_file(f["path"], as_attachment=True, download_name=f["filename"])


@bp.route("/<int:project_id>/files/<int:file_id>/view")
@bp.route("/<int:project_id>/files/<int:file_id>/view/<path:filename>")
def view_file(project_id, file_id, filename=None):
    """Affichage inline (galerie / lightbox), sans forcer le téléchargement.
    Le nom de fichier optionnel en fin d'URL n'est pas utilisé côté serveur —
    il sert juste aux outils client (ex. KiCanvas) qui déduisent le type du
    fichier depuis l'extension de l'URL, pas depuis son contenu."""
    f = proj_model.get_file(file_id)
    if not f or f["project_id"] != project_id or not os.path.exists(f["path"]):
        abort(404)
    return send_file(f["path"])


@bp.route("/<int:project_id>/files/<int:file_id>/thumb")
def thumb_file(project_id, file_id):
    """Vignette PNG de la 1re page d'un PDF (schéma…), mise en cache."""
    f = proj_model.get_file(file_id)
    if not f or f["project_id"] != project_id or not os.path.exists(f["path"]):
        abort(404)
    thumbs_dir = os.path.join(_projects_dir(), str(project_id), "_thumbs")
    dest = pdf_thumb_service.ensure_thumb(f["path"], thumbs_dir, file_id)
    if not dest:
        abort(404)
    return send_file(dest, mimetype="image/png")


@bp.route("/<int:project_id>/files/<int:file_id>/delete", methods=["POST"])
def delete_file(project_id, file_id):
    f = proj_model.delete_file(file_id)
    if f and os.path.exists(f["path"]):
        try:
            os.remove(f["path"])
        except OSError:
            pass
    flash("Fichier supprimé.", "success")
    return redirect(url_for("projects.detail", project_id=project_id))


@bp.route("/<int:project_id>/cover")
def cover(project_id):
    f = proj_model.cover(project_id)
    if not f or not os.path.exists(f["path"]):
        abort(404)
    return send_file(f["path"])


# ── BOM ───────────────────────────────────────────────────────────────
@bp.route("/<int:project_id>/bom", methods=["POST"])
def import_bom(project_id):
    if proj_model.get(project_id) is None:
        abort(404)
    file = request.files.get("bom")
    if not file or not file.filename:
        flash("Aucun fichier BOM sélectionné.", "warning")
        return redirect(url_for("projects.detail", project_id=project_id))
    rows = bom_service.parse_csv(file.read())
    if not rows:
        flash("BOM illisible (CSV attendu).", "warning")
        return redirect(url_for("projects.detail", project_id=project_id))
    headers = list(rows[0].keys())
    f = bom_service._find_col
    lcsc_col = f(headers, registry.get("lcsc").columns)   # colonnes fournisseur : dans le registre
    qty_col = f(headers, bom_service._QTY_COLS)
    ref_col = f(headers, bom_service._REF_COLS)
    val_col = f(headers, bom_service._VAL_COLS)
    pkg_col = f(headers, _PKG_COLS)
    mpn_col = f(headers, _MPN_COLS)
    lines = []
    for row in rows:
        lcsc = bom_service._clean(row.get(lcsc_col, "")).upper() if lcsc_col else ""
        qty_raw = (row.get(qty_col) or "1").strip() if qty_col else "1"
        try:
            qty = int(float(qty_raw))
        except ValueError:
            qty = max(1, qty_raw.count(",") + 1) if qty_raw else 1
        lines.append({
            "designator": (row.get(ref_col) or "").strip() if ref_col else "",
            "value": (row.get(val_col) or "").strip() if val_col else "",
            "package": (row.get(pkg_col) or "").strip() if pkg_col else "",
            "mpn": (row.get(mpn_col) or "").strip() if mpn_col else "",
            "lcsc": lcsc if lcsc.lower() not in bom_service._EMPTY else "",
            "quantity": qty,
        })
    proj_model.set_bom(project_id, lines)
    proj_model.auto_link(project_id)
    m = proj_model.metrics(project_id)
    proj_model.log(project_id, "bom", f"BOM importée ({file.filename}) : {m['lines']} lignes, {m['linked']} reliées automatiquement")
    flash(f"BOM importée : {m['lines']} lignes, {m['linked']} reliées au stock.", "success")
    return redirect(url_for("projects.detail", project_id=project_id))


@bp.route("/<int:project_id>/bom/fragment")
def bom_fragment(project_id):
    m = proj_model.metrics(project_id)
    return jsonify({
        "bom": render_template("projects/_bom_table.html", rows=_bom_rows(project_id), project_id=project_id),
        "buildable": m["buildable"], "linked": m["linked"], "lines": m["lines"],
        "cost": m["cost_per_board"],
    })


@bp.route("/<int:project_id>/bom/add", methods=["POST"])
def bom_add(project_id):
    d = request.get_json(silent=True) or request.form
    line = {"quantity": d.get("quantity") or 1, "designator": d.get("designator", "")}
    cid = d.get("component_id")
    if cid:
        comp = comp_model.get(int(cid))
        if comp:
            line.update({"component_id": comp["id"], "value": comp["description"] or "",
                         "lcsc": comp["lcsc_part_number"] or "", "mpn": comp["mpn"] or "",
                         "package": comp["package"] or ""})
    proj_model.add_bom_line(project_id, line)
    return jsonify({"ok": True})


@bp.route("/<int:project_id>/bom/line/<int:line_id>/link", methods=["POST"])
def bom_link(project_id, line_id):
    d = request.get_json(silent=True) or request.form
    cid = d.get("component_id")
    if cid:
        proj_model.link_line(line_id, int(cid))
    else:
        proj_model.unlink_line(line_id)
    proj_model.touch(project_id)
    return jsonify({"ok": True})


@bp.route("/<int:project_id>/bom/line/<int:line_id>/qty", methods=["POST"])
def bom_qty(project_id, line_id):
    d = request.get_json(silent=True) or request.form
    proj_model.update_bom_line(line_id, {"quantity": d.get("quantity")})
    proj_model.touch(project_id)
    return jsonify({"ok": True})


@bp.route("/<int:project_id>/bom/line/<int:line_id>/delete", methods=["POST"])
def bom_line_delete(project_id, line_id):
    proj_model.delete_bom_line(line_id)
    proj_model.touch(project_id)
    return jsonify({"ok": True})


@bp.route("/<int:project_id>/bom/clear", methods=["POST"])
def clear_bom(project_id):
    proj_model.clear_bom(project_id)
    flash("BOM vidée.", "success")
    return redirect(url_for("projects.detail", project_id=project_id))


@bp.route("/<int:project_id>/bom/<int:line_id>/link", methods=["POST"])
def link_line(project_id, line_id):
    cid = request.form.get("component_id", type=int)
    proj_model.link_line(line_id, cid)
    flash("Ligne reliée." if cid else "Lien retiré.", "success")
    return redirect(url_for("projects.detail", project_id=project_id))


# ── Fabrication & réappro ─────────────────────────────────────────────
@bp.route("/<int:project_id>/build", methods=["POST"])
def build(project_id):
    boards = max(1, request.form.get("boards", type=int) or 1)
    ok, msg = proj_model.consume_stock(project_id, boards)
    if ok:
        p = proj_model.get(project_id)
        rev = f" (rév. {p['revision']})" if p["revision"] else ""
        proj_model.log(project_id, "build", f"{boards} carte{'s' if boards > 1 else ''} fabriquée{'s' if boards > 1 else ''}{rev} : stock décrémenté")
    flash(msg, "success" if ok else "warning")
    return redirect(url_for("projects.detail", project_id=project_id))


def _pcb(pid):
    from app.models import pcb as pcb_model
    return pcb_model.get_for(pid)


def _pcb_loc(pid):
    from app.models import component as comp_model
    row = _pcb(pid)
    if not row:
        return ""
    loc = comp_model.location(row["id"])
    if not loc:
        return ""
    return f"{loc['storage']} · {loc['label'] or (loc['tray_code'] + str(loc['idx']))}"


@bp.route("/<int:project_id>/pcb", methods=["POST"])
def pcb_receive(project_id):
    """PCB nus reçus hors commande : la fiche « PCB <projet> » est créée si besoin, puis approvisionnée."""
    from app.models import pcb as pcb_model
    if not proj_model.get(project_id):
        abort(404)
    qty = max(1, min(10000, request.form.get("qty", type=int) or 1))
    pcb_model.receive(project_id, qty, "PCB reçus (saisie depuis le projet)")
    flash(f"{qty} PCB ajouté{'s' if qty > 1 else ''} au stock. Donne-leur une case depuis la fiche ou le Rangement.", "success")
    return redirect(url_for("projects.detail", project_id=project_id))


@bp.route("/<int:project_id>/reorder.csv")
def reorder_csv(project_id):
    boards = max(1, request.args.get("boards", type=int) or 1)
    rows = proj_model.bom(project_id)
    buf = io.StringIO()
    import csv
    w = csv.writer(buf, delimiter=";")
    w.writerow(["LCSC", "MPN", "Designators", "Valeur", "Besoin", "En_stock", "A_commander"])
    for r in rows:
        need = (r["quantity"] or 1) * boards
        have = r["stock_qty"] or 0
        short = max(0, need - have)
        if short <= 0:
            continue
        w.writerow([r["lcsc"] or "", r["mpn"] or "", r["designator"] or "",
                    r["value"] or "", need, have, short])
    return Response(buf.getvalue(), mimetype="text/csv",
                    headers={"Content-Disposition": f"attachment; filename=reappro_projet_{project_id}.csv"})


# ── Journal / cahier des charges ──────────────────────────────────────
@bp.route("/<int:project_id>/notebook")
def notebook(project_id):
    p = proj_model.get(project_id)
    if p is None:
        abort(404)
    return render_template("projects/notebook.html", p=p, content=proj_model.notebook(project_id))


@bp.route("/<int:project_id>/notebook", methods=["POST"])
def notebook_save(project_id):
    if proj_model.get(project_id) is None:
        abort(404)
    proj_model.save_notebook(project_id, request.form.get("html", ""))
    return jsonify({"ok": True})


# ── Aperçu Gerber ─────────────────────────────────────────────────────
# Types au vocabulaire pcb-stackup : copper / soldermask / silkscreen /
# solderpaste / outline / drill. Côté : top / bottom / all.
_EXT_TYPE = {
    ".gtl": ("copper", "top"), ".gbl": ("copper", "bottom"),
    ".gts": ("soldermask", "top"), ".gbs": ("soldermask", "bottom"),
    ".gto": ("silkscreen", "top"), ".gbo": ("silkscreen", "bottom"),
    ".gtp": ("solderpaste", "top"), ".gbp": ("solderpaste", "bottom"),
    ".gm1": ("outline", "all"), ".gko": ("outline", "all"),
    ".drl": ("drill", "all"), ".xln": ("drill", "all"),
}
_SKIP_EXT = (".pdf", ".gbrjob", ".json", ".d356", ".rep", ".ipc", ".png", ".jpg", ".jpeg", ".txt")


def _identify_layer(name):
    n = name.lower()
    ext = os.path.splitext(n)[1]
    if ext in _SKIP_EXT:
        return None
    if "drl_map" in n or "drill_map" in n or "-map" in n or "map.pdf" in n:
        return None
    # côté (bottom détecté avant top car "top" n'est pas dans "bottom")
    if ("bottom" in n or "back" in n or "b_cu" in n or "b.cu" in n
            or ext in (".gbl", ".gbs", ".gbo", ".gbp")):
        side = "bottom"
    else:
        side = "top"
    # type (contour / perçage avant cuivre)
    if "edge" in n or "outline" in n or ext in (".gm1", ".gko"):
        return ("outline", "all")
    if ext in (".drl", ".xln") or "-pth" in n or "_pth" in n or "npth" in n or "drill" in n:
        return ("drill", "all")
    if "mask" in n or ext in (".gts", ".gbs"):
        return ("soldermask", side)
    if "silk" in n or ext in (".gto", ".gbo"):
        return ("silkscreen", side)
    if "paste" in n or ext in (".gtp", ".gbp"):
        return ("solderpaste", side)
    if ("cu" in n and any(k in n for k in ("-cu", "_cu", ".cu", "cutop", "cubottom", "copper"))) \
            or ext in (".gtl", ".gbl"):
        return ("copper", side)
    if ext in _EXT_TYPE:
        return _EXT_TYPE[ext]
    return None


@bp.route("/<int:project_id>/files/<int:file_id>/gerber.json")
def gerber_data(project_id, file_id):
    f = proj_model.get_file(file_id)
    if not f or f["project_id"] != project_id or not os.path.exists(f["path"]):
        abort(404)
    layers = []
    try:
        with zipfile.ZipFile(f["path"]) as z:
            for info in z.infolist():
                if info.is_dir():
                    continue
                fname = os.path.basename(info.filename)
                if not fname or fname.lower().endswith((".gbrjob", ".json", ".d356", ".rep")):
                    continue
                kind = _identify_layer(fname)
                if not kind:
                    continue
                try:
                    content = z.read(info).decode("utf-8", "replace")
                except Exception:
                    continue
                layers.append({"id": f"L{len(layers)}", "type": kind[0],
                               "side": kind[1], "filename": fname, "content": content})
    except zipfile.BadZipFile:
        return jsonify({"ok": False, "error": "Le fichier n'est pas un ZIP Gerber valide."})
    if not layers:
        return jsonify({"ok": False, "error": "Aucune couche Gerber reconnue dans le ZIP."})
    return jsonify({"ok": True, "layers": layers})


# ── Placement (CPL) ───────────────────────────────────────────────────
def _designator_tokens(text):
    return [t.strip().upper() for t in re.split(r"[,;\s/]+", text or "") if t.strip()]


@bp.route("/<int:project_id>/files/<int:file_id>/cpl.json")
def cpl_data(project_id, file_id):
    f = proj_model.get_file(file_id)
    if not f or f["project_id"] != project_id or not os.path.exists(f["path"]):
        abort(404)
    try:
        with open(f["path"], "rb") as fh:
            data = cpl_service.parse_cpl(fh.read())
    except OSError:
        return jsonify({"ok": False, "error": "Fichier illisible."})
    if not data["ok"]:
        return jsonify(data)

    # Statut de liaison : par désignateur, on regarde si la ligne BOM
    # correspondante est reliée au stock et si le stock suffit.
    des_index = {}
    for b in proj_model.bom(project_id):
        state = "unlinked"
        if b["component_id"]:
            have = b["stock_qty"] or 0
            need = b["quantity"] or 1
            state = "ok" if have >= need else "missing"
        for tok in _designator_tokens(b["designator"]):
            des_index[tok] = {"line_id": b["id"], "state": state}

    placed_set = proj_model.get_cpl_placed(file_id)
    rows = []
    for r in data["rows"]:
        info = des_index.get(r["designator"].upper())
        rows.append({**r, "line_id": info["line_id"] if info else None,
                     "state": info["state"] if info else "unknown",
                     "placed": r["designator"].upper() in placed_set})
    offset = {"x": f["cpl_offset_x"] or 0, "y": f["cpl_offset_y"] or 0}
    for r in rows:
        r["x"] = round(r["x"] + offset["x"], 4)
        r["y"] = round(r["y"] + offset["y"], 4)
    return jsonify({"ok": True, "unit": data["unit"], "rows": rows, "offset": offset,
                    "placed_count": len(placed_set)})


@bp.route("/<int:project_id>/files/<int:file_id>/cpl-placed", methods=["POST"])
def cpl_placed(project_id, file_id):
    f = proj_model.get_file(file_id)
    if not f or f["project_id"] != project_id:
        abort(404)
    d = request.get_json(silent=True) or request.form
    if str(d.get("reset")).lower() in ("1", "true"):
        proj_model.reset_cpl_placed(file_id)
        return jsonify({"ok": True, "count": 0})
    designator = d.get("designator") or ""
    placed = str(d.get("placed")).lower() in ("1", "true")
    cur = proj_model.set_cpl_placed(file_id, designator, placed)
    return jsonify({"ok": True, "count": len(cur)})


@bp.route("/<int:project_id>/files/<int:file_id>/cpl-offset", methods=["POST"])
def cpl_offset(project_id, file_id):
    f = proj_model.get_file(file_id)
    if not f or f["project_id"] != project_id:
        abort(404)
    d = request.get_json(silent=True) or request.form
    try:
        x, y = float(d.get("x") or 0), float(d.get("y") or 0)
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Valeurs invalides."}), 400
    proj_model.set_cpl_offset(file_id, x, y)
    return jsonify({"ok": True, "x": x, "y": y})
