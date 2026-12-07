# flux/ — окружение mflux для кадра по референсам

Изолированное окружение FLUX.2 klein (mflux) для job `ref_keyframe` (DECISIONS §4.35).
Воркер LTX вызывает `mflux-generate-flux2-edit` подпроцессом, поэтому зависимости
mflux не смешиваются ни с backend, ни с ComfyUI.

Установка (venv в `runtime/flux/.venv`, каталог `runtime/` в git не попадает):

```bash
UV_PROJECT_ENVIRONMENT="$PWD/runtime/flux/.venv" uv sync --project flux --frozen
```

Веса скачиваются при первом кадре в кэш Hugging Face (~4,3 ГБ,
`Runpod/FLUX.2-klein-4B-mflux-4bit`). Другой бинарь или модель: `--flux-bin` /
`MARY_MFLUX_BIN`, `--flux-model` / `MARY_FLUX_MODEL`; выключить — `--no-flux`.
