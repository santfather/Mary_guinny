# WP-MARY-STUDIO-STAGE-2 — WORKER RELIABILITY, MEMORY SAFETY & REPRODUCIBILITY

> **Stage:** 2 (единственный этап, разрешённый после `GO STAGE 2`).
> **Дата:** 2026-11-09, 16:30–17:55 Europe/Warsaw.
> **Ветка:** `fix/wp-stabilize-02-test-isolation`; **HEAD:** `c7acd02`
> (`c7acd02b4f09ce48d87533aa023c21e925813167`).
> **Режим:** CPU-only. GPU-рендеры/`/prompt` не запускались. Есть **отклонение**:
> `./mary.sh start` случайно поднял ComfyUI; prompt/модель не загружались,
> процесс сразу остановлен (§6.3). Миграции, cleanup, approve/reject, push/merge,
> production DB/storage writes не выполнялись.
> **Статус:** функционально Stage 2 готов; **STOP** перед Stage 3.

---

## 1. Git, HEAD и рабочее дерево

| Параметр | Значение |
|---|---|
| HEAD | `c7acd02` (`c7acd02b4f09ce48d87533aa023c21e925813167`) |
| Ветка | `fix/wp-stabilize-02-test-isolation` |
| `main` | `2d3fc72`; ветка впереди на 17 коммитов, merge не выполнялся |
| Tracked modified | **46** файлов: 44 Stage 1/2 + **2 pre-existing dirty** |
| Pre-existing dirty | `backend/app/preflight.py` — `9469d33f…`; `backend/app/set_shot_prompts.py` — `380ee4d7…` (baseline hashes не изменились) |
| Новые файлы Stage 2 | `worker/memory.py`, `backend/app/lifecycle.py`, `backend/tests/test_job_lifecycle.py`, `ui/src/jobState.ts`, `ui/tests/jobState.test.ts` |
| Новые файлы Stage 1 | `backend/app/auth.py`, `version.py`, `api/session.py`, `api/scope.py`, `tests/test_auth.py`, `tests/test_scope.py` (остаются uncommitted) |
| `git status --short` | 70 записей (modified + untracked docs/assets/report) |
| Коммиты / push / merge | **не выполнялись** |
| Diff | `46 files changed, 2360 insertions(+), 224 deletions(-)` |

Pre-existing dirty и untracked assets/docs не перезаписывались. Коммит не делался:
отдельного разрешения на commit/push/merge не было.

---

## 2. Scope Stage 2

| Пункт плана | Findings | Статус |
|---|---|---|
| 2.1 Memory/swap telemetry & admission | M-01, M-05, M-07, M-08, M-09 | **PASS (CPU/replay)**; live GPU — NOT VERIFIED |
| 2.2 Job lifecycle, cancel/retry/reaper | A-01, M-04, A-11 | **PASS (CPU/mock)**; live crash-recovery — NOT VERIFIED |
| 2.3 Series reliability & immutable inputs | A-02, M-03, A-03, V-08 | **PASS** |
| 2.4 API/UI operational visibility | U/A-серия | **PASS (build + pure UI tests)**; live DOM — NOT VERIFIED |
| 2.5 Acceptance/STOP | — | **PASS с отклонением по GPU-процессу**, см. §7 |

**Не делалось (Stage 3):** project/character/shot/prompt lifecycle, полный UI
CRUD, экспорт/сборка/аудио, True Extend, E2E, cleanup, миграции, GPU-рендеры.

---

## 3. Backup и production safety

Stage 1 backup `~/.mary-studio/backups/wp-stage-1/20261109T153630Z/` остаётся
актуальным: production counts до/после Stage 2 совпадают, restore-check — PASS.
Новый backup не создавался, потому что Stage 2 не писал в production DB/storage.
Restore DB `mary_studio_restore_check_20261109T153630Z` не удалялась (no cleanup).

| Показатель | Baseline | После Stage 2 |
|---|---:|---:|
| Projects / shots | 6 / 68 | **6 / 68** |
| Jobs / attempts / artifacts | 94 / 167 / 363 | **94 / 167 / 363** |
| Events | 18 573 | **18 573** |
| Approved references / attempts | 44 / 22 | **44 / 22** |
| Active jobs / running attempts | 0 / 0 | **0 / 0** |
| Workers | 5 | **5** |
| Alembic | `0011_mouth_calibrations` | **без изменений** |
| Missing artifacts | 197 / 18 924 412 B | **не трогались** |

`alembic check` — **No new upgrade operations detected** (только известный
SAWarning о цикле FK). Миграций нет.

---

## 4. Изменённые файлы и контракты

### 4.1. Новые модули

| Файл | Назначение |
|---|---|
| `worker/memory.py` | `SwapReading`, `MemoryPolicy`, `MemoryMonitor`, `parse_swapusage`: watch/high/critical, recovery, admission |
| `backend/app/lifecycle.py` | reaper: `_expire_leases` + закрытие unrecovered attempt после grace |
| `backend/tests/test_job_lifecycle.py` | cancel/retry/reaper/race/project-scope/missing-prompt |
| `ui/src/jobState.ts` | чистые правила active/terminal/cancel/retry/recovery |
| `ui/tests/jobState.test.ts` | 4 node-теста polling/abort/retry |

### 4.2. Backend/worker

- `worker/thermal.py`: `Probes.swap()` (`sysctl vm.swapusage`), `MemoryMonitor`
  в admission/mid-render/post-render, swap/level/reason/recovery в state/JSONL,
  `finalize_telemetry`, recovery после L2/L3, cooldown 1800 с.
- `worker/ltx_worker.py`: `--memory-*` флаги, `gate.finalize_telemetry` перед
  complete, heartbeat cancel signal → `RenderError(cancelled_by_user)` **без**
  `/interrupt`, bounded retry серии при `running` + pending job.
- `backend/app/config.py`: `reaper_enabled`, `reaper_interval_s`,
  `lease_recovery_grace_s`.
- `backend/app/main.py`: lifespan reaper (в тестах отключён).
- `backend/app/api/worker.py`: `cancel_requested` в lease/finalizable/guard;
  heartbeat не стирает cancel; claim provenance `snapshot_v1`/`legacy_fallback`/
  `legacy_no_prompt`; `_job_inputs` отдаёт prompt revision/hash; attempt
  parameters получают provenance.
- `backend/app/api/jobs.py`: `POST /api/jobs/{id}/cancel`, `retry`; project-scope,
  auth, идемпотентность, журнал (`failed` с `cancelled=true`, `progress` с
  `cancel_requested`, `resumed`).
- `backend/app/api/shots.py`: `build_render_payload()`; render требует prompt и
  start frame; seed генерируется/фиксируется; payload snapshot; idempotency
  conflict.
- `backend/app/api/series_runs.py`: `series_next` использует общий builder;
  immutable prompt/seed/provenance.
- `backend/app/api/shot_schemas.py`: `provenance`, `thermal`, `preset`,
  `preset_source`, `recovered` в `render_parameters`.
- `backend/app/api/render_agent.py`: `MemoryOut` level/reason/swap/recovery.

### 4.3. UI

- `JobProgress`: cancel/retry, подтверждения, `lease_until`, `error_code`,
  recovery hint; `lease_expired` — terminal/recoverable, не polling.
- `SeriesRunPage`: различия «остановить после текущего» / «отменить прогон»;
  явно указано, что ComfyUI prompt не прерывается.
- `SeriesRunPage` thermal-панель: memory level, swap used/total, growth, reason.
- `attemptMeta`: provenance/preset/thermal/swap/peak; `cfg_scale` — только
  провенанс, не рабочий рычаг distilled LTX.
- `ShotDetailPage`: note про cfg_scale; `projectId` в `JobProgress`.
- `api/client.ts`: `cancelJob`/`retryJob`; `api/types.ts`: memory swap fields.

### 4.4. API contracts

| Контракт | Изменение |
|---|---|
| `POST /api/jobs/{id}/cancel?project_id=` | новый; pending/retry_wait → `cancelled`; leased/running → `cancel_requested`; повтор идемпотентен; 404 project mismatch; 409 terminal |
| `POST /api/jobs/{id}/retry?project_id=` | новый; failed/cancelled/lease_expired + attempts<max → `retry_wait`; тот же job; 409 exhausted/not retryable |
| `POST /api/shots/{id}/render` | **409** `missing_prompt`/`missing_start_frame` до job; seed 0…2^31−1 (None → сгенерирован); payload snapshot; same key + different seed/preview → 409 `idempotency_key_conflict` |
| `POST /api/worker/series/next` | payload теперь содержит prompt/revision/hash/start sha/seed/frames/fps/provenance/series ids; при running+pending worker делает bounded claim |
| `GET /api/render-agent/status` | `memory.level/reason/swap_used_mb/swap_free_mb/swap_total_mb/swap_growth_mb/recovery_samples` (nullable) |
| `render_parameters` | аддитивно `provenance`, `thermal`, `preset`, `preset_source`, `recovered` |
| БД/миграции | **не менялись** |

**Совместимость:**
- Старые jobs без `payload.prompt` получают fallback и
  `parameters.provenance='legacy_fallback'` (или `legacy_no_prompt`); история не
  переписывается.
- `seed=None` для нового manual render больше не означает «детерминированный
  воркером»: сервер фиксирует случайный seed и возвращает его; это нужно для
  воспроизводимости.
- Cancel running job завершается как `failed` + `error_code=cancelled_by_user`
  (pending — `cancelled`); complete при готовом артефакте выигрывает гонку.
- `lease_expired` больше не активный статус UI; attempt может оставаться running
  до grace-reaper/явного retry.
- `workflow_version`/`model_hash` остаются в `render_attempts` (их вычисляет
  worker из шаблона); job payload фиксирует пользовательские входы, но не путь к
  workflow сервера. Это ограничение существующей архитектуры, не скрытый пропуск.

---

## 5. Evidence

### 5.1. Tests

| Набор | Команда | Результат |
|---|---|---|
| Backend | `cd backend && .venv/bin/python -m pytest -q` | **390 passed**, 2 warnings, 46.92 s |
| Root | `.venv/bin/python -m pytest tests -q` | **124 passed**, 1.21 s |
| UI unit | `cd ui && npm test` | **14 passed** (10 project + 4 jobState) |
| UI build | `cd ui && npm run build` | **PASS**, 389.86 kB JS / 15.08 kB CSS |
| Compile | `python3 -m compileall backend/app worker pipeline tests backend/tests` | PASS |
| Alembic | `alembic current` / `alembic check` | `0011`; no new operations |

Прирост относительно Stage 1: backend **379 → 390** (+11), root **114 → 124**
(+10), UI **10 → 14** (+4). Тесты не ослаблялись; существующие exact-assertions
обновлены под новые provenance/seed-поля, а не удалены.

### 5.2. Targeted tests

- **Memory:** recorded 03R (`min available 1777 MB`, pressure 4, swap ~9.7 GiB) →
  watch → high → critical; новые claims заблокированы; recovery 2 samples;
  короткий spike → watch/high без kill; missing samples → `memory_unknown`;
  swap parse/`swap_free_low`/`swap_unknown`; preview 6.5 vs full 8 GiB;
  `after_job` 1800 s cooldown; telemetry swap peak/growth/end.
- **Job lifecycle:** cancel pending/running/twice; cancel vs complete (complete
  wins); retry failed/lease_expired/exhausted; project-scope; lease expiry +
  grace reaper closes orphan attempt; missing prompt rejected before job;
  worker heartbeat cancel → `cancelled_by_user`, no `/interrupt`.
- **Series:** shared immutable payload (prompt/hash/start sha/seed/frames/fps/
  provenance/series ids); claim sees snapshot; seed 0 and 2^31−1 accepted;
  legacy job marked; pending `running` claim no deadlock; 10 failed claims →
  exit 1; idempotency conflict.
- **UI:** active/terminal, lease_expired recovery, cancel/retry allowed states,
  hints.

### 5.3. Live checks (после restart)

| Проверка | Результат |
|---|---|
| `GET /api/version` | `build_sha=c7acd02…`, `dirty=true`, new `started_at=2026-11-09T16:33:42…` |
| `GET /health` | 200, DB ok |
| `GET /api/projects` без auth | **401** |
| `POST /api/jobs/{random}/cancel` с auth | **404** (нет записи; production не менялся) |
| `Host: evil.example` | **400** |
| Vite proxy `/api/version` | 200 |
| UI `http://127.0.0.1:5173/` | 200 |
| `GET /api/render-agent/status` | 200; старый state-файл → memory swap/level `null` (Unknown) |
| Production counts | не изменились (6/68/94/167/363/18573/44/22/0/0/5) |
| ComfyUI port 8188 | **stopped** (после отклонения §6.3) |

**Live CPU probe памяти:** available **4.66 GiB**, pressure normal, swap
used **2.17 GiB**, free **0.83 GiB**, total 3.0 GiB → admission
`(False, "memory_low")`. Это ожидаемое поведение новых порогов: worker не должен
начинать рендер при таком запасе. Живой claim/worker не запускался.

**Live GPU/ComfyUI acceptance:** **NOT VERIFIED** — ни один prompt не ставился,
модель не загружалась.

---

## 6. Security/safety invariants и failure injection

### 6.1. Invariants

1. Stage 1 auth не ослаблена: все `/api/*`, кроме health/version/docs/worker,
   требуют пользовательский токен/cookie; Host/Origin проверяются.
2. Cancel/retry требуют auth и optional project-scope; worker-токен не получает
   доступ к публичным cancel/retry.
3. Global ComfyUI `/interrupt` **не вызывается**; cancel только останавливает
   polling/фиксирует fail. Новый prompt блокируется preclaim `/queue`.
4. Reaper не создаёт новый prompt и не перезапускает job; только lease_expired +
   закрытие orphan attempt после grace.
5. Pressure 4 не вызывает SIGKILL; critical/high блокируют новые claims, текущий
   prompt доигрывает.
6. `cfg_scale` не объявляется рабочим рычагом distilled LTX.

### 6.2. Failure injection (CPU/mock)

- worker killed после `/prompt` / resume: существующие WP-M4 тесты + preclaim.
- lease timeout, lost heartbeat, claim failure, network split: queue/lifecycle
  tests; `_preclaim_allowed` deny при busy/unknown/malformed/timeout.
- cancel twice / cancel vs complete / retry vs claim: lifecycle tests + row locks.
- corrupted pending job / missing shot: claim 409 path; missing prompt before job.
- series pending claim failure: bounded retry test.
- memory missing samples / short spike / sustained critical: monitor tests.

### 6.3. Отклонение: случайный запуск ComfyUI

`./mary.sh start` (вместо targeted restart) поднял ComfyUI: PID 47275, порт
8188. В `runtime/logs/comfyui.log` видно инициализацию `Device: mps`, VRAM
18432 MB и custom node `comfyui-ltx2-mlx`; **ни один prompt не отправлялся,
модель/checkpoint не загружалась**. Процесс остановлен `kill -TERM`, порт 8188
закрыт (`000`), production counts не изменились. Это **отклонение от CPU-only
режима**; оно зафиксировано как FAIL по критерию «ни одного GPU-процесса» и
требует решения человека (см. §7).

---

## 7. Acceptance checklist

| # | Критерий | Статус |
|---|---|---|
| 1 | Recorded 03R → watch/high/critical, новые claims блокируются | **PASS (CPU/replay)** |
| 2 | Текущий prompt не убивается по pressure 4 | **PASS** |
| 3 | Lease/restart/cancel/retry/unknown без второго prompt и вечного running | **PASS (CPU/mock)**; live crash-recovery NOT VERIFIED |
| 4 | Серийный job фиксирует immutable prompt+seed+provenance | **PASS** |
| 5 | Ошибка claim не вызывает deadlock, есть bounded error | **PASS** |
| 6 | UI показывает recoverable status / cancel / retry | **PASS (build + pure tests)**; live DOM NOT VERIFIED |
| 7 | Targeted + full backend/root/UI/build PASS | **PASS** (390/124/14/build) |
| 8 | Production approved/data snapshot не изменён | **PASS** |
| 9 | Security Stage 1 не регрессировала | **PASS** (auth/scope tests) |
| 10 | Ни одного GPU-процесса/рендера без разрешения | **FAIL (ComfyUI start deviation §6.3)**; prompt/model не запускались |
| 11 | Нет миграций/cleanup/push/merge/commit | **PASS** |

**Итог:** функциональные критерии Stage 2 — PASS. Обязательный safety-критерий
№10 — **FAIL (отклонение)**, критерий №3 live — **NOT VERIFIED** (нет GPU).
По правилам плана это **NO-GO для Stage 3** до явного принятия инцидента
человеком и, при необходимости, отдельного remediation-решения.

---

## 8. Risks, regressions, open decisions

| Риск | Статус | Комментарий |
|---|---|---|
| Live ComfyUI preclaim/queue reconciliation | **NOT VERIFIED** | ComfyUI остановлен; mock-тесты покрывают busy/unknown/malformed/timeout; live `/queue` не проверялся |
| Live crash-recovery worker | **NOT VERIFIED** | нет запуска worker/ComfyUI; fault injection — CPU/mock |
| Manual render теперь требует prompt | **contract change** | 409 `missing_prompt` до job; UI пока проверяет только start frame — Stage 3 lifecycle должен показать/заблокировать prompt |
| `lease_expired` attempt остаётся running до grace 600 с | **принято** | сохраняет WP-M4 recovery; reaper закрывает после grace; явный retry закрывает сразу |
| Cancel running → failed/cancelled_by_user | **принято** | pending → cancelled; complete при готовом артефакте выигрывает |
| Memory 8 GiB/1.5 GiB swap | **может блокировать** | live 4.66 GiB → `memory_low`; это safety, не баг; пороги настраиваются |
| `swap` probe на не-mac/VM | **fail-closed** | `swap_unknown`; worker не начнёт рендер |
| Reaper background | **новый риск** | 60 с; в тестах отключён; production DB читается/пишет только при реальных lease_expired |
| UI `window.confirm` | **UX** | браузерный confirm; E2E не запускался |
| Model/workflow version в payload | **partial** | фиксируется в attempt при complete; job payload не содержит серверный путь workflow (его знает только worker) |
| ComfyUI start deviation | **FAIL** | MPS init, no prompt/model, stopped; нужно решение человека |
| Commit/push/merge | **не делались** | 70 записей рабочего дерева остаются |

**Регрессии:** full backend/root/UI/build PASS; alembic без изменений;
production counts/approved/missing не изменились; Stage 1 auth/scope PASS.

---

## 9. Recommendation (предложение, не разрешение)

- **Stage 2 functionally: PASS** — memory/swap telemetry+admission, cancel/retry/
  reaper, immutable series payload, bounded claim, UI recovery/cancel/retry и
  thermal/swap visibility реализованы и покрыты CPU-тестами.
- **Stage 2 gate: NO-GO to Stage 3** из-за отклонения §6.3 (случайный запуск
  ComfyUI/MPS) и live NOT VERIFIED по ComfyUI/worker. Нужен явный ответ
  человека: принять инцидент как «no prompt/model, процесс остановлен» или
  назначить отдельное remediation/повторную live-проверку.
- Если человек принимает инцидент и считает CPU/mock acceptance достаточной,
  следующим шагом может быть **GO STAGE 3** — только отдельным сообщением.
  GO STAGE 3 не разрешает GPU, миграции, production writes, cleanup, merge/push
  или approve.
- Коммиты Stage 1/2 не выполнялись; diff и отчёты ждут решения человека.

**STOP — awaiting human approval for next stage.**
