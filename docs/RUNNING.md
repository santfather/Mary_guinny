# Запуск Mary Studio

Основная команда — `./mary.sh start` (backend, frontend, ComfyUI); воркер
запускается отдельно, см. `./mary.sh doctor`.

## LTX: кэш промпта и послойная Gemma

`./mary.sh` для ComfyUI по умолчанию выставляет `MARY_PROMPT_CACHE=1`,
`MARY_GEMMA_STREAM=1` и `MARY_VAE_TEMPORAL_TILE_FRAMES=16` (см.
`docs/REPORTS/WP_LTX_PROMPT_CACHE_01.md`). Явно `MARY_PROMPT_CACHE=0` или
`MARY_GEMMA_STREAM=0` отключает соответствующую оптимизацию; без флагов
поведение прежнее. Кэш эмбеддингов лежит в `runtime/cache/prompt_embeds/`
(файлы `<sha256>.safetensors`, метаданные внутри); `/mary/release` очищает
только память LRU, диск остаётся. Полная очистка диска — остановить ComfyUI и
удалить `runtime/cache/prompt_embeds/*` (или перенести каталог, не удаляя
исходные данные без необходимости).
