/* État de l'assemblage et sa sauvegarde.

   L'état vit ici, les écrans ne font que le lire et appeler les actions.
   Chaque action enregistre tout de suite (avec nouvel essai si le réseau
   flanche) et garde un historique pour « annuler ». */

import { postJson } from "./util.js";

const NO_REF = "•";                  // ligne sans désignateur : une seule « référence » fictive
const UNDO_MAX = 80;
const PAUSE_S = 600;                 // même règle que le serveur : au-delà, c'était une pause

export function createStore(root, data) {
  const lines = data.lines;
  const byId = Object.fromEntries(lines.map((l) => [l.id, l]));
  const order = [...lines].sort((a, b) => a.order - b.order);
  const sess = data.sess;
  const prog = sess.progress;

  /* ───────── État ───────── */
  const toSets = (done) => Object.fromEntries(Object.entries(done).map(([line, boards]) =>
    [line, Object.fromEntries(Object.entries(boards).map(([b, refs]) => [b, new Set(refs)]))]));
  const st = {
    boards: sess.boards,
    phase: sess.phase || "pick",
    picked: new Set(sess.picked),
    done: toSets(prog.done),          // {ligne: {carte: Set(réfs)}}
    missing: new Set(prog.missing),
    lost: { ...prog.lost },
    notes: [...prog.notes],
    checks: prog.checks,
    mode: prog.mode,
    cursor: { line: byId[prog.cursor.line] ? prog.cursor.line : null, board: prog.cursor.board || 1, ref: prog.cursor.ref || "" },
    paused: prog.paused,
    deducted: prog.deducted || {},
    note: sess.note || "",
    tally: {},                        // corrections du décompte (non enregistrées)
  };

  /* ───────── Lecture ───────── */
  const refsOf = (l) => (l.refs.length ? l.refs : [NO_REF]);
  const boardsList = () => Array.from({ length: st.boards }, (_, i) => i + 1);
  const doneSet = (l, b) => st.done[l.id]?.[b] || new Set();
  const isDone = (l, b, ref) => doneSet(l, b).has(ref);
  const lineDoneOn = (l, b) => refsOf(l).every((r) => isDone(l, b, r));
  const lineDone = (l) => boardsList().every((b) => lineDoneOn(l, b));
  const perRef = (l) => l.per / refsOf(l).length;
  const solderedPieces = (l) => Math.round(boardsList().reduce((s, b) => s + doneSet(l, b).size, 0) * perRef(l));
  const need = (l) => l.per * st.boards;
  const pickQty = (l) => need(l) + (l.margin || 0);
  const short = (l) => l.component_id && l.stock < need(l);

  function totals() {
    const live = order.filter((l) => !st.missing.has(l.id));
    const pieces = order.reduce((s, l) => s + need(l), 0);
    const missingPieces = order.filter((l) => st.missing.has(l.id)).reduce((s, l) => s + need(l) - solderedPieces(l), 0);
    return {
      lines: order.length, linesDone: live.filter(lineDone).length, missingLines: st.missing.size,
      pieces, piecesDone: order.reduce((s, l) => s + solderedPieces(l), 0), missingPieces,
      lost: Object.values(st.lost).reduce((s, n) => s + n, 0),
    };
  }

  /** Suite des gestes de soudure, selon la méthode choisie (lignes « pas là » exclues). */
  function steps() {
    const out = [];
    const live = order.filter((l) => !st.missing.has(l.id));
    if (st.mode === "board") {
      for (const b of boardsList()) for (const l of live) for (const ref of refsOf(l)) out.push({ line: l.id, board: b, ref });
    } else {
      for (const l of live) for (const b of boardsList()) for (const ref of refsOf(l)) out.push({ line: l.id, board: b, ref });
    }
    return out;
  }
  const sameStep = (a, b) => a.line === b.line && a.board === b.board && a.ref === b.ref;
  const stepDone = (s) => isDone(byId[s.line], s.board, s.ref);

  /** Premier geste à faire à partir de `from` (compris), en revenant au début si besoin. */
  function nextUndone(from = null) {
    const all = steps();
    const i = from ? Math.max(0, all.findIndex((s) => sameStep(s, from))) : 0;
    return [...all.slice(i), ...all.slice(0, i)].find((s) => !stepDone(s)) || null;
  }

  /* ───────── Sauvegarde ───────── */
  const listeners = { change: [], status: [] };
  const emit = (name, arg) => listeners[name].forEach((fn) => fn(arg));
  let saveTimer = null, retryTimer = null, dirty = false, failing = false;

  const payload = () => ({
    boards: st.boards, phase: st.phase, picked: [...st.picked],
    soldered: order.filter(lineDone).map((l) => l.id), current: st.cursor.line ?? "", note: st.note,
    progress: {
      done: Object.fromEntries(Object.entries(st.done).map(([line, boards]) =>
        [line, Object.fromEntries(Object.entries(boards).filter(([, s]) => s.size).map(([b, s]) => [b, [...s]]))])),
      missing: [...st.missing], lost: st.lost, notes: st.notes, checks: st.checks,
      mode: st.mode, cursor: st.cursor, paused: st.paused,
    },
  });

  async function flush() {
    clearTimeout(saveTimer);
    clearTimeout(retryTimer);
    if (!dirty) return;
    dirty = false;
    try {
      await postJson(root.dataset.stateUrl, payload());
      if (failing) { failing = false; emit("status", "ok"); }
    } catch (_) {
      dirty = true;
      failing = true;
      emit("status", "error");
      retryTimer = setTimeout(flush, 3000);
    }
  }
  function save() {
    dirty = true;
    tick();
    clearTimeout(saveTimer);
    saveTimer = setTimeout(flush, 250);
  }
  // Onglet fermé avant la fin du délai : on envoie quand même
  window.addEventListener("pagehide", () => {
    if (!dirty) return;
    try { navigator.sendBeacon(root.dataset.stateUrl, new Blob([JSON.stringify(payload())], { type: "application/json" })); } catch (_) { /* rien */ }
  });

  /* ───────── Chrono (même calcul que le serveur) ───────── */
  const timer = { base: sess.active_seconds || 0, last: sess.updated_at ? new Date(sess.updated_at).getTime() : null };
  function tick() {
    const now = Date.now();
    if (timer.last && !st.paused) {
      const gap = (now - timer.last) / 1000;
      if (gap > 0 && gap <= PAUSE_S) timer.base += gap;
    }
    timer.last = now;
  }
  function elapsed() {
    if (st.paused || !timer.last) return timer.base;
    const gap = (Date.now() - timer.last) / 1000;
    return timer.base + (gap <= PAUSE_S ? gap : 0);
  }

  /* ───────── Annuler ───────── */
  const undoStack = [];
  const snapshot = () => JSON.stringify({ done: payload().progress.done, missing: [...st.missing], lost: st.lost, notes: st.notes, cursor: st.cursor });
  function remember() {
    undoStack.push(snapshot());
    if (undoStack.length > UNDO_MAX) undoStack.shift();
  }
  function undo() {
    const s = undoStack.pop();
    if (!s) return false;
    const o = JSON.parse(s);
    st.done = toSets(o.done);
    st.missing = new Set(o.missing);
    st.lost = o.lost;
    st.notes = o.notes;
    st.cursor = o.cursor;
    commit();
    return true;
  }

  function commit() {
    save();
    emit("change");
  }

  /* ───────── Actions ───────── */
  const actions = {
    setPhase(phase) {
      st.phase = phase;
      if (phase === "solder" && (st.cursor.line == null || stepDone(st.cursor))) st.cursor = nextUndone() || st.cursor;
      commit();
    },
    setBoards(n) {
      st.boards = Math.max(1, Math.min(999, n));
      st.cursor.board = Math.min(st.cursor.board, st.boards);
      st.tally = {};
      commit();
    },
    togglePicked(id) { st.picked.has(id) ? st.picked.delete(id) : st.picked.add(id); commit(); },
    pickAll(ids) { ids.forEach((id) => st.picked.add(id)); commit(); },

    /** Espace : la référence en cours est soudée, on passe au geste suivant. */
    solderCurrent() {
      const c = st.cursor;
      if (c.line == null || !byId[c.line]) return;
      remember();
      setDone(byId[c.line], c.board, c.ref, true);
      st.cursor = nextUndone(c) || c;
      commit();
    },
    /** Clic sur une référence : soudée / pas soudée, sur la carte en cours. */
    toggleRef(lineId, ref) {
      const l = byId[lineId];
      remember();
      const b = st.cursor.board;
      setDone(l, b, ref, !isDone(l, b, ref));
      if (isDone(l, b, ref)) st.cursor = nextUndone({ line: lineId, board: b, ref }) || st.cursor;
      else st.cursor = { line: lineId, board: b, ref };
      commit();
    },
    /** Aller sur une ligne (liste, carte, flèches) : son premier geste à faire. */
    selectLine(lineId, board = null) {
      const l = byId[lineId];
      if (!l) return;
      const b = board || st.cursor.board || 1;
      const first = steps().find((s) => s.line === lineId && (st.mode === "piece" || s.board === b) && !stepDone(s));
      st.cursor = first || { line: lineId, board: b, ref: refsOf(l)[0] };
      commit();
    },
    stepLine(dir) {
      const i = order.findIndex((l) => l.id === st.cursor.line);
      const next = order[Math.max(0, Math.min(order.length - 1, i + dir))];
      if (next) actions.selectLine(next.id);
    },
    setBoardCursor(b) {
      st.cursor = { ...st.cursor, board: b };
      const l = byId[st.cursor.line];
      if (l) st.cursor.ref = refsOf(l).find((r) => !isDone(l, b, r)) || refsOf(l)[0];
      commit();
    },
    setMode(mode) { st.mode = mode; st.cursor = nextUndone(st.cursor.line != null ? st.cursor : null) || st.cursor; commit(); },
    /** M : la ligne n'est pas là (pièce manquante), elle part dans « à finir ». */
    toggleMissing(lineId) {
      remember();
      if (st.missing.has(lineId)) st.missing.delete(lineId);
      else {
        st.missing.add(lineId);
        if (st.cursor.line === lineId) st.cursor = nextUndone(st.cursor) || st.cursor;
      }
      commit();
    },
    addLost(lineId, delta = 1) {
      remember();
      const n = Math.max(0, (st.lost[lineId] || 0) + delta);
      if (n) st.lost[lineId] = n; else delete st.lost[lineId];
      commit();
    },
    addNote(ref, board, text) {
      remember();
      st.notes.push({ ref, board, text, at: new Date().toISOString().slice(0, 16) });
      commit();
    },
    removeNote(i) { remember(); st.notes.splice(i, 1); commit(); },
    setCheck(board, section, key, value) {
      const c = (st.checks[board] ||= { short: {}, volt: {}, pol: [], fine: [] });
      if (section === "pol" || section === "fine") {
        const set = new Set(c[section]);
        value ? set.add(key) : set.delete(key);
        c[section] = [...set];
      } else if (value) c[section][key] = value;
      else delete c[section][key];
      save();
      emit("change");
    },
    setPaused(p) { tick(); st.paused = p; commit(); },
    setNote(text) { st.note = text; save(); },
    setTally(lineId, q) { st.tally[lineId] = q; emit("change"); },
    undo,
  };
  function setDone(l, b, ref, value) {
    const boards = (st.done[l.id] ||= {});
    const set = (boards[b] ||= new Set());
    value ? set.add(ref) : set.delete(ref);
  }

  return {
    st, lines, byId, order, data,
    refsOf, boardsList, isDone, lineDoneOn, lineDone, solderedPieces, need, pickQty, short, totals, nextUndone,
    elapsed, actions, flush,
    on: (name, fn) => listeners[name].push(fn),
  };
}
