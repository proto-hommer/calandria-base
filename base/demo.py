"""Modo demo (python -m base --demo): datos inventados para las capturas del README, sin nodo.

El mismo escenario que la variante demo de CalandriApp (Demo.kt): un grupo de expedición en el valle de
Calamuchita (Córdoba), y acá la base es "Base Los Reartes". Ninguna posición es de nadie real. Se arma
un nodo falso con la misma forma que la librería de Meshtastic (nodes, localNode, channels, localConfig)
para que el resto de la base ande igual que con uno de verdad.
"""
import math
import random
import threading
import time
from types import SimpleNamespace

from meshtastic.protobuf import channel_pb2, config_pb2, localonly_pb2

from . import group as grp
from .radio import BROADCAST, Radio

BASE, ANA, JUAN, SOFI, TOMI, EX1 = 0x5E0A0006, 0x5E0A0002, 0x5E0A0003, 0x5E0A0004, 0x5E0A0005, 0x5E0A0001
VGB, SRC, CHM, LRT, ALP = 0x7A110001, 0x7A110002, 0x7A110003, 0x7A110004, 0x7A110005
BASE_POS = (-31.9310, -64.6230)
Role = config_pb2.Config.DeviceConfig.Role

# num, corto, largo, hace (s), lat, lon, saltos, snr, del grupo, batería, rol, placa
NODES = [
    (BASE, "BASE", "Base Los Reartes", 0, *BASE_POS, 0, None, True, 101, "CLIENT_BASE", "RAK4631"),
    (EX1, "EX1", "Expedición 1", 60, -31.9762, -64.5594, 1, 4.5, True, 88, "CLIENT", "T_ECHO"),
    (ANA, "ANA", "Ana · cabecera", 40, -31.9195, -64.5762, 0, 8.5, True, 76, "CLIENT", "HELTEC_V3"),
    (JUAN, "JUAN", "Juan · sendero", 120, -31.8968, -64.7685, 2, 3.5, True, 54, "CLIENT", "HELTEC_V3"),
    (SOFI, "SOFI", "Sofi · cumbre", 300, -31.9538, -64.8165, 3, -6.0, True, 31, "CLIENT", "HELTEC_V3"),
    (TOMI, "TOMI", "Tomi", 2 * 3600, -32.0080, -64.6950, 3, -9.5, True, 12, "CLIENT", "HELTEC_V3"),
    (VGB, "VGB1", "Villa General Belgrano Rep", 60, -31.9858, -64.5655, 0, 7.0, False, None, "ROUTER", "RAK4631"),
    (SRC, "SRC2", "Santa Rosa Mesh", 240, -32.0660, -64.5365, 1, 1.0, False, 80, "CLIENT", "HELTEC_V3"),
    (CHM, "CHMP", "Champaquí Alto", 600, -31.9890, -64.9350, 2, -4.0, False, None, "ROUTER", "RAK4631"),
    (LRT, "LRT", "Los Reartes móvil", 420, -31.9205, -64.5810, 0, 2.0, False, 65, "CLIENT_MUTE", "HELTEC_V3"),
    (ALP, "ALP", "Villa Alpina", 900, -31.9470, -64.8240, 1, -2.0, False, 90, "CLIENT", "HELTEC_V3"),
]


class _Node:
    """Lo que la base usa de meshtastic.node.Node: canales y configuración (protobufs de verdad)."""

    def __init__(self):
        self.localConfig = localonly_pb2.LocalConfig()
        lora = self.localConfig.lora
        lora.region = config_pb2.Config.LoRaConfig.RegionCode.ANZ
        lora.use_preset, lora.modem_preset = True, config_pb2.Config.LoRaConfig.ModemPreset.LONG_FAST
        lora.channel_num, lora.hop_limit, lora.tx_enabled = grp.ANZ_LONGFAST_SLOT, 5, True
        self.localConfig.device.role = Role.CLIENT_BASE
        self.localConfig.position.fixed_position = True
        self.localConfig.position.position_broadcast_secs = 900
        self.localConfig.device.node_info_broadcast_secs = 10800
        self.channels = []
        for i in range(8):
            c = channel_pb2.Channel(index=i)
            if i == 0:
                c.role = channel_pb2.Channel.Role.PRIMARY
                c.settings.name = "Sierras"
                c.settings.psk = bytes((k * 37 + 11) % 256 for k in range(32))  # inventada
                c.settings.module_settings.position_precision = 32
            elif i == 1:
                c.role = channel_pb2.Channel.Role.SECONDARY
                c.settings.CopyFrom(grp.public_settings())
            self.channels.append(c)
        self._canned = "Todo bien|En camino|Llegué|Necesito ayuda|Volvemos"

    def get_canned_message(self):
        return self._canned

    def set_canned_message(self, s):
        self._canned = s

    def ensureSessionKey(self):
        pass

    def writeChannel(self, i):
        pass

    def writeConfig(self, name):
        pass

    def setOwner(self, long_name=None, short_name=None):
        pass

    def reboot(self, secs=5):
        pass

    def setFavorite(self, num):
        pass

    def removeFavorite(self, num):
        pass

    def removeNode(self, num):
        pass


class _Iface:
    """Lo que la base usa de la interfaz de la librería."""

    def __init__(self, now: float):
        self.localNode = _Node()
        self.nodesByNum = {}
        for num, short, long_, ago, lat, lon, hops, snr, _, bat, role, hw in NODES:
            n = {"num": num, "user": {"id": f"!{num:08x}", "longName": long_, "shortName": short, "hwModel": hw,
                                      "role": role},
                 "lastHeard": int(now - ago), "hopsAway": hops, "position": {"latitude": lat, "longitude": lon,
                                                                          "time": int(now - ago)}}
            if snr is not None:
                n["snr"] = snr
            if bat is not None:
                n["deviceMetrics"] = {"batteryLevel": bat, "channelUtilization": 7.5}
            self.nodesByNum[num] = n
        self.nodes = {n["user"]["id"]: n for n in self.nodesByNum.values()}
        self._id = 5000

    def _pkt(self):
        self._id += 1
        return SimpleNamespace(id=self._id)

    def sendText(self, *a, **k):
        return self._pkt()

    def sendData(self, *a, **k):
        return self._pkt()

    def sendPosition(self, *a, **k):
        return self._pkt()

    def deleteWaypoint(self, *a, **k):
        return self._pkt()

    def getMyNodeInfo(self):
        return self.nodesByNum[BASE]

    def close(self):
        pass


class DemoRadio(Radio):
    """La radio de la base, pero con el nodo falso y los datos del escenario ya cargados."""

    def start(self):
        now = time.time()
        self.iface = _Iface(now)
        self.me, self.connected, self.connected_at = BASE, True, now
        if not self.store.conversations():
            self._seed(now)
        threading.Thread(target=self._tick, daemon=True).start()

    def _tick(self):
        """Los nodos siguen "vivos": que no aparezcan como perdidos si la demo queda abierta."""
        while True:
            time.sleep(60)
            for num, _s, _l, ago, *_r in NODES:
                self.iface.nodesByNum[num]["lastHeard"] = int(time.time() - ago)

    def trace_to(self, num: int) -> dict:
        """Medir señal: una respuesta inventada a los 2 s (directo, o por VGB1 si está lejos)."""
        n = self.iface.nodesByNum.get(num) or {}
        self.trace = {"node": num, "state": "pending", "sent": time.time(), "result": None}
        hops = n.get("hopsAway") or 0
        route = [VGB, CHM, ALP][:hops]  # los repetidores del camino, del lado de la base hacia el otro

        def done():
            time.sleep(2)
            snr = n.get("snr", 0) or 0
            towards = [int((7.5 - i * 3) * 4) for i in range(len(route))] + [int(snr * 4)]
            back = [int((snr - 1) * 4)] + [int((6.5 - i * 3) * 4) for i in range(len(route))][::-1]
            self.trace.update(state="done", result={
                "route": route, "snrTowards": towards, "routeBack": route[::-1], "snrBack": back, "rxSnr": 7.0})
            self.emit({"type": "trace", "trace": self.trace_view()})
        threading.Thread(target=done, daemon=True).start()
        view = self.trace_view()
        self.emit({"type": "trace", "trace": view})
        return view

    def _seed(self, now: float):
        s = self.store
        fp = grp.fingerprint(self.iface.localNode.channels[0].settings)
        for num, *_r, member, _b, _ro, _hw in NODES:
            if member and num != BASE:
                s.add_group_member(num, fp)
        for n in self.iface.nodesByNum.values():
            from .radio import node_view
            s.save_node(node_view(n))

        pid = [7000]

        def msg(conv, frm, text, ago, hops=None, to=BROADCAST, ch=0, out=False, status=None, origin=None,
                snr=None, rssi=None):
            pid[0] += 1
            m = dict(pkt_id=pid[0], from_num=frm, to_num=to, channel=ch, conv=conv, text=text,
                     dir="out" if out else "in", hops=hops, ts=now - ago, snr=snr, rssi=rssi)
            if status:
                m["status"] = status
            if origin:
                m["origin"] = origin
            return s.add_message(**m)

        g, pub = "ch:0", "ch:1"
        msg(g, BASE, "Base en línea. Radio OK", 3 * 3600, out=True, status="repetido")
        msg(g, ANA, "Salimos de Los Reartes", 2 * 3600 + 600, 0, snr=8.5, rssi=-71)
        j = msg(g, JUAN, "Llegué al puesto, sigo hacia La Cumbrecita", 50 * 60, 2)
        msg(g, BASE, "Dale, avisá cuando cruces el vado", 48 * 60, out=True, status="repetido")
        msg(g, SOFI, "Viento fuerte arriba, bajamos en 1 h", 20 * 60, 3)
        msg(g, ANA, "Copiado", 18 * 60, 0, snr=8.0, rssi=-73)
        msg(g, EX1, "Estoy en VGB, cargo agua y salgo", 9 * 60, 1)
        msg(pub, VGB, "Repetidor VGB1 activo, slot 20", 5 * 3600, 0, ch=1, snr=7.0, rssi=-64)
        msg(pub, SRC, "probando desde Santa Rosa", 35 * 60, 1, ch=1)
        msg(pub, BASE, "BASE te oye por repetidor: 1 salto de 3 posibles. Último tramo desde VGB1: SNR -6.5 dB, RSSI -104 dBm (justa). Directo no te oye.", 35 * 60 - 8, out=True, ch=1,
            status="repetido", origin="bot")
        dm = f"dm:{JUAN}"
        msg(dm, JUAN, "¿Qué pronóstico hay para mañana en el Champaquí?", 40 * 60, 2, to=BASE)
        msg(dm, BASE, "No tengo internet en la base: no sé el pronóstico. Si el viento sigue del sur, arriba va a "
                      "estar frío; conviene bajar antes de las 17.", 40 * 60 - 12, to=JUAN, out=True,
            status="entregado", origin="bot")
        msg(dm, JUAN, "Gracias, vamos a bajar temprano", 38 * 60, 2, to=BASE)
        dm2 = f"dm:{ANA}"
        msg(dm2, ANA, "¿Cómo me oís?", 25 * 60, 0, to=BASE, snr=8.5, rssi=-71)
        msg(dm2, BASE, "BASE te oye directo: SNR 8.5 dB, RSSI -71 dBm (buena).", 25 * 60 - 6, to=ANA,
            out=True, status="entregado", origin="bot")

        # rastros (hora a hora, con un poco de zigzag)
        def line(num, a, b, n, end_ago, step):
            for i in range(n + 1):
                t = i / n
                wob = 0.0012 if i % 2 == 0 else -0.0012
                s.add_position(num, a[0] + (b[0] - a[0]) * t + wob, a[1] + (b[1] - a[1]) * t, None,
                               ts=now - end_ago - (n - i) * step)
        line(JUAN, BASE_POS, (-31.8968, -64.7685), 14, 120, 300)
        line(ANA, (-31.9500, -64.5700), (-31.9195, -64.5762), 6, 40, 240)
        line(SOFI, (-31.9300, -64.7400), (-31.9538, -64.8165), 8, 300, 400)
        line(EX1, (-31.9640, -64.5900), (-31.9762, -64.5594), 5, 60, 300)

        for wid, lat, lon, name, desc, icon in [
            (1, -31.9050, -64.7450, "Campamento", "Agua a 50 m", 0x26FA),
            (2, -31.9255, -64.6980, "Vado", "Crecido después de lluvia", 0x26A0),
            (3, -31.9790, -64.5560, "Auto", "Estacionado", 0x1F697),
        ]:
            s.save_waypoint(wid, BASE, {"name": name, "description": desc, "lat": lat, "lon": lon, "icon": icon,
                                        "expire": 0, "channel": 0})
        s.set_antenna(BASE, {"gainDbi": 6.0, "heightM": 12.0, "cableDb": 1.0, "txDbm": 22.0})

        # mediciones: ANA caminando hacia el este, oída directo por la base (determinístico)
        rnd = random.Random(7)
        with s.lock:
            for i in range(60):
                t = i / 59
                la = -31.9195 + (-31.9480 - -31.9195) * t + (rnd.random() - .5) * .004
                lo = -64.5762 + (-64.6950 - -64.5762) * t + (rnd.random() - .5) * .004
                d = max(_dist(la, lo, *BASE_POS), 200.0)
                sig = -62 - 32 * math.log10(d / 300) + rnd.gauss(0, 6)
                rssi, snr = int(max(sig, -118)), max(-20.0, min(12.0, sig + 118))
                s.db.execute("INSERT INTO measurements VALUES (?,?,?,?,?,?,?)",
                             (now - (60 - i) * 60, ANA, la, lo, d, rssi, snr))
            s.db.commit()


def _dist(lat1, lon1, lat2, lon2):
    r = 6371000.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = math.sin((p2 - p1) / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    return 2 * r * math.asin(math.sqrt(a))
