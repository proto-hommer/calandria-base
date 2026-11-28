"""Acceso desde otros aparatos de la red de casa (--lan): con clave. Desde esta misma PC no pide nada."""
import hashlib
import hmac
import secrets
from pathlib import Path

COOKIE = "calandria_base"
LOCAL = {"127.0.0.1", "::1", "localhost"}
ALPHABET = "abcdefghjkmnpqrstuvwxyz23456789"  # sin letras que se confunden (l/1, o/0)


def load_password(path: Path) -> str:
    """La clave queda en data/clave.txt. Si no existe, se inventa una de 10 letras y números."""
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


class Auth:
    def __init__(self, password: str | None):
        self.password = password  # None = solo esta PC: no hace falta clave
        self.token = hmac.new(password.encode(), b"calandria-base", hashlib.sha256).hexdigest() if password else ""

    def is_local(self, host: str | None) -> bool:
        return (host or "") in LOCAL

    def ok(self, host: str | None, cookie: str | None) -> bool:
        if self.is_local(host) or not self.password:
            return True
        return bool(cookie) and hmac.compare_digest(cookie, self.token)

    def check(self, typed: str) -> bool:
        return bool(self.password) and hmac.compare_digest(typed.strip().encode(), self.password.encode())


LOGIN_PAGE = """<!doctype html><html lang="es" data-theme="night"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>Calandria Base</title>
<link rel="stylesheet" href="/static/style.css"></head><body>
<form class="login" method="post" action="/login">
  <div class="label">Calandria Base</div>
  <h1>Entrar</h1>
  <p class="muted">La clave está en la PC de la base, en <span class="mono">data/clave.txt</span> (y en la ventana del programa).</p>
  <input name="clave" type="password" autocomplete="current-password" placeholder="Clave" autofocus>
  {error}
  <button class="btn primary" type="submit">Entrar</button>
</form></body></html>"""
