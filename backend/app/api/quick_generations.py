"""STAGE 6F: one-off Quick Generate through the existing worker queue.

Quick generations are not hidden projects/shots. They use a dedicated
`quick_generations` record and a job of kind `quick_generate`; the job still
uses the same worker, lease, singleton, memory guards, storage and provenance.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import datetime
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.artifacts import read_body_with_limit
from app.api.deps import get_session, get_settings, get_store, require_project
from app.image_probe import ImageProbeError, probe_image_bytes
from app.models import Artifact, Job, QuickGeneration, ReferenceAsset, RenderAttempt
from app.presets import get_preset
from app.storage import BlobStore, StorageError

router = APIRouter(prefix="/api/quick-generations", tags=["quick-generations"])

QUICK_WORKFLOW = "ltx23_mlx_q4_i2v"
QUICK_WORKFLOWS = (QUICK_WORKFLOW,)
QUICK_PRESETS = ("safe", "wide", "legacy_512")
QUICK_SOURCE = "quick_input"
QUICK_ATTEMPT_KIND = "video"


class QuickInputOut(BaseModel):
    id: uuid.UUID
    content_url: str
    sha256: str
    bytes: int
    mime_type: str
    width: int
    height: int


class QuickGenerateRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=20000)
    input_artifact_id: uuid.UUID | None = None
    input_reference_id: uuid.UUID | None = None
    input_project_id: uuid.UUID | None = None
    workflow: Literal["ltx23_mlx_q4_i2v"] = QUICK_WORKFLOW
    preset: Literal["safe", "wide", "legacy_512"] = "safe"
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    width: int | None = Field(default=None, ge=64, le=3840)
    height: int | None = Field(default=None, ge=64, le=2160)
    frames: int = Field(default=73, ge=9, le=257)
    fps: int = Field(default=24, ge=1, le=60)
    cfg_scale: float | None = Field(default=None, ge=0, le=20)
    render_profile: Literal["baseline", "safe", "bf16", "fast", "quality", "experimental"] | None = None


class QuickGenerationOut(BaseModel):
    id: uuid.UUID
    job_id: uuid.UUID
    status: str
    error_code: str | None
    prompt: str
    workflow: str
    preset: str | None
    seed: int
    width: int
    height: int
    frames: int
    fps: float
    cfg_scale: float
    input_artifact_id: uuid.UUID | None
    input_content_url: str | None
    attempt_id: uuid.UUID | None
    output_artifact_id: uuid.UUID | None
    output_content_url: str | None
    created_at: datetime


def _artifact_content_url(artifact_id: uuid.UUID | None) -> str | None:
    return f"/api/artifacts/{artifact_id}/content" if artifact_id is not None else None


def _quick_input_out(artifact: Artifact) -> QuickInputOut:
    metadata = artifact.metadata_json or {}
    return QuickInputOut(
        id=artifact.id,
        content_url=_artifact_content_url(artifact.id) or "",
        sha256=artifact.sha256,
        bytes=artifact.bytes,
        mime_type=artifact.mime_type,
        width=int(metadata.get("width") or 0),
        height=int(metadata.get("height") or 0),
    )


def _validate_image_artifact(session: Session, artifact_id: uuid.UUID) -> Artifact:
    artifact = session.get(Artifact, artifact_id)
    if artifact is None or artifact.source != "upload" or artifact.kind != QUICK_SOURCE:
        raise HTTPException(status_code=404, detail="quick input image not found")
    if not artifact.mime_type.startswith("image/"):
        raise HTTPException(status_code=422, detail="quick input must be an image")
    return artifact


def _copy_reference_to_quick_input(
    session: Session,
    reference_id: uuid.UUID,
    project_id: uuid.UUID,
    store: BlobStore,
) -> Artifact:
    """Reuse the reference blob without copying bytes or creating a project/shot."""

    require_project(session, project_id)
    reference = session.get(ReferenceAsset, reference_id)
    if reference is None or reference.project_id != project_id:
        raise HTTPException(status_code=404, detail="reference image not found")
    if reference.status in ("rejected", "superseded"):
        raise HTTPException(status_code=409, detail="reference image is not usable")
    if reference.mime_type is None or not reference.mime_type.startswith("image/"):
        raise HTTPException(status_code=422, detail="reference is not an image")
    try:
        size = store.resolve(reference.storage_key).stat().st_size
    except (OSError, StorageError) as error:
        raise HTTPException(status_code=409, detail="reference content is missing") from error
    artifact = Artifact(
        source="upload",
        kind=QUICK_SOURCE,
        storage_key=reference.storage_key,
        sha256=reference.sha256,
        bytes=size,
        mime_type=reference.mime_type,
        metadata_json={
            "quick_input": True,
            "source": "library_reference",
            "project_id": str(project_id),
            "reference_asset_id": str(reference.id),
            "width": reference.width,
            "height": reference.height,
        },
    )
    session.add(artifact)
    session.flush()
    return artifact


@router.post("/inputs", response_model=QuickInputOut, status_code=status.HTTP_201_CREATED)
async def upload_quick_input(
    request: Request,
    response: Response,
    session: Session = Depends(get_session),
    settings=Depends(get_settings),
    store: BlobStore = Depends(get_store),
) -> QuickInputOut:
    """Upload a Quick Generate input image; never project- or shot-scoped."""

    body = await read_body_with_limit(request, settings.reference_upload_max_bytes)
    if not body:
        raise HTTPException(status_code=422, detail="empty body")
    try:
        info = probe_image_bytes(body)
    except ImageProbeError as error:
        raise HTTPException(status_code=422, detail=str(error)) from error
    if info.width * info.height > settings.reference_max_pixels:
        raise HTTPException(
            status_code=413,
            detail=f"quick input exceeds {settings.reference_max_pixels} pixels",
        )
    digest = hashlib.sha256(body).hexdigest()
    existing = session.scalar(
        select(Artifact).where(
            Artifact.source == "upload",
            Artifact.kind == QUICK_SOURCE,
            Artifact.sha256 == digest,
        )
    )
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return _quick_input_out(existing)
    blob = store.put_bytes(body, suffix={"image/png": ".png", "image/jpeg": ".jpg"}.get(info.mime_type, ""))
    artifact = Artifact(
        source="upload",
        kind=QUICK_SOURCE,
        storage_key=blob.storage_key,
        sha256=blob.sha256,
        bytes=blob.size,
        mime_type=info.mime_type,
        metadata_json={
            "quick_input": True,
            "source": "upload",
            "has_alpha": info.has_alpha,
            "width": info.width,
            "height": info.height,
        },
    )
    session.add(artifact)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="quick input upload conflict") from error
    session.refresh(artifact)
    return _quick_input_out(artifact)


def _validate_quick_dimensions(
    width: int, height: int, frames: int, fps: int, cfg_scale: float
) -> None:
    if width % 8 or height % 8:
        raise HTTPException(status_code=422, detail="width/height must be multiples of 8")
    if not (64 <= width <= 3840 and 64 <= height <= 2160):
        raise HTTPException(status_code=422, detail="width/height outside supported range")
    if frames % 8 != 1:
        raise HTTPException(status_code=422, detail="frames must be 8k+1")
    if not 1 <= fps <= 60:
        raise HTTPException(status_code=422, detail="fps must be 1..60")
    if not 0 <= cfg_scale <= 20:
        raise HTTPException(status_code=422, detail="cfg_scale must be 0..20")


def _quick_out(
    generation: QuickGeneration,
    job: Job | None,
    attempt: RenderAttempt | None,
    artifact: Artifact | None,
) -> QuickGenerationOut:
    return QuickGenerationOut(
        id=generation.id,
        job_id=job.id if job is not None else uuid.UUID(int=0),
        status=job.status if job is not None else "missing",
        error_code=job.error_code if job is not None else "quick_job_missing",
        prompt=generation.prompt,
        workflow=generation.workflow,
        preset=generation.preset,
        seed=generation.seed,
        width=generation.width,
        height=generation.height,
        frames=generation.frames,
        fps=float(generation.fps),
        cfg_scale=float(generation.cfg_scale),
        input_artifact_id=generation.input_artifact_id,
        input_content_url=_artifact_content_url(generation.input_artifact_id),
        attempt_id=attempt.id if attempt is not None else None,
        output_artifact_id=artifact.id if artifact is not None else None,
        output_content_url=_artifact_content_url(artifact.id if artifact is not None else None),
        created_at=generation.created_at,
    )


@router.post("", response_model=QuickGenerationOut, status_code=status.HTTP_201_CREATED)
def create_quick_generation(
    payload: QuickGenerateRequest,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_session),
    store: BlobStore = Depends(get_store),
) -> QuickGenerationOut:
    """Queue one I2V generation. I2V is the only installed Quick workflow."""

    if payload.input_artifact_id is None and payload.input_reference_id is None:
        raise HTTPException(status_code=422, detail={"error": "input_image_required"})
    if payload.input_artifact_id is not None and payload.input_reference_id is not None:
        raise HTTPException(status_code=422, detail={"error": "choose_one_input"})

    if payload.input_reference_id is not None:
        if payload.input_project_id is None:
            raise HTTPException(status_code=422, detail="input_project_id is required")
        input_artifact = _copy_reference_to_quick_input(
            session, payload.input_reference_id, payload.input_project_id, store
        )
    else:
        assert payload.input_artifact_id is not None
        input_artifact = _validate_image_artifact(session, payload.input_artifact_id)

    preset = get_preset(payload.preset)
    if preset is None:
        raise HTTPException(status_code=422, detail="unknown preset")
    width = payload.width or preset.width
    height = payload.height or preset.height
    cfg_scale = payload.cfg_scale if payload.cfg_scale is not None else preset.cfg_scale
    frames = payload.frames
    _validate_quick_dimensions(width, height, frames, payload.fps, cfg_scale)

    seed = payload.seed if payload.seed is not None else secrets.randbelow(2**31)
    generation = QuickGeneration(
        input_artifact_id=input_artifact.id,
        prompt=payload.prompt.strip(),
        workflow=payload.workflow,
        preset=payload.preset,
        seed=seed,
        width=width,
        height=height,
        frames=frames,
        fps=payload.fps,
        cfg_scale=cfg_scale,
        parameters={
            "input_source": "library_reference" if payload.input_reference_id else "upload",
            "workflow": payload.workflow,
            "preset": payload.preset,
            "source_image_sha256": input_artifact.sha256,
        },
    )
    session.add(generation)
    session.flush()
    job_payload: dict[str, object] = {
        "quick_generation_id": str(generation.id),
        "provenance": "quick_snapshot_v1",
        "shot_key": f"quick-{generation.id}",
        "start_keyframe_artifact_id": str(input_artifact.id),
        "start_image_sha256": input_artifact.sha256,
        "prompt": generation.prompt,
        "seed": seed,
        "frames": frames,
        "fps": float(payload.fps),
        "width": width,
        "height": height,
        "cfg_scale": cfg_scale,
        "preset": payload.preset,
        "workflow": payload.workflow,
        "render_profile": payload.render_profile,
        "queued_at": datetime.now().astimezone().isoformat(),
    }
    job = Job(
        kind="quick_generate",
        quick_generation_id=generation.id,
        status="pending",
        idempotency_key=(
            f"quick:{idempotency_key.strip()}" if idempotency_key and idempotency_key.strip() else None
        ),
        payload=job_payload,
    )
    session.add(job)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="quick generation conflict") from error
    session.refresh(generation)
    session.refresh(job)
    return _quick_out(generation, job, None, None)


def _quick_rows(
    session: Session, generations: list[QuickGeneration]
) -> list[QuickGenerationOut]:
    if not generations:
        return []
    ids = [generation.id for generation in generations]
    jobs = {
        job.quick_generation_id: job
        for job in session.scalars(
            select(Job).where(Job.quick_generation_id.in_(ids))
        )
    }
    job_ids = [job.id for job in jobs.values()]
    attempts = {}
    if job_ids:
        for attempt in session.scalars(
            select(RenderAttempt)
            .where(RenderAttempt.job_id.in_(job_ids))
            .order_by(RenderAttempt.created_at.desc(), RenderAttempt.id.desc())
        ):
            attempts.setdefault(attempt.job_id, attempt)
    attempt_ids = [attempt.id for attempt in attempts.values()]
    artifacts = {}
    if attempt_ids:
        for artifact in session.scalars(
            select(Artifact)
            .where(Artifact.attempt_id.in_(attempt_ids))
            .order_by(Artifact.created_at.desc(), Artifact.id.desc())
        ):
            artifacts.setdefault(artifact.attempt_id, artifact)
    result: list[QuickGenerationOut] = []
    for generation in generations:
        job = jobs.get(generation.id)
        attempt = attempts.get(job.id) if job is not None else None
        artifact = artifacts.get(attempt.id) if attempt is not None else None
        result.append(_quick_out(generation, job, attempt, artifact))
    return result


@router.get("", response_model=list[QuickGenerationOut])
def list_quick_generations(
    limit: int = Query(default=30, ge=1, le=100),
    session: Session = Depends(get_session),
) -> list[QuickGenerationOut]:
    generations = list(
        session.scalars(
            select(QuickGeneration)
            .order_by(QuickGeneration.created_at.desc(), QuickGeneration.id.desc())
            .limit(limit)
        )
    )
    return _quick_rows(session, generations)


@router.get("/{generation_id}", response_model=QuickGenerationOut)
def get_quick_generation(
    generation_id: uuid.UUID, session: Session = Depends(get_session)
) -> QuickGenerationOut:
    generation = session.get(QuickGeneration, generation_id)
    if generation is None:
        raise HTTPException(status_code=404, detail="quick generation not found")
    return _quick_rows(session, [generation])[0]
