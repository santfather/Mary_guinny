"""Импорт внешнего видео как дубля шота (WP-CLIP-EXPORT-01, G8).

Зачем: часть шотов клипа (пролёты над деревней, кран над погостом) удобнее
сделать во внешнем генераторе. Чтобы такие ролики жили в приложении наравне с
рендерами LTX — видны в «Попытках» шота и собираются экспортом, — MP4
сохраняется как обычная видео-попытка.

Инварианты:
- видео-попытка обязана иметь job (S12), поэтому создаётся завершённая job
  `video_import`: воркер её не забирает (статус `completed`, kind не GPU);
- MP4 проверяется (`probe_mp4`: есть видеодорожка), sha256 пересчитывается;
- стартовый кадр и утверждённый дубль шота не меняются: утверждает человек.
"""

from __future__ import annotations

import hashlib
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.artifacts import MAX_UPLOAD_BYTES, read_body_sync
from app.api.deps import get_session, get_store
from app.api.shots import require_shot
from app.models import Artifact, Job, RenderAttempt
from app.storage import BlobStore
from app.video_probe import VideoProbeError, probe_mp4

router = APIRouter(prefix="/api", tags=["video-imports"])

VIDEO_IMPORT_KIND = "video_import"
IMPORT_WORKFLOW_VERSION = "external-import-v1"
VIDEO_MIME = "video/mp4"


class VideoImportOut(BaseModel):
    attempt_id: uuid.UUID
    job_id: uuid.UUID
    artifact_id: uuid.UUID
    sha256: str
    bytes: int
    duration_s: float
    has_audio: bool
    duplicate: bool


@router.post(
    "/shots/{shot_id}/import-video",
    response_model=VideoImportOut,
    status_code=status.HTTP_201_CREATED,
)
def import_video(
    shot_id: uuid.UUID,
    request: Request,
    x_content_sha256: str = Header(..., alias="X-Content-SHA256"),
    content_type: str | None = Header(default=None),
    source: str = Query(default="external", min_length=1, max_length=64),
    note: str | None = Query(default=None, max_length=500),
    session: Session = Depends(get_session),
    store: BlobStore = Depends(get_store),
) -> VideoImportOut:
    """Тело запроса — MP4. Создаёт завершённую видео-попытку шота."""

    mime_type = (content_type or "").split(";")[0].strip()
    if mime_type != VIDEO_MIME:
        raise HTTPException(status_code=415, detail="ожидается video/mp4")
    body = read_body_sync(request, MAX_UPLOAD_BYTES)
    if not body:
        raise HTTPException(status_code=422, detail="empty body")
    digest = hashlib.sha256(body).hexdigest()
    if digest != x_content_sha256.strip().lower():
        raise HTTPException(
            status_code=422,
            detail={"error": "sha256_mismatch", "expected": x_content_sha256, "actual": digest},
        )
    try:
        info = probe_mp4(body)
    except VideoProbeError as error:
        raise HTTPException(
            status_code=422, detail={"error": "invalid_mp4", "detail": str(error)}
        ) from error
    if not info.has_video:
        raise HTTPException(status_code=422, detail={"error": "invalid_mp4", "detail": "no video"})

    shot = require_shot(session, shot_id)
    existing = session.execute(
        select(Artifact, RenderAttempt)
        .join(RenderAttempt, RenderAttempt.id == Artifact.attempt_id)
        .where(
            RenderAttempt.shot_id == shot.id,
            RenderAttempt.workflow_version == IMPORT_WORKFLOW_VERSION,
            Artifact.sha256 == digest,
        )
        .limit(1)
    ).first()
    if existing is not None:
        artifact, attempt = existing
        return VideoImportOut(
            attempt_id=attempt.id,
            job_id=attempt.job_id,
            artifact_id=artifact.id,
            sha256=artifact.sha256,
            bytes=artifact.bytes,
            duration_s=float(attempt.duration_s or 0),
            has_audio=info.has_audio,
            duplicate=True,
        )

    job = Job(
        kind=VIDEO_IMPORT_KIND,
        shot_id=shot.id,
        status="completed",
        payload={"source": source, "note": note, "sha256": digest},
        attempts=0,
        max_attempts=1,
    )
    session.add(job)
    session.flush()
    parameters = {"source": "external_import", "generator": source, "note": note}
    attempt = RenderAttempt(
        shot_id=shot.id,
        job_id=job.id,
        kind="video",
        status="completed",
        workflow_version=IMPORT_WORKFLOW_VERSION,
        parameters=parameters,
        duration_s=Decimal(str(round(info.duration_s, 3))),
    )
    session.add(attempt)
    session.flush()
    blob = store.put_bytes(body, suffix=".mp4")
    artifact = Artifact(
        attempt_id=attempt.id,
        source="attempt",
        kind="video",
        storage_key=blob.storage_key,
        sha256=blob.sha256,
        bytes=blob.size,
        mime_type=VIDEO_MIME,
    )
    session.add(artifact)
    session.commit()
    return VideoImportOut(
        attempt_id=attempt.id,
        job_id=job.id,
        artifact_id=artifact.id,
        sha256=artifact.sha256,
        bytes=artifact.bytes,
        duration_s=round(info.duration_s, 3),
        has_audio=info.has_audio,
        duplicate=False,
    )
