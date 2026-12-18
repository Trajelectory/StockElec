"""Blocs de conception KiCad — galerie de sous-circuits réutilisables, avec les
composants lus dans le schéma et leur état dans le stock."""
import io
import os
import shutil
import zipfile

from flask import (Blueprint, render_template, request, redirect, url_for,
                   flash, abort, current_app, send_file, jsonify)
from werkzeug.utils import secure_filename

from app.models import design_block as block_model
from app.services import block_parts, design_block_kicad

bp = Blueprint("design_blocks", __name__, url_prefix="/blocs")

_THUMB_EXTS = (".png", ".jpg", ".jpeg", ".gif", ".webp")

_KIND_BY_EXT = {
    ".kicad_sch": "sch", ".kicad_pcb": "pcb", ".json": "json", ".zip": "archive",
}


def _guess_kind(filename):
    ext = os.path.splitext(filename.lower())[1]
    return _KIND_BY_EXT.get(ext, "other")


def _blocks_dir():
    return current_app.config.get("DESIGN_BLOCKS_DIR",
                                  os.path.join(current_app.config["INSTANCE_DIR"], "design_blocks"))


def _block_dir(block_id):
    d = os.path.join(_blocks_dir(), str(block_id))
    os.makedirs(d, exist_ok=True)
    return d


def _save_uploaded_files(block_id, file_storages):
    """Sauvegarde une liste de FileStorage sur un bloc (type déduit de
    l'extension). Retourne le nombre de fichiers effectivement enregistrés."""
    uploaded = [f for f in file_storages if f and f.filename]
    for f in uploaded:
        kind = _guess_kind(f.filename)
        safe = secure_filename(f.filename)
        dest = os.path.join(_block_dir(block_id), f"{kind}_{safe}")
        f.save(dest)
        block_model.add_file(block_id, kind, f.filename, dest, os.path.getsize(dest))
    return len(uploaded)


def _back(block_id=None):
    return redirect(url_for("design_blocks.index", id=block_id) if block_id else url_for("design_blocks.index"))


def _first(rows, kind, ext):
    return next((r for r in rows if (r["kind"] == kind or r["filename"].lower().endswith(ext))
                 and os.path.isfile(r["path"])), None)


@bp.route("/")
def index():
    lib_root = _kicadlib_dir() if design_block_kicad.is_registered() else None
    cards, tag_counts = [], {}
    for b in block_model.list_all():
        files = block_model.files(b["id"])
        sch = block_parts.sch_file(files)
        parts = block_parts.analyze(sch["path"]) if sch else None
        tags = block_model.tag_list(b)
        for t in tags:
            tag_counts[t] = tag_counts.get(t, 0) + 1
        info = block_parts.summary(parts)
        cards.append({"b": b, "tags": tags, "n_files": len(files), "sch_file": sch, "has_parts": parts is not None,
                      "sync": design_block_kicad.sync_state(lib_root, b, files) if lib_root else None, **info,
                      "search": " ".join([b["name"], b["description"] or "", " ".join(tags), info["search"]]).lower()})
    selected = request.args.get("id", type=int)
    if cards and not any(c["b"]["id"] == selected for c in cards):
        selected = cards[0]["b"]["id"]
    tags = sorted(tag_counts.items(), key=lambda kv: (-kv[1], kv[0].lower()))
    return render_template("design_blocks/index.html", cards=cards, tags=tags, selected=selected,
                           n_synced=sum(1 for c in cards if c["sync"] == "ok"),
                           n_stale=sum(1 for c in cards if c["sync"] in ("stale", "missing")))


_STATES = {"ok": ("ok", "dans le stock"), "low": ("warn", "stock bas"), "short": ("warn", "il en manque {n}"),
           "out": ("danger", "rupture"), "new": ("off", "pas dans le stock")}


@bp.route("/<int:block_id>/panel")
def panel(block_id):
    block = block_model.get(block_id)
    if not block:
        abort(404)
    files = block_model.files(block_id)
    sch, parts = block_parts.for_block(block_id)
    rows = []
    for p in parts or []:
        tone, text = _STATES[p["state"]]
        rows.append({**p, "label": block_parts.label(p), "tone": tone, "state_text": text.format(n=p["missing"])})
    n_missing = sum(1 for p in rows if p["missing"])
    return render_template("design_blocks/_panel.html", block=block, files=files, sch_file=sch,
                           pcb_file=_first(files, "pcb", ".kicad_pcb"), parts=rows, n_missing=n_missing, unreadable=sch is not None and parts is None,
                           has_new=any(p["state"] == "new" for p in rows),
                           tags=block_model.tag_list(block), file_kind_map=_KIND_SHORT,
                           sync=design_block_kicad.sync_state(_kicadlib_dir(), block, files)
                           if design_block_kicad.is_registered() else None)


_KIND_SHORT = {"sch": "schéma", "pcb": "PCB", "json": "infos", "archive": "archive", "other": "autre"}


@bp.route("/new", methods=["GET", "POST"])
def new():
    if request.method == "POST":
        bid = block_model.create(request.form)
        n = _save_uploaded_files(bid, request.files.getlist("file"))
        msg = "Bloc de conception créé."
        if n:
            msg += f" {n} fichier{'s' if n > 1 else ''} ajouté{'s' if n > 1 else ''}."
        flash(msg, "success")
        return _back(bid)
    return render_template("design_blocks/form.html", block=None)


@bp.route("/<int:block_id>/files/<int:file_id>/view")
@bp.route("/<int:block_id>/files/<int:file_id>/view/<path:filename>")
def view_file(block_id, file_id, filename=None):
    """Affichage inline (sans forcer le téléchargement), utilisé par KiCanvas
    pour le rendu live des .kicad_sch en guise de vignette. Le nom de fichier
    optionnel en fin d'URL n'est pas utilisé côté serveur — il sert juste à
    KiCanvas, qui déduit le type (schéma/PCB) de l'extension de l'URL, pas
    du contenu."""
    f = block_model.get_file(file_id)
    if not f or f["block_id"] != block_id or not os.path.exists(f["path"]):
        abort(404)
    return send_file(f["path"])


@bp.route("/<int:block_id>")
def detail(block_id):
    return _back(block_id)


@bp.route("/<int:block_id>/edit", methods=["GET", "POST"])
def edit(block_id):
    block = block_model.get(block_id)
    if not block:
        abort(404)
    if request.method == "POST":
        block_model.update(block_id, request.form)
        flash("Bloc mis à jour.", "success")
        return _back(block_id)
    return render_template("design_blocks/form.html", block=block)


@bp.route("/<int:block_id>/delete", methods=["POST"])
def delete(block_id):
    block = block_model.get(block_id)
    if not block:
        abort(404)
    block_model.delete(block_id)
    shutil.rmtree(_block_dir(block_id), ignore_errors=True)
    flash("Bloc supprimé.", "success")
    return _back()


# ── Vignette ──────────────────────────────────────────────────────────
@bp.route("/<int:block_id>/thumbnail", methods=["POST"])
def upload_thumbnail(block_id):
    block = block_model.get(block_id)
    if not block:
        abort(404)
    f = request.files.get("thumbnail")
    if not f or not f.filename:
        flash("Aucune image sélectionnée.", "warning")
        return _back(block_id)
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in _THUMB_EXTS:
        flash(f"Format d'image non supporté ({ext}).", "warning")
        return _back(block_id)
    # Supprime une éventuelle ancienne vignette avant d'écrire la nouvelle
    if block["thumbnail"]:
        old = os.path.join(_block_dir(block_id), block["thumbnail"])
        if os.path.isfile(old):
            try:
                os.remove(old)
            except OSError:
                pass
    dest_name = f"thumbnail{ext}"
    f.save(os.path.join(_block_dir(block_id), dest_name))
    block_model.set_thumbnail(block_id, dest_name)
    flash("Vignette mise à jour.", "success")
    return _back(block_id)


@bp.route("/<int:block_id>/thumbnail.img")
def thumbnail_img(block_id):
    block = block_model.get(block_id)
    if not block or not block["thumbnail"]:
        abort(404)
    path = os.path.join(_block_dir(block_id), block["thumbnail"])
    if not os.path.isfile(path):
        abort(404)
    return send_file(path)


# ── Fichiers du bloc ──────────────────────────────────────────────────
@bp.route("/<int:block_id>/files", methods=["POST"])
def upload_file(block_id):
    block = block_model.get(block_id)
    if not block:
        abort(404)
    n = _save_uploaded_files(block_id, request.files.getlist("file"))
    if not n:
        flash("Aucun fichier sélectionné.", "warning")
    else:
        flash(f"{n} fichier{'s' if n > 1 else ''} ajouté{'s' if n > 1 else ''}.", "success")
    return _back(block_id)


@bp.route("/<int:block_id>/files/<int:file_id>/download")
def download_file(block_id, file_id):
    f = block_model.get_file(file_id)
    if not f or f["block_id"] != block_id or not os.path.exists(f["path"]):
        abort(404)
    return send_file(f["path"], as_attachment=True, download_name=f["filename"])


@bp.route("/<int:block_id>/files/<int:file_id>/delete", methods=["POST"])
def delete_file(block_id, file_id):
    f = block_model.get_file(file_id)
    if not f or f["block_id"] != block_id:
        abort(404)
    block_model.delete_file(file_id)
    if f and os.path.exists(f["path"]):
        try:
            os.remove(f["path"])
        except OSError:
            pass
    flash("Fichier supprimé.", "success")
    return _back(block_id)


# ── Téléchargement groupé (bouton de la galerie) ───────────────────────
@bp.route("/<int:block_id>/download")
def download_block(block_id):
    block = block_model.get(block_id)
    if not block:
        abort(404)
    rows = block_model.files(block_id)
    files_on_disk = [r for r in rows if os.path.isfile(r["path"])]
    if not files_on_disk:
        flash("Ce bloc n'a aucun fichier à télécharger pour l'instant.", "warning")
        return _back(block_id)
    if len(files_on_disk) == 1:
        f = files_on_disk[0]
        return send_file(f["path"], as_attachment=True, download_name=f["filename"])
    safe_name = secure_filename(block["name"]) or f"bloc_{block_id}"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for f in files_on_disk:
            zf.write(f["path"], f["filename"])
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"{safe_name}.zip",
                     mimetype="application/zip")


# ── Synchronisation vers la bibliothèque KiCad (design-block-lib-table) ─
def _kicadlib_dir():
    return design_block_kicad.resolve_lib_dir(current_app.config["INSTANCE_DIR"])


@bp.route("/kicad/detect")
def kicad_detect():
    return jsonify(design_block_kicad.detect())


@bp.route("/kicad/sync", methods=["POST"])
def kicad_sync():
    blocks_with_files = [(b, block_model.files(b["id"])) for b in block_model.list_all()]
    lib_root = _kicadlib_dir()
    synced = design_block_kicad.sync_library_folder(lib_root, blocks_with_files)
    if not synced:
        return jsonify({"ok": False, "error": "Aucun bloc avec un .kicad_sch ou .kicad_pcb à synchroniser."})
    reg = design_block_kicad.register(lib_root)
    return jsonify({"ok": reg["ok"], "synced": synced, "table_path": reg["table_path"],
                    "status": reg["status"], "error": reg["error"]})
