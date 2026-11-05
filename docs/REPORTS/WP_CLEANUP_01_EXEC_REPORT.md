# WP-CLEANUP-01-EXEC — Safe Cleanup Execution

> Ветка: `fix/wp-stabilize-02-test-isolation`
> Базовый коммит: `c3ac553` (подготовка WP-CLEANUP-01)
> Дата выполнения: 2026-11-05
> Режим: BACKUP → EXECUTE (строго по allowlist) → VERIFY

---

## 1. Executive summary

Выполнены ровно три операции, разрешённые владельцем в
`docs/REPORTS/WP_CLEANUP_01_REPORT.md` §13:

| # | Операция | Результат |
|---|---|---|
| 1 | `DELETE` 7 строк `artifacts` | `artifacts` 303 → **296**, ровно 7 удалённых UUID совпали с allowlist |
| 2 | `UPDATE` 4 строк `workers` → `status='retired'` | 4 строки сохранены, изменился только `status` |
| 3 | Перемещение 2 `.DS_Store` в карантин | `storage/` 104 → **102** файла; sha256 в карантине совпадают |

Свежий backup снят **до** изменений и проверен изолированным восстановлением:
`identical: true`, 25/25 таблиц, 0 расхождений. Изменения затронули только две
таблицы (`artifacts`, `workers`); остальные 23 таблицы побайтно идентичны снимку
«до». Защищённый `blobs/20/201bc4b0….wav` на месте, sha256 не изменился.
Backend-suite — **332 passed** дважды, рабочая БД при прогонах не менялась.

Ограничения соблюдены: нет `TRUNCATE`/`DROP`/`CASCADE`, нет миграций, нет
видеорендера, 197 «вероятно тестовых» artifacts не тронуты, merge/push не
выполнялись, backup-ветка не изменена.

---

## 2. Preflight и идентичность БД

| Проверка | Значение |
|---|---|
| Ветка | `fix/wp-stabilize-02-test-isolation` |
| HEAD до работы | `c3ac553` (поверх `5e49225`) |
| Рабочее дерево | чистое |
| Backup-ветка | `backup/wp-stabilize-01-2026-11-05` = `09d56350368d0f577a2d9f79279b0c709ec00634` — **не изменена** |
| База | `mary_studio`, пользователь `vladislavkovalenko` |
| Сервер | `::1/128:5432`, PostgreSQL 16.14 (Homebrew) aarch64-apple-darwin25.4.0 |
| `data_directory` | `/opt/homebrew/var/postgresql@16` |
| `postmaster start` | `2026-11-04 17:01:03.994379+01` (сервер не перезапускался) |
| Размер БД | `mary_studio` 14 MB |
| Активные писатели | нет: 5 backends в состоянии `idle`, 0 `active` запросов |
| Открытые job | 0 (`status NOT IN ('completed','failed','cancelled','canceled')`) |
| Непустые `lease_until` | 0 |
| Процессы | `uvicorn` :8000 (idle), `vite` :5173, `ollama` :11434; `ltx_worker`/`fake_worker`/ComfyUI отсутствуют |

Совпадение host/port/database/`data_directory`/`postmaster start` с preflight
WP-CLEANUP-01 → это та же локальная `mary_studio`. Пароли и полные connection
strings в отчёт не выводятся. STOP-условий не возникло: соединение направлено
на ожидаемую локальную БД, процессов, параллельно изменяющих очищаемые данные,
не обнаружено.

---

## 3. Backup и проверка восстановления

Каталог: `/Users/vladislavkovalenko/.mary-studio/backups/wp-cleanup-01-exec/20261105T154123`
(вне `storage/`), создан до первой операции изменения.

| Артефакт backup | Значение |
|---|---|
| `db/mary_studio.dump` | 509 999 Б, custom format |
| `sha256` дампа | `b88f84ed24ba50bc4b59eae35c0ad2cfbf3756e3be58fb10edf3aa76f15f3045` |
| `db/mary_studio.dump.toc` | 191 запись (`pg_restore --list`) |
| `db/restore_verification.json` | `identical: true`, 25/25 таблиц, `mismatches: {}`, alembic `0011_mouth_calibrations`, artifacts 303 |
| `rows/artifacts_candidates.json` | 7 строк со всеми полями (`row_to_json`) |
| `rows/workers_candidates.json` | 4 строки со всеми полями |
| `rows/dependencies.json` | 29 токенов (UUID / `storage_key` / `sha256` / имена воркеров) |
| `rows/audit_before.json` | снимок идентичности, ссылок, workers, storage, fingerprints всех 25 таблиц |
| `rows/audit_after.json`, `rows/audit_after_tests.json` | те же снимки после очистки и после тестов |
| `rows/plan_before_exec.json`, `rows/plan_after_exec.json` | `app.cleanup --plan` до/после |
| `rows/exec_artifacts.json`, `rows/exec_workers.json`, `rows/exec_quarantine.json` | фактический вывод трёх операций |
| `storage/manifest.json` | 104 файла, 155 662 811 Б, `manifest_sha256=235ee3193987359f98d84318660bd66f2683eb567c0388d23cd0b38cc56bbe45` |
| `BACKUP_INFO.json`, `BACKUP_FILES.json` | паспорт backup и sha256 всех 17 файлов |

Проверка восстановления (без изменения рабочей БД):

```
createdb mary_studio_restore_exec_check_20261105
pg_restore --no-owner --no-privileges --exit-on-error -d <temp> db/mary_studio.dump   # exit 0
PROD_DSN=… RESTORED_DSN=… python /tmp/wp_cleanup_01_exec_compare.py                  # identical: true
dropdb mary_studio_restore_exec_check_20261105                                       # pg_database → 0
```

Временная БД удалена; в `pg_database` не осталось ни одной
`mary_studio_restore%`. Backup проверен → условие STOP не сработало.

---

## 4. Выполненные операции

Порядок: artifacts → workers → файлы (как в dry-run плане). Каждый шаг —
отдельная транзакция с проверкой точного числа затронутых строк.

### 4.1. Artifacts (7 строк)

```
$ uv run python -m app.cleanup --execute-artifacts --confirm "CLEANUP 7 ARTIFACTS"
{
 "mode": "execute-artifacts",
 "deleted": [
  "f96a8ac1-fe27-430e-86fe-1e875975df8d",
  "664a4ed3-8384-4875-bcaf-6b2935b0c46d",
  "43700996-731f-4b04-8da5-73dff7aca1b1",
  "d67ba348-7a7f-4165-be91-c66ac2a667a3",
  "003a365b-f449-4187-8d72-29164838582f",
  "02804e65-5182-4774-a99a-4916e00ee9ad",
  "e48fc3b3-d151-4f00-9474-8e53f01af778"
 ]
}
```

Предусловия до запуска (проверены повторно непосредственно перед операцией):
все 7 строк существуют, `source='upload'`, `kind ∈ {note, project_audio}`,
`blockers=[]` (нет ссылок ни в одной из 25 таблиц, нет физического файла).

Контроль: `SELECT count(*) FROM artifacts` → **296**; `count(*)` по 7 UUID → **0**;
`RETURNING` дал ровно 7 id. События (`events`) не создавались — операция выполнена
прямым SQL, а не через API.

### 4.2. Workers (4 строки)

```
$ uv run python -m app.cleanup --execute-workers --confirm "CLEANUP 7 ARTIFACTS"
{
 "mode": "execute-workers",
 "changed": [
  "5ed15e92-a4aa-4fba-a7d6-befa20e81873",
  "838c5f5b-54f6-4137-a398-d68fac893e99",
  "c450d6fc-f44d-41ab-8832-28a3bb99eb58",
  "b9db0845-9e0c-4f8f-8d2d-375b2b2b96a9"
 ]
}
```

| name | status до | status после | `last_seen_at` |
|---|---|---|---|
| `cleanup` | active | **retired** | `2026-10-28 13:49:18.290727+01` (не изменён) |
| `probe` | active | **retired** | `2026-11-04 14:17:24.62756+01` |
| `ltx-1` | active | **retired** | `2026-11-04 14:53:54.250653+01` |
| `ltx-accept` | active | **retired** | `2026-11-04 17:51:34.145851+01` |

Прочие поля (`capabilities`, `comfy_version`, `created_at`) не изменялись —
подтверждено сравнением JSON строк без поля `status` (`equal_ignoring_status: true`).
Строки не удалялись: на них ссылаются `render_attempts.worker_id` (1/1/44/1).

### 4.3. Файлы (карантин, не удаление)

```
$ uv run python -m app.cleanup --quarantine-files --confirm "CLEANUP 7 ARTIFACTS" \
       --quarantine-root ~/.mary-studio/quarantine/wp-cleanup-01-exec-20261105T154224
```

| Файл | Байт | sha256 до | sha256 после |
|---|---|---|---|
| `storage/blobs/.DS_Store` | 14 340 | `32a11028…e3746` | `32a11028…e3746` |
| `storage/.DS_Store` | 6 148 | `f557d9cd…f375aa` | `f557d9cd…f375aa` |

Карантин: `/Users/vladislavkovalenko/.mary-studio/quarantine/wp-cleanup-01-exec-20261105T154224`
(вне `storage/`), индекс — `quarantine-index.json` в том же каталоге.
`storage/.DS_Store` и `storage/blobs/.DS_Store` больше не существуют.

---

## 5. Fingerprints до/после

Методика неизменна: для каждой таблицы — число строк и md5 от отсортированных
`row_to_json`. Сравнены **все 25 таблиц**.

| Таблица | Строк | MD5 |
|---|---|---|
| `alembic_version` | 1 | `3256db2a86fe6314bdb466995b245653` |
| `artifacts` | **296** | `249b0ab0dc6cb4d69dbe9f18632a55d4` |
| `character_bible_versions` | 2 | `25e42fc98dda9e346d53164782137501` |
| `characters` | 2 | `3156699b71dae8adad3bc6fe69154e74` |
| `episodes` | 3 | `49766a84edb973c7924056c85cb3167e` |
| `events` | 9464 | `3068b1f0ddcc55f8d5b8ab40d8b18222` |
| `job_dependencies` | 0 | `d41d8cd98f00b204e9800998ecf8427e` |
| `jobs` | 53 | `bc901a7119e7bfc0beacc1c0adde14e6` |
| `locations` | 3 | `d5c919aa19a73918b6d4055ab1e720cc` |
| `mouth_calibrations` | 2 | `9fe19ee58232d394597c3f11dbd3803a` |
| `production_plans` | 2 | `55526e8a6d28af3cc1a225364a2583ba` |
| `projects` | 3 | `d7c10ff947f5d87626cfdad5a2b1fa53` |
| `prompt_revisions` | 48 | `d87be58a983ca59d47d317d3527cf912` |
| `props` | 2 | `d44521fe52f20dcd711f84a812eeca15` |
| `reference_assets` | 50 | `d82ce9cdd5ae25100de1cff7f71d61df` |
| `render_attempts` | 102 | `8a6bd8a9bf9aaed9dc7c0164a78c32e5` |
| `scenes` | 9 | `38d92d763b6219047a2c31fe107009de` |
| `series_items` | 33 | `668ee6bddcdf449ab052a6031abaa28e` |
| `series_runs` | 7 | `62635211a0f313fb90ef583b925a7d36` |
| `shot_composition_layers` | 2 | `77b6726b6cec287c0e181a6402654893` |
| `shot_compositions` | 2 | `0edb76e1b0551874589ae110f9a772aa` |
| `shot_references` | 48 | `8c7aba89ef5bc6903ae732aa23381a38` |
| `shots` | 44 | `517c3a1ee1d1b271a615b4c9c94fa832` |
| `visual_scene_plans` | 0 | `d41d8cd98f00b204e9800998ecf8427e` |
| `workers` | 4 | `49d06701853f1f1a89f1e6d43f395deb` |

| Сравнение «до → после» | Результат |
|---|---|
| изменённых таблиц | **2**: `artifacts` (303 → 296), `workers` (только `status`) |
| идентичных таблиц | **23**, включая `projects`, `scenes`, `shots`, `jobs`, `render_attempts`, `events`, `reference_assets` |
| `artifacts` md5 | `2fdc1779…` → `249b0ab0…` |
| `workers` md5 | `1a928070…` → `49d06701…` |
| `postmaster start` | не изменился |
| после двух прогонов pytest | fingerprints идентичны «после очистки» (`db_unchanged_by_tests: true`) |

---

## 6. Storage до/после

| Показатель | До | После |
|---|---|---|
| файлов | 104 | **102** |
| байт | 155 662 811 | **155 642 323** |
| `manifest_sha256` | `235ee319…bbe45` | `057393e54de62e96…` |
| `.DS_Store` в `storage/` | 2 | 0 |
| защищённый WAV | 1 136 138 Б, `201bc4b0…` | 1 136 138 Б, `201bc4b0…` |

Разница 20 488 Б = 14 340 + 6 148. Других изменений в storage нет: удалены
только два файла, перенесённые в карантин; все остальные 102 файла сохранили
sha256 (сравнение manifest по файлам).

---

## 7. Проверка защищённого WAV

`storage/blobs/20/201bc4b0bd3a8a6785b292f46bc802d0b5ecc558706b9bd3c0245adb6b89d0f4.wav`:

- существует, 1 136 138 Б;
- sha256 = `201bc4b0bd3a8a6785b292f46bc802d0b5ecc558706b9bd3c0245adb6b89d0f4`
  (совпадает с именем файла и с manifest до операции);
- `reference_assets.metadata.work_storage_key` утверждённого `shot_audio
  61b55fb1-515a-4e65-b1c4-4c27f9a534d0` по-прежнему указывает на него;
- в `QUARANTINE_ALLOWLIST` его нет; `PROTECTED_STORAGE_KEYS` содержит ровно этот
  ключ, попытка карантина отклоняется (`protected_storage_key`).

Утверждённый `shot_audio` и все `reference_assets` (50 строк, md5 `d82ce9cd…`)
не изменялись.

---

## 8. Пост-состояние и идемпотентность

`python -m app.cleanup --plan` после операций:

| Объект | Состояние |
|---|---|
| 7 artifacts | `artifact_not_found` ×7 (строк нет) |
| 4 workers | `status='retired'`, `blockers=[]`, `open_jobs=0` — повторный `--execute-workers` был бы no-op (`changed=[]`) |
| 2 файла | `file_not_found` ×2 |
| защищённый WAV | в `protected_storage_keys`, вне allowlist |

Приложение после изменений: `GET /health` → **200**; `workers.status` не читается
ни одним модулем `backend/app` и не отображается в UI (UI использует
`worker_online` из `GET /api/render-agent/status`, который строится по state-файлу
воркера, а не по таблице). `_register_worker` при следующем `claim`/`heartbeat`
вернёт запись в `status='active'`, поэтому `retired` — самоисцеляющееся состояние,
а не блокировка.

---

## 9. Rollback (если потребуется)

| Операция | Откат |
|---|---|
| artifacts DELETE | `INSERT` 7 строк из `rows/artifacts_candidates.json` (все поля, включая `id`, `created_at`, `metadata`), проверка `count(*) = 303`; контрольные значения — fingerprints §5 |
| workers UPDATE | `UPDATE workers SET status='active' WHERE id IN (4 UUID)`; исходные значения — `rows/workers_candidates.json` |
| карантин | `mv` обратно из `~/.mary-studio/quarantine/wp-cleanup-01-exec-20261105T154224` в `storage/`, сверка sha256 с `quarantine-index.json` |
| полный откат | `pg_restore` проверенного дампа `db/mary_studio.dump` (sha256 `b88f84ed…`) в новую БД; переключение приложения — отдельное решение владельца |

Все три операции независимы: откат любой из них не требует отката остальных.

---

## 10. Результаты тестов

```
$ cd backend && uv run pytest tests -q
332 passed, 2 warnings in 20.03s

$ uv run pytest tests -q
332 passed, 2 warnings in 19.71s
```

Тесты выполнены **после** очистки и работали только с `mary_studio_test`
(fail-closed guard WP-STABILIZE-02A). Рабочая БД при прогонах не менялась:
`audit_after.json` и `audit_after_tests.json` совпадают по всем 25 таблицам и по
`manifest_sha256` storage.

---

## 11. Риски и наблюдения

| ID | Наблюдение | Влияние | Статус |
|---|---|---|---|
| EX-01 | macOS может пересоздать `.DS_Store` в `storage/` | карантин не «навсегда» | ожидаемо, гигиеническая операция |
| EX-02 | `workers.status='retired'` — значение без `CHECK` | новый код может не знать значения | сейчас таблица не читается; `_register_worker` вернёт `active` при возврате воркера |
| EX-03 | 197 «вероятно тестовых» artifacts не тронуты | остаются в БД | вне области WP, решение владельца |
| EX-04 | `series_runs` `13c86ba0…` в статусе `paused` | не связано с очисткой | не трогали |
| EX-05 | backup-дамп снят до очистки и содержит 303 строки `artifacts` | это корректная точка отката на состояние «до» | актуально |
| EX-06 | `events` не получил записей об удалении | журнал не отражает техническую чистку | ожидаемо: операция вне API; факт зафиксирован отчётом и `rows/exec_*.json` |

Блокеров нет. Операции завершились штатно, предусловия выполнялись до самого
момента изменения данных.

---

## 12. Границы выполненного

- `DELETE`/`UPDATE` применялись только к 7 artifacts и 4 workers из allowlist;
- `TRUNCATE`, `DROP`, `CASCADE` не использовались;
- production migrations не запускались (`alembic check` — без новых операций);
- видеорендер не запускался;
- 197 вероятно тестовых artifacts, все shots, approvals, render attempts,
  reference assets и projects не изменялись;
- файлы storage не удалялись — только два `.DS_Store` перемещены в карантин;
- merge и push не выполнялись, backup-ветка не изменялась.

---

## 13. Следующие шаги

1. Владелец проверяет UI: список персонажей/шотов, `#/attempts`, `#/series` — данные
   не должны измениться; воркеры при следующем запуске снова станут `active`.
2. Решение по 197 «вероятно тестовым» artifacts — отдельный WP при необходимости.
3. Решение по зависшему `series_runs` `13c86ba0…` (`paused`) — отдельный WP.
4. Карантин можно очистить вручную после подтверждения, что `.DS_Store` не нужны:
   `~/.mary-studio/quarantine/wp-cleanup-01-exec-20261105T154224`.
5. Backup `wp-cleanup-01-exec/20261105T154123` хранить до подтверждения приёмки.
