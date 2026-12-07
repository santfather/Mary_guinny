# Mary Studio — Project Status Summary

> **Актуально на:** 2026-12-01. **Ветка:** `feature/wp-ltx-accel-06`,
> HEAD `443aef3`. **Полная история:** [PROJECT_TECHNICAL_HISTORY.md](PROJECT_TECHNICAL_HISTORY.md).

## 1. Что это за проект

Mary Studio — локальная система производства видео на MacBook Pro M3 Pro
(18 GiB) с ComfyUI/LTX-2.3 MLX Q4 в роли GPU-executor. Система управляет
проектами, персонажами, сценами, шотами, референсами, композициями, стартовыми
кадрами, очередью рендера, ревью попыток, экспортом и вспомогательными
инструментами. GPU-часть отделена от management plane: backend/API/UI отвечают
за данные и очередь, ComfyUI/MLX — за вычисления.

Базовые документы: [ARCHITECTURE.md](../ARCHITECTURE.md) (v1.3),
[DECISIONS.md](../DECISIONS.md) (§4.1–§4.30), [ROADMAP_MARY_STUDIO.md](../ROADMAP_MARY_STUDIO.md).

## 2. Ключевые реализованные компоненты

| Компонент | Что уже есть |
|---|---|
| Backend/API | FastAPI, SQLAlchemy 2, Alembic, auth/project scope, lifecycle, security headers, health/version |
| Data | PostgreSQL: проекты, персонажи, референсы, сцены, шоты, композиции, jobs, attempts, artifacts, events, series, production plans, quick generations |
| Storage | Content-addressed blobs, immutable artifacts, provenance S12 |
| Queue/worker | PostgreSQL queue, lease/heartbeat/reaper, cancel/retry, recovery через `external_id`/`/history`, thermal/memory admission |
| Render | LTX adapter → ComfyUI `/prompt` → MLX pipeline → `/history` → `/view` → ffprobe → artifact |
| UI | Проекты, персонажи/библиотека, шоты/композиции, jobs, attempts, exports, plan, series, quick generate |
| Product features | Ревью попыток, экспорт 1080×1920, production plans, voice/viseme, continuation UI, presets, Quick Generate |
| GPU optimization | SAFE/BF16/fast/quality/experimental profiles; runtime patch; benchmark harness |
| Tests | Backend 416, root 138, UI 14, browser 2 (последний прогон); build PASS |

## 3. Что работает сейчас

- Проект → шот → стартовый кадр → render job → ComfyUI → artifact → review →
  approve/reject → export: основной CPU/browser путь подтверждён.
- Очередь с lease/heartbeat/reaper и recovery после рестарта worker проверена на
  CPU/mock и одном live recovery-сценарии.
- Thermal guard, memory/swap admission, cancel/retry, series runs, Quick Generate,
  continuation UI и экспорт реализованы.
- SAFE 8+3 (`low_ram=true`) — рабочий memory-safe режим; BF16 — opt-in,
  требует `LTX2_COMPUTE_DTYPE=bfloat16` в ComfyUI.
- Production DB в проверенном окружении: `0011_mouth_calibrations`; Alembic head
  `0012_quick_generations` ещё не применена.
- GPU/ComfyUI остановлены; production defaults не переключены.

## 4. Главные достигнутые результаты

| Результат | Значение | Статус |
|---|---:|---|
| SAFE 8+3, FP32 Direct, 97f | 424.3 s controlled | VERIFIED historical control |
| SAFE 8+3, FP32 ComfyUI, 97f | 425.7 s controlled | VERIFIED historical control |
| BF16 Direct, 97f | 354.1 s (COMPUTE-05); 348.4 s clean | EXPERIMENTAL |
| BF16 ComfyUI, 97f | 360.7 s (COMPUTE-05, не clean-rerun) | EXPERIMENTAL |
| BF16 Stage 2 | 180.1 s; clean 175.8 s | EXPERIMENTAL |
| FAST 8+2, 97f | 330.2 s | REJECTED по качеству |
| FP16, 97f | 577.7 s, +4.48 GB swap | REJECTED |
| Target <350 s без ухудшения SAFE | не достигнут | NO-GO |

**Что именно улучшилось:** BF16 attention/FFN даёт 15–17% на 97f (FP32-internal
→ BF16). Историческое обновление runtime дало SAFE 563→411.8 s, но это не paired
эксперимент. `low_ram=true` устраняет блокировку по памяти, но не ускоряет сам
по себе. 348.4 s clean — тот же BF16-конфиг, не новая оптимизация.

## 5. Последние существенные изменения

- **Quick Generate** (`057a627`): standalone image-to-video с существующим worker,
  миграция `0012` в коде, UI и browser E2E.
- **Stage 1–3** (`3692370`): auth/project scope, backup/restore, memory admission,
  lifecycle, CPU E2E, continuation feasibility.
- **Stage 4–5** (`54d95d7`): quality/performance fixes, browser/worker/security
  acceptance.
- **LTX** (`9fbd4fc…443aef3`): render profiles, reproducible runtime patch,
  controlled Direct/ComfyUI, upstream flag screen, BF16 profile.
- Отчёты LTX датированы 2026-11-09, но коммиты — 2026-12-01; это расхождение
  зафиксировано в полной истории.

## 6. Текущие ограничения

- ~~Production default `baseline` = `low_ram=false`~~ — закрыто 2026-12-07
  (WP-HYGIENE-01, DECISIONS §4.31): default теперь `safe` (`low_ram=true`);
  `baseline` только явно или через `MARY_LTX_DEFAULT_PROFILE`.
- BF16 output численно отличается: PSNR 25.22 dB / SSIM 0.872; **human review
  не выполнен**, поэтому BF16 не production-approved.
- Target <350 s не достигнут; 340 s — тем более.
- ComfyUI BF16 360.7 s не был clean-rerun; Direct 348.4 s нельзя подставлять
  вместо ComfyUI production-числа.
- True Extend/193–241-frame continuation — NO-GO: v3 preview провалил figure/
  centroid gate.
- Production audit 04 (NO-GO) закрыт Stage 1–3 лишь частично; повторный полный
  аудит не записан.
- PRODUCTION-08: BF16 A/B готов, но human review не выполнен; prompt cache / early
  rejection / FPS interpolation не внедрены; 448×832 preview имеет +5.32 GB swap.
- Worker queue/3 sequential jobs и full GPU acceptance — не проверены в docs-WP.
- 2 pre-existing dirty-файла (`preflight.py`, `set_shot_prompts.py`) и
  незакоммиченные отчёты сохраняются.

## 7. Экспериментальные функции

| Функция | Статус |
|---|---|
| `bf16` profile | EXPERIMENTAL; 15–17% быстрее, human review pending |
| `fast` profile (8+2) | REJECTED по качеству, но код присутствует |
| `quality`/`experimental` profiles | NOT GPU-VALIDATED |
| Voice/viseme | IMPLEMENTED, не production-approved |
| Continuation UI/preview | CPU/UI реализовано; final NO-GO |
| Quick Generate | IMPLEMENTED; live GPU quality NOT VERIFIED |
| Stage-1 reuse | DEFERRED (preview/final only) |
| Prefetch/selective/caching | NOT TESTED / DEFERRED |

## 8. Ближайшие технические приоритеты

1. **Human review BF16** (first/middle/last, face, eyes, fur, background).
2. **Clean ComfyUI BF16 97f** paired run, если 360.7 используется как production.
3. ~~**Memory-safe deployment decision**~~ — выполнено 2026-12-07: default
   `safe` (DECISIONS §4.31, WP-HYGIENE-01).
4. **Fresh full audit** после Stage 1–3 + применить `0012` через backup/approval.
5. **Worker queue + 3 sequential jobs**; текущее evidence — 2 ComfyUI API jobs.
6. **True Extend gate** (architecture choice + GPU preview + quality metrics).
7. **Документация:** обновить README/AGENTS/ROADMAP, которые отстают от текущих
   тестов и статусов.

## 9. Полная история

Архитектурная эволюция, полный Work Package Registry, LTX deep dive, таблицы
benchmark, rejected/deferred подходы, superseded findings и Source Index:
[PROJECT_TECHNICAL_HISTORY.md](PROJECT_TECHNICAL_HISTORY.md).

## 10. Проверки этого документа

- Инвентаризация: **54 Markdown-отчёта**, **7 benchmark CSV**, **2 manifest**,
  3 отчёта вне `docs/REPORTS`.
- Ссылки на все исходные отчёты проверены на существование файлов.
- Числа сверены с отчётами; несопоставимые benchmark помечены.
- Код, БД, миграции, GPU и production defaults не изменялись.
