"""python -m base [--port COM3] [--http 8323] [--host 127.0.0.1] [--db data/base.db]"""
import argparse
import logging
from pathlib import Path

import uvicorn

from .app import create_app
from .bot import Bot
from .radio import Radio
from .store import Store


def main():
    ap = argparse.ArgumentParser(prog="calandria-base", description="Cliente web para el nodo base")
    ap.add_argument("--port", help="puerto serie del nodo (COM3); si falta, lo busca solo")
    ap.add_argument("--http", type=int, default=8323, help="puerto de la página (8323)")
    ap.add_argument("--host", default="127.0.0.1",
                    help="dónde escucha: 127.0.0.1 = solo esta PC (por defecto)")
    ap.add_argument("--db", default="data/base.db", help="base de datos (data/base.db)")
    a = ap.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
    logging.getLogger("meshtastic").setLevel(logging.WARNING)
    store = Store(Path(a.db))
    radio = Radio(store, a.port)
    bot = Bot(store, radio, Path(a.db).parent / "bot.json")
    print(f"Calandria Base: http://{'localhost' if a.host == '127.0.0.1' else a.host}:{a.http}")
    uvicorn.run(create_app(store, radio, bot), host=a.host, port=a.http, log_level="warning")


if __name__ == "__main__":
    main()
