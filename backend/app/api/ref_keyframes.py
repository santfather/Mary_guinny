"""Кадр по нескольким референсам (DECISIONS §4.35).

Поток: выбрать 1–5 изображений-референсов проекта и описать сцену → job
`ref_keyframe` → воркер собирает кадр FLUX.2 klein (mflux) → keyframe-попытка →
штатный `promote-keyframe` → обычный I2V-рендер LTX.

Инварианты:
- референсы передаются воркеру только по id и sha256 из payload, через
  `/api/worker/jobs/{id}/references/...` (как входы §4.34);
- произвольные пути и workflow от клиента не принимаются;
- стартовый кадр шота здесь не меняется (S9): его пишет только `promote-keyframe`;
- на шот — не больше одной активной `ref_keyframe` job.

§4.38: `role="end"` собирает конечный кадр шота из его стартового кадра (image 1) и
необязательных референсов (image 2…). Такой кадр не становится стартовым, а идёт в
рендер вторым якорем (`end_keyframe_attempt_id`). Число шагов по умолчанию выбирает
воркер под свою модель FLUX.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session, get_store
from app.api.shots import require_shot, shot_project_id
from app.models import ACTIVE_JOB_STATUSES, Artifact, Job, ReferenceAsset
from app.storage import BlobStore, sha256_file

router = APIRouter(prefix="/api", tags=["ref-keyframes"])

REF_KEYFRAME_KIND = "ref_keyframe"
MAX_REFERENCES = 5
# Статусы референсов, которые можно подать в FLUX. `draft` разрешён: кадр всё
# равно утверждает человек (promote-keyframe), а импорт всегда даёт draft (D5).
USABLE_REFERENCE_STATUSES = ("draft", "approved")
# Кадр FLUX рисуется крупнее видео: LTX потом сам уменьшает его до размера шота.
IMAGE_SCALE = 1.5


class RefKeyframeRequest(BaseModel):
    # Для конечного кадра (role="end") image 1 — стартовый кадр шота, поэтому
    # референсов может не быть и их не больше четырёх.
    reference_asset_ids: list[uuid.UUID] = Field(default_factory=list, max_length=MAX_REFERENCES)
    prompt: str = Field(min_length=1, max_length=4000)
    # Размер будущего видео; кадр FLUX — тех же пропорций, в 1,5 раза больше.
    video_width: int = Field(default=640, ge=256, le=1280)
    video_height: int = Field(default=384, ge=256, le=1280)
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    # None — число шагов под модель воркера (FLUX.2 klein — 4, FLUX 3 Klein — 16).
    steps: int | None = Field(default=None, ge=1, le=24)
    role: Literal["start", "end"] = "start"

    @model_validator(mode="after")
    def _references_for_role(self) -> "RefKeyframeRequest":
        if self.role == "start" and not self.reference_asset_ids:
            raise ValueError("start keyframe needs at least one reference")
        if self.role == "end" and len(self.reference_asset_ids) > MAX_REFERENCES - 1:
            raise ValueError("end keyframe takes at most 4 references besides the start frame")
        return self

    @field_validator("reference_asset_ids")
    @classmethod
    def _unique(cls, value: list[uuid.UUID]) -> list[uuid.UUID]:
        if len(set(value)) != len(value):
            raise ValueError("reference_asset_ids must be unique")
        return value

    @field_validator("video_width", "video_height")
    @classmethod
    def _multiple_of_32(cls, value: int) -> int:
        if value % 32 != 0:
            raise ValueError("video size must be a multiple of 32")
        return value

    @field_validator("prompt")
    @classmethod
    def _not_blank(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("prompt must not be blank")
        return value.strip()


class RefKeyframeQueuedOut(BaseModel):
    job_id: uuid.UUID
    status: str
    shot_id: uuid.UUID
    reference_asset_ids: list[uuid.UUID]
    image_width: int
    image_height: int
    video_width: int
    video_height: int
    seed: int


def _image_size(video_width: int, video_height: int) -> tuple[int, int]:
    """Размер кадра FLUX: те же пропорции, ×1,5, кратно 16."""

    def scaled(value: int) -> int:
        return max(16, int(round(value * IMAGE_SCALE / 16)) * 16)

    return scaled(video_width), scaled(video_height)


def _usable_reference(
    session: Session, store: BlobStore, project_id: uuid.UUID, asset_id: uuid.UUID
) -> ReferenceAsset:
    asset = session.get(ReferenceAsset, asset_id)
    if asset is None or asset.project_id != project_id:
        raise HTTPException(
            status_code=404,
            detail={"error": "reference_not_found", "reference_asset_id": str(asset_id)},
        )
    if asset.mime_type is None or not asset.mime_type.startswith("image/"):
        raise HTTPException(
            status_code=409,
            detail={"error": "reference_not_image", "reference_asset_id": str(asset_id)},
        )
    if asset.status not in USABLE_REFERENCE_STATUSES:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "reference_not_usable",
                "reference_asset_id": str(asset_id),
                "status": asset.status,
            },
        )
    if not store.exists(asset.storage_key):
        raise HTTPException(
            status_code=409,
            detail={"error": "reference_file_missing", "reference_asset_id": str(asset_id)},
        )
    if sha256_file(store.resolve(asset.storage_key)) != asset.sha256:
        raise HTTPException(
            status_code=409,
            detail={"error": "reference_sha256_mismatch", "reference_asset_id": str(asset_id)},
        )
    return asset


@router.post(
    "/shots/{shot_id}/ref-keyframe",
    response_model=RefKeyframeQueuedOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def queue_ref_keyframe(
    shot_id: uuid.UUID,
    body: RefKeyframeRequest,
    session: Session = Depends(get_session),
    store: BlobStore = Depends(get_store),
) -> RefKeyframeQueuedOut:
    shot = require_shot(session, shot_id)
    project_id = shot_project_id(session, shot)
    assets = [
        _usable_reference(session, store, project_id, asset_id)
        for asset_id in body.reference_asset_ids
    ]

    active = session.scalar(
        select(Job).where(
            Job.shot_id == shot.id,
            Job.kind == REF_KEYFRAME_KIND,
            Job.status.in_(ACTIVE_JOB_STATUSES),
        )
    )
    if active is not None:
        raise HTTPException(
            status_code=409,
            detail={"error": "ref_keyframe_already_active", "job_id": str(active.id)},
        )

    start: Artifact | None = None
    if body.role == "end":
        start = (
            session.get(Artifact, shot.start_keyframe_artifact_id)
            if shot.start_keyframe_artifact_id is not None
            else None
        )
        if start is None:
            raise HTTPException(
                status_code=409,
                detail={"error": "missing_start_frame", "message": "у шота нет стартового кадра"},
            )

    seed = body.seed if body.seed is not None else secrets.randbelow(2**31)
    image_width, image_height = _image_size(body.video_width, body.video_height)
    payload: dict[str, object] = {
        "shot_id": str(shot.id),
        "prompt": body.prompt,
        "references": [
            {"reference_asset_id": str(asset.id), "sha256": asset.sha256}
            for asset in assets
        ],
        "image_width": image_width,
        "image_height": image_height,
        "video_width": body.video_width,
        "video_height": body.video_height,
        "seed": seed,
        "queued_at": datetime.now(timezone.utc).isoformat(),
        "provenance": "ref_keyframe_v1",
    }
    if body.steps is not None:
        payload["steps"] = body.steps
    if start is not None:
        # Стартовый кадр уходит воркеру как вход job (§4.34): image 1 для FLUX.
        payload["keyframe_role"] = "end"
        payload["start_keyframe_artifact_id"] = str(start.id)
        payload["start_image_sha256"] = start.sha256
    job = Job(kind=REF_KEYFRAME_KIND, shot_id=shot.id, status="pending", payload=payload)
    session.add(job)
    session.commit()
    session.refresh(job)
    return RefKeyframeQueuedOut(
        job_id=job.id,
        status=job.status,
        shot_id=shot.id,
        reference_asset_ids=[asset.id for asset in assets],
        image_width=image_width,
        image_height=image_height,
        video_width=body.video_width,
        video_height=body.video_height,
        seed=seed,
    )
