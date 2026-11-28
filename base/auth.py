"""Quién entra a la página.

- Desde esta misma PC: entra sin clave, como administrador.
- Desde otro aparato: después de la intro, usuario y contraseña, o "Entrar sin usuario".
  - admin: como estar en la PC de la base. El usuario "base" (clave en data/clave.txt) y los que se agreguen así.
  - user: el cliente completo y el bot de IA, sin tocar la configuración de la base ni del grupo.
  - guest (sin usuario): el cliente común (mensajes, mapa, nodos, grupo), sin IA y sin configurar nada.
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
ROLES = ("admin", "user")
SESSION_ROLES = ROLES + ("guest",)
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
        if role == "guest":
            return f"invitado|guest|{self._sign('invitado', 'guest', 'guest')}"
        return f"{user}|{role}|{self._sign(user, role, self._ver(user))}"

    def who(self, host: str | None, cookie: str | None) -> tuple[str, str] | None:
        """(usuario, rol) de quien pide, o None si tiene que entrar."""
        if (host or "") in LOCAL or not self.password:
            return ("esta PC", "admin")
        if not cookie or cookie.count("|") != 2:
            return None
        user, role, sig = cookie.split("|")
        if role == "guest" and user == "invitado":
            return ("invitado", "guest") if hmac.compare_digest(sig, self._sign(user, role, "guest")) else None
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
            return "user" if u["role"] == "bot" else u["role"]  # "bot" era el nombre viejo de "user"
        return None

    # --- usuarios ---
    def list(self) -> list[dict]:
        return [{"user": "base", "role": "admin", "fixed": True}] + [
            {"user": k, "role": "user" if v["role"] == "bot" else v["role"]} for k, v in sorted(self.users.items())]

    def set_user(self, user: str, password: str, role: str):
        user = user.strip().lower()
        if not user or not all(c.isalnum() or c in "._-" for c in user) or len(user) > 32:
            raise ValueError("Usuario: letras, números, punto, guion; hasta 32")
        if user in ("base", "esta pc", "invitado"):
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
<script>try { document.documentElement.dataset.theme = localStorage.getItem("theme") || "night"; } catch {}</script>
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Barlow&display=swap">
<link rel="stylesheet" href="/static/style.css"></head><body>
<form class="login" method="post" action="/login">
  <div class="label">Calandria Base · {base}</div>
  <h1>Entrar</h1>
  <input name="usuario" type="text" autocomplete="username" placeholder="Usuario" autocapitalize="none" autofocus>
  <input name="clave" type="password" autocomplete="current-password" placeholder="Contraseña">
  {error}
  <button class="btn primary" type="submit">Entrar</button>
  <button class="btn" type="submit" formaction="/login/invitado">Entrar sin usuario</button>
  <p class="muted">Sin usuario ves los mensajes, el mapa, los nodos y el grupo, sin el bot de IA y sin cambiar la
    configuración. Con usuario es como estar en la PC de la base.</p>
</form>
<script src="/static/intro.js"></script></body></html>"""
