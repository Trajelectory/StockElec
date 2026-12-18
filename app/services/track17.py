"""Intégration avec l'API 17TRACK (https://api.17track.net) pour le suivi de
colis multi-transporteurs. Détection automatique du transporteur à partir du
numéro de suivi dans la grande majorité des cas.

Deux étapes : `register()` une seule fois par numéro (consomme le quota
gratuit — 200 au total, sans renouvellement mensuel depuis janvier 2026),
puis `get_info()` autant de fois que voulu (gratuit, pas de nouvelle
déduction pour les vérifications répétées).
"""
import requests

from app.models import settings as settings_model

_BASE = "https://api.17track.net/track/v2.2"
_TIMEOUT = 15

# Statuts principaux (voir doc officielle) -> libellé FR pour l'affichage.
STATUS_LABELS_FR = {
    "NotFound": "Introuvable pour l'instant",
    "InfoReceived": "Informations reçues par le transporteur",
    "InTransit": "En transit",
    "Expired": "En transit depuis longtemps (retard probable)",
    "AvailableForPickup": "Disponible en point retrait",
    "OutForDelivery": "En cours de livraison",
    "DeliveryFailure": "Échec de livraison",
    "Delivered": "Livré",
    "Exception": "Incident (retour, douane, perte…)",
}


def enabled():
    return bool(settings_model.get("track17_api_key", "").strip())


def _key():
    return settings_model.get("track17_api_key", "").strip()


def _headers():
    return {"17token": _key(), "Content-Type": "application/json"}


def register(number, carrier=None):
    """Enregistre un numéro de suivi (une seule fois — consomme le quota).
    Renvoie (ok, carrier_code|None, error_message|None)."""
    if not enabled():
        return False, None, "Clé API 17TRACK non configurée (Réglages → Intégrations)."
    payload = [{"number": number}]
    if carrier:
        payload[0]["carrier"] = carrier
    try:
        r = requests.post(f"{_BASE}/register", json=payload, headers=_headers(), timeout=_TIMEOUT)
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        return False, None, f"Erreur réseau : {e}"
    if data.get("code") != 0:
        errs = data.get("data", {}).get("errors", [])
        msg = errs[0]["message"] if errs else "Erreur inconnue."
        return False, None, msg
    accepted = data.get("data", {}).get("accepted", [])
    rejected = data.get("data", {}).get("rejected", [])
    if accepted:
        return True, accepted[0].get("carrier"), None
    if rejected:
        return False, None, rejected[0].get("error", {}).get("message", "Rejeté.")
    return False, None, "Réponse inattendue du service."


def get_info(numbers_with_carrier):
    """numbers_with_carrier : liste de (number, carrier_code|None).
    Renvoie {number: {"status", "sub_status", "event", "event_time", "events": [{time, text, where}],
    "eta", "carrier_name", "error"}}."""
    if not enabled() or not numbers_with_carrier:
        return {}
    payload = [{"number": n, **({"carrier": c} if c else {})} for n, c in numbers_with_carrier]
    try:
        r = requests.post(f"{_BASE}/gettrackinfo", json=payload, headers=_headers(), timeout=_TIMEOUT)
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        return {n: {"error": f"Erreur réseau : {e}"} for n, _ in numbers_with_carrier}
    if data.get("code") != 0:
        errs = data.get("data", {}).get("errors", [])
        msg = errs[0]["message"] if errs else "Erreur inconnue."
        return {n: {"error": msg} for n, _ in numbers_with_carrier}

    out = {}
    for item in data.get("data", {}).get("accepted", []):
        info = item.get("track_info") or {}
        latest_status = info.get("latest_status") or {}
        latest_event = info.get("latest_event") or {}
        providers = (info.get("tracking") or {}).get("providers") or [{}]
        events = [{"time": e.get("time_iso") or "", "text": e.get("description") or "",
                   "where": e.get("location") or ""} for e in (providers[0].get("events") or [])]
        eta = ((info.get("time_metrics") or {}).get("estimated_delivery_date") or {})
        out[item["number"]] = {
            "status": latest_status.get("status"),
            "sub_status": latest_status.get("sub_status"),
            "event": latest_event.get("description"),
            "event_time": latest_event.get("time_iso"),
            "events": events,
            "eta": eta.get("to") or eta.get("from") or "",
            "carrier_name": ((providers[0].get("provider") or {}).get("name")) or "",
            "error": None,
        }
    for item in data.get("data", {}).get("rejected", []):
        out[item["number"]] = {"error": item.get("error", {}).get("message", "Erreur.")}
    return out


def get_quota():
    """Renvoie {"total":, "used":, "remain":} ou None si la clé n'est pas configurée / erreur."""
    if not enabled():
        return None
    try:
        r = requests.post(f"{_BASE}/getquota", json=[], headers=_headers(), timeout=_TIMEOUT)
        data = r.json()
    except (requests.RequestException, ValueError):
        return None
    if data.get("code") != 0:
        return None
    d = data.get("data", {})
    return {"total": d.get("quota_total"), "used": d.get("quota_used"), "remain": d.get("quota_remain")}
