"""Сборка и список экспортов проекта (WP-M2).

Экспорт синхронный: очередь и worker не участвуют. Результат — обычный
`Artifact` с `source='export'`; провенанс (клипы, таймкоды, аудио) хранится в
`artifacts.metadata` (DECISIONS §4.8). Исходные блобы только читаются.
"""

from __future__ import annotations

import tempfile
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session, get_store, require_project
from app.api.scope import artifact_allowed_in_project
from app.api.shots import shot_project_id
from app.assembly import (
    DEFAULT_FRAME,
    EXPORT_FRAMES,
    MAX_SFX,
    TARGET_FPS,
    TARGET_HEIGHT,
    TARGET_WIDTH,
    AssemblyError,
    ClipSource,
    SfxSource,
    assemble_export,
    ffmpeg_version,
    prepare_clip,
    prepare_sfx,
)
from app.models import Artifact, RenderAttempt, Shot
from app.storage import BlobStore, StorageError

router = APIRouter(tags=["exports"])

# Клип на песню (~3 мин) режется в долю: ~60–70 склеек (WP-CLIP-EXPORT-01).
MAX_EXPORT_CLIPS = 120
EXPORT_MIME = "video/mp4"
EXPORT_KIND = "export_video"
# Один экспорт за раз на процесс backend: повторное нажатие или второй экспорт
# не запускают параллельный libx264 рядом с LTX (аудит 2026-12-07).
_EXPORT_LOCK = threading.Lock()


class ExportClipIn(BaseModel):
    shot_id: uuid.UUID
    attempt_id: uuid.UUID
    trim_start_s: float | None = Field(default=None, ge=0)
    trim_end_s: float | None = Field(default=None, gt=0)


class ExportSfxIn(BaseModel):
    """Звуковой эффект поверх итогового звука (G7).

    Источник — либо аудиофайл проекта (`audio_artifact_id`), либо звук
    видео-дубля (`shot_id` + `attempt_id`: например, LTX сам озвучил петуха).
    `at_s` — позиция в итоговом ролике (не в песне).
    """

    model_config = ConfigDict(extra="forbid")

    at_s: float = Field(ge=0, le=3600)
    audio_artifact_id: uuid.UUID | None = None
    shot_id: uuid.UUID | None = None
    attempt_id: uuid.UUID | None = None
    src_start_s: float = Field(default=0.0, ge=0, le=3600)
    duration_s: float | None = Field(default=None, gt=0, le=600)
    gain_db: float = Field(default=0.0, ge=-40, le=12)
    fade_s: float = Field(default=0.05, ge=0, le=10)
    label: str | None = Field(default=None, max_length=80)

    @model_validator(mode="after")
    def _one_source(self) -> "ExportSfxIn":
        from_clip = self.shot_id is not None or self.attempt_id is not None
        if from_clip and (self.shot_id is None or self.attempt_id is None):
            raise ValueError("для звука из дубля нужны и shot_id, и attempt_id")
        if from_clip == (self.audio_artifact_id is not None):
            raise ValueError("укажите ровно один источник: audio_artifact_id или дубль")
        return self


class ExportCreate(BaseModel):
    clips: list[ExportClipIn] = Field(min_length=1, max_length=MAX_EXPORT_CLIPS)
    audio_artifact_id: uuid.UUID | None = None
    # STAGE 3: явная политика FPS. `source` берёт native_fps первого клипа;
    # при отсутствии/некорректном значении — безопасный 24.
    fps_policy: Literal["24", "30", "source"] = "24"
    # WP-CLIP-EXPORT-01: кадр экспорта; по умолчанию прежняя вертикаль 9:16.
    frame: Literal["1080x1920", "1920x1080", "1280x720"] = DEFAULT_FRAME
    # Секунда внешней дорожки, с которой начинается ролик (кусок песни для пилота).
    audio_start_s: float = Field(default=0.0, ge=0, le=3600)
    # G7: эффекты поверх итогового звука (петух на рассвете, вороны, ветер).
    sfx: list[ExportSfxIn] = Field(default_factory=list, max_length=MAX_SFX)


class ExportOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    artifact_id: uuid.UUID
    content_url: str
    sha256: str
    bytes: int
    width: int
    height: int
    fps: int
    duration_s: float
    clip_count: int
    audio_artifact_id: uuid.UUID | None
    created_at: datetime


def _content_url(artifact_id: uuid.UUID) -> str:
    return f"/api/artifacts/{artifact_id}/content"


def _artifact_path(store: BlobStore, artifact: Artifact) -> Path:
    try:
        path = store.resolve(artifact.storage_key)
    except StorageError as error:
        raise HTTPException(
            status_code=500, detail=f"invalid storage_key: {error}"
        ) from error
    if not path.is_file():
        raise HTTPException(status_code=409, detail="artifact content is missing")
    return path


def _attempt_artifact(
    session: Session, project_id: uuid.UUID, clip: ExportClipIn
) -> tuple[Shot, RenderAttempt, Artifact]:
    shot = session.get(Shot, clip.shot_id)
    if shot is None:
        raise HTTPException(status_code=404, detail="shot not found")
    if shot_project_id(session, shot) != project_id:
        raise HTTPException(status_code=409, detail="shot belongs to another project")
    attempt = session.get(RenderAttempt, clip.attempt_id)
    if attempt is None:
        raise HTTPException(status_code=404, detail="render attempt not found")
    if attempt.shot_id != shot.id:
        raise HTTPException(status_code=409, detail="attempt does not belong to shot")
    if attempt.kind != "video":
        raise HTTPException(status_code=409, detail="attempt is not a video attempt")
    if attempt.status != "completed":
        raise HTTPException(status_code=409, detail="attempt is not completed")
    artifact = session.scalar(
        select(Artifact)
        .where(Artifact.attempt_id == attempt.id)
        .order_by(Artifact.created_at.desc())
        .limit(1)
    )
    if artifact is None:
        raise HTTPException(status_code=409, detail="attempt artifact is missing")
    if artifact.mime_type != EXPORT_MIME:
        raise HTTPException(status_code=409, detail="attempt artifact is not an MP4")
    return shot, attempt, artifact


def _audio_artifact(
    session: Session, project_id: uuid.UUID, artifact_id: uuid.UUID
) -> Artifact:
    artifact = session.get(Artifact, artifact_id)
    if artifact is None:
        raise HTTPException(status_code=404, detail="audio artifact not found")
    if not artifact.mime_type.startswith("audio/"):
        raise HTTPException(status_code=409, detail="artifact is not audio")
    if not artifact_allowed_in_project(session, artifact, project_id):
        raise HTTPException(status_code=404, detail="audio artifact not found")
    return artifact


def _export_out(artifact: Artifact, metadata: dict[str, object] | None = None) -> ExportOut:
    data = artifact.metadata_json if metadata is None else metadata
    data = data or {}
    clips = data.get("clips")
    audio = data.get("audio_artifact_id")
    return ExportOut(
        artifact_id=artifact.id,
        content_url=_content_url(artifact.id),
        sha256=artifact.sha256,
        bytes=artifact.bytes,
        width=int(data.get("width") or TARGET_WIDTH),
        height=int(data.get("height") or TARGET_HEIGHT),
        fps=int(data.get("fps") or TARGET_FPS),
        duration_s=float(data.get("duration_s") or 0.0),
        clip_count=len(clips) if isinstance(clips, list) else 0,
        audio_artifact_id=uuid.UUID(str(audio)) if audio else None,
        created_at=artifact.created_at,
    )


@router.post(
    "/api/projects/{project_id}/exports",
    response_model=ExportOut,
    status_code=status.HTTP_201_CREATED,
)
def create_export(
    project_id: uuid.UUID,
    payload: ExportCreate,
    session: Session = Depends(get_session),
    store: BlobStore = Depends(get_store),
) -> ExportOut:
    """Собирает MP4 (9:16 или 16:9) из клипов; исходные MP4 не изменяются."""

    if not _EXPORT_LOCK.acquire(blocking=False):
        raise HTTPException(
            status_code=409,
            detail={
                "error": "export_in_progress",
                "message": "уже идёт сборка экспорта; дождитесь её завершения",
            },
        )
    try:
        return _create_export(project_id, payload, session, store)
    finally:
        _EXPORT_LOCK.release()


def _create_export(
    project_id: uuid.UUID,
    payload: ExportCreate,
    session: Session,
    store: BlobStore,
) -> ExportOut:
    require_project(session, project_id)
    resolved = [
        (clip, *_attempt_artifact(session, project_id, clip)) for clip in payload.clips
    ]
    audio = (
        _audio_artifact(session, project_id, payload.audio_artifact_id)
        if payload.audio_artifact_id is not None
        else None
    )
    if payload.audio_start_s > 0 and audio is None:
        raise HTTPException(
            status_code=422,
            detail={
                "error": "invalid_audio_start",
                "message": "audio_start_s задаётся только вместе с audio_artifact_id",
            },
        )
    width, height = EXPORT_FRAMES[payload.frame]
    sfx_artifacts: list[Artifact] = []
    for effect in payload.sfx:
        if effect.audio_artifact_id is not None:
            sfx_artifacts.append(_audio_artifact(session, project_id, effect.audio_artifact_id))
        else:
            assert effect.shot_id is not None and effect.attempt_id is not None
            clip_ref = ExportClipIn(shot_id=effect.shot_id, attempt_id=effect.attempt_id)
            sfx_artifacts.append(_attempt_artifact(session, project_id, clip_ref)[2])

    with tempfile.TemporaryDirectory(prefix="mary-export-") as workdir:
        sources: list[ClipSource] = []
        for clip, _shot, _attempt, artifact in resolved:
            path = _artifact_path(store, artifact)
            try:
                sources.append(
                    prepare_clip(
                        path,
                        trim_start_s=clip.trim_start_s,
                        trim_end_s=clip.trim_end_s,
                    )
                )
            except AssemblyError as error:
                raise HTTPException(
                    status_code=422,
                    detail={"error": error.code, "message": str(error)},
                ) from error

        audio_path = _artifact_path(store, audio) if audio is not None else None
        effects: list[SfxSource] = []
        for effect, sfx_artifact in zip(payload.sfx, sfx_artifacts):
            try:
                effects.append(
                    prepare_sfx(
                        _artifact_path(store, sfx_artifact),
                        at_s=effect.at_s,
                        src_start_s=effect.src_start_s,
                        duration_s=effect.duration_s,
                        gain_db=effect.gain_db,
                        fade_s=effect.fade_s,
                    )
                )
            except AssemblyError as error:
                raise HTTPException(
                    status_code=422,
                    detail={"error": error.code, "message": str(error)},
                ) from error
        total_s = sum(source.trimmed_duration_s for source in sources)
        late = next((e for e in effects if e.at_s >= total_s), None)
        if late is not None:
            raise HTTPException(
                status_code=422,
                detail={
                    "error": "sfx_out_of_range",
                    "message": f"эффект на {late.at_s:.2f} с позже конца ролика ({total_s:.2f} с)",
                },
            )
        if payload.fps_policy in ("24", "30"):
            target_fps = int(payload.fps_policy)
            source_fps = None
        else:
            raw_fps = resolved[0][2].native_fps if resolved else None
            source_fps = (
                int(round(float(raw_fps)))
                if raw_fps is not None and 1 <= float(raw_fps) <= 60
                else None
            )
            target_fps = source_fps or TARGET_FPS
        output = Path(workdir) / "export.mp4"
        try:
            info = assemble_export(
                sources,
                audio_path,
                output,
                fps=target_fps,
                width=width,
                height=height,
                audio_start_s=payload.audio_start_s,
                sfx=effects,
            )
        except AssemblyError as error:
            raise HTTPException(
                status_code=500,
                detail={"error": error.code, "message": str(error)},
            ) from error
        blob = store.put_file(output, suffix=".mp4")

    metadata: dict[str, object] = {
        "project_id": str(project_id),
        "width": width,
        "height": height,
        "frame": payload.frame,
        "fps": target_fps,
        "fps_policy": payload.fps_policy,
        "source_fps": source_fps,
        "duration_s": round(info.duration_s, 3),
        "audio_artifact_id": str(audio.id) if audio is not None else None,
        "audio_start_s": payload.audio_start_s,
        "sfx": [
            {
                "label": effect.label,
                "artifact_id": str(sfx_artifact.id),
                "sha256": sfx_artifact.sha256,
                "at_s": source.at_s,
                "src_start_s": source.src_start_s,
                "duration_s": source.duration_s,
                "gain_db": source.gain_db,
                "fade_s": source.fade_s,
            }
            for effect, sfx_artifact, source in zip(payload.sfx, sfx_artifacts, effects)
        ],
        "ffmpeg_version": ffmpeg_version(),
        "clips": [
            {
                "shot_id": str(shot.id),
                "attempt_id": str(attempt.id),
                "artifact_id": str(artifact.id),
                "sha256": artifact.sha256,
                "trim_start_s": source.trim_start_s,
                "trim_end_s": source.trim_end_s,
            }
            for (_clip, shot, attempt, artifact), source in zip(resolved, sources)
        ],
    }

    export = Artifact(
        source="export",
        kind=EXPORT_KIND,
        storage_key=blob.storage_key,
        sha256=blob.sha256,
        bytes=blob.size,
        mime_type=EXPORT_MIME,
        metadata_json=metadata,
    )
    session.add(export)
    session.commit()
    session.refresh(export)
    return _export_out(export, metadata)


@router.get("/api/projects/{project_id}/exports", response_model=list[ExportOut])
def list_exports(
    project_id: uuid.UUID,
    limit: int = Query(default=50, ge=1, le=200),
    session: Session = Depends(get_session),
) -> list[ExportOut]:
    """Экспорты проекта, свежие первыми."""

    require_project(session, project_id)
    artifacts = session.scalars(
        select(Artifact)
        .where(
            Artifact.source == "export",
            Artifact.metadata_json["project_id"].astext == str(project_id),
        )
        .order_by(Artifact.created_at.desc())
        .limit(limit)
    )
    return [_export_out(artifact) for artifact in artifacts]
