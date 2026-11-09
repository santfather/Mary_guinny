"""STAGE 1 (S-07): project-scope проверки для UUID-ресурсов."""

from __future__ import annotations

import json
import uuid

import pytest
from fastapi import HTTPException
from sqlalchemy import Connection, text
from sqlalchemy.orm import Session

from app.api.exports import _audio_artifact
from app.api.scope import artifact_allowed_in_project, artifact_project_ids
from app.models import Artifact


def _audio_artifact_row(
    conn: Connection, *, project_id: uuid.UUID | None = None
) -> uuid.UUID:
    value = uuid.uuid4()
    metadata = {"project_id": str(project_id)} if project_id is not None else {}
    conn.execute(
        text(
            "INSERT INTO artifacts"
            " (id, source, kind, storage_key, sha256, bytes, mime_type, metadata)"
            " VALUES (:id, 'upload', 'project_audio', :key, :sha, 10, 'audio/mpeg',"
            " CAST(:meta AS jsonb))"
        ),
        {
            "id": value,
            "key": f"blobs/{value.hex[:2]}/{value.hex}.mp3",
            "sha": uuid.uuid4().hex + uuid.uuid4().hex,
            "meta": json.dumps(metadata),
        },
    )
    return value


def test_artifact_scope_helpers(
    conn: Connection, project_id, second_project_id
) -> None:
    with Session(bind=conn) as session:
        scoped = _audio_artifact_row(conn, project_id=second_project_id)
        artifact = session.get(Artifact, scoped)
        assert artifact is not None
        assert artifact_project_ids(session, artifact) == {second_project_id}
        assert artifact_allowed_in_project(session, artifact, second_project_id)
        assert not artifact_allowed_in_project(session, artifact, project_id)

        with pytest.raises(HTTPException) as error:
            _audio_artifact(session, project_id, scoped)
        assert error.value.status_code == 404

        unscoped = _audio_artifact_row(conn)
        artifact = session.get(Artifact, unscoped)
        assert artifact is not None
        assert artifact_project_ids(session, artifact) == set()
        assert artifact_allowed_in_project(session, artifact, project_id)


def test_reference_review_rejects_wrong_project(
    api_client, conn: Connection, project_id, second_project_id, make_reference
) -> None:
    asset_id = make_reference(project_id=second_project_id, status="draft")

    wrong = api_client.post(
        f"/api/reference-assets/{asset_id}/approve",
        params={"project_id": str(project_id)},
    )
    assert wrong.status_code == 404

    ok = api_client.post(
        f"/api/reference-assets/{asset_id}/approve",
        params={"project_id": str(second_project_id)},
    )
    assert ok.status_code == 200
    assert ok.json()["project_id"] == str(second_project_id)

    wrong_patch = api_client.patch(
        f"/api/reference-assets/{asset_id}",
        params={"project_id": str(project_id)},
        json={"role": "primary"},
    )
    assert wrong_patch.status_code == 404


def test_project_audio_attach_rejects_other_project(
    api_client, conn: Connection, project_id
) -> None:
    other_artifact = _audio_artifact_row(conn, project_id=uuid.uuid4())
    response = api_client.post(
        f"/api/projects/{project_id}/audio",
        json={"artifact_id": str(other_artifact)},
    )
    assert response.status_code == 404


def test_jobs_project_filter(
    api_client,
    conn: Connection,
    project_id,
    second_project_id,
    scene_id,
    make_scene,
    make_shot,
) -> None:
    other_scene = make_scene(project_id=second_project_id, sequence_no=1)
    first_shot = make_shot(scene_id=scene_id, sequence_no=1)
    second_shot = make_shot(scene_id=other_scene, sequence_no=1)
    first_job = uuid.uuid4()
    second_job = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO jobs (id, kind, shot_id, status)"
            " VALUES (:id, 'render_video', :shot, 'failed')"
        ),
        {"id": first_job, "shot": first_shot},
    )
    conn.execute(
        text(
            "INSERT INTO jobs (id, kind, shot_id, status)"
            " VALUES (:id, 'render_video', :shot, 'failed')"
        ),
        {"id": second_job, "shot": second_shot},
    )

    filtered = api_client.get(
        "/api/jobs", params={"project_id": str(project_id)}
    )
    assert filtered.status_code == 200
    assert [item["id"] for item in filtered.json()] == [str(first_job)]

    assert (
        api_client.get(
            f"/api/jobs/{second_job}", params={"project_id": str(project_id)}
        ).status_code
        == 404
    )
    assert (
        api_client.get(
            f"/api/jobs/{second_job}", params={"project_id": str(second_project_id)}
        ).status_code
        == 200
    )
