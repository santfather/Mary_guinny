"""STAGE 1: локальная auth-граница Mary Studio (S-01/S-02/S-03).

Схема (согласована с человеком, вариант A):
- пользовательский API защищён токеном из env/файла 0600;
- браузер получает HttpOnly SameSite=Strict cookie через `POST /api/session`;
- Vite dev-proxy инжектит `X-Mary-Token`, поэтому токен не попадает в JS/URL;
- worker API имеет отдельный токен и не принимает пользовательскую cookie.

Модуль намеренно не логирует токены и cookie.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
from collections.abc import Iterable
from http.cookies import SimpleCookie

from starlette.types import ASGIApp, Receive, Scope, Send

TOKEN_HEADER = "x-mary-token"
SESSION_VERSION = "v1"
EXEMPT_PATHS = frozenset({"/api/health", "/api/version"})
EXEMPT_PREFIXES = ("/docs", "/redoc", "/openapi.json")


def parse_csv(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(",") if part.strip())


def host_allowed(host_header: str | None, allowed: Iterable[str]) -> bool:
    """Проверяет Host без порта; поддерживает IPv4/hostname и `[IPv6]`."""

    if not host_header:
        return False
    host = host_header.strip().lower()
    if host.startswith("[") and "]" in host:
        host = host[1 : host.index("]")]
    elif ":" in host:
        host = host.rsplit(":", 1)[0]
    return host in {item.strip().lower() for item in allowed if item.strip()}


def origin_allowed(origin: str | None, allowed: Iterable[str]) -> bool:
    if origin is None:
        return True
    normalized = origin.strip().rstrip("/").lower()
    return normalized in {
        item.strip().rstrip("/").lower() for item in allowed if item.strip()
    }


def constant_time_equal(provided: str, expected: str) -> bool:
    """Сравнение без TypeError на non-ASCII (S-01)."""

    try:
        return hmac.compare_digest(provided.encode("utf-8"), expected.encode("utf-8"))
    except (UnicodeEncodeError, TypeError):
        return False


def cookie_value(header: str | None, name: str) -> str | None:
    if not header:
        return None
    try:
        jar = SimpleCookie()
        jar.load(header)
    except Exception:  # noqa: BLE001 - malformed Cookie не должен давать 500
        return None
    morsel = jar.get(name)
    return morsel.value if morsel is not None else None


def _signature(secret: str, issued: int) -> str:
    message = f"{SESSION_VERSION}:{issued}".encode("ascii")
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def session_value(secret: str, *, now: int | None = None) -> str:
    issued = int(time.time() if now is None else now)
    return f"{SESSION_VERSION}:{issued}:{_signature(secret, issued)}"


def session_valid(
    secret: str,
    value: str | None,
    *,
    ttl: int,
    now: int | None = None,
) -> bool:
    if not value:
        return False
    parts = value.split(":")
    if len(parts) != 3 or parts[0] != SESSION_VERSION:
        return False
    try:
        issued = int(parts[1])
    except ValueError:
        return False
    current = int(time.time() if now is None else now)
    if issued > current + 60 or current - issued > ttl:
        return False
    return constant_time_equal(parts[2], _signature(secret, issued))


class SecurityMiddleware:
    """Host/Origin/auth boundary для HTTP API.

    Порядок: Host → Origin/Sec-Fetch-Site → auth. Worker-роуты пропускаются:
    у них собственный токен и отдельная проверка в `api/worker.py`.
    """

    def __init__(
        self,
        app: ASGIApp,
        *,
        api_token: str,
        allowed_hosts: Iterable[str],
        allowed_origins: Iterable[str],
        session_cookie: str,
        session_ttl: int,
        worker_prefix: str = "/api/worker",
    ) -> None:
        self.app = app
        self.api_token = api_token
        self.allowed_hosts = tuple(allowed_hosts)
        self.allowed_origins = tuple(allowed_origins)
        self.session_cookie = session_cookie
        self.session_ttl = session_ttl
        self.worker_prefix = worker_prefix

    async def __call__(
        self, scope: Scope, receive: Receive, send: Send
    ) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope.get("path", "")
        method = scope.get("method", "GET").upper()
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope.get("headers", [])
        }

        if not host_allowed(headers.get("host"), self.allowed_hosts):
            await self._reject(400, "invalid Host header", send)
            return
        if not origin_allowed(headers.get("origin"), self.allowed_origins):
            await self._reject(403, "origin not allowed", send)
            return
        fetch_site = (headers.get("sec-fetch-site") or "").strip().lower()
        if method not in ("GET", "HEAD", "OPTIONS") and fetch_site == "cross-site":
            await self._reject(403, "cross-site request blocked", send)
            return

        if (
            not path.startswith("/api")
            or path in EXEMPT_PATHS
            or path.startswith(EXEMPT_PREFIXES)
        ):
            await self.app(scope, receive, send)
            return
        if path == self.worker_prefix or path.startswith(self.worker_prefix + "/"):
            # Worker API проверяет свой отдельный токен в dependency.
            await self.app(scope, receive, send)
            return

        provided = self._header_token(headers)
        if path == "/api/session" and method == "POST":
            # Cookie не может создать новую сессию: нужен явный header-токен.
            if not constant_time_equal(provided or "", self.api_token):
                await self._reject(401, "invalid API token", send)
                return
            await self.app(scope, receive, send)
            return
        if provided is not None:
            if not constant_time_equal(provided, self.api_token):
                await self._reject(401, "invalid API token", send)
                return
            await self.app(scope, receive, send)
            return
        cookie = cookie_value(headers.get("cookie"), self.session_cookie)
        if session_valid(self.api_token, cookie, ttl=self.session_ttl):
            await self.app(scope, receive, send)
            return
        await self._reject(401, "authentication required", send)

    @staticmethod
    def _header_token(headers: dict[str, str]) -> str | None:
        value = headers.get(TOKEN_HEADER)
        if value:
            return value.strip()
        authorization = headers.get("authorization")
        if authorization:
            scheme, separator, token = authorization.partition(" ")
            if separator and scheme.lower() == "bearer":
                return token.strip()
        return None

    @staticmethod
    async def _reject(status_code: int, detail: str, send: Send) -> None:
        body = json.dumps({"detail": detail}).encode("utf-8")
        headers = [
            (b"content-type", b"application/json"),
            (b"content-length", str(len(body)).encode("ascii")),
        ]
        if status_code == 401:
            headers.append((b"www-authenticate", b"Bearer"))
        await send(
            {"type": "http.response.start", "status": status_code, "headers": headers}
        )
        await send({"type": "http.response.body", "body": body})
