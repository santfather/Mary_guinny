"""STAGE 6F: Quick Generate uses the existing queue/storage, no hidden shot."""

from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import Connection, text

from test_queue import _token, make_mp4


def _png() -> bytes:
    # Minimal valid 1x1 PNG.
    return bytes.fromhex(
        "89504e470d0a1a0a0000000d49484452000000010000000108060000001f15c489"
        "0000000d49444154789c6360000000020001e221bc330000000049454e44ae426082"
    )


def _upload_input(api_client) -> dict:
    response = api_client.post(
        "/api/quick-generations/inputs",
        content=_png(),
        headers={"Content-Type": "image/png"},
    )
    assert response.status_code == 201, response.text
    return response.json()


def _create(api_client, input_id, **overrides) -> dict:
    body = {
        "prompt": "quick test prompt",
        "input_artifact_id": input_id,
        "workflow": "ltx23_mlx_q4_i2v",
        "preset": "safe",
        "seed": 7,
        "frames": 73,
        "fps": 24,
    }
    body.update(overrides)
    return api_client.post("/api/quick-generations", json=body)


def test_quick_generate_upload_queue_claim_complete_history(
    api_client, conn: Connection
) -> None:
    uploaded = _upload_input(api_client)
    created = _create(api_client, uploaded["id"])
    assert created.status_code == 201, created.text
    body = created.json()
    assert body["status"] == "pending"
    assert body["seed"] == 7
    assert body["input_artifact_id"] == uploaded["id"]
    assert body["output_artifact_id"] is None

    job = conn.execute(
        text("SELECT kind, quick_generation_id, shot_id, payload FROM jobs WHERE id = :id"),
        {"id": body["job_id"]},
    ).one()
    assert job.kind == "quick_generate"
    assert str(job.quick_generation_id) == body["id"]
    assert job.shot_id is None
    assert job.payload["prompt"] == "quick test prompt"
    assert job.payload["provenance"] == "quick_snapshot_v1"
    assert job.payload["width"] == 576
    assert job.payload["height"] == 1024

    claimed = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "quick-worker", "lease_seconds": 60},
        headers=_token(api_client),
    )
    assert claimed.status_code == 200, claimed.text
    claim = claimed.json()
    assert claim["kind"] == "quick_generate"
    assert claim["inputs"]["prompt"] == "quick test prompt"
    assert claim["inputs"]["frames"] == 73
    assert claim["inputs"]["width"] == 576
    assert claim["inputs"]["height"] == 1024
    assert claim["output_prefix"].startswith(f"quick/{body['id']}/attempts/")
    attempt = conn.execute(
        text("SELECT shot_id FROM render_attempts WHERE job_id = :id"),
        {"id": body["job_id"]},
    ).scalar_one()
    assert attempt is None

    video = make_mp4(duration_ms=1000, audio=True)
    digest = hashlib.sha256(video).hexdigest()
    upload = api_client.post(
        f"/api/worker/jobs/{body['job_id']}/artifacts?worker_name=quick-worker&kind=video",
        content=video,
        headers={
            **_token(api_client),
            "Content-Type": "video/mp4",
            "X-Content-SHA256": digest,
        },
    )
    assert upload.status_code == 201, upload.text
    completed = api_client.post(
        f"/api/worker/jobs/{body['job_id']}/complete",
        json={"worker_name": "quick-worker", "duration_s": 1.0, "native_fps": 24},
        headers=_token(api_client),
    )
    assert completed.status_code == 200, completed.text

    history = api_client.get("/api/quick-generations").json()
    item = next(row for row in history if row["id"] == body["id"])
    assert item["status"] == "completed"
    assert item["output_artifact_id"] == upload.json()["id"]
    assert item["output_content_url"].endswith("/content")
    detail = api_client.get(f"/api/quick-generations/{body['id']}").json()
    assert detail["job_id"] == body["job_id"]


def test_quick_generate_validation(api_client) -> None:
    uploaded = _upload_input(api_client)
    assert _create(api_client, None).status_code == 422
    assert _create(api_client, uploaded["id"], workflow="unknown").status_code == 422
    assert _create(api_client, uploaded["id"], frames=74).status_code == 422
    assert _create(api_client, uploaded["id"], width=65).status_code == 422
    assert _create(api_client, uploaded["id"], seed=2**31).status_code == 422
    bad = api_client.post(
        "/api/quick-generations/inputs",
        content=b"not an image",
        headers={"Content-Type": "image/png"},
    )
    assert bad.status_code == 422


def test_quick_generate_library_reference_and_scope(
    api_client, conn: Connection, project_id, second_project_id
) -> None:
    reference_response = api_client.post(
        f"/api/projects/{project_id}/references?kind=uploaded",
        content=_png(),
        headers={"Content-Type": "image/png"},
    )
    assert reference_response.status_code == 201, reference_response.text
    reference = reference_response.json()["id"]
    approved = api_client.post(f"/api/reference-assets/{reference}/approve")
    assert approved.status_code == 200, approved.text
    created = api_client.post(
        "/api/quick-generations",
        json={
            "prompt": "library reference prompt",
            "input_reference_id": str(reference),
            "input_project_id": str(project_id),
            "preset": "legacy_512",
            "frames": 73,
            "fps": 24,
            "seed": 0,
        },
    )
    assert created.status_code == 201, created.text
    body = created.json()
    input_artifact = conn.execute(
        text("SELECT source, kind, storage_key, metadata FROM artifacts WHERE id = :id"),
        {"id": body["input_artifact_id"]},
    ).one()
    assert input_artifact.source == "upload"
    assert input_artifact.kind == "quick_input"
    assert input_artifact.metadata["source"] == "library_reference"
    assert body["seed"] == 0
    assert body["width"] == 512

    wrong_project = api_client.post(
        "/api/quick-generations",
        json={
            "prompt": "foreign reference",
            "input_reference_id": str(reference),
            "input_project_id": str(second_project_id),
        },
    )
    assert wrong_project.status_code == 404


def test_quick_generate_cancel_retry(api_client) -> None:
    uploaded = _upload_input(api_client)
    body = _create(api_client, uploaded["id"]).json()
    cancelled = api_client.post(f"/api/jobs/{body['job_id']}/cancel")
    assert cancelled.status_code == 200
    assert cancelled.json()["status"] == "cancelled"
    retried = api_client.post(f"/api/jobs/{body['job_id']}/retry")
    assert retried.status_code == 200
    assert retried.json()["status"] == "retry_wait"
