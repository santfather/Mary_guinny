# Mary Studio

[![CI](https://github.com/santfather/Mary_guinny/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/santfather/Mary_guinny/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)
![Python 3.13](https://img.shields.io/badge/python-3.13-3776AB?logo=python&logoColor=white)
![React 19](https://img.shields.io/badge/react-19-61DAFB?logo=react&logoColor=black)
![Apple Silicon](https://img.shields.io/badge/runs%20on-Apple%20Silicon-black?logo=apple)

**Локальная AI-видеостудия для производства коротких анимационных серий на одном MacBook.**
Персонажи, раскадровка, 3D-черновики, очередь рендера, ревью дублей и финальная сборка в
одном веб-приложении. Видео генерируется прямо на устройстве моделью LTX-2.5 (MLX), облачные
GPU не нужны.

[English version](README.md)

Студия создавалась для шоу про бирманского кота Гиннесса и его хозяйку Марию, а теперь
используется и для других серий, например *The Nine Lives Band* про кошачью рок-группу.

**Статус (декабрь 2026): рабочий локальный MVP для одного пользователя, не production-сервис.**
Что не работает и что не проверено, написано в разделе [Ограничения](#ограничения).

![Обзор проекта](docs/REPORTS/ui-redesign/final/overview.png)

| Ревью дублей и сравнение рядом | Карточка шота |
|---|---|
| ![Дубли](docs/REPORTS/ui-redesign/final/attempts-compare.png) | ![Шот](docs/REPORTS/ui-redesign/final/shot.png) |
| **План по песне** | **Очередь рендера** |
| ![План](docs/REPORTS/ui-redesign/final/plan.png) | ![Очередь](docs/REPORTS/ui-redesign/final/jobs.png) |

## Возможности

- **Производственный конвейер.** Проект → персонажи → раскадровка → стартовый кадр →
  render job → дубли → ревью (утвердить или отклонить) → сборка и экспорт.
- **Библиотека персонажей.** Референсы, голоса, наборы визем, локации и предметы;
  content-addressed хранилище и провенанс каждого артефакта.
- **Ключевые кадры по референсам.** FLUX 3 Klein (mflux) собирает стартовый кадр из 1–5
  референсов персонажей и локаций. Может нарисовать и конечный кадр: с ним лица держатся до
  конца шота.
- **3D-черновики в Blender.** Шот ставится болванками: камера, люди, звери, предметы. LTX идёт
  по глубине черновика, поэтому расстановка и движение камеры заданы явно.
- **Каталог движений.** Бесплатные открытые анимации (люди, кошка, собака, волк, орёл, голубь)
  подбираются по промту шота. Движение чужого вида не подставляется.
- **Сверка движения.** Apple Vision сравнивает позы в готовом дубле с черновиком Blender.
- **Image-to-video и audio-to-video.** LTX-2.5 рендерит шот из утверждённого стартового кадра
  или под звуковую дорожку проекта (a2v). LTX-2.3 через ComfyUI оставлена запасным путём.
- **Надёжная очередь.** Очередь job в PostgreSQL с lease, heartbeat, reaper, отменой и
  повтором; восстановление prompt'а ComfyUI после перезапуска воркера.
- **Планирование с учётом железа.** Перед каждым рендером термо- и memory-гейт проверяет
  тепловое состояние macOS, питание и давление на swap, чтобы длинный прогон серии не
  перегревал ноутбук и не уводил его в swap.
- **Прогоны серий.** Последовательный рендер серии с паузой, продолжением, остановкой
  после текущего шота и отменой; неготовые шоты пропускаются с указанием причины.
- **Экспорт.** Вертикальный или горизонтальный кадр, покадрово точная обрезка, резка в долю по
  EDL, одна звуковая дорожка на весь ролик и звуковые эффекты.
- **Быстрая генерация**, продолжение с последнего кадра, план по песне и живой монитор
  прогресса рендера в терминале (`./mary.sh monitor`).

## Архитектура

```mermaid
flowchart LR
    UI["React 19 + Vite UI"] -->|REST, API-токен| API["FastAPI backend"]
    API --> DB[("PostgreSQL<br/>метаданные + очередь job")]
    API --> BLOB[("Content-addressed<br/>хранилище блобов")]
    API -->|"подпроцесс, когда GPU свободен"| BL["Blender<br/>черновик + глубина"]
    W["Воркер рендера"] -->|"/api/worker/*<br/>claim, heartbeat, upload"| API
    W --> GATE["Термо- и memory-гейт"]
    W -->|"подпроцесс (по умолчанию)"| LTX["LTX-2.5 MLX CLI<br/>i2v, глубина, a2v"]
    W -.->|"запасной путь: /prompt, /history"| COMFY["ComfyUI<br/>LTX-2.3 MLX"]
    W -->|подпроцесс| FLUX["FLUX 3 Klein<br/>(mflux)"]
```

Управляющий слой (API, база, UI) отделён от GPU-слоя (MLX-модели и ComfyUI). Модели видео и
картинок запускает только воркер: одна GPU-job за раз, проверка каждого результата через `ffprobe`
и метрики рендера по каждой job. Все контракты зафиксированы решениями в
[docs/DECISIONS.md](docs/DECISIONS.md).

## Стек

| Слой | Технологии |
|---|---|
| Backend | Python 3.13, FastAPI, SQLAlchemy 2, Alembic (12 миграций), Pydantic Settings, uv |
| База | PostgreSQL 16, она же очередь job |
| Frontend | React 19, TypeScript, Vite 7, Playwright для браузерных E2E |
| Видео | LTX-2.5 distilled (MLX, Q8), запасная LTX-2.3 (Q4) в ComfyUI; IC-LoRA Union Control для глубины; ffmpeg |
| Картинки | FLUX 3 Klein (Q4) через mflux, запасная FLUX.2 klein |
| 3D и движение | Blender 5.3, бесплатные наборы движений, Apple Vision для сверки поз |
| Платформа | macOS на Apple Silicon (разработка на M3 Pro, 18 ГБ unified memory) |
| Качество | GitHub Actions CI с Postgres, 782 автопроверки (504 backend, 235 воркер и пайплайн, 43 UI), строгий typecheck TS |

## Работа над производительностью

Главная инженерная задача — уместить большую видеомодель в 18 ГБ unified memory. Работа
шла серией пакетов-бенчмарков (WP-LTX-*), у каждого есть отчёт, рекомендации и сырые
данные в CSV в [docs/REPORTS](docs/REPORTS).

Таблица ниже про LTX-2.3, на ней и шла работа с BF16:

| Конфигурация LTX-2.3 (97 кадров, 576×1024) | Время | Итог |
|---|---:|---|
| FP32, low-RAM 8+3 шага (прежний дефолт) | ~425 с | База |
| **BF16 в attention и FFN (дефолт с 2026-12-07)** | **~326–361 с** | На 15–17% быстрее, принято после A/B-просмотра |
| FP16 | 578 с, +4,5 ГБ swap | Отклонено |
| Fast 8+2 шага | 330 с | Отклонено по качеству |

Типичные цифры нынешней связки, тот же ноутбук, 448×832:

| Шаг | Время | Пик памяти |
|---|---:|---:|
| Ключевой кадр FLUX 3 Klein | 100–170 с | ~12 ГБ |
| Немой шот LTX-2.5, 73 кадра | ~3 мин | 4,5–6 ГБ с бюджетом декодера VAE 3 ГБ (без него ~8 ГБ) |
| LTX по черновику Blender, до 121 кадра | 5,5–10,5 мин | 8–11 ГБ |
| Audio-to-video, замер на LTX-2.3 | 2–4,5 мин | ~16 ГБ |

Источники: [DECISIONS §4.38](docs/DECISIONS.md) и
[сводка состояния](docs/REPORTS/PROJECT_STATUS_SUMMARY.md).

## Быстрый старт

Нужно: macOS на Apple Silicon, Python 3.13, [uv](https://docs.astral.sh/uv/), Node.js,
PostgreSQL 16 и ffmpeg. Для рендера нужны ещё локальный ComfyUI с нодами LTX MLX (в его
Python-окружении работает и LTX-2.5) и веса моделей. Blender нужен только для 3D-черновиков.
Весов и наборов движений в репозитории нет.

```bash
# Backend
cd backend && uv sync && .venv/bin/python -m alembic upgrade head && cd ..

# UI
cd ui && npm install && cd ..

# Проверить окружение и запустить backend (:8000), UI (:5173) и ComfyUI (:8188)
./mary.sh doctor
./mary.sh start

# В другом терминале: воркер берёт по одной render job
LTX2_COMPUTE_DTYPE=bfloat16 backend/.venv/bin/python worker/ltx_worker.py \
  --token "$(cat ~/.mary-studio/worker-token)"
```

Настройки читаются из переменных окружения `MARY_*` (см. `backend/app/config.py`). Полное
руководство по эксплуатации (модели, 3D-черновики, монитор, воркер, прогоны серий) —
[docs/RUNNING.md](docs/RUNNING.md).

## Тесты

```bash
make verify   # компиляция + тесты backend, root и UI + typecheck TypeScript
```

Проверки идут только на CPU: GPU, ComfyUI и рабочая база не нужны. Тесты backend пишут
только в отдельную базу `mary_studio_test`, а guard проверяет, что рабочая база не
изменилась. CI запускает те же проверки на каждом pull request.

## Ограничения

- **CI не проверяет рендер.** Зелёный бейдж означает только проверки на CPU. Клипы на LTX-2.5
  пока делались скриптом MLX из командной строки, а через очередь приложения прошли только job на
  LTX-2.3. Ещё ни разу не рендерились: губы под готовый голос на LTX-2.5, звери и птицы из каталога, размер 704×1280
  вместе с черновиком Blender.
- **Известные проблемы качества.** Быстрые лапы и ноги двоятся, мелкие предметы в руках мнутся,
  мелкие лица и шерсть плывут.
- **18 ГБ памяти впритык.** Одновременно идёт одна тяжёлая job, полный 1080×1920 в память не
  помещается: шоты рендерятся меньше и увеличиваются при экспорте.
- **Локально и для одного пользователя.** Ролей, удалённого доступа и облачной версии нет.
- **Повторного аудита не было.** [Аудит ноября 2026](docs/REPORTS/WP_MARY_STUDIO_FULL_AUDIT_04_REPORT.md)
  дал NO-GO для регулярного производства. Многое исправлено, но целиком аудит не повторяли.

## Структура репозитория

```
backend/            FastAPI-приложение, миграции Alembic, тесты backend
ui/                 SPA на React + TypeScript, unit- и Playwright-тесты
worker/             LTX-воркер и MLX CLI, кадры FLUX, a2v, термо- и memory-гейт
pipeline/           ComfyUI-адаптер, скрипт черновика Blender и исходный CLI-пайплайн
comfyui-workflows/  шаблоны графов ComfyUI (API-формат)
flux/               изолированное окружение mflux для кадров FLUX
scripts/            runtime-патч нод LTX MLX, помощники macOS (тепло, позы)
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

Веса моделей и сторонние компоненты (ComfyUI, LTX и её MLX-сборки, FLUX, Blender, наборы
движений, custom nodes, ffmpeg, Rhubarb, модели Ollama) в MIT не входят и используются на
условиях их собственных лицензий: [docs/LICENSES_MODELS.md](docs/LICENSES_MODELS.md) и
[docs/THIRD_PARTY.md](docs/THIRD_PARTY.md).
