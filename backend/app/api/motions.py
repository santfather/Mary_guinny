"""Библиотека движений и сверка поз (DECISIONS §4.39). Миграций нет, очередь не трогается."""

from __future__ import annotations

import json
import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import blockout, motion_library, pose_check
from app.api.blockouts import _require_idle_gpu
from app.api.deps import get_session, get_settings, get_store
from app.api.shots import _require_attempt_artifact, current_motion_revision, require_shot
from app.config import Settings
from app.models import Artifact, RenderAttempt, Shot
from app.storage import BlobStore

router = APIRouter(prefix="/api", tags=["motions"])


class MotionSourceOut(BaseModel):
    id: str
    title: str
    url: str
    license: str
    attribution: str | None
    species: list[str]
    installed: bool
    reference_only: bool
    note: str | None


class MotionClipOut(BaseModel):
    id: str
    title: str
    action: str
    source: str
    species: str
    group: motion_library.Group
    size: float | None


class MotionLibraryOut(BaseModel):
    sources: list[MotionSourceOut]
    clips: list[MotionClipOut]


class MotionMatchOut(BaseModel):
    species: str
    group: motion_library.Group
    title: str
    actions: list[str]
    status: Literal["found", "no_action", "no_clip", "not_installed", "no_source"]
    message: str
    clips: list[MotionClipOut]
    sources: list[MotionSourceOut]


class PoseFigureOut(BaseModel):
    name: str
    status: Literal["close", "differs", "not_seen"]
    seen_share: float
    close_share: float
    mean_error: float | None
    worst_frames: list[int]


class PoseCheckOut(BaseModel):
    status: Literal["close", "differs", "not_seen", "no_reference", "unsupported"]
    message: str
    detected_share: float | None = None
    figures: list[PoseFigureOut] = []


_MESSAGES = {
    "close": "Движение совпадает с черновиком.",
    "differs": "Движение разошлось с черновиком: посмотри отмеченные кадры.",
    "not_seen": "Детектор почти не видит фигуру: сверь глазами.",
}


@router.get("/motion-library", response_model=MotionLibraryOut)
def get_library(settings: Settings = Depends(get_settings)) -> dict[str, Any]:
    return motion_library.library(settings.motion_library_root)


def _prompt(session: Session, shot: Shot) -> str:
    revision = current_motion_revision(session, shot)
    return revision.prompt if revision is not None else ""


@router.get("/shots/{shot_id}/motion-match", response_model=list[MotionMatchOut])
def match_shot(
    shot_id: uuid.UUID,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
) -> list[dict[str, Any]]:
    """Кто в кадре по промту движения шота и какое готовое движение ему подходит."""

    shot = require_shot(session, shot_id)
    return motion_library.match(_prompt(session, shot), settings.motion_library_root)


def _blockout_joints(
    session: Session, store: BlobStore, shot: Shot, attempt: RenderAttempt
) -> dict[str, Any] | None:
    raw = (attempt.parameters or {}).get("blockout_attempt_id")
    source = session.get(RenderAttempt, uuid.UUID(str(raw))) if raw else None
    if source is None or source.shot_id != shot.id or source.workflow_version != blockout.WORKFLOW_VERSION:
        return None
    key = (source.parameters or {}).get("joints_artifact_id")
    artifact = session.get(Artifact, uuid.UUID(str(key))) if key else None
    if artifact is None or not store.exists(artifact.storage_key):
        return None
    return json.loads(store.read_bytes(artifact.storage_key))


@router.post("/shots/{shot_id}/attempts/{attempt_id}/pose-check", response_model=PoseCheckOut)
def check_pose(
    shot_id: uuid.UUID,
    attempt_id: uuid.UUID,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    store: BlobStore = Depends(get_store),
) -> PoseCheckOut:
    """Сверяет готовое видео с суставами черновика. Только подсказка: статус дубля не меняется."""

    shot = require_shot(session, shot_id)
    attempt = session.get(RenderAttempt, attempt_id)
    if attempt is None or attempt.shot_id != shot.id:
        raise HTTPException(status_code=404, detail="attempt not found")
    if attempt.kind != "video" or attempt.status != "completed":
        raise HTTPException(status_code=409, detail="сверка нужна готовому видео")
    video = _require_attempt_artifact(session, attempt)
    if not store.exists(video.storage_key):
        raise HTTPException(status_code=409, detail="файл видео пропал из хранилища")

    joints = _blockout_joints(session, store, shot, attempt)
    species = {item.species for item in motion_library.detect(_prompt(session, shot))}
    # С черновиком сверяем тех, кто в нём есть, без него — смотрим, виден ли герой промта.
    if joints is not None:
        kinds = pose_check.kinds(joints)
    elif not species or "human" in species:
        kinds = ["human"]
    elif species & {"cat", "dog", "wolf"}:
        kinds = ["animal"]
    else:
        return PoseCheckOut(
            status="unsupported",
            message="Apple Vision знает людей, кошек и собак. Этого героя сверь глазами.",
        )
    _require_idle_gpu(session)
    try:
        helper = pose_check.ensure_helper(settings.pose_helper)
        detected = {
            kind: pose_check.detect(helper, store.resolve(video.storage_key), kind, timeout_s=settings.pose_timeout_s)
            for kind in kinds
        }
    except pose_check.PoseError as error:
        raise HTTPException(
            status_code=500, detail={"error": "pose_check_failed", "message": str(error)}
        ) from error
    share = min(pose_check.coverage(found) for found in detected.values())
    result = pose_check.compare_all(joints, detected) if joints is not None else {"status": "no_reference", "figures": []}
    if result["status"] == "no_reference":
        return PoseCheckOut(
            status="no_reference",
            message=f"Сверять не с чем: нет суставов черновика. Героя видно в {share:.0%} кадров.",
            detected_share=share,
        )
    return PoseCheckOut(
        status=result["status"], message=_MESSAGES[result["status"]],
        detected_share=share, figures=result["figures"],
    )
