"""WP-STABILIZE-02: regression tests изоляции тестовой БД.

Проверяют, что тестовый набор физически не может писать в рабочую PostgreSQL:
guard отклоняет рабочий URL, движок смотрит в `<name>_test`, а upload artifact
не оставляет следа в production.
"""

from __future__ import annotations

import hashlib
import uuid

import pytest
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url

from db_isolation import (
    TestIsolationError,
    check_foreign_tables,
    ensure_isolated,
    production_artifact_count,
    production_database_url,
)
from db_isolation import test_database_url as _test_database_url

from app.config import Settings
from app.main import create_app


def test_engine_uses_test_database(engine: Engine, isolated_database) -> None:
    expected = isolated_database.database or ""
    production = make_url(production_database_url()).database

    with engine.connect() as connection:
        current = connection.execute(text("SELECT current_database()")).scalar_one()

    assert current == expected
    assert expected.endswith("_test")
    assert expected != production


def test_test_settings_point_to_test_database(test_settings) -> None:
    settings = test_settings()

    assert make_url(settings.database_url).database == _test_database_url().database
    assert make_url(settings.database_url).database != make_url(
        production_database_url()
    ).database
    assert not str(settings.storage_root).startswith(str(Settings().storage_root))


def test_default_settings_are_rejected_by_guard() -> None:
    """Даже `Settings()` по умолчанию (рабочий URL) не даёт создать приложение."""

    with pytest.raises(TestIsolationError, match="mary_studio"):
        create_app(Settings())


def test_ensure_isolated_rejects_production_database() -> None:
    with pytest.raises(TestIsolationError):
        ensure_isolated(make_url(production_database_url()), production_database_url())


def test_ensure_isolated_rejects_name_without_test_suffix() -> None:
    url = make_url(production_database_url()).set(database="mary_studio_shadow")

    with pytest.raises(TestIsolationError, match="_test"):
        ensure_isolated(url, production_database_url())


def test_foreign_test_database_is_not_adopted() -> None:
    """Существующая `*_test`-БД с чужой схемой не перезаписывается."""

    check_foreign_tables({"artifacts", "alembic_version"}, "mary_studio_test")
    with pytest.raises(TestIsolationError, match="неизвестные таблицы"):
        check_foreign_tables(
            {"artifacts", "alembic_version", "someone_elses_data"}, "mary_studio_test"
        )


def test_artifact_upload_does_not_reach_production(api_client, engine: Engine) -> None:
    """`POST /api/artifacts` идёт через собственный `_session` — проверяем его тоже."""

    payload = f"wp-stabilize-02-{uuid.uuid4().hex}".encode()
    digest = hashlib.sha256(payload).hexdigest()
    try:
        response = api_client.post(
            "/api/artifacts",
            params={"kind": "note"},
            content=payload,
            headers={
                "X-Content-SHA256": digest,
                "Content-Type": "text/plain",
            },
        )
        assert response.status_code == 201
        artifact_id = response.json()["id"]

        with engine.connect() as connection:
            in_test = connection.execute(
                text("SELECT count(*) FROM artifacts WHERE id = :id"),
                {"id": artifact_id},
            ).scalar_one()
        assert in_test == 1
        assert production_artifact_count(digest) == 0
    finally:
        with engine.begin() as connection:
            connection.execute(
                text("DELETE FROM artifacts WHERE sha256 = :sha256"), {"sha256": digest}
            )
