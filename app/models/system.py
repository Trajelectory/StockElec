"""Projets multi-cartes (« systèmes ») : un projet qui regroupe des cartes.

Chaque carte reste un projet normal (BOM, révision, statut, fichiers, copilote). Le système ajoute :
le rôle et la quantité de chaque carte, la nomenclature additionnée, la fabrication groupée, les liaisons
entre connecteurs (contrôle broche à broche) et les révisions testées ensemble.
"""
import json

from app.database import get_db
from app.models import project as proj_model

ROLES = [("main", "Carte principale"), ("under", "Sous la principale"), ("ext", "Extension"), ("other", "Autre")]
ROLE_NAMES = dict(ROLES)
_ROLE_ORDER = {r: i for i, (r, _) in enumerate(ROLES)}


def is_system(p):
    return bool(p) and (p["kind"] or "board") == "system"


def create(name, description=""):
    pid = proj_model.create({"name": name, "description": description, "status": "wip"})
    db = get_db()
    db.execute("UPDATE projects SET kind = 'system' WHERE id = ?", (pid,))
    db.commit()
    proj_model.log(pid, "create", "Projet multi-cartes créé")
    return pid


def systems():
    return get_db().execute("SELECT * FROM projects WHERE kind = 'system' ORDER BY updated_at DESC").fetchall()


def boards(sid):
    rows = get_db().execute("SELECT * FROM projects WHERE parent_id = ? AND IFNULL(kind, 'board') != 'system'",
                            (sid,)).fetchall()
    return sorted(rows, key=lambda p: (_ROLE_ORDER.get(p["board_role"] or "ext", 9), p["board_pos"] or 0, p["name"].lower()))


def system_of(p):
    if not p or not p["parent_id"]:
        return None
    s = proj_model.get(p["parent_id"])
    return s if is_system(s) else None


def add_board(sid, pid, role="ext", qty=1):
    role = role if role in ROLE_NAMES else "ext"
    db = get_db()
    pos = db.execute("SELECT IFNULL(MAX(board_pos), 0) + 1 FROM projects WHERE parent_id = ?", (sid,)).fetchone()[0]
    db.execute("UPDATE projects SET parent_id = ?, board_role = ?, board_qty = ?, board_pos = ? WHERE id = ? AND id != ?",
               (sid, role, max(1, int(qty or 1)), pos, pid, sid))
    db.commit()
    proj_model.touch(sid)


def set_board(pid, role=None, qty=None, pos=None):
    db = get_db()
    if role in ROLE_NAMES:
        db.execute("UPDATE projects SET board_role = ? WHERE id = ?", (role, pid))
    if qty is not None:
        db.execute("UPDATE projects SET board_qty = ? WHERE id = ?", (max(1, min(9999, int(qty))), pid))
    if pos is not None:
        db.execute("UPDATE projects SET board_pos = ? WHERE id = ?", (int(pos), pid))
    db.commit()


def remove_board(sid, pid):
    """La carte redevient un projet indépendant ; ses liaisons dans le système sont supprimées."""
    db = get_db()
    db.execute("UPDATE projects SET parent_id = NULL, board_role = '', board_qty = 1 WHERE id = ? AND parent_id = ?", (pid, sid))
    db.execute("DELETE FROM board_links WHERE system_id = ? AND (a_project = ? OR b_project = ?)", (sid, pid, pid))
    db.commit()


def dissolve(sid):
    """Supprime le système sans toucher aux cartes (elles redeviennent indépendantes)."""
    db = get_db()
    db.execute("UPDATE projects SET parent_id = NULL, board_role = '', board_qty = 1 WHERE parent_id = ?", (sid,))
    db.execute("DELETE FROM projects WHERE id = ? AND kind = 'system'", (sid,))
    db.commit()


# ───────── Nomenclature additionnée ─────────
def _line_key(r):
    if r["component_id"]:
        return ("c", r["component_id"])
    return ("v", (r["mpn"] or r["lcsc"] or f"{r['value']}|{r['package']}").strip().lower())


def bom(sid, n=1, exclude=()):
    """Une ligne par composant pour `n` systèmes (quantités × quantité de chaque carte).
    `exclude` : ids de cartes à ne pas compter (déjà montées)."""
    agg, order = {}, []
    bs = boards(sid)
    for b in bs:
        if b["id"] in exclude:
            continue
        q = b["board_qty"] or 1
        for r in proj_model.bom(b["id"]):
            k = _line_key(r)
            a = agg.get(k)
            if a is None:
                a = agg[k] = {"key": k, "cid": r["component_id"], "name": r["comp_desc"] or r["value"] or r["mpn"] or "?",
                              "ref": r["comp_lcsc"] or r["lcsc"] or r["mpn"] or "", "mpn": r["mpn"] or "",
                              "lcsc": r["comp_lcsc"] or r["lcsc"] or "", "stock": r["stock_qty"] if r["component_id"] else None,
                              "price": r["unit_price"] or 0, "per": 0, "uses": []}
                order.append(k)
            per = (r["quantity"] or 1) * q
            a["per"] += per
            a["uses"].append({"board": b["name"], "pid": b["id"], "qty": per})
    lines = []
    for k in order:
        a = agg[k]
        a["need"] = a["per"] * n
        st = a["stock"]
        a["state"] = "unlinked" if st is None else ("ok" if st >= a["need"] else ("low" if st > 0 else "out"))
        a["short"] = 0 if st is None else max(0, a["need"] - st)
        a["shared"] = len({u["pid"] for u in a["uses"]}) > 1
        lines.append(a)
    return lines


def metrics(sid):
    bs = boards(sid)
    lines = bom(sid, 1)
    linked = [l for l in lines if l["cid"]]
    buildable = min((l["stock"] // l["per"] for l in linked if l["per"]), default=0) if lines and len(linked) == len(lines) else 0
    cost = sum(l["price"] * l["per"] for l in linked)
    missing = [l for l in lines if l["state"] in ("low", "out", "unlinked")]
    per_board = {b["id"]: proj_model.metrics(b["id"]) for b in bs}
    counts = {}
    for b in bs:
        counts[b["status"]] = counts.get(b["status"], 0) + 1
    links = links_of(sid)
    return {"boards": len(bs), "lines": len(lines), "shared": sum(1 for l in lines if l["shared"]),
            "buildable": buildable, "cost": round(cost, 2), "missing": len(missing),
            "unlinked": sum(1 for l in lines if l["state"] == "unlinked"),
            "ok": len(lines) - len(missing), "per_board": per_board, "status_counts": counts,
            "links": len(links), "links_ok": sum(1 for l in links if l["last_state"] == "ok"),
            "links_bad": sum(1 for l in links if l["last_state"] == "bad"),
            "links_warn": sum(1 for l in links if l["last_state"] in ("warn", "err")),
            "links_unchecked": sum(1 for l in links if not l["last_state"])}


def consume(sid, n, board_ids):
    """Fabrique `n` systèmes pour les cartes choisies (quantité de chaque carte comprise). Tout ou rien."""
    from app.models import component as comp_model
    chosen = [b for b in boards(sid) if b["id"] in board_ids]
    if not chosen:
        return False, "Aucune carte choisie."
    need = {}
    for b in chosen:
        rows = proj_model.bom(b["id"])
        if not rows:
            return False, f"« {b['name']} » n'a pas de BOM."
        for r in rows:
            if not r["component_id"]:
                return False, f"« {b['name']} » a des lignes non reliées au stock."
            need[r["component_id"]] = need.get(r["component_id"], 0) + (r["quantity"] or 1) * (b["board_qty"] or 1) * n
    for cid, q in need.items():
        cur = comp_model.get(cid)
        if not cur or cur["quantity"] < q:
            return False, f"Stock insuffisant : {cur['description'] if cur else cid} ({cur['quantity'] if cur else 0} / {q})."
    for cid, q in need.items():
        cur = comp_model.get(cid)
        comp_model.set_quantity(cid, cur["quantity"] - q, f"Fabrication système #{sid} ({n})")
    from app.models import pcb as pcb_model
    for b in chosen:
        k = (b["board_qty"] or 1) * n
        pcb_model.consume(b["id"], k, f"Fabrication système #{sid}")
        rev = f" (rév. {b['revision']})" if b["revision"] else ""
        proj_model.log(b["id"], "build", f"{k} carte{'s' if k > 1 else ''} fabriquée{'s' if k > 1 else ''}{rev} dans le système : stock décrémenté")
    names = ", ".join(f"{b['name']} ×{(b['board_qty'] or 1) * n}" for b in chosen)
    proj_model.log(sid, "build", f"Fabrication : {names}")
    proj_model.touch(sid)
    return True, f"Stock décrémenté : {names}."


def reserve(sid, on, n):
    for b in boards(sid):
        proj_model.set_reserve(b["id"], on, (b["board_qty"] or 1) * max(1, n))


# ───────── Liaisons ─────────
def links_of(sid):
    return get_db().execute("""
        SELECT l.*, a.name AS a_name, a.revision AS a_rev, a.kicad_sch AS a_sch,
               b.name AS b_name, b.revision AS b_rev, b.kicad_sch AS b_sch
        FROM board_links l JOIN projects a ON a.id = l.a_project JOIN projects b ON b.id = l.b_project
        WHERE l.system_id = ? ORDER BY CASE l.last_state WHEN 'bad' THEN 0 WHEN 'warn' THEN 1 WHEN 'err' THEN 2 WHEN '' THEN 3 ELSE 4 END, l.id""",
                            (sid,)).fetchall()


def link(lid):
    return get_db().execute("""
        SELECT l.*, a.name AS a_name, a.revision AS a_rev, a.kicad_sch AS a_sch,
               b.name AS b_name, b.revision AS b_rev, b.kicad_sch AS b_sch
        FROM board_links l JOIN projects a ON a.id = l.a_project JOIN projects b ON b.id = l.b_project
        WHERE l.id = ?""", (lid,)).fetchone()


def add_link(sid, a, a_ref, b, b_ref, mirror=False):
    db = get_db()
    cur = db.execute("INSERT INTO board_links (system_id, a_project, a_ref, b_project, b_ref, mirror) VALUES (?,?,?,?,?,?)",
                     (sid, a, a_ref.strip().upper(), b, b_ref.strip().upper(), 1 if mirror else 0))
    db.commit()
    return cur.lastrowid


def update_link(lid, mirror=None, confirm=None):
    db = get_db()
    if mirror is not None:
        db.execute("UPDATE board_links SET mirror = ? WHERE id = ?", (1 if mirror else 0, lid))
    if confirm:
        row = db.execute("SELECT confirmed FROM board_links WHERE id = ?", (lid,)).fetchone()
        conf = _json(row["confirmed"] if row else "{}")
        for pin, v in confirm.items():
            if v in ("same", "nc"):
                conf[str(pin)] = v
            else:
                conf.pop(str(pin), None)
        db.execute("UPDATE board_links SET confirmed = ? WHERE id = ?", (json.dumps(conf), lid))
    db.commit()


def delete_link(lid):
    db = get_db()
    db.execute("DELETE FROM board_links WHERE id = ?", (lid,))
    db.commit()


def save_check(lid, state, text):
    db = get_db()
    db.execute("UPDATE board_links SET last_state = ?, last_text = ?, checked_at = datetime('now') WHERE id = ?",
               (state, text[:200], lid))
    db.commit()


def _json(s):
    try:
        v = json.loads(s or "{}")
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


def confirmed(row):
    return _json(row["confirmed"])


# ───────── Révisions testées ensemble ─────────
def set_compat(sid, a, a_rev, b, b_rev, state, note=""):
    """Enregistre que la révision a_rev de A et b_rev de B vont ensemble (ou pas). « mounted » (monté pour de
    vrai) n'est jamais écrasé par un contrôle automatique."""
    if a > b:
        a, a_rev, b, b_rev = b, b_rev, a, a_rev
    db = get_db()
    cur = db.execute("SELECT state FROM board_compat WHERE system_id=? AND a_project=? AND a_rev=? AND b_project=? AND b_rev=?",
                     (sid, a, a_rev or "", b, b_rev or "")).fetchone()
    if cur and cur["state"] == "mounted" and state != "mounted":
        return
    db.execute("""INSERT INTO board_compat (system_id, a_project, a_rev, b_project, b_rev, state, note, updated_at)
                  VALUES (?,?,?,?,?,?,?,datetime('now'))
                  ON CONFLICT(system_id, a_project, a_rev, b_project, b_rev)
                  DO UPDATE SET state = excluded.state, note = excluded.note, updated_at = excluded.updated_at""",
               (sid, a, a_rev or "", b, b_rev or "", state, note[:120]))
    db.commit()


def compat(sid):
    return get_db().execute("SELECT * FROM board_compat WHERE system_id = ?", (sid,)).fetchall()


def tested_with(sid, bs):
    """{pid: ["Main Top v2.0", …]} : révisions des autres cartes avec lesquelles celle-ci est testée (état ok/monté),
    et {pid: True} s'il y a un problème connu avec la révision actuelle d'une carte liée."""
    names = {b["id"]: b for b in bs}
    rows = compat(sid)
    good, bad = {}, {}
    for r in rows:
        for me, mrev, other, orev in ((r["a_project"], r["a_rev"], r["b_project"], r["b_rev"]),
                                      (r["b_project"], r["b_rev"], r["a_project"], r["a_rev"])):
            if me not in names or other not in names or (names[me]["revision"] or "") != mrev:
                continue
            label = f"{names[other]['name']} {orev}".strip()
            if r["state"] == "bad":
                if (names[other]["revision"] or "") == orev:
                    bad[me] = True
            else:
                good.setdefault(me, [])
                if label not in good[me]:
                    good[me].append(label)
    return good, bad
