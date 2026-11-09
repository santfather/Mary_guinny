"""STAGE 1 (S-07): проверки принадлежности артефакта проекту.

Артефакты content-addressed и могут быть загружены без project_id. Такой
«бесхозный» upload разрешено использовать в проекте, но артефакт, уже
привязанный к другому проекту/плану/сцене, отклоняется.
"""

from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models import (
    Artifact,
    ProductionPlan,
    Project,
    RenderAttempt,
    Scene,
    Shot,
    ShotComposition,
)


def _uuid(value: object) -> uuid.UUID | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        return uuid.UUID(value)
    except ValueError:
        return None


def artifact_project_ids(session: Session, artifact: Artifact) -> set[uuid.UUID]:
    """Все проекты, к которым артефакт уже явно привязан."""

    owners: set[uuid.UUID] = set()
    metadata = artifact.metadata_json or {}
    meta_project = _uuid(metadata.get("project_id"))
    if meta_project is not None:
        owners.add(meta_project)

    if artifact.attempt_id is not None:
        attempt = session.get(RenderAttempt, artifact.attempt_id)
        if attempt is not None:
            shot = session.get(Shot, attempt.shot_id)
            if shot is not None:
                scene = session.get(Scene, shot.scene_id)
                if scene is not None:
                    owners.add(scene.project_id)

    if artifact.shot_composition_id is not None:
        composition = session.get(ShotComposition, artifact.shot_composition_id)
        if composition is not None:
            owners.add(composition.project_id)

    for project_id in session.scalars(
        select(Project.id).where(Project.audio_artifact_id == artifact.id)
    ):
        owners.add(project_id)
    for project_id in session.scalars(
        select(ProductionPlan.project_id).where(
            ProductionPlan.audio_artifact_id == artifact.id
        )
    ):
        owners.add(project_id)
    for project_id in session.scalars(
        select(Scene.project_id).where(Scene.audio_artifact_id == artifact.id)
    ):
        owners.add(project_id)
    return owners


def artifact_allowed_in_project(
    session: Session, artifact: Artifact, project_id: uuid.UUID
) -> bool:
    """True, если артефакт бесхозный или уже принадлежит этому проекту."""

    owners = artifact_project_ids(session, artifact)
    return not owners or owners == {project_id}
