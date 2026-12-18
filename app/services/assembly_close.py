"""Clôture d'un assemblage : décompte du stock, journal et carnet du projet.

Un assemblage peut être clos en deux temps : on décompte ce qui est soudé et on
le garde « à finir » (pièces manquantes, cartes à reprendre) ; à la réception,
on termine les lignes restantes et on ne décompte que la différence.
"""
from datetime import datetime

from markupsafe import escape

from app.models import assembly as asm_model
from app.models import component as comp_model
from app.models import project as proj_model


def _plural(n, word, plural=None):
    return f"{n} {word if n == 1 else plural or word + 's'}"


def _deduct(project_id, tally, label):
    """Retire du stock les quantités par ligne. Renvoie (pièces retirées, {ligne: retiré}, composants sous le minimum)."""
    by_comp, line_comp = {}, {}
    for r in proj_model.bom(project_id):
        q = tally.get(r["id"], 0)
        if r["component_id"] and q:
            by_comp[r["component_id"]] = by_comp.get(r["component_id"], 0) + q
            line_comp[r["id"]] = r["component_id"]
    removed, below = 0, []
    taken = {}                                    # composant → ce qui a vraiment pu être retiré
    for cid, q in by_comp.items():
        cur = comp_model.get(cid)
        if not cur:
            continue
        new = max(0, cur["quantity"] - q)
        taken[cid] = cur["quantity"] - new
        removed += taken[cid]
        comp_model.set_quantity(cid, new, label)
        if cur["min_stock"] and cur["quantity"] > cur["min_stock"] >= new:
            below.append(cur["description"] or str(cid))
    per_line = {}
    for line, cid in line_comp.items():           # répartit ce qui a été retiré entre les lignes du composant
        q = min(tally[line], taken.get(cid, 0))
        taken[cid] = taken.get(cid, 0) - q
        if q:
            per_line[str(line)] = q
    return removed, per_line, below


def _notebook(project, sess, note, boards):
    """Ajoute au carnet du projet la note de fin et les notes prises pendant la soudure."""
    notes = sess["progress"]["notes"]
    if not note and not notes:
        return
    today = datetime.now().strftime("%d/%m/%Y")
    html = proj_model.notebook(project["id"])
    html += f"<h3>Assemblage du {today} · {_plural(boards, 'carte')}</h3>"
    if note:
        html += f"<p>{escape(note)}</p>"
    if notes:
        items = []
        for n in notes:
            where = f" (carte {n['board']})" if n["board"] else ""
            items.append(f"<li><b>{escape(n['ref'] or 'Général')}</b>{where} : {escape(n['text'])}</li>")
        html += f"<ul>{''.join(items)}</ul>"
    proj_model.save_notebook(project["id"], html)


def close(project, sess, tally, note, keep_open):
    """Décompte `tally` ({ligne: pièces}) et clôt la session, ou la garde « à finir ».
    Renvoie le message à afficher."""
    boards = sess["boards"]
    label = f"Assemblage « {project['name']} » ({_plural(boards, 'carte')})"
    removed, per_line, below = _deduct(project["id"], tally, label)

    deducted = dict(sess["progress"]["deducted"])
    for line, q in per_line.items():
        deducted[line] = deducted.get(line, 0) + q

    rev = f" (rév. {project['revision']})" if project["revision"] else ""
    if keep_open:
        prog = {**sess["progress"], "missing": []}          # les lignes « pas là » redeviennent à souder
        asm_model.save(sess["id"], {"phase": "solder", "progress": prog, "note": note}, server={"deducted": deducted})
        proj_model.log(project["id"], "build", f"Assemblage{rev} en partie décompté : {removed} pièces, le reste est « à finir »")
        msg = f"{removed} pièces décomptées. L'assemblage reste « à finir » : rouvre-le quand les pièces arrivent."
    else:
        asm_model.save(sess["id"], {"note": note}, server={"deducted": deducted})
        _notebook(project, asm_model.get(sess["id"]), note, boards)
        asm_model.finish(sess["id"])
        done = _plural(boards, "carte") + (" assemblées" if boards > 1 else " assemblée")
        proj_model.log(project["id"], "build", f"{done}{rev} : {removed} pièces sorties du stock")
        msg = f"{done} : stock mis à jour ({removed} pièces)."
    if below:
        msg += f" {_plural(len(below), 'composant')} sous le minimum, à recommander."
    return msg
