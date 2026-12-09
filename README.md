# Mary Studio

Локальная студия AI-видео: очередь заданий с lease и воркерами, библиотека персонажей и референсов, рендер через ComfyUI, ревью попыток и монтаж — на одном Mac, без облака.

[![CI](https://github.com/santfather/Mary_guinny/actions/workflows/ci.yml/badge.svg)](https://github.com/santfather/Mary_guinny/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)
![Python 3.13](https://img.shields.io/badge/python-3.13-blue)
![Tests](https://img.shields.io/badge/tests-657%20passed-brightgreen)

**Статус: working MVP, только локально.** Работает: библиотека персонажей и
референсов, стартовый кадр, очередь и воркер LTX, ревью/утверждение попыток,
сборка ролика, бэкап и восстановление. **Не production:** независимый аудит дал
NO-GO для регулярного выпуска роликов — [отчёт об аудите](docs/REPORTS/WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md)
§16; что закрыто с тех пор — [DECISIONS](docs/DECISIONS.md) §4.25–4.27.

<details>
<summary><b>Скриншоты UI</b> (нажмите, чтобы развернуть)</summary>

| Обзор проекта | Шоты и ревью попыток |
|---|---|
| ![Обзор](docs/REPORTS/ui-redesign/final/overview.png) | ![Шоты](docs/REPORTS/ui-redesign/final/shots.png) |

| Сравнение двух попыток | Экспорт ролика |
|---|---|
| ![Попытки](docs/REPORTS/ui-redesign/final/attempts-compare.png) | ![Экспорт](docs/REPORTS/ui-redesign/final/exports.png) |

</details>

> Демо-GIF появятся в [`docs/demo/`](docs/demo/README.md): скрипт
> [`scripts/make_demo_gif.sh`](scripts/make_demo_gif.sh) готов (ffmpeg, два прохода
> палитры, автопроверка лимита 5 МБ), нужны исходные рендеры — их даёт автор.
> Полные ролики — в GitHub Releases (решение D-2), не в git.

## Быстрый старт

Нужны: macOS на Apple Silicon, PostgreSQL 16+, Python 3.13 (`uv`), Node 20+.
ComfyUI и веса моделей — только для реального рендера; для проверок не нужны.

```bash
# 1. зависимости
cd backend && uv sync && cd ../ui && npm install && cd ..

# 2. запустить сервисы backend :8000, frontend :5173 (ComfyUI :8188 — если установлен)
./mary.sh start

# 3. посмотреть состояние; полезно: ./mary.sh doctor
./mary.sh status

# 4. проверки без GPU: компиляция, backend-тесты, корневые тесты, UI-тесты, tsc
make verify
```

Проверено агентом 2026-12-09: `./mary.sh help`, `./mary.sh status` (PostgreSQL
`READY`, сервисы `STOPPED`), `make verify` → **637 проверок, EXIT=0**
([evidence](docs/evidence/hygiene.md)).

**[ПРОВЕРИТЬ] человеком в чистой папке:** полный запуск пяти команд и реальный
рендер требуют ComfyUI, весов LTX и Mac — в среде агента это не воспроизводилось.
Команда для проверки: `./mary.sh start && ./mary.sh monitor --once && ./mary.sh stop`.

## Архитектура

```mermaid
flowchart LR
    subgraph Mac["MacBook M3 · только 127.0.0.1"]
        UI["React UI<br/>:5173"]
        API["FastAPI<br/>:8000"]
        DB[("PostgreSQL<br/>:5432")]
        ST["storage/<br/>content-addressed"]
        W["LTX worker<br/>pull-модель"]
        C["ComfyUI<br/>:8188"]
    end
    UI -->|"X-Mary-Token / cookie"| API
    API --> DB
    API --> ST
    W -->|"claim · heartbeat · complete"| API
    W -->|"/prompt · /history · /view"| C
    C -->|"MP4"| W
    W -->|"upload + sha256"| API
```

- **Очередь в PostgreSQL, а не в Redis.** Захват задания — `FOR UPDATE SKIP LOCKED`
  с lease и heartbeat; истёкший lease переводит job в `lease_expired`, а не
  перезапускает вслепую.
- **Воркер тянет работу сам** (`claim`), входящих портов на Mac нет.
- **Артефакты content-addressed** (sha256), запись атомарная, в БД только
  относительные `storage_key`.
- **Неизменяемость контролируется триггерами БД**: approved-версии референсов и
  композиций не перезаписываются.
- **Память Mac защищена**: admission по свободной памяти и swap, проверка очереди
  ComfyUI перед claim, singleton-лок воркера, thermal-профили.

### Состояния задания

```mermaid
stateDiagram-v2
    [*] --> pending
    pending --> leased: claim (SKIP LOCKED)
    leased --> running: воркер начал рендер
    running --> completed: артефакт + sha256
    running --> failed: ошибка / cancelled_by_user
    running --> cancel_requested: POST cancel
    cancel_requested --> failed: воркер подтвердил остановку
    pending --> cancelled: cancel до начала
    retry_wait --> cancelled: cancel до начала
    failed --> retry_wait: retry (attempts < max)
    retry_wait --> pending: run_after истёк
    leased --> lease_expired: heartbeat пропал
    running --> lease_expired: воркер замолчал
    lease_expired --> retry_wait: retry (осиротевшая попытка закрывается)
    completed --> [*]
    cancelled --> [*]
```

Глобальный `/interrupt` ComfyUI при отмене **не** вызывается: текущий prompt
доигрывает, а новый блокируется проверкой `/queue` перед claim.

## Результаты

Каждое число ниже — со ссылкой на источник.

| Что | Значение | Источник |
|---|---|---|
| Автотесты | **657** (429 backend + 194 корневых + 34 UI), `make verify` → EXIT=0 | [evidence/hygiene.md](docs/evidence/hygiene.md), [RESUME_CLAIMS.md](docs/RESUME_CLAIMS.md) |
| CI | pytest backend и корня на сервисном PostgreSQL, `npm test`, `tsc`, build | [.github/workflows/ci.yml](.github/workflows/ci.yml) |
| Рендер профиля `safe` | 576×1024, **1062.5 с/шот** (24 шота серии «NLB-single») | [backend/app/presets.py](backend/app/presets.py) |
| Формат готового шота | 576×1024, 24 fps, 193 кадра, 8.04 с, h264 + aac | [PROJECT_STATUS_SUMMARY](docs/REPORTS/PROJECT_STATUS_SUMMARY.md) |
| Сравнение видеомоделей (LTX-2.3 / LTX-2.5 / Kandinsky) | **ждёт прогона** — скрипт и рубрика готовы | [docs/evidence/model-comparison.md](docs/evidence/model-comparison.md) |

Чего здесь **нет** и почему: сравнения моделей (LTX-2.3 / LTX-2.5 / Kandinsky) и
метрик стабильности лица — это пакет WP-POLISH-M3, прогоны делает человек на Mac,
поэтому выдуманных процентов тут не будет.

## Ограничения и известные проблемы

- **Память.** Полный рендер 1080×1920 на 18 ГБ unified memory останавливался по
  памяти; рабочее разрешение — 576×1024 ([DECISIONS](docs/DECISIONS.md) §4.5).
  Один тяжёлый рендер за раз.
- **Дрейф лиц между шотами** — открытая проблема. Метрики стыка считаются
  (`backend/app/continuation_metrics.py`), решение архитектуры не принято.
- **Только локальный запуск.** Мультипользовательского режима, ролей и удалённого
  доступа нет.
- **GPU не проверяется в CI.** ComfyUI, LTX и веса в CI не запускаются: зелёный
  бейдж означает CPU-проверки, а не «рендер работает».
- **Production: NO-GO.** Не хватает автоматизации бэкапов, 30 fps экспорта и
  полной приёмки на железе — §16 отчёта об аудите.

## Лицензии

- **Код** — MIT, см. [`LICENSE`](LICENSE).
- **Веса моделей** (LTX-2.x, FLUX.2 klein, Kandinsky, gemma3:4b, Rhubarb) — свои
  условия, часть ограничивает коммерческое использование. Реестр с источниками,
  датой проверки и статусом — [`docs/LICENSES_MODELS.md`](docs/LICENSES_MODELS.md).
- **Изображения персонажей** в `docs/cats/` — собственные файлы автора, не
  сторонние датасеты.

## Документация

| Документ | Что внутри |
|---|---|
| [docs/REPORTS/PROJECT_STATUS_SUMMARY.md](docs/REPORTS/PROJECT_STATUS_SUMMARY.md) | актуальное состояние: что работает, что нет |
| [docs/DECISIONS.md](docs/DECISIONS.md) | утверждённые решения по схеме, API и поведению |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | исходный baseline v1.3 (+ §14 — правила для агентов) |
| [docs/evidence/hygiene.md](docs/evidence/hygiene.md) | H1/H2/H3/H10: секреты, личные данные, большие файлы — с командами |
| [docs/RESUME_CLAIMS.md](docs/RESUME_CLAIMS.md) | сверка утверждений резюме с фактическими числами |
| [docs/BRANCHES.md](docs/BRANCHES.md) | ветви и worktree: что оставить, что закрыть |
| [docs/demo/README.md](docs/demo/README.md) | демо-GIF: правила, имена, как собрать и где лежат полные ролики |
| [AGENTS.md](AGENTS.md) | правила работы в репозитории (один WP за раз, запреты) |

## Legacy: исходный CLI-пайплайн

До Mary Studio проект был набором CLI-команд: сценарий через Ollama, референсы
персонажей, черновики сцен через ComfyUI, сборка mp4. Этот слой **не удалён и
работает**, но актуальным продуктом не является. Полное описание — в
[`docs/LEGACY_CLI.md`](docs/LEGACY_CLI.md): структура каталогов, этапы пайплайна,
формат сценария, зависимости, настройка `.env`.

```bash
python main.py init                    # структура папок
python main.py status                  # статус этапов
python main.py run --phase local       # локальная фаза пайплайна
python main.py run --stage script      # один этап
```

Команду `python main.py --help` агент проверял: подкоманды `init`, `run`, `status`,
`stages`, `comfy` есть, `run` принимает `--phase {local,cloud,full}` и
`--stage {script,…,assembly}`.
