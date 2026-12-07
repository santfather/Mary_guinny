# WP-VIDEO-CONTINUATION-01 — Video Reference & Continuation Feasibility

- **Дата:** 2026-11-09
- **Режим:** AUDIT + DESIGN + DRY-RUN. GPU-инференс не запускался, job'ы не создавались.
- **Оборудование:** MacBook Pro M3 Pro, 18 GiB unified memory.
- **Окружение:** `ltx_pipelines_mlx`/`ltx_core_mlx` **0.18.0**, `comfyui-ltx2-mlx` **0.2.1**
  (commit `d38b63a`), ffmpeg/ffprobe **7.1.1**, backend alembic `0011_mouth_calibrations`.
- **Запреты соблюдены:** нет GPU-инференса, нет изменений production DB, нет миграций,
  нет cleanup/удаления файлов, нет `git push` и `merge`. Единственная запись в файловую
  систему — этот отчёт.

---

## 0. Краткие выводы (TL;DR)

1. **Видео уже можно загрузить как `Artifact`** (`POST /api/artifacts`, `video/mp4` есть в
   MIME-карте, лимит 256 MiB, сверка sha256). Но артефакт **не привязан к проекту/шоту**,
   не валидируется как видео и не виден в UI. Сейчас в БД **нет ни одного** загруженного
   видео: все 88 `video/mp4` — это `attempt` (86) и `export` (2).
2. **Видео нельзя положить как `ReferenceAsset`**: `POST /api/projects/{id}/references`
   принимает только изображения (`probe_image_bytes`). Значит единственный легальный путь
   кадра — извлечь PNG и загрузить его как изображение.
3. **Извлечения кадров в backend нет.** `app/video_probe.py` разбирает только контейнер
   (длительность, наличие видео/аудио). Всё, что делалось в «Nine Lives», — ручной ffmpeg
   вне системы + загрузка PNG как `reference` → `keyframe` → `promote-keyframe`.
   Это и есть **существующий, уже проверенный на практике Video Continuation**.
4. **LTX-нода умеет только один стартовый кадр.** `LTX2MLXGenerate` имеет единственный
   вход `image`, без `negative_prompt`, без `images[]`, без end-frame и без видео-входа.
5. **Ключевая находка:** в установленной библиотеке 0.18.0 есть **настоящее продолжение
   видео** — `ExtendDistilledPipeline.extend_from_video(...)`: переносит последние
   **25 пиксельных кадров** (4 латентных) видео и соответствующие аудио-токены в новое окно
   и дорисовывает кадры. Работает на **той же** модели `distilled` q4, которая уже лежит
   локально и используется production-шаблоном. То есть **настоящий extend не требует новых
   весов** — требуется обёртка в custom node (сейчас её нет).
6. **Мультикадровые референсы** (в т.ч. «последний кадр») поддержаны уровнем пайплайна:
   `images=[ImageConditioningInput(...)]` с `frame_idx`, где `-1` = последний кадр, и
   `generated_keyframes`. Нода это не пробрасывает → нужна правка **одного файла** custom node,
   не новая архитектура.
7. **Identity/style-референсы как отдельный механизм** (IP-Adapter-подобные, CLIP/DINO
   эмбеддинги, pose guidance) **не поддержаны** — это новые модели и новая архитектура.
   Честный ответ: «сохранить персонажа» сейчас можно только через стартовый кадр + промпт +
   последующий человеческий отбор.
8. **Бесшовность не гарантируется.** Даже в extend стык — это перенос латентов последних
   25 кадров, а не «тот же кадр»; в cut-режиме стык — склейка двух независимых рендеров.
   Нужны метрики + человеческая приёмка; обещать «бесшовно» нельзя.
9. **Производительность.** Измерено на этой машине: 121 кадр @576×1024 = 598.6–850.7 с
   (медиана 767.9), 177 кадров = 922.3 с, peak 16.4–16.8 GiB из 18. POC 3 s = **89 кадров**,
   4 s = **121 кадр**. Оценка extend — 800–1200 с **[ПРОВЕРИТЬ фактическим прогоном]**.
10. **Предлагаются два implementation WP:** MVP без правки модели/ноды (импорт видео + кадр +
    провенанс + метрики стыка) и alpha-extend (обёртка `ExtendDistilledPipeline` в ноду).
    Рендер — только после отдельного разрешения.

---

## 1. Рамки и запреты

Разрешено: читать код и БД (`SELECT`), запускать read-only проверки (ffprobe, `pg_dump`
не выполнялся), писать этот отчёт.

Запрещено и не выполнялось: GPU-инференс, создание Job/Attempt, изменения production DB,
миграции, cleanup, удаление/перемещение файлов, `git push`, `merge`, правки
`docs/ARCHITECTURE.md`.

---

## 2. Предстартовые проверки

### 2.1. Git

```
$ git status --short
 M backend/app/preflight.py
 M backend/app/set_shot_prompts.py
?? docs/REPORTS/WP_NINE_LIVES_REBOOT_REPORT.md
?? docs/Spherical_Horse_S1_Render_Manifest.json
?? docs/cats/zoombies/
?? docs/horse/
?? docs/nine_lives/
$ git rev-parse --abbrev-ref HEAD
fix/wp-stabilize-02-test-isolation
$ git log --oneline -3
8fd564e docs: backup, restore-проверка и готовность production (WP-RENDER-SAFETY-01)
2c2fbe6 docs: аудит производительности и памяти LTX-рендера (WP-RENDER-PERFORMANCE-01)
dc3ec0e fix(ui): постоянный выбор проекта и сохранение в localStorage (WP-UI-FIX-01)
```

Два изменённых файла и пять untracked-путей — наследие WP NINE LIVES, к этому WP отношения
не имеют. Ничего не коммитилось.

### 2.2. Активные job'ы и процессы

```
$ psql -d mary_studio -Atc "select status, count(*) from jobs group by 1 order by 1;"
cancelled|1
completed|86
failed|3
$ psql -d mary_studio -Atc "select id from jobs where status in ('pending','leased','running','retry_wait');"
(пусто)
$ ps aux | grep -Ei 'ltx_worker|uvicorn|ComfyUI|main.py' | grep -v grep
(пусто)
```

Активных job'ов нет, backend/ComfyUI/воркер не запущены — «спокойная» система.

### 2.3. Сохранность DB и storage

```
$ psql -d mary_studio -Atc "select (select count(*) from shots), (select count(*) from render_attempts), (select count(*) from artifacts), (select count(*) from reference_assets), (select count(*) from prompt_revisions), (select count(*) from shot_compositions);"
66|163|357|69|91|2
$ psql -d mary_studio -Atc "select kind, status, count(*) from render_attempts group by 1,2 order by 1,2;"
keyframe|completed|69
video|completed|86
video|failed|8
$ psql -d mary_studio -Atc "select count(*) from shots where approved_attempt_id is not null;"
22
$ psql -d mary_studio -Atc "select version_num from alembic_version;"
0011_mouth_calibrations
$ du -sh storage ; df -h .
285M    storage
/dev/disk3s5   926Gi   820Gi    83Gi    91%   /System/Volumes/Data
```

Проверка целостности: для **каждой** строки `artifacts` файл `storage/<storage_key>`
проверен на существование и **sha256 сверим с БД**.

| Группа | Строк | Файлы | sha256 |
|---|---|---|---|
| `attempt`/`video/mp4` | 86 | есть | совпадает |
| `attempt`/`image/png` | 69 | есть | совпадает |
| `composition`/`image/png` | 2 | есть | совпадает |
| `export`/`video/mp4` | 2 | есть | совпадает |
| `upload`/`audio/mpeg` | 1 | есть | совпадает |
| `upload`/`audio/wav` (`project_audio`) | **197** | **нет** | — |

Итого: 160 из 160 «содержательных» артефактов (все видео, кадры, композиции, экспорт, mp3)
на месте и совпадают по sha256. Отсутствуют только 197 `project_audio` (2026-11-04…05) —
это **известный ранее зафиксированный дефект** (`docs/AUDITS/OPEN_RISKS.md` R-03,
`docs/REPORTS/WP_CLEANUP_01_REPORT.md` §4.2, `docs/AUDITS/COMPONENT_INVENTORY.md` C-39):
артефакты создавались тестами, blob'ы никогда не сохранялись. К видео-контенту и к этому WP
отношения не имеет; **не очищалось и не исправлялось**.

### 2.4. Backup

```
$ ls -1 ~/.mary-studio/backups
wp-cleanup-01  wp-cleanup-01-exec  wp-render-safety-01  wp-stabilize-01
$ du -sh ~/.mary-studio/backups
238M
$ ls -la ~/.mary-studio/backups/wp-render-safety-01/20261108T121448
db/  files/  manifests/
$ ls -la .../db
-rw-r--r--  778594  mary_studio.dump
```

Свежий backup production-БД и файлов существует (2026-11-08 12:14, `custom`-формат,
778 594 B, каталоги `files/{approved_videos,db_exports,docs_horse,master,references,
series_manifests,start_keyframes}` и `manifests/manifest.json`). Восстановление этого
дампа в изолированную БД уже проверялось в WP-RENDER-SAFETY-01 (25 таблиц, 0 расхождений),
повторно здесь не выполнялось.

**Вывод:** состояние пригодно для dry-run проектирования. Никаких действий с DB/storage/backup
не требуется.

---

## 3. Аудит текущих возможностей

### 3.1. Импорт видео

| Что | Факт |
|---|---|
| Endpoint | `POST /api/artifacts?kind=<str>` |
| Тело | сырые байты, `X-Content-SHA256` обязателен, сервер пересчитывает sha256 |
| Лимит | 256 MiB (`MAX_UPLOAD_BYTES`) |
| MIME | `video/mp4` → суффикс `.mp4` (`_MIME_SUFFIX`) |
| Дедуп | `sha256 + kind + source='upload'` → возвращает существующий артефакт |
| Валидация | **нет** (ни ffprobe, ни проверки, что это видео) |
| Привязка к проекту/шоту | **нет** (`Artifact` не имеет `project_id`/`shot_id`) |
| `metadata` | колонка есть (`metadata_json`), но endpoint её не принимает и `ArtifactOut` не отдаёт |
| UI | универсальная `uploadArtifact()` есть, используется только для музыки экспорта |

Ссылки: `backend/app/api/artifacts.py:17-27`, `:70-118`, `backend/app/models.py:418-463`.

**Вывод:** видео как файл загрузить можно, но система не знает, к чему оно относится и
что внутри. В текущей БД загруженных видео нет.

### 3.2. Хранение video artifacts

`Artifact` — иммутабельный content-addressed blob (`storage/blobs/<2>/<sha256>.<ext>`),
источник строго один (S12): `attempt` XOR `composition` XOR `upload`/`import`/`export`.
Для видео это работает: 86 `attempt`-видео + 2 `export`-видео на месте, sha256 совпадают.
Ограничения для «исходного ролика»: нет project-scope, нет роли (`role`), нет ссылки на шот.

### 3.3. Извлечение кадров FFmpeg

В backend **нет** ни endpoint'а, ни функции извлечения кадра. `app/video_probe.py` —
чистый Python, читает `ftyp/moov/mvhd/hdlr` и отдаёт только `duration_s/has_video/has_audio`.
ffmpeg в backend используется в: `app/assembly.py` (сборка), `app/audio_timeline.py`
(аудио-огибающая), `app/shot_audio.py` (рабочий WAV), `app/mouth_animation.py` и
`app/viseme_blend.py` (Talking Preview/POC), `app/api/exports.py` (провенанс версии).
Свободного «вырезать кадр из видео-artifact» нет.

Фактически кадры извлекались **вручную** ffmpeg'ом и загружались как PNG-reference —
см. `docs/REPORTS/WP_NINE_LIVES_REBOOT_REPORT.md` §3 п.5.

### 3.4. LTX image-to-video

- Нода `LTX2MLXGenerate` (`runtime/ComfyUI/custom_nodes/comfyui-ltx2-mlx/nodes/generate.py`):
  входы `pipeline`, `prompt`, `image` (optional), `height`, `width`, `num_frames` (9…257,
  step 8, снап `8k+1`), `seed`, `cfg_scale`, `frame_rate` (1…60), `filename_prefix`.
  **Нет** `negative_prompt`, **нет** `images[]`, **нет** end-frame, **нет** видео-входа.
- Шаблон `comfyui-workflows/ltx23_mlx_q4_i2v.api.json` — один `LoadImage` и
  `pipeline_type="distilled"`, `model_dir="dgrauet/ltx-2.3-mlx-q4"`.
- Адаптер `pipeline/comfyui/ltx_adapter.py`: `REQUIRED_GENERATE_INPUTS`, `snap_frames`
  (`8k+1`), `resolve_size` (кратность 8, лимиты 64…3840 / 64…2160), `bind_workflow`
  требует `generate.image == [<единственный LoadImage>, 0]` — мультикадр технически
  отклоняется на уровне адаптера.
- Уровнем ниже (`ltx_pipelines_mlx/ti2vid_two_stages.py:420-430`) `generate_and_save`
  принимает `images`, `prompt_relay`, `negative_prompt`, `generated_keyframes`,
  `video_guider_params`. `DistilledPipeline` наследует эту подпись — то есть
  production-пайплайн **уже умеет** мультикадровое кондиционирование, его просто не
  пробрасывает нода.

### 3.5. Start/end keyframes

- `Shot.start_keyframe_artifact_id` + `start_keyframe_attempt_id` — **только стартовый**
  кадр. `end_keyframe`/`last_frame` в схеме и коде отсутствуют (grep пуст).
- Стартовый кадр создаётся `POST /api/shots/{id}/keyframe` из:
  (а) утверждённой ревизии композиции, (б) **approved** `ReferenceAsset` (только
  `image/*`, не `multi_view`, sha256 сверяется). Затем `POST .../attempts/{aid}/promote-keyframe`.
- `queue_render` требует `start_keyframe_artifact_id`, иначе 409; поддерживает
  `Idempotency-Key`; `preview=true` → 73 кадра.
- `RenderAttempt.input_artifact_ids` — существующее поле провенанса входов; для
  reference-keyframe сейчас пишется `[]`, а `reference_asset_id`/`reference_sha256`
  кладутся в `parameters`.
- **End-frame на уровне пайплайна есть**: `ImageConditioningInput` с `frame_idx=-1`
  = последний пиксельный кадр, `guide` (не `replace`). Используется только CLI, не нодой.

### 3.6. Reference assets

- `POST /api/projects/{id}/references` — **только изображения** (`probe_image_bytes`,
  `reference_max_pixels`), дедуп по `(project_id, sha256)`, `kind ∈
  {character_reference, location_reference, prop_reference, uploaded}`.
- `ReferenceAsset` имеет `role`, `view`, `pose`, `status`, `metadata_json`
  (там живут `duration_s`, `multi_view`, `original_name`).
- Видео как reference **невозможно** без нового endpoint'а и нового инварианта.

### 3.7. Prompt revisions

`PromptRevision` с версиями по шоту (`prompt_type='motion'`); актуальна последняя версия,
в `parameters_json` хранится `shot_key`. Правка — CLI `python -m app.set_shot_prompts`
(v1 не перезаписывается, пишется v2+). Для continuation промпт продолжения — это
**новая ревизия следующего шота**, механика уже есть.

### 3.8. Shot compositions

`composer.py` (Pillow, RGBA) даёт только `layout mockup`; ревизии композиции
иммутабельны, `approved` не перезаписывается (S15-триггер). Для continuation
композиция не нужна как таковая — нужен кадр; но если кадр готовится композитом,
путь уже есть.

### 3.9. Approved attempts

`shots.approved_attempt_id` — идемпотентный писатель, `approve/reject` по попытке,
`reject` утверждённой снимает указатель (WP-M1). Попытки и их MP4 не удаляются.
`GET /api/projects/{id}/attempts` — пагинация/фильтры/`approved`-флаг. UI `#/attempts` —
side-by-side двух завершённых видео. Это готовая инфраструктура ревью для continuation.

### 3.10. Экспорт и монтаж

`assembly.py` **жёстко**: `TARGET_WIDTH=1080`, `TARGET_HEIGHT=1920`, `TARGET_FPS=24`,
`AUDIO_RATE=48000`, `EXPORT_TIMEOUT_S=600`. `POST /api/projects/{id}/exports` берёт
`clips[{shot_id, attempt_id, trim_start_s, trim_end_s}]` (до 30), проверяет
shot↔project, `attempt.kind='video'`, `status='completed'`,
`artifact.mime_type='video/mp4'`; опционально внешняя аудиодорожка. Апскейл/паддинг —
часть export. Для 30 fps-мастера сборка делалась **внешним ffmpeg**
(`docs/REPORTS/WP_NINE_LIVES_REBOOT_REPORT.md` §6).

### 3.11. Сводная таблица

| Возможность | Статус |
|---|---|
| Загрузить видео как artifact | **есть** (без project-scope/валидации) |
| Хранить видео иммутабельно | **есть** (content-addressed, S12) |
| Привязать видео к шоту | **нет** |
| Извлечь кадр из видео в системе | **нет** (только вручную ffmpeg) |
| PNG → reference → keyframe → promote | **есть** |
| I2V с одним стартовым кадром | **есть** (production) |
| I2V с end-frame / несколькими кадрами | **пайплайн умеет, нода нет** |
| Настоящее продолжение видео (carry латентов) | **библиотека умеет, ноды нет** |
| Identity/style-референсы (адаптеры) | **нет (нужны новые модели)** |
| Ревью/approve попыток | **есть** |
| Сборка/экспорт | **есть** (1080×1920/24 жёстко) |

---

## 4. Ключевая находка: extend/retake в установленной библиотеке

`ltx_pipelines_mlx/extend_distilled.py` (0.18.0) содержит
`ExtendDistilledPipeline.extend_from_video(prompt, video_path, extend_frames, seed,
stage1_steps, stage2_steps, images)`:

- переносит **последние 25 пиксельных кадров** (4 латентных, `EXTEND_CARRY_PIXEL_FRAMES`)
  видео и соответствующие аудио-токены в начало нового окна (`VideoConditionByLatentIndex`,
  strength 1.0) в обоих стадиях distilled;
- окно: `window_frames = 1 + 8 * (carry + extend_frames - 1)`; `extend_frames` — **латентные**
  кадры (8 пиксельных каждый);
- возвращает латенты **всего** клипа (источник + новые кадры), декодирование — один раз;
  стоимость денойза следует за окном, а не за длиной источника;
- **требования:** размер источника кратен **64** по обеим сторонам (двухстадийная сетка),
  источник ≥ 25 кадров; `--direction after` (только в конец);
- **без CFG/negative prompt** (distilled), шаги фиксированы таблицей 8 + 3;
- работает на **той же** модели `dgrauet/ltx-2.3-mlx-q4` (`transformer-distilled.safetensors`
  уже в локальном HF-кэше), новых весов не нужно;
- не обёрнут в ноду: `README.md` аддона прямо пишет «Retake/extend, keyframe interpolation,
  IC-LoRA conditioning … not yet wrapped as nodes», статус аддона — «Early / alpha»;
- сохранение результата в CLI: `_decode_and_save()` → `pipe._load_decoders()` +
  `pipe._decode_and_save_video(latents, audio, path, frame_rate=pipe.source_frame_rate)`.

`RetakePipeline.retake_from_video(prompt, video_path, start_frame, end_frame, seed,
num_steps, cfg_scale, stg_scale, regenerate_audio, negative_prompt)` — перегенерация
сегмента; стоимость следует за **полной** длиной клипа. Полезен для «починки» стыка,
тоже без ноды.

**Почему это важно:** вопрос «Video Continuation — нужны новые модели?» получает
дифференцированный ответ:

- **настоящий перенос движения** — да, реализован в библиотеке; нужна нода + воркер (код);
- **перегенерация сегмента** — да, реализовано; нужна нода + воркер (код);
- **identity/style-адаптеры, video-to-video с сохранением лица** — нет, нужны новые модели;
- **«просто продолжить с последнего кадра»** — уже работает сегодня (cut-режим).

---

## 5. Матрица: поддерживается / правка кода / новые модели

### 5.1. Поддерживается уже сейчас

1. Загрузка видео как artifact (`video/mp4`, sha256, дедуп).
2. Ручное извлечение кадра ffmpeg (вне системы).
3. PNG → `references` → approve → `keyframe` → `promote-keyframe` → I2V.
4. Ревью и approve попыток, сохранение всех отклонённых.
5. Сборка/экспорт (trim, scale/pad, concat, аудио).
6. Prompt-ревизии (v1 не перезаписывается).

### 5.2. Требует только правки кода (без новых весов и без миграций)

1. **Endpoint извлечения кадра** из video-artifact: ffmpeg `-ss`/`-frames:v 1` → PNG →
   `ReferenceAsset` (или новый artifact-kind с провенансом, см. §7.3).
2. **Привязка видео к шоту**: `metadata_json` артефакта (`project_id`, `shot_id`,
   `role='continuation_source'`) + отдача `metadata` в `ArtifactOut` (аддитивно).
3. **Провенанс входа**: `RenderAttempt.input_artifact_ids = [source_video, frame_ref]`,
   `parameters.continuation = {...}` при `queue_render`.
4. **Мультикадровое кондиционирование**: `LTX2MLXGenerate` + autogrow `images`/`end_image`
   с `frame_idx` (`-1` = последний) + `negative_prompt` + `generated_keyframes`;
   адаптер перестаёт требовать единственный `LoadImage`.
5. **Extend-режим**: новая нода `LTX2MLXExtend` (обёртка `ExtendDistilledPipeline`),
   шаблон `comfyui-workflows/ltx23_mlx_q4_extend.json`, ветка в адаптере/воркере
   (`inputs.mode='extend'`, `job.kind` остаётся `render_video` — миграция не нужна).
6. **Метрики стыка**: read-only endpoint (SSIM/PSNR/кадровая разница/яркость/bbox).

### 5.3. Требует новых моделей / архитектуры

1. **Identity / style reference-адаптеры** (IP-Adapter/CLIP/DINO/ControlNet-подобные) —
   в установленном ComfyUI таких нод и весов нет; скачивание запрещено.
2. **Video-to-video с сохранением лица/позы** (полный video conditioning, не только
   carry 25 кадров) — нет модели.
3. **Pose/скелет-контроль** — нет модели.
4. **Автоматическая оценка идентичности** (эмбеддинги CLIP/DINO) — нет модели;
   VLM-оценка (`gemma3:4b` через Ollama) технически возможна, но это тоже GPU-инференс
   и отдельное разрешение.
5. **Гарантия бесшовности** — не инженерная задача «поставить флаг», а свойство
   конкретной модели и конкретного кадра; без тестов не обещается.

---

## 6. Предлагаемый workflow

### 6.1. Video Continuation — MVP (cut, «сегодняшняя» технология)

```
Upload video → Validate → Extract last usable frame → Prepare next shot
→ I2V generation → Review → Assemble
```

1. **Upload.** `POST /api/shots/{id}/continuation-source` (новый, сырое тело): sha256 +
   ffprobe-валидация (mp4, has_video, длительность, fps, размеры кратно 64) → artifact
   `kind='continuation_source'`, `source='upload'`, `metadata={project_id, shot_id,
   role, original_name, probe}`. Дедуп по sha256.
2. **Validate.** Отказ (422) при: нет видео-потока, `mime != video/mp4`, размер не кратен
   64 (для будущего extend), fps ≤ 0, длительность < 0.5 s. Предупреждения (без отказа):
   размер не совпадает с shot-параметрами, fps ≠ timeline_fps.
3. **Extract.** `POST /api/artifacts/{id}/frames` `{position: "last"|"first"|"time_s"}`
   → ffmpeg (последний *декодируемый* кадр: `-sseof -0.1`, fallback на `select` по номеру)
   → PNG. Кадр сохраняется как **`ReferenceAsset`** `kind='uploaded'`,
   `role='continuation_frame_<n>'`, `metadata={source_artifact_id, position, time_s,
   source_sha256}` (PNG проходит существующую валидацию изображений; миграций не нужно).
   Оператор может выбрать последний кадр или любой другой (`time_s`/индекс).
4. **Prepare next shot.** Кадр → approve (человек) → `keyframe {reference_asset_id}` →
   `promote-keyframe`. Промпт продолжения — новая `PromptRevision` следующего шота.
5. **I2V.** `POST /api/shots/{id}/render` (89 кадров = 3 s @30, 576×1024). Провенанс:
   `input_artifact_ids=[video_artifact, frame_reference]`, `parameters.continuation`.
6. **Review.** Человек смотрит попытку в `#/shots/{id}` и `#/attempts`, approve/reject.
7. **Assemble.** Экспорт/внешний ffmpeg; исходный ролик не трогается.

**Сохранность:** исходный ролик — иммутабельный blob с sha256; извлечение кадра — read-only;
новый рендер — новый `RenderAttempt` + новый artifact; approved-попытки и approved-референсы
не перезаписываются (S15), `promote-keyframe` меняет только указатель шота, старые
попытки/артефакты остаются.

### 6.2. Video Continuation — true extend (alpha, отдельный WP)

```
Upload video → Validate (кратность 64, ≥25 кадров) → ExtendDistilled.extend_from_video
→ whole-clip decode → Save MP4 → Review → Assemble
```

- Новая нода `LTX2MLXExtend`: `pipeline`, `video_name` (combo из `input/mary/`, путь через
  `folder_paths` с containment), `prompt`, `extend_frames` (латентные), `seed`,
  `filename_prefix`. Внутри — `ExtendDistilledPipeline.extend_from_video` +
  `_load_decoders()` + `_decode_and_save_video(..., frame_rate=source_frame_rate)`.
- Воркер копирует artifact в `ComfyUI/input/mary/<sha>.mp4` (как сейчас поступает со
  стартовым кадром) и передаёт имя, **не абсолютный путь**.
- Ограничения режима: без negative prompt, только «в конец», источник кратен 64
  (576×1024 подходит: 576 = 9×64, 1024 = 16×64), стоимость — по окну, но декодирование
  всего клипа.
- Поскольку это правка `runtime/ComfyUI/custom_nodes/**` (запрещено без разрешения),
  WP отдельный и только по явному «ок».

### 6.3. Video Reference — несколько кадров источника

Два уровня:

**Уровень A (доступен после правки ноды, без новых моделей).**
Извлечь N кадров (например, 0 %, 25 %, 50 %, 75 %, 100 % длительности) и передать их как
`images=[ImageConditioningInput.at(path, frame_idx, strength)]`:
- `frame_idx=0` → `replace` (стартовый кадр, как сейчас);
- `frame_idx>0` или `-1` → `guide` (промежуточный/последний кадр).
Это даёт контроль **camera angle / background / lighting** через сами кадры и
**character proportions** — через позу в опорных кадрах. Identity не «закрепляется»
механизмом, а наследуется от кадров.

**Уровень B (нужны новые модели).** Отдельные identity/style-эмбеддинги, адаптеры,
pose guidance — вне текущей архитектуры.

Что чем сохраняется (честно):

| Свойство | Чем обеспечивается | Надёжность |
|---|---|---|
| identity | стартовый кадр + промпт + отбор человеком | средняя, не гарантируется |
| visual style | кадры-гиды + промпт | средняя |
| background | кадр-гид на `frame_idx` | зависит от силы и кадра |
| camera angle | первый кадр (replace) | высокая на старте, дрейф возможен |
| lighting | кадры-гиды + промпт | средняя, измеряется метрикой |
| proportions | поза в стартовом кадре | средняя, риск «лишних конечностей» (подтверждено в Nine Lives) |

### 6.4. Инварианты

- Исходный ролик: только `upload`, никогда не изменяется и не удаляется.
- Кадры: производные PNG как `ReferenceAsset` (approved — неизменяем).
- Рендер: только новые `Job`/`RenderAttempt`; ничего не «переиспользуется» с перезаписью.
- `approved` выставляет только человек.
- Происхождение: `input_artifact_ids` + `parameters.continuation` (source artifact,
  frame, position, time_s, source_sha256).

---

## 7. Минимальные изменения backend/UI

### 7.1. Backend (без миграций, аддитивно)

| # | Изменение | Файлы | Объём |
|---|---|---|---|
| B1 | `POST /api/shots/{id}/continuation-source` (сырое тело, sha256, `probe_mp4`, лимит) | новый `backend/app/api/continuation.py`, реестр в `app/main.py` | ~120 строк |
| B2 | `POST /api/artifacts/{id}/frames` → PNG → `ReferenceAsset` | тот же модуль + переиспользование `BlobStore`, `reference_max_pixels` | ~80 строк |
| B3 | `metadata` в `ArtifactOut` + `metadata` при загрузке | `app/api/artifacts.py` | ~10 строк |
| B4 | `input_artifact_ids`/`parameters.continuation` в `queue_render` | `app/api/shots.py:753+` | ~20 строк |
| B5 | `GET /api/shots/{id}/continuity` (SSIM/PSNR/яркость/bbox/diff) | новый `app/continuity.py` + роут | ~150 строк |
| B6 | Extend: `inputs.mode='extend'` в `_job_inputs` | `app/api/worker.py:207-257` | ~10 строк |
| B7 | Extend: нода + шаблон + адаптер | `runtime/ComfyUI/custom_nodes/.../nodes/extend.py`, `comfyui-workflows/ltx23_mlx_q4_extend.json`, `pipeline/comfyui/ltx_adapter.py` | ~250 строк, **требует разрешения** |

Миграции **не нужны**: всё укладывается в существующие `Artifact.metadata_json`,
`ReferenceAsset(kind='uploaded', role=...)`, `RenderAttempt.input_artifact_ids`,
`RenderAttempt.parameters`, `jobs.payload`.

### 7.2. UI

| # | Изменение | Файлы |
|---|---|---|
| U1 | Блок «Продолжение из видео» на `#/shots/{id}`: загрузка, ffprobe-сводка, выбор кадра (последний/`time_s`), превью, «сделать стартовым» | `ui/src/pages/ShotDetailPage.tsx`, `ui/src/api/client.ts`, `ui/src/api/types.ts` |
| U2 | Бейдж «кадр из видео» с `content_url` и ссылкой на исходный artifact | `ui/src/components/ShotReferences.tsx` |
| U3 | Панель метрик стыка (SSIM, Δ яркости, Δ bbox) рядом с плеером попытки | `ui/src/components/JobProgress.tsx`/`ShotDetailPage.tsx` |
| U4 | «Extend (alpha)» — отдельная кнопка под feature-флагом `VITE_FEATURE_VIDEO_EXTEND` | `ui/src/pages/ShotDetailPage.tsx` |

Сейчас UI **не умеет** загрузить произвольный кадр как keyframe: `createKeyframe()`
работает только из утверждённой ревизии композиции
(`ui/src/pages/ShotDetailPage.tsx:229-237`). Это главный UX-пробел.

### 7.3. Что требует решения в `docs/DECISIONS.md`

| Предложение | Почему |
|---|---|
| §4.22 «Источник-видео для продолжения» | новый artifact `kind`, `metadata`-контракт, `ArtifactOut.metadata`, провенанс `input_artifact_ids` |
| §4.23 «Извлечённый кадр» | выбор: `ReferenceAsset` (миграций нет) vs новый `Artifact.source='derived'` (миграция + пересоздание CHECK S12) |
| §4.24 «extend в воркере» | `inputs.mode`, новая нода/шаблон, изменение ComfyUI runtime |
| §4.25 (опц.) «multi-image conditioning» | `images[]`/`end_image`/`negative_prompt` в ноде — контракт шаблона и адаптера |

**Рекомендация:** для кадра использовать `ReferenceAsset` (B2) — не трогает S12,
совпадает с отработанной практикой Nine Lives. Новый `source='derived'` не вводить.

---

## 8. Производительность M3 Pro / 18 GB и план POC

### 8.1. Измеренные факты (эта машина, пресет `safe`, `pipeline_type=distilled`)

| Режим | Кадры | Время | Peak mem | Min avail |
|---|---|---|---|---|
| 4 s @30, 576×1024 | 121 | 598.6–850.7 с (медиана 767.9) | 16 364–16 789 MB | 1 643–2 068 MB |
| 6 s @30, 576×1024 | 177 | 922.3 с | 16 781 MB | 1 651 MB |

Источник: `docs/REPORTS/WP_NINE_LIVES_REBOOT_REPORT.md` §4 (7 прогонов, все `thermal_state=nominal`,
давление памяти до 4, профиль `balanced`).

### 8.2. Оценки (не измерения)

- **89 кадров (3 s)** ≈ 0.74 от 121 → **440–630 с** (линейная экстраполяция).
- **121 кадр (4 s)** — 599–851 с (измерено).
- **Extend 11 латентных (= 88 пиксельных ≈ 2.9 s)**: окно 113 кадров; денойз ≈ 0.93 от
  121-кадрового рендера, плюс кодирование источника (full + half) и декодирование всего
  клипа (121 + 88 = 209 кадров) → **800–1200 с**, peak mem **неизвестен, вероятно ≥ 16.8 GiB**
  **[ПРОВЕРИТЬ]**. Именно поэтому extend — отдельный WP с отдельным замером.

### 8.3. POC-A (cut, разрешённые технологии)

Цель: доказать, что существующий путь даёт пригодное продолжение, и получить числа.

1. Источник: **approved MP4** из WP NINE LIVES (например NLR-01, 121 кадр, 576×1024, 30 fps).
   Копируется read-only, оригинал не изменяется.
2. Извлечь последний кадр и 3–4 альтернативных (25/50/75 %), загрузить как PNG-reference.
3. Для каждой опции: `keyframe` → `promote-keyframe` → рендер **89 кадров** (3 s),
   seed фиксирован, промпт — продолжение сцены.
4. Сравнить с контролем: тот же стартовый кадр, полный 121-кадровый I2V (4 s).
5. Артефакты POC: по одному новому `RenderAttempt` на опцию (не более 4), MP4 + PNG-кадры,
   контактный лист стыка, метрики, телеметрия из `render_attempts.parameters`.

Стоимость: ≤ 4 × ~550 с ≈ 40 мин GPU + простои. **Запуск только по явному разрешению.**

### 8.4. POC-B (true extend, alpha)

1. Нода `LTX2MLXExtend` + шаблон, источник — тот же approved MP4 (576×1024, 121 кадр).
2. `extend_frames = 11` → +88 пиксельных кадров ≈ 2.93 s; результат — клип 209 кадров.
3. Проверки: первые 121 кадр побитово/в допуске совпадают с источником (перекодирование),
   fps/размер сохранены, MP4 валиден по `ffprobe`.
4. Замер: время, `peak_mem_mb`, thermal, pressure; сравнение с POC-A.

Стоимость: 1 прогон **800–1200 с (оценка)**. **Запуск только по явному разрешению и
только после POC-A.**

### 8.5. Стоп-условия (обязательные)

- `thermal_state ∈ {serious, critical}` → пауза (существующий thermal-safe планировщик).
- available memory < 4 GiB на старте → не запускать.
- Питание от батареи и профиль `eco` → не запускать (как в Nine Lives: `balanced`).
- Любой OOM/`external_prompt_lost` → стоп, разбор, не «повторить ещё раз».
- Никаких автоматических серий: один рендер — один ревью.

---

## 9. Контроль непрерывности

### 9.1. Автоматические проверки (доступны сейчас, без новых моделей)

| Проверка | Метод | Порог (предложение) |
|---|---|---|
| Стык кадров | SSIM/PSNR двух кадров (последний источник ↔ первый новый) через ffmpeg; Pillow-diff | SSIM ≥ 0.90 или diff ≤ 2× медианного внутриклипового |
| Скачок камеры | доля пикселей с diff > 32; сдвиг доминирующих границ на уменьшенной копии | ≤ 1.5× внутриклипового baseline |
| Освещение | средняя яркость и RGB-средние стыковых кадров | Δ luma ≤ 10 %, Δ по каналам ≤ 12 % |
| Положение тела | bbox силуэта (порог по фону): центр и высота | Δ центра ≤ 5 % ширины, Δ высоты ≤ 8 % |
| Артефакты на стыке | flicker/outlier-метрика по первым 12 кадрам нового клипа | flicker ≤ 1 % (как в `viseme_blend`) |
| Идентичность | цветовая гистограмма + площадь силуэта vs опорный кадр | эвристика, только сигнал |
| Extend-инвариант | первые 25 кадров нового окна = хвост источника | совпадение в допуске ре-кодирования |

Реализуется как **read-only** endpoint (B5) + контактный лист PNG для человека.

### 9.2. Требует новых моделей

- Настоящая проверка identity (CLIP/DINO-эмбеддинги, face/person re-ID) — нет модели.
- Pose/skeleton-сравнение — нет модели.
- Семантическая оценка кадра VLM — технически возможна на `gemma3:4b`, но это GPU-инференс
  и отдельное разрешение; в POC не включается.

### 9.3. Честная формулировка

> Бесшовное продолжение **не гарантируется**. Cut-режим даёт стык двух независимых
> рендеров; extend переносит латенты последних 25 кадров и может изменить свет, фон и
> мелкую моторику. Приёмка — метрики + глаза человека; «бесшовно» можно будет сказать
> только после серии POC на конкретных клипах.

---

## 10. Риски

| # | Риск | Влияние | Митигация |
|---|---|---|---|
| R1 | Extend — alpha-путь без ноды, не проверялся на 18 GiB | OOM/долгий рендер | отдельный WP, POC-B, стоп-условия, `low_ram` при необходимости |
| R2 | Extend декодирует весь клип | время/память растут с длиной источника | ограничить источник (≤ 177 кадров) в MVP |
| R3 | Cut-режим даёт видимый стык (свет/фон/поза) | «продолжение» выглядит склейкой | выбор кадра, метрики, человеческий отбор, при необходимости retake |
| R4 | Identity/style дрейфует | персонаж «не тот» | стартовый кадр + промпт + отбор; честно документировать |
| R5 | Нет UI-загрузки кадра как keyframe | оператор снова пойдёт в curl | U1 обязателен в MVP |
| R6 | Видео-artifact без project-scope | «потерянные» ролики | `metadata` + `ArtifactOut.metadata` (B1/B3) |
| R7 | Извлечённый кадр как `Artifact.source='derived'` потребует миграции S12 | блокирует MVP | использовать `ReferenceAsset` (B2) |
| R8 | Правка custom node запрещена без разрешения | extend невозможен | отдельный WP + явное «ок» |
| R9 | Память: 16.4–16.8 GiB из 18 уже на 121 кадре | OOM на extend/больших кадрах | `preview`-режим, `low_ram`, лимит кадров, thermal-safe |
| R10 | `project_audio` без blob (197 строк) | шум в аудите storage | зафиксировано как R-03, вне области WP |
| R11 | ffmpeg-извлечение «последнего кадра» может дать не последний декодируемый | стык не с тем кадром | использовать `-sseof`, проверять номер кадра по `ffprobe -count_frames`, для VFR — явный `select` |

---

## 11. Критерии PASS/FAIL

### 11.1. Для этого WP (аудит)

PASS: перечислены все 10 запрошенных возможностей с фактами и ссылками на код; разделены
«есть / нужна правка кода / нужны новые модели»; предложены workflow, изменения, POC,
риски и критерии; GPU/DB/миграции не тронуты.
FAIL: любое утверждение без проверки, любой запуск рендера или запись в БД.

### 11.2. Для POC-A (cut)

PASS (все пункты):
1. MP4 получен: 89 кадров, 576×1024, 30 fps, h264, читается `ffprobe`.
2. Стык: SSIM ≥ 0.90 **или** diff ≤ 2× внутриклипового максимума.
3. Освещение: Δ luma ≤ 10 %.
4. Человек принимает: «персонаж и стиль те же; стык не хуже склеек Nine Lives».
5. Время ≤ 1.2× измеренного baseline для 121 кадра (≤ ~1000 с), peak mem ≤ 16.8 GiB,
   без thermal-остановки и OOM.
6. Исходный approved MP4 и все approved-записи не изменены (sha256 до/после).

FAIL (любой пункт): смена персонажа/стиля, скачок фона/света, лишние конечности,
OOM/kill, расхождение числа кадров/fps, изменение исходников.

### 11.3. Для POC-B (extend)

PASS:
1. Выход = источник + 88 кадров, размер/fps источника сохранены, MP4 валиден.
2. Первые 121 кадр совпадают с источником в допуске ре-кодирования.
3. Новый сегмент: человек принимает непрерывность (свет/фон/поза/персонаж).
4. Нет OOM; peak mem < 17.5 GiB; время в пределах оценки ±30 %.
5. Источник и approved-записи не изменены.

FAIL: OOM/своп-шторм, идентичность/стиль меняются, скачок моторики,
несовпадение первых кадров, артефакты на стыке, выходной файл не декодируется.

---

## 12. Следующий implementation WP

### WP-VIDEO-CONTINUATION-02 — MVP cut (без правки runtime ComfyUI)

Объём: B1–B5 + U1–U3 + `docs/DECISIONS.md` §4.22/§4.23; миграций нет.
Gate: человек разрешает **один** POC-A прогон (89 кадров), результат — по §11.2.
Deliverable: загрузка видео к шоту, извлечение кадра (последний/`time_s`), стартовый кадр
из видео, провенанс, метрики стыка, отчёт с числами.

### WP-VIDEO-CONTINUATION-03 — alpha extend (требует разрешения на runtime)

Объём: B6–B7 + U4 + §4.24; новая нода/шаблон/адаптер, `inputs.mode='extend'`.
Gate: POC-B по §11.3; при провале — фиксируем «extend не пригоден на 18 GiB» и оставляем
только cut-режим.

### WP-VIDEO-CONTINUATION-04 (опционально, после 02/03) — multi-frame reference

Объём: `images[]`/`end_image`/`negative_prompt` в ноде + адаптер (§4.25), мультикадровый
UI-выбор. Gate: сравнение «1 кадр vs 3 кадра vs 5 кадров» на одном шоте.

---

## 13. Что не проверено

1. Фактическая работоспособность `ExtendDistilledPipeline` на q4/18 GiB — **[ПРОВЕРИТЬ]**
   командой CLI (read-only по отношению к Мэри, но GPU): `ltx-2-mlx extend --help` и затем
   один прогон только с разрешения.
2. Peak memory и время extend — оценка, не измерение.
3. Поведение `extend_from_video` на клипах **с аудио** (наши MP4 без звука; сценарий
   «источник со звуком» не проверялся).
4. Качество multi-image conditioning (`frame_idx>0`) на нашей сцене — не проверялось.
5. Качество `retake_from_video` для «починки» стыка — не проверялось.
6. Точное поведение ffmpeg-извлечения последнего кадра на VFR-источниках — не проверялось.
7. UI-путь загрузки кадра отсутствует — только API (проверено чтением кода).

Точные команды для проверки п.1–3 — в §8 (POC) и в `docs/REPORTS/WP_RENDER_SAFETY_01_REPORT.md`
(порядок запуска воркера вне sandbox).

---

## 14. Итог

- Все запрошенные возможности проверены по коду и БД; GPU-инференс, миграции, изменения
  production DB, cleanup, push и merge **не выполнялись**.
- Главный вывод: **cut-режим продолжения уже работает** (ручной ffmpeg + PNG-reference +
  keyframe + I2V) и требует только автоматизации; **настоящий extend реализован в
  библиотеке 0.18.0** и не требует новых весов, но требует новой ноды (alpha); **identity/
  style-референсы требуют новых моделей** и в текущей архитектуре недостижимы.
- Бесшовность не обещается: POC-A и POC-B с метриками и человеческой приёмкой — обязательны.
- Состояние системы на момент аудита: активных job'ов нет, 160/160 содержательных
  artifacts целы (sha256 совпадают), свежий backup production БД есть.

**STOP.** Дальнейшие действия (POC-A, реализация WP-VIDEO-CONTINUATION-02) — только после
явного разрешения.
