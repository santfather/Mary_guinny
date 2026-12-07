# WP-MARY-STUDIO-FULL-AUDIT-04 — Comprehensive Project Audit

> Проект: **Mary Studio**. Репозиторий: `/Users/vladislavkovalenko/Projects/Mary_Guiness`.
> Дата: **2026-11-09**. Ветка: `fix/wp-stabilize-02-test-isolation`, HEAD: `c7acd02`.
> Режим: **FULL READ-ONLY AUDIT + SAFE TESTS + ARCHITECTURE REVIEW**.
> GPU/inference/render не запускались; production DB/storage не изменялись; миграции,
> cleanup, approve/reject и коммиты не выполнялись. Чужие незакоммиченные файлы не
> изменялись. Отчёт создан как единственный новый файл; не закоммичен.

---

## 1. Executive Summary

1. **Ядро Mary Studio работает и подтверждено данными.** 6 проектов, 68 шотов,
   13 сцен, 71 референс (44 approved), 94 job (89 completed), 167 `render_attempts`,
   363 артефакта, 18 573 события. 22 шота имеют утверждённый дубль; 2 собранных
   экспорта; 7 прогонов серий. Бэкенд-тесты: **360 passed**; корневые: **104 passed**;
   UI: **10 passed**; `npm run build` — успешно; `alembic check` — no new operations.
2. **Но production readiness — NO-GO.** Причины: (а) P0-риск памяти — 10 из 10 полных
   рендеров упираются в `pressure=4`, пик 17 019–17 750 MB из 18 432 MB, а admission
   `balanced` требует всего 2 ГиБ и не читает swap; (б) worker API фактически
   **fail-open** — живой backend принимает дефолтный токен `change-me`; (в) публичный
   API без аутентификации; (г) `lease_expired` — терминальный тупик, cancel job нет;
   (д) серийный путь не фиксирует prompt snapshot/seed; (е) Cut Continuation — это
   I2V, а не video-context; полный 193-кадровый рендер v3 обоснованно NO-GO.
3. **Инцидент WP-03R — не случайность, а свойство конфигурации.** Модель резидентно
   требует ≈27,3 GB весов при 18,4 GB RAM; `low_ram=false`; `cfg_scale` для distilled —
   no-op; pressure 4 неизбежен. Защищать нужно не от pressure 4 как такового, а от
   **второго рендера**, запуска при истощённом swap и потери результата.
4. **За последние 4 дня сделан большой шаг, но он не закоммичен в main.** 17 коммитов
   впереди `main` (`2d3fc72`), 20 untracked-файлов (5 MB), 2 modified-файла
   (`backend/app/preflight.py`, `backend/app/set_shot_prompts.py`). Ветка содержит
   continuation MVP, v3 preview, backup/restore-проверку, test isolation, UI fix.
   Риск потери незакоммиченной работы — P2.
5. **Данные структурно здоровы, содержательно — с известными дефектами.** 54 FK,
   0 нарушений; approved-референсы: 44/44 файла на месте, sha256 совпадает; 22
   approved-попытки завершены и имеют артефакты. При этом **197 artifacts
   (`project_audio`, 18 924 412 B) ссылаются на отсутствующие файлы** — историческое
   состояние, не изменилось; все 197 не используются проектами/сценами/планами.
   3 worker-строки имеют stale `status='active'`; 1 paused-прогон с failed-item висит
   с 2026-10-28. 0 активных job, 0 `lease_expired`, 0 running-attempts.
6. **Документация частично устарела.** `ARCHITECTURE.md` (baseline v1.3) не менялся;
   `DECISIONS.md` дошёл до §4.24; но `ROADMAP_MARY_STUDIO.md` §6 — на 2026-11-04,
   `AGENTS.md` §8 — 298/104 теста (сейчас 360/104), `README.md` — «14 passed, 1 failed»
   из эпохи WP-00C, `OPEN_QUESTIONS.md` не знает о continuation. Это P3, но вводит
   в заблуждение.
7. **Тестовая инфраструктура выросла, но E2E и статический анализ отсутствуют.**
   Playwright не установлен; `ui/tests` — один файл на 10 тестов чистой функции;
   линтеров/coverage/CI нет. GPU/термозащита проверены mock-тестами и одним Eco-
   acceptance; реальный memory-pressure mid-render тестами не покрыт.
8. **Главный вывод для человека.** Mary Studio — рабочий локальный инструмент
   библиотеки/референсов/keyframe/I2V и сборки, но **не production-продукт**.
   Ближайший разумный шаг — Stage A (безопасность памяти, auth, cancel, provenance),
   затем controlled preview; полный continuation-рендер — только после Stage C.
9. **Сводно:** **2×P0** (M-01, M-02), **9×P1** (S-01, S-02, A-01, A-02, M-03, M-04,
   V-01, U-01, U-06), остальное — P2/P3. Ни один P0/P1 не требует миграции БД;
   большинство исправлений — код/конфигурация/UX.

### 1.1. Дельта с предыдущего аудита (2026-11-05)

| Показатель | 2026-11-05 | 2026-11-09 | Комментарий |
|---|---:|---:|---|
| Проекты / шоты / сцены | 3 / 44 / 9 | **6 / 68 / 13** | +Reboot, +Horse, +WP-02A test |
| Референсы (approved) | 50 (29) | **71 (44)** | все approved-файлы на месте |
| Job (completed) | 53 (45) | **94 (89)** | 0 активных, 0 `lease_expired` |
| Render attempts | 102 | **167** | 89 completed video |
| Artifacts | 297 | **363** | 197 missing project_audio |
| Events | 9 464 | **18 573** | heartbeat-шум |
| Approved attempts | 0 | **22** | Reboot 7 + Horse 15 |
| Backend tests | 298 (заявлено) | **360 passed** | реальный прогон |
| Pending job | 1 (`852adc5d…`) | **0** | job отменён 2026-11-05 |
| Storage | 149 MB | **288 MB** | +video/refs |
| main | `2d3fc72` | `2d3fc72` | ветка +17 коммитов |

---

## 2. Архитектура проекта

### 2.1. Фактическая карта (as-built)

```text
Browser (React 19 + TypeScript + Vite, 127.0.0.1:5173)
  │  hash-routes: #/characters, #/locations, #/props, #/shots, #/shots/{id},
  │  #/attempts, #/exports, #/plan, #/series/{id}; проект в localStorage
  ▼
FastAPI 0.115 / SQLAlchemy 2 / Pydantic v2 (127.0.0.1:8000)
  │  публичные роутеры БЕЗ auth; /api/worker/* — один общий токен
  │  jobs = источник истины очереди; SSE отсутствует, UI polling
  ▼
PostgreSQL 16.14 (mary_studio, 16 MB, head 0011_mouth_calibrations)
  │  25 таблиц, 54 FK, lease/heartbeat, partial unique index
  ▼
Worker Agent (pull: claim → heartbeat → artifacts → complete/fail)
  │  worker/ltx_worker.py; thermal gate; caffeinate; state-файл
  ▼
ComfyUI (127.0.0.1:8188, commit 0b05cd8a…, custom node comfyui-ltx2-mlx d38b63ab…)
  │  workflow ltx23_mlx_q4_i2v.api.json: LoadImage → LTX2MLXModelLoader
  │  → LTX2MLXGenerate (model dgrauet/ltx-2.3-mlx-q4, distilled, low_ram=false)
  ▼
storage/blobs (content-addressed, sha256; 165 файлов, 288 MiB)
  │  artifacts: attempt / composition / upload / import / export
  ▼
Approval (shots.approved_attempt_id; reference_assets.status; compositions/plans)
  ▼
Assembly/Export (backend/app/assembly.py, FFmpeg 7.1.1 → 1080×1920/24 fps H.264+AAC)
```

### 2.2. Точки интеграции, которые реально существуют

| Точка | Факт | Где |
|---|---|---|
| UI → API | `fetch` к относительным `/api/...`; Vite proxy на 8000 | `ui/src/api/client.ts:176-189` |
| API → DB | SQLAlchemy `Session(engine)`; одна транзакция на запрос | `backend/app/api/deps.py:14-19` |
| API → job queue | `jobs` + partial unique index; нет Redis | `backend/app/models.py:252-299` |
| Worker → API | claim/heartbeat/artifacts/complete/fail/resume | `worker/client.py` |
| Worker → ComfyUI | HTTP `/prompt`, `/history`, `/view`, `/queue` | `pipeline/comfyui/client.py` |
| ComfyUI → MLX | custom node `comfyui-ltx2-mlx` (Python, MLX) | `runtime/ComfyUI/custom_nodes/...` |
| Ollama | planner/production plan, **не** видеорендер | `backend/app/planner.py`, `production_plan.py` |
| FFmpeg | frame extraction, audio envelope/waveform, assembly, mouth animation | `continuation.py`, `audio_timeline.py`, `assembly.py`, `mouth_animation.py` |
| Storage | `BlobStore` content-addressed, atomic publish | `backend/app/storage.py` |
| Approval | `shots.approved_attempt_id`, `reference_assets.status`, composition/plan status | `api/shots.py`, `api/reference_assets.py` |
| Export | `artifacts.source='export'`, metadata с клипами | `api/exports.py`, `assembly.py` |

### 2.3. Чего в архитектуре нет (не путать с «сломано»)

- Нет отдельного сервиса MLX/Ollama для видео: MLX живёт внутри ComfyUI.
- Нет SSE/WebSocket-событий в UI: только polling 3 с.
- Нет cancel job, retry job, queue UI, project/character/prompt CRUD.
- Нет фонового reaper для lease: `_expire_leases` вызывается только из `claim`.
- Нет автоматического backup/restore-скрипта в репозитории (есть разовые отчёты).
- Нет T2V-продуктового пути, True Extend, Video Reference, camera control,
  negative prompt, identity-conditioning для LTX.

### 2.4. Соответствие работающего backend текущему HEAD

Живой backend (127.0.0.1:8000, PID 26081, cwd `backend/`) отдаёт `/openapi.json`,
**побайтово совпадающий** со спецификацией, сгенерированной из текущего рабочего дерева:
87 путей, одинаковые `components`/`paths`. Схема содержит `seed` в
`ShotRenderRequest` — поле, добавленное коммитом `b4f462e` (последний code-коммит
перед docs-коммитом HEAD `c7acd02`). Значит, процесс как минимум включает код
`b4f462e` и не обслуживает старый API без seed. Два uncommitted-файла
(`preflight.py`, `set_shot_prompts.py`) не меняют OpenAPI, поэтому их наличие/отсутствие
по схеме неразличимо.

Ограничение: **эндпоинта версии/commit SHA нет**, поэтому точное соответствие
процесса HEAD и рабочему дереву недоказуемо; инцидент WP-03R §2 (backend 10:19
обслуживал запросы до коммита `b4f462e`) показывает, что это реальный процессный риск.
Митигация — T-08: `GET /api/version` с `git rev-parse HEAD`, `dirty`, `started_at`;
показывать в UI/health; перезапускать backend после изменений кода.

---

## 3. Реализованные функции

| Функция | Подтверждение |
|---|---|
| Проекты → эпизоды → сцены → шоты (создание сцен/шотов) | 6 проектов, 68 шотов; API `GET /api/projects`, `POST /api/scenes/{id}/shots` |
| Библиотека персонажей/локаций/предметов | 2 персонажа, 3 локации, 2 предмета; UI `#/characters`, `#/locations`, `#/props` |
| Референсы: upload, approve/reject, метаданные, primary | 71 референс, 44 approved; `api/reference_assets.py` |
| Bible-версии (read-only UI) | 2 версии; `GET /api/characters/{id}/bible` |
| Композиции и слои, preview | 2 композиции, 2 слоя; `api/compositions.py` |
| Keyframe: из композиции/референса, promote-keyframe | 70 keyframe-артефактов; `api/shots.py:693-892` |
| Render-gate → job → worker → LTX I2V | 89 completed video; 576×1024/193/24 и 1024×576/121/30 |
| Очередь: lease, heartbeat, recovery, idempotency | `worker.py`; WP-M4 recovery; 0 активных job |
| Review попытки: approve/reject, preview-запрет | 22 approved; `api/shots.py:427-486` |
| Series run: порядок, pause/resume/stop-after-current/cancel | 7 прогонов; 33 item |
| Thermal gate: profiles, cooldown, hysteresis, caffeinate | 33+38 тестов; Eco acceptance NLB-25 |
| Presets `safe`/`wide`/`legacy_512` | `GET /api/presets`; 24/3/1 измеренных прогонов |
| Export: FFmpeg trim/scale/pad/concat/H.264/AAC | 2 export artifact; NLB 24.126 s, Horse 40.336 s |
| Audio: import WAV/MP3/M4A/AAC, PCM 48 kHz, envelope, waveform | `shot_audio.py`, `audio_timeline.py` |
| Production plan (draft) + timeline | 2 revisions; BPM 60.0 |
| Video continuation MVP: source → frame → keyframe → I2V → seam diagnostics | 2 source, 2 frames, 4 continuation attempts |
| UI: project memory, attempts page, series page, thermal panel | `WP-UI-FIX-01`, `WP-M5`, `WP-THERMAL-03` |

---

## 4. Частично реализованные функции

| Функция | Что есть | Чего не хватает |
|---|---|---|
| Cut Continuation | upload MP4, frame first/last/time, approve, keyframe, I2V, seam SSIM | видео-контекст в модель не передаётся; дрейф кадрирования; нет A/V continuity |
| Series run | create/start/pause/resume/stop/cancel, one-job-at-a-time | payload без prompt snapshot/seed; shot selection по глобальному `sequence_no`; deadlock на pending; нет response_model |
| Thermal safety | admission, cooldown, hysteresis, state/log | нет swap, LPM не в admission, нет mid-render реакции, нет `/free` |
| Export/монтаж | trim/scale/pad/concat, audio track | жёстко 24 fps; UI без trim/перестановки; нет 30 fps; master Reboot вне artifacts |
| Project lifecycle | список проектов, выбор, импорт CLI | нет `POST /api/projects`, `POST /api/characters`, prompt CRUD |
| Shot lifecycle | создание, render, approve | нет `PATCH /api/shots`, `keyframe_ready/queued/generating/review` не выставляются |
| Approval | approve/reject референсов/попыток/композиций | нет identity «кто утвердил», нет confirm-диалогов, гонки approve/reject |
| Talking preview | 4 MP4, UI-панель, viseme set | experimental; approvable как финальное видео; качество не принято |
| Lip sync | adapter + 409 + UI-флаг | движок не выбран; всегда 409 |
| Scene planner | API, редактор, fallback | 0 записей; не создаёт изображения |
| Backup | разовый `pg_dump` + файлы + restore-check 2026-11-08 | нет скрипта/расписания; после 2026-11-08 backup не снимался |
| Auth | worker token (один общий) | публичный API без auth; default `change-me` |
| Continuation provenance | prompt snapshot/seed/target для ручного render | серия и старый keyframe теряют target/origin; `model_hash` — repo id |

---

## 5. Отсутствующие функции

| Функция | Почему отсутствует / чем подтверждено |
|---|---|
| **T2V как продуктовый режим** | Нода допускает `image=None`, но `queue_render` требует keyframe (`shots.py:955-956`), адаптер требует `image` (`ltx_adapter.py:25-35`), воркер падает `missing_start_image` (`ltx_worker.py:662-671`) |
| **True Extend** | В библиотеке 0.18.0 есть `ExtendDistilledPipeline.extend_from_video` (25 carry-кадров), но нет ноды/workflow/ветки воркера (`extend_distilled.py:180-236`) |
| **Video Reference (multi-image/end-frame)** | Пайплайн умеет `images[]` с `frame_idx`, но нода имеет только один `image` (`generate.py:60-78`); адаптер требует один `LoadImage` |
| **Camera control / negative prompt** | В ноде нет входов; `negative_prompt` в БД не читается; `cfg_scale` для distilled — no-op (`distilled.py:401-422`) |
| **Identity-conditioning** | Нет IP-Adapter/CLIP/DINO/ControlNet для LTX; identity-референс используется только для PNG keyframe |
| **Job cancel/retry** | Нет `POST /api/jobs/{id}/cancel`; `cancel_requested` никем не пишется; воркер не читает статус heartbeat |
| **SSE/события в UI** | `GET /api/jobs/{id}/events` есть, UI его не использует; polling 3 с |
| **Project/character/prompt CRUD** | `projects.py` — только GET; `characters.py` — 4 GET; prompt-маршрутов нет |
| **Scene/episode script UI** | Нет API эпизодов; import/preflight — только CLI/API |
| **Queue/job history UI** | `GET /api/jobs` не используется UI |
| **Render settings/ETA в UI** | `/api/presets` не в клиенте; нет выбора 576×1024/1024×576 |
| **30 fps export** | `assembly.py` жёстко 1080×1920/24; Reboot master собран внешним ffmpeg |
| **A/V continuity на стыке** | Аудио источника не передаётся; LTX генерирует новое аудио |
| **Drift-метрики в продукте** | `continuity` отдаёт SSIM/дифф/яркость; centroid/bbox/area — только /tmp-скрипты |
| **`continuity_from_shot_id` цепочка** | Колонка есть, не используется |
| **Автоматический backup/restore** | Только разовые ручные отчёты; restore-check 2026-11-08 |
| **E2E/Playwright** | В `ui/package.json` нет Playwright; один unit-тест |
| **Static analysis/CI** | Нет ruff/mypy/eslint/coverage/CI |

---

## 6. Подтверждённые дефекты

> Формат: ID · severity · точный источник · доказательство (кратко) · последствие ·
> предлагаемое исправление · сложность · критерий приёмки. P0/P1 разобраны подробно
> в §6.1–§6.2; P2/P3 — в таблице §6.3. Доменные детали — §7–§11, §13.

### 6.1. P0 — блокирует любой новый GPU-рендер

#### M-01 · P0 · Mid-render memory safety отсутствует; admission 2 ГиБ ниже измеренной потребности

- **Источник:** `worker/thermal.py:82-104` (profiles), `:491-557` (`_evaluate`), `:544-548`
  (min_free), `:635-654` (`touch`), `:689-708` (`sample`); `worker/ltx_worker.py:375-388`
  (on_poll каждые 5 с); `docs/REPORTS/WP_VIDEO_CONTINUATION_03R_REPORT.md:83-94`;
  `docs/REPORTS/WP_RENDER_PERFORMANCE_01_REPORT.md:28-31, 300-306`.
- **Доказательство:** 03R: `peak_mem_mb=16655`, `min_available_mb=1777`,
  `max_pressure_level=4`, swap вырос до 9,7 GiB, job завершён без OOM. 10/10 полных
  рендеров: peak 17 019–17 750 MB, pressure 4. `balanced` требует `min_free_gib=2.0`,
  `require_normal_pressure=False`; `sample()` только пишет телеметрию, `touch()` всегда
  возвращает `Decision(True, "rendering")`; swap не читается нигде.
- **Последствие:** admission пропускает рендер при ≈5,4 ГиБ свободных (03R:
  `available_mb=5490`), рендер
  уходит в swap; следующий рендер/экспорт/браузер могут привести к jetsam/зависанию.
  Guard не защищает mid-render; результат 30–40 мин может быть потерян при аварии.
- **Исправление:** новый `Probes.swap()` (`sysctl vm.swapusage`), писать
  `swap_start/peak/end`; поднять admission до ≥8 ГиБ для production и ≥6,5 ГиБ для
  preview, `swap_free ≥ 1,5 ГиБ`; pressure 4 — ожидаемый режим, не abort-триггер;
  при `swap_free < 10 %`/`available < 0,7 ГиБ` 3 сэмпла — блокировать новые job и
  ставить `memory_critical`; abort только по флагу `--memory-abort-on-critical`
  (default off), с `fail` и без артефакта; не убивать prompt «в полёте».
- **Сложность:** M. **Приёмка:** тест на телеметрии 03R детектирует critical и
  блокирует следующий claim; `parameters.thermal.swap_peak_mb` не None; повторный
  preview запускается только при ≥6,5 ГиБ и `swap_free ≥ 1,5 ГиБ`; live-прогон
  фиксирует swap в БД.

#### M-02 · P0 · Render-guard проверяет БД, а не ComfyUI: после `lease_expired` возможен второй рендер

- **Источник:** `backend/app/api/worker.py:304-338` (`_CLAIM_SQL`, `NOT EXISTS` по
  `jobs.status`), `:148-171` (`_expire_leases`), `:366` (expire только в claim);
  `backend/app/api/series_runs.py:486-527`; `worker/ltx_worker.py:729-732`.
- **Доказательство:** guard блокирует только `render_video` в `leased/running`;
  `lease_expired` не блокирует. Воркер прямо пишет: «рендер в ComfyUI не отменяется».
  `GET /api/render-agent/status` и `queue` не проверяются перед claim.
- **Последствие:** worker убит/уснул → lease истёк → новый claim разрешён, а ComfyUI
  всё ещё считает старый prompt. На 18 ГиБ это либо очередь из двух тяжёлых prompt,
  либо второй рендер при живом первом; `/interrupt` глобальный и может убить не тот
  prompt. Это и есть риск «двух рендеров на 18 ГиБ».
- **Исправление:** перед claim читать ComfyUI `/queue` и `/history`; если жив чужой
  prompt — не claim, а recover/finish его; singleton-lock воркера (PID/port) на одной
  машине; `lease_expired` не должен разрешать новый рендер, пока старый prompt жив.
- **Сложность:** M. **Приёмка:** при непустом `/queue` claim не выдаёт новый рендер;
  после kill -9 и истечения lease второй `/prompt` не отправляется; в `/history`
  ровно одна запись; live-тест на одном шоте.

### 6.2. P1 — блокирует production/доверие к данным

#### S-01 · P1 · Worker API fail-open: дефолтный токен `change-me` принят живым backend

- **Источник:** `backend/app/config.py:52`; `backend/app/api/worker.py:68-84`.
- **Доказательство:** `POST /api/worker/jobs/000…/heartbeat` с `X-Worker-Token: change-me`
  → **404** (`job not found`, т.е. auth пройдена); с bogus-токеном → 401; без токена →
  401. В `config.py` дефолт `change-me`, `503` только при пустом значении. Живой
  backend принимает дефолтный токен (независимо от того, задан ли env явно или
  отсутствует).
- **Последствие:** любой локальный процесс (и страница при DNS rebinding) может
  claim/complete/fail job, загружать поддельные артефакты и писать `parameters` —
  подмена провенанса и результата рендера.
- **Исправление:** `worker_token=""`; fail-closed на старте при пустом/`change-me`/
  коротком токене; `.env.example` — генерировать `secrets.token_urlsafe(32)`; тест
  «без токена приложение не стартует/503».
- **Сложность:** S. **Приёмка:** без env — 503/старт падает; `change-me` отклоняется;
  `grep -rn "change-me" backend/app` пуст; live-проверка 401.

#### S-02 · P1 · Публичный API без аутентификации; нет `TrustedHost`/`Origin`

- **Источник:** `backend/app/main.py:42-70` (роутеры без dependencies); `deps.py:30-36`
  (`require_project` — только существование); живой `GET /api/projects` → 200.
- **Доказательство:** 87 путей OpenAPI, под токеном только `/api/worker/*`;
  `GET /api/projects` без auth → 200; `GET /api/projects` с `Host: evil.example` → 200
  (нет `TrustedHostMiddleware`). CORS нет, но это не мешает mutation-запросам.
- **Последствие:** любой локальный процесс/страница (DNS rebinding/CSRF) может
  читать/менять все проекты, ставить approved, запускать рендер, загружать файлы.
  Инвариант «approved ставит только человек» технически не защищён.
- **Исправление:** единая auth-зависимость на публичные роутеры (сессионный/локальный
  токен, отдельный от worker); `TrustedHostMiddleware(["127.0.0.1","localhost"])`;
  `Origin`/`Sec-Fetch-Site` для mutating; CSRF-заголовок; worker-токен не даёт approve.
- **Сложность:** M. **Приёмка:** без токена `GET /api/projects`/`POST /render`/
  `POST /approve` → 401; `Host: evil.example` → 400; `Origin: https://evil.example` →
  403; UI работает с новым заголовком; есть запись в `DECISIONS.md`.

#### A-01 · P1 · `lease_expired` — тупик: job не перевыдаётся, attempt остаётся `running`, cancel/retry нет

- **Источник:** `models.py:56-63` (ACTIVE включает `lease_expired`), `:262-270`
  (partial unique index); `shots.py:975-986` (`render_already_active`); `worker.py:148-171`
  (expire не трогает attempt), `:366` (только claim); `jobs.py` (только GET).
- **Доказательство:** `_CLAIM_SQL` берёт только `pending/retry_wait`; `lease_expired`
  не перевыдаётся; `render` навсегда 409; attempt не переводится в failed; sweeper-
  фона нет. В текущей БД 0 `lease_expired`, но дефект латентный.
- **Последствие:** после сна/краша воркера шот блокируется до ручного SQL; UI вечно
  показывает «Рендер уже запущен»; `render_attempts.status='running'` остаётся навсегда,
  искажая историю/экспорт.
- **Исправление:** `POST /api/jobs/{id}/cancel` (guard: id+kind+status+attempts=0+
  lease_owner IS NULL) и `retry` для lease_expired; при expire закрывать attempt
  (`failed`, `error_code='lease_expired'`); фоновый reaper (60 с) или на `resume`;
  снимать блокировку шота, если активных job нет.
- **Сложность:** M. **Приёмка:** expire → attempt не running; публичный cancel/retry →
  `render` снова 202; claim выдаёт job; тест на два параллельных resume/cancel.

#### A-02 · P1 · Серийный render не фиксирует prompt snapshot/seed/revision

- **Источник:** `series_runs.py:528-540` (payload без prompt/seed); `worker.py:232-248`
  (fallback на «последнюю» ревизию в момент claim); `shots.py:999-1011` (ручной путь
  снапшот делает).
- **Доказательство:** в `jobs.payload` только `shot_id`, `start_keyframe_artifact_id`,
  `series_run_id`, `series_order`, `queued_at`. В БД только 1 из 94 job имеет `prompt`
  (v3); 85 completed render job — без snapshot (исторические, но серия и сейчас его
  не пишет).
- **Последствие:** изменение промпта между `series/next` и `claim` (пауза, CLI
  `set_shot_prompts`) меняет рендер; `render_attempts.prompt_revision_id` = NULL;
  провенанс и воспроизводимость серии теряются.
- **Исправление:** общий `build_render_payload()` для `queue_render` и `series_next`
  (prompt, revision_id/version/sha256, shot_key, seed, frames, fps); fallback оставить
  только для исторических job.
- **Сложность:** S. **Приёмка:** `GET /api/jobs/{id}` серийной job содержит
  `prompt_revision_id`; attempt заполнен; тест «изменили промпт после series/next до
  claim → inputs старый».

#### M-03 · P1 · Deadlock серийного цикла на pending job после сбоя claim

- **Источник:** `worker/ltx_worker.py:855-895`; `series_runs.py:404-437`.
- **Доказательство:** если `series_next` вернул `queued`, а `claim` упал/вернул None,
  следующий `series_next` видит item со статусом `running` и job `pending` → возвращает
  `status="running"`; ветка `:867-869` спит и `continue`, никогда не вызывая `claim`.
- **Последствие:** воркер вечно спит; pending job не обрабатывается; серия висит.
- **Исправление:** в ветке `running` при `job_status in ("pending","retry_wait")`
  пытаться `claim` эту job; счётчик неудач → выход с баннером; `busy` для чужого
  активного рендера оставить.
- **Сложность:** S. **Приёмка:** сбой claim → следующий цикл клеймит ту же job;
  после N неудач — выход; тест.

#### M-04 · P1 · Нет канала отмены job; воркер игнорирует `status` из heartbeat

- **Источник:** `models.py:47` (`cancel_requested`), `:262-270` (индекс);
  `worker.py:521-526` (heartbeat возвращает status, но воркер его не читает);
  `ltx_worker.py:729-732`; `jobs.py` (нет cancel); `series_runs.py:339-353` (cancel
  серии не трогает prompt).
- **Доказательство:** `grep cancel_requested` — только models/comments; `POST /interrupt`
  не вызывается; `cancel_series_run` только skipped pending items; running job
  продолжается.
- **Последствие:** нельзя безопасно остановить текущий рендер; оператор убивает
  воркер/ComfyUI, теряя результат и оставляя lease/attempt в inconsistent state.
- **Исправление:** cancel-эндпоинт → `cancel_requested`; воркер на poll проверяет
  статус, вызывает `/queue` + `/interrupt` только для своего prompt, ждёт `/history`,
  затем `fail`/`cancelled` с `attempt.failed`; `stop-after-current` не отменяет текущий.
- **Сложность:** M. **Приёмка:** cancel running → prompt остановлен, attempt failed,
  артефакт не опубликован; cancel pending → job cancelled без attempt; чужой prompt
  не затронут.

#### V-01 · P1 · Cut Continuation — это I2V; полный 193-кадровый рендер v3 NO-GO

- **Источник:** `worker/ltx_worker.py:291` (`start = _start_image(inputs)`), `:662-671`;
  `worker.py:262-281` (continuation только metadata); `comfyui-workflows/ltx23_mlx_q4_i2v.api.json`;
  `docs/REPORTS/WP_VIDEO_CONTINUATION_03R_REPORT.md:104-141, 180-184`.
- **Доказательство:** v3: `seam_ssim=0.9979`, `centroid_dy=0.0002` PASS, но
  `figure_area_ratio=0.690`, `bbox_height_ratio=0.928`, `|centroid_dx|=0.241`,
  `fg_rgb_delta=16.4 %` — 4 fail по собственным порогам; к f72 `bbox x1≈0.997`,
  голова срезана. Видео в модель не передаётся; только PNG кадра 0.
- **Последствие:** продолжение не удерживает кадрирование/композицию; полный рендер
  даст ещё больший дрейф; preview нельзя approve (`preview_cannot_be_approved`).
- **Исправление:** не запускать v4 «ещё одной правкой промпта»; Stage C — True Extend
  (video-context, carry 25 кадров) или multi-image/end-frame guide; до этого полный
  рендер запрещён; добавить drift-метрики/border/projection в продукт.
- **Сложность:** L. **Приёмка:** один preview с `framing_lock`/`continuity` метриками
  (dx/dy ≤ 0.03 или border ≤ 5 %, time_to_edge > duration), человеческая приёмка;
  полный рендер только после PASS.

#### U-01 · P1 · Нет создания проекта/персонажа/промпта — путь начинается вне UI

- **Источник:** `backend/app/api/projects.py:30-32` (только GET);
  `backend/app/api/characters.py:59-139` (4 GET); `ui/src/App.tsx:62-66`
  («Создайте проект в базе…»); `ui/src/pages/ShotsPage.tsx:182` (`createShot(scene.id, {})`);
  `worker/ltx_worker.py:283` (`missing_prompt`).
- **Доказательство:** `POST /api/projects` отсутствует; prompt-маршрутов нет; промпт
  пишется только `series_import.py`, `set_shot_prompts.py`, `legacy_import.py`.
  Новый шот из UI не имеет duration/fps/prompt → worker `missing_prompt`/73 кадра.
- **Последствие:** пользователь не может пройти путь «создать проект → персонаж →
  промпт → рендер» без CLI/прямой БД; UI показывает ошибку `missing_prompt`.
- **Исправление:** API+UI для project/character CRUD, prompt read/create (revision),
  PATCH shot (duration/fps), честные пустые состояния; до этого — плашка с CLI-командой.
- **Сложность:** L. **Приёмка:** проект/персонаж/промпт создаются из UI; новый шот
  рендерится без CLI; `missing_prompt` не возникает на UI-пути.

#### U-06 · P1 · Серийный прогон трактует номера шотов глобально → чужой шот/500

- **Источник:** `ui/src/pages/ShotsPage.tsx:104` (номера через запятую);
  `backend/app/api/series_runs.py:217-219` (`by_sequence = {shot.sequence_no: shot}`);
  `models.py:193` (unique только `(scene_id, sequence_no)`).
- **Доказательство:** в проекте «Spherical Horse in a Vacuum» два scene: seq 1…8 и
  1…7; dict перезаписывает первые семь вторыми; `shot_orders=[1..7]` выберет шоты
  только второй сцены. `[1,1]` → duplicate `shot_id` → `uq_series_items_run_shot` →
  `IntegrityError` не перехвачен → 500.
- **Последствие:** 18-минутный рендер не того шота; 500 вместо 422; в мультисценовом
  проекте серия неоднозначна.
- **Исправление:** выбирать по `(scene_id, sequence_no)` или по shot_id; дедуп;
  обрабатывать IntegrityError → 409/422; UI показывает сцену+номер.
- **Сложность:** M. **Приёмка:** в Horse `[1..7]` рендерит выбранные шоты; `[1,1]` →
  422, не 500; тест.

### 6.3. P2/P3 — сводный реестр

| ID | Sev | Источник | Доказательство / суть | Последствие | Исправление | Слож. | Приёмка |
|---|---|---|---|---|---|---|---|
| S-03 | P2 | `reference_assets.py:144-157`, `series_runs.py:285-353`, `shots.py:428,460` | bodyless POST без CSRF/Origin | сторонний сайт может approve/reject/cancel | auth+Origin/CSRF (после S-02) | S | `Origin: evil` → 403, состояние не меняется |
| S-04 | P2 | `artifacts.py:93,146` | MIME от клиента; `FileResponse` без `Content-Disposition`/`nosniff` (live: заголовков нет) | stored XSS/произвольный контент на origin API | allowlist MIME; attachment+nosniff | S | `text/html` → 415; headers есть |
| S-05 | P2 | `shot_schemas.py:112`; `composer.py:152-168` | `scale: gt=0` без потолка; 4000×4000×50 | OOM/500 на композиции | `scale≤8`, эффективные пиксели ≤ limit | S | `scale=50` → 413/422 |
| S-06 | P2 | `artifacts.py:50-67`; `planner.py:353-357` | тело копится 2×; decode 64M px до thumbnail | пик памяти/DoS | стриминг в temp; проверка размеров до decode | M | RSS ≤1.3× файла; 8192×8000 → 413 |
| S-07 | P2 | `artifacts.py:121-146`, `reference_assets.py:56-157`, `jobs.py:25-42`, `exports.py:116-122` | UUID-эндпоинты не проверяют project | IDOR при появлении auth | project-scope проверки/фильтр jobs | M | чужая сущность → 404/403 |
| S-08 | P2 | `docs/ARCHITECTURE.md:799`; live backup | нет скрипта/расписания; backup 2026-11-08 | потеря Nov 9 работы | `scripts/backup.sh`+`restore_check.sh` | M | restore на чистую БД, counts/sha совпадают |
| S-09 | P2 | `shots.py:428`, `reference_assets.py:144` | approve — обычный POST без субъекта | «approved только человеком» недоказуем | сессия/роль, `approved_by`, аудит | S | worker-токен не может approve |
| A-03 | P2 | `shots.py:1001-1011` | `render` не требует motion-промпт | job без prompt → 3 бесполезные попытки | 409 `missing_prompt` | S | шот без prompt → 409 |
| A-04 | P2 | `shots.py:441-486` | approve/reject без `FOR UPDATE` | гонка: `status`/`approved_attempt_id` расходятся | `with_for_update`/CAS | S | параллельные approve/reject консистентны |
| A-05 | P2 | `main.py:40-84`, `shots.py:445`, `artifacts.py:58` | 4 формы `detail`, нет `code` | UI парсит текст; 500 без кода | единый error envelope + handlers | M | OpenAPI error schema; `code` в 4xx |
| A-06 | P2 | `projects.py:30`, `jobs.py:19-70`, `shots.py` | нет project POST/PATCH, shot PATCH, cancel, SSE | контракт §5.1 неполон | закрыть или зафиксировать в DECISIONS | M | чек-лист §5.1 |
| A-07 | P2 | `worker.py:770-819` | `resume` без lock | дубли `sequence` → 500 | lock/advisory + retry | S | два resume без 5xx |
| A-08 | P2 | `exports.py:116-122`, `production_plans.py:199-207` | audio artifact не сверяется с project | чужой звук в экспорте/плане | проверка project | S | чужой audio → 404 |
| A-09 | P2 | `mouth_animation.py:267-278` | attempt `kind='video'`, completed, без preview | mouth/viseme можно approve как финал | отдельный kind/deny-list | M | approve mouth → 409; export не берёт |
| A-10 | P2 | `exports.py:150-195`, `continuation.py:759-873`, `production_plans.py` | синхронные 600 с/120 с/FFmpeg | таймауты/блокировка/нет прогресса | job kind postprocess/export | M | экспорт ≥30 клипов не блокирует API |
| A-11 | P2 | `worker.py:250-256` | claim 409 при missing artifact до commit | «отравленная» pending job блокирует очередь | fail job с error_code | S | очередь проходит |
| A-12 | P2 | `attempts.py:28-35` vs `exports.py:103-108` | первый vs последний артефакт | UI/экспорт видят разные видео (латентно) | единая функция выбора | S | same artifact в UI/export |
| A-13 | P2 | `production_plans.py` (read) | `extra="forbid"` на чтении | старая/новая схема → 500 на списке | отдельная read-схема | S | чтение старых планов |
| A-14 | P2 | `artifacts.py:50-67`, `assembly.py:226` | полная буферизация 256 МиБ; `read_bytes()` экспорта | OOM при 18 ГиБ | стриминг/probe по файлу | M | пик RSS ограничен |
| M-05 | P2 | `thermal.py` (нет swap) | `sysctl vm.swapusage` отсутствует | рост swap не виден/не влияет | swap-проба+порог | S | swap в telemetry/state |
| M-06 | P2 | `thermal.py:285-286,680` | LPM читается, но не в `_evaluate` | LPM=1 не блокирует | LPM в admission (eco/balanced) | S | LPM=1 → deny |
| M-07 | P2 | `thermal.py:536-548` | balanced пропускает pressure 2 | отклонение от THERMAL_SAFE_SCHEDULER §6.4 | deny при ≥2 или зафиксировать | S | pressure 2 → deny/док |
| M-08 | P2 | `thermal.py:568-631,722-800` | after_job не ставит memory-cooldown; state показывает normal после пика | оператор не видит инцидент | memory_recovery cooldown, max-level в state | S | state содержит peak/level |
| M-09 | P2 | `render_agent.py:222-226`; `api/presets.py` | UI видит state, не peak | 03R peak 16 655 MB невидим | отдавать peak/level/swap | S | панель показывает пик |
| M-10 | P2 | `ltx_worker.py:694-707`; нет `/free` | модель остаётся резидентной | следующий admission ниже | опциональный `/free` после cooldown | M | idle → memory падает |
| M-11 | P3 | `ltx_worker.py:381-388`; `worker.py:511-518` | heartbeat каждые 5 с → ~683 events/job | 18 573 events, шум/размер | heartbeat_every_polls/stage-события | S | events/job ≤ N |
| D-01 | P3 | `artifacts` 197 missing | 197 `project_audio`, 18.9 MB, файлов нет; все не referenced | битые ссылки в истории | не удалять; пометить/отчёт; restore только с разрешения | S | health-отчёт считает missing |
| D-02 | P3 | `workers` 3 active | `probe` 2.5 дня, `nlr-runner` 20 ч, `ltx-1` 1.4 ч | ложный «online» | TTL/heartbeat status | S | stale → offline |
| D-03 | P3 | `series_runs` | paused с 2026-10-28, item failed | старый прогон в UI | завершить/архивировать | S | нет paused > 7 дней |
| U-02 | P2 | `ShotDetailPage.tsx:199-210`; `client.ts` | промпт/версия не видны | нельзя проверить provenance | read-only prompt-панель | S | prompt+version видны |
| U-03 | P2 | `ShotsPage.tsx:182`; `worker.py:211-218` | `createShot({})` → 73 кадра | скрытые 3.04 с | поля duration/fps + PATCH | M | рендер заданной длины |
| U-04 | P2 | `useHashRoute.ts:5-17`; `series.py:47,77` | нет scenario/episodes/preflight UI | готовность серии невидима | экран подготовки/импорта | L | preflight в UI |
| U-05 | P2 | `client.ts:695-698`; `jobs.py:22` | `/api/jobs` не используется | «что висит» не видно | очередь/job history | M | pending/running/lease_expired видны |
| U-07 | P2 | `JobProgress.tsx:44-68`; `ShotDetailPage.tsx:299-301` | нет key/abort; старый ответ перетирает новый | чужой статус/`onSettled` | AbortController + key | S | смена job не даёт гонки |
| U-08 | P2 | `useAsync.ts:19-39` | нет abort/timeout; loading на reload | мигание/висящие запросы | abort/timeout | M | нет устаревших setState |
| U-09 | P2 | `ContinuationPanel.tsx:130-140` | continuity без attempt_id | метрики не того источника | передавать attempt_id | S | метрики выбранного |
| U-10 | P2 | `client.ts:271-281`; `LibraryPages.tsx:288-301` | частичный успех мультизагрузки скрыт | часть файлов потеряна | отчёт/rollback | S | список ошибок по файлам |
| U-11 | P2 | `JobProgress.tsx:8-16,63-75` | `lease_expired` в ACTIVE, polling вечно | вечный прогресс | терминальный статус+объяснение | S | polling останавливается |
| U-12 | P2 | `JobProgress.tsx:125-136`; `client.ts:67` | lease/run_after/error_code не показаны | непонятно, что делать | человекочитаемые причины | S | есть «что делать» |
| U-13 | P2 | `SeriesRunPage.tsx:31-37` | polling только running/stopping | серверный paused не виден | polling paused/failed | S | пауза появляется |
| U-14 | P2 | `client.ts:146-157` | `DETAIL_MESSAGES` неполон | английский/JSON в UI | маппинг всех кодов | M | нет сырых кодов |
| U-15 | P2 | `SeriesRunPage.tsx:129-136`; `series_runs.py:344` | cancel на failed → 409 | мёртвая кнопка | скрыть/разрешить | S | нет 409 |
| U-16 | P2 | `ShotDetailPage.tsx:482-493`; `shots.py:443-446` | preview approve скрыт, но не объяснён | пользователь не понимает | текст «нужен полный рендер» | S | объяснение есть |
| U-17 | P2 | `ReferenceCard.tsx:46-53` | `approved_at` не показан | необратимость S15 не видна | дата/автор | S | approved_at в UI |
| U-18 | P2 | `attemptMeta.ts:4-20`; `shot_schemas.py:273-299` | preset/thermal/peak не отдаются | нельзя понять, чем получен дубль | добавить ключи/поля | M | peak/preset/thermal видны |
| U-19 | P2 | `ShotDetailPage.tsx:494-501` | reject без confirm | случайное снятие approved | confirm-диалог | S | подтверждение |
| U-20 | P2 | `ShotDetailPage.tsx:251-286`; `presets.py` | нет render settings/ETA | нельзя выбрать 576/1024/оценить время | панель пресетов | M | выбор+ETA |
| U-21 | P2 | `ExportPage.tsx:105-119`; `exports.py:37` | нет trim/перестановки/прогресса; лимит 30 | монтаж ограничен | trim/order/progress | M | trim и порядок в UI |
| U-22 | P2 | `ExportPage.tsx:191-211`; `client.ts:728-734` | песня проекта не переиспользуется | два пути аудио | выбор трека проекта | S | песня в экспорте |
| U-23 | P2 | `ContinuationPanel.tsx:169`; `client.ts:411-432` | upload без origin | cross-shot origin не задать | передавать origin | S | origin в metadata |
| U-24 | P2 | `MouthAnimationPanel.tsx:480-485,438-445` | Rhubarb timing вручную; `use_rhubarb` не отправляется | viseme недоступен без внешних | статус/чекбокс | M | Rhubarb из UI |
| U-25 | P2 | `SeriesRunPage.tsx:145-163` | job из серии не открывается | нет прогресса/истории | ссылка на JobProgress | S | job открывается |
| U-26 | P3 | `labels.ts:1-21`; `attemptMeta.ts:29-35` | сырые enum/коды | непонятный UI | локализация | S | все статусы переведены |
| U-27 | P3 | `ReferenceLightbox.tsx:54-62`; `styles.css:693-696` | нет focus-trap, outline снят | a11y | focus-trap/outline | M | keyboard/contrast |
| U-28 | P2 | `main.tsx:12-16` | нет ErrorBoundary | белый экран | ErrorBoundary | S | ошибка не роняет UI |
| U-29 | P2 | `ui/package.json:9` | нет Playwright/E2E | путь не проверяется | E2E без GPU | L | smoke create→export |
| V-02 | P2 | `distilled.py:401-422` | `cfg_scale` в `_unused_kwargs` | CFG A/B бессмыслен; provenance врёт | убрать/пометить no-op | S | UI не показывает CFG как эффект |
| V-03 | P2 | `models.py:244`; `generate.py:60-78` | `negative_prompt` не читается | нет negative | не обещать; NAG отдельно | M | документировано |
| V-04 | P2 | `ltx_adapter.py:86-90` | `model_hash` = repo id | нельзя доказать веса | sha256 весов/commit | M | hash весов в attempt |
| V-05 | P2 | `api/continuation.py:114-136` | только SSIM/дифф/яркость | drift не виден | centroid/bbox/area/border | M | drift в API/UI |
| V-06 | P2 | `03R_REPORT:104-117` | bbox 0.928 и RGB 16.4 % без FAIL | отчёт занижает fail | пересчитать/пометить | S | таблица 4 fail |
| V-07 | P2 | `worker.py:262-281`; `03R:73` | аудио источника не передаётся | нет A/V continuity | carry audio или явно no | M | A/V delta в отчёте |
| V-08 | P2 | `shots.py:582-584`; DB v3 | v3 continuation без target/origin | провенанс неполон | derive при queue; backfill response | S | target/origin в job |
| V-09 | P3 | `image.py:43-59` | H.264 round-trip CRF | «сглаженный мех» | CRF/PNG path | S | SSIM источника |
| V-10 | P3 | `continuation.py:61-70` | `extend_compatible` — эвристика | ложная готовность | назвать precondition | S | UI не обещает extend |
| V-11 | P3 | `models.py:208-210` | `continuity_from_shot_id` не используется | нет цепочки | использовать/удалить | S | поле заполнено/удалено |
| P-01 | P2 | `assembly.py:18-22` | 24 fps hardcode | 30 fps проект не собирается | target fps из проекта | M | 30 fps export |
| P-02 | P2 | `WP_NINE_LIVES_REBOOT_REPORT.md:80-100` | master вне `artifacts` | провенанс/бэкап | импорт master как artifact | S | artifact export |
| P-03 | P2 | `docs/REPORTS/*` | identity только глазами | нет метрики | face/CLIP сигнал (советующий) | L | сигнал в review |
| P-04 | P2 | `docs/DECISIONS.md` §4.7 | сцен-кадры вне системы | ручной труд | T2I/keyframe service | L | кадр из системы |
| P-05 | P2 | `shots.py:453,481`; `series_import.py:477` | keyframe_ready/queued/generating/review не ставятся | статус врёт | state machine | M | статус соответствует |
| T-01 | P3 | `README.md:406-408`; `AGENTS.md` tail; `ROADMAP:963` | 14/1, 298/104, 2026-11-04 | документация врёт | обновить/архивировать | M | тесты/статус совпадают |
| T-02 | P3 | `backend/pyproject.toml`; `ui/package.json` | нет lint/coverage/CI | регрессии | ruff/mypy/eslint/coverage | M | CI зелёный |
| T-03 | P3 | `ui/package.json` | нет Playwright | UI не E2E | добавить | L | smoke |
| T-04 | P3 | `tests/test_thermal_gate.py` | mock, нет live pressure | P0 не пойман | live/record-replay | M | тест 03R-сценария |
| T-05 | P3 | `/tmp/wp03r_metrics.py` | метрики вне repo | невоспроизводимо | перенести в scripts | S | `python -m app.metrics` |
| T-06 | P3 | `alembic check` warning | цикл FK | будущая ошибка Alembic | `use_alter`/порядок | S | warning исчез |
| T-07 | P2 | git state | +17 commits, 20 untracked, 2 modified | потеря работы | controlled commit/merge | S | main содержит работу |
| T-08 | P2 | live OpenAPI | нет `/api/version` | stale backend невидим | git SHA+dirty+started_at | S | UI/health показывает версию |

---

## 7. Security findings

### 7.1. Проверено и в порядке

- Секреты: `.env` не в git (0 коммитов), `git grep` по 15 шаблонам (`sk-`, `ghp_`,
  `AKIA`, PEM, JWT, `AIza`, `hf_`, `glpat_` и др.) — 0 совпадений; `.env.example` без
  значений. Токены не печатаются в worker-логах/events.
- Path traversal: `storage.py:28-46,81-86` отклоняет `..`, абсолютные пути, `\`, NUL;
  `resolve()` проверяет root после `.resolve()`.
- SQL: все запросы параметризованы; raw SQL — bind-переменные; нет `shell=True`,
  `os.system`, `eval`.
- FFmpeg/ffprobe: списки аргументов, `-nostdin`, таймауты; `osascript` экранирует
  `\`, `"`, `\n`; `filename_prefix` санитизируется.
- Сеть: backend/Vite/ComfyUI слушают `127.0.0.1`; Ollama — `127.0.0.1`.
- Загрузки: лимиты, sha256 пересчитывается, PNG/JPEG/MP4 проверяются структурно;
  блобы immutable, `0600`; дубли идемпотентны.

### 7.2. Ключевые риски

1. **S-01 (P1): worker API fail-open** — живой тест: `change-me` → 404, bogus → 401.
   Публичный дефолт в `config.py:52` и `backend/.env.example:5`.
2. **S-02 (P1): публичный API без auth + нет Host/Origin** — живой `GET /api/projects`
   → 200; `Host: evil.example` → 200. CSRF на bodyless POST; DNS rebinding.
3. **S-04 (P2): MIME от клиента + inline-отдача** — live headers artifact content:
   `content-type: video/mp4`, без `Content-Disposition` и `X-Content-Type-Options`.
4. **S-05/S-06 (P2): память** — неограниченный `scale` и 2× буферизация загрузок;
   на 18 ГиБ это конкурирует с рендером.
5. **S-07 (P2): project-scope** — UUID-эндпоинты не проверяют проект; `GET /api/jobs`
   отдаёт job всех проектов.
6. **S-08 (P2): backup** — разовый, не автоматизирован, последний 2026-11-08; DB↔blob
   не атомарны (файл пишется до commit).
7. **S-09 (P2): approved без субъекта** — любой POST может утвердить; нет `approved_by`.
8. **P3:** non-ASCII токен → 500 (live подтверждено); токен в argv; `.env` 0644;
   `external_id` без валидации; `cleanup.py:178` f-string имени таблицы; телеметрия
   без auth; нет rate-limit/ротации; `TimeoutExpired` в mouth/viseme → 500.

### 7.3. Live-проверки (безопасные, без записи)

| Проверка | Команда (сокращённо) | Результат |
|---|---|---|
| Публичный API без auth | `curl -s -o /dev/null -w '%{http_code}' http://127.0.0.1:8000/api/projects` | **200**, 6 проектов |
| Host spoof | `curl -H 'Host: evil.example' …/api/projects` | **200** (нет TrustedHost) |
| Worker token = default | `POST …/api/worker/jobs/000…/heartbeat` + `X-Worker-Token: change-me` | **404** `job not found` (auth пройдена) |
| Worker token = bogus | тот же запрос + `X-Worker-Token: definitely-not-the-token` | **401** `invalid worker token` |
| Non-ASCII token | тот же запрос + `X-Worker-Token: ü` | **500** `Internal Server Error` (compare_digest) |
| Artifact headers | `curl -D - -o /dev/null …/api/artifacts/009f…/content` | 200, `content-type: video/mp4`, **нет** `Content-Disposition`/`nosniff` |

Запросы с non-existent UUID job не пишут в БД (`_lock_job` → 404 до commit); production
не изменялась. Для S-01 это прямое доказательство fail-open; для S-02 — Host/Origin.

### 7.4. Что не проверялось

- Реальные exploit-сценарии (CSRF/XSS/scale) не выполнялись — только код и
  безопасные GET/HEAD. `Host`/non-ASCII проверены live.
- `launchctl`/автозапуск — sandbox permission denied.
- `.env` не читался; наличие `MARY_WORKER_TOKEN` у процесса проверено косвенно
  (принятие `change-me`).

---

## 8. GPU / Thermal / Memory findings

### 8.1. Что реально применяется

| Фаза | Ограничения |
|---|---|
| **До claim** | thermal serious/critical — block; гистерезис 2×nominal+600 с; Eco: AC/батарея≥50 %, normal pressure, ≥4 ГиБ; balanced: ≥2 ГиБ, pressure≠critical; cooldown 480/1200 с, batch 3; unknown — 900 с/batch≤2; DB-guard один `render_video`; ComfyUI `/queue` **не** проверяется |
| **Во время рендера** | heartbeat каждые 5 с (lease 300 с); `gate.sample()` каждые ~5 с только пишет min/peak/max pressure; `gate.touch()` каждые ~60 с обновляет state; thermal probe ~60 с; **никаких действий**; swap не читается; cancel нет |
| **После job** | thermal/power/memory snapshot; cooldown 480/1200 (fair×2, unknown 900); `caffeinate` stop; ComfyUI `/free`/unload нет; state пишется `allowed=true`, если thermal не serious/critical |

### 8.2. Измеренные факты

| Метрика | Значение | Источник |
|---|---|---|
| RAM | 18 432 MB (18 GiB) | `WP_RENDER_PERFORMANCE_01_REPORT.md:9` |
| Полные рендеры | 10/10 pressure 4 | там же: 28-31 |
| Peak memory | 17 019–17 750 MB | там же: 191-197 |
| Свободно в пике | 682–1 413 MB | там же |
| Preview peak | 16 289–16 658 MB | там же: 413-416 |
| 03R v3 | peak 16 655, min 1 777, pressure 4, swap 9,7 GiB | `03R:83-94` |
| Медиана полного рендера | 2 303 с (38 мин) | `WP_RENDER_PERFORMANCE_01_REPORT.md:228` |
| Stage 2 | 72,9 % времени; первый forward 906–996 с | там же: 23-25 |
| Резидентные веса | ≈27,3 GB (DiT 11,32 + connector 6,34 + Gemma 7,5) | там же: 319 |
| `low_ram` | false | workflow node 2 |
| CFG | distilled: no-op | `distilled.py:401-422` |

### 8.3. Почему 18 GiB — структурный дефицит

Резидентность весов ≈27,3 GB > 18,4 GB; активации stage 2 (23 808 токенов) добавляют
ещё ≈1,1 GB на голову/слой. Модель вынужденно живёт в swap; pressure 4 — норма, а не
аномалия. `low_ram=true` (стриминг блоков) может снизить пик, но замедлит; эффект не
измерен. Единственные рычаги: разрешение/кадры (safe 576×1024/193, preview 73),
`low_ram`, отказ от параллельных тяжёлых задач и больше RAM. Поэтому политика должна
защищать от **второго рендера** и **истощённого swap**, а не от pressure 4.

### 8.4. Предлагаемая безопасная политика mid-render

**Порог admission (до claim):**

- production (193/241 кадров): `available ≥ 8,0 ГиБ`, `swap_free ≥ 1,5 ГиБ`,
  pressure normal (eco) / ≠ critical (balanced), AC (eco), `/queue` пуст.
- preview (73): `available ≥ 6,5 ГиБ`, `swap_free ≥ 1,5 ГиБ`.
- если `available` меньше — не claim; ждать/закрыть приложения/перезагрузиться;
  не «продавливать» рендер.

**Mid-render (sample каждые 5 с):**

| Уровень | Условие (2–3 подряд) | Действие |
|---|---|---|
| L1 watch | pressure 2 / available < 4 ГиБ / swap_free < 25 % | JSONL + state; не трогать рендер |
| L2 high | available < 2,5 ГиБ / swap growth > 4 ГиБ / pressure 4 + swap_free < 20 % | пауза **своей** серии; `allowed=false`; следующий claim запрещён; текущий рендер досчитывается |
| L3 critical | available < 0,7 ГиБ / swap_free < 10 % / swap growth > 8 ГиБ | уведомление; блок всех новых job на 30 мин; `memory_critical`; abort только по `--memory-abort-on-critical` (default off), с `fail` и без артефакта; **никогда** SIGKILL/SIGSTOP |

После job: `memory_recovery` cooldown 1800 с; требовать 2 подряд L0/L1; писать
`swap_start/peak/end`, `min_available`, `max_pressure`, `memory_events ≤ 20` в
`parameters.thermal`; state — `memory.level_max/watch`. Не вызывать `/free` во время
рендера; опционально после cooldown, с замером.

**Консистентность:** write-ahead (сначала JSONL/state, потом действие); не прерывать
prompt «в полёте»; своя пауза только со своим флагом; при abort — `attempt.failed`,
`_forget_prompt`, job `failed` с кодом; после expire — закрыть attempt.

---

## 9. DB / Storage findings

### 9.1. Read-only проверки (факты)

| Проверка | Результат |
|---|---|
| PostgreSQL | 16.14, `mary_studio`, 16 MB, head `0011_mouth_calibrations` |
| Таблицы | 25 |
| FK | 54, **0 нарушений** (включая composite project-isolation) |
| Approved refs | 44; файлы 44/44, sha256 mismatch 0, missing 0 |
| Approved attempts | 22; все completed, артефакты есть, preview среди них 0 |
| Jobs | 94: 89 completed, 3 failed, 2 cancelled; 0 active/lease_expired |
| Attempts | 167: 89 video completed, 8 video failed, 70 keyframe completed; 0 running |
| Artifacts | 363; 197 missing (`project_audio`, 18 924 412 B), sha mismatch 0, size mismatch 0 |
| Blobs | 165 файлов, 301 284 916 B (288 MiB); tmp 0 |
| Unreferenced blob | 1 (`201bc4b0…wav`, 1 136 138 B) — **не orphan**: `reference_assets.metadata.work_storage_key`; защищён `cleanup.py:56-60` |
| Approved refs missing | 0 |
| Duplicate sha | 10 групп artifacts — легитимная content-addressed дедупликация |
| Events | 18 573; duplicate `(job,sequence)` 0; gaps 0 |
| Stale workers | 3 `status='active'`: `probe` 2,5 дня, `nlr-runner` 20 ч, `ltx-1` 1,4 ч |
| Paused run | 1 (`13c86ba0…`, 2026-10-28, item failed) |
| Export artifacts | 2: NLB 12 763 131 B / 24.126 с; Horse 58 123 331 B / 40.336 с |
| Preview attempts | 5; approved 0 |
| Mouth attempts | 4 `talking_preview` artifacts, attempts `kind=video`, completed, approved 0 |
| Continuation | 2 sources, 2 frames, 3 video attempts with `continuation` |
| Среди 198 `project_audio` привязан к проекту | только `67af1e71…` (файл существует); остальные 197 (missing) не referenced проектом/сценой/планом |

### 9.2. Выводы

1. **Структурно БД здорова.** 54 FK, 0 нарушений; approved-ссылки целы; completed
   attempts имеют артефакты; дублей sequence нет.
2. **197 missing audio — исторический дефект, не влияющий на текущий функционал.**
   Все 197 — `source='upload'`, `kind='project_audio'`, не привязаны к
   `projects/scenes/production_plans`; 1 существующий трек NLB используется. Не
   удалять/не восстанавливать без разрешения.
3. **`work_storage_key` WAV** — не orphan; `cleanup.py` защищает. Предыдущий аудит
   ошибочно считал его orphan; это важно для будущего cleanup.
4. **Stale workers/пауза** — косметика/операционный долг, не блокер.
5. **Backup:** `~/.mary-studio/backups/wp-render-safety-01/20261108T121448/` (DB dump
   778 594 B + 30 файлов, 40 MB), restore проверен 2026-11-08 в
   `mary_studio_restore_check_…` (25 таблиц, 17 055 строк). **После 2026-11-08 backup
   не снимался**; v1/v2/v3 и новые референсы в него не входят. Автоматизации нет.
6. **Транзакционность DB↔FS:** `BlobStore.put_bytes` пишет файл до commit; при сбое
   возможен orphan-блоб; обратный случай (строка без файла) уже есть (197). Нужен
   периодический отчёт, не удаление.

---

## 10. UI/UX findings

### 10.1. Что проверено

- Headless Chrome (GET-only): `#/shots`, `#/shots/{id}` (v3), `#/attempts` — страницы
  рендерятся, навигация/проект/секции есть; скриншот `#/shots/{id}` — 1440×2400,
  читаемый; seed/preview/continuation/seam/JobProgress отображаются.
- `npm test` — 10 passed; `npm run build` — 384.72 kB JS / 15.08 kB CSS.
- Playwright **не установлен**; E2E нет. `#/shot/{id}` — неверный маршрут (правильный
  `#/shots/{id}`), неизвестный hash молча уходит на `#/characters`.

### 10.2. Ключевые проблемы

1. **Путь неполный (U-01/U-02):** нет создания проекта/персонажа/промпта; новый шот
   из UI рендерится в `missing_prompt`; промпт/версия не видны.
2. **Мультисценовый прогон (U-06):** номера шотов глобальны → чужой шот/500.
3. **Зависшие job (U-11/U-12):** `lease_expired` в ACTIVE, polling вечно; cancel нет;
   «Рендер уже запущен» без выхода.
4. **Render settings/ETA (U-20):** пресеты `/api/presets` (≈1062 с/шот) не в UI.
5. **Монтаж/экспорт (U-21/U-22):** нет trim/перестановки/прогресса; песня проекта не
   переиспользуется; 30 fps не поддержан.
6. **Provenance (U-18):** preset/thermal/peak/recovered не отдаются; нельзя понять,
   чем и на чём получен дубль; `approved_at` не виден.
7. **Ошибки (U-14):** английские строки/JSON (`invalid_state`, `unknown_shot_orders`,
   `start keyframe is not approved`); `preview_cannot_be_approved` не смаплен.
8. **Подтверждения (U-19):** reject/замена approved без confirm.
9. **Гонки (U-07/U-08):** JobProgress без key/abort; useAsync без abort/timeout.
10. **A11y/robustness (U-27/U-28):** нет focus-trap, outline снят, нет ErrorBoundary.
11. **Плотность:** карточка шота содержит 10+ панелей (стартовый кадр, continuation,
    рендер, референсы, пикер, mouth, scene plan, композиции, попытки); для нового
    пользователя это перегруз. P3 UX.

---

## 11. Video pipeline findings

### 11.1. Матрица режимов (не смешивать)

| Режим | Статус | Что видит модель |
|---|---|---|
| **T2V** | Нода допускает `image=None`, но продукт требует keyframe → **отсутствует** | prompt, size, seed |
| **I2V** | **Реализовано** (production) | prompt + один кадр `frame 0` replace, strength 1.0 |
| **Cut Continuation** | **MVP реализован**; видео-контекст не передаётся | то же, что I2V + metadata/SSIM |
| **True Extend** | **Отсутствует**; библиотека 0.18.0 умеет `extend_from_video` (25 carry) | prompt + видео-латент + аудио-токены |
| **Video Reference** | **Отсутствует**; пайплайн умеет `images[]`, нода — один `image` | prompt + N кадров с `frame_idx` |

### 11.2. Conditioning и ограничения

- Workflow: 3 ноды `LoadImage → LTX2MLXModelLoader → LTX2MLXGenerate`; `low_ram=false`;
  нет negative prompt, camera control, end-frame, mask, latent, audio input.
- `cfg_scale=3.0` для distilled — **no-op** (`**_unused_kwargs`); provenance показывает
  CFG, но он не влияет.
- `negative_prompt` в `prompt_revisions` есть, но не читается.
- `model_hash` = `dgrauet/ltx-2.3-mlx-q4` (repo id), не sha256 весов.
- Стартовый кадр проходит H.264 round-trip (CRF из checkpoint, default 33) +
  resize/center crop перед conditioning — дополнительная потеря деталей.
- Аудио источника не передаётся; LTX генерирует новое аудио; A/V continuity нет.

### 11.3. v1 / v2 / v3 и дрейф

| Критерий | v1 | v2 | v3 | Порог |
|---|---:|---:|---:|---|
| `seam_ssim` (истинный 0) | 0.9980 | 0.9979 | **0.9979** | ≥0.95 |
| `figure_area_ratio` | 0.405 | 0.890 | **0.690** | ≥0.85 |
| `bbox_height_ratio` | 0.775 | 1.000 | **0.928** | ≥0.95 |
| `bbox_width_ratio` | 0.678 | 0.943 | 0.947 | — |
| `head_width_ratio` | 0.799 | 1.748 | 1.499 | ≥0.85 (односторонний) |
| `centroid_dx` | +0.1065 | +0.2007 | **+0.2410** | ≤0.03 |
| `centroid_dy` | −0.0394 | −0.0401 | **−0.0002** | ≤0.03 |
| `fg_rgb_delta` | 24.7 % | 4.7 % | **16.4 %** | ≤10 % |
| luma фона | 20.83→8.32 | 20.77→31.45 | 20.75→22.07 | — |
| Визуально | dolly-out до полного тела | pan вправо, край | pan+zoom, голова срезана | — |

**Важно:** по собственным порогам v3 проваливает **4** критерия (area, bbox_height,
dx, RGB), а в `03R` помечены только 2. Это дефект отчётности (V-06), усиливающий
NO-GO, а не ослабляющий.

**Независимая проверка (CPU, без GPU):** я извлёк 73 кадра v3, повторил Otsu-метрику
на 288×512: `area_ratio=0.705`, `bbox_h=0.941`, `bbox_w=1.053`, `dx=+0.2306`,
`dy=+0.0048`, монотонный рост в 61/72 кадрах, max `|dx|=0.2306`; фиксированный кроп
слева 23,1 % даёт 438×990 (потеря 24 % ширины). Head-width прокси при срезанном крае
некорректен, поэтому для масштаба опираюсь на официальные 1,499. Выводы совпадают:
дрейф монотонный, правый запас 0,0035 кадра, нужен сдвиг 0,20–0,24.

Контактный лист: [wp_video_continuation_03r_contact_sheet.jpg](assets/wp_video_continuation_03r_contact_sheet.jpg).

### 11.4. Варианты без новых GPU-рендеров

| Вариант | Исправит v2/v3? | GPU | Сложность | Ограничения | Память | Критерий проверки |
|---|---|---|---|---|---|---|
| (a) post-processing stabilization | частично/косметически | нет | S–M | убирает jitter, не monotonic pan; 1,7–1,9× upscale; правый край потерян | <0,5 ГБ | residual dx ≤0,03 недостижим; border ≤5 %; SSIM статики ≥35 дБ |
| (b) crop/translation | v1 — да; v2/v3 — нет | нет | S | правый запас 0,0035 при нужных 0,20–0,24 | <0,2 ГБ | required_shift ≤ available_margin; иначе reject |
| (c) альтернативный conditioning | только future render | да | M–L | правка node; guide/end-frame — мягкое условие; +0,5–1 ГБ | +0,5–1 ГБ | dry-run payload; будущий preview |
| (d) другой workflow camera control | только новый стек | да | L | новых весов нет; лицензии/память неизвестны; ≥16,8 ГБ | неизвестно | A/B после интеграции |
| (e) True Extend (video-context) | только future render | да | L | alpha; нода/workflow/worker; 25 carry; ≥16,8 ГБ | ≥16,8 ГБ | preview drift/A-V/memory; human |

**Рекомендация:** (a)/(b) — только stopgap/диагностика, не приёмка; (e) — единственный
механизм с реальным video-context; (c) — более дешёвый code-only fallback; (d) — при
смене железа/провайдера. **Не запускать v4 «ещё одной правкой промпта».**

### 11.5. Пороговые профили

- `framing_lock` (static camera): `|dx|,|dy| ≤ 0.03` на полной длительности, area
  0.85–1.15, border ≤5 %, time_to_edge > duration.
- `framing_continuity`: плавный дрейф (нет скачков >0.02/кадр), border ≤5 %,
  time_to_edge > duration, area 0.80–1.25, seam ≥0.95; порог калибровать по источнику
  (`max(0.03, 1.5×source_drift_p95)`).
- Двусторонние band'ы для area/bbox/head; `head_width` >1.25 — fail (сейчас
  односторонний, поэтому 1.748/1.499 не считаются провалом).
- Сохранять JSON-метрики в artifact metadata; сейчас они живут только в /tmp.

---

## 12. Test results

| Набор | Команда | Результат | Комментарий |
|---|---|---|---|
| Backend | `cd backend && .venv/bin/python -m pytest -q` | **360 passed, 2 warnings, 36.81 s** | тестовая БД `mary_studio_test`, fail-closed guard; production snapshot не изменился |
| Root | `.venv/bin/python -m pytest tests -q` | **104 passed, 0.48 s** | worker/thermal/adapter/mouth/viseme |
| UI unit | `cd ui && npm test` | **10 passed** | только `projectSelection.test.ts` |
| UI build | `cd ui && npm run build` | **успешно**, 384.72 kB JS / 15.08 kB CSS | `tsc --noEmit` + Vite 7.3.7 |
| Migrations | `cd backend && .venv/bin/alembic current/check` | head `0011_mouth_calibrations`; **no new operations** | warning: unresolvable FK cycles (P3) |
| Static analysis | — | **не настроен** | нет ruff/mypy/eslint/coverage |
| E2E/Playwright | — | **отсутствует** | Playwright не установлен; Chrome-headless smoke выполнен вручную |
| Live API | OpenAPI diff | **87 paths, components identical** | live включает `seed` из `b4f462e`; нет `/api/version` |
| GPU/thermal live | — | **не запускался** | запрещено; mock-тесты + 03R/03 acceptance |

**Известные пробелы:** нет теста 03R-сценария (peak 16 655/min 1 777/pressure 4/swap
9,7 GiB); нет теста двух параллельных claim/approve/approve; нет теста poison job;
нет теста cross-project audio; нет E2E; нет coverage. Flaky-тестов в прогонах не
обнаружено (360/104/10 стабильны; backend прогнан дважды по отчёту 03 и один раз в
аудите).

**Важно:** зелёные unit-тесты не доказывают качество видео — дефект шва/дрейфа
тестами не ловится; это подтверждено историей v2/v3.

---

## 13. Technical debt

| ID | Долг | Источник | Приоритет |
|---|---|---|---|
| T-01 | Документация устарела: README «14 passed, 1 failed», AGENTS §8 298/104, ROADMAP §6 2026-11-04, OPEN_QUESTIONS без continuation | `README.md:406-408`, `AGENTS.md` tail, `ROADMAP:963` | P3 |
| T-02 | Нет lint/format/coverage/CI | `backend/pyproject.toml`, `ui/package.json` | P3 |
| T-03 | Нет Playwright/E2E; `ui/tests` — 1 файл | `ui/package.json:9` | P2 |
| T-04 | GPU/thermal только mock; нет live pressure-теста | `tests/test_thermal_gate.py` | P3 |
| T-05 | Drift-метрики в /tmp, не в repo | `/tmp/wp03r_metrics.py` | P3 |
| T-06 | Alembic warning о циклах FK | `alembic check` | P3 |
| T-07 | 17 коммитов ahead main, 20 untracked, 2 modified | git state | P2 |
| T-08 | Нет `/api/version` (git SHA/dirty/started_at) | live OpenAPI | P2 |
| T-09 | Два движка рта + lip sync + viseme + Rhubarb | `DECISIONS §4.18-4.22` | P3 |
| T-10 | Legacy `pipeline/stages`, `main.py`, SDXL workflows не используются | `pipeline/`, `comfyui-workflows/` | P3 |
| T-11 | `worker_lease_seconds` в Settings не читается; `MARY_DISABLE_NOTIFY` вне Settings | `config.py:53`, `notify.py:24` | P3 |
| T-12 | `model_hash` не hash весов; `cfg_scale` no-op | `ltx_adapter.py:86`, `distilled.py` | P2 |
| T-13 | `attachments`/`/tmp` исходники Reboot; master вне artifacts | `WP_NINE_LIVES_REBOOT_REPORT.md` | P2 |
| T-14 | `continuity_from_shot_id` не используется | `models.py:208` | P3 |
| T-15 | `cleanup` allowlist содержит активного `ltx-1` | `cleanup.py:49-54` | P3 |

---

## 14. Risk register

| Риск | Вероятность | Влияние | Уровень | Митигация |
|---|---|---|---|---|
| Второй рендер при живом старом prompt → зависание/OOM | Средняя | Критическое | **P0** | M-02: ComfyUI `/queue`, singleton, lease semantics |
| Машина уходит в swap/jetsam во время 30–40-мин рендера | Высокая (10/10 pressure 4) | Критическое | **P0** | M-01: admission ≥8 ГиБ, swap, mid-render policy |
| Worker API с `change-me` → подмена job/артефактов | Высокая (live) | Высокое | **P1** | S-01: fail-closed токен |
| Нет auth/Host/Origin → локальный API управляем из браузера | Средняя | Высокое | **P1** | S-02: auth+TrustedHost+Origin |
| `lease_expired` → шот заблокирован, attempt running | Средняя | Высокое | **P1** | A-01: cancel/retry/reaper |
| Серия без prompt snapshot → невоспроизводимый рендер | Высокая (путь) | Высокое | **P1** | A-02: общий payload builder |
| Cut Continuation не удерживает кадр → полный рендер бесполезен | Высокая (v3) | Высокое | **P1** | V-01: True Extend/guide, drift-метрики |
| Нет project/character/prompt CRUD → путь вне UI | Высокая | Высокое | **P1** | U-01: API+UI |
| Мультисценовая серия рендерит не тот шот | Средняя (Horse) | Высокое | **P1** | U-06: scene+sequence |
| 30 fps проект не собирается штатно | Высокая (Reboot) | Среднее | **P2** | P-01: target fps |
| Backup устарел/не автоматизирован | Высокая | Высокое | **P2** | S-08: scripts+schedule |
| 197 missing artifacts вводят в заблуждение | Средняя | Среднее | **P3** | D-01: health-отчёт, не удалять |
| Незакоммиченная работа потеряна | Средняя | Высокое | **P2** | T-07: controlled commit/merge |
| Stale backend обслуживает старый API | Средняя (был инцидент) | Высокое | **P2** | T-08: `/api/version` + restart discipline |
| Approved ставит не человек | Средняя | Высокое | **P2** | S-09: субъект/аудит |
| Mouth preview утверждён как финал | Низкая | Высокое | **P2** | A-09: kind/deny |
| Утечка секретов | Низкая (проверено) | Критическое | **P3** | S-11: env/права/argv |

---

## 15. Приоритетный план исправлений (максимум 3 этапа)

### Stage A — «Стоп-кран»: безопасность памяти, auth, cancel, provenance (P0/P1)

**Цель:** сделать возможным контролируемый preview без риска зависания/подмены.

1. **M-01/M-02/M-04:** swap-проба, admission ≥8/6,5 ГиБ + `swap_free ≥1,5 ГиБ`,
   mid-render L1/L2/L3, ComfyUI `/queue` перед claim, singleton воркера,
   cancel/retry job, закрытие attempt при expire, фоновый reaper.
2. **S-01/S-02:** fail-closed worker token; auth публичного API + `TrustedHost` +
   `Origin`/CSRF; разделение «человек/воркер».
3. **A-01/A-02/M-03:** общий payload builder для render/series; prompt snapshot/seed;
   исправить deadlock серии; 409 `missing_prompt`.
4. **V-01:** заморозить полный continuation-рендер; добавить drift-метрики/border/
   projection в продукт; v4 не запускать.
5. **T-07/T-08:** закоммитить/смержить 17 коммитов + 20 untracked после ревью;
   добавить `/api/version`.

**Критерии выхода:** live-тест с telemetry 03R блокирует следующий claim; `/queue`
непуст → нет нового prompt; cancel running → attempt failed; series job имеет
prompt_revision_id; без токена worker API 503/401; Host evil → 400; все тесты зелёные;
backup снят после изменений.

### Stage B — «Продукт»: lifecycle, UX, данные (P1/P2)

1. Project/character CRUD + prompt read/create + PATCH shot (duration/fps); UI-формы.
2. Scene+sequence выбор в серии; 422 на дубли; queue/job history; cancel/retry UI;
   league_expired объяснение.
3. Render settings/ETA (presets), provenance (preset/thermal/peak/recovered),
   approved_at, confirm-диалоги, error mapping, ErrorBoundary.
4. Export: trim/order/progress, 30 fps, песня проекта, master как artifact.
5. Project-scope проверки (audio/exports/jobs), MIME/attachment/nosniff, scale cap,
   streaming uploads, mouth attempt kind, approve locks.
6. Backup scripts + restore test; docs update; Playwright smoke (без GPU).

**Критерии выхода:** create project → scene → shot → prompt → preview → approve →
export из UI без CLI; 30 fps мастер; E2E smoke; restore-check; 0 P1 security.

### Stage C — «Качество видео»: structural continuation (P2, после A/B)

1. Перенести drift-метрики в repo/read-only API; утвердить `framing_lock`/
   `framing_continuity`; сохранить JSON в artifact metadata.
2. Провести CPU-эксперимент (a)/(b) на существующих v1/v2/v3 и зафиксировать
   недостижимость 0.03 (already evidenced).
3. Выбрать: True Extend (library 0.18.0, нода+workflow+worker) или multi-image/
   end-frame guide; один preview 73 кадра, memory telemetry, human review.
4. T2V/Video Reference — только после решения человека и проверки лицензий/памяти.

**Критерии выхода:** preview проходит `framing_lock` или `framing_continuity`;
border ≤5 %, time_to_edge > duration; peak memory/swap записаны; человеческая
приёмка; полный рендер GO только после этого.

---

## 16. GO / NO-GO для использования Mary Studio

| Сценарий | Решение | Обоснование |
|---|---|---|
| Production-использование (регулярный выпуск роликов) | **NO-GO** | P0 память, P1 auth/provenance, нет backup-автоматизации, 30 fps export |
| Unattended series / полный 193–241-кадровый рендер | **NO-GO** | pressure 4 в 10/10, swap 9,7 ГиБ, нет cancel/mid-render, второй рендер возможен |
| Controlled preview 73 кадра на этой машине | **NO-GO сейчас; GO после Stage A** | 03R preview уже дал pressure 4/min 1 777; нужны admission ≥6,5 ГиБ, swap, `/queue`, cancel |
| Библиотека/референсы/approve/keyframe/экспорт (CPU) | **GO с оговорками** | работает; нет auth/backup; не трогать 197 missing/approved |
| Мультипользовательский/удалённый доступ | **NO-GO** | нет auth/ролей/project-scope |
| 30 fps production | **NO-GO** | `assembly.py` 24 fps; Reboot master собран внешним ffmpeg |
| True Extend / Video Reference / T2V | **NO-GO (не реализовано)** | нет ноды/workflow/ветки; не заявлять как готовое |
| Продолжение из видео (Cut) как production | **NO-GO** | v3 drift 4 fail; preview нельзя approve |
| Локальная экспериментальная работа после Stage A | **GO** | при одном job, AC/LPM off, ≥8 ГиБ, backup, human review |

**Итог:** Mary Studio — зрелый локальный MVP библиотеки/референсов/I2V/сборки, но не
production-продукт. Ближайший шаг — **Stage A**; после него — controlled preview;
полный continuation-рендер — только после Stage C и человеческой приёмки.

---

## Приложение A. Методика и ограничения аудита

- **Git:** `git status`, `git log`, `git diff`, `git ls-files --others`; ветка/HEAD/
  ahead/behind; чужие modified-файлы не трогались.
- **Код:** чтение backend/worker/pipeline/ui; OpenAPI live vs HEAD; grep по
  security-паттернам; без запуска GPU/ComfyUI.
- **DB:** read-only транзакции (`SET TRANSACTION READ ONLY`), SELECT-проверки 54 FK,
  counts, orphan/missing, sha256 файлов; production не изменялась.
- **Storage:** чтение blob-файлов/SHA-256; `cleanup.py` — только чтение.
- **Tests:** backend/root/UI/сборка/alembic — реальные прогоны; тестовая БД
  `mary_studio_test`, production snapshot guard.
- **Browser:** Chrome headless, GET-only, без кликов, создающих job; Playwright
  отсутствует, поэтому E2E не запускался.
- **Не проверялось:** реальный GPU-рендер/память (запрещено), ComfyUI `/queue` live
  (не запущен), `launchctl`, restore end-to-end (только по отчёту 2026-11-08),
  identity-метрики, лицензии весов, все 197 missing-файлов по одному.
- **Секреты:** `.env` не читался; токены не печатались; `change-me` — публичный
  дефолт из репозитория, не секрет.
- **Коммиты/миграции/cleanup/approve/push/merge:** не выполнялись.

*Конец отчёта. STOP — ожидание решения человека.*
