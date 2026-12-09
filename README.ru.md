# Mary Studio

[![CI](https://github.com/santfather/Mary_guinny/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/santfather/Mary_guinny/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)
![React 19](https://img.shields.io/badge/react-19-61DAFB?logo=react&logoColor=black)
![Apple Silicon](https://img.shields.io/badge/runs%20on-Apple%20Silicon-black?logo=apple)

**Локальная AI-видеостудия для производства коротких анимационных серий на одном MacBook.**
Персонажи, раскадровка, очередь рендера, ревью дублей и финальная сборка в одном
веб-приложении. Видео генерируется прямо на устройстве моделью LTX-2.3 (MLX) через ComfyUI,
облачные GPU не нужны.

[English version](README.md)

Студия создавалась для шоу про бирманского кота Гиннесса и его хозяйку Марию, а теперь
используется и для других серий, например *The Nine Lives Band* про кошачью рок-группу.

![Обзор проекта](docs/REPORTS/ui-redesign/final/overview.png)

| Ревью дублей и сравнение рядом | Карточка шота |
|---|---|
| ![Дубли](docs/REPORTS/ui-redesign/final/attempts-compare.png) | ![Шот](docs/REPORTS/ui-redesign/final/shot.png) |
| **План по песне** | **Очередь рендера** |
| ![План](docs/REPORTS/ui-redesign/final/plan.png) | ![Очередь](docs/REPORTS/ui-redesign/final/jobs.png) |

## Возможности

- **Производственный конвейер.** Проект → персонажи → раскадровка → стартовый кадр →
  render job → дубли → ревью (утвердить или отклонить) → сборка и экспорт 1080×1920.
- **Библиотека персонажей.** Референсы, голоса, наборы визем, локации и предметы;
  content-addressed хранилище и провенанс каждого артефакта.
- **Стартовый кадр по референсам.** FLUX.2 klein (mflux) собирает кадр из 2–5 референсов
  персонажей и локаций.
- **Image-to-video и audio-to-video.** LTX-2.3 MLX рендерит шот из утверждённого
  стартового кадра или под звуковую дорожку проекта (a2v).
- **Надёжная очередь.** Очередь job в PostgreSQL с lease, heartbeat, reaper, отменой и
  повтором; восстановление prompt'а ComfyUI после перезапуска воркера.
- **Планирование с учётом железа.** Перед каждым рендером термо- и memory-гейт проверяет
  тепловое состояние macOS, питание и давление на swap, чтобы длинный прогон серии не
  перегревал ноутбук и не уводил его в swap.
- **Прогоны серий.** Последовательный рендер серии с паузой, продолжением, остановкой
  после текущего шота и отменой; неготовые шоты пропускаются с указанием причины.
- **Быстрая генерация**, продолжение с последнего кадра, план по песне и живой монитор
  прогресса рендера в терминале (`./mary.sh monitor`).

## Архитектура

```mermaid
flowchart LR
    UI["React 19 + Vite UI"] -->|REST, API-токен| API["FastAPI backend"]
    API --> DB[("PostgreSQL<br/>метаданные + очередь job")]
    API --> BLOB[("Content-addressed<br/>хранилище блобов")]
    W["Воркер рендера"] -->|"/api/worker/*<br/>claim, heartbeat, upload"| API
    W --> GATE["Термо- и memory-гейт"]
    W -->|"/prompt, /history"| COMFY["ComfyUI<br/>LTX-2.3 MLX (Metal)"]
    W -->|подпроцесс| FLUX["FLUX.2 klein<br/>(mflux)"]
```

Управляющий слой (API, база, UI) отделён от GPU-слоя (ComfyUI и MLX-модели). С GPU
работает только воркер: одна GPU-job за раз, проверка каждого результата через `ffprobe`
и метрики рендера по каждой job. Все контракты зафиксированы решениями в
[docs/DECISIONS.md](docs/DECISIONS.md).

## Стек

| Слой | Технологии |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy 2, Alembic (12 миграций), Pydantic Settings, uv |
| База | PostgreSQL 16, она же очередь job |
| Frontend | React 19, TypeScript, Vite 7, Playwright для браузерных E2E |
| Видео | LTX-2.3 distilled (MLX, Q4) в ComfyUI; FLUX.2 klein 4B через mflux; ffmpeg |
| Платформа | macOS на Apple Silicon (разработка на M3 Pro, 18 ГБ unified memory) |
| Качество | GitHub Actions CI с Postgres, около 600 тестов (backend, воркер, UI), строгий typecheck TS |

## Работа над производительностью

Главная инженерная задача — уместить большую видеомодель в 18 ГБ unified memory. Работа
шла серией пакетов-бенчмарков (WP-LTX-*), у каждого есть отчёт, рекомендации и сырые
данные в CSV в [docs/REPORTS](docs/REPORTS).

| Конфигурация (97 кадров, 576×1024) | Время | Итог |
|---|---:|---|
| FP32, low-RAM 8+3 шага (прежний дефолт) | ~425 с | База |
| **BF16 в attention и FFN (текущий дефолт)** | **~326–361 с** | На 15–17% быстрее, принято после A/B-просмотра |
| FP16 | 578 с, +4,5 ГБ swap | Отклонено |
| Fast 8+2 шага | 330 с | Отклонено по качеству |

## Быстрый старт

Нужно: macOS на Apple Silicon, Python 3.13, [uv](https://docs.astral.sh/uv/), Node.js,
PostgreSQL 16, ffmpeg и локальный ComfyUI с нодами LTX-2.3 MLX.

```bash
# Backend
cd backend && uv sync && .venv/bin/python -m alembic upgrade head && cd ..

# UI
cd ui && npm install && cd ..

# Проверить окружение и запустить backend (:8000), UI (:5173) и ComfyUI (:8188)
./mary.sh doctor
./mary.sh start

# В другом терминале: воркер берёт по одной render job
backend/.venv/bin/python worker/ltx_worker.py --token "$MARY_WORKER_TOKEN"
```

Настройки читаются из переменных окружения `MARY_*` (см. `backend/app/config.py`). Полное
руководство по эксплуатации (монитор, импорт серии, воркер, прогоны серий) —
[docs/RUNNING.md](docs/RUNNING.md).

## Тесты

```bash
make verify   # компиляция + тесты backend, root и UI + typecheck TypeScript
```

Проверки идут только на CPU: GPU, ComfyUI и рабочая база не нужны. Тесты backend пишут
только в отдельную базу `mary_studio_test`, а guard проверяет, что рабочая база не
изменилась. CI запускает те же проверки на каждом pull request.

## Структура репозитория

```
backend/            FastAPI-приложение, миграции Alembic, тесты backend
ui/                 SPA на React + TypeScript, unit- и Playwright-тесты
worker/             LTX-воркер, кадры FLUX, a2v, термо- и memory-гейт, метрики
pipeline/           ComfyUI-адаптер для воркера и исходный CLI-пайплайн
comfyui-workflows/  шаблоны графов ComfyUI (API-формат)
flux/               изолированное окружение mflux для кадров FLUX.2
scripts/            runtime-патч нод LTX MLX, helper теплового состояния macOS
tests/              тесты воркера и пайплайна
docs/               архитектура, решения, отчёты, бенчмарки
mary.sh             менеджер сервисов: doctor, start, stop, logs, живой монитор
```

Крупные ассеты (рендеры, референсы, веса моделей, рантайм ComfyUI) хранятся вне Git, в
`storage/` и `runtime/`.

## Документация

- [docs/README.md](docs/README.md) — карта всей документации
- [docs/REPORTS/PROJECT_STATUS_SUMMARY.md](docs/REPORTS/PROJECT_STATUS_SUMMARY.md) — текущее состояние
- [docs/DECISIONS.md](docs/DECISIONS.md) — утверждённые решения, источник правды для API и поведения
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — исходный архитектурный baseline
- [docs/LEGACY_CLI.md](docs/LEGACY_CLI.md) — первая версия проекта, CLI-пайплайн (`main.py`)
- [AGENTS.md](AGENTS.md) — правила работы для людей и ИИ-агентов (один пакет за раз, отчёты, согласования)

Проект разрабатывается с ИИ-агентами по правилам AGENTS.md: каждое изменение — это
нумерованный пакет работ с письменным отчётом, а каждое решение, меняющее поведение,
утверждает человек и записывает в DECISIONS.md.

## Лицензия

Код этого репозитория распространяется под лицензией [MIT](LICENSE).

Веса моделей и сторонние компоненты (ComfyUI, LTX-2.3 и его MLX-сборки, FLUX.2, custom
nodes, ffmpeg, Rhubarb, модели Ollama) в MIT не входят и используются на условиях их
собственных лицензий.
