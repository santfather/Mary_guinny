# Ветки и worktree Mary Studio

> **Снимок:** 2026-12-26, код `307354a`. Прошлый снимок (2026-12-09) — в git-истории файла.
> Это инвентаризация и предложение: ветки не удалялись и не сливались, решает человек.

## Итог

- Вся рабочая линия — `307354a`: на 40 коммитов впереди локальной `main` (`5f53b44`), отставания нет.
  Поверх неё обновлена документация в ветке `claude/project-thread-5uoshe`. Линия не запушена.
- На GitHub `origin/main` ушёл вперёд локальной `main` на 2 коммита: `91e109a` (витрина README и
  уборка корня) и `12851cd` (слияние PR 4). Там же есть ветка `chore/repo-showcase`.
- Своя работа, которой нет в рабочей линии, осталась в двух ветках: `wp-staged-run-edit-01` и
  `wp-default-480p`.

## Слияние с GitHub

Пробное слияние `307354a` с `origin/main` (`git merge-tree`, без изменений в репозитории) даёт
конфликты в пяти файлах: `README.md`, `docs/LEGACY_CLI.md`, `docs/RUNNING.md`,
`docs/REPORTS/WP_LTX_FAST_01_BENCHMARKS.csv`, `pipeline/comfyui/generator.py`.

Обновлённая документация уже взяла за основу опубликованную структуру (`README.ru.md`,
`docs/SCENARIO.md`, `docs/archive/AI_Tools_Analysis.md`), поэтому для README и RUNNING при слиянии
нужна версия из рабочей линии.

## Worktree

| Каталог | Ветка | HEAD |
|---|---|---|
| `Mary_Guiness` | `claude/project-thread-5uoshe` | рабочая линия и документация |
| `Mary_Guiness-480p` | `wp-default-480p` | `6fcffb1` |
| `Mary_Guiness-staged` | `wp-staged-run-edit-01` | `c1c2e9e` |

## Не влито в рабочую линию

| Ветка | Своих коммитов | Что внутри | Предложение |
|---|---:|---|---|
| `wp-staged-run-edit-01` | 12 | Поэтапный прогон серии, телеметрия по этапам, правило 180°, экспорт XML для DaVinci | Сохранить, перенести отдельным пакетом |
| `wp-default-480p` | 1 | Рендер 480p по умолчанию для LTX-2.3 | Скорее закрыть: основная модель сменилась, номер решения §4.37 уже занят |
| `wp-clip-export-01` | 3 | Горизонтальный экспорт, звуковые эффекты, импорт дубля | Можно закрыть: те же правки уже в рабочей линии (`git cherry` подтвердил) |
| `wp-polish-resume-claims` | 1 | Сверка чисел резюме | Можно закрыть: то же самое |

## Влито в рабочую линию, но не в `main`

`claude/project-thread-34gy9o`, `-mlp3f0`, `-pwxrxu`, `-u9a454`, `wp-anarchist-clip-01`,
`wp-direction-depth-01`, `wp-ltx-prompt-cache-01`, `wp-polish-m1-hygiene`, `wp-polish-m2-readme`.
Их можно закрыть после слияния рабочей линии с `main`.

## Полностью влито в `main` (можно закрыть)

`backup/wp-stabilize-01-2026-11-05`, `claude/project-thread-3mdcct`, `-7phr9d`, `-g1x92y`,
`-i9q5w2`, `-x03msn`, `docs/cleanup-2026-12`, `feature/wp-ltx-accel-06`, `-compute-05`, `-exec-03`,
`-fast-01`, `-mem-02`, `-production-08`, `-upstream-04`, `fix/wp-stabilize-02-test-isolation`,
`wp-00a-ltx-i2v-poc`, `wp-00c-fix-character-refs-test`, `wp-01-backend-core`,
`wp-02-character-library`, `wp-03-storage-import`, `wp-04-character-library-ui`,
`wp-05-composition-keyframe`, `wp-hygiene-01`, `wp-m0-maestro-audit`.

## Как проверить

```bash
git worktree list
git branch --no-merged claude/project-thread-5uoshe   # что ещё не влито
git branch -d <ветка>                                  # -d откажется удалять невлитую
```
