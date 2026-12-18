"""PCB nus d'un projet, gérés comme un composant du stock.

Chaque projet (une carte, à une révision donnée) peut avoir une fiche « PCB <nom> <rév.> » dans la catégorie
« PCB ». C'est un composant ordinaire : il a un stock, des mouvements, une case Gridfinity, une étiquette.
Il entre au stock par une commande (ligne PCB, réceptionnée comme les autres) ou à la main depuis le projet,
et il en sort d'un exemplaire par carte fabriquée.
"""
import os
import shutil

from flask import current_app

from app.database import get_db
from app.models import category as cat_model
from app.models import component as comp_model
from app.models import project as proj_model

CATEGORY = "PCB"


def category_id():
    row = get_db().execute("SELECT id FROM categories WHERE name = ? AND parent_id IS NULL", (CATEGORY,)).fetchone()
    if row:
        return row["id"]
    cid, _ = cat_model.create_custom(CATEGORY)
    return cid


def label(p):
    return f"PCB {p['name']}" + (f" {p['revision']}" if p["revision"] else "")


def get_for(pid):
    return get_db().execute("SELECT * FROM components WHERE pcb_project_id = ? ORDER BY id LIMIT 1", (pid,)).fetchone()


def _cover_image(p):
    """Copie la couverture du projet (rendu 3D) dans les médias pour illustrer la fiche."""
    cov = proj_model.cover(p["id"])
    if not cov or not cov["path"] or not os.path.isfile(cov["path"]):
        return None
    media = current_app.config["MEDIA_DIR"]
    os.makedirs(media, exist_ok=True)
    dest = os.path.join(media, f"pcb_projet_{p['id']}{os.path.splitext(cov['path'])[1].lower() or '.png'}")
    try:
        shutil.copyfile(cov["path"], dest)
    except OSError:
        return None
    return dest


def ensure(pid):
    """La fiche PCB du projet (créée si besoin, avec le rendu du projet comme image). Renvoie l'id du composant."""
    p = proj_model.get(pid)
    if not p:
        return None
    row = get_for(pid)
    img = _cover_image(p)
    db = get_db()
    if row:                                   # on garde le nom que tu as donné à la fiche
        db.execute("UPDATE components SET category_id = COALESCE(category_id, ?) WHERE id = ?", (category_id(), row["id"]))
        if img and not row["image_path"]:
            db.execute("UPDATE components SET image_path = ? WHERE id = ?", (img, row["id"]))
        db.commit()
        return row["id"]
    cid = comp_model.create({"description": label(p), "package": "PCB", "category_id": category_id(),
                             "notes": f"PCB nu du projet « {p['name']} »" + (f", révision {p['revision']}" if p["revision"] else "") + "."},
                            image_path=img)
    db.execute("UPDATE components SET pcb_project_id = ? WHERE id = ?", (pid, cid))
    db.commit()
    return cid


def receive(pid, qty, note="PCB reçus"):
    cid = ensure(pid)
    if cid and qty > 0:
        comp_model.add_stock(cid, qty, note=note)
        proj_model.log(pid, "file", f"{qty} PCB nu{'s' if qty > 1 else ''} ajouté{'s' if qty > 1 else ''} au stock")
    return cid


def consume(pid, boards, note=None):
    """Une carte fabriquée = un PCB nu en moins (s'il y en a en stock ; sinon rien, sans bloquer)."""
    row = get_for(pid)
    if not row or row["quantity"] <= 0 or boards <= 0:
        return 0
    n = min(boards, row["quantity"])
    comp_model.set_quantity(row["id"], row["quantity"] - n, note or f"Fabrication projet #{pid}")
    return n


# ───────── Fiche du stock : vue « PCB nu » ─────────
_FAB_EXT = (".zip", ".pdf", ".csv", ".gbr", ".drl", ".step", ".stp")
_PCB_SHOPS = ("JLCPCB", "PCBWAY", "PCBWay", "AISLER", "OSHPARK", "ELECROW", "EUROCIRCUITS", "SEEED", "NEXTPCB")


def orders_for(component_id):
    """Commandes qui ont apporté ce composant (lignes de commande liées)."""
    return get_db().execute(
        """SELECT o.id, o.vendor, o.order_number, o.ordered_at, o.received_at, o.received, i.quantity, i.received AS line_received
           FROM order_items i JOIN orders o ON o.id = i.order_id
           WHERE i.component_id = ? ORDER BY o.id DESC""", (component_id,)).fetchall()


def revisions(p):
    """Les autres révisions de la même carte (projets de même nom) et leurs PCB nus en stock."""
    rows = get_db().execute(
        "SELECT * FROM projects WHERE LOWER(TRIM(name)) = LOWER(TRIM(?)) AND IFNULL(kind, 'board') != 'system' ORDER BY revision DESC, id DESC",
        (p["name"],)).fetchall()
    out = []
    for r in rows:
        c = get_for(r["id"])
        loc = comp_model.location(c["id"]) if c else None
        out.append({"project": r, "pcb": c, "qty": c["quantity"] if c else 0,
                    "loc": (loc["label"] if loc else ""), "current": r["id"] == p["id"]})
    return out if len(out) > 1 else []


def view(component):
    """Tout ce que la fiche affiche pour un PCB nu, ou None si la fiche n'est pas liée à un projet."""
    from app.models import system as sys_model
    from app.services import kicad_scan as scan
    pid = component["pcb_project_id"]
    p = proj_model.get(pid) if pid else None
    if not p:
        return None
    lines = proj_model.bom(pid)
    # Nomenclature en une ligne : les 3 plus grosses quantités
    top = sorted(lines, key=lambda r: -(r["quantity"] or 1))[:3]
    summary = ", ".join(f"{r['quantity'] or 1} × {r['comp_desc'] or r['value'] or r['mpn'] or '?'}" for r in top)
    # Cartes possibles : le PCB compte comme une pièce de plus (1 par carte)
    qty = component["quantity"] or 0
    limit, limit_txt = qty, f"PCB nus : {qty} en stock"
    for r in lines:
        if not r["component_id"] or r["stock_qty"] is None:
            limit, limit_txt = 0, f"{r['comp_desc'] or r['value'] or 'une ligne'} n'est pas reliée au stock"
            break
        can = r["stock_qty"] // (r["quantity"] or 1)
        if can < limit:
            limit, limit_txt = can, f"{r['comp_desc'] or r['value']} : {r['stock_qty']} en stock, {r['quantity'] or 1} par carte"
    info = scan.pcb_info(p["kicad_sch"]) if p["kicad_sch"] else None
    files = [f for f in proj_model.files(pid) if os.path.splitext(f["filename"])[1].lower() in _FAB_EXT
             and f["filename"] != "apercu_kicad.png"]
    return {"project": p, "system": sys_model.system_of(p), "lines": len(lines), "summary": summary,
            "buildable": limit if lines else 0, "limit_txt": limit_txt if lines else "pas de nomenclature dans le projet",
            "info": info, "files": files[:6], "orders": orders_for(component["id"]), "revisions": revisions(p),
            "cover": proj_model.cover(pid)}


def suggestion(component):
    """Une fiche qui ressemble à un PCB nu pas encore rattaché : (oui/non, raison, projet proposé)."""
    if component["pcb_project_id"]:
        return None
    import re
    text = " ".join(str(component[k] or "") for k in ("description", "mpn", "lcsc_part_number"))
    bad_lcsc = bool(component["lcsc_part_number"]) and not re.fullmatch(r"C\d{3,}", component["lcsc_part_number"].strip())
    shop = get_db().execute(
        """SELECT o.vendor, o.project_id FROM order_items i JOIN orders o ON o.id = i.order_id
           WHERE i.component_id = ? ORDER BY o.id DESC LIMIT 1""", (component["id"],)).fetchone()
    from_shop = bool(shop) and any(s.lower() in (shop["vendor"] or "").lower() for s in _PCB_SHOPS)
    says_pcb = bool(re.search(r"\bpcb\b", text, re.I))
    if not (says_pcb or from_shop):
        return None
    why = []
    if from_shop:
        why.append(f"créée à la réception d'une commande {shop['vendor']}")
    if bad_lcsc:
        why.append(f"« {component['lcsc_part_number']} » n'est pas une réf. LCSC")
    # Projet proposé : celui de la commande, sinon le nom le plus proche
    projects = [p for p in proj_model.list_all() if (p["kind"] or "board") != "system"]
    best = None
    if shop and shop["project_id"]:
        best = next((p for p in projects if p["id"] == shop["project_id"]), None)
    if best is None:
        words = {w for w in re.findall(r"[a-z0-9]+", text.lower()) if w not in ("pcb", "de", "du", "la", "le", "v")}

        def score(p):
            pw = set(re.findall(r"[a-z0-9]+", (p["name"] or "").lower()))
            return len(words & pw)
        scored = sorted(projects, key=lambda p: -score(p))
        best = scored[0] if scored and score(scored[0]) else None
    return {"why": " ; ".join(why), "project": best, "projects": projects}


def link(component_id, pid):
    """Rattache une fiche existante au projet comme ses PCB nus. Si le projet a déjà une fiche PCB, les deux
    sont fusionnées (stock additionné, case et lignes de commande reprises). Renvoie l'id de la fiche gardée."""
    import re
    db = get_db()
    c = comp_model.get(component_id)
    p = proj_model.get(pid)
    if not c or not p:
        return None
    existing = get_for(pid)
    if existing and existing["id"] != component_id:
        keep = existing["id"]
        if c["quantity"]:
            comp_model.add_stock(keep, c["quantity"], note=f"Fusion avec la fiche « {c['description']} »")
        if not comp_model.location(keep):
            db.execute("UPDATE cells SET component_id = ? WHERE component_id = ?", (keep, component_id))
        db.execute("UPDATE cells SET component_id = NULL WHERE component_id = ?", (component_id,))
        db.execute("UPDATE order_items SET component_id = ? WHERE component_id = ?", (keep, component_id))
        db.execute("UPDATE stock_movements SET component_id = ? WHERE component_id = ?", (keep, component_id))
        db.execute("DELETE FROM components WHERE id = ?", (component_id,))
        db.commit()
        proj_model.log(pid, "file", f"Fiche « {c['description']} » fusionnée avec les PCB nus du projet")
        return keep
    lcsc = c["lcsc_part_number"] or ""
    clear = bool(lcsc) and not re.fullmatch(r"C\d{3,}", lcsc.strip())
    db.execute("""UPDATE components SET pcb_project_id = ?, category_id = ?, package = COALESCE(NULLIF(package, ''), 'PCB'),
                  lcsc_part_number = CASE WHEN ? THEN NULL ELSE lcsc_part_number END,
                  product_url = CASE WHEN ? AND product_url LIKE '%lcsc.com%' THEN NULL ELSE product_url END
                  WHERE id = ?""", (pid, category_id(), clear, clear, component_id))
    db.commit()
    img = _cover_image(p)
    if img and not c["image_path"]:
        db.execute("UPDATE components SET image_path = ? WHERE id = ?", (img, component_id))
        db.commit()
    proj_model.log(pid, "file", f"Fiche « {c['description']} » rattachée comme PCB nus du projet")
    return component_id
