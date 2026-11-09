# WP-MARY-STUDIO-STAGE-3 — PRODUCT COMPLETION, E2E & CONTINUATION GATE

> **Stage:** 3 (CPU-only, разрешён после Stage 1/2 acceptance).
> **Дата:** 2026-11-09, 17:00–18:10 Europe/Warsaw.
> **Ветка:** `fix/wp-stabilize-02-test-isolation`; **HEAD:** `c7acd02`
> (`c7acd02b4f09ce48d87533aa023c21e925813167`).
> **Режим:** ComfyUI/MLX/GPU не запускались; миграции, production DB/storage
> writes, cleanup, approve/reject, push/merge не выполнялись.
> **Статус:** CPU-часть Stage 3 выполнена; continuation implementation **не
> начиналась** — нужен выбор архитектуры. **STOP.**

---

## 1. Git, HEAD и рабочее дерево

| Параметр | Значение |
|---|---|
| HEAD | `c7acd02`; merge не выполнялся |
| Ветка | `fix/wp-stabilize-02-test-isolation` |
| Tracked modified | 60 (включая 2 pre-existing dirty) |
| Pre-existing dirty hashes | `preflight.py` `9469d33f…`; `set_shot_prompts.py` `380ee4d7…` — **не изменились** |
| Новые файлы Stage 3 | `backend/app/audio_diagnostics.py`, `backend/app/continuation_metrics.py`, `backend/tests/test_stage3_lifecycle.py`, `test_stage3_e2e.py`, `test_continuation_metrics.py`, `ui/src/pages/ProjectsPage.tsx`, `JobsPage.tsx`, `ui/src/components/ErrorBoundary.tsx`, `docs/STAGE_3_E2E.md`, `docs/REPORTS/WP_MARY_STUDIO_STAGE_3_CONTINUATION_FEASIBILITY.md` |
| Stage 1/2 commit manifest | `docs/REPORTS/STAGE_1_2_COMMIT_MANIFEST.md` |
| Коммиты / push / merge | **не выполнялись** |

Pre-existing dirty/untracked assets не перезаписывались. Stage 1/2 файлы
перечислены для отдельного согласования; Stage 3 добавляет правки в часть общих
файлов, поэтому чистый Stage 1/2-only commit требует частичного staging.

---

## 2. Scope

| Пункт | Findings | Статус |
|---|---|---|
| 3.1 Project/character/shot/prompt lifecycle | U-01…U-04, P-05 | **PASS (API+UI)**; delete/reorder не добавлялись |
| 3.2 UX/job management | U-05, U-07…U-20, U-25, U-28 | **PASS (build/typecheck)**; browser E2E NOT VERIFIED |
| 3.3 Export/audio/data security | P-01/P-02, U-21/U-22, S-04…S-06, A-04, A-08…A-14 | **PASS (CPU)**; trim UI/project-audio legacy scope — gaps |
| 3.4 E2E/maintainability | U-29, T-01…T-06 | **PASS (API E2E + Makefile)**; Playwright/browser, lint/coverage/CI NOT VERIFIED |
| 3.5 Continuation feasibility | V-01…V-11 | **Feasibility + metrics PASS; architecture choice open; implementation/GPU NOT VERIFIED** |
| 3.6 Acceptance/STOP | — | **CPU PASS with gaps; no production GO** |

**Не делалось:** True Extend/multi-image node/workflow, GPU preview, full
continuation, automatic retries, migrations, cleanup, push/merge, approve/reject,
real production project writes.

---

## 3. Изменённые файлы и контракты

### 3.1. Lifecycle API

| Контракт | Изменение |
|---|---|
| `POST /api/projects` | создать проект (`title`, `status`); auth |
| `PATCH /api/projects/{id}` | переименовать/сменить статус |
| `POST /api/projects/{id}/characters` | создать персонажа (slug уникален в проекте) |
| `PATCH /api/characters/{id}` | имя/slug/kind/description/status |
| `PATCH /api/scenes/{id}` | sequence/title/episode |
| `PATCH /api/shots/{id}` | sequence/frames/fps; явные поля, без скрытого 73 |
| `GET/POST /api/shots/{id}/prompts` | версии motion-промпта; пустой → 422; current revision |
| `ShotDetail` | `prompt_revisions`, `current_prompt`, `render_ready`, `render_blockers` (`missing_prompt`/`missing_start_frame`) |
| БД/миграции | **не менялись**; backfill нет |

### 3.2. Export/security

| Контракт | Изменение |
|---|---|
| `ExportCreate.fps_policy` | `24`/`30`/`source`; source = `native_fps` первого клипа, fallback 24 |
| Export metadata | `fps`, `fps_policy`, `source_fps`; source MP4 неизменны |
| Response headers | `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer` |
| approve/reject | row lock шота; experimental mouth (`mode`/`engine`) → 409 `experimental_cannot_be_approved` |
| diagnostics | `python -m app.audio_diagnostics` read-only: 198 audio, 197 missing, 18 924 412 B |

### 3.3. UI

- `#/projects` — создание/переименование проектов; `#/characters` — создание;
  карточка — редактирование; `#/shots` — сцены, кадры/FPS, шоты; `#/shots/{id}` —
  параметры, prompt v1/v2, render-ready, review; `#/jobs` — очередь/история;
  `#/exports` — 24/30/source, аудио проекта/файл.
- `ErrorBoundary`; глобальный 15 s timeout; confirm для reject/replace approved;
  Stage 2 cancel/retry/recovery сохранены.

### 3.4. Continuation

- `backend/app/continuation_metrics.py` (`seam_mask_v1`): true seam last source
  frame ↔ frame 0, area/centroid/center offset/bbox/border/mean/max diff,
  confidence/limitations, configurable thresholds, `visual_acceptance_required`.
- Feasibility report: `docs/REPORTS/WP_MARY_STUDIO_STAGE_3_CONTINUATION_FEASIBILITY.md`.
- **No node/workflow/worker implementation**; architecture A/B/C not chosen.

---

## 4. Evidence

| Проверка | Результат |
|---|---|
| Backend | **399 passed**, 2 warnings, 48.84 s |
| Root | **124 passed** |
| UI | **14 passed** |
| UI build | **PASS**, 406.22 kB JS / 15.08 kB CSS |
| `make verify` | compile + backend/root/UI + `tsc --noEmit` PASS |
| Alembic | `0011`; **No new upgrade operations detected** |
| API E2E | `test_stage3_e2e.py` PASS: prompt → keyframe → mock worker → approve → export 30/source |
| Seam metrics | 5 tests PASS (identical/shifted/border/size mismatch/thresholds) |
| Live `GET /api/version` | new `started_at=2026-11-09T16:57:56…`, `build_sha=c7acd02…` |
| Live auth/headers | no-auth 401; token 200; jobs 200; nosniff/DENY/no-referrer |
| Live UI/proxy | UI 200; Vite proxy `/api/version` 200 |
| Production counts | 6 projects / 68 shots / 94 jobs / 167 attempts / 363 artifacts / 18 573 events / 44 approved refs / 22 approved attempts / 0 active / 0 running — **unchanged** |
| ComfyUI port 8188 | **stopped** |

**Live CPU-only restart:** used targeted `./mary.sh backend` + `./mary.sh frontend`
after stopping only backend/frontend PIDs; **общий `mary.sh start` не вызывался**.
ComfyUI/MLX/GPU не запускались.

---

## 5. Security/safety invariants

1. Stage 1 auth/scope и Stage 2 memory/lease guards не ослаблены; full backend
   tests PASS.
2. Lifecycle/export/review endpoints защищены auth; project-scope проверки
   сохранены.
3. Approve/reject сериализованы row lock; experimental mouth preview нельзя
   утвердить; reject остаётся доступен.
4. Export читает исходные blobs, пишет новый artifact; source sha/bytes не
   меняются; E2E это проверяет.
5. Нет миграций, production writes, cleanup, approve/reject, push/merge.
6. Continuation metrics — только рекомендация для человека, не auto-approve.
7. Нет GPU/ComfyUI запусков; случайный Stage 2 ComfyUI start остаётся
   задокументированным исключением, не переписывался.

---

## 6. Failure injection / tests

- lifecycle: create/update project/character/scene/shot/prompt, empty prompt,
  duplicate slug, cross-project scope.
- export: 24 default regression, 30/source via E2E, audio fixture.
- review: preview guard, experimental mouth guard, row lock, reject/replace
  confirmation (UI).
- queue: Stage 2 lease/cancel/retry/reaper tests still PASS.
- metrics: identical/global/border/size mismatch/thresholds.
- Level: **CPU/mock**; no real ComfyUI/GPU.

---

## 7. Risks, regressions, open decisions

| Риск | Статус | Комментарий |
|---|---|---|
| Browser E2E (Playwright) | **NOT VERIFIED** | Playwright/Chromium not installed; no new dependency approved. Exact plan — `docs/STAGE_3_E2E.md`. |
| UI forms browser behavior | **NOT VERIFIED** | build/tsc/pure tests PASS; no DOM run |
| Continuation architecture | **OPEN** | True Extend vs multi-image/end-frame; need human choice before code |
| GPU preview/quality | **NOT VERIFIED** | no GPU; full continuation NO-GO |
| Per-shot preset | **gap** | preset remains worker-global; shown in attempt provenance, not stored per shot |
| Project audio scope | **partial** | unscoped legacy audio allowed; 197 missing not restored |
| Export `source` mixed FPS | **gap** | uses first clip's native_fps; mixed 24/30 not rejected/normalized |
| Trim/order UI | **partial** | API trim/order exists; UI has no trim editor/drag reorder |
| Lint/coverage/CI | **gap** | Makefile verify; no ESLint/ruff/coverage/CI provider |
| Browser accessibility | **partial** | labels/confirmations added; no axe/browser audit |
| Production GO | **not issued** | CPU only; single preview/series/full continuation require separate decisions |

**Регрессии:** full backend/root/UI/build PASS; alembic no new ops; production
counts/approved/missing unchanged; ComfyUI stopped.

---

## 8. Acceptance matrix

| Критерий Stage 3 | Статус |
|---|---|
| Полный пользовательский путь в изолированном E2E без CLI/GPU | **PASS (API E2E)**; browser **NOT VERIFIED** |
| Старые проекты/approved не повреждены | **PASS** |
| 24/30 fps export + audio CPU fixtures | **PASS** |
| UI history/params/errors/recoverability | **PASS (build/tsc)**; browser NOT VERIFIED |
| Security/queue/memory Stage 1–2 остаются PASS | **PASS** |
| Restore-check актуален | **PASS** (Stage 1 backup; counts unchanged) |
| Continuation architecture/limitations documented | **PASS** |
| Continuation code-only tests | **PASS** (metrics); implementation not started |
| Continuation quality/GPU | **NOT VERIFIED** |
| Production GO | **NO-GO** |

### GO/NO-GO by mode

| Режим | Решение |
|---|---|
| Локальный CPU workflow (create→prompt→mock render→review→export) | **GO (CPU, с оговорками browser E2E/lint)** |
| Single GPU preview | **NO-GO** до выбора архитектуры + отдельного точного GPU GO |
| Unattended series | **NO-GO** (live worker/ComfyUI recovery NOT VERIFIED) |
| Full 193/241-frame continuation | **NO-GO** |
| Remote/multi-user | **NO-GO** (single-user token model) |

---

## 9. Recommendation and required decision

- **Stage 3 CPU scope: PASS with explicit gaps.** Lifecycle, job history, export
  FPS/audio, security guards, API E2E and continuation metrics are implemented and
  verified on CPU.
- **Do not merge/cleanup/full render.** No commit/push/merge was made.
- **Decision 1 — continuation architecture:** choose **A (True Extend)**,
  **B (multi-image/end-frame)**, or **C (stop continuation)**. Comparison:
  `docs/REPORTS/WP_MARY_STUDIO_STAGE_3_CONTINUATION_FEASIBILITY.md`.
- **Decision 2 — browser E2E dependency:** if Playwright/Chromium installation is
  approved, run the isolated smoke described in `docs/STAGE_3_E2E.md`.
- **Decision 3 — live GPU acceptance:** only a separate explicit GO with exact
  shot/keyframe/seed/preset/frames/fps, safe preflight and one preview; no
  automatic retries/full renders.
- Stage 1/2 commit file list: `docs/REPORTS/STAGE_1_2_COMMIT_MANIFEST.md`.

**STOP — awaiting human architecture choice and separate live-GPU approval.**
