# Mary Studio — локальный запуск и эксплуатация

> Обновлено: 2026-12-26 (код `307354a`). Быстрый старт и обзор — в
> [../README.ru.md](../README.ru.md), контракты API и поведения — в [DECISIONS.md](DECISIONS.md).

## Сервисы

Единый менеджер сервисов — `mary.sh` в корне репозитория (backend, Vite UI, ComfyUI):

```bash
./mary.sh doctor          # проверка окружений, портов и зависимостей
./mary.sh start           # backend :8000, UI :5173, ComfyUI :8188
./mary.sh start --follow  # запуск и сразу monitor
./mary.sh status
./mary.sh logs            # последние строки всех логов
./mary.sh logs comfy --follow   # живой лог ComfyUI (Ctrl+C — только выход из tail)
./mary.sh monitor         # живой прогресс рендера и генерации (--once — один кадр)
./mary.sh stop
```

Скрипт управляет **только своими** процессами: PID хранятся в `runtime/pids/`, логи — в
`runtime/logs/` (каталог вне Git). Процессы, запущенные вручную, показываются как
`RUNNING (external)` и не останавливаются. PostgreSQL и worker не запускаются: доступность
Postgres проверяется, а воркеры (`worker/ltx_worker.py` — реальный,
`worker/fake_worker.py` — тестовый) стартуют вручную, чтобы тяжёлый рендер не начался
случайно.

### Живой прогресс генерации

`./mary.sh monitor` обновляет экран каждые 2 секунды (интервал меняется
`MARY_MONITOR_INTERVAL`, `monitor --once` печатает один кадр), показывает состояния
сервисов, текущий render job, ComfyUI prompt ID, этап, прогресс N/M, прошедшее время и
последние сообщения логов. Монитор не ведёт собственный реестр статусов, а читает уже
существующие источники:

| Показатель | Источник |
|---|---|
| Backend / Frontend / ComfyUI | `runtime/pids/*.pid` + проверка идентичности процесса, health endpoints (`/health`, `/`, `/system_stats`) |
| Postgres | `pg_isready` |
| render job: id, статус, попытка, прошедшее время, ошибка | `GET /api/jobs?limit=10` |
| ComfyUI prompt ID, очередь, время prompt'а | `GET /queue` |
| Этап: подготовка, загрузка модели, генерация, декодирование, сохранение, завершение | строки лога ComfyUI после последнего `got prompt` |
| Прогресс N/M | прогресс-бар в логе ComfyUI (`Denoising: 62%|...| 5/8`), только для активного prompt'а |
| Последние сообщения | хвост `runtime/logs/comfyui.log` и `runtime/logs/backend.log` |

Если достоверного N/M нет (нода не печатает прогресс-бар, prompt не выполняется, ComfyUI
не запущен), монитор пишет `Прогресс: неизвестен (...)` — без фиктивного процента и ETA.
Воркеры `mary.sh` не запускает и показывает строку `MANUAL`; их команды — в
`./mary.sh worker`.

Монитор берёт этап и N/M из лога ComfyUI. LTX-2.5 работает без ComfyUI, поэтому для неё он
показывает только данные job из API, а вывод модели идёт в терминал воркера.

ComfyUI запускается с `PYTHONUNBUFFERED=1`: иначе Python буферизует stdout при записи в
файл и лог отстаёт от реального прогресса. Прогресс-бары разделены `\r`, а не `\n`, —
монитор разбирает их через `tr '\r' '\n'`. Сервисы запускаются в отдельной сессии,
поэтому Ctrl+C в `start --follow` или `logs --follow` не останавливает ComfyUI.

### Импорт производственного плана серии

Из `backend/` (активирован `backend/.venv`):

```bash
python -m app.import_series \
  --manifest ../docs/Nine_Lives_Band_Render_Manifest.json \
  --queue-csv ../docs/Nine_Lives_Band_Shot_Queue.csv \
  --project-title "The Nine Lives Band" --create-project \
  --references-dir ../docs/cats --dry-run   # план без записи в БД

# тот же вызов с --apply: идемпотентная запись, повтор даёт 0 новых строк
python -m app.preflight \
  --manifest ../docs/Nine_Lives_Band_Render_Manifest.json \
  --queue-csv ../docs/Nine_Lives_Band_Shot_Queue.csv \
  --project-title "The Nine Lives Band"     # отчёт готовности, только чтение
```

`preflight` возвращает код 1 при наличии `[FAIL]` и не подменяет отсутствующие файлы
фиктивными. Отчёт последнего импорта — `docs/NINE_LIVES_BAND_IMPORT_REPORT.md`;
контракт — `docs/DECISIONS.md` §4.2.

### Реальный воркер (одна job)

```bash
LTX2_COMPUTE_DTYPE=bfloat16 backend/.venv/bin/python worker/ltx_worker.py --once \
  --token "$(cat ~/.mary-studio/worker-token)"
```

`LTX2_COMPUTE_DTYPE=bfloat16` обязателен для профиля по умолчанию `bf16`: без него job
завершится ошибкой `compute_dtype_not_configured` (§4.33). Токены создаёт `./mary.sh start`.

Воркер берёт одну GPU-job из очереди: видео (`render_video`, `quick_generate`) или кадр
(`ref_keyframe`). Для видео он скачивает входы job (sha256 сверяется), рендерит, продлевая
lease, проверяет MP4 через `ffprobe` и загружает артефакт. Коды ошибок вместо тихих подстановок: `missing_start_image`,
`missing_prompt`, `frames_not_supported`, `start_image_sha256_mismatch`,
`comfy_unavailable`, `comfy_no_output`, `invalid_output`. Контракт — `docs/DECISIONS.md`
§4.3. Тестовый аналог без GPU — `worker/fake_worker.py`.

### Последовательный прогон серии

```bash
# создать прогон: пусто в shot_orders — все шоты проекта
curl -X POST http://127.0.0.1:8000/api/projects/<project_id>/series/runs \
  -H 'Content-Type: application/json' \
  -d '{"shot_orders": [1, 2], "stop_on_error": true}'

curl -X POST http://127.0.0.1:8000/api/series/<run_id>/start

LTX2_COMPUTE_DTYPE=bfloat16 backend/.venv/bin/python worker/ltx_worker.py --series-run <run_id> \
  --long-side 1024 --token "$(cat ~/.mary-studio/worker-token)"
```

`--long-side 1024` при 9:16 даёт 576×1024 — принятое разрешение серии: two-stage half-res
снапит стороны до кратных 64, а 1080×1920 на 16 ГБ RAM не проходит по памяти
(`docs/DECISIONS.md` §4.5).

Воркер циклически спрашивает `POST /api/worker/series/next`, забирает ровно одну job и
рендерит её; следующая job создаётся только после завершения текущей. Управление:
`start`, `pause`, `resume`, `stop-after-current`, `cancel`. UI — `#/series/{run_id}`,
список и создание прогонов — панель «Прогон серии» на `#/shots`. Неготовые шоты попадают
в прогон как `skipped` с причиной (`missing_start_frame`, `missing_prompt`,
`missing_reference`). Контракт — `docs/DECISIONS.md` §4.4.

## Модели и бэкенды

### Видео

| `MARY_VIDEO_BACKEND` | Что запускается | Когда |
|---|---|---|
| не задан | LTX-2.5 через `worker/mlx_direct_cli.py`; без весов 2.5 — LTX-2.3 через ComfyUI | обычная работа (§4.38) |
| `ltx25` | LTX-2.5 через MLX CLI | явный выбор |
| `ltx23` | LTX-2.3 через ComfyUI | откат на прежний путь |
| `ltx23mlx` | LTX-2.3 через MLX CLI, без ComfyUI | сравнение и отладка |
| `k6lite` | Kandinsky 6.0 Lite | только эксперимент: медленнее и слабее по губам |

- Веса LTX-2.5 ищутся в `runtime/bench/weights/ltx25-q8`, другой путь задаёт `MARY_LTX25_MODEL`.
- MLX CLI использует Python-окружение ComfyUI (`runtime/ComfyUI/.venv`, другой путь —
  `MARY_LTX_PYTHON`), но сам сервер ComfyUI для LTX-2.5 не нужен. Если ComfyUI запущен и занят,
  воркер ждёт.
- Рендер под звук (a2v) идёт на той же модели; `MARY_A2V_BACKEND=ltx23` возвращает 2.3. На
  LTX-2.5 он ещё не проверен рендером (§4.39).
- `MARY_RENDER_SIZE=448x832` задаёт размер кадра, стороны кратны 32.

### Ключевые кадры (FLUX)

Окружение и установка описаны в [../flux/README.md](../flux/README.md). По умолчанию берётся
FLUX 3 Klein из `runtime/models/flux3-klein-q4`, без этой папки — FLUX.2 klein. Кадр бывает
стартовым и конечным. Конечный кадр держит лица до конца шота, с a2v он не сочетается (§4.38).

### Память и тепло

- Полный рендер стартует при ≥ 8 GiB доступной памяти, preview при ≥ 6,5 GiB, свободного swap
  нужно ≥ 1,5 GiB.
- Thermal-профиль по умолчанию — `adaptive`: 60 с между шотами, длинная пауза только при нагреве
  (§4.32).
- `LTX2_VAE_DECODE_BUDGET_GB=3` включён по умолчанию: пик на декодировании ниже, декод дольше
  примерно на 8 с (§4.38).

### Кэш промпта и послойная Gemma (LTX-2.3 в ComfyUI)

`./mary.sh` для ComfyUI по умолчанию выставляет `MARY_PROMPT_CACHE=1`, `MARY_GEMMA_STREAM=1` и
`MARY_VAE_TEMPORAL_TILE_FRAMES=16` (см.
[REPORTS/WP_LTX_PROMPT_CACHE_01.md](REPORTS/WP_LTX_PROMPT_CACHE_01.md)). `MARY_PROMPT_CACHE=0`
или `MARY_GEMMA_STREAM=0` отключает соответствующую оптимизацию. Кэш эмбеддингов лежит в
`runtime/cache/prompt_embeds/`; `/mary/release` очищает только память, диск остаётся.

## Черновик шота в Blender

1. Поставить Blender: `brew install --cask blender` (проверено на 5.3.1).
2. На странице шота открыть вкладку «3D», расставить камеру, фигуры и предметы, собрать черновик.
   Во время GPU-job он не запускается (`gpu_busy`).
3. По первому серому кадру сделать стартовый кадр FLUX, затем рендерить шот с этим черновиком:
   LTX пойдёт по его глубине.

Границы: до 832×448 точек, стороны кратны 64, до 241 кадра. С a2v черновик не сочетается. Если
длина или FPS шота изменились, черновик нужно пересобрать (`blockout_outdated`). Контракт — §4.37.

### Готовые движения

Каталог — `backend/app/motion_catalog.json`, файлы наборов лежат в `runtime/assets_ext/<folder>`
(`MARY_MOTION_LIBRARY_ROOT`) и в git не попадают. Скачаны и описаны три набора: люди (19 движений),
звери (кошка, собака, волк, орёл) и голубь. Подбор по промту не подставляет движение другого вида:
он отвечает `not_installed`, `no_clip` или `no_source` (§4.39, §4.40).

### Сверка поз

Кнопка у готового дубля сравнивает суставы в видео с черновиком через Apple Vision. Помощник
собирается при первом запуске в `~/.mary-studio/bin/mary-pose`, для этого нужны Xcode Command Line
Tools. Птиц Vision не знает. Статус дубля сверка не меняет.

### Каталог движений в Obsidian

При старте backend каталог записывается в заметки, если задана папка: `MARY_MOTION_NOTES_DIR` или
путь первой строкой в `~/.mary-studio/motion-notes-dir`. Без настройки функция выключена (§4.41).

## Проверки

```bash
make verify   # backend, воркер и пайплайн, UI, типы; без GPU, нужен PostgreSQL
```
