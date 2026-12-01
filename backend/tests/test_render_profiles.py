"""WP-LTX-FAST-01: API profile is immutable in the queued job payload."""

from __future__ import annotations

from sqlalchemy import Connection, text


def test_render_profile_is_frozen_in_job_payload(
    api_client,
    conn: Connection,
    shot_id,
    project_id,
    character_id,
    location_id,
    make_png_reference,
) -> None:
    from test_queue import _approve_keyframe

    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    response = api_client.post(
        f"/api/shots/{shot_id}/render",
        json={"render_profile": "fast", "seed": 7},
    )
    assert response.status_code == 202, response.text
    job_id = response.json()["job_id"]
    payload = conn.execute(
        text("SELECT payload FROM jobs WHERE id = :id"), {"id": job_id}
    ).scalar_one()
    assert payload["render_profile"] == "fast"
    assert payload["seed"] == 7


def test_unknown_render_profile_is_422(
    api_client,
    shot_id,
    project_id,
    character_id,
    location_id,
    make_png_reference,
) -> None:
    from test_queue import _approve_keyframe

    _approve_keyframe(
        api_client, project_id, shot_id, character_id, location_id, make_png_reference
    )
    response = api_client.post(
        f"/api/shots/{shot_id}/render",
        json={"render_profile": "turbo"},
    )
    assert response.status_code == 422


def test_bf16_profile_is_accepted_by_schema() -> None:
    from app.api.shot_schemas import ShotRenderRequest

    assert ShotRenderRequest(render_profile="bf16").render_profile == "bf16"
