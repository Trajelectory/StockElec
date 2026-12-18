"""Sessions d'assemblage guidé : une par projet tant qu'elle n'est pas terminée,
pour reprendre une soudure exactement là où on l'a laissée.

Colonnes simples (lues aussi par les widgets de stream) :
  phase      pick | solder | check | done
  picked     lignes sorties du tiroir
  soldered   lignes entièrement soudées, sur toutes les cartes
  current    ligne en cours
Le détail vit dans `progress` (JSON), voir clean_progress().
"""
import json
from datetime import datetime

from app.database import get_db

PHASES = ("pick", "solder", "check", "done")
MODES = ("piece", "board")
PAUSE_S = 600           # plus de 10 min sans geste : c'était une pause, pas du travail


# ───────── Avancement détaillé ─────────
def _ids(values):
    return [int(v) for v in values or [] if str(v).isdigit()]


def _text(v, n):
    return str(v or "").strip()[:n]


def clean_progress(raw, keep=None):
    """Avancement validé. `keep` = ancien avancement, pour les champs que seul le serveur écrit.

    done      {ligne: {carte: [réfs soudées]}}
    missing   [lignes « pas là »]          lost  {ligne: pièces perdues}
    notes     [{ref, board, text, at}]
    checks    {carte: {short: {rail: mesure}, volt: {rail: mesure}, pol: [lignes vues], fine: [lignes vues]}}
    mode      piece (une ligne sur toutes les cartes) | board (une carte après l'autre)
    cursor    {line, board, ref}            paused  chrono arrêté
    deducted  {ligne: pièces déjà décomptées} — écrit seulement à la clôture
    revision  révision du projet au démarrage
    """
    raw = raw if isinstance(raw, dict) else {}
    keep = keep or {}
    done = {}
    for line, boards in (raw.get("done") or {}).items():
        if str(line).isdigit() and isinstance(boards, dict):
            per = {str(b): sorted({_text(r, 20).upper() for r in refs if r})
                   for b, refs in boards.items() if str(b).isdigit() and isinstance(refs, list)}
            per = {b: refs for b, refs in per.items() if refs}
            if per:
                done[str(line)] = per
    checks = {}
    for b, c in (raw.get("checks") or {}).items():
        if str(b).isdigit() and isinstance(c, dict):
            checks[str(b)] = {
                "short": {_text(k, 60): _text(v, 12) for k, v in (c.get("short") or {}).items() if _text(v, 12)},
                "volt": {_text(k, 60): _text(v, 12) for k, v in (c.get("volt") or {}).items() if _text(v, 12)},
                "pol": _ids(c.get("pol")), "fine": _ids(c.get("fine")),
            }
    cursor = raw.get("cursor") if isinstance(raw.get("cursor"), dict) else {}
    return {
        "done": done,
        "missing": _ids(raw.get("missing")),
        "lost": {str(k): min(999, int(v)) for k, v in (raw.get("lost") or {}).items() if str(k).isdigit() and str(v).isdigit() and int(v)},
        "notes": [{"ref": _text(n.get("ref"), 20).upper(), "board": n.get("board") if isinstance(n.get("board"), int) else None,
                   "text": _text(n.get("text"), 500), "at": _text(n.get("at"), 20)}
                  for n in (raw.get("notes") or [])[:200] if isinstance(n, dict) and _text(n.get("text"), 500)],
        "checks": checks,
        "mode": raw.get("mode") if raw.get("mode") in MODES else "piece",
        "cursor": {"line": cursor.get("line") if isinstance(cursor.get("line"), int) else None,
                   "board": max(1, int(cursor["board"])) if str(cursor.get("board", "")).isdigit() else 1,
                   "ref": _text(cursor.get("ref"), 20).upper()},
        "paused": bool(raw.get("paused")),
        "deducted": keep.get("deducted", {}),
        "revision": keep.get("revision", ""),
    }


def _row(r):
    if not r:
        return None
    d = dict(r)
    d["picked"] = json.loads(d["picked"] or "[]")
    d["soldered"] = json.loads(d["soldered"] or "[]")
    try:
        prog = json.loads(d.get("progress") or "{}")
    except ValueError:
        prog = {}
    d["progress"] = clean_progress(prog, prog)
    return d


# ───────── Lecture ─────────
def active(project_id):
    return _row(get_db().execute(
        "SELECT * FROM assembly_sessions WHERE project_id = ? AND finished_at IS NULL ORDER BY id DESC LIMIT 1",
        (project_id,)).fetchone())


def get(session_id):
    return _row(get_db().execute("SELECT * FROM assembly_sessions WHERE id = ?", (session_id,)).fetchone())


# ───────── Écriture ─────────
def start(project_id, boards, revision=""):
    db = get_db()
    db.execute("DELETE FROM assembly_sessions WHERE project_id = ? AND finished_at IS NULL", (project_id,))
    prog = json.dumps({**clean_progress({}), "revision": revision or ""})
    cur = db.execute("INSERT INTO assembly_sessions (project_id, boards, progress) VALUES (?, ?, ?)",
                     (project_id, max(1, boards), prog))
    db.commit()
    return get(cur.lastrowid)


def _worked_seconds(row, now):
    """Secondes à ajouter au temps de travail : l'écart depuis le dernier geste, sauf pause."""
    if not row or not row["updated_at"]:
        return 0
    try:
        gap = (now - datetime.fromisoformat(row["updated_at"])).total_seconds()
        was_paused = json.loads(row["progress"] or "{}").get("paused")
    except ValueError:
        return 0
    return int(gap) if 0 < gap <= PAUSE_S and not was_paused else 0


def save(session_id, data, server=None):
    """Enregistre l'avancement envoyé par la page (clés présentes seulement).
    `server` : champs de progress que seul le serveur écrit (deducted…)."""
    db = get_db()
    row = db.execute("SELECT updated_at, progress FROM assembly_sessions WHERE id = ?", (session_id,)).fetchone()
    if not row:
        return
    sets, args = [], []
    if "boards" in data:
        sets.append("boards = ?"); args.append(max(1, min(999, int(data["boards"] or 1))))
    if data.get("phase") in PHASES:
        sets.append("phase = ?"); args.append(data["phase"])
    for key in ("picked", "soldered"):
        if isinstance(data.get(key), list):
            sets.append(f"{key} = ?"); args.append(json.dumps(_ids(data[key])))
    if "current" in data:
        sets.append("current = ?"); args.append(int(data["current"]) if str(data["current"]).isdigit() else None)
    if "note" in data:
        sets.append("note = ?"); args.append(_text(data["note"], 4000))
    if "progress" in data or server:
        try:
            old = json.loads(row["progress"] or "{}")
        except ValueError:
            old = {}
        prog = clean_progress(data.get("progress", old), {**old, **(server or {})})
        sets.append("progress = ?"); args.append(json.dumps(prog, ensure_ascii=False))
    if not sets:
        return
    now = datetime.now()
    worked = _worked_seconds(row, now)
    if worked:
        sets.append("active_seconds = active_seconds + ?"); args.append(worked)
    sets.append("updated_at = ?"); args.append(now.isoformat(timespec="seconds"))
    db.execute(f"UPDATE assembly_sessions SET {', '.join(sets)} WHERE id = ?", (*args, session_id))
    db.commit()


def finish(session_id):
    db = get_db()
    db.execute("UPDATE assembly_sessions SET finished_at = datetime('now', 'localtime'), phase = 'done' WHERE id = ?",
               (session_id,))
    db.commit()


def delete(session_id):
    db = get_db()
    db.execute("DELETE FROM assembly_sessions WHERE id = ?", (session_id,))
    db.commit()
