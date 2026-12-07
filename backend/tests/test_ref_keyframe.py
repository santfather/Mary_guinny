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
