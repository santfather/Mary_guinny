# Сторонние идеи, код и лицензии

Лицензии самих моделей — в [LICENSES_MODELS.md](LICENSES_MODELS.md).

## animation-principles (MIT)

- **Источник:** <https://github.com/dylantarre/animation-principles>
- **Лицензия:** MIT (см. `LICENSE` репозитория).
- **Что взято:** только понятия и объяснения восьми принципов движения
  (Anticipation, Squash & Stretch, Follow Through / Overlapping, Slow In / Slow
  Out, Arc, Secondary Action, Timing, Exaggeration) из
  `skills/11-by-principle-focus/*/SKILL.md`.
- **Что не взято:** исходный код/тексты skill не копировались; в
  `backend/app/animation_principles.py` — собственный небольшой словарь
  наблюдаемых английских фраз и детерминированное применение к промпту.
- **Дата:** 2026-12-11.

## director-skills (MIT)

- **Источник:** <https://github.com/kangarooking/director-skills>
- **Лицензия:** MIT, Copyright (c) 2026 kangarooking.
- **Что взято:** идеи структуры «subtext → наблюдаемые сигналы → before/during/after»
  из `emotion-performance-director/SKILL.md` и принцип «сначала перечислить
  роли ассетов, ничего не создавать» из `cinematic-asset-prompts/SKILL.md`.
- **Что не взято:** тексты skill на китайском не копировались; в
  `backend/app/performance_direction.py` и `asset_requirements.py` —
  собственные детерминированные правила и английские формулировки.
- **Дата:** 2026-12-11.

## ReShot / Video Depth Anything (Apache-2.0)

- **Источник:** <https://github.com/maosika-ai/reshot> (Apache-2.0).
- **Модель:** Video Depth Anything **Small** (Apache-2.0, 28M); Base/Large —
  CC-BY-NC-4.0, **не скачивались и не запускались**. Дефолт в `reshot/config.py`
  и CLI — `model="small"`; код проверен.
- **Что взято:** пакет установлен в отдельный
  `runtime/spikes/reshot/.venv`; исходный код не копировался в приложение.
- **Спайк-скрипты:** `scripts/spikes/reshot_depth.sh`.
- **Дата:** 2026-12-11.

## LTX-2.3 IC-LoRA Union Control (LTX-2 Community License)

- **Источник:** <https://huggingface.co/Lightricks/LTX-2.3-22b-IC-LoRA-Union-Control>
- **Лицензия:** `ltx-2-community-license` (не Apache/MIT), файл
  `ltx-2.3-22b-ic-lora-union-control-ref0.5.safetensors` ≈654 МБ.
- **Доступ:** HF API `gated: false`, скачивание без логина прошло.
- **Что взято:** только веса IC-LoRA. С 2026-12-22 используются в приложении для рендера
  по черновику (DECISIONS §4.37); в репозиторий не входят.
- **Дата:** 2026-12-11.

## Blender (GPL-3.0-or-later)

- **Источник:** <https://www.blender.org/>, установка `brew install --cask blender`.
- **Что взято:** внешняя программа, запускается отдельным процессом; в репозиторий не входит.
  Скрипт `pipeline/blender/blockout_scene.py` написан здесь и исполняется внутри Blender.
- **Дата:** 2026-12-22.

## Наборы движений и моделей

Файлы лежат в `runtime/assets_ext/` и в репозиторий не входят. Полный список со ссылками —
`backend/app/motion_catalog.json`.

| Набор | Лицензия | Что берём |
|---|---|---|
| [Quaternius Universal Animation Library](https://quaternius.com/packs/universalanimationlibrary.html) | CC0 1.0 | люди, 19 движений |
| [Quaternius, животные](https://opengameart.org/content/animated-animales-low-poly) | CC0 1.0 | кошка, собака, волк, орёл |
| [Голубь mujtaba-io](https://opengameart.org/content/low-poly-3d-pigeon-model-rigged-animated-untextured) | CC0 1.0 | полёт |

Записаны в каталог, но не скачаны: Quaternius UAL 2 и фермерские животные (CC0), CMU для Blender
(бесплатно, сами движения перепродавать нельзя), 100STYLE и Budges355 (CC BY 4.0, нужна атрибуция).
Не берём Truebones Zoo (платный) и MANN (некоммерческая лицензия).

- **Дата:** 2026-12-26.
