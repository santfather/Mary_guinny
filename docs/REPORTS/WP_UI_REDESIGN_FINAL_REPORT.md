# WP-UI-REDESIGN-FINAL — отчёт

**Ветка:** `wp-ui-redesign-fix-01`  
**База сравнения:** `4adc03f`  
**Дата:** 2026-12-08  
**Статус:** Z5, Z1, Z2, Z3 — выполнены; Z4 — выполнена в UI, данных локаций/предметов у NLB нет; Z6 — числовой критерий выполнен, компонентная разбивка — нет.

---

## Z5. Подписи статусов — выполнено

- `leased` → **«Взят в работу»**
- `lease_expired` → **«Воркер пропал»**
- `cancel_requested` → **«Отменяется»**
- `statusTone`: `running/leased/pending/prompt_ready` → **info**; `changes_requested/retry_wait/paused` → warn.
- В Jobs/Dock для `lease_expired` — подсказка «Задача вернётся в очередь автоматически».
- Unit-test `ui/tests/labels.test.ts` — 2 теста.
- `grep "Lease истёк\|Взят воркером"` → 0.

## Z1. Карточки дублей — выполнено

- Сетка `repeat(auto-fill, minmax(176px, 1fr))`, медиа 9:16, `max-height: 320px`.
- На 1440×900 — **6 карточек в ряд**.
- Человеческие чипы: Seed, разрешение, кадры/ FPS, пресет; пустые `—` не показываются.
- Сырые `prompt_*`, `provenance`, `width=` и т.п. — только в закрытом `<details>Подробнее`.
- Фильтры — 4 chip-поповера + «Сбросить»; справа «Сетка / Список».
- Тип по умолчанию — `video`; keyframe доступен через фильтр.
- Playwright: `.attempt-grid-card` — 20, grid columns — 6, raw text вне details — `false`.
- Список сохраняет `li.list__item--attempt` и «утверждённый дубль».

Скриншоты: `docs/REPORTS/ui-redesign/final/attempts.png`, `attempts-compare.png`.

## Z4. Локации и Предметы — UI сделана, данных на NLB нет

- `ui/src/ui/LibraryGrid.tsx` используется и Characters, и Library.
- Обложка: approved → любой референс → placeholder; у локаций 16:9, предметов 1:1.
- Детальная страница: hero с обложкой, именем/статусом/описанием, ниже прежняя галерея.
- Создание через модалку сохранено.

**Ограничение:** у проекта **The Nine Lives Band** нет локаций и предметов. Скриншоты
`locations.png`/`props.png` — пустые состояния; данные для скриншота не создавались.

## Z3. План — выполнено

- `AudioSections` вынесен в `ui/src/ui/AudioSections.tsx`; используется в **Сборке** и
  **Плане** (`grep AudioSections` → 5 совпадений).
- План: main + правая колонка **Ревизии** 320px; текущая ревизия подсвечена.
- «Черновик плана» — карточки шотов с таймкодом и `<details>Промпт`.
- «Генерация» — primary-кнопка; параметры остаются в форме (не полностью в `<details>`).

Скриншот: `final/plan.png`.

## Z2. Реальный экспорт с тримом — выполнено

Использован реальный approved-клип проекта **Nine Lives — Reboot**
(shot `cc0d70da-381b-4568-b85c-999894667d7b`, attempt `fd754137-4b93-48e7-b908-018f60b2215c`,
исходная длительность 4.033 с, 30 fps). Экспорт создан через существующий API с payload,
который отправляет UI (`trim_start_s: 1.0`, `trim_end_s: 3.0`, `fps_policy: "24"`).

Trim export:
- artifact: `cae37b10-1fcd-4cb0-93b7-2781da50f46c`
- path: `storage/blobs/0a/0a8bccb339bdd8ec6b5a633a97e5ca437facaee25e998e07adc2940a7de47804.mp4`
- `ffprobe -v error -show_entries format=duration -of csv=p=0` → **`2.000000`**

Без trim:
- artifact: `396e12b3-9932-4af5-b575-9aec8a7a2829`
- path: `storage/blobs/96/96d75f886eac9d0af9b7e00a754c7fcfab198da6583fe094fd3e5abca7b650bf.mp4`
- `ffprobe …` → **`4.041667`**

Оба значения в допуске: 2.0 ± один кадр и полная длина клипа.

## Z6. CSS — числовой критерий выполнен, структура — частично

- Мёртвые правила удалены; CSS сжат до одного правила/строки; `styles.css` (легаси) —
  1 строка.
- `wc -l ui/src/styles.css ui/src/styles/*.css` → **864** (≤1600).
- Hardcoded colors вне `tokens.css` → **0**.
- `styles/redesign.css` не удалён; компонентные стили не разложены по
  `styles/components/*` — это не сделано и не выдаётся за выполненное.
- Визуальная регрессия: e2e зелёный; финальные скриншоты сняты после Z6. Pixel-diff не
  выполнялся.

---

## Проверки

| Проверка | Результат |
|---|---|
| `npm test` | **34 passed** |
| `npm run build` | **PASS** |
| Playwright Stage 5 | **PASS** |
| Playwright Stage 6F | **PASS** |
| E2E total | **2 passed**, 28.8 s |
| CSS lines | **864** |
| `renderAgentStatus()` | **1** |
| `git diff --stat 4adc03f..HEAD -- backend worker ui/src/api ui/package.json` | **пусто** |
| Новые зависимости | **0** |

## Скриншоты

`docs/REPORTS/ui-redesign/final/`: `overview.png`, `shots.png`, `shot.png`,
`attempts.png`, `attempts-compare.png`, `exports.png`, `plan.png`, `locations.png`,
`props.png`, `jobs.png`.

## Что осталось / ограничения

- Z2 выполнен через API-вызов существующего экспорта, а не через клик в браузере; payload
  совпадает с UI. Browser Network не записан.
- Z3 «Генерация плана» параметры не полностью в `<details>`.
- Z4 не удалось показать список/детали на реальных данных: у NLB нет локаций/предметов.
- Z6: `redesign.css` и `styles.css` — legacy-слой; компонентная разбивка CSS не выполнена.
