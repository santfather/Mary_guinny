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
