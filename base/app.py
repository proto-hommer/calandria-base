"""Servidor web: API + WebSocket + la página. Por defecto solo escucha en esta PC (127.0.0.1)."""
import asyncio
import time
from pathlib import Path

from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .auth import COOKIE, LOGIN_PAGE, Auth
from .bot import Bot
from .radio import Radio
from .store import Store

STATIC = Path(__file__).parent / "static"


class AskBody(BaseModel):
    messages: list[dict]


class SendBody(BaseModel):
    conv: str
    text: str
    replyId: int | None = None


def create_app(store: Store, radio: Radio, bot: Bot, auth: Auth) -> FastAPI:
    app = FastAPI(title="Calandria Base", docs_url=None, redoc_url=None)
    clients: set[asyncio.Queue] = set()
    loop: dict = {}
    OPEN = {"/login", "/static/style.css"}

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.client.host if request.client else None
        if request.url.path in OPEN or auth.ok(host, request.cookies.get(COOKIE)):
            return await call_next(request)
        if request.url.path.startswith("/api/"):
            return JSONResponse({"detail": "Falta la clave"}, 401)
        return RedirectResponse("/login", 303)

    @app.get("/login")
    def login_page(error: str = ""):
        msg = '<p class="err">Esa clave no es.</p>' if error else ""
        return HTMLResponse(LOGIN_PAGE.replace("{error}", msg))

    @app.post("/login")
    async def login(request: Request):
        typed = (parse_qs((await request.body()).decode("utf-8", "ignore")).get("clave") or [""])[0]
        if not auth.check(typed):
            await asyncio.sleep(1)  # frena a quien prueba claves de a montones
            return RedirectResponse("/login?error=1", 303)
        r = RedirectResponse("/", 303)
        r.set_cookie(COOKIE, auth.token, max_age=90 * 86400, httponly=True, samesite="strict")
        return r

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

    def act(f, *args):
        try:
            return f(*args)
        except (ValueError, RuntimeError) as e:
            raise HTTPException(400, str(e))

    @app.post("/api/trace/{node}")
    def trace(node: int):
        return act(radio.trace_to, node)

    @app.get("/api/trace")
    def trace_get():
        return radio.trace_view()

    @app.post("/api/ask-info/{node}")
    def ask_info(node: int):
        act(radio.ask_info, node)
        return {"ok": True}

    @app.post("/api/favorite/{node}")
    def favorite(node: int, on: bool = True):
        act(radio.set_favorite, node, on)
        return {"ok": True}

    @app.post("/api/forget/{node}")
    def forget(node: int):
        act(radio.forget, node)
        return {"ok": True}

    @app.get("/api/measurements")
    def measurements(days: float = 30):
        return store.measurements(time.time() - days * 86400)

    @app.get("/api/tracks")
    def tracks(hours: float = 24):
        return store.tracks(time.time() - hours * 3600)

    @app.get("/api/waypoints")
    def waypoints():
        return store.waypoints()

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

    @app.post("/api/ask")
    def ask(body: AskBody, request: Request):
        """El panel "Preguntale al bot": charla con el modelo, sin pasar por la radio."""
        try:
            return {"answer": bot.ask_web(body.messages, request.client.host if request.client else "?")}
        except ValueError as e:
            raise HTTPException(429 if "seguido" in str(e) else 400, str(e))
        except Exception as e:
            raise HTTPException(503, f"El modelo no responde ({e})")

    @app.websocket("/ws")
    async def ws(sock: WebSocket):
        if not auth.ok(sock.client.host if sock.client else None, sock.cookies.get(COOKIE)):
            await sock.close(code=4401)
            return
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
