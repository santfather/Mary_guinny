# Инструкции для Claude — Mary Studio

Этот репозиторий — **Mary Studio** (локальная студия AI-видео: `backend/` FastAPI + PostgreSQL,
`ui/` React + Vite, `worker/` LTX-2.3 MLX через ComfyUI). Отвечать и писать документацию по-русски.

Перед любой работой:

1. Прочитать и соблюдать [AGENTS.md](AGENTS.md) — обязательные правила (один WP за раз,
   запреты без разрешения, формат отчёта).
2. Текущее состояние — [docs/REPORTS/PROJECT_STATUS_SUMMARY.md](docs/REPORTS/PROJECT_STATUS_SUMMARY.md).
3. Карта документации и статусы предложений — [docs/README.md](docs/README.md).
4. Утверждённые решения — [docs/DECISIONS.md](docs/DECISIONS.md); при противоречии с
   `docs/ARCHITECTURE.md` действует DECISIONS.

Проверки без GPU: `make verify`. GPU-рендер, миграции БД, push и merge — только с явного
разрешения человека.

Справочник AI-инструментов (не про этот проект): [docs/archive/AI_Tools_Analysis.md](docs/archive/AI_Tools_Analysis.md).
