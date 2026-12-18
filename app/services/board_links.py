"""Liaisons entre cartes d'un projet multi-cartes : quel signal arrive sur chaque broche d'un connecteur,
et comparaison broche à broche entre le connecteur d'une carte et celui de la carte qui s'y branche.

La connectivité vient de la netlist exportée par kicad-cli (kicad_netlist) : on ne recalcule pas les fils
et labels à la main. Sans kicad-cli, pas de contrôle (on le dit).
"""
import glob
import os
import re
import time

from app.services import kicad_netlist

CONN_RE = re.compile(r"^(J|P|CN|X|CON)\d", re.I)     # références de connecteurs
_GND = re.compile(r"^(GND|AGND|DGND|PGND|GNDA|GNDD|GNDPWR|VSS|0V|EARTH|GND\d*)$", re.I)
_PWR = re.compile(r"^(\+|-)?(\d+V\d*|\d+V|V\d+V?\d*|VCC|VDD|VBUS|VIN|VBAT|VSYS|V\+|V-|\d+V\d+|\+?\d+(\.\d+)?V)$", re.I)


def sig(sch):
    """Empreinte du schéma et de ses sous-feuilles (même dossier) : change à chaque enregistrement."""
    files = glob.glob(os.path.join(os.path.dirname(sch), "*.kicad_sch")) or [sch]
    st = []
    for f in files:
        try:
            s = os.stat(f)
            st.append(f"{os.path.basename(f)}:{s.st_mtime_ns}:{s.st_size}")
        except OSError:
            pass
    return "|".join(sorted(st))


def nets(sch, cli, wait=90):
    """Netlist du schéma (attend l'export kicad-cli, en fond, au plus `wait` s). (nets|None, état)."""
    if not sch or not os.path.isfile(sch):
        return None, "error:schéma introuvable"
    s = sig(sch)
    t0 = time.time()
    while True:
        data, state = kicad_netlist.get(sch, s, cli)
        if state != "running" or time.time() - t0 > wait:
            return (data if state == "ok" else None), state
        time.sleep(0.15)


def short(net):
    """Nom lisible d'un net : sans le chemin de feuille (« /Alim/+5V » → « +5V »)."""
    return (net or "").rsplit("/", 1)[-1] or net or ""


def connectors(nets_):
    """{ref: {"pins": {pin: net}, "count": nb de broches}} pour les références de type connecteur."""
    out = {}
    for net, nodes in (nets_ or {}).items():
        for ref, pin, fn, typ in nodes:
            if not ref or not CONN_RE.match(ref):
                continue
            c = out.setdefault(ref, {"pins": {}, "count": 0})
            c["pins"][str(pin)] = net
    for c in out.values():
        nums = [int(p) for p in c["pins"] if p.isdigit()]
        c["count"] = max(nums) if nums else len(c["pins"])
    return out


def kind(net):
    """gnd | pwr | nc | auto (net sans nom, généré par KiCad) | sig."""
    if not net or net.startswith("unconnected-"):
        return "nc"
    n = short(net)
    if _GND.match(n):
        return "gnd"
    if _PWR.match(n):
        return "pwr"
    if n.startswith("Net-("):
        return "auto"
    return "sig"


def norm(net):
    return re.sub(r"[\s_\-]", "", short(net)).upper()


def mirror_pin(pin, count, rows):
    """Broche en face quand la carte B est retournée (ou reliée par une nappe) : sur 2 rangées, les rangées
    s'inversent (1↔2, 3↔4…) ; sur 1 rangée, l'ordre s'inverse (1↔N)."""
    if not pin.isdigit():
        return pin
    n = int(pin)
    if rows == 2:
        return str(n + 1 if n % 2 else n - 1)
    return str(count + 1 - n)


def compare(a, b, mirror=False, confirmed=None):
    """Compare deux connecteurs ({"pins", "count"}). Renvoie {state, rows, counts, text}.
    state : ok | warn | bad. Une ligne par broche de A : (pinA, netA, pinB, netB, niveau, message, accepté)."""
    confirmed = confirmed or {}
    rows_out = []
    count = max(a["count"], b["count"])
    numeric = all(p.isdigit() for p in list(a["pins"]) + list(b["pins"]))
    two_rows = numeric and count % 2 == 0 and count >= 4 and a["count"] == b["count"]
    nrows = 2 if two_rows else 1
    head = []
    if a["count"] != b["count"]:
        head.append(f"{a['count']} broches d'un côté, {b['count']} de l'autre")
    # broches numérotées 1..N ; sinon (USB-C : A1, B12…) on compare broche par nom, sans miroir
    pins = [str(i) for i in range(1, count + 1)] if numeric else sorted(set(a["pins"]) | set(b["pins"]),
                                                                       key=lambda p: (p.rstrip("0123456789"), int("0" + "".join(ch for ch in p if ch.isdigit()))))
    bad = warn = ok = 0
    for pa in pins:
        pb = mirror_pin(pa, count, nrows) if (mirror and numeric) else pa
        na, nb = a["pins"].get(pa, ""), b["pins"].get(pb, "")
        ka, kb = kind(na), kind(nb)
        lvl, msg = "ok", ""
        if ka == "nc" and kb == "nc":
            lvl, msg = "free", "libre des deux côtés"
        elif ka == "nc" or kb == "nc":
            lvl, msg = "warn", "non relié côté " + ("A" if ka == "nc" else "B")
        elif {ka, kb} == {"gnd", "pwr"}:
            lvl, msg = "bad", f"court-circuit {short(na) if ka == 'pwr' else short(nb)} → GND à l'enfichage"
        elif ka == "pwr" and kb == "pwr" and norm(na) != norm(nb):
            lvl, msg = "bad", f"alimentations différentes ({short(na)} / {short(nb)})"
        elif (ka in ("gnd", "pwr")) != (kb in ("gnd", "pwr")):
            lvl, msg = "bad", "alimentation face à un signal"
        elif ka == "auto" or kb == "auto":
            lvl, msg = "warn", "signal sans nom (label manquant) : impossible de comparer"
        elif norm(na) != norm(nb):
            lvl, msg = "warn", "noms différents · même signal ?"
        accepted = lvl == "warn" and confirmed.get(pa) in ("same", "nc")
        if accepted:
            lvl = "acc"
        if lvl == "bad":
            bad += 1
        elif lvl == "warn":
            warn += 1
        else:
            ok += 1
        rows_out.append({"pa": pa, "na": short(na) if ka != "nc" else "", "pb": pb, "nb": short(nb) if kb != "nc" else "",
                         "ka": ka, "kb": kb, "lvl": lvl, "msg": msg})
    if head:
        bad += 1
    state = "bad" if bad else ("warn" if warn else "ok")
    parts = head + ([f"{bad - len(head)} erreur{'s' if bad - len(head) > 1 else ''}"] if bad - len(head) > 0 else []) \
        + ([f"{warn} à confirmer"] if warn else [])
    text = " · ".join(parts) if parts else f"{ok}/{count} conformes"
    return {"state": state, "rows": rows_out, "count": count, "two_rows": two_rows,
            "n_bad": bad, "n_warn": warn, "n_ok": ok, "text": text}


def suggest(conns_a, conns_b, min_ratio=0.6):
    """Paires de connecteurs probables entre deux cartes : même nombre de broches et noms de signaux communs
    (essayé droit et en miroir). [(refA, refB, communs, total, miroir)] triées par score."""
    out = []
    for ra, ca in conns_a.items():
        for rb, cb in conns_b.items():
            if ca["count"] != cb["count"] or ca["count"] < 2:
                continue
            best = None
            for mir in (False, True):
                r = compare(ca, cb, mir)
                named = [x for x in r["rows"] if x["ka"] in ("sig", "pwr", "gnd") and x["kb"] in ("sig", "pwr", "gnd")]
                same = sum(1 for x in named if norm(x["na"]) == norm(x["nb"]))
                total = sum(1 for x in r["rows"] if x["lvl"] != "free")
                if total and (best is None or same > best[2]):
                    best = (ra, rb, same, total, mir)
            if best and best[3] and best[2] / best[3] >= min_ratio and best[2] >= 2:
                out.append(best)
    out.sort(key=lambda x: (-x[2] / x[3], -x[2]))
    return out
