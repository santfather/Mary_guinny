"""WP-CLEANUP-01: проверка подготовленного плана очистки (только тестовая БД)."""

from __future__ import annotations

import json
import uuid
from pathlib import Path

import pytest
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.cleanup import (
    ARTIFACT_ALLOWLIST,
    CONFIRMATION,
    PROTECTED_STORAGE_KEYS,
    QUARANTINE_ALLOWLIST,
    RETIRED_WORKER_STATUS,
    WORKER_CANDIDATES,
    CleanupBlocked,
    artifact_plan,
    execute_artifacts,
    execute_quarantine,
    execute_workers,
    file_plan,
    worker_plan,
)

SEVEN = set(ARTIFACT_ALLOWLIST)


@pytest.fixture
def session(conn) -> Session:
    return Session(bind=conn, expire_on_commit=False)


def _insert_artifact(
    session: Session,
    *,
    artifact_id: uuid.UUID | str | None = None,
    kind: str = "project_audio",
    storage_key: str | None = None,
    source: str = "upload",
) -> str:
    value = str(artifact_id or uuid.uuid4())
    session.execute(
        text(
            "INSERT INTO artifacts (id, source, kind, storage_key, sha256, bytes, mime_type)"
            " VALUES (:id, :source, :kind, :key, :sha, 96068, 'audio/wav')"
        ),
        {
            "id": value,
            "source": source,
            "kind": kind,
            "key": storage_key or f"blobs/{value[:2]}/{value}.wav",
            "sha": uuid.uuid4().hex + uuid.uuid4().hex,
        },
    )
    return value


def _insert_all_allowlisted(session: Session) -> None:
    for artifact_id in ARTIFACT_ALLOWLIST:
        _insert_artifact(session, artifact_id=artifact_id)


def test_allowlist_is_exactly_seven_unique_uuids() -> None:
    assert len(ARTIFACT_ALLOWLIST) == 7
    assert len(SEVEN) == 7
    for value in ARTIFACT_ALLOWLIST:
        assert uuid.UUID(value)


def test_plan_is_read_only(session: Session, tmp_path: Path) -> None:
    _insert_all_allowlisted(session)
    session.flush()

    plans = artifact_plan(session, storage_root=tmp_path)

    assert len(plans) == 7
    assert all(plan.deletable for plan in plans), [plan.blockers for plan in plans]
    assert session.execute(text("SELECT count(*) FROM artifacts")).scalar_one() == 7


def test_plan_reports_missing_rows(session: Session, tmp_path: Path) -> None:
    plans = artifact_plan(session, storage_root=tmp_path)

    assert [plan.blockers for plan in plans] == [["artifact_not_found"]] * 7


def test_execute_deletes_exactly_allowlisted_rows(session: Session, tmp_path: Path) -> None:
    _insert_all_allowlisted(session)
    extra = _insert_artifact(session, kind="project_audio")
    session.flush()

    result = execute_artifacts(session, storage_root=tmp_path, confirmation=CONFIRMATION)

    assert sorted(result.deleted) == sorted(ARTIFACT_ALLOWLIST)
    assert result.expected == 7
    remaining = list(session.execute(text("SELECT id::text FROM artifacts")).scalars())
    assert remaining == [extra]


def test_execute_requires_confirmation(session: Session, tmp_path: Path) -> None:
    _insert_all_allowlisted(session)
    session.flush()

    with pytest.raises(CleanupBlocked) as excinfo:
        execute_artifacts(session, storage_root=tmp_path, confirmation="delete everything")

    assert "confirmation_mismatch" in str(excinfo.value)
    assert session.execute(text("SELECT count(*) FROM artifacts")).scalar_one() == 7


def test_execute_blocks_referenced_artifact(
    session: Session, tmp_path: Path, project_id: uuid.UUID
) -> None:
    _insert_all_allowlisted(session)
    session.flush()
    session.execute(
        text("UPDATE projects SET audio_artifact_id = :id WHERE id = :project_id"),
        {"id": ARTIFACT_ALLOWLIST[0], "project_id": project_id},
    )

    plans = artifact_plan(session, storage_root=tmp_path)
    blocked = [plan for plan in plans if not plan.deletable]
    assert len(blocked) == 1
    assert "referenced:projects" in blocked[0].blockers

    with pytest.raises(CleanupBlocked):
        execute_artifacts(session, storage_root=tmp_path, confirmation=CONFIRMATION)
    assert session.execute(text("SELECT count(*) FROM artifacts")).scalar_one() == 7


def test_execute_blocks_artifact_with_physical_file(session: Session, tmp_path: Path) -> None:
    _insert_all_allowlisted(session)
    session.flush()
    key = session.execute(
        text("SELECT storage_key FROM artifacts WHERE id = :id"),
        {"id": ARTIFACT_ALLOWLIST[3]},
    ).scalar_one()
    target = tmp_path / key
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"real blob")

    plans = {plan.id: plan for plan in artifact_plan(session, storage_root=tmp_path)}
    assert plans[ARTIFACT_ALLOWLIST[3]].blockers == ["physical_file_exists"]

    with pytest.raises(CleanupBlocked):
        execute_artifacts(session, storage_root=tmp_path, confirmation=CONFIRMATION)
    assert target.exists()


def _insert_worker(session: Session, worker_id: str, name: str, status: str = "active") -> None:
    session.execute(
        text(
            "INSERT INTO workers (id, name, status, capabilities, last_seen_at)"
            " VALUES (:id, :name, :status, '{}'::jsonb, now() - interval '20 hours')"
        ),
        {"id": worker_id, "name": name, "status": status},
    )


def test_worker_plan_reports_dependencies(session: Session) -> None:
    for worker_id, name in zip(WORKER_CANDIDATES, ("cleanup", "probe", "ltx-1", "ltx-accept")):
        _insert_worker(session, worker_id, name)
    session.flush()

    plans = worker_plan(session)

    assert [plan.name for plan in plans] == ["cleanup", "probe", "ltx-1", "ltx-accept"]
    assert all(plan.attempts == 0 and plan.open_jobs == 0 for plan in plans)
    assert all(plan.retire_allowed for plan in plans)


def test_execute_workers_retires_only_active(session: Session) -> None:
    for worker_id, name in zip(WORKER_CANDIDATES, ("cleanup", "probe", "ltx-1", "ltx-accept")):
        _insert_worker(session, worker_id, name)
    session.flush()

    result = execute_workers(session, confirmation=CONFIRMATION)

    assert sorted(result.changed) == sorted(WORKER_CANDIDATES)
    statuses = set(session.execute(text("SELECT status FROM workers")).scalars())
    assert statuses == {RETIRED_WORKER_STATUS}

    again = execute_workers(session, confirmation=CONFIRMATION)
    assert again.changed == []
    assert again.expected == 0


def test_execute_workers_blocks_open_job(session: Session, shot_id: uuid.UUID) -> None:
    for worker_id, name in zip(WORKER_CANDIDATES, ("cleanup", "probe", "ltx-1", "ltx-accept")):
        _insert_worker(session, worker_id, name)
    session.execute(
        text(
            "INSERT INTO jobs (kind, status, lease_owner, shot_id)"
            " VALUES ('render_video', 'leased', 'probe', :shot_id)"
        ),
        {"shot_id": shot_id},
    )
    session.flush()

    blocked = [plan for plan in worker_plan(session) if not plan.retire_allowed]
    assert len(blocked) == 1
    assert blocked[0].blockers == ["open_jobs:1"]

    with pytest.raises(CleanupBlocked):
        execute_workers(session, confirmation=CONFIRMATION)
    statuses = set(session.execute(text("SELECT status FROM workers")).scalars())
    assert statuses == {"active"}


def _make_storage(tmp_path: Path) -> Path:
    storage = tmp_path / "storage"
    (storage / "blobs").mkdir(parents=True)
    (storage / ".DS_Store").write_bytes(b"root-ds-store")
    (storage / "blobs" / ".DS_Store").write_bytes(b"blobs-ds-store")
    return storage


def test_file_plan_marks_protected_wav(tmp_path: Path) -> None:
    storage = _make_storage(tmp_path)
    protected = next(iter(PROTECTED_STORAGE_KEYS))
    target = storage / protected
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"wav-bytes")

    plans = {plan.relative: plan for plan in file_plan(storage, (protected, *QUARANTINE_ALLOWLIST))}

    assert plans[protected].protected
    assert "protected_storage_key" in plans[protected].blockers
    assert not plans[protected].movable


def test_quarantine_moves_files_and_writes_index(tmp_path: Path) -> None:
    storage = _make_storage(tmp_path)
    quarantine = tmp_path / "quarantine"

    moved = execute_quarantine(storage, quarantine, confirmation=CONFIRMATION)

    assert sorted(entry.relative for entry in moved) == sorted(QUARANTINE_ALLOWLIST)
    for entry in moved:
        assert not (storage / entry.relative).exists()
        assert (quarantine / entry.relative).read_bytes()
    index = json.loads((quarantine / "quarantine-index.json").read_text(encoding="utf-8"))
    assert len(index) == 1
    assert sorted(entry["relative"] for entry in index[0]["files"]) == sorted(QUARANTINE_ALLOWLIST)


def test_quarantine_refuses_protected_and_unknown_files(tmp_path: Path) -> None:
    storage = _make_storage(tmp_path)
    protected = next(iter(PROTECTED_STORAGE_KEYS))
    (storage / protected).parent.mkdir(parents=True, exist_ok=True)
    (storage / protected).write_bytes(b"wav-bytes")
    quarantine = tmp_path / "quarantine"

    with pytest.raises(CleanupBlocked) as excinfo:
        execute_quarantine(storage, quarantine, relatives=(protected,), confirmation=CONFIRMATION)
    assert "protected_storage_key" in str(excinfo.value)
    assert (storage / protected).exists()

    with pytest.raises(CleanupBlocked) as unknown:
        execute_quarantine(
            storage, quarantine, relatives=("blobs/20/other.wav",), confirmation=CONFIRMATION
        )
    assert "not_in_quarantine_allowlist" in str(unknown.value)
    assert not quarantine.exists()


def test_quarantine_requires_confirmation(tmp_path: Path) -> None:
    storage = _make_storage(tmp_path)

    with pytest.raises(CleanupBlocked):
        execute_quarantine(storage, tmp_path / "q", confirmation="")

    assert (storage / ".DS_Store").exists()
