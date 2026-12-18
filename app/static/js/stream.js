/* Widgets OBS : relit les données toutes les data-refresh secondes et redessine le cadre.
   Le cadre reste caché tant qu'il n'y a rien à montrer (pas d'assemblage, pas de commande récente…). */

const root = document.querySelector("[data-sw]");
const name = root.dataset.sw;
const demo = root.hasAttribute("data-demo");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const nb = (n) => Number(n || 0).toLocaleString("fr-FR");
const dec = (n, d = 1) => Number(n || 0).toLocaleString("fr-FR", { maximumFractionDigits: d });
const plural = (n, w) => `${nb(n)} ${w}${n > 1 ? "s" : ""}`;
const dur = (s) => { s = Math.max(0, Math.round(s || 0)); const h = Math.floor(s / 3600), m = Math.floor((s % 3600) / 60);
  return h ? `${h} h ${String(m).padStart(2, "0")}` : `${m} min`; };
const clock = (s) => { s = Math.max(0, Math.round(s || 0));
  return [Math.floor(s / 3600), Math.floor((s % 3600) / 60), s % 60].map((v, i) => (i ? String(v).padStart(2, "0") : v)).join(":"); };
const brand = (t, cls = "") => `<span class="sw-brand ${cls}"><i></i> ${t}</span>`;
const bar = (pct) => `<div class="sw-bar"><i style="width:${Math.max(0, Math.min(100, pct))}%"></i></div>`;
const NOTIF_MS = 12000;

function show(html) {
  root.classList.remove("is-leaving");
  if (root.dataset.html !== html) { root.innerHTML = html; root.dataset.html = html; }
  root.hidden = false;
}
function hide() {
  if (root.hidden || root.classList.contains("is-leaving")) return;
  root.classList.add("is-leaving");
  setTimeout(() => { if (root.classList.contains("is-leaving")) { root.hidden = true; root.classList.remove("is-leaving"); root.dataset.html = ""; } }, 400);
}

/* ── Plan de la carte : géométrie lue une fois, état redessiné à chaque tour ── */
let board = null, boardUrl = null;
function demoBoard() {
  const fps = [];
  const put = (ref, x, y, w, h) => fps.push({ ref, bbox: [x, y, x + w, y + h] });
  for (let i = 0; i < 10; i++) put(`R${i + 1}`, 6 + i * 6, 6, 3, 1.6);
  for (let i = 0; i < 8; i++) put(`C${i + 1}`, 6 + i * 7, 40, 3, 1.6);
  ["U3", "U4", "U5", "U6"].forEach((r, i) => put(r, 8 + i * 15, 18, 9, 7));
  put("U1", 60, 30, 8, 6); put("J1", 2, 22, 3, 10);
  return { bounds: [0, 0, 72, 46], outline: ["M0 0H72V46H0Z"], tracks: { F: [], B: [] }, footprints: fps };
}
async function loadBoard(url) {
  if (board && boardUrl === url) return board;
  boardUrl = url;
  try { const j = await (await fetch(url, { cache: "no-store" })).json(); board = j.ok ? j.board : null; } catch (_) { board = null; }
  return board;
}
function planSvg(b, d) {
  const [x0, y0, x1, y1] = b.bounds, w = x1 - x0, h = y1 - y0, m = Math.max(w, h) * 0.03;
  const now = new Set(d.now), done = new Set(d.done);
  const flip = d.side === "B" ? `transform="translate(${x0 + x1} 0) scale(-1 1)"` : "";
  const tracks = (b.tracks?.[d.side] || []).map(([a, c, e, f]) => `M${a} ${c}L${e} ${f}`).join("");
  const sw = Math.max(w, h) / 400;
  const fp = b.footprints.map((f) => {
    const [a, c, e, g] = f.bbox;
    const cls = now.has(f.ref) ? "is-now" : done.has(f.ref) ? "is-done" : "";
    return `<rect class="sw-fp ${cls}" x="${a}" y="${c}" width="${e - a}" height="${g - c}" rx="${Math.min(e - a, g - c) * 0.15}" stroke-width="${sw * 1.4}"/>`;
  }).join("");
  const labels = b.footprints.filter((f) => now.has(f.ref)).map((f) => {
    const [a, c, e] = f.bbox;
    return `<text class="sw-fp-lbl" x="${(a + e) / 2}" y="${c - m * 0.5}" font-size="${Math.max(w, h) / 26}" text-anchor="middle" ${d.side === "B" ? `transform="translate(${(a + e)} 0) scale(-1 1)"` : ""}>${esc(f.ref)}</text>`;
  }).join("");
  return `<svg class="sw-plan" viewBox="${x0 - m} ${y0 - m * 3} ${w + 2 * m} ${h + m * 4}" preserveAspectRatio="xMidYMid meet">
    <g ${flip}>${b.outline.map((p) => `<path class="sw-edge" d="${p}" stroke-width="${sw * 2}"/>`).join("")}
    ${tracks ? `<path class="sw-track" d="${tracks}" stroke-width="${sw}"/>` : ""}${fp}${labels}</g></svg>`;
}


/* ── Multimètre : chiffres en 7 segments (boîte 59 × 90), segments éteints à peine visibles ── */
const SEG = {
  a: "M9 2 L43 2 L37 8 L15 8 Z", b: "M44 4 L44 42 L39 44 L38 10 Z", c: "M44 48 L44 86 L38 80 L39 46 Z",
  d: "M9 88 L43 88 L37 82 L15 82 Z", e: "M6 48 L12 46 L12 80 L6 86 Z", f: "M6 4 L12 10 L12 44 L6 42 Z",
  g: "M9 45 L15 41.5 L37 41.5 L42 45 L37 48.5 L15 48.5 Z",
};
const SEG_ON = { 0: "abcdef", 1: "bc", 2: "abdeg", 3: "abcdg", 4: "bcfg", 5: "acdfg", 6: "acdefg", 7: "abc", 8: "abcdefg", 9: "abcdfg",
  "-": "g", O: "abcdef", L: "def", " ": "" };
function segDigits(txt, neg, h = 76) {
  const cells = [];
  for (const ch of txt) { if (ch === "." && cells.length) cells[cells.length - 1].dp = true; else cells.push({ ch, dp: false }); }
  while (cells.length < 4) cells.unshift({ ch: " ", dp: false });          // 4 chiffres : la largeur ne bouge pas
  const w = (h * 59) / 90;
  const sign = `<svg width="${w * 0.55}" height="${h}" viewBox="0 0 32 90"><path class="sw-seg ${neg ? "on" : ""}" d="M4 45 L9 41.5 L26 41.5 L30 45 L26 48.5 L9 48.5 Z"/></svg>`;
  return `<div class="sw-digits">${sign}${cells.map(({ ch, dp }) => {
    const on = SEG_ON[ch] ?? "";
    return `<svg width="${w}" height="${h}" viewBox="0 0 59 90"><g transform="skewX(-6) translate(6 0)">${
      Object.entries(SEG).map(([k, d]) => `<path class="sw-seg ${on.includes(k) ? "on" : ""}" d="${d}"/>`).join("")
    }</g><circle class="sw-seg ${dp ? "on" : ""}" cx="53" cy="85" r="4.2"/></svg>`;
  }).join("")}</div>`;
}
const DMM_FLAGS = ["AUTO", "AC", "DC", "HOLD", "REL", "MAX", "MIN"];
const ago = (s) => (s < 60 ? `${s} s` : dur(s));

const views = {
  soudure(d) {
    const c = d.current, picking = d.phase === "pick";
    const done = picking ? d.picked : d.soldered;
    return `<div class="sw-head">${brand(picking ? "Préparation du kit" : "En cours de soudure")}
        <span class="sw-step">ligne ${d.pos} / ${d.total}${d.boards > 1 ? ` · ${d.boards} cartes` : ""}</span></div>
      <div class="sw-main"><div class="sw-img">${c.image ? `<img src="${esc(c.image)}" alt="">` : '<div class="sw-chip"></div>'}</div>
        <div style="min-width:0"><h3 class="sw-title">${esc(c.name)}</h3>
          <div class="sw-sub">${c.lcsc ? `<span class="sw-lcsc">${esc(c.lcsc)}</span>` : ""}${esc([c.package, c.tht ? "traversant" : "", `face ${c.side}`, plural(c.qty, "pièce")].filter(Boolean).join(" · "))}</div></div></div>
      <div class="sw-refs ${c.done ? "is-done" : ""}">${c.refs.map((r) => `<span>${esc(r)}</span>`).join("")}</div>
      <div class="sw-prog">${bar(d.total ? (done / d.total) * 100 : 0)}${done} / ${d.total}</div>
      ${d.next ? `<div class="sw-next">Ensuite : <b>${esc(d.next.name)}</b> · ${esc(d.next.refs.join(" "))}</div>` : ""}`;
  },
  async plan(d) {
    const b = d.demo ? demoBoard() : await loadBoard(d.board_url);
    if (!b) return null;
    return `<div class="sw-head">${brand("Sur la carte")}<span class="sw-step">${d.side === "B" ? "face dessous" : "face dessus"}</span></div>
      ${planSvg(b, d)}<div class="sw-plan-cap"><b>${esc(d.now.join(" "))}</b> · ${esc(d.name)}</div>`;
  },
  suivantes(d) {
    if (!d.items.length) return null;
    return `<div class="sw-head">${brand("Ensuite")}<span class="sw-step">encore ${plural(d.left, "ligne")}</span></div>
      <div class="sw-list">${d.items.map((x, i) => `<div class="sw-li"><span class="sw-li__n">${i + 1}</span>
        <span class="sw-li__txt"><b>${esc(x.name)}</b><span>${esc([x.package, x.refs.join(" ")].filter(Boolean).join(" · "))}</span></span>
        <span class="sw-li__q">×${nb(x.qty)}</span></div>`).join("")}</div>`;
  },
  face(d) {
    const bottom = d.side === "B";
    return `<div class="sw-face ${bottom ? "is-bottom" : ""}"><div class="sw-face__ic"><svg viewBox="0 0 48 32"><rect x="3" y="${bottom ? 17 : 9}" width="42" height="6" rx="2" class="sw-face__pcb"/>
        <rect x="16" y="${bottom ? 23 : 1}" width="16" height="8" rx="1.5" class="sw-face__part"/></svg></div>
      <div>${brand("Face de la carte")}<div class="sw-face__t">${bottom ? "Dessous" : "Dessus"}</div><div class="sw-sub">${d.tht ? "traversant" : "CMS"}</div></div></div>`;
  },
  pieces(d) {
    return `<div class="sw-head">${brand("Pièces posées")}${d.boards > 1 ? `<span class="sw-step">${d.boards} cartes</span>` : ""}</div>
      <div class="sw-big"><b>${nb(d.done)}</b><span>/ ${nb(d.total)}</span></div>${bar(d.total ? (d.done / d.total) * 100 : 0)}`;
  },
  chrono(d) {
    return `<div class="sw-head">${brand("Session de soudure")}<span class="sw-step">${d.done} / ${d.total} lignes</span></div>
      <div class="sw-big sw-mono"><b data-clock="${d.seconds}">${clock(d.seconds)}</b></div>
      <div class="sw-sub">${d.rate ? `${dec(d.rate)} lignes / h · reste environ <b>${dur(d.eta)}</b>` : "estimation après les premières lignes"}</div>`;
  },
  fiche(d) {
    return `<div class="sw-head">${brand("La pièce")}${d.lcsc ? `<span class="sw-lcsc">${esc(d.lcsc)}</span>` : ""}</div>
      <div class="sw-main"><div class="sw-img sw-img--sm">${d.image ? `<img src="${esc(d.image)}" alt="">` : '<div class="sw-chip"></div>'}</div>
        <div style="min-width:0"><div class="sw-title sw-title--sm">${esc(d.mpn || d.name)}</div>
          <div class="sw-sub">${esc([d.maker, d.package].filter(Boolean).join(" · "))}${d.price ? ` · <span class="sw-nw"><b>${esc(d.price)}</b> / pièce</span>` : ""}</div></div></div>
      ${d.attrs.length ? `<dl class="sw-attrs">${d.attrs.map(([k, v]) => `<dt>${esc(k)}</dt><dd>${esc(v)}</dd>`).join("")}</dl>` : ""}`;
  },
  tiroir(d) {
    const code = (i) => `${d.prefix ? d.prefix + "-" : ""}${d.tray}${i}`;
    return `<div class="sw-head">${brand("Tiroir à ouvrir")}<span class="sw-step">${plural(d.left, "case")} à vider</span></div>
      <div class="sw-tray-t"><b>${esc(d.storage)} › ${esc(d.tray_name || "Plateau " + d.tray)}</b></div>
      <div class="sw-tray" style="--cols:${d.cols}">${d.cells.map((c) => `<span class="sw-cell is-${c.st || "empty"}" style="grid-column: span ${c.w}; grid-row: span ${c.h}" title="${esc(code(c.idx))}">${c.st === "todo" ? c.idx : ""}</span>`).join("")}</div>
      <div class="sw-next">Prochaine pièce : <b>${esc(d.next)}</b></div>`;
  },
  multimetre(d) {
    const flags = `<div class="sw-flags">${DMM_FLAGS.map((f) => `<span class="${d.flags.includes(f) ? (f === "HOLD" ? "warn" : "on") : ""}">${f}</span>`).join("")}</div>`;
    const sub = d.ol ? "hors calibre" : d.verdict ? "" : d.acdc;
    const ticks = Array.from({ length: 61 }, (_, i) => `<i class="${!d.ol && i / 60 <= d.frac && d.frac > 0 ? "on" : ""} ${i % 10 ? "" : "tick"}"></i>`).join("");
    const r = parseFloat(d.range) || 0;
    const scale = r ? `<div class="sw-scale">${[0, 1, 2, 3, 4, 5, 6].map((n) => `<span>${dec((n * r) / 6, 2)}</span>`).join("")}</div>` : "";
    const showBar = !["diode", "beep", "°C", "°F", "hFE"].includes(d.kind);
    const stats = d.verdict
      ? `<div class="sw-dmm__stats"><span>${d.ol ? "✕" : "✓"} <b>${esc(d.verdict)}</b></span>${d.flags.includes("HOLD") ? "<span>valeur figée (HOLD)</span>" : ""}</div>`
      : d.min ? `<div class="sw-dmm__stats"><span>min <b>${esc(d.min)}</b></span><span>max <b>${esc(d.max)}</b></span><span>depuis <b>${ago(d.since)}</b></span></div>` : "";
    return `<div class="sw-dmm" style="--c:${esc(d.color)}">
      <div class="sw-head">${brand("Multimètre")}<span class="sw-step">${esc(d.mode)}${d.range ? ` · calibre ${esc(d.range)}` : ""}</span></div>
      ${flags}
      <div class="sw-lcd">${segDigits(d.txt, d.neg)}<div class="sw-unit"><b>${esc(d.prefix + d.unit)}</b>${sub ? `<span>${esc(sub)}</span>` : ""}</div></div>
      ${showBar ? `<div class="sw-dbar">${ticks}</div>${scale}` : ""}
      ${stats}</div>`;
  },
  projet(d) {
    const tone = { validated: "ok", failed: "bad" }[d.status_key] || "";
    return `${d.cover ? `<img class="sw-cover" src="${esc(d.cover)}" alt="">` : '<div class="sw-cover"></div>'}
      <div style="min-width:0">${brand("Projet du jour")}
        <div class="sw-pname">${esc(d.name)} <span class="sw-pill ${tone ? `sw-pill--${tone}` : ""}">${esc(d.status)}</span></div>
        <div class="sw-meta">${d.revision ? `<span>rév. <b>${esc(d.revision)}</b></span>` : ""}<span><b>${nb(d.parts)}</b> composants</span>${d.cost ? `<span><b>${esc(d.cost)}</b> / carte</span>` : ""}</div></div>`;
  },
  presentation(d) {
    const tone = { validated: "ok", failed: "bad" }[d.status_key] || "";
    return `<div class="sw-pres">${d.cover ? `<img class="sw-pres__img" src="${esc(d.cover)}" alt="">` : '<div class="sw-pres__img sw-cover"></div>'}
      <div class="sw-pres__txt">${brand("Le projet")}
        <div class="sw-pname">${esc(d.name)}${d.revision ? ` <span class="sw-rev">rév. ${esc(d.revision)}</span>` : ""}</div>
        <span class="sw-pill ${tone ? `sw-pill--${tone}` : ""}">${esc(d.status)}</span>
        ${d.description ? `<p class="sw-desc">${esc(d.description)}</p>` : ""}</div></div>
      <div class="sw-kpis"><span><b>${nb(d.parts)}</b>composants</span><span><b>${nb(d.lines)}</b>références</span>${d.cost ? `<span><b>${esc(d.cost)}</b>par carte</span>` : ""}</div>
      ${d.repo ? `<div class="sw-repo sw-mono">⌁ ${esc(d.repo)}</div>` : ""}`;
  },
  objectif(d) {
    const got = d.done + d.partial;
    return `<div class="sw-head">${brand("Objectif du stream")}<span class="sw-step">${esc(d.name)}</span></div>
      <div class="sw-big"><b>${nb(d.done)}</b><span>/ ${plural(d.goal, "carte")}</span>${d.current ? `<em>+ ${d.current > 1 ? `${d.current} en cours` : "une en cours"} (${d.pct} %)</em>` : ""}</div>
      ${bar((got / d.goal) * 100)}`;
  },
  bilan(d) {
    return `<div class="sw-head">${brand("Assemblage terminé", "sw-brand--ok")}<span class="sw-step">${esc(d.name)}</span></div>
      <div class="sw-kpis sw-kpis--4"><span><b>${nb(d.boards)}</b>${d.boards > 1 ? "cartes" : "carte"}</span><span><b>${nb(d.pieces)}</b>pièces posées</span>
        <span><b>${d.seconds ? dur(d.seconds) : "—"}</b>de soudure</span>${d.cost ? `<span><b>${esc(d.cost)}</b>par carte</span>` : ""}</div>`;
  },
  commande(d) {
    const main = d.top ? `+${nb(d.top.qty)} × ${d.top.name}` : `${nb(d.pieces)} pièces`;
    return `<div class="sw-ic">📦</div>
      <div class="sw-notif">${brand(`Commande ${esc(d.vendor)} reçue`)}
        <b>${esc(main)}</b><span>${plural(d.lines, "référence")} · ${nb(d.pieces)} pièces en stock</span></div>
      <div class="sw-timer"><i style="animation-duration:${NOTIF_MS}ms"></i></div>`;
  },
  copilote(d) {
    const s = d.summary;
    const row = (color, label, value) => `<div class="sw-row"><i class="sw-dot" style="background:${color}"></i> ${label} <b>${esc(value)}</b></div>`;
    return `${brand("Copilote KiCad")}
      ${row("var(--green)", "Prêt dans ton stock", s.ready)}${row("var(--amber)", "À commander", s.order)}
      ${row("var(--red)", "À associer", s.assoc)}${row("var(--t3)", `Coût pour ${d.boards} carte${d.boards > 1 ? "s" : ""}`, s.total)}`;
  },
};

const DEMO_COPILOT = { status: "ok", boards: 5, summary: { ready: 118, order: 19, assoc: 5, total: "42,60 €" } };
let lastNotif = null;

async function tick() {
  let d;
  try {
    if (name === "copilote") {
      const url = root.dataset.copilotUrl;
      d = demo ? DEMO_COPILOT : url ? await (await fetch(url, { cache: "no-store" })).json() : null;
      if (!d || d.status !== "ok") return hide();
    } else {
      d = await (await fetch(root.dataset.url, { cache: "no-store" })).json();
      if (!d.active) return hide();
    }
  } catch (_) { return; }            // StockElec injoignable : on garde l'affichage tel quel
  if (name === "commande" && !demo) {
    if (d.key === lastNotif) return;
    lastNotif = d.key;
    setTimeout(hide, NOTIF_MS);
  }
  const html = await views[name](d);
  if (html) show(html); else hide();
}

/* Le chrono avance chaque seconde entre deux lectures. */
setInterval(() => {
  const el = root.querySelector("[data-clock]");
  if (!el) return;
  el.dataset.clock = +el.dataset.clock + 1;
  el.textContent = clock(+el.dataset.clock);
}, 1000);

tick();
setInterval(tick, (parseFloat(root.dataset.refresh) || 5) * 1000);
