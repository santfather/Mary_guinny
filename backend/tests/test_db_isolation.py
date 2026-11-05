"""Regression tests изоляции тестовой БД (WP-STABILIZE-02 / 02A).

Проверяют, что тестовый набор физически не может писать в рабочую PostgreSQL:
guard ставится на импорте conftest, отклоняет рабочий URL на любом пути
создания engine, а upload artifact не оставляет следа в production.
"""

from __future__ import annotations

import hashlib
import importlib
import os
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
import sqlalchemy
from sqlalchemy import Engine, text
from sqlalchemy.engine import make_url

import db_isolation as iso

from db_isolation import (
    TEST_DATABASE_ENV,
    TestIsolationError,
    check_foreign_tables,
    ensure_isolated,
    expected_test_database,
    production_artifact_count,
    production_database_url,
    reset_test_database,
)
from db_isolation import test_database_url as _test_database_url

from app.config import Settings
from app.db import build_engine
from app.main import create_app

BACKEND_DIR = Path(__file__).resolve().parents[1]


def _subprocess_env(**overrides: str) -> dict[str, str]:
    env = {key: value for key, value in os.environ.items() if key != TEST_DATABASE_ENV}
    env.update(overrides)
    return env


def _collect_only(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable,
            "-m",
            "pytest",
            "tests/test_db_isolation.py",
            "-q",
            "--collect-only",
            "-p",
            "no:cacheprovider",
        ],
        cwd=BACKEND_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_guard_is_installed_before_fixtures() -> None:
    """Guard стоит на импорте conftest, а не в fixture: цель — только `*_test`."""

    assert iso.GUARD_TARGET is not None
    assert iso.GUARD_TARGET.endswith("_test")
    assert iso.GUARD_TARGET == iso.expected_test_database()
    assert iso.GUARD_TARGET != make_url(production_database_url()).database


def test_engine_uses_test_database(engine: Engine, isolated_database) -> None:
    expected = isolated_database.database or ""
    production = make_url(production_database_url()).database

    with engine.connect() as connection:
        current = connection.execute(text("SELECT current_database()")).scalar_one()

    assert current == expected
    assert expected.endswith("_test")
    assert expected != production


def test_test_database_is_marked(engine: Engine) -> None:
    with engine.connect() as connection:
        assert iso._marker_exists(connection)


def test_test_settings_point_to_test_database(test_settings) -> None:
    settings = test_settings()

    assert make_url(settings.database_url).database == _test_database_url().database
    assert make_url(settings.database_url).database != make_url(
        production_database_url()
    ).database
    assert not str(settings.storage_root).startswith(str(Settings().storage_root))


def test_missing_env_falls_back_to_test_database(monkeypatch) -> None:
    """Без `MARY_TEST_DATABASE_URL` guard берёт `<рабочая>_test`, а не рабочую."""

    monkeypatch.delenv(TEST_DATABASE_ENV, raising=False)
    production = make_url(production_database_url()).database

    assert expected_test_database() == f"{production}_test"
    assert expected_test_database() != production


def test_env_pointing_to_production_is_rejected(monkeypatch) -> None:
    monkeypatch.setenv(TEST_DATABASE_ENV, production_database_url())

    with pytest.raises(TestIsolationError, match="mary_studio"):
        expected_test_database()


def test_default_settings_are_rejected_by_guard() -> None:
    """Даже `Settings()` по умолчанию (рабочий URL) не даёт создать приложение."""

    with pytest.raises(TestIsolationError, match="mary_studio"):
        create_app(Settings())


def test_build_engine_with_default_settings_is_blocked() -> None:
    """Приложение, создающее собственный engine из `Settings()`, не проходит guard."""

    with pytest.raises(TestIsolationError, match="mary_studio"):
        build_engine(Settings())


def test_settings_override_to_production_is_blocked() -> None:
    """Переопределение URL внутри отдельного теста не открывает production."""

    with pytest.raises(TestIsolationError, match="mary_studio"):
        build_engine(Settings(database_url=production_database_url()))


def test_module_creating_engine_at_import_is_blocked(tmp_path, monkeypatch) -> None:
    """Импорт модуля, создающего engine на верхнем уровне, перехватывается guard'ом."""

    module_path = tmp_path / "wp02a_import_engine.py"
    module_path.write_text(
        "import sqlalchemy\n"
        f"engine = sqlalchemy.create_engine({production_database_url()!r})\n",
        encoding="utf-8",
    )
    monkeypatch.syspath_prepend(str(tmp_path))

    with pytest.raises(TestIsolationError, match="mary_studio"):
        importlib.import_module("wp02a_import_engine")


def test_direct_create_engine_to_production_is_blocked() -> None:
    """Прямой `sqlalchemy.create_engine` мимо приложения тоже отклоняется."""

    with pytest.raises(TestIsolationError, match="mary_studio"):
        sqlalchemy.create_engine(production_database_url())


def test_engine_from_config_to_production_is_blocked() -> None:
    """Путь Alembic (`engine_from_config`) не может уйти в рабочую БД."""

    with pytest.raises(TestIsolationError, match="mary_studio"):
        sqlalchemy.engine_from_config({"sqlalchemy.url": production_database_url()})


def test_app_creates_engine_in_test_database(test_settings, isolated_database) -> None:
    app = create_app(test_settings())
    try:
        assert app.state.engine.url.database == isolated_database.database
    finally:
        app.state.engine.dispose()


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


def test_reset_requires_marker(engine: Engine, isolated_database, monkeypatch) -> None:
    """Без маркера тестовая БД не очищается (защита от чужой `*_test`-базы)."""

    monkeypatch.setattr(iso, "_marker_exists", lambda connection: False)

    with pytest.raises(TestIsolationError, match="маркер"):
        reset_test_database(engine, isolated_database.database or "")


def test_pytest_refuses_production_database_env() -> None:
    """Вся сессия pytest падает до сбора тестов, если env указывает на production."""

    result = _collect_only(_subprocess_env(**{TEST_DATABASE_ENV: production_database_url()}))
    output = result.stdout + result.stderr

    assert result.returncode == 4, output
    assert "WP-STABILIZE-02A" in output
    assert "mary_studio" in output
    assert "tests collected" not in output


def test_pytest_starts_without_test_database_env() -> None:
    """Без переменной тестовой БД прогон не блокируется (default — `*_test`)."""

    result = _collect_only(_subprocess_env())

    assert result.returncode == 0, result.stdout + result.stderr
    assert "tests collected" in result.stdout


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
