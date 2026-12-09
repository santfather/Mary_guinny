"""DECISIONS §4.34: WorkerClient ходит только в /api/worker/* и только с токеном воркера.

Пользовательский API (`/api/artifacts`, `/api/presets`, `/api/series/*`) после
STAGE 1 принимает только API-токен, поэтому любой вызов воркера вне
`/api/worker/*` получает 401. Тест перехватывает `urlopen` и проверяет каждый
метод клиента, а также то, что ошибки скачивания становятся `WorkerError`.
"""

from __future__ import annotations

import hashlib
import io
import json
import sys
import urllib.error
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from worker import client as client_module  # noqa: E402
from worker.client import WorkerClient, WorkerError  # noqa: E402

TOKEN = "worker-token-0123456789"


class _Response(io.BytesIO):
    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()
        return False


@pytest.fixture
def captured(monkeypatch: pytest.MonkeyPatch) -> list:
    calls: list = []

    def fake_urlopen(request, timeout=None):
        calls.append(request)
        if request.full_url.endswith("/content"):
            return _Response(b"frame-bytes")
        if request.full_url.endswith("/claim"):
            return _Response(b"null")
        return _Response(json.dumps({"ok": True}).encode())

    monkeypatch.setattr(client_module.urllib.request, "urlopen", fake_urlopen)
    return calls


def test_every_client_call_targets_worker_api_with_worker_token(
    captured: list, tmp_path: Path
) -> None:
    api = WorkerClient("http://127.0.0.1:8000", TOKEN)
    api.claim("w")
    api.heartbeat("job", "w", progress=0.1)
    api.link_external("job", "w", "prompt")
    source = tmp_path / "out.mp4"
    source.write_bytes(b"video")
    api.upload_artifact("job", "w", "video", source, "video/mp4")
    api.complete("job", "w")
    api.fail("job", "w", "boom")
    api.resume("w")
    api.series_next("w")
    api.get_presets()
    api.series_pause("run")
    api.series_resume("run")
    digest = api.download("/api/worker/jobs/job/inputs/art/content", tmp_path / "start.png")

    assert digest == hashlib.sha256(b"frame-bytes").hexdigest()
    assert (tmp_path / "start.png").read_bytes() == b"frame-bytes"
    assert len(captured) == 12
    for request in captured:
        path = request.full_url.removeprefix("http://127.0.0.1:8000")
        assert path.startswith("/api/worker/"), path
        assert request.get_header("Authorization") == f"Bearer {TOKEN}", path


def test_download_rejects_user_api_url(captured: list, tmp_path: Path) -> None:
    api = WorkerClient("http://127.0.0.1:8000", TOKEN)
    with pytest.raises(WorkerError):
        api.download("/api/artifacts/abc/content", tmp_path / "start.png")
    assert captured == []


def test_download_http_error_is_worker_error(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    """Раньше urllib.HTTPError обходил обработчики и ронял процесс воркера."""

    def failing(request, timeout=None):
        raise urllib.error.HTTPError(
            request.full_url, 401, "Unauthorized", {}, io.BytesIO(b"denied")
        )

    monkeypatch.setattr(client_module.urllib.request, "urlopen", failing)
    api = WorkerClient("http://127.0.0.1:8000", TOKEN)
    with pytest.raises(WorkerError, match="401"):
        api.download("/api/worker/jobs/j/inputs/a/content", tmp_path / "start.png")


def test_read_timeout_is_worker_error(monkeypatch: pytest.MonkeyPatch) -> None:
    def slow(request, timeout=None):
        raise TimeoutError("timed out")

    monkeypatch.setattr(client_module.urllib.request, "urlopen", slow)
    api = WorkerClient("http://127.0.0.1:8000", TOKEN)
    with pytest.raises(WorkerError, match="timed out"):
        api.heartbeat("job", "w")


def test_fail_truncates_long_message_keeping_tail(captured: list) -> None:
    api = WorkerClient("http://127.0.0.1:8000", TOKEN)
    api.fail("job", "w", "flux_failed", message="x" * 2000 + "ValueError: boom")
    body = json.loads(captured[-1].data)
    assert len(body["message"]) == client_module.FAIL_MESSAGE_MAX
    assert body["message"].startswith("…") and body["message"].endswith("ValueError: boom")
    api.fail("job", "w", "flux_failed", message="short")
    assert json.loads(captured[-1].data)["message"] == "short"
