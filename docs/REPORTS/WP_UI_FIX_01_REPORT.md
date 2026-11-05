# WP-UI-FIX-01 — Project Navigation & Acceptance Closure

> Ветка: `fix/wp-stabilize-02-test-isolation`.
> Исходный HEAD: `afe738b2a14bd5f0d7c70cb16040f748e0a76d8c` (WP-ACCEPTANCE-01).
> Дата: 2026-11-05. Предыдущий отчёт: `docs/REPORTS/WP_ACCEPTANCE_01_REPORT.md`.

---

## 1. Executive Summary

Дефект **D-01** (из WP-ACCEPTANCE-01) устранён: переключатель проекта виден на всех
проектных страницах, выбор сохраняется в `localStorage` (`mary.projectId`), восстанавливается
после reload, проверяется на существование, а проект сущности из прямой ссылки (шот, серия,
персонаж, локация, предмет) имеет приоритет над сохранённым.

Дополнительно:

- Закрыт **R-02** прошлого отчёта: dev-backend обслуживал устаревший код (uvicorn от
  2026-11-04 20:48), из-за чего `/api/shots/{id}/viseme-set` и `/api/rhubarb/status`
  отвечали 404. Процесс остановлен, backend поднят на актуальном коде; оба маршрута — 200.
- Talking Preview явно помечен как `EXPERIMENTAL / LEGACY` (бейдж + текст), алгоритмы
  mouth animation / viseme / Rhubarb не менялись.
- Регрессия: backend `332 passed` дважды, root `104 passed`, UI build OK, 10 новых
  фронтенд-тестов навигации, `alembic check` — no new operations, `git diff --check` — чисто.
- Production DB и storage не изменились: 25 таблиц, 54 FK и storage-manifest идентичны
  снимку preflight (296 artifacts, 102 файла / 155 642 323 Б / `057393e5…`).

**Вердикт: GO** для `git push` (push/merge не выполнялись) и **GO** для перехода к
video baseline — с учётом рисков §10.

---

## 2. Preflight

| Проверка | Результат |
|---|---|
| Ветка | `fix/wp-stabilize-02-test-isolation` |
| HEAD | `afe738b2a14bd5f0d7c70cb16040f748e0a76d8c` |
| Рабочее дерево до начала работ | чистое (`git status --short` пуст) |
| `git fsck --full` | без ошибок (до и после работ) |
| Содержимое `afe738b` | 1 файл, 415 insertions — `docs/REPORTS/WP_ACCEPTANCE_01_REPORT.md`, посторонних изменений нет |
| Активные jobs | `queued`/`running`/`leased` — 0; jobs: completed 49, failed 3, cancelled 1 |
| Workers | 4 записи, все `status='retired'`, последняя активность 2026-11-04 |
| Последние series_runs | `completed` (в т.ч. `85e04a00…` «NLB-single») |
| Fingerprint DB | 25 таблиц, 54 FK (0 `NOT VALID`), совпадает с `WP_ACCEPTANCE_01_REPORT.md` §3 |
| Storage | 102 файла / 155 642 323 Б / `057393e5…`; 0 missing, 0 sha-mismatch |
| Расхождения с baseline | нет (`changed tables: []`, `storage same: true`) |

Снимки: `/tmp/wp_ui_fix_01_before.json` (preflight), `/tmp/wp_acceptance_01_after.json`
(подтверждённый baseline прошлого WP), `/tmp/wp_ui_fix_01_after.json` (после работ).

---

## 3. Root cause D-01

Две независимые причины в [App.tsx](file:///Users/vladislavkovalenko/Projects/Mary_Guiness/ui/src/App.tsx):

1. **Селектор скрывался по маршруту:**

   ```tsx
   const showProjectPicker = !inCharacters && !inShots && !inSeries;
   ```

   Условие убирало переключатель ровно на `#/characters`, `#/character/{id}`, `#/shots`,
   `#/shot/{id}`, `#/series/{id}` — то есть на самых частых экранах. Пользователь не мог
   сменить проект, находясь в библиотеке персонажей или в шотах.

2. **Выбор проекта жил только в состоянии компонента и не сохранялся:**

   ```tsx
   const [selectedId, setSelectedId] = useState("");
   const active = list.find((project) => project.id === selectedId) ?? preferredProject(list);
   ```

   `selectedId` сбрасывался при каждом монтировании `App` (reload, полная загрузка),
   а `preferredProject` всегда возвращал «Mary Studio». Прямая ссылка на шот/серию/персонажа
   никак не влияла на выбранный проект: страница открывалась, но селектор и проектный
   контекст оставались от «Mary Studio».

Маршрутизация (`useHashRoute.ts`) не переделывалась: правка только в выборе проекта и в
условии рендера селектора.

---

## 4. Изменённые файлы

| Файл | Тип | Что сделано |
|---|---|---|
| [ui/src/projectSelection.ts](file:///Users/vladislavkovalenko/Projects/Mary_Guiness/ui/src/projectSelection.ts) | новый | Чистые функции выбора: `selectProject` (приоритет «проект сущности → сохранённый → по умолчанию»), `preferredProject`, `readStoredProjectId`, `storeProjectId`, `browserStorage`; ключ `mary.projectId`; безопасная работа при недоступном `localStorage` |
| [ui/src/hooks/useProjectSelection.ts](file:///Users/vladislavkovalenko/Projects/Mary_Guiness/ui/src/hooks/useProjectSelection.ts) | новый | Хук-обвязка: чтение сохранённого id один раз при старте, разрешение `project_id` сущности по прямой ссылке (`api.shot`, `api.seriesRun`, перебор `api.characters` по проектам для персонажа, `libraryApi[kind].get` для локаций/предметов), отмена устаревших ответов (`cancelled`), очистка невалидного сохранённого id |
| [ui/src/App.tsx](file:///Users/vladislavkovalenko/Projects/Mary_Guiness/ui/src/App.tsx) | изменён | Убран `showProjectPicker`; селектор рендерится на всех маршрутах при `list.length > 1 && active !== null`; `onChange` → `selectProject`; на detail-маршруте смена проекта уводит на список выбранного проекта (`#/shots`, `#/locations`/`#/props`, `#/characters`); удалена локальная заглушка `preferredProject` |
| [ui/src/components/MouthAnimationPanel.tsx](file:///Users/vladislavkovalenko/Projects/Mary_Guiness/ui/src/components/MouthAnimationPanel.tsx) | изменён | Бейдж `EXPERIMENTAL / LEGACY` и уточняющий текст в шапке панели Talking Preview (§5 задания) |
| [ui/tests/projectSelection.test.ts](file:///Users/vladislavkovalenko/Projects/Mary_Guiness/ui/tests/projectSelection.test.ts) | новый | 10 тестов навигации: reload, прямая ссылка, невалидный сохранённый id, асинхронная загрузка списка, недоступное хранилище |
| [ui/package.json](file:///Users/vladislavkovalenko/Projects/Mary_Guiness/ui/package.json) | изменён | Скрипт `test`: `node --test tests/projectSelection.test.ts` |
| `docs/REPORTS/WP_UI_FIX_01_REPORT.md` | новый | Настоящий отчёт |

Backend, БД, миграции, API-контракты, `artifacts`-структура, `pipeline/`, `worker/` не менялись.

### 4.1 Поведение до / после

| Сценарий | До | После |
|---|---|---|
| `#/characters` | селектор скрыт | селектор виден, список перестраивается под проект |
| `#/shots` | селектор скрыт | селектор виден, 5 шотов GNS ↔ 31 шот NLB |
| `#/series/{id}` | селектор скрыт | селектор виден, показывает проект серии |
| Выбор проекта | только `useState`, терялся при reload | `localStorage['mary.projectId']`, переживает reload и перезапуск вкладки |
| Reload | сброс на «Mary Studio» | восстанавливается последний выбор |
| Прямая ссылка `#/shots/{id}`, `#/series/{id}`, `#/characters/{id}` | проект = «Mary Studio» | проект определяется по сущности и не перезаписывает сохранённый |
| Сохранённый id удалён из БД | не обрабатывалось | id признаётся невалидным, очищается, берётся проект по умолчанию |
| Асинхронная загрузка списка проектов | выбор зависел от порядка элементов | выбор зависит только от сохранённого id; пока список пуст — проект не выбран и не подменяется |

### 4.2 Решения, требующие фиксации

1. **Проект сущности главнее сохранённого.** Прямая ссылка открывает сущность своего проекта;
   `localStorage` при этом не перезаписывается (проверено в браузере: после визита на карточку
   персонажа Mary Studio список `#/characters` по-прежнему показывает сохранённый GNS).
2. **Смена проекта на detail-маршруте уводит на список.** На `#/shots/{id}` проект задаётся
   шотом, поэтому выбор другого проекта в селекторе сохраняется и открывает `#/shots`
   соответствующего проекта (для локаций/предметов — `#/locations`/`#/props`,
   для персонажей — `#/characters`). Это минимальная навигационная реакция без переделки
   маршрутизации.
3. **Пока `project_id` сущности не получен**, заголовок может на один рендер показать
   сохранённый проект; контент detail-страниц грузится по id сущности и не зависит от выбора,
   списковые страницы сущностного запроса не делают.

---

## 5. Актуальность dev-серверов

| Процесс | До | Действие | После |
|---|---|---|---|
| uvicorn | PID 15028 (parent 15027, запуск через `uv run`), старт 2026-11-04 20:48:49, код без маршрутов viseme/Rhubarb — `/api/shots/{id}/viseme-set` и `/api/rhubarb/status` → 404 | остановлен (порт 8000 освобождён) | `backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000`, PID 32847, env `MARY_RHUBARB_SHA256=93fa4a16…` |
| Vite | PID 13707, старт 2026-11-04 19:38:42 | не перезапускался | тот же процесс, :5173, hot-reload подхватил правки `ui/src` |
| PostgreSQL / Ollama / ComfyUI / worker | — | не затрагивались | без изменений |

Проверка принадлежности: устаревший uvicorn работал из того же каталога
`/Users/vladislavkovalenko/Projects/Mary_Guiness/backend` и того же проекта — другая рабочая
сессия не затронута. `runtime/pids` пуст, поэтому `./mary.sh status` показывал
`RUNNING (external)`; процессы запущены не через `mary.sh`.

Контрольные запросы после перезапуска:

```
GET /health                                      → 200
GET /api/shots/6532e96d…/viseme-set             → 200
GET /api/rhubarb/status                          → 200 {"installed":true,"verified":true,
                                                        "version":"1.14.0","reasons":[]}
GET http://127.0.0.1:5173/                       → 200
```

Jobs не создавались, render не запускался, `render_attempts` и `jobs` не изменились.

---

## 6. Browser acceptance

Браузер: живой UI `http://127.0.0.1:5173` на актуальном backend (:8000). Данные сверялись
не только по заголовку, но и по содержимому, загруженному API (счётчики, названия сцен,
сетевые запросы с `project_id` в пути).

| № | Сценарий | Итог | Чем подтверждено |
|---|---|---|---|
| 1 | Mary Studio → NLB → GNS в селекторе (`#/characters`) | **PASS** | `value`/`checked` селектора + содержимое: Mary Studio → Guinness, Marija; NLB и GNS → «Персонажей нет» |
| 2 | `#/characters` | **PASS** | селектор виден; список = 2 персонажа Mary Studio, пусто у NLB/GNS |
| 3 | `#/shots` | **PASS** | GNS: 5 шотов, сцена «Ночная смена»; NLB: 31 шот, сцена «Ночной тыгыдык» |
| 4 | `#/attempts` | **PASS** | GNS «1–5 из 5», NLB «1–20 из 83»; `GET /api/projects/<id>/attempts` с id проекта; фильтр шотов 1–5 vs 1–31 |
| 5 | `#/exports` | **PASS** | GNS — «Пока ничего не собрано», «0 из 0»; NLB — 1 экспорт `1080×1920 · 3 клип(ов) · 24.13 с · 12.2 МБ`, sha256 `a353ffa1…` |
| 6 | `#/series/85e04a00…` (NLB-single) | **PASS** | h1 «NLB-single», «24 из 24», «ошибок: 0», 24 элемента; селектор NLB |
| 7 | Reload на `#/characters`, `#/shots`, `#/attempts`, `#/exports`, `#/plan`, `#/locations`, `#/series/{id}`, `#/characters/{id}` | **PASS** | после `Cmd+R` / `location.reload()` выбор сохраняется, списки грузятся тем же проектом; `navigation.type === "reload"` |
| 8 | Прямая ссылка на шот GNS-05 | **PASS** | `#/shots/6532e96d…` → «Шот 5», `project_id=f5846f96…` (Guinness: Night Shift), 8 референсов, 5 попыток, селектор GNS |
| 9 | Прямая ссылка на существующий series run NLB | **PASS** | при сохранённом GNS открытие `#/series/85e04a00…` показывает NLB и после reload; `localStorage` остаётся GNS |
| 9a | Прямая ссылка на шот NLB и на персонажа Mary Studio | **PASS** | шот NLB при сохранённом GNS → селектор NLB; персонаж `90e3ff8d…` при сохранённом GNS → селектор Mary Studio, карточка Guinness, reload устойчив |
| 10 | Несуществующий project ID в `localStorage` | **PARTIAL** | браузер: **NOT VERIFIED** — инструментарий не позволяет записать `localStorage` без исполнения JS в странице; логика: **PASS** на уровне тестов (`selectProject` → `storedIdValid=false`, очистка ключа, проект по умолчанию) |
| — | Talking Preview `EXPERIMENTAL / LEGACY` | **PASS** | в шапке панели видимый бейдж `badge badge--warn` «EXPERIMENTAL / LEGACY» рядом с бейджем движка `mouth_animation_mvp` |

Категории не смешивались: единственный `PARTIAL` — №10, остальное `PASS`. `FAIL` нет.

Замечание по маршрутам: каноническая ссылка на шот — `#/shots/{id}`; `#/shot/{id}` (без `s`)
парсер не распознаёт и молча показывает `#/characters` — поведение существовало до WP, в
рамках запрета на глобальную переделку маршрутизации не менялось (см. §10, R-02).

---

## 7. Экспериментальные функции

В `MouthAnimationPanel` шапка получила бейдж `EXPERIMENTAL / LEGACY`, а подзаголовок теперь
прямо говорит, что это локальный прототип, не production lip sync и не движок
`app/lipsync.py` (там `SELECTED_ENGINE = None`). Текст и разметка — единственные изменения;
алгоритмы `mouth_animation_mvp`, `viseme_frame_blend_v1`, калибровки и Rhubarb не тронуты,
`VITE_FEATURE_LIPSYNC` по-прежнему не задан.

---

## 8. Регрессия

| Проверка | Команда | Результат |
|---|---|---|
| Backend pytest (1) | `cd backend && uv run pytest -q` | `332 passed, 2 warnings in 17.55s` |
| Backend pytest (2) | `cd backend && uv run pytest -q` | `332 passed, 2 warnings in 17.43s` |
| Root pytest | `.venv/bin/python -m pytest tests -q` | `104 passed in 0.24s` |
| UI build | `cd ui && npm run build` | `tsc --noEmit` без ошибок; `✓ 61 modules transformed`, `dist/assets/index-ofT1iEjW.js 369.02 kB` |
| UI navigation tests | `cd ui && npm test` | `tests 10 / pass 10 / fail 0` |
| Alembic | `cd backend && uv run alembic check` | `No new upgrade operations detected.` |
| Diff hygiene | `git diff --check` | exit 0, предупреждений нет |

Фронтенд-тесты навигации (10): проект по умолчанию; восстановление из `localStorage` после
reload; прямая ссылка на шот и на серию; неизвестный проект сущности; невалидный сохранённый
id (fallback + очистка ключа); пустой список проектов; независимость от порядка элементов;
сохранение выбора при смене маршрута; недоступное хранилище.

Запуск: `node --test` (Node v26.8.1, type stripping для `.ts`). Тест лежит вне `ui/src`,
поэтому `tsc --noEmit` его не проверяет; `@types/node` в проект не добавлялся (новых
зависимостей нет), в файле стоит `// @ts-nocheck` с пояснением.

---

## 9. Сохранность production DB и storage

Снимок `/tmp/wp_ui_fix_01_after.json` против preflight `/tmp/wp_ui_fix_01_before.json`:

- `tables` — идентичны (25 таблиц, включая `artifacts` 296 / md5 `249b0ab0…`,
  `reference_assets` 50, `shots` 44, `render_attempts` 102, `jobs` 53, `events` 9464);
- `foreign_keys` — идентичны, 54 FK, 0 `NOT VALID`;
- `artifact_count` 296 → 296, `reference_count` 50 → 50;
- storage — идентичен: 102 файла / 155 642 323 Б / `057393e5…`, 0 missing, 0 sha-mismatch;
- work copies на месте, `artifact_source_invariants` без изменений.

Итог: **production DB и storage не изменялись**. Записи создавались только тестовой БД
pytest; `render_attempts`, `jobs`, `events` не пополнились (jobs 53 до и после).

---

## 10. Оставшиеся риски

- **R-01 (низкий).** Сценарий «несуществующий project ID в `localStorage`» проверен только
  тестами, не браузером: инструментарий приёмки не позволяет писать в `localStorage`.
  Проверка владельцем: открыть DevTools → Application → Local Storage →
  `mary.projectId` = `deleted-project` → reload `#/characters`; ожидается список персонажей
  «Mary Studio» и удалённый ключ в `localStorage`.
- **R-02 (низкий, вне объёма).** `#/shot/{id}` (без `s`) не распознаётся `parseRoute` и
  молча уводит на `#/characters`; каноническая ссылка — `#/shots/{id}`. Исправление требует
  изменения парсера маршрутов — отдельный WP.
- **R-03 (низкий, вёрстка).** При ширине окна ≈ 789 px шапка не переносится
  (`scrollWidth=1078`), селектор проекта уходит за правый край; на 717 px перенос срабатывает
  и селектор виден. Дефект вёрстки существовал до WP (D-01 не влияет), в этом WP не правился.
- **R-04 (принятое решение).** На detail-маршруте смена проекта уводит на список проекта;
  это осознанный компромисс вместо переделки маршрутизации (§4.2 п.2).
- **R-05 (косметика).** Пока `project_id` сущности грузится, заголовок может на один рендер
  показать сохранённый проект; данные страницы при этом корректны.
- **R-06 (инфраструктура тестов).** UI-тесты запускаются `node --test`, без DOM-раннера и
  без CI; для компонентных тестов потребуется отдельное решение (jsdom/pytest-playwright).

---

## 11. GO / NO-GO

- **Git push:** **GO**. Изменения ограничены UI, тестами и отчётом; backend/БД/API не
  менялись; рабочее дерево содержит только перечисленные файлы.
- **Video baseline:** **GO с учётом R-02/R-03**. D-01 больше не блокирует работу с сериями и
  шотами; перед прогоном рекомендуется убедиться, что backend запущен на актуальном коде
  (`GET /api/rhubarb/status` → 200, иначе снова устаревший процесс).
- **Merge:** не выполнялся (запрещено условиями WP).

---

## 12. Границы работ

Не выполнялось: `push`/`merge`; изменение production DB и storage; удаление 197 `project_audio`;
изменение paused/completed series run; очистка карантина; запуск ComfyUI, LTX или worker;
видеорендер; миграции; изменение API-контрактов и структуры artifacts; правка
`docs/ARCHITECTURE.md` и `docs/DECISIONS.md`.

Коммит создаётся отдельный, только с: `ui/src/App.tsx`,
`ui/src/components/MouthAnimationPanel.tsx`, `ui/src/projectSelection.ts`,
`ui/src/hooks/useProjectSelection.ts`, `ui/tests/projectSelection.test.ts`,
`ui/package.json`, `docs/REPORTS/WP_UI_FIX_01_REPORT.md`.
