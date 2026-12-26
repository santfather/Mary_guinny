"""Тесты скрипта демо-GIF (WP-POLISH-M5).

Проверяем то, что важно для README портфолио: GIF собирается, это настоящий GIF89a,
вес укладывается в лимит, а при превышении скрипт честно падает, а не коммитит
тяжёлый файл. ffmpeg и ffprobe в CI не гарантированы — тесты пропускаются.
"""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
SCRIPT = REPO_ROOT / "scripts" / "make_demo_gif.sh"
HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None

pytestmark = pytest.mark.skipif(not HAS_FFMPEG, reason="нужны ffmpeg и ffprobe")


def _run(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        timeout=300,
        check=False,
    )


@pytest.fixture()
def source_video(tmp_path: Path) -> Path:
    path = tmp_path / "src.mp4"
    subprocess.run(
        [
            "ffmpeg", "-v", "error", "-f", "lavfi",
            "-i", "testsrc2=duration=3:size=320x240:rate=24",
            "-pix_fmt", "yuv420p", str(path),
        ],
        check=True,
        timeout=120,
    )
    return path


def test_check_reports_environment() -> None:
    result = _run("--check")
    assert result.returncode == 0
    assert "ffmpeg:" in result.stdout
    assert "docs/demo" in result.stdout


def test_dry_run_prints_commands_without_writing(tmp_path: Path, source_video: Path) -> None:
    out = tmp_path / "out" / "demo.gif"
    result = _run(
        "--input", str(source_video), "--output", str(out), "--start", "0", "--dry-run"
    )
    assert result.returncode == 0, result.stderr
    assert "[dry-run]" in result.stdout
    assert "palettegen" in result.stdout
    assert not out.exists()


def test_builds_real_gif_within_limit(tmp_path: Path, source_video: Path) -> None:
    out = tmp_path / "out" / "demo.gif"
    result = _run(
        "--input", str(source_video), "--output", str(out),
        "--start", "0", "--duration", "2",
    )
    assert result.returncode == 0, result.stderr
    assert out.is_file()
    assert out.read_bytes()[:6] == b"GIF89a"
    assert out.stat().st_size < 5 * 1024 * 1024
    assert "готово:" in result.stdout
    assert "МБ" in result.stdout


def test_too_small_limit_fails_and_removes_output(tmp_path: Path, source_video: Path) -> None:
    out = tmp_path / "out" / "big.gif"
    result = _run(
        "--input", str(source_video), "--output", str(out),
        "--start", "0", "--duration", "2", "--max-mb", "0",
    )
    assert result.returncode == 2
    assert "больше 0 МБ" in result.stderr
    assert not out.exists(), "неудачный GIF не должен оставаться на диске"


def test_refuses_to_overwrite_without_force(tmp_path: Path, source_video: Path) -> None:
    out = tmp_path / "out" / "demo.gif"
    first = _run(
        "--input", str(source_video), "--output", str(out), "--start", "0", "--duration", "1"
    )
    assert first.returncode == 0, first.stderr
    second = _run(
        "--input", str(source_video), "--output", str(out), "--start", "0", "--duration", "1"
    )
    assert second.returncode == 1
    assert "--force" in second.stderr


def test_start_beyond_video_is_rejected(tmp_path: Path, source_video: Path) -> None:
    out = tmp_path / "out" / "x.gif"
    result = _run("--input", str(source_video), "--output", str(out), "--start", "99")
    assert result.returncode == 1
    assert "за пределами ролика" in result.stderr


def test_missing_input_is_rejected(tmp_path: Path) -> None:
    result = _run("--input", str(tmp_path / "nope.mp4"), "--output", str(tmp_path / "o.gif"))
    assert result.returncode == 1
    assert "входного файла нет" in result.stderr


def test_duration_is_clamped_to_remaining(tmp_path: Path, source_video: Path) -> None:
    out = tmp_path / "out" / "clamped.gif"
    result = _run(
        "--input", str(source_video), "--output", str(out),
        "--start", "2", "--duration", "10",
    )
    assert result.returncode == 0, result.stderr
    assert "урезано" in result.stdout
