"""STAGE 3.1: project/character/scene/shot/prompt lifecycle без GPU."""

from __future__ import annotations

import uuid

from sqlalchemy import Connection, text


def test_project_character_scene_shot_prompt_lifecycle(
    api_client, conn: Connection
) -> None:
    project = api_client.post("/api/projects", json={"title": "Stage 3 Project"})
    assert project.status_code == 201, project.text
    project_id = project.json()["id"]
    updated = api_client.patch(
        f"/api/projects/{project_id}", json={"title": "Stage 3 Renamed", "status": "active"}
    )
    assert updated.status_code == 200
    assert updated.json()["title"] == "Stage 3 Renamed"
    assert updated.json()["status"] == "active"

    character = api_client.post(
        f"/api/projects/{project_id}/characters",
        json={"name": "Stage Cat", "kind": "cat", "description": "new"},
    )
    assert character.status_code == 201, character.text
    character_id = character.json()["id"]
    assert character.json()["slug"] == "stage-cat"
    changed = api_client.patch(
        f"/api/characters/{character_id}", json={"name": "Stage Cat 2", "kind": "other"}
    )
    assert changed.status_code == 200
    assert changed.json()["name"] == "Stage Cat 2"

    scene = api_client.post(
        f"/api/projects/{project_id}/scenes", json={"title": "Scene One"}
    )
    assert scene.status_code == 201
    scene_id = scene.json()["id"]
    shot = api_client.post(
        f"/api/scenes/{scene_id}/shots",
        json={"target_duration_frames": 193, "timeline_fps": 30},
    )
    assert shot.status_code == 201
    shot_id = shot.json()["id"]
    assert shot.json()["target_duration_frames"] == 193
    assert shot.json()["timeline_fps"] == 30.0
    patched_shot = api_client.patch(
        f"/api/shots/{shot_id}",
        json={"target_duration_frames": 241, "timeline_fps": 24},
    )
    assert patched_shot.status_code == 200
    assert patched_shot.json()["target_duration_frames"] == 241

    prompt = api_client.post(
        f"/api/shots/{shot_id}/prompts",
        json={"prompt": "v1 motion", "parameters": {"shot_key": "S3-01"}},
    )
    assert prompt.status_code == 201, prompt.text
    assert prompt.json()["version"] == 1
    assert prompt.json()["current"] is True
    second = api_client.post(
        f"/api/shots/{shot_id}/prompts",
        json={"prompt": "v2 motion", "negative_prompt": "blur"},
    )
    assert second.status_code == 201
    assert second.json()["version"] == 2

    detail = api_client.get(f"/api/shots/{shot_id}").json()
    assert detail["current_prompt"]["version"] == 2
    assert len(detail["prompt_revisions"]) == 2
    assert detail["render_ready"] is False
    assert "missing_start_frame" in detail["render_blockers"]

    artifact_id = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO artifacts"
            " (id, source, kind, storage_key, sha256, bytes, mime_type)"
            " VALUES (:id, 'upload', 'keyframe', :key, :sha, 1, 'image/png')"
        ),
        {
            "id": artifact_id,
            "key": f"blobs/{artifact_id.hex}.png",
            "sha": uuid.uuid4().hex + uuid.uuid4().hex,
        },
    )
    conn.execute(
        text("UPDATE shots SET start_keyframe_artifact_id = :a WHERE id = :s"),
        {"a": artifact_id, "s": shot_id},
    )
    detail = api_client.get(f"/api/shots/{shot_id}").json()
    assert detail["render_ready"] is True
    assert detail["render_blockers"] == []


def test_project_scoped_slug_and_empty_prompt(api_client) -> None:
    project = api_client.post("/api/projects", json={"title": "Slug Project"}).json()
    first = api_client.post(
        f"/api/projects/{project['id']}/characters", json={"name": "Same Name"}
    )
    second = api_client.post(
        f"/api/projects/{project['id']}/characters", json={"name": "Same Name"}
    )
    assert first.json()["slug"] == "same-name"
    assert second.json()["slug"] == "same-name-2"

    scene = api_client.post(
        f"/api/projects/{project['id']}/scenes", json={"title": None}
    ).json()
    shot = api_client.post(f"/api/scenes/{scene['id']}/shots", json={}).json()
    empty = api_client.post(f"/api/shots/{shot['id']}/prompts", json={"prompt": "   "})
    assert empty.status_code == 422
