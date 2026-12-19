"""G8: импорт внешнего видео как дубля шота (пролёты из внешнего генератора)."""

from __future__ import annotations

import hashlib
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="нужны ffmpeg и ffprobe")


def _clip(target: Path, *, duration_s: float = 1.0) -> bytes:
    subprocess.run(
        [
            "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
            "-f", "lavfi", "-i", f"color=c=navy:s=128x72:d={duration_s}:r=24",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", str(target),
        ],
        check=True,
        capture_output=True,
        timeout=120,
    )
    return target.read_bytes()


def _post(api_client, shot_id: uuid.UUID, body: bytes, **extra):
    headers = {
        "Content-Type": extra.pop("content_type", "video/mp4"),
        "X-Content-SHA256": extra.pop("sha", hashlib.sha256(body).hexdigest()),
    }
    return api_client.post(
        f"/api/shots/{shot_id}/import-video",
        content=body,
        headers=headers,
        params=extra,
    )


@needs_ffmpeg
def test_import_creates_completed_video_attempt_and_exports(
    api_client, conn: Connection, tmp_path, make_shot, project_id, scene_id
) -> None:
    shot = make_shot(scene_id=scene_id, sequence_no=1)
    body = _clip(tmp_path / "flyover.mp4", duration_s=1.5)

    response = _post(api_client, shot, body, source="gemini", note="пролёт над деревней")
    assert response.status_code == 201, response.text
    payload = response.json()
    assert payload["duplicate"] is False
    assert 1.3 < payload["duration_s"] < 1.7

    attempt = conn.execute(
        text(
            "SELECT a.kind, a.status, a.workflow_version, a.parameters, j.kind AS job_kind,"
            " j.status AS job_status FROM render_attempts a JOIN jobs j ON j.id = a.job_id"
            " WHERE a.id = :id"
        ),
        {"id": uuid.UUID(payload["attempt_id"])},
    ).one()
    assert (attempt.kind, attempt.status) == ("video", "completed")
    assert attempt.workflow_version == "external-import-v1"
    assert attempt.parameters["generator"] == "gemini"
    assert (attempt.job_kind, attempt.job_status) == ("video_import", "completed")

    again = _post(api_client, shot, body)
    assert again.status_code == 201
    assert again.json()["duplicate"] is True
    assert again.json()["attempt_id"] == payload["attempt_id"]

    export = api_client.post(
        f"/api/projects/{project_id}/exports",
        json={
            "clips": [{"shot_id": str(shot), "attempt_id": payload["attempt_id"]}],
            "frame": "1280x720",
        },
    )
    assert export.status_code == 201, export.text
    assert export.json()["clip_count"] == 1


def test_import_rejects_bad_input(api_client, tmp_path, make_shot, scene_id) -> None:
    shot = make_shot(scene_id=scene_id, sequence_no=1)
    garbage = b"definitely not an mp4"

    wrong_type = _post(api_client, shot, garbage, content_type="image/png")
    assert wrong_type.status_code == 415

    mismatch = _post(api_client, shot, garbage, sha="0" * 64)
    assert mismatch.status_code == 422
    assert mismatch.json()["detail"]["error"] == "sha256_mismatch"

    invalid = _post(api_client, shot, garbage)
    assert invalid.status_code == 422
    assert invalid.json()["detail"]["error"] == "invalid_mp4"

    missing = _post(api_client, uuid.uuid4(), garbage)
    assert missing.status_code in (404, 422)
