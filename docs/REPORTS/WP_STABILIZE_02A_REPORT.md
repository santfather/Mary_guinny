# WP-STABILIZE-02A — Final Test Isolation Hardening

Ветка: `fix/wp-stabilize-02-test-isolation` (от `03ce8d3`, коммит WP-STABILIZE-02).
Рабочий каталог: `/Users/vladislavkovalenko/Projects/Mary_Guiness`.
Дата: 2026-11-05. Статус: выполнен, cleanup/push не выполнялись.

---

## 1. Executive Summary

- Оставшийся обход закрыт: guard ставится **на импорте `tests/conftest.py`**, то есть
  раньше сбора тестов, создания приложений, engines и fixtures. Autouse-fixture больше
  не является единственной защитой.
- Подменяются все публичные пути создания engine: `sqlalchemy.create_engine`,
  `sqlalchemy.engine.create.create_engine` (внутренний вызов `engine_from_config`, путь
  Alembic), `sqlalchemy.engine_from_config`, `app.db.build_engine`, `app.main.build_engine`.
- Любая попытка подключиться к БД, имя которой не совпадает с `<production>_test`,
  приводит к `TestIsolationError` **до подключения**; при неверном env весь прогон
  останавливается на импорте conftest с кодом возврата 4 и понятным сообщением.
- Обычный запуск приложения не затронут: патчи живут только в тестовом процессе
  (вне pytest `sqlalchemy.create_engine` — оригинальная функция, `GET /health` → 200).
- Доказательство: 2 × **318 passed**; fail-closed прогон — exit 4, 0 тестов; рабочая БД
  (7 таблиц, fingerprints) и `storage/` (104 файла, `manifest_sha256`) не изменились;
  `alembic check` — no new operations.

---

## 2. Аудит обходов

Проверены все способы создать engine внутри тестового процесса.

| Путь | Был закрыт в 02 | Закрыт в 02A | Проверка |
|---|---|---|---|
| `create_app(Settings())` | только при живом `isolated_database` (patch в fixture) | да, guard на импорте | `test_default_settings_are_rejected_by_guard` |
| `app.db.build_engine(Settings(...))` напрямую | только в fixture | да | `test_build_engine_with_default_settings_is_blocked`, `test_settings_override_to_production_is_blocked` |
| `sqlalchemy.create_engine(url)` напрямую | только в fixture | да (патч процесса) | `test_direct_create_engine_to_production_is_blocked` |
| `engine_from_config` (Alembic `env.py`) | нет | да | `test_engine_from_config_to_production_is_blocked` |
| `app.state.engine` (app создаёт свой engine) | да, через `app.main.build_engine` | да | `test_app_creates_engine_in_test_database` |
| Импорт модуля, создающего engine на верхнем уровне | нет (модуль импортировался до fixture) | да (guard стоит до импорта тест-модулей) | `test_module_creating_engine_at_import_is_blocked` |
| Нет `MARY_TEST_DATABASE_URL` | default `<production>_test` — безопасно | то же, явная проверка | `test_missing_env_falls_back_to_test_database`, `test_pytest_starts_without_test_database_env` |
| Env указывает на `mary_studio` | падал в fixture (после сбора) | падает на импорте conftest | `test_env_pointing_to_production_is_rejected`, `test_pytest_refuses_production_database_env` |
| Переопределение URL внутри теста | да, если fixture уже поднялась | да, guard процесса | `test_settings_override_to_production_is_blocked` |
| Чужая `*_test`-БД (незнакомые таблицы) | да | да | `test_foreign_test_database_is_not_adopted` |
| `*_test`-БД без маркера | да (в `reset`) | да | `test_reset_requires_marker` |
| `psycopg.connect(...)` напрямую | нет | **осознанно оставлен** | только read-only снимок production в `db_isolation._production_connection()` (см. §7) |

Сценарий из §11 отчёта WP-STABILIZE-02 (fail-closed прогон с
`MARY_TEST_DATABASE_URL=…/mary_studio`) воспроизведён: теперь это не «183 errors +
1 failed», а мгновенный отказ до сбора.

### 2.1. Почему защита 02 была неполной

`guarded_*` включались в `pytest.MonkeyPatch.context()` внутри session-fixture
`isolated_database`. Всё, что происходило до первого запроса этой fixture (импорт
тест-модулей, `create_app(Settings())` в тесте без БД-fixture, любая ошибка самой
fixture), шло мимо guard'а. Отсюда и единственный failed аварийного прогона 02:
fixture падала на `ensure_isolated` раньше, чем ставила патчи.

---

## 3. Реализация

### 3.1. `backend/tests/db_isolation.py`

- `expected_test_database()` — единственное допустимое имя: `ensure_isolated(
  test_database_url(), production_database_url()).database`.
- `install_test_guard()` — идемпотентная установка патчей на процесс, возвращает имя
  тестовой БД и заполняет `GUARD_TARGET`:

```python
sqlalchemy.create_engine = guarded_create_engine(sqlalchemy.create_engine, expected)
sqlalchemy_create.create_engine = guarded_create_engine(  # путь engine_from_config
    sqlalchemy_create.create_engine, expected
)
sqlalchemy.engine_from_config = guarded_engine_from_config(
    sqlalchemy.engine_from_config, expected
)
app_db.build_engine = guarded_build_engine(app_db.build_engine, expected)
app_main.build_engine = guarded_build_engine(app_main.build_engine, expected)
```

- Добавлен `guarded_engine_from_config()`: проверяет `configuration[f"{prefix}url"]`
  (префикс по умолчанию `sqlalchemy.`) — так Alembic не может уйти в рабочую БД.
- Добавлен `_marker_exists(connection)` — единая проверка маркера для `adopt`/`reset`
  (позволяет regression-тест «нет маркера → очистка запрещена» без записи в БД).
- `GUARD_TARGET`, `_GUARD_INSTALLED` — состояние guard'а процесса.

### 3.2. `backend/tests/conftest.py`

```python
try:
    EXPECTED_TEST_DATABASE = install_test_guard()
except TestIsolationError as error:
    raise pytest.UsageError(
        f"WP-STABILIZE-02A: тесты остановлены до первого подключения: {error}"
    ) from error
```

- Вызов стоит **до** импорта `app.*`, поэтому случайно созданный на импорте engine
  тоже попадает под guard.
- Session-fixture `isolated_database` больше не ставит патчи (они уже стоят), а
  дополнительно сверяет своё имя БД с `EXPECTED_TEST_DATABASE`.
- `production_untouched` (autouse, snapshot до/после) сохранён как второй контур.

### 3.3. Поведение при отказе

```
ImportError while loading conftest '.../backend/tests/conftest.py'.
tests/conftest.py:37: in <module>
    raise pytest.UsageError(
E   _pytest.config.exceptions.UsageError: WP-STABILIZE-02A: тесты остановлены до первого подключения:
    тестовая БД 'mary_studio' должна иметь имя вида <name>_test
```

Код возврата 4, ни один тест не собран, ни одно подключение не выполнено.

### 3.4. Что не менялось

- Production-код (`app/*`, `alembic/*`) не изменялся: guard — это подмена атрибутов
  только внутри процесса pytest.
- Схема БД, миграции, approvals, render attempts, artifacts и blob-файлы не затрагивались.

---

## 4. Regression tests

`backend/tests/test_db_isolation.py`: 20 тестов (было 7 в WP-STABILIZE-02).

| Тест | Что фиксирует |
|---|---|
| `test_guard_is_installed_before_fixtures` | `GUARD_TARGET` задан, оканчивается `_test`, не равен production |
| `test_engine_uses_test_database` | `current_database()` = тестовая БД |
| `test_test_database_is_marked` | маркер тестовой БД на месте |
| `test_test_settings_point_to_test_database` | settings → тестовая БД и tmp-storage |
| `test_missing_env_falls_back_to_test_database` | без env имя = `<production>_test` |
| `test_env_pointing_to_production_is_rejected` | env = production → отказ |
| `test_default_settings_are_rejected_by_guard` | `create_app(Settings())` → отказ |
| `test_build_engine_with_default_settings_is_blocked` | `build_engine(Settings())` → отказ |
| `test_settings_override_to_production_is_blocked` | override URL в тесте → отказ |
| `test_module_creating_engine_at_import_is_blocked` | engine на импорте стороннего модуля → отказ |
| `test_direct_create_engine_to_production_is_blocked` | прямой `sqlalchemy.create_engine` → отказ |
| `test_engine_from_config_to_production_is_blocked` | путь Alembic → отказ |
| `test_app_creates_engine_in_test_database` | `app.state.engine` смотрит в тестовую БД |
| `test_ensure_isolated_rejects_production_database` | имя без `_test` отвергается |
| `test_ensure_isolated_rejects_name_without_test_suffix` | `mary_studio_shadow` отвергается |
| `test_foreign_test_database_is_not_adopted` | чужие таблицы → БД не принимается |
| `test_reset_requires_marker` | нет маркера → очистка запрещена |
| `test_pytest_refuses_production_database_env` | subprocess pytest: exit 4, сообщение содержит `WP-STABILIZE-02A` и `mary_studio`, «tests collected» нет |
| `test_pytest_starts_without_test_database_env` | subprocess pytest без env: exit 0, тесты собираются |
| `test_artifact_upload_does_not_reach_production` | `POST /api/artifacts` пишет в тестовую БД, в production 0 строк |

Subprocess-тесты используют `--collect-only -p no:cacheprovider` (без БД-подключений),
timeout 120 с, суммарно добавляют ≈ 2 с к прогону.

---

## 5. Доказательство

### 5.1. Снимок рабочей БД и storage до/после

Методика WP-STABILIZE-02: read-only соединение (`conn.read_only = True`),
`count(*)` + md5-отпечаток всех строк по 7 таблицам, манифест `storage/`
(путь, symlink, размер, sha256 каждого файла).

| Таблица | Строк | Fingerprint | После тестов |
|---|---|---|---|
| artifacts | 303 | `bf6c7d091e6d1f1656db502c4e242c78` | совпал |
| jobs | 53 | `b71c1ae4fd25d4703459c9560db135f6` | совпал |
| render_attempts | 102 | `22cc440f296bd271c882c262987d8186` | совпал |
| events | 9 464 | `6243db197c1a593c17b7fa28d1b4812f` | совпал |
| reference_assets | 50 | `c372946a9bf0deb2839833d9a54e729d` | совпал |
| shots | 44 | `5aff5a313b456507305e8a89d1ef844c` | совпал |
| projects | 3 | `f5f67b44b3eedb6b36286e56d5b29b0e` | совпал |

Storage: `files=104`, `bytes=155 662 811`,
`manifest_sha256=9bc0501030e26de3554078ad1618e7005ceaae3881fb692e039c2a5ce3d6346d`
— идентичен до и после (включая fail-closed прогон и проверку `GET /health`).

### 5.2. Прогоны

| Прогон | Команда | Результат | Рабочая БД | Storage |
|---|---|---|---|---|
| 1 | `cd backend && .venv/bin/python -m pytest tests -q` | **318 passed**, 21.87 s | unchanged | unchanged |
| 2 (повторный) | то же | **318 passed**, 20.67 s | unchanged | unchanged |
| Изоляция | `pytest tests/test_db_isolation.py -q` | **20 passed**, 2.37 s | unchanged | unchanged |
| Fail-closed | `MARY_TEST_DATABASE_URL=…/mary_studio pytest tests -q` | exit **4**, 0 тестов | unchanged | unchanged |

Сравнение JSON-снимков: `database identical: True`, `storage identical: True` во всех
сравнениях.

### 5.3. Обычный запуск приложения не сломан

```
$ .venv/bin/python -c "... create_app(); TestClient(app).get('/health') ..."
create_engine module: sqlalchemy.engine.create | name: create_engine
health: 200 {'status': 'ok', 'database': 'ok'}
```

Вне pytest guard не установлен (модуль функции — оригинальный `sqlalchemy.engine.create`),
приложение стартует и отвечает на `/health` (read-only `SELECT 1`).

### 5.4. Миграции

```
$ .venv/bin/python -m alembic check
No new upgrade operations detected.
```

Новых миграций нет, в рабочей БД никакие миграции не выполнялись.

---

## 6. Изменённые файлы

| Файл | Изменение |
|---|---|
| `backend/tests/db_isolation.py` | `expected_test_database`, `install_test_guard`, `guarded_engine_from_config`, `_marker_exists`, `GUARD_TARGET`; docstring |
| `backend/tests/conftest.py` | guard на импорте conftest (`pytest.UsageError`), снят MonkeyPatch из fixture, сверка `EXPECTED_TEST_DATABASE` |
| `backend/tests/test_db_isolation.py` | +13 regression-тестов (всего 20), subprocess-проверки отказа |
| `docs/REPORTS/WP_STABILIZE_02A_REPORT.md` | этот отчёт |

Production-код, схемы, миграции, artifacts, workers и файлы не изменялись.

---

## 7. Отклонения и границы защиты

1. **`psycopg.connect` напрямую не патчится.** Это единственный оставшийся «обход», и он
   используется только для read-only снимка production (`_production_connection()`:
   `read_only = True`, `autocommit = True`, только `SELECT`). Патч сломал бы сам
   regression-guard. Тесты не используют `psycopg` для записи.
2. **`engine_from_config` патчится на уровне публичного API.** Внутренний
   `sqlalchemy.engine.create.create_engine` также подменён, поэтому Alembic
   (`alembic/env.py`) идёт через guard; `upgrade_database()` работает, т.к. передаёт
   URL тестовой БД.
3. **Код возврата 4 (`UsageError`)** выбран осознанно: pytest трактует это как ошибку
   конфигурации/запуска, а не как падение теста; отчёт CI покажет одну понятную строку.
4. **Subprocess-тесты** добавляют ≈ 2 с и требуют доступного `sys.executable`; при
   запуске из другого venv они используют текущий интерпретатор теста.
5. **`GUARD_TARGET` — статичен на процесс.** Изменить его внутри теста нельзя без
   изменения модуля; это сделано намеренно (fail-closed).

---

## 8. Оставшиеся риски

| ID | Риск | Оценка |
|---|---|---|
| SR2A-01 | Прямой `psycopg.connect` в новом тесте может писать в production в обход guard | низкий: в тестах такого кода нет; правило зафиксировано в docstring модуля |
| SR2A-02 | `MARY_DATABASE_URL` в окружении разработчика, указывающий на другой production-инстанс, изменит и «рабочую» цель, и `<...>_test` | средний: guard защищает от записи в *именованную* рабочую БД, но не различает два production-хоста |
| SR2A-03 | `pytest -p no:...`/кастомный plugin, импортирующий `app` раньше conftest | низкий: conftest импортируется до сбора тестов; воспроизведено subprocess-тестами |
| SR2A-04 | Тестовая БД `mary_studio_test` остаётся на диске с 7 «утечными» строками | низкий: очищается на старте сессии; удаление — только по решению владельца (WP-CLEANUP-01) |
| SR2A-05 | Кто-то запустит `pytest` из корня репозитория (legacy `tests/`), где другой conftest | низкий: legacy-набор не использует backend-БД (15 passed, без PostgreSQL) |

---

## 9. Как воспроизвести

```bash
cd /Users/vladislavkovalenko/Projects/Mary_Guiness

# 0. read-only снимок рабочей БД и storage
backend/.venv/bin/python /tmp/wp_stabilize_02_snapshot.py /tmp/before.json

# 1. два полных прогона (изолированная БД mary_studio_test)
cd backend && .venv/bin/python -m pytest tests -q
.venv/bin/python -m pytest tests -q

# 2. fail-closed: мгновенный отказ, exit 4, рабочая БД не меняется
MARY_TEST_DATABASE_URL="postgresql+psycopg://localhost:5432/mary_studio" \
  .venv/bin/python -m pytest tests -q; echo "exit=$?"

# 3. снимок после и сравнение
cd .. && backend/.venv/bin/python /tmp/wp_stabilize_02_snapshot.py /tmp/after.json
python3 -c "import json;a=json.load(open('/tmp/before.json'));b=json.load(open('/tmp/after.json'));print(a['database']==b['database'], a['storage']['manifest_sha256']==b['storage']['manifest_sha256'])"

# 4. обычный запуск приложения не затронут
cd backend && .venv/bin/python -c "from fastapi.testclient import TestClient; from app.main import create_app; app=create_app(); print(TestClient(app).get('/health').status_code)"

# 5. новых миграций нет
.venv/bin/python -m alembic check
```

---

## 10. Заключение

Главный критерий WP выполнен: **повторный запуск всех backend-тестов не меняет ни одной
записи и ни одного файла рабочей Mary Studio**, при этом любая попытка использовать
production-БД (через env, `Settings()`, `build_engine`, `create_engine`,
`engine_from_config` или импорт стороннего модуля) блокируется до подключения.
Autouse-fixture больше не является единственной линией защиты.

Cleanup не выполнялся, artifacts/workers/файлы не удалялись, merge и push не выполнялись.
Ожидается решение владельца.
