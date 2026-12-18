"""Moteur du rangement lumineux : décide quelles LED sont allumées et l'envoie aux bandes.

Couches, de la plus prioritaire à la moins prioritaire :
  assoc   : la LED en cours d'association (une seule)
  test    : vérification d'une case, quelques instants
  locate  : « Montrer » un composant, quelques dizaines de secondes
  kit     : préparation de kit — pièces du prochain tiroir (clignotent) et les suivantes (fixes, atténuées)

Le moteur ne touche jamais la base : les contrôleurs lui passent des cibles déjà
résolues ({"t": tray_id, "c": idx|None, "leds": [(strip_id, led)]}).

Bandes WLED : API JSON (POST /json/state). D'après la doc WLED, allumer la bande et
fixer des LED dans la même requête ne marche pas : on envoie d'abord on/bri, puis les
LED. Une bande qui ne répond pas est marquée hors ligne et retentée toutes les 3 s,
sans jamais bloquer StockElec. Bandes « sim » : rien n'est envoyé, l'écran suffit.
"""
import threading
import time

import requests

TICK = 0.25
CHASE_MAX = 12          # LED/s au plus pendant « Faire défiler » (au-delà, l'œil ne suit plus et WLED sature)
BLINK = 0.5
TIMEOUT = 0.8
RETRY = 3.0


def _wled_bri(pct):
    """Luminosité StockElec (1 à 100 %) → luminosité WLED (1 à 255)."""
    return max(1, min(255, round(pct * 255 / 100)))


def _hex(color, pct=100):
    c = color.lstrip("#")
    r, g, b = (int(c[i:i + 2], 16) * pct // 100 for i in (0, 2, 4))
    return f"{r:02X}{g:02X}{b:02X}"


class Engine:
    def __init__(self):
        self.lock = threading.Lock()
        self.thread = None
        self.strips = {}            # id -> {kind, host, count, name}
        self.cfg = {}
        self.layers = {"assoc": None, "chase": None, "test": None, "locate": None, "show": None, "kit": None}
        self.sent = {}              # id -> dernière trame envoyée (dict led -> hex) ou None (éteinte)
        self.online = {}            # id -> True / False / None (jamais contactée)
        self.retry_at = {}

    # ───────── Configuration ─────────
    def configure(self, strips, cfg):
        """Meubles équipés (id, adresse, nombre de LED) et réglages. Ne fait rien si rien n'a changé."""
        new = {s["id"]: dict(s) for s in strips}
        with self.lock:
            if new == self.strips and dict(cfg) == self.cfg:
                return
            self.strips = new
            self.cfg = dict(cfg)
            self.sent = {}          # tout renvoyer : adresse ou nombre de LED ont pu changer
            self.retry_at.clear()
        self._ensure()

    def _ensure(self):
        if not (self.thread and self.thread.is_alive()):
            self.thread = threading.Thread(target=self._run, name="leds", daemon=True)
            self.thread.start()

    # ───────── Couches ─────────
    def _set(self, name, value):
        with self.lock:
            self.layers[name] = value
        self._ensure()

    def assoc(self, strip_id, led, seconds=600):
        self._set("assoc", None if strip_id is None else {"strip": strip_id, "led": led, "until": time.time() + seconds})

    def chase(self, strip_id, count, speed=6, start=0, segments=None, leds=None):
        """« Faire défiler » : une petite comète parcourt les LED une par une, dans l'ordre donné
        (`leds`), ou des morceaux de bande à la suite (segments = [(départ, nombre)]).
        La boucle d'envoi accélère pendant le défilement pour ne sauter aucune LED. Renvoie la durée (s)."""
        if leds is None:
            segs = segments or [(start, count)]
            leds = [a + i for a, n in segs for i in range(n)]
        speed = max(1.0, min(CHASE_MAX, float(speed)))
        now = time.time()
        # shown : dernière LED réellement envoyée à la bande. La comète n'avance jamais de plus d'une LED
        # au-delà : si le Wi-Fi traîne, elle ralentit au lieu de sauter des LED.
        self._set("chase", {"strip": strip_id, "leds": list(leds), "speed": speed, "t0": now, "shown": -1, "cur": -1,
                            "done_at": None, "until": now + 3 * len(leds) / speed + 30})
        return len(leds) / speed

    def test(self, targets, seconds=1.2):
        self._set("test", {"targets": targets, "until": time.time() + seconds} if targets else None)

    def locate(self, targets, seconds, color=None):
        self._set("locate", {"targets": targets, "color": color, "until": time.time() + seconds} if targets else None)

    def show(self, name, targets, seconds):
        """Affichage à la demande (stock bas, cases libres, recherche…) : chaque cible porte sa couleur."""
        self._set("show", {"name": name, "targets": targets, "until": time.time() + seconds} if targets else None)

    def kit(self, now, todo, seconds=7200):
        self._set("kit", {"now": now, "todo": todo, "until": time.time() + seconds} if (now or todo) else None)

    def all_off(self):
        with self.lock:
            for k in self.layers:
                self.layers[k] = None
        self._ensure()

    # ───────── Calcul de l'état ─────────
    def _alive(self, name, now):
        layer = self.layers[name]
        if layer and layer["until"] < now:
            self.layers[name] = None
            return None
        return layer

    def _state(self):
        """(cibles allumées pour l'écran, {strip: {led: (hex, clignote)}})."""
        now, cfg = time.time(), self.cfg
        lit, frame = [], {}

        def put(targets, color, blink, pct=100):
            for t in targets:
                col = t.get("color") or color
                lit.append({"t": t["t"], "c": t["c"], "color": col, "blink": blink, "dim": pct < 100})
                for sid, led in t["leds"]:
                    frame.setdefault(sid, {}).setdefault(led, (_hex(col, pct), blink))

        ch = self._alive("chase", now)
        if ch and ch["shown"] >= len(ch["leds"]) - 1:          # dernière LED affichée : on la laisse un instant
            ch["done_at"] = ch["done_at"] or now
            if now - ch["done_at"] > 0.6:
                self.layers["chase"] = ch = None
        if ch:
            head = min(len(ch["leds"]) - 1, int((now - ch["t0"]) * ch["speed"]), ch["shown"] + 1)
            ch["cur"] = head
            for i, pct in ((0, 100), (1, 30)):
                if 0 <= head - i < len(ch["leds"]):
                    frame.setdefault(ch["strip"], {})[ch["leds"][head - i]] = (_hex(cfg.get("now", "#2dd4bf"), pct), False)
        a = self._alive("assoc", now)
        if a:
            frame.setdefault(a["strip"], {})[a["led"]] = (_hex(cfg.get("assoc", "#ffffff")), False)
        t = self._alive("test", now)
        if t:
            put(t["targets"], cfg.get("now", "#2dd4bf"), False)
        loc = self._alive("locate", now)
        if loc:
            put(loc["targets"], loc.get("color") or cfg.get("locate", "#2dd4bf"), False)
        sh = self._alive("show", now)
        if sh:
            put(sh["targets"], "#ffffff", False)
        k = self._alive("kit", now)
        if k:
            put(k["now"], cfg.get("now", "#2dd4bf"), True)
            put(k["todo"], cfg.get("todo", "#818cf8"), False, cfg.get("todo_pct", 40))
        return lit, frame

    def snapshot(self):
        """Pour l'écran (mode simulation et aperçu) : ce qui est allumé en ce moment."""
        with self.lock:
            lit, _ = self._state()
            a = self.layers["assoc"]
            ch = self.layers["chase"]
            sh = self.layers["show"]
            return {
                "show": sh["name"] if sh else None,
                "chase": {"strip": ch["strip"], "led": ch["leds"][max(0, ch["cur"])]} if ch and ch["leds"] else None,
                "lit": lit,
                "assoc": {"strip": a["strip"], "led": a["led"]} if a else None,
                "strips": [{"id": sid, "name": s["name"], "kind": s["kind"],
                            "online": True if s["kind"] == "sim" else self.online.get(sid)}
                           for sid, s in self.strips.items()],
            }

    # ───────── Envoi aux bandes WLED ─────────
    def _post(self, host, body):
        r = requests.post(f"http://{host}/json/state", json=body, timeout=TIMEOUT)
        r.raise_for_status()

    def _send(self, sid, s, want):
        """want : None = bande éteinte ; dict {led: hex} = bande allumée avec ces LED (dict vide = tout noir)."""
        last = self.sent.get(sid, "never")
        if want == last:
            return
        host = s["host"]
        try:
            if want is None:
                # on remet la bande en noir AVANT de l'éteindre : au prochain allumage, WLED réaffiche
                # son dernier état (sinon l'ancienne trame ou sa couleur par défaut flashe un instant)
                self._post(host, {"seg": {"id": 0, "i": [0, s["count"], "000000"]}, "tt": 0})
                self._post(host, {"on": False, "tt": 0})
            else:
                if last is None or last == "never":
                    # allumage : segment en « Solid » noir, sans transition, pour qu'aucune LED ne s'allume
                    # avant la trame voulue (effet, palette ou couleur par défaut de WLED)
                    self._post(host, {"on": True, "bri": _wled_bri(self.cfg.get("bri", 50)), "tt": 0, "transition": 0,
                                      "seg": {"id": 0, "fx": 0, "frz": False, "col": [[0, 0, 0], [0, 0, 0], [0, 0, 0]]}})
                pairs = [x for led in sorted(want) for x in (led, want[led])]
                chunks = [pairs[i:i + 400] for i in range(0, len(pairs), 400)] or [[]]   # doc WLED : 256 couleurs max par appel
                for n, chunk in enumerate(chunks):
                    head = [0, s["count"], "000000"] if n == 0 else []                    # tout en noir, puis les LED voulues
                    self._post(host, {"seg": {"id": 0, "i": head + chunk}, "tt": 0})
            self.sent[sid] = want
            self.online[sid] = True
        except requests.RequestException:
            self.online[sid] = False
            self.retry_at[sid] = time.time() + RETRY

    def _run(self):
        idle_since = None
        while True:
            with self.lock:
                _, frame = self._state()
                strips = dict(self.strips)
                busy = any(self.layers.values())
                ch = self.layers["chase"]
                # pendant le défilement : au moins 2 trames par LED, sinon la comète saute des LED
                tick = min(TICK, 0.5 / ch["speed"]) if ch else TICK
            phase_on = int(time.time() / BLINK) % 2 == 0
            for sid, s in strips.items():
                if s["kind"] != "wled" or time.time() < self.retry_at.get(sid, 0):
                    continue
                leds = frame.get(sid)
                want = None if not leds else {led: hx for led, (hx, blink) in leds.items()
                                              if led < s["count"] and (not blink or phase_on)}
                self._send(sid, s, want)
            with self.lock:                     # la comète peut avancer : sa LED est partie (ou bande simulée)
                ch = self.layers["chase"]
                if ch:
                    st = strips.get(ch["strip"], {})
                    if st.get("kind") != "wled" or self.online.get(ch["strip"]):
                        ch["shown"] = max(ch["shown"], ch["cur"])
            # Plus rien à afficher depuis un moment et tout est éteint : le fil s'arrête.
            if busy:
                idle_since = None
            else:
                idle_since = idle_since or time.time()
                wled = [k for k, v in strips.items() if v["kind"] == "wled"]
                if time.time() - idle_since > 10 and all(self.sent.get(k, "never") in (None, "never") for k in wled):
                    return
            time.sleep(tick)

    # ───────── Outils pour les réglages ─────────
    @staticmethod
    def probe(host):
        """Interroge un ESP32 WLED : (ok, nb de LED ou message d'erreur)."""
        try:
            r = requests.get(f"http://{host}/json/info", timeout=2)
            r.raise_for_status()
            info = r.json()
            return True, int(info.get("leds", {}).get("count", 0)), info.get("ver", "")
        except (requests.RequestException, ValueError) as e:
            return False, str(e.__class__.__name__), ""


engine = Engine()
