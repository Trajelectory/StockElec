/* Champs intelligents : ce qu'on lit d'un coup d'œil sur une petite étiquette,
   tiré des descriptions LCSC (souvent longues) et du MPN.

   valueShort(c) « 10 kΩ », « 100 nF », « 4,7 µH », « 16 MHz » ; sinon le nom court
   specs(c)      « ±1 % · 125 mW », « 50 V · X7R · ±10 % »
   shortName(c)  « LM358 », « ESP32-S3 », « AMS1117-3.3 »
   bands(c)      couleurs des anneaux d'une résistance (4 ou 5 anneaux), null sinon

   Tout est heuristique : si rien n'est reconnu, on renvoie "" et l'étiquette
   peut prévoir un repli (bloc masqué si vide, ou autre champ). */

const SI = { p: 1e-12, n: 1e-9, u: 1e-6, "µ": 1e-6, "μ": 1e-6, m: 1e-3, "": 1, k: 1e3, K: 1e3, M: 1e6, G: 1e9 };
const num = (s) => parseFloat(String(s).replace(",", "."));
const fr = (v) => String(Math.round(v * 1000) / 1000).replace(".", ",");

function kind(c) {
  const cat = String(c.category || "").toLowerCase();
  const d = String(c.description || "");
  if (/résist|resistor|resistance/.test(cat) || /^\s*(res|resistor)\b/i.test(d)) return "R";
  if (/condens|capacit/.test(cat) || /^\s*(cap|capacitor)\b/i.test(d)) return "C";
  if (/induct|self|bobine/.test(cat) || /^\s*(ind|inductor)\b/i.test(d)) return "L";
  if (/quartz|crystal|oscill|cristal/.test(cat)) return "X";
  if (/ferrite/.test(cat) || /ferrite/i.test(d)) return "FB";
  if (/Ω|ohm/i.test(d)) return "R";
  if (/\d\s*[pnuµμm]F\b/.test(d)) return "C";
  return "";
}

// Unité SI lisible : 4700 Ω → « 4,7 kΩ »
function human(v, unit) {
  const steps = [["G", 1e9], ["M", 1e6], ["k", 1e3], ["", 1], ["m", 1e-3], ["µ", 1e-6], ["n", 1e-9], ["p", 1e-12]];
  if (!v) return "0 " + unit;
  for (const [p, f] of steps) if (Math.abs(v) >= f * 0.9999) return `${fr(v / f)} ${p}${unit}`;
  return `${fr(v / 1e-12)} p${unit}`;
}

function resistance(d) {
  let m = d.match(/(\d+(?:[.,]\d+)?)\s*([kKMGmµμu]?)\s*(?:Ω|ohms?\b)/i);
  if (m) return num(m[1]) * (SI[m[2]] ?? 1);
  m = d.match(/\b(\d+)([RKM])(\d+)\b/);                  // 4K7, 4R7, 1M5
  if (m) return num(`${m[1]}.${m[3]}`) * ({ R: 1, K: 1e3, M: 1e6 })[m[2]];
  m = d.match(/\b(\d+(?:[.,]\d+)?)\s*([kKM])\b/);       // « 10K »
  if (m) return num(m[1]) * SI[m[2]];
  return null;
}
function unitValue(d, unit) {
  const re = new RegExp(`(\\d+(?:[.,]\\d+)?)\\s*([pnuµμmkMG]?)${unit}(?![a-z])`);
  const m = d.match(re);
  return m ? num(m[1]) * (SI[m[2]] ?? 1) : null;
}

export function valueShort(c) {
  const d = String(c?.description || "");
  const k = kind(c || {});
  if (k === "R" || k === "FB") { const v = resistance(d); if (v != null) return human(v, "Ω"); }
  if (k === "C") { const v = unitValue(d, "F"); if (v != null) return human(v, "F"); }
  if (k === "L") { const v = unitValue(d, "H"); if (v != null) return human(v, "H"); }
  if (k === "X") { const v = unitValue(d, "Hz"); if (v != null) return human(v, "Hz"); }
  return shortName(c);
}

export function specs(c) {
  const d = String(c?.description || "");
  const out = [];
  const tol = d.match(/±\s*(\d+(?:[.,]\d+)?)\s*%/);
  const volt = d.match(/(\d+(?:[.,]\d+)?)\s*(k?V)\b(?!\w)/);
  const pow = d.match(/(\d+(?:[.,]\d+)?)\s*(mW|W)\b/);
  const cur = d.match(/(\d+(?:[.,]\d+)?)\s*(mA|A)\b/);
  const diel = d.match(/\b(X7R|X5R|X6S|X7S|C0G|NP0|Y5V|Z5U)\b/i);
  const k = kind(c || {});
  if (k === "C") { if (volt) out.push(`${volt[1].replace(".", ",")} ${volt[2]}`); if (diel) out.push(diel[1].toUpperCase()); if (tol) out.push(`±${tol[1]} %`); }
  else if (k === "R") { if (tol) out.push(`±${tol[1]} %`); if (pow) out.push(`${pow[1].replace(".", ",")} ${pow[2]}`); }
  else {
    if (cur) out.push(`${cur[1].replace(".", ",")} ${cur[2]}`);
    if (volt) out.push(`${volt[1].replace(".", ",")} ${volt[2]}`);
    if (!out.length && tol) out.push(`±${tol[1]} %`);
  }
  return out.join(" · ");
}

export function shortName(c) {
  const mpn = String(c?.manufacture_part_number || "").trim();
  if (mpn) {
    // Modules en tirets : ESP32-S3-WROOM-1-N16R8 → ESP32-S3
    const parts = mpn.split("-");
    if (parts.length >= 3 && /^[A-Z]+\d/i.test(parts[0])) return parts.slice(0, 2).join("-");
    // Régulateurs : AMS1117-3.3 garde sa tension
    if (/^[A-Z]+\d+-\d/.test(mpn)) return mpn.split(/[^\w.-]/)[0];
    // CI : lettres + chiffres, sans le suffixe boîtier/emballage (LM358DR2G → LM358, NE555P → NE555)
    // (lettres, chiffres, puis groupes « lettre + chiffres » : TPS7A0533PDBVR → TPS7A0533, STM32F103C8T6 entier)
    const m = mpn.match(/^([A-Z]{1,7}\d+(?:[A-Z]\d+)*)/i);
    if (m && m[1].length >= 4) return m[1];
    return mpn.length <= 14 ? mpn : mpn.slice(0, 14);
  }
  // Pas de MPN : les 3 premiers mots de la description
  return String(c?.description || "").split(/[\s,]+/).filter(Boolean).slice(0, 3).join(" ");
}

const BAND = ["#111111", "#8b4513", "#e02424", "#f97316", "#facc15", "#16a34a", "#2563eb", "#7c3aed", "#9ca3af", "#ffffff"];
const MULT = { "-2": "#c0c0c0", "-1": "#d4a017" };
const TOL = { 1: "#8b4513", 2: "#e02424", 0.5: "#16a34a", 0.25: "#2563eb", 0.1: "#7c3aed", 5: "#d4a017", 10: "#c0c0c0" };

/* Anneaux d'une résistance : 4 anneaux (2 chiffres) à ±5 % et plus, sinon 5 anneaux (3 chiffres). */
export function bands(c) {
  if (kind(c || {}) !== "R") return null;
  const d = String(c.description || "");
  const v = resistance(d);
  if (v == null || v <= 0) return null;
  const tolM = d.match(/±\s*(\d+(?:[.,]\d+)?)\s*%/);
  const tol = tolM ? num(tolM[1]) : 5;
  const digits = tol >= 5 ? 2 : 3;
  let e = Math.floor(Math.log10(v)) - (digits - 1);
  let sig = Math.round(v / 10 ** e);
  if (sig >= 10 ** digits) { sig /= 10; e += 1; }
  const ds = String(sig).padStart(digits, "0").split("").map(Number);
  const mult = e >= 0 ? BAND[e] : MULT[String(e)];
  if (!mult) return null;
  return [...ds.map((x) => BAND[x]), mult, TOL[tol] || "#d4a017"];
}
