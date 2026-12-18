"""Commande vocale : transcription locale (faster-whisper, hors ligne) et compréhension des phrases.

« StockElec, cherche les WS2812B » → {"action": "chercher", "requete": "WS2812B"}
« où sont les résistances de dix kilo-ohms en 0603 ? » → requête « 10k 0603 »
« éteins tout » → {"action": "eteindre"}

La transcription est optionnelle : sans `pip install faster-whisper`, le navigateur peut encore envoyer
un texte déjà transcrit (reconnaissance vocale du navigateur, quand il en a une) à /voix/texte.
Le modèle est téléchargé au premier usage (Hugging Face), puis tourne sur le processeur, en int8.
"""
import re
import threading
import time
import unicodedata

MODELES = {"base": "rapide (~150 Mo)", "small": "précis (~500 Mo)"}
MODELE_DEFAUT = "small"

_verrou = threading.Lock()
_etat = {"nom": None, "modele": None, "statut": "absent", "erreur": ""}   # absent | chargement | pret | erreur


# ───────── transcription ─────────
def installe():
    try:
        import faster_whisper  # noqa: F401
        return True
    except ImportError:
        return False


def etat(nom):
    """{statut, modele, erreur, installe}. Lance le chargement en arrière-plan si besoin."""
    if not installe():
        return {"statut": "non_installe", "modele": nom, "erreur": "", "installe": False}
    if _etat["nom"] != nom and _etat["statut"] != "chargement":
        threading.Thread(target=_charger, args=(nom,), daemon=True).start()
        time.sleep(0.05)
    return {"statut": _etat["statut"], "modele": _etat["nom"] or nom, "erreur": _etat["erreur"], "installe": True}


def _charger(nom):
    with _verrou:
        if _etat["nom"] == nom and _etat["statut"] == "pret":
            return
        _etat.update(nom=nom, statut="chargement", erreur="", modele=None)
        try:
            from faster_whisper import WhisperModel
            _etat["modele"] = WhisperModel(nom, device="cpu", compute_type="int8")
            _etat["statut"] = "pret"
        except Exception as e:                     # téléchargement impossible, modèle corrompu…
            _etat.update(statut="erreur", erreur=str(e)[:200])


def transcrire(chemin, nom, vocabulaire=""):
    """Texte prononcé dans le fichier audio (webm/ogg/wav, décodé par PyAV). Lève RuntimeError si indisponible."""
    if not installe():
        raise RuntimeError("faster-whisper n'est pas installé (pip install faster-whisper).")
    if _etat["nom"] != nom or _etat["statut"] != "pret":
        _charger(nom)                              # premier usage : attend le chargement
    if _etat["statut"] != "pret":
        raise RuntimeError(f"Modèle vocal indisponible : {_etat['erreur'] or _etat['statut']}")
    audio = _decoder(chemin)
    if audio.size < 1600:                          # moins de 0,1 s de son
        return ""
    with _verrou:                                  # un seul décodage à la fois
        segments, _ = _etat["modele"].transcribe(
            audio, language="fr", beam_size=1, vad_filter=False, condition_on_previous_text=False,
            initial_prompt=("StockElec, cherche les WS2812B. Où sont les résistances 10 kΩ en 0603 ? " + vocabulaire)[:800])
        return " ".join(s.text.strip() for s in segments).strip()


def _decoder(chemin):
    """Fichier audio → tableau float32 mono 16 kHz, comme l'attend Whisper.
    On décode nous-mêmes avec PyAV : le décodeur de faster-whisper passe à av.open() un argument
    (metadata_errors) que les versions récentes de PyAV n'acceptent plus."""
    import av
    import numpy as np
    morceaux = []
    rs = av.audio.resampler.AudioResampler(format="s16", layout="mono", rate=16000)

    def garder(sortie):
        for f in (sortie if isinstance(sortie, list) else [sortie] if sortie is not None else []):
            morceaux.append(f.to_ndarray().reshape(-1))
    with av.open(chemin, mode="r") as c:
        for frame in c.decode(audio=0):
            garder(rs.resample(frame))
        try:
            garder(rs.resample(None))              # vide le tampon du rééchantillonneur
        except Exception:
            pass
    if not morceaux:
        return np.zeros(0, dtype=np.float32)
    return np.concatenate(morceaux).astype(np.float32) / 32768.0


# ───────── compréhension ─────────
# « StockElec », mais aussi ce qu'en fait la transcription : « Stock Elec », « Stocklec », « Stock électronique »…
_EVEIL = re.compile(r"^\W*(?:(?:ok|hey|eh|dis|allez)\W+)?sto[ck]+\w*(?:\W+(?:[eé]l\w*|lec\w*))?\W*", re.I)
_ETEINDRE = re.compile(r"^(?:é|e)tein[ds]|^coupe|^arr[eê]te", re.I)
_VERBE = re.compile(
    r"^(?:(?:est-ce\s+qu[e']\s*)?(?:tu\s+peux\s+|peux-tu\s+)?"
    r"(?:cherche[rz]?|trouve[rz]?|recherche[rz]?|montre[rz]?(?:-moi)?|allume[rz]?|localise[rz]?|"
    r"o[uù]\s+(?:sont|est|se\s+trouvent?|j['\s]?ai\s+rang[ée]s?|sont\s+rang[ée]e?s)|il\s+me\s+reste|j['\s]?ai|tu\s+as|"
    r"(?:il\s+)?y\s+a)"
    r"(?:\s+-?moi)?\s+)?(?:encore\s+)?(?:les|le|la|l'|des|du|de\s+la|de|d'|mes|un|une)?\s*", re.I)
_VERBE_PARTOUT = re.compile(_VERBE.pattern.replace("^(?:", r"\b(?:", 1), re.I)   # verbe après des mots parasites
_FIN = re.compile(r"\s*(?:s'il\s+(?:te|vous)\s+pla[iî]t|stp|svp|merci)?\s*[?.!…]*\s*$", re.I)

_NOMBRES = {"zéro": 0, "un": 1, "une": 1, "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7,
            "huit": 8, "neuf": 9, "dix": 10, "onze": 11, "douze": 12, "treize": 13, "quatorze": 14, "quinze": 15,
            "seize": 16, "vingt": 20, "trente": 30, "quarante": 40, "cinquante": 50, "soixante": 60,
            "cent": 100, "cents": 100, "mille": 1000}
_HOMOPHONES = [(r"sans|sang|san|s'en|cents", "cent"), (r"dis|dit", "dix"), (r"vins?|vain|vint", "vingt"),
               (r"cette|set", "sept"), (r"sain|saint", "cinq"), (r"mil", "mille")]
_UNITES = [   # (motif après un nombre, suffixe pour stock_search.parse_value)
    (r"kilo[\s-]?(?:ohm|ohme|ome|homme)s?|kilos?|k\s?ohms?|kΩ|k", "k"),
    (r"m[ée]ga[\s-]?(?:ohm|ohme|ome|homme)s?|m[ée]gas?|MΩ", "M"),
    (r"(?:ohm|ohme|ome|homme)s?|Ω", "R"),
    (r"pico[\s-]?farads?|picos?|pF", "pF"), (r"nano[\s-]?farads?|nanos?|nF", "nF"),
    (r"micro[\s-]?farads?|micros?|µF|uF", "uF"), (r"milli[\s-]?farads?|mF", "mF"),
    (r"micro[\s-]?henrys?|µH|uH", "uH"), (r"milli[\s-]?henrys?|mH", "mH"), (r"nano[\s-]?henrys?|nH", "nH"),
    (r"farads?", "F"), (r"volts?", "V"),
]
_GENERIQUES = {"résistance": "R", "resistance": "R", "condensateur": "", "condo": "", "capa": "", "capacité": "",
               "inductance": "", "self": "", "composant": ""}
_MOT_NOMBRE = "|".join(sorted(_NOMBRES, key=len, reverse=True))


def _nombres_en_chiffres(t):
    """« quatre virgule sept kilo » → « 4.7 kilo » ; ne touche les mots-nombres que devant une unité ou « virgule »."""
    unites = "|".join(m for m, _ in _UNITES) + "|virgule"
    # homophones : « résistances sans ohms » = cent ohms, « dis kilo » = dix kilo, « vin nano » = vingt nano
    for faux, vrai in _HOMOPHONES:
        t = re.sub(rf"\b(?:{faux})\b(?=[\s-]*(?:{unites})\b)", vrai, t, flags=re.I)

    def val(groupe):
        mots, total, courant = groupe.split(), 0, 0
        for m in mots:
            n = _NOMBRES[m.lower()]
            if n == 100:
                courant = (courant or 1) * 100
            elif n == 1000:
                total += (courant or 1) * 1000; courant = 0
            else:
                courant += n
        return str(total + courant)
    expr = rf"\b((?:(?:{_MOT_NOMBRE})(?:[\s-]+|$))+)(?=(?:{unites})\b)"
    t = re.sub(expr, lambda m: val(m.group(1).replace("-", " ")) + " ", t, flags=re.I)
    t = re.sub(rf"(?<=virgule\s)((?:{_MOT_NOMBRE}))\b", lambda m: str(_NOMBRES[m.group(1).lower()]), t, flags=re.I)
    return re.sub(r"(\d)\s*virgule\s*(\d)", r"\1.\2", t, flags=re.I)


def _unites(t):
    for motif, suffixe in _UNITES:
        t = re.sub(rf"(\d+(?:[.,]\d+)?)\s*(?:{motif})(?![a-zà-ÿ])", lambda m: m.group(1).replace(",", ".") + suffixe, t, flags=re.I)
    return t


def _recoller(t):
    """« W S 2812 B » → « WS2812B », « LM 358 » → « LM358 » (références épelées ou coupées par la transcription)."""
    mots, out, i = t.split(), [], 0
    while i < len(mots):
        run = [mots[i]]
        j = i + 1
        while j < len(mots) and re.fullmatch(r"[A-Za-z]|\d+[A-Za-z]?", mots[j]) and \
                re.fullmatch(r"[A-Za-z]{1,3}|\d+[A-Za-z]?|[A-Za-z]{1,3}\d*", run[-1]):
            run.append(mots[j]); j += 1
        a_lettre = any(re.fullmatch(r"[A-Za-z]{1,3}", m) for m in run)
        a_chiffre = any(re.search(r"\d", m) for m in run)
        if len(run) > 1 and a_lettre and a_chiffre and not re.fullmatch(r"\d+(?:[.,]\d+)?[kMRnupm]?F?", run[0]):
            out.append("".join(run).upper()); i = j
        else:
            out.append(mots[i]); i += 1
    return " ".join(out)


def _singulier(m):
    if len(m) > 3 and m[-1] in "sx" and not re.search(r"\d", m) and m.lower() not in ("plus", "gaz", "sans", "dans", "sous", "mes", "les", "des"):
        return m[:-1]
    return m


def comprendre(texte):
    """Phrase transcrite → {"action": "chercher"|"eteindre"|"vide", "requete": str, "variantes": [str]}."""
    t = unicodedata.normalize("NFC", (texte or "").strip())
    t = _EVEIL.sub("", t).strip(" ,")
    if not t:
        return {"action": "vide", "requete": "", "variantes": []}
    if _ETEINDRE.match(t):
        return {"action": "eteindre", "requete": "", "variantes": []}
    m = _VERBE.match(t)
    if not m or not m.group(0).strip():               # « euh bon, où sont les… » : on cherche le verbe un peu plus loin
        m2 = next((x for x in _VERBE_PARTOUT.finditer(t[:60]) if x.group(0).strip()), None)
        if m2:
            t = t[m2.end():]
        elif m:
            t = t[m.end():]
    else:
        t = t[m.end():]
    t = _FIN.sub("", t).strip(" ,")
    t = re.sub(r"\b(?:en|de|d'|à|a|avec|pour|boîtier|boitier|package|valeur)\b", " ", t, flags=re.I)
    t = _unites(_nombres_en_chiffres(t))
    t = _recoller(re.sub(r"[,;:!?]", " ", t))
    mots = [m for m in t.split() if m]
    # variantes de la plus fidèle à la plus large : on garde la première qui trouve quelque chose
    v1 = " ".join(mots)
    v2 = " ".join(_singulier(m) for m in mots)
    a_valeur = any(re.fullmatch(r"\d+(?:\.\d+)?[kMRpnum]?[FHV]?", m) for m in mots)
    ohms = any(_GENERIQUES.get(_singulier(m).lower()) == "R" for m in mots)   # « résistance 47 » : 47 Ω
    from app.services.stock_search import _PACKAGE_RE
    sans_gen = [m + "R" if ohms and re.fullmatch(r"\d+(?:\.\d+)?", m) and not _PACKAGE_RE.match(m) else m
                for m in mots if _GENERIQUES.get(_singulier(m).lower(), False) is False]
    v3 = " ".join(sans_gen) if a_valeur or ohms else ""
    # références seules, sans ponctuation : « WS-2812B » → « WS2812B », « WS2812Bs » (pluriel) → « WS2812B »
    refs = []
    for m in mots:
        if re.search(r"\d", m) and re.search(r"[A-Za-z]", m) and not re.fullmatch(r"\d+(?:\.\d+)?[kMRpnum]?[FHV]?", m):
            r = re.sub(r"[-./_]", "", m)
            r = r[:-1] if re.search(r"[A-Z]s$", r) else r
            refs.append(r.upper())
    v4 = " ".join(refs)
    variantes = []
    for v in (v1, v2, v3, v4):
        if v and v not in variantes:
            variantes.append(v)
    return {"action": "chercher" if variantes else "vide", "requete": variantes[0] if variantes else "", "variantes": variantes}
