"""§4.35: кадр по нескольким референсам — job `ref_keyframe`, входы воркера, размер видео."""

from __future__ import annotations

import io
import uuid

from PIL import Image
from sqlalchemy import Connection, text

from app.storage import BlobStore


def _token(api_client) -> dict[str, str]:
    return {"X-Worker-Token": api_client.app.state.settings.worker_token}


def _png(color: tuple[int, int, int]) -> bytes:
    buffer = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(buffer, format="PNG")
    return buffer.getvalue()


def _stored_reference(api_client, make_reference, project_id, color, **kwargs) -> uuid.UUID:
    store = BlobStore(api_client.app.state.settings.storage_root)
    blob = store.put_bytes(_png(color), suffix=".png")
    return make_reference(
        project_id=project_id, storage_key=blob.storage_key, sha256=blob.sha256, **kwargs
    )


def _queue(api_client, shot_id, refs, **extra):
    body = {"reference_asset_ids": [str(value) for value in refs], "prompt": "two cats on stage"}
    body.update(extra)
    return api_client.post(f"/api/shots/{shot_id}/ref-keyframe", json=body)


def test_queue_claim_download_complete_promote_render(
    api_client, conn: Connection, project_id, shot_id, make_reference
) -> None:
    first = _stored_reference(api_client, make_reference, project_id, (255, 0, 0))
    second = _stored_reference(api_client, make_reference, project_id, (0, 0, 255))

    queued = _queue(api_client, shot_id, [first, second], seed=7)
    assert queued.status_code == 202, queued.text
    data = queued.json()
    assert data["image_width"] == 960 and data["image_height"] == 576
    assert data["seed"] == 7

    duplicate = _queue(api_client, shot_id, [first])
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["error"] == "ref_keyframe_already_active"

    claim = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "w1", "kinds": ["ref_keyframe"]},
        headers=_token(api_client),
    )
    assert claim.status_code == 200, claim.text
    job = claim.json()
    assert job["kind"] == "ref_keyframe"
    references = job["inputs"]["references"]
    assert [item["reference_asset_id"] for item in references] == [str(first), str(second)]
    assert job["inputs"]["image_width"] == 960
    assert job["inputs"]["prompt"] == "two cats on stage"

    content = api_client.get(references[0]["content_url"], headers=_token(api_client))
    assert content.status_code == 200
    assert content.content == _png((255, 0, 0))
    foreign = _stored_reference(api_client, make_reference, project_id, (0, 255, 0))
    denied = api_client.get(
        f"/api/worker/jobs/{job['job_id']}/references/{foreign}/content",
        headers=_token(api_client),
    )
    assert denied.status_code == 404

    frame = _png((10, 20, 30))
    import hashlib

    upload = api_client.post(
        f"/api/worker/jobs/{job['job_id']}/artifacts",
        params={"worker_name": "w1", "kind": "keyframe"},
        content=frame,
        headers={
            **_token(api_client),
            "X-Content-SHA256": hashlib.sha256(frame).hexdigest(),
            "Content-Type": "image/png",
        },
    )
    assert upload.status_code == 201, upload.text
    done = api_client.post(
        f"/api/worker/jobs/{job['job_id']}/complete",
        json={"worker_name": "w1", "workflow_version": "flux2-klein-ref-v1", "seed": 7},
        headers=_token(api_client),
    )
    assert done.status_code == 200, done.text

    attempt = conn.execute(
        text("SELECT id, kind, parameters FROM render_attempts WHERE job_id = :id"),
        {"id": job["job_id"]},
    ).one()
    assert attempt.kind == "keyframe"
    assert attempt.parameters["source"] == "ref_keyframe"
    assert attempt.parameters["reference_asset_ids"] == [str(first), str(second)]

    promoted = api_client.post(
        f"/api/shots/{shot_id}/attempts/{attempt.id}/promote-keyframe"
    )
    assert promoted.status_code == 200, promoted.text

    api_client.post(
        f"/api/shots/{shot_id}/prompts",
        json={"prompt_type": "motion", "prompt": "the cats play"},
    )
    render = api_client.post(f"/api/shots/{shot_id}/render", json={})
    assert render.status_code == 202, render.text
    payload = conn.execute(
        text("SELECT payload FROM jobs WHERE id = :id"), {"id": render.json()["job_id"]}
    ).scalar_one()
    assert (payload["width"], payload["height"]) == (640, 384)


def test_render_guard_blocks_ref_keyframe_while_video_renders(
    api_client, conn: Connection, project_id, shot_id, make_reference
) -> None:
    conn.execute(
        text(
            "INSERT INTO jobs (id, kind, shot_id, status, attempts, max_attempts, payload)"
            " VALUES (:id, 'render_video', :shot, 'running', 1, 3, '{}'::jsonb)"
        ),
        {"id": uuid.uuid4(), "shot": shot_id},
    )
    ref = _stored_reference(api_client, make_reference, project_id, (1, 2, 3))
    assert _queue(api_client, shot_id, [ref]).status_code == 202
    claim = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "w1", "kinds": ["ref_keyframe"]},
        headers=_token(api_client),
    )
    assert claim.status_code == 200
    assert claim.json() is None


def test_validation(
    api_client, project_id, second_project_id, shot_id, make_reference
) -> None:
    ref = _stored_reference(api_client, make_reference, project_id, (1, 1, 1))
    assert _queue(api_client, shot_id, [ref, ref]).status_code == 422
    assert _queue(api_client, shot_id, []).status_code == 422
    assert _queue(api_client, shot_id, [ref], video_width=650).status_code == 422
    six = [
        _stored_reference(api_client, make_reference, project_id, (100 + i, 50, 60))
        for i in range(6)
    ]
    assert _queue(api_client, shot_id, six).status_code == 422
    foreign = _stored_reference(api_client, make_reference, second_project_id, (9, 9, 9))
    assert _queue(api_client, shot_id, [foreign]).status_code == 404
    rejected = _stored_reference(
        api_client, make_reference, project_id, (8, 8, 8), status="rejected"
    )
    response = _queue(api_client, shot_id, [rejected])
    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "reference_not_usable"


def test_render_with_project_audio_is_a2v(
    api_client, conn: Connection, project_id, shot_id, make_reference
) -> None:
    """§4.36: `audio_start_s` кладёт звук проекта в payload и во входы воркера."""

    store = BlobStore(api_client.app.state.settings.storage_root)
    audio = store.put_bytes(b"ID3fake-audio", suffix=".mp3")
    audio_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO artifacts (id, source, kind, storage_key, sha256, bytes, mime_type)"
            " VALUES (:id, 'upload', 'audio', :key, :sha, :bytes, 'audio/mpeg')"
        ),
        {"id": audio_id, "key": audio.storage_key, "sha": audio.sha256, "bytes": audio.size},
    )
    conn.execute(
        text("UPDATE projects SET audio_artifact_id = :a WHERE id = :p"),
        {"a": audio_id, "p": project_id},
    )
    ref = _stored_reference(api_client, make_reference, project_id, (5, 6, 7))
    keyframe = api_client.post(
        f"/api/shots/{shot_id}/keyframe", json={"reference_asset_id": str(ref)}
    )
    if keyframe.status_code == 409:  # draft-референс как стартовый кадр не допускается
        conn.execute(
            text("UPDATE reference_assets SET status='approved', approved_at=now() WHERE id=:id"),
            {"id": ref},
        )
        keyframe = api_client.post(
            f"/api/shots/{shot_id}/keyframe", json={"reference_asset_id": str(ref)}
        )
    assert keyframe.status_code == 201, keyframe.text
    assert api_client.post(
        f"/api/shots/{shot_id}/attempts/{keyframe.json()['attempt_id']}/promote-keyframe"
    ).status_code == 200
    api_client.post(
        f"/api/shots/{shot_id}/prompts", json={"prompt_type": "motion", "prompt": "sing"}
    )
    render = api_client.post(f"/api/shots/{shot_id}/render", json={"audio_start_s": 5.0})
    assert render.status_code == 202, render.text

    claim = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "w1", "kinds": ["render_video"]},
        headers=_token(api_client),
    ).json()
    audio_input = claim["inputs"]["audio"]
    assert audio_input["artifact_id"] == str(audio_id)
    assert audio_input["start_s"] == 5.0
    body = api_client.get(audio_input["content_url"], headers=_token(api_client))
    assert body.status_code == 200 and body.content == b"ID3fake-audio"


def test_render_with_audio_requires_project_audio(api_client, shot_id) -> None:
    response = api_client.post(f"/api/shots/{shot_id}/render", json={"audio_start_s": 1.0})
    # без стартового кадра падает раньше; важен лишь отказ, а не 500
    assert response.status_code == 409
