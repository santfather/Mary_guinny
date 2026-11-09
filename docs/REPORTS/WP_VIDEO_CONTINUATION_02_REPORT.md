# WP-VIDEO-CONTINUATION-02 — Video Continuation MVP

- **Дата:** 2026-11-09
- **Ветка:** `fix/wp-stabilize-02-test-isolation`
- **HEAD до WP:** `8fd564e docs: backup, restore-проверка и готовность production (WP-RENDER-SAFETY-01)`
- **Коммит реализации:** `da162aa feat: продолжение из видео — исходник, кадр и диагностика стыка (WP-VIDEO-CONTINUATION-02)`
- **Режим:** IMPLEMENTATION + TESTS + NON-GPU ACCEPTANCE. GPU-рендеры, LTX/ComfyUI
  inference, production render jobs, изменения production approvals, cleanup, push и merge
  **не выполнялись**.
- **Основание:** `docs/REPORTS/WP_VIDEO_CONTINUATION_01_REPORT.md`; решение —
  `docs/DECISIONS.md` §4.23.
- **Миграций нет:** `alembic check` → «No new upgrade operations detected».

---

## 1. Preflight

| Проверка | Результат |
|---|---|
| Ветка / HEAD | `fix/wp-stabilize-02-test-isolation` / `8fd564e` |
| `git status --porcelain` до работы | 11 изменённых + 10 untracked (часть — чужие незавершённые работы) |
| `.git/index.lock` | отсутствует |
| Активные jobs (`pending`/`claimed`/`running`) | **0** |
| Jobs по статусам | `cancelled=1`, `completed=86`, `failed=3` |
| `artifacts` без `sha256` | 0 |
| Approved reference assets | 42 (все blob'ы на месте, sha256 совпадают) |
| Backup production БД | сделан в WP-RENDER-SAFETY-01 (`8fd564e`); в этом WP схема и данные не менялись |
| Изоляция изменений | достигнута: в коммит попали только файлы WP (см. §7) |

**Чужие изменения, сознательно не включённые в коммит:**

- `backend/app/preflight.py` (4:3 resolution, другой WP);
- `backend/app/set_shot_prompts.py` (`_confirmed_render`, другой WP);
- `docs/REPORTS/WP_NINE_LIVES_REBOOT_REPORT.md`, `docs/REPORTS/WP_VIDEO_CONTINUATION_01_REPORT.md`
  (отчёт предыдущего аудита — оставлен untracked по правилу «только файлы этого WP»);
- `docs/Spherical_Horse_S1_Render_Manifest.json`, `docs/cats/zoombies/`, `docs/horse/`,
  `docs/nine_lives/`.

Пользовательские файлы не удалялись и не перемещались. `git status` после коммита
подтверждает, что перечисленные изменения остались в рабочем дереве нетронутыми.

---

## 2. Что сделано

### 2.1. Backend

| Файл | Статус | Содержание |
|---|---|---|
| `backend/app/continuation.py` | новый, 361 строка | ffprobe/ffmpeg без новых зависимостей: `probe_video`, `extract_frame` (first/last/time_s, таймаут, VFR), `sample_frames`, `compare_images` (SSIM/разница/яркость/доля изменённых пикселей на копии 96×96 в grayscale), коды ошибок |
| `backend/app/api/continuation.py` | новый, 830 строк | 4 эндпоинта, Pydantic-схемы, дедупликация, проверка области видимости, диагностика стыка |
| `backend/app/api/shots.py` | +73/−1 | `_continuation_provenance`, провенанс в keyframe-attempt, `_continuation_payload` в `queue_render` |
| `backend/app/api/worker.py` | +31/−4 | `inputs.continuation` в `claim`, `input_artifact_ids` = стартовый кадр + исходное видео, `attempt_parameters["continuation"]` |
| `backend/app/config.py` | +6 | лимиты `continuation_*` |
| `backend/app/main.py` | +2 | регистрация роутера |
| `backend/tests/test_continuation.py` | новый, 767 строк | 17 тестов |

Настройки (`Settings`): `continuation_video_max_bytes = 256 МиБ`,
`continuation_max_duration_s = 600`, `continuation_ffmpeg_timeout_s = 120`,
`continuation_frame_max_pixels = 64 Mi`, `continuation_baseline_samples = 12`.

### 2.2. UI

| Файл | Статус | Содержание |
|---|---|---|
| `ui/src/components/ContinuationPanel.tsx` | новый, 530 строк | панель «Продолжить из видео» |
| `ui/src/api/client.ts` | +84/−2 | 4 вызова, расширение `keyframe(referenceAssetId)`, 13 человекочитаемых ошибок |
| `ui/src/api/types.ts` | +78 | `ContinuationSource`, `ContinuationFrame`, `ContinuationInventory`, `Continuity`, `FramePosition` |
| `ui/src/pages/ShotDetailPage.tsx` | +3 | панель после секции «Стартовый кадр» |
| `ui/src/styles.css` | +16 | `.continuation-block` по образцу `.mouth-block` |

---

## 3. Новые API-контракты

Все пути аддитивные; существующие эндпоинты, схемы БД и worker-протокол не менялись.

### 3.1. `POST /api/shots/{shot_id}/continuation-source`

Тело — сырые байты MP4. Заголовки: `Content-Type: video/mp4|application/mp4`,
необязательные `X-Content-SHA256` (сверяется с посчитанным) и `X-Original-Name`
(обрезается до 200 символов, путь отбрасывается).

| Код | Условие |
|---|---|
| 201 | создан новый артефакт-исходник |
| 200 | тот же файл уже привязан к этому шоту (идемпотентный повтор) |
| 404 | шот не найден |
| 413 | размер > `continuation_video_max_bytes` |
| 422 | `unsupported_video_type`, `empty_body`, `sha256_mismatch`, `invalid_mp4`, `invalid_video`, `missing_video_stream`, `video_too_short`, `video_too_long`, `ffprobe_failed` |

Ответ `ContinuationSourceOut`: `artifact_id`, `project_id`, `shot_id`, `sha256`,
`mime_type`, `bytes`, `duration_s`, `width`, `height`, `fps`, `codec`, `format_name`,
`has_audio`, `frame_count`, `extend_compatible`, `warnings`, `original_name`,
`content_url`, `created_at`.

### 3.2. `GET /api/shots/{shot_id}/continuation`

`ContinuationInventory` — `sources[]` + `frames[]` этого шота (связь
«исходник ↔ извлечённые кадры»).

### 3.3. `POST /api/artifacts/{artifact_id}/frames`

Тело: `{"position": "first"|"last"|"time_s", "time_s": number|null}`.

| Код | Условие |
|---|---|
| 201 | создан PNG-референс (`role='continuation_frame'`, `status='draft'`) |
| 200 | такой же кадр уже существует (тот же источник/позиция/время либо тот же sha256 в проекте) |
| 404 | артефакт не найден |
| 409 | `artifact is not an mp4 video`, `artifact_has_no_shot`, `artifact project link mismatch`, `artifact content is missing`, `artifact file sha256 mismatch`, `duplicate_reference` |
| 413 | `frame_too_large` |
| 422 | `invalid_frame_time`, `invalid_frame`, `ffmpeg_timeout`, `ffmpeg_failed`, `ffmpeg_missing`, `invalid_video`, `missing_video_stream` |

Область видимости (проект/шот) берётся **только из БД** — `metadata.shot_id` либо
`render_attempt → shot`; клиент передаёт лишь UUID артефакта. `storage_key`
валидируется `validate_storage_key`, поэтому path traversal исключён; исходный MP4
только читается (sha256 файла сверяется с артефактом).

### 3.4. `GET /api/shots/{shot_id}/continuity?attempt_id=<uuid>`

`ContinuityOut`: `status` (`ok` / `awaiting_render`), `diagnostic: true`,
`source_artifact_id`, `attempt_id`, `seam {ssim, mean_abs_diff, luma_delta_ratio,
changed_ratio}`, `baseline {samples, ssim_mean, ssim_min, mean_abs_diff_mean}`,
`jump_ratio`, `notes[]`.

- без готового видео-ролика — `status="awaiting_render"`, `seam/baseline/jump_ratio =
  null` (**числа не выдумываются**);
- нет исходника — 409 `continuation_source_missing`;
- метрики помечены диагностическими в `notes` и не участвуют в approve.

### 3.5. Изменения существующих контрактов (аддитивные)

- `POST /api/shots/{id}/keyframe` — параметр `reference_asset_id` уже поддерживался;
  добавлено заполнение `parameters.source="continuation_frame"` и
  `parameters.continuation` при кадре из видео;
- `jobs.payload.continuation` и `inputs.continuation` (worker `claim`) — новый
  необязательный ключ; воркеры, которые его не читают, работают как раньше;
- `render_attempts.parameters.continuation` + `input_artifact_ids` включает исходное
  видео.

---

## 4. UI-сценарии

Панель **«Продолжить из видео»** на `#/shots/{id}` (между «Стартовый кадр» и
прогрессом job):

1. **Загрузка.** Выбор MP4 → загрузка с прогрессом идущих запросов → параметры файла
   (длительность, размер кадра, fps, кодек, аудио, кадры) + `warnings`
   (`extend_not_supported`, `fps_unknown`), ссылка «Открыть исходное видео».
2. **Кадр.** Выбор позиции (`последний` / `первый` / `по времени` + поле секунд) →
   «Извлечь кадр» → превью, approve/reject существующим API, «Создать keyframe».
3. **Продолжение.** «Сделать стартовым» (`promote-keyframe`) → «Подготовить рендер
   продолжения» (`POST /api/shots/{id}/render`); после старта показывается связь
   «исходник → кадр → попытка» (бейдж `promotedFromVideo` вычисляется из
   `render_parameters.source === "continuation_frame"`).
4. **Диагностика.** `awaiting_render` → бейдж и пояснение; после рендера — SSIM,
   разница, яркость, `jump_ratio` против внутриклипового baseline и `notes`.

Ошибки показываются текстом (`DETAIL_MESSAGES`): неподдерживаемый тип, битый MP4,
слишком короткое/длинное видео, неверное время кадра, таймаут FFmpeg, кадр слишком
большой, чужой исходник и т. д. Навигация, выбор проекта и обычный image-to-video
workflow не изменены.

---

## 5. Результаты тестов

Все команды запускались из `backend/` (Python 3.13.1, ffmpeg/ffprobe 7.1.1) и `ui/`.

### 5.1. Новый набор

```
.venv/bin/python -m pytest tests/test_continuation.py -q
17 passed, 2 warnings in 4.18s
```

17 тестов: `probe_video_reads_real_container`, `probe_video_rejects_non_video`,
`extract_first_last_and_time_frame`, `extract_frame_rejects_bad_time`,
`compare_images_and_baseline_sampling`, `probe_video_and_last_frame_handle_vfr`,
`upload_source_is_immutable_and_idempotent`, `upload_source_rejects_invalid_input`,
`upload_source_enforces_duration_and_size_limits`,
`extract_frame_creates_reference_and_link`,
`extract_frame_positions_and_validation`,
`extract_frame_rejects_non_video_and_unscoped_artifact`,
`extract_frame_detects_missing_or_tampered_content`,
`continuation_keyframe_and_render_provenance`,
`foreign_project_source_cannot_be_used_for_keyframe`,
`continuity_requires_source_and_reports_awaiting_render`,
`continuity_metrics_on_finished_attempt`.

Покрыто по брифу: unit (ffprobe/ffmpeg/SSIM), API integration в изолированной
`mary_studio_test` (rollback-транзакция), короткие реальные MP4, VFR
(`select=lt(n\,5)+gte(n\,5)*not(mod(n\,3))`), невалидный/битый MP4, дубликаты,
чужой проект/шот, неверное `time_s`, повторные запросы (200 + тот же id), сохранность
approved-артефактов (попытка подделать approved-кадр упирается в триггер S15),
отсутствие/подмена blob'а.

### 5.2. Backend regression suite — дважды (требование брифа)

```
Прогон 1: .venv/bin/python -m pytest tests -q
349 passed, 2 warnings in 22.61s

Прогон 2: .venv/bin/python -m pytest tests -q
349 passed, 2 warnings in 22.42s
```

Предупреждения только внешние: deprecated `httpx`/Starlette `TestClient` и
`alembic path_separator`. Пропусков и xfail нет.

### 5.3. UI

```
cd ui && npm run build
dist/index.html                0.40 kB │ gzip:   0.27 kB
dist/assets/index-CQvAbvu1.css 15.08 kB │ gzip:   3.20 kB
dist/assets/index-mb3UksgP.js 383.34 kB │ gzip: 108.50 kB
✓ built in 476ms

cd ui && npm test
tests 10, pass 10, fail 0, duration_ms 73.5
```

`npm run build` = `tsc --noEmit && vite build`, ошибок типов нет.

### 5.4. Схема БД

```
cd backend && .venv/bin/alembic check
No new upgrade operations detected.
```

---

## 6. Сохранность DB и storage

### 6.1. Методика

- production DB: `production_snapshot()` — `count(*)` + md5 агрегата строк по
  `artifacts`, `jobs`, `render_attempts`, `events`, `reference_assets`;
- storage: обход `storage/` (`159` файлов), sha256 содержимого каждого файла,
  агрегированный sha256 по парам `relative_path:sha256`.

Снимки сняты **до** двух прогонов regression suite и **после** них.

| Объект | До тестов | После тестов |
|---|---|---|
| `artifacts` | 357 / `c7f598ecf019c0c94d769244f0779776` | 357 / `c7f598ecf019c0c94d769244f0779776` |
| `jobs` | 90 / `3398c59e968d74e54b3425c348e1dd2e` | 90 / `3398c59e968d74e54b3425c348e1dd2e` |
| `render_attempts` | 163 / `15cf413c37b5bd5ec3c38d2a29a3f755` | 163 / `15cf413c37b5bd5ec3c38d2a29a3f755` |
| `events` | 18159 / `cf844c530fdd54d6abec7e32200b6657` | 18159 / `cf844c530fdd54d6abec7e32200b6657` |
| `reference_assets` | 69 / `72affcacc25ef16698efb1d685d16349` | 69 / `72affcacc25ef16698efb1d685d16349` |
| `storage` | 159 файлов / `5ba0710a0e7b997d0e0ad08cd1de1c5d7bb6f44b009cc36676b2681c19306fa2` | 159 / `5ba0710a0e7b997d0e0ad08cd1de1c5d7bb6f44b009cc36676b2681c19306fa2` |

Всё совпало: тесты не писали в production DB/storage.

### 6.2. Целостность approved assets

- 42 approved `reference_assets`: blob'ы на месте, sha256 совпадают (`missing=0`,
  `mismatch=0`);
- 357 строк `artifacts`: у всех непустой `sha256`.

**Найденное ранее расхождение (не связано с этим WP):** 197 артефактов
`kind='project_audio'` (созданы 2026-11-04…11-05) ссылаются на отсутствующие blob'ы
(`artifacts: checked=357 missing=197 sha256_mismatch=0`). Это следы тестовых прогонов
до включения изоляции БД (WP-STABILIZE-02): строки в production DB, файлы — во
временном `storage_root`. Approved-записей и рендеров это не касается, но строки
остаются мусором в production БД. Чистка **не выполнялась** (запрет брифа).

---

## 7. Git

```
da162aa feat: продолжение из видео — исходник, кадр и диагностика стыка (WP-VIDEO-CONTINUATION-02)
13 files changed, 2849 insertions(+), 9 deletions(-)
```

Файлы коммита: `backend/app/continuation.py`, `backend/app/api/continuation.py`,
`backend/app/api/shots.py`, `backend/app/api/worker.py`, `backend/app/config.py`,
`backend/app/main.py`, `backend/tests/test_continuation.py`, `ui/src/api/client.ts`,
`ui/src/api/types.ts`, `ui/src/components/ContinuationPanel.tsx`,
`ui/src/pages/ShotDetailPage.tsx`, `ui/src/styles.css`, `docs/DECISIONS.md`.

Отчёт коммитится отдельным коммитом (сам себя в хеше указать не может). Push и merge
не выполнялись.

---

## 8. Отклонения от брифа

1. **Дедупликация исходника.** Бриф требует «безопасную дедупликацию». Выбран вариант:
   тот же файл для того же шота → 200 и существующий артефакт; тот же файл для другого
   шота → новый артефакт со своим `metadata.project_id/shot_id`, но blob
   переиспользуется (файл не пишется второй раз). Альтернатива (409 как в WP-M6)
   блокировала бы легитимное использование одного ролика в разных шотах. Зафиксировано
   в `docs/DECISIONS.md` §4.23 п.2.
2. **Извлечение кадров не ограничено continuation-исходниками.** `POST
   /api/artifacts/{id}/frames` работает с любым `video/mp4`-артефактом, у которого
   выводима область шота (continuation source или render attempt). Это позволяет
   извлечь кадр из уже утверждённого ролика без повторной загрузки — функциональность
   шире брифа, доступ строго по данным БД.
3. **Отчёт предыдущего WP** (`WP_VIDEO_CONTINUATION_01_REPORT.md`) оставлен untracked:
   формально он чужой для этого WP, но является основанием. Если нужно — закоммитить
   отдельно.
4. **Кадры-референсы** создаются `status='draft'`; approve и `promote-keyframe`
   выполняет человек существующими эндпоинтами. Новых писателей approved-состояний нет.

---

## 9. Точная процедура одного POC-A рендера (только после отдельного разрешения)

Предусловия:

1. `git log -1 --oneline` содержит `da162aa`; `git status` — без изменений в
   `backend/app/api/shots.py`, `worker.py`, `pipeline/comfyui/ltx_adapter.py`,
   `comfyui-workflows/`.
2. Нет активных job'ов: `SELECT count(*) FROM jobs WHERE status IN ('pending','claimed','running')` → 0.
3. Питание от сети, `thermal_profile=balanced`, ComfyUI запущен на `127.0.0.1:8188`
   (LTX 2.3 MLX q4, без обновления custom nodes).
4. Выбран утверждённый ролик-источник (например approved MP4 шота NLB-24:
   576×1024, 24 fps, 193 кадра) и **целевой** шот для продолжения (NLB-25 или новый).

Шаги:

1. `uvicorn app.main:app` (backend) и `cd ui && npm run dev`.
2. Открыть `#/shots/{target_shot_id}` → панель «Продолжить из видео» → загрузить MP4
   источника (или выбрать уже загруженный исходник).
3. Проверить параметры: `576×1024`, `24 fps`, `duration ≈ 8.04`, `warnings`.
4. Позиция `последний` → «Извлечь кадр» → превью → **«Утвердить»**
   (`POST /api/reference-assets/{id}/approve`, только человек).
5. «Создать keyframe» (`POST /api/shots/{target}/keyframe` с `reference_asset_id`) →
   «Сделать стартовым» (`promote-keyframe`).
6. «Подготовить рендер продолжения» → `POST /api/shots/{target}/render`.
   Для дешёвой первой проверки — preview (`{"preview": true}`, 73 кадра,
   `parameters.preview=true`; такой ролик нельзя approve).
7. Запустить воркер:

   ```bash
   backend/.venv/bin/python worker/ltx_worker.py --once \
     --preset safe --thermal-profile balanced \
     --token "$MARY_WORKER_TOKEN"
   ```

8. После `completed`: открыть панель диагностики. Ожидаемо `status="ok"`, `seam.ssim`,
   `jump_ratio`, `notes`; `render_attempts.parameters.continuation` содержит
   `source_artifact_id`, `source_sha256`, `frame_reference_id`, `position`, `time_s`,
   `prompt_revision_id`.
9. Снять `peak_mem_mb`, время рендера, thermal-телеметрию из
   `render_attempts.parameters`; приложить контактный лист «последний кадр источника /
   первый кадр продолжения».

Стоимость по аудиту: 193 кадра ≈ 550–850 с (`safe`), preview 73 кадра — дешевле;
peak mem ожидается ≈ 16 ГиБ **[ПРОВЕРИТЬ на живой машине]**.

---

## 10. Критерии GO/NO-GO для следующего этапа

GO (можно переходить к WP-VIDEO-CONTINUATION-03 / extend), если **все** пункты верны:

1. POC-A дал валидный MP4: `ffprobe` — 576×1024, 24 fps, h264, длительность > 0.
2. `seam.ssim ≥ 0.90` **или** `seam.mean_abs_diff ≤ 2 × baseline.mean_abs_diff_mean`.
3. `seam.luma_delta_ratio ≤ 0.10`.
4. Человек принимает стык глазами: персонаж и стиль те же, стык не хуже монтажных
   склеек серии.
5. Провенанс в `render_attempts.parameters.continuation` заполнен и совпадает с
   исходником/кадром; `input_artifact_ids` содержит исходное видео.
6. Нет регрессий: повторный `pytest tests -q` → 349 passed; `npm run build` — успех.
7. Approved-артефакты и предыдущие попытки не изменились (снимок до/после прогона).

NO-GO (остановиться и вернуться к дизайну), если:

- метрики стыка хуже п.2–3 при визуально приемлемом кадре (тогда калибровать пороги,
  но не «подтверждать» метриками качество);
- воркер получает `missing_start_image`, `start_image_sha256_mismatch` или
  `frames_not_supported`;
- `peak_mem_mb` приводит к swap/`serious`/`critical` (срабатывает thermal pause);
- любой шаг потребовал изменить runtime custom nodes, веса или схему БД.

---

## 11. Оставшиеся риски

1. **Качество стыка не проверено вживую:** GPU-рендер запрещён, поэтому `awaiting_render`
   и пороги §10 — только план. Ни один пользовательский MP4 через реальный LTX не
   проходил.
2. **VFR-источники:** последний кадр берётся `-sseof -1.0` + `-update 1`; корректность
   подтверждена синтетическим VFR-клипом, реальные VFR-телефоны не проверялись
   **[ПРОВЕРИТЬ]**.
3. **Очень длинные ролики:** 600 с и 256 МиБ — лимиты конфигурации; ffprobe/ffmpeg на
   предельных значениях по времени не замерялись.
4. **Метрики на 96×96 grayscale** чувствительны к компрессии и шуму; они
   диагностические и не заменяют приёмку человеком.
5. **Исторический мусор в production DB:** 197 `project_audio`-артефактов без blob'ов
   (см. §6.2). Требует отдельного решения о чистке.
6. **UI:** панель проверена сборкой и unit-тестами; сквозной клик в браузере против
   живого backend в этом WP не выполнялся **[ПРОВЕРИТЬ]** — риск в разметке/состояниях
   панели.

---

## 12. Итог

MVP продолжения из видео реализован без миграций и без GPU: импорт MP4 к шоту,
извлечение первого/последнего/по-времени кадра как draft-референса, провенанс
«исходник → кадр → keyframe → job → attempt», панель в UI и read-only диагностика
стыка с честным `awaiting_render`. Все проверки зелёные, production DB/storage
не изменились.

**STOP.** Ожидается разрешение человека на один POC-A рендер (§9) и решение по
критериям §10.
