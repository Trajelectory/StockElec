"""Enrichissement automatique en masse.

Deux opérations, lancées en arrière-plan (une seule à la fois) avec progression
pollable, dans le même esprit que le job KiCad :
  - mode "lcsc"    : complète les composants LCSC dont des données manquent.
  - mode "easyeda" : télécharge les aperçus symbole/empreinte EasyEDA manquants.
  - mode "crossref": retrouve les réf. manquantes des fournisseurs à clé (Mouser, DigiKey, TME…) d'après le MPN.
"""
import os
import threading
import time

from app.database import get_db
from app.models import component as comp_model
from app.services import crossref, easyeda
from app.services.suppliers import lcsc, registry

_lock = threading.Lock()
_state = {
    "running": False, "mode": None, "total": 0, "current": 0,
    "ref": "", "ok": 0, "failed": 0, "done": False, "log": [],
}
_LOG_MAX = 300


def get_state():
    with _lock:
        s = dict(_state)
        s["log"] = list(_state["log"])
        return s


def is_running():
    with _lock:
        return _state["running"]


def _log(ref, status, msg):
    with _lock:
        _state["log"].append({"ref": ref, "status": status, "msg": msg})
        if len(_state["log"]) > _LOG_MAX:
            _state["log"] = _state["log"][-_LOG_MAX:]


# ---- Requêtes : que reste-t-il à faire ? ----

def _meta_incomplete(r):
    return not r["description"] or not r["package"] or not r["datasheet_url"] or not r["attributes"]


def _image_missing(image_path, media_dir):
    if not image_path:
        return True
    return not os.path.exists(os.path.join(media_dir, os.path.basename(image_path)))


def lcsc_incomplete(media_dir):
    """Composants LCSC dont des métadonnées manquent OU dont le fichier image
    est absent du disque (chemin en base mais fichier jamais téléchargé)."""
    rows = get_db().execute(
        "SELECT id, lcsc_part_number, description, package, datasheet_url, attributes, image_path "
        "FROM components WHERE lcsc_part_number IS NOT NULL AND lcsc_part_number != '' ORDER BY id").fetchall()
    out = []
    for r in rows:
        if _meta_incomplete(r) or _image_missing(r["image_path"], media_dir):
            out.append((r["id"], r["lcsc_part_number"]))
    return out


def easyeda_missing(media_dir):
    rows = get_db().execute(
        "SELECT id, lcsc_part_number FROM components "
        "WHERE lcsc_part_number IS NOT NULL AND lcsc_part_number != '' ORDER BY id").fetchall()
    out = []
    for r in rows:
        hit = easyeda.cached(r["lcsc_part_number"], media_dir)
        if not hit or not hit.get("symbol"):
            out.append((r["id"], r["lcsc_part_number"]))
    return out


RETRY_DAYS = 30  # une pièce introuvable n'est redemandée qu'après ce délai


def crossref_missing():
    """[(id, mpn, fabricant, [fournisseurs à chercher])] : MPN connu, réf. manquante,
    fournisseur configuré, et pas déjà cherché sans succès récemment."""
    active = [s.key for s in registry.enabled_api_suppliers()]
    if not active:
        return []
    db = get_db()
    recent = {(r["component_id"], r["supplier"]) for r in db.execute(
        "SELECT component_id, supplier FROM crossref_attempts "
        "WHERE status = 'none' AND tried_at > datetime('now', ?)", (f"-{RETRY_DAYS} days",))}
    rows = db.execute(
        f"SELECT id, mpn, manufacturer, {', '.join(crossref.FIELD.values())} FROM components "
        "WHERE mpn IS NOT NULL AND TRIM(mpn) != '' ORDER BY id").fetchall()
    out = []
    for r in rows:
        want = [s for s in active if not r[crossref.FIELD[s]] and (r["id"], s) not in recent]
        if want:
            out.append((r["id"], r["mpn"], r["manufacturer"], want))
    return out


def _record_attempt(cid, supplier, status):
    db = get_db()
    db.execute("INSERT INTO crossref_attempts(component_id, supplier, status) VALUES(?,?,?) "
               "ON CONFLICT(component_id, supplier) DO UPDATE SET status = excluded.status, tried_at = datetime('now')",
               (cid, supplier, status))
    db.commit()


def _run_crossref(items, delay):
    """Boucle du mode crossref. S'arrête après plusieurs erreurs d'affilée (quota, réseau)."""
    names = {s.key: s.name for s in registry.API_SUPPLIERS}
    errors_in_a_row = 0
    for i, (cid, mpn, mfr, want) in enumerate(items):
        with _lock:
            _state["current"] = i + 1
            _state["ref"] = mpn
        res = crossref.lookup(mpn, mfr, want, timeout=20)
        found, parts = {}, []
        for s in want:
            r = res[s]
            if r["status"] == "found":
                found[crossref.FIELD[s]] = r["ref"]
                parts.append(f"{names[s]} {r['ref']}")
            elif r["status"] == "none":
                parts.append(f"{names[s]} introuvable")
            else:
                parts.append(f"{names[s]} erreur")
            if r["status"] in ("found", "none"):
                _record_attempt(cid, s, r["status"])
        if found:
            db = get_db()
            sets = ", ".join(f"{k} = ?" for k in found)
            db.execute(f"UPDATE components SET {sets}, updated_at = datetime('now') WHERE id = ?", (*found.values(), cid))
            db.commit()
        errored = all(res[s]["status"] == "error" for s in want)
        with _lock:
            _state["ok" if not errored else "failed"] += 1
        _log(mpn, "ok" if found else ("err" if errored else "skip"), " · ".join(parts))
        errors_in_a_row = errors_in_a_row + 1 if errored else 0
        if errors_in_a_row >= 5:
            _log("—", "err", "Arrêt : 5 erreurs d'affilée (quota du jour atteint ou fournisseur injoignable). Relance plus tard.")
            break
        time.sleep(delay)


def counts(media_dir):
    return {"n_to_enrich": len(lcsc_incomplete(media_dir)), "n_no_easyeda": len(easyeda_missing(media_dir)),
            "n_crossref": len(crossref_missing())}


# ---- Lancement du job ----

def start(app, mode, media_dir=None, delay=0.6):
    with _lock:
        if _state["running"]:
            return False, "Un traitement est déjà en cours."

    def _run():
        with app.app_context():
            if mode == "lcsc":
                items = lcsc_incomplete(media_dir)
            elif mode == "crossref":
                items = crossref_missing()
            else:
                items = easyeda_missing(media_dir)
            with _lock:
                _state.update({"running": True, "mode": mode, "total": len(items),
                               "current": 0, "ref": "", "ok": 0, "failed": 0, "done": False, "log": []})
            if mode == "crossref":
                _run_crossref(items, max(delay, 1.5))
                items = []
            for i, (cid, ref) in enumerate(items):
                with _lock:
                    _state["current"] = i + 1
                    _state["ref"] = ref
                try:
                    if mode == "lcsc":
                        info = lcsc.fetch(ref)
                        if not info:
                            with _lock:
                                _state["failed"] += 1
                            _log(ref, "err", "LCSC injoignable ou référence introuvable")
                            time.sleep(delay)
                            continue
                        has_img = bool(info.get("image_url"))
                        changed = comp_model.apply_enrichment(cid, info)
                        row = comp_model.get(cid)
                        ip = row["image_path"] if row else None
                        got_img = bool(media_dir and ip and
                                       os.path.exists(os.path.join(media_dir, os.path.basename(ip))))
                        _log(ref, "ok",
                             f"{'enrichi' if changed else 'à jour'} · image "
                             f"{'téléchargée' if got_img else ('absente du flux' if not has_img else 'échec téléchargement')}")
                        with _lock:
                            _state["ok"] += 1
                        time.sleep(delay)
                        continue
                    else:
                        res = easyeda.fetch_and_save(ref, media_dir)
                        got = res and (res.get("symbol") or res.get("footprint"))
                        _log(ref, "ok" if got else "skip", "symbole/empreinte récupérés" if got else "introuvable")
                    with _lock:
                        _state["ok"] += 1
                except Exception as e:  # réseau, parsing… on continue
                    with _lock:
                        _state["failed"] += 1
                    _log(ref, "err", str(e)[:160])
                time.sleep(delay)
            with _lock:
                _state["running"] = False
                _state["done"] = True
                _state["ref"] = ""

    threading.Thread(target=_run, daemon=True).start()
    return True, None
