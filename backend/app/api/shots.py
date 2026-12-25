from __future__ import annotations

import hashlib
import secrets
import uuid
from collections import defaultdict
from datetime import datetime, timezone
from decimal import Decimal

from fastapi import APIRouter, Depends, Header, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.blockout import WORKFLOW_VERSION as BLOCKOUT_WORKFLOW_VERSION
from app.api.deps import get_session, get_store, require_project
from app.api.schemas import ReferenceOut
from app.api.shot_schemas import (
    AttemptOut,
    CompositionSummary,
    KeyframeCreate,
    KeyframeOut,
    PromptRevisionCreate,
    PromptRevisionOut,
    RenderQueuedOut,
    SceneCreate,
    SceneOut,
    SceneUpdate,
    ShotCreate,
    ShotDetail,
    ShotReferenceCreate,
    ShotReferenceOut,
    ShotRenderRequest,
    ShotSummary,
    ShotUpdate,
)
from app.models import (
    ACTIVE_JOB_STATUSES,
    Artifact,
    Episode,
    Job,
    Project,
    PromptRevision,
    RenderAttempt,
    Scene,
    Shot,
    ShotComposition,
    ShotCompositionLayer,
    ShotReference,
    ReferenceAsset,
    VisualScenePlan,
)
from app.storage import BlobStore, sha256_file

router = APIRouter(prefix="/api", tags=["shots"])


def require_scene(session: Session, scene_id: uuid.UUID) -> Scene:
    scene = session.get(Scene, scene_id)
    if scene is None:
        raise HTTPException(status_code=404, detail="scene not found")
    return scene


def require_shot(session: Session, shot_id: uuid.UUID) -> Shot:
    shot = session.get(Shot, shot_id)
    if shot is None:
        raise HTTPException(status_code=404, detail="shot not found")
    return shot


def _lock_shot(session: Session, shot_id: uuid.UUID) -> Shot:
    shot = session.scalar(select(Shot).where(Shot.id == shot_id).with_for_update())
    if shot is None:
        raise HTTPException(status_code=404, detail="shot not found")
    return shot


def shot_project_id(session: Session, shot: Shot) -> uuid.UUID:
    project_id = session.scalar(
        select(Scene.project_id).where(Scene.id == shot.scene_id)
    )
    if project_id is None:
        raise HTTPException(status_code=409, detail="shot scene is missing")
    return project_id


def reference_links(session: Session, shot_id: uuid.UUID) -> list[ShotReferenceOut]:
    links = list(
        session.scalars(
            select(ShotReference)
            .where(ShotReference.shot_id == shot_id)
            .order_by(ShotReference.created_at, ShotReference.id)
        )
    )
    if not links:
        return []
    assets = {
        asset.id: asset
        for asset in session.scalars(
            select(ReferenceAsset).where(
                ReferenceAsset.id.in_([link.reference_asset_id for link in links])
            )
        )
    }
    return [
        ShotReferenceOut.from_link(link, ReferenceOut.from_asset(assets[link.reference_asset_id]))
        for link in links
        if link.reference_asset_id in assets
    ]


def layout_mockup_ids(
    session: Session, composition_ids: list[uuid.UUID]
) -> set[uuid.UUID]:
    """Композиции, где непрозрачный персонаж перекрывает фон (layout mockup)."""

    if not composition_ids:
        return set()
    rows = session.execute(
        select(ShotCompositionLayer.composition_id)
        .join(
            ReferenceAsset,
            ReferenceAsset.id == ShotCompositionLayer.reference_asset_id,
        )
        .where(
            ShotCompositionLayer.composition_id.in_(composition_ids),
            ReferenceAsset.kind == "character_reference",
            ReferenceAsset.metadata_json["has_alpha"].astext == "false",
        )
    )
    return {row[0] for row in rows}


def composition_summaries(
    session: Session, shot_id: uuid.UUID
) -> list[CompositionSummary]:
    compositions = list(
        session.scalars(
            select(ShotComposition)
            .where(ShotComposition.shot_id == shot_id)
            .order_by(ShotComposition.revision.desc())
        )
    )
    if not compositions:
        return []
    composition_ids = [composition.id for composition in compositions]
    counts = dict(
        session.execute(
            select(
                ShotCompositionLayer.composition_id, func.count(ShotCompositionLayer.id)
            )
            .where(ShotCompositionLayer.composition_id.in_(composition_ids))
            .group_by(ShotCompositionLayer.composition_id)
        ).all()
    )
    mockups = layout_mockup_ids(session, composition_ids)
    return [
        CompositionSummary.from_composition(
            composition,
            counts.get(composition.id, 0),
            layout_mockup=composition.id in mockups,
        )
        for composition in compositions
    ]


def attempt_outs(session: Session, shot_id: uuid.UUID) -> list[AttemptOut]:
    attempts = list(
        session.scalars(
            select(RenderAttempt)
            .where(RenderAttempt.shot_id == shot_id)
            .order_by(RenderAttempt.created_at.desc())
        )
    )
    if not attempts:
        return []
    artifacts: dict[uuid.UUID, uuid.UUID] = {}
    for artifact in session.scalars(
        select(Artifact)
        .where(Artifact.attempt_id.in_([attempt.id for attempt in attempts]))
        .order_by(Artifact.created_at)
    ):
        if artifact.attempt_id is not None:
            artifacts.setdefault(artifact.attempt_id, artifact.id)
    return [
        AttemptOut.from_attempt(attempt, artifacts.get(attempt.id)) for attempt in attempts
    ]


@router.get("/projects/{project_id}/scenes", response_model=list[SceneOut])
def list_scenes(
    project_id: uuid.UUID, session: Session = Depends(get_session)
) -> list[SceneOut]:
    require_project(session, project_id)
    scenes = list(
        session.scalars(
            select(Scene)
            .where(Scene.project_id == project_id)
            .order_by(Scene.sequence_no, Scene.id)
        )
    )
    grouped: dict[uuid.UUID, list[ShotSummary]] = defaultdict(list)
    for shot in session.scalars(
        select(Shot)
        .join(Scene, Shot.scene_id == Scene.id)
        .where(Scene.project_id == project_id)
        .order_by(Shot.sequence_no, Shot.id)
    ):
        grouped[shot.scene_id].append(ShotSummary.from_shot(shot, project_id))
    return [SceneOut.from_scene(scene, grouped[scene.id]) for scene in scenes]


@router.post(
    "/projects/{project_id}/scenes",
    response_model=SceneOut,
    status_code=status.HTTP_201_CREATED,
)
def create_scene(
    project_id: uuid.UUID,
    payload: SceneCreate,
    session: Session = Depends(get_session),
) -> SceneOut:
    require_project(session, project_id)
    if payload.episode_id is not None:
        episode = session.get(Episode, payload.episode_id)
        if episode is None or episode.project_id != project_id:
            raise HTTPException(status_code=422, detail="episode belongs to another project")

    sequence_no = payload.sequence_no
    if sequence_no is None:
        sequence_no = (
            session.scalar(
                select(func.coalesce(func.max(Scene.sequence_no), 0)).where(
                    Scene.project_id == project_id
                )
            )
            + 1
        )
    scene = Scene(
        project_id=project_id,
        episode_id=payload.episode_id,
        sequence_no=sequence_no,
        title=payload.title,
    )
    session.add(scene)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="scene sequence_no already exists"
        ) from error
    session.refresh(scene)
    return SceneOut.from_scene(scene, [])


@router.get("/scenes/{scene_id}", response_model=SceneOut)
def get_scene(scene_id: uuid.UUID, session: Session = Depends(get_session)) -> SceneOut:
    scene = require_scene(session, scene_id)
    shots = list(
        session.scalars(
            select(Shot)
            .where(Shot.scene_id == scene.id)
            .order_by(Shot.sequence_no, Shot.id)
        )
    )
    return SceneOut.from_scene(
        scene, [ShotSummary.from_shot(shot, scene.project_id) for shot in shots]
    )


@router.post(
    "/scenes/{scene_id}/shots",
    response_model=ShotSummary,
    status_code=status.HTTP_201_CREATED,
)
def create_shot(
    scene_id: uuid.UUID,
    payload: ShotCreate,
    session: Session = Depends(get_session),
) -> ShotSummary:
    scene = require_scene(session, scene_id)
    sequence_no = payload.sequence_no
    if sequence_no is None:
        sequence_no = (
            session.scalar(
                select(func.coalesce(func.max(Shot.sequence_no), 0)).where(
                    Shot.scene_id == scene.id
                )
            )
            + 1
        )
    shot = Shot(
        scene_id=scene.id,
        sequence_no=sequence_no,
        target_duration_frames=payload.target_duration_frames,
        timeline_fps=payload.timeline_fps,
    )
    session.add(shot)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(
            status_code=409, detail="shot sequence_no already exists"
        ) from error
    session.refresh(shot)
    return ShotSummary.from_shot(shot, scene.project_id)


@router.patch("/scenes/{scene_id}", response_model=SceneOut)
def update_scene(
    scene_id: uuid.UUID,
    payload: SceneUpdate,
    session: Session = Depends(get_session),
) -> SceneOut:
    scene = require_scene(session, scene_id)
    fields = payload.model_fields_set
    if "sequence_no" in fields and payload.sequence_no is not None:
        scene.sequence_no = payload.sequence_no
    if "title" in fields:
        scene.title = payload.title
    if "episode_id" in fields:
        if payload.episode_id is not None:
            episode = session.get(Episode, payload.episode_id)
            if episode is None or episode.project_id != scene.project_id:
                raise HTTPException(status_code=422, detail="episode belongs to another project")
        scene.episode_id = payload.episode_id
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="scene sequence_no already exists") from error
    session.refresh(scene)
    shots = list(
        session.scalars(
            select(Shot)
            .where(Shot.scene_id == scene.id)
            .order_by(Shot.sequence_no, Shot.id)
        )
    )
    return SceneOut.from_scene(
        scene, [ShotSummary.from_shot(shot, scene.project_id) for shot in shots]
    )


@router.patch("/shots/{shot_id}", response_model=ShotSummary)
def update_shot(
    shot_id: uuid.UUID,
    payload: ShotUpdate,
    session: Session = Depends(get_session),
) -> ShotSummary:
    shot = require_shot(session, shot_id)
    project_id = shot_project_id(session, shot)
    fields = payload.model_fields_set
    if "sequence_no" in fields and payload.sequence_no is not None:
        shot.sequence_no = payload.sequence_no
    if "target_duration_frames" in fields:
        shot.target_duration_frames = payload.target_duration_frames
    if "timeline_fps" in fields:
        shot.timeline_fps = Decimal(str(payload.timeline_fps)) if payload.timeline_fps is not None else None
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="shot sequence_no already exists") from error
    session.refresh(shot)
    return ShotSummary.from_shot(shot, project_id)


def _prompt_revisions(session: Session, shot: Shot) -> list[PromptRevision]:
    return list(
        session.scalars(
            select(PromptRevision)
            .where(
                PromptRevision.shot_id == shot.id,
                PromptRevision.prompt_type == "motion",
            )
            .order_by(PromptRevision.version.desc(), PromptRevision.id.desc())
        )
    )


def current_motion_revision(session: Session, shot: Shot) -> PromptRevision | None:
    if shot.current_prompt_revision_id is not None:
        revision = session.get(PromptRevision, shot.current_prompt_revision_id)
        if revision is not None and revision.shot_id == shot.id:
            return revision
    return _latest_motion_revision(session, shot.id)


def prompt_snapshot(
    session: Session, shot: Shot
) -> tuple[list[PromptRevision], PromptRevision | None]:
    """Load prompt history once and select the current revision from it."""

    revisions = _prompt_revisions(session, shot)
    selected = next(
        (
            revision
            for revision in revisions
            if revision.id == shot.current_prompt_revision_id
        ),
        revisions[0] if revisions else None,
    )
    if selected is None and shot.current_prompt_revision_id is not None:
        # Defensive compatibility for a malformed/non-motion current id.
        selected = current_motion_revision(session, shot)
    return revisions, selected


def render_blockers(
    session: Session,
    shot: Shot,
    *,
    revision: PromptRevision | None = None,
) -> list[str]:
    blockers: list[str] = []
    if shot.start_keyframe_artifact_id is None:
        blockers.append("missing_start_frame")
    current = revision if revision is not None else current_motion_revision(session, shot)
    if current is None or not current.prompt.strip():
        blockers.append("missing_prompt")
    return blockers


@router.get("/shots/{shot_id}/prompts", response_model=list[PromptRevisionOut])
def list_prompts(
    shot_id: uuid.UUID, session: Session = Depends(get_session)
) -> list[PromptRevisionOut]:
    shot = require_shot(session, shot_id)
    revisions, current = prompt_snapshot(session, shot)
    return [
        PromptRevisionOut.from_revision(
            revision, current=current is not None and revision.id == current.id
        )
        for revision in revisions
    ]


@router.post(
    "/shots/{shot_id}/prompts",
    response_model=PromptRevisionOut,
    status_code=status.HTTP_201_CREATED,
)
def create_prompt(
    shot_id: uuid.UUID,
    payload: PromptRevisionCreate,
    session: Session = Depends(get_session),
) -> PromptRevisionOut:
    shot = require_shot(session, shot_id)
    prompt = payload.prompt.strip()
    if not prompt:
        raise HTTPException(status_code=422, detail="prompt must not be empty")
    if payload.cartoon_principles:
        from app.animation_principles import apply as apply_cartoon_principles

        prompt = apply_cartoon_principles(
            prompt, payload.principle_action, enabled_override=True
        )
    performance_parameters = None
    if payload.performance_direction is not None:
        from app.performance_direction import direct

        direction = direct(
            payload.performance_direction.character,
            payload.performance_direction.intent,
            payload.performance_direction.subtext,
            payload.performance_direction.line,
            payload.performance_direction.duration_s,
            payload.performance_direction.action_count,
            payload.performance_direction.pronoun,
        )
        prompt = f"{prompt.rstrip()} {direction.ltx_performance}".strip()
        performance_parameters = {
            "ltx_performance": direction.ltx_performance,
            "tts_tags": direction.tts_tags,
            "warnings": direction.warnings,
        }
    version = (
        session.scalar(
            select(func.coalesce(func.max(PromptRevision.version), 0)).where(
                PromptRevision.shot_id == shot.id,
                PromptRevision.prompt_type == "motion",
            )
        )
        + 1
    )
    revision = PromptRevision(
        shot_id=shot.id,
        prompt_type="motion",
        version=version,
        prompt=prompt,
        negative_prompt=payload.negative_prompt,
        parameters_json={**(payload.parameters or {}), **({"performance_direction": performance_parameters} if performance_parameters else {})},
    )
    session.add(revision)
    session.flush()
    shot.current_prompt_revision_id = revision.id
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        raise HTTPException(status_code=409, detail="prompt version conflict") from error
    session.refresh(revision)
    return PromptRevisionOut.from_revision(revision, current=True)


@router.get("/shots/{shot_id}", response_model=ShotDetail)
def get_shot(shot_id: uuid.UUID, session: Session = Depends(get_session)) -> ShotDetail:
    shot = require_shot(session, shot_id)
    project_id = shot_project_id(session, shot)
    summary = ShotSummary.from_shot(shot, project_id)
    revisions, current = prompt_snapshot(session, shot)
    blockers = render_blockers(session, shot, revision=current)
    return ShotDetail(
        **summary.model_dump(),
        references=reference_links(session, shot.id),
        composition_revisions=composition_summaries(session, shot.id),
        attempts=attempt_outs(session, shot.id),
        prompt_revisions=[
            PromptRevisionOut.from_revision(
                revision, current=current is not None and revision.id == current.id
            )
            for revision in revisions
        ],
        current_prompt=(
            PromptRevisionOut.from_revision(current, current=True)
            if current is not None
            else None
        ),
        render_ready=not blockers,
        render_blockers=blockers,
    )


@router.get("/shots/{shot_id}/references", response_model=list[ShotReferenceOut])
def list_shot_references(
    shot_id: uuid.UUID, session: Session = Depends(get_session)
) -> list[ShotReferenceOut]:
    require_shot(session, shot_id)
    return reference_links(session, shot_id)


@router.post(
    "/shots/{shot_id}/references",
    response_model=ShotReferenceOut,
    status_code=status.HTTP_201_CREATED,
)
def attach_shot_reference(
    shot_id: uuid.UUID,
    payload: ShotReferenceCreate,
    session: Session = Depends(get_session),
) -> ShotReferenceOut:
    shot = require_shot(session, shot_id)
    project_id = shot_project_id(session, shot)
    asset = session.get(ReferenceAsset, payload.reference_asset_id)
    if asset is None or asset.project_id != project_id:
        raise HTTPException(status_code=404, detail="reference asset not found")
    if asset.status in ("rejected", "superseded"):
        raise HTTPException(
            status_code=409,
            detail=f"cannot attach reference in status '{asset.status}'",
        )

    existing = session.scalar(
        select(ShotReference).where(
            ShotReference.shot_id == shot.id,
            ShotReference.reference_asset_id == asset.id,
            ShotReference.purpose == payload.purpose,
        )
    )
    if existing is not None:
        return ShotReferenceOut.from_link(existing, ReferenceOut.from_asset(asset))

    link = ShotReference(
        project_id=project_id,
        shot_id=shot.id,
        reference_asset_id=asset.id,
        purpose=payload.purpose,
    )
    session.add(link)
    session.commit()
    session.refresh(link)
    return ShotReferenceOut.from_link(link, ReferenceOut.from_asset(asset))


@router.delete(
    "/shots/{shot_id}/references/{link_id}", status_code=status.HTTP_204_NO_CONTENT
)
def detach_shot_reference(
    shot_id: uuid.UUID,
    link_id: uuid.UUID,
    session: Session = Depends(get_session),
) -> None:
    require_shot(session, shot_id)
    link = session.get(ShotReference, link_id)
    if link is None or link.shot_id != shot_id:
        raise HTTPException(status_code=404, detail="shot reference not found")
    session.delete(link)
    session.commit()


@router.get("/shots/{shot_id}/attempts", response_model=list[AttemptOut])
def list_attempts(
    shot_id: uuid.UUID, session: Session = Depends(get_session)
) -> list[AttemptOut]:
    require_shot(session, shot_id)
    return attempt_outs(session, shot_id)


def _require_video_attempt(
    session: Session, shot: Shot, attempt_id: uuid.UUID
) -> RenderAttempt:
    """Ревью касается только завершённой видео-попытки этого шота."""

    attempt = session.get(RenderAttempt, attempt_id)
    if attempt is None or attempt.shot_id != shot.id:
        raise HTTPException(status_code=404, detail="render attempt not found")
    if attempt.kind != "video":
        raise HTTPException(status_code=409, detail="attempt is not a video attempt")
    if attempt.status != "completed":
        raise HTTPException(status_code=409, detail="attempt is not completed")
    return attempt


def _require_attempt_artifact(session: Session, attempt: RenderAttempt) -> Artifact:
    artifact = session.scalar(
        select(Artifact)
        .where(Artifact.attempt_id == attempt.id)
        .order_by(Artifact.created_at.desc())
        .limit(1)
    )
    if artifact is None:
        raise HTTPException(status_code=409, detail="attempt artifact is missing")
    return artifact


def _is_preview_attempt(session: Session, attempt: RenderAttempt) -> bool:
    """Preview-попытка (WP-THERMAL-03/T-07) не может стать финальным роликом.

    Флаг пишется в `render_attempts.parameters` при claim и дублируется в payload
    job, поэтому проверка не зависит от того, что прислал воркер.
    """

    if isinstance(attempt.parameters, dict) and attempt.parameters.get("preview"):
        return True
    if attempt.job_id is None:
        return False
    job = session.get(Job, attempt.job_id)
    return bool(job is not None and (job.payload or {}).get("preview"))


@router.post(
    "/shots/{shot_id}/attempts/{attempt_id}/approve", response_model=ShotSummary
)
def approve_attempt(
    shot_id: uuid.UUID,
    attempt_id: uuid.UUID,
    session: Session = Depends(get_session),
) -> ShotSummary:
    """Утверждает видео-попытку: единственный писатель `approved_attempt_id`.

    Не меняет стартовый кадр (S9): `start_keyframe_*` пишет только promote-keyframe.
    Preview-попытку утвердить нельзя: она короче production и не является финалом.
    """

    shot = _lock_shot(session, shot_id)
    attempt = _require_video_attempt(session, shot, attempt_id)
    if _is_preview_attempt(session, attempt):
        raise HTTPException(
            status_code=409, detail={"error": "preview_cannot_be_approved"}
        )
    parameters = attempt.parameters if isinstance(attempt.parameters, dict) else {}
    if parameters.get("experimental") is True or parameters.get("mode") in {
        "mouth_animation",
        "mouth_animation_mvp",
        "pillow_mouth_v2",
        "viseme_frame_blend_v1",
    }:
        raise HTTPException(
            status_code=409, detail={"error": "experimental_cannot_be_approved"}
        )
    _require_attempt_artifact(session, attempt)
    project_id = shot_project_id(session, shot)
    if shot.approved_attempt_id == attempt.id and shot.status == "approved":
        return ShotSummary.from_shot(shot, project_id)

    shot.approved_attempt_id = attempt.id
    shot.status = "approved"
    session.commit()
    session.refresh(shot)
    return ShotSummary.from_shot(shot, project_id)


@router.post(
    "/shots/{shot_id}/attempts/{attempt_id}/reject", response_model=ShotSummary
)
def reject_attempt(
    shot_id: uuid.UUID,
    attempt_id: uuid.UUID,
    session: Session = Depends(get_session),
) -> ShotSummary:
    """Отклоняет видео-попытку, не удаляя артефакт и историю.

    Если отклоняется ранее утверждённая попытка, указатель снимается: статус шота
    не должен говорить `approved` без утверждённого результата.
    """

    shot = _lock_shot(session, shot_id)
    attempt = _require_video_attempt(session, shot, attempt_id)
    project_id = shot_project_id(session, shot)
    changed = False
    if shot.approved_attempt_id == attempt.id:
        shot.approved_attempt_id = None
        changed = True
    if shot.status != "changes_requested":
        shot.status = "changes_requested"
        changed = True
    if changed:
        session.commit()
        session.refresh(shot)
    return ShotSummary.from_shot(shot, project_id)


def _keyframe_parameters(
    session: Session, composition: ShotComposition
) -> dict[str, object]:
    parameters: dict[str, object] = {
        "composition_id": str(composition.id),
        "composition_revision": composition.revision,
    }
    if composition.source_plan_id is not None:
        plan = session.get(VisualScenePlan, composition.source_plan_id)
        if plan is not None:
            # Проверяемое происхождение: artifact → attempt → composition → plan.
            parameters["visual_plan_id"] = str(plan.id)
            parameters["visual_plan_revision"] = plan.revision
    return parameters


REFERENCE_KEYFRAME_WORKFLOW = "approved-reference-v1"


def _existing_reference_keyframe(
    session: Session, shot_id: uuid.UUID, asset_id: uuid.UUID
) -> Artifact | None:
    """Идемпотентность: та же approved-ссылка не создаёт вторую попытку."""

    attempts = session.scalars(
        select(RenderAttempt)
        .where(
            RenderAttempt.shot_id == shot_id,
            RenderAttempt.kind == "keyframe",
            RenderAttempt.workflow_version == REFERENCE_KEYFRAME_WORKFLOW,
        )
        .order_by(RenderAttempt.created_at)
    )
    for attempt in attempts:
        if (attempt.parameters or {}).get("reference_asset_id") != str(asset_id):
            continue
        artifact = session.scalar(
            select(Artifact)
            .where(Artifact.attempt_id == attempt.id)
            .order_by(Artifact.created_at.desc())
            .limit(1)
        )
        if artifact is not None:
            return artifact
    return None


def _latest_motion_revision(session: Session, shot_id: uuid.UUID) -> PromptRevision | None:
    """Актуальная motion-ревизия шота: единственный источник prompt для job."""

    return session.scalar(
        select(PromptRevision)
        .where(
            PromptRevision.shot_id == shot_id,
            PromptRevision.prompt_type == "motion",
        )
        .order_by(PromptRevision.version.desc())
        .limit(1)
    )


def completed_video_shas(session: Session, shot_id: uuid.UUID) -> set[str]:
    """sha256 готовых видео-артефактов шота: чем может быть «origin» продолжения."""

    return set(
        session.scalars(
            select(Artifact.sha256)
            .join(RenderAttempt, Artifact.attempt_id == RenderAttempt.id)
            .where(
                RenderAttempt.shot_id == shot_id,
                RenderAttempt.status == "completed",
                Artifact.mime_type == "video/mp4",
            )
        )
    )


def _provenance_mismatch(reason: str) -> HTTPException:
    return HTTPException(
        status_code=409,
        detail={"error": "continuation_provenance_mismatch", "reason": reason},
    )


def _origin_shot_id(
    session: Session, shot: Shot, metadata: dict, project_id: uuid.UUID
) -> uuid.UUID:
    """Origin продолжения: шот, чьё готовое видео стало исходником.

    По умолчанию (исторические данные WP-VIDEO-CONTINUATION-02A) origin — сам
    целевой шот. Явный origin обязан принадлежать тому же проекту.
    """

    raw = metadata.get("origin_shot_id")
    if not isinstance(raw, str) or not raw:
        return shot.id
    try:
        origin_id = uuid.UUID(raw)
    except ValueError as error:
        raise _provenance_mismatch("origin_shot_id") from error
    origin = session.get(Shot, origin_id)
    if origin is None or shot_project_id(session, origin) != project_id:
        raise _provenance_mismatch("origin_shot_id")
    return origin_id


def _continuation_provenance(
    session: Session, shot: Shot, asset: ReferenceAsset
) -> dict[str, object] | None:
    """Провенанс кадра, извлечённого из видео (WP-VIDEO-CONTINUATION-03).

    Связь берётся из metadata кадра и перепроверяется по БД: целевой шот
    (куда загружен исходник), origin-шот и sha256 исходного ролика.
    """

    metadata = asset.metadata_json or {}
    raw_source = metadata.get("source_artifact_id")
    if not isinstance(raw_source, str) or not raw_source:
        return None
    try:
        source_id = uuid.UUID(raw_source)
    except ValueError:
        return None
    source = session.get(Artifact, source_id)
    if source is None or source.mime_type != "video/mp4":
        return None
    source_metadata = source.metadata_json or {}
    if source_metadata.get("shot_id") != str(shot.id):
        raise _provenance_mismatch("source_artifact_shot")
    project_id = shot_project_id(session, shot)
    origin_id = _origin_shot_id(session, shot, metadata, project_id)
    if origin_id != shot.id and source.sha256 not in completed_video_shas(
        session, origin_id
    ):
        raise _provenance_mismatch("origin_source_sha256")
    revision = _latest_motion_revision(session, shot.id)
    return {
        "origin_shot_id": str(origin_id),
        "target_shot_id": str(shot.id),
        # Устаревший ключ WP-VIDEO-CONTINUATION-02: равен target_shot_id.
        "source_shot_id": str(shot.id),
        "source_artifact_id": str(source.id),
        "source_sha256": source.sha256,
        "frame_reference_id": str(asset.id),
        "frame_sha256": asset.sha256,
        "position": metadata.get("position"),
        "time_s": metadata.get("time_s"),
        "source_duration_s": metadata.get("source_duration_s"),
        "prompt_revision_id": str(revision.id) if revision is not None else None,
        "prompt_revision_version": revision.version if revision is not None else None,
    }


def _verify_continuation_payload(
    session: Session, shot: Shot, continuation: object
) -> None:
    """Перепроверка провенанса перед постановкой рендера (WPC-03).

    Job собирается сервером, но ссылки могли устареть или быть подменены в БД:
    исходник, кадр и origin сверяются по sha256 до создания job.
    """

    if not isinstance(continuation, dict):
        return
    project_id = shot_project_id(session, shot)

    raw_source = continuation.get("source_artifact_id")
    try:
        source_id = uuid.UUID(str(raw_source)) if raw_source else None
    except ValueError as error:
        raise _provenance_mismatch("source_artifact_id") from error
    source = session.get(Artifact, source_id) if source_id is not None else None
    if source is None or source.mime_type != "video/mp4":
        raise _provenance_mismatch("source_artifact_missing")
    if (source.metadata_json or {}).get("shot_id") != str(shot.id):
        raise _provenance_mismatch("source_artifact_shot")
    if continuation.get("source_sha256") != source.sha256:
        raise _provenance_mismatch("source_sha256")

    raw_frame = continuation.get("frame_reference_id")
    try:
        frame_id = uuid.UUID(str(raw_frame)) if raw_frame else None
    except ValueError as error:
        raise _provenance_mismatch("frame_reference_id") from error
    frame = session.get(ReferenceAsset, frame_id) if frame_id is not None else None
    if frame is None or frame.project_id != project_id:
        raise _provenance_mismatch("frame_reference_missing")
    if continuation.get("frame_sha256") != frame.sha256:
        raise _provenance_mismatch("frame_sha256")

    raw_origin = continuation.get("origin_shot_id") or str(shot.id)
    try:
        origin_id = uuid.UUID(str(raw_origin))
    except ValueError as error:
        raise _provenance_mismatch("origin_shot_id") from error
    origin = session.get(Shot, origin_id)
    if origin is None or shot_project_id(session, origin) != project_id:
        raise _provenance_mismatch("origin_shot_id")
    if origin_id != shot.id and source.sha256 not in completed_video_shas(
        session, origin_id
    ):
        raise _provenance_mismatch("origin_source_sha256")


def _keyframe_from_reference(
    session: Session, shot: Shot, asset_id: uuid.UUID, store: BlobStore
) -> KeyframeOut:
    """Стартовый кадр из утверждённого референса — без генерации изображения.

    Назначение кадра по-прежнему делает только `promote-keyframe`.
    """

    asset = session.get(ReferenceAsset, asset_id)
    if asset is None or asset.project_id != shot_project_id(session, shot):
        raise HTTPException(status_code=404, detail="reference asset not found")
    if asset.mime_type is None or not asset.mime_type.startswith("image/"):
        raise HTTPException(status_code=409, detail="reference asset is not an image")
    if (asset.metadata_json or {}).get("multi_view") is True:
        raise HTTPException(
            status_code=409,
            detail="multi-view reference cannot be used as a start frame",
        )
    if asset.status != "approved":
        raise HTTPException(status_code=409, detail="reference asset must be approved")
    if not store.exists(asset.storage_key):
        raise HTTPException(status_code=409, detail="reference asset file is missing")
    stored_path = store.resolve(asset.storage_key)
    if sha256_file(stored_path) != asset.sha256:
        raise HTTPException(
            status_code=409, detail="reference asset file sha256 mismatch"
        )

    continuation = _continuation_provenance(session, shot, asset)

    existing = _existing_reference_keyframe(session, shot.id, asset.id)
    if existing is not None:
        return KeyframeOut(
            attempt_id=existing.attempt_id,
            artifact_id=existing.id,
            artifact_content_url=f"/api/artifacts/{existing.id}/content",
            composition_revision=None,
            status="completed",
        )

    attempt = RenderAttempt(
        shot_id=shot.id,
        kind="keyframe",
        status="completed",
        input_artifact_ids=(
            [continuation["source_artifact_id"]] if continuation is not None else []
        ),
        workflow_version=REFERENCE_KEYFRAME_WORKFLOW,
        parameters={
            "reference_asset_id": str(asset.id),
            "reference_sha256": asset.sha256,
            "reference_original_name": (asset.metadata_json or {}).get("original_name"),
            "source": (
                "continuation_frame" if continuation is not None else "approved_reference"
            ),
            **({"continuation": continuation} if continuation is not None else {}),
        },
    )
    session.add(attempt)
    session.flush()
    artifact = Artifact(
        attempt_id=attempt.id,
        source="attempt",
        kind="keyframe",
        storage_key=asset.storage_key,
        sha256=asset.sha256,
        bytes=stored_path.stat().st_size,
        mime_type=asset.mime_type,
    )
    session.add(artifact)
    session.commit()
    session.refresh(attempt)
    session.refresh(artifact)
    return KeyframeOut(
        attempt_id=attempt.id,
        artifact_id=artifact.id,
        artifact_content_url=f"/api/artifacts/{artifact.id}/content",
        composition_revision=None,
        status=attempt.status,
    )


@router.post(
    "/shots/{shot_id}/keyframe",
    response_model=KeyframeOut,
    status_code=status.HTTP_201_CREATED,
)
def create_keyframe(
    shot_id: uuid.UUID,
    payload: KeyframeCreate,
    session: Session = Depends(get_session),
    store: BlobStore = Depends(get_store),
) -> KeyframeOut:
    shot = require_shot(session, shot_id)
    if payload.reference_asset_id is not None:
        if payload.composition_revision is not None:
            raise HTTPException(
                status_code=422,
                detail="specify either composition_revision or reference_asset_id",
            )
        return _keyframe_from_reference(session, shot, payload.reference_asset_id, store)
    statement = select(ShotComposition).where(ShotComposition.shot_id == shot.id)
    if payload.composition_revision is not None:
        composition = session.scalar(
            statement.where(ShotComposition.revision == payload.composition_revision)
        )
        if composition is None:
            raise HTTPException(status_code=404, detail="composition revision not found")
    else:
        composition = session.scalar(
            statement.order_by(ShotComposition.revision.desc()).limit(1)
        )
        if composition is None:
            raise HTTPException(
                status_code=409, detail="shot has no composition revisions"
            )

    if composition.status != "approved":
        raise HTTPException(
            status_code=409, detail="composition revision must be approved"
        )
    if composition.preview_artifact_id is None:
        raise HTTPException(
            status_code=409, detail="composition revision has no rendered preview"
        )
    preview = session.get(Artifact, composition.preview_artifact_id)
    if preview is None:
        raise HTTPException(status_code=409, detail="composition preview artifact is missing")

    attempt = RenderAttempt(
        shot_id=shot.id,
        kind="keyframe",
        status="completed",
        input_artifact_ids=[str(preview.id)],
        workflow_version="composition-v1",
        parameters=_keyframe_parameters(session, composition),
    )
    session.add(attempt)
    session.flush()
    artifact = Artifact(
        attempt_id=attempt.id,
        source="attempt",
        kind="keyframe",
        storage_key=preview.storage_key,
        sha256=preview.sha256,
        bytes=preview.bytes,
        mime_type=preview.mime_type,
    )
    session.add(artifact)
    session.commit()
    session.refresh(attempt)
    session.refresh(artifact)
    return KeyframeOut(
        attempt_id=attempt.id,
        artifact_id=artifact.id,
        artifact_content_url=f"/api/artifacts/{artifact.id}/content",
        composition_revision=composition.revision,
        status=attempt.status,
    )


@router.post(
    "/shots/{shot_id}/attempts/{attempt_id}/promote-keyframe",
    response_model=ShotSummary,
)
def promote_keyframe(
    shot_id: uuid.UUID,
    attempt_id: uuid.UUID,
    session: Session = Depends(get_session),
) -> ShotSummary:
    shot = require_shot(session, shot_id)
    attempt = session.get(RenderAttempt, attempt_id)
    if attempt is None or attempt.shot_id != shot.id:
        raise HTTPException(status_code=404, detail="render attempt not found")
    if attempt.kind != "keyframe":
        raise HTTPException(status_code=409, detail="attempt is not a keyframe attempt")
    if attempt.status != "completed":
        raise HTTPException(status_code=409, detail="attempt is not completed")
    if (attempt.parameters or {}).get("keyframe_role") == END_KEYFRAME_ROLE:
        # §4.38: конечный кадр — якорь рендера, а не стартовый кадр шота.
        raise HTTPException(status_code=409, detail={"error": "end_keyframe_cannot_be_start"})

    artifact = session.scalar(
        select(Artifact)
        .where(Artifact.attempt_id == attempt.id)
        .order_by(Artifact.created_at.desc())
        .limit(1)
    )
    if artifact is None:
        raise HTTPException(status_code=409, detail="keyframe artifact is missing")

    project_id = shot_project_id(session, shot)
    if (
        shot.start_keyframe_artifact_id == artifact.id
        and shot.start_keyframe_attempt_id == attempt.id
    ):
        return ShotSummary.from_shot(shot, project_id)

    shot.start_keyframe_artifact_id = artifact.id
    shot.start_keyframe_attempt_id = attempt.id
    session.commit()
    session.refresh(shot)
    return ShotSummary.from_shot(shot, project_id)


def _continuation_payload(session: Session, shot: Shot) -> dict[str, object] | None:
    """Провенанс продолжения из утверждённого стартового кадра."""

    if shot.start_keyframe_attempt_id is None:
        return None
    attempt = session.get(RenderAttempt, shot.start_keyframe_attempt_id)
    continuation = (attempt.parameters or {}).get("continuation") if attempt else None
    return continuation if isinstance(continuation, dict) else None


def _a2v_audio_payload(
    session: Session, shot: Shot, start_s: float
) -> dict[str, object]:
    """§4.36: отрезок звука проекта для a2v-рендера (трек проекта, с `start_s`)."""

    project = session.get(Project, shot_project_id(session, shot))
    artifact_id = project.audio_artifact_id if project is not None else None
    artifact = session.get(Artifact, artifact_id) if artifact_id is not None else None
    if artifact is None:
        raise HTTPException(
            status_code=409,
            detail={"error": "missing_project_audio", "message": "project audio is not set"},
        )
    return {"artifact_id": str(artifact.id), "sha256": artifact.sha256, "start_s": float(start_s)}


def _blockout_payload(
    session: Session, shot: Shot, attempt_id: uuid.UUID, strength: float, frames: int, fps: float,
    preview: bool,
) -> tuple[dict[str, object], tuple[int, int]]:
    """§4.37: глубина черновика Blender как управляющее видео и размер кадра."""

    attempt = session.get(RenderAttempt, attempt_id)
    if (
        attempt is None
        or attempt.shot_id != shot.id
        or attempt.workflow_version != BLOCKOUT_WORKFLOW_VERSION
    ):
        raise HTTPException(status_code=404, detail="blockout not found")
    data = attempt.parameters or {}
    # Preview берёт начало черновика, полный рендер обязан совпасть с ним целиком.
    fits = frames <= data["frames"] if preview else frames == data["frames"]
    if not fits or fps != data["fps"]:
        raise HTTPException(
            status_code=409,
            detail={
                "error": "blockout_outdated",
                "message": "длина или FPS шота изменились: отрендери черновик заново",
            },
        )
    artifact = session.get(Artifact, uuid.UUID(str(data["depth_artifact_id"])))
    if artifact is None:
        raise HTTPException(status_code=409, detail="blockout depth is missing")
    control: dict[str, object] = {
        "artifact_id": str(artifact.id),
        "sha256": artifact.sha256,
        "type": "depth",
        "strength": strength,
        "blockout_attempt_id": str(attempt.id),
    }
    return control, (data["width"], data["height"])


END_KEYFRAME_ROLE = "end"


def _end_keyframe_payload(
    session: Session, shot: Shot, attempt_id: uuid.UUID, strength: float
) -> dict[str, object]:
    """§4.38: конечный кадр шота — второй якорь LTX на последнем кадре видео."""

    attempt = session.get(RenderAttempt, attempt_id)
    if (
        attempt is None
        or attempt.shot_id != shot.id
        or attempt.kind != "keyframe"
        or (attempt.parameters or {}).get("keyframe_role") != END_KEYFRAME_ROLE
    ):
        raise HTTPException(status_code=404, detail="end keyframe not found")
    if attempt.status != "completed":
        raise HTTPException(status_code=409, detail="end keyframe is not completed")
    artifact = session.scalar(
        select(Artifact)
        .where(Artifact.attempt_id == attempt.id)
        .order_by(Artifact.created_at.desc())
        .limit(1)
    )
    if artifact is None:
        raise HTTPException(status_code=409, detail="end keyframe artifact is missing")
    return {
        "artifact_id": str(artifact.id),
        "sha256": artifact.sha256,
        "attempt_id": str(attempt.id),
        "strength": strength,
    }


def _ref_keyframe_video_size(session: Session, shot: Shot) -> tuple[int, int] | None:
    """Размер видео из стартового кадра, собранного по референсам (§4.35)."""

    if shot.start_keyframe_attempt_id is None:
        return None
    attempt = session.get(RenderAttempt, shot.start_keyframe_attempt_id)
    parameters = (attempt.parameters or {}) if attempt is not None else {}
    if parameters.get("source") != "ref_keyframe":
        return None
    width, height = parameters.get("video_width"), parameters.get("video_height")
    if (
        isinstance(width, int)
        and isinstance(height, int)
        and not isinstance(width, bool)
        and not isinstance(height, bool)
        and width > 0
        and height > 0
    ):
        return width, height
    return None


def _queued_out(job: Job, shot: Shot) -> RenderQueuedOut:
    payload = job.payload or {}
    raw = payload.get("start_keyframe_artifact_id")
    artifact_id = uuid.UUID(str(raw)) if raw else shot.start_keyframe_artifact_id
    continuation = payload.get("continuation")
    origin_shot_id: uuid.UUID | None = None
    if isinstance(continuation, dict):
        raw_origin = continuation.get("origin_shot_id")
        if isinstance(raw_origin, str) and raw_origin:
            try:
                origin_shot_id = uuid.UUID(raw_origin)
            except ValueError:
                origin_shot_id = None
    raw_version = payload.get("prompt_revision_version")
    return RenderQueuedOut(
        job_id=job.id,
        status=job.status,
        shot_id=shot.id,
        start_keyframe_artifact_id=artifact_id,
        preview=bool(payload.get("preview")),
        seed=payload.get("seed"),
        prompt_revision_id=(
            uuid.UUID(str(payload["prompt_revision_id"]))
            if payload.get("prompt_revision_id")
            else None
        ),
        prompt_revision_version=raw_version if isinstance(raw_version, int) else None,
        origin_shot_id=origin_shot_id,
        target_shot_id=shot.id,
    )


# WP-THERMAL-03 (T-07): preview — короткая облегчённая попытка (73 кадра ≈ 3.04 с
# при 24 fps) в том же разрешении, с тем же seed и workflow. Разрешение, FPS,
# число кадров production-шота не меняются.
PREVIEW_FRAMES = 73


def build_render_payload(
    session: Session,
    shot: Shot,
    *,
    seed: int | None = None,
    preview: bool = False,
    render_profile: str | None = None,
    series_run_id: uuid.UUID | None = None,
    series_order: int | None = None,
    audio_start_s: float | None = None,
    blockout_attempt_id: uuid.UUID | None = None,
    blockout_strength: float = 1.0,
    end_keyframe_attempt_id: uuid.UUID | None = None,
    end_keyframe_strength: float = 0.9,
) -> dict[str, object]:
    """Единый immutable payload для ручного render и series_next (A-02/A-03).

    Все входы фиксируются здесь; claim больше не читает текущую ревизию.
    Для legacy jobs без snapshot worker использует fallback с маркером.
    """

    if shot.start_keyframe_artifact_id is None:
        raise HTTPException(
            status_code=409,
            detail={"error": "missing_start_frame", "message": "start keyframe is not approved"},
        )
    artifact = session.get(Artifact, shot.start_keyframe_artifact_id)
    if artifact is None:
        raise HTTPException(
            status_code=409,
            detail={"error": "missing_start_frame", "message": "start keyframe artifact is missing"},
        )
    revision = current_motion_revision(session, shot)
    if revision is None or not revision.prompt.strip():
        raise HTTPException(
            status_code=409,
            detail={"error": "missing_prompt", "message": "motion prompt is missing"},
        )
    if seed is None:
        seed = secrets.randbelow(2**31)
    if not isinstance(seed, int) or isinstance(seed, bool) or not (0 <= seed <= 2**31 - 1):
        raise HTTPException(status_code=422, detail="seed must be in 0..2**31-1")

    fps = float(shot.timeline_fps) if shot.timeline_fps is not None else 24.0
    frames = PREVIEW_FRAMES if preview else (shot.target_duration_frames or 73)
    if frames <= 0 or fps <= 0:
        raise HTTPException(status_code=409, detail="shot has invalid frames/fps")
    shot_key = (revision.parameters_json or {}).get("shot_key")
    if not isinstance(shot_key, str) or not shot_key:
        shot_key = f"shot-{shot.sequence_no}"
    payload: dict[str, object] = {
        "shot_id": str(shot.id),
        "start_keyframe_artifact_id": str(artifact.id),
        "start_image_sha256": artifact.sha256,
        "prompt": revision.prompt,
        "prompt_revision_id": str(revision.id),
        "prompt_revision_version": revision.version,
        "prompt_sha256": hashlib.sha256(revision.prompt.encode("utf-8")).hexdigest(),
        "shot_key": shot_key,
        "seed": seed,
        "frames": int(frames),
        "fps": fps,
        "queued_at": datetime.now(timezone.utc).isoformat(),
        "provenance": "snapshot_v1",
    }
    if preview:
        payload["preview"] = True
    if render_profile is not None:
        payload["render_profile"] = render_profile
    if series_run_id is not None:
        payload["series_run_id"] = str(series_run_id)
    if series_order is not None:
        payload["series_order"] = series_order
    if audio_start_s is not None:
        payload["audio"] = _a2v_audio_payload(session, shot, audio_start_s)
    video_size = _ref_keyframe_video_size(session, shot)
    if video_size is not None:
        # §4.35: кадр по референсам задаёт размер видео (иначе — пресет воркера).
        payload["width"], payload["height"] = video_size
    if blockout_attempt_id is not None:
        payload["control"], (payload["width"], payload["height"]) = _blockout_payload(
            session, shot, blockout_attempt_id, blockout_strength, int(frames), fps, preview
        )
    if end_keyframe_attempt_id is not None:
        if audio_start_s is not None:
            raise HTTPException(
                status_code=409,
                detail={"error": "end_keyframe_with_audio", "message": "a2v не берёт конечный кадр"},
            )
        payload["end_keyframe"] = _end_keyframe_payload(
            session, shot, end_keyframe_attempt_id, end_keyframe_strength
        )
    continuation = _continuation_payload(session, shot)
    if continuation is not None:
        _verify_continuation_payload(session, shot, continuation)
        continuation = dict(continuation)
        continuation["prompt_revision_id"] = str(revision.id)
        continuation["prompt_revision_version"] = revision.version
        continuation["prompt_sha256"] = payload["prompt_sha256"]
        payload["continuation"] = continuation
    return payload


@router.post(
    "/shots/{shot_id}/render",
    response_model=RenderQueuedOut,
    status_code=status.HTTP_202_ACCEPTED,
)
def queue_render(
    shot_id: uuid.UUID,
    body: ShotRenderRequest | None = None,
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
    session: Session = Depends(get_session),
) -> RenderQueuedOut:
    shot = require_shot(session, shot_id)
    preview = bool(body.preview) if body is not None else False
    seed = body.seed if body is not None else None
    render_profile = body.render_profile if body is not None else None
    audio_start_s = body.audio_start_s if body is not None else None
    blockout_attempt_id = body.blockout_attempt_id if body is not None else None
    end_keyframe_attempt_id = body.end_keyframe_attempt_id if body is not None else None

    key: str | None = None
    if idempotency_key is not None:
        key = idempotency_key.strip()
        if not key or len(key) > 200:
            raise HTTPException(
                status_code=422, detail="Idempotency-Key must be 1..200 characters"
            )
        existing = session.scalar(select(Job).where(Job.idempotency_key == key))
        if existing is not None:
            if existing.shot_id != shot.id:
                raise HTTPException(
                    status_code=409, detail="idempotency key belongs to another shot"
                )
            existing_payload = existing.payload or {}
            if bool(existing_payload.get("preview")) != preview:
                raise HTTPException(
                    status_code=409,
                    detail={"error": "idempotency_key_conflict", "field": "preview"},
                )
            existing_seed = existing_payload.get("seed")
            if seed is not None and existing_seed is not None and existing_seed != seed:
                raise HTTPException(
                    status_code=409,
                    detail={"error": "idempotency_key_conflict", "field": "seed"},
                )
            if render_profile is not None and existing_payload.get("render_profile") != render_profile:
                raise HTTPException(
                    status_code=409,
                    detail={"error": "idempotency_key_conflict", "field": "render_profile"},
                )
            existing_control = existing_payload.get("control") or {}
            if blockout_attempt_id is not None and existing_control.get(
                "blockout_attempt_id"
            ) != str(blockout_attempt_id):
                raise HTTPException(
                    status_code=409,
                    detail={"error": "idempotency_key_conflict", "field": "blockout_attempt_id"},
                )
            existing_end = existing_payload.get("end_keyframe") or {}
            if end_keyframe_attempt_id is not None and existing_end.get(
                "attempt_id"
            ) != str(end_keyframe_attempt_id):
                raise HTTPException(
                    status_code=409,
                    detail={"error": "idempotency_key_conflict", "field": "end_keyframe_attempt_id"},
                )
            return _queued_out(existing, shot)

    active = session.scalar(
        select(Job).where(
            Job.shot_id == shot.id,
            Job.kind == "render_video",
            Job.status.in_(ACTIVE_JOB_STATUSES),
        )
    )
    if active is not None:
        raise HTTPException(
            status_code=409,
            detail={"error": "render_already_active", "job_id": str(active.id)},
        )

    job_payload = build_render_payload(
        session,
        shot,
        seed=seed,
        preview=preview,
        render_profile=render_profile,
        audio_start_s=audio_start_s,
        blockout_attempt_id=blockout_attempt_id,
        blockout_strength=body.blockout_strength if body is not None else 1.0,
        end_keyframe_attempt_id=end_keyframe_attempt_id,
        end_keyframe_strength=body.end_keyframe_strength if body is not None else 0.9,
    )
    job = Job(
        kind="render_video",
        shot_id=shot.id,
        status="pending",
        idempotency_key=key,
        payload=job_payload,
    )
    session.add(job)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if key is not None:
            existing = session.scalar(select(Job).where(Job.idempotency_key == key))
            if existing is not None and existing.shot_id == shot.id:
                return _queued_out(existing, shot)
        raise HTTPException(
            status_code=409, detail="render is already queued for this shot"
        ) from error
    session.refresh(job)
    return _queued_out(job, shot)
