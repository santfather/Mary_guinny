"""Video Continuation MVP: исходное видео шота, кадр-референс и метрики стыка
(WP-VIDEO-CONTINUATION-02, DECISIONS §4.23).

Поток: загрузить MP4 к шоту → извлечь кадр (последний/первый/по времени) →
утвердить кадр → `keyframe` → `promote-keyframe` → обычный I2V-рендер.

Инварианты:
- исходный ролик — иммутабельный blob (`artifacts.source='upload'`), не меняется;
- извлечённый кадр — `reference_assets(kind='uploaded', role='continuation_frame')`,
  привязан к шоту через `shot_references(purpose='other')`;
- approved-записи и стартовые кадры не перезаписываются;
- произвольные пути от клиента не принимаются: только id артефакта.
"""

from __future__ import annotations

import hashlib
import tempfile
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.artifacts import read_body_with_limit
from app.api.deps import get_session, get_settings, get_store
from app.api.shots import completed_video_shas, require_shot, shot_project_id
from app.config import Settings
from app.continuation import (
    CONTINUATION_FRAME_ROLE,
    CONTINUATION_PURPOSE,
    CONTINUATION_SOURCE_KIND,
    ContinuationError,
    VideoDetails,
    compare_images,
    extract_frame,
    is_video_mime,
    normalize_video_mime,
    probe_video,
    sample_frames,
)
from app.image_probe import ImageProbeError, probe_image_bytes
from app.models import Artifact, ReferenceAsset, RenderAttempt, Shot, ShotReference
from app.storage import BlobStore, StorageError, sha256_file
from app.video_probe import VideoProbeError, probe_mp4

router = APIRouter(prefix="/api", tags=["continuation"])

MIN_VIDEO_DURATION_S = 0.5
MAX_ORIGINAL_NAME = 200
# Допуск «резкого скачка»: превышение — только повод посмотреть глазами.
JUMP_RATIO_WARN = 2.0
LUMA_DELTA_WARN = 0.10


class ContinuationSourceOut(BaseModel):
    artifact_id: uuid.UUID
    project_id: uuid.UUID
    shot_id: uuid.UUID
    # WPC-03: шот, чьё готовое видео стало исходником (None — исторические
    # загрузки WP-VIDEO-CONTINUATION-02A, origin совпадает с shot_id).
    origin_shot_id: uuid.UUID | None = None
    sha256: str
    mime_type: str
    bytes: int
    duration_s: float
    width: int
    height: int
    fps: float | None
    codec: str | None
    format_name: str | None
    has_audio: bool
    frame_count: int | None
    extend_compatible: bool
    warnings: list[str]
    original_name: str | None
    content_url: str
    created_at: datetime


class ContinuationFrameOut(BaseModel):
    reference_asset_id: uuid.UUID
    shot_id: uuid.UUID
    status: str
    role: str
    position: str | None
    time_s: float | None
    source_artifact_id: str | None
    source_sha256: str | None
    sha256: str
    width: int | None
    height: int | None
    mime_type: str | None
    content_url: str
    approved_at: datetime | None
    created_at: datetime


class ContinuationInventory(BaseModel):
    sources: list[ContinuationSourceOut]
    frames: list[ContinuationFrameOut]


class FrameExtractRequest(BaseModel):
    position: Literal["first", "last", "time_s"] = "last"
    time_s: float | None = None


class SeamMetrics(BaseModel):
    ssim: float
    mean_abs_diff: float
    luma_delta_ratio: float
    changed_ratio: float


class BaselineMetrics(BaseModel):
    samples: int
    ssim_mean: float
    ssim_min: float
    mean_abs_diff_mean: float


class ContinuityOut(BaseModel):
    status: str
    diagnostic: bool = True
    source_artifact_id: uuid.UUID | None
    attempt_id: uuid.UUID | None
    seam: SeamMetrics | None
    baseline: BaselineMetrics | None
    jump_ratio: float | None
    notes: list[str]


def _content_url(artifact_id: uuid.UUID) -> str:
    return f"/api/artifacts/{artifact_id}/content"


def _original_name(request: Request) -> str | None:
    raw = request.headers.get("x-original-name")
    if raw is None:
        return None
    name = raw.strip().replace("\\", "/").rsplit("/", 1)[-1]
    return name[:MAX_ORIGINAL_NAME] or None


def _source_warnings(details: VideoDetails) -> list[str]:
    warnings: list[str] = []
    if not details.extend_compatible:
        warnings.append("extend_not_supported")
    if details.fps is None:
        warnings.append("fps_unknown")
    return warnings


def _source_out(artifact: Artifact) -> ContinuationSourceOut:
    metadata = artifact.metadata_json or {}
    probe = metadata.get("probe") if isinstance(metadata.get("probe"), dict) else {}
    raw_origin = metadata.get("origin_shot_id")
    origin_shot_id: uuid.UUID | None = None
    if isinstance(raw_origin, str) and raw_origin:
        try:
            origin_shot_id = uuid.UUID(raw_origin)
        except ValueError:
            origin_shot_id = None
    return ContinuationSourceOut(
        artifact_id=artifact.id,
        project_id=uuid.UUID(str(metadata.get("project_id"))),
        shot_id=uuid.UUID(str(metadata.get("shot_id"))),
        origin_shot_id=origin_shot_id,
        sha256=artifact.sha256,
        mime_type=artifact.mime_type,
        bytes=artifact.bytes,
        duration_s=float(probe.get("duration_s") or 0.0),
        width=int(probe.get("width") or 0),
        height=int(probe.get("height") or 0),
        fps=probe.get("fps"),
        codec=probe.get("codec"),
        format_name=probe.get("format_name"),
        has_audio=bool(probe.get("has_audio")),
        frame_count=probe.get("frame_count"),
        extend_compatible=bool(probe.get("extend_compatible")),
        warnings=list(metadata.get("warnings") or []),
        original_name=metadata.get("original_name"),
        content_url=_content_url(artifact.id),
        created_at=artifact.created_at,
    )


def _frame_out(asset: ReferenceAsset, shot_id: uuid.UUID) -> ContinuationFrameOut:
    metadata = asset.metadata_json or {}
    return ContinuationFrameOut(
        reference_asset_id=asset.id,
        shot_id=shot_id,
        status=asset.status,
        role=asset.role or "",
        position=metadata.get("position"),
        time_s=metadata.get("time_s"),
        source_artifact_id=metadata.get("source_artifact_id"),
        source_sha256=metadata.get("source_sha256"),
        sha256=asset.sha256,
        width=asset.width,
        height=asset.height,
        mime_type=asset.mime_type,
        content_url=f"/api/reference-assets/{asset.id}/content",
        approved_at=asset.approved_at,
        created_at=asset.created_at,
    )


def _ensure_link(
    session: Session, project_id: uuid.UUID, shot_id: uuid.UUID, asset_id: uuid.UUID
) -> ShotReference:
    link = session.scalar(
        select(ShotReference).where(
            ShotReference.shot_id == shot_id,
            ShotReference.reference_asset_id == asset_id,
            ShotReference.purpose == CONTINUATION_PURPOSE,
        )
    )
    if link is not None:
        return link
    link = ShotReference(
        project_id=project_id,
        shot_id=shot_id,
        reference_asset_id=asset_id,
        purpose=CONTINUATION_PURPOSE,
    )
    session.add(link)
    session.flush()
    return link


@router.post(
    "/shots/{shot_id}/continuation-source",
    response_model=ContinuationSourceOut,
    status_code=status.HTTP_201_CREATED,
)
async def upload_continuation_source(
    shot_id: uuid.UUID,
    request: Request,
    response: Response,
    origin_shot_id: uuid.UUID | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    store: BlobStore = Depends(get_store),
) -> ContinuationSourceOut:
    """Импорт MP4 как исходника продолжения; оригинал сохраняется без изменений.

    `origin_shot_id` (WPC-03) — шот, чьё готовое видео продолжается: сервер
    принимает его только если sha256 загруженного файла совпадает с видео
    завершённой попытки этого шота. Без параметра origin = сам шот (02A).
    """

    shot = require_shot(session, shot_id)
    project_id = shot_project_id(session, shot)

    mime_type = normalize_video_mime(request.headers.get("content-type"))
    if not is_video_mime(mime_type):
        raise HTTPException(
            status_code=422,
            detail={
                "error": "unsupported_video_type",
                "message": f"поддерживается только video/mp4, получено: {mime_type or 'unknown'}",
            },
        )

    body = await read_body_with_limit(request, settings.continuation_video_max_bytes)
    if not body:
        raise HTTPException(status_code=422, detail={"error": "empty_body"})
    digest = hashlib.sha256(body).hexdigest()
    declared = (request.headers.get("x-content-sha256") or "").strip().lower()
    if declared and declared != digest:
        raise HTTPException(
            status_code=422,
            detail={"error": "sha256_mismatch", "expected": declared, "actual": digest},
        )

    try:
        probe_mp4(body)
    except VideoProbeError as error:
        raise HTTPException(
            status_code=422,
            detail={"error": "invalid_mp4", "message": str(error)},
        ) from error

    with tempfile.TemporaryDirectory(prefix="mary-continuation-") as workdir:
        source = Path(workdir) / "source.mp4"
        source.write_bytes(body)
        try:
            details = probe_video(source)
        except ContinuationError as error:
            raise HTTPException(
                status_code=422,
                detail={"error": error.code, "message": error.message},
            ) from error

    if details.duration_s < MIN_VIDEO_DURATION_S:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "video_too_short",
                "message": f"видео {details.duration_s:.2f} с, минимум {MIN_VIDEO_DURATION_S} с",
            },
        )
    if details.duration_s > settings.continuation_max_duration_s:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "video_too_long",
                "message": (
                    f"видео {details.duration_s:.1f} с, максимум "
                    f"{settings.continuation_max_duration_s:.0f} с"
                ),
            },
        )

    origin_id: uuid.UUID | None = None
    if origin_shot_id is not None and origin_shot_id != shot.id:
        origin = session.get(Shot, origin_shot_id)
        if origin is None or shot_project_id(session, origin) != project_id:
            raise HTTPException(status_code=404, detail="shot not found")
        if digest not in completed_video_shas(session, origin_shot_id):
            raise HTTPException(
                status_code=422,
                detail={
                    "error": "origin_shot_mismatch",
                    "message": (
                        "sha256 файла не совпадает ни с одним готовым видео "
                        "указанного origin-шота"
                    ),
                },
            )
        origin_id = origin_shot_id

    candidates = list(
        session.scalars(
            select(Artifact)
            .where(
                Artifact.sha256 == digest,
                Artifact.kind == CONTINUATION_SOURCE_KIND,
                Artifact.source == "upload",
            )
            .order_by(Artifact.created_at)
        )
    )
    requested_origin = str(origin_id) if origin_id is not None else None
    reuse: Artifact | None = None
    for candidate in candidates:
        metadata = candidate.metadata_json or {}
        if (
            metadata.get("project_id") == str(project_id)
            and metadata.get("shot_id") == str(shot.id)
        ):
            # Идемпотентность — только при том же провенансе origin.
            if (metadata.get("origin_shot_id") or None) == requested_origin:
                response.status_code = status.HTTP_200_OK
                return _source_out(candidate)
            continue
        if reuse is None:
            # Другой шот: blob уже в storage, новый артефакт только со своей
            # областью видимости — файл повторно не пишется.
            reuse = candidate

    if reuse is not None:
        storage_key, sha256, size = reuse.storage_key, reuse.sha256, reuse.bytes
    else:
        blob = store.put_bytes(body, suffix=".mp4")
        storage_key, sha256, size = blob.storage_key, blob.sha256, blob.size

    artifact = Artifact(
        source="upload",
        kind=CONTINUATION_SOURCE_KIND,
        storage_key=storage_key,
        sha256=sha256,
        bytes=size,
        mime_type="video/mp4",
        metadata_json={
            "project_id": str(project_id),
            "shot_id": str(shot.id),
            "role": CONTINUATION_SOURCE_KIND,
            "origin_shot_id": requested_origin,
            "original_name": _original_name(request),
            "probe": {
                "duration_s": details.duration_s,
                "width": details.width,
                "height": details.height,
                "fps": details.fps,
                "codec": details.codec,
                "format_name": details.format_name,
                "has_audio": details.has_audio,
                "frame_count": details.frame_count,
                "extend_compatible": details.extend_compatible,
            },
            "warnings": _source_warnings(details),
            "uploaded_at": datetime.now(timezone.utc).isoformat(),
        },
    )
    session.add(artifact)
    session.commit()
    session.refresh(artifact)
    return _source_out(artifact)


def _shot_sources(session: Session, project_id: uuid.UUID, shot_id: uuid.UUID) -> list[Artifact]:
    return list(
        session.scalars(
            select(Artifact)
            .where(
                Artifact.kind == CONTINUATION_SOURCE_KIND,
                Artifact.metadata_json["project_id"].astext == str(project_id),
                Artifact.metadata_json["shot_id"].astext == str(shot_id),
            )
            .order_by(Artifact.created_at.desc(), Artifact.id.desc())
        )
    )


def _shot_frames(
    session: Session, project_id: uuid.UUID, shot_id: uuid.UUID
) -> list[ReferenceAsset]:
    return list(
        session.scalars(
            select(ReferenceAsset)
            .where(
                ReferenceAsset.project_id == project_id,
                ReferenceAsset.role == CONTINUATION_FRAME_ROLE,
                ReferenceAsset.metadata_json["shot_id"].astext == str(shot_id),
            )
            .order_by(ReferenceAsset.created_at.desc(), ReferenceAsset.id.desc())
        )
    )


@router.get("/shots/{shot_id}/continuation", response_model=ContinuationInventory)
def list_continuation(
    shot_id: uuid.UUID, session: Session = Depends(get_session)
) -> ContinuationInventory:
    """Исходники и извлечённые кадры шота — связь «исходник ↔ продолжение»."""

    shot = require_shot(session, shot_id)
    project_id = shot_project_id(session, shot)
    return ContinuationInventory(
        sources=[_source_out(artifact) for artifact in _shot_sources(session, project_id, shot.id)],
        frames=[_frame_out(asset, shot.id) for asset in _shot_frames(session, project_id, shot.id)],
    )


def _artifact_scope(session: Session, artifact: Artifact) -> tuple[uuid.UUID, uuid.UUID]:
    """Проект и шот артефакта: из metadata либо через attempt → shot → scene."""

    metadata = artifact.metadata_json or {}
    raw_shot = metadata.get("shot_id")
    if isinstance(raw_shot, str) and raw_shot:
        try:
            candidate = uuid.UUID(raw_shot)
        except ValueError:
            candidate = None
        if candidate is not None:
            shot = session.get(Shot, candidate)
            if shot is None:
                raise HTTPException(status_code=404, detail="shot not found")
            project_id = shot_project_id(session, shot)
            raw_project = metadata.get("project_id")
            if isinstance(raw_project, str) and raw_project != str(project_id):
                raise HTTPException(
                    status_code=409, detail="artifact project link mismatch"
                )
            return project_id, shot.id
    if artifact.attempt_id is not None:
        attempt = session.get(RenderAttempt, artifact.attempt_id)
        if attempt is not None:
            shot = session.get(Shot, attempt.shot_id)
            if shot is not None:
                return shot_project_id(session, shot), shot.id
    raise HTTPException(
        status_code=409,
        detail={
            "error": "artifact_has_no_shot",
            "message": "артефакт не привязан ни к одному шоту",
        },
    )


def _find_existing_frame(
    session: Session,
    shot_id: uuid.UUID,
    source_artifact_id: uuid.UUID,
    position: str,
    time_s: float | None,
) -> ReferenceAsset | None:
    """Идемпотентность: тот же кадр того же источника не извлекается снова."""

    frames = session.scalars(
        select(ReferenceAsset)
        .where(
            ReferenceAsset.role == CONTINUATION_FRAME_ROLE,
            ReferenceAsset.metadata_json["shot_id"].astext == str(shot_id),
            ReferenceAsset.metadata_json["source_artifact_id"].astext
            == str(source_artifact_id),
        )
        .order_by(ReferenceAsset.created_at)
    )
    for frame in frames:
        metadata = frame.metadata_json or {}
        if metadata.get("position") != position:
            continue
        stored_time = metadata.get("time_s")
        if time_s is None and stored_time is None:
            return frame
        if (
            time_s is not None
            and stored_time is not None
            and abs(float(stored_time) - time_s) < 1e-6
        ):
            return frame
    return None


@router.post(
    "/artifacts/{artifact_id}/frames",
    response_model=ContinuationFrameOut,
    status_code=status.HTTP_201_CREATED,
)
def extract_artifact_frame(
    artifact_id: uuid.UUID,
    payload: FrameExtractRequest,
    response: Response,
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    store: BlobStore = Depends(get_store),
) -> ContinuationFrameOut:
    """PNG-кадр из видео-артефакта → `ReferenceAsset(role='continuation_frame')`."""

    artifact = session.get(Artifact, artifact_id)
    if artifact is None:
        raise HTTPException(status_code=404, detail="artifact not found")
    if artifact.mime_type != "video/mp4":
        raise HTTPException(status_code=409, detail="artifact is not an mp4 video")
    project_id, shot_id = _artifact_scope(session, artifact)

    try:
        source_path = store.resolve(artifact.storage_key)
    except StorageError as error:
        raise HTTPException(status_code=500, detail=f"invalid storage_key: {error}") from error
    if not source_path.is_file():
        raise HTTPException(status_code=409, detail="artifact content is missing")
    if sha256_file(source_path) != artifact.sha256:
        raise HTTPException(status_code=409, detail="artifact file sha256 mismatch")

    metadata = artifact.metadata_json or {}
    probe = metadata.get("probe") if isinstance(metadata.get("probe"), dict) else {}
    try:
        duration_s = float(probe["duration_s"]) if "duration_s" in probe else None
    except (TypeError, ValueError):
        duration_s = None
    frame_details: VideoDetails | None = None
    if duration_s is None:
        try:
            frame_details = probe_video(source_path)
        except ContinuationError as error:
            raise HTTPException(
                status_code=422,
                detail={"error": error.code, "message": error.message},
            ) from error
        duration_s = frame_details.duration_s

    time_s: float | None = None
    if payload.position == "time_s":
        if payload.time_s is None:
            raise HTTPException(
                status_code=422,
                detail={
                    "error": "invalid_frame_time",
                    "message": "для position='time_s' нужен time_s",
                },
            )
        if payload.time_s < 0 or payload.time_s >= duration_s:
            raise HTTPException(
                status_code=422,
                detail={
                    "error": "invalid_frame_time",
                    "message": f"time_s должен быть в диапазоне 0…{duration_s:.3f}",
                },
            )
        time_s = round(float(payload.time_s), 3)

    existing_frame = _find_existing_frame(
        session, shot_id, artifact.id, payload.position, time_s
    )
    if existing_frame is not None:
        _ensure_link(session, project_id, shot_id, existing_frame.id)
        session.commit()
        response.status_code = status.HTTP_200_OK
        return _frame_out(existing_frame, shot_id)

    with tempfile.TemporaryDirectory(prefix="mary-frame-") as workdir:
        target = Path(workdir) / "frame.png"
        try:
            extract_frame(
                source_path,
                target,
                position=payload.position,
                time_s=time_s,
                timeout_s=settings.continuation_ffmpeg_timeout_s,
            )
        except ContinuationError as error:
            raise HTTPException(
                status_code=422,
                detail={"error": error.code, "message": error.message},
            ) from error
        png = target.read_bytes()

    try:
        info = probe_image_bytes(png)
    except ImageProbeError as error:
        raise HTTPException(
            status_code=422,
            detail={"error": "invalid_frame", "message": str(error)},
        ) from error
    if info.width * info.height > settings.continuation_frame_max_pixels:
        raise HTTPException(
            status_code=413,
            detail={
                "error": "frame_too_large",
                "message": f"кадр больше {settings.continuation_frame_max_pixels} пикселей",
            },
        )

    digest = hashlib.sha256(png).hexdigest()
    existing = session.scalar(
        select(ReferenceAsset).where(
            ReferenceAsset.project_id == project_id, ReferenceAsset.sha256 == digest
        )
    )
    if existing is not None:
        _ensure_link(session, project_id, shot_id, existing.id)
        session.commit()
        response.status_code = status.HTTP_200_OK
        return _frame_out(existing, shot_id)

    blob = store.put_bytes(png, suffix=".png")
    asset = ReferenceAsset(
        project_id=project_id,
        kind="uploaded",
        status="draft",
        role=CONTINUATION_FRAME_ROLE,
        storage_key=blob.storage_key,
        sha256=blob.sha256,
        width=info.width,
        height=info.height,
        mime_type="image/png",
        metadata_json={
            "source": "video_frame",
            "shot_id": str(shot_id),
            "source_artifact_id": str(artifact.id),
            "source_sha256": artifact.sha256,
            # WPC-03: origin-шот наследуется от исходного ролика, иначе
            # провенанс продолжения терял связь между шотами.
            "origin_shot_id": metadata.get("origin_shot_id"),
            "position": payload.position,
            "time_s": time_s,
            "source_duration_s": duration_s,
            "extracted_at": datetime.now(timezone.utc).isoformat(),
            "has_alpha": False,
        },
    )
    session.add(asset)
    try:
        session.flush()
        _ensure_link(session, project_id, shot_id, asset.id)
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(
            status_code=409, detail={"error": "duplicate_reference"}
        ) from error
    session.refresh(asset)
    return _frame_out(asset, shot_id)


def _continuation_source_id(session: Session, shot_id: uuid.UUID) -> uuid.UUID | None:
    shot = session.get(Shot, shot_id)
    if shot is None:
        return None
    if shot.start_keyframe_attempt_id is not None:
        attempt = session.get(RenderAttempt, shot.start_keyframe_attempt_id)
        continuation = (attempt.parameters or {}).get("continuation") if attempt else None
        if isinstance(continuation, dict):
            raw = continuation.get("source_artifact_id")
            if isinstance(raw, str) and raw:
                try:
                    return uuid.UUID(raw)
                except ValueError:
                    return None
    frame = session.scalar(
        select(ReferenceAsset)
        .where(
            ReferenceAsset.role == CONTINUATION_FRAME_ROLE,
            ReferenceAsset.metadata_json["shot_id"].astext == str(shot_id),
        )
        .order_by(ReferenceAsset.created_at.desc())
        .limit(1)
    )
    if frame is not None:
        raw = (frame.metadata_json or {}).get("source_artifact_id")
        if isinstance(raw, str) and raw:
            try:
                return uuid.UUID(raw)
            except ValueError:
                return None
    # Кадр мог быть не извлечён: сравнивать можно и по загруженному ролику.
    try:
        project_id = shot_project_id(session, shot)
    except HTTPException:
        return None
    sources = _shot_sources(session, project_id, shot.id)
    return sources[0].id if sources else None


def _video_artifact(session: Session, attempt: RenderAttempt) -> Artifact | None:
    return session.scalar(
        select(Artifact)
        .where(Artifact.attempt_id == attempt.id, Artifact.mime_type == "video/mp4")
        .order_by(Artifact.created_at.desc())
        .limit(1)
    )


def _target_attempt(
    session: Session, shot_id: uuid.UUID, attempt_id: uuid.UUID | None
) -> RenderAttempt | None:
    shot = session.get(Shot, shot_id)
    if attempt_id is not None:
        attempt = session.get(RenderAttempt, attempt_id)
        if attempt is None or attempt.shot_id != shot_id:
            raise HTTPException(status_code=404, detail="render attempt not found")
        return attempt
    if shot is not None and shot.approved_attempt_id is not None:
        approved = session.get(RenderAttempt, shot.approved_attempt_id)
        if approved is not None:
            return approved
    return session.scalar(
        select(RenderAttempt)
        .where(
            RenderAttempt.shot_id == shot_id,
            RenderAttempt.kind == "video",
            RenderAttempt.status == "completed",
        )
        .order_by(RenderAttempt.created_at.desc(), RenderAttempt.id.desc())
        .limit(1)
    )


@router.get("/shots/{shot_id}/continuity", response_model=ContinuityOut)
def continuity_metrics(
    shot_id: uuid.UUID,
    attempt_id: uuid.UUID | None = Query(default=None),
    session: Session = Depends(get_session),
    settings: Settings = Depends(get_settings),
    store: BlobStore = Depends(get_store),
) -> ContinuityOut:
    """Диагностика стыка: исходник ↔ первые кадры продолжения.

    Если рендера ещё нет, возвращается `status='awaiting_render'` без выдуманных
    чисел.
    """

    require_shot(session, shot_id)
    source_id = _continuation_source_id(session, shot_id)
    if source_id is None:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "continuation_source_missing",
                "message": "у шота нет исходного видео продолжения",
            },
        )
    source_artifact = session.get(Artifact, source_id)
    if source_artifact is None:
        raise HTTPException(status_code=409, detail="continuation source artifact is missing")

    base_notes = [
        "Метрики диагностические: они не подтверждают идентичность персонажа и не заменяют приёмку человеком.",
        "SSIM и разница считаются на уменьшенной копии в градациях серого.",
    ]
    attempt = _target_attempt(session, shot_id, attempt_id)
    attempt_artifact = _video_artifact(session, attempt) if attempt is not None else None
    if attempt is None or attempt_artifact is None:
        return ContinuityOut(
            status="awaiting_render",
            source_artifact_id=source_id,
            attempt_id=attempt.id if attempt is not None else None,
            seam=None,
            baseline=None,
            jump_ratio=None,
            notes=base_notes
            + ["Готового видео продолжения нет: метрики появятся после рендера."],
        )

    try:
        source_path = store.resolve(source_artifact.storage_key)
        attempt_path = store.resolve(attempt_artifact.storage_key)
    except StorageError as error:
        raise HTTPException(status_code=500, detail=f"invalid storage_key: {error}") from error
    for path, label in ((source_path, "source"), (attempt_path, "attempt")):
        if not path.is_file():
            raise HTTPException(status_code=409, detail=f"{label} video content is missing")

    with tempfile.TemporaryDirectory(prefix="mary-continuity-") as workdir:
        work = Path(workdir)
        source_last = work / "source_last.png"
        try:
            extract_frame(
                source_path,
                source_last,
                position="last",
                timeout_s=settings.continuation_ffmpeg_timeout_s,
            )
            details = probe_video(attempt_path)
            frames = sample_frames(
                attempt_path,
                work / "frames",
                count=max(settings.continuation_baseline_samples, 2),
                duration_s=details.duration_s,
            )
        except ContinuationError as error:
            raise HTTPException(
                status_code=422,
                detail={"error": error.code, "message": error.message},
            ) from error
        seam = compare_images(source_last, frames[0])
        diffs = [compare_images(frames[index], frames[index + 1]) for index in range(len(frames) - 1)]

    baseline_ssim = [diff.ssim for diff in diffs]
    baseline_diff = [diff.mean_abs_diff for diff in diffs]
    baseline_mean = sum(baseline_diff) / len(baseline_diff)
    jump_ratio = (
        round(seam.mean_abs_diff / baseline_mean, 3) if baseline_mean > 1e-9 else None
    )

    notes = list(base_notes)
    if jump_ratio is not None and jump_ratio > JUMP_RATIO_WARN:
        notes.append(
            f"Разница на стыке в {jump_ratio:.2f}× выше внутриклипового фона — смотреть глазами."
        )
    if seam.luma_delta_ratio > LUMA_DELTA_WARN:
        notes.append(
            f"Средняя яркость на стыке отличается на {seam.luma_delta_ratio * 100:.1f} %."
        )
    if seam.changed_ratio > 0:
        notes.append(
            f"Резко изменено {seam.changed_ratio * 100:.1f} % пикселей стыкового кадра."
        )

    return ContinuityOut(
        status="ok",
        source_artifact_id=source_id,
        attempt_id=attempt.id,
        seam=SeamMetrics(**seam.__dict__),
        baseline=BaselineMetrics(
            samples=len(frames),
            ssim_mean=round(sum(baseline_ssim) / len(baseline_ssim), 4),
            ssim_min=round(min(baseline_ssim), 4),
            mean_abs_diff_mean=round(baseline_mean, 4),
        ),
        jump_ratio=jump_ratio,
        notes=notes,
    )
