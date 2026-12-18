"""Routage d'une référence vers le bon fournisseur.

Une référence au format d'un fournisseur (Cxxxx pour LCSC) va chez lui. Sinon, on
tente les fournisseurs à clé configurés, dans l'ordre du registre.
Renvoie (data | None, message d'erreur | None).
"""
from app.services.suppliers import registry


def resolve(ref):
    ref = (ref or "").strip()
    if not ref:
        return None, "Référence vide."

    for s in registry.SUPPLIERS:
        if s.api.matches(ref):
            data = s.api.fetch(ref)
            if data:
                return data, None
            return None, f"Référence {s.name} {ref} introuvable (ou {s.name} injoignable)."

    tried = []
    for s in registry.enabled_api_suppliers():
        data = s.api.fetch(ref)
        if data:
            return data, None
        tried.append(s.name)

    if not tried:
        names = " / ".join(s.name for s in registry.API_SUPPLIERS)
        return None, (f"« {ref} » n'est pas une référence LCSC. Pour les références "
                      f"{names}, configure une clé API dans les réglages.")
    return None, f"Référence « {ref} » introuvable sur {', '.join(tried)}."
