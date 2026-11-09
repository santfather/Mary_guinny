"""Video Continuation MVP: проверка видео, извлечение кадра, метрики стыка
(WP-VIDEO-CONTINUATION-02, DECISIONS §4.23).

Исходный ролик только читается: ffmpeg вызывается с файлом-источником на входе
и пишет PNG во временный каталог. Никаких новых зависимостей — ffmpeg/ffprobe и
Pillow, как в остальном backend.

Метрики стыка — диагностические: SSIM/разница кадров/яркость на уменьшенной
копии. Они не подтверждают идентичность персонажа и не заменяют человеческую
приёмку.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from PIL import Image

CONTINUATION_SOURCE_KIND = "continuation_source"
CONTINUATION_FRAME_ROLE = "continuation_frame"
CONTINUATION_PURPOSE = "other"

FRAME_POSITIONS = ("first", "last", "time_s")

FFPROBE_TIMEOUT_S = 60.0
FFMPEG_TIMEOUT_S = 120.0
# Окно перемотки от конца: столько секунд декодируется перед последним кадром.
LAST_FRAME_SEEK_S = 1.0
# Размер уменьшенной копии для метрик (пикселей на сторону).
METRIC_SIZE = 96
# Порог «изменённого» пикселя на шкале 0…255.
CHANGED_PIXEL_THRESHOLD = 32

_VIDEO_MIME_TYPES = {"video/mp4", "application/mp4"}


class ContinuationError(Exception):
    """Ошибка видео-операции с машинным кодом."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass(frozen=True)
class VideoDetails:
    duration_s: float
    width: int
    height: int
    fps: float | None
    codec: str | None
    format_name: str | None
    has_audio: bool
    frame_count: int | None

    @property
    def extend_compatible(self) -> bool:
        """Условия будущего extend: размер кратен 64 и не меньше 25 кадров."""

        if self.width % 64 or self.height % 64:
            return False
        if self.frame_count is not None:
            return self.frame_count >= 25
        # Без счётчика кадров опираемся на длительность и fps.
        return self.fps is not None and self.duration_s * self.fps >= 25


@dataclass(frozen=True)
class FrameDiff:
    ssim: float
    mean_abs_diff: float
    luma_delta_ratio: float
    changed_ratio: float


def normalize_video_mime(value: str | None) -> str:
    return (value or "").split(";")[0].strip().lower()


def is_video_mime(value: str | None) -> bool:
    return normalize_video_mime(value) in _VIDEO_MIME_TYPES


def _binary(name: str) -> str:
    path = shutil.which(name)
    if path is None:
        raise ContinuationError("ffmpeg_missing", f"{name} не найден в PATH")
    return path


def _fraction(value: object) -> float | None:
    if not isinstance(value, str) or "/" not in value:
        return None
    numerator, _, denominator = value.partition("/")
    try:
        top = float(numerator)
        bottom = float(denominator)
    except ValueError:
        return None
    if bottom == 0:
        return None
    return top / bottom


def probe_video(path: Path) -> VideoDetails:
    """Реальный формат файла по ffprobe (а не по расширению и Content-Type)."""

    ffprobe = _binary("ffprobe")
    try:
        result = subprocess.run(
            [
                ffprobe,
                "-v",
                "error",
                "-show_entries",
                "stream=codec_type,codec_name,width,height,avg_frame_rate,"
                "r_frame_rate,nb_frames",
                "-show_entries",
                "format=duration,format_name",
                "-of",
                "json",
                str(path),
            ],
            check=True,
            capture_output=True,
            text=True,
            timeout=FFPROBE_TIMEOUT_S,
        )
    except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as error:
        raise ContinuationError("ffprobe_failed", f"ffprobe: {error}") from error

    try:
        payload = json.loads(result.stdout)
    except json.JSONDecodeError as error:
        raise ContinuationError("ffprobe_failed", "ffprobe вернул не JSON") from error

    streams = payload.get("streams") or []
    video = next(
        (stream for stream in streams if stream.get("codec_type") == "video"), None
    )
    if video is None:
        raise ContinuationError("missing_video_stream", "в файле нет видеодорожки")
    has_audio = any(stream.get("codec_type") == "audio" for stream in streams)

    width = int(video.get("width") or 0)
    height = int(video.get("height") or 0)
    if width <= 0 or height <= 0:
        raise ContinuationError("invalid_video", "у видео нет размеров кадра")

    raw_duration = (payload.get("format") or {}).get("duration")
    try:
        duration = float(raw_duration)
    except (TypeError, ValueError) as error:
        raise ContinuationError("invalid_video", "длительность видео неизвестна") from error
    if duration <= 0:
        raise ContinuationError("invalid_video", "длительность видео равна нулю")

    fps = _fraction(video.get("avg_frame_rate")) or _fraction(video.get("r_frame_rate"))
    raw_frames = video.get("nb_frames")
    try:
        frame_count = int(raw_frames) if raw_frames is not None else None
    except (TypeError, ValueError):
        frame_count = None

    return VideoDetails(
        duration_s=round(duration, 3),
        width=width,
        height=height,
        fps=round(fps, 3) if fps is not None else None,
        codec=video.get("codec_name"),
        format_name=(payload.get("format") or {}).get("format_name"),
        has_audio=has_audio,
        frame_count=frame_count,
    )


def extract_frame(
    source: Path,
    target: Path,
    *,
    position: str,
    time_s: float | None = None,
    timeout_s: float = FFMPEG_TIMEOUT_S,
) -> None:
    """Пишет один PNG-кадр. Исходник открывается только на чтение.

    `last` — последний декодируемый кадр: перемотка на секунду назад от конца и
    перезапись одного файла каждым кадром, в файле остаётся последний. Для
    источников короче секунды окно просто начинается с нуля.
    """

    if position not in FRAME_POSITIONS:
        raise ContinuationError("invalid_position", f"неизвестная позиция: {position}")
    ffmpeg = _binary("ffmpeg")

    if position == "first":
        seek = ["-ss", "0"]
        tail = ["-frames:v", "1"]
    elif position == "time_s":
        if time_s is None or time_s < 0:
            raise ContinuationError("invalid_frame_time", "время кадра не задано")
        seek = ["-ss", f"{time_s:.3f}"]
        tail = ["-frames:v", "1"]
    else:
        seek = ["-sseof", f"-{LAST_FRAME_SEEK_S:g}"]
        tail = ["-update", "1"]

    command = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        *seek,
        "-i",
        str(source),
        "-map",
        "0:v:0",
        "-an",
        "-sn",
        "-dn",
        *tail,
        "-c:v",
        "png",
        "-f",
        "image2",
        str(target),
    ]
    try:
        subprocess.run(
            command, check=True, capture_output=True, timeout=timeout_s
        )
    except subprocess.TimeoutExpired as error:
        raise ContinuationError("ffmpeg_timeout", "ffmpeg не успел извлечь кадр") from error
    except subprocess.CalledProcessError as error:
        stderr = (error.stderr or b"").decode("utf-8", errors="replace").strip()
        raise ContinuationError(
            "ffmpeg_failed", f"ffmpeg: {stderr or error.returncode}"
        ) from error

    if not target.is_file() or target.stat().st_size == 0:
        raise ContinuationError("ffmpeg_failed", "ffmpeg не создал PNG")


def _gray_values(path: Path, size: int = METRIC_SIZE) -> list[int]:
    with Image.open(path) as image:
        resized = image.convert("L").resize((size, size), Image.BILINEAR)
        return list(resized.getdata())


def _ssim(first: list[int], second: list[int]) -> float:
    count = len(first)
    if count == 0 or count != len(second):
        raise ContinuationError("metric_failed", "пустые кадры для метрики")
    mean_first = sum(first) / count
    mean_second = sum(second) / count
    var_first = sum((value - mean_first) ** 2 for value in first) / count
    var_second = sum((value - mean_second) ** 2 for value in second) / count
    covariance = (
        sum((a - mean_first) * (b - mean_second) for a, b in zip(first, second))
        / count
    )
    c1 = (0.01 * 255) ** 2
    c2 = (0.03 * 255) ** 2
    numerator = (2 * mean_first * mean_second + c1) * (2 * covariance + c2)
    denominator = (
        (mean_first**2 + mean_second**2 + c1)
        * (var_first + var_second + c2)
    )
    if denominator == 0:
        return 1.0
    return max(-1.0, min(1.0, numerator / denominator))


def compare_images(
    first_path: Path, second_path: Path, *, size: int = METRIC_SIZE
) -> FrameDiff:
    """SSIM, средняя разница, разница яркости и доля изменённых пикселей."""

    first = _gray_values(first_path, size)
    second = _gray_values(second_path, size)
    count = len(first)
    mean_first = sum(first) / count
    mean_second = sum(second) / count
    differences = [abs(a - b) for a, b in zip(first, second)]
    return FrameDiff(
        ssim=round(_ssim(first, second), 4),
        mean_abs_diff=round(sum(differences) / count / 255.0, 4),
        luma_delta_ratio=round(
            abs(mean_first - mean_second) / max(mean_first, 1.0), 4
        ),
        changed_ratio=round(
            sum(1 for value in differences if value > CHANGED_PIXEL_THRESHOLD) / count,
            4,
        ),
    )


def sample_frames(
    video: Path,
    directory: Path,
    *,
    count: int,
    duration_s: float,
    size: int = METRIC_SIZE,
) -> list[Path]:
    """Равномерно выбранные кадры клипа (для внутриклипового baseline).

    Первый кадр — ровно input frame 0: фильтр `fps` его не гарантирует (на
    24 fps он начинает с кадра 3, t = 0.125 s), а стык продолжения меряется
    именно по первому кадру клипа.
    """

    if count < 2:
        raise ContinuationError("invalid_sample_count", "нужно не меньше двух кадров")
    ffmpeg = _binary("ffmpeg")
    directory.mkdir(parents=True, exist_ok=True)
    rate = max(count / max(duration_s, 1e-3), 0.001)
    pattern = directory / "frame_%03d.png"
    common = [
        ffmpeg,
        "-nostdin",
        "-hide_banner",
        "-loglevel",
        "error",
        "-y",
        "-i",
        str(video),
        "-map",
        "0:v:0",
    ]
    commands = [
        common
        + [
            "-vf",
            f"scale={size}:{size}",
            "-frames:v",
            "1",
            "-start_number",
            "0",
            "-c:v",
            "png",
            "-f",
            "image2",
            str(pattern),
        ],
        common
        + [
            "-vf",
            f"fps={rate:.6f},select=gt(n\\,0),scale={size}:{size}",
            "-fps_mode",
            "passthrough",
            "-frames:v",
            str(count - 1),
            "-start_number",
            "1",
            "-c:v",
            "png",
            "-f",
            "image2",
            str(pattern),
        ],
    ]
    try:
        for command in commands:
            subprocess.run(
                command,
                check=True,
                capture_output=True,
                timeout=FFMPEG_TIMEOUT_S,
            )
    except subprocess.TimeoutExpired as error:
        raise ContinuationError(
            "ffmpeg_timeout", "ffmpeg не успел выбрать кадры клипа"
        ) from error
    except subprocess.CalledProcessError as error:
        stderr = (error.stderr or b"").decode("utf-8", errors="replace").strip()
        raise ContinuationError(
            "ffmpeg_failed", f"ffmpeg: {stderr or error.returncode}"
        ) from error

    frames = sorted(directory.glob("frame_*.png"))
    if len(frames) < 2:
        raise ContinuationError("ffmpeg_failed", "ffmpeg выбрал меньше двух кадров")
    return frames
