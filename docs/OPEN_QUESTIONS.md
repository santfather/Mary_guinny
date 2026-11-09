# Открытые вопросы Mary Studio

> Единый реестр вопросов, которые ещё не закрыты. Документ **не является решением**:
> ответ фиксируется только в `DECISIONS.md` (или измерением в отчёте WP).
> Актуально на 2026-11-04, после WP-THERMAL-03 (thermal-защита стабилизирована:
> T-06 Energy Profiles и Low Power Mode только для чтения, T-07 preview-first,
> панель «Термозащита» проверена на живом backend; Q-34 и Low Power Mode закрыты,
> разрешённый Q-41 Eco acceptance test NLB-25 и тест Thermal Pause выполнены).
>
> Приоритеты: **P0** — блокирует следующий шаг, без ответа код не пишется;
> **P1** — требует решения человека, но работу не блокирует; **P2** — нужно
> проверить измерением/экспериментом.
>
> Детали и обоснования — в источниках: `PROPOSALS/MAESTRO_CAPABILITY_AUDIT.md` §10–11,
> `PROPOSALS/MAESTRO_LICENSE_REVIEW.md` §7, `ROADMAP_MARY_STUDIO.md` (пометки «Открыто»),
> `PROPOSALS/MAESTRO_INTEGRATION_ROADMAP.md` (WP-M6…WP-M8),
> `PROPOSALS/THERMAL_RENDER_AUDIT.md` §11, `PROPOSALS/THERMAL_SAFE_SCHEDULER.md` §15,
> `PROPOSALS/RENDER_ENERGY_BENCHMARK.md` §11.

---

## 1. Блокируют следующий шаг (P0)

| № | Вопрос | Что блокирует | Как закрыть |
|---|---|---|---|
| Q-01 | Какой MLX-совместимый движок lip sync и какие веса использовать? | Реальный lip sync: сейчас `backend/app/lipsync.py` — интерфейс, `SELECTED_ENGINE = None`, `POST /api/shots/{id}/lipsync` всегда 409 | Выбрать модель, проверить лицензию весов, замерить память на 18 ГиБ, зафиксировать новым пунктом `DECISIONS.md` |
| Q-02 | Есть ли согласие на использование голоса персонажа и в каком виде оно фиксируется? | Синтез речи и lip sync по голосу; сейчас голос хранится только как `reference_assets(role='voice')` | Определить форму согласия (локальная запись в `docs/` или поле в БД — потребует решения о схеме) |
| Q-03 | TTS: только локальный движок или допустим внешний сервис? | Выбор движка озвучки и политика данных; внешние сервисы исключены из MVP (`DECISIONS.md`, D8) | Решение человека; при внешнем сервисе — проверка лицензии и передачи голоса третьей стороне |
| Q-04 | Коммерческий ли проект Mary Studio? | Допустимость использования outputs и лицензионные ограничения Gemma/FFmpeg | Решение человека; при коммерческом использовании — юридическая консультация (`MAESTRO_LICENSE_REVIEW.md` §7) |

---

## 2. Требуют решения человека (P1)

| № | Вопрос | Контекст | Как закрыть |
|---|---|---|---|
| Q-05 | Как менять «основной референс» после `approved`? | После approve основной референс закреплён навсегда; для смены нужна колонка `primary` на уровне владельца или ослабление S15-триггера (`ROADMAP_MARY_STUDIO.md`, WP-04A «Открыто») | Решение о схеме БД + миграции (только по разрешению) |
| Q-06 | Нужны ли DELETE/архивация для локаций и предметов? | В библиотеке (`app/api/library.py`) нет удаления; `ReferenceAsset`/сущности остаются навсегда | Решение: soft-delete (статус/флаг) без миграции или архивация с миграцией |
| Q-07 | Список финальных попыток для клипа: ручной approve или явный список? | Экспорт принимает явный список клипов (`clips` в `POST /api/projects/{id}/exports`), но не решает, какая попытка шота «финальная» | Решение: использовать `shots.approved_attempt_id` (уже есть) или вести отдельный список |
| Q-08 | Монтаж: достаточно склейки + музыки или нужны переходы/титры? | `app/assembly.py` делает trim → scale/pad → concat (`DECISIONS.md` §4.8) | Решение о следующем объёме экспорта |
| Q-09 | Где хранить аудио песни и нужны ли стемы? | Сейчас трек — `artifacts` проекта (`projects.audio_artifact_id`, §4.10); стемы не поддерживаются | Решение: один трек достаточно или нужен набор стемов/несколько дорожек |
| Q-10 | Принимаем ли качество речи в LTX-аудиодорожке? | У NLB-31 второй поток `aac` 48 kHz stereo, `volumedetect` mean −21.7 dB; внятность речи и совпадение артикуляции не проверялись (`ROADMAP_MARY_STUDIO.md`, NLB-31) | Прослушать ролики и зафиксировать вывод; при «нет» — TTS/lip sync выходит в приоритет |
| Q-11 | Planner: оставить `gemma3:4b` советующим или менять модель? | Vision-модель не распознаёт alias персонажей (`ROADMAP_MARY_STUDIO.md`, WP-05A «Открыто») | Принять текущее поведение (fallback + `needs_review`) или выбрать другую локальную модель |
| Q-12 | Нужен ли широкий референс сцены для NLB-31? | Танцевальный шот читается только в верхней части корпуса — нет approved wide-кадра (`ROADMAP_MARY_STUDIO.md`) | Решение о досъёмке/внешней подготовке кадра и его утверждении |
| Q-13 | Показывать ли рекомендованный пресет рендера в UI? | `GET /api/presets` есть, UI-индикатора нет (WP-M7) | Решение: панель на `#/shots` или оставить только CLI/API |
| Q-14 | `--preset <name>` при недоступном API: тихий fallback или ошибка? | Сейчас воркер печатает warning и берёт встроенные умолчания (WP-M7) | Решение: оставить fallback ради устойчивости или падать с ошибкой ради явности |
| Q-15 | Нужен ли `GET /api/lipsync/engines` (список и статус движков)? | Сейчас есть только `POST /api/shots/{id}/lipsync` с 409 (WP-M8) | Решить при выборе движка (Q-01), до реализации UI-формы |
| Q-16 | Нужна ли E2E-автоматизация загрузки файлов через браузерный диалог? | Загрузка проверена на уровне API и backend-тестов, UI-диалог не автоматизирован (`ROADMAP_MARY_STUDIO.md`, WP-04A «Открыто») | Решение: оставить ручную проверку или добавить браузерный тест |
| Q-17 | Нужен ли живой прогресс (SSE) вместо polling? | `JobProgress` опрашивает детали job каждые 3 с; SSE не реализован (`ROADMAP_MARY_STUDIO.md`, WP-06 «Открыто») | Решение о приоритете; сейчас polling устраивает |

---

## 3. [ПРОВЕРИТЬ] измерениями (P2)

| № | Что проверить | Зачем | Команда/способ |
|---|---|---|---|
| Q-18 | Отмена текущего рендера в ComfyUI | `/interrupt` глобальный, а не для конкретного prompt (C24); cancel-эндпоинта для job нет, `cancel` серии только помечает run/items и не прерывает prompt | Поставить два prompt'а, вызвать `POST /interrupt`, проверить `/queue` и `/history` на своей версии ComfyUI |
| Q-19 | `POST /free` и фактическое освобождение памяти | Нужно для повторных рендеров и смены разрешения | Прогнать рендер, вызвать `/free`, проверить `vm_stat` и повторный запуск |
| Q-20 | Лицензионная конфигурация локального FFmpeg 7.1.1 | LGPL или GPL влияет на распространение | `ffmpeg -version` и строка `configuration` (`--enable-gpl` есть/нет) |
| Q-21 | Актуальные условия Gemma для коммерческого использования | `gemma3:4b` уже используется в planner/production plan | Сверить Gemma Terms of Use на дату решения Q-04 |
| Q-22 | Баннер macOS (`app/notify.py`) | Автотестом не проверяется | Вручную: завершить прогон серии, увидеть баннер |
| Q-23 | Живой прогон воркера с пресетом WP-M7 | После WP-M7 реальный рендер не запускался: проверен только `resolve_preset` тестами | Штатный запуск `worker/ltx_worker.py` (например `--once`) на одном шоте; сверить `preset`/`preset_source` в `render_attempts.parameters` |
| Q-24 | Панель «Озвучка / Lip sync» при включённом флаге | UI в WP-M8 проверен только сборкой (по умолчанию флаг выключен) | `cd ui && VITE_FEATURE_LIPSYNC=true npm run dev`, открыть `#/shots/{id}` |
| Q-25 | Живой ответ `POST /api/shots/{id}/lipsync` | Контракт проверен TestClient, не живым сервером | `curl -i -X POST http://127.0.0.1:8000/api/shots/<shot_id>/lipsync` → 409 `lipsync_engine_not_selected` |
| Q-26 | Реальные изображения локации и approved front-референсы Guinness/Marija в основной БД | Приёмочный сценарий WP-05A выполнялся на тестовых ассетах | Импортировать реальные изображения штатным API и утвердить человеком |
| Q-36 | Даёт ли `pmset -g thermlog` реальные `CPU_Speed_Limit` при троттлинге на M3 Pro | Аудит показал, что `pmset -g therm` пуст, а `thermlog` — поток; от этого зависит источник throttle-метрик (`THERMAL_RENDER_AUDIT.md` F-06) | Запустить `pmset -g thermlog` в отдельном терминале на время одного рендера и сохранить вывод |
| Q-37 | Переиспользуется ли загруженная модель между prompt'ами (нет повторной загрузки) | Влияет на паузы: если модель выгружается, каждый cooldown = новый пик памяти/времени (`THERMAL_RENDER_AUDIT.md` F-11) | Два рендера подряд, между ними `GET /system_stats` (`ram_free`/`torch_vram_free`) и сравнение времени старта |
| Q-38 | Влияние `low_ram=true` на время рендера и качество | Eco-профиль использует `low_ram=true`; эффект не измерялся (`THERMAL_RENDER_AUDIT.md` F-09) | Один рендер того же шота с `low_ram=true` и `false`, тот же seed, сравнение времени и кадров |
| Q-39 | Доступность и разрешённость `powermetrics` для измерения энергии | Энергия «Дж/ролик» честно измеряется только с root (`RENDER_ENERGY_BENCHMARK.md` §7) | `sudo powermetrics --samplers cpu_power,gpu_power -i 1000 -n 5` и решение человека о разрешении |
| Q-40 | Тестовый шот и seed для бенчмарка, а также допустимость 3 preview-прогонов в варианте D | Без фиксации шота/seed сравнение несостоятельно; вариант D отклоняется от «один шот» (`RENDER_ENERGY_BENCHMARK.md` §3–§4) | Утвердить шот (предложение NLB-24) и seed; разрешить/запретить preview-серию для D |

---

## 4. Ранее закрытые (не переоткрывать)

| Вопрос | Чем закрыт |
|---|---|
| Wan 2.1 I2V vs LTX | Выбран LTX-2.3 MLX q4 I2V (`ARCHITECTURE.md`, `DECISIONS.md` §4.5) |
| Разрешение серии и широкий формат | 576×1024 для 9:16, 1024×576 для 16:9 (калибровка 2026-10-28, §4.5) |
| Экспорт клипа | ffmpeg: trim → 1080×1920 → concat, звук клипов или внешняя дорожка (§4.8) |
| `librosa`/`numpy` в backend | Не добавлялись: FFmpeg + чистый Python (§4.10) |
| JSON-schema support в Ollama `gemma3:4b` | Работает: structured output с bounded repair ≤ 2 в WP-M3 (§4.10) |
| Поведение ComfyUI `/history` после рестарта воркера | Проверено в WP-M4: recovery без повторного `/prompt` (§4.11) |
| Лицензии Maestro и перенос кода | Код не переносится (clean-room), Mary Studio не затронут (`MAESTRO_LICENSE_REVIEW.md` §7) |
| Инициализация git и remote | WP-00B |
| S10/S11/S12 и схема v1.3 | Утверждены (`ARCHITECTURE.md`, `DECISIONS.md` §1–§4) |
| Приоритет «финальный клип vs планирование» | Закрыт: сделаны и экспорт (WP-M2), и аудио-план (WP-M3) |
| Таблица `DECISIONS.md` §7 «отложено до WP» | Устарела: все перечисленные WP закрыты; актуальный реестр — этот документ |
| Q-27 Thermal state: helper или Unknown | Swift-helper `ProcessInfo.thermalState` + fallback `unknown`; собран и проверен на живом процессе (`DECISIONS.md` §4.16 п.1, WP-THERMAL-02) |
| Q-28 Серверный guard «один активный `render_video`» | `pg_advisory_xact_lock` + `NOT EXISTS` в `claim`, `series/next` → `busy`; без миграций (§4.16 п.2) |
| Q-29 Read-only `GET /api/render-agent/status` | Утверждён и реализован: снимок воркера, хвост журнала, очередь, поля свежести (§4.16 п.3) |
| Q-30 Пороги допуска (сеть, заряд, memory pressure, 4 ГиБ) | Eco: сеть + normal pressure + ≥ 4 ГиБ; батарея только с `--allow-battery` и ≥ 50 %; нехватка памяти — пауза (§4.16 п.4) |
| Q-31 `caffeinate` и `launchd` | `caffeinate -i -w <pid>` в этом WP, `launchd` — отдельный этап (§4.16 п.5) |
| Q-32 Смена Energy Profile | Только CLI/env при старте воркера; нового write API нет (§4.16 п.6) |
| Q-33 Границы Eco | Production-параметры не меняются; `low_ram` — только после Q-38 (§4.16 п.7) |
| Q-34 Preview-first | `parameters.preview=true`, `kind='video'`, без миграции; preview не заменяет production (§4.16 п.8). Реализовано в WP-THERMAL-03: тело `{"preview": true}`, 73 кадра, approve → 409, UI-метка (§4.17 п.5–6) |
| Q-35 История thermal-событий | JSONL `~/.mary-studio/thermal-events.jsonl` с ротацией и фиксированными полями; `events` не расширяется (§4.16 п.9) |
| Low Power Mode: чтение состояния | `pmset -g` → `low_power_mode: bool \| null` в статусе, телеметрии и state-файле; глобальные настройки macOS не меняются (§4.17 п.2, WP-THERMAL-03) |
| Бесконечное ожидание thermal-допуска | `--thermal-max-wait` (6 ч) завершает `_job_loop` с кодом 1 и причиной, активный рендер не отменяется (§4.17 п.4) |
| UI панели «Термозащита» (проверка без GPU) | Проверена на живом backend с временным снимком (`/tmp`), все неизвестные значения — `Unknown`; рендер не запускался (§4.17 п.7–8) |
| Q-41 Один Eco GPU acceptance test NLB-25 | Разрешён и выполнен 2026-11-04: MP4 h264 576×1024/24 fps/8.04 с, Thermal Pause → resume → completed, повторного `/prompt` нет (§4.17 п.10, `PROPOSALS/THERMAL_GPU_ACCEPTANCE_PLAN.md` §8) |

---

## 5. Журнал изменений

| Дата | Изменение |
|---|---|
| 2026-11-04 | Первая редакция: сведены открытые вопросы из аудита Maestro, лицензионного обзора, roadmap и отчётов WP-M6…WP-M8; закрытые пункты вынесены в §4 |
| 2026-11-04 | Добавлены вопросы WP-THERMAL-01 (Q-27…Q-40): thermal-источник, серверный guard, статус-эндпоинт, пороги, `launchd`/`caffeinate`, профили, preview-first, журнал событий, проверки `thermlog`/`low_ram`/`powermetrics` и параметры бенчмарка |
| 2026-11-04 | WP-THERMAL-02: Q-27…Q-35 закрыты и перенесены в §4; открытыми остались только измеряемые Q-36…Q-40 (GPU-тесты не запускались) |
| 2026-11-04 | WP-THERMAL-03: preview-first (Q-34) реализован, Low Power Mode читается, ожидание допуска ограничено, панель проверена без GPU; добавлен Q-41 — разрешение на один Eco GPU acceptance test (NLB-25) |
| 2026-11-04 | Q-41 закрыт: Eco-рендер NLB-25 и тест Thermal Pause выполнены, перенесены в §4; открытыми остаются измеряемые Q-36…Q-40 |
| 2026-11-09 | Stage 3: добавлены открытые вопросы continuation architecture, Playwright, per-shot preset, project audio scope, mixed source FPS, lint/coverage/CI |

---

## 6. Stage 3 — открытые вопросы

| Вопрос | Статус / что нужно |
|---|---|
| Continuation architecture: True Extend vs multi-image/end-frame | **Открыт.** Сравнение — `docs/REPORTS/WP_MARY_STUDIO_STAGE_3_CONTINUATION_FEASIBILITY.md`; нужен выбор человека, затем отдельный code-only WP. GPU preview — только отдельным GO. |
| Browser E2E (Playwright) | **Не проверен:** Playwright/Chromium не установлены. API E2E `test_stage3_e2e.py` PASS; план установки — `docs/STAGE_3_E2E.md`. |
| Per-shot render preset | Сейчас preset — глобальная настройка воркера (`--preset`/API presets); в shot/payload нет отдельного поля. Нужен ли per-shot preset — решить в Stage 4. |
| Project audio scope legacy | `artifact_allowed_in_project` разрешает unscoped legacy audio; 197 missing audio не восстанавливались. Нужна политика миграции/attach без production writes. |
| Export `source` FPS | Берётся `native_fps` первого клипа; смешанные клипы 24/30 не приводятся к общему source. Нужна явная политика (reject mixed / normalize). |
| Lint/coverage/CI | `Makefile verify` + compile/tsc/tests; ESLint/ruff/coverage/CI не добавлены (новые зависимости не разрешались). |
