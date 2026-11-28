"""Servidor web: API + WebSocket + la página. Por defecto solo escucha en esta PC (127.0.0.1)."""
import asyncio
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .bot import Bot
from .radio import Radio
from .store import Store

STATIC = Path(__file__).parent / "static"


class SendBody(BaseModel):
    conv: str
    text: str
    replyId: int | None = None


def create_app(store: Store, radio: Radio, bot: Bot) -> FastAPI:
    app = FastAPI(title="Calandria Base", docs_url=None, redoc_url=None)
    clients: set[asyncio.Queue] = set()
    loop: dict = {}

    @app.on_event("startup")
    async def _startup():
        loop["l"] = asyncio.get_running_loop()

        def fanout(ev: dict):
            l = loop.get("l")
            if l:
                for q in list(clients):
                    l.call_soon_threadsafe(q.put_nowait, ev)

        radio.listeners.append(fanout)
        radio.start()

    @app.get("/api/state")
    def state():
        return radio.state()

    @app.get("/api/nodes")
    def nodes():
        return radio.nodes()

    @app.get("/api/conversations")
    def conversations():
        return store.conversations()

    @app.get("/api/messages")
    def messages(conv: str, before: int | None = None, limit: int = 100):
        return store.messages(conv, before, min(limit, 500))

    @app.get("/api/track/{node}")
    def track(node: int, hours: float = 24):
        return store.track(node, time.time() - hours * 3600)

    @app.post("/api/send")
    def send(body: SendBody):
        try:
            return radio.send(body.conv, body.text, body.replyId)
        except (ValueError, RuntimeError) as e:
            raise HTTPException(400, str(e))

    @app.get("/api/bot")
    def bot_get():
        return bot.view()

    @app.post("/api/bot")
    def bot_set(changes: dict):
        try:
            return bot.update(changes)
        except (ValueError, TypeError) as e:
            raise HTTPException(400, str(e))

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        await sock.accept()
        q: asyncio.Queue = asyncio.Queue()
        clients.add(q)
        try:
            await sock.send_json({"type": "state", "state": radio.state()})
            while True:
                await sock.send_json(await q.get())
        except (WebSocketDisconnect, RuntimeError):
            pass
        finally:
            clients.discard(q)

    @app.get("/")
    def index():
        return FileResponse(STATIC / "index.html")

    app.mount("/static", StaticFiles(directory=STATIC), name="static")
    return app
