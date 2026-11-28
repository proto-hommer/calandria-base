"""La conexión con el nodo base por USB (librería oficial `meshtastic`), con reconexión sola."""
import logging
import threading
import time
from typing import Callable

from meshtastic.serial_interface import SerialInterface
from meshtastic.util import findPorts
from pubsub import pub

from .store import BROADCAST, Store, conv_of

log = logging.getLogger("base.radio")

MAX_TEXT_BYTES = 200  # lo que entra cómodo en un paquete (el máximo del payload es 233)


def node_view(n: dict) -> dict:
    """Lo que la página necesita de un nodo. Nunca claves: ni la pública ni nada de canales."""
    u = n.get("user") or {}
    p = n.get("position") or {}
    dm = n.get("deviceMetrics") or {}
    lat, lon = p.get("latitude"), p.get("longitude")
    return {
        "num": n.get("num"),
        "id": u.get("id"),
        "long": u.get("longName") or "",
        "short": u.get("shortName") or "",
        "hw": u.get("hwModel"),
        "role": u.get("role") or "CLIENT",
        "lastHeard": n.get("lastHeard"),
        "snr": n.get("snr"),
        "hops": n.get("hopsAway"),
        "lat": lat,
        "lon": lon,
        "alt": p.get("altitude"),
        "posTime": p.get("time"),
        "battery": dm.get("batteryLevel"),
        "voltage": dm.get("voltage"),
        "chUtil": dm.get("channelUtilization"),
        "favorite": bool(n.get("isFavorite")),
        "mqtt": bool(n.get("viaMqtt")),
    }


class Radio:
    def __init__(self, store: Store, port: str | None):
        self.store = store
        self.port = port
        self.iface: SerialInterface | None = None
        self.me: int | None = None
        self.connected = False
        self.connected_at = 0.0
        self.listeners: list[Callable[[dict], None]] = []
        self.on_text: list[Callable[[dict], None]] = []  # para el bot: cada mensaje de texto nuevo que llega
        self._lost = threading.Event()
        pub.subscribe(self._on_receive, "meshtastic.receive")
        pub.subscribe(self._on_node, "meshtastic.node.updated")
        pub.subscribe(self._on_lost, "meshtastic.connection.lost")

    # --- conexión ---

    def start(self):
        threading.Thread(target=self._loop, name="radio", daemon=True).start()

    def _loop(self):
        while True:
            port = self.port or next(iter(findPorts(True)), None)
            if port is None:
                log.warning("No encuentro el nodo por USB; reintento en 10 s")
                time.sleep(10)
                continue
            try:
                log.info("Conectando a %s…", port)
                self._lost.clear()
                self.iface = SerialInterface(port)
                info = self.iface.getMyNodeInfo() or {}
                self.me = info.get("num")
                self.connected = True
                self.connected_at = time.time()
                log.info("Conectado: %s", (info.get("user") or {}).get("longName"))
                for n in (self.iface.nodes or {}).values():
                    self.store.save_node(node_view(n))
                self.emit({"type": "state", "state": self.state()})
                self._lost.wait()
            except Exception as e:  # puerto ocupado, nodo reiniciándose…
                log.warning("Sin conexión (%s); reintento en 5 s", e)
            self.connected = False
            self.emit({"type": "state", "state": self.state()})
            try:
                if self.iface:
                    self.iface.close()
            except Exception:
                pass
            self.iface = None
            time.sleep(5)

    def _on_lost(self, interface=None):
        if interface is self.iface:
            log.warning("Se perdió la conexión con el nodo")
            self._lost.set()

    # --- estado para la página ---

    def channels(self) -> list[dict]:
        out = []
        if self.iface and self.iface.localNode:
            for c in self.iface.localNode.channels or []:
                if c.role:  # 0 = deshabilitado
                    # La clave nunca sale de acá: solo se mira si es la pública por defecto (1 byte = 0x01).
                    public = c.settings.psk == b"\x01"
                    name = c.settings.name or ("LongFast" if public else f"Canal {c.index}")
                    out.append({"index": c.index, "name": name, "primary": c.role == 1, "public": public})
        return out

    def state(self) -> dict:
        me = None
        if self.iface and self.me is not None:
            n = (self.iface.nodesByNum or {}).get(self.me)
            me = node_view(n) if n else {"num": self.me}
        return {"connected": self.connected, "me": me, "channels": self.channels()}

    def nodes(self) -> list[dict]:
        if self.iface and self.iface.nodes:
            out = [node_view(n) for n in self.iface.nodes.values()]
        else:
            out = self.store.saved_nodes()
        members = self.store.members()
        for n in out:
            n["member"] = n["num"] in members or n["favorite"] or n["num"] == self.me
        return out

    # --- eventos ---

    def emit(self, ev: dict):
        for f in list(self.listeners):
            try:
                f(ev)
            except Exception:
                log.exception("listener")

    def _on_node(self, node=None, interface=None):
        if interface is not self.iface or not node:
            return
        v = node_view(node)
        self.store.save_node(v)
        v["member"] = v["num"] in self.store.members() or v["favorite"] or v["num"] == self.me
        self.emit({"type": "node", "node": v})

    def _on_receive(self, packet=None, interface=None):
        if interface is not self.iface or not packet:
            return
        d = packet.get("decoded") or {}
        port = d.get("portnum")
        frm, to = packet.get("from"), packet.get("to", BROADCAST)
        # Del grupo = favorito en la base (CalandriApp marca así a los del grupo) o se lo oyó hablar a todos por
        # el canal privado (índice 0): los ajenos no tienen su clave.
        if d and to == BROADCAST and packet.get("channel", 0) == 0 and frm != self.me and self.store.add_member(frm):
            n = (self.iface.nodesByNum or {}).get(frm)
            if n:
                self._on_node(node=n, interface=self.iface)
        if port == "TEXT_MESSAGE_APP":
            text = d.get("text")
            if text is None:
                return
            hs, hl = packet.get("hopStart"), packet.get("hopLimit")
            m = self.store.add_message(
                pkt_id=packet.get("id"), from_num=frm, to_num=to, channel=packet.get("channel", 0),
                conv=conv_of(frm, to, packet.get("channel", 0), self.me), text=text, dir="in",
                snr=packet.get("rxSnr"), rssi=packet.get("rxRssi"),
                hops=(hs - hl) if hs is not None and hl is not None else None, reply_id=d.get("replyId"),
            )
            if m:
                self.emit({"type": "message", "message": m})
                for f in list(self.on_text):
                    try:
                        f(m)
                    except Exception:
                        log.exception("on_text")
        elif port == "POSITION_APP":
            p = d.get("position") or {}
            lat, lon = p.get("latitude"), p.get("longitude")
            if lat is not None and lon is not None and self.store.add_position(frm, lat, lon, p.get("altitude")):
                self.emit({"type": "position", "node": frm, "lat": lat, "lon": lon, "ts": time.time()})
        elif port == "ROUTING_APP" and d.get("requestId"):
            r = d.get("routing") or {}
            err = r.get("errorReason", "NONE")
            if err != "NONE":
                status = f"error:{err}"
            elif frm == self.me:
                status = "repetido"  # ack implícito: oímos a otro nodo repetirlo
            else:
                status = "entregado"
            m = self.store.set_status(d["requestId"], status, self.me)
            if m:
                self.emit({"type": "status", "message": m})

    # --- enviar ---

    def send(self, conv: str, text: str, reply_id: int | None = None, origin: str = "web") -> dict:
        if not (self.iface and self.connected):
            raise RuntimeError("La base no está conectada")
        text = text.strip()
        if not text:
            raise ValueError("Mensaje vacío")
        if len(text.encode("utf-8")) > MAX_TEXT_BYTES:
            raise ValueError(f"Mensaje largo: máximo {MAX_TEXT_BYTES} bytes")
        kind, _, val = conv.partition(":")
        if kind == "ch":
            to, ch = BROADCAST, int(val)
        elif kind == "dm":
            to, ch = int(val), 0
        else:
            raise ValueError("Conversación inválida")
        pkt = self.iface.sendText(text, destinationId=to, wantAck=True, channelIndex=ch, replyId=reply_id)
        m = self.store.add_message(
            pkt_id=pkt.id, from_num=self.me, to_num=to, channel=ch, conv=conv, text=text, dir="out",
            reply_id=reply_id, status="enviado", origin=origin,
        )
        if m:
            self.emit({"type": "message", "message": m})
        return m
