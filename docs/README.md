# Документация Mary Studio — карта

> Обновлено: 2026-12-26. Этот файл — точка входа в `docs/`. Если документ ниже
> противоречит более новому, верить более новому и поправить карту.

## С чего начать

1. [../README.ru.md](../README.ru.md) — что это за проект, запуск, ограничения ([English](../README.md)).
2. **[REPORTS/PROJECT_STATUS_SUMMARY.md](REPORTS/PROJECT_STATUS_SUMMARY.md)** — что работает сейчас, что не проверено, что дальше.
3. [RUNNING.md](RUNNING.md) — эксплуатация: сервисы, воркер, модели, черновики Blender, движения.
4. [../AGENTS.md](../AGENTS.md) — обязательные правила работы (люди и ИИ-агенты).
5. [DECISIONS.md](DECISIONS.md) — утверждённые решения (S1–S20, §4.1–§4.41, D1–D8). Источник правды для схемы, API и поведения.
6. [ARCHITECTURE.md](ARCHITECTURE.md) — исходный архитектурный baseline v1.3 (исторический; уточнён решениями в DECISIONS).
7. [REPORTS/PROJECT_TECHNICAL_HISTORY.md](REPORTS/PROJECT_TECHNICAL_HISTORY.md) — история до 2026-12-01 подробно, декабрь кратко.

## Планы и вопросы

| Документ | Статус |
|---|---|
| [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md) | Открытые вопросы к человеку и непроверенное, сверено 2026-12-26 |
| [BRANCHES.md](BRANCHES.md) | Ветки, worktree и расхождение с GitHub, снимок 2026-12-26 |
| [ROADMAP_MARY_STUDIO.md](ROADMAP_MARY_STUDIO.md) | Исторический план пакетов WP-00…WP-11, WP-N*; для текущей работы не используется |
| [WP_MARY_STUDIO_MASTER_REMEDIATION_PLAN_05.md](WP_MARY_STUDIO_MASTER_REMEDIATION_PLAN_05.md) | План Stage 1–3, выполнен (отчёты STAGE_1/2/3) |
| [UNIFICATION_PLAN.md](UNIFICATION_PLAN.md) | v1.1, черновик Mary × VOICE_SYNTEZ; ждёт Gate S0 (D-S1, D-S2) |
| [UNIFICATION_FACTCHECK.md](UNIFICATION_FACTCHECK.md) | Сверка §2 плана объединения с кодом на 2026-12-07 |
| [CODE_HEALTH_PLAN.md](CODE_HEALTH_PLAN.md) | Черновик от 2026-12-07: пакеты WP-H1…H8, ждёт утверждения |
| [PORTFOLIO_POLISH_PLAN.md](PORTFOLIO_POLISH_PLAN.md) | Выполнено частично: гигиена, README, сверка чисел и скрипты готовы; сравнение моделей по протоколу и демо-GIF не сделаны |
| [UI_REDESIGN_PLAN.md](UI_REDESIGN_PLAN.md), [UI_REDESIGN_FIXES.md](UI_REDESIGN_FIXES.md), [UI_REDESIGN_FINAL.md](UI_REDESIGN_FINAL.md) | Выполнено 2026-12-08, отчёты `WP_UI_REDESIGN_*` |

## Справочники

| Документ | Что это |
|---|---|
| [SCENE_DIRECTION_RULES.md](SCENE_DIRECTION_RULES.md) | Чек-лист постановки сцен, обязателен перед автономным прогоном |
| [LICENSES_MODELS.md](LICENSES_MODELS.md) | Лицензии моделей и инструментов |
| [THIRD_PARTY.md](THIRD_PARTY.md) | Чужие идеи, веса и наборы движений |
| [RESUME_CLAIMS.md](RESUME_CLAIMS.md) | Чем подтверждаются числа для резюме |
| [evidence/hygiene.md](evidence/hygiene.md) | Проверка репозитория на секреты и личные пути, 2026-12-09 |
| [evidence/model-comparison.md](evidence/model-comparison.md) | Протокол сравнения видеомоделей; прогон по нему не делали |
| [demo/README.md](demo/README.md) | Как собрать демо-GIF; самих GIF нет |
| [../flux/README.md](../flux/README.md) | Окружение FLUX для ключевых кадров |
| [LEGACY_CLI.md](LEGACY_CLI.md), [SCENARIO.md](SCENARIO.md) | Старый CLI-пайплайн и исходный сценарий шоу |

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
| [LIPSYNC_ENGINE_EVALUATION.md](PROPOSALS/LIPSYNC_ENGINE_EVALUATION.md) | Отдельный движок не выбран; губы под звук делает сама LTX (a2v, §4.36, §4.39) |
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
- **Декабрь 2026:** WP_UI_REDESIGN_R0…R8, FIX_01, FINAL; WP_LTX_PROMPT_CACHE_01; WP_DIRECTION_AND_DEPTH_01; WP_BLOCKOUT_01. Конечный кадр, LTX-2.5, движения и сверка поз отдельных отчётов не имеют: они описаны в DECISIONS §4.38–§4.41.

## Аудиты (`AUDITS/`, WP-AUDIT-01, 2026-11-05)

PROJECT_AUDIT_2026_11 (сводный), OPEN_RISKS, DATABASE_INTEGRITY, STORAGE_INVENTORY, COMPONENT_INVENTORY, CLEANUP_CANDIDATES, CLEANUP_EXECUTION_PLAN. Это снимок на 2026-11-05; часть рисков закрыта Stage 1–3.

## Прочие документы в корне `docs/`

| Документ | Что это |
|---|---|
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
- `AGENTS_JOURNAL_2026-11.md` — журнал фактов и пакетов, который раньше был в `AGENTS.md` §8.
- `AI_Tools_Analysis.md` — справочник AI-инструментов, не про этот проект.
