"""La conexión con el nodo base por USB (librería oficial `meshtastic`), con reconexión sola."""
import logging
import math
import sys
import threading
import time
from typing import Callable

from google.protobuf import json_format
from meshtastic.protobuf import admin_pb2, config_pb2, mesh_pb2, portnums_pb2

from . import group as grp

from meshtastic.serial_interface import SerialInterface
from meshtastic.util import findPorts
from pubsub import pub

from .store import BROADCAST, Store, conv_of

log = logging.getLogger("base.radio")

MAX_TEXT_BYTES = 200  # lo que entra cómodo en un paquete (el máximo del payload es 233)
TRACE_TIMEOUT_S = 90   # "Trazar ruta": como en el MK1, puede tardar hasta 90 s
TRACE_COOLDOWN_S = 30  # una a la vez y con pausa: cada medición ocupa la radio de la zona
ASK_COOLDOWN_S = 60    # "Pedir datos": como mucho una por minuto
CONNECT_TIMEOUT_S = 60  # la librería espera 5 min a un nodo que no termina de conectar: reintentar antes


async def _win_ble_device(address: str):
    from winrt.windows.devices.bluetooth import BluetoothLEDevice
    dev = await BluetoothLEDevice.from_bluetooth_address_async(int(address.replace(":", ""), 16))
    if dev is None:
        raise RuntimeError("Windows no encuentra ese nodo por Bluetooth")
    return dev


async def _win_ble_info(address: str) -> dict:
    dev = await _win_ble_device(address)
    try:
        return {"paired": bool(dev.device_information.pairing.is_paired)}
    finally:
        dev.close()


async def _win_ble_pair(address: str, pin: str) -> str:
    """Emparejar con PIN por la API de Windows (lo mismo que Configuración → Bluetooth, sin el cartel)."""
    from winrt.windows.devices.enumeration import DevicePairingKinds, DevicePairingResultStatus
    dev = await _win_ble_device(address)
    try:
        pairing = dev.device_information.pairing
        if pairing.is_paired:
            return "ya"
        custom = pairing.custom

        def on_request(_sender, args):
            if args.pairing_kind == DevicePairingKinds.PROVIDE_PIN:
                args.accept(pin)
            else:
                args.accept()

        token = custom.add_pairing_requested(on_request)
        try:
            kinds = DevicePairingKinds.PROVIDE_PIN | DevicePairingKinds.CONFIRM_ONLY | DevicePairingKinds.CONFIRM_PIN_MATCH
            res = await custom.pair_async(kinds)
        finally:
            custom.remove_pairing_requested(token)
        st = res.status
        if st in (DevicePairingResultStatus.PAIRED, DevicePairingResultStatus.ALREADY_PAIRED):
            return "ok"
        if st == DevicePairingResultStatus.AUTHENTICATION_FAILURE:
            raise RuntimeError("El PIN no es ese: mirá el que muestra la pantalla del nodo")
        if st in (DevicePairingResultStatus.AUTHENTICATION_TIMEOUT, DevicePairingResultStatus.CONNECTION_REJECTED):
            raise RuntimeError("El nodo no aceptó: puede estar conectado a otro aparato (soltalo de ahí) o tener la lista de emparejados llena")
        raise RuntimeError(f"No se pudo emparejar ({st.name if hasattr(st, 'name') else st})")
    finally:
        dev.close()


async def _win_ble_rssi(address: str) -> int:
    """La señal que Windows tiene del nodo (System.Devices.Aep.SignalStrength), en dBm."""
    from winrt.windows.devices.enumeration import DeviceInformation, DeviceInformationKind
    from winrt.windows.foundation import IPropertyValue
    dev = await _win_ble_device(address)
    try:
        key = "System.Devices.Aep.SignalStrength"
        info = await DeviceInformation.create_from_id_async(dev.device_id, [key], DeviceInformationKind.ASSOCIATION_ENDPOINT)
        if not info.properties.has_key(key):
            raise RuntimeError("Windows no da la señal de este nodo")
        return info.properties.lookup(key).as_(IPropertyValue).get_int32()
    finally:
        dev.close()


MESHTASTIC_SERVICE = "6ba1b218-15a8-461f-9fa8-5dcae273eafd"


async def _win_paired_nodes() -> list[dict]:
    """Nodos Meshtastic emparejados con Windows: los que tienen el servicio de Meshtastic en la lista que
    Windows guardó al emparejar. Primero los que Windows tiene conectados (esos no se anuncian)."""
    import uuid
    from winrt.windows.devices.bluetooth import BluetoothCacheMode, BluetoothConnectionStatus, BluetoothLEDevice
    from winrt.windows.devices.enumeration import DeviceInformation
    infos = await DeviceInformation.find_all_async(BluetoothLEDevice.get_device_selector_from_pairing_state(True), [])
    out = []
    for info in infos:
        dev = await BluetoothLEDevice.from_id_async(info.id)
        if dev is None:
            continue
        try:
            res = await dev.get_gatt_services_for_uuid_async(uuid.UUID(MESHTASTIC_SERVICE), BluetoothCacheMode.CACHED)
            if res is None or res.services is None or len(res.services) == 0:
                if "meshtastic" not in (dev.name or "").lower():
                    continue
            a = "%012X" % dev.bluetooth_address
            out.append({"address": ":".join(a[i:i + 2] for i in range(0, 12, 2)), "name": dev.name or a,
                        "connected": dev.connection_status == BluetoothConnectionStatus.CONNECTED})
        except Exception:
            continue
        finally:
            dev.close()
    return sorted(out, key=lambda d: not d["connected"])


def paired_nodes() -> list[dict]:
    if sys.platform != "win32":
        return []
    import asyncio
    try:
        return asyncio.run(_win_paired_nodes())
    except Exception as e:
        log.debug("No pude leer los emparejados de Windows: %s", e)
        return []


async def _win_ble_unpair(address: str) -> None:
    dev = await _win_ble_device(address)
    try:
        if dev.device_information.pairing.is_paired:
            await dev.device_information.pairing.unpair_async()
    finally:
        dev.close()


def _quiet_close(iface):
    try:
        iface.close()
    except Exception:
        pass


def _ble_interface():
    """BLEInterface de meshtastic, y en Windows una variante que se conecta directo por la dirección.
    Windows se queda conectado a un nodo emparejado aunque la base se cierre, y un nodo conectado no se
    anuncia: la librería lo busca por anuncio, no lo encuentra y no se conecta nunca. Por la dirección,
    Windows lo abre igual (bleak con un BLEDevice no escanea)."""
    from meshtastic.ble_interface import BLEClient, BLEInterface
    if sys.platform != "win32":
        return BLEInterface
    import re
    from bleak.backends.device import BLEDevice

    class WinBLEInterface(BLEInterface):
        def find_device(self, address):
            try:
                return super().find_device(address)
            except BLEInterface.BLEError:
                if address and not re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", address):
                    # Por nombre: si Windows lo tiene emparejado, sacar la dirección de ahí.
                    match = [d for d in paired_nodes() if d["name"].lower() == address.lower()]
                    if match:
                        address = match[0]["address"]
                if address and re.fullmatch(r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}", address):
                    import asyncio
                    if asyncio.run(_win_ble_info(address))["paired"]:
                        log.info("No se anuncia (Windows lo tiene conectado): me conecto por la dirección")
                        return BLEDevice(address.upper(), address, None)
                raise

        def connect(self, address=None):
            device = self.find_device(address)
            # Sin la lista de servicios guardada por Windows: si quedó de antes de emparejar, falta ToRadio.
            client = BLEClient(device, disconnected_callback=lambda _: self.close(),
                               winrt={"use_cached_services": False})
            client.connect()
            client.discover()
            return client

    return WinBLEInterface


def distance_m(lat1, lon1, lat2, lon2) -> float:
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))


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
        "ignored": bool(n.get("isIgnored")),
        "mqtt": bool(n.get("viaMqtt")),
    }



GHOST_STALE_DAYS = 7  # como la app (MeshViewModel.GHOST_STALE_DAYS)

CALANDRIA_PORT = 323  # PRIVATE_APP + 67: identidad Calandria y antenas compartidas (CalandriApp mesh/Calandria.kt)
# PRIVATE_APP + 68: el panel del Calandria MK3 (contrato en el firmware, variants/esp32s3/calandria_mk3/CONTRATO.md).
# Va y viene solo entre la PC y el nodo conectado: nunca sale por radio.
PANEL_PORT = 324
PANEL_PREFIX = "MK3/1;"
PANEL_MAX_BYTES = 233


def panel_check(msg) -> str:
    """El texto listo para mandar al panel, o ValueError con el motivo."""
    if not isinstance(msg, str) or not msg.startswith(PANEL_PREFIX):
        raise ValueError(f"Tiene que empezar con {PANEL_PREFIX}")
    if len(msg.encode("utf-8")) > PANEL_MAX_BYTES:
        raise ValueError(f"Muy largo: el máximo son {PANEL_MAX_BYTES} bytes")
    return msg


def panel_text(payload) -> str | None:
    """El texto de un paquete del panel (bytes, o base64 si vino como dict de protobuf)."""
    if isinstance(payload, str):
        import base64
        try:
            payload = base64.b64decode(payload)
        except ValueError:
            return None
    try:
        return bytes(payload).decode("utf-8")
    except (TypeError, UnicodeDecodeError):
        return None


def antenna_text(a: dict) -> str:
    def num(v):
        v = float(v)
        return str(int(v)) if v == int(v) else f"{v:.1f}"
    return "CALANDRIA/1;ant=" + ",".join([num(a.get("gainDbi", 2)), num(a.get("heightM", 1.5)), num(a.get("cableDb", 0)),
                                         str(int(a.get("txDbm", 22))), "1" if a.get("gpsHeight") else "0"])


def parse_antenna(payload) -> dict | None:
    """La antena de un "CALANDRIA/1;ant=…", o None si no es eso o trae valores imposibles."""
    try:
        s = bytes(payload).decode("utf-8")
    except (UnicodeDecodeError, TypeError, ValueError):
        return None
    parts = s.split(";")
    if not parts or not parts[0].startswith("CALANDRIA/"):
        return None
    f = next((p[4:] for p in parts[1:] if p.startswith("ant=")), None)
    if f is None:
        return None
    v = f.split(",")
    try:
        gain, height, cable, tx = float(v[0]), float(v[1]), float(v[2]), int(v[3])
    except (IndexError, ValueError):
        return None
    if not (-10 <= gain <= 30 and 0 <= height <= 500 and 0 <= cable <= 30 and 1 <= tx <= 30):
        return None
    return {"gainDbi": gain, "heightM": height, "cableDb": cable, "txDbm": tx, "gpsHeight": len(v) > 4 and v[4] == "1"}

class Radio:
    def __init__(self, store: Store, port: str | None, ble: str | None = None, prefer: dict | None = None):
        self.store = store
        self.port = port
        self.ble = ble  # nombre o dirección Bluetooth del nodo (en vez de USB)
        self._ble_address = None
        # El nodo de la última vez: en automático se prueba primero, pero si no está se busca otro.
        self.prefer = {k: v for k, v in (prefer or {}).items() if k in ("port", "ble") and v}
        self._fails = 0
        self.auto_now = None  # en automático: a qué se conectó (USB COM4, Bluetooth MC1B_dac0…)
        self.iface: SerialInterface | None = None
        self.me: int | None = None
        self.connected = False
        self.connected_at = 0.0
        self.ble_rssi = None  # señal del Bluetooth con el nodo (dBm), solo en Mac
        self.last_rx = 0.0  # cuándo llegó lo último del nodo (para el vigilante)
        self.listeners: list[Callable[[dict], None]] = []
        self.on_text: list[Callable[[dict], None]] = []  # para el bot: cada mensaje de texto nuevo que llega
        # Panel MK3: la base solo transporta entre Vlad y el nodo. Se activa cuando el nodo saluda (ev=hola).
        self.mk3 = False
        self.mk3_hola: float | None = None
        self.panel_clients = 0  # cuántos escuchan los eventos (Vlad); lo lleva base/panel.py
        self.on_panel: list[Callable[[dict], None]] = []  # {"type": "evento", "texto"} y {"type": "conexion", ...}
        self._lost = threading.Event()
        self.trace = {"node": None, "state": None, "sent": 0.0, "result": None}  # la última "Trazar ruta"
        self.asked: dict[int, float] = {}
        pub.subscribe(self._on_receive, "meshtastic.receive")
        pub.subscribe(self._on_node, "meshtastic.node.updated")
        pub.subscribe(self._on_lost, "meshtastic.connection.lost")

    # --- conexión ---

    def start(self):
        threading.Thread(target=self._loop, name="radio", daemon=True).start()

    # --- con qué nodo se conecta (USB o Bluetooth), elegible desde la página ---

    def link(self) -> dict:
        now = (f"Bluetooth {self.ble}" if self.ble else self.port) or "Automático: USB o Bluetooth emparejado"
        if not self.ble and not self.port and self.auto_now:
            now += f" (ahora {self.auto_now})"
        return {"port": self.port, "ble": self.ble, "connected": self.connected, "now": now}

    @staticmethod
    def scan_usb() -> list[dict]:
        from serial.tools import list_ports
        out = []
        for p in list_ports.comports():
            if p.vid is None:
                continue  # puertos internos de la PC (COM1…), no son nodos
            out.append({"port": p.device, "name": p.description or p.device, "serial": p.serial_number or ""})
        return out

    @staticmethod
    def scan_ble(secs: float = 6) -> list[dict]:
        import asyncio
        from bleak import BleakScanner
        SERVICE = "6ba1b218-15a8-461f-9fa8-5dcae273eafd"

        async def go():
            found = await BleakScanner.discover(secs, return_adv=True)
            return [{"address": d.address, "name": d.name or adv.local_name or d.address, "rssi": adv.rssi}
                    for d, adv in found.values() if SERVICE in [u.lower() for u in adv.service_uuids]]
        out = sorted(asyncio.run(go()), key=lambda x: -(x["rssi"] or -999))
        if sys.platform == "win32":
            for d in out:
                try:
                    d["paired"] = asyncio.run(_win_ble_info(d["address"]))["paired"]
                except Exception:
                    d["paired"] = None
            # Los emparejados que Windows tiene conectados no se anuncian: sumarlos igual.
            seen = {d["address"].upper() for d in out}
            out += [{"address": d["address"], "name": d["name"], "rssi": None, "paired": True}
                    for d in paired_nodes() if d["address"].upper() not in seen]
        return out

    @staticmethod
    def pair_ble(address: str, pin: str) -> str:
        """Emparejar el nodo con la PC usando su PIN, como hace la app. En Windows lo hace la base (bleak
        solo empareja sin PIN); en Mac el sistema muestra su propio cartel al conectar."""
        if sys.platform != "win32":
            return "sistema"
        import asyncio
        return asyncio.run(_win_ble_pair(address, pin))

    @staticmethod
    def unpair_ble(address: str) -> None:
        """Olvidar el emparejamiento (sirve cuando quedó viejo o trabado)."""
        if sys.platform != "win32":
            raise RuntimeError("En Mac se olvida desde Ajustes del Sistema → Bluetooth")
        import asyncio
        asyncio.run(_win_ble_unpair(address))

    def set_link(self, port: str | None, ble: str | None):
        """Cambiar de nodo sin reiniciar el programa: se suelta el actual (avisándole) y se conecta al nuevo."""
        self.port, self.ble = (port or None), (ble or None)
        if self.port or self.ble:
            self.prefer = {"port": self.port, "ble": self.ble}
        self._fails = 0
        if self.iface is not None:
            iface, self.iface, self.connected = self.iface, None, False
            threading.Thread(target=iface.close, daemon=True).start()
        self._lost.set()  # el bucle de conexión arranca de nuevo con el nodo elegido
        self.emit({"type": "state", "state": self.state()})

    def close(self):
        """Al cerrar el programa: avisarle al nodo que nos vamos. Si no, el firmware sigue mandando todo
        por el USB durante 15 minutos (SerialConsole.cpp) y un celular que se conecte por Bluetooth a ese
        nodo no recibe nada mientras tanto."""
        iface, self.iface, self.connected = self.iface, None, False
        if iface is None:
            return
        t = threading.Thread(target=iface.close, daemon=True)
        t.start()
        t.join(3)
        log.info("Desconectado del nodo")

    def _pick(self):
        """A qué conectarse. Lo elegido a mano manda; si no, como el celular: el nodo que haya. Primero
        USB, después un nodo Meshtastic emparejado con Windows (el que Windows tenga conectado primero)."""
        if self.ble:
            return None, self.ble, self.ble
        if self.port:
            return self.port, None, self.port
        cands = [(p, None, f"USB {p}") for p in findPorts(True)]
        cands += [(None, d["address"], f"Bluetooth {d['name']}") for d in paired_nodes()]
        if self.prefer.get("port") and self.prefer["port"] in [c[0] for c in cands]:
            cands.sort(key=lambda c: c[0] != self.prefer["port"])
        elif self.prefer.get("ble"):
            want = self.prefer["ble"].lower()
            cands.sort(key=lambda c: not (c[1] and (c[1].lower() == want or c[2].lower() == f"bluetooth {want}")))
        if not cands:
            return None, None, None
        return cands[self._fails % len(cands)]  # si uno falla, la próxima vez prueba el siguiente

    def _loop(self):
        quiet = 0
        while True:
            try:
                port, ble, label = self._pick()
            except Exception as e:  # que un error al buscar no deje la base sin conexión para siempre
                log.warning("Error buscando el nodo (%s); reintento en 10 s", e)
                time.sleep(10)
                continue
            if port is None and ble is None:
                if quiet % 6 == 0:  # no llenar el registro: avisar cada minuto
                    log.warning("No encuentro ningún nodo (ni por USB ni emparejado por Bluetooth); sigo buscando")
                quiet += 1
                time.sleep(10)
                continue
            quiet = 0
            auto = not self.ble and not self.port
            try:
                log.info("Conectando a %s…", f"Bluetooth {ble}" if ble and not auto else label)
                self._lost.clear()
                self.mk3, self.mk3_hola = False, None
                if ble:
                    self.iface = _ble_interface()(ble, timeout=CONNECT_TIMEOUT_S)
                else:
                    self.iface = SerialInterface(port, timeout=CONNECT_TIMEOUT_S)
                self.auto_now = label if auto else None
                self._ble_address = ble
                self._watch(self.iface)
                info = self.iface.getMyNodeInfo() or {}
                self.me = info.get("num")
                self.connected = True
                self._fails = 0
                self._panel_emit({"type": "conexion", "conectado": True, "mk3": self.mk3})
                if not self.mk3:
                    # El ev=hola sale 3 s después de abrir la conexión y, por Bluetooth, la base tarda más en
                    # terminar de conectarse: se pierde. Un ping lo resuelve: un MK3 contesta ev=pong.
                    try:
                        self.iface.sendData(f"{PANEL_PREFIX}t=ping".encode(), destinationId=self.me,
                                            portNum=PANEL_PORT, wantAck=False)
                    except Exception as e:
                        log.debug("Ping al panel: %s", e)
                self.connected_at = time.time()
                log.info("Conectado: %s", (info.get("user") or {}).get("longName"))
                self._connected_at = time.time()
                for n in (self.iface.nodes or {}).values():
                    self.store.save_node(node_view(n))
                self.emit({"type": "state", "state": self.state()})
                if ble:
                    threading.Thread(target=self._ble_rssi_loop, args=(self.iface,), daemon=True).start()
                threading.Thread(target=self._watchdog, args=(self.iface,), daemon=True).start()
                threading.Timer(10, self._share_quiet).start()
                self._lost.wait()
            except Exception as e:  # puerto ocupado, nodo reiniciándose…
                log.warning("Sin conexión (%s); reintento en 5 s", e)
                self._fails += 1
            was, had = self.mk3, self.connected
            self.connected = False
            self.ble_rssi = None
            self.mk3, self.mk3_hola = False, None
            if had:
                self._panel_emit({"type": "conexion", "conectado": False, "mk3": False})
            if was:
                log.info("Panel MK3: desconectado")
            self.emit({"type": "state", "state": self.state()})
            if self.iface:
                # Con el Bluetooth muerto, close() puede no volver nunca (espera al enlace): no trabar
                # la reconexión por eso.
                t = threading.Thread(target=_quiet_close, args=(self.iface,), daemon=True)
                t.start()
                t.join(5)
            self.iface = None
            time.sleep(5)

    def _watch(self, iface):
        """Anota cuándo llegó lo último del nodo (cualquier cosa, no solo paquetes de la red)."""
        self.last_rx = time.time()
        orig = iface._handleFromRadio

        def handle(b):
            self.last_rx = time.time()
            return orig(b)
        iface._handleFromRadio = handle

    def _watchdog(self, iface):
        """Si el nodo se reinicia sin que se corte el USB (el MK1 y otras placas con USB nativo) o el
        Bluetooth queda colgado, la conexión sigue "abierta" pero muerta. Si hace
        30 s que no llega nada, se le pregunta algo que siempre contesta (por el cable, sin usar la radio); sin
        respuesta en 20 s, se reconecta."""
        while iface is self.iface and not self._lost.is_set():
            time.sleep(10)
            if iface is not self.iface or self._lost.is_set():
                return
            if time.time() - self.last_rx < 30:
                continue
            asked = time.time()

            def ping():
                try:
                    p = admin_pb2.AdminMessage()
                    p.get_device_metadata_request = True
                    iface.localNode._sendAdmin(p, wantResponse=True, onResponse=lambda _p: None)
                except Exception as e:
                    log.debug("ping: %s", e)
            threading.Thread(target=ping, daemon=True).start()
            for _ in range(20):
                time.sleep(1)
                if self.last_rx > asked:
                    break
            if self.last_rx <= asked and iface is self.iface:
                log.warning("El nodo no contesta (¿se reinició?): reconecto")
                self._lost.set()
                return

    def _reconnect_soon(self, secs: float):
        """Después de pedirle algo que lo reinicia: no esperar al vigilante, reconectar ya. Desde este
        momento la base figura desconectada, así nada se manda a un nodo que se está reiniciando."""
        iface = self.iface
        self.connected = False
        self.emit({"type": "state", "state": self.state()})

        def go():
            time.sleep(secs)
            if iface is self.iface:
                log.info("El nodo se está reiniciando: reconecto")
                self._lost.set()
        threading.Thread(target=go, daemon=True).start()

    def _ble_rssi_loop(self, iface):
        """La señal del Bluetooth con el nodo, cada 4 s, para saber hasta dónde se puede alejar.
        En Mac la da CoreBluetooth con el enlace abierto; en Windows, la propiedad SignalStrength del
        dispositivo; en Linux no hay cómo."""
        backend = getattr(getattr(getattr(iface, "client", None), "bleak_client", None), "_backend", None)
        if sys.platform == "win32" and self._ble_address and not hasattr(backend, "get_rssi"):
            import asyncio
            address = getattr(backend, "address", None) or self._ble_address

            class _Win:
                @staticmethod
                def get_rssi():
                    return _win_ble_rssi(address)
            backend = _Win
            reader = lambda: asyncio.run(_win_ble_rssi(address))  # noqa: E731
        else:
            reader = None
        if not hasattr(backend, "get_rssi"):
            log.info("Señal del Bluetooth: este sistema no la da (%s)", type(backend).__name__)
            return
        said = False
        while iface is self.iface and self.connected:
            try:
                v = int(reader() if reader else iface.client.async_await(backend.get_rssi(), timeout=5))
                if not said:
                    log.info("Señal del Bluetooth: %d dBm", v)
                    said = True
            except Exception as e:
                v = None
                if not said:
                    log.warning("Señal del Bluetooth: no se pudo leer (%r)", e)
                    said = True
            if v != self.ble_rssi:
                self.ble_rssi = v
                self.emit({"type": "ble", "rssi": v})
            time.sleep(4)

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
                    out.append({"index": c.index, "name": name, "primary": c.role == 1, "public": public,
                                "group": grp.is_private(c.settings)})
        return out

    def state(self) -> dict:
        me = None
        if self.iface and self.me is not None:
            n = (self.iface.nodesByNum or {}).get(self.me)
            me = node_view(n) if n else {"num": self.me}
        return {"connected": self.connected, "me": me, "channels": self.channels(), "bleRssi": self.ble_rssi,
                "panel": {"mk3": self.mk3, "clientes": self.panel_clients}}

    def _groups(self) -> list[tuple[int, str]]:
        """(índice, huella) de cada canal privado (grupo) de la base."""
        if not (self.iface and self.iface.localNode):
            return []
        return [(c.index, grp.fingerprint(c.settings)) for c in self.iface.localNode.channels or []
                if c.role and grp.is_private(c.settings)]

    def _membership(self):
        """Para marcar a cada nodo: qué grupos tiene (índices) y si es del grupo."""
        groups = self._groups()
        gm = self.store.group_members()
        legacy = self.store.members()  # hasta la 0.1: oídos por el canal 0, sin huella
        primary_fp = next((fp for i, fp in groups if i == 0), None)

        def mark(n: dict):
            num = n["num"]
            idx = [i for i, fp in groups if num in gm.get(fp, ()) or (fp == primary_fp and num in legacy)]
            n["groups"] = idx
            n["member"] = bool(idx) or n["favorite"] or num == self.me
        return mark

    def nodes(self) -> list[dict]:
        if self.iface and self.iface.nodes:
            out = [node_view(n) for n in self.iface.nodes.values()]
        else:
            out = self.store.saved_nodes()
        mark = self._membership()
        for n in out:
            mark(n)
        return out

    # --- eventos ---

    # --- panel del Calandria MK3 (puerto 324): la base transporta, Vlad decide ---

    def _panel_emit(self, ev: dict):
        for f in list(self.on_panel):
            try:
                f(ev)
            except Exception:
                log.exception("on_panel")

    def _panel_event(self, text: str | None):
        if not text or not text.startswith(PANEL_PREFIX):
            return
        fields = dict(kv.split("=", 1) for kv in text[len(PANEL_PREFIX):].split(";") if "=" in kv)
        ev = fields.get("ev")
        if ev in ("hola", "pong"):  # hola al conectar o despertar; pong si el hola se perdió (ver _loop)
            first = not self.mk3
            self.mk3 = True
            if ev == "hola":
                self.mk3_hola = time.time()
            if first:
                log.info("Panel MK3: el nodo es un MK3 (%s)", fields.get("motivo") or ev)
                self._panel_emit({"type": "conexion", "conectado": True, "mk3": True})
                self.emit({"type": "state", "state": self.state()})
        if self.mk3:
            self._panel_emit({"type": "evento", "texto": text})

    def panel_state(self) -> dict:
        return {"mk3": self.mk3, "conectado": self.connected, "ultimo_hola": self.mk3_hola}

    def send_panel(self, msg) -> None:
        """Una orden para el panel, tal cual la armó Vlad. Va al propio nodo, que no la transmite por radio."""
        msg = panel_check(msg)
        iface = self.iface
        if not (iface and self.connected and self.me is not None):
            raise RuntimeError("No hay nodo conectado")
        if not self.mk3:
            raise RuntimeError("El nodo conectado no es un MK3 (no saludó por el panel)")
        iface.sendData(msg.encode("utf-8"), destinationId=self.me, portNum=PANEL_PORT, wantAck=False)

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
        self._membership()(v)
        self.emit({"type": "node", "node": v})

    # --- antena compartida con el grupo (como CalandriApp, mesh/Calandria.kt) ---
    def share_my_antenna(self, force: bool = False):
        """La antena de la base al grupo: al guardarla y al conectar si cambió o pasaron 12 h. Broadcast por el
        primario (el canal privado del grupo): CALANDRIA/1;ant=<dBi>,<m>,<cable dB>,<dBm>,<gps 0/1>."""
        if not (self.iface and self.connected and self.me is not None):
            return
        a = self.store.antennas().get(self.me)
        if not a:
            return
        text = antenna_text(a)
        last = getattr(self, "_ant_sent", (0.0, ""))
        if not force and last[1] == text and time.time() - last[0] < 12 * 3600:
            return
        self.iface.sendData(text.encode(), destinationId=BROADCAST, portNum=CALANDRIA_PORT, channelIndex=0, wantAck=False)
        self._ant_sent = (time.time(), text)
        log.info("Antena de la base al grupo: %s", text)

    def _share_quiet(self):
        try:
            self.share_my_antenna()
        except Exception as e:
            log.warning("No pude mandar la antena: %s", e)

    def _on_receive(self, packet=None, interface=None):
        if interface is not self.iface or not packet:
            return
        d = packet.get("decoded") or {}
        port = d.get("portnum")
        frm, to = packet.get("from"), packet.get("to", BROADCAST)
        if port in (PANEL_PORT, str(PANEL_PORT)):
            # Ni chat, ni nodos, ni grupo: solo el panel. Y solo lo que manda el propio nodo (el MK3).
            if frm == self.me and frm is not None:
                self._panel_event(panel_text(d.get("payload") or b""))
            return
        self._measure(packet, frm)
        # La librería solo carga "visto por última vez" al conectar: después no lo toca. Como en la app, cada
        # paquete lo actualiza (y los saltos), así la lista se reordena sola con los últimos oídos arriba.
        # Sin rxTime (nodo sin hora) se usa la de la PC, salvo los primeros segundos después de conectar, que
        # llegan los paquetes que el nodo tenía guardados.
        rx = packet.get("rxTime")
        if frm is not None and frm != self.me and (rx or time.time() - getattr(self, "_connected_at", 0) > 15):
            n = (self.iface.nodesByNum or {}).get(frm)
            if n is not None:
                t = int(rx) if rx else int(time.time())
                if t >= (n.get("lastHeard") or 0):
                    n["lastHeard"] = t
                    hs, hl = packet.get("hopStart"), packet.get("hopLimit", 0)  # el 0 no viene en el dict
                    if hs and hl is not None and hs >= hl:
                        n["hopsAway"] = hs - hl
                    # SNR de un paquete repetido es del repetidor: solo si llegó directo.
                    if n.get("hopsAway") == 0 and packet.get("rxSnr") is not None:
                        n["snr"] = packet.get("rxSnr")
                    self._on_node(node=n, interface=self.iface)
        # Del grupo = favorito en la base (CalandriApp marca así a los del grupo) o se lo oyó hablar a todos por
        # un canal privado: los ajenos no tienen su clave. Cada grupo anota a los suyos.
        # No con los que el nodo tenía guardados y entrega al conectar: pudo oírlos con otros canales (recién
        # reseteado el primario es LongFast), y el índice que traen ya no es el de ahora.
        ch = packet.get("channel", 0)
        fp = next((f for i, f in self._groups() if i == ch), None)
        settled = time.time() - getattr(self, "_connected_at", 0) > 15
        if d and to == BROADCAST and fp and settled and frm != self.me and self.store.add_group_member(frm, fp):
            log.info("Del grupo (oído por el canal %s, %s): %s", ch, port, frm)
            n = (self.iface.nodesByNum or {}).get(frm)
            if n:
                self._on_node(node=n, interface=self.iface)
        if port in (CALANDRIA_PORT, str(CALANDRIA_PORT)):
            a = parse_antenna(d.get("payload") or b"")
            # Solo por el primario (el canal del grupo) y de otro nodo: la de la base se carga acá.
            if a and frm not in (None, self.me) and packet.get("channel", 0) == 0 and self.store.set_shared_antenna(frm, a):
                self.emit({"type": "antennas"})
            return
        if port == "TEXT_MESSAGE_APP":
            text = d.get("text")
            if text is None:
                return
            hs, hl = packet.get("hopStart"), packet.get("hopLimit", 0)  # el 0 no viene en el dict
            m = self.store.add_message(
                pkt_id=packet.get("id"), from_num=frm, to_num=to, channel=packet.get("channel", 0),
                conv=conv_of(frm, to, packet.get("channel", 0), self.me), text=text, dir="in",
                snr=packet.get("rxSnr"), rssi=packet.get("rxRssi"),
                hops=(hs - hl) if hs is not None and hl is not None else None, reply_id=d.get("replyId"),
            )
            if m:
                self.emit({"type": "message", "message": m})
                # Para el reporte de señal del bot (no se guardan): con cuántos saltos salió y el último byte
                # del nodo que lo repitió por última vez (relay_node, firmware 2.6+).
                m = {**m, "hop_start": hs, "relay": packet.get("relayNode")}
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
        elif port == "WAYPOINT_APP":
            w = d.get("waypoint") or {}
            if w.get("id"):
                lat, lon = w.get("latitudeI"), w.get("longitudeI")
                exp = w.get("expire", 0)
                if lat is None or lon is None or (exp and exp < time.time()):  # sin posición o vencido = lo borraron
                    self.store.delete_waypoint(w["id"])
                else:
                    self.store.save_waypoint(w["id"], frm, {
                        "name": w.get("name", ""), "description": w.get("description", ""),
                        "lat": lat / 1e7, "lon": lon / 1e7, "icon": w.get("icon", 0), "expire": w.get("expire", 0),
                        "channel": packet.get("channel", 0)})
                self.emit({"type": "waypoints", "waypoints": self.store.waypoints()})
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

    def _measure(self, packet: dict, frm: int):
        """Paquete DIRECTO (sin repetidores) de alguien con posición de hace menos de 15 min: una medición
        real de señal, como el MED de la app. La base está quieta, así que su posición es la de siempre."""
        hs, hl, rssi, snr = packet.get("hopStart"), packet.get("hopLimit"), packet.get("rxRssi"), packet.get("rxSnr")
        if hs is None or hl is None or hs != hl or rssi is None or snr is None or frm == self.me:
            return
        me = (self.iface.nodesByNum or {}).get(self.me) or {}
        mp = me.get("position") or {}
        if mp.get("latitude") is None:
            return
        last = self.store.track(frm, time.time() - 15 * 60)
        if not last:
            return
        p = last[-1]
        dist = distance_m(mp["latitude"], mp["longitude"], p["lat"], p["lon"])
        if dist < 150:  # más cerca, el GPS erra más que la distancia
            return
        m = self.store.add_measurement(frm, p["lat"], p["lon"], dist, int(rssi), float(snr))
        if m:
            self.emit({"type": "measurement", "measurement": m})

    # --- acciones sobre un nodo (las mismas de la ficha de la app y del MK1) ---

    def trace_to(self, num: int) -> dict:
        """Trazar ruta: un traceroute. Uno a la vez, con pausa, solo cuando alguien lo pide."""
        if not (self.iface and self.connected):
            raise RuntimeError("La base no está conectada")
        now = time.time()
        t = self.trace
        if t["state"] == "pending" and now - t["sent"] < TRACE_TIMEOUT_S:
            raise ValueError("Ya hay una medición en curso")
        if now - t["sent"] < TRACE_COOLDOWN_S:
            raise ValueError(f"Esperá {int(TRACE_COOLDOWN_S - (now - t['sent'])) + 1} s para medir otra vez")
        hop = self.iface.localNode.localConfig.lora.hop_limit or 3
        self.trace = {"node": num, "state": "pending", "sent": now, "result": None}

        def on_response(p: dict):
            d = p.get("decoded") or {}
            r = d.get("traceroute") or {}
            r.pop("raw", None)
            self.trace.update(state="done", result={
                "route": r.get("route", []), "snrTowards": r.get("snrTowards", []),
                "routeBack": r.get("routeBack", []), "snrBack": r.get("snrBack", []), "rxSnr": p.get("rxSnr")})
            self.emit({"type": "trace", "trace": self.trace_view()})

        self.iface.sendData(mesh_pb2.RouteDiscovery().SerializeToString(), destinationId=num,
                            portNum=portnums_pb2.PortNum.TRACEROUTE_APP, wantResponse=True,
                            onResponse=on_response, hopLimit=hop)

        def timeout(sent=now):
            time.sleep(TRACE_TIMEOUT_S)
            if self.trace["sent"] == sent and self.trace["state"] == "pending":
                self.trace["state"] = "failed"
                self.emit({"type": "trace", "trace": self.trace_view()})

        threading.Thread(target=timeout, daemon=True).start()
        view = self.trace_view()
        self.emit({"type": "trace", "trace": view})
        return view

    def trace_view(self) -> dict:
        t = self.trace
        return {"node": t["node"], "state": t["state"], "sent": t["sent"], "result": t["result"], "me": self.me}

    def ask_info(self, num: int):
        """Pedir datos: le mandamos nuestra ficha pidiendo respuesta, y contesta con la suya (nombre, rol, clave)."""
        if not (self.iface and self.connected):
            raise RuntimeError("La base no está conectada")
        now = time.time()
        if now - self.asked.get(num, 0) < ASK_COOLDOWN_S:
            raise ValueError("Ya se pidió hace menos de un minuto")
        mine = ((self.iface.nodesByNum or {}).get(self.me) or {}).get("user") or {}
        user = mesh_pb2.User()
        json_format.ParseDict({k: v for k, v in mine.items() if k != "raw"}, user, ignore_unknown_fields=True)
        self.iface.sendData(user.SerializeToString(), destinationId=num, portNum=portnums_pb2.PortNum.NODEINFO_APP,
                            wantResponse=True)
        self.asked[num] = now

    def set_favorite(self, num: int, on: bool):
        if not (self.iface and self.connected):
            raise RuntimeError("La base no está conectada")
        (self.iface.localNode.setFavorite if on else self.iface.localNode.removeFavorite)(num)
        n = (self.iface.nodesByNum or {}).get(num)
        if n is not None:
            n["isFavorite"] = on
            self._on_node(node=n, interface=self.iface)

    def forget(self, num: int):
        """Olvidar: el nodo conectado lo borra de su lista. Si sigue activo, vuelve cuando transmita."""
        if not (self.iface and self.connected):
            raise RuntimeError("La base no está conectada")
        if num == self.me:
            raise ValueError("No se puede olvidar la base")
        self.iface.localNode.removeNode(num)
        n = (self.iface.nodesByNum or {}).pop(num, None)
        if n and (n.get("user") or {}).get("id"):
            (self.iface.nodes or {}).pop(n["user"]["id"], None)
        self.emit({"type": "forget", "node": num})

    def ghosts(self, now: float | None = None) -> list[dict]:
        """
        Posibles fantasmas, con el mismo criterio que CalandriApp: otro nodo con el mismo nombre largo
        se oyó más recientemente (reflasheo o cambio de placa: cambia el número y el viejo queda), o no
        se oye hace más de GHOST_STALE_DAYS días. Nunca la base, ni favoritos ni ignorados (un ignorado
        borrado vuelve sin estar ignorado).
        """
        now = now or time.time()
        every = self.nodes()
        all_ = [n for n in every if n.get("num") != self.me and not n.get("favorite") and not n.get("ignored")]
        out = {}
        for n in all_:
            heard = n.get("lastHeard") or 0
            name = n.get("long") or ""
            newer = [o for o in every if o.get("num") != n["num"] and name and o.get("long") == name
                     and (o.get("lastHeard") or 0) > heard]
            if newer:
                out[n["num"]] = {**n, "why": "repetido"}
            elif heard > 0 and now - heard > GHOST_STALE_DAYS * 86400:
                out[n["num"]] = {**n, "why": "viejo"}
        return list(out.values())

    def forget_ghosts(self, nums: list[int]) -> int:
        """Olvida los pedidos que sigan siendo fantasmas (la lista pudo cambiar desde que se mostró)."""
        if not (self.iface and self.connected):
            raise RuntimeError("La base no está conectada")
        ok = {g["num"] for g in self.ghosts()}
        done = 0
        for num in nums:
            if num in ok:
                self.forget(num)
                done += 1
                time.sleep(0.2)
        return done

    # --- la radio del nodo ---

    def lora(self) -> dict:
        if not (self.iface and self.iface.localNode):
            return {}
        l = self.iface.localNode.localConfig.lora
        LoRa = config_pb2.Config.LoRaConfig
        return {"region": LoRa.RegionCode.Name(l.region), "preset": LoRa.ModemPreset.Name(l.modem_preset),
                "slot": l.channel_num, "hopLimit": l.hop_limit, "txEnabled": l.tx_enabled, "txPower": l.tx_power,
                "freqMHz": grp.frequency_mhz(l)}

    def role(self) -> str:
        if not (self.iface and self.iface.localNode):
            return ""
        return config_pb2.Config.DeviceConfig.Role.Name(self.iface.localNode.localConfig.device.role)

    def _need(self):
        if not (self.iface and self.connected):
            raise RuntimeError("La base no está conectada")
        return self.iface.localNode

    def _run(self, f, timeout: float = 20):
        """Llamadas de la librería que esperan al nodo (y algunas cortan el programa si fallan)."""
        out: dict = {}

        def go():
            try:
                out["v"] = f()
            except SystemExit as e:
                out["e"] = RuntimeError(str(e) or "El nodo no aceptó el cambio")
            except Exception as e:
                out["e"] = e
        t = threading.Thread(target=go, daemon=True)
        t.start()
        t.join(timeout)
        if t.is_alive():
            raise RuntimeError("El nodo no contestó a tiempo")
        if "e" in out:
            raise out["e"]
        return out.get("v")

    # --- mensajes rápidos (canned messages del nodo, como los chips de la app) ---

    def canned(self) -> list[str]:
        node = self._need()
        if getattr(self, "_canned", None) is None:
            s = self._run(node.get_canned_message, 30) or ""
            self._canned = [m for m in s.split("|") if m.strip()]
        return self._canned

    def set_canned(self, messages: list[str]):
        node = self._need()
        msgs = [m.strip().replace("|", "/") for m in messages if m.strip()]
        joined = "|".join(msgs)
        if len(joined) > 200:
            raise ValueError("Entre todos tienen que sumar menos de 200 letras")
        node.cannedPluginMessage = None
        self._run(lambda: node.set_canned_message(joined))
        self._canned = msgs

    # --- waypoints ---

    def send_waypoint(self, name: str, description: str, lat: float, lon: float, icon: int, expire_h: float,
                      channel: int = 0) -> dict:
        self._need()
        name, description = name.strip()[:29], description.strip()[:99]
        if not name:
            raise ValueError("Falta el nombre")
        expire = int(time.time() + expire_h * 3600) if expire_h > 0 else 0
        p = self.iface.sendWaypoint(name, description, icon or 0x1F4CD, expire, latitude=lat, longitude=lon,
                                    channelIndex=channel)
        wid = getattr(p.decoded, "waypoint", None)
        w = mesh_pb2.Waypoint()
        try:
            w.ParseFromString(p.decoded.payload)
            wid = w.id
        except Exception:
            wid = p.id
        self.store.save_waypoint(wid, self.me, {"name": name, "description": description, "lat": lat, "lon": lon,
                                                "icon": icon or 0x1F4CD, "expire": expire, "channel": channel})
        self.emit({"type": "waypoints", "waypoints": self.store.waypoints()})
        return {"id": wid}

    def delete_waypoint(self, wid: int):
        self._need()
        w = next((w for w in self.store.waypoints() if w["id"] == wid), None)
        if w:
            # Como la app oficial y CalandriApp: el mismo waypoint con vencimiento en el pasado (expire = 1).
            # deleteWaypoint() de la librería lo manda sin posición y con expire = 0, y no todos lo toman.
            self.iface.sendWaypoint(w.get("name", ""), w.get("description", ""), w.get("icon") or 0x1F4CD, 1,
                                    waypoint_id=wid, latitude=w["lat"], longitude=w["lon"],
                                    channelIndex=w.get("channel", 0))
        else:
            self.iface.deleteWaypoint(wid)
        self.store.delete_waypoint(wid)
        self.emit({"type": "waypoints", "waypoints": self.store.waypoints()})

    # --- el grupo y la base (como la pestaña Grupo de la app) ---

    def group(self) -> dict:
        node = self._need()
        from meshtastic.protobuf import apponly_pb2, channel_pb2
        cs = apponly_pb2.ChannelSet()
        for c in node.channels or []:
            if c.role in (channel_pb2.Channel.Role.PRIMARY, channel_pb2.Channel.Role.SECONDARY):
                cs.settings.append(c.settings)
        cs.lora_config.CopyFrom(node.localConfig.lora)
        primary = cs.settings[0] if len(cs.settings) else None
        gm = self.store.group_members()
        groups = []
        for c in node.channels or []:
            if c.role and grp.is_private(c.settings):
                fp = grp.fingerprint(c.settings)
                legacy = self.store.members() if c.index == 0 else set()  # anotados antes de la 0.2
                groups.append({"index": c.index, "name": c.settings.name, "primary": c.index == 0,
                               "members": len((gm.get(fp, set()) | legacy) - {self.me}),
                               "url": grp.to_url(grp.single_group_set(node, c.index))})
        return {"name": primary.name if primary else "", "private": bool(primary and grp.is_private(primary)),
                "url": grp.to_url(cs), "channels": grp.describe(cs), "lora": self.lora(), "role": self.role(),
                "groups": groups, "me": self.state().get("me")}

    def check_group(self, url: str) -> dict:
        """Antes de aplicar un link: si se puede sumar a los grupos que hay, o solo reemplazar."""
        cs = grp.from_url(url)
        if cs is None:
            raise ValueError("Ese link no es un grupo de Meshtastic.")
        node = self._need()
        have = {fp for _, fp in self._groups()}
        new = [s.name for s in cs.settings if grp.is_private(s) and grp.fingerprint(s) not in have]
        return {"channels": grp.describe(cs), "new": new, "hasGroups": bool(have),
                "clash": grp.radio_clash(cs, node.localConfig.lora)}

    def add_group(self, url: str):
        cs = grp.from_url(url)
        if cs is None:
            raise ValueError("Ese link no es un grupo de Meshtastic.")
        node = self._need()
        clash = grp.radio_clash(cs, node.localConfig.lora)
        if clash:
            raise ValueError(f"Ese grupo usa otra radio ({clash}): no se puede sumar, solo reemplazar.")
        self._run(lambda: grp.add(node, cs), 40)
        self._verify_channels()

    def add_new_group(self, name: str):
        name = name.strip()
        if not name or len(name.encode()) > grp.MAX_NAME:
            raise ValueError(f"Nombre de 1 a {grp.MAX_NAME} letras")
        node = self._need()
        self._run(lambda: grp.add(node, grp.create(name, node.localConfig.lora)), 40)
        self._verify_channels()

    def make_primary(self, index: int):
        node = self._need()
        self._run(lambda: grp.swap(node, 0, index), 40)
        self.store.swap_channels(0, index)
        self._verify_channels()

    def leave_group(self, index: int):
        node = self._need()
        target = index
        if index == 0:
            others = [i for i, _ in self._groups() if i != 0] or \
                [c.index for c in node.channels if c.role and c.index != 0]
            if not others:
                raise ValueError("Es el único canal: creá o sumá otro antes de salir")
            self._run(lambda: grp.swap(node, 0, others[0]), 40)
            self.store.swap_channels(0, others[0])
            target = others[0]
        self._run(lambda: grp.disable(node, target), 40)
        self._verify_channels()

    def send_position_to(self, channel: int):
        """La posición de la base, ahora, a todo un grupo (la automática sale solo por el principal)."""
        self._need()
        me = (self.iface.nodesByNum or {}).get(self.me) or {}
        p = me.get("position") or {}
        if p.get("latitude") is None:
            raise ValueError("La base no tiene posición")
        self.iface.sendPosition(p["latitude"], p["longitude"], p.get("altitude") or 0, channelIndex=channel)

    def apply_group(self, cs):
        node = self._need()
        self._run(lambda: grp.apply(node, cs), 40)
        self._verify_channels()

    def _reconnect_and_wait(self, timeout: float) -> bool:
        """Reconectar ya (el nodo manda toda su config de nuevo) y esperar a que vuelva."""
        old = self.iface
        self._lost.set()
        t = time.time()
        while time.time() - t < timeout and (self.iface is old or self.iface is None or not self.connected):
            time.sleep(0.5)
        return self.connected and self.iface is not old

    def _channels_key(self, node) -> list:
        return [(c.index, int(c.role), grp.fingerprint(c.settings) if c.role else "") for c in node.channels or []]

    def _verify_channels(self):
        """Después de tocar canales: reconectar (el nodo manda todo de nuevo) y confirmar que guardó lo mismo
        que se le pidió. Por USB no hay control de flujo: si el nodo estaba ocupado o se reinició, una
        escritura se puede perder sin aviso."""
        want = self._channels_key(self.iface.localNode)
        got = None
        # Algunos firmwares (2.7) siguen entregando los canales viejos unos 20 s después de guardar: se
        # relee hasta que coincidan, durante menos de un minuto.
        for wait_s in (3, 20):
            time.sleep(wait_s)
            if not self._reconnect_and_wait(60):
                raise RuntimeError("El nodo no volvió a conectarse para confirmar el cambio: revisá el grupo.")
            got = self._channels_key(self.iface.localNode)
            if got == want:
                break
        if got != want:
            log.warning("Canales distintos a lo pedido: %s != %s", got, want)
            raise RuntimeError("El nodo no guardó todos los cambios de canales. Mirá cómo quedó el grupo y "
                               "probá de nuevo.")

    def join_group(self, url: str):
        cs = grp.from_url(url)
        if cs is None:
            raise ValueError("Ese link no es un grupo de Meshtastic.")
        self.apply_group(cs)

    def create_group(self, name: str):
        name = name.strip()
        if not name or len(name.encode()) > grp.MAX_NAME:
            raise ValueError(f"Nombre de 1 a {grp.MAX_NAME} letras")
        self.apply_group(grp.create(name, self._need().localConfig.lora))

    def rename_group(self, name: str, index: int = 0):
        name = name.strip()
        if not name or len(name.encode()) > grp.MAX_NAME:
            raise ValueError(f"Nombre de 1 a {grp.MAX_NAME} letras")
        cs = grp.from_url(self.group()["url"])
        if index >= len(cs.settings) or not grp.is_private(cs.settings[index]):
            raise ValueError("Ese canal no es un grupo")
        cs.settings[index].name = name
        self.apply_group(cs)

    def set_owner(self, long_name: str, short_name: str, role: str | None = None):
        """Nombre (y, si viene, rol) en una sola transacción: el rol reinicia el nodo, y si fueran dos
        pedidos separados el segundo le llegaría a un nodo que se está reiniciando."""
        long_name, short_name = long_name.strip(), short_name.strip()
        if not long_name or not short_name or len(short_name.encode()) > 4 or len(long_name.encode()) > 39:
            raise ValueError("Nombre largo hasta 39 letras y corto hasta 4")
        Role = config_pb2.Config.DeviceConfig.Role
        if role and role not in ("CLIENT", "CLIENT_MUTE", "CLIENT_BASE", "ROUTER", "ROUTER_LATE", "REPEATER", "TRACKER"):
            raise ValueError("Rol inválido")
        node = self._need()

        self._run(lambda: node.setOwner(long_name=long_name, short_name=short_name))
        if role:
            # De a uno: cambiar el nombre puede reiniciar el nodo (2.7), y el rol le tiene que llegar
            # a un nodo despierto. Se espera a que vuelva antes de mandar el rol.
            time.sleep(4)
            if not self._reconnect_and_wait(90):
                raise RuntimeError("El nombre se guardó, pero el nodo no volvió para cambiarle el rol: probá de nuevo.")
            node = self.iface.localNode
            node.localConfig.device.role = Role.Value(role)
            self._run(lambda: node.writeConfig("device"))
        # La librería no actualiza su copia del nodo propio: que la página lo vea ya.
        u = ((self.iface.nodesByNum or {}).get(self.me) or {}).setdefault("user", {})
        u["longName"], u["shortName"] = long_name, short_name
        self._reconnect_soon(4)  # algunos firmwares se reinician al cambiar el nombre

    # --- configuración de la base (lo básico: radio, posición, pantalla) ---
    def base_config(self) -> dict:
        node = self._need()
        c = node.localConfig
        return {"hopLimit": c.lora.hop_limit, "txPower": c.lora.tx_power, "txEnabled": c.lora.tx_enabled,
                "positionSecs": c.position.position_broadcast_secs, "fixedPosition": c.position.fixed_position,
                "gpsMode": config_pb2.Config.PositionConfig.GpsMode.Name(c.position.gps_mode),
                "nodeInfoSecs": c.device.node_info_broadcast_secs, "role": self.role(),
                "connection": f"Bluetooth {self._ble_address}" if self._ble_address else "USB"}

    def set_base_config(self, body: dict):
        node = self._need()
        c = node.localConfig
        lora_changed = pos_changed = dev_changed = False
        if "hopLimit" in body:
            v = int(body["hopLimit"])
            if not 1 <= v <= 7:
                raise ValueError("Saltos: de 1 a 7")
            c.lora.hop_limit, lora_changed = v, True
        if "txPower" in body:
            v = int(body["txPower"])
            if not 0 <= v <= 30:
                raise ValueError("Potencia: de 0 a 30 dBm (0 = la máxima de la región)")
            c.lora.tx_power, lora_changed = v, True
        if "txEnabled" in body:
            c.lora.tx_enabled, lora_changed = bool(body["txEnabled"]), True
        if "positionSecs" in body:
            v = int(body["positionSecs"])
            if not 0 <= v <= 86400:
                raise ValueError("Posición: cada 0 a 86400 s")
            c.position.position_broadcast_secs, pos_changed = v, True
        if "nodeInfoSecs" in body:
            v = int(body["nodeInfoSecs"])
            if not (v == 0 or 3600 <= v <= 86400 * 3):
                raise ValueError("Ficha del nodo: cada 1 h a 72 h")
            c.device.node_info_broadcast_secs, dev_changed = v, True
        parts = [n for n, ch in (("lora", lora_changed), ("position", pos_changed), ("device", dev_changed)) if ch]
        if not parts:
            return

        # De a una parte, y esperando a que el nodo vuelva entre una y otra: la radio (lora) lo reinicia, y
        # lo que se mande mientras se reinicia se pierde sin aviso.
        for k, part in enumerate(parts):
            if k:
                time.sleep(4)
                if not self._reconnect_and_wait(90):
                    raise RuntimeError(f"Se guardó una parte, pero el nodo no volvió para guardar {part}: probá de nuevo.")
                node = self.iface.localNode
                src = c
                c = node.localConfig
                getattr(c, part).CopyFrom(getattr(src, part))
            self._run(lambda: node.writeConfig(part))
        self._reconnect_soon(4)  # puede reiniciarse: reconectar y leerlo de nuevo en vez de seguir a ciegas

    def reboot(self):
        node = self._need()
        self._run(lambda: node.reboot(5))
        self._reconnect_soon(8)

    def set_role(self, role: str):
        node = self._need()
        Role = config_pb2.Config.DeviceConfig.Role
        if role not in ("CLIENT", "CLIENT_MUTE", "CLIENT_BASE", "ROUTER", "ROUTER_LATE", "REPEATER", "TRACKER"):
            raise ValueError("Rol inválido")
        node.localConfig.device.role = Role.Value(role)
        self._run(lambda: node.writeConfig("device"))
        self._reconnect_soon(6)  # cambiar el rol reinicia el nodo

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
