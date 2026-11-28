"""Quién entra a la página.

- Desde esta misma PC: entra sin clave, como administrador.
- Desde otro aparato (--lan, o publicada afuera): usuario y contraseña.
  - Administrador: el usuario "base" con la clave de data/clave.txt, y los que se agreguen como administradores.
  - Usuarios del bot: solo ven la página del asistente (/asistente) y pueden preguntarle al bot. No ven el mapa,
    los mensajes ni los nodos (ahí están las posiciones y el chat privado del grupo).
Las contraseñas se guardan con PBKDF2 (nunca en claro) en data/usuarios.json.
"""
import hashlib
import hmac
import json
import secrets
import threading
from pathlib import Path

COOKIE = "calandria_base"
LOCAL = {"127.0.0.1", "::1", "localhost"}
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # sin letras que se confunden (l/1, o/0)
ROLES = ("admin", "bot")
ITER = 200_000


def load_password(path: Path) -> str:
    """La clave de "base" queda en data/clave.txt. Si no existe, se inventa una de 10 letras y números."""
    try:
        pw = path.read_text("utf-8").strip()
        if pw:
            return pw
    except OSError:
        pass
    pw = "".join(secrets.choice(ALPHABET) for _ in range(10))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(pw + "\n", "utf-8")
    return pw


def _hash(password: str, salt: bytes) -> str:
    return hashlib.pbkdf2_hmac("sha256", password.encode(), salt, ITER).hex()


class Auth:
    def __init__(self, data_dir: Path, password: str | None):
        self.password = password  # None = solo esta PC
        self.path = data_dir / "usuarios.json"
        self.lock = threading.Lock()
        secret_file = data_dir / "secreto"
        try:
            self.secret = bytes.fromhex(secret_file.read_text().strip())
        except (OSError, ValueError):
            self.secret = secrets.token_bytes(32)
            data_dir.mkdir(parents=True, exist_ok=True)
            secret_file.write_text(self.secret.hex())
        try:
            self.users = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            self.users = {}

    # --- sesión ---
    def _sign(self, user: str, role: str, ver: str) -> str:
        return hmac.new(self.secret, f"{user}|{role}|{ver}".encode(), hashlib.sha256).hexdigest()

    def _ver(self, user: str) -> str:
        """Cambia con la contraseña: al cambiarla o borrar al usuario, sus sesiones dejan de valer."""
        if user == "base":
            return hashlib.sha256((self.password or "").encode()).hexdigest()[:8]
        u = self.users.get(user)
        return u["hash"][:8] if u else ""

    def token(self, user: str, role: str) -> str:
        return f"{user}|{role}|{self._sign(user, role, self._ver(user))}"

    def who(self, host: str | None, cookie: str | None) -> tuple[str, str] | None:
        """(usuario, rol) de quien pide, o None si tiene que entrar."""
        if (host or "") in LOCAL or not self.password:
            return ("esta PC", "admin")
        if not cookie or cookie.count("|") != 2:
            return None
        user, role, sig = cookie.split("|")
        if role not in ROLES or not self._ver(user):
            return None
        if user != "base" and self.users.get(user, {}).get("role") != role:
            return None
        if not hmac.compare_digest(sig, self._sign(user, role, self._ver(user))):
            return None
        return (user, role)

    def login(self, user: str, password: str) -> str | None:
        """El rol si usuario y contraseña están bien."""
        user = user.strip().lower()
        if user == "base" or (not user and self.password):
            if self.password and hmac.compare_digest(password.strip().encode(), self.password.encode()):
                return "admin"
            return None
        u = self.users.get(user)
        if u and hmac.compare_digest(_hash(password, bytes.fromhex(u["salt"])), u["hash"]):
            return u["role"]
        return None

    # --- usuarios ---
    def list(self) -> list[dict]:
        return [{"user": "base", "role": "admin", "fixed": True}] + [
            {"user": k, "role": v["role"]} for k, v in sorted(self.users.items())]

    def set_user(self, user: str, password: str, role: str):
        user = user.strip().lower()
        if not user or not all(c.isalnum() or c in "._-" for c in user) or len(user) > 32:
            raise ValueError("Usuario: letras, números, punto, guion; hasta 32")
        if user in ("base", "esta pc"):
            raise ValueError("Ese nombre está reservado")
        if role not in ROLES:
            raise ValueError("Rol inválido")
        if len(password) < 8:
            raise ValueError("La contraseña tiene que tener 8 caracteres o más")
        salt = secrets.token_bytes(16)
        with self.lock:
            self.users[user] = {"salt": salt.hex(), "hash": _hash(password, salt), "role": role}
            self._save()

    def delete_user(self, user: str):
        with self.lock:
            if self.users.pop(user, None) is None:
                raise ValueError("No existe ese usuario")
            self._save()

    def _save(self):
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self.users, indent=2), "utf-8")
        tmp.replace(self.path)


LOGIN_PAGE = """<!doctype html><html lang="es" data-theme="night"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Calandria Base</title>
<link rel="stylesheet" href="/static/style.css"></head><body>
<form class="login" method="post" action="/login">
  <div class="label">Calandria Base</div>
  <h1>Entrar</h1>
  <input name="usuario" type="text" autocomplete="username" placeholder="Usuario" autocapitalize="none" autofocus>
  <input name="clave" type="password" autocomplete="current-password" placeholder="Contraseña">
  {error}
  <button class="btn primary" type="submit">Entrar</button>
  <p class="muted">¿No tenés usuario? Pedíselo a quien maneja la base.</p>
</form></body></html>"""
