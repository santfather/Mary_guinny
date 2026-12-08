# WP-UI-REDESIGN-FIX-01 — отчёт (стоп-точка после F2)

**Ветка:** `wp-ui-redesign-fix-01`  
**База:** `wp-ui-redesign-r2-r8`  
**Дата:** 2026-12-08  
**Статус:** F1–F3 завершены; F4/F5 в основном, F6 частично, F7 частично.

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

## F3. Примитивы и форм-факторы

### F3.1 Button — сделано

- Все реальные `<button>` на страницах/компонентах переведены на `<Button>`.
- Варианты: `primary` (главное действие), `approve` (утверждение), `danger`, `secondary`, `ghost`.
- Старый `.button`/`.button--ok` больше не создаёт градиент; градиент остался только у
  `ms-button--primary`.
- `grep -rn '<button' ui/src/pages ui/src/components` → 9 оставшихся намеренных
  icon/tab/custom-control кнопок без класса `.button`.
- `grep -rn 'className="button'` → **5**, все — семантические `<a>`:
  2 download-ссылки Quick Generate, 3 ссылки «К шоту/Артефакт» в Attempts. Замена на
  `<button>` сломала бы download/new-tab семантику.
- Модальные кнопки сохранения/отмены переведены на `secondary/ghost`.

### F3.2 StatusPill — сделано

`StatusBadge` стал тонкой обёрткой над `StatusPill`; все 27 текущих call-site используют
её. `prompt_ready` добавлен как «Готов к рендеру».

### F3.3 Modal — сделано

- «Новый проект», «Новый персонаж», «Новая сцена», «Новая локация», «Новый предмет».
- Кнопки `+ …` на страницах; формы больше не висят открытыми.
- `Modal`: Escape, focus-first, Tab-loop focus trap.
- После создания модалка закрывается, показывается toast.
- e2e открывает модалки кликом.

### F3.4 Раскадровка — сделано

- Переименование сцены — по кнопке ✎/«Переименовать», затем инлайн-поле и
  «Переименовать».
- «Добавить шот» — карточка `+ Шот` и поповер с «Кадры»/«FPS»/«Добавить шот».
- Прогон серии: `<select multiple>` удалён (`grep multiple` → 0), выбор через чекбоксы
  на ShotCard + липкая панель «Выбрано N · Запустить прогон».

### F3.5 Toast — сделано

Тосты добавлены для создания проекта/персонажа/сцены/шотов/записи библиотеки,
сохранения параметров шота, новой версии промпта и готового экспорта. Инлайн-notice
оставлен для e2e; e2e-локаторы успехов уточнены `.first()`.

### F3.6 Карточка персонажа — сделано

Герой с портретом 4:5 слева, именем/типом/статусом/описанием/статистикой справа;
вкладки **Референсы · Bible · Голос**. Логика загрузки/утверждения не менялась.

### F3.7 Хлебные крошки — сделано

Для шота: `Раскадровка / Сцена N · title / Шот M`; UUID больше не выводится.
Для персонажа — имя; для остальных маршрутов UUID убран.

## Четыре регрессии из ревью

| Регрессия | Исправление | Проверка |
|---|---|---|
| Space перехватывался глобально | `useHotkeys` пропускает Space, если фокус на `button/a/[role=button]` | фокус на «Кадр» + Space → вкладка нажалась |
| J/K прыгали между сценами | `sceneShotList` = shots только текущей сцены | код + ручное K |
| Ячейки сравнения не 9:16; «Играть все» — второй градиент | `aspect-ratio: 9/16`; secondary-стиль | computed 282×501.3, `9 / 16`; кнопка `button--secondary` |
| `PROMPT_READY` и UUID в крошках | `prompt_ready` label; breadcrumbs по `api.shot` + `api.scenes` | скриншот `f3-shot-breadcrumbs.png` |

## Проверки F3

| Проверка | Результат |
|---|---|
| `cd ui && npm test` | **24 passed** |
| `cd ui && npm run build` | **PASS** (62.48 kB CSS) |
| Playwright Stage 5 | **PASS** |
| Playwright Stage 6F | **PASS** |
| E2E total | **2 passed**, 29.0 s |
| `multiple` в ShotsPage | **0** |
| Новые зависимости | **0** |
| Backend/API/DB | без изменений |

## Скриншоты F3

`docs/REPORTS/ui-redesign/fix01/`:

- `f3-projects-modal.png`
- `f3-characters-modal.png`
- `f3-storyboard.png`
- `f3-shot-breadcrumbs.png`
- `f3-compare.png`
- `f3-character-detail.png`

## Осталось / следующий шаг

F4 (4-way compare/sync), F5 (trim drag/validation), F6 (R7 экраны), F7 (CSS cleanup)
**не начаты**. F3 завершён; жду «ок» перед F4.

---

# F4–F7 — продолжение

## F4. Дубли / сравнение — в основном сделано

- `h1` → **«Дубли»**, подзаголовок обновлён.
- Вид **Сетка** по умолчанию / **Список**; список сохраняет `li.list__item--attempt`
  и «утверждённый дубль».
- Сетка: карточки 9:16, hover играет только одна карточка; статус, ★ утверждённого,
  чипы длительности/рендера/пика памяти; полный `render_parameters` — в `<details>`.
- Сравнение до **4** дублей; `ComparePlayer`:
  - общий play/pause и скраббер;
  - синхронизация по ведущему плееру каждые 250 мс с порогом **> 0.08 с**;
  - шаг кадра кнопками и клавишами `,`/`.`;
  - звук только у одной колонки;
  - `CompareMetrics` расширен до 4 колонок, «Похожесть лица» — `—` + tooltip B1.
- Unit-тест `compareSync.test.ts` (3 теста).
- Замер: после seek первого плеера на 0.5 с оба плеера показали **0.5 / 0.5**.

**Не полностью:** фильтры остались `<select>` внутри панели, не chip-popover.

Скриншоты: `f4-attempts-grid.png`, `f4-compare.png`.

## F5. Сборка — в основном сделано

- `validateTrim()` + `frameDuration()`: `0 ≤ start < end ≤ duration`, минимум 0.1 с
  и один кадр; ошибка блокирует «Собрать MP4».
- Unit-тест `trim.test.ts` (5 тестов).
- Ручки trim на блоках дорожки (pointer events), затемнение обрезанных частей,
  синхронизация с числовыми полями.
- Клик — выбор клипа, двойной клик не реализован; чекбоксы убраны.
- Шкала времени с тиками/подписями, пустое состояние `StateView` + «К дублям».
- DropZone-стиль для аудио; плеер загруженной дорожки пока не добавлен.
- **Не проверено:** живой экспорт 5.0 с → trim 1.0–3.0 → ffprobe 2.0 с; нужен
  поднятый стек и утверждённый клип. В отчёте помечаю **[ПРОВЕРИТЬ]**.

Скриншот: `f5-final.png`.

## F6. Оставшиеся экраны — частично

Сделано:
- **Quick Generate** — двухколоночная раскладка ≥1280 (форма слева, история/результат
  справа), предупреждение admission сверху; e2e-тексты сохранены.
- **Jobs** — секция «Сейчас» с карточками и «Отменить», «История» с фильтром.
- **SeriesRun** — сетка `ShotCard` + прогресс; `RenderAgentPanel` переведён на общий
  `useRenderAgent` (один polling).
- **Render Dock** — `current_job_id` → `api.job`/`api.shot`, показывает
  «Шот N · этап/прогресс» со ссылкой.

Не полностью:
- **Plan** уже имеет timeline/ревизии, но ревизии не вынесены в боковую колонку.
- **Library** остаётся без обложек из утверждённых референсов и общего `LibraryGrid`.
- **Quick** DropZone не оформлен как отдельный drag-компонент.

## F7. CSS cleanup — частично

- Удалены мёртвые правила (по классам, не используемым в TSX): **2617 → 2418 строк**.
- Hardcoded-цвета вне `tokens.css`: **0**.
- Целевые **≤1600 строк** не достигнуты; `styles.css` всё ещё 1235 строк.
- Компонентные стили не разложены по `styles/components/*`; визуальная регрессия
  проверена только e2e, не полноценным pixel-diff.

Это осознанно не выдаётся за выполненный F7.

## Итоговые проверки F4–F7

| Проверка | Результат |
|---|---|
| `npm test` | **32 passed** (24 + 3 compare + 5 trim) |
| `npm run build` | **PASS** |
| Playwright Stage 5 | **PASS** |
| Playwright Stage 6F | **PASS** |
| E2E total | **2 passed**, 28.4 s |
| `renderAgentStatus()` | **1** — только `useRenderAgent` |
| CSS total | **2418** строк |
| Backend/API/DB | без изменений |
