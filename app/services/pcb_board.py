"""Géométrie d'un circuit imprimé pour la page Assemblage.

Source principale : le .kicad_pcb (contour, pistes, vias, empreintes avec leurs
pastilles et leur encombrement). Repli : un fichier de placement (CPL), qui ne
donne que la position de chaque référence.

Chaque empreinte donne aussi de quoi guider la soudure : position de la broche 1,
pas le plus fin entre pastilles, pastille centrale (QFN, DFN…). Les noms des
équipotentielles (GND, +3V3…) servent aux contrôles avant mise sous tension.

Repère KiCad : millimètres, y vers le bas, angles en degrés dans le sens
anti-horaire à l'écran. Les positions des pastilles sont relatives à
l'empreinte (non tournées) ; leur angle est absolu.
"""
import math
import os

from app.services import sexpr

_cache = {}
R = 3   # décimales gardées


def _rot(x, y, deg):
    """Rotation anti-horaire à l'écran (y vers le bas)."""
    if not deg:
        return x, y
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return x * c + y * s, -x * s + y * c


def _f(v):
    return round(v, R)


class _Xf:
    """Transformation empreinte → carte."""
    def __init__(self, x=0.0, y=0.0, deg=0.0):
        self.x, self.y, self.deg = x, y, deg

    def __call__(self, px, py):
        rx, ry = _rot(px, py, self.deg)
        return self.x + rx, self.y + ry


_IDENT = _Xf()


def _arc_path(sx, sy, mx, my, ex, ey):
    """Arc SVG passant par trois points (début, milieu, fin)."""
    d = 2 * (sx * (my - ey) + mx * (ey - sy) + ex * (sy - my))
    if abs(d) < 1e-9:
        return f"M{_f(sx)} {_f(sy)}L{_f(ex)} {_f(ey)}"
    ux = ((sx * sx + sy * sy) * (my - ey) + (mx * mx + my * my) * (ey - sy) + (ex * ex + ey * ey) * (sy - my)) / d
    uy = ((sx * sx + sy * sy) * (ex - mx) + (mx * mx + my * my) * (sx - ex) + (ex * ex + ey * ey) * (mx - sx)) / d
    r = math.hypot(sx - ux, sy - uy)
    a1, am, a2 = (math.atan2(py - uy, px - ux) for px, py in ((sx, sy), (mx, my), (ex, ey)))
    tau = 2 * math.pi
    d_m, d_e = (am - a1) % tau, (a2 - a1) % tau
    sweep = 1 if d_m < d_e else 0
    span = d_e if sweep else tau - d_e
    large = 1 if span > math.pi else 0
    return f"M{_f(sx)} {_f(sy)}A{_f(r)} {_f(r)} 0 {large} {sweep} {_f(ex)} {_f(ey)}"


def _shape(node, xf, points=None):
    """Chemin SVG d'un tracé graphique (line, rect, circle, arc, poly, curve) ; collecte ses points."""
    kind = node[0].split("_", 1)[-1]
    pts = []
    d = ""
    if kind == "line":
        s, e = sexpr.nums(node, "start"), sexpr.nums(node, "end")
        if s and e:
            (x1, y1), (x2, y2) = xf(*s), xf(*e)
            pts = [(x1, y1), (x2, y2)]
            d = f"M{_f(x1)} {_f(y1)}L{_f(x2)} {_f(y2)}"
    elif kind == "rect":
        s, e = sexpr.nums(node, "start"), sexpr.nums(node, "end")
        if s and e:
            pts = [xf(s[0], s[1]), xf(e[0], s[1]), xf(e[0], e[1]), xf(s[0], e[1])]
            d = "M" + "L".join(f"{_f(x)} {_f(y)}" for x, y in pts) + "Z"
    elif kind == "circle":
        c, e = sexpr.nums(node, "center"), sexpr.nums(node, "end")
        if c and e:
            cx, cy = xf(*c)
            r = math.hypot(e[0] - c[0], e[1] - c[1])
            pts = [(cx - r, cy - r), (cx + r, cy + r)]
            d = f"M{_f(cx - r)} {_f(cy)}a{_f(r)} {_f(r)} 0 1 0 {_f(2 * r)} 0a{_f(r)} {_f(r)} 0 1 0 {_f(-2 * r)} 0"
    elif kind == "arc":
        s, m, e = sexpr.nums(node, "start"), sexpr.nums(node, "mid"), sexpr.nums(node, "end")
        if s and e and not m:                     # format KiCad 6 : start = centre, end = début, angle
            ang = sexpr.nums(node, "angle", 1, [0])[0]
            cx, cy = s
            vx, vy = e[0] - cx, e[1] - cy
            a = math.radians(ang)
            s = e
            m = [cx + vx * math.cos(a / 2) - vy * math.sin(a / 2), cy + vx * math.sin(a / 2) + vy * math.cos(a / 2)]
            e = [cx + vx * math.cos(a) - vy * math.sin(a), cy + vx * math.sin(a) + vy * math.cos(a)]
        if s and m and e:
            (x1, y1), (x2, y2), (x3, y3) = xf(*s), xf(*m), xf(*e)
            pts = [(x1, y1), (x2, y2), (x3, y3)]
            d = _arc_path(x1, y1, x2, y2, x3, y3)
    elif kind in ("poly", "curve"):
        p = sexpr.child(node, "pts")
        raw = [(float(c[1]), float(c[2])) for c in (p or []) if isinstance(c, list) and c and c[0] == "xy"]
        pts = [xf(x, y) for x, y in raw]
        if kind == "curve" and len(pts) == 4:
            d = "M{} {}C{} {} {} {} {} {}".format(*[_f(v) for xy in pts for v in xy])
        elif pts:
            d = "M" + "L".join(f"{_f(x)} {_f(y)}" for x, y in pts) + "Z"
    if points is not None:
        points.extend(pts)
    return d


def _layer(node):
    c = sexpr.child(node, "layer")
    return c[1] if c and len(c) > 1 else ""


def _text(fp, which):
    """Référence / valeur : property (KiCad 8+) ou fp_text (KiCad 6-7)."""
    for c in fp:
        if isinstance(c, list) and len(c) >= 3:
            if c[0] == "property" and c[1].lower() == which:
                return c[2]
            if c[0] == "fp_text" and c[1] == which:
                return c[2]
    return ""


def _pad_net(pad, names):
    """Nom de l'équipotentielle d'une pastille : (net 3 "GND") jusqu'à KiCad 9, (net "GND") ensuite."""
    n = sexpr.child(pad, "net")
    if not n:
        return ""
    text = [v for v in n[1:] if isinstance(v, str)]
    named = [v for v in text if not v.lstrip("-").isdigit()]
    if named:
        return named[-1]
    return names.get(text[0], "") if text else ""


def _pin1(pads):
    """Position de la broche 1 (pastille « 1 », sinon « A1 »), ou None."""
    for name in ("1", "A1"):
        for p in pads:
            if p[9] == name:
                return [p[0], p[1]]
    return None


def _pitch(pads):
    """Plus petit écart entre centres de pastilles CMS (mm), 0 si moins de deux pastilles."""
    pts = [(p[0], p[1]) for p in pads if not p[7] and p[9]]
    if len(pts) < 2 or len(pts) > 400:
        return 0
    return _f(min(math.hypot(a[0] - b[0], a[1] - b[1]) for i, a in enumerate(pts) for b in pts[i + 1:]))


def _has_epad(pads):
    """Pastille centrale : une pastille CMS bien plus grande que les autres (QFN, DFN, PowerPAD…)."""
    smd = [p for p in pads if not p[7]]
    if len(smd) < 5:
        return False
    areas = sorted(p[2] * p[3] for p in smd)
    return areas[-1] > 6 * areas[len(areas) // 2]


def _footprint(fp, net_names):
    at = sexpr.nums(fp, "at", 3, [0, 0, 0])
    xf = _Xf(*at)
    side = "B" if _layer(fp).startswith("B.") else "F"
    attr = sexpr.child(fp, "attr") or []
    pads, pad_pts = [], []
    for p in sexpr.children(fp, "pad"):
        if len(p) < 4:
            continue
        pat = sexpr.nums(p, "at", 3, [0, 0, 0])
        size = sexpr.nums(p, "size", 2, [0, 0])
        x, y = xf(pat[0], pat[1])
        shape = p[3]
        drill = sexpr.child(p, "drill")
        dval = 0.0
        if drill:
            vals = [v for v in drill[1:] if not isinstance(v, list) and v != "oval"]
            try:
                dval = float(vals[0]) if vals else 0.0
            except ValueError:
                dval = 0.0
        rr = sexpr.nums(p, "roundrect_rratio", 1, [0.25])[0]
        # [x, y, l, h, angle, forme, perçage, traversant, arrondi, numéro, équipotentielle]
        pads.append([_f(x), _f(y), _f(size[0]), _f(size[1]), _f(pat[2]), shape, _f(dval),
                     p[2] in ("thru_hole", "np_thru_hole"), _f(rr), str(p[1]), _pad_net(p, net_names)])
        h = max(size) / 2
        pad_pts += [(x - h, y - h), (x + h, y + h)]
    crt = []
    for c in fp:
        if isinstance(c, list) and c and c[0] in ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly") \
                and _layer(c).endswith("CrtYd"):
            _shape(c, xf, crt)
    pts = crt or pad_pts or [(at[0] - .5, at[1] - .5), (at[0] + .5, at[1] + .5)]
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    pad_frame = 0 if crt else 0.2
    return {
        "ref": _text(fp, "reference"), "value": _text(fp, "value"), "side": side,
        "x": _f(at[0]), "y": _f(at[1]), "rot": _f(at[2]),
        "tht": "through_hole" in attr or any(p[7] for p in pads),
        "bom": "exclude_from_bom" not in attr,
        "pos": "exclude_from_pos_files" not in attr, "board_only": "board_only" in attr, "dnp": "dnp" in attr,
        "footprint": fp[1] if len(fp) > 1 and isinstance(fp[1], str) else "",
        "bbox": [_f(min(xs) - pad_frame), _f(min(ys) - pad_frame), _f(max(xs) + pad_frame), _f(max(ys) + pad_frame)],
        "pads": pads, "pin1": _pin1(pads), "pitch": _pitch(pads), "epad": _has_epad(pads),
    }


def _from_pcb(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        root = sexpr.parse(f.read())
    outline, edge_pts = [], []
    tracks = {"F": [], "B": []}
    vias, fps = [], []
    net_names = {str(n[1]): n[2] for n in sexpr.children(root, "net") if len(n) > 2} if root else {}
    for n in root[1:] if root else []:
        if not isinstance(n, list) or not n:
            continue
        tag = n[0]
        if tag.startswith("gr_") and _layer(n) == "Edge.Cuts":
            d = _shape(n, _IDENT, edge_pts)
            if d:
                outline.append(d)
        elif tag in ("segment", "arc") and _layer(n) in ("F.Cu", "B.Cu"):
            s, e = sexpr.nums(n, "start"), sexpr.nums(n, "end")
            w = sexpr.nums(n, "width", 1, [0.25])[0]
            if s and e:
                tracks[_layer(n)[0]].append([_f(s[0]), _f(s[1]), _f(e[0]), _f(e[1]), _f(w)])
        elif tag == "via":
            at = sexpr.nums(n, "at")
            size = sexpr.nums(n, "size", 1, [0.6])[0]
            if at:
                vias.append([_f(at[0]), _f(at[1]), _f(size)])
        elif tag in ("footprint", "module"):
            fp = _footprint(n, net_names)
            for c in n:   # contour défini dans une empreinte (modules à bords crénelés…)
                if isinstance(c, list) and c and c[0].startswith("fp_") and _layer(c) == "Edge.Cuts":
                    d = _shape(c, _Xf(*sexpr.nums(n, "at", 3, [0, 0, 0])), edge_pts)
                    if d:
                        outline.append(d)
            fps.append(fp)
    pts = edge_pts or [(f["bbox"][0], f["bbox"][1]) for f in fps] + [(f["bbox"][2], f["bbox"][3]) for f in fps]
    if not pts:
        return None
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    nets = sorted({p[10] for f in fps for p in f["pads"] if p[10]})
    return {"kind": "pcb", "nets": nets, "bounds": [_f(min(xs)), _f(min(ys)), _f(max(xs)), _f(max(ys))],
            "outline": outline, "tracks": tracks, "vias": vias, "footprints": fps}


def _from_cpl(rows):
    """Placement seul : un carré par référence, contour = encombrement + marge."""
    fps = []
    for r in rows:
        x, y = r["x"], -r["y"]      # les CPL ont l'axe y vers le haut
        fps.append({"ref": r["designator"], "value": r.get("value") or "", "side": "B" if r.get("side") == "bottom" else "F",
                    "x": _f(x), "y": _f(y), "rot": _f(r.get("rot") or 0), "tht": False, "bom": True,
                    "bbox": [_f(x - .8), _f(y - .8), _f(x + .8), _f(y + .8)], "pads": [],
                    "pin1": None, "pitch": 0, "epad": False})
    if not fps:
        return None
    xs = [f["x"] for f in fps]
    ys = [f["y"] for f in fps]
    m = 3
    b = [min(xs) - m, min(ys) - m, max(xs) + m, max(ys) + m]
    outline = [f"M{_f(b[0])} {_f(b[1])}H{_f(b[2])}V{_f(b[3])}H{_f(b[0])}Z"]
    return {"kind": "cpl", "nets": [], "bounds": [_f(v) for v in b], "outline": outline, "tracks": {"F": [], "B": []},
            "vias": [], "footprints": fps}


def load(path, cpl_rows=None):
    """Géométrie (mise en cache selon la date du fichier), ou None si illisible."""
    try:
        key = (path, os.path.getmtime(path))
    except OSError:
        return None
    if key not in _cache:
        try:
            _cache[key] = _from_cpl(cpl_rows) if cpl_rows is not None else _from_pcb(path)
        except (OSError, ValueError, IndexError, TypeError):
            _cache[key] = None
    return _cache[key]
