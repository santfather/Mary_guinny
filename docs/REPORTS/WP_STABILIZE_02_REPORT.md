# WP-STABILIZE-02 — Test Isolation & Artifact Integrity

Дата: 2026-11-05
Ветка: `fix/wp-stabilize-02-test-isolation` (от baseline `09d5635`, поверх `backup/wp-stabilize-01-2026-11-05`)
Статус: выполнен, работа остановлена (cleanup не начинался, push не выполнялся)
Запреты соблюдены: рабочая БД не изменялась, blob-файлы не удалялись и не перемещались,
approvals и render attempts не трогались, миграции не создавались и не применялись,
worker/ComfyUI/LTX не запускались, merge/reset/force-push не выполнялись.

---

## 1. Executive Summary

1. **Дефект изоляции найден и устранён.** Причина не в audio-endpoint, а в
   `POST /api/artifacts`: обработчик создаёт сессию напрямую из
   `request.app.state.engine` (`_session(request)`), обходя `Depends(get_session)`.
   Тестовый fixture подменял только зависимость, а `app.state.engine` в тестах строился
   из `Settings()` — то есть смотрел в рабочую БД. Каждый прогон набора, где вызывался
   этот маршрут, коммитил туда 6 строк `project_audio`.
2. **Изоляция перестроена по принципу fail-closed.** Тесты работают только с
   `mary_studio_test`; любое другое подключение (включая рабочий URL в переменной
   окружения) падает с `TestIsolationError` до выполнения запросов. Тестовая БД
   помечается маркером и очищается только при его наличии.
3. **Главный критерий выполнен.** Два полных прогона backend-набора (305 passed каждый)
   не изменили ни строки рабочей БД и ни одного файла `storage/`: fingerprint'ы
   `artifacts`, `jobs`, `render_attempts`, `events`, `reference_assets`, `shots`,
   `projects` и манифест 104 файлов (155 662 811 Б) совпали до/после.
4. **Происхождение 204 записей установлено.** Все 204 — тестовые `POST /api/artifacts`
   (`project_audio` 203, `note` 1), без `project_id`, без связей, без файлов; среди них
   ровно 6 строк добавил прогон WP-STABILIZE-01. Пользовательских данных среди них нет.
5. **Восстановление невозможно.** Исходных blob'ов нет ни в `storage/`, ни в резервной
   копии WP-STABILIZE-01 (её storage-копия побайтово совпадает с текущей — 104 файла),
   ни в pytest-каталогах. Содержимое WAV технически воспроизводимо тестовым
   генератором, но оригинальные байты утрачены; «восстановлением» это не является.
6. **Расхождение storage объяснено точно.** Аудит считал `storage/blobs`
   (103 файла / 155 656 663 Б), а WP-STABILIZE-01 — весь `storage`
   (104 / 155 662 811 Б). Разница — корневой `storage/.DS_Store` 6 148 Б; нового blob
   WP-STABILIZE-01 не создавал (спорный MP4 имеет mtime 12:54:58 и существовал до аудита).
7. **«Orphan» WAV не является мусором:** файл `201bc4b0….wav` — рабочая PCM-копия
   утверждённого `shot_audio` `61b55fb1…`, указанная в `metadata.work_storage_key`, и
   читается кодом waveform/анимации рта. Удалять его нельзя.
8. **Stale workers безвредны:** `workers.status`/`last_seen_at` в коде только
   записываются и нигде не читаются; admission, планировщик и UI их не используют.
9. Cleanup не выполнялся. Предложен отдельный WP-CLEANUP-01 (см. §10).

---

## 2. Root Cause дефекта изоляции

### 2.1. Механизм (два независимых канала)

**Канал A — `_session(request)` в artifacts API.**

`backend/app/api/artifacts.py:44-45`:

```python
def _session(request: Request) -> Session:
    return Session(request.app.state.engine)
```

`upload_artifact` (строка 93), `get_artifact` (123) и `download_artifact` (132)
используют эту сессию и вызывают `session.commit()`. `Depends(get_session)` в этих
маршрутах не участвует, поэтому `app.dependency_overrides[get_session]` из fixture
`api_client` **на них не действует**. Куда смотрит `app.state.engine`, определяется в
`backend/app/main.py:39-43`:

```python
def create_app(settings: Settings | None = None) -> FastAPI:
    resolved = settings or Settings()
    app.state.engine = build_engine(resolved)
```

До исправления fixture создавал приложение без тестового URL:

```python
# backend/tests/conftest.py (HEAD до WP)
def engine() -> Iterator[Engine]:
    engine = build_engine(Settings())          # рабочий MARY_DATABASE_URL

def api_client(conn: Connection, tmp_path) -> Iterator[TestClient]:
    app = create_app(Settings(storage_root=tmp_path / "storage"))  # рабочий URL
    app.dependency_overrides[get_session] = _session_override      # только get_session
```

`Settings()` без аргументов даёт `database_url = postgresql+psycopg://localhost:5432/mary_studio`
(`backend/app/config.py`). Итог: транзакционный fixture откатывал `get_session`-запросы,
а `POST /api/artifacts` коммитил в рабочую БД.

**Канал B — тесты, создававшие приложение напрямую.**

`test_health.py`, `test_artifacts_api.py` вызывали `create_app(Settings(...))` без
тестового URL. В `test_artifacts_api.py` finally-блок дополнительно выполнял
`DELETE FROM artifacts WHERE sha256 = …` через `app.state.engine` — то есть **удаление
шло в рабочей БД**. Это второй, «пишущий в обе стороны» канал; он устранён вместе с
первым.

### 2.2. Почему в рабочей БД оказались именно эти 204 строки

| Признак | Значение | Вывод |
|---|---|---|
| kind / source | `project_audio` 203, `note` 1 / `upload` | совпадает с `_upload(..., kind="project_audio")` и `_upload(..., kind="note")` |
| Размеры | 96 068 Б ×162, 96 044 Б ×41, 9 Б ×1 | 6-секундный WAV `_click_wav_bytes()` c JUNK-нонсом (16/12 Б) и `b"just text"` |
| Даты | 2026-11-04 — 180, 2026-11-05 — 24 | дни активной работы над проектом |
| Кластеры по минутам | 31 кластер; 26×6, 2×12, 1×18, 1×4, 1×2 | 6 — ровно число вызовов `_attach_audio` в `test_production_plans.py` |
| `note` | одна строка `2026-11-04 13:41:33` | `POST /api/artifacts` дедуплицирует по `sha256`; payload `b"just text"` постоянный → вставился один раз |
| `project_audio` | 204−1=203, все sha256 уникальны | JUNK-нонс делает каждый WAV уникальным → дедупликация не срабатывает |
| `project_id`, `attempt_id`, `shot_composition_id`, `metadata` | NULL / NULL / NULL / `{}` | строки создавались upload-ом без привязки |
| Ссылки в 7 artifact-колонках и jsonb-полях | 0 | ни один отсутствующий artifact нигде не используется |

Единственный тестовый файл, который грузит артефакты через `POST /api/artifacts` —
`backend/tests/test_production_plans.py` (`_upload` на строке 60, `_attach_audio` на 71,
6 вызовов в тестах 113–265 и один `_upload(kind="note")` на 141).
`test_shot_audio.py` и `test_reference_upload_api.py` грузят через `POST /api/shots/{id}/audio`
и `POST /api/reference-assets` — эти маршруты используют `Depends(get_session)` и в
рабочую БД не писали.

### 2.3. Аудит всего набора на запись в production

Проверены все точки, где тест может создать движок/приложение/сессию:

| Файл | Было | Стало |
|---|---|---|
| `backend/tests/conftest.py` | `build_engine(Settings())`, `create_app(Settings(...))` | тестовая БД + guard |
| `backend/tests/test_health.py` | `create_app(Settings())` (2 теста) | `create_app(test_settings())` |
| `backend/tests/test_artifacts_api.py` | `create_app(Settings(storage_root=…))` (4 теста), DELETE через `app.state.engine` | `create_app(test_settings())`, DELETE в тестовой БД |
| `backend/tests/test_render_agent_status.py` | `create_app(Settings(storage_root=…))` | `create_app(test_settings(...))` |
| `test_shot_audio.py:221`, `test_reference_upload_api.py:212` | override только `get_settings` (`Settings(...)` без `database_url`) | оставлено: `app.state.engine` уже тестовый, а глобальный guard закрывает путь `build_engine/create_engine` |

Других вызовов `create_app(`, `build_engine(`, `Session(request.app.state.engine)` и
`Session(bind=` в тестах нет.

---

## 3. Реализованная изоляция

### 3.1. Тестовая БД

| Параметр | Значение |
|---|---|
| Имя | `mary_studio_test` (суффикс `_test`, шаблон `^[a-z][a-z0-9_]*_test$`) |
| Владелец | `vladislavkovalenko` (как у рабочей), UTF8, 10 007 kB |
| Существовала до WP | нет (создана этим WP после проверки отсутствия пользовательских данных) |
| Alembic | `0011_mouth_calibrations` (те же миграции, `command.upgrade(config, "head")`) |
| Переопределение | `MARY_TEST_DATABASE_URL` (по умолчанию `<рабочая>_test`) |
| Маркер | таблица `test_isolation_marker` (1 строка) |

`ensure_isolated()` (fail-closed, до любых запросов):

1. имя обязано оканчиваться на `_test` и соответствовать шаблону;
2. имя обязано отличаться от имени рабочей БД (`Settings().database_url`).

`adopt_test_database()`:

- проверяет `SELECT current_database()`;
- если БД только что создана — ставит маркер и всё;
- если БД существовала — отвергает её, когда в `public` есть таблицы вне
  `Base.metadata.tables` (защита от перезаписи чужой `*_test`-базы), затем ставит маркер;
- `reset_test_database()` делает `TRUNCATE … RESTART IDENTITY CASCADE` **только** при
  наличии маркера и никогда не трогает `alembic_version`.

### 3.2. Guard на всё время прогона

В session-fixture подменяются три точки и не восстанавливаются до конца сессии:

```python
patch.setattr("app.db.build_engine", guarded_build_engine(build_engine, expected))
patch.setattr("app.main.build_engine", guarded_build_engine(build_engine, expected))
patch.setattr("sqlalchemy.create_engine", guarded_create_engine(create_engine, expected))
```

Любая попытка создать движок/приложение с URL, у которого `database != mary_studio_test`,
падает с `TestIsolationError`. Поэтому даже тест с `Settings()` по умолчанию или с
ошибочной переменной окружения не может открыть рабочую БД.

### 3.3. Storage

`test_settings()` всегда отдаёт `storage_root = tmp_path/"storage"` (function-scoped
`tmp_path`). Все blob'ы тестов уходят во временный каталог pytest; рабочее
`storage/` не затрагивается. `test_settings(**overrides)` позволяет тесту переопределить
отдельные поля, но `database_url` и `storage_root` остаются тестовыми, если тест не
передал их явно.

### 3.4. Транзакционные fixtures

`conn` — соединение в транзакции с `rollback()`, как раньше. `api_client` создаёт
приложение на `test_settings()` и подменяет `get_session` на `Session(bind=conn,
join_transaction_mode="create_savepoint")`. Сессии, созданные самим приложением через
`_session(request)` (artifacts API), теперь тоже идут в тестовую БД — их `commit()`
остаётся коммитом, но только в `mary_studio_test`.

### 3.5. Снимок рабочей БД как regression guard

Autouse session-фикстура `production_untouched` снимает read-only отпечаток
(`count(*)` + `md5(string_agg(md5(x::text) …))`) по `artifacts`, `jobs`,
`render_attempts`, `events`, `reference_assets` до и после прогона и падает, если
изменился хотя бы один. Подключение к рабочей БД — только `SELECT`
(`conn.read_only = True`, `autocommit = True`).

### 3.6. Изменённые и новые файлы

| Файл | Тип | Содержание |
|---|---|---|
| `backend/tests/db_isolation.py` | новый | создание/маркировка/очистка тестовой БД, guard'ы, снимок production |
| `backend/tests/test_db_isolation.py` | новый | 7 regression-тестов изоляции |
| `backend/tests/conftest.py` | изменён | `isolated_database`, `engine`, `test_settings`, `production_untouched` |
| `backend/tests/test_health.py` | изменён | `create_app(test_settings())` |
| `backend/tests/test_artifacts_api.py` | изменён | `create_app(test_settings())`, DELETE в тестовой БД |
| `backend/tests/test_render_agent_status.py` | изменён | `create_app(test_settings(...))` |
| `docs/REPORTS/WP_STABILIZE_02_REPORT.md` | новый | этот отчёт |

Production-код (`backend/app/**`), схема БД, миграции, UI и worker не изменялись.

### 3.7. Regression tests

`backend/tests/test_db_isolation.py`:

1. `test_engine_uses_test_database` — `current_database()` = `<name>_test` ≠ рабочая;
2. `test_test_settings_point_to_test_database` — `Settings` тестов указывают в тестовую
   БД, а `storage_root` — вне рабочего `storage/`;
3. `test_default_settings_are_rejected_by_guard` — `create_app(Settings())` падает
   `TestIsolationError`;
4. `test_ensure_isolated_rejects_production_database` — рабочий URL отвергнут;
5. `test_ensure_isolated_rejects_name_without_test_suffix` — имя без `_test` отвергнуто;
6. `test_foreign_test_database_is_not_adopted` — `*_test`-БД с чужой таблицей не
   принимается (маркер/очистка запрещены);
7. `test_artifact_upload_does_not_reach_production` — `POST /api/artifacts` создаёт
   строку в тестовой БД, `production_artifact_count(sha256) == 0`.

---

## 4. Проверка изоляции

### 4.1. Снимок рабочей БД до/после

Команда (read-only, `/tmp/wp_stabilize_02_snapshot.py`): count + md5-отпечаток строк по
7 таблицам, плюс манифест `storage/` (путь, размер, sha256 каждого файла).

| Таблица | Строк до | Fingerprint до | Строк после | Fingerprint после |
|---|---|---|---|---|
| artifacts | 303 | `bf6c7d091e6d1f1656db502c4e242c78` | 303 | совпал |
| jobs | 53 | `b71c1ae4fd25d4703459c9560db135f6` | 53 | совпал |
| render_attempts | 102 | `22cc440f296bd271c882c262987d8186` | 102 | совпал |
| events | 9 464 | `6243db197c1a593c17b7fa28d1b4812f` | 9 464 | совпал |
| reference_assets | 50 | `c372946a9bf0deb2839833d9a54e729d` | 50 | совпал |
| shots | 44 | `5aff5a313b456507305e8a89d1ef844c` | 44 | совпал |
| projects | 3 | `f5f67b44b3eedb6b36286e56d5b29b0e` | 3 | совпал |

Storage: `files=104`, `bytes=155 662 811`, `manifest_sha256=9bc0501030e26de3554078ad1618e7005ceaae3881fb692e039c2a5ce3d6346d`
(пути + размеры + sha256 всех файлов) — идентичен до и после.

Контрольный снимок, снятый уже после расследования §5–§7 (перед коммитом),
совпал с исходным побайтно: `database identical: True`, `storage manifest identical: True`
(303 / 53 / 102 / 9 464 / 50 / 44 / 3, тот же `manifest_sha256`).

### 4.2. Прогоны

| Прогон | Команда | Результат | Рабочая БД | Storage |
|---|---|---|---|---|
| 1 | `cd backend && .venv/bin/python -m pytest tests -q` | **305 passed**, 2 warnings, 17.44 s | unchanged | unchanged |
| 2 (повторный) | то же | **305 passed**, 2 warnings, 19.43 s | unchanged | unchanged |
| Fail-closed | `MARY_TEST_DATABASE_URL=…/mary_studio pytest tests -q` | 183 errors, 121 passed, 1 failed¹ | unchanged | unchanged |

¹ Единственный failed — `test_default_settings_are_rejected_by_guard`: session-fixture
упала раньше, чем установила guard, поэтому `create_app(Settings())` не успел быть
перехвачен. Это ожидаемое поведение аварийной ветки: 183 DB-теста не выполнились,
тесты без БД прошли, ни одна запись в рабочую БД не попала (снимок совпал).

### 4.3. Куда теперь попадают «утечные» строки

После прогона в `mary_studio_test` остаётся ровно тот же сигнатурный набор, что раньше
попадал в production: 7 строк (`project_audio` 6 + `note` 1). Это прямое доказательство,
что путь записи сохранён, но перенаправлен:

| Проверка | Значение |
|---|---|
| `artifacts` в тестовой БД до второго прогона | 7 |
| после второго прогона | 7 (таблица очищается на старте сессии) |
| `reference_assets` / `jobs` в тестовой БД | 0 / 0 |
| storage_key этих 7 строк в рабочем `storage/` | отсутствуют |
| рабочий `storage/` | 104 файла, манифест не изменился |

### 4.4. Прочие проверки

- `alembic check` → `No new upgrade operations detected` (миграций нет).
- Тестовая БД: `alembic_version = 0011_mouth_calibrations`, маркер присутствует.
- Секреты, approvals, render attempts, blob-файлы не затрагивались.

---

## 5. Расследование 204 artifacts без файлов

Методика: только `SELECT` (read-only соединение) + чтение файлов; запрос перечисляет
`artifacts` с `attempt_id`/`shot_composition_id`, проект вычисляется через
`render_attempts → shots → scenes`, проверяется `Path(storage_root)/storage_key`.

### 5.1. Сводка

| Показатель | Значение |
|---|---|
| Всего artifacts | 303 |
| Файл существует | 99 |
| **Файл отсутствует** | **204** |
| Из них `project_audio` / `upload` / `audio/wav` | 203 (162 × 96 068 Б, 41 × 96 044 Б) |
| Из них `note` / `upload` / `text/plain` | 1 (9 Б) |
| Суммарный заявленный размер | 19 500 829 Б |
| Уникальных sha256 среди отсутствующих | 204 (дублей нет) |
| `project_id` / `attempt_id` / `shot_composition_id` | NULL / NULL / NULL у всех |
| `metadata` | `{}` у всех |
| Ссылки из `shots.start_keyframe_artifact_id`, `shot_compositions.preview_artifact_id`, `projects.audio_artifact_id`, `scenes.audio_artifact_id`, `production_plans.audio_artifact_id`, `mouth_calibrations.keyframe_artifact_id`, `render_attempts.input_artifact_ids`, jsonb-полей `reference_assets`/`render_attempts`/`production_plans` | **0** |
| Даты | 2026-11-04 — 180; 2026-11-05 — 24 |

Существующие 99: `keyframe` 46, `video` 40, `video_draft` 5, `talking_preview` 4,
`composition_preview` 2, `export_video` 1, `project_audio` 1.

### 5.2. Кластеры по времени

31 кластер; распределение: 26 кластеров по 6 записей, 2 по 12, 1 по 18, 1 по 4, 1 по 2.
Кратность 6 совпадает с числом вызовов `_attach_audio` в `test_production_plans.py`;
12 и 18 — несколько прогонов в одну минуту, 4 и 2 — частичные прогоны (отдельный тест
или прерванный набор).

Отдельно 2026-11-05: 10:51 (6), 10:57 (6), 12:56 (6) — это 18 записей, которые уже
учтены аудитом (198 = 180 + 18); 13:50 (6) — вклад WP-STABILIZE-01.

### 5.3. Записи WP-STABILIZE-01 (6 шт.)

| # | artifact_id | created_at (CET) | bytes | sha256 (16) |
|---|---|---|---|---|
| 1 | `664a4ed3-8384-4875-bcaf-6b2935b0c46d` | 2026-11-05 13:50:26 | 96 068 | `a18f2106d674de6c` |
| 2 | `43700996-731f-4b04-8da5-73dff7aca1b1` | 2026-11-05 13:50:26 | 96 068 | `ab5b4b24fb637f631` |
| 3 | `d67ba348-7a7f-4165-be91-c66ac2a667a3` | 2026-11-05 13:50:26 | 96 068 | `28062397a17fd5ef` |
| 4 | `003a365b-f449-4187-8d72-29164838582f` | 2026-11-05 13:50:27 | 96 068 | `c47e3bd50aeb613d` |
| 5 | `02804e65-5182-4774-a99a-4916e00ee9ad` | 2026-11-05 13:50:27 | 96 068 | `ac0142c6df6225df` |
| 6 | `e48fc3b3-d151-4f00-9474-8e53f01af778` | 2026-11-05 13:50:27 | 96 068 | `4d8b34b3c7ed408e` |

Время совпадает с прогоном backend-тестов, зафиксированным в
`docs/REPORTS/WP_STABILIZE_01_REPORT.md` (298 passed, `artifacts` 297 → 303).
Все шесть — `project_audio`, без связей, файлов нет.

### 5.4. Общая причина отсутствия файлов у 197 исходных `project_audio` и `note`

Файлы писались в `tmp_path/storage` конкретного тестового прогона:
`_store(request)` → `BlobStore(request.app.state.settings.storage_root)`. В старом
`api_client` это был `tmp_path/"storage"` pytest, который удаляется вместе с временным
каталогом. Строка в рабочей БД оставалась, файл — нет. У `note` та же причина, но из-за
дедупликации по `sha256` (`b"just text"`) строка всего одна.

### 5.5. Классификация

| Категория | Кол-во | Обоснование |
|---|---|---|
| 1. Подтверждённые тестовые | 7 | 6 строк 13:50 совпадают с известным прогоном WP-STABILIZE-01; `note` 2026-11-04 13:41:33 создаётся `_upload(kind="note")` и дедуплицируется — воспроизводится текущим кодом |
| 2. Вероятно тестовые | 197 | идентичная сигнатура (kind/source/mime/размеры 96 044 и 96 068 Б, отсутствие связей); происхождение то же, но поимённого лога прогонов нет |
| 3. Реальные пользовательские данные | 0 | нет `project_id`, нет связей, нет approvals, размеры совпадают с тестовым генератором |
| 4. Неизвестное происхождение | 0 | — |

### 5.6. Использование в UI, экспорте и сборке

- **UI**: нет эндпоинта перечисления artifacts; UI грузит файлы (`client.ts:283`) и
  открывает контент по `id` из ответов API. Строки без `project_id` и без ссылок в
  выдачу не попадают.
- **Экспорт/сборка**: `app/api/exports.py` резолвит артефакты только через
  `render_attempts` клипов (`_attempt_artifact`), у отсутствующих `attempt_id` NULL →
  недостижимы. `app/assembly.py` работает с путями, переданными из экспорта.
- **API по id**: `GET /api/artifacts/{id}` вернул бы метаданные, а `/content` — 404
  (`storage_key` не существует). UUID нигде не сохранён, вызвать их из UI нельзя.

### 5.7. Возможность восстановления (проверено, а не предположено)

| Источник | Проверка | Результат |
|---|---|---|
| Рабочее `storage/` | 104 файла, ни один storage_key отсутствующих записей не найден | нет |
| Резервная копия WP-STABILIZE-01 | `files/storage` — 104 файла / 155 662 811 Б (тот же набор) | нет |
| pytest-каталоги | `find /private/var/folders … -name "*.wav"`; файлов 96 044/96 068 Б нет | нет |
| `~/.Trash` | пуст | нет |

Вывод: **оригинальные файлы не восстановимы**. Содержимое `project_audio` можно
сгенерировать заново тестовым кодом, но это новые байты, а не восстановление; для
`note` (`just text`) — то же самое. Удаление записей без отдельного решения владельца
запрещено и в этом WP не выполнялось.

---

## 6. Stale workers

| id | name | status | last_seen_at (CET) | возраст | render_attempts |
|---|---|---|---|---|---|
| `c450d6fc-f44d-41ab-8832-28a3bb99eb58` | cleanup | active | 2026-10-28 13:49:18 | ≈8 сут | 1 |
| `838c5f5b-54f6-4137-a398-d68fac893e99` | probe | active | 2026-11-04 14:17:24 | ≈1 сут | 1 |
| `b9db0845-9e0c-4f8f-8d2d-375b2b2b96a9` | ltx-1 | active | 2026-11-04 14:53:54 | ≈24 ч | 44 |
| `5ed15e92-a4aa-4fba-a7d6-befa20e81873` | ltx-accept | active | 2026-11-04 17:51:34 | ≈21 ч | 1 |

`render_attempts.worker_id`: NULL 55, `ltx-1` 44, `ltx-accept` 1, `cleanup` 1, `probe` 1
(итого 102).

Использование статуса:

- `worker.status` и `worker.last_seen_at` **только записываются** в
  `_register_worker` (`backend/app/api/worker.py:136-145`, `status="active"`);
- поиск по `backend/**/*.py` не находит ни одного чтения `Worker.status`,
  `workers.status` или `last_seen_at`, кроме этого писателя;
- admission/lease в `claim` опираются на `jobs` (`pending`/`retry_wait`, lease), а не на
  `workers`;
- UI не читает `workers`; панель «Термозащита» использует
  `GET /api/render-agent/status`, который строится из state-файла воркера и порога
  `render_agent_stale_seconds = 180`.

Следствие: stale `active` — инертная метаданные в БД, на планирование и UI не влияет;
чистить её можно только отдельным решением (значения `status` нигде не валидируются,
CHECK-ограничения на `workers.status` нет).

---

## 7. Storage: унифицированная методика и расхождения

### 7.1. Инвентаризация `storage/` (2026-11-05)

Определения: **логические байты** — `st_size`; **выделенные байты** — `st_blocks × 512`;
**физические файлы** — все не-каталоги, включая скрытые; **symlinks** — отдельный счётчик.

| Показатель | Значение |
|---|---|
| Физических файлов | 104 |
| Symlinks | 0 |
| Скрытых файлов | 2 (`.DS_Store` 6 148 Б, `blobs/.DS_Store` 14 340 Б) |
| Видимых файлов / байт | 102 / 155 642 323 |
| Логические байты | **155 662 811** |
| Выделенные байты | 155 885 568 |
| Уникальных `storage_key`, существующих на диске (artifacts ∪ reference_assets) | 101 |
| + рабочая копия WAV из `metadata` | 1 |
| + `.DS_Store` | 2 → 104 |

### 7.2. Объяснение расхождения с аудитом

| Источник | Область | Файлов | Байт |
|---|---|---|---|
| `docs/AUDITS/STORAGE_INVENTORY.md` | `storage/blobs` | 103 | 155 656 663 |
| WP-STABILIZE-01 §3 | весь `storage` | 104 | 155 662 811 |
| Проверка сейчас | `find storage/blobs -type f` | **103** | **155 656 663** |
| Проверка сейчас | `find storage -type f` | **104** | **155 662 811** |

Разница ровно `storage/.DS_Store` (6 148 Б, mtime 2026-10-30 21:32:47):
104 − 1 = 103, 155 662 811 − 6 148 = 155 656 663. Аудит считал только `blobs/` и корневой
`.DS_Store` не включал. Гипотеза WP-STABILIZE-01 о «новом blob, который не сходится
арифметически» неверна: файл `blobs/3e/3e64617a…mp4` (702 273 Б) имеет mtime
2026-11-05 12:54:58, то есть существовал до аудита (документы `docs/AUDITS/*` записаны в
13:32–13:37) и уже входил в 103 файла. Никакого нового blob между аудитом и backup не
появлялось.

### 7.3. Два «orphan» файла из аудита

| Файл | Размер | SHA-256 | Статус после проверки |
|---|---|---|---|
| `storage/blobs/.DS_Store` | 14 340 | `32a11028e749630c39da3808bd21d8f2da794d353b40ab7deee64436309e3746` | macOS-мусор, ссылок нет — кандидат на удаление (только с решением владельца) |
| `storage/blobs/20/201bc4b0….wav` | 1 136 138 | `201bc4b0bd3a8a6785b292f46bc802d0b5ecc558706b9bd3c0245adb6b89d0f4` (совпадает с именем) | **не orphan по смыслу**: `reference_assets.metadata.work_storage_key` утверждённого `shot_audio` `61b55fb1-515a-4e65-b1c4-4c27f9a534d0` (проект `f5846f96…`, `Lana 6-4.mp3`, 11.86 с); читается `shot_audio.py:380` (waveform) и `mouth_animation.py:202` — удалять нельзя |
| `storage/.DS_Store` (корень) | 6 148 | `f557d9cd6cac1ca050926acfdf56539fc1ff8a43ee46c95ee19def7bc0f375aa` | macOS-мусор — кандидат на удаление |

---

## 8. Безопасные кандидаты (решение принимает владелец)

Ничего из перечисленного не удалялось и не изменялось.

**Восстановление** (безопасных кандидатов нет):

- 204 строки `artifacts` восстановить нельзя: исходных файлов не существует ни в одном
  проверенном источнике; `project_id`/связи отсутствуют, поэтому «пересоздать артефакт»
  означало бы создать новые тестовые данные.

**Удаление (только после отдельного утверждения):**

1. 204 строки `artifacts` (`project_audio` 203, `note` 1) — не используются ни в UI, ни в
   экспорте, ни в сборке; удаление освобождает только строки БД (~19.5 МБ заявленного
   размера, файлов на диске нет).
2. `storage/blobs/.DS_Store` (14 340 Б) и `storage/.DS_Store` (6 148 Б).

**Запрещено удалять:** `blobs/20/201bc4b0….wav` (рабочая PCM-копия утверждённого
`shot_audio`), все blob'ы, на которые ссылаются `artifacts`/`reference_assets`,
`docs/cats/*`, `characters/`, `episodes/`, `export/wp_voice_06_ab` (пока A/B не решён).

---

## 9. Оставшиеся риски

| ID | Риск | Факт | Следствие |
|---|---|---|---|
| SR2-01 | Изоляция тестов | закрыта guard'ом и маркером; проверена двумя прогонами и fail-closed прогоном | повторные прогоны не меняют рабочую БД |
| SR2-02 | Остаточная утечка в тестовой БД | 7 строк `artifacts` за прогон остаются в `mary_studio_test` (commit в `_session(request)` вне rollback) | безвредно: БД тестовая, очищается на старте сессии; в рабочую не попадает |
| SR2-03 | Override `get_settings` в двух тестах | `Settings(...)` без `database_url` | путь `build_engine/create_engine` закрыт глобальным guard; при добавлении новых вызовов — автоматически защищён |
| SR2-04 | 204 artifact без файла | остаются в рабочей БД до решения владельца | занимают строки/индексы; UI/экспорт их не видят |
| SR2-05 | Stale workers | 4 `active`, возраст до 8 сут | статус не читается кодом; риск только при будущем использовании поля |
| SR2-06 | Резервная копия storage | не содержит тестовых blob'ов | восстановить 204 записи нельзя (ожидаемо) |
| SR2-07 | `.DS_Store` в storage | 2 файла, появляются заново при просмотре Finder | шум в инвентаризации; методика (см. §7.1) теперь фиксирует скрытые файлы |

---

## 10. Предложение WP-CLEANUP-01 (не выполнять в этом WP)

1. **Утвердить политику по 204 строкам `artifacts`**: удалить как тестовые (с
   предварительным `pg_dump` и сохранением списка id/sha256 в отчёте) или оставить.
   Восстановление невозможно — это надо явно зафиксировать в решении.
2. **Удалить 2 `.DS_Store`** и дополнить `.gitignore`/инвентаризацию правилом «скрытые
   файлы считаются отдельно».
3. **Workers**: привести `status`/`last_seen_at` в порядок консистентно с
   `GET /api/render-agent/status` (например, `status='unknown'` для записей старше
   порога) **или** задокументировать, что поле не используется, и не трогать.
4. **Не трогать** `201bc4b0….wav`: он нужен waveform и mouth animation.
5. Все шаги — с read-only снимком до/после по методике §4.1 и без изменения схемы.
6. Stage 1/2 из `docs/AUDITS/CLEANUP_EXECUTION_PLAN.md` выполнять только после
   утверждения этого плана; `export/LLM-gen` — отдельным решением (Stage 3).

---

## 11. Как воспроизвести проверки

```bash
# 0. рабочая БД: read-only снимок до
backend/.venv/bin/python /tmp/wp_stabilize_02_snapshot.py /tmp/before.json

# 1. весь backend-набор (изолированная БД mary_studio_test)
cd backend && .venv/bin/python -m pytest tests -q

# 2. снимок после и сравнение
backend/.venv/bin/python /tmp/wp_stabilize_02_snapshot.py /tmp/after.json
diff /tmp/before.json /tmp/after.json     # пусто = рабочая БД и storage не изменились

# 3. fail-closed: тесты обязаны отказаться от рабочей БД
MARY_TEST_DATABASE_URL="postgresql+psycopg://localhost:5432/mary_studio" \
  .venv/bin/python -m pytest tests -q   # TestIsolationError, рабочая БД не меняется

# 4. миграции не появились
.venv/bin/python -m alembic check          # No new upgrade operations detected
```

## 12. Заключение

- Root cause: `_session(request)` в `POST /api/artifacts` обходил `Depends(get_session)`,
  а `app.state.engine` в тестах строился из `Settings()` (рабочий URL); второй канал —
  тесты с `create_app(Settings(...))` и DELETE в finally.
- Изоляция: отдельная БД `mary_studio_test` (создана и помечена этим WP), temp storage,
  fail-closed guard на `build_engine`/`create_engine`, маркер против чужой `*_test`-БД,
  autouse-снимок рабочей БД.
- Доказательство: 2 × 305 passed; fingerprint'ы 7 таблиц и манифест 104 файлов storage
  не изменились; fail-closed прогон также не изменил рабочую БД.
- 204 artifact: все тестовые (7 подтверждённых + 197 вероятных), пользовательских нет,
  восстановление невозможно; 6 строк — вклад WP-STABILIZE-01.
- Stale workers не влияют на admission/scheduling/UI; «orphan» WAV — рабочая копия
  утверждённого аудио и удалению не подлежит.
- Cleanup не выполнялся. Push не выполнялся: отчёт ожидает просмотра владельцем.

---

## Приложение A — полный список 204 отсутствующих artifacts

Данные получены read-only запросом §5.1; поля, одинаковые у всех строк
(`source=upload`, `project_id=NULL`, `attempt_id=NULL`, `shot_composition_id=NULL`,
`metadata={}`, `file_exists=false`, ссылок 0), в таблицу не дублируются.

| # | artifact_id | created_at (CET) | kind | bytes | sha256 (16) | storage_key |
|---|---|---|---|---|---|---|
| 1 | `85bf82e6-6f34-433c-9778-748aa5ae1ceb` | 2026-11-04 13:41:32 | project_audio | 96044 | `5d58403a5802b941` | `blobs/5d/5d58403a5802b941ca9805e2deb1d156cc3b59e4c8904e68cd33909f2aff4780.wav` |
| 2 | `f96a8ac1-fe27-430e-86fe-1e875975df8d` | 2026-11-04 13:41:33 | note | 9 | `7f5dde76c8464594` | `blobs/7f/7f5dde76c8464594732baeae1e0171af7955005e488790245ed52949a2c7841c.txt` |
| 3 | `7d6ac29f-8947-47ed-81d2-03525e44fb2f` | 2026-11-04 13:42:14 | project_audio | 96044 | `50ecfb36bf32e94e` | `blobs/50/50ecfb36bf32e94e631d9aa26e013f894207a8484346ddcc2e79c38346301520.wav` |
| 4 | `82a6618b-f859-4a25-b469-ef4bfabc25df` | 2026-11-04 13:42:15 | project_audio | 96044 | `77cffc22937dc6e9` | `blobs/77/77cffc22937dc6e9207731c3fd6c1067653e88d1da52420c5cc3668c6d5af1c1.wav` |
| 5 | `693964ab-e355-4639-b3f6-cab8b2976676` | 2026-11-04 13:42:15 | project_audio | 96044 | `a7ae1d95e4ff7212` | `blobs/a7/a7ae1d95e4ff7212524b2f05bad934043e68ef1fdbc901cec550b5fd4012462c.wav` |
| 6 | `16d7f9ec-7d1a-4af7-a40d-8c36e3adfb1c` | 2026-11-04 13:42:15 | project_audio | 96044 | `ac19e9d65b3ae57f` | `blobs/ac/ac19e9d65b3ae57fdbde84b3840badd8e6ba4b3fac8ce259e7bcdb739b30fa13.wav` |
| 7 | `0dbc31d6-bf44-4a49-919e-f49c16a521b5` | 2026-11-04 13:42:16 | project_audio | 96044 | `32b58127279a87dc` | `blobs/32/32b58127279a87dc50d1bfe240570ec41f0e113b335eedec2117e4e4ea19dc32.wav` |
| 8 | `e358f1a1-4d0f-496a-b9f8-590c20356ee2` | 2026-11-04 13:42:17 | project_audio | 96044 | `ea514d4fcabd77f8` | `blobs/ea/ea514d4fcabd77f80514129a17931846165a9bca6b4bb6df95c530cebbf4e722.wav` |
| 9 | `0fc46a0c-cc3c-4bae-bab5-8c1652704e23` | 2026-11-04 13:43:01 | project_audio | 96044 | `038e455dc4cbff09` | `blobs/03/038e455dc4cbff09e723a8d8c7839860a6d03ace621435bdcef9dd818da22b6d.wav` |
| 10 | `29efed32-eed1-457c-ac83-1ab3e7666186` | 2026-11-04 13:43:01 | project_audio | 96044 | `74ef25e09828fa7c` | `blobs/74/74ef25e09828fa7c9ed0e42a654bfe65b3b6f8242af78d65b836f2741fc99893.wav` |
| 11 | `b6b58253-d454-41be-a9df-e297850b34b0` | 2026-11-04 13:43:01 | project_audio | 96044 | `991368bced18a351` | `blobs/99/991368bced18a35145cf458afeeb645c819a4e6ea2a31d896b525c0159190f36.wav` |
| 12 | `1f7ec1ca-fc46-419d-bc6d-71ab306acca1` | 2026-11-04 13:43:02 | project_audio | 96044 | `f9bc4b881f0db8f2` | `blobs/f9/f9bc4b881f0db8f213152264467e1988dbe1185924da634e4dd9a55417e42288.wav` |
| 13 | `617b5190-ebfc-44ad-8f1a-85cbd1b266d9` | 2026-11-04 13:43:02 | project_audio | 96044 | `795bd96fc6fa0ee2` | `blobs/79/795bd96fc6fa0ee2d85ebc1a702600f3aa3927fe76700c6047d75797534d05c3.wav` |
| 14 | `4b1a2673-81d1-423c-92be-5da52893c4fe` | 2026-11-04 13:43:02 | project_audio | 96044 | `72f0f24417273809` | `blobs/72/72f0f24417273809f0aa9ab9db5a72a741e09e87fa8974b227a570186e1fd458.wav` |
| 15 | `c027d980-cf5a-41ae-979f-29319464a91f` | 2026-11-04 13:45:00 | project_audio | 96044 | `56a439e9a4683219` | `blobs/56/56a439e9a4683219fd9b3f65880e6759c7122623735517b30ee0c65f0fc25ae3.wav` |
| 16 | `a02a43ea-510b-4cc8-bdc9-70653812699c` | 2026-11-04 13:45:01 | project_audio | 96044 | `2f8baa46050b9bca` | `blobs/2f/2f8baa46050b9bca106b01e86bf0cd2f3b9a861c0ff599fe69ce25ec1b505e2a.wav` |
| 17 | `69a30b12-7fa0-4a8d-a71e-fcdb55901cd3` | 2026-11-04 13:45:01 | project_audio | 96044 | `96d95d1658665a8b` | `blobs/96/96d95d1658665a8b5e25dbcb2679d8b62377e5c16739c0a6a368c8170b7b13f9.wav` |
| 18 | `b241c8ea-9136-4866-ac42-81e8829fbc6e` | 2026-11-04 13:45:01 | project_audio | 96044 | `4d9c4c1167402a05` | `blobs/4d/4d9c4c1167402a05457f60c1f26da3fdbcab4840bc5b2ede0190b3004297efb3.wav` |
| 19 | `51152e28-398a-4fa8-a67b-13b8ffa0dfd4` | 2026-11-04 13:45:02 | project_audio | 96044 | `4c49ab8684cd0ee0` | `blobs/4c/4c49ab8684cd0ee09d54358a40bbd2053e8a9479d2690c22a67fa9232fc67f1e.wav` |
| 20 | `f3eb0bfa-1212-4275-a999-c894f9509d84` | 2026-11-04 13:45:02 | project_audio | 96044 | `460fe37cb2f90228` | `blobs/46/460fe37cb2f9022856eb8535b2d66553b8666c8869be7aede0ebd9bcb12c66f4.wav` |
| 21 | `1a27f71c-a4fb-4a3e-b073-3b108c64308a` | 2026-11-04 13:45:15 | project_audio | 96044 | `e7f612b46487abfe` | `blobs/e7/e7f612b46487abfe87711e713ca7a8ddf623de8bac18095acbcbf237524d6b46.wav` |
| 22 | `13a26f59-39c0-4f9a-b455-e3f3711c33e5` | 2026-11-04 13:45:16 | project_audio | 96044 | `0988f4e43594a884` | `blobs/09/0988f4e43594a884ec1d8af1d7adb11d8c9091bc3e96276277a1e3a7ab3084f2.wav` |
| 23 | `c63da668-0ae1-4305-b940-70645033646f` | 2026-11-04 13:45:16 | project_audio | 96044 | `cfcb2f4d462b0383` | `blobs/cf/cfcb2f4d462b03832151f0e7228c90b8d6a1dbb768d273dd758ba577b5f5da84.wav` |
| 24 | `3973a997-3f38-4fa2-af30-f4509abd8f8b` | 2026-11-04 13:45:17 | project_audio | 96044 | `bbf1dd52fa0a10f8` | `blobs/bb/bbf1dd52fa0a10f8879f78e893b6aec861897f06e8548e8427216f22b9dab3e8.wav` |
| 25 | `e9238e89-59ad-405f-af74-7a437892f11a` | 2026-11-04 13:45:17 | project_audio | 96044 | `b11b781fe5543496` | `blobs/b1/b11b781fe55434965c9e4ca968ab32f68b79fe45be578a45cb303ac4405f348b.wav` |
| 26 | `625e3b08-a027-4c1f-8dd5-c5bfa77c297b` | 2026-11-04 13:45:17 | project_audio | 96044 | `dde047b1a53dc603` | `blobs/dd/dde047b1a53dc603c15a01f2c90c867603a70befb96275a99eb7ad8310c3ffdf.wav` |
| 27 | `a01f18d9-5ab6-484d-9ce3-9eb9bad3244a` | 2026-11-04 13:45:39 | project_audio | 96044 | `63dc52d963f66496` | `blobs/63/63dc52d963f66496178089b1e47d4ef89524481a510d8f8aee9913f06e601a34.wav` |
| 28 | `1ed8e06a-a8dc-4804-84d2-868ededf7074` | 2026-11-04 13:45:40 | project_audio | 96044 | `d786d671b9efa77a` | `blobs/d7/d786d671b9efa77ab10620645fe4cbca1d4552490b745cd5e473d35f69de3d74.wav` |
| 29 | `5a49ae14-748a-46e2-8744-c3579e96a5f7` | 2026-11-04 13:45:40 | project_audio | 96044 | `c54062d21a227b00` | `blobs/c5/c54062d21a227b00ef7e3f002b75dcbdbd895e39907f17740e740d2e60738867.wav` |
| 30 | `1b25c4f0-4e93-4d7e-ad62-4ee397a6d65c` | 2026-11-04 13:45:40 | project_audio | 96044 | `0f934cc6963409ad` | `blobs/0f/0f934cc6963409adf9215b0e59ec39982c1064e59d802c180bc6c10c045b465a.wav` |
| 31 | `157649b5-9712-4ac7-8101-27417903ca95` | 2026-11-04 13:45:41 | project_audio | 96044 | `4b12a1f160467298` | `blobs/4b/4b12a1f160467298de4aba9c480723e2b025b79147a4f8d998670f556064d4a9.wav` |
| 32 | `a8b988a2-4118-4016-94a0-9692babea270` | 2026-11-04 13:45:41 | project_audio | 96044 | `60e36e85821d1112` | `blobs/60/60e36e85821d11121ceb0b67fb4a74d0f661b9cb096701ef7cb147e8fd03215f.wav` |
| 33 | `fc5c5149-613e-42a2-9490-93e5b46dc028` | 2026-11-04 14:01:58 | project_audio | 96044 | `7840182e38fc12f1` | `blobs/78/7840182e38fc12f1541be174a8139079716137d4478b5fc1fd0d20737c0b2982.wav` |
| 34 | `c58e7e97-9848-4ff0-96fc-c9adfa947211` | 2026-11-04 14:01:59 | project_audio | 96044 | `26ce8118c142678d` | `blobs/26/26ce8118c142678d3249398dca08b582c5d127753cb1fc0a0c490d781f2037be.wav` |
| 35 | `9c675469-ba14-4f68-9090-a54dec87ecbf` | 2026-11-04 14:01:59 | project_audio | 96044 | `9973e7858446ea2d` | `blobs/99/9973e7858446ea2d80d660c4ced718d28c925049da462e59e9d489ddc570af12.wav` |
| 36 | `8b55a7f4-f968-45de-a0fb-4d78236cef12` | 2026-11-04 14:01:59 | project_audio | 96044 | `612faa82d63b5172` | `blobs/61/612faa82d63b51723921f02058b6397e12dbc71af6466e58ba06bdce9a6cd917.wav` |
| 37 | `72bbc41f-7f9e-4671-9718-7d00da655511` | 2026-11-04 14:02:00 | project_audio | 96044 | `a9289054b33c5c1c` | `blobs/a9/a9289054b33c5c1c4e56e5c1c82687f4a33da729bcea3d976499ab3ad658e2b8.wav` |
| 38 | `6917fb70-aeba-4123-ba71-682f9946bc37` | 2026-11-04 14:02:15 | project_audio | 96044 | `3d5f690dad9fe488` | `blobs/3d/3d5f690dad9fe4884d567c2674570912c4ffce89b34060b935c265e56a101619.wav` |
| 39 | `5c7129eb-a64f-4801-904f-d9ee9b6667d9` | 2026-11-04 14:02:16 | project_audio | 96044 | `57a052ba36a21b57` | `blobs/57/57a052ba36a21b576474c433f187c2dc11d47b3ea5a4b5fa267a288b2487138e.wav` |
| 40 | `155b88d3-0d2e-4d02-bb04-973e49355007` | 2026-11-04 14:02:16 | project_audio | 96044 | `859a9577cd67835e` | `blobs/85/859a9577cd67835e5467486eef001f9e5b09bd53eeeb9f828784befb90428aa4.wav` |
| 41 | `c99d4329-bb2e-4e8b-bac2-8e257d7b1fce` | 2026-11-04 14:02:17 | project_audio | 96044 | `0d1f6e0297b3ece6` | `blobs/0d/0d1f6e0297b3ece663ba5b716fdea46db383e18f90b9aa0669e84a1e85af18fd.wav` |
| 42 | `0636085e-3d4a-4cfb-b40d-862be09ea399` | 2026-11-04 14:02:17 | project_audio | 96044 | `d14c33406baff1aa` | `blobs/d1/d14c33406baff1aabef2d374f72131eef426d82c89c13ab026b106f3b1af9296.wav` |
| 43 | `6f80c7e5-7ee2-4cd2-9f68-b5524b6ffe13` | 2026-11-04 14:03:06 | project_audio | 96068 | `72edf56578519ebf` | `blobs/72/72edf56578519ebf0879b5e64e72b22ac7a4546330b48263aba1bee21a1598a4.wav` |
| 44 | `146200a9-7c16-44cf-8f41-ddd6d0c2d252` | 2026-11-04 14:03:07 | project_audio | 96068 | `8a64cc36b60bea17` | `blobs/8a/8a64cc36b60bea17a54fa239bee4a423600e843298b7992c70716a2c4c25348e.wav` |
| 45 | `f4712fcb-7a15-4bf9-b09c-687695e42236` | 2026-11-04 14:03:07 | project_audio | 96068 | `9ac06a3afd5bc8f3` | `blobs/9a/9ac06a3afd5bc8f3ec44fef6b9da36a1a9796c940207ce0d3b49257cfce552b8.wav` |
| 46 | `ffd284d7-cc20-4b15-b854-b6498cd977f7` | 2026-11-04 14:03:07 | project_audio | 96068 | `723dd50323169f60` | `blobs/72/723dd50323169f60223fd3dc24082d1831240a35250cfa22378bee8c39a01f0e.wav` |
| 47 | `76912991-1dea-4941-b556-1674686bf56f` | 2026-11-04 14:03:08 | project_audio | 96068 | `b2551769bc0b8b10` | `blobs/b2/b2551769bc0b8b10bbc4caa26738ad6d352498b91aaf8fc3d781450d51ca0ceb.wav` |
| 48 | `ca4fe589-c474-42d5-ba01-f7d0bfddcd84` | 2026-11-04 14:03:08 | project_audio | 96068 | `4d576e4ac5bd19ac` | `blobs/4d/4d576e4ac5bd19ac8ff7eb5e49e46e97ee89fe69f33c8d80bd2d125e4cce4f06.wav` |
| 49 | `4c27c451-83ad-4c8f-b787-862a98295f8e` | 2026-11-04 14:13:19 | project_audio | 96068 | `d664795d39a6bc07` | `blobs/d6/d664795d39a6bc0711a19d09ba07ee9a57647f82f4507c890c825910fd482035.wav` |
| 50 | `949bacd8-c6af-49f4-ad08-94bafb298548` | 2026-11-04 14:13:19 | project_audio | 96068 | `48ed13b65f6a2b1a` | `blobs/48/48ed13b65f6a2b1add36e085fcdea5a40586bc2aebc234431790c3ec8352a9c1.wav` |
| 51 | `ac913e05-416e-4a22-be9f-dfddb7dc0f3a` | 2026-11-04 14:13:19 | project_audio | 96068 | `7064dcd266913e13` | `blobs/70/7064dcd266913e1312c93cbd0f0836686844b911c9328d56cef7383d19175147.wav` |
| 52 | `86de709e-3bdd-42b3-aacf-87f4893685f8` | 2026-11-04 14:13:20 | project_audio | 96068 | `3175cdd411ab0ef3` | `blobs/31/3175cdd411ab0ef366bc325242ca09b03f255e22ad2609f82cf45e26fd6e9cc9.wav` |
| 53 | `5858df94-cce0-4f3d-811f-f96037196d96` | 2026-11-04 14:13:20 | project_audio | 96068 | `2c10a297e9f027ec` | `blobs/2c/2c10a297e9f027ecde8010c72ee9e1f99f31ec4a0488b896a30c4bb73a1ec8d2.wav` |
| 54 | `969289a9-29dd-4df9-9b46-527531bf2267` | 2026-11-04 14:13:20 | project_audio | 96068 | `007ef5bf16a91045` | `blobs/00/007ef5bf16a91045513bf1e3c3b22451489eaad35c82a5ffcca0b6d5006cb6e2.wav` |
| 55 | `d2233d32-7cb1-4833-8946-db6a710f74bd` | 2026-11-04 14:26:36 | project_audio | 96068 | `ed86a94135245d82` | `blobs/ed/ed86a94135245d82db76cffadfc0e59717f9169a8f2a69e741af34d1b30829d7.wav` |
| 56 | `2b08c331-3a14-4ccc-87a4-8fe5145e95ab` | 2026-11-04 14:26:36 | project_audio | 96068 | `4f7946ff58ab7c57` | `blobs/4f/4f7946ff58ab7c57c24835ae5c2d076d7b72d819caf4baf25a7fe453d7a27620.wav` |
| 57 | `ec57258d-3bf4-4a5b-9d72-9bb82482b62c` | 2026-11-04 14:26:37 | project_audio | 96068 | `6ef6f741da0c7624` | `blobs/6e/6ef6f741da0c7624bdfe2065e4736dfb20e2453c81162fd89c23a3c45aaf21e3.wav` |
| 58 | `25070999-8d18-484d-85c4-752171c507b2` | 2026-11-04 14:26:37 | project_audio | 96068 | `8062c5beb6194a65` | `blobs/80/8062c5beb6194a65fda296b5fa5b8de4e5044a879c13f9cafb1702213d479945.wav` |
| 59 | `293355b4-de4b-467b-9961-5576fa4b17af` | 2026-11-04 14:26:37 | project_audio | 96068 | `951feddae4ee2bf9` | `blobs/95/951feddae4ee2bf99d192499f6477ef1d14099b93ab4a69cecae1e217504417b.wav` |
| 60 | `488cb607-8eac-4930-9e74-4ed9c8aaecb7` | 2026-11-04 14:26:38 | project_audio | 96068 | `ac813dc9ef304d16` | `blobs/ac/ac813dc9ef304d16b7a63a40c979cda024f9ebd46b1bba2eddb51a0f1013529e.wav` |
| 61 | `30d93fe2-c31a-43d7-922d-709b5d6ca59a` | 2026-11-04 14:58:33 | project_audio | 96068 | `d2ddef8fdc1c34c8` | `blobs/d2/d2ddef8fdc1c34c8a7ea21b2c8cd020b7dc1e4e938c391074bfc08893839ee5e.wav` |
| 62 | `0a4c47fd-1c71-4af0-bc1b-ce99a6a8fe2c` | 2026-11-04 14:58:34 | project_audio | 96068 | `a1672630c556bb2a` | `blobs/a1/a1672630c556bb2ae3121703d496fece026a689218ffcea069a1aeae9a5db527.wav` |
| 63 | `44fdfa4e-9191-494f-9bec-90c52182ee60` | 2026-11-04 14:58:34 | project_audio | 96068 | `a3febd8e2b96329a` | `blobs/a3/a3febd8e2b96329a5f7f8a39d8c03facb080a98bc255ec66bed56fdd0d09c97d.wav` |
| 64 | `805a8c35-82f4-4dd3-968d-3fba04526b32` | 2026-11-04 14:58:34 | project_audio | 96068 | `2750f3b0d87d9320` | `blobs/27/2750f3b0d87d9320efb0a10a9276613d03cc345f0d6c30107c91ee2e4e8ccc13.wav` |
| 65 | `2e469717-0fd2-4fa1-a33a-4b765c8e203e` | 2026-11-04 14:58:34 | project_audio | 96068 | `81da48b1cd0bc905` | `blobs/81/81da48b1cd0bc905b01e811e4a7636ed90f3d247ce6e7a7c16806b9a32d5bc59.wav` |
| 66 | `b55e7df8-d80d-4538-ba2e-b690d663351a` | 2026-11-04 14:58:35 | project_audio | 96068 | `9f32667b49d48d55` | `blobs/9f/9f32667b49d48d550684344b6563683c907198a0423f4ecd99156c6996fb48e0.wav` |
| 67 | `896dd480-5a29-4b98-a5f2-c06da4d4ba4e` | 2026-11-04 15:06:35 | project_audio | 96068 | `c8c87f7ab653c701` | `blobs/c8/c8c87f7ab653c7011ee837efa25cc4698cbd7549794d7bb146d7155ac0f61027.wav` |
| 68 | `8a48f252-3c51-411c-856d-f5674dfe7dfd` | 2026-11-04 15:06:35 | project_audio | 96068 | `acd3d7f01d199133` | `blobs/ac/acd3d7f01d1991330c2181a75e0ebf50b768cbb5d00a4d47118d44e5644ddadc.wav` |
| 69 | `0bd9e0cb-556e-439d-9338-a901f1e9bbf8` | 2026-11-04 15:06:36 | project_audio | 96068 | `788e9e18bf805b4f` | `blobs/78/788e9e18bf805b4f971dc9a0f94a8689a419d9db293d3723f9b82fb882aa93e7.wav` |
| 70 | `900e04a6-f440-41b9-b47e-53b2f9216542` | 2026-11-04 15:06:36 | project_audio | 96068 | `f9da74d1ff22568f` | `blobs/f9/f9da74d1ff22568f0ed700e05a9d198dfe7fd214793cb73fd437256a11f44e39.wav` |
| 71 | `706fc3c7-ae57-4aec-976c-07cc6b34fb54` | 2026-11-04 15:06:36 | project_audio | 96068 | `b8c69c6103e2e9ca` | `blobs/b8/b8c69c6103e2e9ca216b32e827341a7d73644812176534ddf9e58be401a70357.wav` |
| 72 | `8f328a41-286d-4c4e-b37d-6577bcbb5272` | 2026-11-04 15:06:37 | project_audio | 96068 | `ef08be5fcfdd01ca` | `blobs/ef/ef08be5fcfdd01cac8224df438838a549ee2c74fe4932dbbe9288e44707d4c12.wav` |
| 73 | `05bca800-d58d-4ffd-8524-3b3d6215a732` | 2026-11-04 15:17:09 | project_audio | 96068 | `c84e2c975250f8d8` | `blobs/c8/c84e2c975250f8d8db184a1d80fe2da2a4ef45246217c81631957b7f56bb733c.wav` |
| 74 | `ca76287d-4386-4bb4-b44b-1bab0b2dbb10` | 2026-11-04 15:17:10 | project_audio | 96068 | `d24c9de9e3de1abc` | `blobs/d2/d24c9de9e3de1abc6e0e0d960cd6ed475612cd6df2c8cd5f32ec717eb68dfdbe.wav` |
| 75 | `3439bc07-4947-477b-be3e-3556a285b2d8` | 2026-11-04 15:17:10 | project_audio | 96068 | `9f7e968c25d67eac` | `blobs/9f/9f7e968c25d67eac9274cf6a036c7f15837489dc205b43f4aff70e791dffabd4.wav` |
| 76 | `38d97fb4-ccdb-455f-92c2-0513070b8b1d` | 2026-11-04 15:17:10 | project_audio | 96068 | `a5f2b2468df26f3c` | `blobs/a5/a5f2b2468df26f3c93eb266107af9ecb661f46ed7e6e61b5bf5ef9bd95e46ac1.wav` |
| 77 | `bf4e3444-d652-4fb4-8307-c30d07777d44` | 2026-11-04 15:17:11 | project_audio | 96068 | `abd31a738d8e52c2` | `blobs/ab/abd31a738d8e52c2fe278e03ee8c6e10d39c36ba8ab58c67f8077d622c9b4e60.wav` |
| 78 | `769cad66-ed83-49b1-839f-063bf0739540` | 2026-11-04 15:17:11 | project_audio | 96068 | `44a2c03b55dfb655` | `blobs/44/44a2c03b55dfb655ad541abffef67605721b02cda6e496a13b8d8a85f449ce81.wav` |
| 79 | `99ca376f-f8bc-4f05-b241-37072d4ec7fa` | 2026-11-04 15:25:44 | project_audio | 96068 | `b5f5486e6af157ae` | `blobs/b5/b5f5486e6af157ae2a6f4f27e2b187d4c50f5fb10fdb5846f3f9e8cb5d3e9a87.wav` |
| 80 | `cb910899-c0e4-4573-b1e6-adc665ee9242` | 2026-11-04 15:25:44 | project_audio | 96068 | `809687a6c33e5bcf` | `blobs/80/809687a6c33e5bcf74bd5940262c9006ae8de2097683b8796d8d8d2ce4d689f0.wav` |
| 81 | `715ca10f-5b3d-439f-a556-fbdc468d217a` | 2026-11-04 15:25:45 | project_audio | 96068 | `e475cae08bdfa298` | `blobs/e4/e475cae08bdfa2983a10c43e461002475cf4650978d736134cdb1b7eb9da1cb4.wav` |
| 82 | `a480650d-d1fb-4650-abff-399c3745de83` | 2026-11-04 15:25:45 | project_audio | 96068 | `faeb711cb0960fed` | `blobs/fa/faeb711cb0960fed1d733c888f316290e35863b0394076ac2cee5f53dea7e00d.wav` |
| 83 | `e06c0abd-bb2d-4078-b204-b8d327424cbd` | 2026-11-04 15:25:45 | project_audio | 96068 | `436951a8c84c8639` | `blobs/43/436951a8c84c863977eed3e2e9c9d799855672bb3801b84f1f2215444166d845.wav` |
| 84 | `0c95ded5-267b-457c-8988-714d839a1fdf` | 2026-11-04 15:25:46 | project_audio | 96068 | `f1bd80399affdd33` | `blobs/f1/f1bd80399affdd3361961420af8b345745d270f403cf39d8f39f1c25526be8cf.wav` |
| 85 | `a5cc0c06-fc4f-4a88-944a-a901fbd4bf3a` | 2026-11-04 15:39:00 | project_audio | 96068 | `3e42de365dc4e3b7` | `blobs/3e/3e42de365dc4e3b73c70df21447bf56b4702128b2123b4d078373d30f6085a7e.wav` |
| 86 | `7e8f9d0d-233a-485c-92a7-677d4abd346a` | 2026-11-04 15:39:01 | project_audio | 96068 | `887a49c193022d93` | `blobs/88/887a49c193022d93efcd193d6deb724bad0ca31d2136aeeadb3f2abcd7040a2e.wav` |
| 87 | `50ee3d67-f0bb-47c8-9353-2267da4cb400` | 2026-11-04 15:39:01 | project_audio | 96068 | `88c565d4e256cb8b` | `blobs/88/88c565d4e256cb8b4cb5cc616d2e81d72ee23dbe1f35f015be6343b281ea43b1.wav` |
| 88 | `8326d6c4-2b26-4535-afc2-b15c46637a96` | 2026-11-04 15:39:01 | project_audio | 96068 | `86f849e37bb8f365` | `blobs/86/86f849e37bb8f365c6394897c485557f346fcfca0d939a786278c476d4deb10d.wav` |
| 89 | `a65a843f-3f8b-473d-b1d5-ed1c419e2b8b` | 2026-11-04 15:39:02 | project_audio | 96068 | `d5e77e2f0c7f7ff7` | `blobs/d5/d5e77e2f0c7f7ff7acc8179f8371cff5a33691c0bf8fd36235bbd2bfaf11df4d.wav` |
| 90 | `53a5816d-78e9-42ac-98fb-ad8f702dc298` | 2026-11-04 15:39:02 | project_audio | 96068 | `6ed19027d42395f1` | `blobs/6e/6ed19027d42395f1b6795e12e004ba811aa77c7800473b2c266a714eb5f83243.wav` |
| 91 | `90c0b7d5-38b1-4c20-9b10-c8a476a5f508` | 2026-11-04 16:26:19 | project_audio | 96068 | `4ee4590dfdf8987f` | `blobs/4e/4ee4590dfdf8987f09a222cd1dd72ea6313b6b4901968031b321ba13d1f7f3c6.wav` |
| 92 | `b2c83dcb-fd9b-43e7-bc48-bee9c665df32` | 2026-11-04 16:26:19 | project_audio | 96068 | `a96bef9132c6173e` | `blobs/a9/a96bef9132c6173e6c6d6847238594d1bc0d5cb5e06fdc2f26965a51a137de10.wav` |
| 93 | `87d4b217-6aa5-4923-a388-147d1550d1ac` | 2026-11-04 16:26:20 | project_audio | 96068 | `e15b50bcff5361a6` | `blobs/e1/e15b50bcff5361a6788a60cd96c0c32585e5264da7a5a46478f733b755981ae6.wav` |
| 94 | `333c4b22-2c77-4f28-ab0c-fde33306c56f` | 2026-11-04 16:26:20 | project_audio | 96068 | `c2e36357f6e87651` | `blobs/c2/c2e36357f6e87651d6f0baaeb8809a894cd2df90ee4a8380da171e55b84293af.wav` |
| 95 | `d01613b5-8b37-4757-947a-b298353c919e` | 2026-11-04 16:26:20 | project_audio | 96068 | `206d536184e8860e` | `blobs/20/206d536184e8860e72a06c2dd76de50f86c9311d91f1fdfa7b0adb52e53a2464.wav` |
| 96 | `8ada17e9-dcff-4ea4-9b4d-46c781636168` | 2026-11-04 16:26:20 | project_audio | 96068 | `2b17ab04b9ca663a` | `blobs/2b/2b17ab04b9ca663aa0e3e6d4ee3bbc96d19217e8e60715f7c0b0b65a85efaf85.wav` |
| 97 | `dc5fab0e-e8eb-4de7-b2eb-9a1741b5eb4a` | 2026-11-04 16:26:54 | project_audio | 96068 | `54f1721600f3d594` | `blobs/54/54f1721600f3d594680ebed944cc2ade457881d4b24a831c1157b23da9e36ddd.wav` |
| 98 | `5f4ebdbb-b4cd-4b8a-8d96-00771ea66e24` | 2026-11-04 16:26:54 | project_audio | 96068 | `e7fa80ec20911413` | `blobs/e7/e7fa80ec209114137603be5519bc487b2d246f8eb8ee283887622f10fef73d4d.wav` |
| 99 | `f9c5a774-7047-4ec4-b439-33fe9f98c348` | 2026-11-04 16:26:55 | project_audio | 96068 | `8bfadecd104dc94d` | `blobs/8b/8bfadecd104dc94da9cc9e5304168afe44eb17104c2859a4b0120a1a074011b9.wav` |
| 100 | `a357b3b5-e645-4e69-b563-aab737d339f5` | 2026-11-04 16:26:55 | project_audio | 96068 | `7059618126396a31` | `blobs/70/7059618126396a31a8c7409ea57c633710dddc0a065c35c2c3d75de9612bf291.wav` |
| 101 | `7b01126f-d63f-44cb-b814-820a67d89fc7` | 2026-11-04 16:26:55 | project_audio | 96068 | `c7a1601a4c46c6d9` | `blobs/c7/c7a1601a4c46c6d9e5cff48fdb49e880b50c3c3b053c1cde7e10e56a4158cc42.wav` |
| 102 | `c0658694-1506-442c-9eb0-57531d54bddd` | 2026-11-04 16:26:56 | project_audio | 96068 | `6bb55fbf72c86373` | `blobs/6b/6bb55fbf72c86373f1748d0e7a65e67e327cb00efc70f52a5ae5bd6c50a89fd5.wav` |
| 103 | `1084d1c2-0692-440d-ba71-db73c6051773` | 2026-11-04 16:46:45 | project_audio | 96068 | `8ae4296cf093b4b1` | `blobs/8a/8ae4296cf093b4b128590497d0a18cf96598a8b19c2e3ddd617e6d90a88c8050.wav` |
| 104 | `4d8e3d44-09aa-455c-8479-4aa94a52508f` | 2026-11-04 16:46:46 | project_audio | 96068 | `67c44732d4e492f3` | `blobs/67/67c44732d4e492f358b17eb58f70bbe61a5019ab656ff0df0f578c03091f79b3.wav` |
| 105 | `b48f737a-4191-423a-9239-d5f6aa4b3908` | 2026-11-04 16:46:46 | project_audio | 96068 | `c21910aad0aec43b` | `blobs/c2/c21910aad0aec43bc235d246e7645bb99accbb3f7bc306e527d59bd676f1ba07.wav` |
| 106 | `a2766fb1-e295-43f8-badb-996754e53403` | 2026-11-04 16:46:46 | project_audio | 96068 | `19100fb2b1950ec3` | `blobs/19/19100fb2b1950ec30bc8fcf14e7c29c1464da693dfce24d0c6d98c69b42cde6a.wav` |
| 107 | `99bbc913-35b5-4cfa-bd8f-99f17f7e43e8` | 2026-11-04 16:46:46 | project_audio | 96068 | `f5e65bc87b6cde64` | `blobs/f5/f5e65bc87b6cde645ef03cb98f1015225399d282e9a1b1d68c08202f706c49ca.wav` |
| 108 | `4f1e2f91-17b7-405e-a865-2e61770e47d1` | 2026-11-04 16:46:47 | project_audio | 96068 | `32aab325fbf90c96` | `blobs/32/32aab325fbf90c961b3eb581a9b5576d024a4639ee326fa2c673e142023b8a1c.wav` |
| 109 | `b38248ba-ec93-4185-9e99-eb668cea4c2f` | 2026-11-04 16:51:25 | project_audio | 96068 | `a599c094182853fa` | `blobs/a5/a599c094182853fa4eb1250b36dabc99e718d02a4a4e1a0c51dcd139811f761e.wav` |
| 110 | `e8e22840-da55-4777-92a6-874fe1425e78` | 2026-11-04 16:51:26 | project_audio | 96068 | `bca09726b1aa1158` | `blobs/bc/bca09726b1aa1158e81dcf8d1500b353a674b27752877ebe150db345bb2c8d31.wav` |
| 111 | `c6d75be7-6dbd-486e-91a8-6dae838c0db0` | 2026-11-04 16:51:26 | project_audio | 96068 | `b7aa70a925f252ab` | `blobs/b7/b7aa70a925f252ab264b36f5d95ef3a2d9233abffa0d0f061095d1a36d511945.wav` |
| 112 | `ac287d7f-85c2-471e-b3e3-6293246f2851` | 2026-11-04 16:51:26 | project_audio | 96068 | `722c2b93ad8ddb14` | `blobs/72/722c2b93ad8ddb14009b0e11c6f9e06b496ddcdb265024014777a86027a7ebd4.wav` |
| 113 | `2decde33-c542-489b-8f90-373cf2bb67ce` | 2026-11-04 16:51:26 | project_audio | 96068 | `66b8e4274fe7a8d6` | `blobs/66/66b8e4274fe7a8d634b2c73756fdbc9a5757ab66860dce3c195323bc21a5dd0e.wav` |
| 114 | `e4478d7d-65fb-405e-8ccc-b49f5d0a0463` | 2026-11-04 16:51:27 | project_audio | 96068 | `57238f93dc6ffcd0` | `blobs/57/57238f93dc6ffcd0d6e4ac6ed4d92402db85d40ad35ac53ba82f85302351fa98.wav` |
| 115 | `52890693-0819-4dee-943e-982c009755ff` | 2026-11-04 17:04:39 | project_audio | 96068 | `7d45b69cb793ce32` | `blobs/7d/7d45b69cb793ce32a067579f6c37387cfb3ad9854ca85a7af8d589bd969d7555.wav` |
| 116 | `5e619530-52ea-43a0-92d8-b6cae1b51d95` | 2026-11-04 17:04:40 | project_audio | 96068 | `bf8ae24c0878afdf` | `blobs/bf/bf8ae24c0878afdf447070228bc950fe637de567e045fe16596d0bec5b33c88f.wav` |
| 117 | `fdab9cdd-a2d5-4fa8-9e7f-91d7cd8410eb` | 2026-11-04 17:04:40 | project_audio | 96068 | `474fe7cf288caacc` | `blobs/47/474fe7cf288caacc5d3cffe11732dcc73047b1b1c9b4f834a2fac378ef216492.wav` |
| 118 | `426fdf43-209d-443d-9da9-6cc43493175f` | 2026-11-04 17:04:40 | project_audio | 96068 | `32aefa4a6784b6ba` | `blobs/32/32aefa4a6784b6baac8c461affd43242cb49132a6f4e5a3c3424b71c57e3956e.wav` |
| 119 | `a347cb4f-1a06-4961-b095-d1d12e9ed089` | 2026-11-04 17:04:40 | project_audio | 96068 | `20ce52c7cb9deacc` | `blobs/20/20ce52c7cb9deacce8576d462f49227973fff7bc65e188ef869998a7cc824edd.wav` |
| 120 | `4662b050-44b3-42ec-a7da-de46e094f6a6` | 2026-11-04 17:04:41 | project_audio | 96068 | `e8cae0b07a2b4a05` | `blobs/e8/e8cae0b07a2b4a055b175c06072dd4fef03a1105171ac8696af6a119eae96c89.wav` |
| 121 | `610c2848-f413-41d1-acf4-0d3741ade9c6` | 2026-11-04 17:11:29 | project_audio | 96068 | `8e30cee138cd0619` | `blobs/8e/8e30cee138cd0619693b3816eae44e01e55caf92dc3420ede4b2cffc17720fcc.wav` |
| 122 | `30b8966d-2d79-4d15-a4e1-d939f3795d99` | 2026-11-04 17:11:29 | project_audio | 96068 | `4698718416da841e` | `blobs/46/4698718416da841ea744d0a5d8a57ef2c7a9884aed8a1577a524b4888678119c.wav` |
| 123 | `7cd36e03-d7eb-454d-ba20-f261fcfe5636` | 2026-11-04 17:11:30 | project_audio | 96068 | `fbb41f559ac8a2f2` | `blobs/fb/fbb41f559ac8a2f23278f1fe8b1203f8d346f6cd275133e149805e7586eb0907.wav` |
| 124 | `6ad57aee-ba5c-4ff8-9b38-799ba77e8659` | 2026-11-04 17:11:30 | project_audio | 96068 | `3168775885811d89` | `blobs/31/3168775885811d89433d0a006d6c629a035256426201c07aa9ee3e3f12802f3a.wav` |
| 125 | `83e09044-3173-406c-b51d-5bfe5b29f2c5` | 2026-11-04 17:11:30 | project_audio | 96068 | `691403f76611a5c9` | `blobs/69/691403f76611a5c9c278cb7e2ded3b91d742d8adbd263f1bfedd2bf6814df549.wav` |
| 126 | `86dffd73-f99e-463a-8f91-845bc8f371a4` | 2026-11-04 17:11:30 | project_audio | 96068 | `e16af81348525e9a` | `blobs/e1/e16af81348525e9afa380551038b2d951dbdb34d635632b2cc654c1f834b95ea.wav` |
| 127 | `bd24eb5c-59fd-4c45-8e24-2f7a633aac00` | 2026-11-04 17:14:44 | project_audio | 96068 | `eb17a986f68a2f78` | `blobs/eb/eb17a986f68a2f789e96f66f1a02d9abd1b1d4a98b833c4377cedcd84220762d.wav` |
| 128 | `fa068dc9-92c1-4883-afe4-ec039628e37e` | 2026-11-04 17:14:44 | project_audio | 96068 | `3153ca44e3a00cc7` | `blobs/31/3153ca44e3a00cc7e049738baaf3e7731ea41d439b472f1911eb00a6ff6a558b.wav` |
| 129 | `3e806bb2-3046-4db5-b06c-6762301cfde6` | 2026-11-04 17:14:44 | project_audio | 96068 | `7049b6155d1ce4d9` | `blobs/70/7049b6155d1ce4d974018c92d092ff236b1bd3720444df7859941d1d394e1d9f.wav` |
| 130 | `86259f14-8869-4c13-b0f1-4a21a9c9c9a7` | 2026-11-04 17:14:45 | project_audio | 96068 | `ac4a2cd9659eec9f` | `blobs/ac/ac4a2cd9659eec9f55b5705841f593f7142cdabaea3844280b025ead7777c151.wav` |
| 131 | `08cea66f-961a-4b13-a2f0-ada52676174a` | 2026-11-04 17:14:45 | project_audio | 96068 | `aa6c16969dc36a20` | `blobs/aa/aa6c16969dc36a20f4d59be051a68a5842215b90ca8c6679f4862d4732d5b23d.wav` |
| 132 | `04f840d1-56e9-4762-b7d9-593fad37920d` | 2026-11-04 17:14:45 | project_audio | 96068 | `a9473049449fa9b4` | `blobs/a9/a9473049449fa9b4fcce2a87161f68b4a80cc8380f2e33ad5a93e317cbeb4167.wav` |
| 133 | `104bd8a9-96ce-4948-9adc-ba3bf0165c38` | 2026-11-04 17:20:34 | project_audio | 96068 | `6e1b604a0dd84dd1` | `blobs/6e/6e1b604a0dd84dd1e8f39e8f26d70ad008273498df906e318190734516cab10d.wav` |
| 134 | `bf118b77-3e48-41c5-9447-3f98630d0378` | 2026-11-04 17:20:35 | project_audio | 96068 | `279026380ee523c6` | `blobs/27/279026380ee523c6061b70e7b6211e004d4a18e74c08a3864a70d8f58b1b151b.wav` |
| 135 | `2902f5d0-31a7-42d3-af35-6ce4c8af2277` | 2026-11-04 17:20:35 | project_audio | 96068 | `65648e39bc6292ea` | `blobs/65/65648e39bc6292ea7bd4f7f5ed6eb6e9d5d629ed545db84fae74230d75836118.wav` |
| 136 | `3a04fcca-279c-4485-86eb-95deccab0676` | 2026-11-04 17:20:35 | project_audio | 96068 | `af854fe8009d5ec7` | `blobs/af/af854fe8009d5ec76be211c92067aabb402c572fc659093a03675a9974ed2ad5.wav` |
| 137 | `8d4f0ab0-c237-4708-8306-6de150352bd6` | 2026-11-04 17:20:36 | project_audio | 96068 | `716702c94710c1f0` | `blobs/71/716702c94710c1f0ef7a5e52af0644491678f1a43de5411d7853cba29fa7553d.wav` |
| 138 | `d6650f59-146c-4d70-ac15-cb72bb235514` | 2026-11-04 17:20:36 | project_audio | 96068 | `9fdb10a4f91a77b4` | `blobs/9f/9fdb10a4f91a77b4ec89b84405ec39075f261f12b3394718765882e28b108622.wav` |
| 139 | `1167f084-e579-4154-ad95-93a6992ad6ec` | 2026-11-04 17:31:34 | project_audio | 96068 | `74cc55cd22b93334` | `blobs/74/74cc55cd22b93334a767992faa06d5bb56dbf177b18c403a16e0d5b6a280d077.wav` |
| 140 | `9001faec-6b94-431e-9748-69c2962ba3d2` | 2026-11-04 17:31:34 | project_audio | 96068 | `7ead95fb7be88ee8` | `blobs/7e/7ead95fb7be88ee8b64043e0016112beb4e454cec993d2c443d5d5b4b0f4e907.wav` |
| 141 | `5ccbbcd1-6ce5-4333-8c11-7c5b1c752010` | 2026-11-04 17:31:35 | project_audio | 96068 | `ecd25910705d4343` | `blobs/ec/ecd25910705d4343c98702898a769a89bb22999af41d669b3d8de0b5a88f1977.wav` |
| 142 | `db0aeb81-f369-414c-a264-88279c7a71bb` | 2026-11-04 17:31:35 | project_audio | 96068 | `41f8dc1a5620c366` | `blobs/41/41f8dc1a5620c3669fdace01c8cfccaf79742a121a52add652911976c57e9bf1.wav` |
| 143 | `378154cc-3ae7-4d2b-8011-f6240355e91a` | 2026-11-04 17:31:35 | project_audio | 96068 | `53d0aeebc05abda3` | `blobs/53/53d0aeebc05abda311070bd8cd4368ce12c44a6c481da5bd721b846753905e46.wav` |
| 144 | `b1b10b41-1c90-4c82-b4af-beec465b6e9a` | 2026-11-04 17:31:36 | project_audio | 96068 | `72a5edae542b6e81` | `blobs/72/72a5edae542b6e812f92126a105a9ec5b17a4f59122d885448f5575d256ae75d.wav` |
| 145 | `9d00eec2-4f2e-48b0-813e-112b232836bc` | 2026-11-04 19:24:16 | project_audio | 96068 | `577d7becd9752ac1` | `blobs/57/577d7becd9752ac104a9a7a299336e60469c260784ddbfd0d26ec4305c16c4a3.wav` |
| 146 | `38996ffb-9e4e-4069-abb5-5e6c592c6d48` | 2026-11-04 19:24:16 | project_audio | 96068 | `bb1ffb0e28bb95ab` | `blobs/bb/bb1ffb0e28bb95ab2a822e2375c45b76ced42750f587610a83b4c241dea55865.wav` |
| 147 | `15fd166c-d784-4fbc-ae51-8154c7cd682a` | 2026-11-04 19:24:16 | project_audio | 96068 | `0bb41de910cb6876` | `blobs/0b/0bb41de910cb6876d6fd2f0659258cdd5454cfb7b3e93af37a2549a560cba78d.wav` |
| 148 | `e77b45e4-9726-48e5-82be-aabd3a2995d5` | 2026-11-04 19:24:16 | project_audio | 96068 | `9abf6b129fba38c5` | `blobs/9a/9abf6b129fba38c5b438d7f5df05d84ce37e47b611957ea3379ae7bb399721c9.wav` |
| 149 | `3cef62e1-b16e-44f6-9f10-c16b392c9b8d` | 2026-11-04 19:24:17 | project_audio | 96068 | `9ccd2377b9352a58` | `blobs/9c/9ccd2377b9352a5885e44fe69becc75e9fa453cb584f1a76db7483e233c644d2.wav` |
| 150 | `b70ab1fa-e1da-4428-8c6e-cd74f29ff753` | 2026-11-04 19:24:17 | project_audio | 96068 | `2735ae43823e6f23` | `blobs/27/2735ae43823e6f239dc3f147d7e75b047757b4697ca95654ca996701228e2f15.wav` |
| 151 | `60b60925-65e9-4212-babb-9c862bcc5f4d` | 2026-11-04 19:24:35 | project_audio | 96068 | `09b4420aac1cbb87` | `blobs/09/09b4420aac1cbb87bbfb0b59de15d66efa1252f6ab73864748379a5dbae58323.wav` |
| 152 | `3ea39e19-1b34-4ba2-a977-192fd100748c` | 2026-11-04 19:24:35 | project_audio | 96068 | `126510ab3751ca09` | `blobs/12/126510ab3751ca095e3d4d201819568645c8bcc6889b5b4923a5c672d712be4a.wav` |
| 153 | `439d7edb-2509-449f-99d2-a65d5eace8c9` | 2026-11-04 19:24:36 | project_audio | 96068 | `aa08dde1840e8926` | `blobs/aa/aa08dde1840e8926798445b2527564ee3f3277ed705fe62de3283a55276908bd.wav` |
| 154 | `757adca3-ec2b-4d4a-a86e-f6f433eb13e0` | 2026-11-04 19:24:36 | project_audio | 96068 | `92fad05c2b659bd3` | `blobs/92/92fad05c2b659bd330e467d6826f9ff0c4489e4e58ec2f6f616c0c67a49a8c84.wav` |
| 155 | `5464aebd-587a-4b86-a77c-a45ea4b84f51` | 2026-11-04 19:24:36 | project_audio | 96068 | `8ee9969066b3c6ce` | `blobs/8e/8ee9969066b3c6ce30212eff538cb775fb7d84cd9821315c1a2ad87211259cdf.wav` |
| 156 | `6932fc69-55c5-4dea-be2c-b9159ae4ae2d` | 2026-11-04 19:24:37 | project_audio | 96068 | `53f812b8d02f1c84` | `blobs/53/53f812b8d02f1c84378836721803ee5540deae267688d089f54f2b06d881a906.wav` |
| 157 | `212e2309-7dd7-4ef7-8a63-0422c09eeae0` | 2026-11-04 19:25:11 | project_audio | 96068 | `99fa516415d8feb6` | `blobs/99/99fa516415d8feb613d925d402c432ba4c2766342df34c6f1c99a6078d47e947.wav` |
| 158 | `4564baa5-0f48-4256-88f4-78aedf5f77f7` | 2026-11-04 19:25:12 | project_audio | 96068 | `f28c1f325869df42` | `blobs/f2/f28c1f325869df42e4567bc001dc49973801220faff11e9eedad00d7072a0709.wav` |
| 159 | `faa8ff80-fb9a-4819-8aaa-2714de0153b4` | 2026-11-04 19:25:12 | project_audio | 96068 | `9ce4e0fb1654bcf9` | `blobs/9c/9ce4e0fb1654bcf90c426129b58a13e208c4292379e0261a75ac645a20c1ffe3.wav` |
| 160 | `0e834381-fc73-407d-a6a0-b9e954575bfa` | 2026-11-04 19:25:12 | project_audio | 96068 | `6ec739a6120d1044` | `blobs/6e/6ec739a6120d10447cac17dedf22726cf7bfd8f722fe7b130837d37e67cc7b90.wav` |
| 161 | `37f0c88a-079b-461c-b618-5b89e11e555a` | 2026-11-04 19:25:12 | project_audio | 96068 | `88c5964f0539b5a6` | `blobs/88/88c5964f0539b5a659c225a1ea0d49c4615d49d1fecfc03a370c33f432cb8273.wav` |
| 162 | `b1623ea7-453f-4568-beb5-117452ac27ff` | 2026-11-04 19:25:13 | project_audio | 96068 | `4a89038341ed5344` | `blobs/4a/4a89038341ed5344dcc9d06c29d4155ffbf4523e2c74d1dd9343570a2aba506a.wav` |
| 163 | `e83cf733-ea5a-4539-84e1-7fbded4197f6` | 2026-11-04 19:30:16 | project_audio | 96068 | `25cc169aa62f7627` | `blobs/25/25cc169aa62f76275b1648de2b1b57bb2c95d09c2c44a356c324aeb0230337c1.wav` |
| 164 | `cbc901fa-3434-45e7-b6f5-f6118b0af3c7` | 2026-11-04 19:30:16 | project_audio | 96068 | `d09d239574fdf83f` | `blobs/d0/d09d239574fdf83f35c86d282f4a37b9d23a62ba7d7b4caf8de35e0efeb98fc8.wav` |
| 165 | `e1f35f98-44b8-4fc0-bf41-2222551d631f` | 2026-11-04 19:30:17 | project_audio | 96068 | `4fbe3c6249490717` | `blobs/4f/4fbe3c6249490717663bc5899016cf9883a0534c53962ca281da66b14e9be094.wav` |
| 166 | `1aa870a1-16db-4817-a30b-a3164c02b85f` | 2026-11-04 19:30:17 | project_audio | 96068 | `6d1b8e4db69afadd` | `blobs/6d/6d1b8e4db69afadddf5fc4dc89cfa1d75d49c21dfa8d4bdcb49b6002a7e4d493.wav` |
| 167 | `c0599886-5a77-44db-8c55-bec00c534062` | 2026-11-04 19:30:17 | project_audio | 96068 | `79648830f6db9793` | `blobs/79/79648830f6db97938ee97e7ec6c76e5f2c324fa509fda01899573b915c4662d7.wav` |
| 168 | `73bc7c27-889a-4197-a983-0cb98e13c720` | 2026-11-04 19:30:17 | project_audio | 96068 | `afbb5a015cb8dad1` | `blobs/af/afbb5a015cb8dad1b94af0efe578fa3b0811510394109ab29e27712696433291.wav` |
| 169 | `ff4088b7-9e91-4929-9ef6-9413190599f8` | 2026-11-04 19:32:43 | project_audio | 96068 | `7a018a57b93d0355` | `blobs/7a/7a018a57b93d0355418f54337b860d35cb3481e62c9c4990207cfb28cebd5504.wav` |
| 170 | `20fcea37-25e6-4846-99fa-bba90a53e213` | 2026-11-04 19:32:43 | project_audio | 96068 | `3db0e6d1bc4b27eb` | `blobs/3d/3db0e6d1bc4b27eb35a94133c4466c889c1ff6942e277b1137981cbd1a0029ca.wav` |
| 171 | `dcee7a22-d40c-44bf-9c47-7005f8e516a7` | 2026-11-04 19:32:44 | project_audio | 96068 | `4a45207e61bc2dba` | `blobs/4a/4a45207e61bc2dbaa72fc33579aa2d017250c2002a25d60e5efd5893e06a609f.wav` |
| 172 | `15a62e77-4967-45f9-b56f-6b722d9f6bf0` | 2026-11-04 19:32:44 | project_audio | 96068 | `10cb7fadcfb58572` | `blobs/10/10cb7fadcfb58572462ec394a8b04b4283f16029ef39d91527969d965c4cdd49.wav` |
| 173 | `d66991ac-cdf6-4d0c-9e32-fdaa96166862` | 2026-11-04 19:32:44 | project_audio | 96068 | `9369ac01a31cf173` | `blobs/93/9369ac01a31cf17384cc5bf2e700ed0d09ebc736c00b22d76b8b2dadde0db410.wav` |
| 174 | `b02b80f6-5c22-4ee3-bf4a-7dd650713b77` | 2026-11-04 19:32:44 | project_audio | 96068 | `7966859e2cfd9536` | `blobs/79/7966859e2cfd95364cce37933097c017553955bd9389eb7d9ef08a28adf64f98.wav` |
| 175 | `659ec43c-8748-4b91-889d-132feff337e4` | 2026-11-04 20:54:44 | project_audio | 96068 | `4da2d40487e7b178` | `blobs/4d/4da2d40487e7b178f5b2a705c85aefc90b862cbac6bcf94688216ec5a6c3ca9f.wav` |
| 176 | `2c7f70a0-3189-4bea-907a-ade260d0ef7e` | 2026-11-04 20:54:44 | project_audio | 96068 | `587d7d016653d0c2` | `blobs/58/587d7d016653d0c22071bda8da719f06c9d0e57200fe2a817f4739cefc638588.wav` |
| 177 | `147ee556-7f1a-4cd4-83d2-100aeca29fba` | 2026-11-04 20:54:45 | project_audio | 96068 | `4330fb29055425a8` | `blobs/43/4330fb29055425a81bfb2fa41123ff87a5f95f5e1ccbfc0883916637d4baa0a6.wav` |
| 178 | `d5fd64dc-81a9-4f5a-b351-37aacc8be47c` | 2026-11-04 20:54:45 | project_audio | 96068 | `39ac13a961203607` | `blobs/39/39ac13a96120360716df52b01c35fb1296ec44d848506d7998b0b05f7f8e5fcf.wav` |
| 179 | `18d68091-64e1-44f0-b7e1-5459092bbf6c` | 2026-11-04 20:54:45 | project_audio | 96068 | `733341031793e78f` | `blobs/73/733341031793e78fa5c064e7960ebfe8c6b9cfe885bb3c9a13a21954e6fb2891.wav` |
| 180 | `dd22a475-14e8-4aae-abe8-864016409087` | 2026-11-04 20:54:45 | project_audio | 96068 | `3299690aef27eea7` | `blobs/32/3299690aef27eea7d2b249eb45781c5378646026fe70e37c1ccab33ca969adfa.wav` |
| 181 | `0e3f3bc8-1827-4a4e-869d-137b7f5528b0` | 2026-11-05 10:51:23 | project_audio | 96068 | `b6491dd7679741d4` | `blobs/b6/b6491dd7679741d4b96f33ae8329e04427a481dbe1dfa9d79402dc1b1e3daaab.wav` |
| 182 | `c7efec85-8740-491d-8626-5b862f4728b2` | 2026-11-05 10:51:24 | project_audio | 96068 | `5374e9eca371292d` | `blobs/53/5374e9eca371292df4be0546737d681f49c4472d5ded5b47b450b233e074376c.wav` |
| 183 | `8963db22-b1ab-419d-a94a-7f986ed2dbfb` | 2026-11-05 10:51:24 | project_audio | 96068 | `3a60d75866b2e05a` | `blobs/3a/3a60d75866b2e05a3f83cafd79d1a37fad8df4c77cfbe00d2938061381e88a47.wav` |
| 184 | `9e4cf8bb-e5b0-4cfa-b9f4-ab6513752d6d` | 2026-11-05 10:51:24 | project_audio | 96068 | `85c146bb83bcadc5` | `blobs/85/85c146bb83bcadc5ddff579a5820fc96aabc07cd8302573af12433eaa6adf493.wav` |
| 185 | `ed00e3e0-57a3-4b95-845d-6645bf882e5c` | 2026-11-05 10:51:25 | project_audio | 96068 | `8eb86e56e7acf5ea` | `blobs/8e/8eb86e56e7acf5ea64152b9c9e94c583f77c878588f5e8725e679122362513b1.wav` |
| 186 | `6093a716-2000-4c8e-9b49-9be88b7d4f3b` | 2026-11-05 10:51:25 | project_audio | 96068 | `7f81cf5a981cc44a` | `blobs/7f/7f81cf5a981cc44a9079845634af19cc339c0926fdd92a0d094411a9d36d4565.wav` |
| 187 | `b32d4703-a350-4e7f-93e7-16e253d2537c` | 2026-11-05 10:57:33 | project_audio | 96068 | `46db140fcb04d7c8` | `blobs/46/46db140fcb04d7c8bbc071d7cb6e122fd39e88f2518b5ee17af5782af9ec2eb0.wav` |
| 188 | `dce7e081-9174-40b2-9dab-b87b1a92452d` | 2026-11-05 10:57:33 | project_audio | 96068 | `625937f00dfcc423` | `blobs/62/625937f00dfcc423f552a3d26d880c24b64c5a0e007fca83df5bd9c6ee802c66.wav` |
| 189 | `15625e6a-f9fd-49c8-9bc3-28734ed5fb97` | 2026-11-05 10:57:34 | project_audio | 96068 | `bf96b3d83524cf10` | `blobs/bf/bf96b3d83524cf104610fa561603c811de430b06d3b8961622ee16fbfe5674cc.wav` |
| 190 | `0087c39f-2624-483a-a784-4314001327fa` | 2026-11-05 10:57:34 | project_audio | 96068 | `8501d138a3618e3b` | `blobs/85/8501d138a3618e3b1d674701f8f5fd3f92a79ac9294f7750f976211cf18df2c9.wav` |
| 191 | `3d373a42-bcc7-4636-912b-56b7ef17515f` | 2026-11-05 10:57:34 | project_audio | 96068 | `1cdacf0c1d9998fb` | `blobs/1c/1cdacf0c1d9998fb1c14a0f8257e397611736d28b22463ab56a2a4b840326a58.wav` |
| 192 | `1371a208-04ad-4941-a56f-6cfea84cc339` | 2026-11-05 10:57:34 | project_audio | 96068 | `b23f540fd70dab1b` | `blobs/b2/b23f540fd70dab1b4c6db3300a68a426d2e3350cab12453353ffa9b87c51b570.wav` |
| 193 | `a8838dd9-fb66-4c84-8029-1c400465f27d` | 2026-11-05 12:56:14 | project_audio | 96068 | `4662228504348b6d` | `blobs/46/4662228504348b6d5c5e0ac1a5ad7ea3abc4b060bd8f7672a19f473ca6644056.wav` |
| 194 | `10c7a140-0367-40ad-aa78-eb25172a975b` | 2026-11-05 12:56:14 | project_audio | 96068 | `67cbd26c1030e85e` | `blobs/67/67cbd26c1030e85e481005e7f87f429858f7395e36af334b1d70ad0c36e5f383.wav` |
| 195 | `ef9c7e07-528a-407b-a8f8-11fd2e69a07f` | 2026-11-05 12:56:15 | project_audio | 96068 | `b08bf4660203a595` | `blobs/b0/b08bf4660203a595b67db883ebe65800443247d84c182692295379a2eff92b04.wav` |
| 196 | `19bb8830-b41d-4677-9d99-e6421813aaaa` | 2026-11-05 12:56:15 | project_audio | 96068 | `ea42c621fc3ec6c1` | `blobs/ea/ea42c621fc3ec6c11731359af8f02f8b0ea8bfdf3afddcd7b083883746376891.wav` |
| 197 | `8ffdae59-c73c-4437-ab86-e71d86b41b05` | 2026-11-05 12:56:15 | project_audio | 96068 | `54a5bc3641a4d180` | `blobs/54/54a5bc3641a4d18046a69cfc5ea44f1902487b30b019ef77c2429ccf21e0066c.wav` |
| 198 | `fd7017d2-1cf4-42a3-b3a1-84b1174fdcea` | 2026-11-05 12:56:16 | project_audio | 96068 | `f0a97d0fe18ba58f` | `blobs/f0/f0a97d0fe18ba58f81abe995590a32a74238f31569664cfaae9920e76ddca959.wav` |
| 199 | `664a4ed3-8384-4875-bcaf-6b2935b0c46d` | 2026-11-05 13:50:26 | project_audio | 96068 | `a18f2106d674de6c` | `blobs/a1/a18f2106d674de6c931b4266e30b8b3d7e96b7be219e2418bb8898f8b28b5af1.wav` |
| 200 | `43700996-731f-4b04-8da5-73dff7aca1b1` | 2026-11-05 13:50:26 | project_audio | 96068 | `ab5b4b24fb637f63` | `blobs/ab/ab5b4b24fb637f6310dd4f0456e461ebbc08ead5fd86ceacf98b6c00044284f5.wav` |
| 201 | `d67ba348-7a7f-4165-be91-c66ac2a667a3` | 2026-11-05 13:50:26 | project_audio | 96068 | `28062397a17fd5ef` | `blobs/28/28062397a17fd5ef28c8d6c4370547d6ec467b9fad075b52a14854665a2bd7d1.wav` |
| 202 | `003a365b-f449-4187-8d72-29164838582f` | 2026-11-05 13:50:27 | project_audio | 96068 | `c47e3bd50aeb613d` | `blobs/c4/c47e3bd50aeb613da2d867d238f0b7f6f9e4d8169156d537218c03ddbe8e751a.wav` |
| 203 | `02804e65-5182-4774-a99a-4916e00ee9ad` | 2026-11-05 13:50:27 | project_audio | 96068 | `ac0142c6df6225df` | `blobs/ac/ac0142c6df6225df7ea264ba0b14a8ef216d296ef5b457639a317d2a167f988b.wav` |
| 204 | `e48fc3b3-d151-4f00-9474-8e53f01af778` | 2026-11-05 13:50:27 | project_audio | 96068 | `4d8b34b3c7ed408e` | `blobs/4d/4d8b34b3c7ed408e51c42f647c72a43278ca951fff87e634005288f81b5a42d8.wav` |
