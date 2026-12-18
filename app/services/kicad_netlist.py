"""Contrôles électriques simples à partir de la netlist exportée par kicad-cli.

Recalculer la connectivité d'un schéma à la main (fils, jonctions, labels,
feuilles) serait long et fragile : on laisse KiCad le faire avec
« kicad-cli sch export netlist », lancé en arrière-plan à chaque sauvegarde.
Sans kicad-cli, ces contrôles sont simplement absents.
"""
import glob
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading

from app.services import sexpr

_cache = {}           # (chemin, empreinte) → {"nets": …} ou {"error": …}
_running = set()
_lock = threading.Lock()

_CANDIDATES = [
    r"C:\Program Files\KiCad\*\bin\kicad-cli.exe",
    "/Applications/KiCad/KiCad.app/Contents/MacOS/kicad-cli",
    "/usr/bin/kicad-cli", "/usr/local/bin/kicad-cli",
    os.path.expanduser("~/.local/bin/kicad-cli"),
]


def find_cli(custom=""):
    if custom and os.path.isfile(custom):
        return custom
    found = shutil.which("kicad-cli")
    if found:
        return found
    for pat in _CANDIDATES:
        # la version la plus récente d'abord (tri numérique : « 10.0 » passe avant « 9.0 »)
        hits = sorted(glob.glob(pat), key=lambda h: [int(n) for n in re.findall(r"\d+", h)], reverse=True)
        if hits:
            return hits[0]
    return None


def _export(cli, sch):
    out = os.path.join(tempfile.gettempdir(), f"stockelec_{abs(hash(sch))}.net")
    flags = {"creationflags": 0x08000000} if sys.platform == "win32" else {}   # pas de fenêtre console
    r = subprocess.run([cli, "sch", "export", "netlist", "--format", "kicadsexpr", "--output", out, sch],
                       capture_output=True, text=True, timeout=60, **flags)
    if r.returncode != 0 or not os.path.isfile(out):
        raise RuntimeError((r.stderr or r.stdout or "échec de kicad-cli").strip()[:200])
    with open(out, encoding="utf-8", errors="replace") as f:
        text = f.read()
    try:
        os.remove(out)
    except OSError:
        pass
    return parse(text)


def parse(text):
    """Netlist kicadsexpr → {nom du net: [(ref, broche, fonction, type)]}."""
    root = sexpr.parse(text)
    nets = {}
    for n in sexpr.children(sexpr.child(root, "nets") or [], "net"):
        name = sexpr.child(n, "name")
        nodes = []
        for nd in sexpr.children(n, "node"):
            get = lambda k: (sexpr.child(nd, k) or [None, ""])[1]
            nodes.append((get("ref"), get("pin"), get("pinfunction"), get("pintype")))
        nets[name[1] if name else ""] = nodes
    return nets


def get(sch, sig, cli):
    """Netlist pour cette version du schéma ; lance l'export en fond si besoin.
    Renvoie (nets | None, état) avec état ∈ ok, running, error:<msg>, nocli."""
    if not cli:
        return None, "nocli"
    key = (sch, sig)
    hit = _cache.get(key)
    if hit is not None:
        return (hit["nets"], "ok") if "nets" in hit else (None, "error:" + hit["error"])
    with _lock:
        if key not in _running:
            _running.add(key)

            def run():
                try:
                    _cache[key] = {"nets": _export(cli, sch)}
                except (OSError, RuntimeError, subprocess.SubprocessError, ValueError) as e:
                    _cache[key] = {"error": str(e)[:200]}
                finally:
                    _running.discard(key)
                    for k in [k for k in _cache if k[0] == sch and k != key]:
                        _cache.pop(k, None)

            threading.Thread(target=run, daemon=True).start()
    # En attendant, on garde le dernier résultat connu pour ce schéma.
    old = next((v for k, v in _cache.items() if k[0] == sch and "nets" in v), None)
    return (old["nets"] if old else None), "running"


# ───────── Contrôles ─────────
_GND = re.compile(r"^/?(GND|AGND|DGND|PGND|GNDA|GNDD|GNDPWR|VSS|0V|EARTH)\b", re.I)
_I2C = re.compile(r"(^|[/_\-.])(SDA|SCL)\d*($|[_\-.])", re.I)


def _short(name):
    return name.rsplit("/", 1)[-1] or name


def checks(nets):
    """Contrôles « bêta » : découplage des broches d'alimentation, tirages I2C."""
    out = []
    by_ref = {}
    for net, nodes in nets.items():
        for ref, pin, fn, typ in nodes:
            by_ref.setdefault(ref, []).append((net, pin, fn, typ))
    caps_on = lambda net: [r for r, *_ in nets.get(net, []) if re.match(r"^C\d", r or "")]

    # Découplage : chaque broche power_in d'un circuit intégré doit voir un condensateur.
    missing = []
    for ref, pins in sorted(by_ref.items()):
        if not re.match(r"^(U|IC)\d", ref or ""):
            continue
        seen = set()
        for net, pin, fn, typ in pins:
            if typ != "power_in" or _GND.match(_short(net)) or net in seen or net.startswith("unconnected"):
                continue
            seen.add(net)
            if not caps_on(net):
                missing.append((ref, fn or pin, _short(net)))
    if missing:
        txt = " ; ".join(f"{r} broche {f} (net {n})" for r, f, n in missing[:6]) + ("…" if len(missing) > 6 else "")
        out.append({"level": "warn", "title": f"{len(missing)} broche(s) d'alimentation sans condensateur",
                    "text": f"Aucun condensateur relié à : {txt}.", "refs": [], "tag": "bêta · connexions"})

    # Tirages I2C : un net SDA/SCL doit voir au moins une résistance.
    i2c = []
    for net, nodes in nets.items():
        named = _I2C.search(_short(net)) or any(re.fullmatch(r"(I2C\d?_)?(SDA|SCL)\d*", fn or "", re.I) for _, _, fn, _ in nodes)
        if not named or len(nodes) < 2:
            continue
        if not any(re.match(r"^R\d", r or "") for r, *_ in nodes):
            i2c.append(_short(net))
    if i2c:
        out.append({"level": "warn", "title": "Bus I2C sans résistance de tirage",
                    "text": f"Aucune résistance sur {', '.join(sorted(i2c)[:6])}. Sans tirage, le bus ne marche pas "
                            "(sauf si le module en a déjà).", "refs": [], "tag": "bêta · connexions"})
    return out
