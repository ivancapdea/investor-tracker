"""
Control de acceso a la API.

- Desde este mismo equipo (localhost) no hace falta clave.
- El servidor solo escucha en 127.0.0.1. Los demás dispositivos entran a través de
  `tailscale serve --bg 8000`, que actúa como proxy local: esas peticiones
  traen cabeceras X-Forwarded-* y exigen APP_ACCESS_TOKEN (.env) en la cabecera X-Access-Token.
  Si no está definido, solo se admite acceso desde este equipo.
- Las peticiones que el navegador envía desde otras webs se rechazan siempre.
"""

import hmac
import re
from urllib.parse import unquote, urlsplit

from fastapi import Request
from fastapi.responses import JSONResponse

from configuracion import read_settings

TOKEN_HEADER = "X-Access-Token"
PUBLIC_PATHS = {"/api/health"}
# La documentación interactiva de FastAPI describe toda la API: solo este equipo o con clave
PROTECTED_PATHS = {"/docs", "/docs/oauth2-redirect", "/redoc", "/openapi.json"}
# Cabeceras que añade un proxy (tailscale serve): la petición viene de otro dispositivo
_PROXY_HEADERS = ("x-forwarded-for", "x-forwarded-host", "forwarded", "tailscale-user-login")

_LOOPBACK_CLIENTS = {"127.0.0.1", "::1"}
_LOCAL_HOSTNAMES = {"localhost", "127.0.0.1", "::1"}

# Servidor de desarrollo de Vite (puerto 5173), solo en este equipo
DEV_ORIGIN_REGEX = r"^http://(localhost|127\.0\.0\.1):5173$"
_dev_origin = re.compile(DEV_ORIGIN_REGEX)


def _is_local(request: Request) -> bool:
    """Conexión desde este equipo dirigida a localhost (descarta proxys y DNS rebinding)."""
    return (
        request.client is not None
        and request.client.host in _LOOPBACK_CLIENTS
        and request.url.hostname in _LOCAL_HOSTNAMES
        and not any(header in request.headers for header in _PROXY_HEADERS)
    )


def _is_trusted_origin(request: Request) -> bool:
    origin = request.headers.get("origin")
    if origin is None:
        return True
    hosts = {request.headers.get("host")}
    # Si tailscale serve no conserva Host, el nombre público llega en X-Forwarded-Host
    if request.client is not None and request.client.host in _LOOPBACK_CLIENTS:
        hosts.add(request.headers.get("x-forwarded-host"))
    return urlsplit(origin).netloc in hosts or bool(_dev_origin.match(origin))


def _deny(status: int, code: str, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status, content={"detail": detail, "code": code})


async def require_access(request: Request, call_next):
    path = request.url.path
    protected = path.startswith("/api") or path in PROTECTED_PATHS
    if not protected or path in PUBLIC_PATHS or request.method == "OPTIONS":
        return await call_next(request)

    if not _is_trusted_origin(request):
        return _deny(403, "origin_not_allowed", "Origen no permitido.")

    if not _is_local(request):
        token = read_settings().access_token
        if not token:
            return _deny(
                403,
                "remote_disabled",
                "Acceso remoto desactivado. Define APP_ACCESS_TOKEN en el archivo .env del servidor y reinicia la app.",
            )
        # El frontend la envía codificada (%XX) porque las cabeceras no admiten cualquier carácter
        sent = unquote(request.headers.get(TOKEN_HEADER, ""))
        if not hmac.compare_digest(sent.encode(), token.encode()):
            return _deny(401, "token_required", "Clave de acceso necesaria o incorrecta.")

    return await call_next(request)
