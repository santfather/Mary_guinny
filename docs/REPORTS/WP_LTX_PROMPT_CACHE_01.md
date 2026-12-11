# WP-LTX-PROMPT-CACHE-01 — остановка на фазе 0

- **Дата:** 2026-12-11
- **Ветка:** `wp-ltx-prompt-cache-01` от `d9e8ef5`
- **Статус:** фаза 0 не завершена; фаза A реализована и проверена CPU-тестами, но замеры A не выполнены. STOP A не достигнут.
- **Push:** не делался; `main` не трогал.

## Блокер: admission воркера

Перед первым baseline-рендером render-agent показывает:

```text
available_mb: 4996–5096
admission: {allowed: false, reason: "memory_low"}
pause: {active: true, reason: "memory_low"}
```

Порог `full_min_available_gib=7.0` (из `projects`/worker), на машине ~5 ГБ
доступно. `ComfyUI /free` вызван (HTTP 200), свободная память не выросла.
Воркер стоит на паузе с 11:22; очередь пуста.

Без baseline нельзя честно проверить бит-в-бит A. Порог/профили не менял —
это запрещено WP. Нужно освободить ~2 ГБ (закрыть Pixel Starships/Steam/VM)
или решение Vlad о временном пороге; после этого рендер можно запустить.

## Что уже наблюдалось до остановки (не baseline)

В `runtime/logs/render_metrics.jsonl` есть один прошлый рендер тестового шота
`ff955811-f2d0-49ce-a9c9-0fe6c500c47c` (41 кадр, 352×640, 12 fps, seed 42):
`total_s=76.261`, профиль `bf16`, artifact `81051baa-...`. Это **один** прогон,
не два; использовать его как baseline без второго нельзя. `MARY_METAL` для
соответствующего ComfyUI-прогона: `peak_mb=7877` (по журналу).

## Фаза A: что сделано

Коммит `0f10ad8 feat(ltx): кэш эмбеддингов промпта для LTX-2.3`.

Файлы:

- `pipeline/comfyui/mlx_prompt_cache.py` — точный кэш:
  - `MARY_PROMPT_CACHE=1`, иначе no-op;
  - ключ: текст, `gemma_model_id`, `model_dir`, size/mtime `connector.safetensors`,
    `LTX2_GEMMA_MAX_LENGTH`, `LTX2_COMPUTE_DTYPE`, версия `ltx-pipelines-mlx`, `gemma3`;
  - LRU 32 + `runtime/cache/prompt_embeds/<sha>.safetensors` с метаданными;
  - битый/чужой файл — промах и удаление;
  - строка `MARY_PROMPT_CACHE {"hit":...}`;
  - LTX-2.5 (`_is_25`) и другие пайплайны идут оригинальным путём.
- `scripts/apply_ltx_runtime_patch.py` — идемпотентный hook в `nodes/__init__.py`,
  `--dry-run/--check/--rollback`, отказ на неизвестной ревизии; VAE-hook
  воспроизводится тем же шагом.
- `scripts/check_prompt_cache.py` — проверка 3 реальных промптов обычным путём
  против кэша через `np.array_equal` (не запускался из-за памяти).
- `tests/test_mlx_prompt_cache.py` — 7 CPU-тестов: ключ, disabled, версия,
  hit без загрузчика, disk hit, битый файл, LTX-2.5 fallback.
- `tests/test_ltx_runtime_patch.py` — тесты hook `__init__.py`.
- Runtime hook установлен в `runtime/ComfyUI/.../nodes/__init__.py`; без
  `MARY_PROMPT_CACHE=1` он возвращает `off` и поведение не меняет.

## Проверки

- A-тесты: `13 passed`.
- `make verify`: exit 0 (backend/root/UI/typecheck).
- `scripts/apply_ltx_runtime_patch.py --check`: `generate.py` и `__init__.py` уже
  patched.
- Baseline/A-рендеры: **не запускались** из-за admission.

## Что нужно от Vlad

1. Освободить ~2 ГБ (закрыть игру/Steam/VM) либо разрешить временно снизить
   `full_min_available_gib` только на время baseline; я порог не менял.
2. После этого: два baseline-рендера шота `ff955811...` (seed 42, bf16, 352×640,
   12 fps), затем рестарт ComfyUI с `MARY_PROMPT_CACHE=1`, рендеры промах/память/
   диск, `check_prompt_cache.py`, таблица и STOP A.

Фаза B не начиналась; `tests/update-verify` и прочие несвязанные пути не трогал.

## Мелкие правки A (без рендеров)

Коммит `7a4a8bb fix(ltx): LRU кэша 8, пик кодирования и disk tmp`:

- LRU в памяти: **8** записей (диск не ограничен).
- Исправлен tmp-файл safetensors: MLX требует суффикс `.safetensors`;
  раньше `disk save` молча падал.
- `scripts/check_prompt_cache.py` печатает `MARY_ENCODE_PEAK` для normal/miss/hit.
- `apply_ltx_runtime_patch.py`: `/mary/release` теперь вызывает
  `CACHE.clear()`; тест release-hook.
- Тест LRU 8.

### Проверка точности A (3 реальных промпта)

`runtime/ComfyUI/.venv/bin/python scripts/check_prompt_cache.py --model-dir dgrauet/ltx-2.3-mlx-q4 ...`

| prompt | normal peak MB | miss peak MB | hit peak MB | miss | hit |
|---|---:|---:|---:|---|---|
| 1 | 14573 | 14585 | 0 | OK | OK |
| 2 | 14597 | 14597 | 0 | OK | OK |
| 3 | 14597 | 14597 | 0 | OK | OK |

- `errors` сравнение: `np.array_equal` для video/audio после приведения к float32; все OK.
- На диске 3 файла `runtime/cache/prompt_embeds/*.safetensors` по ~12.6 МБ.
- Цифры 14,6 ГБ — это **измерительный скрипт**, который держит normal+connector
  полностью; это не pipeline-пик. Hit не грузит Gemma и даёт 0 нового пика.

## Фаза B: послойная Gemma 3

Коммит `08da248 feat(ltx): послойная Gemma 3 и очистка кэша в /mary/release`.

- `pipeline/comfyui/mlx_gemma_stream.py`:
  - `mlx_lm.load(..., lazy=True)`;
  - `UseOnce` на `embed_tokens` и 48 слоёв: веса слоя материализуются перед
    вызовом, выход eval, слой освобождается;
  - все 49 hidden остаются;
  - коннектор грузится после Gemma; проекция и 8+8 блоков коннектора идут
    через `_OneSideProjection`/`UseOnce`;
  - `MARY_GEMMA_STREAM=1`, Gemma 4/LTX-2.5 и выключенный флаг — оригинал.
- `scripts/check_gemma_stream.py` — сравнение 49 hidden + итоговых эмбеддингов
  и пиков.
- Hook в `nodes/__init__.py` через `apply_ltx_runtime_patch.py`; VAE/prompt
  hooks сохранены, `--check/--dry-run/--rollback` работают.
- Тесты: `tests/test_mlx_gemma_stream.py` (4 CPU), `test_ltx_runtime_patch`
  (release/stream hook).

### Сверка B (3 реальных промпта)

`MARY_GEMMA_CONNECTOR_MB 6051` (файл коннектора).

| prompt | hidden | hidden_equal | final_equal | normal peak MB | stream peak MB |
|---|---:|---|---|---:|---:|
| 1 | 49 | True | True | 14573 | 3695 |
| 2 | 49 | True | True | 14585 | 4075 |
| 3 | 49 | True | True | 14585 | 4075 |

Итог: 49 скрытых состояний и итоговые эмбеддинги **бит-в-бит** (после
float32 для np), пик послойного кодирования 3,7–4,1 ГБ против 14,6 ГБ
обычного прямого скрипта. Рендеры B не запускались.

## Память в простое (после проверок)

`sysctl vm.swapusage`: total 6144 МБ, used 4693 МБ, free 1451 МБ.
`ps -axo pid,rss,comm` топ-15 (RSS, МБ):

```text
PID      RSS_MB COMMAND
87503     539.8 /Applications/DeepSeek Harness.app/.../DeepSeek Harness Helper (Renderer)
64057     271.1 /Applications/Claude.app/.../Claude Helper (Renderer)
87795     173.6 /Applications/DeepSeek Harness.app/Contents/MacOS/DeepSeek Harness
64025     136.1 /Applications/Claude.app/Contents/MacOS/Claude
87496      69.2 /Applications/DeepSeek Harness.app/Contents/MacOS/DeepSeek Harness
87278      54.6 /Applications/Telegram.app/Contents/MacOS/Telegram
16374      49.7 .../backend/.venv/bin/uvicorn app.main:app
400        43.4 .../WindowServer
735        37.8 .../runtime/ComfyUI/.venv/bin/python
87497      37.6 /Applications/DeepSeek Harness.app/...
528        35.9 .../AppleBCMWLAN.dext
64039      34.8 /Applications/Claude.app/...
79210      29.8 .../Virtualization.framework/.../VirtualMachine
631        29.1 /System/Library/CoreServices/Finder.app
84126      27.5 .../worker/ltx_worker.py
```

(ComfyUI PID 16414 в топ-15 не попал; он был ~0,4 ГБ в предыдущем снимке.)

## Проверки и коммиты

- `make verify` — **EXIT 0** (backend/root/UI/typecheck).
- A/B targeted tests — **19 passed**.
- Коммиты в ветке:
  - `0f10ad8` — A cache;
  - `1b4e029` — отчёт о блокере;
  - `7a4a8bb` — LRU 8/release/peak;
  - `08da248` — B stream.
- Push не делал; `main` не трогал.

## STOP

Phase A render-замеры (peak/RSS/swap/framemd5 на реальном рендере) всё ещё
заблокированы admission `memory_low`; baseline-рендеры не запускались. B-рендеры
не запускались по заданию. Готово к STOP и ожиданию Vlad.

## Рендеры (2026-12-11, после освобождения памяти)

Все рендеры — через очередь приложения, шот `ff955811…`, seed 42, bf16,
352×640 @ 12 fps, кроме контроля 480×864 @ 24 fps. Admission проверялся
перед каждым запуском; порог не менялся. ComfyUI после всех прогонов оставлен
**без флагов**, worker — 352×640.

| режим | peak_mb | RSS ComfyUI, MB | swap used до → после | total_s | кэш | framemd5 / звук |
|---|---:|---:|---|---:|---|---|
| база 1b | 8863 | 5218.9 | 3556 → 3793 (total 5120) | 86.516 | — | = база 2 |
| база 2 | 8863 | 4704.1 | 3446 → 3604 (total 5120) | 87.206 | — | = база 1b |
| A miss | 8875 | 5028.3 | 3609 → 3813 | 86.263 | encode | = база |
| A memory | 8875 | 3255.2 | 3773 → 3757 | 70.970 | memory | = база |
| A disk | 8875 | 3275.8 | 3733 → 3653 | 70.909 | disk | = база |
| B miss | 8875 | 3313.6 | 3597 → 3461 | 86.014 | encode | = база |
| B memory | 8875 | 3224.1 | 3429 → 3429 | 70.968 | memory | = база |
| control flags | 7889 | 3218.4 | 3389 → 3053 (total 5120→4096) | 207.217 | memory | = control noflags |
| control noflags | 7877 | 4503.3 | 2876 → 4082 (total 4096→5120) | 218.530 | — | = control flags |

- База 1b и база 2: `framemd5` и звук **совпали**; размер 341204 байта.
- A miss/memory/disk, B miss/hit: `framemd5` и звук **совпали с базой**.
- Control flags/noflags (480×864@24): `framemd5` и звук совпали между собой.
- MARY_PROMPT_CACHE: A — `encode` → `memory` → `disk`; B — `encode` → `memory`.
- A/B hit: `total_s` 70.9–71.0 против 86.0–86.3 у miss; RSS 3.2–3.3 ГБ против
  5.0–5.2 ГБ. `peak_mb` не снизился: пик задаёт DiT, а не кодирование Gemma;
  для чистого пика кодирования — строки A/B из раздела выше (3,7–4,1 ГБ).
- Control с флагами был memory-hit (кэш от B), поэтому это не проверка
  streamed-кодирования на 480; streamed-кодирование проверено в B-таблице.
- Первый baseline-прогон был ошибочно 480×864 (worker ещё держал
  `MARY_RENDER_SIZE=480x864`); он сохранён в `wrong_480_1/` и в таблицу не входит.
- `MARY_METAL` базы 352×640 здесь 8863, а не 7877: фактический пик процесса
  после рестарта; контроль 480×864 дал 7877.

## Флаги по умолчанию (решение Vlad)

`mary.sh` для ComfyUI теперь выставляет без ручных переменных:

```bash
export LTX2_COMPUTE_DTYPE="${LTX2_COMPUTE_DTYPE-bfloat16}"
export MARY_PROMPT_CACHE="${MARY_PROMPT_CACHE-1}"
export MARY_GEMMA_STREAM="${MARY_GEMMA_STREAM-1}"
export MARY_VAE_TEMPORAL_TILE_FRAMES="${MARY_VAE_TEMPORAL_TILE_FRAMES-16}"
```

Явное `MARY_PROMPT_CACHE=0` / `MARY_GEMMA_STREAM=0` отключает соответствующую
оптимизацию; `MARY_VAE_TEMPORAL_TILE_FRAMES` больше не нужно задавать вручную.
Ссылка на этот отчёт — в комментарии `mary.sh`; `./mary.sh doctor` печатает
все четыре значения. `docs/RUNNING.md` дополнен абзацем про флаги, каталог
`runtime/cache/prompt_embeds/` и очистку (`/mary/release` — только LRU в
памяти; диск — удалить файлы при остановленном ComfyUI).

### Контрольный рендер после `./mary.sh start comfyui`

ComfyUI перезапущен через `./mary.sh` без ручных переменных (флаги 1/1,
VAE tile 16). Один рендер того же шота 352×640 @ 12 fps:

| режим | peak_mb | RSS ComfyUI | swap used до → после | total_s | кэш | framemd5/звук |
|---|---:|---:|---|---:|---|---|
| default flags | 8875 | 2888.8 | 3546 → 3514 (total 5120) | 70.900 | disk | = база |

- В логе: `MARY_PROMPT_CACHE {"hit": true, "source": "disk"}`.
- `framemd5` и звук совпали с `baseline_1b`/`baseline_2`.
- `make verify` — **EXIT 0**.
- ComfyUI оставлен с дефолтными флагами; worker — 352×640; шот — 41/12.
