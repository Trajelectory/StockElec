"""Copilote KiCad : page plein écran à garder ouverte à côté de KiCad.

La page interroge /state toutes les quelques secondes ; tant que rien n'a
bougé (schéma, PCB, verrou KiCad, associations, netlist), la réponse se
limite à {"unchanged": true}.
"""
import glob
import io
import json
import os
import re
import subprocess
import tempfile
import zipfile
import threading
import time
from datetime import datetime
from html import escape

from flask import Blueprint, render_template, request, jsonify, abort, url_for, Response

from app.database import get_db
from app.models import component as comp_model
from app.models import kicad_copilot as kc
from app.models import price as price_model
from app.models import project as proj_model
from app.models import settings as settings_model
from app.services import block_parts, copilot_add, kicad, kicad_live, kicad_netlist, kicad_pcb_sync, kicad_write, lcsc_lookup, stock_add, stock_search
from app.services.suppliers import lcsc

bp = Blueprint("copilot", __name__, url_prefix="/projects/<int:project_id>/copilote")

_lock = threading.Lock()
_SHEETFILE = re.compile(r'\(property\s+"Sheet ?file"\s+"([^"]+)"', re.I)
_PASSIVE = re.compile(r"^(R|C|L|FB)\d", re.I)


def _project(project_id):
    p = proj_model.get(project_id)
    if p is None:
        abort(404)
    return p


@bp.route("/")
def page(project_id):
    p = _project(project_id)
    cli = settings_model.get("kicad_cli_path", "")
    return render_template("projects/copilot.html", p=p, path=p["kicad_sch"] or "",
                           cli=cli, cli_found=kicad_netlist.find_cli(cli) or "")


# ───────── Choix du schéma ─────────
def _resolve(path):
    """Fichier .kicad_sch racine à partir d'un fichier ou d'un dossier de projet. (chemin, erreur)."""
    path = os.path.expanduser((path or "").strip().strip('"'))
    if not path:
        return None, "Indique le chemin du schéma ou du dossier du projet KiCad."
    if os.path.isdir(path):
        for pro in sorted(glob.glob(os.path.join(path, "*.kicad_pro"))):
            sch = pro[:-len(".kicad_pro")] + ".kicad_sch"
            if os.path.isfile(sch):
                return sch, None
        schs = sorted(glob.glob(os.path.join(path, "*.kicad_sch")))
        if len(schs) > 1:      # la racine est la seule feuille qu'aucune autre n'inclut
            used = set()
            for f in schs:
                with open(f, encoding="utf-8", errors="replace") as fh:
                    used |= set(_SHEETFILE.findall(fh.read()))
            roots = [f for f in schs if os.path.basename(f) not in used]
            schs = roots if len(roots) == 1 else schs
        if len(schs) == 1:
            return schs[0], None
        return None, ("Plusieurs schémas dans ce dossier et aucun .kicad_pro : indique le fichier racine."
                      if schs else "Aucun projet KiCad dans ce dossier.")
    if path.lower().endswith(".kicad_pro"):
        path = path[:-len(".kicad_pro")] + ".kicad_sch"
    if not path.lower().endswith(".kicad_sch"):
        return None, "Ce n'est pas un fichier .kicad_sch."
    if not os.path.isfile(path):
        return None, "Fichier introuvable sur ce PC."
    return path, None


@bp.route("/path", methods=["POST"])
def set_path(project_id):
    p = _project(project_id)
    data = request.get_json(silent=True) or {}
    if "cli" in data:
        cli = (data.get("cli") or "").strip().strip('"')
        if cli and not os.path.isfile(cli):
            return jsonify({"ok": False, "error": "kicad-cli introuvable à cet endroit."})
        settings_model.set("kicad_cli_path", cli)
    if data.get("clear"):
        proj_model.set_kicad(project_id, "")
        kc.clear(project_id)
        return jsonify({"ok": True})
    path, err = _resolve(data.get("path"))
    if err:
        return jsonify({"ok": False, "error": err})
    if path != p["kicad_sch"]:
        proj_model.set_kicad(project_id, path)
        kc.clear(project_id)
    return jsonify({"ok": True, "path": path})


# ───────── Outils ─────────
def _fmt_eur(v):
    """Montant en euros ; les petites sommes gardent 3 chiffres significatifs (0,0009 €)."""
    if v is None:
        return "—"
    return ("−" if v < 0 else "") + price_model.fmt_price(abs(v), "€")


def _nb(n):
    return f"{n:,}".replace(",", " ")


def _cli():
    return kicad_netlist.find_cli(settings_model.get("kicad_cli_path", ""))


def _assoc_version(pid):
    r = get_db().execute("SELECT COUNT(*) AS n, IFNULL(MAX(id), 0) AS m, IFNULL(MAX(created_at), '') AS t "
                         "FROM kicad_assoc WHERE project_id = ?", (pid,)).fetchone()
    return f"{r['n']}.{r['m']}.{r['t']}"


def _signature(p, path):
    """Empreinte de tout ce qui change l'affichage, sans relire le schéma."""
    sig = kicad_live.signature(path)
    if sig is None:
        return None
    pcb = kicad_pcb_sync.pcb_path(path)
    pcb_m = f"{os.path.getmtime(pcb):.1f}" if pcb else "-"
    _, net_state = kicad_netlist.get(path, sig, _cli())
    return "|".join([sig, pcb_m, "L" if kicad_write.is_locked(path) else "u", net_state[:7], _assoc_version(p["id"])])


# ───────── Symboles + associations ─────────
def _symbols(p, data):
    return kc.apply(p["id"], data["symbols"])


def _prices(parts):
    """Prix unitaire de chaque groupe : stock, sinon veille des prix, sinon LCSC en ligne."""
    ids = [x["component_id"] for x in parts if x["component_id"]]
    badges = price_model.badges(ids, 1000) if ids else {}
    web_refs = []
    for x in parts:
        b = badges.get(x["component_id"]) if x["component_id"] else None
        lcsc = x["lcsc"] or x.get("stock_lcsc")
        if x["unit_price"]:
            x["price"] = x["unit_price"]
        elif b and b.get("price"):
            x["price"] = b["price"]
        elif lcsc:
            w = kicad_live.web_price(lcsc)
            x["price"] = w.get("price") if w and w.get("price") else None
            if not w:
                web_refs.append(lcsc)
        else:
            x["price"] = None
    return badges, web_refs


def _rows(parts, places, reserved, boards):
    rows = []
    for x in parts:
        cid = x["component_id"]
        need = x["count"] * boards
        have = (x["quantity"] or 0) if cid else 0
        res_q, res_names = reserved.get(cid, (0, [])) if cid else (0, [])
        free = max(0, have - res_q)
        missing = max(0, need - free) if cid else need
        loc = (places.get(cid) or {}).get("loc", "") if cid else ""
        ident = bool(cid or x["lcsc"] or x["mpn"])
        if not cid and not (x["lcsc"] or x["mpn"]):
            group = "assoc"
            alt = block_parts.other_packages(x) if _PASSIVE.match(x["refs"][0]) else []
            pill, tone = (f"stock en {alt[0]['package']}", "warn") if alt else ("à associer", "off")
        elif missing:
            group = "order"
            if not cid:
                pill, tone = "pas en stock", "warn"
            elif have <= 0:
                pill, tone = "épuisé", "warn"
            elif have >= need:
                pill, tone = f"manque {missing} (réservé)", "warn"
            else:
                pill, tone = f"manque {missing}", "warn"
        else:
            group = "stock"
            pill, tone = "prêt", "ok"
        rows.append({
            "key": "|".join(x["refs"]), "refs": x["refs"], "name": block_parts.label(x),
            "value": x["value"], "package": x["package"],
            "footprint": x["footprint"].split(":")[-1], "lcsc": x["lcsc"] or x.get("stock_lcsc") or "",
            "mpn": x["mpn"], "loc": loc, "have": have if cid else None, "need": need, "missing": missing,
            "reserved": res_q, "reserved_by": ", ".join(n for n in res_names if n)[:60],
            "total": _fmt_eur(x["price"] * need) if x.get("price") is not None else "—",
            "pill": pill, "tone": tone, "group": group, "component_id": cid, "orderable": ident,
            "datasheet": x.get("datasheet_url") or (x.get("datasheet") if (x.get("datasheet") or "").startswith("http") else ""),
            "pending": bool(x.get("pending")), "unannotated": any(r.endswith("?") for r in x["refs"]),
        })
    return rows


# ───────── Journal ─────────
def _track(p, data, parts):
    """Compare avec l'instantané précédent ; ajoute une entrée au journal si des composants ont changé."""
    with _lock:
        fresh = proj_model.get(p["id"])
        try:
            snap = json.loads(fresh["kicad_snapshot"] or "{}")
        except ValueError:
            snap = {}
        if snap.get("sig") == data["sig"] and snap.get("path") == p["kicad_sch"]:
            return
        new = kicad_live.snapshot(parts)
        body = json.dumps({"sig": data["sig"], "path": p["kicad_sch"], "refs": new})
        first = snap.get("refs") is None or snap.get("path") != p["kicad_sch"]
        items = [] if first else kicad_live.diff(snap["refs"], new)
        proj_model.save_kicad_state(p["id"], body)
        if items:
            deltas = [c["delta"] for c in items]
            priced = [x for x in parts if x.get("price") is not None]
            cost = sum(x["price"] * x["count"] for x in priced)
            kc.add_entry(p["id"], items, sum(d for d in deltas if d is not None), cost,
                         any(d is None for d in deltas) or len(priced) < len(parts))


def _short_items(items):
    sign = {"+": "+", "~": "~", "-": "−"}
    return " ".join(sign[c["sign"]] + (c["refs"][0] if len(c["refs"]) == 1 else f"{c['refs'][0]}…") for c in items[:8]) \
        + (" …" if len(items) > 8 else "")


def _change_view(c, by_ref, places):
    p = by_ref.get(c["refs"][0])
    out = {"sign": c["sign"], "refs": c["refs"], "loc": "", "price": "", "sub": "", "name": ""}
    if c["sign"] == "-":
        out.update(name=c.get("label") or "", sub="retiré du schéma",
                   price=_fmt_eur(c["delta"]) if c.get("delta") else "")
        return out
    if not p:
        return out
    out["name"] = block_parts.label(p)
    if c["sign"] == "~":
        out["name"] = " · ".join(f"{w['from']} → {w['to']}" for w in c["what"])
    if p["component_id"]:
        out["loc"] = (places.get(p["component_id"]) or {}).get("loc", "")
        out["sub"] = f"en stock : {_nb(p['quantity'] or 0)}"
    else:
        out["sub"] = "pas dans ton stock" + ("" if p["lcsc"] or p["mpn"] else " · aucune réf. fournisseur")
    if c["sign"] == "~":
        out["sub"] = ", ".join(w["field"] for w in c["what"]) + " · " + out["sub"]
    if c.get("delta"):
        out["price"] = ("+" if c["delta"] > 0 else "") + _fmt_eur(c["delta"])
    return out


def _journal_view(entries):
    out = []
    today = datetime.now().date()
    for e in entries:
        d = datetime.fromtimestamp(e["at"])
        when = d.strftime("%H:%M") if d.date() == today else ("hier" if (today - d.date()).days == 1 else d.strftime("%d/%m"))
        out.append({"id": e["id"], "when": when, "what": _short_items(e["items"]),
                    "sub": (("+" if (e["delta"] or 0) > 0 else "") + _fmt_eur(e["delta"]) + " / carte") if e["delta"] else
                           f"{len(e['items'])} changement(s)",
                    "in_notebook": bool(e["in_notebook"]), "tone": "add" if all(c["sign"] == "+" for c in e["items"]) else "mix"})
    return out


# ───────── État ─────────
@bp.route("/state")
def state(project_id):
    p = _project(project_id)
    path = p["kicad_sch"] or ""
    if not path:
        return jsonify({"status": "setup"})
    boards = max(1, min(999, request.args.get("boards", type=int) or 1))
    sig = _signature(p, path)
    if sig is None:
        return jsonify({"status": "missing", "path": path, "file": os.path.basename(path)})
    sig = f"{sig}|{boards}"
    if request.args.get("sig") == sig and not request.args.get("full"):
        return jsonify({"unchanged": True, "sig": sig, "now": time.time(), "fetching": kicad_live.is_fetching()})

    data = kicad_live.load(path)
    if data["error"]:
        return jsonify({"status": "error", "path": path, "file": os.path.basename(path), "error": data["error"], "sig": sig})
    symbols = _symbols(p, data)
    parts = block_parts.stock_parts(symbols)
    pend_refs = {s["ref"] for s in symbols if s.get("pending")}
    for x in parts:
        x["pending"] = bool(set(x["refs"]) & pend_refs)
    badges, web_refs = _prices(parts)
    fetching = kicad_live.fetch_missing_prices(web_refs) if web_refs else kicad_live.is_fetching()
    _track(p, data, parts)

    ids = [x["component_id"] for x in parts if x["component_id"]]
    places = proj_model.placements(ids)
    reserved = kc.reserved_elsewhere(ids, project_id)
    rows = _rows(parts, places, reserved, boards)
    by_ref = {r: x for x in parts for r in x["refs"]}

    # Contrôles
    locked = kicad_write.is_locked(path)
    pcb_file, fps = kicad_pcb_sync.footprints(path)
    pcb_diff = kicad_pcb_sync.compare(symbols, fps) if fps is not None else None
    checks = []
    pcb_check = kicad_pcb_sync.check(pcb_diff) if pcb_diff else None
    if pcb_check:
        checks.append(pcb_check)
    checks += kicad_live.checks(parts, badges)
    for r in rows:
        if r["reserved"] and r["component_id"] and r["have"] >= r["need"] and r["missing"]:
            checks.append({"level": "warn", "title": f"{' '.join(r['refs'][:4])} : {_nb(r['have'])} en stock, {_nb(r['reserved'])} réservés",
                           "text": f"Réservés pour {r['reserved_by'] or 'un autre projet'}. Il en manque {r['missing']} pour {boards} carte(s).",
                           "refs": r["refs"], "link": f"/component/{r['component_id']}", "tag": ""})
    nets, net_state = kicad_netlist.get(path, data["sig"], _cli())
    if nets:
        checks += kicad_netlist.checks(nets)
    rank = {"bad": 0, "warn": 1, "ok": 2}
    checks.sort(key=lambda c: rank[c["level"]])

    # Associations en attente
    assoc = kc.associations(project_id)
    sym_by_ref = {s["ref"]: s for s in symbols}
    pending = []
    for ref, a in assoc.items():
        s = sym_by_ref.get(ref)
        lcsc = a["comp_lcsc"] or a["lcsc"] or ""
        pending.append({"ref": ref, "name": a["description"] or "", "lcsc": lcsc, "writable": bool(lcsc and s),
                        "sheet": s["sheet"] if s else ""})
    pending.sort(key=lambda x: block_parts._ref_key(x["ref"]))

    # Journal
    entries = kc.journal(project_id, 30)
    last = entries[0] if entries else None
    series = [e["cost"] for e in reversed(entries) if e["cost"] is not None]

    priced = [x for x in parts if x.get("price") is not None]
    cost = sum(x["price"] * x["count"] for x in priced)
    order = [r for r in rows if r["group"] == "order"]
    n_assoc = sum(1 for r in rows if r["group"] == "assoc")
    _, n_cpl = kicad_pcb_sync.cpl_csv(fps) if fps else ("", 0)
    saved = max(data["files"].values() or [0])
    pcb_m = os.path.getmtime(pcb_file) if pcb_file else None
    pcb_late = bool(pcb_diff and (pcb_diff["missing"] or pcb_diff["extra"] or pcb_diff["changed"]))
    return jsonify({
        "status": "ok", "sig": sig, "now": time.time(), "path": path, "file": os.path.basename(path),
        "sheets": len(data["files"]), "saved_at": saved, "fetching": fetching, "boards": boards,
        "locked": locked,
        "pcb": {"file": os.path.basename(pcb_file), "saved_at": pcb_m, "late": pcb_late} if pcb_file else None,
        "summary": {"lines": len(parts), "ready": sum(1 for r in rows if r["group"] == "stock"),
                    "order": len(order), "assoc": n_assoc,
                    "cost": _fmt_eur(cost) if priced else "—", "total": _fmt_eur(cost * boards) if priced else "—",
                    "partial": len(priced) < len(parts),
                    "bad": sum(1 for c in checks if c["level"] == "bad"),
                    "warn": sum(1 for c in checks if c["level"] == "warn")},
        "rows": rows,
        "changes": ({"at": last["at"], "delta": (("+" if last["delta"] > 0 else "") + _fmt_eur(last["delta"])) if last["delta"] else "",
                     "up": (last["delta"] or 0) > 0, "partial": bool(last["partial"]),
                     "items": [_change_view(c, by_ref, places) for c in last["items"]]} if last else None),
        "journal": _journal_view(entries), "series": series[-30:],
        "journal_new": sum(1 for e in entries if not e["in_notebook"]),
        "checks": checks, "netlist": net_state.split(":")[0], "netlist_error": net_state.partition(":")[2],
        "pending": pending,
        "export": {"bom_lines": len(parts), "bom_nolcsc": sum(1 for x in parts if not (x["lcsc"] or x.get("stock_lcsc"))),
                   "cpl": n_cpl, "has_pcb": bool(pcb_file), "pcb_late": pcb_late},
        "urls": {"order": url_for("orders.new", source="kicad", project=project_id, vendor="LCSC", boards=boards),
                 "bom": url_for("copilot.export_bom", project_id=project_id),
                 "cpl": url_for("copilot.export_cpl", project_id=project_id),
                 "zip": url_for("copilot.export_zip", project_id=project_id)},
        "cli": bool(_cli()),
    })


# ───────── Association depuis le stock ─────────
@bp.route("/assoc/search")
def assoc_search(project_id):
    """Pièces du stock pour une ligne sans réf. : celles déjà utilisées dans tes autres projets d'abord."""
    q = (request.args.get("q") or "").strip()
    if not q:
        return jsonify({"rows": [], "total": 0, "q": q})
    rows, total = comp_model.search_page(stock_search.parse(q), sort="quantity", order="desc", per_page=24)
    if not rows and " " in q:                          # « 10uF 0603 » sans résultat : on retente la valeur seule
        q2 = q.split()[0]
        rows, total = comp_model.search_page(stock_search.parse(q2), sort="quantity", order="desc", per_page=24)
    use = kc.usage_counts([r["id"] for r in rows], project_id)
    places = proj_model.placements([r["id"] for r in rows])
    rows = sorted(rows, key=lambda r: (-use.get(r["id"], 0), -(r["quantity"] or 0)))[:8]
    out = []
    for i, r in enumerate(rows):
        n = use.get(r["id"], 0)
        out.append({"id": r["id"], "name": r["description"] or r["mpn"] or r["lcsc_part_number"],
                    "sub": " · ".join(b for b in [r["lcsc_part_number"] or "sans réf. LCSC", r["package"] or "", r["manufacturer"] or ""] if b),
                    "lcsc": r["lcsc_part_number"] or "", "qty": r["quantity"] or 0,
                    "loc": (places.get(r["id"]) or {}).get("loc", ""),
                    "usual": i == 0 and n > 0, "usage": n})
    return jsonify({"rows": out, "total": total, "q": q})


def _targets(path, refs, lcsc_for):
    """[(fichier, uuid, lcsc)] uniques pour les références données (feuilles multi-instances : une fois)."""
    data = kicad_live.load(path)
    seen, out = set(), []
    for s in data["symbols"]:
        if s["ref"] in refs and s["uuid"] and lcsc_for(s["ref"]):
            k = (s["file"], s["uuid"])
            if k not in seen:
                seen.add(k)
                out.append((s["file"], s["uuid"], lcsc_for(s["ref"])))
    return out


def _link(p, refs, comp):
    """Associe une pièce du stock à des symboles ; écrit le champ LCSC si le schéma est fermé.
    Renvoie (écrit dans le schéma ?, message)."""
    syms = {s["ref"]: s for s in kicad_live.load(p["kicad_sch"])["symbols"]}
    lcsc = comp["lcsc_part_number"] or ""
    for ref in refs:
        s = syms.get(ref)
        if s:
            kc.associate(p["id"], [ref], s["value"], s["footprint"], comp["id"], lcsc)
    if not kicad_write.is_locked(p["kicad_sch"]) and lcsc:
        done, errors = kicad_write.write_all(_targets(p["kicad_sch"], set(refs), lambda r: lcsc))
        if done and not errors:
            return True, f"Champ LCSC {lcsc} écrit dans le schéma (copie .stockelec.bak à côté)."
        return False, "Associé, mais l'écriture a échoué : " + "; ".join(errors)
    if lcsc:
        return False, "Associé dans StockElec. Schéma ouvert dans KiCad : copie la réf. dans le symbole, ou écris-la quand tu fermes le schéma."
    return False, "Associé dans StockElec. Cette pièce n'a pas de réf. LCSC : rien à écrire dans le schéma."


def _refs(data):
    return [r for r in data.get("refs") or [] if r and not r.endswith("?")]


@bp.route("/assoc", methods=["POST"])
def associate(project_id):
    p = _project(project_id)
    data = request.get_json(silent=True) or {}
    refs = _refs(data)
    comp = comp_model.get(data.get("component_id") or 0)
    if not refs or not comp or not p["kicad_sch"]:
        return jsonify({"ok": False, "error": "Choisis une pièce (les symboles non annotés ne peuvent pas être associés)."})
    written, msg = _link(p, refs, comp)
    return jsonify({"ok": True, "written": written, "message": msg})


# ───────── Chez LCSC : pièces absentes du stock ─────────
@bp.route("/lcsc/search")
def lcsc_search(project_id):
    """Recherche chez LCSC (endpoint du site, non officiel), avec ce qui est déjà en stock signalé."""
    _project(project_id)
    q = (request.args.get("q") or "").strip()
    try:
        rows = lcsc_lookup.search_marked(q)
    except lcsc.SearchError as e:
        return jsonify({"ok": False, "rows": [], "q": q, "error": f"LCSC ne répond pas ({e})."})
    return jsonify({"ok": True, "rows": rows, "q": q})


@bp.route("/lcsc/take", methods=["POST"])
def lcsc_take(project_id):
    """Pièce LCSC choisie : fiche dans le stock (quantité 0), génération KiCad, association."""
    p = _project(project_id)
    data = request.get_json(silent=True) or {}
    ref = (data.get("lcsc") or "").strip().upper()
    refs = _refs(data)
    if not lcsc.matches(ref) or not refs or not p["kicad_sch"]:
        return jsonify({"ok": False, "error": "Référence LCSC ou symboles manquants."})
    comp = comp_model.get_by_lcsc(ref)
    created = False
    if not comp:
        info = lcsc.fetch(ref)
        if not info:
            return jsonify({"ok": False, "error": f"Impossible de lire la fiche {ref} chez LCSC."})
        cid, created = stock_add.add_or_restock(info, quantity=0)
        comp = comp_model.get(cid)
    else:
        comp = comp_model.get(comp["id"])

    kicad_state = lcsc_lookup.kicad_generate(ref)
    written, msg = _link(p, refs, comp)
    return jsonify({"ok": True, "written": written, "created": created, "component_id": comp["id"],
                    "kicad": kicad_state, "lcsc": ref,
                    "message": (f"{ref} ajouté au stock (quantité 0). " if created else "") + msg})


@bp.route("/lcsc/kicad", methods=["POST"])
def lcsc_kicad(project_id):
    """Où en est la génération KiCad d'une réf. : noms à utiliser dans KiCad une fois prête."""
    _project(project_id)
    ref = ((request.get_json(silent=True) or {}).get("lcsc") or "").strip().upper()
    if not lcsc.matches(ref):
        return jsonify({"ok": False, "error": "Référence LCSC invalide."})
    entry = kicad.library_entry(ref, lcsc_lookup.kicad_dir(), lcsc_lookup.kicad_prefix())
    if entry:
        return jsonify({"ok": True, "state": "done", **entry, "register_url": url_for("kicad.register")})
    log = kicad.last_log(ref)
    if log and log["status"] in ("skip", "warn", "error"):
        return jsonify({"ok": True, "state": "failed", "message": log["msg"]})
    return jsonify({"ok": True, "state": "running"})


@bp.route("/assoc/forget", methods=["POST"])
def assoc_forget(project_id):
    _project(project_id)
    kc.forget(project_id, (request.get_json(silent=True) or {}).get("refs") or [])
    return jsonify({"ok": True})


@bp.route("/write", methods=["POST"])
def write(project_id):
    """Écrit toutes les associations en attente dans le schéma (KiCad fermé)."""
    p = _project(project_id)
    if not p["kicad_sch"]:
        return jsonify({"ok": False, "error": "Aucun schéma suivi."})
    if kicad_write.is_locked(p["kicad_sch"]):
        return jsonify({"ok": False, "error": "Le schéma est ouvert dans KiCad : ferme-le d'abord, sinon KiCad écraserait le changement."})
    assoc = kc.associations(project_id)
    lcsc_of = lambda r: (assoc[r]["comp_lcsc"] or assoc[r]["lcsc"]) if r in assoc else ""
    targets = _targets(p["kicad_sch"], set(assoc), lcsc_of)
    if not targets:
        return jsonify({"ok": False, "error": "Rien à écrire (pièces sans réf. LCSC ?)."})
    done, errors = kicad_write.write_all(targets)
    return jsonify({"ok": not errors, "done": done, "error": "; ".join(errors)})


# ───────── Journal → carnet ─────────
@bp.route("/journal/notebook", methods=["POST"])
def journal_to_notebook(project_id):
    p = _project(project_id)
    entries = [e for e in reversed(kc.journal(project_id, 200)) if not e["in_notebook"]]
    if not entries:
        return jsonify({"ok": True, "added": 0})
    lis = []
    for e in entries:
        bits = []
        for c in e["items"]:
            refs = " ".join(c["refs"])
            if c["sign"] == "~":
                bits.append(f"~{refs} " + ", ".join(f"{w['from']} → {w['to']}" for w in c["what"]))
            elif c["sign"] == "-":
                bits.append(f"−{refs} {c.get('label') or ''}".strip())
            else:
                bits.append(f"+{refs}")
        when = datetime.fromtimestamp(e["at"]).strftime("%d/%m %H:%M")
        cost = f" ({'+' if e['delta'] > 0 else ''}{_fmt_eur(e['delta'])} / carte)" if e["delta"] else ""
        lis.append(f"<li><strong>{when}</strong> — {escape(' ; '.join(bits))}{escape(cost)}</li>")
    html = (f"<h3>Copilote KiCad · {escape(os.path.basename(p['kicad_sch'] or ''))}</h3><ul>{''.join(lis)}</ul>")
    proj_model.save_notebook(project_id, proj_model.notebook(project_id) + html)
    kc.mark_in_notebook([e["id"] for e in entries])
    return jsonify({"ok": True, "added": len(entries)})


# ───────── Exports JLCPCB ─────────
def _csv(text, name):
    return Response("﻿" + text, mimetype="text/csv",
                    headers={"Content-Disposition": f'attachment; filename="{name}"'})


@bp.route("/export/bom.csv")
def export_bom(project_id):
    p = _project(project_id)
    if not p["kicad_sch"]:
        abort(404)
    data = kicad_live.load(p["kicad_sch"])
    parts = block_parts.stock_parts(_symbols(p, data))
    base = os.path.splitext(os.path.basename(p["kicad_sch"]))[0]
    return _csv(kicad_pcb_sync.bom_csv(parts), f"{base}_BOM_JLCPCB.csv")


@bp.route("/export/cpl.csv")
def export_cpl(project_id):
    p = _project(project_id)
    if not p["kicad_sch"]:
        abort(404)
    pcb, fps = kicad_pcb_sync.footprints(p["kicad_sch"])
    if not fps:
        abort(404)
    text, _ = kicad_pcb_sync.cpl_csv(fps)
    base = os.path.splitext(os.path.basename(pcb))[0]
    return _csv(text, f"{base}_CPL_JLCPCB.csv")


# ───────── Nomenclature du projet ─────────
@bp.route("/bom", methods=["POST"])
def write_bom(project_id):
    """Remplace la nomenclature du projet par celle du schéma (pièces reliées au stock)."""
    p = _project(project_id)
    if not p["kicad_sch"]:
        return jsonify({"ok": False, "error": "Aucun schéma suivi."})
    data = kicad_live.load(p["kicad_sch"])
    if data["error"] or not data["symbols"]:
        return jsonify({"ok": False, "error": "Schéma illisible ou vide."})
    parts = block_parts.stock_parts(_symbols(p, data))
    lines = [{"designator": ", ".join(x["refs"]), "value": x["value"], "package": x["package"] or x["footprint"].split(":")[-1],
              "mpn": x["mpn"], "lcsc": x["lcsc"] or x.get("stock_lcsc") or "", "quantity": x["count"],
              "component_id": x["component_id"], "comment": "copilote KiCad"} for x in parts]
    proj_model.set_bom(project_id, lines)
    proj_model.log(project_id, "bom", f"Nomenclature reprise du schéma {os.path.basename(p['kicad_sch'])} ({len(lines)} lignes)")
    return jsonify({"ok": True, "lines": len(lines)})


@bp.route("/export/jlc.zip")
def export_zip(project_id):
    """Un seul zip pour JLCPCB : BOM + CPL (+ Gerbers et perçages si kicad-cli est disponible)."""
    p = _project(project_id)
    if not p["kicad_sch"]:
        abort(404)
    data = kicad_live.load(p["kicad_sch"])
    parts = block_parts.stock_parts(_symbols(p, data))
    base = os.path.splitext(os.path.basename(p["kicad_sch"]))[0]
    buf = io.BytesIO()
    notes = []
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr(f"{base}_BOM_JLCPCB.csv", "\ufeff" + kicad_pcb_sync.bom_csv(parts))
        pcb, fps = kicad_pcb_sync.footprints(p["kicad_sch"])
        if fps:
            text, _ = kicad_pcb_sync.cpl_csv(fps)
            z.writestr(f"{base}_CPL_JLCPCB.csv", "\ufeff" + text)
        else:
            notes.append("Pas de PCB trouvé : pas de CPL ni de Gerbers.")
        cli = _cli()
        if pcb and cli:
            with tempfile.TemporaryDirectory() as tmp:
                out = os.path.join(tmp, "gerbers")
                os.makedirs(out)
                try:
                    for cmd in (["pcb", "export", "gerbers", "-o", out + os.sep, pcb],
                                ["pcb", "export", "drill", "-o", out + os.sep, pcb]):
                        subprocess.run([cli, *cmd], check=True, capture_output=True, timeout=120)
                    gz = io.BytesIO()
                    with zipfile.ZipFile(gz, "w", zipfile.ZIP_DEFLATED) as g:
                        for f in sorted(os.listdir(out)):
                            g.write(os.path.join(out, f), f)
                    z.writestr(f"{base}_Gerbers.zip", gz.getvalue())
                except subprocess.CalledProcessError as e:
                    err = (e.stderr or b"").decode(errors="replace").strip().splitlines()
                    notes.append(f"Gerbers non générés : « kicad-cli {' '.join(e.cmd[1:4])} » a échoué"
                                 + (f" : {err[-1]}" if err else ".") + "\nVersion de KiCad trop ancienne ? (Gerbers en ligne de commande : KiCad 8 ou plus)")
                except (subprocess.SubprocessError, OSError) as e:
                    notes.append(f"Gerbers non générés : kicad-cli n'a pas pu être lancé ({e.__class__.__name__}).")
        elif pcb:
            notes.append("Gerbers non générés : kicad-cli introuvable (réglages du copilote).")
        if notes:
            z.writestr("A_LIRE.txt", "\n".join(notes) + "\n")
    return Response(buf.getvalue(), mimetype="application/zip",
                    headers={"Content-Disposition": f'attachment; filename="{base}_JLCPCB.zip"'})


# ───────── Onglet « Ajouter » ─────────
@bp.route("/ajouter/recherche")
def add_search(project_id):
    _project(project_id)
    return jsonify({"ok": True, **copilot_add.search(request.args.get("q", ""))})


@bp.route("/ajouter/prendre", methods=["POST"])
def add_take(project_id):
    _project(project_id)
    ok, res = copilot_add.take((request.get_json(silent=True) or {}).get("lcsc"))
    return jsonify({"ok": True, **res} if ok else {"ok": False, "error": res})


@bp.route("/ajouter/fiche")
def add_fiche(project_id):
    _project(project_id)
    f = copilot_add.fiche(component_id=request.args.get("id", type=int), ref=request.args.get("lcsc"))
    if not f:
        return jsonify({"ok": False, "error": "Fiche introuvable."})
    return jsonify({"ok": True, **f, "register_url": url_for("kicad.register")})


@bp.route("/ajouter/habituelles")
def add_usual(project_id):
    _project(project_id)
    return jsonify({"ok": True, "rows": copilot_add.usual()})


@bp.route("/ajouter/resistances")
def add_resistors(project_id):
    _project(project_id)
    return jsonify({"ok": True, "rows": copilot_add.resistors()})
