# Документация Mary Studio — карта

> Обновлено: 2026-12-09. Этот файл — точка входа в `docs/`. Если документ ниже
> противоречит более новому, верить более новому и поправить карту.

## С чего начать

1. **[REPORTS/PROJECT_STATUS_SUMMARY.md](REPORTS/PROJECT_STATUS_SUMMARY.md)** — актуальное состояние проекта (что работает, ограничения, приоритеты).
2. [../AGENTS.md](../AGENTS.md) — обязательные правила работы (люди и ИИ-агенты).
3. [DECISIONS.md](DECISIONS.md) — утверждённые решения (S1–S20, §4.1–§4.31, D1–D8). Источник правды для схемы, API и поведения.
4. [ARCHITECTURE.md](ARCHITECTURE.md) — исходный архитектурный baseline v1.3 (исторический; уточнён решениями в DECISIONS).
5. [REPORTS/PROJECT_TECHNICAL_HISTORY.md](REPORTS/PROJECT_TECHNICAL_HISTORY.md) — полная история, реестр WP, LTX-бенчмарки.

## Планы и вопросы

| Документ | Статус |
|---|---|
| [ROADMAP_MARY_STUDIO.md](ROADMAP_MARY_STUDIO.md) | Пакеты WP-00…WP-11, WP-N*; §6 — статус на 2026-11-04 (устарел, см. сводку) |
| [WP_MARY_STUDIO_MASTER_REMEDIATION_PLAN_05.md](WP_MARY_STUDIO_MASTER_REMEDIATION_PLAN_05.md) | План Stage 1–3; Stage 1–3 выполнены (отчёты STAGE_1/2/3) |
| [UNIFICATION_PLAN.md](UNIFICATION_PLAN.md) | Черновик Mary × VOICE_SYNTEZ, ждёт Gate S0; см. фактчек ниже |
| [UNIFICATION_FACTCHECK.md](UNIFICATION_FACTCHECK.md) | Сверка §2 плана с текущим кодом (2026-12-07) |
| [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md) | Открытые вопросы к человеку |
| [archive/i_will_do_it_later.md](archive/i_will_do_it_later.md) | Личный бэклог на 2026-11-04 (архив) |

## Предложения (`PROPOSALS/`)

Статус в самих файлах часто не обновлялся; актуальный статус — здесь.

| Документ | Фактический статус |
|---|---|
| [MARY_STUDIO_INTEGRATION.md](PROPOSALS/MARY_STUDIO_INTEGRATION.md) | Одобрено как основа проекта |
| [WP-05A_VISUAL_SCENE_PLAN.md](PROPOSALS/WP-05A_VISUAL_SCENE_PLAN.md) | Реализовано (2026-10-26, S19) |
| [MAESTRO_CAPABILITY_AUDIT.md](PROPOSALS/MAESTRO_CAPABILITY_AUDIT.md), [MAESTRO_LICENSE_REVIEW.md](PROPOSALS/MAESTRO_LICENSE_REVIEW.md), [MAESTRO_INTEGRATION_ROADMAP.md](PROPOSALS/MAESTRO_INTEGRATION_ROADMAP.md) | Выполнено: WP-M0…WP-M8 (2026-11-04), lip sync — только интерфейс |
| [THERMAL_RENDER_AUDIT.md](PROPOSALS/THERMAL_RENDER_AUDIT.md), [THERMAL_SAFE_SCHEDULER.md](PROPOSALS/THERMAL_SAFE_SCHEDULER.md) | Реализовано (DECISIONS §4.16–§4.17) |
| [THERMAL_GPU_ACCEPTANCE_PLAN.md](PROPOSALS/THERMAL_GPU_ACCEPTANCE_PLAN.md) | Выполнено 2026-11-04 |
| [WP_VOICE_02_MOUTH_ANIMATION.md](PROPOSALS/WP_VOICE_02_MOUTH_ANIMATION.md), [VISEME_FRAME_BLEND_V1.md](PROPOSALS/VISEME_FRAME_BLEND_V1.md) | Реализовано (§4.18–§4.21), заморожено как экспериментальное (§4.22) |
| [LIPSYNC_ENGINE_EVALUATION.md](PROPOSALS/LIPSYNC_ENGINE_EVALUATION.md) | Ожидает решения (Q-01: движок не выбран) |
| [RENDER_ENERGY_BENCHMARK.md](PROPOSALS/RENDER_ENERGY_BENCHMARK.md) | План; запуск в файле не отмечен (замеры энергопотребления см. WP_RENDER_PERFORMANCE_01 и WP_LTX_*) |
| `GUINNESS_NIGHT_SHIFT_*` (plan, references, audio, render config, acceptance, manifests, srt) | Производственный пакет серии «Guinness: Night Shift»; preflight выполнен, production не запускался |

## Отчёты (`REPORTS/`), по направлениям

- **Сводка и история:** PROJECT_STATUS_SUMMARY, PROJECT_TECHNICAL_HISTORY, STAGE_1_2_COMMIT_MANIFEST, STAGE_4_CHANGES_MANIFEST.
- **Stage-пакеты Mary Studio:** WP_MARY_STUDIO_FULL_AUDIT_04 → STAGE_1_SECURITY → STAGE_2_RELIABILITY → STAGE_3_PRODUCT / STAGE_3_CONTINUATION_FEASIBILITY → CHECKPOINT_06 → QUALITY_07 → PERFORMANCE_08 → ACCEPTANCE_09 → CHECKPOINT_11 → STAGE_6F (Quick Generate).
- **LTX-производительность:** WP_LTX_FAST_01 → MEM_02 → EXEC_03 → UPSTREAM_04 → COMPUTE_05 → ACCEL_06 → PRODUCTION_08 → GUINNESS_10 (каждый: REPORT + RECOMMENDATIONS + BENCHMARKS.csv); WP_RENDER_PERFORMANCE_01, WP_RENDER_SAFETY_01.
- **Продолжение из видео:** WP_VIDEO_CONTINUATION_01 → 02 → 02A/02B/02C → 03 → 03R (иллюстрации в `REPORTS/assets/`).
- **Голос и рот:** WP_VOICE_02, 03, 04, 06.
- **Thermal:** WP_THERMAL_03 (+ TEST_RESULTS).
- **Стабилизация и уборка:** WP_STABILIZE_01, 02, 02A; WP_CLEANUP_01 (+ EXEC); WP_ACCEPTANCE_01; WP_UI_FIX_01.
- **Серии:** WP_QUALITY_06 (Night Shift), WP_NINE_LIVES_REBOOT.

## Аудиты (`AUDITS/`, WP-AUDIT-01, 2026-11-05)

PROJECT_AUDIT_2026_11 (сводный), OPEN_RISKS, DATABASE_INTEGRITY, STORAGE_INVENTORY, COMPONENT_INVENTORY, CLEANUP_CANDIDATES, CLEANUP_EXECUTION_PLAN. Это снимок на 2026-11-05; часть рисков закрыта Stage 1–3.

## Прочие документы в корне `docs/`

| Документ | Что это |
|---|---|
| [RUNNING.md](RUNNING.md) | Локальный запуск и эксплуатация: `mary.sh`, монитор, импорт серии, воркер, прогоны серий |
| [LEGACY_CLI.md](LEGACY_CLI.md) | Первая версия проекта: CLI-пайплайн `main.py` + `pipeline/` (снимок 2026-10-28) |
| [SCENARIO.md](SCENARIO.md) | Исходная концепция шоу про Марию и Гиннесса и стека |
| [ENV-AUDIT.md](ENV-AUDIT.md) | Аудит окружения, 2026-10-26 |
| [MIGRATION-REPORT.md](MIGRATION-REPORT.md) | Импорт legacy-файлов (WP-03), 2026-10-26 |
| [STAGE_3_E2E.md](STAGE_3_E2E.md) | Заметки CPU-only E2E Stage 3 |
| [NINE_LIVES_BAND_IMPORT_REPORT.md](NINE_LIVES_BAND_IMPORT_REPORT.md), [nine_lives/IMPORT-REPORT.md](nine_lives/IMPORT-REPORT.md) | Отчёты импорта Nine Lives Band (исходный и reboot) |

## Данные серий (не документация)

Манифесты и очереди шотов лежат рядом с документами исторически. **Не переносить без правки кода:** `Nine_Lives_Band_Render_Manifest.json` и `Nine_Lives_Band_Shot_Queue.csv` читает `backend/tests/test_series_manifest.py`.

- `Nine_Lives_Band_Render_Manifest.json`, `Nine_Lives_Band_Shot_Queue.csv` — серия Nine Lives Band.
- `nine_lives/Nine_Lives_Reboot_Render_Manifest.json` — reboot.
- `Spherical_Horse_S1_Render_Manifest.json`, `horse/` — серия «Сферический конь» (+ исходные изображения).
- `cats/` — изображения-референсы (см. `cats/README.txt`: часть — только визуальные черновики).

**Правило на будущее:** новые изображения и видео в `docs/` не добавлять; ассеты — в `storage/` (вне Git, DECISIONS D3), в отчёты — только небольшие иллюстрации в `REPORTS/assets/`.

## Архив (`archive/`)

- `new_updates.md` — исходное задание программы интеграции Maestro (Phase A–I), выполнено как WP-M0…M8.
- `i_will_do_it_later.md` — бэклог на 2026-11-04.
- `AI_Tools_Analysis.md` — справочник AI-инструментов с GitHub (2026-06-22), к проекту не относится.
