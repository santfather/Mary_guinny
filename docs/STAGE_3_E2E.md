# STAGE 3 — E2E AND VERIFICATION NOTES (CPU-ONLY)

## API E2E (executed)

`backend/tests/test_stage3_e2e.py::test_full_path_create_prompt_mock_render_approve_export`

Путь без CLI и без GPU:
1. `POST /api/shots/{id}/prompts` — новая версия промпта;
2. approved composition + `keyframe` + `promote-keyframe`;
3. `POST /api/shots/{id}/render` — pending job;
4. `/api/worker/claim` → upload реального MP4 → `/complete` (mock worker, без ComfyUI);
5. `POST /api/shots/{id}/attempts/{aid}/approve`;
6. `POST /api/projects/{id}/exports` с `fps_policy=30` и `source`.

Проверки: job `completed`, approve указывает на attempt, export 30 fps и source,
sha256/bytes исходного artifact не изменились. Тест использует изолированную
тестовую БД/storage и ffmpeg fixtures.

```bash
cd backend && .venv/bin/python -m pytest tests/test_stage3_e2e.py -q
```

## Browser E2E — NOT VERIFIED

Playwright в окружении не установлен, Chromium/WebKit нет. Новые зависимости не
добавлялись без отдельного разрешения. Поэтому UI-путь проверен сборкой,
typecheck и pure-тестами, но **не** браузерным E2E.

Если человек разрешит зависимость и браузер, точный план:

```bash
cd ui
npm install -D @playwright/test
npx playwright install chromium
```

Тест должен запускаться только против **изолированного** backend/test DB/test
storage с mock worker (не production, не ComfyUI), например:
`create project → scene → shot → prompt → keyframe → mock render → approve → export`.
Конфиг обязан задавать `MARY_DATABASE_URL` тестовой БД, отдельный
`MARY_STORAGE_ROOT` и `MARY_DISABLE_NOTIFY=1`.

## UI routes (build-verified)

- `#/projects` — создание/переименование проектов;
- `#/characters` — создание персонажа;
- `#/characters/{id}` — редактирование карточки;
- `#/shots` — сцена, кадры/FPS, шот;
- `#/shots/{id}` — параметры шота, prompt v1/v2, render-ready, review;
- `#/jobs` — очередь/история, lease, error_code, ссылка на шот;
- `#/exports` — FPS 24/30/source, аудио проекта, сборка.

## Gaps

- No browser E2E; no ESLint/ruff/coverage tool installed (avoided new dependencies).
- `Makefile` `verify` runs compile + backend/root/UI tests + UI typecheck.
- No CI provider configured.
