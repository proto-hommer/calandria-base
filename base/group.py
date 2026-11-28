"""El grupo, igual que CalandriApp (mesh/Group.kt): canal privado primario + LongFast público secundario,
región ANZ, LongFast, slot 20 fijo. Se comparte con el link/QR estándar de Meshtastic (ChannelSet)."""
import base64
import hashlib
import secrets
import time

from meshtastic.protobuf import apponly_pb2, channel_pb2, config_pb2

MAX_NAME = 11
DEFAULT_PSK = b"\x01"
LoRa = config_pb2.Config.LoRaConfig

# Bandas (MHz) de las regiones que nos importan; el resto usa el medio de 902-928.
BANDS = {"ANZ": (915.0, 928.0), "US": (902.0, 928.0)}
BW_KHZ = {"SHORT_TURBO": 500, "SHORT_FAST": 250, "SHORT_SLOW": 250, "MEDIUM_FAST": 250, "MEDIUM_TURBO": 500,
          "MEDIUM_SLOW": 250, "LONG_FAST": 250, "LONG_TURBO": 500, "LONG_MODERATE": 125, "LONG_SLOW": 125}


def slot_for(name: str, num_slots: int) -> int:
    """Slot (1-based) que usa el firmware para un nombre: djb2(nombre) % slots + 1."""
    h = 5381
    for b in name.encode("utf-8"):
        h = (h * 33 + b) & 0xFFFFFFFF
    return h % num_slots + 1


ANZ_LONGFAST_SLOT = slot_for("LongFast", 52)  # 20 → 919,875 MHz


def frequency_mhz(lora) -> float:
    if lora.override_frequency > 0:
        return float(lora.override_frequency)
    region = LoRa.RegionCode.Name(lora.region)
    preset = LoRa.ModemPreset.Name(lora.modem_preset)
    band = BANDS.get(region)
    bw = BW_KHZ.get(preset)
    if band and bw:
        bw_mhz = bw / 1000
        slots = int((band[1] - band[0]) / bw_mhz)
        slot = lora.channel_num or slot_for(preset_name(preset), slots)
        return band[0] + bw_mhz / 2 + (slot - 1) * bw_mhz
    return (band[0] + band[1]) / 2 if band else 915.0


def preset_name(preset: str) -> str:
    return "".join(p.capitalize() for p in preset.split("_"))  # LONG_FAST → LongFast


def to_url(cs) -> str:
    b64 = base64.urlsafe_b64encode(cs.SerializeToString()).decode().rstrip("=")
    return f"https://meshtastic.org/e/#{b64}"


def from_url(text: str):
    t = text.strip()
    i = t.find("#")
    if i < 0 or "meshtastic.org/e/" not in t.lower():
        return None
    try:
        b64 = t[i + 1:]
        cs = apponly_pb2.ChannelSet()
        cs.ParseFromString(base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4)))
        return cs if len(cs.settings) else None
    except Exception:
        return None


def is_private(s) -> bool:
    return len(s.psk) in (16, 32)


def create(name: str, current):
    """Grupo nuevo: privado con clave AES-256 al azar (sin MQTT) + LongFast público que nunca manda posición."""
    cs = apponly_pb2.ChannelSet()
    p = cs.settings.add()
    p.name = name[:MAX_NAME]
    p.psk = secrets.token_bytes(32)
    p.uplink_enabled = False
    p.downlink_enabled = False
    p.module_settings.position_precision = 32
    pub = cs.settings.add()
    pub.name = ""
    pub.psk = DEFAULT_PSK
    pub.module_settings.position_precision = 0
    cs.lora_config.CopyFrom(current)
    if not current.ListFields():
        cs.lora_config.tx_enabled = True
        cs.lora_config.hop_limit = 3
    cs.lora_config.region = LoRa.RegionCode.ANZ
    cs.lora_config.use_preset = True
    cs.lora_config.modem_preset = LoRa.ModemPreset.LONG_FAST
    cs.lora_config.channel_num = ANZ_LONGFAST_SLOT
    cs.lora_config.override_frequency = 0
    return cs


def merge_lora(group, current):
    """La LoRa del grupo sobre la del nodo: no tocamos potencia ni si transmite (Group.mergeLora)."""
    out = config_pb2.Config.LoRaConfig()
    out.CopyFrom(current)
    for f in ("region", "use_preset", "modem_preset", "bandwidth", "spread_factor", "coding_rate", "channel_num",
              "override_frequency"):
        setattr(out, f, getattr(group, f))
    if group.hop_limit:
        out.hop_limit = group.hop_limit
    return out


def apply(node, cs):
    """Reemplaza los canales del nodo por los del grupo (los que sobran quedan apagados) y su radio."""
    node.ensureSessionKey()
    for i in range(8):
        ch = node.channels[i] if node.channels and i < len(node.channels) else channel_pb2.Channel(index=i)
        if i < len(cs.settings):
            ch.role = channel_pb2.Channel.Role.PRIMARY if i == 0 else channel_pb2.Channel.Role.SECONDARY
            ch.settings.CopyFrom(cs.settings[i])
        elif ch.role == channel_pb2.Channel.Role.DISABLED:
            continue
        else:
            ch.role = channel_pb2.Channel.Role.DISABLED
            ch.settings.Clear()
        ch.index = i
        node.channels[i] = ch
        node.writeChannel(i)
        time.sleep(0.3)  # por USB no hay control de flujo: darle tiempo a guardar
    if cs.HasField("lora_config"):
        node.localConfig.lora.CopyFrom(merge_lora(cs.lora_config, node.localConfig.lora))
        node.writeConfig("lora")


def fingerprint(s) -> str:
    h = hashlib.sha256(s.name.encode() + b"\x00" + bytes(s.psk))
    return h.hexdigest()[:16]


def describe(cs) -> list[dict]:
    out = []
    for i, s in enumerate(cs.settings):
        pp = s.module_settings.position_precision
        out.append({
            "index": i, "name": s.name or preset_name(LoRa.ModemPreset.Name(cs.lora_config.modem_preset)),
            "kind": f"privado ({len(s.psk) * 8} bits)" if is_private(s) else "público" if bytes(s.psk) == DEFAULT_PSK
            else "sin cifrar" if not s.psk else f"clave de {len(s.psk)} bytes",
            "position": "no manda posición" if pp == 0 else "posición exacta" if pp >= 32 else f"posición aprox. ({pp} bits)",
        })
    return out


def public_settings():
    s = channel_pb2.ChannelSettings()
    s.name = ""
    s.psk = DEFAULT_PSK
    s.module_settings.position_precision = 0
    return s


def single_group_set(node, index: int):
    """El QR de UN grupo: su canal privado + el público + la radio."""
    ch = node.channels[index]
    cs = apponly_pb2.ChannelSet()
    cs.settings.append(ch.settings)
    pub = next((c.settings for c in node.channels if c.role and not is_private(c.settings)), None)
    cs.settings.append(pub or public_settings())
    cs.lora_config.CopyFrom(node.localConfig.lora)
    return cs


def radio_clash(cs, current) -> str | None:
    """Un nodo tiene una sola radio: el grupo tiene que usar la misma región, modo y slot."""
    if not cs.HasField("lora_config"):
        return None
    g = cs.lora_config
    diff = []
    if g.region != current.region:
        diff.append(f"región {LoRa.RegionCode.Name(g.region)} (esta base: {LoRa.RegionCode.Name(current.region)})")
    if g.modem_preset != current.modem_preset or g.use_preset != current.use_preset:
        diff.append(f"modo {LoRa.ModemPreset.Name(g.modem_preset)} (esta base: {LoRa.ModemPreset.Name(current.modem_preset)})")
    if g.channel_num and current.channel_num and g.channel_num != current.channel_num:
        diff.append(f"slot {g.channel_num} (esta base: {current.channel_num})")
    return ", ".join(diff) or None


def add(node, cs) -> int:
    """Suma los grupos privados de cs como secundarios, sin tocar los demás ni la radio."""
    have = {fingerprint(c.settings) for c in node.channels if c.role and is_private(c.settings)}
    new = [s for s in cs.settings if is_private(s) and fingerprint(s) not in have]
    if not new:
        raise ValueError("Ya está en ese grupo")
    free = [i for i in range(1, 8) if i >= len(node.channels) or not node.channels[i].role]
    if len(free) < len(new):
        raise ValueError("No quedan canales libres (un nodo tiene 8)")
    node.ensureSessionKey()
    for s, i in zip(new, free):
        ch = node.channels[i]
        ch.index = i
        ch.role = channel_pb2.Channel.Role.SECONDARY
        ch.settings.CopyFrom(s)
        node.writeChannel(i)
        time.sleep(0.3)  # por USB no hay control de flujo: darle tiempo a guardar
    return len(new)


def swap(node, a: int, b: int):
    """Intercambia dos canales (para elegir cuál es el principal, el que recibe la posición automática)."""
    if a == b:
        return
    node.ensureSessionKey()
    lora = node.localConfig.lora
    if lora.channel_num == 0 and 0 in (a, b):  # el slot sale del nombre del principal: dejarlo fijo
        preset = LoRa.ModemPreset.Name(lora.modem_preset)
        band, bw = BANDS.get(LoRa.RegionCode.Name(lora.region)), BW_KHZ.get(preset)
        if band and bw:
            lora.channel_num = slot_for(node.channels[0].settings.name or preset_name(preset), int((band[1] - band[0]) / (bw / 1000)))
            node.writeConfig("lora")
    sa, sb = channel_pb2.ChannelSettings(), channel_pb2.ChannelSettings()
    sa.CopyFrom(node.channels[a].settings)
    sb.CopyFrom(node.channels[b].settings)
    for i, s in ((a, sb), (b, sa)):
        ch = node.channels[i]
        ch.index = i
        ch.role = channel_pb2.Channel.Role.PRIMARY if i == 0 else channel_pb2.Channel.Role.SECONDARY
        ch.settings.CopyFrom(s)
        node.writeChannel(i)
        time.sleep(0.3)  # por USB no hay control de flujo: darle tiempo a guardar


def disable(node, index: int):
    node.ensureSessionKey()
    ch = node.channels[index]
    ch.role = channel_pb2.Channel.Role.DISABLED
    ch.settings.Clear()
    node.writeChannel(index)
    time.sleep(0.3)  # por USB no hay control de flujo: darle tiempo a guardar
