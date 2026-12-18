"""Est-ce la même pièce ? Comparaison de références fabricant (MPN) et de fabricants
entre fournisseurs. Prudente : une mauvaise référence remplie automatiquement est
pire qu'un champ vide.
"""
import re

# Suffixes de conditionnement sans effet sur la pièce (comparés sur le MPN normalisé)
_PACKAGING = re.compile(r"(PBF|TR|NOPB|REEL\d*)$")
_MFR_NOISE = re.compile(r"\b(inc|corp|corporation|co|ltd|limited|llc|gmbh|ag|sa|nv|bv|plc|group|technology|"
                        r"technologies|semiconductors?|electronics?|microelectronics|international|industries)\b")

# Abréviations courantes → nom normalisé
_MFR_ALIASES = {"ti": "texas instruments", "st": "stmicroelectronics", "adi": "analog devices",
                "on": "onsemi", "on semiconductor": "onsemi", "nxp": "nxp", "aos": "alpha omega",
                "alpha omega semicon": "alpha omega", "diodes": "diodes", "vishay": "vishay"}


_SEARCHABLE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 \-_./#+(),]*$")


def searchable_mpn(mpn):
    """La réf. fabricant si on peut la chercher chez un autre fournisseur, sinon None.
    LCSC fournit parfois une description en guise de MPN (« MF1/4W-10K±1%-ST52 ») :
    caractères comme ± ou Ω, aucune chance de la retrouver, inutile de demander."""
    mpn = " ".join((mpn or "").split())
    return mpn if 2 <= len(mpn) <= 40 and _SEARCHABLE.match(mpn) else None


def norm_mpn(mpn):
    return re.sub(r"[\s\-_/.]", "", (mpn or "").upper())


def mpn_matches(wanted, candidate):
    """Même pièce ? Égalité hors espaces/tirets/casse, ou au suffixe de conditionnement près."""
    a, b = norm_mpn(wanted), norm_mpn(candidate)
    if not a or not b:
        return False
    return a == b or _PACKAGING.sub("", a) == _PACKAGING.sub("", b)


def _norm_mfr(name):
    s = re.sub(r"[^a-z0-9 ]", " ", (name or "").lower())
    s = " ".join(_MFR_NOISE.sub(" ", s).split())
    return _MFR_ALIASES.get(s, s)


def mfr_compatible(wanted, candidate):
    """Vrai si les fabricants concordent, ou si l'un des deux est inconnu."""
    a, b = _norm_mfr(wanted), _norm_mfr(candidate)
    if not a or not b:
        return True
    if a in b or b in a:
        return True
    return a.split()[0] == b.split()[0]
