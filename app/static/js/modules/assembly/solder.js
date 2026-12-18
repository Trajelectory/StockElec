/* Étape 2 · Souder : une référence à la fois, carte par carte ou pièce par pièce. */

import { esc, plural, postJson } from "./util.js";

export function createSolder(ctx) {
  const { root, store, board, $ } = ctx;
  const { st, byId, order } = store;
  const stages = Object.fromEntries(store.data.stages);
  const history = store.data.history;

  const current = () => byId[st.cursor.line];
  const notesFor = (l) => [
    ...st.notes.map((n, i) => ({ ...n, i, mine: true })).filter((n) => !n.ref || l.refs.includes(n.ref)),
    ...history.filter((n) => n.ref && l.refs.includes(n.ref)),
  ];

  /* ───────── Ordre de soudure ───────── */
  function dots(l) {
    if (st.boards > 8) return "";
    return `<span class="asm-dots">${store.boardsList().map((b) => {
      const n = [...store.refsOf(l)].filter((r) => store.isDone(l, b, r)).length;
      const cls = n === store.refsOf(l).length ? "y" : n ? "h" : st.missing.has(l.id) ? "m" : "";
      return `<i class="${cls}" title="Carte ${b}"></i>`;
    }).join("")}</span>`;
  }
  function paintList() {
    $("[data-order-hint]").textContent = st.boards > 1 ? `par étapes · ${plural(st.boards, "carte")}` : "par étapes, petits d'abord";
    let stage = null;
    const html = [];
    order.forEach((l) => {
      if (l.stage !== stage) {
        stage = l.stage;
        const rows = order.filter((x) => x.stage === stage);
        html.push(`<div class="asm-stage asm-stage--${stage}"><span class="asm-lbl">${esc(stages[stage])}</span>
          <span class="asm-muted">${rows.filter(store.lineDone).length}/${rows.length}</span></div>`);
      }
      const done = store.lineDone(l), on = st.cursor.line === l.id, miss = st.missing.has(l.id);
      const tags = [l.side === "B" ? `<span class="asm-tag">dessous</span>` : "",
        l.polarized ? `<span class="asm-tag asm-tag--warn" title="${esc(l.orient.title)}">⚠ sens</span>` : "",
        l.fine ? `<span class="asm-tag" title="Pas fin : à inspecter à la loupe">pas fin</span>` : "",
        st.lost[l.id] ? `<span class="asm-tag asm-tag--warn">−${st.lost[l.id]}</span>` : "",
        miss ? `<span class="asm-tag asm-tag--warn">pas là</span>` : ""].join("");
      html.push(`<button type="button" class="asm-srow ${on ? "is-on" : ""} ${done ? "is-done" : ""} ${miss ? "is-miss" : ""}" data-sel="${l.id}">
        <span class="asm-srow__tick">${done ? "✓" : on ? "▸" : l.order + 1}</span>
        <span class="asm-srow__name"><span>${esc(l.name)}</span><span class="mono">${esc(l.refs.join(" "))}</span></span>
        <span class="asm-srow__tags">${tags}${dots(l)}</span></button>`);
    });
    const list = $("[data-solder-list]");
    list.innerHTML = html.join("");
    list.querySelector(".asm-srow.is-on")?.scrollIntoView({ block: "nearest" });
  }

  /* ───────── Pièce en cours ───────── */
  function paintCurrent() {
    const l = current();
    const box = $("[data-current]");
    const t = store.totals();
    if (!l) { box.innerHTML = `<span class="asm-muted">Choisis une ligne dans la liste.</span>`; return; }
    const b = st.cursor.board;
    const allDone = t.linesDone + t.missingLines >= t.lines;
    const miss = st.missing.has(l.id);
    const pkgNote = store.data.pkg_notes[l.pkg_key];
    const chips = store.refsOf(l).map((r) => {
      const cls = store.isDone(l, b, r) ? "is-done" : r === st.cursor.ref ? "is-now" : "";
      return `<button type="button" class="asm-chip ${cls}" data-ref="${esc(r)}">${esc(r)}</button>`;
    }).join("");
    const boardsSeg = st.boards > 1 ? `<span class="asm-seg asm-seg--sm">${store.boardsList().map((x) =>
      `<button type="button" data-board-pick="${x}" class="${x === b ? "is-on" : ""} ${store.lineDoneOn(l, x) ? "is-done" : ""}">Carte ${x}</button>`).join("")}</span>` : "";
    const notes = notesFor(l);
    box.innerHTML = `
      <div class="asm-current__top">
        <div><span class="asm-lbl asm-lbl--accent">Pièce en cours · ligne ${l.order + 1} / ${order.length}${st.boards > 1 ? ` · carte ${b} / ${st.boards}` : ""}${miss ? " · pas là" : ""}</span>
          <span class="asm-current__name"><b>${esc(l.name)}</b><span class="mono asm-muted">${esc(l.pkg_key || l.package)}</span></span></div>
        <div class="asm-current__where">${l.loc ? `<span class="asm-loc">${esc(l.loc)}</span>` : `<span class="asm-muted">${l.component_id ? "pas rangé" : "hors stock"}</span>`}
          <span class="asm-muted">${st.picked.has(l.id) ? "sortie au kit ✓" : "pas cochée au kit"} · ${plural(store.need(l), "pièce")}</span></div>
      </div>
      <div class="asm-chips">${chips}${boardsSeg}</div>
      ${store.data.board.has && !l.on_board ? `<span class="asm-warn">Aucune de ces références n'est sur la carte : vérifie la nomenclature.</span>` : ""}
      <div class="asm-current__info">
        <button type="button" class="asm-info ${pkgNote ? "" : "asm-info--empty"}" data-pkg-note title="Ta note pour ce boîtier, commune à tous tes projets">
          <span class="asm-info__ico">🌡</span><span>${pkgNote ? `<b>${esc(l.pkg_key)}</b> · ${esc(pkgNote)}` : `Ajoute ta note pour <b>${esc(l.pkg_key || "ce boîtier")}</b> (température, panne, technique)`}</span></button>
        <div class="asm-info ${l.polarized ? "asm-info--warn" : ""}"><span class="asm-info__ico">${l.polarized ? "⚠" : "↔"}</span>
          <span><b>${esc(l.orient.title)}</b><br>${esc(l.orient.tip)}${l.fine ? " · <b>Pas fin</b> : inspecte à la loupe." : ""}${l.epad ? " · <b>Pastille centrale</b> : air chaud ou plaque." : ""}</span></div>
      </div>
      ${notes.length ? `<div class="asm-current__notes">${notes.slice(0, 3).map((n) => `<span><b>${n.mine ? "Ta note" : `${esc(n.date)}${n.rev ? ` · rév. ${esc(n.rev)}` : ""}`}</b>${n.ref ? ` · ${esc(n.ref)}` : ""}${n.board ? ` · carte ${n.board}` : ""} : ${esc(n.text)}</span>`).join("")}</div>` : ""}
      <div class="asm-acts">
        ${allDone ? `<button type="button" class="asm-act asm-act--go" data-goto="check">Tout est soudé : contrôler →</button>`
          : `<button type="button" class="asm-act asm-act--go" data-act="solder">✓ Soudée <kbd>Espace</kbd></button>`}
        <button type="button" class="asm-act ${miss ? "is-on" : ""}" data-act="missing">${miss ? "Remettre" : "Pas là"} <kbd>M</kbd></button>
        <button type="button" class="asm-act" data-act="lost">+1 perdue${st.lost[l.id] ? ` (${st.lost[l.id]})` : ""} <kbd>P</kbd></button>
        <button type="button" class="asm-act" data-act="note">✎ Note <kbd>N</kbd></button>
      </div>`;
  }

  /* ───────── Colonne de droite ───────── */
  function paintBoards() {
    const box = $("[data-boards-card]");
    const t = store.totals();
    const rows = store.boardsList().slice(0, 12).map((b) => {
      const total = order.reduce((s, l) => s + store.refsOf(l).length, 0);
      const done = order.reduce((s, l) => s + store.refsOf(l).filter((r) => store.isDone(l, b, r)).length, 0);
      const pct = total ? Math.round((done / total) * 100) : 0;
      return `<button type="button" class="asm-brow ${b === st.cursor.board ? "is-on" : ""}" data-board-pick="${b}">
        <span class="mono">Carte ${b}</span><span class="asm-bar"><i style="width:${pct}%"></i></span><span class="mono asm-muted">${pct} %</span></button>`;
    }).join("");
    box.innerHTML = `<span class="asm-card__line"><b>${st.boards > 1 ? "Cartes" : "Carte"}</b>
        <span class="asm-muted">${t.piecesDone} / ${t.pieces} pièces${t.lost ? ` · ${t.lost} perdue${t.lost > 1 ? "s" : ""}` : ""}</span></span>
      ${rows}
      ${st.boards > 1 ? `<span class="asm-seg asm-seg--sm" title="Ordre des gestes">
        <button type="button" data-mode="piece" class="${st.mode === "piece" ? "is-on" : ""}">Pièce par pièce</button>
        <button type="button" data-mode="board" class="${st.mode === "board" ? "is-on" : ""}">Carte par carte</button></span>
        <span class="asm-muted">${st.mode === "piece" ? "Une ligne sur toutes les cartes, puis la suivante." : "Une carte entière, puis la suivante."}</span>` : ""}`;
  }

  function paintHistory() {
    const box = $("[data-history]");
    const past = history.slice(0, 4);
    box.hidden = !past.length && !st.notes.length;
    if (box.hidden) return;
    box.innerHTML = `<b>Notes</b>`
      + st.notes.map((n, i) => `<span class="asm-note"><span><b>${esc(n.ref || "Général")}</b>${n.board ? ` · carte ${n.board}` : ""} : ${esc(n.text)}</span>
          <button type="button" class="asm-x" data-note-del="${i}" title="Supprimer">×</button></span>`).join("")
      + (past.length ? `<span class="asm-lbl">Les fois précédentes</span>` + past.map((n) => `<span class="asm-note asm-note--old">
          <span><b>${esc(n.date)}${n.rev ? ` · rév. ${esc(n.rev)}` : ""}</b>${n.ref ? ` · ${esc(n.ref)}` : ""} : ${esc(n.text)}</span></span>`).join("")
        + `<span class="asm-muted">Elles reviennent aussi sur la pièce concernée.</span>` : "");
  }

  function paintNext() {
    const l = current();
    const i = l ? order.indexOf(l) : -1;
    const next = [...order.slice(i + 1), ...order.slice(0, Math.max(0, i))]
      .filter((x) => !store.lineDone(x) && !st.missing.has(x.id)).slice(0, 3);
    $("[data-next]").innerHTML = `<b>Ensuite</b>` + (next.map((x) => `<button type="button" class="asm-nextrow" data-sel="${x.id}">
        <span class="asm-tag ${x.polarized ? "asm-tag--warn" : ""}">${x.polarized ? "⚠" : x.order + 1}</span>
        <span><b>${esc(x.name)}</b> <span class="mono asm-muted">${esc(x.refs.slice(0, 6).join(" "))}</span>
        <span class="asm-muted">${esc(x.polarized ? x.orient.tip : x.pkg_key)}</span></span></button>`).join("")
      || `<span class="asm-muted">Plus rien après cette ligne.</span>`);
  }

  /* ───────── Notes ───────── */
  const dlg = $("[data-note-dialog]");
  const text = $("[data-note-text]");
  let noteMode = null;
  function openNote(mode) {
    const l = current();
    if (!l) return;
    noteMode = mode;
    if (mode === "pkg") {
      $("[data-note-title]").textContent = `Ta note pour ${l.pkg_key || "ce boîtier"}`;
      $("[data-note-context]").textContent = "Commune à tous tes projets : température, panne, technique… Vide = supprimer.";
      text.value = store.data.pkg_notes[l.pkg_key] || "";
    } else {
      const ref = st.cursor.ref && st.cursor.ref !== "•" ? st.cursor.ref : "";
      $("[data-note-title]").textContent = `Note${ref ? ` sur ${ref}` : ""}${st.boards > 1 ? ` · carte ${st.cursor.board}` : ""}`;
      $("[data-note-context]").textContent = "Elle ira dans le carnet du projet et reviendra au prochain assemblage.";
      text.value = "";
    }
    dlg.showModal();
    text.focus();
  }
  $("[data-note-cancel]").addEventListener("click", () => dlg.close());
  dlg.addEventListener("close", async () => {
    if (dlg.returnValue !== "ok") return;
    dlg.returnValue = "";
    const l = current();
    const value = text.value.trim();
    if (noteMode === "pkg") {
      try {
        const j = await postJson(root.dataset.settingsUrl, { pkg_note: { key: l.pkg_key, text: value } });
        store.data.pkg_notes = j.pkg_notes;
        paintCurrent();
      } catch (_) { ctx.toast("Note non enregistrée (StockElec ne répond pas)."); }
    } else if (value) {
      const ref = st.cursor.ref && st.cursor.ref !== "•" ? st.cursor.ref : "";
      store.actions.addNote(ref, st.boards > 1 ? st.cursor.board : null, value);
    }
  });

  /* ───────── Gestes ───────── */
  const act = {
    solder: () => store.actions.solderCurrent(),
    missing: () => current() && store.actions.toggleMissing(current().id),
    lost: () => { const l = current(); if (l) { store.actions.addLost(l.id); ctx.toast(`${l.name} : une pièce perdue, elle sera décomptée.`); } },
    note: () => openNote("note"),
  };
  root.addEventListener("click", (e) => {
    if (st.phase !== "solder") return;
    const t = e.target;
    const a = t.closest("[data-act]");
    if (a) { act[a.dataset.act](); return; }
    const chip = t.closest("[data-ref]");
    if (chip && current()) { store.actions.toggleRef(current().id, chip.dataset.ref); return; }
    const sel = t.closest("[data-sel]");
    if (sel) { store.actions.selectLine(Number(sel.dataset.sel)); return; }
    const bp = t.closest("[data-board-pick]");
    if (bp) { store.actions.setBoardCursor(Number(bp.dataset.boardPick)); return; }
    const mode = t.closest("[data-mode]");
    if (mode) { store.actions.setMode(mode.dataset.mode); return; }
    const del = t.closest("[data-note-del]");
    if (del) { store.actions.removeNote(Number(del.dataset.noteDel)); return; }
    if (t.closest("[data-pkg-note]")) openNote("pkg");
  });

  document.addEventListener("keydown", (e) => {
    if (st.phase !== "solder" || dlg.open || e.target.closest("input, textarea, select, dialog") || e.ctrlKey || e.metaKey || e.altKey) return;
    const keys = {
      " ": act.solder, Enter: act.solder,
      Backspace: () => { if (!store.actions.undo()) ctx.toast("Rien à annuler."); },
      ArrowRight: () => store.actions.stepLine(1), ArrowDown: () => store.actions.stepLine(1),
      ArrowLeft: () => store.actions.stepLine(-1), ArrowUp: () => store.actions.stepLine(-1),
      m: act.missing, p: act.lost, n: act.note,
      f: board.flip, l: board.toggleLoupe,
    };
    const fn = keys[e.key.length === 1 ? e.key.toLowerCase() : e.key];
    if (!fn) return;
    e.preventDefault();
    fn();
  });

  function paint() {
    paintList();
    paintCurrent();
    paintBoards();
    paintHistory();
    paintNext();
    board.paint();
  }
  return { paint };
}
