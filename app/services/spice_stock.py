"""Modèles de simulation pour tout le stock : analyse, vérification, écriture.

Rien n'est écrit pendant l'analyse. L'écriture produit, pour chaque composant :
  <dossier composant>/<SE_ref>.lib           le sous-circuit généré
  champs Sim.Library / Sim.Name / Sim.Pins   dans le symbole du dossier composant
                                             ET dans la librairie fusionnée
Sim.Library est un chemin absolu, comme les URI des librairies dans
sym-lib-table : le même dossier Dropbox doit donc avoir le même chemin sur les
deux PC.
"""
import hashlib
import json
import os
import re
from datetime import datetime

from app.database import get_db
from app.services import spice_gen as gen
from app.services import spice_symbols as syms

STATUS = {
    "ready":       ("Prêt", "ok"),
    "written":     ("À jour", "done"),
    "outdated":    ("À réécrire", "warn"),
    "pins":        ("Brochage à vérifier", "warn"),
    "missing":     ("Paramètres manquants", "warn"),
    "nosymbol":    ("Pas de symbole", "off"),
    "native":      ("Natif KiCad", "off"),
    "unsupported": ("Non géré", "off"),
    "skip":        ("Ignoré", "off"),
    "error":       ("Erreur", "err"),
}

_CHECKS = {}   # empreinte du modèle -> résultat ngspice (cache mémoire)


def ensure_table(db):
    db.execute("""CREATE TABLE IF NOT EXISTS spice_models (
        component_id INTEGER PRIMARY KEY REFERENCES components(id) ON DELETE CASCADE,
        family     TEXT DEFAULT '',
        overrides  TEXT DEFAULT '{}',
        roles      TEXT DEFAULT '{}',
        roles_ok   INTEGER DEFAULT 0,
        skip       INTEGER DEFAULT 0,
        written_at TEXT DEFAULT '')""")


def _comp_dir(kicad_dir, lcsc, cid):
    import glob
    for pat in ([f"*_{lcsc}"] if lcsc else []) + [f"*_id{cid}"]:
        hits = glob.glob(os.path.join(kicad_dir, "*", pat))
        if hits:
            return hits[0]
    return None


def sim_name(lcsc, cid):
    return "SE_" + re.sub(r"[^A-Za-z0-9_]", "_", lcsc or f"ID{cid}")


def _rows(db, ids=None):
    sql = ("SELECT c.id, c.lcsc_part_number, c.mpn, c.manufacturer, c.package, c.description, c.attributes, "
           "cat.full_path AS category, s.family AS f_family, s.overrides, s.roles AS f_roles, s.roles_ok, "
           "s.skip, s.written_at FROM components c LEFT JOIN categories cat ON cat.id = c.category_id "
           "LEFT JOIN spice_models s ON s.component_id = c.id")
    if ids:
        sql += f" WHERE c.id IN ({','.join('?' * len(ids))})"
        return db.execute(sql + " ORDER BY cat.full_path, c.mpn", list(ids)).fetchall()
    return db.execute(sql + " ORDER BY cat.full_path, c.mpn").fetchall()


def _loads(s, default):
    try:
        v = json.loads(s or "")
        return v if isinstance(v, type(default)) else default
    except (TypeError, ValueError):
        return default


def analyse(row, kicad_dir, prefix):
    """Tout ce qu'il faut savoir sur un composant, sans rien écrire."""
    attrs = _loads(row["attributes"], {})
    auto_family, reason = gen.classify(row["category"], row["description"], attrs)
    family = row["f_family"] or auto_family
    st = {"id": row["id"], "lcsc": row["lcsc_part_number"] or "", "mpn": row["mpn"] or "",
          "manufacturer": row["manufacturer"] or "", "package": row["package"] or "",
          "description": row["description"] or "", "category": row["category"] or "",
          "family": family, "auto_family": auto_family, "family_forced": bool(row["f_family"]),
          "family_label": gen.FAMILIES.get(family, {}).get("label", family), "reason": reason,
          "params": [], "missing": [], "pins": [], "roles": {}, "roles_sure": False, "roles_ok": bool(row["roles_ok"]),
          "roles_note": "", "notes": [], "sim_name": sim_name(row["lcsc_part_number"], row["id"]),
          "subckt": "", "sim_pins": "", "comp_dir": None, "sym_path": None, "sym_name": None,
          "merged_path": None, "lib_path": None, "written_at": row["written_at"] or "", "overrides":
          _loads(row["overrides"], {}), "attrs": attrs}
    if row["skip"]:
        return _status(st, "skip")
    if family == "native":
        return _status(st, "native")
    if family == "unsupported":
        return _status(st, "unsupported")
    st["params"], st["missing"] = gen.effective(family, attrs, st["overrides"])
    comp_dir = _comp_dir(kicad_dir, row["lcsc_part_number"], row["id"])
    sym_path = syms.symbol_file(comp_dir) if comp_dir else None
    if not sym_path:
        return _status(st, "nosymbol")
    st["comp_dir"], st["sym_path"] = comp_dir, sym_path
    st["sym_name"], st["pins"] = syms.read_symbol(sym_path)
    st["merged_path"] = syms.merged_lib_path(comp_dir, prefix)
    st["lib_path"] = os.path.join(comp_dir, st["sim_name"] + ".lib")
    guess, sure, note = gen.guess_roles(family, st["pins"], row["package"] or "")
    saved = _loads(row["f_roles"], {})
    if saved and set(saved) == {n for n, _ in st["pins"]}:
        st["roles"], st["roles_note"] = saved, "brochage saisi à la main"
        st["roles_sure"] = True
    else:
        st["roles"], st["roles_sure"], st["roles_note"] = guess, sure, note
    if st["missing"]:
        return _status(st, "missing")
    try:
        vals = gen._vals(st["params"])
        st["subckt"], st["sim_pins"], st["notes"] = gen.build_subckt(
            st["sim_name"], family, vals, st["pins"], st["roles"])
    except ValueError as e:
        st["notes"] = [str(e)]
        return _status(st, "pins")
    except Exception as e:  # noqa: BLE001 — un composant bizarre ne doit pas casser la page
        st["notes"] = [f"{type(e).__name__} : {e}"]
        return _status(st, "error")
    if not (st["roles_sure"] or st["roles_ok"]):
        return _status(st, "pins")
    if _is_written(st):
        return _status(st, "written")
    if st["written_at"]:
        return _status(st, "outdated")
    return _status(st, "ready")


def _status(st, code):
    st["status"] = code
    st["status_label"], st["status_tone"] = STATUS[code]
    return st


def fields_for(st):
    return {"Sim.Library": st["lib_path"].replace("\\", "/"), "Sim.Name": st["sim_name"], "Sim.Pins": st["sim_pins"]}


def _is_written(st):
    try:
        with open(st["lib_path"], encoding="utf-8") as f:
            if f.read() != st["subckt"]:
                return False
    except OSError:
        return False
    want = fields_for(st)
    for path in filter(None, [st["sym_path"], st["merged_path"]]):
        if syms.read_fields(path, st["sym_name"]) != want:
            return False
    return True


def analyse_all(kicad_dir, prefix, ids=None):
    db = get_db()
    ensure_table(db)
    return [analyse(r, kicad_dir, prefix) for r in _rows(db, ids)]


def summary(items):
    counts = {k: 0 for k in STATUS}
    for it in items:
        counts[it["status"]] += 1
    return counts


def run_check(st, ngspice):
    if not st["subckt"]:
        return {"ok": None, "msg": "pas de modèle"}
    key = hashlib.sha1((ngspice + st["subckt"] + json.dumps(st["roles"], sort_keys=True)).encode()).hexdigest()
    if key not in _CHECKS:
        _CHECKS[key] = gen.check(ngspice, st["family"], st["sim_name"], st["subckt"], st["pins"], st["roles"],
                                 gen._vals(st["params"]))
    return _CHECKS[key]


def detail(st, ngspice):
    """Version JSON pour le panneau de détail (courbes et vérif comprises)."""
    out = {k: v for k, v in st.items() if k not in ("attrs",)}
    out["attrs"] = st["attrs"]
    fam = gen.FAMILIES.get(st["family"], {})
    out["roles_choices"] = fam.get("roles", []) + fam.get("optional", []) + ["NC"]
    out["families"] = {k: v["label"] for k, v in gen.FAMILIES.items()}
    out["fields"] = fields_for(st) if st.get("lib_path") and st["subckt"] else {}
    out["current_fields"] = syms.read_fields(st["sym_path"], st["sym_name"]) if st["sym_path"] else {}
    out["curves"], out["check"] = None, None
    if st["subckt"]:
        try:
            _, _, _, derived = gen.model_card(st["family"], gen._vals(st["params"]), st["sim_name"])
            out["curves"] = gen.curves(st["family"], gen._vals(st["params"]), derived)
        except Exception:  # noqa: BLE001
            out["curves"] = None
        out["check"] = run_check(st, ngspice)
    return out


def save_settings(cid, data):
    """Enregistre famille forcée, valeurs manuelles, brochage, ignoré."""
    db = get_db()
    ensure_table(db)
    db.execute("INSERT OR IGNORE INTO spice_models(component_id) VALUES (?)", (cid,))
    if "family" in data:
        fam = data["family"] if data["family"] in gen.FAMILIES else ""
        db.execute("UPDATE spice_models SET family=?, roles='{}', roles_ok=0 WHERE component_id=?", (fam, cid))
    if "overrides" in data:
        ov = {}
        for k, v in (data["overrides"] or {}).items():
            if v in (None, ""):
                continue
            try:
                ov[k] = _parse_number(v)
            except ValueError:
                continue
        db.execute("UPDATE spice_models SET overrides=? WHERE component_id=?", (json.dumps(ov), cid))
    if "roles" in data:
        db.execute("UPDATE spice_models SET roles=?, roles_ok=? WHERE component_id=?",
                   (json.dumps(data["roles"] or {}), 1 if data.get("roles_ok") else 0, cid))
    elif "roles_ok" in data:
        db.execute("UPDATE spice_models SET roles_ok=? WHERE component_id=?", (1 if data["roles_ok"] else 0, cid))
    if "skip" in data:
        db.execute("UPDATE spice_models SET skip=? WHERE component_id=?", (1 if data["skip"] else 0, cid))
    db.commit()


def _parse_number(v):
    """'48m', '2.4n', '0,048', '48mΩ' -> float."""
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).strip().replace(",", ".")
    s = re.sub(r"(Ω|ohm|[VAFHs]|Hz)$", "", s, flags=re.I).strip()
    m = re.fullmatch(r"([-+]?\d*\.?\d+(?:e[-+]?\d+)?)\s*(meg|[pnuµmkKMG]?)", s, flags=re.I)
    if not m:
        raise ValueError(v)
    pre = m.group(2)
    mult = 1e6 if pre.lower() == "meg" else gen._SI.get(pre, 1.0)
    return float(m.group(1)) * mult


def _backup_root(instance_dir):
    return os.path.join(instance_dir, "sim_backups", datetime.now().strftime("%Y-%m-%d_%H%M%S"))


def write(items, ngspice, instance_dir, kicad_dir, force=False):
    """Écrit les composants prêts (ou à réécrire). Renvoie {done, skipped:[(id, msg)], errors:[...]}."""
    db = get_db()
    ensure_table(db)
    report = {"done": [], "skipped": [], "errors": []}
    backed, broot = set(), _backup_root(instance_dir)
    for st in items:
        if st["status"] not in ("ready", "outdated", "written"):
            report["skipped"].append([st["id"], st["mpn"] or st["lcsc"], st["status_label"]])
            continue
        if ngspice and not force:
            res = run_check(st, ngspice)
            if res.get("ok") is False:
                report["skipped"].append([st["id"], st["mpn"] or st["lcsc"], "vérif ngspice ratée : " + res.get("msg", "")])
                continue
        try:
            with open(st["lib_path"], "w", encoding="ascii", errors="replace", newline="\n") as f:
                f.write(st["subckt"])
            want = fields_for(st)
            for path in filter(None, [st["sym_path"], st["merged_path"]]):
                syms.backup_once(path, backed, broot, kicad_dir)
                ok, msg = syms.set_fields(path, st["sym_name"], want)
                if not ok:
                    raise RuntimeError(msg)
            db.execute("INSERT OR IGNORE INTO spice_models(component_id) VALUES (?)", (st["id"],))
            db.execute("UPDATE spice_models SET written_at=? WHERE component_id=?",
                       (datetime.now().strftime("%Y-%m-%d %H:%M"), st["id"]))
            report["done"].append([st["id"], st["mpn"] or st["lcsc"]])
        except Exception as e:  # noqa: BLE001
            report["errors"].append([st["id"], st["mpn"] or st["lcsc"], str(e)[:200]])
    db.commit()
    report["backups"] = len(backed)
    report["backup_dir"] = broot if backed else ""
    return report


def remove(items, instance_dir, kicad_dir):
    """Retire les champs Sim.* et le .lib généré."""
    db = get_db()
    ensure_table(db)
    done, backed, broot = [], set(), _backup_root(instance_dir)
    for st in items:
        if not st.get("sym_path"):
            continue
        for path in filter(None, [st["sym_path"], st["merged_path"]]):
            syms.backup_once(path, backed, broot, kicad_dir)
            syms.set_fields(path, st["sym_name"], {})
        if st.get("lib_path") and os.path.isfile(st["lib_path"]):
            os.remove(st["lib_path"])
        db.execute("UPDATE spice_models SET written_at='' WHERE component_id=?", (st["id"],))
        done.append(st["id"])
    db.commit()
    return done


def fiche_state(row, kicad_status):
    """Badge « Simulation » de la fiche composant : {on, label, title}.
    Léger : pas de lecture du symbole, seulement le .lib écrit et la famille."""
    if kicad_status.get("spice"):
        return {"on": True, "label": "✓ Simulation", "title": "Modèle SPICE écrit dans le symbole — voir le détail"}
    attrs = _loads(row["attributes"], {})
    fam, reason = gen.classify(row["category_path"], row["description"], attrs)
    if fam == "native":
        return {"on": True, "label": "✓ Simulation", "title": "R / C / L : modèle natif de KiCad, rien à ajouter"}
    if fam == "unsupported":
        return {"on": False, "label": "Simulation", "title": f"Non géré : {reason}"}
    if not kicad_status.get("symbol"):
        return {"on": False, "label": "Simulation", "title": "Génère d'abord le symbole KiCad"}
    return {"on": False, "label": "Simulation", "title": f"{gen.FAMILIES[fam]['label']} : modèle pas encore écrit — ouvrir"}


def is_native(row):
    """R / C / L : simulables tels quels dans KiCad."""
    return gen.classify(row["category_path"], row["description"], {})[0] == "native"
