# WP-MARY-STUDIO-MASTER-REMEDIATION-05
## Единый последовательный план исправлений Mary Studio для TRAE

**Основание:** `docs/REPORTS/WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md` (2026-11-09, HEAD аудита `c7acd02`).  
**Репозиторий:** `/Users/vladislavkovalenko/Projects/Mary_Guiness`  
**Режим:** последовательная реализация, изолированные тесты, доказательная приёмка, остановка между этапами.  
**Владелец решения GO:** человек. TRAE не вправе самостоятельно разрешать переходы.

> **НЕПРЕЛОЖНЫЙ GATE:** выполнить только ЭТАП 1. После его завершения — STOP, отчёт, запрос явного разрешения. ЭТАП 2 начинать **только после полного завершения и принятия ЭТАПА 1** и отдельного сообщения человека `GO STAGE 2`. ЭТАП 3 начинать **только после полного завершения и принятия ЭТАПА 2** и отдельного сообщения человека `GO STAGE 3`. Зелёные тесты, коммит, отсутствие ошибок или наличие этого документа НЕ являются разрешением на следующий этап. Если этап частично выполнен, остановиться, описать блокеры и дождаться решения. Не выполнять задачи следующего этапа «заодно».

## 0. Общие правила для всех этапов

1. Перед изменениями: `git status --short`, ветка/HEAD, diff, текущие сервисы и их версия, active jobs/attempts, ComfyUI state, состояние backup. Не считать старый аудит доказательством текущего состояния.
2. **Никаких GPU/inference/render, включая скрытый запуск через UI/E2E, без отдельного явного разрешения человека.** До такого разрешения допускаются CPU-only тесты, mock ComfyUI, recorded telemetry и изолированные API/DB тесты.
3. **Production PostgreSQL/storage — не менять в ходе тестов.** Использовать отдельную тестовую БД, temp blob root и mock сервисы. Изменения схемы и миграции — только после отдельного согласования; по аудиту P0/P1 не требуют миграций.
4. Не удалять, не исправлять задним числом и не переписывать 197 отсутствующих `project_audio` blobs, исторические attempts, provenance, approvals. Не трогать 44 approved references, 22 approved attempts, исходные Nine Lives/Horse материалы и master outputs. Никакого cleanup.
5. Сохранить посторонние dirty-файлы `backend/app/preflight.py`, `backend/app/set_shot_prompts.py` и все unrelated untracked docs/assets. Не включать их в коммиты. Не делать push/merge/main без отдельного разрешения. Коммитить только явно относящиеся к этапу файлы, если пользователь разрешил коммиты; иначе оставить diff и отчёт.
6. Не печатать токены, `.env`, пароли, приватные пути с секретами в логах/отчёте. При работе с конфигурацией worker/API — согласовать процедуру установки/ротации токена, не отключать работающий сервис неожиданно.
7. Не ослаблять тесты и guards ради PASS; не объявлять mock-проверку live-проверкой. Сохранять обратную совместимость API и исторических jobs там, где это безопасно. Fail-closed в неопределённом состоянии GPU.
8. Каждый дефект фиксировать по ID аудита, с `file:line`, воспроизводимым тестом, результатом до/после, остаточным риском и точным перечнем изменённых файлов. Проверять не только успешный путь, но race/restart/error paths.
9. После каждого этапа: проверить git diff/status, integrity approved assets, отсутствие новых production jobs, test DB isolation; подготовить отчёт, матрицу PASS/FAIL/NOT VERIFIED и STOP. Никакого автоматического запуска следующего этапа.

## 1. ЭТАП 1 — SECURITY, BACKUP & SINGLE-RENDER ISOLATION

**Статус:** единственный этап, разрешённый к началу по данному плану. **GPU: запрещён.**  
**Цель:** устранить возможность неавторизованного управления API, случайного второго GPU prompt и неверного выбора шота; обеспечить восстановимый baseline.

### 1.1. Baseline и сохранность данных (S-08, T-07, T-08)
- Снять актуальную инвентаризацию Git, конфигурации и сервисов; сравнить с HEAD `c7acd02` из аудита, явно отметить дельту.
- До опасных изменений запросить отдельное разрешение на **создание нового backup** (это запись в backup destination, но не изменение production DB/storage). Сделать консистентный DB dump + manifest файлов и sha256, затем **restore-check только в изолированной БД/каталоге**; не заявлять «backup verified», если восстановление не проводилось. Если разрешения на backup нет — STOP перед изменениями, потенциально затрагивающими production.
- Ввести документируемую проверку backend code/version: endpoint `/api/version` или эквивалент, отражающий build SHA, dirty flag, started_at, без раскрытия секретов/лишних внутренних путей; проверять фактически запущенный сервис после restart. Не перезапускать рабочие процессы без согласованного окна.
- Инвентаризировать 17 ahead-main commits и untracked, **не выполнять merge**.

### 1.2. Worker authentication — fail-closed (S-01)
- Убрать принятие дефолта `change-me`, пустых/слабых значений; явно определить поведение startup и 503/401, чтобы ошибочная конфигурация не запускала небезопасный API.
- Развести worker credential и credential пользовательского API; безопасная генерация/ротация, без попадания секрета в argv/logs/reports.
- Исправить non-ASCII token → контролируемый 401/422, не 500; использовать безопасное сравнение после корректной нормализации/валидации.
- Регрессионные тесты: no token, `change-me`, bogus, valid, non-ASCII, token rotation, worker-only permissions; проверить, что worker не может approve.

### 1.3. Public API / browser boundary (S-02, S-03, S-07, S-09)
- Выбрать и задокументировать подходящую **локальному single-user приложению** схему сессии/auth, не раскрывающую bearer secret в URL; обеспечить совместимость UI и CLI с явно описанным onboarding. Не считать `127.0.0.1` достаточной защитой.
- Применить auth ко всем чувствительным public endpoints, в том числе GET данных и mutation; `TrustedHost`, проверка `Origin`/`Sec-Fetch-Site` и CSRF для state-changing запросов. Отдельно проверить multipart, bodyless POST и artifact content.
- Ввести project-scope проверки для обращений по UUID, где сейчас они отсутствуют; запретить cross-project approvals/audio/exports/jobs. Без новых ролей/миграций, если не согласовано.
- Тесты: no auth 401, invalid auth 401, evil Host 400, evil Origin 403, valid same-origin UI PASS, cross-project 403/404, worker token ≠ user token, bodyless POST не изменяет данные.

### 1.4. Single GPU prompt invariant (M-02)
- До выдачи GPU claim проверять **реальное** состояние ComfyUI (`/queue`, `/history`) и привязку `prompt_id ↔ job_id ↔ attempt_id ↔ worker/lease`; не полагаться только на `jobs.status`.
- Если ComfyUI недоступен, state unknown, есть чужой/неидентифицированный running prompt, lease expired при живом prompt или reconciliation не завершён — **deny claim + диагностируемый код**, а не fail-open.
- Ввести single-host mutex/singleton worker и согласовать атомарность с DB claim. Не допускать race между двумя воркерами; отсутствие `/queue` ответа не считать пустой очередью.
- Не использовать глобальный `/interrupt` без строгой проверки ownership. На этом этапе не внедрять полноценный cancel (это Этап 2); обеспечить только безопасную блокировку и read-only reconciliation.
- CPU-only тесты с mock ComfyUI: empty queue, own prompt, foreign prompt, network timeout, stale lease, concurrent claims, worker restart, prompt present in history, malformed response. Инвариант: **максимум один фактически отправленный `/prompt`**, при неизвестном состоянии — ноль новых.

### 1.5. Однозначный выбор шотов в сериях (U-06)
- Перестать резолвить `shot_orders` глобально только по `sequence_no` при нескольких сценах. Предпочтительно явный `shot_id`; при совместимости старого контракта неоднозначность должна давать 422 с понятной ошибкой.
- Дубликаты/несуществующие/cross-project IDs → 422/404, без `IntegrityError`/500; UI показывает сцену и шот, а не один номер.
- Тест на Horse с повторяющимися sequence 1…7, duplicate `[1,1]`, конкурентное создание run; никакого GPU.

### 1.6. Приёмка и STOP этапа 1
**Обязательные условия PASS:**
- Актуальный backup и restore-check подтверждены; baseline/approved integrity не ухудшились.
- `change-me` не принимается, worker API fail-closed; UI/CLI авторизуются, неавторизованный и чужой проект не доступны.
- ComfyUI busy/unknown/lease-expired не допускает новый prompt; concurrency test доказывает singleton.
- Мультисценовая серия выбирает правильные shot IDs; неоднозначность/дубликаты → 4xx, не 500.
- Backend 360+ baseline, root 104+ baseline, UI 10+ baseline, build — PASS; все новые targeted tests PASS; тесты в изоляции, никаких production записей.
- Документирован `GET /api/version` (или эквивалент) и проверена версия живого backend после безопасного restart, если он разрешён.
- Нет GPU запусков, cleanup, миграций, push/merge и правок approved assets.

**Отчёт:** `docs/REPORTS/WP_MARY_STUDIO_STAGE_1_SECURITY_REPORT.md`: findings → changes → evidence → tests → integrity → residual risks → PASS/FAIL → STOP.  
**GATE 1:** TRAE останавливается и спрашивает человека: **«Этап 1 принят? Разрешаете GO STAGE 2?»** До положительного ответа ничего из Этапа 2 не делать.

---

## 2. ЭТАП 2 — WORKER RELIABILITY, MEMORY SAFETY & REPRODUCIBILITY

**Статус:** **ЗАБЛОКИРОВАН**, пока Этап 1 не завершён и человек явно не сообщил `GO STAGE 2`. **GPU: запрещён**, если отдельно не разрешён.  
**Цель:** обеспечить восстановление после сбоев, корректную отмену, телеметрию и воспроизводимость одиночного и серийного рендера.

### 2.1. Memory/swap telemetry & admission (M-01, M-05, M-07, M-08, M-09)
- Реализовать устойчивые probes: available, memory pressure, swap used/free/total, swap delta, thermal, power/LPM; явное состояние unknown при сбое probe.
- Разделить admission, mid-render observation, post-render cooldown. Не выдавать новое разрешение только потому, что `touch()` вернул `rendering`.
- Пороги из аудита (preview available ≥6,5 GiB, full ≥8 GiB, swap free ≥1,5 GiB; L1/L2/L3) — **предварительная гипотеза**, не считать валидированными без replay/измерений. Сделать конфигурируемыми, с безопасными defaults, hysteresis и документированными единицами.
- На pressure 4 не выполнять автоматический SIGKILL; при critical блокировать новые claims, фиксировать alert и recovery state. Любой abort текущего prompt — только при согласованной безопасной политике, ownership и корректном terminal state.
- Записывать в attempt/job telemetry min_available, max_pressure, swap_start/peak/end, cooldown, trigger reason; не менять исторические записи. Проверить поведение при отсутствии данных sysctl.
- Тестировать на **recorded telemetry 03R** (peak 16655 MB, min available 1777 MB, pressure 4, swap 9.7 GiB) и synthetic sequences: короткий spike, sustained critical, missing samples, post-job recovery, simultaneous non-GPU load.

### 2.2. Job lifecycle, cancel/retry/reaper (A-01, M-04, A-11)
- Спроектировать явные переходы pending → leased → running → completed/failed/cancelled и lease-expired reconciliation. Не считать `lease_expired` безопасным основанием для retry, пока ComfyUI prompt не завершён/остановлен.
- Добавить безопасные cancel pending/running и retry/recovery API с project-scope/auth и идемпотентностью. Heartbeat/status должны передавать cancel signal, worker должен его обрабатывать.
- `/interrupt` — только при доказанном ownership конкретного prompt; если API ComfyUI глобально прерывает любой prompt, при неопределённости **не вызывать** и возвращать ручной recovery-required.
- Terminal job/attempt должны быть согласованы; исключить вечный `running` attempt и вечный UI polling; добавить ограниченный reaper/repair loop с журналированием и no-double-render invariant.
- CPU-only fault injection: worker killed after `/prompt`, lease timeout, lost heartbeat, claim failure, network split, cancel twice, cancel vs complete race, retry vs claim race, corrupted pending job. Проверять DB state и mock ComfyUI history.

### 2.3. Series reliability & immutable render inputs (A-02, M-03, A-03, V-08)
- Общий builder payload для ручного render и series_next: actual prompt text/hash, revision id/version, start image SHA, origin/target/source IDs, model/workflow version, seed, fps/frames/preset, user-specified settings.
- Snapshot immutable при queue; claim читает snapshot, не текущую ревизию. Для legacy jobs явный compatibility path с маркировкой неполного provenance.
- Исправить deadlock `series_next=running` + pending job после неуспешного claim: bounded retry/backoff, информативный terminal/error status, отсутствие нового job при повторе.
- Отвергать `missing_prompt` до создания job; seed `0` валиден; обеспечить idempotency на повторных запросах.
- Тесты: изменение промпта между queue/claim, concurrent series next, pending claim failure, seed 0/max/invalid, stale artifact SHA, same-idempotency-key/different-payload, cross-project, legacy jobs.

### 2.4. API/UI operational visibility
- Показывать queue/job status, lease expiry, error_code, cancel/retry только в допустимых состояниях; отдельно `recovery_required`/unknown ComfyUI.
- В UI различать «серия остановится после текущего» и «прервать текущий prompt»; опасные операции с подтверждением.
- Показать thermal/memory/swap peaks и actual render parameters; не утверждать, что `cfg_scale` влияет на distilled pipeline (по аудиту это no-op).
- Добавить тесты polling/abort и ошибочных состояний без GPU.

### 2.5. Приёмка и STOP этапа 2
**Обязательные условия PASS:**
- Recorded 03R telemetry приводит к правильному watch/high/critical и блокировке новых claims; текущий prompt не убивается по одному pressure level.
- Lease expiry/restart/cancel/retry/unknown ComfyUI не создают второй prompt и не оставляют вечный running attempt; crash-recovery подтверждён fault injection.
- Серийный job фиксирует immutable prompt+seed+provenance; ошибка claim не вызывает deadlock; UI показывает recoverable status.
- Все targeted + full backend/root/UI/build tests PASS; snapshot production approved/data неизменён; security Этапа 1 не регрессировала.
- Ни одного реального GPU запуска без отдельного разрешения. Если live acceptance невозможен без GPU, отметить `NOT VERIFIED`, **не выдавать безусловный GO на GPU**.

**Отчёт:** `docs/REPORTS/WP_MARY_STUDIO_STAGE_2_RELIABILITY_REPORT.md`.  
**GATE 2:** TRAE останавливается и спрашивает: **«Этап 2 принят? Разрешаете GO STAGE 3?»** Переход только после явного ответа человека.

---

## 3. ЭТАП 3 — PRODUCT COMPLETION, E2E & STRUCTURAL VIDEO CONTINUATION

**Статус:** **ЗАБЛОКИРОВАН**, пока Этап 2 не завершён и человек явно не сообщил `GO STAGE 3`. Наличие GO STAGE 3 **не разрешает GPU автоматически**.  
**Цель:** завершить сквозной UI-путь, исправить экспорт и выбрать технически обоснованный метод продолжения видео.

### 3.1. Project/character/shot/prompt lifecycle (U-01, U-02, U-03, U-04, P-05)
- API+UI для создания/редактирования проектов, персонажей, сцен/шотов и версий промптов; duration/fps/preset — явные поля, без скрытых 73 frames.
- Промпт/версия, keyframe provenance, статус шота, валидация render-ready; корректные empty/loading/error states.
- Существующие проекты, ID и approvals должны продолжить работать; без автоматического backfill.

### 3.2. UX and job management (U-05, U-07…U-20, U-25, U-28)
- Queue/history, понятные ошибки, ErrorBoundary, AbortController/timeout, ссылки на jobs, состояние pause/failed/lease-expired, корректная привязка continuation metrics к attempt_id.
- Отображение preset/seed/thermal/swap/provenance, approved_at; confirm для reject/replace approved.
- Выбор сцен и shot IDs в серии без неоднозначности; удобство и accessibility, без избыточного редизайна.

### 3.3. Export/assembly/audio & data security (P-01, P-02, U-21, U-22, S-04…S-06, A-04, A-08…A-14)
- Поддержка 24/30 fps и сохранения source FPS по явной политике; trim/order/progress, выбор проектного аудиотрека, корректная A/V синхронизация; экспорт master как artifact без изменения исходного master.
- Асинхронные/ограниченные postprocess tasks, streaming uploads, MIME/nosniff, limits для изображений, project-scope audio, запрет approval experimental mouth preview, approve/reject concurrency.
- Backup scripts и repeatable isolated restore-check; безопасная диагностика 197 missing audio без удаления.

### 3.4. E2E and maintainability (U-29, T-01…T-06)
- Добавить Playwright smoke **только на изолированном тестовом проекте/DB/storage** и mock worker: create project → scene → shot → prompt → keyframe → simulated render → review/approve → export. Не инициировать реальную модель.
- Ввести минимальный lint/format/typecheck/coverage/CI в доступных пределах; не блокировать stage на косметике, но явно фиксировать пробелы.
- Обновить README/AGENTS/ROADMAP/DECISIONS/Open Questions по фактически реализованным возможностям.

### 3.5. Video continuation feasibility → implementation gate (V-01…V-11)
- **Сначала CPU-only feasibility review** True Extend (`ExtendDistilledPipeline.extend_from_video`, carry 25 frames) против multi-image/end-frame conditioning; проверить реальную совместимость node/adapter/worker/workflow, audio tokens, модели, лицензии и оценку памяти на 18 GiB. Отдельно описать rollback, provenance и отсутствие гарантий camera lock.
- Перенести drift-метрики в воспроизводимый модуль: истинный seam frame0, centroid/bbox/area/border, confidence/limitations при обрезанном объекте; двусторонние пороги и визуальная приёмка. Сохранять метрики с версией алгоритма.
- Представить человеку сравнительную таблицу **и остановиться для выбора архитектуры**. Не реализовывать сразу два варианта и не запускать v4 prompt-only.
- После отдельного одобрения выбранного подхода: реализовать code-only интеграцию, CPU/mock tests, проверить модельную совместимость и memory budget. **Один GPU preview** допускается только после отдельного явного разрешения с точными shot/keyframe/seed/preset/frames/fps, безопасного preflight и сохранности assets; никаких автоматических retries или full renders.
- Полный 193/241-frame continuation остаётся **NO-GO**, пока новый preview не прошёл framing/identity/A-V/human acceptance и отдельное разрешение человека.

### 3.6. Приёмка и STOP этапа 3
**Обязательные условия PASS:**
- Полный пользовательский путь проходит в изолированном E2E без CLI и без GPU; старые проекты/approved не повреждены.
- 24/30 fps export и audio handling проверены CPU fixtures; UI показывает историю, параметры, ошибки и recoverability.
- Безопасность/очередь/память из этапов 1–2 остаются PASS; restore-check актуален.
- Continuation: документирована архитектура, ограничения и результаты code-only тестов. Если GPU preview не был отдельно разрешён, статус качества видео — `NOT VERIFIED`, а не PASS; production GO не выдавать.
- Все результаты, неразрешённые риски и рекомендации подтверждены артефактами тестов и ссылками на код.

**Отчёт:** `docs/REPORTS/WP_MARY_STUDIO_STAGE_3_PRODUCT_REPORT.md`.  
**Финальный STOP:** представить матрицу GO/NO-GO по режимам (локальный CPU workflow, single preview, unattended series, full continuation, remote/multi-user). Не делать merge, cleanup или full render без отдельного решения.

---

## 4. Стандарт итогового отчёта каждого этапа

1. Stage ID, date/time, branch, HEAD, git status, working-tree delta.
2. Scope: завершено / отложено / не проверено. ID findings аудита.
3. Changed files + точные API contracts и compatibility impact.
4. Evidence: команды, результаты, тесты, mock vs live, скриншоты при необходимости.
5. Security and safety invariants; failure injection; production DB/storage/approved integrity.
6. New risks, regressions, blockers, open decisions.
7. Acceptance checklist по каждому пункту с PASS/FAIL/NOT VERIFIED.
8. Explicit recommendation `GO` или `NO-GO` **только как предложение**, не как разрешение TRAE.
9. Строка **`STOP — awaiting human approval for next stage`**.

## 5. Точные правила перехода

- **Stage 1 → Stage 2:** только после отчёта Stage 1, всех обязательных PASS, отсутствия критических регрессий и явного сообщения пользователя `GO STAGE 2`.
- **Stage 2 → Stage 3:** только после отчёта Stage 2, всех обязательных PASS, отсутствия критических регрессий и явного сообщения пользователя `GO STAGE 3`.
- Если есть FAIL или NOT VERIFIED по обязательному safety-критерию — **STOP**, устранить в текущем этапе только после согласования; не переходить дальше.
- **GO STAGE N ≠ разрешение на GPU, миграции, production DB writes, cleanup, merge, push или approval**. Для этих действий требуется отдельное точное разрешение.
- По умолчанию агент приступает **только к ЭТАПУ 1**. Нельзя выполнять подготовительные правки Stage 2/3 под видом рефакторинга Stage 1. Общие зависимости допускаются только в минимальном объёме, если они строго необходимы для текущего этапа и явно отражены в отчёте.

**Первая команда агенту:** `Начни ЭТАП 1. Прежде чем менять что-либо, выполни preflight и проверь наличие актуального восстановимого backup. Если для создания backup или перезапуска сервисов требуется разрешение — остановись и запроси его. Этапы 2 и 3 не начинать.`
