# WP-VIDEO-CONTINUATION-02C — Controlled Prompt A/B

> Проект: Mary Studio. Основание: `docs/REPORTS/WP_VIDEO_CONTINUATION_02B_REPORT.md`.
> Режим: один сравнительный GPU preview; полный рендер и True Extend не запускались.
> Дата: 2026-11-09. Ветка: `fix/wp-stabilize-02-test-isolation`, HEAD на входе: `46cea31`
> (`main` на входе — `2d3fc72`; ветка WP ответвлена от `46cea31` до начала работ).

---

## 1. Preflight

| Проверка | Факт |
|---|---|
| HEAD | `46cea31 fix: признак видео-keyframe в UI и отчёт WP-VIDEO-CONTINUATION-02A` |
| Чужие незакоммиченные изменения | `M backend/app/preflight.py`, `M backend/app/set_shot_prompts.py` — не тронуты |
| Активные job'ы | 0 (`jobs` 91: `completed 87`, `failed 3`, `cancelled 1`) |
| Очередь ComfyUI | пуста (`queue_running 0`) |
| Backup БД / storage | на месте (использован прежний backup-каталог) |
| Approved-референсы | 44, `sha256_mismatch=0` |
| Thermal | `nominal` (Swift-helper, `process_info`) |
| Память | доступно ≥ 4 ГиБ, memory pressure `normal` |
| Конкурирующие тяжёлые процессы | нет |
| **Питание** | **`Now drawing from 'Battery Power'`, 100 %, `discharging`, `lowpowermode 1`, `ExternalConnected = No`** |

**Отклонение §1 брифа.** По брифу при отсутствии AC / включённом Low Power Mode
требовался STOP без рендера. Фактическое состояние питания зафиксировано, вопрос
задан — человек разрешил продолжать: «продолжай при текущих настройках питания».
Рендер выполнен на батарее с Low Power Mode (профиль воркера `balanced`, который
не требует AC). Это осознанное отклонение, а не недосмотр.

---

## 2. Промпты A/B

Шот: `2cd6feb3-f596-41f9-8470-2abb5e944ff0` (проект «WP-02A Continuation Test»,
сцена «WP-02A UI Acceptance»). Обе ревизии — `prompt_type='motion'`,
`source='human_prompt_override'`.

### v1 — `5a6a9169-4162-42fb-94cf-f44d2aa6db7d` (создана 2026-11-09 10:04:15, 538 симв.)

```
The same fluffy cream-and-brown cat continues to sit in the same dark misty studio, four paws planted, identical framing and lighting. It holds its angry amber-eyed stare into the camera, gives one slow contemptuous blink, and its thick bushy tail makes one slow irritated sweep across the floor. The soft fur ripples slightly with one slow breath. Camera static, warm taupe coat with a dark chocolate mask on the muzzle, dark paws and a dark bushy tail, same dim warm rim light, realistic continuous feline motion, no text, no watermark.
```

### v2 — `5a6cd0ec-0dac-4f22-aba9-ab5e1fd4dfd5` (создана 2026-11-09 12:06:06, 651 симв.)

```
Extreme close-up of the same fluffy cream-and-brown cat's face, the head fills the frame exactly as in the start image, identical scale, angle and position. Camera completely static: no zoom, no pull-back, no reframing. The cat holds its angry amber-eyed stare into the lens, gives one slow contemptuous blink, one ear twitches, whiskers tremble slightly, and the soft fur on the muzzle and cheeks ripples with one slow breath. Warm dim rim light on the fur, shallow depth of field, dark misty studio behind. Only the head and neck are visible — no body, no paws, no tail, no wide shot. Realistic continuous feline micro-motion, no text, no watermark.
```

Текст v2 — дословно §4.1 отчёта WP-02B. v1 не изменялась. Новая ревизия создана
через `python -m app.set_shot_prompts --apply` (dry-run сначала показал
`NLB-02: motion v1 -> v2`); `shot.current_prompt_revision_id` остался `None`.
Negative prompt не добавлялся — `LTX2MLXGenerate` его не поддерживает.

---

## 3. Параметры A/B

Сверено по `render_attempts.parameters` и `parameters.workflow_snapshot` двух попыток.

| Параметр | v1 (`7896b6ff…`) | v2 (`9ac589f7…`) | Совпадает |
|---|---|---|---|
| start keyframe artifact | `3f0d2a9b-5e04-499f-9a8d-44afd405e17b` | тот же | да |
| `seed` (payload и snapshot) | `1909308516` | `1909308516` | да |
| preset | `safe` (`preset_source=cli`) | `safe` (`preset_source=cli`) | да |
| width × height | 576 × 1024 | 576 × 1024 | да |
| `num_frames` / `frame_rate` | 73 / 24 | 73 / 24 | да |
| `cfg_scale` | 3.0 | 3.0 | да |
| `preview` | `true` | `true` | да |
| workflow / model | `dgrauet/ltx-2.3-mlx-q4`, `pipeline_type=distilled` | тот же | да |
| continuation source | `4d9ac75d…` (sha256 `1f4622b1…`) | тот же | да |
| continuation frame sha256 | `e63b10ee…` | тот же | да |

Единственное отличие в snapshot — `input.prompt` (v1 → v2). Параметры задавались
так же, как в v1: `POST /api/shots/{id}/render` с `{"preview": true}` и
`Idempotency-Key: wp-02c-preview-v2`; seed в API-схеме отсутствует, поэтому он
записан в payload job'а до первого claim (`/tmp/wp02c_set_seed.py`, проверка:
job `pending`, `lease_owner is None`). Иначе seed выводится из `attempt_id` и A/B
был бы несопоставим.

---

## 4. Рендер

| Поле | Значение |
|---|---|
| Job | `e8142ef9-045b-4126-be58-44fb2a83f65c` (`render_video`, `completed`) |
| Создан / завершён | 2026-11-09 12:06:20 / 12:19:01 (+01:00) |
| Attempt | `9ac589f7-bfe3-42e7-a2c4-4efb869723c0` (`completed`, единственный) |
| Artifact | `a6b46dbd-cdfa-4a7a-aee7-5ae97f40b25a` |
| storage_key | `blobs/fc/fca9c1dd1c680c9ca2a665749b556817168e622a6d69bc9692363638498e7db3.mp4` |
| SHA-256 файла | `fca9c1dd1c680c9ca2a665749b556817168e622a6d69bc9692363638498e7db3` (совпадает с `artifacts.sha256`) |
| Размер | 635 442 B |
| Формат | h264 576×1024, 24 fps, 73 кадра, 3.041667 с + `aac` 48 kHz stereo (3.01 с) |
| `render_seconds` | 712.673 (v1: 702.942, +1.4 %) |
| `peak_mem_mb` | 16 300 (v1: 16 551) |
| `min_available_mb` / `max_pressure_level` | 2 132 / 2 |
| Питание в телеметрии | `power_source=battery`, `battery_percent=100.0`, `low_power_mode=true` |
| Thermal | `nominal` |

Воркер: `worker/ltx_worker.py --once --preset safe --thermal-profile balanced`,
`caffeinate` включён. Retry не было: один job, один attempt.

---

## 5. Метрики A/B (§4.3 WP-02B)

13 равномерных кадров `f0…f72` (шаг 6) для каждого клипа, те же метрики, что в 02B
(Otsu-маска, bbox, центроид, прокси ширины головы на уровне 15 % bbox, RGB фона/фигуры,
градиент детализации). Ratio = `last / first`.

| Критерий (PASS) | v1 | v2 | Итог v2 |
|---|---|---|---|
| `figure_area_ratio` ≥ 0.85 | 0.405 (0.379→0.153, −59.6 %) | **0.890** (0.379→0.337, −11.1 %) | PASS |
| `bbox_height_ratio` ≥ 0.95 | 0.775 (1.000→0.775) | **1.000** (1.000→1.000) | PASS |
| `head_width_ratio` ≥ 0.85 | 0.799 (0.551→0.440) | **1.748** (0.555→0.970) | PASS |
| `centroid_dx` ≤ 0.03 | 0.1065 | **0.2007** | FAIL |
| `centroid_dy` ≤ 0.03 | −0.0394 | **−0.0401** | FAIL |
| `fg_rgb_delta` (макс. канал) ≤ 10 % | 24.7 % (127,101,73→111,83,55) | **4.7 %** (128,101,73→122,97,70) | PASS |
| `seam_ssim_true` ≥ 0.95 | 0.9980 | **0.9979** | PASS |
| Визуально: только голова/шея | FAIL — отъезд до общего плана | PASS — корпус, лапы и хвост не появляются | PASS |

Дополнительно:

| Показатель | v1 | v2 |
|---|---|---|
| Фон, luma | 20.83 → 8.32 | 20.77 → **31.45** |
| Детализация (градиент) | 2.516 → 3.274 | 2.521 → 2.368 |
| Внутриклиповая разница (13 кадров) | `mean_abs_diff 0.0326`, `ssim_mean 0.9179` | `mean_abs_diff 0.0524`, `ssim_mean 0.8764` |

**Изменение масштаба и ракурса.** Масштаб головы сохранён: bbox по высоте не
меняется (1.000), площадь фигуры уменьшается всего на 11 % вместо 60 %. Отъезда
камеры нет. Ракурс меняется умеренно: голова уходит вправо (центроид x 0.493→0.694),
боковой наклон/поворот головы небольшой, к `f60–f72` голова касается правого края
кадра (`bbox.x1 = 1.0`), и левое плечо/грудь показываются снизу слева. Фон светлеет
к концу (luma +51 %), в v1 он темнел.

Контактный лист: [wp_video_continuation_02c_contact_sheet.jpg](assets/wp_video_continuation_02c_contact_sheet.jpg) —
стартовый кадр источника, ряд v1 и ряд v2 с одинаковыми номерами кадров.
Крупные кропы головы: [wp_video_continuation_02c_head_crops.jpg](assets/wp_video_continuation_02c_head_crops.jpg).

## 5.1. Визуальная оценка движения (глаза / уши / шерсть)

- **Глаза.** Полуприкрытый взгляд в объектив сохраняется; на `f24–f48` глаза
  раскрываются шире, к `f60` — короткое прищуривание/моргание, к `f72` снова открыты.
  Взгляд к концу уходит чуть вправо вместе с поворотом головы.
- **Уши.** Видно одно подрагивание уха и небольшой наклон ушей при повороте головы;
  форма ушей стабильна, «плывущих» ушей нет.
- **Шерсть.** Шерсть на морде и щеках остаётся детальной (градиент 2.52 → 2.37),
  микро-движение есть, но слабее, чем в v1 (2.52 → 3.27): модель меньше «дышит»
  мехом и больше двигает головой целиком.
- **Тело.** Корпус, лапы и хвост не появляются — прямое требование промпта выполнено.
- **Дефекты.** Боковой дрейф головы (+0.20 ширины кадра) и подсветка фона к концу
  клипа. Автоматически результат не утверждался.

---

## 6. §5 брифа — дефект метрики стыка: impact analysis и patch

### 6.1. Подтверждение дефекта (измерено, не предположение)

`sample_frames()` при `count=12`, `duration_s=3.041667` строит `fps=3.945205`.
Проверка на файле v1 (`start_time=0.000000`, `nb_frames=73`):

- первый файл `fps`-серии побайтово равен **кадру 3** (`sha256 b0c8e9f7…`);
- точный кадр 0 (`select='eq(n,0)'`) — `sha256 34fd8e02…`, с первым файлом не совпадает;
- сдвиг не связан с контейнером: `format.start_time = 0`.

Метрика стыка брала `frames[0]`, то есть кадр 3 (t = 0.125 с), и занижала SSIM
(v1: `0.9331` вместо `0.998`).

### 6.2. Impact analysis

| Вопрос | Ответ |
|---|---|
| Кто вызывает `sample_frames` | только `GET /api/shots/{shot_id}/continuity` (`backend/app/api/continuation.py:782`) и тесты |
| Пишет ли метрика в БД | нет: всё считается на запросе, ничего не сохраняется |
| Меняются ли видео/артефакты | нет |
| Меняются ли `extract_frame` (keyframe, `last`) | нет, функция не тронута |
| Меняются ли ретро-значения API | да: для всех прошлых попыток `seam` и `baseline` пересчитываются; в БД ничего не переписывается |
| Затрагиваются ли другие сценарии | нет: extend, экспорт, композиции и рендер не используют эту функцию |

Вывод: изменение затрагивает ровно один диагностический эндпоинт; отдельного STOP
не требуется. Исторические метрики в БД отсутствуют, поэтому «не менять исторические
метрики» выполняется автоматически.

### 6.3. Patch (`backend/app/continuation.py`, `sample_frames`)

Две ffmpeg-прохода в одном вызове функции:

1. первый проход пишет `frame_000.png` — **ровно input frame 0** (`-frames:v 1`,
   `-start_number 0`);
2. второй проход — прежняя сетка `fps`, но её первый (ложный) кадр отбрасывается:
   `-vf "fps=…,select=gt(n\,0),scale=…"`, `-fps_mode passthrough`,
   `-start_number 1`, `-frames:v count-1`.

Итог: `count` кадров, первый — истинный кадр 0, остальные — прежние позиции сетки
(`f9, f15, … f72` для 12 сэмплов). Ошибки/таймауты обрабатываются как раньше.

### 6.4. Регрессионный тест

`backend/tests/test_continuation.py::test_sample_frames_starts_with_frame_zero`:
клип из одного чёрного кадра и белых после него; проверяется, что `frames[0]`
совпадает с `extract_frame(position="first")` (`SSIM > 0.99`) и отличается от кадра
`t = 0.125 с` (`mean_abs_diff > 0.5`). Старый код на этом клипе вернул бы белый кадр 3.

### 6.5. Живая проверка (read-only, TestClient поверх реальной БД)

| Attempt | `seam.ssim` до | `seam.ssim` после | `jump_ratio` | `baseline` |
|---|---|---|---|---|
| v1 `7896b6ff…` | 0.9331 | **0.9976** | 0.292 | `samples=12, ssim_mean=0.8977, ssim_min=0.756` |
| v2 `9ac589f7…` | — | **0.9975** | 0.186 | `samples=12, ssim_mean=0.8540, ssim_min=0.8008` |

`baseline.mean_abs_diff_mean`: 0.0366 (v1) / 0.0582 (v2) — согласуется с покадровым
анализом §5. Процесс uvicorn не перезапускался, проверка выполнена в отдельном
процессе на тех же функциях и данных.

### 6.6. Тесты

```
$ backend/.venv/bin/python -m pytest backend/tests/test_continuation.py -q
18 passed, 2 warnings in 7.68s

$ backend/.venv/bin/python -m pytest backend/tests -q
350 passed, 2 warnings in 36.98s

$ backend/.venv/bin/python -m pytest tests -q
2 failed, 102 passed, 3 warnings in 0.52s
  FAILED tests/test_pipeline.py::test_script_stage_saves_file
  FAILED tests/test_pipeline.py::test_character_refs_stage_reports_missing
  обе — «async def functions are not natively supported» (конфигурация pytest,
  не assertion); `app.continuation` эти тесты не импортируют
```

(В 02A было 349 passed; +1 новый тест, существующие не менялись и не ослаблялись.)
Расхождение по корневым `tests/` — **[ПРОВЕРИТЬ]** на окружении, где ранее
фиксировалось 104 passed: в `backend/.venv` нет рабочей конфигурации async-плагина,
к моему изменению это отношения не имеет.

---

## 7. §6 брифа — план provenance (только проект, без реализации)

Факты текущих данных:

1. `continuation.source_shot_id` = **целевой** шот (`backend/app/api/shots.py:576`),
   а не шот-источник. Семантика ключа неверна, хотя проверка «исходник принадлежит
   этому же шоту» (`shots.py:556`) формально проходит.
2. `continuation.prompt_revision_id` / `prompt_revision_version` в замороженном
   словаре = `null`: на момент извлечения кадра motion-ревизии ещё не было (v1
   создана позже).
3. `render_attempts.prompt_revision_id` = `null` у **обеих** попыток (`v1` и `v2`),
   хотя воркер брал prompt из `PromptRevision`. Фактический prompt есть только
   в `parameters.workflow_snapshot.3.inputs.prompt` — по нему видно, что v2
   действительно использована.

Предложение (без backfill, миграций и изменения старых attempts):

| Шаг | Изменение | Совместимость |
|---|---|---|
| 1 | В `_continuation_provenance()` писать `origin_shot_id` = `source.metadata["shot_id"]`, `target_shot_id` = `str(shot.id)` | новые ключи; старые записи не трогаются |
| 2 | `source_shot_id` оставить, но пометить deprecated и писать в него origin | старое значение у исторических записей остаётся; читатели переходят на `origin_shot_id`/`target_shot_id` |
| 3 | Серверная проверка при `POST /render`: `source_artifact.sha256 == continuation.source_sha256`, `start_keyframe.sha256 == continuation.frame_sha256`, `source.metadata["shot_id"] == origin_shot_id`; иначе 409 `continuation_provenance_mismatch` | без обращения к ffmpeg, только БД + sha256 |
| 4 | В `claim` для `render_video` фиксировать `attempt.prompt_revision_id` той ревизии, из которой взят `inputs.prompt` (колонка уже есть) | только новые попытки; старые остаются `null` |
| 5 | В `continuation` хранить `prompt_revision_id` на момент постановки job'а, а не извлечения кадра | новые записи; старые `null` |

UI: показывать `origin_shot_id`/`target_shot_id` и ревизию промпта в метаданных
попытки. Backfill и перезапись `artifacts.metadata`/`reference_assets.metadata`
не выполняются.

---

## 8. §7 брифа — сохранность

| Проверка | До 02C | После 02C |
|---|---|---|
| `artifacts` | 361 | **362** (+1 — MP4 v2) |
| `artifacts` sha256 | `mismatch=0` | **`checked=362, mismatch=0`** |
| Отсутствующие blob'ы | 197 (исторические `project_audio`) | 197 (без изменений) |
| `jobs` | 91 (`completed 87`) | **92 (`completed 88`)**, активных 0 |
| `render_attempts` | 165 | **166** (+1) |
| `prompt_revisions` | — | **93 (+1 — ревизия v2)** |
| Approved-референсы | 42→44 (после 02A) | **44, `mismatch=0`, `missing=0`** |
| Nine Lives shot 7 `091fec91…` | `approved_attempt_id cee36477…`, `updated_at 2026-11-08T20:39:05` | **без изменений, `updated_at` тот же** |

Два approved-референса с `approved_at` сегодняшней датой (`25d47fe6…`, `bdf17fe4…`)
созданы и утверждены в 10:01–10:03 — это WP-02A, до старта 02C (12:06); в 02C
approved-записи не писались. Cleanup, push, merge не выполнялись.

---

## 9. GO / NO-GO для полного рендера

| Вопрос | Ответ |
|---|---|
| Удерживает ли один prompt v2 макро-кадрирование | **Да**: площадь фигуры 0.890, bbox-высота 1.000, отъезда нет, корпус/лапы/хвост не появляются |
| Идеально ли | **Нет**: боковой дрейф головы `centroid_dx 0.2007` (FAIL), подъём `centroid_dy −0.0401` (FAIL), к концу голова упирается в правый край, фон светлеет |
| Полный рендер 193 кадров | **NO-GO** в текущем виде: дрейф на 73 кадрах уже 20 % ширины; на 193 кадрах он, вероятно, вырастет, а approve официально запрещён для preview |
| Что можно сделать дальше | один preview v3 с явным «head stays centered, no lateral movement, no head turn» или структурное решение (True Extend / motion conditioning), т.к. у `LTX2MLXGenerate` нет camera control и negative prompt |

Ракурсно-масштабная часть цели достигнута, позиционная стабильность — нет. Решение
о приёмке — за человеком.

---

## 10. Отклонения, ограничения и открытые вопросы

1. **Питание.** Рендер выполнен на батарее с Low Power Mode (разрешено человеком);
   время 712.7 с сопоставимо с 02A (702.9 с) только потому, что 02A тоже шёл на
   батарее — сравнивать с AC-прогонами нельзя.
2. **Seed через payload.** API не принимает seed; он записан скриптом в payload
   job'а до claim. Это отклонение от «чистого» API-пути и должно быть учтено, если
   A/B будет повторяться.
3. **Промпт-ревизия.** Использован незакоммиченный CLI `app/set_shot_prompts.py`
   (чужой WP); файл не изменялся.
4. **Живая проверка patch'а** выполнена in-process (uvicorn не перезапускался);
   сам эндпоинт на работающем сервере отдаст новые значения после рестарта.
5. **`head_width_ratio`** — прокси по строке маски на 15 % bbox; при голове,
   упирающейся в край кадра, значение > 1 нельзя читать как «голова выросла».
6. **Prompt revision в attempt** остаётся `null` — это часть §7-плана, не дефект 02C.
7. Файлы WP-02B (`docs/REPORTS/WP_VIDEO_CONTINUATION_02B_REPORT.md` и два ассета)
   остаются незакоммиченными и в этот коммит не входят.

---

## 11. Итог

- Один разрешённый GPU preview выполнен на неизменённых параметрах A/B
  (`seed 1909308516`, keyframe `3f0d2a9b…`, `safe` 576×1024, cfg 3.0, 73 кадра, 24 fps).
- Одно изменение промпта удержало макро-кадрирование: `figure_area_ratio 0.89`
  против `0.405` у v1, ширина кадра не «отъезжает», корпус и хвост не появляются.
- Остаточный дефект — боковой дрейф головы (+20 % ширины) и небольшой подъём;
  два критерия §4.3 не пройдены. Автоматического утверждения нет.
- Дефект метрики стыка исправлен минимальным patch'ем `sample_frames()` с
  регрессионным тестом; исторические данные не перезаписаны.
- План provenance подготовлен, реализация не выполнялась.
- Сохранность подтверждена: approved-активы, shot 7 и старые артефакты не изменены.

**STOP после одного preview.**
