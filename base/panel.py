"""Puente del panel del Calandria MK3: la base transporta entre Vlad (u otro programa de esta PC) y el nodo.
No decide qué mostrar. Contrato: firmware, variants/esp32s3/calandria_mk3/CONTRATO.md.

  POST /api/panel           {"msg": "MK3/1;t=ojos;cara=pensando;ttl=30;seq=7"}  -> {"ok": true} o {"ok": false, "error"}
  GET  /api/panel/eventos   SSE: cada mensaje del MK3 tal cual (evento sin nombre: "message"), más
                            "event: conexion" con {"conectado", "mk3"} al abrir y cuando cambia.
  GET  /api/panel/estado    {"mk3", "conectado", "ultimo_hola", "clientes"}

Solo desde esta PC y con "Authorization: Bearer <token>". El token se inventa la primera vez en data/panel.json
(fuera del repo). Mientras haya alguien escuchando los eventos, la base manda "MK3/1;t=ping" cada 30 s; sin nadie,
no: el MK3 se duerme solo a los 3 min, que es lo correcto.
"""
import asyncio
import hmac
import json
import logging
import secrets
import threading
import time
from pathlib import Path

from .radio import PANEL_PREFIX, Radio

log = logging.getLogger("base.panel")

PING_S = 30


def load_token(data_dir: Path) -> str:
    path = data_dir / "panel.json"
    try:
        tok = json.loads(path.read_text("utf-8")).get("token")
        if tok:
            return tok
    except (OSError, ValueError):
        pass
    tok = secrets.token_urlsafe(24)
    data_dir.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"token": tok}, indent=2), "utf-8")
    log.info("Panel MK3: token nuevo en %s", path)
    return tok


class Panel:
    def __init__(self, radio: Radio, data_dir: Path):
        self.radio = radio
        self.token = load_token(data_dir)
        self.clients: set[asyncio.Queue] = set()
        self.loop: asyncio.AbstractEventLoop | None = None
        radio.on_panel.append(self._fanout)
        threading.Thread(target=self._pinger, name="panel-ping", daemon=True).start()

    def authorized(self, header: str | None) -> bool:
        if not header or not header.startswith("Bearer "):
            return False
        return hmac.compare_digest(header[7:].strip().encode(), self.token.encode())

    def state(self) -> dict:
        return {**self.radio.panel_state(), "clientes": len(self.clients)}

    def _fanout(self, ev: dict):
        """Desde el hilo de la radio a cada cliente SSE."""
        l = self.loop
        if l:
            for q in list(self.clients):
                l.call_soon_threadsafe(q.put_nowait, ev)

    async def stream(self):
        q: asyncio.Queue = asyncio.Queue()
        self.loop = asyncio.get_running_loop()
        self.clients.add(q)
        self._count()
        log.info("Panel MK3: se conectó un cliente de eventos (%d)", len(self.clients))
        try:
            s = self.radio.panel_state()
            yield _sse({"type": "conexion", "conectado": s["conectado"], "mk3": s["mk3"]})
            if s["mk3"]:
                self._ping()  # que el MK3 despierte ya si estaba dormido, sin esperar 30 s
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), 15)
                except asyncio.TimeoutError:
                    yield ": sigo\n\n"  # que el cliente sepa que la conexión vive
                    continue
                yield _sse(ev)
        finally:
            self.clients.discard(q)
            self._count()
            log.info("Panel MK3: se fue un cliente de eventos (%d)", len(self.clients))

    def _count(self):
        self.radio.panel_clients = len(self.clients)
        self.radio.emit({"type": "state", "state": self.radio.state()})

    def _ping(self):
        try:
            self.radio.send_panel(f"{PANEL_PREFIX}t=ping")
        except Exception as e:
            log.debug("Ping al panel: %s", e)

    def _pinger(self):
        while True:
            time.sleep(PING_S)
            if self.clients and self.radio.mk3:
                self._ping()


def _sse(ev: dict) -> str:
    if ev.get("type") == "evento":
        return f"data: {ev['texto']}\n\n"  # el texto del MK3 tal cual (no tiene saltos de línea)
    body = {k: v for k, v in ev.items() if k != "type"}
    return f"event: {ev['type']}\ndata: {json.dumps(body)}\n\n"
