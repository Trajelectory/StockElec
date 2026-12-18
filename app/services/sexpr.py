"""Lecture des fichiers KiCad (S-expressions) : .kicad_sch, .kicad_pcb."""
import re

_TOKEN = re.compile(r'\(|\)|"(?:[^"\\]|\\.)*"|[^\s()"]+')


def parse(text):
    """Texte → listes imbriquées ; les chaînes perdent leurs guillemets."""
    stack, cur = [], []
    for tok in _TOKEN.findall(text):
        if tok == "(":
            stack.append(cur)
            cur = []
        elif tok == ")":
            if not stack:
                break
            done, cur = cur, stack.pop()
            cur.append(done)
        else:
            cur.append(tok[1:-1].replace('\\"', '"') if tok.startswith('"') else tok)
    return cur[0] if cur and isinstance(cur[0], list) else []


def child(node, name):
    """Premier sous-nœud (name …) ou None."""
    return next((c for c in node if isinstance(c, list) and c and c[0] == name), None)


def children(node, name):
    return [c for c in node if isinstance(c, list) and c and c[0] == name]


def flag(node, name):
    c = child(node, name)
    return bool(c and len(c) > 1 and c[1] == "yes")


def nums(node, name, n=2, default=None):
    """Les n premiers nombres de (name a b …), ou default."""
    c = child(node, name) if node else None
    if not c:
        return default
    try:
        vals = [float(v) for v in c[1:1 + n]]
    except (TypeError, ValueError):
        return default
    return vals + [0.0] * (n - len(vals))
