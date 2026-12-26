from __future__ import annotations

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.api.schemas import ReferenceOut
from app.models import (
    PromptRevision,
    RenderAttempt,
    Scene,
    Shot,
    ShotComposition,
    ShotCompositionLayer,
    ShotReference,
)

ShotReferencePurpose = Literal["character", "location", "prop", "style", "other"]


def _fps(value: Decimal | None) -> float | None:
    return float(value) if value is not None else None


class ShotSummary(BaseModel):
    id: uuid.UUID
    scene_id: uuid.UUID
    project_id: uuid.UUID
    sequence_no: int
    status: str
    target_duration_frames: int | None
    timeline_fps: float | None
    start_keyframe_artifact_id: uuid.UUID | None
    start_keyframe_attempt_id: uuid.UUID | None
    start_keyframe_content_url: str | None
    approved_attempt_id: uuid.UUID | None

    @classmethod
    def from_shot(cls, shot: Shot, project_id: uuid.UUID) -> "ShotSummary":
        keyframe_id = shot.start_keyframe_artifact_id
        return cls(
            id=shot.id,
            scene_id=shot.scene_id,
            project_id=project_id,
            sequence_no=shot.sequence_no,
            status=shot.status,
            target_duration_frames=shot.target_duration_frames,
            timeline_fps=_fps(shot.timeline_fps),
            start_keyframe_artifact_id=keyframe_id,
            start_keyframe_attempt_id=shot.start_keyframe_attempt_id,
            start_keyframe_content_url=(
                f"/api/artifacts/{keyframe_id}/content" if keyframe_id is not None else None
            ),
            approved_attempt_id=shot.approved_attempt_id,
        )


class SceneOut(BaseModel):
    id: uuid.UUID
    project_id: uuid.UUID
    episode_id: uuid.UUID | None
    sequence_no: int
    title: str | None
    shots: list[ShotSummary]

    @classmethod
    def from_scene(cls, scene: Scene, shots: list[ShotSummary]) -> "SceneOut":
        return cls(
            id=scene.id,
            project_id=scene.project_id,
            episode_id=scene.episode_id,
            sequence_no=scene.sequence_no,
            title=scene.title,
            shots=shots,
        )


class SceneCreate(BaseModel):
    sequence_no: int | None = Field(default=None, ge=1)
    title: str | None = None
    episode_id: uuid.UUID | None = None


class SceneUpdate(BaseModel):
    sequence_no: int | None = Field(default=None, ge=1)
    title: str | None = None
    episode_id: uuid.UUID | None = None


class ShotCreate(BaseModel):
    sequence_no: int | None = Field(default=None, ge=1)
    target_duration_frames: int | None = Field(default=None, ge=1)
    timeline_fps: float | None = Field(default=None, gt=0)


class ShotUpdate(BaseModel):
    sequence_no: int | None = Field(default=None, ge=1)
    target_duration_frames: int | None = Field(default=None, ge=1)
    timeline_fps: float | None = Field(default=None, gt=0)


class PerformanceDirectionIn(BaseModel):
    character: str = Field(min_length=1, max_length=200)
    intent: str = Field(min_length=1, max_length=200)
    subtext: str = Field(default="", max_length=1000)
    line: str = Field(default="", max_length=2000)
    duration_s: float = Field(default=0.0, ge=0.0, le=60.0)
    action_count: int = Field(default=1, ge=0, le=20)
    pronoun: Literal["he", "she", "they"] = "they"


class PromptRevisionCreate(BaseModel):
    prompt: str = Field(min_length=1, max_length=20000)
    negative_prompt: str | None = Field(default=None, max_length=20000)
    parameters: dict[str, object] | None = None
    # WP-DIRECTION-AND-DEPTH-01: explicit opt-in presets; default off.
    cartoon_principles: bool = False
    principle_action: Literal["sharp_gesture", "walk"] | None = None
    performance_direction: PerformanceDirectionIn | None = None


class PromptRevisionOut(BaseModel):
    id: uuid.UUID
    version: int
    prompt: str
    negative_prompt: str | None
    model_id: str | None
    parameters: dict[str, object] | None
    created_at: datetime
    current: bool = False

    @classmethod
    def from_revision(
        cls, revision: PromptRevision, *, current: bool = False
    ) -> "PromptRevisionOut":
        return cls(
            id=revision.id,
            version=revision.version,
            prompt=revision.prompt,
            negative_prompt=revision.negative_prompt,
            model_id=revision.model_id,
            parameters=revision.parameters_json,
            created_at=revision.created_at,
            current=current,
        )


class ShotReferenceCreate(BaseModel):
    reference_asset_id: uuid.UUID
    purpose: ShotReferencePurpose


class ShotReferenceOut(BaseModel):
    id: uuid.UUID
    purpose: str
    reference: ReferenceOut

    @classmethod
    def from_link(cls, link: ShotReference, reference: ReferenceOut) -> "ShotReferenceOut":
        return cls(id=link.id, purpose=link.purpose, reference=reference)


class CompositionLayerIn(BaseModel):
    reference_asset_id: uuid.UUID
    z_index: int = Field(ge=0)
    x: float = 0
    y: float = 0
    scale: float = Field(default=1, gt=0)
    rotation: float = 0
    opacity: float = Field(default=1, ge=0, le=1)


class CompositionWrite(BaseModel):
    width: int = Field(gt=0, le=16384)
    height: int = Field(gt=0, le=16384)
    layers: list[CompositionLayerIn] = Field(min_length=1)


class CompositionLayerOut(BaseModel):
    z_index: int
    x: float
    y: float
    scale: float
    rotation: float
    opacity: float
    reference: ReferenceOut

    @classmethod
    def from_layer(
        cls, layer: ShotCompositionLayer, reference: ReferenceOut
    ) -> "CompositionLayerOut":
        return cls(
            z_index=layer.z_index,
            x=float(layer.x),
            y=float(layer.y),
            scale=float(layer.scale),
            rotation=float(layer.rotation),
            opacity=float(layer.opacity),
            reference=reference,
        )


class CompositionSummary(BaseModel):
    revision: int
    width: int
    height: int
    status: str
    layer_count: int
    preview_artifact_id: uuid.UUID | None
    preview_content_url: str | None
    source_plan_id: uuid.UUID | None
    # True, если непрозрачный персонаж перекрывает фон: это layout mockup.
    layout_mockup: bool = False
    created_at: datetime
    approved_at: datetime | None

    @classmethod
    def from_composition(
        cls,
        composition: ShotComposition,
        layer_count: int,
        *,
        layout_mockup: bool = False,
    ) -> "CompositionSummary":
        preview_id = composition.preview_artifact_id
        return cls(
            revision=composition.revision,
            width=composition.width,
            height=composition.height,
            status=composition.status,
            layer_count=layer_count,
            preview_artifact_id=preview_id,
            preview_content_url=(
                f"/api/artifacts/{preview_id}/content" if preview_id is not None else None
            ),
            source_plan_id=composition.source_plan_id,
            layout_mockup=layout_mockup,
            created_at=composition.created_at,
            approved_at=composition.approved_at,
        )


class CompositionOut(CompositionSummary):
    layers: list[CompositionLayerOut]


class CompositionWarningOut(BaseModel):
    code: str
    message: str
    z_index: int
    reference_asset_id: uuid.UUID


class CompositionRenderOut(BaseModel):
    artifact_id: uuid.UUID
    content_url: str
    width: int
    height: int
    preview_artifact_id: uuid.UUID | None
    warnings: list[CompositionWarningOut]
    is_layout_mockup: bool = False


class KeyframeCreate(BaseModel):
    """Стартовый кадр: из утверждённой композиции или из approved-референса."""

    composition_revision: int | None = Field(default=None, ge=1)
    reference_asset_id: uuid.UUID | None = None


class KeyframeOut(BaseModel):
    attempt_id: uuid.UUID
    artifact_id: uuid.UUID
    artifact_content_url: str
    composition_revision: int | None
    status: str


class AttemptOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: str
    job_id: uuid.UUID | None
    created_at: datetime
    artifact_id: uuid.UUID | None
    artifact_content_url: str | None
    composition_revision: int | None
    visual_plan_revision: int | None
    workflow_version: str | None
    model_hash: str | None
    seed: int | None
    duration_s: float | None
    # Подмножество render-параметров без `workflow_snapshot`.
    render_parameters: dict[str, object] | None

    @classmethod
    def from_attempt(
        cls, attempt: RenderAttempt, artifact_id: uuid.UUID | None
    ) -> "AttemptOut":
        revision: int | None = None
        plan_revision: int | None = None
        parameters = attempt.parameters
        if isinstance(parameters, dict):
            raw = parameters.get("composition_revision")
            if isinstance(raw, int):
                revision = raw
            raw_plan = parameters.get("visual_plan_revision")
            if isinstance(raw_plan, int):
                plan_revision = raw_plan
        return cls(
            id=attempt.id,
            kind=attempt.kind,
            status=attempt.status,
            job_id=attempt.job_id,
            created_at=attempt.created_at,
            artifact_id=artifact_id,
            artifact_content_url=(
                f"/api/artifacts/{artifact_id}/content" if artifact_id is not None else None
            ),
            composition_revision=revision,
            visual_plan_revision=plan_revision,
            workflow_version=attempt.workflow_version,
            model_hash=attempt.model_hash,
            seed=attempt.seed,
            duration_s=float(attempt.duration_s) if attempt.duration_s is not None else None,
            render_parameters=_render_parameters(parameters),
        )


RENDER_PARAMETER_KEYS = (
    "width",
    "height",
    "num_frames",
    "frame_rate",
    "fps",
    "cfg_scale",
    "aspect_ratio",
    "long_side",
    "shot_key",
    # WP-THERMAL-03 (T-07): preview-попытка отличается от production только этим
    # флагом и числом кадров; UI обязан показать метку.
    "preview",
    # WP-VOICE-02: Talking Preview — не LTX-рендер, а mouth-анимация.
    "mode",
    "frames",
    "audio_asset_id",
    "calibration_id",
    # WP-VIDEO-CONTINUATION-02A: UI различает keyframe из видео-кадра
    # (`source=continuation_frame`) и обычный стартовый кадр.
    "source",
    # WPC-03: провенанс продолжения и фактическая ревизия промпта.
    "origin_shot_id",
    "target_shot_id",
    "prompt_revision_id",
    "prompt_revision_version",
    "prompt_sha256",
    # STAGE 2: provenance snapshot/legacy + thermal/memory peaks.
    "provenance",
    "thermal",
    "recovered",
    "preset",
    "preset_source",
    # §4.38: конечный кадр — его роль, размер будущего видео и якорь рендера.
    "keyframe_role",
    "video_width",
    "video_height",
    "end_keyframe_attempt_id",
    "end_keyframe_strength",
)


def _render_parameters(parameters: object) -> dict[str, object] | None:
    if not isinstance(parameters, dict):
        return None
    subset = {key: parameters[key] for key in RENDER_PARAMETER_KEYS if key in parameters}
    return subset or None


class ShotDetail(ShotSummary):
    references: list[ShotReferenceOut]
    composition_revisions: list[CompositionSummary]
    attempts: list[AttemptOut]
    prompt_revisions: list[PromptRevisionOut]
    current_prompt: PromptRevisionOut | None
    render_ready: bool
    render_blockers: list[str]


class AttemptListItemOut(AttemptOut):
    """Попытка в списке проекта (WP-M5): к полям попытки добавлен её шот."""

    shot_id: uuid.UUID
    shot_sequence_no: int
    scene_id: uuid.UUID
    scene_title: str | None
    shot_status: str
    approved: bool

    @classmethod
    def from_attempt_on_shot(
        cls,
        attempt: RenderAttempt,
        artifact_id: uuid.UUID | None,
        shot: Shot,
        scene: Scene,
    ) -> "AttemptListItemOut":
        base = AttemptOut.from_attempt(attempt, artifact_id)
        return cls(
            **base.model_dump(),
            shot_id=shot.id,
            shot_sequence_no=shot.sequence_no,
            scene_id=scene.id,
            scene_title=scene.title,
            shot_status=shot.status,
            approved=shot.approved_attempt_id == attempt.id,
        )


class AttemptPage(BaseModel):
    items: list[AttemptListItemOut]
    total: int
    limit: int
    offset: int


class ShotRenderRequest(BaseModel):
    """Тело `POST /api/shots/{id}/render` (WP-THERMAL-03, WPC-03).

    `preview=true` ставит облегчённую попытку: меньше кадров при том же
    разрешении, seed и workflow. Production-параметры шота не меняются.
    `seed` — опциональный фиксированный seed для воспроизводимого рендера.
    """

    preview: bool = False
    seed: int | None = Field(default=None, ge=0, le=2**31 - 1)
    render_profile: Literal["baseline", "safe", "bf16", "fast", "quality", "experimental"] | None = None
    # §4.36: a2v — видео под звук проекта, начиная с этой секунды трека.
    audio_start_s: float | None = Field(default=None, ge=0, le=3600)
    # §4.37: движение и камера по глубине черновика из Blender.
    blockout_attempt_id: uuid.UUID | None = None
    blockout_strength: float = Field(default=1.0, gt=0, le=1)
    # §4.38: конечный кадр как второй якорь (keyframe-попытка с ролью end).
    end_keyframe_attempt_id: uuid.UUID | None = None
    end_keyframe_strength: float = Field(default=0.9, gt=0, le=1)

    @model_validator(mode="after")
    def _one_driver(self) -> ShotRenderRequest:
        if self.blockout_attempt_id is not None and self.audio_start_s is not None:
            raise ValueError("рендер по черновику и под звук проекта вместе не поддержаны")
        if self.end_keyframe_attempt_id is not None and self.audio_start_s is not None:
            raise ValueError("конечный кадр и рендер под звук проекта вместе не поддержаны")
        return self


class RenderQueuedOut(BaseModel):
    job_id: uuid.UUID
    status: str
    shot_id: uuid.UUID
    start_keyframe_artifact_id: uuid.UUID
    preview: bool = False
    seed: int | None = None
    prompt_revision_id: uuid.UUID | None = None
    prompt_revision_version: int | None = None
    origin_shot_id: uuid.UUID | None = None
    target_shot_id: uuid.UUID
