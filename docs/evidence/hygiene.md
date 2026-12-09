# Evidence — гигиена репозитория (H1–H3, H10)

> **Пакет:** WP-POLISH-M1 (план `docs/PORTFOLIO_POLISH_PLAN.md`, §3 H1–H10).
> **Когда:** 2026-12-09T12:46Z.
> **Где:** MacBook Pro, Apple M3 Pro, 18 ГБ RAM, macOS 27.2.1 (build 26B131), Python 3.13.1.
> **База:** ветка `main`, commit `5f53b44` (Merge PR #3), работа — ветка `wp-polish-m1-hygiene`.
> **Инструменты:** gitleaks 8.30.1 (darwin/arm64, sha256 бинарника сверен с `gitleaks_8.30.1_checksums.txt`).

Все команды ниже выполнены в корне репозитория (в тексте он обозначен `<repo>`;
абсолютный путь с именем пользователя в репозитории не хранится — см. H2).

---

## H1. Секреты

**Итог: не найдено.** Ни в истории git, ни в текущем дереве.

### История (все refs, 104 коммита)

```console
$ gitleaks git . --log-opts="--all" --redact --no-banner --exit-code 0 -f json -r <report>.json
1:44PM INF 104 commits scanned.
1:44PM INF scanned ~5956701 bytes (5.96 MB) in 1.27s
1:44PM INF no leaks found
$ jq 'length' <report>.json
0
```

### Дерево (ровно то, что лежит в git, 552 файла)

`gitleaks dir` по рабочему каталогу непригоден: он уходит в `.venv/`, `runtime/` (~2.3 ГБ
ComfyUI) и `ui/node_modules/`. Поэтому сканировался экспорт HEAD:

```console
$ git archive HEAD | tar -x -C <tmp>
$ find <tmp> -type f | wc -l
552
$ gitleaks dir <tmp> --redact --no-banner --exit-code 0 -f json -r <report>.json
1:46PM INF scanned ~5268895 bytes (5.27 MB) in 150ms
1:46PM INF no leaks found
$ jq 'length' <report>.json
0
```

### Незакоммиченные файлы

4 файла в рабочем дереве на момент проверки не входят в HEAD (правки другой сессии):
`docs/CODE_HEALTH_PLAN.md`, `docs/README.md`, `docs/UNIFICATION_PLAN.md`,
`docs/STAGED_RUN_AND_EDIT_EXPORT_PLAN.md`. Они просканированы отдельно:

```console
$ gitleaks dir <tmp-with-4-files> --redact --no-banner --exit-code 0 -f json -r <report>.json
1:46PM INF scanned ~107761 bytes (107.76 KB) in 14ms
1:46PM INF no leaks found
```

**Найдено при этом (не секрет, но личные данные):** в незакоммиченном
`docs/STAGED_RUN_AND_EDIT_EXPORT_PLAN.md:5` есть абсолютный путь
`/Users/<имя-пользователя>/Projects/Mary_Guiness`. Файл чужой незавершённой работы —
не правился; перед коммитом его нужно деперсонализировать (та же замена, что в H2).

### Что проверено дополнительно и признано чистым

- `.env` в репозиторий не попадает: `.gitignore:2`, в индексе только `.env.example`.
- `.env.example` (корень) — все ключи пустые; `backend/.env.example` — `MARY_API_TOKEN`,
  `MARY_WORKER_TOKEN`, `MARY_RHUBARB_SHA256` пустые, `MARY_DATABASE_URL` — localhost.
- `mary.sh:35-71` токены генерирует `secrets.token_urlsafe(32)` в `~/.mary-studio/*-token`
  с `umask 077`; значений в репозитории нет.
- `.github/workflows/ci.yml:28` `POSTGRES_PASSWORD: mary` — пароль одноразовой
  CI-сервисной БД внутри контейнера, не секрет.
- В истории git файл `.env` никогда не добавлялся: `git log --all --diff-filter=A` даёт
  только `.env.example`.

---

## H2. Личные данные в дереве

**Итог: 0 совпадений по имени пользователя и абсолютным домашним путям после правки.**

### Было (до правки, `git grep -ic`)

| Файл | Строк | Что было |
|---|---|---|
| `docs/REPORTS/WP_LTX_FAST_01_BENCHMARKS.csv` | 11 | `/Users/<user>/Projects/Mary_Guiness/runtime/...` в колонке `output` |
| `pipeline/comfyui/generator.py` | 1 | хардкод `Path("/Users/<user>/Projects/RETRO_LINUX_TERMINAL_GAME/ComfyUI")` |
| `docs/REPORTS/WP_RENDER_SAFETY_01_REPORT.md` | 3 | локальное имя пользователя (`uid 501 <user>`, `501:<user>`) |
| `docs/REPORTS/WP_ACCEPTANCE_01_REPORT.md` | 1 | роль PostgreSQL `<user>` |
| `docs/REPORTS/WP_CLEANUP_01_EXEC_REPORT.md` | 1 | пользователь БД `<user>` |
| `docs/REPORTS/WP_CLEANUP_01_REPORT.md` | 1 | пользователь БД `<user>` |
| `docs/REPORTS/WP_STABILIZE_02_REPORT.md` | 1 | владелец файла `<user>` |
| **Итого** | **19 строк / 7 файлов** | |

### После правки

```console
$ git grep -in "$(id -un)" -- . | wc -l
0
$ git grep -nI -E "/Users/|/home/" -- .
docs/REPORTS/WP_STABILIZE_01_REPORT.md:140:| `files/runtime/ltx-worker-state.json`, `files/home/ltx-worker-state.json` | state воркера | 2 Б каждый |
```

Единственное совпадение по `/home/` — относительный путь внутри списка файлов
(`files/home/ltx-worker-state.json`), домашний каталог он не раскрывает. Ложное
срабатывание, оставлено как есть.

Проверка включает сам этот файл evidence: первый вариант доказательства цитировал
команды с абсолютным путём и тем самым снова вносил имя пользователя в дерево. Сейчас
все команды в документе записаны через `<repo>` и `$(id -un)`, повторный
`git grep -in "$(id -un)" -- .` → `0`.

### Как заменено

- CSV: `/Users/<user>/Projects/Mary_Guiness/` → `<repo>/`. **Числа, метрики и run_id
  не менялись** — правка только в колонке `output` (11 строк, diff показывает 11 замен).
- `pipeline/comfyui/generator.py`: `Path("~/Projects/RETRO_LINUX_TERMINAL_GAME/ComfyUI").expanduser()`.
  Поведение на этой машине сохранено, `COMFYUI_ROOT` в `.env` остаётся основным способом
  задать путь; риск уже был зафиксирован в `docs/AUDITS/OPEN_RISKS.md:117`.
- Отчёты: локальное имя пользователя → `<local-user>`; смысл строк сохранён
  (`uid 501 <local-user>`, роль БД, владелец файла).

### Проверки на прочие категории H2 (после правки)

```console
$ git grep -nI -E "[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}" -- . | grep -v "@github.com\|@users.noreply\|@example"
(пусто)
$ git grep -nI -E "\b(10\.[0-9]+\.[0-9]+\.[0-9]+|192\.168\.[0-9]+\.[0-9]+|172\.(1[6-9]|2[0-9]|3[01])\.[0-9]+\.[0-9]+)\b" -- .
(пусто)
$ git grep -nI -E "(\+ ?(48|7|380|1)[0-9 ()-]{8,})|(tel:)|(\bтелефон)" -- .
(пусто)
```

Адреса `@github.com` — это git-remote и ссылки на PR, не личный e-mail. Телефонных
номеров, внутренних IP и имён клиентов нет. Имена персонажей проекта (Гиннесс, Мария) —
вымышленные.

---

## H3. Лицензии

- Код: **MIT**, `LICENSE` (Copyright (c) 2026 santfather), файл в индексе git.
  План ошибочно считал, что LICENSE отсутствует.
- Веса моделей (LTX-2.3, FLUX.2 klein, VLM и т.д.): реестр `docs/LICENSES_MODELS.md`
  **в этом пакете не создавался** — по плану он относится к WP-POLISH-M2. В README
  ссылки на лицензионный раздел пока нет. Открытого вопроса здесь нет, кроме D-1,
  который для Mary уже закрыт (MIT).

---

## H10. Большие файлы

**Итог: в истории нет ни одного blob > 5 МБ.**

```console
$ git ls-files -z | xargs -0 ls -l | awk '$5>5242880' | wc -l
0
$ git ls-files -z | xargs -0 ls -l | sort -k5 -rn | head -3
2.49 MB  docs/cats/Feline ...
2.41 MB  docs/cats/Brown ...
2.19 MB  docs/cats/Regal ...
$ git rev-list --objects --all | git cat-file --batch-check='%(objecttype) %(objectname) %(objectsize) %(rest)' \
    | awk '$1=="blob" && $3>5242880' | wc -l
0
```

Самый большой файл в git — PNG 2.49 МБ (кадры для viseme). Видео и аудио в git
отсутствуют: `episodes/**/*.mp4`, `exports/*`, `export/` в `.gitignore`. Демо-ассеты
(видео/GIF) — отдельный пакет WP-POLISH-M5 и решение D-2 (Releases).

---

## Проверки пакета (не гигиена, но требование «готово когда»)

```console
$ cd <repo> && make verify
cd backend && .venv/bin/python -m pytest -q
429 passed, 1 warning in 46.70s

.venv/bin/python -m pytest tests -q
186 passed in 2.82s          # 174 было + 12 тестов скрипта сравнения моделей (WP-M3)

cd ui && npm test
ℹ tests 34   ℹ pass 34   ℹ fail 0   ℹ skipped 0

cd ui && npx tsc --noEmit
EXIT=0
```

Итого автоматических проверок: 429 + 186 + 34 = **649**, все зелёные (первый прогон
дал 637 — 174 корневых теста; +12 добавлено в WP-M3).

Критерий «без токена worker API выключен» уже покрыт существующими тестами:

```console
$ cd backend && .venv/bin/python -m pytest -q \
    "tests/test_queue.py::test_worker_token_is_required" \
    "tests/test_auth.py::test_weak_or_shared_tokens_are_rejected"
2 passed, 1 warning in 0.60s
```

`test_worker_token_is_required` проверяет 503 при пустом `worker_token`;
`test_weak_or_shared_tokens_are_rejected` — что `change-me`, токен короче 16 символов
и совпадение api/worker-токенов роняют создание приложения. Новые тесты не добавлялись:
поведение уже реализовано в DECISIONS §4.25 и покрыто.

## Как воспроизвести

```bash
cd <repo>
gitleaks git . --log-opts="--all" --redact --no-banner        # история
git archive HEAD | tar -x -C /tmp/mary-head && \
  gitleaks dir /tmp/mary-head --redact --no-banner            # дерево HEAD
git grep -in "$(id -un)" -- .                                # H2
git ls-files -z | xargs -0 ls -l | awk '$5>5242880'           # H10
```

Бинарник gitleaks в этом окружении установлен не через Homebrew (brew не может писать
в `/opt/homebrew` вне разрешённого каталога рабочей области), а как локальная копия
`~/.tools/gitleaks/gitleaks` с проверенной контрольной суммой релиза v8.30.1.
На машине без этого ограничения: `brew install gitleaks`.
