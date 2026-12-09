"""Смоук-тесты скрипта сравнения моделей (WP-POLISH-M3).

Проверяем контракт, на который опирается план: `--dry-run` строит корректную
таблицу, пустые оценки помечаются «ждёт прогона», синтетику нельзя записать в
evidence, а ошибки входа объясняются по-человечески.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "compare_models.py"

RUN_HEADER = (
    "model,shot_id,seed,width,height,frames,fps,render_seconds,peak_mem_mb,video_path"
)
RATING_HEADER = "model,shot_id,identity,motion,artifacts,note"


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT), *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _write(tmp_path: Path, name: str, header: str, rows: list[str]) -> str:
    path = tmp_path / name
    path.write_text("\n".join([header, *rows]) + "\n", encoding="utf-8")
    return str(path)


def test_dry_run_builds_table() -> None:
    result = _run("--dry-run")
    assert result.returncode == 0, result.stderr
    assert "СИНТЕТИЧЕСКИЕ ДАННЫЕ" in result.stdout
    assert "| Модель | Прогонов |" in result.stdout
    for model in ("LTX-2.3", "LTX-2.5", "Kandinsky 6.0 Lite"):
        assert model in result.stdout
    assert "Рубрика человеческой оценки" in result.stdout


def test_template_prints_both_headers() -> None:
    result = _run("--template")
    assert result.returncode == 0
    assert RUN_HEADER in result.stdout
    assert RATING_HEADER in result.stdout


def test_missing_ratings_are_marked_as_waiting(tmp_path: Path) -> None:
    runs = _write(
        tmp_path,
        "runs.csv",
        RUN_HEADER,
        [
            "LTX-2.3,NLB-21,123,576,1024,193,24,1062.5,16295,runtime/x.mp4",
        ],
    )
    ratings = _write(tmp_path, "ratings.csv", RATING_HEADER, [])
    result = _run("--runs", runs, "--ratings", ratings)
    assert result.returncode == 0, result.stderr
    assert "1062.5" in result.stdout
    assert "16295" in result.stdout
    assert "ждёт прогона" in result.stdout


def test_ratings_are_averaged_per_model(tmp_path: Path) -> None:
    runs = _write(
        tmp_path,
        "runs.csv",
        RUN_HEADER,
        [
            "LTX-2.3,NLB-21,1,576,1024,193,24,1000,16000,a.mp4",
            "LTX-2.3,NLB-25,2,576,1024,193,24,1100,16100,b.mp4",
        ],
    )
    ratings = _write(
        tmp_path,
        "ratings.csv",
        RATING_HEADER,
        ["LTX-2.3,NLB-21,5,4,5,ok", "LTX-2.3,NLB-25,3,4,5,ok"],
    )
    result = _run("--runs", runs, "--ratings", ratings)
    assert result.returncode == 0, result.stderr
    # Лицо: (5+3)/2 = 4.0, движение 4.0, артефакты 5.0, средний (4+4+5)/3 = 4.3
    assert "| 4.0 | 4.0 | 5.0 | 4.3 |" in result.stdout


def test_protocol_mismatch_is_reported(tmp_path: Path) -> None:
    runs = _write(
        tmp_path,
        "runs.csv",
        RUN_HEADER,
        ["LTX-2.3,NLB-21,1,512,512,97,24,900,15000,a.mp4"],
    )
    ratings = _write(tmp_path, "ratings.csv", RATING_HEADER, [])
    result = _run("--runs", runs, "--ratings", ratings)
    assert result.returncode == 0, result.stderr
    assert "width=512≠576" in result.stdout
    assert "height=512≠1024" in result.stdout
    assert "frames=97≠193" in result.stdout


def test_missing_columns_is_explained(tmp_path: Path) -> None:
    bad = _write(tmp_path, "bad.csv", "model,shot_id", ["LTX-2.3,NLB-21"])
    ratings = _write(tmp_path, "ratings.csv", RATING_HEADER, [])
    result = _run("--runs", bad, "--ratings", ratings)
    assert result.returncode != 0
    assert "нет колонок" in result.stderr


def test_non_numeric_value_is_explained(tmp_path: Path) -> None:
    runs = _write(
        tmp_path,
        "runs.csv",
        RUN_HEADER,
        ["LTX-2.3,NLB-21,1,576,1024,193,24,много,16000,a.mp4"],
    )
    ratings = _write(tmp_path, "ratings.csv", RATING_HEADER, [])
    result = _run("--runs", runs, "--ratings", ratings)
    assert result.returncode != 0
    assert "не число" in result.stderr


def test_dry_run_refuses_to_write_evidence(tmp_path: Path) -> None:
    out = tmp_path / "evidence.md"
    result = _run("--dry-run", "--out", str(out))
    assert result.returncode == 2
    assert "allow-evidence" in result.stderr
    assert not out.exists()


def test_requires_inputs_without_dry_run() -> None:
    result = _run()
    assert result.returncode != 0
    assert "--runs" in result.stderr


@pytest.mark.parametrize("missing", ["ffprobe", "file"])
def test_probe_reports_error_instead_of_crashing(tmp_path: Path, missing: str) -> None:
    """ffprobe на несуществующем файле даёт ошибку в таблице, а не исключение."""
    runs = _write(
        tmp_path,
        "runs.csv",
        RUN_HEADER,
        ["LTX-2.3,NLB-21,1,576,1024,193,24,1000,16000,нет-такого.mp4"],
    )
    ratings = _write(tmp_path, "ratings.csv", RATING_HEADER, [])
    result = _run("--runs", runs, "--ratings", ratings, "--probe")
    assert result.returncode == 0, result.stderr
    assert "файла нет" in result.stdout or "ffprobe не найден" in result.stdout


def test_probe_mismatch_helper_flags_wrong_files() -> None:
    """Функция сверки ffprobe с протоколом (проверяется напрямую, без ffmpeg)."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("compare_models", SCRIPT)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    ok = {"width": "576", "height": "1024", "nb_read_frames": "193"}
    assert module._probe_protocol_mismatch(ok) == ""

    bad = {"width": "64", "height": "64", "nb_read_frames": "24"}
    mismatch = module._probe_protocol_mismatch(bad)
    assert "width=64≠576" in mismatch
    assert "height=64≠1024" in mismatch
    assert "nb_read_frames=24≠193" in mismatch

    assert module._probe_protocol_mismatch({}) == ""
