# Ветки и worktree Mary Studio — инвентаризация

> **Снимок:** 2026-12-09, база `main` = `5f53b44`. Пакет WP-POLISH-M1, пункт M1.5
> плана `docs/PORTFOLIO_POLISH_PLAN.md`.
> **Статус документа:** инвентаризация + предложение. Ветки **не удалялись** и не
> переименовывались — закрывает человек (правило §1.7 плана: удаление только с одобрения).

## Итог

- Локальных ветвей: **28**. Из них **25 полностью влиты в `main`** (`ahead 0`).
- Не влиты и содержат работу: **2** — `wp-default-480p` (+1 коммит) и
  `wp-staged-run-edit-01` (+12 коммитов, −4 от `main`).
- На `origin` опубликована **только `main`**: `git branch -r` → `origin/main`.
  То есть worktree-ветки существуют только локально, рекрутёр их не увидит.
- Stash: 0 записей.

## Worktree

| Каталог | Ветка | HEAD | Статус |
|---|---|---|---|
| `~/Projects/Mary_Guiness` | `main` → сейчас `wp-polish-m1-hygiene` | `5f53b44` | основной |
| `~/Projects/Mary_Guiness-480p` | `wp-default-480p` | `6fcffb1` | +1 коммит к `main`, не влит |
| `~/Projects/Mary_Guiness-staged` | `wp-staged-run-edit-01` | `c1c2e9e` | +12 / −4 к `main`, не влит |

Это не отдельные клоны, а `git worktree`: `.git` там — файл-указатель на основной
репозиторий, история общая, ветки общие.

## Не влитые ветки: что в них

### `wp-default-480p` (1 коммит, 2026-12-09)

```
6fcffb1 feat(worker): база 480p по умолчанию — видео ≤480×864, декод без креста, bf16 (§4.37)
```

Изменение поведения воркера (профиль рендера по умолчанию) и ссылка на §4.37 в
`docs/DECISIONS.md`. Решение о слиянии — за человеком: это влияет на качество и время
рендера, то есть на то, что README будет называть «режимом по умолчанию».

### `wp-staged-run-edit-01` (12 коммитов, 2026-12-07…09)

Поэтапный прогон серии («сначала все кадры»), телеметрия по этапам, release памяти
ComfyUI перед кадрами FLUX, сторона кадра и правило 180°, экспорт XML (xmeml v5) для
DaVinci, отчёты A/B. Ветка **отстала от `main` на 4 коммита** — при слиянии нужен
rebase/merge и прогон `make verify`, то есть это отдельный WP, а не уборка.

## Предложение (закрывает человек)

| Ветка | Предложение | Почему |
|---|---|---|
| 25 влитых (см. список ниже) | **закрыть** (`git branch -d`) | Их работа уже в `main`; каждая лишняя ветка — шум в `git branch` и в GitHub UI после push |
| `wp-default-480p` | **решить**: влить или закрыть | 1 коммит; если 480p не нужен по умолчанию — закрыть без слияния |
| `wp-staged-run-edit-01` | **сохранить**, оформить как WP с отчётом и слиянием | 12 коммитов живой функциональности, терять нельзя |
| `wp-polish-m1-hygiene` (эта) | влить после ревью | Работа этого пакета |

### Список влитых ветвей (кандидаты на закрытие)

`backup/wp-stabilize-01-2026-11-05`, `claude/project-thread-3mdcct`,
`claude/project-thread-7phr9d`, `claude/project-thread-g1x92y`,
`claude/project-thread-i9q5w2`, `claude/project-thread-x03msn`, `docs/cleanup-2026-12`,
`feature/wp-ltx-accel-06`, `feature/wp-ltx-compute-05`, `feature/wp-ltx-exec-03`,
`feature/wp-ltx-fast-01`, `feature/wp-ltx-mem-02`, `feature/wp-ltx-production-08`,
`feature/wp-ltx-upstream-04`, `fix/wp-stabilize-02-test-isolation`,
`wp-00a-ltx-i2v-poc`, `wp-00c-fix-character-refs-test`, `wp-01-backend-core`,
`wp-02-character-library`, `wp-03-storage-import`, `wp-04-character-library-ui`,
`wp-05-composition-keyframe`, `wp-hygiene-01`, `wp-m0-maestro-audit`.

Пять ветвей `claude/project-thread-*` — следы облачных сессий; в них нет ничего, чего
нет в `main`.

## Как проверить и как закрыть (команды для человека)

```bash
cd ~/Projects/Mary_Guiness
git worktree list                      # 3 worktree
git branch -r                          # только origin/main
git for-each-ref --format='%(refname:short) %(committerdate:short)' refs/heads/

# закрыть одну гарантированно влитую ветку (безопасно: -d откажется, если не влита)
git branch -d wp-01-backend-core

# закрыть разом все влитые, кроме текущей и двух незакрытых
git branch --merged main \
  | grep -vE '^\*|main|wp-default-480p|wp-staged-run-edit-01' \
  | xargs -n1 git branch -d
```

`git branch -d` (с маленькой `d`) отказывается удалять невлитые ветки — это защита от
случайной потери `wp-staged-run-edit-01`.

## Открытые вопросы к человеку

1. `wp-default-480p`: вливать (480p становится поведением по умолчанию) или закрыть?
2. `wp-staged-run-edit-01`: отдельный WP сейчас или после публикации портфолио? Ветка
   отстала от `main` на 4 коммита.
3. Публиковать ли worktree-ветки на `origin`? Сейчас на GitHub только `main`; для
   рекрутёра это скорее плюс (чистая история), но работа в `wp-staged-run-edit-01`
   видна только локально.
