# WP-VIDEO-CONTINUATION-03 — Final MVP Stabilization & Quality Gate

> Дата: 2026-11-09. Ветка: `fix/wp-stabilize-02-test-isolation`, HEAD до коммита WP: `76bf273`.
> Режим: инженерная стабилизация + тесты; GPU-preview **не запускался** — этап D остановлен
> preflight'ом (питание от батареи, Low Power Mode ON). Preview не утверждался.

## 1. Что сделано (этап A)

| # | Задача | Результат |
|---|---|---|
| A1 | Preflight | Git/DB/storage/jobs/approved-рефы сняты до и после работ; чужие изменения (`app/preflight.py`, `app/set_shot_prompts.py`) не тронуты |
| A2 | Patch seam-метрики 02C | Подтверждён на реальных MP4: `sample_frames()[0]` = истинный кадр 0 (SSIM 0.9994 против `extract_frame(first)`), seam SSIM совпал с 02C |
| A3 | Provenance origin/target | `origin_shot_id` в загрузке/кадре/`continuation`; `target_shot_id`; sha256-сверки; 422 `origin_shot_mismatch`, 409 `continuation_provenance_mismatch` |
| A4 | Снапшот промпта | `jobs.payload` фиксирует prompt/revision/version/sha256/shot_key; `claim` читает payload; `render_attempts.prompt_revision_id` заполняется |
| A5 | Фиксированный seed | `seed` в `POST /api/shots/{id}/render`, payload, `inputs`, `render_attempts.seed`, ответе и UI |
| A6 | Совместимость | Миграций и backfill нет; исторические job/попытки/исходники читаются как раньше |
| A7 | UI-ошибки WP | Защита от `undefined` в новых полях ответа; поле Seed; ссылка на origin-шот |

### 1.1. Найденный и исправленный дефект провенанса

При первом прогоне новых тестов выяснилось: извлечённый кадр не наследовал
`origin_shot_id` из исходного ролика, поэтому `continuation.origin_shot_id` молча
становился равен целевому шоту, а проверка sha256 origin не выполнялась.
Исправление — одна строка в `backend/app/api/continuation.py`: `origin_shot_id`
копируется из `artifacts.metadata` в `reference_assets.metadata` кадра.

### 1.2. Изменённые файлы

- `backend/app/api/shots.py` — снапшот промпта, seed, `_latest_motion_revision`,
  `completed_video_shas`, `_continuation_provenance` (origin/target), `_verify_continuation_payload`,
  `_queued_out`.
- `backend/app/api/worker.py` — `inputs.prompt` из payload, `prompt_revision_id` в attempt,
  `seed` в attempt, `complete` не перетирает seed, плоские `origin/target` в `parameters`.
- `backend/app/api/shot_schemas.py` — `seed`, новые поля `RenderQueuedOut`, `RENDER_PARAMETER_KEYS`.
- `backend/app/api/continuation.py` — `origin_shot_id` (query/ответ/metadata), проверка
  sha256 готового видео origin, наследование origin в кадр.
- `backend/tests/test_continuation_provenance.py` — новый файл, 10 тестов.
- UI: `ui/src/api/types.ts`, `ui/src/api/client.ts`, `ui/src/attemptMeta.ts`,
  `ui/src/pages/ShotDetailPage.tsx`, `ui/src/components/ContinuationPanel.tsx`.
- `docs/DECISIONS.md` — §4.24, три строки в §6, запись в журнале §8.

## 2. Тесты и проверки (этап B)

```
$ backend/.venv/bin/python -m pytest tests/test_continuation_provenance.py -q
10 passed, 2 warnings in 3.11s

$ backend/.venv/bin/python -m pytest tests/test_continuation.py tests/test_queue.py tests/test_shots_api.py -q
38 passed, 2 warnings in 9.26s

$ backend/.venv/bin/python -m pytest tests -q      # первый прогон
360 passed, 2 warnings in 36.95s

$ backend/.venv/bin/python -m pytest tests -q      # второй прогон
360 passed, 2 warnings in 39.89s

$ cd ui && npm test
tests 10 · pass 10 · fail 0

$ cd ui && npm run build
tsc --noEmit && vite build — ✓ built in 688ms
```

Что покрыто новыми тестами:

1. Снапшот промпта между queue и claim: ревизия v2, созданная **после** постановки job,
   не попадает в claim; attempt получает `prompt_revision_id` = v1.
2. Seed: запись в ответ/payload/inputs/attempt; сохранение после `complete` без seed
   в теле; валидация `-1`, `2**31`, `"abc"` → 422; идемпотентность (тот же
   `Idempotency-Key`: seed 11 побеждает 22).
3. Upload origin: успех, идемпотентность при том же origin, отдельный артефакт без origin,
   подмена файла → 422 `origin_shot_mismatch`, чужой проект → 404.
4. `keyframe`/`render`: `origin_shot_id`, `target_shot_id`, `source_sha256`,
   `frame_reference_id`, фактическая `prompt_revision_id` в attempt и payload.
5. Подмена `artifacts.sha256` → 409 `origin_source_sha256` (keyframe) и `source_sha256`
   (render-гейт), job не создаётся.
6. `frame_sha256` проверяется вызовом `_verify_continuation_payload` напрямую:
   approved-референс неизменяем (S15), подменить кадр в БД нельзя.

Browser acceptance (Playwright, локальный UI): поле «Seed (необязательно)» с
placeholder «авто» отображается; ввод `abc` + «Запустить рендер» даёт клиентскую
ошибку «Seed должен быть целым числом 0…2147483647 или пустым (авто).»; `POST /render`
не отправлялся (в сетевом логе только GET), навигации нет.

### 2.1. A2 на реальных файлах

Скрипт `/tmp/wp03_seam_check.py` (read-only, ffmpeg, без GPU):

| Попытка | `sample_frames()[0]` vs exact frame 0 (SSIM) | seam SSIM (патч) | exact frame 0 seam SSIM | `mean_abs_diff` | jump | luma Δ |
|---|---|---|---|---|---|---|
| v1 `7896b6ff…` | 0.9994 | 0.9976 | 0.9980 | 0.0107 | 0.292 | 4.49 % |
| v2 `9ac589f7…` | 0.9994 | 0.9975 | 0.9979 | 0.0108 | 0.186 | 4.55 % |

Вывод: метрика стыка считается по истинному первому кадру; значения воспроизводят
отчёт 02C.

## 3. API и UI

**API (аддитивно).** `POST /api/shots/{id}/render` принимает необязательный `seed`
(`0…2**31-1`, иначе 422) и возвращает `seed`, `prompt_revision_id`,
`prompt_revision_version`, `origin_shot_id`, `target_shot_id`.
`POST /api/shots/{id}/continuation-source` принимает `?origin_shot_id=` (серверная
сверка sha256, 422 `origin_shot_mismatch`), `ContinuationSourceOut` отдаёт
`origin_shot_id` (`null` у исторических загрузок). Перед созданием job выполняется
перепроверка provenance → 409 `continuation_provenance_mismatch` с `reason`.

**UI.** На `#/shots/{id}` — необязательное поле Seed (клиентская валидация, пусто = авто),
уведомление о постановке показывает seed и версию промпта. В панели «Продолжить из
видео» — ссылка `origin shot` для новых загрузок. Метаданные попытки показывают новые
ключи провенанса (`attemptMeta.ts`).

## 4. Prompt v3 (этап C)

Создана motion-ревизия **v3** `21d5406e-1c64-448c-963f-17ceef16b03c` для шота
`2cd6feb3-f596-41f9-8470-2abb5e944ff0` (NLB-02) через штатный CLI
`python -m app.set_shot_prompts --apply --prompts-file` (dry-run → apply, v1/v2 сохранены):

```
mode=apply changes=1
NLB-02: motion v2 -> v3
```

Текст v3: крупный план сохранён; голова по центру; камера статична; запрещены боковое
смещение и поворот/наклон головы; разрешены только моргание, подрагивание уха, усов и
шерсти; корпус/лапы/хвост запрещены. `prompt_revisions`: 93 → 94.

## 5. Этап D — preflight и STOP без GPU

Preflight непосредственно перед рендером:

| Условие | Факт | Итог |
|---|---|---|
| Питание от сети | `Now drawing from 'Battery Power'`, 86 %, discharging | **FAIL** |
| Low Power Mode OFF | `lowpowermode 1` | **FAIL** |
| Thermal nominal | нет thermal/performance warning | OK |
| Нет конкурирующих GPU jobs | jobs active = 0; ComfyUI `/queue` пуст | OK |
| Backup доступен | `~/.mary-studio/backups/wp-render-safety-01/20261108T121448/` (db/files/manifests) | OK |
| Достаточно памяти | доступно ≈ 6.0 ГиБ; измеренный peak `safe` ≈ 16.3 ГБ | **FAIL** |

Условия не соблюдены → **STOP без GPU**. Job/attempt не создавались, рендер не
запускался, seed `1909308516` и параметры (`3f0d2a9b…`, `safe`, 576×1024, 73 кадра,
24 fps, CFG 3.0, workflow `ltx23-mlx-q4-i2v`) остались неиспользованными.

## 6. Этап E — сравнительные метрики

v3-рендера нет (этап D остановлен), поэтому сравнение v1/v2/v3 неполное. Ниже —
воспроизведённые baseline-числа v1/v2 теми же прокси-метриками (Otsu-маска, bbox,
центроид, ширина головы на 15 % bbox, RGB фигуры/фона, градиент детализации; кадры 0 и 72):

| Критерий | Порог | v1 `7896b6ff…` | v2 `9ac589f7…` | v3 |
|---|---|---|---|---|
| `seam_ssim` (истинный кадр 0) | ≥ 0.95 | 0.9980 | 0.9979 | — |
| `figure_area_ratio` | ≥ 0.85 | 0.405 | **0.890** | — |
| `bbox_height_ratio` | ≥ 0.95 | 0.775 | **1.000** | — |
| `bbox_width_ratio` | — | 0.678 | 0.943 | — |
| `head_width_ratio` | ≥ 0.85 | 0.799 | 1.748 | — |
| `centroid_dx` | ≤ 0.03 | 0.1065 | **0.2007 (FAIL)** | — |
| `centroid_dy` | ≤ 0.03 | −0.0394 | **−0.0401 (FAIL)** | — |
| RGB фигуры (макс. канал) | ≤ 10 % | 24.7 % | 4.7 % | — |
| luma фона | — | 20.83 → 8.32 | 20.77 → 31.45 | — |
| детализация (градиент) | — | 2.516 → 3.274 | 2.521 → 2.368 | — |

Ограничения метрик: Otsu-маска чувствительна к смене яркости фона; bbox/центроид —
прокси, не различают наклон головы и смещение камеры; «появление корпуса/лап/хвоста»
надёжно определяется только визуально. Поэтому визуальная оценка обязательна.

Контактный лист v1/v2 (актуален, v3-ряда нет):
[wp_video_continuation_02c_contact_sheet.jpg](assets/wp_video_continuation_02c_contact_sheet.jpg),
крупные кропы головы — [wp_video_continuation_02c_head_crops.jpg](assets/wp_video_continuation_02c_head_crops.jpg).

## 7. Сохранность данных

Preflight до и после работ совпадает:

| Показатель | До | После |
|---|---|---|
| `jobs` | 92 (88 completed, **0 активных**) | 92 (0 активных) |
| `render_attempts` | 166 | 166 |
| `prompt_revisions` | 93 | **94** (+1 — motion v3, этап C) |
| `artifacts` | 362 | 362 |
| `reference_assets` | 71 (44 approved) | 71 (44 approved) |
| sha256 артефактов | checked=165, mismatch=0, missing=197 | без изменений |
| sha256 approved-рефов | checked=44, mismatch=0, missing=0 | без изменений |
| Шот `2cd6feb3…` | `start_keyframe=3f0d2a9b…`, `approved_attempt=null` | без изменений |

`missing=197` — исторические строки `artifacts` без файла в storage; состояние
существовало до WP и не изменилось. Approved-записи и исходные MP4 не переписывались.
Тестовая БД изолирована (`mary_studio_test`), fixture `production_untouched` подтвердил
неизменность рабочей БД в обоих прогонах.

## 8. Git

- Ветка: `fix/wp-stabilize-02-test-isolation`. Push/merge не выполнялись.
- Чужие изменения сохранены и **не коммитились**: `backend/app/preflight.py`,
  `backend/app/set_shot_prompts.py`.
- Коммит(ы) WP — только файлы этого WP: 4 backend-модуля, новый тест, 5 UI-файлов,
  `docs/DECISIONS.md`, этот отчёт.

## 9. GO / NO-GO

- **Инженерная часть (A/B/C): GO.** Provenance, снапшот промпта, seed и origin/target
  закрыты кодом и тестами; регрессий нет (360 passed дважды); UI собирается;
  production не изменён.
- **GPU-preview v3: NO-GO сейчас** — этап D заблокирован preflight'ом (батарея, LPM,
  доступная память). Повторять preflight непосредственно перед рендером; при
  несоответствии снова STOP.
- **Полный рендер 193 кадров: NO-GO.** v2 не проходит `centroid_dx`/`centroid_dy`
  (0.2007 / −0.0401), v3 не проверен; дрейф кадрирования на 73 кадрах уже ~20 % ширины.
  Approve preview запрещён отдельно (WP-THERMAL-03), автоматического утверждения нет.

## 10. Оставшиеся ограничения

1. `frame_sha256` нельзя проверить интеграционно через БД: approved-референс
   неизменяем (S15); проверка покрыта прямым вызовом серверной функции.
2. У исторического исходника 02A `origin_shot_id=null`; backfill не делался, origin
   трактуется как целевой шот.
3. `source_shot_id` в `continuation` оставлен устаревшим синонимом `target_shot_id` —
   для совместимости старых потребителей.
4. Метрики этапа E — прокси; решение о качестве принимает человек по контактному листу.
5. LTX не имеет camera control/negative prompt: промпт v3 может не удержать голову по
   центру; это проверяется только рендером.
6. `artifacts` без файлов в storage (197 строк) — историческое состояние, вне этого WP.

## 11. Следующий шаг

1. Подключить питание, выключить Low Power Mode, освободить память.
2. Повторить preflight (энергия/LPM/thermal/очередь/backup/память).
3. Один preview v3 на неизменённых параметрах (`3f0d2a9b…`, seed `1909308516`, `safe`,
   576×1024, 73 кадра, 24 fps, CFG 3.0), максимум один job и один attempt.
4. Посчитать метрики v1/v2/v3 и собрать контактный лист; v4 автоматически не запускать.

**STOP.**
