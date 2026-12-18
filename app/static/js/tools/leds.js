/* Fiche LEDs adressables : budget de courant d'une bande de WS2812B. */
import { inputs, out, fmt, dec, live } from "./common.js";

const IDLE = 0.6e-3;        // A par LED éteinte (datasheet WS2812B)
const MARGIN = 1.2;

const stripCurrent = (n, iLed, ratio) => n * iLed * ratio + n * IDLE;

export function init(root) {
  const calc = () => {
    const v = inputs(root);
    const ok = v.n > 0 && v.imax > 0;
    const max = ok ? stripCurrent(v.n, v.imax, 1) : NaN;
    const lum = v.lum >= 0 && v.lum <= 100 ? v.lum / 100 : NaN;
    const typ = ok && isFinite(lum) ? stripCurrent(v.n, v.imax, lum) : NaN;
    out(root, "max", ok ? fmt(max, "A") : "—", ok ? `${dec(max * 5, 3)} W sous 5 V` : "renseigne le nombre de LEDs et leur courant", ok ? "" : "err");
    out(root, "typ", isFinite(typ) ? fmt(typ, "A") : "—", isFinite(typ) ? `à ${dec(lum * 100)} % de luminosité moyenne` : "luminosité entre 0 et 100 %");
    out(root, "psu", ok ? `5 V · ${fmt(max * MARGIN, "A", 2)}` : "—", ok ? `${dec(max * MARGIN * 5, 3)} W, 20 % de marge` : "",
      ok && max > 2 ? "warn" : "");
    if (ok && max > 2) root.querySelector('[data-res="psu"] [data-hint]').innerHTML += " · trop pour l'USB : alimentation dédiée";
  };
  live(root, calc);
}
