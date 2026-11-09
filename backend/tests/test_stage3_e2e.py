"""STAGE 3.4: CPU-only E2E через API + mock worker (без ComfyUI/GPU)."""

from __future__ import annotations

import hashlib
import uuid
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from test_exports import HAS_FFMPEG, _render_clip
from test_queue import _approve_keyframe, _queue, _token

pytestmark = pytest.mark.skipif(not HAS_FFMPEG, reason="нужны ffmpeg и ffprobe")


def test_full_path_create_prompt_mock_render_approve_export(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
    tmp_path: Path,
) -> None:
    # 1. Prompt v1 создаётся lifecycle-API (а не CLI).
    prompt = api_client.post(
        f"/api/shots/{shot_id}/prompts",
        json={"prompt": "stage3 motion prompt", "parameters": {"shot_key": "S3-E2E"}},
    )
    assert prompt.status_code == 201, prompt.text

    # 2. Approved composition + start frame.
    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    detail = api_client.get(f"/api/shots/{shot_id}").json()
    assert detail["render_ready"] is True

    # 3. Simulated render через worker API (никакого ComfyUI).
    job_id = _queue(api_client, shot_id)["job_id"]
    claimed = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "stage3-mock", "lease_seconds": 60},
        headers=_token(api_client),
    )
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["job_id"] == job_id

    clip = _render_clip(tmp_path / "clip.mp4", color="blue", duration_s=1.0, with_audio=True)
    video = clip.read_bytes()
    digest = hashlib.sha256(video).hexdigest()
    upload = api_client.post(
        f"/api/worker/jobs/{job_id}/artifacts?worker_name=stage3-mock&kind=video",
        content=video,
        headers={
            **_token(api_client),
            "Content-Type": "video/mp4",
            "X-Content-SHA256": digest,
        },
    )
    assert upload.status_code == 201, upload.text
    completed = api_client.post(
        f"/api/worker/jobs/{job_id}/complete",
        json={
            "worker_name": "stage3-mock",
            "duration_s": 1.0,
            "native_fps": 24,
            "parameters": {"width": 64, "height": 64},
        },
        headers=_token(api_client),
    )
    assert completed.status_code == 200, completed.text
    assert completed.json()["status"] == "completed"

    # 4. Human review (approve) — только через публичный API.
    approved = api_client.post(
        f"/api/shots/{shot_id}/attempts/{claimed.json()['attempt_id']}/approve"
    )
    assert approved.status_code == 200, approved.text
    assert approved.json()["approved_attempt_id"] == claimed.json()["attempt_id"]

    # 5. Export 30 fps, затем source; исходный artifact не меняется.
    export30 = api_client.post(
        f"/api/projects/{project_id}/exports",
        json={
            "clips": [{"shot_id": str(shot_id), "attempt_id": claimed.json()["attempt_id"]}],
            "fps_policy": "30",
        },
    )
    assert export30.status_code == 201, export30.text
    assert export30.json()["fps"] == 30
    assert export30.json()["duration_s"] > 0

    export_source = api_client.post(
        f"/api/projects/{project_id}/exports",
        json={
            "clips": [{"shot_id": str(shot_id), "attempt_id": claimed.json()["attempt_id"]}],
            "fps_policy": "source",
        },
    )
    assert export_source.status_code == 201, export_source.text
    assert export_source.json()["fps"] in (24, 30)

    artifact = conn.execute(
        text("SELECT sha256, bytes FROM artifacts WHERE id = :id"),
        {"id": upload.json()["id"]},
    ).one()
    assert artifact.sha256 == digest
    assert artifact.bytes == len(video)
