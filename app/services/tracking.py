"""Point d'entrée unique pour le suivi de colis, indépendant du fournisseur
choisi dans Réglages (17TRACK ou TrackingMore). Le reste de l'appli
(contrôleur orders.py) n'a pas à savoir lequel est actif.
"""
from app.models import settings as settings_model
from app.services import track17, trackingmore

_PROVIDERS = {"17track": track17, "trackingmore": trackingmore}


def _active():
    choice = settings_model.get("track_provider", "").strip()
    if choice in _PROVIDERS and _PROVIDERS[choice].enabled():
        return _PROVIDERS[choice]
    # Pas de choix explicite (ou clé manquante pour ce choix) -> le premier configuré.
    for svc in _PROVIDERS.values():
        if svc.enabled():
            return svc
    return None


def provider_name():
    svc = _active()
    if svc is track17:
        return "17TRACK"
    if svc is trackingmore:
        return "TrackingMore"
    return None


def enabled():
    return _active() is not None


def register(number, carrier=None):
    svc = _active()
    if not svc:
        return False, None, "Aucun fournisseur de suivi configuré (Réglages → Intégrations)."
    return svc.register(number, carrier)


def get_info(numbers_with_carrier):
    svc = _active()
    if not svc:
        return {}
    return svc.get_info(numbers_with_carrier)


def get_quota():
    svc = _active()
    return svc.get_quota() if svc else None


def status_label(status):
    svc = _active()
    labels = svc.STATUS_LABELS_FR if svc else {}
    return labels.get(status, status or "Pas encore suivi")


# Statuts des deux fournisseurs ramenés à une étape commune de la page Commandes.
_STAGES = {
    "inforeceived": "info",
    "intransit": "transit", "transit": "transit", "expired": "transit",
    "outfordelivery": "out", "availableforpickup": "out", "pickup": "out",
    "delivered": "delivered",
    "deliveryfailure": "problem", "undelivered": "problem", "exception": "problem",
}


def stage(status):
    """« InTransit » (17TRACK) ou « transit » (TrackingMore) → info|transit|out|delivered|problem|''."""
    return _STAGES.get((status or "").replace("_", "").lower(), "")


def detect_carrier(number):
    """Devine le transporteur d'après le format du n° (affichage seulement)."""
    import re
    n = (number or "").strip().upper().replace(" ", "")
    if re.fullmatch(r"1Z[0-9A-Z]{16}", n):
        return "UPS"
    if re.fullmatch(r"\d{10}", n) or re.fullmatch(r"JD\d{18}", n):
        return "DHL Express"
    if re.fullmatch(r"\d{12}|\d{15}", n):
        return "FedEx"
    if re.fullmatch(r"(LP|CN|CAINIAO)\w+", n) or re.fullmatch(r"YT\d{16}", n):
        return "Cainiao / YunExpress"
    if re.fullmatch(r"[A-Z]{2}\d{9}[A-Z]{2}", n):
        return "La Poste / Colissimo" if n.endswith("FR") else "Poste (international)"
    return ""
