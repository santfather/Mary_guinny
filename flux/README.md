# flux/ — окружение mflux для ключевых кадров

Изолированное окружение FLUX (mflux) для job `ref_keyframe` (DECISIONS §4.35, §4.38).
Воркер вызывает mflux подпроцессом, поэтому зависимости mflux не смешиваются ни с backend,
ни с ComfyUI.

Установка (venv в `runtime/flux/.venv`, каталог `runtime/` в git не попадает):

```bash
UV_PROJECT_ENVIRONMENT="$PWD/runtime/flux/.venv" uv sync --project flux --frozen
```

| Модель | Когда берётся | Шаги | Веса |
|---|---|---:|---|
| FLUX 3 Klein q4 | по умолчанию, если есть `runtime/models/flux3-klein-q4` | 16 | ≈5 ГБ, готовятся вручную через `mflux-save --quantize 4` из `ml-resources/flux-3-image-klein` |
| FLUX.2 klein 4B | если папки FLUX 3 нет | 4 | ≈4,3 ГБ, скачиваются при первом кадре (`Runpod/FLUX.2-klein-4B-mflux-4bit`) |

Другой бинарь или модель: `--flux-bin` / `MARY_MFLUX_BIN`, `--flux-model` / `MARY_FLUX_MODEL`;
выключить кадры FLUX — `--no-flux`.
