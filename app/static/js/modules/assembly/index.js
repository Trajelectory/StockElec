/* Assemblage guidé : point d'entrée. Hook : [data-asm].

   Modules :
     store.js  état + sauvegarde + annuler     board.js  carte, broche 1, loupe
     pick.js   1 · Kit                         solder.js 2 · Souder
     check.js  3 · Contrôler                   close.js  4 · Clore
   Ici : l'en-tête (cartes, étapes, avancement, chrono), l'écran gardé allumé,
   le mode établi, et le rendu de l'étape affichée. */

import { createBoard } from "./board.js";
import { createCheck } from "./check.js";
import { createClose } from "./close.js";
import { createPick } from "./pick.js";
import { createSolder } from "./solder.js";
import { createStore } from "./store.js";
import { clock, duration, local } from "./util.js";

const PHASES = ["pick", "solder", "check", "done"];
const BENCH_KEY = "asm-bench";

export function initAssembly() {
  const root = document.querySelector("[data-asm]");
  if (!root) return;
  const $ = (s, el = root) => el.querySelector(s);
  const $$ = (s, el = root) => [...el.querySelectorAll(s)];
  if (location.search) history.replaceState(null, "", location.pathname);

  const store = createStore(root, JSON.parse($("[data-asm-data]").textContent));
  const { st } = store;
  const ctx = { root, store, $, $$, toast };
  ctx.board = createBoard(ctx);
  ctx.check = createCheck(ctx);
  const screens = { pick: createPick(ctx), solder: createSolder(ctx), check: ctx.check, done: createClose(ctx) };

  /* ───────── En-tête ───────── */
  function paintHead() {
    $("[data-boards]").textContent = st.boards;
    $("[data-boards-lbl]").textContent = st.boards > 1 ? "cartes" : "carte";
    const idx = PHASES.indexOf(st.phase);
    $$(".asm-steps [data-goto]").forEach((b, i) => {
      b.classList.toggle("is-on", i === idx);
      b.classList.toggle("is-done", i < idx);
      b.querySelector("i").textContent = i < idx ? "✓" : String(i + 1);
    });
    const t = store.totals();
    let txt, pct, miss = 0;
    if (st.phase === "pick") {
      txt = `${st.picked.size} / ${t.lines} lignes sorties`;
      pct = t.lines ? st.picked.size / t.lines : 0;
    } else {
      txt = `${t.linesDone} / ${t.lines} lignes · ${t.piecesDone} / ${t.pieces} pièces${t.missingLines ? ` · <span class="asm-warn-txt">${t.missingLines} pas là</span>` : ""}`;
      pct = t.pieces ? t.piecesDone / t.pieces : 0;
      miss = t.pieces ? t.missingPieces / t.pieces : 0;
    }
    $("[data-progress-txt]").innerHTML = txt;
    $("[data-progress-bar]").style.width = `${Math.round(pct * 100)}%`;
    $("[data-progress-miss]").style.width = `${Math.round(miss * 100)}%`;
  }
  $$("[data-boards-step]").forEach((b) => b.addEventListener("click", () => store.actions.setBoards(st.boards + Number(b.dataset.boardsStep))));
  root.addEventListener("click", (e) => {
    const g = e.target.closest("[data-goto]");
    if (g) goto(g.dataset.goto);
  });

  /* ───────── Chrono ───────── */
  function paintTimer() {
    const secs = store.elapsed();
    $("[data-timer-time]").textContent = clock(secs);
    $("[data-timer]").classList.toggle("is-paused", st.paused);
    $("[data-timer-pause]").textContent = st.paused ? "▶" : "❚❚";
    const t = store.totals();
    const left = t.pieces - t.piecesDone - t.missingPieces;
    $("[data-timer-eta]").textContent = st.paused ? "en pause"
      : st.phase === "solder" && t.piecesDone >= 3 && left > 0 ? `· ~${duration((secs / t.piecesDone) * left)} restantes` : "";
  }
  $("[data-timer-pause]").addEventListener("click", () => store.actions.setPaused(!st.paused));
  setInterval(paintTimer, 1000);

  /* ───────── Écran gardé allumé pendant la soudure et les contrôles ───────── */
  const wake = { lock: null, pill: $("[data-wake]") };
  async function keepAwake() {
    const want = (st.phase === "solder" || st.phase === "check") && !document.hidden;
    wake.pill.hidden = !(st.phase === "solder" || st.phase === "check");
    if (!("wakeLock" in navigator)) {
      wake.pill.className = "asm-pill asm-pill--off";
      wake.pill.textContent = "veille normale";
      wake.pill.title = "Le navigateur ne peut garder l'écran allumé que sur localhost ou en https.";
      return;
    }
    if (want && !wake.lock) {
      try {
        wake.lock = await navigator.wakeLock.request("screen");
        wake.lock.addEventListener("release", () => { wake.lock = null; paintWake(); });
      } catch (_) { wake.lock = null; }
    } else if (!want && wake.lock) {
      await wake.lock.release().catch(() => {});
      wake.lock = null;
    }
    paintWake();
  }
  function paintWake() {
    wake.pill.className = `asm-pill ${wake.lock ? "asm-pill--ok" : "asm-pill--off"}`;
    wake.pill.textContent = wake.lock ? "☀ écran allumé" : "veille normale";
    wake.pill.title = wake.lock ? "L'écran ne se met pas en veille pendant la soudure." : "Le navigateur a refusé de garder l'écran allumé.";
  }
  document.addEventListener("visibilitychange", keepAwake);

  /* ───────── Mode établi, plein écran ───────── */
  function setBench(on) {
    root.classList.toggle("asm--bench", on);
    $("[data-bench]").classList.toggle("is-on", on);
    local.set(BENCH_KEY, on ? "1" : "");
  }
  setBench(local.get(BENCH_KEY) === "1");
  $("[data-bench]").addEventListener("click", () => setBench(!root.classList.contains("asm--bench")));
  document.addEventListener("keydown", (e) => {
    if ((e.key === "e" || e.key === "E") && !e.target.closest("input, textarea, select, dialog") && !e.ctrlKey && !e.metaKey && !e.altKey) {
      setBench(!root.classList.contains("asm--bench"));
    }
  });
  $("[data-fullscreen]").addEventListener("click", () => {
    if (document.fullscreenElement) document.exitFullscreen();
    else root.requestFullscreen?.();
  });

  /* ───────── Sauvegarde : prévenir si elle échoue ───────── */
  store.on("status", (s) => {
    const el = $("[data-save]");
    el.hidden = s === "ok";
    el.textContent = "⚠ pas enregistré, nouvel essai…";
    if (s === "ok") toast("Enregistré.");
  });

  /* ───────── Message bref ───────── */
  let toastEl = null, toastTimer = null;
  function toast(text) {
    toastEl ||= Object.assign(document.createElement("div"), { className: "asm-toast" });
    if (!toastEl.isConnected) root.appendChild(toastEl);
    toastEl.textContent = text;
    toastEl.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { toastEl.hidden = true; }, 2600);
  }

  /* ───────── Étapes et rendu ───────── */
  function goto(phase) {
    if (!PHASES.includes(phase)) return;
    $$("[data-phase]").forEach((s) => { s.hidden = s.dataset.phase !== phase; });
    if (phase === "solder") ctx.board.load();
    store.actions.setPhase(phase);
    window.scrollTo({ top: 0 });
    keepAwake();
  }
  function render() {
    paintHead();
    paintTimer();
    screens.pick.paintLeds();
    screens[st.phase].paint();
  }
  store.on("change", render);
  goto(st.phase);
}
