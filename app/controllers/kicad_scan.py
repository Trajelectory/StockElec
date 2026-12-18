"""Projets KiCad détectés : import des projets trouvés sur le disque, suivi de leurs changements.

Page /projects/kicad. Le lien projet ↔ schéma est `projects.kicad_sch` (le même que le
copilote) : un projet importé ici s'ouvre aussi dans le copilote, et inversement.
"""
import csv
import hashlib
import io
import os
import shutil
import threading
from datetime import datetime

from flask import Blueprint, render_template, request, jsonify, url_for, current_app, send_file, abort, Response, flash

from app.models import kicad_copilot as kc
from app.models import kicad_scan as scan_model
from app.models import project as proj_model
from app.models import settings as settings_model
from app.database import get_db
from app.services import block_parts, kicad_live, kicad_netlist, kicad_render
from app.services import kicad_scan as scan

bp = Blueprint("kicad_scan", __name__, url_prefix="/projects/kicad")

ROOTS_KEY = "kicad_scan_roots"
VIEW_KEY = "kicad_render_view"
_render_slots = threading.Semaphore(2)      # pas plus de 2 kicad-cli en même temps
ORDER = {"new": 0, "mod": 1, "err": 2, "ok": 3, "ign": 4}


def _roots():
    return [r.strip() for r in (settings_model.get(ROOTS_KEY, "") or "").splitlines() if r.strip()]


def _key(path):
    return os.path.normcase(os.path.abspath(path))


def _norm_name(s):
    """« Controller_LED », « controller led » et « Controller-LED » donnent la même clé."""
    return "".join(ch for ch in (s or "").casefold() if ch.isalnum())


def _bom_lines(parts):
    """Lignes de BOM StockElec à partir des groupes analysés (comme le copilote)."""
    return [{"designator": ", ".join(x["refs"]), "value": x["value"],
             "package": x["package"] or x["footprint"].split(":")[-1], "mpn": x["mpn"],
             "lcsc": x["lcsc"] or x.get("stock_lcsc") or "", "quantity": x["count"],
             "component_id": x["component_id"], "comment": "import KiCad"} for x in parts]


def _coverage(parts):
    ok = sum(1 for p in parts if p["state"] in ("ok", "low"))
    short = sum(1 for p in parts if p["state"] in ("short", "out"))
    new = sum(1 for p in parts if p["state"] == "new")
    n = len(parts) or 1
    return {"lines": len(parts), "ok": ok, "short": short, "new": new,
            "pct": round(100 * ok / n), "w_ok": 100 * ok / n, "w_short": 100 * short / n, "w_new": 100 * new / n}


def _bom_refs(pid):
    refs = set()
    for line in proj_model.bom(pid):
        refs |= {r.strip() for r in (line["designator"] or "").split(",") if r.strip()}
    return refs


def _change_view(changes, now, prev):
    out = []
    for c in changes:
        refs = c["refs"]
        shown = " ".join(refs[:6]) + (f" +{len(refs) - 6}" if len(refs) > 6 else "")
        if c["sign"] == "+":
            out.append({"sign": "+", "refs": shown, "text": now[refs[0]].get("label") or now[refs[0]].get("value")})
        elif c["sign"] == "-":
            out.append({"sign": "-", "refs": shown, "text": c.get("label") or ""})
        else:
            out.append({"sign": "~", "refs": shown,
                        "text": " · ".join(f"{w['field']} {w['from']} → {w['to']}" for w in c["what"])})
    return out


def _analyse(sch, linked):
    """Tout ce que la page affiche pour un schéma trouvé."""
    data = kicad_live.load(sch)
    tb = scan.title_block(sch)
    rev = tb["rev"] or scan.rev_from_name(sch)
    folder = os.path.basename(os.path.dirname(sch))
    name = tb["title"] or os.path.splitext(os.path.basename(sch))[0]
    row = {"path": sch, "key": _key(sch), "name": name, "file": os.path.basename(sch), "folder": folder,
           "rev": rev, "rev_src": "cartouche" if tb["rev"] else ("nom" if rev else ""), "tb": tb,
           "error": data.get("error"), "linked": linked, "parts": [], "cov": None}
    if data.get("error") or not os.path.isfile(sch):
        row["error"] = row["error"] or "schéma introuvable"
        return row, None
    symbols = kc.apply(linked["id"], data["symbols"]) if linked else data["symbols"]
    parts = block_parts.stock_parts(symbols)
    row["parts"] = parts
    row["cov"] = _coverage(parts)
    row["sig"] = data.get("sig") or ""
    pcb = scan.pcb_info(sch)
    row["pcb"] = pcb
    row["gerbers"] = scan.has_gerbers(sch)
    row["git"] = scan.git_remote(sch)
    row["mtime"] = scan.last_change(sch)
    row["mtime_txt"] = datetime.fromtimestamp(row["mtime"]).strftime("%d/%m/%Y %H:%M") if row["mtime"] else ""
    row["status"], row["status_why"] = scan.suggest_status(bool(pcb), row["gerbers"], row["mtime"])
    return row, kicad_live.snapshot(parts)


def _rows():
    projects = proj_model.list_all()
    by_sch = {_key(p["kicad_sch"]): p for p in projects if p["kicad_sch"]}
    by_name = {}
    for p in projects:
        if not p["kicad_sch"] and (p["kind"] or "board") != "system":
            by_name.setdefault(_norm_name(p["name"]), p)
    saved = scan_model.all_rows()
    rows = []
    for sch in scan.find_projects(_roots()):
        k = _key(sch)
        linked = by_sch.get(k)
        row, now = _analyse(sch, linked)
        srow = saved.get(k)
        row["ignored"] = bool(srow and srow["ignored"])
        row["changes"], row["note"] = [], ""
        if row["ignored"]:
            row["state"] = "ign"
        elif row["error"]:
            row["state"] = "err"
        elif linked:
            prev = scan_model.imported_refs(srow)
            if prev is None:
                bom = _bom_refs(linked["id"])
                if bom and bom == set(now):
                    scan_model.save_import(sch, row["sig"], now)       # déjà à jour (BOM reprise par le copilote)
                    row["state"] = "ok"
                else:
                    row["state"] = "mod"
                    row["note"] = ("Ce projet n'a pas encore de BOM." if not bom else
                                   f"BOM jamais reprise d'ici : {len(set(now) - bom)} référence(s) en plus, "
                                   f"{len(bom - set(now))} en moins par rapport à la BOM actuelle.")
            else:
                changes = kicad_live.diff(prev, now)
                row["changes"] = _change_view(changes, now, prev)
                row["state"] = "mod" if changes else "ok"
            row["rev_changed"] = bool(row["rev"]) and (linked["revision"] or "") != row["rev"]
            row["auto_cover"] = _auto_cover_row(linked["id"]) is not None
            row["is_cover"] = _is_cover(linked["id"])
            row["has_cover"] = proj_model.cover(linked["id"]) is not None
        else:
            row["state"] = "new"
            cand = (by_name.get(_norm_name(row["name"])) or by_name.get(_norm_name(row["folder"]))
                    or by_name.get(_norm_name(os.path.splitext(row["file"])[0])))
            row["suggest"] = cand
        rows.append(row)
    rows.sort(key=lambda r: (ORDER[r["state"]], r["name"].lower()))
    return rows


# ───────── Aperçu 3D (kicad-cli pcb render) ─────────
def _view():
    v = settings_model.get(VIEW_KEY, "top")
    return v if v in kicad_render.VIEWS else "top"


def _cli():
    return kicad_netlist.find_cli(settings_model.get("kicad_cli_path", ""))


def _thumb(sch):
    """(chemin du PNG à jour, erreur). Rendu seulement si le PCB a changé depuis la dernière fois."""
    pcb = os.path.splitext(sch)[0] + ".kicad_pcb"
    if not os.path.isfile(pcb):
        return None, "pas de PCB"
    d = os.path.join(current_app.config["INSTANCE_DIR"], "kicad_thumbs")
    out = os.path.join(d, hashlib.sha1(_key(sch).encode()).hexdigest()[:16] + f"_{_view()}.png")
    if os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(pcb):
        return out, None
    with _render_slots:
        if os.path.isfile(out) and os.path.getmtime(out) >= os.path.getmtime(pcb):
            return out, None
        ok, err = kicad_render.render(_cli(), pcb, out, _view())
    return (out, None) if ok else (None, err)


def _auto_cover_row(pid):
    return get_db().execute("SELECT * FROM project_files WHERE project_id=? AND filename=?",
                            (pid, kicad_render.FILENAME)).fetchone()


def _set_cover(pid, sch, make_first=False):
    """Copie l'aperçu dans les pièces jointes du projet (photo). (ok, erreur)."""
    png, err = _thumb(sch)
    if not png:
        return False, err
    pdir = os.path.join(current_app.config.get("PROJECTS_DIR", os.path.join(current_app.config["INSTANCE_DIR"], "projects")), str(pid))
    os.makedirs(pdir, exist_ok=True)
    dest = os.path.join(pdir, f"photo_{kicad_render.FILENAME}")
    shutil.copyfile(png, dest)
    row = _auto_cover_row(pid)
    db = get_db()
    if row is None:
        proj_model.add_file(pid, "photo", kicad_render.FILENAME, dest, os.path.getsize(dest))
        row = _auto_cover_row(pid)
    else:
        db.execute("UPDATE project_files SET path=?, size=? WHERE id=?", (dest, os.path.getsize(dest), row["id"]))
    if make_first:      # la couverture est la plus ancienne image du projet
        db.execute("UPDATE project_files SET created_at='1970-01-01 00:00:00' WHERE id=?", (row["id"],))
    db.commit()
    return True, None


def _is_cover(pid):
    c = proj_model.cover(pid)
    return bool(c and c["filename"] == kicad_render.FILENAME)


@bp.route("/thumb")
def thumb():
    path = request.args.get("path", "")
    sch = next((s for s in scan.find_projects(_roots()) if _key(s) == _key(path)), None)
    if not sch:
        abort(404)
    png, err = _thumb(sch)
    if not png:
        return Response(err or "", status=404, mimetype="text/plain")
    return send_file(png, mimetype="image/png", max_age=0)


@bp.route("/cover", methods=["POST"])
def cover():
    data = request.get_json(silent=True) or {}
    row, _ = _find(data.get("path"))
    if row is None or not row["linked"]:
        return jsonify({"ok": False, "error": "Schéma non lié à un projet."})
    ok, err = _set_cover(row["linked"]["id"], row["path"], make_first=True)
    if ok:
        proj_model.log(row["linked"]["id"], "file", "Aperçu 3D de la carte généré depuis KiCad (couverture)")
    return jsonify({"ok": ok, "error": err or ""})


@bp.route("/")
def page():
    if request.args.get("rescan"):
        scan.clear_cache()
    roots = _roots()
    rows = _rows() if roots else []
    counts = {s: sum(1 for r in rows if r["state"] == s) for s in ORDER}
    free = [p for p in proj_model.list_all() if not p["kicad_sch"] and (p["kind"] or "board") != "system"]
    from app.models import system as sys_model
    return render_template("projects/kicad_scan.html", rows=rows, groups=_groups(rows), roles=sys_model.ROLES, roots="\n".join(roots), counts=counts,
                           total=len(rows), statuses=proj_model.STATUSES, status_names=dict(proj_model.STATUSES),
                           free_projects=free, view=_view(), views=kicad_render.VIEWS, cli=_cli() or "",
                           folder_dialog=request.host.split(":")[0] in ("127.0.0.1", "localhost"))


@bp.route("/roots", methods=["POST"])
def save_roots():
    raw = (request.get_json(silent=True) or {}).get("roots", "")
    roots = [r.strip().strip('"') for r in raw.splitlines() if r.strip()]
    missing = [r for r in roots if not os.path.isdir(os.path.expanduser(r))]
    settings_model.set(ROOTS_KEY, "\n".join(roots))
    view = (request.get_json(silent=True) or {}).get("view")
    if view in kicad_render.VIEWS:
        settings_model.set(VIEW_KEY, view)
    return jsonify({"ok": True, "missing": missing})


def _find(path):
    """Ligne analysée d'un schéma de la liste (sécurité : seulement un schéma réellement trouvé)."""
    k = _key(path or "")
    for sch in scan.find_projects(_roots()):
        if _key(sch) == k:
            linked = next((p for p in proj_model.list_all() if p["kicad_sch"] and _key(p["kicad_sch"]) == k), None)
            return _analyse(sch, linked)
    return None, None


def _archive_bom(pid, rev):
    """Garde la BOM actuelle en pièce jointe CSV avant de la remplacer (changement de révision)."""
    lines = proj_model.bom(pid)
    if not lines:
        return False
    buf = io.StringIO()
    w = csv.writer(buf, delimiter=";")
    w.writerow(["Designator", "Value", "Package", "MPN", "LCSC", "Quantity"])
    for l in lines:
        w.writerow([l["designator"], l["value"], l["package"], l["mpn"], l["lcsc"], l["quantity"]])
    pdir = os.path.join(current_app.config.get("PROJECTS_DIR", os.path.join(current_app.config["INSTANCE_DIR"], "projects")), str(pid))
    os.makedirs(pdir, exist_ok=True)
    safe = "".join(c if c.isalnum() or c in "-_." else "_" for c in (rev or "precedente"))
    fname = f"BOM_rev_{safe}.csv"
    dest = os.path.join(pdir, f"bom_{fname}")
    with open(dest, "w", encoding="utf-8-sig", newline="") as fh:
        fh.write(buf.getvalue())
    proj_model.add_file(pid, "bom", fname, dest, os.path.getsize(dest))
    return True


@bp.route("/import", methods=["POST"])
def import_project():
    data = request.get_json(silent=True) or {}
    row, now = _find(data.get("path"))
    if row is None:
        return jsonify({"ok": False, "error": "Projet introuvable dans les dossiers suivis."})
    if row["error"]:
        return jsonify({"ok": False, "error": f"Schéma illisible : {row['error']}"})
    if row["linked"]:
        return jsonify({"ok": False, "error": "Ce schéma est déjà lié à un projet."})
    pid, warn = _do_import(row, now, data.get("name"), data.get("status"))
    if warn:
        flash(warn, "warning")
    return jsonify({"ok": True, "url": url_for("projects.detail", project_id=pid), "warning": warn})


def _do_import(row, now, name=None, status=None):
    """Crée le projet d'un schéma trouvé (BOM, révision, aperçu). (pid, avertissement)."""
    status = status if status in dict(proj_model.STATUSES) else row["status"]
    tb = row["tb"]
    desc = " · ".join([c for c in tb["comments"] if c][:3])
    git = row["git"] if row["git"].startswith("http") else ""
    pid = proj_model.create({"name": (name or row["name"]).strip(), "revision": row["rev"],
                             "status": status, "description": desc, "repo_url": git})
    proj_model.set_kicad(pid, row["path"])
    lines = _bom_lines(row["parts"])
    proj_model.set_bom(pid, lines)
    proj_model.log(pid, "create", f"Importé depuis KiCad ({row['file']}, {len(lines)} lignes de BOM)")
    scan_model.save_import(row["path"], row.get("sig"), now)
    warn = ""
    if row.get("pcb"):
        ok, err = _set_cover(pid, row["path"])
        warn = "" if ok else f"Projet importé, mais pas d'aperçu : {err}"
    return pid, warn


# ───────── Projets multi-cartes : plusieurs schémas dans les sous-dossiers d'un même dossier ─────────
def _guess_role(row, i):
    n = (row["folder"] + " " + row["name"]).casefold()
    if any(w in n for w in ("bottom", "dessous", "under", "lower", "bas")):
        return "under"
    if any(w in n for w in ("main", "principal", "mother", "mère", "mere", "top", "base")):
        return "main"
    return "ext"


def _groups(rows):
    """Dossiers qui contiennent au moins 2 schémas trouvés, chacun dans son sous-dossier (ex. « Digital Trainer
    Project/Digital Trainer - Power Supply/… »). Un dossier suivi lui-même n'est jamais un groupe."""
    roots = {_key(os.path.expanduser(r)) for r in _roots()}
    by = {}
    for r in rows:
        if r["state"] in ("ign", "err"):
            continue
        gp = os.path.dirname(os.path.dirname(r["path"]))
        if _key(gp) in roots or not gp:
            continue
        by.setdefault(gp, []).append(r)
    out = []
    for gp, items in sorted(by.items()):
        if len(items) < 2:
            continue
        pids = [it["linked"]["id"] for it in items if it["linked"]]
        parents = {it["linked"]["parent_id"] for it in items if it["linked"]}
        if len(pids) == len(items) and len(parents) == 1 and None not in parents:
            continue                                          # déjà regroupés dans un même système
        name = os.path.basename(gp)
        for suffix in (" Project", " project", " Projects", "_project", " Projet"):
            if name.endswith(suffix):
                name = name[: -len(suffix)]
        roles = [_guess_role(it, i) for i, it in enumerate(items)]
        if "main" not in roles:                               # la plus grosse BOM fait la carte principale
            big = max(range(len(items)), key=lambda i: (items[i]["cov"] or {}).get("lines", 0))
            roles[big] = "main"
        elif roles.count("main") > 1:
            first = roles.index("main")
            roles = [r if r != "main" or i == first else "ext" for i, r in enumerate(roles)]
        out.append({"folder": gp, "label": os.path.basename(gp), "name": name, "key": _key(gp),
                    "items": [{"row": it, "role": ro} for it, ro in zip(items, roles)]})
    return out


@bp.route("/group", methods=["POST"])
def create_group():
    """Crée un projet multi-cartes à partir des schémas d'un dossier : importe ceux qui ne le sont pas,
    garde les projets déjà liés (et leur historique), puis les rattache avec leur rôle et leur quantité."""
    from app.models import system as sys_model
    data = request.get_json(silent=True) or {}
    items = data.get("items") or []
    if len(items) < 1:
        return jsonify({"ok": False, "error": "Aucun schéma choisi."})
    found = []
    for it in items:
        row, now = _find(it.get("path"))
        if row is None or row["error"]:
            return jsonify({"ok": False, "error": f"Schéma introuvable ou illisible : {it.get('path')}"})
        found.append((row, now, it))
    sid = sys_model.create((data.get("name") or "Projet multi-cartes").strip())
    warns = []
    for row, now, it in found:
        if row["linked"]:
            pid = row["linked"]["id"]
            if row["linked"]["parent_id"] and row["linked"]["parent_id"] != sid:
                warns.append(f"« {row['linked']['name']} » quitte son ancien regroupement.")
        else:
            pid, w = _do_import(row, now, None, it.get("status"))
            if w:
                warns.append(w)
        try:
            qty = max(1, int(it.get("qty") or 1))
        except (TypeError, ValueError):
            qty = 1
        sys_model.add_board(sid, pid, it.get("role") or "ext", qty)
    proj_model.log(sid, "create", f"Créé depuis le dossier KiCad {os.path.basename(os.path.dirname(os.path.dirname(found[0][0]['path'])))} ({len(found)} cartes)")
    for w in warns:
        flash(w, "warning")
    return jsonify({"ok": True, "url": url_for("projects.detail", project_id=sid, tab="liaisons", suggest=1)})


@bp.route("/link", methods=["POST"])
def link_project():
    data = request.get_json(silent=True) or {}
    row, _ = _find(data.get("path"))
    try:
        pid = int(data.get("project_id"))
    except (TypeError, ValueError):
        pid = None
    p = proj_model.get(pid) if pid else None
    if row is None or p is None:
        return jsonify({"ok": False, "error": "Projet ou schéma introuvable."})
    if p["kicad_sch"] and _key(p["kicad_sch"]) != row["key"]:
        return jsonify({"ok": False, "error": f"« {p['name']} » suit déjà un autre schéma."})
    proj_model.set_kicad(pid, row["path"])
    proj_model.log(pid, "bom", f"Lié au schéma KiCad {row['file']}")
    return jsonify({"ok": True})


@bp.route("/apply", methods=["POST"])
def apply_changes():
    data = request.get_json(silent=True) or {}
    row, now = _find(data.get("path"))
    if row is None or not row["linked"]:
        return jsonify({"ok": False, "error": "Schéma non lié à un projet."})
    if row["error"]:
        return jsonify({"ok": False, "error": f"Schéma illisible : {row['error']}"})
    p = row["linked"]
    pid = p["id"]
    old_rev = p["revision"] or ""
    if row["rev"] and row["rev"] != old_rev:
        kept = bool(old_rev) and _archive_bom(pid, old_rev)
        db_fields = dict(p)
        db_fields["revision"] = row["rev"]
        proj_model.update(pid, db_fields)
        proj_model.log(pid, "revision", f"Révision {old_rev or '—'} → {row['rev']}"
                       + (" (ancienne BOM gardée en pièce jointe)" if kept else ""))
    lines = _bom_lines(row["parts"])
    proj_model.set_bom(pid, lines)
    proj_model.log(pid, "bom", f"BOM reprise du schéma {row['file']} ({len(lines)} lignes)")
    scan_model.save_import(row["path"], row.get("sig"), now)
    if row.get("pcb") and _auto_cover_row(pid) is not None:      # aperçu déjà généré : on le remet à jour
        _set_cover(pid, row["path"])
    return jsonify({"ok": True})


@bp.route("/ignore", methods=["POST"])
def ignore():
    data = request.get_json(silent=True) or {}
    path = data.get("path") or ""
    if not any(_key(s) == _key(path) for s in scan.find_projects(_roots())):
        return jsonify({"ok": False, "error": "Projet introuvable dans les dossiers suivis."})
    scan_model.set_ignored(path, bool(data.get("ignored", True)))
    return jsonify({"ok": True})
