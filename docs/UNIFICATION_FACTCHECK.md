# UNIFICATION_FACTCHECK — сверка §2 UNIFICATION_PLAN с кодом

> Дата: 2026-12-07. Сверка по ветке `feature/wp-ltx-production-08` (HEAD `428bd86`),
> чтение кода, без запуска сервисов. Это шаг 1 WP-S0 из [UNIFICATION_PLAN.md](UNIFICATION_PLAN.md).
> Gate S0 (решения D-S1…D-S4) этим документом **не** закрывается.

## Главное

План написан по поверхностному клону `main` от 2026-10-29. `main` отстаёт от рабочей ветки
на 28 коммитов (Stage 1–3, Quick Generate, LTX-профили). Поэтому часть [ФАКТ] устарела, а
шаги 2–3 WP-S0 (токены и защита API) **уже выполнены** в Stage 1 (DECISIONS §4.25).

## §2.1 Mary Studio

| # | Утверждение плана | Итог | Доказательство |
|---|---|---|---|
| 1 | FastAPI, SQLAlchemy, Alembic, PostgreSQL | ✅ подтверждено | `backend/pyproject.toml`, `backend/alembic/versions/0001…0012` |
| 2 | `jobs.kind` — текст без CHECK; `ck_jobs_single_target`: либо `scene_id`, либо `shot_id` | ⚠️ уточнить | CHECK теперь учитывает `kind = 'quick_generate'` (третья цель `quick_generation_id`, миграция 0012), `models.py:256–263` |
| 3 | Индекс `one_active_render_per_shot` только для `render_video` | ✅ | `models.py:267–274` |
| 4 | Worker API: claim, heartbeat, artifacts, complete, fail, resume; токен | ⚠️ уточнить | Есть ещё `POST /jobs/{id}/external` (сохранение `external_id`), `api/worker.py:577` |
| 5 | `_ATTEMPT_KIND`: `tts → postprocess`; `ATTEMPT_KINDS` с CHECK | ✅ | `api/worker.py:57–61`, `models.py:52, 342` |
| 6 | Воркеры `ltx_worker.py`, `fake_worker.py`, `client.py` | ⚠️ дополнить | Также `worker/thermal.py`, `memory.py`, `render_profiles.py`, `render_metrics.py` |
| 7 | Решение D9: только адаптеры; P5 (TTS) и P7 (монтаж) — post-MVP | ✅ | `ARCHITECTURE.md:115, 811–813`. D9 находится в ARCHITECTURE §2.3, не в DECISIONS (там D1–D8) |
| 8 | Python 3.13 | ✅ | `backend/pyproject.toml: requires-python >=3.13`, README:183 |
| 9 | Legacy `voices`/`assembly` только проверяют файлы | ✅ | `pipeline/stages/voices.py`, `assembly.py` (только `exists()`) |
| 10 | `worker_token` по умолчанию `change-me` | ❌ **устарело** | `config.py:53`: `worker_token = ""`; `main.py:71–79` отвергает `change-me` и токены короче 16 символов; пустой токен → 503 |
| 11 | В публичных роутерах нет проверки доступа | ❌ **устарело** | Глобальный `SecurityMiddleware` (`app/auth.py`, `main.py:127`): токен `X-Mary-Token`/cookie, allowed hosts/origins; исключения только `/api/health`, `/api/version`, `/docs` |
| 12 | `.env.example`: `COMFYUI_ROOT` с абсолютным путём пользователя | ✅ всё ещё так | `.env.example`, путь к другому проекту |
| 13 | Нет LICENSE, нет видео в git, «14 PNG в `docs/cats/`» | ⚠️ частично | LICENSE нет, видео нет; но изображений в `docs/cats` + `docs/horse` — 34 (на `main` 24 файла в docs всего) |
| 14 | README в основном про старый CLI | ✅ (исправляется) | Баннер о Mary Studio добавлен 2026-12-07 |
| 15 | Своих custom nodes нет; LoRA в коде нет | ✅ | `runtime/ComfyUI/custom_nodes/comfyui-ltx2-mlx` (сторонняя); `grep -ril lora backend/app worker` — пусто |

## Что план не учитывает (важно для WP-S5…S7)

- **Сборка уже есть.** `backend/app/assembly.py` + `api/exports.py` (WP-M2, DECISIONS §4.8):
  вертикальный MP4 1080×1920, 24 fps, тишина для клипов без звука. WP-S7 (`assemble_worker.py`)
  должен **расширять** этот путь (аудио-дорожки, субтитры, A/V-проверка), а не дублировать его.
- **Аудио шота уже есть.** `backend/app/shot_audio.py`, `api/shot_audio.py` (DECISIONS §4.19),
  голосовой образец `api/voice.py` (§4.13, `reference_assets(role='voice')`), lip sync-адаптер
  без движка (§4.15). WP-S4/S5 стоит строить поверх них.
- **Топология.** План (как и ARCHITECTURE v1.3) рисует Linux-контроллер + Mac-воркер.
  Фактически `mary.sh` поднимает backend (127.0.0.1:8000), UI, PostgreSQL и ComfyUI на одном
  Mac. Тогда VOICE (MPS, 18 ГБ) делит память с LTX на той же машине, и политика §4.3
  (взаимное исключение `tts` и `render_video`, проверка `memory_state`) становится
  **обязательной**, а не опциональной. Нужно учесть существующей memory/thermal admission
  (`worker/memory.py`, `worker/thermal.py`, DECISIONS §4.26).
- **Порт 8000.** Конфликт с VOICE реален: backend жёстко на 8000 (`mary.sh:91, 401`).
  Предложение VOICE на 8100 остаётся в силе.
- **Шаги WP-S0.2–S0.3** закрыты Stage 1; в WP-S0 остаются: `.env.example`, LICENSE,
  `LICENSES_MODELS.md`, поиск секретов. Тест SEC-1 (пустой токен → 503) уже есть в `backend/tests/test_queue.py`.

## §2.2 VOICE_SYNTEZ — не проверено

Репозиторий есть локально (`~/Projects/VOICE_SYNTEZ`; в плане он назван `voice-syntez-local`),
но доступ к папке в этой сессии не выдан. Все пункты §2.2 остаются **[ПРОВЕРИТЬ]**: API
(`docs/api.md`), порт по умолчанию, лицензии весов, наличие LICENSE.

## Рекомендуемые правки плана (до Gate S0)

1. В шапке плана заменить источник на рабочую ветку и HEAD, а не клон `main`.
2. Пункты 10–11 перевести в «выполнено Stage 1»; убрать шаги WP-S0.2–S0.3.
3. WP-S7 переформулировать как расширение `assembly.py`/exports.
4. §4.1 — схему на один Mac (или явно оставить Linux как целевое состояние).
5. Указать фактическое имя репозитория VOICE (`VOICE_SYNTEZ`) и сверить §2.2.
