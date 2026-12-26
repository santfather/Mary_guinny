"""Сверка поз (DECISIONS §4.39): суставы из черновика Blender против суставов в готовом видео.

Суставы в видео ищет Apple Vision (`scripts/mac_pose.swift`): люди, кошки, собаки. Птиц он не
знает. Итог — подсказка человеку, а не решение: дубль утверждает или бракует только он.
Пороги ниже — стартовые, на реальных дублях ещё не откалиброваны.
"""

from __future__ import annotations

import json
import math
import subprocess
from pathlib import Path
from statistics import mean
from typing import Any

HELPER_SOURCE = Path(__file__).resolve().parents[2] / "scripts" / "mac_pose.swift"
MIN_CONFIDENCE = 0.3
MIN_JOINTS = 4
# Сустав «на месте», если промах меньше этой доли роста фигуры на экране.
CLOSE = 0.15
GOOD_SHARE = 0.7
SEEN_SHARE = 0.5
# Каждый второй кадр: шаг человека при 24 fps — около 12 кадров.
FRAME_STEP = 2


class PoseError(RuntimeError):
    pass


def ensure_helper(helper: Path, source: Path = HELPER_SOURCE) -> Path:
    """Собирает помощника при первом запуске и после правки исходника."""

    if helper.is_file() and helper.stat().st_mtime >= source.stat().st_mtime:
        return helper
    helper.parent.mkdir(parents=True, exist_ok=True)
    try:
        done = subprocess.run(
            ["swiftc", "-O", "-o", str(helper), str(source)],
            capture_output=True, text=True, timeout=300, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise PoseError(f"не собрался помощник Apple Vision: {error}") from error
    if done.returncode != 0:
        raise PoseError(f"не собрался помощник Apple Vision: {done.stderr[-500:]}")
    return helper


def detect(helper: Path, video: Path, kind: str, *, step: int = FRAME_STEP, timeout_s: float = 300.0) -> dict[str, Any]:
    try:
        done = subprocess.run(
            [str(helper), kind, str(video), str(step)],
            capture_output=True, text=True, timeout=timeout_s, check=False,
        )
    except (OSError, subprocess.TimeoutExpired) as error:
        raise PoseError(f"Apple Vision не отработал: {error}") from error
    if done.returncode != 0:
        raise PoseError(f"Apple Vision не отработал: {done.stderr[-500:]}")
    return json.loads(done.stdout)


def coverage(detected: dict[str, Any]) -> float:
    """Доля просмотренных кадров, где детектор вообще кого-то увидел."""

    samples = detected["samples"]
    return round(sum(bool(item["poses"]) for item in samples) / len(samples), 3) if samples else 0.0


def _errors(
    expected: dict[str, list[float]], pose: dict[str, list[float]], width: int, height: int
) -> list[float]:
    """Промахи общих суставов в долях роста фигуры на экране."""

    xs = [point[0] * width for point in expected.values()]
    ys = [point[1] * height for point in expected.values()]
    scale = max(math.hypot(max(xs) - min(xs), max(ys) - min(ys)), 1.0)
    return [
        math.hypot((pose[name][0] - point[0]) * width, (pose[name][1] - point[1]) * height) / scale
        for name, point in expected.items()
        if name in pose and pose[name][2] >= MIN_CONFIDENCE
    ]


def _kind(figure: dict[str, Any]) -> str:
    return figure.get("kind", "human")  # черновики до §4.40 писали только людей


def kinds(blockout: dict[str, Any]) -> list[str]:
    """Каких детекторов просит черновик: люди и звери ищутся в видео по отдельности."""

    return sorted({_kind(figure) for figure in blockout["figures"]}) or ["human"]


def compare_all(blockout: dict[str, Any], detected: dict[str, dict[str, Any]]) -> dict[str, Any]:
    figures = [
        figure
        for kind, found in detected.items()
        for figure in compare(
            {**blockout, "figures": [item for item in blockout["figures"] if _kind(item) == kind]}, found
        )["figures"]
    ]
    return {"status": _worst(figures), "figures": figures}


def _worst(figures: list[dict[str, Any]]) -> str:
    order = ("not_seen", "differs", "close")
    return min((figure["status"] for figure in figures), key=order.index, default="no_reference")


def compare(blockout: dict[str, Any], detected: dict[str, Any]) -> dict[str, Any]:
    """Сравнивает каждую фигуру черновика с ближайшей к ней позой в видео, кадр за кадром."""

    width, height = blockout["width"], blockout["height"]
    names = [figure["name"] for figure in blockout["figures"]]
    expected_frames = dict.fromkeys(names, 0)
    rows: dict[str, list[tuple[int, list[float]]]] = {name: [] for name in names}
    for sample in detected["samples"]:
        frame = sample["frame"]
        pairs = []
        for figure in blockout["figures"]:
            expected = {
                joint: points[frame]
                for joint, points in figure["joints"].items()
                if frame < len(points) and points[frame] is not None
            }
            if len(expected) < MIN_JOINTS:
                continue
            expected_frames[figure["name"]] += 1
            for index, pose in enumerate(sample["poses"]):
                errors = _errors(expected, pose, width, height)
                if len(errors) >= MIN_JOINTS:
                    pairs.append((mean(errors), figure["name"], index, errors))
        # Одна найденная поза достаётся одной фигуре, сначала самые близкие пары.
        used_figures: set[str] = set()
        used_poses: set[int] = set()
        for _, name, index, errors in sorted(pairs, key=lambda pair: pair[0]):
            if name in used_figures or index in used_poses:
                continue
            used_figures.add(name)
            used_poses.add(index)
            rows[name].append((frame, errors))
    figures = [_figure_result(name, rows[name], expected_frames[name]) for name in names if expected_frames[name]]
    return {"status": _worst(figures), "figures": figures}


def _figure_result(name: str, rows: list[tuple[int, list[float]]], expected: int) -> dict[str, Any]:
    seen = len(rows) / expected
    every = [error for _, errors in rows for error in errors]
    close = sum(error < CLOSE for error in every) / len(every) if every else 0.0
    if seen < SEEN_SHARE:
        status = "not_seen"
    else:
        status = "close" if close >= GOOD_SHARE else "differs"
    worst = sorted(rows, key=lambda row: mean(row[1]), reverse=True)[:3]
    return {
        "name": name,
        "status": status,
        "seen_share": round(seen, 3),
        "close_share": round(close, 3),
        "mean_error": round(mean(every), 3) if every else None,
        "worst_frames": sorted(frame for frame, _ in worst),
    }
