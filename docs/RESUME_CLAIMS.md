# Сверка утверждений резюме — Mary Studio

> **Зачем:** в резюме нельзя оставлять ни одного числа, которое не подтверждается
> командой. Пункт §3.2 плана `docs/PORTFOLIO_POLISH_PLAN.md`.
> **Проверено:** 2026-12-09. Машина: MacBook Pro, Apple M3 Pro, 18 ГБ RAM,
> macOS 27.2.1 (26B131), Python 3.13.1, PostgreSQL 16.14 локально.
> **База:** `main` = `5f53b44`; работа — ветка `wp-polish-resume-claims`.
> **Метод:** все числа ниже — вывод команд, выполненных в этом репозитории.

## Вердикты

| Утверждение в резюме | Вердикт | Факт |
|---|---|---|
| «100+ автотестов» | **ВЕРНО, с запасом** | **615** автотестов: 429 backend + 186 корневых (+34 UI) |
| «CI гоняет тесты» (следствие из плана) | **ВЕРНО** | `.github/workflows/ci.yml` запускает оба набора и UI |

## 1. «100+ автотестов» — ВЕРНО

```console
$ cd backend && .venv/bin/python -m pytest --collect-only -q
429 tests collected in 0.29s
$ cd .. && .venv/bin/python -m pytest --collect-only -q
186 tests collected in 0.40s
```

Сумма: **429 + 186 = 615**. Наборы не пересекаются: корневой `pytest.ini` содержит
`testpaths = tests` (12 файлов), `backend/pyproject.toml` — `testpaths = ["tests"]`
(53 файла), символических ссылок между каталогами нет.

Реальный прогон (не только сбор), `make verify`:

```console
$ make verify
429 passed, 1 warning in 46.70s      # backend
186 passed in 2.82s                  # root
ℹ tests 34   ℹ pass 34   ℹ fail 0    # ui (node --test)
npx tsc --noEmit                     # без ошибок
EXIT=0
```

Итог по репозиторию: **649** зелёных проверок (429 + 186 + 34).

## Оговорки, которые нужно знать, если спросят на интервью

1. **Тесты не self-contained.** backend-набору нужен живой PostgreSQL: фикстура
   `backend/tests/conftest.py` создаёт и накатывает миграции на `mary_studio_test`,
   а `backend/tests/db_isolation.py:32` задаёт имя тестовой БД. В CI это
   сервис-контейнер `postgres:16`. Запуск «просто pytest» без БД упадёт — это
   осознанный fail-closed guard, а не поломка.
2. **7 условных `pytest.mark.skipif`** — пропуск по наличию `ffmpeg`/`ffprobe`,
   отсутствию манифеста или upstream-патча. На машине с ffmpeg они выполняются;
   в отчёте выше пропусков нет (`skipped 0`).
3. **GPU не проверяется автоматически.** Рендер, ComfyUI и LTX требуют Mac с
   моделями и в CI не запускаются — это зафиксировано в README CI и в
   `docs/evidence/hygiene.md`. Число 615 не означает «615 GPU-прогона».
4. Исторические числа в отчётах (`docs/REPORTS/*`) ниже текущих (399 backend/124 root
   на Stage 3, 390/124 на Stage 2) — это снимки на дату отчёта, не регресс.

## Что ещё подтверждено при проверке

- Лицензия: MIT, `LICENSE` в индексе.
- Секреты: `gitleaks` по 106 коммитам и по 555 файлам HEAD — не найдено
  (`docs/evidence/hygiene.md`).
- Личные пути: 0 совпадений по имени пользователя в дереве.
- Крупные файлы: ни одного blob >5 МБ во всей истории.

## Как воспроизвести

```bash
cd backend && .venv/bin/python -m pytest --collect-only -q   # 429
cd ..        && .venv/bin/python -m pytest --collect-only -q  # 174
make verify                                                   # прогон + UI + tsc
```
