"""Relevés de prix et alertes de la veille (tables price_checks, price_alerts)."""
import re
from collections import defaultdict
from datetime import datetime, timedelta

from app.database import get_db
from app.services.suppliers import registry

SOURCES = tuple(s.key for s in registry.SUPPLIERS)        # ordre de préférence pour le prix de référence
SOURCE_NAMES = {s.key: s.name for s in registry.SUPPLIERS}
_EOL = re.compile(r"obsolete|not recommended|nrnd|end of life|\beol\b|discontinu|last time buy|ltb", re.I)
_ACTIVE = "p.status NOT IN ('failed', 'archived')"


def fmt_price(v, cur=""):
    """0.000612 → « 0,000612 € », 0.324 → « 0,324 € », 12.5 → « 12,50 € »."""
    if v is None:
        return "—"
    txt = f"{v:.2f}" if v >= 1 else f"{v:.3g}" if v >= 0.0001 else f"{v:.2e}"
    return f"{txt.replace('.', ',')} {cur}".strip()


def add_check(component_id, source, r):
    db = get_db()
    db.execute(
        """INSERT INTO price_checks (component_id, source, found, price, price10, price100, currency, stock, lifecycle)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (component_id, source, r.get("found", 1), r.get("price"), r.get("price10"), r.get("price100"),
         r.get("currency") or "", r.get("stock"), r.get("lifecycle") or ""))
    db.commit()


# ───────── Lecture ─────────
def _checks(since_days=95, ids=None):
    """{component_id: {source: [relevés du plus ancien au plus récent]}}."""
    since = (datetime.now() - timedelta(days=since_days)).strftime("%Y-%m-%d %H:%M:%S")
    sql = "SELECT * FROM price_checks WHERE checked_at >= ?"
    args = [since]
    if ids is not None:
        if not ids:
            return {}
        sql += f" AND component_id IN ({','.join('?' * len(ids))})"
        args += list(ids)
    out = defaultdict(lambda: defaultdict(list))
    for r in get_db().execute(sql + " ORDER BY checked_at, id", args):
        out[r["component_id"]][r["source"]].append(r)
    return out


def _primary(by_source):
    """Fournisseur de référence pour le prix : le premier du registre qui a un relevé (LCSC d'abord)."""
    for s in SOURCES:
        rows = [r for r in by_source.get(s, []) if r["found"] and r["price"]]
        if rows:
            return s, rows
    return None, []


def _ref_point(rows, days=30):
    """Relevé d'il y a environ 30 jours (le plus récent d'au moins 25 jours), sinon le plus ancien."""
    limit = (datetime.now() - timedelta(days=days - 5)).strftime("%Y-%m-%d %H:%M:%S")
    old = [r for r in rows if r["checked_at"] <= limit]
    return old[-1] if old else rows[0]


def _projects_for(ids):
    if not ids:
        return {}
    rows = get_db().execute(
        f"""SELECT DISTINCT b.component_id AS cid, p.id, p.name FROM project_bom b JOIN projects p ON p.id = b.project_id
            WHERE {_ACTIVE} AND b.component_id IN ({','.join('?' * len(ids))}) ORDER BY p.name""", list(ids)).fetchall()
    out = defaultdict(list)
    for r in rows:
        out[r["cid"]].append({"id": r["id"], "name": r["name"]})
    return out


def _components(ids):
    if not ids:
        return {}
    rows = get_db().execute(
        f"""SELECT id, description, mpn, quantity, min_stock, {', '.join(registry.FIELDS)}
            FROM components WHERE id IN ({','.join('?' * len(ids))})""", list(ids)).fetchall()
    return {r["id"]: r for r in rows}


def variations():
    """Une ligne par composant suivi : prix actuel, prix d'il y a ~30 j, écart, courbe, stock fournisseur."""
    checks = _checks(40)
    comps = _components(list(checks))
    projs = _projects_for(list(checks))
    out = []
    for cid, by_source in checks.items():
        c = comps.get(cid)
        source, rows = _primary(by_source)
        if not c or not rows:
            continue
        now, ref = rows[-1], _ref_point(rows)
        var = (now["price"] - ref["price"]) / ref["price"] if ref["price"] else 0
        last_any = {s: by_source[s][-1] for s in by_source if by_source[s]}
        lcsc_last = last_any.get("lcsc")
        out.append({
            "id": cid, "name": c["description"] or c["mpn"] or "—", "mpn": c["mpn"] or "",
            "ref": registry.refs(c).get(source, ""),
            "source": source, "price": now["price"], "before": ref["price"], "var": var, "currency": now["currency"] or "",
            "spark": [r["price"] for r in rows[-30:]],
            "stock": lcsc_last["stock"] if lcsc_last else now["stock"],
            "quantity": c["quantity"] or 0, "min": c["min_stock"] or 0, "projects": projs.get(cid, []),
            "lifecycle": next((last_any[s]["lifecycle"] for s in last_any if _EOL.search(last_any[s]["lifecycle"] or "")), ""),
            "checked_at": now["checked_at"],
        })
    return out


def _tier(row, qty):
    if qty >= 100 and row["price100"]:
        return row["price100"]
    if qty >= 10 and row["price10"]:
        return row["price10"]
    return row["price"]


def valuation(days=30):
    """(valeur actuelle, [valeurs jour par jour], devise) : quantités d'aujourd'hui aux prix de chaque jour."""
    checks = _checks(days + 40)
    comps = _components(list(checks))
    series_src = {}
    currencies = defaultdict(int)
    for cid, by_source in checks.items():
        _, rows = _primary(by_source)
        if rows and comps.get(cid) and comps[cid]["quantity"]:
            series_src[cid] = rows
            currencies[rows[-1]["currency"] or ""] += 1
    today = datetime.now().date()
    values = []
    for d in range(days, -1, -1):
        day = (today - timedelta(days=d)).strftime("%Y-%m-%d 23:59:59")
        total, any_price = 0.0, False
        for cid, rows in series_src.items():
            known = [r for r in rows if r["checked_at"] <= day]
            if known:
                total += comps[cid]["quantity"] * _tier(known[-1], comps[cid]["quantity"])
                any_price = True
        values.append(round(total, 2) if any_price else None)
    cur = max(currencies, key=currencies.get) if currencies else ""
    return (values[-1] or 0.0), values, cur


def detail(cid):
    """Courbes sur 90 jours (par 1 / 10 / 100), stock fournisseur, dernier achat, projets."""
    by_source = _checks(95, [cid]).get(cid, {})
    source, rows = _primary(by_source)
    c = _components([cid]).get(cid)
    if not c:
        return None
    buy = get_db().execute(
        """SELECT i.unit_price, o.ordered_at, o.vendor FROM order_items i JOIN orders o ON o.id = i.order_id
           WHERE i.component_id = ? AND i.unit_price IS NOT NULL AND i.unit_price > 0
           ORDER BY COALESCE(NULLIF(o.ordered_at, ''), o.created_at) DESC, i.id DESC LIMIT 1""", (cid,)).fetchone()
    suppliers = {}
    for s, rs in by_source.items():
        last = rs[-1]
        suppliers[s] = {"name": SOURCE_NAMES[s], "found": bool(last["found"]), "price": last["price"], "stock": last["stock"],
                        "currency": last["currency"], "lifecycle": last["lifecycle"], "checked_at": last["checked_at"]}
    return {
        "id": cid, "name": c["description"] or c["mpn"] or "—", "mpn": c["mpn"] or "", "source": source,
        "ref": registry.refs(c).get(source, ""),
        "quantity": c["quantity"] or 0, "min": c["min_stock"] or 0,
        "series": [{"t": r["checked_at"][:10], "p1": r["price"], "p10": r["price10"], "p100": r["price100"]} for r in rows],
        "currency": rows[-1]["currency"] if rows else "",
        "buy": {"price": buy["unit_price"], "date": (buy["ordered_at"] or "")[:10], "vendor": buy["vendor"]} if buy else None,
        "suppliers": suppliers, "projects": _projects_for([cid]).get(cid, []),
    }


def badges(ids, threshold):
    """{component_id: {"var": écart, "rare": bool, "eol": bool}} pour les composants qui méritent un badge."""
    checks = _checks(40, list(ids))
    out = {}
    for cid, by_source in checks.items():
        _, rows = _primary(by_source)
        b = {"var": 0.0, "rare": False, "eol": False, "price": None, "currency": "", "spark": []}
        if rows:
            ref = _ref_point(rows)
            b.update(price=rows[-1]["price"], currency=rows[-1]["currency"], spark=[r["price"] for r in rows[-30:]],
                     price_txt=fmt_price(rows[-1]["price"], rows[-1]["currency"]))
            if ref["price"]:
                b["var"] = (rows[-1]["price"] - ref["price"]) / ref["price"]
        lc = by_source.get("lcsc")
        if lc:
            stocks = [r["stock"] for r in lc if r["stock"] is not None]
            b["rare"] = bool(stocks) and (stocks[-1] == 0 or (len(stocks) > 1 and stocks[-1] < 500 and stocks[-1] < stocks[0] * 0.5))
        b["eol"] = any(_EOL.search(rs[-1]["lifecycle"] or "") for rs in by_source.values() if rs)
        b["show"] = abs(b["var"]) * 100 >= threshold or b["rare"] or b["eol"]
        out[cid] = b
    return out


# ───────── Alertes ─────────
def build_alerts(threshold):
    """Crée les alertes du dernier relevé ; une même alerte n'est pas répétée avant 14 jours."""
    db = get_db()
    recent = {(r["component_id"], r["kind"]) for r in db.execute(
        "SELECT component_id, kind FROM price_alerts WHERE created_at >= datetime('now', 'localtime', '-14 days')")}
    rows = variations()
    created = 0

    def add(cid, kind, msg, value=None):
        nonlocal created
        if (cid, kind) in recent:
            return
        db.execute("INSERT INTO price_alerts (component_id, kind, message, value) VALUES (?,?,?,?)", (cid, kind, msg, value))
        recent.add((cid, kind))
        created += 1

    others = _checks(3)
    for r in rows:
        cid, cur = r["id"], r["currency"] or ""
        used = bool(r["projects"])
        low = r["min"] > 0 and r["quantity"] <= r["min"]
        price = lambda v: fmt_price(v, cur)  # noqa: E731
        pct = round(r["var"] * 100)
        where = f" Utilisé dans « {r['projects'][0]['name']} »." if used else ""
        if r["var"] * 100 >= threshold and (used or low):
            add(cid, "up", f"Prix unitaire chez {SOURCE_NAMES[r['source']]} : {price(r['before'])} → {price(r['price'])} (+{pct} %).{where}", r["var"])
        if -r["var"] * 100 >= threshold and low:
            add(cid, "down", f"Baisse de {-pct} % ({price(r['price'])}) alors que tu es à {r['quantity']}, sous ton minimum de {r['min']} : bon moment pour refaire le plein.", r["var"])
        supplier_low = r["stock"] is not None and (r["stock"] == 0 or r["stock"] < max(100, 10 * (r["min"] or 1)))
        if supplier_low and (low or (used and r["quantity"] <= 0)):
            alt = []
            for s in (x.key for x in registry.API_SUPPLIERS):
                last = (others.get(cid, {}).get(s) or [None])[-1]
                if last and last["found"] and last["stock"]:
                    alt.append(f"{SOURCE_NAMES[s]} en a {last['stock']:,}".replace(",", " ") + (f" à {price(last['price'])}" if last["price"] else ""))
            lcsc_txt = "LCSC est en rupture" if r["stock"] == 0 else f"LCSC n'en a plus que {r['stock']}"
            add(cid, "order", f"Plus que {r['quantity']} chez toi (minimum {r['min']}), et {lcsc_txt}." + (f" {', '.join(alt)}." if alt else ""))
        if r["lifecycle"]:
            add(cid, "eol", f"Statut fabricant : « {r['lifecycle']} ».{where or ' Pense à une remplaçante pour tes prochains projets.'}")
    # Pièce qui n'existe plus chez LCSC
    for cid, by_source in others.items():
        lc = by_source.get("lcsc")
        if lc and not lc[-1]["found"]:
            add(cid, "missing", "La référence ne répond plus chez LCSC : retirée du catalogue ?")
    db.commit()
    return created


def alerts(limit=30, days=30):
    return get_db().execute(
        f"""SELECT a.*, c.description, c.mpn, {', '.join('c.' + f for f in registry.FIELDS)}
           FROM price_alerts a JOIN components c ON c.id = a.component_id
           WHERE a.created_at >= datetime('now', 'localtime', ?)
           ORDER BY a.seen, a.created_at DESC LIMIT ?""", (f"-{days} days", limit)).fetchall()


def unseen_count():
    try:
        return get_db().execute("SELECT COUNT(*) FROM price_alerts WHERE seen = 0").fetchone()[0]
    except Exception:  # noqa: BLE001 — base pas encore migrée
        return 0


def mark_seen(alert_id=None):
    db = get_db()
    if alert_id:
        db.execute("UPDATE price_alerts SET seen = 1 WHERE id = ?", (alert_id,))
    else:
        db.execute("UPDATE price_alerts SET seen = 1 WHERE seen = 0")
    db.commit()


def set_ignored(cid, ignored=True):
    db = get_db()
    db.execute("UPDATE components SET watch_ignore = ? WHERE id = ?", (1 if ignored else 0, cid))
    db.execute("UPDATE price_alerts SET seen = 1 WHERE component_id = ?", (cid,))
    db.commit()
