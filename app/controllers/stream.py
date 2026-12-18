"""Widgets OBS : petites pages transparentes à ajouter comme sources « Navigateur ».

Chaque widget a sa page (/stream/<nom>) et ses données (/stream/<nom>.json), relues
toutes les quelques secondes par la page. ?demo=1 affiche des données d'exemple, pour
placer le widget dans OBS sans assemblage ni commande en cours.

La plupart suivent l'assemblage guidé : la session active est celle touchée en dernier.
"""
import json
import os
import re
import time
from datetime import datetime

from flask import Blueprint, abort, jsonify, render_template, request, url_for

from app.database import get_db
from app.models import project as proj_model
from app.models import storage as storage_model
from app.models import settings as settings_model
from app.models.assembly import PAUSE_S
from app.services import assembly_plan
from app.services.multimeter import meter

bp = Blueprint("stream", __name__, url_prefix="/stream")


class W:
    """Description d'un widget : clé, titre, texte d'aide, taille conseillée, groupe, options."""
    def __init__(self, key, title, desc, size, group, refresh=2, project=False, param=None):
        self.key, self.title, self.desc, self.size, self.group = key, title, desc, size, group
        self.refresh, self.project, self.param = refresh, project, param      # param = (nom, libellé, défaut)


GROUPS = [("solder", "Pendant la soudure"), ("bench", "Sur le banc"), ("project", "Le projet"), ("notif", "Notifications")]
WIDGETS = [
    W("soudure", "En cours de soudure", "La pièce en cours, sa réf. LCSC, ses repères, la progression et la pièce suivante.", (700, 300), "solder", 1),
    W("plan", "Plan de la carte", "Le PCB du projet : repères de la ligne en cours en surbrillance, ceux déjà soudés en grisé.", (520, 380), "solder", 1),
    W("suivantes", "Prochaines pièces", "Les quatre lignes qui suivent, pour annoncer la suite.", (420, 250), "solder", 2),
    W("face", "Face de la carte", "Face dessus ou dessous, CMS ou traversant : change quand il faut retourner la carte.", (300, 120), "solder", 1),
    W("pieces", "Pièces posées", "Le compteur de pièces posées sur le total, toutes cartes confondues.", (380, 150), "solder", 1),
    W("chrono", "Chrono de session", "Temps de travail (pauses de plus de 10 min exclues), lignes par heure et temps restant estimé.", (380, 150), "solder", 5),
    W("fiche", "Fiche de la pièce", "Les caractéristiques de la pièce en cours et son prix unitaire, pour l'expliquer en direct.", (420, 260), "solder", 2),
    W("tiroir", "Tiroir à ouvrir", "Pendant la préparation du kit : le meuble, le tiroir et les cases à vider.", (440, 300), "solder", 2),
    W("multimetre", "Multimètre", "L'écran du PeakTech en direct : valeur, calibre, voyants, bargraphe, mini et maxi. Se cache quand rien n'est mesuré.",
      (440, 250), "bench", 0.4, param=("veille", "Se cache après (s) sans mesure", 20)),
    W("projet", "Projet du jour", "Nom, état, révision, nombre de composants et coût par carte.", (560, 130), "project", 15, project=True),
    W("presentation", "Fiche du projet", "Une carte de présentation : photo, description, chiffres clés et dépôt. Idéale en début de live.", (560, 330), "project", 15, project=True),
    W("objectif", "Objectif du stream", "Les cartes terminées aujourd'hui sur ton objectif, la carte en cours comptée en partie.", (420, 150), "project", 3, project=True,
      param=("cartes", "Objectif (cartes)", 3)),
    W("bilan", "Bilan de fin d'assemblage", "Apparaît 15 min quand tu termines un assemblage : cartes, pièces, durée, coût.", (520, 200), "project", 5),
    W("copilote", "Copilote KiCad", "Prêt, à commander, à associer et coût, depuis le schéma suivi par le copilote du projet.", (380, 190), "project", 5, project=True,
      param=("boards", "Coût calculé pour (cartes)", 5)),
    W("commande", "Commande reçue", "Une notification de quelques secondes quand tu coches une commande comme reçue.", (440, 110), "notif", 3),
]
_BY_KEY = {w.key: w for w in WIDGETS}

_lines_cache = {}        # session_id → (horodatage, lignes) : l'ordre de soudure coûte une lecture du PCB
_LINES_TTL = 20


def _media(path):
    return f"/media/{os.path.basename(path)}" if path else None


def _refs_txt(refs, n=8):
    return refs if len(refs) <= n else refs[:n - 1] + [f"+{len(refs) - n + 1}"]


def _eur(v):
    return f"{v:.2f} €".replace(".", ",") if v else ""


def _ts(s):
    try:
        return datetime.fromisoformat(s) if s else None
    except ValueError:
        return None


# ───────── Session d'assemblage active ─────────
def _active_session():
    return get_db().execute(
        """SELECT * FROM assembly_sessions WHERE finished_at IS NULL
           ORDER BY COALESCE(NULLIF(updated_at, ''), started_at) DESC, id DESC LIMIT 1""").fetchone()


def _session_lines(sess):
    hit = _lines_cache.get(sess["id"])
    if hit and time.time() - hit[0] < _LINES_TTL:
        return hit[1]
    board, _ = assembly_plan.load_board(sess["project_id"])
    lines = sorted(assembly_plan.lines(sess["project_id"], board), key=lambda x: x["order"])
    _lines_cache[sess["id"]] = (time.time(), lines)
    return lines


def _ctx():
    """Session active, ses lignes dans l'ordre de soudure, ce qui est fait, la ligne en cours."""
    sess = _active_session()
    if not sess:
        return None
    lines = _session_lines(sess)
    if not lines:
        return None
    ids = {x["id"] for x in lines}
    soldered = set(json.loads(sess["soldered"] or "[]")) & ids
    picked = set(json.loads(sess["picked"] or "[]")) & ids
    by_id = {x["id"]: x for x in lines}
    cur = by_id.get(sess["current"]) or next((x for x in lines if x["id"] not in soldered), lines[0])
    return {"sess": sess, "lines": lines, "soldered": soldered, "picked": picked, "cur": cur,
            "boards": sess["boards"], "phase": sess["phase"]}


def _active_time(sess):
    """Secondes de travail, en comptant le moment présent s'il n'y a pas eu de pause depuis le dernier geste."""
    s = sess["active_seconds"] or 0
    last = _ts(sess["updated_at"])
    if last and 0 < (datetime.now() - last).total_seconds() <= PAUSE_S:
        s += int((datetime.now() - last).total_seconds())
    return s


# ───────── Données de chaque widget ─────────
def _soudure(c):
    cur = c["cur"]
    lines = c["lines"]
    after = lines[lines.index(cur) + 1:]
    nxt = next((x for x in after if x["id"] not in c["soldered"]), None)
    img, lcsc = None, ""
    if cur["component_id"]:
        row = get_db().execute("SELECT image_path, lcsc_part_number FROM components WHERE id = ?",
                               (cur["component_id"],)).fetchone()
        if row:
            img, lcsc = _media(row["image_path"]), row["lcsc_part_number"] or ""
    return {
        "phase": c["phase"], "boards": c["boards"], "total": len(lines), "soldered": len(c["soldered"]),
        "picked": len(c["picked"]), "pos": lines.index(cur) + 1,
        "current": {"name": cur["name"], "package": cur["package"], "side": "dessous" if cur["side"] == "B" else "dessus",
                    "tht": cur["tht"], "refs": _refs_txt(cur["refs"]), "qty": cur["per"] * c["boards"],
                    "loc": cur["loc"], "image": img, "lcsc": lcsc, "done": cur["id"] in c["soldered"]},
        "next": {"name": nxt["name"], "refs": _refs_txt(nxt["refs"], 4)} if nxt else None,
    }


def _plan(c):
    done_refs = [r for x in c["lines"] if x["id"] in c["soldered"] for r in x["refs"]]
    return {"board_url": url_for("assembly.board_json", project_id=c["sess"]["project_id"]),
            "project_id": c["sess"]["project_id"], "now": c["cur"]["refs"], "done": done_refs,
            "side": c["cur"]["side"], "name": c["cur"]["name"]}


def _suivantes(c):
    lines, cur = c["lines"], c["cur"]
    i = lines.index(cur)
    rest = [x for x in lines[i + 1:] + lines[:i] if x["id"] not in c["soldered"]][:4]
    return {"items": [{"name": x["name"], "package": x["package"], "qty": x["per"] * c["boards"],
                       "refs": _refs_txt(x["refs"], 4)} for x in rest],
            "left": len(lines) - len(c["soldered"]) - (0 if cur["id"] in c["soldered"] else 1)}


def _face(c):
    return {"side": c["cur"]["side"], "tht": c["cur"]["tht"]}


def _pieces(c):
    total = sum(x["per"] for x in c["lines"]) * c["boards"]
    done = sum(x["per"] for x in c["lines"] if x["id"] in c["soldered"]) * c["boards"]
    return {"done": done, "total": total, "boards": c["boards"]}


def _chrono(c):
    secs = _active_time(c["sess"])
    n, total = len(c["soldered"]), len(c["lines"])
    rate = n / (secs / 3600) if secs >= 120 and n else None
    return {"seconds": secs, "rate": round(rate, 1) if rate else None,
            "eta": int((total - n) / rate * 3600) if rate else None, "done": n, "total": total}


def _fiche(c):
    cur = c["cur"]
    out = {"name": cur["name"], "package": cur["package"], "refs": _refs_txt(cur["refs"], 6), "attrs": [],
           "price": "", "mpn": "", "maker": "", "lcsc": "", "image": None}
    if cur["component_id"]:
        r = get_db().execute("SELECT * FROM components WHERE id = ?", (cur["component_id"],)).fetchone()
        if r:
            try:
                attrs = json.loads(r["attributes"] or "{}")
            except ValueError:
                attrs = {}
            out.update({"attrs": [[k, str(v)] for k, v in list(attrs.items())[:5] if v],
                        "price": _eur(r["unit_price"]) if r["unit_price"] and r["unit_price"] >= 0.01 else
                        (f"{r['unit_price']:.4f} €".replace(".", ",") if r["unit_price"] else ""),
                        "mpn": r["mpn"] or "", "maker": r["manufacturer"] or "", "lcsc": r["lcsc_part_number"] or "",
                        "image": _media(r["image_path"])})
    return out


def _tiroir(c):
    if c["phase"] != "pick":
        return None
    todo = [x for x in c["lines"] if x["tray_id"] and x["id"] not in c["picked"]]
    if not todo:
        return None
    todo.sort(key=lambda x: (x["storage"], x["tray"], x["idx"] or 0))
    tid = todo[0]["tray_id"]
    grid = storage_model.tray_grid(tid)
    if not grid:
        return None
    here = [x for x in c["lines"] if x["tray_id"] == tid]
    want = {x["idx"] for x in here if x["id"] not in c["picked"]}
    got = {x["idx"] for x in here if x["id"] in c["picked"]}
    t = grid["tray"]
    return {"storage": t["storage"], "tray": t["code"], "tray_name": t["name"] or "",
            "prefix": t["prefix"], "cols": t["cols"], "left": len(want),
            "cells": [{"idx": x["idx"], "w": x["w"], "h": x["h"],
                       "st": "todo" if x["idx"] in want else "done" if x["idx"] in got else "used" if x["used"] else ""}
                      for x in grid["cells"]],
            "next": todo[0]["name"]}


def _project_id():
    pid = request.args.get("project", type=int)
    if pid:
        return pid
    sess = _active_session()
    if sess:
        return sess["project_id"]
    row = get_db().execute("SELECT id FROM projects WHERE status != 'archived' ORDER BY updated_at DESC LIMIT 1").fetchone()
    return row["id"] if row else None


def _project_view(pid):
    p = proj_model.get(pid) if pid else None
    if not p:
        return None
    m = proj_model.metrics(pid)
    return p, {"name": p["name"], "revision": p["revision"] or "",
               "status": dict(proj_model.STATUSES).get(p["status"], p["status"]), "status_key": p["status"],
               "lines": m["lines"], "parts": sum((r["quantity"] or 0) for r in proj_model.bom(pid)),
               "cost": _eur(m["cost_per_board"]),
               "cover": url_for("projects.cover", project_id=pid) if proj_model.cover(pid) else None}


def _projet():
    v = _project_view(_project_id())
    return v[1] if v else None


def _plain(md, n=240):
    """Texte brut court depuis une description en Markdown."""
    t = re.sub(r"!\[[^\]]*\]\([^)]*\)|\[([^\]]*)\]\([^)]*\)", r"\1", md or "")
    t = re.sub(r"[#*_`>|-]+", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t if len(t) <= n else t[:n].rsplit(" ", 1)[0] + "…"


def _presentation():
    v = _project_view(_project_id())
    if not v:
        return None
    p, out = v
    repo = (p["repo_url"] or "").strip()
    out.update({"description": _plain(p["description"]),
                "repo": re.sub(r"^https?://(www\.)?", "", repo).rstrip("/"),
                "buildable": proj_model.metrics(p["id"])["buildable"]})
    return out


def _objectif():
    pid = _project_id()
    p = proj_model.get(pid) if pid else None
    if not p:
        return None
    goal = max(1, request.args.get("cartes", type=int) or 3)
    done = get_db().execute(
        """SELECT COALESCE(SUM(boards), 0) FROM assembly_sessions
           WHERE project_id = ? AND finished_at IS NOT NULL AND date(finished_at) = date('now', 'localtime')""",
        (pid,)).fetchone()[0]
    partial, current, pct = 0.0, 0, 0
    c = _ctx()
    if c and c["sess"]["project_id"] == pid and c["lines"]:
        frac = len(c["soldered"]) / len(c["lines"])
        current, pct, partial = c["boards"], round(frac * 100), c["boards"] * frac
    return {"name": p["name"], "goal": goal, "done": done, "partial": round(partial, 2), "current": current, "pct": pct}


def _bilan():
    s = get_db().execute(
        """SELECT * FROM assembly_sessions WHERE finished_at IS NOT NULL
           ORDER BY finished_at DESC LIMIT 1""").fetchone()
    end = _ts(s["finished_at"]) if s else None
    if not end or (datetime.now() - end).total_seconds() > 900:
        return None
    p = proj_model.get(s["project_id"])
    rows = proj_model.bom(s["project_id"])
    m = proj_model.metrics(s["project_id"])
    return {"name": p["name"] if p else "", "boards": s["boards"], "lines": len(rows),
            "pieces": sum((r["quantity"] or 0) for r in rows) * s["boards"],
            "seconds": s["active_seconds"] or 0, "cost": _eur(m["cost_per_board"])}


def _commande():
    o = get_db().execute(
        """SELECT o.id, o.vendor, o.order_number, o.received_at,
                  COUNT(i.id) AS lines, COALESCE(SUM(i.stocked_qty), 0) AS pieces
           FROM orders o LEFT JOIN order_items i ON i.order_id = o.id
           WHERE o.received = 1 AND o.received_at != '' GROUP BY o.id ORDER BY o.received_at DESC LIMIT 1""").fetchone()
    when = _ts(o["received_at"]) if o else None
    if not when or (datetime.now() - when).total_seconds() > 60:
        return None
    top = get_db().execute(
        """SELECT i.stocked_qty, COALESCE(c.description, i.description, i.part) AS name
           FROM order_items i LEFT JOIN components c ON c.id = i.component_id
           WHERE i.order_id = ? ORDER BY i.stocked_qty DESC LIMIT 1""", (o["id"],)).fetchone()
    return {"key": f"{o['id']}:{o['received_at']}", "vendor": o["vendor"] or "Commande",
            "number": o["order_number"] or "", "lines": o["lines"], "pieces": o["pieces"],
            "top": {"name": top["name"], "qty": top["stocked_qty"]} if top and top["stocked_qty"] else None}


# Widgets qui suivent l'assemblage (reçoivent le contexte) et les autres
_FROM_CTX = {"soudure": _soudure, "plan": _plan, "suivantes": _suivantes, "face": _face,
             "pieces": _pieces, "chrono": _chrono, "fiche": _fiche, "tiroir": _tiroir}


def _multimetre():
    meter.touch(settings_model.get("dmm_port", ""))
    return meter.snapshot(request.args.get("veille", 20, type=int))


_OTHER = {"multimetre": _multimetre, "projet": _projet, "presentation": _presentation, "objectif": _objectif, "bilan": _bilan,
          "commande": _commande}
_SOLDER_ONLY = {"face", "plan"}          # sans intérêt pendant la préparation du kit


def _data(name):
    if name in _FROM_CTX:
        c = _ctx()
        if not c or (name in _SOLDER_ONLY and c["phase"] != "solder"):
            return None
        return _FROM_CTX[name](c)
    return _OTHER[name]()


_DEMO = {
    "soudure": {"phase": "solder", "boards": 2, "total": 28, "soldered": 11, "picked": 28, "pos": 12,
                "current": {"name": "NE5532 · double ampli-op", "package": "SOIC-8", "side": "dessus", "tht": False,
                            "refs": ["U3", "U4", "U5", "U6", "U7", "U8", "U9", "+3"], "qty": 20, "loc": "ALX-C2", "image": None,
                            "lcsc": "C7950", "done": False},
                "next": {"name": "100 nF 0603", "refs": ["C1", "C2", "C3", "+21"]}},
    "plan": {"demo": True, "now": ["U3", "U4"], "done": ["R1", "R2", "R3", "C1"], "side": "F", "name": "NE5532 · double ampli-op"},
    "suivantes": {"items": [{"name": "100 nF 0603", "package": "0603", "qty": 48, "refs": ["C1", "C2", "C3", "+21"]},
                            {"name": "10 kΩ ±1 %", "package": "0603", "qty": 40, "refs": ["R1", "R2", "R3", "+17"]},
                            {"name": "10 µF 25 V", "package": "0805", "qty": 8, "refs": ["C30", "C31", "C32", "C33"]},
                            {"name": "AMS1117-3.3", "package": "SOT-223", "qty": 2, "refs": ["U1"]}], "left": 16},
    "face": {"side": "F", "tht": False},
    "pieces": {"done": 61, "total": 186, "boards": 2},
    "chrono": {"seconds": 2834, "rate": 14.0, "eta": 4371, "done": 11, "total": 28},
    "fiche": {"name": "NE5532 · double ampli-op", "package": "SOIC-8", "refs": ["U3", "U4", "U5", "+7"],
              "attrs": [["Type", "Ampli-op double, faible bruit"], ["Slew rate", "9 V/µs"], ["Produit gain-bande", "10 MHz"], ["Alimentation", "±3 à ±20 V"]],
              "price": "0,32 €", "mpn": "NE5532DR", "maker": "Texas Instruments", "lcsc": "C7950", "image": None},
    "tiroir": {"storage": "Alex", "tray": "C", "tray_name": "Tiroir 3", "prefix": "ALX", "cols": 10, "left": 4,
               "cells": [{"idx": i, "w": 1, "h": 1, "st": "todo" if i in (2, 7, 15, 23) else "done" if i in (4, 12) else "used" if i % 3 else ""}
                         for i in range(1, 41)], "next": "NE5532 · double ampli-op"},
    "projet": {"name": "Égaliseur 20 bandes", "revision": "B", "status": "En test", "status_key": "testing",
               "lines": 46, "parts": 142, "cost": "8,53 €", "cover": None},
    "presentation": {"name": "Égaliseur 20 bandes", "revision": "B", "status": "En test", "status_key": "testing",
                     "lines": 46, "parts": 142, "cost": "8,53 €", "cover": None, "buildable": 3,
                     "description": "Égaliseur graphique stéréo 20 bandes : filtres actifs à NE5532, potentiomètres à glissière, VU-mètres à LED et alimentation symétrique ±12 V intégrée.",
                     "repo": "github.com/edouard/eq20"},
    "objectif": {"name": "Égaliseur 20 bandes", "goal": 3, "done": 1, "partial": 0.4, "current": 1, "pct": 40},
    "bilan": {"name": "Égaliseur 20 bandes", "boards": 2, "lines": 46, "pieces": 284, "seconds": 7520, "cost": "8,53 €"},
    "multimetre": {"kind": "V", "mode": "tension continue", "range": "60 V", "txt": "12.47", "neg": False, "ol": False,
                   "prefix": "", "unit": "V", "acdc": "DC", "flags": ["AUTO", "DC"], "color": "#2dd4bf", "frac": 0.2078,
                   "min": "11,98 V", "max": "12,51 V", "since": 134, "verdict": ""},
    "commande": {"key": "demo", "vendor": "LCSC", "number": "WM2611120042", "lines": 24, "pieces": 1250,
                 "top": {"name": "TDA7293V", "qty": 100}},
}


# ───────── Pages ─────────
@bp.route("/<name>")
def widget(name):
    w = _BY_KEY.get(name)
    if not w:
        abort(404)
    pid = _project_id() if w.project else None
    boards = request.args.get("boards", type=int) or 5
    return render_template("stream/widget.html", w=w, name=name, demo=bool(request.args.get("demo")),
                           copilot_url=url_for("copilot.state", project_id=pid, boards=boards, full=1) if name == "copilote" and pid else "",
                           boards=boards, data_url=url_for("stream.data", name=name, **request.args))


@bp.route("/multimetre/etat")
def multimeter_state():
    """Pastille de la page Réglages : le multimètre est-il vu ? (ouvre le port, comme le widget)"""
    meter.touch(settings_model.get("dmm_port", ""))
    resp = jsonify(meter.info())
    resp.headers["Cache-Control"] = "no-store"
    return resp


@bp.route("/<name>.json")
def data(name):
    if name not in _BY_KEY or name == "copilote":     # le copilote lit directement l'état du copilote
        abort(404)
    d = _DEMO[name] if request.args.get("demo") else _data(name)
    resp = jsonify({"active": True, **d} if d else {"active": False})
    resp.headers["Cache-Control"] = "no-store"       # le navigateur d'OBS ne doit jamais resservir une ancienne réponse
    return resp
