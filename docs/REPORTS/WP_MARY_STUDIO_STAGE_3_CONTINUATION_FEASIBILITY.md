# STAGE 3.5 — VIDEO CONTINUATION FEASIBILITY (CPU-ONLY)

> **Дата:** 2026-11-09. **Режим:** только чтение кода/лицензий, CPU; ComfyUI/MLX/GPU
> не запускались. **Решение архитектуры не принято** — нужен выбор человека.
> **Источники:** `docs/REPORTS/WP_VIDEO_CONTINUATION_01_REPORT.md`,
> `WP_VIDEO_CONTINUATION_02B_REPORT.md`, аудит `WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md`,
> локальный код `ltx_pipelines_mlx/extend_distilled.py`, custom node `comfyui-ltx2-mlx`.

## 1. Проверенные факты (code-only)

| Факт | Доказательство |
|---|---|
| Нода `LTX2MLXGenerate` имеет один `image`, без `images[]`, end-frame, negative, video-входа | `nodes/generate.py`; отчёт 01 §3.4 |
| Адаптер `ltx_adapter` требует ровно один `LoadImage` и отклоняет мультикадр | `pipeline/comfyui/ltx_adapter.py` |
| Библиотека 0.18.0 содержит `ExtendDistilledPipeline.extend_from_video` | `extend_distilled.py:180+` |
| Extend переносит последние **25 пиксельных кадров** (4 латентных) + аудио-токены | `EXTEND_CARRY_PIXEL_FRAMES=25`, `carry_audio_tokens` |
| Extend работает на той же q4-модели `dgrauet/ltx-2.3-mlx-q4`; новых весов не требует | модель в HF-кэше; отчёт 01 §4 |
| Extend ограничен: только «в конец», источник ≥25 кадров и размеры кратны 64, без CFG/negative | `extend_distilled.py`; отчёт 01 §4 |
| Extend/Retake **не обёрнуты в ноду**; README аддона: «Early / alpha … not yet wrapped as nodes» | `comfyui-ltx2-mlx/README.md` §Status |
| Мультикадровый `images=[ImageConditioningInput(...)]` поддержан пайплайном, но не нодой | отчёт 01 §3.5 |
| Custom node — MIT; веса — `ltx-2-community-license-agreement` («other»), производная q4 | `comfyui-ltx2-mlx/LICENSE`; HF model card |
| Identity/style-адаптеров (IP-Adapter/CLIP/DINO/ControlNet) для LTX нет | отчёт 01 §3.5, аудит §11.2 |

## 2. Сравнение вариантов

| Критерий | A. True Extend (`extend_from_video`, carry 25) | B. Multi-image / end-frame (`images[]`) |
|---|---|---|
| Совместимость с текущей нодой | **нет**: нужна новая `LTX2MLXExtend` + workflow + adapter/worker video-вход | **нет**: нода должна пробросить `images[]`/end-frame; adapter сейчас запрещает мультикадр |
| Модель/веса | те же q4 distilled, новых весов нет | те же q4 distilled |
| Аудио | переносит последние audio-токены; клипы с аудио требуют проверки | аудио-токены не являются частью guide; аудио — пост-обработка |
| Длина/окно | окно `1 + 8*(carry+extend_frames-1)`; декод всего клипа; стоимость по окну | стоимость обычного I2V; guide-кадры почти бесплатны по памяти |
| Память 18 GiB | оценка 16,4–16,8 GiB peak, **не измерено**; q4 + аудио | ниже/сопоставимо; **не измерено** |
| Время | оценка 800–1200 с, **не измерено** | ~обычный I2V |
| Бесшовность | латентный carry, не «тот же кадр»; camera lock не гарантирован | guide слабее; camera lock не гарантирован |
| Provenance | новый attempt/artifact; source immutable; параметры carry | новый attempt/artifact; source frames immutable |
| Rollback | убрать ноду/ветку worker; старые attempts не трогаются | убрать multi-image поля; старые attempts не трогаются |
| Лицензии | MIT node + LTX community license (weights); юридическая оценка не проводилась | то же |
| Сложность | M–L (node + workflow + adapter + worker + UI) | M (node + adapter + UI; frames уже извлекаются) |
| Риск | высокий: alpha API, memory/time, audio sync | средний: качество/identity не гарантированы |

## 3. Drift/seam metrics

Добавлен воспроизводимый CPU-модуль `backend/app/continuation_metrics.py`
(`ALGORITHM_VERSION="seam_mask_v1"`):
- истинный seam: **source last frame** ↔ **continuation frame 0**;
- `area_ratio`, `centroid`, `center_offset`, `bbox`, `border_ratio`, `mean_diff`,
  `max_diff`;
- `confidence` + `limitations`: `no_detected_change`, `global_change`,
  `foreground_touches_border`, `size_mismatch_resized`;
- `evaluate_seam()` — конфигурируемые пороги (area/centroid/border/center offset/
  confidence) и обязательный `visual_acceptance_required=true`;
- версия алгоритма сохраняется вместе с метриками; автоматический approve
  **не выполняется**.

Ограничение: это не семантическая сегментация. При обрезанном объекте,
глобальном сдвиге или смене освещения `confidence=low`; метрика — повод для
human review, а не доказательство качества.

## 4. Memory/time budget (18 GiB)

- Production safe: 576×1024, 193 frames, q4 — peak 16,4–16,8 GiB, 767–1063 с/шот.
- Extend: окно больше источника; ожидаемо **800–1200 с** и peak около текущего
  потолка; **NOT VERIFIED** без одного разрешённого preview.
- 1080×1920 extend на 18 GiB не рекомендуется: два stage + carry + аудио
  выходят за безопасный запас; нужен `low_ram`/меньшее окно или внешний GPU.
- Никаких автоматических retries/full renders; только один preview после
  отдельного GO.

## 5. Предлагаемый gate (не решение)

1. Человек выбирает **A** (True Extend) или **B** (multi-image/end-frame) —
   или фиксирует **C** (не продолжать structural continuation).
2. Для выбранного варианта — отдельный code-only WP: нода/workflow/adapter/
   worker/UI, CPU/mock tests, memory budget, license check. Правка
   `runtime/ComfyUI/custom_nodes/**` требует отдельного разрешения.
3. Один GPU preview допускается только после отдельного точного GO с
   shot/keyframe/seed/preset/frames/fps и safe preflight.
4. Полные 193/241-frame continuation — **NO-GO**, пока preview не прошёл
   framing/identity/A-V/human acceptance.

**Рекомендация (совещательная):** A (True Extend) лучше соответствует
«продолжить движение» (carry 25 кадров), но требует новой ноды/ветки worker и
alpha-риска. B дешевле по коду, но даёт лишь мягкий guide и не гарантирует
identity. Окончательный выбор — за человеком.

**STOP — architecture choice required before any continuation implementation.**
