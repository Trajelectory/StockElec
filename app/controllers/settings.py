"""Page Réglages : vue d'ensemble, réglages enregistrés champ par champ, tests des
intégrations, catégories, sauvegarde et maintenance."""
import json
import os
from datetime import datetime

from flask import Blueprint, render_template, request, current_app, jsonify, send_file, after_this_request

from app.models import settings as settings_model
from app.models import category as cat_model
from app.models import label_model
from app.models import project as proj_model
from app.models import leds as led_model
from app.controllers.leds import sync as led_sync
from app.services import voice as voice_service
from app.controllers.stream import GROUPS as WIDGET_GROUPS, WIDGETS
from app.services.suppliers import registry
from app.services import colors as color_service
from app.services import folder_dialog
from app.services import tracking
from app.services import backup as backup_service
from app.services import system_info

bp = Blueprint("settings", __name__)

SECRETS = {"track17_api_key", "trackingmore_api_key",
           *(field for s in registry.API_SUPPLIERS for field, _ in s.api.SETTINGS["fields"])}


# ───────── Lecture ─────────
def _kicad_dir():
    from app.services import kicad
    return kicad.resolve_dir(current_app.config["INSTANCE_DIR"])


def _kicad_counts():
    from app.models import component as comp_model
    from app.services import kicad
    refs = comp_model.all_lcsc_refs()
    try:
        missing = len(kicad.get_missing_kicad_refs(_kicad_dir(), refs))
    except Exception:
        missing = 0
    return {"total": len(refs), "done": len(refs) - missing, "missing": missing}


def _enrich_counts():
    from app.services import enrich as enrich_svc
    try:
        return enrich_svc.counts(current_app.config["MEDIA_DIR"])
    except Exception:
        return {"n_to_enrich": 0, "n_no_easyeda": 0, "n_crossref": 0}


def _cat_rows():
    """Arbre aplati pour la liste des catégories (profondeur, couleur, total du sous-arbre)."""
    out = []

    def walk(nodes, depth):
        for c in nodes:
            out.append({"id": c["id"], "name": c["name"], "full_path": c["full_path"], "depth": depth,
                        "n": c["total"], "color": color_service.category_color(c["full_path"]),
                        "custom": c["id"] < 0, "has_kids": bool(c["children"])})
            walk(c["children"], depth + 1)
    walk(cat_model.tree(), 0)
    return out


def _services():
    suppliers = [{"key": s.key, "short": s.short, "color": s.color, "name": s.name, "active": s.enabled(),
                  **{k: s.api.SETTINGS[k] for k in ("desc", "fields", "help_url", "help")}}
                 for s in registry.API_SUPPLIERS]
    return [
        *suppliers,
        {"key": "tracking", "short": "📦", "color": "#ebbb6f", "name": "Suivi de colis", "active": tracking.enabled(),
         "desc": "Avancement des commandes mis à jour tout seul (17TRACK ou TrackingMore).",
         "fields": [("track17_api_key", "Clé 17TRACK"), ("trackingmore_api_key", "Clé TrackingMore")],
         "help_url": "https://api.17track.net/", "provider": settings_model.get("track_provider", ""),
         "help": "Sans clé, chaque commande garde son lien vers 17track pour suivre à la main."},
    ]


@bp.route("/settings")
def index():
    cfg = current_app.config
    enr = _enrich_counts()
    kc = _kicad_counts()
    cats = _cat_rows()
    services = _services()
    for s in services:
        s["set"] = {k: bool(settings_model.get(k)) for k, _ in s["fields"]}
    base_url = settings_model.get("base_url", "")
    poppler_path = settings_model.get("poppler_path", "")
    poppler_ok, poppler_txt = system_info.poppler_status(poppler_path)
    counts = system_info.counts()
    db_size = os.path.getsize(cfg["DATABASE"]) if os.path.exists(cfg["DATABASE"]) else 0
    files_size = sum(system_info.dir_size(os.path.join(cfg["INSTANCE_DIR"], d)) for d in ("media", "projects"))
    last = settings_model.get("backup_last_at", "")
    models = label_model.all_models()
    lan = system_info.lan_ip()
    projects = [p for p in proj_model.list_all() if p["status"] != "archived"]
    leds = {"bri": led_model.brightness(), "bri_min": led_model.BRI[2], "bri_max": led_model.BRI[3],
            "nf": led_model.leds_par_facade(), "nf_max": led_model.NF[3], "enabled": led_model.enabled()}
    voix_nom = settings_model.get("voix_modele", voice_service.MODELE_DEFAUT)
    voix = {"modele": voix_nom, "modeles": voice_service.MODELES, "installe": voice_service.installe()}
    return render_template(
        "settings/index.html", leds=leds, voix=voix, widgets=WIDGETS, widget_groups=WIDGET_GROUPS, obs_projects=projects, host_url=request.host_url.rstrip("/"), dmm_port=settings_model.get("dmm_port", ""),
        enr=enr, kc=kc, cats=cats, services=services, counts=counts,
        n_complete_pct=round(100 * (1 - enr["n_to_enrich"] / counts["components"])) if counts["components"] else 100,
        base_url=base_url, url_check=system_info.check_base_url(base_url),
        detected_url=f"http://{lan}:{request.host.split(':')[1] if ':' in request.host else '80'}" if lan else "",
        poppler_path=poppler_path, poppler_ok=poppler_ok, poppler_txt=poppler_txt,
        kicad_prefix=settings_model.get("kicad_prefix", "StockElec_"), kicad_dir=settings_model.get("kicad_dir", ""),
        default_kicad_dir=os.path.join(cfg["INSTANCE_DIR"], "kicad"),
        db_size=system_info.human(db_size), files_size=system_info.human(files_size),
        full_size=system_info.human(db_size + files_size),
        backup_last=last, backup_last_txt=_ago(last), backup_auto=settings_model.get("backup_auto", "") == "1",
        backup_dir=settings_model.get("backup_dir", ""), default_backup_dir=os.path.join(cfg["INSTANCE_DIR"], "backups"),
        categories=cat_model.all_tree(),
        label_models=models, label_defaults=label_model.get_defaults(), label_usages=label_model.USAGES,
        diagnostic=system_info.diagnostic(cfg["DATABASE"], [poppler_txt, f"KiCad : {kc['done']} / {kc['total']} générés · dossier {_kicad_dir()}"]),
        folder_dialog=folder_dialog.available() if request.host.split(":")[0] in ("127.0.0.1", "localhost") else False,
    )


def _ago(iso):
    if not iso:
        return ""
    try:
        d = datetime.fromisoformat(iso)
    except ValueError:
        return iso
    days = (datetime.now().date() - d.date()).days
    return "aujourd'hui" if days == 0 else ("hier" if days == 1 else f"il y a {days} jours")


@bp.route("/settings/qr.svg")
def qr_preview():
    """QR de test : l'adresse réglée, pour vérifier depuis le téléphone qu'elle répond."""
    from flask import Response
    from app.services.qr_generator import generate_qr_svg
    url = settings_model.get("base_url", "") or request.host_url
    return Response(generate_qr_svg(url), mimetype="image/svg+xml", headers={"Cache-Control": "no-store"})


# ───────── Enregistrement champ par champ ─────────
def _writable_dir(raw):
    path = os.path.abspath(os.path.expanduser(raw))
    os.makedirs(path, exist_ok=True)
    probe = os.path.join(path, ".stockelec_write_test")
    with open(probe, "w") as fh:
        fh.write("ok")
    os.remove(probe)
    return path


@bp.route("/settings/field", methods=["POST"])
def save_field():
    """Enregistre un réglage. Renvoie {ok, value, level, msg} ; level sert à colorer l'indication."""
    data = request.get_json(silent=True) or {}
    key, value = data.get("key"), str(data.get("value") or "").strip()

    if key in SECRETS:
        if not value:
            return jsonify({"ok": False, "level": "warn", "msg": "Vide : la clé enregistrée est conservée."})
        settings_model.set(key, value)
        return jsonify({"ok": True, "level": "ok", "msg": "Clé enregistrée.", "value": ""})

    if key == "base_url":
        value = value.rstrip("/")
        settings_model.set(key, value)
        level, msg = system_info.check_base_url(value)
        return jsonify({"ok": True, "level": level, "msg": msg, "value": value})

    if key == "poppler_path":
        if value:
            path = os.path.abspath(os.path.expanduser(value))
            ok, txt = system_info.poppler_status(path)
            if not ok:
                return jsonify({"ok": False, "level": "err", "msg": f"{txt}. Réglage non modifié."})
            settings_model.set(key, path)
            return jsonify({"ok": True, "level": "ok", "msg": txt, "value": path})
        settings_model.set(key, "")
        ok, txt = system_info.poppler_status("")
        return jsonify({"ok": True, "level": "ok" if ok else "warn", "msg": txt, "value": ""})

    if key in ("kicad_dir", "backup_dir"):
        if not value:
            settings_model.set(key, "")
            return jsonify({"ok": True, "level": "ok", "msg": "Dossier par défaut.", "value": ""})
        try:
            path = _writable_dir(value)
        except OSError as e:
            return jsonify({"ok": False, "level": "err", "msg": f"Dossier inaccessible en écriture ({e.strerror or e}). Réglage non modifié."})
        settings_model.set(key, path)
        msg = "Dossier enregistré." + (" Les fichiers déjà générés ne sont pas déplacés." if key == "kicad_dir" else "")
        return jsonify({"ok": True, "level": "ok", "msg": msg, "value": path})

    if key == "kicad_prefix":
        value = value or "StockElec_"
        settings_model.set(key, value)
        return jsonify({"ok": True, "level": "ok", "msg": "Enregistré.", "value": value})

    if key == "track_provider" and value in ("", "17track", "trackingmore"):
        settings_model.set(key, value)
        return jsonify({"ok": True, "level": "ok", "msg": "Enregistré.", "value": value})

    if key == "dmm_port":
        value = value.upper() if value.lower().startswith("com") else value
        settings_model.set(key, value)
        return jsonify({"ok": True, "level": "ok", "msg": "Port enregistré." if value else "Détection automatique.", "value": value})

    if key == "voix_modele" and value in voice_service.MODELES:
        settings_model.set(key, value)
        voice_service.etat(value)                   # charge le nouveau modèle en arrière-plan
        return jsonify({"ok": True, "level": "ok", "msg": "Enregistré. Le modèle se charge (téléchargé au premier usage).", "value": value})

    reglage_led = {led_model.BRI[0]: led_model.BRI, led_model.NF[0]: led_model.NF}.get(key)
    if reglage_led:
        v = led_model.ecrire(reglage_led, value)
        if v is None:
            return jsonify({"ok": False, "level": "err", "msg": "Valeur invalide. Réglage non modifié.",
                            "value": str(led_model.lire(reglage_led))})
        led_sync()                                  # appliqué tout de suite aux LED allumées / au nombre de LED envoyé
        msg = "Enregistré." if reglage_led is led_model.BRI else \
            "Enregistré. Règle la longueur de la sortie 1 dans WLED (plan de câblage, page Rangement)."
        return jsonify({"ok": True, "level": "ok", "msg": msg, "value": str(v)})

    if key == "backup_auto":
        settings_model.set(key, "1" if value in ("1", "true", "on") else "")
        if value in ("1", "true", "on"):
            backup_service.auto_backup_if_due(current_app._get_current_object())
        return jsonify({"ok": True, "level": "ok", "msg": "Enregistré.", "value": settings_model.get(key)})

    return jsonify({"ok": False, "level": "err", "msg": "Réglage inconnu."}), 400


@bp.route("/settings/browse", methods=["POST"])
def browse():
    """Sélecteur de dossier natif (seulement quand le navigateur est sur le même PC)."""
    ok, path = folder_dialog.pick_folder((request.get_json(silent=True) or {}).get("initial", ""))
    return jsonify({"ok": ok, "path": path if ok else "", "error": "" if ok else path})


@bp.route("/settings/test/<service>", methods=["POST"])
def test_service(service):
    try:
        sup = registry.get(service)
        if sup and sup.needs_key:
            if not sup.enabled():
                return jsonify({"ok": False, "msg": sup.api.SETTINGS["missing"]})
            sup.api.test()
            return jsonify({"ok": True, "msg": f"Connexion à {sup.name} réussie."})
        if service == "tracking":
            if not tracking.enabled():
                return jsonify({"ok": False, "msg": "Aucune clé de suivi enregistrée."})
            quota = tracking.get_quota()
            if quota:
                return jsonify({"ok": True, "msg": f"{tracking.provider_name()} : connexion réussie · "
                                                   f"{quota.get('remain')} numéros restants sur {quota.get('total')}."})
            return jsonify({"ok": True, "msg": f"Clé {tracking.provider_name()} enregistrée (ce service n'indique pas son quota)."})
    except Exception as e:
        return jsonify({"ok": False, "msg": f"Échec : {e}"})
    return jsonify({"ok": False, "msg": "Service inconnu."}), 400


# ───────── Catégories ─────────
@bp.route("/settings/categories/list")
def categories_list():
    return jsonify({"html": render_template("settings/_cat_rows.html", cats=_cat_rows()),
                    "options": render_template("settings/_cat_options.html", categories=cat_model.all_tree())})


@bp.route("/settings/categories/create", methods=["POST"])
def categories_create():
    data = request.get_json(silent=True) or request.form
    new_id, err = cat_model.create_custom(data.get("name", ""), int(data["parent_id"]) if data.get("parent_id") else None)
    if err and new_id is None:
        return jsonify({"ok": False, "error": err})
    cat = cat_model.get(new_id)
    return jsonify({"ok": True, "id": new_id, "full_path": cat["full_path"], "warning": err})


@bp.route("/settings/categories/<int(signed=True):cat_id>/rename", methods=["POST"])
def categories_rename(cat_id):
    ok, err = cat_model.rename(cat_id, (request.get_json(silent=True) or {}).get("name", ""))
    return jsonify({"ok": ok, "error": err})


@bp.route("/settings/categories/<cat_id>/delete", methods=["POST"])
def categories_delete(cat_id):
    try:
        cat_model.delete(int(cat_id))
    except (TypeError, ValueError):
        return jsonify({"ok": False, "error": "Identifiant invalide."})
    return jsonify({"ok": True})


@bp.route("/settings/categories/prune", methods=["POST"])
def categories_prune():
    n = cat_model.delete_empty()
    return jsonify({"ok": True, "deleted": n})


@bp.route("/settings/categories/color", methods=["POST"])
def categories_color():
    """Une couleur choisie ; vide = revenir à la couleur automatique. reset=true pour tout."""
    data = request.get_json(silent=True) or {}
    try:
        palette = json.loads(settings_model.get("category_colors", "{}") or "{}")
    except ValueError:
        palette = {}
    if data.get("reset"):
        palette = {}
    else:
        path, color = data.get("path", ""), (data.get("color") or "").strip().lower()
        if not path:
            return jsonify({"ok": False}), 400
        if not color or color == color_service.derived(path).lower():
            palette.pop(path, None)
        else:
            palette[path] = color
    settings_model.set("category_colors", json.dumps(palette))
    return jsonify({"ok": True})


# ───────── Sauvegarde & maintenance ─────────
@bp.route("/settings/backup")
def backup_download():
    cfg = current_app.config
    path = backup_service.make_zip(cfg["DATABASE"], cfg["INSTANCE_DIR"], full=request.args.get("full") == "1")
    settings_model.set("backup_last_at", datetime.now().isoformat(timespec="seconds"))

    @after_this_request
    def _cleanup(resp):
        try:
            os.remove(path)
            os.rmdir(os.path.dirname(path))
        except OSError:
            pass
        return resp
    return send_file(path, as_attachment=True, download_name=os.path.basename(path))


@bp.route("/settings/wipe", methods=["POST"])
def wipe():
    """Vide des groupes de données choisis, après une copie de sécurité de la base.
    Ne touche jamais aux réglages ni aux clés API."""
    from app.models import maintenance
    data = request.get_json(silent=True) or {}
    if (data.get("confirm") or "").strip().upper() != "EFFACER":
        return jsonify({"ok": False, "error": "Tape EFFACER pour confirmer."}), 400
    allowed = {"inventory", "projects", "storage", "categories"}
    parts = [p for p in (data.get("parts") or []) if p in allowed]
    if not parts:
        return jsonify({"ok": False, "error": "Aucune donnée sélectionnée."}), 400
    cfg = current_app.config
    try:
        safety = backup_service.snapshot(cfg["DATABASE"], os.path.join(cfg["INSTANCE_DIR"], "backups"), label="avant-effacement")
    except Exception as e:
        return jsonify({"ok": False, "error": f"Copie de sécurité impossible ({e}) : rien n'a été effacé."}), 500
    done = maintenance.wipe(parts)
    summary = ", ".join(f"{v} {k}" for k, v in done.items() if v) or "rien à supprimer"
    return jsonify({"ok": True, "done": done, "summary": summary, "backup": safety})
