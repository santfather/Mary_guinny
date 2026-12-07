"""Аудит 2026-12-07, п.2: обработчики API не блокируют event loop.

Backend работает одним процессом uvicorn. Синхронная работа (БД, sha256, fsync,
ffprobe/ffmpeg) внутри `async def` останавливала весь API, включая heartbeat
воркера. Поэтому все эндпоинты — обычные `def` (FastAPI запускает их в
threadpool), а тело загрузок читается через `read_body_sync`.
"""

from __future__ import annotations

import inspect

from fastapi.routing import APIRoute


def test_no_async_endpoints(api_client) -> None:
    offenders = [
        f"{sorted(route.methods)} {route.path} -> {route.endpoint.__module__}."
        f"{route.endpoint.__name__}"
        for route in api_client.app.routes
        if isinstance(route, APIRoute) and inspect.iscoroutinefunction(route.endpoint)
    ]
    assert offenders == [], (
        "async-эндпоинт выполняет синхронный код в event loop; сделайте его `def` "
        "и читайте тело через app.api.artifacts.read_body_sync: " + ", ".join(offenders)
    )


def test_large_upload_is_rejected_from_threadpool(api_client) -> None:
    """413 из `read_body_with_limit` доходит через anyio-портал как HTTPException."""

    body = b"x" * 64
    api_client.app.state.settings.reference_upload_max_bytes = 16
    response = api_client.post(
        "/api/quick-generations/inputs",
        content=body,
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 413
