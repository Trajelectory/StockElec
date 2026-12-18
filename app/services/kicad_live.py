"""Copilote KiCad : lecture du schéma d'un projet (feuilles hiérarchiques comprises),
différences d'une sauvegarde à l'autre, coût par carte et contrôles avant commande.

KiCad n'écrit le .kicad_sch qu'au Ctrl+S : on compare la date de modification
de chaque feuille connue, et on ne relit que si l'une d'elles a bougé.
"""
import os
import re
import threading
import time

from app.services import block_parts, sexpr

_parse, _child, _children = sexpr.parse, sexpr.child, sexpr.children

_cache = {}           # chemin racine → {"sig", "symbols", "files", "error"}
_lock = threading.Lock()


# ───────── Lecture ─────────
def _props(node):
    out = {}
    for c in node:
        if isinstance(c, list) and len(c) >= 3 and c[0] == "property":
            out[str(c[1]).strip().lower()] = str(c[2]).strip()
    return out


def _instances(node):
    """{chemin: référence} des instances d'un symbole (KiCad 7+)."""
    out = {}
    inst = _child(node, "instances")
    for proj in (inst[1:] if inst else []):
        for p in (proj[2:] if isinstance(proj, list) else []):
            if isinstance(p, list) and p and p[0] == "path" and len(p) > 1:
                r = _child(p, "reference")
                if r and len(r) > 1:
                    out[str(p[1])] = str(r[1])
    return out


def _symbol(node, props, ref, path, unannotated):
    lcsc = next((props[k] for k in block_parts._LCSC_KEYS if props.get(k)), "")
    lib = _child(node, "lib_id")
    u = _child(node, "uuid")
    on_board = _child(node, "on_board")
    return {
        "ref": ref, "value": props.get("value", ""), "footprint": props.get("footprint", ""),
        "lcsc": lcsc.upper() if block_parts._LCSC_RE.match(lcsc) else "",
        "mpn": next((props[k] for k in block_parts._MPN_KEYS if props.get(k)), ""),
        "lib_id": lib[1] if lib and len(lib) > 1 else "", "description": props.get("description", ""),
        "sheet": os.path.basename(path), "file": path, "uuid": u[1] if u and len(u) > 1 else "",
        "on_board": not (on_board and len(on_board) > 1 and on_board[1] == "no"),
        "unannotated": unannotated, "datasheet": props.get("datasheet", ""),
    }


def read_project(root_path):
    """(symboles, {fichier: mtime}) du schéma racine et de toutes ses sous-feuilles.

    Une feuille placée deux fois compte deux fois : chaque instance a ses propres
    références, retrouvées par le chemin hiérarchique (/racine/feuille…)."""
    base = os.path.dirname(root_path)
    files, symbols, seen = {}, [], set()
    queue = [(root_path, None)]          # (fichier, chemins d'instance qui y mènent)
    paths_for = {}
    trees = {}
    while queue:
        path, inst_paths = queue.pop(0)
        if path not in trees:
            with open(path, encoding="utf-8", errors="replace") as f:
                trees[path] = _parse(f.read())
            files[path] = os.path.getmtime(path)
        tree = trees[path]
        if inst_paths is None:          # racine
            u = _child(tree, "uuid")
            inst_paths = [f"/{u[1]}" if u and len(u) > 1 else ""]
        paths_for.setdefault(path, []).extend(inst_paths)
        for sh in _children(tree, "sheet"):
            props = _props(sh)
            name = props.get("sheetfile") or props.get("sheet file")
            u = _child(sh, "uuid")
            if not name:
                continue
            sub = os.path.normpath(os.path.join(base, name))
            if not os.path.isfile(sub) or len(paths_for.get(sub, [])) > 64:
                continue
            sid = u[1] if u and len(u) > 1 else ""
            queue.append((sub, [f"{p}/{sid}" for p in inst_paths]))

    for path, inst_paths in paths_for.items():
        for node in trees[path][1:]:
            if not (isinstance(node, list) and node and node[0] == "symbol"):
                continue
            props = _props(node)
            ref0 = props.get("reference", "")
            if not ref0 or ref0.startswith("#") or sexpr.flag(node, "dnp"):
                continue
            in_bom = _child(node, "in_bom")
            if in_bom and len(in_bom) > 1 and in_bom[1] == "no":
                continue
            inst = _instances(node)
            refs = [inst[p] for p in inst_paths if p in inst] or ([next(iter(inst.values()))] if inst else [ref0])
            u = _child(node, "uuid")
            for ref in refs:
                if ref.startswith("#"):
                    continue
                unann = ref.endswith("?")
                key = f"{ref}|{u[1] if u and len(u) > 1 else id(node)}" if unann else ref
                if key in seen:          # autres unités d'un même circuit (U1A, U1B…)
                    continue
                seen.add(key)
                symbols.append(_symbol(node, props, ref, path, unann))
    return symbols, files


def _signature(root_path):
    """Empreinte des dates de modification des feuilles connues ; None si la racine manque."""
    if not os.path.isfile(root_path):
        return None
    known = (_cache.get(root_path) or {}).get("files") or {root_path: 0}
    parts = []
    for p in sorted(known):
        try:
            parts.append(f"{os.path.getmtime(p):.3f}")
        except OSError:
            parts.append("x")
    return "-".join(parts) + f"_{len(parts)}"


def load(root_path):
    """{"sig", "symbols", "files", "error"} ; relu seulement si une feuille a changé."""
    with _lock:
        sig = _signature(root_path)
        if sig is None:
            return {"sig": None, "symbols": [], "files": {}, "error": "missing"}
        cur = _cache.get(root_path)
        if cur and cur["sig"] == sig:
            return cur
        try:
            symbols, files = read_project(root_path)
            cur = {"symbols": symbols, "files": files, "error": None}
        except (OSError, ValueError, IndexError, RecursionError) as e:
            cur = {"symbols": [], "files": {root_path: 0}, "error": str(e)[:200]}
        _cache[root_path] = cur
        cur["sig"] = _signature(root_path)    # avec la liste de feuilles à jour
        return cur


def signature(root_path):
    """Empreinte actuelle, sans relire le schéma (pour le « rien n'a changé »)."""
    with _lock:
        return _signature(root_path)


# ───────── Différences ─────────
_FIELDS = (("value", "valeur"), ("footprint", "empreinte"), ("lcsc", "réf. LCSC"), ("mpn", "MPN"))


def snapshot(parts):
    """{ref: {value, footprint, lcsc, mpn, price, label}} d'après les groupes analysés."""
    out = {}
    for p in parts:
        for ref in p["refs"]:
            if ref.endswith("?"):
                continue
            out[ref] = {"value": p["value"], "footprint": p["footprint"], "lcsc": p["lcsc"], "mpn": p["mpn"],
                        "price": p.get("price"), "label": block_parts.label(p)}
    return out


def _short_fp(fp):
    return (fp or "").split(":")[-1] or "—"


def diff(old, new):
    """Liste de changements, les ajouts identiques regroupés (« R12 R13 10k »)."""
    added, removed, changed = {}, {}, []
    for ref, n in new.items():
        o = old.get(ref)
        if o is None:
            added.setdefault((n["value"], n["footprint"], n["lcsc"], n["mpn"]), []).append(ref)
            continue
        what = []
        for k, name in _FIELDS:
            if (o.get(k) or "") != (n.get(k) or ""):
                a, b = (o.get(k) or "—", n.get(k) or "—") if k != "footprint" else (_short_fp(o.get(k)), _short_fp(n.get(k)))
                what.append({"field": name, "from": a, "to": b})
        if what:
            dp = None if n.get("price") is None or o.get("price") is None else n["price"] - o["price"]
            changed.append({"sign": "~", "refs": [ref], "what": what, "delta": dp})
    for ref, o in old.items():
        if ref not in new:
            removed.setdefault(o.get("label") or o.get("value") or "", []).append((ref, o.get("price")))
    sort = lambda refs: sorted(refs, key=block_parts._ref_key)
    out = []
    for key, refs in added.items():
        price = new[refs[0]].get("price")
        out.append({"sign": "+", "refs": sort(refs), "delta": None if price is None else price * len(refs)})
    out += changed
    for lab, items in removed.items():
        prices = [p for _, p in items]
        out.append({"sign": "-", "refs": sort([r for r, _ in items]), "label": lab,
                    "delta": None if any(p is None for p in prices) else -sum(prices)})
    order = {"+": 0, "~": 1, "-": 2}
    out.sort(key=lambda c: (order[c["sign"]], block_parts._ref_key(c["refs"][0])))
    return out


# ───────── Prix en ligne des pièces absentes du stock ─────────
_web = {}             # réf. LCSC → (horodatage, prix ou None)
_web_lock = threading.Lock()
_web_busy = [False]
_WEB_TTL = 6 * 3600
_WEB_MAX = 10         # pièces par passe, pour ne pas marteler LCSC


def web_price(ref):
    hit = _web.get(ref)
    return hit[1] if hit else None


def fetch_missing_prices(refs):
    """Va chercher en arrière-plan le prix LCSC des réf. inconnues ; visible au rafraîchissement suivant."""
    now = time.time()
    todo = [r for r in dict.fromkeys(refs) if r and (r not in _web or now - _web[r][0] > _WEB_TTL)][:_WEB_MAX]
    if not todo:
        return False
    with _web_lock:
        if _web_busy[0]:
            return True
        _web_busy[0] = True

    def run():
        from app.services import price_watch
        try:
            for i, ref in enumerate(todo):
                try:
                    res = price_watch._FETCH["lcsc"](ref)
                except Exception:   # réseau, format inattendu : on ne bloque pas le copilote
                    res = None
                price = res.get("price") if res and res.get("found") else None
                _web[ref] = (time.time(), {"price": price, "currency": (res or {}).get("currency", ""),
                                           "stock": (res or {}).get("stock")} if res else None)
                if i < len(todo) - 1:
                    time.sleep(0.6)
        finally:
            _web_busy[0] = False

    threading.Thread(target=run, daemon=True).start()
    return True


def is_fetching():
    return _web_busy[0]


# ───────── Contrôles avant commande ─────────
_PASSIVE = re.compile(r"^(R|C|L|FB)\d", re.I)


def checks(parts, badges):
    """Liste de {level: bad|warn|ok, title, text, refs, link?, copy?}."""
    out = []
    names = lambda p: " ".join(p["refs"][:6]) + (" …" if len(p["refs"]) > 6 else "")

    unann = [r for p in parts for r in p["refs"] if r.endswith("?")]
    if unann:
        out.append({"level": "bad", "title": f"{len(unann)} symbole(s) non annoté(s)",
                    "text": "Lance l'annotation dans KiCad (Outils → Annoter le schéma) : sans référence, impossible de faire le lien avec le PCB.",
                    "refs": unann})
    nofp = [p for p in parts if not p["footprint"]]
    if len(nofp) > 3:
        out.append({"level": "bad", "title": f"{len(nofp)} lignes sans empreinte",
                    "text": ", ".join(names(p) for p in nofp[:8]) + ("…" if len(nofp) > 8 else "") + ".",
                    "refs": [r for p in nofp for r in p["refs"]]})
    else:
        for p in nofp:
            out.append({"level": "bad", "title": f"{names(p)} : pas d'empreinte",
                        "text": f"« {block_parts.label(p)} » n'a aucune empreinte assignée.", "refs": p["refs"]})
    for p in parts:
        b = badges.get(p["component_id"]) if p["component_id"] else None
        if b and b.get("eol"):
            out.append({"level": "warn", "title": f"{names(p)} : fin de vie annoncée",
                        "text": "La veille des prix indique un statut « fin de vie » ou « non recommandé ».",
                        "refs": p["refs"], "link": f"/component/{p['component_id']}"})
        if b and b.get("rare"):
            out.append({"level": "bad", "title": f"{names(p)} : se fait rare chez LCSC",
                        "text": "Le stock LCSC est à zéro ou a fondu depuis le dernier mois (veille des prix).",
                        "refs": p["refs"], "link": f"/component/{p['component_id']}"})
    unknown = []
    for p in parts:
        if p["component_id"] or p["lcsc"] or p["mpn"] or any(r.endswith("?") for r in p["refs"]):
            continue
        alt = block_parts.other_packages(p) if _PASSIVE.match(p["refs"][0]) else []
        if alt:
            a = alt[0]
            ref = a["lcsc_part_number"] or ""
            out.append({"level": "warn", "title": f"{names(p)} : empreinte {p['package']}, ton stock est en {a['package']}",
                        "text": f"Tu as « {a['description']} » ({a['quantity']} pcs{', ' + ref if ref else ''}). Change l'empreinte ou commande un {p['package']}.",
                        "refs": p["refs"], "link": f"/component/{a['id']}", "copy": ref})
        else:
            unknown.append(p)
    if len(unknown) > 3:
        out.append({"level": "bad", "title": f"{len(unknown)} lignes ni dans ton stock, ni réf. LCSC ou MPN",
                    "text": "Impossible à commander telles quelles : ajoute un champ LCSC aux symboles ("
                            + ", ".join(f"{names(p)} {block_parts.label(p)}" for p in unknown[:6])
                            + ("…" if len(unknown) > 6 else "") + ").",
                    "refs": [r for p in unknown for r in p["refs"]]})
    else:
        for p in unknown:
            out.append({"level": "bad", "title": f"{names(p)} : ni dans ton stock, ni réf. LCSC ou MPN",
                        "text": f"« {block_parts.label(p)} » : impossible à commander tel quel. Ajoute un champ LCSC au symbole.",
                        "refs": p["refs"]})
    no_lcsc = [p for p in parts if p["component_id"] and not p["lcsc"] and not p.get("stock_lcsc")]
    if no_lcsc:
        out.append({"level": "warn", "title": f"{len(no_lcsc)} ligne(s) sans réf. LCSC",
                    "text": "Pas gênant si tu soudes toi-même ; JLCPCB ne pourra pas les assembler : "
                            + ", ".join(names(p) for p in no_lcsc[:5]) + ("…" if len(no_lcsc) > 5 else "") + ".",
                    "refs": [r for p in no_lcsc for r in p["refs"]]})
    flagged = {r for c in out for r in c["refs"]}
    clean = [p for p in parts if not set(p["refs"]) & flagged]
    if clean:
        out.append({"level": "ok", "title": f"{len(clean)} ligne(s) sans problème",
                    "text": "Empreinte présente, pièce identifiée (stock, réf. LCSC ou MPN).", "refs": []})
    rank = {"bad": 0, "warn": 1, "ok": 2}
    out.sort(key=lambda c: rank[c["level"]])
    return out
