"""Contrôleur KiCad — génération (JLC2KiCadLib), fusion, enregistrement, export.

Endpoints (JSON sauf téléchargements) :
  GET  /kicad/check              état de l'installation JLC2KiCadLib
  GET  /kicad/missing-count      composants LCSC sans fichiers générés
  POST /kicad/generate           génère tout le stock (job arrière-plan)
  POST /kicad/generate-one       génère un composant
  GET  /kicad/status             progression du job
  POST /kicad/merge              fusionne symboles + footprints par catégorie
  POST /kicad/register           enregistre les libs dans KiCad (sym/fp-lib-table)
  GET  /kicad/download           ZIP de toute la librairie
  GET  /kicad/component/<ref>.zip ZIP d'un composant
  GET  /kicad/file/<ref>/<type>  fichier individuel (symbol|footprint|model3d)
  POST /kicad/upload/<id>        upload manuel d'un fichier KiCad
  POST /kicad/upload/<id>/delete suppression d'un fichier
"""
import glob
import io
import os
import re
import zipfile

from flask import Blueprint, jsonify, request, send_file, current_app, abort, Response
from werkzeug.utils import secure_filename

from app.services import kicad
from app.services import cad_preview
from app.models import component as comp_model
from app.models import settings as settings_model

bp = Blueprint("kicad", __name__, url_prefix="/kicad")


def _kicad_dir():
    return kicad.resolve_dir(current_app.config["INSTANCE_DIR"])


def _prefix():
    return settings_model.get("kicad_prefix", "StockElec_").strip()


@bp.route("/check")
def check():
    ok, msg = kicad.check_jlc2kicadlib()
    return jsonify({"ok": ok, "msg": msg})


@bp.route("/missing-count")
def missing_count():
    refs = comp_model.all_lcsc_refs()
    missing = kicad.get_missing_kicad_refs(_kicad_dir(), refs)
    total = len(refs)
    done = total - len(missing)
    return jsonify({"total": total, "done": done, "missing": len(missing),
                    "pct": int(done / total * 100) if total else 0,
                    "refs_missing": missing[:50]})


@bp.route("/generate", methods=["POST"])
def generate():
    if kicad.is_running():
        return jsonify({"ok": False, "error": "Un job est déjà en cours."})
    ok, msg = kicad.check_jlc2kicadlib()
    if not ok:
        return jsonify({"ok": False, "error": msg}), 400
    refs = comp_model.all_lcsc_refs()
    if not refs:
        return jsonify({"ok": False, "error": "Aucune référence LCSC dans le stock."})
    try:
        delay = float(request.json.get("delay", 2.0)) if request.is_json else 2.0
    except (ValueError, TypeError):
        delay = 2.0
    delay = max(0.5, min(delay, 10.0))
    if not kicad.start_job(refs, _kicad_dir(), delay=delay, prefix=_prefix()):
        return jsonify({"ok": False, "error": "Job déjà en cours."})
    return jsonify({"ok": True, "total": len(refs), "delay": delay})


@bp.route("/generate-one", methods=["POST"])
def generate_one():
    if kicad.is_running():
        return jsonify({"ok": False, "error": "Un job KiCad est déjà en cours — réessaie dans un instant."})
    ok, msg = kicad.check_jlc2kicadlib()
    if not ok:
        return jsonify({"ok": False, "error": msg}), 400
    data = request.get_json(silent=True) or {}
    ref = str(data.get("lcsc_ref", "")).strip().upper()
    if not re.match(r"^C\d+$", ref):
        return jsonify({"ok": False, "error": f"Format invalide : {ref!r} — attendu Cxxxxx."}), 400
    if not kicad.start_job([ref], _kicad_dir(), delay=0.5, prefix=_prefix()):
        return jsonify({"ok": False, "error": "Job déjà en cours."})
    return jsonify({"ok": True, "lcsc_ref": ref, "total": 1})


@bp.route("/status")
def status():
    state = kicad.get_state()
    return jsonify({
        "running": state["running"], "done": state["done"], "total": state["total"],
        "current": state["current"], "ref": state["ref"],
        "log": state["log"][-100:], "stats": kicad.get_library_stats(_kicad_dir()),
    })


@bp.route("/merge", methods=["POST"])
def merge():
    prefix = _prefix()
    data = request.get_json(silent=True) or {}
    skip = bool(data.get("skip_existing", False))
    kdir = _kicad_dir()
    stats = kicad.merge_symbols(kdir, prefix=prefix, skip_existing=skip)
    if not stats:
        return jsonify({"ok": False, "error": "Aucun fichier .kicad_sym trouvé — génère d'abord des composants."})
    fp_stats = kicad.merge_footprints(kdir, prefix=prefix, skip_existing=skip)
    detail = [{"category": c, "n": n} for c, n in sorted(stats.items()) if n >= 0]
    return jsonify({"ok": True, "added": sum(n for n in stats.values() if n > 0),
                    "categories": detail, "fp_stats": fp_stats})


@bp.route("/detect")
def detect():
    return jsonify(kicad.detect_kicad_tables())


@bp.route("/register", methods=["POST"])
def register():
    prefix = _prefix()
    kdir = _kicad_dir()
    kicad.merge_footprints(kdir, prefix=prefix)  # s'assure que les .pretty existent
    reg = kicad.register_in_kicad(kdir, prefix=prefix)
    reg_fp = kicad.register_footprints_in_kicad(kdir, prefix=prefix)
    ok = reg.get("ok") or reg_fp.get("ok")
    return jsonify({"ok": ok, "symbols": reg, "footprints": reg_fp}), 200 if ok else 500


@bp.route("/download")
def download():
    kdir = _kicad_dir()
    if not os.path.isdir(kdir) or not os.listdir(kdir):
        return jsonify({"error": "Aucune librairie générée."}), 404
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, _dirs, files in os.walk(kdir):
            for fname in files:
                full = os.path.join(root, fname)
                zf.write(full, os.path.relpath(full, kdir))
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name="stockelec_kicad.zip",
                     mimetype="application/zip")


@bp.route("/component/<lcsc_ref>.zip")
def download_component_zip(lcsc_ref):
    kdir = _kicad_dir()
    ref = lcsc_ref.strip().upper()
    files = kicad.component_kicad_files(ref, kdir)
    if not files:
        return jsonify({"error": f"Aucun fichier KiCad pour {ref}."}), 404
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for fpath in files:
            zf.write(fpath, os.path.relpath(fpath, kdir))
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"kicad_{ref}.zip",
                     mimetype="application/zip")


@bp.route("/file/<lcsc_ref>/<file_type>")
def download_file(lcsc_ref, file_type):
    if file_type not in ("symbol", "footprint", "model3d"):
        return jsonify({"error": "Type invalide"}), 400
    st = kicad.get_component_kicad_status(lcsc_ref.strip().upper(), _kicad_dir())
    path = st["paths"].get(file_type)
    if not path or not os.path.isfile(path):
        return jsonify({"error": "Fichier introuvable"}), 404
    return send_file(path, as_attachment=True, download_name=os.path.basename(path))


@bp.route("/component-file/<int:component_id>/<file_type>")
def download_component_file(component_id, file_type):
    """Équivalent de /file/<lcsc_ref>/<file_type>, mais indexé par composant —
    pour les pièces sans référence LCSC (fichiers KiCad ajoutés manuellement)."""
    if file_type not in ("symbol", "footprint", "model3d"):
        return jsonify({"error": "Type invalide"}), 400
    component = comp_model.get(component_id)
    if not component:
        return jsonify({"error": "Composant introuvable"}), 404
    st = kicad.get_component_kicad_status(component["lcsc_part_number"] or "", _kicad_dir(),
                                          component_id=component_id)
    path = st["paths"].get(file_type)
    if not path or not os.path.isfile(path):
        return jsonify({"error": "Fichier introuvable"}), 404
    return send_file(path, as_attachment=True, download_name=os.path.basename(path))


@bp.route("/component-file/<int:component_id>.zip")
def download_component_zip_by_id(component_id):
    """Équivalent de /component/<lcsc_ref>.zip, indexé par composant."""
    component = comp_model.get(component_id)
    if not component:
        return jsonify({"error": "Composant introuvable"}), 404
    kdir = _kicad_dir()
    files = kicad.component_kicad_files(component["lcsc_part_number"] or "", kdir, component_id=component_id)
    if not files:
        return jsonify({"error": "Aucun fichier KiCad pour ce composant."}), 404
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for fpath in files:
            zf.write(fpath, os.path.relpath(fpath, kdir))
    buf.seek(0)
    return send_file(buf, as_attachment=True, download_name=f"kicad_component_{component_id}.zip",
                     mimetype="application/zip")


_ALLOWED = {".kicad_sym": "symbol", ".kicad_mod": "footprint", ".step": "model_3d", ".stp": "model_3d", ".wrl": "model_3d"}


def _comp_dir(component, kdir):
    ref = component["lcsc_part_number"] or ""
    existing = glob.glob(os.path.join(kdir, "*", f"*_{ref}")) if ref else []
    if existing:
        return existing[0]
    category = component["category_path"] or "Unclassified"
    leaf = category.split(" / ")[-1].strip()
    mpn = component["mpn"] or ref or f"component_{component['id']}"
    suffix = f"_{ref}" if ref else f"_id{component['id']}"
    dest = os.path.join(kdir, kicad._safe_name(leaf), f"{kicad._safe_name(mpn)}{suffix}")
    os.makedirs(dest, exist_ok=True)
    return dest


@bp.route("/upload/<int:component_id>", methods=["POST"])
def upload(component_id):
    component = comp_model.get(component_id)
    if not component:
        return jsonify({"ok": False, "error": "Composant introuvable"}), 404
    f = request.files.get("kicad_file")
    if not f or not f.filename:
        return jsonify({"ok": False, "error": "Aucun fichier reçu"}), 400
    filename = secure_filename(f.filename)
    if not filename:
        return jsonify({"ok": False, "error": "Nom de fichier invalide"}), 400
    ext = next((e for e in _ALLOWED if filename.lower().endswith(e)), "")
    if not ext:
        return jsonify({"ok": False, "error": f"Extension non supportée. Acceptés : {', '.join(_ALLOWED)}"}), 400
    kdir = _kicad_dir()
    comp_dir = _comp_dir(component, kdir)
    file_type = _ALLOWED[ext]
    # Plusieurs fichiers du même type peuvent coexister (ex. un modèle 3D par
    # couleur de LED) — on ne supprime plus les autres fichiers du même type,
    # seul un fichier de même nom exact est remplacé (via f.save() ci-dessous).
    f.save(os.path.join(comp_dir, filename))
    st = kicad.get_component_kicad_status(component["lcsc_part_number"] or "", kdir)
    return jsonify({"ok": True, "file_type": file_type, "filename": filename,
                    "status": {k: st.get(k, False) for k in ("symbol", "footprint", "model_3d")}})


@bp.route("/upload/<int:component_id>/delete", methods=["POST"])
def delete_file(component_id):
    component = comp_model.get(component_id)
    if not component:
        return jsonify({"ok": False, "error": "Composant introuvable"}), 404
    data = request.get_json(silent=True) or {}
    file_type = data.get("file_type", "")
    if file_type not in ("symbol", "footprint", "model_3d"):
        return jsonify({"ok": False, "error": "file_type invalide"}), 400
    kdir = _kicad_dir()
    ref = component["lcsc_part_number"] or ""
    existing = glob.glob(os.path.join(kdir, "*", f"*_{ref}")) if ref else []
    if not existing:
        return jsonify({"ok": False, "error": "Dossier KiCad introuvable"}), 404
    exts = {"symbol": [".kicad_sym"], "footprint": [".kicad_mod"], "model_3d": [".step", ".stp", ".wrl"]}[file_type]
    deleted = []
    for e in exts:
        for fl in glob.glob(os.path.join(existing[0], f"*{e}")):
            try:
                os.remove(fl)
                deleted.append(os.path.basename(fl))
            except OSError:
                pass
    st = kicad.get_component_kicad_status(ref, kdir)
    return jsonify({"ok": bool(deleted), "deleted": deleted,
                    "status": {k: st.get(k, False) for k in ("symbol", "footprint", "model_3d")}})


@bp.route("/cad/<int:component_id>/<view>.svg")
def cad_svg(component_id, view):
    """Brochage ou empreinte en SVG autonome (ouverture en grand depuis la fiche)."""
    if view not in ("pinout", "footprint"):
        abort(404)
    row = comp_model.get(component_id)
    if row is None:
        abort(404)
    status = kicad.get_component_kicad_status(row["lcsc_part_number"], _kicad_dir(), component_id=component_id)
    cad = cad_preview.render_component(status["paths"], row["mpn"] or "")
    svg = (cad or {}).get(view)
    if not svg:
        abort(404)
    # fond sombre + largeur libre pour l'affichage plein onglet
    svg = svg.replace('style="width:100%;', 'style="background:#101318;width:100%;', 1)
    return Response(svg, mimetype="image/svg+xml")
