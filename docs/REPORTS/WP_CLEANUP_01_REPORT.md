# WP-CLEANUP-01 — Safe Cleanup Preparation / Dry Run

- **Проект:** Mary Studio
- **Ветка:** `fix/wp-stabilize-02-test-isolation`
- **Базовый коммит:** `5e49225` (`5e49225e3ecfd12bd074c79a42bfd07234c0487b`)
- **Дата:** 2026-11-05
- **Режим:** AUDIT + BACKUP + DRY-RUN
- **Статус:** подготовка завершена, **ни одна производственная строка и ни один файл не изменены**.
  Реальное удаление не выполнялось; ожидается разрешение владельца на `WP-CLEANUP-01-EXEC`.

---

## 1. Executive summary

1. Preflight пройден: работа ведётся на ветке `fix/wp-stabilize-02-test-isolation`
   (HEAD `5e49225`), backup-ветка `backup/wp-stabilize-01-2026-11-05` не изменена
   (`09d5635`), рабочее дерево до начала работы было чистым.
2. Подключение направлено на локальную БД `mary_studio` (`localhost:5432`,
   PostgreSQL 16.14 Homebrew, `data_directory=/opt/homebrew/var/postgresql@16`).
   Признаков другого production-хоста нет.
3. Создан и **проверен восстановлением** backup:
   `/Users/vladislavkovalenko/.mary-studio/backups/wp-cleanup-01/20261105T152510`.
   `pg_dump --format=custom` (509 999 Б, sha256 `6fcb7161…`), изолированное восстановление
   в временную БД дало **побайтово совпадающие 25 из 25 таблиц**; временная БД удалена.
4. Подтверждён **explicit allowlist из 7 UUID** artifacts: все 7 существуют, все 7 без
   файлов на диске, все 7 без единой ссылки из других таблиц (полный полнотекстовый
   скан 25 таблиц по UUID, `storage_key` и `sha256`). 197 «вероятно тестовых» artifacts
   в allowlist **не включены**.
5. Все 4 stale worker records живы только в БД: живых процессов нет, открытых lease нет,
   все jobs терминальны. Предложено безопасное конечное состояние `status='retired'`
   (строки не удаляются — на них ссылается `render_attempts.worker_id`).
6. Повторно проверены 3 «unreferenced» файла: два `.DS_Store` — macOS-мусор без ссылок;
   `blobs/20/201bc4b0….wav` **защищён** — это `work_storage_key` утверждённого
   `shot_audio` `61b55fb1-515a-4e65-b1c4-4c27f9a534d0`.
7. Подготовлен исполняемый код очистки `backend/app/cleanup.py` (allowlist, транзакция,
   проверка числа строк, карантин вместо удаления) и 14 тестов к нему. Код **не
   запускался** против рабочей БД: единственный запуск против `mary_studio` — `--plan`
   (только `SELECT` + `stat`).
8. Fingerprints до/после: **25 из 25 таблиц идентичны**, storage идентичен
   (104 файла / 155 662 811 Б / `manifest_sha256=235ee319…`).
9. Backend regression suite: **332 passed** дважды подряд (19.73 с и 19.72 с), тесты
   работают только с `mary_studio_test`.

**Ничего не удалено, не перемещено, не изменено. Разрешение владельца требуется** —
полный список в §13.

---

## 2. Preflight и идентичность БД

### 2.1. Git

| Проверка | Значение |
|---|---|
| Текущая ветка | `fix/wp-stabilize-02-test-isolation` |
| HEAD | `5e49225e3ecfd12bd074c79a42bfd07234c0487b` |
| Состояние дерева до работы | чистое (`git status --short` пуст) |
| Backup-ветка | `backup/wp-stabilize-01-2026-11-05` = `09d56350368d0f577a2d9f79279b0c709ec00634` |
| Коммит backup-ветки | `09d5635 docs: add WP-STABILIZE-01 report` |
| Локальные изменения в backup-ветке | отсутствуют (хеш совпадает с baseline) |

### 2.2. Идентичность сервера и БД

Получено read-only запросом (`current_database()`, `inet_server_addr()`,
`current_setting('data_directory')`, `pg_postmaster_start_time()`).
Пароли и полные connection strings не печатались.

| Параметр | Значение |
|---|---|
| database | `mary_studio` |
| user | `vladislavkovalenko` |
| server addr / port | `::1/128` / `5432` (loopback) |
| server version | `PostgreSQL 16.14 (Homebrew) on aarch64-apple-darwin25.4.0` |
| `data_directory` | `/opt/homebrew/var/postgresql@16` |
| `postmaster start` | `2026-11-04 17:01:03.994379+01` |
| размер `mary_studio` | 14 MB |
| размер `mary_studio_test` | 10 039 kB |

Вывод: это ожидаемая локальная `mary_studio` на loopback-интерфейсе; других
production-хостов в конфигурации нет. **Совпадение подтверждено** — STOP не требуется.

### 2.3. Активные процессы

- `pg_stat_activity` по обеим БД: 5 backend'ов в состоянии `idle` с пустым
  `application_name` (пул запущенного ранее uvicorn) + одна наша read-only сессия.
  Активных записей нет.
- Слушающие порты: `postgres` → `127.0.0.1:5432` и `[::1]:5432`;
  `ollama` → `127.0.0.1:11434`; `uvicorn` (PID 15028) → `127.0.0.1:8000`;
  `vite` (PID 13707) → `127.0.0.1:5173`. ComfyUI (`:8188`) не слушает.
- `ps` по `ltx_worker`, `fake_worker`, `--name cleanup|probe|ltx-1|ltx-accept` —
  **ни одного процесса**.
- Очередь: `jobs` — 49 `completed`, 3 `failed`, 1 `cancelled`; нет ни одной
  незавершённой job и ни одного открытого lease (`lease_until IS NULL`).
- `~/.mary-studio/ltx-worker-state.json` — `{}` (пустое состояние),
  `thermal-state.json` и `thermal-events.jsonl` отсутствуют.

Вывод: параллельных писателей в очищаемые данные нет.

---

## 3. Backup и проверка восстановления

### 3.1. Расположение и состав

Корень: `/Users/vladislavkovalenko/.mary-studio/backups/wp-cleanup-01/20261105T152510`
— **вне** `storage/` рабочего проекта.

| Файл | Назначение | Байт | SHA-256 |
|---|---|---|---|
| `db/mary_studio.dump` | `pg_dump --format=custom` всей БД | 509 999 | `6fcb7161a6df75133521e90246c5f2bd4eafb7ada3c9566b5dae56f2d15e6914` |
| `db/mary_studio.dump.sha256` | контрольная сумма | 163 | — |
| `db/restore_verification.json` | результат проверки восстановления | 12 915 | — |
| `rows/artifacts_candidates.json` | 7 строк-кандидатов, все поля (`row_to_json`) | 3 139 | — |
| `rows/workers_candidates.json` | 4 строки workers, все поля | 792 | — |
| `rows/dependencies.json` | зависимости каждого кандидата | 54 654 | — |
| `rows/audit_before.json` | read-only снимок БД + storage до работы | 152 257 | — |
| `rows/audit_after.json` | тот же снимок после работы | 152 257 | — |
| `rows/dry_run_plan.json` | вывод `python -m app.cleanup --plan` | 4 037 | — |
| `storage/manifest.json` | manifest storage с SHA-256 по каждому файлу | 25 190 | — |
| `BACKUP_INFO.json` | паспорт backup | — | — |
| `BACKUP_FILES.json` | checksum всех файлов backup | — | — |

TOC дампа читается: `pg_restore --list` → 191 запись.

### 3.2. Проверка восстановления (изолированно)

```
createdb mary_studio_restore_check_20261105
pg_restore --no-owner --no-privileges --exit-on-error -d mary_studio_restore_check_20261105 \
  .../db/mary_studio.dump          # exit 0
```

Затем сравнение **построчных md5** всех таблиц рабочей БД и восстановленной копии:

| Результат | Значение |
|---|---|
| таблиц в рабочей БД / в копии | 25 / 25 |
| таблиц с расхождением | **0** |
| `alembic_version` в копии | `0011_mouth_calibrations` |
| `artifacts` в копии | 303 строки |
| временная БД после проверки | удалена (`pg_database` → 0) |

Рабочая БД при проверке не изменялась: восстановление шло в отдельную БД,
`mary_studio` не была целью `pg_restore`.

### 3.3. Storage manifest

| Показатель | Значение |
|---|---|
| файлов | 104 |
| суммарно байт | 155 662 811 |
| `manifest_sha256` (методика WP-CLEANUP-01) | `235ee3193987359f98d84318660bd66f2683eb567c0388d23cd0b38cc56bbe45` |
| symlink'ов | 0 |

Формула: `sha256("\n".join(f"{relative} {bytes} {sha256}"))`.
Значение не совпадает с `9bc05010…` из WP-STABILIZE-02A, потому что там применялась
другая формула; сравнивать нужно внутри одной методики (см. §10).

---

## 4. Таблица 7 artifacts (explicit allowlist)

Источник классификации: `WP_STABILIZE_02_REPORT.md` §5.5, категория 1
(«подтверждённые тестовые»). Никакой эвристики, никакого фильтра по `kind`.

| # | UUID | kind | bytes | created_at (CET) | storage_key | файл | ссылки |
|---|---|---|---|---|---|---|---|
| 1 | `f96a8ac1-fe27-430e-86fe-1e875975df8d` | `note` | 9 | 2026-11-04 13:41:33.242482 | `blobs/7f/7f5dde76….txt` | нет | нет |
| 2 | `664a4ed3-8384-4875-bcaf-6b2935b0c46d` | `project_audio` | 96 068 | 2026-11-05 13:50:26.045573 | `blobs/a1/a18f2106….wav` | нет | нет |
| 3 | `43700996-731f-4b04-8da5-73dff7aca1b1` | `project_audio` | 96 068 | 2026-11-05 13:50:26.442910 | `blobs/ab/ab5b4b24….wav` | нет | нет |
| 4 | `d67ba348-7a7f-4165-be91-c66ac2a667a3` | `project_audio` | 96 068 | 2026-11-05 13:50:26.877025 | `blobs/28/28062397….wav` | нет | нет |
| 5 | `003a365b-f449-4187-8d72-29164838582f` | `project_audio` | 96 068 | 2026-11-05 13:50:27.134422 | `blobs/c4/c47e3bd5….wav` | нет | нет |
| 6 | `02804e65-5182-4774-a99a-4916e00ee9ad` | `project_audio` | 96 068 | 2026-11-05 13:50:27.392832 | `blobs/ac/ac0142c6….wav` | нет | нет |
| 7 | `e48fc3b3-d151-4f00-9474-8e53f01af778` | `project_audio` | 96 068 | 2026-11-05 13:50:27.671069 | `blobs/4d/4d8b34b3….wav` | нет | нет |

Полные `storage_key`, `sha256` и `metadata` — в `rows/artifacts_candidates.json`.
У всех семи: `source='upload'`, `attempt_id IS NULL`, `shot_composition_id IS NULL`,
`metadata={}`.

### 4.1. Основание классификации (проверяемое, а не предположение)

| Критерий | Доказательство |
|---|---|
| `note` создаётся тестом | `backend/tests/test_production_plans.py:141` → `_upload(api_client, b"just text", kind="note")`; `len(b"just text") == 9`, `sha256(b"just text") = 7f5dde76…` — **совпадает** с `storage_key` и `sha256` строки |
| 6× `project_audio` создаются тестом | `test_production_plans.py:71` → `_upload(..., kind="project_audio")` из `_click_wav_bytes()`; воспроизведение генератора даёт ровно **96 068 байт** (6 с × 8000 Гц × 2 байта + 44 заголовок + 24 JUNK), sha256 уникален от прогона к прогону из-за `uuid4()` в JUNK-чанке |
| 6 строк 13:50 — вклад прогона WP-STABILIZE-01 | все шесть `created_at` лежат в интервале 13:50:26.045–13:50:27.671 одного запуска; `WP_STABILIZE_02_REPORT.md` §5.1 привязывает кластер 13:50 к этому прогону |
| Ни одна не является пользовательскими данными | нет `project_id`-связей, нет approvals, нет `attempt_id`, нет файлов, размеры совпадают с тестовым генератором |

### 4.2. Чем `kind='project_audio'` не является основанием

В рабочей БД 204 `project_audio` без файлов и **один `project_audio` с реальным файлом**:
`67af1e71-96a0-4ec8-aa84-05e693630bb5` (`blobs/e2/e237b0…mp3`, 384 983 Б), который
привязан к проекту «The Nine Lives Band» (`projects.audio_artifact_id`) и к двум
`production_plans`. Поэтому allowlist — только явные UUID, а не условие по `kind`.

### 4.3. 197 вероятно тестовых artifacts

В allowlist **не включены**. Их поимённого журнала прогонов нет, поэтому они остаются
в категории «вероятно тестовые» и в этом WP не затрагиваются (ни кодом, ни планом).

---

## 5. Таблица 4 workers

| worker ID | name | status | last_seen_at (CET) | возраст на 15:28 | живой процесс | render_attempts | jobs (lease_owner) | открытые job/lease |
|---|---|---|---|---|---|---|---|---|
| `c450d6fc-f44d-41ab-8832-28a3bb99eb58` | `cleanup` | `active` | 2026-10-28 13:49:18.290727 | ≈8 сут | нет | 1 | 1 (`failed`) | 0 |
| `838c5f5b-54f6-4137-a398-d68fac893e99` | `probe` | `active` | 2026-11-04 14:17:24.627560 | ≈25 ч | нет | 1 | 0 | 0 |
| `b9db0845-9e0c-4f8f-8d2d-375b2b2b96a9` | `ltx-1` | `active` | 2026-11-04 14:53:54.250653 | ≈24 ч | нет | 44 | 41 (39 `completed`, 2 `failed`) | 0 |
| `5ed15e92-a4aa-4fba-a7d6-befa20e81873` | `ltx-accept` | `active` | 2026-11-04 17:51:34.145851 | ≈21 ч | нет | 1 | 1 (`completed`) | 0 |

Всего в `workers` ровно эти 4 строки — других записей нет.

Детали:

- **PID/host в БД не хранятся**: таблица содержит только `id`, `name`, `last_seen_at`,
  `capabilities`, `comfy_version`, `status`. Имя задаётся флагом `--name`
  (`worker/ltx_worker.py`, `worker/fake_worker.py`), поэтому «живость» проверена по
  списку процессов ОС: ни `ltx_worker`, ни `fake_worker` с этими именами не запущены.
- **probe**: его `render_attempts` (`d50e5fba…`, `failed`) принадлежит job
  `65522895…`, у которой `lease_owner='cleanup'` — то есть связь «worker → attempt»
  есть, а «worker → job» по имени отсутствует. Это исторические данные, не активность.
- **Связи, препятствующие удалению строк**: `render_attempts.worker_id` (FK) —
  1 / 1 / 44 / 1 строк. Удаление будет отклонено БД (`artifacts`/`render_attempts`
  историю нельзя переписывать по S10/S12).
- **Последствия изменения `status`**:
  - scheduler (`worker.claim`, `series_next`): admission и lease опираются на `jobs`,
    `workers` не читается — последствий нет;
  - `_register_worker` (`backend/app/api/worker.py:136-145`) пишет `status='active'`
    при следующем `claim`; это ожидаемое «воскрешение» только для реально
    запущенного воркера;
  - UI: `GET /api/render-agent/status` собирает `worker_online` из state-файла
    (`backend/app/api/render_agent.py:196`), а не из `workers`; таблица `workers`
    в `ui/src` не используется вовсе;
  - `CHECK`-ограничения на `workers.status` нет, значение свободное.

**Предлагаемое безопасное конечное состояние:** `status='retired'` у всех 4 записей
(семантика «историческая запись, больше не используется»), строки сохраняются,
`last_seen_at` не меняется. Альтернатива `DELETE` отклонена из-за FK из
`render_attempts`. Альтернатива `stale` отклонена: значение неотличимо от будущего
рабочего состояния и не говорит о решении оператора.

---

## 6. Таблица 3 storage-файлов

| Файл | Байт | SHA-256 | Прямые DB references | JSONB references | work_storage_key | approved | manifests / sidecar | Вердикт |
|---|---|---|---|---|---|---|---|---|
| `storage/.DS_Store` | 6 148 | `f557d9cd6cac1ca050926acfdf56539fc1ff8a43ee46c95ee19def7bc0f375aa` | 0 | 0 | — | — | нет | macOS-мусор, ссылок нет → карантин |
| `storage/blobs/.DS_Store` | 14 340 | `32a11028e749630c39da3808bd21d8f2da794d353b40ab7deee64436309e3746` | 0 | 0 | — | — | нет | macOS-мусор, ссылок нет → карантин |
| `storage/blobs/20/201bc4b0….wav` | 1 136 138 | `201bc4b0bd3a8a6785b292f46bc802d0b5ecc558706b9bd3c0245adb6b89d0f4` (совпадает с именем файла) | 0 как `storage_key` | **1**: `reference_assets.metadata` (`work_storage_key`, `work_sha256`) | **есть** | `reference_assets` `61b55fb1-515a-4e65-b1c4-4c27f9a534d0`, `role='shot_audio'`, `status='approved'`, проект `f5846f96…` «Guinness: Night Shift», `original_name='Lana 6-4.mp3'`, `duration_s=11.86` | в хранилище нет manifest/sidecar-файлов (`tmp/` пуст, `.json`/`.sha256` в `storage/` отсутствуют) | **ЗАЩИЩЁН — не удалять и не перемещать** |

Проверки для WAV:

- `artifacts.storage_key` и `reference_assets.storage_key` — **0** совпадений;
- `artifacts.sha256` и `reference_assets.sha256` — **0** совпадений;
- полнотекстовый скан всех 25 таблиц: ключ и sha встречаются **только** в
  `reference_assets.metadata` (рабочая копия производной дорожки);
- код читает его по `metadata.work_storage_key`:
  `backend/app/api/shot_audio.py:380` (waveform) и
  `backend/app/api/mouth_animation.py:202` (сборка mouth-анимации);
- содержимое — рабочая PCM-копия 48 кГц mono, производная от утверждённого MP3;
  удаление сделало бы существующие `shot_audio`/mouth-анимации нечитаемыми.

Связи с `render_attempts` / `shots`: у WAV прямых FK-связей нет (он не artifact),
но его владелец (`shot_audio` референс) привязан к шоту проекта «Guinness: Night Shift».
У двух `.DS_Store` связей нет ни с чем: ни `storage_key`, ни sha, ни manifest, ни
sidecar.

---

## 7. Dependency analysis

Методика: для каждого кандидата полный `row_to_json(t)::text LIKE '%token%'` по всем
25 таблицам `public` (UUID, `storage_key`, `sha256` — отдельными токенами), плюс
явные FK и `jobs.lease_owner` по имени воркера. Результат — `rows/dependencies.json`.

| Кандидат | Таблицы-владельцы ссылок | Вывод |
|---|---|---|
| 7 artifacts (UUID) | только `artifacts` (сама строка) | внешних ссылок нет |
| 7 artifacts (`storage_key`) | только `artifacts` | ключей нигде больше нет |
| 7 artifacts (`sha256`) | только `artifacts` | дедуп по sha ни на что не влияет |
| `cleanup` | `workers`, `render_attempts` (1), `jobs.lease_owner` (1), `events` (1) | удаление строки запрещено FK |
| `probe` | `workers`, `render_attempts` (1), `events` (2) | удаление строки запрещено FK |
| `ltx-1` | `workers`, `render_attempts` (44), `jobs.lease_owner` (41), `events` (50) | удаление строки запрещено FK |
| `ltx-accept` | `workers`, `render_attempts` (1), `jobs.lease_owner` (1), `events` (1) | удаление строки запрещено FK |
| `storage/.DS_Store` | — | ссылок нет |
| `storage/blobs/.DS_Store` | — | ссылок нет |
| `blobs/20/201bc4b0….wav` | `reference_assets.metadata` | **защищён** |

FK, которые формально ссылаются на `artifacts.id`: `projects.audio_artifact_id`,
`scenes.audio_artifact_id`, `production_plans.audio_artifact_id`,
`shot_compositions.preview_artifact_id`, `shots.start_keyframe_artifact_id`,
`mouth_calibrations.keyframe_artifact_id`. Для всех 7 кандидатов эти колонки не
содержат их UUID (подтверждено и FK-запросом, и полным сканом).

JSONB-поля, потенциально способные «спрятать» ссылку: `render_attempts.input_artifact_ids`,
`events.payload`, `jobs.payload`, `reference_assets.metadata`, `production_plans.plan/timeline`,
`visual_scene_plans.plan`, `series_runs.manifest_sha256` (это хеш manifest'а, не storage).
Полный скан по UUID/storage_key/sha256 не нашёл ни одного вхождения.

---

## 8. Dry-run execution plan (для WP-CLEANUP-01-EXEC)

Код: `backend/app/cleanup.py`. Команды:

```
python -m app.cleanup --plan                       # только чтение (выполнено)
python -m app.cleanup --execute-artifacts --confirm "CLEANUP 7 ARTIFACTS"
python -m app.cleanup --execute-workers   --confirm "CLEANUP 7 ARTIFACTS"
python -m app.cleanup --quarantine-files  --confirm "CLEANUP 7 ARTIFACTS" \
       --quarantine-root <каталог вне storage>
```

Ни одна из трёх `--execute*`-команд против `mary_studio` **не запускалась**.

### 8.1. Артефакты (7 строк)

| Поле | Значение |
|---|---|
| Объект | 7 строк `artifacts` из `ARTIFACT_ALLOWLIST` |
| Ожидаемое исходное состояние | 303 строки в `artifacts`; 7 кандидатов существуют, `source='upload'`, `attempt_id`/`shot_composition_id` NULL, файлов нет, ссылок нет |
| Preconditions | (1) `confirmation == "CLEANUP 7 ARTIFACTS"`; (2) набор UUID в БД **ровно** равен allowlist (иначе `artifact_not_found`); (3) для каждой строки `source='upload'`, `kind ∈ {note, project_audio}`; (4) `reference_counts()` пуст по всем 25 таблицам; (5) `storage_root/<storage_key>` не существует; (6) нет открытых транзакций/писателей |
| Точное изменение | `DELETE FROM artifacts WHERE id::text = ANY(:ids) RETURNING id` в одной транзакции |
| Ожидаемое состояние после | `artifacts`: 303 → **296**; 7 UUID отсутствуют; остальные 296 строк не изменены; внешние таблицы не изменены |
| Способ проверки | `RETURNING` дал ровно 7 id и множество совпало с allowlist; `SELECT count(*) FROM artifacts` = 296; повторный `--plan` показывает 7×`artifact_not_found`; md5 остальных таблиц совпадает с §10 |
| Rollback | транзакционный: при любом расхождении — `session.rollback()` (частичное удаление невозможно). После успешного коммита — `INSERT` 7 строк из `rows/artifacts_candidates.json` (все поля, включая `created_at`, `metadata`); либо выборочное восстановление из `db/mary_studio.dump` |

### 8.2. Workers (4 строки)

| Поле | Значение |
|---|---|
| Объект | 4 строки `workers` из `WORKER_CANDIDATES` |
| Ожидаемое исходное состояние | все `status='active'`, открытых job/lease нет, живых процессов нет |
| Preconditions | (1) confirmation; (2) все 4 строки существуют; (3) `open_jobs` по `jobs.lease_owner = name` и нетерминальным статусам = 0; (4) оператор подтвердил, что процессов нет (проверяется и в §2.3, и повторно перед запуском) |
| Точное изменение | `UPDATE workers SET status='retired' WHERE id::text = ANY(:ids) AND status='active' RETURNING id` |
| Ожидаемое состояние после | 4 строки со `status='retired'`; `last_seen_at`, `capabilities`, `comfy_version` не изменены; `render_attempts` не изменены |
| Способ проверки | `RETURNING` = 4 id; `SELECT name,status FROM workers` → 4×`retired`; повторный запуск даёт `changed=[]` (идемпотентно); `render_attempts.worker_id` по-прежнему разрешаются |
| Rollback | `UPDATE workers SET status='active' WHERE id IN (...)` (прежнее значение зафиксировано в `rows/workers_candidates.json`) |

### 8.3. Файлы (2 `.DS_Store`) — карантин, не удаление

| Поле | Значение |
|---|---|
| Объект | `storage/.DS_Store`, `storage/blobs/.DS_Store` |
| Ожидаемое исходное состояние | файлы есть, 6 148 и 14 340 Б, sha256 зафиксированы |
| Preconditions | (1) confirmation; (2) `relative ∈ QUARANTINE_ALLOWLIST`; (3) `relative ∉ PROTECTED_STORAGE_KEYS`; (4) файл существует и не symlink; (5) вычисленный sha256 совпадает с manifest (§3.3) |
| Точное изменение | `shutil.move(storage/<rel> → <quarantine_root>/<rel>)` + запись `quarantine-index.json` |
| Ожидаемое состояние после | файлов в `storage/` нет; в карантине есть файлы с теми же sha256; storage: 104 → 102 файла, 155 662 811 → 155 642 323 Б |
| Способ проверки | повторный sha256 в карантине; `find storage -type f` = 102; БД не менялась (fingerprints §10) |
| Rollback | `shutil.move` обратно + сверка с `quarantine-index.json`; содержимое не уничтожается |

### 8.4. Защищённый WAV

`blobs/20/201bc4b0….wav` **не входит** ни в один allowlist. Попытка передать его
`--quarantine-files` отклоняется `protected_storage_key` (проверено тестом
`test_quarantine_refuses_protected_and_unknown_files`). Физическое удаление файлов
кодом вообще не предусмотрено: только `shutil.move`.

---

## 9. Rollback plan

| Операция | Немедленный откат | Откат после коммита |
|---|---|---|
| artifacts DELETE | `session.rollback()` при `affected_rows_mismatch`; частичного удаления быть не может | `INSERT` 7 строк из `rows/artifacts_candidates.json` (все поля сохранены), проверка `count(*)=303`; альтернатива — восстановление из `db/mary_studio.dump` в отдельную БД и перенос 7 строк |
| workers UPDATE | `session.rollback()` | `UPDATE ... SET status='active' WHERE id IN (4 UUID)` — исходные значения в `rows/workers_candidates.json` |
| файлы в карантине | не требуется (перемещение, не удаление) | `shutil.move` обратно; sha256 сверяется с `quarantine-index.json`; исходные байты не менялись |
| полный откат БД | — | `pg_restore` дампа `db/mary_studio.dump` (проверен, §3.2) в новую БД; переключение приложения на неё — отдельное решение владельца |

Порядок выполнения в EXEC: **artifacts → workers → файлы**. Так при сбое на любом шаге
предыдущие шаги уже закоммичены, а последующие (безопасные) не начаты; каждый шаг
независимо откатывается.

---

## 10. Fingerprints до/после

Снято дважды одной и той же read-only методикой (`rows/audit_before.json`,
`rows/audit_after.json`): для каждой таблицы — число строк и md5 от отсортированных
`row_to_json`. Сравнены **все 25 таблиц**, включая `workers` и `artifacts`.

| Таблица | Строк | MD5 |
|---|---|---|
| `alembic_version` | 1 | `3256db2a86fe6314bdb466995b245653` |
| `artifacts` | 303 | `2fdc1779ce4d190cf8a15dc897f0171a` |
| `character_bible_versions` | 2 | `25e42fc98dda9e346d53164782137501` |
| `characters` | 2 | `3156699b71dae8adad3bc6fe69154e74` |
| `episodes` | 3 | `49766a84edb973c7924056c85cb3167e` |
| `events` | 9464 | `3068b1f0ddcc55f8d5b8ab40d8b18222` |
| `job_dependencies` | 0 | `d41d8cd98f00b204e9800998ecf8427e` |
| `jobs` | 53 | `bc901a7119e7bfc0beacc1c0adde14e6` |
| `locations` | 3 | `d5c919aa19a73918b6d4055ab1e720cc` |
| `mouth_calibrations` | 2 | `9fe19ee58232d394597c3f11dbd3803a` |
| `production_plans` | 2 | `55526e8a6d28af3cc1a225364a2583ba` |
| `projects` | 3 | `d7c10ff947f5d87626cfdad5a2b1fa53` |
| `prompt_revisions` | 48 | `d87be58a983ca59d47d317d3527cf912` |
| `props` | 2 | `d44521fe52f20dcd711f84a812eeca15` |
| `reference_assets` | 50 | `d82ce9cdd5ae25100de1cff7f71d61df` |
| `render_attempts` | 102 | `8a6bd8a9bf9aaed9dc7c0164a78c32e5` |
| `scenes` | 9 | `38d92d763b6219047a2c31fe107009de` |
| `series_items` | 33 | `668ee6bddcdf449ab052a6031abaa28e` |
| `series_runs` | 7 | `62635211a0f313fb90ef583b925a7d36` |
| `shot_composition_layers` | 2 | `77b6726b6cec287c0e181a6402654893` |
| `shot_compositions` | 2 | `0edb76e1b0551874589ae110f9a772aa` |
| `shot_references` | 48 | `8c7aba89ef5bc6903ae732aa23381a38` |
| `shots` | 44 | `517c3a1ee1d1b271a615b4c9c94fa832` |
| `visual_scene_plans` | 0 | `d41d8cd98f00b204e9800998ecf8427e` |
| `workers` | 4 | `1a9280706cee3e5ab907afa4311d1a72` |

| Сравнение | Результат |
|---|---|
| таблиц с расхождением | **0 из 25** |
| `postmaster start` до/после | одинаковый (`2026-11-04 17:01:03.994379+01`) — сервер не перезапускался |
| storage: файлов / байт | 104 / 155 662 811 → 104 / 155 662 811 |
| storage: `manifest_sha256` | `235ee319…` → `235ee319…` (идентичен) |
| 7 кандидатов artifacts | на месте, `blockers=[]` до и после |

Требование «production DB и storage идентичны до и после dry-run» — **выполнено**.

---

## 11. Результаты тестов

### 11.1. Backend regression suite — два прогона

```
$ cd backend && uv run pytest tests -q
332 passed, 2 warnings in 19.73s

$ uv run pytest tests -q        # второй прогон
332 passed, 2 warnings in 19.72s
```

Было 318 тестов до WP, +14 новых (`backend/tests/test_cleanup_plan.py`).

Изоляция подтверждена: conftest ставит fail-closed guard до первого подключения
(WP-STABILIZE-02A), прогоны идут в `mary_studio_test`, а `production_untouched`
плюс fingerprints §10 показывают, что `mary_studio` не изменилась.

### 11.2. Новый файл тестов

```
$ uv run pytest tests/test_cleanup_plan.py -q
14 passed, 2 warnings in 0.43s
```

Покрыто: allowlist ровно 7 уникальных UUID; `--plan` ничего не меняет; missing rows;
удаление строго 7 строк при наличии «лишней» 8-й; обязательное подтверждение;
блокировка artifact со ссылкой из `projects`; блокировка artifact с физическим файлом;
worker plan и отказ при открытой job; идемпотентный `retire`; защита WAV; карантин с
индексом; отказ для protected/unknown файлов; обязательное подтверждение карантина.

### 11.3. Прочие проверки

```
$ uv run python -c "import app.cleanup ..."          # cleanup import ok 7 4
$ uv run python -c "from app.main import app"        # app import ok
$ uv run alembic check                               # No new upgrade operations detected.
$ uv run python -m app.cleanup --plan                # exit 0, только SELECT
```

---

## 12. Риски и блокеры

| ID | Риск | Влияние | Митигация |
|---|---|---|---|
| CR-01 | `.DS_Store` пересоздаются macOS в любой момент | карантин «не навсегда» | воспринимать как гигиеническую операцию; при повторном появлении — повторить |
| CR-02 | 7 artifacts невосстановимы по содержимому | строки удаляются безвозвратно | allowlist только 7 подтверждённых; строки экспортированы; rollback = INSERT из `rows/artifacts_candidates.json` |
| CR-03 | `workers.status='retired'` — новое значение без `CHECK` | будущий код может не знать значения | сейчас `workers` не читается; при появлении чтения — учесть `retired` в коде/доке |
| CR-04 | `--plan` выполняет полнотекстовый скан 25 таблиц на каждый UUID | на росте БД план замедлится | сейчас 1.7 с; при росте — заменить на явные FK-запросы |
| CR-05 | 197 «вероятно тестовых» artifacts остаются | мусор в БД без файлов | вне области WP; отдельное решение владельца |
| CR-06 | Карантин на том же диске, без off-device копии | потеря при отказе диска | backup БД уже вне storage; для `.DS_Store` риск незначим |
| CR-07 | Найден `series_runs` `13c86ba0…` в статусе `paused` (1 item) | не относится к очистке, но это «зависший» прогон | не трогали; вынести в отдельное решение |
| CR-08 | `probe`-воркер связан с job, у которой `lease_owner='cleanup'` | историческая несогласованность имён | не влияет на статусы; описано в §5 |

**Блокеров нет.** Backup проверен, восстановление подтверждено, все предусловия
выполнимы, dry-run проходит без `blockers`.

---

## 13. Операции, требующие явного разрешения владельца

Ни одна из перечисленных операций в этом WP **не выполнялась**.

1. **DELETE 7 строк `artifacts`** (allowlist §4) — транзакционно, с проверкой 7 строк.
2. **UPDATE 4 строк `workers`** → `status='retired'` (строки сохраняются).
3. **Перемещение в карантин 2 файлов** `storage/.DS_Store` и `storage/blobs/.DS_Store`
   (не удаление; каталог карантина задаёт владелец).
4. **Подтвердить неизменность** `blobs/20/201bc4b0….wav` (утверждённый `shot_audio`).
5. **Подтвердить, что 197 «вероятно тестовых» artifacts остаются** вне очистки.
6. **Решение по зависшему прогону** `series_runs` `13c86ba0-98a7-433a-9f8b-57106f103eb1`
   (`paused`) — вне области очистки, но требует отдельного решения.
7. **Разрешение на запуск `WP-CLEANUP-01-EXEC`** с указанием каталога карантина
   и окна выполнения (ComfyUI/рендер должны быть остановлены).

После получения разрешения — отдельный WP, отдельный коммит, повторный preflight
(fingerprints + backup) непосредственно перед изменениями.
