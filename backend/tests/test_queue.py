"""WP-06: очередь, worker API, lease/retry, MP4-проверка, идемпотентность."""

from __future__ import annotations

import hashlib
import json
import struct
import uuid
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy import Connection, event, text

from app.video_probe import VideoProbeError, probe_mp4

PREVIEW_FRAMES = 73


def _box(box_type: bytes, payload: bytes) -> bytes:
    return struct.pack(">I", len(payload) + 8) + box_type + payload


def _mvhd(duration: int, timescale: int = 1000) -> bytes:
    payload = (
        b"\x00\x00\x00\x00"
        + b"\x00" * 8
        + struct.pack(">II", timescale, duration)
        + b"\x00" * 64
    )
    return _box(b"mvhd", payload)


def _hdlr(handler: bytes) -> bytes:
    return _box(b"hdlr", b"\x00" * 8 + handler + b"\x00" * 12)


def make_mp4(*, duration_ms: int = 1000, video: bool = True, audio: bool = False) -> bytes:
    """Минимальный ISO BMFF: ftyp + moov(mvhd + trak'и)."""

    ftyp = _box(b"ftyp", b"isom" + struct.pack(">I", 512) + b"isomiso2mp41")
    tracks = b""
    if video:
        tracks += _box(b"trak", _box(b"mdia", _hdlr(b"vide")))
    if audio:
        tracks += _box(b"trak", _box(b"mdia", _hdlr(b"soun")))
    moov = _box(b"moov", _mvhd(duration_ms) + tracks)
    return ftyp + moov


def _token(client) -> dict[str, str]:
    return {"X-Worker-Token": client.app.state.settings.worker_token}


def _approve_keyframe(
    api_client, project_id, shot_id, character_id, location_id, make_png_reference
):
    """Готовит approved-композицию и promoted-keyframe для шота."""

    character_ref = make_png_reference(project_id=project_id, character_id=character_id)
    location_ref = make_png_reference(project_id=project_id, location_id=location_id)
    composition = api_client.post(
        f"/api/shots/{shot_id}/compositions",
        json={
            "width": 64,
            "height": 64,
            "layers": [
                {"reference_asset_id": str(location_ref), "z_index": 0},
                {
                    "reference_asset_id": str(character_ref),
                    "z_index": 1,
                    "x": 8,
                    "y": 8,
                    "scale": 0.5,
                },
            ],
        },
    )
    assert composition.status_code == 201
    assert (
        api_client.post(f"/api/shots/{shot_id}/compositions/1/render").status_code
        == 200
    )
    assert (
        api_client.post(f"/api/shots/{shot_id}/compositions/1/approve").status_code
        == 200
    )
    keyframe = api_client.post(f"/api/shots/{shot_id}/keyframe", json={})
    assert keyframe.status_code == 201
    payload = keyframe.json()
    promoted = api_client.post(
        f"/api/shots/{shot_id}/attempts/{payload['attempt_id']}/promote-keyframe"
    )
    assert promoted.status_code == 200
    # STAGE 2: render требует immutable prompt; helper даёт базовую ревизию.
    connection = api_client.app.state.test_conn
    exists = connection.execute(
        text(
            "SELECT 1 FROM prompt_revisions"
            " WHERE shot_id = :id AND prompt_type = 'motion' LIMIT 1"
        ),
        {"id": shot_id},
    ).scalar()
    if not exists:
        connection.execute(
            text(
                "INSERT INTO prompt_revisions"
                " (shot_id, prompt_type, version, prompt, parameters_json)"
                " VALUES (:id, 'motion', 1, 'test motion prompt',"
                " CAST('{\"shot_key\": \"TEST-01\"}' AS jsonb))"
            ),
            {"id": shot_id},
        )
    return payload


def _queue(api_client, shot_id, headers: dict[str, str] | None = None) -> dict:
    queued = api_client.post(f"/api/shots/{shot_id}/render", headers=headers or {})
    assert queued.status_code == 202
    return queued.json()


def _events(conn: Connection, job_id) -> list[str]:
    return [
        row[0]
        for row in conn.execute(
            text("SELECT event FROM events WHERE job_id = :id ORDER BY sequence"),
            {"id": job_id},
        )
    ]


def _freeze_other_jobs(conn: Connection) -> None:
    """Снимает с очереди job'ы, оставшиеся от ручных прогонов (откатится с транзакцией)."""

    conn.execute(
        text(
            "UPDATE jobs SET status = 'cancel_requested'"
            " WHERE status IN ('pending','retry_wait','leased','running','lease_expired')"
        )
    )


def test_probe_mp4_accepts_valid_and_rejects_broken() -> None:
    info = probe_mp4(make_mp4(duration_ms=1500))
    assert info.has_video is True
    assert info.has_audio is False
    assert info.duration_s == pytest.approx(1.5)

    with_audio = probe_mp4(make_mp4(audio=True))
    assert with_audio.has_audio is True

    with pytest.raises(VideoProbeError, match="no video track"):
        probe_mp4(make_mp4(video=False))
    with pytest.raises(VideoProbeError, match="duration is zero"):
        probe_mp4(make_mp4(duration_ms=0))
    with pytest.raises(VideoProbeError):
        probe_mp4(b"not an mp4 at all")
    with pytest.raises(VideoProbeError, match="missing ftyp"):
        probe_mp4(_box(b"moov", _mvhd(1000)))
    with pytest.raises(VideoProbeError, match="empty file"):
        probe_mp4(b"")


def test_worker_token_is_required(api_client) -> None:
    body = {"worker_name": "worker-a"}
    assert api_client.post("/api/worker/claim", json=body).status_code == 401
    assert (
        api_client.post(
            "/api/worker/claim", json=body, headers={"X-Worker-Token": "wrong"}
        ).status_code
        == 401
    )

    settings = api_client.app.state.settings
    original = settings.worker_token
    settings.worker_token = ""
    try:
        disabled = api_client.post(
            "/api/worker/claim", json=body, headers={"X-Worker-Token": "anything"}
        )
        assert disabled.status_code == 503
    finally:
        settings.worker_token = original

    bearer = api_client.post(
        "/api/worker/claim",
        json=body,
        headers={"Authorization": f"Bearer {original}"},
    )
    assert bearer.status_code == 200


def test_claim_heartbeat_upload_and_complete(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
) -> None:
    keyframe = _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    _freeze_other_jobs(conn)
    job_id = _queue(api_client, shot_id)["job_id"]

    claim = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "worker-a", "lease_seconds": 30},
        headers=_token(api_client),
    )
    assert claim.status_code == 200
    claimed = claim.json()
    assert claimed["job_id"] == job_id
    assert claimed["status"] == "leased"
    assert claimed["attempts"] == 1
    assert claimed["max_attempts"] == 3
    assert claimed["workflow_id"] == "fake_i2v_v1"
    assert claimed["inputs"]["frames"] == 73
    assert claimed["inputs"]["fps"] == 24.0
    assert claimed["inputs"]["start_image"]["artifact_id"] == keyframe["artifact_id"]
    assert claimed["inputs"]["start_image"]["sha256"]
    content_url = claimed["inputs"]["start_image"]["content_url"]
    assert content_url == (
        f"/api/worker/jobs/{job_id}/inputs/{keyframe['artifact_id']}/content"
    )
    # DECISIONS §4.34: воркер скачивает стартовый кадр своим токеном, без API-токена.
    worker_only = {
        "X-Mary-Token": "",
        "Authorization": f"Bearer {api_client.app.state.settings.worker_token}",
    }
    start = api_client.get(content_url, headers=worker_only)
    assert start.status_code == 200
    assert hashlib.sha256(start.content).hexdigest() == (
        claimed["inputs"]["start_image"]["sha256"]
    )
    assert api_client.get(content_url).status_code == 401
    foreign = api_client.get(
        f"/api/worker/jobs/{job_id}/inputs/{uuid.uuid4()}/content", headers=worker_only
    )
    assert foreign.status_code == 404
    # Пользовательский маршрут артефактов токен воркера не принимает.
    assert (
        api_client.get(
            f"/api/artifacts/{keyframe['artifact_id']}/content", headers=worker_only
        ).status_code
        == 401
    )
    assert claimed["output_prefix"].endswith(f"/attempts/{claimed['attempt_id']}/")

    assert _queue_claim(api_client, "worker-b") is None

    heartbeat = api_client.post(
        f"/api/worker/jobs/{job_id}/heartbeat",
        json={"worker_name": "worker-a", "progress": 0.5, "stage": "sampling"},
        headers=_token(api_client),
    )
    assert heartbeat.status_code == 200
    assert heartbeat.json()["status"] == "running"
    assert heartbeat.json()["sequence"] == 2

    foreign = api_client.post(
        f"/api/worker/jobs/{job_id}/heartbeat",
        json={"worker_name": "worker-b", "progress": 0.5},
        headers=_token(api_client),
    )
    assert foreign.status_code == 409
    assert foreign.json()["detail"]["error"] == "lease_not_owned"

    url = f"/api/worker/jobs/{job_id}/artifacts?worker_name=worker-a&kind=video"
    broken = b"not an mp4"
    invalid = api_client.post(
        url,
        content=broken,
        headers={
            **_token(api_client),
            "Content-Type": "video/mp4",
            "X-Content-SHA256": hashlib.sha256(broken).hexdigest(),
        },
    )
    assert invalid.status_code == 422
    assert invalid.json()["detail"]["error"] == "invalid_mp4"

    video = make_mp4(duration_ms=1000, audio=True)
    digest = hashlib.sha256(video).hexdigest()
    headers = {
        **_token(api_client),
        "Content-Type": "video/mp4",
        "X-Content-SHA256": digest,
    }
    mismatch = api_client.post(
        url,
        content=video,
        headers={**headers, "X-Content-SHA256": hashlib.sha256(b"other").hexdigest()},
    )
    assert mismatch.status_code == 422
    assert mismatch.json()["detail"]["error"] == "sha256_mismatch"

    upload = api_client.post(url, content=video, headers=headers)
    assert upload.status_code == 201
    repeat = api_client.post(url, content=video, headers=headers)
    assert repeat.status_code == 201
    assert repeat.json()["id"] == upload.json()["id"]
    artifact_id = upload.json()["id"]

    complete = api_client.post(
        f"/api/worker/jobs/{job_id}/complete",
        json={
            "worker_name": "worker-a",
            "duration_s": 1.0,
            "native_fps": 24,
            "parameters": {"width": 576, "height": 1024, "cfg_scale": 3.0},
        },
        headers=_token(api_client),
    )
    assert complete.status_code == 200
    assert complete.json()["status"] == "completed"
    assert complete.json()["artifact_ids"] == [artifact_id]

    job = api_client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "completed"
    assert job["lease_until"] is None
    assert job["attempts"] == 1

    assert _events(conn, job_id) == [
        "claimed",
        "progress",
        "artifact_uploaded",
        "completed",
    ]
    attempt = conn.execute(
        text(
            "SELECT status, duration_s, native_fps, parameters"
            " FROM render_attempts WHERE job_id = :id"
        ),
        {"id": job_id},
    ).one()
    assert attempt.status == "completed"
    assert float(attempt.duration_s) == pytest.approx(1.0)
    assert float(attempt.native_fps) == pytest.approx(24.0)
    # Фактические параметры рендера дописываются к параметрам claim.
    expected = {
        "worker_name": "worker-a",
        "job_attempt": 1,
        "width": 576,
        "height": 1024,
        "cfg_scale": 3.0,
    }
    assert {key: attempt.parameters[key] for key in expected} == expected
    assert attempt.parameters["prompt_revision_version"] == 1
    assert attempt.parameters["prompt_revision_id"]


def test_claim_inputs_carry_motion_prompt_and_shot_key(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
) -> None:
    """WP-N3: реальному воркеру нужен prompt из последней motion-ревизии (§5.2)."""

    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    conn.execute(
        text(
            "INSERT INTO prompt_revisions"
            " (shot_id, prompt_type, version, prompt, parameters_json)"
            " VALUES (:shot_id, 'motion', 2, :prompt, CAST(:params AS jsonb))"
        ),
        {
            "shot_id": shot_id,
            "prompt": "older prompt",
            "params": '{"shot_key": "NLB-OLD"}',
        },
    )
    conn.execute(
        text(
            "INSERT INTO prompt_revisions"
            " (shot_id, prompt_type, version, prompt, parameters_json)"
            " VALUES (:shot_id, 'motion', 3, :prompt, CAST(:params AS jsonb))"
        ),
        {
            "shot_id": shot_id,
            "prompt": "the cat blinks slowly",
            "params": '{"shot_key": "NLB-01"}',
        },
    )
    _freeze_other_jobs(conn)
    _queue(api_client, shot_id)

    claimed = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "worker-a", "lease_seconds": 30},
        headers=_token(api_client),
    )
    assert claimed.status_code == 200
    inputs = claimed.json()["inputs"]
    assert inputs["prompt"] == "the cat blinks slowly"
    assert inputs["shot_key"] == "NLB-01"


def _queue_claim(api_client, worker_name: str):
    response = api_client.post(
        "/api/worker/claim",
        json={"worker_name": worker_name},
        headers=_token(api_client),
    )
    assert response.status_code == 200
    return response.json()


def test_retry_wait_then_terminal_failure(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
) -> None:
    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    _freeze_other_jobs(conn)
    job_id = _queue(api_client, shot_id)["job_id"]
    conn.execute(
        text("UPDATE jobs SET max_attempts = 2 WHERE id = :id"), {"id": job_id}
    )
    assert _queue_claim(api_client, "worker-a")["job_id"] == job_id

    failed = api_client.post(
        f"/api/worker/jobs/{job_id}/fail",
        json={"worker_name": "worker-a", "error_code": "oom", "retryable": True},
        headers=_token(api_client),
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "retry_wait"

    job = api_client.get(f"/api/jobs/{job_id}").json()
    assert job["run_after"] is not None
    # backoff ещё не истёк — job не выдаётся
    assert _queue_claim(api_client, "worker-b") is None

    conn.execute(
        text("UPDATE jobs SET run_after = now() - interval '1 second' WHERE id = :id"),
        {"id": job_id},
    )
    second = _queue_claim(api_client, "worker-b")
    assert second["job_id"] == job_id
    assert second["attempts"] == 2

    terminal = api_client.post(
        f"/api/worker/jobs/{job_id}/fail",
        json={"worker_name": "worker-b", "error_code": "bad_prompt", "retryable": True},
        headers=_token(api_client),
    )
    assert terminal.status_code == 200
    assert terminal.json()["status"] == "failed"

    job = api_client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "failed"
    assert job["error_code"] == "bad_prompt"
    assert job["run_after"] is None
    assert _events(conn, job_id) == ["claimed", "failed", "claimed", "failed"]
    assert _queue_claim(api_client, "worker-a") is None


def test_lease_expiry_waits_for_owner_recovery(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
) -> None:
    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    _freeze_other_jobs(conn)
    job_id = _queue(api_client, shot_id)["job_id"]
    assert _queue_claim(api_client, "worker-a")["job_id"] == job_id

    conn.execute(
        text("UPDATE jobs SET lease_until = now() - interval '1 minute' WHERE id = :id"),
        {"id": job_id},
    )
    assert _queue_claim(api_client, "worker-b") is None

    job = api_client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "lease_expired"
    assert job["lease_until"] is None
    assert job["lease_owner"] == "worker-a"

    recovered = api_client.post(
        f"/api/worker/jobs/{job_id}/heartbeat",
        json={"worker_name": "worker-a", "progress": 0.7},
        headers=_token(api_client),
    )
    assert recovered.status_code == 200
    assert recovered.json()["status"] == "running"

    foreign = api_client.post(
        f"/api/worker/jobs/{job_id}/heartbeat",
        json={"worker_name": "worker-b"},
        headers=_token(api_client),
    )
    assert foreign.status_code == 409

    no_artifact = api_client.post(
        f"/api/worker/jobs/{job_id}/complete",
        json={"worker_name": "worker-a"},
        headers=_token(api_client),
    )
    assert no_artifact.status_code == 409

    resumed = api_client.post(
        "/api/worker/resume",
        json={"worker_name": "worker-a"},
        headers=_token(api_client),
    )
    assert resumed.status_code == 200
    assert [item["job_id"] for item in resumed.json()["jobs"]] == [job_id]

    events = _events(conn, job_id)
    assert events == ["claimed", "lease_expired", "progress", "resumed"]


def test_scene_scoped_job_is_rejected(api_client, conn: Connection, scene_id) -> None:
    _freeze_other_jobs(conn)
    job_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO jobs (id, kind, scene_id, status)"
            " VALUES (:id, 'render_video', :scene_id, 'pending')"
        ),
        {"id": job_id, "scene_id": scene_id},
    )
    response = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "worker-a"},
        headers=_token(api_client),
    )
    assert response.status_code == 409

    job = api_client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "failed"
    assert job["error_code"] == "unsupported_job_target"
    assert _events(conn, job_id) == ["failed"]


def test_external_prompt_id_is_linked_resumed_and_cleared(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
) -> None:
    """WP-M4: prompt_id сохраняется до ожидания и снимается при завершении."""

    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    _freeze_other_jobs(conn)
    job_id = _queue(api_client, shot_id)["job_id"]
    assert _queue_claim(api_client, "worker-a")["job_id"] == job_id

    url = f"/api/worker/jobs/{job_id}/external"
    foreign = api_client.post(
        url,
        json={"worker_name": "worker-b", "external_id": "prompt-1"},
        headers=_token(api_client),
    )
    assert foreign.status_code == 409
    assert foreign.json()["detail"]["error"] == "lease_not_owned"

    linked = api_client.post(
        url,
        json={"worker_name": "worker-a", "external_id": "prompt-1"},
        headers=_token(api_client),
    )
    assert linked.status_code == 200
    assert linked.json()["external_id"] == "prompt-1"
    assert linked.json()["status"] == "leased"

    repeated = api_client.post(
        url,
        json={"worker_name": "worker-a", "external_id": "prompt-1"},
        headers=_token(api_client),
    )
    assert repeated.status_code == 200

    conflict = api_client.post(
        url,
        json={"worker_name": "worker-a", "external_id": "prompt-2"},
        headers=_token(api_client),
    )
    assert conflict.status_code == 409
    assert conflict.json()["detail"]["error"] == "external_id_conflict"

    resumed = api_client.post(
        "/api/worker/resume",
        json={"worker_name": "worker-a"},
        headers=_token(api_client),
    )
    assert resumed.status_code == 200
    assert resumed.json()["jobs"][0]["external_id"] == "prompt-1"

    video = make_mp4(duration_ms=1000)
    uploaded = api_client.post(
        f"/api/worker/jobs/{job_id}/artifacts?worker_name=worker-a&kind=video",
        content=video,
        headers={
            **_token(api_client),
            "Content-Type": "video/mp4",
            "X-Content-SHA256": hashlib.sha256(video).hexdigest(),
        },
    )
    assert uploaded.status_code == 201
    completed = api_client.post(
        f"/api/worker/jobs/{job_id}/complete",
        json={"worker_name": "worker-a", "duration_s": 1.0},
        headers=_token(api_client),
    )
    assert completed.status_code == 200
    assert (
        conn.execute(
            text("SELECT external_id FROM jobs WHERE id = :id"), {"id": job_id}
        ).scalar()
        is None
    )
    assert _events(conn, job_id) == [
        "claimed",
        "resumed",
        "artifact_uploaded",
        "completed",
    ]

    # Повторный рендер шота: fail тоже очищает внешний id.
    retry_job = _queue(api_client, shot_id)["job_id"]
    assert _queue_claim(api_client, "worker-a")["job_id"] == retry_job
    assert (
        api_client.post(
            f"/api/worker/jobs/{retry_job}/external",
            json={"worker_name": "worker-a", "external_id": "prompt-3"},
            headers=_token(api_client),
        ).status_code
        == 200
    )
    failed = api_client.post(
        f"/api/worker/jobs/{retry_job}/fail",
        json={
            "worker_name": "worker-a",
            "error_code": "external_prompt_lost",
            "retryable": False,
        },
        headers=_token(api_client),
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "failed"
    assert (
        conn.execute(
            text("SELECT external_id FROM jobs WHERE id = :id"), {"id": retry_job}
        ).scalar()
        is None
    )
    assert _events(conn, retry_job) == ["claimed", "failed"]


def test_render_idempotency_and_render_already_active(
    api_client,
    conn: Connection,
    project_id,
    scene_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
    make_shot,
) -> None:
    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )

    headers = {"Idempotency-Key": "render-abc"}
    first = _queue(api_client, shot_id, headers)
    second = _queue(api_client, shot_id, headers)
    assert first["job_id"] == second["job_id"]

    duplicate = api_client.post(f"/api/shots/{shot_id}/render")
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["error"] == "render_already_active"

    other_shot = make_shot(scene_id=scene_id, sequence_no=2)
    _approve_keyframe(
        api_client,
        project_id,
        other_shot,
        character_id,
        location_id,
        make_png_reference,
    )
    foreign_key = api_client.post(
        f"/api/shots/{other_shot}/render", headers={"Idempotency-Key": "render-abc"}
    )
    assert foreign_key.status_code == 409
    assert foreign_key.json()["detail"] == "idempotency key belongs to another shot"

    blank = api_client.post(
        f"/api/shots/{other_shot}/render", headers={"Idempotency-Key": "   "}
    )
    assert blank.status_code == 422

    job = api_client.get(f"/api/jobs/{first['job_id']}")
    assert job.status_code == 200
    assert job.json()["status"] == "pending"
    assert api_client.get(f"/api/jobs/{uuid.uuid4()}").status_code == 404

    listed = api_client.get("/api/jobs", params={"status": "pending"}).json()
    assert first["job_id"] in [item["id"] for item in listed]
    assert (
        conn.execute(
            text("SELECT count(*) FROM jobs WHERE shot_id = :id"), {"id": shot_id}
        ).scalar()
        == 1
    )


def test_claim_guard_allows_only_one_render_video(
    api_client,
    conn: Connection,
    project_id,
    scene_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
    make_shot,
) -> None:
    """WP-THERMAL-02: второй воркер не получает тяжёлую job, пока идёт первая."""

    other_shot = make_shot(scene_id=scene_id, sequence_no=2)
    for target in (shot_id, other_shot):
        _approve_keyframe(
            api_client, project_id, target, character_id, location_id, make_png_reference
        )
    _freeze_other_jobs(conn)
    first_job = _queue(api_client, shot_id)["job_id"]
    second_job = _queue(api_client, other_shot)["job_id"]

    # Тяжёлые job'ы созданы в одной транзакции (одинаковый created_at), поэтому
    # порядок выдачи не фиксируем — важен только факт «ровно одна».
    claimed = _queue_claim(api_client, "worker-a")["job_id"]
    assert claimed in (first_job, second_job)
    blocked = second_job if claimed == first_job else first_job

    # Пока первая job в lease, вторая тяжёлая job не выдаётся никому.
    assert _queue_claim(api_client, "worker-b") is None
    assert (
        conn.execute(
            text("SELECT status FROM jobs WHERE id = :id"), {"id": blocked}
        ).scalar()
        == "pending"
    )

    conn.execute(
        text("UPDATE jobs SET status = 'completed' WHERE id = :id"), {"id": claimed}
    )
    assert _queue_claim(api_client, "worker-b")["job_id"] == blocked


def test_claim_guard_ignores_postprocess_and_expired_leases(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
) -> None:
    """Guard не блокирует не-GPU job и не «залипает» на утраченном lease."""

    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    _freeze_other_jobs(conn)
    job_id = _queue(api_client, shot_id)["job_id"]

    conn.execute(
        text("UPDATE jobs SET status = 'lease_expired' WHERE id = :id"), {"id": job_id}
    )
    assert _queue_claim(api_client, "worker-b") is None  # job не pending/retry_wait

    conn.execute(
        text("UPDATE jobs SET status = 'retry_wait', run_after = NULL WHERE id = :id"),
        {"id": job_id},
    )
    assert _queue_claim(api_client, "worker-b")["job_id"] == job_id

    postprocess = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO jobs (id, kind, shot_id, status)"
            " VALUES (:id, 'postprocess', :shot_id, 'pending')"
        ),
        {"id": postprocess, "shot_id": shot_id},
    )
    claimed = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "worker-c", "kinds": ["postprocess"]},
        headers=_token(api_client),
    )
    assert claimed.status_code == 200
    assert claimed.json()["job_id"] == str(postprocess)


# --- WP-THERMAL-03: preview-first, guard-атомарность --------------------


def _finish_video_job(
    api_client,
    job_id,
    *,
    worker_name: str = "worker-a",
    parameters: dict[str, object] | None = None,
) -> tuple[str, str]:
    """Загружает валидный MP4 и завершает job: возвращает (artifact_id, attempt_id)."""

    video = make_mp4(duration_ms=1000)
    url = f"/api/worker/jobs/{job_id}/artifacts?worker_name={worker_name}&kind=video"
    upload = api_client.post(
        url,
        content=video,
        headers={
            **_token(api_client),
            "Content-Type": "video/mp4",
            "X-Content-SHA256": hashlib.sha256(video).hexdigest(),
        },
    )
    assert upload.status_code == 201
    complete = api_client.post(
        f"/api/worker/jobs/{job_id}/complete",
        json={
            "worker_name": worker_name,
            "duration_s": 1.0,
            "native_fps": 24,
            "parameters": parameters or {},
        },
        headers=_token(api_client),
    )
    assert complete.status_code == 200
    return upload.json()["id"], complete.json()["attempt_id"]


@contextmanager
def _capture_statements(conn: Connection) -> Iterator[list[str]]:
    """Записывает SQL, который реально уходит в БД внутри блока."""

    statements: list[str] = []

    def _record(
        cursor_conn, cursor, statement, parameters, context, executemany
    ) -> None:  # noqa: ANN001 - сигнатура SQLAlchemy
        statements.append(statement)

    event.listen(conn, "before_cursor_execute", _record)
    try:
        yield statements
    finally:
        event.remove(conn, "before_cursor_execute", _record)


def test_preview_render_is_separate_short_attempt(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
) -> None:
    """T-07: preview — отдельная короткая попытка, production-шот не меняется."""

    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    conn.execute(
        text(
            "UPDATE shots SET target_duration_frames = 193, timeline_fps = 24"
            " WHERE id = :id"
        ),
        {"id": shot_id},
    )
    _freeze_other_jobs(conn)

    queued = api_client.post(f"/api/shots/{shot_id}/render", json={"preview": True})
    assert queued.status_code == 202
    assert queued.json()["preview"] is True
    job_id = queued.json()["job_id"]
    payload = conn.execute(
        text("SELECT payload FROM jobs WHERE id = :id"), {"id": job_id}
    ).scalar()
    assert payload["preview"] is True
    assert payload["frames"] == PREVIEW_FRAMES

    claimed = _queue_claim(api_client, "worker-a")
    assert claimed["job_id"] == str(job_id)
    assert claimed["inputs"]["frames"] == PREVIEW_FRAMES
    assert claimed["inputs"]["preview"] is True

    _, attempt_id = _finish_video_job(
        api_client,
        job_id,
        parameters={"num_frames": PREVIEW_FRAMES, "preview": True},
    )
    attempt_parameters = conn.execute(
        text("SELECT parameters FROM render_attempts WHERE id = :id"),
        {"id": attempt_id},
    ).scalar()
    assert attempt_parameters["preview"] is True

    approve = api_client.post(f"/api/shots/{shot_id}/attempts/{attempt_id}/approve")
    assert approve.status_code == 409
    assert approve.json()["detail"]["error"] == "preview_cannot_be_approved"

    shot = api_client.get(f"/api/shots/{shot_id}").json()
    assert shot["approved_attempt_id"] is None
    assert shot["status"] != "approved"
    assert shot["target_duration_frames"] == 193
    assert shot["timeline_fps"] == 24.0

    rejected = api_client.post(f"/api/shots/{shot_id}/attempts/{attempt_id}/reject")
    assert rejected.status_code == 200

    # Production идёт отдельной job с полными 193 кадрами и без флага preview.
    production = _queue(api_client, shot_id)
    assert production["preview"] is False
    claimed = _queue_claim(api_client, "worker-a")
    assert claimed["job_id"] == str(production["job_id"])
    assert claimed["inputs"]["frames"] == 193
    assert "preview" not in claimed["inputs"]


def test_done_preview_does_not_block_production_approval(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
) -> None:
    """Утверждённой остаётся production-попытка, preview в истории — отдельно."""

    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    _freeze_other_jobs(conn)

    preview_job = api_client.post(
        f"/api/shots/{shot_id}/render", json={"preview": True}
    ).json()["job_id"]
    _queue_claim(api_client, "worker-a")
    _, preview_attempt = _finish_video_job(
        api_client, preview_job, parameters={"preview": True, "num_frames": PREVIEW_FRAMES}
    )

    production_job = _queue(api_client, shot_id)["job_id"]
    _queue_claim(api_client, "worker-a")
    _, production_attempt = _finish_video_job(
        api_client, production_job, parameters={"num_frames": 193}
    )

    approved = api_client.post(
        f"/api/shots/{shot_id}/attempts/{production_attempt}/approve"
    )
    assert approved.status_code == 200
    assert approved.json()["approved_attempt_id"] == production_attempt

    detail = api_client.get(f"/api/shots/{shot_id}").json()
    attempts = {item["id"]: item for item in detail["attempts"]}
    production_meta = attempts[production_attempt]["render_parameters"]
    assert production_meta["num_frames"] == 193
    assert production_meta["prompt_revision_id"]
    assert attempts[preview_attempt]["render_parameters"]["preview"] is True


def test_claim_takes_advisory_guard_before_claim_sql(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
) -> None:
    """Guard и claim — одна транзакция: между ними нет commit/release."""

    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    _freeze_other_jobs(conn)
    _queue(api_client, shot_id)

    with _capture_statements(conn) as statements:
        _queue_claim(api_client, "worker-a")

    lock_index = next(
        index
        for index, statement in enumerate(statements)
        if "pg_advisory_xact_lock" in statement
    )
    claim_index = next(
        index for index, statement in enumerate(statements) if "WITH next AS" in statement
    )
    assert lock_index < claim_index
    between = " ".join(statements[lock_index:claim_index]).upper()
    assert "COMMIT" not in between
    assert "RELEASE SAVEPOINT" not in between


def test_claim_guard_is_skipped_for_non_render_kinds(
    api_client, conn: Connection
) -> None:
    """Не-GPU claim не берёт глобальную блокировку рендера."""

    with _capture_statements(conn) as statements:
        response = api_client.post(
            "/api/worker/claim",
            json={"worker_name": "worker-p", "kinds": ["postprocess"]},
            headers=_token(api_client),
        )
    assert response.status_code == 200
    assert not any("pg_advisory_xact_lock" in s for s in statements)


def test_legacy_job_without_payload_snapshot_is_marked(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    character_id,
    location_id,
    make_png_reference,
) -> None:
    """STAGE 2: старый job без snapshot получает явную маркировку provenance."""

    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    start = conn.execute(
        text("SELECT start_keyframe_artifact_id FROM shots WHERE id = :id"),
        {"id": shot_id},
    ).scalar_one()
    _freeze_other_jobs(conn)
    job_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO jobs (id, kind, shot_id, status, payload)"
            " VALUES (:id, 'render_video', :shot, 'pending', CAST(:payload AS jsonb))"
        ),
        {
            "id": job_id,
            "shot": shot_id,
            "payload": json.dumps(
                {
                    "shot_id": str(shot_id),
                    "start_keyframe_artifact_id": str(start),
                }
            ),
        },
    )
    claimed = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "legacy-worker", "lease_seconds": 30},
        headers=_token(api_client),
    )
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["inputs"]["provenance"] == "legacy_fallback"
    assert claimed.json()["inputs"]["prompt"] == "test motion prompt"
    attempt = conn.execute(
        text(
            "SELECT parameters, prompt_revision_id FROM render_attempts"
            " WHERE job_id = :id"
        ),
        {"id": job_id},
    ).one()
    assert attempt.parameters["provenance"] == "legacy_fallback"
    assert attempt.prompt_revision_id is not None
