"""STAGE 2 (A-01/M-04/A-11): job lifecycle cancel/retry/reaper/fault injection."""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.lifecycle import close_unrecovered_attempts
from app.api.worker import _expire_leases


def _token(api_client) -> dict[str, str]:
    return {"X-Worker-Token": api_client.app.state.settings.worker_token}


def _job(conn: Connection, shot_id, **overrides) -> uuid.UUID:
    value = uuid.uuid4()
    values = {
        "id": value,
        "kind": "postprocess",
        "shot_id": shot_id,
        "status": "pending",
        "attempts": 0,
        "max_attempts": 3,
        "lease_owner": None,
        "lease_until": None,
        "payload": "{}",
    }
    values.update(overrides)
    conn.execute(
        text(
            "INSERT INTO jobs"
            " (id, kind, shot_id, status, attempts, max_attempts, lease_owner,"
            "  lease_until, payload)"
            " VALUES (:id, :kind, :shot_id, :status, :attempts, :max_attempts,"
            "  :lease_owner, :lease_until, CAST(:payload AS jsonb))"
        ),
        values,
    )
    return value


def _attempt(conn: Connection, job_id: uuid.UUID, shot_id, status: str = "running") -> uuid.UUID:
    value = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO render_attempts (id, shot_id, job_id, kind, status)"
            " VALUES (:id, :shot, :job, 'video', :status)"
        ),
        {"id": value, "shot": shot_id, "job": job_id, "status": status},
    )
    return value


def test_cancel_pending_is_immediate_and_idempotent(
    api_client, conn: Connection, shot_id
) -> None:
    job_id = _job(conn, shot_id, status="pending")
    first = api_client.post(f"/api/jobs/{job_id}/cancel")
    assert first.status_code == 200
    assert first.json()["status"] == "cancelled"
    assert first.json()["error_code"] == "cancelled"
    second = api_client.post(f"/api/jobs/{job_id}/cancel")
    assert second.status_code == 200
    assert second.json()["status"] == "cancelled"
    events = [
        row[0]
        for row in conn.execute(
            text("SELECT event FROM events WHERE job_id = :id ORDER BY sequence"),
            {"id": job_id},
        )
    ]
    assert events == ["failed"]


def test_cancel_running_sets_signal_and_worker_fails_attempt(
    api_client, conn: Connection, shot_id
) -> None:
    job_id = _job(
        conn,
        shot_id,
        status="running",
        lease_owner="worker-a",
        lease_until=datetime.now(timezone.utc) + timedelta(minutes=5),
        attempts=1,
    )
    attempt_id = _attempt(conn, job_id, shot_id)
    response = api_client.post(f"/api/jobs/{job_id}/cancel")
    assert response.status_code == 200
    assert response.json()["status"] == "cancel_requested"
    again = api_client.post(f"/api/jobs/{job_id}/cancel")
    assert again.status_code == 200
    assert again.json()["status"] == "cancel_requested"
    signals = conn.execute(
        text(
            "SELECT count(*) FROM events WHERE job_id = :id"
            " AND event = 'progress' AND payload->>'cancel_requested' = 'true'"
        ),
        {"id": job_id},
    ).scalar_one()
    assert signals == 1

    heartbeat = api_client.post(
        f"/api/worker/jobs/{job_id}/heartbeat",
        json={"worker_name": "worker-a"},
        headers=_token(api_client),
    )
    assert heartbeat.status_code == 200
    assert heartbeat.json()["status"] == "cancel_requested"

    failed = api_client.post(
        f"/api/worker/jobs/{job_id}/fail",
        json={
            "worker_name": "worker-a",
            "error_code": "cancelled_by_user",
            "retryable": False,
            "message": "cancel requested",
        },
        headers=_token(api_client),
    )
    assert failed.status_code == 200
    assert failed.json()["status"] == "failed"
    job = api_client.get(f"/api/jobs/{job_id}").json()
    assert job["status"] == "failed"
    assert job["error_code"] == "cancelled_by_user"
    attempt_status = conn.execute(
        text("SELECT status FROM render_attempts WHERE id = :id"), {"id": attempt_id}
    ).scalar_one()
    assert attempt_status == "failed"


def test_cancel_vs_complete_race_complete_wins(
    api_client, conn: Connection, shot_id
) -> None:
    job_id = _job(
        conn,
        shot_id,
        status="running",
        lease_owner="worker-a",
        lease_until=datetime.now(timezone.utc) + timedelta(minutes=5),
        attempts=1,
    )
    attempt_id = _attempt(conn, job_id, shot_id)
    artifact_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO artifacts"
            " (id, source, attempt_id, kind, storage_key, sha256, bytes, mime_type)"
            " VALUES (:id, 'attempt', :attempt, 'video', :key, :sha, 10, 'video/mp4')"
        ),
        {
            "id": artifact_id,
            "attempt": attempt_id,
            "key": f"blobs/{artifact_id.hex[:2]}/{artifact_id.hex}.mp4",
            "sha": artifact_id.hex + artifact_id.hex,
        },
    )
    completed = api_client.post(
        f"/api/worker/jobs/{job_id}/complete",
        json={"worker_name": "worker-a"},
        headers=_token(api_client),
    )
    assert completed.status_code == 200
    assert completed.json()["status"] == "completed"
    cancel = api_client.post(f"/api/jobs/{job_id}/cancel")
    assert cancel.status_code == 409
    assert cancel.json()["detail"]["error"] == "job_not_cancellable"


def test_retry_failed_and_lease_expired(
    api_client, conn: Connection, shot_id
) -> None:
    failed = _job(conn, shot_id, status="failed", attempts=1, error_code="comfy_error")
    retried = api_client.post(f"/api/jobs/{failed}/retry")
    assert retried.status_code == 200
    assert retried.json()["status"] == "retry_wait"
    assert retried.json()["error_code"] is None
    assert api_client.post(f"/api/jobs/{failed}/retry").json()["status"] == "retry_wait"

    expired = _job(
        conn,
        shot_id,
        status="lease_expired",
        attempts=1,
        lease_owner="worker-a",
        lease_until=None,
    )
    attempt_id = _attempt(conn, expired, shot_id, status="running")
    retried_expired = api_client.post(f"/api/jobs/{expired}/retry")
    assert retried_expired.status_code == 200
    assert retried_expired.json()["status"] == "retry_wait"
    attempt = conn.execute(
        text("SELECT status, parameters FROM render_attempts WHERE id = :id"),
        {"id": attempt_id},
    ).one()
    assert attempt.status == "failed"
    assert attempt.parameters["recovered_by_retry"] is True


def test_retry_exhausted_and_not_cancellable(api_client, conn: Connection, shot_id) -> None:
    exhausted = _job(conn, shot_id, status="failed", attempts=3, max_attempts=3)
    response = api_client.post(f"/api/jobs/{exhausted}/retry")
    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "retry_exhausted"

    completed = _job(conn, shot_id, status="completed")
    assert api_client.post(f"/api/jobs/{completed}/cancel").status_code == 409
    assert api_client.post(f"/api/jobs/{completed}/retry").status_code == 409


def test_cancel_project_scope(api_client, conn: Connection, shot_id, second_project_id) -> None:
    job_id = _job(conn, shot_id, status="pending")
    response = api_client.post(
        f"/api/jobs/{job_id}/cancel",
        params={"project_id": str(second_project_id)},
    )
    assert response.status_code == 404


def test_lease_expiry_keeps_recovery_window_then_reaper_closes(
    api_client, conn: Connection, shot_id
) -> None:
    job_id = _job(
        conn,
        shot_id,
        status="running",
        lease_owner="worker-a",
        lease_until=datetime.now(timezone.utc) - timedelta(minutes=1),
        attempts=1,
    )
    attempt_id = _attempt(conn, job_id, shot_id, status="running")
    with Session(bind=conn) as session:
        expired = _expire_leases(session)
        assert expired == 1
        session.flush()
    job_status = conn.execute(
        text("SELECT status FROM jobs WHERE id = :id"), {"id": job_id}
    ).scalar_one()
    attempt_status = conn.execute(
        text("SELECT status FROM render_attempts WHERE id = :id"), {"id": attempt_id}
    ).scalar_one()
    assert job_status == "lease_expired"
    assert attempt_status == "running"  # WP-M4 recovery ещё возможен

    conn.execute(
        text(
            "UPDATE jobs SET updated_at = now() - interval '1 hour' WHERE id = :id"
        ),
        {"id": job_id},
    )
    with Session(bind=conn) as session:
        closed = close_unrecovered_attempts(session, grace_s=0)
        assert closed == 1
        session.flush()
    attempt = conn.execute(
        text("SELECT status, parameters FROM render_attempts WHERE id = :id"),
        {"id": attempt_id},
    ).one()
    assert attempt.status == "failed"
    assert attempt.parameters["unrecovered"] is True


def test_render_without_prompt_is_rejected_before_job(
    api_client, conn: Connection, shot_id
) -> None:
    artifact_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO artifacts"
            " (id, source, kind, storage_key, sha256, bytes, mime_type)"
            " VALUES (:id, 'upload', 'keyframe', :key, :sha, 1, 'image/png')"
        ),
        {
            "id": artifact_id,
            "key": f"blobs/{artifact_id.hex}.png",
            "sha": uuid.uuid4().hex + uuid.uuid4().hex,
        },
    )
    conn.execute(
        text("UPDATE shots SET start_keyframe_artifact_id = :id WHERE id = :shot"),
        {"id": artifact_id, "shot": shot_id},
    )
    response = api_client.post(f"/api/shots/{shot_id}/render")
    assert response.status_code == 409
    assert response.json()["detail"]["error"] == "missing_prompt"
    assert (
        conn.execute(
            text("SELECT count(*) FROM jobs WHERE shot_id = :id"), {"id": shot_id}
        ).scalar_one()
        == 0
    )
