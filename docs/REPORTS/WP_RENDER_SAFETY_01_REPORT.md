# WP-RENDER-SAFETY-01 — Backup & Production Readiness

- **Дата:** 2026-11-08
- **Ветка:** `fix/wp-stabilize-02-test-isolation`
- **HEAD:** `2c2fbe6a42c9c3b8ced79abfef98260d6dd73d49` («docs: аудит производительности и
  памяти LTX-рендера (WP-RENDER-PERFORMANCE-01)»)
- **Режим:** SAFE MAINTENANCE — GPU-инференс запрещён, production DB только чтение
- **Основа:** `docs/REPORTS/WP_RENDER_PERFORMANCE_01_REPORT.md`
- **Объект:** серия «Сферический конь в вакууме — Полный тыгыдык», проект
  `6feeca80-a0ff-4b70-8ddb-0efd6108787e`, сцена `6520f493-7043-4aa5-82c5-6014a4890e61`,
  SHOT 01–07
- **Оборудование:** MacBook Pro M3 Pro, 18 GiB unified memory, macOS 27.2 (build 26B123)

> За WP не выполнено ни одного GPU-инференса, не создано ни одного job, не изменено ни
> одной строки в production DB, не удалено ни одного artifact/референса/видео.
> Все операции с БД — `SELECT`, `pg_dump`, `pg_restore` в отдельную временную БД,
> `dropdb` этой же временной БД.

---

## 0. Краткие выводы (TL;DR)

1. **Данные сохранены.** Свежий `pg_dump` production-БД (778 594 B, 191 TOC-запись,
   sha256 `b21bd7d0…`) и backup 30 файлов серии (40 MB, sha256 каждого сверен с БД)
   лежат **вне рабочего storage**: `~/.mary-studio/backups/wp-render-safety-01/20261108T121448/`.
2. **Восстановление проверено фактически:** дамп развёрнут в изолированную БД
   `mary_studio_restore_check_20261108_121448`; сверены **25 таблиц, 17 055 строк,
   0 расхождений** по количеству и по `md5(string_agg(t::text))`. Временная БД удалена.
3. **`Permission denied` на `~/.mary-studio/*` не воспроизводится.** Права корректны
   (`drwxr-xr-x`, uid 501 `vladislavkovalenko`, gid 20 `staff`, ACL и `uchg` отсутствуют),
   атомарная запись `.tmp` + `os.replace` и `_write_state()` воркера проходят успешно.
   Причина — ограничение среды запуска длительных процессов (sandbox), а не файловая
   система. **Изменений прав не потребовалось и не вносилось.**
4. **Checkpoint/resume доступен:** `POST /api/worker/resume` зарегистрирован,
   `jobs.external_id` есть в схеме, state-файл читается/пишется, CLI воркера принимает
   `--state-file`. Тестовых job не создавалось.
5. **DB и storage не изменились** за время WP: 25 таблиц / 17 055 строк, 136 файлов /
   279 422 067 B, tree-sha `1132e35a…` — идентичны до и после.
6. **Все 7 approved-видео и мастер целы:** sha256 БД ↔ файл 7/7, master
   `31e6ee55…` (17 416 501 B, h264 1024×768, 30 fps, 2 109 кадров, 70,300 с).
7. **Тесты зелёные:** backend 332 passed, корневой набор 104 passed; тестовая БД
   `mary_studio_test`, guard WP-STABILIZE-02A активен, `production_untouched` не сработал.
8. **Вердикт: GO (условный)** для performance-эксперимента — при обязательном запуске
   воркера **вне sandbox-обёртки агента** (обычный Terminal), по одному шоту за прогон
   на первом шаге, со свежим `pg_dump` непосредственно перед серией.

---

## 1. Git и рабочее дерево

| Проверка | Результат |
|---|---|
| Ветка | `fix/wp-stabilize-02-test-isolation` |
| HEAD | `2c2fbe6a42c9c3b8ced79abfef98260d6dd73d49` |
| `git fsck` | чисто, ошибок нет |
| Размер `.git` | 27 MB |
| Свободно на диске | 83 GiB из 926 GiB (91 % занято) |

`git status --porcelain`:

```
 M backend/app/preflight.py
 M backend/app/set_shot_prompts.py
?? docs/Spherical_Horse_S1_Render_Manifest.json
?? docs/horse/
```

Это **пользовательские** изменения (доработка preflight под 4:3 и пакетную серию,
CLI замены промптов, рабочие манифесты и исходные JPG). Ни один из этих файлов не
перезаписывался, не перемещался и не коммитился в рамках WP. Разбор — §10.

---

## 2. Процессы и активные jobs

| Компонент | Состояние на 2026-11-08 12:1x |
|---|---|
| ComfyUI | процесс отсутствует |
| Backend API (uvicorn) | процесс отсутствует |
| `worker/ltx_worker.py` | процесс отсутствует |
| `caffeinate` | процесс отсутствует |
| Активные jobs (`pending`/`leased`/`running`/`retry_wait`) | **0** |

Проверка: `ps aux | grep -Ei 'ltx_worker|uvicorn|comfyui|main.py'` — пусто.
Значит, backup снимался на «спокойной» системе: ни один рендер и ни одна запись в БД
не могли конкурировать с `pg_dump`.

---

## 3. Backup production PostgreSQL

```
pg_dump -Fc --no-owner --no-privileges -d mary_studio -f <backup>/db/mary_studio.dump
```

| Параметр | Значение |
|---|---|
| Файл | `db/mary_studio.dump` |
| Формат | custom (`-Fc`), сжатый |
| Размер | **778 594 B** |
| SHA-256 | `b21bd7d034a4d91850a53221463bff8d56f27de13fa37ecc973de21c24ab51d5` |
| TOC-записей | **191** (`pg_restore -l`) |
| Версия PostgreSQL | 16.14 (Homebrew), aarch64-apple-darwin25.4.0 |
| Alembic head в дампе | `0011_mouth_calibrations` |

Содержимое включает всю серию «Сферический конь в вакууме»: 7 шотов, 7 approved
попыток и их артефакты, 7 стартовых кадров, 5 approved референсов проекта.

Ключевые таблицы (production, на момент backup):

| Таблица | Строк |
|---|---|
| `artifacts` | 337 |
| `events` | 16 155 |
| `jobs` | 77 |
| `render_attempts` | 143 |
| `shots` | 59 |
| `reference_assets` | 59 |
| `shot_references` | 70 |
| `prompt_revisions` | 73 |
| `series_runs` | 7 |
| `series_items` | 33 |
| `production_plans` | 2 |
| `mouth_calibrations` | 2 |
| **Всего по 25 таблицам** | **17 055** |

> Отдельно зафиксировано: у проекта «Сферический конь» **0** `production_plans` и
> **0** `series_runs` (серия рендерилась штучно, не через `series_runs`). Две
> `production_plans` в БД принадлежат другому проекту («The Nine Lives Band»).
> Поэтому «production plans серии» в файловом backup отсутствуют объективно, а не
> потеряны; это зафиксировано в `files/db_exports/production_plans.json` (`[]`) и
> `files/db_exports/series_runs.json` (`[]`).

---

## 4. Проверка восстановления

Восстановление в **изолированную временную БД** (не в production):

```
createdb mary_studio_restore_check_20261108_121448
pg_restore --exit-on-error --no-owner --no-privileges \
  -d mary_studio_restore_check_20261108_121448 \
  <backup>/db/mary_studio.dump
```

`pg_restore` завершился с кодом 0, ошибок нет.

Сверка `production` ↔ `restore`:

| Метрика | Результат |
|---|---|
| Таблиц | 25 / 25 |
| Строк всего | 17 055 / 17 055 |
| Расхождений по `count(*)` | 0 |
| Расхождений по `md5(string_agg(t::text, '|' order by t::text))` | 0 |
| Alembic head в восстановленной БД | `0011_mouth_calibrations` |

Сверка шла по **всем** 25 таблицам `public`, а не по выборке: для каждой таблицы
сравнивались и количество строк, и порядково-независимая контрольная сумма всех строк
в текстовом представлении.

После фиксации результатов временная БД удалена (`dropdb`); в кластере остались только
`mary_studio`, `mary_studio_test`, `postgres`, `template0/1`.

---

## 5. Backup файлов и manifest

Каталог (вне `storage/`):

```
~/.mary-studio/backups/wp-render-safety-01/20261108T121448/
├── db/mary_studio.dump
├── files/                       30 файлов, 40 883 057 B
│   ├── approved_videos/         SHOT-01…07_<sha12>.mp4            (7)
│   ├── start_keyframes/         SHOT-01…07_<sha12>.png            (7)
│   ├── references/              horse_01_start, horse_05_start,
│   │                            horse_body_full, horse_body_keyframe_4x3,
│   │                            primary                            (5)
│   ├── master/                  horse_01-07_master_1024x768_30fps.mp4 (1)
│   ├── series_manifests/        Spherical_Horse_Tygydyk_Render_Manifest.json,
│   │                            Spherical_Horse_S1_Render_Manifest.json (2)
│   ├── docs_horse/              4 JPG + derived/ 3 PNG               (8)
│   └── db_exports/              production_plans.json, series_runs.json
└── manifests/manifest.json      sha256/bytes/источник для каждого файла
```

`manifest.json` для каждой записи содержит: `source`, `backup`, `bytes`,
`expected_sha256` (из БД), `source_sha256`, `backup_sha256`, флаги `sha256_match_db`
и `source_unchanged`, а также `attempt_id`/`artifact_id`/`shot_sequence_no` или
`role`/`asset_id`/`width`/`height`. Итог: **30 из 30 записей `sha256_match_db=true`,
`source_unchanged=true`, `problems=[]`**.

Проверка воспроизводимости копий:

| Файл | Кодек / геометрия | Кадров | Длительность |
|---|---|---|---|
| SHOT-01…07 (7 шт.) | h264 1024×768, 24/1 fps | 241 | 10,041667 с |
| `horse_01-07_master_1024x768_30fps.mp4` | h264 1024×768, 30/1 fps | 2 109 | 70,300000 с |

Оригиналы в `storage/` и `export/` **не тронуты**; копирование шло `shutil.copy2`
с последующей проверкой sha256 обеих сторон. Content-addressed структура `blobs/`
сохранена в именах (`<sha12>`), поэтому по имени файла восстанавливается связь с БД.

Отдельно сохранён **весь** каталог `docs/horse/` (2,1 MB): он untracked в git, то есть
до этого WP существовал в единственном экземпляре на диске.

---

## 6. Разбор `Permission denied` (`~/.mary-studio/*`)

### 6.1 Что сообщалось ранее

`docs/REPORTS/WP_RENDER_PERFORMANCE_01_REPORT.md` §1 и §12 фиксировали 15–25
предупреждений `Permission denied` в `/tmp/horse02_p4.log` и `/tmp/horse03_v2_full.log`
при записи `thermal-state.json`, `thermal-events.jsonl`, `ltx-worker-state.json`.
`docs/REPORTS/WP_THERMAL_03_TEST_RESULTS.md` §5.5 и
`docs/PROPOSALS/THERMAL_GPU_ACCEPTANCE_PLAN.md` §8.3 уже тогда отметили ключевое:
**короткоживущие процессы писали в те же пути успешно**, отказ возникал только у
долгоживущего воркера → «ограничение среды запуска, не дефект кода».

### 6.2 Фактическое состояние (измерено)

| Объект | Владелец | Права | Флаги / ACL | Xattrs |
|---|---|---|---|---|
| `~/.mary-studio` | `501:vladislavkovalenko`, `20:staff` | `drwxr-xr-x` (755) | нет ACL, нет `uchg` | `com.apple.provenance` |
| `~/.mary-studio/backups` | 501:staff | `drwx------` (700) | — | `com.apple.provenance` |
| `~/.mary-studio/ltx-worker-state.json` | 501:staff | `-rw-r--r--`, 2 B, содержимое `{}` | — | `com.apple.provenance` |
| `~/.mary-studio/thermal-state.json` | **отсутствует** | — | — | — |
| `~/.mary-studio/thermal-events.jsonl` | **отсутствует** | — | — | — |

Текущий процесс: `uid=501(vladislavkovalenko) gid=20(staff)`. Владелец каталога —
тот же uid/gid, `os.access(dir, W_OK|X_OK) = True`.

### 6.3 Пробы записи (фактические)

```
dir mode: 0o755 owner: 501 20
access W_OK dir: True X_OK: True
atomic write+rename OK: ~/.mary-studio/wp-render-safety-probe.json 58 bytes
readback: {'probe': 'wp-render-safety-01', 'ts': 1794136634.19…}
probe removed: True
```

Плюс проба штатного кода воркера (`worker/ltx_worker.py`):

```
default state file: /Users/vladislavkovalenko/.mary-studio/ltx-worker-state.json
exists: True size: 2
load: {}
roundtrip: {'probe': {'prompt_id': 'x', 'started_at': 'now'}}
probe gone: True
```

То есть `_write_state()` (`mkdir(parents=True)` → `.tmp` → `os.replace`) работает,
ошибки `OSError` не возникает.

### 6.4 Причина и вывод

- Права, владелец, ACL и флаги **корректны** — файловая система не является причиной.
- Отказ исторически возникал **только у долгоживущего процесса**, запущенного из
  sandbox-обёртки агента; короткие процессы в те же пути писали успешно. Это
  поведение sandbox-профиля, а не UNIX-прав.
- Дополнительное подтверждение: в текущей сессии удаление пробного файла
  sandbox перехватил и отправил в Корзину (`sboxbackup`), т.е. операции с
  `~/.mary-studio` проходят через sandbox-слой среды.
- **Исправление не требуется и не выполнялось.** Рекурсивные `chmod`/`chown` не
  применялись; ни один файл прав не менял.

**Практическое следствие:** для batch-рендеров воркер надо запускать из обычного
Terminal (вне sandbox-обёртки агента). Тогда `thermal-state.json`/`thermal-events.jsonl`
и `/api/render-agent/status` будут работать штатно. Если запуск всё же из sandbox —
деградация безопасна: state-файл best-effort, источник истины — `jobs.external_id`,
телеметрия дублируется в `render_attempts.parameters`.

---

## 7. Доступность checkpoint/resume воркеру

Проверено чтением кода, схемы и пробами записи. **Тестовые render jobs не создавались.**

| Элемент | Состояние |
|---|---|
| `worker/ltx_worker.py::recover()` | есть (WP-M4): `resume` → `external_id` → `/history/{prompt_id}` → `complete` |
| `POST /api/worker/resume` | зарегистрирован: `app/api/worker.py:710`, router prefix `/api/worker`, включён в `app/main.py:67` |
| `jobs.external_id` | `text`, nullable — присутствует |
| `jobs.lease_owner` / `lease_until` / `heartbeat_at` | присутствуют |
| State-файл `~/.mary-studio/ltx-worker-state.json` | читается (`{}`), запись `.tmp`+rename проходит |
| CLI воркера | `--state-file`, `--thermal-state-file`, `--thermal-log`, `--once`, `--series-run`, `--preset` доступны |
| Потеря prompt'а | `external_prompt_lost` (retryable) → штатный повторный рендер |

Вывод: механизм восстановления **доступен и работоспособен**; его зависимость от
`~/.mary-studio` — best-effort и продублирована серверным `external_id`, поэтому
sandbox-ограничение не блокирует resume.

---

## 8. Fingerprints до и после, SHA-256 artifacts и мастера

### 8.1 DB

| Метрика | До операций | После операций |
|---|---|---|
| Таблиц | 25 | 25 |
| Строк | 17 055 | 17 055 |
| Изменившихся таблиц | — | **0** |
| Alembic head | `0011_mouth_calibrations` | `0011_mouth_calibrations` |

Отпечаток считался как `count(*)` + `md5(string_agg(t::text, '|' order by t::text))` по
каждой таблице (`/tmp/mary_fp_before.json`, `/tmp/mary_fp_after.json`).

### 8.2 Storage

| Метрика | До | После |
|---|---|---|
| Файлов | 136 | 136 |
| Байт | 279 422 067 | 279 422 067 |
| Tree SHA-256 (путь+размер+sha256) | `1132e35a2893b19b7cfb4af0056cb05f1b2f6ace942f73665f590bf22487c53a` | тот же |

### 8.3 Approved artifacts серии (sha256 БД ↔ файл)

| Шот | Артефакт | Байт | Совпадение |
|---|---|---|---|
| SHOT-01 | `9360688370901d6a…` | 3 115 531 | да |
| SHOT-02 | `826b961f4718b857…` | 2 203 803 | да |
| SHOT-03 | `b88328e2d2df564e…` | 2 133 046 | да |
| SHOT-04 | `0e1e5c2ebfceee18…` | 2 275 892 | да |
| SHOT-05 | `a38ecca5f0ad9079…` | 2 585 054 | да |
| SHOT-06 | `4d279afa19778e34…` | 2 263 419 | да |
| SHOT-07 | `d662471e1f551fd1…` | 2 051 210 | да |

### 8.4 Мастер-файл

| Параметр | Значение |
|---|---|
| Путь | `export/horse_01-07_master_1024x768_30fps.mp4` |
| Размер | 17 416 501 B |
| SHA-256 | `31e6ee553e80b2130b15e790fb3f1ce3c940365a23093f9f822e1ffa974c15fa` |
| Поток | h264, 1024×768, 30/1 fps, 2 109 кадров, 70,300 с |

Мастер собран **вне** `assembly.py` (см. WP-RENDER-PERFORMANCE-01 §11) — в БД записи
`artifacts(source='export')` для него нет. Поэтому его целостность подтверждается только
файловым sha256 и backup-копией; в `manifest.json` он записан с `expected_sha256 =
файловый sha256`. Это ограничение провенанса, а не потеря данных.

---

## 9. Тесты и изоляция тестовой БД

| Набор | Команда | Результат |
|---|---|---|
| Backend | `cd backend && .venv/bin/python -m pytest tests -q` | **332 passed**, 2 warnings, 27,81 s |
| Корневой | `.venv/bin/python -m pytest tests -q` | **104 passed**, 0,26 s |
| Изоляция | `pytest tests/test_db_isolation.py -q -s` | 20 passed; `[tests] isolated database: mary_studio_test (created=False, adopted=False, alembic head=0011_mouth_calibrations)` |

Изоляция подтверждена тремя независимыми механизмами (`backend/tests/db_isolation.py`):

1. `install_test_guard()` на импорте `conftest.py` — fail-closed подмена
   `sqlalchemy.create_engine`, `engine_from_config`, `app.db.build_engine`,
   `app.main.build_engine`; подключение к любой БД, кроме `mary_studio_test`, падает
   `TestIsolationError` **до** первого соединения.
2. `ensure_isolated()` — имя тестовой БД обязано быть `<name>_test` и не совпадать с
   рабочей.
3. Session-fixture `production_untouched` — read-only снимок `artifacts`, `jobs`,
   `render_attempts`, `events`, `reference_assets` до и после прогона; расхождение
   валит прогон.

Тесты GPU не запускают (нет обращений к ComfyUI/MLX) и production DB не меняют —
после прогонов fingerprint из §8.1 остался идентичным.

---

## 10. Незакоммиченные файлы и безопасный план Git

### 10.1 Что в рабочем дереве

| Путь | Тип | Объём | Происхождение | Решение |
|---|---|---|---|---|
| `backend/app/preflight.py` | изменён | +77/−13 | пользовательская доработка: `4:3 → 1024×768`, `_confirmed_render()`, честный `video_params` | **не коммитить** в этом WP |
| `backend/app/set_shot_prompts.py` | изменён | +54/−3 | пользовательская доработка CLI | **не коммитить** |
| `docs/horse/Spherical_Horse_Tygydyk_Render_Manifest.json` | untracked | 52 140 B | рабочий манифест серии (JSON) | кандидат на коммит — **после решения владельца** |
| `docs/Spherical_Horse_S1_Render_Manifest.json` | untracked | 21 198 B | **устаревший** манифест 9:16 от 2026-11-07 (серия рендерилась 4:3) | **не коммитить** — вводит в заблуждение |
| `docs/horse/*.jpg` (4) | untracked | ≈ 486 KB | исходные фото-референсы | **не коммитить** (бинарные, нужно решение владельца) |
| `docs/horse/derived/*.png` (3) | untracked | ≈ 1,5 MB | производные кропы | **не коммитить** (бинарные) |

`.gitignore` уже исключает `storage/`, `export/`, `exports/*`, `episodes/**/*.mp4`,
`comfyui-input/**`, `runtime/`, `ui/node_modules/`, `ui/dist/`. Бинарные референсы в
`docs/` под него не попадают — поэтому они и «всплывают» в `git status`.

### 10.2 Правила, которых держался WP

- `git add -A` не выполнялся.
- Ни один бинарный файл (JPG/PNG/MP4) и ни один большой видеофайл не добавлен в индекс.
- Пользовательские изменения `preflight.py` и `set_shot_prompts.py` не тронуты.

### 10.3 Предлагаемый безопасный план (на решение владельца)

1. **Сделано в этом WP:** закоммичен только отчёт
   `docs/REPORTS/WP_RENDER_SAFETY_01_REPORT.md`.
2. **Шаг 1 владельца — манифесты.** Проверить `docs/horse/Spherical_Horse_Tygydyk_Render_Manifest.json`
   (актуальный, 4:3) и закоммитить его отдельным коммитом:
   `git add docs/horse/Spherical_Horse_Tygydyk_Render_Manifest.json`.
   `docs/Spherical_Horse_S1_Render_Manifest.json` (устаревший 9:16) — либо не
   коммитить, либо перенести в `docs/archive/` (перемещение — только с разрешения).
3. **Шаг 2 владельца — исходники кода.** `preflight.py` и `set_shot_prompts.py`
   относятся к horse-пайплайну, не к этому WP; коммитить отдельно, после запуска
   `pytest backend/tests` на этих изменениях.
4. **Шаг 3 владельца — бинарные референсы.** Решить судьбу `docs/horse/*.jpg` и
   `docs/horse/derived/*.png` (≈ 2 MB). Варианты: (а) оставить вне git, добавив в
   `.gitignore` `docs/horse/**/*.jpg`, `docs/horse/**/*.png`; (б) добавить в git
   обычным коммитом (2 MB — приемлемо, LFS не нужен); (в) перевести в
   `storage/`+БД как `reference_assets` (штатный путь). Рекомендация: **(а)** —
   референсы уже сохранены в backup и в `reference_assets`.
5. **Push/merge не выполнялись** и в план этого WP не входят.

---

## 11. Оставшиеся риски

| Риск | Влияние | Смягчение |
|---|---|---|
| Воркер, запущенный из sandbox, не пишет `~/.mary-studio/*` | нет thermal-журнала и `/api/render-agent/status`; state-файл пуст | запускать из обычного Terminal; телеметрия дублируется в `render_attempts.parameters`, resume — через `jobs.external_id` |
| Мастер-файл вне провенанса (не в `artifacts`) | целостность подтверждается только sha256 файла | backup-копия + фиксация sha256 в этом отчёте; в будущем — экспорт через `assembly.py`, чтобы мастер попадал в `artifacts` |
| `docs/horse/` untracked | потеря при случайном `rm`/переустановке | файловый backup 20261108T121448 содержит весь каталог |
| Устаревший 9:16-манифест рядом с актуальным 4:3 | можно повторно запустить серию с неверной геометрией | не коммитить; при необходимости переместить в `docs/archive/` с разрешения |
| `pressure level 4` в каждом полном рендере (WP-RENDER-PERFORMANCE-01 §4) | риск OOM/swap при batch | eco-профиль, cooldown 480/1200 с, партия ≤ 3, один тяжёлый job за раз |
| Backup на том же диске, что и данные | потеря при отказе диска | рекомендуется периодически копировать `~/.mary-studio/backups/` на внешний носитель |
| Свободно 83 GiB | запас есть; batch из 5–15 шотов даёт ≈ 15–45 MB видео | следить за `storage/tmp` и `/tmp` при длинных прогонах |

---

## 12. GO / NO-GO для performance experiment

**GO — условный.** Условия, обязательные к выполнению:

1. Воркер запускается **из обычного Terminal**, не из sandbox-обёртки агента
   (иначе thermal-журнал и `render-agent/status` недоступны).
2. Перед серией — свежий `pg_dump` и, при изменении состава файлов, обновление
   файлового backup (процедура — §3–§5 этого отчёта).
3. Первый прогон performance-эксперимента — **один шот** (SHOT-01 или копия), сверка
   длительности/пиков памяти с медианой 2 306 с из WP-RENDER-PERFORMANCE-01 §2,
   и только затем партия.
4. Только профили из WP-RENDER-PERFORMANCE-01 §6; `thermal_profile=eco` для batch,
   `--preset safe`/`wide` без самодельных значений; партия ≤ 3 шотов на 18 GiB.
5. Никаких изменений approved attempts, модели, workflow и presets в ходе эксперимента.

**NO-GO**, если: (а) воркер нельзя запустить вне sandbox и при этом нужен
production-журнал термозащиты как единственный источник; (б) `pg_dump` или restore
перестали проходить; (в) планируется batch > 3 шотов без cooldown.

---

## 13. Команды (воспроизведение)

```bash
# backup БД
pg_dump -Fc --no-owner --no-privileges -d mary_studio -f <backup>/db/mary_studio.dump
pg_restore -l <backup>/db/mary_studio.dump | wc -l          # 191
shasum -a 256 <backup>/db/mary_studio.dump

# проверка восстановления
createdb mary_studio_restore_check_YYYYMMDD_HHMMSS
pg_restore --exit-on-error --no-owner --no-privileges \
  -d mary_studio_restore_check_YYYYMMDD_HHMMSS <backup>/db/mary_studio.dump
dropdb mary_studio_restore_check_YYYYMMDD_HHMMSS

# файловый backup + manifest (скрипт WP, только чтение БД и копирование)
backend/.venv/bin/python /tmp/mary_safety_backup.py     # created in this WP, not in repo

# fingerprints до/после
backend/.venv/bin/python /tmp/mary_fingerprint.py > /tmp/mary_fp_after.json

# тесты
cd backend && .venv/bin/python -m pytest tests -q        # 332 passed
cd .. && .venv/bin/python -m pytest tests -q             # 104 passed
```

Каталог backup: `~/.mary-studio/backups/wp-render-safety-01/20261108T121448/`.
Полный manifest: `.../manifests/manifest.json`.

---

## 14. Итог

- Production PostgreSQL сохранён и **проверен восстановлением**: 25 таблиц,
  17 055 строк, 0 расхождений; временная БД удалена.
- Все используемые файлы серии сохранены **вне** рабочего storage с проверкой sha256
  против БД (30/30) и manifest'ом; оригиналы не тронуты.
- `Permission denied` объяснён как ограничение среды запуска (sandbox), а не прав;
  исправлений не потребовалось, права не менялись.
- Resume/checkpoint доступен воркеру; тестовых job не создавалось.
- DB и storage fingerprints идентичны до и после; 7 approved artifacts и мастер целы.
- Тесты: backend 332 passed, root 104 passed, изоляция `mary_studio_test` подтверждена.
- Закоммичен только отчёт; бинарные референсы, большие видео и пользовательские
  изменения в код не добавлены — план сохранения в §10.3.

**STOP.** Следующий шаг — решение владельца по §10.3 и запуск performance-эксперимента
по условиям §12.
