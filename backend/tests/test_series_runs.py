"""WP-N4: управляемый последовательный прогон серии.

Проверяется только новый слой `app/api/series_runs.py`: таблицы 0007, конечный
автомат прогона и воркерский `POST /api/worker/series/next`. Тяжёлых рендеров нет:
job создаётся в `pending`, дальше тесты двигают её статус напрямую в БД.
"""

from __future__ import annotations

import json
import uuid

import pytest
from sqlalchemy import Connection, text


@pytest.fixture(autouse=True)
def _no_banners(monkeypatch: pytest.MonkeyPatch) -> None:
    """Баннеры macOS в тестах не нужны и не должны ничего запускать."""

    monkeypatch.setenv("MARY_DISABLE_NOTIFY", "1")


def _token(client) -> dict[str, str]:
    return {"X-Worker-Token": client.app.state.settings.worker_token}


def _make_shot(
    conn: Connection,
    make_shot,
    scene_id: uuid.UUID,
    *,
    sequence_no: int,
    prompt: str | None = "the cat blinks slowly",
    start_frame: bool = True,
    reference_filename: str | None = None,
) -> uuid.UUID:
    """Шот в нужной степени готовности: стартовый кадр и motion-ревизия."""

    shot_id = make_shot(scene_id=scene_id, sequence_no=sequence_no)
    if start_frame:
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
            text("UPDATE shots SET start_keyframe_artifact_id = :artifact WHERE id = :id"),
            {"artifact": artifact_id, "id": shot_id},
        )
    if prompt is not None:
        parameters: dict[str, object] = {"shot_key": f"NLB-{sequence_no:02d}"}
        if reference_filename is not None:
            parameters["reference_filename"] = reference_filename
        conn.execute(
            text(
                "INSERT INTO prompt_revisions (id, shot_id, prompt_type, version, prompt,"
                " parameters_json) VALUES (:id, :shot_id, 'motion', 1, :prompt,"
                " CAST(:parameters AS jsonb))"
            ),
            {
                "id": uuid.uuid4(),
                "shot_id": shot_id,
                "prompt": prompt,
                "parameters": json.dumps(parameters),
            },
        )
    return shot_id


def _create_run(api_client, project_id, body: dict | None = None) -> dict:
    response = api_client.post(
        f"/api/projects/{project_id}/series/runs", json=body or {}
    )
    assert response.status_code == 201, response.text
    return response.json()


def _next(api_client, run_id, worker_name: str = "worker-a") -> dict:
    response = api_client.post(
        "/api/worker/series/next",
        json={"worker_name": worker_name, "run_id": str(run_id)},
        headers=_token(api_client),
    )
    assert response.status_code == 200, response.text
    return response.json()


def _job_status(conn: Connection, job_id: str) -> str:
    return conn.execute(
        text("SELECT status FROM jobs WHERE id = :id"), {"id": job_id}
    ).scalar_one()


def _set_job_status(conn: Connection, job_id: str, status: str) -> None:
    conn.execute(
        text("UPDATE jobs SET status = :status WHERE id = :id"),
        {"status": status, "id": job_id},
    )


def _jobs_for_run(conn: Connection, run_id: str) -> list[str]:
    return [
        row[0]
        for row in conn.execute(
            text(
                "SELECT id::text FROM jobs WHERE payload->>'series_run_id' = :run"
                " ORDER BY created_at"
            ),
            {"run": str(run_id)},
        )
    ]


def test_create_run_splits_ready_and_skipped(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    """Готовые шоты — `pending`, неготовые — `skipped` с причиной из данных."""

    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    _make_shot(conn, make_shot, scene_id, sequence_no=2, start_frame=False)
    _make_shot(conn, make_shot, scene_id, sequence_no=3, prompt=None)
    _make_shot(
        conn,
        make_shot,
        scene_id,
        sequence_no=4,
        reference_filename="missing.png",
    )

    run = _create_run(api_client, project_id)

    assert run["status"] == "draft"
    assert run["total_items"] == 4
    assert run["counts"]["pending"] == 1
    assert run["counts"]["skipped"] == 3
    reasons = {item["shot_sequence_no"]: item["error_code"] for item in run["items"]}
    assert reasons == {
        1: None,
        2: "missing_start_frame",
        3: "missing_prompt",
        4: "missing_reference",
    }


def test_create_run_limits_selection_for_gate(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    """Ворота «один калибровочный / два тестовых шота» — через `shot_orders`."""

    for sequence_no in (1, 2, 3):
        _make_shot(conn, make_shot, scene_id, sequence_no=sequence_no)

    run = _create_run(api_client, project_id, {"shot_orders": [2, 3]})

    assert run["total_items"] == 2
    assert [item["shot_sequence_no"] for item in run["items"]] == [2, 3]

    unknown = api_client.post(
        f"/api/projects/{project_id}/series/runs", json={"shot_orders": [99]}
    )
    assert unknown.status_code == 422
    assert unknown.json()["detail"]["unknown_shot_orders"] == [99]


def test_run_title_is_stored_and_returned(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    """WP-08: имя прогона сохраняется и отдаётся в детали и в списке."""

    _make_shot(conn, make_shot, scene_id, sequence_no=1)

    run = _create_run(api_client, project_id, {"title": "NLB-single"})
    assert run["title"] == "NLB-single"

    listing = api_client.get(f"/api/projects/{project_id}/series/runs").json()
    assert [item["title"] for item in listing] == ["NLB-single"]

    unnamed = _create_run(api_client, project_id, {"shot_orders": [1]})
    assert unnamed["title"] is None


def test_runs_are_isolated_by_project(
    api_client,
    conn: Connection,
    project_id,
    second_project_id,
    scene_id,
    make_shot,
) -> None:
    """Прогон проекта A не виден в проекте B, и пустой проект не создаёт прогон."""

    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    run = _create_run(api_client, project_id)

    other = api_client.get(f"/api/projects/{second_project_id}/series/runs")
    assert other.status_code == 200
    assert other.json() == []
    assert api_client.get(f"/api/series/{run['run_id']}").status_code == 200

    empty = api_client.post(f"/api/projects/{second_project_id}/series/runs", json={})
    assert empty.status_code == 409
    assert empty.json()["detail"] == "project has no shots"


def test_start_requires_pending_items(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    _make_shot(conn, make_shot, scene_id, sequence_no=1, start_frame=False)
    run = _create_run(api_client, project_id)

    response = api_client.post(f"/api/series/{run['run_id']}/start")
    assert response.status_code == 409
    assert response.json()["detail"] == "no ready items in this run"


def test_next_creates_one_job_and_is_idempotent_per_item(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    """Один item — одна job: повторный запрос не создаёт вторую тяжёлую job."""

    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    _make_shot(conn, make_shot, scene_id, sequence_no=2)
    run = _create_run(api_client, project_id)
    assert api_client.post(f"/api/series/{run['run_id']}/start").status_code == 200

    first = _next(api_client, run["run_id"])
    assert first["status"] == "queued"
    assert first["order"] == 1
    assert _job_status(conn, first["job_id"]) == "pending"

    again = _next(api_client, run["run_id"])
    assert again["status"] == "running"
    assert again["job_id"] == first["job_id"]

    assert _jobs_for_run(conn, run["run_id"]) == [first["job_id"]]


def test_next_moves_to_following_item_after_completion(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    _make_shot(conn, make_shot, scene_id, sequence_no=2)
    run = _create_run(api_client, project_id)
    api_client.post(f"/api/series/{run['run_id']}/start")

    first = _next(api_client, run["run_id"])
    _set_job_status(conn, first["job_id"], "completed")

    second = _next(api_client, run["run_id"])
    assert second["status"] == "queued"
    assert second["order"] == 2

    detail = api_client.get(f"/api/series/{run['run_id']}").json()
    assert detail["counts"]["completed"] == 1
    assert detail["counts"]["running"] == 1
    assert detail["items"][0]["job_status"] == "completed"


def test_next_waits_for_foreign_active_render(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    """WP-THERMAL-02: серия не создаёт job, пока GPU занят чужим рендером."""

    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    run = _create_run(api_client, project_id)
    api_client.post(f"/api/series/{run['run_id']}/start")

    foreign = uuid.uuid4()
    conn.execute(
        text(
            "INSERT INTO jobs (id, kind, scene_id, status, lease_owner, lease_until)"
            " VALUES (:id, 'render_video', :scene_id, 'leased', 'worker-z',"
            " now() + interval '5 minutes')"
        ),
        {"id": foreign, "scene_id": scene_id},
    )

    busy = _next(api_client, run["run_id"])
    assert busy["status"] == "busy"
    assert busy["job_id"] == str(foreign)
    assert _jobs_for_run(conn, run["run_id"]) == []

    conn.execute(
        text("UPDATE jobs SET status = 'completed' WHERE id = :id"), {"id": foreign}
    )
    queued = _next(api_client, run["run_id"])
    assert queued["status"] == "queued"
    assert queued["order"] == 1


def test_stop_after_current_pauses_without_new_job(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    _make_shot(conn, make_shot, scene_id, sequence_no=2)
    run = _create_run(api_client, project_id)
    api_client.post(f"/api/series/{run['run_id']}/start")
    first = _next(api_client, run["run_id"])

    stopped = api_client.post(f"/api/series/{run['run_id']}/stop-after-current")
    assert stopped.status_code == 200
    assert stopped.json()["status"] == "stopping"

    still_running = _next(api_client, run["run_id"])
    assert still_running["status"] == "running"
    assert still_running["job_id"] == first["job_id"]

    _set_job_status(conn, first["job_id"], "completed")
    paused = _next(api_client, run["run_id"])
    assert paused["status"] == "paused"
    assert paused["reason"] == "stop_after_current"

    detail = api_client.get(f"/api/series/{run['run_id']}").json()
    assert detail["status"] == "paused"
    assert detail["counts"]["completed"] == 1
    assert detail["counts"]["pending"] == 1
    assert len(_jobs_for_run(conn, run["run_id"])) == 1


def test_failed_item_pauses_run_on_stop_on_error(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    _make_shot(conn, make_shot, scene_id, sequence_no=2)
    run = _create_run(api_client, project_id)
    api_client.post(f"/api/series/{run['run_id']}/start")

    first = _next(api_client, run["run_id"])
    _set_job_status(conn, first["job_id"], "failed")

    result = _next(api_client, run["run_id"])
    assert result["status"] == "paused"
    assert result["reason"] == "job_failed"

    detail = api_client.get(f"/api/series/{run['run_id']}").json()
    assert detail["counts"]["failed"] == 1
    assert detail["items"][0]["error_code"] == "job_failed"
    assert detail["finished_at"] is None

    # Продолжение — штатный resume, а не новый job в обход паузы.
    assert api_client.post(f"/api/series/{run['run_id']}/resume").status_code == 200
    second = _next(api_client, run["run_id"])
    assert second["status"] == "queued"
    assert second["order"] == 2


def test_run_completes_when_no_pending_left(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    _make_shot(conn, make_shot, scene_id, sequence_no=2, start_frame=False)
    run = _create_run(api_client, project_id)
    api_client.post(f"/api/series/{run['run_id']}/start")

    first = _next(api_client, run["run_id"])
    _set_job_status(conn, first["job_id"], "completed")

    result = _next(api_client, run["run_id"])
    assert result["status"] == "completed"
    assert result["counts"] == {
        "pending": 0,
        "running": 0,
        "completed": 1,
        "failed": 0,
        "skipped": 1,
    }

    detail = api_client.get(f"/api/series/{run['run_id']}").json()
    assert detail["status"] == "completed"
    assert detail["finished_at"] is not None

    # Завершённый прогон новых job не создаёт.
    assert _next(api_client, run["run_id"])["status"] == "completed"


def test_cancel_skips_pending_and_stops_worker(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    _make_shot(conn, make_shot, scene_id, sequence_no=2)
    run = _create_run(api_client, project_id)
    api_client.post(f"/api/series/{run['run_id']}/start")

    cancelled = api_client.post(f"/api/series/{run['run_id']}/cancel")
    assert cancelled.status_code == 200
    body = cancelled.json()
    assert body["status"] == "cancelled"
    assert body["counts"]["skipped"] == 2
    assert {item["error_code"] for item in body["items"]} == {"cancelled"}

    assert _next(api_client, run["run_id"]) == {
        "status": "cancelled",
        "job_id": None,
        "run_id": run["run_id"],
    }
    assert _jobs_for_run(conn, run["run_id"]) == []


def test_pause_resume_and_invalid_transitions(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    run = _create_run(api_client, project_id)
    api_client.post(f"/api/series/{run['run_id']}/start")

    assert api_client.post(f"/api/series/{run['run_id']}/pause").status_code == 200
    duplicate = api_client.post(f"/api/series/{run['run_id']}/pause")
    assert duplicate.status_code == 409
    assert duplicate.json()["detail"]["error"] == "invalid_state"

    assert api_client.post(f"/api/series/{run['run_id']}/resume").status_code == 200
    assert api_client.post(f"/api/series/{run['run_id']}/resume").status_code == 409

    # Пауза останавливает выдачу новых job.
    assert api_client.post(f"/api/series/{run['run_id']}/pause").status_code == 200
    assert _next(api_client, run["run_id"]) == {
        "status": "paused",
        "job_id": None,
        "run_id": run["run_id"],
    }
    assert _jobs_for_run(conn, run["run_id"]) == []


def _worker_only(client) -> dict[str, str]:
    """Заголовки как у настоящего воркера: без пользовательского токена."""

    return {"X-Mary-Token": "", "Authorization": f"Bearer {client.app.state.settings.worker_token}"}


def test_worker_pauses_and_resumes_run_with_worker_token(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    """DECISIONS §4.34: термопауза воркера идёт через /api/worker/*, не 401."""

    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    run = _create_run(api_client, project_id)
    api_client.post(f"/api/series/{run['run_id']}/start")
    headers = _worker_only(api_client)

    # Пользовательский маршрут токен воркера не принимает — поэтому нужен свой.
    assert (
        api_client.post(f"/api/series/{run['run_id']}/pause", headers=headers).status_code
        == 401
    )
    paused = api_client.post(f"/api/worker/series/{run['run_id']}/pause", headers=headers)
    assert paused.status_code == 200
    assert paused.json()["status"] == "paused"
    resumed = api_client.post(f"/api/worker/series/{run['run_id']}/resume", headers=headers)
    assert resumed.status_code == 200
    assert resumed.json()["status"] == "running"
    again = api_client.post(f"/api/worker/series/{run['run_id']}/resume", headers=headers)
    assert again.status_code == 409


def test_worker_series_pause_requires_worker_token(api_client) -> None:
    response = api_client.post(f"/api/worker/series/{uuid.uuid4()}/pause")
    assert response.status_code == 401


def test_series_next_requires_worker_token(
    api_client, project_id
) -> None:
    response = api_client.post("/api/worker/series/next", json={"worker_name": "w"})
    assert response.status_code == 401


def test_series_next_without_run_id_picks_running_run(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    """Флаг `--series-run` опционален: воркер может взять единственный running."""

    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    run = _create_run(api_client, project_id)
    api_client.post(f"/api/series/{run['run_id']}/start")

    response = api_client.post(
        "/api/worker/series/next",
        json={"worker_name": "worker-a"},
        headers=_token(api_client),
    )
    assert response.status_code == 200
    assert response.json()["status"] == "queued"
    assert response.json()["job_id"] is not None


def test_series_next_idle_when_no_runs(api_client) -> None:
    response = api_client.post(
        "/api/worker/series/next",
        json={"worker_name": "worker-a"},
        headers=_token(api_client),
    )
    assert response.status_code == 200
    assert response.json() == {"status": "idle", "job_id": None}


def test_series_next_busy_while_foreign_render_is_leased(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    """WP-THERMAL-03: чужой активный рендер не даёт серии создать вторую job."""

    _make_shot(conn, make_shot, scene_id, sequence_no=1)
    _make_shot(conn, make_shot, scene_id, sequence_no=2)
    foreign_shot = _make_shot(conn, make_shot, scene_id, sequence_no=3)
    run = _create_run(api_client, project_id)
    api_client.post(f"/api/series/{run['run_id']}/start")

    first = _next(api_client, run["run_id"])
    assert first["status"] == "queued"
    _set_job_status(conn, first["job_id"], "completed")

    # Ручной рендер другого шота уже в lease: серия обязана ответить `busy`.
    conn.execute(
        text(
            "INSERT INTO jobs (id, kind, shot_id, status, lease_until)"
            " VALUES (:id, 'render_video', :shot, 'leased', now() + interval '5 minutes')"
        ),
        {"id": uuid.uuid4(), "shot": foreign_shot},
    )
    second = _next(api_client, run["run_id"])
    assert second["status"] == "busy"
    assert second["job_status"] == "leased"
    assert len(_jobs_for_run(conn, run["run_id"])) == 1

    conn.execute(
        text("UPDATE jobs SET status = 'completed' WHERE shot_id = :shot"),
        {"shot": foreign_shot},
    )
    third = _next(api_client, run["run_id"])
    assert third["status"] == "queued"
    assert len(_jobs_for_run(conn, run["run_id"])) == 2


# --- STAGE 1 (U-06): однозначный выбор шотов -------------------------------


def test_shot_ids_select_exact_shots_and_reject_unknown_duplicates(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    first = _make_shot(conn, make_shot, scene_id, sequence_no=1)
    second = _make_shot(conn, make_shot, scene_id, sequence_no=2)

    run = _create_run(
        api_client,
        project_id,
        {"shot_ids": [str(second), str(first)]},
    )
    assert [item["shot_sequence_no"] for item in run["items"]] == [2, 1]

    unknown = api_client.post(
        f"/api/projects/{project_id}/series/runs",
        json={"shot_ids": [str(uuid.uuid4())]},
    )
    assert unknown.status_code == 422
    assert unknown.json()["detail"]["unknown_shot_ids"]

    duplicate = api_client.post(
        f"/api/projects/{project_id}/series/runs",
        json={"shot_ids": [str(first), str(first)]},
    )
    assert duplicate.status_code == 422
    assert duplicate.json()["detail"]["error"] == "duplicate_shot_ids"

    both = api_client.post(
        f"/api/projects/{project_id}/series/runs",
        json={"shot_ids": [str(first)], "shot_orders": [1]},
    )
    assert both.status_code == 422


def test_ambiguous_shot_orders_across_scenes_are_422(
    api_client, conn: Connection, project_id, make_scene, make_shot
) -> None:
    first_scene = make_scene(project_id=project_id, sequence_no=1)
    second_scene = make_scene(project_id=project_id, sequence_no=2)
    first = _make_shot(conn, make_shot, first_scene, sequence_no=1)
    second = _make_shot(conn, make_shot, second_scene, sequence_no=1)

    ambiguous = api_client.post(
        f"/api/projects/{project_id}/series/runs", json={"shot_orders": [1]}
    )
    assert ambiguous.status_code == 422
    assert ambiguous.json()["detail"]["error"] == "ambiguous_shot_orders"

    duplicate_orders = api_client.post(
        f"/api/projects/{project_id}/series/runs", json={"shot_orders": [1, 1]}
    )
    assert duplicate_orders.status_code == 422
    assert duplicate_orders.json()["detail"]["error"] == "duplicate_shot_orders"

    run = _create_run(
        api_client, project_id, {"shot_ids": [str(second), str(first)]}
    )
    assert run["total_items"] == 2


def test_series_job_payload_is_immutable_snapshot(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    shot = _make_shot(conn, make_shot, scene_id, sequence_no=41)
    run = _create_run(api_client, project_id, {"shot_ids": [str(shot)]})
    assert api_client.post(f"/api/series/{run['run_id']}/start").status_code == 200
    reply = _next(api_client, run["run_id"])
    assert reply["status"] == "queued"
    payload = conn.execute(
        text("SELECT payload FROM jobs WHERE id = :id"), {"id": reply["job_id"]}
    ).scalar_one()
    if isinstance(payload, str):
        payload = json.loads(payload)
    assert payload["prompt"] == "the cat blinks slowly"
    assert payload["prompt_revision_id"]
    assert payload["prompt_revision_version"] == 1
    assert payload["prompt_sha256"]
    assert payload["start_keyframe_artifact_id"]
    assert payload["start_image_sha256"]
    assert isinstance(payload["seed"], int) and 0 <= payload["seed"] < 2**31
    assert payload["frames"] == 73
    assert payload["fps"] == 24.0
    assert payload["provenance"] == "snapshot_v1"
    assert payload["series_run_id"] == run["run_id"]
    assert payload["series_order"] == 1

    claimed = api_client.post(
        "/api/worker/claim",
        json={"worker_name": "series-snapshot", "lease_seconds": 30},
        headers=_token(api_client),
    )
    assert claimed.status_code == 200, claimed.text
    inputs = claimed.json()["inputs"]
    assert inputs["prompt"] == "the cat blinks slowly"
    assert inputs["seed"] == payload["seed"]
    assert inputs["provenance"] == "snapshot_v1"
    attempt = conn.execute(
        text(
            "SELECT prompt_revision_id, parameters FROM render_attempts"
            " WHERE job_id = :id"
        ),
        {"id": reply["job_id"]},
    ).one()
    assert str(attempt.prompt_revision_id) == payload["prompt_revision_id"]
    assert attempt.parameters["provenance"] == "snapshot_v1"
    assert attempt.parameters["prompt_sha256"] == payload["prompt_sha256"]


def test_series_uses_current_prompt_revision_snapshot(
    api_client, conn: Connection, project_id, scene_id, make_shot
) -> None:
    shot = _make_shot(conn, make_shot, scene_id, sequence_no=42)
    v1 = conn.execute(
        text(
            "SELECT id FROM prompt_revisions"
            " WHERE shot_id = :id AND prompt_type = 'motion' AND version = 1"
        ),
        {"id": shot},
    ).scalar_one()
    conn.execute(
        text(
            "INSERT INTO prompt_revisions"
            " (shot_id, prompt_type, version, prompt)"
            " VALUES (:id, 'motion', 2, 'newer but not selected')"
        ),
        {"id": shot},
    )
    conn.execute(
        text("UPDATE shots SET current_prompt_revision_id = :r WHERE id = :id"),
        {"r": v1, "id": shot},
    )
    run = _create_run(api_client, project_id, {"shot_ids": [str(shot)]})
    assert api_client.post(f"/api/series/{run['run_id']}/start").status_code == 200
    reply = _next(api_client, run["run_id"])
    assert reply["status"] == "queued"
    payload = conn.execute(
        text("SELECT payload FROM jobs WHERE id = :id"), {"id": reply["job_id"]}
    ).scalar_one()
    if isinstance(payload, str):
        payload = json.loads(payload)
    assert payload["prompt"] == "the cat blinks slowly"
    assert payload["prompt_revision_id"] == str(v1)
    assert payload["prompt_revision_version"] == 1
