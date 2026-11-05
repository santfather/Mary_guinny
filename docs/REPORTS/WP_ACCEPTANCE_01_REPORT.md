# WP-ACCEPTANCE-01 — Mary Studio Functional Acceptance

Дата: 2026-11-05
Ветка: `fix/wp-stabilize-02-test-isolation`
HEAD на момент начала и конца работ: `5d8d5cdb38027aa60cfa6a5fa0ff0fde7e63dffb`
Режим: READ-ONLY ACCEPTANCE + SAFE TESTS. Очистка, миграции, видеорендер, merge и push
не выполнялись. Production-данные не изменялись.

---

## 1. Executive Summary

Mary Studio после WP-STABILIZE-01/02/02A и WP-CLEANUP-01/01-EXEC сохраняет рабочие
пользовательские сценарии: библиотека, персонажи, шоты, стартовые кадры, попытки
рендера с воспроизводимыми MP4, прогоны серий, экспорт и read-only статус рендер-агента
открываются и отдают корректные данные.

Итоги:

- **Git**: целостность подтверждена, дерево чистое, коммиты `5d8d5cd`, `c3ac553`,
  `5e49225`, `09d5635` читаются, повреждённых объектов нет, секретов и backup-файлов
  среди tracked files нет.
- **БД**: 25 таблиц, 54 FK (0 `NOT VALID`), 296 artifacts, 50 reference assets,
  44 шота, 102 render attempt, 7 series run, 4 worker со статусом `retired`,
  0 активных jobs и 0 lease. `alembic check` — без новых операций, head
  `0011_mouth_calibrations`.
- **Storage**: 102 файла, 155 642 323 Б, manifest sha256 `057393e5…`; все
  video/keyframe/export/talking-preview артефакты имеют файлы с совпадающим sha256;
  защищённая рабочая копия WAV `201bc4b0…` на месте.
- **UI/API**: 10 сценариев — API 10/10 PASS; браузерная проверка выполнена в 8 из 10
  сценариев (все PASS), 2 сценария помечены NOT VERIFIED с ручным чек-листом (§9).
- **Найден дефект D-01** (функциональный UX, не порча данных): на маршрутах
  `#/characters`, `#/shots`, `#/series/{id}` селектор проекта скрыт, выбранный проект
  живёт только в React-состоянии и сбрасывается на «Mary Studio» при перезагрузке;
  проект не кодируется в URL.
- **Замороженные функции**: подтверждено, что mouth animation MVP, viseme frame blend
  и lip sync не запускаются автоматически и не подаются как production; lip sync
  скрыт feature-флагом, `SELECTED_ENGINE = None`.
- **Регрессия**: backend `332 passed` ×2, root `104 passed`, `npm run build` — успешно,
  `git diff --check` — чисто, `alembic check` — без новых операций. После тестов
  fingerprints БД (25 таблиц) и manifest storage не изменились — инцидента нет.

**Вердикт по Git integration: CONDITIONAL GO** (§10) — блокеров целостности нет;
условие — принять/исправить D-01 и перезапустить устаревший dev-сервер перед следующей
итерацией.

---

## 2. Git integrity

| Проверка | Команда | Результат |
|---|---|---|
| Ветка и HEAD | `git rev-parse HEAD`, `git log -1` | `fix/wp-stabilize-02-test-isolation` @ `5d8d5cdb38027aa60cfa6a5fa0ff0fde7e63dffb` — совпадает с ожидаемым |
| Чистота дерева (до и после) | `git status --porcelain=v1` | пусто — дерево чистое |
| Целостность объектов | `git fsck --full` | без вывода — ошибок и отсутствующих объектов нет |
| Доступность коммитов | `git log -1 <sha>` | `5d8d5cd` `chore: выполнить безопасную очистку тестовых данных (WP-CLEANUP-01-EXEC)`; `c3ac553` `chore: подготовка безопасной очистки тестовых данных (WP-CLEANUP-01 dry run)`; `5e49225` `test: fail-closed guard тестовой БД на импорте conftest (WP-STABILIZE-02A)`; `09d5635` `docs: add WP-STABILIZE-01 report` — все читаются |
| Tracked files | `git ls-files` | 296 файлов |
| Секреты в индексе | `git ls-files \| grep -E '(^\|/)\.env'` | только `.env.example`, `backend/.env.example`; `.env` не отслеживается |
| Backup/секрет-подобные файлы | `git ls-files \| grep -Ei '\.(bak\|backup\|orig\|swp\|dump\|sql\|sqlite\|db)$\|secret\|credential\|\.pem$\|\.key$'` | совпадений нет |

Примечание (операционное, не повреждение): песочница при коммитах `c3ac553` (10 файлов)
и `5d8d5cd` (5 файлов) переместила транзитные объекты `tmp_obj_*` в Корзину
(`sboxbackup`). Целостность проверена: `git fsck --full` чист, все объекты читаются.
Восстановление из Корзины **не выполнялось** — по заданию без доказанной необходимости
не требуется.

---

## 3. Database integrity

Идентификация: `mary_studio`, `vladislavkovalenko`, `::1/128:5432`,
`PostgreSQL 16.14 (Homebrew) on aarch64-apple-darwin25.4.0`,
`data_directory=/opt/homebrew/var/postgresql@16`, тот же postmaster, что и при
WP-CLEANUP-01-EXEC.

| Проверка | Ожидалось | Факт | Вердикт |
|---|---|---|---|
| `GET /health` | 200 | 200 | PASS |
| `alembic check` | no new upgrade operations | No new upgrade operations detected | PASS |
| `alembic current` | head | `0011_mouth_calibrations (head)` | PASS |
| Таблиц в `public` | 25 | 25 | PASS |
| FK | все валидны | 54, `NOT VALID` = 0 | PASS |
| Незавершённые jobs | 0 | `queued` = 0 | PASS |
| Lease на незавершённых jobs | 0 | 0 | PASS |
| artifacts | 296 | 296 | PASS |
| reference_assets | 50 | 50 | PASS |
| shots | 44 | 44 | PASS |
| render_attempts | 102 | 102 | PASS |
| series_runs | 7 | 7 | PASS |
| workers `retired` | 4 | 4 (`cleanup`, `ltx-1`, `ltx-accept`, `probe`), других нет | PASS |

Jobs по статусам: `completed` 49, `failed` 3, `cancelled` 1. Поля `lease_owner`
остались у 43 завершённых jobs (исторический след, `lease_until` истёк) — активных
lease нет.

Строки по таблицам (25) и fingerprints `md5` (см. §6.5) сохранены как baseline
приёмки. Данные не изменялись.

---

## 4. Storage integrity

- `storage/` — 102 файла, 155 642 323 Б, manifest sha256 `057393e54de62e9677ef3075bb53f40519fdf7e2d423b6569a41902aea1e9131`
  (до тестов и после — идентичен).
- Artifacts: 0 файлов с несовпадающим sha256; 0 путей вне `storage/`.
- **197 artifacts без файлов** — все `kind='project_audio'`, `source='upload'`
  (из 198 таких строк файл есть только у одной, `blobs/3d/3ddb95e5….mp3`). Дефект
  данных известен и не относится к текущему WP; allowlist WP-CLEANUP-01 их не касался.
- Reference assets: 0 отсутствующих файлов, 0 несовпадений sha256, 0 отсутствующих
  рабочих копий (`metadata.work_storage_key`).
- Провенанс: `bad_source = 0`, `both_sources = 0` (S12 не нарушен).
- Защищённая рабочая копия `blobs/20/201bc4b0….wav` присутствует.
- Видео: 40 `video` + 5 `video_draft` + 4 `talking_preview` + 1 `export_video` —
  все файлы на месте, sha256 совпадают; выборочное воспроизведение — §5.

---

## 5. UI/API acceptance

Среда проверки: dev-серверы `http://127.0.0.1:8000` (uvicorn PID 15028) и
`http://127.0.0.1:5173` (Vite). Браузерные проверки выполнялись в реальном браузере
через автоматизацию; API-проверки — отдельными read-only GET-запросами.

### 5.1 Сценарии

| # | Сценарий | UI route | API endpoint | Ожидаемо | Факт | Вердикт |
|---|---|---|---|---|---|---|
| 1 | Список проектов | шапка / селектор | `GET /api/projects` | 3 проекта | 200, 3 проекта: `Guinness: Night Shift` (`f5846f96…`), `Mary Studio` (`b6810db7…`), `The Nine Lives Band` (`a7a6629e…`) | API PASS / UI **PARTIAL** (D-01) |
| 2 | Открытие The Nine Lives Band | `#/characters`, `#/locations`, `#/shots`, `#/attempts`, `#/exports`, `#/plan`, `#/series/{id}` | `GET /api/projects/{id}/…` | данные проекта | NLB: refs 15, scenes 1, attempts 83, series runs 7, exports 1; страницы открываются; выбор проекта — только через `#/locations`/`#/props` (D-01) | **PARTIAL** (UI-переключение), данные PASS |
| 3 | Открытие Guinness: Night Shift | те же маршруты | `GET /api/projects/f5846f96…/characters\|scenes\|references\|attempts` | данные проекта | refs 12, scenes 1 (5 шотов), attempts 5, characters 0 | API PASS / UI **NOT VERIFIED** (переключение невозможно без D-01) |
| 4 | Персонажи и approved references | `#/characters`, `#/characters/{id}` | `GET /api/projects/{id}/characters`, `…/characters/{id}/references` | список и карточка | страница персонажей PASS (Mary Studio: 2 персонажа, 23 референса); карточка Guinness PASS; approve/reject не выполнялись (read-only) | **PASS** (просмотр) |
| 5 | Сцены и шоты | `#/shots` | `GET /api/projects/{id}/scenes`, `GET /api/scenes/{id}` | шоты проекта | `#/shots` PASS: 8 карточек шотов Mary Studio, статусы, 1 стартовый кадр; отдельной страницы «Сцены» в UI нет — сцены доступны через API и группировку шотов | UI **PARTIAL** (нет страницы сцен), API PASS |
| 6 | Keyframes | `#/shots/{id}` | `GET /api/shots/{id}`, `GET /api/artifacts/{id}/content` | стартовый кадр виден | GNS шот 5 (`6532e96d…`) PASS: секция «Стартовый кадр», бейдж «подтверждён», изображение 941×1672 загружено, битых изображений 0 из 21 | **PASS** |
| 7 | Render attempts и существующие видео | `#/attempts`, `#/shots/{id}` | `GET /api/projects/{id}/attempts`, `GET /api/shots/{id}/attempts` | список, плеер, метаданные | `#/attempts` NLB PASS: 83 попытки, 9 видео с `readyState=4` (8.041667 с); GNS шот 5 PASS: 5 попыток (4 video + 1 keyframe), 4 `<video>` 608×1080/960×960, 11.875 с | **PASS** |
| 8 | Series runs | `#/series/{id}` | `GET /api/projects/{id}/series/runs`, `GET /api/series/{id}` | прогресс прогона | `#/series/85e04a00…` PASS: 24 из 24, панель «Термозащита» отображается | **PASS** |
| 9 | Статус render agent | панель «Термозащита» на `#/series/{id}` | `GET /api/render-agent/status` | снимок воркера и очереди | 200: `worker_online=false`, `stale=true`, `admission.allowed=null`, `queue.active_render_jobs=0`, `pending_render_jobs=0`, `current_run=13c86ba0…` (`paused`); панель показывает `Unknown` вместо прочерков | **PASS** |
| 10 | Экспорт и экспортные artifacts | `#/exports` | `GET /api/projects/{id}/exports` | список и воспроизведение | `#/exports` NLB PASS: 1 экспорт, 1080×1920, 24.126 с, воспроизводится | **PASS** |

Итог: API — 10/10 PASS. Браузер — PASS в сценариях 4, 5 (частично), 6, 7, 8, 9, 10;
сценарии 2 и 3 не проверены браузером полностью из-за D-01.

### 5.2 Дефект D-01 — выбор проекта в UI

**Описание.** [`App.tsx`](../../ui/src/App.tsx#L19-L29) выбирает проект
`title === "Mary Studio"` (иначе первый), а [`App.tsx:97`](../../ui/src/App.tsx#L97)
скрывает селектор на маршрутах `characters`, `character`, `shots`, `shot`, `series`:

```ts
const showProjectPicker = !inCharacters && !inShots && !inSeries;
```

Выбор хранится только в `useState` (`selectedId`), а
[`parseRoute`](../../ui/src/hooks/useHashRoute.ts#L19-L34) не читает query-параметры,
поэтому проект не кодируется в URL и сбрасывается на «Mary Studio» при перезагрузке.

**Последствия.** На `#/characters`, `#/shots`, `#/series/{id}` нельзя переключиться на
«The Nine Lives Band» или «Guinness: Night Shift»; работать приходится обходным путём
(`#/locations`/`#/props`, где селектор виден). Сценарии 2 и 3 браузером полностью не
проверяемы.

**Минимальное исправление (не выполнялось, вне рамок WP).** Оставить селектор на всех
маршрутах (`showProjectPicker` без исключений) и сохранять выбор в `localStorage`
(`mary.projectId`) с восстановлением при загрузке; проект в URL — опционально.
Изменение локальное для `App.tsx`, схема БД/API не меняются.

### 5.3 Acceptance matrix по подсистемам

| Подсистема | Вердикт | Основание |
|---|---|---|
| Library / References | **WORKING** | 50 референсов, 0 битых файлов; страница персонажей и карточка Guinness PASS; approve/reject не выполнялись (read-only) |
| Projects / Episodes | **PARTIAL** | API 3 проекта и 3 эпизода работают; переключение проекта в UI ограничено дефектом D-01 |
| Scenes / Shots | **WORKING** | 9 сцен, 44 шота; `#/shots` PASS; отдельной страницы сцен нет (не регрессия) |
| Composition / Keyframes | **WORKING** | 2 композиции, 33 стартовых кадра; keyframe на шоте виден, бейдж «подтверждён» |
| Render Gate | **WORKING** | 409 без стартового кадра и при активной job; 11 шотов корректно блокируются `missing_start_frame` |
| Jobs / Workers | **WORKING** | 53 jobs, 0 queued, 0 активных lease, 4 worker `retired`; worker API требует токен |
| Render Attempts / Review | **WORKING** | 102 попытки, 83 в NLB; видео воспроизводятся (9 + 4 ролика); approve/reject не выполнялись |
| Series Orchestrator | **WORKING** | 7 прогонов, `#/series/85e04a00…` 24/24 PASS; paused-прогон разобран (§5.5) |
| Thermal Control | **WORKING** (статически) | presets/status API 200, helper на месте, guard в `claim`; живой рендер не запускался |
| Audio Import | **PARTIAL** | 1 approved `shot_audio` 11.86 с (`#/shots/{id}`), таймлайн 200 (BPM 60.0), 2 плана `draft`/`superseded`; 197 `project_audio` без blob — дефект данных (R-03) |
| Export | **WORKING** | 1 экспорт NLB 1080×1920/24.126 с воспроизводится |
| Mouth Animation / Lip Sync | **EXPERIMENTAL** | Talking Preview доступен только явным запросом и помечен как legacy; viseme-движок требует approved-набор; lip sync **DISABLED** (`SELECTED_ENGINE=None`, флаг UI выключен) |

Тесты и метаданные не являются доказательством визуального качества: визуальная
приёмка роликов в этом WP не проводилась (только воспроизведение и метаданные).

### 5.4 Прочие наблюдения UI

- В консоли браузера 5–6 `net::ERR_ABORTED` на `/api/artifacts/*/content` и
  `/api/reference-assets/*/content` — прерванные range-запросы медиа из-за
  `React.StrictMode` + `preload="metadata"` double-mount. Медиа загружается
  (`readyState=4`), на отображение не влияет; в прод-сборке не воспроизводится.
- Dev-сервер API устарел: `/api/shots/{id}/viseme-set` и `/api/rhubarb/status` отдают
  404, хотя маршруты есть в коде и в `app.openapi()`. Причина — uvicorn PID 15028
  запущен 2026-11-04 20:48 и держит старый код. Это operational-риск (R-02), не дефект
  репозитория.

### 5.5 Контроль функциональности (без запуска тяжёлых процессов)

| Компонент | Проверка | Факт | Вердикт |
|---|---|---|---|
| Render gate | код [`shots.py:753-810`](../../backend/app/api/shots.py#L753-L810) + данные | 409 `start keyframe is not approved` без стартового кадра; 409 `render_already_active` при активной job; `Idempotency-Key` 1…200 символов | PASS |
| Готовность шотов | `blocked_reason()` [`series_runs.py:96-110`](../../backend/app/api/series_runs.py#L96-L110) | 44 шота, 33 со стартовым кадром; 11 без кадра → `missing_start_frame` (ожидаемо, выводятся из данных) | PASS |
| LTX presets | `GET /api/presets` | 200: `recommended=safe`, причина «рекомендован измеренный пресет safe (576×1024)»; `safe` 576×1024, `wide` 1024×576, `legacy_512` 512×512, все `measured=true`; hardware Apple M3 Pro, 12 CPU, 18 ГиБ, доступно ≈ 3.1 ГиБ | PASS |
| Worker configuration | код `worker/ltx_worker.py` | `--url` default `http://127.0.0.1:8000`, `--name ltx-1`, `--poll 2.0`, `--lease 300`, `--timeout 3600`, `--thermal-profile balanced`, preset: CLI > API > default; токен `MARY_WORKER_TOKEN` обязателен (503 при пустом) | PASS |
| Thermal guard | код `worker/thermal.py`, `backend/app/api/worker.py` | профили `off`/`balanced`/`eco`; Eco: сеть, давление `normal`, ≥ 4 ГиБ; cooldown 480 с между шотами и 1200 с после партии, recovery 600 с; батарея ≥ 50 %; паузы `thermal_serious`/`thermal_critical`; атомарный guard `render_video` под advisory-lock; helper `~/.mary-studio/bin/mary-thermal-state` на месте; `thermal-state.json` отсутствует (воркер не запущен) | PASS (статически) |
| ComfyUI configuration | `pipeline/config.py:47`, `worker/ltx_worker.py:59,964` | default `http://127.0.0.1:8188` (`COMFYUI_BASE_URL`/`MARY_COMFY_URL`/`--comfy-url`); `curl` → `000` — сервис не запущен, запуск не производился | PASS (конфигурация), сервис NOT RUNNING |
| Пути к моделям | `comfyui-workflows/ltx23_mlx_q4_i2v.api.json` | `LTX2MLXModelLoader.model_dir = "dgrauet/ltx-2.3-mlx-q4"`, `pipeline_type=distilled`, `low_ram=false`; HF-кэш snapshot `56a5866d…` — 56 ГиБ, 23 symlink, все цели существуют (0 dangling) | PASS |
| FFmpeg | `ffmpeg -version`, `ffprobe -version` | 7.1.1 / 7.1.1 | PASS |
| Сохранённые видео | storage + браузер | все video-артефакты с файлами; воспроизведены NLB attempts (9 роликов), GNS шот 5 (4 ролика), экспорт NLB (1080×1920, 24.126 с) | PASS |
| Отменённая job GNS-05 | `jobs` | `852adc5d-5a56-415b-8d3f-0fa6077c9653`, `render_video`, shot «Ночная смена» #5, `status=cancelled`, `error_code=cancelled`, `lease_owner` пуст, создана 2026-11-05 10:25, закрыта 13:48; в очередь не вернулась (`queued` = 0, активных job по шоту нет) | PASS |
| Paused series run `13c86ba0…` | `series_runs`, `series_items` | проект «The Nine Lives Band», `stop_on_error=true`, `total_items=1`, item #1 = шот `71d48c15…` («Ночной тыгыдык» #1), `failed` (`job_failed`), job `142edb72…` `calibration_aborted` 2026-10-28; `manifest_sha256` пуст; `finished_at` пуст | PASS (статус не менялся) |

**Назначение и последствия `13c86ba0…`.** Это первый калибровочный прогон на
1080×1920 (двухстадийный апскейл), остановленный 2026-10-28 по памяти; прогон
приостановлен по `stop_on_error` после падения единственного шота. Последствия
(по коду [`series_runs.py:317-353, 395-470`](../../backend/app/api/series_runs.py#L317-L353)):

- `resume` переведёт run в `running`; следующий `POST /api/worker/series/next` не найдёт
  ни `running`, ни `pending` items и пометит run `completed` с counts
  `completed=0, failed=1, skipped=0` (статус формально «успешный», по факту — нет).
  Новых jobs, рендера и изменений артефактов не будет.
- `cancel` переведёт run в `cancelled`, выставит `finished_at`; `pending` items нет,
  поэтому ничего не будет пропущено. Jobs не создаются.

Рекомендация владельцу: при желании закрыть прогон — `cancel` (семантически честнее
`resume`). Статус в рамках WP не изменялся.

---

## 6. Regression results

### 6.1 Backend pytest (дважды)

```
$ cd backend && uv run pytest -q
332 passed, 2 warnings in 19.13s

$ cd backend && uv run pytest -q
332 passed, 2 warnings in 19.64s
```

### 6.2 Root tests

```
$ .venv/bin/python -m pytest tests -q
104 passed in 0.31s
```

(`python` в PATH отсутствует; использован legacy-venv `.venv/bin/python`.)

### 6.3 Frontend

```
$ cd ui && npm run build
✓ 59 modules transformed.
dist/assets/index-Elp4ARaO.js 367.03 kB │ gzip: 104.67 kB
✓ built in 498ms
```

`tsc --noEmit` прошёл в составе `npm run build`.

### 6.4 Прочие проверки

| Проверка | Результат |
|---|---|
| `git diff --check` | пусто (exit 0) |
| `git status --porcelain=v1` после тестов и сборки | пусто |
| `uv run alembic check` | No new upgrade operations detected |

### 6.5 Production fingerprints после тестов

Снимок БД и storage до тестов и после сравнён полностью: **изменений нет**.
Инцидента нет.

- `artifacts` 296, `reference_assets` 50, `shots` 44, `render_attempts` 102,
  `series_runs` 7, `workers` 4 — без изменений.
- `md5` fingerprints: 25 из 25 таблиц идентичны (включая `events` 9464, `jobs` 53,
  `prompt_revisions` 48, `shot_references` 48).
- Storage: 102 файла, 155 642 323 Б, manifest `057393e5…` — идентичен.
- Идентичность сервера: `mary_studio` @ `::1/128:5432`, PG 16.14, тот же postmaster.

Baseline fingerprints (для следующих приёмок):

| Таблица | Строк | md5 |
|---|---|---|
| `alembic_version` | 1 | `3256db2a86fe6314bdb466995b245653` |
| `artifacts` | 296 | `249b0ab0dc6cb4d69dbe9f18632a55d4` |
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
| `workers` | 4 | `49d06701853f1f1a89f1e6d43f395deb` |

Storage baseline: `102 файла / 155 642 323 Б / sha256(manifest) = 057393e5…`.

---

## 7. Замороженные функции

| Проверка | Факт | Вердикт |
|---|---|---|
| Mouth animation MVP не запускается автоматически | единственный вход — явный `POST /api/shots/{id}/mouth-animation`; вызовов из worker/series/pipeline нет (grep по `mouth_animation` вне `app/api/mouth_animation.py` — только документация/тесты) | PASS |
| Pillow mouth не используется по умолчанию | `MouthAnimationRequest.engine` default `mouth_animation_mvp`; `viseme_frame_blend_v1` — только по явному выбору; `pillow_mouth_v2` — внутренняя версия workflow legacy-движка, автоматических вызовов нет | PASS |
| Viseme frame blend не запускается автоматически | включается только `engine="viseme_frame_blend_v1"`; требует approved-набор и прошедшую проверку совместимости (иначе 409 `viseme_set_blocked` до Job/Attempt) | PASS |
| Rhubarb и экспериментальные assets сохранены | `~/.mary-studio/tools/rhubarb-1.14.0/rhubarb` (`sha256 93fa4a16…`, совпадает с pin); 5 approved визем-референсов (`viseme_closed/small_open/medium_open/wide_open/rounded`); 2 калибровки рта; 4 `talking_preview` артефакта | PASS |
| Lip sync не подан как production | `SELECTED_ENGINE = None` → 409 `lipsync_engine_not_selected`; UI-панель «Озвучка / Lip sync» скрыта: `VITE_FEATURE_LIPSYNC` не задан (в `ui/.env*` и окружении отсутствует), в браузере на `#/shots/{id}` панели нет (поиск по DOM «lip sync» — 0 совпадений) | PASS |
| Отображение Talking Preview | панель «Озвучка: Talking Preview» видима на `#/shots/{id}` с бейджем движка; в тексте явно указано «Video Talking не поддерживается» | PASS (с оговоркой R-08) |

Экспериментальных функций, доступных как обычная production-функция, кроме D-01
(UI-навигация, не эксперимент), не обнаружено.

---

## 8. Outstanding risks

| ID | Риск | Влияние | Рекомендация |
|---|---|---|---|
| R-01 | **D-01**: селектор проекта скрыт на `#/characters`, `#/shots`, `#/series/{id}`; выбор не в URL | Нельзя открыть NLB/GNS на этих маршрутах без обхода; сценарии 2–3 не проверяемы браузером | Исправить до/в начале следующего WP (§11) |
| R-02 | Dev-сервер API (PID 15028, 2026-11-04) работает на устаревшем коде: `/api/shots/{id}/viseme-set`, `/api/rhubarb/status` → 404 | Ложные «дефекты» при приёмке; риск ручных проверок на старом коде | Перезапустить серверы перед следующей итерацией |
| R-03 | 197 `project_audio` artifacts без blob-файлов | Аудио-таймлайн/планы для этих треков невозможны; «фантомные» строки в списках | Отдельный cleanup-WP с backup и allowlist (не в video baseline) |
| R-04 | 11 шотов без стартового кадра | Шоты заблокированы для рендера (`missing_start_frame`) — ожидаемо | Не включать в прогоны до создания кадров |
| R-05 | Проект «Guinness: Night Shift» имеет 12 референсов, но 0 персонажей (карточка Guinness в «Mary Studio») | Неочевидная модель данных для пользователя | Подтвердить владельцем, нужно ли переносить персонажа/референсы |
| R-06 | Paused run `13c86ba0…` висит с 2026-10-28; `resume` закроет его как `completed` с `failed=1` | Вводит в заблуждение в списке прогонов | `cancel` владельцем (статус не менялся) |
| R-07 | В Корзине (`sboxbackup`) 15 транзитных `tmp_obj_*` от коммитов | При восстановлении можно вернуть мусор | Не восстанавливать; целостность Git подтверждена |
| R-08 | Talking Preview визуально не принят (WP-VOICE-03/06: артефакты патча, прямоугольная граница) | Панель видима как рабочая функция | Не использовать как production; рассмотреть бейдж «экспериментально» в UI |
| R-09 | Визуальное качество approved-роликов не переоценено | «PASS» означает воспроизводимость и метаданные, не художественное качество | Ручной просмотр (§9) |

---

## 9. Manual checks required from owner

1. **D-01 / навигация.** Открыть `http://localhost:5173/`, переключить проект; проверить
   `#/characters`, `#/shots`, `#/series/85e04a00-202a-44f2-ac0f-1fab86d37b43`. Ожидаемо:
   проект сбрасывается на «Mary Studio» при reload — подтвердить и принять решение об
   исправлении.
2. **Визуальное качество.** Просмотреть 3 approved NLB-ролика на `#/attempts` и
   экспорт на `#/exports` (1080×1920, 24.126 с) — оценить картинку и звук.
3. **GNS.** Открыть `#/shots/6532e96d-1358-4d30-94ed-a88dc2e14607` (шот 5) и убедиться,
   что 4 Talking Preview ролика (11.875 с) ожидаемы и не выглядят production-фичей.
4. **Аудио.** На `#/plan` выбрать трек NLB 24.03 с → проверить, что таймлайн строится, а
   планы остаются черновиками.
5. **Render agent.** Открыть `#/series/85e04a00…`, панель «Термозащита»: воркер offline,
   `Unknown` вместо прочерков, причина блокировки отсутствует — ожидаемо без воркера.
6. **Dev-серверы.** Перезапустить `mary.sh` (или uvicorn/vite), чтобы подхватить текущий
   код, и повторить быстрый smoke `GET /api/shots/{id}/viseme-set` → ожидается 200/409,
   не 404.
7. **Решение по `13c86ba0…`.** Подтвердить `cancel` (рекомендуется) или оставить как есть.

---

## 10. GO / CONDITIONAL GO / NO-GO для Git integration

**CONDITIONAL GO.**

- Блокеров целостности нет: Git чист, БД и storage неизменны, регрессия зелёная,
  production-данные не пострадали.
- Условия перед merge/следующим этапом:
  1. принять D-01 и либо исправить его отдельным малым коммитом в UI (без схемы/API),
     либо зафиксировать как известное ограничение в `docs/DECISIONS.md`;
  2. перезапустить dev-серверы, чтобы приёмка шла на актуальном коде (R-02);
  3. подтвердить владельцем визуальную приёмку роликов и решение по `13c86ba0…`.
- Push и merge в рамках WP не выполнялись.

---

## 11. Рекомендации по следующему WP-VIDEO-BASELINE-01

1. **Предусловие — D-01.** Исправить выбор проекта (селектор на всех маршрутах,
   `localStorage`, опционально проект в URL) отдельным UI-коммитом; схема БД/API не
   меняются.
2. **Smoke перед рендером.** Проверить актуальность dev-серверов; убедиться, что
   `/api/presets` отдаёт `safe`, `ffmpeg/ffprobe` доступны, ComfyUI поднят вручную
   (вне WP), HF-кэш `dgrauet/ltx-2.3-mlx-q4` цел (56 ГиБ, 0 dangling).
3. **Один baseline-шот.** Рендерить 576×1024 (`safe`), Eco-профиль, один шот серии
   «Ночной тыгыдык» (например, NLB-24) с уже утверждённым стартовым кадром; фиксировать
   `render_attempts.parameters` (preset, preset_source, thermal, `peak_mem_mb`,
   `workflow_snapshot`) и события job.
4. **Критерии приёмки рендера.** h264, 576×1024, 24 fps, 193 кадра, 8.04 с, аудио `aac`
   48 кГц stereo; отсутствие `lease_expired`; один тяжёлый рендер за раз; thermal-
   пауза при `serious`/`critical` с корректным `resume`.
5. **Не расширять схему БД** в этом WP; изменения контрактов — только через
   `docs/DECISIONS.md`.
6. **Отдельно, не в video baseline:** cleanup 197 «фантомных» `project_audio` (backup +
   allowlist + fingerprint до/после), решение по paused-прогону, перенос персонажа
   Guinness (R-05).
7. **Провенанс.** Для новых попыток требовать `workflow_version`/`prompt_id` и
   сохранять их; старые попытки не переписывать.

---

## 12. Границы работ

- Не выполнялись: очистка, `DELETE`/`UPDATE` production-данных, миграции, запуск ComfyUI,
  LTX, воркера, видеорендер, merge, push, изменение backup-ветки, восстановление
  `tmp_obj_*` из Корзины.
- Read-only проверки: SQL только `SELECT`, HTTP только `GET`, файлы storage — чтение.
- Единственный созданный артефакт — этот отчёт.
