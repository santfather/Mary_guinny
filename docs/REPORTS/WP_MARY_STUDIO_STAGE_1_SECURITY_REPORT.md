# WP-MARY-STUDIO-STAGE-1 — SECURITY, BACKUP & SINGLE-RENDER ISOLATION

> **Stage:** 1 (единственный этап, разрешённый планом
> `docs/WP_MARY_STUDIO_MASTER_REMEDIATION_PLAN_05.md`).
> **Дата:** 2026-11-09, 16:30–17:00 локального времени (Europe/Warsaw).
> **Ветка:** `fix/wp-stabilize-02-test-isolation`; **HEAD:** `c7acd02`
> (`c7acd02b4f09ce48d87533aa023c21e925813167`).
> **Режим:** CPU-only; GPU/inference/render не запускались; миграции, cleanup,
> approve/reject, push/merge не выполнялись; production DB/storage не изменялись.
> **Статус:** код и тесты Stage 1 готовы; **STOP перед Stage 2**.

---

## 1. Git, HEAD и рабочее дерево

| Параметр | Значение |
|---|---|
| Ветка | `fix/wp-stabilize-02-test-isolation` |
| HEAD | `c7acd02` (docs: WP-VIDEO-CONTINUATION-03R report) |
| `main` | `2d3fc72`; ветка **впереди на 17 коммитов**, позади 0; merge не выполнялся |
| Tracked modified | 30 файлов Stage 1 + **2 pre-existing dirty** (`backend/app/preflight.py`, `backend/app/set_shot_prompts.py`) |
| Pre-existing dirty hashes | `9469d33f…` (preflight), `380ee4d7…` (set_shot_prompts) — **совпадают с baseline**, не изменялись |
| Новые файлы Stage 1 | `backend/app/auth.py`, `backend/app/version.py`, `backend/app/api/session.py`, `backend/app/api/scope.py`, `backend/tests/test_auth.py`, `backend/tests/test_scope.py` |
| Untracked pre-existing | 22 файла (5,1 MB): audit/reboot/continuation reports, assets, manifests, `docs/cats/zoombies/`, `docs/horse/`, `docs/nine_lives/`, план Stage 1 |
| Коммиты | **не выполнялись** (пользователь не разрешал commit) |
| Push/merge | **не выполнялись** |

Pre-existing dirty-файлы и untracked docs/assets не включались в изменения и не
перезаписывались. Merge 17 ahead-main коммитов не выполнялся (только инвентаризация).

---

## 2. Scope Stage 1: что сделано

| Пункт плана | Findings | Статус |
|---|---|---|
| 1.1 Baseline, backup, restore-check, `/api/version`, инвентаризация git | S-08, T-07, T-08 | **PASS** |
| 1.2 Worker auth fail-closed, non-ASCII, separation | S-01 | **PASS** |
| 1.3 Public API/browser boundary, TrustedHost/Origin/CSRF, project-scope, human-only approve | S-02, S-03, S-07, S-09 | **PASS** (с residual risks, §8) |
| 1.4 Single GPU prompt invariant, ComfyUI `/queue`, singleton | M-02 | **PASS (CPU/mock)**; live ComfyUI — NOT VERIFIED |
| 1.5 Однозначный выбор шотов в сериях | U-06 | **PASS** |
| 1.6 Приёмка и STOP | — | **PASS** |

**Не делалось (Stage 2/3):** cancel/retry job, reaper, mid-render memory policy,
swap telemetry, series payload snapshot, full UI lifecycle, E2E, True Extend.
Никакие задачи следующего этапа «заодно» не выполнялись.

---

## 3. Backup и restore-check (1.1)

**Разрешение человека:** получено отдельно на создание backup и restore-check.

| Параметр | Значение |
|---|---|
| Backup dir | `~/.mary-studio/backups/wp-stage-1/20261109T153630Z/` (dirs 700, files 600) |
| DB dump | `db/mary_studio.dump`, **889 693 B**, sha256 `9390db3e4094db6c3cd9acd5539077e0785afa7f56a873a4e684000738582a3e` |
| `pg_restore -l` | **191** TOC-запись |
| Files | **165** blobs, **301 284 916 B** (288 MiB), sha256 каждого записан |
| Manifest | `manifests/files.json` (`manifest_sha256`), `manifests/db_files.json`, `manifests/db_counts.json`, `manifests/sha256sums.txt`, `manifests/BACKUP_INFO.json` |
| File verification | artifacts: 197 missing (known), **0 sha mismatch** среди существующих; references: **0 mismatch** |
| Restore DB | `mary_studio_restore_check_20261109T153630Z` (isolated; оставлена для проверки, не production) |
| Restore result | 25 таблиц, **0 count mismatches**; approved refs 44/44; approved attempts 22/22; alembic `0011_mouth_calibrations`; `status: PASS` |
| Evidence | `~/.mary-studio/backups/wp-stage-1/20261109T153630Z/manifests/restore_check.json` |

Restore-check выполнялся **только в изолированной БД**; production DB не
изменялась. 197 отсутствующих `project_audio` blobs не восстанавливались и не
удалялись.

---

## 4. Изменённые файлы и контракты

### 4.1. Новые модули

| Файл | Назначение |
|---|---|
| `backend/app/auth.py` | `SecurityMiddleware`: Host/Origin/Sec-Fetch-Site, header/Bearer/cookie auth, HMAC-сессия, constant-time сравнение (включая non-ASCII) |
| `backend/app/version.py` | `build_info()`: git SHA / `MARY_BUILD_SHA`, dirty, без путей/секретов |
| `backend/app/api/session.py` | `POST /api/session` (HttpOnly SameSite=Strict cookie), `DELETE /api/session` |
| `backend/app/api/scope.py` | `artifact_project_ids()` / `artifact_allowed_in_project()` для audio/exports |

### 4.2. Изменённые backend-модули

- `config.py`: `worker_token=""` (без `change-me`), `api_token`, `api_token_file`,
  `allowed_hosts`, `allowed_origins`, session cookie/TTL, `worker_lock_file`,
  `comfy_queue_timeout_s`.
- `backend/.env.example`: удалён `MARY_WORKER_TOKEN=change-me`; добавлены пустые
  `MARY_API_TOKEN`/`MARY_WORKER_TOKEN`, инструкция генерации и optional
  `MARY_API_TOKEN_FILE`/`MARY_ALLOWED_HOSTS`/`MARY_ALLOWED_ORIGINS`.
- `main.py`: fail-closed token resolution; `SecurityMiddleware`; `/api/session`;
  `/api/version`; `started_at`.
- `api/reference_assets.py`: optional `project_id` для approve/reject/patch.
- `api/schemas.py`: `ReferenceOut.project_id` (аддитивно).
- `api/exports.py`: audio-артефакт проверяется на принадлежность проекту.
- `api/production_plans.py`: то же для `POST /api/projects/{id}/audio`.
- `api/jobs.py`: optional `project_id` для list/detail/events.
- `api/series_runs.py`: `shot_ids` (предпочтительно), `shot_orders` 422 при
  неоднозначности/дубликатах, `IntegrityError` → 409.
- `worker/ltx_worker.py`: `WorkerLock` (flock singleton), `_preclaim_allowed`
  (state + `/queue` fail-closed), `--lock-file`, preclaim перед claim/series_next.
- `pipeline/comfyui/client.py`: `get_queue()`.

### 4.3. Тесты

Новые: `backend/tests/test_auth.py` (12), `backend/tests/test_scope.py` (4);
дополнены `backend/tests/test_series_runs.py` (+2), `tests/test_ltx_worker.py` (+10),
`backend/tests/conftest.py` (tokens/hosts/header), direct TestClient fixtures.

### 4.4. UI и запуск

- `ui/vite.config.ts`: dev-proxy инжектит `X-Mary-Token` из env/файла; target
  `MARY_API_URL`; build не требует токена.
- `ui/src/api/client.ts`: `ensureSession()`; `approve/reject/relabel` с optional
  `project_id`.
- `ui/src/main.tsx`: bootstrap cookie-сессии.
- `ui/src/pages/ShotsPage.tsx`: серия выбирает явные `shot_ids`; подписи
  `Сцена N · шот M`; неоднозначные номера больше не отправляются.
- `ui/src/api/types.ts`, `useReferenceReview.ts`, `ReferencePicker.tsx`,
  `ContinuationPanel.tsx`, `MouthAnimationPanel.tsx`, `LibraryPages.tsx`,
  `CharacterDetailPage.tsx`: `project_id` в review/relabel.
- `backend/.env.example`: токены без дефолтных значений (Stage 1).
- `mary.sh`: генерация/загрузка `~/.mary-studio/api-token` и `worker-token`
  (0600, значения не печатаются), `load_tokens` в `start`/`start_one`,
  `worker`-команды используют файл, `doctor` не печатает токены.
- `docs/DECISIONS.md` §4.25: зафиксирована схема auth, project-scope, series
  `shot_ids`, preclaim/lock, `/api/version`, совместимость.

### 4.5. API-контракты и совместимость

**Добавлено (аддитивно):**
- `GET /api/version` — публичный, без секретов.
- `POST /api/session` / `DELETE /api/session`.
- `ReferenceOut.project_id`.
- `project_id` query у reference approve/reject/patch и jobs list/detail/events.
- `SeriesRunCreate.shot_ids`.

**Изменено поведение:**
- Все `/api/*`, кроме `/api/health`, `/api/version`, `/docs`, `/openapi.json`,
  `/api/worker/*`, требуют пользовательский токен или cookie.
- `MARY_WORKER_TOKEN` по умолчанию пуст → worker API 503; `change-me`/слабый
  токен останавливает создание приложения; API и worker токены обязаны различаться.
- `shot_orders` с повторяющимся `sequence_no` в разных сценах → 422
  `ambiguous_shot_orders`; дубликаты → 422; неизвестные/чужие → 422/404.
- `POST /api/projects/{id}/audio` и export отклоняют audio другого проекта.

**Схема БД/миграции:** не менялись. `alembic current` = `0011_mouth_calibrations`,
`alembic check` — no new operations.

---

## 5. Evidence: тесты и проверки

### 5.1. Automated tests

| Набор | Команда | Результат |
|---|---|---|
| Backend | `cd backend && .venv/bin/python -m pytest -q` | **379 passed**, 2 warnings, 50.19 s |
| Root | `.venv/bin/python -m pytest tests -q` | **114 passed**, 0.24 s |
| UI unit | `cd ui && npm test` | **10 passed** |
| UI build | `cd ui && npm run build` | **PASS**, 385.46 kB JS / 15.08 kB CSS |
| Migrations | `alembic current` / `alembic check` | `0011_mouth_calibrations`; **no new operations** |
| Test isolation | `conftest.py` guard + `production_untouched` | production snapshot не изменился |

Прирост относительно baseline аудита: backend **360 → 379** (+19), root
**104 → 114** (+10), UI 10 без изменений. Тесты не ослаблялись.

### 5.2. Targeted Stage 1 tests

- Auth: no auth 401; valid header/Bearer 200; invalid/non-ASCII 401; bodyless POST
  401; evil Host 400; evil Origin 403; session cookie → 200, logout → 401; worker
  token не доступает к public API; token-file fallback; weak/shared token →
  `RuntimeError`; `session_valid` отзывает старые cookie после ротации.
- Scope: cross-project audio → 404; reference approve/patch wrong project → 404;
  jobs filter by project; unscoped artifact allowed.
- Series: `shot_ids` exact selection; unknown/duplicate/both → 422; multi-scene
  `shot_orders` ambiguity → 422; `shot_orders` duplicates → 422.
- Worker: empty queue → allow; busy/unknown/malformed/unfinished state → deny;
  `_job_loop`/`_series_loop` preclaim blocks claim/next; `WorkerLock` exclusivity.
- Backup/restore: 25 tables, 0 count mismatches, 44/22 approved, 165 files sha256.

### 5.3. Live verification (после `./mary.sh restart backend frontend`)

| Проверка | Результат |
|---|---|
| Token files | `~/.mary-studio/api-token` и `worker-token`: `-rw-------`, 44 B; значения не печатались |
| `GET /api/version` | 200, `build_sha=c7acd02…`, `dirty=true`, `started_at` |
| `GET /api/projects` без auth | **401** `authentication required` |
| `GET /api/projects` с `X-Mary-Token` | **200** |
| `Host: evil.example` | **400** `invalid Host header` |
| Worker `X-Worker-Token: change-me` | **401** `invalid worker token` |
| Worker valid token, non-existent job | **404** `job not found` (auth пройдена, записи нет) |
| Vite proxy `/api/projects` без header | **200** (header инжектится) |
| Vite proxy artifact content | **200**, `video/mp4`, 602 073 B |
| UI `#/shots` / `#/shots/{id}` headless | DOM содержит проекты/шоты/seed/continuation; **401/ошибок авторизации нет** |
| `mary.sh worker` / `doctor` | токены не печатаются; leak-check — **no token leak** |
| Backend log | токены не встречаются; только обычные HTTP-строки |

---

## 6. Integrity: production DB/storage/approved

| Показатель | Baseline | После Stage 1 |
|---|---:|---:|
| PostgreSQL / alembic | `mary_studio` / `0011` | **без изменений** |
| Projects / shots | 6 / 68 | **6 / 68** |
| Jobs / attempts / artifacts | 94 / 167 / 363 | **94 / 167 / 363** |
| Events | 18 573 | **18 573** |
| Approved references | 44 | **44** |
| Approved attempts | 22 | **22** |
| Active jobs / running attempts | 0 / 0 | **0 / 0** |
| Workers | 5 | **5** |
| Missing artifacts | 197 / 18 924 412 B | **197 / 18 924 412 B** |
| Blob files | 165 | **165** |
| Pre-existing dirty files | hashes `9469d33f…`, `380ee4d7…` | **same hashes** |

197 missing `project_audio` не удалялись/не восстанавливались; approved assets,
исторические attempts/provenance не переписывались. Cleanup не выполнялся.

---

## 7. Security and safety invariants

1. **Fail-closed API:** без `MARY_API_TOKEN` приложение не создаётся; без
   `MARY_WORKER_TOKEN` worker API отвечает 503; `change-me`/короткий токен —
   отказ старта; API и worker токены обязаны различаться.
2. **Browser boundary:** Host/Origin/Sec-Fetch-Site; state-changing bodyless POST
   без токена → 401; cross-origin → 403; cookie HttpOnly SameSite=Strict;
   `X-Mary-Token` не попадает в JS/URL (Vite proxy).
3. **Human-only approve:** worker-токен не принимается публичным API; approve
   доступен только держателю пользовательского токена/сессии.
4. **Single prompt:** preclaim блокирует claim при busy/unknown КомфyUI или
   незавершённом state; singleton `flock` не допускает второй процесс воркера;
   глобальный `/interrupt` не используется.
5. **Project scope:** audio export/plan и reference review отклоняют чужой проект;
   jobs list/detail поддерживают project filter.
6. **Никаких секретов:** токены в файлах 0600; не в argv, не в логах, не в отчёте;
   `/api/version` не содержит путей/секретов.

---

## 8. Residual risks, regressions, NOT VERIFIED

| Риск | Статус | Комментарий |
|---|---|---|
| Live ComfyUI reconciliation | **NOT VERIFIED** | ComfyUI не запущен; preclaim/`/queue` проверены mock-тестами, `/history` — через существующий recovery-код. Для live-проверки нужен ComfyUI и отдельное разрешение (GPU не запускался). |
| Два реальных процесса воркера | **NOT VERIFIED live** | `WorkerLock` проверен unit-тестом (tmp lock); реальный второй процесс не запускался. |
| Read-scope `GET /api/jobs` | **частично** | Без `project_id` список остаётся глобальным для совместимости; UI пока не показывает очередь. |
| Artifact content project-scope | **не внедрён** | Контент защищён auth-токеном/cookie, но не проверяет project_id; UUID неугадываем. |
| Unscoped audio upload | **разрешён** | Бесхозный `project_audio` можно привязать к первому проекту; после привязки чужой проект получает 404. |
| Static UI без Vite proxy | **ограничение** | Для `ui/dist` за статическим сервером нужен reverse proxy с инъекцией `X-Mary-Token` или cookie-сессия; текущий запуск — Vite dev proxy. |
| Локальный same-user процесс | **принято** | Держатель токена = «человек»; файл 0600 читается процессами того же пользователя. |
| `docs/ARCHITECTURE.md` §8.2 (`WORKER_TOKEN=change-me`) | **устарело** | Baseline не редактировался (AGENTS §3); актуальная схема — `DECISIONS.md` §4.25, обновление baseline — Stage 3. |
| `mary.sh status` в sandbox | **косметика** | В песочнице `ps` запрещён, поэтому статус показывает `external`; PID-файлы и живые PID совпадают. В обычном терминале `ps` доступен. |
| Отмена running job | **Stage 2** | В Stage 1 не внедрялась по плану; сейчас только безопасная блокировка claim. |
| Memory admission/swap | **Stage 2** | Не менялись; P0 M-01 остаётся до Stage 2. |
| Backup restore DB | **оставлена** | `mary_studio_restore_check_20261109T153630Z` не удалялась (no cleanup). |

**Регрессии:** не обнаружены; 379/114/10 и build PASS; alembic без изменений;
production counts/approved/missing не изменились.

---

## 9. Acceptance checklist Stage 1

| # | Критерий | Статус |
|---|---|---|
| 1 | Актуальный backup + restore-check подтверждены | **PASS** |
| 2 | `change-me` не принимается; worker API fail-closed | **PASS** |
| 3 | UI/CLI авторизуются; no-auth/cross-project недоступны | **PASS** |
| 4 | ComfyUI busy/unknown/lease-expired не допускает новый prompt | **PASS (mock)** / live **NOT VERIFIED** |
| 5 | Concurrency/singleton | **PASS (unit)**; live two-process **NOT VERIFIED** |
| 6 | Мультисценовая серия выбирает правильные shot IDs; 4xx не 500 | **PASS** |
| 7 | Backend 360+ / root 104+ / UI 10+ / build | **PASS** (379/114/10) |
| 8 | `/api/version` документирован и проверен live | **PASS** |
| 9 | Нет GPU/cleanup/миграций/push/merge/правок approved | **PASS** |
| 10 | Pre-existing dirty/untracked не тронуты | **PASS** |

---

## 10. Recommendation (предложение, не разрешение)

- **Stage 1 — PASS для CPU/code-части.** Backup восстановим, auth fail-closed,
  project-scope и series selection работают, тесты зелёные, production integrity
  не ухудшена.
- **Live ComfyUI preclaim** остаётся `NOT VERIFIED`, потому что ComfyUI не
  запускался (GPU запрещён). Это не блокирует Stage 2, но должно быть проверено
  при первом разрешённом запуске ComfyUI/воркера.
- Предложение: **GO STAGE 2** после принятия человеком. Stage 2 включает
  memory/swap admission, job lifecycle/cancel/retry/reaper, series payload
  snapshot и operational visibility — без GPU по умолчанию.
- Коммиты Stage 1 не выполнялись; diff и отчёт ждут решения человека.

**STOP — awaiting human approval for next stage.**
