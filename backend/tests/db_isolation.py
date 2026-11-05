"""Изоляция тестовой БД: тесты физически не должны писать в рабочую PostgreSQL.

WP-STABILIZE-02 / WP-STABILIZE-02A. Рабочая БД (`mary_studio`) используется
приложением и операционными скриптами; тестовый набор работает только с
отдельной базой `<name>_test`, которую создаёт и мигрирует этот модуль.

Правила (fail-closed):
- имя тестовой БД обязано соответствовать `<name>_test`;
- имя тестовой БД не может совпадать с именем рабочей;
- guard ставится на импорте `tests/conftest.py` (`install_test_guard`), до
  создания приложений, engines и fixtures;
- после подключения проверяется `current_database()`;
- при любом расхождении выбрасывается `TestIsolationError` и тесты не идут.
"""

from __future__ import annotations

import os
import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

import psycopg
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text
from sqlalchemy.engine import URL, Connection, Engine, make_url

TEST_DATABASE_ENV = "MARY_TEST_DATABASE_URL"
TEST_DATABASE_SUFFIX = "_test"
DEFAULT_TEST_DATABASE = "mary_studio_test"
BACKEND_DIR = Path(__file__).resolve().parents[1]
# Маркер «эту БД создал тестовый набор»; защищает от очистки чужой `*_test`-БД.
MARKER_TABLE = "test_isolation_marker"

# Таблицы, по которым проверяется, что прогон тестов не тронул рабочую БД.
CRITICAL_TABLES = ("artifacts", "jobs", "render_attempts", "events", "reference_assets")

_SAFE_TEST_NAME = re.compile(r"^[a-z][a-z0-9_]*_test$")

# БД, к которой разрешено подключаться тестовому процессу; заполняется guard'ом.
GUARD_TARGET: str | None = None
_GUARD_INSTALLED = False


class TestIsolationError(RuntimeError):
    """Тесты отказались работать: подключение не является тестовой БД."""

    __test__ = False  # не собирать pytest'ом как тест-класс


def production_database_url() -> str:
    """URL рабочей БД — ровно тот, который увидит приложение."""

    from app.config import Settings

    return Settings().database_url


def test_database_url() -> URL:
    """URL тестовой БД: env `MARY_TEST_DATABASE_URL` или `<рабочая>_test`."""

    configured = os.environ.get(TEST_DATABASE_ENV)
    if configured:
        return make_url(configured)
    return make_url(production_database_url()).set(database=DEFAULT_TEST_DATABASE)


def ensure_isolated(url: URL, production: str | URL) -> URL:
    """Проверяет, что `url` — отдельная тестовая база, а не рабочая."""

    production_url = make_url(production) if isinstance(production, str) else production
    name = url.database or ""
    if not _SAFE_TEST_NAME.match(name):
        raise TestIsolationError(
            f"тестовая БД {name!r} должна иметь имя вида <name>{TEST_DATABASE_SUFFIX}"
        )
    if name == (production_url.database or ""):
        raise TestIsolationError(
            f"тестовая БД совпадает с рабочей ({name!r}); запуск тестов запрещён"
        )
    return url


def expected_test_database() -> str:
    """Единственная БД, к которой может подключиться тестовый процесс."""

    url = ensure_isolated(test_database_url(), production_database_url())
    return url.database or ""


def install_test_guard() -> str:
    """Ставит fail-closed guard на весь процесс pytest (WP-STABILIZE-02A).

    Вызывается на импорте `tests/conftest.py`, то есть до создания приложений,
    engines и fixtures. Подменяет публичные точки создания engine, поэтому
    `create_app(Settings())`, `app.db.build_engine(...)`, прямой
    `sqlalchemy.create_engine(...)` и `engine_from_config(...)` отклоняются
    ещё до подключения к БД. Обычный запуск приложения не затрагивается:
    патчи живут только в тестовом процессе.
    """

    global GUARD_TARGET, _GUARD_INSTALLED

    expected = expected_test_database()
    if _GUARD_INSTALLED:
        return expected

    import sqlalchemy
    import sqlalchemy.engine.create as sqlalchemy_create
    from app import db as app_db
    from app import main as app_main

    sqlalchemy.create_engine = guarded_create_engine(sqlalchemy.create_engine, expected)
    sqlalchemy_create.create_engine = guarded_create_engine(
        sqlalchemy_create.create_engine, expected
    )
    sqlalchemy.engine_from_config = guarded_engine_from_config(
        sqlalchemy.engine_from_config, expected
    )
    app_db.build_engine = guarded_build_engine(app_db.build_engine, expected)
    app_main.build_engine = guarded_build_engine(app_main.build_engine, expected)
    GUARD_TARGET = expected
    _GUARD_INSTALLED = True
    return expected


def database_exists(url: URL) -> bool:
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            found = connection.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :name"),
                {"name": url.database},
            ).scalar()
        return bool(found)
    finally:
        admin.dispose()


def ensure_database(url: URL) -> bool:
    """Создаёт тестовую БД, если её нет. Существующую БД не перезаписывает."""

    if database_exists(url):
        return False
    admin = create_engine(url.set(database="postgres"), isolation_level="AUTOCOMMIT")
    try:
        with admin.connect() as connection:
            connection.execute(text(f'CREATE DATABASE "{url.database}"'))
    finally:
        admin.dispose()
    return True


def current_revision(url: URL) -> str | None:
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            exists = connection.execute(
                text("SELECT to_regclass('public.alembic_version') IS NOT NULL")
            ).scalar()
            if not exists:
                return None
            return connection.execute(
                text("SELECT version_num FROM alembic_version")
            ).scalar_one_or_none()
    finally:
        engine.dispose()


def upgrade_database(url: URL) -> str | None:
    """Приводит тестовую БД к head теми же миграциями, что и рабочую."""

    config = Config(str(BACKEND_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", url.render_as_string(hide_password=False))
    command.upgrade(config, "head")
    return current_revision(url)


def assert_connected_to_test_database(engine: Engine, expected: str) -> None:
    with engine.connect() as connection:
        actual = connection.execute(text("SELECT current_database()")).scalar_one()
    if actual != expected:
        raise TestIsolationError(
            f"подключение идёт в {actual!r}, ожидалась тестовая БД {expected!r}"
        )


def _known_tables() -> frozenset[str]:
    from app.models import Base

    return frozenset(Base.metadata.tables) | {"alembic_version"}


def check_foreign_tables(tables: set[str] | frozenset[str], expected: str) -> None:
    """Отвергает `*_test`-БД с таблицами, которых нет в схеме Mary Studio."""

    unknown = set(tables) - _known_tables() - {MARKER_TABLE}
    if unknown:
        raise TestIsolationError(
            f"БД {expected!r} содержит неизвестные таблицы {sorted(unknown)};"
            " похоже, это не тестовая база — перезапись запрещена"
        )


def _marker_exists(connection: Connection) -> bool:
    """Есть ли в БД маркер «эту базу создал тестовый набор»."""

    return bool(
        connection.execute(
            text("SELECT to_regclass('public.test_isolation_marker') IS NOT NULL")
        ).scalar()
    )


def adopt_test_database(engine: Engine, expected: str, *, created: bool) -> bool:
    """Помечает БД маркером «эту базу используют тесты».

    Возвращает `True`, если база существовала до запуска и была принята как
    тестовая. Чужая база с незнакомыми таблицами отвергается, чтобы миграции
    и `TRUNCATE` не перезаписали чужую схему.
    """

    assert_connected_to_test_database(engine, expected)
    with engine.begin() as connection:
        marker_exists = _marker_exists(connection)
        if created or marker_exists:
            connection.execute(
                text(
                    f"CREATE TABLE IF NOT EXISTS {MARKER_TABLE}"
                    " (id integer PRIMARY KEY,"
                    " created_at timestamptz NOT NULL DEFAULT now())"
                )
            )
            connection.execute(
                text(
                    f"INSERT INTO {MARKER_TABLE} (id) VALUES (1)"
                    " ON CONFLICT DO NOTHING"
                )
            )
            return False
        tables = set(
            connection.execute(
                text("SELECT tablename FROM pg_tables WHERE schemaname = 'public'")
            ).scalars()
        )
        check_foreign_tables(tables, expected)
        connection.execute(
            text(
                f"CREATE TABLE IF NOT EXISTS {MARKER_TABLE}"
                " (id integer PRIMARY KEY, created_at timestamptz NOT NULL DEFAULT now())"
            )
        )
        connection.execute(
            text(f"INSERT INTO {MARKER_TABLE} (id) VALUES (1) ON CONFLICT DO NOTHING")
        )
        return True


def reset_test_database(engine: Engine, expected: str) -> int:
    """Очищает только «свою» тестовую БД: данные предыдущих прогонов не нужны."""

    assert_connected_to_test_database(engine, expected)
    with engine.begin() as connection:
        if not _marker_exists(connection):
            raise TestIsolationError(
                f"в БД {expected!r} нет маркера {MARKER_TABLE}; очистка запрещена"
            )
        tables = connection.execute(
            text(
                "SELECT tablename FROM pg_tables"
                " WHERE schemaname = 'public'"
                f" AND tablename NOT IN ('alembic_version', '{MARKER_TABLE}')"
            )
        ).scalars().all()
        if not tables:
            return 0
        names = ", ".join(f'"{name}"' for name in tables)
        connection.execute(text(f"TRUNCATE {names} RESTART IDENTITY CASCADE"))
        return len(tables)


def guard_database_target(url_like: str | URL, expected: str) -> None:
    """Fail-closed: любое подключение проекта обязано идти в тестовую БД.

    Вызывается из подменённых `app.db.build_engine` / `app.main.build_engine` /
    `sqlalchemy.create_engine`, поэтому даже тест с `Settings()` по умолчанию
    (рабочий URL) получит `TestIsolationError`, а не запись в production.
    """

    url = make_url(url_like) if isinstance(url_like, str) else url_like
    if url.get_backend_name() != "postgresql":
        return
    name = url.database or ""
    if name != expected:
        raise TestIsolationError(
            f"тесты попытались подключиться к БД {name!r};"
            f" разрешена только тестовая БД {expected!r}"
        )


def guarded_build_engine(
    build: Callable[..., Engine], expected: str
) -> Callable[..., Engine]:
    """Обёртка над `build_engine(settings)` с проверкой целевой БД."""

    def _build(settings: Any, *args: Any, **kwargs: Any) -> Engine:
        guard_database_target(settings.database_url, expected)
        return build(settings, *args, **kwargs)

    return _build


def guarded_create_engine(
    build: Callable[..., Engine], expected: str
) -> Callable[..., Engine]:
    """Обёртка над `create_engine(url, ...)` с проверкой целевой БД."""

    def _create(url: str | URL, *args: Any, **kwargs: Any) -> Engine:
        guard_database_target(url, expected)
        return build(url, *args, **kwargs)

    return _create


def guarded_engine_from_config(
    build: Callable[..., Engine], expected: str
) -> Callable[..., Engine]:
    """Обёртка над `engine_from_config` (путь Alembic) с проверкой URL."""

    def _build(configuration: dict[str, Any], *args: Any, **kwargs: Any) -> Engine:
        prefix = kwargs.get("prefix", "sqlalchemy.")
        url = configuration.get(f"{prefix}url")
        if url is not None:
            guard_database_target(url, expected)
        return build(configuration, *args, **kwargs)

    return _build


def _production_connection() -> psycopg.Connection:
    url = make_url(production_database_url()).set(drivername="postgresql")
    connection = psycopg.connect(url.render_as_string(hide_password=False))
    # Только SELECT: сессия read-only, транзакция не удерживается.
    connection.read_only = True
    connection.autocommit = True
    return connection


def production_snapshot() -> dict[str, dict[str, Any]]:
    """Read-only отпечаток критичных таблиц рабочей БД (count + md5 строк)."""

    snapshot: dict[str, dict[str, Any]] = {}
    with _production_connection() as connection:
        with connection.cursor() as cursor:
            for table in CRITICAL_TABLES:
                cursor.execute(
                    f'SELECT count(*), coalesce(md5(string_agg(md5(x::text), \'\''
                    f' ORDER BY md5(x::text))), \'\') FROM "{table}" AS x'
                )
                rows, fingerprint = cursor.fetchone()
                snapshot[table] = {"rows": rows, "fingerprint": fingerprint}
    return snapshot


def production_artifact_count(sha256: str) -> int:
    """Сколько записей `artifacts` с таким sha256 есть в рабочей БД (только чтение)."""

    with _production_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                "SELECT count(*) FROM artifacts WHERE sha256 = %s", (sha256,)
            )
            return cursor.fetchone()[0]
