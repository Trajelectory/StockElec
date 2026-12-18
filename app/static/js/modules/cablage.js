/* Fiche de câblage d'un meuble lumineux. Hook : [data-cablage].
   Dessine la vue d'ensemble et une vue de dessus par tiroir à partir des données du serveur (mêmes numéros
   que ceux envoyés aux LED), enregistre les réglages et lance le mode vérification. */

const NS = "http://www.w3.org/2000/svg";
const COL = { pow: "#c2410c", front: "#7c3aed", data: "#2563c9", ltr: "#2563c9", rtl: "#0f8a7e", ink: "#1b1f27", ink2: "#5b6472", line: "#e3e6ea", plate: "#9099a6", first: "#d4232a", last: "#16a34a", warn: "#b45309" };

function el(parent, tag, attrs, text) {
  const e = document.createElementNS(NS, tag);
  for (const k in attrs) e.setAttribute(k, attrs[k]);
  if (text != null) e.textContent = text;
  parent.appendChild(e);
  return e;
}

function markers(svg, id) {
  const defs = el(svg, "defs", {});
  for (const [name, color] of [["d", COL.data], ["f", COL.front]]) {
    const m = el(defs, "marker", { id: `${id}-${name}`, viewBox: "0 0 10 10", refX: 8, refY: 5, markerWidth: 6, markerHeight: 6, orient: "auto" });
    el(m, "path", { d: "M0,0 L10,5 L0,10 z", fill: color });
  }
}

/* ── Vue d'ensemble : controller, sorties 5 V, lignes de données, tiroirs ── */
function drawOverview(svg, c) {
  const n = c.trays.length, W = 640, top = 24, dh = Math.max(34, Math.min(78, 380 / Math.max(1, n))), gap = 8;
  const H = top + n * (dh + gap) + 20;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("font-family", "Segoe UI, Arial, sans-serif");
  markers(svg, "ov");
  const mx = 300, mw = 320, cy = Math.max(110, H / 2);
  el(svg, "rect", { x: mx - 8, y: top - 10, width: mw + 16, height: n * (dh + gap) + 12, rx: 4, fill: "none", stroke: COL.ink, "stroke-width": 2 });
  // controller
  el(svg, "rect", { x: 10, y: cy - 60, width: 130, height: 120, rx: 6, fill: "#f4f6f8", stroke: COL.ink, "stroke-width": 1.5 });
  el(svg, "text", { x: 75, y: cy - 34, "text-anchor": "middle", "font-weight": 700, "font-size": 13, fill: COL.ink }, "Controller");
  el(svg, "text", { x: 75, y: cy - 16, "text-anchor": "middle", "font-size": 11, fill: COL.ink2 }, c.ip || "ESP32 sans IP");
  el(svg, "rect", { x: 100, y: cy - 6, width: 40, height: 56, fill: "#fff", stroke: COL.ink });
  el(svg, "text", { x: 120, y: cy + 26, "text-anchor": "middle", "font-size": 11, "font-weight": 700, fill: COL.ink }, "J3");
  const nout = c.reglages.sorties;
  const outY = (s) => cy - 2 + (s - 1) * (40 / Math.max(1, nout - 1 || 1));
  const labels = [];
  c.trays.forEach((t, k) => {
    const y = top + k * (dh + gap);
    el(svg, "rect", { x: mx, y, width: mw, height: dh, rx: 3, fill: "#f4f6f8", stroke: COL.ink });
    if (c.nf) {
      el(svg, "rect", { x: mx + mw / 2 - 50, y: y + 5, width: 100, height: 15, rx: 2, fill: "#fff", stroke: COL.front });
      el(svg, "text", { x: mx + mw / 2, y: y + 16, "text-anchor": "middle", "font-size": 10, fill: COL.front }, `façade ${t.front_txt}`);
    }
    el(svg, "text", { x: mx + 12, y: y + dh / 2 + 10, "font-size": 15, "font-weight": 700, fill: COL.ink }, t.label);
    el(svg, "text", { x: mx + 12 + 9 * t.label.length + 14, y: y + dh / 2 + 10, "font-size": 12, fill: COL.ink2 }, `cases ${t.first}–${t.last}`);
    // 5 V : de la broche de sa sortie au bord gauche du tiroir
    const ty = y + dh / 2 + 4, oy = outY(t.sortie);
    el(svg, "path", { d: `M140,${oy} C${210 + t.sortie * 6},${oy} ${230},${ty} ${mx},${ty}`, fill: "none", stroke: COL.pow, "stroke-width": 2.4 });
    const shared = c.sorties.find((s) => s.num === t.sortie)?.partage;
    labels.push([ty - 5, `OUT${t.sortie}${shared ? " (partagée ⚠)" : ""}`, shared ? COL.warn : COL.pow]);
    // données des cases : retour par l'arrière vers le tiroir suivant
    if (k < n - 1) el(svg, "path", { d: `M${mx + mw - 6},${y + dh - 8} C${mx + mw + 26},${y + dh - 2} ${mx + mw + 26},${y + dh + gap + 14} ${mx + mw - 6},${y + dh + gap + 20}`, fill: "none", stroke: COL.data, "stroke-width": 1.6, "marker-end": "url(#ov-d)" });
  });
  const y0 = top + 12;
  if (c.nf) {
    el(svg, "path", { d: `M140,${cy + 44} C200,${cy + 44} 220,${top + 4} ${mx + mw / 2 - 52},${top + 12}`, fill: "none", stroke: COL.front, "stroke-width": 2, "marker-end": "url(#ov-f)" });
    labels.push([top + 2, "DATA1 façades", COL.front]);
  }
  el(svg, "path", { d: `M140,${cy + 48} C230,${cy + 48} 240,${y0 + dh / 2} ${mx},${y0 + dh / 2 - 4}`, fill: "none", stroke: COL.data, "stroke-width": 2, "marker-end": "url(#ov-d)" });
  labels.push([y0 + dh / 2 - 10, "DATA2 cases", COL.data]);
  // étiquettes alignées à droite contre le meuble, sans chevauchement
  labels.sort((a, b) => a[0] - b[0]);
  let last = -99;
  for (const [y, txt, color] of labels) {
    const yy = Math.max(y, last + 13);
    last = yy;
    el(svg, "text", { x: mx - 12, y: yy, "text-anchor": "end", "font-size": 11, "font-weight": 700, fill: color }, txt);
  }
}

/* ── Vue de dessus d'un tiroir : grille, plaques, barrettes, retours de rangée ── */
function drawTray(svg, t, c) {
  const W = 1080, maxH = 560, ox = 64, oy = 26;
  const cw = Math.min((W - 2 * ox) / t.cols, (maxH - 70) / t.rows, 60);
  const ch = Math.min(cw * 1.04, (maxH - 70) / t.rows);
  const gw = t.cols * cw, gh = t.rows * ch, H = oy + gh + 50;
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("font-family", "Segoe UI, Arial, sans-serif");
  markers(svg, `t${t.id}`);
  const gx = ox + (W - 2 * ox - gw) / 2;
  el(svg, "rect", { x: gx - 6, y: oy - 6, width: gw + 12, height: gh + 12, rx: 4, fill: "#fafbfc", stroke: COL.ink, "stroke-width": 2 });
  el(svg, "text", { x: gx + gw / 2, y: oy - 11, "text-anchor": "middle", "font-size": 11, fill: COL.ink2 }, "FOND DU TIROIR");
  for (let r = 0; r < t.rows; r++)
    for (let col = 0; col < t.cols; col++)
      el(svg, "rect", { x: gx + col * cw + 2, y: oy + r * ch + 2, width: cw - 4, height: ch - 4, rx: 4, fill: "none", stroke: COL.line });
  const P = c.reglages.plaque;
  for (let col = P; col < t.cols; col += P) el(svg, "line", { x1: gx + col * cw, y1: oy - 6, x2: gx + col * cw, y2: oy + gh + 6, stroke: COL.plate, "stroke-dasharray": "6 4" });
  for (let r = P; r < t.rows; r += P) el(svg, "line", { x1: gx - 6, y1: oy + r * ch, x2: gx + gw + 6, y2: oy + r * ch, stroke: COL.plate, "stroke-dasharray": "6 4" });

  for (const b of t.bars) {
    const x = gx + b.c0 * cw + 5, y = oy + b.row * ch + ch * 0.22, w = b.w * cw - 10, h = ch * 0.56;
    const color = b.ltr ? COL.ltr : COL.rtl;
    el(svg, "rect", { x, y, width: w, height: h, rx: 4, fill: b.court ? "#fff" : (b.ltr ? "#eaf1fd" : "#e6f6f4"), stroke: b.court ? COL.warn : color, "stroke-width": 1.6, "stroke-dasharray": b.court ? "5 3" : "none" });
    const r = Math.max(2.5, Math.min(4.5, h / 6));
    const fx = b.ltr ? x + r + 5 : x + w - r - 5, lx = b.ltr ? x + w - r - 5 : x + r + 5;
    el(svg, "circle", { cx: fx, cy: y + h / 2, r, fill: COL.first });
    if (b.w > 1) el(svg, "circle", { cx: lx, cy: y + h / 2, r, fill: COL.last });
    const full = `B${b.n}  ${b.ltr ? "→" : "←"}  ${b.first}–${b.last}`;
    const fs = Math.max(8, Math.min(12.5, h * 0.55));
    const txt = full.length * fs * 0.55 < w - 4 * r - 12 ? full : (`B${b.n}`.length * fs * 0.6 < w - 4 * r - 8 ? `B${b.n}` : "");
    if (txt) el(svg, "text", { x: x + w / 2, y: y + h / 2 + fs * 0.36, "text-anchor": "middle", "font-size": fs, "font-weight": 700, fill: b.court ? COL.warn : color }, txt);
    const tip = el(svg, "title", {});
    tip.textContent = `Barrette B${b.n} : LED ${b.first} à ${b.last}${b.court ? ` (courte : ${b.w} LED)` : ""}, ${b.ltr ? "DIN à gauche" : "retournée, DIN à droite"}`;
  }
  // retours de rangée : du côté où finit chaque rangée
  for (let r = 0; r < t.rows - 1; r++) {
    const ends = t.bars.filter((b) => b.row === r);
    const right = ends[ends.length - 1].ltr;
    const y1 = oy + r * ch + ch / 2, y2 = y1 + ch;
    const xe = right ? gx + gw - 5 : gx + 5, bulge = right ? 34 : -34;
    el(svg, "path", { d: `M${xe},${y1} C${xe + bulge},${y1} ${xe + bulge},${y2} ${xe},${y2}`, fill: "none", stroke: COL.ink, "stroke-width": 1.5 });
  }
  // arrivée et départ des données
  const inLeft = t.entree !== "droite", yin = oy + ch / 2;
  const xin = inLeft ? gx - 6 : gx + gw + 6;
  el(svg, "path", { d: inLeft ? `M${xin - 46},${yin} L${xin},${yin}` : `M${xin + 46},${yin} L${xin},${yin}`, stroke: COL.data, "stroke-width": 3, "marker-end": `url(#t${t.id}-d)` });
  el(svg, "text", { x: inLeft ? xin - 46 : xin + 46, y: yin - 8, "text-anchor": inLeft ? "start" : "end", "font-size": 11, "font-weight": 700, fill: COL.data }, "IN");
  const outLeft = t.fin === "gauche", yout = oy + (t.rows - 1) * ch + ch / 2;
  const xo = outLeft ? gx - 6 : gx + gw + 6;
  el(svg, "path", { d: outLeft ? `M${xo},${yout} L${xo - 46},${yout}` : `M${xo},${yout} L${xo + 46},${yout}`, stroke: COL.data, "stroke-width": 3, "marker-end": `url(#t${t.id}-d)` });
  const next = c.trays[t.num];         // num commence à 1 : c.trays[num] est le tiroir suivant
  el(svg, "text", { x: outLeft ? xo - 46 : xo + 46, y: yout + 20, "text-anchor": outLeft ? "start" : "end", "font-size": 11, "font-weight": 700, fill: COL.data },
    next ? `retour → ${next.label}` : "fin de chaîne");
  if (c.nf) {
    el(svg, "rect", { x: gx + gw / 2 - 150, y: oy + gh + 14, width: 300, height: 22, rx: 3, fill: "#f5f0ff", stroke: COL.front });
    el(svg, "text", { x: gx + gw / 2, y: oy + gh + 29, "text-anchor": "middle", "font-size": 12, "font-weight": 600, fill: COL.front }, `FAÇADE · LED ${t.front_txt}`);
  } else {
    el(svg, "text", { x: gx + gw / 2, y: oy + gh + 28, "text-anchor": "middle", "font-size": 11, fill: COL.ink2 }, "FAÇADE");
  }
}

const post = (url, body) => fetch(url, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body || {}) })
  .then((r) => r.json()).catch(() => ({ ok: false, msg: "StockElec ne répond pas." }));

export function initCablage() {
  const root = document.querySelector("[data-cablage]");
  if (!root) return;
  let c;
  try { c = JSON.parse(root.querySelector("[data-cab-data]").textContent); } catch (_) { return; }
  const ov = root.querySelector("[data-cab-ov]");
  if (ov) drawOverview(ov, c);
  root.querySelectorAll("[data-cab-tray]").forEach((svg) => drawTray(svg, c.trays[+svg.dataset.cabTray], c));

  const msg = root.querySelector("[data-cab-msg]");
  const save = async (body) => {
    const j = await post(root.dataset.url, body);
    if (j.ok) window.location.reload();
    else msg.textContent = "Enregistrement impossible.";
  };
  let timer = null;
  root.querySelector("[data-cab-opts]")?.addEventListener("input", (e) => {
    if (!e.target.name || e.target.value === "") return;
    clearTimeout(timer);
    timer = setTimeout(() => save({ [e.target.name]: e.target.value }), 700);
  });
  root.querySelector("[data-cab-opts]")?.addEventListener("submit", (e) => e.preventDefault());
  root.querySelectorAll("[data-cab-sortie]").forEach((sel) => sel.addEventListener("change", () => save({ tiroirs: { [sel.dataset.cabSortie]: sel.value } })));
  root.querySelectorAll("[data-cab-verif]").forEach((b) => b.addEventListener("click", async () => {
    const j = await post(root.dataset.verifUrl, b.dataset.cabVerif ? { tray_id: +b.dataset.cabVerif } : {});
    msg.textContent = j.msg || (j.ok ? "" : "Impossible.");
  }));
  root.querySelector("[data-cab-off]")?.addEventListener("click", async () => { await post(root.dataset.offUrl); msg.textContent = "Éteint."; });
}
