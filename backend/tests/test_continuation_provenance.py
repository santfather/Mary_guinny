"""WP-VIDEO-CONTINUATION-03: снапшот промпта, seed, провенанс origin/target.

Проверки идут через штатные API: рендера нет, видео — короткие синтетические
MP4, а «готовое видео origin-шота» вставляется в БД теста как завершённая
попытка (ffmpeg/ffprobe работают по-настоящему).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
from sqlalchemy import Connection, text

from app.storage import BlobStore

SEED = 1909308516


def _ffmpeg() -> str:
    path = shutil.which("ffmpeg")
    if path is None:
        pytest.skip("ffmpeg не установлен")
    return path


def _make_mp4(target: Path, *, duration: float = 2.0, source: str = "testsrc2") -> bytes:
    subprocess.run(
        [
            _ffmpeg(),
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-f",
            "lavfi",
            "-i",
            f"{source}=size=64x64:rate=24:duration={duration}",
            "-c:v",
            "libx264",
            "-pix_fmt",
            "yuv420p",
            "-preset",
            "ultrafast",
            "-movflags",
            "+faststart",
            str(target),
        ],
        check=True,
        capture_output=True,
    )
    return target.read_bytes()


def _token(client) -> dict[str, str]:
    return {"X-Worker-Token": client.app.state.settings.worker_token}


def _upload_source(client, shot_id, data: bytes, *, origin_shot_id=None):
    query = "" if origin_shot_id is None else f"?origin_shot_id={origin_shot_id}"
    return client.post(
        f"/api/shots/{shot_id}/continuation-source{query}",
        content=data,
        headers={"Content-Type": "video/mp4"},
    )


def _metadata(conn: Connection, table: str, row_id) -> dict:
    raw = conn.execute(
        text(f"SELECT metadata FROM {table} WHERE id = :id"), {"id": row_id}
    ).scalar_one()
    return raw if isinstance(raw, dict) else json.loads(raw)


def _promote_png_keyframe(api_client, shot_id, project_id, make_png_reference):
    reference = make_png_reference(project_id=project_id, status="approved")
    keyframe = api_client.post(
        f"/api/shots/{shot_id}/keyframe",
        json={"reference_asset_id": str(reference)},
    )
    assert keyframe.status_code == 201, keyframe.text
    attempt_id = keyframe.json()["attempt_id"]
    promoted = api_client.post(
        f"/api/shots/{shot_id}/attempts/{attempt_id}/promote-keyframe"
    )
    assert promoted.status_code == 200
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
    assert promoted.status_code == 200, promoted.text
    return keyframe.json()


def _completed_video_artifact(
    conn: Connection, tmp_path: Path, shot_id, data: bytes
) -> uuid.UUID:
    """Готовое видео шота: attempt completed + video-артефакт на том же blob."""

    store = BlobStore(tmp_path / "storage")
    blob = store.put_bytes(data, suffix=".mp4")
    job_id = uuid.uuid4()
    attempt_id = uuid.uuid4()
    artifact_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO jobs (id, kind, shot_id, status)"
            " VALUES (:id, 'render_video', :shot_id, 'completed')"
        ),
        {"id": job_id, "shot_id": shot_id},
    )
    conn.execute(
        text(
            "INSERT INTO render_attempts (id, shot_id, job_id, kind, status)"
            " VALUES (:id, :shot_id, :job_id, 'video', 'completed')"
        ),
        {"id": attempt_id, "shot_id": shot_id, "job_id": job_id},
    )
    conn.execute(
        text(
            "INSERT INTO artifacts"
            " (id, attempt_id, source, kind, storage_key, sha256, bytes, mime_type)"
            " VALUES (:id, :attempt_id, 'attempt', 'video', :storage_key, :sha256,"
            "  :bytes, 'video/mp4')"
        ),
        {
            "id": artifact_id,
            "attempt_id": attempt_id,
            "storage_key": blob.storage_key,
            "sha256": blob.sha256,
            "bytes": blob.size,
        },
    )
    return artifact_id


def _job_payload(conn: Connection, job_id: str) -> dict:
    raw = conn.execute(
        text("SELECT payload FROM jobs WHERE id = :id"), {"id": job_id}
    ).scalar_one()
    return raw if isinstance(raw, dict) else json.loads(raw)


# --- A1: снапшот промпта --------------------------------------------------


def test_prompt_snapshot_is_frozen_between_queue_and_claim(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    make_png_reference,
) -> None:
    _promote_png_keyframe(api_client, shot_id, project_id, make_png_reference)
    first = conn.execute(
        text(
            "INSERT INTO prompt_revisions"
            " (shot_id, prompt_type, version, prompt, parameters_json)"
            " VALUES (:shot_id, 'motion', 2, 'v1 prompt', CAST(:params AS jsonb))"
            " RETURNING id"
        ),
        {"shot_id": shot_id, "params": '{"shot_key": "NLB-01"}'},
    ).scalar_one()

    queued = api_client.post(f"/api/shots/{shot_id}/render", json={})
    assert queued.status_code == 202, queued.text
    job_id = queued.json()["job_id"]
    payload = _job_payload(conn, job_id)
    assert payload["prompt"] == "v1 prompt"
    assert payload["prompt_revision_id"] == str(first)
    assert payload["prompt_revision_version"] == 2
    assert payload["prompt_sha256"] == hashlib.sha256(b"v1 prompt").hexdigest()
    assert payload["shot_key"] == "NLB-01"

    # Новая ревизия появляется уже после постановки job: claim её не видит.
    conn.execute(
        text(
            "INSERT INTO prompt_revisions"
            " (shot_id, prompt_type, version, prompt)"
            " VALUES (:shot_id, 'motion', 3, 'v2 prompt')"
        ),
        {"shot_id": shot_id},
    )

    claimed = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "wpc03-worker", "lease_seconds": 30},
        headers=_token(api_client),
    )
    assert claimed.status_code == 200, claimed.text
    inputs = claimed.json()["inputs"]
    assert inputs["prompt"] == "v1 prompt"
    assert inputs["shot_key"] == "NLB-01"

    attempt = conn.execute(
        text(
            "SELECT prompt_revision_id, parameters FROM render_attempts"
            " WHERE job_id = :id"
        ),
        {"id": job_id},
    ).one()
    assert attempt.prompt_revision_id == first
    parameters = attempt.parameters
    if isinstance(parameters, str):
        parameters = json.loads(parameters)
    assert parameters["prompt_revision_version"] == 2
    assert parameters["prompt_sha256"] == hashlib.sha256(b"v1 prompt").hexdigest()


# --- A4: seed -------------------------------------------------------------


def test_seed_is_recorded_and_survives_completion(
    api_client,
    conn: Connection,
    project_id,
    shot_id,
    make_png_reference,
    tmp_path: Path,
) -> None:
    _promote_png_keyframe(api_client, shot_id, project_id, make_png_reference)

    queued = api_client.post(
        f"/api/shots/{shot_id}/render", json={"preview": True, "seed": SEED}
    )
    assert queued.status_code == 202, queued.text
    body = queued.json()
    assert body["seed"] == SEED
    assert body["preview"] is True
    job_id = body["job_id"]
    assert _job_payload(conn, job_id)["seed"] == SEED

    claimed = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "wpc03-worker", "lease_seconds": 30},
        headers=_token(api_client),
    )
    assert claimed.status_code == 200, claimed.text
    assert claimed.json()["inputs"]["seed"] == SEED
    assert (
        conn.execute(
            text("SELECT seed FROM render_attempts WHERE job_id = :id"),
            {"id": job_id},
        ).scalar_one()
        == SEED
    )

    video = _make_mp4(tmp_path / "seed.mp4")
    uploaded = api_client.post(
        f"/api/worker/jobs/{job_id}/artifacts?worker_name=wpc03-worker&kind=video",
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
        json={"worker_name": "wpc03-worker", "duration_s": 1.0},
        headers=_token(api_client),
    )
    assert completed.status_code == 200
    # Воркер не прислал seed — зафиксированный в job seed не теряется.
    assert (
        conn.execute(
            text("SELECT seed FROM render_attempts WHERE job_id = :id"),
            {"id": job_id},
        ).scalar_one()
        == SEED
    )


def test_seed_zero_and_max_are_valid(
    api_client, conn: Connection, project_id, shot_id, make_png_reference
) -> None:
    _promote_png_keyframe(api_client, shot_id, project_id, make_png_reference)
    first = api_client.post(f"/api/shots/{shot_id}/render", json={"seed": 0})
    assert first.status_code == 202
    assert first.json()["seed"] == 0
    assert _job_payload(conn, first.json()["job_id"])["seed"] == 0
    assert api_client.post(f"/api/jobs/{first.json()['job_id']}/cancel").status_code == 200

    second = api_client.post(
        f"/api/shots/{shot_id}/render", json={"seed": 2**31 - 1}
    )
    assert second.status_code == 202
    assert second.json()["seed"] == 2**31 - 1
    assert _job_payload(conn, second.json()["job_id"])["seed"] == 2**31 - 1


@pytest.mark.parametrize("seed", [-1, 2**31, "abc"])
def test_seed_validation_rejects_out_of_range(
    api_client, project_id, shot_id, make_png_reference, seed
) -> None:
    _promote_png_keyframe(api_client, shot_id, project_id, make_png_reference)
    response = api_client.post(f"/api/shots/{shot_id}/render", json={"seed": seed})
    assert response.status_code == 422


def test_seed_is_part_of_idempotent_queue(
    api_client, conn: Connection, project_id, shot_id, make_png_reference
) -> None:
    _promote_png_keyframe(api_client, shot_id, project_id, make_png_reference)
    headers = {"Idempotency-Key": "wpc03-seed"}

    first = api_client.post(
        f"/api/shots/{shot_id}/render", json={"seed": 11}, headers=headers
    )
    second = api_client.post(
        f"/api/shots/{shot_id}/render", json={"seed": 22}, headers=headers
    )
    assert first.status_code == 202
    # STAGE 2: тот же Idempotency-Key с другим payload — конфликт, не тихий
    # возврат чужого seed.
    assert second.status_code == 409
    assert second.json()["detail"]["error"] == "idempotency_key_conflict"
    assert second.json()["detail"]["field"] == "seed"
    assert first.json()["seed"] == 11
    assert _job_payload(conn, first.json()["job_id"])["seed"] == 11


# --- A3: origin/target провенанс -----------------------------------------


def test_upload_origin_success_and_sha_mismatch(
    api_client,
    conn: Connection,
    project_id,
    scene_id,
    shot_id,
    make_shot,
    second_project_id,
    make_scene,
    tmp_path: Path,
) -> None:
    origin_shot = make_shot(scene_id=scene_id, sequence_no=2)
    target_shot = make_shot(scene_id=scene_id, sequence_no=3)
    data = _make_mp4(tmp_path / "origin.mp4")
    _completed_video_artifact(conn, tmp_path, origin_shot, data)

    uploaded = _upload_source(api_client, target_shot, data, origin_shot_id=origin_shot)
    assert uploaded.status_code == 201, uploaded.text
    payload = uploaded.json()
    assert payload["shot_id"] == str(target_shot)
    assert payload["origin_shot_id"] == str(origin_shot)
    metadata = _metadata(conn, "artifacts", payload["artifact_id"])
    assert metadata["origin_shot_id"] == str(origin_shot)
    assert metadata["shot_id"] == str(target_shot)

    # Повтор с тем же origin идемпотентен.
    again = _upload_source(api_client, target_shot, data, origin_shot_id=origin_shot)
    assert again.status_code == 200
    assert again.json()["artifact_id"] == payload["artifact_id"]

    # Тот же файл, но без origin — отдельный провенанс.
    plain = _upload_source(api_client, target_shot, data)
    assert plain.status_code == 201
    assert plain.json()["artifact_id"] != payload["artifact_id"]
    assert plain.json()["origin_shot_id"] is None

    # Подмена source: файл не совпадает с готовым видео origin-шота.
    other = _make_mp4(tmp_path / "other.mp4", source="smptebars")
    mismatch = _upload_source(api_client, target_shot, other, origin_shot_id=origin_shot)
    assert mismatch.status_code == 422
    assert mismatch.json()["detail"]["error"] == "origin_shot_mismatch"

    # Чужой проект: origin-шот не виден.
    foreign_scene = make_scene(project_id=second_project_id)
    foreign_shot = make_shot(scene_id=foreign_scene)
    denied = _upload_source(api_client, target_shot, data, origin_shot_id=foreign_shot)
    assert denied.status_code == 404


def test_keyframe_and_render_carry_origin_target_and_prompt_revision(
    api_client,
    conn: Connection,
    project_id,
    scene_id,
    shot_id,
    make_shot,
    tmp_path: Path,
) -> None:
    origin_shot = make_shot(scene_id=scene_id, sequence_no=2)
    target_shot = make_shot(scene_id=scene_id, sequence_no=3)
    data = _make_mp4(tmp_path / "origin.mp4")
    _completed_video_artifact(conn, tmp_path, origin_shot, data)
    source = _upload_source(
        api_client, target_shot, data, origin_shot_id=origin_shot
    ).json()

    frame = api_client.post(
        f"/api/artifacts/{source['artifact_id']}/frames", json={"position": "last"}
    ).json()
    assert api_client.post(f"/api/reference-assets/{frame['reference_asset_id']}/approve").status_code == 200

    revision_id = conn.execute(
        text(
            "INSERT INTO prompt_revisions"
            " (shot_id, prompt_type, version, prompt)"
            " VALUES (:shot_id, 'motion', 2, 'hold the close-up')"
            " RETURNING id"
        ),
        {"shot_id": target_shot},
    ).scalar_one()

    keyframe = api_client.post(
        f"/api/shots/{target_shot}/keyframe",
        json={"reference_asset_id": frame["reference_asset_id"]},
    )
    assert keyframe.status_code == 201, keyframe.text
    attempt_id = keyframe.json()["attempt_id"]
    parameters = conn.execute(
        text("SELECT parameters FROM render_attempts WHERE id = :id"),
        {"id": attempt_id},
    ).scalar_one()
    if isinstance(parameters, str):
        parameters = json.loads(parameters)
    continuation = parameters["continuation"]
    assert continuation["origin_shot_id"] == str(origin_shot)
    assert continuation["target_shot_id"] == str(target_shot)
    assert continuation["source_shot_id"] == str(target_shot)
    assert continuation["source_artifact_id"] == source["artifact_id"]
    assert continuation["source_sha256"] == source["sha256"]
    assert continuation["frame_reference_id"] == frame["reference_asset_id"]
    assert continuation["prompt_revision_id"] == str(revision_id)

    assert (
        api_client.post(
            f"/api/shots/{target_shot}/attempts/{attempt_id}/promote-keyframe"
        ).status_code
        == 200
    )
    queued = api_client.post(f"/api/shots/{target_shot}/render", json={})
    assert queued.status_code == 202, queued.text
    queued_body = queued.json()
    assert queued_body["origin_shot_id"] == str(origin_shot)
    assert queued_body["target_shot_id"] == str(target_shot)
    assert queued_body["prompt_revision_id"] == str(revision_id)

    payload = _job_payload(conn, queued_body["job_id"])
    assert payload["continuation"]["origin_shot_id"] == str(origin_shot)
    assert payload["continuation"]["target_shot_id"] == str(target_shot)
    assert payload["continuation"]["prompt_revision_id"] == str(revision_id)

    claimed = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "wpc03-worker", "lease_seconds": 30},
        headers=_token(api_client),
    )
    assert claimed.status_code == 200, claimed.text
    inputs = claimed.json()["inputs"]
    assert inputs["prompt"] == "hold the close-up"
    assert inputs["continuation"]["origin_shot_id"] == str(origin_shot)
    assert inputs["continuation"]["target_shot_id"] == str(target_shot)

    attempt = conn.execute(
        text(
            "SELECT prompt_revision_id, parameters FROM render_attempts"
            " WHERE job_id = :id"
        ),
        {"id": queued_body["job_id"]},
    ).one()
    assert attempt.prompt_revision_id == revision_id
    video_parameters = attempt.parameters
    if isinstance(video_parameters, str):
        video_parameters = json.loads(video_parameters)
    assert video_parameters["origin_shot_id"] == str(origin_shot)
    assert video_parameters["target_shot_id"] == str(target_shot)


def test_keyframe_rejects_tampered_origin_source_sha(
    api_client,
    conn: Connection,
    project_id,
    scene_id,
    make_shot,
    tmp_path: Path,
) -> None:
    origin_shot = make_shot(scene_id=scene_id, sequence_no=2)
    target_shot = make_shot(scene_id=scene_id, sequence_no=3)
    data = _make_mp4(tmp_path / "origin.mp4")
    _completed_video_artifact(conn, tmp_path, origin_shot, data)
    source = _upload_source(
        api_client, target_shot, data, origin_shot_id=origin_shot
    ).json()
    frame = api_client.post(
        f"/api/artifacts/{source['artifact_id']}/frames", json={"position": "last"}
    ).json()
    api_client.post(f"/api/reference-assets/{frame['reference_asset_id']}/approve")

    # Подмена sha256 исходника: он больше не совпадает с готовым видео origin.
    conn.execute(
        text("UPDATE artifacts SET sha256 = :sha WHERE id = :id"),
        {"sha": "e" * 64, "id": source["artifact_id"]},
    )
    response = api_client.post(
        f"/api/shots/{target_shot}/keyframe",
        json={"reference_asset_id": frame["reference_asset_id"]},
    )
    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "continuation_provenance_mismatch"
    assert response.json()["detail"]["reason"] == "origin_source_sha256"


def test_render_gate_rejects_tampered_frame_and_source_sha(
    api_client,
    conn: Connection,
    project_id,
    scene_id,
    make_shot,
    tmp_path: Path,
) -> None:
    origin_shot = make_shot(scene_id=scene_id, sequence_no=2)
    target_shot = make_shot(scene_id=scene_id, sequence_no=3)
    data = _make_mp4(tmp_path / "origin.mp4")
    _completed_video_artifact(conn, tmp_path, origin_shot, data)
    source = _upload_source(
        api_client, target_shot, data, origin_shot_id=origin_shot
    ).json()
    frame = api_client.post(
        f"/api/artifacts/{source['artifact_id']}/frames", json={"position": "last"}
    ).json()
    api_client.post(f"/api/reference-assets/{frame['reference_asset_id']}/approve")
    keyframe = api_client.post(
        f"/api/shots/{target_shot}/keyframe",
        json={"reference_asset_id": frame["reference_asset_id"]},
    ).json()
    api_client.post(
        f"/api/shots/{target_shot}/attempts/{keyframe['attempt_id']}/promote-keyframe"
    )

    # frame_sha256: approved-референс неизменяем (S15), поэтому подменить кадр
    # в БД нельзя — проверяем перепроверку payload напрямую.
    from fastapi import HTTPException
    from sqlalchemy.orm import Session

    from app.api.shots import _verify_continuation_payload
    from app.models import Shot

    session = Session(
        bind=conn, expire_on_commit=False, join_transaction_mode="create_savepoint"
    )
    try:
        shot = session.get(Shot, target_shot)
        continuation = {
            "origin_shot_id": str(origin_shot),
            "target_shot_id": str(target_shot),
            "source_artifact_id": source["artifact_id"],
            "source_sha256": source["sha256"],
            "frame_reference_id": frame["reference_asset_id"],
            "frame_sha256": "0" * 64,
        }
        with pytest.raises(HTTPException) as error:
            _verify_continuation_payload(session, shot, continuation)
        assert error.value.status_code == 409
        assert error.value.detail["reason"] == "frame_sha256"
    finally:
        session.close()

    # source_sha256: исходник в artifacts не иммутабелен по UPDATE — проверяем
    # через штатный render-гейт.
    conn.execute(
        text(
            "INSERT INTO prompt_revisions"
            " (shot_id, prompt_type, version, prompt)"
            " VALUES (:id, 'motion', 1, 'test motion prompt')"
        ),
        {"id": target_shot},
    )
    conn.execute(
        text("UPDATE artifacts SET sha256 = :sha WHERE id = :id"),
        {"sha": "a" * 64, "id": source["artifact_id"]},
    )
    bad_source = api_client.post(f"/api/shots/{target_shot}/render")
    assert bad_source.status_code == 409
    assert bad_source.json()["detail"]["reason"] == "source_sha256"

    # Проверки дошли до данных: job не создан.
    assert (
        conn.execute(
            text("SELECT count(*) FROM jobs WHERE shot_id = :id"),
            {"id": target_shot},
        ).scalar_one()
        == 0
    )
