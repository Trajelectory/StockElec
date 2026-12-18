"""Téléchargement d'image avec repli LCSC.

Les images de certains fournisseurs (Mouser, DigiKey) sont servies derrière une protection anti-bot
(Akamai) qui renvoie une page HTML aux clients serveur. En repli, on cherche le
composant sur LCSC par sa référence fabricant (MPN) et on prend l'image LCSC
(CDN ouvert).
"""

from app.services import images
from app.services.suppliers import lcsc, registry


def fetch_for(info, prefix):
    """Renvoie le nom de fichier image téléchargé, ou None."""
    url = info.get("image_url")
    if url:
        sup = registry.get(info.get("source")) or registry.get("lcsc")
        fn = images.download(url, prefix, referer=sup.referer)
        if fn:
            return fn
    # Repli LCSC pour les autres fournisseurs
    if info.get("source") != "lcsc" and info.get("mpn"):
        linfo = lcsc.search_by_mpn(info["mpn"])
        if linfo and linfo.get("image_url"):
            code = linfo.get("lcsc_part_number") or prefix
            fn = images.download(linfo["image_url"], code, referer=registry.get("lcsc").referer)
            if fn:
                return fn
    return None
