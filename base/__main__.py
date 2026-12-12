"""python -m base [--port COM3] [--http 8323] [--host 127.0.0.1] [--db data/base.db]"""
import argparse
import logging
from pathlib import Path

import uvicorn

import socket

from . import terrain
from .app import create_app
from .auth import Auth, load_password
from .bot import Bot
from .radio import Radio
from .store import Store


def main():
    ap = argparse.ArgumentParser(prog="calandria-base", description="Cliente web para el nodo base")
    ap.add_argument("--port", help="puerto serie del nodo (COM3); si no se da ni --port ni --ble, busca solo: USB o Bluetooth emparejado")
    ap.add_argument("--ble", help="conectarse al nodo por Bluetooth: su nombre (ej. MC1B_dac0) o dirección")
    ap.add_argument("--http", type=int, default=8323, help="puerto de la página (8323)")
    ap.add_argument("--host", default="127.0.0.1",
                    help="dónde escucha: 127.0.0.1 = solo esta PC (por defecto)")
    ap.add_argument("--lan", action="store_true",
                    help="abrirla también desde el celular u otra PC de la red de casa (pide clave)")
    ap.add_argument("--db", default="data/base.db", help="base de datos (data/base.db)")
    ap.add_argument("--demo", action="store_true",
                    help="sin nodo: un grupo inventado para probar la página o sacar capturas")
    a = ap.parse_args()
    if a.demo:
        a.db = "data/demo/base.db"
        Path(a.db).unlink(missing_ok=True)  # cada vez desde cero, con la hora de ahora
        Path(a.db).parent.mkdir(parents=True, exist_ok=True)

    # En la ventana y también en data/base.log (1 MB, guarda 3 anteriores), para ver después qué pasó.
    from logging.handlers import RotatingFileHandler
    Path(a.db).parent.mkdir(parents=True, exist_ok=True)
    logfile = RotatingFileHandler(Path(a.db).parent / "base.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logfile])
    logging.getLogger("meshtastic").setLevel(logging.WARNING)
    store = Store(Path(a.db))
    if a.demo:
        from .demo import DemoRadio
        radio = DemoRadio(store, None)
    else:
        port, ble = a.port, a.ble
        saved = Path(a.db).parent / "conexion.json"
        prefer = None
        if not port and not ble and saved.is_file():  # el nodo de la última vez: se prueba primero
            import json
            try:
                prefer = json.loads(saved.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                pass
        radio = Radio(store, port, ble, prefer)
    bot = Bot(store, radio, Path(a.db).parent / "bot.json")
    host, password = a.host, None
    if a.lan or host not in ("127.0.0.1", "localhost"):
        host = "0.0.0.0" if a.lan else host
        password = load_password(Path(a.db).parent / "clave.txt")
    print(f"Calandria Base en esta PC: http://localhost:{a.http}")
    if password:
        for ip in lan_ips():
            print(f"  desde el celular (misma WiFi): http://{ip}:{a.http}")
        print(f"  clave: {password}   (está en {Path(a.db).parent / 'clave.txt'})")
    data = Path(a.db).parent
    app = create_app(store, radio, bot, Auth(data, password), terrain.Tiles(Path("data") if a.demo else data),
                     None if a.demo else data)
    on_close(radio.close)
    uvicorn.run(app, host=host, port=a.http, log_level="warning")


def on_close(f):
    """Cerrar la ventana (Windows) o la Terminal (Mac) no pasa por el cierre ordenado de uvicorn: igual hay
    que avisarle al nodo que nos vamos (ver Radio.close)."""
    import atexit
    import signal
    import sys
    atexit.register(f)
    if sys.platform == "win32":
        import ctypes
        HANDLER = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_uint)

        def handler(event):
            if event in (2, 5, 6):  # cerrar la ventana, cerrar sesión, apagar
                f()
            return False
        on_close.keep = HANDLER(handler)  # que no lo junte el recolector de basura
        ctypes.windll.kernel32.SetConsoleCtrlHandler(on_close.keep, True)
    else:
        def hup(_sig, _frm):
            f()
            sys.exit(0)
        signal.signal(signal.SIGHUP, hup)


def lan_ips() -> list[str]:
    """Las direcciones de esta PC en la red de casa (las privadas)."""
    ips = set()
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip.startswith(("192.168.", "10.")) or (ip.startswith("172.") and 16 <= int(ip.split(".")[1]) <= 31):
                ips.add(ip)
    except OSError:
        pass
    return sorted(ips)


if __name__ == "__main__":
    main()
