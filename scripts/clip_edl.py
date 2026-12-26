"""Сборка клипа под песню по EDL: склейки в долю (WP-CLIP-EXPORT-01).

EDL — JSON со списком склеек в таймкодах песни. Скрипт:
1. берёт сетку долей проекта (`GET /api/projects/{id}/timeline`);
2. притягивает каждую склейку к ближайшей доле (или сильной доле), если она
   ближе `max_snap_s`, и выравнивает границы по кадрам, чтобы сумма
   длительностей клипов не расходилась с песней;
3. считает `trim_start_s/trim_end_s` для каждого клипа;
4. собирает экспорт (`POST /api/projects/{id}/exports`) с треком проекта,
   начиная трек с первой склейки (`audio_start_s`).

Формат EDL::

    {
      "project_id": "…",
      "frame": "1920x1080",          # 1080x1920 | 1920x1080 | 1280x720
      "fps": 24,
      "snap": "beat",                # beat | downbeat | none
      "max_snap_s": 0.25,
      "end_s": 182.4,                # конец последнего клипа в песне
      "sfx": [                       # эффекты поверх песни, время — в песне
        {"label": "rooster", "song_at_s": 213.4, "shot_id": "…", "attempt_id": "…",
         "gain_db": -4, "duration_s": 2.5}
      ],
      "cuts": [
        {"label": "01", "shot_id": "…", "attempt_id": "…", "at_s": 0.0},
        {"label": "02", "shot_id": "…", "attempt_id": "…", "at_s": 4.1,
         "clip_in_s": 0.3, "clip_duration_s": 4.04}
      ]
    }

`at_s` — где склейка стоит в песне; `clip_in_s` — с какой секунды дубля
начинать (по умолчанию 0); `clip_duration_s` — длина дубля, если известна
(тогда нехватка материала видна до сборки). Один дубль можно ставить сколько
угодно раз (повторы припева).

Запуск::

    python3 scripts/clip_edl.py edl.json --dry-run
    python3 scripts/clip_edl.py edl.json

Токен — из `~/.mary-studio/api-token`, адрес — `MARY_API` или http://127.0.0.1:8000.
Только стандартная библиотека.
"""

from __future__ import annotations

import argparse
import bisect
import json
import os
import sys
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

FRAMES = ("1080x1920", "1920x1080", "1280x720")
SNAP_MODES = ("beat", "downbeat", "none")


class EdlError(ValueError):
    """Ошибка EDL, понятная человеку."""


@dataclass(frozen=True)
class Cut:
    label: str
    shot_id: str
    attempt_id: str
    at_s: float
    clip_in_s: float = 0.0
    clip_duration_s: float | None = None


@dataclass(frozen=True)
class PlannedClip:
    label: str
    shot_id: str
    attempt_id: str
    song_start_s: float
    song_end_s: float
    trim_start_s: float
    trim_end_s: float
    snapped_from_s: float

    @property
    def duration_s(self) -> float:
        return round(self.song_end_s - self.song_start_s, 6)

    def export_clip(self) -> dict[str, Any]:
        return {
            "shot_id": self.shot_id,
            "attempt_id": self.attempt_id,
            "trim_start_s": round(self.trim_start_s, 3),
            "trim_end_s": round(self.trim_end_s, 3),
        }


def snap(value: float, grid: list[float], max_snap_s: float) -> float:
    """Ближайшая точка сетки, если она не дальше `max_snap_s`, иначе само значение."""

    if not grid or max_snap_s <= 0:
        return value
    index = bisect.bisect_left(grid, value)
    candidates = [grid[i] for i in (index - 1, index) if 0 <= i < len(grid)]
    best = min(candidates, key=lambda point: abs(point - value))
    return best if abs(best - value) <= max_snap_s else value


def to_frame(value: float, fps: int) -> float:
    """Округление до границы кадра: длительности клипов — целое число кадров."""

    return round(value * fps) / fps


def parse_cuts(raw: list[dict[str, Any]]) -> list[Cut]:
    if not raw:
        raise EdlError("в EDL нет склеек (cuts)")
    cuts: list[Cut] = []
    for index, item in enumerate(raw):
        label = str(item.get("label") or index + 1)
        try:
            cut = Cut(
                label=label,
                shot_id=str(item["shot_id"]),
                attempt_id=str(item["attempt_id"]),
                at_s=float(item["at_s"]),
                clip_in_s=float(item.get("clip_in_s") or 0.0),
                clip_duration_s=(
                    float(item["clip_duration_s"])
                    if item.get("clip_duration_s") is not None
                    else None
                ),
            )
        except (KeyError, TypeError, ValueError) as error:
            raise EdlError(f"склейка {label}: нет или неверно поле {error}") from error
        if cut.at_s < 0 or cut.clip_in_s < 0:
            raise EdlError(f"склейка {label}: отрицательное время")
        cuts.append(cut)
    return cuts


def plan_clips(
    cuts: list[Cut],
    end_s: float,
    grid: list[float],
    *,
    fps: int = 24,
    max_snap_s: float = 0.25,
) -> list[PlannedClip]:
    """Склейки → клипы с тримами; границы в долю и по кадрам."""

    if fps <= 0:
        raise EdlError("fps должен быть положительным")
    ordered = sorted(cuts, key=lambda cut: cut.at_s)
    if [cut.label for cut in ordered] != [cut.label for cut in cuts]:
        raise EdlError("склейки должны идти по возрастанию at_s")
    raw_bounds = [cut.at_s for cut in cuts] + [end_s]
    bounds = [to_frame(snap(value, grid, max_snap_s), fps) for value in raw_bounds]
    frame = 1.0 / fps
    planned: list[PlannedClip] = []
    for index, cut in enumerate(cuts):
        start, end = bounds[index], bounds[index + 1]
        if end - start < frame - 1e-9:
            raise EdlError(
                f"склейка {cut.label}: после привязки к доле длина {end - start:.3f} с"
                " меньше кадра — разведите соседние склейки"
            )
        trim_start = to_frame(cut.clip_in_s, fps)
        trim_end = trim_start + (end - start)
        if cut.clip_duration_s is not None and trim_end > cut.clip_duration_s + 0.05:
            raise EdlError(
                f"склейка {cut.label}: нужен материал до {trim_end:.2f} с,"
                f" а дубль длится {cut.clip_duration_s:.2f} с"
            )
        planned.append(
            PlannedClip(
                label=cut.label,
                shot_id=cut.shot_id,
                attempt_id=cut.attempt_id,
                song_start_s=start,
                song_end_s=end,
                trim_start_s=trim_start,
                trim_end_s=trim_end,
                snapped_from_s=cut.at_s,
            )
        )
    return planned


def grid_for(timeline: dict[str, Any], mode: str) -> list[float]:
    if mode == "none":
        return []
    key = "downbeats" if mode == "downbeat" else "beats"
    return sorted(float(value) for value in timeline.get(key) or [])


SFX_FIELDS = (
    "label",
    "audio_artifact_id",
    "shot_id",
    "attempt_id",
    "src_start_s",
    "duration_s",
    "gain_db",
    "fade_s",
)


def plan_sfx(raw: list[dict[str, Any]], planned: list[PlannedClip]) -> list[dict[str, Any]]:
    """Эффекты из времени песни (`song_at_s`) во время ролика (`at_s`)."""

    if not raw:
        return []
    start = planned[0].song_start_s
    end = planned[-1].song_end_s
    effects: list[dict[str, Any]] = []
    for index, item in enumerate(raw):
        label = str(item.get("label") or f"sfx{index + 1}")
        try:
            song_at = float(item["song_at_s"])
        except (KeyError, TypeError, ValueError) as error:
            raise EdlError(f"эффект {label}: нет или неверно song_at_s") from error
        if not start <= song_at < end:
            raise EdlError(
                f"эффект {label}: {song_at:.2f} с вне собранного куска песни"
                f" ({start:.2f}–{end:.2f} с)"
            )
        effect = {key: item[key] for key in SFX_FIELDS if item.get(key) is not None}
        effect["label"] = label
        effect["at_s"] = round(song_at - start, 3)
        effects.append(effect)
    return effects


def export_payload(
    planned: list[PlannedClip],
    audio_artifact_id: str | None,
    frame: str,
    sfx: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {
        "clips": [clip.export_clip() for clip in planned],
        "frame": frame,
        "fps_policy": "24",
    }
    if sfx:
        payload["sfx"] = sfx
    if audio_artifact_id is not None:
        payload["audio_artifact_id"] = audio_artifact_id
        if planned[0].song_start_s > 0:
            payload["audio_start_s"] = round(planned[0].song_start_s, 3)
    return payload


def format_table(planned: list[PlannedClip]) -> str:
    lines = ["метка   песня, с            длина  тримм дубля        сдвиг"]
    for clip in planned:
        shift = clip.song_start_s - clip.snapped_from_s
        lines.append(
            f"{clip.label:<7} {clip.song_start_s:7.3f}–{clip.song_end_s:7.3f}"
            f"  {clip.duration_s:5.2f}  {clip.trim_start_s:6.3f}–{clip.trim_end_s:6.3f}"
            f"  {shift:+.3f}"
        )
    total = sum(clip.duration_s for clip in planned)
    lines.append(f"итого {len(planned)} клипов, {total:.2f} с")
    return "\n".join(lines)


class Api:
    def __init__(self, base: str, token: str) -> None:
        self.base = base.rstrip("/")
        self.token = token

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        request = urllib.request.Request(
            self.base + path,
            data=data,
            method=method,
            headers={"x-mary-token": self.token, "content-type": "application/json"},
        )
        try:
            with urllib.request.urlopen(request, timeout=900) as response:
                return json.loads(response.read() or b"null")
        except urllib.error.HTTPError as error:
            detail = error.read().decode(errors="replace")[:800]
            raise EdlError(f"{method} {path}: HTTP {error.code} {detail}") from error


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("edl", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="только посчитать и показать")
    parser.add_argument("--api", default=os.environ.get("MARY_API", "http://127.0.0.1:8000"))
    parser.add_argument(
        "--token-file", type=Path, default=Path.home() / ".mary-studio" / "api-token"
    )
    args = parser.parse_args(argv)

    try:
        edl = json.loads(args.edl.read_text())
        frame = str(edl.get("frame") or "1920x1080")
        mode = str(edl.get("snap") or "beat")
        if frame not in FRAMES:
            raise EdlError(f"frame должен быть одним из {FRAMES}")
        if mode not in SNAP_MODES:
            raise EdlError(f"snap должен быть одним из {SNAP_MODES}")
        cuts = parse_cuts(edl.get("cuts") or [])
        project = str(edl["project_id"])
        api = Api(args.api, args.token_file.read_text().strip())
        timeline = api.call("GET", f"/api/projects/{project}/timeline") if mode != "none" else {}
        planned = plan_clips(
            cuts,
            float(edl["end_s"]),
            grid_for(timeline, mode),
            fps=int(edl.get("fps") or 24),
            max_snap_s=float(edl.get("max_snap_s", 0.25)),
        )
        effects = plan_sfx(edl.get("sfx") or [], planned)
        print(format_table(planned))
        for effect in effects:
            print(f"эффект {effect['label']}: {effect['at_s']:.2f} с от начала ролика")
        if args.dry_run:
            return 0
        audio = api.call("GET", f"/api/projects/{project}/audio")
        result = api.call(
            "POST",
            f"/api/projects/{project}/exports",
            export_payload(planned, str(audio["artifact_id"]), frame, effects),
        )
    except (EdlError, KeyError, OSError, json.JSONDecodeError) as error:
        print(f"ошибка: {error}", file=sys.stderr)
        return 2
    print(
        f"экспорт {result['artifact_id']}: {result['width']}×{result['height']},"
        f" {result['duration_s']:.2f} с, {result['clip_count']} клипов"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
