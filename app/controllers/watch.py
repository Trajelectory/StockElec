"""Veille des prix : alertes de la nuit, variations sur 30 jours, détail d'une pièce."""
from flask import Blueprint, render_template, request, jsonify, current_app, url_for

from app.models import price as price_model
from app.models import settings as settings_model
from app.services import price_watch
from app.services.suppliers import registry

bp = Blueprint("watch", __name__, url_prefix="/veille")

_KIND = {  # icône, ton, titre
    "order": ("!", "warn", "Commande-le maintenant"),
    "up": ("↑", "danger", "Hausse de prix"),
    "down": ("↓", "ok", "Baisse de prix"),
    "eol": ("⚠", "danger", "Fin de vie annoncée"),
    "missing": ("?", "off", "Introuvable chez LCSC"),
}


def _alert_view(a):
    ico, tone, title = _KIND.get(a["kind"], ("·", "off", a["kind"]))
    ref = registry.first_ref(a)[1] or a["mpn"] or ""
    if a["kind"] in ("order", "down"):
        # LCSC en rupture et un autre fournisseur cité dans l'alerte : on prépare la commande chez lui
        vendor = next((s.name for s in registry.API_SUPPLIERS if "rupture" in a["message"] and s.name in a["message"]), "LCSC")
        action = ("Préparer la commande", url_for("orders.new", source="reorder", vendor=vendor))
    else:
        action = ("Ouvrir la fiche", url_for("stock.detail", component_id=a["component_id"]))
    return {"id": a["id"], "cid": a["component_id"], "ico": ico, "tone": tone, "title": title,
            "name": a["description"] or a["mpn"] or "—", "ref": ref, "text": a["message"], "seen": bool(a["seen"]),
            "date": a["created_at"][8:10] + "/" + a["created_at"][5:7], "action": action}


@bp.route("/")
def index():
    cfg = price_watch.settings()
    rows = price_model.variations()
    thr = cfg["threshold"] / 100
    value, series, currency = price_model.valuation()
    first = next((v for v in series if v), None)
    alerts = [_alert_view(a) for a in price_model.alerts()]
    tiles = {
        "value": value, "value_var": (value - first) / first if first else 0, "series": series, "currency": currency,
        "order": sum(1 for a in alerts if a["tone"] == "warn" and not a["seen"]),
        "up": sum(1 for r in rows if r["var"] >= thr), "down": sum(1 for r in rows if r["var"] <= -thr),
        "stable": sum(1 for r in rows if abs(r["var"]) < thr),
        "eol": sum(1 for r in rows if r["lifecycle"]), "eol_used": sum(1 for r in rows if r["lifecycle"] and r["projects"]),
    }
    rows.sort(key=lambda r: -abs(r["var"]))
    return render_template("watch/index.html", fmt_price=price_model.fmt_price, cfg=cfg, rows=rows, tiles=tiles, alerts=alerts,
                           state=price_watch.get_state(), threshold=cfg["threshold"],
                           unseen=sum(1 for a in alerts if not a["seen"]))


@bp.route("/<int:cid>.json")
def detail(cid):
    d = price_model.detail(cid)
    return jsonify(d) if d else (jsonify({"error": "introuvable"}), 404)


@bp.route("/run", methods=["POST"])
def run():
    ok, err = price_watch.start(current_app._get_current_object(), trigger="manual")
    return jsonify({"ok": ok, "error": err})


@bp.route("/status")
def status():
    return jsonify(price_watch.get_state())


@bp.route("/alerts/seen", methods=["POST"])
def seen():
    price_model.mark_seen((request.get_json(silent=True) or {}).get("id"))
    return jsonify({"ok": True})


@bp.route("/ignore/<int:cid>", methods=["POST"])
def ignore(cid):
    price_model.set_ignored(cid, (request.get_json(silent=True) or {}).get("ignored", True))
    return jsonify({"ok": True})


@bp.route("/settings", methods=["POST"])
def save_settings():
    d = request.get_json(silent=True) or {}
    if "enabled" in d:
        settings_model.set("price_watch_enabled", "1" if d["enabled"] else "0")
    for key, lo, hi in (("hour", 0, 23), ("threshold", 1, 90)):
        if key in d:
            try:
                settings_model.set(f"price_watch_{key}", str(max(lo, min(hi, int(d[key])))))
            except (TypeError, ValueError):
                return jsonify({"ok": False, "error": "Valeur invalide."}), 400
    return jsonify({"ok": True, "settings": price_watch.settings()})
