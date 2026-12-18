"""Logique des commandes qui dépasse la base : suivi de colis, lignes pré-remplies
(fichier, réappro, manques d'un projet, saisie), création de fiche à la réception."""
import re

from app.database import get_db
from app.models import component as comp_model
from app.models import order as order_model
from app.services import block_parts
from app.services import bom as bom_service
from app.services import tracking
from app.services.suppliers import registry

# Colonne « réf. fournisseur » de chaque vendeur dans la table components (JLCPCB utilise les réf. LCSC).
VENDOR_REF = {**{s.name: s.field for s in registry.SUPPLIERS}, "JLCPCB": registry.get("lcsc").field}
_PRICE_HINTS = ("unit price", "prix unitaire", "unitprice", "price")


# ───────── Suivi ─────────
def sync_tracking(order_id=None, force=False):
    """Inscrit les n° pas encore suivis puis rafraîchit ceux qui datent (> 2 h).
    Ne fait rien sans fournisseur configuré. Renvoie le nombre de commandes dont l'étape a changé."""
    if not tracking.enabled():
        return 0
    due = order_model.tracking_due(max_age_hours=0 if force else 2, order_id=order_id)
    for o in due:
        if not o["track_registered"]:
            ok, carrier, err = tracking.register(o["tracking_number"])
            order_model.save_tracking(o["id"], track_registered=1 if ok else 0,
                                      track_carrier=carrier or "", track_error=err or "")
    due = order_model.tracking_due(max_age_hours=0 if force else 2, order_id=order_id) if due else []
    todo = [o for o in due if o["track_registered"]]
    if not todo:
        return 0
    infos = tracking.get_info([(o["tracking_number"], o["track_carrier"] or None) for o in todo])
    changed = 0
    for o in todo:
        info = infos.get(o["tracking_number"]) or {}
        if info.get("error"):
            order_model.save_tracking(o["id"], track_error=info["error"])
            continue
        st = tracking.stage(info.get("status"))
        if st != (o["track_stage"] or ""):
            changed += 1
        order_model.save_tracking(
            o["id"], track_status=info.get("status") or "", track_stage=st, track_error="",
            track_event=info.get("event") or "", track_event_at=info.get("event_time") or "",
            track_eta=(info.get("eta") or "")[:10], track_events=(info.get("events") or [])[:12])
    return changed


# ───────── Lignes pré-remplies ─────────
def _line(component_id, part, description, qty, price, why="", kind="stock"):
    return {"component_id": component_id, "part": part or "", "description": description or "",
            "quantity": max(1, int(qty or 1)), "unit_price": price, "why": why, "kind": kind}


def lines_from_csv(raw):
    """Export de commande/panier ou BOM. Renvoie (lignes, message) ; lignes None si non reconnu."""
    rows = bom_service.parse_csv(raw)
    data = bom_service.analyze(rows)
    if not data:
        names = ", ".join(s.name for s in registry.SUPPLIERS)
        return None, f"Fichier non reconnu : il faut une colonne de réf. fournisseur ({names})."
    sup_cols = {s.key: data["columns"][s.key] for s in registry.SUPPLIERS if data["columns"].get(s.key)}
    price_col = next((h for h in (rows[0].keys() if rows else [])
                      if any(k in (h or "").lower() for k in _PRICE_HINTS)), None)
    prices = {}
    if price_col:
        for r in rows:
            hit = bom_service.first_part(r, sup_cols)
            if not hit:
                continue
            part = hit[1]
            try:
                prices[part] = float(re.sub(r"[^\d.,]", "", r.get(price_col) or "").replace(",", "."))
            except ValueError:
                pass
    out = []
    for e in data["ok"] + data["low"]:
        out.append(_line(e["component_id"], e["part"], e["description"], e["qty"], prices.get(e["part"]),
                         f"{e['stock_qty']} en stock"))
    for e in data["missing"]:
        out.append(_line(None, e["part"], e.get("value") or e.get("ref") or e["part"], e["qty"],
                         prices.get(e["part"]), "pas encore dans ton stock", "new"))
    linked = len(data["ok"]) + len(data["low"])
    return out, f"{len(out)} lignes reconnues · {linked} déjà dans ton stock"


def lines_from_reorder(vendor):
    """Composants bas ou en rupture qui ont une réf. chez ce vendeur, pour remonter au double du minimum."""
    col = VENDOR_REF.get(vendor)
    if not col:
        return []
    rows = get_db().execute(f"""
        SELECT id, description, quantity, min_stock, unit_price, {col} AS ref FROM components
        WHERE ({col} IS NOT NULL AND {col} != '')
          AND (quantity <= 0 OR (min_stock > 0 AND quantity <= min_stock))
        ORDER BY quantity <= 0 DESC, description""").fetchall()
    out = []
    for r in rows:
        minv = r["min_stock"] or 0
        qty = max(1, 2 * minv - (r["quantity"] or 0))
        why = "rupture" + (f" · min {minv}" if minv else "") if r["quantity"] <= 0 else f"{r['quantity']} en stock · min {minv}"
        out.append(_line(r["id"], r["ref"], r["description"], qty, r["unit_price"], why))
    return out


def lines_from_project(project_id, boards, vendor):
    """Ce qui manque pour fabriquer `boards` cartes, compte tenu du stock."""
    col = VENDOR_REF.get(vendor, "lcsc_part_number")
    rows = get_db().execute(f"""
        SELECT b.component_id AS cid, SUM(b.quantity) AS per_board, MAX(b.lcsc) AS bom_lcsc,
               MAX(b.mpn) AS bom_mpn, MAX(b.value) AS bom_value,
               c.description, c.quantity AS stock, c.unit_price, c.{col} AS ref
        FROM project_bom b LEFT JOIN components c ON c.id = b.component_id
        WHERE b.project_id = ?
        GROUP BY COALESCE(b.component_id, 'x' || b.id)""", (project_id,)).fetchall()
    out = []
    for r in rows:
        need = (r["per_board"] or 0) * boards
        if r["cid"]:
            missing = need - (r["stock"] or 0)
            if missing > 0:
                out.append(_line(r["cid"], r["ref"] or "", r["description"], missing, r["unit_price"],
                                 f"manque {missing} · {r['stock'] or 0} en stock"))
        elif need > 0:
            ref = r["bom_lcsc"] if col == "lcsc_part_number" else ""
            out.append(_line(None, ref, r["bom_value"] or r["bom_mpn"] or ref, need, None,
                             "pas encore dans ton stock", "new"))
    return out


def lines_from_block(block_id, vendor):
    """Pièces d'un bloc de conception absentes ou insuffisantes dans le stock."""
    _, parts = block_parts.for_block(block_id)
    return lines_from_parts(parts, vendor)


def lines_from_kicad(project_id, vendor, boards=1):
    """Pièces qui manquent pour N cartes, d'après le schéma suivi par le copilote (associations comprises)."""
    from app.models import kicad_copilot
    from app.models import project as proj_model
    from app.services import kicad_live
    p = proj_model.get(project_id)
    if not p or not p["kicad_sch"]:
        return []
    data = kicad_live.load(p["kicad_sch"])
    parts = block_parts.stock_parts(kicad_copilot.apply(project_id, data["symbols"]))
    for x in parts:
        need = x["count"] * max(1, boards)
        x["missing"] = max(0, need - (x["quantity"] or 0)) if x["component_id"] else need
    return lines_from_parts(parts, vendor)


def lines_from_parts(parts, vendor):
    """Lignes de commande des groupes (block_parts) qui manquent."""
    col = VENDOR_REF.get(vendor, "lcsc_part_number")
    out = []
    db = get_db()
    for p in parts or []:
        if not p["missing"]:
            continue
        refs = ", ".join(p["refs"])
        if p["component_id"]:
            ref = db.execute(f"SELECT {col} AS ref FROM components WHERE id = ?", (p["component_id"],)).fetchone()["ref"]
            out.append(_line(p["component_id"], ref or "", p["stock_description"], p["missing"], p["unit_price"],
                             f"{refs} · {p['quantity']} en stock"))
        else:
            ref = p["lcsc"] if col == "lcsc_part_number" else p["mpn"]
            out.append(_line(None, ref, block_parts.label(p), p["missing"], None,
                             f"{refs} · pas encore dans ton stock", "new"))
    return out


def lookup_line(q, vendor):
    """Saisie d'une ligne : réf. exacte du stock, sinon candidats par texte, sinon réf. LCSC en ligne."""
    q = (q or "").strip()
    if not q:
        return {"lines": []}
    col = VENDOR_REF.get(vendor, "lcsc_part_number")
    db = get_db()
    refs = " OR ".join(f"UPPER({f}) = UPPER(?)" for f in registry.FIELDS)
    row = db.execute(f"""SELECT id, description, unit_price, quantity, {col} AS ref FROM components
        WHERE {refs} OR UPPER(mpn) = UPPER(?) LIMIT 1""", (*[q] * len(registry.FIELDS), q)).fetchone()
    if row:
        return {"lines": [_line(row["id"], row["ref"] or q, row["description"], 1, row["unit_price"],
                                f"{row['quantity']} en stock")]}
    like = f"%{q}%"
    rows = db.execute(f"""SELECT id, description, unit_price, quantity, {col} AS ref FROM components
        WHERE description LIKE ? OR mpn LIKE ? ORDER BY quantity <= 0 DESC, description LIMIT 6""",
                      (like, like)).fetchall()
    if rows:
        return {"lines": [_line(r["id"], r["ref"] or "", r["description"], 1, r["unit_price"],
                                f"{r['quantity']} en stock") for r in rows], "pick": True}
    from app.services.suppliers import lcsc
    if lcsc.matches(q):
        data = lcsc.fetch(q.upper())
        if data:
            return {"lines": [_line(None, q.upper(), data.get("description") or q, data.get("moq") or 1,
                                    data.get("unit_price"), "pas encore dans ton stock", "new")]}
    return {"lines": [_line(None, q, q, 1, None, "réf. non reconnue, ajoutée telle quelle", "new")]}


# ───────── Réception ─────────
def create_component_for(item, vendor):
    """Crée la fiche d'une ligne reçue qui n'en a pas. Réf. LCSC : infos complètes récupérées ;
    sinon fiche minimale avec la réf. du vendeur. Renvoie l'id ou None."""
    from app.services import stock_add
    from app.services.suppliers import lcsc
    part = (item["part"] or "").strip()
    if part and lcsc.matches(part):
        try:
            data = lcsc.fetch(part.upper())
        except Exception:
            data = None
        if data:
            cid, _ = stock_add.add_or_restock(data, quantity=0)
            return cid
    col = VENDOR_REF.get(vendor)
    data = {"description": item["description"] or part or "Composant commandé",
            "unit_price": item["unit_price"]}
    if part and col:
        data[col] = part.upper() if col == "lcsc_part_number" else part
    return comp_model.create(data)
