"""Публичное чтение job (WP-06): источник истины для статуса и UI.

WP-M1: к детали job добавлено последнее событие, появился журнал событий —
UI показывает этап и прогресс без SSE.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.api.deps import get_session, require_project
from app.api.worker import _append_event
from app.api.worker_schemas import JobDetailOut, JobEventOut, JobOut
from app.models import Event, Job, RenderAttempt, Scene, Shot

router = APIRouter(prefix="/api", tags=["jobs"])


def _job_project_id(session: Session, job: Job) -> uuid.UUID | None:
    if job.shot_id is not None:
        shot = session.get(Shot, job.shot_id)
        if shot is not None:
            scene = session.get(Scene, shot.scene_id)
            return scene.project_id if scene is not None else None
    if job.scene_id is not None:
        scene = session.get(Scene, job.scene_id)
        return scene.project_id if scene is not None else None
    return None


def _lock_job(session: Session, job_id: uuid.UUID) -> Job:
    job = session.scalar(select(Job).where(Job.id == job_id).with_for_update())
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    return job


def _job_detail(session: Session, job: Job) -> JobDetailOut:
    last = session.scalar(
        select(Event)
        .where(Event.job_id == job.id)
        .order_by(Event.sequence.desc())
        .limit(1)
    )
    return JobDetailOut(
        **JobOut.model_validate(job).model_dump(),
        last_event=JobEventOut.model_validate(last) if last is not None else None,
    )


def _require_job_scope(session: Session, job: Job, project_id: uuid.UUID | None) -> None:
    if project_id is not None and _job_project_id(session, job) != project_id:
        raise HTTPException(status_code=404, detail="job not found")


@router.post("/jobs/{job_id}/cancel", response_model=JobDetailOut)
def cancel_job(
    job_id: uuid.UUID,
    project_id: uuid.UUID | None = Query(default=None),
    session: Session = Depends(get_session),
) -> JobDetailOut:
    """Безопасная отмена: pending/retry_wait сразу, running — cancel_requested."""

    job = _lock_job(session, job_id)
    _require_job_scope(session, job, project_id)
    if job.status in ("cancelled", "cancel_requested"):
        return _job_detail(session, job)
    if job.status in ("completed", "failed", "lease_expired"):
        raise HTTPException(
            status_code=409,
            detail={"error": "job_not_cancellable", "status": job.status},
        )

    previous = job.status
    if previous in ("pending", "retry_wait"):
        job.status = "cancelled"
        job.error_code = "cancelled"
        job.lease_until = None
        job.external_id = None
        job.run_after = None
        for attempt in session.scalars(
            select(RenderAttempt).where(
                RenderAttempt.job_id == job.id,
                RenderAttempt.status.in_(("pending", "running")),
            )
        ):
            attempt.status = "cancelled"
            attempt.parameters = {
                **(attempt.parameters or {}),
                "cancelled": True,
                "error_code": "cancelled",
            }
        _append_event(
            session,
            job_id=job.id,
            event="failed",
            payload={
                "error_code": "cancelled",
                "cancelled": True,
                "previous_status": previous,
                "retryable": False,
            },
        )
    else:
        job.status = "cancel_requested"
        job.error_code = "cancel_requested"
        _append_event(
            session,
            job_id=job.id,
            event="progress",
            payload={"cancel_requested": True, "previous_status": previous},
        )
    session.commit()
    session.refresh(job)
    return _job_detail(session, job)


@router.post("/jobs/{job_id}/retry", response_model=JobDetailOut)
def retry_job(
    job_id: uuid.UUID,
    project_id: uuid.UUID | None = Query(default=None),
    session: Session = Depends(get_session),
) -> JobDetailOut:
    """Ручной retry failed/lease_expired/cancelled; новый prompt не создаётся."""

    job = _lock_job(session, job_id)
    _require_job_scope(session, job, project_id)
    if job.status in ("retry_wait", "pending"):
        return _job_detail(session, job)
    if job.status not in ("failed", "lease_expired", "cancelled"):
        raise HTTPException(
            status_code=409,
            detail={"error": "job_not_retryable", "status": job.status},
        )
    if job.attempts >= job.max_attempts:
        raise HTTPException(
            status_code=409,
            detail={"error": "retry_exhausted", "attempts": job.attempts},
        )
    running = list(
        session.scalars(
            select(RenderAttempt).where(
                RenderAttempt.job_id == job.id,
                RenderAttempt.status == "running",
            )
        )
    )
    if running and job.status != "lease_expired":
        raise HTTPException(
            status_code=409,
            detail={"error": "recovery_required", "reason": "running_attempt"},
        )
    for attempt in running:
        # Явный retry lease_expired закрывает осиротевшую попытку; recovery
        # тем же worker_name остаётся доступным до retry.
        attempt.status = "failed"
        attempt.parameters = {
            **(attempt.parameters or {}),
            "lease_expired": True,
            "recovered_by_retry": True,
            "error_code": "lease_expired_retry",
        }
    previous = job.status
    job.status = "retry_wait"
    job.error_code = None
    job.lease_owner = None
    job.lease_until = None
    job.external_id = None
    job.run_after = None
    job.heartbeat_at = None
    _append_event(
        session,
        job_id=job.id,
        event="resumed",
        payload={"retry": True, "previous_status": previous},
    )
    session.commit()
    session.refresh(job)
    return _job_detail(session, job)


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(
    status_filter: str | None = Query(default=None, alias="status"),
    project_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_session),
) -> list[JobOut]:
    statement = select(Job).order_by(Job.created_at.desc()).limit(limit)
    if status_filter is not None:
        statement = statement.where(Job.status == status_filter)
    if project_id is not None:
        require_project(session, project_id)
        shot_ids = select(Shot.id).join(Scene, Scene.id == Shot.scene_id).where(
            Scene.project_id == project_id
        )
        scene_ids = select(Scene.id).where(Scene.project_id == project_id)
        statement = statement.where(
            or_(Job.shot_id.in_(shot_ids), Job.scene_id.in_(scene_ids))
        )
    return [JobOut.model_validate(job) for job in session.scalars(statement)]


@router.get("/jobs/{job_id}", response_model=JobDetailOut)
def get_job(
    job_id: uuid.UUID,
    project_id: uuid.UUID | None = Query(default=None),
    session: Session = Depends(get_session),
) -> JobDetailOut:
    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    _require_job_scope(session, job, project_id)
    return _job_detail(session, job)


@router.get("/jobs/{job_id}/events", response_model=list[JobEventOut])
def list_job_events(
    job_id: uuid.UUID,
    project_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=200, ge=1, le=1000),
    session: Session = Depends(get_session),
) -> list[JobEventOut]:
    """Последние `limit` событий в хронологическом порядке."""

    job = session.get(Job, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail="job not found")
    if project_id is not None and _job_project_id(session, job) != project_id:
        raise HTTPException(status_code=404, detail="job not found")
    events = list(
        session.scalars(
            select(Event)
            .where(Event.job_id == job_id)
            .order_by(Event.sequence.desc())
            .limit(limit)
        )
    )
    events.reverse()
    return [JobEventOut.model_validate(event) for event in events]
