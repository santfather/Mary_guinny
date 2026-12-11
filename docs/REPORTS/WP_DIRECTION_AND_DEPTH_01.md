# WP-DIRECTION-AND-DEPTH-01 — часть 3: принципы анимации

- **Дата:** 2026-12-11
- **Ветка:** `wp-direction-depth-01` от `8e7b8d6`
- **Статус:** код/тесты готовы, A/B части 3 и 1c выполнены
- **Ограничение Vlad (2026-12-11):** все A/B и тестовые рендеры — только проект
  «Тест мультстилей: Скуф» и его шоты; другие сцены не рендерить. A/B «Коридора»
  был выполнен до этого указания и **исключён из приёмки**; повторно не запускается.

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

## Часть 1a: режиссура игры

- **Источник:** `director-skills` / `emotion-performance-director/SKILL.md`
  (MIT); идеи subtext → 2–4 наблюдаемых сигнала → before/during/after.
- **Модуль:** `backend/app/performance_direction.py`, чистая функция
  `direct(character, intent, subtext, line, duration_s, action_count)`:
  - `ltx_performance` — 1–2 короткие английские фразы про взгляд/дыхание/
    лицо/тело/голос, без слов эмоций и названий принципов;
  - `tts_tags` — теги по `SCENE_DIRECTION_RULES.md` §3a;
  - `warnings` — `line_or_shot_longer_than_4s`, `more_than_one_action`,
    `empty_line`.
- **Точки встраивания:** `planner.py` (motion_prompt), `production_plan.py`
  (prompt шота), `set_shot_prompts.py` (ревизии). Реальный хук — в
  `POST /api/shots/{id}/prompts`: `PromptRevisionCreate.performance_direction`
  (`PerformanceDirectionIn`), по умолчанию `None`; при наличии поле добавляет
  `ltx_performance` к prompt и сохраняет `tts_tags`/`warnings` в
  `parameters_json` ревизии.
- **Тесты:** `backend/tests/test_performance_direction.py` — 5 тестов
  (фазы, стоп-слова, предупреждения, детерминизм, substring intent).
- `docs/THIRD_PARTY.md` — director-skills MIT, что взято.

### 1b: ассеты

- `backend/app/asset_requirements.py`, `suggest_assets(scene_name, plan, existing)`:
  роли из `REFERENCE_ROLES`, имена из plan references, `has_reference` по
  существующим ссылкам; ничего не создаёт.
- **Тесты:** `backend/tests/test_asset_requirements.py` — «Коридор» (2 персонажа,
  локация, prop; существующий персонаж), Milk Apocalypse (character/location/
  prop/style), fallback без plan refs.
- Точки встраивания: `planner.build_skeleton`/`production_plan` (после плана
  с references) и UI-подсказка перед созданием reference asset; API не менял.

### 1c: A/B диалоговой сцены

Не выполнен: admission воркера `memory_low` (~6.4 ГБ < 7 ГБ). Скрипт/шоты
«Коридора» подготовлю после части 2 или при освобождении памяти; порог не
менял.

### Проверки части 1

- `make verify` — **EXIT 0**.
- Коммит кода/тестов/лицензий (см. `git log`).

## Часть 2a: ReShot Small depth

- Репозиторий <https://github.com/maosika-ai/reshot>, Apache-2.0; модель
  Video Depth Anything **Small** (Apache-2.0), дефолт `model="small"` проверен
  в `reshot/config.py` и `reshot/cli.py`; Base/Large (CC-BY-NC) не скачивались.
- Отдельный venv: `runtime/spikes/reshot/.venv`, `pip install "reshot[ffmpeg]"`.
- Вход: 5-секундный клип 576×1024 (NLB-01), 120 кадров; выход depth 198×352,
  120 кадров, MPS fp32.
- Команда: `scripts/spikes/reshot_depth.sh` (`--quality fast --max-res 352`).
- **Время:** 30.35 с wall (`time -l`), 16.98 с в metrics (depth 16.28 с).
- **Память:** maximum RSS **1.05 ГиБ**; peak memory footprint 9.85 ГБ;
  swap 0; RAM estimate 2.7 ГБ < budget 9.0 ГБ; device MPS.
- Порог 2a (`RSS > 6 ГБ` / swap > 2 ГБ) не превышен по RSS и swap;
  footprint 9.85 ГБ — это не RSS, отмечено отдельно. Кадр depth просмотрен:
  силуэт персонажа читается.

## Часть 2b: LTX-2.3 IC-LoRA depth

- Официальная модель: `Lightricks/LTX-2.3-22b-IC-LoRA-Union-Control`,
  **gated: false**, лицензия `ltx-2-community-license`, файл ≈654 МБ
  (`ref0.5`), скачан CLI без HF-логина.
- Ключевой кадр — тот же Shot `ff955811…`; prompt из приложения + «Describe
  what the grey silhouette does. Do not transfer the grey look.»
- Команды: `scripts/spikes/ltx_ic_lora.sh` (IC, `LTX2_LORA_MODE=unfused`,
  `--low-ram`, 352×640, 49 кадров, 24 fps) и обычный `generate --distilled
  --low-ram` с тем же кадром/prompt/seed 42.
- Оба двухстадийных прогона снапнули размер до **320×640** (CLI
  предупредил: half-res snaps to multiples of 64); это ограничение, не 352.

| режим | время | peak Metal | RSS | swap | размер |
|---|---:|---:|---:|---:|---|
| normal i2v | 107.0 с | 10305 МБ | 4.85 ГБ | 0 | 320×640, 49 |
| IC-LoRA depth | 128.2 с | 10305 МБ | 6.49 ГБ | 0 | 320×640, 49 |

- Сравнение: `runtime/spikes/reshot/compare_reference_depth_result.mp4`
  (референс | глубина | результат), `compare_ic_30.png`,
  `compare_reference_depth_result.png`.
- **Вывод: NO-GO для default.** IC-результат меняет позу/рот относительно
  normal, но не следует глубине достаточно читаемо; RSS +1.6 ГБ, +21 с,
  размер снапнулся до 320×640, а control-клип снят с другого персонажа.
  Предложение: повторить single-stage 352×640 с depth того же персонажа и
  проверить adherence по маскам; в приложение не включать.

## A/B части 3 (после освобождения памяти)

Шоты «Скуфа»: `ff955811…` (cel, резкий жест) и `3ce26653…` (toon, ходьба),
seed 42, 352×640 @ 12 fps, bf16. Каждый — plain и с `cartoon_principles`.

| режим | prompt revision | total_s | output | compare |
|---|---|---:|---|---|
| gesture plain | v4 | 86.37 | `runtime/spikes/cartoon_principles_2026-12-12/gesture_plain.mp4` | `gesture_compare.mp4` |
| gesture principles | v5 | 86.31 | `…/gesture_principles.mp4` | `gesture_compare.mp4` |
| walk plain | v2 | 86.67 | `…/walk_plain.mp4` | `walk_compare.mp4` |
| walk principles | v3 | 86.50 | `…/walk_principles.mp4` | `walk_compare.mp4` |

Промпты (полностью) — в `*.plain.prompt.json` / `*.principles.prompt.json`;
сравнение кадров `gesture_cmp20.png`, `walk_cmp20.png`. Визуально жест почти
не изменился, у ходьбы принципы дали более широкую стойку/раскрытый рот; это
наблюдение, не автоматическая метрика. Скрипт: `scripts/spikes/cartoon_principles_ab.py`.

## A/B части 1c (диалог «Коридора» — до ограничения Vlad, не для приёмки)

2 шота, seed 42, 352×640 @ 24 fps; plain и `performance_direction`.

| режим | job | total_s | output | compare |
|---|---|---:|---|---|
| shot1 plain | `70010a7d…` | 121.30 | `runtime/spikes/performance_direction_2026-12-12/shot1_plain.mp4` | `shot1_compare.mp4` |
| shot1 performance | `fe14a09a…` | 105.97 | `…/shot1_performance.mp4` | `shot1_compare.mp4` |
| shot2 plain | `38d00979…` | 101.34 | `…/shot2_plain.mp4` | `shot2_compare.mp4` |
| shot2 performance | `9dc53e0b…` | 75.73 | `…/shot2_performance.mp4` | `shot2_compare.mp4` |

Эти рендеры сделаны до указания Vlad «только Скуф»; в приёмку не входят.
Скрипт оставлен как исторический; для новых тестов использовать только Скуф.
Кадры сравнения
`shot1_cmp30.png`, `shot2_cmp30.png`. Наблюдаемо: в shot1 поза/взгляд врача
чуть собраннее, в shot2 голова/плечи устойчивее; preset не меняет камеру/кадр.

### Промпты shot1

Plain:

```text
One continuous shot, no cuts. Handheld camera with gentle natural sway, no strong shake, no rotation. The camera glides slowly forward along the corridor. The man in the light blue shirt on the right, phone in his right hand, looks at the grey-haired doctor and right at the start says firmly in a calm low male voice: "Моя бывшая жена не будет оперировать моего отца!" The grey-haired doctor listens with closed lips, frowns and shifts his weight, folding his arms. Far behind, the woman in white keeps walking toward them. Natural restrained acting, normal lively pace, no slow motion. Speech in Russian with accurate lip sync. Only quiet hospital corridor ambience and soft footsteps, no music.
```

Performance: тот же prompt + `performance_direction` (`character=the man in the light blue shirt`, `intent=firm anger`, `subtext=he wants her to stay away from his father`, `line=Моя бывшая жена не будет оперировать моего отца!`, `duration_s=73/24`, `action_count=1`). Ревизия и полный prompt — `shot1.performance.prompt.json`.

### Промпты shot2

Plain:

```text
One continuous shot, no cuts. Handheld camera with gentle natural sway, no strong shake, no rotation. Medium shot of the woman in the white uniform. She takes a last step and stops, looks him straight in the eyes with a still serious face, chin slightly raised, and right at the start says evenly and dryly in a calm clear female voice: "Уже пытаешься отстранить меня от работы?" Her face stays calm and still while she speaks. Natural restrained acting, normal lively pace, no slow motion. Speech in Russian with accurate lip sync. Only quiet hospital corridor ambience and soft footsteps, no music.
```

Performance: `character=the woman in the white uniform`, `intent=hurt firmness`,
`subtext=she is being pushed away and refuses to show it`, `line=Уже пытаешься
отстранить меня от работы?`, `duration_s=57/24`, `action_count=1`; полный prompt
— `shot2.performance.prompt.json`.

## Итог и предложение

- Часть 3: оба A/B и compare-файлы готовы; предлагаю оставить preset
  выключенным до просмотра Vlad.
- Часть 1: код/тесты/подсказки готовы; A/B диалога на «Коридоре» исключён
  ограничением Vlad. Для новых проверок — только Скуф; предлагаю
  `performance_direction` включать только per-shot, не глобально.
- Часть 2: ReShot Small и IC-LoRA depth — NO-GO для default; в приложение не
  включать.
- `make verify` — **EXIT 0** (финальный прогон после кода и spike-скриптов).

## Ревью части 1: местоимения и FORBIDDEN

Коммит `ac63e06 fix(direction): местоимения he/she/they и проверка FORBIDDEN`.

- `direct(..., pronoun="they")`: `he`/`she`/`they`; по умолчанию **they**.
- Фразы переписаны на шаблоны `{subj}/{poss}/{obj}/{s}/{es}`; для Виктории
  с `pronoun="she"` получаются `she/her`, без `he/his`.
- `PromptRevisionCreate.performance_direction.pronoun` (he|she|they).
- Итоговая `ltx_performance` проверяется по `FORBIDDEN`; при ярлыке — ValueError.
- Тесты: женский персонаж, default they, monkeypatch-проверка forbidden;
  всего 8 тестов performance_direction.

## Часть 2b, повтор на Скуфе (глубина того же клипа)

После A/B память позволила повторить пару. Взял `gesture_plain.mp4` (Скуф,
41 кадр, 12 fps), прогнал ReShot Small по нему → `depth_skuf.mp4`
(176×352, 41 кадр). Ключевой кадр — тот же `ff955811…`, prompt — gesture plain.

| режим | время | peak Metal | RSS | swap | размер |
|---|---:|---:|---:|---:|---|
| normal i2v | 82.8 с | 8863 МБ | 4.96 ГБ | 0 | 320×640, 41 |
| IC-LoRA depth | 90.2 с | 8863 МБ | 6.20 ГБ | 0 | 320×640, 41 |

- Сравнение: `runtime/spikes/reshot/compare_skuf_ic.png`,
  `compare_skuf_ic30.png`, `compare_skuf_reference_depth_result.mp4`.
- **Вывод остаётся NO-GO для default:** при глубине с того же клипа IC-результат
  визуально почти не отличается от normal, RSS +1.24 ГБ, +7.4 с, размер
  по-прежнему снапнут до 320×640. Открытого вопроса по доступу/памяти нет;
  вопрос только в качестве управления.
