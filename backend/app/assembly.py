"""Сборка MP4 из видео-попыток (WP-M2, WP-CLIP-EXPORT-01).

FFmpeg вызывается списком аргументов (без shell). Исходные блобы только
читаются: результат всегда пишется в отдельный временный файл. Нормализация —
кадр из `EXPORT_FRAMES` (по умолчанию вертикальный 1080×1920), 24 fps, letterbox
через `scale`+`pad` (без растяжения), звук клипов сохраняется; клипы без аудио
получают тишину (решение 2026-11-04, DECISIONS §4.8). Внешняя дорожка может
начинаться не с нуля (`audio_start_s`) — для сборки куска клипа под песню.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from dataclasses import dataclass
from pathlib import Path

from app.video_probe import Mp4Info, VideoProbeError, probe_mp4

TARGET_WIDTH = 1080
TARGET_HEIGHT = 1920
# Допустимые кадры экспорта: имя → (ширина, высота). Вертикаль — прежнее поведение.
EXPORT_FRAMES: dict[str, tuple[int, int]] = {
    "1080x1920": (1080, 1920),
    "1920x1080": (1920, 1080),
    "1280x720": (1280, 720),
}
DEFAULT_FRAME = "1080x1920"
TARGET_FPS = 24
AUDIO_RATE = 48000
EXPORT_TIMEOUT_S = 600.0
# Экспорт (libx264, 1080×1920) может идти параллельно с LTX-рендером на том же
# Mac: пониженный приоритет отдаёт CPU рендеру и интерфейсу (аудит 2026-12-07).
EXPORT_NICE = 10
_PROBE_TIMEOUT_S = 60.0


class AssemblyError(ValueError):
    """Ошибка подготовки или сборки; `code` уходит в ответ API."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True)
class ClipSource:
    path: Path
    has_audio: bool
    trim_start_s: float
    trim_end_s: float

    @property
    def trimmed_duration_s(self) -> float:
        return round(self.trim_end_s - self.trim_start_s, 3)


def _ffprobe(path: Path) -> tuple[float, bool]:
    """Длительность контейнера и наличие аудиодорожки."""

    command = [
        "ffprobe",
        "-v",
        "error",
        "-show_entries",
        "stream=codec_type:format=duration",
        "-of",
        "json",
        str(path),
    ]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=_PROBE_TIMEOUT_S
        )
    except subprocess.TimeoutExpired as error:
        raise AssemblyError("ffprobe_failed", "ffprobe не ответил вовремя") from error
    except OSError as error:
        raise AssemblyError("ffprobe_failed", str(error)) from error
    if result.returncode != 0:
        raise AssemblyError("ffprobe_failed", result.stderr.strip()[:500] or "ffprobe error")

    try:
        payload = json.loads(result.stdout or "{}")
    except json.JSONDecodeError as error:
        raise AssemblyError("ffprobe_failed", "ffprobe вернул не JSON") from error
    try:
        duration = float((payload.get("format") or {}).get("duration") or 0.0)
    except (TypeError, ValueError) as error:
        raise AssemblyError("ffprobe_failed", "ffprobe: некорректная длительность") from error
    if duration <= 0:
        raise AssemblyError("invalid_input", "не удалось определить длительность клипа")

    streams = payload.get("streams") or []
    has_audio = any(stream.get("codec_type") == "audio" for stream in streams)
    has_video = any(stream.get("codec_type") == "video" for stream in streams)
    if not has_video:
        raise AssemblyError("invalid_input", "в клипе нет видеодорожки")
    return duration, has_audio


def prepare_clip(
    path: Path,
    *,
    trim_start_s: float | None = None,
    trim_end_s: float | None = None,
) -> ClipSource:
    """Проверяет файл и границы тримма до запуска ffmpeg."""

    if not path.is_file():
        raise AssemblyError("missing_source", f"файл клипа не найден: {path.name}")
    duration, has_audio = _ffprobe(path)
    start = 0.0 if trim_start_s is None else float(trim_start_s)
    end = duration if trim_end_s is None else float(trim_end_s)
    if start < 0:
        raise AssemblyError("invalid_trim", "trim_start_s не может быть отрицательным")
    if end <= start:
        raise AssemblyError("invalid_trim", "trim_end_s должен быть больше trim_start_s")
    if end > duration + 0.05:
        raise AssemblyError(
            "trim_out_of_range",
            f"trim_end_s={end:.3f} больше длительности клипа {duration:.3f}",
        )
    return ClipSource(
        path=path,
        has_audio=has_audio,
        trim_start_s=round(start, 3),
        trim_end_s=round(min(end, duration), 3),
    )


def _video_filter(
    index: int,
    clip: ClipSource,
    fps: int = TARGET_FPS,
    width: int = TARGET_WIDTH,
    height: int = TARGET_HEIGHT,
) -> str:
    return (
        f"[{index}:v]trim=start={clip.trim_start_s:.3f}:end={clip.trim_end_s:.3f},"
        "setpts=PTS-STARTPTS,"
        f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
        f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,"
        f"setsar=1,fps={fps},format=yuv420p[v{index}]"
    )


def _audio_filter(index: int, clip: ClipSource) -> str:
    duration = clip.trimmed_duration_s
    if not clip.has_audio:
        return (
            f"anullsrc=channel_layout=stereo:sample_rate={AUDIO_RATE},"
            f"atrim=duration={duration:.3f},asetpts=PTS-STARTPTS[a{index}]"
        )
    return (
        f"[{index}:a]atrim=start={clip.trim_start_s:.3f}:end={clip.trim_end_s:.3f},"
        f"asetpts=PTS-STARTPTS,aresample={AUDIO_RATE},"
        "aformat=sample_fmts=fltp:channel_layouts=stereo,"
        f"apad=whole_dur={duration:.3f},atrim=duration={duration:.3f}[a{index}]"
    )


def build_command(
    clips: list[ClipSource],
    audio_path: Path | None,
    output_path: Path,
    *,
    fps: int = TARGET_FPS,
    width: int = TARGET_WIDTH,
    height: int = TARGET_HEIGHT,
    audio_start_s: float = 0.0,
) -> list[str]:
    """Команда ffmpeg: нормализация клипов, concat, опциональная замена звука.

    `audio_start_s` — с какой секунды внешней дорожки начинается ролик.
    """

    command = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-y"]
    for clip in clips:
        command += ["-i", str(clip.path)]
    if audio_path is not None:
        command += ["-i", str(audio_path)]

    filters: list[str] = []
    for index, clip in enumerate(clips):
        filters.append(_video_filter(index, clip, fps, width, height))
        if audio_path is None:
            filters.append(_audio_filter(index, clip))
    if audio_path is None:
        inputs = "".join(f"[v{index}][a{index}]" for index in range(len(clips)))
        filters.append(f"{inputs}concat=n={len(clips)}:v=1:a=1[vcat][acat]")
    else:
        # Внешняя дорожка заменяет звук клипов: аудио из клипов не декодируется.
        inputs = "".join(f"[v{index}]" for index in range(len(clips)))
        filters.append(f"{inputs}concat=n={len(clips)}:v=1:a=0[vcat]")
        # Длина дорожки задаётся явно (дополнить тишиной и обрезать по сумме клипов),
        # а не через бесконечный `apad` + `-shortest`: на ffmpeg 6.1 эта связка падает
        # с «Error while filtering: No space left on device».
        total = sum(clip.trimmed_duration_s for clip in clips)
        offset = (
            f"atrim=start={audio_start_s:.3f},asetpts=PTS-STARTPTS,"
            if audio_start_s > 0
            else ""
        )
        filters.append(
            f"[{len(clips)}:a]{offset}aresample={AUDIO_RATE},"
            "aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"apad=whole_dur={total:.3f},atrim=duration={total:.3f},"
            "asetpts=PTS-STARTPTS[amusic]"
        )

    command += ["-filter_complex", ";".join(filters), "-map", "[vcat]"]
    command += ["-map", "[amusic]" if audio_path is not None else "[acat]"]
    command += [
        "-c:v",
        "libx264",
        "-preset",
        "medium",
        "-crf",
        "18",
        "-pix_fmt",
        "yuv420p",
        "-c:a",
        "aac",
        "-b:a",
        "192k",
        "-movflags",
        "+faststart",
    ]
    command += [str(output_path)]
    return command


def assemble_export(
    clips: list[ClipSource],
    audio_path: Path | None,
    output_path: Path,
    *,
    fps: int = TARGET_FPS,
    width: int = TARGET_WIDTH,
    height: int = TARGET_HEIGHT,
    audio_start_s: float = 0.0,
) -> Mp4Info:
    """Собирает MP4 и проверяет результат; исходники не изменяются."""

    if not clips:
        raise AssemblyError("no_clips", "список клипов пуст")
    if audio_path is not None and not audio_path.is_file():
        raise AssemblyError("missing_audio", "аудиофайл не найден")
    if audio_start_s < 0:
        raise AssemblyError("invalid_audio_start", "audio_start_s не может быть отрицательным")
    if audio_start_s > 0 and audio_path is None:
        raise AssemblyError("invalid_audio_start", "audio_start_s без внешней дорожки")

    command = build_command(
        clips,
        audio_path,
        output_path,
        fps=fps,
        width=width,
        height=height,
        audio_start_s=audio_start_s,
    )
    if shutil.which(command[0]) is None:
        raise AssemblyError("ffmpeg_missing", f"{command[0]} не найден в PATH")
    nice = shutil.which("nice")
    if nice is not None:
        command = [nice, "-n", str(EXPORT_NICE), *command]
    try:
        result = subprocess.run(
            command, capture_output=True, text=True, timeout=EXPORT_TIMEOUT_S
        )
    except subprocess.TimeoutExpired as error:
        raise AssemblyError(
            "ffmpeg_timeout", f"сборка превысила {EXPORT_TIMEOUT_S:.0f} с"
        ) from error
    except OSError as error:
        raise AssemblyError("ffmpeg_missing", str(error)) from error
    if result.returncode != 0:
        raise AssemblyError(
            "ffmpeg_failed", result.stderr.strip()[-800:] or "ffmpeg завершился с ошибкой"
        )
    if not output_path.is_file() or output_path.stat().st_size == 0:
        raise AssemblyError("empty_output", "ffmpeg не создал выходной файл")

    try:
        info = probe_mp4(output_path.read_bytes())
    except VideoProbeError as error:
        raise AssemblyError("invalid_output", str(error)) from error
    return info


def ffmpeg_version() -> str:
    """Версия ffmpeg для провенанса; при ошибке — `unknown`."""

    try:
        result = subprocess.run(
            ["ffmpeg", "-version"], capture_output=True, text=True, timeout=10
        )
    except (OSError, subprocess.SubprocessError):
        return "unknown"
    parts = (result.stdout or "").split()
    return parts[2] if len(parts) >= 3 else "unknown"
