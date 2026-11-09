# WP-VIDEO-CONTINUATION-02A — UI Acceptance + Controlled POC-A

> **Основание:** `docs/REPORTS/WP_VIDEO_CONTINUATION_02_REPORT.md` (§9 — процедура одного
> POC-A рендера, §10 — критерии GO/NO-GO).
> **Границы WP:** один разрешённый GPU-рендер продолжения (preview, 73 кадра). True Extend
> не запускался, полный рендер не запускался, повторных попыток нет.
> **Дата:** 2026-11-09. **Ветка:** `fix/wp-stabilize-02-test-isolation`,
> исходный HEAD `f3a8e3c`.

---

## 1. Preflight

### 1.1. Git

| Проверка | Результат |
|---|---|
| HEAD | `f3a8e3c docs: отчёт WP-VIDEO-CONTINUATION-02 — MVP продолжения из видео` |
| Чужие незакоммиченные изменения | `backend/app/preflight.py`, `backend/app/set_shot_prompts.py` — **не трогались и не коммитились** |
| Untracked (чужие) | `docs/REPORTS/WP_NINE_LIVES_REBOOT_REPORT.md`, `docs/REPORTS/WP_VIDEO_CONTINUATION_01_REPORT.md`, `docs/Spherical_Horse_S1_Render_Manifest.json`, `docs/cats/zoombies/`, `docs/horse/`, `docs/nine_lives/` |
| Lock-файлы (`.git/index.lock`, `MERGE_HEAD`, `rebase-*`) | отсутствуют |
| Миграции, cleanup, push, merge | не выполнялись |

### 1.2. Production DB и storage

```
jobs: [('cancelled', 1), ('completed', 87), ('failed', 3)]
active: 0
reference_assets: [('approved', 44), ('draft', 25), ('rejected', 2)]
artifacts_without_sha256: 0
```

- Активных job'ов перед работой не было — рендер не конкурировал с очередью.
- Артефактов без `sha256` нет.
- Backup доступен: `~/.mary-studio/backups/wp-render-safety-01/20261108T121448/`
  (`db/`, `files/`, `manifests/`).

### 1.3. Mac: питание, память, thermal

| Параметр | Preflight | Перед отчётом (после рендера) |
|---|---|---|
| Питание | **AC Power**, 89 %, charging | **Battery Power**, 84 %, discharging |
| Low Power Mode | выключен | **включён (`lowpowermode 1`)** |
| RAM | 18 ГиБ (`hw.memsize` = 19 327 352 832) | без изменений |
| Thermal state | `nominal` (`ProcessInfo.thermalState`) | `nominal` |
| ComfyUI | `127.0.0.1:8188`, LTX 2.3 MLX q4, без обновлений | без изменений |

**Отклонение, зафиксировано честно:** между preflight и GPU-рендером ноутбук перевели на
батарею и включили Low Power Mode. Профиль `balanced` (использован) не требует питания от
сети — рендер прошёл, thermal остался `nominal`, `memory_pressure=normal`. Это отклонение
от предусловия §9 п.3 предыдущего отчёта («питание от сети»); на результат оно не повлияло,
но для полного POC-A питание от сети нужно восстановить.

---

## 2. UI Acceptance (без GPU)

Запущены актуальные backend (`uvicorn app.main:app` на `127.0.0.1:8000`) и UI
(`vite` на `127.0.0.1:5173`). Проверка — Playwright (chromium headless shell) по живому
backend, скриншоты в `/tmp/wp02a/` (вне репозитория).

Тестовые данные — **отдельный проект** `WP-02A Continuation Test`
(`483fe0d8-c99f-4780-bebc-2e798efe810c`), сцена `WP-02A UI Acceptance`
(`ee164794-d373-4868-9968-fde7fa7e8cb0`), шот seq 1 `6f73591d-9b5b-4019-b0ae-8a34f9263811`.
Существующие approved keyframes не затрагивались.

| № | Проверка | Результат |
|---|---|---|
| 1 | Открытие конкретного шота по прямой ссылке `#/shots/{id}` | PASS — панель шота открылась |
| 2 | Панель «Продолжить из видео» | PASS — 4 блока панели отрисованы |
| 3 | Загрузка валидного MP4 (320×240, 2.00 с, 24 fps, h264) | PASS — «Видео сохранено без изменений», sha256 `ae8c9d160bca…` |
| 4 | Параметры исходника | PASS — `320×240 · 2.00 с · 24.00 fps · h264 · 48 кадров · без аудио · 0.1 МиБ` + sha256 |
| 5 | Извлечение последнего кадра | PASS — кадр создан (повторный прогон корректно вернул существующий по дедупу) |
| 6 | Превью извлечённого кадра | PASS — `<img>` 320×240 |
| 7 | Создание и отображение reference | PASS — `role=continuation_frame`, статус «Утверждён» |
| 8 | Корректная работа ошибок | PASS — не-MP4 → «Неподдерживаемый формат: нужен MP4» (422); время вне диапазона → «В диапазоне…» |
| 9 | Сохранение состояния после reload | PASS — исходник, кадр и reference на месте |
| 10 | Отсутствие регрессий выбора проекта и навигации | PASS — 6 проектов в переключателе; смена проекта с detail-маршрута уводит на `#/shots`; список шотов тестового проекта открывается |

Итого: **10/10 PASS** (15 фактических утверждений скрипта). `consoleErrors` содержал
только ожидаемый 422 от негативного теста (п.8).

### 2.1. Найденный и исправленный дефект UI

При приёмке бейдж «стартовый кадр создан из видео-кадра» не появлялся. Причина:
`AttemptOut.render_parameters` фильтруется по `RENDER_PARAMETER_KEYS`, и ключ
`source='continuation_frame'` отбрасывался — UI не мог отличить видео-keyframe от
обычного стартового кадра.

Исправление (аддитивное, без миграций):

- `backend/app/api/shot_schemas.py` — ключ `source` добавлен в `RENDER_PARAMETER_KEYS`;
- `backend/tests/test_continuation.py` — после `promote-keyframe` проверяется
  `render_parameters["source"] == "continuation_frame"`;
- `docs/DECISIONS.md` §4.23 п.9 — зафиксировано решение.

Повторная проверка панели: `HAS_PROMOTED_BADGE true`, текст «Стартовый кадр шота создан
из видео-кадра».

---

## 3. Контролируемый POC-A

### 3.1. Исходник и тестовый шот

| Объект | ID / значение |
|---|---|
| Проект источника | `Nine Lives — Reboot` (`c1e3ffc4-3550-4a7f-8363-216215ccff28`) |
| Исходный шот (approved, **не изменялся**) | `091fec91-75e1-4d2d-a774-b0a27e921cb7`, seq 7, `approved_attempt_id=cee36477-02d8-40a5-84d8-7b28a02dcaec` |
| Исходный артефакт | `19013a5a-9656-4c2c-bf1e-b85d07edd1ea`, `video`, 1 178 109 B, sha256 `1f4622b19d9feca7545ec8eb3d02fa8f291c8e5d7f04303868b094e2ed8d99e1` |
| Представление исходника в тестовом проекте | `4d9ac75d-9f2c-457e-bc06-2ee6aa6bf24a`, `kind=continuation_source`, `source=upload`, `original_name=nine_lives_shot07_approved.mp4` |
| Параметры исходника (ffprobe) | 576×1024, h264, 30.0 fps, 177 кадров, 5.9 с, аудио есть |
| Тестовый шот продолжения | `2cd6feb3-f596-41f9-8470-2abb5e944ff0`, seq 2, сцена `WP-02A UI Acceptance` |
| Кадр-референс | `bdf17fe4-d07b-41f2-9c09-74ace23fcd95`, `kind=uploaded`, `role=continuation_frame`, `approved` |
| Стартовый keyframe (артефакт) | `3f0d2a9b-5e04-499f-9a8d-44afd405e17b`, PNG 576×1024, sha256 `e63b10eeecb6d1043dc0ecc926a182f4fc9509d57688351fa92ea4be6daf2fea` |
| Keyframe-attempt | `148251f7-5898-42a2-912c-06927afba4c1` |
| Связь шота с референсом | `shot_references`: `bdf17fe4…`, `purpose=other` |

Извлечение кадра: позиция `last`, `time_s=null`; провенанс кадра в `metadata`
(`source=video_frame`, `source_artifact_id`, `source_sha256`, `source_duration_s=5.9`,
`position=last`, `has_alpha=false`). Кадр утверждён человеком,
keyframe создан из референса и назначен стартовым через `promote-keyframe`.

> Примечание: `probe.duration_s=5.9` и `177` кадров — свойства именно этого
> утверждённого MP4 (30 fps-контейнер), а не «сбой импорта». Исходный шот 7 не менялся.

### 3.2. Промпт продолжения

Motion-ревизия шота v1, `parameters_json = {"source": "human_prompt_override",
"shot_key": "NLB-02", "previous_version": null}` (создана штатным CLI
`python -m app.set_shot_prompts --apply`, не входит в коммит этого WP):

```
The same fluffy cream-and-brown cat continues to sit in the same dark misty studio,
four paws planted, identical framing and lighting. It holds its angry amber-eyed stare
into the camera, gives one slow contemptuous blink, and its thick bushy tail makes one
slow irritated sweep across the floor. The soft fur ripples slightly with one slow breath.
Camera static, warm taupe coat with a dark chocolate mask on the muzzle, dark paws and a
dark bushy tail, same dim warm rim light, realistic continuous feline motion, no text,
no watermark.
```

### 3.3. Render job / attempt / artifact

| Объект | ID / значение |
|---|---|
| Job | `b849e2ef-f018-41b4-ae39-d896ed9e1325`, `completed`, attempts=1 |
| Job создан / завершён | `2026-11-09T10:04:25+01:00` / `10:16:26+01:00` |
| Payload | `preview=true`, `frames=73`, `start_keyframe_artifact_id=3f0d2a9b…`, `continuation{position=last, source_artifact_id=4d9ac75d…, frame_reference_id=bdf17fe4…, source_sha256=1f4622b1…, source_duration_s=5.9}` |
| Attempt | `7896b6ff-0221-4ff8-b89b-96b5c35b63d2`, `kind=video`, `completed` |
| Artifact | `d2f9677c-c839-4d72-afc1-7c2b98086529`, `video/mp4`, 521 562 B, sha256 `3167f393acf94455a6f12e83c3f66300dee1f742befc0c7a86f031d557290c10` |
| MP4 (ffprobe) | h264, 576×1024, 24 fps, **73 кадра**, 3.041667 с + аудио `aac` |
| Seed | `1909308516` |
| `workflow_version` | `ltx23-mlx-q4-i2v/a48ba1c43439` |
| `model_hash` | `dgrauet/ltx-2.3-mlx-q4` |
| Пресет | `safe` (`preset_source=cli`), `long_side=1024`, `aspect_ratio=9:16`, `cfg_scale=3.0` |
| Воркер | `ltx-1` |

Результат **не утверждён**: `shots.approved_attempt_id=null`, `status=draft`. Preview
нельзя approve (`409 preview_cannot_be_approved`).

---

## 4. Метрики и телеметрия

### 4.1. Диагностика стыка (`GET /api/shots/{id}/continuity`)

```json
{
  "status": "ok",
  "seam": {"ssim": 0.9331, "mean_abs_diff": 0.0423,
           "luma_delta_ratio": 0.0511, "changed_ratio": 0.0774},
  "baseline": {"samples": 12, "ssim_mean": 0.9032, "ssim_min": 0.8162,
               "mean_abs_diff_mean": 0.0355},
  "jump_ratio": 1.191
}
```

- SSIM стыка `0.9331` **выше** среднего SSIM внутри continuативного ролика (`0.9032`),
  `mean_abs_diff` лишь в 1.19× от baseline (`jump_ratio=1.191` при пороге 2.0).
- `luma_delta_ratio=0.0511` — ниже порога 0.10.
- Метрики диагностические: идентичность персонажа ими не подтверждается.

### 4.2. Телеметрия рендера (`render_attempts.parameters.thermal`)

| Метрика | Значение |
|---|---|
| `render_seconds` | **702.942 с** (≈ 11 мин 43 с) |
| `peak_mem_mb` | **16 551** |
| `min_available_mb` | 1 881 |
| `available_mb` (старт) | 4 576 |
| `max_pressure_level` | 2 |
| `memory_pressure` | `normal` |
| `thermal_state` | `nominal` |
| `thermal_source` | `process_info` |
| `profile` | `balanced` |
| `power_source` | **`battery`** (отклонение, см. §1.3) |
| `battery_percent` | 94.0 |
| `low_power_mode` | **`true`** |
| `duration_s` (attempt) | 3.042 |

OOM, swap, `serious`/`critical` и срабатывание Thermal Pause не наблюдались.

---

## 5. Контактный лист и визуальная оценка

`docs/REPORTS/assets/wp_video_continuation_02a_contact_sheet.jpg` (2384×1024, 4 панели):
последний кадр исходника → кадр 0 → кадр 36 → кадр 72 продолжения.

Визуально:

- **Стык (панель 1 → 2):** крупный план морды совпадает по композиции, цвету и свету;
  переход не выглядит монтажным скачком. Мех в первом кадре продолжения чуть «жёстче»
  (LTX-апскейл из 576×1024), но персонаж и стиль читаются как те же.
- **Середина/конец (панели 3–4):** фигура «отъезжает» в полный рост, меняются масштаб,
  поза и детализация меха. Это не разрыв стыка, а дрейф кадрирования внутри 3-секундного
  клипа; для 73-кадрового preview ожидаемо.
- **Идентичность:** сохранена частично — окрас, маска на морде и общая пластика те же;
  в полном росте пропорции и «шерстистость» упрощаются.
- **Окружение:** тот же тёмный студийный фон с тёплым контровым светом.
- **Вывод:** стык — не хуже монтажных склеек серии; клип пригоден как материал для
  следующего GO/NO-GO решения, но **не утверждается** автоматически.

---

## 6. Сохранность production-данных

| Проверка | Результат |
|---|---|
| Исходный шот 7 | `approved_attempt_id=cee36477…`, 2 attempt, 1 job, artifact `1f4622b1…` 1 178 109 B, `updated_at=2026-11-08T20:39:05` — **не изменился** |
| Blob-и / sha256 всех artifacts | `checked=361 missing=197 sha256_mismatch=0` |
| Approved `reference_assets` | `checked=44 missing=0 mismatch=0` |
| Счётчики до/после | artifacts 357→361, jobs 90→91, render_attempts 163→165, approved refs 42→44 |

Прирост — только аддитивные записи тестового проекта `WP-02A Continuation Test`
(2 исходника, 2 кадра-референса, 1 keyframe, 1 preview-видео). 197 отсутствующих blob'ов —
исторический `project_audio` (2026-11-04…05), к этому WP не относится; требует отдельного
решения о чистке (риск из отчёта WP-02, §11.5).

---

## 7. Проверки

```
backend/.venv/bin/python -m pytest backend/tests -q   → 349 passed, 2 warnings (33.08s)
backend/.venv/bin/python -m pytest backend/tests -q   → 349 passed, 2 warnings (32.93s)
cd ui && npm run build                                 → ✓ built in 716ms
```

Специализированный набор: `pytest backend/tests/test_continuation.py -q` → **17 passed**.

---

## 8. Проблемы и отклонения

1. **Питание:** рендер выполнен на батарее с включённым Low Power Mode (preflight был на
   AC). Профиль `balanced` это допускает; thermal остался `nominal`. Для полного POC-A —
   вернуть питание от сети.
2. **Найден и исправлен дефект UI:** `render_parameters` отфильтровывал `source`, из-за
   чего бейдж «стартовый кадр из видео» не отображался. Исправление аддитивное (ключ в
   `RENDER_PARAMETER_KEYS`), без миграций и изменения контракта.
3. **`source_shot_id` в payload** указывает на сам шот продолжения, а не на исходный шот 7;
   провенанс исходника корректно живёт в `source_artifact_id`/`source_sha256`. Это
   работает, но семантика ключа вводит в заблуждение — кандидат на уточнение в WP-03.
4. **Кадрирование дрейфует** внутри 73 кадров (крупный план → полный рост). Для True Extend
   это ограничение, которое надо проверять отдельно.
5. **`probe.duration_s=5.9` / 30 fps** у исходника — свойство утверждённого MP4, а не
   дефект импорта; тем не менее 30→24 fps при рендере стоит держать в поле зрения.

---

## 9. GO / NO-GO

### 9.1. Полноценный POC-A (полный 193-кадровый рендер)

GO — критерии предыдущего отчёта §10 выполнены, кроме визуальной приёмки человеком:

1. Валидный MP4: 576×1024, 24 fps, h264, длительность 3.041667 с — ✔
2. `seam.ssim=0.9331 ≥ 0.90` и `jump_ratio=1.191 ≤ 2.0` — ✔
3. `luma_delta_ratio=0.0511 ≤ 0.10` — ✔
4. Визуальная приёмка стыка — **предварительно да, окончательно решает человек**;
5. Провенанс `render_attempts.parameters.continuation` заполнен и совпадает с
   исходником/кадром; `input_artifact_ids` содержит исходное видео — ✔
6. Регрессий нет: 349 passed ×2, `npm run build` — ✔
7. Approved-артефакты и предыдущие попытки не изменились — ✔

Ограничение: полноценный рендер возможен **только после отдельного разрешения** и
желательно на питании от сети. Preview уже показал, что за 73 кадра персонаж уходит в
полный рост — полный ролик нужно смотреть именно на предмет дрейфа.

### 9.2. True Extend (продолжение без нового keyframe / цепочка)

**NO-GO на данном этапе.** Не хватает данных: проверен только один preview-переход из
одного исходника; дрейф кадрирования и «упрощение» меха в полном росте не исследованы;
30→24 fps и VFR реальных источников не проверялись. Нужен полноценный POC-A и, вероятно,
отдельный WP на непрерывность цепочки.

---

## 10. Git

Изменения этого WP (коммитятся отдельно, без чужих файлов):

- `backend/app/api/shot_schemas.py` — ключ `source` в `RENDER_PARAMETER_KEYS`;
- `backend/tests/test_continuation.py` — проверка `source=continuation_frame`;
- `docs/DECISIONS.md` — §4.23 п.9;
- `docs/REPORTS/WP_VIDEO_CONTINUATION_02A_REPORT.md` — этот отчёт;
- `docs/REPORTS/assets/wp_video_continuation_02a_contact_sheet.jpg` — контактный лист.

Не включены: `backend/app/preflight.py`, `backend/app/set_shot_prompts.py` (чужие
незакоммиченные правки) и untracked docs Nine Lives / horse / cats.

---

## 11. Итог

UI-приёмка пройдена полностью (10/10), найден и исправлен один UI-дефект. Один разрешённый
preview-рендер продолжения выполнен: 73 кадра, 576×1024/24 fps, 3.04 с, стык по метрикам
лучше среднего внутри клипа. Исходный approved-шот и production-данные не изменились;
прирост — только в изолированном тестовом проекте. Результат **не утверждён**.

**STOP.** True Extend не запускался. Следующий шаг — решение человека по полноценному
POC-A (§9.1) и, при GO, отдельный WP на непрерывность/True Extend.
