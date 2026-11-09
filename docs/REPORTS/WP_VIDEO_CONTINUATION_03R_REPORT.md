# WP-VIDEO-CONTINUATION-03R — разрешённый v3 Preview

> Проект: Mary Studio. Основание: `docs/REPORTS/WP_VIDEO_CONTINUATION_03_REPORT.md` §9
> (GPU-preview v3 — NO-GO из-за preflight) и отдельное разрешение человека на **один**
> контролируемый preview на профиле `balanced` при батарее / Low Power Mode.
> Дата: 2026-11-09. Ветка: `fix/wp-stabilize-02-test-isolation`, HEAD на входе: `b4f462e`.
> GPU использован ровно один раз: один job, один attempt, без retry.

---

## 1. Preflight

Снят непосредственно перед рендером (окно 14:29–14:31 локального времени, UTC+1).

| Проверка | Факт | Итог |
|---|---|---|
| Thermal state | `{"source":"process_info","state":"nominal"}`, `pmset -g therm` — предупреждений нет | OK |
| Thermal Pause | журнал `~/.mary-studio/thermal-events.jsonl` без `pause`-событий за сутки; механизм не отключался | OK |
| Memory pressure | `kern.memorystatus_vm_pressure_level=1` (normal), `memory_pressure` — 60 % свободно | OK |
| Доступная память | free 9299 + inactive 338371 + speculative 204 страниц × 16 KiB ≈ **5.30 ГиБ** | OK для `balanced` |
| Swap | `used 2617 MiB / total 4096 MiB` | учтено |
| Лимит памяти воркера | профиль `balanced`: `min_free_gib=2.0`, `require_normal_pressure=False`, `require_ac=False` (`worker/thermal.py`) | OK |
| Активные GPU jobs | `jobs_active=0`; ComfyUI `/queue` — `queue_running=[]`, `queue_pending=[]` | OK |
| Backup | `~/.mary-studio/backups/wp-render-safety-01/20261108T121448/` (db/files/manifests) | OK |
| Approved assets | 44 approved, `sha256_mismatch=0`, `missing=0` | OK |
| Питание / LPM | на момент preflight: батарея 76 %, `discharging`, `lowpowermode 1` | допустимо по разрешению |
| Фактическое питание рендера | admission в 13:30:47Z уже зафиксировал `power=ac`, 100 %, `lowpowermode 0` | рендер шёл от сети |

Питание переключилось на AC между preflight и допуском job. Разрешение на батарею/LPM
не потребовалось, guard не обходился, лимиты не менялись.

---

## 2. Инцидент до старта: устаревший backend

Первый `POST /api/shots/{shot}/render` попал в backend-процесс, запущенный в 10:19
локального времени — до коммита `b4f462e`. Ответ не содержал `seed`/`prompt_revision*`,
job `bf767ca6…` создался без снапшота промпта. У job **0 attempts**, ComfyUI не
затрагивался.

Действия:

1. backend перезапущен на текущем коде (токен воркера передан через env, не печатался);
2. устаревший job переведён в `cancelled` с `error_code='stale_backend_before_wp03r_no_attempt'`
   (без attempts, без artifact);
3. создан новый job с новым `Idempotency-Key`.

Это единственное отклонение от «один job»: рендер-попытка осталась одна, повторов
(claim/retry) не было. Job `bf767ca6…` виден в истории как `cancelled`.

---

## 3. Параметры preview

| Параметр | Значение |
|---|---|
| job | `8ab4bde4-806a-4947-bbbe-fc98418e7b6c` (`completed`) |
| attempt | `15c21133-1b35-474b-bdf3-ab01aff42d8d` (`completed`, `kind=video`) |
| artifact | `009f71c1-1305-4eee-9689-df2d8ed62383` |
| sha256 | `5898230ce53143a034cb16617a97821a141999eec17c79267ec8c09c3d746035` (602 073 байт) |
| shot | `2cd6feb3-f596-41f9-8470-2abb5e944ff0` (NLB-02, status `draft`) |
| motion revision | v3 `21d5406e-1c64-448c-963f-17ceef16b03c` (`prompt_sha256=5762774f…`) |
| start keyframe | `3f0d2a9b-5e04-499f-9a8d-44afd405e17b` |
| seed | `1909308516` (в payload и в `render_attempts.seed`) |
| preset / профиль | `safe` / `balanced`, `preset_source=cli` |
| размер | 576 × 1024 (`long_side=1024`, 9:16) |
| кадры | 73, 24 fps, `preview=true` |
| CFG | 3.0 |
| workflow | `ltx23-mlx-q4-i2v` (тот же, что v1/v2), ComfyUI prompt `f942cdb4-0fb8-4fca-92ca-f723490ae05d` |
| provenance | `target_shot_id=2cd6feb3…`, `origin_shot_id=null` (исторический исходник 02A), `source_artifact_id=4d9ac75d…` (`sha256=1f4622b1…`), `frame_reference_id=bdf17fe4…`, `prompt_revision_version=3` |
| рендер | 637.995 с, ровно один `/prompt`, `/history` — одна запись |

Результат: h264 576×1024, 24 fps, 73 кадра, 3.0417 с, аудиодорожка `aac` 48 kHz stereo.

---

## 4. Мониторинг во время рендера

| Показатель | Значение |
|---|---|
| thermal state | `nominal` на всех пробах (poll каждые 30 с в воркере, ручные пробы ~3 мин) |
| Thermal Pause | не срабатывал |
| системная память: пик | `peak_mem_mb=16655` (по `total - available`, метрика `system_used_mb`) |
| минимум доступной памяти | `min_available_mb=1777` (ниже порога допуска 2 ГиБ, но допуск проверяется только перед claim) |
| максимум pressure level | `max_pressure_level=4` — кратковременно фиксировалось критическое давление |
| swap | в ходе рендера рос до `used 9678 MiB / total 11264 MiB`, после завершения — `3699 MiB / 5120 MiB` |
| питание | AC 100 %, `lowpowermode 0` |
| OOM / падение воркера | нет; job завершён `completed`, процесс воркера — код 0 |

Guard не отключался и не ослаблялся. Воркер не прерывал рендер: штатная процедура
останавливает только допуск новых job, а не текущую. Критическое давление зафиксировано
телеметрией (`max_pressure_level=4`), но OOM-kill и срабатывания Thermal Pause не было.
Это существенное ограничение данного preview: запас памяти был на границе, рендер
завершился на swap.

---

## 5. Метрики v1 / v2 / v3

Методика та же, что в WP-02C/03: Otsu-маска по кадру 288×512, bbox, центроид,
ширина головы на 15 % bbox, RGB фигуры, luma фона, средний градиент; seam — SSIM
последнего кадра источника с **истинным** кадром 0 (`extract_frame(position="first")`).

| Критерий | Порог | v1 `7896b6ff…` | v2 `9ac589f7…` | v3 `15c21133…` |
|---|---|---|---|---|
| `seam_ssim` (истинный кадр 0) | ≥ 0.95 | 0.9980 | 0.9979 | **0.9979 PASS** |
| `figure_area_ratio` | ≥ 0.85 | 0.405 | 0.890 | **0.690 FAIL** |
| `bbox_height_ratio` | ≥ 0.95 | 0.775 | 1.000 | 0.928 |
| `bbox_width_ratio` | — | 0.678 | 0.943 | 0.947 |
| `head_width_ratio` | ≥ 0.85 | 0.799 | 1.748 | 1.499 |
| `\|centroid_dx\|` | ≤ 0.03 | 0.1065 | 0.2007 | **0.2410 FAIL** |
| `\|centroid_dy\|` | ≤ 0.03 | 0.0394 | 0.0401 | **0.0002 PASS** |
| RGB фигуры, макс. канал | ≤ 10 % | 24.7 % | 4.7 % | 16.4 % |
| luma фона | — | 20.83 → 8.32 | 20.77 → 31.45 | 20.75 → 22.07 |
| детализация (градиент) | — | 2.516 → 3.274 | 2.521 → 2.368 | 2.516 → 2.626 |
| движение: mean abs diff | — | 0.0326 | 0.0524 | 0.0504 |
| движение: SSIM между сэмплами | — | 0.9179 | 0.8764 | 0.8704 |

Дополнительно: `bbox_last` v3 `x0=0.194, x1=0.997`, `y0=0.072, y1=0.998`;
центроид `0.4931/0.4429 → 0.7341/0.4427`; ширина головы `0.555 → 0.832`.

### Визуальная оценка (обязательна)

- **Кадрирование.** v3 удерживает вертикаль (`dy ≈ 0`) заметно лучше v2, но уезжает
  вправо сильнее: к f72 голова прижата к правому краю и частично срезана, масштаб
  головы вырос примерно на 50 %.
- **Ракурс.** Фронтальный взгляд и наклон головы сохраняются, заметного поворота
  в профиль/полупрофиль нет; меняется положение и масштаб в кадре.
- **Корпус/лапы/хвост.** В v3 не появляются (в v1 появлялись корпус и лапы) — качественное
  улучшение относительно v1.
- **Освещение.** Фон и свет стабильнее v2 (luma 20.75 → 22.07 против 20.77 → 31.45), но
  RGB фигуры уходит на 16.4 %: к f24–48 морда светлее и «гладже», мех выглядит менее
  детальным, чем в источнике.
- **Идентичность.** Кот тот же: окрас, маска на морде, форма ушей и янтарные глаза
  сохраняются; в v3 лицо чуть более «кукольное» из-за сглаживания меха.
- **Движение.** Плавное, без рывков и морфинга; по амплитуде ближе к v2, чем к v1.

Контактный лист (одинаковые кадры 0…72 с шагом 6):
[wp_video_continuation_03r_contact_sheet.jpg](assets/wp_video_continuation_03r_contact_sheet.jpg).
Крупные кропы головы:
[wp_video_continuation_03r_head_crops.jpg](assets/wp_video_continuation_03r_head_crops.jpg).

---

## 6. Сохранность данных

| Показатель | До 03R | После 03R |
|---|---|---|
| `jobs` | 92 (0 активных) | 94 (0 активных): +1 `cancelled` (устаревший backend), +1 `completed` |
| `render_attempts` | 166 | 167 (+1) |
| `prompt_revisions` | 94 | 94 |
| `artifacts` | 362 | 363 (+1 — новый MP4) |
| `reference_assets` | 71 (44 approved) | 71 (44 approved) |
| sha256 артефактов | checked=165, mismatch=0, missing=197 | checked=166, mismatch=0, missing=197 |
| sha256 approved-рефов | checked=44, mismatch=0, missing=0 | без изменений |
| Шот `2cd6feb3…` | keyframe `3f0d2a9b…`, `approved_attempt=null` | без изменений |
| Nine Lives shot 7 `d4cd215b…` | `prompt_ready`, keyframe `5a6f8a54…`, approved `null`, 2 completed attempts | без изменений |
| v1 / v2 / source MP4 | `3167f393…` / `fca9c1dd…` / `1f4622b1…` | файлы и sha совпадают с БД |

Preview **не утверждён**: `shots.approved_attempt_id` остался `null`, `preview=true`
и запрет approve (WP-THERMAL-03) не обходились. Approved-записи и старые артефакты
не перезаписывались. `missing=197` — историческое состояние, не изменилось.

---

## 7. Git

- Ветка: `fix/wp-stabilize-02-test-isolation`; push/merge не выполнялись.
- Код не менялся. Коммит содержит только файлы этого WP: отчёт и два изображения
  контактного листа.
- Чужие изменения (`backend/app/preflight.py`, `backend/app/set_shot_prompts.py`)
  и посторонние untracked-файлы не коммитились.

---

## 8. GO / NO-GO для полного рендера

- **GPU-preview v3: выполнен** на штатных параметрах, один job / один attempt, без retry,
  защита не обходилась.
- **Полный рендер 193 кадров: NO-GO.** v3 проходит `seam SSIM` (0.9979) и `centroid_dy`
  (0.0002), но не проходит `figure_area_ratio` (0.690 < 0.85) и `|centroid_dx|`
  (0.241 > 0.03); горизонтальный дрейф даже больше, чем у v2 (0.201). За 3 секунды
  голова уходит почти на четверть ширины кадра и увеличивается в 1.5 раза — на 8 секундах
  кадрирование будет потеряно.
- **v4 автоматически не запускается.** Нужен отдельный work package с другим подходом
  (например, компенсация дрейфа при сборке/пост-обработке или иной провайдер с camera
  control), а не ещё одна правка промпта.
- **Ограничение по памяти.** Рендер завершён, но телеметрия зафиксировала
  `max_pressure_level=4` и `min_available_mb=1777`: повторные тяжёлые прогоны на этой
  машине разумны только с запасом памяти; guard `balanced` не защищает mid-render.

---

## 9. Оставшиеся ограничения

1. Метрики — прокси: Otsu-маска чувствительна к смене яркости фона, bbox/центроид не
   различают наклон головы и сдвиг камеры, «появление корпуса/лап» надёжно видно только
   глазами.
2. Проверен один seed (`1909308516`) и одна ревизия промпта; вариативность не измерялась.
3. LTX не поддерживает camera control/negative prompt — удержание кадрирования промптом
   принципиально ограничено.
4. `origin_shot_id=null` у исторического исходника 02A: провенанс фиксирует только
   `target_shot_id` и `source_artifact_id` (backfill не делался).
5. Устаревший job `bf767ca6…` остался в истории как `cancelled` с явным `error_code` —
   следствие перезапуска backend, а не рендер-попытка.
