#!/usr/bin/env python3
"""Сравнение видеомоделей: протокол, сборка замеров и таблица (WP-POLISH-M3).

Скрипт **не запускает рендеры**: прогоны и человеческие оценки делает человек на
Mac (ComfyUI + веса), а скрипт собирает цифры в проверяемую таблицу и проверяет
файлы через ffprobe. Так результат нельзя «нарисовать»: каждая строка таблицы
опирается на CSV, который заполняется после реального прогона.

Протокол (фиксирован, чтобы модели сравнивались в одинаковых условиях):
  разрешение 576×1024, 24 fps, 193 кадра (8.04 с), одинаковые стартовые кадры,
  одинаковый набор seed'ов; модели: LTX-2.3, LTX-2.5, Kandinsky 6.0 Lite.

Входные файлы (шаблоны печатает `--template`):
  runs.csv     model,shot_id,seed,width,height,frames,fps,render_seconds,peak_mem_mb,video_path
  ratings.csv  model,shot_id,identity,motion,artifacts,note

Использование:
  python scripts/compare_models.py --template
  python scripts/compare_models.py --dry-run
  python scripts/compare_models.py --runs ../docs/evidence/model-comparison.runs.csv \
      --ratings ../docs/evidence/model-comparison.ratings.csv \
      --probe --out ../docs/evidence/model-comparison.md
"""

from __future__ import annotations

import argparse
import csv
import shutil
import statistics
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

MODELS = ("LTX-2.3", "LTX-2.5", "Kandinsky 6.0 Lite")

PROTOCOL = {
    "width": 576,
    "height": 1024,
    "fps": 24,
    "frames": 193,
    "duration_s": 8.04,
}

RUNS_FIELDS = (
    "model",
    "shot_id",
    "seed",
    "width",
    "height",
    "frames",
    "fps",
    "render_seconds",
    "peak_mem_mb",
    "video_path",
)
RATINGS_FIELDS = ("model", "shot_id", "identity", "motion", "artifacts", "note")

RUBRIC = """\
### Рубрика человеческой оценки (1–5)

| Балл | Идентичность лица | Движение | Артефакты |
|---|---|---|---|
| 5 | лицо неотличимо от референса | естественное, без рывков | нет мерцания, морфинга, «креста» |
| 4 | minor drift, узнаваемо | небольшие рывки | лёгкое мерцание по краям |
| 3 | заметный дрейф, но это тот же персонаж | движение читается, есть скованность | заметные артефакты в 1–2 кадрах |
| 2 | лицо «плывёт», персонаж угадывается | движение ломается | артефакты на протяжении шота |
| 1 | другой человек/морда | движения нет или оно бессмысленное | изображение разрушается |
"""


def _fmt(value: float | None, digits: int = 1) -> str:
    return "ждёт прогона" if value is None else f"{value:.{digits}f}"


def _median(values: list[float]) -> float | None:
    return statistics.median(values) if values else None


def _mean(values: list[float]) -> float | None:
    return statistics.fmean(values) if values else None


def parse_csv(path: str, required: tuple[str, ...]) -> list[dict[str, str]]:
    file = Path(path)
    if not file.is_file():
        raise SystemExit(f"файл не найден: {file}")
    with file.open(encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        headers = reader.fieldnames or []
        missing = [c for c in required if c not in headers]
        if missing:
            raise SystemExit(
                f"в {file} нет колонок: {', '.join(missing)}; есть: {', '.join(headers) or '(пусто)'}"
            )
        rows = [{k: (v or "").strip() for k, v in row.items() if k} for row in reader]
    return [r for r in rows if any(r.values())]


def _num(raw: str, field: str, row_id: str) -> float | None:
    if raw == "":
        return None
    try:
        return float(raw)
    except ValueError as exc:
        raise SystemExit(f"{row_id}: поле {field} не число: {raw!r}") from exc


def load_runs(path: str) -> list[dict[str, object]]:
    rows = parse_csv(path, RUNS_FIELDS)
    runs: list[dict[str, object]] = []
    for row in rows:
        ident = f"{row.get('model', '?')}/{row.get('shot_id', '?')}"
        runs.append(
            {
                "model": row["model"],
                "shot_id": row["shot_id"],
                "seed": row.get("seed", ""),
                "width": _num(row.get("width", ""), "width", ident),
                "height": _num(row.get("height", ""), "height", ident),
                "frames": _num(row.get("frames", ""), "frames", ident),
                "fps": _num(row.get("fps", ""), "fps", ident),
                "render_seconds": _num(row.get("render_seconds", ""), "render_seconds", ident),
                "peak_mem_mb": _num(row.get("peak_mem_mb", ""), "peak_mem_mb", ident),
                "video_path": row.get("video_path", ""),
            }
        )
    return runs


def load_ratings(path: str) -> dict[tuple[str, str], dict[str, object]]:
    rows = parse_csv(path, RATINGS_FIELDS)
    out: dict[tuple[str, str], dict[str, object]] = {}
    for row in rows:
        key = (row["model"], row["shot_id"])
        ident = f"{row['model']}/{row['shot_id']}"
        out[key] = {
            "identity": _num(row.get("identity", ""), "identity", ident),
            "motion": _num(row.get("motion", ""), "motion", ident),
            "artifacts": _num(row.get("artifacts", ""), "artifacts", ident),
            "note": row.get("note", ""),
        }
    return out


def probe_video(path: Path) -> dict[str, str]:
    """ffprobe: длительность, кадры, fps, разрешение. Пусто, если ffprobe нет."""
    if shutil.which("ffprobe") is None:
        return {"error": "ffprobe не найден"}
    if not path.is_file():
        return {"error": f"файла нет: {path.name}"}
    cmd = [
        "ffprobe",
        "-v",
        "error",
        "-select_streams",
        "v:0",
        "-count_frames",
        "-show_entries",
        "stream=width,height,r_frame_rate,nb_read_frames:format=duration",
        "-of",
        "default=noprint_wrappers=1",
        str(path),
    ]
    try:
        raw = subprocess.run(cmd, capture_output=True, text=True, timeout=120, check=True).stdout
    except (subprocess.SubprocessError, OSError) as exc:
        return {"error": f"ffprobe: {exc}"}
    data: dict[str, str] = {}
    for line in raw.splitlines():
        if "=" in line:
            key, value = line.split("=", 1)
            data[key.strip()] = value.strip()
    return data


def _probe_protocol_mismatch(data: dict[str, str]) -> str:
    """Сверяет фактические параметры файла с протоколом (по данным ffprobe)."""
    problems: list[str] = []
    for field, expected in (
        ("width", PROTOCOL["width"]),
        ("height", PROTOCOL["height"]),
        ("nb_read_frames", PROTOCOL["frames"]),
    ):
        raw = data.get(field)
        if not raw:
            continue
        try:
            value = float(raw)
        except ValueError:
            continue
        if value != float(expected):
            problems.append(f"{field}={raw}≠{expected}")
    return "; ".join(problems)


def _protocol_mismatch(run: dict[str, object]) -> str:
    problems: list[str] = []
    for field, expected in (
        ("width", PROTOCOL["width"]),
        ("height", PROTOCOL["height"]),
        ("fps", PROTOCOL["fps"]),
        ("frames", PROTOCOL["frames"]),
    ):
        value = run.get(field)
        if value is not None and float(value) != float(expected):
            problems.append(f"{field}={value:g}≠{expected}")
    return "; ".join(problems)


def build_table(
    runs: list[dict[str, object]],
    ratings: dict[tuple[str, str], dict[str, object]],
    *,
    probe: bool,
    root: Path,
    synthetic: bool,
) -> str:
    by_model: dict[str, list[dict[str, object]]] = defaultdict(list)
    for run in runs:
        by_model[str(run["model"])].append(run)

    probe_results: dict[str, dict[str, str]] = {}
    if probe:
        for run in runs:
            rel = str(run.get("video_path") or "")
            if not rel:
                continue
            probe_results[f"{run['model']}/{run['shot_id']}"] = probe_video(root / rel)

    lines: list[str] = []
    if synthetic:
        lines += [
            "> ⚠️ **СИНТЕТИЧЕСКИЕ ДАННЫЕ (`--dry-run`).** Числа сгенерированы кодом, "
            "а не получены рендером. В evidence и README они попадать не должны.",
            "",
        ]
    lines += [
        "# Сравнение видеомоделей: LTX-2.3 / LTX-2.5 / Kandinsky 6.0 Lite",
        "",
        f"Протокол: **{PROTOCOL['width']}×{PROTOCOL['height']}**, "
        f"{PROTOCOL['fps']} fps, {PROTOCOL['frames']} кадров "
        f"({PROTOCOL['duration_s']} с), одинаковые стартовые кадры и seed'ы.",
        "",
        "## Сводка по моделям",
        "",
        "| Модель | Прогонов | Время рендера, с (медиана) | Пик памяти, МБ (медиана) | "
        "Лицо | Движение | Артефакты | Средний балл |",
        "|---|---|---|---|---|---|---|---|",
    ]

    for model in sorted(by_model, key=lambda m: (MODELS.index(m) if m in MODELS else 99, m)):
        model_runs = by_model[model]
        seconds = [
            float(r["render_seconds"]) for r in model_runs if r.get("render_seconds") is not None
        ]
        memory = [
            float(r["peak_mem_mb"]) for r in model_runs if r.get("peak_mem_mb") is not None
        ]
        scores: dict[str, list[float]] = {"identity": [], "motion": [], "artifacts": []}
        for run in model_runs:
            rating = ratings.get((model, str(run["shot_id"])))
            if not rating:
                continue
            for key in scores:
                value = rating.get(key)
                if value is not None:
                    scores[key].append(float(value))
        means = {key: _mean(values) for key, values in scores.items()}
        overall = [v for v in means.values() if v is not None]
        lines.append(
            "| {model} | {n} | {sec} | {mem} | {ident} | {motion} | {art} | {total} |".format(
                model=model,
                n=len(model_runs),
                sec=_fmt(_median(seconds)),
                mem=_fmt(_median(memory), 0),
                ident=_fmt(means["identity"]),
                motion=_fmt(means["motion"]),
                art=_fmt(means["artifacts"]),
                total=_fmt(_mean(overall) if overall else None),
            )
        )

    lines += [
        "",
        "«ждёт прогона» — прогона или оценки ещё нет; прочерков и нулей тут не бывает, "
        "потому что ноль означал бы «измерено и равно нулю».",
        "",
        "## По прогонам",
        "",
        "| Модель | Шот | Seed | Секунды | Пик памяти, МБ | Лицо | Движение | Артефакты | "
        "Протокол | Проверка ffprobe |",
        "|---|---|---|---|---|---|---|---|---|---|",
    ]

    for model in sorted(by_model, key=lambda m: (MODELS.index(m) if m in MODELS else 99, m)):
        for run in sorted(by_model[model], key=lambda r: str(r["shot_id"])):
            rating = ratings.get((model, str(run["shot_id"]))) or {}
            key = f"{model}/{run['shot_id']}"
            probe_info = ""
            if probe:
                data = probe_results.get(key, {})
                if "error" in data:
                    probe_info = data["error"]
                elif data:
                    probe_info = (
                        f"{data.get('width', '?')}×{data.get('height', '?')}, "
                        f"{data.get('nb_read_frames', '?')} кадров, "
                        f"{data.get('r_frame_rate', '?')} fps"
                    )
                    actual_mismatch = _probe_protocol_mismatch(data)
                    if actual_mismatch:
                        # Файл не соответствует протоколу — это видно прямо в таблице,
                        # а не только в колонке «Протокол» (она про заявленные значения).
                        probe_info += f" ⚠ {actual_mismatch}"
            mismatch = _protocol_mismatch(run)
            lines.append(
                "| {model} | {shot} | {seed} | {sec} | {mem} | {ident} | {motion} | {art} | "
                "{proto} | {probe} |".format(
                    model=model,
                    shot=run["shot_id"],
                    seed=run.get("seed") or "—",
                    sec=_fmt(run.get("render_seconds")),  # type: ignore[arg-type]
                    mem=_fmt(run.get("peak_mem_mb"), 0),  # type: ignore[arg-type]
                    ident=_fmt(rating.get("identity")),  # type: ignore[arg-type]
                    motion=_fmt(rating.get("motion")),  # type: ignore[arg-type]
                    art=_fmt(rating.get("artifacts")),  # type: ignore[arg-type]
                    proto=mismatch or "совпадает",
                    probe=probe_info or "—",
                )
            )

    lines += ["", RUBRIC, "", "## Ограничения", ""]
    lines += [
        "1. **Человеческая оценка субъективна.** Один оценщик, один просмотр; для строгого "
        "вывода нужен второй оценщик и слепое сравнение (модели перемешаны, названия скрыты).",
        "2. **Один шот ≠ библиотека.** Дрейф лица зависит от кадра, промпта и seed'а; малое "
        "число шотов даёт только предварительный вывод.",
        "3. **Пик памяти — по телеметрии воркера** (`render_attempts.parameters.peak_mem_mb`), "
        "а не по внешнему профилировщику: фоновые процессы машины влияют на число.",
        "4. **ffprobe проверяет формат, не качество.** Совпадение разрешения и числа кадров "
        "не означает, что шот пригоден.",
        "5. **Лицензии весов** у моделей разные — см. `docs/LICENSES_MODELS.md`; "
        "публикация рендеров зависит от условий каждой модели.",
    ]
    return "\n".join(lines) + "\n"


def _synthetic() -> tuple[list[dict[str, object]], dict[tuple[str, str], dict[str, object]]]:
    """Синтетика для проверки конвейера: LTX-2.3 быстрее, LTX-2.5 качественнее."""
    import random

    rng = random.Random(20261209)
    profiles = {
        "LTX-2.3": {"seconds": (1020.0, 1120.0), "mem": (15_800.0, 16_400.0), "score": (3.6, 4.2)},
        "LTX-2.5": {"seconds": (1280.0, 1420.0), "mem": (16_100.0, 16_900.0), "score": (4.1, 4.7)},
        "Kandinsky 6.0 Lite": {
            "seconds": (760.0, 900.0),
            "mem": (14_900.0, 15_700.0),
            "score": (3.0, 3.8),
        },
    }
    runs: list[dict[str, object]] = []
    ratings: dict[tuple[str, str], dict[str, object]] = {}
    for model, profile in profiles.items():
        for shot in ("NLB-21", "NLB-25", "GNS-05"):
            low, high = profile["seconds"]
            mem_low, mem_high = profile["mem"]
            runs.append(
                {
                    "model": model,
                    "shot_id": shot,
                    "seed": str(rng.randint(0, 2**31 - 1)),
                    "width": PROTOCOL["width"],
                    "height": PROTOCOL["height"],
                    "frames": PROTOCOL["frames"],
                    "fps": PROTOCOL["fps"],
                    "render_seconds": round(rng.uniform(low, high), 1),
                    "peak_mem_mb": round(rng.uniform(mem_low, mem_high)),
                    "video_path": f"runtime/compare/{model}/{shot}.mp4",
                }
            )
            score_low, score_high = profile["score"]
            ratings[(model, shot)] = {
                "identity": round(rng.uniform(score_low, score_high)),
                "motion": round(rng.uniform(score_low, score_high)),
                "artifacts": round(rng.uniform(score_low, score_high)),
                "note": "dry-run",
            }
    return runs, ratings


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Сравнение видеомоделей: сборка замеров и человеческих оценок (WP-M3)"
    )
    parser.add_argument("--runs", help="CSV с замерами прогонов")
    parser.add_argument("--ratings", help="CSV с человеческими оценками 1-5")
    parser.add_argument("--root", default=".", help="каталог, относительно которого пути в runs.csv")
    parser.add_argument("--probe", action="store_true", help="проверить видео через ffprobe")
    parser.add_argument("--dry-run", action="store_true", help="синтетические данные")
    parser.add_argument("--out", help="куда записать markdown (по умолчанию stdout)")
    parser.add_argument(
        "--allow-evidence", action="store_true", help="разрешить --out при --dry-run"
    )
    parser.add_argument("--template", action="store_true", help="напечатать шаблоны CSV")
    args = parser.parse_args(argv)

    if args.template:
        print(",".join(RUNS_FIELDS))
        print(",".join(RATINGS_FIELDS))
        print(
            "\n# runs.csv — одна строка на прогон (значения из карточки попытки в UI);"
            "\n# ratings.csv — одна строка на пару модель+шот, баллы 1-5 ставит человек.",
            file=sys.stderr,
        )
        return 0

    if args.dry_run and args.out and not args.allow_evidence:
        print(
            "отказ: --dry-run с --out требует --allow-evidence "
            "(синтетические числа не должны попасть в evidence)",
            file=sys.stderr,
        )
        return 2

    if args.dry_run:
        runs, ratings = _synthetic()
        text = build_table(runs, ratings, probe=False, root=Path(args.root), synthetic=True)
    else:
        if not args.runs or not args.ratings:
            parser.error("нужны --runs и --ratings (или --dry-run, или --template)")
        runs = load_runs(args.runs)
        ratings = load_ratings(args.ratings)
        if not runs:
            print("в runs.csv нет строк", file=sys.stderr)
            return 1
        text = build_table(
            runs, ratings, probe=args.probe, root=Path(args.root), synthetic=False
        )

    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"отчёт записан: {args.out}", file=sys.stderr)
    else:
        print(text, end="")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
