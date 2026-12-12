"""Servidor web: API + WebSocket + la página. Por defecto solo escucha en esta PC (127.0.0.1)."""
import asyncio
import json
import time
from pathlib import Path

from urllib.parse import parse_qs

from fastapi import FastAPI, HTTPException, Request, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

import base64

from . import terrain
from .auth import COOKIE, LOCAL, LOGIN_PAGE, Auth
from .bot import Bot
from .panel import Panel
from .radio import Radio
from .store import Store
import logging

log = logging.getLogger(__name__)

STATIC = Path(__file__).parent / "static"


class AskBody(BaseModel):
    messages: list[dict]


class PanelBody(BaseModel):
    msg: str


class SendBody(BaseModel):
    conv: str
    text: str
    replyId: int | None = None


def create_app(store: Store, radio: Radio, bot: Bot, auth: Auth, tiles: terrain.Tiles,
               data_dir: Path | None = None) -> FastAPI:
    app = FastAPI(title="Calandria Base", docs_url=None, redoc_url=None)
    panel = Panel(radio, data_dir or Path("data/demo"))
    clients: set[asyncio.Queue] = set()
    loop: dict = {}
    OPEN = {"/login", "/login/invitado", "/static/style.css", "/static/intro.js"}
    # Lo que cambia la base, el grupo o los usuarios: solo administrador.
    ADMIN_POST = ("/api/group/", "/api/base/", "/api/link", "/api/users", "/api/bot", "/api/canned", "/api/favorite/",
                  "/api/forget/", "/api/antenna/", "/api/ghosts")
    ADMIN_GET = ("/api/users", "/api/bot", "/api/link/scan", "/api/ghosts")
    # La IA: con usuario (no los invitados).
    AI = ("/api/ask", "/asistente")

    def allowed(role: str, method: str, path: str) -> bool:
        if role == "admin":
            return True
        if path.startswith(ADMIN_GET) or (method != "GET" and path.startswith(ADMIN_POST)):
            return False
        if role == "guest" and path.startswith(AI):
            return False
        return True

    @app.middleware("http")
    async def guard(request: Request, call_next):
        host = request.client.host if request.client else None
        path = request.url.path
        if path.startswith("/api/panel"):
            # El panel del MK3 lo maneja un programa de esta PC (Vlad): nunca desde la red, aunque la base
            # escuche en la LAN, y siempre con su token (así tampoco puede una página web abierta en el navegador).
            if (host or "") not in LOCAL:
                return JSONResponse({"ok": False, "error": "Solo desde esta PC"}, 403)
            if not panel.authorized(request.headers.get("authorization")):
                return JSONResponse({"ok": False, "error": "Falta el token del panel (data/panel.json)"}, 401)
            return await call_next(request)
        who = auth.who(host, request.cookies.get(COOKIE))
        request.state.who = who
        if path in OPEN or (who and allowed(who[1], request.method, path)):
            r = await call_next(request)
            if path == "/" or path.startswith("/static/"):
                r.headers["Cache-Control"] = "no-cache"  # que el navegador no se quede con la versión vieja
            return r
        if who:
            return JSONResponse({"detail": "Para esto hace falta entrar con un usuario que administre la base"}, 403) \
                if path.startswith("/api/") else RedirectResponse("/", 303)
        if path.startswith("/api/"):
            return JSONResponse({"detail": "Falta entrar"}, 401)
        return RedirectResponse("/login", 303)

    @app.get("/login")
    def login_page(error: str = ""):
        msg = '<p class="err">Usuario o contraseña incorrectos.</p>' if error else ""
        me = radio.state().get("me") or {}
        return HTMLResponse(LOGIN_PAGE.replace("{error}", msg).replace("{base}", me.get("short") or "base"))

    @app.post("/login/invitado")
    def login_guest():
        r = RedirectResponse("/", 303)
        r.set_cookie(COOKIE, auth.token("invitado", "guest"), max_age=30 * 86400, httponly=True, samesite="strict")
        return r

    @app.post("/login")
    async def login(request: Request):
        form = parse_qs((await request.body()).decode("utf-8", "ignore"))
        user = (form.get("usuario") or [""])[0].strip().lower() or "base"
        role = auth.login(user, (form.get("clave") or [""])[0])
        if not role:
            await asyncio.sleep(1)  # frena a quien prueba claves de a montones
            return RedirectResponse("/login?error=1", 303)
        r = RedirectResponse("/", 303)
        r.set_cookie(COOKIE, auth.token(user, role), max_age=90 * 86400, httponly=True, samesite="strict")
        return r

    @app.get("/logout")
    def logout():
        r = RedirectResponse("/login", 303)
        r.delete_cookie(COOKIE)
        return r

    @app.get("/api/me")
    def me(request: Request):
        u, role = request.state.who
        host = request.client.host if request.client else None
        return {"user": u, "role": role, "local": auth.who(host, None) is not None}

    @app.get("/asistente")
    def asistente():
        return FileResponse(STATIC / "asistente.html")

    # --- usuarios (solo administrador) ---
    @app.get("/api/users")
    def users():
        return auth.list()

    @app.post("/api/users")
    def user_set(body: dict):
        try:
            auth.set_user(str(body.get("user", "")), str(body.get("password", "")), str(body.get("role", "bot")))
        except ValueError as e:
            raise HTTPException(400, str(e))
        return auth.list()

    @app.delete("/api/users/{user}")
    def user_delete(user: str):
        try:
            auth.delete_user(user)
        except ValueError as e:
            raise HTTPException(400, str(e))
        return auth.list()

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

    @app.on_event("shutdown")
    def _shutdown():
        radio.close()

    @app.post("/api/panel")
    def panel_send(body: PanelBody):
        try:
            radio.send_panel(body.msg)
        except (ValueError, RuntimeError) as e:
            return JSONResponse({"ok": False, "error": str(e)}, 400 if isinstance(e, ValueError) else 409)
        except Exception as e:
            log.warning("Panel MK3: no pude mandar (%s)", e)
            return JSONResponse({"ok": False, "error": f"No pude mandar ({e})"}, 503)
        return {"ok": True}

    @app.get("/api/panel/eventos")
    def panel_events():
        return StreamingResponse(panel.stream(), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

    @app.get("/api/panel/estado")
    def panel_state():
        return panel.state()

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

    @app.get("/api/ghosts")
    def ghosts():
        return radio.ghosts()

    @app.post("/api/ghosts/forget")
    def ghosts_forget(body: dict):
        nums = [int(x) for x in (body.get("nums") or []) if isinstance(x, int)]
        return {"forgotten": act(radio.forget_ghosts, nums)}

    @app.get("/api/measurements")
    def measurements(days: float = 30):
        return store.measurements(time.time() - days * 86400)

    @app.get("/api/tracks")
    def tracks(hours: float = 24):
        return store.tracks(time.time() - hours * 3600)

    @app.get("/api/waypoints")
    def waypoints():
        return store.waypoints()

    # --- antena, alcance, perfil y cobertura (como la ficha de la app) ---
    def all_antennas() -> dict:
        """Las cargadas acá y, para los demás, las que compartió su dueño por el grupo (con shared: true)."""
        out = {n: {**a, "shared": True} for n, a in store.shared_antennas().items()}
        out.update(store.antennas())
        return out

    @app.get("/api/antennas")
    def antennas():
        return all_antennas()

    @app.post("/api/antenna/{node}")
    def antenna_set(node: int, body: dict | None = None):
        if body:
            a = terrain.Antenna.from_dict(body)
            if not (-10 <= a.gainDbi <= 30 and 0 <= a.heightM <= 500 and 0 <= a.cableDb <= 30 and 0 <= a.txDbm <= 30):
                raise HTTPException(400, "Valores fuera de rango")
            store.set_antenna(node, a.__dict__)
            if node == radio.me and hasattr(radio, "share_my_antenna"):
                try:
                    radio.share_my_antenna(force=True)
                except Exception as e:
                    log.warning("No pude mandar la antena al grupo: %s", e)
        else:
            store.set_antenna(node, None)
        return all_antennas()

    def ant_of(num: int) -> tuple[terrain.Antenna, bool]:
        """La antena cargada del nodo, o la de uno de mano (supuesta)."""
        a = terrain.Antenna.from_dict(store.antennas().get(num) or store.shared_antennas().get(num))
        return (a, False) if a else (terrain.HANDHELD, True)

    def node_pos(num: int) -> dict:
        n = next((n for n in radio.nodes() if n["num"] == num), None)
        if not n or n.get("lat") is None:
            raise HTTPException(400, "Ese nodo no tiene posición")
        return n

    @app.get("/api/estimate/{node}")
    def estimate(node: int):
        a, guess = ant_of(node)
        return {"antenna": a.__dict__, "guess": guess,
                "estimate": terrain.estimate(a, radio.lora().get("preset", "LONG_FAST"))}

    @app.get("/api/profile/{node}")
    def profile(node: int):
        me = radio.me
        a_n, b_n = node_pos(me), node_pos(node)
        a_ant, a_guess = ant_of(me)
        b_ant, b_guess = ant_of(node)
        lora = radio.lora()
        r = terrain.profile(tiles, (a_n["lat"], a_n["lon"]), a_ant, (b_n["lat"], b_n["lon"]), b_ant,
                            lora.get("freqMHz", 915.0), lora.get("preset", "LONG_FAST"))
        if r is None:
            raise HTTPException(503, "No se pudo bajar el relieve de esta zona (¿sin internet?).")
        r.update(aName=a_n["short"], bName=b_n["short"], aAnt=a_ant.__dict__, bAnt=b_ant.__dict__,
                 aGuess=a_guess, bGuess=b_guess, attribution=terrain.DEM_ATTRIBUTION,
                 coverAttribution=terrain.COVER_ATTRIBUTION)
        return r

    cover_cache: dict = {}  # mismo lugar, antena y radio: el mismo resultado (volver a abrirlo es instantáneo)

    @app.get("/api/coverage/{node}")
    def coverage(node: int):
        n = node_pos(node)
        a, guess = ant_of(node)
        lora = radio.lora()
        freq, preset = lora.get("freqMHz", 915.0), lora.get("preset", "LONG_FAST")
        key = (round(n["lat"], 4), round(n["lon"], 4), tuple(sorted(a.__dict__.items())), freq, preset)
        if key in cover_cache:
            return {**cover_cache[key], "guess": guess}
        r = terrain.coverage(tiles, n["lat"], n["lon"], a, freq, preset)
        if "error" in r:
            raise HTTPException(503, r["error"])
        r["png"] = "data:image/png;base64," + base64.b64encode(r["png"]).decode()
        if len(cover_cache) >= 20:
            cover_cache.pop(next(iter(cover_cache)))
        cover_cache[key] = r
        return {**r, "guess": guess}

    # --- mensajes rápidos, waypoints, grupo y la base ---
    @app.get("/api/canned")
    def canned():
        return act(radio.canned)

    @app.post("/api/canned")
    def canned_set(body: dict):
        act(radio.set_canned, list(body.get("messages") or []))
        return radio._canned

    @app.post("/api/waypoints")
    def waypoint_new(body: dict):
        try:
            return radio.send_waypoint(str(body.get("name", "")), str(body.get("description", "")),
                                       float(body["lat"]), float(body["lon"]), int(body.get("icon") or 0),
                                       float(body.get("expireHours") or 0), int(body.get("channel") or 0))
        except (KeyError, TypeError) as e:
            raise HTTPException(400, f"Faltan datos ({e})")
        except (ValueError, RuntimeError) as e:
            raise HTTPException(400, str(e))

    @app.delete("/api/waypoints/{wid}")
    def waypoint_delete(wid: int):
        act(radio.delete_waypoint, wid)
        return {"ok": True}

    @app.get("/api/group")
    def group_get(request: Request):
        g = act(radio.group)
        if request.state.who[1] != "admin":
            g.pop("url", None)  # el link y el QR llevan la clave del grupo
            for x in g.get("groups", []):
                x.pop("url", None)
        return g

    @app.post("/api/group/join")
    def group_join(body: dict):
        act(radio.join_group, str(body.get("url", "")))
        return act(radio.group)

    @app.post("/api/group/create")
    def group_create(body: dict):
        act(radio.create_group, str(body.get("name", "")))
        return act(radio.group)

    @app.post("/api/group/rename")
    def group_rename(body: dict):
        act(radio.rename_group, str(body.get("name", "")), int(body.get("index") or 0))
        return act(radio.group)

    @app.post("/api/group/check")
    def group_check(body: dict):
        return act(radio.check_group, str(body.get("url", "")))

    @app.post("/api/group/add")
    def group_add(body: dict):
        if body.get("url"):
            act(radio.add_group, str(body["url"]))
        else:
            act(radio.add_new_group, str(body.get("name", "")))
        return act(radio.group)

    @app.post("/api/group/primary/{index}")
    def group_primary(index: int):
        act(radio.make_primary, index)
        return act(radio.group)

    @app.post("/api/group/leave/{index}")
    def group_leave(index: int):
        act(radio.leave_group, index)
        return act(radio.group)

    @app.post("/api/group/position/{index}")
    def group_position(index: int):
        act(radio.send_position_to, index)
        return {"ok": True}

    @app.post("/api/base/owner")
    def base_owner(body: dict):
        act(radio.set_owner, str(body.get("long", "")), str(body.get("short", "")), body.get("role") or None)
        return {"ok": True}

    # --- conexión: con qué nodo (USB o Bluetooth) ---
    link_file = data_dir / "conexion.json" if data_dir else None

    @app.get("/api/link")
    def link_get():
        return radio.link()

    @app.get("/api/link/scan")
    def link_scan():
        out = {"usb": radio.scan_usb(), "ble": [], "bleError": None}
        try:
            out["ble"] = radio.scan_ble()
        except Exception as e:  # sin Bluetooth en la PC, o apagado
            out["bleError"] = str(e)
        return out

    @app.post("/api/link")
    def link_set(body: dict):
        port, ble = (body.get("port") or None), (body.get("ble") or None)
        radio.set_link(port, ble)  # sin ninguno: automático (USB o Bluetooth emparejado, el que haya)
        if link_file:
            link_file.write_text(json.dumps({"port": port, "ble": ble}), encoding="utf-8")
        return radio.link()

    @app.post("/api/link/pair")
    def link_pair(body: dict):
        """Emparejar por Bluetooth con el PIN del nodo (por defecto 123456), como en la app."""
        address, pin = body.get("address") or "", str(body.get("pin") or "").strip()
        if not address or not pin.isdigit() or len(pin) != 6:
            raise HTTPException(400, "El PIN son 6 números")
        try:
            return {"result": radio.pair_ble(address, pin)}
        except Exception as e:
            raise HTTPException(409, str(e))

    @app.post("/api/link/unpair")
    def link_unpair(body: dict):
        try:
            radio.unpair_ble(body.get("address") or "")
        except Exception as e:
            raise HTTPException(409, str(e))
        return {"ok": True}

    @app.get("/api/base/config")
    def base_config():
        return act(radio.base_config)

    @app.post("/api/base/config")
    def base_config_set(body: dict):
        act(radio.set_base_config, body)
        return {"ok": True}  # la base se está reconectando: la config nueva se lee cuando vuelve

    @app.post("/api/base/reboot")
    def base_reboot():
        act(radio.reboot)
        return {"ok": True}

    @app.post("/api/base/role")
    def base_role(body: dict):
        act(radio.set_role, str(body.get("role", "")))
        return {"ok": True}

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
        who = auth.who(sock.client.host if sock.client else None, sock.cookies.get(COOKIE))
        if not who:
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
