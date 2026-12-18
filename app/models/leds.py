"""Rangement lumineux, version simple : un meuble avec l'IP de son ESP32 (WLED) a des LED.

Règle de câblage imposée par StockElec (c'est le « plan de câblage ») :
  sortie 1 (GPIO 1) : la façade de chaque tiroir, du premier au dernier (ordre de la page Rangement) ; une façade
      compte 1 LED par défaut (carte à DIN en parallèle), ou N LED en série (ruban) : réglage « LED par façade » ;
  sortie 2 (GPIO 2) : une LED sous chaque case (barrettes du meuble Gridfinity), tiroir après tiroir.
      Dans un tiroir, le serpentin part de la rangée du fond, du côté où arrive le câble (réglable par
      tiroir : gauche ou droite), et descend vers la façade, une rangée sur deux dans l'autre sens.
      Le dernier DOUT revient à l'arrière par la rainure du côté opposé (fil de retour, sans LED) et
      repart vers le tiroir suivant.
Sur l'écran, la grille d'un tiroir a le fond en haut et la façade en bas (case 1 = fond à gauche).
WLED numérote ses sorties bout à bout : les cases commencent juste après la dernière façade.
« Inverser » (façades) sert pour une bande branchée par l'autre bout.

Seule la rangée avant d'un bac a un diffuseur au-dessus d'elle : on n'allume que ses LED-là.
« Montrer » allume un bac dans la couleur de la catégorie de son composant, et la façade de son tiroir
dans une couleur fixe (CONFIG["facade"], blanc).
La luminosité générale (1 à 100 %) se règle dans Réglages → Général et s'applique à tous les meubles.

Rien n'est enregistré LED par LED : les numéros se recalculent à partir des tiroirs, donc ajouter
ou redimensionner un tiroir met tout à jour tout seul.
"""
from app.database import get_db
from app.models import settings as settings_model

ENTREES = ("gauche", "droite")

COLORS = {"locate": "#2dd4bf", "now": "#2dd4bf", "todo": "#818cf8", "assoc": "#ffffff"}
CONFIG = {**COLORS, "facade": "#ffffff", "todo_pct": 40}
LOCATE_S = 30

# réglages généraux (Réglages → Général), valables pour tous les meubles : (clé, défaut, min, max)
BRI = ("led_bri", 50, 1, 100)          # luminosité en %
NF = ("led_facade_n", 1, 1, 8)         # LED par façade, en série (DOUT → DIN) ; une carte à DIN en parallèle compte pour 1


def _borne(v, reglage):
    """Entier dans les limites du réglage, ou None si ce n'est pas un nombre."""
    try:
        return min(reglage[3], max(reglage[2], round(float(v))))
    except (TypeError, ValueError):
        return None


def lire(reglage):
    return _borne(settings_model.get(reglage[0]), reglage) or reglage[1]


def ecrire(reglage, value):
    """Enregistre un réglage ; renvoie la valeur retenue, ou None si elle n'est pas un nombre."""
    v = _borne(value, reglage)
    if v is not None:
        settings_model.set(reglage[0], str(v))
    return v


def brightness():
    return lire(BRI)


def leds_par_facade():
    return lire(NF)


def config():
    """Réglages passés au moteur : couleurs fixes + luminosité enregistrée."""
    return {**CONFIG, "bri": brightness()}


def _storages_with_ip():
    return get_db().execute(
        """SELECT id, name, IFNULL(prefix, '') AS prefix, led_ip FROM storages
           WHERE IFNULL(led_ip, '') <> '' ORDER BY position, name""").fetchall()


def enabled():
    return bool(get_db().execute("SELECT 1 FROM storages WHERE IFNULL(led_ip, '') <> '' LIMIT 1").fetchone())


def _serpentin(cols, rows, entree):
    """{idx: position dans la chaîne du tiroir}. idx = r * cols + c + 1 avec r = 0 au fond (en haut à l'écran).
    La rangée du fond part du côté de l'arrivée du câble, la suivante revient, et ainsi jusqu'à la façade."""
    out, n = {}, 0
    for r in range(rows):
        depuis_gauche = (r % 2 == 0) == (entree != "droite")
        for c in (range(cols) if depuis_gauche else range(cols - 1, -1, -1)):
            out[r * cols + c + 1] = n
            n += 1
    return out


def layout(storage_id):
    """Numéros WLED d'un meuble : {"F", "C", "total", "ip", "rev_f", "nf",
    "trays": [{id, code, label, name, cols, rows, entree, fronts, front_txt, c_from, c_n, units: {idx: led}}]}.
    F = tiroirs × LED par façade (nf)."""
    db = get_db()
    st = db.execute("SELECT id, name, IFNULL(prefix, '') AS prefix, IFNULL(led_ip, '') AS ip, IFNULL(led_rev_front, 0) AS rev_f "
                    "FROM storages WHERE id = ?", (storage_id,)).fetchone()
    if not st:
        return None
    trays = db.execute("SELECT id, code, name, cols, rows, IFNULL(led_entree, 'gauche') AS entree FROM trays "
                       "WHERE storage_id = ? ORDER BY position, code", (storage_id,)).fetchall()
    nf = leds_par_facade()
    F = len(trays) * nf
    C = sum(t["cols"] * t["rows"] for t in trays)
    out, base = [], 0
    for k, t in enumerate(trays):
        n = t["cols"] * t["rows"]
        units = {idx: F + base + p for idx, p in _serpentin(t["cols"], t["rows"], t["entree"]).items()}
        fronts = [k * nf + j for j in range(nf)]                   # les LED de sa façade, allumées ensemble
        if st["rev_f"]:
            fronts = [F - 1 - f for f in fronts]
        out.append({"id": t["id"], "code": t["code"], "name": t["name"], "cols": t["cols"], "rows": t["rows"],
                    "entree": t["entree"], "label": f"{st['prefix']}-{t['code']}" if st["prefix"] else t["code"],
                    "fronts": fronts, "front_txt": str(fronts[0]) if nf == 1 else f"{min(fronts)}–{max(fronts)}",
                    "c_from": base, "c_n": n, "units": units})
        base += n
    return {"id": st["id"], "name": st["name"], "ip": st["ip"], "rev_f": bool(st["rev_f"]), "nf": nf,
            "F": F, "C": C, "total": F + C, "trays": out}


def strips():
    """Un « ESP32 » par meuble qui a une IP, pour le moteur d'envoi."""
    out = []
    for st in _storages_with_ip():
        lay = layout(st["id"])
        out.append({"id": st["id"], "name": st["name"], "kind": "wled", "host": st["led_ip"], "count": max(1, lay["total"])})
    return out


def _units_avant(cols, rows, idx, w, h):
    """Cases de la rangée avant d'un bac (celle du diffuseur) : la plus basse à l'écran, côté façade."""
    r0, c0 = (idx - 1) // cols, (idx - 1) % cols
    r = min(r0 + h, rows) - 1
    return [r * cols + c + 1 for c in range(c0, min(c0 + w, cols))]


def _couleur_case(tray_id, idx):
    """Couleur de la catégorie du composant rangé dans cette case (None si la case est vide)."""
    from app.services import colors
    row = get_db().execute(
        """SELECT cat.full_path AS path FROM cells c JOIN components comp ON comp.id = c.component_id
           LEFT JOIN categories cat ON cat.id = comp.category_id WHERE c.tray_id = ? AND c.idx = ?""",
        (tray_id, idx)).fetchone()
    if not row:
        return None
    # même teinte, poussée au maximum : les couleurs de catégorie sont faites pour l'écran (assez sombres),
    # une LED les rend mieux à pleine intensité ; la luminosité reste celle réglée pour WLED
    c = colors.category_color(row["path"]).lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) for i in (0, 2, 4))
    k = 255 / max(r, g, b, 1)
    return "#{:02x}{:02x}{:02x}".format(round(r * k), round(g * k), round(b * k))


def resolve(targets, front=True, couleurs=False):
    """[(tray_id, idx|None)] → [{"t", "c", "leds": [(storage_id, led)], "color"?}] pour le moteur.
    Une case allume aussi la façade de son tiroir (une fois par tiroir). Un bac n'allume que sa rangée avant
    (celle qui est sous le diffuseur) : un bac de 2 × 2 allume 2 LED.
    couleurs : chaque bac prend la couleur de la catégorie de son composant et la façade la couleur fixe
    CONFIG["facade"] (sans : couleur du mode, ex. kit).
    Les tiroirs d'un meuble sans IP renvoient des cibles sans LED (elles brillent quand même à l'écran)."""
    db = get_db()
    lays, out, fronts = {}, [], set()
    for tray_id, idx in targets:
        tr = db.execute("SELECT storage_id, cols, rows FROM trays WHERE id = ?", (tray_id,)).fetchone()
        if not tr:
            continue
        sid = tr["storage_id"]
        if sid not in lays:
            lay = layout(sid)
            lays[sid] = lay if lay and lay["ip"] else None
        lay = lays[sid]
        t = next((x for x in lay["trays"] if x["id"] == tray_id), None) if lay else None
        if idx is None:
            out.append({"t": tray_id, "c": None, "leds": [(sid, f) for f in t["fronts"]] if t else []})
            continue
        box = db.execute("SELECT width, height FROM cells WHERE tray_id = ? AND idx = ?", (tray_id, idx)).fetchone()
        us = _units_avant(tr["cols"], tr["rows"], idx, (box["width"] or 1) if box else 1, (box["height"] or 1) if box else 1)
        cible = {"t": tray_id, "c": idx, "leds": [(sid, t["units"][u]) for u in us if u in t["units"]] if t else []}
        if couleurs:
            cible["color"] = _couleur_case(tray_id, idx)
        out.append(cible)
        if front and tray_id not in fronts:
            fronts.add(tray_id)
            facade = {"t": tray_id, "c": None, "leds": [(sid, f) for f in t["fronts"]] if t else []}
            if couleurs:
                facade["color"] = CONFIG["facade"]
            out.append(facade)
    return out


def component_targets(component_id):
    return [(r["tray_id"], r["idx"]) for r in get_db().execute(
        "SELECT tray_id, idx FROM cells WHERE component_id = ?", (component_id,)).fetchall()]


def set_reverse_front(storage_id):
    db = get_db()
    db.execute("UPDATE storages SET led_rev_front = 1 - IFNULL(led_rev_front, 0) WHERE id = ?", (storage_id,))
    db.commit()


def set_entree(tray_id, entree):
    """Côté d'arrivée du câble dans un tiroir (gauche / droite). Renvoie l'id du meuble, ou None."""
    if entree not in ENTREES:
        return None
    db = get_db()
    row = db.execute("SELECT storage_id FROM trays WHERE id = ?", (tray_id,)).fetchone()
    if not row:
        return None
    db.execute("UPDATE trays SET led_entree = ? WHERE id = ?", (entree, tray_id))
    db.commit()
    return row["storage_id"]


def appliquer_atelier(tray_id, data):
    """Applique le fichier tiroir_<nom>.json de l'Atelier Gridfinity à un tiroir : taille de la grille et
    côté d'arrivée. Les deux logiciels comptent les LED pareil (rangée du fond d'abord, côté de l'arrivée).
    Renvoie (storage_id, None) ou (None, message)."""
    from app.models import storage
    try:
        cols, rows = int(data["colonnes"]), int(data["rangees"])
        entree = str(data.get("arrivee", "gauche"))
    except (KeyError, TypeError, ValueError):
        return None, "Ce n'est pas un fichier de tiroir de l'Atelier Gridfinity."
    if not (1 <= cols <= 30 and 1 <= rows <= 30) or entree not in ENTREES:
        return None, "Taille ou arrivée du câble hors limites (30 × 30 cases au plus)."
    db = get_db()
    t = db.execute("SELECT storage_id, name, color FROM trays WHERE id = ?", (tray_id,)).fetchone()
    if not t:
        return None, "Tiroir introuvable."
    storage.update_tray(tray_id, t["name"], cols, rows, t["color"])
    set_entree(tray_id, entree)
    return t["storage_id"], None


# ───────── Fiche de câblage (imprimable) ─────────
# Réglages généraux de la fiche : (clé, défaut, min, max)
BARRETTE = ("led_barrette_n", 5, 1, 30)    # LED par barrette PCB (les barrettes du meuble Gridfinity en ont 5)
PLAQUE = 5                                  # plaques de support imprimées en 5 × 5 cases (repères sur la fiche)
MA_MAX = ("led_ma_max", 60, 10, 120)       # mA d'une LED en blanc à 100 % : valeur prudente, à vérifier sur la datasheet
MA_REPOS = ("led_ua_repos", 1000, 0, 5000) # µA d'une LED éteinte (courant de repos du driver intégré), idem
FUSIBLE = ("led_fusible_a", 5, 1, 30)      # calibre des fusibles des sorties du controller (A)
MARGE_BOUCLE = 10                           # cm ajoutés à la course du tiroir pour la boucle de câble


def _barrettes(cols, rows, entree, n, base):
    """Barrettes physiques d'un tiroir, dans l'ordre de la chaîne.
    Elles sont posées sur une grille fixe depuis le bord gauche (comme les plaques) ; une rangée sur deux est
    parcourue dans l'autre sens, donc ses barrettes sont retournées (DIN à droite). Si la largeur n'est pas un
    multiple de n, la dernière barrette à droite est courte (« coupée »)."""
    chunks = [(c0, min(n, cols - c0)) for c0 in range(0, cols, n)]
    out, pos = [], 0
    for r in range(rows):
        ltr = (r % 2 == 0) == (entree != "droite")
        for c0, w in (chunks if ltr else reversed(chunks)):
            first_c, last_c = (c0, c0 + w - 1) if ltr else (c0 + w - 1, c0)
            out.append({"n": len(out) + 1, "row": r, "c0": c0, "w": w, "ltr": ltr, "court": w < n,
                        "first": base + pos, "last": base + pos + w - 1,
                        "idx_first": r * cols + first_c + 1, "idx_last": r * cols + last_c + 1})
            pos += w
    return out


def _leds_kit(tray_id, cols, rows):
    """LED allumées si tous les bacs occupés du tiroir s'allument ensemble (mode kit, « Montrer » d'une BOM)."""
    n = 0
    for c in get_db().execute("SELECT idx, width, height FROM cells WHERE tray_id = ? AND component_id IS NOT NULL",
                              (tray_id,)).fetchall():
        n += len(_units_avant(cols, rows, c["idx"], c["width"] or 1, c["height"] or 1))
    return n


def cablage_reglages():
    return {"barrette": lire(BARRETTE), "ma_max": lire(MA_MAX), "ua_repos": lire(MA_REPOS), "fusible": lire(FUSIBLE)}


def cablage(storage_id):
    """Tout ce qu'il faut pour la fiche de câblage d'un meuble : numéros (repris de layout(), donc identiques à ce
    que StockElec envoie), barrettes, retours de rangée, sorties 5 V et bilan électrique, liste du câblage."""
    lay = layout(storage_id)
    if not lay:
        return None
    db = get_db()
    st = db.execute("SELECT IFNULL(led_sorties, 4) AS sorties, IFNULL(led_course, 40) AS course FROM storages WHERE id = ?",
                    (storage_id,)).fetchone()
    R = cablage_reglages()
    n, nsort, bri = R["barrette"], max(1, min(8, st["sorties"] or 4)), brightness()
    ma_on = R["ma_max"] * bri / 100            # une LED en blanc à la luminosité réglée
    ma_rep = R["ua_repos"] / 1000
    sorties = {}
    trays = []
    for k, t in enumerate(lay["trays"]):
        row = db.execute("SELECT IFNULL(led_sortie, 0) AS s FROM trays WHERE id = ?", (t["id"],)).fetchone()
        choisie = row["s"] if row and 1 <= row["s"] <= nsort else 0
        sortie = choisie or min(k + 1, nsort)
        bars = _barrettes(t["cols"], t["rows"], t["entree"], n, lay["F"] + t["c_from"])
        nled = t["c_n"] + lay["nf"]
        kit = _leds_kit(t["id"], t["cols"], t["rows"]) + lay["nf"]
        fin_gauche = bars[-1]["ltr"] is False if bars else True     # la chaîne finit du côté gauche ?
        trays.append({**{key: t[key] for key in ("id", "code", "label", "name", "cols", "rows", "entree", "front_txt", "c_from", "c_n")},
                      "num": k + 1, "first": lay["F"] + t["c_from"], "last": lay["F"] + t["c_from"] + t["c_n"] - 1,
                      "sortie": sortie, "sortie_auto": not choisie, "bars": bars,
                      "courtes": sum(1 for b in bars if b["court"]),
                      "retours": max(0, t["rows"] - 1), "fin": "gauche" if fin_gauche else "droite",
                      "leds": nled, "kit": kit,
                      "a_repos": nled * ma_rep / 1000, "a_kit": (nled * ma_rep + kit * ma_on) / 1000,
                      "a_max": (nled * ma_rep + nled * ma_on) / 1000})
        s = sorties.setdefault(sortie, {"num": sortie, "trays": [], "leds": 0, "a_repos": 0, "a_kit": 0, "a_max": 0})
        s["trays"].append(t["label"])
        for key in ("leds", "a_repos", "a_kit", "a_max"):
            s[key] += trays[-1][key]
    out_list = []
    for num in range(1, nsort + 1):
        s = sorties.get(num, {"num": num, "trays": [], "leds": 0, "a_repos": 0, "a_kit": 0, "a_max": 0})
        s["partage"] = len(s["trays"]) > 1
        s["kit_trop"] = s["a_kit"] > R["fusible"]
        s["max_trop"] = s["a_max"] > R["fusible"]
        s["abl"] = round(R["fusible"] * 0.8, 1)          # limiteur WLED conseillé : 80 % du fusible
        out_list.append(s)
    tot = {key: sum(s[key] for s in out_list) for key in ("leds", "a_repos", "a_kit", "a_max")}
    nt = len(trays)
    liste = {"barrettes": sum(len(t["bars"]) - t["courtes"] for t in trays),
             "courtes": sum(t["courtes"] for t in trays),
             "retours": sum(t["retours"] for t in trays),
             "fils_retour": nt,                                  # DOUT du tiroir → arrière, par la rainure opposée
             "cables_tiroir": nt, "boucle": (st["course"] or 40) + MARGE_BOUCLE,
             "liaisons_facade": max(0, nt - 1) if lay["nf"] else 0}
    return {**{key: lay[key] for key in ("id", "name", "ip", "nf", "F", "C", "total", "rev_f")},
            "reglages": {**R, "sorties": nsort, "course": st["course"] or 40, "bri": bri, "plaque": PLAQUE},
            "trays": trays, "sorties": out_list, "total_a": tot, "liste": liste,
            "manque_sortie": nt > nsort}


def set_cablage(storage_id, data):
    """Enregistre les réglages de la fiche : généraux (barrette, courants, fusible), du meuble (sorties, course)
    et la sortie de chaque tiroir ({tray_id: n}, 0 = automatique)."""
    for reglage, key in ((BARRETTE, "barrette"), (MA_MAX, "ma_max"), (MA_REPOS, "ua_repos"), (FUSIBLE, "fusible")):
        if key in data:
            ecrire(reglage, data[key])
    db = get_db()

    def _i(v, lo, hi):
        try:
            return min(hi, max(lo, int(float(v))))
        except (TypeError, ValueError):
            return None
    if _i(data.get("sorties"), 1, 8) is not None:
        db.execute("UPDATE storages SET led_sorties = ? WHERE id = ?", (_i(data["sorties"], 1, 8), storage_id))
    if _i(data.get("course"), 0, 200) is not None:
        db.execute("UPDATE storages SET led_course = ? WHERE id = ?", (_i(data["course"], 0, 200), storage_id))
    for tid, s in (data.get("tiroirs") or {}).items():
        v = _i(s, 0, 8)
        if v is not None:
            db.execute("UPDATE trays SET led_sortie = ? WHERE id = ? AND storage_id = ?", (v, _i(tid, 0, 10**9), storage_id))
    db.commit()


VERIF = {"first": "#ff0000", "last": "#00ff00"}


def verif_targets(storage_id, tray_id=None):
    """Mode vérification : 1re LED de chaque barrette en rouge, dernière en vert (une barrette posée à l'envers
    se voit tout de suite). Les façades s'allument en blanc."""
    c = cablage(storage_id)
    if not c:
        return []
    out = []
    lay = layout(storage_id)
    for t, lt in zip(c["trays"], lay["trays"]):
        if tray_id and t["id"] != tray_id:
            continue
        for b in t["bars"]:
            out.append({"t": t["id"], "c": b["idx_first"], "leds": [(storage_id, b["first"])], "color": VERIF["first"]})
            if b["last"] != b["first"]:
                out.append({"t": t["id"], "c": b["idx_last"], "leds": [(storage_id, b["last"])], "color": VERIF["last"]})
        out.append({"t": t["id"], "c": None, "leds": [(storage_id, f) for f in lt["fronts"]], "color": CONFIG["facade"]})
    return out
