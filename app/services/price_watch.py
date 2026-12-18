"""Veille des prix : chaque nuit (ou à la demande), relève le prix par quantité,
le stock et le cycle de vie de chaque composant chez chacun de ses fournisseurs
(LCSC, et les fournisseurs à clé quand elle est configurée, voir le registre).
Chaque module fournisseur sait lire ses prix (price_check). Les relevés vont dans
price_checks ; les alertes utiles (hausse, rupture, fin de vie) dans
price_alerts.

Une seule vérification à la fois, avec une progression interrogeable, comme
l'enrichissement automatique.
"""
import logging
import os
import threading
import time
from datetime import datetime, timedelta

from app.database import get_db
from app.models import price as price_model
from app.models import settings as settings_model
from app.services.suppliers import registry

logger = logging.getLogger(__name__)

_lock = threading.Lock()
_state = {"running": False, "done": False, "total": 0, "current": 0, "ref": "", "ok": 0, "failed": 0,
          "started_at": "", "trigger": ""}


def get_state():
    with _lock:
        return dict(_state)


def settings():
    g = settings_model.get
    try:
        hour = max(0, min(23, int(g("price_watch_hour", "3") or 3)))
    except ValueError:
        hour = 3
    try:
        threshold = max(1, min(90, int(g("price_watch_threshold", "10") or 10)))
    except ValueError:
        threshold = 10
    return {"enabled": g("price_watch_enabled", "1") != "0", "hour": hour, "threshold": threshold,
            "last": g("price_watch_last", ""), "last_summary": g("price_watch_summary", "")}


# ───────── Vérification ─────────
def _targets():
    """[(component_id, source, réf.)] à vérifier : chaque référence chez un fournisseur interrogeable."""
    cols = ", ".join(s.field for s in registry.SUPPLIERS)
    rows = get_db().execute(f"SELECT id, {cols} FROM components WHERE COALESCE(watch_ignore, 0) = 0").fetchall()
    active = [s for s in registry.SUPPLIERS if s.enabled()]
    out = []
    for r in rows:
        for s in active:
            ref = (r[s.field] or "").strip()
            # un fournisseur à format de référence (LCSC : Cxxxx) n'est interrogé que sur une vraie réf.
            if ref and (s.needs_key or s.api.matches(ref)):
                out.append((r["id"], s.key, ref.upper() if not s.needs_key else ref))
    return out


def start(app, trigger="manual"):
    """Lance une vérification complète en arrière-plan. (ok, erreur)."""
    with _lock:
        if _state["running"]:
            return False, "Une vérification est déjà en cours."
        _state.update({"running": True, "done": False, "total": 0, "current": 0, "ref": "", "ok": 0, "failed": 0,
                       "started_at": datetime.now().isoformat(timespec="seconds"), "trigger": trigger})

    def _run():
        t0 = time.time()
        with app.app_context():
            try:
                targets = _targets()
                with _lock:
                    _state["total"] = len(targets)
                for i, (cid, source, ref) in enumerate(targets):
                    with _lock:
                        _state["current"], _state["ref"] = i + 1, ref
                    try:
                        res = registry.get(source).api.price_check(ref)
                    except Exception as e:  # noqa: BLE001 — un fournisseur qui plante ne doit pas tout arrêter
                        logger.warning("[Veille] %s %s — %s", source, ref, e)
                        res = None
                    if res is None:
                        with _lock:
                            _state["failed"] += 1
                    else:
                        price_model.add_check(cid, source, res)
                        with _lock:
                            _state["ok"] += 1
                    time.sleep(registry.get(source).api.REQUEST_DELAY)
                n_alerts = price_model.build_alerts(settings()["threshold"])
                s = get_state()
                settings_model.set("price_watch_last", datetime.now().isoformat(timespec="seconds"))
                settings_model.set("price_watch_summary",
                                   f"{s['ok']} relevés, {s['failed']} échecs, {n_alerts} alerte(s), {int(time.time() - t0)} s")
            except Exception:  # noqa: BLE001
                logger.exception("[Veille] vérification interrompue")
            finally:
                with _lock:
                    _state["running"], _state["done"], _state["ref"] = False, True, ""

    threading.Thread(target=_run, daemon=True, name="price-watch").start()
    return True, None


# ───────── Planification ─────────
_scheduler_started = False


def _due(cfg, now):
    """À lancer ? Chaque nuit à l'heure choisie, ou au démarrage si la dernière date de plus de 24 h."""
    try:
        last = datetime.fromisoformat(cfg["last"]) if cfg["last"] else None
    except ValueError:
        last = None
    if last is None or now - last > timedelta(hours=26):
        return True
    return now.hour == cfg["hour"] and last.date() < now.date()


def start_scheduler(app):
    """Thread de fond : vérifie toutes les 5 minutes s'il faut lancer la veille."""
    global _scheduler_started
    if _scheduler_started or app.config.get("TESTING") or os.environ.get("STOCKELEC_NO_SCHEDULER"):
        return
    # Sous le rechargeur de Flask, seul le processus enfant fait tourner la planification.
    if app.debug and os.environ.get("WERKZEUG_RUN_MAIN") != "true":
        return
    _scheduler_started = True

    def _loop():
        time.sleep(120)                     # laisse l'appli démarrer tranquillement
        while True:
            try:
                with app.app_context():
                    cfg = settings()
                    if cfg["enabled"] and _due(cfg, datetime.now()):
                        start(app, trigger="auto")
            except Exception:  # noqa: BLE001
                logger.exception("[Veille] planification")
            time.sleep(300)

    threading.Thread(target=_loop, daemon=True, name="price-watch-scheduler").start()
