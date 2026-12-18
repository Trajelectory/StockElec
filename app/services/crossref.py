"""Références croisées : à partir du MPN et du fabricant d'un composant
(fournis par LCSC), retrouve ses références chez les fournisseurs à clé
(Mouser, DigiKey, TME…, voir le registre).

On ne garde un résultat que si le MPN correspond vraiment (à l'écriture près)
et que le fabricant ne contredit pas : une mauvaise référence remplie
automatiquement est pire qu'un champ vide. La comparaison est dans
suppliers/matching.py, la recherche dans chaque module fournisseur (find_by_mpn).

Chaque recherche renvoie {"status": "found" | "none" | "error" | "disabled",
"ref": "...", "url": "..."} ; les fournisseurs sont interrogés en parallèle,
avec un délai maximal pour ne jamais ralentir l'ajout d'un composant.
"""
from concurrent.futures import ThreadPoolExecutor, wait

from flask import current_app

from app.services.suppliers import registry

SUPPLIERS = tuple(s.key for s in registry.API_SUPPLIERS)
FIELD = {s.key: s.field for s in registry.API_SUPPLIERS}


def lookup(mpn, manufacturer=None, suppliers=SUPPLIERS, timeout=10):
    """Interroge les fournisseurs demandés en parallèle. {fournisseur: résultat}."""
    mpn = (mpn or "").strip()
    if not mpn:
        return {s: {"status": "none"} for s in suppliers}
    app = current_app._get_current_object()

    def run(name):
        with app.app_context():
            return registry.get(name).api.find_by_mpn(mpn, manufacturer)

    out = {}
    with ThreadPoolExecutor(max_workers=len(suppliers) or 1) as pool:
        futures = {pool.submit(run, s): s for s in suppliers}
        done, _ = wait(futures, timeout=timeout)
        for f, name in futures.items():
            if f in done and not f.exception():
                out[name] = f.result()
            else:
                out[name] = {"status": "error", "error": "délai dépassé" if f not in done else str(f.exception())[:160]}
    return out


def fill(data, timeout=8):
    """Complète data (dict normalisé d'un fournisseur) avec les réf. manquantes.

    Ne touche jamais une référence déjà présente. Ajoute data["crossref"] :
    {fournisseur: statut} pour l'affichage.
    """
    wanted = [s for s in SUPPLIERS if not data.get(FIELD[s])]
    if not data.get("mpn") or not wanted:
        return data
    results = lookup(data["mpn"], data.get("manufacturer"), wanted, timeout=timeout)
    data["crossref"] = {}
    for name, res in results.items():
        if res["status"] == "found":
            data[FIELD[name]] = res["ref"]
        data["crossref"][name] = res["status"]
    return data
