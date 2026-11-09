"""STAGE 1 regression tests for the local auth boundary (S-01/S-02/S-03/T-08)."""

from __future__ import annotations

import uuid

import pytest
from fastapi.testclient import TestClient

from app.auth import (
    constant_time_equal,
    host_allowed,
    origin_allowed,
    session_valid,
    session_value,
)
from app.main import create_app


def _client(app, *, token: str | None = None) -> TestClient:
    client = TestClient(app, base_url="http://127.0.0.1")
    if token is not None:
        client.headers.update({"X-Mary-Token": token})
    return client


def test_public_api_requires_authentication(test_settings) -> None:
    app = create_app(test_settings())
    try:
        with _client(app) as client:
            assert client.get("/api/projects").status_code == 401
            assert client.get("/health").status_code == 200
            assert client.get("/api/health").status_code == 200
    finally:
        app.state.engine.dispose()


def test_valid_header_and_bearer_tokens(test_settings) -> None:
    app = create_app(test_settings())
    token = app.state.settings.api_token
    try:
        with _client(app, token=token) as client:
            assert client.get("/api/projects").status_code == 200
        with _client(app) as client:
            response = client.get(
                "/api/projects", headers={"Authorization": f"Bearer {token}"}
            )
            assert response.status_code == 200
    finally:
        app.state.engine.dispose()


def test_invalid_and_non_ascii_tokens_are_401(test_settings) -> None:
    app = create_app(test_settings())
    try:
        with _client(app, token="wrong-token") as client:
            assert client.get("/api/projects").status_code == 401
            # HTTP headers are bytes; latin-1 keeps the non-ASCII case reachable
            # without Python's ASCII header encoder raising before the server.
            response = client.get(
                "/api/projects", headers={"X-Mary-Token": "ü".encode("latin-1")}
            )
            assert response.status_code == 401
    finally:
        app.state.engine.dispose()


def test_evil_host_is_rejected(test_settings) -> None:
    app = create_app(test_settings())
    try:
        with _client(app, token=app.state.settings.api_token) as client:
            response = client.get("/api/projects", headers={"Host": "evil.example"})
            assert response.status_code == 400
    finally:
        app.state.engine.dispose()


def test_evil_origin_is_rejected(test_settings) -> None:
    app = create_app(test_settings())
    token = app.state.settings.api_token
    try:
        with _client(app, token=token) as client:
            response = client.post(
                "/api/session", headers={"Origin": "https://evil.example"}
            )
            assert response.status_code == 403
            allowed = client.post(
                "/api/session", headers={"Origin": "http://127.0.0.1:5173"}
            )
            assert allowed.status_code == 200
    finally:
        app.state.engine.dispose()


def test_session_cookie_allows_requests_and_logout(test_settings) -> None:
    app = create_app(test_settings())
    token = app.state.settings.api_token
    try:
        with _client(app, token=token) as client:
            created = client.post("/api/session")
            assert created.status_code == 200
            client.headers.pop("X-Mary-Token", None)
            assert client.get("/api/projects").status_code == 200
            assert client.delete("/api/session").status_code == 200
            assert client.get("/api/projects").status_code == 401
    finally:
        app.state.engine.dispose()


def test_bodyless_post_requires_auth(test_settings) -> None:
    app = create_app(test_settings())
    try:
        with _client(app) as client:
            response = client.post(
                f"/api/reference-assets/{uuid.uuid4()}/approve"
            )
            assert response.status_code == 401
    finally:
        app.state.engine.dispose()


def test_multipart_and_artifact_content_require_auth(test_settings) -> None:
    app = create_app(test_settings())
    try:
        with _client(app) as client:
            multipart = client.post(
                f"/api/projects/{uuid.uuid4()}/references",
                params={"kind": "uploaded"},
                files={"file": ("x.png", b"x", "image/png")},
            )
            assert multipart.status_code == 401
            content = client.get(f"/api/artifacts/{uuid.uuid4()}/content")
            assert content.status_code == 401
    finally:
        app.state.engine.dispose()


def test_worker_token_cannot_access_public_api(test_settings) -> None:
    app = create_app(test_settings())
    try:
        with _client(app, token=app.state.settings.worker_token) as client:
            assert client.get("/api/projects").status_code == 401
    finally:
        app.state.engine.dispose()


def test_version_is_public_and_has_no_secret(test_settings) -> None:
    app = create_app(test_settings())
    try:
        with _client(app) as client:
            response = client.get("/api/version")
            assert response.status_code == 200
            payload = response.json()
            assert payload["api"] == "mary-studio"
            assert "build_sha" in payload
            assert "dirty" in payload
            assert "started_at" in payload
            assert app.state.settings.api_token not in str(payload)
    finally:
        app.state.engine.dispose()


def test_token_file_fallback(test_settings, tmp_path) -> None:
    token_file = tmp_path / "api-token"
    token_file.write_text("file-api-token-0123456789", encoding="utf-8")
    app = create_app(
        test_settings(api_token="", api_token_file=token_file)
    )
    try:
        with _client(app, token="file-api-token-0123456789") as client:
            assert client.get("/api/projects").status_code == 200
    finally:
        app.state.engine.dispose()


def test_weak_or_shared_tokens_are_rejected(test_settings) -> None:
    with pytest.raises(RuntimeError):
        create_app(test_settings(worker_token="change-me"))
    with pytest.raises(RuntimeError):
        create_app(test_settings(worker_token="short"))
    with pytest.raises(RuntimeError):
        create_app(
            test_settings(
                api_token="same-token-0123456789",
                worker_token="same-token-0123456789",
            )
        )


def test_session_helpers() -> None:
    assert constant_time_equal("ü", "ü")
    assert not constant_time_equal("ü", "x")
    assert host_allowed("127.0.0.1:8000", ("127.0.0.1",))
    assert host_allowed("[::1]:8000", ("::1",))
    assert not host_allowed("evil.example", ("127.0.0.1",))
    assert origin_allowed(None, ())
    assert origin_allowed("http://127.0.0.1:5173/", ("http://127.0.0.1:5173",))
    assert not origin_allowed("https://evil.example", ("http://127.0.0.1:5173",))
    value = session_value("secret-token-0123456789", now=1000)
    assert session_valid("secret-token-0123456789", value, ttl=60, now=1010)
    assert not session_valid("secret-token-0123456789", value, ttl=60, now=2000)
    assert not session_valid("other-token-0123456789", value, ttl=60, now=1010)
    # Ротация токена инвалидирует старые cookie (нужен restart/новая сессия).
    assert not session_valid(
        "rotated-token-0123456789", value, ttl=60, now=1010
    )


def test_security_headers_are_nosniff(test_settings) -> None:
    app = create_app(test_settings())
    try:
        with _client(app) as client:
            response = client.get("/health")
            assert response.status_code == 200
            assert response.headers["x-content-type-options"] == "nosniff"
            assert response.headers["x-frame-options"] == "DENY"
            assert response.headers["referrer-policy"] == "no-referrer"
    finally:
        app.state.engine.dispose()
