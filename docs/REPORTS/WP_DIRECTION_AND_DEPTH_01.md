# WP-DIRECTION-AND-DEPTH-01 — часть 3: принципы анимации

- **Дата:** 2026-12-11
- **Ветка:** `wp-direction-depth-01` от `8e7b8d6`
- **Статус:** код и тесты готовы; A/B-рендеры ждут admission (`memory_low`)

## 3.1 Где собирается промпт мультстиля

Централизованного style-preset в `backend/app` и `ui/src` нет. Мультстиль
собирается текстом в `runtime/spikes/styles_2026-12-11/run.py`:

- `STYLE["cel"]` — «Flat 2D cartoon animation…»;
- `STYLE["toon"]` — «Stylized 3D cartoon animation…»;
- `kf_prompt()` добавляет стиль к FLUX-ключевому кадру;
- `motion_prompt()` добавляет стиль к motion-промпту шота.

Готовый prompt сохраняется как текущая `PromptRevision` шота
(`backend/app/api/shots.py`, `create_prompt` → `shot.current_prompt_revision_id`)
и уходит в job через `build_render_payload` (`revision.prompt`). Поэтому
встраивание принципов сделано на уровне создания prompt revision: API-поле
`PromptRevisionCreate.cartoon_principles` + `principle_action`, по умолчанию
`false`; UI не менялся.

## 3.2 Прочитанные принципы

Только восемь навыков движения из `skills/11-by-principle-focus/`:

- **Anticipation** — контр-движение/подготовка перед главным действием;
  длительность масштабируется с важностью.
- **Squash & Stretch** — деформация сохраняет объём; сила/контакт читаются
  через сжатие и вытяжение.
- **Follow Through / Overlapping** — части тела и ткань тормозят с задержкой;
  иерархия «корень → конечности → ткань».
- **Slow In / Slow Out** — разгон и торможение; linear только для механики.
- **Arc** — суставы дают кривые траектории, а не прямые.
- **Secondary Action** — поддерживающее действие, подчинённое главному.
- **Timing** — длительность и пауза передают вес; контраст быстрый/медленный.
- **Exaggeration** — усиление качества, а не хаос; мера зависит от контекста.

Staging, Solid Drawing, Appeal не использовались.

## 3.3 Словарь «принцип → наблюдаемая фраза»

`backend/app/animation_principles.py`, по 2–3 варианта:

| принцип | вариант 1 (используется) | вариант 2 | вариант 3 |
|---|---|---|---|
| anticipation | a brief small wind-up in the opposite direction before the main move | a short pause and a slight shift back before he starts | his weight settles back for a beat before the action |
| squash_stretch | his body compresses slightly on the pause and extends through the move | the body briefly widens on contact and narrows as it rises | a soft compression at the start, then a light extension along the path |
| follow_through | his ears and coat tails keep swinging for a moment after he stops | the loose cloth and hair continue past the stop and settle | his shoulders finish the turn after his head has stopped |
| slow_in_out | the move starts slowly, crosses the middle quickly, and eases to a stop | a gentle acceleration at the start and a gradual settle at the end | the action gathers speed, then loses it before the final pose |
| arc | his hand travels on a curved path rather than a straight line | the step lands along a slight arc, with the body following | the gesture sweeps out and back in a shallow curve |
| secondary_action | one hand stays on the strap while the other moves | his breathing and a slow blink continue under the main action | the free arm swings once, then settles at his side |
| timing | a short hold at the peak, then a quicker release | the main action takes two beats, with a clear pause before it | the movement is quick in the middle and held at both ends |
| exaggeration | the pose is pushed a little past the natural line | the reach is slightly wider than a realistic one | the final pose holds a touch longer than natural |

Названия принципов и слова эмоций (`angry`, `flirt`, `sly`, `sad`, `emotion`)
в фразах запрещены тестом. Фразы описывают только видимое.

## 3.4 Шаблон и подключение

- `apply(prompt, action, enabled_override=...)` добавляет **не более двух**
  фраз; `sharp_gesture` → anticipation + follow_through, `walk` → arc +
  secondary_action. Детерминированно, без LLM.
- API `POST /api/shots/{id}/prompts` принимает
  `cartoon_principles: true` и `principle_action`; иначе промпт не меняется.
  Это preset `cartoon_principles`, по умолчанию выключен.
- Тесты: `backend/tests/test_animation_principles.py` — 6 тестов (словарь,
  стоп-слова, disabled/unknown, sharp/walk, детерминизм, env-флаг).
- `docs/THIRD_PARTY.md` — источник animation-principles (MIT), что взято:
  только понятия/объяснения, не код.

## 3.5 A/B

Скрипт: `runtime/spikes/cartoon_principles_2026-12-12/ab.py`.
Шоты «Скуфа»: `ff955811…` (cel, резкий жест) и `3ce26653…` (toon, ходьба),
seed 42, 352×640 @ 12 fps, bf16; для каждого — prompt без шаблона и с
`cartoon_principles=true`.

**Статус:** admission воркера `memory_low` (~6.5 ГБ < 7 ГБ), первый рендер
не стартовал. Порог не менял, чужие приложения не закрывал. Скрипт ждёт
admission; после запуска появятся `gesture_plain/principles.mp4`,
`walk_plain/principles.mp4` и `*_compare.mp4` (hstack) в каталоге спайка.
Промпты целиком сохраняются в `*.plain.prompt.json`/`*.principles.prompt.json`.

## Проверки

- `make verify` — **EXIT 0** (после коммита кода).
- Коммит: `7f8ab28 feat(direction): принципы анимации как наблюдаемые фразы`.
- Push не делал; `main` не трогал.

## STOP 3

A/B блокирован памятью; жду освобождения/решения Vlad. После запуска допишу
таблицу времени/путей/сравнения и обновлю отчёт.
