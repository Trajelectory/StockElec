"""Intégration avec l'API TrackingMore (https://www.trackingmore.com), en
alternative à 17TRACK — inscription simple, sans vérification d'entreprise
documentée. Quota gratuit : 50 numéros de suivi par mois (renouvelé chaque
mois, contrairement au forfait unique de 17TRACK).

⚠️ Contrairement au module track17.py, cette intégration n'a pas pu être
testée avec un vrai compte (pas de clé disponible ici) — elle suit la doc
publique et le SDK officiel au mieux, mais mérite un premier essai réel
avant de faire confiance à 100% aux noms de champs.
"""
import requests

from app.models import settings as settings_model

_BASE = "https://api.trackingmore.com/v4"
_TIMEOUT = 15

# Statuts TrackingMore (chaîne en minuscules) -> libellé FR.
STATUS_LABELS_FR = {
    "notfound": "Introuvable pour l'instant",
    "inforeceived": "Informations reçues par le transporteur",
    "transit": "En transit",
    "pickup": "Arrivé en point relais / local",
    "undelivered": "Échec de livraison (nouvelle tentative à venir)",
    "delivered": "Livré",
    "expired": "Pas de mise à jour depuis 30 jours",
    "exception": "Incident (retour, dommage, perte…)",
}


def enabled():
    return bool(settings_model.get("trackingmore_api_key", "").strip())


def _key():
    return settings_model.get("trackingmore_api_key", "").strip()


def _headers():
    return {"Tracking-Api-Key": _key(), "Content-Type": "application/json"}


def _detect_courier(number):
    try:
        r = requests.post(f"{_BASE}/couriers/detect", json={"tracking_number": number},
                          headers=_headers(), timeout=_TIMEOUT)
        data = r.json()
    except (requests.RequestException, ValueError):
        return None
    matches = data.get("data") or []
    return matches[0]["courier_code"] if matches else None


def register(number, carrier=None):
    """Enregistre un numéro de suivi. Renvoie (ok, courier_code|None, error|None).
    TrackingMore exige un code transporteur explicite (contrairement à 17TRACK) —
    on tente une détection automatique au préalable si non fourni."""
    if not enabled():
        return False, None, "Clé API TrackingMore non configurée (Réglages → Intégrations)."
    courier = carrier or _detect_courier(number)
    if not courier:
        return False, None, "Transporteur non détecté automatiquement pour ce numéro."
    try:
        r = requests.post(f"{_BASE}/trackings/create",
                          json={"tracking_number": number, "courier_code": courier},
                          headers=_headers(), timeout=_TIMEOUT)
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        return False, None, f"Erreur réseau : {e}"
    meta = data.get("meta", {})
    if meta.get("code") not in (200, 4101):  # 4101 = déjà enregistré, on considère ok
        return False, None, meta.get("message", "Erreur inconnue.")
    return True, courier, None


def get_info(numbers_with_carrier):
    """numbers_with_carrier : liste de (number, carrier_code|None).
    Renvoie {number: {"status", "event", "event_time", "events", "eta", "carrier_name", "error"}}."""
    if not enabled() or not numbers_with_carrier:
        return {}
    numbers = ",".join(n for n, _ in numbers_with_carrier)
    try:
        r = requests.get(f"{_BASE}/trackings/get", params={"tracking_numbers": numbers},
                         headers=_headers(), timeout=_TIMEOUT)
        data = r.json()
    except (requests.RequestException, ValueError) as e:
        return {n: {"error": f"Erreur réseau : {e}"} for n, _ in numbers_with_carrier}
    meta = data.get("meta", {})
    if meta.get("code") != 200:
        msg = meta.get("message", "Erreur inconnue.")
        return {n: {"error": msg} for n, _ in numbers_with_carrier}

    out = {}
    for item in data.get("data") or []:
        raw = item.get("origin_info", {}).get("trackinfo") or item.get("trackinfo") or []
        events = sorted(({"time": e.get("checkpoint_date") or "", "text": e.get("tracking_detail") or "",
                          "where": e.get("location") or ""} for e in raw),
                        key=lambda e: e["time"], reverse=True)
        last = events[0] if events else {}
        out[item.get("tracking_number")] = {
            "status": item.get("delivery_status"),
            "event": last.get("text"),
            "event_time": last.get("time") or item.get("update_at"),
            "events": events,
            "eta": item.get("scheduled_delivery_date") or "",
            "carrier_name": item.get("courier_code") or "",
            "error": None,
        }
    return out


def get_quota():
    """TrackingMore n'expose pas d'endpoint public simple de solde de quota
    équivalent à 17TRACK : consultable seulement depuis leur tableau de bord."""
    return None
