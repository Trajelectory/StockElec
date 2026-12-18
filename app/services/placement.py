"""Où ranger un nouveau composant : la case libre la plus proche de composants
de la même catégorie (puis de la même famille), sinon la première case libre."""
from app.models import storage as storage_model


def _top(path):
    return (path or "").split(" / ")[0].strip().lower()


def _leaf(path):
    return (path or "").split(" / ")[-1].strip()


def suggest(category_id=None, category_path=""):
    """{tray_id, idx, why} ou None s'il n'y a plus aucune case libre."""
    top = _top(category_path)
    best = None   # (score, tray_id, idx, voisin)
    for t in storage_model.all_trays():
        grid = storage_model.tray_grid(t["id"])
        cols = t["cols"]
        used = [c for c in grid["cells"] if c["used"]]
        for c in grid["cells"]:
            if c["used"]:
                continue
            score, near, near_w = 0.0, None, 0
            r0, c0 = divmod(c["idx"] - 1, cols)
            for u in used:
                if category_id is not None and u["category_id"] == category_id:
                    w = 3
                elif top and _top(u["category_path"]) == top:
                    w = 1
                else:
                    continue
                r1, c1 = divmod(u["idx"] - 1, cols)
                d = abs(r1 - r0) + abs(c1 - c0)
                score += w / (d * d)
                if w > near_w or (w == near_w and near is None):
                    near, near_w = u, w
            if best is None or score > best[0]:
                best = (score, t["id"], c["idx"], near, near_w)
    if best is None:
        return None
    score, tray_id, idx, near, near_w = best
    if score and near_w == 3:
        why = f"à côté de tes « {_leaf(near['category_path'])} »"
    elif score:
        why = f"avec ta famille « {(near['category_path'] or '').split(' / ')[0]} »"
    else:
        why = "première case libre"
    return {"tray_id": tray_id, "idx": idx, "why": why}


def trays_summary():
    """Plateaux avec leur nombre de cases libres, pour le choix d'un autre tiroir."""
    out = []
    for t in storage_model.all_trays():
        grid = storage_model.tray_grid(t["id"])
        free = sum(1 for c in grid["cells"] if not c["used"])
        out.append({"id": t["id"], "code": t["code"], "name": t["name"] or "", "storage": t["storage"], "free": free})
    return out
