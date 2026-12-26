"""Черновик шота в Blender (DECISIONS §4.37).

Поток: JSON-сцена → Blender (серый клип, глубина, .blend) → первый серый кадр
становится draft-референсом для «Кадра по референсам» → рендер видео с
`blockout_attempt_id` ведёт движение по глубине черновика.

Черновик — завершённая попытка `postprocess` (S12: у неё есть job), поэтому в
экспорт и в утверждённые дубли он попасть не может. Миграций нет.
"""

from __future__ import annotations

import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import blockout
from app.api.deps import get_session, get_settings, get_store
from app.api.shots import require_shot, shot_project_id
from app.api.worker import GPU_JOB_KINDS
from app.config import Settings
from app.models import Artifact, Job, ReferenceAsset, RenderAttempt, Shot
from app.storage import BlobStore

router = APIRouter(prefix="/api", tags=["blockouts"])

BLOCKOUT_JOB_KIND = "blockout"
BLOCKOUT_FRAME_ROLE = "blockout_frame"
RUNNING_JOB_STATUSES = ("leased", "running", "cancel_requested")
_ERROR_STATUS = {"blockout_busy": 409, "blockout_timeout": 504, "motion_unavailable": 409}


class BlockoutOut(BaseModel):
    attempt_id: uuid.UUID
    created_at: datetime
    scene: dict[str, Any] | None
    edited_in_blender: bool
    width: int
    height: int
    frames: int
    fps: int
    gray_content_url: str
    depth_content_url: str
    frame_reference_id: uuid.UUID


class BlockoutListOut(BaseModel):
    blender_available: bool
    items: list[BlockoutOut]


def _content_url(artifact_id: object) -> str:
    return f"/api/artifacts/{artifact_id}/content"


def _out(attempt: RenderAttempt) -> BlockoutOut:
    data = attempt.parameters or {}
    return BlockoutOut(
        attempt_id=attempt.id,
        created_at=attempt.created_at,
        scene=data.get("scene"),
        edited_in_blender=bool(data.get("edited_in_blender")),
        width=data["width"],
        height=data["height"],
        frames=data["frames"],
        fps=data["fps"],
        gray_content_url=_content_url(data["gray_artifact_id"]),
        depth_content_url=_content_url(data["depth_artifact_id"]),
        frame_reference_id=data["frame_reference_id"],
    )


def _require_blender(settings: Settings) -> Path:
    blender = blockout.find_blender(settings.blender_binary)
    if blender is None:
        raise HTTPException(
            status_code=409,
            detail={"error": "blender_not_found", "message": "Blender не установлен: brew install --cask blender"},
        )
    return blender


def _require_blockout(session: Session, shot: Shot, attempt_id: uuid.UUID) -> RenderAttempt:
    attempt = session.get(RenderAttempt, attempt_id)
    if (
        attempt is None
        or attempt.shot_id != shot.id
        or attempt.workflow_version != blockout.WORKFLOW_VERSION
    ):
        raise HTTPException(status_code=404, detail="blockout not found")
    return attempt


def _require_idle_gpu(session: Session) -> None:
    active = session.scalar(
        select(Job.id).where(Job.kind.in_(GPU_JOB_KINDS), Job.status.in_(RUNNING_JOB_STATUSES)).limit(1)
    )
    if active is not None:
        raise HTTPException(
            status_code=409,
            detail={"error": "gpu_busy", "message": "идёт рендер, черновик запусти после него"},
        )


def _shot_timing(shot: Shot) -> tuple[int, int]:
    frames = shot.target_duration_frames or 73
    fps = float(shot.timeline_fps) if shot.timeline_fps is not None else 24.0
    if fps != int(fps) or not 1 <= fps <= 60:
        raise HTTPException(status_code=409, detail="для черновика нужен целый FPS шота от 1 до 60")
    if not 1 <= frames <= blockout.MAX_FRAMES:
        raise HTTPException(
            status_code=409, detail=f"черновик рассчитан максимум на {blockout.MAX_FRAMES} кадров"
        )
    return frames, int(fps)


def _frame_reference(
    session: Session, store: BlobStore, project_id: uuid.UUID, shot: Shot, frame: Path,
    width: int, height: int,
) -> ReferenceAsset:
    blob = store.put_file(frame, suffix=".png")
    existing = session.scalar(
        select(ReferenceAsset).where(
            ReferenceAsset.project_id == project_id, ReferenceAsset.sha256 == blob.sha256
        )
    )
    if existing is not None:
        return existing
    asset = ReferenceAsset(
        project_id=project_id,
        kind="uploaded",
        status="draft",
        role=BLOCKOUT_FRAME_ROLE,
        storage_key=blob.storage_key,
        sha256=blob.sha256,
        width=width,
        height=height,
        mime_type="image/png",
        metadata_json={"source": "blender_blockout", "shot_id": str(shot.id), "has_alpha": False},
    )
    session.add(asset)
    session.flush()
    return asset


def _render(
    session: Session,
    store: BlobStore,
    settings: Settings,
    shot: Shot,
    *,
    width: int,
    height: int,
    scene: blockout.BlockoutScene | None = None,
    blend: Path | None = None,
    parent: RenderAttempt | None = None,
) -> BlockoutOut:
    blender = _require_blender(settings)
    _require_idle_gpu(session)
    frames, fps = _shot_timing(shot)
    project_id = shot_project_id(session, shot)
    try:
        with blockout.exclusive(), blockout.workspace() as workdir:
            result = blockout.render(
                blender, workdir, width=width, height=height, frames=frames, fps=fps,
                scene=scene, blend=blend, timeout_s=settings.blender_timeout_s,
                motion_root=settings.motion_library_root,
            )
            blobs = {
                "gray": store.put_file(result.gray, suffix=".mp4"),
                "depth": store.put_file(result.depth, suffix=".mp4"),
                "blend": store.put_file(result.blend, suffix=".blend"),
            }
            if result.joints is not None:
                blobs["joints"] = store.put_file(result.joints, suffix=".json")
            reference = _frame_reference(
                session, store, project_id, shot, result.first_frame, width, height
            )
    except blockout.BlockoutError as error:
        raise HTTPException(
            status_code=_ERROR_STATUS.get(error.code, 500),
            detail={"error": error.code, "message": str(error)},
        ) from error

    job = Job(
        kind=BLOCKOUT_JOB_KIND, shot_id=shot.id, status="completed",
        payload={"source": "blender"}, attempts=0, max_attempts=1,
    )
    session.add(job)
    session.flush()
    attempt = RenderAttempt(
        shot_id=shot.id, job_id=job.id, kind="postprocess", status="completed",
        workflow_version=blockout.WORKFLOW_VERSION,
    )
    session.add(attempt)
    session.flush()

    def artifact(name: str, mime_type: str, *, linked: bool) -> Artifact:
        # К попытке привязан только серый клип: у неё в интерфейсе один файл.
        item = Artifact(
            attempt_id=attempt.id if linked else None,
            source="attempt" if linked else "upload",
            kind=f"blockout_{name}",
            storage_key=blobs[name].storage_key,
            sha256=blobs[name].sha256,
            bytes=blobs[name].size,
            mime_type=mime_type,
            metadata_json={"shot_id": str(shot.id), "blockout_attempt_id": str(attempt.id)},
        )
        session.add(item)
        session.flush()
        return item

    gray = artifact("gray", "video/mp4", linked=True)
    depth = artifact("depth", "video/mp4", linked=False)
    saved = artifact("blend", "application/x-blender", linked=False)
    joints = artifact("joints", "application/json", linked=False) if "joints" in blobs else None
    attempt.parameters = {
        "scene": scene.model_dump(mode="json") if scene is not None else None,
        "edited_in_blender": blend is not None,
        "parent_attempt_id": str(parent.id) if parent is not None else None,
        "width": width, "height": height, "frames": frames, "fps": fps,
        "gray_artifact_id": str(gray.id),
        "depth_artifact_id": str(depth.id),
        "blend_artifact_id": str(saved.id),
        "joints_artifact_id": str(joints.id) if joints is not None else None,
        "frame_reference_id": str(reference.id),
        **result.info,
    }
    session.commit()
    session.refresh(attempt)
    return _out(attempt)


@router.get("/shots/{shot_id}/blockouts", response_model=BlockoutListOut)
def list_blockouts(
    shot_id: uuid.UUID,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> BlockoutListOut:
    shot = require_shot(session, shot_id)
    attempts = session.scalars(
        select(RenderAttempt)
        .where(
            RenderAttempt.shot_id == shot.id,
            RenderAttempt.workflow_version == blockout.WORKFLOW_VERSION,
        )
        .order_by(RenderAttempt.created_at.desc())
    )
    return BlockoutListOut(
        blender_available=blockout.find_blender(settings.blender_binary) is not None,
        items=[_out(attempt) for attempt in attempts],
    )


@router.post(
    "/shots/{shot_id}/blockouts", response_model=BlockoutOut, status_code=status.HTTP_201_CREATED
)
def create_blockout(
    shot_id: uuid.UUID,
    scene: blockout.BlockoutScene,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    store: BlobStore = Depends(get_store),
) -> BlockoutOut:
    """Собирает сцену и синхронно рендерит черновик (обычно меньше минуты)."""

    shot = require_shot(session, shot_id)
    return _render(
        session, store, settings, shot, width=scene.width, height=scene.height, scene=scene
    )


def _working_copy(settings: Settings, attempt: RenderAttempt) -> Path:
    return settings.blockout_edit_dir / f"{attempt.id}.blend"


@router.post("/shots/{shot_id}/blockouts/{attempt_id}/open", status_code=status.HTTP_204_NO_CONTENT)
def open_in_blender(
    shot_id: uuid.UUID,
    attempt_id: uuid.UUID,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    store: BlobStore = Depends(get_store),
) -> None:
    """Открывает рабочую копию сцены в Blender; артефакт в storage не меняется."""

    attempt = _require_blockout(session, require_shot(session, shot_id), attempt_id)
    blender = _require_blender(settings)
    target = _working_copy(settings, attempt)
    if not target.exists():
        artifact = session.get(Artifact, uuid.UUID(attempt.parameters["blend_artifact_id"]))
        if artifact is None or not store.exists(artifact.storage_key):
            raise HTTPException(status_code=409, detail="файл сцены пропал из хранилища")
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(store.resolve(artifact.storage_key), target)
    blockout.open_window(blender, target)


@router.post(
    "/shots/{shot_id}/blockouts/{attempt_id}/rerender",
    response_model=BlockoutOut,
    status_code=status.HTTP_201_CREATED,
)
def rerender_edited(
    shot_id: uuid.UUID,
    attempt_id: uuid.UUID,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    store: BlobStore = Depends(get_store),
) -> BlockoutOut:
    """Новый черновик из сцены, которую человек сохранил в Blender."""

    shot = require_shot(session, shot_id)
    attempt = _require_blockout(session, shot, attempt_id)
    edited = _working_copy(settings, attempt)
    if not edited.is_file():
        raise HTTPException(
            status_code=409,
            detail={"error": "blockout_not_opened", "message": "сначала открой сцену в Blender и сохрани её"},
        )
    data = attempt.parameters
    return _render(
        session, store, settings, shot,
        width=data["width"], height=data["height"], blend=edited, parent=attempt,
    )
