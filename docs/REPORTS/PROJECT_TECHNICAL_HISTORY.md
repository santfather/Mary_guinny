# Mary Studio — Technical History & Engineering Decisions

> **Составлено:** 2026-12-01 по существующим отчётам, Git history и проверке кода.
> **Ветка проверки:** `feature/wp-ltx-accel-06`, HEAD `443aef3`.
> **Область:** техническая история Mary Studio; отчёты охватывают период
> 2026-10-26 — 2026-12-01. Исходные отчёты не изменялись.
>
> **Дополнено 2026-12-26:** раздел «Декабрь 2026» в конце. Остальной текст описывает
> состояние на 2026-12-01 и не переписывался: дефолты и модели с тех пор изменились.
>
> **Статусы, используемые в документе:**
> **VERIFIED** — подтверждено измерением/тестом; **IMPLEMENTED** — код есть, но
> это не обязательно production default; **EXPERIMENTAL** — opt-in/качество не
> утверждено; **REJECTED** — проверено и отклонено; **NOT TESTED** — не проверялось;
> **DEFERRED** — отложено; **SUPERSEDED** — вывод заменён более поздними данными;
> **BLOCKED** — не выполнено из-за ограничения; **COMPLETED/PARTIAL** — статус
> work package.

## 1. Executive Summary

Mary Studio — локальная система производства видео: проекты, персонажи, сцены,
шоты, референсы, композиции, стартовые кадры, очередь рендера, ревью попыток,
экспорт и вспомогательные инструменты. Историческая архитектура (v1.3) закреплена
в [ARCHITECTURE.md](../ARCHITECTURE.md); фактические изменения и исключения —
в [DECISIONS.md](../DECISIONS.md) (30 разделов §4.1–§4.30).

Проект прошёл четыре крупных этапа:

1. **Основание (2026-10-26):** legacy pipeline и workflow, git baseline, FastAPI,
   PostgreSQL/Alembic, библиотека персонажей/референсов, сцены/шоты, композиции,
   keyframe, очередь и worker-протокол.
2. **Продуктовое расширение (2026-10-29 — 2026-11-05):** серия «Ночной тыгыдык»,
   реальный LTX-worker, series runs, пресеты, thermal-защита, голос/анимация рта,
   экспорт, production plans, ревью попыток.
3. **Стабилизация и remediation (2026-11-05 — 2026-11-11):** test isolation,
   безопасная очистка, Stage 1 security, Stage 2 reliability/memory, Stage 3
   product completion, Stage 4 quality/performance, Stage 5 acceptance,
   Stage 6F Quick Generate.
4. **LTX-2.3 MLX оптимизация (2026-11-09 по отчётам; коммиты 2026-12-01):**
   FAST-01 → MEM-02 → EXEC-03 → UPSTREAM-04 → COMPUTE-05 → ACCEL-06. Главный
   подтверждённый выигрыш — BF16 attention/FFN: **15–17%** на 97f. Production
   default при этом не переключён.

Главные проверенные результаты:

| Результат | Значение | Статус |
|---|---:|---|
| SAFE 8+3, FP32 Direct, 97f | 424.3 s controlled | VERIFIED historical control |
| SAFE 8+3, FP32 ComfyUI, 97f | 425.7 s controlled | VERIFIED historical control |
| SAFE 8+3, BF16 Direct, 97f | 354.1 s (COMPUTE-05); 348.4 s clean (ACCEL-06) | EXPERIMENTAL |
| SAFE 8+3, BF16 ComfyUI, 97f | 360.7 s (COMPUTE-05, не clean-rerun) | EXPERIMENTAL |
| BF16 Stage 2 | 180.1 s (COMPUTE-05); 175.8 s clean | EXPERIMENTAL |
| FAST 8+2, 97f | 330.2 s | REJECTED по качеству |
| FP16, 97f | 577.7 s, +4.48 GB swap | REJECTED |
| Target <350 s при сохранении SAFE | не достигнут | NO-GO |
| Backend / root / UI tests (последний прогон) | 416 / 138 / 14 | VERIFIED at COMPUTE-05 |
| Browser E2E Stage 5 + 6F | 2 passed | VERIFIED |

**Текущее состояние:** рабочая ветка `feature/wp-ltx-accel-06`, HEAD `443aef3`;
production defaults не переключены; `baseline` остаётся default, `safe` и `bf16` —
opt-in. Production DB в проверенном окружении на `0011_mouth_calibrations`, при
этом Alembic head — `0012_quick_generations` (не применена). Production readiness
не считается доказанной: нужны human review BF16, чистый ComfyUI BF16 прогон и
повторная проверка после remediation.

## 2. Project Overview

Mary Studio — не «ещё один inference backend», а локальный production-слой вокруг
уже проверенного ComfyUI/LTX workflow. Основные компоненты:

| Компонент | Назначение | Фактическое состояние |
|---|---|---|
| `backend/app` | FastAPI, SQLAlchemy 2, Alembic, auth/project scope, lifecycle, export, continuation, quick generation | Активен; 36 API-модулей, миграции до `0012` в коде |
| PostgreSQL | Проекты, персонажи, сцены, шоты, референсы, композиции, jobs, attempts, artifacts, events, series, production plans, quick generations | Production DB read-only: `0011`; `0012` — head, не применена |
| `ui/src` | React 19 + TypeScript + Vite: проекты, персонажи, библиотека, шоты, jobs, attempts, exports, plan, series, quick generate | Активен; 11 страниц |
| `worker/` | LTX worker, heartbeat/lease/recovery, thermal guard, memory admission, render profiles/metrics, fake worker | Активен; реальный GPU worker не запускался в docs-WP |
| ComfyUI + custom node | Фактический LTX executor; `LTX2MLXGenerate`, model loader | ComfyUI 0.47.0; custom node 0.2.1 + runtime patch |
| MLX / LTX | `ltx-pipelines-mlx`/`ltx-core-mlx` 0.18.0, MLX 0.32.5, q4 int4/g64 | Установлено; GPU остановлен |
| Storage | Content-addressed blobs, immutable artifacts | Активен; схема S12 |
| Docs | Architecture, decisions, roadmap, reports, audits, proposals | Отчёты — исторические; часть верхнеуровневых docs устарела |

Фактический путь рендера:

```text
React UI
  → FastAPI (project scope, job/render gate)
  → PostgreSQL queue (lease, heartbeat, reaper)
  → worker claim
  → ComfyUI /prompt (LTX2MLXModelLoader + LTX2MLXGenerate)
  → MLX DistilledPipeline (Gemma → 48 transformer blocks → VAE)
  → ComfyUI /history + /view
  → ffprobe → artifact (sha256) → complete
  → UI review/approve → export
```

Ключевая архитектурная граница: **Mary Studio управляет проектом, очередью,
провенансом и ревью; ComfyUI/MLX считает видео.** Второй backend, собственная
очередь GPU или новый storage layer не создавались.

## 3. Historical Timeline

Даты — из отчётов, заголовков и Git. Для LTX-отчётов есть расхождение: отчёты
датированы **2026-11-09**, а коммиты `9fbd4fc…443aef3` — **2026-12-01** (см. §14).

| Период | Событие | Источник |
|---|---|---|
| 2026-10-24 | Утверждена архитектура v1.3; MVP = один воспроизводимый шот | [ARCHITECTURE.md](../ARCHITECTURE.md) |
| 2026-10-26 | Legacy baseline, git, WP-00/00A/00B/00C, WP-01–WP-06: API, схема, storage, UI, composer, queue | Git `4da8c54`, `76cccfe`, `1ab726f`, `4f4826a`, `8e2551f`, `a47f60d`, `2574fb8`, `39c753d`; AGENTS §8 |
| 2026-10-29 | NLB import/preflight, LTX adapter, real worker, series runs, prompt overrides, series UI | `1fc1b80`, `4b13fb0`, `f6c5c7a`, `18d3590`, `c94554f` |
| 2026-11-04 | WP-M1–M8 + WP-THERMAL-02; voice/viseme/Pillow experiments | `e3c391b`; отчёты Voice/Thermal |
| 2026-11-05 | Stabilize-01/02/02A, cleanup dry-run/exec, acceptance, UI fix, Voice-02/03/04/06 | Git `566cc3e`…`dc3ec0e` |
| 2026-11-07/08 | Render performance audit; backup/restore and production readiness | `2c2fbe6`, `8fd564e` |
| 2026-11-08 | Nine Lives Reboot report | [WP_NINE_LIVES_REBOOT_REPORT.md](WP_NINE_LIVES_REBOOT_REPORT.md) |
| 2026-11-09 | Video continuation 01/02/02A–C/03/03R; Stage 1–3 | Git `c7acd02`, `3692370` |
| 2026-11-09 | Reports for Stage 4 Quality/Performance, Stage 5 Acceptance, Stage 6F Quick Generate | Reports only; commits on 2026-11-11 |
| 2026-11-09 | LTX FAST/MEM/EXEC/UPSTREAM/COMPUTE/ACCEL reports (даты документов) | `WP_LTX_*` |
| 2026-11-11 | Commits: Stage 4–5 checkpoint `54d95d7`; Quick Generate `057a627` | [CHECKPOINT_11](WP_MARY_STUDIO_CHECKPOINT_11_REPORT.md); Git |
| 2026-12-01 | Фактические коммиты LTX: profiles, runtime patch, EXEC/UPSTREAM docs, BF16 | `9fbd4fc`…`443aef3` |
| 2026-12-01 | WP-LTX-PRODUCTION-08: memory lifecycle, BF16 A/B, 448×832 preview; no production default/code change | [report](WP_LTX_PRODUCTION_08_REPORT.md) |

### 3.1. Foundation: от pipeline к Mary Studio

Исходная проблема: LTX workflow существовал, но не было управляемого жизненного
цикла «проект → шот → стартовый кадр → очередь → рендер → ревью → экспорт».
Архитектура v1.3 зафиксировала локальную систему, PostgreSQL, один тяжёлый render
job на Mac, immutable artifacts и human-only approve.

Реализовано: FastAPI-скелет и core schema; библиотека персонажей/референсов;
content-addressed storage и legacy import; composition/keyframe; очередь с lease
и worker token; real LTX adapter/worker; series import/runs; UI-страницы. Основные
решения закреплены в [DECISIONS.md](../DECISIONS.md) §4.1–§4.7.

### 3.2. Nine Lives Band

Серия «Ночной тыгыдык» стала первым реальным production-кейсом: 30 шотов,
motion-ревизии, референсы, стартовые кадры, series runs, экспорт. Ключевой
факт: реальные MP4 — 576×1024, 24 fps, 193 кадра, h264 + aac; калибровка
разрешения зафиксирована в DECISIONS §4.5. Импорт и render manifest —
[MIGRATION-REPORT.md](../MIGRATION-REPORT.md),
[NINE_LIVES_BAND_IMPORT_REPORT.md](../NINE_LIVES_BAND_IMPORT_REPORT.md),
[Nine_Lives_Band_Render_Manifest.json](../Nine_Lives_Band_Render_Manifest.json).

### 3.3. Product features (M1–M8, thermal, voice)

Добавлены review видео-попытки, экспорт вертикального MP4, music timeline и
production plan, recovery после рестарта worker, список/сравнение attempts,
voice/multi-view, render presets, lip-sync interface (без движка), thermal-safe
scheduler. Thermal-03 отдельно проверил Eco GPU acceptance NLB-25 и Thermal
Pause/Resume. Voice-02/03/04/06 — экспериментальная анимация рта; результат
Voice-03 отклонён визуально, Voice-04/06 не утверждены как production lip sync.

### 3.4. Stabilization, audit, continuity

Stabilize-01/02/02A остановили утечку backend-тестов в рабочую БД, ввели
fail-closed test guard и подтвердили целостность artifacts. Полный аудит
[FULL_AUDIT_04](WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md) выявил P0-риски памяти,
fail-open worker token, слабую auth-границу, терминальный `lease_expired`,
отсутствие cancel и проблемы series/continuation. Это стало входом в Stage 1–3.

### 3.5. Video continuation

WP-VIDEO-CONTINUATION-01 выяснил, что установленная библиотека содержит
`ExtendDistilledPipeline`, но custom node не оборачивает Extend/Retake. MVP
продолжения был реализован как video-source + start frame + seam metrics; v1/v2/v3
сравнивались по `seam_ssim`, `figure_area_ratio`, centroid, identity. v3 preview
провалил критерии (`figure_area_ratio` 0.690, centroid 0.241), поэтому final
True Extend — NO-GO; [03R](WP_VIDEO_CONTINUATION_03R_REPORT.md) явно фиксирует
NO-GO для 193/241-frame continuation.

### 3.6. Remediation stages

Stage 1 — auth, backup/restore, project scope, human-only approve, security
headers; Stage 2 — memory/swap admission, cancel/retry/reaper, immutable series
payload; Stage 3 — lifecycle, job UI, export FPS, security headers, E2E CPU,
continuation feasibility. Stage 4 — quality fixes и performance (DB/API queries);
Stage 5 — browser/worker/security acceptance; Stage 6F — Quick Generate.
Ключевые отчёты: [Stage 1](WP_MARY_STUDIO_STAGE_1_SECURITY_REPORT.md),
[Stage 2](WP_MARY_STUDIO_STAGE_2_RELIABILITY_REPORT.md),
[Stage 3](WP_MARY_STUDIO_STAGE_3_PRODUCT_REPORT.md),
[Quality-07](WP_MARY_STUDIO_QUALITY_07_REPORT.md),
[Performance-08](WP_MARY_STUDIO_PERFORMANCE_08_REPORT.md),
[Acceptance-09](WP_MARY_STUDIO_ACCEPTANCE_09_REPORT.md),
[Stage 6F](WP_MARY_STUDIO_STAGE_6F_REPORT.md).

### 3.7. LTX optimization

Отдельная линия работ, не менявшая product-код до COMPUTE-05: FAST-01 обновил
ComfyUI/MLX и ввёл профили; MEM-02 добавил reproducible runtime patch и memory
analysis; EXEC-03 провёл controlled Direct/ComfyUI pair; UPSTREAM-04 проверил
флаги; COMPUTE-05 нашёл BF16 и добавил opt-in profile; ACCEL-06 не нашёл
дополнительного ускорения. Подробно — §8.

## 4. Architecture Evolution

### 4.1. Стадия 1 — workflow + monolith

Сначала был только ComfyUI workflow и legacy pipeline. Mary Studio добавила
FastAPI + PostgreSQL + React, чтобы каждая генерация имела проект, шот,
стартовый кадр, параметры, попытку, artifact и ревью. Это соответствует
исходному MVP: один воспроизводимый шот, а не «чат-оркестратор».

### 4.2. Стадия 2 — immutable data и human review

Ключевые инварианты: approved-референсы и ревизии не перезаписываются; artifact
имеет ровно один источник (`attempt` XOR `composition` XOR `upload/import`);
approved выставляет только человек; стартовый кадр — через `promote-keyframe`.
Схема развивалась миграциями `0001`–`0012`, каждая — отдельный WP.

### 4.3. Стадия 3 — queue/worker/thermal

Очередь — PostgreSQL, один активный render job, lease + heartbeat + reaper.
Worker не запускает второй GPU job; thermal guard и memory admission стоят до
claim. Recovery после рестарта использует `external_id` + `/history` + `/queue`.
Это позволило отделить «management plane» от «GPU plane».

### 4.4. Стадия 4 — product surface

Появились series runs, exports/assembly, production plans, attempts comparison,
voice/viseme, presets, Quick Generate, continuation. UI остался React-монолитом
с отдельными страницами; новых backend-сервисов не добавляли.

### 4.5. Стадия 5 — stabilization и измерения

Stabilize и Stage 1–3 укрепили auth/project scope, test isolation, memory
admission, cancel/retry/reaper и E2E. Stage 4 измерил CPU/DB, а не GPU. LTX-линия
осталась отдельной экспериментальной веткой с runtime patches и benchmark harness.

### 4.6. Границы, которые сознательно не переходили

- Не создавали второй MLX backend: controlled Direct/ComfyUI parity.
- Не добавляли scheduler/queue/storage framework.
- Не включали native MLX worker.
- Не переключали production default на experimental BF16/FAST.
- Не реализовывали True Extend без quality gate.
- Не делали CUDA/custom Metal kernels без profiling evidence.

## 5. Work Package Registry

Ниже — **41 отчётная группа** (54 Markdown-файла, 7 CSV, 2 manifest) и **28 более
ранних unit’ов**, которые документированы в [AGENTS.md](../../AGENTS.md) и
[DECISIONS.md](../DECISIONS.md), но не имеют отдельного REPORT-файла. Один WP с
REPORT+CSV+RECOMMENDATIONS считается одной группой.

### 5.1. Foundation and core platform

| Work package | Период | Подсистема | Итог | Источник |
|---|---|---|---|---|
| WP-00 / 00A / 00B / 00C | 2026-10-26 | Architecture, workflow, git, tests | COMPLETED; git baseline; 15 legacy tests | AGENTS §8; [ARCHITECTURE](../ARCHITECTURE.md) |
| WP-01 | 2026-10-26 | Backend core, PostgreSQL, Alembic | COMPLETED; 11 tables; `/health` | AGENTS §8; `76cccfe` |
| WP-02 | 2026-10-26 | Character library, constraints | COMPLETED; S13–S18 | AGENTS §8; DECISIONS §3 |
| WP-03 | 2026-10-26 | Storage, artifact, legacy import | COMPLETED; content-addressed blobs | AGENTS §8; `4f4826a` |
| WP-04 / 04A | 2026-10-26 | Character/reference UI + shared library | COMPLETED; locations/props unified | AGENTS §8; `8e2551f`, `d189ede` |
| WP-05 / 05A | 2026-10-26 | Scenes/shots/composition/keyframe; visual plans | COMPLETED; `0005_visual_scene_plans` | AGENTS §8; DECISIONS §3.8 |
| WP-05B | — | Multi-reference video PoC | NOT STARTED | AGENTS §8 |
| WP-06 | 2026-10-26 | Queue, lease protocol, fake worker | COMPLETED; `0006_events` | AGENTS §8; `39c753d` |

### 5.2. Series, NLB and real worker

| Work package | Период | Подсистема | Итог | Источник |
|---|---|---|---|---|
| WP-N1 | 2026-10-28/29 | Series import/preflight | COMPLETED; 30 NLB shots | [DECISIONS §4.2](../DECISIONS.md); `1fc1b80` |
| WP-N2 | 2026-10-29 | ComfyUI adapter | COMPLETED; workflow → payload | AGENTS §8; `4b13fb0` |
| WP-N3 | 2026-10-29 | Real LTX worker | COMPLETED; real MP4 path | [DECISIONS §4.3](../DECISIONS.md); `4b13fb0` |
| WP-N4 | 2026-10-29 | Managed series runs | COMPLETED; `0007_render_series` | [DECISIONS §4.4](../DECISIONS.md); `18d3590` |
| WP-08 | 2026-10-29 | Series run title | COMPLETED; `0008` | [DECISIONS §4.6](../DECISIONS.md) |
| NLB production | 2026-10-29 | 24-shot series, exports, identity refs | COMPLETED; 576×1024/193f | AGENTS §8; [NINE_LIVES report](WP_NINE_LIVES_REBOOT_REPORT.md) |
| WP-NINE-LIVES-REBOOT | 2026-11-08 | Character reboot, render manifest | COMPLETED with visual caveats | [report](WP_NINE_LIVES_REBOOT_REPORT.md) |

### 5.3. Product features, thermal and voice

| Work package | Период | Подсистема | Итог | Источник |
|---|---|---|---|---|
| WP-M1 | 2026-11-04 | Video-approve/reject, job events | COMPLETED; UI player/badge | [DECISIONS §4.9](../DECISIONS.md) |
| WP-M2 | 2026-11-04 | Vertical MP4 assembly/export | COMPLETED; `0009` | [DECISIONS §4.8](../DECISIONS.md) |
| WP-M3 | 2026-11-04 | Audio timeline/production plan | COMPLETED; `0010`; draft only | [DECISIONS §4.10](../DECISIONS.md) |
| WP-M4 | 2026-11-04 | Worker recovery/`external_id` | COMPLETED; live kill -9 test | [DECISIONS §4.11](../DECISIONS.md) |
| WP-M5 | 2026-11-04 | Attempt list/compare | COMPLETED; UI `#/attempts` | [DECISIONS §4.12](../DECISIONS.md) |
| WP-M6 | 2026-11-04 | Voice/multi-view | COMPLETED; no TTS | [DECISIONS §4.13](../DECISIONS.md) |
| WP-M7 | 2026-11-04 | Hardware presets | COMPLETED; measured safe/wide/legacy | [DECISIONS §4.14](../DECISIONS.md) |
| WP-M8 | 2026-11-04 | Lip-sync interface | INTERFACE ONLY; engine none | [DECISIONS §4.15](../DECISIONS.md) |
| WP-THERMAL-02 | 2026-11-04 | Thermal-safe scheduler | COMPLETED; off/balanced/eco | [DECISIONS §4.16](../DECISIONS.md) |
| WP-THERMAL-03 | 2026-11-04/05 | Thermal validation, preview-first | COMPLETED; Eco GPU acceptance NLB-25 | [report](WP_THERMAL_03_REPORT.md), [tests](WP_THERMAL_03_TEST_RESULTS.md) |
| WP-VOICE-02 | 2026-11-04 | Audio import/talking MVP | COMPLETED; `0011` | [DECISIONS §4.18–4.19](../DECISIONS.md) |
| WP-VOICE-03 | 2026-11-04 | First live talking preview | PARTIAL; mouth overlapped eye/nose | [report](WP_VOICE_03_REPORT.md) |
| WP-VOICE-04 | 2026-11-04 | Mouth engine v2 | IMPLEMENTED; visual PASS, not production | [report](WP_VOICE_04_REPORT.md) |
| WP-VOICE-06 | 2026-11-05 | Viseme frame blend | IMPLEMENTED; A/B not approved | [report](WP_VOICE_06_REPORT.md) |

### 5.4. Stabilization, quality, performance, audits

| Work package | Период | Подсистема | Итог | Источник |
|---|---|---|---|---|
| WP-STABILIZE-01 | 2026-11-05 | Recovery/git baseline/pending job safety | COMPLETED; stopped before Stage 1/2 | [report](WP_STABILIZE_01_REPORT.md) |
| WP-STABILIZE-02 | 2026-11-05 | Test isolation/artifact integrity | COMPLETED; fail-closed guard | [report](WP_STABILIZE_02_REPORT.md) |
| WP-STABILIZE-02A | 2026-11-05 | Final isolation hardening | COMPLETED; 2×318 | [report](WP_STABILIZE_02A_REPORT.md) |
| WP-CLEANUP-01 | 2026-11-05 | Cleanup dry-run | COMPLETED; no production change | [report](WP_CLEANUP_01_REPORT.md) |
| WP-CLEANUP-01-EXEC | 2026-11-05 | Safe cleanup execution | COMPLETED; fingerprints preserved | [exec report](WP_CLEANUP_01_EXEC_REPORT.md) |
| WP-ACCEPTANCE-01 | 2026-11-05 | Functional acceptance | CONDITIONAL GO; 8/10 browser scenarios | [report](WP_ACCEPTANCE_01_REPORT.md) |
| WP-UI-FIX-01 | 2026-11-05 | Project navigation | GO; D-01 fixed | [report](WP_UI_FIX_01_REPORT.md) |
| WP-QUALITY-06 | 2026-11-04/05 | Guinness Night Shift prep/audio | BLOCKED; no render/approve | [report](WP_QUALITY_06_REPORT.md) |
| WP-RENDER-PERFORMANCE-01 | 2026-11-07 | LTX performance/memory audit | COMPLETED; low_ram recommendation | [report](WP_RENDER_PERFORMANCE_01_REPORT.md) |
| WP-RENDER-SAFETY-01 | 2026-11-08 | Backup/production readiness | CONDITIONAL GO; restore PASS | [report](WP_RENDER_SAFETY_01_REPORT.md) |
| WP-MARY-STUDIO-FULL-AUDIT-04 | 2026-11-09 | Full read-only audit | NO-GO production; P0 risks | [report](WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md) |
| WP-MARY-STUDIO-QUALITY-07 | 2026-11-09 | Stage 4A–4C fixes | COMPLETED; 30 files | [report](WP_MARY_STUDIO_QUALITY_07_REPORT.md) |
| WP-MARY-STUDIO-PERFORMANCE-08 | 2026-11-09 | Stage 4D DB/API performance | COMPLETED; 4 files | [report](WP_MARY_STUDIO_PERFORMANCE_08_REPORT.md) |
| WP-MARY-STUDIO-ACCEPTANCE-09 | 2026-11-09 | Stage 5 browser/worker/security | PASS CPU/browser; GPU no | [report](WP_MARY_STUDIO_ACCEPTANCE_09_REPORT.md) |

### 5.5. Video continuation

| Work package | Период | Подсистема | Итог | Источник |
|---|---|---|---|---|
| WP-VIDEO-CONTINUATION-01 | 2026-11-09 | Feasibility audit | COMPLETED; Extend/Retake available in library, not node | [report](WP_VIDEO_CONTINUATION_01_REPORT.md) |
| WP-VIDEO-CONTINUATION-02 | 2026-11-09 | Continuation MVP | COMPLETED; source/frame/seam metrics | [report](WP_VIDEO_CONTINUATION_02_REPORT.md) |
| WP-VIDEO-CONTINUATION-02A | 2026-11-09 | UI acceptance + POC-A | COMPLETED; preview | [report](WP_VIDEO_CONTINUATION_02A_REPORT.md) |
| WP-VIDEO-CONTINUATION-02B | 2026-11-09 | Continuity quality review | COMPLETED; identity partial | [report](WP_VIDEO_CONTINUATION_02B_REPORT.md) |
| WP-VIDEO-CONTINUATION-02C | 2026-11-09 | Controlled prompt A/B | COMPLETED; v2 better, not final | [report](WP_VIDEO_CONTINUATION_02C_REPORT.md) |
| WP-VIDEO-CONTINUATION-03 | 2026-11-09 | Final MVP stabilization/gate | COMPLETED CPU; GPU preflight blocked | [report](WP_VIDEO_CONTINUATION_03_REPORT.md) |
| WP-VIDEO-CONTINUATION-03R | 2026-11-09 | Allowed v3 preview | NO-GO final; seam SSIM 0.9979 but figure/centroid FAIL | [report](WP_VIDEO_CONTINUATION_03R_REPORT.md) |

### 5.6. Remediation stages and checkpoints

| Work package | Период | Подсистема | Итог | Источник |
|---|---|---|---|---|
| WP-MARY-STUDIO-STAGE-1 | 2026-11-09 | Auth, backup, project scope, security | PASS CPU; 379 backend | [report](WP_MARY_STUDIO_STAGE_1_SECURITY_REPORT.md) |
| WP-MARY-STUDIO-STAGE-2 | 2026-11-09 | Worker reliability/memory | PASS CPU/replay; GPU not verified | [report](WP_MARY_STUDIO_STAGE_2_RELIABILITY_REPORT.md) |
| WP-MARY-STUDIO-STAGE-3 | 2026-11-09 | Product completion, CPU E2E | COMPLETED; continuation not implemented | [report](WP_MARY_STUDIO_STAGE_3_PRODUCT_REPORT.md) |
| STAGE 3.5 | 2026-11-09 | Continuation feasibility | NO-GO full 193/241; preview gate | [feasibility](WP_MARY_STUDIO_STAGE_3_CONTINUATION_FEASIBILITY.md) |
| WP-MARY-STUDIO-STAGE-6F | 2026-11-09 | Quick Generate + unified workflow | COMPLETED; 413 backend / 127 root / 14 UI | [report](WP_MARY_STUDIO_STAGE_6F_REPORT.md) |
| WP-MARY-STUDIO-CHECKPOINT-06 | 2026-11-09 | Git checkpoint Stage 1–3 | COMMIT `3692370` | [report](WP_MARY_STUDIO_CHECKPOINT_06_REPORT.md) |
| WP-MARY-STUDIO-CHECKPOINT-11 | 2026-11-09 | Git + Obsidian sync | COMMIT `057a627` | [report](WP_MARY_STUDIO_CHECKPOINT_11_REPORT.md) |
| STAGE_1_2_COMMIT_MANIFEST | 2026-11-09 | Commit manifest | SUPPORTING; allowlist | [manifest](STAGE_1_2_COMMIT_MANIFEST.md) |
| STAGE_4_CHANGES_MANIFEST | 2026-11-11 | Stage 4 changes | SUPPORTING; manifest | [manifest](STAGE_4_CHANGES_MANIFEST.md) |

### 5.7. LTX-2.3 MLX optimization

| Work package | Период | Подсистема | Итог | Источник |
|---|---|---|---|---|
| WP-LTX-FAST-01 | 2026-11-09 | Runtime update, profiles, GPU matrix | SAFE 411.8; FAST 330.2 quality fail; low_ram default not changed | [report](WP_LTX_FAST_01_REPORT.md), [CSV](WP_LTX_FAST_01_BENCHMARKS.csv) |
| WP-LTX-MEM-02 | 2026-11-09 | Memory/runtime patch/stability | FP16 reject; Comfy 602.4 pressure; native not integrated | [report](WP_LTX_MEM_02_REPORT.md), [CSV](WP_LTX_MEM_02_BENCHMARKS.csv) |
| WP-LTX-EXEC-03 | 2026-11-09 | Controlled Direct/ComfyUI | 424.3 vs 425.7; historical 602 pressure; native no | [report](WP_LTX_EXEC_03_REPORT.md), [CSV](WP_LTX_EXEC_03_BENCHMARKS.csv) |
| WP-LTX-UPSTREAM-04 | 2026-11-09 | Upstream flags | DIT/AdaLN/VAE/SOL no gain | [report](WP_LTX_UPSTREAM_04_REPORT.md), [CSV](WP_LTX_UPSTREAM_04_BENCHMARKS.csv) |
| WP-LTX-COMPUTE-05 | 2026-11-09 | Q4/attention/BF16 | BF16 354.1/360.7; opt-in profile; target <350 no | [report](WP_LTX_COMPUTE_05_REPORT.md), [CSV](WP_LTX_COMPUTE_05_BENCHMARKS.csv) |
| WP-LTX-ACCEL-06 | 2026-11-09 | Prefetch/selective/caching/stage reuse | No additional acceleration; clean 348.4 control | [report](WP_LTX_ACCEL_06_REPORT.md), [CSV](WP_LTX_ACCEL_06_BENCHMARKS.csv) |
| WP-LTX-PRODUCTION-08 | 2026-12-01 | Memory lifecycle/BF16 A/B/preview/queue | Gemma/DiT not simultaneous; prompt cache not implemented; 448×832 preview 141.7 s, preview-only; no default change | [report](WP_LTX_PRODUCTION_08_REPORT.md), [CSV](WP_LTX_PRODUCTION_08_BENCHMARKS.csv) |

### 5.8. Earlier units without a dedicated REPORT

Следующие unit’ы отражены в [AGENTS.md](../../AGENTS.md) §8 и/или
[DECISIONS.md](../DECISIONS.md), но не имеют отдельного файла отчёта:
WP-00, WP-00A, WP-00B, WP-00C, WP-01, WP-02, WP-03, WP-04, WP-04A, WP-05,
WP-05A, WP-05B, WP-06, WP-N1–N4, WP-08, WP-M0–M8, WP-THERMAL-02. Это ещё
**28 документированных unit’ов**. Их отсутствие в `docs/REPORTS` не означает,
что они не выполнялись: код, миграции и DECISIONS подтверждают результат.

## 6. Major Engineering Decisions

| ID / решение | Проблема | Альтернативы | Принято | Обоснование / ограничение | Статус |
|---|---|---|---|---|---|
| D1. Local-first monolith | Нужен управляемый production без облака | SaaS, отдельный orchestrator | FastAPI + PostgreSQL + React + local ComfyUI | Простой MVP; один Mac; ограничение — локальный GPU | IMPLEMENTED |
| D2. PostgreSQL + Alembic | Нужны проекты, очередь, провенанс | SQLite/JSON | PostgreSQL, миграции `0001`–`0012` | Транзакции, lease, constraints; production `0011` | IMPLEMENTED |
| D3. Immutable artifacts/revisions | Нельзя терять историю | Перезапись файлов | Content-addressed blobs, S12, S15 | Аудит и восстановление; цена — storage | IMPLEMENTED |
| D4. Human-only approve | Нельзя автоматически утверждать качество | Auto-approve | `approved_attempt_id`, reference approve | Human review; UI badge | IMPLEMENTED |
| D5. One heavy render job | 18 GiB не выдерживает два GPU job | Параллельные jobs | Lease + heartbeat + reaper + one-active guard | Защита памяти; ограничение — throughput | IMPLEMENTED |
| D6. ComfyUI as executor | Уже есть проверенный workflow | Native MLX worker | ComfyUI adapter + worker | Controlled parity; no second backend | IMPLEMENTED |
| D7. Thermal/memory admission | 10/10 рендеров упирались в pressure | Полагаться на OS | thermal profiles, memory/swap checks | Безопасность; CPU/replay, live GPU не всё | IMPLEMENTED/VERIFIED PARTIAL |
| D8. Explicit render profiles | Не менять поведение старых job | Один default | `baseline`, `safe`, `bf16`, `fast`, `quality`, `experimental` | Backward-compatible baseline; opt-in | IMPLEMENTED |
| D9. `low_ram=true` for SAFE | 97f `low_ram=false` blocked | Удерживать всю модель | Block streaming, per-block eval | Память; не ускоряет само по себе | VERIFIED |
| D10. Reproducible runtime patch | Custom node требует stage/teacache inputs | Ручная правка site-packages | `scripts/apply_ltx_runtime_patch.py` | Pin commit, dry-run/check/rollback; backup | IMPLEMENTED |
| D11. BF16 internal compute | FP32 attention/FFN медленнее | FP16, selective | BF16 attention/FFN, float32 residual/AdaLN | 15–17% на 97f; output differs; human review | EXPERIMENTAL/OPT-IN |
| D12. No native MLX backend | Direct vs Comfy looked different | Второй worker | Keep ComfyUI | Controlled parity 424.3/425.7 | REJECTED |
| D13. No FAST/FP16 production | Нужно <350 без качества | 8+2, FP16 | Reject | FAST 330.2 face fail; FP16 577.7 | REJECTED |
| D14. No custom Metal/caching | Нет доказанного bottleneck | Custom kernels, feature cache | Reject/defer | Q4/attention already fused; cache changes clip | DEFERRED/REJECTED |
| D15. Stage-1 reuse only preview/final | Первый render не ускоряет | Полный stage cache | Defer | Upstream supports; needs storage/quality gate | DEFERRED |

## 7. Performance & Memory Optimization History

### 7.1. Pre-LTX production context

До LTX-оптимизаций production-аудит зафиксировал 10 из 10 полных рендеров с
`pressure=4`, пик 17 019–17 750 MB из 18 432 MB. Причина — модель и `low_ram=false`,
а не только «тяжёлый кадр». Это описано в
[FULL_AUDIT_04 §1](WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md) и
[RENDER_PERFORMANCE_01](WP_RENDER_PERFORMANCE_01_REPORT.md).

### 7.2. LTX optimization sequence

1. **FAST-01** обновил ComfyUI 0.42→0.47 и MLX 0.32.4→0.32.5, добавил runtime
   patch и профили. Historical SAFE 97f: 563.0 → 411.8 s; FAST 8+2 330.2 s, но
   последний кадр повреждён.
2. **MEM-02** измерил память по фазам, отверг FP16 и 6+3, добавил reproducible
   runtime patch; ComfyUI production run 602.4 s при 1.23 GB available / 10.74 GB
   swap peak.
3. **EXEC-03** провёл controlled pair: direct 424.3 / ComfyUI 425.7; 602.4 —
   memory pressure, не 190-секундный ComfyUI overhead; sequential 49f 230.7 s.
4. **UPSTREAM-04** проверил DIT eval 16, AdaLN off, VAE cache, VAE budget 12,
   SOL-TAU; ни один не дал подтверждённого quality-preserving gain.
5. **COMPUTE-05** профилировал Q4/attention/FFN, нашёл BF16: 354.1 direct /
   360.7 ComfyUI; добавил opt-in `bf16` profile; target <350 не достигнут.
6. **ACCEL-06** проверил prefetch/selective/caching/stage reuse; дополнительного
   ускорения нет; clean BF16 control 348.4 s — не новая оптимизация.

### 7.3. Memory facts

| Фаза | Peak Metal | Комментарий |
|---|---:|---|
| Prompt encode (Gemma) | **~14.15 GB** | превышает recommended 13.3 GiB working set |
| Stage 1 | 7.19 GB | sampling |
| Stage 2 | 6.37 GB | sampling |
| VAE decode | **11.66 GB** | tiled |
| Overall | **11.71 GB** | не сумма фаз; разные методы/фазы |

`14.15 GB` и `11.71 GB` нельзя складывать или сравнивать как один показатель.
То же для RSS: 4.45 GB (0.5 s sampling) и 2.08 GB (10 s sampling) — второй
under-samples short peaks. `swap used` — не swap I/O; I/O counters недоступны.

### 7.4. Comparability rules

- Direct и ComfyUI — разные execution paths; сравнивать только paired runs.
- 49f и 97f — разные workloads; 49f не доказывает 97f.
- FP16 и BF16 — разные compute modes.
- Historical runs могли идти под memory pressure; 602.4 s — пример.
- Cold/warm, monitor interval, page cache, VAE tiling budget меняют результат.
- VAE budget 12 может изменить изображение; это не «чистое» ускорение.
- Historical значения нельзя складывать с новыми.

## 8. LTX-2.3 MLX Optimization Deep Dive

### 8.1. Initial constraints

MacBook Pro M3 Pro, 18 GiB unified memory, macOS 27.2.1, LTX-2.3 MLX Q4
(int4/g64), `ltx-pipelines-mlx`/`ltx-core-mlx` 0.18.0, ComfyUI 0.47.0, custom node
`tanis2000/comfyui-ltx2-mlx` 0.2.1. SAFE = distilled 8+3, 576×1024, 97f, 24 fps,
seed 42, cfg 3.0, `low_ram=true`.

Исходная проблема: полный SAFE 97f на 18 GiB либо блокировался по памяти, либо
шёл сотни секунд; ComfyUI production run мог уходить в swap. Требовалось ускорять
без изменения шагов, checkpoint, seed, prompt, разрешения и VAE.

### 8.2. `low_ram=true` and streaming

`low_ram=true` включает block streaming: один блок в памяти, mmap весов,
`mx.set_cache_limit(0)`, per-block `mx.eval`. Это устраняет необходимость держать
всю q4-модель, но не снижает общий Metal peak до 11.7 GB и не даёт само по себе
ускорения. `low_ram=false` для 97f **BLOCKED** (84% pressure, ~3 GB available,
10.4 GB swap) — см. [FAST-01 §7](WP_LTX_FAST_01_REPORT.md).

### 8.3. Direct vs ComfyUI

| Measurement | Direct | ComfyUI | Interpretation |
|---|---:|---:|---|
| Historical high-pressure 97f | 411.8 s | 602.4 s | not paired; ComfyUI pressure |
| Controlled 97f | 424.3 s | 425.7 s | parity (0.997×) |
| Controlled 49f | 238.0 s | 231.3 s | parity |
| Sequential 97→49 | — | 230.7 s | second job stable |

ComfyUI idle RSS ~0.6 GB; 190 s gap нельзя объяснить сервером. This corrected the
earlier interpretation: 602.4 s was memory pressure/swap, not graph overhead.

### 8.4. Upstream flags

| Flag / experiment | Result | Status |
|---|---|---|
| `LTX2_DIT_EVAL_EVERY=16` | 223.5 vs 223.6 s; byte-identical | NO HELP |
| AdaLN dedupe/lazy off | 223.4 vs 223.6; identical | NO HELP |
| `LTX2_VAE_DECODE_KEEP_CACHE=1` | 224.3; identical | NO HELP |
| `LTX2_VAE_DECODE_BUDGET_GB=12` | 221.3 (1.011×, noise); output changed | NOT ADOPTED |
| `LTX2_SOL_TAU` | 217.7; byte-identical, no effect | NO EFFECT |
| `LTX2_COMPUTE_DTYPE=float16` | 577.7; +4.48 GB swap | REJECTED |
| QKV fusion | 0.1663 vs 0.1685 s/block (1.3%) | NOT INTEGRATED |
| Custom Metal kernels | no profiling evidence | NOT TESTED |

Уже active upstream: AdaLN dedupe/lazy, `mx.compile` streaming block/RoPE,
per-block eval, VAE auto-tiling, streamed output, freeing Gemma/DiT before VAE.

### 8.5. BF16

BF16 — не FP16. FP16 historical regression; BF16 is upstream PyTorch precision,
applied to attention/FFN internals while residual and AdaLN stay float32. Results:

| Configuration | Time | Speedup vs FP32 | Memory | Quality |
|---|---:|---:|---|---|
| FP32 direct 97f | 424.3 s | 1.00× | 11.71 GB | PASS visual |
| BF16 direct 97f (COMPUTE-05) | 354.1 s | 1.198× | 11.71 GB | PASS visual/HUMAN |
| BF16 ComfyUI 97f (COMPUTE-05) | 360.7 s | 1.180× | 10.90 GB VAE | PASS visual/HUMAN |
| BF16 clean direct 97f (ACCEL-06) | 348.4 s | 1.218× vs FP32 | 11.71 GB | PASS visual/HUMAN |
| BF16 Stage 2 | 180.1 s (clean 175.8) | 19–21% faster | — | — |

Output differs: PSNR 25.22 dB, SSIM 0.872 against FP32-internal; no NaN/Inf.
BF16 is **EXPERIMENTAL/OPT-IN**; `bf16` profile requires ComfyUI
`LTX2_COMPUTE_DTYPE=bfloat16`, fails closed otherwise. Human visual approval has
not been recorded.

### 8.6. Q4 and attention profile

Microbench at actual shapes (median, warm):

| N | QKV ×3 | FFN | Attention | Per-block sum |
|---:|---:|---:|---:|---:|
| 1 872 | 0.0419 s | 0.1218 s | 0.0157 s | 0.1794 s |
| 7 488 | **0.1685 s** | **0.4934 s** | **0.2904 s** | **0.9523 s** |

At Stage 2, QKV+FFN+attention ≈45.7 s/step; ×3 ≈137 s; actual 180.1 s; ~43 s is
cross-attention/AV/audio/norms/streaming. Q4 uses `mx.quantized_matmul` int4/g64;
attention uses `mx.fast.scaled_dot_product_attention`. No custom kernel justified.

### 8.7. ACCEL-06

- BF16 clean 49f 196.4 s; BF16+VAE12 195.8 s (+0.3%, output changed) → rejected.
- Prefetch: no measured GPU idle; MLX single command queue; no PoC.
- Selective precision: not implemented; all-BF16 already fastest.
- Transformer caching: external LTX study says residual reuse changes distilled
  clip; 8+3 schedule; no safe cache.
- Stage reuse: upstream `return_stage1`/`stage1=` supports bit-identical
  preview→finish, 18–20% less than **two** full renders; not first render; deferred.

### 8.8. Consolidated LTX benchmark table

`model=LTX-2.3 MLX q4 int4/g64`; resolution 576×1024; FPS 24; seed 42; prompt and
start image EXEC-03; `low_ram=true` unless stated.

| WP | Date | Backend | Dtype | Frames | Steps | Time | Peak Metal | Quality | Status | Source |
|---|---|---|---|---:|---|---:|---:|---|---|---|
| FAST-01 | 2026-11-09 | Direct, old MLX 0.32.4 | FP32 | 97 | 8+3 | 563.0 s | 11.71 GB | stable | SUPERSEDED baseline | [FAST](WP_LTX_FAST_01_REPORT.md) |
| FAST-01 | 2026-11-09 | Direct, updated | FP32 | 97 | 8+3 | **411.8 s** | 11.71 GB | stable | VERIFIED historical | [FAST](WP_LTX_FAST_01_REPORT.md) |
| FAST-01 | 2026-11-09 | Direct, updated | FP32 | 97 | 8+2 | 330.2 s | 11.71 GB | FAIL last frame | REJECTED | [FAST](WP_LTX_FAST_01_REPORT.md) |
| MEM-02 | 2026-11-09 | Direct | FP16 | 97 | 8+3 | 577.7 s | 11.71 GB | NOT REVIEWED | REJECTED | [MEM](WP_LTX_MEM_02_REPORT.md) |
| MEM-02 | 2026-11-09 | ComfyUI | FP32 | 97 | 8+3 | 602.4 s | 10.90 GB VAE | PASS visual | HISTORICAL pressure | [MEM](WP_LTX_MEM_02_REPORT.md) |
| EXEC-03 | 2026-11-09 | Direct | FP32 | 97 | 8+3 | 424.3 s | 11.71 GB | PASS visual | VERIFIED control | [EXEC](WP_LTX_EXEC_03_REPORT.md) |
| EXEC-03 | 2026-11-09 | ComfyUI | FP32 | 97 | 8+3 | 425.7 s | 10.90 GB VAE | PASS visual | VERIFIED control | [EXEC](WP_LTX_EXEC_03_REPORT.md) |
| EXEC-03 | 2026-11-09 | Direct/ComfyUI | FP32 | 49 | 8+3 | 238.0 / 231.3 s | 9.26 / 8.63 GB | PASS | VERIFIED | [EXEC](WP_LTX_EXEC_03_REPORT.md) |
| EXEC-03 | 2026-11-09 | ComfyUI sequential | FP32 | 49 | 8+3 | 230.7 s | 8.63 GB VAE | PASS | VERIFIED | [EXEC](WP_LTX_EXEC_03_REPORT.md) |
| UPSTREAM-04 | 2026-11-09 | Direct | FP32 | 49 | 8+3 | 223.6 s | 9.26 GB | PASS | VERIFIED baseline | [UPSTREAM](WP_LTX_UPSTREAM_04_REPORT.md) |
| UPSTREAM-04 | 2026-11-09 | Direct | FP32 | 49 | 8+3 | 217.7–224.3 s | 9.26–10.05 GB | identical/changed | NO GAIN | [UPSTREAM](WP_LTX_UPSTREAM_04_REPORT.md) |
| COMPUTE-05 | 2026-11-09 | Direct | BF16 | 97 | 8+3 | 354.1 s | 11.71 GB | PASS visual/HUMAN | EXPERIMENTAL | [COMPUTE](WP_LTX_COMPUTE_05_REPORT.md) |
| COMPUTE-05 | 2026-11-09 | ComfyUI | BF16 | 97 | 8+3 | 360.7 s | 10.90 GB VAE | PASS visual/HUMAN | EXPERIMENTAL | [COMPUTE](WP_LTX_COMPUTE_05_REPORT.md) |
| ACCEL-06 | 2026-11-09 | Direct | BF16 | 97 | 8+3 | 348.4 s | 11.71 GB | PASS visual/HUMAN | CONTROL, not new opt | [ACCEL](WP_LTX_ACCEL_06_REPORT.md) |
| ACCEL-06 | 2026-11-09 | Direct | BF16 | 49 | 8+3 | 196.4 s | 9.26 GB | PASS visual/HUMAN | CONTROL | [ACCEL](WP_LTX_ACCEL_06_REPORT.md) |
| ACCEL-06 | 2026-11-09 | Direct | BF16 | 49 | 8+3 | 195.8 s | 10.05 GB | output changed | NO GAIN | [ACCEL](WP_LTX_ACCEL_06_REPORT.md) |
| PRODUCTION-08 | 2026-12-01 | Direct | BF16 | 49 | 8+3 | 141.7 s @448×832 | 8.72 GB | preview only | PRELIMINARY | [PRODUCTION](WP_LTX_PRODUCTION_08_REPORT.md) |

**Do not compare** FAST 330.2 with BF16 348.4 or with SAFE 424.3 as a clean
quality-preserving ordering: different steps/quality; FAST rejected.

### 8.9. Why 348.4 is not a new optimization over 354.1

COMPUTE-05 measured 354.1 s direct BF16; ACCEL-06 measured 348.4 s with the same
BF16 configuration. Difference is 5.7 s / 1.6%, consistent with run-to-run variance
and a cleaner post-stale-process environment; ACCEL-06 did **not** implement a new
algorithm. The report explicitly calls 348.4 a clean control. It is useful as a
best-known BF16 direct number, not as evidence of a second optimization.

### 8.10. Why 360.7 cannot be replaced by Direct 348.4

ComfyUI and Direct are different execution paths with different startup/caching.
A Direct result is not a ComfyUI production result. The 360.7 s ComfyUI number was
measured in COMPUTE-05 and was not clean-rerun in ACCEL-06; the 348.4 s Direct
number cannot be substituted into a production ComfyUI comparison.

### 8.11. Why BF16 remains experimental

- Numerical output differs (PSNR 25.22 / SSIM 0.872), even though visual contact
  sheets look coherent.
- No recorded human approval.
- The ComfyUI profile requires a process-level env variable; otherwise fail-closed.
- Default remains `baseline`; no production switch.

### 8.12. Why step reduction was rejected

FAST 8+2 reaches 330.2 s (<350) but has last-frame facial distortion; 5+2/5+3
have head/pose drift. Reducing steps changes the clip and violates SAFE quality.
Therefore target <350 was **not** met by a quality-preserving configuration.

## 9. Verified Benchmark Results

### 9.1. Verified improvements

| Improvement | Baseline | New | Absolute | Relative | Conditions | Status |
|---|---|---:|---:|---:|---|---|
| Runtime update + profile/patch | SAFE 97f 563.0 s | 411.8 s | −151.2 s | 1.37× / 26.9% | historical, not fully paired | IMPLEMENTED/HISTORICAL |
| BF16 attention/FFN, Direct | 424.3 s | 354.1 s | −70.2 s | 1.198× / 16.5% | 97f, same shot, FP32→BF16 | EXPERIMENTAL (COMPUTE) |
| BF16 attention/FFN, ComfyUI | 425.7 s | 360.7 s | −65.0 s | 1.180× / 15.3% | 97f, ComfyUI | EXPERIMENTAL (COMPUTE) |
| BF16 Sequential 49f | 230.7 s | 200.6 s | −30.1 s | 1.150× / 13.0% | second job, prior | EXPERIMENTAL/HISTORICAL |
| `low_ram=true` memory safety | 97f blocked | completed | N/A | N/A | 18 GiB | VERIFIED |
| Sequential 2 jobs | 97f then 49f | no slowdown | N/A | N/A | ComfyUI API, 2 jobs | VERIFIED (2 jobs) |

The 563→411.8 improvement is not a controlled pair: updates changed ComfyUI/MLX/
workflow/runtime patch. Treat as historical implementation result, not as
BF16/algorithm evidence.

### 9.2. Investigated but Not Adopted

| Method | Result | Status | Reason |
|---|---|---|---|
| FAST 8+2, 97f | 330.2 s | REJECTED | last-frame face distortion |
| FAST 5+2 / 5+3 | 49f 213.6/276.4 s | REJECTED | head/pose drift |
| FP16 | 577.7 s, +4.48 GB swap | REJECTED | regression |
| 6+3 | 49f 394.6/400.7 s | REJECTED | no target gain/quality evidence |
| VAE budget 12 GB | 221.3 s 49f; output changed | NOT ADOPTED | ~1% noise; output/peak change |
| DIT eval 16 | 223.5 s; byte-identical | NO HELP | keep default 8/watchdog |
| AdaLN dedupe/lazy off | 223.4 s; identical | NO HELP | defaults already active |
| VAE keep-cache | 224.3 s; identical | NO HELP | no gain |
| SOL-TAU | 217.7 s; byte-identical | NO EFFECT | no actual stage gain |
| QKV fusion | 0.1663 vs 0.1685 s/block | NOT INTEGRATED | 1.3%, architecture cost |
| Native MLX backend | 424.3 vs 425.7 controlled | REJECTED | no gain |
| Custom Metal kernels | no profiling | NOT TESTED/NO-GO | no evidence |
| Prefetch | no GPU idle evidence | NOT TESTED | MLX single queue |
| Selective precision | not implemented | NOT TESTED | all-BF16 already best known |
| Transformer caching | no cache | REJECTED/DEFERRED | 8+3; quality/memory |
| Stage-1 reuse | upstream supports | DEFERRED | preview/final only |
| Two-stage/TeaCache | not measured | NOT TESTED | quality/memory risk |
| Sparse/token pruning | external data | REJECTED/NOT TESTED | quality-changing |

### 9.3. Arithmetic and units

- 424.3/354.1 = **1.198×**; BF16 is 16.5% faster than FP32
  ((424.3−354.1)/424.3). 19.8% would be 354.1/424.3, not the speedup definition.
- 425.7/360.7 = **1.180×**; 15.3% faster.
- 563.0/411.8 = **1.367×**; 26.9% less time.
- 411.8/330.2 = **1.247×**; 19.8% faster (FAST, rejected quality).
- 424.3/348.4 = **1.218×**; 17.9% faster than FP32, but 348.4 is a clean BF16
  control, not a new optimization.
- 360.7/348.4 = **1.035×**; 3.4% difference, different paths/measurement epochs;
  not an optimization.
- Peak Metal is decimal GB (10^9 bytes), not GiB. RSS is process RSS, not Metal.
  Don’t sum RSS and Metal.
- Swap used (before/after) is not swap I/O bytes.

## 10. Rejected & Deferred Approaches

### 10.1. Rejected by measurement

- **FAST 8+2 / 5+2 / 5+3:** quality failures (last frame, head/pose).
- **FP16:** slower and higher swap; VAE 106 s.
- **6+3:** no target benefit; repeated 394.6/400.7 s under pressure.
- **VAE budget 12:** ~1%, output changed, peak Metal rose.
- **DIT eval 16 / AdaLN off / VAE cache:** no gain/identical.
- **SOL-TAU:** no effect at this scale.
- **QKV fusion:** 1.3% micro, no integration.
- **Native MLX worker:** controlled parity.
- **Custom Metal kernels:** no measured bottleneck justifying them.

### 10.2. Deferred / not tested

- **Selective BF16/FP32:** no code; no evidence it beats BF16-all.
- **Prefetch:** no measured GPU idle; potential memory/lifetime risk.
- **Transformer caching:** short schedule/quality; no safe budget.
- **Stage-1 reuse:** upstream supports; only preview→finish, not first render.
- **Two-stage/TeaCache/quality profile:** unvalidated GPU.
- **Three-job endurance/real worker queue:** not tested.
- **Sparse/token pruning:** quality-changing; external evidence not supportive.
- **Full 193/241-frame continuation:** NO-GO until quality gate passes.

## 11. Testing & Reliability History

### 11.1. Test-count evolution

| Period / report | Backend | Root | UI | Notes |
|---|---:|---:|---:|---|
| WP-00C legacy | 15 | — | — | initial |
| WP-MARY-STUDIO-FULL-AUDIT-04 | 360 | 104 | 10 | audit baseline |
| Stage 1 | 379 | 114 | 10 | security/backup |
| Stage 2 | 390 | 124 | 14 | reliability/memory |
| Stage 3 | 399 | 124 | 14 | CPU E2E |
| Stage 4D | 400 | 124 | 14 | performance baseline |
| Stage 5 Acceptance | 409 | 124 | 14 | browser/worker acceptance |
| Stage 6F | **413** | **127** | **14** | Quick Generate |
| LTX MEM-02 | 415 | 138 | 14 | runtime patch tests |
| LTX COMPUTE-05 / current docs baseline | **416** | **138** | **14** | browser 2, build PASS |

Counts are snapshots, not a monotonic guarantee. The final LTX runs also used
`make verify`, UI build (416.67 kB JS), ComfyUI startup/object_info, real GPU
renders and browser E2E 2/2.

### 11.2. Reliability lessons

- **Test isolation incident:** backend tests initially could hit the working
  PostgreSQL. Stabilize-02/02A introduced fail-closed `conftest` guard and isolated
  `mary_studio_test`; two full runs passed (305/318/349/…).
- **Artifact integrity:** audit found 204 artifacts without files; cleanup
  allowlist and storage measurements were introduced; no production row was
  changed without explicit approval.
- **Queue recovery:** M4 tested worker kill -9 + `/history` recovery; no duplicate
  prompt in the tested case.
- **Thermal:** Eco GPU acceptance and Thermal Pause/Resume passed; live full GPU
  acceptance remains limited.
- **Security:** Stage 1 added fail-closed worker auth, project scope, browser
  boundary; audit's fail-open/default-token finding was the trigger.
- **Browser tests:** Stage 5 and 6F passed 2/2 in a recent run; the current docs
  WP did not rerun because no UI code changed.

## 12. Current Verified State

### 12.1. Documented State (what reports claim)

- 6 projects, 68 shots, 94 jobs, 167 attempts, 363 artifacts, 18 573 events;
  0 active/running in the last read-only production check.
- Production DB at `0011_mouth_calibrations`; `0012_quick_generations` is head but
  unapplied.
- SAFE/BF16/fast profiles exist; BF16 is opt-in; default `baseline` unchanged.
- Target <350 s not met; FAST/FP16 rejected; native MLX not integrated.
- True Extend/193–241-frame continuation: NO-GO; preview quality gate failed.
- Production audit (FULL-AUDIT-04) was NO-GO before remediation; Stage 1–3
  partially addressed its findings; no fresh full audit is recorded.

### 12.2. Verified Repository State (code/Git)

| Item | Verified value |
|---|---|
| Branch | `feature/wp-ltx-accel-06` |
| HEAD | `443aef3` — `perf(ltx): add measured BF16 compute profile` |
| Parent checkpoints | `b01b115` (UPSTREAM docs), `a0119f9` (EXEC docs), `4c8beb3` (runtime patch), `9fbd4fc` (profiles), `057a627` (Quick Generate) |
| Pre-existing dirty | `backend/app/preflight.py` `9469d33f…`; `backend/app/set_shot_prompts.py` `380ee4d7…` |
| Profiles | `baseline`, `safe`, `bf16`, `fast`, `quality`, `experimental`; default `baseline`; `MARY_LTX_DEFAULT_PROFILE` env can override |
| BF16 profile | `low_ram=true`, 8+3, bfloat16; worker requires `LTX2_COMPUTE_DTYPE=bfloat16` |
| Baseline profile | `low_ram=false` — preserves legacy behavior but is memory-unsafe for 97f |
| Runtime patch | `scripts/apply_ltx_runtime_patch.py`; node backup `generate.py.bak-wp-ltx-mem-02`; patch fields stage1/stage2/teacache |
| ComfyUI | 0.47.0, commit `4ff9e843…`; custom node 0.2.1, commit `d38b63a…` |
| MLX | 0.32.5; ltx 0.18.0, commit `f14dbf93…` |
| Migrations | Alembic head `0012`; production DB current `0011` |
| Tests (last) | 416 backend / 138 root / 14 UI / 2 browser; build PASS |
| GPU/services | No active GPU jobs; ports 8188/8000/8001/5173/5174 stopped in last check |

### 12.3. Runtime State (what was actually checked)

- Read-only production DB check: 6 projects / 68 shots / 94 jobs / 167 attempts /
  363 artifacts / 18 573 events; 0 active/running; 44 approved refs / 22 approved
  attempts. This is a local environment snapshot, not proof of production uptime.
- `alembic current` = `0011_mouth_calibrations`.
- WP-LTX-PRODUCTION-08 added a memory-lifecycle/A-B/preview report, no production code/default change.
- No GPU benchmark was run in DOCS-HISTORY-01.
- No production config/default/DB/migration changed.
- The current workspace has uncommitted reports and 2 pre-existing dirty files;
  those are preserved.

### 12.4. Active vs experimental vs default

| Category | Items |
|---|---|
| Active product | Backend/API, UI, queue/worker, series, exports, production plans, quick generation, continuation UI, thermal/memory admission |
| Experimental/opt-in | BF16 profile; FAST profile; quality/experimental profiles; voice/viseme; continuation preview |
| Default | `baseline` (distilled 8+3, `low_ram=false`, FP32 internals) |
| Rejected | FAST 8+2, FP16, 6+3, native MLX, custom kernels, VAE12 |
| Deferred | Stage-1 reuse, prefetch, selective precision, transformer caching, True Extend |

## 13. Open Issues & Technical Debt

| ID | Проблема | Влияние | Что проверено | Что осталось | Next |
|---|---|---|---|---|---|
| O1 | `baseline` default = `low_ram=false`; 97f blocked on 18 GiB | High: default job can OOM/swap | FAST-01 blocked run; safe profile works | Deployment policy; approval to set `MARY_LTX_DEFAULT_PROFILE=safe` | Set safe default only with explicit approval |
| O2 | BF16 output differs; no human approval | High for quality | PSNR 25.22/SSIM 0.872; visual contact coherent | Human first/mid/last review | Review before enabling `bf16` |
| O3 | ComfyUI BF16 360.7 not clean-rerun; direct 348.4 not substitute | Medium: production number uncertain | COMPUTE-05 value; ACCEL notes contamination risk | Clean Comfy BF16 97f paired run | Run one clean Comfy control |
| O4 | Target <350/<340 not met | Medium: performance goal | Best BF16 348.4 direct; Comfy 360.7 | Quality-preserving further optimization | No safe flag; profile cross-attn/AV/streaming |
| O5 | Worker-queue/3-job endurance not tested | High: production stability | 2 Comfy API jobs only | 3 jobs through real Mary queue | Separate acceptance test |
| O6 | True Extend/193–241 continuation NO-GO | High: product capability | v3 metrics fail figure/centroid; seam SSIM pass | Architecture choice + GPU preview + quality gate | Defer until gate passes |
| O7 | `0012_quick_generations` unapplied | High: Quick Generate schema not in production | Head/current check | Apply only with approval + backup | Separate deployment step |
| O8 | Full audit 04 NO-GO; remediation partial | High: production readiness | Stage 1–3 CPU; Stage 5 browser | Fresh full audit; GPU/queue acceptance | Re-audit before production |
| O9 | `fast`/`quality`/`experimental` selectable without quality gate | Medium: accidental bad render | Profiles code; FAST rejected | Guard/approval/UI warning | Add approval gate only if approved |
| O10 | Preexisting dirty `preflight.py`/`set_shot_prompts.py` | Medium: review noise/risk | Hashes stable | Intentionality/commit decision | Separate owner review |
| O11 | Docs stale (README/AGENTS/ROADMAP counts, old status) | Medium: onboarding | Audit noted 298/104 vs current 416/138 | Refresh docs after approval | Docs WP |
| O12 | Stage-1 reuse not integrated | Medium: preview/final workflow | Upstream support; external 18–20% | Artifact format/API/quality | Prototype without new storage |
| O13 | Prefetch/selective/caching not tested | Low/medium | Source/external evidence | Profiling/quality experiments | Only with new evidence |
| O14 | VAE/AV/audio residual Stage-2 cost | Medium | Q4 microbench; ~43 s remainder | Per-component profile | Measure cross-attn/AV/audio |
| O15 | BF16 Comfy env requirement easy to misconfigure | Medium: job failure | Worker fails closed | Deployment docs/checklist | Document/validate env |
| O16 | Prompt embedding cache not implemented | Medium: repeated-prompt cost | API no embeddings; ~11.5 s ceiling; ComfyUI exact cache | Upstream embeddings API or private patch | Do not patch private lifecycle without approval |
| O17 | 448×832 preview has +5.32 GB swap and lower detail | Medium: preview stability | 49f 141.7 s; preview only | 97f/quality gate | Keep preview-only |

## 14. Superseded Findings & Corrections

Исходные отчёты не переписаны; ниже — актуальная интерпретация.

| Первоначальное утверждение | Позднейшие данные | Актуальная интерпретация | Источники |
|---|---|---|---|
| ComfyUI 602.4 s vs Direct 411.8 s = ~190 s ComfyUI overhead | Controlled 425.7 vs 424.3; 49f 231.3 vs 238.0 | Historical 602.4 was memory pressure/swap, not graph overhead; backend parity | [MEM](WP_LTX_MEM_02_REPORT.md), [EXEC](WP_LTX_EXEC_03_REPORT.md) |
| Direct SAFE 411.8 s is current baseline | EXEC controlled 424.3 s; COMPUTE 424.3 | 411.8 is historical; controlled FP32 baseline 424.3; difference due environment/monitor | [FAST](WP_LTX_FAST_01_REPORT.md), [EXEC](WP_LTX_EXEC_03_REPORT.md) |
| BF16 354.1 s is the final direct number | ACCEL clean 348.4 s | Same BF16 config; 5.7 s/1.6% variance; 348.4 is clean control, not new optimization | [COMPUTE](WP_LTX_COMPUTE_05_REPORT.md), [ACCEL](WP_LTX_ACCEL_06_REPORT.md) |
| ComfyUI BF16 360.7 s can be compared/replaced by Direct 348.4 | Different paths; prior not clean-rerun | Do not substitute Direct for Comfy production; rerun clean Comfy if needed | [COMPUTE](WP_LTX_COMPUTE_05_REPORT.md), [ACCEL](WP_LTX_ACCEL_06_REPORT.md) |
| Encode peak 14.15 GB and overall 11.71 GB are one memory total | Different phases/methods; RSS 4.45 vs2.08 sampling | Report separately; don’t sum/add | [MEM](WP_LTX_MEM_02_REPORT.md), [EXEC](WP_LTX_EXEC_03_REPORT.md) |
| SAFE updated 563→411.8 is a clean optimization | Updates changed ComfyUI/MLX/workflow/patch; not paired | Historical implementation result; not algorithm evidence | [FAST](WP_LTX_FAST_01_REPORT.md) |
| FAST 330.2 s meets <350 target | Last-frame facial distortion | Sub-350 only with quality failure; target not met | [FAST](WP_LTX_FAST_01_REPORT.md), [EXEC](WP_LTX_EXEC_03_REPORT.md) |
| FP16 should be faster | 577.7 s, +4.48 GB swap, VAE 106 s | Regression; rejected | [MEM](WP_LTX_MEM_02_REPORT.md) |
| SOL-TAU 217.7 s is a 1.027× win | Output byte-identical; no stage effect | Run variance; not an optimization | [UPSTREAM](WP_LTX_UPSTREAM_04_REPORT.md) |
| VAE budget 12 gives ~1% | Output changed; peak +0.79 GB | Not adopted; not a clean win | [UPSTREAM](WP_LTX_UPSTREAM_04_REPORT.md) |
| `low_ram=false` is acceptable default | 97f blocked; 10/10 full renders pressure | `low_ram=true` required on 18 GiB; default remains legacy and unsafe | [FAST](WP_LTX_FAST_01_REPORT.md), [AUDIT](WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md) |
| `MARY_LTX_DEFAULT_PROFILE=safe` is set | Code default is `baseline`; env not set | Recommendation/deployment action only; verified code default baseline | [MEM REC](WP_LTX_MEM_02_RECOMMENDATIONS.md), `worker/render_profiles.py` |
| Audit 04 production readiness findings are current | Stage 1–3 addressed auth/memory/lifecycle partially; no fresh audit | Partially remediated; production readiness still NO-GO pending re-audit | [AUDIT](WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md), [Stage1](WP_MARY_STUDIO_STAGE_1_SECURITY_REPORT.md), [Stage2](WP_MARY_STUDIO_STAGE_2_RELIABILITY_REPORT.md) |
| README/AGENTS say “14 passed, 1 failed” / 298/104 | Current 416/138/14, browser 2 | Docs stale; use current verification | [AUDIT](WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md) |
| LTX reports dated 2026-11-09 are commit chronology | Actual commits `9fbd4fc…443aef3` 2026-12-01 | Document date vs commit date conflict; use commit for Git order | Git history |
| ACCEL earlier 354.1/360.7 values are clean | Stale BF16 process overlapped; clean controls 348.4/196.4 | Prior Comfy 360.7 not clean-rerun; clean direct supersedes for comparison | [ACCEL](WP_LTX_ACCEL_06_REPORT.md) |

## 15. Recommended Next Steps

### P0 — before any production use

1. **Human review of BF16**: first/middle/last frames, face, eyes, fur, background,
   temporal consistency. BF16 is not production-approved.
2. **Keep default `baseline`** until approval; if deploying SAFE/BF16, set
   `MARY_LTX_DEFAULT_PROFILE=safe`/`bf16` explicitly and start ComfyUI with
   `LTX2_COMPUTE_DTYPE=bfloat16` for BF16.
3. **Fresh full audit** after Stage 1–3: memory admission, worker auth, queue
   invariants, project scope, migration `0012`.
4. **Clean ComfyUI BF16 97f** paired run if 360.7 is used as a production number;
   do not substitute Direct 348.4.

### P1 — product reliability

5. Real worker-queue acceptance and **3 sequential jobs**; current evidence is
   2 ComfyUI API jobs only.
6. Apply `0012_quick_generations` only through the normal backup/approval process.
7. True Extend: choose architecture, run one GPU preview, pass figure/seam/identity
   gate before 193/241 frames.
8. Make quality profiles (`fast`, `quality`, `experimental`) explicit/guarded;
   FAST 8+2 remains rejected.

### P2 — further performance research

9. Profile the remaining ~43 s Stage-2 cross-attention/AV/audio/streaming; only
   then consider kernels.
10. Prototype Stage-1 reuse for preview→finish only; it cannot speed first render.
11. Selective precision/prefetch/caching only with new profiling/quality evidence;
    external data does not support them for 8+3 SAFE.
12. Refresh README/AGENTS/ROADMAP counts and state after the next approved checkpoint.

## 16. Source Index

### 16.1. LTX reports (18 Markdown + 7 CSV)

- FAST-01: [REPORT](WP_LTX_FAST_01_REPORT.md), [RECOMMENDATIONS](WP_LTX_FAST_01_RECOMMENDATIONS.md), [BASELINE_ENV](WP_LTX_FAST_01_BASELINE_ENV.md), [ENVIRONMENT](WP_LTX_FAST_01_ENVIRONMENT.md), [TEST_RESULTS](WP_LTX_FAST_01_TEST_RESULTS.md), [BENCHMARKS.csv](WP_LTX_FAST_01_BENCHMARKS.csv)
- MEM-02: [REPORT](WP_LTX_MEM_02_REPORT.md), [RECOMMENDATIONS](WP_LTX_MEM_02_RECOMMENDATIONS.md), [BENCHMARKS.csv](WP_LTX_MEM_02_BENCHMARKS.csv)
- EXEC-03: [REPORT](WP_LTX_EXEC_03_REPORT.md), [RECOMMENDATIONS](WP_LTX_EXEC_03_RECOMMENDATIONS.md), [BENCHMARKS.csv](WP_LTX_EXEC_03_BENCHMARKS.csv)
- UPSTREAM-04: [REPORT](WP_LTX_UPSTREAM_04_REPORT.md), [RECOMMENDATIONS](WP_LTX_UPSTREAM_04_RECOMMENDATIONS.md), [BENCHMARKS.csv](WP_LTX_UPSTREAM_04_BENCHMARKS.csv)
- COMPUTE-05: [REPORT](WP_LTX_COMPUTE_05_REPORT.md), [RECOMMENDATIONS](WP_LTX_COMPUTE_05_RECOMMENDATIONS.md), [BENCHMARKS.csv](WP_LTX_COMPUTE_05_BENCHMARKS.csv)
- ACCEL-06: [REPORT](WP_LTX_ACCEL_06_REPORT.md), [RECOMMENDATIONS](WP_LTX_ACCEL_06_RECOMMENDATIONS.md), [BENCHMARKS.csv](WP_LTX_ACCEL_06_BENCHMARKS.csv)
- PRODUCTION-08: [REPORT](WP_LTX_PRODUCTION_08_REPORT.md), [RECOMMENDATIONS](WP_LTX_PRODUCTION_08_RECOMMENDATIONS.md), [BENCHMARKS.csv](WP_LTX_PRODUCTION_08_BENCHMARKS.csv)

### 16.2. Product, reliability, quality and audit reports (20 Markdown)

- [WP_ACCEPTANCE_01_REPORT.md](WP_ACCEPTANCE_01_REPORT.md)
- [WP_CLEANUP_01_REPORT.md](WP_CLEANUP_01_REPORT.md)
- [WP_CLEANUP_01_EXEC_REPORT.md](WP_CLEANUP_01_EXEC_REPORT.md)
- [WP_QUALITY_06_REPORT.md](WP_QUALITY_06_REPORT.md)
- [WP_RENDER_PERFORMANCE_01_REPORT.md](WP_RENDER_PERFORMANCE_01_REPORT.md)
- [WP_RENDER_SAFETY_01_REPORT.md](WP_RENDER_SAFETY_01_REPORT.md)
- [WP_STABILIZE_01_REPORT.md](WP_STABILIZE_01_REPORT.md)
- [WP_STABILIZE_02_REPORT.md](WP_STABILIZE_02_REPORT.md)
- [WP_STABILIZE_02A_REPORT.md](WP_STABILIZE_02A_REPORT.md)
- [WP_UI_FIX_01_REPORT.md](WP_UI_FIX_01_REPORT.md)
- [WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md](WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md)
- [WP_MARY_STUDIO_QUALITY_07_REPORT.md](WP_MARY_STUDIO_QUALITY_07_REPORT.md)
- [WP_MARY_STUDIO_PERFORMANCE_08_REPORT.md](WP_MARY_STUDIO_PERFORMANCE_08_REPORT.md)
- [WP_MARY_STUDIO_ACCEPTANCE_09_REPORT.md](WP_MARY_STUDIO_ACCEPTANCE_09_REPORT.md)
- [WP_MARY_STUDIO_STAGE_1_SECURITY_REPORT.md](WP_MARY_STUDIO_STAGE_1_SECURITY_REPORT.md)
- [WP_MARY_STUDIO_STAGE_2_RELIABILITY_REPORT.md](WP_MARY_STUDIO_STAGE_2_RELIABILITY_REPORT.md)
- [WP_MARY_STUDIO_STAGE_3_PRODUCT_REPORT.md](WP_MARY_STUDIO_STAGE_3_PRODUCT_REPORT.md)
- [WP_MARY_STUDIO_STAGE_3_CONTINUATION_FEASIBILITY.md](WP_MARY_STUDIO_STAGE_3_CONTINUATION_FEASIBILITY.md)
- [WP_MARY_STUDIO_STAGE_6F_REPORT.md](WP_MARY_STUDIO_STAGE_6F_REPORT.md)
- [WP_MARY_STUDIO_CHECKPOINT_06_REPORT.md](WP_MARY_STUDIO_CHECKPOINT_06_REPORT.md), [CHECKPOINT_11](WP_MARY_STUDIO_CHECKPOINT_11_REPORT.md)

### 16.3. Continuation, thermal and voice (13 Markdown)

- Continuation: [01](WP_VIDEO_CONTINUATION_01_REPORT.md), [02](WP_VIDEO_CONTINUATION_02_REPORT.md), [02A](WP_VIDEO_CONTINUATION_02A_REPORT.md), [02B](WP_VIDEO_CONTINUATION_02B_REPORT.md), [02C](WP_VIDEO_CONTINUATION_02C_REPORT.md), [03](WP_VIDEO_CONTINUATION_03_REPORT.md), [03R](WP_VIDEO_CONTINUATION_03R_REPORT.md)
- Thermal: [03 REPORT](WP_THERMAL_03_REPORT.md), [03 TEST RESULTS](WP_THERMAL_03_TEST_RESULTS.md)
- Voice: [02](WP_VOICE_02_REPORT.md), [03](WP_VOICE_03_REPORT.md), [04](WP_VOICE_04_REPORT.md), [06](WP_VOICE_06_REPORT.md)

### 16.4. NLB reports, manifests and external supporting documents (3 report Markdown + 2 manifests + 3 external)

- [WP_NINE_LIVES_REBOOT_REPORT.md](WP_NINE_LIVES_REBOOT_REPORT.md)
- [STAGE_1_2_COMMIT_MANIFEST.md](STAGE_1_2_COMMIT_MANIFEST.md)
- [STAGE_4_CHANGES_MANIFEST.md](STAGE_4_CHANGES_MANIFEST.md)
- [MIGRATION-REPORT.md](../MIGRATION-REPORT.md)
- [NINE_LIVES_BAND_IMPORT_REPORT.md](../NINE_LIVES_BAND_IMPORT_REPORT.md), [nine_lives/IMPORT-REPORT.md](../nine_lives/IMPORT-REPORT.md)

### 16.5. Architecture and decision sources

- [ARCHITECTURE.md](../ARCHITECTURE.md), [DECISIONS.md](../DECISIONS.md), [ROADMAP_MARY_STUDIO.md](../ROADMAP_MARY_STUDIO.md), [ENV-AUDIT.md](../ENV-AUDIT.md), [OPEN_QUESTIONS.md](../OPEN_QUESTIONS.md)
- [AGENTS.md](../../AGENTS.md) — legacy WP status and rules
- [STAGE_3_E2E.md](../STAGE_3_E2E.md)

### 16.6. Source-integrity note

Все 54 Markdown-файла в `docs/REPORTS`, 7 benchmark CSV и 2 manifest просмотрены
для инвентаризации. Ссылки в этом документе проверены на существование файлов.
Числа взяты из первичных отчётов; где отчёты расходятся, это указано в §14.
Отчёты не переписаны. Текущий репозиторий содержит 2 pre-existing dirty-файла и
незакоммиченные отчёты; это зафиксировано, но не менялось.

### 16.7. File-level inventory (all files in `docs/REPORTS`)

`R` = REPORT, `REC` = RECOMMENDATIONS, `B` = benchmark CSV, `E` = environment/test
support, `M` = manifest. Dates are document dates; the LTX commit-date discrepancy
is noted in §14.

| File | Group | Role / purpose | Date |
|---|---|---|---|
| [WP_LTX_FAST_01_REPORT.md](WP_LTX_FAST_01_REPORT.md) | LTX FAST-01 | R: profiles, GPU matrix, memory | 2026-11-09 |
| [WP_LTX_FAST_01_RECOMMENDATIONS.md](WP_LTX_FAST_01_RECOMMENDATIONS.md) | LTX FAST-01 | REC: SAFE/FAST/native decision | 2026-11-09 |
| [WP_LTX_FAST_01_BASELINE_ENV.md](WP_LTX_FAST_01_BASELINE_ENV.md) | LTX FAST-01 | E: baseline environment | 2026-11-09 |
| [WP_LTX_FAST_01_ENVIRONMENT.md](WP_LTX_FAST_01_ENVIRONMENT.md) | LTX FAST-01 | E: runtime update record | 2026-11-09 |
| [WP_LTX_FAST_01_TEST_RESULTS.md](WP_LTX_FAST_01_TEST_RESULTS.md) | LTX FAST-01 | E: tests | 2026-11-09 |
| [WP_LTX_FAST_01_BENCHMARKS.csv](WP_LTX_FAST_01_BENCHMARKS.csv) | LTX FAST-01 | B | 2026-11-09 |
| [WP_LTX_MEM_02_REPORT.md](WP_LTX_MEM_02_REPORT.md) | LTX MEM-02 | R: memory/FP16/6+3/runtime patch | 2026-11-09 |
| [WP_LTX_MEM_02_RECOMMENDATIONS.md](WP_LTX_MEM_02_RECOMMENDATIONS.md) | LTX MEM-02 | REC | 2026-11-09 |
| [WP_LTX_MEM_02_BENCHMARKS.csv](WP_LTX_MEM_02_BENCHMARKS.csv) | LTX MEM-02 | B | 2026-11-09 |
| [WP_LTX_EXEC_03_REPORT.md](WP_LTX_EXEC_03_REPORT.md) | LTX EXEC-03 | R: controlled Direct/ComfyUI | 2026-11-09 |
| [WP_LTX_EXEC_03_RECOMMENDATIONS.md](WP_LTX_EXEC_03_RECOMMENDATIONS.md) | LTX EXEC-03 | REC | 2026-11-09 |
| [WP_LTX_EXEC_03_BENCHMARKS.csv](WP_LTX_EXEC_03_BENCHMARKS.csv) | LTX EXEC-03 | B | 2026-11-09 |
| [WP_LTX_UPSTREAM_04_REPORT.md](WP_LTX_UPSTREAM_04_REPORT.md) | LTX UPSTREAM-04 | R: upstream flags | 2026-11-09 |
| [WP_LTX_UPSTREAM_04_RECOMMENDATIONS.md](WP_LTX_UPSTREAM_04_RECOMMENDATIONS.md) | LTX UPSTREAM-04 | REC | 2026-11-09 |
| [WP_LTX_UPSTREAM_04_BENCHMARKS.csv](WP_LTX_UPSTREAM_04_BENCHMARKS.csv) | LTX UPSTREAM-04 | B | 2026-11-09 |
| [WP_LTX_COMPUTE_05_REPORT.md](WP_LTX_COMPUTE_05_REPORT.md) | LTX COMPUTE-05 | R: Q4/attention/BF16 | 2026-11-09 |
| [WP_LTX_COMPUTE_05_RECOMMENDATIONS.md](WP_LTX_COMPUTE_05_RECOMMENDATIONS.md) | LTX COMPUTE-05 | REC | 2026-11-09 |
| [WP_LTX_COMPUTE_05_BENCHMARKS.csv](WP_LTX_COMPUTE_05_BENCHMARKS.csv) | LTX COMPUTE-05 | B | 2026-11-09 |
| [WP_LTX_ACCEL_06_REPORT.md](WP_LTX_ACCEL_06_REPORT.md) | LTX ACCEL-06 | R: prefetch/selective/cache/stage reuse | 2026-11-09 |
| [WP_LTX_ACCEL_06_RECOMMENDATIONS.md](WP_LTX_ACCEL_06_RECOMMENDATIONS.md) | LTX ACCEL-06 | REC | 2026-11-09 |
| [WP_LTX_ACCEL_06_BENCHMARKS.csv](WP_LTX_ACCEL_06_BENCHMARKS.csv) | LTX ACCEL-06 | B | 2026-11-09 |
| [WP_LTX_PRODUCTION_08_REPORT.md](WP_LTX_PRODUCTION_08_REPORT.md) | LTX PRODUCTION-08 | R: memory/cache/BF16/preview | 2026-12-01 |
| [WP_LTX_PRODUCTION_08_RECOMMENDATIONS.md](WP_LTX_PRODUCTION_08_RECOMMENDATIONS.md) | LTX PRODUCTION-08 | REC | 2026-12-01 |
| [WP_LTX_PRODUCTION_08_BENCHMARKS.csv](WP_LTX_PRODUCTION_08_BENCHMARKS.csv) | LTX PRODUCTION-08 | B | 2026-12-01 |
| [WP_ACCEPTANCE_01_REPORT.md](WP_ACCEPTANCE_01_REPORT.md) | WP-ACCEPTANCE-01 | R: functional acceptance | 2026-11-05 |
| [WP_CLEANUP_01_REPORT.md](WP_CLEANUP_01_REPORT.md) | WP-CLEANUP-01 | R: cleanup dry-run | 2026-11-05 |
| [WP_CLEANUP_01_EXEC_REPORT.md](WP_CLEANUP_01_EXEC_REPORT.md) | WP-CLEANUP-01-EXEC | R: cleanup execution | 2026-11-05 |
| [WP_QUALITY_06_REPORT.md](WP_QUALITY_06_REPORT.md) | WP-QUALITY-06 | R: Night Shift prep/audio | 2026-11-05 |
| [WP_RENDER_PERFORMANCE_01_REPORT.md](WP_RENDER_PERFORMANCE_01_REPORT.md) | WP-RENDER-PERFORMANCE-01 | R: memory/performance audit | 2026-11-08 |
| [WP_RENDER_SAFETY_01_REPORT.md](WP_RENDER_SAFETY_01_REPORT.md) | WP-RENDER-SAFETY-01 | R: backup/readiness | 2026-11-08 |
| [WP_STABILIZE_01_REPORT.md](WP_STABILIZE_01_REPORT.md) | WP-STABILIZE-01 | R: recovery/git baseline | 2026-11-05 |
| [WP_STABILIZE_02_REPORT.md](WP_STABILIZE_02_REPORT.md) | WP-STABILIZE-02 | R: test isolation | 2026-11-05 |
| [WP_STABILIZE_02A_REPORT.md](WP_STABILIZE_02A_REPORT.md) | WP-STABILIZE-02A | R: isolation hardening | 2026-11-05 |
| [WP_UI_FIX_01_REPORT.md](WP_UI_FIX_01_REPORT.md) | WP-UI-FIX-01 | R: project navigation | 2026-11-05 |
| [WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md](WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md) | AUDIT-04 | R: full read-only audit | 2026-11-09 |
| [WP_MARY_STUDIO_QUALITY_07_REPORT.md](WP_MARY_STUDIO_QUALITY_07_REPORT.md) | QUALITY-07 | R: Stage 4A–4C | 2026-11-09 |
| [WP_MARY_STUDIO_PERFORMANCE_08_REPORT.md](WP_MARY_STUDIO_PERFORMANCE_08_REPORT.md) | PERFORMANCE-08 | R: Stage 4D | 2026-11-09 |
| [WP_MARY_STUDIO_ACCEPTANCE_09_REPORT.md](WP_MARY_STUDIO_ACCEPTANCE_09_REPORT.md) | ACCEPTANCE-09 | R: Stage 5 | 2026-11-09 |
| [WP_MARY_STUDIO_STAGE_1_SECURITY_REPORT.md](WP_MARY_STUDIO_STAGE_1_SECURITY_REPORT.md) | STAGE-1 | R: auth/backup/scope | 2026-11-09 |
| [WP_MARY_STUDIO_STAGE_2_RELIABILITY_REPORT.md](WP_MARY_STUDIO_STAGE_2_RELIABILITY_REPORT.md) | STAGE-2 | R: reliability/memory | 2026-11-09 |
| [WP_MARY_STUDIO_STAGE_3_PRODUCT_REPORT.md](WP_MARY_STUDIO_STAGE_3_PRODUCT_REPORT.md) | STAGE-3 | R: product/CPU E2E | 2026-11-09 |
| [WP_MARY_STUDIO_STAGE_3_CONTINUATION_FEASIBILITY.md](WP_MARY_STUDIO_STAGE_3_CONTINUATION_FEASIBILITY.md) | STAGE-3.5 | R: continuation feasibility | 2026-11-09 |
| [WP_MARY_STUDIO_STAGE_6F_REPORT.md](WP_MARY_STUDIO_STAGE_6F_REPORT.md) | STAGE-6F | R: Quick Generate | 2026-11-09 |
| [WP_MARY_STUDIO_CHECKPOINT_06_REPORT.md](WP_MARY_STUDIO_CHECKPOINT_06_REPORT.md) | CHECKPOINT-06 | R: commit checkpoint | 2026-11-09 |
| [WP_MARY_STUDIO_CHECKPOINT_11_REPORT.md](WP_MARY_STUDIO_CHECKPOINT_11_REPORT.md) | CHECKPOINT-11 | R: git/Obsidian sync | 2026-11-09 |
| [STAGE_1_2_COMMIT_MANIFEST.md](STAGE_1_2_COMMIT_MANIFEST.md) | STAGE 1/2 | M: commit allowlist | — |
| [STAGE_4_CHANGES_MANIFEST.md](STAGE_4_CHANGES_MANIFEST.md) | STAGE 4 | M: change allowlist | — |
| [WP_VIDEO_CONTINUATION_01_REPORT.md](WP_VIDEO_CONTINUATION_01_REPORT.md) | VIDEO-01 | R: feasibility | 2026-11-09 |
| [WP_VIDEO_CONTINUATION_02_REPORT.md](WP_VIDEO_CONTINUATION_02_REPORT.md) | VIDEO-02 | R: MVP | 2026-11-09 |
| [WP_VIDEO_CONTINUATION_02A_REPORT.md](WP_VIDEO_CONTINUATION_02A_REPORT.md) | VIDEO-02A | R: UI/POC-A | 2026-11-09 |
| [WP_VIDEO_CONTINUATION_02B_REPORT.md](WP_VIDEO_CONTINUATION_02B_REPORT.md) | VIDEO-02B | R: quality review | 2026-11-09 |
| [WP_VIDEO_CONTINUATION_02C_REPORT.md](WP_VIDEO_CONTINUATION_02C_REPORT.md) | VIDEO-02C | R: prompt A/B | 2026-11-09 |
| [WP_VIDEO_CONTINUATION_03_REPORT.md](WP_VIDEO_CONTINUATION_03_REPORT.md) | VIDEO-03 | R: final MVP gate | 2026-11-09 |
| [WP_VIDEO_CONTINUATION_03R_REPORT.md](WP_VIDEO_CONTINUATION_03R_REPORT.md) | VIDEO-03R | R: v3 preview | 2026-11-09 |
| [WP_THERMAL_03_REPORT.md](WP_THERMAL_03_REPORT.md) | THERMAL-03 | R: thermal validation | 2026-11-04/05 |
| [WP_THERMAL_03_TEST_RESULTS.md](WP_THERMAL_03_TEST_RESULTS.md) | THERMAL-03 | E: thermal tests | 2026-11-04 |
| [WP_VOICE_02_REPORT.md](WP_VOICE_02_REPORT.md) | VOICE-02 | R: audio import/MVP | 2026-11-04 |
| [WP_VOICE_03_REPORT.md](WP_VOICE_03_REPORT.md) | VOICE-03 | R: first talking preview | 2026-11-04 |
| [WP_VOICE_04_REPORT.md](WP_VOICE_04_REPORT.md) | VOICE-04 | R: mouth engine v2 | 2026-11-04 |
| [WP_VOICE_06_REPORT.md](WP_VOICE_06_REPORT.md) | VOICE-06 | R: viseme blend | 2026-11-05 |
| [WP_NINE_LIVES_REBOOT_REPORT.md](WP_NINE_LIVES_REBOOT_REPORT.md) | NLB-REBOOT | R: reboot production | 2026-11-08 |

## Декабрь 2026 (дополнение от 2026-12-26)

| Дата | Что изменилось | Где описано |
|---|---|---|
| 07.12 | Профиль LTX по умолчанию: сначала `safe`, в тот же день `bf16` после просмотра человеком | DECISIONS §4.31, §4.33 |
| 07.12 | Короткие паузы `adaptive` вместо долгого остывания | §4.32 |
| 07.12 | Воркер ходит только в `/api/worker/*` | §4.34 |
| 07.12 | Стартовый кадр по 1–5 референсам (FLUX.2 klein), рендер под звук проекта (a2v) | §4.35, §4.36 |
| 08.12 | Редизайн интерфейса R0–R8 | отчёты `WP_UI_REDESIGN_*` |
| 08.12 | Локальное сравнение видеомоделей; решили остаться на LTX-2.3 | [evidence/model-comparison.md](../evidence/model-comparison.md) |
| 09.12 | Гигиена репозитория, README, сверка чисел | [evidence/hygiene.md](../evidence/hygiene.md), [RESUME_CLAIMS.md](../RESUME_CLAIMS.md) |
| 11.12 | Кэш промпта и послойная Gemma; правила постановки; принципы анимации | [WP_LTX_PROMPT_CACHE_01](WP_LTX_PROMPT_CACHE_01.md), [WP_DIRECTION_AND_DEPTH_01](WP_DIRECTION_AND_DEPTH_01.md) |
| 19–20.12 | Горизонтальный экспорт, EDL-резка, звуковые эффекты, импорт дубля, точная обрезка, LTX без ComfyUI | коммиты `f846998`…`dddeebd` |
| 22.12 | Черновик шота в Blender и рендер по глубине | §4.37, [WP_BLOCKOUT_01_REPORT](WP_BLOCKOUT_01_REPORT.md) |
| 25.12 | Конечный кадр, FLUX 3 Klein, бюджет декодера, LTX-2.5 по умолчанию на другом открытом паке | §4.38 |
| 26.12 | a2v на LTX-2.5 (без рендера), каталог движений, сверка поз, звери и птицы, заметки Obsidian | §4.39–§4.41 |

Миграций в декабре не добавляли; `0012_quick_generations` применена к рабочей базе.
