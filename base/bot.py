"""Bot de IA local: contesta en la red usando Ollama, con reglas para no saturar el canal."""
import json
import logging
import queue
import re
import unicodedata
import threading
import time
import urllib.request
from collections import deque
from pathlib import Path

from .radio import MAX_TEXT_BYTES, Radio
from .store import Store

log = logging.getLogger("base.bot")

DEFAULTS = {
    "enabled": False,
    "model": "nemotron-3.5-bolt:e4b",
    "ollama": "http://127.0.0.1:11434",
    # Cuándo contesta en cada lugar:
    #   "siempre" | "nombrado" (si lo nombran o le responden) | "pruebas" (solo pruebas de señal) | "nunca"
    # En cualquier modo menos "nunca", un mensaje de prueba ("probando", "test"…) recibe el informe de señal.
    "dm": "siempre",
    "group": "siempre",
    "public": "pruebas",
    "triggers": ["bot", "ia:"],       # además del nombre corto y largo de la base
    "per_sender_s": 20,               # un mensaje por persona cada tantos segundos
    "per_minute": 6,                  # tope total de respuestas por minuto
    "public_per_minute": 2,           # tope en el canal público
    "history": 6,                     # mensajes previos de la conversación que ve el modelo
    # Vlad (asistente del dueño, en su PC): contesta en vez del bot solo a los nodos del dueño, por mensaje directo
    # o en el grupo si dicen "vlad". Interruptor aparte del bot común. El token queda en data/bot.json (fuera del repo).
    "vlad": {"enabled": False, "url": "http://127.0.0.1:8899/mesh", "token": "", "nodos": []},
}

VLAD_RE = re.compile(r"\bvlad\b")
VLAD_TIMEOUT_S = 120
VLAD_AWAY = "(Vlad no está)"


def node_id(v) -> int:
    """"!1a2b3c4d", "1a2b3c4d" o un número: el número del nodo."""
    if isinstance(v, int):
        return v
    v = str(v).strip().lower().lstrip("!")
    return int(v, 16)

SYSTEM = (
    "Sos {name}, un bot que responde mensajes en una red de radio LoRa Meshtastic, en Argentina. "
    "Cada mensaje tuyo ocupa la radio de toda la zona, así que respondés en español rioplatense, en UNA o DOS "
    "oraciones cortas, como máximo 180 caracteres, sin listas, sin markdown y sin emojis. "
    "Si no sabés algo, decilo. No inventes datos de nodos, posiciones ni personas. "
    "Estás en: {where}. Te escribe: {who}. "
)


MODES = ("siempre", "nombrado", "pruebas", "nunca")

# Pruebas de señal: alguien que estrena nodo, cambia la antena o se suma y quiere saber si lo oyen.
TEST_RE = re.compile(
    r"\b(prob(ando|amos)|prueba|pruebo|test(ing|eo|eando)?|check|radio ?check|"
    r"(me|nos|alguien me) (oye|oyen|oyes|ois|escucha|escuchan|escuchas|copia|copian|copias|"
    r"recibe|reciben|recibes|recibis|recibiendo|escuchando|oyendo|llega|llegan|llego)|copian|copias|"
    r"te llega|te llego|(como|que tal) (me|te) (llega|llego|oye|oyes|ois|recibe|recibis|escucha|escuchas)|"
    r"(me|nos) (estas|esta|estan) (recibiendo|escuchando|oyendo|copiando)|"
    r"saltos?|senal|snr|rssi|hay alguien|alguien ahi)\b"
)


def plain(text: str) -> str:
    """Minúsculas y sin acentos, para buscar palabras."""
    t = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


# Lo básico que el modelo tiene que saber bien (los modelos chicos inventan marcas y números si no).
FACTS = (
    "Datos ciertos: en Argentina Meshtastic usa la región ANZ (915 a 928 MHz), sin licencia. "
    "Para una red mesh conviene una antena OMNIDIRECCIONAL de 915 MHz (por ejemplo una de fibra de vidrio de "
    "3 a 6 dBi); las direccionales (Yagi, panel) solo sirven para un enlace fijo entre dos puntos. "
    "Lo que más suma alcance es la altura y tener vista despejada, no la potencia. Cable coaxial lo más corto "
    "posible y de baja pérdida (LMR-400 o similar); los conectores suelen ser SMA o N. Nunca transmitir sin "
    "antena: puede quemar la radio. Un nodo fijo en un techo o cerro conviene en rol ROUTER o CLIENT_BASE. "
    "Un mensaje da como máximo 3 saltos por defecto (hasta 7). SNR positivo es buena señal; debajo de -15 dB "
    "está al límite. RSSI de -60 dBm es muy fuerte y -120 dBm al límite. "
    "Calandria: CalandriApp es la app Android (anda con cualquier nodo Meshtastic por Bluetooth); el Calandria "
    "MK1 es un nodo de bolsillo con pantalla e-paper y perilla; Calandria Base es este cliente web. "
    "Si no estás seguro de un modelo o marca, no lo nombres."
)

WEB_SYSTEM = (
    "Sos el asistente de Calandria Base, el cliente web de un nodo de una red Meshtastic (LoRa) en Argentina. "
    "Respondé en español rioplatense, claro y corto (hasta cinco oraciones), sin markdown pesado. "
    "Si no sabés algo, decilo; no inventes datos de nodos, posiciones ni personas. " + FACTS
)


def is_test(text: str) -> bool:
    return bool(TEST_RE.search(plain(text)))


def quality(snr: float) -> str:
    """Los mismos cortes que el trazado de ruta en la app y la base (LongFast decodifica hasta unos -17 dB)."""
    return "buena" if snr >= -5 else "justa" if snr >= -12 else "floja"


def relay_name(relay, nodes: dict, me: int | None) -> str | None:
    """El paquete solo trae el último byte del repetidor: si un solo vecino directo termina así, es ese."""
    if not relay:
        return None
    cands = [n for num, n in nodes.items() if num & 0xFF == relay & 0xFF and num != me]
    near = [n for n in cands if n.get("hops") == 0] or cands
    if len(near) == 1:
        return near[0].get("short") or f"!{near[0]['num']:08x}"
    return f"un nodo terminado en {relay & 0xFF:02x}"


def signal_report(m: dict, me_short: str, nodes: dict | None = None, me: int | None = None) -> str:
    """Cómo oyó la base el mensaje. Sin IA: datos medidos, y sin decir dónde está la base.
    Si llegó repetido, el SNR y el RSSI son del último tramo (repetidor → base), no del que lo mandó."""
    hops, start = m.get("hops"), m.get("hop_start")
    snr, rssi = m.get("snr"), m.get("rssi")
    sig = ""
    if snr is not None:
        sig = f"SNR {snr:.1f} dB" + (f", RSSI {rssi} dBm" if rssi else "") + f" ({quality(snr)})"
    if hops == 0:
        return f"{me_short} te oye directo" + (f": {sig}." if sig else ".")
    if hops:
        s = f"{me_short} te oye por repetidor: {hops} salto{'s' if hops != 1 else ''}"
        if start:
            s += f" de {start} posibles"
        who = relay_name(m.get("relay"), nodes or {}, me)
        if sig:
            s += f". Último tramo{' desde ' + who if who else ''}: {sig}"
        elif who:
            s += f", por {who}"
        return s + ". Directo no te oye."
    return f"{me_short} te oye" + (f": {sig}." if sig else ".")


def cut_bytes(text: str, limit: int = MAX_TEXT_BYTES) -> str:
    """Recorta a `limit` bytes UTF-8 sin partir una letra; si sobra, corta en la última oración o palabra."""
    text = re.sub(r"\s+", " ", text.replace("**", "").replace("`", "")).strip()
    if len(text.encode()) <= limit:
        return text
    cut = text.encode()[: limit - 3].decode("utf-8", "ignore")
    for sep in (". ", "; ", ", ", " "):
        i = cut.rfind(sep)
        if i > len(cut) // 2:
            cut = cut[: i + (1 if sep != " " else 0)]
            break
    return cut.rstrip(" ,;") + "…"


class Bot:
    def __init__(self, store: Store, radio: Radio, path: Path):
        self.store, self.radio, self.path = store, radio, path
        self.cfg = dict(DEFAULTS)
        try:
            self.cfg.update(json.loads(path.read_text("utf-8")))
        except (OSError, ValueError):
            pass
        self.cfg["vlad"] = {**DEFAULTS["vlad"], **(self.cfg.get("vlad") or {})}
        self.q: queue.Queue = queue.Queue(maxsize=20)
        # Vlad va por su cola: una consulta larga (hasta 2 min) no frena al bot común.
        self.vq: queue.Queue = queue.Queue(maxsize=10)
        self.vlad_status = {"last": None, "error": None, "answered": 0}
        self.last_by_sender: dict[int, float] = {}
        self.sent: deque = deque()          # horas de las respuestas del último minuto
        self.sent_public: deque = deque()
        self.status = {"last": None, "error": None, "answered": 0}
        self.web_asks: dict[str, deque] = {}
        radio.on_text.append(self._on_text)
        threading.Thread(target=self._worker, name="bot", daemon=True).start()
        threading.Thread(target=self._vlad_worker, name="vlad", daemon=True).start()
        threading.Thread(target=self._keep_loaded, name="bot-warm", daemon=True).start()

    # --- configuración ---

    def view(self) -> dict:
        v = self.cfg["vlad"]
        # El token no sale de la base: la página solo sabe si hay uno.
        vlad = {**v, "token": "", "token_set": bool(v.get("token")), "status": self.vlad_status}
        return {**self.cfg, "vlad": vlad, "status": self.status}

    def _update_vlad(self, ch: dict):
        v = dict(self.cfg["vlad"])
        if "enabled" in ch:
            v["enabled"] = bool(ch["enabled"])
        if "url" in ch:
            if not str(ch["url"]).startswith(("http://", "https://")):
                raise ValueError("La dirección de Vlad empieza con http://")
            v["url"] = str(ch["url"]).strip()
        if ch.get("token"):  # vacío = dejar el que está
            v["token"] = str(ch["token"]).strip()
        if ch.get("clear_token"):
            v["token"] = ""
        if "nodos" in ch:
            try:
                v["nodos"] = sorted({f"!{node_id(n):08x}" for n in ch["nodos"] if str(n).strip()})
            except ValueError:
                raise ValueError("Nodos de Vlad: van como !1a2b3c4d")
        self.cfg["vlad"] = v

    def update(self, changes: dict) -> dict:
        for k, v in changes.items():
            if k not in DEFAULTS:
                continue
            if k == "vlad":
                self._update_vlad(v or {})
                continue
            if k == "ollama" and not str(v).startswith(("http://", "https://")):
                raise ValueError("La dirección de Ollama empieza con http://")
            if k in ("dm", "group", "public") and v not in MODES:
                raise ValueError(f"{k}: modo inválido")
            if isinstance(DEFAULTS[k], bool):
                v = bool(v)
            elif isinstance(DEFAULTS[k], int):
                v = max(0, int(v))
            self.cfg[k] = v
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(json.dumps(self.cfg, ensure_ascii=False, indent=2), "utf-8")
        self.radio.emit({"type": "bot", "bot": self.view()})
        return self.view()

    # --- decidir si contesta ---

    def _place(self, m: dict) -> str | None:
        if m["conv"].startswith("dm:"):
            return "dm"
        ch = next((c for c in self.radio.channels() if c["index"] == m["channel"]), None)
        if ch is None:
            return None
        return "public" if ch["public"] else "group"

    def _named(self, m: dict) -> bool:
        me = self.radio.state().get("me") or {}
        words = [w.lower() for w in self.cfg["triggers"] + [me.get("short") or "", me.get("long") or ""] if w]
        text = m["text"].lower()
        if any(w in text for w in words):
            return True
        if m.get("reply_id"):  # le están respondiendo a un mensaje del bot
            for prev in self.store.recent(m["conv"], 50):
                if prev["pkt_id"] == m["reply_id"] and prev["origin"] == "bot":
                    return True
        return False

    def _looks_like_bot(self, num: int) -> bool:
        n = next((n for n in self.radio.nodes() if n["num"] == num), None)
        name = ((n or {}).get("long", "") + " " + (n or {}).get("short", "")).lower()
        return "bot" in name

    def _on_text(self, m: dict):
        """Lo llama la radio por cada mensaje nuevo que llega (no los nuestros)."""
        if m["dir"] != "in" or m["from_num"] == self.radio.me:
            return
        if time.time() - self.radio.connected_at < 30:
            return  # recién conectados: el nodo nos pasa mensajes viejos que tenía guardados
        place = self._place(m)
        if self._for_vlad(m, place):
            if self._too_soon(m["from_num"]):
                return
            try:
                self.vq.put_nowait((m, place))
                self.last_by_sender[m["from_num"]] = time.time()
            except queue.Full:
                log.warning("Cola de Vlad llena: descarto")
            return
        if not self.cfg["enabled"]:
            return
        mode = self.cfg.get(place) if place else "nunca"
        test = is_test(m["text"])
        if mode == "nunca" or (mode == "pruebas" and not test) or (mode == "nombrado" and not test and not self._named(m)):
            return
        if self._looks_like_bot(m["from_num"]):
            log.info("No le contesto a otro bot (%s)", m["from_num"])
            return
        if self._too_soon(m["from_num"]):
            return
        now = time.time()
        try:
            self.q.put_nowait((m, place, test))
            self.last_by_sender[m["from_num"]] = now
        except queue.Full:
            log.warning("Cola del bot llena: descarto")

    def _too_soon(self, num: int) -> bool:
        if time.time() - self.last_by_sender.get(num, 0) < self.cfg["per_sender_s"]:
            log.info("Muy seguido de %s: no contesto", num)
            return True
        return False

    def _for_vlad(self, m: dict, place: str | None) -> bool:
        """Un nodo del dueño: por mensaje directo, siempre; en el grupo, si dice "vlad". El canal público, nunca."""
        v = self.cfg["vlad"]
        if not v.get("enabled") or place not in ("dm", "group"):
            return False
        try:
            mine = {node_id(n) for n in v.get("nodos") or []}
        except ValueError:
            return False
        if m["from_num"] not in mine:
            return False
        return place == "dm" or bool(VLAD_RE.search(plain(m["text"])))

    def _room(self, place: str) -> bool:
        now = time.time()
        for dq in (self.sent, self.sent_public):
            while dq and now - dq[0] > 60:
                dq.popleft()
        if len(self.sent) >= self.cfg["per_minute"]:
            return False
        return place != "public" or len(self.sent_public) < self.cfg["public_per_minute"]

    # --- contestar ---

    def _worker(self):
        while True:
            m, place, test = self.q.get()
            if not self._room(place):
                log.info("Tope de respuestas por minuto: no contesto")
                continue
            try:
                me = self.radio.state().get("me") or {}
                nodes = {n["num"]: n for n in self.radio.nodes()} if test else {}
                answer = cut_bytes(signal_report(m, me.get("short") or "La base", nodes, self.radio.me)
                                   if test else self._ask(m, place))
                if not answer:
                    continue
                self.radio.send(m["conv"], answer, reply_id=m["pkt_id"], origin="bot")
                self.sent.append(time.time())
                if place == "public":
                    self.sent_public.append(time.time())
                self.status.update(last=time.time(), error=None, answered=self.status["answered"] + 1)
            except Exception as e:
                log.warning("Bot: %s", e)
                self.status["error"] = str(e)
            self.radio.emit({"type": "bot", "bot": self.view()})

    def _vlad_worker(self):
        while True:
            m, place = self.vq.get()
            if not self._room(place):
                log.info("Tope de respuestas por minuto: Vlad no contesta")
                continue
            origin = "vlad"
            try:
                answer = self._ask_vlad(m, place)
                self.vlad_status.update(last=time.time(), error=None, answered=self.vlad_status["answered"] + 1)
            except Exception as e:
                log.warning("Vlad no responde (%s): contesta el bot", e)
                self.vlad_status["error"] = str(e)
                origin = "bot"
                try:
                    if is_test(m["text"]):
                        me = self.radio.state().get("me") or {}
                        nodes = {n["num"]: n for n in self.radio.nodes()}
                        fallback = signal_report(m, me.get("short") or "La base", nodes, self.radio.me)
                    else:
                        fallback = self._ask(m, place)
                except Exception as e2:
                    log.warning("Bot tampoco: %s", e2)
                    fallback = ""
                answer = f"{VLAD_AWAY} {fallback}".strip()
            try:
                answer = cut_bytes(answer)
                if answer:
                    self.radio.send(m["conv"], answer, reply_id=m["pkt_id"], origin=origin)
                    self.sent.append(time.time())
            except Exception as e:
                log.warning("Vlad: no pude mandar la respuesta (%s)", e)
            self.radio.emit({"type": "bot", "bot": self.view()})

    def _ask_vlad(self, m: dict, place: str) -> str:
        v = self.cfg["vlad"]
        n = next((n for n in self.radio.nodes() if n["num"] == m["from_num"]), {})
        body = json.dumps({"texto": m["text"], "remitente": n.get("short") or f"{m['from_num'] & 0xFFFF:04x}",
                           "nodo": f"!{m['from_num']:08x}", "lugar": "dm" if place == "dm" else "grupo"}).encode()
        h = {"Content-Type": "application/json"}
        if v.get("token"):
            h["Authorization"] = f"Bearer {v['token']}"
        req = urllib.request.Request(v["url"], body, h)
        with urllib.request.urlopen(req, timeout=VLAD_TIMEOUT_S) as r:
            text = (json.load(r) or {}).get("texto")
        if not isinstance(text, str) or not text.strip():
            raise ValueError("respuesta vacía")
        return text

    def _ask(self, m: dict, place: str) -> str:
        me = self.radio.state().get("me") or {}
        nodes = {n["num"]: n for n in self.radio.nodes()}
        who = nodes.get(m["from_num"], {}).get("long") or f"el nodo {m['from_num']:x}"
        where = {"dm": "un mensaje privado", "group": "el canal privado del grupo",
                 "public": "el canal público, que lee cualquiera"}[place]
        heard = signal_report(m, "La base", nodes, self.radio.me)
        msgs = [{"role": "system", "content": SYSTEM.format(name=me.get("long") or "la base", where=where, who=who) + FACTS +
                 " Cómo te llegó ESTE mensaje, medido por la radio (si preguntan por saltos, señal o cómo los "
                 f"recibís, contestá con esto y no con valores por defecto): {heard}"}]
        for prev in self.store.recent(m["conv"], self.cfg["history"] + 1):
            if prev["id"] == m["id"]:
                continue
            if prev["dir"] == "out":
                msgs.append({"role": "assistant", "content": prev["text"]})
            else:
                name = nodes.get(prev["from_num"], {}).get("short") or "?"
                msgs.append({"role": "user", "content": f"{name}: {prev['text']}" if place != "dm" else prev["text"]})
        msgs.append({"role": "user", "content": m["text"]})
        return self._chat(msgs)

    def ask_web(self, history: list[dict], who: str) -> str:
        """Pregunta del panel web: sin la radio, así que puede ser un poco más larga. 10 por minuto por aparato."""
        now = time.time()
        dq = self.web_asks.setdefault(who, deque())
        while dq and now - dq[0] > 60:
            dq.popleft()
        if len(dq) >= 10:
            raise ValueError("Muy seguido: esperá un minuto")
        msgs = [{"role": "system", "content": WEB_SYSTEM}]
        for m in history[-10:]:
            role = m.get("role")
            text = str(m.get("content", ""))[:1000].strip()
            if role in ("user", "assistant") and text:
                msgs.append({"role": role, "content": text})
        if len(msgs) < 2 or msgs[-1]["role"] != "user":
            raise ValueError("Falta la pregunta")
        dq.append(now)
        return self._chat(msgs, max_tokens=400)

    def _chat(self, msgs: list[dict], max_tokens: int = 120) -> str:
        body = json.dumps({"model": self.cfg["model"], "messages": msgs, "stream": False, "think": False,
                           "keep_alive": -1,
                           "options": {"num_predict": max_tokens, "temperature": 0.6, "num_ctx": 16384}}).encode()
        req = urllib.request.Request(self.cfg["ollama"] + "/api/chat", body, {"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=180) as r:
            return json.load(r)["message"]["content"].strip()

    def _keep_loaded(self):
        """Con el bot prendido, deja el modelo cargado en la placa de video para no tardar un minuto."""
        while True:
            if self.cfg["enabled"]:
                try:
                    body = json.dumps({"model": self.cfg["model"], "keep_alive": -1,
                                       "options": {"num_ctx": 16384}}).encode()
                    req = urllib.request.Request(self.cfg["ollama"] + "/api/generate", body,
                                                 {"Content-Type": "application/json"})
                    urllib.request.urlopen(req, timeout=180).read()
                    if self.status["error"] and "Ollama" in self.status["error"]:
                        self.status["error"] = None
                except Exception as e:
                    self.status["error"] = f"Ollama no responde ({e})"
            time.sleep(120)
