"""STAGE 1: cookie-сессия для браузерных media-запросов (S-02, вариант A).

`<img>`/`<video>` не умеют отправлять кастомный header, поэтому после
аутентификации по `X-Mary-Token` браузер получает подписанную HttpOnly cookie.
Vite dev-proxy инжектит header, поэтому токен не попадает в JS.
"""

from __future__ import annotations

from fastapi import APIRouter, Request, Response

from app.auth import session_value

router = APIRouter(prefix="/api", tags=["session"])


@router.post("/session")
def create_session(request: Request) -> Response:
    settings = request.app.state.settings
    response = Response(
        content='{"ok":true,"expires_in":%d}' % settings.session_ttl_seconds,
        media_type="application/json",
    )
    response.set_cookie(
        key=settings.session_cookie_name,
        value=session_value(settings.api_token),
        max_age=settings.session_ttl_seconds,
        httponly=True,
        samesite="strict",
        secure=settings.session_secure,
        path="/api",
    )
    response.headers["Cache-Control"] = "no-store"
    return response


@router.delete("/session")
def delete_session(request: Request) -> Response:
    settings = request.app.state.settings
    response = Response(content='{"ok":true}', media_type="application/json")
    response.delete_cookie(
        key=settings.session_cookie_name,
        path="/api",
        httponly=True,
        samesite="strict",
        secure=settings.session_secure,
    )
    response.headers["Cache-Control"] = "no-store"
    return response
