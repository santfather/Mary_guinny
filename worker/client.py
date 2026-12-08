"""Клиент worker API Mary Studio (WP-06, вынесен в WP-N3).

Модуль общий для воркеров: `worker/fake_worker.py` (ffmpeg) и
`worker/ltx_worker.py` (ComfyUI LTX-2.3 MLX). Здесь только HTTP-вызовы
существующего контракта `/api/worker/*` и локальная проверка результата,
чтобы оба воркера не дублировали протокол.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path


FAIL_MESSAGE_MAX = 500


class WorkerError(RuntimeError):
    """Ошибка вызова worker API; `status` — HTTP-код или `None` (сеть/таймаут)."""

    def __init__(self, message: str, *, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status

    @property
    def transient(self) -> bool:
        """Сеть, таймаут или 5xx: backend может ответить на следующем опросе.

        4xx (409 lease_not_owned, 401, 404) — окончательный ответ сервера.
        """

        return self.status is None or self.status >= 500


@dataclass(frozen=True)
class ClaimedJob:
    job_id: str
    attempt_id: str
    kind: str
    inputs: dict[str, object]
    output_prefix: str


class WorkerClient:
    """Минимальный HTTP-клиент worker API на stdlib."""

    def __init__(self, base_url: str, token: str, timeout: float = 30.0) -> None:
        self.base_url = base_url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def _request(
        self,
        method: str,
        path: str,
        *,
        body: dict[str, object] | None = None,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> object | None:
        payload = data if data is not None else (
            json.dumps(body).encode("utf-8") if body is not None else None
        )
        request = urllib.request.Request(self.base_url + path, data=payload, method=method)
        request.add_header("Authorization", f"Bearer {self.token}")
        if body is not None:
            request.add_header("Content-Type", "application/json")
        for key, value in (headers or {}).items():
            request.add_header(key, value)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response:
                raw = response.read()
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise WorkerError(
                f"{method} {path} -> {error.code}: {detail}", status=error.code
            ) from error
        except urllib.error.URLError as error:
            raise WorkerError(f"{method} {path} failed: {error.reason}") from error
        except TimeoutError as error:
            # Таймаут чтения ответа приходит не как URLError, а как socket timeout.
            raise WorkerError(f"{method} {path} timed out") from error
        return json.loads(raw) if raw else None

    def claim(
        self, worker_name: str, *, lease_seconds: int = 60, kinds: list[str] | None = None
    ) -> ClaimedJob | None:
        body = {
            "worker_name": worker_name,
            "kinds": kinds or ["render_video", "quick_generate"],
            "lease_seconds": lease_seconds,
        }
        result = self._request("POST", "/api/worker/claim", body=body)
        if result is None:
            return None
        return ClaimedJob(
            job_id=str(result["job_id"]),
            attempt_id=str(result["attempt_id"]),
            kind=str(result["kind"]),
            inputs=dict(result.get("inputs") or {}),
            output_prefix=str(result.get("output_prefix") or ""),
        )

    def heartbeat(
        self,
        job_id: str,
        worker_name: str,
        *,
        progress: float | None = None,
        stage: str | None = None,
        lease_seconds: int = 60,
    ) -> dict[str, object]:
        result = self._request(
            "POST",
            f"/api/worker/jobs/{job_id}/heartbeat",
            body={
                "worker_name": worker_name,
                "progress": progress,
                "stage": stage,
                "lease_seconds": lease_seconds,
            },
        )
        return dict(result or {})

    def link_external(
        self, job_id: str, worker_name: str, external_id: str
    ) -> dict[str, object]:
        """Сообщает prompt_id ComfyUI (WP-M4) для восстановления после рестарта."""

        result = self._request(
            "POST",
            f"/api/worker/jobs/{job_id}/external",
            body={"worker_name": worker_name, "external_id": external_id},
        )
        return dict(result or {})

    def upload_artifact(
        self,
        job_id: str,
        worker_name: str,
        kind: str,
        source: Path,
        mime_type: str,
    ) -> dict[str, object]:
        data = source.read_bytes()
        digest = hashlib.sha256(data).hexdigest()
        query = urllib.parse.urlencode({"worker_name": worker_name, "kind": kind})
        result = self._request(
            "POST",
            f"/api/worker/jobs/{job_id}/artifacts?{query}",
            data=data,
            headers={"X-Content-SHA256": digest, "Content-Type": mime_type},
        )
        return dict(result or {})

    def complete(
        self,
        job_id: str,
        worker_name: str,
        *,
        duration_s: float | None = None,
        native_fps: float | None = None,
        workflow_version: str | None = None,
        model_hash: str | None = None,
        seed: int | None = None,
        parameters: dict[str, object] | None = None,
        peak_mem_mb: int | None = None,
    ) -> dict[str, object]:
        result = self._request(
            "POST",
            f"/api/worker/jobs/{job_id}/complete",
            body={
                "worker_name": worker_name,
                "duration_s": duration_s,
                "native_fps": native_fps,
                "workflow_version": workflow_version,
                "model_hash": model_hash,
                "seed": seed,
                "parameters": parameters,
                "peak_mem_mb": peak_mem_mb,
            },
        )
        return dict(result or {})

    def fail(
        self,
        job_id: str,
        worker_name: str,
        error_code: str,
        *,
        retryable: bool = False,
        message: str | None = None,
    ) -> dict[str, object]:
        result = self._request(
            "POST",
            f"/api/worker/jobs/{job_id}/fail",
            body={
                "worker_name": worker_name,
                "error_code": error_code,
                "retryable": retryable,
                # Сервер принимает не больше 500 символов; хвост трейсбека информативнее начала.
                "message": message if message is None or len(message) <= FAIL_MESSAGE_MAX
                else "…" + message[-(FAIL_MESSAGE_MAX - 1):],
            },
        )
        return dict(result or {})

    def resume(self, worker_name: str) -> dict[str, object]:
        result = self._request(
            "POST", "/api/worker/resume", body={"worker_name": worker_name}
        )
        return dict(result or {})

    def series_next(
        self, worker_name: str, *, run_id: str | None = None
    ) -> dict[str, object]:
        """Следующий шаг прогона серии (WP-N4): `queued` / `running` / `paused`…

        Без `run_id` сервер берёт единственный активный прогон.
        """

        body: dict[str, object] = {"worker_name": worker_name}
        if run_id:
            body["run_id"] = run_id
        result = self._request("POST", "/api/worker/series/next", body=body)
        return dict(result or {})

    def get_presets(self) -> dict[str, object]:
        """Рекомендация пресета рендера (WP-M7); эндпоинт только читает."""

        result = self._request("GET", "/api/worker/presets")
        return dict(result or {})

    def series_pause(self, run_id: str) -> dict[str, object]:
        """Thermal Pause (WP-THERMAL-02): штатная пауза прогона человеком/воркером."""

        result = self._request("POST", f"/api/worker/series/{run_id}/pause")
        return dict(result or {})

    def series_resume(self, run_id: str) -> dict[str, object]:
        result = self._request("POST", f"/api/worker/series/{run_id}/resume")
        return dict(result or {})

    def download(self, content_url: str, destination: Path) -> str:
        """Скачивает вход job (`/api/worker/jobs/{id}/inputs/...`) с токеном воркера.

        Ошибки HTTP/сети приводятся к `WorkerError`, как у остальных вызовов:
        иначе `urllib.HTTPError` обходит обработчики воркера и роняет процесс.
        """

        if not content_url.startswith("/api/worker/"):
            raise WorkerError(
                f"download {content_url}: воркер читает только /api/worker/* "
                "(обновите backend: DECISIONS §4.34)"
            )
        request = urllib.request.Request(self.base_url + content_url)
        request.add_header("Authorization", f"Bearer {self.token}")
        digest = hashlib.sha256()
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as response, \
                    destination.open("wb") as handle:
                for chunk in iter(lambda: response.read(1 << 20), b""):
                    digest.update(chunk)
                    handle.write(chunk)
        except urllib.error.HTTPError as error:
            detail = error.read().decode("utf-8", errors="replace")
            raise WorkerError(
                f"GET {content_url} -> {error.code}: {detail}", status=error.code
            ) from error
        except (urllib.error.URLError, TimeoutError) as error:
            reason = getattr(error, "reason", error)
            raise WorkerError(f"GET {content_url} failed: {reason}") from error
        return digest.hexdigest()


def probe_duration(path: Path, *, ffprobe: str = "ffprobe") -> tuple[float, bool]:
    """Локальная проверка медиа перед отправкой (ffprobe)."""

    command = [
        ffprobe,
        "-v",
        "error",
        "-show_entries",
        "format=duration:stream=codec_type",
        "-of",
        "json",
        str(path),
    ]
    completed = subprocess.run(command, check=True, capture_output=True)
    payload = json.loads(completed.stdout or b"{}")
    duration = float(payload.get("format", {}).get("duration") or 0.0)
    has_video = any(
        stream.get("codec_type") == "video" for stream in payload.get("streams", [])
    )
    return duration, has_video
