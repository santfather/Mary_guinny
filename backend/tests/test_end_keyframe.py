"""§4.38: конечный кадр шота — ref_keyframe с ролью end и второй якорь рендера."""

from __future__ import annotations

import hashlib
import uuid

from sqlalchemy import Connection, text

from tests.test_ref_keyframe import _png, _queue, _stored_reference, _token


def _claim(api_client, kind: str) -> dict:
    claim = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "w1", "kinds": [kind]},
        headers=_token(api_client),
    )
    assert claim.status_code == 200, claim.text
    job = claim.json()
    assert job is not None and job["kind"] == kind
    return job


def _finish_keyframe(api_client, conn: Connection, job: dict, color) -> uuid.UUID:
    frame = _png(color)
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
        json={"worker_name": "w1", "workflow_version": "flux3-klein-ref-v1", "seed": 7},
        headers=_token(api_client),
    )
    assert done.status_code == 200, done.text
    return conn.execute(
        text("SELECT id FROM render_attempts WHERE job_id = :id"), {"id": job["job_id"]}
    ).scalar_one()


def test_end_keyframe_flow(
    api_client, conn: Connection, project_id, shot_id, make_reference
) -> None:
    ref = _stored_reference(api_client, make_reference, project_id, (255, 0, 0))

    no_start = _queue(api_client, shot_id, [], role="end")
    assert no_start.status_code == 409
    assert no_start.json()["detail"]["error"] == "missing_start_frame"

    assert _queue(api_client, shot_id, [ref], video_width=448, video_height=832).status_code == 202
    start_job = _claim(api_client, "ref_keyframe")
    assert "steps" not in start_job["inputs"]  # шаги выбирает воркер под свою модель FLUX
    start_attempt = _finish_keyframe(api_client, conn, start_job, (10, 20, 30))
    assert api_client.post(
        f"/api/shots/{shot_id}/attempts/{start_attempt}/promote-keyframe"
    ).status_code == 200

    queued = _queue(api_client, shot_id, [], role="end", video_width=448, video_height=832)
    assert queued.status_code == 202, queued.text
    end_job = _claim(api_client, "ref_keyframe")
    inputs = end_job["inputs"]
    assert inputs["keyframe_role"] == "end" and inputs["references"] == []
    start_image = api_client.get(inputs["start_image"]["content_url"], headers=_token(api_client))
    assert start_image.status_code == 200 and start_image.content == _png((10, 20, 30))
    end_attempt = _finish_keyframe(api_client, conn, end_job, (40, 50, 60))
    parameters = conn.execute(
        text("SELECT parameters FROM render_attempts WHERE id = :id"), {"id": end_attempt}
    ).scalar_one()
    assert parameters["keyframe_role"] == "end"
    listed = api_client.get(f"/api/shots/{shot_id}").json()["attempts"]
    shown = {item["id"]: item["render_parameters"] or {} for item in listed}
    assert shown[str(end_attempt)]["keyframe_role"] == "end"  # UI отличает конечный кадр
    assert shown[str(start_attempt)]["video_width"] == 448

    promote = api_client.post(f"/api/shots/{shot_id}/attempts/{end_attempt}/promote-keyframe")
    assert promote.status_code == 409
    assert promote.json()["detail"]["error"] == "end_keyframe_cannot_be_start"

    api_client.post(
        f"/api/shots/{shot_id}/prompts", json={"prompt_type": "motion", "prompt": "he turns"}
    )
    wrong = api_client.post(
        f"/api/shots/{shot_id}/render", json={"end_keyframe_attempt_id": str(start_attempt)}
    )
    assert wrong.status_code == 404
    with_audio = api_client.post(
        f"/api/shots/{shot_id}/render",
        json={"end_keyframe_attempt_id": str(end_attempt), "audio_start_s": 1.0},
    )
    assert with_audio.status_code == 422

    render = api_client.post(
        f"/api/shots/{shot_id}/render",
        json={"end_keyframe_attempt_id": str(end_attempt), "end_keyframe_strength": 0.8},
    )
    assert render.status_code == 202, render.text
    payload = conn.execute(
        text("SELECT payload FROM jobs WHERE id = :id"), {"id": render.json()["job_id"]}
    ).scalar_one()
    assert payload["end_keyframe"]["attempt_id"] == str(end_attempt)
    assert payload["end_keyframe"]["strength"] == 0.8
    assert (payload["width"], payload["height"]) == (448, 832)

    render_job = _claim(api_client, "render_video")
    end_image = render_job["inputs"]["end_image"]
    content = api_client.get(end_image["content_url"], headers=_token(api_client))
    assert content.status_code == 200 and content.content == _png((40, 50, 60))
    assert end_image["sha256"] == hashlib.sha256(_png((40, 50, 60))).hexdigest()
    attempt_parameters = conn.execute(
        text("SELECT parameters FROM render_attempts WHERE job_id = :id"),
        {"id": render_job["job_id"]},
    ).scalar_one()
    assert attempt_parameters["end_keyframe_attempt_id"] == str(end_attempt)
    assert attempt_parameters["end_keyframe_strength"] == 0.8


def test_end_keyframe_reference_limit(api_client, project_id, shot_id, make_reference) -> None:
    refs = [
        _stored_reference(api_client, make_reference, project_id, (200, i, 0)) for i in range(5)
    ]
    assert _queue(api_client, shot_id, refs, role="end").status_code == 422
