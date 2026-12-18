"""Lecture du multimètre PeakTech (puce Fortune FS9922) par son câble USB → port COM.

Le câble (Silicon Labs CP210x) envoie 2 à 3 trames par seconde : 14 octets à 2400 bauds
8N1, terminés par CR LF. DTR à 1 / RTS à 0 : certains câbles optiques s'alimentent par DTR.

Le port n'est ouvert qu'à la demande : chaque lecture du widget (ou de la page Réglages)
« touche » le lecteur, qui démarre si besoin et relâche le port 30 s après la dernière
demande. Le logiciel PeakTech reste donc utilisable quand aucun widget n'est affiché.

pyserial est optionnel : sans lui, le reste de StockElec fonctionne et le widget l'indique.
"""
import threading
import time

try:
    import serial
    from serial.tools import list_ports
except ImportError:          # pragma: no cover — dépend de l'installation
    serial = None

CP210X = (0x10C4, 0xEA60)
BAUD = 2400
RELEASE_S = 30          # relâche le port après 30 s sans demande
STALE_S = 3             # au-delà, la dernière mesure n'est plus considérée comme en direct
RETRY_S = 2
COUNTS = 6000           # multimètre 6000 points


# ───────── Décodage d'une trame FS9922 ─────────
_SB1 = [(0x20, "AUTO"), (0x10, "DC"), (0x08, "AC"), (0x04, "REL"), (0x02, "HOLD")]
_SB2 = [(0x20, "MAX"), (0x10, "MIN"), (0x04, "PILE")]
_PREFIX = [(8, 0x02, "n"), (9, 0x80, "µ"), (9, 0x40, "m"), (9, 0x20, "k"), (9, 0x10, "M")]
_UNITS = [(0x80, "V"), (0x40, "A"), (0x20, "Ω"), (0x10, "hFE"), (0x08, "Hz"), (0x04, "F"), (0x02, "°C"), (0x01, "°F")]


def decode(f):
    """Trame de 14 octets → dict, ou None si la trame n'est pas reconnue."""
    if len(f) != 14 or f[0:1] not in (b"+", b"-") or f[12:] != b"\r\n":
        return None
    digits = f[1:5]
    dp = {ord("1"): 1, ord("2"): 2, ord("4"): 3}.get(f[6])
    if digits == b"?0:?":
        txt, value, raw = "O.L", None, None
    elif all(48 <= c <= 57 for c in digits):
        raw = int(digits)
        s = digits.decode()
        txt = s[:dp] + "." + s[dp:] if dp else s
        value = float(txt) * (-1 if f[0:1] == b"-" else 1)
    else:
        return None
    flags = [n for m, n in _SB1 if f[7] & m] + [n for m, n in _SB2 if f[8] & m]
    return {
        "txt": txt, "value": value, "raw": raw, "dp": dp, "neg": f[0:1] == b"-" and value is not None,
        "flags": flags, "diode": bool(f[9] & 0x04), "beep": bool(f[9] & 0x08), "percent": bool(f[9] & 0x02),
        "prefix": "".join(p for i, m, p in _PREFIX if f[i] & m),
        "unit": "".join(u for m, u in _UNITS if f[10] & m),
    }


# ───────── Interprétation pour l'affichage ─────────
_COLORS = {"V": "#2dd4bf", "A": "#f5a524", "Ω": "#a78bfa", "F": "#60a5fa", "Hz": "#f472b6",
           "°C": "#fb923c", "°F": "#fb923c", "hFE": "#c2c7d0", "diode": "#34d399", "beep": "#34d399", "%": "#f472b6"}


def _kind(d):
    if d["diode"]:
        return "diode"
    if d["beep"]:
        return "beep"
    if d["percent"]:
        return "%"
    return d["unit"] or "?"


def _mode_label(d, kind):
    ac = "AC" in d["flags"]
    return {
        "V": "tension alt." if ac else "tension continue",
        "A": "courant alt." if ac else "courant continu",
        "Ω": "résistance", "F": "capacité", "Hz": "fréquence", "%": "rapport cyclique",
        "°C": "température", "°F": "température", "hFE": "gain de transistor",
        "diode": "diode", "beep": "continuité",
    }.get(kind, "mesure")


def _range(d, kind):
    """Calibre déduit de la position de la virgule (6000 points) : 12.47 → 60."""
    if kind in ("diode", "beep", "%", "°C", "°F", "hFE") or (d["value"] is None and not d["dp"]):
        return ""
    ints = d["dp"] or 4
    return f"{6 * 10 ** (ints - 1)} {d['prefix']}{d['unit']}"


def _verdict(d, kind):
    """Lecture indicative ; les seuils sont des ordres de grandeur, pas une vérité absolue."""
    v = d["value"]
    if kind == "diode":
        if v is None:
            return "bloquée ou circuit ouvert"
        if v < 0.05:
            return "court-circuit"
        if v < 0.45:
            return "passante · Schottky ?"
        if v < 1.0:
            return "passante · silicium"
        if 1.5 <= v <= 3.6:
            return "passante · LED"
        return ""
    if kind == "beep":
        return "circuit ouvert" if v is None else ("contact" if _si(d) <= 50 else "pas de contact")
    return ""


_SCALE = {"n": 1e-9, "µ": 1e-6, "m": 1e-3, "": 1, "k": 1e3, "M": 1e6}


def _si(d):
    return (d["value"] or 0) * _SCALE.get(d["prefix"], 1)


def _fr(v, dp_txt):
    """Valeur au format de l'écran (même nombre de décimales), virgule française."""
    dec = len(dp_txt.split(".")[1]) if "." in dp_txt else 0
    return f"{v:.{dec}f}".replace(".", ",")


# ───────── Lecteur (tâche de fond) ─────────
class Meter:
    def __init__(self):
        self.lock = threading.Lock()
        self.thread = None
        self.last_touch = 0.0
        self.port_cfg = ""
        self.status, self.port, self.error = "stopped", "", ""
        self.frame, self.t_frame = None, 0.0
        self._reset_stats()

    def _reset_stats(self):
        self.mode_key, self.since = None, time.time()
        self.vmin = self.vmax = None          # (valeur SI, texte affiché)
        self.idle_since = None

    # Demande depuis Flask : démarre la lecture si besoin
    def touch(self, port_cfg=""):
        with self.lock:
            self.last_touch = time.time()
            if port_cfg != self.port_cfg:
                self.port_cfg = port_cfg
                self.port = ""                  # réglage changé : on rouvre
            if serial is None:
                self.status = "no_pyserial"
                return
            if not (self.thread and self.thread.is_alive()):
                self.thread = threading.Thread(target=self._run, name="multimetre", daemon=True)
                self.thread.start()

    def _wanted(self):
        return time.time() - self.last_touch < RELEASE_S

    def _find(self):
        if self.port_cfg:
            return self.port_cfg
        for p in list_ports.comports():
            if (p.vid, p.pid) == CP210X:
                return p.device
        return ""

    def _set(self, status, error=""):
        with self.lock:
            self.status, self.error = status, error

    def _run(self):
        while self._wanted():
            dev = self._find()
            if not dev:
                self._set("absent")
                time.sleep(RETRY_S)
                continue
            try:
                sp = serial.Serial(dev, BAUD, bytesize=8, parity="N", stopbits=1, timeout=0.3)
            except Exception as e:              # noqa: BLE001 — SerialException, PermissionError selon l'OS
                self._set("busy", str(e))
                time.sleep(RETRY_S)
                continue
            try:
                try:
                    sp.dtr, sp.rts = True, False
                except OSError:
                    pass
                with self.lock:
                    self.port, self.status, self.error = dev, "waiting", ""
                cfg = self.port_cfg
                buf = b""
                while self._wanted() and cfg == self.port_cfg:
                    buf += sp.read(64)
                    while b"\r\n" in buf:
                        f, buf = buf.split(b"\r\n", 1)
                        d = decode(f + b"\r\n")
                        if d:
                            self._feed(d)
                    if len(buf) > 256:          # flux qui ne ressemble à rien : on ne garde pas tout
                        buf = buf[-32:]
                    if time.time() - self.t_frame > STALE_S:
                        self._set("silent")
            except (serial.SerialException, OSError) as e:
                self._set("lost", str(e))
                time.sleep(RETRY_S)
            finally:
                sp.close()
        self._set("stopped")

    def _feed(self, d):
        now = time.time()
        kind = _kind(d)
        key = (kind, "AC" in d["flags"], "REL" in d["flags"])
        with self.lock:
            if key != self.mode_key:
                self._reset_stats()
                self.mode_key = key
            if d["value"] is not None and "HOLD" not in d["flags"]:
                v = (_si(d), d["txt"], d["prefix"])
                if not self.vmin or v[0] < self.vmin[0]:
                    self.vmin = v if not d["neg"] else (v[0], "-" + d["txt"], d["prefix"])
                if not self.vmax or v[0] > self.vmax[0]:
                    self.vmax = v if not d["neg"] else (v[0], "-" + d["txt"], d["prefix"])
            idle = d["value"] is None or d["raw"] == 0
            if not idle:
                self.idle_since = None
            elif self.idle_since is None:
                self.idle_since = now
            self.frame, self.t_frame, self.status = d, now, "ok"

    # ───────── Lecture de l'état ─────────
    def info(self):
        with self.lock:
            live = self.status == "ok" and time.time() - self.t_frame <= STALE_S
            return {"status": "ok" if live else self.status, "port": self.port, "error": self.error}

    def snapshot(self, hide_after):
        """Données du widget, ou None quand il n'y a rien à montrer."""
        with self.lock:
            d, now = self.frame, time.time()
            if not d or self.status != "ok" or now - self.t_frame > STALE_S:
                return None
            if self.idle_since and now - self.idle_since > hide_after:
                return None
            kind = _kind(d)
            unit = "%" if kind == "%" else ("V" if kind == "diode" else d["unit"])
            stat = lambda m: f"{'-' if m[1].startswith('-') else ''}{_fr(abs(float(m[1])), m[1])} {m[2]}{unit}" if m else ""
            return {
                "kind": kind, "mode": _mode_label(d, kind), "range": _range(d, kind),
                "txt": d["txt"], "neg": d["neg"], "ol": d["value"] is None,
                "prefix": "" if kind == "%" else d["prefix"], "unit": unit,
                "acdc": "AC" if "AC" in d["flags"] else ("DC" if "DC" in d["flags"] else ""),
                "flags": d["flags"], "color": "#f87171" if d["value"] is None and kind not in ("diode", "beep") else _COLORS.get(kind, "#2dd4bf"),
                "frac": min(1, (d["raw"] or 0) / COUNTS) if d["raw"] is not None else 1,
                "min": stat(self.vmin), "max": stat(self.vmax), "since": round(now - self.since),
                "verdict": _verdict(d, kind),
            }


meter = Meter()
