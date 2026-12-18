"""Preuve de concept — rendu maison du brochage et de l'empreinte à partir
des fichiers KiCad (S-expressions .kicad_mod / .kicad_sym, + .lib v5 pour le test).

Idée clé : les POSITIONS des broches viennent des pads de l'empreinte
(fidèle au vrai boîtier), les NOMS/TYPES viennent du symbole.
"""
import glob
import math
import os
import re

# ───────────────────────── S-expressions ─────────────────────────
_TOK = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()]+')


def parse_sexpr(text):
    stack, cur = [], []
    for t in _TOK.findall(text):
        if t == "(":
            stack.append(cur); cur = []
        elif t == ")":
            done = cur; cur = stack.pop(); cur.append(done)
        else:
            cur.append(t[1:-1] if t.startswith('"') else t)
    return cur[0] if cur else []


def kids(node, name):
    return [n for n in node if isinstance(n, list) and n and n[0] == name]


def kid(node, name):
    k = kids(node, name)
    return k[0] if k else None


def nums(node, name, n=2, default=0.0):
    k = kid(node, name)
    if not k:
        return [default] * n
    vals = [float(v) for v in k[1:1 + n] if _isnum(v)]
    return vals + [default] * (n - len(vals))


def _isnum(v):
    try:
        float(v); return True
    except (TypeError, ValueError):
        return False


# ───────────────────────── Empreinte .kicad_mod ─────────────────────────
def parse_footprint(text):
    root = parse_sexpr(text)
    fp = {"name": root[1] if len(root) > 1 else "", "pads": [], "graphics": []}
    for pad in kids(root, "pad"):
        at = kid(pad, "at")
        x, y = float(at[1]), float(at[2])
        rot = float(at[3]) if len(at) > 3 and _isnum(at[3]) else 0.0
        w, h = nums(pad, "size")
        if rot % 180 == 90:
            w, h = h, w
        layers = kid(pad, "layers") or []
        fp["pads"].append({
            "num": pad[1], "type": pad[2], "shape": pad[3],
            "x": x, "y": y, "w": w, "h": h,
            "drill": nums(pad, "drill", 1)[0],
            "back_only": all(str(l).startswith("B.") for l in layers[1:]),
        })
    for tag in ("fp_line", "fp_rect", "fp_circle", "fp_arc", "fp_poly"):
        for g in kids(root, tag):
            layer = (kid(g, "layer") or [None, ""])[1]
            if layer not in ("F.SilkS", "F.Fab", "F.CrtYd", "F.Silkscreen", "F.Courtyard"):
                continue
            layer = {"F.Silkscreen": "F.SilkS", "F.Courtyard": "F.CrtYd"}.get(layer, layer)
            item = {"tag": tag, "layer": layer}
            if tag in ("fp_line", "fp_rect"):
                item["a"] = nums(g, "start"); item["b"] = nums(g, "end")
            elif tag == "fp_circle":
                item["c"] = nums(g, "center"); item["e"] = nums(g, "end")
            elif tag == "fp_arc":
                item["s"] = nums(g, "start"); item["m"] = nums(g, "mid"); item["e"] = nums(g, "end")
                if not kid(g, "mid"):      # format v5 : start=centre, end=point, angle
                    item["v5"] = True; item["ang"] = nums(g, "angle", 1)[0]
            elif tag == "fp_poly":
                pts = kid(g, "pts") or []
                item["pts"] = [[float(p[1]), float(p[2])] for p in kids(pts, "xy")]
            fp["graphics"].append(item)
    return fp


# ───────────────────────── Symbole ─────────────────────────
# Type électrique KiCad -> catégorie d'affichage
_V5_TYPE = {"I": "input", "O": "output", "B": "bidi", "T": "tristate", "P": "passive",
            "W": "power_in", "w": "power_out", "U": "unspec", "N": "nc", "C": "oc", "E": "oe"}


def parse_symbol_v5(lib_text, name):
    """Broches d'un symbole d'un .lib KiCad 5 (gère les ALIAS)."""
    blocks = re.split(r"^DEF ", lib_text, flags=re.M)
    for b in blocks[1:]:
        head = b.split("\n", 1)[0].split()
        aliases = re.findall(r"^ALIAS (.*)$", b, flags=re.M)
        names = {head[0]} | {a for line in aliases for a in line.split()}
        if name not in names:
            continue
        b = b.split("ENDDEF")[0]
        pins = []
        for line in re.findall(r"^X .*$", b, flags=re.M):
            p = line.split()
            pins.append({"name": p[1], "num": p[2], "unit": int(p[9]),
                         "type": _V5_TYPE.get(p[11], "unspec")})
        return pins
    return []


def parse_symbol_v6(sym_text, name=None):
    """Broches d'un .kicad_sym (KiCad 6+, format produit par JLC2KiCadLib)."""
    root = parse_sexpr(sym_text)
    pins = []
    for sym in kids(root, "symbol"):
        if name and sym[1] != name:
            continue
        for sub in [sym] + kids(sym, "symbol"):
            m = re.search(r"_(\d+)_\d+$", str(sub[1]))
            unit = int(m.group(1)) if m else 1
            for pin in kids(sub, "pin"):
                pins.append({"name": (kid(pin, "name") or ["", ""])[1],
                             "num": (kid(pin, "number") or ["", ""])[1],
                             "unit": unit, "type": pin[1]})
        if pins:
            break
    return pins


def clean_pins(pins):
    """Fusionne les unités et redonne des noms lisibles.

    Sur un symbole multi-unités (ampli-op double, portes logiques…), KiCad
    nomme souvent les broches '~', '+', '-'. On les reconstruit :
    '~' sortie -> OUTn, '+' -> INn+, '-' -> INn-, avec n = numéro d'unité.
    """
    units = sorted({p["unit"] for p in pins if p["type"] not in ("power_in", "power_out")})
    multi = len(units) > 1
    out = {}
    for p in pins:
        n = p["name"]
        if n in ("~", "") or n.upper() == "~":
            n = (f"OUT{p['unit']}" if multi else "OUT") if p["type"] == "output" else ""
        elif n in ("+", "-") and multi:
            n = f"IN{p['unit']}{'+' if n == '+' else '−'}"
        elif n in ("+", "-"):
            n = "IN" + ("+" if n == "+" else "−")
        n = n.replace("~{", "/").replace("}", "")  # actif bas KiCad 6 : ~{RESET} -> /RESET
        out.setdefault(p["num"], {"num": p["num"], "name": n, "type": p["type"]})
    return out


# ───────────────────────── Rendu ─────────────────────────
TYPE_COLOR = {"power_in": "#e8776c", "power_out": "#46c08a", "output": "#5fd3c6",
              "input": "#e8eaef", "bidi": "#a5a9f7", "tristate": "#a5a9f7",
              "passive": "#c4cad4", "oc": "#5fd3c6", "oe": "#5fd3c6",
              "nc": "#646d7c", "unspec": "#c4cad4"}


_PWR = re.compile(r"^(GND|AGND|DGND|PGND|VSS|VEE|V-|VCC|VDD|VBAT|VIN|V\+|3V3|5V|VCC[-+]?|VDDA?|AVDD)")


def _power_color(name, typ):
    u = name.upper()
    if typ in ("power_in", "power_out") or _PWR.match(u):
        if any(k in u for k in ("GND", "VSS", "V-", "VEE", "VCC-")):
            return "#7fa6e8"
        return "#e8776c"
    return TYPE_COLOR.get(typ, "#c4cad4")


def _bbox(points):
    xs = [p[0] for p in points]; ys = [p[1] for p in points]
    return min(xs), min(ys), max(xs), max(ys)


def _esc(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def render_pinout(fp, pins, title=""):
    """Vue de dessus : boîtier + broches placées selon les pads réels.

    Échelle pilotée par le pas des broches (texte lisible quel que soit le
    boîtier), cadre SVG ajusté à l'encombrement réel des labels."""
    pads = [p for p in fp["pads"] if p["num"] not in ("", None) and not p["back_only"]]
    if not pads:
        return ""
    x0, y0, x1, y1 = _bbox([(p["x"], p["y"]) for p in pads])
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    hx, hy = max((x1 - x0) / 2, 1e-6), max((y1 - y0) / 2, 1e-6)
    ep = [p for p in pads if abs(p["x"] - cx) < 0.6 * hx and abs(p["y"] - cy) < 0.6 * hy and len(pads) > 4]
    pads = [p for p in pads if p not in ep]
    if not pads:
        return ""
    x0, y0, x1, y1 = _bbox([(p["x"], p["y"]) for p in pads])
    cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
    # côté de chaque pad
    sides = {}
    for p in pads:
        nx = (p["x"] - cx) / max(x1 - x0, 1e-6); ny = (p["y"] - cy) / max(y1 - y0, 1e-6)
        if abs(nx) >= abs(ny):
            sides[id(p)] = "L" if nx < 0 else "R"
        else:
            sides[id(p)] = "T" if ny < 0 else "B"
    # pas = plus petit écart entre voisins d'un même côté
    pitch = None
    for sd in "LRTB":
        grp = sorted((p["y"] if sd in "LR" else p["x"]) for p in pads if sides[id(p)] == sd)
        for u, v in zip(grp, grp[1:]):
            if v - u > 1e-6:
                pitch = min(pitch, v - u) if pitch else v - u
    pitch = pitch or max(x1 - x0, y1 - y0, 1.0)
    span = max(x1 - x0, y1 - y0, 1.0)
    S = min(max(30.0 / pitch, 150.0 / span), 420.0 / span)
    fs = max(10.0, min(14.0, pitch * S * 0.62))
    cw = fs * 0.62                                   # largeur moyenne d'un caractère mono
    X = lambda v: v * S
    Y = lambda v: v * S
    fab = [g for g in fp["graphics"] if g["layer"] == "F.Fab" and g["tag"] in ("fp_line", "fp_rect")]
    if fab:
        bx0, by0, bx1, by1 = _bbox([g["a"] for g in fab] + [g["b"] for g in fab])
        bx0, bx1 = max(bx0, x0 + 0.05), min(bx1, x1 - 0.05) if x1 - x0 > 0.5 else (bx0, bx1)
    else:
        bx0, by0, bx1, by1 = x0 + 0.6, y0 - 0.6, x1 - 0.6, y1 + 0.6
    if not (bx0 < bx1):
        bx0, bx1 = x0 + 0.4, x1 - 0.4
    els, bnd = [], [X(bx0), Y(by0), X(bx1), Y(by1)]

    def grow(xa, ya, xb, yb):
        bnd[0] = min(bnd[0], xa); bnd[1] = min(bnd[1], ya); bnd[2] = max(bnd[2], xb); bnd[3] = max(bnd[3], yb)

    els.append(f'<rect x="{X(bx0):.1f}" y="{Y(by0):.1f}" width="{(bx1-bx0)*S:.1f}" height="{(by1-by0)*S:.1f}" '
               f'rx="8" fill="#1d212a" stroke="#39414f" stroke-width="1.5"/>')
    if title and (bx1 - bx0) * S > len(title) * cw + 16:
        els.append(f'<text x="{X((bx0+bx1)/2):.1f}" y="{Y((by0+by1)/2)+fs*0.35:.1f}" text-anchor="middle" '
                   f'fill="#a3acba" font-size="{fs:.1f}">{_esc(title)}</text>')
    pl = 16                                           # longueur d'une patte
    for p in pads:
        info = pins.get(p["num"], {"name": "", "type": "unspec"})
        col = _power_color(info["name"], info["type"])
        sd = sides[id(p)]
        name, num = _esc(info["name"]), _esc(p["num"])
        txt_len = (len(info["name"]) + len(str(p["num"])) + 1) * cw
        if sd in "LR":
            py = Y(p["y"]); left = sd == "L"
            ex = X(bx0) if left else X(bx1)
            rx = ex - pl if left else ex
            els.append(f'<rect x="{rx:.1f}" y="{py-5:.1f}" width="{pl}" height="10" rx="2" fill="#39414f"/>')
            tx = rx - 7 if left else rx + pl + 7
            lab = (f'{name} <tspan fill="#8a93a3">{num}</tspan>' if left
                   else f'<tspan fill="#8a93a3">{num}</tspan> {name}')
            els.append(f'<text x="{tx:.1f}" y="{py+fs*0.35:.1f}" text-anchor="{"end" if left else "start"}" '
                       f'font-size="{fs:.1f}" fill="{col}">{lab}</text>')
            grow(tx - txt_len if left else tx, py - fs, tx if left else tx + txt_len, py + fs)
        else:
            px = X(p["x"]); top = sd == "T"
            ey = Y(by0) if top else Y(by1)
            ry = ey - pl if top else ey
            els.append(f'<rect x="{px-5:.1f}" y="{ry:.1f}" width="10" height="{pl}" rx="2" fill="#39414f"/>')
            ty = ry - 7 if top else ry + pl + 7
            lab = f'{num} {name}' if top else f'{name} <tspan fill="#8a93a3">{num}</tspan>'
            if not top:
                lab = f'<tspan fill="#8a93a3">{num}</tspan> {name}'
            els.append(f'<text x="{px+fs*0.35:.1f}" y="{ty:.1f}" font-size="{fs:.1f}" fill="{col}" '
                       f'text-anchor="{"start" if top else "end"}" transform="rotate(-90 {px+fs*0.35:.1f} {ty:.1f})">{lab}</text>')
            grow(px - fs, ty - txt_len if top else ty, px + fs, ty if top else ty + txt_len)
    p1 = next((p for p in pads if p["num"] == "1"), None)
    if p1:
        sd = sides[id(p1)]
        dx = X(p1["x"]); dy = Y(p1["y"])
        if sd == "L": dx = X(bx0) + 11
        elif sd == "R": dx = X(bx1) - 11
        elif sd == "T": dy = Y(by0) + 11
        else: dy = Y(by1) - 11
        els.append(f'<circle cx="{dx:.1f}" cy="{dy:.1f}" r="4" fill="#4a5263"/>')
    if ep:
        nm = pins.get(ep[0]["num"], {}).get("name") or "EP"
        t = f'pad {ep[0]["num"]} central · {nm}'
        els.append(f'<text x="{X(cx):.1f}" y="{Y((by0+by1)/2)+fs*1.8:.1f}" text-anchor="middle" fill="#7fa6e8" '
                   f'font-size="{fs*0.85:.1f}">{_esc(t)}</text>')
    m = 14
    vx, vy, vw, vh = bnd[0] - m, bnd[1] - m, bnd[2] - bnd[0] + 2 * m, bnd[3] - bnd[1] + 2 * m
    return (f'<svg viewBox="{vx:.0f} {vy:.0f} {vw:.0f} {vh:.0f}" role="img" aria-label="Brochage {_esc(title)}" '
            f'style="width:100%;max-width:{vw:.0f}px;height:auto;font-family:JetBrains Mono,ui-monospace,monospace">'
            + "".join(els) + "</svg>")


def render_footprint(fp):
    """Empreinte cuivre vue de dessus, dans le style StockElec."""
    pts = []
    for p in fp["pads"]:
        pts += [(p["x"] - p["w"] / 2, p["y"] - p["h"] / 2), (p["x"] + p["w"] / 2, p["y"] + p["h"] / 2)]
    for g in fp["graphics"]:
        for k in ("a", "b", "c", "e", "s", "m"):
            if k in g:
                pts.append(tuple(g[k]))
        for q in g.get("pts", []):
            pts.append(tuple(q))
    x0, y0, x1, y1 = _bbox(pts)
    pad = 1.2
    x0 -= pad; y0 -= pad; x1 += pad; y1 += pad
    S = min(340 / (x1 - x0), 300 / (y1 - y0))
    W, H = (x1 - x0) * S, (y1 - y0) * S + 46
    X = lambda v: (v - x0) * S
    Y = lambda v: (v - y0) * S
    out = [f'<svg viewBox="0 0 {W:.0f} {H:.0f}" role="img" aria-label="Empreinte {_esc(fp["name"])}" '
           f'style="width:100%;max-width:{W:.0f}px;height:auto;font-family:JetBrains Mono,ui-monospace,monospace">']
    # grille 1 mm
    out.append('<g stroke="#1b1f27" stroke-width="1">')
    gx = math.ceil(x0)
    while gx <= x1:
        out.append(f'<line x1="{X(gx):.1f}" y1="0" x2="{X(gx):.1f}" y2="{(y1-y0)*S:.1f}"/>'); gx += 1
    gy = math.ceil(y0)
    while gy <= y1:
        out.append(f'<line x1="0" y1="{Y(gy):.1f}" x2="{W:.1f}" y2="{Y(gy):.1f}"/>'); gy += 1
    out.append("</g>")
    style = {"F.CrtYd": 'stroke="#4a5263" stroke-width="1" stroke-dasharray="4 3" fill="none"',
             "F.Fab": 'stroke="#646d7c" stroke-width="1.2" fill="none"',
             "F.SilkS": 'stroke="#e8eaef" stroke-width="1.8" fill="none" stroke-linecap="round"'}
    for layer in ("F.CrtYd", "F.Fab"):
        for g in fp["graphics"]:
            if g["layer"] == layer:
                out.append(_graphic(g, X, Y, style[layer], S))
    for p in fp["pads"]:
        cx, cy, w, h = X(p["x"]), Y(p["y"]), p["w"] * S, p["h"] * S
        col = "#d9a441" if p["num"] != "1" else "#f0c060"
        if p["shape"] == "circle":
            el = f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{w/2:.1f}" fill="{col}"/>'
        else:
            r = min(w, h) / 2 if p["shape"] == "oval" else (min(w, h) * 0.25 if p["shape"] == "roundrect" else 1)
            el = f'<rect x="{cx-w/2:.1f}" y="{cy-h/2:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r:.1f}" fill="{col}"/>'
        out.append(el)
        if p["drill"]:
            out.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{p["drill"]*S/2:.1f}" fill="#0e1014"/>')
        fs = max(9, min(14, min(w, h) * 0.55))
        out.append(f'<text x="{cx:.1f}" y="{cy+fs*0.36:.1f}" text-anchor="middle" font-size="{fs:.0f}" '
                   f'font-weight="600" fill="#1a1407">{_esc(p["num"])}</text>')
    for g in fp["graphics"]:
        if g["layer"] == "F.SilkS":
            out.append(_graphic(g, X, Y, style["F.SilkS"], S))
    # cotes : pas + encombrement des pads
    smd = [p for p in fp["pads"] if p["num"]]
    col_x = {}
    for p in smd:
        col_x.setdefault(round(p["x"], 2), []).append(p["y"])
    pitch = None
    for ys in col_x.values():
        ys = sorted(ys)
        if len(ys) > 1:
            pitch = min(b - a for a, b in zip(ys, ys[1:]))
            break
    px0, _, px1, _ = _bbox([(p["x"] - p["w"] / 2, 0) for p in smd] + [(p["x"] + p["w"] / 2, 0) for p in smd])
    base = (y1 - y0) * S + 18
    out.append(f'<line x1="{X(px0):.1f}" y1="{base:.1f}" x2="{X(px1):.1f}" y2="{base:.1f}" stroke="#5fd3c6" stroke-width="1.2"/>')
    out.append(f'<line x1="{X(px0):.1f}" y1="{base-5:.1f}" x2="{X(px0):.1f}" y2="{base+5:.1f}" stroke="#5fd3c6"/>')
    out.append(f'<line x1="{X(px1):.1f}" y1="{base-5:.1f}" x2="{X(px1):.1f}" y2="{base+5:.1f}" stroke="#5fd3c6"/>')
    label = f"{px1 - px0:.2f} mm"
    if pitch:
        label += f"  ·  pas {pitch:.2f} mm"
    out.append(f'<text x="{(X(px0)+X(px1))/2:.1f}" y="{base+20:.1f}" text-anchor="middle" font-size="12" fill="#5fd3c6">{label}</text>')
    out.append("</svg>")
    return "".join(out)


def _graphic(g, X, Y, st, S):
    t = g["tag"]
    if t == "fp_line":
        return f'<line x1="{X(g["a"][0]):.1f}" y1="{Y(g["a"][1]):.1f}" x2="{X(g["b"][0]):.1f}" y2="{Y(g["b"][1]):.1f}" {st}/>'
    if t == "fp_rect":
        xa, xb = sorted([X(g["a"][0]), X(g["b"][0])]); ya, yb = sorted([Y(g["a"][1]), Y(g["b"][1])])
        return f'<rect x="{xa:.1f}" y="{ya:.1f}" width="{xb-xa:.1f}" height="{yb-ya:.1f}" {st}/>'
    if t == "fp_circle":
        r = math.dist(g["c"], g["e"]) * S
        return f'<circle cx="{X(g["c"][0]):.1f}" cy="{Y(g["c"][1]):.1f}" r="{r:.1f}" {st}/>'
    if t == "fp_poly" and g.get("pts"):
        pts = " ".join(f"{X(a):.1f},{Y(b):.1f}" for a, b in g["pts"])
        return f'<polygon points="{pts}" {st}/>'
    if t == "fp_arc":
        if g.get("v5"):
            c, s = g["s"], g["e"]; r = math.dist(c, s)
            a0 = math.atan2(s[1] - c[1], s[0] - c[0]); a1 = a0 + math.radians(g["ang"])
            e = (c[0] + r * math.cos(a1), c[1] + r * math.sin(a1)); st_, en = s, e
            large = 1 if abs(g["ang"]) > 180 else 0; sweep = 1 if g["ang"] > 0 else 0
        else:
            st_, en = g["s"], g["e"]; r = _circ_r(g["s"], g["m"], g["e"]); large, sweep = 0, 1
        return (f'<path d="M{X(st_[0]):.1f},{Y(st_[1]):.1f} A{r*S:.1f},{r*S:.1f} 0 {large} {sweep} '
                f'{X(en[0]):.1f},{Y(en[1]):.1f}" {st}/>')
    return ""


def _circ_r(a, b, c):
    ax, ay = a; bx, by = b; cx, cy = c
    d = 2 * (ax * (by - cy) + bx * (cy - ay) + cx * (ay - by))
    if abs(d) < 1e-9:
        return 0
    ux = ((ax**2 + ay**2) * (by - cy) + (bx**2 + by**2) * (cy - ay) + (cx**2 + cy**2) * (ay - by)) / d
    uy = ((ax**2 + ay**2) * (cx - bx) + (bx**2 + by**2) * (ax - cx) + (cx**2 + cy**2) * (bx - ax)) / d
    return math.dist((ux, uy), a)


# ───────────────────────── Point d'entrée app ─────────────────────────
import logging

logger = logging.getLogger(__name__)


def _read(path):
    with open(path, encoding="utf-8", errors="replace") as f:
        return f.read()


def _symbol_pins(sym_path):
    text = _read(sym_path)
    if sym_path.lower().endswith(".lib"):
        m = re.search(r"^DEF (\S+)", text, flags=re.M)
        return parse_symbol_v5(text, m.group(1)) if m else []
    return parse_symbol_v6(text)


def _fake_footprint(pins):
    """Pas d'empreinte : boîtier double rangée générique (1 en haut à gauche,
    sens antihoraire), pas de 2,54 mm."""
    nums = sorted({p["num"] for p in pins}, key=lambda n: (not str(n).isdigit(), int(n) if str(n).isdigit() else 0, str(n)))
    n = len(nums)
    half = (n + 1) // 2
    pads = []
    for i, num in enumerate(nums):
        if i < half:
            x, y = -3.81, i * 2.54
        else:
            x, y = 3.81, (n - 1 - i) * 2.54
        pads.append({"num": num, "type": "smd", "shape": "rect", "x": x, "y": y,
                     "w": 1.5, "h": 0.8, "drill": 0, "back_only": False})
    return {"name": "", "pads": pads, "graphics": []}


def _standalone(svg):
    """SVG utilisable seul (route plein écran) : xmlns + fond sombre."""
    if not svg:
        return svg
    return svg.replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" ', 1)


# ── Où lire : la bibliothèque fusionnée (celle que KiCad utilise) d'abord ──
_SYM_NAME = re.compile(r'\(symbol\s+"((?:[^"\\]|\\.)*)"')


def _symbol_name(sym_path):
    m = _SYM_NAME.search(_read(sym_path))
    return m.group(1) if m else None


def _extract_block(text, name):
    """Bloc (symbol "name" ...) de premier niveau, sans parser tout le fichier."""
    key = f'(symbol "{name}"'
    i = text.find(key)
    while i != -1:
        depth, j, n, in_str = 0, i, len(text), False
        while j < n:
            ch = text[j]
            if in_str:
                if ch == "\\":
                    j += 1
                elif ch == '"':
                    in_str = False
            elif ch == '"':
                in_str = True
            elif ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    return text[i:j + 1]
            j += 1
        i = text.find(key, i + 1)
    return None


def resolve_sources(paths):
    """Fichiers à lire pour l'aperçu.

    StockElec garde deux copies : <Cat>/<Pièce>_<REF>/ (copie brute du
    composant) et la bibliothèque fusionnée de la catégorie
    (<Cat>/<prefix><Cat>.kicad_sym et <Cat>/<prefix><Cat>.pretty/), qui est
    celle enregistrée dans KiCad. Les modifications faites dans KiCad
    atterrissent dans la fusionnée : on la lit en priorité, et on retombe sur
    la copie du composant si le symbole / l'empreinte n'y est pas.

    Renvoie {'sym': {'path','name','lib','text','merged'} | None,
             'fp':  {'path','lib','merged'} | None}."""
    out = {"sym": None, "fp": None}
    sym_path = (paths or {}).get("symbol")
    fp_path = (paths or {}).get("footprint")
    if sym_path:
        name = _symbol_name(sym_path)
        cat_dir = os.path.dirname(os.path.dirname(sym_path))
        for lib in sorted(glob.glob(os.path.join(cat_dir, "*.kicad_sym"))):
            if not name:
                break
            block = _extract_block(_read(lib), name)
            if block:
                out["sym"] = {"path": lib, "name": name, "merged": True,
                              "lib": os.path.splitext(os.path.basename(lib))[0],
                              "text": "(kicad_symbol_lib " + block + ")"}
                break
        if not out["sym"]:
            out["sym"] = {"path": sym_path, "name": name, "merged": False,
                          "lib": os.path.splitext(os.path.basename(sym_path))[0],
                          "text": _read(sym_path)}
    if fp_path:
        cat_dir = os.path.dirname(os.path.dirname(fp_path))
        merged = sorted(glob.glob(os.path.join(cat_dir, "*.pretty", os.path.basename(fp_path))))
        src = merged[0] if merged else fp_path
        lib = (os.path.splitext(os.path.basename(os.path.dirname(src)))[0] if merged
               else os.path.splitext(os.path.basename(fp_path))[0])
        out["fp"] = {"path": src, "lib": lib, "merged": bool(merged)}
    return out


def render_component(paths, title=""):
    """paths = get_component_kicad_status(...)['paths'].

    Renvoie {'pinout', 'footprint' (svg|None), 'fp_name', 'sym_ref', 'fp_ref',
    'source', 'mtime', 'merged'} ou None si rien n'est exploitable (la fiche
    retombe alors sur EasyEDA). Ne lève jamais d'exception."""
    try:
        src = resolve_sources(paths)
    except Exception:  # noqa: BLE001
        logger.exception("[CAD] résolution des fichiers impossible : %s", paths)
        return None
    sym, fpi = src["sym"], src["fp"]
    if not sym and not fpi:
        return None
    out = {"pinout": None, "footprint": None, "fp_name": "", "sym_ref": "", "fp_ref": "",
           "source": "", "mtime": 0, "merged": bool((sym or {}).get("merged") or (fpi or {}).get("merged"))}
    files = []
    fp = None
    try:
        if fpi:
            fp = parse_footprint(_read(fpi["path"]))
            out["fp_name"] = fp.get("name") or ""
            out["fp_ref"] = f'{fpi["lib"]}:{out["fp_name"]}' if out["fp_name"] else ""
            out["footprint"] = _standalone(render_footprint(fp)) if fp["pads"] else None
            files.append(fpi["path"])
    except Exception:  # noqa: BLE001
        logger.exception("[CAD] empreinte illisible : %s", (fpi or {}).get("path"))
        fp = None
    try:
        if sym:
            pins = clean_pins(parse_symbol_v6(sym["text"], sym["name"])
                              if not sym["path"].lower().endswith(".lib") else _symbol_pins(sym["path"]))
            out["sym_ref"] = f'{sym["lib"]}:{sym["name"]}' if sym["name"] else ""
            files.append(sym["path"])
        else:
            pins = {}
        base = fp if (fp and fp["pads"]) else (_fake_footprint(list(pins.values())) if pins else None)
        if base:
            out["pinout"] = _standalone(render_pinout(base, pins, title))
    except Exception:  # noqa: BLE001
        logger.exception("[CAD] symbole illisible : %s", (sym or {}).get("path"))
    if not out["pinout"] and not out["footprint"]:
        return None
    if files:
        newest = max(files, key=lambda f: os.path.getmtime(f))
        out["mtime"] = os.path.getmtime(newest)
        out["source"] = (sym or fpi)["lib"]
    return out
