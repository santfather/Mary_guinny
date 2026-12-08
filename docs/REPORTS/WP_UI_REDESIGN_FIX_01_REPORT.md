# WP-UI-REDESIGN-FIX-01 — отчёт (стоп-точка после F2)

**Ветка:** `wp-ui-redesign-fix-01`  
**База:** `wp-ui-redesign-r2-r8`  
**Дата:** 2026-12-08  
**Статус:** **F1 и F2 завершены. F3–F7 не начаты** — по заданию после F2 нужен «ок».

---

## F1. Preview (73 кадра) — выполнено

- В `.shot-actionbar` рядом с «Запустить рендер» добавлена вторичная кнопка
  **«Preview (73 кадра)»**.
- `title="73 кадра при том же разрешении, seed и workflow"`.
- `onClick`: `setTab("render"); queueRender(true)`.
- `disabled` совпадает с основной кнопкой.
- Во время постановки обе кнопки сохраняют текст и показывают спиннер; accessible name
  не меняется.
- `grep -n "queueRender(true)" ui/src/pages/ShotDetailPage.tsx` → 1 совпадение.

**Проверка:** Playwright-клик по Preview перехватил POST
`/api/shots/{id}/render` с телом `{preview: true}`; созданный job отменён через
существующий API, чтобы не оставлять очередь грязной.

Скриншоты F1 — те же before/after, что F2:
`fix01/f2-before-1440.png` (без Preview) → `fix01/f2-after-1440.png` (с Preview).

---

## F2. Рабочее место шота — выполнено

| Пункт | Статус | Проверка |
|---|---|---|
| 3-колоночная сетка ≥1280 (112 / 1fr / 420) | сделано | 1440×900 screenshot; rail, stage, inspector |
| 1024–1279: rail скрыт, ←/→ в шапке | сделано | 1024×900 screenshot, `.shot-rail` hidden, `.shot-head__nav` visible |
| <1024: один столбец | сделано | 390×844 screenshot |
| Сцена ≥480px, action bar снизу | сделано | bounding box stage 496px; action bar y=802 при 900 |
| «Стартовый кадр» во вкладке «Кадр» | сделано | `data-shot-tab="frame"`; Render содержит seed/a2v/JobProgress |
| Выбор дубля кнопкой, stage обновляется | сделано | Playwright: клик по вкладке меняет caption на «выбранный дубль» |
| Keyframe как img, не video | сделано | `ShotStage` ветвится по `kind` |
| Скачивание отдельной иконкой | сделано | `shot-take__download`, `download` |
| Shift+клик 2 дубля + «Дубль / Сравнить» | сделано | `ComparePlayer`, screenshot compare |
| Вкладка в URL `?tab=` | сделано | unit: `#/shots/abc?tab=lab`; direct `?tab=takes` |
| Hotkeys 1–6, J/K, Space, A, X | сделано | manual: «5» открывает Дубли, K → Шот 2, Space play; в textarea «a» остаётся текстом |
| Human status + все дубли + скролл | сделано | ✓ / ✗ / ⏳; `slice(-8)` удалён |
| Lab lazy mount | сделано | до открытия Lab — 0 запросов mouth/continuation/scene-plan; после — 6 |

### Раскладка

- Desktop: вертикальный `ShotRail` 112px → центр (stage + takes) → инспектор 420px.
- Инспектор: sticky tabs, скроллируемое тело, action bar закреплён снизу.
- 1024–1279: rail скрыт, переключение ←/→ в шапке.
- <1024: rail скрыт, stage + inspector в столбец.

### Сравнение

`ComparePlayer` выводит выбранные дубли бок о бок; play/pause общий, звук выключен.
F4 расширит до 4 дублей и добавит точную синхронизацию/скраббер — сейчас это
F2-минимум.

---

## Изменения e2e

Только навигация/уточнение локаторов, без удаления проверок:

1. После `page.reload()` на шоте добавлен клик по вкладке **«Рендер»** — URL теперь
   сохраняет `?tab=prompt`.
2. `getByRole("heading", { name: "Рендер" })` → `exact: true`, потому что появился
   заголовок «Параметры рендера».
3. Readiness-текст ищется внутри `.shot-actionbar`, чтобы не пересекаться со скрытым
   бейджем вкладки «Промпт».
4. Ранее добавленные клики «Промпт»/«Дубли» сохранены.

---

## Проверки

| Проверка | Результат |
|---|---|
| `cd ui && npm test` | **24 passed** |
| `cd ui && npm run build` | **PASS** (59.63 kB CSS / 458.80 kB JS) |
| Playwright Stage 5 | **PASS** |
| Playwright Stage 6F | **PASS** |
| E2E total | **2 passed**, 28.4 s |
| `git diff --stat wp-ui-redesign-r2-r8..HEAD -- backend worker ui/src/api ui/package.json` | **пусто** |
| Hardcoded colors вне tokens | **0** |
| Новые зависимости | **0** |

Unit-тест маршрута: `ui/tests/hashRoute.test.ts` (3 теста).

---

## Скриншоты

`docs/REPORTS/ui-redesign/fix01/`:

- `f2-before-1440.png` — до F2 (R4 single-column)
- `f2-after-1440.png` — 1440×900, Render + stage + action bar
- `f2-takes-1440.png` — вкладка «Дубли»
- `f2-compare-1440.png` — Shift+клик и сравнение
- `f2-1024.png` — 1024×900, rail скрыт, ←/→ в шапке
- `f2-mobile.png` — 390×844
- `f2-lab-1440.png` — лаборатория (lazy-mounted)

Реалистичные данные: **The Nine Lives Band**, 31 шот, стартовые кадры; у шота 1 —
3 попытки (failed video, keyframe, completed video).

---

## Осталось / следующий шаг

F3 (примитивы, модалки, форм-факторы), F4 (4-way compare/sync), F5 (trim drag/validation),
F6 (R7 экраны), F7 (CSS cleanup) **не начаты**. Жду «ок» для продолжения с F3.
